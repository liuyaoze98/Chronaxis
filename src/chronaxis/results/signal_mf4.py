"""分析里选定的信号写成MF4（MF4-01/D2），与signal_csv平级，选信号、范围与重采样的规则相同。

输入: 执行过程交来的样本（逐个的push，或一整段的push_columns），与信号CSV用同一个网格。
输出: 导出目录里的signals.mf4与完成清单。每个信号各成一组，有自己的时间轴，组名就是信号的别名；没有数据的信号不写。
取值: 存物理值——浮点、64位整数照原类型，bool存0和1，enum存编码并带对照表；无效的样本标为无效，重采样缺值的点也标为无效。
时间: 整数纳秒。时间通道的0就是分析时间的0，与signal_csv、事件表里的时间一致；分析时间从1970年算起时（绝对时间的计划，以及没有写offset的BLF、
    MF4来源），从导出范围的起点算起——否则文件头的日期会是1970年。
    文件头的开始时刻是这个0对应的日期时间，取自第一个记有日期的来源；都没有日期时不写。
"""
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import numpy as np

from ..core.types import SignalDType as D, TimeType
from ..sources.frame_kinds import frame_kind
from ..sources.mdf import file_clock
from ..sources.mdf3_blocks import open_mdf
from .budget import ResourceBudget, _close_file_handle, _release_owned_ram, _reserve_owned_ram
from .mf4_writer import FLOAT, SIGNED, UNSIGNED, MF4Field, MF4Output
from .signal_exports import SignalCSVWriter

FILE_NAME = 'signals.mf4'  # 导出目录里的文件名。
_EPOCH_NS = 10 * 365 * 86400 * 10 ** 9  # 分析时间0的日期早于1980年：分析时间是从1970年算起的。
_ROWS = 256  # 逐个交来的样本攒够这么多条再写。
_TIME = MF4Field('time', 8, unit='s', master=True)
_PLAIN = {D.FLOAT64: (8, FLOAT), D.INT64: (8, SIGNED), D.UINT64: (8, UNSIGNED), D.BOOL: (1, UNSIGNED)}


@dataclass(frozen=True, slots=True)
class SignalClock:
    """分析时间与日期的关系。date_ns为分析时间0对应的日期时间（纳秒），None表示没有日期；zone见MF4Output.finish；
    absolute为True表示分析时间从1970年算起，时间通道改从导出范围的起点算起。"""
    date_ns: 'int | None' = None  # 分析时间0对应的日期时间（纳秒）；None表示没有日期。
    zone: 'tuple | None' = None  # 时区，见MF4Output.finish；None表示不知道。
    absolute: bool = False  # True表示分析时间从1970年算起。


def signal_clock(plan: 'AnalysisPlan', names: tuple) -> SignalClock:
    """从计划与输入文件得到分析时间对应的日期。

    参数: plan (AnalysisPlan): 已定下各文件时间偏移的计划；names (tuple): 要导出的信号所在的来源名。
    返回: SignalClock；取第一个记有日期的来源。异常: 读取或格式错误原样传出。副作用: CAN与MDF来源的每个文件只读到第一条记录为止，找到日期就停。
    """
    from ..can_convert_ranges import _clock
    from ..execution.time_cuts import records_source_clock, source_file_specs
    absolute = plan.dataset.timebase.time_type is TimeType.ABSOLUTE
    for source in plan.sources:
        if source.name not in names:
            continue
        specs = source_file_specs(source)
        if not specs:
            if source.config.timebase.time_type is TimeType.ABSOLUTE:
                clock = records_source_clock(source)
                fixed = None if clock.zone is None else clock.zone.utcoffset(None)
                return _from_utc(-clock.offset_ns, None if fixed is None else fixed // timedelta(minutes=1), absolute)
            continue
        for spec in specs:
            clock = _clock(spec, source)
            if clock.shift_ns is None or clock.form != 'datetime':
                continue
            if clock.kind == 'csv':
                return _from_utc(-clock.shift_ns, clock.zone, absolute)
            return SignalClock(-clock.shift_ns, _local_zone(spec), absolute or -clock.shift_ns < _EPOCH_NS)
    return SignalClock(0, (), True) if absolute else SignalClock()


def _local_zone(spec: object) -> 'tuple | None':
    """文件里记的当地时刻与UTC的差。参数: spec (object): 输入文件的读取声明。返回: 见MF4Output.finish的zone；ASC、BLF只有配置写了时区才知道，MDF文件头可能自己写着。异常: 读取错误。"""
    minutes = getattr(spec, 'timezone_offset_minutes', None)
    if frame_kind(spec) == 'mdf':
        with open_mdf(spec.path, ResourceBudget()) as file:
            minutes = file_clock(file, spec).zone_minutes
            if minutes is None and not file.local_time and spec.start_ns is None:
                return ()
    return None if minutes is None else (minutes,)


def _from_utc(date_ns: int, minutes: 'int | None', absolute: bool) -> SignalClock:
    """参数: date_ns (int): 分析时间0对应的UTC时刻；minutes (int | None): 时区分钟数，None表示不知道；absolute (bool): 见SignalClock。返回: SignalClock。异常: 无。"""
    return SignalClock(date_ns, (), absolute) if minutes is None else SignalClock(date_ns + minutes * 60 * 10 ** 9, (minutes,), absolute)


def signal_field(definition: 'SignalDefinition') -> tuple:
    """一个信号写成什么样的通道。

    参数: definition (SignalDefinition): 信号的绑定。返回: (MF4Field, 各标签的编码或None)；enum在程序里存标签的序号，写出时换成编码。异常: 无。
    """
    unit = {'unknown': '', '1': '-'}.get(definition.unit, definition.unit)  # “-”是测量文件里无量纲的写法，读回来就是1。
    if definition.dtype in (D.ENUM, D.BOOL):
        unit = ''
    if definition.dtype is not D.ENUM:
        width, kind = _PLAIN[definition.dtype]
        return MF4Field(definition.name, width, kind, unit), None
    # 几个编码同一个标签时，程序里已分不出是哪一个，写第一个；编码不全是整数时用标签的序号。
    first = {}
    for code, label in definition.choices:
        first.setdefault(label, code)
    codes = list(first.values())
    if not all(type(code) is int and -2 ** 53 <= code <= 2 ** 53 for code in codes):
        codes = list(range(len(first)))
    signed = min(codes) < 0
    width = next(size for size in (1, 2, 4, 8) if (max(codes) < 1 << 8 * size - 1 and min(codes) >= -(1 << 8 * size - 1) if signed else max(codes) < 1 << 8 * size))
    return (MF4Field(definition.name, width, SIGNED if signed else UNSIGNED, unit, labels=dict(zip(codes, first))),
            np.array(codes, f'<{"i" if signed else "u"}{width}'))


class SignalMF4Writer(SignalCSVWriter):
    """写一份信号MF4。用法与SignalCSVWriter相同，另可用push_columns一次交一整段。"""

    export_type = 'signal_mf4'  # 写进清单的导出种类。

    def __init__(self, spec: 'SignalCSVExportSpec', interval: 'Interval', destination: Path, budget: 'ResourceBudget', *, clock: SignalClock, **options) -> None:
        """准备写一份信号MF4，参数的细节见SignalCSVWriter。

        参数: spec (SignalCSVExportSpec): 要写的信号与重采样；interval (Interval): 导出范围；destination (Path): 结果目录；
            budget (ResourceBudget): 资源预算；clock (SignalClock): 分析时间对应的日期；options (dict): SignalCSVWriter的其余选项。
        返回: None。异常: 见SignalCSVWriter；ValueError为开始时刻早于1970年。"""
        self._clock, self.output, self._file = clock, None, None
        self._zero = interval.start_ns if clock.absolute else min(0, interval.start_ns)
        self._groups, self._waiting, self._waiting_cost = {}, {}, 0
        if clock.date_ns is not None and clock.date_ns + self._zero - (clock.zone[0] * 60 * 10 ** 9 if clock.zone else 0) <= 0:
            raise ValueError('MF4 cannot store a start time before 1970; check the time settings of the first exported source')
        super().__init__(spec, interval, destination, budget, compact=True, **options)

    def _open(self) -> None:
        """建立文件，每个信号一组。参数: 无。返回: None。异常: 预算与写文件错误。"""
        by_name = {item.name: item for item in self.definitions}
        resampled = () if self.spec.resampling is None else self.spec.resampling.continuous
        self._file = (self.temporary / FILE_NAME).open('xb')
        # 组多时每组的缓冲小一些，合计不超过32 MiB左右。
        self.output = MF4Output(self._file, self._budget, block_bytes=max(1 << 14, min(1 << 17, (1 << 25) // len(self.spec.signals))))
        for name in self.spec.signals:
            field, codes = signal_field(by_name[name])
            if name in resampled:
                field, codes = MF4Field(name, 8, FLOAT, field.unit), None
            comment = by_name[name].source + (', resampled' if name in resampled else '')
            kind = np.dtype(f'<{ {UNSIGNED: "u", SIGNED: "i", FLOAT: "f"}[field.kind] }{field.width}')
            self._groups[name] = self.output.group(name, (_TIME, field), comment=comment, gaps=True), kind, codes

    def push_columns(self, name: str, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None:
        """写一个信号的一段原始采样，按时间排好；重采样的信号要用push。

        参数: name (str): 信号；times (np.ndarray): 分析时间；valid (np.ndarray): 是否有效；values (np.ndarray): 取值，enum为标签的序号。返回: None。异常: 取消、预算与写文件错误。
        """
        if self._check_cancel is not None:
            self._check_cancel()
        # 范围含起点；止于最后一条记录时（observed_end给出）也含恰在终点的更新，否则不含终点（SIGNAL-END-01）。
        first = np.searchsorted(times, self.interval.start_ns)
        last = np.searchsorted(times, self.interval.end_ns, 'right' if self._include_end else 'left')
        self._add(name, times[first:last], valid[first:last], values[first:last])
        self._count += int(last - first)
        self._invalid += int(last - first) - int(np.count_nonzero(valid[first:last]))

    def _add(self, name: str, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None:
        """把一段取值放进这个信号的组。

        参数: name (str): 信号名；times (np.ndarray): 各样本的分析时间（int64纳秒），都在导出范围内；valid (np.ndarray): 哪些有效；
            values (np.ndarray): 取值，无效处的内容不使用。
        返回: None。异常: 预算与写文件错误。"""
        if not len(times):
            return
        group, kind, codes = self._groups[name]
        missing = ~valid
        if missing.any():
            values = values.copy()
            values[missing] = 0
        else:
            missing = None
        cells = values if codes is None else codes[values]
        group.add([(times - self._zero).astype('<u8'), cells.astype(kind)], len(times), () if missing is None else ((1, missing),))

    def _wait(self, name: str, time_ns: int, value: object) -> None:
        """攒一个点，够一批再写。参数: name (str): 信号；time_ns (int): 分析时间；value (object): 取值，None为没有值。返回: None。异常: 预算与写文件错误。"""
        rows = self._waiting.get(name)
        if rows is None:
            _reserve_owned_ram(self, 128 * _ROWS, '_waiting_cost')
            rows = self._waiting[name] = []
        rows.append((time_ns, value))
        if len(rows) == _ROWS:
            self._release(name)

    def _release(self, name: str) -> None:
        """写出一个信号攒着的点。参数: name (str): 信号。返回: None。异常: 预算与写文件错误。"""
        rows, kind = self._waiting[name], self._groups[name][1]
        if self._groups[name][2] is not None:
            kind = np.dtype(np.int64)
        times, valid = np.array([row[0] for row in rows], np.int64), np.array([row[1] is not None for row in rows])
        self._add(name, times, valid, np.array([0 if row[1] is None else row[1] for row in rows], kind))
        rows.clear()

    def _write_sample(self, sample: 'RecordSample') -> None:
        """写一个原始采样。参数: sample (RecordSample): 样本。返回: None。异常: 预算与写文件错误。"""
        value = sample.value
        self._wait(sample.name, sample.time_ns, None if not value.valid else sample.enum_code if value.dtype is D.ENUM else value.value)

    def _write_rows(self, rows: 'Iterable') -> None:
        """写重采样得到的若干行。参数: rows (Iterable): GridRow。返回: None。异常: 预算、写文件与取消错误。"""
        for row in rows:
            self._wait(row.name, row.time_ns, row.value)
            self._grid_counts[row.status] += 1

    def _facts(self) -> dict:
        """写完MF4文件，给出清单里这种格式自己的内容。参数: 无。返回: dict。异常: 预算与写文件错误。"""
        for name in self._waiting:
            if self._waiting[name]:
                self._release(name)
        start = None if self._clock.date_ns is None else self._clock.date_ns + self._zero
        self.output.finish(start, self._clock.zone)
        written = {group.name for group in self.output.groups if group.count}
        _close_file_handle(self._file)
        self._file = self.output = None
        self.register_external(FILE_NAME)
        return {'time_zero_ns': self._zero, 'without_values': tuple(name for name in self.spec.signals if name not in written)}

    def close(self) -> None:
        """退还内存、关闭文件，可以重复调用。参数: 无。返回: None。异常: 关闭错误，句柄留着可再试。"""
        if self.output is not None:
            self.output.close()
            self.output = None
        if self._file is not None:
            _close_file_handle(self._file)
            self._file = None
        if self._waiting_cost:
            self._waiting = {}
            _release_owned_ram(self, self._waiting_cost, '_waiting_cost')
        super().close()
