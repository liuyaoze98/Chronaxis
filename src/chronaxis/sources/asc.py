"""逐行读取标准ASC及显式Sclicer布局，返回带物理行号的真实CAN记录。

支持标准经典CAN及统计尾、远程/错误帧和CAN FD数据行。时间按Vector《ASC Logging Format
Specification》v1.4.6：base头的absolute是“距测量开始”的秒数，relative是“距上一条事件”
的秒数；date行与Begin Triggerblock行写不带时区的当地日期时间（英文12小时制带am/pm，
德文版24小时制及德文星期/月份）。行时间加到“参照日期”上得到记录时钟：没有触发块时
参照date行；有触发块时，以块开始时刻为核对基准，在“距测量开始”和“本块重新计时”两种
解释中取首条事件最贴近块开始的一种（相等取官方），也可由ASCSpec强制。relative分析
时间以首个参照日期为零，epoch分析时间为记录时钟减去显式时区。导出另用记录时钟及其
参照日期，没有日期时用行时间加逐文件偏移。日期/进制/通道/载荷长度严格检查；时间顺序
默认全检，实际计算可限定所需帧。未知行拒绝，不从头回退或修复输入文件。
只拥有一个有界文本行和当前记录；向调用方交出的记录若长期保留，须由调用方计费。
模块导入及ASCSpec构造无文件操作；ASCRead显式创建时预约预算并只读打开文件。
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, getcontext, localcontext
import codecs
from pathlib import Path
import re

from ..legacy.records import LegacyRawFrame, _raw_frame_from_validated_fields
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..timebase.conversion import INT64_MAX, INT64_MIN, checked_add_ns, convert_time, require_int64_ns
from .file_boundaries import boundary_message
from .raw_can import CANTextError, RawCANRecord, _raw_record_from_validated_fields

# 16Ki字符足以容纳64字节帧及标准附加字段；过长行显式失败而不无限读取。
MAX_ASC_LINE_CHARS = 16384
# 预编译与原逐次re.fullmatch相同的模式；只减少每次查缓存的开销，不改变接受的文本。
_HEX_DIGITS = re.compile(r'[0-9a-fA-F]+')
_DEC_DIGITS = re.compile(r'[0-9]+')
_TIMESTAMP = re.compile(r'\d+(?:\.\d+)?')
# 快速解析接受的经典帧DLC：单个十六进制字符，9–F按CAN标准表示8字节（BUG-ASC-001）。
_FAST_DLC_TEXT = frozenset('0123456789abcdefABCDEF')
# 标准统计尾的字段名与等号位置，与_repository_frame的检查相同。
_STATISTICS_NAMES = ['Length', 'BitCount', 'ID']
_STATISTICS_EQUALS = ['=', '=', '=']
# BUG-TIME-012：方向按规范写Rx/Tx；部分转换工具（如CSVConvert）写成rx/tx或RX/TX。大小写不改变含义，
# 快速路径直接接受这几种常见写法（值为是否接收），其他大小写组合交给原解析按不区分大小写处理。
_FAST_DIRECTIONS = {'Rx': True, 'Tx': False, 'rx': True, 'tx': False, 'RX': True, 'TX': False}
DLC_LENGTHS =(0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
# 规范的英文版及德文版月份缩写；德文三月另有常见写法Mrz。按小写比较，兼容大小写不规范的文件，
# 也不受Windows语言环境影响。星期只说明日期、不参与计算，与日期不符时以日期为准。
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'mär': 3, 'mrz': 3, 'apr': 4, 'may': 5, 'mai': 5,
          'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'okt': 10, 'nov': 11, 'dec': 12, 'dez': 12}
# 时刻为时:分:秒，可带1至9位小数；规范是3位毫秒，CANoe 8.2 SP2前及部分工具没有小数。
_CLOCK_TEXT = re.compile(r'(\d{1,2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?')
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()


@dataclass(frozen=True)
class ASCSpec:
    """固定一次ASC读取的格式、编码、时间参考；不猜测本地时区。"""

    path: Path  # 单文件，连续多文件的时序合并由外层负责。
    parser_version: str = 'vector-asc-v1'  # 标准布局含统计尾；statistics保留显式入口，sclicer须显式选择。
    encoding: str = 'utf-8-sig'  # 严格解码，兼容UTF-8 BOM，不自动换编码。
    time_reference: str = 'relative'  # relative为首个参照日期原点，epoch为记录时钟减显式时区。
    timezone_offset_minutes: int | None = None  # epoch必填，避免依赖宿主时区。
    offset_ns: int = 0  # 一次明确的int64分析平移（来源与逐文件偏移之和），不更改原始时间文本。
    file_offset_ns: int = 0  # offset_ns中逐文件的部分；无日期文件导出时用它把分卷接起来。
    start_ns: int | None = None  # 显式给出的记录开始时刻（不带时区的当地时间纳秒），替代文件日期。
    trigger_block_time: str = 'auto'  # 多触发块行时间的解释：auto按块开始核对，measurement或block强制。

    def __post_init__(self):
        """校验静态契约。参数: 无。返回: None。异常: 类型或不支持的选项。
        """
        # 路径只校验类型；是否存在、是否可读在ASCRead创建时验证。
        if not isinstance(self.path, Path) or type(self.encoding) is not str or not self.encoding:
            raise TypeError('ASC needs a Path and an explicit encoding')
        # 单行字节定位只接受换行由单字节LF表示的编码；UTF-16/32另需专门读取协议。
        if codecs.lookup(self.encoding).name not in ('utf-8', 'utf-8-sig', 'ascii', 'gbk', 'cp1252', 'iso8859-1'):
            raise ValueError('ASC only supports the line encodings UTF-8, ASCII, GBK, CP1252 and Latin-1')
        if (self.parser_version not in ('vector-asc-v1', 'vector-asc-statistics-v1', 'sclicer-asc-v1')
                or self.time_reference not in ('relative', 'epoch')):
            raise ValueError('Unsupported ASC parser version or time reference')
        zone = self.timezone_offset_minutes
        if zone is not None and (type(zone) is not int or not -1439 <= zone <= 1439):
            raise ValueError('The ASC time zone offset must be whole minutes from -1439 to 1439')
        if self.time_reference == 'epoch' and zone is None:
            raise ValueError('ASC calendar time needs an explicit time zone offset')
        # 逐文件偏移和开始时刻都是精确整数纳秒；bool不是合法时间。
        for value in (self.offset_ns, self.file_offset_ns) + (() if self.start_ns is None else (self.start_ns,)):
            if type(value) is not int:
                raise TypeError('The ASC offset and start time must be integer nanoseconds')
            require_int64_ns(value)
        if self.trigger_block_time not in ('auto', 'measurement', 'block'):
            raise ValueError('Trigger block time can only be read as auto, measurement or block')


def _calendar_ns(text: str) -> tuple[int, bool]:
    """解析date行或Begin Triggerblock行的日期时间，得到不带时区的当地时间纳秒。

    参数: text为关键字之后的文字，官方顺序为<星期> <月> <日> <时刻> [am|pm] <年>。
    返回: (以1970-01-01 00:00为零的整数纳秒, 时刻是否带小数)；不换算任何时区。
    异常: ValueError为月份/星期无法识别、字段数量不符、时刻或日期不存在、闰秒60。
    兼容: 英文及德文版名称、大小写不规范、缺少星期、日期不补零、微秒或纳秒小数、
        python-can写的24小时制。星期只说明日期，与日期不符时以日期为准。
    """
    parts = text.split()
    # 首项不是月份时按星期跳过；它必须是字母并且后面紧跟月份，避免把损坏日期当作合法。
    if parts and parts[0].lower() not in MONTHS:
        if len(parts) < 2 or not parts[0].isalpha() or parts[1].lower() not in MONTHS:
            raise ValueError('The ASC date needs an English or German month name, for example Oct or Okt')
        parts = parts[1:]
    if len(parts) not in (4, 5):
        raise ValueError('The ASC date must be <month> <day> <hh:mm:ss> [am|pm] <year>')
    month = MONTHS[parts[0].lower()]
    day_text, clock_text, year_text = parts[1], parts[2], parts[-1]
    meridiem = parts[3].lower() if len(parts) == 5 else None
    clock = _CLOCK_TEXT.fullmatch(clock_text)
    if (clock is None or meridiem not in (None, 'am', 'pm') or not day_text.isdigit() or len(day_text) > 2
            or not year_text.isdigit() or len(year_text) != 4):
        raise ValueError('Invalid day, time, am/pm or year in the ASC date')
    hour, minute, second = int(clock[1]), int(clock[2]), int(clock[3])
    # 12小时制的12 am是零点、12 pm是正午；24小时制（德文版和python-can）不写am/pm。
    if meridiem is not None:
        if not 1 <= hour <= 12:
            raise ValueError('The hour of a 12-hour ASC date must be 1 to 12')
        hour = hour % 12 + (12 if meridiem == 'pm' else 0)
    elif hour > 23:
        raise ValueError('The hour of a 24-hour ASC date must be 0 to 23')
    if minute > 59 or second > 59:
        raise ValueError('Minutes or seconds out of range in the ASC date (leap second 60 is not supported)')
    try:
        days = date(int(year_text), month, int(day_text)).toordinal() - _EPOCH_ORDINAL
    except ValueError as error:
        raise ValueError('The ASC date does not exist') from error
    fraction = clock[4] or ''
    value = (((days * 24 + hour) * 60 + minute) * 60 + second) * 10**9 + (int(fraction.ljust(9, '0')) if fraction else 0)
    return require_int64_ns(value), bool(fraction)


def _seconds_from_ns(value):
    """从整数纳秒得到精确Decimal秒，不受调用方Decimal精度或舍入模式影响。

    参数: value为已验证的int64纳秒。返回: 精确Decimal秒。异常: 仅分配失败。
    字符串构造不做上下文舍入，避免首末时刻被截短后漏报跨文件或回退行的乱序。
    """
    return Decimal(str(value) + 'e-9')


def _unsigned(text, base, maximum, label):
    """严格解析无符号字段。参数: text原文、base进制、maximum上限、label诊断名。

    返回: int。异常: ValueError为符号、非法字符、空值或越界；拒绝下划线和隐式前缀。
    """
    # int本身会接受正号/下划线；协议数值先限定字符，避免宽松解析隐藏坏行。
    if not (_HEX_DIGITS if base == 16 else _DEC_DIGITS).fullmatch(text):
        raise ValueError(label + ' has a wrong character or number base')
    value = int(text, base)
    if value > maximum:
        raise ValueError(label + ' is out of range')
    return value


def _status_event(tokens: list[str]) -> bool:
    """识别已知CAN控制器状态事件，验证格式后告知调用方不产生数据帧。

    参数: tokens为去掉时间的有界字段列表；时间累加必须由调用方预先完成。
    返回: bool；普通帧为False，完整的chip status事件为True，无文件或状态副作用。
    异常: ValueError为CAN事件的未知状态、通道、计数或残缺布局；不跳过未知事件。
    """
    # 仅接受明确的状态事件，避免把损坏帧和其他协议行当作可忽略的元数据。
    if not tokens or tokens[0] != 'CAN':
        return False
    match = re.fullmatch(
        r'CAN ([0-9]+) Status:\s*chip status '
        r'(?:error active|error passive|warning level|busoff|bus off)'
        r'(?: - TxErr: ([0-9]+) RxErr: ([0-9]+))?', ' '.join(tokens), re.IGNORECASE)
    if match is None:
        raise ValueError('Unsupported or damaged ASC bus status event; it needs chip status and complete optional TxErr/RxErr counts')
    channel = _unsigned(match[1], 10, 65536, 'ASC status event channel')
    if channel == 0:
        raise ValueError('ASC status event channels start at 1')
    # 诊断计数仅验证为有界非负整数，不把状态行转换成信号样本或保存额外结果。
    if match[2] is not None:
        _unsigned(match[2], 10, 0xffffffffffffffff, 'ASC transmit error count')
        _unsigned(match[3], 10, 0xffffffffffffffff, 'ASC receive error count')
    return True


def _fd_error_diagnostics(tokens: list[str]) -> int:
    """检查Vector CAN FD错误帧的结构，返回描述实际帧类型的扩展标志。

    参数: tokens为ErrorFrame后的错误文字、诊断字段、部分载荷和完整计时尾。
    返回: extFlags整数；不保留错误文字、部分载荷或诊断ID供正常信号解码。
    异常: ValueError为未知阶段、缺字段、无效数值、载荷数量不符或保留位非零。
    已损坏帧的DLC与已取得的DataLength可能不一致，不套用正常帧的长度关系。
    """
    # 错误描述含空格；Arb./Data.之后的位置字段结构固定，不能按描述的词数切割。
    phases = [index for index, token in enumerate(tokens) if token in ('Arb.', 'Data.')]
    if len(phases) != 1 or phases[0] < 4:
        raise ValueError('An ASC CAN FD error frame needs an error description, flags/code/codeExt and an Arb. or Data. phase')
    phase = phases[0]
    for name, value in zip(('flags', 'code', 'codeExt'), tokens[phase - 3:phase]):
        _unsigned(value, 16, 0xffffffffffffffff, 'ASC CAN FD error frame ' + name)
    fields = tokens[phase + 1:]
    if len(fields) < 13:
        raise ValueError('ASC CAN FD error frame diagnostic fields or timing tail are incomplete')
    position, identifier, brs, esi, dlc, length = fields[:6]
    _unsigned(position, 10, 0xffffffffffffffff, 'ASC CAN FD error position')
    numeric_id = identifier[:-1] if identifier[-1:].lower() == 'x' else identifier
    _unsigned(numeric_id, 16, 0xffffffff, 'ASC CAN FD diagnostic ID')
    if brs not in ('0', '1') or esi not in ('0', '1'):
        raise ValueError('ASC CAN FD error frame BRS/ESI must be 0 or 1')
    _unsigned(dlc, 16, 15, 'ASC CAN FD diagnostic DLC')
    size = _unsigned(length, 10, 64, 'ASC CAN FD diagnostic payload length')
    if len(fields) != 6 + size + 7:
        raise ValueError('ASC CAN FD error frame payload count or the seven timing fields do not match')
    # 诊断字段固定为十六进制，Position、DataLength和MessageDuration使用十进制。
    for token in fields[6:6 + size]:
        _unsigned(token, 16, 255, 'ASC CAN FD diagnostic payload byte')
    duration, extended, *timing = fields[6 + size:]
    _unsigned(duration, 10, 0xffffffffffffffff, 'ASC CAN FD error frame duration')
    flags = _unsigned(extended, 16, 31, 'ASC CAN FD extended error flags')
    for token in timing:
        _unsigned(token, 16, 0xffffffffffffffff, 'ASC CAN FD error frame CRC or bit timing')
    return flags


def _error_diagnostics(tokens: list[str], *, fd: bool) -> int | None:
    """验证错误帧的已知诊断尾，不将可能受损的诊断ID或DLC当成正常帧字段。

    参数: tokens为ErrorFrame之后的字段；fd表明是否为CAN FD布局。
    返回: 完整FD诊断的extFlags，其他已知形式返回None；无副作用。
    异常: ValueError为未知/残缺诊断或无效数值。
    """
    # 裸错误帧继续可用；FD附诊断按自身完整布局核验，不套用经典ECC尾。
    if not tokens:
        return
    if fd:
        return _fd_error_diagnostics(tokens)
    text = ' '.join(tokens)
    if re.fullmatch(r'ECC:\s*[01]{8}', text):
        return
    names = ['Flags', 'CodeExt', 'Code', 'ID', 'DLC', 'Position', 'Length']
    if len(tokens) != 21 or tokens[0::3] != names or tokens[1::3] != ['='] * 7:
        raise ValueError('ASC error frame diagnostics need an 8-bit ECC or complete Flags/CodeExt/Code/ID/DLC/Position/Length fields')
    # 此诊断格式明确使用0x前缀或十进制数，不跟随数据载荷的base头部。
    for name, value in zip(names, tokens[2::3]):
        hexadecimal = value.startswith(('0x', '0X'))
        _unsigned(value[2:] if hexadecimal else value, 16 if hexadecimal else 10,
                  0xffffffffffffffff, 'ASC error frame ' + name)


def _frame(tokens, base, seconds):
    """解析标准数据部分，精确检查长度。参数: tokens不含时间；base为10/16；seconds为兼容秒。

    返回: (LegacyRawFrame, DLC编码或None)。异常: ValueError为未知布局、身份或载荷错误。
    """
    # CAN FD标准顺序是CANFD 通道 方向 ID；经典CAN是通道 ID 方向 类型。
    if not tokens:
        raise ValueError('The ASC line has no frame or event')
    fd = tokens[0] == 'CANFD'
    if fd:
        tokens = tokens[1:]
    channel = _unsigned(tokens[0], 10, 65536, 'ASC channel')
    if channel == 0:
        raise ValueError('ASC channels start at 1')
    fields = dict(timestamp=seconds, channel=channel - 1, is_fd=fd, is_rx=True,
                  is_extended_id=False, is_remote_frame=False, is_error_frame=False,
                  bitrate_switch=False, error_state_indicator=False, arbitration_id=0, dlc=0, data=b'')
    rest = tokens[1:]
    if fd:
        direction, rest = rest[0], rest[1:]
    elif rest and rest[0].lower() == 'errorframe':
        # 经典错误帧没有独立方向字段；后面可能是ECC或CAN-Core诊断，不能当作方向。
        direction = 'Rx'
    else:
        direction = rest[1] if len(rest) > 1 else 'Rx'
    # 错误帧没有载荷，但FD格式仍明确给出方向，必须在提前返回前保存。
    # 方向不区分大小写（BUG-TIME-012：转换工具写小写rx/tx）；其他文字仍报原错误，不猜测方向。
    if direction.lower() not in ('rx', 'tx'):
        raise ValueError('The ASC direction must be Rx or Tx')
    fields['is_rx'] = direction.lower() == 'rx'
    if rest[0].lower() == 'errorframe':
        error_flags = _error_diagnostics(rest[1:], fd=fd)
        fields['is_error_frame'] = True
        if error_flags is not None:
            # CANFD通道也可能接收经典错误帧；使用扩展标志，不把部分诊断数据伪装成有效载荷。
            fields.update(is_fd=bool(error_flags & 1), bitrate_switch=bool(error_flags & 2),
                          error_state_indicator=bool(error_flags & 4))
        return LegacyRawFrame(**fields), None
    identifier = rest[0]
    extended = identifier[-1:].lower() == 'x'
    fields['is_extended_id'] = extended
    fields['arbitration_id'] = _unsigned(identifier[:-1] if extended else identifier,
                                        base, 0x1fffffff if extended else 0x7ff, 'ASC frame ID')
    if fd:
        rest = rest[1:]
        # 标准ASC可在ID后有一个符号名称；它不是载荷，也不从名称推断信号。
        if rest[0] not in ('0', '1'):
            rest = rest[1:]
        brs, esi, dlc_text, length_text, *payload = rest
        if brs not in ('0', '1') or esi not in ('0', '1'):
            raise ValueError('CAN FD BRS/ESI must be 0 or 1')
        code = _unsigned(dlc_text, base, 15, 'CAN FD DLC code')
        length = _unsigned(length_text, 10, 64, 'CAN FD payload length')
        if DLC_LENGTHS[code] != length:
            raise ValueError('The CAN FD DLC code does not match the real length')
        fields.update(bitrate_switch=brs == '1', error_state_indicator=esi == '1')
        # 可省略控制器计时尾；存在时必须是标准8个数值，不吞掉多余payload。
        tail = payload[length:]
        if len(tail) not in (0, 8):
            raise ValueError('Wrong number of CAN FD payload bytes or standard extra fields')
        for index, token in enumerate(tail):
            _unsigned(token, 16 if index >= 2 else 10, 0xffffffffffffffff, 'CAN FD extra field')
        payload = payload[:length]
    else:
        if len(rest) < 3:
            raise ValueError('A classic CAN line is missing the ID, direction or d/r type')
        _, _, frame_type, *tail = rest
        if frame_type not in ('d', 'r'):
            raise ValueError('The classic CAN type must be d or r')
        # 远程帧可省略DLC；None保留未知含义。兼容帧的0仅是内存占位，导出须看dlc_code。
        if frame_type == 'r' and not tail:
            fields['is_remote_frame'] = True
            return LegacyRawFrame(**fields), None
        if not tail:
            raise ValueError('A classic CAN data frame has no DLC')
        dlc_text, *payload = tail
        # 经典数据帧的DLC 9–15按CAN标准表示8字节（BUG-ASC-001）：CANoe从BLF导出时会原样写出E、F等编码，
        # 读取BLF同一帧时DLC保留原编码、数据8字节，这里一致。远程帧仍只接受0–8。
        code = _unsigned(dlc_text, base, 15 if frame_type == 'd' else 8, 'classic CAN DLC')
        length = min(code, 8)
        fields['is_remote_frame'] = frame_type == 'r'
        if fields['is_remote_frame']:
            length = 0
    if len(payload) != length:
        raise ValueError('The ASC payload does not match the stated length')
    # 远程帧和经典帧记录原DLC编码（0–8时等于字节数）；CAN FD记录实际字节数。
    fields['dlc'] = code if fields['is_remote_frame'] or not fd else length
    fields['data'] = bytes(_unsigned(item, base, 255, 'ASC payload byte') for item in payload)
    return LegacyRawFrame(**fields), code


def _repository_frame(tokens, base, seconds, version):
    """同次解析标准统计尾或显式Sclicer布局，再复用标准字段检查。

    参数: tokens为不含时间的有界字段；base为头部进制；seconds为兼容秒；version为选定版本。
    返回: (原帧快照, DLC编码)。异常: ValueError/IndexError为布局、统计身份或载荷错误。
    不探测后重新读取；同文件可含该版本规定的经典及FD行，未声明变体拒绝。
    """
    if not tokens:
        raise ValueError('The ASC line has no frame or event')
    if tokens[0] == 'CANFD':
        if version != 'sclicer-asc-v1':
            return _frame(tokens, base, seconds)
        # Sclicer样例顺序固定为CANFD 通道 ID 方向 BRS ESI d 十进制DLC 十进制长度。
        _, channel, identifier, direction, brs, esi, frame_type, code_text, length, *payload = tokens
        if frame_type != 'd':
            raise ValueError('sclicer-asc-v1 only accepts explicit CAN FD data lines')
        code = _unsigned(code_text, 10, 15, 'Sclicer decimal DLC code')
        if len(payload) != _unsigned(length, 10, 64, 'Sclicer payload length'):
            raise ValueError('The Sclicer payload does not match the stated length')
        normalized = ['CANFD', channel, direction, identifier, brs, esi,
                      format(code, 'x') if base == 16 else str(code), length, *payload]
        return _frame(normalized, base, seconds)
    # 错误帧的诊断Length属于独立布局，不能当成普通报文的统计尾。
    if len(tokens) > 1 and tokens[1].lower() == 'errorframe':
        return _frame(tokens, base, seconds)
    # 统计尾必须完整且字段名/顺序正确；不能把任意多余内容当注释丢掉。
    if 'Length' not in tokens:
        return _frame(tokens, base, seconds)
    position = tokens.index('Length')
    tail = tokens[position:]
    if (len(tail) != 9 or tail[0::3] != ['Length', 'BitCount', 'ID']
            or tail[1::3] != ['=', '=', '=']):
        raise ValueError('The ASC statistics tail must be Length = n BitCount = n ID = n')
    for item in tail[2::3]:
        _unsigned(item, 10, 0xffffffffffffffff, 'ASC statistics field')
    frame, code = _frame(tokens[:position], base, seconds)
    if int(tail[8], 10) != frame.arbitration_id:
        raise ValueError('The ASC statistics ID does not match the frame ID')
    return frame, code


class ASCRead:
    """拥有单个文件及固定行缓冲预算；完成、错误和取消均关闭，禁止中途重读。"""

    def __init__(self, spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, time_selector=None, previous_exact_time=None,
                 first_anchor_ns: int | None = None):
        """预约后打开一次。参数: spec为ASCSpec；budget为共享账本；check_cancel为可选无参回调。

        time_selector可选接收原帧并返回bool，仅核选中帧的先后顺序；None严格核所有时间。
        所有帧仍返回原时间供必要的来源范围统计，relative增量仍逐行累加。
        previous_exact_time为上一文件最近参与检查的Decimal秒，已含偏移；只作比较状态。
        first_anchor_ns为同一来源首个文件的日期参照，只在交界回退时用来给出逐文件offset建议。
        返回: 可迭代reader。异常: 类型、预算、打开失败；清理失败附asc_read_cleanup_owner。
        """
        if type(retain_original) is not bool or type(retain_source_time) is not bool:
            raise TypeError('The original/export time choice must be bool')
        if first_anchor_ns is not None and type(first_anchor_ns) is not int:
            raise TypeError('The date reference of the first file must be integer nanoseconds')
        self._first_anchor_ns = first_anchor_ns
        self._retain_original=retain_original
        self._retain_source_time=retain_source_time
        if time_selector is not None and not callable(time_selector):
            raise TypeError('The ASC time selector must be callable')
        if previous_exact_time is not None and (type(previous_exact_time) is not Decimal
                                               or not previous_exact_time.is_finite()):
            raise TypeError('The ASC comparison time must be finite Decimal seconds')
        self._time_selector = time_selector
        if type(spec) is not ASCSpec or not isinstance(budget, ResourceBudget):
            raise TypeError('ASCRead needs an ASCSpec and a ResourceBudget')
        if check_cancel is not None and not callable(check_cancel):
            raise TypeError('The cancel check must be callable')
        # 先安装关闭责任，再预约/打开；构造失败也保留恢复owner。
        self.spec, self._budget, self._check_cancel = spec, budget, check_cancel
        self._file, self._fixed_cost, self._held_cost, self._closed = None, 0, 0, False
        self.line_number = self.count = 0
        self._base = self._mode = None
        # 日期均为不带时区的当地时间纳秒。header为date行；pending为尚未用首条事件核对的触发块；
        # measure为“距测量开始”的参照；origin为relative分析零点；record为当前块的记录时钟参照。
        self._header_ns = self._pending_ns = self._measure_ns = self._origin_ns = self._record_ns = None
        self._header_fraction = self._pending_fraction = False
        # 首个计时行之前尚未确定参照；每个新触发块再次等待其首条事件核对。
        self._started = self._decided = False
        self._shift_ns = 0  # 逐文件start相对文件自身日期的平移，只作用于记录时钟与epoch。
        self._export_delta = spec.file_offset_ns  # 导出时钟减分析基准（未加offset）的整数差。
        self.anchor_ns = None  # 首个记录时钟参照，连续分卷报错时用来给出按日期计算的建议。
        self.anchor_has_fraction = False  # 该参照日期是否写到秒以下；只到秒时分卷交界可能重叠。
        self._block_ns, self._elapsed = 0, Decimal(0)
        self._last_exact = previous_exact_time
        # 快速路径记录的最近检查时刻（含offset的精确整数纳秒）；读取Decimal视图时再物化。
        self._fast_last_ns = None
        self.first_exact_time = None  # 当前文件首个参与顺序检查的时刻，含无CAN帧的计时行。
        try:
            _reserve_owned_ram(self, MAX_ASC_LINE_CHARS * 64 + 8192, '_fixed_cost')
            self._file = spec.path.open('rb')
        except BaseException as error:
            _cleanup_owner(self, error, 'asc_read_cleanup_owner', 'ASC reading')
            raise

    @property
    def closed(self):
        """提供真实关闭状态。参数: 无。返回: bool。异常: 无。
        """
        return self._closed

    @property
    def last_exact_time(self):
        """返回最近参与检查的精确秒值，供连续文件接续比较。

        参数: 无。返回: Decimal或None，已含日期参考和offset；空文件保留前序值。
        异常: 无。不向逐帧记录或输出增加另一套时间，关闭后仍可取得该比较状态。
        """
        self._materialize_order()
        return self._last_exact

    def _materialize_order(self):
        """把快速路径的整数纳秒比较状态转成原Decimal秒视图。参数: 无。返回: None。异常: 无。"""
        if self._fast_last_ns is not None:
            self._last_exact = _seconds_from_ns(self._fast_last_ns)
            self._fast_last_ns = None

    def __iter__(self):
        """返回本次读取。参数: 无。返回: self。异常: 无；不启动第二次扫描。
        """
        return self

    @staticmethod
    def _measurement_closer(reference: int, block: int, measured: Decimal, restarted: Decimal) -> bool:
        """比较两种解释下首条事件离触发块开始时刻的远近。

        参数: reference为“距测量开始”解释的参照日期；block为触发块日期（均为当地时间纳秒）；
            measured为该解释下首条事件的行时间秒；restarted为“本块重新计时”时的行时间秒。
        返回: bool，官方解释至少一样近时为True（相等取官方）。异常: 无。
        """
        # 两种解释都用块开始时刻核对：官方解释下事件在参照+行时间，重计解释下在块开始+行时间。
        with localcontext() as context:
            context.prec = MAX_ASC_LINE_CHARS + 32
            return abs(Decimal(reference - block).scaleb(-9) + measured) <= abs(restarted)

    def _resolve(self, value: Decimal) -> None:
        """在首个计时行或新触发块的首条事件处确定行时间所加的参照日期。

        参数: value为本行时间文字的精确秒（relative模式为与上一事件之差）。
        返回: None；更新分析基准、记录时钟参照及导出差值。
        异常: ValueError为epoch缺日期、无日期记录后才出现触发块日期或int64越界。
        规则: 没有触发块时参照date行；首块同时有date行与块日期且两者不同，按首条事件更贴近
            块开始的一种取date行（距测量开始）或块日期（python-can等工具的写法）；后续触发块
            同样在“距测量开始”和“本块重新计时”中选择，可由spec强制。
        """
        mode, pending = self.spec.trigger_block_time, self._pending_ns
        if not self._started:
            # 首个计时行：只有一种日期时直接采用；两者相同时结果一样。
            header = self._header_ns
            if pending is None or header is None or header == pending:
                reference = pending if pending is not None else header
                fraction = self._pending_fraction if pending is not None else self._header_fraction
            elif mode == 'measurement' or mode == 'auto' and self._measurement_closer(header, pending, value, value):
                reference, fraction = header, self._header_fraction
            else:
                reference, fraction = pending, self._pending_fraction
            self._measure_ns = self._origin_ns = reference
            # 逐文件start替代本文件自身日期；没有日期时把start当作行时间零点。
            if self.spec.start_ns is not None:
                self._shift_ns = self.spec.start_ns - (0 if reference is None else reference)
                fraction = self.spec.start_ns % 10**9 != 0
        else:
            # 只有新触发块会重新等待核对；无日期记录之后才出现块日期时前面记录的时刻无法确定。
            if self._measure_ns is None:
                raise ValueError('A trigger block date appears after records without a date, so the times of those records cannot be known')
            measured = self._elapsed + value if self._mode == 'relative' else value
            if mode == 'measurement' or mode == 'auto' and self._measurement_closer(self._measure_ns, pending, measured, value):
                reference, fraction = self._measure_ns, self.anchor_has_fraction
            else:
                # 本块重新计时：relative累加从块开始重新算，参照改为块日期。
                reference, fraction = pending, self._pending_fraction
                self._elapsed = Decimal(0)
        record = self.spec.start_ns if reference is None else reference + self._shift_ns
        if self.spec.time_reference == 'epoch':
            if record is None:
                raise ValueError('An ASC with calendar time has no date header; write start for the file in its paths item to give the start time')
            block = record - self.spec.timezone_offset_minutes * 60 * 10**9
        else:
            block = 0 if reference is None else reference - self._origin_ns
        self._block_ns = require_int64_ns(block)
        self._record_ns = None if record is None else require_int64_ns(record)
        # 导出时钟=分析基准+差值：有日期时差值把分析基准换回记录时钟，没有日期时加逐文件偏移。
        self._export_delta = self.spec.file_offset_ns if record is None else record - self._block_ns
        if not self._started and record is not None:
            self.anchor_ns, self.anchor_has_fraction = record, fraction
        self._started, self._decided, self._pending_ns = True, True, None

    def _line(self, line):
        """解释一行。参数: line有界去空白文本。返回: RawCANRecord或元数据None。异常: 格式错误。
        """
        # 注释和已知非数据头不参与时间；未知内容拒绝，不能静默漏帧。
        if not line or line.startswith('//'):
            return None
        lower = line.lower()
        if lower.startswith('date '):
            # 已有计时行后再改日期会使前后记录的参照不一致，按原规则拒绝。
            if self.count or self._started:
                raise ValueError('The ASC date cannot be defined again in the middle of the data')
            self._header_ns, self._header_fraction = _calendar_ns(line.split(None, 1)[1])
            return None
        if lower.startswith('base '):
            if self.count or self._base is not None:
                raise ValueError('The ASC number base can be defined only once, in the header')
            match = re.fullmatch(r'base\s+(hex|dec)\s+timestamps\s+(absolute|relative)', lower)
            if match is None:
                raise ValueError('The ASC header needs base hex/dec timestamps absolute/relative')
            self._base, self._mode = (16 if match[1] == 'hex' else 10), match[2]
            return None
        if lower in ('internal events logged', 'no internal events logged', 'end triggerblock'):
            return None
        if lower.startswith('begin triggerblock '):
            # 块日期先挂起，等本块首条事件按两种解释核对后再决定参照。
            self._pending_ns, self._pending_fraction = _calendar_ns(line.split(None, 2)[2])
            self._decided = False
            return None
        if self._base is None:
            raise ValueError('The ASC data has no base/timestamps header before it')
        # 常见经典数据行走等价快速路径；任何不完全符合的行返回None，继续原完整解析。
        if self._base == 16 and self._mode == 'absolute' and self._decided and line[0].isdigit():
            record = self._fast_data_line(line)
            if record is not None:
                return record
        timestamp, *tokens = line.split()
        if not _TIMESTAMP.fullmatch(timestamp):
            raise ValueError('ASC times must be non-negative decimal seconds')
        # relative先精确累加再舍入；逐条先舍入会把两次0.5ns都变成0，丢掉真实的1ns。
        source = anchor = None
        with localcontext() as context:
            context.prec = MAX_ASC_LINE_CHARS + 32
            value = Decimal(timestamp)
            # 首个计时行或新触发块的首条事件先确定参照日期，再累计本行时间。
            if not self._decided:
                self._resolve(value)
            self._elapsed = self._elapsed + value if self._mode == 'relative' else value
            exact = Decimal(self._block_ns).scaleb(-9) + self._elapsed
            converted = convert_time(exact, 's')
            # 导出时钟只在保留原帧时计算；有日期时单独舍入记录时钟，保证与分析时间同样精确。
            if self._retain_source_time:
                if self._record_ns is None:
                    source = checked_add_ns(converted.time_ns, self._export_delta)
                else:
                    source = convert_time(Decimal(self._record_ns).scaleb(-9) + self._elapsed, 's').time_ns
                    anchor = self._record_ns
        ns = checked_add_ns(converted.time_ns, self.spec.offset_ns)
        # 完整读取保留先核时间再核载荷的错误顺序；选择模式元数据只推进relative时钟。
        if self._time_selector is None:
            self._check_order(exact)
        # 测量开始事件只占时间；规范德文版示例写作“Start der Messung”。
        if ' '.join(tokens).lower() in ('start of measurement', 'start der messung'):
            return None
        # 状态事件也占relative时间，只在完成上面的时钟推进后跳过。
        if _status_event(tokens):
            return None
        # 标准入口同次处理可选统计尾；Sclicer FD仍须显式选择，不在失败后重读或换格式。
        frame, code = _repository_frame(tokens, self._base, ns / 10**9, self.spec.parser_version)
        # 不把无关帧当作已选时间序列的前点，仍保留其原始时间供范围统计。
        if self._time_selector is not None and self._time_selector(frame):
            self._check_order(exact)
        return RawCANRecord(frame, ns, self.spec.path, self.line_number, self.count,
                            timestamp if self._retain_original else None, self.spec.parser_version, code, converted.quantized,
                            source, anchor)

    def _fast_data_line(self, line):
        """解析hex/absolute头下的标准经典数据帧；结果与原_repository_frame/_frame路径逐字段相同。

        调用前参照日期已确定（首个计时行和新触发块首条事件由慢路径处理）。
        接受经典DLC 0–F（9–F表示8字节，记录原编码）及行尾完整的标准统计尾
        `Length = n BitCount = n ID = n`（PERF-ASC-01）。
        参数: line为已去空白、以数字开头的数据行。返回: RawCANRecord，或None表示
            本行不完全符合快速条件（FD、错误/远程帧、不完整或不一致的统计尾、多余字段、
            超过9位小数秒、非两位十六进制载荷等），由原解析器处理并报告原错误。
        异常: ValueError仅为时间回退（与原路径相同的消息和检查时机）。
        条件: 时间≤9位小数时纳秒换算无舍入，量化标志为False；所有范围与原_unsigned一致。
        """
        # 原解析会遵守调用者的指数边界与钳位设置；非常规范围沿原路径报告原错误。
        # 常规范围覆盖整个int64纳秒域，精度和舍入模式不应改变精确时间比较。
        context = getcontext()
        if context.Emax < 9 or context.Emin > -9 or context.clamp:
            return None
        tokens = line.split()
        if len(tokens) < 6:
            return None
        stamp, channel, identifier, direction, kind, dlc_text = tokens[:6]
        # 常见方向写法直接查表得到是否接收；查不到（其他大小写或非方向文字）时交原解析处理或报错。
        is_rx = _FAST_DIRECTIONS.get(direction)
        if kind != 'd' or is_rx is None or len(dlc_text) != 1 or dlc_text not in _FAST_DLC_TEXT:
            return None
        code = int(dlc_text, 16)
        length = min(code, 8)
        # 行尾可为空，或为完整的标准统计尾（9个字段）；其他数量交原解析报告原错误。
        tail = tokens[6 + length:]
        if tail and (len(tail) != 9 or tail[0::3] != _STATISTICS_NAMES or tail[1::3] != _STATISTICS_EQUALS):
            return None
        payload = tokens[6:6 + length]
        if len(payload) != length:
            return None
        if any(len(item) != 2 for item in payload):
            return None
        try:
            # 两位一组拼接后fromhex只接受十六进制字符，等同逐字节[0-9a-fA-F]+且≤255。
            data = bytes.fromhex(''.join(payload))
        except ValueError:
            return None
        if not channel.isascii() or not channel.isdigit() or len(channel) > 5:
            return None
        channel_value = int(channel)
        extended = identifier[-1:] in ('x', 'X')
        identity = identifier[:-1] if extended else identifier
        if channel_value == 0 or channel_value > 65536 or len(identity) > 8 or not _HEX_DIGITS.fullmatch(identity):
            return None
        arbitration = int(identity, 16)
        if arbitration > (0x1fffffff if extended else 0x7ff):
            return None
        if tail:
            # 统计字段须为不超过64位的十进制非负整数，尾部ID须等于报文ID；否则交原解析报错。
            numbers = tail[2::3]
            if not all(_DEC_DIGITS.fullmatch(item) for item in numbers):
                return None
            values = [int(item, 10) for item in numbers]
            if any(value > 0xffffffffffffffff for value in values) or values[2] != arbitration:
                return None
        if not stamp.isascii() or not _TIMESTAMP.fullmatch(stamp):
            return None
        whole, _, fraction = stamp.partition('.')
        if len(fraction) > 9 or len(whole) > 11:
            return None
        # 段起点 + 绝对秒；≤9位小数时与Decimal累加后最近偶数舍入的结果完全相同。
        source_ns = self._block_ns + int(whole) * 1_000_000_000 + (int(fraction.ljust(9, '0')) if fraction else 0)
        ns = source_ns + self.spec.offset_ns
        if not (INT64_MIN <= source_ns <= INT64_MAX and INT64_MIN <= ns <= INT64_MAX):
            return None
        # 经典帧记录原DLC编码（0–8时等于字节数），与原_frame相同。
        frame = _raw_frame_from_validated_fields(ns / 10**9, arbitration, extended, False, False, channel_value - 1,
                                                 code, data, False, is_rx, False, False)
        # 有效行的时间检查结果与原“先查时间再查载荷”相同；选择模式仍只检查所选帧。
        if self._time_selector is None or self._time_selector(frame):
            if self._fast_last_ns is not None:
                if ns < self._fast_last_ns:
                    raise ValueError('Time goes backwards in the ASC source')
            elif self._last_exact is not None and _seconds_from_ns(ns) < self._last_exact:
                # 本文件首次检查就早于前序时刻，说明是分卷交界回退，给出按日期的处理建议。
                if self.first_exact_time is None:
                    raise ValueError(self._boundary_message(_seconds_from_ns(ns)))
                raise ValueError('Time goes backwards in the ASC source')
            if self.first_exact_time is None:
                self.first_exact_time = _seconds_from_ns(ns)
            self._last_exact, self._fast_last_ns = None, ns
        # 导出时钟与分析基准只差一个整数；≤9位小数无舍入，直接相加即与慢路径逐位相同。
        if not self._retain_source_time:
            return _raw_record_from_validated_fields(frame, ns, self.spec.path, self.line_number, self.count,
                stamp if self._retain_original else None, self.spec.parser_version, code, False)
        return _raw_record_from_validated_fields(frame, ns, self.spec.path, self.line_number, self.count,
            stamp if self._retain_original else None, self.spec.parser_version, code, False,
            checked_add_ns(source_ns, self._export_delta), self._record_ns)

    def _check_order(self, exact):
        """拒绝所需时间序列回退，包括舍入后相同的亚纳秒回退。

        参数: exact为已解析、尚未加offset的Decimal秒。返回: None。异常: ValueError为回退。
        只保存最近参与检查的时刻；不排序、不钳平，也不改写返回报文。
        """
        self._materialize_order()
        # 每个文件可能使用不同显式偏移；比较状态必须与返回坐标使用相同原点。
        shifted = exact
        if self.spec.offset_ns:
            with localcontext() as context:
                context.prec = MAX_ASC_LINE_CHARS + 32
                shifted = exact + Decimal(self.spec.offset_ns).scaleb(-9)
        if self._last_exact is not None and shifted < self._last_exact:
            # 前序时刻只可能来自上一文件时，这是分卷交界回退，单独说明原因与办法。
            if self.first_exact_time is None:
                raise ValueError(self._boundary_message(shifted))
            raise ValueError('Time goes backwards in the ASC source')
        if self.first_exact_time is None:
            self.first_exact_time = shifted
        self._last_exact = shifted

    def _boundary_message(self, current: Decimal) -> str:
        """组织分卷交界回退说明。参数: current为本文件首个检查时刻（含偏移，早于前序）。返回: 英文说明。异常: 无。"""
        # 已有逐文件偏移（手写或运行开始自动补的，FIX-RIGID-01/B2）时不再建议按日期写offset，只说明整秒日期或顺序问题。
        return boundary_message(self._last_exact, current, relative=self.spec.time_reference == 'relative' and not self.spec.file_offset_ns,
                                name=self.spec.path.name,
                                current_anchor=self.anchor_ns,
                                first_anchor=self._first_anchor_ns if self._first_anchor_ns is not None else self.anchor_ns,
                                current_fraction=self.anchor_has_fraction)

    def __next__(self):
        """读取到下一帧或EOF。参数: 无。返回: RawCANRecord。异常: 定位格式错、I/O或取消原错。

        完成/失败后释放自有资源；已返回前缀不会重复。取消回调在每个物理行前检查。
        """
        if self._closed:
            raise StopIteration
        try:
            while True:
                if self._check_cancel is not None:
                    self._check_cancel()
                # 先按有界原字节取得一个物理行，再解码，避免文本缓冲提前解码后续坏行。
                raw = self._file.readline(MAX_ASC_LINE_CHARS * 4 + 1)
                if not raw:
                    self.close()
                    raise StopIteration
                self.line_number += 1
                if len(raw) > MAX_ASC_LINE_CHARS * 4:
                    raise CANTextError(self.spec.path, self.line_number, 'An ASC line is longer than 65536 bytes')
                try:
                    encoding = ('utf-8' if self.spec.encoding.lower() == 'utf-8-sig'
                                and self.line_number != 1 else self.spec.encoding)
                    line = raw.decode(encoding, errors='strict')
                except UnicodeError as error:
                    raise CANTextError(self.spec.path, self.line_number, 'ASC encoding error') from error
                if len(line) > MAX_ASC_LINE_CHARS:
                    raise CANTextError(self.spec.path, self.line_number, 'An ASC line is longer than 16384 characters')
                try:
                    record = self._line(line.strip())
                except (ValueError, IndexError, OverflowError) as error:
                    raise CANTextError(self.spec.path, self.line_number, str(error)) from error
                if record is not None:
                    self.count += 1
                    return record
        except BaseException as error:
            _cleanup_owner(self, error, 'asc_read_cleanup_owner', 'ASC reading')
            raise

    def close(self):
        """关闭自有文件再归还预算，可重试。参数: 无。返回: None。异常: 关闭或预算原错。
        """
        if self._closed:
            return
        if self._file is not None:
            _close_file_handle(self._file)
            self._file = None
        if self._fixed_cost:
            _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._time_selector = None
        self._closed = True

    def __enter__(self):
        """支持显式读取上下文。参数: 无。返回: self。异常: 无。
        """
        return self

    def __exit__(self, exception_type, error, traceback):
        """保留原错并收尾。参数: exception_type/error/traceback异常信息。返回: False。异常: 无原错时的关闭失败。
        """
        if error is None:
            self.close()
        else:
            _cleanup_owner(self, error, 'asc_read_cleanup_owner', 'ASC reading')
        return False
