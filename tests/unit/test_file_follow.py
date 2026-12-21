"""VOLUME-JOIN-01（BL-07）：file_merge: move_to_follow——后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒。

用户2026-12-15确认取值strict_validation、merge_by_time、move_to_follow，删去auto，不写时默认merge_by_time；
做不到按时间排的情况（多来源、批量任务、decode_scope: all）没写时报错；move_to_follow不加限制，超出建议条件写英文警告。
本模块核对：只读首尾取首末帧（与逐条读全文件一致，BLF最后一帧跨数据块时也对）、平移量与警告、经公共运行入口与转换命令的结果，
以及旧取值、没写时的报错。夹具只在临时目录生成：DBC一个16位功率信号（W）；报文每0.1秒一帧、功率10W。
"""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError
from chronaxis.sources.asc import ASCSpec
from chronaxis.sources.blf import BLFSpec
from chronaxis.sources.file_follow import FOLLOW_GAP_NS, file_edges, move_to_follow, read_edges, seconds_text
from chronaxis.sources.file_merge_auto import decide_file_merge

DBC = '\n'.join(['VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: X', '',
                 'BO_ 256 P: 8 X', ' SG_ Power : 0|16@1+ (1,0) [0|65535] "W" X', '',
                 'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;', 'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
                 'BA_ "GenMsgCycleTime" BO_ 256 100;', ''])
BASE = 1700000000.0  # 整秒开始，文件头日期没有小数秒（与CANoe分卷相同）。
STEP_NS = 10**8  # 帧间隔0.1秒。
NOISE_NS = 1000  # python-can写BLF时用浮点秒减开始时刻再截成纳秒，帧时间带几百纳秒以内的尾数；比较时留1微秒。


def asc_text(date, times):
    """组成一份ASC全文。参数: date (str | None): date行日期文字，None为不写日期；times (list): 各帧行时间（秒）。
    返回: str。异常: 无。"""
    lines = ([f'date {date}'] if date else []) + ['base hex  timestamps absolute', 'internal events logged']
    lines += [f'   {value:.6f} 1  100             Rx   d 8 0A 00 00 00 00 00 00 00' for value in times]
    return '\n'.join(lines) + '\n'


class FileFollowTests(unittest.TestCase):
    """首末帧读取、平移量与警告、公共运行入口、转换命令与配置报错。"""

    def setUp(self):
        """建立临时目录并写DBC。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='file-follow-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'p.dbc').write_text(DBC, encoding='utf-8')

    def blf(self, name, start, count=11, base=BASE):
        """写一份BLF：从base+start秒起每0.1秒一帧、10W。
        参数: name (str): 文件名；start (float): 起始秒；count (int): 帧数；base (float): 时间零点（秒）。
        返回: Path。异常: 写入错误。"""
        path = self.root / name
        with self.can.BLFWriter(str(path)) as writer:
            for k in range(count):
                writer.on_message_received(self.can.Message(timestamp=base + start + k / 10, arbitration_id=256,
                                                            is_extended_id=False, channel=0, data=bytes([10]) + bytes(7)))
        return path

    def asc(self, name, date, times):
        """写一份ASC。参数: name (str): 文件名；date (str | None): date行文字；times (list): 行时间。返回: Path。异常: 写入错误。"""
        path = self.root / name
        path.write_text(asc_text(date, times), encoding='utf-8')
        return path

    def run_energy(self, paths, **source):
        """经公共运行入口求10W功率的积分（J）。
        参数: paths (list): 文件或{path, offset}；source (dict): 来源附加字段。
        返回: (积分值, 运行清单的file_merge_notes)。异常: 计划或运行错误传播。"""
        config = dict(config_version=4, dataset=dict(name='follow'),
                      sources=[dict(paths=[str(p) if isinstance(p, Path) else p for p in paths],
                                    dbc_by_channel={'1': str(self.root / 'p.dbc')}, **source)],
                      signals=[dict(name='power', field=dict(frame_id=256, signal='Power'))],
                      calculations=[dict(name='energy', operation='integral', expr='power', unit='J')])
        result = AnalysisRunner().run(AnalysisPlan.from_dict(config), work_dir=self.root / f'run-{len(list(self.root.iterdir()))}')
        try:
            value = list(result.iter_calculations())[0].value
            notes = result.metadata.file_merge_notes
        finally:
            result.close()
        return value, notes

    def test_blf_edges_match_full_read_across_containers(self):
        """一万帧的BLF分在几个数据块里、最后一块从半个对象开始：只读首尾与逐条读全文件的首末帧相差不到1微秒
        （逐条读带读取库浮点秒的舍入）。参数: 无。返回: None。异常: 断言。"""
        spec = BLFSpec(self.blf('big.blf', 0, count=10000))
        fast, full = file_edges(spec), read_edges(spec)
        self.assertEqual(fast.anchor_ns, full.anchor_ns)
        self.assertLess(abs(fast.first_ns - full.first_ns), NOISE_NS)
        self.assertLess(abs(fast.last_ns - full.last_ns), NOISE_NS)
        self.assertAlmostEqual(fast.last_ns - fast.first_ns, 9999 * STEP_NS, delta=NOISE_NS)

    def test_asc_edges_and_empty_blf(self):
        """ASC只读首尾的首末帧与逐条读相同；没有报文的BLF首末帧为None。参数: 无。返回: None。异常: 断言。"""
        spec = ASCSpec(self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', [k / 10 for k in range(11)]))
        fast, full = file_edges(spec), read_edges(spec)
        self.assertEqual((fast.first_ns, fast.last_ns), (full.first_ns, full.last_ns))
        self.assertEqual(fast.last_ns - fast.first_ns, 10 * STEP_NS)
        empty = BLFSpec(self.blf('empty.blf', 0, count=0))
        self.assertIsNone(file_edges(empty).first_ns)

    def test_shifts_and_warnings(self):
        """三卷：第2卷与第1卷交叠0.4秒（往后挪0.400001秒），第3卷与第2卷相隔0.5秒（往前挪，写警告），
        第4卷开头早3秒（挪超过1秒，写警告）；挪后每卷第一帧都在前一卷最后一帧之后1微秒。参数: 无。返回: None。异常: 断言。"""
        specs = (BLFSpec(self.blf('a.blf', 0)), BLFSpec(self.blf('b.blf', 0.6)), BLFSpec(self.blf('c.blf', 2.1)),
                 BLFSpec(self.blf('d.blf', 0)))
        result = move_to_follow(specs)
        for shift, expected in zip(result.shifts, (0, 400_001_000, -99_998_000, 3_000_003_000)):
            self.assertAlmostEqual(shift, expected, delta=NOISE_NS)
        self.assertRegex(result.notes[0], r'^move_to_follow: b\.blf moved by \+0\.400\d{3} s$')
        self.assertTrue(any('c.blf was moved earlier' in item for item in result.warnings))
        self.assertTrue(any('d.blf was moved later by 3.000' in item and 'more than 1 s' in item for item in result.warnings))
        edges = [file_edges(item) for item in result.inputs]
        for previous, current in zip(edges, edges[1:]):
            self.assertEqual(current.first_ns - previous.last_ns, FOLLOW_GAP_NS)
        # 再算一次（输入已平移）每卷平移量都为0：运行开始的这一步可以重复执行。
        self.assertEqual(move_to_follow(result.inputs).shifts, (0, 0, 0, 0))
        self.assertEqual(seconds_text(-1_500_000), '-0.001500 s')

    def test_fraction_and_undated_warnings(self):
        """文件开头时间有小数秒、ASC没有日期时照样平移并写警告。参数: 无。返回: None。异常: 断言。"""
        fraction = (BLFSpec(self.blf('a.blf', 0, base=BASE + 0.25)), BLFSpec(self.blf('b.blf', 0.6, base=BASE + 0.25)))
        self.assertTrue(any('fractions of a second' in item for item in move_to_follow(fraction).warnings))
        undated = (ASCSpec(self.asc('a.asc', None, [k / 10 for k in range(11)])),
                   ASCSpec(self.asc('b.asc', None, [k / 10 for k in range(11)])))
        result = move_to_follow(undated)
        self.assertEqual(result.shifts, (0, 10**9 + FOLLOW_GAP_NS))
        self.assertTrue(any('b.asc has no date' in item for item in result.warnings))
        self.assertEqual(result.inputs[1].offset_ns, result.inputs[1].file_offset_ns)

    def test_asc_whole_second_date_has_no_fraction_warning(self):
        """BUG-ASC-004：CANoe的ASC日期行总写3位毫秒；.000算整秒，不写“小数秒”警告，.250才写（与BLF按数值判断一致）。
        两卷各有11帧；只核对有没有“小数秒”警告，其余平移警告与本缺陷无关。参数: 无。返回: None。异常: 断言。"""
        whole = (ASCSpec(self.asc('w1.asc', 'Fri Jul 3 03:59:06.000 pm 2026', [k / 10 for k in range(11)])),
                 ASCSpec(self.asc('w2.asc', 'Fri Jul 3 03:59:16.000 pm 2026', [k / 10 for k in range(11)])))
        warnings = move_to_follow(whole).warnings
        self.assertFalse(any('fractions of a second' in item for item in warnings), warnings)
        self.assertEqual(len(move_to_follow(whole).notes), 1)
        fraction = (ASCSpec(self.asc('f1.asc', 'Fri Jul 3 03:59:06.250 pm 2026', [k / 10 for k in range(11)])),
                    ASCSpec(self.asc('f2.asc', 'Fri Jul 3 03:59:16.250 pm 2026', [k / 10 for k in range(11)])))
        self.assertTrue(any('the start time of f2.asc has fractions of a second' in item
                            for item in move_to_follow(fraction).warnings))

    def test_run_matches_manual_offset(self):
        """交叠0.4秒的两卷：move_to_follow的积分与strict_validation加手写offset相同，运行清单写出平移量。
        参数: 无。返回: None。异常: 断言。"""
        paths = [self.blf('a.blf', 0), self.blf('b.blf', 0.6)]
        shift = move_to_follow((BLFSpec(paths[0]), BLFSpec(paths[1]))).shifts[1]
        moved, notes = self.run_energy(paths, file_merge='move_to_follow')
        manual, _ = self.run_energy([str(paths[0]), dict(path=str(paths[1]), offset=f'{Decimal(shift).scaleb(-9)}s')],
                                    file_merge='strict_validation')
        self.assertEqual(moved, manual)
        self.assertIn(f'move_to_follow: b.blf moved by {seconds_text(shift)}', notes)
        # 默认merge_by_time按时间排，结果与move_to_follow不同（交叠部分交替出现）。
        default, _ = self.run_energy(paths)
        self.assertNotEqual(default, moved)

    def test_execution_choice(self):
        """move_to_follow平移后各文件不交叠，BLF与ASC都按给出的先后接续读取（concatenate），能否按时间排不影响；
        显示给用户的取值都是move_to_follow。参数: 无。返回: None。异常: 断言。"""
        blf = (BLFSpec(self.blf('a.blf', 0)), BLFSpec(self.blf('b.blf', 0.6)))
        decision = decide_file_merge(blf, 'move_to_follow')
        self.assertEqual((decision.file_merge, decision.choice), ('concatenate', 'move_to_follow'))
        self.assertEqual(decide_file_merge(blf, 'move_to_follow', time_order_allowed=False, blocked_reason='test').file_merge,
                         'concatenate')
        times = [k / 10 for k in range(11)]
        asc = (ASCSpec(self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', times)),
               ASCSpec(self.asc('b.asc', 'Fri Jul 3 03:59:06.000 am 2026', times)))
        self.assertEqual(decide_file_merge(asc, 'move_to_follow').file_merge, 'concatenate')

    def test_in_order_blf_reads_only_used_frames(self):
        """asc_or_blf来源按先后读纯BLF文件时，只为要用的报文建完整记录（VOLUME-JOIN-01）：两份文件各有11帧要用的功率报文
        和11帧不用的另一路报文，建完整记录的次数等于22（不是44）；积分与按can_blf来源读取相同。
        参数: 无。返回: None。异常: 断言。"""
        from unittest import mock
        import chronaxis.sources.blf as blf_module
        paths = []
        for name, start in (('a.blf', 0.0), ('b.blf', 1.1)):
            path = self.root / name
            with self.can.BLFWriter(str(path)) as writer:
                for k in range(11):
                    stamp = BASE + start + k / 10
                    writer.on_message_received(self.can.Message(timestamp=stamp, arbitration_id=256, is_extended_id=False,
                                                                channel=0, data=bytes([10]) + bytes(7)))
                    # 不用的报文排在两帧功率报文中间，按先后读时也必须照样核对时间先后。
                    writer.on_message_received(self.can.Message(timestamp=stamp + 0.05, arbitration_id=512,
                                                                is_extended_id=False, channel=0, data=bytes(8)))
            paths.append(path)
        with mock.patch.object(blf_module, '_frame', wraps=blf_module._frame) as built:
            value, _ = self.run_energy(paths, source_type='asc_or_blf', file_merge='strict_validation')
        self.assertEqual(built.call_count, 22)
        legacy, _ = self.run_energy(paths, source_type='can_blf', file_merge='strict_validation')
        self.assertEqual(value, legacy)

    def test_config_values(self):
        """旧取值报错并提示新名字；auto已删去；没写时多来源报错并提示另外两种接法。参数: 无。返回: None。异常: 断言。"""
        paths = [self.blf('a.blf', 0), self.blf('b.blf', 1.5)]
        with self.assertRaisesRegex(PlanValidationError, "'time_order' was renamed to 'merge_by_time'"):
            self.run_energy(paths, file_merge='time_order')
        with self.assertRaisesRegex(PlanValidationError, "'auto' was removed"):
            self.run_energy(paths, file_merge='auto')
        source = lambda name: dict(name=name, paths=[str(p) for p in paths], dbc_by_channel={'1': str(self.root / 'p.dbc')})
        config = dict(config_version=4, dataset=dict(name='two'), sources=[source('a'), source('b')],
                      signals=[dict(name='power', source='a', field=dict(frame_id=256, signal='Power'))],
                      calculations=[dict(name='energy', operation='integral', expr='power', unit='J')])
        report = AnalysisRunner().validate(AnalysisPlan.from_dict(config))
        self.assertTrue(any('file_merge is not set' in item and 'move_to_follow' in item for item in report.errors))
        # 直接调用判断时，不能按时间排的情况同样报错。
        with self.assertRaisesRegex(ValueError, 'Write file_merge: strict_validation'):
            decide_file_merge(tuple(BLFSpec(p) for p in paths), 'unset', time_order_allowed=False, blocked_reason='test')

    def test_convert_and_inspect(self):
        """转换命令--file-merge move_to_follow：合成一个文件，第2卷的帧整体后移，转换记录写取值与平移量；
        inspect的分卷一节给出平移量。参数: 无。返回: None。异常: 断言。"""
        from chronaxis.can_convert import convert_can_files
        from chronaxis.input_overview import overview
        paths = [self.blf('a.blf', 0), self.blf('b.blf', 0.6)]
        result = convert_can_files([str(item) for item in paths], self.root / 'out', name='joined', merge=True,
                                   file_merge='move_to_follow')
        self.assertEqual(result.file_merge, 'move_to_follow')
        self.assertTrue(any(note.startswith('move_to_follow: b.blf moved by +0.400') for note in result.notes))
        output = result.details['outputs'][0]
        self.assertAlmostEqual(output['last_ns'] - output['first_ns'], 2 * 10**9 + FOLLOW_GAP_NS, delta=NOISE_NS)
        report = overview([str(item) for item in paths])
        volumes = report['volumes']
        self.assertEqual(volumes['files'][0]['move_to_follow_s'], '0')
        self.assertAlmostEqual(int(Decimal(volumes['files'][1]['move_to_follow_s']).scaleb(9)), 400_001_000, delta=NOISE_NS)
        self.assertEqual(volumes['file_merge'], 'merge_by_time')
        json.dumps(report)


if __name__ == '__main__':
    unittest.main()
