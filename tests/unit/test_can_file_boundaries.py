"""验证连续分卷交界时间回退的说明：按日期给出逐文件offset建议、说明整秒日期造成的重叠。

串行读取与多进程读取共用同一说明；只组织报错文字，不改时间、不读额外文件。
合成输入仿照真实分卷样本：每个文件带自己的date行且行时间从0开始，日期只精确到秒。
"""
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisRunner, load_analysis_plan
from chronaxis.results.errors import AnalysisError
from chronaxis.sources.file_boundaries import boundary_message

DBC = 'VERSION ""\nNS_ :\nBS_:\nBU_: Node\nBO_ 256 Frame: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n'
PART_2 = ('date Fri Jul 03 04:02:22 PM 2026\nbase hex timestamps absolute\n// version 7.0.0\n'
          '0.000000 1 100 Rx d 2 01 05\n196.150000 1 100 Rx d 2 01 05\n196.154000 1 100 Rx d 2 01 05\nEnd Triggerblock\n')
PART_3 = ('date Fri Jul 03 04:05:38 PM 2026\nbase hex timestamps absolute\n// version 7.0.0\n'
          '0.000000 1 100 Rx d 2 01 05\n1.000000 1 100 Rx d 2 01 05\nEnd Triggerblock\n')


class FileBoundaryMessageTests(unittest.TestCase):
    """说明文字的三种情形与精度。"""

    def test_relative_dated_files_suggest_offset(self):
        """相对时间且两文件有日期时给出按日期差的offset。参数: 无。返回: None。异常: 断言失败。"""
        text = boundary_message(Decimal('196.154'), Decimal('0'), relative=True, name='CS_3.asc',
                                current_anchor=392 * 10**9 + 7, first_anchor=7, current_fraction=False)
        self.assertIn('回退196.154秒', text)
        self.assertIn('{path: CS_3.asc, offset: 392s}', text)
        self.assertIn('time_type: absolute', text)
        self.assertIn('仍可能重叠不到1秒', text)
        # 日期写到秒以下时不附加整秒重叠的提示。
        text = boundary_message(Decimal('1'), Decimal('0'), relative=True, name='CS_3.asc',
                                current_anchor=392 * 10**9 + 7, first_anchor=7, current_fraction=True)
        self.assertNotIn('只精确到秒', text)

    def test_seconds_only_dates_explain_overlap(self):
        """日期只到秒且回退不足1秒时说明重叠并给出两种办法。参数: 无。返回: None。异常: 断言失败。"""
        text = boundary_message(Decimal('100.154'), Decimal('100'), relative=False, name='b.blf',
                                current_anchor=5, first_anchor=1, current_fraction=False)
        self.assertIn('回退0.154秒', text)
        self.assertIn('只精确到秒', text)
        self.assertIn('file_merge: time_order', text)
        # 日期写到秒以下或回退超过1秒时不能归因于整秒日期。
        for fraction, current in ((True, Decimal('100')), (False, Decimal('98'))):
            with self.subTest(fraction=fraction, current=current):
                text = boundary_message(Decimal('100.154'), current, relative=False, name=None,
                                        current_anchor=5, first_anchor=1, current_fraction=fraction)
                self.assertTrue(text.endswith('请核对文件顺序与时间，或显式选择file_merge: time_order'))

    def test_low_decimal_precision_does_not_round_message(self):
        """调用方低精度Decimal上下文不改变说明中的秒数。参数: 无。返回: None。异常: 断言失败。"""
        with localcontext() as context:
            context.prec = 2
            text = boundary_message(Decimal('196.154'), Decimal('0.000000001'), relative=True, name='x.asc',
                                    current_anchor=392_500_000_001, first_anchor=1, current_fraction=False)
        self.assertIn('回退196.153999999秒', text)
        self.assertIn('offset: 392.5s', text)


class FileBoundaryRunTests(unittest.TestCase):
    """公开入口在串行与多进程读取下给出同一说明。"""

    def setUp(self):
        """写两份分卷与DBC。参数: 无。返回: None。异常: 临时目录或写入失败。"""
        self.temporary = TemporaryDirectory(prefix='can-file-boundaries-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'net.dbc').write_text(DBC, encoding='utf-8')
        (self.root / 'CS_2.asc').write_text(PART_2, encoding='utf-8')
        (self.root / 'CS_3.asc').write_text(PART_3, encoding='utf-8')

    def plan(self, time: str, extra: str = ''):
        """写并载入两分卷配置。参数: time为来源time块文字，extra为来源附加字段。返回: AnalysisPlan。异常: 配置错误。"""
        path = self.root / 'analysis.yaml'
        path.write_text('config_version: 4\ndataset:\n  name: split\nsources:\n'
                        '  - paths: [CS_2.asc, CS_3.asc]\n    dbc_by_channel:\n      \'1\': net.dbc\n' + time + extra
                        + 'signals:\n  - name: v\n    field:\n      frame_id: 256\n      signal: Voltage\n'
                        '    dtype: float64\n    valid_for: 10s\ncalculations:\n  - name: area\n'
                        '    operation: integral\n    expr: v\n', encoding='utf-8')
        return load_analysis_plan(path)

    def run_error(self, plan, processes: int) -> str:
        """运行并取得报错文字。参数: plan与进程上限。返回: str。异常: 未报错时断言失败。"""
        with self.assertRaises(AnalysisError) as caught:
            with AnalysisRunner().run(plan, self.root / f'work-{processes}-{id(plan)}', process_count=processes):
                pass
        return str(caught.exception)

    def test_relative_and_absolute_messages_match_in_serial_and_parallel(self):
        """FIX-RIGID-01/B：显式concatenate时，相对时间已按日期自动补196秒偏移、不再建议写offset，相对与绝对时间都只剩整秒
        日期造成的0.154秒交叠；默认auto两者都按时间归并完成并在运行清单说明。参数: 无。返回: None。异常: 断言失败。"""
        absolute = "    time:\n      time_type: absolute\n      timezone: '+08:00'\n"
        for processes in (1, 2):
            for time in ('', absolute):
                with self.subTest(processes=processes, absolute=bool(time)):
                    message = self.run_error(self.plan(time, '    file_merge: concatenate\n'), processes)
                    self.assertIn('连续文件时间回退0.154秒', message)
                    self.assertIn('只精确到秒', message)
                    self.assertNotIn('offset: 196s', message)
                    with AnalysisRunner().run(self.plan(time), self.root / f'work-auto-{processes}-{bool(time)}',
                                              process_count=processes) as result:
                        self.assertEqual(len(tuple(result.iter_calculations())), 1)
                        self.assertTrue(any('按时间归并' in note for note in result.metadata.file_merge_notes))

    def test_suggested_offset_makes_relative_files_continuous(self):
        """照建议写offset后相对时间分卷可以接续。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'analysis.yaml'
        plan = self.plan('')
        text = path.read_text(encoding='utf-8').replace('paths: [CS_2.asc, CS_3.asc]',
                                                        'paths: [CS_2.asc, {path: CS_3.asc, offset: 196.2s}]')
        path.write_text(text, encoding='utf-8')
        plan = load_analysis_plan(path)
        # 只核对读取能够接续完成；积分完整度取决于信号有效期，不是本测试关注点。
        with AnalysisRunner().run(plan, self.root / 'work-ok') as result:
            self.assertEqual(len(tuple(result.iter_calculations())), 1)


if __name__ == '__main__':
    unittest.main()
