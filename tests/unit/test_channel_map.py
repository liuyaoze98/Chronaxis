"""CHANNEL-MERGE-01（BL-10）：分通道录制的文件合成一个文件——通道改号、时间挪动、按通道判断的交叠说明与inspect的“同时录制”。

2026-12-16 | [school] liuyaoze。用户确认的方案见Docs/Plans/CHANNEL-MERGE-01.md：转换命令--channel-map给某个文件改通道号、
--time-shift把某个文件整体挪动（配置写在paths的文件项里）；同格式照抄只改通道字段或通道数字；转换结束时按两份文件的通道
写说明或警告；inspect把交叠超过较短文件一半的两份文件当作同时录制。
夹具只在临时目录生成：两台“记录仪”各录一路、都记成通道1的A、B（BLF用python-can写，ASC写文本），时间交叠约2.85秒；
另有一份含通道1、2的C。真值依据: 输入帧本身（改号以后只有通道变，其余字段与时间不变）。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout

import numpy as np

from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.input_overview import overview, overview_text
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.channel_map import ChannelMap, ChannelState, channel_map_from_value, parse_channel_map_option
from chronaxis.results.direct_blf import rewrite_blf_objects
from chronaxis.results.direct_frames import FrameColumns, KIND_DATA, KIND_FD

BASE = 1_783_051_146.0  # 2026-07-03 03:59:06（整秒），与真实文件的日期相同。
DATE = 'Fri Jul 3 03:59:06.000 am 2026'
FIELDS = ('arbitration_id', 'is_extended_id', 'is_remote_frame', 'is_error_frame', 'dlc', 'is_fd', 'bitrate_switch', 'is_rx')


def asc_text(lines: list) -> str:
    """组成一份带日期的ASC全文。参数: lines (list): 帧行文字。返回: str。异常: 无。"""
    head = [f'date {DATE}', 'base hex  timestamps absolute', 'internal events logged', f'Begin Triggerblock {DATE}']
    return '\n'.join(head + lines + ['End TriggerBlock']) + '\n'


def channel_token(line: bytes) -> tuple:
    """拆出ASC帧行里的通道数字。参数: line (bytes): 一行（不含行尾）。返回: (时间之后、通道之前的字段, 通道int, 通道之后的字节)。异常: 无。"""
    parts = line.split(maxsplit=1)
    rest = parts[1]
    prefix = b''
    if rest.startswith(b'CANFD'):
        prefix, rest = b'CANFD', rest[5:].lstrip()
    digits = len(rest) - len(rest.lstrip(b'0123456789'))
    return prefix, int(rest[:digits]), rest[digits:]


class ChannelMapTests(unittest.TestCase):
    """改号写法、按批改号与BLF对象的通道字段。"""

    def test_parse_options_and_values(self):
        """命令行写法与配置写法：整份改号、逐通道改号；通道号超范围、写法不对报英文错误。参数: 无。返回: None。异常: 断言。"""
        self.assertEqual(parse_channel_map_option('B.blf=2', '--channel-map'), ('B.blf', None, 2))
        self.assertEqual(parse_channel_map_option('dir/B_*.blf:1=3', '--channel-map'), ('dir/B_*.blf', 1, 3))
        for text in ('B.blf', 'B.blf=x', 'B.blf=0', 'B.blf=256', '=2'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, '^--channel-map: '):
                parse_channel_map_option(text, '--channel-map')
        self.assertEqual(channel_map_from_value(2, 'w', 'l'), ChannelMap(2, (), 'l'))
        self.assertEqual(channel_map_from_value({'2': 4, 1: 3}, 'w', 'l').pairs, ((1, 3), (2, 4)))
        for value in (True, 0, 256, '2', {}, {'1': 300}, {'a': 2}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                channel_map_from_value(value, 'w', 'l')
        self.assertEqual(ChannelMap(2, (), 'l').words(), 'all frames -> channel 2')
        self.assertEqual(ChannelMap(None, ((1, 3), (2, 4)), 'l').words(), 'channel 1 -> 3, channel 2 -> 4')

    def test_state_changes_plain_and_special_frames(self):
        """一批帧里经典帧与规整的CAN FD帧换channel列，放了原帧的换原帧里的通道（原帧从0起）；整份改号的文件读到第二个通道时报错。
        参数: 无。返回: None。异常: 断言。"""
        from chronaxis.legacy.records import LegacyRawFrame
        fd = LegacyRawFrame(0.0, 0x123, False, False, False, 0, 8, bytes(8), True, True, False, False)
        special = np.array([None, fd], dtype=object)
        columns = FrameColumns(np.array([1, 0], dtype=np.uint32), np.array([0x100, 0], dtype=np.uint32),
                               np.zeros(2, dtype=np.uint8), np.array([1, 0], dtype=np.uint8), np.zeros((2, 8), dtype=np.uint8), special)
        kind = np.array([KIND_DATA, KIND_FD], dtype=np.uint8)
        state = ChannelState(ChannelMap(5, (), '--channel-map B.blf=5'), 'B.blf')
        moved = state.apply(kind, columns)
        self.assertEqual(int(moved.channel[0]), 5)
        self.assertEqual(moved.special[1].channel, 4)
        self.assertIsNone(moved.special[0])
        self.assertEqual(fd.channel, 0)  # 原帧不改。
        self.assertEqual((state.original, state.mapped), ({1}, {5}))
        two = FrameColumns(np.array([2], dtype=np.uint32), np.array([0x100], dtype=np.uint32), np.zeros(1, dtype=np.uint8),
                           np.ones(1, dtype=np.uint8), np.zeros((1, 8), dtype=np.uint8))
        with self.assertRaisesRegex(ValueError, r'--channel-map B\.blf=5 would put channels 1 and 2 of B\.blf on one channel'):
            state.apply(np.array([KIND_DATA], dtype=np.uint8), two)
        # 写法规整的CAN FD帧放在字段列里，与经典帧一样换channel列；没有映射的通道照旧。
        wide = FrameColumns(np.array([1, 2, 7], dtype=np.uint32), np.array([0x123] * 3, dtype=np.uint32), np.zeros(3, dtype=np.uint8),
                            np.array([15, 9, 1], dtype=np.uint8), np.ones((3, 64), dtype=np.uint8))
        moved = ChannelState(ChannelMap(None, ((1, 3), (7, 9)), 'l'), 'C.blf').apply(np.array([KIND_FD, KIND_FD, KIND_DATA], dtype=np.uint8), wide)
        self.assertEqual((moved.channel.tolist(), wide.channel.tolist(), moved.data.shape), ([3, 2, 9], [1, 2, 7], (3, 64)))
        pairs = ChannelState(ChannelMap(None, ((1, 3), (7, 9)), 'l'), 'C.blf')
        self.assertEqual(int(pairs.apply(kind[:1], columns.take(slice(0, 1))).channel[0]), 3)
        self.assertEqual(pairs.unused(), [(7, 9)])

    def test_blf_channel_field_widths(self):
        """照抄BLF对象时改通道：经典帧（类型1）通道占2字节，64字节CAN FD帧（类型101）只占1字节，其余字节不动。
        参数: 无。返回: None。异常: 断言。"""
        import struct
        objects = []
        for kind, body in ((1, struct.pack('<HBBL8s', 0x0201, 0, 1, 0x100, bytes(8))), (101, bytes([0x07, 0x55]) + bytes(70))):
            size = 32 + len(body)
            objects.append(struct.pack('<4sHHLL', b'LOBJ', 32, 1, size, kind) + struct.pack('<LHHQ', 2, 0, 0, 0) + body)
        buffer = np.frombuffer(b''.join(objects), dtype=np.uint8)
        start = np.array([0, len(objects[0])], dtype=np.int64)
        length = np.array([len(item) for item in objects], dtype=np.int64)
        rows, sizes = rewrite_blf_objects(buffer, start, length, np.array([5, 6], dtype=np.int64), np.array([300, 9], dtype=np.int64))
        data = rows.tobytes()
        self.assertEqual(struct.unpack_from('<H', data, 32)[0], 300)
        second = int(sizes[0])
        self.assertEqual(data[second + 32], 9)
        self.assertEqual(data[second + 33], 0x55)  # 类型101通道后面一个字节不动。
        self.assertEqual(struct.unpack_from('<Q', data, second + 24)[0], 6)


class ConvertChannelTests(unittest.TestCase):
    """经转换函数与命令行：改号写出、筛选、报错、时间挪动、配置文件、交叠说明与inspect。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='channel-map-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.count = 0

    def blf(self, name: str, start: float, channels=(0,), count: int = 30, folder: 'Path | None' = None,
            special: bool = True) -> Path:
        """写一份BLF：从BASE+start秒起每0.1秒一组帧；每组在各通道上各一帧，special为True时第一组另有远程帧、错误帧与CAN FD帧。
        参数: name (str)；start (float): 起始秒；channels (tuple): python-can通道（从0起）；count (int): 组数；folder (Path | None)；
            special (bool): 是否写远程帧、错误帧与CAN FD帧（报文CSV只能写经典帧，写CSV的用例不要它们）。
        返回: Path。异常: 写入错误。"""
        path = (folder or self.root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.can.BLFWriter(str(path)) as writer:
            for k in range(count):
                stamp = BASE + start + k / 10
                for channel in channels:
                    writer.on_message_received(self.can.Message(timestamp=stamp, arbitration_id=0x100 + channel,
                                                                is_extended_id=False, channel=channel, data=bytes([k, channel])))
                if k == 0 and special:
                    writer.on_message_received(self.can.Message(timestamp=stamp + 0.01, arbitration_id=0x200, is_remote_frame=True,
                                                                dlc=2, channel=channels[0]))
                    writer.on_message_received(self.can.Message(timestamp=stamp + 0.02, is_error_frame=True, channel=channels[0]))
                    writer.on_message_received(self.can.Message(timestamp=stamp + 0.03, arbitration_id=0x300, is_fd=True,
                                                                bitrate_switch=True, data=bytes(range(12)), channel=channels[0]))
        return path

    def frames(self, path: Path) -> list:
        """python-can读BLF。参数: path (Path)。返回: [(时间, 通道从1起, 其余字段, 数据)]。异常: 读取错误。"""
        with self.can.BLFReader(str(path)) as reader:
            return [(m.timestamp, m.channel + 1, tuple(getattr(m, f) for f in FIELDS), bytes(m.data)) for m in reader]

    def out(self) -> Path:
        """新的结果目录。参数: 无。返回: Path。异常: 无。"""
        self.count += 1
        return self.root / f'out-{self.count}'

    def pair(self) -> tuple:
        """两台记录仪各录一路、都记成通道1：A从0秒起，B从0.05秒起，各30组（交叠约2.85秒）。参数: 无。返回: (A, B)。异常: 写入错误。"""
        return self.blf('A.blf', 0.0), self.blf('B.blf', 0.05)

    def test_blf_merge_with_channel_map(self):
        """A、B都在通道1：给B改成通道2后合成一个文件，B的帧（含远程帧、错误帧、CAN FD帧）都到通道2，其余字段与时间不变；
        说明两份是同时录制的不同通道；不改号时警告两份都有通道1并给出改号写法。参数: 无。返回: None。异常: 断言。"""
        a, b = self.pair()
        result = convert_can_files([a, b], self.out(), name='all', merge=True, channel_map={'B.blf': 2})
        written = self.frames(result.files[0])
        expected = sorted([(t, 1, k, d) for t, _, k, d in self.frames(a)] + [(t, 2, k, d) for t, _, k, d in self.frames(b)],
                          key=lambda item: item[0])
        self.assertEqual([item[1:] for item in written], [item[1:] for item in expected])
        self.assertTrue(all(abs(x[0] - y[0]) < 1e-6 for x, y in zip(written, expected)))
        self.assertIn('A.blf and B.blf were recorded at the same time on different channels (A.blf: 1; B.blf: 2), '
                      'so their frames were sorted by time.', result.notes)
        self.assertEqual(result.details['channel_map'], [{'file': 'B.blf', 'map': 2}])
        self.assertIn('channel map    B.blf: all frames -> channel 2', result.record.read_text(encoding='utf-8'))
        plain = convert_can_files([a, b], self.out(), name='all', merge=True)
        warning = [note for note in plain.notes if 'both have frames on channel 1' in note]
        self.assertEqual(len(warning), 1)
        self.assertIn('--channel-map B.blf=2', warning[0])
        self.assertFalse(any('overlaps the previous file' in note for note in plain.notes))

    def test_asc_copy_changes_only_the_channel_number(self):
        """ASC照抄：经典帧、远程帧、错误帧、CAN FD帧的行只换通道数字，通道之后的字节（含行尾的Length…）一个不变；
        1改成12时加宽一格，12改成3时前面补空格；读回的通道为新号。参数: 无。返回: None。异常: 断言。"""
        lines = ['   0.000000 1  100             Rx   d 2 01 02  Length = 100 BitCount = 50 ID = 256',
                 '   0.100000 1  200             Rx   r',
                 '   0.200000 1  ErrorFrame',
                 '   0.300000 CANFD   1 Rx 123 1 0 8 8 11 22 33 44 55 66 77 88',
                 '   2.000000 1  101             Rx   d 1 05']
        wide = ['   0.000000 12 100             Rx   d 2 01 02  Length = 100 BitCount = 50 ID = 256',
                '   0.100000 12 200             Rx   r',
                '   0.200000 12 ErrorFrame',
                '   0.300000 CANFD  12 Rx 123 1 0 8 8 11 22 33 44 55 66 77 88',
                '   2.000000 12 101             Rx   d 1 05']
        (self.root / 'A.asc').write_text(asc_text(lines), encoding='ascii')
        (self.root / 'C.asc').write_text(asc_text(wide), encoding='ascii')
        for name, new in (('A.asc', 12), ('C.asc', 3)):
            with self.subTest(name=name):
                result = convert_can_files(self.root / name, self.out(), name='x', channel_map={name: new})
                original = [line for line in (self.root / name).read_bytes().splitlines() if line[:3] == b'   ']
                written = [line for line in result.files[0].read_bytes().splitlines()
                           if line.split() and line.split()[0][:1].isdigit()]
                self.assertEqual(len(written), len(lines))
                for before, after in zip(original, written):
                    old, new_ = channel_token(before), channel_token(after)
                    self.assertEqual((new_[0], new_[1], new_[2]), (old[0], new, old[2]))
        widened = convert_can_files(self.root / 'A.asc', self.out(), name='x', channel_map={'A.asc': 12}).files[0].read_text()
        self.assertIn(' 12  100 ', widened)

    def test_cross_format_csv_filter_and_per_channel_maps(self):
        """跨格式（BLF写ASC、ASC写BLF）与报文CSV用新号；按通道筛选看改号以后的通道；两个通道的文件逐通道改号；
        整份改号的文件有两个通道时报错；写了没用上的改号写警告。参数: 无。返回: None。异常: 断言。"""
        a, b = self.pair()
        asc = convert_can_files([a, b], self.out(), name='all', merge=True, format='asc', channel_map=['B.blf=2']).files[0]
        rows = [line.split() for line in asc.read_text().splitlines() if line.split() and line.split()[0][:1].isdigit()]
        self.assertEqual({row[2] if row[1] == 'CANFD' else row[1] for row in rows}, {'1', '2'})
        back = convert_can_files(asc, self.out(), name='back', format='blf', channel_map={'all.asc': {2: 7}}).files[0]
        self.assertEqual({item[1] for item in self.frames(back)}, {1, 7})
        import csv as csv_module
        from chronaxis.results.direct_csv import CSV_ENCODING
        plain = [self.blf('A_plain.blf', 0.0, special=False), self.blf('B_plain.blf', 0.05, special=False)]
        table = convert_can_files(plain, self.out(), name='all', merge=True, format='csv', channel_map={'B_plain.blf': 2}).files[0]
        with table.open(encoding=CSV_ENCODING, newline='') as stream:
            column = [row[1] for row in list(csv_module.reader(stream))[1:]]
        self.assertEqual(set(column), {'1', '2'})
        only = convert_can_files([a, b], self.out(), name='only', merge=True, channels=[2], channel_map={'B.blf': 2}).files[0]
        self.assertEqual(len(self.frames(only)), len(self.frames(b)))
        c = self.blf('C.blf', 0.0, channels=(0, 1))
        mapped = convert_can_files(c, self.out(), name='c', channel_map=['C.blf:1=3', 'C.blf:2=4', 'C.blf:7=9'])
        self.assertEqual({item[1] for item in self.frames(mapped.files[0])}, {3, 4})
        self.assertIn('Warning: C.blf has no frames on channel 7, so the mapping channel 7 -> 9 was not used.', mapped.notes)
        output = self.out()
        with self.assertRaisesRegex(ValueError, 'would put channels 1 and 2 of C.blf on one channel'):
            convert_can_files(c, output, name='c', channel_map={'C.blf': 5})
        self.assertEqual(list(output.iterdir()), [])

    def test_file_names_paths_and_wildcards(self):
        """文件写文件名、路径或通配符；对不上、同名文件没写路径、同一文件写了两次改号时报错（英文）。参数: 无。返回: None。异常: 断言。"""
        a = self.blf('A.blf', 0.0)
        b1, b2 = self.blf('B_1.blf', 3.0, folder=self.root / 'b'), self.blf('B_2.blf', 6.0, folder=self.root / 'b')
        result = convert_can_files([a, b1, b2], self.out(), name='all', merge=True, channel_map={'B_*.blf': 2})
        self.assertEqual([item['file'] for item in result.details['channel_map']], ['B_1.blf', 'B_2.blf'])
        same = self.blf('A.blf', 9.0, folder=self.root / 'other')
        with self.assertRaisesRegex(PlanValidationError, r'A\.blf matches 2 input files'):
            convert_can_files([a, same], self.out(), name='{source}', channel_map={'A.blf': 2})
        convert_can_files([a, same], self.out(), name='x', merge=True, channel_map={str(same): 2})
        with self.assertRaisesRegex(PlanValidationError, "no input file matches 'Z.blf'"):
            convert_can_files(a, self.out(), name='x', channel_map={'Z.blf': 2})
        with self.assertRaisesRegex(PlanValidationError, 'more than one channel mapping'):
            convert_can_files(a, self.out(), name='x', channel_map=['A.blf=2', 'A.blf:1=3'])
        with self.assertRaisesRegex(PlanValidationError, '--channel-map'):
            convert_can_files(a, self.out(), name='x', channel_map=['A.blf=300'])

    def test_time_shift(self):
        """--time-shift：纯BLF与带日期的ASC都把这个文件的写出时间整体挪动；转换记录写出挪了多少；写法不对、同一文件两次报错。
        参数: 无。返回: None。异常: 断言。"""
        a, b = self.pair()
        result = convert_can_files([a, b], self.out(), name='all', merge=True, channel_map={'B.blf': 2}, time_shift=['B.blf=+1.5s'])
        written = self.frames(result.files[0])
        first_b = min(t for t, channel, _, _ in written if channel == 2)
        self.assertAlmostEqual(first_b - (BASE + 0.05), 1.5, delta=1e-6)
        self.assertAlmostEqual(min(t for t, channel, _, _ in written if channel == 1), BASE, delta=1e-6)
        self.assertEqual(result.details['time_shift'], [{'file': 'B.blf', 'shift_ns': 1_500_000_000}])
        self.assertIn('time shift     B.blf: +1.500000 s', result.record.read_text(encoding='utf-8'))
        (self.root / 'A.asc').write_text(asc_text(['   0.000000 1  100             Rx   d 1 01']), encoding='ascii')
        moved = convert_can_files(self.root / 'A.asc', self.out(), name='x', time_shift={'A.asc': '-250ms'})
        self.assertIn('date Fri Jul 03 03:59:05.750 am 2026', moved.files[0].read_text())
        with self.assertRaisesRegex(PlanValidationError, 'more than one time shift'):
            convert_can_files(a, self.out(), name='x', time_shift={'A.blf': '1s', 'A*.blf': '2s'})
        with self.assertRaisesRegex(PlanValidationError, 'FILE=TIME'):
            convert_can_files(a, self.out(), name='x', time_shift=['1s'])

    def test_conversion_file_items(self):
        """转换配置文件：channel_map、time_shift写在paths的文件项里，目录项作用于其中每个文件；分析配置不接受这两项；
        用配置文件时命令行不能再写--channel-map。参数: 无。返回: None。异常: 断言。"""
        import json
        a = self.blf('A.blf', 0.0)
        self.blf('B_1.blf', 0.05, folder=self.root / 'b')
        self.blf('B_2.blf', 3.05, folder=self.root / 'b')
        config = self.root / 'convert.json'
        config.write_text(json.dumps(dict(
            sources=[dict(paths=[str(a), dict(path=str(self.root / 'b'), channel_map=2, time_shift='1s')])],
            outputs=dict(can_frames=dict(name='all', split=False)))), encoding='utf-8')
        result = convert_can_files(config, self.out())
        self.assertEqual({item[1] for item in self.frames(result.files[0])}, {1, 2})
        self.assertEqual([item['file'] for item in result.details['time_shift']], ['B_1.blf', 'B_2.blf'])
        with self.assertRaises(PlanValidationError):
            AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='x'), signals=[],
                                        sources=[dict(paths=[dict(path=str(a), channel_map=2)])]))
        with self.assertRaisesRegex(PlanValidationError, '--channel-map'):
            convert_can_files(config, self.out(), channel_map={'A.blf': 3})
        bad = self.root / 'bad.json'
        bad.write_text(json.dumps(dict(sources=[dict(source_type='can_blf', paths=[dict(path=str(a), time_shift='1s')])],
                                       outputs=dict(can_frames=dict(name='x')))), encoding='utf-8')
        with self.assertRaisesRegex(PlanValidationError, 'time_shift needs source_type asc_or_blf'):
            convert_can_files(bad, self.out())

    def test_move_to_follow_hint_and_cli(self):
        """同时录制的不同通道选了move_to_follow：照常挪动并写“挪了超过1秒”的警告，另提示改用merge_by_time；
        命令行--channel-map、--time-shift与文本摘要。参数: 无。返回: None。异常: 断言。"""
        a, b = self.pair()
        result = convert_can_files([a, b], self.out(), name='all', merge=True, file_merge='move_to_follow', channel_map={'B.blf': 2})
        self.assertTrue(any('more than 1 s' in note for note in result.notes))
        self.assertIn('A.blf and B.blf have no channel in common. If they were recorded at the same time on different channels, '
                      'use merge_by_time, which keeps their times.', result.notes)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'convert', str(a), str(b), '--merge', '--name', 'all', '--output', str(self.out()),
                         '--channel-map', 'B.blf=2', '--time-shift', 'B.blf=-10ms'])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn('channel map    B.blf: all frames -> channel 2', out.getvalue())
        self.assertIn('time shift     B.blf: -0.010000 s', out.getvalue())

    def test_inspect_same_time(self):
        """inspect：A、B交叠超过较短一份的一半，当作同时录制——列出两边的通道、两边都有的ID与改号写法，不写交叠警告，
        不给move_to_follow的平移量；通道不同时说明合并后分得开。参数: 无。返回: None。异常: 断言。"""
        a, b = self.pair()
        report = overview([a, b])
        volumes = report['volumes']
        self.assertEqual(len(volumes['same_time']), 1)
        item = volumes['same_time'][0]
        self.assertEqual((item['files'], item['channels'], item['shared_channels'], item['free_channel']),
                         (['A.blf', 'B.blf'], [[1], [1]], [1], 2))
        self.assertFalse(any('overlaps the previous file' in note for note in volumes['notes']))
        self.assertTrue(volumes['move_to_follow']['skipped'])
        text = overview_text(report)
        self.assertIn('A.blf and B.blf were recorded at the same time', text)
        self.assertIn('--channel-map B.blf=2', text)
        self.assertIn('move_to_follow is not suggested', text)
        c = self.blf('C.blf', 0.05, channels=(1,))
        apart = overview_text(overview([a, c]))
        self.assertIn('A.blf uses channel 1 and C.blf uses channel 2, so they stay apart when merged', apart)


if __name__ == '__main__':
    unittest.main()
