"""CAN-TOOLS-04/A5（BUG-RANGE-001）：报文文件工具里，时间段的边界恰好等于某一帧的时刻时，包含起点、不含终点。

2026-12-22 | [school] liuyaoze。
要核对的问题: BLF的对象时间是整数，读取库把它换成1970年起算的浮点秒，在1.78×10⁹秒的量级上最多差约119纳秒。原来用这个时间判断一帧在不在
    时间段里，恰在边界上的帧约一半被判到另一边；现在一律用文件里记录的精确时刻判断。
输入: 测试写出的合成ASC（日期行2026-07-03 15:59:06），以及由它转换成的BLF：两份的帧与时刻完全相同。第一帧都在0秒，BLF的文件头开始时刻因此就是
    日期行，两种文件的“文件名@秒数”是同一个零点。rnd为600帧、间隔随机的微秒时刻；reg为每1毫秒一帧共400帧。原始报文CSV由测试按同样的时刻写出。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第16小节的C1至C10。应当留下的帧由测试按写出的微秒时刻用整数比较算出，不经过程序的时间换算。
覆盖: 转换的截取（起点、终点，写日期时间与“文件名@秒数”）、两个分卷、原始报文CSV、解码导出、比对（ASC对BLF）、按时长切小、改写的ranges与
    origin: range（后者在test_convert_edit_points的test_range_origin_on_blf）；BLF在分析里用的时间不变。
"""

import csv
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import random
import re
import tempfile
import unittest

import frame_edit_data as data

from chronaxis.can_compare import compare_can_files
from chronaxis.can_convert import convert_can_files
from chronaxis.can_convert_ranges import _clock, _exact_clock
from chronaxis.can_decode import decode_can_files
from chronaxis.sources.blf import BLFSpec

HEAD = '''date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
'''
PAYLOAD = 'AC 0F 83 FF A0 41 50 91'  # 每帧的数据；第5字节起的内容不重要。


def stamp(micro: int) -> str:
    """离日期行的微秒数写成日期时间文字。参数: micro (int): 微秒，不超过54秒。返回: 例如'2026-07-03 15:59:06.100000'。异常: 无。"""
    return f'2026-07-03 15:59:{6 + micro // 10**6:02d}.{micro % 10**6:06d}'


def seconds(micro: int) -> str:
    """微秒数写成秒数文字。参数: micro (int): 微秒。返回: 例如'0.100000'。异常: 无。"""
    return f'{micro // 10**6}.{micro % 10**6:06d}'


def micros(path: Path) -> list:
    """一份ASC文件里各帧的行首时间。参数: path (Path): ASC文件。返回: 微秒数列表，按文件里的先后。异常: OSError。"""
    found = re.findall(r'^ *(\d+)\.(\d{6}) ', path.read_text(encoding='ascii'), re.M)
    return [int(whole) * 10**6 + int(part) for whole, part in found]


class RangeBoundaryTests(unittest.TestCase):
    """边界恰好等于某一帧的时刻：起点那一帧留下，终点那一帧不留。"""

    @classmethod
    def setUpClass(cls):
        """写出rnd、reg的ASC，各转成一份BLF；另写DBC。参数: 无。返回: None。异常: OSError与转换错误。"""
        cls._directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        cls.serial = 0
        source = random.Random(20261222)
        cls.times = {'rnd': [0] + sorted(source.sample(range(1, 50 * 10**6), 599)), 'reg': [index * 1000 for index in range(400)]}
        for name, times in cls.times.items():
            cls.write(name, times)
        (cls.root / 'accept.dbc').write_text(data.DBC_TEXT, encoding='ascii')

    @classmethod
    def tearDownClass(cls):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        cls._directory.cleanup()

    @classmethod
    def write(cls, name: str, times: list, head: str = HEAD) -> None:
        """写一份ASC并转成BLF。参数: name (str): 文件名（不带扩展名）；times (list): 各帧的微秒数；head (str): 文件头。
        返回: None。异常: OSError与转换错误。"""
        body = ''.join(f'   {seconds(time)} 1  1E5             Rx   d 8 {PAYLOAD}\n' for time in times)
        (cls.root / f'{name}.asc').write_text(head + body + 'End TriggerBlock\n', encoding='ascii')
        made = convert_can_files([str(cls.root / f'{name}.asc')], cls.root / f'made_{name}', name=name, format='blf')
        (cls.root / f'{name}.blf').write_bytes(made.files[0].read_bytes())

    def output(self) -> Path:
        """给出一个没用过的结果目录。参数: 无。返回: Path。异常: 无。"""
        type(self).serial += 1
        return self.root / f'out_{self.serial}'

    def cut(self, name: str, start: 'str | None', end: 'str | None') -> list:
        """截取一段写成ASC。参数: name (str): 输入文件名；start (str | None): 起点；end (str | None): 终点。
        返回: 留下的各帧离输入日期行的微秒数。异常: 运行错误。"""
        result = convert_can_files([str(self.root / name)], self.output(), name='cut', format='asc', ranges=[f'{start or ""}~{end or ""}'])
        return micros(result.files[0])

    def kept(self, times: list, start: 'int | None', end: 'int | None') -> list:
        """应当留下的帧。参数: times (list): 全部帧的微秒数；start (int | None): 起点；end (int | None): 终点。返回: 微秒数列表。异常: 无。"""
        return [time for time in times if (start is None or time >= start) and (end is None or time < end)]

    def test_c1_c3_c4_cut_at_frame_times(self):
        """C1、C3、C4：取40个帧的时刻作起点、作终点，写成日期时间或“文件名@秒数”，ASC与BLF输入留下的帧都与按微秒整数算出的相同
        （修改前BLF输入的40个起点约漏一半的第一帧）。参数: 无。返回: None。异常: 断言失败。"""
        times = self.times['rnd']
        for name in ('rnd.asc', 'rnd.blf'):
            for index, time in enumerate(times[5::14][:40]):
                # 两种写法轮流用；每个时刻各作一次起点、一次终点（终点一侧配一个不在帧上的起点，只看终点）。
                write = (lambda value: stamp(value)) if index % 2 else (lambda value: f'{name}@{seconds(value)}')
                for start, end in ((time, None), (times[2] + 1, time)):
                    with self.subTest(name=name, index=index, start=start, end=end):
                        self.assertEqual(self.cut(name, write(start), None if end is None else write(end)), self.kept(times, start, end))

    def test_c2_regular_frames(self):
        """C2：每1毫秒一帧的BLF，以整10毫秒为起点，29个起点那一帧全部留下；起点终点都在帧上时，10毫秒的一段恰好10帧。
        参数: 无。返回: None。异常: 断言失败。"""
        for start in range(10_000, 300_000, 10_000):
            with self.subTest(start=start):
                self.assertEqual(self.cut('reg.blf', stamp(start), stamp(start + 10_000)), list(range(start, start + 10_000, 1000)))

    def test_c9_raw_csv(self):
        """C9：原始报文CSV输入（数值时间列，1970年起算的秒数，6位小数），边界取在帧的时刻上，同样包含起点、不含终点。
        CSV的时间是十进制文字精确换算的，本来就准确，这里防止改坏。参数: 无。返回: None。异常: 断言失败。"""
        import test_direct_csv as csvflow
        times, base = self.times['rnd'], 1783094346
        cell = lambda time: f'{base + time // 10**6}.{time % 10**6:06d}'
        rows = [f'{cell(time)},1,Rx,0x1E5,std,8,{PAYLOAD}' for time in times]
        (self.root / 'raw.csv').write_text('\n'.join([csvflow.HEAD, *rows]) + '\n', encoding='utf-8')
        for start, end in ((times[7], times[20]), (times[100], times[101]), (times[300], None)):
            config = dict(sources=[dict(source_type='raw_can_csv', paths='raw.csv', time=dict(unit='s'),
                                        reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=csvflow.FIELDS)))],
                          outputs=dict(can_frames=dict(name='cut', format='asc')), ranges=[dict(start=cell(start), **({} if end is None else {'end': cell(end)}))])
            path = self.root / f'csv_{self.serial}.json'
            path.write_text(json.dumps(config), encoding='utf-8')
            result = convert_can_files(path, self.output())
            with self.subTest(start=start, end=end):
                self.assertEqual([time - base * 10**6 for time in micros(result.files[0])], self.kept(times, start, end))

    def test_c10_two_volumes(self):
        """C10：两个分卷的BLF（第二卷的日期行晚60秒），边界取在第二卷的帧上，包括恰好是第二卷的第一帧，结果与ASC分卷相同。
        参数: 无。返回: None。异常: 断言失败。"""
        times = self.times['rnd']
        self.write('late', times, HEAD.replace('03:59:06', '04:00:06'))
        for form in ('asc', 'blf'):
            for index in (0, 11, 250):
                with self.subTest(form=form, index=index):
                    start = f'late.{form}@{seconds(times[index])}'
                    result = convert_can_files([str(self.root / f'rnd.{form}'), str(self.root / f'late.{form}')], self.output(), name='cut', format='asc', merge=True,
                                               ranges=[f'{start}~late.{form}@{seconds(times[index + 40])}'])
                    # 截取的范围从第二卷开始，写出的日期行就是第二卷的。
                    self.assertEqual(micros(result.files[0]), times[index:index + 40])

    def test_c5_decode(self):
        """C5：解码导出的ranges，起点、终点各取在帧的时刻上：表里第一行是起点那一帧，没有终点那一帧。参数: 无。返回: None。异常: 断言失败。"""
        times = self.times['rnd']
        for name in ('rnd.asc', 'rnd.blf'):
            for first, last in ((3, 50), (77, 78), (200, 431)):
                with self.subTest(name=name, first=first, last=last):
                    config = dict(sources=[dict(paths=name, dbc_by_channel={'1': 'accept.dbc'})], ranges=[{'start': stamp(times[first]), 'end': stamp(times[last])}],
                                  outputs=dict(decoded_csv=dict(name='d', signals=[{'frame_id': '0x1E5', 'signal': 'PackVoltage'}])))
                    path = self.root / f'decode_{self.serial}.json'
                    path.write_text(json.dumps(config), encoding='utf-8')
                    with decode_can_files(path, self.output()).tables[0].open(encoding='utf-8-sig', newline='') as stream:
                        rows = list(csv.reader(stream))[1:]
                    self.assertEqual([row[0] for row in rows], [seconds(time) for time in times[first:last]])

    def test_c5_header_start_with_milliseconds(self):
        """BLF的文件头开始时刻带毫秒（真实文件几乎都是这样）时，它换成浮点秒带尾数，边界的换算不能带上它：解码导出、转换、比对都按精确时刻判断。
        原来边界按“分析时间减记录时间”换算，尾数进了边界，解码导出在这种文件上会漏掉起点那一帧、多出终点那一帧。
        文件头开始时刻是第一帧截到毫秒；取几个不同的毫秒，尾数有正有负。参数: 无。返回: None。异常: 断言失败。"""
        tails = set()
        for first in (109_233, 233_377, 541_002, 819_840):
            zero = first // 1000 * 1000  # 文件头开始时刻离测试日期行的微秒数；写出的秒数从它算起。
            times = [first + index * 1000 for index in range(60)]
            name = f'tail{first}'
            self.write(name, times)
            path = self.root / f'{name}.blf'
            loose, exact = _clock(BLFSpec(path), None).shift_ns, _exact_clock(BLFSpec(path), None).shift_ns
            tails.add((loose > exact) - (loose < exact))
            for start, end in ((5, 20), (33, 34)):
                with self.subTest(first=first, start=start):
                    config = dict(sources=[dict(paths=path.name, dbc_by_channel={'1': 'accept.dbc'})], ranges=[{'start': stamp(times[start]), 'end': stamp(times[end])}],
                                  outputs=dict(decoded_csv=dict(name='d')))
                    written = self.root / f'tail_{self.serial}.json'
                    written.write_text(json.dumps(config), encoding='utf-8')
                    with decode_can_files(written, self.output()).tables[0].open(encoding='utf-8-sig', newline='') as stream:
                        self.assertEqual([row[0] for row in csv.reader(stream)][1:], [seconds(time - zero) for time in times[start:end]])
                    self.assertEqual(self.cut(path.name, stamp(times[start]), stamp(times[end])), [time - zero for time in times[start:end]])
                    self.assertTrue(compare_can_files(str(path), str(self.root / f'{name}.asc'), range=f'{stamp(times[start])}~{stamp(times[end])}').identical)
        self.assertLessEqual({1, -1}, tails)

    def test_c7_compare_asc_with_blf(self):
        """C7：can compare --range，起点、终点取在帧的时刻上，一边ASC、一边BLF（先后都试），两边比的帧数相同而且结果identical；两边都是BLF也相同。
        修改前一边ASC、一边BLF时有一边一帧也选不中（两种文件的分析时间不是同一种时间）。参数: 无。返回: None。异常: 断言失败。"""
        times = self.times['rnd']
        for first, second in (('rnd.asc', 'rnd.blf'), ('rnd.blf', 'rnd.asc'), ('rnd.blf', 'rnd.blf')):
            for start, end in ((4, 60), (300, 301), (17, 599)):
                texts = [f'{stamp(times[start])}~{stamp(times[end])}'] + ([f'{first}@{seconds(times[start])}~{seconds(times[end])}'] if first != second else [])
                for text in texts:
                    with self.subTest(first=first, second=second, text=text):
                        result = compare_can_files(str(self.root / first), str(self.root / second), range=text)
                        self.assertTrue(result.identical)
                        self.assertEqual([[item['frames'] for item in side['files']] for side in result.details['sides']], [[end - start], [end - start]])

    def test_c8_pieces_by_duration(self):
        """C8：每1毫秒一帧，每10毫秒切一份，帧恰好落在分界上时归入后一份：每份都是10帧，ASC与BLF输入相同；截取的起点恰好是一帧时，
        各份从它开始算。参数: 无。返回: None。异常: 断言失败。"""
        for name in ('reg.asc', 'reg.blf'):
            for start in (None, 23_000, 57_000):
                with self.subTest(name=name, start=start):
                    result = convert_can_files([str(self.root / name)], self.output(), name='p_{piece}', format='asc', piece_duration='10ms',
                                               ranges=None if start is None else [f'{stamp(start)}~{stamp(start + 100_000)}'])
                    parts = sorted((micros(path) for path in result.files), key=lambda part: part[0])
                    begin, count = start or 0, 40 if start is None else 10
                    self.assertEqual(parts, [list(range(begin + index * 10_000, begin + index * 10_000 + 10_000, 1000)) for index in range(count)])

    def test_edit_ranges(self):
        """改写的ranges：起点、终点取在帧的时刻上，BLF输入改到的帧与ASC输入相同，包含起点那一帧、不含终点那一帧。参数: 无。返回: None。异常: 断言失败。"""
        times = self.times['rnd']
        for name in ('rnd.asc', 'rnd.blf'):
            for first, last in ((8, 40), (123, 124), (400, 590)):
                with self.subTest(name=name, first=first, last=last):
                    result = convert_can_files([str(self.root / name)], self.output(), name='out', format='asc', dbc_by_channel={'1': str(self.root / 'accept.dbc')},
                                               edits=[dict(field={'frame_id': '0x1E5', 'signal': 'PackVoltage'}, value=400,
                                                           ranges=[{'start': stamp(times[first]), 'end': f'{name}@{seconds(times[last])}'}])])
                    lines = [line for line in result.files[0].read_text(encoding='ascii').splitlines() if re.match(r' *\d', line)]
                    changed = [index for index, line in enumerate(lines) if ' A0 0F 83 ' in line.upper()]
                    self.assertEqual(changed, list(range(first, last)))

    def test_messages_have_no_float_tail(self):
        """时间段里一帧都没有时，报错列出文件记录的起止时刻：BLF输入也是干净的时刻，不带浮点尾数。参数: 无。返回: None。异常: 断言失败。"""
        for name in ('reg.asc', 'reg.blf'):
            with self.subTest(name=name), self.assertRaises(ValueError) as caught, redirect_stdout(io.StringIO()):
                convert_can_files([str(self.root / name)], self.output(), name='cut', format='asc', ranges=['2026-07-03 15:59:50~'])
            self.assertIn('run from 2026-07-03 15:59:06 to 2026-07-03 15:59:06.399 (', str(caught.exception))

    def test_exact_clock_matches_analysis_clock(self):
        """精确的换算与分析用的换算只差BLF的浮点尾数（不到1微秒），文件怎样声明时间都一样：不写、写offset、写start；分析用的换算仍是读取库的浮点秒，
        没有变（规则里的时间条件用它）。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'rnd.blf'
        specs = (BLFSpec(path), BLFSpec(path, offset_ns=1_500_000_001), BLFSpec(path, offset_ns=-7, file_offset_ns=-7),
                 BLFSpec(path, start_ns=1_700_000_000_123_456_789))
        for spec in specs:
            with self.subTest(spec=spec):
                exact, loose = _exact_clock(spec, None), _clock(spec, None)
                self.assertEqual((exact.kind, exact.form, exact.path), (loose.kind, loose.form, loose.path))
                self.assertLess(abs(exact.shift_ns - loose.shift_ns), 1000)
                self.assertLess(abs(exact.first_ns - loose.first_ns), 1000)
                self.assertEqual(exact.stamp_origin_ns, loose.stamp_origin_ns)
                self.assertEqual(exact.first_ns - exact.stamp_origin_ns, self.times['rnd'][0] * 1000)


if __name__ == '__main__':
    unittest.main()
