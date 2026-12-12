"""FIX-RIGID-01/B：file_merge默认auto与ASC相对时间分卷自动接续（用户2026-12-10批准“先做第一优先”）。

auto在运行开始时决定：纯BLF读文件头起止时刻，不交叠按文件顺序接续，交叠不超过1秒按时间归并，超过1秒报错；
纯ASC各文件时间可比较时按时间归并。ASC相对时间多文件（没有逐文件offset/start）读每个文件开头到第一条报文，
各卷重新计时时按“本卷日期−首卷日期”补逐文件偏移，时间接着测量开始计时时不补。
夹具只在临时目录生成：DBC一个16位功率信号（W）；BLF/ASC每0.1秒一帧、功率10W。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.results.errors import AnalysisError
from chronaxis.sources.asc import ASCSpec
from chronaxis.sources.blf import BLFSpec
from chronaxis.sources.file_merge_auto import blf_header_span, decide_file_merge

DBC = '\n'.join(['VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: X', '',
                 'BO_ 256 P: 8 X', ' SG_ Power : 0|16@1+ (1,0) [0|65535] "W" X', '',
                 'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;', 'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
                 'BA_ "GenMsgCycleTime" BO_ 256 100;', ''])
BASE = 1700000000.25  # 秒带小数，文件头到毫秒。


def asc_text(date, times):
    """组成一份ASC全文。参数: date为date行日期文字；times为各帧行时间（秒）。返回: str。异常: 无。"""
    lines = [f'date {date}', 'base hex  timestamps absolute', 'internal events logged']
    lines += [f'   {value:.6f} 1  100             Rx   d 8 0A 00 00 00 00 00 00 00' for value in times]
    return '\n'.join(lines) + '\n'


class FileMergeAutoTests(unittest.TestCase):
    """文件头读取、auto的三种结论、ASC对齐的两种判断，以及经公共运行入口的结果与运行清单说明。"""

    def setUp(self):
        """建立临时目录并写DBC。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='file-merge-auto-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'p.dbc').write_text(DBC, encoding='utf-8')

    def blf(self, name, start, count=11):
        """写一份BLF：从start秒起每0.1秒一帧、10W。参数: name文件名；start起始秒；count帧数。返回: Path。异常: 写入错误。"""
        path = self.root / name
        with self.can.BLFWriter(str(path)) as writer:
            for k in range(count):
                writer.on_message_received(self.can.Message(timestamp=BASE + start + k / 10, arbitration_id=256,
                                                            is_extended_id=False, channel=0, data=bytes([10]) + bytes(7)))
        return path

    def asc(self, name, date, times):
        """写一份ASC。参数: name文件名；date为date行文字；times为行时间。返回: Path。异常: 写入错误。"""
        path = self.root / name
        path.write_text(asc_text(date, times), encoding='utf-8')
        return path

    def run_energy(self, paths, **source):
        """经公共运行入口求10W功率的积分（J）。参数: paths为文件或{path, offset}列表；source为来源附加字段。
        返回: (积分值, 运行清单的file_merge_notes)。异常: 计划或运行错误传播。"""
        config = dict(config_version=4, dataset=dict(name='merge'),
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

    def test_blf_header_span_reads_millisecond_times(self):
        """文件头起止时刻与写入的首末帧一致（到毫秒）；不是BLF时为None。参数: 无。返回: None。异常: 断言。"""
        path = self.blf('a.blf', 0)
        start, stop = blf_header_span(path)
        self.assertEqual(stop - start, 1_000_000_000)
        (self.root / 'bad.blf').write_bytes(b'not a blf')
        self.assertIsNone(blf_header_span(self.root / 'bad.blf'))
        self.assertIsNone(blf_header_span(self.root / 'missing.blf'))

    def test_blf_auto_decisions(self):
        """间隔0.5秒按顺序接续；交叠0.4秒按时间归并；交叠2秒报错；不能归并时交叠也报错。参数: 无。返回: None。异常: 断言。"""
        first = BLFSpec(self.blf('a.blf', 0))
        gap = BLFSpec(self.blf('gap.blf', 1.5))
        near = BLFSpec(self.blf('near.blf', 0.6))
        far = BLFSpec(self.blf('far.blf', -1.0))
        self.assertEqual(decide_file_merge((first, gap), 'auto').file_merge, 'concatenate')
        decision = decide_file_merge((first, near), 'auto')
        self.assertEqual(decision.file_merge, 'time_order')
        self.assertIn('0.4秒', decision.notes[-1])
        with self.assertRaisesRegex(ValueError, '超过自动按时间归并的上限1秒'):
            decide_file_merge((first, far), 'auto')
        with self.assertRaisesRegex(ValueError, '独立批量任务内'):
            decide_file_merge((first, near), 'auto', time_order_allowed=False, blocked_reason='独立批量任务内不能按时间归并')
        # 显式选择保持不变。
        self.assertEqual(decide_file_merge((first, far), 'concatenate').file_merge, 'concatenate')

    def test_blf_auto_runs_like_explicit_time_order(self):
        """交叠0.4秒的两卷不写file_merge即可运行，积分与显式time_order相同，并在运行清单说明。参数: 无。返回: None。异常: 断言。"""
        paths = [self.blf('a.blf', 0), self.blf('b.blf', 0.6)]
        auto, notes = self.run_energy(paths)
        explicit, _ = self.run_energy(paths, file_merge='time_order')
        self.assertEqual(auto, explicit)
        self.assertTrue(any('按时间归并' in note for note in notes))
        with self.assertRaises(AnalysisError):
            self.run_energy(paths, file_merge='concatenate')

    def test_asc_volumes_restarting_at_zero_are_aligned(self):
        """两卷日期相差10秒、各自从0计时：自动补10秒偏移，积分与手写offset相同。参数: 无。返回: None。异常: 断言。"""
        times = [k / 10 for k in range(11)]
        first = self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', times)
        second = self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', times)
        decision = decide_file_merge((ASCSpec(first), ASCSpec(second)), 'auto')
        self.assertEqual(decision.inputs[1].offset_ns, 10 * 10**9)
        self.assertEqual(decision.file_merge, 'time_order')
        self.assertIn('b.asc+10秒', decision.notes[0])
        auto, notes = self.run_energy([first, second])
        manual, _ = self.run_energy([dict(path=str(first), offset='0s'), dict(path=str(second), offset='10s')])
        self.assertEqual(auto, manual)
        self.assertTrue(notes)

    def test_asc_continuing_times_are_not_shifted(self):
        """第二卷日期晚10秒但行时间接着从10秒计：不补偏移，避免平移两次。参数: 无。返回: None。异常: 断言。"""
        first = self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', [k / 10 for k in range(11)])
        second = self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', [10 + k / 10 for k in range(11)])
        decision = decide_file_merge((ASCSpec(first), ASCSpec(second)), 'concatenate')
        self.assertEqual(decision.inputs[1].offset_ns, 0)
        self.assertEqual(decision.notes, ())
        # 各卷都有日期，时间可以比较：auto按时间归并（无交叠时与按顺序接续结果相同）。
        self.assertEqual(decide_file_merge((ASCSpec(first), ASCSpec(second)), 'auto').file_merge, 'time_order')
        undated = self.asc('c.asc', 'Fri Jul 3 03:59:16.000 am 2026', [])
        undated.write_text('base hex  timestamps absolute' + chr(10) + '   0.000000 1  100             Rx   d 8 0A 00 00 00 00 00 00 00' + chr(10), encoding='utf-8')
        self.assertEqual(decide_file_merge((ASCSpec(first), ASCSpec(undated)), 'auto').file_merge, 'concatenate')

    def test_explicit_offsets_disable_alignment(self):
        """写了逐文件offset时不再自动对齐。参数: 无。返回: None。异常: 断言。"""
        times = [k / 10 for k in range(11)]
        first = ASCSpec(self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', times))
        second = ASCSpec(self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', times), offset_ns=20 * 10**9, file_offset_ns=20 * 10**9)
        decision = decide_file_merge((first, second), 'auto')
        self.assertEqual(decision.inputs[1].offset_ns, 20 * 10**9)
        self.assertEqual(decision.file_merge, 'time_order')


if __name__ == '__main__':
    unittest.main()
