"""目标报文的列块：一批报文的时间、序号、帧身份和解码值各存一列（PERF-COL-01）。

要解决的问题：原读取链把每条目标报文做成完整记录对象，逐条估算内存费用、逐条编码传输、
逐条还原、逐条交付。十个真实BLF上，这些逐条步骤占主进程耗时的大半。列块把同一批报文的
同一种数据放进一个数组，按块传输、按块归并、按块归组，结果与逐条处理相同。

输入：读取器交出的DecodedCANRecord（与原读取链是同一个读取器、同一次解码）。
输出：CANColumnChunk；以及它在进程间传输用的CNC1字节包。
处理步骤：
1. ChunkBuilder逐条取出记录中分析要用的五样东西：时间、序号、帧身份、字段键、解码值。
   帧身份与字段键相同的报文归为一种“布局”，每种布局每个字段一列值。
2. encode_chunk/decode_chunk在工作进程与主进程之间传输列块；文件事实沿用原CND1编码。
3. merge_time_order把多个文件各自按时间排好的列块流，按“时间、文件位置、文件内序号”归并。

约束：
- 不读文件、不解码DBC、不做归一化；解码值原样保存，int与float不互相转换。
- 值列全为float时存float64数组，全为int64范围内的int时存int64数组；其余情况（含None、bool、
  超出int64的整数、int与float混合）保持Python list并按原CND1标量编码传输，保证逐值无损。
- 列块不带原始帧载荷、文件路径和原时间文本，所以只用于不导出原始报文的分析。
"""
import json
import struct

import numpy as np

from ..sources.protocol import SourceReadError
from .can_block_codec import CANBlockError, _Reader, _Writer, decode_block_prefix, encode_block

# 一块最多行数；传输包另受512KiB上限约束，由ChunkBuilder.full按估算字节提前收块。
MAX_ROWS = 4096
# 一块的估算字节目标：留出文件事实、表头和混合列逐值编码的余量，远低于512KiB传输上限。
WIRE_TARGET = 200_000
_MAGIC = b'CNC1'
_LENGTH = struct.Struct('!I')
_INT64_MIN, _INT64_MAX = -(2 ** 63), 2 ** 63 - 1
# 数组列在包内一律小端存放，两端解释一致，不依赖机器字节序。
_WIRE_DTYPES = {'f': np.dtype('<f8'), 'i': np.dtype('<i8')}
_HOST_DTYPES = {'f': np.float64, 'i': np.int64}


class CANColumnChunk:
    """一批报文的列表示；行按交付顺序排列，同一布局的各列与该布局的行一一对应。

    不变量：times、sequences长度相同（记作N）；missing为None或长度N的bool数组，True表示该行
    没有时间（times中为0占位）；layouts[k]为(帧身份六元组, 字段键元组)；rows[k]为该布局所占行号
    的升序数组；columns[k][j]为该布局第j个字段的值列，长度等于len(rows[k])，是float64数组、
    int64数组或Python list之一。全部布局的行号合起来恰好是0到N-1各一次。
    """

    __slots__ = ('times', 'missing', 'sequences', 'layouts', 'rows', 'columns', '_slots', '_ordinals')

    def __init__(self, times, missing, sequences, layouts, rows, columns):
        """装入已经核对过长度关系的各列，不复制。

        参数: times为int64数组（纳秒）；missing为None或bool数组；sequences为int64数组；
            layouts、rows、columns为等长tuple，含义见类说明。
        返回: None。异常: 无；调用方（ChunkBuilder、decode_chunk及本模块的切片与归并函数）保证结构正确。
        """
        self.times, self.missing, self.sequences = times, missing, sequences
        self.layouts, self.rows, self.columns = layouts, rows, columns
        self._slots = self._ordinals = None

    def __len__(self):
        """返回行数。参数: 无。返回: int。异常: 无。"""
        return len(self.times)

    @property
    def nbytes(self):
        """估算本块占用的内存字节，用于预算记账。

        参数: 无。返回: int；数组按实际字节，list按每个值64字节估算，另加每种布局的固定开销。
        异常: 无。
        """
        total = self.times.nbytes + self.sequences.nbytes + (0 if self.missing is None else self.missing.nbytes)
        for rows, columns in zip(self.rows, self.columns):
            total += rows.nbytes + 1024
            for column in columns:
                total += column.nbytes if isinstance(column, np.ndarray) else 64 * len(column) + 64
        return total

    def row_index(self):
        """给出每一行属于哪种布局、是该布局的第几行，供按行遍历时取值。

        参数: 无。返回: (布局序号list, 布局内序号list)，长度均为N；结果缓存在本块上。
        异常: 无。
        """
        if self._slots is None:
            slots = np.zeros(len(self.times), dtype=np.intp)
            ordinals = np.zeros(len(self.times), dtype=np.intp)
            for slot, rows in enumerate(self.rows):
                slots[rows] = slot
                ordinals[rows] = np.arange(len(rows), dtype=np.intp)
            self._slots, self._ordinals = slots.tolist(), ordinals.tolist()
        return self._slots, self._ordinals


def _typed(values):
    """把一列解码值收成数组；不能无损收成数组时保持list。

    参数: values为同一字段的解码值list，元素是int、float、bool或None。
    返回: 全为float时float64数组；全为int且都在int64范围内时int64数组；否则原list。
    异常: 无。bool是int的子类，按精确类型判断，不会被当成整数收进数组。
    """
    kinds = set(map(type, values))
    if kinds == {float}:
        return np.array(values, dtype=np.float64)
    if kinds == {int} and _INT64_MIN <= min(values) and max(values) <= _INT64_MAX:
        return np.array(values, dtype=np.int64)
    return values


class ChunkBuilder:
    """逐条接收解码记录，攒成一个列块；记录本身不保留。"""

    def __init__(self, *, raw_sequence):
        """建立空的收集器。

        参数: raw_sequence为True时序号取记录在原文件内的帧序号（工作进程用，归并后由主进程重编号）；
            为False时取记录上已经编好的最终序号（主进程内直接读取时用）。
        返回: None。异常: 无。
        """
        self._raw_sequence = raw_sequence
        self._times, self._sequences, self._index = [], [], []
        self._layouts, self._columns = {}, []
        self._missing = False
        self.estimate = 0

    def __len__(self):
        """返回已收集的行数。参数: 无。返回: int。异常: 无。"""
        return len(self._times)

    @property
    def full(self):
        """是否应当收块：达到行数上限或估算字节目标。参数: 无。返回: bool。异常: 无。"""
        return len(self._times) >= MAX_ROWS or self.estimate >= WIRE_TARGET

    def add(self, record):
        """取出一条记录中分析要用的内容。

        参数: record为读取器刚交出的DecodedCANRecord。
        返回: None。异常: 无；记录结构已由读取器检查。
        没有时间的记录（不需要时间的BLF读取）在时间列放0并打上缺失标记，由消费方按原规则处理。
        """
        raw = record.raw
        frame = raw.frame
        values = record.values
        # 帧身份六项加字段键共同决定布局；同一种报文只在第一次出现时建列。
        key = (frame.channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd,
               frame.is_remote_frame, frame.is_error_frame, *[pair[0] for pair in values])
        slot = self._layouts.get(key)
        if slot is None:
            slot = self._layouts[key] = len(self._columns)
            self._columns.append([[] for _ in values])
            # 新布局要在表头里写一次帧身份和字段键；非ASCII字符转义后每个最多占6字节。
            self.estimate += 96 + sum(6 * len(pair[0]) + 16 for pair in values)
        for column, pair in zip(self._columns[slot], values):
            column.append(pair[1])
        time_ns = raw.time_ns
        if time_ns is None:
            self._missing = True
        self._times.append(time_ns)
        self._sequences.append(raw.sequence if self._raw_sequence else record.sequence)
        self._index.append(slot)
        # 每行固定18字节（时间、序号、布局号），每个值按混合编码的常见上限14字节估算。
        self.estimate += 18 + 14 * len(values)

    def finish(self):
        """把已收集的内容做成列块，并清空收集器以便继续使用。

        参数: 无。返回: CANColumnChunk；没有行时返回空块。异常: 内存分配错误。
        """
        count = len(self._times)
        missing = None
        if self._missing:
            missing = np.array([value is None for value in self._times], dtype=bool)
            times = np.array([0 if value is None else value for value in self._times], dtype=np.int64)
        else:
            times = np.array(self._times, dtype=np.int64)
        sequences = np.array(self._sequences, dtype=np.int64)
        index = np.array(self._index, dtype=np.intp)
        layouts = tuple((key[:6], key[6:]) for key in self._layouts)
        # 只有一种布局时行号就是0到N-1，不必逐行比较。
        rows = ((np.arange(count, dtype=np.intp),) if len(layouts) == 1
                else tuple(np.flatnonzero(index == slot) for slot in range(len(layouts))))
        columns = tuple(tuple(_typed(column) for column in group) for group in self._columns)
        self.__init__(raw_sequence=self._raw_sequence)
        return CANColumnChunk(times, missing, sequences, layouts, rows, columns)


def _column_kind(column):
    """返回值列的传输种类。参数: column为值列。返回: 'f'、'i'或'x'（逐值编码）。异常: 无。"""
    if isinstance(column, np.ndarray):
        return 'f' if column.dtype == np.float64 else 'i'
    return 'x'


def _encode_mixed(values):
    """把不能收成数组的一列按原CND1标量规则逐值编码，None、bool、大整数和非有限浮点都无损。

    参数: values为list。返回: bytes。异常: CANBlockError为超过512KiB。
    """
    writer = _Writer()
    for value in values:
        writer.scalar(value)
    return writer.finish()


def _decode_mixed(data, count):
    """还原逐值编码的一列。参数: data为_encode_mixed的输出；count为值的个数。返回: list。异常: CANBlockError。"""
    reader = _Reader(data)
    try:
        values = [reader.scalar() for _ in range(count)]
        if reader.remaining:
            raise CANBlockError('A mixed CAN column block has unused bytes')
        return values
    finally:
        reader.close()


def encode_chunk(number, chunk, eof, facts, *, source, path):
    """把一个文件的一块列数据编码成CNC1字节包。

    参数: number为本文件内的块号；chunk为ChunkBuilder.finish的结果；eof为是否读到文件结尾；
        facts为八项文件事实（与原CND1块相同）；source为来源名称，path为文件路径文字，收方据此核对身份。
    返回: bytes。包内依次是：文件事实段（原CND1空块）、JSON表头、时间列、可选的缺失标记、序号列、
        可选的逐行布局号、各布局各字段的值列。
    异常: CANBlockError为事实段或混合列超过512KiB；TypeError为帧身份不是JSON可表达的原生值。
    """
    prefix = encode_block(number, [], eof, facts)
    count = len(chunk)
    parts = [chunk.times.astype('<i8', copy=False).tobytes()]
    if chunk.missing is not None:
        parts.append(chunk.missing.astype(np.uint8, copy=False).tobytes())
    parts.append(chunk.sequences.astype('<i8', copy=False).tobytes())
    single = len(chunk.layouts) <= 1
    if not single:
        slots = np.zeros(count, dtype='<u2')
        for slot, rows in enumerate(chunk.rows):
            slots[rows] = slot
        parts.append(slots.tobytes())
    described = []
    for (identity, keys), rows, columns in zip(chunk.layouts, chunk.rows, chunk.columns):
        kinds, sizes = [], []
        for column in columns:
            kind = _column_kind(column)
            data = (column.astype(_WIRE_DTYPES[kind], copy=False).tobytes() if kind != 'x' else _encode_mixed(column))
            kinds.append(kind)
            sizes.append(len(data))
            parts.append(data)
        described.append(dict(identity=list(identity), keys=list(keys), count=len(rows), kinds=kinds, sizes=sizes))
    header = json.dumps(dict(rows=count, missing=chunk.missing is not None, source=source, path=path,
                             layouts=described), ensure_ascii=True, allow_nan=False).encode('ascii')
    return b''.join((_MAGIC, _LENGTH.pack(len(prefix)), prefix, _LENGTH.pack(len(header)), header, *parts))


def _open_packet(packet):
    """核对包头并取出文件事实段。

    参数: packet为完整CNC1 bytes。返回: (事实段bytes, 事实段之后的偏移)。异常: CANBlockError为版本或长度错误。
    """
    if len(packet) < 8 or packet[:4] != _MAGIC:
        raise CANBlockError('Unknown CAN column block version')
    size = _LENGTH.unpack_from(packet, 4)[0]
    if size <= 0 or 8 + size > len(packet):
        raise CANBlockError('Invalid length of the CAN column block file part')
    return packet[8:8 + size], 8 + size


def decode_chunk_prefix(packet):
    """收包时只读块号、结束标志和文件事实，不展开各列。

    参数: packet为完整CNC1 bytes。返回: (块号, eof, facts字典)。异常: CANBlockError为版本、长度或事实非法。
    """
    prefix, _ = _open_packet(packet)
    return decode_block_prefix(prefix)


def decode_chunk(packet, *, source, path):
    """还原一个CNC1字节包，并核对来源与文件身份。

    参数: packet为完整CNC1 bytes；source、path为收方期望的来源名称与文件路径文字。
    返回: (块号, CANColumnChunk, eof, facts字典)。
    异常: CANBlockError为版本、长度、表头结构、行数、布局计数、列种类或身份不符，以及包内有多余字节。
    """
    prefix, offset = _open_packet(packet)
    number, eof, facts = decode_block_prefix(prefix)
    if offset + 4 > len(packet):
        raise CANBlockError('The CAN column block header is cut short')
    size = _LENGTH.unpack_from(packet, offset)[0]
    offset += 4
    if size <= 0 or offset + size > len(packet):
        raise CANBlockError('Invalid CAN column block header length')
    try:
        header = json.loads(packet[offset:offset + size].decode('ascii'))
    except ValueError as error:
        raise CANBlockError('The CAN column block header is not valid JSON') from error
    offset += size
    if (type(header) is not dict or type(header.get('rows')) is not int or not 0 <= header['rows'] <= MAX_ROWS
            or type(header.get('missing')) is not bool or type(header.get('layouts')) is not list):
        raise CANBlockError('Invalid CAN column block header structure')
    if header.get('source') != source or header.get('path') != path:
        raise CANBlockError('The CAN column block source or file identity does not match')
    count = header['rows']
    view = memoryview(packet)

    def take(length):
        """取包内下一段字节。参数: length为字节数。返回: memoryview。异常: CANBlockError为截断。"""
        nonlocal offset
        if length < 0 or offset + length > len(packet):
            raise CANBlockError('The CAN column block data is cut short')
        piece = view[offset:offset + length]
        offset += length
        return piece

    # frombuffer得到的是只读视图；复制成独立数组，包可以随后释放。
    times = np.frombuffer(take(8 * count), dtype='<i8').astype(np.int64)
    missing = np.frombuffer(take(count), dtype=np.uint8).astype(bool) if header['missing'] else None
    sequences = np.frombuffer(take(8 * count), dtype='<i8').astype(np.int64)
    if count and int(sequences.min()) < 0:
        raise CANBlockError('The CAN column block number is negative')
    described = header['layouts']
    if len(described) > 65535:
        raise CANBlockError('Too many CAN column block layouts')
    if len(described) <= 1:
        rows = (np.arange(count, dtype=np.intp),) if described else ()
    else:
        slots = np.frombuffer(take(2 * count), dtype='<u2')
        if count and int(slots.max()) >= len(described):
            raise CANBlockError('The CAN column block layout number is out of range')
        rows = tuple(np.flatnonzero(slots == slot) for slot in range(len(described)))
    layouts, columns = [], []
    for item, layout_rows in zip(described, rows):
        if (type(item) is not dict or type(item.get('identity')) is not list or len(item['identity']) != 6
                or type(item.get('keys')) is not list or any(type(key) is not str for key in item['keys'])
                or type(item.get('kinds')) is not list or type(item.get('sizes')) is not list
                or len(item['kinds']) != len(item['keys']) or len(item['sizes']) != len(item['keys'])
                or item.get('count') != len(layout_rows)):
            raise CANBlockError('Invalid CAN column block layout')
        channel, frame_id, *flags = item['identity']
        if (channel is not None and type(channel) not in (int, str) or type(frame_id) is not int
                or any(type(flag) is not bool for flag in flags)):
            raise CANBlockError('Invalid CAN column block frame identity')
        group = []
        for kind, length in zip(item['kinds'], item['sizes']):
            if kind in _WIRE_DTYPES:
                if length != 8 * len(layout_rows):
                    raise CANBlockError('The CAN column block array length does not match')
                group.append(np.frombuffer(take(length), dtype=_WIRE_DTYPES[kind]).astype(_HOST_DTYPES[kind]))
            elif kind == 'x' and type(length) is int:
                group.append(_decode_mixed(bytes(take(length)), len(layout_rows)))
            else:
                raise CANBlockError('Unknown CAN column block column kind')
        layouts.append((tuple(item['identity']), tuple(item['keys'])))
        columns.append(tuple(group))
    if sum(len(item) for item in rows) != count:
        raise CANBlockError('The CAN column block layout row total does not match')
    if offset != len(packet):
        raise CANBlockError('The CAN column block has unused bytes')
    return number, CANColumnChunk(times, missing, sequences, tuple(layouts), rows, tuple(columns)), eof, facts


def _slice_column(column, low, high):
    """取值列的一段。参数: column为值列；low、high为该布局内的起止位置。返回: 同类值列。异常: 无。"""
    return column[low:high]


def slice_rows(chunk, start, stop):
    """取列块中连续的一段行，行号从0重新开始。

    参数: chunk为列块；start、stop为行号范围（左闭右开）。返回: 新CANColumnChunk，数组为原数组的视图。
    异常: 无。
    """
    layouts, rows, columns = [], [], []
    for layout, layout_rows, group in zip(chunk.layouts, chunk.rows, chunk.columns):
        # 行号升序，二分查找即可得到落在范围内的那一段。
        low, high = np.searchsorted(layout_rows, (start, stop), side='left')
        if low == high:
            continue
        layouts.append(layout)
        rows.append(layout_rows[low:high] - start)
        columns.append(tuple(_slice_column(column, low, high) for column in group))
    return CANColumnChunk(chunk.times[start:stop], None if chunk.missing is None else chunk.missing[start:stop],
                          chunk.sequences[start:stop], tuple(layouts), tuple(rows), tuple(columns))


def split_rows(chunk: 'CANColumnChunk'):
    """把一个列块切成若干块，每块不超过MAX_ROWS行、估算字节不超过WIRE_TARGET，供进程间传输。

    参数: chunk为列块（至少一行）。返回: list，按行的先后；本来就不超限时只有chunk自己。异常: 无。
    整块解码一次给出一整块BLF里的目标帧，行数可能超过逐条收集时的上限；切开后每块与逐条收集的块同样受限。
    """
    total = len(chunk)
    # 每行的字节数按整块平均；另留一半余量给表头与混合列的逐值编码。
    limit = min(MAX_ROWS, max(1, int(total * WIRE_TARGET / (2 * max(1, chunk.nbytes)))))
    if total <= limit:
        return [chunk]
    return [slice_rows(chunk, start, min(total, start + limit)) for start in range(0, total, limit)]


def _join_columns(pieces):
    """把同一字段的几段值列接成一列；种类不一致时退回list，逐值不变。

    参数: pieces为值列list。返回: 一条值列。异常: 无。
    """
    if all(isinstance(piece, np.ndarray) for piece in pieces) and len({piece.dtype for piece in pieces}) == 1:
        return pieces[0] if len(pieces) == 1 else np.concatenate(pieces)
    merged = []
    for piece in pieces:
        merged.extend(piece.tolist() if isinstance(piece, np.ndarray) else piece)
    return merged


def concat_chunks(chunks):
    """把若干列块首尾相接成一块，相同布局合并。

    参数: chunks为非空的列块序列。返回: CANColumnChunk；行的先后与输入顺序相同。异常: 无。
    """
    if len(chunks) == 1:
        return chunks[0]
    table, gathered_rows, gathered_columns = {}, [], []
    offset = 0
    for chunk in chunks:
        for layout, layout_rows, group in zip(chunk.layouts, chunk.rows, chunk.columns):
            slot = table.get(layout)
            if slot is None:
                slot = table[layout] = len(gathered_rows)
                gathered_rows.append([])
                gathered_columns.append([[] for _ in group])
            gathered_rows[slot].append(layout_rows + offset)
            for pieces, column in zip(gathered_columns[slot], group):
                pieces.append(column)
        offset += len(chunk)
    missing = None
    if any(chunk.missing is not None for chunk in chunks):
        missing = np.concatenate([np.zeros(len(chunk), dtype=bool) if chunk.missing is None else chunk.missing
                                  for chunk in chunks])
    return CANColumnChunk(np.concatenate([chunk.times for chunk in chunks]), missing,
                          np.concatenate([chunk.sequences for chunk in chunks]), tuple(table),
                          tuple(np.concatenate(pieces) for pieces in gathered_rows),
                          tuple(tuple(_join_columns(pieces) for pieces in group) for group in gathered_columns))


def take_rows(chunk, order):
    """按给定次序重排列块的行。

    参数: chunk为列块；order为长度N的行号排列，order[i]是新第i行在原块中的行号。
    返回: 新CANColumnChunk。异常: 无。
    """
    count = len(chunk)
    # position[r]是原第r行的新行号；各布局据此求出新行号并重新按升序排列。
    position = np.empty(count, dtype=np.intp)
    position[order] = np.arange(count, dtype=np.intp)
    rows, columns = [], []
    for layout_rows, group in zip(chunk.rows, chunk.columns):
        moved = position[layout_rows]
        inner = np.argsort(moved, kind='stable')
        rows.append(moved[inner])
        picked = inner.tolist()
        columns.append(tuple(column[inner] if isinstance(column, np.ndarray) else [column[index] for index in picked]
                             for column in group))
    return CANColumnChunk(chunk.times[order], None if chunk.missing is None else chunk.missing[order],
                          chunk.sequences[order], chunk.layouts, tuple(rows), tuple(columns))


def merge_time_order(streams, hold=None, floors: 'list | None' = None):
    """把多个文件各自按时间排好的列块流归并成一条，排序键为“时间、文件位置、文件内先后”。

    参数: streams为迭代器list，下标即文件位置；每个迭代器按文件内顺序交出CANColumnChunk。
        hold为可选回调，每次取块后收到“当前已取出、尚未交出的行所占字节数”，供调用方记入内存预算；
        回调抛出的预算错误原样传播。
        floors为可选的各文件最早可能的时间（纳秒，不晚于它的任何一行）；给了时，归并走到这个时间才去取这个文件，不同时占着全部文件的内存。
    返回: 生成器，逐块交出归并后的CANColumnChunk；序号列仍是各文件内的原序号，由调用方重编号。
    异常: SourceReadError为某个文件内时间回退或报文没有时间；流自身的读取错误原样传播。
    做法：每个文件只保留已取出但尚未交出的行。设H为“还可能有后续数据的文件中，已取出部分最后
    时刻”的最小值，那么时间早于H的行不会再被任何文件的后续数据插队，可以交出；时间等于H的行
    留到下一轮。一轮交不出任何行时，再向卡住的文件多取一块。这样与逐条堆归并的输出顺序相同，
    内存里每个文件通常只有一两块。
    """
    count = len(streams)
    loaded = [None] * count
    done = [False] * count
    last = [None] * count
    later = set() if floors is None else set(range(count))  # 还没有开始取的文件。

    def fetch(index):
        """向一个文件再取一块，接在已取出部分之后。参数: index为文件位置。返回: None。异常: 见外层。"""
        while True:
            try:
                chunk = next(streams[index])
            except StopIteration:
                done[index] = True
                return
            if len(chunk):
                break
        if chunk.missing is not None:
            raise SourceReadError('Merging by time needs frame times')
        times = chunk.times
        # 文件内必须时间不减；读取器已检查过，这里只防止归并在错误前提下静默给出乱序结果。
        if (last[index] is not None and int(times[0]) < last[index]) or bool(np.any(times[1:] < times[:-1])):
            raise SourceReadError('The merged CAN output time goes backwards')
        last[index] = int(times[-1])
        loaded[index] = chunk if loaded[index] is None else concat_chunks((loaded[index], chunk))
        if hold is not None:
            hold(sum(item.nbytes for item in loaded if item is not None))

    while True:
        for index in range(count):
            if loaded[index] is None and not done[index] and index not in later:
                fetch(index)
        active = [index for index in range(count) if loaded[index] is not None]
        if not active and not later:
            return
        bounds = [last[index] for index in active if not done[index]] + [floors[index] for index in later]
        horizon = min(bounds) if bounds else None
        parts = []
        for index in active:
            chunk = loaded[index]
            cut = len(chunk) if horizon is None else int(np.searchsorted(chunk.times, horizon, side='left'))
            if cut == len(chunk):
                parts.append(chunk)
                loaded[index] = None
            elif cut:
                parts.append(slice_rows(chunk, 0, cut))
                loaded[index] = slice_rows(chunk, cut, len(chunk))
        if not parts:
            # 没有早于H的行：卡在H上的文件各多取一块，H随之前移或该文件读完。
            for index in active:
                if not done[index] and last[index] == horizon:
                    fetch(index)
            for index in sorted(later):
                if floors[index] == horizon:
                    later.remove(index)
                    fetch(index)
            continue
        merged = concat_chunks(parts)
        if len(parts) > 1:
            # 各段按文件位置相接，稳定排序保证同一时刻先文件位置、后文件内先后。
            merged = take_rows(merged, np.argsort(merged.times, kind='stable'))
        yield merged
