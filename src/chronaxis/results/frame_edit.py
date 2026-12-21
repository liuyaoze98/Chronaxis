"""按信号改写报文原始值（CAN-TOOLS-03，BL-19）：改写的配置检查、写入值换成原始码、编成掩码与字节、对一帧套用。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第六节，决定见Docs/Decisions/CAN-TOOLS-03.md第10至14项。

做什么:
    1. read_edits读配置里outputs.can_frames.edits的每一条改写：要改的信号（field，写法与信号的field相同，由planning.frame_signals查出位置）、
       写入的值（value写物理值或取值表文字，raw写原始码，二选一），以及只改哪些时间段（ranges，写法与转换配置的ranges相同）。
    2. encode_edit把一个信号的位版式与写入值编成FrameEdit：先把值换成原始码并检查，再按帧长（1至64字节）各编一份
       “掩码＋要写入的位”；读文件时不再查DBC。
    3. FrameEdit.apply对一帧的数据字节套用：只有这个信号所占的位变化，其余位（包括DBC没定义的位）保持原值；
       帧比信号所占的字节短时不改、不补长；多路复用不属于这个信号分支的帧、不满足位段only_if的帧不改；
       原值已经等于目标值时说明“命中但没有变化”。每种情形各有一个结果名，调用方据此计数。
值换成原始码的规则（决定第11项，方案六.3）:
    - value写数：物理值须恰好落在一个原始码上，按有理数计算（与results.frame_patch相同：系数、偏移、写入值都按十进制文字换成分数，
      不受0.1这类小数在二进制里不精确的影响）；不是整数码时报错并给出最近的两个值及其码。超出DBC最小、最大值时报错，
      提示确要写越界的码用raw。DBC写[0|0]（cantools读作没有范围）与位段都不查范围。
    - value写文字：须是取值表里的文字，换成它的码；文字不在表里时报错并列出表里的文字。取值表的码不再按DBC范围检查（码是DBC自己给的）。
    - IEEE浮点信号：按单精度或双精度写入（不要求“恰好”），FrameEdit.written给出实际写入的值。
    - raw：只检查位数放得下（有符号按补码范围，无符号不能为负）；可写整数，或文字'0x0FA0'、'0b101'、'-125'。
    - 多路选择信号本身不能改。
位置的换算: 全部借cantools（DBC信号即DBC里的定义，位段由sources.bit_fields造同类定义）：create_encode_decode_formats给出
    这个信号在某个帧长下的位格式，padding_mask取反就是它所占的位，encode_data给出放好位的值；多路复用的选择信号也用decode_data读，
    与分析解码同一口径（按换算后的值比多路复用编号）。帧按big-endian整数表示（与frame_patch相同），套用即
    “原值与掩码取反相与，再或上写入的位”。
    4. FrameEditSet把一组改写接进写出（C1）：每一批要写出的帧先按（通道、报文ID、帧类型）找出适用的改写，按列出的先后整批套用，
       只改落在各条ranges里的帧；同格式写出时在原ASC行、原BLF对象的副本里替换数据字节（ASC只换那几个数据字节的字符，大小写照原样；
       BLF只换对象里的数据字节），跨格式与CSV由帧字段生成时用改后的数据；逐帧路径在帧对象上改（apply_frame），两条路径结果相同。
       每条改写累计命中、改了、原值已相同、不属于这个分支、不满足only_if、帧太短、被后面的改写覆盖的帧数与首末改写的时间。
    5. check_overlaps：同一种帧上两条改写所占的位有交集、而不是同一个信号（位置不同）时，检查配置时报错；同一信号写了几条时后面的为准。
    6. 分析配置里的改写（C2）：每条写signal（signals里定义的信号名，它的定位就是要改的位置）或field，可写when: {rule: 名}或{window: 名}；
       when的起止在分析运行时取得（execution.record_exports），换成FrameEditSet的时间范围；不收ranges。
    7. 计数器与校验码的校正（C3）：FrameEditSet带ProtectionSet（results.frame_protection）时，apply_group先套用改写，
       再把各段的候选帧按写出先后排成一串交它校正（计数器按输出文件接续），最后放回各段；逐帧路径apply_frame同样先改写再校正。
现状（C3）: 转换配置与分析配置里的改写都已接上；打开fix_counter_checksum时按protection校正计数器与校验码，没打开时保持原值。
约束: 只读DBC定义，不读报文文件；不改不属于目标信号的任何一位。
"""

from dataclasses import dataclass, field as dataclass_field
from fractions import Fraction
from math import floor, isfinite
import re

from ..planning.checks import PlanValidationError, object_at

_EDIT_KEYS = ('field', 'value', 'raw', 'ranges')  # 转换配置里一条改写可写的键（field必填）。
_ANALYSIS_KEYS = ('field', 'signal', 'value', 'raw', 'when')  # 分析配置里一条改写可写的键（field与signal二选一）。
NEVER = ((0, 0),)  # 一帧也不改的时间范围（when指的规则一次活动也没有、窗口一个片段也没有时）。
MAX_BYTES = 64  # CAN FD一帧最多64个数据字节；FrameEdit按帧长0至64各有一项。

CHANGED = 'changed'  # 命中并改了：至少一位变化。
UNCHANGED = 'unchanged'  # 命中但原值已经等于目标值，帧不变（不算改了）。
TOO_SHORT = 'too_short'  # 帧比信号（或多路复用的选择信号）所占的字节短：不改、不补长。
OTHER_BRANCH = 'other_branch'  # 多路复用的选择信号不是这个信号的分支：这一帧没有这个信号，不改。
NOT_ONLY_IF = 'not_only_if'  # 位段写了only_if而这一帧不满足：不改。
OUTCOMES = (CHANGED, UNCHANGED, TOO_SHORT, OTHER_BRANCH, NOT_ONLY_IF)  # apply可能给出的全部结果名。
_CODE_TEXT = re.compile(r'-?(?:0|[1-9][0-9]*)|0[xX][0-9a-fA-F]+|0[bB][01]+')  # raw可写的整数文字：十进制（可带负号）、0x十六进制、0b二进制。


@dataclass(frozen=True)
class FrameEdit:
    """一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。

    不变量: patches有65项，下标是帧长（数据字节数）；帧长小于needed_bytes的项为None，其余为(掩码, 写入的位)两个整数，
    以big-endian整数表示整帧（第0字节在最高位），写入的位都在掩码之内。
    """

    layout: 'SignalLayout'  # 信号的位版式（planning.frame_signals.SignalLayout）。
    code: 'int | float'  # 写进帧里的原始码；IEEE浮点信号为写入的浮点数（换算前）。
    written: 'int | float'  # 帧里实际的物理值，按cantools把写好的位解回来得到（浮点信号即单精度或双精度舍入后的值）。
    given: 'int | float | str | None'  # 配置里value写的物理值或取值表文字；写raw时为None。
    needed_bytes: int  # 帧至少要有几个字节才放得下这个信号。
    patches: tuple  # 下标为帧长的65项：None（太短）或(掩码, 写入的位)。
    selectors: tuple = dataclass_field(default=(), compare=False, repr=False)  # 多路复用各层：(选择信号的cantools定义, 至少几个字节, 按帧长的位格式元组, 允许的取值)。

    def apply(self, data: bytes) -> tuple:
        """对一帧的数据字节套用这条改写。

        参数: data (bytes): 这一帧的数据字节（0至64个）。
        返回: (新的数据字节, 结果名)。结果名是CHANGED、UNCHANGED、TOO_SHORT、OTHER_BRANCH、NOT_ONLY_IF之一；
            除CHANGED外返回的就是原来的data对象。新数据与原数据等长，只有这个信号所占的位可能不同。
        异常: ValueError为数据多于64个字节（CAN帧不可能如此）。
        先后: 先看帧长够不够放这个信号，再看位段的only_if，最后看多路复用的分支；都通过才改。
        """
        length = len(data)
        if length > MAX_BYTES:
            raise ValueError(f'a CAN frame has at most {MAX_BYTES} data bytes; got {length}')
        patch = self.patches[length]
        if patch is None:
            return data, TOO_SHORT
        # only_if只看字节值，与位段信号解码时判断是否带这个信号的办法相同（BitField.matches）。
        if self.layout.bits is not None and not self.layout.bits.matches(data):
            return data, NOT_ONLY_IF
        if self.selectors:
            from cantools.database.utils import decode_data
            for signal, needed, formats, ids in self.selectors:
                # 选择信号本身取不到时分不清是哪个分支，按帧太短不改。
                if length < needed:
                    return data, TOO_SHORT
                # 与分析解码相同：按换算后的值取整比多路复用编号（cantools的Message._get_mux_number）。
                selected = decode_data(data, length, [signal], formats[length], False, True, True, False)[signal.name]
                if int(selected) not in ids:
                    return data, OTHER_BRANCH
        mask, bits = patch
        before = int.from_bytes(data, 'big')
        after = (before & ~mask) | bits
        if after == before:
            return data, UNCHANGED
        return after.to_bytes(length, 'big'), CHANGED

    def code_text(self) -> str:
        """写出原始码，整数码另附按位数补齐的十六进制（负数写补码）。

        参数: 无。返回: 英文，例如'code 4000 (0x0FA0)'、'code -125 (0xFF83)'；浮点信号为'float32 0.1'。异常: 无。
        """
        if self.layout.is_float:
            return f'float{self.layout.length} {self.code!r}'
        digits = (self.layout.length + 3) // 4
        return f'code {self.code} (0x{self.code & ((1 << self.layout.length) - 1):0{digits}X})'

    def text(self, place: bool = True) -> str:
        """写一句写进什么、放在哪些位（validate、explain与摘要用）。

        参数: place (bool): True时在末尾写出所占的位；位段改写的说明里位置已在信号部分写过时传False（只写一遍）。
        返回: 英文，例如value写数时'set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned'；
            写取值表文字时'set to Charging = code 1 (0x1), byte 4 bits 0-3, unsigned'；
            写raw时'set to code 65535 (0xFFFF) = 6553.5 V, bytes 0-1, little_endian, unsigned'；
            浮点信号另写实际写入的值，例如'set to 0.1 = float32 0.1 (written as 0.10000000149011612), bytes 0-3, little_endian, float32'。
        异常: 无。
        """
        unit = f' {self.layout.unit}' if self.layout.unit else ''
        written = f' (written as {self.written!r})' if self.layout.is_float else ''
        if self.given is None:
            text = f'set to {self.code_text()}{written}' + ('' if self.layout.is_float else f' = {self.written}{unit}')
        else:
            shown = self.given if type(self.given) is str else f'{self.given}{unit}'
            text = f'set to {shown} = {self.code_text()}{written}'
        return text + (', ' + self.layout.place_text() if place else '')

    def byte_patch(self, length: int) -> 'tuple | None':
        """给出某个帧长下的掩码与写入的字节（整批套用时用）。

        参数: length (int): 帧长（数据字节数，0至64）。
        返回: (掩码, 写入的位)两个uint8数组，长length；帧太短时为None。异常: 无。
        """
        import numpy as np
        patch = self.patches[length]
        if patch is None:
            return None
        mask, bits = patch
        return (np.frombuffer(mask.to_bytes(length, 'big'), dtype=np.uint8), np.frombuffer(bits.to_bytes(length, 'big'), dtype=np.uint8))


@dataclass(frozen=True)
class EditRequest:
    """配置里的一条改写，检查过写法、查出了信号位置并编好了码。

    value与raw恰有一个不是None；encoded与field.targets一一对应；ranges为空表示改整个文件。
    """

    where: str  # 这一条在配置里的位置，例如'$.outputs.can_frames.edits[0]'。
    field: 'SignalField'  # 要改的信号查到的结果（planning.frame_signals.SignalField）。
    value: 'int | float | str | None'  # 写入的物理值或取值表文字；写raw时为None。
    raw: 'int | float | str | None'  # 写入的原始码；写value时为None。
    ranges: tuple  # 只改这些时间段里的帧：can_convert_ranges.RangeRequest元组；空元组表示不限。
    encoded: tuple = ()  # FrameEdit元组，与field.targets一一对应（各通道的DBC可以不同，码也可能不同）。
    when: 'tuple | None' = None  # 分析配置里的条件：('rule', 规则名)或('window', 窗口名)；None表示改整个文件。

    def text(self, number: int) -> str:
        """写一句这条改写的说明（检查结果的摘要用）。

        参数: number (int): 第几条改写（从1起）。
        返回: 英文，例如'edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0),
            bytes 0-1, little_endian, unsigned'；几种帧的码不同时逐种写出。
        异常: 无。
        """
        count = len(self.ranges)
        tail = f', {count} time range' + ('s' if count > 1 else '') if count else ''
        if self.when is not None:
            tail += f'; when {self.when[0]} {self.when[1]}'
        # 位段的位置已写在信号部分（field.text），改写部分不再重复。
        texts = [item.text(place=target.message is not None) for target, item in zip(self.field.targets, self.encoded)]
        if texts and all(item == texts[0] for item in texts):
            return f'edit {number}: {self.field.text()}, {texts[0]}{tail}'
        return f'edit {number}: ' + '; '.join(f'{target.text()}, {item}' for target, item in zip(self.field.targets, texts)) + tail


@dataclass(frozen=True)
class EditContext:
    """分析配置里核对改写要用的计划内容（C2）。"""

    source: str  # 导出报文的来源名；signal引用的信号须来自它。
    signals: dict  # 信号名→SignalDefinition（signals里定义的信号）。
    rules: tuple  # 规则名，按配置里的先后。
    windows: tuple  # 窗口名，按配置里的先后。


def read_edits(value: object, where: str, dbcs: 'DbcChannels', context: 'EditContext | None' = None) -> tuple:
    """核对outputs.can_frames.edits，并把每条编成FrameEdit。

    参数:
        value (object): 配置里edits的值，应是至少一项的列表。
        where (str): edits在配置里的位置，例如'$.outputs.can_frames.edits'。
        dbcs (DbcChannels): 来源里各通道的DBC；没写dbc_by_channel时为空（这时只能用位段）。
        context (EditContext | None): 分析配置时给出（可写signal与when，不收ranges）；转换配置为None（可写ranges，不收when）。
    返回: EditRequest元组，按列出的先后。
    异常: PlanValidationError为edits不是非空列表、某条不是对象、有不认识的键、转换配置写了when或分析配置写了ranges、
        value与raw都写或都没写、field与signal都写或都没写、signal不是这个来源里定义的信号或写有conversion、
        when引用的规则或窗口不存在、field查不到（见planning.frame_signals.resolve_signal_field）、ranges写法不对，
        写入值换不成原始码（见encode_edit），或不同信号的位重叠（见check_overlaps）。
    """
    from ..planning.frame_signals import resolve_signal_field
    from ..can_convert_ranges import parse_range
    if type(value) is not list or not value:
        raise PlanValidationError(where, 'must be a list with at least one edit, for example '
                                  '[{field: {frame_id: 0x1E5, signal: PackVoltage}, value: 400}]')
    result = []
    for index, item in enumerate(value):
        path = f'{where}[{index}]'
        if context is None and type(item) is dict and 'when' in item:
            # 按条件改写要用规则，转换配置故意不收规则（决定第10项）。
            raise PlanValidationError(path + '.when', 'a conversion config has no rules, so an edit cannot depend on a condition here',
                                      hint='to edit only while a condition holds, write the edit in an analysis config and run chronaxis run; '
                                      'to edit some time ranges, write ranges')
        if context is not None and type(item) is dict and 'ranges' in item:
            # 分析配置里的时间用规则（可写时间条件）或dataset.domain表达，不另收ranges。
            raise PlanValidationError(path + '.ranges', 'an analysis config limits edits with when, not ranges',
                                      hint='write a rule with a time condition, for example condition: time >= "2026-07-03 15:59:10", '
                                      'and when: {rule: its name}; or limit the analysis with dataset.domain')
        if context is None:
            item = object_at(item, path, ('field',), _EDIT_KEYS[1:])
        else:
            item = object_at(item, path, (), _ANALYSIS_KEYS)
            if ('field' in item) == ('signal' in item):
                raise PlanValidationError(path, 'write signal (a signal defined in signals) or field (a position in the frame), not both and not neither',
                                          'missing_field' if 'field' not in item else 'invalid_config')
        if 'value' in item and 'raw' in item:
            raise PlanValidationError(path + '.raw', 'write value (a physical value or a value-table text) or raw (the code), not both')
        if 'value' not in item and 'raw' not in item:
            raise PlanValidationError(path, 'write value (a physical value or a value-table text) or raw (the code)', 'missing_field',
                                      hint='for example value: 400, or raw: 0x0FA0')
        # 写了键却没写值（YAML里“value:”后面空着）与没写同样不知道要写什么，单独指出。
        key = 'value' if 'value' in item else 'raw'
        if item[key] is None:
            raise PlanValidationError(f'{path}.{key}', f'{key} is empty; write what to put in the frames, for example '
                                      + ('value: 400' if key == 'value' else 'raw: 0x0FA0'))
        if 'signal' in item:
            field = _signal_field(item['signal'], context, dbcs, path + '.signal')
        else:
            field = resolve_signal_field(item['field'], dbcs, path + '.field')
        ranges = ()
        if 'ranges' in item:
            entries = item['ranges']
            if type(entries) is not list or not entries:
                raise PlanValidationError(path + '.ranges', 'must be a list of time ranges, each with start and end; leave ranges out to edit the whole file')
            ranges = tuple(parse_range(entry, f'{path}.ranges[{number}]') for number, entry in enumerate(entries))
            named = next((item for item in ranges if item.name is not None), None)
            if named is not None:
                raise PlanValidationError(named.where + '.name', 'the time ranges of an edit have no name; delete name')
        when = _when(item['when'], context, path + '.when') if 'when' in item else None
        # 每种帧各编一次：不同通道可以配不同的DBC，同名信号的系数、位置可能不同。
        encoded = tuple(encode_edit(target.layout, value=item.get('value'), raw=item.get('raw'), where=path,
                                    message=target.message) for target in field.targets)
        result.append(EditRequest(path, field, item.get('value'), item.get('raw'), ranges, encoded, when))
    check_overlaps(result)
    return tuple(result)


def _signal_field(name: object, context: EditContext, dbcs: 'DbcChannels', where: str) -> 'SignalField':
    """分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。

    参数: name (object): 配置里signal的值；context (EditContext): 计划内容；dbcs (DbcChannels): 来源的DBC；where (str): signal的位置。
    返回: SignalField。
    异常: PlanValidationError为不是signals里定义的名字、不是导出来源的CAN信号，或信号写有conversion（物理值换算与定位不同）。
    做法: value按定位本身的换算（DBC或位段的系数、偏移）解释，不经过信号上的conversion，所以写了conversion的信号不能直接引用。
    """
    from ..planning.frame_signals import field_from_locator
    from ..sources.can_spec import can_field_from_key
    definition = context.signals.get(name) if type(name) is str else None
    if definition is None:
        raise PlanValidationError(where, f'{name!r} is not a signal defined in signals', 'invalid_reference',
                                  hint='the signals are ' + ', '.join(sorted(context.signals)) if context.signals else 'define the signal in signals, or write field')
    if definition.source != context.source:
        raise PlanValidationError(where, f'signal {name} comes from source {definition.source}, but the frames of source {context.source} are exported',
                                  hint='edit a signal of the exported source, or write field')
    converted = definition.scale != 1 or definition.offset != 0 or definition.input_unit not in (None, 'unknown', definition.unit)
    if converted:
        raise PlanValidationError(where, f'signal {name} has a conversion, so a value for it would not be the value in the frames',
                                  hint='write field with the same position instead of signal; value is then in the DBC (or bits) unit and scale')
    try:
        locator = can_field_from_key(definition.field)
    except (TypeError, ValueError) as error:
        raise PlanValidationError(where, f'signal {name} is not a CAN signal, so it cannot be edited in frames') from error
    return field_from_locator(locator, dbcs, where)


def _when(value: object, context: EditContext, where: str) -> tuple:
    """核对when：{rule: 名}或{window: 名}之一，名字要在计划里。

    参数: value (object): 配置里when的值；context (EditContext): 计划内容；where (str): when的位置。
    返回: ('rule', 名)或('window', 名)。异常: PlanValidationError为写法不对或规则、窗口不存在（列出可选的名字）。
    """
    item = object_at(value, where, (), ('rule', 'window'))
    if len(item) != 1:
        raise PlanValidationError(where, 'write one of rule (edit during each activity of a rule) and window (edit in the segments of a window)',
                                  'missing_field' if not item else 'invalid_config')
    kind, name = next(iter(item.items()))
    names = context.rules if kind == 'rule' else context.windows
    if name not in names:
        raise PlanValidationError(f'{where}.{kind}', f'{name!r} is not a {kind} in this config', 'invalid_reference',
                                  hint=(f'the {kind}s are ' + ', '.join(names)) if names else f'define the {kind} first')
    return kind, name


def _same_frames(first: 'FrameTarget', second: 'FrameTarget') -> bool:
    """两种帧目标会不会是同一种帧。参数: first (FrameTarget): 一条改写的目标；second (FrameTarget): 另一条的目标。
    返回: 通道、报文ID相同，帧类型（扩展帧、CAN FD）没有互相排斥时为True。异常: 无。"""
    return (first.channel == second.channel and first.frame_id == second.frame_id
            and (first.is_extended is None or second.is_extended is None or first.is_extended == second.is_extended)
            and (first.is_fd is None or second.is_fd is None or first.is_fd == second.is_fd))


def _exclusive(first: 'SignalLayout', second: 'SignalLayout') -> bool:
    """两个信号会不会从不出现在同一帧里。

    参数: first (SignalLayout): 一个信号的位版式；second (SignalLayout): 另一个信号的位版式。
    返回: 同一个多路选择信号上要求的取值没有交集，或位段的only_if对同一个字节要求不同的值时为True。异常: 无。
    """
    def key(layout: 'SignalLayout') -> tuple:
        """选择信号的身份。参数: layout (SignalLayout): 选择信号的位版式。返回: (名字, 起始位, 位数, 字节序)。异常: 无。"""
        return (layout.name, layout.start_bit, layout.length, layout.byte_order)
    wanted = {key(branch.selector): set(branch.ids) for branch in first.branch}
    if any(key(branch.selector) in wanted and not wanted[key(branch.selector)] & set(branch.ids) for branch in second.branch):
        return True
    values = dict(first.only_if)
    return any(index in values and values[index] != value for index, value in second.only_if)


def check_overlaps(requests: list) -> None:
    """检查不同信号的改写有没有占用同一帧的同一位（决定第13项）。

    参数: requests (list): EditRequest列表，按列出的先后。
    返回: None。
    异常: PlanValidationError（报在后一条的field）为两条改写能作用于同一种帧、所占的位有交集、而位置又不完全相同。
        位置完全相同的算同一个信号，按列出的先后后面的为准（写出时计数）；多路复用不同分支、only_if互斥的不算重叠。
    做法: 比较两条改写在64字节帧长下的掩码（各帧长下信号的位置相同，64字节时都放得下）。
    """
    entries = [(number, request, target, edit) for number, request in enumerate(requests)
               for target, edit in zip(request.field.targets, request.encoded)]
    for position, (number, request, target, edit) in enumerate(entries):
        for other_number, other, other_target, other_edit in entries[:position]:
            if other_number == number or not _same_frames(target, other_target) or _exclusive(target.layout, other_target.layout):
                continue
            mask, other_mask = edit.patches[MAX_BYTES][0], other_edit.patches[MAX_BYTES][0]
            if mask & other_mask and mask != other_mask:
                raise PlanValidationError(request.where + '.field', f'edit {number + 1} ({_where_text(target.layout)}) and edit {other_number + 1} '
                                          f'({_where_text(other_target.layout)}) change overlapping bits of frames 0x{target.frame_id:X} '
                                          f'on channel {target.channel}',
                                          hint='edit bits that do not overlap, or edit the same signal in both (the later edit wins)')


def _where_text(layout: 'SignalLayout') -> str:
    """报重叠时怎样写一个信号的位置。参数: layout (SignalLayout): 位版式。
    返回: 例如'PackVoltage, bytes 0-1, little_endian, unsigned'、'bits at byte 0, unsigned'。异常: 无。"""
    return ('bits at ' if layout.bits is not None else layout.name + ', ') + layout.place_text()


def encode_edit(layout: 'SignalLayout', *, value: 'int | float | str | None' = None, raw: 'int | float | str | None' = None,
                where: str = '$', message: 'str | None' = None) -> FrameEdit:
    """把一个信号的写入值换成原始码，按帧长编成掩码与写入的位。

    参数:
        layout (SignalLayout): 信号的位版式（planning.frame_signals查出的）。
        value (int | float | str | None): 写入的物理值，或取值表里的文字；与raw恰写一个。
        raw (int | float | str | None): 写入的原始码：整数或整数文字（十进制、0x、0b）；IEEE浮点信号写浮点数。与value恰写一个。
        where (str): 这一条改写在配置里的位置，报错写在它的value、raw或field.signal下面。
        message (str | None): 信号所在的DBC报文名，只用于报错的说明；位段为None。
    返回: FrameEdit。
    异常: PlanValidationError为多路选择信号、value与raw不是恰写一个或类型不对、物理值不在DBC范围内、物理值不是能表示的值
        （给出最近的两个值及其码）、文字不在取值表里（列出表里的文字）、原始码放不下（给出码的范围）、浮点值超出浮点数能表示的范围。
    """
    name = _shown_name(layout)
    if layout.is_multiplexer:
        where_message = f' of {message}' if message else ''
        raise PlanValidationError(where + '.field.signal', f'{name} is the multiplexer{where_message}: it decides which signals a frame carries, '
                                  'so it cannot be edited', hint='edit the signals that depend on it instead')
    if value is not None and raw is not None:
        raise PlanValidationError(where + '.raw', 'write value (a physical value or a value-table text) or raw (the code), not both')
    if value is None and raw is None:
        raise PlanValidationError(where, 'write value (a physical value or a value-table text) or raw (the code)', 'missing_field')
    # 三种写法各自换成原始码：raw只查位数；文字查取值表；数要恰好落在一个码上。
    if raw is not None:
        code = _raw_code(layout, raw, name, where + '.raw')
    elif type(value) is str:
        code = _label_code(layout, value, name, where + '.value')
    else:
        code = _value_code(layout, value, name, where + '.value')
    return _compile(layout, code, value, where + ('.raw' if raw is not None else '.value'))


def _shown_name(layout: 'SignalLayout') -> str:
    """报错里怎样称呼这个信号。参数: layout (SignalLayout): 位版式。
    返回: DBC信号为信号名；位段为'the bits (...)'。异常: 无。"""
    return f'the bits ({layout.bits.layout_text()})' if layout.bits is not None else layout.name


def _number_text(value: 'int | float') -> str:
    """把DBC里写的数写成文字。参数: value (int | float): 数。返回: 整数写十进制，小数写最短往返写法。异常: 无。"""
    return str(value)


def _physical_text(layout: 'SignalLayout', code: int) -> str:
    """把一个原始码换成物理值的文字，写法与cantools解码给出的值相同。

    参数: layout (SignalLayout): 位版式；code (int): 原始码。
    返回: 系数、偏移都是整数时写整数（如'6'），否则写小数（如'400.0'、'400.1'）。异常: 无。
    做法: 按有理数算出物理值，再换成浮点数写最短往返写法，与cantools“原始码×系数＋偏移”的浮点结果一致。
    """
    exact = code * Fraction(str(layout.factor)) + Fraction(str(layout.offset))
    if type(layout.factor) is int and type(layout.offset) is int:
        return str(int(exact))
    return repr(float(exact))


def _code_range(layout: 'SignalLayout') -> tuple:
    """信号的位数能放下的原始码范围。参数: layout (SignalLayout): 位版式。
    返回: (最小码, 最大码)：有符号按补码，无符号从0起。异常: 无。"""
    if layout.signed:
        return -(1 << (layout.length - 1)), (1 << (layout.length - 1)) - 1
    return 0, (1 << layout.length) - 1


def _check_fits(layout: 'SignalLayout', code: int, name: str, where: str) -> None:
    """核对一个整数码放得进这个信号的位数。

    参数: layout (SignalLayout): 位版式；code (int): 原始码；name (str): 报错里的信号称呼；where (str): 报错位置。
    返回: None。
    异常: PlanValidationError为无符号信号写了负的码，或码超出位数能放下的范围（写出范围）。
    """
    low, high = _code_range(layout)
    if code < 0 and not layout.signed:
        raise PlanValidationError(where, f'{name} is unsigned, so its code cannot be negative (codes {low} to {high})')
    if not low <= code <= high:
        kind = 'signed' if layout.signed else 'unsigned'
        raise PlanValidationError(where, f'code {code} does not fit in the {layout.length} bits of {name} ({kind}, codes {low} to {high})')


def _raw_code(layout: 'SignalLayout', raw: object, name: str, where: str) -> 'int | float':
    """核对raw：只查位数放得下（决定第11项）。

    参数: layout (SignalLayout): 位版式；raw (object): 配置里raw的值；name (str): 报错里的信号称呼；where (str): raw的位置。
    返回: 整数码；IEEE浮点信号为浮点数。
    异常: PlanValidationError为类型不对、不是整数、放不下，或浮点信号的值超出浮点数能表示的范围。
    """
    if layout.is_float:
        # 浮点信号的原始值就是那个浮点数本身；整数也接受（按浮点写入）。
        if type(raw) not in (int, float) or type(raw) is bool:
            raise PlanValidationError(where, f'{name} is a float{layout.length} signal; write raw as a number')
        return _float_code(layout, Fraction(str(raw)), name, where)
    if type(raw) is str and _CODE_TEXT.fullmatch(raw.strip()):
        text = raw.strip()
        raw = int(text[2:], 16) if text[:2].lower() == '0x' else int(text[2:], 2) if text[:2].lower() == '0b' else int(text, 10)
    if type(raw) is not int:
        raise PlanValidationError(where, 'raw must be a whole number, for example raw: 4000, raw: 0x0FA0 or raw: -125')
    _check_fits(layout, raw, name, where)
    return raw


def _label_code(layout: 'SignalLayout', text: str, name: str, where: str) -> tuple:
    """value写文字：换成取值表里它的码。

    参数: layout (SignalLayout): 位版式；text (str): 配置里写的文字；name (str): 报错里的信号称呼；where (str): value的位置。
    返回: 整数码；IEEE浮点信号为浮点数。
    异常: PlanValidationError为信号没有取值表、文字不在表里（列出表里的文字）、表里几个码用同一段文字，或码放不下。
    """
    if not layout.choices:
        raise PlanValidationError(where, f'{name} has no value table, so value must be a number',
                                  hint='write the physical value, for example value: 400, or the code with raw')
    codes = [code for code, label in layout.choices if label == text]
    if not codes:
        raise PlanValidationError(where, f'{text} is not in the value table of {name}',
                                  hint='the value table has ' + ', '.join(label for _, label in layout.choices))
    if len(codes) > 1:
        raise PlanValidationError(where, f'the value table of {name} gives {text} to several codes ('
                                  + ', '.join(str(code) for code in codes) + '); write the code with raw')
    code = codes[0]
    if layout.is_float:
        return _float_code(layout, Fraction(code), name, where)
    _check_fits(layout, code, name, where)
    return code


def _value_code(layout: 'SignalLayout', value: object, name: str, where: str) -> 'int | float':
    """value写数：检查范围，按有理数换成原始码，要求恰好是整数码。

    参数: layout (SignalLayout): 位版式；value (object): 配置里value的值；name (str): 报错里的信号称呼；where (str): value的位置。
    返回: 整数码；IEEE浮点信号为浮点数（换算后写入的值）。
    异常: PlanValidationError为不是有限的数、超出DBC范围、不是能表示的值、码放不下。
    """
    if type(value) not in (int, float) or type(value) is bool or not isfinite(value):
        raise PlanValidationError(where, 'value must be a number (the physical value) or a text from the value table')
    # 十进制文字换成分数：0.1就是1/10，不是二进制里的近似值（与results.frame_patch相同）。
    physical = Fraction(str(value))
    low, high = layout.minimum, layout.maximum
    if (low is not None and physical < Fraction(str(low))) or (high is not None and physical > Fraction(str(high))):
        span = f'{_number_text(low) if low is not None else "no limit"} to {_number_text(high) if high is not None else "no limit"}'
        raise PlanValidationError(where, f'{value} is outside the DBC range of {name}, {span}',
                                  hint='to write a code outside the range on purpose, use raw instead of value')
    code = (physical - Fraction(str(layout.offset))) / Fraction(str(layout.factor))
    if layout.is_float:
        return _float_code(layout, code, name, where)
    if code.denominator != 1:
        # 不是整数码：给出两边最近的码与它们的物理值，用户可以改写其中一个。
        below = floor(code)
        smallest, largest = _code_range(layout)
        near = [item for item in (below, below + 1) if smallest <= item <= largest]
        nearest = ' and '.join(f'{_physical_text(layout, item)} (code {item})' for item in near)
        raise PlanValidationError(where, f'{value} is not a value {name} can hold'
                                  + (f'; the nearest are {nearest}' if len(near) > 1 else f'; the nearest is {nearest}' if near else ''),
                                  hint='write one of those values, or write the code with raw')
    code = int(code)
    _check_fits(layout, code, name, where)
    return code


def _float_code(layout: 'SignalLayout', exact: Fraction, name: str, where: str) -> float:
    """IEEE浮点信号：要写入的原始浮点数（按单精度或双精度舍入在编码时由cantools完成）。

    参数: layout (SignalLayout): 位版式（is_float为True）；exact (Fraction): 换算后要写入的值；name (str): 报错里的信号称呼；
        where (str): 报错位置。
    返回: float。
    异常: PlanValidationError为超出这种浮点数能表示的范围。
    """
    import struct
    code = float(exact)
    try:
        struct.pack('<f' if layout.length == 32 else '<d', code)
    except (OverflowError, struct.error) as error:
        raise PlanValidationError(where, f'{code!r} is too large for the float{layout.length} signal {name}') from error
    return code


def _formats(signal: 'cantools.database.can.Signal', first: int) -> tuple:
    """按帧长给出一个信号的cantools位格式。

    参数: signal: cantools信号定义；first (int): 最短的帧长（字节）。
    返回: 65项元组，下标是帧长；短于first的项为None。异常: cantools构造错误原样传出。
    """
    from cantools.database.utils import create_encode_decode_formats
    return tuple(None if length < first else create_encode_decode_formats([signal], length) for length in range(MAX_BYTES + 1))


def _needed_bytes(signal: 'cantools.database.can.Signal') -> int:
    """一个信号至少要帧有几个字节：按64字节帧的位格式找它占的最后一个字节。

    参数: signal: cantools信号定义。返回: 1至64。异常: cantools构造错误原样传出。
    """
    from cantools.database.utils import create_encode_decode_formats
    occupied = (((1 << (MAX_BYTES * 8)) - 1) ^ create_encode_decode_formats([signal], MAX_BYTES).padding_mask).to_bytes(MAX_BYTES, 'big')
    return max(index for index, item in enumerate(occupied) if item) + 1


def _compile(layout: 'SignalLayout', code: 'int | float', given: 'int | float | str | None', where: str) -> FrameEdit:
    """按帧长编出掩码与写入的位，并把写好的位解回来得到实际写入的物理值。

    参数: layout (SignalLayout): 位版式；code (int | float): 原始码；given (int | float | str | None): 配置里value写的值，写raw时为None；
        where (str): 报错位置。
    返回: FrameEdit。
    异常: PlanValidationError为cantools编不了这个码（不应发生：码已核对过）。
    做法: 每个帧长各算一次位格式；掩码是“不是空位”的位（padding_mask取反），写入的位是encode_data的结果与掩码相与。
    """
    from cantools.database.utils import decode_data, encode_data
    signal = layout.signal
    needed = _needed_bytes(signal)
    formats = _formats(signal, needed)
    patches = [None] * (MAX_BYTES + 1)
    try:
        for length in range(needed, MAX_BYTES + 1):
            mask = ((1 << (length * 8)) - 1) ^ formats[length].padding_mask
            patches[length] = (mask, encode_data({signal.name: code}, [signal], formats[length], False) & mask)
    except Exception as error:
        raise PlanValidationError(where, f'the code {code!r} cannot be written into {layout.name}: {error}') from error
    shortest = patches[needed][1].to_bytes(needed, 'big')
    written = decode_data(shortest, needed, [signal], formats[needed], False, True, False, False)[signal.name]
    # 多路复用各层：选择信号的位格式也按帧长备好，套用时读出它的值比对编号。
    selectors = []
    for branch in layout.branch:
        selector = branch.selector.signal
        first = _needed_bytes(selector)
        selectors.append((selector, first, _formats(selector, first), frozenset(branch.ids)))
    return FrameEdit(layout, code, written, given, needed, tuple(patches), tuple(selectors))


class EditStats:
    """一条改写在写出时的计数（摘要、转换记录与--json用）。

    不变量: hit＝changed＋unchanged＋other_branch＋not_only_if＋too_short；overridden是changed＋unchanged里又被后面的改写
    （同一信号）命中的帧数。first_ns、last_ns是第一帧、最后一帧实际改了的写出时刻。
    """

    __slots__ = ('hit',  # 命中的帧数：通道、报文ID、帧类型相符且落在这条改写的ranges里。
                 'changed',  # 实际改了的帧数（套用前后字节不同）。
                 'unchanged',  # 套用了、但原值已经等于目标值的帧数（不算改了）。
                 'other_branch',  # 多路复用不属于这个信号分支的帧数。
                 'not_only_if',  # 位段的only_if不满足的帧数。
                 'too_short',  # 帧比信号（或它的选择信号）所占的字节短的帧数。
                 'overridden',  # 套用了、又被后面同一信号的改写命中的帧数（后面的为准）。
                 'first_ns',  # 第一帧实际改了的写出时刻（纳秒）；一帧都没改时为None。
                 'last_ns')  # 最后一帧实际改了的写出时刻；一帧都没改时为None。

    def __init__(self) -> None:
        """建立全为0的计数。参数: 无。返回: None。异常: 无。"""
        self.hit = self.changed = self.unchanged = self.other_branch = self.not_only_if = self.too_short = self.overridden = 0
        self.first_ns = self.last_ns = None

    def record(self) -> dict:
        """写成记录里的字典。参数: 无。返回: dict（各计数与first_ns、last_ns）。异常: 无。"""
        return {name: getattr(self, name) for name in self.__slots__}


class _Entry:
    """FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。"""

    __slots__ = ('number',  # 第几条改写（从0起），计数记在这一条上。
                 'target',  # 这一项的帧目标（planning.frame_signals.FrameTarget）。
                 'edit',  # 编好的FrameEdit。
                 'intervals',  # 只改这些分析时间范围里的帧：((起点或None, 终点或None), ...)；空元组表示不限。
                 'signal')  # 信号的身份（64字节帧长下的掩码）：位置相同的算同一个信号，后面的覆盖前面的。

    def __init__(self, number: int, target: 'FrameTarget', edit: FrameEdit, intervals: tuple) -> None:
        """记下各项。参数: number (int): 第几条改写；target (FrameTarget): 帧目标；edit (FrameEdit): 编码；
        intervals (tuple): 分析时间范围。返回: None。异常: 无。"""
        self.number, self.target, self.edit, self.intervals = number, target, edit, intervals
        self.signal = (target.channel, target.frame_id, edit.patches[MAX_BYTES][0])


class FrameEditSet:
    """一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。

    状态: stats与requests一一对应，随写出累加；_kinds缓存每种帧（通道、报文ID、扩展帧、CAN FD）适用的项。
    """

    def __init__(self, requests: tuple, intervals: 'tuple | None' = None, protection: 'ProtectionSet | None' = None) -> None:
        """按改写建立各项。

        参数: requests (tuple): EditRequest元组（已核对、已编码，按列出的先后）；
            intervals (tuple | None): 与requests一一对应，每条改写的分析时间范围((起点或None, 终点或None), ...)，空元组表示不限；
                None表示每条都不限（这时各条不能写ranges，由调用方保证）；
            protection (ProtectionSet | None): 打开计数器与校验码校正时的各报文（results.frame_protection，C3）；None表示不校正。
        返回: None。异常: 无。
        """
        intervals = intervals if intervals is not None else ((),) * len(requests)
        self.requests = tuple(requests)  # 改写，按列出的先后。
        self.stats = tuple(EditStats() for _ in requests)  # 与requests一一对应的计数。
        # 计数器与校验码的校正；None表示不校正。各次写出各用计数从0起的一份（计划里的那一份不累计）。
        self.protection = protection.fresh() if protection is not None else None
        self._entries = [_Entry(number, target, edit, intervals[number]) for number, request in enumerate(requests)
                         for target, edit in zip(request.field.targets, request.encoded)]
        # 用来快速筛掉不相干的帧：改写的报文，校正时再加上protection列出的报文（没被改写的也要接续计数器、核对原文件）。
        self._ids = {(entry.target.channel, entry.target.frame_id) for entry in self._entries}
        if protection is not None:
            self._ids |= protection.ids
        self._kinds = {}  # (通道, 报文ID, 扩展帧, CAN FD)→适用的项（按列出的先后）。
        self._tables = {}  # 选择信号的id→整批取原始码的对象。

    def _applicable(self, channel: int, frame_id: int, extended: bool, fd: bool) -> list:
        """一种帧适用的项。参数: channel (int): 通道；frame_id (int): 报文ID；extended (bool): 扩展帧；fd (bool): CAN FD帧。
        返回: _Entry列表，按列出的先后。异常: 无。"""
        key = (channel, frame_id, extended, fd)
        if key not in self._kinds:
            self._kinds[key] = [entry for entry in self._entries if entry.target.channel == channel
                                and entry.target.frame_id == frame_id and entry.target.accepts(extended, fd)]
        return self._kinds[key]

    @property
    def protecting(self) -> bool:
        """是否打开了计数器与校验码的校正。参数: 无。返回: bool。异常: 无。"""
        return self.protection is not None

    def apply_batch(self, batch: 'FrameBatch', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', layout: 'str | None') -> 'FrameBatch':
        """对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。

        参数:
            batch (FrameBatch): 一批帧（须带帧字段columns；同格式写出时还带原行或原对象的字节）；
            analysis_ns (np.ndarray): 各帧的分析时间（int64纳秒），用来判断落没落在改写的时间范围里；
            output_ns (np.ndarray): 各帧的写出时刻（int64纳秒），记首末改写的时间；
            layout (str | None): 'asc'表示照抄原ASC行写出、'blf'表示照抄原BLF对象写出（这时也在原字节的副本里改），
                None表示由帧字段生成（跨格式、CSV）。
        返回: 新的FrameBatch（没有帧被改时就是原batch）：帧字段换成改后的数据；同格式时字节缓冲换成改过的副本，其余不变。
        异常: DirectExportUnsupported为没有帧字段，或同格式写出时在原行、原对象里找不到这些数据字节。
        """
        return self.apply_group([batch], [analysis_ns], [output_ns], [layout])[0]

    def apply_group(self, batches: list, analysis_ns: list, output_ns: list, layouts: list, order: 'np.ndarray | None' = None,
                    files: 'np.ndarray | None' = None, state: 'dict | None' = None) -> list:
        """对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。

        参数:
            batches (list): FrameBatch列表（各段，与写出时的先后一一对应）；
            analysis_ns (list): 与batches一一对应的分析时间（int64纳秒数组）；
            output_ns (list): 与batches一一对应的写出时刻（int64纳秒数组）；
            layouts (list): 与batches一一对应的'asc'、'blf'或None（见apply_batch）；
            order (np.ndarray | None): 各段首尾相接后的写出先后（几个源文件的帧交错时由调用方给出）；None表示首尾相接就是先后；
            files (np.ndarray | None): 首尾相接后每帧所属的输出文件编号（int64；分开写出、切成几份时各文件不同）；None表示都写进同一个文件；
            state (dict | None): 这份导出的计数器接续状态（results.frame_protection.ProtectionSet.apply），调用方随导出保存、跨批传入；
                打开校正时必须给出。
        返回: 新的FrameBatch列表，与batches一一对应（某段没有帧被改时就是原来那一段）。
        异常: DirectExportUnsupported见apply_batch；ValueError为打开校正却没给state。
        先后: 每一段先套用改写（_apply_rows，与不校正时相同）；校正时把各段的候选帧按写出先后排成一串，交ProtectionSet.apply，
            再放回各段；最后按原来与改后的数据重建各段（同格式时只换变了的数据字节）。
        """
        import numpy as np
        if self.protection is not None and state is None:
            raise ValueError('correcting counters and checksums needs the counter state of the export')
        parts = [self._candidates(batch) for batch in batches]
        for part, analysis, output in zip(parts, analysis_ns, output_ns):
            if part is not None:
                rows = part['rows']
                part['final'] = self._apply_rows(part['channel'], part['frame_id'], part['extended'], part['fd'], part['original'],
                                                 part['lengths'], np.asarray(analysis)[rows], np.asarray(output)[rows])
        if self.protection is not None and any(part is not None for part in parts):
            self._protect(batches, parts, order, files, state)
        return [batch if part is None else self._rebuild(batch, part, layout) for batch, part, layout in zip(batches, parts, layouts)]

    def _protect(self, batches: list, parts: list, order: 'np.ndarray | None', files: 'np.ndarray | None', state: dict) -> None:
        """把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。

        参数: batches (list): 各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，已套用改写；None为这一段没有候选帧）；
            order (np.ndarray | None): 各段首尾相接后的写出先后，None表示首尾相接就是先后；
            files (np.ndarray | None): 首尾相接后每帧所属的输出文件编号，None表示都写进同一个文件；
            state (dict): 这份导出的计数器接续状态，在ProtectionSet.apply里更新。
        返回: None。异常: 无。
        """
        import numpy as np
        sizes = [len(batch) for batch in batches]
        offsets = np.concatenate([[0], np.cumsum(sizes)[:-1]]).astype(np.int64)
        # 每个候选帧在“首尾相接”里的位置；写出先后的名次由order的逆排列得到。
        places = np.concatenate([offsets[index] + part['rows'] for index, part in enumerate(parts) if part is not None])
        if order is None:
            rank = places
        else:
            inverse = np.empty(int(sum(sizes)), dtype=np.int64)
            inverse[np.asarray(order, dtype=np.int64)] = np.arange(int(sum(sizes)), dtype=np.int64)
            rank = inverse[places]
        sort = np.argsort(rank, kind='stable')
        joined = {key: np.concatenate([part[key] for part in parts if part is not None])[sort]
                  for key in ('channel', 'frame_id', 'extended', 'fd', 'original', 'final', 'lengths')}
        owners = np.zeros(places.size, dtype=np.int64) if files is None else np.asarray(files, dtype=np.int64)[places][sort]
        final = joined['final']
        self.protection.apply(joined['original'], final, joined['lengths'], joined['channel'], joined['frame_id'], joined['extended'],
                              joined['fd'], owners, state)
        # 放回各段：sort的逆排列给出每个候选帧在final里的行。
        back = np.empty(sort.size, dtype=np.int64)
        back[sort] = np.arange(sort.size, dtype=np.int64)
        start = 0
        for part in parts:
            if part is None:
                continue
            count = int(part['rows'].size)
            part['final'] = final[back[start:start + count]]
            start += count

    def _candidates(self, batch: 'FrameBatch') -> 'dict | None':
        """挑出一批帧里改写或校正用得上的帧，并把它们的数据排成(帧数, 64)的矩阵。

        参数: batch (FrameBatch): 一批帧。
        返回: None为没有帧可能被改；否则为dict：rows（候选帧在这一批里的行号）、channel、frame_id、extended、fd、lengths（各候选帧的数据字节数）、
            original（原数据(N, 64)，uint8）。
        异常: DirectExportUnsupported为没有帧字段。
        """
        import numpy as np
        from .channel_map import row_channels
        from .direct_frames import DirectExportUnsupported, EXTENDED_BIT, KIND_FD, KIND_DATA
        columns = batch.columns
        if columns is None:
            raise DirectExportUnsupported('editing frames needs the frame fields of every frame')
        count = len(batch)
        if not count:
            return None
        kind = batch.kind
        channel = np.asarray(row_channels(kind, columns)).astype(np.int64)
        frame_id = (columns.identifier & np.uint32(0x1FFFFFFF)).astype(np.int64)
        extended = (columns.identifier & np.uint32(EXTENDED_BIT)) != 0
        fd = kind == KIND_FD
        if fd.any():
            frame_id, extended = frame_id.copy(), extended.copy()
            for row in np.flatnonzero(fd).tolist():
                frame = columns.special[row]
                frame_id[row], extended[row] = frame.arbitration_id, bool(frame.is_extended_id)
        # 只看经典数据帧与CAN FD帧里通道、报文ID用得上的帧；其余帧（远程帧、错误帧、不相干的报文）原样不动。
        code = channel * (1 << 32) + frame_id
        wanted = np.array([item[0] * (1 << 32) + item[1] for item in self._ids], dtype=np.int64)
        rows = np.flatnonzero(np.isin(code, wanted) & ((kind == KIND_DATA) | fd))
        if not rows.size:
            return None
        # 数据排成(帧数, 64)的矩阵：经典帧取data列（DLC 9至15也只有8个字节），CAN FD帧从原帧取全部数据。
        lengths = np.minimum(columns.dlc[rows].astype(np.int64), 8)
        payloads = np.zeros((rows.size, MAX_BYTES), dtype=np.uint8)
        payloads[:, :8] = columns.data[rows]
        for place in np.flatnonzero(fd[rows]).tolist():
            data = bytes(columns.special[int(rows[place])].data)
            lengths[place] = len(data)
            payloads[place, :len(data)] = np.frombuffer(data, dtype=np.uint8)
        return {'rows': rows, 'channel': channel[rows], 'frame_id': frame_id[rows], 'extended': extended[rows], 'fd': fd[rows],
                'lengths': lengths, 'original': payloads}

    def _rebuild(self, batch: 'FrameBatch', part: dict, layout: 'str | None') -> 'FrameBatch':
        """按原来与改后的数据重建一批帧。

        参数: batch (FrameBatch): 原来的一批帧；part (dict): 这一批的候选帧（_candidates的结果，final为改后的数据）；
            layout (str | None): 见apply_batch。
        返回: 新的FrameBatch；没有帧的数据变了时就是原batch。
        异常: DirectExportUnsupported为同格式写出时在原行、原对象里找不到这些数据字节。
        """
        import numpy as np
        from dataclasses import replace
        from .direct_frames import FrameBatch, FrameColumns
        original, edited, lengths = part['original'], part['final'], part['lengths']
        changed = np.flatnonzero((edited != original).any(axis=1))
        if not changed.size:
            return batch
        columns = batch.columns
        rows = part['rows'][changed]
        new_data = edited[changed]
        fd = part['fd'][changed]
        # 帧字段：经典帧换data列（只有帧长以内的字节可能变），CAN FD帧换原帧对象里的数据。
        data = columns.data.copy()
        special = None if columns.special is None else columns.special.copy()
        data[rows[~fd]] = new_data[~fd, :8]
        for place in np.flatnonzero(fd).tolist():
            row = int(rows[place])
            special[row] = replace(special[row], data=bytes(new_data[place, :int(lengths[changed[place]])]))
        result = FrameColumns(columns.channel, columns.identifier, columns.flags, columns.dlc, data, special)
        # 同格式写出：在原块字节的副本里换数据字节（原缓冲只读，别的批次也可能共用它）。
        buffer = batch.buffer
        if layout is not None and buffer is not None:
            buffer = buffer.copy()
            old = original[changed]
            sizes = lengths[changed]
            if layout == 'asc':
                for place, row in enumerate(rows.tolist()):
                    size = int(sizes[place])
                    _patch_asc_line(buffer, int(batch.start[row]), int(batch.length[row]), bool(fd[place]),
                                    bytes(old[place, :size]), bytes(new_data[place, :size]))
            else:
                _patch_blf_objects(buffer, batch.start[rows], sizes, new_data)
        return FrameBatch(batch.stamp_ns, batch.kind, buffer=buffer, start=batch.start, length=batch.length, field=batch.field,
                          columns=result, origin=batch.origin, line=batch.line)

    def apply_frame(self, frame: 'LegacyRawFrame', channel: int, analysis_ns: int, output_ns: int, state: 'dict | None' = None,
                    file: int = 0) -> 'LegacyRawFrame':
        """逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。

        参数: frame (LegacyRawFrame): 原帧；channel (int): 写出时的通道（从1起，改号以后）；analysis_ns (int): 分析时间；
            output_ns (int): 写出时刻；state (dict | None): 这份导出的计数器接续状态（打开校正时必须给出，见apply_group）；
            file (int): 这一帧所属的输出文件编号（逐帧导出一次只写一个文件，省略为0）。
        返回: 改后的原帧（数据换了的新对象）；没有改写适用或数据没变时就是原对象。异常: ValueError为打开校正却没给state。
        """
        import numpy as np
        if frame.is_remote_frame or frame.is_error_frame or (channel, frame.arbitration_id) not in self._ids:
            return frame
        if self.protection is not None and state is None:
            raise ValueError('correcting counters and checksums needs the counter state of the export')
        data = bytes(frame.data)
        payload = np.zeros((1, MAX_BYTES), dtype=np.uint8)
        payload[0, :len(data)] = np.frombuffer(data, dtype=np.uint8)
        part = {'rows': np.zeros(1, dtype=np.int64), 'channel': np.array([channel], dtype=np.int64),
                'frame_id': np.array([frame.arbitration_id], dtype=np.int64), 'extended': np.array([bool(frame.is_extended_id)]),
                'fd': np.array([bool(frame.is_fd)]), 'lengths': np.array([len(data)], dtype=np.int64), 'original': payload}
        part['final'] = self._apply_rows(part['channel'], part['frame_id'], part['extended'], part['fd'], payload, part['lengths'],
                                         np.array([analysis_ns], dtype=np.int64), np.array([output_ns], dtype=np.int64))
        if self.protection is not None:
            self.protection.apply(payload, part['final'], part['lengths'], part['channel'], part['frame_id'], part['extended'],
                                  part['fd'], np.array([file], dtype=np.int64), state)
        new = bytes(part['final'][0, :len(data)])
        if new == data:
            return frame
        from dataclasses import replace
        return replace(frame, data=new)

    def _apply_rows(self, channel: 'np.ndarray', frame_id: 'np.ndarray', extended: 'np.ndarray', fd: 'np.ndarray', payloads: 'np.ndarray',
                    lengths: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray') -> 'np.ndarray':
        """对一组候选帧按种类分组、按列出的先后套用改写，累计计数。

        参数: channel (np.ndarray): 通道；frame_id (np.ndarray): 报文ID；extended (np.ndarray): 扩展帧标志；fd (np.ndarray): CAN FD标志；
            payloads (np.ndarray): 数据字节(N, 64)，帧长以外为原样或0（不会被改）；lengths (np.ndarray): 各帧的数据字节数；
            analysis_ns (np.ndarray): 分析时间；output_ns (np.ndarray): 写出时刻。
        返回: 改后的数据字节(N, 64)（新数组）。异常: 无。
        """
        import numpy as np
        result = payloads.copy()
        # 按（通道、报文ID、扩展帧、CAN FD）分组：同一种帧适用的改写相同；组内保持原来的先后。
        code = (channel.astype(np.int64) << 34) | (fd.astype(np.int64) << 33) | (extended.astype(np.int64) << 32) | frame_id.astype(np.int64)
        for value in np.unique(code).tolist():
            members = np.flatnonzero(code == value)
            entries = self._applicable(value >> 34, value & 0x1FFFFFFF, bool(value >> 32 & 1), bool(value >> 33 & 1))
            if not entries:
                continue
            block = result[members]
            size = lengths[members]
            applied = []
            for entry in entries:
                # 判断的先后与FrameEdit.apply相同（决定第22项）：时间段→帧长→only_if→多路复用分支；都通过的才改。
                stats = self.stats[entry.number]
                inside = _inside(analysis_ns[members], entry.intervals)
                stats.hit += int(inside.sum())
                edit = entry.edit
                short = inside & (size < edit.needed_bytes)
                rest = inside & ~short
                only = np.ones(members.size, dtype=bool)
                for byte, expected in edit.layout.only_if:
                    only &= (size > byte) & (block[:, byte] == expected)
                not_only = rest & ~only
                rest &= only
                branch = np.ones(members.size, dtype=bool)
                for signal, needed, _, ids in edit.selectors:
                    short |= rest & (size < needed)
                    rest &= size >= needed
                    branch &= np.isin(self._selector(signal, block), np.array(sorted(ids), dtype=np.int64))
                other = rest & ~branch
                rest &= branch
                stats.too_short += int(short.sum())
                stats.not_only_if += int(not_only.sum())
                stats.other_branch += int(other.sum())
                # 按帧长分批套用“原值与掩码取反相与，再或上写入的位”；套用前后字节相同的算“原值已相同”。
                if rest.any():
                    before = block.copy()
                    for length in np.unique(size[rest]).tolist():
                        chosen = rest & (size == length)
                        mask, bits = edit.byte_patch(int(length))
                        block[chosen, :length] = (block[chosen, :length] & ~mask) | bits
                    moved = rest & (block != before).any(axis=1)
                    stats.changed += int(moved.sum())
                    stats.unchanged += int((rest & ~moved).sum())
                    if moved.any():
                        times = output_ns[members][moved]
                        stats.first_ns = int(times[0]) if stats.first_ns is None else min(stats.first_ns, int(times[0]))
                        stats.last_ns = int(times[-1]) if stats.last_ns is None else max(stats.last_ns, int(times[-1]))
                applied.append((entry, rest))
            # 同一帧同一信号被几条改写命中：后面的为准，前面那条记为被覆盖。
            for position, (entry, rest) in enumerate(applied):
                later = np.zeros(members.size, dtype=bool)
                for other_entry, other_rest in applied[position + 1:]:
                    if other_entry.signal == entry.signal:
                        later |= other_rest
                self.stats[entry.number].overridden += int((rest & later).sum())
            result[members] = block
        return result

    def _selector(self, signal: 'cantools.database.can.Signal', block: 'np.ndarray') -> 'np.ndarray':
        """一组帧上多路选择信号的值（换算后取整，与cantools比多路编号的口径相同）。

        参数: signal (cantools.database.can.Signal): 选择信号；block (np.ndarray): 数据字节(N, 64)。
        返回: int64数组（帧长不够的帧上是无意义的值，调用方已按帧长去掉）。异常: cantools逐帧取值的错误原样传出。
        做法: 由选择信号单独造一条64字节的报文定义，借整批取值（sources.dbc_columns.MessageColumns.codes）取原始码；取不了时逐帧交cantools。
        """
        import numpy as np
        from ..sources.dbc_columns import MessageColumns
        if id(signal) not in self._tables:
            from cantools.database.can import Message
            self._tables[id(signal)] = (signal, MessageColumns(Message(0, 'selector', MAX_BYTES, [signal])))
        raw = self._tables[id(signal)][1].codes(block, signal.name)
        if raw is None:
            from cantools.database.utils import decode_data
            formats = _formats(signal, MAX_BYTES)[MAX_BYTES]
            raw = np.array([decode_data(row.tobytes(), MAX_BYTES, [signal], formats, False, False, False, False)[signal.name]
                            for row in block], dtype=np.float64)
        if signal.scale == 1 and signal.offset == 0:
            return raw.astype(np.int64)
        return np.trunc(raw.astype(np.float64) * signal.scale + signal.offset).astype(np.int64)

    def records(self) -> list:
        """各条改写的记录（转换记录与--json用）。

        参数: 无。
        返回: [{'edit': 第几条（从1起）, 'where': 配置位置, 'text': 说明, 'frames': EditStats.record()}, ...]；打开校正而这条改写的报文
            没写在protection里时另有'not_corrected'（这些报文的说明列表）。异常: 无。
        """
        result = []
        for number, (request, stats) in enumerate(zip(self.requests, self.stats)):
            record = {'edit': number + 1, 'where': request.where, 'text': request.text(number + 1), 'frames': stats.record()}
            # 打开校正而这条改写的报文没写在protection里（Q10）：注明这些报文的计数器、校验码保持原值。
            if self.protection is not None:
                missing = [text for text in self.protection.uncovered if any(text == _target_words(target) for target in request.field.targets)]
                if missing:
                    record['not_corrected'] = missing
            result.append(record)
        return result


def _target_words(target: 'FrameTarget') -> str:
    """一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。

    参数: target (FrameTarget): 帧目标。返回: 英文，例如'VCU1 (0x2AE) on channel 1'、'frames 0x7E8 on channel 1'。异常: 无。
    """
    from ..planning.frame_signals import frame_id_text
    name = f'{target.message} ({frame_id_text(target.frame_id)})' if target.message else f'frames {frame_id_text(target.frame_id)}'
    return f'{name} on channel {target.channel}'


def _inside(times: 'np.ndarray', intervals: tuple) -> 'np.ndarray':
    """哪些帧落在改写的时间段里（起点包含、终点不含；几段之间取并）。

    参数: times (np.ndarray): 分析时间；intervals (tuple): ((起点或None, 终点或None), ...)，空元组表示不限。
    返回: bool数组。异常: 无。
    """
    import numpy as np
    if not intervals:
        return np.ones(times.size, dtype=bool)
    result = np.zeros(times.size, dtype=bool)
    for lower, upper in intervals:
        part = np.ones(times.size, dtype=bool)
        if lower is not None:
            part &= times >= lower
        if upper is not None:
            part &= times < upper
        result |= part
    return result


_TOKEN = re.compile(rb'[^ \t\r\n]+')  # ASC行里的一个字段（空白分隔）。
_HEX_DIGITS = frozenset(b'0123456789abcdefABCDEF')


def _patch_asc_line(buffer: 'np.ndarray', start: int, length: int, fd: bool, old: bytes, new: bytes) -> None:
    """在ASC行的字节里只替换变了的数据字节的两个十六进制字符，大小写照原行（原位修改buffer）。

    参数: buffer (np.ndarray): 可写的uint8字节缓冲；start (int): 这一行在buffer里的起点；length (int): 这一行的字节数；
        fd (bool): 是不是CAN FD行；old (bytes): 原来的数据字节；new (bytes): 改后的数据字节（与old等长）。
    返回: None。异常: DirectExportUnsupported为在行里找不到这些数据字节（行的写法与预期不同）。
    数据字节的位置: 经典帧行是“时间 通道 ID 方向 d DLC 数据…”，数据从第7个字段起；CAN FD行是“时间 CANFD 通道 方向 ID [名字] BRS ESI
        DLC 数据长度 数据…”，数据接在数据长度之后。找到后核对这些字段就是原来的数据，才替换。
    大小写: 行里数据字节含小写字母时写小写，含大写字母时写大写；数据里没有字母时照ID的大小写，ID也没有字母时写大写（ASC的常见写法）。
    """
    from .direct_frames import DirectExportUnsupported
    line = bytes(buffer[start:start + length])
    tokens = [(match.start(), match.end()) for match in _TOKEN.finditer(line)]
    text = lambda index: line[tokens[index][0]:tokens[index][1]]
    first = None
    if fd:
        if len(tokens) > 1 and text(1) == b'CANFD':
            for index in (5, 6):
                if index + 3 < len(tokens) and text(index) in (b'0', b'1') and text(index + 1) in (b'0', b'1') \
                        and len(text(index + 2)) == 1 and text(index + 2)[0] in _HEX_DIGITS and text(index + 3).isdigit() \
                        and int(text(index + 3)) == len(old):
                    first, identifier = index + 4, text(4)
                    break
    elif len(tokens) > 5 and text(4) == b'd':
        first, identifier = 6, text(2)
    found = None if first is None else [text(index) for index in range(first, min(first + len(old), len(tokens)))]
    if (found is None or len(found) != len(old)
            or any(len(item) != 2 or not set(item) <= _HEX_DIGITS or int(item, 16) != value for item, value in zip(found, old))):
        raise DirectExportUnsupported('an edited ASC line does not have its data bytes where they were expected')
    letters = b''.join(found)
    if any(char in b'abcdef' for char in letters):
        lower = True
    elif any(char in b'ABCDEF' for char in letters):
        lower = False
    else:
        lower = any(char in b'abcdef' for char in identifier)
    for offset, (before, after) in enumerate(zip(old, new)):
        if before != after:
            position = start + tokens[first + offset][0]
            buffer[position:position + 2] = list((f'{after:02x}' if lower else f'{after:02X}').encode('ascii'))


_BLF_DATA = {1: 8, 86: 8, 100: 20, 101: 40}  # BLF报文对象类型→数据字节在对象内容里的位置（对象头之后）。
_BLF_HEADER = {1: 32, 2: 40}  # 对象头版本→对象头长（与读取库相同，按版本定）。


def _patch_blf_objects(buffer: 'np.ndarray', start: 'np.ndarray', lengths: 'np.ndarray', data: 'np.ndarray') -> None:
    """在BLF报文对象的字节里换数据字节（原位修改buffer），对象类型、标志、其余字节不动。

    参数: buffer (np.ndarray): 可写的uint8字节缓冲；start (np.ndarray): 各对象在buffer里的起点（int64）；
        lengths (np.ndarray): 各帧的数据字节数；data (np.ndarray): 改后的数据字节(N, 64)。
    返回: None。异常: DirectExportUnsupported为对象类型或对象头版本不认识。
    数据的位置: 对象头之后，经典帧对象（类型1、86）第8字节起，CAN FD对象类型100第20字节起、类型101第40字节起；只写帧长以内的字节。
    """
    import numpy as np
    from .direct_frames import DirectExportUnsupported
    version = buffer[start + 6].astype(np.int64) | (buffer[start + 7].astype(np.int64) << 8)
    kind = (buffer[start + 12].astype(np.int64) | (buffer[start + 13].astype(np.int64) << 8)
            | (buffer[start + 14].astype(np.int64) << 16) | (buffer[start + 15].astype(np.int64) << 24))
    if not np.isin(version, list(_BLF_HEADER)).all() or not np.isin(kind, list(_BLF_DATA)).all():
        raise DirectExportUnsupported('an edited BLF object has a type or header version that cannot be edited')
    header = np.where(version == 1, _BLF_HEADER[1], _BLF_HEADER[2])
    offset = np.select([kind == 100, kind == 101], [_BLF_DATA[100], _BLF_DATA[101]], _BLF_DATA[1])
    at = start + header + offset
    for byte in range(int(lengths.max(initial=0))):
        inside = byte < lengths
        buffer[at[inside] + byte] = data[inside, byte]
