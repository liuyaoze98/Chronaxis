"""按取值表改写报文（CAN-TOOLS-04/A1至A3）的参考实现：逐帧、逐点用分数计算，供测试与整批实现对照。

2026-12-21 | [school] liuyaoze。
依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第3小节（取值与取整的口径）、第4小节（每一帧取值的规则）、
    第7小节（平滑曲线）、第10小节（重复）。这里只照这几小节的文字写，
    不调用results.frame_edit_points里的任何代码；也不用numpy，每一帧单独算。
与被测实现的差别: 找点用从头到尾的扫描（不用二分查找）；直线用分数相加相乘（不用公分母的整数），
    平滑曲线每一帧重新算斜率、照方案里四个基函数的原式相加（不合并、不用浮点数）；
    重复时一遍一遍往后数（不用取余数）；允许的码用逐个试的办法找最近的
    （不用区间端点）；放位按DBC文件的位号一位一位走（不按字节移位）；单精度的最近值用相邻的浮点数逐个比较。
约束: 信号用Layout这几个数描述，不读DBC；越界的点在overflow为error时由调用方先用point_fits判断。
"""

from dataclasses import dataclass
from fractions import Fraction
import math
import struct


@dataclass(frozen=True)
class Layout:
    """一个信号的位置与换算（测试自己写明，不从DBC读）。

    allowed为(最小码, 最大码)，即DBC最小、最大值对应的码与位数能放下的范围的交集，由测试手算给出；浮点信号为允许的(最小值, 最大值)或None。
    """

    start: int  # 起始位，写法与DBC文件相同（Intel为最低位，Motorola为最高位）。
    length: int  # 位数。
    intel: bool  # True为Intel（低字节在前），False为Motorola。
    signed: bool  # 是否按补码解释。
    factor: str  # 系数的十进制文字。
    offset: str  # 偏移的十进制文字。
    allowed: 'tuple | None'  # 允许的(最小码, 最大码)，含两端。
    invalid: tuple = ()  # DBC取值表标为无效的码。
    floating: bool = False  # 是不是IEEE浮点信号。

    def code_of(self, value: str) -> Fraction:
        """物理值换成没有取整的码。参数: value (str): 物理值的十进制文字。返回: Fraction。异常: 无。"""
        return (Fraction(value) - Fraction(self.offset)) / Fraction(self.factor)


def half_even(value: Fraction) -> int:
    """取最近的整数，恰好半格取偶数（自己写，不用round）。参数: value (Fraction): 数。返回: int。异常: 无。"""
    below = value.numerator // value.denominator
    rest = value - below
    if rest != Fraction(1, 2):
        return below + (rest > Fraction(1, 2))
    return below if below % 2 == 0 else below + 1


def is_allowed(layout: Layout, code: int) -> bool:
    """一个算出来的码能不能写：在范围里，而且不是无效码。参数: layout (Layout): 信号；code (int): 码。返回: bool。异常: 无。"""
    return layout.allowed[0] <= code <= layout.allowed[1] and code not in layout.invalid


def point_fits(layout: Layout, exact: Fraction) -> bool:
    """表里写的一个点能不能照写（无效的码也可以）。参数: layout (Layout): 信号；exact (Fraction): 没有取整的码。返回: bool。异常: 无。"""
    if layout.floating:
        return layout.allowed is None or layout.allowed[0] <= exact <= layout.allowed[1]
    code = half_even(exact)
    return layout.allowed[0] <= code <= layout.allowed[1] or code in layout.invalid


def nearest_allowed(layout: Layout, exact: Fraction) -> int:
    """离算出的值最近的允许的码，一样近取较小的：从算出的值往两边一个一个试。参数: layout (Layout): 信号；exact (Fraction): 没有取整的码。
    返回: int。异常: ValueError为没有允许的码。"""
    low, high = layout.allowed
    start = min(max(math.floor(exact), low), high)
    below = next((code for code in range(start, low - 1, -1) if is_allowed(layout, code)), None)
    above = next((code for code in range(start + 1, high + 1) if is_allowed(layout, code)), None)
    found = [code for code in (below, above) if code is not None]
    if not found:
        raise ValueError('no allowed code')
    return min(found, key=lambda code: (abs(code - exact), code))


def nearest_float32(exact: Fraction) -> float:
    """最近的单精度浮点数：在附近几个单精度数里比较距离，一样近取尾数为偶数的。参数: exact (Fraction): 数。返回: float。异常: OverflowError为太大。"""
    near = struct.unpack('<I', struct.pack('<f', float(exact)))[0]
    options = []
    for bits in range(max(near - 2, 0), near + 3):
        value = struct.unpack('<f', struct.pack('<I', bits))[0]
        if math.isfinite(value):
            options.append((abs(Fraction(value) - exact), bits & 1, value))
    return min(options)[2]


def smooth_slopes(knots: list) -> list:
    """一段里各点的斜率，照方案第7小节的公式一条一条写。

    参数: knots (list): [(时刻纳秒, 码Fraction), ...]，时刻严格递增，至少两个。返回: 斜率（码每纳秒）的列表。异常: 无。
    """
    last = len(knots) - 1
    h = [Fraction(knots[i + 1][0] - knots[i][0]) for i in range(last)]
    d = [(knots[i + 1][1] - knots[i][1]) / h[i] for i in range(last)]
    if last == 1:
        return [d[0], d[0]]

    def sign(value: Fraction) -> int:
        """正负号。参数: value (Fraction): 数。返回: 1、0或-1。异常: 无。"""
        return (value > 0) - (value < 0)

    def end(h0: Fraction, h1: Fraction, d0: Fraction, d1: Fraction) -> Fraction:
        """端点的斜率。参数: h0 (Fraction): 靠端点的一小段；h1 (Fraction): 再往里的一小段；d0 (Fraction): h0那段的斜率；d1 (Fraction): h1那段的斜率。
        返回: Fraction。异常: 无。"""
        m = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if sign(m) != sign(d0) or sign(m) == 0:
            return Fraction(0)
        return 3 * d0 if sign(d0) != sign(d1) and abs(m) > 3 * abs(d0) else m

    m = [end(h[0], h[1], d[0], d[1])]
    for i in range(1, last):
        if d[i - 1] * d[i] <= 0:
            m.append(Fraction(0))
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m.append((w1 + w2) / (w1 / d[i - 1] + w2 / d[i]))
    return m + [end(h[last - 1], h[last - 2], d[last - 1], d[last - 2])]


def smooth_value(points: list, index: int, moment: int) -> tuple:
    """平滑曲线在第index个点与下一个点之间某一时刻的码。

    参数: points (list): [(时刻纳秒, 码Fraction或None), ...]；index (int): 前面那个点的下标，它与下一个点都有值、不在同一时刻；moment (int): 时刻。
    返回: (码Fraction, 决定这个值的点的下标元组)：两端的斜率由各自和左右相邻的点算出，所以是同一段里从前一个的前一个到后一个的后一个。异常: 无。
    做法: 从这个点往两边找，遇到空点或同一时刻的两个点就停，得到它所在的一段；再照方案里的四个基函数相加。
    """
    def linked(left: int) -> bool:
        """第left个点与下一个点在不在同一段。参数: left (int): 下标。返回: bool。异常: 无。"""
        return (0 <= left < len(points) - 1 and points[left][1] is not None and points[left + 1][1] is not None
                and points[left][0] != points[left + 1][0])
    start, stop = index, index + 1
    while linked(start - 1):
        start -= 1
    while linked(stop):
        stop += 1
    knots = points[start:stop + 1]
    slopes, i = smooth_slopes(knots), index - start
    h = knots[i + 1][0] - knots[i][0]
    s = Fraction(moment - knots[i][0], h)
    value = ((2 * s**3 - 3 * s**2 + 1) * knots[i][1] + (s**3 - 2 * s**2 + s) * h * slopes[i]
             + (-2 * s**3 + 3 * s**2) * knots[i + 1][1] + (s**3 - s**2) * h * slopes[i + 1])
    return value, tuple(range(max(start, index - 1), min(stop, index + 2) + 1))


def pick(points: list, connect: str, outside: str, moment: int) -> tuple:
    """按第4小节的四步找出一帧的值。

    参数: points (list): [(时刻纳秒, 码Fraction或None), ...]；connect (str): previous、linear或smooth；outside (str): keep或hold；moment (int): 这一帧的时刻。
    返回: ('outside'或'empty'或'value', 码Fraction或None, 是不是点本身的值, 用到的点的下标元组)。异常: 无。
    """
    if moment < points[0][0] or moment > points[-1][0]:
        if outside == 'keep':
            return 'outside', None, False, ()
        if moment < points[0][0]:
            index = [value is not None for _, value in points].index(True)
        else:
            index = len(points) - 1
        value = points[index][1]
        return ('empty', None, False, ()) if value is None else ('value', value, True, (index,))
    index = 0
    for number, (time, _) in enumerate(points):
        if time <= moment:
            index = number
    time, value = points[index]
    if value is None:
        return 'empty', None, False, ()
    if connect != 'previous' and time != moment and index + 1 < len(points) and points[index + 1][1] is not None:
        later, target = points[index + 1]
        if connect == 'smooth':
            exact, used = smooth_value(points, index, moment)
            return 'value', exact, False, used
        share = Fraction(moment - time, later - time)
        return 'value', value + (target - value) * share, False, (index, index + 1)
    return 'value', value, True, (index,)


def pick_repeated(points: list, options: dict, moment: int) -> tuple:
    """按第10小节的三步找出一帧在重复的表里的值。

    参数: points (list): [(时刻纳秒, 码Fraction或None), ...]；options (dict): connect、outside，重复时另有repeat（遍数或'forever'）与period（一遍的纳秒数）；
        moment (int): 这一帧的时刻。
    返回: 与pick相同。异常: 无。
    """
    connect, outside = options['connect'], options['outside']
    first, (last, value) = points[0][0], points[-1]
    if options.get('repeat') is None or moment < first:
        return pick(points, connect, outside, moment)
    tail = ('empty', None, False, ()) if value is None else ('value', value, True, (len(points) - 1,))  # 最后一个点自己的值。
    begin, passes = first, 0
    while True:
        if passes == options['repeat']:
            # 全部各遍都放完了：恰好在末端的取最后一个点，更晚的是表后。
            return tail if moment == begin or outside == 'hold' else ('outside', None, False, ())
        if moment < begin + options['period']:
            break
        begin, passes = begin + options['period'], passes + 1
    inner = first + (moment - begin)
    return tail if inner > last else pick(points, connect, outside, inner)


def settle(layout: Layout, exact: Fraction, own: bool, overflow: str) -> tuple:
    """把算出的码定成写入的码。

    参数: layout (Layout): 信号；exact (Fraction): 没有取整的码；own (bool): 是不是点本身的值；overflow (str): error或clamp。
    返回: (码或浮点数, 是不是被饱和过)。异常: ArithmeticError为越界而overflow是error。
    """
    if layout.floating:
        cut = layout.allowed is not None and not layout.allowed[0] <= exact <= layout.allowed[1]
        if cut and overflow == 'error':
            raise ArithmeticError('out of range')
        if cut:
            exact = min(layout.allowed, key=lambda end: abs(end - exact))
        return (nearest_float32(exact) if layout.length == 32 else float(exact)), cut
    code = half_even(exact)
    if is_allowed(layout, code) or own and point_fits(layout, exact):
        return code, False
    if overflow == 'error':
        raise ArithmeticError('out of range')
    return nearest_allowed(layout, exact), True


def put(layout: Layout, payload: bytes, code: 'int | float') -> bytes:
    """把一个码按DBC的位号一位一位放进数据字节。

    参数: layout (Layout): 信号；payload (bytes): 原来的数据字节；code (int | float): 码，浮点信号为要写的数。返回: 新的数据字节。异常: IndexError为帧太短。
    """
    if layout.floating:
        bits = struct.unpack('<I' if layout.length == 32 else '<Q', struct.pack('<f' if layout.length == 32 else '<d', code))[0]
    else:
        bits = code % (1 << layout.length)
    result = bytearray(payload)
    position = layout.start
    for number in range(layout.length):
        # Intel从最低位往高位走，位号逐个加1；Motorola从最高位往低位走，字节内位号减1，走完一个字节接下一个字节的第7位。
        bit = bits >> (number if layout.intel else layout.length - 1 - number) & 1
        byte, place = divmod(position, 8)
        result[byte] = result[byte] & ~(1 << place) | bit << place
        if layout.intel:
            position += 1
        else:
            position = position - 1 if place else position + 15
    return bytes(result)


def edit_frames(layout: Layout, points: list, options: dict, frames: list) -> dict:
    """按取值表改一串帧，并给出各项计数。

    参数: layout (Layout): 信号；points (list): [(时刻纳秒, 码Fraction或None), ...]；options (dict): connect、outside、overflow，重复时另有repeat、period（见pick_repeated）；
        frames (list): [(时刻纳秒, 数据字节), ...]，数据都够长。
    返回: dict：payloads（改后的数据）、outside、empty、clamped、changed、unchanged、error（没饱和的帧里最大的取整误差，码Fraction）、
        codes（写入的码的列表）、used（用到的点的下标集合）。
    异常: ArithmeticError为某一帧算出的值越界而overflow是error。
    """
    result = dict(payloads=[], outside=0, empty=0, clamped=0, changed=0, unchanged=0, error=Fraction(0), codes=[], used=set())
    for moment, payload in frames:
        state, exact, own, used = pick_repeated(points, options, moment)
        if state != 'value':
            result[state] += 1
            result['payloads'].append(payload)
            continue
        code, cut = settle(layout, exact, own, options['overflow'])
        result['used'] |= set(used)
        result['clamped'] += cut
        result['codes'].append(code)
        if not cut and not layout.floating:
            result['error'] = max(result['error'], abs(code - exact))
        new = put(layout, payload, code)
        result['changed' if new != payload else 'unchanged'] += 1
        result['payloads'].append(new)
    return result
