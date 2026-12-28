"""源码只用声明的最低numpy版本（Python 3.12为1.26.3）就有的名字（BUG-DEP-001）。

职责: 防止在较新的numpy上开发时用到numpy 2才有的函数，使按最低版本安装的用户运行时崩溃。
输入: src/chronaxis下全部.py文件（只读语法树，不导入、不运行）。输出: 断言。
约束: 只认np、numpy两个别名和self._np；名字清单取自numpy 1.26.3与2.5.4两个版本的公开名字之差，不依赖本机装的是哪个版本。
    行为上的差别（例如整数与浮点混算的提升规则）查不出来，由在最低版本环境里运行全部测试的CI任务核对。
"""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'src' / 'chronaxis'
# numpy 2.0起新增、1.26.3没有的顶层名字（bool、long、ulong在1.26.3里访问也会报错）。
NEWER_NAMES = frozenset('''acos acosh asin asinh astype atan atan2 atanh bitwise_count bitwise_invert bitwise_left_shift
bitwise_right_shift bool concat cumulative_prod cumulative_sum isdtype long matrix_transpose matvec permute_dims pow strings
trapezoid ulong unique_all unique_counts unique_inverse unique_values unstack vecdot vecmat'''.split())


def newer_names(source: str) -> list:
    """找出一段源码里用到的较新名字。参数: source (str): Python源码。返回: [(行号, 名字)]。异常: SyntaxError为源码写错。"""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr in NEWER_NAMES:
            owner = node.value
            plain = isinstance(owner, ast.Name) and owner.id in ('np', 'numpy')
            held = isinstance(owner, ast.Attribute) and owner.attr == '_np'
            if plain or held:
                found.append((node.lineno, node.attr))
        elif isinstance(node, ast.ImportFrom) and node.module in ('numpy', 'numpy.strings'):
            found += [(node.lineno, item.name) for item in node.names if node.module != 'numpy' or item.name in NEWER_NAMES]
    return sorted(found)


class NumpyMinimumTests(unittest.TestCase):
    """按最低numpy版本核对源码用到的名字。状态: 无。"""

    def test_detects_newer_names(self):
        """检查办法本身有效：三种写法都能认出，旧版本就有的同类函数不误报。参数: 无。返回: None。异常: 断言失败。"""
        text = "np.strings.zfill(a, 6)\nself._np.concat(b)\nfrom numpy.strings import add\nnp.char.zfill(a, 6)\nnp.concatenate(b)\n"
        self.assertEqual(newer_names(text), [(1, 'strings'), (2, 'concat'), (3, 'add')])

    def test_source_runs_on_declared_minimum(self):
        """全部源码不含较新名字。参数: 无。返回: None。异常: 断言失败，列出文件、行号与名字。"""
        files = sorted(SOURCE.rglob('*.py'))
        self.assertGreater(len(files), 100)
        problems = [f'{path.relative_to(SOURCE).as_posix()}:{line} np.{name}' for path in files
                    for line, name in newer_names(path.read_text(encoding='utf-8'))]
        self.assertEqual(problems, [])


if __name__ == '__main__':
    unittest.main()
