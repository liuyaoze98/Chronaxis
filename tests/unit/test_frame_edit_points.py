"""CAN-TOOLS-04/A1至A4：按取值表改写（results.frame_edit_points）的取值、取整与放位，与逐点的分数参考实现对照。

2026-12-21 | [school] liuyaoze。
输入: 测试自己写的一份DBC，每个报文一个信号，覆盖Intel与Motorola、有符号与无符号、负系数、DBC范围比位数窄、取值表带无效码、
    跨字节的33位与64位、单精度与双精度浮点；取值表、帧时刻与原数据由固定种子的随机数产生。
真值依据: edit_points_reference（逐帧用分数计算，照方案第十五节第3、4、7、10小节的文字写，不调用被测代码）。各信号允许的码的范围由测试按DBC手算写明。
    放位另与定值改写（借cantools编码）对照。
覆盖: 空点、同一时刻的跳变、表以外两种办法、恰好半格、饱和、运行中越界报错、秒数起点、整批与逐帧两条路径的数据与计数、
    直线计算放不进int64时改用Python整数、平滑曲线（一段1至8个点）离半格近时改用有理数重算、单精度的正确舍入、
    重复的表（遍数、一遍的时长、末端、每遍之间的跳回）、取值文件的一列与同样的点写成points结果相同。配置写法与整条转换命令的用例在test_convert_edit_points。
"""

from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import random
import tempfile
import unittest

import numpy as np

import edit_points_reference as reference
from edit_points_reference import Layout

from chronaxis.legacy.records import LegacyRawFrame
from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.frame_signals import load_dbc_channels
from chronaxis.results.direct_frames import FrameBatch, FrameColumns, KIND_DATA
from chronaxis.results.frame_edit import FrameEditSet, encode_edit, read_edits
from chronaxis.results.frame_edit_points import _Curves, _nearest_float, _short, _slopes

DBC_TEXT = '''VERSION ""

NS_ :

BS_:

BU_: ECU

BO_ 256 M0: 8 ECU
 SG_ S : 0|16@1+ (0.1,0) [0|6553.5] "V" Vector__XXX

BO_ 257 M1: 8 ECU
 SG_ S : 19|12@0- (0.5,0) [-1024|1023.5] "Nm" Vector__XXX

BO_ 258 M2: 8 ECU
 SG_ S : 13|5@1- (-0.25,3.7) [0|0] "" Vector__XXX

BO_ 259 M3: 8 ECU
 SG_ S : 12|8@1+ (1,0) [0|200] "" Vector__XXX

BO_ 260 M4: 8 ECU
 SG_ S : 0|64@1+ (1,0) [0|0] "" Vector__XXX

BO_ 261 M5: 8 ECU
 SG_ S : 7|64@0- (0.001,0) [0|0] "" Vector__XXX

BO_ 262 M6: 8 ECU
 SG_ S : 5|33@0+ (0.01,-40) [0|0] "degC" Vector__XXX

BO_ 263 M7: 8 ECU
 SG_ S : 30|7@0+ (0.3,0) [1|20] "" Vector__XXX

BO_ 264 M8: 8 ECU
 SG_ S : 8|32@1- (1,0) [0|0] "" Vector__XXX

BO_ 265 M9: 8 ECU
 SG_ S : 7|32@0- (0.1,1) [-50|50] "" Vector__XXX

BO_ 266 M10: 8 ECU
 SG_ S : 0|64@1- (0.1,0) [0|0] "" Vector__XXX

VAL_ 259 S 3 "Invalid" 4 "Reserved" 100 "Reserved~" 120 "Ok" 255 "Invalid" ;
SIG_VALTYPE_ 264 S : 1;
SIG_VALTYPE_ 265 S : 1;
SIG_VALTYPE_ 266 S : 2;
'''

# 报文ID→参考用的位置与换算；允许的码由DBC的范围手算（M7：1÷0.3＝3.33往上取4，20÷0.3＝66.67往下取66；M9：(－50－1)÷0.1＝－510，(50－1)÷0.1＝490）。
LAYOUTS = {
    256: Layout(0, 16, True, False, '0.1', '0', (0, 65535)),
    257: Layout(19, 12, False, True, '0.5', '0', (-2048, 2047)),
    258: Layout(13, 5, True, True, '-0.25', '3.7', (-16, 15)),
    259: Layout(12, 8, True, False, '1', '0', (0, 200), invalid=(3, 4, *range(100, 120), 255)),
    260: Layout(0, 64, True, False, '1', '0', (0, (1 << 64) - 1)),
    261: Layout(7, 64, False, True, '0.001', '0', (-(1 << 63), (1 << 63) - 1)),
    262: Layout(5, 33, False, False, '0.01', '-40', (0, (1 << 33) - 1)),
    263: Layout(30, 7, False, False, '0.3', '0', (4, 66)),
    264: Layout(8, 32, True, True, '1', '0', None, floating=True),
    265: Layout(7, 32, False, True, '0.1', '1', (Fraction(-510), Fraction(490)), floating=True),
    266: Layout(0, 64, True, True, '0.1', '0', None, floating=True),
}
ORIGIN = 1783094346 * 10**9  # 日期行2026-07-03 15:59:06（当地时间，自1970-01-01零点的纳秒）。
SECOND = 10**9
CASES = 120  # 每个信号随机试几张取值表。
FRAMES = 40  # 每张取值表试几帧。


class FrameEditPointsTests(unittest.TestCase):
    """取值表在一批帧上的取值与写入。"""

    @classmethod
    def setUpClass(cls):
        """写入合成DBC并加载一次。参数: 无。返回: None。异常: OSError、PlanValidationError。"""
        cls._directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        (cls.root / 'points.dbc').write_text(DBC_TEXT, encoding='ascii')
        cls.dbcs = load_dbc_channels({'1': 'points.dbc'}, cls.root, '$')

    @classmethod
    def tearDownClass(cls):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        cls._directory.cleanup()

    def edits(self, frame_id: int, **written) -> tuple:
        """读一条改写。参数: frame_id (int): 报文ID；written: points等各项。返回: EditRequest元组（一项）。异常: PlanValidationError。"""
        return read_edits([dict(field={'frame_id': frame_id, 'signal': 'S'}, **written)], '$', self.dbcs)

    def batch(self, frame_id: int, frames: list) -> FrameBatch:
        """把一串8字节的帧组成一批。参数: frame_id (int): 报文ID；frames (list): [(时刻纳秒, 数据字节), ...]。返回: FrameBatch（带帧字段）。异常: 无。"""
        count = len(frames)
        columns = FrameColumns(np.ones(count, dtype=np.uint32), np.full(count, frame_id, dtype=np.uint32), np.zeros(count, dtype=np.uint8),
                               np.full(count, 8, dtype=np.uint8), np.array([list(payload) for _, payload in frames], dtype=np.uint8))
        return FrameBatch(self.stamps(frames), np.full(count, KIND_DATA, dtype=np.uint8), columns=columns)

    @staticmethod
    def stamps(frames: list) -> np.ndarray:
        """各帧的写出时刻（日期行加上离它的纳秒数）。参数: frames (list): [(时刻纳秒, 数据字节), ...]。返回: int64数组。异常: 无。"""
        return np.array([ORIGIN + moment for moment, _ in frames], dtype=np.int64)

    def run_batch(self, requests: tuple, frame_id: int, frames: list) -> tuple:
        """整批套用。参数: requests (tuple): 改写；frame_id (int): 报文ID；frames (list): 帧。
        返回: (改后的数据列表, 记录)。异常: ValueError为运行中越界。"""
        edit_set, stamps = FrameEditSet(requests), self.stamps(frames)
        result = edit_set.apply_batch(self.batch(frame_id, frames), stamps, stamps, None, date_line_ns=ORIGIN)
        return [row.tobytes() for row in result.columns.data], edit_set.stats[0].record()

    def run_frames(self, requests: tuple, frame_id: int, frames: list) -> tuple:
        """逐帧套用（逐帧导出走的路径）。参数: requests (tuple): 改写；frame_id (int): 报文ID；frames (list): 帧。
        返回: (改后的数据列表, 记录)，与run_batch相同。异常: ValueError为运行中越界。"""
        edit_set, result = FrameEditSet(requests), []
        for moment, payload in frames:
            stamp = ORIGIN + moment
            frame = LegacyRawFrame(stamp / 1e9, frame_id, False, False, False, 0, 8, payload, False, True, False, False)
            result.append(bytes(edit_set.apply_frame(frame, 1, stamp, stamp, date_line_ns=ORIGIN).data))
        return result, edit_set.stats[0].record()

    def random_case(self, source: random.Random, layout: Layout, most: int = 6, blank: float = 0.2,
                    connects: tuple = ('previous', 'linear', 'linear'), repeats: bool = False) -> tuple:
        """随机造一张取值表与一串帧。

        参数: source (random.Random): 固定种子的随机数；layout (Layout): 信号；most (int): 最多几个点；blank (float): 每个点是空点、是跳变的可能性；
            connects (tuple): 从里面随机取connect的值；repeats (bool): True时另随机给出repeat与period。
        返回: (配置里的points, 各选项（period为纳秒数）, 参考用的点[(纳秒, 码Fraction或None)], 帧[(纳秒, 数据)])。异常: 无。
        两种样子: 整齐的（时刻是0.5秒的倍数，码是半格的倍数，容易恰好落在半格上）与零散的（时刻到纳秒，值四位小数）。
        """
        tidy = source.random() < 0.5
        low, high = (-2000, 2000) if layout.allowed is None else (int(layout.allowed[0]), int(layout.allowed[1]))
        # 位数多的信号只在一段码里取值，偶尔取到两端；其余信号稍微超出范围，好试到越界。
        margin = max(2, (high - low) // 20)
        points, times = [], []
        for _ in range(source.randint(1, most)):
            if len(times) and (len(times) < 2 or times[-1] != times[-2]) and source.random() < blank:
                time = times[-1]
            else:
                time = (times[-1] if times else -SECOND) + (source.randint(1, 5) * SECOND // 2 if tidy else source.randint(1, 3 * SECOND))
            times.append(time)
            seconds = Fraction(time, SECOND)
            written = int(seconds) if seconds.denominator == 1 else float(seconds)
            if source.random() < blank:
                points.append([written, None])
                continue
            code = Fraction(source.randint(2 * (low - margin), 2 * (high + margin)), 2) if source.random() < 0.3 \
                else Fraction(source.randint(max(2 * low, -4000), min(2 * high, 4000)), 2)
            value = code * Fraction(layout.factor) + Fraction(layout.offset)
            if not tidy:
                value = Fraction(round(float(value), 4)).limit_denominator(10000) if abs(value) < 10**9 else Fraction(int(value))
            points.append([written, int(value) if value.denominator == 1 else float(value)])
        if all(value is None for _, value in points):
            points[0][1] = int(Fraction(layout.offset) + 10 * Fraction(layout.factor))
        options = dict(connect=source.choice(connects), outside=source.choice(('keep', 'hold')),
                       overflow=source.choice(('error', 'clamp')))
        # 参考用的点从配置里实际写的数得到，两边读的是同一个数。
        exact = [(int(Fraction(str(time)) * SECOND), None if value is None else layout.code_of(str(value))) for time, value in points]
        ends, span = list(times), times[-1] - times[0]
        if repeats:
            # 一遍的时长：有时恰好等于跨度，有时更长；帧排到几遍以后，常落在一遍的开头、最后一个点与全部各遍的末端。
            extra = source.choice((0, source.randint(1, 6) * SECOND // 2 if tidy else source.randint(1, 2 * SECOND)))
            options.update(repeat=source.choice(('forever', 1, 2, 3)), period=span + extra or SECOND)
            ends = [time + number * options['period'] for time in times for number in range(4)]
        frames = []
        for _ in range(FRAMES):
            moment = source.choice(ends) if source.random() < (0.4 if repeats else 0.15) else source.randint(-8, 40) * SECOND // 4 if tidy \
                else source.randint(times[0] - SECOND, ends[-1] + SECOND)
            frames.append((moment, source.randbytes(8)))
        return points, options, exact, sorted(frames)

    def test_random_tables_match_the_reference(self):
        """随机取值表与逐点的分数参考实现逐帧对照：数据字节、每一项计数、最大取整误差、写入值的范围、没用上的点都相同；
        该在检查配置时报错的（点越界）与该在运行中报错的（直线算出的码无效）两边一致。每五张表另用逐帧路径跑一遍，结果与计数和整批相同。
        参数: 无。返回: None。异常: 断言失败。"""
        seen = self.compare_random(20261221)
        # 随机数确实试到了每一种情形（固定种子，数目不变）。
        for name, count in seen.items():
            self.assertGreater(count, 10, name)

    def test_random_smooth_tables_match_the_reference(self):
        """S8：随机的平滑曲线（一段1至8个点，含空点与跳变）与逐点的分数参考实现逐帧对照，核对的内容与上一个测试相同；另核对每帧精确的值不超出
        它所在的相邻两点的值的范围。参数: 无。返回: None。异常: 断言失败。"""
        seen = self.compare_random(20261222, most=10, blank=0.08, connects=('smooth',))
        for name, count in seen.items():
            self.assertGreater(count, 10, name)

    def test_random_repeated_tables_match_the_reference(self):
        """R9：随机的取值表（三种连接，含空点与跳变）加随机的repeat、period，与逐点的分数参考实现逐帧对照，核对的内容与前两个测试相同；
        另数出确实有帧恰好落在全部各遍的末端、落在一遍里最后一个点以后。参数: 无。返回: None。异常: 断言失败。"""
        seen = self.compare_random(20261223, most=7, blank=0.12, connects=('previous', 'linear', 'linear', 'smooth', 'smooth'), repeats=True)
        for name, count in seen.items():
            self.assertGreater(count, 10, name)

    def compare_random(self, seed: int, **shape) -> dict:
        """每个信号造CASES张随机取值表，与参考实现逐帧对照。

        参数: seed (int): 随机数种子（各信号再加报文ID）；shape: 交给random_case的most、blank、connects、repeats。
        返回: 各种情形试到的次数：config检查配置时报错、runtime运行中报错、clamped、empty、outside为帧数、half为最大取整误差恰好半格的表数、
            wide为直线用Python整数算的表数（只有直线时）、long为一段有三个点以上的表数（只有平滑曲线时）、end与tail为恰好在全部各遍末端、
            在一遍里最后一个点以后的帧数（只有重复时）。异常: 断言失败。
        """
        smooth, repeats = shape.get('connects') == ('smooth',), shape.get('repeats', False)
        seen = dict(config=0, runtime=0, clamped=0, empty=0, outside=0, half=0, **({'end': 0, 'tail': 0} if repeats else {'long': 0} if smooth else {'wide': 0}))
        for frame_id, layout in LAYOUTS.items():
            source = random.Random(seed + frame_id)
            for number in range(CASES):
                points, options, exact, frames = self.random_case(source, layout, **shape)
                written = dict(options, period=f"{options['period']}ns") if repeats else options
                with self.subTest(frame_id=frame_id, number=number, points=points, options=options):
                    fits = all(value is None or reference.point_fits(layout, value) for _, value in exact)
                    if options['overflow'] == 'error' and not fits:
                        with self.assertRaises(PlanValidationError) as caught:
                            self.edits(frame_id, points=points, **written)
                        first = next(index for index, (_, value) in enumerate(exact) if value is not None and not reference.point_fits(layout, value))
                        self.assertEqual(caught.exception.path, f'$[0].points[{first}]')
                        seen['config'] += 1
                        continue
                    requests = self.edits(frame_id, points=points, **written)
                    try:
                        expected = reference.edit_frames(layout, exact, options, frames)
                    except ArithmeticError:
                        with self.assertRaises(ValueError) as caught:
                            self.run_batch(requests, frame_id, frames)
                        self.assertIn('edit 1: at ', str(caught.exception))
                        seen['runtime'] += 1
                        continue
                    payloads, record = self.run_batch(requests, frame_id, frames)
                    self.assertEqual(payloads, expected['payloads'])
                    self.assertEqual({key: record[key] for key in ('hit', 'changed', 'unchanged', 'outside_table', 'empty_point', 'clamped')},
                                     dict(hit=FRAMES, changed=expected['changed'], unchanged=expected['unchanged'], outside_table=expected['outside'],
                                          empty_point=expected['empty'], clamped=expected['clamped']))
                    self.check_values(layout, record, expected)
                    self.assertEqual(record['unused_points'], self.unused(exact, options, expected['used']))
                    if number % 5 == 0:
                        self.assertEqual(self.run_frames(requests, frame_id, frames), (payloads, record))
                    seen['clamped'] += expected['clamped']
                    seen['empty'] += expected['empty']
                    seen['outside'] += expected['outside']
                    seen['half'] += expected['error'] == Fraction(1, 2)
                    if repeats:
                        period, first = options['period'], exact[0][0]
                        seen['end'] += sum(moment == first + options['repeat'] * period for moment, _ in frames) if options['repeat'] != 'forever' else 0
                        seen['tail'] += sum(moment >= first and (moment - first) % period > exact[-1][0] - first for moment, _ in frames)
                    elif smooth:
                        self.check_inside(exact, options, frames)
                        joined = requests[0].encoded[0].joined
                        seen['long'] += bool((joined[1:] & joined[:-1]).any())
                    else:
                        between = requests[0].encoded[0].between
                        seen['wide'] += between is not None and between.numerators.dtype == object and not layout.floating
        return seen

    def check_inside(self, points: list, options: dict, frames: list) -> None:
        """核对平滑曲线不过冲：每帧精确的值在用到的相邻两点的值之间。参数: points (list): [(时刻, 码或None), ...]；options (dict): connect等；
        frames (list): 帧。返回: None。异常: 断言失败。"""
        for moment, _ in frames:
            state, value, own, _ = reference.pick(points, options['connect'], options['outside'], moment)
            if state == 'value' and not own:
                index = max(number for number, (time, _) in enumerate(points) if time <= moment)
                ends = [points[index][1], points[index + 1][1]]
                self.assertTrue(min(ends) <= value <= max(ends), (moment, value, ends))

    def check_values(self, layout: Layout, record: dict, expected: dict) -> None:
        """核对最大取整误差与写入值的范围。参数: layout (Layout): 信号；record (dict): 程序的记录；expected (dict): 参考的结果。
        返回: None。异常: 断言失败。"""
        if not expected['codes']:
            self.assertIsNone(record['written'])
            return
        values = [Fraction(code) * Fraction(layout.factor) + Fraction(layout.offset) for code in expected['codes']]
        self.assertEqual((record['written']['minimum'], record['written']['maximum']), (float(min(values)), float(max(values))))
        if layout.floating:
            self.assertIsNone(record['max_rounding'])
        else:
            self.assertAlmostEqual(record['max_rounding']['code'], float(expected['error']), places=12)
            self.assertAlmostEqual(record['max_rounding']['value'], float(expected['error'] * abs(Fraction(layout.factor))), places=12)

    @staticmethod
    def unused(points: list, options: dict, used: set) -> int:
        """没用上的点数：有值、本来能被用到、却没有一帧用到它的值的点。

        参数: points (list): [(时刻, 码或None), ...]；options (dict): connect等；used (set): 有帧用过的点的下标。返回: int。异常: 无。
        同一时刻两个点里的前一个，只有作一段的终点时才能被用到。
        """
        count = 0
        for index, (time, value) in enumerate(points):
            jump = index + 1 < len(points) and points[index + 1][0] == time
            line_end = options['connect'] != 'previous' and index and points[index - 1][1] is not None and points[index - 1][0] < time
            count += value is not None and index not in used and (not jump or bool(line_end))
        return count

    def test_table_column_equals_points(self):
        """T11：随机的取值表（三种连接，含空点、跳变、重复）写进CSV文件用table读，与同样的点写成points，写出的帧与全部计数相同；
        点越界时两边都在检查配置时报错，取值文件的报错写出是第几行。时刻与值的文字随机写成普通小数或科学计数法。参数: 无。返回: None。异常: 断言失败。"""
        rejected = 0
        for frame_id, layout in LAYOUTS.items():
            source = random.Random(20261224 + frame_id)
            header = f'S(1,M{frame_id - 256},points.dbc)'
            for number in range(40):
                points, options, _, frames = self.random_case(source, layout, connects=('previous', 'linear', 'smooth'), repeats=number % 2 == 1)
                written = dict(options, **({'period': f"{options['period']}ns"} if 'period' in options else {}))
                cell = lambda value: '' if value is None else f'{Decimal(str(value)):e}' if source.random() < 0.3 else str(value)
                rows = ''.join(f'{cell(time)},{cell(value)}\n' for time, value in points)
                (self.root / 'table.csv').write_text(f'seconds,"{header}"\n{rows}', encoding='utf-8')
                with self.subTest(frame_id=frame_id, number=number, points=points, options=options):
                    read = lambda: read_edits([dict(table='table.csv', **written)], '$', self.dbcs, base=self.root)
                    try:
                        expected = self.run_batch(self.edits(frame_id, points=points, **written), frame_id, frames)
                    except PlanValidationError as error:
                        with self.assertRaises(PlanValidationError) as caught:
                            read()
                        self.assertEqual(caught.exception.path, '$[0].table')
                        index = int(error.path.split('[')[-1][:-1])
                        self.assertEqual(caught.exception.message, f'table.csv, row {index + 2}, column {header}: {error.message}')
                        rejected += 1
                        continue
                    except ValueError as error:
                        with self.assertRaises(ValueError) as caught:
                            self.run_batch(read(), frame_id, frames)
                        self.assertEqual(str(caught.exception), str(error))
                        continue
                    self.assertEqual(self.run_batch(read(), frame_id, frames), expected)
        self.assertGreater(rejected, 10)

    def test_bits_match_fixed_edits(self):
        """放位与定值改写（借cantools编码）相同：同一个码，取值表写一个点、hold，与raw写同一个码，在8字节与64字节帧长下所占的位、
        改后的字节都相同；参考实现的放位也相同。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(7)
        for frame_id, layout in LAYOUTS.items():
            for _ in range(20):
                code = round(source.uniform(-40, 40), 3) if layout.floating else source.randint(max(layout.allowed[0], -10**15), min(layout.allowed[1], 10**15))
                if code in layout.invalid:
                    continue
                value = Fraction(str(code)) * Fraction(layout.factor) + Fraction(layout.offset)
                payload = source.randbytes(8)
                with self.subTest(frame_id=frame_id, code=code):
                    request = self.edits(frame_id, points=[[0, int(value) if value.denominator == 1 else float(value)]], outside='hold')[0]
                    edit, fixed = request.encoded[0], encode_edit(request.field.targets[0].layout, raw=code)
                    self.assertEqual((edit.mask, edit.needed_bytes), (fixed.mask, fixed.needed_bytes))
                    result = self.run_batch((request,), frame_id, [(0, payload)])[0][0]
                    self.assertEqual(result, fixed.apply(payload)[0])
                    self.assertEqual(result, reference.put(layout, payload, reference.settle(layout, Fraction(str(code)), True, 'error')[0]))

    def test_invalid_codes(self):
        """取值表标为无效的码（M3：3、4、100至119、255；DBC范围0至200）：点自己写255、100照写；直线算出的3按error报错（写出时刻、值与允许的码），
        按clamp取最近的有效码——3离2最近，写2；3.5（取整为4）离2与5一样近，取较小的2；4离5最近，写5；109.5离99与120一样近，取99。
        参数: 无。返回: None。异常: 断言失败。"""
        payload = bytes(8)
        code = lambda data: (data[1] >> 4) | (data[2] & 0x0F) << 4  # 起始位12、8位、Intel。
        payloads, record = self.run_batch(self.edits(259, points=[[0, 255], [1, 100]]), 259, [(0, payload), (SECOND, payload)])
        self.assertEqual([code(data) for data in payloads], [255, 100])
        self.assertEqual(record['written']['text'], 'Reserved~ (code 100) to Invalid (code 255)')
        line = dict(points=[[0, 1], [10, 6]], connect='linear')
        with self.assertRaises(ValueError) as caught:
            self.run_batch(self.edits(259, **line), 259, [(4 * SECOND, payload)])
        self.assertEqual(str(caught.exception), 'edit 1: at 4 s the points give 3 (code 3), which is a code the DBC marks as invalid for S; '
                         'the codes that can be written are 0 to 2, 5 to 99, 120 to 200. Correct the points, or write overflow: clamp to write the nearest one')
        payloads, record = self.run_batch(self.edits(259, **line, overflow='clamp'), 259,
                                          [(4 * SECOND, payload), (5 * SECOND, payload), (6 * SECOND, payload), (8 * SECOND, payload)])
        self.assertEqual([code(data) for data in payloads], [2, 2, 5, 5])
        self.assertEqual(record['clamped'], 3)
        payloads, _ = self.run_batch(self.edits(259, points=[[0, 99], [2, 120]], connect='linear', overflow='clamp'), 259, [(SECOND, payload)])
        self.assertEqual(code(payloads[0]), 99)

    def test_nearest_single(self):
        """单精度的正确舍入：1＋2的－24次方＋2的－60次方先舍入到双精度会恰在两个单精度数正中，直接再舍入得1，正确的是1＋2的－23次方；
        负数、恰在正中的（取偶数）另核对。双精度按分数直接舍入。参数: 无。返回: None。异常: 断言失败。"""
        step = Fraction(1, 1 << 23)
        self.assertEqual(_nearest_float(1 + step / 2 + Fraction(1, 1 << 60), 32), float(1 + step))
        self.assertEqual(_nearest_float(-1 - step / 2 - Fraction(1, 1 << 60), 32), float(-1 - step))
        self.assertEqual(_nearest_float(1 + step / 2 - Fraction(1, 1 << 60), 32), 1.0)
        self.assertEqual(_nearest_float(1 + step * 3 / 2 - Fraction(1, 1 << 60), 32), float(1 + step))
        self.assertEqual(_nearest_float(1 + step / 2, 32), 1.0)
        self.assertEqual(_nearest_float(Fraction(1, 10), 64), 0.1)

    def test_slopes(self):
        """平滑曲线的斜率（手算，时刻以秒计）：S3的0、15、40——第一个点(3×10－30)÷2＝0，中间6÷(3÷10＋3÷30)＝15，最后(3×30－10)÷2＝40；
        S4的3、0、-15.5——第一个点(3×1＋10)÷2＝6.5超过3倍取3，一升一降取0，最后(－30－1)÷2＝－15.5；间隔不等的0、1、3秒，值0、2、3：
        连线斜率2与0.5，中间w1＝2×2＋1＝5、w2＝2＋2×1＝4，9÷(5÷2＋4÷0.5)＝6÷7；第一个点((2＋2)×2－0.5)÷3＝2.5，最后((4＋1)×0.5－2×2)÷3＝－0.5
        与连线反向取0。两个点时都是连线的斜率。参数: 无。返回: None。异常: 断言失败。"""
        half = Fraction(1, 2)
        cases = (([0, 1, 2], [0, 10, 40], [0, 15, 40]), ([0, 1, 2], [0, 1, -9], [3, 0, Fraction(-31, 2)]),
                 ([0, 1, 3], [0, 2, 3], [5 * half, Fraction(6, 7), 0]), ([0, 2], [1, 2], [half, half]),
                 ([0, 1, 2, 3], [10, 10, 30, 30], [0, 0, 0, 0]))
        for times, codes, expected in cases:
            with self.subTest(times=times, codes=codes):
                self.assertEqual(_slopes(tuple(times), [Fraction(code) for code in codes]), expected)

    def test_smooth_in_doubt_is_recomputed(self):
        """平滑曲线先用浮点数整批算：远离半格的帧的误差要比“分不清”的界限小得多（这里核对小五十倍以上），界限以内的帧用有理数重算，码与逐帧精确计算相同。
        16位、33位的码与放不进int64的码各试一组，每组里有一段是平的。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(11)
        for size in (65535, 1 << 33, 1 << 70):
            for _ in range(20):
                times = [0]
                while len(times) < 6:
                    times.append(times[-1] + source.randint(1, 10**source.randint(3, 13)))
                exact = [Fraction(source.randint(-size * 10, size * 10), 10) for _ in times]
                exact[3] = exact[2]
                curves = _Curves(tuple(times), exact, [True] * 5 + [False])
                moments = np.array(sorted(source.randint(1, times[-1] - 1) for _ in range(200)), dtype=np.int64)
                at = np.searchsorted(curves.times, moments, side='right') - 1
                codes, errors, loose = curves.codes(at, moments)
                self.assertEqual(codes.dtype == object, max(map(abs, codes.tolist())) >= 1 << 63)
                for index, moment, code, error, spare in zip(at.tolist(), moments.tolist(), codes.tolist(), errors.tolist(), loose.tolist()):
                    value = curves.exact(index, moment)
                    self.assertEqual(value, reference.smooth_value(list(zip(times, exact)), index, moment)[0])
                    self.assertEqual(code, reference.half_even(value))
                    self.assertLessEqual(abs(error - float(abs(value - code))), spare / 50)

    def test_short_numbers(self):
        """运行中越界的报错里算出的值用短写法：最多6位小数、去掉末尾的0，很小的数写6位有效数字。参数: 无。返回: None。异常: 断言失败。"""
        for value, text in ((Fraction(44, 3), '14.666667'), (Fraction(3609375, 1000), '3609.375'), (Fraction(350), '350'), (Fraction(-1, 3), '-0.333333'),
                            (Fraction(1, 30000), '3.33333e-05'), (Fraction(0), '0')):
            self.assertEqual(_short(value), text)

    def test_long_table_uses_whole_numbers(self):
        """两个点相隔十小时、16位信号、值写到0.01 V（码的分母是10）：中间的积放不进int64，改用Python整数，结果仍与参考相同；
        相隔一分钟时放得进，用int64，两种算法对同样的比例给出同样的码。参数: 无。返回: None。异常: 断言失败。"""
        layout = LAYOUTS[256]
        found = []
        for span, kind in ((36000 * SECOND, object), (60 * SECOND, np.dtype(np.int64))):
            points = [[0, 0.05], [span // SECOND, 6553.45]]
            requests = self.edits(256, points=points, connect='linear')
            self.assertEqual(requests[0].encoded[0].between.numerators.dtype, kind)
            frames = [(span * part // 120, bytes(8)) for part in range(121)]
            payloads, _ = self.run_batch(requests, 256, frames)
            exact = [(0, layout.code_of('0.05')), (span, layout.code_of('6553.45'))]
            options = dict(connect='linear', outside='keep', overflow='error')
            self.assertEqual(payloads, reference.edit_frames(layout, exact, options, frames)['payloads'])
            found.append(payloads)
        self.assertEqual(found[0], found[1])


if __name__ == '__main__':
    unittest.main()
