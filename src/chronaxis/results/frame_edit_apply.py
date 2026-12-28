"""改写报文的相加、相乘（CAN-TOOLS-04/C2，BL-23）：读出帧里原来的值，与取到的值相加或相乘，换成原始码写回去。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第32小节，决定见Docs/Decisions/CAN-TOOLS-04.md第69项。

要解决的问题: 只想把一个量抬高一点、按比例缩小、叠加一段波动时，不必先导出原值再逐点算好写回来。
输入: 一条改写的apply（set、add、multiply）与取到的值——定值（value）、取值表（points、table）或波形（wave），以及各帧的数据字节。
输出: 数据字节里只有这个信号所占的位变成新值的码；并累计原值无效的帧数、饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_apply核对apply的写法；check_numbers核对取到的值是数（文字、字节串只能替换）；
    2. 写出时，Change.read读出各帧这个位置当前的码（前面的改写已经改过的就是改过以后的），原值无效的帧不改；
    3. Change.codes把原码与取到的值合成新的码，取最近的整数（恰好半格取偶数），越界的按overflow处理，再由调用方放回数据字节。
算式: 记原码为c，系数为f，偏移为o，取到的物理值为v。相加的新码＝c＋v÷f；相乘的新码＝c×v＋(o÷f)×(v－1)。两式与“先换成物理值、加或乘、
    再换回码”相同，只是v为0（相加）或1（相乘）时一眼看得出码不变。
精度: 整数信号上全程按分数计算（v写成分子、分母；sine、exp、noise的v是双精度浮点数，照它的二进制值化成分数，恰好相等），所以来源精确时结果与
    逐帧用分数计算的相同。IEEE浮点信号按双精度浮点计算，再取最近的单精度或双精度数。
原值无效: 原码是DBC取值表标为无效的码，或浮点信号里不是有限的数（NaN、无穷大）时，没有可以相加相乘的值，这一帧不改。
原值超出范围（决定第70项）: 原码不是无效码、但在DBC的最小、最大值以外时，多半是DBC没登记的初始值或无效标记，加减乘没有意义，也不改，另计。
    没写范围的DBC信号与按位定位的位置没有这种帧。
约束: 不读报文文件；不改不属于目标信号的任何一位；越界只有写出时才知道，不在检查配置时报。
"""

from fractions import Fraction
from math import copysign, isfinite

import numpy as np

from ..planning.checks import PlanValidationError
from .frame_edit import _check_editable, _shown_name
from .frame_edit_points import (_FLOATS, _INT64, _Limits, _check_clamp, _is_number, _largest, _nearest_whole, _physical, _placement, _plain, _short, _within,
                                WrittenValues, fit_codes, fit_floats, frame_moments, overflow_text, place_codes)

APPLIES = ('set', 'add', 'multiply')  # apply可写的值，第一个是省略时的值。
_FROM = {'add': 'add to the value in the frame, from ', 'multiply': 'multiply the value in the frame, factor from '}  # 说明里怎样写作用方式，后接取值来源。
LARGEST = 10**100  # 取到的值的绝对值不能超过它，免得浮点计算溢出（信号的值不会这么大）。


def read_apply(item: dict, path: str) -> str:
    """核对一条改写的apply。

    参数: item (dict): 这一条改写（键已核对过）；path (str): 它在配置里的位置。返回: 'set'、'add'或'multiply'，没写时为'set'。
    异常: PlanValidationError为不认识的值，或raw（原始码）写了add、multiply。
    """
    where, apply = path + '.apply', item.get('apply', APPLIES[0])
    if type(apply) is not str or apply not in APPLIES:
        other = {'subtract': 'to subtract, write apply: add and negative values', 'divide': 'to divide, write apply: multiply and 1 divided by the value'}
        hint = other.get(apply) if type(apply) is str else None
        raise PlanValidationError(where, f'{apply!r} is not a way to apply a value; it must be set, add or multiply', 'invalid_choice',
                                  hint=hint or 'set replaces the value in the frame, add adds to it, multiply multiplies it')
    if apply != 'set' and 'raw' in item:
        raise PlanValidationError(where, f'raw is the code to write, so it can only replace the code in the frame, not {apply}',
                                  hint='delete apply, or write value (a physical value) instead of raw')
    return apply


def check_numbers(apply: str, layout: 'SignalLayout', value: object, points: 'ValuePoints | None', path: str) -> None:
    """相加、相乘时核对取到的值是数：取值表文字与字节串只能替换。

    参数: apply (str): 'set'、'add'或'multiply'；layout (SignalLayout): 位版式；value (object): 配置里value的值，没写时为None；
        points (ValuePoints | None): 取值表，没写时为None；path (str): 这一条改写在配置里的位置。
    返回: None。异常: PlanValidationError为add、multiply时值是文字，或位置是一串字节（报在apply，说明里写出是哪一个值）。
    """
    if apply == 'set':
        return
    where, only = path + '.apply', f'can only replace what is in the frame, so apply cannot be {apply}'
    if layout.is_bytes:
        raise PlanValidationError(where, f'bytes {only}', hint='delete apply')
    text = value if type(value) is str else points.labels[0] if points is not None and points.labels else None
    if text is not None:
        # 取值文件的一列里有文字时，写出是哪个文件的第几行。
        place = f'{points.column.place(points.marks.tolist().index(0))}: ' if points is not None and points.column is not None else ''
        raise PlanValidationError(where, f'{place}{text!r} is a text, and a text {only}', hint='delete apply, or write the values as numbers')


def read_codes(layout: 'SignalLayout', parts: tuple, block: np.ndarray, places: np.ndarray) -> np.ndarray:
    """按位读出各帧里这个信号当前的码，与frame_edit_points.place_codes相反。

    参数: layout (SignalLayout): 位版式；parts (tuple): frame_edit_points._parts的结果；block (np.ndarray): 数据字节(N, 64)，uint8；
        places (np.ndarray): 要读的行号，这些帧都放得下这个信号。
    返回: 与places等长：int64；无符号64位信号为Python整数；浮点信号为float64。异常: 无。
    """
    pattern = np.zeros(places.size, dtype=np.uint64)
    for index, low, width, position in parts:
        pattern |= ((block[places, index].astype(np.uint64) >> np.uint64(low)) & np.uint64((1 << width) - 1)) << np.uint64(position)
    if layout.is_float:
        floating, whole = _FLOATS[layout.length]
        return pattern.astype(whole).view(floating).astype(np.float64)
    if layout.signed:
        # 补码：把信号的最高位顶到第63位，再按有符号数右移回来，高位自动填上符号。
        spare = 64 - layout.length
        return (pattern << np.uint64(spare)).view(np.int64) >> np.int64(spare)
    return np.array(pattern.tolist(), dtype=object) if layout.length == 64 else pattern.astype(np.int64)


def float_fractions(values: np.ndarray) -> tuple:
    """把双精度浮点数照它的二进制值化成分数，恰好相等。

    参数: values (np.ndarray): float64数组，都是有限的数。返回: (分子，Python整数，与values等长; 公分母，正的int)。异常: 无。
    """
    shares, powers = np.frexp(values)
    # 值＝尾数×2的(指数－53)次方，尾数是53位以内的整数；公分母取需要的最大的2的幂。
    whole, powers = (shares * 2.0**53).astype(np.int64).tolist(), (powers.astype(np.int64) - 53).tolist()
    lowest = min(min(powers, default=0), 0)
    return np.array([number << power - lowest for number, power in zip(whole, powers)], dtype=object), 1 << -lowest


class Change:
    """一条相加或相乘的改写在一种位版式上的做法：读原码、与取到的值合成新码。构造后不变。"""

    __slots__ = ('layout',  # 信号的位版式。
                 'limits',  # 能写哪些码（frame_edit_points._Limits）。
                 'parts',  # 信号占的各个字节，见frame_edit_points._parts。
                 'apply',  # 'add'或'multiply'。
                 'overflow',  # 越界怎么办：'error'或'clamp'。
                 'step',  # 1÷系数（Fraction）：物理值差1，码差多少。
                 'shift',  # 偏移÷系数（Fraction）。
                 'dtype')  # 码的数组类型：int64；无符号64位信号为Python整数；浮点信号为float64。

    def __init__(self, layout: 'SignalLayout', limits: _Limits, parts: tuple, apply: str, overflow: str) -> None:
        """备好换算用的数。参数: layout (SignalLayout): 位版式；limits (_Limits): 能写哪些码；parts (tuple): 信号占的各个字节；apply (str): 'add'或'multiply'；
        overflow (str): 'error'或'clamp'。返回: None。异常: 无。"""
        self.layout, self.limits, self.parts, self.apply, self.overflow = layout, limits, parts, apply, overflow
        self.step = 1 / Fraction(str(layout.factor))
        self.shift = Fraction(str(layout.offset)) * self.step
        self.dtype = np.float64 if layout.is_float else object if not layout.signed and layout.length == 64 else np.int64

    def lead(self, text: str) -> str:
        """把取值来源的说明改成相加、相乘的说法。参数: text (str): 替换时的说明，以'set from '开头。
        返回: 例如'add to the value in the frame, from 2 points (0 s to 2 s, ...)'。异常: 无。"""
        return _FROM[self.apply] + text.removeprefix('set from ')

    def read(self, block: np.ndarray, places: np.ndarray, stats: 'PointsStats | WaveStats | ChangeStats') -> tuple:
        """读出各帧当前的码，指出哪些帧可以改，并累计原值无效与原值超出范围的帧数。

        参数: block (np.ndarray): 数据字节(N, 64)，uint8；places (np.ndarray): 行号；stats (PointsStats | WaveStats | ChangeStats): 这一条改写的计数，
            invalid、beyond加在它上面。
        返回: (码，见read_codes; 原值是不是能写的值，bool)，都与places等长。异常: 无。
        """
        codes = read_codes(self.layout, self.parts, block, places)
        if self.layout.is_float:
            invalid, good = ~np.isfinite(codes), (codes >= float(self.limits.low)) & (codes <= float(self.limits.high))
        else:
            invalid, good = _within(codes, self.limits.invalid), _within(codes, self.limits.spans)
        stats.invalid += int(invalid.sum())
        stats.beyond += int((~good & ~invalid).sum())
        return codes, good

    def codes(self, original: np.ndarray, numerators: np.ndarray, denominators: 'np.ndarray | int', shown: np.ndarray, dated: bool, origin: str, number: int,
              key: str) -> tuple:
        """把原码与取到的物理值合成新的码，越界的按overflow处理。

        参数:
            original (np.ndarray): 各帧的原码（read的结果，都是能写的码），至少一个。
            numerators (np.ndarray): 各帧取到的物理值的分子，int64或Python整数，与original等长。
            denominators (np.ndarray | int): 分母，正整数，一个数或与original等长。
            shown (np.ndarray): 各帧的时刻，int64纳秒，报错时写它；dated (bool): 时刻是不是日期时间；origin (str): 时刻从哪里算起；
            number (int): 第几条改写（从1起）；key (str): 越界时该改配置里的哪一项，例如'points'。
        返回: (码，dtype类型; 是不是被饱和过，bool; 没饱和的帧里最大的取整误差（码）)；前两项与original等长。
        异常: ValueError为overflow是error而有帧的新码不能写（写出第几条、哪个时刻、原值、取到的值、算出的值与允许的范围）。
        """
        value = lambda row: Fraction(int(numerators[row]), int(denominators if type(denominators) is int else denominators[row]))

        def problem(row: int, exact: Fraction) -> str:
            """第row帧不能写时的说明。参数: row (int): 第几帧；exact (Fraction): 算出的码（没有取整）。返回: 英文。异常: 无。"""
            unit = f' {self.layout.unit}' if self.layout.unit else ''
            before = _short(_physical(self.layout, float(original[row]) if self.layout.is_float else int(original[row])))
            words = f'plus {_short(value(row))}{unit}' if self.apply == 'add' else f'times {_short(value(row))}'
            return overflow_text(self.layout, self.limits, exact, int(shown[row]), dated, origin, number, f'value in the frame ({before}{unit}) {words} gives', key)
        if self.layout.is_float:
            return self._floats(original, np.array([float(value(row)) for row in range(original.size)]), shown, problem)
        above, below = self._fractions(original, numerators, denominators)
        exact = lambda row: Fraction(int(above[row]), int(below if type(below) is int else below[row]))
        codes, errors = _nearest_whole(above, below)
        codes, cut = fit_codes(self.limits, codes, exact, shown, self.overflow, self.dtype, lambda row: problem(row, exact(row)))
        errors[cut] = 0.0
        return codes, cut, float(errors.max(initial=0.0))

    def _fractions(self, original: np.ndarray, numerators: np.ndarray, denominators: 'np.ndarray | int') -> tuple:
        """按模块说明里的算式算出没有取整的新码，写成分数。

        参数: original (np.ndarray): 各帧的原码，至少一个；numerators (np.ndarray): 各帧取到的物理值的分子，int64或Python整数，与original等长；
            denominators (np.ndarray | int): 分母，正整数，一个数或与original等长；三项的细则见codes。
        返回: (分子，与original等长; 分母，正整数，一个数或与original等长)；各步放得进时为int64，否则为Python整数。异常: 无。
        """
        most, largest = _largest(numerators), denominators if type(denominators) is int else _largest(denominators)
        codes, slope, shift = _largest(original), self.step, self.shift
        if self.apply == 'add':
            size = (codes + 1) * largest * slope.denominator + most * abs(slope.numerator)
        else:
            size = most * (codes * shift.denominator + abs(shift.numerator)) + (abs(shift.numerator) + shift.denominator) * largest
        # 取整时还要乘4（见_nearest_whole），放不进int64就全程用Python整数。
        if 4 * size >= _INT64 or any(type(item) is np.ndarray and item.dtype == object for item in (original, numerators, denominators)):
            original, numerators = original.astype(object), numerators.astype(object)
            denominators = denominators if type(denominators) is int else denominators.astype(object)
        if self.apply == 'add':
            return original * denominators * slope.denominator + numerators * slope.numerator, denominators * slope.denominator
        return numerators * (original * shift.denominator + shift.numerator) - shift.numerator * denominators, denominators * shift.denominator

    def _floats(self, original: np.ndarray, values: np.ndarray, shown: np.ndarray, problem: 'Callable[[int, Fraction], str]') -> tuple:
        """IEEE浮点信号：按双精度浮点算出新的原始数，取最近的单精度或双精度数。

        参数: original (np.ndarray): 原来的原始数，float64；values (np.ndarray): 取到的物理值，float64；shown (np.ndarray): 各帧的时刻，int64纳秒；
            problem (Callable[[int, Fraction], str]): 第几帧不能写时的说明。
        返回: 见codes，取整误差总是0.0。异常: ValueError见codes。
        """
        with np.errstate(over='ignore'):
            scaled = original + values / float(self.layout.factor) if self.apply == 'add' else original * values + float(self.shift) * (values - 1.0)
        # 溢出成无穷大的换成一个大过任何浮点数的数，照越界处理。
        exact = [Fraction(item) if isfinite(item) else Fraction(int(copysign(1, item)) * 10**400) for item in scaled.tolist()]
        codes, cut = fit_floats(self.layout, self.limits, exact, shown, self.overflow, lambda row: problem(row, exact[row]))
        # 数值没变的照原样写回，免得把－0.0写成0.0。
        return np.where(codes == original, original, codes), cut, 0.0


class ValueEdit:
    """一条定值相加、相乘的改写（value加apply: add或multiply）在一种位版式上的编码结果。

    与PointsEdit、WaveEdit并列：layout、needed_bytes、selectors、mask、text、source、apply_rows的含义相同。构造后不变，计数记在调用方给的ChangeStats里。
    """

    __slots__ = ('layout',  # 信号的位版式。
                 'value',  # 相加或相乘的物理值（Fraction）。
                 'change',  # 怎样与原值合成（Change）。
                 'parts',  # 信号占的各个字节，见frame_edit_points._parts。
                 'needed_bytes',  # 帧至少要有几个字节才放得下这个信号。
                 'mask',  # 信号在64字节帧里所占的位，big-endian整数（第0字节在最高位）。
                 'selectors')  # 多路复用各层，与FrameEdit.selectors相同。

    origin = 'file'  # 定值与时刻无关，只在报错时写离日期行多久。

    def __init__(self, layout: 'SignalLayout', value: Fraction, limits: _Limits, apply: str, overflow: str) -> None:
        """备好写出时要用的数。参数: layout (SignalLayout): 位版式；value (Fraction): 物理值；limits (_Limits): 能写哪些码；apply (str): 'add'或'multiply'；
        overflow (str): 'error'或'clamp'。返回: None。异常: 无。"""
        self.layout, self.value = layout, value
        self.parts, self.needed_bytes, self.mask, self.selectors = _placement(layout)
        self.change = Change(layout, limits, self.parts, apply, overflow)

    @property
    def source(self) -> 'ValueEdit':
        """给出时刻的对象（定值只在报错时写时刻），与PointsEdit.source同名。参数: 无。返回: 自己。异常: 无。"""
        return self

    def moments(self, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray:
        """各帧离这次写出的日期行多久，报错时写它。

        参数: analysis_ns (np.ndarray): 各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；
            origin_ns (int): 秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray | None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见frame_edit_points.ValuePoints.moments。
        返回: int64数组，与output_ns等长。异常: 无。"""
        return frame_moments('file', False, analysis_ns, output_ns, origin_ns, begins)

    def text(self, place: bool = True) -> str:
        """写一句加多少或乘多少与所占的位。参数: place (bool): False时不写位置（位段的位置已写在信号部分）。
        返回: 英文，例如'add 5 V to the value in the frame, bytes 0-1, little_endian, unsigned'、'multiply the value in the frame by 1.1'。异常: 无。"""
        unit = f' {self.layout.unit}' if self.layout.unit else ''
        text = f'add {_plain(self.value)}{unit} to the value in the frame' if self.change.apply == 'add' else f'multiply the value in the frame by {_plain(self.value)}'
        return text + (', values out of range clamped' if self.change.overflow == 'clamp' else '') + (', ' + self.layout.place_text() if place else '')

    def apply_rows(self, block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'ChangeStats') -> np.ndarray:
        """给一组帧的原值加上或乘上定值，写进它们的数据字节（原位改block），累计计数。

        参数: block (np.ndarray): 数据字节(N, 64)，uint8；rows (np.ndarray): 要改的帧，bool，形状(N,)；moments (np.ndarray): 各帧的时刻，int64纳秒；
            number (int): 第几条改写（从1起），报错时用；stats (ChangeStats): 这一条改写的计数。
        返回: 写了值的帧，bool，形状(N,)；原值无效、超出范围的帧不在里面。异常: ValueError见Change.codes。
        """
        places, written = np.flatnonzero(rows), np.zeros(rows.size, dtype=bool)
        original, good = self.change.read(block, places, stats)
        if not good.any():
            return written
        places, original = places[good], original[good]
        written[places] = True
        numerator = np.full(places.size, self.value.numerator, dtype=np.int64 if abs(self.value.numerator) < _INT64 else object)
        codes, cut, error = self.change.codes(original, numerator, self.value.denominator, moments[places], False, 'file', number, 'value')
        stats.clamped += int(cut.sum())
        stats.values.note(self.layout, codes, error)
        place_codes(self.layout, self.parts, block, places, codes)
        return written


def encode_value(layout: 'SignalLayout', value: object, apply: str, overflow: str, where: str, message: 'str | None' = None) -> ValueEdit:
    """把定值相加、相乘编到一种位版式上。结果不要求恰好落在一个码上，也不在这里查范围（要看原值，写出时才知道）。

    参数: layout (SignalLayout): 信号的位版式（不是字节串，见check_numbers）；value (object): 配置里value的值；apply (str): 'add'或'multiply'；
        overflow (str): 'error'或'clamp'；where (str): 这一条改写在配置里的位置；message (str | None): 信号所在的DBC报文名，只用于报错的说明。
    返回: ValueEdit。异常: PlanValidationError为value不是有限的数或太大、是多路选择信号，或overflow为clamp时没有可写的码。
    """
    name = _shown_name(layout)
    _check_editable(layout, name, where, message)
    if not _is_number(value):
        raise PlanValidationError(where + '.value', 'value must be a number', hint=f'for example value: 5, to {"add 5 to" if apply == "add" else "multiply by 5"}')
    number = Fraction(str(value))
    if abs(number) > LARGEST:
        raise PlanValidationError(where + '.value', 'value is too large')
    limits = _Limits(layout)
    _check_clamp(limits, name, overflow, where)
    return ValueEdit(layout, number, limits, apply, overflow)


class ChangeStats:
    """一条定值相加、相乘的改写在写出时的计数（EditStats之外的几项）。invalid、beyond算在命中里；其余几项不参与求和。"""

    __slots__ = ('invalid',  # 原值无效、没有改的帧数。
                 'beyond',  # 原值超出DBC范围、没有改的帧数。
                 'clamped',  # 写入前被饱和到允许的码的帧数。
                 'values')  # 写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。

    def __init__(self) -> None:
        """建立全为0的计数。参数: 无。返回: None。异常: 无。"""
        self.invalid = self.beyond = self.clamped = 0
        self.values = WrittenValues()

    def record(self) -> dict:
        """写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

        参数: 无。返回: dict：original_invalid、original_out_of_range、clamped为帧数；max_rounding、written见frame_edit_points.WrittenValues.record。异常: 无。
        """
        return {'original_invalid': self.invalid, 'original_out_of_range': self.beyond, 'clamped': self.clamped, **self.values.record()}
