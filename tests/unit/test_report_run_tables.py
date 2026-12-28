"""`chronaxis run`的HTML报告：结果表与事件时间线（HTML-REPORT-01/C2）。

2026-12-28 | [school] liuyaoze。
输入: 测试现写的两个ASC与分析配置（report_run_case），以及直接构造的结果。
输出: 对页面里各结果表的行、时间线上各色块与竖线位置的断言。
预期依据: 表与同一次运行的结果CSV逐格对照；位置由事件的起止手算（一像素代表的时间在各测试里写明）；上限见方案第八节。
"""

from copy import deepcopy
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from chronaxis.results import AnalysisResult
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.spool import ResultSpool
from report_command_case import section_rows
from report_page_check import ParsedPage
from report_run_case import CONFIG, RunReportCase, bare_facts, facts_table
from test_readable_results import sample_event
from test_results import run_metadata

SECOND = 1_000_000_000


def tables(text: str) -> dict:
    """取“结果表”一块的各张表。参数: text (str): 页面。返回: {小标题: 各行的格子列表，第一行是表头}，先后与页面相同。异常: 无。"""
    found = re.search(r'<section id="results">.*?</section>', text, re.S)
    parts = re.split(r'<h3>(.*?)</h3>', found[0], flags=re.S)[1:] if found else []
    return {ParsedPage(title).texts[0][1]: section_rows(f'<section id="one">{body}</section>', 'one') for title, body in zip(parts[::2], parts[1::2])}


def rows_of(text: str) -> list:
    """取时间线上各行画的东西。参数: text (str): 页面。返回: 每行一项(名称, 各色块的(横坐标, 宽度), 各竖线的横坐标)，都是像素的文字。异常: 无。"""
    found = re.search(r'<section id="timeline">.*?</section>', text, re.S)[0]
    names = [ParsedPage(name).texts[-1][1] for name in re.findall(r'(<text x="0" y="\d+">.*?</text>)', found)]
    blocks = re.findall(r'<g fill="#[0-9a-f]+" stroke="none">\n(.*?)</g>\n<g stroke="#[0-9a-f]+" stroke-width="1.5">\n(.*?)</g>', found, re.S)
    return [(name, re.findall(r'<rect x="([\d.]+)" y="\d+" width="([\d.]+)"', rects), re.findall(r'<line x1="([\d.]+)"', lines))
            for name, (rects, lines) in zip(names, blocks, strict=True)]


class ResultTableTests(RunReportCase, unittest.TestCase):
    """报告里的结果表与结果文件。"""

    def test_rows_equal_the_csv(self) -> None:
        """三张结果表都有的分析。预期：每张表的表头与每一格都与对应的CSV相同，先后是会话、事件、窗口；没有行没列出时不写“只列出前几行”。
        参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text = self.report()[0]
        found = tables(text)
        self.assertEqual(list(found), ['Session results', 'Events', 'Windows'])
        for title, name in (('Session results', 'session_results'), ('Events', 'event_results'), ('Windows', 'window_results')):
            self.assertEqual(found[title], self.table(name), title)
        self.assertEqual([len(rows) for rows in found.values()], [2, 7, 4])
        self.assertNotIn('Only the first', text)

    def test_pairs_and_aggregations(self) -> None:
        """请求响应配对与聚合。预期：两张表都在报告里，与CSV逐格相同；写数的列靠右。参数: 无。返回: None。异常: 断言失败。"""
        config = deepcopy(CONFIG)
        config['rules'][1:] = [dict(name='up', rule_type='rising_edge', condition='power > 100'), dict(name='down', rule_type='falling_edge', condition='power > 100')]
        config['sequences'] = [dict(name='pair', start='up', response='down', max_delay='5s')]
        config['aggregations'] = [dict(name='middle', source=dict(calculation='energy'), field='value', operation='quantile', q=0.5, group_by=['session_id'])]
        path = self.root / 'pairs.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        self.run_plan(config=path)
        text = self.report()[0]
        found = tables(text)
        self.assertEqual(found['Pairs'], self.table('pair_results'))
        self.assertEqual(found['Aggregations'], self.table('aggregation_results'))
        self.assertGreater(len(found['Pairs']), 2)
        self.assertIn('<th scope="col" class="n">Delay (s)</th>', text)
        self.assertIn('<th scope="col">Status</th>', text)

    def test_rows_above_the_limit(self) -> None:
        """上限换成4行，事件有6个；内存里攒的字符数也换小，行要经过片段文件。预期：只列出前4行，写明一共6行与完整内容的文件，那个文件就是事件CSV；行数不到上限的表照旧；
        结果文件夹里没有片段，临时文件夹也没有留下。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.run_page.RESULT_ROWS', 4), patch('chronaxis.report.page.StoredTable._BUFFER', 100):
            self.run_plan()
        text, parsed = self.report()
        file = self.only('event_results_*.csv').name
        self.assertEqual(tables(text)['Events'], self.table('event_results')[:5])
        self.assertEqual(tables(text)['Windows'], self.table('window_results'))
        self.assertEqual([''.join(word for _, word in ParsedPage(found).texts) for found in re.findall(r'<p class="more">.*?</p>', text)],
                         [f'Only the first 4 of 6 rows are listed. All rows: {file}'])
        self.assertIn(file, [unquote(item) for item in parsed.references])
        self.assertEqual([item.name for item in self.root.rglob('.*')], [])
        self.assertEqual({item.name.split('_2')[0] for item in self.output.iterdir()},
                         {'event_results', 'session_results', 'window_results', 'event_report', 'exports', 'run_manifest', 'run_report'})

    def test_flat_tables(self) -> None:
        """结果表选csv与jsonl。预期：报告里的结果表、规则与时间线和默认格式时逐格相同；结果文件夹里与不写报告时是同样的几个文件，没有可读CSV；
        清单除报告一项外与不写报告时相同，包括资源数。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan(config=self.write('readable.json', outputs=dict(event_report=False)))
        first = self.report()[0]
        self.set_aside('readable')
        for form in ('csv', 'jsonl'):
            with self.subTest(form=form):
                config = self.write('flat.json', outputs=dict(event_report=False, tables=form))
                manifests, names = [], []
                for number, extra in enumerate(((), ('--no-report',))):
                    with patch('chronaxis.report.run_page.RESULT_ROWS', 5):
                        self.run_plan(*extra, config=config)
                    if not extra:
                        text = self.report()[0]
                        file = self.only('events_*.' + form).name
                        self.assertIn(f'>{file}</a>, which has other columns.', text)
                        short = {title: rows[:6] for title, rows in tables(first).items()}
                        self.assertEqual(tables(text), short)
                        self.assertEqual((section_rows(text, 'rules'), rows_of(text), section_rows(text, 'quality')), (section_rows(first, 'rules'), rows_of(first), section_rows(first, 'quality')))
                    manifests.append(json.loads(self.only('run_manifest_*.json').read_text(encoding='utf-8')))
                    names.append({item.name.split('_2')[0] for item in self.output.iterdir()})
                    self.set_aside(f'{form} {number}')
                self.assertEqual(names[0] - names[1], {'run_report'})
                self.assertEqual([len(item['outputs']) for item in manifests], [len(manifests[1]['outputs']) + 1, len(manifests[1]['outputs'])])
                # 导出索引的暂存里记着各导出文件在磁盘上的编号，编号的位数每次运行可能不同，不写报告时暂存也会差几个字节。
                sizes = [item['resources'].pop('spool_reserved_bytes') for item in manifests]
                self.assertAlmostEqual(*sizes, delta=16)
                self.assertEqual(manifests[0]['resources'], manifests[1]['resources'])
                self.assertEqual(manifests[0]['row_counts'], manifests[1]['row_counts'])

    def test_no_events(self) -> None:
        """规则一次也没有成立。预期：规则写0次，没有时间线，结果表里只剩有行的表。参数: 无。返回: None。异常: 断言失败。"""
        config = deepcopy(CONFIG)
        del config['windows'], config['calculations'][1:]
        config['rules'] = [dict(name='never', rule_type='rising_edge', condition='power > 9999')]
        path = self.root / 'never.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        self.run_plan(config=path)
        text, parsed = self.report()
        self.assertEqual(section_rows(text, 'rules')[1][3:], ['0', '', '', ''])
        self.assertNotIn('timeline', parsed.ids)
        self.assertEqual(list(tables(text)), ['Session results'])


class TimelineTests(RunReportCase, unittest.TestCase):
    """时间线上各事件画在哪里。"""

    def test_positions_equal_the_event_times(self) -> None:
        """例子的数据从0秒到24秒，画图区1000像素，每秒1000/24像素。预期：high的三段[1,3)、[4,7)、[20,22)与jump的三个时刻1、4、24秒画在手算的位置；
        没有事件的never也有一行，是空的；页面写明时间与结果表相同。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text = self.report()[0]

        def x(second: float) -> str:
            """一个时刻的横坐标。参数: second (float): 秒。返回: 两位小数的像素文字。异常: 无。"""
            return f'{second * 1000 / 24:.2f}'
        # 最后一行是输入文件，另有测试。
        high, jump, never, _ = rows_of(text)
        self.assertEqual(high[0::2], ('high', []))
        self.assertEqual([begin for begin, _ in high[1]], [x(1), x(4), x(20)])
        # 宽度是两端的横坐标各自取两位小数以后再相减。
        self.assertEqual([width for _, width in high[1]], [f'{float(x(end)) - float(x(begin)):.2f}' for begin, end in ((1, 3), (4, 7), (20, 22))])
        self.assertEqual(jump, ('jump', [], [x(1), x(4), '1000.00']))
        self.assertEqual(never, ('never', [], []))
        self.assertIn('Seconds on the analysis time axis, the same as in the result tables.', text)

    def test_time_range_sets_the_axis(self) -> None:
        """配置里写了时间范围[2秒, 12秒)。预期：时间轴就是这一段，每秒100像素；high的[2,3)与[4,7)分别在0与200像素处，宽100与300。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan(config=self.write('range.json', dataset=dict(name='pack', domain=dict(start='2s', end='12s'))))
        text = self.report()[0]
        events = [(row[1], row[2], row[4]) for row in self.table('event_results')[1:]]
        self.assertEqual([item for item in events if item[0] == 'high'], [('high', '2', '3'), ('high', '4', '7')])
        self.assertEqual(rows_of(text)[0], ('high', [('0.00', '100.00'), ('200.00', '300.00')], []))
        self.assertIn('start included, end not included', facts_table(text, 'settings')['time range'])

    def result(self, rows: list, facts: object) -> None:
        """直接构造一个只有事件的结果并写出。参数: rows (list): 事件行；facts (object): RunFacts。返回: None。异常: 结果代码的异常。"""
        spool = ResultSpool(ResourceBudget(64 * 1024 * 1024), self.root / 'spool', 2, requested_tables=('events',))
        for row in rows:
            spool.append(row)
        spool.seal()
        with AnalysisResult(spool, run_metadata(), 'readable_csv', report_facts=facts) as result:
            result.write(self.output)

    def test_many_events_are_drawn_by_pixel(self) -> None:
        """时间轴0～1000秒，一像素一秒。规则many在前500秒每0.2秒有一个0.1秒长的事件，共2500个，超过2000个的上限；规则few只有一个。
        预期：many合并成0到500像素的一块，图下写明是哪条规则；few照常画；次数仍是2500。参数: 无。返回: None。异常: 断言失败。"""
        rows = [sample_event(index, f'e{index}', rule_id='many', start_ns=index * SECOND // 5, confirmed_ns=index * SECOND // 5, end_ns=index * SECOND // 5 + SECOND // 10) for index in range(2500)]
        rows.append(sample_event(2500, 'last', rule_id='few', start_ns=600 * SECOND, confirmed_ns=600 * SECOND, end_ns=700 * SECOND))
        self.result(rows, bare_facts(rules=(('many', ('a',)), ('few', ('b',))), span=(0, 1000 * SECOND)))
        text = self.report()[0]
        self.assertEqual(rows_of(text), [('many', [('0.00', '500.00')], []), ('few', [('600.00', '100.00')], [])])
        self.assertIn('Rows with more than 2,000 items are drawn by pixel, and a block there means at least one item in that stretch of time: many', text)
        self.assertEqual([row[3] for row in section_rows(text, 'rules')[1:]], ['2,500', '1'])
        self.assertEqual(len(tables(text)['Events']), 2502)

    def test_sessions_are_drawn_and_listed_apart(self) -> None:
        """两个会话各有一个事件，时间轴0～10秒。预期：每个会话一张图、一张事件表，小标题写着会话；两张表的行合起来与CSV相同，保留CSV里的会话列。
        参数: 无。返回: None。异常: 断言失败。"""
        rows = [sample_event(0, 'a', start_ns=0, confirmed_ns=0, end_ns=2 * SECOND), sample_event(1, 'b', session_id='day_2', start_ns=5 * SECOND, confirmed_ns=5 * SECOND, end_ns=9 * SECOND)]
        self.result(rows, bare_facts(rules=(('eligible', ('a',)),), span=(0, 10 * SECOND)))
        text = self.report()[0]
        self.assertEqual(rows_of(text), [('eligible', [('500.00', '400.00')], []), ('eligible', [('0.00', '200.00')], [])])
        found = tables(text)
        self.assertEqual(list(found), ['Session day_2: Events', 'Session session: Events'])
        head, *listed = self.table('event_results')
        self.assertEqual(head[0], 'Session')
        self.assertEqual([found[title][0] for title in found], [head, head])
        self.assertEqual([row for title in found for row in found[title][1:]], listed)
        self.assertEqual(ParsedPage(text).text_in('h3')[:2], ['Session day_2', 'Session session'])


if __name__ == '__main__':
    unittest.main()
