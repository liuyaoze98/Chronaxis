"""AI-PROG-01/B1：四个运行入口结束时直接给出文件路径与关键数值。

2026-12-05 | [school] liuyaoze。用随包教学配置在专用工作区运行真实CLI入口（进程内调用chronaxis.cli.main），
核对摘要中的路径确实存在、数值与已发布结果表或报告一致、超出上限时标出more、预览失败不把已发布运行判为失败；
另核对批量工作进程协议中“回传结果小行”与“求总量”两个标志分开后的校验。原有摘要字段由各自原测试覆盖。
"""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from workspace_fixtures import TemporaryDirectory

from chronaxis import AnalysisRunner, load_analysis_plan
from chronaxis._control_models import check_message_fields
from chronaxis.cli import main
from chronaxis.results.run_preview import table_preview


ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / 'Docs/Current/examples'


def invoke(*arguments):
    """进程内运行CLI并解析唯一一行JSON。参数: 命令行参数。返回: (退出码, 摘要dict)。异常: 原JSON错误。
    结束摘要默认是给人看的文本（CAN-TOOLS-01/D3），这里加--format json读原来的一行JSON。"""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main([str(item) for item in arguments] + ['--format', 'json'])
    return code, json.loads(buffer.getvalue())


class RunSummaryTests(unittest.TestCase):
    """每例输出写入独立临时目录；输入只读随包教学数据。"""

    def setUp(self):
        """建立本例专用输出根。参数: 无。返回: None。异常: 目录创建失败。"""
        self.temp = TemporaryDirectory(dir=ROOT / 'work')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_run_lists_files_event_times_and_calculation_values(self):
        """条件能量教学例：摘要文件均存在，事件61–122 s与能量0.06777777777777777 kWh与可读结果表一致。"""
        code, summary = invoke('run', EXAMPLES / 'conditional-energy.yaml', '--output', self.folder)
        self.assertEqual(code, 0)
        self.assertEqual(summary['files'][-1], summary['manifest'])
        self.assertTrue(all(Path(item).is_file() and Path(item).parent == self.folder for item in summary['files']))
        event, = summary['preview']['events']['rows']
        calculation, = summary['preview']['calculations']['rows']
        self.assertEqual((event['start_s'], event['end_s']), ('61', '122'))
        # 计算行通过parent_id指向所属事件，数值与发布的可读表逐字相同。
        self.assertEqual(calculation['parent_id'], event['event_id'])
        table = next(Path(item) for item in summary['files'] if Path(item).name.startswith('event_results_'))
        with table.open(encoding='utf-8-sig') as handle:
            row, = csv.DictReader(handle)
        self.assertEqual(repr(calculation['value']), row['energy_kwh (kWh)'])
        self.assertNotIn('exports', summary)

    def test_run_lists_exported_frame_files(self):
        """原帧导出教学例：摘要给出导出类型、区间和实际文件绝对路径，文件都存在。"""
        code, summary = invoke('run', EXAMPLES / 'export-can-minimal.yaml', '--output', self.folder)
        self.assertEqual(code, 0)
        item, = summary['exports']['items']
        self.assertFalse(summary['exports']['more'])
        self.assertEqual((item['type'], item['scope'], item['interval_s']), ('can_frames', 'session', ['0', '3']))
        self.assertTrue(all(Path(path).is_file() for path in item['files']))
        # 文件名由配置的name给出（FRAME-CONVERT-01）：示例写name: joint，写出joint.asc。
        self.assertIn('joint.asc', [Path(path).name for path in item['files']])

    def test_preview_marks_more_rows_without_counting_all(self):
        """上限为0时不返回行但标出还有更多；预览只读已有结果，结果仍可正常发布。"""
        plan = load_analysis_plan(EXAMPLES / 'conditional-energy.yaml')
        with AnalysisRunner().run(plan, work_dir=self.folder / 'work') as result:
            preview = table_preview(result, limit=0)
            self.assertEqual(preview['events'], dict(rows=[], more=True))
            self.assertEqual(preview['calculations'], dict(rows=[], more=True))
            result.write(self.folder / 'output')

    def test_preview_failure_keeps_successful_run(self):
        """结果已发布后预览读取失败：退出码仍为0，摘要写明preview_error且文件列表仍在。"""
        with patch('chronaxis.results.run_preview.table_preview', side_effect=OSError('预览读取失败（测试注入）')):
            code, summary = invoke('run', EXAMPLES / 'conditional-energy.yaml', '--output', self.folder)
        self.assertEqual(code, 0)
        self.assertEqual(summary['status'], 'completed')
        self.assertEqual(summary['preview_error'], 'OSError: 预览读取失败（测试注入）')
        self.assertNotIn('preview', summary)
        self.assertTrue(Path(summary['manifest']).is_file())

    def test_fast_run_lists_table_and_values(self):
        """fast单会话：摘要列出结果表与清单，results与结果表中的数值一致。"""
        code, summary = invoke('fast', 'run', EXAMPLES / 'message-minimal.yaml', '--output', self.folder)
        self.assertEqual(code, 0)
        table, manifest = map(Path, summary['files'])
        self.assertEqual(str(manifest), summary['manifest_path'])
        self.assertTrue(table.is_file() and manifest.is_file())
        result, = summary['results']
        with table.open(encoding='utf-8-sig') as handle:
            row, = csv.DictReader(handle)
        self.assertEqual((result['name'], repr(result['value']), result['unit'], result['status']),
                         (row['Calculation'], row['Result'], row['Unit'], 'complete'))

    def test_fast_batch_lists_each_file_with_values_and_total(self):
        """fast批量：不加--total也逐文件给出数值和输入文件；加--total时总计等于各文件之和。"""
        for total in (False, True):
            with self.subTest(total=total):
                output = self.folder / ('total' if total else 'plain')
                arguments = ['fast', 'batch', EXAMPLES / 'fast/batch.yaml', '--output', output]
                code, summary = invoke(*arguments, *(['--total'] if total else []))
                self.assertEqual(code, 0)
                self.assertFalse(summary['jobs_more'])
                names = sorted(Path(job['input_identity']).name for job in summary['jobs'])
                self.assertEqual(names, sorted(path.name for path in (EXAMPLES / 'fast/data').glob('*.asc')))
                self.assertTrue(all(job['status'] == 'completed' and Path(job['manifest_path']).is_file()
                                    for job in summary['jobs']))
                values = {}
                for job in summary['jobs']:
                    for row in job['results']:
                        values[row['name']] = values.get(row['name'], 0.0) + row['value']
                if total:
                    self.assertEqual({row['name']: row['value'] for row in summary['totals']}, values)
                else:
                    self.assertNotIn('totals', summary)

    def test_batch_run_lists_jobs(self):
        """通用批量：摘要按报告顺序列出任务状态、计划路径与结果清单。"""
        code, summary = invoke('batch', 'run', EXAMPLES / 'batch-minimal.yaml', '--output', self.folder)
        self.assertEqual(code, 0)
        report = json.loads(Path(summary['report']).read_text(encoding='utf-8'))
        self.assertEqual([job['job_id'] for job in summary['jobs']], [job['job_id'] for job in report['jobs']])
        self.assertEqual([job['manifest_path'] for job in summary['jobs']], [job['manifest_path'] for job in report['jobs']])
        self.assertFalse(summary['jobs_more'])

    def test_fast_packet_separates_rows_from_total(self):
        """工作进程协议：可只回传小行而不求总量；求总量却不回传小行的组合被拒绝。"""
        spec = dict(path='a.asc')
        with patch('chronaxis._control_models.check_fast_spec'):
            for total, rows in ((False, False), (False, True), (True, True)):
                packet = dict(job_id='job_1', path=None, spec=spec, total=total, rows=rows)
                check_message_fields('batch', 'fast', (packet, 'directory', None))
            # 不带rows的原四字段消息仍被接受，含义为rows=total。
            check_message_fields('batch', 'fast', (dict(job_id='job_1', path=None, spec=spec, total=True), 'directory', None))
            with self.assertRaises(ValueError):
                check_message_fields('batch', 'fast', (dict(job_id='job_1', path=None, spec=spec, total=True, rows=False),
                                                       'directory', None))


if __name__ == '__main__':
    unittest.main()
