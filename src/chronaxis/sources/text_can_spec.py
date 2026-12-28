"""冻结ASC/BLF/MF4连续来源或原始CSV到DBC信号的声明，不在构造时读取文件。

每个输入保留A/B已校验的解析配置，文件严格按声明顺序接续，不排序或猜测换日。
时间在各解析器中已变为纳秒；本层不再施加偏移。通用时基由调用方显式提供。
混合及纯BLF复用python-can格式读取；纯BLF声明由公共游标转换并显式保留原解码政策。
"""

from dataclasses import dataclass, field
from pathlib import Path
from ..core.models import TimebaseSpec
from ..core.validation import require_identifier
from .asc import ASCSpec
from .raw_csv import CANCSVSpec
from .blf import BLFSpec
from .mdf_spec import MDFSpec


@dataclass(frozen=True)
class CANTextSpec:
    """同一来源的显式连续输入、单通道/DBC和已声明的共同时间基准。"""

    name: str  # 来源安全名称，不是DBC消息名。
    inputs: tuple[ASCSpec | CANCSVSpec | BLFSpec | MDFSpec, ...]  # ASC/BLF/MF4可混合；CSV需统一布局。
    # 单次只读加载的DBC，不在构造时核存在性。None表示来源没有DBC（FRAME-CONVERT-01）：只能导出、转换原帧，
    # 不解码任何信号；此时channel也为None。
    dbc_path: Path | None
    channel: int | None  # 0基目标信号通道；其他通道原帧仍向导出层交付。没有DBC时为None。
    timebase: TimebaseSpec  # 相同ID本身不证明物理同步。

    decode_policy: str = 'legacy'  # 旧文本失败停止；新strict/partial解码失败置无效继续。
    input_check: str = 'auto'  # full检查全部帧时间顺序；auto按实际消费者选择。
    # 读取声明里的接法（VOLUME-JOIN-01）：unset为配置没写（运行开始时按merge_by_time处理），concatenate对应strict_validation，
    # time_order对应merge_by_time，move_to_follow为后一个文件平移接在前一个后面；运行开始后为执行用的接法（只有concatenate、time_order）。
    file_merge: str = 'concatenate'
    file_merge_notes: tuple = field(default=(), compare=False)  # 对齐、平移的说明与警告，运行开始时写入，进入运行清单。
    file_merge_choice: str = field(default='', compare=False)  # 显示给用户的取值，运行开始时写入；空为按file_merge换算。

    def __post_init__(self):
        """核声明与支持范围。参数: 无。返回: None。异常: 名称/类型/文件集合或时基不合法。
        """
        # ASC/BLF/MF4自描述帧可连续；CSV需要专门布局，不能混入这组自动识别文件。
        from ..legacy.decode_policy import validate_decode_policy
        validate_decode_policy(self.decode_policy)
        if type(self.input_check) is not str or self.input_check not in ('auto','full'):
            raise ValueError('Text CAN input_check must be auto or full')
        if type(self.file_merge) is not str or self.file_merge not in ('unset', 'concatenate', 'time_order', 'move_to_follow'):
            raise ValueError('file_merge must be unset, concatenate, time_order or move_to_follow (values inside the program)')
        if self.file_merge_choice not in ('', 'strict_validation', 'merge_by_time', 'move_to_follow'):
            raise ValueError('file_merge_choice must be strict_validation, merge_by_time or move_to_follow')
        if type(self.file_merge_notes) is not tuple or any(type(item) is not str for item in self.file_merge_notes):
            raise TypeError('file_merge_notes must be a tuple of strings')
        require_identifier(self.name,'text_can.name')
        if (type(self.inputs) is not tuple or not 1 <= len(self.inputs) <= 4096
                or any(type(item) not in (ASCSpec,CANCSVSpec,BLFSpec,MDFSpec) for item in self.inputs)
                or any(type(item) is CANCSVSpec for item in self.inputs)
                and any(type(item) is not CANCSVSpec for item in self.inputs)):
            raise ValueError('CAN needs 1 to 4096 ASC/BLF/MF4 files or CSV files with the same layout')
        if (self.dbc_path is not None and not isinstance(self.dbc_path,Path)) or not isinstance(self.timebase,TimebaseSpec):
            raise TypeError('Text CAN needs a DBC Path (or None) and a TimebaseSpec')
        # 有DBC就必须有通道：通道说明DBC对应日志里的哪一路。没有DBC时通道可以单独给出，
        # 表示来源只用位段信号（BIT-SIGNAL-01），按这个通道取位；两者都没有时只导出、转换原帧。
        if self.dbc_path is not None and self.channel is None:
            raise ValueError('A text CAN source with a DBC needs its channel')
        if self.channel is not None and (type(self.channel) is not int or self.channel < 0):
            raise ValueError('The text CAN channel must be a non-negative int')

    @property
    def source_type(self):
        """区分原始来源。返回can_asc、can_mdf、asc_or_blf（有BLF，或几种混放）或raw_can_csv，不发生I/O。
        """
        kinds = {type(item) for item in self.inputs}
        if len(kinds) > 1:
            return 'asc_or_blf'
        return {ASCSpec: 'can_asc', BLFSpec: 'asc_or_blf', MDFSpec: 'can_mdf', CANCSVSpec: 'raw_can_csv'}[kinds.pop()]

    @property
    def offset_ns(self):
        """说明本层不再移动解析后时间。参数: 无。返回: 0。异常: 无。
        """
        return 0
