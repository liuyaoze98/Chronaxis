"""为普通分析与高性能积分器读取BLF文件。

读法有两种，读出的帧、帧序号与各帧时间相同（由test_blf_blocks逐项核对：各类对象、不规整与损坏的内容、任意位置截断）：
- 逐帧读取：沿用python-can的BLFReader，每帧建一个消息对象。要全部帧的读法（导出原帧、高性能积分器、旧式来源、
  input_check为full的检查）用它。
- 整块扫描（PERF-ROUND3-01，见blf_blocks）：只挑目标帧的读法由本模块解压容器、遍历对象头，按通道和报文ID挑帧，
  只给挑中的帧建消息对象；其余帧只计帧数、首末时间与时间先后。文件头仍由python-can读取。预算余量不足
  （少于BLOCK_HEADROOM）或环境变量CHRONAXIS_BLF_BLOCKS=0时保持逐帧读取。`inspect`统计全部帧时也按块取列统计。
python-can以后若改变BLF解析的行为，整块扫描不会自动跟着变，由专项测试在所支持的python-can版本上发现差异。

只保留当前报文，DBC由混合来源共用一次。账本计入本层对象；第三方解压器内部
分配与原BLF路径一样不代表硬RSS上限。不扫描文件、不补日期、不改原帧字段。
BLF没有公开规范：文件头起点是不带时区的日期时间（Windows SYSTEMTIME，到毫秒），对象时间为
相对它的偏移。python-can按UTC数值换算文件头，得到的秒数即“记录时钟”；声明时区后，absolute
分析时间为记录时钟减时区。文件头无效时读取库返回0，视为没有日期。
"""
import os
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from ..legacy.worker import _frame
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..timebase.conversion import convert_time, checked_add_ns, require_int64_ns, INT64_MAX
from .file_boundaries import boundary_message
from .raw_can import RawCANRecord, CANTextError


# 整块扫描（PERF-ROUND3-01）：每块解压内容的目标字节数；一次持有的内容、拼接时的副本及各列按它的4倍估算。
# 512KiB一块时处理器缓存放得下，实测比更大的块快。
_BLOCK_BYTES = 512 << 10
_BLOCK_COST = 4 * _BLOCK_BYTES
# 预算余量至少这么多才用整块扫描：余量小的计划保持逐帧读，不因换读法而超预算。并行读取给每个工作进程的预算按它加。
BLOCK_HEADROOM = 4 * _BLOCK_COST


@dataclass(frozen=True)
class BLFSpec:
    """单文件BLF声明；offset_ns仅平移分析坐标，原timestamp不改。"""
    path: Path
    offset_ns: int = 0  # 分析平移（来源与逐文件偏移之和）。
    timezone_offset_minutes: int | None = None  # absolute时文件头所用时区；relative为None。
    file_offset_ns: int = 0  # offset_ns中逐文件的部分；没有日期的文件导出时用它接续。
    start_ns: int | None = None  # 显式记录开始时刻（不带时区的当地时间纳秒），替代文件头日期。

    def __post_init__(self):
        """核对静态路径、偏移、时区与开始时刻，不打开输入。失败抛类型或范围错误。"""
        if not isinstance(self.path, Path) or self.path.suffix.lower() != '.blf':
            raise ValueError('BLFSpec needs the Path of a .blf file')
        for value in (self.offset_ns, self.file_offset_ns) + (() if self.start_ns is None else (self.start_ns,)):
            if type(value) is not int:
                raise TypeError('The BLF offset and start time must be integer nanoseconds')
            require_int64_ns(value)
        zone = self.timezone_offset_minutes
        if zone is not None and (type(zone) is not int or not -1439 <= zone <= 1439):
            raise ValueError('The BLF time zone offset must be whole minutes from -1439 to 1439')


class BLFRead:
    """持有一个真实BLFReader与当前迭代器，EOF、失败、取消均关闭本次文件。"""

    def __init__(self, spec, budget, *, check_cancel=None, retain_original=False,
                 retain_source_time=False, selected_ids=None, emit_frame_ids=None,
                 channel=None, projection_only=False, time_check_all=False, time_scope='source', frame_only=False, binary_time=False, previous_order_ns=None):
        """接管真实文件并打开BLF库读取器，构造失败附恢复owner。

        参数: spec为BLFSpec，budget为共享账本；选择/时间选项来自已有消费者。
        frame_only只供fast借用同次原消息，其时间和长度仍由fast检查；不构造样本。
        binary_time使纯BLF串行保原二进制float秒换算，previous_order_ns延续前文件顺序。
        返回: 未读首帧的owner。异常: 配置、文件头、预算或取消原错；失败不泄漏自有文件。
        """
        if type(spec) is not BLFSpec:
            raise TypeError('BLFRead needs a BLFSpec')
        self.spec, self._budget, self._check_cancel = spec, budget, check_cancel
        self._retain_source_time = retain_source_time
        if type(frame_only) is not bool or type(binary_time) is not bool:
            raise TypeError('The BLF frame projection and time conversion options must be bool')
        # fast借同次原消息，保留自己的选择、时间及长度检查顺序。
        self._frame_only = frame_only
        self._binary_time = binary_time
        self._selected_ids = selected_ids
        self._emit_frame_ids = None if emit_frame_ids is None else frozenset(emit_frame_ids)
        self._channel=channel
        self._projection_only=projection_only and self._emit_frame_ids is not None
        self._time_check_all=time_check_all
        self._time_scope=time_scope
        if time_scope not in ('source','selected','none') or time_scope!='source' and not self._projection_only:
            raise ValueError('An on-demand BLF time scope needs an explicit target frame projection')
        self.first_order_ns=None
        # 投影路径的首末时间和顺序比较点先按原始浮点秒保存，读取时才换算成纳秒。
        # 精确换算对浮点秒单调不减、固定偏移保持顺序，所以浮点的最小/最大值换算后
        # 就是纳秒的最小/最大值；浮点不降时纳秒也不降，只有浮点回退才需要精确比较。
        self._lo_f=self._hi_f=None  # 已读帧原始秒的最小、最大值。
        self._lo_cache=self._hi_cache=None  # (浮点秒, 纳秒)换算缓存，浮点值变化才重算。
        self._last_order_exact=previous_order_ns  # 顺序比较点的精确纳秒；_order_dirty时以_order_f为准。
        self._order_f=None  # 最近一次顺序检查帧的原始秒；None表示本文件尚未检查过。
        self._order_dirty=False
        self._safe_lo=self._safe_hi=0.0  # 换算加偏移一定不越界的原始秒开区间，打开文件头后确定。
        if self._projection_only or binary_time:
            # 复用已有批读取的精确二进制秒转换，避免对无关帧建立完整模型。
            from ..execution.can_batch_reader import _float_seconds_ns
            self._convert_float=_float_seconds_ns
        self._file = self._reader = self._iterator = None
        # 整块扫描的状态：_blocks为块迭代器（None表示逐帧读）；_block为当前块，_block_base是它第一帧在本文件内的序号，
        # _block_at是块内下一个尚未计入的帧，_chosen与_chosen_at是块内挑中帧的下标及取到第几个。
        self._blocks = self._block = self._emit_array = self._np = self._block_message_type = self._block_iterator = None
        self._blocks_unchecked = False
        self._block_base = self._block_at = self._chosen_at = 0
        self._chosen = ()
        self._block_ordered = False  # 当前块各帧的原始秒是否全程不降且都在安全范围内。
        self._block_refused = False  # 当前块已判定不能整批交出（selected_block），留给逐帧处理。
        # 日期参照与平移在打开文件头后确定；构造失败时保持没有日期的初值。
        self.anchor_ns, self.anchor_has_fraction = None, False
        self.time_shift_ns, self._export_delta = spec.offset_ns, spec.file_offset_ns
        self._fixed_cost = self._held_cost = 0
        self._closed = False
        self.count = 0
        self.full_check_count = 0
        try:
            _reserve_owned_ram(self,65536,'_fixed_cost')
            if check_cancel is not None: check_cancel()
            from ..can_dependencies import import_can_dependency
            can = import_can_dependency('can')
            self._native_message_type=can.Message
            # 文件先安装到owner；BLF头解析失败时也能关闭，不依赖析构回收。
            self._file = spec.path.open('rb')
            self._reader = can.BLFReader(self._file)
            self._iterator = iter(self._reader)
            self._configure_clock()
            self._start_blocks()
            # 原始秒的绝对值留出1秒余量后仍小于该界，换算并加偏移就不会超出int64。
            limit=(INT64_MAX-abs(self.time_shift_ns))/1e9-1.0
            if limit>0:
                self._safe_lo,self._safe_hi=-limit,limit
        except BaseException as error:
            _cleanup_owner(self,error,'blf_read_cleanup_owner','mixed-source BLF setup')
            raise

    def _start_blocks(self) -> None:
        """只挑目标帧的读法在条件满足时改用整块扫描（PERF-ROUND3-01）。参数: 无。返回: None。异常: 无。

        条件: 读取器是python-can自己的BLFReader（测试替身保持逐帧读）；通道与报文ID都是整数；
        预算余量不少于BLOCK_HEADROOM（余量小的计划保持逐帧读，不因换读法而超预算）。
        环境变量CHRONAXIS_BLF_BLOCKS=0关闭整块扫描，用于对照测量。
        """
        if not self._projection_only or self._frame_only or os.environ.get('CHRONAXIS_BLF_BLOCKS') == '0':
            return
        reader = self._reader
        if type(reader).__module__ != 'can.io.blf' or type(reader).__name__ != 'BLFReader' or getattr(reader, 'file', None) is not self._file:
            return
        if self._channel is not None and type(self._channel) is not int or not self._emit_frame_ids \
                or any(type(item) is not int for item in self._emit_frame_ids):
            return
        budget = self._budget
        if type(getattr(budget, 'memory_budget_bytes', None)) is not int or budget.ram_bytes + BLOCK_HEADROOM > budget.memory_budget_bytes:
            return
        from importlib import import_module
        from . import blf_blocks
        _reserve_owned_ram(self, _BLOCK_COST, '_fixed_cost')
        self._np = blf_blocks.np
        self._emit_array = self._np.array(sorted(self._emit_frame_ids), dtype=self._np.int64)
        # 记下打开时的库迭代器与消息类型：第一次取帧时若发现被换过（替身读取），就不用整块扫描。
        self._block_message_type, self._block_iterator, self._blocks_unchecked = self._native_message_type, self._iterator, True
        self._blocks = iter(blf_blocks.BLFBlockScanner(self._file, reader.start_timestamp, self._native_message_type,
                                                       import_module('can.io.blf').BLFParseError, block_bytes=_BLOCK_BYTES))

    def _next_selected(self):
        """整块扫描：取下一个挑中的帧，并把它之前跳过的帧按逐帧读取的规则计入首末时间与顺序检查。

        参数: 无。
        返回: (消息, 本文件内的帧序号)。
        异常: StopIteration为文件读完；其余与逐帧读取同一文件时相同。
        """
        np = self._np
        while True:
            block = self._block
            if block is not None and self._chosen_at < len(self._chosen):
                index = self._chosen[self._chosen_at]
                self._chosen_at += 1
                if index > self._block_at:
                    self._skip(block, self._block_at, index)
                self._block_at = index + 1
                return block.message(index), self._block_base + index
            if block is not None:
                # 这一块里挑中的帧已取完：把块尾剩下的帧计入，再读下一块。
                if block.count > self._block_at:
                    self._skip(block, self._block_at, block.count)
                self._block_base += block.count
                self.count = self._block_base
                self._block = None
            block = next(self._blocks)
            ids = self._emit_array
            chosen = block.arbitration_id == ids[0] if ids.size == 1 else np.isin(block.arbitration_id, ids)
            if self._channel is not None:
                chosen &= block.channel == self._channel
            self._block, self._block_at, self._chosen_at = block, 0, 0
            self._block_refused = False
            self._chosen = np.flatnonzero(chosen).tolist()
            seconds = block.seconds
            # 不降用“后一帧不小于前一帧”判断，时间不是有限数时不成立；首尾在安全范围内则全部在范围内。
            self._block_ordered = bool(self._time_scope == 'source' and self._safe_lo < seconds[0] and seconds[-1] < self._safe_hi
                                       and (block.count < 2 or np.all(seconds[1:] >= seconds[:-1])))

    def _skip(self, block: 'BLFBlock', lo: int, hi: int) -> None:
        """把一块里第lo到hi-1帧（都没被挑中）计入首末时间与顺序检查，结果与逐帧处理相同。

        参数:
            block: 当前块（BLFBlock）。
            lo: 这一段第一帧在块内的下标。
            hi: 这一段最后一帧之后的下标，大于lo。
        返回: None。
        异常: CANTextError为时间回退；换算越界等错误与逐帧读取相同。
        """
        if self._time_scope != 'source':
            # 只看目标帧时间或完全不看时间的读法，跳过的帧不留任何事实。
            return
        if self._block_ordered and (lo or not self._time_check_all or self._order_f is not None and block.seconds[0] >= self._order_f):
            # 整块原始秒不降：这一段最早是第一帧、最晚是最后一帧，每帧都不早于前一帧，逐帧处理也只会走“不降”的分支。
            # lo大于0时前一帧就在本块里（刚计入或刚交出），比较点正是它；lo为0时要先确认不早于上一块的最后一帧。
            low, high = float(block.seconds[lo]), float(block.seconds[hi - 1])
            if self._lo_f is None or low < self._lo_f:
                self._lo_f = low
            if self._hi_f is None or high > self._hi_f:
                self._hi_f = high
            if self._time_check_all:
                self._order_f, self._order_dirty = high, True
            return
        np = self._np
        seconds = block.seconds[lo:hi]
        first = self._block_base + lo
        if self._time_check_all and self._order_f is None:
            # 本文件还没有顺序比较点：第一帧按逐帧规则处理（与上一文件结尾比较并记下本文件起点）。
            self._skipped_frame(float(seconds[0]), first)
            seconds, first = seconds[1:], first + 1
            if not seconds.size:
                return
        low, high = float(seconds.min()), float(seconds.max())
        if not (self._safe_lo < low and high < self._safe_hi):
            # 有的帧换算后可能越界，或时间不是有限数：逐帧按原规则处理，报错也相同。
            for offset, value in enumerate(seconds.tolist()):
                self._skipped_frame(value, first + offset)
            return
        if self._time_check_all:
            previous = np.empty_like(seconds)
            previous[0] = self._order_f
            previous[1:] = seconds[:-1]
            backward = np.flatnonzero(seconds < previous)
            if backward.size:
                # 原始秒有回退：回退的那几帧按逐帧规则用精确纳秒比较，其余各段成批计入。
                start = 0
                for index in backward.tolist():
                    if index > start:
                        self._span(seconds[start:index])
                    self._skipped_frame(float(seconds[index]), first + index)
                    start = index + 1
                if start < seconds.size:
                    self._span(seconds[start:])
                return
            # 原始秒全程不降：换算后也不降，比较点直接移到最后一帧。
            self._order_f, self._order_dirty = float(seconds[-1]), True
        if self._lo_f is None or low < self._lo_f:
            self._lo_f = low
        if self._hi_f is None or high > self._hi_f:
            self._hi_f = high

    def _span(self, seconds: 'np.ndarray') -> None:
        """把一段原始秒不降、都在安全范围内的帧成批计入。参数: seconds为非空float64数组。返回: None。异常: 无。"""
        low, high = float(seconds.min()), float(seconds.max())
        if self._lo_f is None or low < self._lo_f:
            self._lo_f = low
        if self._hi_f is None or high > self._hi_f:
            self._hi_f = high
        if self._time_check_all:
            self._order_f, self._order_dirty = float(seconds[-1]), True

    def _skipped_frame(self, seconds: float, sequence: int) -> None:
        """按逐帧读取的规则计入一个没被挑中的帧；各分支与__next__里非目标帧的处理逐句对应。

        参数:
            seconds: 这一帧的原始秒。
            sequence: 这一帧在本文件内的序号，报错时使用。
        返回: None。
        异常: CANTextError为时间回退；换算越界与非有限时间按原样报出。
        """
        # 帧数与逐帧读法一样在处理这一帧之前计入，报错时两种读法停在同一个帧数上。
        self.count = sequence + 1
        if self._safe_lo < seconds < self._safe_hi:
            if self._lo_f is None or seconds < self._lo_f:
                self._lo_f = seconds
            if self._hi_f is None or seconds > self._hi_f:
                self._hi_f = seconds
            if self._time_check_all:
                if self._order_f is not None and seconds >= self._order_f:
                    self._order_f, self._order_dirty = seconds, True
                else:
                    mapped = self._mapped(seconds)
                    previous = self.last_order_ns
                    if previous is not None and mapped < previous:
                        raise self._boundary_error(sequence, mapped)
                    if self.first_order_ns is None:
                        self.first_order_ns = mapped
                    self._order_f, self._last_order_exact, self._order_dirty = seconds, mapped, False
            return
        raw_ns, _ = self._convert_float(seconds)
        mapped = checked_add_ns(raw_ns, self.time_shift_ns)
        if self._lo_f is None or seconds < self._lo_f:
            self._lo_f = seconds
        if self._hi_f is None or seconds > self._hi_f:
            self._hi_f = seconds
        if self._time_check_all:
            previous = self.last_order_ns
            if previous is not None and mapped < previous:
                raise self._boundary_error(sequence, mapped)
            if self.first_order_ns is None:
                self.first_order_ns = mapped
            self._order_f, self._last_order_exact, self._order_dirty = seconds, mapped, False

    def selected_block(self):
        """整块扫描时把下一块里挑中的帧一次给出（PERF-ROUND3-01/G6）；随后用take_block整批计入，或照常逐帧迭代。

        参数: 无。
        返回: (块, 挑中帧的下标数组)；现在不能整批处理时为None，调用方照常逐帧next。
        异常: 读下一块时与逐帧读取相同的错误。
        不能整批处理的情形: 不是整块扫描的读法；当前块已经逐帧取过一部分；块里的对象长短交错得不规整、只能逐对象往下走；
            本文件还没有顺序比较点（每个文件的第一块）；这一块的时间不是全程不降、或早于上一块的结尾、或可能换算越界；
            读法不看时间、或要保留记录时间。这些情形逐帧处理会有额外的判断或报错，保持原样。
            单个BLF文件的串行读法（binary_time）在整块扫描时与其他读法用同一套时间换算，同样可以整批处理。
        文件读完时也返回None：调用方接着next会得到文件结束。
        """
        if (self._blocks is None or self._blocks_unchecked or self._frame_only or self._retain_source_time
                or self._selected_ids is not None or self._time_scope == 'none' or self._closed):
            return None
        np = self._np
        block = self._block
        if block is not None:
            if self._chosen_at or self._block_at:
                if self._chosen_at < len(self._chosen):
                    return None
                # 这一块里挑中的帧已逐帧取完：把块尾剩下的帧计入，再读下一块（与_next_selected相同）。
                if block.count > self._block_at:
                    self._skip(block, self._block_at, block.count)
                self._block_base += block.count
                self.count = self._block_base
                self._block = block = None
            elif self._block_refused:
                return None
        if block is None:
            try:
                block = next(self._blocks)
            except StopIteration:
                return None
            ids = self._emit_array
            chosen = block.arbitration_id == ids[0] if ids.size == 1 else np.isin(block.arbitration_id, ids)
            if self._channel is not None:
                chosen &= block.channel == self._channel
            self._block, self._block_at, self._chosen_at = block, 0, 0
            self._chosen = np.flatnonzero(chosen).tolist()
            seconds = block.seconds
            self._block_ordered = bool(self._time_scope == 'source' and self._safe_lo < seconds[0] and seconds[-1] < self._safe_hi
                                       and (block.count < 2 or np.all(seconds[1:] >= seconds[:-1])))
            self._block_refused = False
        chosen = np.array(self._chosen, dtype=np.intp)
        seconds = block.seconds
        picked = seconds[chosen]
        usable = (block.classic is not None or block.has_kinds) and self._order_f is not None
        if usable and self._time_scope == 'source':
            # 全部帧都参与首末统计：整块不降、不越界，且不早于比较点（核全部帧的顺序时比较点是上一块的最后一帧，
            # 只核目标帧时是上一个目标帧）。
            first = seconds[0] if self._time_check_all else (picked[0] if picked.size else None)
            usable = self._block_ordered and (first is None or first >= self._order_f)
        elif usable:
            # 只看目标帧的时间：这些帧自己不降、不越界、不早于上一个目标帧。
            usable = not picked.size or bool(self._safe_lo < picked[0] and picked[-1] < self._safe_hi and picked[0] >= self._order_f
                                             and (picked.size < 2 or np.all(picked[1:] >= picked[:-1])))
        if not usable:
            self._block_refused = True
            return None
        return block, chosen

    @property
    def block_done(self) -> bool:
        """整块扫描时当前块里挑中的帧是否已取完（或还没有装入块）。参数: 无。返回: bool；不是整块扫描时为False。异常: 无。"""
        return self._blocks is not None and (self._block is None or self._chosen_at >= len(self._chosen))

    def leave_block(self) -> None:
        """调用方看过selected_block给出的块后决定不整批处理：这一块留给逐帧迭代。参数: 无。返回: None。异常: 无。"""
        self._block_refused = True

    def take_block(self, block: 'BLFBlock', chosen: 'np.ndarray') -> tuple:
        """把selected_block给出的那一块整批计入：效果与把这一块逐帧取完相同（首末时间、顺序比较点、帧数）。

        参数: block为紧接着的上一次selected_block返回的块；chosen为那一次返回的挑中帧下标。
        返回: (挑中帧在本文件内的序号, 挑中帧的分析时刻)，两个int64数组。
        异常: ValueError为没有先调用selected_block，或中间已逐帧取过。
        分析时刻的算式与逐帧读取相同：读取库的秒按精确二进制值、最近偶数舍入成纳秒，再加分析平移；
        selected_block已确认这些秒在安全范围内，换算与相加不会越界。
        """
        if block is not self._block or self._chosen_at or self._block_at or self._block_refused:
            raise ValueError('take_block needs the block that selected_block has just returned')
        from .blf_blocks import seconds_to_ns
        np = self._np
        seconds = block.seconds
        picked = seconds[chosen]
        mapped = seconds_to_ns(picked) + self.time_shift_ns
        if self._time_scope == 'source':
            low, high = float(seconds[0]), float(seconds[-1])
        elif picked.size:
            low, high = float(picked[0]), float(picked[-1])
        else:
            low = high = None
        if low is not None:
            if self._lo_f is None or low < self._lo_f:
                self._lo_f = low
            if self._hi_f is None or high > self._hi_f:
                self._hi_f = high
        if picked.size:
            # 最后一个目标帧按逐帧规则成为比较点（精确纳秒已知）。
            self._order_f, self._last_order_exact, self._order_dirty = float(picked[-1]), int(mapped[-1]), False
        if self._time_scope == 'source' and self._time_check_all and (not picked.size or int(chosen[-1]) != block.count - 1):
            # 块尾还有没挑中的帧：比较点移到最后一帧，精确纳秒到用时再换算。
            self._order_f, self._order_dirty = float(seconds[-1]), True
        sequences = self._block_base + chosen.astype(np.int64)
        self._block_base += block.count
        self.count = self._block_base
        self._block = None
        return sequences, mapped

    def frame_blocks(self, block_bytes: int = _BLOCK_BYTES):
        """按块给出本文件的全部帧（PERF-ROUND3-01，供`inspect`按列统计），不为每一帧建消息对象。

        参数: block_bytes为每块解压后内容的目标字节数。
        返回: BLFBlock的迭代器；不能按块读时为None（读取器不是python-can自己的BLFReader、已经开始逐帧读取、
            开关CHRONAXIS_BLF_BLOCKS=0或预算余量不足），调用方改用逐帧迭代。
        异常: 预算错误。
        各块的帧合起来就是逐帧读取会交出的全部帧，先后相同；调用本方法后不要再逐帧迭代本对象。
        分析时间与记录时间由调用方用time_shift_ns、export_delta、anchor_ns按同样的算式得到。
        """
        reader = self._reader
        if (self.count or self._blocks is not None or os.environ.get('CHRONAXIS_BLF_BLOCKS') == '0'
                or type(reader).__module__ != 'can.io.blf' or type(reader).__name__ != 'BLFReader'
                or getattr(reader, 'file', None) is not self._file):
            return None
        budget = self._budget
        if type(getattr(budget, 'memory_budget_bytes', None)) is not int or budget.ram_bytes + BLOCK_HEADROOM > budget.memory_budget_bytes:
            return None
        from importlib import import_module
        from . import blf_blocks
        # 一次持有的内容、拼接时的副本及各列按块大小的4倍估算，与只挑目标帧时相同。
        _reserve_owned_ram(self, 4 * block_bytes, '_fixed_cost')
        return iter(blf_blocks.BLFBlockScanner(self._file, reader.start_timestamp, self._native_message_type,
                                               import_module('can.io.blf').BLFParseError, block_bytes=block_bytes))

    @property
    def export_delta(self) -> int:
        """记录时间相对读取库秒数换算值的固定差（纳秒）。参数: 无。返回: int。异常: 无。"""
        return self._export_delta

    def _configure_clock(self) -> None:
        """按文件头确定记录时钟、日期参照及分析平移。参数: 无。返回: None。

        异常: CANTextError为absolute读取但文件头没有有效日期且未写start；int64越界。
        记录时钟=读取库秒数+文件内固定差值（写start时把文件头换成start）；absolute分析再减时区，
        relative分析保持原读取库秒数加offset，不因start改变。
        """
        # 读取库对无效文件头返回0，未提供该属性的替身读取器同样视为没有日期。
        start = getattr(self._reader, 'start_timestamp', 0)
        # converted与逐帧使用同一浮点换算；exact按文件头本身的毫秒精度取得，避免日期参照带浮点尾数。
        converted = convert_time(start, 's').time_ns if start else None
        exact = round(start * 1000) * 10**6 if start else None
        spec = self.spec
        if spec.start_ns is not None:
            calendar = spec.start_ns - (0 if converted is None else converted)
            self.anchor_ns = spec.start_ns
        else:
            calendar = 0
            self.anchor_ns = exact
        if spec.timezone_offset_minutes is not None and self.anchor_ns is None:
            raise CANTextError(spec.path, None, 'The BLF file header has no valid date, so it cannot be read as absolute; write start for the file in its paths item to give the start time')
        self.anchor_has_fraction = self.anchor_ns is not None and self.anchor_ns % 10**9 != 0
        # 分析平移：absolute=offset+start平移-时区；relative沿用offset。
        shift = spec.offset_ns
        if spec.timezone_offset_minutes is not None:
            shift += calendar - spec.timezone_offset_minutes * 60 * 10**9
        self.time_shift_ns = require_int64_ns(shift)
        # 导出差值在文件内固定：有start时为start平移；有文件头时把浮点换算的起点校正到毫秒精确值，
        # 首帧行时间因此为0；没有日期时加逐文件偏移把分卷接起来。
        if spec.start_ns is not None:
            self._export_delta = calendar
        elif exact is not None:
            self._export_delta = exact - converted
        else:
            self._export_delta = spec.file_offset_ns

    def _boundary_error(self, sequence: int, mapped: int) -> CANTextError:
        """组织投影路径上的时间回退错误。参数: sequence为本文件内的原序号；mapped为当前记录的分析纳秒。返回: CANTextError。异常: 无。

        本文件首个检查时刻早于上一文件结尾时按分卷交界说明，否则沿用原记录回退文字。
        """
        if self.first_order_ns is None:
            return CANTextError(self.spec.path, None, boundary_message(Decimal(f'{self.last_order_ns}e-9'),
                Decimal(f'{mapped}e-9'), relative=False, name=self.spec.path.name, current_anchor=self.anchor_ns,
                first_anchor=self.anchor_ns, current_fraction=self.anchor_has_fraction))
        return CANTextError(self.spec.path, None, f'Time goes backwards at record {sequence}')

    @property
    def closed(self):
        """返回本层所有文件和费用是否已释放。"""
        return self._closed

    def _mapped(self, seconds: float) -> int:
        """把安全范围内的原始秒精确换算成分析纳秒。

        参数:
            seconds (float): 已确认在安全开区间内的有限原始秒。
        返回: int，精确舍入后加分析平移的纳秒，必在int64范围内。
        异常: 无；越界或非有限的帧不进入本函数。
        """
        return self._convert_float(seconds)[0]+self.time_shift_ns

    @property
    def first_ns(self):
        """返回已读帧的最早分析纳秒，读取时才精确换算。参数: 无。返回: int或None。异常: 无。"""
        if self._lo_f is None:
            return None
        if self._lo_cache is None or self._lo_cache[0] is not self._lo_f:
            self._lo_cache=(self._lo_f,self._mapped(self._lo_f))
        return self._lo_cache[1]

    @property
    def last_ns(self):
        """返回已读帧的最晚分析纳秒，读取时才精确换算。参数: 无。返回: int或None。异常: 无。"""
        if self._hi_f is None:
            return None
        if self._hi_cache is None or self._hi_cache[0] is not self._hi_f:
            self._hi_cache=(self._hi_f,self._mapped(self._hi_f))
        return self._hi_cache[1]

    @property
    def last_order_ns(self):
        """返回最近一次顺序检查帧的分析纳秒（含前文件延续值）。参数: 无。返回: int或None。异常: 无。"""
        if self._order_dirty:
            self._last_order_exact=self._mapped(self._order_f)
            self._order_dirty=False
        return self._last_order_exact

    def __iter__(self):
        """返回同次迭代器，不重复打开文件。"""
        return self

    def __next__(self):
        """读取下一实际帧，先按ID选择再转换；失败保原异常并清理。"""
        if self._closed: raise StopIteration
        try:
            while True:
                if self._check_cancel is not None: self._check_cancel()
                if self._blocks_unchecked:
                    # 第一次取帧：打开之后库迭代器或“原生消息类型”被换掉时（替身读取的测试会这样做），帧不再来自文件本身，
                    # 或每一帧都要走完整字段检查。这时还没读过任何一块，退回逐帧读法，并退还整块扫描的预算。
                    self._blocks_unchecked = False
                    if self._iterator is not self._block_iterator or self._native_message_type is not self._block_message_type:
                        self._blocks = None
                        _release_owned_ram(self, _BLOCK_COST, '_fixed_cost')
                if self._blocks is not None:
                    # 整块扫描：拿到的已是挑中的帧，它之前跳过的帧已按同样的规则计入。
                    message, sequence = self._next_selected()
                    self.count = sequence + 1
                else:
                    message = next(self._iterator)
                    sequence = self.count
                    self.count += 1
                if self._frame_only:
                    return message
                serial_id=message.arbitration_id if self._binary_time else None
                fallback_frame=None
                if self._binary_time and type(message) is not self._native_message_type:
                    # 非原生替身保持旧完整字段检查，不能用投影绕过属性或结构错误。
                    fallback_frame=_frame(message)
                    from ..legacy.batch_validation import _item_base_size
                    _item_base_size(fallback_frame,sequence)
                    self.full_check_count += 1
                if self._projection_only:
                    selected=self._blocks is not None or (self._channel is None or message.channel==self._channel) and (serial_id if self._binary_time else message.arbitration_id) in self._emit_frame_ids
                    # 纯消息公式不读取时间；保留原消息供同次DBC解码，不制造零秒或原帧导出能力。
                    if self._time_scope=='none':
                        if not selected:
                            continue
                        return _UntimedBLFRecord(message,self.spec.path,sequence)
                    if self._time_scope=='selected' and not selected:
                        continue
                    seconds=message.timestamp
                    if not selected and type(seconds) is float and self._safe_lo<seconds<self._safe_hi:
                        # 非目标帧且换算不会越界：只用原始秒更新首末和顺序，结果与逐帧精确换算相同。
                        if self._lo_f is None or seconds<self._lo_f:
                            self._lo_f=seconds
                        if self._hi_f is None or seconds>self._hi_f:
                            self._hi_f=seconds
                        if self._time_check_all:
                            if self._order_f is not None and seconds>=self._order_f:
                                # 原始秒不降，换算后也不降，不会回退；比较点改为本帧。
                                self._order_f,self._order_dirty=seconds,True
                            else:
                                # 本文件首次检查或原始秒回退：按精确纳秒判断，舍入成同一纳秒时不算回退。
                                mapped=self._mapped(seconds)
                                previous=self.last_order_ns
                                if previous is not None and mapped<previous:
                                    raise self._boundary_error(sequence,mapped)
                                if self.first_order_ns is None:
                                    self.first_order_ns=mapped
                                self._order_f,self._last_order_exact,self._order_dirty=seconds,mapped,False
                        continue
                    # 目标帧及安全范围外的帧沿原逐帧精确换算，越界、非有限和类型错误按原样报出。
                    raw_ns,quantized=self._convert_float(seconds)
                    mapped=checked_add_ns(raw_ns,self.time_shift_ns)
                    # 走到这里时seconds已是有限float且换算成功，可以并入浮点首末。
                    # 首末时间换成纳秒时要的正是这里刚算出的mapped（同一个秒数、同样的换算加平移），直接记进缓存，读取时不再换算一遍。
                    if self._lo_f is None or seconds<self._lo_f:
                        self._lo_f=seconds
                        self._lo_cache=(seconds,mapped)
                    if self._hi_f is None or seconds>self._hi_f:
                        self._hi_f=seconds
                        self._hi_cache=(seconds,mapped)
                    if self._time_check_all or selected:
                        # 比较点还是原始秒（上一帧是跳过的帧）且不晚于本帧时，换算后也不会晚于本帧，不必把它换成纳秒再比；
                        # 其余情况（含本文件第一帧、原始秒回退）照旧用精确纳秒比较。
                        if not (self._order_dirty and self._order_f<=seconds):
                            previous=self.last_order_ns
                            if previous is not None and mapped<previous:
                                raise self._boundary_error(sequence,mapped)
                        if self.first_order_ns is None:
                            self.first_order_ns=mapped
                        self._order_f,self._last_order_exact,self._order_dirty=seconds,mapped,False
                    if not selected:
                        continue
                if self._selected_ids is not None and message.arbitration_id not in self._selected_ids:
                    continue
                frame = fallback_frame if fallback_frame is not None else _frame(message)
                if not self._projection_only:
                    if self._binary_time:
                        raw_ns,quantized=self._convert_float(frame.timestamp)
                    else:
                        timestamp = convert_time(frame.timestamp,'s')
                        raw_ns,quantized=timestamp.time_ns,timestamp.quantized
                    mapped=checked_add_ns(raw_ns,self.time_shift_ns)
                # BLF远程帧已由读取库给出请求长度；保留明确的0，不能当作ASC省略DLC。
                remote_dlc = frame.dlc if frame.is_remote_frame else None
                # 导出时钟：有日期时为记录时钟（读取库秒数加日历平移），否则加逐文件偏移；只在保留原帧时提供。
                if not self._retain_source_time:
                    return RawCANRecord(frame,mapped,self.spec.path,None,sequence,None,'blf-v1',remote_dlc,quantized)
                return RawCANRecord(frame,mapped,self.spec.path,None,sequence,None,'blf-v1',remote_dlc,
                    quantized,checked_add_ns(raw_ns,self._export_delta),self.anchor_ns)
        except StopIteration:
            self.close()
            raise
        except BaseException as error:
            _cleanup_owner(self,error,'blf_read_cleanup_owner','mixed-source BLF reading')
            raise

    def close(self):
        """关闭本次库迭代器和文件再释放费用；失败保留owner以便重试。"""
        if self._closed: return
        if self._iterator is not None:
            self._iterator.close()
            self._iterator = None
        if self._reader is not None:
            self._reader.stop()
            self._reader = None
        if self._file is not None:
            _close_file_handle(self._file)
            self._file = None
        if self._fixed_cost: _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed = True


@dataclass(frozen=True)
class _UntimedBLFRecord:
    """内部按需消息：保存真实输入身份与载荷，明确没有采集分析时间，禁止原帧导出。

    参数: 本次python-can消息、路径、原序号。返回: 有限内部记录。异常: 工厂以真实解析输入构造。
    生命周期仅覆盖同次解码和有界传输；不作为公开RawCANRecord或时间线样本。
    """
    frame: object
    path: Path
    sequence: int
    time_ns: None = None
    raw_time: None = None
    line_number: None = None
