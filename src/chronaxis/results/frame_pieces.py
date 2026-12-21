"""把一路报文输出按时长或帧数切成几份（CAN-TOOLS-02，BL-04）：切分规则与“每帧属于第几份”的数组计算。

做什么: 转换命令的--piece-duration、--piece-frames（配置outputs.can_frames.pieces，Python参数piece_duration、piece_frames）
    给出一个PieceRule；直接导出写出时，对每一路输出（合成一个文件时整路一份，按源文件分开写出时每个源文件一路）
    用PieceStream逐批算出每帧属于第几份，同一份的帧写进同一个文件。
怎样切:
    按时长：第k份为[起点+k×时长, 起点+(k+1)×时长)，左闭右开，正好落在分界的帧归下一份；起点由调用方给（截取段的起点），
        没有时取这一路的第一帧。时间用分析时间（归并用的时间），与截取段的起止是同一种时间。
    按帧数：按写出的先后每满N帧换下一份，最后一份可以不满。
    序号：只给真正有帧的份编号，从1起连续，不跳号（某个时长里一帧都没有时不占序号）。
输入输出: numpy数组（int64分析时间）；不读写文件。
约束: 同一路里传入的时间必须不减（直接导出按归并先后写出，本来就不减）；违反时抛ValueError，不在这里重排。
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class PieceRule:
    """切分规则：duration_ns与frames恰好给一个。

    duration_ns为每份的时长（纳秒，正整数）；frames为每份的帧数（正整数）；text为用户原样写的时长文字（例如'600s'），
    按帧数切时为None，转换记录照它写。
    """

    duration_ns: 'int | None' = None  # 每份最多多长时间（纳秒）；按帧数切时为None。
    frames: 'int | None' = None  # 每份最多多少帧；按时长切时为None。
    text: 'str | None' = None  # 用户写的时长原文，例如'600s'；按帧数切时为None。

    def __post_init__(self) -> None:
        """核对恰好给了一种切法且为正整数。参数: 无。返回: None。异常: ValueError为两种都给、都没给或不是正整数。"""
        given = [value for value in (self.duration_ns, self.frames) if value is not None]
        # 两种切法只能选一种：同时给时不知道以哪个为准。
        if len(given) != 1:
            raise ValueError('Write one of piece duration and piece frames')
        # 时长与帧数都必须是正整数：0或负数会切出无穷多份。
        if type(given[0]) is not int or given[0] < 1:
            raise ValueError('The piece duration or frame count must be a positive whole number')

    def words(self) -> str:
        """写成转换记录与屏幕摘要里的一句英文。参数: 无。返回: 例如'every 600 s'、'every 1,000,000 frames'。异常: 无。"""
        if self.frames is not None:
            return f'every {self.frames:,} frames'
        from decimal import Decimal
        # 纳秒换成秒，去掉小数末尾多余的0（600秒写“600 s”，1.5秒写“1.5 s”），读起来更直白。
        seconds = format(Decimal(self.duration_ns).scaleb(-9).normalize(), 'f')
        return f'every {seconds} s'

    def to_record(self) -> dict:
        """转换记录里的写法。参数: 无。返回: {'duration_ns': 整数, 'duration': 原文}或{'frames': 整数}。异常: 无。"""
        if self.frames is not None:
            return {'frames': self.frames}
        return {'duration_ns': self.duration_ns, 'duration': self.text}


class PieceStream:
    """一路输出的切分状态：起点、已写帧数、当前份的原始编号与连续序号。

    不变量: number为最近一份的连续序号（还没有帧时为0）；raw为它按规则算出的原始编号（按时长时是第几个时长，
    按帧数时是第几个N帧），同一路里raw只增不减；count为这一路已经分好的帧数；origin为按时长切时的起点（还没定时为None）。
    """

    __slots__ = ('rule', 'origin', 'count', 'raw', 'number', 'last')  # 状态各项，含义见类说明；last为上一批最后一帧的时间。

    def __init__(self, rule: PieceRule, origin: 'int | None' = None) -> None:
        """建立还没有帧的状态。

        参数: rule (PieceRule): 切分规则；origin (int | None): 按时长切时的起点（分析时间纳秒），None表示取这一路的第一帧。
        返回: None。异常: 无。
        """
        self.rule, self.origin = rule, origin
        self.count, self.raw, self.number, self.last = 0, None, 0, None

    def assign(self, times: np.ndarray) -> np.ndarray:
        """给这一路接下来的一批帧算出各自的连续序号（从1起），并推进状态。

        参数: times (np.ndarray): 这批帧的分析时间，int64一维，按写出先后排列、不减；按帧数切时只用它的长度。
        返回: 与times等长的int64数组，每帧所属份的连续序号。
        异常: ValueError为按时长切时时间倒退，或有帧早于起点。
        做法: 先按规则算原始编号（数组整除），再把原始编号换成连续序号：与上一批最后一份相同的原始编号沿用原序号，
            每出现一个新的原始编号序号加一。原始编号在一批里不减，所以只要数“变了几次”。
        """
        size = int(times.size)
        if size == 0:
            return np.zeros(0, dtype=np.int64)
        if self.rule.frames is not None:
            # 按帧数：这一路的第count帧起依次编号，每N帧一个原始编号。
            raw = (self.count + np.arange(size, dtype=np.int64)) // self.rule.frames
        else:
            # 按时长：起点没给时取这一路的第一帧；之后的帧不能早于起点，也不能比上一帧早。
            first = int(times[0])
            if self.origin is None:
                self.origin = first
            if self.last is not None and first < self.last or (size > 1 and bool((times[1:] < times[:-1]).any())):
                raise ValueError('Frame times go backwards inside one output, so it cannot be cut into pieces by duration')
            if first < self.origin:
                raise ValueError('A frame is earlier than the start of the pieces')
            raw = (times - self.origin) // self.rule.duration_ns
            self.last = int(times[-1])
        # 原始编号变了的位置各开一份新的；第一帧的原始编号与上一批最后一份不同时也开新的一份。
        changed = np.empty(size, dtype=bool)
        changed[0] = self.raw is None or int(raw[0]) != self.raw
        changed[1:] = raw[1:] != raw[:-1]
        numbers = self.number + np.cumsum(changed, dtype=np.int64)
        self.number, self.raw = int(numbers[-1]), int(raw[-1])
        self.count += size
        return numbers
