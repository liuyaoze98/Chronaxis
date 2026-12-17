"""检查程序显示或写出的文字是英文：源码里的中文只许减少，不许增加（EN-OUTPUT-01/B2）。

输入为本仓库src/chronaxis下的Python源码与config init模板，以及记录各文件剩余中文数量的
tests/fixtures/english_output/remaining.json；输出为unittest断言。只读文件，不运行被检查的程序。

数法：Python文件用ast找出全部字符串常量（含f-string里的常量片段），去掉文档字符串与单独成句的
说明字符串，数含汉字或全角标点（如“（”“：”）的个数；模板（.yaml、.json）数汉字与全角标点的个数。
文档字符串与注释按项目规则写中文，不计入。
例外：EXCEPTIONS列出的字符串是文件格式或读取设备文件时要认的文字（用户2026-12-16确认报文CSV导出保留旧设备的
中文格式），永久保留，不计入。

用法：改完一批后运行 python tests/unit/test_english_output.py --write 重写剩余数量记录，与改动一起提交；
全部改完时记录为空。2026-12-16 | [school] liuyaoze。
"""

# 解析源码的字符串常量；不导入、不执行被检查的模块。
import ast
# 剩余数量记录是JSON，按键排序写出，便于看提交差异。
import json
# 汉字用正则数。
import re
# 命令行参数只有--write一个。
import sys
# 标准库测试。
import unittest
# 路径都相对于本仓库。
from pathlib import Path

# 仓库根由测试文件位置确定；导出的公开树结构相同。
PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 被检查的程序源码根目录。
PACKAGE_ROOT = PROJECT_ROOT / 'src' / 'chronaxis'
# 剩余中文数量的记录文件。
REMAINING_PATH = PROJECT_ROOT / 'tests' / 'fixtures' / 'english_output' / 'remaining.json'
# 汉字（CJK统一表意文字基本区）与全角标点（CJK符号和标点、全角形式）；只有全角括号或冒号的f-string片段也要改成半角。
# 中文引号“”‘’也算：英文报错里残留它们说明拼接时漏改了（EN-OUTPUT-01/G1）。
CJK = re.compile('[\\u4e00-\\u9fff\\u3000-\\u303f\\uff00-\\uffef\\u2018\\u2019\\u201c\\u201d]')
# config init写出的模板文件类型。
TEMPLATE_SUFFIXES = ('.yaml', '.yml', '.json')

# 永久保留的中文字符串，按文件列出；每个文件写明理由。
EXCEPTIONS = {
    # 报文CSV导出照旧设备的格式写表头与取值（GBK）；这是文件格式，和ASC、BLF一样不翻译。
    'results/direct_csv.py': frozenset({
        '序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,\n',
        '接收', '发送', '标准帧', '扩展帧', '数据帧', '远程帧'}),
    # 读取原始报文CSV时认得旧设备写的方向与帧类型文字；这是读入的数据，不是程序的输出。
    'sources/raw_csv_layout.py': frozenset({'接收', '发送', '数据帧', '远程帧', '错误帧'}),
    'sources/raw_csv_batch.py': frozenset({'接收', '发送', '数据帧', '远程帧', '错误帧'}),
    # 判断DBC取值表文字是否表示无效码：用户的DBC可能写中文“无效”“保留”与全角标点，这是读入的数据；
    # “一”“鿿”是数汉字个数用的范围两端，用来判断取值表文字按哪种编码还原。
    'planning/dbc_defaults.py': frozenset({r'invalid|reserved|not\s*available|\bsna\b|unused|无效|保留',
                                           '；;，,。.:：、 \t　', '一', '\u9fff'}),
}


def _documentation_ids(tree):
    """找出不会显示给用户的说明字符串。

    参数: tree (ast.Module): 一个源码文件的语法树。
    返回: set[int]: 这些字符串常量节点的id。
    异常: 无。
    说明：模块、类、函数的文档字符串，以及单独成句、不参与任何运算的字符串（属性说明等）都算说明。
    """
    ids = set()
    for node in ast.walk(tree):
        # 单独成句的字符串表达式不产生输出；文档字符串也属于这一种。
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            ids.add(id(node.value))
    return ids


def python_counts(root=PACKAGE_ROOT):
    """数每个Python文件里含汉字的字符串常量。

    参数: root (Path): 程序源码根目录。
    返回: dict[str, int]: 相对路径（用/分隔）到个数，只列个数大于0的文件。
    异常: SyntaxError: 源码无法解析时传播；OSError: 读取失败时传播。
    """
    counts = {}
    for path in sorted(root.rglob('*.py')):
        relative = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding='utf-8'))
        skip = _documentation_ids(tree)
        allowed = EXCEPTIONS.get(relative, frozenset())
        # f-string的常量片段也是ast.Constant，逐个计入；例外名单里的字符串整串匹配才跳过。
        count = sum(1 for node in ast.walk(tree)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip
                    and node.value not in allowed and CJK.search(node.value))
        if count:
            counts[relative] = count
    return counts


def template_counts(root=PACKAGE_ROOT):
    """数config init模板文件里的汉字个数。

    参数: root (Path): 程序源码根目录。
    返回: dict[str, int]: 相对路径到汉字个数，只列个数大于0的文件。
    异常: OSError: 读取失败时传播。
    """
    counts = {}
    for path in sorted((root / 'configuration' / 'templates').rglob('*')):
        if path.is_file() and path.suffix in TEMPLATE_SUFFIXES:
            count = len(CJK.findall(path.read_text(encoding='utf-8')))
            if count:
                counts[path.relative_to(root).as_posix()] = count
    return counts


def current_counts():
    """汇总当前源码与模板的剩余中文数量。

    参数: 无。
    返回: dict: {'python': 各文件个数, 'templates': 各模板汉字数, 'total': 两项合计}。
    异常: 同python_counts、template_counts。
    """
    python, templates = python_counts(), template_counts()
    return {'python': python, 'templates': templates,
            'total': {'python_strings': sum(python.values()), 'python_files': len(python),
                      'template_characters': sum(templates.values()), 'template_files': len(templates)}}


def write_remaining():
    """把当前剩余数量写进记录文件（改完一批后运行）。

    参数: 无。
    返回: dict: 写入的内容。
    异常: OSError: 写入失败时传播。
    """
    counts = current_counts()
    REMAINING_PATH.parent.mkdir(parents=True, exist_ok=True)
    REMAINING_PATH.write_text(json.dumps(counts, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return counts


class EnglishOutputTests(unittest.TestCase):
    """剩余中文只减不增，例外名单不过期。"""

    def test_chinese_only_goes_down(self):
        """每个文件的剩余中文与记录一致：多了是新加了中文，少了是改完一批后没更新记录。

        构造：读当前源码与记录文件逐文件比较。预期：完全一致。依据：方案第四节“防回退”。
        """
        recorded = json.loads(REMAINING_PATH.read_text(encoding='utf-8'))
        current = current_counts()
        for kind in ('python', 'templates'):
            names = sorted(set(recorded[kind]) | set(current[kind]))
            # 先报增加的文件：新写的程序文字必须是英文。
            grown = [f'{name}: {recorded[kind].get(name, 0)} -> {current[kind].get(name, 0)}'
                     for name in names if current[kind].get(name, 0) > recorded[kind].get(name, 0)]
            self.assertEqual(grown, [], f'New Chinese text in {kind}; write it in English')
            # 再报减少的文件：记录要随改动一起更新，剩余数量才看得清。
            shrunk = [name for name in names if current[kind].get(name, 0) < recorded[kind].get(name, 0)]
            self.assertEqual(shrunk, [], 'Chinese text went down; run python tests/unit/test_english_output.py --write')
        self.assertEqual(recorded['total'], current['total'])

    def test_exceptions_are_still_used(self):
        """例外名单里的每个字符串仍在对应文件里，不留过期的例外。

        构造：解析例外文件，收集全部字符串常量。预期：名单里的字符串都找得到。
        """
        for relative, allowed in EXCEPTIONS.items():
            tree = ast.parse((PACKAGE_ROOT / relative).read_text(encoding='utf-8'))
            found = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
            self.assertEqual(sorted(allowed - found), [], f'{relative}: exception no longer used')


if __name__ == '__main__':
    # --write只重写记录并打印合计；不带参数时照常运行测试。
    if sys.argv[1:] == ['--write']:
        print(json.dumps(write_remaining()['total'], ensure_ascii=False))
    else:
        unittest.main()
