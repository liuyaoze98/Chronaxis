"""逐行读取标准ASC及Sclicer布局，返回带物理行号的真实CAN记录。

支持标准经典CAN及统计尾、远程/错误帧和CAN FD数据行。时间按Vector《ASC Logging Format
Specification》v1.4.6：base头的absolute是“距测量开始”的秒数，relative是“距上一条事件”
的秒数；date行与Begin Triggerblock行写不带时区的当地日期时间（英文12小时制带am/pm，
德文版24小时制及德文星期/月份）。行时间加到“参照日期”上得到记录时钟：没有触发块时
参照date行；有触发块时，以块开始时刻为核对基准，在“距测量开始”和“本块重新计时”两种
解释中取首条事件最贴近块开始的一种（相等取官方），也可由ASCSpec强制。relative分析
时间以首个参照日期为零，epoch分析时间为记录时钟减去显式时区。导出另用记录时钟及其
参照日期，没有日期时用行时间加逐文件偏移。日期/进制/通道/载荷长度严格检查；时间顺序
默认全检，实际计算可限定所需帧。未知行拒绝，不从头回退或修复输入文件。
CAN FD行有标准与Sclicer两种写法：ASCSpec的parser_version写auto时，ASCRead在读之前按文件里的CAN FD行认出是哪一种
（detect_asc_layout，BUG-ASC-008），认定后整份文件按这一种读；写了具体版本的严格按所写的读。
只拥有一个有界文本行和当前记录；向调用方交出的记录若长期保留，须由调用方计费。
模块导入及ASCSpec构造无文件操作；ASCRead显式创建时预约预算并只读打开文件（auto时先另外只读打开一次认写法）。
"""

from dataclasses import dataclass, replace
from datetime import date
import os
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
# CAN FD行的BRS、ESI只能是这两种写法；行尾8个附加字段以一个空格相连时的写法，前两个十进制、其余十六进制。
_FD_BITS = frozenset('01')
_FD_EXTRA = re.compile(r'[0-9]{1,19} [0-9]{1,19}(?: [0-9A-Fa-f]{1,16}){6}')
# BUG-TIME-012：方向按规范写Rx/Tx；部分转换工具（如CSVConvert）写成rx/tx或RX/TX。大小写不改变含义，
# 快速路径直接接受这几种常见写法（值为是否接收），其他大小写组合交给原解析按不区分大小写处理。
_FAST_DIRECTIONS = {'Rx': True, 'Tx': False, 'rx': True, 'tx': False, 'RX': True, 'TX': False}
DLC_LENGTHS =(0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
# 只交出指定报文时的整块扫描（PERF-ROUND3-01）。开关设为0时保持逐行读取，用于对照与排查。
ASC_BLOCKS = os.environ.get('CHRONAXIS_ASC_BLOCKS', '1') != '0'
# 每块读入的字节数；一块文本、前面补换行后的副本和事件位置表按它的4倍估算。
_ASC_BLOCK_BYTES = 1 << 20
_ASC_BLOCK_COST = 4 * _ASC_BLOCK_BYTES
# 预算余量至少这么多才用整块扫描（与BLF整块扫描的余量相同），余量小的计划保持逐行读取。
ASC_BLOCK_HEADROOM = 2 * _ASC_BLOCK_COST
# “普通数据行”的开头：时间、通道、报文ID、方向、d或r。以它开头的行是经典帧或远程帧，没有别的含义；
# 不以它开头的行（文件头、注释、触发块、状态与统计行、错误帧、写法不规范的行）都要照原样逐行解析；写法规整的CAN FD行另见_FD_LINE。
_PLAIN_LINE = rb'[ \t]*\d+(?:\.\d+)?[ \t]+\d+[ \t]+[0-9A-Fa-f]+[xX]?[ \t]+(?:Rx|Tx|rx|tx|RX|TX)[ \t]+[dr][ \t]'
# 写法规整的CAN FD数据行（MF4-01/E1）：整行都核对过，逐行解析一定接受，所以只交出指定报文时，别的报文的这种行可以整段跳过，不会漏报错误。
# 字段依次为：时间、CANFD、通道（1至9999）、方向、ID、可选的名称、BRS、ESI、DLC编码与对应的字节数、数据字节（各隔一个空格）、
# 可选的8个附加字段（前两个十进制，其余十六进制）；后面是行尾。
_FD_LINE = (
    rb'[ \t]*\d{1,9}(?:\.\d{1,9})?[ \t]+CANFD[ \t]+0*[1-9]\d{0,3}[ \t]+(?:Rx|Tx|rx|tx|RX|TX)[ \t]+'
    rb'(?:0*[01]?[0-9A-Fa-f]{1,7}[xX]|0*[0-7]?[0-9A-Fa-f]{1,2})[ \t]+(?:(?![01][ \t])[!-~]{1,200}[ \t]+)?[01][ \t]+[01][ \t]+(?:'
    + b'|'.join(b'[%x%X][ \\t]+%d' % (code, code, size) + b'[ \\t][0-9A-Fa-f][0-9A-Fa-f]' * size for code, size in enumerate(DLC_LENGTHS))
    + rb')(?:(?:[ \t]+\d{1,19}){2}(?:[ \t]+[0-9A-Fa-f]{1,16}){6})?[ \t]*\r?\n')
# 一块处理完的标记。
_BLOCK_DONE = object()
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
    parser_version: str = 'vector-asc-v1'  # 标准布局含统计尾；statistics保留显式入口；sclicer为另一种CAN FD行写法；auto由ASCRead在读之前按文件内容在标准与sclicer之间认定。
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
        if (self.parser_version not in ('auto', 'vector-asc-v1', 'vector-asc-statistics-v1', 'sclicer-asc-v1')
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


# 认CAN FD行的写法时读的范围（BUG-ASC-008）：先读文件开头_LAYOUT_HEAD_BYTES，每次读_LAYOUT_PROBE_BYTES；
# 开头没有CAN FD行、文件又更大时，再在文件1/4、1/2、3/4处与末尾各读一段_LAYOUT_PROBE_BYTES。
_LAYOUT_HEAD_BYTES = 1 << 20
_LAYOUT_PROBE_BYTES = 1 << 18
# 一条CAN FD行开头的字段：时间、CANFD、通道、第4个字段、第5个字段（各字段后面须是空白，免得把读到一半的字段当成完整的）。
# 标准写法第4个字段是方向（时间 CANFD 通道 方向 ID …），Sclicer写法第5个字段是方向（时间 CANFD 通道 ID 方向 …）。
_LAYOUT_LINE = re.compile(rb'^[ \t]*\d+(?:\.\d+)?[ \t]+CANFD[ \t]+\S+[ \t]+(\S+)(?=[ \t\r\n])(?:[ \t]+(\S+)(?=[ \t\r\n]))?', re.MULTILINE)
_LAYOUT_DIRECTIONS = (b'rx', b'tx')


def _layout_in(window: bytes) -> 'str | None':
    """在文件的一段内容里，按第一条能认出的CAN FD行判断写法。

    参数: window为文件里的一段字节，可以从一行中间开始、在一行中间结束。
    返回: 'vector-asc-v1'、'sclicer-asc-v1'，或None（这一段里没有能认出写法的CAN FD行）。异常: 无。
    """
    # 绝大多数没有CAN FD的文件在这里就返回，不必逐行匹配。
    if b'CANFD' not in window:
        return None
    for match in _LAYOUT_LINE.finditer(window):
        # 方向不区分大小写，与逐行解析相同；两个位置都不是方向的行（写坏的行）不作依据，接着看下一条。
        if match[1].lower() in _LAYOUT_DIRECTIONS:
            return 'vector-asc-v1'
        if match[2] is not None and match[2].lower() in _LAYOUT_DIRECTIONS:
            return 'sclicer-asc-v1'
    return None


def detect_asc_layout(path: Path) -> str:
    """没有指明写法时，看文件里的CAN FD行是哪一种写法（BUG-ASC-008，2026-12-28用户确认“自动认出”）。

    流程: 先读文件开头1 MiB（分4次、每次256 KiB），遇到第一条能认出的CAN FD行就定；开头没有、文件又比1 MiB大时，
    再在文件1/4、1/2、3/4处与末尾各读256 KiB找。都没有CAN FD行（例如只有经典帧）时按标准写法。
    参数: path为ASC文件。返回: 'vector-asc-v1'或'sclicer-asc-v1'。
    异常: 无；文件打不开时返回'vector-asc-v1'，由随后正式打开文件的地方照常报错。
    副作用与边界: 只读打开并关闭文件，最多读约2 MiB，同一时刻只持有256 KiB，这段临时内存不记入资源账本；
    一段的首尾可能切在一行中间，被切开的那一行认不出时看后面的行。同一个文件里混用两种写法不在支持范围，仍在读到另一种行时报错。
    """
    try:
        with open(path, 'rb') as handle:
            for _ in range(_LAYOUT_HEAD_BYTES // _LAYOUT_PROBE_BYTES):
                window = handle.read(_LAYOUT_PROBE_BYTES)
                found = _layout_in(window)
                if found is not None:
                    return found
                if len(window) < _LAYOUT_PROBE_BYTES:
                    # 文件已经读完。
                    return 'vector-asc-v1'
            size = os.fstat(handle.fileno()).st_size
            # 四个位置去重、去掉落在已读开头里的，按先后读。
            starts = sorted({size * part // 4 for part in (1, 2, 3)} | {size - _LAYOUT_PROBE_BYTES})
            for start in starts:
                if start < _LAYOUT_HEAD_BYTES:
                    continue
                handle.seek(start)
                found = _layout_in(handle.read(_LAYOUT_PROBE_BYTES))
                if found is not None:
                    return found
    except OSError:
        pass
    return 'vector-asc-v1'


def resolved_asc_spec(spec: 'ASCSpec') -> 'ASCSpec':
    """把parser_version为auto的读取规格换成认出写法后的规格；其余规格原样返回。

    参数: spec为ASCSpec。返回: parser_version不是auto的ASCSpec（auto时是换了这一项的新对象，其余各项不变）。
    异常: 无。副作用: auto时按detect_asc_layout读文件的几小段。
    """
    if spec.parser_version != 'auto':
        return spec
    return replace(spec, parser_version=detect_asc_layout(spec.path))


def _calendar_ns(text: str) -> tuple[int, bool]:
    """解析date行或Begin Triggerblock行的日期时间，得到不带时区的当地时间纳秒。

    参数: text为关键字之后的文字，官方顺序为<星期> <月> <日> <时刻> [am|pm] <年>。
    返回: (以1970-01-01 00:00为零的整数纳秒, 时刻是否有不为0的小数秒)；不换算任何时区。
        `04:02:22.000`这样写出了毫秒但小数部分全为0的时刻算整秒（BUG-ASC-004），与BLF文件头按数值判断一致。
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
    # CANoe的日期行总写3位毫秒；只有小数部分不为0才算“写到秒以下”，否则.000会让整秒日期被当成精确时刻（BUG-ASC-004）。
    return require_int64_ns(value), bool(fraction.strip('0'))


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
        if fd and rest and rest[0].lower() in ('rx', 'tx'):
            # ID在方向前面，是Sclicer写法的CAN FD行却按标准写法读（显式写了标准版本，或自动认写法时取的几段里没有CAN FD行）：说明怎么办。
            raise ValueError('The ASC direction must be Rx or Tx. This CAN FD line has the ID before the direction, which is the sclicer-asc-v1 layout: '
                             'write reader.version: sclicer-asc-v1 for this source in a config file')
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
                 first_anchor_ns: int | None = None, project_ids: frozenset | None = None, project_channel: int | None = None,
                 plain_sink: 'Callable | None' = None):
        """预约后打开一次。参数: spec为ASCSpec；budget为共享账本；check_cancel为可选无参回调。

        time_selector可选接收原帧并返回bool，仅核选中帧的先后顺序；None严格核所有时间。
        所有帧仍返回原时间供必要的来源范围统计，relative增量仍逐行累加。
        previous_exact_time为上一文件最近参与检查的Decimal秒，已含偏移；只作比较状态。
        first_anchor_ns为同一来源首个文件的日期参照，只在交界回退时用来给出逐文件offset建议；
        project_ids（PERF-ROUND3-01）为只需要交出的报文ID集合：给出后，其他普通数据行不再逐行解析，只计帧数并按每段
        首尾两行更新first_ns、last_ns，这些行里的格式错误不再报出（2026-12-18用户确认），须同时给time_selector，
        且它只对这些报文为真；写法规整的CAN FD行整行核对过再跳过（MF4-01/E1），文件头、注释、触发块、状态行、错误帧及一切不规范的行仍逐行解析，
        base不是hex、timestamps不是absolute时照旧逐行读取；
        project_channel为要交出的报文所在的通道（从0起，None不限）；
        plain_sink（PERF-ROUND3-01/G5，供`inspect`按列统计全部帧）为callable(行时间, 分析平移, 记录时间差, 日期参照, 帧型, 字段列)：
        给出后，连续的经典数据帧行与CAN FD数据帧行整段核对、解析成列，一段调用一次，不为这些行建记录；行时间为int64纳秒数组，
        加分析平移得分析时刻，加记录时间差得记录时间，日期参照为纳秒或None，帧型与字段列（FrameColumns）的含义见direct_frames。
        这些行的核对条件见scan_asc_block，只比逐行读取更严；其余的行，以及一段里有时间回退时的整段，照常逐行解析并作为记录交出或报错。
        须不带time_selector、不保留原文。
        返回: 可迭代reader。异常: 类型、预算、打开失败；清理失败附asc_read_cleanup_owner。
        """
        if type(spec) is not ASCSpec or not isinstance(budget, ResourceBudget):
            raise TypeError('ASCRead needs an ASCSpec and a ResourceBudget')
        # parser_version为auto时先认出CAN FD行的写法（BUG-ASC-008）；下面选读法、解析各行、记录里的parser_version都用认出的这一种。
        spec = resolved_asc_spec(spec)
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
        # Sclicer布局的CAN FD行字段先后不同，按标准写法核对的快速读法都不能用在它上面，照旧逐行解析。
        self._standard_fd = spec.parser_version != 'sclicer-asc-v1'
        # 整块扫描的状态：_block_pattern找出“特殊行与目标行”前面的换行；_buf是前面补了一个换行的当前块，
        # _cursor是下一条未处理行之前那个换行的位置，_events是本块各事件行之前换行的位置。
        self._block_pattern = self._buf = self._events = None
        # 整段解析：_plain_sink是接收者；_scanned是当前块整批核对的结果；_line_until是当前块里要逐行解析到的位置（整段解析放弃的那一段）。
        self._plain_sink, self._scanned, self._line_until = None, None, 0
        if plain_sink is not None:
            if not callable(plain_sink) or time_selector is not None or retain_original or project_ids is not None:
                raise TypeError('plain_sink needs a callable and a full read without original text or a frame projection')
            if ASC_BLOCKS and self._standard_fd:
                self._plain_sink = plain_sink
        self._cursor = self._event_at = self._block_cost = 0
        # 只交出指定报文时，全部帧的最早、最晚分析纳秒（含跳过的行）；其余读法为None。
        self.first_ns = self.last_ns = None
        self._projecting = project_ids is not None
        if project_ids is not None:
            if type(project_ids) is not frozenset or any(type(item) is not int for item in project_ids) or time_selector is None:
                raise TypeError('project_ids needs a frozenset of integer frame IDs and a time selector')
            if project_channel is not None and type(project_channel) is not int:
                raise TypeError('project_channel must be an integer or None')
            if (ASC_BLOCKS and 0 < len(project_ids) <= 512 and all(0 <= item <= 0x1fffffff for item in project_ids)
                    and (project_channel is None or 0 <= project_channel < 65536)):
                # ID按十六进制文本匹配：允许前导0与大小写；通道按十进制文本，同样允许前导0。
                names = '|'.join('0*' + ''.join(char if char.isdigit() else f'[{char}{char.lower()}]' for char in format(item, 'X'))
                                 for item in sorted(project_ids))
                channel = r'\d+' if project_channel is None else '0*' + str(project_channel + 1)
                channel, names = channel.encode('ascii'), rb'[ \t]+(?:' + names.encode('ascii') + rb')[xX]?[ \t]'
                target = (rb'[ \t]*\d+(?:\.\d+)?[ \t]+(?:' + channel + names + rb'|CANFD[ \t]+' + channel + rb'[ \t]+[A-Za-z]{2}' + names + rb')')
                self._block_pattern = re.compile(rb'\n(?:(?=' + target + rb')|(?!' + _PLAIN_LINE + rb')'
                                                 + (rb'(?!' + _FD_LINE + rb')' if self._standard_fd else b'') + rb')')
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
        """解析hex/absolute头下的标准经典数据帧与CAN FD数据帧；结果与原_repository_frame/_frame路径逐字段相同。

        调用前参照日期已确定（首个计时行和新触发块首条事件由慢路径处理）。
        接受经典DLC 0–F（9–F表示8字节，记录原编码）及行尾完整的标准统计尾
        `Length = n BitCount = n ID = n`（PERF-ASC-01）。
        参数: line为已去空白、以数字开头的数据行。返回: RawCANRecord，或None表示
            本行不完全符合快速条件（错误/远程帧、不完整或不一致的统计尾、多余字段、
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
        fast, switch, passive = channel == 'CANFD', False, False
        if fast:
            # CAN FD行（MF4-01/E1）：时间、CANFD、通道、方向、ID、[名称]、BRS、ESI、DLC编码、字节数、数据字节、[8个附加字段]。
            channel, direction, identifier = tokens[2:5]
            fields = tokens[5:] if dlc_text in _FD_BITS else tokens[6:]
            if not self._standard_fd or len(fields) < 4 or fields[0] not in _FD_BITS or fields[1] not in _FD_BITS:
                return None
            switch, passive, dlc_text = fields[0] == '1', fields[1] == '1', fields[2]
        # 常见方向写法直接查表得到是否接收；查不到（其他大小写或非方向文字）时交原解析处理或报错。
        is_rx = _FAST_DIRECTIONS.get(direction)
        if not fast and kind != 'd' or is_rx is None or len(dlc_text) != 1 or dlc_text not in _FAST_DLC_TEXT:
            return None
        code = int(dlc_text, 16)
        if fast:
            length = DLC_LENGTHS[code]
            # 行尾可为空，或为8个附加字段；它们只核对写法，不进结果。
            payload, extra, tail = fields[4:4 + length], fields[4 + length:], None
            if fields[3] != str(length) or extra and not (len(extra) == 8 and _FD_EXTRA.fullmatch(' '.join(extra))):
                return None
        else:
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
        # 经典帧记录原DLC编码（0–8时等于字节数），CAN FD帧记录字节数，与原_frame相同。
        frame = _raw_frame_from_validated_fields(ns / 10**9, arbitration, extended, False, False, channel_value - 1,
                                                 length if fast else code, data, fast, is_rx, switch, passive)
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

    def _physical(self, raw: bytes):
        """处理一个物理行：计行号、查长度、解码、解释。

        参数: raw为一行的原始字节（可带行尾换行）。
        返回: RawCANRecord，或这一行不是报文时为None。
        异常: CANTextError为行过长、编码错误或格式错误，带物理行号。
        """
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
            return self._line(line.strip())
        except (ValueError, IndexError, OverflowError) as error:
            raise CANTextError(self.spec.path, self.line_number, str(error)) from error

    def _blocks_ready(self) -> bool:
        """当前能否按块扫描：十六进制、absolute时间、参照日期已确定。参数: 无。返回: bool。异常: 无。"""
        return self._base == 16 and self._mode == 'absolute' and self._decided

    def _note_ns(self, ns: int) -> None:
        """把一帧的分析纳秒计入全部帧的最早、最晚时间。参数: ns为分析纳秒。返回: None。异常: 无。"""
        if self.first_ns is None or ns < self.first_ns:
            self.first_ns = ns
        if self.last_ns is None or ns > self.last_ns:
            self.last_ns = ns

    def _note_line(self, buf: bytes, start: int, stop: int) -> None:
        """取一条跳过的普通数据行的时间计入最早、最晚时间，换算结果与逐行读取相同。

        参数:
            buf: 当前块。
            start: 这一行第一个字节的位置。
            stop: 这一行行尾换行的位置。
        返回: None。
        异常: 无。时间超出可表示范围的行不计入（逐行读取会在这一行报错；用不到的行不再报出）。
        做法: 不超过9位小数时纳秒换算没有舍入，直接用整数算；超过9位小数（或整数部分很长）时
            与逐行读取一样用十进制精确相加再按同一个函数舍入，所以两种读法得到的首末时间逐纳秒相同。
        """
        stamp = buf[start:stop].split(None, 1)[0]
        whole, _, fraction = stamp.partition(b'.')
        if len(whole) <= 11 and len(fraction) <= 9:
            source_ns = self._block_ns + int(whole) * 1_000_000_000 + (int(fraction.ljust(9, b'0')) if fraction else 0)
            ns = source_ns + self.spec.offset_ns
            if INT64_MIN <= ns <= INT64_MAX:
                self._note_ns(ns)
            return
        try:
            with localcontext() as context:
                context.prec = MAX_ASC_LINE_CHARS + 32
                exact = Decimal(self._block_ns).scaleb(-9) + Decimal(stamp.decode('ascii'))
                ns = checked_add_ns(convert_time(exact, 's').time_ns, self.spec.offset_ns)
        except (ValueError, ArithmeticError):
            return
        self._note_ns(ns)

    def _skip(self, buf: bytes, cursor: int, position: int) -> None:
        """计入一段跳过的普通数据行：每行算一帧，时间按这一段的首尾两行计入。

        参数:
            buf: 当前块。
            cursor: 这一段第一行之前那个换行的位置。
            position: 这一段最后一行行尾换行的位置，大于cursor。
        返回: None。
        异常: 无。这些行不逐行解析，其中的格式错误与时间乱序不再报出。
        """
        count = buf.count(b'\n', cursor, position)
        self.line_number += count
        self.count += count
        self._note_line(buf, cursor + 1, buf.index(b'\n', cursor + 1))
        if count > 1:
            self._note_line(buf, buf.rindex(b'\n', cursor, position) + 1, position)

    def _bulk(self, buf: bytes, cursor: int, position: int) -> int:
        """把一段整批核对通过的数据帧行按列交给plain_sink（PERF-ROUND3-01/G5、MF4-01/E1）。

        参数:
            buf: 当前块。
            cursor: 这一段第一行之前那个换行的位置。
            position: 这一段最后一行行尾换行的位置，大于cursor。
        返回: 0表示整段已交出；正数表示要逐行解析到这个位置为止（调用方按行处理，由逐行解析交出记录或报错）。
        异常: plain_sink的原错误。
        这一段里除了空行都是scan_asc_block核对通过的行（_block_events按它没有通过的行分段），这里只再查时间在int64范围内且不回退。
        本文件还没有“上一条参与检查的时间”（文件开头、触发块之后）时，先把第一行交给逐行解析建立比较点。
        """
        if self._fast_last_ns is None:
            return buf.index(b'\n', cursor + 1)
        block = self._scanned
        # buf前面补过一个换行，所以第k行之前那个换行在buf里的位置就是这一行在整批核对的文本里的起点。
        lines = block.line_start.searchsorted((cursor, position))
        begin, end = block.fast_index.searchsorted(lines).tolist()
        if begin < end:
            stamps = block.fast_stamp[begin:end]
            shift, delta = self._block_ns + self.spec.offset_ns, self._block_ns + self._export_delta
            low, high = int(stamps.min()), int(stamps.max())
            if (int(stamps[0]) + shift < self._fast_last_ns or bool((stamps[1:] < stamps[:-1]).any())
                    or not INT64_MIN <= low + min(self._block_ns, shift, delta) or not high + max(self._block_ns, shift, delta) <= INT64_MAX):
                return position
            self._fast_last_ns = int(stamps[-1]) + shift
            self.count += end - begin
            self._plain_sink(stamps, shift, delta, self._record_ns, block.fast_kind[begin:end], block.columns.take(slice(begin, end)))
        self.line_number += int(lines[1] - lines[0])
        return 0

    def _block_events(self) -> list:
        """找出当前块里从游标起要逐行解析的行，给出它们之前那个换行的位置（升序），最后一项是块末尾的换行。
        参数: 无。返回: int列表，至少一项。异常: 无。
        只交出指定报文时用正则找；按列统计全部帧时整批核对这一块（每块一次），没有通过的行就是要逐行解析的。"""
        if self._plain_sink is None:
            return [match.start() for match in self._block_pattern.finditer(self._buf, self._cursor)]
        if self._scanned is None:
            # 整批核对在直接导出的ASC模块里，它也导入本模块；用到时才导入，其他读法不必为此加载。
            from ..results.direct_asc import scan_asc_block
            self._scanned = scan_asc_block(self._buf[1:], True)
        start = self._scanned.line_start[self._scanned.slow_index]
        return start[start.searchsorted(self._cursor):].tolist() + [len(self._buf) - 1]

    def _load_block(self) -> bool:
        """读入下一块文本（到行尾为止）。参数: 无。返回: 读到内容为True，文件结束为False。异常: CANTextError为行过长；预算错误。"""
        data = self._file.read(_ASC_BLOCK_BYTES)
        if not data:
            return False
        if not data.endswith(b'\n'):
            rest = self._file.readline(MAX_ASC_LINE_CHARS * 4 + 1)
            data += rest
            if len(rest) > MAX_ASC_LINE_CHARS * 4 and not rest.endswith(b'\n'):
                raise CANTextError(self.spec.path, self.line_number + data.count(b'\n') + 1, 'An ASC line is longer than 65536 bytes')
        # 前面补一个换行，每一行（含第一行）之前就都有一个换行；文件最后一行没有换行时补上。
        self._buf = b'\n' + data + (b'' if data.endswith(b'\n') else b'\n')
        self._cursor, self._events, self._scanned, self._line_until = 0, None, None, 0
        return True

    def _next_in_block(self):
        """在当前块里前进到下一条要交出的记录。

        参数: 无。
        返回: RawCANRecord；或_BLOCK_DONE表示这一块处理完了。
        异常: 与逐行读取同样的CANTextError（只对实际解析的行）。
        做法: 先找出要逐行解析的行（_block_events）——只交出指定报文时是“不是普通数据行的行”和“通道与ID是目标的行”，
            两个这样的行之间全是用不到的数据行，整段计数后跳过；按列统计时是整批核对没有通过的行，其余整段交给接收者。
            找到的行照原样逐行解析。遇到使参照日期待定的行（新的触发块）后，逐行处理到重新确定为止。
        """
        buf = self._buf
        end = len(buf) - 1
        while True:
            if not self._blocks_ready() or self._cursor < self._line_until:
                start = self._cursor + 1
                if start > end:
                    self._buf = None
                    return _BLOCK_DONE
                stop = buf.index(b'\n', start)
                self._cursor, self._events = stop, None
                record = self._physical(buf[start:stop + 1])
                if record is not None:
                    return record
                continue
            if self._events is None:
                self._events, self._event_at = self._block_events(), 0
            # 块里最后一个换行之后没有内容，它总会被找出来，所以这里不会越界。
            position = self._events[self._event_at]
            self._event_at += 1
            if position > self._cursor:
                if self._plain_sink is not None:
                    until = self._bulk(buf, self._cursor, position)
                    if until:
                        # 这一段（或它的第一行）要逐行解析：回到循环开头按行处理到until为止，事件表到时重建。
                        self._line_until, self._events = until, None
                        continue
                else:
                    self._skip(buf, self._cursor, position)
                self._cursor = position
            if position == end:
                self._buf = None
                return _BLOCK_DONE
            stop = buf.index(b'\n', position + 1)
            self._cursor = stop
            record = self._physical(buf[position + 1:stop + 1])
            if record is not None:
                return record

    def __next__(self):
        """读取到下一帧或EOF。参数: 无。返回: RawCANRecord。异常: 定位格式错、I/O或取消原错。

        完成/失败后释放自有资源；已返回前缀不会重复。取消回调在每个物理行前检查（整块扫描时在每条实际解析的行前）。
        """
        if self._closed:
            raise StopIteration
        try:
            while True:
                if self._check_cancel is not None:
                    self._check_cancel()
                if self._buf is not None:
                    record = self._next_in_block()
                    if record is _BLOCK_DONE:
                        continue
                elif (self._block_pattern is not None or self._plain_sink is not None) and self._blocks_ready():
                    if not self._block_cost:
                        # 整批核对时一块里各种下标、掩码与各列同时存在，按一块文本的20倍估算。
                        cost = _ASC_BLOCK_COST * (5 if self._plain_sink is not None else 1)
                        # 预算余量不够时保持逐行读取，不因换读法而超预算。
                        if self._budget.ram_bytes + 2 * cost > self._budget.memory_budget_bytes:
                            self._block_pattern = self._plain_sink = None
                            continue
                        _reserve_owned_ram(self, cost, '_block_cost')
                    if not self._load_block():
                        self.close()
                        raise StopIteration
                    continue
                else:
                    # 先按有界原字节取得一个物理行，再解码，避免文本缓冲提前解码后续坏行。
                    raw = self._file.readline(MAX_ASC_LINE_CHARS * 4 + 1)
                    if not raw:
                        self.close()
                        raise StopIteration
                    record = self._physical(raw)
                if record is not None:
                    self.count += 1
                    # 要求只交出指定报文时，不论实际按块还是逐行读，都由读取器统计全部帧的首末时间。
                    if self._projecting:
                        self._note_ns(record.time_ns)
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
        self._buf = self._events = None
        if self._block_cost:
            _release_owned_ram(self, self._block_cost, '_block_cost')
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
