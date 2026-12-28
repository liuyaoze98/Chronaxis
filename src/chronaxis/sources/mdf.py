"""把MDF 4总线记录接入分析：与ASC、BLF、原始报文CSV相同的逐帧接口，另能整段给出（MF4-01/A5）。

职责: 按文件头与配置定出时间参照；只交出要的报文，其余只计帧数与首末时间；能整段处理的一段一次给出，不为每一帧建记录。
输入: MDFSpec。输出: RawCANRecord，或peek_run给出的一段（MDFRun）。
时间: 文件头是UTC时，absolute直接用它，不需要时区；当地时刻＝UTC＋文件写的时差（没写时用配置的timezone，都没有时按UTC写）。
    文件头注明是当地时间时，absolute需要配置写timezone。文件写了时差、配置又写了不同的timezone时报错。文件头时刻为0当作没有日期。
    relative的坐标与BLF相同：有日期时是当地时刻的纳秒数，没有日期时是距开始的纳秒数。
约束: 时间全程是整数纳秒；帧已按时间排好，同一文件内不会倒退。
"""
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..legacy.records import LegacyRawFrame
from ..results.budget import ResourceBudget, _cleanup_owner
from ..results.direct_frames import EXTENDED_BIT, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_ERROR, KIND_FD, KIND_REMOTE
from ..timebase.conversion import checked_add_ns
from .mdf_blocks import MDF4File, MDFError
from .mdf_can import CANFrames, CANGroups
from .mdf_spec import MDFSpec
from .raw_can import CANTextError, RawCANRecord

MDF_HEADROOM = 48 << 20  # 读一个文件最多要预约的内存：标准规定压缩段解开后不超过4 MiB，几份副本加起来不超过这么多。
RUN_ROWS = 8192  # 一段最多交出几帧：处理器缓存放得下，解码后的列块也不会过大。
_MINUTE_NS = 60 * 10 ** 9


@dataclass(frozen=True, slots=True)
class MDFClock:
    """一个文件的时间参照。anchor_ns为记录开始的当地时刻（没有日期时为None）；analysis_ns、record_ns加上帧的时间就是分析时间与导出用的记录时刻；
    zone_minutes为当地时刻所用的时差，不知道时为None。"""
    anchor_ns: 'int | None'  # 记录开始的当地时刻（纳秒）；没有日期时为None。
    analysis_ns: int  # 加上帧的时间就是分析时间。
    record_ns: int  # 加上帧的时间就是导出用的记录时刻。
    zone_minutes: 'int | None'  # 当地时刻所用的时差（分钟）；不知道时为None。


def file_clock(file: MDF4File, spec: MDFSpec) -> MDFClock:
    """按模块说明里的规则定出时间参照。参数: file (MDF4File): 打开的文件；spec (MDFSpec): 声明。返回: MDFClock。
    异常: CANTextError为缺日期、缺时区、时区与文件不符，或时差不合理。"""
    def fail(message: str) -> CANTextError:
        """参数: message (str): 说明。返回: 带文件名的错误。异常: 无。"""
        return CANTextError(spec.path, None, message)

    zone = None
    if file.offsets_known and not file.local_time:
        zone = file.zone_minutes + file.daylight_minutes
        if not -1439 <= zone <= 1439:
            raise fail(f'The time zone in the MF4 file header is not valid ({zone} minutes)')
    declared = spec.timezone_offset_minutes
    if zone is not None and declared is not None and zone != declared:
        raise fail(f'The MF4 file says its local time is UTC{zone_text(zone)}, but the config says UTC{zone_text(declared)}; remove timezone, or correct it')
    zone = declared if zone is None else zone
    # 文件头给出的当地时刻；0表示没有写。
    wall = None if not file.start_ns else file.start_ns if file.local_time else file.start_ns + (zone or 0) * _MINUTE_NS
    anchor = wall if spec.start_ns is None else spec.start_ns
    if not spec.absolute:
        base = wall or 0
    elif anchor is None:
        raise fail('The MF4 file header has no date, so it cannot be read as absolute; write start for the file in its paths item to give the start time')
    elif spec.start_ns is None and not file.local_time:
        base = file.start_ns
    elif zone is None:
        raise fail('The start time is a local time without a time zone, so it cannot be read as absolute; write timezone under time')
    else:
        base = anchor - zone * _MINUTE_NS
    return MDFClock(anchor, checked_add_ns(base, spec.offset_ns), spec.file_offset_ns if anchor is None else anchor, zone)


def first_times(specs: tuple) -> list:
    """各文件第一帧的分析时间。参数: specs (tuple): MDFSpec。返回: 纳秒列表；没有帧的文件是0，读它时马上就会读完。异常: 见MDFRead。只读每个文件的开头。"""
    found = []
    for spec in specs:
        with MDFRead(spec, ResourceBudget()) as reader:
            record = next(reader, None)
        found.append(0 if record is None else record.time_ns)
    return found


def clock_notes(specs: tuple) -> tuple:
    """只记了UTC、没有时差的文件：日期照UTC写，提醒怎样改成当地时间。参数: specs (tuple): 各文件的声明，只看MDFSpec。返回: 英文说明，最多一条。异常: 见MDFRead。"""
    names = []
    for spec in specs:
        if type(spec) is MDFSpec and spec.start_ns is None:
            with MDFRead(spec, ResourceBudget()) as reader:
                if reader.anchor_ns is not None and reader.clock.zone_minutes is None and not reader.local_time:
                    names.append(spec.path.name)
    if not names:
        return ()
    several = len(names) > 1
    return (f'{names[0]}{f" and {len(names) - 1} more" if several else ""}: the file{"s give" if several else " gives"} UTC without a local time zone, so dates are in UTC. '
            'For local dates, use a config file with time: {time_type: absolute, timezone: "+08:00"} (your own zone).',)


def zone_text(minutes: int) -> str:
    """时差的写法，如+08:00。参数: minutes (int): 分钟。返回: str。异常: 无。"""
    return f'{"-" if minutes < 0 else "+"}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}'


@dataclass(slots=True)
class MDFRun:
    """连续交出的一段帧。frames只有要交出的帧；rows为它们在文件里是第几帧（从0起）；times为它们的分析时间；
    end、end_stamp为走完这一段时走过的帧数与最后一帧的时刻，含不交出的。"""
    frames: CANFrames  # 要交出的帧。
    rows: np.ndarray  # 它们在文件里是第几帧，从0起。
    times: np.ndarray  # 它们的分析时间（int64纳秒）。
    end: int  # 走完这一段时一共走过多少帧，含不交出的。
    end_stamp: int  # 走过的最后一帧的时刻，含不交出的。


class MDFRead:
    """一个MDF 4总线记录的读取器：可以逐帧迭代，也可以整段取（peek_run、commit_run、leave_run，用法与原始报文CSV的相同）。

    状态: local_time为文件头注明是当地时间；count为已经走过的帧数（含没有交出的），first_ns、last_ns为走过的帧的最早、最晚分析时间；exhausted为已经没有帧可交出。读完、出错都会关闭文件。
    """

    def __init__(self, spec: MDFSpec, budget: ResourceBudget, *, check_cancel: object = None, retain_original: bool = False, retain_source_time: bool = False,
                 emit_frame_ids: 'Iterable | None' = None, channel: 'int | None' = None, pool: object = None) -> None:
        """打开文件，定出时间参照与CAN记录组。

        参数: spec (MDFSpec): 声明；budget (ResourceBudget): 内存额度；check_cancel (object): 可选的无参取消回调；retain_original (bool): 二进制文件
            没有原文，与BLF一样不起作用；retain_source_time (bool): 记录里带上导出用的记录时刻；emit_frame_ids (Iterable | None): 只交出这些报文ID；
            channel (int | None): 与emit_frame_ids一起给时只交出这个通道（从0起）；pool (object): 可选线程池，用来解压。
        返回: None。异常: MDFError、CANTextError、OSError、额度与取消；失败时已关闭文件。
        """
        if type(spec) is not MDFSpec:
            raise TypeError('MDFRead needs an MDFSpec')
        self.spec, self._retain_source_time, self._channel = spec, retain_source_time, channel
        self._ids = None if emit_frame_ids is None else np.array(sorted(emit_frame_ids), np.uint32)
        self.count, self.first_ns, self.last_ns = 0, None, None
        self._loaded, self._runs = 0, deque()
        self._piece, self._piece_at, self._refused, self._closed, self.exhausted = None, 0, False, False, False
        self._file = MDF4File(spec.path, budget, pool=pool, check_cancel=check_cancel)
        try:
            self.clock = file_clock(self._file, spec)
            self.groups, self.local_time = CANGroups(self._file), self._file.local_time
            # 没有限定ID时全要；限定了的，其余帧只看时刻、ID与通道。
            self._parts = self.groups.parts(None if self._ids is None else self._wanted)
        except BaseException:
            self._file.close()
            raise
        self.anchor_ns = self.clock.anchor_ns
        self.anchor_has_fraction = self.anchor_ns is not None and self.anchor_ns % 10 ** 9 != 0

    @property
    def closed(self) -> bool:
        """是否已关闭。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    @property
    def notes(self) -> tuple:
        """读的过程中要告诉用户的事。参数: 无。返回: 英文句子的元组。异常: 无。"""
        return tuple(self._file.notes)

    def __enter__(self) -> 'MDFRead':
        """参数: 无。返回: 自己。异常: 无。"""
        return self

    def __exit__(self, *_: object) -> None:
        """关闭文件。参数: _ (object): 异常信息，不使用。返回: None。异常: 无。"""
        self.close()

    def close(self) -> None:
        """关闭文件并退还额度；可以重复调用。参数: 无。返回: None。异常: 关闭错误。"""
        if not self._closed:
            self._parts.close()
            self._file.close()
            self._piece = None
            self._runs.clear()
            self._closed = True

    def edges(self) -> 'tuple | None':
        """不读中间的数据，得到第一帧与最后一帧的分析时间。参数: 无。返回: 两个纳秒数，没有帧时都是None；要读完才知道的文件返回None。异常: 见CANGroups.edges。"""
        found = self.groups.edges()
        return found if found is None or found[0] is None else tuple(checked_add_ns(value, self.clock.analysis_ns) for value in found)

    def frame_parts(self) -> Iterator:
        """整批给出全部帧，供转换、统计使用；与逐帧迭代二选一。参数: 无。返回: CANFrames的迭代器。异常: 见CANGroups.parts。"""
        return self.groups.frames()

    def _passed(self, count: int, stamp: int) -> None:
        """走过了若干帧。参数: count (int): 本文件内走过的总数；stamp (int): 最后走过的一帧的时间。返回: None。异常: 时间超出范围时的换算错误。"""
        self.count, self.last_ns = count, checked_add_ns(int(stamp), self.clock.analysis_ns)

    def _load(self) -> bool:
        """装入下一段要交出的帧；中间没有要交出的只计数。参数: 无。返回: bool，False为读完。异常: 见CANGroups.parts。"""
        if self._piece is not None:
            self._passed(self._piece.end, self._piece.end_stamp)
            self._piece = None
        while not self._runs:
            part = next(self._parts, None)
            if part is None:
                self.exhausted = True
                return False
            base, self._loaded = self._loaded, self._loaded + len(part)
            first, last = int(part.stamp_ns[0]), int(part.stamp_ns[-1])
            # 首末两帧换算不越界，中间的也不会。
            begin, _ = checked_add_ns(first, self.clock.analysis_ns), checked_add_ns(last, self.clock.analysis_ns)
            if self.first_ns is None:
                self.first_ns = begin
            count = len(part.rows)
            if not count:
                self._passed(self._loaded, last)
            for at in range(0, count, RUN_ROWS):
                chosen, rows = part.frames.take(slice(at, at + RUN_ROWS)), part.rows[at:at + RUN_ROWS]
                # 最后一段连同它后面不交出的帧一起走完。
                end = (self._loaded, last) if at + RUN_ROWS >= count else (base + int(rows[-1]) + 1, int(chosen.stamp_ns[-1]))
                self._runs.append(MDFRun(chosen, rows + base, chosen.stamp_ns + self.clock.analysis_ns, *end))
        self._piece, self._piece_at, self._refused = self._runs.popleft(), 0, False
        return True

    def _wanted(self, identifier: np.ndarray, channel: np.ndarray) -> np.ndarray:
        """要交出哪些帧，见CANGroups.parts。参数: identifier (np.ndarray): 含扩展标志的ID；channel (np.ndarray): 从1起的通道号。返回: 布尔数组。异常: 无。"""
        identifier = identifier & np.uint32(EXTENDED_BIT - 1)
        wanted = identifier == self._ids[0] if self._ids.size == 1 else np.isin(identifier, self._ids)
        return wanted if self._channel is None else wanted & (channel == self._channel + 1)

    def __iter__(self) -> 'MDFRead':
        """参数: 无。返回: 自己。异常: 无。"""
        return self

    def __next__(self) -> RawCANRecord:
        """取下一帧。参数: 无。返回: RawCANRecord。异常: StopIteration为读完；其余见_load。读完与出错都已关闭文件。"""
        if self._closed:
            raise StopIteration
        try:
            if (self._piece is None or self._piece_at >= len(self._piece.rows)) and not self._load():
                raise StopIteration
            frames, row = self._piece.frames, self._piece_at
            place, moment, stamp = int(self._piece.rows[row]), int(self._piece.times[row]), int(frames.stamp_ns[row])
            self._piece_at += 1
            self._passed(place + 1, stamp)
            code = None
            if frames.kind[row] == KIND_REMOTE and not frames.flags[row] & FLAG_REMOTE_NO_DLC:
                code = int(frames.dlc[row])
            source = (stamp + self.clock.record_ns, self.anchor_ns) if self._retain_source_time else ()
            return RawCANRecord(self.frame(frames, row, moment), moment, self.spec.path, None, place, None, 'mdf4-v1', code, False, *source)
        except StopIteration:
            self.close()
            raise
        except BaseException as error:
            _cleanup_owner(self, error, 'mdf_read_cleanup_owner', 'MF4 bus log reading')
            raise

    @staticmethod
    def frame(frames: CANFrames, row: int, moment: int) -> LegacyRawFrame:
        """建一条原帧，字段含义与python-can读BLF得到的相同：CAN FD帧的dlc为字节数。参数: frames (CANFrames): 一段；row (int): 第几帧；moment (int): 时间。
        返回: LegacyRawFrame。异常: 无。"""
        kind, flags, identifier, size = int(frames.kind[row]), int(frames.flags[row]), int(frames.identifier[row]), int(frames.length[row])
        fast = kind == KIND_FD or kind == KIND_ERROR and size > 8
        return LegacyRawFrame(timestamp=moment / 10 ** 9, arbitration_id=identifier & EXTENDED_BIT - 1, is_extended_id=bool(identifier & EXTENDED_BIT),
                              is_remote_frame=kind == KIND_REMOTE, is_error_frame=kind == KIND_ERROR, channel=int(frames.channel[row]) - 1,
                              dlc=size if fast else int(frames.dlc[row]), data=frames.data[row, :size].tobytes(), is_fd=fast, is_rx=not flags & FLAG_TX,
                              bitrate_switch=bool(flags & FLAG_BRS), error_state_indicator=bool(flags & FLAG_ESI))

    @property
    def run_done(self) -> bool:
        """是否正停在两段之间。参数: 无。返回: bool。异常: 无。"""
        return self._piece is None or self._piece_at >= len(self._piece.rows)

    def peek_run(self) -> 'MDFRun | None':
        """看下一段要交出的帧；随后用commit_run整段计入，或用leave_run改为逐帧取。

        参数: 无。返回: MDFRun；这一段有错误帧、已经逐帧取过一部分、
        或文件读完时为None。异常: 见_load。
        """
        if self._closed or self.run_done and not self._load() or self._piece_at or self._refused:
            return None
        if (self._piece.frames.kind == KIND_ERROR).any():
            self._refused = True
            return None
        return self._piece

    def commit_run(self) -> None:
        """整段计入，效果与逐帧取完这一段相同。参数: 无。返回: None。异常: 无。"""
        piece = self._piece
        self._passed(int(piece.rows[-1]) + 1, int(piece.frames.stamp_ns[-1]))
        self._piece_at = len(piece.rows)

    def leave_run(self) -> None:
        """这一段改为逐帧取。参数: 无。返回: None。异常: 无。"""
        self._refused = True

    def run_frame(self, piece: MDFRun, index: int) -> LegacyRawFrame:
        """为一段里的某一帧建原帧，供调用方确定这种报文怎样解码。参数: piece (MDFRun): peek_run的返回值；index (int): 第几个要交出的。返回: LegacyRawFrame。异常: 无。"""
        return self.frame(piece.frames, index, int(piece.times[index]))
