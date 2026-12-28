"""测量信号的读取：换算、各版本的布局、不同时间轴的归并（MF4-01/C）。

2026-12-22 | [school] liuyaoze。
输入: mdf_signal_case按同一份描述拼出的MDF 4与MDF 3文件，写在临时目录。
做法: 期望值在测试里按标准的公式另算，不调用被测代码；归并的结果与“全部样本按时间排好”的列表比较。
"""
from math import exp, log
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from chronaxis.core.binding import SignalDefinition
from chronaxis.core.models import TimebaseSpec
from chronaxis.core.types import SignalDType, TimeType
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import mdf_blocks
from chronaxis.sources.mdf3_blocks import open_mdf
from chronaxis.sources.mdf_blocks import MDFError
from chronaxis.sources.mdf_signal import ChannelIndex, MDFSignalAdapter
from chronaxis.sources.mdf_spec import MDFField, MDFSignalSpec, MDFSpec
from chronaxis.sources.models import ReadRequest
from mdf_signal_case import Item, Track, mdf3_file, mdf4_file, rule_block

START = 1_700_000_000 * 10 ** 9  # 2023-11-14 22:13:20，两种版本的文件头都写它。


class MDFSignalTests(unittest.TestCase):
    """状态: root为临时目录；budget为每个用例自己的内存额度，读完应当全部退还。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.budget = Path(folder.name), ResourceBudget()

    def read(self, contents: list, signals: dict, *, rows: int = 65536, backend: str = 'numpy', threads: int = 1) -> dict:
        """读出信号。

        参数: contents (list): 各文件的内容；signals (dict): 信号名→(field, 类型, 其余SignalDefinition字段)；rows (int): 一批最多几个样本；backend (str)、threads (int): 见MDFSignalAdapter。
        返回: 信号名→[(时间, 取值或None, 序号)]；顺带核对各批的时间先后与额度。异常: MDFError；断言失败。
        """
        paths = []
        for index, content in enumerate(contents):
            paths.append(self.root / f'f{index}.dat')
            paths[-1].write_bytes(content)
        made = tuple(SignalDefinition(name=name, source='m', field=MDFField(field).key if type(field) is str else field.key, dtype=SignalDType(dtype), unit='1', valid_for_ns=10 ** 9, **more)
                     for name, (field, dtype, more) in signals.items())
        spec = MDFSignalSpec('m', tuple(MDFSpec(path) for path in paths), TimebaseSpec('t', TimeType.RELATIVE, 'o'))
        adapter, found, last = MDFSignalAdapter(self.budget, spec, 's', made, backend=backend, threads=threads), {name: [] for name in signals}, None
        read = adapter.iter_batches(ReadRequest('s', tuple(signals), None, None, rows))
        for batch in read:
            self.assertLessEqual(sum(len(column.time_ns) for column in batch.series.values()), rows)
            for name, column in batch.series.items():
                times = column.time_ns.tolist()
                self.assertTrue(last is None or times[0] >= last, (name, times[0], last))
                kept = [column.labels[value] if column.labels else value for value in column.values.tolist()]
                found[name] += [(time, value if good else None, number) for time, value, good, number in zip(times, kept, column.valid.tolist(), column.sequence.tolist())]
            last = max((int(column.time_ns[-1]) for column in batch.series.values()), default=last)
        self.start = read.observed_start
        adapter.close()
        self.assertEqual(self.budget.ram_bytes, 0)
        return found

    def values(self, content: bytes, field: object, dtype: str = 'float64', **more: object) -> list:
        """只要取值。参数: content (bytes): 文件；field (object): 通道；dtype (str): 类型；more (object): 信号的其余字段。返回: 列表，无效为None；两种后端结果须相同。异常: 见read。"""
        both = [[value for _, value, _ in self.read([content], dict(x=(field, dtype, more)), backend=backend)['x']] for backend in ('numpy', 'reference')]
        self.assertEqual(*both)
        return both[0]

    def near(self, found: list, expected: list) -> None:
        """逐个比较，允许最后一位的差别。参数: found (list)、expected (list): 取值。返回: None。异常: 断言失败。"""
        self.assertEqual(len(found), len(expected))
        for index, (value, wanted) in enumerate(zip(found, expected)):
            if wanted is None or value is None:
                self.assertEqual((index, value), (index, wanted))
            else:
                self.assertAlmostEqual(value, wanted, delta=1e-12 * max(1, abs(wanted)), msg=str(index))

    def test_formulas(self):
        """线性、有理式、多项式、指数、对数、插值、最近点、范围表：等于按标准公式另算的结果；算不出的值无效。参数: 无。返回: None。异常: 断言失败。"""
        raw, times = [0, 1, 2, 3, 7, 200], list(range(6))
        rational = lambda x, p: (p[0] * x * x + p[1] * x + p[2]) / (p[3] * x * x + p[4] * x + p[5])
        table = [1, 10, 3, 30, 7, 20]
        joined = [10, 10, 20, 30, 20, 20]
        p6, p7 = [1.5, 2, 3, 0.25, 1, 2], [2.0, 0.5, -3.0, 0.0, 1.0, 1.5, -2.0]
        q7 = [0.0, 1.0, 900.0, 2.0, 0.5, 1.0, -4.0]
        cases = [
            (1, 0, [5.0, 0.5], [0.5 * x + 5 for x in raw]), (2, 9, [1, 2, 3, 0, 1, 1], [rational(x, [1, 2, 3, 0, 1, 1]) for x in raw]),
            (2, 9, [0, 1, 0, 0, 1, -2], [rational(x, [0, 1, 0, 0, 1, -2]) if x != 2 else None for x in raw]),
            (4, 1, table, joined), (5, 2, table, [10, 10, 10, 30, 20, 20]), (6, None, [1, 2, 11, 7, 100, 77, -1], [-1, 11, 11, -1, 77, -1]),
            (None, 6, p6, [(p6[1] - p6[3] * (x - p6[4] - p6[5])) / (p6[2] * (x - p6[4] - p6[5]) - p6[0]) for x in raw]),
            (None, 7, p7, [log(((x - p7[6]) * p7[5] - p7[2]) / p7[0]) / p7[1] for x in raw]), (None, 8, p7, [exp(((x - p7[6]) * p7[5] - p7[2]) / p7[0]) / p7[1] for x in raw]),
            (None, 7, q7, [log((q7[2] / (x - q7[6]) - q7[5]) / q7[3]) / q7[4] for x in raw])]
        for new, old, values, expected in cases:
            for version, kind in ((4, new), (3, old)):
                if kind is not None:
                    with self.subTest(version=version, kind=kind, values=values):
                        track = Track('g', times, [Item('x', 'u1', raw, rule=(kind, values))])
                        self.near(self.values((mdf4_file if version == 4 else mdf3_file)([track]), 'x'), expected)

    def test_float_ranges(self):
        """浮点通道的范围不含上限，整数通道含上限；上下限相同的一项两种都算在内。参数: 无。返回: None。异常: 断言失败。"""
        rule = (6, [0, 2, 10, 2, 4, 20, 6, 6, 30, -1])
        floats = mdf4_file([Track('g', [0, 1, 2, 3, 4, 5], [Item('x', 'f8', [0.0, 1.99, 2.0, 4.0, 6.0, 5.0], rule=rule)])])
        self.assertEqual(self.values(floats, 'x'), [10, 10, 20, -1, 30, -1])
        whole = mdf4_file([Track('g', [0, 1, 2, 3], [Item('x', 'i2', [2, 4, 5, 6], rule=rule)])])
        self.assertEqual(self.values(whole, 'x'), [10, 20, -1, 30])

    def test_integers_stay_integers(self):
        """没有换算、或系数是1偏移是0的整数保持整数，1至8个字节、两种字节序、正负都对；放不进声明类型的无效。参数: 无。返回: None。异常: 断言失败。"""
        for size in (1, 2, 3, 4, 8):
            for sign in 'ui':
                top = (1 << 8 * size - (sign == 'i')) - 1
                raw = [0, 1, top, top // 3] + ([-1, -top - 1] if sign == 'i' else [])
                for big in (False, True):
                    for rule in (None, (1, [0.0, 1.0])):
                        with self.subTest(size=size, sign=sign, big=big, rule=rule):
                            one = [Track('g', list(range(len(raw))), [Item('a', 'u1', [0] * len(raw)), Item('x', f'{sign}{size}', raw, big=big, rule=rule)])]
                            old = [Track('g', one[0].times, [one[0].items[0], Item('x', f'{sign}{size}', raw, big=big, rule=rule and (0, [0.0, 1.0]))])]
                            for content in (mdf4_file(one), mdf3_file(old), mdf3_file(old, order='>', mixed=2), mdf4_file(one, mixed=True)):
                                self.assertEqual(self.values(content, 'x', 'int64'), [value if value < 1 << 63 else None for value in raw])
                                self.assertEqual(self.values(content, 'x', 'uint64'), [value if value >= 0 else None for value in raw])

    def test_integer_conversions_of_the_signal(self):
        """整数通道另写了系数、偏移、方向或无效值时，不走“原样就是结果”的捷径。参数: 无。返回: None。异常: 断言失败。"""
        content = mdf4_file([Track('g', [0, 1, 2], [Item('x', 'i2', [3, -4, 7])])])
        self.assertEqual(self.values(content, 'x', 'int64'), [3, -4, 7])
        for more, expected in ((dict(input_unit='counts', offset=5), [8, 1, 12]), (dict(input_unit='counts', scale=2), [6, -8, 14]),
                               (dict(direction_factor=-1, input_sign_convention='in', sign_convention='out', scale=-1), [-3, 4, -7]), (dict(invalid_values=(7,)), [3, -4, None]),
                               (dict(valid_range=(0, 5)), [3, None, None])):
            with self.subTest(**more):
                self.assertEqual(self.values(content, 'x', 'int64', **more), expected)

    def test_floats(self):
        """两种浮点、两种字节序；非数无效。参数: 无。返回: None。异常: 断言失败。"""
        raw = [0.0, 1.5, -2.25, float('nan'), 1e30]
        for size in (4, 8):
            for big in (False, True):
                track = [Track('g', [0, 1, 2, 3, 4], [Item('x', f'f{size}', raw[:4] + ([2.0 ** 40] if size == 4 else [1e30]), big=big)])]
                for content in (mdf4_file(track), mdf3_file(track), mdf3_file(track, order='>', version=300)):
                    self.assertEqual(self.values(content, 'x'), [0.0, 1.5, -2.25, None, 2.0 ** 40 if size == 4 else 1e30])

    def test_value_tables(self):
        """取值表：取数值得原始值；取状态得文字；表以外的值按有没有“其余”的文字或换算处理。参数: 无。返回: None。异常: 断言失败。"""
        raw = [0, 1, 2, 5]
        state = MDFField('x', None, True)
        for rule, old, numbers, words, choices in (
                ((7, [0, 1, 2], ['off', 'on', 'error']), (11, [0, 1, 2], ['off', 'on', 'error']), raw, ['off', 'on', 'error', None], [(0, 'off'), (1, 'on'), (2, 'error')]),
                ((7, [0, 1], ['off', 'on', 'other']), None, raw, ['off', 'on', 'other', 'other'], [(0, 'off'), (1, 'on'), (2, 'other')]),
                ((7, [0, 1], ['off', 'on', rule_block(1, [10.0, 2.0])]), None, [10.0, 12.0, 14.0, 20.0], ['off', 'on', None, None], [(0, 'off'), (1, 'on')]),
                ((8, [0, 1, 3, 9], ['low', 'high', 'none']), (12, [0, 1, 3, 9], ['low', 'high', 'none']), raw, ['low', 'low', 'none', 'high'], [(0, 'low'), (1, 'high'), (2, 'none')])):
            for version, kind in ((mdf4_file, rule), (mdf3_file, old)):
                if kind is not None:
                    with self.subTest(rule=str(rule[:2]), version=version.__name__):
                        content = version([Track('g', [0, 1, 2, 3], [Item('x', 'u1', raw, rule=kind)])])
                        self.assertEqual(self.values(content, 'x', 'float64' if type(numbers[0]) is float else 'int64'), numbers)
                        self.assertEqual(self.values(content, state, 'enum', choices=tuple(choices)), words)
                        # 状态文字由配置给出，与文件里读出的文字表分别核对。
                        file = open_mdf(self.root / 'f0.dat', self.budget)
                        try:
                            self.assertEqual(ChannelIndex(file).find(state).rule.choices(), [list(item) for item in choices])
                        finally:
                            file.close()

    def test_text_channel(self):
        """通道本身是文字：按choices取。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [0, 1, 2], [Item('x', 's6', ['ON', 'OFF', '充电'])])]
        choices = (('ON', 'on'), ('充电', 'charging'))
        for content in (mdf4_file(track), mdf3_file(track)):
            self.assertEqual(self.values(content, 'x', 'enum', choices=choices), ['on', None, 'charging'])

    def test_invalid_bits(self):
        """文件标着无效的样本没有值，别的通道不受影响。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [0, 1, 2, 3], [Item('x', 'u1', [1, 2, 3, 4], invalid=(1, 3)), Item('y', 'u1', [5, 6, 7, 8]), Item('z', 'f8', [1.0, 2.0, 3.0, 4.0], invalid=(0,))])]
        for options in ({}, dict(mixed=True), dict(zipped=True)):
            found = self.read([mdf4_file(track, **options)], dict(x=('x', 'int64', {}), y=('y', 'int64', {}), z=('z', 'float64', {})))
            self.assertEqual([[value for _, value, _ in found[name]] for name in 'xyz'], [[1, None, 3, None], [5, 6, 7, 8], [None, 2.0, 3.0, 4.0]])

    def test_different_time_axes(self):
        """三个组各有各的时间轴，分批大小、混写、压缩、两种版本都不影响结果；同一时刻的样本不丢；几个文件按开始时刻接着读。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(4)
        def measurement(shift: int) -> list:
            """参数: shift (int): 取值的起点。返回: 三个组。异常: 无。"""
            fast = [index * 10 for index in range(120)]
            slow = [index * 100 for index in range(12)]
            odd = sorted(rng.randrange(1100) for _ in range(40))
            return [Track('fast', fast, [Item('a', 'u2', [shift + index for index in range(120)]), Item('b', 'i2', [-index for index in range(120)])]),
                    Track('slow', slow, [Item('c', 'f8', [shift + index / 4 for index in range(12)])]), Track('odd', odd, [Item('d', 'u1', [index % 200 for index in range(40)])])]
        parts = [measurement(0), measurement(500)]
        signals = {name: (name, 'float64' if name == 'c' else 'int64', {}) for name in 'abcd'}
        expected = {}
        for index, tracks in enumerate(parts):
            for track in tracks:
                for item in track.items:
                    expected.setdefault(item.name, []).extend((START + index * 10 ** 9 + time, value) for time, value in zip(track.times, item.values))
        for name, write in (('mdf4', lambda t, i: mdf4_file(t, start=START + i * 10 ** 9)), ('mixed', lambda t, i: mdf4_file(t, start=START + i * 10 ** 9, mixed=True, zipped=True)),
                            ('zipped', lambda t, i: mdf4_file(t, start=START + i * 10 ** 9, zipped=True)), ('mdf3', lambda t, i: mdf3_file(t, clock=f'22:13:2{i}')),
                            ('mdf3 mixed', lambda t, i: mdf3_file(t, clock=f'22:13:2{i}', mixed=1, order='>'))):
            for rows in (1, 3, 50, 65536):
                with self.subTest(name=name, rows=rows):
                    # 文件给的先后与开始时刻相反，结果按时间。
                    found = self.read([write(parts[1], 1), write(parts[0], 0)], signals, rows=rows, threads=2 if rows == 50 else 1)
                    self.assertEqual({key: [row[:2] for row in value] for key, value in found.items()}, expected)
                    self.assertTrue(all(len({row[2] for row in value}) == len(value) for value in found.values()))
                    self.assertEqual(self.start, START)

    def test_overlapping_files(self):
        """两个文件的时间交叠：报错，写明是哪个。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [0, 2 * 10 ** 9], [Item('x', 'u1', [1, 2])])]
        with self.assertRaisesRegex(MDFError, 'f1.dat: this file starts before f0.dat ends'):
            self.read([mdf4_file(track, start=START), mdf4_file(track, start=START + 10 ** 9)], dict(x=('x', 'int64', {})))
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_files_that_do_not_fit(self):
        """时间倒退（一批之内、两批之间）、几个文件里有的没有日期、后面的文件换了单位或状态表：都报错，不混着算。参数: 无。返回: None。异常: 断言失败。"""
        def made(times: list, unit: str = 'V', rule: 'tuple | None' = None, start: int = START) -> bytes:
            """一个文件，一个通道x。参数: times (list): 各样本的时间；unit (str)、rule (tuple | None): 单位与换算；start (int): 开始时刻。返回: 文件内容。异常: 无。"""
            return mdf4_file([Track('g', times, [Item('x', 'u1', [1] * len(times), unit, rule)])], start=start)
        x, table = dict(x=('x', 'float64', {})), (7, [0, 1], ['Off', 'On'])
        for times in ([0, 5, 3, 9], [0, 1, 9, 3, 4, 5]):
            for size in (1 << 20, 27):
                with self.subTest(times=times, size=size), mock.patch.object(mdf_blocks, 'BLOCK_BYTES', size), self.assertRaisesRegex(MDFError, 'time goes backwards in group 1 g'):
                    self.read([made(times)], x)
        later = START + 10 ** 9
        self.assertEqual(len(self.read([made([0, 5]), made([0, 5], start=later)], x)['x']), 4)
        with self.assertRaisesRegex(MDFError, 'f1.dat: the file has no start date'):
            self.read([made([0, 5]), made([0, 5], start=0)], x)
        for changed in (dict(unit='mV'), dict(rule=table)):
            with self.subTest(changed=changed), self.assertRaisesRegex(MDFError, 'f1.dat: channel x has another unit or another value table'):
                self.read([made([0, 5]), made([0, 5], start=later, **changed)], x)
        with self.assertRaisesRegex(MDFError, 'another value table'):
            self.read([made([0], rule=table), made([0], rule=(7, [0, 1], ['Off', 'Run']), start=later)], x)

    def test_finding_channels(self):
        """同名通道写组名或组号；找不到时列出相近的名字；换算不支持、没有时间通道时报错。参数: 无。返回: None。异常: 断言失败。"""
        tracks = [Track('one', [0], [Item('speed', 'u1', [1]), Item('odd', 'u1', [1], rule=(3, [], ['X + 1']))]), Track('two', [0], [Item('speed', 'u1', [2]), Item('Voltage', 'u1', [3])])]
        content = mdf4_file(tracks)
        self.assertEqual([self.values(content, MDFField('speed', where), 'int64') for where in ('one', 'two', 1, 2)], [[1], [2], [1], [2]])
        for field, message in ((MDFField('speed'), r'is in several groups \(1 one, 2 two\); write field: \{group: 1, channel: speed\}'), (MDFField('voltage'), 'no channel voltage; similar names: Voltage'),
                               (MDFField('speed', 'three'), "no group 'three'; the groups are: 1 one, 2 two"), (MDFField('speed', 9), 'no group 9'), (MDFField('odd'), 'converted with a text formula')):
            with self.subTest(field=str(field)), self.assertRaisesRegex(MDFError, message):
                self.values(content, field, 'int64')

    def test_old_channel_blocks(self):
        """旧版通道块：名字超过31个字时用长名字；字节位置分在两栏时相加。参数: 无。返回: None。异常: 断言失败。"""
        name = 'EngineCoolantTemperatureAtTheOutlet'
        track = [Track('g', [5, 6], [Item('x', 'u2', [1, 300]), Item(name, 'i1', [-3, 4])])]
        for options in (dict(), dict(extra=7), dict(extra=7, mixed=2), dict(extra=1, order='>')):
            with self.subTest(options=options):
                found = self.read([mdf3_file(track, **options)], dict(x=('x', 'int64', {}), y=(name, 'int64', {})))
                self.assertEqual(found, dict(x=[(START + 5, 1, 0), (START + 6, 300, 1)], y=[(START + 5, -3, 0), (START + 6, 4, 1)]))

    def test_old_files_that_are_not_complete(self):
        """旧版文件没有正常结束、数据不够长、不是MDF、记录编号写法不对：写明原因。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [5, 6], [Item('x', 'u2', [1, 300])])]
        good = mdf3_file(track)
        count = good.index(b'CG') + 22  # 通道组块里记录条数的位置。
        for content, message in ((b'UnFinMF ' + good[8:], 'this MDF 3 file was not closed properly'), (good[:count] + (10 ** 6).to_bytes(4, 'little') + good[count + 4:], 'the file declares 10000000 bytes of data here, but ends before that'),
                                 (b'MDX     ' + good[8:], 'not an MDF'), (mdf3_file(track, mixed=3), '3 record IDs per record are not valid')):
            with self.subTest(message=message), self.assertRaisesRegex(MDFError, message):
                self.read([content], dict(x=('x', 'int64', {})))

    def test_old_start_time(self):
        """旧版的开始时刻：文字日期加纳秒值的秒以下部分；日期写错当作没有日期；3.2以前没有纳秒值。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [5], [Item('x', 'u1', [1])])]
        for options, start in ((dict(start=START + 123456789), START + 123456789), (dict(start=START + 123456789 - 8 * 3600 * 10 ** 9), START + 123456789), (dict(start=START + 5 * 10 ** 9 + 7), START),
                               (dict(), START), (dict(version=300, start=START + 1), START), (dict(day='00:00:0000', start=START), 0), (dict(version=210, long_names=False), START)):
            with self.subTest(options=options):
                self.assertEqual(self.read([mdf3_file(track, **options)], dict(x=('x', 'int64', {})))['x'], [(start + 5, 1, 0)])


if __name__ == '__main__':
    unittest.main()
