"""按报文ID与通道筛选的单元测试（CAN-TOOLS-01/C1，BL-03）。

2026-12-15 | [school] liuyaoze。
输入: 测试内手写的ASC（带日期，含扩展帧、远程帧、错误帧、两个通道）与python-can写的BLF（含远程帧、错误帧、CAN FD帧与扩展帧）。
真值依据: 用原读取器逐帧读出输入，按本文件里独立写的规则（_expected_keep，不调用被测的FrameFilter）挑出应保留的帧，
    再与导出文件用原读取器读回的帧逐帧比较（通道、ID、扩展帧、帧型、数据），次序按归并先后。
覆盖: ID文字与范围的写法和报错；同格式（ASC→ASC、BLF→BLF，只改时间、照抄原行或原对象）与跨格式（BLF→ASC）三种写法；
    ids、exclude_ids、channels单独与组合；错误帧与CAN FD帧；清单记筛选条件与帧数；FilterSeen列出文件里的ID与通道。
"""

from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from chronaxis.core.models import Interval
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_frame_export import DirectRange, export_frames_directly
from chronaxis.results.frame_exports import FrameExportSpec
from chronaxis.results.frame_filter import FilterSeen, FrameFilter, parse_channels, parse_frame_filter, parse_id_ranges
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec

# 两个通道、标准帧与扩展帧、远程帧与错误帧；0x18FF00A2扩展帧与0xA2标准帧数值不同，0x1A2标准帧用于范围边界。
A_LINES = ['   0.001000 1  A1              Rx   d 2 01 02',
           '   0.002000 2  18FF00A2x       Tx   d 1 A2',
           '   0.003000 1  1A2             Rx   d 1 03',
           '   0.500000 1  A3              Rx   d 0',
           '   0.600000 2  ErrorFrame',
           '   1.000000 1  A4              Rx   r',
           '   1.750000 2  A1              Rx   d 3 05 05 05']


def _expected_keep(frame, ids=(), exclude=(), channels=()):
    """测试自己写的筛选规则（不调用被测代码），用作真值。

    参数: frame为原读取器的帧（通道从0起）；ids、exclude为((下限, 上限), ...)；channels为从1起的通道元组。
    返回: bool。异常: 无。规则见CAN-TOOLS-01计划第四节：错误帧没有ID，写了ids时不保留，exclude不去掉它。
    """
    if channels and frame.channel + 1 not in channels:
        return False
    if frame.is_error_frame:
        return not ids
    inside = lambda ranges: any(low <= frame.arbitration_id <= high for low, high in ranges)
    return (not ids or inside(ids)) and not inside(exclude)


def _identity(frame):
    """取帧的身份用于比较：通道（从1起）、ID、扩展帧、错误帧、远程帧、CAN FD、数据。参数: frame。返回: tuple。异常: 无。"""
    return (frame.channel + 1, frame.arbitration_id, frame.is_extended_id, frame.is_error_frame, frame.is_remote_frame,
            frame.is_fd, bytes(frame.data))


class FrameFilterParseTests(unittest.TestCase):
    """ID、通道与配置写法的读取和报错。"""

    def test_id_forms(self):
        """0x开头按十六进制、纯数字按十进制、“下限-上限”为范围，配置里也可直接写整数。"""
        self.assertEqual(parse_id_ranges(['0x1E5', '485', '0x100-0x1FF', 7, ' 0X7df '], '--id'),
                         ((0x1E5, 0x1E5), (485, 485), (0x100, 0x1FF), (7, 7), (0x7DF, 0x7DF)))

    def test_id_errors_name_the_item(self):
        """看不懂的写法（不带0x的十六进制）、下限大于上限、超出29位、布尔值都报错，并指出是第几项。"""
        for value, words in (('1E5', 'cannot read'), ('0x200-0x100', 'low end above its high end'), ('0x20000000', 'outside the frame ID range'), (True, 'must be an ID number')):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    parse_id_ranges(['0x1', value], '--id')
                self.assertIn('--id[1]', str(caught.exception))
                self.assertIn(words, str(caught.exception))

    def test_channels(self):
        """通道接受整数与数字文字，去重保序；0、负数与布尔值报错。"""
        self.assertEqual(parse_channels([2, '1', 2], '--channel'), (2, 1))
        for value in (0, -1, True, 'a'):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_channels([value], '--channel')

    def test_config_filter(self):
        """配置filter：三项都可省但至少写一项；不认识的键、不是列表的项按字段位置报错。"""
        where = '$.outputs.can_frames.filter'
        parsed = parse_frame_filter({'ids': ['0x100-0x1FF'], 'channels': [1]}, where)
        self.assertEqual(parsed, FrameFilter(((0x100, 0x1FF),), (), (1,)))
        self.assertEqual(parsed.to_record(), {'ids': ('0x100-0x1FF',), 'channels': (1,)})
        self.assertIsNone(parse_frame_filter(None, where))
        for value, place in (({}, where), ({'ids': '0x100'}, where + '.ids'), ({'ids': ['x']}, where + '.ids[0]'),
                             ({'id': [1]}, where)):
            with self.subTest(value=value):
                with self.assertRaises(PlanValidationError) as caught:
                    parse_frame_filter(value, where)
                self.assertTrue(str(caught.exception).startswith(place) or place in str(caught.exception))


class FrameFilterExportTests(unittest.TestCase):
    """直接导出按条件只写出要的帧；同格式照抄原行与原对象，跨格式由帧字段生成。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='frame-filter-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.serial = 0

    def asc(self, name, clock, lines):
        """写一份带日期的ASC。参数: name文件名；clock日期行时刻文字；lines数据行。返回: ASCSpec。异常: I/O错误。"""
        head = [f'date Fri Jul 3 {clock} am 2026', 'base hex  timestamps absolute', 'internal events logged',
                f'Begin Triggerblock Fri Jul 3 {clock} am 2026']
        path = self.root / name
        path.write_bytes('\r\n'.join(head + lines + ['End TriggerBlock']).encode('ascii') + b'\r\n')
        return ASCSpec(path)

    def blf(self, name, start, count):
        """用python-can写BLF：每11帧一轮，含远程帧、错误帧、CAN FD帧、扩展帧与不同通道的标准帧。
        参数: name文件名；start首帧时刻（秒）；count帧数。返回: BLFSpec。异常: 写文件错误。"""
        can, path = self.can, self.root / name
        with can.BLFWriter(str(path)) as writer:
            for index in range(count):
                time, kind = start + index * 0.001, index % 11
                if kind == 4:
                    message = can.Message(timestamp=time, arbitration_id=0x100, is_remote_frame=True, dlc=2, channel=0,
                                          is_extended_id=False)
                elif kind == 5:
                    message = can.Message(timestamp=time, is_error_frame=True, channel=1, is_extended_id=False)
                elif kind == 6:
                    message = can.Message(timestamp=time, arbitration_id=0x200, is_extended_id=False, is_fd=True, dlc=12,
                                          data=bytes(range(12)), channel=2)
                elif kind == 7:
                    message = can.Message(timestamp=time, arbitration_id=0x18FF0300, is_extended_id=True, dlc=8,
                                          data=bytes(range(8)), channel=1)
                else:
                    message = can.Message(timestamp=time, arbitration_id=0x300 + kind, is_extended_id=False, dlc=1,
                                          data=bytes((index % 256,)), channel=index % 3)
                writer.on_message_received(message)
        return BLFSpec(path)

    def export(self, files, format, frame_filter, seen=None):
        """跑一次整会话直接导出。参数: files文件声明；format目标格式；frame_filter筛选条件或None；seen为FilterSeen或None。
        返回: (导出目录, 清单dict, 结果)。异常: 引擎的异常。"""
        self.serial += 1
        place = self.root / 'out' / f'export-{self.serial}'
        budget = ResourceBudget()
        spec = FrameExportSpec(format, split=False, name='frames', frame_filter=frame_filter)
        results, _ = export_frames_directly(files, 'time_order', spec, [DirectRange.whole_session(Interval(0, 2**62), False, place)],
                                            budget, source='can', device_label='school', filter_seen=seen)
        self.assertEqual(budget.ram_bytes, 0)
        return place, json.loads((place / 'manifest.json').read_text(encoding='utf-8')), results[0]

    def read_back(self, path):
        """用原读取器读回导出文件里的帧身份。参数: path为导出的帧文件。返回: list。异常: 读取错误。"""
        budget = ResourceBudget()
        reader = (ASCRead(ASCSpec(path), budget, retain_original=False) if path.suffix == '.asc'
                  else BLFRead(BLFSpec(path), budget, retain_original=True))
        try:
            return [_identity(record.frame) for record in reader]
        finally:
            reader.close()

    def expected(self, files, **rules):
        """原读取器读输入、按归并先后排好，再按_expected_keep挑出应保留的帧。参数: files；rules为筛选规则。返回: list。异常: 无。"""
        found, budget = [], ResourceBudget()
        for number, spec in enumerate(files):
            reader = (ASCRead(spec, budget, retain_original=False) if type(spec) is ASCSpec
                      else BLFRead(spec, budget, retain_original=True))
            try:
                found += [(record.time_ns, number, position, record.frame) for position, record in enumerate(reader)]
            finally:
                reader.close()
        ordered = [item[3] for item in sorted(found, key=itemgetter(0, 1, 2))]
        return [_identity(frame) for frame in ordered if _expected_keep(frame, **rules)]

    def check(self, files, format, **rules):
        """导出并与真值逐帧比较，同时核对清单记的筛选条件与帧数。参数: files；format；rules。返回: 读回的帧。异常: 断言失败。"""
        frame_filter = FrameFilter(rules.get('ids', ()), rules.get('exclude', ()), rules.get('channels', ()))
        place, manifest, result = self.export(files, format, frame_filter)
        got = self.read_back(place / f'frames.{format}')
        want = self.expected(files, **rules)
        self.assertEqual(got, want)
        self.assertEqual((manifest['frames'], result.frames), (len(want), len(want)))
        self.assertEqual(manifest['filter'], json.loads(json.dumps(frame_filter.to_record())))
        return got

    def test_asc_same_format_ids_exclude_and_channels(self):
        """ASC→ASC照抄原行：按范围选（标准帧0xA1—0xA3与扩展帧不同值）、只按通道、先选后去；错误帧按规则保留或去掉。"""
        files = [self.asc('a.asc', '03:59:06.250', A_LINES)]
        kept = self.check(files, 'asc', ids=((0xA1, 0xA3),))
        self.assertEqual([item[1] for item in kept], [0xA1, 0xA3, 0xA1])
        kept = self.check(files, 'asc', channels=(2,))
        self.assertEqual([(item[1], item[3]) for item in kept], [(0x18FF00A2, False), (0, True), (0xA1, False)])
        self.check(files, 'asc', ids=((0xA1, 0x1A2),), exclude=((0xA4, 0xA4), (0x1A2, 0x1A2)))
        self.check(files, 'asc', exclude=((0xA1, 0xA1),))

    def test_blf_same_and_cross_format_with_special_frames(self):
        """BLF→BLF照抄原对象、BLF→ASC由帧字段生成：远程帧、CAN FD帧按ID与通道选，错误帧没有ID。两份文件按时间归并。"""
        files = [self.blf('a.blf', 1_700_000_000.0, 60), self.blf('b.blf', 1_700_000_000.0005, 60)]
        for format in ('blf', 'asc'):
            with self.subTest(format=format):
                kept = self.check(files, format, ids=((0x200, 0x200), (0x300, 0x305)))
                self.assertTrue(any(item[5] for item in kept))  # CAN FD帧0x200保留下来。
                self.check(files, format, channels=(2,))
                self.check(files, format, exclude=((0x100, 0x2FF),), channels=(2, 3))

    def test_nothing_left_and_seen_ids(self):
        """筛选后一帧都没有时导出照常结束（帧数0，是否报错由调用方决定）；FilterSeen列出文件里实际有的ID与通道。"""
        files = [self.asc('a.asc', '03:59:06.250', A_LINES)]
        seen = FilterSeen()
        _, manifest, result = self.export(files, 'asc', FrameFilter(((0x7FF, 0x7FF),)), seen)
        self.assertEqual((manifest['frames'], result.frames), (0, 0))
        self.assertEqual(seen.describe(), 'Frame IDs in the files: 0xA1, 0xA3, 0xA4, 0x1A2, 0x18FF00A2 (5 in all); channels: 1, 2')


class FrameFilterAnalysisTests(unittest.TestCase):
    """分析配置的报文导出写filter（CAN-TOOLS-01/C4）：直接导出与逐帧导出两条路径发布的结果相同，只写出要的报文。

    输入与两条路径的对照沿用test_direct_export_flow（两份带日期的小ASC，各8行：通道1的0x100四帧、0x1FF远程帧一帧、
    错误帧一帧，通道2扩展帧两帧）。手算：只要通道1的0x100时每份4帧，两份共8帧。
    """

    import test_direct_export_flow as flow
    setUp = flow.DirectExportFlowTests.setUp
    asc_rows, asc, blf, paths = (flow.DirectExportFlowTests.asc_rows, flow.DirectExportFlowTests.asc,
                                 flow.DirectExportFlowTests.blf, flow.DirectExportFlowTests.paths)
    config, run_once, tree = flow.DirectExportFlowTests.config, flow.DirectExportFlowTests.run_once, flow.DirectExportFlowTests.tree
    frames, compare, manifest = flow.DirectExportFlowTests.frames, flow.DirectExportFlowTests.compare, flow.DirectExportFlowTests.manifest
    # 这三个在原类里是静态方法，借过来时要重新包成静态方法。
    plain = staticmethod(flow.DirectExportFlowTests.plain)
    loose_sizes, index = staticmethod(flow.DirectExportFlowTests.loose_sizes), staticmethod(flow.DirectExportFlowTests.index)
    export_manifest, kept_lines = flow.DirectExportFlowTests.export_manifest, flow.DirectExportFlowTests.kept_lines

    def test_two_paths_agree(self):
        """ASC与BLF两种目标格式：两条路径的发布结果相同，导出清单记filter，帧数为手算的8。"""
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                raw = self.config(self.paths('asc'), target)
                raw['outputs']['can_frames']['filter'] = {'ids': ['0x100'], 'channels': [1]}
                _, new = self.compare(raw, kept=target == 'asc')
                exported = [json.loads(path.read_text(encoding='utf-8')) for name, path in self.tree(new[1]).items()
                            if name.endswith('/manifest.json') and '"can_frames"' in path.read_text(encoding='utf-8')]
                self.assertEqual([(item['frames'], item['filter']) for item in exported], [(8, {'ids': ['0x100'], 'channels': [1]})])
                if target == 'asc':
                    found = [name for name in self.tree(new[1]) if name.endswith('/frames.asc')]
                    kept = self.frames(self.tree(new[1])[found[0]])
                    self.assertEqual({(frame.channel, frame.arbitration_id) for _, frame, _ in kept}, {(0, 0x100)})

    def test_rebuilt_message_filtered_out_is_rejected(self):
        """重采样要重建的报文被filter筛掉时，运行前按规则位置报错，不白算。"""
        from chronaxis import AnalysisPlan
        raw = self.config(self.paths('asc'), 'asc')
        raw['outputs']['can_frames']['resampling'] = {'period': '0.5s', 'max_gap': '5s',
                                                      'messages': [{'frame_id': 256, 'continuous': ['Voltage']}]}
        raw['outputs']['can_frames']['filter'] = {'exclude_ids': ['0x100']}
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(raw)
        self.assertIn('$.outputs.can_frames.resampling.messages[0]', str(caught.exception))
        self.assertIn('is removed by filter', str(caught.exception))
        raw['outputs']['can_frames']['filter'] = {'ids': ['0x100']}
        AnalysisPlan.from_dict(raw)


if __name__ == '__main__':
    unittest.main()
