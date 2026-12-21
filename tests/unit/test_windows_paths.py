"""Windows路径的写法与报错（WIN-PATH-01）：双引号里的反斜杠、路径里的控制字符、命令行路径里的引号。

2026-12-18 | [school] liuyaoze。
输入: 测试里写进临时目录的小配置文件（YAML、JSON、批量配置），路径文字照BL-14实测时用户可能写出的样子；
    来源是一个不存在的ASC文件名、信号按字节取值（不读DBC），建立计划时不访问输入文件。
输出: 对报错代码、字段位置、提示文字的断言；正常写法建立计划成功的断言；命令行参数检查的返回文字。
预期依据: Docs/Decisions/WIN-PATH-01.md第2—4项；Docs/Plans/WIN-PATH-01.md第二节的实测表。
约束: 只建立计划，不运行分析、不读输入文件；只往临时目录写配置文件。
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, PlanValidationError
from chronaxis.planning.plan import load_analysis_plan
from chronaxis.batch.models import BatchPlan
from chronaxis.cli import quoted_argument
from chronaxis.configuration.json_parser import BACKSLASH_HINT
from chronaxis.configuration.yaml_parser import QUOTED_ESCAPE_HINT

# 一份只有一个ASC来源、一个按字节取值信号、一项积分的最小YAML；{path}处换成各种路径写法（已带引号或不带）。
YAML = '''config_version: 4
dataset:
  name: windows_path
sources:
  - paths: {path}
signals:
  - name: mode
    valid_for: 3s
    field:
      channel: 1
      frame_id: '0x123'
      bits:
        byte: 0
calculations:
  - name: total
    operation: integral
    expr: mode
'''


class WindowsPathTests(unittest.TestCase):
    """配置里路径的各种写法：能用的照常建立计划，双引号里的反斜杠与控制字符给出针对性的报错。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 无。"""
        self.folder_object = TemporaryDirectory()
        self.folder = Path(self.folder_object.name)

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self.folder_object.cleanup()

    def load(self, text: str, name: str = 'analysis.yaml') -> AnalysisPlan:
        """把配置文字写进临时目录并建立计划。

        参数: text (str): 配置文字；name (str): 文件名，后缀决定按YAML还是JSON读。
        返回: AnalysisPlan。异常: PlanValidationError原样传出。
        """
        target = self.folder / name
        target.write_text(text, encoding='utf-8')
        return load_analysis_plan(target)

    def failure(self, text: str, name: str = 'analysis.yaml') -> PlanValidationError:
        """建立计划并取得报错；没有报错时测试失败。参数: 同load。返回: PlanValidationError（多条时取第一条）。异常: 无。"""
        with self.assertRaises(PlanValidationError) as caught:
            self.load(text, name)
        error = caught.exception
        details = getattr(error, '_diagnostics', None)
        return details[0] if details else error

    def test_working_yaml_forms(self):
        """不加引号、单引号、正斜杠、双引号里写\\\\的路径，以及含中文、空格的路径都能建立计划；含“ #”的路径要加单引号。"""
        for written in (r'C:\Users\liuya\Desktop\mode.asc', r"'C:\Users\liuya\Desktop\mode.asc'",
                        'C:/Users/liuya/Desktop/mode.asc', r'"C:\\Users\\liuya\\Desktop\\mode.asc"',
                        r'C:\数据\试验 1\mode.asc', r"'C:\数据\试验 #1\mode.asc'"):
            with self.subTest(written=written):
                plan = self.load(YAML.format(path=written))
                expected = written.strip('\'"').replace('\\\\', '\\')
                self.assertEqual(plan.sources[0].config.inputs[0].path, Path(expected))

    def test_unquoted_hash_starts_a_comment(self):
        """不加引号时“ #”起注释：C:\\试验 #1\\mode.asc只剩“C:\\试验”，被当成目录去列（手册要写明这种情况加单引号）。"""
        error = self.failure(YAML.format(path=r'C:\试验 #1\mode.asc'))
        self.assertIn('cannot list the input folder', error.message)

    def test_yaml_escape_errors_get_path_hint(self):
        """YAML双引号里照抄Windows路径时（\\U要8位十六进制、\\C不是转义），报错原文照旧，提示换成路径写法。"""
        for written, cause in ((r'"C:\Users\liuya\mode.asc"', 'expected escape sequence of 8'),
                               (r'"C:\Chronaxis-Work\mode.asc"', "unknown escape character 'C'")):
            with self.subTest(written=written):
                error = self.failure(YAML.format(path=written))
                self.assertEqual(error.code, 'invalid_yaml')
                self.assertIn(cause, error.message)
                self.assertEqual(error.hint, QUOTED_ESCAPE_HINT)
                self.assertIn("single quotes ('C:\\Users\\...')", error.hint)

    def test_other_yaml_errors_keep_general_hint(self):
        """与双引号转义无关的YAML语法错误，提示仍是原来的通用提示。"""
        error = self.failure('config_version: 4\nsources:\n  - paths: [a.asc\n')
        self.assertEqual(error.code, 'invalid_yaml')
        self.assertEqual(error.hint, 'check indentation and colons; indent with spaces')

    def test_json_backslash_error_gets_path_hint(self):
        """JSON里写C:\\Users（\\U不是JSON转义）时提示改为\\\\或/；其他JSON语法错误的提示不变。"""
        error = self.failure('{"config_version": 4, "sources": [{"paths": "C:\\Users\\mode.asc"}]}', 'analysis.json')
        self.assertEqual(error.code, 'invalid_json')
        self.assertEqual(error.hint, BACKSLASH_HINT)
        other = self.failure('{"config_version": 4,}', 'analysis.json')
        self.assertEqual(other.hint, 'check quotes, commas and brackets; JSON strings and keys need double quotes')

    def test_control_characters_in_yaml_path(self):
        """双引号里的\\n、\\t等不报语法错，被悄悄读成控制字符：建立计划时按字段位置报invalid_path，并说清被读成了什么。"""
        cases = ((r'"data\new\tdata.asc"', ('line break', 'tab'), (r'\n as a line break', r'\t as a tab')),
                 (r'"C:\abc\e1.asc"', ('bell character', 'escape character'), (r'\a as a bell character', r'\e as a escape character')),
                 (r'"C:\b\f\r\v.asc"', ('backspace', 'form feed', 'carriage return', 'vertical tab'), (r'\b as a backspace',)),
                 (r'"C:\Ldata\P.asc"', ('line separator', 'paragraph separator'), (r'\L as a line separator',)),
                 (r'"C:\x01data.asc"', ('control character U+0001',), ()))
        for written, names, escapes in cases:
            with self.subTest(written=written):
                error = self.failure(YAML.format(path=written))
                self.assertEqual(error.code, 'invalid_path')
                # paths只写了一个文字时，报错位置是paths本身，报错里的当前值才对得上原文。
                self.assertEqual(error.path, '$.sources[0].paths')
                self.assertIn('the path contains control characters (' + ', '.join(names) + ')', error.message)
                for name in names:
                    self.assertIn(f'[{name}]', error.message)
                for escape in escapes:
                    self.assertIn(escape, error.hint)
                if not escapes:
                    self.assertIn('remove the control characters', error.hint)

    def test_control_characters_in_list_and_dbc_paths(self):
        """paths写成列表时报错位置带序号；dbc_by_channel与JSON里的\\n同样检查。"""
        error = self.failure(YAML.format(path='[a.asc, "b\\nc.asc"]'))
        self.assertEqual((error.code, error.path), ('invalid_path', '$.sources[0].paths[1]'))
        text = YAML.format(path='a.asc').replace("  - paths: a.asc\n", "  - paths: a.asc\n    dbc_by_channel:\n      '1': \"C:\\\\x\\new.dbc\"\n")
        error = self.failure(text)
        self.assertEqual((error.code, error.path), ('invalid_path', "$.sources[0].dbc_by_channel.1"))
        raw = dict(config_version=4, dataset=dict(name='windows_path'), sources=[dict(paths='C:\new\table.asc')],
                   signals=[dict(name='mode', valid_for='3s', field=dict(channel=1, frame_id='0x123', bits=dict(byte=0)))],
                   calculations=[dict(name='total', operation='integral', expr='mode')])
        error = self.failure(json.dumps(raw), 'analysis.json')
        self.assertEqual(error.code, 'invalid_path')
        self.assertIn('line break, tab', error.message)

    def test_batch_paths_are_checked(self):
        """批量配置里任务配置文件的路径同样检查控制字符，报在jobs[0].plan。"""
        with self.assertRaises(PlanValidationError) as caught:
            BatchPlan.from_dict({'batch_version': 1, 'jobs': [{'plan': 'C:\\data\new.yaml'}]}, base_dir=self.folder)
        self.assertEqual((caught.exception.code, caught.exception.path), ('invalid_path', '$.jobs[0].plan'))


class CommandLineQuoteTests(unittest.TestCase):
    """命令行参数里的引号：Windows把引号里结尾的\\"当作普通引号字符，路径多出引号并吞掉后面的参数。"""

    def test_quote_after_option(self):
        """--output后面那一项带引号时，报出选项名与收到的原文，并给出改法。"""
        problem = quoted_argument(['can', 'convert', 'a.asc', '--output', 'C:\\my out" --name x'], windows=True)
        self.assertEqual(problem, 'Argument error: --output has a quotation mark: C:\\my out" --name x. Fix: on Windows a quoted path '
                                  'that ends with \\ keeps the closing quote and takes in the arguments after it; '
                                  'write "C:\\my out" instead of "C:\\my out\\"')

    def test_quote_in_option_with_equals_and_positional(self):
        """写成--选项=值时报出选项名；位置参数报出是第几个参数。"""
        self.assertTrue(quoted_argument(['run', '--output=C:\\out"', 'plan.yaml'], windows=True).startswith('Argument error: --output has'))
        self.assertTrue(quoted_argument(['run', 'C:\\plans\\a b"'], windows=True).startswith('Argument error: argument 2 has'))

    def test_no_quote_or_not_windows(self):
        """没有引号时不报；不是Windows时不检查（那里的文件名可以含引号）。"""
        self.assertIsNone(quoted_argument(['run', '--output', 'C:\\my out', 'plan.yaml'], windows=True))
        self.assertIsNone(quoted_argument(['run', '--output', 'out"1', 'plan.yaml'], windows=False))


if __name__ == '__main__':
    unittest.main()
