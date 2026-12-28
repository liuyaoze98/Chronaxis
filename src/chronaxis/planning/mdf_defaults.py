"""从测量文件的通道描述补全信号声明（MF4-01/C2），不读取测量数据。

职责: 解析signal_mdf信号的field写法；没写的类型、单位、状态文字表从第一个文件的通道描述里取；同一次编译里每个文件只打开一次。
输入: 信号配置与MDFSignalSpec。输出: 补全后的信号配置与信号定义用的field文字。
约束: 类型、单位、文字表都写明时不打开文件。取到的单位只作输入单位，换算仍由用户写的unit决定；不自动判定无效码。
"""
from ..core.types import SignalDType
from ..results.budget import ResourceBudget
from ..sources.mdf3_blocks import open_mdf
from ..sources.mdf_rules import ValueRule, plain_dtype
from ..sources.mdf_signal import ChannelIndex, FoundChannel
from ..sources.mdf_spec import MDFField, MDFSignalSpec
from .checks import PlanValidationError, object_at, text_at

_NUMBERS = (SignalDType.INT64.value, SignalDType.UINT64.value, SignalDType.FLOAT64.value)


def mdf_field(value: object, path: str) -> MDFField:
    """解析field：通道名，或{group: 组名或组号, channel: 通道名}。参数: value (object): 配置原值；path (str): 报错位置。返回: MDFField。异常: PlanValidationError。"""
    if type(value) is not dict:
        return MDFField(text_at(value, path))
    value = object_at(value, path, ('channel',), ('group',))
    group = value.get('group')
    if 'group' in value and (type(group) is not int or group < 1):
        group = text_at(group, path + '.group')
    return MDFField(text_at(value['channel'], path + '.channel'), group)


class MDFDefaults:
    """一次计划编译里打开的测量文件。状态: _open为路径→ChannelIndex；_failed为路径→第一次报错的位置。用完要close。"""

    def __init__(self) -> None:
        """参数: 无。返回: None。异常: 无；不打开文件。"""
        self._open, self._failed = {}, {}

    def close(self) -> None:
        """关闭打开的文件；可以重复调用。参数: 无。返回: None。异常: 关闭错误。"""
        while self._open:
            self._open.popitem()[1].file.close()

    def _find(self, config: MDFSignalSpec, field: MDFField, path: str) -> FoundChannel:
        """在来源的第一个文件里找通道。参数: config (MDFSignalSpec): 来源；field (MDFField): 通道；path (str): 信号的配置位置。返回: FoundChannel。异常: PlanValidationError。"""
        file = config.inputs[0].path
        if file in self._failed:
            raise PlanValidationError(path, f'the file could not be opened; first fix {self._failed[file]}', 'blocked_dependency')
        if file not in self._open:
            try:
                self._open[file] = ChannelIndex(open_mdf(file, ResourceBudget()))
            except (OSError, ValueError, RuntimeError) as error:
                self._failed[file] = path
                raise PlanValidationError(path, f'cannot read the channel descriptions of the measurement file: {error}') from error
        try:
            return self._open[file].find(field)
        except (ValueError, RuntimeError) as error:
            raise PlanValidationError(path + '.field', str(error)) from error

    def fill(self, raw: dict, config: MDFSignalSpec, field: MDFField, path: str, *, need_code: bool = False, need_text: bool = False) -> tuple:
        """补全一个信号。

        参数: raw (dict): 信号配置；config (MDFSignalSpec): 来源；field (MDFField): 通道；path (str): 信号的配置位置；
            need_code (bool): 表达式里用了它的原始码；need_text (bool): 条件里拿它与状态文字比较。
        返回: (补全后的配置, 信号定义用的field文字, 状态文字((值, 文字), ...))。
        异常: PlanValidationError为文件打不开、找不到通道、不支持的换算，或通道存的内容与声明不符。
        """
        result, choices = dict(raw), raw.get('choices')
        if 'dtype' not in result and type(choices) is list and choices and all(type(pair) is list and len(pair) == 2 for pair in choices):
            kinds = {type(pair[1]) for pair in choices}
            if len(kinds) == 1 and kinds <= {str, bool}:
                result['dtype'] = 'enum' if kinds == {str} else 'bool'
        labelled = result.get('dtype') == 'enum' and 'choices' not in result
        missing = [name for name in ('dtype', 'unit', 'input_unit') if name not in result]
        if not (missing or labelled or need_code or need_text):
            return result, field.key, ()
        found = self._find(config, field, path)
        rule, channel = found.rule, found.channel
        if rule.is_text and 'choices' not in result:
            raise PlanValidationError(path, f'channel {field} holds text, so list the texts you need', 'missing_field',
                                      hint='write dtype: enum and choices, for example choices: [["ON", "on"], ["OFF", "off"]]')
        if labelled:
            if not rule.texts:
                raise PlanValidationError(path + '.dtype', f'channel {field} has no value table in the file, so dtype: enum needs choices',
                                          hint='write choices, or leave out dtype to read the number')
            field, result['choices'] = MDFField(field.channel, field.group, True), rule.choices()
        result.setdefault('dtype', plain_dtype(rule, channel))
        if need_code:
            self._code(result, rule, field, channel.data_type, path)
        words = result['dtype'] in ('enum', 'bool')
        # “-”是测量文件里没有量纲的常见写法。
        unit = '1' if rule.unit == '-' or words and not rule.unit else rule.unit or 'unknown'
        result.setdefault('input_unit', unit)
        result.setdefault('unit', result['input_unit'])
        return result, field.key, rule.state_labels() if need_text and result['dtype'] in _NUMBERS else ()

    @staticmethod
    def _code(result: dict, rule: ValueRule, field: MDFField, data_type: int, path: str) -> None:
        """核对能不能取原始码，补上它的类型。参数: result (dict): 正在补的配置；rule (ValueRule): 换算；field (MDFField): 通道；data_type (int): MDF的数据类型编号；path (str): 位置。
        返回: None。异常: PlanValidationError。"""
        if data_type > 3 or not (rule.coded if field.state else rule.integer):
            raise PlanValidationError(path, f'enum_code needs the raw integer, but channel {field} is converted to decimal values, ranges or text')
        kind = 'uint64' if data_type < 2 else 'int64'
        if result.setdefault('code_dtype', kind) != kind:
            raise PlanValidationError(path + '.code_dtype', 'code_dtype does not match the signedness of the raw integer in the file')
