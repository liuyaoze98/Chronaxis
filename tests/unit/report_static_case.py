"""三个只显示在屏幕上的命令（inspect、validate、explain）写--output时共同的规则，由各自的测试模块继承（HTML-REPORT-01/D）。

2026-12-28 | [school] liuyaoze。
输入: 各子类给出一条命令与它的退出码；数据是测试现写的小文件。
输出: 对屏幕文字、JSON、退出码、结果文件夹与页面内容的断言。
预期依据: 方案HTML-REPORT-01第四节（文件名、写了--output才出报告）与第八节（不覆盖、同一份输入同一份报告）；
    不写--output时屏幕与原来逐字节相同，各子类用写死的文字或产品里排文字的函数核对。
约束: 本模块自己没有测试；StaticReportTests不是TestCase，直接加载时不会被收集。
"""

from collections import Counter
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

import chronaxis
from chronaxis.cli import main
from report_command_case import STAMP, report_without_times
from report_page_check import ParsedPage, check_offline
from workspace_fixtures import test_directory

_NUMBER = re.compile(r'\d[\w.:\-]*')


def numbers(text: str) -> list:
    """一段文字里的数，去掉千位分隔，不含后面的标点。参数: text (str): 文字。返回: 例如['2026-07-03', '15:59:06.000', '0x1E5', '1234']，按出现的先后。异常: 无。"""
    return [item.rstrip('.:-') for item in _NUMBER.findall(re.sub(r'(?<=\d),(?=\d{3})', '', text))]


def page_text(page: ParsedPage) -> str:
    """页面上全部看得到的文字，各格之间以空格相连。参数: page (ParsedPage): 解析后的页面。返回: str。异常: 无。"""
    return ' '.join(text for path, text in page.texts if 'style' not in path.split('/'))


class StaticReportTests:
    """各命令都要守的规则。子类同时继承unittest.TestCase，并给出下面几项。"""

    task = ''  # 命令名，例如'inspect'。
    page_module = ''  # 写这个页面的模块。
    code = 0  # self.arguments()那条命令的退出码。
    least = 20  # 那条命令的屏幕上至少有几个数，免得什么都没核对。

    def setUp(self) -> None:
        """建临时文件夹并写好输入。参数: 无。返回: None。异常: OSError。"""
        self.root = Path(test_directory(self, prefix='report-')).resolve()
        self.output = self.root / 'new' / 'out 结果'
        self.prepare()

    def prepare(self) -> None:
        """在self.root里写好输入文件。参数: 无。返回: None。异常: OSError。"""
        raise NotImplementedError

    def arguments(self) -> list:
        """覆盖面大的一条命令，不含--output。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        raise NotImplementedError

    def screen(self, text: str) -> str:
        """屏幕文字里要在页面上找到的部分。参数: text (str): 屏幕文字。返回: str，默认是全部；子类可以去掉页面上换了写法的数。异常: 无。"""
        return text

    def process(self, code: str, *arguments: str) -> subprocess.CompletedProcess:
        """另开一个进程运行一段程序。参数: code (str): Python程序，参数在sys.argv[1:]；arguments (str): 各个参数。返回: 结束的进程，文字为UTF-8。异常: 断言失败，包括退出码不对。"""
        environment = dict(os.environ, PYTHONPATH=str(Path(chronaxis.__file__).resolve().parent.parent), PYTHONUTF8='1')
        done = subprocess.run([sys.executable, '-B', '-c', code, *map(str, arguments)], capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual(done.returncode, self.code, done.stderr)
        return done

    def cli(self, *arguments: str) -> tuple:
        """在本进程里运行命令行。参数: arguments (str): chronaxis后面的参数。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(item) for item in arguments])
        return code, out.getvalue(), err.getvalue()

    def report(self) -> tuple:
        """读结果文件夹里唯一的文件。参数: 无。返回: (页面文字, ParsedPage)。异常: 断言失败，包括文件夹里还有别的文件。"""
        path, = self.output.iterdir()
        self.assertRegex(path.name, rf'^{self.task}_report_{STAMP.pattern}\.html$')
        text = path.read_text(encoding='utf-8')
        return text, check_offline(self, text)

    def written(self, *arguments: str, code: int = 0) -> tuple:
        """运行一条命令并读它写出的报告。

        参数: arguments (str): chronaxis后面的参数，不含--output；code (int): 应有的退出码。
        返回: (页面文字, ParsedPage)。异常: 断言失败。
        """
        found, out, err = self.cli(*arguments, '--output', self.output)
        self.assertEqual(found, code, out + err)
        return self.report()

    def test_without_output_nothing_changes(self) -> None:
        """不写--output，另开一个进程运行。预期：与写了--output时屏幕上的内容相同，只少html report一行；不加载报告的代码；不写任何文件。
        参数: 无。返回: None。异常: 断言失败。"""
        before = sorted(self.root.rglob('*'))
        done = self.process('import sys\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\n'
                            'assert not [name for name in sys.modules if name.startswith("chronaxis.report")]\nraise SystemExit(code)', *self.arguments())
        self.assertEqual(sorted(self.root.rglob('*')), before)
        found, out, err = self.cli(*self.arguments(), '--output', self.output)
        page, = self.output.iterdir()
        self.assertEqual((found, out, err), (self.code, done.stdout + f'html report  {page}\n', done.stderr))

    def test_no_input_is_read_for_the_report(self) -> None:
        """另开进程，记下打开过临时文件夹里的哪些文件、各几次。预期：写报告时与不写时相同，只多新建的报告一个文件。参数: 无。返回: None。异常: 断言失败。"""
        code = ('import json, os, sys\nfound = []\nroot = os.path.normcase(sys.argv.pop(1))\n'
                'def hook(event, values):\n    if event == "open" and isinstance(values[0], str) and os.path.normcase(os.path.abspath(values[0])).startswith(root):\n        found.append(os.path.abspath(values[0]))\n'
                'sys.addaudithook(hook)\nfrom chronaxis.cli import main\ncode = main(sys.argv[1:])\nprint(json.dumps(found))\nraise SystemExit(code)')
        plain, written = (Counter(json.loads(self.process(code, self.root, *self.arguments(), *more).stdout.splitlines()[-1])) for more in ((), ('--output', self.output)))
        page, = self.output.iterdir()
        self.assertGreater(len(plain), 0)
        self.assertEqual(written, plain + Counter([str(page)]))

    def test_json_gets_one_more_field(self) -> None:
        """--format json。预期：写了--output时多一个html_report字段，值是报告的完整路径，其余与不写时相同，仍是一行。参数: 无。返回: None。异常: 断言失败。"""
        plain, written = (self.cli(*self.arguments(), '--format', 'json', *more) for more in ((), ('--output', self.output)))
        self.assertEqual((plain[0], written[0], plain[2], written[2]), (self.code, self.code, '', ''))
        self.assertEqual(written[1].count('\n'), 1)
        document = json.loads(written[1])
        page, = self.output.iterdir()
        self.assertEqual(document.pop('html_report'), str(page))
        self.assertEqual(document, json.loads(plain[1]))

    def test_every_number_on_the_screen_is_in_the_report(self) -> None:
        """覆盖面大的一份例子。预期：屏幕上出现的每个数在页面上都找得到（千位分隔不算）；页面写着用过的命令行。参数: 无。返回: None。异常: 断言失败。"""
        _, out, err = self.cli(*self.arguments())
        page = self.written(*self.arguments(), code=self.code)[1]
        shown = set(numbers(page_text(page)))
        wanted = numbers(self.screen(out + err))
        self.assertGreaterEqual(len(wanted), self.least)
        self.assertEqual([number for number in wanted if number not in shown], [])
        self.assertTrue(any(text.startswith(f'chronaxis {self.task} ') for _, text in page.texts))

    def test_existing_file_is_not_overwritten(self) -> None:
        """要写的报告名已经有文件（把取名的函数换成固定的名字）。预期：退出码1，那个文件不变，屏幕上的结果照样给出，错误输出写明原因；JSON也照样给出，没有html_report。
        参数: 无。返回: None。异常: 断言失败。"""
        self.output.mkdir(parents=True)
        (self.output / 'mine.html').write_text('mine', encoding='utf-8')
        for more in ((), ('--format', 'json')):
            with self.subTest(more=more):
                plain = self.cli(*self.arguments(), *more)
                with patch(self.page_module + '.report_name', lambda task, suffix: 'mine.html'):
                    code, out, err = self.cli(*self.arguments(), *more, '--output', self.output)
                self.assertEqual((code, out), (1, plain[1]))
                self.assertTrue(err.startswith(plain[2] + 'Report file operation failed: '), err)
                self.assertIn('mine.html', err)
                self.assertEqual({item.name: item.read_text(encoding='utf-8') for item in self.output.iterdir()}, {'mine.html': 'mine'})

    def test_folder_that_cannot_be_made(self) -> None:
        """--output指着一个已有的文件。预期：退出码1，马上报错，不先做检查或读输入；那个文件不变。参数: 无。返回: None。异常: 断言失败。"""
        target = self.root / 'taken'
        target.write_text('mine', encoding='utf-8')
        code, out, err = self.cli(*self.arguments(), '--output', target)
        self.assertEqual((code, out), (1, ''))
        self.assertRegex(err, r'^Report file operation failed: .*taken')
        self.assertEqual(target.read_text(encoding='utf-8'), 'mine')

    def test_same_input_gives_the_same_report(self) -> None:
        """同一条命令写两遍到同一个位置。预期：除时间后缀、生成与起止时刻、耗时外逐字节相同，换行只有\\n。参数: 无。返回: None。异常: 断言失败。"""
        first = self.written(*self.arguments(), code=self.code)[0]
        self.assertNotIn(b'\r', next(self.output.iterdir()).read_bytes())
        self.output.rename(self.root / 'first')
        self.assertEqual(report_without_times(self.written(*self.arguments(), code=self.code)[0]), report_without_times(first))
