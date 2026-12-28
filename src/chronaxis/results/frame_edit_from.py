"""改写报文的值取自分析里别的信号或派生量（CAN-TOOLS-04/D2，BL-23）：核对from、换算单位、查文字、换成原始码写回去。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第38小节，决定见Docs/Decisions/CAN-TOOLS-04.md第74项。

要解决的问题: 要写进报文的值已经在分析里算得出来（例如“电压减100”，或另一份信号表里的设定值）时，不必先导出成取值文件再写回来。
输入: 分析配置里一条改写的from（信号或派生量的名字）与它的overflow、apply；写出时各帧那一刻这个名字的值（execution.record_edit_values按分析时间查出）。
输出: 数据字节里只有目标位置所占的位变成新值的码；并累计来源没有值的帧数、饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_from核对名字、类型、不能同写的键，编译成与规则、计算项相同的静态表达式（分析读取时据此记下它的值）；
    2. encode_from按目标的位版式定下单位怎样换、文字对应哪个码；
    3. FromEdit.apply_rows把各帧取到的值换成码：数当作目标位置的物理值，取最近的码（恰好半格取偶数），越界的按overflow处理；文字查目标的文字。
取值的口径: 一帧用这一刻（含这一刻的更新）名字的值，照常保持、受有效期约束；没有有效值的帧不改，单独计数。都按原文件的值计算，改写不会反过来影响它。
单位: 来源与目标都有已知单位时，按表达式自动换算用的同一张表（core.unit_registry）换成目标的单位，换不了的在检查配置时报错；有一边没有单位或单位未知时
    按原数写。apply为multiply时来源只是一个倍数，不换算。apply为add而目标是绝对温度（degC等）时，按表达式的规则只能加温差，或单位相同的数。写了values: raw时
    来源的数就是码，也不换算（CAN-TOOLS-04/B4）。
精度: 整数按整数算；浮点数按它的最短十进制写法化成分数（与value写数同一口径），全程用分数计算。分析里的浮点运算会带来极小的误差（例如4012×0.1得
    401.20000000000005），离整数码或半格不到百万分之一个码时按正好落在那里算，恰好半格的取舍与取整误差才不受它影响。
约束: 不读报文文件；不改不属于目标位置的任何一位。
"""

from dataclasses import dataclass, replace
from fractions import Fraction

import numpy as np

from ..core.types import SignalDType
from ..core.unit_registry import Unit, conversion, resolve_unit
from ..planning.checks import PlanValidationError
from .frame_edit import _check_editable, _code_range, _shown_name
from .frame_edit_points import (WrittenValues, _check_clamp, _Limits, _placement, _time_text, fit_codes, fit_floats, frame_moments, overflow_text, place_codes,
                                read_options)

_TIMED = ('origin', 'connect', 'outside', 'repeat', 'period')  # 只对时间表有意义、不能与from同写的键。
_KIND_WORDS = {'signal': 'signal', 'derived': 'derived item'}  # 说明与报错里怎样称呼这两种名字。
_NOISE = Fraction(1, 10**6)  # 浮点来源算出的码离整数或半格不到这么多时，差的是浮点运算的误差，按正好落在那里算。


@dataclass(frozen=True)
class SignalValue:
    """一条改写的from：值取自分析里的哪个信号或派生量。

    不变量: expression的结果是数或枚举文字，不是真假值。
    """

    where: str  # from在配置里的位置，例如'$.outputs.can_frames.edits[0].from'。
    name: str  # 信号或派生量的名字。
    kind: str  # 'signal'或'derived'。
    expression: 'StaticExpression'  # 编译好的表达式，正文就是name；分析读取时按它记下各时刻的值。
    overflow: str  # 越界怎么办：'error'报错，'clamp'取最近的允许的码。

    @property
    def origin(self) -> str:
        """时刻从哪里算起（与ValuePoints、Wave同名，供FrameEditSet共用）；按分析时间取值，这里只供报错写时刻。参数: 无。返回: 'file'。异常: 无。"""
        return 'file'

    @property
    def dated(self) -> bool:
        """时刻是不是写成日期时间（与ValuePoints同名）；from不写时刻，总是False。参数: 无。返回: bool。异常: 无。"""
        return False

    @property
    def labels(self) -> tuple:
        """值是文字时，可能给出的各段文字（取到的值是它们的序号）；值是数时为空元组。参数: 无。返回: str元组。异常: 无。"""
        return self.expression.root.labels if self.expression.root.dtype is SignalDType.ENUM else ()

    @property
    def words(self) -> str:
        """说明与报错里怎样称呼它。参数: 无。返回: 例如'signal mode'、'derived item lowered'。异常: 无。"""
        return f'{_KIND_WORDS[self.kind]} {self.name}'

    def moments(self, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray:
        """各帧离这次写出的日期行多久，报错时写它。

        参数: analysis_ns (np.ndarray): 各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；
            origin_ns (int): 秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray | None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见frame_edit_points.ValuePoints.moments。
        返回: int64数组，与output_ns等长。异常: 无。"""
        return frame_moments('file', False, analysis_ns, output_ns, origin_ns, begins)


def check_from_keys(item: dict, path: str, analysis: bool) -> None:
    """核对写了from的一条改写没有写不能同写的键（先于别的核对，免得先报出不相干的原因）。

    参数: item (dict): 这一条改写，写了from；path (str): 它在配置里的位置；analysis (bool): True为分析配置，False为转换配置。
    返回: None。异常: PlanValidationError为转换配置写了from（没有信号定义）、与别的取值来源同写，或写了只对时间表有意义的键。
    """
    where = path + '.from'
    if not analysis:
        raise PlanValidationError(where, 'from takes the value of a signal or derived item of an analysis, and a conversion config defines none',
                                  hint='write the values in a file and use table; or write the edit in an analysis config and run chronaxis run')
    other = next((key for key in ('value', 'raw', 'points', 'wave', 'table', 'columns', 'signals') if key in item), None)
    if other is not None:
        raise PlanValidationError(where, f'write one of value, raw, points, table, wave and from, not both {other} and from', hint=f'delete {other} or from')
    extra = next((key for key in _TIMED if key in item), None)
    if extra is not None:
        raise PlanValidationError(f'{path}.{extra}', f'{extra} is only used with values that change over a time table; from takes the value of a signal at the time of each frame',
                                  hint=f'delete {extra}; to edit only while a condition holds, write when: {{rule: its name}}')


def read_from(item: dict, path: str, context: 'EditContext', apply: str) -> SignalValue:
    """核对from写的名字，编译成表达式。

    参数: item (dict): 这一条改写，写了from（不能同写的键已核对过）；path (str): 它在配置里的位置；context (EditContext): 计划内容；
        apply (str): 'set'、'add'或'multiply'。
    返回: SignalValue。
    异常: PlanValidationError为名字不是signals里的信号或derived里的派生量（规则、窗口另外指出）、与被导出的来源没有共同的时间基准、
        结果是真假值，或结果是文字却要相加、相乘；那个信号或派生量本身写错时只说依赖它，不另报名字不存在。
    """
    from ..planning.diagnostic_collection import require_expression_dependencies
    where, name = path + '.from', item['from']
    require_expression_dependencies(name, where, ())
    kind = None if type(name) is not str else 'signal' if name in context.signals else 'derived' if name in context.derived else None
    if kind is None:
        other = 'rule' if name in context.rules else 'window' if name in context.windows else None
        reason = f'{name!r} is a {other}, which has no value to write' if other else f'{name!r} is not a signal or derived item of this config'
        advice = f'to edit only during its activities, write when: {{{other}: {name}}}; ' if other else ''
        raise PlanValidationError(where, reason, 'invalid_reference',
                                  hint=advice + 'from takes one of these names: ' + ', '.join((*context.signals, *context.derived)))
    expression = context.value(name, where)
    value = SignalValue(where, name, kind, expression, read_options(item, path)['overflow'])
    if expression.root.dtype is SignalDType.BOOL:
        raise PlanValidationError(where, f'{value.words} is true or false, and a frame position holds a number',
                                  hint=f'define a derived item with expr: where({name}, 1, 0), and write its name in from')
    if value.labels and apply != 'set':
        raise PlanValidationError(path + '.apply', f'{value.words} gives texts, and a text can only replace what is in the frame, so apply cannot be {apply}',
                                  hint='delete apply, or take a signal that gives numbers')
    return value


def _known(unit: 'str | None') -> 'Unit | None':
    """查单位表。参数: unit (str | None): 单位文字。返回: Unit；没有单位、单位表里没有或写法不认识时为None。异常: 无。"""
    try:
        return resolve_unit(unit) if unit else None
    except ValueError:
        return None


def _factor(before: Unit, after: Unit, adding: bool) -> tuple:
    """一个单位的数怎样换成另一个单位的数：乘以第一项，再加上第二项。

    参数: before (Unit): 来源的单位；after (Unit): 目标的单位；adding (bool): True为相加。
    返回: (倍数Fraction, 偏移Fraction)。异常: ValueError为不能换算，或两个绝对温度相加（单位相同时按原数加）。
    说明: 目标是绝对温度、来源是温差（delta_K等）时可以相加，倍数是两个单位刻度之比；与表达式里温度加温差的规则相同。
    """
    if adding and after.temperature_role == 'absolute' and before != after:
        if before.temperature_role != 'delta':
            raise ValueError('absolute temperatures cannot be added')
        scale, offset = before.scale.divide(after.scale), Fraction(0)
    else:
        scale, offset = conversion(before, after)
    # 含π的倍数（角度与弧度）不是分数，取最近的浮点数。
    return (Fraction(repr(scale.to_float())) if scale.pi_power else scale.factor), offset


def _conversion(value: SignalValue, layout: 'SignalLayout', apply: str) -> tuple:
    """定下来源的数怎样换成目标的单位，并写出说明里两边的单位。

    参数: value (SignalValue): 取值来源，值是数；layout (SignalLayout): 目标的位版式；apply (str): 'set'、'add'或'multiply'。
    返回: (倍数Fraction, 偏移Fraction, 说明里接在名字后面的单位，例如' (mV, converted to V)'；两边都没有单位时为'')。
    异常: PlanValidationError为两边都有已知单位而不能换算。
    """
    root = value.expression.root
    given = root.unit if root.unit not in ('1', 'unknown') and not root.constant else None  # 来源的单位；'1'与未知算没有单位。
    if apply == 'multiply':
        return Fraction(1), Fraction(0), f' ({given}, used as a plain number)' if given else ''
    before, after = (_known(root.unit) if root.unit_status == 'verified' and not root.constant else None), _known(layout.unit)
    if before is not None and after is not None:
        try:
            scale, offset = _factor(before, after, apply == 'add')
        except ValueError as error:
            # 没有单位的数（例如两个电压之比）写进有单位的位置，按原数写。
            if given is not None:
                verb = 'added to' if apply == 'add' else 'converted to'
                raise PlanValidationError(value.where, f'{value.words} is in {given}, which cannot be {verb} {layout.unit}, the unit of {_shown_name(layout)}',
                                          hint=f'take a signal of the same quantity, or define a derived item that works the value out in {layout.unit}') from error
        else:
            return scale, offset, f' ({given})' if given == layout.unit else f' ({root.unit}, converted to {layout.unit})'
    if layout.physical is not None:
        return Fraction(1), Fraction(0), f' ({given}, used as the code)' if given else ''
    if layout.unit is None:
        return Fraction(1), Fraction(0), f' ({given}; the edited position has no unit, so the number is written as it is)' if given else ''
    if given is None:
        return Fraction(1), Fraction(0), f' (no unit, taken as {layout.unit})'
    return Fraction(1), Fraction(0), f' ({given})' if given == layout.unit else f' ({given}, taken as {layout.unit} without conversion)'


def _settled(code: Fraction) -> Fraction:
    """收掉浮点运算的误差：离整数或半格极近的码按正好落在那里算。参数: code (Fraction): 没有取整的码。返回: Fraction。异常: 无。"""
    half = Fraction(round(code * 2), 2)
    return half if abs(code - half) < _NOISE else code


def _text_code(layout: 'SignalLayout', text: str) -> 'int | str':
    """一段文字在目标位置里对应哪个码。

    参数: layout (SignalLayout): 目标的位版式；text (str): 来源给出的文字。
    返回: 原始码；没有对应的码时为说明原因的英文，写出时真遇到这段文字才报。异常: 无。
    """
    codes, name = [code for code, label in layout.choices if label == text], _shown_name(layout)
    if not codes:
        return f'no code of {name} has this text (its texts are {", ".join(label for _, label in layout.choices)})'
    if len(codes) > 1:
        return f'several codes of {name} have this text (' + ', '.join(str(code) for code in codes) + ')'
    low, high = (codes[0], codes[0]) if layout.is_float else _code_range(layout)
    return codes[0] if low <= codes[0] <= high else f'its code {codes[0]} does not fit in the {layout.length} bits of {name}'


def encode_from(layout: 'SignalLayout', value: SignalValue, where: str, message: 'str | None' = None, apply: str = 'set') -> 'FromEdit':
    """把取自信号或派生量的值编到一种位版式上。

    参数: layout (SignalLayout): 目标的位版式；value (SignalValue): 取值来源；where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面；
        message (str | None): 目标信号所在的DBC报文名，只用于报错的说明；位段为None；apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。
    返回: FromEdit。
    异常: PlanValidationError为目标是字节串（不是一个数）或多路选择信号、单位不能换算、来源给文字而目标没有文字或没有一段相同，或overflow为clamp时没有可写的码。
    """
    if layout.is_bytes:
        raise PlanValidationError(value.where, f'from gives numbers or texts, but {layout.bits.byte_count} bytes are not a number (a number has at most 8 bytes)',
                                  hint='write the bytes with raw or points, or use a position of at most 8 bytes')
    name = _shown_name(layout)
    _check_editable(layout, name, where, message)
    limits = _Limits(layout)
    if value.labels and layout.physical is not None:
        raise PlanValidationError(value.where, f'{value.words} gives texts ({", ".join(value.labels)}), but with values: raw every value is a raw code',
                                  hint='delete values: raw, or take a signal that gives numbers')
    if value.labels:
        texts = tuple(label for _, label in layout.choices)
        place = 'write choices in this edit' if layout.bits is not None else 'take a signal that gives numbers'
        if not texts:
            raise PlanValidationError(value.where, f'{value.words} gives texts ({", ".join(value.labels)}), but {name} has no texts that say which code to write',
                                      hint=f'{place}, for example choices: [[0, {value.labels[0]}]]' if layout.bits is not None else place)
        if not set(texts) & set(value.labels):
            raise PlanValidationError(value.where, f'none of the texts of {value.words} ({", ".join(value.labels)}) is a text of {name} ({", ".join(texts)})',
                                      hint='use the same texts on both sides')
        return FromEdit(layout, value, limits, apply, (Fraction(1), Fraction(0), ''), tuple(_text_code(layout, label) for label in value.labels))
    _check_clamp(limits, name, value.overflow, where)
    return FromEdit(layout, value, limits, apply, _conversion(value, layout, apply), None)


class FromEdit:
    """一条取自信号或派生量的改写在一种位版式上的编码结果：写出时把各帧取到的值换成码、写进数据字节，不再查DBC。

    与FrameEdit（定值）、PointsEdit（取值表）、WaveEdit（波形）并列：layout、needed_bytes、selectors、mask、text、source、apply_rows的含义相同。
    构造后不变，计数记在调用方给的FromStats里。
    """

    __slots__ = ('layout',  # 目标的位版式。
                 'source',  # 取值来源（SignalValue）。
                 'limits',  # 能写哪些码（frame_edit_points._Limits）。
                 'parts',  # 目标占的各个字节，见frame_edit_points._parts。
                 'needed_bytes',  # 帧至少要有几个字节才放得下目标。
                 'mask',  # 目标在64字节帧里所占的位，big-endian整数（第0字节在最高位）。
                 'selectors',  # 多路复用各层，与FrameEdit.selectors相同。
                 'dtype',  # 码的数组类型：int64；无符号64位信号为Python整数；浮点信号为float64。
                 'scale',  # 来源的数乘以它，再加上shift，得到目标单位的物理值（Fraction）。
                 'shift',  # 见scale（Fraction）。
                 'units',  # 说明里两边的单位，见_conversion。
                 'texts',  # 来源给文字时，各段文字的码（或没有码的原因），与source.labels一一对应；给数时为None。
                 'change')  # 与原值相加、相乘的做法（frame_edit_apply.Change）；替换时为None。

    def __init__(self, layout: 'SignalLayout', source: SignalValue, limits: _Limits, apply: str, converted: tuple, texts: 'tuple | None') -> None:
        """备好写出时要用的数。参数: layout (SignalLayout): 目标的位版式；source (SignalValue): 取值来源；limits (_Limits): 能写哪些码；
        apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘；converted (tuple): _conversion的结果；texts (tuple | None): 各段文字的码。
        返回: None。异常: 无。"""
        from .frame_edit_apply import Change
        self.layout, self.source, self.limits, self.texts = layout, source, limits, texts
        self.scale, self.shift, self.units = converted
        self.parts, self.needed_bytes, self.mask, self.selectors = _placement(layout)
        self.dtype = np.float64 if layout.is_float else object if not layout.signed and layout.length == 64 else np.int64
        self.change = None if apply == 'set' else Change(layout, limits, self.parts, apply, source.overflow)

    def text(self, place: bool = True) -> str:
        """写一句值从哪里来、两边的单位与所占的位。

        参数: place (bool): False时不写位置（位段的位置已写在信号部分）。
        返回: 英文，例如'set from signal mode (no unit, taken as V), bytes 0-1, little_endian, unsigned'。异常: 无。"""
        text = f'set from {self.source.words}{self.units}'
        if self.change is not None:
            text = self.change.lead(text)
        return text + (', values out of range clamped' if self.source.overflow == 'clamp' else '') + (', ' + self.layout.place_text() if place else '')

    def apply_rows(self, block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'FromStats', found: tuple) -> np.ndarray:
        """给一组帧各写上取到的值（原位改block），累计计数。

        参数:
            block (np.ndarray): 数据字节(N, 64)，uint8；只改要写的帧上目标所占的位。
            rows (np.ndarray): 要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。
            moments (np.ndarray): 各帧离日期行多久，int64纳秒，形状(N,)，只在报错时写。
            number (int): 第几条改写（从1起），报错时用。
            stats (FromStats): 这一条改写的计数。
            found (tuple): rows里各帧取到的值：(有没有有效值，bool; 值，float64、int64、uint64或文字的序号)，与rows里的帧等长。
        返回: 写了值的帧，bool，形状(N,)；来源没有值的帧、相加相乘时原值无效或超出范围的帧不在里面。
        异常: ValueError为overflow是error而有帧的码不能写，或取到的文字在目标里没有对应的码（写出第几条、哪个时刻、取到的值）。
        """
        good, values = found
        places, written, original = np.flatnonzero(rows)[good], np.zeros(rows.size, dtype=bool), None
        stats.absent += int((~good).sum())
        values = values[good]
        if self.change is not None and places.size:
            original, fine = self.change.read(block, places, stats)
            original, places, values = original[fine], places[fine], values[fine]
        if not places.size:
            return written
        written[places] = True
        if self.texts is None:
            codes, cut, error = self._numbers(values, original, moments[places], number)
        else:
            codes, cut, error = self._texts(values, moments[places], number), np.zeros(places.size, dtype=bool), None
        stats.clamped += int(cut.sum())
        stats.values.note(self.layout, codes, error)
        place_codes(self.layout, self.parts, block, places, codes)
        return written

    def _numbers(self, values: np.ndarray, original: 'np.ndarray | None', shown: np.ndarray, number: int) -> tuple:
        """把各帧取到的数换成码，越界的按overflow处理。

        参数: values (np.ndarray): 各帧取到的数（来源的单位），至少一个；original (np.ndarray | None): 相加、相乘时各帧的原码，替换时为None；
            shown (np.ndarray): 各帧的时刻，int64纳秒，报错时写它；number (int): 第几条改写（从1起）。
        返回: (码，dtype类型; 是不是被饱和过，bool; 没饱和的帧里最大的取整误差（码）)；前两项与values等长。异常: ValueError见apply_rows。
        做法: 来源常常在好几帧上保持同一个值，同一批里相同的值只换算一次，用分数精确计算。
        """
        unique, at = np.unique(values, return_inverse=True)
        rough = values.dtype.kind == 'f' and not self.layout.is_float
        factor, offset = Fraction(str(self.layout.factor)), Fraction(str(self.layout.offset))
        exact = [(Fraction(repr(item)) if type(item) is float else Fraction(item)) * self.scale + self.shift for item in unique.tolist()]
        if self.change is not None:
            if rough and self.change.apply == 'add':
                exact = [_settled(item / factor) * factor for item in exact]
            above, below = (np.array([getattr(item, part) for item in exact], dtype=object)[at] for part in ('numerator', 'denominator'))
            codes, cut, error = self.change.codes(original, above, below, shown, False, 'file', number, self.source.words)
            return codes, cut, 0.0 if rough and error < _NOISE else error
        exact = [(item - offset) / factor for item in exact]
        exact = [_settled(item) for item in exact] if rough else exact

        def problem(row: int) -> str:
            """第row帧不能写时的说明。参数: row (int): 第几帧。返回: 英文。异常: 无。"""
            return overflow_text(self.layout, self.limits, exact[at[row]], int(shown[row]), False, 'file', number, f'{self.source.words} gives', self.source.words)
        if self.layout.is_float:
            return *fit_floats(self.layout, self.limits, [exact[index] for index in at.tolist()], shown, self.source.overflow, problem), 0.0
        # round按分数取最近的整数，恰好半格取偶数。
        nearest = [round(item) for item in exact]
        errors = np.array([float(abs(item - code)) for item, code in zip(exact, nearest)])[at]
        codes = np.array(nearest, dtype=np.int64 if max(abs(min(nearest)), abs(max(nearest))) < 1 << 62 else object)[at]
        codes, cut = fit_codes(self.limits, codes, lambda row: exact[at[row]], shown, self.source.overflow, self.dtype, problem)
        errors[cut] = 0.0
        return codes, cut, float(errors.max(initial=0.0))

    def _texts(self, values: np.ndarray, shown: np.ndarray, number: int) -> np.ndarray:
        """把各帧取到的文字换成码。

        参数: values (np.ndarray): 各帧取到的文字在source.labels里的序号；shown (np.ndarray): 各帧的时刻，int64纳秒；number (int): 第几条改写（从1起）。
        返回: 码，dtype类型，与values等长。异常: ValueError为有帧的文字没有对应的码（报时刻最早的一帧）。
        """
        lost = np.isin(values, [index for index, code in enumerate(self.texts) if type(code) is str])
        if lost.any():
            row = int(np.flatnonzero(lost)[np.argmin(shown[lost])])
            index = int(values[row])
            advice = 'Correct the choices of this position' if self.layout.texts_from_config else 'Take a signal whose texts are in the value table of the DBC'
            raise ValueError(f'edit {number}: at {_time_text(int(shown[row]), False)} the {self.source.words} gives the text {self.source.labels[index]!r}, but '
                             f'{self.texts[index]}. {advice}, or use when to leave these frames unchanged')
        # 没有对应码的文字没有出现，占位填0。
        return np.array([0 if type(code) is str else code for code in self.texts], dtype=self.dtype)[values]


class FromStats:
    """一条取自信号或派生量的改写在写出时的计数（EditStats之外的几项）。absent、invalid、beyond算在命中里；其余几项不参与求和。"""

    __slots__ = ('absent',  # 来源在这一刻没有有效值、没有改的帧数。
                 'invalid',  # 相加、相乘时原值无效、没有改的帧数；替换时为None，不写进记录。
                 'beyond',  # 相加、相乘时原值超出DBC范围、没有改的帧数；替换时为None，不写进记录。
                 'clamped',  # 写入前被饱和到允许的码的帧数。
                 'values')  # 写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。

    def __init__(self, edit: FromEdit) -> None:
        """建立全为0的计数。参数: edit (FromEdit): 这一条改写的编码（几种帧的作用方式相同，给其中一份）。返回: None。异常: 无。"""
        self.absent = self.clamped = 0
        self.invalid = self.beyond = None if edit.change is None else 0
        self.values = WrittenValues()

    def record(self) -> dict:
        """写成记录里的字典（与EditStats的各项合在一起，供运行清单与摘要用）。

        参数: 无。返回: dict：no_source_value、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding、written见
            frame_edit_points.WrittenValues.record，写文字时max_rounding为None。异常: 无。
        """
        changing = {} if self.invalid is None else {'original_invalid': self.invalid, 'original_out_of_range': self.beyond}
        return {'no_source_value': self.absent, **changing, 'clamped': self.clamped, **self.values.record()}


def with_unit(field: 'SignalField', definition: 'SignalDefinition | None') -> 'SignalField':
    """目标用signal写、位置本身没有单位而signals里给它写了单位时，用那个单位。

    参数: field (SignalField): 目标位置；definition (SignalDefinition | None): signal指的信号定义，写field时为None。
    返回: 单位补好的SignalField；不需要补时就是原来的field。异常: 无。
    """
    unit = None if definition is None or definition.unit in ('1', 'unknown') else definition.unit
    if unit is None or all(target.layout.unit is not None for target in field.targets):
        return field
    return replace(field, targets=tuple(replace(target, layout=replace(target.layout, unit=target.layout.unit or unit)) for target in field.targets))
