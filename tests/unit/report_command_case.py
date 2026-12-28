"""三个报文文件命令（can convert、can decode、can compare）的HTML报告共同的规则，由各自的测试模块继承（HTML-REPORT-01/B）。

2026-12-28 | [school] liuyaoze。
输入: 各子类给出一条能写出结果的命令、一条中途失败的命令与对应的Python函数；数据是测试现写的小文件。
输出: 对结果文件夹、屏幕文字、JSON摘要与页面内容的断言。
预期依据: 方案HTML-REPORT-01第四节（文件名、开关、屏幕与JSON）与第八节（什么时候不写、先后、不覆盖、同一份输入同一份报告）。
约束: 本模块自己没有测试；CommandReportTests不是TestCase，直接加载时不会被收集。
"""

import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch
from urllib.parse import unquote

import chronaxis
from chronaxis.cli import main
from report_page_check import ParsedPage, check_offline
from workspace_fixtures import test_directory

STAMP = re.compile(r'\d{8}_\d{6}_\d{6}')  # 结果文件名里的时间后缀。
_MOMENTS = re.compile(r'(<tr><th scope="row">(?:created|started|finished|elapsed)</th><td>)[^<]*')
_NUMBER = re.compile(r'\d[\w.,:/\-]*')


def report_without_times(text: str) -> str:
    """去掉页面里每次运行都不同的内容：时间后缀、生成与起止时刻、耗时。参数: text (str): 页面。返回: str。异常: 无。"""
    return _MOMENTS.sub(r'\1', STAMP.sub('STAMP', text))


def record_without_times(text: str) -> str:
    """去掉运行记录里每次运行都不同的内容：时间后缀与生成时刻一行。参数: text (str): 记录文字。返回: str。异常: 无。"""
    return re.sub(r'(?m)^created .*$', 'created', STAMP.sub('STAMP', text))


def numbers_missing(record: str, page: ParsedPage) -> list:
    """运行记录里出现、页面上却找不到的数。

    参数: record (str): 运行记录的文字；page (ParsedPage): 解析后的页面。
    返回: 缺的数（连同紧接着的字母与标点，例如'0x1E5'、'2026-07-03'），按出现的先后；都有时为空列表。异常: 无。
    """
    shown = set(_NUMBER.findall(' '.join([text for _, text in page.texts] + [unquote(item) for item in page.references])))
    return [number for number in _NUMBER.findall(record) if number not in shown]


def section_rows(text: str, key: str) -> list:
    """取页面里一块的数据表各行。

    参数: text (str): 页面；key (str): 块的锚点。返回: 各行的格子文字列表（一格里分几行时以' | '相连），含表头行；没有这一块时为空列表。异常: 无。
    """
    found = re.search(rf'<section id="{key}">.*?</section>', text, re.S)
    rows = []
    for table in re.findall(r'<table class="data">.*?</table>', found[0], re.S) if found else []:
        for row in re.findall(r'<tr>(.*?)</tr>', table, re.S):
            cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.S)
            rows.append([' | '.join(''.join(text for _, text in ParsedPage(part).texts) for part in cell.split('<br>')) for cell in cells])
    return rows


class CommandReportTests:
    """各命令都要守的规则。子类同时继承unittest.TestCase，并给出下面几项。"""

    task = ''  # 任务类型，例如'can convert'。
    record_prefix = ''  # 运行记录文件名里时间后缀之前的部分。
    report_prefix = ''  # 报告文件名里时间后缀之前的部分。
    page_module = ''  # 写这个页面的模块。
    record_function = ''  # 排运行记录文字的函数，用来查先后。
    success = 0  # 命令成功时的退出码。

    def setUp(self) -> None:
        """建临时文件夹并写好输入。参数: 无。返回: None。异常: OSError。"""
        self.root = Path(test_directory(self, prefix='report-')).resolve()
        self.output = self.root / 'out 结果'
        self.prepare()

    def prepare(self) -> None:
        """在self.root里写好输入文件。参数: 无。返回: None。异常: OSError。"""
        raise NotImplementedError

    def arguments(self) -> list:
        """能写出结果的一条命令，不含--output。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        raise NotImplementedError

    def failing(self) -> list:
        """读完输入才失败的一条命令，不含--output。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        raise NotImplementedError

    def call(self, **options: object) -> object:
        """用Python函数运行同一件事，结果写进self.output。参数: options (object): 另给的参数，例如report=False。返回: 结果对象。异常: 运行错误。"""
        raise NotImplementedError

    def cli(self, *arguments: str) -> tuple:
        """在本进程里运行命令行。参数: arguments (str): chronaxis后面的参数。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(item) for item in arguments])
        return code, out.getvalue(), err.getvalue()

    def succeed(self, *extra: str) -> str:
        """运行能写出结果的那条命令。参数: extra (str): 另加的参数。返回: 标准输出。异常: 断言失败。"""
        code, out, err = self.cli(*self.arguments(), '--output', self.output, *extra)
        self.assertEqual((code, err), (self.success, ''))
        return out

    def only(self, pattern: str) -> Path:
        """结果文件夹里符合写法的唯一一个文件。参数: pattern (str): 通配符。返回: Path。异常: 断言失败。"""
        found = list(self.output.glob(pattern))
        self.assertEqual(len(found), 1, pattern)
        return found[0]

    def set_aside(self, name: str) -> Path:
        """把结果文件夹改名，好让同一条命令再写一遍到同一个位置。参数: name (str): 新名字。返回: 新位置。异常: OSError。"""
        return self.output.rename(self.root / name)

    def report(self) -> tuple:
        """读结果文件夹里的报告。参数: 无。返回: (页面文字, ParsedPage)。异常: 断言失败。"""
        text = self.only(self.report_prefix + '*.html').read_text(encoding='utf-8')
        return text, check_offline(self, text)

    def test_report_is_written_by_default_next_to_the_record(self) -> None:
        """不写任何开关。预期：报告与运行记录同一个时间后缀；屏幕上恰好多一行html report，写着完整路径；页面的一句话结果就是屏幕第一行说的；
        命令行参数与运行记录的链接都在页面里。参数: 无。返回: None。异常: 断言失败。"""
        out = self.succeed()
        record, page = self.only(self.record_prefix + '*.txt'), self.only(self.report_prefix + '*.html')
        self.assertEqual(STAMP.findall(record.name), STAMP.findall(page.name))
        self.assertEqual([line.removeprefix('html report').strip() for line in out.splitlines() if line.startswith('html report ')], [str(page)])
        text, parsed = self.report()
        first = out.splitlines()[0]
        label, words = first.split(None, 1)
        # 屏幕第一行是“converted …”“decoded …”，或“result …”（这时标签只是标签，不属于那句话）。
        self.assertEqual(parsed.text_in('span')[0], words if label == 'result' else f'{label}: {words}')
        command = next(value for path, value in parsed.texts if value.startswith('chronaxis ' + self.task))
        self.assertIn('"' + str(self.output) + '"', command)
        self.assertEqual(unquote(parsed.references[-1]), record.name)
        self.assertIn('elapsed', parsed.text_in('th'))

    def test_every_number_of_the_record_is_in_the_report(self) -> None:
        """覆盖面大的一份例子。预期：运行记录里出现的每个数在页面上都找得到。参数: 无。返回: None。异常: 断言失败。"""
        self.succeed()
        record = self.only(self.record_prefix + '*.txt').read_text(encoding='utf-8')
        self.assertGreater(len(_NUMBER.findall(record)), 30)
        self.assertEqual(numbers_missing(record, self.report()[1]), [])

    def test_no_report_switch(self) -> None:
        """--no-report与report=False。预期：都不写HTML，也不加载报告的代码；运行记录与默认时逐字节相同（时间后缀与时刻除外）；
        屏幕只少html report一行；其余输出文件逐字节相同；结果对象的html_report为None。参数: 无。返回: None。异常: 断言失败。"""
        shown = self.succeed()
        first = self.set_aside('first')
        plain = self.succeed('--no-report')
        self.assertEqual(list(self.output.glob('*.html')), [])

        def content(folder: Path) -> dict:
            """读结果文件夹里报告以外的文件。参数: folder (Path): 文件夹。返回: {去掉时间后缀的文件名: 内容}。异常: OSError。"""
            return {STAMP.sub('STAMP', item.name): record_without_times(item.read_text(encoding='utf-8')) if item.suffix == '.txt' else item.read_bytes()
                    for item in folder.iterdir() if item.suffix != '.html'}
        self.assertEqual(content(self.output), content(first))
        lines = [line for line in shown.splitlines() if not line.startswith('html report ')]
        self.assertEqual(STAMP.sub('STAMP', plain).splitlines(), STAMP.sub('STAMP', '\n'.join(lines)).splitlines())
        self.assertEqual(len(shown.splitlines()), len(lines) + 1)
        self.set_aside('second')
        result = self.call(report=False)
        self.assertIsNone(result.html_report)
        self.assertEqual(content(self.output), content(first))
        self.set_aside('third')
        code = 'import sys\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\nassert not [name for name in sys.modules if name.startswith("chronaxis.report")]\nraise SystemExit(code)'
        environment = dict(os.environ, PYTHONPATH=str(Path(chronaxis.__file__).resolve().parent.parent), PYTHONUTF8='1')
        done = subprocess.run([sys.executable, '-B', '-c', code, *map(str, self.arguments()), '--output', str(self.output), '--no-report'],
                              capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual(done.returncode, self.success, done.stderr)

    def test_json_summary(self) -> None:
        """--json。预期：默认时多一个html_report字段，值是报告的完整路径；--no-report时没有这个字段，其余字段相同。参数: 无。返回: None。异常: 断言失败。"""
        with_report = json.loads(self.succeed('--json'))
        self.assertEqual(with_report.pop('html_report'), str(self.only(self.report_prefix + '*.html')))
        self.set_aside('first')
        without = json.loads(self.succeed('--json', '--no-report'))
        self.assertEqual(sorted(without), sorted(with_report))

    def test_python_function(self) -> None:
        """从Python调用。预期：默认写报告，html_report是它的绝对路径；页面里有耗时，没有命令行。参数: 无。返回: None。异常: 断言失败。"""
        result = self.call()
        self.assertEqual(result.html_report, self.only(self.report_prefix + '*.html'))
        self.assertTrue(result.html_report.is_absolute())
        titles = self.report()[1].text_in('th')
        self.assertIn('elapsed', titles)
        self.assertNotIn('command', titles)

    def test_failed_task_writes_nothing(self) -> None:
        """任务读完输入才失败。预期：退出码1，结果文件夹里什么也没有，屏幕上没有html report。参数: 无。返回: None。异常: 断言失败。"""
        code, out, err = self.cli(*self.failing(), '--output', self.output)
        self.assertEqual((code, out), (1, ''), err)
        self.assertEqual(list(self.output.glob('*')) if self.output.exists() else [], [])

    def test_report_is_written_before_the_record(self) -> None:
        """排运行记录的文字时查一次文件夹。预期：这时报告已经写完整，运行记录还没有内容。参数: 无。返回: None。异常: 断言失败。"""
        module, name = self.record_function.rsplit('.', 1)
        original, seen = getattr(sys.modules[module], name), []

        def spy(document: dict) -> str:
            """记下这时的文件再排文字。参数: document (dict): 记录的内容。返回: 原函数的文字。异常: 断言失败。"""
            seen.append(self.report()[0].endswith('</html>\n'))
            self.assertEqual([item.stat().st_size for item in self.output.glob(self.record_prefix + '*.txt') if item.stat().st_size], [])
            return original(document)
        with patch(self.record_function, spy):
            self.succeed()
        self.assertEqual(seen, [True])

    def test_existing_report_is_not_overwritten(self) -> None:
        """要写的报告名已经有文件（把取名的函数换成固定的名字）。预期：退出码1；那个文件不变；本次的其他文件都已清理。参数: 无。返回: None。异常: 断言失败。"""
        self.output.mkdir()
        (self.output / 'mine.html').write_text('mine', encoding='utf-8')
        with patch(self.page_module + '.report_name', lambda task, suffix: 'mine.html'):
            code, out, err = self.cli(*self.arguments(), '--output', self.output)
        self.assertEqual((code, out), (1, ''), err)
        self.assertIn('mine.html', err)
        self.assertEqual({item.name: item.read_text(encoding='utf-8') for item in self.output.iterdir()}, {'mine.html': 'mine'})

    def test_failure_while_writing_the_report(self) -> None:
        """写报告时磁盘满。预期：任务算失败，退出码1，报错原样给出，本次的文件（含写了一半的报告）都已清理。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.common.write_page', side_effect=OSError(28, 'No space left on device')):
            code, out, err = self.cli(*self.arguments(), '--output', self.output)
        self.assertEqual((code, out), (1, ''))
        self.assertIn('No space left on device', err)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_same_input_gives_the_same_report(self) -> None:
        """同一条命令写两遍到同一个位置。预期：除时间后缀、生成与起止时刻、耗时外逐字节相同，换行只有\\n。参数: 无。返回: None。异常: 断言失败。"""
        self.succeed()
        first = self.report()[0]
        self.assertNotIn(b'\r', self.only('*.html').read_bytes())
        self.set_aside('first')
        self.succeed()
        self.assertEqual(report_without_times(self.report()[0]), report_without_times(first))
