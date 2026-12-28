"""改写报文的内置波形（CAN-TOOLS-04/C1，BL-23）：读配置里的wave，按每一帧的时刻算出值，换成原始码写进数据字节。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第29小节，决定见Docs/Decisions/CAN-TOOLS-04.md第67项。

要解决的问题: 正弦、方波、锯齿、指数趋近、随机噪声这些常用的变化，不必先算成一张取值表再写进配置。
输入: 一条改写的wave（type与这种波形的参数）及origin、overflow，信号的位版式（planning.frame_signals.SignalLayout），以及各帧的写出时刻。
输出: 数据字节里只有这个信号所占的位变成当时的码；并累计饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_wave核对写法，得到Wave（参数按十进制写法存成分数，时长存成整数纳秒），不看DBC；
    2. encode_wave对每种帧的位版式各编一份WaveEdit，备好能写哪些码、信号占哪些位；
    3. WaveEdit.apply_rows在写出时整批算出各帧的值，取最近的原始码（恰好半格取偶数），按overflow处理越界，按位写进数据字节。
时刻的口径: t是这一帧的写出时刻减起点（origin为activity时是分析时间减活动或片段的开始）。origin为file（省略）时起点是这次写出的日期行（来源没有日期时为0），为range时是这条改写里它所在的
    时间段的开始；与取值表相同（frame_edit_points.frame_moments）。
五种波形（phase的单位是度；x是(t÷period＋phase÷360)的小数部分）:
    sine：offset＋amplitude×sin(2π×t÷period＋phase×π÷180)。
    pulse：x小于duty时取high，否则取low。
    saw：x小于rise时取low＋(high－low)×x÷rise，否则取high－(high－low)×(x－rise)÷(1－rise)。
    exp：to＋(from－to)×e^(－t÷tau)；t小于0的帧不改。
    noise：每一帧取一个随机数，均匀（min、max）或正态（mean、sigma）。
精度: pulse、saw只有加减乘除，全程用整数计算（_Cycle），与逐帧用分数计算的结果逐帧相同。sine、exp、noise按双精度浮点计算，不同数学库的
    结果可能差到最后一位。
随机数: 来自numpy的PCG64(seed)位流（random_raw，各版本的numpy都给出同样的数），换算由这里自己做，不用numpy的分布函数。这条改写命中、
    位置也核对通过的帧按写出的先后各取一个（均匀）或两个（正态）64位数，次序由调用方（frame_edit.FrameEditSet）按写出先后排好再给进来，
    所以一次读多少帧、逐帧还是整批，结果都相同。
相加相乘（CAN-TOOLS-04/C2）: 写了apply: add或multiply时，算出的物理值不直接换成码，交给results.frame_edit_apply的Change与帧里的原值合成。
约束: 只用于取值是数的位置；不读报文文件；不改不属于目标信号的任何一位。
"""

from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, lcm, pi

import numpy as np

from ..planning.checks import PlanValidationError, object_at
from .frame_edit import _check_editable, _shown_name
from .frame_edit_points import (_BEGIN_WORDS, _INT64, _Limits, _check_clamp, _is_number, _length, _nearest_whole, _placement, _plain, _time_text, WrittenValues, fit_codes, fit_floats,
                                frame_moments, overflow_text, place_codes, read_options)

# 各种波形的参数：(必填, 可省略的及省略时的值)。noise的两组参数另核（见_noise）。
KINDS = {'sine': (('amplitude', 'period'), {'offset': 0, 'phase': 0}),
         'pulse': (('low', 'high', 'period'), {'duty': 0.5, 'phase': 0}),
         'saw': (('low', 'high', 'period'), {'rise': 0.5, 'phase': 0}),
         'exp': (('from', 'to', 'tau'), {}),
         'noise': ((), {'seed': None})}  # seed省略时由调用方给（这条改写的序号），见read_wave。
_EXAMPLES = {'sine': '{type: sine, offset: 20, amplitude: 10, period: 2s}', 'pulse': '{type: pulse, low: 10, high: 30, period: 1s}',
             'saw': '{type: saw, low: 0, high: 40, period: 2s}', 'exp': '{type: exp, from: 400, to: 300, tau: 1s}',
             'noise': '{type: noise, mean: 400, sigma: 2}'}  # 报错里给的写法。
_TIMES = ('period', 'tau')  # 写成时长的参数，要大于0。
_PLAIN = ('duty', 'rise', 'seed')  # 说明里不带单位的参数；phase写deg，其余带信号的单位。
_LARGEST = 10**100  # 参数的绝对值不能超过它，免得浮点计算溢出（信号的值不会这么大）。


@dataclass(frozen=True)
class Wave:
    """一条改写的波形，检查过写法，还没有换成原始码。

    不变量: numbers含这种波形的全部参数（省略的已补上），时长为纳秒，seed为整数（省略时是这条改写的序号），其余为分数，都恰好等于写的十进制数。
    """

    where: str  # wave在配置里的位置，例如'$.outputs.can_frames.edits[0].wave'。
    kind: str  # 'sine'、'pulse'、'saw'、'exp'或'noise'。
    numbers: tuple  # ((参数名, 值), ...)，按KINDS里的先后。
    overflow: str  # 越界怎么办：'error'报错，'clamp'取最近的允许的码。
    origin: str = 'file'  # t从哪里算起：'file'这次写出的日期行，'range'这条改写的每个时间段的开始，'activity'每次活动或片段的开始。

    @property
    def dated(self) -> bool:
        """时刻是不是写成日期时间；波形没有写时刻，总是False（与ValuePoints同名，供FrameEditSet共用）。参数: 无。返回: bool。异常: 无。"""
        return False

    @property
    def draws(self) -> int:
        """每一帧用几个随机数。参数: 无。返回: noise的均匀分布为1、正态分布为2，其余波形为0。异常: 无。"""
        return 0 if self.kind != 'noise' else 2 if 'sigma' in dict(self.numbers) else 1

    def moments(self, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray:
        """把各帧的时间换成t（纳秒）。

        参数: analysis_ns (np.ndarray): 各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；
            origin_ns (int): 秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray | None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见frame_edit_points.ValuePoints.moments。
        返回: int64数组，与output_ns等长。异常: 无。"""
        return frame_moments(self.origin, False, analysis_ns, output_ns, origin_ns, begins)

    def text(self, unit: 'str | None') -> str:
        """写一句波形的类型与参数（摘要与转换记录用），省略的参数也写出来。

        参数: unit (str | None): 信号的单位；没有时为None。
        返回: 英文，例如'set from wave sine (amplitude 10 km/h, period 2 s, offset 20 km/h, phase 0 deg)'。异常: 无。
        """
        parts = []
        for name, value in self.numbers:
            shown = _time_text(value, False) if name in _TIMES else _plain(Fraction(value))
            parts.append(f'{name} {shown}' + (' deg' if name == 'phase' else f' {unit}' if unit and name not in (*_TIMES, *_PLAIN) else ''))
        if self.origin != 'file':
            parts.append('time' + _BEGIN_WORDS[self.origin])
        if self.overflow == 'clamp':
            parts.append('values out of range clamped')
        return f'set from wave {self.kind} (' + ', '.join(parts) + ')'


def read_wave(item: dict, path: str, number: int = 1) -> Wave:
    """核对一条改写里的wave与它的origin、overflow（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。

    参数: item (dict): 这一条改写，含wave；path (str): 它在配置里的位置，例如'$.outputs.can_frames.edits[0]'；
        number (int): 这条改写在摘要里的序号（从1起，取值文件展开的各条也算在内）；噪声省略seed时用它当种子，几条省略seed的噪声因此互不相关。
    返回: Wave。
    异常: PlanValidationError为wave不是对象、没写type或type不认识、缺参数、有这种波形不认识的参数、参数不是数或不在允许的范围里
        （period、tau要大于0；duty大于0小于1；rise为0至1；sigma不小于0；min不大于max；seed为不小于0的整数）、noise的两组参数混写，
        或origin、overflow的值不认识。
    """
    where, value = path + '.wave', item['wave']
    if type(value) is not dict:
        raise PlanValidationError(where, 'must be an object with type and the parameters of that wave', hint=f'for example wave: {_EXAMPLES["sine"]}')
    kinds = ', '.join(list(KINDS)[:-1]) + ' or ' + list(KINDS)[-1]
    if 'type' not in value:
        raise PlanValidationError(where + '.type', f'write type: {kinds}', 'missing_field', hint=f'for example wave: {_EXAMPLES["sine"]}')
    kind = value['type']
    if type(kind) is not str or kind not in KINDS:
        raise PlanValidationError(where + '.type', f'{kind!r} is not a wave; type must be {kinds}', 'invalid_choice', hint=f'for example wave: {_EXAMPLES["sine"]}')
    required, optional = KINDS[kind]
    if kind == 'noise':
        required = _noise(value, where)
    value = object_at(value, where, ('type', *required), tuple(optional))
    # 噪声省略seed时用这条改写的序号（CAN-TOOLS-04/E3）：明写的seed照用，两条明写同一个seed才是同一组数。
    defaults = dict(optional, seed=number) if kind == 'noise' else optional
    numbers = tuple((name, _parameter(name, value.get(name, defaults.get(name)), f'{where}.{name}')) for name in (*required, *optional))
    chosen = dict(numbers)
    if 'min' in chosen and chosen['min'] > chosen['max']:
        raise PlanValidationError(where + '.min', f'min ({_plain(chosen["min"])}) is larger than max ({_plain(chosen["max"])})', hint='swap them')
    options = read_options(item, path)
    return Wave(where, kind, numbers, options['overflow'], options['origin'])


def _noise(value: dict, where: str) -> tuple:
    """noise写了哪一组参数：正态（mean、sigma）或均匀（min、max）。

    参数: value (dict): wave的值；where (str): wave在配置里的位置。返回: 这一组的两个参数名。
    异常: PlanValidationError为两组都写了或都没写（只写了一组里的一个时，由object_at报出缺哪一个）。
    """
    normal, uniform = ('mean', 'sigma'), ('min', 'max')
    first, second = [name for name in normal if name in value], [name for name in uniform if name in value]
    advice = 'write mean and sigma for a normal distribution, for example {type: noise, mean: 400, sigma: 2}, or min and max for a uniform one, for example {type: noise, min: 350, max: 420}'
    if first and second:
        raise PlanValidationError(f'{where}.{second[0]}', f'{first[0]} and {second[0]} do not go together: noise is either normal (mean and sigma) or uniform (min and max)', hint=advice)
    if not first and not second:
        raise PlanValidationError(where, 'noise needs mean and sigma, or min and max', 'missing_field', hint=advice)
    return normal if first else uniform


def _parameter(name: str, value: object, where: str) -> 'Fraction | int':
    """核对一个参数，换成精确的数。

    参数: name (str): 参数名；value (object): 配置里写的值，或省略时的值；where (str): 它在配置里的位置。
    返回: period、tau为纳秒（int），seed为int，其余为Fraction。
    异常: PlanValidationError为类型不对、看不懂，或不在这个参数允许的范围里。
    """
    if name in _TIMES:
        length = _length(value, where, name, 'write seconds as a number (2 or 0.25) or a duration (2s, 500ms)')
        if length <= 0:
            raise PlanValidationError(where, f'{name} must be longer than 0', hint=f'for example {name}: 2s')
        return length
    if name == 'seed':
        if type(value) is not int or value < 0:
            raise PlanValidationError(where, 'seed must be a whole number of at least 0', hint='for example seed: 7; another seed gives other random values')
        return value
    if not _is_number(value):
        raise PlanValidationError(where, f'{name} must be a number', hint=f'for example {name}: {dict(duty=0.5, rise=0.5, phase=90).get(name, 10)}')
    number = Fraction(str(value))
    if abs(number) > _LARGEST:
        raise PlanValidationError(where, f'{name} is too large')
    if name == 'duty' and not 0 < number < 1:
        raise PlanValidationError(where, 'duty is the part of each period with the high value, and must be more than 0 and less than 1',
                                  hint='for example duty: 0.25; for a constant, write value instead of wave')
    if name == 'rise' and not 0 <= number <= 1:
        raise PlanValidationError(where, 'rise is the part of each period in which the value goes up, and must be from 0 to 1',
                                  hint='rise: 1 only goes up, rise: 0 only goes down, rise: 0.5 is a triangle')
    if name == 'sigma' and number < 0:
        raise PlanValidationError(where, 'sigma is a standard deviation and cannot be negative', hint=f'for example sigma: {_plain(-number)}')
    return number


def encode_wave(layout: 'SignalLayout', wave: Wave, where: str, message: 'str | None' = None, apply: str = 'set') -> 'WaveEdit':
    """把波形编到一种位版式上。

    参数: layout (SignalLayout): 信号的位版式；wave (Wave): 波形；where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面；
        message (str | None): 信号所在的DBC报文名，只用于报错的说明；位段为None；apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。
    返回: WaveEdit。
    异常: PlanValidationError为字节串位置（不是一个数）、多路选择信号，或overflow为clamp时没有可写的码。
    """
    if layout.is_bytes:
        raise PlanValidationError(wave.where, f'a wave gives numbers, but {layout.bits.byte_count} bytes are not a number (a number has at most 8 bytes)',
                                  hint='write the bytes with raw or points, or use a position of at most 8 bytes')
    name = _shown_name(layout)
    _check_editable(layout, name, where, message)
    limits = _Limits(layout)
    _check_clamp(limits, name, wave.overflow, where)
    return WaveEdit(layout, wave, limits, apply)


class _Cycle:
    """方波与锯齿：一个周期分成两段，每段里码是走过的路程的一次式，全程用整数精确计算。

    记phase÷360的小数部分为p÷q，一个周期分成D＝period×q份，则t时刻走过的份数n＝(t×q＋period×p) mod D，x＝n÷D。x小于分界时用第一段，
    否则用第二段；每段的码＝(常数＋斜率×n)÷公分母，三个数都是整数。
    """

    __slots__ = ('period',  # 一个周期的纳秒数。
                 'scale',  # q。
                 'shift',  # period×p。
                 'whole',  # D，一个周期的份数。
                 'split',  # n小于它时用第一段：分界×D往上取整。
                 'pieces',  # 两段的(常数, 斜率, 公分母)；用不到的一段（rise为0或1时）为None。
                 'kind')  # 算n用的数组类型：各步放得进时为int64，否则为Python整数。

    def __init__(self, layout: 'SignalLayout', wave: Wave) -> None:
        """由参数备好各个整数。参数: layout (SignalLayout): 位版式；wave (Wave): pulse或saw。返回: None。异常: 无。"""
        numbers = dict(wave.numbers)
        low, high = ((numbers[key] - Fraction(str(layout.offset))) / Fraction(str(layout.factor)) for key in ('low', 'high'))
        phase = numbers['phase'] / 360 % 1
        self.period, self.scale = numbers['period'], phase.denominator
        self.shift, self.whole = self.period * phase.numerator, self.period * phase.denominator
        self.kind = np.int64 if 2 * self.whole < _INT64 else object
        if wave.kind == 'pulse':
            border, lines = numbers['duty'], ((high, Fraction(0)), (low, Fraction(0)))
        else:
            # 锯齿：上升段从low走到high占rise，下降段从high走回low占1－rise；写成n的一次式。
            border, change = numbers['rise'], high - low
            up = (low, change / border / self.whole) if border else None
            down = (high + change * border / (1 - border), -change / (1 - border) / self.whole) if border < 1 else None
            lines = (up, down)
        self.split = ceil(border * self.whole)
        self.pieces = tuple(None if line is None else _whole_line(*line) for line in lines)

    def steps(self, moments: np.ndarray) -> np.ndarray:
        """各时刻在一个周期里走过几份。参数: moments (np.ndarray): t，int64纳秒，可以是负的。返回: 整数数组，与moments等长，0至D－1。异常: 无。"""
        return ((moments % self.period).astype(self.kind) * self.scale + self.shift) % self.whole

    def codes(self, moments: np.ndarray) -> tuple:
        """整批算出各帧取整后的码。

        参数: moments (np.ndarray): t，int64纳秒。
        返回: (码，int64或Python整数，还没有核对范围; 取整误差，float64)，都与moments等长。异常: 无。
        """
        return _nearest_whole(*self.fractions(moments))

    def fractions(self, moments: np.ndarray) -> tuple:
        """整批算出各帧没有取整的码，写成分数。

        参数: moments (np.ndarray): t，int64纳秒。
        返回: (分子, 分母)，都与moments等长，int64或Python整数；int64时放得进_nearest_whole的各步。异常: 无。
        """
        steps = self.steps(moments)
        early = (steps < self.split).astype(bool)
        parts = [(rows, piece) for rows, piece in ((np.flatnonzero(early), self.pieces[0]), (np.flatnonzero(~early), self.pieces[1])) if rows.size]
        small = self.kind is np.int64 and all(4 * (abs(constant) + abs(slope) * self.whole + denominator) < _INT64 for _, (constant, slope, denominator) in parts)
        kind = np.int64 if small else object
        above, below = np.zeros(moments.size, dtype=kind), np.ones(moments.size, dtype=kind)
        for rows, (constant, slope, denominator) in parts:
            above[rows], below[rows] = constant + slope * steps[rows].astype(kind), denominator
        return above, below

    def exact(self, moment_ns: int) -> Fraction:
        """某一时刻没有取整的码。参数: moment_ns (int): t（纳秒）。返回: Fraction。异常: 无。"""
        step = (moment_ns % self.period * self.scale + self.shift) % self.whole
        constant, slope, denominator = self.pieces[0 if step < self.split else 1]
        return Fraction(constant + slope * step, denominator)


def _whole_line(constant: Fraction, slope: Fraction) -> tuple:
    """把一次式的两个分数通分。参数: constant (Fraction): 常数；slope (Fraction): 斜率。返回: (常数, 斜率, 公分母)，都是整数，公分母为正。异常: 无。"""
    denominator = lcm(constant.denominator, slope.denominator)
    return int(constant * denominator), int(slope * denominator), denominator


def wave_values(wave: Wave, moments: np.ndarray, raws: 'np.ndarray | None') -> np.ndarray:
    """按双精度浮点算出sine、exp、noise各帧的物理值，照方案第29小节的式子从左到右算。

    参数: wave (Wave): 波形；moments (np.ndarray): t，int64纳秒；raws (np.ndarray | None): noise各帧的随机数，uint64，形状(N, wave.draws)；其余波形为None。
    返回: float64数组，与moments等长。异常: 无。
    """
    numbers = {name: float(value) for name, value in wave.numbers if name not in _TIMES}
    seconds = moments / 1e9
    if wave.kind == 'sine':
        return numbers['offset'] + numbers['amplitude'] * np.sin(2 * pi * seconds / (dict(wave.numbers)['period'] / 1e9) + numbers['phase'] * pi / 180)
    if wave.kind == 'exp':
        return numbers['to'] + (numbers['from'] - numbers['to']) * np.exp(-seconds / (dict(wave.numbers)['tau'] / 1e9))
    # 64位随机数取高53位，除以2的53次方得到0至1之间的双精度数，恰好写得下。
    first = raws[:, 0] >> np.uint64(11)
    if wave.draws == 1:
        return numbers['min'] + (numbers['max'] - numbers['min']) * (first / 2.0**53)
    # Box–Muller，只取余弦一支；第一个数加1，免得对0取对数。
    second = (raws[:, 1] >> np.uint64(11)) / 2.0**53
    return numbers['mean'] + numbers['sigma'] * (np.sqrt(-2 * np.log((first + np.uint64(1)) / 2.0**53)) * np.cos(2 * pi * second))


class WaveEdit:
    """一条按波形取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批算值、写进数据字节，不再查DBC。

    与FrameEdit（定值）、PointsEdit（取值表）并列：layout、needed_bytes、selectors、mask、text的含义相同，供重叠检查、校正检查与套用共用。
    构造后不变，计数记在调用方给的WaveStats里。
    """

    __slots__ = ('layout',  # 信号的位版式。
                 'source',  # 波形（Wave）。
                 'limits',  # 能写哪些码（frame_edit_points._Limits）。
                 'parts',  # 信号占的各个字节，见frame_edit_points._parts。
                 'needed_bytes',  # 帧至少要有几个字节才放得下这个信号。
                 'mask',  # 信号在64字节帧里所占的位，big-endian整数（第0字节在最高位）。
                 'selectors',  # 多路复用各层，与FrameEdit.selectors相同。
                 'dtype',  # 码的数组类型：int64；无符号64位信号为Python整数；浮点信号为float64。
                 'cycle',  # pulse、saw的_Cycle（相加、相乘时按物理值算，不是码）；其余波形为None。
                 'change')  # 与原值相加、相乘的做法（frame_edit_apply.Change）；替换时为None。

    def __init__(self, layout: 'SignalLayout', wave: Wave, limits: _Limits, apply: str = 'set') -> None:
        """备好写出时要用的数。参数: layout (SignalLayout): 位版式；wave (Wave): 波形；limits (_Limits): 能写哪些码；
        apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。返回: None。异常: 无。"""
        from .frame_edit_apply import Change
        self.layout, self.source, self.limits = layout, wave, limits
        self.parts, self.needed_bytes, self.mask, self.selectors = _placement(layout)
        self.dtype = np.float64 if layout.is_float else object if not layout.signed and layout.length == 64 else np.int64
        self.change = None if apply == 'set' else Change(layout, limits, self.parts, apply, wave.overflow)
        # 系数为1、偏移为0时，_Cycle算出的“码”就是物理值本身。
        self.cycle = _Cycle(layout if self.change is None else replace(layout, factor=1, offset=0), wave) if wave.kind in ('pulse', 'saw') else None

    def text(self, place: bool = True) -> str:
        """写一句波形与所占的位。参数: place (bool): False时不写位置（位段的位置已写在信号部分）。返回: 英文，见Wave.text。异常: 无。"""
        if self.change is None:
            text = self.source.text(self.layout.unit)
        else:
            # 倍数没有单位。
            text = self.change.lead(self.source.text(self.layout.unit if self.change.apply == 'add' else None))
        return text + (', ' + self.layout.place_text() if place else '')

    def apply_rows(self, block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'WaveStats', raws: 'np.ndarray | None' = None) -> np.ndarray:
        """给一组帧各算一个值，写进它们的数据字节（原位改block），累计计数。

        参数:
            block (np.ndarray): 数据字节(N, 64)，uint8；只改rows里要写的帧上这个信号所占的位。
            rows (np.ndarray): 要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。
            moments (np.ndarray): 各帧的t，int64纳秒，形状(N,)。
            number (int): 第几条改写（从1起），报错时用。
            stats (WaveStats): 这一条改写按波形取值的计数。
            raws (np.ndarray | None): noise给rows里各帧的随机数，uint64，形状(rows里的帧数, wave.draws)；其余波形为None。
        返回: 写了值的帧，bool，形状(N,)；exp在t小于0时不改的帧、相加相乘时原值无效、超出范围的帧不在里面。
        异常: ValueError为overflow是error而算出的码不能写（写出第几条、哪个时刻、算出的值与允许的范围）。
        """
        places = np.flatnonzero(rows)
        if self.source.kind == 'exp':
            early = moments[places] < 0
            stats.before += int(early.sum())
            places = places[~early]
        written = np.zeros(rows.size, dtype=bool)
        if self.change is not None and places.size:
            original, good = self.change.read(block, places, stats)
            # 噪声的随机数已经按帧发好，原值无效、超出范围的帧照样占用它的那一份。
            original, places, raws = original[good], places[good], raws if raws is None else raws[good]
        if not places.size:
            return written
        written[places] = True
        if self.change is None:
            codes, cut, error = self._codes(moments[places], number, raws)
        else:
            from .frame_edit_apply import float_fractions
            values = self.cycle.fractions(moments[places]) if self.cycle is not None else float_fractions(wave_values(self.source, moments[places], raws))
            codes, cut, error = self.change.codes(original, *values, moments[places], False, self.source.origin, number, 'wave')
        stats.clamped += int(cut.sum())
        # 随机数的取整误差没有参考意义，不写。
        stats.values.note(self.layout, codes, None if self.source.kind == 'noise' else error)
        place_codes(self.layout, self.parts, block, places, codes)
        return written

    def _codes(self, moments: np.ndarray, number: int, raws: 'np.ndarray | None') -> tuple:
        """算出各帧写入的码，越界的按overflow处理。

        参数: moments (np.ndarray): 各帧的t，int64纳秒；number (int): 第几条改写（从1起），报错时用；raws (np.ndarray | None): 见apply_rows。
        返回: (码, 是不是被饱和过, 没饱和的帧里最大的取整误差（码）)；前两项与moments等长。异常: ValueError见apply_rows。
        """
        if self.cycle is None:
            # 物理值换成码也用浮点数；太大的码放不进int64，换成Python整数再比较范围。
            scaled = (wave_values(self.source, moments, raws) - float(self.layout.offset)) / float(self.layout.factor)
            exact = lambda row: Fraction(float(scaled[row]))
        else:
            exact = lambda row: self.cycle.exact(int(moments[row]))
        problem = lambda row: overflow_text(self.layout, self.limits, exact(row), int(moments[row]), False, self.source.origin, number, 'wave gives', 'wave')
        if self.layout.is_float:
            return *fit_floats(self.layout, self.limits, [exact(row) for row in range(moments.size)], moments, self.source.overflow, problem), 0.0
        if self.cycle is None:
            whole = np.rint(scaled)
            errors = np.abs(scaled - whole)
            codes = whole.astype(np.int64) if np.abs(whole).max() < 2.0**62 else np.array([int(item) for item in whole.tolist()], dtype=object)
        else:
            codes, errors = self.cycle.codes(moments)
        codes, cut = fit_codes(self.limits, codes, exact, moments, self.source.overflow, self.dtype, problem)
        errors[cut] = 0.0
        return codes, cut, float(errors.max(initial=0.0))


class WaveStats:
    """一条按波形取值的改写在写出时的计数（EditStats之外的几项）。before、invalid、beyond算在命中里；其余几项不参与求和。"""

    __slots__ = ('before',  # exp在t小于0时没有改的帧数。
                 'invalid',  # 相加、相乘时原值无效、没有改的帧数；替换时为None，不写进记录。
                 'beyond',  # 相加、相乘时原值超出DBC范围、没有改的帧数；替换时为None，不写进记录。
                 'clamped',  # 写入前被饱和到允许的码的帧数。
                 'values')  # 写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。

    def __init__(self, edit: WaveEdit) -> None:
        """建立全为0的计数。参数: edit (WaveEdit): 这一条改写的编码（几种帧的作用方式相同，给其中一份）。返回: None。异常: 无。"""
        self.before = self.clamped = 0
        self.invalid = self.beyond = None if edit.change is None else 0
        self.values = WrittenValues()

    def record(self) -> dict:
        """写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

        参数: 无。返回: dict：before_start、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding、written见frame_edit_points.WrittenValues.record，noise的max_rounding为None。异常: 无。
        """
        changing = {} if self.invalid is None else {'original_invalid': self.invalid, 'original_out_of_range': self.beyond}
        return {'before_start': self.before, **changing, 'clamped': self.clamped, **self.values.record()}
