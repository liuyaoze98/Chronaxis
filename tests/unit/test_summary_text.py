"""命令结束时的文本摘要（CAN-TOOLS-01/D3，chronaxis.summary_text）的单元测试。

2026-12-15 | [school] liuyaoze。
真值: 手写的摘要字典与期望文字（标签对齐到同一列、行数千位分隔、导出与任务逐项列出、非complete的结果写状态与原因）；
另用随包例子Docs/Current/examples/analysis.yaml实际运行一次chronaxis run，核对默认打印文本、--format json打印原来的一行JSON。
"""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import unittest

from workspace_fixtures import TemporaryDirectory

from chronaxis.cli import main
from chronaxis.summary_text import batch_text, fast_batch_text, fast_run_text, run_text

ROOT = Path(__file__).resolve().parents[2]


class SummaryTextTests(unittest.TestCase):
    """各命令的文本摘要写法。"""

    def test_run_text(self):
        """run：状态、目录、清单、各表行数、结果文件（清单不重复列）、导出逐项与文件、结果说明与提示各占一行。"""
        summary = dict(status='completed', output='C:/out', manifest='C:/out/run_manifest_1.json',
                       row_counts={'events': 2, 'calculations': 1200},
                       files=['C:/out/events_1.csv', 'C:/out/calculations_1.csv', 'C:/out/run_manifest_1.json'],
                       exports=dict(items=[dict(type='can_frames', scope='segments', segment_id=3, interval_s=['1.5', '9'],
                                                files=['C:/out/exports_1/export-00000003/active.asc'])], more=True),
                       file_merge_notes=['move_to_follow: b.blf moved by +0.152403 s'], preview={'events': {}})
        self.assertEqual(run_text(summary, ['high：完整（2个）']).splitlines(), [
            'status         completed',
            'output folder  C:/out',
            'manifest       C:/out/run_manifest_1.json',
            'tables         events 2 rows, calculations 1,200 rows',
            'result files   C:/out/events_1.csv',
            '               C:/out/calculations_1.csv',
            'exports        can_frames  segments #3  1.5 ~ 9 s',
            '                 C:/out/exports_1/export-00000003/active.asc',
            '               ... more exports in the export index file',
            'outcome        high：完整（2个）',
            'note           move_to_follow: b.blf moved by +0.152403 s',
            'preview        first rows of each table: add --format json, or open the result files'])

    def test_fast_texts(self):
        """fast run直接列结果：complete不写状态，其余写状态与原因；fast batch中途失败时写状态、报告与错误。"""
        response = dict(manifest_path='C:/o/m.json', files=['C:/o/r.csv', 'C:/o/m.json'],
                        results=[dict(name='energy', value=800.0, unit='J', status='complete', reason=None),
                                 dict(name='能量', value=None, unit='kWh', status='indeterminate', reason='no data')])
        self.assertEqual(fast_run_text(response).splitlines(), [
            'status         completed', 'manifest       C:/o/m.json', 'result files   C:/o/r.csv',
            'results        energy  800.0 J', '               能量    — kWh  (indeterminate: no data)'])
        failed = fast_batch_text(dict(status='failed', report_path='C:/o/report.json', error='磁盘已满'))
        self.assertEqual(failed.splitlines(), ['status         failed', 'report         C:/o/report.json', 'error          磁盘已满'])

    def test_batch_text(self):
        """batch run：各状态计数、目录与报告，任务逐项列输入、清单或错误。"""
        summary = dict(status='failed', counts=dict(completed=1, failed=1, cancelled=0), output='C:/b', report='C:/b/r.json',
                       cleanup_pending=False, device_label='pending', jobs_more=False,
                       jobs=[dict(job_id='a', status='completed', plan_path='C:/p/a.yaml', input_identity=None,
                                  manifest_path='C:/b/a/m.json', error_message=None),
                             dict(job_id='b', status='failed', plan_path='C:/p/b.yaml', input_identity=None,
                                  manifest_path=None, error_message='找不到文件')])
        self.assertEqual(batch_text(summary).splitlines(), [
            'status         failed', 'counts         completed 1, failed 1, cancelled 0', 'output folder  C:/b',
            'report         C:/b/r.json', 'jobs           2 shown',
            '  a  completed', '    input      C:/p/a.yaml', '    manifest   C:/b/a/m.json',
            '  b  failed', '    input      C:/p/b.yaml', '    error      找不到文件'])

    def test_run_command_prints_text_by_default(self):
        """随包例子：默认打印文本（第一行status），--format json打印一行JSON并含各结果表的预览。"""
        example = ROOT / 'Docs/Current/examples/analysis.yaml'
        with TemporaryDirectory(dir=ROOT / 'work') as folder:
            for options in ((), ('--format', 'json')):
                buffer = io.StringIO()
                with redirect_stdout(buffer):
                    code = main(['run', str(example), '--output', str(Path(folder) / 'out'), *options])
                self.assertEqual(code, 0)
                if options:
                    summary = json.loads(buffer.getvalue())
                    self.assertEqual((summary['status'], summary['row_counts']), ('completed', {'calculations': 1}))
                    self.assertIn('preview', summary)
                else:
                    lines = buffer.getvalue().splitlines()
                    self.assertEqual(lines[0], 'status         completed')
                    self.assertIn('tables         calculations 1 row', lines)


if __name__ == '__main__':
    unittest.main()
