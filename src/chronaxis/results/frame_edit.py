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
       when的起止在分析运行时取得（execution.record_exports），换成FrameEditSet的时间范围；不收ranges。取值来源与转换配置相同（CAN-TOOLS-04/D1）：
       值、取值表、取值文件、波形、相加相乘都能写；写signal时文字取自信号定义里的choices；origin: activity从包含这一帧的那次活动或片段的开始算起。
    7. 计数器与校验码的校正（C3）：FrameEditSet带ProtectionSet（results.frame_protection）时，apply_group先套用改写，
       再把各段的候选帧按写出先后排成一串交它校正（计数器按输出文件接续），最后放回各段；逐帧路径apply_frame同样先改写再校正。
    8. 按取值表改写（CAN-TOOLS-04/A1至A3）：一条改写写points代替value或raw时，由results.frame_edit_points按每帧的写出时刻
       （origin为range时减去所在时间段起点的写出时刻）取值；这里只负责读配置时分派、给出秒数的起点（这次写出的日期行）与时间段、合并计数。
       定值改写的路径不变。写table代替field时（A4），取值文件里取用的每一列由results.frame_edit_table读成一条改写。
    9. 按位定位的状态（CAN-TOOLS-04/B2）：field写bits的改写可以写choices（[[码, 文字], ...]），with_choices核对后放进位版式的取值表，
       之后value与points里的文字、说明里“文字 (code 码)”的写法都与DBC取值表的信号相同。
    10. 字节串（CAN-TOOLS-04/B3）：field写bits的byte与byte_count时，raw、points的值与取值文件的格子可以写成一串字节（'AA BB CC'），
       按帧里的先后原样放进去，不涉及字节序；超过8个字节（最多64）的位置只能这样写。_writes_bytes看值的写法定下这一段当作数还是字节串，
       之后位版式的is_bytes为True，掩码与写入的位直接由字节得到，不经过cantools。
    11. 内置波形（CAN-TOOLS-04/C1）：一条改写写wave代替value、raw、points时，由results.frame_edit_wave按每帧的写出时刻算值，时刻的
       起点与取值表相同。噪声（type: noise）每帧用掉随机数，要按这份导出的写出先后取：FrameEditSet先把各段的候选帧按写出先后排成一串再套用，
       随机数发生器放在这份导出的接续状态（state）里，所以与一次读多少帧、逐帧还是整批无关。
    12. 相加、相乘（CAN-TOOLS-04/C2）：apply写add或multiply时，由results.frame_edit_apply读出帧里当前的值，与取到的值合成后写回。
       同一个位置的几条改写按列出的先后逐条作用，后一条看到的是前一条改完的内容；后一条是替换（set）时才把前一条记为被覆盖。
    13. 取自信号或派生量（CAN-TOOLS-04/D2，只在分析配置里）：一条改写写from代替value、raw、points、wave时，由results.frame_edit_from换单位、
       查文字、换成码；各帧那一刻的值由FrameEditSet的values按分析时间查出（execution.record_edit_values在分析的同一次读取里记下）。
    14. 值写成原始码（CAN-TOOLS-04/B4）：一条改写写values: raw时，由results.frame_edit_codes把位版式换成系数1、偏移0、没有单位、范围与取值表的样子，
       其余照旧；值就是码的地方还可以写'0x…'、'0b…'，按位的样子读成码。
现状（C3）: 转换配置与分析配置里的改写都已接上；打开fix_counter_checksum时按protection校正计数器与校验码，没打开时保持原值。
约束: 只读DBC定义，不读报文文件；不改不属于目标信号的任何一位。
"""

from dataclasses import dataclass, field as dataclass_field, replace
from fractions import Fraction
from math import floor, isfinite
from pathlib import Path
import re

from ..planning.checks import PlanValidationError, object_at

_POINT_OPTIONS = ('connect', 'outside', 'overflow', 'origin', 'repeat', 'period')  # 取值表的选项，只能与points一起写（CAN-TOOLS-04/A1、A3）。
_EDIT_KEYS = ('field', 'choices', 'value', 'raw', 'points', 'wave', 'values', 'apply', *_POINT_OPTIONS, 'ranges')  # 转换配置里一条改写可写的键（field必填）。
_WAVE_OPTIONS = ('overflow', 'origin')  # _POINT_OPTIONS里也能与wave一起写的（CAN-TOOLS-04/C1）。
_TABLE_KEYS = ('table', 'columns', 'signals', 'values', 'apply', *_POINT_OPTIONS, 'ranges')  # 写取值文件时可写的键（table必填，CAN-TOOLS-04/A4）。
_ANALYSIS_KEYS = ('field', 'signal', *_EDIT_KEYS[1:-1], 'from', 'when')  # 分析配置里一条改写可写的键（field与signal二选一）：没有ranges，多from与when。
_ANALYSIS_TABLE_KEYS = (*_TABLE_KEYS[:-1], 'when')  # 分析配置里写取值文件时可写的键（table必填）。
_ORIGIN_CHOICES = {False: ('file', 'range'), True: ('file', 'activity')}  # origin可写的值：转换配置（False）与分析配置（True）。
NEVER = ((0, 0),)  # 一帧也不改的时间范围（when指的规则一次活动也没有、窗口一个片段也没有时）。
MAX_BYTES = 64  # CAN FD一帧最多64个数据字节；FrameEdit按帧长0至64各有一项。

CHANGED = 'changed'  # 命中并改了：至少一位变化。
UNCHANGED = 'unchanged'  # 命中但原值已经等于目标值，帧不变（不算改了）。
TOO_SHORT = 'too_short'  # 帧比信号（或多路复用的选择信号）所占的字节短：不改、不补长。
OTHER_BRANCH = 'other_branch'  # 多路复用的选择信号不是这个信号的分支：这一帧没有这个信号，不改。
NOT_ONLY_IF = 'not_only_if'  # 位段写了only_if而这一帧不满足：不改。
OUTCOMES = (CHANGED, UNCHANGED, TOO_SHORT, OTHER_BRANCH, NOT_ONLY_IF)  # apply可能给出的全部结果名。
_WHOLE_TEXT = re.compile(r'-?(?:0|[1-9][0-9]*)')  # raw可写的十进制整数文字，可带负号；十六进制、二进制见results.frame_edit_codes。


@dataclass(frozen=True)
class FrameEdit:
    """一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。

    不变量: patches有65项，下标是帧长（数据字节数）；帧长小于needed_bytes的项为None，其余为(掩码, 写入的位)两个整数，
    以big-endian整数表示整帧（第0字节在最高位），写入的位都在掩码之内。
    """

    layout: 'SignalLayout'  # 信号的位版式（planning.frame_signals.SignalLayout）。
    code: 'int | float | bytes'  # 写进帧里的原始码；IEEE浮点信号为写入的浮点数（换算前）；字节串为那几个字节。
    written: 'int | float | bytes'  # 帧里实际的物理值，按cantools把写好的位解回来得到（浮点信号即单精度或双精度舍入后的值）；字节串与code相同。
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

    @property
    def mask(self) -> int:
        """信号在64字节帧里所占的位（各帧长下位置相同）。参数: 无。返回: big-endian整数，第0字节在最高位。异常: 无。"""
        return self.patches[MAX_BYTES][0]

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
            浮点信号另写实际写入的值，例如'set to 0.1 = float32 0.1 (written as 0.10000000149011612), bytes 0-3, little_endian, float32'；
            字节串写出那几个字节，例如'set to 11 22 33'。
        异常: 无。
        """
        if self.layout.is_bytes:
            from ..sources.bit_fields import bytes_text
            return 'set to ' + bytes_text(self.code) + (', ' + self.layout.place_text() if place else '')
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

    value、raw、points、wave、taken恰有一个不是None；encoded与field.targets一一对应；ranges为空表示改整个文件。
    """

    where: str  # 这一条在配置里的位置，例如'$.outputs.can_frames.edits[0]'。
    field: 'SignalField'  # 要改的信号查到的结果（planning.frame_signals.SignalField）。
    value: 'int | float | str | None'  # 写入的物理值或取值表文字；写raw或points时为None。
    raw: 'int | float | str | None'  # 写入的原始码；写value或points时为None。
    ranges: tuple  # 只改这些时间段里的帧：can_convert_ranges.RangeRequest元组；空元组表示不限。
    encoded: tuple = ()  # FrameEdit元组（写points时为results.frame_edit_points.PointsEdit，写wave时为results.frame_edit_wave.WaveEdit，写from时为results.frame_edit_from.FromEdit，定值相加、相乘时为results.frame_edit_apply.ValueEdit），与field.targets一一对应（各通道的DBC可以不同，码也可能不同）。
    when: 'tuple | None' = None  # 分析配置里的条件：('rule', 规则名)或('window', 窗口名)；None表示改整个文件。
    points: 'ValuePoints | None' = None  # 取值表（results.frame_edit_points.ValuePoints）；写value或raw时为None。
    table: 'EditTable | None' = None  # 取值文件（results.frame_edit_table.EditTable）；同一条配置里各列的改写共用一个，不是写table的为None。
    wave: 'Wave | None' = None  # 内置波形（results.frame_edit_wave.Wave）；不是写wave的为None。
    apply: str = 'set'  # 怎样作用在帧里的值上：'set'替换，'add'相加，'multiply'相乘（results.frame_edit_apply）。
    taken: 'SignalValue | None' = None  # 取自哪个信号或派生量（results.frame_edit_from.SignalValue）；不是写from的为None。

    @property
    def varying(self) -> 'ValuePoints | Wave | SignalValue | None':
        """随时间变化的取值来源：取值表、波形或信号，都有origin、dated、moments。参数: 无。返回: 定值改写为None。异常: 无。"""
        return next((item for item in (self.points, self.wave, self.taken) if item is not None), None)

    def text(self, number: int) -> str:
        """写一句这条改写的说明（检查结果的摘要用）。

        参数: number (int): 第几条改写（从1起）。
        返回: 英文，例如'edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0),
            bytes 0-1, little_endian, unsigned'；几种帧的码不同时逐种写出。写points、wave时说明取值来源（见ValuePoints.text、Wave.text）。
        异常: 无。
        """
        count = len(self.ranges)
        tail = f', {count} time range' + ('s' if count > 1 else '') if count else ''
        if self.when is not None:
            tail += f'; when {self.when[0]} {self.when[1]}'
        # 定值替换的说明里已经写出码；其余来源在这里注明值是原始码。
        if any(item.layout.physical is not None for item in self.encoded):
            tail = ', values are raw codes' + tail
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
    derived: tuple = ()  # 派生量名，按配置里的先后。
    value: 'Callable[[str, str], StaticExpression] | None' = None  # 把一个信号或派生量的名字编译成表达式（名字, 配置里的位置），from用（CAN-TOOLS-04/D2）。


def read_edits(value: object, where: str, dbcs: 'DbcChannels', context: 'EditContext | None' = None, base: 'Path | None' = None,
               budget: 'ResourceBudget | None' = None) -> tuple:
    """核对outputs.can_frames.edits，并把每条编成FrameEdit。

    参数:
        value (object): 配置里edits的值，应是至少一项的列表。
        where (str): edits在配置里的位置，例如'$.outputs.can_frames.edits'。
        dbcs (DbcChannels): 来源里各通道的DBC；没写dbc_by_channel时为空（这时只能用位段）。
        context (EditContext | None): 分析配置时给出（可写signal与when，不收ranges）；转换配置为None（可写ranges，不收when）。
        base (Path | None): 取值文件（table）相对路径的基准目录（配置文件所在的目录）；None为当前目录。
        budget (ResourceBudget | None): 取值文件的点计入它的内存额度；None时按省略execution.memory_budget_bytes的额度。
    返回: EditRequest元组，按列出的先后；写table的一条按取用的列成为几条，接在原来的位置。
    异常: PlanValidationError为edits不是非空列表、某条不是对象、有不认识的键、转换配置写了when或分析配置写了ranges、
        value、raw、points、wave、from不是恰写一个、from的名字或写法不对（见results.frame_edit_from）、origin在这种配置里不能写或缺少它要的when、ranges（见_check_origin）、没写points却写了它的选项、波形写法不对（见results.frame_edit_wave）、
        apply写法不对或与文字、字节串、raw同写（见results.frame_edit_apply）、values写法不对或值该写码时写了文字、该写物理值时写了码（见results.frame_edit_codes）、choices写法不对或field不是按位定位（见with_choices）、
        按位定位的位置没写choices却写了文字、field与signal都写或都没写、
        signal不是这个来源里定义的信号或写有conversion、when引用的规则或窗口不存在、
        field查不到（见planning.frame_signals.resolve_signal_field）、ranges写法不对，
        写入值换不成原始码（见encode_edit、results.frame_edit_points），取值文件写法不对（见results.frame_edit_table），
        或不同信号的位重叠（见check_overlaps）。
    """
    from ..planning.frame_signals import resolve_signal_field
    from ..sources.bit_fields import looks_like_bytes
    from .frame_edit_apply import check_numbers, encode_value, read_apply
    from .frame_edit_codes import code_points, code_value, codes_field, read_values
    from .frame_edit_from import check_from_keys, encode_from, read_from, with_unit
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
        if type(item) is dict and 'from' in item:
            check_from_keys(item, path, context is not None)
        if type(item) is dict:
            _check_origin(item, path, context is not None)
        if type(item) is dict and any(key in item for key in ('table', 'columns', 'signals')):
            item = _table_item(item, path, context is not None)
            if budget is None:
                from .budget import ResourceBudget
                budget = ResourceBudget()
            from .frame_edit_table import read_table_edits
            ranges = _ranges(item, path)
            if item.get('origin') == 'range':
                _check_range_starts(ranges, path)
            when = _when(item['when'], context, path + '.when') if 'when' in item else None
            result += read_table_edits(item, path, ranges, dbcs, base or Path.cwd(), budget, when)
            continue
        if context is None:
            item = object_at(item, path, ('field',), (*_EDIT_KEYS[1:], 'table', 'columns', 'signals'))
        else:
            item = object_at(item, path, (), (*_ANALYSIS_KEYS, 'table', 'columns', 'signals'))
            if ('field' in item) == ('signal' in item):
                raise PlanValidationError(path, 'write signal (a signal defined in signals) or field (a position in the frame), not both and not neither',
                                          'missing_field' if 'field' not in item else 'invalid_config')
        if 'value' in item and 'raw' in item:
            raise PlanValidationError(path + '.raw', 'write value (a physical value or a value-table text) or raw (the code), not both')
        apply, codes = read_apply(item, path), read_values(item, path)
        # 这条改写在摘要里的序号：前面已有的各条（取值文件展开的也算）之后的下一个。
        wave = _wave(item, path, len(result) + 1) if 'wave' in item else None
        taken = read_from(item, path, context, apply) if 'from' in item else None
        points = _points(item, path) if wave is None and taken is None else None
        source = next((entry for entry in (points, wave, taken) if entry is not None), None)
        if source is None and 'value' not in item and 'raw' not in item:
            raise PlanValidationError(path, 'write value (a physical value or a value-table text) or raw (the code), or points (values that change over time), '
                                      'or wave (a built-in waveform)' + ('' if context is None else ', or from (the value of a signal or derived item)'), 'missing_field', hint='for example value: 400, or raw: 0x0FA0, or points: [[2, 350], [6, 420]]')
        # 写了键却没写值（YAML里“value:”后面空着）与没写同样不知道要写什么，单独指出。
        key = 'value' if 'value' in item else 'raw'
        if source is None and item[key] is None:
            raise PlanValidationError(f'{path}.{key}', f'{key} is empty; write what to put in the frames, for example '
                                      + ('value: 400' if key == 'value' else 'raw: 0x0FA0'))
        if 'signal' in item:
            field = _signal_field(item['signal'], context, dbcs, path + '.signal')
        else:
            field = resolve_signal_field(item['field'], dbcs, path + '.field', _writes_bytes(item, points, path))
        if looks_like_bytes(item.get('raw')) and not field.targets[0].layout.is_bytes:
            instead = 'field with bits instead of signal' if 'signal' in item else 'bits instead of signal in field'
            raise PlanValidationError(path + '.raw', f'{item["raw"]!r} is a byte string, which is only used with a position given by byte and byte_count',
                                      hint=f'write raw as a whole number, or write {instead}, for example bits: {{byte: 2, byte_count: 3}}')
        if points is not None and field.targets[0].layout.is_bytes:
            points = replace(points, strings=True)
        if 'choices' in item and 'signal' in item:
            raise PlanValidationError(path + '.choices', f'choices goes with field; with signal, the texts come from the choices of signal {item["signal"]} in signals',
                                      hint='delete choices here, and write them in the definition of the signal')
        if 'choices' in item:
            field = with_choices(field, item['choices'], path + '.choices')
        elif taken is not None and not codes:
            # 位置本身没有单位、而signals里给这个信号写了单位时，按那个单位换算。
            field = with_unit(field, context.signals[item['signal']] if 'signal' in item else None)
        field = codes_field(field) if codes else field
        # 十六进制、二进制文字按每种帧的位数各读一次：不同通道可以配不同的DBC。
        fixed = tuple(code_value(target.layout, item.get('value'), apply, path) for target in field.targets)
        tables = tuple(code_points(target.layout, points, apply) for target in field.targets)
        points = tables[0]
        if 'choices' not in item:
            _check_texts(field, fixed[0], points, path, item.get('signal'))
        check_numbers(apply, field.targets[0].layout, fixed[0], points, path)
        ranges = _ranges(item, path)
        if source is not None and source.origin == 'range':
            _check_range_starts(ranges, path)
        when = _when(item['when'], context, path + '.when') if 'when' in item else None
        # 每种帧各编一次：不同通道可以配不同的DBC，同名信号的系数、位置可能不同。
        if points is not None:
            from .frame_edit_points import encode_points
            encoded = tuple(encode_points(target.layout, table, path, target.message, apply) for target, table in zip(field.targets, tables))
        elif wave is not None:
            from .frame_edit_wave import encode_wave
            encoded = tuple(encode_wave(target.layout, wave, path, target.message, apply) for target in field.targets)
        elif taken is not None:
            encoded = tuple(encode_from(target.layout, taken, path, target.message, apply) for target in field.targets)
        elif apply != 'set':
            from .frame_edit_points import read_options
            overflow = read_options(item, path)['overflow']
            encoded = tuple(encode_value(target.layout, number, apply, overflow, path, target.message) for target, number in zip(field.targets, fixed))
        else:
            encoded = tuple(encode_edit(target.layout, value=number, raw=item.get('raw'), where=path, message=target.message)
                            for target, number in zip(field.targets, fixed))
        result.append(EditRequest(path, field, item.get('value'), item.get('raw'), ranges, encoded, when, points, wave=wave, apply=apply, taken=taken))
    check_overlaps(result)
    return tuple(result)


def _writes_bytes(item: dict, points: 'ValuePoints | None', path: str) -> 'bool | None':
    """一条写field的改写是不是把值写成字节串（CAN-TOOLS-04/B3），据此定下bits指的一段当作数还是字节串。

    参数: item (dict): 这一条改写（键已核对过）；points (ValuePoints | None): 它的取值表，没写时为None；path (str): 它在配置里的位置。
    返回: True为写成字节串；None为没有（这时超过8个字节的位置仍是字节串），见planning.frame_signals.resolve_signal_field的as_bytes。
    异常: PlanValidationError为按位定位的位置把字节串写在value里（该写在raw里），或写成字节串又写了choices（字节串不经过码，choices没有意义）。
        写得对不对在编码时核对。
    """
    from ..sources.bit_fields import looks_like_bytes
    if looks_like_bytes(item.get('value')) and 'choices' not in item and type(item['field']) is dict and 'bits' in item['field']:
        raise PlanValidationError(path + '.value', f'{item["value"]!r} is a byte string; bytes are written with raw, not value', hint=f'write raw: {item["value"]!r}')
    texts = [item['raw']] if 'raw' in item else list(points.labels) if points is not None else []
    # choices里本来就有的文字按状态文字读，不当作字节串。
    pairs = item.get('choices') if type(item.get('choices')) in (list, tuple) and 'raw' not in item else ()
    listed = [pair[1] for pair in pairs if type(pair) in (list, tuple) and len(pair) == 2]
    if not any(looks_like_bytes(text) and text not in listed for text in texts):
        return None
    if 'choices' in item:
        raise PlanValidationError(path + '.choices', 'choices gives texts to codes, but the values of this edit are byte strings, which are written as they are',
                                  hint='delete choices, or write numbers or texts from choices as values')
    return True


def with_choices(field: 'SignalField', value: object, where: str) -> 'SignalField':
    """核对choices（按位定位的状态各码的文字，CAN-TOOLS-04/B2），放进这个位置的位版式。

    参数: field (SignalField): 按位定位的位置；value (object): 配置里choices的值，写法与分析配置里信号的choices相同：[[码, 文字], ...]；
        where (str): choices在配置里的位置，例如'$.outputs.can_frames.edits[0].choices'。
    返回: 新的SignalField，位版式的choices就是这里写的各项，先后不变。
    异常: PlanValidationError为field写的是DBC信号（它的文字来自DBC的取值表）或超过8个字节的字节串位置（没有码）、不是非空列表、某一项不是两个元素、码不是整数或这个位置放不下、
        文字为空或不是文字、码重复、文字重复。
    说明: 码是原始码，不按factor、offset换算，与DBC取值表相同。这里写的文字只用来换成码，不像DBC取值表那样从“Invalid”这类文字认出无效码。
    """
    if field.targets[0].layout.bits is None:
        raise PlanValidationError(where, 'choices is only used with a position given by bits; the texts of a DBC signal come from its value table in the DBC',
                                  hint='delete choices, or write bits instead of signal in field')
    if field.targets[0].layout.is_bytes:
        raise PlanValidationError(where, f'choices gives texts to codes, but {field.targets[0].layout.bits.byte_count} bytes are not a number, so they have no code',
                                  hint='delete choices and write the values as bytes')
    if type(value) not in (list, tuple) or not value:
        raise PlanValidationError(where, 'must be a list of pairs [code, text], for example choices: [[0, Idle], [1, Charging]]')
    # 按位定位的位置只有一种帧，所以只有一个位版式。
    layout = field.targets[0].layout
    low, high = _code_range(layout)
    codes, texts = {}, {}
    for index, pair in enumerate(value):
        place = f'{where}[{index}]'
        if type(pair) not in (list, tuple) or len(pair) != 2:
            raise PlanValidationError(place, 'must be a pair [code, text]', hint='for example [1, Charging]')
        code, text = pair
        # 布尔值不算整数；1.5这样的码没有对应的位。
        if type(code) is not int:
            raise PlanValidationError(place, f'the code must be a whole number, and {code!r} is not', hint='for example [1, Charging]')
        if not low <= code <= high:
            kind = 'signed' if layout.signed else 'unsigned'
            raise PlanValidationError(place, f'code {code} does not fit in the {layout.length} bits of this position ({kind}, codes {low} to {high})',
                                      hint='correct the code, or correct bits')
        if type(text) is not str or not text.strip():
            raise PlanValidationError(place, f'code {code} needs a text that is not empty', hint=f'for example [{code}, Charging]; put a text such as true or 12 in quotes')
        # 码与文字一一对应：同一个码两段文字时说明里不知道写哪个，同一段文字两个码时不知道写进哪个。
        if code in codes:
            raise PlanValidationError(place, f'code {code} is already used for {codes[code]}', hint='write each code once')
        if text in texts:
            raise PlanValidationError(place, f'the text {text} is already used for code {texts[text]}', hint='give each code its own text')
        codes[code], texts[text] = text, code
    layout = replace(layout, choices=tuple(codes.items()))
    return replace(field, targets=tuple(replace(target, layout=layout) for target in field.targets))


def _check_origin(item: dict, path: str, analysis: bool) -> None:
    """核对origin在这种配置里能不能写，以及它要的另一项写了没有（CAN-TOOLS-04/D1）。

    参数: item (dict): 这一条改写；path (str): 它在配置里的位置；analysis (bool): True为分析配置，False为转换配置。
    返回: None。异常: PlanValidationError为不认识的值；转换配置写了activity（没有规则）；分析配置写了range（没有ranges），或写了activity却没写when。
        转换配置的range要有ranges，由_check_range_starts核对。
    """
    origin, where, allowed = item.get('origin', 'file'), path + '.origin', _ORIGIN_CHOICES[analysis]
    if origin == 'activity' and not analysis:
        raise PlanValidationError(where, 'activity counts time from the start of each activity of a rule, and a conversion config has no rules',
                                  hint='write origin: range and ranges to count from given times, or leave origin out to count from the start of the file')
    if origin == 'range' and analysis:
        raise PlanValidationError(where, 'range counts time from the start of each of the ranges of an edit, and an analysis config has no ranges',
                                  hint='write origin: activity and when: {rule: its name} to count from the start of each activity, '
                                  'or leave origin out to count from the start of the file')
    if type(origin) is not str or origin not in allowed:
        raise PlanValidationError(where, 'must be ' + ' or '.join(allowed))
    if origin == 'activity' and 'when' not in item:
        raise PlanValidationError(where, 'origin: activity counts time from the start of each activity, but this edit has no when that says which activities', 'missing_field',
                                  hint='write when: {rule: its name} or when: {window: its name}, or leave origin out to count from the start of the file')


def _check_texts(field: 'SignalField', value: object, points: 'ValuePoints | None', path: str, named: 'str | None' = None) -> None:
    """没写choices时，核对按位定位的改写没有写文字（CAN-TOOLS-04/B2）。

    参数: field (SignalField): 要改的信号；value (object): 配置里value的值，没写时为None；points (ValuePoints | None): 取值表，没写时为None；
        path (str): 这一条改写在配置里的位置；named (str | None): 分析配置里signal写的信号名，写field时为None。
    返回: None。DBC信号不在这里查，文字由_label_code按DBC的取值表核对；字节串在编码时核对。
    异常: PlanValidationError为按位定位的位置写了文字（报在value，或文字第一次出现的那个点），提示写choices或写数。
    """
    layout = field.targets[0].layout
    if layout.bits is None or layout.is_bytes or layout.choices:
        return
    owner, place = ('this edit', 'this edit') if named is None else (f'signal {named}', f'signal {named} in signals')
    reason = f'is a text, but {owner} has no choices that say which code it stands for'
    advice = f'add choices to {place}, for example choices: [[0, Idle], [1, Charging]], or write a number'
    if type(value) is str:
        raise PlanValidationError(path + '.value', f'{value!r} {reason}', hint=advice)
    if points is not None and points.labels:
        first = points.marks.tolist().index(0)  # 序号按第一次出现的先后，所以序号0就是最早的文字。
        raise points.error(first, f'{points.labels[0]!r} {reason}', advice)


def _ranges(item: dict, path: str) -> tuple:
    """读一条改写的时间段。

    参数: item (dict): 这一条改写；path (str): 它在配置里的位置。返回: can_convert_ranges.RangeRequest元组；没写ranges时为空元组。
    异常: PlanValidationError为不是非空列表、写了段名，或某一段写法不对。
    """
    from ..can_convert_ranges import parse_range
    if 'ranges' not in item:
        return ()
    entries = item['ranges']
    if type(entries) is not list or not entries:
        raise PlanValidationError(path + '.ranges', 'must be a list of time ranges, each with start and end; leave ranges out to edit the whole file')
    ranges = tuple(parse_range(entry, f'{path}.ranges[{number}]') for number, entry in enumerate(entries))
    named = next((entry for entry in ranges if entry.name is not None), None)
    if named is not None:
        raise PlanValidationError(named.where + '.name', 'the time ranges of an edit have no name; delete name')
    return ranges


def _table_item(item: dict, path: str, analysis: bool) -> dict:
    """核对写了取值文件（table）的一条改写有哪些键（CAN-TOOLS-04/A4）。

    参数: item (dict): 这一条改写，写了table、columns、signals中的至少一个；path (str): 它在配置里的位置；analysis (bool): True为分析配置
        （可写when，没有ranges）。返回: 原来的item。
    异常: PlanValidationError为没写table却写了columns或signals、与field、signal、value、raw、points、wave同写、choices没写在signals的那一项里，或有不认识的键。
    """
    if 'table' not in item:
        alone = 'columns' if 'columns' in item else 'signals'
        raise PlanValidationError(f'{path}.{alone}', f'{alone} is only used with table (a file with the values)', hint=f'write table, or delete {alone}')
    both = next((key for key in ('field', 'signal', 'value', 'raw', 'points', 'wave') if key in item), None)
    if both is not None:
        raise PlanValidationError(f'{path}.{both}', f'write table without {both}: the column headers of the table say which signals are edited, and the cells hold the values',
                                  hint=f'delete {both}, or write it in an edit of its own')
    if 'choices' in item:
        raise PlanValidationError(path + '.choices', 'with table, choices belongs to the signals entry of its column',
                                  hint='move it there, for example signals: [{name: mode, channel: 1, frame_id: 0x1E5, bits: {byte: 4}, choices: [[0, Idle], [1, Charging]]}]')
    return object_at(item, path, ('table',), (_ANALYSIS_TABLE_KEYS if analysis else _TABLE_KEYS)[1:])


def _points(item: dict, path: str) -> 'ValuePoints | None':
    """取出一条改写里的取值表（CAN-TOOLS-04/A1），核对它没有与定值同写、它的选项没有单独出现。

    参数: item (dict): 这一条改写（键已核对过）；path (str): 这一条改写在配置里的位置。
    返回: ValuePoints；没写points时为None。
    异常: PlanValidationError为points与value或raw同写、没写points却写了它的选项（_POINT_OPTIONS），或取值表写法不对（见read_points）。
    """
    if 'points' in item:
        fixed = next((key for key in ('value', 'raw') if key in item), None)
        if fixed is not None:
            raise PlanValidationError(path + '.points', f'write one of value, raw and points, not both {fixed} and points')
        from .frame_edit_points import read_points
        return read_points(item, path)
    # 定值相加、相乘的结果要看原值，可能越界，所以也能写overflow（CAN-TOOLS-04/C2）。
    changing = item.get('apply', 'set') != 'set'
    alone = next((key for key in _POINT_OPTIONS if key in item and not (changing and key == 'overflow')), None)
    if alone is not None:
        others = ', table or wave' if alone in _WAVE_OPTIONS else ' or table'
        others += ', or with apply: add or multiply' if alone == 'overflow' else ''
        raise PlanValidationError(f'{path}.{alone}', f'{alone} is only used with points (values that change over time){others}',
                                  hint=f'delete {alone}, or write points instead of value or raw')
    return None


def _wave(item: dict, path: str, number: int) -> 'Wave':
    """取出一条改写里的波形（CAN-TOOLS-04/C1），核对它没有与别的取值来源、只属于取值表的选项同写。

    参数: item (dict): 这一条改写，写了wave（键已核对过）；path (str): 这一条改写在配置里的位置；
        number (int): 这条改写在摘要里的序号（从1起），噪声省略seed时当种子。
    返回: Wave。
    异常: PlanValidationError为与value、raw或points同写，写了connect、outside、repeat、period，或波形写法不对（见frame_edit_wave.read_wave）。
    """
    other = next((key for key in ('value', 'raw', 'points') if key in item), None)
    if other is not None:
        raise PlanValidationError(path + '.wave', f'write one of value, raw, points and wave, not both {other} and wave', hint=f'delete {other} or wave')
    extra = next((key for key in _POINT_OPTIONS if key in item and key not in _WAVE_OPTIONS), None)
    if extra == 'period':
        raise PlanValidationError(path + '.period', 'the period of a wave is written inside wave', hint='for example wave: {type: sine, amplitude: 10, period: 2s}')
    if extra is not None:
        raise PlanValidationError(f'{path}.{extra}', f'{extra} is only used with points or table; a wave has a value at every time and repeats by itself',
                                  hint=f'delete {extra}; to use the wave only in some time ranges, write ranges')
    from .frame_edit_wave import read_wave
    return read_wave(item, path, number)


def _check_range_starts(ranges: tuple, path: str) -> None:
    """取值表或波形从每个时间段的开始算起（origin: range）时，核对这条改写写了时间段、每段都有起点（CAN-TOOLS-04/A3、C1）。

    参数: ranges (tuple): 这条改写的时间段（can_convert_ranges.RangeRequest），没写时为空元组；path (str): 这一条改写在配置里的位置。
    返回: None。异常: PlanValidationError为没写ranges，或某一段没有起点。
    """
    if not ranges:
        raise PlanValidationError(path + '.origin', 'origin: range counts time from the start of each time range, but this edit has no ranges', 'missing_field',
                                  hint='write ranges, or leave origin out to count from the start of the file')
    open_range = next((item for item in ranges if item.start is None), None)
    if open_range is not None:
        raise PlanValidationError(open_range.where, 'this time range has no start, and origin: range counts time from the start of each range', 'missing_field',
                                  hint='write start in this range')


def check_ranges_apart(request: EditRequest, intervals: tuple) -> None:
    """取值表或波形从每个时间段的开始算起（origin: range）时，核对各时间段互不重叠，否则一帧分不清从哪一段的开始算起（CAN-TOOLS-04/A3）。

    参数: request (EditRequest): 一条改写；intervals (tuple): 它的各时间段换成的分析时间范围((起点, 终点或None), ...)，与request.ranges一一对应。
    返回: None。异常: PlanValidationError为有两段重叠（报在后开始的那一段）；一段的终点恰好是另一段的起点不算重叠。
    其他改写的时间段照旧可以重叠（取并）。
    """
    if request.varying is None or request.varying.origin != 'range':
        return
    order = sorted(range(len(intervals)), key=lambda index: intervals[index][0])
    for before, after in zip(order, order[1:]):
        if intervals[before][1] is None or intervals[before][1] > intervals[after][0]:
            raise PlanValidationError(request.ranges[after].where, f'this time range overlaps range {before + 1} of the same edit, so with origin: range a frame '
                                      'in both has two starts to count from', hint='write ranges that do not overlap, or two edits')


def _signal_field(name: object, context: EditContext, dbcs: 'DbcChannels', where: str) -> 'SignalField':
    """分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。

    参数: name (object): 配置里signal的值；context (EditContext): 计划内容；dbcs (DbcChannels): 来源的DBC；where (str): signal的位置。
    返回: SignalField。
    异常: PlanValidationError为不是signals里定义的名字、不是导出来源的CAN信号，或信号写有conversion（物理值换算与定位不同）。
    做法: value按定位本身的换算（DBC或位段的系数、偏移）解释，不经过信号上的conversion，所以写了conversion的信号不能直接引用。
        信号定义里有choices而且有结果是文字的项时，改写里写的文字照它（CAN-TOOLS-04/D1）；结果是true、false的不能用来写。没有时照DBC的取值表。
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
    field = field_from_locator(locator, dbcs, where)
    texts = tuple((code, text) for code, text in definition.choices if type(text) is str)
    if not texts:
        return field
    return replace(field, targets=tuple(replace(target, layout=replace(target.layout, choices=_raw_choices(target.layout, texts))) for target in field.targets))


def _raw_choices(layout: 'SignalLayout', texts: tuple) -> tuple:
    """把信号定义里的choices换成原始码到文字：那里的码是解码后的值（原始码×系数＋偏移）。

    参数: layout (SignalLayout): 位版式；texts (tuple): ((解码后的值, 文字), ...)。
    返回: ((原始码, 文字), ...)，先后不变；解码后的值不对应这个位置里的一个码的项不要（这种值帧里不会出现）。异常: 无。
    """
    (low, high), result = _code_range(layout), []
    for value, text in texts:
        code = (Fraction(value) - Fraction(str(layout.offset))) / Fraction(str(layout.factor)) if type(value) is int else None
        if code is not None and code.denominator == 1 and low <= code <= high:
            result.append((int(code), text))
    return tuple(result)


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
    # 只和同一通道、同一报文ID的前面各条比：取值文件一次可以有几千列，不逐对比较。
    before = {}
    for number, request, target, edit in entries:
        earlier = before.setdefault((target.channel, target.frame_id), [])
        for other_number, other, other_target, other_edit in earlier:
            if other_number == number or not _same_frames(target, other_target) or _exclusive(target.layout, other_target.layout):
                continue
            mask, other_mask = edit.mask, other_edit.mask
            if mask & other_mask and mask != other_mask:
                raise PlanValidationError(request.where + '.field', f'edit {number + 1} ({_where_text(target.layout)}) and edit {other_number + 1} '
                                          f'({_where_text(other_target.layout)}) change overlapping bits of frames 0x{target.frame_id:X} '
                                          f'on channel {target.channel}',
                                          hint='edit bits that do not overlap, or edit the same signal in both (the later edit wins)')
        earlier.append((number, request, target, edit))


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
        raw (int | float | str | None): 写入的原始码：整数或整数文字（十进制、0x、0b，后两种按位的样子读）；IEEE浮点信号写浮点数。与value恰写一个。
        where (str): 这一条改写在配置里的位置，报错写在它的value、raw或field.signal下面。
        message (str | None): 信号所在的DBC报文名，只用于报错的说明；位段为None。
    返回: FrameEdit。
    异常: PlanValidationError为多路选择信号、value与raw不是恰写一个或类型不对、物理值不在DBC范围内、物理值不是能表示的值
        （给出最近的两个值及其码）、文字不在取值表里（列出表里的文字）、原始码放不下（给出码的范围）、浮点值超出浮点数能表示的范围；
        字节串位置没有写raw，或raw不是个数相符的字节串。
    """
    name, value_given = _shown_name(layout), value is not None
    _check_editable(layout, name, where, message)
    if value is not None and raw is not None:
        raise PlanValidationError(where + '.raw', 'write value (a physical value or a value-table text) or raw (the code), not both')
    if value is None and raw is None:
        raise PlanValidationError(where, 'write value (a physical value or a value-table text) or raw (the code)', 'missing_field')
    if layout.is_bytes:
        if raw is None:
            raise PlanValidationError(where + '.value', f'{value!r} cannot be written: {layout.bits.byte_count} bytes are not a number, so there is no physical value',
                                      hint="write the bytes with raw, for example raw: 'AA BB CC ...'")
        return _compile_bytes(layout, raw, where + '.raw')
    # 三种写法各自换成原始码：raw只查位数；文字查取值表；数要恰好落在一个码上。写了values: raw时value也是码，说明里照原来的系数写出物理值。
    if layout.physical is not None:
        layout, raw, value = layout.physical, value if raw is None else raw, None
        code = _raw_code(layout, raw, name, where + ('.value' if value_given else '.raw'), 'value' if value_given else 'raw')
    elif raw is not None:
        code = _raw_code(layout, raw, name, where + '.raw')
    elif type(value) is str:
        code = _label_code(layout, value, name, where + '.value')
    else:
        code = _value_code(layout, value, name, where + '.value')
    return _compile(layout, code, value, where + ('.raw' if raw is not None else '.value'))


def _check_editable(layout: 'SignalLayout', name: str, where: str, message: 'str | None') -> None:
    """核对这个信号能不能改：多路选择信号决定一帧里带哪些信号，不能改。

    参数: layout (SignalLayout): 位版式；name (str): 报错里的信号称呼；where (str): 这一条改写在配置里的位置；
        message (str | None): 信号所在的DBC报文名，只用于报错的说明。
    返回: None。异常: PlanValidationError为多路选择信号（报在field.signal）。
    """
    if layout.is_multiplexer:
        where_message = f' of {message}' if message else ''
        raise PlanValidationError(where + '.field.signal', f'{name} is the multiplexer{where_message}: it decides which signals a frame carries, '
                                  'so it cannot be edited', hint='edit the signals that depend on it instead')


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
        # 配置里没加引号的0xFF38读进来已经是65336，分不清是不是想写位的样子。
        looks = layout.signed and high < code < 1 << layout.length
        raise PlanValidationError(where, f'code {code} does not fit in the {layout.length} bits of {name} ({kind}, codes {low} to {high})',
                                  hint=f"to write the bits as they look, put the code in quotes: '0x{code:X}' is code {code - (1 << layout.length)}" if looks else None)


def _raw_code(layout: 'SignalLayout', raw: object, name: str, where: str, key: str = 'raw') -> 'int | float':
    """核对raw：只查位数放得下（决定第11项）；十六进制、二进制文字按位的样子读（决定第78项）。

    参数: layout (SignalLayout): 位版式；raw (object): 配置里raw的值；name (str): 报错里的信号称呼；where (str): raw的位置；
        key (str): 报错里的键名，写了values: raw而值写在value里时为'value'。
    返回: 整数码；IEEE浮点信号为浮点数。
    异常: PlanValidationError为类型不对、不是整数、放不下，或浮点信号的值超出浮点数能表示的范围。
    """
    if layout.is_float:
        # 浮点信号的原始值就是那个浮点数本身；整数也接受（按浮点写入）。
        if type(raw) not in (int, float) or type(raw) is bool:
            raise PlanValidationError(where, f'{name} is a float{layout.length} signal; write {key} as a number')
        return _float_code(layout, Fraction(str(raw)), name, where)
    from .frame_edit_codes import code_of, is_code_text
    if is_code_text(raw):
        return code_of(layout, raw, where)
    if type(raw) is str and _WHOLE_TEXT.fullmatch(raw.strip()):
        raw = int(raw.strip(), 10)
    if type(raw) is not int:
        raise PlanValidationError(where, f'{key} must be a whole number, for example {key}: 4000, {key}: 0x0FA0 or {key}: -125',
                                  hint=None if key == 'raw' else 'with values: raw the value is the code itself; delete values: raw to write a physical value')
    _check_fits(layout, raw, name, where)
    return raw


def _label_code(layout: 'SignalLayout', text: str, name: str, where: str, in_points: bool = False) -> 'int | float':
    """value或取值表的点写文字：换成取值表里它的码。

    参数: layout (SignalLayout): 位版式；text (str): 配置里写的文字；name (str): 报错里的信号称呼；where (str): value或这个点的位置；
        in_points (bool): True为取值表的点，它不能写raw，报错里的改法只写数。
    返回: 整数码；IEEE浮点信号为浮点数。
    异常: PlanValidationError为信号没有取值表、文字不在表里（列出表里的文字）、表里几个码用同一段文字，或码放不下。
    取值表文字写在配置里时（按位定位的位置，或信号定义里的choices），报错里称它为choices。
    """
    if not layout.choices:
        raise PlanValidationError(where, f'{name} has no value table, so ' + (f'the value {text!r} of a point must be a number' if in_points else 'value must be a number'),
                                  hint='write the physical value' + (' as a number' if in_points else ', for example value: 400, or the code with raw'))
    codes = [code for code, label in layout.choices if label == text]
    if not codes and layout.texts_from_config:
        raise PlanValidationError(where, f'{text} is not in the choices of {name}', hint='choices has ' + ', '.join(label for _, label in layout.choices))
    if not codes:
        raise PlanValidationError(where, f'{text} is not in the value table of {name}',
                                  hint='the value table has ' + ', '.join(label for _, label in layout.choices))
    if len(codes) > 1:
        raise PlanValidationError(where, f'the value table of {name} gives {text} to several codes ('
                                  + ', '.join(str(code) for code in codes) + '); write the ' + ('physical value as a number' if in_points else 'code with raw'))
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
    return FrameEdit(layout, code, written, given, needed, tuple(patches), _selectors(layout))


def _compile_bytes(layout: 'SignalLayout', raw: object, where: str) -> FrameEdit:
    """字节串位置的定值改写：按帧长编出掩码与写入的位，字节按帧里的先后原样放（CAN-TOOLS-04/B3）。

    参数: layout (SignalLayout): 位版式，is_bytes为True；raw (object): 配置里raw的值，例如'AA BB CC'；where (str): raw在配置里的位置。
    返回: FrameEdit。异常: PlanValidationError为不是字节串，或字节数与byte_count不符。
    """
    from ..sources.bit_fields import BitFieldError
    try:
        data = layout.bits.read(raw)
    except BitFieldError as error:
        raise PlanValidationError(where, str(error), hint=error.hint) from error
    needed, patches = layout.bits.needed_bytes, [None] * (MAX_BYTES + 1)
    full, value = (1 << len(data) * 8) - 1, int.from_bytes(data, 'big')
    for length in range(needed, MAX_BYTES + 1):
        # 整帧按big-endian整数表示，这一段后面还有(length－needed)个字节。
        shift = (length - needed) * 8
        patches[length] = (full << shift, value << shift)
    return FrameEdit(layout, data, data, None, needed, tuple(patches))


def _selectors(layout: 'SignalLayout') -> tuple:
    """多路复用各层的选择信号：位格式按帧长备好，套用时读出它的值比对编号。

    参数: layout (SignalLayout): 位版式。
    返回: 各层的(选择信号的cantools定义, 至少几个字节, 按帧长的位格式元组, 允许的取值)，由近到远；不受多路复用影响的信号为空元组。
    异常: cantools构造错误原样传出。
    """
    result = []
    for branch in layout.branch:
        selector = branch.selector.signal
        first = _needed_bytes(selector)
        result.append((selector, first, _formats(selector, first), frozenset(branch.ids)))
    return tuple(result)


class EditStats:
    """一条改写在写出时的计数（摘要、转换记录与--json用）。

    不变量: hit＝changed＋unchanged＋other_branch＋not_only_if＋too_short，写points时再加points里的outside与empty，写wave时再加before，写from时再加absent，相加、相乘时再加invalid与beyond；overridden是
    changed＋unchanged里又被后面的替换（同一信号）写过的帧数。first_ns、last_ns是第一帧、最后一帧实际改了的写出时刻。
    """

    __slots__ = ('hit',  # 命中的帧数：通道、报文ID、帧类型相符且落在这条改写的ranges里。
                 'changed',  # 实际改了的帧数（套用前后字节不同）。
                 'unchanged',  # 套用了、但原值已经等于目标值的帧数（不算改了）。
                 'other_branch',  # 多路复用不属于这个信号分支的帧数。
                 'not_only_if',  # 位段的only_if不满足的帧数。
                 'too_short',  # 帧比信号（或它的选择信号）所占的字节短的帧数。
                 'overridden',  # 套用了、又被后面同一信号的替换命中的帧数（后面的为准）。
                 'first_ns',  # 第一帧实际改了的写出时刻（纳秒）；一帧都没改时为None。
                 'last_ns',  # 最后一帧实际改了的写出时刻；一帧都没改时为None。
                 'points')  # 按取值表、波形、信号改写与定值相加、相乘时另有的几项（results里frame_edit_points.PointsStats、frame_edit_wave.WaveStats、frame_edit_from.FromStats、frame_edit_apply.ChangeStats）；定值替换为None。

    def __init__(self, points: 'PointsStats | WaveStats | FromStats | ChangeStats | None' = None) -> None:
        """建立全为0的计数。参数: points (PointsStats | WaveStats | FromStats | ChangeStats | None): 另几项计数；定值替换为None。返回: None。异常: 无。"""
        self.hit = self.changed = self.unchanged = self.other_branch = self.not_only_if = self.too_short = self.overridden = 0
        self.first_ns = self.last_ns = None
        self.points = points

    def record(self) -> dict:
        """写成记录里的字典。参数: 无。返回: dict（各计数与first_ns、last_ns；另有points的record()的各项）。异常: 无。"""
        result = {name: getattr(self, name) for name in self.__slots__ if name != 'points'}
        return result if self.points is None else dict(result, **self.points.record())


class _Spans:
    """一条改写的各时间段（转换配置的ranges、分析里规则的各次活动或窗口的各个片段），查一批帧各在哪一段里。

    不变量: lower不减；各数组等长。几段可以重叠，这时一帧算在包含它的、开始最晚的那一段里。
    """

    __slots__ = ('lower',  # 各段的起点（含），分析时间，int64纳秒，从早到晚。
                 'upper',  # 各段的终点（不含）。
                 'latest',  # 到这一段为止各段终点里最晚的。
                 'starts')  # 各段的起点在文件记录的时间里是多少，int64纳秒；没有给出时为None。

    def __init__(self, intervals: tuple, starts: tuple) -> None:
        """把各段按起点排好。参数: intervals (tuple): ((起点或None, 终点或None), ...)，至少一段，None表示不限；starts (tuple): 各段的起点在文件记录的
        时间里是多少，没有给出时为空元组，没有起点的段为None（BUG-RANGE-002）。返回: None。异常: 无。"""
        import numpy as np
        limits = np.iinfo(np.int64)
        lower = np.array([limits.min if item[0] is None else item[0] for item in intervals], dtype=np.int64)
        upper = np.array([limits.max if item[1] is None else item[1] for item in intervals], dtype=np.int64)
        order = np.argsort(lower, kind='stable')
        self.lower, self.upper = lower[order], upper[order]
        self.latest = np.maximum.accumulate(self.upper)
        # 没有起点的段这里也用最小值占位；从时间段的开始算时刻（origin: range）的改写在检查配置时已要求每段都有起点，不会用到它。
        self.starts = np.array([limits.min if item is None else item for item in starts], dtype=np.int64)[order] if starts else None

    def locate(self, times: 'np.ndarray') -> 'np.ndarray':
        """各个时刻在第几段里（起点含、终点不含）。参数: times (np.ndarray): 分析时间，int64纳秒。
        返回: int64数组，与times等长：段的序号（按起点从早到晚），包含它的几段里取开始最晚的；不在任何一段里为-1。异常: 无。"""
        import numpy as np
        at = np.searchsorted(self.lower, times, side='right') - 1
        # 起点不晚于它的最后一段已经结束时往前找；前面各段都已结束的不在任何一段里。没有重叠时一次就定下。
        pending = np.flatnonzero((at >= 0) & (times >= self.upper[at]))
        while pending.size:
            over = times[pending] >= self.latest[at[pending]]
            at[pending[over]] = -1
            pending = pending[~over]
            at[pending] -= 1
            pending = pending[times[pending] >= self.upper[at[pending]]]
        return at


class _Entry:
    """FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。"""

    __slots__ = ('number',  # 第几条改写（从0起），计数记在这一条上。
                 'target',  # 这一项的帧目标（planning.frame_signals.FrameTarget）。
                 'edit',  # 编好的FrameEdit、PointsEdit、WaveEdit、FromEdit或ValueEdit。
                 'spans',  # 只改这些时间段里的帧（_Spans）；None表示不限。
                 'replaces',  # True为替换（apply: set），把前面改同一个信号的改写盖掉；相加、相乘是在它们的结果上接着改。
                 'signal')  # 信号的身份（64字节帧长下的掩码）：位置相同的算同一个信号，后面的覆盖前面的。

    def __init__(self, number: int, target: 'FrameTarget', edit: 'FrameEdit | PointsEdit | WaveEdit | FromEdit | ValueEdit', intervals: tuple, starts: tuple = (),
                 replaces: bool = True) -> None:
        """记下各项。参数: number (int): 第几条改写；target (FrameTarget): 帧目标；edit (FrameEdit | PointsEdit | WaveEdit | FromEdit | ValueEdit): 编码；
        intervals (tuple): 分析时间范围；starts (tuple): 各时间段的起点在文件记录的时间里是多少；replaces (bool): 是不是替换。返回: None。异常: 无。"""
        self.number, self.target, self.edit, self.replaces = number, target, edit, replaces
        self.spans = _Spans(intervals, starts) if intervals else None
        self.signal = (target.channel, target.frame_id, edit.mask)


class _Kind:
    """套用改写时同一种帧（通道、报文ID、扩展帧、CAN FD相同）的一组候选帧。"""

    __slots__ = ('members',  # 这些帧在候选帧里的行号，从小到大。
                 'entries',  # 适用的改写（_Entry），按列出的先后。
                 'block',  # 数据字节(帧数, 64)，uint8；套用时原位改。
                 'size',  # 各帧的数据字节数。
                 'applied')  # 已套用的各条：(_Entry, 写了值的帧bool)，按列出的先后。

    def __init__(self, members: 'np.ndarray', entries: list, block: 'np.ndarray', size: 'np.ndarray') -> None:
        """记下各项。参数: members (np.ndarray): 行号；entries (list): 适用的改写；block (np.ndarray): 数据字节；size (np.ndarray): 帧长。返回: None。异常: 无。"""
        self.members, self.entries, self.block, self.size, self.applied = members, entries, block, size, []


class FrameEditSet:
    """一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。

    状态: stats与requests一一对应，随写出累加；_kinds缓存每种帧（通道、报文ID、扩展帧、CAN FD）适用的项。
    """

    def __init__(self, requests: tuple, intervals: 'tuple | None' = None, protection: 'ProtectionSet | None' = None,
                 starts: 'tuple | None' = None, values: 'dict | None' = None) -> None:
        """按改写建立各项。

        参数: requests (tuple): EditRequest元组（已核对、已编码，按列出的先后）；
            intervals (tuple | None): 与requests一一对应，每条改写的分析时间范围((起点或None, 终点或None), ...)，空元组表示不限；
                None表示每条都不限（这时各条不能写ranges，由调用方保证）；
            protection (ProtectionSet | None): 打开计数器与校验码校正时的各报文（results.frame_protection，C3）；None表示不校正；
            starts (tuple | None): 与requests一一对应，每条改写各时间段的起点在文件记录的时间里是多少（纳秒），与intervals里的各段一一对应；
                只有取值表、波形从时间段的开始算起（origin: range）时用，没有这种改写时可以为None；
            values (dict | None): from写的名字→按分析时间查值的对象（execution.record_edit_values.ValueTrack，或同样有look的对象）；
                没有改写写from时可以为None。
        返回: None。异常: ValueError为有取值表、波形从时间段（或活动）的开始算起，却没给出它的时间段或各时间段的起点；或有改写写from，却没给出那个名字的值。
        """
        intervals = intervals if intervals is not None else ((),) * len(requests)
        starts = starts if starts is not None else ((),) * len(requests)
        for number, request in enumerate(requests):
            if request.varying is not None and request.varying.origin == 'range' and (not intervals[number] or len(starts[number]) != len(intervals[number])):
                raise ValueError('points and waves with origin: range need the start of every time range')
            if request.varying is not None and request.varying.origin == 'activity' and not intervals[number]:
                raise ValueError('points and waves with origin: activity need the activities')
        lost = next((request.taken.name for request in requests if request.taken is not None and request.taken.name not in (values or {})), None)
        if lost is not None:
            raise ValueError(f'the edits take values from {lost}, but its values were not recorded')
        self._values = values or {}  # from写的名字→查值的对象。
        self.requests = tuple(requests)  # 改写，按列出的先后。
        self.stats = tuple(_new_stats(request) for request in requests)  # 与requests一一对应的计数。
        # 时刻写成日期时间的取值表在配置里的位置：来源没有日期时不能用，第一次写出时核对。
        self._dated = next((request.points.where for request in requests if request.points is not None and request.points.dated), None)
        # 有噪声（wave: {type: noise}）时，各段的候选帧要先按写出先后排好再套用。
        self._drawing = any(request.wave is not None and request.wave.draws for request in requests)
        # 计数器与校验码的校正；None表示不校正。各次写出各用计数从0起的一份（计划里的那一份不累计）。
        self.protection = protection.fresh() if protection is not None else None
        self._entries = [_Entry(number, target, edit, intervals[number], starts[number], request.apply == 'set') for number, request in enumerate(requests)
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

    def apply_batch(self, batch: 'FrameBatch', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', layout: 'str | None',
                    date_line_ns: 'int | None' = None, clock_shift_ns: int = 0) -> 'FrameBatch':
        """对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。

        参数:
            batch (FrameBatch): 一批帧（须带帧字段columns；同格式写出时还带原行或原对象的字节）；
            analysis_ns (np.ndarray): 各帧的分析时间（int64纳秒），用来判断落没落在改写的时间范围里；
            output_ns (np.ndarray): 各帧的写出时刻（int64纳秒），记首末改写的时间，取值表也按它取值；
            layout (str | None): 'asc'表示照抄原ASC行写出、'blf'表示照抄原BLF对象写出（这时也在原字节的副本里改），
                None表示由帧字段生成（跨格式、CSV）；
            date_line_ns (int | None): 见apply_group；clock_shift_ns (int): 见apply_group。
        返回: 新的FrameBatch（没有帧被改时就是原batch）：帧字段换成改后的数据；同格式时字节缓冲换成改过的副本，其余不变。
        异常: DirectExportUnsupported为没有帧字段，或同格式写出时在原行、原对象里找不到这些数据字节；取值表的异常见apply_group。
        """
        return self.apply_group([batch], [analysis_ns], [output_ns], [layout], date_line_ns=date_line_ns, clock_shift_ns=clock_shift_ns)[0]

    def apply_group(self, batches: list, analysis_ns: list, output_ns: list, layouts: list, order: 'np.ndarray | None' = None,
                    files: 'np.ndarray | None' = None, state: 'dict | None' = None, date_line_ns: 'int | None' = None,
                    clock_shift_ns: int = 0) -> list:
        """对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。

        参数:
            batches (list): FrameBatch列表（各段，与写出时的先后一一对应）；
            analysis_ns (list): 与batches一一对应的分析时间（int64纳秒数组）；
            output_ns (list): 与batches一一对应的写出时刻（int64纳秒数组）；
            layouts (list): 与batches一一对应的'asc'、'blf'或None（见apply_batch）；
            order (np.ndarray | None): 各段首尾相接后的写出先后（几个源文件的帧交错时由调用方给出）；None表示首尾相接就是先后；
            files (np.ndarray | None): 首尾相接后每帧所属的输出文件编号（int64；分开写出、切成几份时各文件不同）；None表示都写进同一个文件；
            state (dict | None): 这份导出的接续状态：计数器（results.frame_protection.ProtectionSet.apply）与噪声的随机数发生器，开始时是空dict，
                调用方随导出保存、跨批传入；打开校正或有噪声时必须给出；
            date_line_ns (int | None): 这份导出的日期行（写出时刻的口径，纳秒），取值表里的秒数从它算起；None表示来源没有日期，秒数从0算起；
            clock_shift_ns (int): 这份导出里写出时刻减文件记录的时间（纳秒，固定不变），取值表从时间段的开始算起时，用它把时间段的起点换成写出时刻。
        返回: 新的FrameBatch列表，与batches一一对应（某段没有帧被改时就是原来那一段）。
        异常: DirectExportUnsupported见apply_batch；ValueError为打开校正或有噪声却没给state，或取值表、波形算出的值越界（overflow为error时）；
            PlanValidationError为取值表的时刻写成日期时间，而来源没有日期。
        先后: 每一段先套用改写（_apply_rows，与不校正时相同；有噪声时先按写出先后排成一串再套用）；校正时把各段的候选帧按写出先后排成一串，
            交ProtectionSet.apply，再放回各段；最后按原来与改后的数据重建各段（同格式时只换变了的数据字节）。
        """
        import numpy as np
        self._check_state(state)
        self._check_date(date_line_ns)
        parts = [self._candidates(batch) for batch in batches]
        for part, analysis, output in zip(parts, analysis_ns, output_ns):
            if part is not None:
                part['analysis'], part['output'] = np.asarray(analysis)[part['rows']], np.asarray(output)[part['rows']]
        keys = ('channel', 'frame_id', 'extended', 'fd', 'original', 'lengths', 'analysis', 'output')
        if self._drawing and any(part is not None for part in parts):
            _, sort = self._write_order(batches, parts, order)
            joined = [np.concatenate([part[key] for part in parts if part is not None])[sort] for key in keys]
            self._put_back(parts, sort, self._apply_rows(*joined, date_line_ns or 0, clock_shift_ns, state))
        else:
            for part in parts:
                if part is not None:
                    part['final'] = self._apply_rows(*(part[key] for key in keys), date_line_ns or 0, clock_shift_ns, state)
        if self.protection is not None and any(part is not None for part in parts):
            self._protect(batches, parts, order, files, state)
        return [batch if part is None else self._rebuild(batch, part, layout) for batch, part, layout in zip(batches, parts, layouts)]

    def _check_date(self, date_line_ns: 'int | None') -> None:
        """核对取值表的时刻能用：写成日期时间时，来源要有日期。

        参数: date_line_ns (int | None): 这份导出的日期行；None表示来源没有日期。
        返回: None。异常: PlanValidationError为来源没有日期而取值表写了日期时间（位置为那条改写的points）。
        """
        if self._dated is not None and date_line_ns is None:
            raise PlanValidationError(self._dated, 'the points have dates and times, but the source has no date (an ASC file without a date line, or a '
                                      'raw frame CSV with only elapsed times)', hint='write the times of the points in seconds, or write start for the file in its paths item')

    def _check_state(self, state: 'dict | None') -> None:
        """核对该给的接续状态给了。参数: state (dict | None): 见apply_group。返回: None。异常: ValueError为打开校正或有噪声却没给。"""
        if state is None and self.protection is not None:
            raise ValueError('correcting counters and checksums needs the counter state of the export')
        if state is None and self._drawing:
            raise ValueError('noise needs the state of the export, which holds the random numbers used so far')

    @staticmethod
    def _write_order(batches: list, parts: list, order: 'np.ndarray | None') -> tuple:
        """各段的候选帧首尾相接以后，按写出先后排列的下标。

        参数: batches (list): 各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，None为这一段没有候选帧），至少一段不是None；
            order (np.ndarray | None): 见apply_group。
        返回: (各候选帧在“各段首尾相接”里的位置, 按写出先后取用的下标)，都与候选帧总数等长。异常: 无。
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
        return places, np.argsort(rank, kind='stable')

    @staticmethod
    def _put_back(parts: list, sort: 'np.ndarray', final: 'np.ndarray') -> None:
        """把按写出先后排好的改后数据放回各段（写进各段的final）。

        参数: parts (list): 各段的候选帧；sort (np.ndarray): _write_order给出的下标；final (np.ndarray): 改后的数据(候选帧总数, 64)，按写出先后。
        返回: None。异常: 无。
        """
        import numpy as np
        # sort的逆排列给出每个候选帧在final里的行。
        back = np.empty(sort.size, dtype=np.int64)
        back[sort] = np.arange(sort.size, dtype=np.int64)
        start = 0
        for part in parts:
            if part is not None:
                count = int(part['rows'].size)
                part['final'] = final[back[start:start + count]]
                start += count

    def _protect(self, batches: list, parts: list, order: 'np.ndarray | None', files: 'np.ndarray | None', state: dict) -> None:
        """把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。

        参数: batches (list): 各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，已套用改写；None为这一段没有候选帧）；
            order (np.ndarray | None): 各段首尾相接后的写出先后，None表示首尾相接就是先后；
            files (np.ndarray | None): 首尾相接后每帧所属的输出文件编号，None表示都写进同一个文件；
            state (dict): 这份导出的计数器接续状态，在ProtectionSet.apply里更新。
        返回: None。异常: 无。
        """
        import numpy as np
        places, sort = self._write_order(batches, parts, order)
        joined = {key: np.concatenate([part[key] for part in parts if part is not None])[sort]
                  for key in ('channel', 'frame_id', 'extended', 'fd', 'original', 'final', 'lengths')}
        owners = np.zeros(places.size, dtype=np.int64) if files is None else np.asarray(files, dtype=np.int64)[places][sort]
        final = joined['final']
        self.protection.apply(joined['original'], final, joined['lengths'], joined['channel'], joined['frame_id'], joined['extended'],
                              joined['fd'], owners, state)
        self._put_back(parts, sort, final)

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
        identifier, data, sizes = columns.filled(kind)
        frame_id = (identifier & np.uint32(0x1FFFFFFF)).astype(np.int64)
        extended = (identifier & np.uint32(EXTENDED_BIT)) != 0
        fd = kind == KIND_FD
        # 只看经典数据帧与CAN FD帧里通道、报文ID用得上的帧；其余帧（远程帧、错误帧、不相干的报文）原样不动。
        code = channel * (1 << 32) + frame_id
        wanted = np.array([item[0] * (1 << 32) + item[1] for item in self._ids], dtype=np.int64)
        rows = np.flatnonzero(np.isin(code, wanted) & ((kind == KIND_DATA) | fd))
        if not rows.size:
            return None
        # 数据排成(帧数, 64)的矩阵；经典帧DLC 9至15也只有8个字节。
        lengths = sizes[rows]
        if int(lengths.max()) > MAX_BYTES:
            raise ValueError(f'a CAN frame has at most {MAX_BYTES} data bytes; got {int(lengths.max())}')
        payloads = np.zeros((rows.size, MAX_BYTES), dtype=np.uint8)
        payloads[:, :min(data.shape[1], MAX_BYTES)] = data[rows, :MAX_BYTES]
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
        from .direct_frames import FrameBatch, FrameColumns
        original, edited, lengths = part['original'], part['final'], part['lengths']
        changed = np.flatnonzero((edited != original).any(axis=1))
        if not changed.size:
            return batch
        columns = batch.columns
        rows = part['rows'][changed]
        new_data = edited[changed]
        fd = part['fd'][changed]
        # 帧字段：换data列（只有帧长以内的字节可能变）；放了原帧的CAN FD帧换原帧对象里的数据。
        data = columns.data.copy()
        special = None if columns.special is None else columns.special.copy()
        kept = columns.kept()[rows]
        data[rows[~kept]] = new_data[~kept, :data.shape[1]]
        for place in np.flatnonzero(kept).tolist():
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
                    file: int = 0, date_line_ns: 'int | None' = None, clock_shift_ns: int = 0) -> 'LegacyRawFrame':
        """逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。

        参数: frame (LegacyRawFrame): 原帧；channel (int): 写出时的通道（从1起，改号以后）；analysis_ns (int): 分析时间；
            output_ns (int): 写出时刻；state (dict | None): 这份导出的接续状态（打开校正或有噪声时必须给出，见apply_group）；
            file (int): 这一帧所属的输出文件编号（逐帧导出一次只写一个文件，省略为0）；
            date_line_ns (int | None): 这份导出的日期行，见apply_group；clock_shift_ns (int): 写出时刻减文件记录的时间，见apply_group。
        返回: 改后的原帧（数据换了的新对象）；没有改写适用或数据没变时就是原对象。
        异常: ValueError为打开校正或有噪声却没给state；取值表、波形的异常见apply_group。
        """
        import numpy as np
        self._check_date(date_line_ns)
        if frame.is_remote_frame or frame.is_error_frame or (channel, frame.arbitration_id) not in self._ids:
            return frame
        self._check_state(state)
        data = bytes(frame.data)
        payload = np.zeros((1, MAX_BYTES), dtype=np.uint8)
        payload[0, :len(data)] = np.frombuffer(data, dtype=np.uint8)
        part = {'rows': np.zeros(1, dtype=np.int64), 'channel': np.array([channel], dtype=np.int64),
                'frame_id': np.array([frame.arbitration_id], dtype=np.int64), 'extended': np.array([bool(frame.is_extended_id)]),
                'fd': np.array([bool(frame.is_fd)]), 'lengths': np.array([len(data)], dtype=np.int64), 'original': payload}
        part['final'] = self._apply_rows(part['channel'], part['frame_id'], part['extended'], part['fd'], payload, part['lengths'],
                                         np.array([analysis_ns], dtype=np.int64), np.array([output_ns], dtype=np.int64), date_line_ns or 0,
                                         clock_shift_ns, state)
        if self.protection is not None:
            self.protection.apply(payload, part['final'], part['lengths'], part['channel'], part['frame_id'], part['extended'],
                                  part['fd'], np.array([file], dtype=np.int64), state)
        new = bytes(part['final'][0, :len(data)])
        if new == data:
            return frame
        return replace(frame, data=new)

    def _apply_rows(self, channel: 'np.ndarray', frame_id: 'np.ndarray', extended: 'np.ndarray', fd: 'np.ndarray', payloads: 'np.ndarray',
                    lengths: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', origin_ns: int,
                    clock_shift_ns: int, state: 'dict | None' = None) -> 'np.ndarray':
        """对一组候选帧按种类分组、按列出的先后套用改写，累计计数。

        参数: channel (np.ndarray): 通道；frame_id (np.ndarray): 报文ID；extended (np.ndarray): 扩展帧标志；fd (np.ndarray): CAN FD标志；
            payloads (np.ndarray): 数据字节(N, 64)，帧长以外为原样或0（不会被改）；lengths (np.ndarray): 各帧的数据字节数；
            analysis_ns (np.ndarray): 分析时间；output_ns (np.ndarray): 写出时刻；origin_ns (int): 取值表里秒数的起点（写出时刻的口径，纳秒）；
            clock_shift_ns (int): 写出时刻减文件记录的时间（纳秒）；state (dict | None): 这份导出的接续状态，有噪声时用（这时各帧要按写出先后给进来）。
        返回: 改后的数据字节(N, 64)（新数组）。异常: ValueError为取值表、波形、信号给出的值越界（见PointsEdit.apply_rows、WaveEdit.apply_rows、FromEdit.apply_rows）。
        先后: 一条改写在各种帧上都套用完，再套用下一条；同一种帧上仍是列出的先后。这样一条噪声改写在各种帧上命中的帧可以合起来按写出先后取随机数。
        """
        import numpy as np
        result = payloads.copy()
        # 按（通道、报文ID、扩展帧、CAN FD）分组：同一种帧适用的改写相同；组内保持原来的先后。
        code = (channel.astype(np.int64) << 34) | (fd.astype(np.int64) << 33) | (extended.astype(np.int64) << 32) | frame_id.astype(np.int64)
        kinds, work = [], {}  # work：第几条改写→[(_Kind, _Entry), ...]。
        for value in np.unique(code).tolist():
            entries = self._applicable(value >> 34, value & 0x1FFFFFFF, bool(value >> 32 & 1), bool(value >> 33 & 1))
            if entries:
                members = np.flatnonzero(code == value)
                kinds.append(_Kind(members, entries, result[members], lengths[members]))
                for entry in entries:
                    work.setdefault(entry.number, []).append((kinds[-1], entry))
        for number in sorted(work):
            chosen = [self._matching(kind, entry, analysis_ns) for kind, entry in work[number]]
            raws = self._draw(number, [kind.members[rest] for (kind, _), rest in zip(work[number], chosen)], state)
            for (kind, entry), rest, drawn in zip(work[number], chosen, raws):
                kind.applied.append((entry, self._write(kind, entry, rest, analysis_ns, output_ns, origin_ns, clock_shift_ns, drawn) if rest.any() else rest))
        for kind in kinds:
            # 同一帧同一信号被几条改写命中：后面有一条是替换时以它为准，前面那条记为被覆盖；后面的是相加、相乘时不算。
            for position, (entry, rest) in enumerate(kind.applied):
                later = np.zeros(kind.members.size, dtype=bool)
                for other_entry, other_rest in kind.applied[position + 1:]:
                    if other_entry.replaces and other_entry.signal == entry.signal:
                        later |= other_rest
                self.stats[entry.number].overridden += int((rest & later).sum())
            result[kind.members] = kind.block
        return result

    def _matching(self, kind: _Kind, entry: _Entry, analysis_ns: 'np.ndarray') -> 'np.ndarray':
        """一条改写在一种帧上改哪些帧，并累计命中与各种跳过的帧数。

        参数: kind (_Kind): 同一种帧的候选帧；entry (_Entry): 改写；analysis_ns (np.ndarray): 全部候选帧的分析时间。
        返回: bool数组，与kind.members等长。异常: cantools逐帧取值的错误原样传出。
        判断的先后与FrameEdit.apply相同（决定第22项）：时间段→帧长→only_if→多路复用分支；都通过的才改。
        """
        import numpy as np
        stats, edit, block, size = self.stats[entry.number], entry.edit, kind.block, kind.size
        inside = np.ones(size.size, dtype=bool) if entry.spans is None else entry.spans.locate(analysis_ns[kind.members]) >= 0
        stats.hit += int(inside.sum())
        short = inside & (size < edit.needed_bytes)
        rest = inside & ~short
        only = np.ones(size.size, dtype=bool)
        for byte, expected in edit.layout.only_if:
            only &= (size > byte) & (block[:, byte] == expected)
        not_only = rest & ~only
        rest &= only
        branch = np.ones(size.size, dtype=bool)
        for signal, needed, _, ids in edit.selectors:
            short |= rest & (size < needed)
            rest &= size >= needed
            branch &= np.isin(self._selector(signal, block), np.array(sorted(ids), dtype=np.int64))
        other = rest & ~branch
        rest &= branch
        stats.too_short += int(short.sum())
        stats.not_only_if += int(not_only.sum())
        stats.other_branch += int(other.sum())
        return rest

    def _draw(self, number: int, members: list, state: 'dict | None') -> list:
        """给一条噪声改写要改的帧各取随机数，次序是写出的先后。

        参数: number (int): 第几条改写（从0起）；members (list): 各种帧上要改的帧的行号（数组，行号小的先写出）；state (dict | None): 这份导出的接续状态，
            随机数发生器放在里面，第一次用到时按seed建立。
        返回: 与members一一对应：uint64数组，形状(帧数, 每帧几个)；不是噪声的改写都是None。异常: 无。
        """
        wave = self.requests[number].wave
        if wave is None or not wave.draws:
            return [None] * len(members)
        import numpy as np
        key = ('noise', number)
        if key not in state:
            state[key] = np.random.PCG64(dict(wave.numbers)['seed'])
        joined = np.concatenate(members)
        raws = np.empty((joined.size, wave.draws), dtype=np.uint64)
        raws[np.argsort(joined, kind='stable')] = state[key].random_raw(joined.size * wave.draws).reshape(joined.size, wave.draws)
        return np.split(raws, np.cumsum([item.size for item in members])[:-1])

    def _write(self, kind: _Kind, entry: _Entry, rest: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', origin_ns: int, clock_shift_ns: int,
               raws: 'np.ndarray | None') -> 'np.ndarray':
        """把一条改写的值写进一种帧里（原位改kind.block），累计改了与原值已相同的帧数。

        参数: kind (_Kind): 同一种帧的候选帧；entry (_Entry): 改写；rest (np.ndarray): 要改的帧，bool，至少一帧；
            analysis_ns (np.ndarray): 这些帧的分析时间；output_ns (np.ndarray): 这些帧的写出时刻；origin_ns (int): 取值表里秒数的起点（纳秒）；
            clock_shift_ns (int): 写出时刻减文件记录的时间（纳秒）；四项的细则见_apply_rows；raws (np.ndarray | None): 噪声的随机数，见_draw。
        返回: 实际写了值的帧，bool，与rest等长。异常: 见_apply_rows。
        """
        import numpy as np
        stats, edit, block, members = self.stats[entry.number], entry.edit, kind.block, kind.members
        before = block.copy()
        # 定值按帧长分批套用“原值与掩码取反相与，再或上写入的位”，取值表与波形按各帧的写出时刻取值后写入；套用前后字节相同的算“原值已相同”。
        if stats.points is None:
            for length in np.unique(kind.size[rest]).tolist():
                chosen = rest & (kind.size == length)
                mask, bits = edit.byte_patch(int(length))
                block[chosen, :length] = (block[chosen, :length] & ~mask) | bits
        else:
            # 表以外与空点之后的帧不改，也不算覆盖前面的改写：rest换成实际写了值的帧。
            begins = None
            if edit.source.origin != 'file':
                # 不在任何一段里的帧序号是-1，取到的起点没有意义，它们也不会被改。
                at = entry.spans.locate(analysis_ns[members])
                begins = entry.spans.lower[at] if edit.source.origin == 'activity' else entry.spans.starts[at] + clock_shift_ns
            moments = edit.source.moments(analysis_ns[members], output_ns[members], origin_ns, begins)
            extra = () if raws is None else (raws,)
            taken = self.requests[entry.number].taken
            if taken is not None:
                # 值按分析时间查：与规则、计算项看到的是同一个时间。
                extra = (self._values[taken.name].look(analysis_ns[members[rest]]),)
            rest = edit.apply_rows(block, rest, moments, entry.number + 1, stats.points, *extra)
        moved = rest & (block != before).any(axis=1)
        stats.changed += int(moved.sum())
        stats.unchanged += int((rest & ~moved).sum())
        if moved.any():
            times = output_ns[members][moved]
            stats.first_ns = int(times[0]) if stats.first_ns is None else min(stats.first_ns, int(times[0]))
            stats.last_ns = int(times[-1]) if stats.last_ns is None else max(stats.last_ns, int(times[-1]))
        return rest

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


def _new_stats(request: EditRequest) -> EditStats:
    """一条改写从0起的计数。参数: request (EditRequest): 一条改写。返回: EditStats；按取值表改写时带PointsStats，按波形改写时带WaveStats，写from时带FromStats，定值相加、相乘时带ChangeStats。异常: 无。"""
    if request.wave is not None:
        from .frame_edit_wave import WaveStats
        return EditStats(WaveStats(request.encoded[0]))
    if request.taken is not None:
        from .frame_edit_from import FromStats
        return EditStats(FromStats(request.encoded[0]))
    if request.points is None and request.apply != 'set':
        from .frame_edit_apply import ChangeStats
        return EditStats(ChangeStats())
    if request.points is None:
        return EditStats()
    from .frame_edit_points import PointsStats
    return EditStats(PointsStats(request.encoded[0]))


def _target_words(target: 'FrameTarget') -> str:
    """一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。

    参数: target (FrameTarget): 帧目标。返回: 英文，例如'VCU1 (0x2AE) on channel 1'、'frames 0x7E8 on channel 1'。异常: 无。
    """
    from ..planning.frame_signals import frame_id_text
    name = f'{target.message} ({frame_id_text(target.frame_id)})' if target.message else f'frames {frame_id_text(target.frame_id)}'
    return f'{name} on channel {target.channel}'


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
