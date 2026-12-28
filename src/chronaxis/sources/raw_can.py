"""保存原始CAN记录及位置；文本用物理行，BLF用记录序号。

文本解析器输出RawCANRecord：整数纳秒供分析，LegacyRawFrame仅复用已有报文
字段模型供后续DBC和写出接口使用。其float秒是兼容表示，不替代精确时间。
本模块不打开文件、不加载DBC、不生成信号，CAN身份不会进入通用时序核心。
"""

from dataclasses import dataclass
from pathlib import Path

from ..legacy.records import LegacyRawFrame
from ..timebase.conversion import require_int64_ns


class CANTextError(ValueError):
    """表示具体文本文件某物理行不能解释为所选版本的报文。"""

    def __init__(self, path, line_number, reason):
        """保留可程序读取的位置。参数: path路径、line_number物理行、reason原因。

        返回: 定位异常。异常: 无；不包含整行私人载荷或隐式记录日志。
        """
        # 消息包含定位和失败原因，消费者无需从整段输入猜测出错记录。
        self.path, self.line_number, self.reason = Path(path), line_number, reason
        position = str(line_number) if line_number is not None else 'binary record'
        super().__init__(f'{self.path}:{position}: {reason}')


@dataclass(frozen=True)
class RawCANRecord:
    """保存一次真实输入；文本直接转纳秒，BLF沿用读取库的浮点秒转换。"""

    frame: LegacyRawFrame  # 原帧公开字段，通道统一从0开始。
    time_ns: int  # 按明确参考原点解释后的精确int64纳秒。
    path: Path  # 实际读取文件，不声明为绝对路径或内容指纹。
    line_number: int | None  # 文本物理行；二进制BLF没有行号，使用sequence定位。
    sequence: int  # 同次读取从0开始，允许同时间不同载荷。
    raw_time: str | None  # 仅原文诊断请求保留；普通计算为None。
    parser_version: str  # 固定格式版本，不在半途自动切换。
    dlc_code: int | None  # 真正DLC编码；错误帧及未声明长度的远程帧没有该值。
    time_quantized: bool = False  # 文本比纳秒更细时的实际舍入事实。
    # 导出时钟：有日期时为不带时区的记录时钟（当地日期时间纳秒），没有日期时为行时间加逐文件偏移；
    # 只在保留原帧时提供，手工旧构造省略时与time_ns相同。
    source_time_ns: int | None = None
    # 有日期时该记录所属的日期参照（ASC的date/触发块日期、BLF文件头或逐文件start）；None表示没有日期。
    clock_anchor_ns: int | None = None

    def __post_init__(self):
        """检查定位和快照。参数: 无。返回: None。异常: 类型、时间或位置错误。
        """
        # 类型保持明确，不能用bool充当序号，也不把扩展帧标志从ID猜出。
        if type(self.frame) is not LegacyRawFrame or not isinstance(self.path, Path):
            raise TypeError('A text CAN record needs a frame snapshot and a Path')
        require_int64_ns(self.time_ns)
        if self.source_time_ns is not None:
            require_int64_ns(self.source_time_ns)
        # 日期参照只与导出时钟一起出现，避免没有记录时钟却声称带日期。
        if self.clock_anchor_ns is not None:
            if self.source_time_ns is None:
                raise ValueError('A date reference needs the export clock too')
            require_int64_ns(self.clock_anchor_ns)
        if ((self.line_number is None and self.parser_version not in ('blf-v1', 'mdf4-v1'))
                or self.line_number is not None and (type(self.line_number) is not int or self.line_number < 1)
                or type(self.sequence) is not int or self.sequence < 0):
            raise ValueError('A text CAN location needs a positive line and a non-negative record number')
        if (self.raw_time is not None and (type(self.raw_time) is not str or not self.raw_time)
                or type(self.parser_version) is not str or not self.parser_version
                or type(self.time_quantized) is not bool):
            raise ValueError('A text CAN record needs the time text, a version and a quantization flag')
        if self.dlc_code is not None and (type(self.dlc_code) is not int or not 0 <= self.dlc_code <= 15):
            raise ValueError('The DLC code must be 0 to 15 or None')


def _raw_record_from_validated_fields(frame, time_ns, path, line_number, sequence, raw_time, parser_version,
                                      dlc_code, time_quantized=False, source_time_ns=None, clock_anchor_ns: int | None = None):
    """供已核验字段的文本读取器构造记录，不重复__post_init__检查。

    参数: 与RawCANRecord字段相同；调用方须已证明frame为LegacyRawFrame、时间在int64内、
        行号/序号/DLC编码合法；clock_anchor_ns为日期参照，只随导出时钟提供，None表示没有日期。返回: 冻结RawCANRecord。异常: 仅分配错误。
    日期参照缺省时不写实例字段，沿用类默认None，不为不导出的普通读取增加逐条开销。
    """
    record = object.__new__(RawCANRecord)
    setter = object.__setattr__
    setter(record, 'frame', frame)
    setter(record, 'time_ns', time_ns)
    setter(record, 'path', path)
    setter(record, 'line_number', line_number)
    setter(record, 'sequence', sequence)
    setter(record, 'raw_time', raw_time)
    setter(record, 'parser_version', parser_version)
    setter(record, 'dlc_code', dlc_code)
    setter(record, 'time_quantized', time_quantized)
    setter(record, 'source_time_ns', source_time_ns)
    if clock_anchor_ns is not None:
        setter(record, 'clock_anchor_ns', clock_anchor_ns)
    return record
