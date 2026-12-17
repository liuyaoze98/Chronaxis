"""直接导出的CSV部分：按块读原始报文CSV，交出带帧字段的一批批帧；另把帧字段整批写成CSV行（FIX-CSV-01）。

写（build_csv_lines）：把帧字段整批写成“序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,”这种原始报文CSV行，
供outputs.can_frames.format为csv时使用；写法照旧设备的导出文件，本项目的原始报文CSV读取器配上相应的列映射即可读回。

读（CSVFileScanner）：解析由原始报文CSV读取器CANCSVRead完成——常见写法的行按块整批读出，个别读不通的行由它逐行解释
（远程帧、错误帧、CAN FD帧等也在其中）。本模块只把它交出的各段拼成直接导出用的FrameBatch：
经典数据帧与远程帧拆成字段列，错误帧、CAN FD帧保留原帧，由写出一侧逐帧处理。哪些行算一帧、时间怎样解释、
出错时报什么，都与读取器相同。来源不适合整批解析（时间为ISO文本、出现双引号、有固定值的字段等，FIX-EXPORT-03）时，
改用读取器逐条读出记录、每几千条拼成一批，仍由直接导出整批写出；读到中途才发现不能整批解析时，从头逐条读并跳过已经交出的帧。
布局缺帧格式（要靠DBC识别）或缺收发方向时抛DirectExportUnsupported，由调用方改走原有的逐帧路径；
数据错误与时间回退按读取器的文字报出。
CSV没有日期参照：anchor_ns为None，时间按“来源时间”交出（分析时间减去配置的固定偏移），与逐帧路径的导出时钟相同。
本模块只读输入文件，不写文件。
"""

import numpy as np

from ..sources.raw_can import RawCANRecord
from ..sources.raw_csv import CANCSVRead, CANCSVSpec
from ..sources.raw_csv_batch import CSV_BLOCK_BYTES, SCAN_COST_FACTOR, CSVBatchUnavailable
from .budget import _release_owned_ram, _reserve_owned_ram
from .errors import BudgetExceededError
from .direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FLAG_REMOTE, FLAG_TX, FrameBatch, FrameColumns,
                            KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE)

_BLOCKS_AHEAD = 4  # 有线程池时同时整批解析的块数。
RECORD_BATCH = 4096  # 逐条读时每批的帧数。
_RECORD_COST = 1024  # 逐条读时每条记录（读取器的记录对象与帧对象）按这个数额预约内存。


class CSVFileScanner:
    """按块读一个原始报文CSV文件，交出一批一批的帧；对外的属性与方法同ASCFileScanner。

    key_base为行的来源时间加上它得到分析时间（即配置的固定偏移）；out_base为0（来源时间就是导出时钟）；
    anchor_ns恒为None（CSV没有日期参照）。first_key为第一帧的分析时间，first_line为它的行号；
    没有任何帧的文件empty为True，这两个值没有意义。batches()才真正读全文件。
    """

    def __init__(self, spec: CANCSVSpec, budget: 'ResourceBudget', *, want_columns: bool = True, block_bytes: int = CSV_BLOCK_BYTES,
                 check_cancel: 'Callable[[], None] | None' = None, pool: 'ThreadPoolExecutor | None' = None) -> None:
        """核对声明并读到第一帧。

        参数: spec为CANCSVSpec；budget为共享资源账本；want_columns不使用（CSV一律交出帧字段，写出时由字段生成）；
            block_bytes为每次读入的字节数；check_cancel为可选的无参取消回调；pool为可选线程池，给了就提前整批解析几块。
        返回: None。异常: DirectExportUnsupported为第一帧读不出（含布局缺帧格式、CAN FD标志）或没有收发方向；
            TypeError为spec类型不对；OSError为打不开文件。
        """
        if type(spec) is not CANCSVSpec:
            raise TypeError('CSVFileScanner needs a CANCSVSpec')
        self.spec, self._budget, self._block_bytes = spec, budget, int(block_bytes)
        self._check_cancel, self._pool = check_cancel, pool
        self._held_cost = self._ahead_cost = 0
        self.frames = 0  # 已交出的帧数。
        self.key_base, self.out_base = spec.time.offset_ns, 0
        self.anchor_ns, self.anchor_has_fraction = None, False
        self.empty, self.first_key, self.first_line = True, None, None
        reader = self._reader()
        try:
            record = next(reader, None)
        except (ValueError, OverflowError) as error:
            # 第一帧就读不出：交原有路径按它的方式报错（直接导出没有DBC，不能替缺列的布局识别帧格式）。
            raise DirectExportUnsupported(str(error)) from error
        finally:
            reader.close()
        if record is not None:
            if type(record.frame.is_rx) is not bool:
                raise DirectExportUnsupported('CSV frames have no direction, so they cannot be written directly')
            self.empty, self.first_key, self.first_line = False, record.time_ns, record.line_number

    def _reader(self):
        """建立一个原始报文CSV读取器。参数: 无。返回: CANCSVRead。异常: 原构造错误。不保留时间原文与来源时间。"""
        return CANCSVRead(self.spec, self._budget, check_cancel=self._check_cancel, retain_original=False,
                          retain_source_time=False, block_bytes=self._block_bytes)

    def analysis_ns(self, stamp_ns: np.ndarray) -> np.ndarray:
        """把来源时间换成分析时间。参数: stamp_ns为int64数组。返回: int64数组。异常: 无。"""
        return stamp_ns + self.key_base

    def rebuild_delta(self, legacy: bool) -> int:
        """给出本文件里“导出时钟减分析时间”的固定差，供报文重建判断相邻两帧的时间换算是否一致。
        参数: legacy不使用（只对BLF有区别）。返回: int纳秒；同一来源的各CSV文件相同。异常: 无。"""
        return self.out_base - self.key_base

    def batches(self):
        """从头读文件，逐批交出FrameBatch（可能为空批）。

        参数: 无。返回: 生成器。异常: DirectExportUnsupported为有帧没有收发方向；
            CANTextError为某一行的数据问题或文件内时间回退（文字同读取器）；OSError为读文件失败；取消回调的异常原样传出。
        先按块整批解析：有线程池时提前读入几块并同时解析，按这几块的工作数组预约内存，生成器结束或被关闭时归还。
        来源或读到的某一块不能整批解析时（CSVBatchUnavailable），改由_record_batches逐条读，跳过已经交出的帧，结果与整批解析相同。
        """
        ahead = 1 if self._pool is None else _BLOCKS_AHEAD
        reader = self._reader()
        done = 0  # 整批解析已经交出的帧数。
        try:
            _reserve_owned_ram(self, self._block_bytes * SCAN_COST_FACTOR * ahead, '_ahead_cost')
            try:
                for block, pieces in reader.column_pieces(self._pool, ahead):
                    batch = self._batch(block, pieces)
                    done += len(batch)
                    yield batch
                return
            except CSVBatchUnavailable:
                # 整批解析不适用：关掉这个读取器、归还整批解析的预约后改为逐条读。
                pass
        finally:
            reader.close()
            _release_owned_ram(self, self._ahead_cost, '_ahead_cost')
        yield from self._record_batches(done)

    def _record_batches(self, skip: int):
        """用读取器从头逐条读，每RECORD_BATCH条拼成一批交出。

        参数: skip为开头要跳过的帧数（整批解析已经交出的部分）。
        返回: 生成器，逐批交出FrameBatch。异常: 同batches()；DirectExportUnsupported为内存预算不够或有帧没有收发方向。
        读取器本身在能整批解析的部分仍整批解析，遇到双引号等再改回逐行，结果与逐条迭代相同；这里只多建每条记录的对象。
        """
        reader = self._reader()
        records = []
        try:
            try:
                _reserve_owned_ram(self, RECORD_BATCH * _RECORD_COST, '_ahead_cost')
            except BudgetExceededError as error:
                raise DirectExportUnsupported('The memory budget is not enough for direct export') from error
            for record in reader:
                if skip:
                    skip -= 1
                    continue
                records.append(record)
                if len(records) >= RECORD_BATCH:
                    yield self._records_batch(records)
                    records = []
            if records:
                yield self._records_batch(records)
        finally:
            reader.close()
            _release_owned_ram(self, self._ahead_cost, '_ahead_cost')

    def _records_batch(self, records: list) -> FrameBatch:
        """把逐条读出的一组记录拼成一批帧。

        参数: records为RawCANRecord列表（按文件先后，不为空）。
        返回: FrameBatch（带帧字段）。异常: DirectExportUnsupported为有经典数据帧或远程帧没有收发方向。
        经典数据帧与远程帧拆成字段列（与_batch对逐行解释出的帧做法相同）；错误帧与CAN FD帧放进special保留原帧。
        各列先收进列表，最后一次换成数组。
        """
        count = len(records)
        stamps, kinds, channels, identifiers, flags, codes = [], [], [], [], [], []
        payload = bytearray()
        special = None
        for position, record in enumerate(records):
            frame = record.frame
            kind = (KIND_ERROR if frame.is_error_frame else KIND_FD if frame.is_fd
                    else KIND_REMOTE if frame.is_remote_frame else KIND_DATA)
            stamps.append(record.time_ns)
            kinds.append(kind)
            if kind in (KIND_DATA, KIND_REMOTE):
                if type(frame.is_rx) is not bool:
                    raise DirectExportUnsupported('CSV frames have no direction, so they cannot be written directly')
                channels.append(frame.channel + 1)
                identifiers.append(frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0))
                flags.append((0 if frame.is_rx else FLAG_TX) | (FLAG_REMOTE if kind == KIND_REMOTE else 0))
                codes.append(frame.dlc)
                payload += bytes(frame.data[:8]).ljust(8, b'\x00')
                continue
            if special is None:
                special = np.full(count, None, dtype=object)
            special[position] = frame
            channels.append(0)
            identifiers.append(0)
            flags.append(0)
            codes.append(0)
            payload += bytes(8)
        columns = FrameColumns(np.array(channels, dtype=np.uint32), np.array(identifiers, dtype=np.uint32),
                               np.array(flags, dtype=np.uint8), np.array(codes, dtype=np.uint8),
                               np.frombuffer(bytes(payload), dtype=np.uint8).reshape(count, 8), special)
        self.frames += count
        return FrameBatch(np.array(stamps, dtype=np.int64) - self.key_base, np.array(kinds, dtype=np.uint8), columns=columns)

    def frame_line(self, batch: FrameBatch, index: int, ordinal: int) -> int:
        """给出本文件第ordinal帧的物理行号，供报出与读取器相同的带行号的错误（FIX-EXPORT-03）。

        参数: batch不使用；index不使用；ordinal为这一帧是本文件的第几帧（从0数）。
        返回: int（从1开始）。异常: 读取器的异常；ValueError为文件里没有这么多帧（读取期间被改短）。
        整批读出的帧不带行号（单元格可以跨行），这里用读取器从头逐条数到这一帧，取它记下的行号。只在报错时调用。
        """
        reader = self._reader()
        try:
            for number, record in enumerate(reader):
                if number == ordinal:
                    return record.line_number
        finally:
            reader.close()
        raise ValueError('The CSV file changed during the export')

    def _batch(self, block: 'CSVBlock', pieces: list) -> FrameBatch:
        """把一块的各段拼成一批帧。参数: block为CSVBlock；pieces为CANCSVRead.column_pieces交出的段列表。
        返回: FrameBatch（带帧字段）。异常: DirectExportUnsupported为有帧没有收发方向。
        整批读通的段直接取数组；逐行解释出的帧里，经典数据帧与远程帧拆成字段，错误帧与CAN FD帧放进special保留原帧。
        """
        stamps, kinds, channels, identifiers, flags, codes, payloads, specials = [], [], [], [], [], [], [], []
        any_special = False
        for piece in pieces:
            if type(piece) is RawCANRecord:
                frame = piece.frame
                kind = (KIND_ERROR if frame.is_error_frame else KIND_FD if frame.is_fd
                        else KIND_REMOTE if frame.is_remote_frame else KIND_DATA)
                plain = kind in (KIND_DATA, KIND_REMOTE) and type(frame.is_rx) is bool and 0 <= frame.dlc <= 255
                stamps.append(np.array([piece.time_ns], dtype=np.int64))
                if plain:
                    kinds.append(np.array([kind], dtype=np.uint8))
                    channels.append(np.array([frame.channel + 1], dtype=np.int64))
                    identifiers.append(np.array([frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0)], dtype=np.int64))
                    flags.append(np.array([(0 if frame.is_rx else FLAG_TX) | (FLAG_REMOTE if kind == KIND_REMOTE else 0)], dtype=np.int64))
                    codes.append(np.array([frame.dlc], dtype=np.int64))
                    payloads.append(np.frombuffer(bytes(frame.data[:8]).ljust(8, b'\x00'), dtype=np.uint8).reshape(1, 8))
                    specials.append(np.array([None], dtype=object))
                else:
                    any_special = True
                    kinds.append(np.array([max(kind, KIND_ERROR)], dtype=np.uint8))
                    for target in (channels, identifiers, flags, codes):
                        target.append(np.zeros(1, dtype=np.int64))
                    payloads.append(np.zeros((1, 8), dtype=np.uint8))
                    holder = np.empty(1, dtype=object)
                    holder[0] = frame
                    specials.append(holder)
                continue
            rows, times, extended = piece[0], piece[1], piece[2]
            direction = block.rx[rows]
            if bool((direction < 0).any()):
                raise DirectExportUnsupported('CSV frames have no direction, so they cannot be written directly')
            stamps.append(times)
            kinds.append(np.zeros(rows.size, dtype=np.uint8))
            channels.append(block.channel[rows] + 1)
            identifiers.append(block.identifier[rows] | np.where(extended[rows] == 1, EXTENDED_BIT, 0))
            flags.append(np.where(direction == 0, FLAG_TX, 0))
            codes.append(block.dlc[rows])
            payloads.append(block.data[rows])
            specials.append(np.full(rows.size, None, dtype=object))
        if not stamps:
            return FrameBatch(np.empty(0, dtype=np.int64), np.empty(0, dtype=np.uint8), columns=FrameColumns.empty(0))
        stamp = np.concatenate(stamps) - self.key_base
        columns = FrameColumns(np.concatenate(channels).astype(np.uint32), np.concatenate(identifiers).astype(np.uint32),
                               np.concatenate(flags).astype(np.uint8), np.concatenate(codes).astype(np.uint8),
                               np.concatenate(payloads), np.concatenate(specials) if any_special else None)
        self.frames += int(stamp.size)
        return FrameBatch(stamp, np.concatenate(kinds), columns=columns)


# ---- 写：把帧字段整批写成原始报文CSV行 ----

DAY_MICROSECONDS = 86400 * 10**6
CSV_ENCODING = 'gbk'
CSV_HEAD = '序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,\n'.encode(CSV_ENCODING)
_WORDS = {name: np.frombuffer(text.encode(CSV_ENCODING), dtype=np.uint8) for name, text in (
    ('rx', '接收'), ('tx', '发送'), ('standard', '标准帧'), ('extended', '扩展帧'), ('data', '数据帧'), ('remote', '远程帧'))}
_LOWER_HEX = np.frombuffer(b'0123456789abcdef', dtype=np.uint8)
_UPPER_HEX = np.frombuffer(b'0123456789ABCDEF', dtype=np.uint8)
# 各字段按最宽的写法排开时的起点（每个字段后面一个逗号，行尾一个换行）：序号12位、通道5位、方向4字节、
# 时间16字节、ID 10字节、帧格式6字节、帧类型6字节、长度4字节、数据8个“两位加一个空格”。
_AT = {}
_cursor = 0
for _name, _width in (('sequence', 12), ('channel', 5), ('direction', 4), ('time', 16), ('identifier', 10), ('format', 6),
                      ('kind', 6), ('length', 4), ('data', 24)):
    _AT[_name] = _cursor
    _cursor += _width + 1
_LINE_WIDTH = _cursor + 1


def build_csv_lines(columns: FrameColumns, kind: np.ndarray, value_ns: np.ndarray, first_sequence: int) -> tuple:
    """把一批帧整批写成原始报文CSV行。

    参数: columns为FrameColumns；kind为帧型数组；value_ns为各帧的写出时刻（int64纳秒：当地日期时间或经过时间）；
        first_sequence为这批第一帧的序号（之后逐帧加1）。
    返回: (uint8数组，各行首尾相接、行尾LF；各行字节数的int64数组)。
    异常: ValueError为出现错误帧或CAN FD帧（这种写法只表示经典数据帧与远程帧），或序号超过12位。
    行格式（GBK）: “序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,”，例如
        “0,1,接收,03:59:06.000.0,0x000001ac,标准帧,数据帧,0x08,66 03 E9 57 7C 7D 18 26 ,”。
        时间戳为写出时刻的时:分:秒.毫秒.微秒（毫秒三位，微秒不补零，不足1微秒的部分舍去；超过一天从00:00:00重新计）；
        ID为0x加8位小写十六进制；长度为0x加两位小写十六进制的DLC；数据每个字节两位大写十六进制加一个空格，
        字节数为min(DLC, 8)，远程帧没有数据。
    做法: 先按最宽的写法把每一行放进固定宽度的表，再把用不到的列（序号、通道、微秒的前导位，没有的数据字节）去掉。
    """
    count = int(value_ns.size)
    if count and int(kind.max()) > KIND_REMOTE:
        raise ValueError('CSV export can only write classic data frames and remote frames; the source has error frames or CAN FD frames, so export asc or blf instead')
    if first_sequence + count > 10**12:
        raise ValueError('A CSV export row number has more than 12 digits')
    table = np.full((count, _LINE_WIDTH), 44, dtype=np.uint8)
    keep = np.ones((count, _LINE_WIDTH), dtype=bool)

    def digits(name: str, values: np.ndarray, width: int) -> None:
        """把一列非负整数按十进制写进表里并去掉前导零。参数: name为字段名；values为int64数组；width为位数。返回: None。异常: 无。"""
        begin = _AT[name]
        for position in range(width):
            scale = 10 ** (width - 1 - position)
            table[:, begin + position] = (values // scale) % 10 + 48
            keep[:, begin + position] = (values >= scale) | (position == width - 1)

    digits('sequence', first_sequence + np.arange(count, dtype=np.int64), 12)
    digits('channel', columns.channel.astype(np.int64), 5)
    begin = _AT['direction']
    table[:, begin:begin + 4] = np.where((columns.flags & FLAG_TX).astype(bool)[:, None], _WORDS['tx'], _WORDS['rx'])
    # 时间：整秒部分拆成时分秒，其余拆成毫秒与微秒。
    micro = (value_ns // 1000) % DAY_MICROSECONDS
    seconds, rest = micro // 10**6, micro % 10**6
    begin = _AT['time']
    for position, part in enumerate((seconds // 36000, (seconds // 3600) % 10, None, (seconds // 600) % 6, (seconds // 60) % 10, None,
                                     (seconds // 10) % 6, seconds % 10)):
        table[:, begin + position] = 58 if part is None else part + 48
    milli, tail = rest // 1000, rest % 1000
    table[:, begin + 8] = table[:, begin + 12] = 46
    for position in range(3):
        scale = 10 ** (2 - position)
        table[:, begin + 9 + position] = (milli // scale) % 10 + 48
        table[:, begin + 13 + position] = (tail // scale) % 10 + 48
        keep[:, begin + 13 + position] = (tail >= scale) | (position == 2)
    identifier = columns.identifier.astype(np.int64)
    begin = _AT['identifier']
    table[:, begin], table[:, begin + 1] = 48, 120
    for position in range(8):
        table[:, begin + 2 + position] = _LOWER_HEX[((identifier & 0x1fffffff) >> (4 * (7 - position))) & 15]
    begin = _AT['format']
    table[:, begin:begin + 6] = np.where((identifier & EXTENDED_BIT).astype(bool)[:, None], _WORDS['extended'], _WORDS['standard'])
    remote = kind == KIND_REMOTE
    begin = _AT['kind']
    table[:, begin:begin + 6] = np.where(remote[:, None], _WORDS['remote'], _WORDS['data'])
    dlc = columns.dlc.astype(np.int64)
    begin = _AT['length']
    table[:, begin], table[:, begin + 1] = 48, 120
    table[:, begin + 2], table[:, begin + 3] = _LOWER_HEX[(dlc >> 4) & 15], _LOWER_HEX[dlc & 15]
    size = np.where(remote, 0, np.minimum(dlc, 8))
    begin = _AT['data']
    for index in range(8):
        byte = columns.data[:, index]
        table[:, begin + 3 * index], table[:, begin + 3 * index + 1] = _UPPER_HEX[byte >> 4], _UPPER_HEX[byte & 15]
        table[:, begin + 3 * index + 2] = 32
        keep[:, begin + 3 * index:begin + 3 * index + 3] = (index < size)[:, None]
    table[:, _LINE_WIDTH - 1] = 10
    return table[keep], keep.sum(axis=1, dtype=np.int64)
