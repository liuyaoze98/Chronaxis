"""FIX-RIGID-01/B与VOLUME-JOIN-01：file_merge默认按时间排（merge_by_time）与ASC相对时间分卷自动接续。

2026-12-15用户确认删去auto，不写file_merge时默认merge_by_time（内部unset）：纯BLF读文件头起止时刻，不交叠时执行改走按先后
接续（结果相同），交叠时按时间排，交叠超过1秒写警告而不报错；纯ASC按时间排；有文件没有日期时没写按先后读并说明（时间
不能相互比较），显式merge_by_time照做并写警告。显式merge_by_time与原time_order相同。
做不到按时间排的情况没写时报错，提示写strict_validation或move_to_follow。ASC相对时间多文件（没有逐文件offset/start）
读每个文件开头到第一条报文，各卷重新计时时按“本卷日期−首卷日期”补逐文件偏移，时间接着测量开始计时时不补。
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
    """文件头读取、merge_by_time的几种结论、ASC对齐的两种判断，以及经公共运行入口的结果与运行清单说明。"""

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

    def test_blf_merge_by_time_decisions(self):
        """没写时间隔0.5秒执行改走按先后接续（与原auto相同），显式merge_by_time照原time_order按时间排；交叠0.4秒按时间排；
        交叠2秒照样按时间排并写警告；不能按时间排时没写报错。显示给用户的取值都是merge_by_time。参数: 无。返回: None。异常: 断言。"""
        first = BLFSpec(self.blf('a.blf', 0))
        gap = BLFSpec(self.blf('gap.blf', 1.5))
        near = BLFSpec(self.blf('near.blf', 0.6))
        far = BLFSpec(self.blf('far.blf', -1.0))
        decision = decide_file_merge((first, gap), 'unset')
        self.assertEqual((decision.file_merge, decision.choice, decision.notes), ('concatenate', 'merge_by_time', ()))
        decision = decide_file_merge((first, gap), 'time_order')
        self.assertEqual((decision.file_merge, decision.choice, decision.notes), ('time_order', 'merge_by_time', ()))
        for value in ('unset', 'time_order'):
            self.assertEqual(decide_file_merge((first, near), value).file_merge, 'time_order')
            decision = decide_file_merge((first, far), value)
            self.assertEqual(decision.file_merge, 'time_order')
            self.assertIn('far.blf overlaps the previous file by 2 s', decision.notes[-1])
        with self.assertRaisesRegex(ValueError, 'file_merge is not set.*inside a batch task.*strict_validation.*move_to_follow'):
            decide_file_merge((first, near), 'unset', time_order_allowed=False,
                              blocked_reason='sorting by time cannot be used inside a batch task')
        # strict_validation（内部concatenate）保持不变。
        decision = decide_file_merge((first, far), 'concatenate')
        self.assertEqual((decision.file_merge, decision.choice), ('concatenate', 'strict_validation'))

    def test_default_runs_like_explicit_merge_by_time(self):
        """交叠0.4秒的两卷不写file_merge即可运行，积分与显式merge_by_time相同；strict_validation报时间回退。
        参数: 无。返回: None。异常: 断言。"""
        paths = [self.blf('a.blf', 0), self.blf('b.blf', 0.6)]
        default, notes = self.run_energy(paths)
        explicit, _ = self.run_energy(paths, file_merge='merge_by_time')
        self.assertEqual(default, explicit)
        self.assertEqual(notes, ())
        with self.assertRaises(AnalysisError):
            self.run_energy(paths, file_merge='strict_validation')

    def test_asc_volumes_restarting_at_zero_are_aligned(self):
        """两卷日期相差10秒、各自从0计时：自动补10秒偏移，积分与手写offset相同。参数: 无。返回: None。异常: 断言。"""
        times = [k / 10 for k in range(11)]
        first = self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', times)
        second = self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', times)
        decision = decide_file_merge((ASCSpec(first), ASCSpec(second)), 'unset')
        self.assertEqual(decision.inputs[1].offset_ns, 10 * 10**9)
        self.assertEqual(decision.file_merge, 'time_order')
        self.assertIn('b.asc+10 s', decision.notes[0])
        default, notes = self.run_energy([first, second])
        manual, _ = self.run_energy([dict(path=str(first), offset='0s'), dict(path=str(second), offset='10s')])
        self.assertEqual(default, manual)
        self.assertTrue(notes)

    def test_asc_continuing_times_are_not_shifted(self):
        """第二卷日期晚10秒但行时间接着从10秒计：不补偏移，避免平移两次。参数: 无。返回: None。异常: 断言。"""
        first = self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', [k / 10 for k in range(11)])
        second = self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', [10 + k / 10 for k in range(11)])
        decision = decide_file_merge((ASCSpec(first), ASCSpec(second)), 'concatenate')
        self.assertEqual(decision.inputs[1].offset_ns, 0)
        self.assertEqual(decision.notes, ())
        # 各卷都有日期，时间可以比较：没写时按时间排（无交叠时与按先后接续结果相同）。
        self.assertEqual(decide_file_merge((ASCSpec(first), ASCSpec(second)), 'unset').file_merge, 'time_order')
        undated = self.asc('c.asc', 'Fri Jul 3 03:59:16.000 am 2026', [])
        undated.write_text('base hex  timestamps absolute' + chr(10) + '   0.000000 1  100             Rx   d 8 0A 00 00 00 00 00 00 00' + chr(10), encoding='utf-8')
        # 有文件没有日期：没写时与原auto相同按先后读并说明（时间不能相互比较），显式merge_by_time照做并写警告。
        decision = decide_file_merge((ASCSpec(first), ASCSpec(undated)), 'unset')
        self.assertEqual((decision.file_merge, decision.choice), ('concatenate', 'strict_validation'))
        self.assertIn('some ASC files have no date, so their times cannot be compared', decision.notes[-1])
        decision = decide_file_merge((ASCSpec(first), ASCSpec(undated)), 'time_order')
        self.assertEqual(decision.file_merge, 'time_order')
        self.assertTrue(any(note.startswith('Warning: some ASC files have no date') for note in decision.notes))

    def test_explicit_offsets_disable_alignment(self):
        """写了逐文件offset时不再自动对齐。参数: 无。返回: None。异常: 断言。"""
        times = [k / 10 for k in range(11)]
        first = ASCSpec(self.asc('a.asc', 'Fri Jul 3 03:59:06.000 am 2026', times))
        second = ASCSpec(self.asc('b.asc', 'Fri Jul 3 03:59:16.000 am 2026', times), offset_ns=20 * 10**9, file_offset_ns=20 * 10**9)
        decision = decide_file_merge((first, second), 'unset')
        self.assertEqual(decision.inputs[1].offset_ns, 20 * 10**9)
        self.assertEqual(decision.file_merge, 'time_order')


if __name__ == '__main__':
    unittest.main()
