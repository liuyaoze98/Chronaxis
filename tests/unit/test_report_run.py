"""`chronaxis run`的HTML报告：什么时候写、写在哪里、与运行清单和其他文件的关系，以及信号、规则、数据质量、导出几块（HTML-REPORT-01/C1）。

2026-12-28 | [school] liuyaoze。
输入: 测试现写的两个ASC、一份DBC与分析配置（report_run_case），以及直接构造的多会话结果。
输出: 对结果文件夹、运行清单、屏幕摘要、JSON摘要与页面内容的断言。
预期依据: 方案第四、六、八节；次数与时长由例子手算，并与同一次运行的文本事件报告逐项对照；状态与原因与结果CSV对照。
"""

from collections import Counter
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import chronaxis
from chronaxis import AnalysisRunner, load_analysis_plan
from chronaxis.core.types import QualityFlag
from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.plan import AnalysisPlan
from chronaxis.results import AnalysisResult
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import AnalysisError
from chronaxis.results.spool import ResultSpool
from report_command_case import STAMP, report_without_times, section_rows
from report_page_check import ParsedPage
from report_run_case import CONFIG, RunReportCase, bare_facts, facts_table, without_times
from test_readable_results import sample_calculation, sample_event
from test_results import run_metadata


class RunReportTests(RunReportCase, unittest.TestCase):
    """运行真实命令。"""

    def test_report_is_written_by_default(self) -> None:
        """不写任何开关。预期：报告与运行清单同一个时间后缀；屏幕上恰好多一行html report，写着完整路径；页面写着命令行与配置文件，最后一个链接是运行清单；
        一句话结果是完成与各结果表的行数，与屏幕上tables一行相同。参数: 无。返回: None。异常: 断言失败。"""
        out = self.run_plan()
        page, manifest = self.only('run_report_*.html'), self.only('run_manifest_*.json')
        self.assertEqual(STAMP.findall(page.name), STAMP.findall(manifest.name))
        lines = {line[:15].strip(): line[15:] for line in out.splitlines()}
        self.assertEqual(lines['html report'], str(page))
        text, parsed = self.report()
        self.assertEqual(parsed.text_in('span')[0], 'completed: ' + lines['tables'])
        self.assertIn('events 6 rows', lines['tables'])
        run = facts_table(text, 'run')
        self.assertEqual(run['config file'], str(self.config))
        self.assertEqual(run['command'], f'chronaxis run "{self.config}" --output "{self.output}"')
        record = json.loads(manifest.read_text(encoding='utf-8'))['run']
        self.assertEqual((run['processes'], run['backend']), ('1', record['backend']))
        self.assertEqual(unquote(parsed.references[-1]), manifest.name)

    def test_only_the_report_is_new(self) -> None:
        """默认、--no-report、outputs.html_report: false各运行一次。预期：后两次都不写报告；三次的其余文件逐字节相同，清单只有默认那次末尾多列报告一项，大小就是文件的大小；
        屏幕只少html report一行。参数: 无。返回: None。异常: 断言失败。"""
        shown, folders = [], []
        for name, extra, config in (('one', (), None), ('two', ('--no-report',), None), ('three', (), self.write('off.json', outputs=dict(html_report=False)))):
            shown.append(STAMP.sub('STAMP', self.run_plan(*extra, config=config)))
            folders.append(self.set_aside(name))
        found = []
        for folder in folders:
            names = {STAMP.sub('STAMP', item.relative_to(folder).as_posix()): item for item in folder.rglob('*') if item.is_file()}
            manifest = without_times(names.pop('run_manifest_STAMP.json').read_text(encoding='utf-8'))
            found.append(({name: STAMP.sub('STAMP', item.read_text(encoding='utf-8')) for name, item in names.items()}, manifest))
        page = found[0][0].pop('run_report_STAMP.html')
        size, = (item.stat().st_size for item in folders[0].glob('run_report_*'))
        self.assertIn('Chronaxis analysis report', page)
        self.assertEqual(found[0][1]['outputs'].pop(), dict(name='run_report_STAMP.html', bytes=size))
        # 配置内容不同，计划身份的摘要也不同，只比前两次的清单全文。
        self.assertEqual(found[0], found[1])
        self.assertEqual(found[0][0], found[2][0])
        self.assertEqual(found[0][1]['outputs'], found[2][1]['outputs'])
        kept = [line for line in shown[0].splitlines() if not line.startswith('html report ')]
        self.assertEqual(kept, shown[1].splitlines())
        self.assertEqual(kept, shown[2].splitlines())

    def test_json_summary(self) -> None:
        """--format json。预期：默认时多一个html_report字段，值是报告的完整路径，files里没有它；--no-report时没有这个字段。参数: 无。返回: None。异常: 断言失败。"""
        document = json.loads(self.run_plan('--format', 'json'))
        page = str(self.only('run_report_*.html'))
        self.assertEqual(document.pop('html_report'), page)
        self.assertNotIn(page, document['files'])
        self.set_aside('first')
        self.assertEqual(set(json.loads(self.run_plan('--format', 'json', '--no-report'))), set(document))

    def test_python_and_loading(self) -> None:
        """从Python运行。预期：默认写报告，清单对象的html_report是它的绝对路径，页面里没有命令行与配置文件；关掉时为None；
        另开进程用--no-report运行时不加载报告的代码。参数: 无。返回: None。异常: 断言失败。"""
        plan = load_analysis_plan(self.config)
        with AnalysisRunner().run(plan) as result:
            manifest = result.write(self.output)
        self.assertEqual(manifest.html_report, self.only('run_report_*.html'))
        self.assertNotIn(manifest.html_report, manifest.output_files)
        titles = facts_table(self.report()[0], 'run')
        self.assertIn('elapsed', titles)
        self.assertFalse({'command', 'config file'} & set(titles))
        self.set_aside('first')
        with AnalysisRunner().run(replace(plan, outputs=replace(plan.outputs, html_report=False))) as result:
            self.assertIsNone(result.write(self.output).html_report)
        self.assertEqual(list(self.output.glob('*.html')), [])
        code = 'import sys\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\nassert not [name for name in sys.modules if name.startswith("chronaxis.report")]\nraise SystemExit(code)'
        environment = dict(os.environ, PYTHONPATH=str(Path(chronaxis.__file__).resolve().parent.parent), PYTHONUTF8='1')
        done = subprocess.run([sys.executable, '-B', '-c', code, 'run', str(self.config), '--output', str(self.output), '--no-report'],
                              capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_switch_accepts_true_false_and_an_object(self) -> None:
        """outputs.html_report写成别的。预期：从文件加载与由字典构建都报错，指明位置，说明能写什么；写true与不写相同，写成一段（空的也算）就是要报告。
        一段里能写什么见test_report_curves。参数: 无。返回: None。异常: 断言失败。"""
        for value in ('yes', 1, None, []):
            path = self.write('wrong.json', outputs=dict(html_report=value))
            for load in (lambda: load_analysis_plan(path), lambda: AnalysisPlan.from_dict(json.loads(path.read_text(encoding='utf-8')), base_dir=self.root)):
                with self.subTest(value=value), self.assertRaises(PlanValidationError) as caught:
                    load()
                self.assertIn('$.outputs.html_report', str(caught.exception))
                self.assertIn('must be true/false, or an object with curves, extra_signals, pre and post', str(caught.exception))
        for value in (True, {}, dict(curves=False)):
            self.assertIs(load_analysis_plan(self.write('on.json', outputs=dict(html_report=value))).outputs.html_report, True)
        self.assertTrue(load_analysis_plan(self.config).outputs.html_report)

    def test_failed_task_writes_no_report(self) -> None:
        """第二个文件里有一行写坏，读到才失败。预期：退出码1，结果文件夹里什么也没有，屏幕上没有html report。参数: 无。返回: None。异常: 断言失败。"""
        with (self.root / 'b.asc').open('a', encoding='ascii') as handle:
            handle.write('5.000000 1 200 Rx d 3 ZZ 00 01\n')
        code, out, err = self.cli('run', self.config, '--output', self.output)
        self.assertEqual(code, 1, err)
        self.assertNotIn('html report', out + err)
        self.assertEqual(list(self.output.glob('*')) if self.output.exists() else [], [])

    def test_report_that_cannot_be_written_fails_the_publication(self) -> None:
        """写报告时磁盘出错一次；以及全部文件里最后移动的清单移不过去一次。预期：两次都报错，本次的文件一个不留，文件夹里原有的文件不动；
        同一个结果再写一次就成功，报告也在。参数: 无。返回: None。异常: 断言失败。"""
        self.output.mkdir()
        (self.output / 'mine.txt').write_text('mine', encoding='utf-8')
        install = AnalysisResult._install_directory

        def refuse_manifest(owner: AnalysisResult, source: Path, target: Path) -> None:
            """移动清单时报错，其余照常移动。参数: owner (AnalysisResult): 结果；source (Path): 原位置；target (Path): 新位置。返回: None。异常: OSError为清单。"""
            if source.name.startswith('run_manifest'):
                raise OSError('no manifest')
            install(owner, source, target)
        with AnalysisRunner().run(load_analysis_plan(self.config)) as result:
            with patch('chronaxis.report.run_page.write_report', side_effect=OSError('disk full')), self.assertRaises(AnalysisError) as caught:
                result.write(self.output)
            self.assertEqual(str(caught.exception.__cause__), 'disk full')
            self.assertEqual([item.name for item in self.output.iterdir()], ['mine.txt'])
            with patch.object(AnalysisResult, '_install_directory', refuse_manifest), self.assertRaises(AnalysisError) as caught:
                result.write(self.output)
            self.assertEqual(str(caught.exception.__cause__), 'no manifest')
            self.assertEqual([item.name for item in self.output.iterdir()], ['mine.txt'])
            self.assertEqual(result.write(self.output).html_report, self.only('run_report_*.html'))
        self.report()

    def test_no_input_is_read_for_the_report(self) -> None:
        """不请求文本事件报告，另开进程记下打开过例子里的哪些文件、各几次。预期：写报告时与不写时完全相同。参数: 无。返回: None。异常: 断言失败。"""
        config = self.write('plain.json', outputs=dict(event_report=False))
        code = ('import json, os, sys\nfound = []\nroot = os.path.normcase(sys.argv.pop(1))\n'
                'def hook(event, values):\n    if event == "open" and isinstance(values[0], str) and os.path.normcase(os.path.dirname(os.path.abspath(values[0]))) == root:\n        found.append(os.path.basename(values[0]))\n'
                'sys.addaudithook(hook)\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\nprint(json.dumps(found))\nraise SystemExit(code)')
        environment = dict(os.environ, PYTHONPATH=str(Path(chronaxis.__file__).resolve().parent.parent), PYTHONUTF8='1')
        counts = []
        for name, more in (('one', ()), ('two', ('--no-report',))):
            done = subprocess.run([sys.executable, '-B', '-c', code, str(self.root), 'run', str(config), '--output', str(self.root / name), *more],
                                  capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr)
            counts.append(Counter(json.loads(done.stdout.splitlines()[-1])))
        self.assertEqual(counts[0], counts[1])
        self.assertGreaterEqual(set(counts[0]), {'b.asc', 'x.dbc'})
        self.assertEqual(len(list((self.root / 'one').glob('*.html'))), 1)

    def test_same_input_gives_the_same_report(self) -> None:
        """同一条命令运行两遍，写到同一个位置。预期：除时间后缀、生成与起止时刻、耗时外逐字节相同，换行只有\\n。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        first = self.report()[0]
        self.assertNotIn(b'\r', self.only('run_report_*.html').read_bytes())
        self.set_aside('first')
        self.run_plan()
        self.assertEqual(report_without_times(self.report()[0]), report_without_times(first))

    def test_signals_settings_and_inputs(self) -> None:
        """信号、设置与输入文件几块。预期：没写有效期的信号写出按DBC周期算出来的值，写了的照写；位置写明通道、报文ID与信号名；多个文件时写明实际的衔接方式；
        文件名与DBC路径照原样显示，特殊字符已转义；逐条贡献等没有打开的开关不出现。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text, parsed = self.report()
        self.assertEqual(section_rows(text, 'signals'), [['signal', 'read from', 'unit', 'expires after'],
                                                         ['power', 'channel 1, frame 0x200 (512), signal Power', 'W', '3s (3 times the DBC period)'],
                                                         ['state', 'channel 1, frame 0x200 (512), signal State', 'unknown', '1500ms']])
        settings = facts_table(text, 'settings')
        self.assertEqual(settings['source bus'], f'CAN text ASC | channel 1, DBC {self.root / "x.dbc"} | file order: merge_by_time (frames sorted by recorded time)')
        self.assertEqual((settings['dataset'], settings['result tables'], settings['event report'], settings['output folder']), ('pack', 'readable_csv', 'on', str(self.output)))
        self.assertFalse({'entity', 'session', 'per-message contributions', 'detailed trace', 'keep work files'} & set(settings))
        self.assertEqual([row[1:4] for row in section_rows(text, 'inputs')[1:]],
                         [[str(self.root / name), 'ASC', f'{(self.root / name).stat().st_size} bytes'] for name in ("电压&'.asc", 'b.asc')])
        self.assertIn('电压&amp;&#x27;.asc', text)
        self.assertNotIn('<b>', text)
        self.assertIn('condition power < 10 and state == "<b>on&"', ' '.join(value for _, value in parsed.texts))

    def test_definitions_are_the_words_of_explain(self) -> None:
        """共用的例子另加一个派生量、一组请求与响应、一项逐报文累计。预期：“定义”一块在“信号”之后、“规则”之前；派生量、计算、窗口、配对各一张表，先后照配置；
        每一行的说明与explain在屏幕上对同一项写的完全相同。参数: 无。返回: None。异常: 断言失败。"""
        config = self.write('defined.json', derived=dict(twice=dict(expr='power * 2')), rules=[*CONFIG['rules'], dict(name='down', rule_type='falling_edge', condition='power > 100')],
                            sequences=[dict(name='pair', start='jump', response='down', max_delay='5s')],
                            message_calculations=[dict(name='per_frame', expr='power * tick', unit='J', parameters=dict(tick=dict(unit='s', value=1)), update_message=dict(frame_id=512))])
        self.run_plan(config=config)
        text = self.report()[0]
        self.assertEqual([key for key in re.findall(r'<section id="([\w-]+)"', text) if key in ('signals', 'definitions', 'rules', 'timeline')], ['signals', 'definitions', 'rules', 'timeline'])
        block = text.split('<section id="definitions">')[1].split('</section>')[0]
        self.assertEqual(re.findall('<h3>(.*?)</h3>', block), ['Derived signals', 'Calculations', 'Windows', 'Pairs'])
        head = ['name', 'what it is']
        listed = section_rows(text, 'definitions')
        self.assertEqual([row[0] for row in listed], ['name', 'twice', 'name', 'mean', 'energy', 'largest', 'per_frame', 'name', 'around', 'name', 'pair'])
        code, said, err = self.cli('explain', config)
        self.assertEqual((code, err), (0, ''))
        lines = [line.strip() for line in said.splitlines()]
        for name, words in [row for row in listed if row != head]:
            with self.subTest(name=name):
                line = {'twice': f'twice = {words}', 'around': f'window around: {words}', 'pair': f'sequence pair: {words}'}.get(name, f'{name}: {words}')
                self.assertIn(line, lines)

    def test_rules_agree_with_the_event_report(self) -> None:
        """规则一块。预期：三条规则的次数与时长等于手算（见report_run_case），也与同一次运行的文本事件报告逐项相同；说明文字与文本报告里的规则定义相同；
        只有一个时刻的事件只计次数，没有事件的规则写0次。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        rows = section_rows(self.report()[0], 'rules')
        self.assertEqual(rows[0], ['rule', 'what it looks for', 'result', 'count', 'total (s)', 'shortest (s)', 'longest (s)'])
        self.assertEqual([(row[0], *row[3:]) for row in rows[1:]], [('high', '3', '7', '2', '3'), ('jump', '3', '', '', ''), ('never', '0', '', '', '')])
        report = self.only('event_report_*.txt').read_text(encoding='utf-8-sig')
        blocks = {block.splitlines()[0]: [re.split(r' {2,}', line) for line in block.splitlines()[1:]] for block in report.split('\n\n')}
        self.assertEqual([[cell for cell in (row[0], *row[2:]) if cell] for row in rows], blocks['Rules'])
        self.assertEqual([[row[0], row[1].replace(' | ', '; ')] for row in rows[1:]], blocks['Rule definitions'])

    def test_quality_agrees_with_the_tables(self) -> None:
        """数据质量一块。预期：每种不完整的情况一行，个数与结果CSV里逐行数出来的相同，状态与原因的写法也相同（覆盖率另列）；计数与运行清单里的结果汇总相同；
        分卷衔接的说明与清单里的相同。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text, parsed = self.report()
        wanted = Counter()
        for name, scope in (('session_results', 'session'), ('event_results', 'event'), ('window_results', 'window')):
            head, *rows = self.table(name)
            for title in (item[:-len(' status')] for item in head if item.endswith(' status')):
                for row in rows:
                    state, note = row[head.index(title + ' status')], row[head.index(title + ' note')]
                    if state not in ('', 'complete', 'not applicable'):  # 按规则算的计算在别的规则的事件那几行没有结果。
                        wanted[title, scope, state, re.sub(r' \(valid coverage [\d.]+%\)', '', note)] += 1
        self.assertGreater(len(wanted), 0)
        self.assertEqual({tuple(row[:4]): int(row[4]) for row in section_rows(text, 'quality')[1:]}, wanted)
        manifest = json.loads(self.only('run_manifest_*.json').read_text(encoding='utf-8'))
        counts, outcome = facts_table(text, 'quality'), manifest['run']['analysis_outcome']['calculations']
        self.assertEqual([counts[name + ' results'] for name in ('complete', 'partial', 'indeterminate')], [str(outcome[name]) for name in ('complete', 'partial', 'indeterminate')])
        shown = [value for path, value in parsed.texts if path.endswith('li')]
        for note in manifest['run']['file_merge_notes']:
            self.assertIn(note, shown)

    def test_exports_and_edits(self) -> None:
        """信号导出与带改写的原始报文导出。预期：每份导出一行，链接的文件都在；改写的计数与清单相同，时间是报文里记录的日期时间；运行清单与导出索引的内容不受影响。
        参数: 无。返回: None。异常: 断言失败。"""
        frames = dict(source='bus', scope='session', format='asc', name='edited', edits=[dict(signal='power', value=10, when=dict(rule='high'))])
        self.run_plan(config=self.write('edits.json', outputs=dict(can_frames=frames)))
        text, parsed = self.report()
        rows = section_rows(text, 'exports')
        self.assertEqual(rows[0], ['export', 'scope', 'from (s)', 'to (s)', 'files'])
        records = [json.loads(line) for line in self.only('exports_*.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([(row[0], row[1], row[4].split(' | ')) for row in rows[1:]],
                         [({'can_frames': 'CAN frames', 'signal_csv': 'signal CSV'}[item['export_type']], 'session', [file['name'] for file in item['files']]) for item in records])
        self.assertEqual(len(records), 2)
        for link in (unquote(item) for item in parsed.references if not item.startswith('#')):
            self.assertTrue((self.output / link).is_file(), link)
        manifest = json.loads(self.only('run_manifest_*.json').read_text(encoding='utf-8'))
        counts = manifest['run']['frame_edits'][0]
        edit = dict(zip(*section_rows(text, 'edits')))
        self.assertEqual((edit['edit'], edit['frames hit'], edit['changed']), (counts['text'], str(counts['frames']['hit']), str(counts['frames']['changed'])))
        self.assertEqual((edit['first change'], edit['last change']), ('2024-01-01 08:00:01.000', '2024-01-01 08:00:21.000'))

    def test_analysis_without_rules_or_calculations(self) -> None:
        """只有信号与信号导出，没有规则、计算与文本事件报告。预期：能写出报告，规则一块不出现；一句话结果说明没有结果表。参数: 无。返回: None。异常: 断言失败。"""
        config = deepcopy(CONFIG)
        for name in ('rules', 'windows', 'calculations'):
            del config[name]
        config['outputs']['event_report'] = False
        path = self.root / 'signals.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        self.run_plan(config=path)
        text, parsed = self.report()
        self.assertEqual(parsed.text_in('span')[0], 'completed: no result tables')
        self.assertNotIn('rules', parsed.ids)
        self.assertNotIn('definitions', parsed.ids)  # 派生量、计算、窗口、配对一种都没有。
        self.assertEqual(len(section_rows(text, 'exports')), 2)


class SeveralSessionsTests(RunReportCase, unittest.TestCase):
    """直接构造有两个会话的结果：现在的配置一次只分析一个会话，结果模型允许多个。"""

    def test_sessions_are_kept_apart(self) -> None:
        """两个会话，规则eligible在第一个里有两次、第二个里一次；各有不完整的计算。预期：次数与时长每个会话一张表，不完整的计算多一列会话；
        没有事实（report_facts为None）的结果不写报告。参数: 无。返回: None。异常: 断言失败。"""
        partial = dict(status='partial', reason='missing', quality=QualityFlag.MISSING, coverage=0.25)
        rows = [sample_event(0, 'a', start_ns=0, confirmed_ns=0, end_ns=2_000_000_000), sample_event(1, 'b', start_ns=5_000_000_000, confirmed_ns=5_000_000_000, end_ns=9_000_000_000),
                sample_event(2, 'c', session_id='day_2', start_ns=1_000_000_000, confirmed_ns=1_000_000_000, end_ns=1_500_000_000),
                sample_calculation(3, 'a', **partial), sample_calculation(4, 'b', **dict(partial, coverage=0.125)), sample_calculation(5, 'c', session_id='day_2', **partial)]
        for name, facts in (('with', bare_facts(rules=(('eligible', ('what it does',)),))), ('without', None)):
            spool = ResultSpool(ResourceBudget(8 * 1024 * 1024), self.root / name, 2, requested_tables=('events', 'calculations'))
            for row in rows:
                spool.append(row)
            spool.seal()
            with AnalysisResult(spool, run_metadata(), 'readable_csv', report_facts=facts) as result:
                found = result.write(self.output).html_report
            if facts is None:
                self.assertIsNone(found)
                continue
            text = self.report()[0]
            # 会话的先后与事件表相同，按名称排。
            self.assertEqual(section_rows(text, 'rules')[2:], [['rule', 'count', 'total (s)', 'shortest (s)', 'longest (s)'], ['eligible', '1', '0.5', '0.5', '0.5'],
                                                               ['rule', 'count', 'total (s)', 'shortest (s)', 'longest (s)'], ['eligible', '2', '6', '2', '4']])
            self.assertEqual(ParsedPage(re.search(r'<section id="rules">.*?</section>', text, re.S)[0]).text_in('h3'), ['Session day_2', 'Session session'])
            self.assertEqual([[row[0], row[1], row[5], row[6]] for row in section_rows(text, 'quality')],
                             [['session', 'calculation', 'how many', 'lowest valid coverage'], ['day_2', 'energy_kwh', '1', '25.00%'], ['session', 'energy_kwh', '2', '12.50%']])
            self.set_aside('kept')


if __name__ == '__main__':
    unittest.main()
