"""原始报文直接导出的公共部分：帧批、退回信号、时间换算与按行搬运（FIX-EXPORT-01）。

“直接导出”指不为每一帧建立对象：把ASC或BLF文件按块读进数组，用数组运算找出每一帧的时间和字节范围，
同格式时只改时间那几个字节，跨格式时整批换成另一种格式的字节，再按时间先后写出。本模块放两种格式共用的东西：
- DirectExportUnsupported：文件内容不在直接导出认得的范围内。调用方收到后整次导出改走原有的逐帧路径，由原路径处理或报出原错误。
- FrameColumns、FrameBatch：一批帧的字段与字节位置。同一批的帧来自同一个文件、按文件内先后排列。
- float_seconds_ns：把一列浮点秒换成纳秒，结果与逐帧读取BLF时用的换算逐位相同（窗口边界上的帧因此与分析一致）。
- gather_rows、write_asc_times：按给定先后搬运若干行字节；在行首的时间字段里写入新的时间文字。
输入输出都是numpy数组，不读写文件，不依赖python-can。数组形状在各函数说明里给出；除特别说明外不修改传入的数组。
"""

import numpy as np

KIND_DATA = 0  # 经典数据帧。
KIND_REMOTE = 1  # 经典远程帧。
KIND_ERROR = 2  # 错误帧。
KIND_FD = 3  # CAN FD帧。
FLAG_TX = 0x01  # 发送方向；与BLF报文对象的标志位相同。
FLAG_REMOTE = 0x80  # 远程帧；与BLF报文对象的标志位相同。
FLAG_REMOTE_NO_DLC = 0x40  # 仅内部使用：ASC远程帧没有写DLC，不能无损写成BLF。
EXTENDED_BIT = 0x80000000  # 扩展帧标志，放在ID的最高位；与BLF报文对象相同。
POW10 = 10 ** np.arange(19, dtype=np.int64)  # 10的0至18次方。
_NS_FACTOR = 1953125  # 5的9次方：秒×10^9 = 秒×5^9×2^9。


class DirectExportUnsupported(Exception):
    """文件内容不在直接导出认得的范围内；调用方应让整次导出改走原有的逐帧路径。"""


class FrameColumns:
    """一批帧的字段，跨格式转换时使用。

    各数组长度相同：channel为文件里写的通道号（从1开始，uint32）；identifier为报文ID，最高位为扩展帧标志（uint32）；
    flags为FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC的组合（uint8）；dlc为原DLC编码（uint8）；
    data形状为(帧数, 8)，没有用到的字节为0（uint8）。这五列只描述经典数据帧和远程帧。
    special为None，或与帧数等长的对象数组：错误帧、CAN FD帧等需要逐帧处理的帧在这里放原帧（LegacyRawFrame），
    其余位置为None；这些帧的前五列没有意义。
    """

    __slots__ = ('channel', 'identifier', 'flags', 'dlc', 'data', 'special')
    _ARRAYS = ('channel', 'identifier', 'flags', 'dlc', 'data')

    def __init__(self, channel, identifier, flags, dlc, data, special=None):
        """保存各列。参数: 见类说明，调用方保证长度一致。返回: None。异常: 无。"""
        self.channel, self.identifier, self.flags, self.dlc, self.data = channel, identifier, flags, dlc, data
        self.special = special

    @classmethod
    def empty(cls, count):
        """建立count行全零的列。参数: count为帧数。返回: FrameColumns。异常: 无。"""
        return cls(np.zeros(count, np.uint32), np.zeros(count, np.uint32), np.zeros(count, np.uint8),
                   np.zeros(count, np.uint8), np.zeros((count, 8), np.uint8))

    def take(self, selection):
        """取其中若干行。参数: selection为切片、布尔数组或下标数组。返回: 新的FrameColumns。异常: 无。"""
        return FrameColumns(self.channel[selection], self.identifier[selection], self.flags[selection],
                            self.dlc[selection], self.data[selection],
                            None if self.special is None else self.special[selection])

    @staticmethod
    def concatenate(parts):
        """把几批列首尾相接。参数: parts为FrameColumns列表，至少一个。返回: FrameColumns。异常: 无。"""
        if len(parts) == 1:
            return parts[0]
        special = None
        if any(part.special is not None for part in parts):
            # 没有特殊帧的那几批补上等长的None。
            special = np.concatenate([np.full(part.channel.size, None, dtype=object) if part.special is None else part.special
                                      for part in parts])
        return FrameColumns(*(np.concatenate([getattr(part, name) for part in parts]) for name in FrameColumns._ARRAYS), special)


class FrameBatch:
    """来自同一个文件的一批帧，按文件内先后排列。

    stamp_ns为文件内的时间（ASC为行时间，BLF为对象时间，int64纳秒，尚未加任何平移）；kind为帧型（KIND_*，uint8）。
    同格式导出用“行”：buffer是这一块的字节（uint8，只读），start、length为每帧在buffer里的起点与字节数（int64），
    ASC另有field，为行首到时间文字末尾的字节数（int64）。跨格式导出用columns（FrameColumns）。不需要的一组为None。
    origin为buffer第一个字节在文件里的位置（ASC按块读时给出，报错时由它算出物理行号，FIX-EXPORT-03），其余为None。
    line为各帧的物理行号（int64，按记录读ASC时给出，FIX-EXPORT-03），其余为None。
    """

    __slots__ = ('stamp_ns', 'kind', 'buffer', 'start', 'length', 'field', 'columns', 'origin', 'line')

    def __init__(self, stamp_ns: np.ndarray, kind: np.ndarray, *, buffer: 'np.ndarray | None' = None,
                 start: 'np.ndarray | None' = None, length: 'np.ndarray | None' = None, field: 'np.ndarray | None' = None,
                 columns: 'FrameColumns | None' = None, origin: 'int | None' = None, line: 'np.ndarray | None' = None):
        """保存各数组。
        参数: stamp_ns为文件内时间；kind为帧型；buffer为这一块的字节；start为各帧在buffer里的起点；length为各帧的字节数；
            field为ASC行首到时间文字末尾的字节数；columns为帧字段；origin为buffer在文件里的起点；line为各帧的物理行号
            （不需要的为None，含义见类说明）。
        返回: None。异常: 无。"""
        self.stamp_ns, self.kind, self.buffer = stamp_ns, kind, buffer
        self.start, self.length, self.field, self.columns = start, length, field, columns
        self.origin, self.line = origin, line

    def __len__(self):
        """返回帧数。参数: 无。返回: int。异常: 无。"""
        return int(self.stamp_ns.size)

    def take(self, selection: 'slice | np.ndarray') -> 'FrameBatch':
        """取其中若干帧，字节缓冲仍共用。参数: selection为切片、布尔数组或下标数组。返回: 新的FrameBatch。异常: 无。"""
        # 行的位置、时间字段宽度、行号和字段列都可能没有（为None），有的才取。
        start, length, field, line = (None if values is None else values[selection]
                                      for values in (self.start, self.length, self.field, self.line))
        return FrameBatch(self.stamp_ns[selection], self.kind[selection], buffer=self.buffer, start=start, length=length,
                          field=field, columns=None if self.columns is None else self.columns.take(selection), origin=self.origin,
                          line=line)


def float_seconds_ns(seconds):
    """把一列浮点秒换成整数纳秒，最近偶数舍入，与逐帧读取用的_float_seconds_ns逐位相同。

    参数: seconds为float64数组，每个值须有限且在0到2^33秒（约2242年）之间。返回: 同长度的int64数组。
    异常: DirectExportUnsupported为出现范围以外的值。
    算法: 浮点数写成m×2^e（m为53位整数），秒×10^9 = m×5^9÷2^s，其中s=44−（浮点指数）。把m拆成高低两段分别乘，
    64位整数里不会溢出；余数与一半比较决定进位，恰好一半时向偶数靠。小于2秒的值s过大，逐个用Python整数计算，数量很少。
    """
    seconds = np.ascontiguousarray(seconds, dtype=np.float64)
    result = np.empty(seconds.shape, dtype=np.int64)
    if not seconds.size:
        return result
    if not np.isfinite(seconds).all() or seconds.min() < 0.0 or seconds.max() >= 8589934592.0:
        raise DirectExportUnsupported('A BLF time is out of the range direct export can convert')
    small = seconds < 2.0
    large = ~small
    if large.any():
        mantissa, exponent = np.frexp(seconds[large])
        integer = np.ldexp(mantissa, 53).astype(np.int64)
        shift = (44 - exponent).astype(np.int64)  # 2秒到2^33秒时在11到42之间。
        low = integer & ((np.int64(1) << shift) - 1)
        product = low * _NS_FACTOR
        quotient = (integer >> shift) * _NS_FACTOR + (product >> shift)
        remainder = product & ((np.int64(1) << shift) - 1)
        half = np.int64(1) << (shift - 1)
        result[large] = quotient + ((remainder > half) | ((remainder == half) & ((quotient & 1) == 1)))
    if small.any():
        # 与_float_seconds_ns相同的整数比算法；只有文件头没有日期的BLF在开头两秒会走到这里。
        values = []
        for value in seconds[small].tolist():
            numerator, denominator = value.as_integer_ratio()
            quotient, remainder = divmod(numerator * 1000000000, denominator)
            if remainder * 2 > denominator or remainder * 2 == denominator and quotient & 1:
                quotient += 1
            values.append(quotient)
        result[small] = values
    return result


def decimal_digits(values):
    """返回每个非负整数写成十进制的位数。参数: values为非负int64数组。返回: int64数组，0算1位。异常: 无。"""
    return np.searchsorted(POW10[1:], values, side='right') + 1


def gather_rows(buffer, start, length):
    """按给定先后把若干行字节搬进一块新的连续数组。

    参数: buffer为uint8数组；start、length为每行在buffer里的起点与字节数（int64，同长度，length须大于0），
        行的先后就是输出的先后，可以不按起点排序，也可以重复。
    返回: 新的uint8数组，长度为length之和。异常: 无。
    做法: 相邻两行在buffer里首尾相接时合成一段；段数少时逐段复制，段数多（帧来自两个文件、交替出现）时
        一次算出全部字节的下标再取，避免逐段循环。
    """
    count = int(start.size)
    if count == 0:
        return np.empty(0, dtype=np.uint8)
    end = start + length
    breaks = np.flatnonzero(start[1:] != end[:-1]) + 1
    if breaks.size <= max(256, count // 32):
        first = np.concatenate(([0], breaks))
        last = np.concatenate((breaks, [count])) - 1
        if first.size == 1:
            return buffer[int(start[0]):int(end[-1])].copy()
        return np.concatenate([buffer[int(start[a]):int(end[b])] for a, b in zip(first.tolist(), last.tolist())])
    # 差分法：输出第k个字节在buffer里的下标，除每行第一个字节外都比前一个大1。
    total = int(length.sum())
    step = np.ones(total, dtype=np.int64)
    position = np.cumsum(length) - length
    step[0] = start[0]
    step[position[1:]] = start[1:] - (end[:-1] - 1)
    return buffer[np.cumsum(step)]


def write_asc_times(buffer, end, width, line_ns):
    """在每行的时间字段里右对齐写入新的时间文字，字段里其余位置写空格。

    参数: buffer为可写uint8数组，原位修改；end为每行时间字段末尾（不含）在buffer里的位置（int64）；
        width为每行时间字段的字节数（int64，须不小于asc_time_width给出的宽度）；line_ns为要写的非负时间（int64纳秒）。
    返回: None。异常: 无；宽度不够属于调用方错误，调用方须先用asc_time_width核对并加宽。
    时间文字与原有写出规则相同：能精确到微秒时写6位小数，否则写9位。
    """
    if not line_ns.size:
        return
    seconds, nanos = np.divmod(line_ns, 1000000000)
    nine = nanos % 1000 != 0
    fraction = np.where(nine, nanos, nanos // 1000)
    decimals = np.where(nine, 9, 6)
    whole = decimal_digits(seconds)
    mixed = bool(nine.any()) and not bool(nine.all())
    for back in range(1, int(width.max()) + 1):
        # back为从字段末尾往前数的第几个字符：先是小数位，再是小数点，再是整数位，最前面补空格。
        index = back - decimals - 2  # 整数部分从低位数起的第几位；−1是小数点，更小是小数位。
        if mixed:
            digit = np.where(index < -1, fraction // POW10[np.minimum(back - 1, 8)],
                             seconds // POW10[np.clip(index, 0, 18)]) % 10
        elif back <= int(decimals[0]):
            digit = fraction // POW10[back - 1] % 10
        else:
            digit = seconds // POW10[min(max(back - int(decimals[0]) - 2, 0), 18)] % 10
        char = np.where(index == -1, 46, np.where(index >= whole, 32, 48 + digit)).astype(np.uint8)
        inside = back <= width
        if inside.all():
            buffer[end - back] = char
        else:
            buffer[(end - back)[inside]] = char[inside]


def asc_time_width(line_ns):
    """返回每个时间写成文字需要的字节数。参数: line_ns为非负int64纳秒数组。返回: int64数组。异常: 无。"""
    seconds, nanos = np.divmod(line_ns, 1000000000)
    return decimal_digits(seconds) + 1 + np.where(nanos % 1000 != 0, 9, 6)
