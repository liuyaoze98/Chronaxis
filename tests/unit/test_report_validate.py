"""`chronaxis validate --output`写出的HTML报告（HTML-REPORT-01/D2）。

2026-12-28 | [school] liuyaoze。
输入: report_plan_case写的配置，能运行的一份、有错的几份。
输出: 对结论、错误表、提示与退出码的断言。
预期依据: 错误的字段、原因、改法与位置以同一条命令的JSON输出为准（它由配置检查的各测试核对过）；配置有错时退出码不变、照样写报告。
"""

from copy import deepcopy
import json
import re
import unittest

from report_command_case import section_rows
from report_plan_case import CONFIG, PlanReportTests
from report_static_case import page_text


class ValidateReportTests(PlanReportTests, unittest.TestCase):
    """能运行的配置。"""

    task = 'validate'
    least = 5

    def arguments(self) -> list:
        """检查能运行的那份配置。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        return ['validate', self.config]

    def test_result_and_notes(self) -> None:
        """预期：一句话结果用表示通过的颜色，与屏幕上的原话相同；个数一行、读过什么的说明与每条Note都在页面上；输入文件写了大小，没有要改的地方一块。
        参数: 无。返回: None。异常: 断言失败。"""
        out = self.cli(*self.arguments())[1].splitlines()
        text, page = self.written(*self.arguments())
        self.assertEqual([page.text_in('span')[0]], [line for line in out if line.startswith('Static check')])
        self.assertIn('<span class="state good">', text)
        shown = page_text(page)
        notes = [line.removeprefix('Note: ') for line in out if line.startswith('Note: ')]
        self.assertGreater(len(notes), 5)
        for line in [*notes, next(line for line in out if line.startswith('This check did not read')), '1 source(s), 2 signal(s), 2 event rule(s), 2 calculation(s)', 'Analysis pack', str(self.config)]:
            self.assertIn(line, shown)
        self.assertEqual([row[1:] for row in section_rows(text, 'inputs')], [['file', 'format', 'size']] + [[str(self.root / name), 'ASC', f'{(self.root / name).stat().st_size} bytes'] for name in ('a.asc', 'b.asc')])
        self.assertIn(str(self.root / 'x.dbc'), shown)
        self.assertEqual(re.findall(r'<section id="([\w-]+)"', text), ['run', 'inputs', 'settings', 'notes'])

    def test_missing_input_file(self) -> None:
        """配置里的ASC还不存在。预期：与现在一样能通过检查，输入文件表写not available。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'b.asc').unlink()
        self.assertEqual([row[3] for row in section_rows(self.written(*self.arguments())[0], 'inputs')][1:], [f'{(self.root / "a.asc").stat().st_size} bytes', 'not available'])

    def test_plan_that_loads_but_cannot_run(self) -> None:
        """字段都对，但没有写任何规则与计算。预期：退出码2；结论用表示失败的颜色；屏幕上的每条Error都列在要改的地方。参数: 无。返回: None。异常: 断言失败。"""
        config = {key: value for key, value in CONFIG.items() if key not in ('derived', 'rules', 'windows', 'calculations')}
        path = self.write('empty.json', config)
        out = self.cli('validate', path)[1].splitlines()
        text, page = self.written('validate', path, code=2)
        self.assertEqual(page.text_in('span')[0], 'Static check failed: fix the problems below.')
        errors = [line.removeprefix('Error: ') for line in out if line.startswith('Error: ')]
        self.assertGreater(len(errors), 0)
        self.assertEqual([row[1] for row in section_rows(text, 'problems')[1:]], errors)
        self.assertEqual(text.count('<span class="state bad">'), len(errors) + 1)

    def test_several_sources_and_special_characters(self) -> None:
        """两个来源，文件名里有&、引号与中文。预期：输入文件按来源分成两张表；原样显示，页面正常。参数: 无。返回: None。异常: 断言失败。"""
        config = deepcopy(CONFIG)
        (self.root / 'table.csv').write_text('time,u\n0,1\n1,2\n', encoding='utf-8')
        config['sources'].append(dict(name='table', source_type='signal_csv', paths=['table.csv'], time_column='time', time=dict(time_type='relative', unit='s')))
        config['signals'].append(dict(name='u', source='table', field='u', unit='V', valid_for='2s'))
        for item in config['signals'][:2]:
            item['source'] = 'bus'
        path = self.odd(sources=[dict(config['sources'][0], paths=["电压&'.asc", 'b.asc'], file_merge='strict_validation'), config['sources'][1]], signals=config['signals'], execution=dict(process_count=1))
        text, page = self.written('validate', path)
        self.assertEqual(text.count('<b>'), 0)
        self.assertEqual(page.text_in('h3')[:2], ['source bus', 'source table'])
        for part in (str(self.root / "电压&'.asc"), str(self.root / 'table.csv')):
            self.assertIn(part, page_text(page))


class ValidateProblemReportTests(PlanReportTests, unittest.TestCase):
    """有错的配置。"""

    task = 'validate'
    code = 2
    least = 8

    def arguments(self) -> list:
        """检查改错三处的那份配置。参数: 无。返回: chronaxis后面的参数。异常: OSError。"""
        self.broken()
        return ['validate', self.root / 'bad.json']

    def prepare(self) -> None:
        """先把有错的配置写好，免得算成命令新写的文件。参数: 无。返回: None。异常: OSError。"""
        super().prepare()
        self.broken()

    def screen(self, text: str) -> str:
        """屏幕上行列写了两遍，页面只写line与column那一种。参数: text (str): 屏幕文字。返回: 去掉“:行:列”。异常: 无。"""
        return re.sub(r':\d+:\d+ \(line', ' (line', text)

    def test_every_problem_is_listed(self) -> None:
        """预期：错误表一条一行，字段、原因、改法、当前值、名称、种类、行列都与JSON里的相同；还没检查的部分也列出；结论写明有几条。参数: 无。返回: None。异常: 断言失败。"""
        document = json.loads(self.cli(*self.arguments(), '--format', 'json')[1])
        text, page = self.written(*self.arguments(), code=2)
        errors = document['errors']
        self.assertGreaterEqual(len(errors), 3)
        self.assertGreater(len(document['blocked_checks']), 0)
        self.assertEqual(page.text_in('span')[0], f'the configuration cannot be used: {len(errors)} problems to fix')
        rows = section_rows(text, 'problems')
        self.assertEqual(rows[0], ['no.', 'where', 'field and item', 'problem and its kind', 'how to fix it', 'current value'])
        self.assertEqual(rows[1:len(errors) + 1], [[str(number), f"line {item['line']}, column {item['column']}", ' | '.join(filter(None, (item['path'], item['object_name']))), f"{item['message']} | {item['code']}", item['hint'] or '', item['value'] or '']
                                                   for number, item in enumerate(errors, 1)])
        self.assertIn('nmae<&', rows[1][2])
        self.assertEqual(rows[len(errors) + 1:], [['field', 'why'], *([item['path'], item['reason']] for item in document['blocked_checks'])])

    def test_file_problems(self) -> None:
        """配置文件不存在、DBC不存在、内容不是合法的JSON、错误在导入的文件里。预期：退出码与不写报告时相同（文件错误1，其余2），都写报告；
        错误在导入的文件里时写出那个文件。参数: 无。返回: None。异常: 断言失败。"""
        lost = deepcopy(CONFIG)
        lost['sources'][0]['dbc_by_channel'] = {'1': 'lost.dbc'}
        self.write('part.json', dict(config_version=4, rules=[dict(name='x', rule_type='nope', condition='power > 1')]))
        whole = {key: value for key, value in CONFIG.items() if key != 'rules'}
        cases = dict(missing=(self.root / 'missing.json', 1), dbc=(self.write('lost.json', lost), 1), syntax=(self.write('syntax.json', '{"a": }'), 2),
                     imported=(self.write('imports.json', dict(whole, imports=['part.json'])), 2))
        for name, (path, code) in cases.items():
            with self.subTest(name=name):
                plain = self.cli('validate', path)
                self.assertEqual((plain[0], plain[1]), (code, ''))
                shown = page_text(self.written('validate', path, code=code)[1])
                self.assertIn('the configuration cannot be used: ', shown)
                if name == 'imported':
                    self.assertIn(str(self.root / 'part.json'), shown)
                self.output.rename(self.root / name)


if __name__ == '__main__':
    unittest.main()
