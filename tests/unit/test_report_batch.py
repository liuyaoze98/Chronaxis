"""`chronaxis batch run`的HTML报告（HTML-REPORT-01/C4）。

2026-12-28 | [school] liuyaoze。
输入: 分析报告测试共用的例子（report_run_case），写成几份配置组成一个批量；坏的一份是缺DBC。都用真实的工作进程运行。
输出: 对输出文件夹、屏幕文字、JSON摘要、汇总文件与页面内容的断言。
预期依据: 任务表逐格与同一次写出的batch_report_<时间后缀>.json比较；链接指向的文件真的存在，内容是那个任务自己的报告。
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import chronaxis
from chronaxis.batch import BatchPlan, BatchRunner, load_batch_plan, run_batch
from chronaxis.batch.publication import _write_batch_report
from chronaxis.report.batch_page import result_words
from chronaxis.results.publication import move_no_replace
from chronaxis.summary_text import batch_text
from report_command_case import STAMP, section_rows
from report_page_check import ParsedPage, check_offline
from report_run_case import CONFIG, RunReportCase, facts_table

HEAD = ['job', 'status', 'time (s)', 'result folder', 'report']


class BatchReportTests(RunReportCase, unittest.TestCase):
    """批量报告与各任务的报告。"""

    def setUp(self) -> None:
        """在共用的例子之外写三份配置与一份批量配置。参数: 无。返回: None。异常: OSError。"""
        super().setUp()
        source = dict(CONFIG['sources'][0], file_merge='strict_validation')  # 批量任务里不能按时间排，几个文件怎样接要写明。
        self.write('甲 a.json', sources=[source])
        self.write('quiet.json', sources=[source], outputs=dict(html_report=False))
        self.write('bad.json', sources=[dict(source, dbc_by_channel={'1': 'missing.dbc'})])

    def batch(self, *jobs: str, **settings: object) -> Path:
        """写一份批量配置。参数: jobs (str): 各任务的名称，对应的配置见下；settings (object): 其余字段。返回: 路径。异常: OSError。"""
        plans = {'good': '甲 a.json', 'quiet': 'quiet.json', 'bad': 'bad.json'}
        path = self.root / '批量 batch.json'
        path.write_text(json.dumps(dict(batch_version=1, jobs=[dict(name=name, plan=plans[name.split('_')[0]]) for name in jobs], **settings), ensure_ascii=False), encoding='utf-8')
        return path

    def record(self) -> dict:
        """读汇总文件。参数: 无。返回: 内容。异常: 断言失败。"""
        return json.loads(self.only('batch_report_*.json').read_text(encoding='utf-8'))

    def page(self) -> tuple:
        """读批量报告。参数: 无。返回: (页面文字, ParsedPage)。异常: 断言失败，包括页面不能离线打开。"""
        text = self.only('batch_report_*.html').read_text(encoding='utf-8')
        return text, check_offline(self, text)

    def rows_agree(self, text: str, document: dict, reports: list) -> None:
        """任务表逐格与汇总文件比较，再打开每个链接。

        参数: text (str): 页面；document (dict): 汇总文件的内容；reports (list): 按任务先后，这个任务该不该有自己的报告。返回: None。异常: 断言失败。
        """
        head, *rows = section_rows(text, 'jobs')
        failed = any(job['error_message'] for job in document['jobs'])
        self.assertEqual(head, HEAD + ['error'] * failed)
        self.assertEqual(len(rows), len(document['jobs']))
        links = [unquote(item) for item in ParsedPage(text.split('<section id="jobs">')[1].split('</section>')[0]).references]
        for row, job, has_report in zip(rows, document['jobs'], reports, strict=True):
            with self.subTest(job=job['job_id']):
                self.assertEqual(row[:3], [job['job_id'], job['status'], f"{job['elapsed_seconds']:.3f}"])
                self.assertEqual(self.output / row[3] if row[3] else None, Path(job['output_dir']) if job['output_dir'] else None)
                if failed:
                    self.assertEqual(row[5], ' | '.join((job['error_message'] or '').splitlines()))
                if row[3]:
                    self.assertEqual(links.pop(0), row[3])
                self.assertEqual(bool(row[4]), has_report)
                if has_report:
                    target = self.output / links.pop(0)
                    self.assertEqual((target.parent, target.name), (Path(job['output_dir']), row[4]))
                    self.assertIn('Chronaxis analysis report', target.read_text(encoding='utf-8'))
        self.assertEqual(links, [])

    def test_all_jobs_completed(self) -> None:
        """两个任务都完成，其中一个的配置关掉了自己的报告。预期：退出码0；批量报告与汇总文件同一个时间后缀；屏幕多一行html report；任务表与汇总文件逐格相同，
        关掉的那个任务报告一格空着；页面写着命令行、配置文件与合计；任务自己的报告写着它用的配置。参数: 无。返回: None。异常: 断言失败。"""
        config = self.batch('good', 'quiet', process_count=2)
        code, out, err = self.cli('batch', 'run', config, '--output', self.output)
        self.assertEqual((code, err), (0, ''), out)
        page, record = self.only('batch_report_*.html'), self.only('batch_report_*.json')
        self.assertEqual(STAMP.findall(page.name), STAMP.findall(record.name))
        lines = out.splitlines()
        self.assertEqual([line for line in lines if line.startswith(('report ', 'html report '))], [f'report         {record}', f'html report    {page}'])
        text, parsed = self.page()
        self.assertEqual(parsed.text_in('span')[0], 'completed: 2 jobs')
        self.rows_agree(text, self.record(), [True, False])
        run = facts_table(text, 'run')
        self.assertEqual((run['config file'], run['command'], run['processes']), (str(config), f'chronaxis batch run "{config}" --output "{self.output}"', '2'))
        totals = facts_table(text, 'jobs')
        self.assertEqual({key: totals[key] for key in ('completed', 'failed', 'cancelled')}, dict(completed='2', failed='0', cancelled='0'))
        self.assertEqual(totals['total time'], run['elapsed'])
        self.assertEqual(facts_table(text, 'settings'), {'worker processes started': '2', 'output folder': str(self.output)})
        self.assertEqual(unquote(parsed.references[-1]), record.name)
        own, = self.output.glob('good_*/output/run_report_*.html')
        own = facts_table(own.read_text(encoding='utf-8'), 'run')
        self.assertEqual(own['config file'], str(self.root / '甲 a.json'))
        self.assertNotIn('command', own)

    def test_failed_and_cancelled_jobs(self) -> None:
        """第一个完成，第二个缺DBC失败，配置要求遇到失败就停，所以第三个没有开始。预期：退出码1，批量报告照写；失败的任务没有报告与结果文件夹，写着报错原文；
        没开始的写着原因；JSON摘要多html_report一项，别的不变。参数: 无。返回: None。异常: 断言失败。"""
        config = self.batch('good', 'bad', 'good_2', fail_fast=True)
        code, out, err = self.cli('batch', 'run', config, '--output', self.output, '--format', 'json')
        self.assertEqual((code, err), (1, ''), out)
        summary, document = json.loads(out), self.record()
        self.assertEqual(summary.pop('html_report'), str(self.only('batch_report_*.html')))
        self.assertEqual(list(summary), ['status', 'counts', 'output', 'report', 'cleanup_pending', 'device_label', 'jobs', 'jobs_more'])
        self.assertEqual([job['status'] for job in document['jobs']], ['completed', 'failed', 'cancelled'])
        self.assertIn('missing.dbc', document['jobs'][1]['error_message'])
        text, parsed = self.page()
        self.assertEqual(parsed.text_in('span')[0], 'failed: 1 of 3 jobs')
        self.rows_agree(text, document, [True, False, False])
        self.assertEqual(facts_table(text, 'settings')['stop after the first failure'], 'on')

    def test_switch_turns_both_levels_off(self) -> None:
        """同一份批量，默认与--no-report各运行一次，后一次另开进程。预期：后一次哪里都没有HTML文件，也没有加载报告的代码；屏幕文字只少html report一行，
        汇总文件与各任务的结果文件除时间、编号外与默认时相同（清单只少报告一项）。参数: 无。返回: None。异常: 断言失败。"""
        config = self.batch('good', 'bad')
        code, out, _ = self.cli('batch', 'run', config, '--output', self.output)
        self.assertEqual(code, 1)
        written, first = self.record(), self.set_aside('with')
        script = 'import sys\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\nassert not [name for name in sys.modules if name.startswith("chronaxis.report")]\nraise SystemExit(code)'
        environment = dict(os.environ, PYTHONPATH=str(Path(chronaxis.__file__).resolve().parent.parent), PYTHONUTF8='1')
        done = subprocess.run([sys.executable, '-B', '-c', script, 'batch', 'run', str(config), '--output', str(self.output), '--no-report'],
                              capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual((done.returncode, done.stderr), (1, ''))
        self.assertEqual(list(self.output.rglob('*.html')), [])
        plain = lambda text: re.sub(r'\d+\.\d+', 'NUMBER', STAMP.sub('STAMP', text))
        self.assertEqual(plain(done.stdout), plain(''.join(line for line in out.splitlines(True) if not line.startswith('html report'))))

        def lasting(document: dict) -> dict:
            """去掉每次运行都不同的内容。参数: document (dict): 汇总文件的内容。返回: 其余内容，时间后缀换成STAMP。异常: 无。"""
            for job in document['jobs']:
                job.update(run_id=None, elapsed_seconds=None, worker_pid=None)
            return json.loads(STAMP.sub('STAMP', json.dumps(document)))
        self.assertEqual(lasting(self.record()), lasting(written))
        names = [sorted(STAMP.sub('STAMP', path.relative_to(folder).as_posix()) for path in folder.rglob('*') if path.suffix != '.html') for folder in (first, self.output)]
        self.assertEqual(*names)

    def test_from_python(self) -> None:
        """从Python运行：默认、关掉、一开始就取消。预期：默认时返回值的html_report是批量报告的绝对路径，各任务结果的html_report是各自的报告，页面里没有命令行；
        关掉时两层都是None；取消的批量照写报告，说明有任务没有运行；别的值报错。参数: 无。返回: None。异常: 断言失败。"""
        plan = load_batch_plan(self.batch('good', 'quiet'))
        with patch('chronaxis.results.publication.move_no_replace', side_effect=move_no_replace) as moves:
            batch = run_batch(plan, self.output)
        self.addCleanup(batch.close)
        self.assertEqual((batch.html_report, batch.report_path), (self.only('batch_report_*.html'), self.only('batch_report_*.json')))
        self.assertEqual([call.args[1] for call in moves.call_args_list], [batch.html_report, batch.report_path])  # JSON最后出现。
        self.assertEqual([job.html_report for job in batch.jobs], [next(batch.jobs[0].output_dir.glob('run_report_*.html')), None])
        self.assertNotIn('html_report', json.dumps(batch.to_dict()))
        self.assertFalse({'command', 'config file'} & set(facts_table(self.page()[0], 'run')))
        self.set_aside('first')
        batch = run_batch(plan, self.output, report=False)
        self.addCleanup(batch.close)
        self.assertEqual((batch.html_report, [job.html_report for job in batch.jobs], list(self.output.rglob('*.html'))), (None, [None, None], []))
        self.set_aside('second')
        cancel = Event()
        cancel.set()
        batch = run_batch(plan, self.output, cancel_event=cancel)
        self.addCleanup(batch.close)
        text, parsed = self.page()
        self.assertEqual(parsed.text_in('span')[0], 'cancelled: 2 of 2 jobs')
        self.rows_agree(text, self.record(), [False, False])
        self.assertIn('The batch was cancelled before all jobs had run.', text)
        with self.assertRaisesRegex(TypeError, 'report must be true or false'):
            run_batch(plan, self.output, report='yes')

    def test_no_report_for_the_fast_commands(self) -> None:
        """fast用同一个调度器，但不经过公开入口、不提报告。预期：没有给HTML报告留名字，只写汇总文件。参数: 无。返回: None。异常: 断言失败。"""
        report = BatchRunner()._run((), self.output, cancel_event=None, device_label='pending')
        self.addCleanup(report.close)
        path = _write_batch_report(report, dict(engine='x'))
        self.assertEqual(list(self.output.iterdir()), [path])

    def test_report_that_cannot_be_written(self) -> None:
        """写HTML报告时磁盘出错。预期：与写不出汇总文件时相同——异常原样传出，带着已经完成的任务，批量的两个文件都没有，暂存的也清掉了；任务自己的结果留着。
        参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.batch_page.write_report', side_effect=OSError('disk full')), self.assertRaisesRegex(OSError, 'disk full') as caught:
            run_batch(load_batch_plan(self.batch('good')), self.output)
        batch = caught.exception.batch_report
        self.addCleanup(batch.close)
        self.assertEqual((batch.report_path, batch.html_report), (None, None))
        self.assertEqual([path.name for path in self.output.iterdir()], [batch.jobs[0].output_dir.parent.name])
        self.assertTrue(batch.jobs[0].html_report.is_file())

    def test_batch_that_could_not_finish(self) -> None:
        """调度本身出错，任务都已完成。预期：异常原样传出，批量报告照写，一句话结果是failed并说明批量没有做完，提示里有原因。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.batch.runner._pause', side_effect=RuntimeError('scheduler fault')), self.assertRaises(RuntimeError) as caught:
            run_batch(load_batch_plan(self.batch('good')), self.output)
        batch = caught.exception.batch_report
        self.addCleanup(batch.close)
        self.assertEqual(batch.html_report, self.only('batch_report_*.html'))
        text, parsed = self.page()
        self.assertEqual(parsed.text_in('span')[0], result_words(batch).text)
        self.assertEqual(result_words(batch).text, 'failed: the batch itself did not finish')
        self.assertIn('The batch itself failed: RuntimeError: scheduler fault', text)

    def test_empty_batch_and_screen_words(self) -> None:
        """一个任务都没有的批量；屏幕文字里没有html_report时没有这一行。预期：照样写报告，写着0个任务。参数: 无。返回: None。异常: 断言失败。"""
        batch = run_batch(BatchPlan(()), self.output)
        self.addCleanup(batch.close)
        self.assertEqual(self.page()[1].text_in('span')[0], 'completed: 0 jobs')
        self.assertNotIn('html report', batch_text(dict(status='completed', counts={}, output='o', report='r')))


if __name__ == '__main__':
    unittest.main()
