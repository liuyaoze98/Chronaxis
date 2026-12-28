"""两路报文逐帧比对的核心（CAN-TOOLS-02/B2，BL-05）：每帧的内容、配对规则与差异的汇总。

做什么: chronaxis can compare把A、B两边各自按时间归并成一路，逐组交给这里的比对器；比对器把两边的帧配成对，
    找出“内容不同”“时间不同”“只有A有”“只有B有”四类差异，交给DifferenceSink计数、留下明细与写差异表。
一帧的内容: 通道号、报文ID（标准帧与扩展帧不同）、帧型（数据帧、远程帧、错误帧、CAN FD帧）、DLC、数据字节、收发方向，
    CAN FD另有BRS、ESI两个标志；错误帧只比通道、时间与方向。CompareRule.ignore可去掉通道或方向（以及时间，见下）。
按时间比（默认）: 两边各自按时间排好，依次做三步，每一步在相同的key里按时间先后配对（两边从最早的帧开始，
    时间差不超过界限就配上，否则较早的一帧这一步落单），一帧只配一次：
    1. 内容相同、时间差不超过容差tolerance_ns → 相同；
    2. 剩下的帧里，通道、ID、帧型相同（数据、DLC或方向不同）、时间差不超过容差 → 内容不同；
    3. 再剩下的帧里，内容相同、时间差不超过时间窗window_ns，并且两帧之间没有别的同样内容的帧（不论哪一边、配没配上）→ 时间不同；
       这样周期报文缺一帧时不会把后面的帧挨个错开去配（见adjacent_pairs）；
    其余为只有A有、只有B有。
    为了不把整份文件放进内存，时间轴按固定长度分段（_SLAB_NS与时间窗取大者，段界是这个长度的整数倍，不随读取分批变化）：
    两边都读到“段尾＋时间窗＋容差”之后才处理这一段；配对时可看这段之后一个时间窗内的帧，但只确定较早一帧在本段的那些对，
    本段剩下的帧记为只有一边有。所以结果只由数据决定，与读取怎样分批无关；内存只与一段加一个时间窗内的帧数有关。
只比内容（ignore含'time'）: 每个报文（通道＋ID＋帧型）把两边的帧按先后排成两列，像比较两段文字那样对齐（见sequence_operations：
    逐个比到第一处不同，再试A多几帧、B多几帧或几帧不同，哪种能让后面重新对上就按哪种），相同的算相同；对不上的地方两边各有几帧时，
    前几帧一一记为内容不同，多出的记为只有一边有。内容完全相同的帧多了或少了一帧时分不出是哪一帧，记在对齐到的最后。
    按报文分批对齐，每批最多_BLOCK帧，还没读完时留_MARGIN帧到下一批再对，避免把批尾的错位当成差异。
输入输出: numpy数组；不读写文件（差异表由调用方给的写入函数写）。
"""

from dataclasses import dataclass, field

import numpy as np

from .channel_map import row_channels
from .direct_frames import FLAG_BRS, FLAG_ESI, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE, stacked_data

IGNORABLE = ('time', 'channel', 'direction')  # 可以不比的项。
_USED = np.where(np.arange(8) < np.arange(9)[:, None], 255, 0).astype(np.uint8)  # 第k行：数据有k个字节时，8个字节里哪些是数据（255）。
KIND_WORDS = {KIND_DATA: 'data', KIND_REMOTE: 'remote', KIND_ERROR: 'error', KIND_FD: 'FD'}  # 帧型的英文名。
ONLY_A, ONLY_B, CONTENT, TIME = 'only in A', 'only in B', 'different content', 'different time'  # 四类差异的写法。
DIFFERENCE_KINDS = (ONLY_A, ONLY_B, CONTENT, TIME)
DETAIL_LIMIT = 1000  # 比对报告里最多列出的差异处数；全部差异另由差异表给出。
_SLAB_NS = 10**9  # 按时间比时分段处理的最短段长（1秒）。
_BLOCK = 4096  # 只比内容时每个报文每批最多对齐的帧数。
_MARGIN = 64  # 只比内容、还没读完时每批留到下一批再对的帧数。
_INFINITY = 2**63 - 1  # 一边读完后的“已读到的时间”。
_EMPTY = np.zeros(0, np.int64)  # 某个报文在一边没有帧时的行号数组。
_MASK = (1 << 64) - 1
_TIME_CELLS = 4096  # 记差异的时刻时，太多就分格，有时刻的格子最多留这么多个（每格留两个时刻）。
_TIME_ROOM = 2 * _TIME_CELLS  # 整理之后至少还放得下多少个时刻。


@dataclass(frozen=True)
class CompareRule:
    """比较口径。

    tolerance_ns为“同一时刻”的容差（纳秒，默认1微秒）；window_ns为“时间不同”的最大时间差（默认1秒），不小于容差；
    ignore为不比的项（'time'、'channel'、'direction'的集合）；lower_ns、upper_ns为只比这段时间（分析时间，含起点不含终点），
    None表示那一侧不限。
    """

    tolerance_ns: int = 1000  # 两帧时间差不超过它就算同一时刻（纳秒）。
    window_ns: int = 10**9  # 内容相同、时间差超过容差但不超过它时记为时间不同（纳秒）。
    ignore: frozenset = field(default_factory=frozenset)  # 不比的项：'time'、'channel'、'direction'。
    lower_ns: 'int | None' = None  # 只比这个时刻及以后的帧（分析时间纳秒）；None表示不限。
    upper_ns: 'int | None' = None  # 只比这个时刻以前的帧（不含）；None表示不限。

    def __post_init__(self) -> None:
        """核对口径。参数: 无。返回: None。异常: ValueError为容差、时间窗不是非负整数、时间窗小于容差、ignore有不认识的项。"""
        for name in ('tolerance_ns', 'window_ns'):
            value = getattr(self, name)
            if type(value) is not int or value < 0:
                raise ValueError(f'{name} must be a whole number of nanoseconds, 0 or more')
        if self.window_ns < self.tolerance_ns:
            raise ValueError('The time window cannot be shorter than the time tolerance')
        if type(self.ignore) is not frozenset or not self.ignore <= set(IGNORABLE):
            raise ValueError('ignore can only hold time, channel and direction')

    @property
    def by_time(self) -> bool:
        """是否按时间比。参数: 无。返回: bool。异常: 无。"""
        return 'time' not in self.ignore


def _mix(values: np.ndarray) -> np.ndarray:
    """把一列64位整数打散成摘要（splitmix64的收尾步骤）。参数: values为uint64数组。返回: 新的uint64数组。异常: 无。
    整数乘法按2的64次方取模（numpy无符号整数自然回绕），只用来分组比较，不作加密用途。"""
    mixed = values.astype(np.uint64, copy=True)
    mixed ^= mixed >> np.uint64(30)
    mixed *= np.uint64(0xBF58476D1CE4E5B9)
    mixed ^= mixed >> np.uint64(27)
    mixed *= np.uint64(0x94D049BB133111EB)
    mixed ^= mixed >> np.uint64(31)
    return mixed


class FrameSet:
    """一边的一批帧（列式）：比对需要的字段、出处与两种摘要。

    各数组长度相同：time为分析时间（int64纳秒）；file为来自第几个文件（int32，按这一边文件的先后，从0起）；
    ordinal为文件里第几帧（int64，从1起）；channel为通道号（int64，从1起，原帧没有整数通道时为-1）；
    ident为报文ID，扩展帧加上EXTENDED_BIT（int64；错误帧为-1）；kind为帧型（uint8，KIND_*）；tx为是否发送方向（bool）；
    dlc为DLC编码（uint8，CAN FD帧为数据字节数）；data为数据字节（(n, 宽度) uint8，没有的字节为0；宽度是8的倍数，有CAN FD帧时按最长的一帧取）；
    size为数据字节数（int64）；fd为CAN FD标志（uint8，BRS为1、ESI为2）；message为“通道＋ID＋帧型”的摘要，content为整帧内容的摘要（uint64），
    两者都按比较口径去掉不比的项后算出。
    """

    __slots__ = ('time', 'file', 'ordinal', 'channel', 'ident', 'kind', 'tx', 'dlc', 'data', 'size', 'fd', 'message', 'content')  # 各列的名字，含义见类说明。
    _FIELDS = __slots__  # 取子集、接起来时逐列处理的列名，与__slots__相同。

    def __init__(self, **arrays: np.ndarray) -> None:
        """保存各列。参数: arrays为全部字段（见类说明）。返回: None。异常: 无（调用方保证长度一致）。"""
        for name in self._FIELDS:
            setattr(self, name, arrays[name])

    def __len__(self) -> int:
        """帧数。参数: 无。返回: int。异常: 无。"""
        return int(self.time.size)

    @classmethod
    def empty(cls) -> 'FrameSet':
        """没有帧的FrameSet。参数: 无。返回: FrameSet。异常: 无。"""
        return cls(time=np.zeros(0, np.int64), file=np.zeros(0, np.int32), ordinal=np.zeros(0, np.int64),
                   channel=np.zeros(0, np.int64), ident=np.zeros(0, np.int64), kind=np.zeros(0, np.uint8),
                   tx=np.zeros(0, bool), dlc=np.zeros(0, np.uint8), data=np.zeros((0, 8), np.uint8), size=np.zeros(0, np.int64),
                   fd=np.zeros(0, np.uint8), message=np.zeros(0, np.uint64), content=np.zeros(0, np.uint64))

    @classmethod
    def from_batch(cls, batch: 'FrameBatch', keys: np.ndarray, file: int, first: int, rule: CompareRule) -> 'FrameSet':
        """由直接导出交出的一段帧建立FrameSet。

        参数:
            batch (FrameBatch): 一段帧（带帧字段columns）。
            keys (np.ndarray): 这段帧的分析时间（int64）。
            file (int): 这段帧来自这一边的第几个文件（从0起）。
            first (int): 这段第一帧在文件里的序号（从0起；FrameSet里存为从1起）。
            rule (CompareRule): 比较口径（决定摘要里去掉哪些项）。
        返回: FrameSet。异常: ValueError为没有帧字段。
        整批取列；错误帧与不规整的CAN FD帧逐帧从原帧取（它们在帧字段里只放原帧）。
        BLF的经典帧固定存8个字节，DLC以外的几个可能是记录设备留下的残值，不是这一帧的数据：清成0再比（BUG-COMPARE-001）。
        """
        columns = batch.columns
        if columns is None:
            raise ValueError('Comparison needs the frame fields of every frame')
        count = len(batch)
        kind = batch.kind.astype(np.uint8)
        channel = row_channels(kind, columns)
        identifier, data, size = columns.filled(kind)
        ident, tx, dlc = identifier.astype(np.int64), (columns.flags & FLAG_TX) != 0, columns.dlc.astype(np.uint8)
        fast = kind == KIND_FD
        # CAN FD帧的DLC按数据字节数比，另比两个标志：BRS记1、ESI记2。
        dlc = np.where(fast, size, dlc).astype(np.uint8)
        fd = np.where(fast, (columns.flags & (FLAG_BRS | FLAG_ESI)) // FLAG_BRS, 0).astype(np.uint8)
        width = -(-data.shape[1] // 8) * 8
        if width > data.shape[1]:
            data = np.concatenate((data, np.zeros((count, width - data.shape[1]), np.uint8)), axis=1)
        data = np.ascontiguousarray(data, dtype=np.uint8)
        short = np.flatnonzero(~fast & (size < 8))
        if short.size and bool((data[short, :8] & ~_USED[size[short]]).any()):
            data = data.copy()
            data[short, :8] &= _USED[size[short]]
        kept = np.flatnonzero(columns.kept()).tolist()
        for row in kept:
            # 放了原帧的帧：错误帧只留通道与方向；CAN FD帧取DLC与两个标志。原帧的收发方向为None（CSV没给）时算接收。
            frame = columns.special[row]
            tx[row] = frame.is_rx is False
            if fast[row]:
                dlc[row] = frame.dlc
                fd[row] = int(bool(frame.bitrate_switch)) | int(bool(frame.error_state_indicator)) << 1
        error = kind == KIND_ERROR
        if error.any():
            data = data.copy()
            ident[error], dlc[error], size[error], data[error] = -1, 0, 0, 0
        result = cls(time=np.asarray(keys, dtype=np.int64), file=np.full(count, file, np.int32),
                     ordinal=np.arange(first + 1, first + 1 + count, dtype=np.int64), channel=channel, ident=ident, kind=kind,
                     tx=tx, dlc=dlc, data=data, size=size, fd=fd, message=np.zeros(count, np.uint64), content=np.zeros(count, np.uint64))
        result._digest(rule)
        return result

    def _digest(self, rule: CompareRule) -> None:
        """按比较口径算两种摘要。参数: rule (CompareRule): 比较口径（ignore决定去掉通道或方向）。返回: None（写入message、content）。异常: 无。
        message＝通道（不比通道时为0）、ID、帧型；content＝message再加DLC、方向（不比方向时不加）、CAN FD标志与数据字节；
        CAN FD帧再并入数据字节数与第8字节以后的内容：每8个字节算一个数，打散后乘上各自的奇数再相加；全0的不起作用，所以与数据列有多宽无关。"""
        channel = np.zeros(len(self), np.uint64) if 'channel' in rule.ignore else self.channel.astype(np.uint64)
        message = _mix(_mix(_mix(channel) ^ self.ident.astype(np.uint64)) ^ self.kind.astype(np.uint64))
        direction = np.zeros(len(self), np.uint64) if 'direction' in rule.ignore else self.tx.astype(np.uint64) << np.uint64(8)
        small = self.dlc.astype(np.uint64) | direction | (self.fd.astype(np.uint64) << np.uint64(9))
        words = self.data.view(np.uint64).reshape(len(self), self.data.shape[1] // 8)
        content = _mix(_mix(message ^ _mix(small)) ^ words[:, 0])
        rows = np.flatnonzero(self.kind == KIND_FD)
        if rows.size:
            extra = _mix(self.size[rows].astype(np.uint64) + np.uint64(1))
            for place in range(1, words.shape[1]):
                extra += _mix(words[rows, place]) * np.uint64(2 * place + 1)
            content[rows] = _mix(content[rows] ^ extra)
        self.message, self.content = message, content

    def take(self, selection: 'np.ndarray | slice') -> 'FrameSet':
        """取其中若干帧。参数: selection为下标数组、布尔数组或切片。返回: 新的FrameSet。异常: 无。"""
        return FrameSet(**{name: getattr(self, name)[selection] for name in self._FIELDS})

    @staticmethod
    def concatenate(parts: 'list[FrameSet]') -> 'FrameSet':
        """把几批接起来。参数: parts为FrameSet列表（可为空）。返回: 新的FrameSet。异常: 无。数据列的宽度取最宽的。"""
        parts = [part for part in parts if len(part)]
        if not parts:
            return FrameSet.empty()
        if len(parts) == 1:
            return parts[0]
        return FrameSet(data=stacked_data([part.data for part in parts]),
                        **{name: np.concatenate([getattr(part, name) for part in parts]) for name in FrameSet._FIELDS if name != 'data'})

    def payload(self, row: int) -> bytes:
        """第row帧的数据字节（经典帧按DLC、最多8个；远程帧与错误帧没有）。参数: row (int): 第几帧（从0数）。返回: bytes。异常: 无。"""
        return bytes(self.data[row][:int(self.size[row])])


def pair_by_key(key_a: np.ndarray, time_a: np.ndarray, key_b: np.ndarray, time_b: np.ndarray, limit: int) -> tuple:
    """在相同key里按时间先后配对：两边从最早的帧开始，时间差不超过limit就配上，否则较早的一帧落单、看它的下一帧。

    参数:
        key_a (np.ndarray): A边各帧的key（uint64）。
        time_a (np.ndarray): A边各帧的时间（int64），与key_a一一对应。
        key_b (np.ndarray): B边各帧的key（uint64）。
        time_b (np.ndarray): B边各帧的时间（int64），与key_b一一对应。
        limit (int): 允许的最大时间差（纳秒）。
    返回: (A边下标数组, B边下标数组)，一一对应的配对，按A边的key与时间排好。异常: 无。
    做法: 两边各按(key, 时间)排好；某个key两边帧数相同、按先后逐个时间差都不超过limit时整组配上（数组运算，大部分帧走这条路）；
        其余的key逐帧用两个指针走一遍。两条路给出的配对相同。
    """
    empty = (np.zeros(0, np.int64), np.zeros(0, np.int64))
    if not key_a.size or not key_b.size:
        return empty
    order_a, order_b = np.lexsort((time_a, key_a)), np.lexsort((time_b, key_b))
    sorted_ka, sorted_ta = key_a[order_a], time_a[order_a]
    sorted_kb, sorted_tb = key_b[order_b], time_b[order_b]
    unique_a, start_a, count_a = np.unique(sorted_ka, return_index=True, return_counts=True)
    unique_b, start_b, count_b = np.unique(sorted_kb, return_index=True, return_counts=True)
    _, index_a, index_b = np.intersect1d(unique_a, unique_b, assume_unique=True, return_indices=True)
    if not index_a.size:
        return empty
    pairs_a, pairs_b = [], []
    slow = np.ones(index_a.size, dtype=bool)
    equal = np.flatnonzero(count_a[index_a] == count_b[index_b])
    if equal.size:
        # 快速路径：两边帧数相同的key，按先后逐个比时间差；整组都不超过limit的直接配上。
        lengths = count_a[index_a[equal]]
        total = int(lengths.sum())
        offsets = np.arange(total, dtype=np.int64) - np.repeat(np.cumsum(lengths) - lengths, lengths)
        where_a = np.repeat(start_a[index_a[equal]], lengths) + offsets
        where_b = np.repeat(start_b[index_b[equal]], lengths) + offsets
        close = np.abs(sorted_ta[where_a] - sorted_tb[where_b]) <= limit
        whole = np.logical_and.reduceat(close, np.cumsum(lengths) - lengths)
        keep = np.repeat(whole, lengths)
        pairs_a.append(order_a[where_a[keep]])
        pairs_b.append(order_b[where_b[keep]])
        slow[equal[whole]] = False
    for group in np.flatnonzero(slow).tolist():
        # 慢路径：两个指针按时间先后走，时间差在界限内就配上，否则较早的一帧落单。
        a0, b0 = int(start_a[index_a[group]]), int(start_b[index_b[group]])
        a1, b1 = a0 + int(count_a[index_a[group]]), b0 + int(count_b[index_b[group]])
        found_a, found_b = [], []
        i, j = a0, b0
        while i < a1 and j < b1:
            delta = int(sorted_ta[i]) - int(sorted_tb[j])
            if abs(delta) <= limit:
                found_a.append(i)
                found_b.append(j)
                i += 1
                j += 1
            elif delta < 0:
                i += 1
            else:
                j += 1
        if found_a:
            pairs_a.append(order_a[np.array(found_a, np.int64)])
            pairs_b.append(order_b[np.array(found_b, np.int64)])
    if not pairs_a:
        return empty
    return np.concatenate(pairs_a), np.concatenate(pairs_b)


_RESYNC_SHIFT = 16  # 只比内容时，一处不同之后最多试几帧的错位来重新对上。
_RESYNC_CHECK = 16  # 判断“重新对上”时要连着相同的帧数（剩下不够时用剩下的全部）。


def sequence_operations(first: np.ndarray, second: np.ndarray) -> list:
    """把两列摘要对齐，给出与difflib的get_opcodes相同形式的操作（'equal'、'delete'、'insert'、'replace'）。

    参数: first (np.ndarray): A边一列内容摘要（uint64），按先后；second (np.ndarray): B边一列内容摘要（uint64），按先后。
    返回: [(操作, i1, i2, j1, j2)]，依次覆盖两列的全部位置。异常: 无。
    做法: 先用数组比出连着相同的一段；遇到不同时，试错位1至_RESYNC_SHIFT帧的“A多几帧”“B多几帧”“几帧不同”，
        取之后连着相同最长的一种（最多看_RESYNC_CHECK帧，至少要4帧或到头；一样长时错位小的优先，同一错位按几帧不同、A多、B多）；
        都对不上时记1帧不同，接着往下比。
        不用difflib：周期报文内容常常不变，difflib在大量重复的摘要上会慢到不可用；这里大部分帧走数组比较，与帧数成正比。
    """
    operations = []
    size_a, size_b = int(first.size), int(second.size)
    i = j = 0
    while i < size_a and j < size_b:
        span = min(size_a - i, size_b - j)
        different = np.flatnonzero(first[i:i + span] != second[j:j + span])
        run = int(different[0]) if different.size else span
        if run:
            operations.append(('equal', i, i + run, j, j + run))
            i, j = i + run, j + run
        if run == span:
            break
        # 各种错位都试一遍，取之后连着相同最长的一种（最多看_RESYNC_CHECK帧）；一样长时取错位小的，次序为几帧不同、A多、B多
        # （内容不变的周期报文里改了一帧时，“这一帧不同”比“B多一帧、A在后面多一帧”更合实情）。
        chosen, best = None, 0
        for shift in range(1, _RESYNC_SHIFT + 1):
            for tag, step_a, step_b in (('replace', shift, shift), ('delete', shift, 0), ('insert', 0, shift)):
                if i + step_a > size_a or j + step_b > size_b:
                    continue
                check = min(_RESYNC_CHECK, size_a - i - step_a, size_b - j - step_b)
                if check <= 0:
                    # 错位后有一边到头了：两边同时到头最好；只有一边到头时算不上重新对上。
                    if i + step_a == size_a and j + step_b == size_b and best < 1:
                        chosen, best = (tag, step_a, step_b), 1
                    continue
                mismatch = np.flatnonzero(first[i + step_a:i + step_a + check] != second[j + step_b:j + step_b + check])
                run = int(mismatch[0]) if mismatch.size else check
                if run > best:
                    chosen, best = (tag, step_a, step_b), run
            if best >= _RESYNC_CHECK:
                break
        # 之后连着相同的帧太少（不到4帧，也没到头）时不算重新对上，只记1帧不同，接着往下比。
        if chosen is not None and best < min(4, size_a - i, size_b - j) and best < _RESYNC_CHECK:
            chosen = None
        tag, step_a, step_b = chosen or ('replace', 1, 1)
        operations.append((tag, i, i + step_a, j, j + step_b))
        i, j = i + step_a, j + step_b
    if i < size_a:
        operations.append(('delete', i, size_a, j, j))
    elif j < size_b:
        operations.append(('insert', i, i, j, size_b))
    return operations


def adjacent_pairs(content_a: np.ndarray, time_a: np.ndarray, free_a: np.ndarray, content_b: np.ndarray, time_b: np.ndarray,
                   free_b: np.ndarray, window: int) -> tuple:
    """“时间不同”的配对：内容相同、按时间排在相邻位置（中间没有别的同样内容的帧）、分属两边、都还没配上、时间差不超过window。

    参数:
        content_a (np.ndarray): A边各帧的内容摘要（uint64），含已经配上的帧（它们挡在中间时两帧就不相邻）。
        time_a (np.ndarray): A边各帧的时间（int64）。
        free_a (np.ndarray): A边各帧是否还没配上（bool）。
        content_b (np.ndarray): B边各帧的内容摘要（uint64），含已经配上的帧。
        time_b (np.ndarray): B边各帧的时间（int64）。
        free_b (np.ndarray): B边各帧是否还没配上（bool）。
        window (int): 时间窗（纳秒）。
    返回: (A边下标数组, B边下标数组)，一一对应。异常: 无。
    做法: 两边的帧按(内容, 时间, 边)排成一列；相邻两项满足条件就是一条候选边。连着的几条候选边（A、B、A……交替）从早到晚
        两两取一条（第1、3、5……条），每帧只配一次。整批数组运算，与读取怎样分批无关。
    """
    empty = (np.zeros(0, np.int64), np.zeros(0, np.int64))
    size_a = int(time_a.size)
    if not size_a or not time_b.size or not free_a.any() or not free_b.any():
        return empty
    content = np.concatenate([content_a, content_b])
    time = np.concatenate([time_a, time_b])
    side = np.concatenate([np.zeros(size_a, np.int8), np.ones(time_b.size, np.int8)])
    free = np.concatenate([free_a, free_b])
    order = np.lexsort((side, time, content))
    sorted_c, sorted_t, sorted_s, sorted_f = content[order], time[order], side[order], free[order]
    edge = ((sorted_c[1:] == sorted_c[:-1]) & (sorted_s[1:] != sorted_s[:-1]) & sorted_f[1:] & sorted_f[:-1]
            & (sorted_t[1:] - sorted_t[:-1] <= window))
    where = np.flatnonzero(edge)
    if not where.size:
        return empty
    # 连着的候选边算一串，每串从第一条起隔一条取一条（左边的帧先配）。
    starts = np.r_[True, where[1:] != where[:-1] + 1]
    run = np.maximum.accumulate(np.where(starts, where, 0))
    chosen = where[(where - run) % 2 == 0]
    left, right = order[chosen], order[chosen + 1]
    in_a = np.where(left < size_a, left, right)
    in_b = np.where(left < size_a, right, left) - size_a
    return in_a.astype(np.int64), in_b.astype(np.int64)


class DifferenceTimes:
    """一类差异的时刻，给HTML报告的差异位置图用（HTML-REPORT-01/B3）。内存固定：最多留16384个时刻（128 KiB）。

    放得下时全部留着。放不下时按时间分格，每格只留最早与最晚两个；格宽是2的整数次方纳秒，从1纳秒起加倍，
    直到有时刻的格子不超过4096个。这时格宽不到全部时刻跨度的1/2000（窄一半时有时刻的格子已超过4096个），而图最宽1000个像素列、画的范围不小于这个跨度，
    所以一格最多碰到相邻两个像素列，这两列有没有差异由最早与最晚两个时刻就能定：按像素合并的结果与留着全部时刻时相同。
    count为一共收下多少个。
    """

    def __init__(self) -> None:
        """建立空的记录。参数: 无。返回: None。异常: 无。"""
        self.count = 0
        self._shift = 0  # 格宽是2的几次方纳秒；只增不减，各次整理的格子因此一格套一格。
        self._size = 0  # 已放了几个。
        self._kept = np.empty(2 * _TIME_CELLS + _TIME_ROOM, np.int64)

    def add(self, times: np.ndarray) -> None:
        """收下若干时刻，先后不限。参数: times (np.ndarray): 时刻（int64纳秒）。返回: None。异常: 无。"""
        self.count += int(times.size)
        for start in range(0, times.size, _TIME_ROOM):
            part = times[start:start + _TIME_ROOM]
            if self._size + part.size > self._kept.size:
                self._thin()
            self._kept[self._size:self._size + part.size] = part
            self._size += part.size

    def _thin(self) -> None:
        """分格，每格只留最早与最晚两个时刻。参数: 无。返回: None。异常: 无。"""
        times = np.sort(self._kept[:self._size])
        while True:
            edge = np.diff(times >> self._shift) != 0
            if int(np.count_nonzero(edge)) < _TIME_CELLS:
                break
            self._shift += 1
        kept = times[np.r_[True, edge] | np.r_[edge, True]]
        self._size = int(kept.size)
        self._kept[:self._size] = kept

    def items(self, limit: int) -> 'Iterator':
        """按色块图的写法逐个给出时刻，从早到晚。

        参数: limit (int): 图上一行最多单独画几个。返回: 迭代器，每项(时刻, None)。异常: 无。
        很多差异在同一时刻时，留下的可能不到limit个；这时重复最后一个，让总数仍然超过limit，图按“太多”处理。
        """
        times = np.sort(self._kept[:self._size]).tolist()
        for time in times:
            yield time, None
        for _ in range(min(self.count, limit + 1) - len(times)):
            yield times[-1], None


class DifferenceSink:
    """收下比对结果：计数、按报文的统计、前DETAIL_LIMIT处差异的明细，以及（要求时）逐处写进差异表。

    counts为各类差异与“相同”的帧对数；frames为两边参与比较的帧数；messages为{(通道, ID, 帧型): [A帧数, B帧数, 只有A, 只有B,
    内容不同, 时间不同]}；details为明细（dict列表，按时间先后，最多DETAIL_LIMIT项）；time_offsets为“时间不同”各对的B减A时间差的样本
    （最多10000个，用来提示两边时钟差）；write_row为None或逐处写差异表的函数（参数为一处差异的dict）；
    times为None，或每类差异各一个DifferenceTimes（写HTML报告时才有）。
    """

    def __init__(self, write_row: 'callable | None' = None, *, keep_times: bool = False) -> None:
        """建立空的汇总。参数: write_row (callable | None)：逐处写差异表的函数，None表示不写；keep_times (bool): 是否记下各类差异的时刻。
        返回: None。异常: 无。"""
        self.counts = dict.fromkeys(('same',) + DIFFERENCE_KINDS, 0)
        self.frames = [0, 0]
        self.messages = {}
        self.details = []
        self.time_offsets = []
        self.write_row = write_row
        self.times = {kind: DifferenceTimes() for kind in DIFFERENCE_KINDS} if keep_times else None

    @staticmethod
    def _message(frames: FrameSet, row: int) -> tuple:
        """一帧所属的报文。参数: frames (FrameSet): 一边的帧；row (int): 第几帧（从0数）。返回: (通道, ID, 帧型)。异常: 无。"""
        return int(frames.channel[row]), int(frames.ident[row]), int(frames.kind[row])

    def count_frames(self, side: int, frames: FrameSet) -> None:
        """记下一边参与比较的帧，并按报文累计帧数。参数: side (int): 0为A、1为B；frames (FrameSet): 这一边刚收下的帧。返回: None。异常: 无。"""
        self.frames[side] += len(frames)
        if not len(frames):
            return
        # (通道, ID, 帧型)拼成一个整数再分组（一维分组比按行分组快得多）：通道占高位，ID加1后不小于0（错误帧的-1变0），帧型占低2位。
        packed = ((frames.channel + 1) << 35) | ((frames.ident + 1) << 2) | frames.kind.astype(np.int64)
        keys, counts = np.unique(packed, return_counts=True)
        for key, count in zip(keys.tolist(), counts.tolist()):
            message = ((key >> 35) - 1, ((key >> 2) & 0x1FFFFFFFF) - 1, key & 3)
            self.messages.setdefault(message, [0] * 6)[side] += count

    def same(self, count: int) -> None:
        """记下相同的帧对数。参数: count (int): 这一批里相同的帧对数。返回: None。异常: 无。"""
        self.counts['same'] += count

    def add(self, kinds: list, side_a: FrameSet, rows_a: np.ndarray, side_b: FrameSet, rows_b: np.ndarray) -> None:
        """收下一批差异（同一批里按时间先后排好后再记）。

        参数: kinds (list): 每处差异的类别（DIFFERENCE_KINDS之一）；side_a (FrameSet): A边的帧；rows_a (np.ndarray): 每处差异在A边的行号
            （int64，A边没有这一帧时为-1）；side_b (FrameSet): B边的帧；rows_b (np.ndarray): 每处差异在B边的行号（B边没有时为-1）。
        返回: None。异常: write_row的异常。
        """
        if not kinds:
            return
        first = np.where(rows_a >= 0, side_a.time[np.maximum(rows_a, 0)] if len(side_a) else 0,
                         side_b.time[np.maximum(rows_b, 0)] if len(side_b) else 0)
        second = np.where(rows_b >= 0, side_b.time[np.maximum(rows_b, 0)] if len(side_b) else 0, first)
        if self.times is not None:
            # 差异的时刻与明细、差异表里写的相同：A边有这一帧时取A边的，否则取B边的。
            names = np.array(kinds)
            for kind, times in self.times.items():
                times.add(first[names == kind])
        for position in np.lexsort((second, first)).tolist():
            kind, row_a, row_b = kinds[position], int(rows_a[position]), int(rows_b[position])
            self.counts[kind] += 1
            message = self._message(side_a, row_a) if row_a >= 0 else self._message(side_b, row_b)
            self.messages.setdefault(message, [0] * 6)[2 + DIFFERENCE_KINDS.index(kind)] += 1
            if kind == TIME and len(self.time_offsets) < 10000:
                self.time_offsets.append(int(side_b.time[row_b]) - int(side_a.time[row_a]))
            if len(self.details) < DETAIL_LIMIT or self.write_row is not None:
                item = self._detail(kind, side_a, row_a, side_b, row_b)
                if len(self.details) < DETAIL_LIMIT:
                    self.details.append(item)
                if self.write_row is not None:
                    self.write_row(item)

    def _detail(self, kind: str, side_a: FrameSet, row_a: int, side_b: FrameSet, row_b: int) -> dict:
        """一处差异的明细。参数: kind (str): 差异的类别；side_a (FrameSet): A边的帧；row_a (int): A边的行号（没有时为-1）；
            side_b (FrameSet): B边的帧；row_b (int): B边的行号（没有时为-1）。
        返回: dict（kind、message、a、b，a、b为该边帧的time_ns、file、ordinal、data、dlc、tx或None）。异常: 无。"""
        def frame(side: FrameSet, row: int) -> 'dict | None':
            """一边的帧。参数: side (FrameSet): 这一边的帧；row (int): 行号，-1表示这一边没有这一帧。返回: dict或None。异常: 无。"""
            if row < 0:
                return None
            return {'time_ns': int(side.time[row]), 'file': int(side.file[row]), 'ordinal': int(side.ordinal[row]),
                    'data': side.payload(row), 'dlc': int(side.dlc[row]), 'tx': bool(side.tx[row]), 'fd': int(side.fd[row]),
                    'channel': int(side.channel[row])}
        message = self._message(side_a, row_a) if row_a >= 0 else self._message(side_b, row_b)
        return {'kind': kind, 'message': message, 'a': frame(side_a, row_a), 'b': frame(side_b, row_b)}

    @property
    def identical(self) -> bool:
        """两边是否一帧不差。参数: 无。返回: bool。异常: 无。"""
        return not any(self.counts[kind] for kind in DIFFERENCE_KINDS)


class FrameComparer:
    """比对器：接收两边按时间排好的帧，按CompareRule配对，把结果交给DifferenceSink。

    用法: 反复调用add(边, FrameSet, 已读到的时间)，一边读完后调用close_side(边)，最后调用finish()。
    不变量: pending为两边还没处理的帧（各自按时间不减）；settled为与pending一一对应的“已经配上”标记（下一段的帧可能已在
    上一段与较早的帧配上，留在pending里只为挡住“相邻”的判断，不再报告）；horizon为两边“这个时间以前的帧都已交来”的时间；
    按时间比时，早于下一段起点的帧都已处理并定案。
    """

    def __init__(self, rule: CompareRule, sink: DifferenceSink) -> None:
        """建立空的比对器。参数: rule (CompareRule): 比较口径；sink (DifferenceSink): 收下结果的汇总。返回: None。异常: 无。"""
        self.rule, self.sink = rule, sink
        self.pending = [FrameSet.empty(), FrameSet.empty()]
        self.settled = [np.zeros(0, dtype=bool), np.zeros(0, dtype=bool)]
        self.horizon = [None, None]
        self.slab = max(rule.window_ns, _SLAB_NS)
        self.lookahead = rule.window_ns + rule.tolerance_ns

    def add(self, side: int, frames: FrameSet, horizon: int) -> None:
        """收下一边的一批帧。

        参数: side (int)：0为A、1为B；frames (FrameSet)：这一边接下来的帧（按时间不减）；
            horizon (int)：这一边以后交来的帧不早于这个时间。
        返回: None。异常: 无。
        口径里给了时间范围时，范围外的帧在这里丢掉，不计数（命令按分析时间筛，不经过这里）。
        """
        rule = self.rule
        if len(frames) and (rule.lower_ns is not None or rule.upper_ns is not None):
            inside = np.ones(len(frames), dtype=bool)
            if rule.lower_ns is not None:
                inside &= frames.time >= rule.lower_ns
            if rule.upper_ns is not None:
                inside &= frames.time < rule.upper_ns
            frames = frames.take(inside) if not inside.all() else frames
        if len(frames):
            self.sink.count_frames(side, frames)
            joined = FrameSet.concatenate([self.pending[side], frames])
            settled = np.concatenate([self.settled[side], np.zeros(len(frames), dtype=bool)])
            # 一边的文件“记录时间减分析时间”的差不全相同时（例如同一边混有ASC与BLF），交来的帧按记录时间不一定不减：
            # 稳定排序后再处理；horizon由调用方按最小的差给出，排在已定案部分之前的帧不会再来。
            if bool((joined.time[1:] < joined.time[:-1]).any()):
                order = np.argsort(joined.time, kind='stable')
                joined, settled = joined.take(order), settled[order]
            self.pending[side], self.settled[side] = joined, settled
        self.horizon[side] = horizon
        self._process(final=False)

    def close_side(self, side: int) -> None:
        """一边读完了。参数: side (int): 0为A、1为B。返回: None。异常: 同add。"""
        self.horizon[side] = _INFINITY
        self._process(final=False)

    def finish(self) -> None:
        """两边都读完后处理剩下的全部帧。参数: 无。返回: None。异常: 无。"""
        self.horizon = [_INFINITY, _INFINITY]
        self._process(final=True)

    def _process(self, final: bool) -> None:
        """处理已经可以定案的帧。参数: final (bool)：两边都读完时为True。返回: None。异常: 无。"""
        if self.rule.by_time:
            self._process_by_time()
        else:
            self._process_by_order(final)

    # ---- 按时间比 ----

    def _process_by_time(self) -> None:
        """按段处理：两边都读到“段尾＋时间窗＋容差”以后，处理最早一帧所在的那一段。参数: 无。返回: None。异常: 无。"""
        while True:
            if any(item is None for item in self.horizon):
                return
            ready = min(self.horizon)
            starts = [int(item.time[0]) for item in self.pending if len(item)]
            if not starts:
                return
            end = (min(starts) // self.slab + 1) * self.slab
            if ready != _INFINITY and ready <= end + self.lookahead:
                return
            self._slab(end)

    def _slab(self, end: int) -> None:
        """处理早于end的帧：三步配对，只确定较早一帧早于end的对；早于end而没配上的帧记为只有一边有。

        参数: end (int)：这一段的终点（分析时间，不含）。返回: None。异常: 无。
        候选为早于end＋时间窗＋容差的帧；晚于end而没定案的帧留在pending里。
        """
        rule, sink = self.rule, self.sink
        side_a, side_b = self.pending
        reach = end + self.lookahead
        count_a = int(np.searchsorted(side_a.time, reach, side='left'))
        count_b = int(np.searchsorted(side_b.time, reach, side='left'))
        a, b = side_a.take(slice(0, count_a)), side_b.take(slice(0, count_b))
        # 已在上一段配上的帧（上一段较早的帧的伙伴）不再参与配对，只挡住“相邻”的判断。
        used_a, used_b = self.settled[0][:count_a].copy(), self.settled[1][:count_b].copy()
        kinds, rows_a, rows_b = [], [], []
        for label, key, limit in (('same', 'content', rule.tolerance_ns), (CONTENT, 'message', rule.tolerance_ns),
                                  (TIME, 'content', rule.window_ns)):
            free_a, free_b = np.flatnonzero(~used_a), np.flatnonzero(~used_b)
            if label == TIME:
                found_a, found_b = adjacent_pairs(a.content, a.time, ~used_a, b.content, b.time, ~used_b, limit)
            else:
                found_a, found_b = pair_by_key(getattr(a, key)[free_a], a.time[free_a], getattr(b, key)[free_b], b.time[free_b], limit)
                found_a, found_b = free_a[found_a], free_b[found_b]
            # 只确定较早一帧在本段的对；两帧都晚于end的对留到下一段，看得到更多帧时再配。
            settle = np.minimum(a.time[found_a], b.time[found_b]) < end
            found_a, found_b = found_a[settle], found_b[settle]
            used_a[found_a], used_b[found_b] = True, True
            if label == 'same':
                sink.same(int(found_a.size))
            else:
                kinds += [label] * int(found_a.size)
                rows_a.append(found_a)
                rows_b.append(found_b)
        lone_a = np.flatnonzero(~used_a & (a.time < end))
        lone_b = np.flatnonzero(~used_b & (b.time < end))
        kinds += [ONLY_A] * int(lone_a.size) + [ONLY_B] * int(lone_b.size)
        rows_a += [lone_a, np.full(lone_b.size, -1, np.int64)]
        rows_b += [np.full(lone_a.size, -1, np.int64), lone_b]
        sink.add(kinds, a, np.concatenate(rows_a) if rows_a else np.zeros(0, np.int64),
                 b, np.concatenate(rows_b) if rows_b else np.zeros(0, np.int64))
        # 留下不早于end的帧（已配上的也留着，标记为settled）；早于end的帧都已定案。帧按时间排好，留下的是连着的后半段，
        # 用切片取（不复制），只有settled标记要接起来。
        tail_a = int(np.searchsorted(side_a.time, end, side='left'))
        tail_b = int(np.searchsorted(side_b.time, end, side='left'))
        self.settled = [np.concatenate([used_a[tail_a:], self.settled[0][count_a:]]),
                        np.concatenate([used_b[tail_b:], self.settled[1][count_b:]])]
        self.pending = [side_a.take(slice(tail_a, None)), side_b.take(slice(tail_b, None))]

    # ---- 只比内容 ----

    def _process_by_order(self, final: bool) -> None:
        """只比内容：按报文把两边的帧按先后对齐。参数: final (bool)：两边都读完时为True。返回: None。异常: 无。
        还没读完时只在两边待处理的帧都较多时才对齐，减少零碎的小批。每轮先把两边的帧各按报文稳定排序、一次分好组，
        再逐个报文对齐；相同的帧只计数，不逐帧记明细。"""
        side_a, side_b = self.pending
        if not final and (len(side_a) < 8 * _BLOCK or len(side_b) < 8 * _BLOCK):
            return
        done = [self.horizon[0] == _INFINITY, self.horizon[1] == _INFINITY]
        keep_a, keep_b = np.ones(len(side_a), dtype=bool), np.ones(len(side_b), dtype=bool)
        groups = [self._groups(side.message) for side in (side_a, side_b)]
        same, kinds, rows_a, rows_b = 0, [], [], []
        for message in np.union1d(side_a.message, side_b.message).tolist():
            in_a = groups[0].get(message, _EMPTY)
            in_b = groups[1].get(message, _EMPTY)
            used_a, used_b, matched, settled = self._align(side_a, in_a, side_b, in_b, final or all(done), done)
            keep_a[in_a[:used_a]] = False
            keep_b[in_b[:used_b]] = False
            same += matched
            for label, row_a, row_b in settled:
                kinds.append(label)
                rows_a.append(row_a)
                rows_b.append(row_b)
        self.sink.same(same)
        if kinds:
            self.sink.add(kinds, side_a, np.array(rows_a, np.int64), side_b, np.array(rows_b, np.int64))
        self.pending = [side_a.take(keep_a), side_b.take(keep_b)]
        self.settled = [np.zeros(len(self.pending[0]), dtype=bool), np.zeros(len(self.pending[1]), dtype=bool)]

    @staticmethod
    def _groups(message: np.ndarray) -> dict:
        """按报文把行号分组（组内保持先后）。参数: message (np.ndarray)：各帧的报文摘要（uint64）。
        返回: {报文摘要(int): 行号数组(int64，按先后)}。异常: 无。"""
        if not message.size:
            return {}
        order = np.argsort(message, kind='stable')
        keys, starts = np.unique(message[order], return_index=True)
        bounds = np.append(starts, order.size)
        return {key: order[bounds[k]:bounds[k + 1]] for k, key in enumerate(keys.tolist())}

    def _align(self, side_a: FrameSet, in_a: np.ndarray, side_b: FrameSet, in_b: np.ndarray, final: bool, done: list) -> tuple:
        """对齐一个报文在两边的帧。

        参数: side_a (FrameSet): A边待处理的帧；in_a (np.ndarray): 这个报文在A边的行号（按先后）；side_b (FrameSet): B边待处理的帧；
            in_b (np.ndarray): 这个报文在B边的行号；final (bool): 两边都读完；done (list): 两边各自是否读完。
        返回: (A边用掉的帧数, B边用掉的帧数, 相同的帧对数, [(类别, A行号或-1, B行号或-1)]（只含差异）)。异常: 无。
        还没读完时每批最多对齐_BLOCK帧、留_MARGIN帧到下一批；一边这个报文一帧都没有而另一边已读完时，这一边的帧都定为只有它有。
        """
        settled = []
        matched = 0
        start_a = start_b = 0
        while True:
            left_a, left_b = in_a.size - start_a, in_b.size - start_b
            if not left_a and not left_b:
                break
            if not final and (left_a <= _MARGIN or left_b <= _MARGIN):
                # 某一边这个报文的帧不多：另一边已读完时剩下的都定为只有一边有；否则等下一批。
                if done[1] and left_a and not left_b:
                    settled += [(ONLY_A, int(row), -1) for row in in_a[start_a:]]
                    start_a = in_a.size
                elif done[0] and left_b and not left_a:
                    settled += [(ONLY_B, -1, int(row)) for row in in_b[start_b:]]
                    start_b = in_b.size
                break
            size_a, size_b = min(left_a, _BLOCK), min(left_b, _BLOCK)
            rows_a, rows_b = in_a[start_a:start_a + size_a], in_b[start_b:start_b + size_b]
            hashes_a, hashes_b = side_a.content[rows_a], side_b.content[rows_b]
            # 这一批到了这个报文在某一边的最后（且那一边已读完）时可以确定到批尾；否则只确定离批尾_MARGIN帧以前的部分，
            # 批尾的错位留给下一批看清楚。
            stop_a = size_a if size_a == left_a and (final or done[0]) else size_a - _MARGIN
            stop_b = size_b if size_b == left_b and (final or done[1]) else size_b - _MARGIN
            if size_a == size_b and np.array_equal(hashes_a, hashes_b):
                take = min(stop_a, stop_b)
                if take <= 0:
                    break
                matched += take
                start_a, start_b = start_a + take, start_b + take
                continue
            used_a = used_b = 0
            for tag, i1, i2, j1, j2 in sequence_operations(hashes_a, hashes_b):
                within = i2 <= stop_a and j2 <= stop_b
                if tag == 'equal' and not within:
                    # 相同的一段跨过了可确定的位置：只确定到那里为止。
                    take = min(min(i2, stop_a) - i1, min(j2, stop_b) - j1)
                    if take > 0:
                        matched += take
                        used_a, used_b = i1 + take, j1 + take
                    break
                if not within and (used_a or used_b):
                    break
                # 能确定的不同之处，或这一批一处都还没确定时的第一处（保证每批都有进展）。
                if tag == 'equal':
                    matched += i2 - i1
                else:
                    paired = min(i2 - i1, j2 - j1)
                    settled += [(CONTENT, int(rows_a[i1 + k]), int(rows_b[j1 + k])) for k in range(paired)]
                    settled += [(ONLY_A, int(rows_a[i]), -1) for i in range(i1 + paired, i2)]
                    settled += [(ONLY_B, -1, int(rows_b[j])) for j in range(j1 + paired, j2)]
                used_a, used_b = i2, j2
                if not within:
                    break
            start_a, start_b = start_a + used_a, start_b + used_b
            if not used_a and not used_b:
                break
        return start_a, start_b, matched, settled


def time_offset_hint(sink: DifferenceSink) -> 'int | None':
    """“时间不同”大多相差差不多时，给出B相对A的典型时间差（纳秒），用于提示两边时钟不同。

    参数: sink (DifferenceSink): 比对结束后的汇总（取time_offsets与各类计数）。返回: 时间差的中位数（纳秒）；“时间不同”不到差异的一半，或时间差分散（中间一半的跨度超过中位数的10%
        且超过1毫秒）时为None。异常: 无。
    """
    differences = sum(sink.counts[kind] for kind in DIFFERENCE_KINDS)
    if not sink.time_offsets or sink.counts[TIME] * 2 < differences:
        return None
    values = np.array(sink.time_offsets, dtype=np.int64)
    middle = int(np.median(values))
    low, high = np.percentile(values, (25, 75))
    if high - low > max(abs(middle) // 10, 10**6):
        return None
    return middle
