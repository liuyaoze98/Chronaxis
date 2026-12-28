"""用人工职责词典为全部手册YAML示例加注释，逐份验证解析值未改变。

处理范围：Docs/Current下各md页面里的```yaml代码块、Docs/Current/examples下的全部.yaml下载示例、
src/chronaxis/configuration/templates下的annotated.yaml默认注释模板。默认只检查：逐块生成注释并核对
解析值不变，打印统计行，不写文件；参数--write才把结果写回。父子控制字段分别注释，数据标量列表保持紧凑。

写回只补缺（BUG-DOC-008）：手册里的注释写好以后常由人工改过并经过审阅，词典不会跟着改。所以--write
按块判断——一个代码块或文件里每个字段所在行都已有行尾注释时，这一块原文一字不动；有字段缺注释时才
重写这一块，已有的注释照抄，只给缺的字段补词典里的句子。重写会丢掉独立成行的注释，这样的块连同缺
注释的字段一起报出，不写。检查模式照旧按词典把每一块完整生成一遍，所以词典缺说明仍然查得出来；
统计行里的“files prepared”是--write会改动的文件数。render仍是“全部按词典重新生成”，供测试与单段使用。

片段：手册里有些代码块只展示某个列表项或对象里的几行（例如只写`time:`一段，说明放进来源列表项），
根级键不是分析配置的根级字段。这时在词典逐条登记的路径里找唯一能容纳全部根级键的父路径，按
“父路径.键”注释；找不到或不止一个时报错并列出候选，不猜测。片段整体缩进时结果保留同样的缩进。

缺说明就拒绝执行：字段在词典里没有人工说明时不生成泛化句子。整本运行时逐块收集全部问题（文件、
第几个YAML代码块、起始行、字段路径），一次列完后以退出码1结束，此时不写任何文件。
"""
import argparse
from collections.abc import Iterator
from io import StringIO
from pathlib import Path
import re
import sys
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.nodes import ScalarNode
from ruamel.yaml.representer import RoundTripRepresenter
from manual_example_comments import comment, example_comment, parent_paths, registered_paths
from template_comments_en import to_english

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / 'Docs/Current'
ORDER = ['config_version','imports','dataset','sources','signals','derived','transforms','presets','rules','windows',
         'sequences','calculations','aggregations','message_calculations','intervals','execution','diagnostics','outputs','metadata']
# 与手册构建一致：只处理标成yaml或yml的围栏代码块。
BLOCK = re.compile(r'(^[~`]{3}ya?ml\s*\n)(.*?)(^[~`]{3})', re.M | re.S)
# 下载示例的文件头；prepare在重写示例时补在最前面，判断示例有没有变化时不算它。
HEADER = '# 合成教学配置；请连同配套输入使用，数值仅用于复现本例。\n'


class ExampleCommentError(ValueError):
    """一个YAML块里无法生成注释的全部问题。

    属性problems是问题文字列表，每条写明字段路径及原因，至少一条；str()把它们用分号连接。
    """

    def __init__(self, problems: list[str]) -> None:
        """记录本块的全部问题。

        参数:
            problems: 本块的问题文字，每条对应一个缺说明的字段或一次父路径推断失败。
        返回: None。
        异常: 无。
        """
        super().__init__('；'.join(problems))
        self.problems = list(problems)


def represent_null(representer: RoundTripRepresenter, value: None) -> ScalarNode:
    """把None写成显式的null，避免往返写出后变成空值、读者看不出这里是有意不启用。

    参数:
        representer: ruamel往返写出器，用它生成标量节点。
        value: 要写出的None值；内容固定，不参与生成。
    返回: 文字为null的YAML标量节点。
    异常: 无。
    """
    return representer.represent_scalar('tag:yaml.org,2002:null', 'null')


def new_parser() -> YAML:
    """建立本工具统一的往返解析器：保留引号、行宽120、映射缩进2、列表缩进4偏移2。

    参数: 无。
    返回: 已登记null写法的ruamel往返解析器；可多次load同一种文本。
    异常: 无。
    """
    parser = YAML(typ='rt')
    parser.preserve_quotes = True
    parser.width = 120
    parser.indent(mapping=2, sequence=4, offset=2)
    parser.representer.add_representer(type(None), represent_null)
    return parser


def missing_text(path: str, error: KeyError) -> str:
    """把词典抛出的KeyError写成一条带字段路径的问题文字。

    参数:
        path: 出问题的字段在完整配置里的路径（带实际列表序号）。
        error: comment或example_comment抛出的KeyError；它的键可能是路径，也可能是没有说明的取值。
    返回: 问题文字，如“message_calculations[].parameters：词典没有这个字段的说明”。
    异常: 无。
    """
    key = str(error.args[0]) if error.args else ''
    normalized = re.sub(r'\[\d+\]', '[]', path)
    if key in ('', path, normalized):
        return f'{path}：词典没有这个字段的说明'
    # 键不是路径本身时，是取值（如未登记的rule_type算法）或路径里某一段缺说明。
    return f'{path}：词典没有“{key}”的说明'


def describe(path: str, value: object, parent: CommentedMap, problems: list[str]) -> str | None:
    """取一个字段的行尾注释；缺说明时记入problems并返回None，让调用方继续检查其余字段。

    参数:
        path: 字段在完整配置里的路径。
        value: 该字段在本例中的取值，部分字段（算法、日期）按取值给说明。
        parent: 该字段所在的映射，部分字段按同级配置给说明。
        problems: 收集问题文字的列表；本函数只追加。
    返回: 注释文字；缺说明时为None。
    异常: 无；KeyError转成问题文字。
    """
    try:
        return example_comment(path, value, parent)
    except KeyError as error:
        problems.append(missing_text(path, error))
        return None


def own_line_comment(node: CommentedMap, key: object) -> str | None:
    """取映射里一个键所在行的行尾注释文字。

    ruamel把键后面的注释记在这个键的注释槽里，同一个记号还会带上紧跟其后的独立注释行；
    只有记号起始行就是键所在行、且第一行以#开头时，才是这个键自己的行尾注释。

    参数:
        node: ruamel往返解析得到的多行映射；须带行号信息。
        key: 映射里的一个键。
    返回: 注释文字（不含#与两端空白）；这一行没有注释或注释为空时为None。
    异常: 无。
    """
    line = node.lc.key(key)[0]
    for slot in node.ca.items.get(key) or []:
        for token in slot if isinstance(slot, list) else [slot]:
            if token is not None and token.start_mark.line == line:
                first = token.value.split('\n', 1)[0].strip()
                if first.startswith('#'):
                    return first[1:].strip() or None
    return None


def existing_comments(node: object, prefix: str, found: dict[str, str], missing: list[str]) -> None:
    """按annotate同样的路径规则，收集一段YAML里已有的行尾注释与缺注释的字段。

    只看annotate会加注释的位置：多行映射的每个键。内联映射的子键由父行一并说明，不单独算。

    参数:
        node: ruamel往返解析得到的映射、列表或标量；只读。
        prefix: 该节点在完整配置里的路径，含义同annotate。
        found: 收集“字段路径到已有注释文字”；本函数只追加。
        missing: 收集所在行没有注释的字段路径，按出现先后；本函数只追加。
    返回: None。
    异常: 无。
    """
    if isinstance(node, CommentedMap):
        if node.fa.flow_style():
            return
        for key, child in node.items():
            path = f'{prefix}.{key}' if prefix else str(key)
            text = own_line_comment(node, key)
            if text is None:
                missing.append(path)
            else:
                found[path] = text
            existing_comments(child, path, found, missing)
    elif isinstance(node, CommentedSeq):
        for index, child in enumerate(node):
            existing_comments(child, f'{prefix}[{index}]', found, missing)


def annotate(node: object, prefix: str, example_path: str | None, problems: list[str],
             kept: dict[str, str] | None = None) -> None:
    """给一个节点及其全部子节点加行尾注释，缺说明的字段记入problems而不在第一处中止。

    参数:
        node: ruamel往返解析得到的映射、列表或标量；只有映射与列表会被修改，标量直接返回。
        prefix: 该节点在完整配置里的路径，如message_calculations[0]；完整配置的根为空字符串，
            片段的根为推断出的父路径，如message_calculations[]。
        example_path: 下载示例相对examples目录的路径；页面代码块与模板为None。
        problems: 收集问题文字的列表；本函数只追加，不清空。
        kept: 字段路径到原有注释文字；列在其中的字段照抄原注释，不用词典里的句子。None为全部按词典。
    返回: None；注释直接写入node。
    异常: ValueError为内联教学映射里出现嵌套结构。
    """
    if isinstance(node, (CommentedMap, CommentedSeq)):
        # 旧注释全部去掉后按词典重写，避免新旧说明并存。
        node.ca.comment = None
        node.ca.items.clear()
        node.ca.end.clear()
    if isinstance(node, CommentedMap):
        # 仅调整存在引用关系的局部参数：读到公式之前先看到其参数定义。片段的父路径不带序号，也照此调整。
        if re.search(r'message_calculations\[\d*\]$', prefix) and 'parameters' in node and 'expr' in node:
            if list(node).index('parameters') > list(node).index('expr'):
                parameters = node.pop('parameters')
                node.insert(list(node).index('expr'), 'parameters', parameters)
        # 内联映射是语法教程的内容；不能为了加注释统一改成多行，只核对每个键都有说明。
        if node.fa.flow_style():
            for key in node:
                path = f'{prefix}.{key}' if prefix else str(key)
                try:
                    comment(path)
                except KeyError as error:
                    problems.append(missing_text(path, error))
            return
        for key, child in node.items():
            path = f'{prefix}.{key}' if prefix else str(key)
            # 使用行尾注释，便于读者把职责与同一行的具体值对应。
            explanation = describe(path, child, node, problems)
            # fast只接受展开后一个文件；不能套用连续分析的多文件说明。
            if example_path and example_path.startswith('fast/'):
                if re.fullmatch(r'sources\[\d+\]\.paths', path):
                    explanation = '指定本次会话的ASC/BLF文件、目录或通配符；同次记录的分卷放在同一来源中'
                explanation = {
                    'execution': '控制本次fast会话的工作进程、受管理内存和临时磁盘额度',
                    'execution.process_count': '限制读取、解码和单帧求值工作进程；正整数，默认1内联，不含主进程',
                    'execution.memory_budget_bytes': '限制受管理缓冲和状态的估算字节数；不含整个Python进程树的全部内存',
                    'execution.spool_quota_bytes': '限制累计预约暂存字节数；删除不返还，null不设额外上限',
                }.get(path, explanation)
            if isinstance(child, CommentedMap) and child.fa.flow_style():
                if any(isinstance(item, (CommentedMap, CommentedSeq)) for item in child.values()):
                    raise ValueError('内联教学映射仅支持标量子字段：' + path)
                # 父行同时解释内联的每个子字段；任一子字段缺说明都记下，父行不再加注释。
                parts = []
                for inner in child:
                    try:
                        parts.append(str(inner) + '：' + comment(path + '.' + str(inner)))
                    except KeyError as error:
                        problems.append(missing_text(path + '.' + str(inner), error))
                        explanation = None
                if explanation is not None:
                    explanation += '；' + '；'.join(parts)
            # 原来就有注释的字段照抄原文；词典里有没有这个字段的说明上面照样查过。
            if kept and path in kept:
                explanation = kept[path]
            if explanation is not None:
                node.yaml_add_eol_comment(explanation, key=key)
            annotate(child, path, example_path, problems, kept)
    elif isinstance(node, CommentedSeq):
        # 全是标量的列表写成一行，含映射或列表的写成多行。
        if all(not isinstance(child, (CommentedMap, CommentedSeq)) for child in node):
            node.fa.set_flow_style()
        else:
            node.fa.set_block_style()
        for index, child in enumerate(node):
            annotate(child, f'{prefix}[{index}]', example_path, problems, kept)


def fragment_parent(parser: YAML, text: str, value: object, example_path: str | None) -> str:
    """判断代码块是不是片段；是片段时返回它在完整配置里唯一的父路径。

    判定：根是映射，且至少一个根级键按根级路径取不到说明，就是片段。候选父路径取自词典逐条登记的
    路径前缀（parent_paths）；候选必须同时满足两条才算数——每个根级键都逐条登记在“候选.键”下，
    且按该候选给整块试加注释时没有任何字段缺说明。

    参数:
        parser: 往返解析器；每个候选都用它重新解析一份text来试注，互不影响。
        text: 已去掉整体缩进的YAML原文。
        value: text的往返解析结果，只读取根级键与取值。
        example_path: 同render，试注时原样传入。
    返回: 完整配置（全部根级键都有根级说明）返回空字符串；片段返回唯一父路径，如sources[]。
    异常: ExampleCommentError为找不到候选或候选不止一个；问题文字列出根级键、全部候选，
        找不到时还列出根级键已登记、只差下层字段的候选及其缺少的字段。
    """
    if not isinstance(value, CommentedMap):
        return ''
    unknown = []
    for key in value:
        try:
            example_comment(str(key), value[key], value)
        except KeyError:
            unknown.append(str(key))
    if not unknown:
        return ''
    keys = [str(key) for key in value]
    registered = registered_paths()
    matches, near = [], []
    for parent in parent_paths():
        if not all(f'{parent}.{key}' in registered for key in keys):
            continue
        problems = []
        annotate(parser.load(text), parent, example_path, problems)
        if problems:
            near.append(f'{parent}（缺少：{"；".join(problems)}）')
        else:
            matches.append(parent)
    if len(matches) == 1:
        return matches[0]
    listed = '、'.join(keys)
    if matches:
        raise ExampleCommentError([f'片段的根级键{listed}可以放在多个父路径下，无法确定按哪一个注释；候选：{"、".join(matches)}'])
    detail = f'；根级键已登记但下层字段缺说明的候选：{"，".join(near)}' if near else ''
    raise ExampleCommentError([f'根级键{"、".join(unknown)}在词典里没有根级说明，也找不到能容纳全部根级键{listed}的唯一父路径{detail}'])


def dedent(text: str) -> tuple[int, str]:
    """去掉一段YAML的整体缩进。片段放在列表项里时常整体缩进，先去掉再解析，写回时补上。

    参数:
        text: 一个YAML代码块或文件的原文。
    返回: 二元组——公共缩进的空格数（没有缩进为0）、去掉公共缩进后的文本。
    异常: 无。
    """
    lines = [line for line in text.splitlines() if line.strip()]
    indent = min((len(line) - len(line.lstrip(' ')) for line in lines), default=0)
    return indent, '\n'.join(line[indent:] for line in text.split('\n')) if indent else text


def reindent(result: str, indent: int) -> str:
    """把生成结果补回原来的整体缩进，空行不补。

    参数:
        result: 没有整体缩进的YAML文本。
        indent: 要补的空格数；0时原样返回。
    返回: 补好缩进的文本。
    异常: 无。
    """
    if not indent:
        return result
    return '\n'.join(' ' * indent + line if line else line for line in result.split('\n'))


def generate(body: str, example_path: str | None, kept: dict[str, str] | None) -> str:
    """给一段已去掉整体缩进的YAML生成注释。

    参数:
        body: 已去掉整体缩进的YAML原文。
        example_path: 同render。
        kept: 字段路径到原有注释文字，这些字段照抄原注释；None为全部按词典生成。
    返回: 加好注释的YAML文本，以换行结尾，没有整体缩进；同块注释对齐到同一列。
    异常: 同render，只是不核对解析值是否改变（由调用方核对）。
    """
    parser = new_parser()
    value = parser.load(body)
    before = YAML(typ='safe').load(body)
    # 编辑器关联是有实际用途的注释，重写说明时必须保留。
    directives = re.findall(r'^#\s*yaml-language-server:.*$', body, re.M)
    prefix = fragment_parent(parser, body, value, example_path)
    # 只有完整配置按固定顺序排列根级字段；片段保持原有键序。
    if isinstance(value, CommentedMap) and not prefix:
        keys = list(value)
        for key in ORDER + [key for key in keys if key not in ORDER]:
            if key in value:
                value.move_to_end(key)
    problems = []
    annotate(value, prefix, example_path, problems, kept)
    if problems:
        raise ExampleCommentError(problems)
    stream = StringIO()
    parser.dump(value, stream)
    # 只对本工具生成的注释标记定位，避免把字符串中的#当成注释；同块统一列。
    lines = stream.getvalue().splitlines()
    marked = []
    for line in lines:
        indices = [match.start() for match in re.finditer(r'\s+# ', line)]
        marked.append(indices[-1] if indices else None)
    column = max((len(line[:at].rstrip()) for line, at in zip(lines, marked) if at is not None), default=0) + 4
    lines = [line[:at].rstrip().ljust(column) + line[at:].lstrip() if at is not None else line for line, at in zip(lines, marked)]
    result = ('\n'.join(directives) + '\n' if directives else '') + '\n'.join(lines) + '\n'
    # 单文件教学说明限定实际路径；不能把单BLF的legacy行为推广到文本CAN。
    if example_path == 'message-energy.yaml':
        source = before['sources'][0]
        assert len(before['sources']) == 1 and source['paths'] == 'data/power.blf'
        assert 'offsets' not in source and source.get('source_type', 'can_blf') in ('can_blf', 'asc_or_blf')
        assert source['reader']['decode_policy'] == 'legacy'
        notes = [
            '控制所选CAN帧的长度检查与解码失败处理。',
            '本例单BLF使用legacy：不增加这项DBC长度预检查，短帧仍尝试解码已有字段。',
            '解码异常返回空解码结果；缺少当前公式所需值时跳过该次贡献，不沿用前值。',
            '各路径差异见 ../inputs.html#解码失败时各读取路径的处理',
        ]

        def legacy_notes(match: re.Match[str]) -> str:
            """把decode_policy一行换成上方的多行说明加原字段行。

            参数:
                match: 匹配到的decode_policy整行，第1组是行首缩进。
            返回: 说明注释行与重新对齐的字段行。
            异常: 无。
            """
            commented = '\n'.join(match[1] + '# ' + note for note in notes)
            return commented + '\n' + (match[1] + 'decode_policy: legacy').ljust(column) + '# 选择本例使用的解码策略；行为见以上说明'

        result, count = re.subn(r'^(\s*)decode_policy: legacy[^\n]*$', legacy_notes, result, flags=re.M)
        assert count == 1, '单BLF教学说明未能准确定位'
    return result


def render(text: str, example_path: str | None = None) -> str:
    """给一个YAML代码块或文件全部按词典重新加注释，返回解析值相同的YAML文本。原有注释不保留。

    参数:
        text: 一个YAML代码块或文件的原文；可以整体缩进（片段放在列表项里时常见）。
        example_path: 下载示例相对examples目录的路径，用于少数按文件给专门说明的字段；页面代码块与模板为None。
    返回: 加好注释的同义YAML文本，以换行结尾；原文整体缩进时结果保留同样的缩进；同块注释对齐到同一列。
    异常: ExampleCommentError为有字段缺说明或片段找不到唯一父路径，problems列出本块全部问题；
        ValueError为内联教学映射含嵌套结构；AssertionError为注释改写改变了解析值或单BLF说明不能定位；
        YAMLError为原文不是合法YAML。
    """
    indent, body = dedent(text)
    result = reindent(generate(body, example_path, None), indent)
    assert YAML(typ='safe').load(body) == YAML(typ='safe').load(result), '注释改写改变了配置值'
    return result


def fill(text: str, example_path: str | None = None) -> str:
    """只补缺的注释：每个字段都已有行尾注释时原文一字不动，否则重写这一块并照抄已有注释。

    先按render完整生成一遍，所以词典缺说明、片段父路径不唯一等问题与render报得一样；
    结果只在有字段缺注释时才不同于原文。

    参数:
        text: 一个YAML代码块或文件的原文；可以整体缩进。
        example_path: 同render。
    返回: 每个字段都已有注释时就是text本身；否则是重写后的文本——已有注释的字段照抄原注释，
        缺注释的字段补词典里的句子，版式（键序、对齐、缩进）同render。
    异常: 同render；另外ExampleCommentError为这一块有独立成行的注释而重写保不住，或重写后原有注释对不上，
        问题文字列出缺注释的字段，供人工补写。
    """
    render(text, example_path)
    indent, body = dedent(text)
    parser = new_parser()
    value = parser.load(body)
    prefix = fragment_parent(parser, body, value, example_path)
    found, missing = {}, []
    existing_comments(value, prefix, found, missing)
    if not missing:
        return text
    result = generate(body, example_path, found)
    listed = '、'.join(missing)
    problems = []
    # 独立成行的注释不属于任何字段，重写时保不住；工具自己会重新写出的（编辑器关联、单BLF说明）不算丢。
    present = {line.strip() for line in result.splitlines()}
    lost = [line.strip() for line in body.splitlines() if line.strip().startswith('#') and line.strip() not in present]
    if lost:
        problems.append(f'有{len(lost)}行独立成行的注释在补注释时保不住（第一行：{lost[0]}）；请手工给缺注释的字段补上：{listed}')
    again, absent = {}, []
    existing_comments(new_parser().load(result), prefix, again, absent)
    changed = [path for path, old in found.items() if again.get(path) != old]
    if changed or absent:
        problems.append(f'重写后原有注释对不上（{"、".join(changed + absent)}）；请手工给缺注释的字段补上：{listed}')
    if problems:
        raise ExampleCommentError(problems)
    result = reindent(result, indent)
    assert YAML(typ='safe').load(body) == YAML(typ='safe').load(result), '注释改写改变了配置值'
    return result


def blocks(text: str) -> Iterator[tuple[int, int, re.Match[str]]]:
    """按工具处理范围枚举一页md里的YAML代码块。

    参数:
        text: md页面全文。
    返回: 迭代器，依次给出（块序号从1起, 开头围栏所在行号从1起, 匹配对象）；匹配对象第2组是块内容。
    异常: 无。
    """
    for number, match in enumerate(BLOCK.finditer(text), 1):
        yield number, text.count('\n', 0, match.start()) + 1, match


def attempt(text: str, example_path: str | None, where: str, problems: list[str],
            keep_existing: bool = True) -> str | None:
    """处理一块或一份文件，失败时把全部问题加上位置记入problems。

    参数:
        text: YAML原文。
        example_path: 同render。
        where: 位置说明，如“Docs/Current/inputs.md 第9个YAML代码块（第367行起）”。
        problems: 收集带位置问题文字的列表；本函数只追加。
        keep_existing: True用fill只补缺的注释，False用render全部按词典重新生成。
    返回: fill或render的结果；失败时为None。
    异常: 无；缺说明、父路径不唯一、解析值改变、内联映射嵌套与YAML语法错误都转成问题文字，其余异常原样传出。
    """
    try:
        return fill(text, example_path) if keep_existing else render(text, example_path)
    except ExampleCommentError as error:
        problems.extend(f'{where}：{problem}' for problem in error.problems)
    except (ValueError, AssertionError, YAMLError) as error:
        problems.append(f'{where}：{type(error).__name__}：{error}')
    return None


def prepare(repo: Path = REPO) -> tuple[dict[Path, str], int, list[str]]:
    """给整本手册、全部下载示例与默认注释模板生成注释，收集全部问题，不写文件。

    参数:
        repo: 仓库根目录；读取其下Docs/Current/*.md、Docs/Current/examples/**/*.yaml与
            src/chronaxis/configuration/templates/**/annotated.yaml。
    返回: 三元组——待写文件（路径到新全文；只含有字段缺注释、补过以后会变化的文件）、处理的YAML块与文件总数、
        问题文字列表（每条以“相对仓库的文件路径 第N个YAML代码块（第L行起）”或“文件路径（整份文件）”开头；
        没有问题时为空列表）。
    异常: 读取文件的OSError原样传出。
    """
    docs = repo / 'Docs/Current'
    pending, problems, count = {}, [], 0
    # 先全部准备并校验，避免遇到未登记字段时已经改了一半文件。
    for path in sorted(docs.glob('*.md')):
        text = path.read_text(encoding='utf8')
        name = path.relative_to(repo).as_posix()
        pieces, end = [], 0
        for number, line, match in blocks(text):
            count += 1
            rendered = attempt(match[2], None, f'{name} 第{number}个YAML代码块（第{line}行起）', problems)
            # 失败的块保持原文；有问题时整次不写文件，这里只为拼出完整页面。
            pieces += [text[end:match.start(2)], match[2] if rendered is None else rendered]
            end = match.end(2)
        updated = ''.join(pieces) + text[end:]
        if updated != text:
            pending[path] = updated
    for path in sorted((docs / 'examples').rglob('*.yaml')):
        count += 1
        relative = path.relative_to(docs / 'examples').as_posix()
        text = path.read_text(encoding='utf8')
        # 文件头由本工具补，不属于任何字段；比较前先拿掉，重写时再补在最前面。
        body = text[len(HEADER):] if text.startswith(HEADER) else text
        rendered = attempt(body, relative, f'{path.relative_to(repo).as_posix()}（整份文件）', problems)
        if rendered is not None and rendered != body:
            pending[path] = HEADER + rendered
    # config init默认注释版也使用同一职责词典；显式minimal风格保留其少注释用途。
    # 模板是程序写给用户的文件，注释用英文（EN-OUTPUT-01/D1）：先生成中文注释，再按对照表逐条换成英文。
    for path in sorted((repo / 'src/chronaxis/configuration/templates').rglob('annotated.yaml')):
        count += 1
        where = f'{path.relative_to(repo).as_posix()}（整份文件）'
        text = path.read_text(encoding='utf8')
        # 先全部按词典生成一遍，核对词典里每条用得到的注释都有英文；对照表缺的逐条报出，与缺中文说明一样整次不写文件。
        generated = attempt(text, None, where, problems, keep_existing=False)
        if generated is None:
            continue
        problems.extend(f'{where} 缺英文注释：{comment_text}' for comment_text in to_english(generated)[1])
        # 再只补缺：模板里已有的英文注释照抄，新补的中文注释换成英文。
        rendered = attempt(text, None, where, problems)
        if rendered is not None and rendered != text:
            pending[path] = to_english(rendered)[0]
    return pending, count, problems


def main(argv: list[str] | None = None, repo: Path = REPO) -> int:
    """命令行入口：默认只检查，--write在全部通过后才把补了注释的文件写回，其余文件不动。

    参数:
        argv: 命令行参数，不含程序名；None时读sys.argv。
        repo: 仓库根目录，测试时可指向临时目录。
    返回: 退出码；0为全部通过（--write时已写回），1为有问题（问题逐条打印到标准错误，未写任何文件）。
    异常: 读写文件的OSError原样传出。
    """
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument('--write', action='store_true')
    args = arguments.parse_args(argv)
    pending, count, problems = prepare(repo)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f'{len(problems)}处问题，未写入任何文件；{count}个YAML块或文件中，有问题的块已全部列出', file=sys.stderr)
        return 1
    if args.write:
        for path, text in pending.items():
            path.write_text(text, encoding='utf8')
    print(f'{count} YAML documents preserved; {len(pending)} files prepared; write={args.write}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
