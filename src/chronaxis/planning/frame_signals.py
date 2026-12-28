"""报文里的一个信号在哪里（CAN-TOOLS-03/A1）：解码导出与按信号改写共用的DBC加载与信号定位。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第四节，决定见Docs/Decisions/CAN-TOOLS-03.md第1、2项。

做什么: 配置文件里用信号的field写法指定一个CAN信号（DBC信号写{channel, frame_id, signal}，位段写{channel, frame_id, bits}），
    这里查出它指哪些（通道、报文ID），以及这个信号在帧里的位版式：起始位、位数、字节序、符号、系数、偏移、最小最大值、
    取值表、是否IEEE浮点、多路复用分支、位段的only_if。改写（results.frame_edit）据此把写入值编成掩码与字节；
    解码导出（B节点）据此写表头与说明表。
输入:
    - load_dbc_channels：来源里的dbc_by_channel，如{"1": car.dbc, "2": car.dbc}。键是通道（从1起），可写几个通道；
      同一份DBC文件只加载一次。通道是改号（channel_map）以后、写出时的通道。
    - resolve_signal_field：一条field与上面加载好的DBC。
输出: SignalField——每个（通道、DBC里的报文定义）一个FrameTarget，各带自己的位版式（不同通道的DBC可以不同）。
通道的规则:
    - 写了channel：DBC信号只看这个通道的DBC，通道没配DBC时报错；位段不看DBC。
    - 字节串位置（bits写byte与byte_count，2至64个字节，CAN-TOOLS-04/B3）：与位段一样不查DBC，但不是一个数，见resolve_signal_field的as_bytes。
    - 没写channel：只有一个通道配了DBC时就是这个通道；几个通道配了DBC时，DBC信号指所有配了DBC、DBC里有这个报文的通道；
      位段这时要写channel（位段不查DBC，没有“DBC里有这个报文”可依）；一个DBC都没有时位段也要写channel。
约束: 只读DBC定义，不读报文文件。位置换算全部借cantools的信号定义（位段由sources.bit_fields造同类的定义），不另写位号算法。
    取值表文字按计划编译的同一办法还原成可读文字（GBK、UTF-8中文不成乱码，planning.dbc_defaults）。
"""

from dataclasses import dataclass, field as dataclass_field
from pathlib import Path

from .checks import PlanValidationError, absolute_path, object_at, text_at

_FIELD_KEYS = ('channel', 'frame_id', 'signal', 'bits', 'is_extended', 'is_fd')  # field里可写的键，与分析配置信号的field相同。
_LISTED = 20  # 报错里最多列出几个可选的名字，其余写“and N more”。


@dataclass(frozen=True)
class DbcFile:
    """一个通道用的DBC：路径与加载好的数据库。

    database与labels是加载结果，不参与比较；两个通道写同一份文件时共用同一个数据库对象。
    """

    channel: int  # 写出时的通道（从1起），即dbc_by_channel里的键。
    path: Path  # DBC文件的绝对路径。
    database: object = dataclass_field(compare=False, repr=False)  # cantools数据库。
    labels: dict = dataclass_field(compare=False, repr=False)  # 取值表文字的原始字节：{(报文原始ID, 信号名): {码: 字节}}，供还原可读文字。


@dataclass(frozen=True)
class DbcChannels:
    """一个来源里各通道的DBC（dbc_by_channel加载后的样子）。

    files按通道从小到大；没写dbc_by_channel时为空。where是dbc_by_channel在配置里的位置，报错时告诉用户在哪里补DBC。
    """

    files: tuple  # DbcFile元组，按通道从小到大，每个通道一项。
    where: str  # dbc_by_channel在配置里的位置，例如'$.sources[0].dbc_by_channel'。

    @property
    def channels(self) -> tuple:
        """配了DBC的通道。参数: 无。返回: 从1起的通道号元组，从小到大。异常: 无。"""
        return tuple(item.channel for item in self.files)

    def get(self, channel: int) -> 'DbcFile | None':
        """取一个通道的DBC。参数: channel (int): 写出时的通道（从1起）。返回: DbcFile；这个通道没配DBC时为None。异常: 无。"""
        return next((item for item in self.files if item.channel == channel), None)


@dataclass(frozen=True)
class MuxBranch:
    """多路复用的一层条件：选择信号取ids里的某个值时，帧里才有这个信号。

    多层多路复用时由近到远排成元组（先是直接上级的选择信号）。
    """

    selector: 'SignalLayout'  # 选择信号的位版式。
    ids: tuple  # 选择信号允许的取值（整数），帧里的选择信号取其中之一时这一帧才带这个信号。


@dataclass(frozen=True)
class SignalLayout:
    """一个信号在帧里的位版式与换算，DBC信号与位段同一个样子。

    物理值＝原始码×factor＋offset；位号的写法与DBC文件相同（little_endian的起始位是最低位，big_endian的起始位是最高位）。
    signal是由这些参数得到的cantools信号定义（DBC信号即DBC里的那个定义；位段由BitField造），改写与解码都用它取位、放位，
    不参与比较。
    字节串位置（is_bytes为True，CAN-TOOLS-04/B3）不是一个数：没有系数、偏移与cantools定义，这几项为None，字节按帧里的先后取用。
    """

    name: str  # DBC里的信号名；位段为定位文字，例如'bits:39|16@0+(0.1,-40)'。
    start_bit: int  # 起始位，写法与DBC文件相同。
    length: int  # 位数；字节串为字节数×8，最多512。
    byte_order: str  # 'little_endian'（Intel）或'big_endian'（Motorola）。
    signed: bool  # 原始码是否按有符号数（补码）解释。
    factor: 'int | float | None'  # 系数；字节串为None。
    offset: 'int | float | None'  # 偏移；字节串为None。
    minimum: 'int | float | None'  # DBC给的最小物理值；没给（或写[0|0]）时为None。位段为None。
    maximum: 'int | float | None'  # DBC给的最大物理值；没给时为None。位段为None。
    choices: tuple  # 取值表((码, 可读文字), ...)，按DBC里的先后；没有取值表时为空。改写时可以换成配置里写的文字（choices）。
    is_float: bool  # True为IEEE浮点信号（32位单精度或64位双精度）。
    is_multiplexer: bool  # True为多路选择信号本身（决定一帧里带哪些信号）。
    branch: tuple  # MuxBranch元组，由近到远；不受多路复用影响的信号为空。
    unit: 'str | None'  # DBC里的单位；没有时为None。
    bits: object = None  # 位段信号的sources.bit_fields.BitField，字节串位置的ByteField；DBC信号为None。only_if由它判断。
    signal: object = dataclass_field(default=None, compare=False, repr=False)  # cantools信号定义；字节串位置没有。
    table: tuple = ()  # DBC自己的取值表，写法同choices；choices换成配置里写的文字时保留在这里，供认无效码。位段为空。
    physical: 'SignalLayout | None' = None  # 值按原始码写（改写的values: raw，CAN-TOOLS-04/B4）时为原来的位版式，这时系数1、偏移0，没有单位、范围与取值表；否则为None。

    @property
    def texts_from_config(self) -> bool:
        """choices里的文字是不是写在配置里的（不是DBC的取值表），报错时称呼不同。参数: 无。返回: bool。异常: 无。"""
        return self.bits is not None or self.choices != self.table

    @property
    def only_if(self) -> tuple:
        """位段的only_if。参数: 无。返回: ((字节序号, 值), ...)；DBC信号与没写only_if的位段为空元组。异常: 无。"""
        return self.bits.only_if if self.bits is not None else ()

    @property
    def is_bytes(self) -> bool:
        """是不是字节串位置（按帧里的先后取用的一串字节，不是一个数）。参数: 无。返回: bool。异常: 无。"""
        from ..sources.bit_fields import ByteField
        return isinstance(self.bits, ByteField)

    def occupied(self) -> tuple:
        """列出占用的每个字节及其中的位，借sources.bit_fields（与位段同一套位号）。

        参数: 无。返回: ((字节序号, 最低位, 最高位), ...)，按帧里的字节先后。异常: 无。"""
        from ..sources.bit_fields import BitField
        return self.bits.occupied() if self.is_bytes else BitField(self.start_bit, self.length, self.byte_order).occupied()

    def place_text(self) -> str:
        """写一句给人核对的位置说明。

        参数: 无。
        返回: 英文，例如'bytes 0-1, little_endian, unsigned'、'byte 4 bits 0-3, unsigned'、'bytes 0-3, float32'；字节串为'bytes 4-15'。
        异常: 无。只在一个字节里时不写字节序。
        """
        if self.is_bytes:
            return self.bits.place_text()
        parts = self.occupied()
        if all(low == 0 and high == 7 for _, low, high in parts):
            place = f'byte {parts[0][0]}' if len(parts) == 1 else f'bytes {parts[0][0]}-{parts[-1][0]}'
        else:
            place = ', '.join(f'byte {index}' + ('' if (low, high) == (0, 7) else f' bit {low}' if low == high else f' bits {low}-{high}')
                              for index, low, high in parts)
        kind = f'float{self.length}' if self.is_float else 'signed' if self.signed else 'unsigned'
        return place + (f', {self.byte_order}' if len(parts) > 1 else '') + ', ' + kind


@dataclass(frozen=True)
class FrameTarget:
    """field指到的一种帧：通道、报文ID、帧类型，及这种帧里这个信号的位版式。

    DBC信号每个（通道、DBC里的报文定义）一项；同一个ID在DBC里有标准帧与扩展帧两份定义时各一项。位段每个通道一项。
    """

    channel: int  # 写出时的通道（从1起）。
    frame_id: int  # 报文ID（整数，不含扩展帧标志位）。
    is_extended: 'bool | None'  # 帧须是扩展帧（True）或标准帧（False）；None为两种都算。DBC信号取DBC报文的帧类型。
    is_fd: 'bool | None'  # 帧须是CAN FD帧（True）或经典帧（False）；None为两种都算。DBC信号的取法见_fd_rule。
    message: 'str | None'  # DBC里的报文名；位段为None。
    dbc: 'Path | None'  # DBC文件；位段为None。
    layout: SignalLayout  # 这种帧里这个信号的位版式。

    def accepts(self, is_extended_id: bool, is_fd: bool) -> bool:
        """判断一帧的帧类型是否属于这一项（通道与报文ID由调用方先比）。

        参数: is_extended_id (bool): 这一帧是否扩展帧；is_fd (bool): 这一帧是否CAN FD帧。
        返回: bool。异常: 无。
        """
        return ((self.is_extended is None or self.is_extended == is_extended_id)
                and (self.is_fd is None or self.is_fd == is_fd))

    def text(self) -> str:
        """写一句这一项的说明。参数: 无。
        返回: 英文，例如'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1'、
            'bits (bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40) in frames 0x7E8 on channel 1'。
        异常: 无。"""
        if self.message is None:
            return f'bits ({self.layout.bits.layout_text()}) in frames {frame_id_text(self.frame_id)} on channel {self.channel}'
        return f'{self.layout.name} in {self.message} ({frame_id_text(self.frame_id)}) of {self.dbc.name} on channel {self.channel}'


@dataclass(frozen=True)
class SignalField:
    """一条field查到的结果。

    targets至少一项，按通道、DBC里报文定义的先后排列。
    """

    where: str  # field在配置里的位置，例如'$.outputs.can_frames.edits[0].field'。
    targets: tuple  # FrameTarget元组。

    def text(self) -> str:
        """写一句说明，几个通道合成一句。参数: 无。
        返回: 英文，例如'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channels 1 and 2'。异常: 无。"""
        first = self.targets[0]
        channels = sorted({item.channel for item in self.targets})
        if len(self.targets) == len(channels) and all(item.layout == first.layout and item.dbc == first.dbc
                                                     and item.message == first.message for item in self.targets):
            head = first.text().rsplit(' on channel ', 1)[0]
            return head + (f' on channel {channels[0]}' if len(channels) == 1 else ' on channels ' + _and(channels))
        return '; '.join(item.text() for item in self.targets)


def frame_id_text(frame_id: int) -> str:
    """把报文ID写成十六进制。参数: frame_id (int): 报文ID。返回: 例如'0x1E5'。异常: 无。"""
    return f'0x{frame_id:X}'


def _and(values: list) -> str:
    """把几个值连成“1, 2 and 3”。参数: values (list): 要连的值。返回: 英文。异常: 无。"""
    texts = [str(item) for item in values]
    return texts[0] if len(texts) == 1 else ', '.join(texts[:-1]) + ' and ' + texts[-1]


def _listed(names: list) -> str:
    """列出可选的名字，过多时截断。参数: names (list): 名字。返回: 英文，例如'A, B and 3 more'。异常: 无。"""
    shown = ', '.join(names[:_LISTED])
    return shown + (f' and {len(names) - _LISTED} more' if len(names) > _LISTED else '')


def load_dbc_channels(value: object, base: Path, where: str) -> DbcChannels:
    """核对并加载来源里的dbc_by_channel，可写几个通道（CAN-TOOLS-03决定第1项）。

    参数:
        value (object): 配置里dbc_by_channel的值，例如{"1": "car.dbc"}；None表示没写。
        base (Path): 相对路径的基准目录（配置文件所在的目录）。
        where (str): dbc_by_channel在配置里的位置，例如'$.sources[0].dbc_by_channel'。
    返回: DbcChannels；没写时files为空。
    异常: PlanValidationError为不是对象、是空对象、通道键不是从1起的整数文字、文件路径不是文字、缺少cantools，
        或DBC文件读不了、解析不了（位置写到出错的通道键）。
    做法: 通道键的写法与分析配置相同（planning.channels.channel_index）；同一份文件（按绝对路径）只加载一次，
        加载与取值表文字的读法与计划编译相同（planning.dbc_defaults.load_dbc_entry），不读报文文件。
    """
    if value is None:
        return DbcChannels((), where)
    # 空对象与没写不同：写了就要至少给一个通道，避免以为DBC已经配上。
    if type(value) is not dict or not value:
        raise PlanValidationError(where, 'must map channels to DBC files, for example dbc_by_channel: {"1": vehicle.dbc}')
    from .channels import channel_index
    from .dbc_defaults import load_dbc_entry
    from ..can_dependencies import CANDependencyError
    loaded, files = {}, []
    for key, text in value.items():
        # 位置写法与分析配置相同（planning.inputs）：$.sources[0].dbc_by_channel.1。
        channel = channel_index(key, where, key=True) + 1
        place = f'{where}.{key}'
        path = absolute_path(text_at(text, place), base, place)
        # 几个通道写同一份文件时只加载一次（按绝对路径），各通道共用同一个数据库对象。
        if path not in loaded:
            try:
                loaded[path] = load_dbc_entry(path)
            except CANDependencyError as error:
                raise PlanValidationError(place, str(error), error.code, hint=error.hint) from error
            except OSError as error:
                raise PlanValidationError(place, f'cannot read the DBC file {path}: {error.strerror or error}') from error
            except Exception as error:
                raise PlanValidationError(place, f'the DBC file {path} cannot be read as a DBC: {error}') from error
        database, labels = loaded[path]
        files.append(DbcFile(channel, path, database, labels))
    return DbcChannels(tuple(sorted(files, key=lambda item: item.channel)), where)


def resolve_signal_field(value: object, dbcs: DbcChannels, where: str, as_bytes: 'bool | None' = False) -> SignalField:
    """查出一条field指到的帧与这个信号的位版式（CAN-TOOLS-03决定第2项）。

    参数:
        value (object): 配置里field的值：{channel, frame_id, signal}或{channel, frame_id, bits: {...}}，可加is_extended、is_fd。
        dbcs (DbcChannels): 来源里各通道的DBC（load_dbc_channels的结果）；没写dbc_by_channel时为空。
        where (str): field在配置里的位置，报错时用。
        as_bytes (bool | None): bits指的一段怎样看待（CAN-TOOLS-04/B3）：False为只能是一个数（超过8个字节时报错）；None为不超过8个字节时是数，
            超过时是字节串（解码导出，与值写成数的改写）；True为字节串，2至64个字节（值写成字节串的改写）。DBC信号不受影响。
    返回: SignalField。
    异常: PlanValidationError为写法不对（不是对象、不认识的键、缺frame_id、signal与bits都写或都没写、bits写法不对、
        通道或报文ID写法不对）、DBC信号所在的通道没配DBC、没写channel而无法确定通道、报文不在DBC里（列出DBC里的报文）、
        信号不在这个报文里（列出报文里的信号）、DBC里同一ID同一帧类型有两份定义。
    """
    from .bit_signals import bit_locator
    from .channels import channel_index
    from ..legacy.records import normalize_frame_id
    from ..sources.bit_fields import BitFieldError, ByteField
    # 键与分析配置信号的field相同；报文只认frame_id，不收报文名。
    if type(value) is not dict:
        raise PlanValidationError(where, 'must be an object, for example {frame_id: 0x1E5, signal: PackVoltage}')
    value = object_at(value, where, ('frame_id',), _FIELD_KEYS)
    if 'signal' not in value and 'bits' not in value:
        raise PlanValidationError(where, 'write signal (a signal name in the DBC) or bits (a position in the frame)', 'missing_field')
    # bits的核对与分析配置的位段信号相同：与signal二选一、键与取值的检查、signal不能用位段的保留前缀；字节串位置另核。
    if 'bits' in value and 'signal' not in value and _taken_as_bytes(value['bits'], as_bytes):
        try:
            bit_field = ByteField.from_config(value['bits'])
        except BitFieldError as error:
            raise PlanValidationError(where + '.bits' + ('.' + error.key if error.key else ''), str(error), hint=error.hint) from error
    else:
        value, bit_field = bit_locator(value, where)
    try:
        frame_id = normalize_frame_id(value['frame_id'])
    except (TypeError, ValueError) as error:
        raise PlanValidationError(where + '.frame_id', str(error)) from error
    # 帧类型的两个标志只在写了时限定；None与false不同（false表示只要标准帧或经典帧）。
    flags = {}
    for key in ('is_extended', 'is_fd'):
        if key in value:
            if type(value[key]) is not bool:
                raise PlanValidationError(f'{where}.{key}', 'must be true or false')
            flags[key] = value[key]
    if flags.get('is_extended') is False and frame_id > 0x7FF:
        raise PlanValidationError(where + '.frame_id', 'a standard frame ID cannot be above 0x7FF')
    # 通道对外从1起；channel_index核对写法后给0基编号，这里换回从1起，与dbc_by_channel的键一致。
    channel = channel_index(value['channel'], where + '.channel') + 1 if 'channel' in value else None
    if bit_field is not None:
        return SignalField(where, (_bit_target(bit_field, frame_id, flags, channel, dbcs, where),))
    name = text_at(value['signal'], where + '.signal')
    return SignalField(where, _dbc_targets(name, frame_id, flags, channel, dbcs, where))


def _taken_as_bytes(bits: object, as_bytes: 'bool | None') -> bool:
    """bits指的一段是不是当作字节串看待。

    参数: bits (object): 配置里bits的值（还没核对）；as_bytes (bool | None): 见resolve_signal_field。
    返回: bool；as_bytes为None时看byte_count是不是超过8。异常: 无（写法不对的留给后面核对）。
    """
    from ..sources.bit_fields import NUMBER_BYTES
    if as_bytes is not None:
        return as_bytes
    return type(bits) is dict and 'byte' in bits and type(bits.get('byte_count')) is int and bits['byte_count'] > NUMBER_BYTES


def _bit_target(bit_field: 'BitField | ByteField', frame_id: int, flags: dict, channel: 'int | None', dbcs: DbcChannels,
                where: str) -> FrameTarget:
    """位段信号与字节串位置：不查DBC，得到一项FrameTarget。

    参数: bit_field (BitField | ByteField): 核对过的位段参数或一段字节；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd；
        channel (int | None): field里的通道（从1起），没写时为None；dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道；
        where (str): field的位置。
    返回: FrameTarget。
    异常: PlanValidationError为没写channel，而配了DBC的通道不是恰好一个。
    """
    # 位段不查DBC，省略通道时只能借“唯一配了DBC的通道”；其余情形要用户写明，不猜。
    if channel is None:
        if len(dbcs.channels) != 1:
            reason = ('several channels have a DBC' if dbcs.channels else 'the source has no dbc_by_channel')
            raise PlanValidationError(where + '.channel', f'{reason}, so the channel of this bits position must be written', 'missing_field',
                                      hint='write channel in field, for example channel: 1; the first channel is 1')
        channel = dbcs.channels[0]
    from ..sources.bit_fields import ByteField
    if isinstance(bit_field, ByteField):
        layout = SignalLayout(bit_field.name, bit_field.first * 8, bit_field.byte_count * 8, 'little_endian', False, None, None, None, None, (), False, False, (),
                              None, bit_field)
        return FrameTarget(channel, frame_id, flags.get('is_extended'), flags.get('is_fd'), None, None, layout)
    layout = SignalLayout(bit_field.name, bit_field.start_bit, bit_field.bit_count, bit_field.byte_order, bit_field.signed,
                          bit_field.factor, bit_field.offset, None, None, (), False, False, (), None, bit_field, bit_field.signal())
    return FrameTarget(channel, frame_id, flags.get('is_extended'), flags.get('is_fd'), None, None, layout)


def _dbc_targets(name: str, frame_id: int, flags: dict, channel: 'int | None', dbcs: DbcChannels, where: str) -> tuple:
    """DBC信号：按通道规则选出DBC，在每份DBC里找报文与信号。

    参数: name (str): 信号名；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd；
        channel (int | None): field里的通道（从1起），没写时为None；dbcs (DbcChannels): 各通道的DBC；where (str): field的位置。
    返回: FrameTarget元组，按通道、DBC里报文定义的先后。
    异常: PlanValidationError见resolve_signal_field。
    """
    if not dbcs.files:
        # 一个通道都没配DBC：要在来源里补dbc_by_channel（写了channel时提示里用这个通道）。
        on = f' of channel {channel}' if channel is not None else ''
        raise PlanValidationError(where + '.signal', f'signal {name} is looked up in the DBC{on}, but the source has no dbc_by_channel',
                                  'missing_field', hint=f'write dbc_by_channel in the source, for example {{"{channel or 1}": vehicle.dbc}}, '
                                  'or locate the value with bits instead of signal')
    if channel is not None:
        chosen = dbcs.get(channel)
        if chosen is None:
            have = ', '.join(str(item) for item in dbcs.channels)
            raise PlanValidationError(where + '.channel', f'channel {channel} has no DBC in {dbcs.where} (channels with a DBC: {have}), '
                                      f'so signal {name} cannot be looked up', 'missing_field',
                                      hint=f'add "{channel}": FILE.dbc to dbc_by_channel, correct the channel, or locate the value with bits instead of signal')
        files = [chosen]
    elif len(dbcs.files) == 1:
        files = list(dbcs.files)
    else:
        # 几个通道配了DBC又没写channel：指DBC里有这个报文的全部通道；一个都没有时按“报文不在DBC里”报错。
        files = [item for item in dbcs.files if _messages(item, frame_id, flags)]
        if not files:
            raise PlanValidationError(where + '.frame_id', f'{frame_id_text(frame_id)} is not in the DBC of any channel ('
                                      + '; '.join(f'channel {item.channel}: {item.path.name}' for item in dbcs.files) + ')',
                                      hint=_message_hint(dbcs.files[0]))
    from ..legacy.binding import dbc_candidates
    targets = []
    # 逐个选中的DBC找报文与信号；任何一份缺报文或缺信号都报错（写了channel或只有一份DBC时，缺报文就是用户写错了）。
    for item in files:
        messages = _messages(item, frame_id, flags)
        if not messages:
            kind = ' with the given frame type' if flags and _messages(item, frame_id, {}) else ''
            raise PlanValidationError(where + '.frame_id', f'{item.path.name} (channel {item.channel}) has no message '
                                      f'{frame_id_text(frame_id)}{kind}', hint=_message_hint(item))
        for message in messages:
            names = [signal.name for signal in message.signals]
            if name not in names:
                raise PlanValidationError(where + '.signal', f'message {message.name} ({frame_id_text(frame_id)}) in {item.path.name} '
                                          f'has no signal {name}', hint='its signals are ' + _listed(names))
        # 同一ID同一帧类型有两份定义时实际帧也分不清，与分析一样拒绝。
        try:
            dbc_candidates(item.database, frame_id, (name,), flags.get('is_extended'), flags.get('is_fd'))
        except ValueError as error:
            raise PlanValidationError(where + '.frame_id', f'{item.path.name}: {error}') from error
        # 每份报文定义（标准帧与扩展帧各一份时各一项）各得一个目标，位版式取自这一份定义。
        for message in messages:
            signal = next(entry for entry in message.signals if entry.name == name)
            layout = _layout(signal, message, item.labels)
            targets.append(FrameTarget(item.channel, frame_id, message.is_extended_frame, _fd_rule(message, messages, flags),
                                       message.name, item.path, layout))
    return tuple(targets)


def _fd_rule(message: 'cantools.database.can.Message', messages: list, flags: dict) -> 'bool | None':
    """DBC报文定义对应哪种帧（经典帧或CAN FD帧），与分析解码选报文定义的规则相同（legacy.binding.select_message）。

    参数: message: 这一份cantools报文定义；messages (list): 同一份DBC里这个ID、这种写法下的全部定义；
        flags (dict): field里写了的is_extended、is_fd。
    返回: True只对应FD帧，False只对应经典帧，None两种都对应。
    异常: 无。
    规则: field写了is_fd时按写的；DBC标为经典帧的只对应经典帧；DBC标为FD的也对应经典帧（已批准的单向兼容），
        但同一ID、同一扩展帧标志另有经典帧定义时，经典帧归那一份（同型定义优先），这一份只对应FD帧。
    """
    if 'is_fd' in flags:
        return flags['is_fd']
    if not message.is_fd:
        return False
    classic = any(other is not message and other.is_extended_frame == message.is_extended_frame and not other.is_fd
                  for other in messages)
    return True if classic else None


def _messages(item: DbcFile, frame_id: int, flags: dict) -> list:
    """一份DBC里这个ID的报文定义。

    参数: item (DbcFile): 一个通道的DBC；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd。
    返回: cantools报文列表，按DBC里的先后；帧类型与写了的标志不符的不算（DBC标为FD而写is_fd: false仍算，与分析相同）。
    异常: 无。
    """
    return [message for message in item.database.messages if message.frame_id == frame_id
            and ('is_extended' not in flags or message.is_extended_frame == flags['is_extended'])
            and ('is_fd' not in flags or message.is_fd == flags['is_fd'] or message.is_fd and not flags['is_fd'])]


def _message_hint(item: DbcFile) -> str:
    """列出一份DBC里的报文，作改法提示。参数: item (DbcFile): 一个通道的DBC。
    返回: 英文，例如'its messages are 0x1E5 BMS_Status, 0x2AE VCU1'。异常: 无。"""
    names = [f'{frame_id_text(message.frame_id)} {message.name}' for message in sorted(item.database.messages, key=lambda entry: entry.frame_id)]
    return f'the messages in {item.path.name} are ' + _listed(names) if names else f'{item.path.name} has no messages'


def _layout(signal: 'cantools.database.can.Signal', message: 'cantools.database.can.Message', labels: dict, *,
            chain: bool = True) -> SignalLayout:
    """由DBC里的信号定义得到位版式，连同多路复用的各层条件。

    参数: signal: cantools信号；message: 它所在的cantools报文；labels (dict): 这份DBC取值表文字的原始字节；
        chain (bool): True时沿多路复用往上记下各层条件；选择信号自己的位版式用False（各层已在下级信号的branch里）。
    返回: SignalLayout。
    异常: ValueError为DBC里多路复用的上级信号缺失或成环（cantools加载时通常已拒绝这种DBC）。
    做法: 取值表文字按计划编译的办法还原成可读文字（planning.dbc_defaults._signal_labels）；
        多路复用沿multiplexer_signal一层层往上，每层记下上级选择信号与允许的取值。
    """
    from .dbc_defaults import _signal_labels
    readable = _signal_labels(labels, message, signal)
    # 取值表按DBC里的先后；整数码统一成int（cantools的键可能是别的整数类型）。
    choices = tuple((int(code), readable.get(int(code), str(label))) for code, label in (signal.choices or {}).items())
    # 沿上级选择信号往上走，记下每一层允许的取值；seen防DBC写成环时死循环。
    by_name = {entry.name: entry for entry in message.signals}
    branch, current, seen = [], signal, set()
    while chain and current.multiplexer_signal is not None:
        parent = by_name.get(current.multiplexer_signal)
        if parent is None or parent.name in seen:
            raise ValueError(f'the multiplexer of {current.name} in {message.name} is missing or loops')
        seen.add(parent.name)
        branch.append(MuxBranch(_layout(parent, message, labels, chain=False), tuple(int(item) for item in current.multiplexer_ids or ())))
        current = parent
    return SignalLayout(signal.name, signal.start, signal.length, signal.byte_order, signal.is_signed, signal.scale, signal.offset,
                        signal.minimum, signal.maximum, choices, bool(signal.is_float), bool(signal.is_multiplexer), tuple(branch),
                        signal.unit or None, None, signal, choices)


def field_from_locator(locator: 'LegacyCANField', dbcs: DbcChannels, where: str) -> SignalField:
    """由分析配置里信号的定位（signals[].field编译后的定位模型）查出它指的帧与位版式（CAN-TOOLS-03/C2）。

    参数: locator (LegacyCANField): 信号的定位（通道从0起；signal为DBC信号名，位段为BitField的定位文字）；
        dbcs (DbcChannels): 这个来源的DBC；where (str): 引用这个信号的配置位置，报错时用。
    返回: SignalField，与在field里直接写同样的定位时相同。
    异常: PlanValidationError为DBC里找不到（定位已由信号编译核对过，一般不会发生）。
    做法: 位段由定位文字还原BitField（周期等只影响分析的项不影响位置），DBC信号按通道、报文ID、信号名与帧类型查。
    """
    from ..sources.bit_fields import BitField, is_bit_field
    flags = {key: getattr(locator, key) for key in ('is_extended', 'is_fd') if getattr(locator, key) is not None}
    channel = locator.channel + 1
    if is_bit_field(locator.signal):
        return SignalField(where, (_bit_target(BitField.parse(locator.signal), locator.frame_id, flags, channel, dbcs, where),))
    return SignalField(where, _dbc_targets(locator.signal, locator.frame_id, flags, channel, dbcs, where))
