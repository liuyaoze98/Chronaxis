"""为普通分析与高性能积分器共用既有python-can BLFReader；不重新实现BLF格式解析。

只保留当前报文，DBC由混合来源共用一次。账本计入本层对象；第三方解压器内部
分配与原BLF路径一样不代表硬RSS上限。不扫描文件、不补日期、不改原帧字段。
BLF没有公开规范：文件头起点是不带时区的日期时间（Windows SYSTEMTIME，到毫秒），对象时间为
相对它的偏移。python-can按UTC数值换算文件头，得到的秒数即“记录时钟”；声明时区后，absolute
分析时间为记录时钟减时区。文件头无效时读取库返回0，视为没有日期。
"""
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from ..legacy.worker import _frame
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..timebase.conversion import convert_time, checked_add_ns, require_int64_ns
from .file_boundaries import boundary_message
from .raw_can import RawCANRecord, CANTextError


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
            raise ValueError('BLFSpec需要.blf文件Path')
        for value in (self.offset_ns, self.file_offset_ns) + (() if self.start_ns is None else (self.start_ns,)):
            if type(value) is not int:
                raise TypeError('BLF偏移与开始时刻需要整数纳秒')
            require_int64_ns(value)
        zone = self.timezone_offset_minutes
        if zone is not None and (type(zone) is not int or not -1439 <= zone <= 1439):
            raise ValueError('BLF时区偏移需-1439到1439整数分钟')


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
            raise TypeError('BLFRead需要BLFSpec')
        self.spec, self._budget, self._check_cancel = spec, budget, check_cancel
        self._retain_source_time = retain_source_time
        if type(frame_only) is not bool or type(binary_time) is not bool:
            raise TypeError('BLF内部帧投影与时间转换选项需要bool')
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
            raise ValueError('按需BLF时间范围必须配合明确的目标帧投影')
        self.first_ns=self.last_ns=self.first_order_ns=None
        self.last_order_ns=previous_order_ns
        if self._projection_only or binary_time:
            # 复用已有批读取的精确二进制秒转换，避免对无关帧建立完整模型。
            from ..execution.can_batch_reader import _float_seconds_ns
            self._convert_float=_float_seconds_ns
        self._file = self._reader = self._iterator = None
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
        except BaseException as error:
            _cleanup_owner(self,error,'blf_read_cleanup_owner','混合来源BLF构造')
            raise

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
            raise CANTextError(spec.path, None, 'BLF文件头没有有效日期，不能按absolute读取；可在paths项为该文件写start给出开始时刻')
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
        return CANTextError(self.spec.path, None, f'原记录{sequence}时间回退')

    @property
    def closed(self):
        """返回本层所有文件和费用是否已释放。"""
        return self._closed

    def __iter__(self):
        """返回同次迭代器，不重复打开文件。"""
        return self

    def __next__(self):
        """读取下一实际帧，先按ID选择再转换；失败保原异常并清理。"""
        if self._closed: raise StopIteration
        try:
            while True:
                if self._check_cancel is not None: self._check_cancel()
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
                    selected=(self._channel is None or message.channel==self._channel) and (serial_id if self._binary_time else message.arbitration_id) in self._emit_frame_ids
                    # 纯消息公式不读取时间；保留原消息供同次DBC解码，不制造零秒或原帧导出能力。
                    if self._time_scope=='none':
                        if not selected:
                            continue
                        return _UntimedBLFRecord(message,self.spec.path,sequence)
                    if self._time_scope=='selected' and not selected:
                        continue
                    raw_ns,quantized=self._convert_float(message.timestamp)
                    mapped=checked_add_ns(raw_ns,self.time_shift_ns)
                    self.first_ns=mapped if self.first_ns is None else min(self.first_ns,mapped)
                    self.last_ns=mapped if self.last_ns is None else max(self.last_ns,mapped)
                    if self._time_check_all or selected:
                        if self.last_order_ns is not None and mapped<self.last_order_ns:
                            raise self._boundary_error(sequence,mapped)
                        if self.first_order_ns is None:
                            self.first_order_ns=mapped
                        self.last_order_ns=mapped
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
            _cleanup_owner(self,error,'blf_read_cleanup_owner','混合来源BLF读取')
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
            self._file.close()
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
