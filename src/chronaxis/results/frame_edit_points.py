"""改写报文的取值表（CAN-TOOLS-04/A1至A4，BL-23）：读配置里的points，按每一帧的时刻取值，换成原始码写进数据字节。

2026-12-21 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节，决定见Docs/Decisions/CAN-TOOLS-04.md第18至46项。

要解决的问题: 原来一条改写只能把信号写成一个定值；物理量随时间变化时，要按一张“时刻、值”的表给每一帧各算一个值。
输入: 一条改写的points及其选项（connect、outside、overflow、origin、repeat、period），信号的位版式（planning.frame_signals.SignalLayout），以及各帧的写出时刻、分析时间。
输出: 数据字节里只有这个信号所占的位变成当时的码；并累计表以外、空点之后、饱和的帧数，最大取整误差，实际写入值的范围，没用上的点数。
处理步骤:
    1. read_points核对写法，得到ValuePoints（时刻换成整数纳秒，值按十进制写法精确存成整数，见ValuePoints），不看DBC；
       取值文件（table）的每一列由results.frame_edit_table读成同样的ValuePoints，之后两者走同一条路；
    2. encode_points对每种帧的位版式各编一份PointsEdit：每个点换成原始码并核对范围，直线（_Lines）与平滑曲线（_Curves）要用的数也在这里备好；
    3. PointsEdit.apply_rows在写出时整批取值：二分查找每帧落在哪个点之后，保持的直接取那个点的码，两点之间的由_Lines或_Curves算出
       再取整，最后按位写进数据字节。
时刻的口径（方案第十五节第2小节）: 帧的时刻是写出时刻。表里写秒数或时长时，从这次写出的日期行算起（与解码导出的seconds相同，来源没有
    日期时从0算起）；写日期时间时直接与写出的日期时间比。origin为activity时（分析配置，第35小节）改为从包含这一帧的那次活动或片段的开始
    算起，两者都用分析里的时间。origin为range时（第10小节）改为从这条改写的每个时间段的开始算起：帧的写出时刻
    减它所在时间段的起点对应的写出时刻，两者都是精确的纳秒数。一帧在不在时间段里由调用方给的时间判断（与别的改写相同），报文文件工具给的是
    文件里记录的精确时刻，恰在起点的帧因此算在段里（BUG-RANGE-001）。
取值的规则（第4小节）: 表的范围是从第一个点到最后一个点，两端都含。范围以外outside为keep时不改，为hold时表前用第一个有值的点、
    表后用最后一个点。范围以内看时刻不晚于这一帧的最后一个点（同一时刻有两个点时取后一个）：是空点就不改；否则connect为previous时
    取它的值，为linear时与后面紧邻的有值的点连直线，为smooth时与后面紧邻的有值的点连平滑曲线。
重复（第10小节）: 写了repeat时，从第一个点的时刻起每period放一遍；一遍里过了最后一个点以后保持它的值，每一遍各自连接、不跨遍连。
    重复N遍时表的范围到第一个点＋N×period为止，恰好在末端的帧取最后一个点的值；forever没有表后。做法是把帧的时刻先换到第一遍里再查表。
平滑曲线（第7小节）: 空点与同一时刻的两个点把表分成几段，每段里三个点以上时用保形分段三次（Fritsch–Carlson，与SciPy的PchipInterpolator同一组
    公式），两个点时就是直线。曲线经过每个点，相邻两点之间的值不超出这两个点的值，所以越界的处理与直线相同。
取整（第3小节）: 时刻、值、系数、偏移都按十进制写法化成有理数，两点之间的值先精确算出原始码再取最近的整数，恰好半格取偶数。直线整批
    用整数计算（放得进int64时用int64，否则用Python整数）；平滑曲线先用浮点数整批算，离半格近得分不清的帧再按有理数重算。两种都与
    逐点用分数计算的结果逐帧相同，不受二进制小数误差影响。
越界: 码要落在DBC最小、最大值对应的码之间（DBC没写范围和位段只看位数），两点之间算出来的码也不能落在DBC取值表标为无效的码上；点本身
    写在无效的码上是允许的。overflow为error时，点越界在检查配置时报错，运行中算出的越界使整次写出失败；为clamp时取离算出的值
    最近的允许的码（一样近取较小的），计入clamped。
字节串（CAN-TOOLS-04/B3）: 位版式的is_bytes为True时，每个点是一串字节（ValuePoints.strings为True，文字放在labels里），原样放进帧里，只能保持；
    没有取整、范围与饱和，摘要里列出写入过的几个值。
IEEE浮点信号: 不取整，写最近的单精度或双精度浮点数；范围按DBC的最小、最大值与浮点数能表示的范围。
相加相乘（CAN-TOOLS-04/C2）: 写了apply: add或multiply时，表里的值先不换成码，取到以后以分数的形式（fractions）交给results.frame_edit_apply的
    Change，与帧里的原值合成新的码；找点、表以外、空点、重复的规则不变。
共用: 时刻换算（frame_moments）、越界处理（fit_codes、fit_floats、overflow_text）、放位（place_codes）、写入值的范围（WrittenValues）也供内置波形
    （results.frame_edit_wave）与相加相乘使用。
约束: origin的range只在转换配置里有，activity只在分析配置里有（由frame_edit.read_edits核对）；不读报文文件；不改不属于目标信号的任何一位。
"""

from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from math import ceil, floor, gcd, isfinite, lcm

import numpy as np

from ..planning.checks import PlanValidationError
from ..sources.bit_fields import BitFieldError, bytes_text, looks_like_bytes
from .frame_edit import MAX_BYTES, _check_editable, _code_range, _label_code, _selectors, _shown_name
from .frame_edit_codes import is_code_text

CONNECTS = ('previous', 'linear', 'smooth')  # connect可写的值，第一个是省略时的值。
OUTSIDES = ('keep', 'hold')  # outside可写的值，第一个是省略时的值。
OVERFLOWS = ('error', 'clamp')  # overflow可写的值，第一个是省略时的值。
ORIGINS = ('file', 'range', 'activity')  # origin可写的值，第一个是省略时的值；转换配置没有activity，分析配置没有range。
_BEGIN_WORDS = {'file': '', 'range': ' from the start of each time range', 'activity': ' from the start of each activity'}  # 说明里怎样写时刻从哪里算起。
_AFTER_WORDS = {'file': '', 'range': ' after the start of its time range', 'activity': ' after the start of its activity'}  # 报错里怎样写一帧的时刻。
FOREVER = 'forever'  # repeat写这个词时一直重复，否则写遍数。
_CONNECT_WORDS = {'previous': 'each value held until the next point', 'linear': 'straight lines between points',
                  'smooth': 'smooth curve through the points'}  # 说明里怎样写各种连接方式。
_POINT_BYTES = 80  # 一个点在内存里约占多少字节（时刻、值、码、误差与几个标志），计入内存额度用。
_CURVE_BYTES = 600  # 平滑曲线的一个点另外约占多少字节（每两点之间的系数是Python大整数）。
_INT64 = 1 << 63  # int64能表示的绝对值上限（不含）。
_DOUBT = 1e-12  # 平滑曲线的浮点结果离半格不到这个数乘以两点的码（见_Curves）时，按分不清处理，改用有理数重算。
_FLOATS = {32: (np.float32, np.uint32), 64: (np.float64, np.uint64)}  # 浮点信号的位数→(数组类型, 同样宽的整数类型)。
_TIME_HINT = 'write seconds as a number (2 or 0.25), a duration (2s, 500ms), or a date and time (2026-07-03 15:59:07)'  # 时刻写错时的改法。


@dataclass(frozen=True, eq=False)
class TableColumn:
    """取值文件里取用的一列（CAN-TOOLS-04/A4），报错与说明里写它在哪里。"""

    header: str  # 数值列的表头全文。
    files: tuple  # 这一列的行依次来自哪些文件：((文件名, 行数), ...)；数据从每个文件的第2行开始，第1行是表头。

    def place(self, index: int) -> str:
        """第index个点在哪个文件的第几行。参数: index (int): 点的下标（几个文件首尾相接，从0起）。
        返回: 英文，例如'vehicle_edit.csv, row 5, column PackVoltage(1,BMS_Status,accept.dbc)'。异常: 无。"""
        for name, count in self.files:
            if index < count:
                break
            index -= count
        return f'{name}, row {index + 2}, column {self.header}'


@dataclass(frozen=True, eq=False)
class ValuePoints:
    """一条改写的取值表，检查过写法，还没有换成原始码；来自配置里的points，或取值文件的一列。

    不变量: times不减，同一时刻最多两个点；各数组等长（n个点）；值里有文字时connect为previous。来自points时至少有一个点有值；
    来自取值文件时可以一个点也没有，或全是空点（这一列一帧也不改）。
    第i个点的值: blank[i]为True时是空点；marks[i]不小于0时是文字labels[marks[i]]；否则是物理值numbers[i]÷10的digits次方，恰好等于写的十进制数。
    """

    where: str  # points或table在配置里的位置，例如'$.outputs.can_frames.edits[0].points'。
    times: np.ndarray  # 各点的时刻，int64纳秒：dated为False时从秒数的起点算起，为True时是不带时区的当地日期时间（自1970-01-01零点）。
    numbers: np.ndarray  # 各点的数乘以10的digits次方，int64；放不进int64时为Python整数。空点与文字为0。
    digits: int  # numbers里的数有几位小数，全部点相同。
    blank: np.ndarray  # 是不是空点，bool。
    marks: np.ndarray  # 各点的文字是labels里的第几个，int64；不是文字的为-1。
    labels: tuple  # 用到的取值表文字（strings为True时是写成文字的字节串），各写一次。
    connect: str  # 点之间怎么连：'previous'保持到下一个点，'linear'相邻两点连直线，'smooth'平滑曲线（保形分段三次）。
    outside: str  # 表以外怎么办：'keep'不改，'hold'保持两端的值。
    overflow: str  # 越界怎么办：'error'报错，'clamp'取最近的允许的码。
    dated: bool  # True表示时刻写的是日期时间，False表示写的是秒数或时长。
    origin: str = 'file'  # 时刻从哪里算起：'file'这次写出的日期行，'range'这条改写的每个时间段的开始，'activity'每次活动或片段的开始。
    repeat: 'int | str | None' = None  # 放几遍：正整数，或'forever'一直重复；None为没写（只有一遍，到最后一个点为止）。
    period_ns: 'int | None' = None  # 一遍的时长（纳秒），不小于首末两点的跨度；没写repeat时为None。
    column: 'TableColumn | None' = None  # 来自取值文件的哪一列；来自配置里的points时为None。
    held: bool = False  # True表示配置写了linear或smooth，但这一列里有文字，所以改按保持（只有取值文件的列会这样）。
    strings: bool = False  # True表示写进一段字节（位版式的is_bytes），labels里是字节串，不是取值表文字（CAN-TOOLS-04/B3）。

    @property
    def numeric(self) -> bool:
        """有没有写成数的点。参数: 无。返回: bool。异常: 无。"""
        return bool((~self.blank & (self.marks < 0)).any())

    @property
    def ram_bytes(self) -> int:
        """换成码以后约占多少内存，计入内存额度用。参数: 无。返回: 字节数。异常: 无。"""
        return self.times.size * point_bytes(self.connect) + label_bytes(self.labels)

    def value_text(self, index: int) -> str:
        """第index个点写的数。参数: index (int): 点的下标，这个点要是数。返回: 例如'7000'、'400.05'。异常: 无。"""
        return _plain(Fraction(int(self.numbers[index]), 10**self.digits))

    def error(self, index: int, message: str, hint: 'str | None' = None) -> PlanValidationError:
        """第index个点有问题时的报错：来自points时位置写到这个点，来自取值文件时在说明前面写出文件、行与列。

        参数: index (int): 点的下标；message (str): 说明；hint (str | None): 改法。返回: PlanValidationError（由调用方抛出）。异常: 无。
        """
        if self.column is None:
            return PlanValidationError(f'{self.where}[{index}]', message, hint=hint)
        return PlanValidationError(self.where, f'{self.column.place(index)}: {message}', hint=hint)

    def text(self) -> str:
        """写一句取值来源的说明（摘要与转换记录用）。

        参数: 无。
        返回: 英文，例如'set from 2 points (1 s to 3 s, straight lines between points, frames outside the table unchanged)'；
            来自取值文件时为'set from 2 points of table column PackVoltage(1,BMS_Status,accept.dbc) (1 s to 3 s, ...)'。
        异常: 无。
        """
        count = int(self.times.size)
        head = f'set from {count} point{"" if count == 1 else "s"}' + (f' of table column {self.column.header}' if self.column is not None else '')
        if not count:
            return head + ' (the column is empty)'
        first, last = _time_text(int(self.times[0]), self.dated), _time_text(int(self.times[-1]), self.dated)
        begin = _BEGIN_WORDS[self.origin]
        parts = [(f'at {first}' if count == 1 else f'{first} to {last}') + begin,
                 _CONNECT_WORDS[self.connect] + ((' because the column has byte strings' if self.strings else ' because the column has texts') if self.held else ''),
                 'frames outside the table unchanged' if self.outside == 'keep' else 'first and last value held outside the table']
        if self.repeat is not None:
            times = 'repeated forever' if self.repeat == FOREVER else 'played once' if self.repeat == 1 else f'played {self.repeat} times'
            parts.insert(2, f'{times}, {_time_text(self.period_ns, False)} per pass')
        if self.overflow == 'clamp' and not self.strings:
            parts.append('values out of range clamped')
        return head + ' (' + ', '.join(parts) + ')'

    def moments(self, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray:
        """把各帧的时间换成表里的口径。

        参数:
            analysis_ns (np.ndarray): 各帧判断时间段用的时间（报文文件工具里是精确的），int64纳秒，形状(N,)；只用来判断在哪个时间段里。
            output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)。
            origin_ns (int): 秒数的起点（这次写出的日期行，来源没有日期时为0）。
            begins (np.ndarray | None): 各帧所在的那一段从哪里开始，int64纳秒，形状(N,)：origin为range时是写出时刻，为activity时是分析时间，
                不在任何一段里的帧没有意义（这种帧不会被改）；origin为file时为None。
        返回: int64数组，形状(N,)。异常: 无。
        """
        return frame_moments(self.origin, self.dated, analysis_ns, output_ns, origin_ns, begins)

    def fold(self, moments: np.ndarray) -> np.ndarray:
        """重复时把各帧的时刻换到第一遍里，之后照只有一遍的表取值；没写repeat时原样返回。

        参数: moments (np.ndarray): 各帧的时刻（表里的口径），int64纳秒。
        返回: int64数组，与moments等长：早于第一个点的、晚于全部各遍的不变（仍在表以外）；一遍里过了最后一个点的，与恰好在全部各遍末端的，
            换成最后一个点的时刻（取它的值）。异常: 无。
        """
        if self.repeat is None:
            return moments
        first, last = int(self.times[0]), int(self.times[-1])
        inside = moments >= first
        folded = np.minimum(first + (moments - first) % self.period_ns, last)
        if self.repeat != FOREVER:
            end = min(first + self.repeat * self.period_ns, _INT64 - 1)
            inside &= moments <= end
            folded = np.where(moments == end, last, folded)
        return np.where(inside, folded, moments)


def frame_moments(origin: str, dated: bool, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray:
    """把各帧的时间换成取值用的时刻，取值表与波形共用。

    参数: origin (str): 'file'从这次写出的日期行算起，'range'从这条改写的每个时间段的开始算起，'activity'从每次活动或片段的开始算起；
        dated (bool): 时刻是不是日期时间；
        analysis_ns (np.ndarray): 各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；
        origin_ns (int): 秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray | None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见ValuePoints.moments。
    返回: 见ValuePoints.moments。异常: 无。
    """
    if origin == 'range':
        return output_ns - begins
    if origin == 'activity':
        # 活动的开始是分析算出来的，用同一个时间减，开始的那一帧恰好是0。
        return analysis_ns - begins
    return output_ns if dated else output_ns - origin_ns


def point_bytes(connect: str) -> int:
    """取值表的一个点按多少字节计入内存额度。参数: connect (str): 点之间怎么连，平滑曲线另存每两点之间的系数。返回: int。异常: 无。"""
    return _POINT_BYTES + (_CURVE_BYTES if connect == 'smooth' else 0)


def label_bytes(labels: 'Iterable[str]') -> int:
    """取值表用到的文字约占多少内存，计入内存额度用；字节串的点可以各不相同，要算进去。

    参数: labels (Iterable[str]): 文字，各写一次。返回: 字节数：每段文字的字符（连同换成的字节）与对象、字典项的开销。异常: 无。
    """
    return sum(2 * len(label) + 200 for label in labels)


def _time_text(value_ns: int, dated: bool) -> str:
    """把表里口径的一个时刻写成文字。

    参数: value_ns (int): 时刻（纳秒，口径见ValuePoints.times）；dated (bool): 是不是日期时间。
    返回: 英文，例如'0.25 s'、'2026-07-03 15:59:07'。异常: 无。
    """
    from ..can_convert_ranges import format_record
    return format_record(value_ns, 'datetime') if dated else format_record(value_ns, 'seconds') + ' s'


def _is_number(value: object) -> bool:
    """判断一个配置值是不是有限的数（True、False不算）。参数: value (object): 配置里的值。返回: bool。异常: 无。"""
    return type(value) is int or type(value) is float and isfinite(value)


def read_points(item: dict, path: str) -> ValuePoints:
    """核对一条改写里的points与它的选项（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。

    参数:
        item (dict): 这一条改写，含points。
        path (str): 这一条改写在配置里的位置，例如'$.outputs.can_frames.edits[0]'。
    返回: ValuePoints。
    异常: PlanValidationError为points不是非空列表、某一项不是[时刻, 值]、时刻看不懂或不是整数纳秒、秒数与日期时间混写、时刻倒退、
        同一时刻多于两个点、值的类型不对、全是空点、选项的值不认识、有文字的值却写了linear或smooth、
        origin为range却写了日期时间，或repeat、period写法不对（见read_repeat）。
    """
    where = path + '.points'
    entries = item['points']
    if type(entries) not in (list, tuple) or not entries:
        raise PlanValidationError(where, 'must be a list with at least one point [time, value], for example [[2, 350], [6, 420]]')
    chosen = read_options(item, path)
    times, values, dated = [], [], None
    for index, entry in enumerate(entries):
        place, number = f'{where}[{index}]', index + 1
        if type(entry) not in (list, tuple) or len(entry) != 2:
            raise PlanValidationError(place, f'point {number} must be a list of two items [time, value], for example [2, 350]; '
                                      'write null as the value to leave frames unchanged from this time on')
        time_ns, is_date = _moment(entry[0], place, number)
        # 秒数与时长都从同一个起点算起，可以混写；日期时间是另一种口径，混在一起分不清先后，不接受。
        if dated is not None and is_date != dated:
            kinds = ('a number of seconds or a duration', 'a date and time')
            raise PlanValidationError(place, f'the time of point {number} is {kinds[is_date]}, but the points before it have {kinds[dated]}; '
                                      'write all times of one table the same way')
        dated = is_date
        if dated and chosen['origin'] != 'file':
            what = 'time range' if chosen['origin'] == 'range' else 'activity'
            raise PlanValidationError(place, f"the time of point {number} is a date and time, but origin: {chosen['origin']} counts from the start of each {what}",
                                      hint=f'write the times in seconds after the start of the {what.split()[-1]}, or leave origin out')
        _check_order(times, time_ns, place, dated)
        value = entry[1]
        if value is not None and type(value) is not str and not _is_number(value):
            raise PlanValidationError(place, f'the value of point {number} must be a number (the physical value), a text from the value table, '
                                      'or null (leave frames unchanged from this time on)')
        times.append(time_ns)
        values.append(value)
    if all(value is None for value in values):
        raise PlanValidationError(where, 'every point is empty (null), so this edit would change nothing; give at least one point a value')
    # 十六进制、二进制文字能不能当作数要看位置（frame_edit_codes.code_points），这里先不管。
    texts = tuple(value for value in values if type(value) is str and not is_code_text(value))
    if chosen['connect'] != 'previous' and texts:
        raise texts_not_joined(path, chosen['connect'], texts)
    repeat, period_ns = read_repeat(item, path, times[-1] - times[0])
    # 数按十进制写法化成整数与统一的小数位数；文字各记一次。
    decimals = {index: Decimal(str(value)) for index, value in enumerate(values) if _is_number(value)}
    digits = max((-item.as_tuple().exponent for item in decimals.values()), default=0)
    digits = max(digits, 0)
    numbers = [int(Fraction(decimals[index]) * 10**digits) if index in decimals else 0 for index in range(len(values))]
    labels = tuple(dict.fromkeys(value for value in values if type(value) is str))
    return ValuePoints(where, np.array(times, dtype=np.int64), whole_numbers(numbers), digits, np.array([value is None for value in values], dtype=bool),
                       np.array([labels.index(value) if type(value) is str else -1 for value in values], dtype=np.int64), labels,
                       chosen['connect'], chosen['outside'], chosen['overflow'], dated, chosen['origin'], repeat, period_ns)


def texts_not_joined(path: str, connect: str, texts: tuple) -> PlanValidationError:
    """值里有文字却写了直线或平滑曲线时的报错。

    参数: path (str): 这一条改写在配置里的位置；connect (str): 'linear'或'smooth'；texts (tuple): 值里的文字。返回: PlanValidationError（由调用方抛出）。异常: 无。
    """
    shape = 'straight lines' if connect == 'linear' else 'a smooth curve'
    kind = 'byte strings' if any(looks_like_bytes(text) for text in texts) else 'texts from the value table'
    return PlanValidationError(path + '.connect', f'{kind} cannot be connected with {shape}',
                               hint='write connect: previous (or leave connect out), or write the values as numbers')


def whole_numbers(values: list) -> np.ndarray:
    """把Python整数排成数组：都放得进int64时用int64，否则保持Python整数。参数: values (list): 整数。返回: 数组，与values等长。异常: 无。"""
    return np.array(values, dtype=np.int64 if not values or max(map(abs, values)) < _INT64 else object)


def read_options(item: dict, path: str) -> dict:
    """核对取值表的connect、outside、overflow、origin（points与table共用；wave只用后两项）。

    参数: item (dict): 这一条改写；path (str): 它在配置里的位置。
    返回: {'connect', 'outside', 'overflow', 'origin'}各自的值，没写的为省略时的值。
    异常: PlanValidationError为写了不认识的值（origin在哪种配置里能写哪个，已由frame_edit.read_edits核对）。
    """
    chosen = {}
    for key, allowed in (('connect', CONNECTS), ('outside', OUTSIDES), ('overflow', OVERFLOWS), ('origin', ORIGINS)):
        chosen[key] = item.get(key, allowed[0])
        if type(chosen[key]) is not str or chosen[key] not in allowed:
            raise PlanValidationError(f'{path}.{key}', 'must be ' + ', '.join(allowed[:-1]) + ' or ' + allowed[-1])
    return chosen


def read_repeat(item: dict, path: str, span: 'int | None') -> tuple:
    """核对repeat与period（points与table共用）。

    参数: item (dict): 这一条改写；path (str): 它在配置里的位置；span (int | None): 首末两点相隔的纳秒数；取值文件的一列一行也没有时为None，
        这时只核对写法，按没写repeat处理。
    返回: (遍数、'forever'或None, 一遍的纳秒数或None)；没写repeat时两项都是None。
    异常: PlanValidationError为没写repeat却写了period、repeat不是'forever'或正整数、period看不懂或不是正的整数纳秒、period比首末两点的跨度短，
        或表只有一个时刻而没写period。
    """
    if 'repeat' not in item:
        if 'period' in item:
            raise PlanValidationError(path + '.period', 'period is only used with repeat', hint='write repeat: forever or a number of times, or delete period')
        return None, None
    repeat = item['repeat']
    if repeat != FOREVER and (type(repeat) is not int or repeat < 1):
        raise PlanValidationError(path + '.repeat', 'must be forever or a whole number of times of at least 1, for example repeat: 3')
    if 'period' not in item:
        if span is None:
            return None, None
        if not span:
            raise PlanValidationError(path + '.repeat', 'all points have the same time, so the length of one pass is not known', 'missing_field',
                                      hint='write period, for example period: 2s')
        return repeat, span
    where = path + '.period'
    period_ns = _length(item['period'], where, 'period', 'write seconds as a number (2 or 0.25) or a duration (2s, 500ms)')
    if period_ns <= 0:
        raise PlanValidationError(where, 'period must be longer than 0')
    if span is None:
        return None, None
    if period_ns < span:
        raise PlanValidationError(where, f'period ({_time_text(period_ns, False)}) is shorter than the time from the first to the last point '
                                  f'({_time_text(span, False)})', hint='write a longer period, or leave period out to repeat right after the last point')
    return repeat, period_ns


def _length(value: object, where: str, what: str, hint: str) -> int:
    """把写成秒数或带单位时长的一项换成整数纳秒。

    参数: value (object): 配置里写的值；where (str): 它在配置里的位置；what (str): 报错里怎样称呼它，例如'the time of point 2'、'period'；hint (str): 看不懂时的改法。
    返回: 纳秒；数可以是负的，时长文字不可以。
    异常: PlanValidationError为类型不对、看不懂、不是整数纳秒，或超出int64纳秒能表示的范围。
    """
    from ..timebase.conversion import parse_duration
    uneven = f'{what} must be a whole number of nanoseconds, and {value} is not'
    if _is_number(value):
        # 数按十进制写法化成分数，0.1秒就是一亿纳秒，不受二进制小数影响。
        exact = Fraction(str(value)) * 10**9
        if exact.denominator != 1:
            raise PlanValidationError(where, uneven)
        result = int(exact)
    elif type(value) is str:
        try:
            duration = parse_duration(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise PlanValidationError(where, f'cannot read {what}, "{value}": {error}', hint=hint) from error
        if duration.quantized:
            raise PlanValidationError(where, uneven)
        result = duration.time_ns
    else:
        raise PlanValidationError(where, f'{what} must be a number or text', hint=hint)
    if not -_INT64 < result < _INT64:
        raise PlanValidationError(where, f'{what} is too large')
    return result


def _moment(value: object, where: str, number: int) -> tuple:
    """把一个点的时刻换成整数纳秒。

    参数: value (object): 配置里写的时刻：数（秒）、带单位的时长文字，或日期时间文字；where (str): 这个点在配置里的位置；number (int): 第几个点（从1起）。
    返回: (纳秒, 是不是日期时间)。日期时间为不带时区的当地时间（自1970-01-01零点），其余从秒数的起点算起；数可以是负的，时长不可以。
    异常: PlanValidationError为类型不对、看不懂、只写了时刻没写日期、写了时区、不是整数纳秒，或超出int64纳秒能表示的范围。
    """
    from ..can_convert_ranges import _CLOCK, _date_time
    what = f'the time of point {number}'
    moment = _date_time(value, where) if type(value) is str else None
    if moment is None:
        if type(value) is str and _CLOCK.match(value.strip()):
            raise PlanValidationError(where, f'{what}, "{value}", has only a time of day; write the date too, for example 2026-07-03 15:59:07')
        return _length(value, where, what, _TIME_HINT), False
    result, zone = moment
    if zone is not None:
        raise PlanValidationError(where, f'{what} is compared with the local date and time written in the output file; do not write a time zone')
    if not -_INT64 < result < _INT64:
        raise PlanValidationError(where, f'{what} is too large')
    return result, True


def _check_order(times: list, time_ns: int, where: str, dated: bool) -> None:
    """核对一个点的时刻不早于前一个点，而且同一时刻最多两个点。

    参数: times (list): 前面各点的时刻（纳秒）；time_ns (int): 这个点的时刻；where (str): 这个点在配置里的位置；dated (bool): 时刻是不是日期时间。
    返回: None。异常: PlanValidationError为时刻倒退，或同一时刻写了第三个点。
    """
    if not times or time_ns > times[-1]:
        return
    number, shown = len(times) + 1, _time_text(time_ns, dated)
    if time_ns < times[-1]:
        raise PlanValidationError(where, f'point {number} ({shown}) is earlier than point {number - 1} ({_time_text(times[-1], dated)}); '
                                  'write the points in time order')
    if len(times) > 1 and times[-2] == time_ns:
        raise PlanValidationError(where, f'points {number - 2} to {number} all have the time {shown}; one time can have at most two points '
                                  '(the value jumps there, and the second one counts from that time on)')


class _Limits:
    """一个信号能写哪些码：范围、取值表标为无效的码，以及越界时最近的允许的码。

    不变量: 整数信号的low、high是整数，spans为[low, high]去掉无效码以后的各段（含两端，从小到大）；IEEE浮点信号的low、high是
    Fraction，spans只有这一段，没有无效码。
    """

    __slots__ = ('layout',  # 信号的位版式。
                 'low',  # 允许的最小的码。
                 'high',  # 允许的最大的码。
                 'invalid',  # DBC取值表标为无效的码的各段((起, 止), ...)，含两端；没有时为空元组。
                 'spans')  # 允许的码的各段((起, 止), ...)，含两端，从小到大。

    def __init__(self, layout: 'SignalLayout') -> None:
        """由位数、DBC范围与取值表算出允许的码。

        参数: layout (SignalLayout): 位版式。返回: None。异常: 无。
        做法: DBC的最小、最大值换到码（可以不是整数，整数信号往里取整），再与位数能放下的范围取交集；系数为负时两端对调。
        """
        self.layout, self.invalid = layout, ()
        ends = [None if bound is None else _exact_code(layout, bound) for bound in (layout.minimum, layout.maximum)]
        first, last = ends if layout.factor > 0 else ends[::-1]
        if layout.is_float:
            largest = Fraction(float(np.finfo(_FLOATS[layout.length][0]).max))
            self.low = -largest if first is None else max(-largest, first)
            self.high = largest if last is None else min(largest, last)
            self.spans = ((self.low, self.high),)
            return
        low, high = _code_range(layout)
        self.low = low if first is None else max(low, ceil(first))
        self.high = high if last is None else min(high, floor(last))
        if layout.table:
            # 无效码的认法与分析、重采样相同（planning.dbc_defaults），文字用还原过的可读文字。只认DBC自己的取值表：配置里写的
            # choices不标无效码。
            from ..planning.dbc_defaults import _invalid_raw_ranges
            self.invalid = tuple((begin, stop) for begin, stop, _ in _invalid_raw_ranges(layout.signal, dict(layout.table)))
        # 从最小的码往上走，每遇到一段无效码就把它前面的一段记下来，再从它后面接着走。
        spans, start = [], self.low
        for begin, stop in self.invalid:
            spans.append((start, min(begin - 1, self.high)))
            start = max(start, stop + 1)
        spans.append((start, self.high))
        self.spans = tuple((begin, stop) for begin, stop in spans if begin <= stop)

    def writable(self, codes: np.ndarray) -> np.ndarray:
        """判断取值表的点取整后的码能不能照写（不用饱和、不报错）。

        参数: codes (np.ndarray): 整数码，int64或Python整数。返回: bool数组，与codes等长。异常: 无。
        规则: 在DBC范围里就能写；取值表标为无效的码也能写（用户明确写的），DBC范围不含这个码时同样照写。
        """
        return _within(codes, ((self.low, self.high), *self.invalid))

    def nearest(self, exact: Fraction) -> 'int | Fraction':
        """离一个算出的码最近的允许的码（一样近时取较小的）。

        参数: exact (Fraction): 算出的码（没有取整），取整以后不在允许的码里（浮点信号为超出范围的值）。
        返回: 允许的码；浮点信号为范围的一端（Fraction）。异常: 无（调用方已核对spans不为空）。
        """
        # 不在允许的码里时，最近的一定是某一段的端点。
        return min((end for span in self.spans for end in span), key=lambda end: (abs(end - exact), end))

    def problem(self, exact: Fraction) -> str:
        """说明一个算出的码为什么不能写。

        参数: exact (Fraction): 算出的码（没有取整）。
        返回: 英文，接在值的后面，例如'is outside the DBC range of PackVoltage, 0 to 6553.5'。异常: 无。
        说哪个范围: 超出的那一端由DBC的最小或最大值定下时写DBC里的最小、最大值（没写的那一端写这个信号放得下的值），由位数定下时写这个信号
            放得下的范围。
        """
        name = _shown_name(self.layout)
        if not self.layout.is_float and self.low <= round(exact) <= self.high:
            return f'is a code the DBC marks as invalid for {name}'
        above = exact > self.high
        bound = self.layout.maximum if above == (self.layout.factor > 0) else self.layout.minimum
        ends = sorted(_physical(self.layout, end) for end in (self.low, self.high))
        span = f'{_plain(ends[0])} to {_plain(ends[1])}'
        if bound is not None:
            code = _exact_code(self.layout, bound)
            if self.layout.is_float or (floor(code) == self.high if above else ceil(code) == self.low):
                low, high = (_plain(end if given is None else Fraction(str(given))) for end, given in zip(ends, (self.layout.minimum, self.layout.maximum)))
                return f'is outside the DBC range of {name}, {low} to {high}'
        return f'is outside the range {name} can hold, {span}'


def _within(codes: np.ndarray, spans: tuple) -> np.ndarray:
    """各个码在不在给定的几段里。参数: codes (np.ndarray): 整数码，int64或Python整数；spans (tuple): ((起, 止), ...)，含两端。
    返回: bool数组，与codes等长。异常: 无。"""
    result = np.zeros(codes.size, dtype=bool)
    for low, high in spans:
        # 用int64比较时，段的端点先收进int64的范围。
        if codes.dtype != object:
            low, high = max(low, -_INT64), min(high, _INT64 - 1)
        result |= ((codes >= low) & (codes <= high)).astype(bool)
    return result


def _largest(values: np.ndarray) -> int:
    """数组里绝对值最大的数的绝对值。参数: values (np.ndarray): 整数数组。返回: int；空数组为0。异常: 无。"""
    return max(abs(int(values.min())), abs(int(values.max()))) if values.size else 0


def _nearest_whole(numerators: np.ndarray, denominators: 'np.ndarray | int') -> tuple:
    """把一组分数取成最近的整数，恰好半格取偶数。

    参数: numerators (np.ndarray): 分子，int64或Python整数；denominators (np.ndarray | int): 分母，正整数（一个数，或与numerators等长）。用int64时
        由调用方保证各步放得进：分子、分母的绝对值之和的4倍小于2的63次方。
    返回: (整数，类型同numerators；取整误差，float64)。异常: 无。
    """
    # 先向下取整，再看余数的两倍与分母哪个大。
    codes = numerators // denominators
    twice = 2 * (numerators - codes * denominators)
    codes = codes + ((twice > denominators) | (twice == denominators) & (codes % 2 == 1)).astype(numerators.dtype)
    return codes, (np.abs(codes * denominators - numerators) / denominators).astype(np.float64)


def _exact_code(layout: 'SignalLayout', value: 'int | float') -> Fraction:
    """把物理值换成没有取整的原始码。参数: layout (SignalLayout): 位版式；value (int | float): 物理值，按十进制写法化成分数。
    返回: Fraction。异常: 无。"""
    return (Fraction(str(value)) - Fraction(str(layout.offset))) / Fraction(str(layout.factor))


def _physical(layout: 'SignalLayout', code: 'int | float | Fraction') -> Fraction:
    """把原始码换成精确的物理值。参数: layout (SignalLayout): 位版式；code (int | float | Fraction): 原始码。返回: Fraction。异常: 无。"""
    return Fraction(code) * Fraction(str(layout.factor)) + Fraction(str(layout.offset))


def _plain(value: Fraction) -> str:
    """把一个数写成最短的小数，整数值不带小数点。参数: value (Fraction): 数。返回: 例如'350'、'400.1'。异常: 无。"""
    return str(value.numerator) if value.denominator == 1 else repr(float(value))


def _short(value: Fraction) -> str:
    """把一个算出来的数写成给人看的短写法：最多6位小数，去掉末尾的0；绝对值不到0.001时写6位有效数字。

    参数: value (Fraction): 数。返回: 例如'14.666667'、'3609.375'、'350'。异常: 无。
    """
    if 0 < abs(value) < Fraction(1, 1000):
        return f'{float(value):.6g}'
    return f'{float(value):.6f}'.rstrip('0').rstrip('.')


def _value_text(layout: 'SignalLayout', code: 'int | float') -> str:
    """写出一个写入的值：取值表里有的码写文字与码，其余写物理值与单位。

    参数: layout (SignalLayout): 位版式；code (int | float): 原始码。
    返回: 英文，例如'Charging (code 1)'、'350 V'；写了values: raw的整数位置为'code 4000'。异常: 无。
    """
    if layout.physical is not None and not layout.is_float:
        return f'code {code}'
    label = dict(layout.choices).get(code)
    if label is not None:
        return f'{label} (code {code})'
    return _plain(_physical(layout, code)) + (f' {layout.unit}' if layout.unit else '')


def _nearest_float(exact: Fraction, length: int) -> float:
    """离一个有理数最近的单精度或双精度浮点数（一样近时取尾数为偶数的）。

    参数: exact (Fraction): 要写入的值，绝对值不超过这种浮点数的最大有限值；length (int): 32为单精度，64为双精度。
    返回: float；length为32时恰好是一个单精度数。异常: 无。
    做法: 先舍入到双精度（Python的分数换浮点本身就是正确舍入）。再舍入到单精度时，如果双精度值恰在两个单精度数的正中、而精确值不在，
        直接舍入会选错一边，这时与精确值比较后改正。
    """
    value = float(exact)
    if length == 64:
        return value
    single = np.float32(value)
    if float(single) != value and exact != Fraction(value):
        other = np.nextafter(single, np.float32(np.inf if value > float(single) else -np.inf))
        if Fraction(value) * 2 == Fraction(float(single)) + Fraction(float(other)):
            single = max(single, other) if exact > Fraction(value) else min(single, other)
    return float(single)


def _quote_hint(layout: 'SignalLayout', exact: Fraction) -> 'str | None':
    """点的值是码（values: raw，或没配系数、偏移的位段）、位置有符号，而这个数比最大码大、又放得进这些位时，多半是没加引号的十六进制数：
    YAML把0xFF38读成了65336。这时给出与定值raw相同的提示（CAN-TOOLS-04/E3）。

    参数: layout (SignalLayout): 位版式；exact (Fraction): 这个点算出的码（没有取整）。
    返回: 英文提示，例如"to write the bits as they look, put the code in quotes: '0xFF38' is code -200"；不是这种情形时为None。异常: 无。
    """
    if layout.is_float or not layout.signed or layout.factor != 1 or layout.offset != 0 or exact.denominator != 1:
        return None
    code = exact.numerator
    if not (1 << (layout.length - 1)) <= code < 1 << layout.length:
        return None
    return f"to write the bits as they look, put the code in quotes: '0x{code:X}' is code {code - (1 << layout.length)}"


def _check_clamp(limits: _Limits, name: str, overflow: str, where: str) -> None:
    """overflow为clamp时，核对至少有一个可写的码。

    参数: limits (_Limits): 能写哪些码；name (str): 报错里的信号称呼；overflow (str): 'error'或'clamp'；where (str): 这一条改写在配置里的位置。
    返回: None。异常: PlanValidationError为没有可写的码。
    """
    if overflow == 'clamp' and not limits.spans:
        raise PlanValidationError(where + '.overflow', f'values cannot be clamped, because no code of {name} is both inside its DBC range and valid')


def encode_points(layout: 'SignalLayout', points: ValuePoints, where: str, message: 'str | None' = None, apply: str = 'set') -> 'PointsEdit':
    """把取值表的每个点换成一种位版式上的原始码，并核对范围。

    参数:
        layout (SignalLayout): 信号的位版式。
        points (ValuePoints): 取值表。
        where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面。
        message (str | None): 信号所在的DBC报文名，只用于报错的说明；位段为None。
        apply (str): 'set'替换；'add'、'multiply'与原值相加、相乘，这时点的值是加数或倍数，不换成码，也不查范围（要看原值，写出时才知道）。
    返回: PointsEdit。
    异常: PlanValidationError为多路选择信号、文字不在取值表里（列出表里的文字）、位段或没有取值表的信号写了文字，
        overflow为error时点的值越界，或overflow为clamp时没有可写的码；字节串位置的点见_encode_bytes。
    点本身的规则: 数按最近的码取整（不要求恰好）；文字换成取值表里它的码，不按DBC范围检查（与value写文字相同）。
    """
    if layout.is_bytes:
        return _encode_bytes(layout, points)
    name = _shown_name(layout)
    _check_editable(layout, name, where, message)
    limits = _Limits(layout)
    _check_clamp(limits, name, points.overflow, where)
    if apply != 'set':
        return _encode_change(layout, points, limits, name, apply)
    numerators, denominator = _code_fractions(layout, points, name)
    given = points.blank | (points.marks >= 0)  # 空点与文字不查范围。
    if layout.is_float:
        exact = [Fraction(item, denominator) for item in numerators.tolist()]
        fine = given | np.array([limits.low <= item <= limits.high for item in exact], dtype=bool)
    else:
        codes, errors = _nearest_whole(numerators, denominator)
        fine = given | limits.writable(codes)
    wrong = np.flatnonzero(~fine).tolist()
    if wrong and points.overflow == 'error':
        first = wrong[0]
        exact = Fraction(int(numerators[first]), denominator)
        raise points.error(first, f'{points.value_text(first)} {limits.problem(exact)}', _quote_hint(layout, exact)
                           or 'correct the value, or write overflow: clamp to write the nearest value the signal can hold')
    nearest = [limits.nearest(Fraction(int(numerators[index]), denominator)) for index in wrong]
    if layout.is_float:
        for index, item in zip(wrong, nearest):
            exact[index] = item
        codes = np.array([_nearest_float(item, layout.length) for item in exact], dtype=np.float64)
        errors = np.zeros(codes.size, dtype=np.float64)
    else:
        # 无符号64位信号的码可能放不进int64，整列用Python整数；饱和的码先占位再写，免得算出的码放不进int64。
        wide = not layout.signed and layout.length == 64
        codes = np.where(fine, codes, 0).astype(object if wide else np.int64)
        codes[wrong], errors[wrong] = nearest, 0.0
    return PointsEdit(layout, points, limits, codes, errors, ~fine, numerators, denominator)


def _encode_change(layout: 'SignalLayout', points: ValuePoints, limits: _Limits, name: str, apply: str) -> 'PointsEdit':
    """取值表的值与原值相加或相乘（CAN-TOOLS-04/C2）：各点保持物理值，写成同一个分母的分数。

    参数: layout (SignalLayout): 位版式；points (ValuePoints): 取值表，都是数（文字已由frame_edit_apply.check_numbers拒绝）；limits (_Limits): 能写哪些码；
        name (str): 报错里的信号称呼；apply (str): 'add'或'multiply'。
    返回: PointsEdit，change为合成的做法。异常: PlanValidationError为有点的值太大（报在这个点）。
    """
    from .frame_edit_apply import LARGEST, Change
    # 系数为1、偏移为0时，“码”就是物理值本身，借同一段通分的代码。
    numerators, denominator = _code_fractions(replace(layout, factor=1, offset=0), points, name)
    large = np.flatnonzero(np.abs(numerators) > LARGEST * denominator) if _largest(numerators) > LARGEST * denominator else ()
    if len(large):
        raise points.error(int(large[0]), 'the value is too large')
    nothing = np.zeros(points.times.size)
    return PointsEdit(layout, points, limits, nothing.astype(np.int64), nothing, nothing.astype(bool), numerators, denominator,
                      change=Change(layout, limits, _parts(layout), apply, points.overflow))


def _encode_bytes(layout: 'SignalLayout', points: ValuePoints) -> 'PointsEdit':
    """把取值表的每个点换成一串字节（CAN-TOOLS-04/B3）。

    参数: layout (SignalLayout): 位版式，is_bytes为True；points (ValuePoints): 取值表。
    返回: PointsEdit，strings为用到的各串字节，各点的码是它在strings里的序号。
    异常: PlanValidationError为有点写成数、不是字节串，或字节数与byte_count不符（报在第一个出错的点）。
    """
    count = layout.bits.byte_count
    numeric = np.flatnonzero(~points.blank & (points.marks < 0))
    if numeric.size:
        first = int(numeric[0])
        if points.labels:
            raise points.error(first, f'{points.value_text(first)} is a number, but other values of this edit are byte strings',
                               'write all values of one edit the same way: all numbers, or all byte strings')
        raise points.error(first, f'{points.value_text(first)} is a number, but {count} bytes are not a number (a number has at most 8 bytes)',
                           f"write each value as {count} bytes, for example 'AA BB CC ...'")
    data = []
    for number, label in enumerate(points.labels):
        try:
            data.append(layout.bits.read(label))
        except BitFieldError as error:
            raise points.error(int(np.flatnonzero(points.marks == number)[0]), str(error), error.hint) from error
    # 大小写不同的写法是同一串字节，只留一份。
    order = {item: index for index, item in enumerate(dict.fromkeys(data))}
    places = np.array([order[item] for item in data] + [0], dtype=np.int64)  # 末尾的0给空点用（marks为-1）。
    nothing = np.zeros(points.times.size)
    return PointsEdit(layout, points, None, places[points.marks], nothing, nothing.astype(bool), nothing.astype(np.int64), 1, tuple(order))


def _code_fractions(layout: 'SignalLayout', points: ValuePoints, name: str) -> tuple:
    """把取值表的每个点换成没有取整的码，写成同一个分母的分数。

    参数: layout (SignalLayout): 位版式；points (ValuePoints): 取值表；name (str): 报错里的信号称呼。
    返回: (分子, 分母)：分子为数组，int64；放不进时为Python整数，形状(n,)，空点为0；分母为正的Python整数。
    异常: PlanValidationError为文字不在取值表里、信号没有取值表、一段文字对应几个码，或码放不下（报在这段文字第一次出现的点）。
    算式: 码＝(numbers÷10的digits次方－偏移)÷系数，系数与偏移按十进制写法化成分数，通分后分子是numbers的一次式，可以整批算。
    """
    factor, offset, scale = Fraction(str(layout.factor)), Fraction(str(layout.offset)), 10**points.digits
    slope, shift = offset.denominator * factor.denominator, -offset.numerator * scale * factor.denominator
    denominator = scale * offset.denominator * factor.numerator
    common = gcd(slope, shift, denominator) * (1 if denominator > 0 else -1)
    slope, shift, denominator = slope // common, shift // common, denominator // common
    codes = []
    for number, label in enumerate(points.labels):
        first = int(np.flatnonzero(points.marks == number)[0])
        try:
            codes.append(int(_label_code(layout, label, name, points.where, in_points=True)))
        except PlanValidationError as error:
            raise points.error(first, error.message, error.hint) from error
    size = max(_largest(points.numbers) * abs(slope) + abs(shift), max(map(abs, codes), default=0) * denominator)
    kind = np.int64 if points.numbers.dtype != object and 4 * (size + denominator) < _INT64 else object
    numerators = points.numbers.astype(kind) * slope + shift
    if codes:
        marked = points.marks >= 0
        numerators[marked] = (np.array(codes, dtype=kind) * denominator)[points.marks[marked]]
    numerators[points.blank] = 0
    # 再约去各点共有的因数，分子小了，直线更容易放得进int64。
    shared = gcd(denominator, int(np.gcd.reduce(numerators))) if numerators.size else denominator
    return numerators // shared, denominator // shared


class _Lines:
    """相邻两点连直线：某一时刻的码＝(p0×S＋(p1－p0)×dt)÷(q×S)，p为分子，q为公分母，S为两点相隔的纳秒数，dt为离前一个点的纳秒数。"""

    __slots__ = ('times',  # 各点的时刻，int64纳秒，形状(n,)。
                 'numerators',  # 各点的码（没有取整）乘以denominator，形状(n,)，int64或Python整数；空点为0。
                 'denominator',  # 各点的码的公分母。
                 'spans')  # 这个点到下一个点的纳秒数，形状(n,)，类型与numerators相同；最后一个点为0。

    def __init__(self, times: np.ndarray, numerators: np.ndarray, denominator: int) -> None:
        """算出各段的时长，并定下用int64还是Python整数计算。

        参数: times (np.ndarray): 各点的时刻，int64纳秒；numerators (np.ndarray): 各点没有取整的码乘以denominator；denominator (int): 公分母。
        返回: None。异常: 无。
        放得进int64的条件: 算式各步与取整时用到的数，绝对值都不超过4×(最大的|p|＋q)×最大的S。
        """
        self.times, self.denominator = times, denominator
        whole = times if int(times[-1]) - int(times[0]) < _INT64 else times.astype(object)
        spans = np.append(np.diff(whole), 0)
        kind = np.int64 if 4 * (_largest(numerators) + denominator) * int(spans.max()) < _INT64 else object
        self.numerators, self.spans = numerators.astype(kind), spans.astype(kind)

    def exact(self, index: int, moment_ns: int) -> Fraction:
        """某一时刻没有取整的码。

        参数: index (int): 前面那个点的下标；moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。返回: Fraction。异常: 无。
        """
        first, last, span = int(self.numerators[index]), int(self.numerators[index + 1]), int(self.spans[index])
        return Fraction(first * span + (last - first) * (moment_ns - int(self.times[index])), self.denominator * span)

    def codes(self, at: np.ndarray, moments: np.ndarray) -> tuple:
        """整批算出各帧取整后的码。

        参数: at (np.ndarray): 各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。
        返回: (码, 取整误差（码，float64）, 误差本身可能差多少（float64，直线是精确计算，都为0）)，与at等长；码为int64或Python整数，还没有核对范围。
        异常: 无。
        """
        return *_nearest_whole(*self.fractions(at, moments)), np.zeros(at.size, dtype=np.float64)

    def fractions(self, at: np.ndarray, moments: np.ndarray) -> tuple:
        """整批算出各帧没有取整的码，写成分数。参数: at (np.ndarray)、moments (np.ndarray): 见codes。
        返回: (分子, 分母)，与at等长，int64或Python整数。异常: 无。"""
        kind = self.numerators.dtype
        first, span = self.numerators[at], self.spans[at]
        return first * span + (self.numerators[at + 1] - first) * (moments.astype(kind) - self.times[at].astype(kind)), self.denominator * span


class _Curves:
    """相邻两点之间连保形分段三次曲线（CAN-TOOLS-04/A2）。

    记S为两点相隔的纳秒数，s＝dt÷S，rise＝y1－y0，left＝S×前一个点的斜率，right＝S×后一个点的斜率，则某一时刻的码＝
    y0＋rise×s²(3－2s)＋left×s(1－s)²－right×s²(1－s)，与方案第7小节的三次多项式相同，只是换了合并的办法。
    整批先用浮点数算：它与精确值的差不超过约110×2的－53次方×M（M为两点的码里绝对值较大的，至少为1；推导时各步舍入按最坏相加，
    并用到|left|、|right|不超过3|rise|），这里按_DOUBT×M当作分不清，留了八十倍的余量；离半格这么近的帧用整数重算，所以结果与精确计算相同。
    M大到约2的39次方以上时每一帧都分不清，自然都走整数；到2的52次方以上时不再换成浮点数。
    """

    __slots__ = ('times',  # 各点的时刻，int64纳秒，形状(n,)。
                 'spans',  # 这个点到下一个点的纳秒数，Python整数列表，长n；最后一个点为0。
                 'whole',  # 每一段的(y0, rise, left, right, 公分母)，前四项已乘公分母，都是Python整数；没有连着的为None。长n。
                 'floats',  # 每一段的(y0, rise, left, right, S)，float64，形状(n, 5)；没有连着的与码太大的为(0, 0, 0, 0, 1)。
                 'doubt')  # 每一段里离半格多近就分不清（码），float64，形状(n,)；码太大、全部用整数算的为无穷大，平的而且浮点数写得准的为-1（不会分不清）。

    def __init__(self, times: tuple, exact: list, joined: list) -> None:
        """把表按连着的点分成几段，算出各点的斜率，备好每两点之间的系数。

        参数: times (tuple): 各点的时刻（纳秒）；exact (list): 各点没有取整的码（Fraction，空点为None）；
            joined (list): 各点到下一个点之间连不连，bool，长n。返回: None。异常: 无。
        """
        count = len(times)
        self.times = np.array(times, dtype=np.int64)
        self.spans = [later - earlier for earlier, later in zip(times, times[1:])] + [0]
        self.whole = [None] * count
        self.floats = np.tile(np.array([0.0, 0.0, 0.0, 0.0, 1.0]), (count, 1))
        self.doubt = np.zeros(count, dtype=np.float64)
        start = 0
        while start < count:
            # 从start起一直连着的点是一段；斜率只由同一段里的点决定。
            stop = start
            while joined[stop]:
                stop += 1
            slopes = _slopes(times[start:stop + 1], exact[start:stop + 1]) if stop > start else []
            for index in range(start, stop):
                first, last, span = exact[index], exact[index + 1], self.spans[index]
                parts = (first, last - first, span * slopes[index - start], span * slopes[index - start + 1])
                common = lcm(*(part.denominator for part in parts))
                self.whole[index] = (*(int(part * common) for part in parts), common)
                size = max(abs(first), abs(last), 1)
                if size >= 1 << 52:
                    self.doubt[index] = np.inf  # 码太大，浮点数写不准整数：这一段的帧全部用整数算。
                    continue
                self.floats[index] = (*map(float, parts), float(span))
                # 两点的值相同时这一段是平的，算出来就是这个点的码；它能用浮点数写准时没有误差，不用重算。
                self.doubt[index] = -1.0 if first == last and Fraction(float(first)) == first else _DOUBT * float(size)
            start = stop + 1

    def exact(self, index: int, moment_ns: int) -> Fraction:
        """某一时刻没有取整的码。

        参数: index (int): 前面那个点的下标；moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。返回: Fraction。异常: 无。
        """
        first, rise, left, right, common = self.whole[index]
        span, passed = self.spans[index], moment_ns - int(self.times[index])
        rest = span - passed
        # 类说明里的算式乘以S的三次方，全部是整数。
        numerator = first * span**3 + rise * passed**2 * (3 * span - 2 * passed) + left * passed * rest**2 - right * passed**2 * rest
        return Fraction(numerator, common * span**3)

    def codes(self, at: np.ndarray, moments: np.ndarray) -> tuple:
        """整批算出各帧取整后的码：先用浮点数，离半格近得分不清的帧再按有理数重算。

        参数: at (np.ndarray): 各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。
        返回: (码, 取整误差（码，float64）, 误差本身可能差多少（float64，按有理数重算过的帧与平的一段为0）)，与at等长；
            码为int64，有放不进int64的码时为Python整数，还没有核对范围。异常: 无。
        """
        first, rise, left, right, span = self.floats[at].T
        share = (moments - self.times[at]) / span
        rest = 1.0 - share
        values = first + rise * share * share * (3.0 - 2.0 * share) + left * share * rest * rest - right * share * share * rest
        nearest = np.rint(values)
        errors, loose = np.abs(values - nearest), np.maximum(self.doubt[at], 0.0)
        unsure = np.flatnonzero(errors >= 0.5 - self.doubt[at])
        nearest[unsure] = 0.0
        codes = nearest.astype(np.int64)
        if unsure.size:
            exact = [self.exact(int(at[row]), int(moments[row])) for row in unsure.tolist()]
            rounded = [round(value) for value in exact]  # 分数的round恰好半格取偶数。
            if max(map(abs, rounded)) >= _INT64:
                codes = codes.astype(object)
            codes[unsure] = rounded
            errors[unsure], loose[unsure] = [float(abs(value - code)) for value, code in zip(exact, rounded)], 0.0
        return codes, errors, loose

    def fractions(self, at: np.ndarray, moments: np.ndarray) -> tuple:
        """整批算出各帧没有取整的码，写成分数；全程用Python整数，算式与exact相同。参数: at (np.ndarray)、moments (np.ndarray): 见codes。
        返回: (分子, 分母)，与at等长，都是Python整数。异常: 无。"""
        rows = at.tolist()
        first, rise, left, right, common, span = (np.array(item, dtype=object) for item in zip(*((*self.whole[row], self.spans[row]) for row in rows)))
        passed = moments.astype(object) - self.times[at].astype(object)
        rest, cube = span - passed, span**3
        return first * cube + rise * passed**2 * (3 * span - 2 * passed) + left * passed * rest**2 - right * passed**2 * rest, common * cube


def _slopes(times: tuple, codes: list) -> list:
    """一段里各点的斜率（保形分段三次，Fritsch–Carlson）。

    参数: times (tuple): 这一段各点的时刻（纳秒，严格递增），至少两个；codes (list): 各点没有取整的码（Fraction），与times等长。
    返回: 各点的斜率（码每纳秒，Fraction）的列表，与times等长。异常: 无。
    公式（方案第十五节第7小节）: 只有两个点时都等于这两点连线的斜率，曲线就是直线。中间的点：两边连线一升一降或有一边是平的时取0，
        否则取两边连线斜率的加权调和平均，权为2×后一段长＋前一段长、后一段长＋2×前一段长。两端的点见_end_slope。
    """
    spans = [later - earlier for earlier, later in zip(times, times[1:])]
    rates = [(later - earlier) / span for earlier, later, span in zip(codes, codes[1:], spans)]
    if len(rates) == 1:
        return [rates[0], rates[0]]
    result = [_end_slope(spans[0], spans[1], rates[0], rates[1])]
    for before, after, left, right in zip(spans, spans[1:], rates, rates[1:]):
        if left * right <= 0:
            result.append(Fraction(0))
            continue
        first, second = 2 * after + before, after + 2 * before
        result.append((first + second) / (first / left + second / right))
    return result + [_end_slope(spans[-1], spans[-2], rates[-1], rates[-2])]


def _end_slope(near: int, far: int, rate: Fraction, next_rate: Fraction) -> Fraction:
    """一段里第一个点或最后一个点的斜率。

    参数: near (int): 挨着这个点的那一小段的纳秒数；far (int): 再往里一小段的纳秒数；rate (Fraction): 挨着这个点的连线斜率；
        next_rate (Fraction): 再往里一小段的连线斜率。
    返回: Fraction。异常: 无。
    公式: 先按三个点的抛物线估出斜率；与挨着的连线方向不同时取0；两小段一升一降而估出的斜率超过挨着的连线的3倍时取3倍，
        这样曲线不会超出这两个点的值。
    """
    slope = ((2 * near + far) * rate - near * next_rate) / (near + far)
    if slope * rate <= 0:
        return Fraction(0)
    if rate * next_rate <= 0 and abs(slope) > 3 * abs(rate):
        return 3 * rate
    return slope


class PointsEdit:
    """一条按表取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批取值、写进数据字节，不再查DBC。

    与FrameEdit（定值）并列：layout、needed_bytes、selectors、mask、text的含义相同，供重叠检查、校正检查与套用共用。
    不变量: 各数组与points.times等长（n个点，取值文件的列可以是0个）；构造后不变，计数记在调用方给的PointsStats里。
    """

    __slots__ = ('layout',  # 信号的位版式。
                 'points',  # 取值表（ValuePoints）。
                 'limits',  # 能写哪些码（_Limits）；字节串位置为None。
                 'strings',  # 字节串位置用到的各串字节，uint8，形状(串数, 字节数)；不是字节串时为None。
                 'change',  # 与原值相加、相乘的做法（frame_edit_apply.Change）；替换时为None。
                 'exact',  # 各点的物理值(分子数组, 公分母)，只在相加、相乘时有；替换时为None。
                 'needed_bytes',  # 帧至少要有几个字节才放得下这个信号。
                 'selectors',  # 多路复用各层，与FrameEdit.selectors相同。
                 'parts',  # 信号占的各个字节：((字节序号, 字节内最低位, 位数, 这几位在码里从第几位起), ...)。
                 'mask',  # 信号在64字节帧里所占的位，big-endian整数（第0字节在最高位）。
                 'times',  # 各点的时刻，int64纳秒，形状(n,)。
                 'blank',  # 是不是空点，bool，形状(n,)。
                 'codes',  # 各点写入的码，形状(n,)：int64；无符号64位信号为Python整数；浮点信号为float64；字节串为在strings里的序号。空点为0。
                 'clamped',  # 点本身是不是被饱和过，bool，形状(n,)。
                 'errors',  # 点本身的取整误差（码），float64，形状(n,)；饱和过的点、空点与浮点信号为0。
                 'joined',  # 这个点到下一个点之间是不是连着直线或曲线，bool，形状(n,)。
                 'between',  # 两点之间怎样取值：_Lines（直线）或_Curves（平滑曲线）；没有连着的点时为None。
                 'first',  # 第一个有值的点的下标（hold时表前用它的值）；没有有值的点时为0。
                 'counted')  # 数“没用上的点”时算不算这个点，bool，形状(n,)。

    def __init__(self, layout: 'SignalLayout', points: ValuePoints, limits: '_Limits | None', codes: np.ndarray, errors: np.ndarray, clamped: np.ndarray,
                 numerators: np.ndarray, denominator: int, strings: tuple = (), change: 'Change | None' = None) -> None:
        """备好写出时要用的数组。

        参数: layout (SignalLayout): 位版式；points (ValuePoints): 取值表；limits (_Limits | None): 能写哪些码，字节串位置为None；codes (np.ndarray): 各点写入的码；
            errors (np.ndarray): 各点的取整误差；clamped (np.ndarray): 各点是不是被饱和过；numerators (np.ndarray): 各点没有取整的码乘以denominator；
            denominator (int): 公分母；strings (tuple): 字节串位置用到的各串字节（bytes），长度都是byte_count；change (Change | None): 与原值相加、相乘的做法，
            给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。返回: None。异常: 无。
        """
        self.layout, self.points, self.limits = layout, points, limits
        self.strings = np.frombuffer(b''.join(strings), dtype=np.uint8).reshape(len(strings), layout.bits.byte_count) if layout.is_bytes else None
        self.change, self.exact = change, None if change is None else (numerators, denominator)
        self.parts, self.needed_bytes, self.mask, self.selectors = _placement(layout)
        self.times, self.blank, self.codes, self.errors, self.clamped = points.times, points.blank, codes, errors, clamped
        count, valued = points.times.size, np.flatnonzero(~points.blank)
        self.first = int(valued[0]) if valued.size else 0
        # 连着的两个点：这个点与下一个点都有值，而且不在同一时刻（同一时刻的两个点是跳变，中间不连）。
        later = np.append(self.times[1:] > self.times[:-1], False)[:count]
        following = np.append(~self.blank[1:], False)[:count]
        self.joined = later & following & ~self.blank & (points.connect != 'previous')
        self.between = None
        if self.joined.any() and points.connect == 'linear':
            self.between = _Lines(self.times, numerators, denominator)
        elif self.joined.any():
            exact = [Fraction(item, denominator) for item in numerators.tolist()]
            self.between = _Curves(tuple(self.times.tolist()), exact, self.joined.tolist())
        # 同一时刻两个点里的前一个，如果又不是某一段的终点，那一刻已按后一个点算，本来就不会被用到，不算“没用上”；空点也不算。
        ends = np.append(False, self.joined[:-1])[:count]
        self.counted = ~self.blank & (np.append(later[:-1], True)[:count] | ends)

    @property
    def source(self) -> ValuePoints:
        """取值来源，与WaveEdit.source同名，供FrameEditSet共用。参数: 无。返回: ValuePoints。异常: 无。"""
        return self.points

    def text(self, place: bool = True) -> str:
        """写一句取值来源与所占的位。参数: place (bool): False时不写位置（位段的位置已写在信号部分）。返回: 英文，见ValuePoints.text。异常: 无。"""
        text = self.points.text() if self.change is None else self.change.lead(self.points.text())
        return text + (', ' + self.layout.place_text() if place else '')

    def apply_rows(self, block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'PointsStats') -> np.ndarray:
        """给一组帧各取一个值，写进它们的数据字节（原位改block），累计计数。

        参数:
            block (np.ndarray): 数据字节(N, 64)，uint8；只改rows里要写的帧上这个信号所占的位。
            rows (np.ndarray): 要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。
            moments (np.ndarray): 各帧的时刻，已换成表里的口径（ValuePoints.moments），int64纳秒，形状(N,)。
            number (int): 第几条改写（从1起），报错时用。
            stats (PointsStats): 这一条改写按表取值的计数。
        返回: 写了值的帧，bool，形状(N,)；表以外与空点之后的帧、相加相乘时原值无效、超出范围的帧不在里面。
        异常: ValueError为overflow是error而两点之间算出的码、相加相乘的新码不能写（写出第几条、哪个时刻、算出的值与允许的范围）。
        """
        if not self.times.size:
            # 取值文件的一列一行也没有：没有表的范围，这些帧都在表以外。
            stats.outside += int(rows.sum())
            return np.zeros(rows.size, dtype=bool)
        places = np.flatnonzero(rows)
        shown = moments[places]  # 重复时查表用换到第一遍里的时刻，报错仍写这一帧原来的时刻。
        moments = self.points.fold(shown)
        # 每帧找时刻不晚于它的最后一个点；同一时刻两个点时取后一个。早于第一个点的得-1，hold时改用第一个有值的点。
        at = np.searchsorted(self.times, moments, side='right') - 1
        early = at < 0
        outside = early | (moments > self.times[-1]) if self.points.outside == 'keep' else np.zeros(places.size, dtype=bool)
        at[early] = self.first
        blank = self.blank[at] & ~outside
        kept = ~(outside | blank)
        stats.outside += int(outside.sum())
        stats.empty += int(blank.sum())
        written = np.zeros(rows.size, dtype=bool)
        if not kept.any():
            return written
        places, at, moments, shown, early = places[kept], at[kept], moments[kept], shown[kept], early[kept]
        if self.change is not None:
            original, good = self.change.read(block, places, stats)
            if not good.any():
                return written
            original, places, at, moments, shown, early = original[good], places[good], at[good], moments[good], shown[good], early[good]
        written[places] = True
        # 分成两种：直接用点的码的帧，与落在连着的两点中间（不含两端）的帧。
        middle = self.joined[at] & (moments > self.times[at]) & ~early
        codes, cut = self.codes[at], self.clamped[at]
        stats.used[at] = True
        error = float(self.errors[at[~middle]].max(initial=0.0))
        if middle.any():
            stats.used[at[middle] + 1] = True
            if self.points.connect == 'smooth':
                # 曲线在两端的斜率还由同一段里再往外的一个点决定，去掉它结果会变，也算用上；最后一个点的joined总是False，下标-1因此不会误记。
                before, after = at[middle] - 1, at[middle] + 1
                stats.used[before[self.joined[before]]] = True
                stats.used[after[self.joined[after]] + 1] = True
        if self.change is not None:
            codes, cut, error = self.change.codes(original, *self._fractions(at, moments, middle), shown, self.points.dated, self.points.origin, number, 'points')
        elif middle.any():
            codes[middle], cut[middle], worst = self._middle(at[middle], moments[middle], shown[middle], number)
            error = max(error, worst)
        stats.clamped += int(cut.sum())
        stats.note(self.layout, codes, error)
        self._place(block, places, codes)
        return written

    def _fractions(self, at: np.ndarray, moments: np.ndarray, middle: np.ndarray) -> tuple:
        """相加、相乘时各帧取到的物理值，写成分数。

        参数: at (np.ndarray): 各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒（重复时已换到第一遍里）；
            middle (np.ndarray): 是不是落在连着的两点中间，bool。
        返回: (分子, 分母)，与at等长，int64或Python整数。异常: 无。
        """
        numerators, denominator = self.exact
        above, below = numerators[at], np.full(at.size, denominator, dtype=np.int64 if denominator < _INT64 else object)
        if middle.any():
            inner, under = self.between.fractions(at[middle], moments[middle])
            if inner.dtype == object or under.dtype == object:
                above, below = above.astype(object), below.astype(object)
            above[middle], below[middle] = inner, under
        return above, below

    def _middle(self, at: np.ndarray, moments: np.ndarray, shown: np.ndarray, number: int) -> tuple:
        """算出落在连着的两点中间的各帧写入的码，越界的按overflow处理。

        参数: at (np.ndarray): 各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻（纳秒，口径与times相同，重复时已换到第一遍里），
            在这个点与下一个点之间，不含两端；shown (np.ndarray): 各帧没有换到第一遍里的时刻，报错时写它；number (int): 第几条改写（从1起），报错时用。
        返回: (码, 是不是被饱和过, 没饱和的帧里最大的取整误差（码）)；前两项与at等长。
        异常: ValueError见apply_rows。
        """
        def exact(row: int) -> Fraction:
            """第row帧没有取整的码。参数: row (int): 在at、moments里的下标。返回: Fraction。异常: 无。"""
            return self.between.exact(int(at[row]), int(moments[row]))
        if self.layout.is_float:
            # 两端都在范围里时中间不会越界；overflow为clamp时两端可以越界，这里饱和。
            return *fit_floats(self.layout, self.limits, [exact(row) for row in range(at.size)], shown, 'clamp', None), 0.0
        codes, errors, loose = self.between.codes(at, moments)
        codes, cut = fit_codes(self.limits, codes, exact, shown, self.points.overflow, self.codes.dtype,
                               lambda row: overflow_text(self.layout, self.limits, exact(row), int(shown[row]), self.points.dated, self.points.origin, number,
                                                         'points give', 'points'))
        errors[cut] = loose[cut] = 0.0
        # 最大的取整误差要给出精确的数：误差带着浮点尾数、又可能是最大的那几帧按有理数重算（其余的帧一定比最大的小）。
        close = np.flatnonzero((loose > 0) & (errors + loose >= (errors - loose).max()))
        errors[close] = [float(abs(exact(row) - int(codes[row]))) for row in close.tolist()]
        return codes, cut, float(errors.max(initial=0.0))

    def _place(self, block: np.ndarray, places: np.ndarray, codes: np.ndarray) -> None:
        """把各帧的码按位写进数据字节（原位改block）；字节串按序号取出那一串，整段换掉。

        参数: block (np.ndarray): 数据字节(N, 64)，uint8；places (np.ndarray): 要写的行号；codes (np.ndarray): 与places等长的码。
        返回: None。异常: 无。
        """
        if self.strings is not None:
            block[places, self.layout.bits.first:self.needed_bytes] = self.strings[codes]
            return
        place_codes(self.layout, self.parts, block, places, codes)


def fit_codes(limits: _Limits, codes: np.ndarray, exact: 'Callable[[int], Fraction]', shown: np.ndarray, overflow: str, dtype: object,
              problem: 'Callable[[int], str]') -> tuple:
    """核对算出来的码能不能写，不能写的按overflow处理；取值表与波形共用。

    参数: limits (_Limits): 能写哪些码；codes (np.ndarray): 取整后的码，int64或Python整数；exact (Callable[[int], Fraction]): 给出第几帧没有取整的码；
        shown (np.ndarray): 各帧的时刻，int64纳秒，定先报哪一帧用；overflow (str): 'error'或'clamp'；dtype (object): 码最后的数组类型；
        problem (Callable[[int], str]): 给出第几帧不能写时的说明。
    返回: (码，dtype类型; 是不是被饱和过，bool)，都与codes等长。异常: ValueError为overflow是error而有码不能写。
    """
    fine = _within(codes, limits.spans)
    if fine.all():
        return codes.astype(dtype), ~fine
    wrong = np.flatnonzero(~fine)
    if overflow == 'error':
        # 报出时刻最早的一帧，写出先后不同的几段帧里结果相同。
        raise ValueError(problem(int(wrong[np.argmin(shown[wrong])])))
    # 饱和的码一定在信号的位数以内；先换成最后的数组类型再写，免得算出的码放不进int64。
    codes = np.where(fine, codes, 0).astype(dtype)
    codes[wrong] = [limits.nearest(exact(row)) for row in wrong.tolist()]
    return codes, ~fine


def fit_floats(layout: 'SignalLayout', limits: _Limits, values: list, shown: np.ndarray, overflow: str, problem: 'Callable[[int], str] | None') -> tuple:
    """IEEE浮点信号写入的值：取最近的单精度或双精度浮点数，不取整；越界的按overflow处理。取值表、波形与相加相乘共用。

    参数: layout (SignalLayout): 位版式；limits (_Limits): 能写的范围；values (list): 各帧算出的值（Fraction）；shown (np.ndarray): 各帧的时刻，int64纳秒，
        定先报哪一帧用；overflow (str): 'error'或'clamp'；problem (Callable[[int], str] | None): 给出第几帧不能写时的说明，clamp时不用。
    返回: (值，float64; 是不是被饱和过，bool)，都与values等长。异常: ValueError为overflow是error而有值超出范围。
    """
    cut = np.array([not limits.low <= value <= limits.high for value in values], dtype=bool)
    if cut.any() and overflow == 'error':
        wrong = np.flatnonzero(cut)
        raise ValueError(problem(int(wrong[np.argmin(shown[wrong])])))
    codes = [_nearest_float(limits.nearest(value) if bad else value, layout.length) for value, bad in zip(values, cut.tolist())]
    return np.array(codes, dtype=np.float64), cut


def overflow_text(layout: 'SignalLayout', limits: _Limits, exact: Fraction, moment_ns: int, dated: bool, origin: str, number: int, what: str, key: str) -> str:
    """运行中算出的值不能写时的报错。

    参数: layout (SignalLayout): 位版式；limits (_Limits): 能写哪些码；exact (Fraction): 算出的码（没有取整）；moment_ns (int): 这一帧的时刻
        （纳秒，表里的口径，重复时没有换到第一遍里）；dated (bool): 时刻是不是日期时间；origin (str): 时刻从哪里算起；number (int): 第几条改写（从1起）；
        what (str): 谁算出的，例如'points give'；key (str): 该改配置里的哪一项，例如'points'。
    返回: 英文，写出第几条改写、哪个时刻、算出的值与允许的范围。异常: 无。
    """
    unit = f' {layout.unit}' if layout.unit else ''
    allowed = ', '.join(f'{first}' if first == last else f'{first} to {last}' for first, last in limits.spans) or 'none'
    begin = _AFTER_WORDS[origin]
    return (f'edit {number}: at {_time_text(moment_ns, dated)}{begin} the {what} {_short(_physical(layout, exact))}{unit} '
            f'(code {round(exact)}), which {limits.problem(exact)}; the codes that can be written are {allowed}. '
            f'Correct the {key}, or write overflow: clamp to write the nearest one')


def place_codes(layout: 'SignalLayout', parts: tuple, block: np.ndarray, places: np.ndarray, codes: np.ndarray) -> None:
    """把各帧的码按位写进数据字节（原位改block）。

    参数: layout (SignalLayout): 位版式；parts (tuple): _parts的结果；block (np.ndarray): 数据字节(N, 64)，uint8；places (np.ndarray): 要写的行号；
        codes (np.ndarray): 与places等长的码。返回: None。异常: 无。
    做法: 码先换成同样位数的无符号位样（负数写补码，浮点数取它的二进制表示），再逐个字节取出属于它的几位，只换掩码里的位。
    """
    full = (1 << layout.length) - 1
    if layout.is_float:
        floating, whole = _FLOATS[layout.length]
        pattern = codes.astype(floating).view(whole).astype(np.uint64)
    elif codes.dtype == object:
        pattern = np.array([code & full for code in codes.tolist()], dtype=np.uint64)
    else:
        pattern = codes.view(np.uint64) & np.uint64(full)
    for index, low, width, position in parts:
        ones = (1 << width) - 1
        piece = ((pattern >> np.uint64(position)) & np.uint64(ones)) << np.uint64(low)
        block[places, index] = (block[places, index] & np.uint8(0xFF ^ (ones << low))) | piece.astype(np.uint8)


def _placement(layout: 'SignalLayout') -> tuple:
    """一条改写在一种位版式上写在哪里，取值表、波形与相加相乘共用。

    参数: layout (SignalLayout): 位版式。
    返回: (占的各个字节，见_parts; 帧至少要有几个字节; 在64字节帧里所占的位，big-endian整数; 多路复用各层，见frame_edit._selectors)。异常: 无。
    """
    parts = _parts(layout)
    mask = sum(((1 << width) - 1) << low << 8 * (MAX_BYTES - 1 - index) for index, low, width, _ in parts)
    return parts, max(index for index, _, _, _ in parts) + 1, mask, _selectors(layout)


def _parts(layout: 'SignalLayout') -> tuple:
    """信号占的各个字节，以及每个字节里的几位是码的哪几位。

    参数: layout (SignalLayout): 位版式。
    返回: ((字节序号, 字节内最低位, 位数, 这几位在码里从第几位起), ...)，从码的最低位排起。异常: 无。
    做法: 占用的字节由layout.occupied给出（与位置说明同一套位号）。它按字节先后列出：little_endian时最前面的字节是
        码的最低几位，big_endian时最后面的字节是码的最低几位。字节串只用到字节序号与位数。
    """
    occupied = layout.occupied()
    result, position = [], 0
    for index, low, high in occupied if layout.byte_order == 'little_endian' else occupied[::-1]:
        result.append((index, low, high - low + 1, position))
        position += high - low + 1
    return tuple(result)


class WrittenValues:
    """一条改写写入过的值：最小、最大与最大取整误差；取值表与波形共用。"""

    __slots__ = ('rounding',  # 最大取整误差：(物理值, 码, 位版式)；还没写过或不记时为None。
                 'lowest',  # 写入过的最小的值：(物理值Fraction, 文字)；还没写过时为None。
                 'highest')  # 写入过的最大的值，写法同lowest。

    def __init__(self) -> None:
        """还没写过任何值。参数: 无。返回: None。异常: 无。"""
        self.rounding = self.lowest = self.highest = None

    def note(self, layout: 'SignalLayout', codes: np.ndarray, error: 'float | None') -> None:
        """记下一批写入的码。

        参数: layout (SignalLayout): 位版式；codes (np.ndarray): 写入的码（至少一个）；error (float | None): 这一批里最大的取整误差（码），None为不记。
        返回: None。异常: 无。
        """
        for code in (codes.min(), codes.max()):
            code = float(code) if layout.is_float else int(code)
            value = _physical(layout, code)
            if self.lowest is None or value < self.lowest[0]:
                self.lowest = (value, _value_text(layout, code))
            if self.highest is None or value > self.highest[0]:
                self.highest = (value, _value_text(layout, code))
        if error is not None and not layout.is_float:
            physical = error * abs(float(layout.factor))
            if self.rounding is None or physical > self.rounding[0]:
                self.rounding = (physical, error, layout)

    def record(self) -> dict:
        """写成记录里的两项。

        参数: 无。
        返回: {'max_rounding': {'value': 物理值, 'code': 码, 'text': 文字}或None, 'written': {'minimum': 物理值, 'maximum': 物理值, 'text': 文字}或None}。
        异常: 无。
        """
        rounding = written = None
        if self.rounding is not None:
            value, code, layout = self.rounding
            # 不到十亿分之一个码的差是浮点计算的尾数（例如正弦恰好落在整码上），按0写，免得读者以为有误差（CAN-TOOLS-04/E3）。
            if code < 1e-9:
                value = code = 0.0
            # 值就是原始码时只写一遍。
            text = f'{code:.6g} code' if layout.physical is not None else f'{value:.6g}' + (f' {layout.unit}' if layout.unit else '') + f' ({code:.6g} code)'
            rounding = {'value': value, 'code': code, 'text': text}
        if self.lowest is not None:
            low, high = self.lowest, self.highest
            written = {'minimum': float(low[0]), 'maximum': float(high[0]), 'text': low[1] if low[0] == high[0] else f'{low[1]} to {high[1]}'}
        return {'max_rounding': rounding, 'written': written}


class PointsStats:
    """一条按表取值的改写在写出时的计数（EditStats之外的几项）。

    outside与empty都算在命中里；clamped、取整误差、写入值的范围与没用上的点不参与求和。一条改写指几种帧时合在一起计。
    """

    __slots__ = ('outside',  # 时刻在表以外、没有改的帧数。
                 'empty',  # 落在空点之后、没有改的帧数。
                 'clamped',  # 写入前被饱和到允许的码的帧数。
                 'invalid',  # 相加、相乘时原值无效、没有改的帧数；替换时为None，不写进记录。
                 'beyond',  # 相加、相乘时原值超出DBC范围、没有改的帧数；替换时为None，不写进记录。
                 'values',  # 写入过的值的范围与最大取整误差（WrittenValues）；字节串时不用。
                 'used',  # 各点有没有帧用过它的值，bool，形状(点数,)；落在连着的两点中间的帧用到这两个点，平滑曲线还用到同一段里两边再往外的一个点。
                 'counted',  # 数“没用上的点”时算不算这个点，与PointsEdit.counted相同。
                 'numeric',  # 表里有没有写成数的值；全是取值表文字或字节串时不写取整误差。
                 'strings',  # 字节串位置用到的各串字节，写成文字，与PointsEdit.strings一一对应；不是字节串时为None。
                 'seen',  # 各串字节有没有写入过，bool，与strings等长；不是字节串时为None。
                 'valued')  # 有值的点数；取值文件的一列没有值时为0，摘要里提醒。

    def __init__(self, edit: PointsEdit) -> None:
        """建立全为0的计数。参数: edit (PointsEdit): 这一条改写的编码（几种帧的取值表相同，给其中一份）。返回: None。异常: 无。"""
        self.outside = self.empty = self.clamped = 0
        self.invalid = self.beyond = None if edit.change is None else 0
        self.values = WrittenValues()
        self.used = np.zeros(edit.times.size, dtype=bool)
        self.counted = edit.counted
        self.numeric = edit.points.numeric
        self.strings = None if edit.strings is None else tuple(bytes_text(row.tobytes()) for row in edit.strings)
        self.seen = None if edit.strings is None else np.zeros(len(self.strings), dtype=bool)
        self.valued = int((~edit.blank).sum())

    def note(self, layout: 'SignalLayout', codes: np.ndarray, error: float) -> None:
        """记下一批写入的码的最小、最大值与最大取整误差；字节串只记写入过哪几串。

        参数: layout (SignalLayout): 位版式；codes (np.ndarray): 写入的码（至少一个）；error (float): 这一批里最大的取整误差（码）。
        返回: None。异常: 无。
        """
        if self.strings is not None:
            self.seen[codes] = True
            return
        self.values.note(layout, codes, error if self.numeric else None)

    def record(self) -> dict:
        """写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

        参数: 无。
        返回: dict：outside_table、empty_point、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding为{'value': 物理值, 'code': 码, 'text': 文字}，没有时为None；
            written为{'minimum': 物理值, 'maximum': 物理值, 'text': 文字}，字节串为{'values': 写入过几个不同的值, 'text': 文字}，一帧都没写时为None；
            points为点数，valued_points为有值的点数，unused_points为没用上的点数。
        异常: 无。
        """
        result = self.values.record()
        if self.strings is not None and self.seen.any():
            # 字节串没有大小，按在表里第一次出现的先后列出写入过的值；不超过8个字节的最多列3个，更长的只列1个。
            values = [text for text, seen in zip(self.strings, self.seen.tolist()) if seen]
            shown = values[:3 if len(values[0]) < 24 else 1]
            more = len(values) - len(shown)
            result['written'] = {'values': len(values), 'text': ', '.join(shown) + (f' and {more} more' if more else '')}
        changing = {} if self.invalid is None else {'original_invalid': self.invalid, 'original_out_of_range': self.beyond}
        return {'outside_table': self.outside, 'empty_point': self.empty, **changing, 'clamped': self.clamped, **result,
                'points': int(self.used.size), 'valued_points': self.valued, 'unused_points': int((self.counted & ~self.used).sum())}
