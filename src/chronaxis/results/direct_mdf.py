"""直接导出的MF4部分：整批读一个MF4文件的CAN帧，交给与ASC、BLF共用的归并、筛选、改写与写出（MF4-01/A6）。

输入: MDFSpec与内存额度。输出: FrameBatch（总带帧字段；MF4来源一律由帧字段生成目标格式）。
流程: 构造时打开文件头取时间常数，随即关闭；batches()再打开，按sources.mdf给出的整批CANFrames逐批交出。
约束: 时间全程整数纳秒，分析时间与记录时刻都只差一个固定值；错误帧与CAN FD帧放进special保留原帧，其余只有数组。
"""
from collections.abc import Iterator

import numpy as np

from ..sources.mdf import MDFRead, MDFSpec
from ..sources.mdf_can import CANFrames
from .direct_frames import KIND_ERROR, FrameBatch, FrameColumns


class MDFFileScanner:
    """一个MF4文件的整批读取，对外的属性与方法同BLFFileScanner。

    字段: key_base、out_base加上帧的时间就是分析时间、导出时钟；anchor_ns为日期参照，没有日期时为None；
    zone为文件头开始时刻的时差：(分钟,)，()为只知道是UTC，None为当地时刻、没有日期或由start给出（写MF4时照抄，见MF4Output.finish）；frames为已交出的帧数；empty恒为False。
    """

    def __init__(self, spec: MDFSpec, budget: object, *, check_cancel: object = None, pool: object = None) -> None:
        """打开文件头，确定时间常数。参数: spec (MDFSpec): 声明；budget (object): 内存额度；check_cancel (object): 可选的无参取消回调；
        pool (object): 可选线程池，用来解压。返回: None。异常: 见MDFRead；类型不对为TypeError。"""
        self.spec, self._budget, self._cancel, self._pool = spec, budget, check_cancel, pool
        self.frames, self.empty = 0, False
        with MDFRead(spec, budget) as reader:
            self.key_base, self.out_base = reader.clock.analysis_ns, reader.clock.record_ns
            self.anchor_ns, self.anchor_has_fraction = reader.anchor_ns, reader.anchor_has_fraction
            minutes = reader.clock.zone_minutes
            self.zone = None if reader.anchor_ns is None or reader.local_time or spec.start_ns is not None else () if minutes is None else (minutes,)

    def analysis_ns(self, stamp_ns: np.ndarray) -> np.ndarray:
        """帧的时间换成分析时间。参数: stamp_ns (np.ndarray): int64纳秒。返回: int64数组。异常: 无。"""
        return stamp_ns + self.key_base

    def rebuild_delta(self, legacy: bool) -> int:
        """导出时钟减分析时间，供报文重建判断相邻两帧能否插值。参数: legacy (bool): 不使用，只对旧BLF来源有区别。返回: 纳秒。异常: 无。"""
        return self.out_base - self.key_base

    def frame_line(self, batch: FrameBatch, index: int, ordinal: int) -> None:
        """MF4是二进制文件，没有行号。参数: batch (FrameBatch): 不使用；index (int): 第几帧，不使用；ordinal (int): 文件里的帧序号，不使用。返回: None。异常: 无。"""
        return None

    def batches(self) -> Iterator:
        """从头读文件，逐批交出全部帧。参数: 无。返回: FrameBatch的迭代器。异常: 见MDFRead与CANGroups.frames。"""
        self.frames = 0
        with MDFRead(self.spec, self._budget, check_cancel=self._cancel, pool=self._pool) as reader:
            for frames in reader.frame_parts():
                self.frames += len(frames)
                yield FrameBatch(frames.stamp_ns, frames.kind, columns=frame_columns(frames))


def frame_columns(frames: CANFrames) -> FrameColumns:
    """换成各格式共用的帧字段。参数: frames (CANFrames): 一批。返回: FrameColumns。异常: 无。
    读取器已核对CAN FD帧的字节数与DLC相符，所以只有错误帧要放原帧。"""
    special, rows = None, np.flatnonzero(frames.kind == KIND_ERROR)
    if rows.size:
        special = np.full(len(frames), None, dtype=object)
        for row in rows.tolist():
            special[row] = MDFRead.frame(frames, row, int(frames.stamp_ns[row]))
    return FrameColumns(frames.channel, frames.identifier, frames.flags, frames.dlc, frames.data, special)
