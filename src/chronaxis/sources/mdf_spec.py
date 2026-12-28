"""MDF文件来源的声明（MF4-01）。

职责: 只放配置检查与工作进程都要用的声明类，不读文件。
约束: 不导入numpy：快速通道的工作进程会经text_can_spec导入本模块，不能因此多加载一个库。
"""
from dataclasses import dataclass
import json
from pathlib import Path

from ..core.models import TimebaseSpec
from ..core.types import TimeType
from ..core.validation import require_identifier
from ..timebase.conversion import require_int64_ns

_PREFIX = '{"channel":'  # 写明了组、或按文字表取值的通道，信号定义里的field是这样开头的JSON；其余直接是通道名。


@dataclass(frozen=True)
class MDFSpec:
    """单个MDF 4总线记录的声明；构造时不读文件。"""
    path: Path  # 文件。
    offset_ns: int = 0  # 分析平移（来源与逐文件偏移之和）。
    absolute: bool = False  # True为按绝对时间读。
    timezone_offset_minutes: 'int | None' = None  # 配置写的时区；没写为None。
    file_offset_ns: int = 0  # offset_ns中逐文件的部分；没有日期的文件导出时用它接续。
    start_ns: 'int | None' = None  # 显式记录开始时刻（不带时区的当地时间纳秒），替代文件头日期。

    def __post_init__(self) -> None:
        """核对类型与范围。参数: 无。返回: None。异常: TypeError、ValueError。"""
        if not isinstance(self.path, Path):
            raise TypeError('MDFSpec needs a Path')
        for value in (self.offset_ns, self.file_offset_ns) + (() if self.start_ns is None else (self.start_ns,)):
            if type(value) is not int:
                raise TypeError('The MDF offset and start time must be integer nanoseconds')
            require_int64_ns(value)
        zone = self.timezone_offset_minutes
        if type(self.absolute) is not bool or zone is not None and (type(zone) is not int or not -1439 <= zone <= 1439):
            raise ValueError('The MDF time zone offset must be whole minutes from -1439 to 1439')


@dataclass(frozen=True, slots=True)
class MDFField:
    """要取哪个通道。channel为通道名；group为组名，或inspect列出的组号（从1起），没写为None；state为True时取状态文字的码（见ValueRule.codes），否则取数值。"""
    channel: str  # 通道名，区分大小写。
    group: 'str | int | None' = None  # 组名，或inspect列出的组号（从1起）；没写为None。
    state: bool = False  # True时取状态文字的码（见ValueRule.codes），否则取数值。

    @property
    def key(self) -> str:
        """信号定义里field的写法。参数: 无。返回: str。异常: 无。"""
        if self.group is None and not self.state:
            return self.channel
        return json.dumps(dict(channel=self.channel, group=self.group, state=self.state), ensure_ascii=False, separators=(',', ':'))

    @classmethod
    def from_key(cls, key: str) -> 'MDFField':
        """由key还原。参数: key (str): 见key。返回: MDFField。异常: 无。"""
        return cls(**json.loads(key)) if key.startswith(_PREFIX) else cls(key)

    def __str__(self) -> str:
        """报错里的叫法。参数: 无。返回: str。异常: 无。"""
        return self.channel if self.group is None else f'{self.channel} in group {self.group}'


@dataclass(frozen=True)
class MDFSignalSpec:
    """测量信号来源的声明；构造时不读文件。name为来源名；inputs为各文件的MDFSpec，时间规则与报文来源相同；timebase为时间基准。"""
    name: str  # 来源名。
    inputs: tuple  # 各文件的MDFSpec，时间规则与报文来源相同。
    timebase: TimebaseSpec  # 时间基准。

    def __post_init__(self) -> None:
        """核对类型。参数: 无。返回: None。异常: TypeError、ValueError。"""
        require_identifier(self.name, 'mdf.name')
        if type(self.inputs) is not tuple or not self.inputs or any(type(item) is not MDFSpec for item in self.inputs):
            raise TypeError('A measurement source needs a tuple of MDFSpec')
        if len({item.path for item in self.inputs}) != len(self.inputs):
            raise ValueError('A measurement source cannot list the same file twice')
        if not isinstance(self.timebase, TimebaseSpec) or any(item.absolute != (self.timebase.time_type is TimeType.ABSOLUTE) for item in self.inputs):
            raise TypeError('A measurement source needs a TimebaseSpec that agrees with its files')

    @property
    def paths(self) -> tuple:
        """各文件的路径。参数: 无。返回: Path元组。异常: 无。"""
        return tuple(item.path for item in self.inputs)

    @property
    def offset_ns(self) -> int:
        """来源整体的平移，不含逐文件的部分。参数: 无。返回: int。异常: 无。"""
        return self.inputs[0].offset_ns - self.inputs[0].file_offset_ns
