"""写出一份离线网页（HTML-REPORT-01/A1）：标题、目录、键值表、数据表、提示、图的容器，以及样式与安全规则。

2026-12-27 | [school] liuyaoze。
输入: 抬头（Header）与若干块（Section）；每块由部件组成——Facts键值表、Table数据表、Notes提示、Figure图。
    数据表的行由迭代器给出。
输出: 写进已打开的文字句柄的一份完整HTML。
流程: 先问每个部件有没有内容（数据表为此只取第一行），没有内容的块不出标题也不进目录；然后从头到尾写一遍，
    数据表取一行写一行，内存不随行数增长。
安全: 页面不带脚本，不引用任何外部文件。来自调用方的文字一律经escape转义；链接只接受相对路径。
    页面头部的内容安全策略默认什么都不允许，只放行摘要与本页样式表相符的那一段样式，
    所以即使有标签混进页面，浏览器也不会执行脚本、套用别的样式或去取外部资源。
    页面代码因此不能用style属性，颜色与尺寸写在样式表或SVG自己的属性里。
约束: 只排版。不取当前时间，不读写文件，不改变数值；同样的输入写出逐字节相同的内容。只用标准库。
    报告的代码每次要写报告时才加载，加载时间直接加在任务的耗时上，所以本包的数据类型用Record或普通类，不用dataclass：
    定义一个frozen的dataclass约0.7毫秒，NamedTuple约0.12毫秒，Record与普通类不到0.01毫秒；正则式也只在用到时才编译。
"""

from base64 import b64encode
from collections.abc import Iterable, Sequence
from hashlib import sha256
from html import escape as _escape_markup
from pathlib import Path
import re
from shutil import copyfileobj
from typing import TextIO
from urllib.parse import quote

# HTML里不允许出现的字符：控制字符、不成对的代理项（文件名解码失败时会有，也写不成UTF-8）与非字符。换行和制表符允许。
# 这里只写成文字，用到时才编译：编译一次约0.4毫秒，而多数报告里一个这样的字符都没有。
_NOT_ALLOWED = r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufdd0-\ufdef\ufffe\uffff]'
NUMBER_STYLE = ' class="n"'  # 数字列的格子与表头用的样式类：右对齐，格子里用等宽字体。
# 状态的四种颜色；颜色之外总有文字，不靠颜色表达意思。
STATE_KINDS = ('good', 'bad', 'warning', 'neutral')

# 全部样式。表格放在自己的滚动框里：横向滚动时页面其余部分不动，竖向滚动时表头停在框的上沿。
# 打印时滚动框展开成整张表，表头在每页重复；目录打印出来点不了，不印。
STYLE = '''
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 1400px; padding: 24px 28px 48px; background: #ffffff; color: #1c1c1c;
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif; }
h1 { margin: 0 0 8px; font-size: 24px; line-height: 1.25; }
h2 { margin: 0 0 10px; padding-bottom: 4px; border-bottom: 1px solid #d9d9d9; font-size: 18px; }
h3 { margin: 14px 0 6px; font-size: 14px; }
h4 { margin: 18px 0 2px; font-size: 13px; }
.when { margin: 0 0 6px; font-size: 13px; color: #555555; overflow-wrap: anywhere; }
a { color: #1a5fb4; }
header, section { margin-bottom: 28px; }
nav { display: flex; flex-wrap: wrap; gap: 4px 18px; margin-bottom: 28px; padding: 8px 12px;
  border: 1px solid #d9d9d9; border-radius: 6px; background: #f6f7f9; }
.result { margin: 0 0 12px; font-size: 16px; }
.state { display: inline-block; padding: 1px 8px; border: 1px solid; border-radius: 4px; overflow-wrap: anywhere; }
.good { color: #0b6424; background: #e7f5ea; }
.bad { color: #a01414; background: #fdecec; }
.warning { color: #704c00; background: #fff5d9; }
.neutral { color: #3a3a3a; background: #f0f0f0; }
.facts { border-collapse: collapse; }
.facts th { padding: 2px 18px 2px 0; text-align: left; vertical-align: top; font-weight: 600; white-space: nowrap; color: #555555; }
.facts td { padding: 2px 0; overflow-wrap: anywhere; white-space: pre-wrap; font-variant-numeric: tabular-nums; }
.scroll + .facts, .facts + .scroll, .facts + .facts, .notes + .scroll, .scroll + .scroll, .scroll + .notes, .facts + .notes { margin-top: 10px; }
.scroll { max-height: 80vh; overflow: auto; border: 1px solid #d9d9d9; border-radius: 6px; }
.data { width: max-content; min-width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; }
.data th { position: sticky; top: 0; padding: 6px 10px; border-bottom: 1px solid #bdbdbd; background: #f0f2f5; text-align: left; vertical-align: bottom; }
.data td { max-width: 480px; padding: 4px 10px; border-bottom: 1px solid #ececec; vertical-align: top; overflow-wrap: anywhere; white-space: pre-wrap; }
.data .n { text-align: right; }
.data td.n { font-family: ui-monospace, Consolas, "Cascadia Mono", Menlo, "DejaVu Sans Mono", monospace; font-variant-numeric: tabular-nums; }
.more { margin: 6px 0 0; color: #555555; }
.notes { margin: 0; padding-left: 20px; }
.notes li { overflow-wrap: anywhere; white-space: pre-wrap; }
figure { margin: 0 0 14px; }
figcaption { margin-top: 4px; color: #555555; overflow-wrap: anywhere; }
svg { display: block; max-width: 100%; height: auto; }
@media print {
  @page { margin: 12mm; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  body { max-width: none; padding: 0; font-size: 11px; }
  nav { display: none; }
  section, figure, tr, .facts, .notes li { break-inside: avoid; }
  h1, h2, h3, h4 { break-after: avoid; }
  .scroll { max-height: none; overflow: visible; border: 0; }
  .data { width: 100%; font-size: 10px; }
  .data th { position: static; }
  .data thead { display: table-header-group; }
}
'''
# 样式表的摘要写进内容安全策略：浏览器只套用内容与它完全相符的样式。
_STYLE_HASH = b64encode(sha256(STYLE.encode('utf-8')).digest()).decode('ascii')
POLICY = f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; form-action 'none'"


class Record:
    """按字段名放着的一份内容。子类只列出字段的名称、类型与默认值；构造时照先后给值，或写明名字。

    只用来把内容交给排版的代码，不能当元组拆开。为什么不用NamedTuple或dataclass见文件说明。
    """

    def __init__(self, *values: object, **named: object):
        """收下各字段的值。

        参数:
            values (object): 照字段先后给的值，可以只给前面几个。
            named (object): 写明名字给的值；都没有给的字段用类里写的默认值。
        返回: None。异常: TypeError为给多了、名字不对、给重了，或没有默认值的字段没有给。
        """
        kind = type(self)
        fields = tuple(kind.__annotations__)
        first = dict(zip(fields, values))
        if len(values) > len(fields) or first.keys() & named.keys() or not named.keys() <= set(fields):
            raise TypeError(f'Wrong fields for {kind.__name__}: ' + ', '.join((*first, *named)))
        given = first | named
        for name in fields:
            if name not in given and not hasattr(kind, name):
                raise TypeError(f'{kind.__name__} needs a value for {name}')
            setattr(self, name, given[name] if name in given else getattr(kind, name))

    def __eq__(self, other: object) -> bool:
        """同一种类型、各字段都相等才相等。参数: other (object): 另一份内容。返回: bool。异常: 无。"""
        return type(self) is type(other) and self.__dict__ == other.__dict__

    def __repr__(self) -> str:
        """给开发人员看的样子。参数: 无。返回: 例如"Column(title='file', numeric=False)"。异常: 无。"""
        return type(self).__name__ + '(' + ', '.join(f'{name}={value!r}' for name, value in self.__dict__.items()) + ')'

    def replace(self, **changes: object) -> 'Record':
        """换掉几个字段，另建一份。参数: changes (object): 字段名与新的值。返回: 同一种类型的新内容，原来的不变。异常: TypeError为名字不对。"""
        return type(self)(**(self.__dict__ | changes))


class Markup(str):
    """已经写好的HTML或SVG标签，放进页面时不再转义。

    只由本包的画图代码生成，其中来自外部的文字必须先经escape。用单独的类型是为了让普通文字不会被误当成标签放进页面。
    """


def escape(text: str) -> str:
    """把任意文字变成可以放进HTML正文、属性值与SVG文字的写法。

    参数: text (str): 原文字，可以含标签、引号、控制字符或不成对的代理项。
    返回: 转义后的文字；HTML不允许的字符换成U+FFFD（问号方块），回车统一成换行。异常: 无。
    """
    # HTML不允许的字符与回车都属于“不能显示的字符”，所以能显示的文字不用再查。
    if not text.isprintable():
        text = re.sub(_NOT_ALLOWED, '\ufffd', text.replace('\r\n', '\n').replace('\r', '\n'))
    return _escape_markup(text, quote=True)


class Link:
    """指向结果文件夹里另一个文件的链接。

    target是相对报告所在文件夹的路径，用/分隔；不是相对路径时构造就报错，报告里因此不会出现指向外部的链接。
    第一段文件夹或文件名里有冒号时，调用方在前面加./，否则会被当成网址协议（common.relative_link已这样做）。
    """

    def __init__(self, text: str, target: str):
        """记下文字与路径，并检查路径是相对的。

        参数:
            text (str): 显示的文字。
            target (str): 相对路径，用/分隔，没有经过百分号编码。
        返回: None。异常: ValueError为路径是空的、绝对路径、带盘符或带网址协议。
        """
        # 第一段里有冒号的是网址协议（http:、javascript:）或盘符（C:），都不是相对路径。
        if not target or target[0] in '/\\' or ':' in target.split('/', 1)[0]:
            raise ValueError('A link in a report must be a relative path: ' + target)
        self.text, self.target = text, target

    def markup(self) -> str:
        """写成<a>标签。

        参数: 无。返回: HTML；路径里的空格、中文、?、#等按UTF-8百分号编码，不成对的代理项编码成问号。异常: 无。
        """
        return f'<a href="{quote(self.target, safe="/", errors="replace")}">{escape(self.text)}</a>'


class PageLink:
    """指向同一页里另一个位置的链接，例如事件表里的编号指向这个事件的图。"""

    def __init__(self, text: str, key: str):
        """参数: text (str): 显示的文字；key (str): 目标的id，只含小写字母、数字与连字符，由本包的代码给出。返回: None。异常: 无。"""
        self.text, self.key = text, key

    def markup(self) -> str:
        """写成<a>标签。参数: 无。返回: HTML。异常: 无。"""
        return f'<a href="#{self.key}">{escape(self.text)}</a>'

    __str__ = markup  # 结果表先整行套模板，靠多出来的尖括号认出这一行要逐格写，见StoredTable.add。


class State:
    """带颜色的状态文字，例如completed、failed。"""

    def __init__(self, text: str, kind: str = 'neutral'):
        """记下文字与颜色。

        参数:
            text (str): 状态的文字；颜色看不出来时靠它。
            kind (str): 颜色，取STATE_KINDS之一。
        返回: None。异常: ValueError为kind不在STATE_KINDS里。
        """
        if kind not in STATE_KINDS:
            raise ValueError('Unknown state kind: ' + kind)
        self.text, self.kind = text, kind

    def markup(self) -> str:
        """写成带样式类的<span>标签。参数: 无。返回: HTML。异常: 无。"""
        return f'<span class="state {self.kind}">{escape(self.text)}</span>'


def cell_markup(value: object) -> str:
    """把一个格子的内容写成HTML。

    参数: value (object): None为空格子；Link、PageLink、State写成各自的标签；列表或元组逐项写、各占一行；其余转成文字后转义。
    返回: HTML。异常: 无。
    """
    if value is None:
        return ''
    if isinstance(value, (Link, PageLink, State)):
        return value.markup()
    if isinstance(value, (list, tuple)):
        return '<br>'.join(cell_markup(item) for item in value)
    return escape(str(value))


def _title_markup(title: 'str | None') -> str:
    """部件自己的小标题。

    参数: title (str | None): 标题文字；None表示没有。返回: <h3>标签一行，没有标题时为空字符串。异常: 无。
    """
    return '' if title is None else f'<h3>{escape(title)}</h3>\n'


class Facts:
    """键值表：每行一个标签和它的值。值为None、空文字或空列表的行不显示。"""

    def __init__(self, rows: Iterable, title: 'str | None' = None):
        """收下各行，去掉没有值的。

        参数:
            rows (Iterable): 若干个(标签, 值)；值的写法见cell_markup，列表的每一项占一行。
            title (str | None): 小标题；None表示不写。
        返回: None。异常: 无。
        """
        self.rows = [(label, value) for label, value in rows if value is not None and value != '' and value != [] and value != ()]
        self.title = title

    def has_content(self) -> bool:
        """有没有要显示的行。参数: 无。返回: bool。异常: 无。"""
        return bool(self.rows)

    def write(self, handle: TextIO) -> None:
        """写出键值表。参数: handle (TextIO): 可写文字的句柄。返回: None。异常: 句柄的写入错误原样传出。"""
        handle.write(_title_markup(self.title) + '<table class="facts">\n')
        for label, value in self.rows:
            handle.write(f'<tr><th scope="row">{escape(label)}</th><td>{cell_markup(value)}</td></tr>\n')
        handle.write('</table>\n')


class Column(Record):
    """数据表的一列。"""

    title: str  # 表头文字。
    numeric: bool = False  # 数字列：右对齐、等宽字体。


class TableWriter:
    """一行一行地写数据表：写出表头后每次收一行，超过上限的行只计数，结束时说明列出了多少、一共多少。

    不保存任何一行，所以既可以由迭代器驱动（Table），也可以在写结果CSV的同一遍里逐行交进来。
    """

    def __init__(self, handle: TextIO, columns: Sequence, limit: 'int | None'):
        """写出表头。

        参数:
            handle (TextIO): 可写文字的句柄，由调用方打开和关闭。
            columns (Sequence): 各列的Column，顺序就是显示的顺序。
            limit (int | None): 最多列出几行；None表示不限。
        返回: None。异常: ValueError为上限是负数；句柄的写入错误原样传出。
        """
        if limit is not None and limit < 0:
            raise ValueError('The row limit of a report table cannot be negative')
        self.handle, self.limit = handle, limit
        self.total = 0  # 收到的行数，含超过上限没有写出的。
        styles = tuple(NUMBER_STYLE if column.numeric else '' for column in columns)
        self._opening = tuple(f'<td{style}>' for style in styles)
        heads = ''.join(f'<th scope="col"{style}>{escape(column.title)}</th>' for column, style in zip(columns, styles))
        # tabindex让键盘也能滚动表格。
        handle.write(f'<div class="scroll" tabindex="0"><table class="data">\n<thead><tr>{heads}</tr></thead>\n<tbody>\n')

    def add(self, cells: Sequence) -> None:
        """收一行；没到上限时立刻写出，到了上限只计数。

        参数: cells (Sequence): 各格的内容，个数与列数相同，写法见cell_markup。
        返回: None。异常: ValueError为要写出的这一行格数与列数不同；句柄的写入错误原样传出。
        """
        self.total += 1
        if self.limit is None or self.total <= self.limit:
            body = ''.join(f'{opening}{cell_markup(value)}</td>' for opening, value in zip(self._opening, cells, strict=True))
            self.handle.write(f'<tr>{body}</tr>\n')

    def close(self, full: 'Link | str | None' = None, advice: Sequence = ()) -> None:
        """结束表格；有行没有列出时写明列出了前几行、一共几行、完整内容在哪个文件。

        参数:
            full (Link | str | None): 完整内容所在的文件（链接或文件名）；None表示没有这样的文件。
            advice (Sequence): 没有完整内容的文件时接着写的一句话，由几段文字或链接连成，例如怎样才能得到全部；空的表示只写行数。
        返回: None。异常: 句柄的写入错误原样传出。
        """
        self.handle.write('</tbody>\n</table></div>\n')
        if self.limit is not None and self.total > self.limit:
            # 说明的几段直接相连，段与段之间要不要空格由写的人定。
            words = ('All rows: ', full) if full is not None else advice
            where = ' ' + ''.join(cell_markup(word) for word in words) if words else ''
            self.handle.write(f'<p class="more">Only the first {self.limit:,} of {self.total:,} rows are listed.{where}</p>\n')


class Table:
    """由迭代器给出各行的数据表。只能写一次：行取过就没有了。"""

    def __init__(self, columns: Sequence, rows: Iterable, limit: 'int | None' = None, full: 'Link | str | None' = None,
                 title: 'str | None' = None, total: 'int | None' = None, advice: Sequence = ()):
        """记下表的内容，不取任何一行。

        参数:
            columns (Sequence): 各列的Column。
            rows (Iterable): 各行，每行是与列数相同个数的格子（写法见cell_markup）；可以是只能走一遍的迭代器。
            limit (int | None): 最多列出几行，超过的只计数；None表示不限。
            full (Link | str | None): 完整内容所在的文件，超过上限时写在表格下面。
            title (str | None): 小标题；None表示不写。
            total (int | None): 一共有多少行；rows只给得出前一部分时用它说明总数。None表示就是rows的行数。
            advice (Sequence): 没有full、又超过上限时，写在行数后面的一句话，见TableWriter.close。
        返回: None。异常: 无。
        """
        self.columns, self.limit, self.full, self.title, self.total = tuple(columns), limit, full, title, total
        self.advice = advice
        self._rows = iter(rows)
        self._first = []  # has_content先取出来的第一行，写的时候再写它。

    def has_content(self) -> bool:
        """有没有行；为此最多取出第一行并留着。

        参数: 无。返回: bool。异常: 迭代器的异常原样传出。
        """
        if not self._first:
            for row in self._rows:
                self._first.append(row)
                break
        return bool(self._first)

    def write(self, handle: TextIO) -> None:
        """取一行写一行，直到迭代器走完。

        参数: handle (TextIO): 可写文字的句柄。返回: None。异常: 迭代器与句柄的异常原样传出；格数不对时ValueError。
        """
        handle.write(_title_markup(self.title))
        writer = TableWriter(handle, self.columns, self.limit)
        while self._first:
            writer.add(self._first.pop())
        for row in self._rows:
            writer.add(row)
        if self.total is not None:
            writer.total = max(writer.total, self.total)
        writer.close(self.full, self.advice)


class StoredTable:
    """先一行一行收下、拼页面时再写进去的表：不多的行留在内存里，多了就写进一个临时片段文件，拼页面时原样拷过去。

    用在结果表上：行在写结果文件的同一遍里交来，那时页面还没有开始写，结果文件最终的名字也还没有定，所以full在写页面之前才填。
    每个事件都要经过这里，所以整行一次排好、一次检查；片段文件由建临时文件夹的一方清理。
    """

    _BUFFER = 1_000_000  # 内存里至多攒这么多个字符，超过就写进片段文件。Windows上新建一个文件约3毫秒，几千行以内的表因此不落盘。

    def __init__(self, path: Path, columns: Sequence, limit: int, title: 'str | None' = None):
        """准备收行，还不建文件。

        参数:
            path (Path): 片段文件的位置；所在文件夹用到时才建。
            columns (Sequence): 各列的Column。
            limit (int): 最多列出几行，超过的只计数，不排版也不写。
            title (str | None): 小标题；None表示不写。
        返回: None。异常: 无。
        """
        self.path, self.columns, self.limit, self.title = path, tuple(columns), limit, title
        self.full, self.advice = None, ()  # 有行没有列出时写在行数后面的话，见TableWriter.close；写页面之前填。
        self.note = None  # 表格下面另写的一句话；写页面之前填。
        self.total = 0  # 收到的行数，含超过上限没有留下的。
        self._rows, self._size = [], 0  # 还在内存里的各行，与它们一共多少个字符。
        self._stored = False  # 片段文件里有没有内容。
        # 一行的模板，不带换行；标签里只有<、>与双引号，另记下它们各有几个。
        self._pattern = '<tr>' + ''.join(f'<td{NUMBER_STYLE}>%s</td>' if column.numeric else '<td>%s</td>' for column in self.columns) + '</tr>'
        self._marks = tuple(map(self._pattern.count, '<>"'))

    def add(self, cells: Sequence) -> None:
        """收下一行；到了上限只计数。

        参数: cells (Sequence): 各格的内容，与结果CSV的一行相同，只有文字、数与None（空格子），个数与列数相同；要加链接的格子换成PageLink。
        返回: None。异常: TypeError为格数与列数不同；OSError为写不了片段文件。
        做法: 先整行套进模板；符号的个数与模板自己的相同、又都是能显示的字符时，各格里没有要转义的内容，直接可用，否则逐格转义后重排。
        """
        self.total += 1
        if self.total > self.limit:
            return
        if None in cells:
            cells = ['' if cell is None else cell for cell in cells]
        row = self._pattern % tuple(cells)
        less, more, quotes = self._marks
        if row.count('<') != less or row.count('>') != more or row.count('"') != quotes or '&' in row or "'" in row or not row.isprintable():
            row = self._pattern % tuple(map(cell_markup, cells))
        self._rows.append(row)
        self._size += len(row)
        if self._size > self._BUFFER:
            self.path.parent.mkdir(exist_ok=True)
            with self.path.open('a', encoding='utf-8', newline='') as handle:
                handle.write('\n'.join(self._rows) + '\n')
            self._stored, self._rows, self._size = True, [], 0

    def has_content(self) -> bool:
        """有没有行。参数: 无。返回: bool。异常: 无。"""
        return self.total > 0

    def write(self, handle: TextIO) -> None:
        """把收下的内容写进页面。参数: handle (TextIO): 可写文字的句柄。返回: None。异常: OSError为读不了片段文件；句柄的写入错误原样传出。"""
        handle.write(_title_markup(self.title))
        writer = TableWriter(handle, self.columns, self.limit)
        if self._stored:
            with self.path.open(encoding='utf-8', newline='') as source:
                copyfileobj(source, handle)
        if self._rows:
            handle.write('\n'.join(self._rows) + '\n')
        writer.total = self.total
        writer.close(self.full, self.advice)
        if self.note:
            handle.write(f'<p class="more note">{escape(self.note)}</p>\n')


class Notes:
    """提示列表：每条一项，换行保留。"""

    def __init__(self, items: Iterable, title: 'str | None' = None):
        """收下各条提示。

        参数:
            items (Iterable): 各条的内容，写法见cell_markup。
            title (str | None): 小标题；None表示不写。
        返回: None。异常: 无。
        """
        self.items, self.title = tuple(items), title

    def has_content(self) -> bool:
        """有没有提示。参数: 无。返回: bool。异常: 无。"""
        return bool(self.items)

    def write(self, handle: TextIO) -> None:
        """写出列表。参数: handle (TextIO): 可写文字的句柄。返回: None。异常: 句柄的写入错误原样传出。"""
        handle.write(_title_markup(self.title) + '<ul class="notes">\n')
        for item in self.items:
            handle.write(f'<li>{cell_markup(item)}</li>\n')
        handle.write('</ul>\n')


class Figure:
    """图的容器：小标题、SVG与图下说明。"""

    def __init__(self, markup: Markup, title: 'str | None' = None, note: 'str | None' = None):
        """收下画好的图。

        参数:
            markup (Markup): 画图代码写好的SVG；空的表示没有图。
            title (str | None): 小标题；None表示不写。
            note (str | None): 图下面的说明；None或空文字表示不写。
        返回: None。异常: TypeError为markup不是Markup（普通文字不能不经转义放进页面）。
        """
        if not isinstance(markup, Markup):
            raise TypeError('A report figure needs Markup made by the drawing code')
        self.markup, self.title, self.note = markup, title, note

    def has_content(self) -> bool:
        """有没有图。参数: 无。返回: bool。异常: 无。"""
        return bool(self.markup)

    def write(self, handle: TextIO) -> None:
        """写出图。参数: handle (TextIO): 可写文字的句柄。返回: None。异常: 句柄的写入错误原样传出。"""
        note = f'<figcaption>{escape(self.note)}</figcaption>\n' if self.note else ''
        handle.write(f'<figure>\n{_title_markup(self.title)}{self.markup}\n{note}</figure>\n')


class Section:
    """页面里的一块：一个标题加若干部件。部件都没有内容时整块不出现。"""

    def __init__(self, key: str, title: str, parts: Sequence):
        """记下这一块的内容。

        参数:
            key (str): 页面内的锚点，一份报告里不重复；小写字母开头，只含小写字母、数字、连字符。
            title (str): 标题，也是目录里的文字。
            parts (Sequence): Facts、Table、Notes、Figure，按显示的先后。
        返回: None。异常: ValueError为key含不允许的字符。
        """
        # 标识同时用作页面里的锚点，只用这几种字符就不需要转义。
        if not (key.isascii() and key[:1].isalpha() and key.islower() and key.replace('-', '').isalnum()):
            raise ValueError('A report section key must be lower-case letters, digits and hyphens: ' + key)
        self.key, self.title, self.parts = key, title, parts


class Header(Record):
    """页面最上面的抬头。"""

    title: str  # 报告的标题，也是浏览器标签页上的文字。
    result: State  # 一句话结果。
    facts: tuple = ()  # 标题下面的(标签, 值)，例如生成时间与程序版本，由调用方给出。


def write_page(handle: TextIO, header: Header, sections: Iterable) -> None:
    """写出整个页面。

    参数:
        handle (TextIO): 可写文字的句柄，应以UTF-8打开并且不转换换行；本函数只调用它的write。
        header (Header): 抬头。
        sections (Iterable): 各块Section，按显示的先后；没有内容的部件与块跳过。
    返回: None。异常: ValueError为两块的key相同；部件里的迭代器与句柄的异常原样传出，此时已写出的部分由调用方清理。
    """
    shown = []
    for section in sections:
        parts = [part for part in section.parts if part.has_content()]
        if parts:
            shown.append((section, parts))
    keys = [section.key for section, _ in shown]
    if len(set(keys)) != len(keys):
        raise ValueError('Two sections of a report have the same key')
    # 内容安全策略写在样式与正文之前，之后的内容才受它约束。
    handle.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                 f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">\n'
                 '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                 f'<title>{escape(header.title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n')
    handle.write(f'<header>\n<h1>{escape(header.title)}</h1>\n<p class="result">{header.result.markup()}</p>\n')
    facts = Facts(header.facts)
    if facts.has_content():
        facts.write(handle)
    handle.write('</header>\n')
    if shown:
        links = ''.join(f'<a href="#{section.key}">{escape(section.title)}</a>\n' for section, _ in shown)
        handle.write(f'<nav aria-label="Contents">\n{links}</nav>\n')
    handle.write('<main>\n')
    for section, parts in shown:
        handle.write(f'<section id="{section.key}">\n<h2>{escape(section.title)}</h2>\n')
        for part in parts:
            part.write(handle)
        handle.write('</section>\n')
    handle.write('</main>\n</body>\n</html>\n')
