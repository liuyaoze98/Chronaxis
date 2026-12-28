"""`chronaxis explain --output`写出的HTML报告（HTML-REPORT-01/D2）。

2026-12-28 | [school] liuyaoze。
输入: report_plan_case写的配置。
输出: 对各组说明、步骤、读取范围与设置的断言。
预期依据: 屏幕文字由各配置测试核对过，这里核对页面上每一段都有；各步骤用到的信号由配置里的表达式手算。
"""

import json
from pathlib import Path
import re
import unittest

from report_command_case import section_rows
from report_plan_case import PlanReportTests
from report_static_case import page_text

EXAMPLES = Path(__file__).resolve().parents[2] / 'examples'


class ExplainReportTests(PlanReportTests, unittest.TestCase):
    """能运行的配置，另查有错的配置与命令行上另给的设置。"""

    task = 'explain'

    def arguments(self) -> list:
        """说明能运行的那份配置，另给进程数。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        return ['explain', self.config, '--process-count', '3']

    def pieces(self, out: str) -> list:
        """把屏幕文字拆成一段一段。参数: out (str): 屏幕文字。返回: 各段，不含组名与Error、Note这类标签。异常: 无。"""
        lines = [re.sub(r'^\s*(Error: |Note: )?', '', line) for line in out.splitlines() if not re.fullmatch(r'[A-Z][a-z ]+:', line)]
        return [piece for line in lines for piece in re.split(r'; |, |(?<=\w): | ← | = |(?<=[\w)])=(?=\w)', line)]

    def test_every_piece_of_the_text_is_in_the_report(self) -> None:
        """本例与九种现成的计划（请求响应、预设、迟滞、开始结束、回看窗口等）。预期：屏幕文字拆成的每一段都在页面上。参数: 无。返回: None。异常: 断言失败。"""
        plans = [self.config, *sorted(EXAMPLES.glob('*_plan.json')), *sorted((EXAMPLES / 'm3_text_input').glob('*-plan.json'))]
        done = 0
        for path in plans:
            code, out, _ = self.cli('explain', path)
            # examples里的批量计划不是分析配置，报错由别的测试管。
            if out:
                done += 1
                with self.subTest(path=path.name):
                    shown = page_text(self.written('explain', path, code=code)[1])
                    self.assertEqual([piece for piece in self.pieces(out) if piece not in shown], [])
                    self.output.rename(self.root / path.name.replace(' ', '')[:-5])
        self.assertGreaterEqual(done, 8)

    def test_tables(self) -> None:
        """预期：各组的先后与屏幕上的相同；规则一行写着条件与时长；步骤表写着各步用到的原始信号；读取一块写着要解码的ID与样本保留多久
        （窗口往前6秒，比有效期2.5秒长）；设置里有命令行上另给的进程数。参数: 无。返回: None。异常: 断言失败。"""
        text = self.written(*self.arguments())[0]
        self.assertEqual(re.findall(r'<section id="([\w-]+)"', text), ['run', 'inputs', 'settings', 'analysis', 'sources', 'input-signals', 'derived-signals', 'events-and-windows', 'calculations', 'intervals',
                                                                       'steps', 'reading', 'outputs-and-defaults', 'notes'])
        rules = {row[0]: row[1:] for row in section_rows(text, 'events-and-windows')}
        self.assertEqual(rules['high'][0], 'condition held')
        self.assertTrue(rules['high'][1].startswith('condition power > 100 and elapsed >= 3; held for at least 1250ms; '), rules['high'][1])
        self.assertEqual(rules['window around'][0], 'from event high')
        steps = {row[0]: row[1:] for row in section_rows(text, 'steps')}
        self.assertEqual({name: row[:2] for name, row in steps.items()}, {
            'name': ['step', 'uses'], 'twice': ['derived signal', 'power'], 'high': ['rule (condition_duration)', 'power'], 'start': ['rule (rising_edge)', 'power'],
            'around': ['window (none)', 'power'], 'mean': ['calculation (sample_mean)', 'power'], 'longest': ['calculation (time_weighted_mean)', 'power']})
        self.assertEqual((steps['high'][3], steps['mean'][3]), ('in time order', 'numpy'))
        reading = section_rows(text, 'reading')
        self.assertEqual((reading[1][0], reading[1][3], reading[1][4]), ('bus', 'power', '0x200'))
        self.assertIn(['power', '6s'], reading)
        settings = {row[0]: row[1] for row in section_rows(text, 'outputs-and-defaults')}
        self.assertEqual((settings['read and decode worker process limit'], settings['records per batch limit']), ('3 (set for this call)', '4321 (set in config)'))
        self.assertRegex(text, r'process count on the command line</th><td>3<')

    def test_backend_on_the_command_line(self) -> None:
        """--backend reference。预期：设置里写明是命令行上给的，步骤表的计算后端随之改变。参数: 无。返回: None。异常: 断言失败。"""
        text = self.written('explain', self.config, '--backend', 'reference')[0]
        self.assertIn(['backend', 'reference (set on the command line)', ''], section_rows(text, 'outputs-and-defaults'))
        self.assertEqual({row[0]: row[4] for row in section_rows(text, 'steps')}['mean'], 'reference')

    def test_configuration_with_problems(self) -> None:
        """配置有错，没有东西可说明。预期：照现在报错，退出码仍为2；照样写explain_report，列出的错误与validate的相同。参数: 无。返回: None。异常: 断言失败。"""
        path = self.broken()
        plain = self.cli('explain', path)
        self.assertEqual(plain[:2], (2, ''))
        code, out, err = self.cli('explain', path, '--output', self.output)
        self.assertEqual((code, err), (2, plain[2]))
        text, page = self.report()
        self.assertEqual(out, f'html report  {next(self.output.iterdir())}\n')
        errors = json.loads(self.cli('validate', path, '--format', 'json')[1])['errors']
        self.assertEqual([row[3] for row in section_rows(text, 'problems')[1:len(errors) + 1]], [f"{item['message']} | {item['code']}" for item in errors])
        self.assertIn('<title>Chronaxis configuration explanation</title>', text)

    def test_special_characters(self) -> None:
        """文件名、条件与状态文字里有<、&、引号与中文。预期：页面正常，都原样显示。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.written('explain', self.odd())
        shown = page_text(page)
        for part in ("电压&'.asc", 'condition power < 100 and state == "<b>on&"'):
            self.assertIn(part, shown)
        self.assertEqual(text.count('<b>'), 0)


if __name__ == '__main__':
    unittest.main()
