"""HTML报告的共有部分（HTML-REPORT-01/A3）：文件名、七块共有内容、写出与失败时的规则、耗时与大小的写法、按需导入。

2026-12-28 | [school] liuyaoze。
输入: 测试里直接填的ReportContent（合成），以及系统临时目录里现建的小文件。
输出: 对文件名、页面内容、文件是否存在与已加载模块的断言。
预期依据: 文件名照方案第四节的表逐行手写；七块的先后照第五节；失败时的规则照第八节；大小与耗时的写法手算。
    要接了命令才能验证的规则（任务失败不写、--no-report、没有--output不写、运行记录最后写）不在这里。
约束: 每个用例用自己的临时文件夹；按需导入的用例在单独的进程里跑。
"""

import ast
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import chronaxis
from chronaxis.report import common
from chronaxis.report.common import (InputFile, OutputFile, ReportContent, RunInfo, RunTime, TaskClock, count_words, elapsed_text,
                                     input_file, logical_name, moment_text, relative_link, report_name, size_text, write_report)
from chronaxis.report.page import Column, Notes, Section, State, Table
from report_page_check import check_offline
from workspace_fixtures import test_directory

PACKAGE = Path(chronaxis.__file__).resolve().parent
CHINA = timezone(timedelta(hours=8))
STARTED = datetime(2026, 12, 28, 10, 15, 30, 987654, CHINA)
SUFFIX = '20261228_101530_987654'
NASTY = '<script>alert(1)</script> "名" & \'x\''


def content(**changes: object) -> ReportContent:
    """一份只有必填项的转换报告内容。参数: changes (object): 要换掉或加上的字段。返回: ReportContent。异常: 无。"""
    base = dict(task='can convert', result=State('converted: 1 file', 'good'), created=STARTED + timedelta(seconds=3), version='0.6.0',
                run=RunInfo(RunTime(STARTED, STARTED + timedelta(seconds=3), 3_214_000_000)))
    return ReportContent(**(base | changes))


class ReportCase(unittest.TestCase):
    """各用例共用的临时文件夹与写出、解析。"""

    def setUp(self) -> None:
        """建一个用完自动删除的文件夹。参数: 无。返回: None。异常: 无。"""
        self.root = Path(test_directory(self, prefix='report-')).resolve()

    def page(self, **changes: object) -> tuple:
        """写一份报告并解析。参数: changes (object): 见content。返回: (页面文字, ParsedPage)。异常: 被测代码的异常。"""
        path = self.root / report_name('can convert', SUFFIX)
        write_report(path, content(**changes))
        text = path.read_text(encoding='utf-8')
        path.unlink()
        return text, check_offline(self, text)


class FileNameTests(ReportCase):
    """报告的文件名与时间后缀。"""

    def test_each_row_of_the_name_table(self):
        """方案第四节“文件名”表逐行核对；分配前的名字就是去掉时间后缀的那一个；没有这类任务时报错。参数: 无。返回: None。异常: 断言失败。"""
        table = {'run': 'run_report_', 'batch run': 'batch_report_', 'can convert': 'conversion_report_', 'can decode': 'decode_report_',
                 'can compare': 'comparison_', 'inspect': 'inspect_report_', 'validate': 'validate_report_', 'explain': 'explain_report_'}
        self.assertEqual(set(common.REPORTS), set(table))
        for task, prefix in table.items():
            self.assertEqual(report_name(task, SUFFIX), prefix + SUFFIX + '.html')
            self.assertEqual(logical_name(task), prefix[:-1] + '.html')
        with self.assertRaises(KeyError):
            report_name('fast run', SUFFIX)

    def test_report_and_record_share_one_suffix(self):
        """can命令：比对报告的HTML与文本只差扩展名，另两个与记录同后缀。run、batch run：名字交给现有的PublicationNames分配，
        预期与report_name用同一后缀拼出的相同，和清单一起移进结果文件夹，清单最后一个。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.can_compare import REPORT_PREFIX
        from chronaxis.results.publication import PublicationNames
        self.assertEqual(report_name('can compare', SUFFIX), f'{REPORT_PREFIX}{SUFFIX}.html')
        for task, record in (('run', 'run_manifest.json'), ('batch run', 'batch_report.json')):
            names = (logical_name(task), record)
            publication = PublicationNames(self.root, names)
            self.assertEqual(publication.names[names[0]], report_name(task, publication.stamp))
            temporary = Path(test_directory(self, prefix='.part-', dir=self.root))
            write_report(temporary / names[0], content(task=task), self.root)
            (temporary / record).write_text('{}', encoding='utf-8')
            moved = []

            def install(source: Path, target: Path) -> None:
                """记下移动的先后再移动。参数: source (Path): 临时文件；target (Path): 正式位置。返回: None。异常: 移动错误。"""
                moved.append(target.name)
                os.rename(source, target)

            publication.publish(temporary, record, install)
            self.assertEqual(moved, [report_name(task, publication.stamp), publication.names[record]])


class CommonBlockTests(ReportCase):
    """七块共有内容。"""

    def test_all_seven_blocks_in_order_with_task_blocks_in_between(self):
        """七块都有内容，另有一块任务自己的。预期：抬头之后依次是运行、输入文件、设置、任务自己的块、输出文件、提示、运行记录，
        目录与标题一致；每一项的文字都在。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'a.blf').write_bytes(b'x' * 1234)
        text, page = self.page(
            run=RunInfo(RunTime(STARTED, STARTED + timedelta(seconds=75), 75_400_000_000), 'D:/work/convert.yaml', '--format asc', 4, 'numpy'),
            inputs=(input_file(self.root / 'a.blf', 'BLF'),), dbc_files=('D:/dbc/one.dbc', 'D:/dbc/two.dbc'),
            settings=(('range', '10 s ~ 20 s'), ('filter', None), ('file order', 'merge_by_time')),
            sections=(Section('edits', 'Edits', (Notes(['one edit']),)),),
            outputs=(OutputFile(self.root / 'a.asc', 2_345_678, 12345, 'frame', '10.000 s', '20.000 s'),),
            notes=('2 frames were skipped',), records=(self.root / f'conversion_record_{SUFFIX}.txt',))
        titles = ['Run', 'Input files', 'Settings', 'Edits', 'Output files', 'Notes', 'Run record']
        self.assertEqual(page.text_in('h2'), titles)
        self.assertEqual(page.text_in('a')[:7], titles)
        self.assertEqual((page.text_in('title'), page.text_in('h1')), (['Chronaxis conversion report'],) * 2)
        self.assertEqual(page.text_in('span'), ['converted: 1 file'])
        # 键值表：抬头两项、运行七项、DBC一项、设置两项（没有值的filter不出现）。
        self.assertEqual([value for path, value in page.texts if path.endswith('tr/th') and 'thead' not in path],
                         ['created', 'version', 'config file', 'command', 'started', 'finished', 'elapsed', 'processes', 'backend',
                          'DBC files', 'range', 'file order'])
        self.assertEqual(page.text_in('td')[:9], [
            '2026-12-28 10:15:33 +08:00', '0.6.0', 'D:/work/convert.yaml', '--format asc', '2026-12-28 10:15:30 +08:00',
            '2026-12-28 10:16:45 +08:00', '1 min 15 s', '4', 'numpy'])
        self.assertEqual(page.text_in('td')[9:], [
            '1', str(self.root / 'a.blf'), 'BLF', '1.2 kB', 'D:/dbc/one.dbc', 'D:/dbc/two.dbc', '10 s ~ 20 s', 'merge_by_time',
            '2.3 MB', '12,345 frames', '10.000 s', '20.000 s'])
        self.assertEqual(page.references[-2:], ['a.asc', f'conversion_record_{SUFFIX}.txt'])
        self.assertEqual(page.text_in('li'), ['one edit', '2 frames were skipped'])
        self.assertIn('state good', text)

    def test_blocks_without_content_are_left_out(self):
        """只有必填项。预期：只剩“运行”一块，标题与目录里都没有别的块；运行里没有的项不写标签。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.page()
        self.assertEqual(page.text_in('h2'), ['Run'])
        for label in ('config file', 'command', 'processes', 'backend', 'Notes', 'Input files'):
            self.assertNotIn(label, text)

    def test_input_table_shows_frames_and_times_only_when_given(self):
        """三种情况：都没给，表里没有这几列；一个文件给了帧数、另一个没给，只多帧数一列，没给的留空；首末时间同理。参数: 无。返回: None。异常: 断言失败。"""
        def heads(*files: InputFile) -> tuple:
            """取输入文件表的表头与格子。参数: files (InputFile): 各文件。返回: (表头, 各行HTML)。异常: 无。"""
            text, page = self.page(inputs=files)
            return [value for path, value in page.texts if path.endswith('thead/tr/th')], text.split('<tbody>\n')[1].split('</tbody>')[0]
        plain = InputFile('a.blf', 'BLF', 10)
        self.assertEqual(heads(plain)[0], ['no.', 'file', 'format', 'size'])
        titles, rows = heads(plain, InputFile('b.blf', 'BLF', 20, 1500))
        self.assertEqual(titles, ['no.', 'file', 'format', 'size', 'frames'])
        self.assertIn('<td class="n">10 bytes</td><td class="n"></td></tr>', rows)
        self.assertIn('<td class="n">20 bytes</td><td class="n">1,500</td></tr>', rows)
        titles, rows = heads(InputFile('c.asc', 'ASC', 1, 0, '0.000 s', 'not read'))
        self.assertEqual(titles, ['no.', 'file', 'format', 'size', 'frames', 'first frame', 'last frame'])
        self.assertIn('<td class="n">0</td><td>0.000 s</td><td>not read</td></tr>', rows)

    def test_input_size_comes_from_the_file_entry_without_opening_it(self):
        """把打开文件的几个入口都换成报错。预期：大小照样查得到；文件已经不在时写not available，不报错。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'a.blf'
        path.write_bytes(b'x' * 5000)
        with patch('builtins.open', side_effect=AssertionError), patch('io.open', side_effect=AssertionError), \
                patch('os.open', side_effect=AssertionError):
            self.assertEqual(input_file(path, 'BLF', frames=7), InputFile(str(path), 'BLF', 5000, 7))
        missing = input_file(self.root / 'gone.blf', 'BLF')
        self.assertIsNone(missing.size)
        self.assertIn('not available', self.page(inputs=(missing,))[0])

    def test_links_are_relative_and_survive_moving_the_folder(self):
        """输出文件在结果文件夹、子文件夹与上一级里，名称带空格、中文、#。预期：链接都是相对路径；整个文件夹搬走后，
        从新位置按链接仍找得到每个文件；另加的列照给定的表头出现。参数: 无。返回: None。异常: 断言失败。"""
        folder = self.root / 'old' / 'result'
        (folder / 'job 1').mkdir(parents=True)
        files = (folder / '电流 #1.csv', folder / 'job 1' / 'a.csv', self.root / 'old' / 'up.csv')
        for file in files:
            file.write_text('x', encoding='utf-8')
        report = write_report(folder / 'r.html', content(
            outputs=tuple(OutputFile(file, 1, 1, extra=(f'from {index}',)) for index, file in enumerate(files)), output_columns=('source files',)))
        (self.root / 'old').rename(self.root / 'new')
        moved = self.root / 'new' / 'result' / report.name
        page = check_offline(self, moved.read_text(encoding='utf-8'))
        targets = page.references[-3:]
        self.assertEqual([unquote(target) for target in targets], ['电流 #1.csv', 'job 1/a.csv', '../up.csv'])
        for target in targets:
            self.assertTrue((moved.parent / unquote(target)).is_file(), target)
        self.assertIn('source files', page.text_in('th'))
        self.assertEqual(page.text_in('td')[-1], 'from 2')
        self.assertIn('1 row', page.text_in('td'))

    def test_relative_link_special_cases(self):
        """名称里有冒号（Linux上允许）时前面加./，页面上不显示./；两者在不同盘时没有相对路径，只写绝对路径、不加链接。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.common.os.path.relpath', return_value='run:1.asc'):
            self.assertEqual(relative_link(self.root / 'x', self.root), './run:1.asc')
            text, _ = self.page(records=(self.root / 'x',))
            self.assertIn('<a href="./run%3A1.asc">run:1.asc</a>', text)
        with patch('chronaxis.report.common.os.path.relpath', side_effect=ValueError('path is on mount E:')):
            self.assertIsNone(relative_link(Path('E:/x.csv'), self.root))
            text, page = self.page(records=(self.root / 'x.csv',))
            self.assertEqual(page.text_in('li'), [str(self.root / 'x.csv')])
            self.assertEqual([target for target in page.references if not target.startswith('#')], [])

    def test_nasty_names_do_not_break_the_page(self):
        """每个文字字段都放带标签与引号的名称。预期：写得出来，解析后还原成原文，没有一处原样的标签；输入文件写的是给定的完整路径。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.page(
            result=State(NASTY, 'bad'), version=NASTY, run=RunInfo(RunTime(STARTED, STARTED, 0), NASTY, NASTY, 1, NASTY),
            inputs=(InputFile('D:/日志/' + NASTY, NASTY, 1, 1, NASTY, NASTY),), dbc_files=(NASTY,), settings=((NASTY, NASTY),),
            outputs=(OutputFile(self.root / 'a & b.csv', 1, 1, 'row', NASTY, NASTY, (NASTY,)),), output_columns=(NASTY,), notes=(NASTY,),
            records=(self.root / "it's.txt",))
        self.assertGreaterEqual(sum(value == NASTY for _, value in page.texts), 15)
        self.assertIn('D:/日志/' + NASTY, page.text_in('td'))
        self.assertIn('<a href="a%20%26%20b.csv">a &amp; b.csv</a>', text)


class WriteRuleTests(ReportCase):
    """写出：不覆盖、不留半个文件、异常原样传出、同样的内容写出同样的字节。"""

    def test_existing_file_is_never_overwritten(self):
        """同名文件已经存在。预期：FileExistsError，原文件内容不变。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / report_name('can convert', SUFFIX)
        path.write_text('mine', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            write_report(path, content())
        self.assertEqual(path.read_text(encoding='utf-8'), 'mine')

    def test_failure_half_way_leaves_no_file_and_keeps_the_error(self):
        """数据表的迭代器写到第3行时出错，分别用普通异常、磁盘满与取消。预期：传出的就是那个异常，文件夹里没有报告，
        别的文件还在。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'other.csv').write_text('x', encoding='utf-8')
        path = self.root / 'r.html'
        for error in (ValueError('bad row'), OSError(28, 'No space left on device'), KeyboardInterrupt()):
            sizes = []

            def rows():
                """给两行后出错，出错前记下文件已经建好。参数: 无。返回: 迭代器。异常: 外层的error。"""
                yield 'a',
                yield 'b',
                sizes.append(path.exists())
                raise error

            with self.assertRaises(type(error)) as caught:
                write_report(path, content(sections=(Section('rows', 'Rows', (Table((Column('x'),), rows()),)),)))
            self.assertIs(caught.exception, error)
            self.assertEqual(sizes, [True])
            self.assertEqual([item.name for item in self.root.iterdir()], ['other.csv'])

    def test_cleanup_failure_is_added_to_the_first_error(self):
        """写的时候出错，删除也失败。预期：传出的仍是最初的异常，附一句说明哪个文件没删掉。参数: 无。返回: None。异常: 断言失败。"""
        first = ValueError('first')
        with patch('chronaxis.report.common.write_page', side_effect=first), patch.object(Path, 'unlink', side_effect=PermissionError):
            with self.assertRaises(ValueError) as caught:
                write_report(self.root / 'r.html', content())
        self.assertIs(caught.exception, first)
        self.assertEqual(first.__notes__, [f'Report cleanup failed: {self.root / "r.html"}: PermissionError'])

    def test_same_content_gives_the_same_bytes(self):
        """同样的内容写两次。预期：逐字节相同，换行只有\\n；只换生成时间与耗时，别的行都相同。参数: 无。返回: None。异常: 断言失败。"""
        def write(name: str, **changes: object) -> bytes:
            """写一份并读回字节。参数: name (str): 文件名；changes (object): 见content。返回: bytes。异常: 无。"""
            return write_report(self.root / name, content(notes=('一条提示',), **changes)).read_bytes()
        first = write('1.html')
        self.assertEqual(first, write('2.html'))
        self.assertNotIn(b'\r', first)
        other = write('3.html', created=STARTED + timedelta(hours=1), run=RunInfo(RunTime(STARTED, STARTED + timedelta(seconds=3), 9_990_000_000)))
        changed = [line for line, original in zip(other.splitlines(), first.splitlines(), strict=True) if line != original]
        self.assertEqual(changed, [b'<tr><th scope="row">created</th><td>2026-12-28 11:15:30 +08:00</td></tr>',
                                   b'<tr><th scope="row">elapsed</th><td>9.99 s</td></tr>'])

    def test_the_page_never_asks_for_the_current_time(self):
        """除TaskClock外不取当前时间：把模块里取时刻与计时的两个入口都拿掉。预期：照样写得出来，而TaskClock会出错（证明拿掉的正是它们）。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.common.perf_counter_ns', None), patch('chronaxis.report.common.datetime', None):
            self.page()
            with self.assertRaises(AttributeError):
                TaskClock()


class FormatTests(unittest.TestCase):
    """耗时、大小、个数与时刻的写法，全部手算。"""

    def test_elapsed(self):
        """不到1分钟写百分之一秒，四舍五入；59.995秒进成1分钟，不写成60.00 s；1小时以上写时分秒。参数: 无。返回: None。异常: 断言失败。"""
        cases = {0: '0.00 s', 4_999_999: '0.00 s', 5_000_000: '0.01 s', 3_214_000_000: '3.21 s', 59_994_999_999: '59.99 s',
                 59_995_000_000: '1 min 00 s', 125_400_000_000: '2 min 05 s', 754_600_000_000: '12 min 35 s',
                 3_599_499_999_999: '59 min 59 s', 3_599_500_000_000: '1 h 00 min 00 s', 3_725_000_000_000: '1 h 02 min 05 s'}
        for value, expected in cases.items():
            self.assertEqual(elapsed_text(value), expected, value)

    def test_size(self):
        """按1000进位，一位小数，四舍五入：1234→1.2，1250→1.3；999950进成1.0 MB，不写成1000.0 kB。参数: 无。返回: None。异常: 断言失败。"""
        cases = {0: '0 bytes', 1: '1 byte', 999: '999 bytes', 1000: '1.0 kB', 1234: '1.2 kB', 1250: '1.3 kB', 999_949: '999.9 kB',
                 999_950: '1.0 MB', 2_345_678: '2.3 MB', 12_340_000_000: '12.3 GB', 5_678_000_000_000_000: '5,678.0 TB'}
        for value, expected in cases.items():
            self.assertEqual(size_text(value), expected, value)

    def test_counts_and_moments(self):
        """个数带千位分隔与单复数；时刻到秒为止，不四舍五入，有时区时写出与UTC的差。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual([count_words(value, 'row') for value in (0, 1, 12345)], ['0 rows', '1 row', '12,345 rows'])
        self.assertEqual(moment_text(STARTED), '2026-12-28 10:15:30 +08:00')
        self.assertEqual(moment_text(STARTED.replace(tzinfo=None)), '2026-12-28 10:15:30')

    def test_clock_uses_the_monotonic_clock(self):
        """单调时钟从100走到2_500_000_100纳秒，再走到4_000_000_100。预期：两次stop分别量到2.5秒与4秒，开始时刻不变，时刻带时区。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.common.perf_counter_ns', side_effect=[100, 2_500_000_100, 4_000_000_100]):
            clock = TaskClock()
            first, second = clock.stop(), clock.stop()
        self.assertEqual((first.elapsed_ns, second.elapsed_ns), (2_500_000_000, 4_000_000_000))
        self.assertEqual(first.started, second.started)
        self.assertIsNotNone(first.started.tzinfo)
        self.assertGreaterEqual(first.finished, first.started)


class LazyImportTests(unittest.TestCase):
    """不写报告时不加载报告的代码。"""

    def test_import_and_help_do_not_load_the_report_package(self):
        """在新进程里导入chronaxis、导入命令行并逐个显示帮助。预期：已加载的模块里没有chronaxis.report。参数: 无。返回: None。异常: 断言失败。"""
        code = '''
import contextlib, io, sys
import chronaxis
import chronaxis.cli
for command in ([], ["run"], ["batch", "run"], ["can", "convert"], ["can", "decode"], ["can", "compare"], ["inspect"], ["validate"], ["explain"]):
    with contextlib.redirect_stdout(io.StringIO()) as shown:
        try:
            chronaxis.cli.main([*command, "--help"])
        except SystemExit as error:
            assert not error.code, command
    assert "usage" in shown.getvalue().lower(), command
print([name for name in sys.modules if name.startswith("chronaxis.report")])
'''
        environment = dict(os.environ, PYTHONPATH=str(PACKAGE.parent), PYTHONUTF8='1')
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '[]'), result.stderr)

    def test_loading_the_pages_is_cheap(self):
        """加载时间直接加在任务的耗时上。在新进程里先加载三个报文文件命令，再加载它们的报告。预期：不带进计数器校正与画图这两个较大的模块
        （用得到时才加载）；报告包自己没有一个类是dataclass（定义一个约0.7毫秒，见page的说明）。参数: 无。返回: None。异常: 断言失败。"""
        code = '''
import dataclasses, sys
import chronaxis.can_cli, chronaxis.can_compare, chronaxis.can_convert, chronaxis.can_decode
heavy = {"chronaxis.results.frame_protection", "chronaxis.report.figures"}
assert not heavy & set(sys.modules)
import chronaxis.report.compare_page, chronaxis.report.convert_page, chronaxis.report.decode_page
assert not heavy & set(sys.modules), heavy & set(sys.modules)
import chronaxis.report.figures
print([name for module in list(sys.modules.values()) if module.__name__.startswith("chronaxis.report")
       for name, item in vars(module).items() if isinstance(item, type) and item.__module__ == module.__name__ and dataclasses.is_dataclass(item)])
'''
        environment = dict(os.environ, PYTHONPATH=str(PACKAGE.parent), PYTHONUTF8='1')
        result = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, encoding='utf-8', env=environment, timeout=120)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '[]'), result.stderr)

    def test_no_other_module_imports_it_at_the_top(self):
        """读全部源码：报告包以外的模块只能在函数里导入它。预期：没有一处在模块或类的层面导入，以后接命令时也守住这一条。参数: 无。返回: None。异常: 断言失败。"""
        found = []
        for path in sorted(PACKAGE.rglob('*.py')):
            relative = path.relative_to(PACKAGE)
            if relative.parts[0] == 'report':
                continue
            # 从模块往下找，不进入函数体。
            waiting = [ast.parse(path.read_text(encoding='utf-8'))]
            while waiting:
                node = waiting.pop()
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    continue
                waiting += ast.iter_child_nodes(node)
                names = [item.name for item in node.names] if isinstance(node, ast.Import) else \
                    [f'{node.module or ""}.{item.name}' for item in node.names] if isinstance(node, ast.ImportFrom) else []
                found += [f'{relative.as_posix()}: {name}' for name in names if 'report' in name.split('.')[:-1] or name.split('.')[-1] == 'report']
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
