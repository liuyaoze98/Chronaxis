"""测量通道的换算规则：原始值变成物理数值，或变成状态文字（MF4-01/C2、C3）。

职责: 把换算块（MDF 4的CC、MDF 2与3的CC，都先读成MDFConversion）解释成ValueRule；整批换算；给出状态文字表。
输入: MDF4File（或MDF3File）与通道。输出: ValueRule。
约束: 线性、有理式、多项式、指数、对数、三种查表都换成float64；没有换算（或系数恰好是1、偏移是0）的整数保持整数。
    文字表的数值取原始值；表里另有给其余数值用的换算时取它换算后的值，与DBC里“系数加取值表”的信号相同。
    文字公式、文字到数、文字到文字的换算不支持，用到该通道时报错。
"""
from dataclasses import dataclass

import numpy as np

from .mdf_blocks import MDF4File, MDFChannel, MDFConversion, MDFError

IDENTITY, LINEAR, RATIONAL, FORMULA, INTERPOLATED, NEAREST, RANGES, TEXTS, TEXT_RANGES, TEXT_VALUES, TEXT_TEXTS, BIT_TEXTS = range(12)
POLYNOMIAL, EXPONENTIAL, LOGARITHMIC = 106, 107, 108  # 只有MDF 2、3有，编号自定，避开MDF 4的编号。
_COUNTS = {LINEAR: 2, RATIONAL: 6, POLYNOMIAL: 6, EXPONENTIAL: 7, LOGARITHMIC: 7}  # 各种公式的参数个数。
_NAMES = {FORMULA: 'a text formula', TEXT_VALUES: 'a text-to-number table', TEXT_TEXTS: 'a text-to-text table'}


@dataclass(frozen=True, slots=True)
class ValueRule:
    """一个通道怎样换算。

    kind为换算种类（本模块的常量）；values为参数；integer为True时换算后仍是整数；unit为单位，没有时为空；note为要告诉用户的事，没有时为空。
    texts为状态文字表，元组，各项(下限, 上限, 文字)，按表里的先后；other为表以外的值的文字，没有时为None；fallback为表以外的值用的换算，没有时为None。
    is_text为True时通道本身存的就是文字。
    """
    kind: int  # 换算种类，本模块的常量。
    values: tuple  # 换算的参数。
    integer: bool  # True表示换算后仍是整数。
    unit: str = ''  # 单位，没有时为空文字。
    note: str = ''  # 要告诉用户的事，没有时为空文字。
    texts: tuple = ()  # 状态文字表，各项(下限, 上限, 文字)，按表里的先后。
    other: 'str | None' = None  # 表以外的值的文字；没有时为None。
    fallback: 'ValueRule | None' = None  # 表以外的值用的换算；没有时为None。
    is_text: bool = False  # True表示通道本身存的就是文字。

    def numbers(self, raw: np.ndarray) -> np.ndarray:
        """整批换成物理数值。参数: raw (np.ndarray): uint64、int64或float64的原始值。返回: float64数组；integer为True时原样返回。异常: 无，除以0等得到非有限值。"""
        if self.integer:
            return raw
        if self.kind in (TEXTS, TEXT_RANGES):
            return raw if self.fallback is None else self.fallback.numbers(raw)
        x, p = raw.astype(np.float64), self.values
        with np.errstate(all='ignore'):
            if self.kind == LINEAR:
                return x * p[1] + p[0]
            if self.kind == RATIONAL:
                return (p[0] * x * x + p[1] * x + p[2]) / (p[3] * x * x + p[4] * x + p[5])
            if self.kind == POLYNOMIAL:
                y = x - p[4] - p[5]
                return (p[1] - p[3] * y) / (p[2] * y - p[0])
            if self.kind in (EXPONENTIAL, LOGARITHMIC):
                take = np.log if self.kind == EXPONENTIAL else np.exp
                if p[3] == 0:
                    return take(((x - p[6]) * p[5] - p[2]) / p[0]) / p[1]
                return take((p[2] / (x - p[6]) - p[5]) / p[3]) / p[4]
            if self.kind == INTERPOLATED:
                return np.where(np.isnan(x), np.nan, np.interp(x, p[0::2], p[1::2]))
            if self.kind == NEAREST:
                keys, results = np.array(p[0::2]), np.array(p[1::2])
                right = np.clip(np.searchsorted(keys, x), 0, len(keys) - 1)
                left = np.maximum(right - 1, 0)
                # 离两个点一样近时取前一个。
                return np.where(np.isnan(x), np.nan, results[np.where(np.abs(x - keys[left]) <= np.abs(keys[right] - x), left, right)])
            if self.kind == RANGES:
                count = len(p) // 3
                place = _first_range(raw, np.array(p[0:3 * count:3]), np.array(p[1:3 * count:3]))
                return np.array(p[2:3 * count:3] + (p[-1],))[place]
        return x

    @property
    def coded(self) -> bool:
        """文字表是不是一个整数码对一段文字，且没有“其余的值”的文字。这时状态文字的码就是原始值。参数: 无。返回: bool。异常: 无。"""
        return bool(self.texts) and self.other is None and all(low == high and float(low).is_integer() for low, high, _ in self.texts)

    def choices(self) -> list:
        """状态文字的取值表，与codes给出的码对应。参数: 无。返回: [[码, 文字], ...]。异常: 无。"""
        if self.coded:
            # 同一个码写了几次时以第一次为准。
            return [[code, text] for code, text in dict(reversed([(int(low), text) for low, _, text in self.texts])).items()][::-1]
        return [[index, text] for index, (_, _, text) in enumerate(self.texts)] + ([[len(self.texts), self.other]] if self.other is not None else [])

    def codes(self, raw: np.ndarray) -> np.ndarray:
        """整批换成choices里的码。参数: raw (np.ndarray): 原始值。返回: 数值数组；coded时就是原始值，否则是文字表里的第几项，都不符合的是项数。异常: 无。"""
        if self.coded:
            return raw
        return _first_range(raw, np.array([item[0] for item in self.texts]), np.array([item[1] for item in self.texts]), closed=all(low == high for low, high, _ in self.texts))

    def state_labels(self) -> tuple:
        """数值通道的状态文字，供条件里写文字比较。参数: 无。返回: ((换算后的值, 文字), ...)；不是一码一文字的表返回空。异常: 无。"""
        if not self.texts or any(low != high for low, high, _ in self.texts):
            return ()
        whole = all(float(low).is_integer() for low, _, _ in self.texts)
        raw = np.array([low for low, _, _ in self.texts], np.float64)
        raw = raw.astype(np.int64) if whole and (np.abs(raw) < 1 << 62).all() else raw
        return tuple(zip(self.numbers(raw).tolist(), (text for _, _, text in self.texts)))


def _first_range(raw: np.ndarray, low: np.ndarray, high: np.ndarray, closed: bool = False) -> np.ndarray:
    """各个值落在第几个范围里，落在几个里时取第一个，都不在时为范围数。

    参数: raw (np.ndarray): 原始值；low (np.ndarray): 各范围的下限；high (np.ndarray): 各范围的上限；closed (bool): True时浮点数也包含上限。返回: intp数组。异常: 无。
    标准规定整数通道的范围两头都包含，浮点通道不包含上限。
    """
    x, place = raw.astype(np.float64), np.full(len(raw), len(low), np.intp)
    for index in range(len(low) - 1, -1, -1):
        inside = (x >= low[index]) & (x <= high[index] if closed or raw.dtype.kind != 'f' or low[index] == high[index] else x < high[index])
        place[inside] = index
    return place


def plain_dtype(rule: ValueRule, channel: MDFChannel) -> str:
    """通道的数值最合适的类型。参数: rule (ValueRule): 换算；channel (MDFChannel): 通道。返回: 'float64'、'int64'，或只有它装得下时的'uint64'。异常: 无。"""
    return 'float64' if not rule.integer else 'uint64' if channel.data_type < 2 and channel.bit_count == 64 else 'int64'


def value_rule(file: MDF4File, channel: MDFChannel) -> ValueRule:
    """解释一个通道的换算。参数: file (MDF4File): 打开的文件；channel (MDFChannel): 通道。返回: ValueRule。异常: MDFError为不支持的换算或参数不全。"""
    rule = file.conversion(channel.conversion_at)
    if channel.data_type in range(6, 10):
        if rule is not None and rule.kind not in (IDENTITY,):
            raise _unsupported(file, channel, rule.kind)
        return ValueRule(IDENTITY, (), False, channel.unit, is_text=True)
    if channel.data_type not in range(6):
        raise MDFError(file.path, f'channel {channel.name} holds raw bytes or media (data type {channel.data_type}), not a number or text')
    return _rule(file, channel, rule, channel.data_type < 4, channel.unit, 0)


def _unsupported(file: MDF4File, channel: MDFChannel, kind: int) -> MDFError:
    """不支持的换算的报错。参数: file (MDF4File)、channel (MDFChannel): 文件与通道；kind (int): 换算种类。返回: MDFError。异常: 无。"""
    return MDFError(file.path, f'channel {channel.name} is converted with {_NAMES.get(kind, f"conversion type {kind}")}, which is not supported')


def _rule(file: MDF4File, channel: MDFChannel, rule: 'MDFConversion | None', integer: bool, unit: str, depth: int) -> ValueRule:
    """解释一个换算块。参数: file (MDF4File)、channel (MDFChannel): 所在文件与通道；rule (MDFConversion | None): 换算块；integer (bool): 原始值是不是整数；
    unit (str): 通道自己写的单位；depth (int): 第几层，防止换算互相引用。返回: ValueRule。异常: MDFError。"""
    if rule is None:
        return ValueRule(IDENTITY, (), integer, unit)
    kind, values, unit = rule.kind, tuple(rule.values), unit or rule.unit
    if kind == IDENTITY:
        return ValueRule(IDENTITY, (), integer, unit)
    if depth > 4 or kind in _NAMES or kind not in range(12) and kind not in _COUNTS:
        raise _unsupported(file, channel, kind)
    short = MDFError(file.path, f'the conversion of channel {channel.name} does not have all of its parameters')
    if kind in _COUNTS:
        if len(values) < _COUNTS[kind]:
            raise short
        if kind == LINEAR and values[:2] == (0.0, 1.0):
            return ValueRule(IDENTITY, (), integer, unit)
        if kind in (EXPONENTIAL, LOGARITHMIC) and (values[3] == 0) == (values[0] == 0):
            raise MDFError(file.path, f'the exponential or logarithmic conversion of channel {channel.name} has parameters that contradict each other')
        return ValueRule(kind, values[:_COUNTS[kind]], False, unit)
    if kind in (INTERPOLATED, NEAREST):
        keys = np.array(values[0::2])
        if len(values) < 2 or len(values) % 2:
            raise short
        if not (np.diff(keys) > 0).all():
            raise MDFError(file.path, f'the conversion table of channel {channel.name} is not in ascending order')
        return ValueRule(kind, values, False, unit)
    if kind == RANGES:
        if len(values) < 4 or len(values) % 3 != 1:
            raise short
        return ValueRule(kind, values, False, unit)
    if kind == BIT_TEXTS:
        return ValueRule(IDENTITY, (), integer, unit, 'the texts for single bits are not applied; the number is read')
    # 剩下两种是文字表：各项的文字，最后一项是表以外的值用的文字或换算。
    width = 1 if kind == TEXTS else 2
    count = len(values) // width
    if len(values) % width or len(rule.refs) not in (count, count + 1):
        raise short
    texts, note = [], ''
    for index in range(count):
        found = file.reference(rule.refs[index])
        if type(found) is str:
            texts.append((values[width * index], values[width * index + width - 1], found))
        elif found is not None:
            note = 'some entries of its text table are formulas instead of texts and are not applied'
    other = file.reference(rule.refs[count]) if len(rule.refs) > count else None
    if type(other) is str or other is None:
        return ValueRule(kind, values, integer, unit, note, tuple(texts), other or None)
    fallback = _rule(file, channel, other, integer, unit, depth + 1)
    return ValueRule(kind, values, fallback.integer, fallback.unit, note, tuple(texts), None, None if fallback.integer else fallback)
