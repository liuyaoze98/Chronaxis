"""规则条件里引用时间（TIME-COND-01/A1）：编译time、elapsed、time_of_day与常量的比较。

写法: 只在规则的条件字段里，三个名字与常量用<、<=、>、>=比较，可以连写（a <= time < b展开成“且”），
    再与信号条件用and、or、not组合：
    - time与引号里的文字比较：带日期的日期时间（2026-07-03 15:59:20）、“文件名@秒数”（CS_3.blf@300）、
      只有一个输入文件时的秒数；原始报文CSV按它时间列的写法（数字时间戳、时刻、ISO日期时间）。写法与can convert --range相同。
    - elapsed与秒数比较（不加引号），别的单位写quantity(数, "单位")，例如quantity(10, "min")。
    - time_of_day与引号里的"时:分"或"时:分:秒"比较，可带小数，写了am/pm按12小时制。
编译: 每个比较编成operator为time_compare的布尔节点，value是TimeComparison（种类、比较符、常量）；节点单位1、
    始终已知、不依赖任何信号。时间名一律放在比较符左边：常量写在左边时把比较符反过来（"a" <= time即time >= "a"）。
检查: 本模块只核对常量自身的写法——类型、日期时间与时刻的格式和范围、秒数与纳秒位数。常量与来源的关系（文件名是否属于
    来源、来源有没有日期、原始报文CSV的时间列写法）由planning.time_conditions按规则的time_source核对；
    具体的分析时间打开文件时才换算（execution.time_cuts）。
约束: 不读文件，不用eval；不放宽表达式白名单——三个名字除了作比较的一侧，写在别处（运算、函数参数、与信号比较）一律报错。
    日期时间与时刻的解析复用can_convert_ranges，报错文字与--range一致；该模块在函数内延迟导入，避免与计划层循环导入。
"""

import ast
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from math import isfinite

from .types import SignalDType

TIME_NAMES = frozenset({'time', 'elapsed', 'time_of_day'})  # 三个表示时间的保留名。
SYMBOLS = {'lt': '<', 'le': '<=', 'gt': '>', 'ge': '>='}  # 比较符的内部名到写法；时间比较只收这四种。
_EXAMPLES = {'time': 'time >= "2026-07-03 15:59:20"', 'elapsed': 'elapsed >= 600',
             'time_of_day': '"08:00" <= time_of_day < "09:30"'}  # 报错时给出的正确写法。
_RANGES = {'time': '"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"', 'elapsed': '5 <= elapsed < 6',
           'time_of_day': '"08:00" <= time_of_day < "08:01"'}  # 不能写==、!=时建议的“一段”写法。
_FIELDS = 'condition, enter_condition, exit_condition, start_condition, end_condition, from_condition, to_condition'  # 允许写时间的条件字段。
_INT64_MAX = 2**63 - 1  # 纳秒时间轴的上限。


@dataclass(frozen=True)
class TimeComparison:
    """一个时间比较：时间名在左边，与一个常量比较。

    kind为'time'、'elapsed'或'time_of_day'；operator为'lt'、'le'、'gt'或'ge'；text为常量文字；
    form为常量的写法；value_ns为能在检查配置时算出的纳秒数（time要打开文件后才换算，为None）。
    不变量: 只由compile_time_compare构造；实例不可变，可作字典键，相同写法的比较相等。
    """

    kind: str  # 'time'、'elapsed'或'time_of_day'。
    operator: str  # 'lt'、'le'、'gt'或'ge'；时间名在比较符左边。
    text: str  # 常量：time与time_of_day为引号里的文字（去掉首尾空白）；elapsed为换算成秒的十进制文字。
    form: str  # time为'datetime'、'stamp'（文件名@秒数）、'seconds'（只写数字）或'clock'（只写时刻）；elapsed为'seconds'；time_of_day为'clock'。
    value_ns: int | None = None  # elapsed为纳秒；time_of_day为当天零点起的纳秒；time为None。

    def __post_init__(self) -> None:
        """核对种类、比较符与写法相互一致。

        参数: 无（读取各字段）。返回: None。
        异常: ValueError为种类、比较符或写法不在允许的范围，或elapsed、time_of_day缺纳秒数。
        """
        forms = {'time': ('datetime', 'stamp', 'seconds', 'clock'), 'elapsed': ('seconds',), 'time_of_day': ('clock',)}
        if self.kind not in forms or self.operator not in SYMBOLS or self.form not in forms[self.kind]:
            raise ValueError('a time comparison needs time, elapsed or time_of_day, one of < <= > >=, and a matching constant form')
        # elapsed与time_of_day的常量在检查配置时就能换成纳秒；time要按文件换算，不在这里保存猜测的数。
        if (self.value_ns is None) != (self.kind == 'time') or type(self.text) is not str or not self.text:
            raise ValueError('elapsed and time_of_day keep their constant in nanoseconds; time keeps only its text')

    @property
    def symbol(self) -> str:
        """比较符的写法。参数: 无。返回: '<'、'<='、'>'或'>='。异常: 无。"""
        return SYMBOLS[self.operator]

    def describe(self) -> str:
        """写成一句英文，用于validate、explain与报错。

        参数: 无。返回: 例如'time >= 2026-07-03 15:59:20 (recorded local time)'。异常: 无。
        """
        head = f'{self.kind} {self.symbol} '
        if self.kind == 'elapsed':
            return head + self.text + ' s (time since the recording started)'
        if self.kind == 'time_of_day':
            return head + self.text + ' (recorded local time of day, every day)'
        if self.form == 'stamp':
            name, _, seconds = self.text.rpartition('@')
            return head + self.text + f' ({seconds.strip()} s into {name.strip()})'
        if self.form == 'seconds':
            return head + self.text + ' (seconds stored in the frames, or a timestamp as written in a raw frame CSV)'
        if self.form == 'clock':
            return head + self.text + ' (recorded time of day of a raw frame CSV)'
        # 常量写了时区（绝对时间的信号表与内存来源，B4）：按所写时区，不是“当地时间”。
        if self.text.rstrip().endswith('Z') or (len(self.text.rstrip()) > 6 and self.text.rstrip()[-6] in '+-'
                                                and self.text.rstrip()[-3] == ':'):
            return head + self.text + ' (recorded time, in the time zone written)'
        return head + self.text + ' (recorded local time)'


def is_time_name(node: ast.AST) -> bool:
    """判断AST节点是不是三个时间名之一。参数: node (ast.AST): 表达式里的一个节点。返回: bool。异常: 无。"""
    return isinstance(node, ast.Name) and node.id in TIME_NAMES


def misuse_message(name: str, allowed: bool) -> str:
    """时间名写在不能写的地方时的报错文字。

    参数: name (str): 时间名；allowed (bool): 当前位置是不是规则条件（是时说明只能与常量比较，否时说明只能写在规则条件里）。
    返回: 英文报错文字（含改法）。异常: 无。
    """
    if not allowed:
        return (f'{name} can only be used in rule conditions ({_FIELDS}); derived items, calculations and per-message formulas '
                f'cannot use it; write the time comparison in the rule condition, for example {_EXAMPLES[name]}')
    return (f'{name} can only be compared with a constant using <, <=, > or >=, for example {_EXAMPLES[name]}; '
            'it cannot be calculated with, compared with a signal or passed to a function')


def compile_time_compare(compiler: '_SyntaxCompiler', node: ast.Compare) -> 'ExprNode':
    """编译含时间名的比较（可连写）。

    参数: compiler (_SyntaxCompiler): 当前表达式编译器（用它报错并编译不含时间名的比较对）；
        node (ast.Compare): 至少一个操作数是时间名的比较。
    返回: 一个time_compare节点；连写时为各对比较的“且”（含时间名的对是time_compare，其余对按普通比较编译）。
    异常: ValueError（经compiler._error定位）为比较符不是< <= > >=、两个时间名互相比较、常量类型或写法不对。
    """
    from .expression import CMP, REVERSE_CMP, _node
    if any(type(operator) not in CMP for operator in node.ops):
        compiler._error(node, 'unsupported comparison')
    operands = (node.left, *node.comparators)
    # 不含时间名的操作数只在被普通比较用到时编译一次，与原链式比较的做法相同。
    compiled = {}

    def operand(index: int) -> 'ExprNode':
        """按需编译第index个操作数。参数: index (int): 操作数序号。返回: ExprNode。异常: 编译错误原样传出。"""
        if index not in compiled:
            compiled[index] = compiler.visit(operands[index])
        return compiled[index]

    parts = []
    for index, operator_node in enumerate(node.ops):
        left, right = operands[index], operands[index + 1]
        operator = CMP[type(operator_node)]
        if not (is_time_name(left) or is_time_name(right)):
            # 连写里不含时间名的一对（如x < 5 < elapsed里的x < 5）按普通比较检查类型与单位。
            parts.append(compiler._binary(operator, operand(index), operand(index + 1), node))
            continue
        if is_time_name(left) and is_time_name(right):
            compiler._error(node, f'{left.id} and {right.id} cannot be compared with each other; compare each with a constant, '
                                  f'for example {_EXAMPLES[left.id]}')
        name, constant = (left, right) if is_time_name(left) else (right, left)
        if operator in ('eq', 'ne'):
            # 时间连续地走，“恰好等于某一刻”只在一个点上成立，改写成一段。
            compiler._error(node, f'{name.id} cannot be compared with == or !=: time runs continuously, so it equals one moment only at a single point; '
                                  f'write a range instead, for example {_RANGES[name.id]}')
        # 时间名放到左边：常量在左时比较方向反过来。
        if name is right:
            operator = REVERSE_CMP[operator]
        parts.append(_time_node(compiler, name.id, operator, constant, node))
    return parts[0] if len(parts) == 1 else _node('and', SignalDType.BOOL, '1', tuple(parts))


def _time_node(compiler: '_SyntaxCompiler', kind: str, operator: str, constant: ast.AST, node: ast.Compare) -> 'ExprNode':
    """核对一个常量并生成time_compare节点。

    参数: compiler (_SyntaxCompiler): 当前编译器（报错用）；kind (str): 时间名；operator (str): 时间名在左时的比较符；
        constant (ast.AST): 比较另一侧的语法节点；node (ast.Compare): 所在比较（报错位置）。
    返回: ExprNode（operator='time_compare'，BOOL，单位1，没有信号依赖）。
    异常: ValueError（经compiler._error定位）为另一侧不是常量、常量类型或写法不对。
    """
    from .expression import ExprNode
    if kind == 'elapsed':
        text, value, form = *_elapsed_constant(compiler, constant, node), 'seconds'
    elif kind == 'time_of_day':
        text = _text_constant(compiler, kind, constant, node)
        value, form = _clock_constant(compiler, text, node), 'clock'
    else:
        text = _text_constant(compiler, kind, constant, node)
        value, form = None, _time_form(compiler, text, node)
    comparison = TimeComparison(kind, operator, text, form, value)
    # 始终已知、不依赖信号：aliases为空；constant=False，不让任何常量折叠或常量上下文把它当成普通字面量。
    return ExprNode('time_compare', SignalDType.BOOL, '1', 'verified', value=comparison)


def _not_constant(compiler: '_SyntaxCompiler', kind: str, constant: ast.AST, node: ast.Compare) -> None:
    """另一侧不是常量时报错。

    参数: compiler (_SyntaxCompiler): 当前编译器；kind (str): 时间名；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。
    返回: 不返回。异常: ValueError（经compiler._error定位）。
    """
    what = (f'the signal {constant.id}' if isinstance(constant, ast.Name) and constant.id in compiler.signals else
            f'the name {constant.id}' if isinstance(constant, ast.Name) else 'a calculation')
    compiler._error(node, f'{kind} can only be compared with a constant, not with {what}, for example {_EXAMPLES[kind]}; '
                          'comparing times with signals or with each other is not supported')


def _text_constant(compiler: '_SyntaxCompiler', kind: str, constant: ast.AST, node: ast.Compare) -> str:
    """取time或time_of_day另一侧的引号文字。

    参数: compiler (_SyntaxCompiler): 当前编译器；kind (str): 'time'或'time_of_day'；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。
    返回: 去掉首尾空白的文字。
    异常: ValueError（经compiler._error定位）为不是文字（数字、布尔、名字或运算）或文字为空。
    """
    if isinstance(constant, ast.Constant) and type(constant.value) is str:
        if not constant.value.strip():
            compiler._error(node, f'the {kind} constant is empty text; for example {_EXAMPLES[kind]}')
        return constant.value.strip()
    if _number_literal(constant) is not None or isinstance(constant, ast.Constant):
        if kind == 'time':
            compiler._error(node, 'time is compared with text in quotes: a date and time such as time >= "2026-07-03 15:59:20", '
                                  'or "FILE@SECONDS" such as time < "CS_3.blf@300"; for a raw frame CSV with numeric timestamps write '
                                  'the timestamp in quotes; to count seconds from the start of the recording use elapsed')
        compiler._error(node, 'time_of_day is compared with a time of day in quotes, "HH:MM" or "HH:MM:SS", for example '
                              + _EXAMPLES['time_of_day'])
    _not_constant(compiler, kind, constant, node)


def _number_literal(constant: ast.AST) -> 'int | float | None':
    """取数字字面量（可带正负号）；不是时为None。参数: constant (ast.AST): 语法节点。返回: int、float或None。异常: 无。"""
    sign = 1
    if isinstance(constant, ast.UnaryOp) and isinstance(constant.op, (ast.USub, ast.UAdd)):
        sign = -1 if isinstance(constant.op, ast.USub) else 1
        constant = constant.operand
    if isinstance(constant, ast.Constant) and type(constant.value) in (int, float):
        return sign * constant.value
    return None


def _elapsed_constant(compiler: '_SyntaxCompiler', constant: ast.AST, node: ast.Compare) -> tuple:
    """把elapsed另一侧的秒数或quantity(数, "时间单位")换成纳秒。

    参数: compiler (_SyntaxCompiler): 当前编译器；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。
    返回: (秒数的十进制文字, 纳秒int)。
    异常: ValueError（经compiler._error定位）为文字、名字或运算，quantity写法不对或单位不是时间，
        不是有限数，超过纳秒精度，或超出纳秒时间轴的范围。
    """
    from . import unit_registry as units
    value, factor, written = _number_literal(constant), Fraction(1), None
    if (value is None and isinstance(constant, ast.Call) and isinstance(constant.func, ast.Name)
            and constant.func.id == 'quantity'):
        # quantity(数, "单位")：只接受数字字面量与已登记的时间单位。
        if len(constant.args) != 2 or constant.keywords or not (isinstance(constant.args[1], ast.Constant)
                                                                 and type(constant.args[1].value) is str):
            compiler._error(node, 'write quantity with a number and a unit in quotes, for example elapsed < quantity(10, "min")')
        value, written = _number_literal(constant.args[0]), constant.args[1].value
        unit = units.resolve_unit(written)
        if value is None:
            compiler._error(node, 'the quantity value compared with elapsed must be a number, for example quantity(10, "min")')
        if unit is None:
            compiler._error(node, f'quantity needs a registered unit; "{written}" is not one; use "s", "ms", "min" or "h"')
        try:
            scale, offset = units.conversion(unit, units.resolve_unit('s'))
        except (TypeError, ValueError):
            scale = None
        if scale is None or scale.pi_power or offset:
            compiler._error(node, f'elapsed is a time, so quantity must use a time unit such as "s", "ms", "min" or "h", not "{written}"')
        factor = scale.factor
    if value is None:
        if isinstance(constant, ast.Constant):
            compiler._error(node, 'elapsed is compared with a number of seconds without quotes, for example elapsed >= 600, '
                                  'or with quantity(10, "min") for another unit')
        _not_constant(compiler, 'elapsed', constant, node)
    if type(value) is float and not isfinite(value):
        compiler._error(node, 'the elapsed constant must be a finite number')
    try:
        # 浮点按其最短十进制写法换算（0.25就是0.25），不经二进制舍入。
        seconds = Fraction(Decimal(repr(value))) * factor
    except InvalidOperation:
        compiler._error(node, 'the elapsed constant must be a finite number')
    nanoseconds = seconds * 10**9
    if nanoseconds.denominator != 1:
        compiler._error(node, 'elapsed is counted in whole nanoseconds; this constant has more than 9 decimal places of a second')
    if abs(nanoseconds.numerator) > _INT64_MAX:
        compiler._error(node, 'the elapsed constant is too large for the nanosecond time line')
    text = format(Decimal(nanoseconds.numerator).scaleb(-9).normalize(), 'f')
    return text, nanoseconds.numerator


def _clock_constant(compiler: '_SyntaxCompiler', text: str, node: ast.Compare) -> int:
    """把time_of_day的时刻文字换成当天零点起的纳秒（与--range的时刻写法相同）。

    参数: compiler (_SyntaxCompiler): 当前编译器；text (str): 时刻文字；node (ast.Compare): 报错位置。
    返回: 纳秒int（0至一天之内）。
    异常: ValueError（经compiler._error定位）为写了日期、不是时刻写法、或时分秒越界。
    """
    from ..can_convert_ranges import _date_time, _time_of_day
    from ..planning.checks import PlanValidationError
    try:
        value = _time_of_day(text, '')
        if value is None and _date_time(text, '') is not None:
            compiler._error(node, f'time_of_day is a time of day without a date; write "15:59:13", not "{text}"; '
                                  'to compare a date and time use time')
    except PlanValidationError as error:
        compiler._error(node, error.message)
    if value is None:
        compiler._error(node, f'cannot read the time of day "{text}"; write "HH:MM" or "HH:MM:SS", for example "08:00" or "15:59:13.5" '
                              '(24-hour; with am/pm it is 12-hour)')
    return value


def _time_form(compiler: '_SyntaxCompiler', text: str, node: ast.Compare) -> str:
    """判断time常量的写法，并核对写法自身（与--range相同的格式与报错）。

    参数: compiler (_SyntaxCompiler): 当前编译器；text (str): 常量文字；node (ast.Compare): 报错位置。
    返回: 'stamp'（文件名@秒数）、'seconds'（只写数字）、'datetime'（日期时间）或'clock'（只有时刻）。
    异常: ValueError（经compiler._error定位）为文件名为空、秒数不是数字或超过9位小数、日期不存在、时刻越界或看不懂。
    """
    from ..can_convert_ranges import _NUMBER, _date_time, _decimal, _time_of_day
    from ..planning.checks import PlanValidationError
    try:
        name, sign, seconds = text.rpartition('@')
        if sign:
            if not name.strip():
                compiler._error(node, f'write the file name before @, for example "CS_3.blf@300", not "{text}"')
            _decimal(seconds, '')
            return 'stamp'
        if _NUMBER.match(text):
            return 'seconds'
        if _date_time(text, '') is not None:
            return 'datetime'
        if _time_of_day(text, '') is not None:
            return 'clock'
    except PlanValidationError as error:
        compiler._error(node, error.message)
    compiler._error(node, f'cannot read the time "{text}"; write a date and time such as "2026-07-03 15:59:20.5", '
                          'or "FILE@SECONDS" such as "CS_3.blf@300"')


def time_comparisons(root: 'ExprNode') -> tuple:
    """按书写顺序列出表达式树里的全部时间比较。

    参数: root (ExprNode): 已编译的表达式根。返回: TimeComparison元组（同一写法出现几次就列几次）。异常: 无。
    """
    found, pending = [], [root]
    while pending:
        node = pending.pop()
        if node.operator == 'time_compare':
            found.append(node.value)
        else:
            # 倒序压栈，出栈时仍按从左到右的顺序。
            pending.extend(reversed(node.args))
    return tuple(found)


def misplaced_time_comparison(root: 'ExprNode') -> bool:
    """时间比较是否出现在and、or、not以外的位置（例如where的条件、与布尔值的==比较）。

    参数: root (ExprNode): 已编译的表达式根。返回: bool，True表示有位置不对的时间比较。异常: 无。
    做法: 从根往下走，只要经过一个不是and、or、not的节点，其下的时间比较就算位置不对；根本身可以就是时间比较。
    """
    pending = [(root, True)]
    while pending:
        node, logical = pending.pop()
        if node.operator == 'time_compare':
            if not logical:
                return True
            continue
        inner = logical and node.operator in ('and', 'or', 'not')
        pending.extend((child, inner) for child in node.args)
    return False


MISPLACED_MESSAGE = ('a time comparison can only be combined with signal conditions by and, or and not, for example '
                     'pack_current > 300 and time >= "2026-07-03 15:59:20"; it cannot be used inside where, an equality or another calculation')  # 时间比较位置不对时的报错。
