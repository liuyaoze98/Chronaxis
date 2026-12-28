"""改写报文的取值文件（CAN-TOOLS-04/A4，BL-23）：一条改写写table时，把文件里取用的每一列读成一张取值表，各成一条改写。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第14小节，决定见Docs/Decisions/CAN-TOOLS-04.md第3、16、22、43至46项。

要解决的问题: 物理量随时间变化的值常常在表格软件里改，或由别的程序算出来，点很多，写不进配置。
输入: 一个或几个CSV文件，版式与chronaxis can decode写出的表相同（results.decoded_csv）：每个信号占一组列——seconds，可选的time，然后是数值列；
    数值列的表头是“信号名(通道,报文名,DBC文件名)”或“名字(通道,报文ID,bits)”，按原始码导出的末尾还有raw标记，例如“信号名(通道,报文名,DBC文件名,raw)”；
    按位定位的列的位置写在配置的signals里；它的格子要写状态文字时，
    signals的那一项里另写choices（各码的文字，CAN-TOOLS-04/B2）。
输出: 每一列一条EditRequest，取值表是frame_edit_points.ValuePoints；之后的换码、取值、计数与配置里直接写points完全相同。
处理步骤:
    1. 先只读各文件的表头，定下取用哪些列、各是哪个信号，写法有错时不必读完大文件；
    2. 再逐块读各文件，按列换成整数：时刻换成纳秒，数按十进制文字精确换成“整数＋小数位数”，取值表文字记成序号；
    3. 几个文件里同一表头的行首尾相接，核对时刻的先后，与这条改写的选项合成取值表。
每一列的行: seconds与取值都空表示这一列到此为止；seconds有、取值空是空点；其余组合报错。
格子的读法（决定第61、62、65项）: 格子与取值表（或choices）里的文字都去掉首尾空格再比；两者都能读成数时比数值，因为表格软件会把1.0存成1。
    格子既能读成数、又是取值表里的文字时，两种读法得到同一个码就照写，得到不同的码就报错，不悄悄取其中一种。
原始码（CAN-TOOLS-04/B4、F1）: 表头带raw标记的列，格子里的数是原始码，不能写取值表文字；没有标记的列由这一条改写的values决定，写values: raw时才是原始码
    （0.6.0按原始码导出的表没有标记）。一张表里两种列可以都有，各按各的。解码导出values: raw的表不改就写回时逐字节相同。
    值就是码的列（上面两种，或按位定位而没配系数、偏移）的格子还可以写成0x1A、0b11010，按位的样子读。
字节串（CAN-TOOLS-04/B3）: 按位定位、写byte与byte_count的列，格子可以写成一串字节（如AA BB CC），按帧里的先后原样写；一列里要么全是数或文字，
    要么全是字节串，由第一个有值的格定下。超过8个字节的列只能是字节串。
time列（决定第43项）: 每一行的time减seconds要是同一个时刻，程序把“这个时刻＋seconds”当作日期时间来对。time只用来定出导出时的起点，
    逐行的精度靠seconds，所以表格软件把time改写成只到分钟时能查出来。
内存: 文件按块读，一块最多_CELLS格；读出的点按ValuePoints.ram_bytes的口径计入内存额度，超出时报错。
约束: 只读取值文件与DBC定义，不读报文文件，不改任何文件；报错写出文件、行、列。
"""

import csv
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from itertools import islice
from pathlib import Path
import re

import numpy as np

from ..planning.checks import PlanValidationError, absolute_path, text_at
from ..planning.frame_signals import SignalField, _listed, frame_id_text, resolve_signal_field
from ..sources.bit_fields import BitFieldError, looks_like_bytes
from .errors import BudgetExceededError
from .frame_edit_codes import KEEP_CODES, code_of, codes_field, is_code_text, no_code, raw_text, read_values, takes_codes
from .frame_edit_points import TableColumn, ValuePoints, _exact_code, _largest, _Limits, _time_text, encode_points, label_bytes, point_bytes, read_options, read_repeat

_INT64 = 1 << 63  # int64能表示的绝对值上限（不含）。
_CELLS = 500_000  # 一次读进来的一块最多约这么多格（行数×列数）。
_ROWS = 65536  # 一块最多这么多行。
_HEADER = re.compile(r'([^(]+)\((\d+),([^,]+),(.+?)(, *raw)?\)')  # 数值列的表头：名字(通道,报文名或报文ID,DBC文件名或bits)，按原始码导出的末尾有raw标记。
_NUMBER = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d{1,4})?', re.ASCII)  # 十进制数，可带小数与科学计数法。
_STAMP = re.compile(r'(?:1[789]|2[01])\d\d-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?', re.ASCII)  # time列的写法，与解码导出相同，小数0至9位；年份为纳秒整数能表示的1700至2199年。
_PLAIN = frozenset('0123456789.-')  # 只含这些字符的数走整批换算。


@dataclass(frozen=True, eq=False)
class EditTable:
    """一条改写用到的取值文件（摘要与转换记录用）；同一条改写里各列共用一个。"""

    where: str  # table在配置里的位置，例如'$.outputs.can_frames.edits[0].table'。
    files: tuple  # 各文件：((文件名, 取用的列里最多有几行), ...)，按写的先后。


@dataclass(frozen=True)
class _Declared:
    """signals里的一项：一个按位定位的列的位置，当作数与当作字节串各查一次；用哪一种由这一列的格子定下。至少有一种不是None。"""

    where: str  # 这一项在配置里的位置，例如'$.outputs.can_frames.edits[0].signals[0]'。
    name: str  # 名字（表头用）。
    number: 'SignalField | None'  # 当作数时的位置（含choices）；只能是字节串，或写法不够（多于1个字节没写byte_order）时为None。
    strings: 'SignalField | None'  # 当作字节串时的位置；不是2至64个整字节，或写了对字节串没有意义的项时为None。
    problem: 'PlanValidationError | None' = None  # number为None而格子写成数时报出的错误。

    @property
    def field(self) -> SignalField:
        """这一项的位置，数的优先。参数: 无。返回: SignalField。异常: 无。"""
        return self.number or self.strings


class _Column:
    """正在读的一列：累计各文件里的行，读完换成取值表。"""

    __slots__ = ('header',  # 数值列的表头全文。
                 'marked',  # True为表头带raw标记：格子里是原始码，与这一条改写写不写values无关。
                 'field',  # 这一列改哪个信号（SignalField，只有一种帧）；定下是字节串以后换成当作字节串的位置。
                 'declared',  # 按位定位的列在signals里的那一项（_Declared）；DBC信号的列为None。
                 'first',  # 第一个有值的格在文件里的位置与写法，例如'edit.csv, row 2, column ... holds the number 5'；还没有时为None。
                 'strings',  # True为这一列是字节串；还没有值而两种都可能时为False。
                 'labels',  # 用到的取值表文字→序号，按第一次出现的先后。
                 'known',  # 这个信号的取值表文字（按位定位的列为choices里的文字）：去掉首尾空格的文字→[(码, 原来的文字), ...]；没有取值表时为空。
                 'numeric',  # known里又能读成数的文字：数值Fraction→[(码, 原来的文字), ...]；没有这种文字时为空。
                 'readings',  # 遇到过的、与numeric里的数值相等的格子→怎样读（见reading）。
                 'apply',  # 'set'替换，'add'、'multiply'与原值相加、相乘。
                 'bits',  # True为按位定位的列，报错里的改法与DBC信号不同。
                 'parts',  # 读到的各段：(时刻int64, 数, 小数位数, 空点bool, 文字序号int64)。
                 'files',  # 各文件里这一列的行数：[[文件名, 行数], ...]。
                 'ended')  # 当前文件里这一列在第几行结束；还没结束时为None。

    def __init__(self, header: str, found: 'SignalField | _Declared', apply: str = 'set', codes: bool = False) -> None:
        """建立空的一列。参数: header (str): 表头；found (SignalField | _Declared): 改哪个信号，按位定位的列为signals里的那一项；
        apply (str): 'set'替换；'add'、'multiply'时格子里的数是加数或倍数，不与取值表文字比；codes (bool): True为这一条改写写了values: raw；
        表头带raw标记的列不看它，总是原始码。返回: None。异常: 无。"""
        self.declared = found if isinstance(found, _Declared) else None
        field = found.field if self.declared else found
        self.marked = is_marked(header)
        field = codes_field(field) if codes or self.marked else field
        self.header, self.field, self.labels, self.parts, self.files, self.ended = header, field, {}, [], [], None
        self.first, self.strings = None, field.targets[0].layout.is_bytes
        layout = field.targets[0].layout
        self.known, self.bits = {}, layout.bits is not None
        self.apply, self.numeric, self.readings = apply, {}, {}
        for code, label in layout.choices:
            text = label.strip()
            self.known.setdefault(text, []).append((code, label))
            if apply == 'set' and _NUMBER.fullmatch(text):
                self.numeric.setdefault(Fraction(text), []).append((code, label))

    def listed(self, cell: str) -> list:
        """一个能读成数的格子可能指的取值表文字：数值相等就算，因为表格软件会把1.0存成1。

        参数: cell (str): 格子的文字。返回: [(码, 原来的文字), ...]；没有这种文字，或格子不是数时为空列表。异常: 无。"""
        return self.numeric.get(Fraction(cell), []) if _NUMBER.fullmatch(cell) else []

    def reading(self, text: str, code: int) -> tuple:
        """一个既能读成数、又是取值表文字的格子怎样读。

        参数: text (str): 格子的文字；code (int): 按文字读的码。
        返回: (读法, 按数读的码)：读法是'number'（两种读法的码相同，按数读）、'text'（码相同，但这个数不在能写的范围里，按文字写）
            或'differ'（码不同，不能写）；按数读的码是没有取整的Fraction。异常: 无。
        """
        if text not in self.readings:
            layout = self.field.targets[0].layout
            exact = _exact_code(layout, text)
            if (exact if layout.is_float else round(exact)) != code:
                kind = 'differ'
            else:
                # 取值表的文字不按DBC范围检查，数要检查；码相同而数在范围以外时按文字写，与“相同就照写”一致。
                kind = 'number' if layout.is_float or bool(_Limits(layout).writable(np.array([code], dtype=object))[0]) else 'text'
            self.readings[text] = kind, exact
        return self.readings[text]


def is_marked(header: str) -> bool:
    """数值列的表头有没有raw标记（解码导出values: raw时加上，CAN-TOOLS-04/F1）。

    参数: header (str): 表头，例如'PackVoltage(1,BMS_Status,vehicle.dbc,raw)'。返回: 有标记时为True；认不出的表头为False。异常: 无。"""
    found = _HEADER.fullmatch(header)
    return found is not None and found[5] is not None


class _Reader:
    """读一条改写的取值文件。

    状态: columns为取用的列（表头→_Column，按在表里第一次出现的先后），读各文件时逐块往里接。
    """

    def __init__(self, where: str, options: dict, budget: 'ResourceBudget') -> None:
        """记下位置与选项。参数: where (str): table在配置里的位置；options (dict): read_options的结果；budget (ResourceBudget): 读出的点计入它。
        返回: None。异常: 无。"""
        self.where, self.options, self.budget = where, options, budget
        self.columns = {}

    def fail(self, message: str, hint: 'str | None' = None) -> PlanValidationError:
        """报在table上的错误。参数: message (str): 说明；hint (str | None): 改法。返回: PlanValidationError（由调用方抛出）。异常: 无。"""
        return PlanValidationError(self.where, message, hint=hint)

    def open_rows(self, path: Path) -> 'Iterator[list]':
        """逐行读一个CSV文件。

        参数: path (Path): 文件。返回: 生成器，每项是一行的各格文字（没有去掉首尾空白）。
        异常: PlanValidationError为文件不存在、读不了、不是UTF-8，或CSV写法不对。
        """
        if not path.is_file():
            raise self.fail(f'the table file {path} does not exist', 'correct the path; a relative path starts at the folder of the config file')
        try:
            with path.open(encoding='utf-8-sig', newline='') as stream:
                yield from csv.reader(stream)
        except UnicodeDecodeError as error:
            raise self.fail(f'{path.name} is not UTF-8 text', 'save it again as "CSV UTF-8 (Comma delimited)" in Excel, or as UTF-8 in a text editor') from error
        except csv.Error as error:
            raise self.fail(f'{path.name} cannot be read as CSV: {error}') from error
        except OSError as error:
            raise self.fail(f'cannot read {path}: {error.strerror or error}') from error

    def header(self, path: Path) -> list:
        """读一个文件的表头。参数: path (Path): 文件。返回: 各格文字（去掉首尾空白，去掉末尾的空格子）。异常: PlanValidationError见open_rows，或文件是空的。"""
        cells = [cell.strip() for cell in next(self.open_rows(path), [])]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            raise self.fail(f'{path.name} has no header row', 'the first row holds the headers, as in a table written by chronaxis can decode')
        return cells

    def groups(self, name: str, cells: list, wanted: 'set | None') -> list:
        """一个文件里取用的各组列。

        参数: name (str): 文件名；cells (list): 表头；wanted (set | None): 要取的数值列表头，None表示全部。
        返回: [(数值列的表头, seconds在第几格, time在第几格或None, 数值在第几格), ...]，格从0数。
        异常: PlanValidationError为数值列前面没有紧跟着的seconds、seconds后面没有数值列、同一表头出现两次，或同一个文件里有的列有time、有的没有。
        """
        result, seen = [], {}
        for index, cell in enumerate(cells):
            if cell in ('seconds', 'time'):
                # 取全部列时，seconds（或seconds、time）后面要跟着数值列，免得悄悄漏掉一组。
                following = cells[index + 1] if index + 1 < len(cells) else ''
                if wanted is None and (not following or following == 'seconds' or cell == following):
                    raise self.fail(f'{name}: column {index + 1} ({cell}) has no value column after it',
                                    'each group of columns is seconds, optionally time, then the value column')
                continue
            if wanted is not None and cell not in wanted:
                continue
            if index and cells[index - 1] == 'seconds':
                seconds, time = index - 1, None
            elif index > 1 and cells[index - 2:index] == ['seconds', 'time']:
                seconds, time = index - 2, index - 1
            else:
                raise self.fail(f'{name}: column {index + 1} ({cell or "no header"}) has no seconds column right before it',
                                'each value column follows its own seconds column (or seconds and time); to skip other columns, list the ones to use in columns')
            if cell in seen:
                raise self.fail(f'{name}: columns {seen[cell]} and {index + 1} have the same header {cell}', 'delete one of them')
            seen[cell] = index + 1
            result.append((cell, seconds, time, index))
        if len({time is None for _, _, time, _ in result}) > 1:
            raise self.fail(f'{name}: some value columns have a time column and others do not', 'give every group a time column, or delete all time columns')
        return result

    def read(self, path: Path, groups: list, width: int) -> 'int | None':
        """读一个文件里取用的各列，接到各列已有的行后面。

        参数: path (Path): 文件；groups (list): groups的结果；width (int): 表头有几格。
        返回: “time减seconds”得到的起点（纳秒，自1970-01-01零点的当地日期时间）；没有time列或一行也没有时为None。
        异常: PlanValidationError为某一格写法不对、一列结束以后又有内容、点太多超出内存额度等，说明里写出文件、行与列。
        """
        base, rows = None, self.open_rows(path)
        next(rows)
        for header, *_ in groups:
            self.columns[header].ended = None
            self.columns[header].files.append([path.name, 0])
        size, start = max(1, min(_ROWS, _CELLS // width)), 2  # start为这一块的第一行是文件的第几行（表头是第1行）。
        while block := list(islice(rows, size)):
            for number, row in enumerate(block, start):
                if len(row) < width:
                    row.extend([''] * (width - len(row)))
                elif len(row) > width and any(cell.strip() for cell in row[width:]):
                    raise self.fail(f'{path.name}, row {number} has more cells than the header row')
            for header, seconds, time, value in groups:
                column = self.columns[header]
                cells = [[row[index].strip() for row in block] if index is not None else None for index in (seconds, time, value)]
                base = self.take(path.name, column, start, *cells, base)
            start += len(block)
        return base

    def take(self, name: str, column: _Column, start: int, seconds: list, stamps: 'list | None', values: list, base: 'int | None') -> 'int | None':
        """收下一列在一块里的行。

        参数: name (str): 文件名；column (_Column): 这一列；start (int): 这一块的第一行是第几行；seconds (list): seconds各格的文字；
            stamps (list | None): time各格的文字，没有time列时为None；values (list): 数值列各格的文字；base (int | None): 这个文件里已定下的起点。
        返回: 起点（第一次遇到time时由第一行定下）。异常: PlanValidationError见read。
        """
        used = [bool(first or last or (stamps is not None and stamps[index])) for index, (first, last) in enumerate(zip(seconds, values))]
        count = 0 if column.ended is not None else used.index(False) if False in used else len(used)
        # 一列结束（各格都空）以后不能再有内容，否则多半是中间误删了一行。
        later = next((index for index in range(count, len(used)) if used[index]), None)
        if later is not None:
            ended = column.ended if column.ended is not None else start + count
            raise self.fail(f'{name}, row {start + later}, column {column.header}: there is content here, but the column ended in row {ended}, '
                            'where both cells are empty', 'delete the empty row, or write the seconds and leave only the value empty to leave frames unchanged')
        if count < len(used) and column.ended is None:
            column.ended = start + count
        if not count:
            return base
        place = lambda index: f'{name}, row {start + index}, column {column.header}'
        missing = next((index for index in range(count) if not seconds[index]), None)
        if missing is not None:
            raise self.fail(f'{place(missing)}: the seconds are empty', 'write the seconds, or delete the value too')
        times = self.nanoseconds(seconds[:count], place)
        if stamps is not None:
            base = self.start_of(stamps[:count], times, base, place)
        known = len(column.labels)
        part = self.numbers(column, values[:count], place)
        added = label_bytes(list(column.labels)[known:]) if column.strings and len(column.labels) > known else 0  # 字节串的点可以各不相同，另计。
        try:
            self.budget.reserve_ram(count * point_bytes(self.options['connect']) + added)
        except BudgetExceededError as error:
            raise self.fail(f'{name} has more points than the memory budget of {self.budget.memory_budget_bytes} bytes allows (reached row {start + count - 1} '
                            f'of column {column.header})', 'write a larger execution.memory_budget_bytes, or use fewer columns or files') from error
        column.parts.append((times, *part))
        column.files[-1][1] += count
        return base

    def nanoseconds(self, cells: list, place: 'Callable[[int], str]') -> np.ndarray:
        """把seconds各格换成整数纳秒。

        参数: cells (list): 各格的文字，都不空；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: int64数组，与cells等长。异常: PlanValidationError为不是数、不是整数纳秒，或太大。
        """
        mantissas, digits, bad = _decimals(cells)
        if bad is not None:
            raise self.fail(f'{place(bad)}: the seconds "{cells[bad]}" are not a number', 'write seconds as a number, for example 2 or 0.25')
        if digits > 9:
            # 多于9位小数的部分要都是0，否则不是整数纳秒。
            rest = [int(item) % 10**(digits - 9) != 0 for item in mantissas.tolist()]
            if any(rest):
                raise self.fail(f'{place(rest.index(True))}: the seconds must be a whole number of nanoseconds, and {cells[rest.index(True)]} is not')
            mantissas, digits = np.array([int(item) // 10**(digits - 9) for item in mantissas.tolist()], dtype=object), 9
        times = mantissas.astype(object) * 10**(9 - digits) if _largest(mantissas) * 10**(9 - digits) >= _INT64 else mantissas.astype(np.int64) * 10**(9 - digits)
        if times.dtype == object:
            large = next(index for index, item in enumerate(times.tolist()) if abs(item) >= _INT64)
            raise self.fail(f'{place(large)}: the seconds {cells[large]} are too large')
        return times

    def start_of(self, cells: list, times: np.ndarray, base: 'int | None', place: 'Callable[[int], str]') -> int:
        """由time与seconds得到起点，并核对各行的起点相同。

        参数: cells (list): time各格的文字；times (np.ndarray): 同一行的seconds，int64纳秒；base (int | None): 前面的行定下的起点；
            place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: 起点（纳秒，自1970-01-01零点的当地日期时间）。
        异常: PlanValidationError为time写法不对，或有一行与前面的行得到的起点不同。
        """
        from ..can_convert_ranges import _date_time
        advice = 'spreadsheet programs often rewrite this column when they save a CSV; delete all time columns, or export the table again and change only the values'
        unread = next((index for index, cell in enumerate(cells) if not _STAMP.fullmatch(cell)), None)
        if unread is not None:
            raise self.fail(f'{place(unread)}: cannot read the time "{cells[unread]}"; it must look like 2026-07-03 15:59:06.000000', advice)
        # 写法对而日期不存在的，在这里由_date_time报出。
        try:
            stamps = np.array([cell.replace(' ', 'T') for cell in cells], dtype='datetime64[ns]').astype(np.int64)
        except ValueError:
            stamps = np.array([_date_time(cell, self.where)[0] for cell in cells], dtype=np.int64)
        starts = stamps - times
        base = int(starts[0]) if base is None else base
        other = np.flatnonzero(starts != base)
        if other.size:
            index = int(other[0])
            raise self.fail(f'{place(index)}: the time {cells[index]} minus {_time_text(int(times[index]), False)} is {_time_text(int(starts[index]), True)}, '
                            f'but the rows before give {_time_text(base, True)}; the two columns must agree in every row', advice)
        return base

    def numbers(self, column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple:
        """把数值列各格换成数、空点与取值表文字。

        参数: column (_Column): 这一列；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: (数乘以10的若干次方，int64或Python整数; 小数位数; 空点bool; 文字或字节串的序号int64，都不是的为-1)，数组都与cells等长。
        异常: PlanValidationError为既不是数、也不是这个信号的取值表文字，既是数又是文字而两种读法的码不同，文字对应几个码，数太大；
            或字节串写得不对、与数混写（见settle、byte_strings）。
        """
        self.settle(column, cells, place)
        if column.strings:
            return self.byte_strings(column, cells, place)
        blank = np.array([not cell for cell in cells], dtype=bool)
        marks = np.full(len(cells), -1, dtype=np.int64)
        cells, coded = self.code_cells(column, cells, place)
        # 取值表里有像数的文字时，逐格看是不是它：两种读法的码不同就报错；按文字写的记下序号，下面换算时当0。写成0x1A的格已经说明是码，不再比。
        for index, cell in enumerate(cells) if column.numeric else ():
            found = [] if index in coded else column.listed(cell)
            if found:
                code, label = self.label(column, cell, found, index, place)
                if self.either(column, cell, code, label, index, place) == 'text':
                    marks[index] = column.labels.setdefault(label, len(column.labels))
        mantissas, digits, bad = _decimals([cell if cell and mark < 0 else '0' for cell, mark in zip(cells, marks.tolist())] if column.numeric else
                                           [cell or '0' for cell in cells])
        if bad is not None:
            # 有不是数的格：能对上取值表文字的记下序号，其余报错；再按去掉文字以后的格换算一次。
            for index in range(bad, len(cells)):
                cell = cells[index]
                if not cell or _NUMBER.fullmatch(cell):
                    continue
                if column.field.targets[0].layout.physical is not None:
                    message, hint = raw_text(column.field.targets[0].layout, cell, column.marked)
                    raise self.fail(f'{place(index)}: {message}', hint)
                if cell not in column.known:
                    # 按位定位的列的文字来自signals那一项的choices，其余来自DBC的取值表。
                    kind = ('choices of its signals entry', 'choices has ') if column.bits else ('value table of the signal', 'the value table has ')
                    advice = 'write a number, or leave the cell empty to leave frames unchanged from this time on'
                    if column.bits and column.declared.strings is not None:
                        advice += '; to write bytes, write two hexadecimal digits per byte with spaces between, for example AA BB CC'
                    if column.bits:
                        advice += '; to write state texts, add choices to its signals entry, for example choices: [[0, Idle], [1, Charging]]'
                    raise self.fail(f'{place(index)}: "{cell}" is not a number' + (f' and not in the {kind[0]}' if column.known else ''),
                                    kind[1] + _listed(sorted(column.known)) if column.known else advice)
                marks[index] = column.labels.setdefault(self.label(column, cell, column.known[cell], index, place)[1], len(column.labels))
            mantissas, digits, bad = _decimals([cell if cell and mark < 0 else '0' for cell, mark in zip(cells, marks.tolist())])
            if bad is not None:
                raise self.fail(f'{place(bad)}: "{cells[bad]}" is too large or too small')
        return mantissas, digits, blank, marks

    def code_cells(self, column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple:
        """把写成十六进制、二进制文字的格换成十进制的码（CAN-TOOLS-04/B4）。

        参数: column (_Column): 这一列；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: (各格的文字, 换过的格的下标集合)；没有这种格时第一项就是原来的cells。
        异常: PlanValidationError为这一列的数不是原始码、乘数写成码、位数不够放，或这段文字又在choices里而两种读法的码不同。
        """
        # 全是十进制数的列（最常见）只看一遍有没有0x、0b的字母。
        if not set('xXbB') & set(''.join(cells)):
            return cells, set()
        layout, result, coded = column.field.targets[0].layout, list(cells), set()
        for index, cell in enumerate(cells):
            if not is_code_text(cell):
                continue
            listed = [code for code, _ in column.known.get(cell, ())]
            if not takes_codes(layout):
                if listed:
                    continue  # 取值表里就有这段文字，照文字写。
                message, hint = no_code(layout, cell)
                raise self.fail(f'{place(index)}: {message}', hint)
            if column.apply == 'multiply':
                raise self.fail(f'{place(index)}: "{cell}" is a code, but with apply: multiply the value is a factor', 'write the factor as a number, for example 1.1')
            try:
                code = code_of(layout, cell, self.where)
            except PlanValidationError as error:
                raise self.fail(f'{place(index)}: {error.message}', error.hint) from error
            if listed and set(listed) != {code}:
                raise self.fail(f'{place(index)}: "{cell}" can be read two ways: as a code it is {code}, as a text from choices it is code {listed[0]}',
                                f'write the code as a number, or give code {listed[0]} another text in choices')
            result[index] = str(code)
            coded.add(index)
        return result, coded

    def settle(self, column: _Column, cells: list, place: 'Callable[[int], str]') -> None:
        """定下一列是数还是字节串（由第一个有值的格决定），并核对后面的格没有改变写法。

        参数: column (_Column): 这一列；cells (list): 这一块各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: None（改column的first、strings、field）。
        异常: PlanValidationError为数与字节串混写，或这一列是数而signals里的位置缺少当作数要有的项（多于1个字节没写byte_order）。
        """
        declared = column.declared
        if declared is None or declared.strings is None or declared.number is None and declared.problem is None:
            return  # DBC信号的列、不能是字节串的列、只能是字节串的列，都已经定下。
        # 只在有分隔符的格里找字节串，全是数的列不逐格匹配。
        found = next((index for index, cell in enumerate(cells) if cell and looks_like_bytes(cell)), None) if any(' ' in cell or ',' in cell for cell in cells) else None
        valued = next((index for index, cell in enumerate(cells) if cell), None)
        if valued is None:
            return
        if column.first is None:
            column.strings = found == valued
            if column.strings:
                column.field = declared.strings
            elif declared.number is None:
                raise declared.problem
            column.first = f'{place(valued)} holds ' + (f'the byte string "{cells[valued]}"' if column.strings else f'"{cells[valued]}"')
        if found is not None and not column.strings:
            raise self.fail(f'{place(found)}: "{cells[found]}" is a byte string, but {column.first}',
                            'write all values of a column the same way: all numbers or texts, or all byte strings')

    def byte_strings(self, column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple:
        """把字节串列的各格换成序号，核对写法与字节数。

        参数: column (_Column): 这一列，strings为True；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: 与numbers相同，数都为0。异常: PlanValidationError为不是字节串、字节数与byte_count不符，或前面是字节串而这一格是数。
        """
        field, marks = column.field.targets[0].layout.bits, []
        for index, cell in enumerate(cells):
            # 大小写不同的写法是同一串字节，统一成大写再记。
            text = cell.upper()
            if text and text not in column.labels:
                if column.first is not None and _NUMBER.fullmatch(cell):
                    raise self.fail(f'{place(index)}: "{cell}" is a number, but {column.first}',
                                    'write all values of a column the same way: all numbers or texts, or all byte strings')
                try:
                    field.read(cell)
                except BitFieldError as error:
                    raise self.fail(f'{place(index)}: {error}', error.hint) from error
                column.labels[text] = len(column.labels)
            marks.append(column.labels[text] if text else -1)
        marks = np.array(marks, dtype=np.int64)
        return np.zeros(marks.size, dtype=np.int64), 0, marks < 0, marks

    def label(self, column: _Column, cell: str, found: list, index: int, place: 'Callable[[int], str]') -> tuple:
        """格子对上的取值表文字，写成取值表里原来的样子（可以带首尾空格）。

        参数: column (_Column): 这一列；cell (str): 格子的文字；found (list): 对上的各项[(码, 原来的文字), ...]，至少一项；index (int): 第几格；
            place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: (码, 原来的文字)。异常: PlanValidationError为去掉首尾空格（或按数值比）后几个码是同一段文字，不知道写哪一个。
        """
        if len(found) > 1:
            owner = 'the choices of its signals entry give' if column.bits else 'the value table of the signal gives'
            raise self.fail(f'{place(index)}: {owner} "{cell}" to several codes (' + ', '.join(str(code) for code, _ in found) + ')',
                            'write the physical value as a number')
        return found[0]

    def either(self, column: _Column, cell: str, code: int, label: str, index: int, place: 'Callable[[int], str]') -> str:
        """既能读成数、又是取值表文字的一格：两种读法的码相同才能写。

        参数: column (_Column): 这一列；cell (str): 格子的文字；code (int): 按文字读的码；label (str): 取值表里的文字，写法可以与格子不同（1.0与1）；
            index (int): 第几格；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。
        返回: 'number'或'text'（见_Column.reading）。异常: PlanValidationError为两种读法的码不同，说明里写出各是什么码。
        """
        kind, exact = column.reading(cell, code)
        if kind != 'differ':
            return kind
        shown = f'code {exact.numerator}' if exact.denominator == 1 else f'code {round(exact)} (the nearest)'
        # 配置里的points由写法区分数与文字，任何时候都能用；按位定位的列还可以换一段不像数的文字。
        advice = (f'give this code a text in choices that is not a number, or {KEEP_CODES}, or' if column.bits else
                  f'{KEEP_CODES} or values: physical; if the numbers are raw codes, write values: raw in this edit; if they are physical values,')
        text = 'as a text' if label.strip() == cell else f'as the text "{label}"'
        raise self.fail(f'{place(index)}: "{cell}" can be read two ways: as a number it is {shown}, {text} from '
                        f'{"choices" if column.bits else "the value table"} it is code {code}',
                        f'{advice} write these points in the config, where {cell} is the number and "{label}" in quotes is the text')

    def points(self, column: _Column, item: dict, path: str, dated: bool, bases: dict) -> ValuePoints:
        """一列读完以后合成取值表。

        参数: column (_Column): 读完的一列；item (dict): 这一条改写；path (str): 它在配置里的位置；dated (bool): 有没有time列；
            bases (dict): 第几个文件（从0起）→read得到的起点，有time列时用。
        返回: ValuePoints。
        异常: PlanValidationError为时刻倒退、同一时刻多于两行，或repeat、period与这一列的时间跨度不合。
        """
        digits = max((part[2] for part in column.parts), default=0)
        times, numbers, order = [], [], 0
        filled = [index for index, (_, count) in enumerate(column.files) if count]
        remaining = [column.files[index][1] for index in filled]
        for stamps, mantissas, own, _, _ in column.parts:
            # 这一段属于哪个文件：按各文件的行数往下数；有time列时换成日期时间。
            while not remaining[order]:
                order += 1
            remaining[order] -= stamps.size
            times.append(stamps + bases[filled[order]] if dated else stamps)
            scale = 10**(digits - own)
            numbers.append(mantissas * scale if mantissas.dtype != object and _largest(mantissas) * scale < _INT64 else mantissas.astype(object) * scale)
        where = self.where
        info = TableColumn(column.header, tuple((name, count) for name, count in column.files))
        join = lambda arrays, kind: np.concatenate(arrays) if arrays else np.zeros(0, dtype=kind)
        result = self.empty('previous' if column.labels else self.options['connect'])
        result = replace(result, where=where, times=join(times, np.int64), numbers=join(numbers, np.int64), digits=digits,
                         blank=join([part[3] for part in column.parts], bool), marks=join([part[4] for part in column.parts], np.int64), labels=tuple(column.labels),
                         dated=dated, column=info, held=bool(column.labels) and self.options['connect'] != 'previous', strings=column.strings)
        self.check_order(result)
        span = int(result.times[-1]) - int(result.times[0]) if result.times.size else None
        try:
            repeat, period_ns = read_repeat(item, path, span)
        except PlanValidationError as error:
            raise PlanValidationError(error.path, f'column {column.header}: {error.message}', error.code, hint=error.hint) from error
        return replace(result, repeat=repeat, period_ns=period_ns)

    def check_order(self, points: ValuePoints) -> None:
        """核对一列的时刻不倒退、同一时刻最多两行。参数: points (ValuePoints): 这一列。返回: None。异常: PlanValidationError为不符合（写出文件、行、列）。"""
        times = points.times
        back = np.flatnonzero(times[1:] < times[:-1])
        if back.size:
            index = int(back[0]) + 1
            raise points.error(index, f'the time {_time_text(int(times[index]), points.dated)} is earlier than the row before it '
                               f'({_time_text(int(times[index - 1]), points.dated)})', 'write the rows in time order; list several files in time order too')
        same = np.flatnonzero((times[2:] == times[1:-1]) & (times[1:-1] == times[:-2]))
        if same.size:
            index = int(same[0]) + 2
            raise points.error(index, f'this is the third row with the time {_time_text(int(times[index]), points.dated)}; one time can have at most two rows '
                               '(the value jumps there, and the second one counts from that time on)')

    def empty(self, connect: str) -> ValuePoints:
        """一张没有点的取值表，带着这条改写的选项。参数: connect (str): 点之间怎么连。返回: ValuePoints。异常: 无。"""
        nothing = np.zeros(0, dtype=np.int64)
        return ValuePoints(self.where, nothing, nothing, 0, np.zeros(0, dtype=bool), nothing, (), connect, self.options['outside'], self.options['overflow'], False,
                           self.options['origin'])


def _decimals(cells: list) -> tuple:
    """把一组十进制文字精确换成整数与统一的小数位数。

    参数: cells (list): 各格的文字，都不空。
    返回: (数乘以10的digits次方，int64，放不进时为Python整数; digits; 第一个看不懂的格的下标，都看得懂时为None——这时前两项没有意义)。
    异常: 无。
    做法: 只含数字、小数点、负号的一批先换成双精度，再乘10的digits次方取整：结果小于2的51次方时，两步舍入合起来不到半个单位，取整一定
        得到写的那个数。带指数的、位数太多的逐个按十进制文字换算。
    """
    digits = max((len(cell) - 1 - cell.find('.') for cell in cells if '.' in cell), default=0)
    if digits <= 15 and set(''.join(cells)) <= _PLAIN:
        try:
            scaled = np.rint(np.array([float(cell) for cell in cells], dtype=np.float64) * 10.0**digits)
        except ValueError:
            scaled = None  # 有写错的格，例如“1-2”，下面逐个找出来。
        if scaled is not None and np.abs(scaled).max() < 2.0**51:
            return scaled.astype(np.int64), digits, None
    numbers = []
    for index, cell in enumerate(cells):
        if not _NUMBER.fullmatch(cell):
            return np.zeros(0, dtype=np.int64), 0, index
        numbers.append(Decimal(cell))
    # 指数太大的数换成整数会占很多内存，按看不懂处理（信号的值不会这么大或这么小）。
    wild = next((index for index, number in enumerate(numbers) if number and abs(number.adjusted()) > 400), None)
    if wild is not None:
        return np.zeros(0, dtype=np.int64), 0, wild
    digits = max(max((-number.as_tuple().exponent for number in numbers), default=0), 0)
    whole = [int(Fraction(number) * 10**digits) for number in numbers]
    return np.array(whole, dtype=np.int64 if max(map(abs, whole), default=0) < _INT64 else object), digits, None


def _paths(value: object, base: Path, where: str) -> list:
    """核对table：一个路径或路径的列表。

    参数: value (object): 配置里table的值；base (Path): 相对路径的基准目录；where (str): table在配置里的位置。
    返回: Path列表。异常: PlanValidationError为不是文字或非空列表、同一个文件写了两次。
    """
    if type(value) is str:
        return [absolute_path(value, base, where)]
    if type(value) not in (list, tuple) or not value:
        raise PlanValidationError(where, 'must be the path of a table file, or a list of paths')
    result = [absolute_path(item, base, f'{where}[{index}]') for index, item in enumerate(value)]
    for index, path in enumerate(result):
        if path in result[:index]:
            raise PlanValidationError(f'{where}[{index}]', f'{path.name} is listed twice')
    return result


def _wanted(value: object, available: list, where: str) -> 'set | None':
    """核对columns：要取的数值列表头都在表里。

    参数: value (object): 配置里columns的值，没写时为None；available (list): 各文件里的全部数值列表头；where (str): columns在配置里的位置。
    返回: 表头的集合；没写时为None（取全部）。异常: PlanValidationError为不是非空的文字列表、写了两次，或表里没有（列出表里有的）。
    """
    if value is None:
        return None
    if type(value) not in (list, tuple) or not value:
        raise PlanValidationError(where, 'must be a list of value column headers, for example [PackVoltage(1,BMS_Status,vehicle.dbc)]')
    result = set()
    for index, item in enumerate(value):
        text = text_at(item, f'{where}[{index}]').strip()
        if text in result:
            raise PlanValidationError(f'{where}[{index}]', f'{text} is listed twice')
        if text not in available:
            raise PlanValidationError(f'{where}[{index}]', f'{text} is not a value column of the table', hint='its value columns are ' + _listed(available))
        result.add(text)
    return result


def _declared(value: object, dbcs: 'DbcChannels', where: str) -> dict:
    """核对signals：按位定位的列的位置，写法与解码导出配置的signals相同，另可写choices（各码的文字，CAN-TOOLS-04/B2）。

    参数: value (object): 配置里signals的值，没写时为None；dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道；where (str): signals在配置里的位置。
    返回: 名字→_Declared，按写的先后；没写时为空。
    异常: PlanValidationError为不是非空列表、某项没有bits，或写法不对（见can_decode.bit_signal、frame_edit.with_choices）。
    """
    from ..can_decode import bit_signal
    from .frame_edit import with_choices
    if value is None:
        return {}
    if type(value) not in (list, tuple) or not value:
        raise PlanValidationError(where, 'must be a list of positions, for example [{name: coolant_temp, channel: 1, frame_id: 0x7E8, bits: {byte: 4}}]')
    result, names = {}, {}
    for index, item in enumerate(value):
        place = f'{where}[{index}]'
        if type(item) is not dict or 'bits' not in item:
            raise PlanValidationError(place, 'signals only gives the positions of bits columns, so bits is required; DBC signals are found by their column header')
        number = strings = problem = None
        try:
            choice = bit_signal(item, place, dict(names), dbcs, ('choices',))
            number, strings = (None, choice.field) if choice.field.targets[0].layout.is_bytes else (choice.field, None)
        except PlanValidationError as error:
            problem = error
        if 'choices' in item and problem is None:
            number, strings = with_choices(number or strings, item['choices'], place + '.choices'), None
        elif 'choices' not in item and strings is None:
            # 不超过8个字节的整字节位置，格子也可以写成字节串，这时不要byte_order；当作字节串也不行时，报当作数的错误。
            try:
                choice = bit_signal(item, place, dict(names), dbcs, ('choices',), as_bytes=True)
                strings = choice.field
            except PlanValidationError:
                pass
        if number is None and strings is None:
            raise problem
        names[choice.name.casefold()] = place
        result[choice.name] = _Declared(place, choice.name, number, strings, problem)
    return result


def _field_of(reader: _Reader, name: str, number: int, header: str, declared: dict, dbcs: 'DbcChannels', all_columns: bool) -> 'SignalField | _Declared':
    """由数值列的表头查出它改哪个信号。

    参数: reader (_Reader): 用它报错；name (str): 文件名；number (int): 第几列（从1起）；header (str): 表头；declared (dict): 按位定位的列的声明；
        dbcs (DbcChannels): 各通道的DBC；all_columns (bool): 是不是没写columns、取全部列（认不出表头时的改法不同）。
    返回: DBC信号为SignalField，只有一种帧；按位定位的列为signals里的那一项。
    异常: PlanValidationError为认不出表头、按位定位的列没有声明或与声明不符、通道没配DBC、DBC文件名不符、报文或信号不在DBC里、是多路选择信号。
    """
    from ..legacy.records import normalize_frame_id
    skip = 'to skip this column, list the ones to use in columns'
    place = f'{name}: column {number} ({header or "no header"})'
    found = _HEADER.fullmatch(header)
    if found is None:
        raise reader.fail(f'{place} is not a header such as PackVoltage(1,BMS_Status,vehicle.dbc) or coolant_temp(1,0x7E8,bits)',
                          skip if all_columns else 'correct the header')
    signal, channel, message, file = found[1].strip(), int(found[2]), found[3].strip(), found[4].strip()
    if file == 'bits':
        try:
            frame_id = normalize_frame_id(message)
        except (TypeError, ValueError) as error:
            raise reader.fail(f'{place}: {message} is not a frame ID ({error})') from error
        choice = declared.get(signal)
        if choice is None:
            raise reader.fail(f'{place} is a bits column, but signals has no entry named {signal} that says where it is',
                              f'add signals: [{{name: {signal}, channel: {channel}, frame_id: {message}, bits: ...}}] to this edit, or {skip}')
        target = choice.field.targets[0]
        if (target.channel, target.frame_id) != (channel, frame_id):
            raise reader.fail(f'{place} says channel {channel} and frame ID {frame_id_text(frame_id)}, but {choice.where} says channel {target.channel} '
                              f'and {frame_id_text(target.frame_id)}', 'correct the header or the signals entry')
        return choice
    dbc = dbcs.get(channel)
    if dbc is None:
        raise reader.fail(f'{place} is on channel {channel}, which has no DBC in {dbcs.where}', f'add "{channel}": {file} to dbc_by_channel, or {skip}')
    if dbc.path.name.casefold() != file.casefold():
        raise reader.fail(f'{place} was made with {file}, but channel {channel} uses {dbc.path.name}', 'use the table that belongs to this DBC, or correct dbc_by_channel')
    messages = [item for item in dbc.database.messages if item.name == message]
    if not messages:
        raise reader.fail(f'{place}: {dbc.path.name} has no message {message}', 'its messages are ' + _listed([item.name for item in dbc.database.messages]))
    names = [item.name for item in messages[0].signals]
    if signal not in names:
        raise reader.fail(f'{place}: message {message} in {dbc.path.name} has no signal {signal}', 'its signals are ' + _listed(names))
    # 同一报文ID有几份定义时，只留表头写的这个报文名对应的那一份。
    found_field = resolve_signal_field({'channel': channel, 'frame_id': messages[0].frame_id, 'signal': signal, 'is_extended': bool(messages[0].is_extended_frame)},
                                       dbcs, reader.where)
    targets = tuple(target for target in found_field.targets if target.message == message)
    if targets[0].layout.is_multiplexer:
        raise reader.fail(f'{place} is the multiplexer of {message}: it decides which signals a frame carries, so it cannot be edited', skip)
    return SignalField(reader.where, targets)


def read_table_edits(item: dict, path: str, ranges: tuple, dbcs: 'DbcChannels', base: Path, budget: 'ResourceBudget', when: 'tuple | None' = None) -> list:
    """把一条写了table的改写读成几条改写，取用的每一列一条。

    参数:
        item (dict): 这一条改写（键已核对过，没有field、value、raw、points）。
        path (str): 它在配置里的位置，例如'$.outputs.can_frames.edits[0]'。
        ranges (tuple): 它的时间段（can_convert_ranges.RangeRequest），对各列都生效。
        dbcs (DbcChannels): 各通道的DBC。
        base (Path): 相对路径的基准目录（配置文件所在的目录）。
        budget (ResourceBudget): 读出的点计入它的内存额度。
        when (tuple | None): 分析配置里的条件（见EditRequest.when），对各列都生效；没写时为None。
    返回: EditRequest列表，按列在表里第一次出现的先后。
    异常: PlanValidationError为选项、文件、表头、某一格写法不对，写了values: physical而用到的列带raw标记，或点的值越界（见frame_edit_points.encode_points），说明里写出文件、行、列与改法。
    """
    from .frame_edit import EditRequest
    from .frame_edit_apply import check_numbers, read_apply
    where, apply, codes = path + '.table', read_apply(item, path), read_values(item, path)
    options = read_options(item, path)
    paths = _paths(item['table'], base, where)
    reader = _Reader(where, options, budget)
    headers = [reader.header(file) for file in paths]
    # 先由表头定下取用的列与它们的信号：几个文件的表头可以不同（解码导出按信号分组时就是这样），取它们的并集。
    available = list(dict.fromkeys(cell for cells in headers for cell in cells if cell not in ('', 'seconds', 'time')))
    wanted = _wanted(item.get('columns'), available, path + '.columns')
    declared = _declared(item.get('signals'), dbcs, path + '.signals')
    groups = [reader.groups(file.name, cells, wanted) for file, cells in zip(paths, headers)]
    for file, found in zip(paths, groups):
        for header, _, _, index in found:
            if header not in reader.columns:
                reader.columns[header] = _Column(header, _field_of(reader, file.name, index + 1, header, declared, dbcs, wanted is None), apply, codes)
    marked = next((header for header, column in reader.columns.items() if column.marked), None)
    if marked is not None and item.get('values') == 'physical':
        raise PlanValidationError(path + '.values', f'values is physical, but column {marked} was exported as raw codes: its header ends in raw',
                                  hint='delete values; the header of each column says whether it holds raw codes')
    if not reader.columns:
        raise reader.fail('the table has no value columns', 'a table has groups of columns: seconds, optionally time, then a value column')
    used = {column.field.where for column in reader.columns.values()}
    unused = next((choice for choice in declared.values() if choice.field.where not in used), None)
    if unused is not None:
        target = unused.field.targets[0]
        raise PlanValidationError(unused.where, f'no used column of the table belongs to {unused.name}; its header would be '
                                  f'{unused.name}({target.channel},{frame_id_text(target.frame_id)},bits), with ,raw after bits when it holds raw codes', hint='correct the name, the channel or the frame ID, or delete this entry')
    # 有time列时要么各文件都有、要么都没有，否则同一列里前后两段的时刻口径不同。
    dated = {time is not None for found in groups for _, _, time, _ in found}
    if len(dated) > 1:
        raise reader.fail('some of the files have time columns and others do not', 'use files that all have time columns, or delete the time columns')
    dated = dated == {True}
    if dated and options['origin'] != 'file':
        what = 'time range' if options['origin'] == 'range' else 'activity'
        raise reader.fail(f"the table has time columns (dates and times), but origin: {options['origin']} counts from the start of each {what}",
                          f'delete the time columns and write seconds after the start of the {what.split()[-1]}, or leave origin out')
    # 再逐个文件读各列的行；没有这一列的文件记0行，行号才对得上。
    bases, sizes = {}, []
    for number, (file, cells, found) in enumerate(zip(paths, headers, groups)):
        present = {header for header, *_ in found}
        for header, column in reader.columns.items():
            if header not in present:
                column.files.append([file.name, 0])
        bases[number] = reader.read(file, found, len(cells)) if found else None
        sizes.append((file.name, max((reader.columns[header].files[-1][1] for header in present), default=0)))
    table = EditTable(where, tuple(sizes))
    result = []
    for column in reader.columns.values():
        points = reader.points(column, item, path, dated, bases)
        column.parts.clear()
        target = column.field.targets[0]
        check_numbers(apply, target.layout, None, points, path)
        encoded = (encode_points(target.layout, points, path, target.message, apply),)
        result.append(EditRequest(path, column.field, None, None, ranges, encoded, when, points, table, apply=apply))
    return result
