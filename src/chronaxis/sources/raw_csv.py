"""直接把原始报文CSV/TXT读成带原行定位的CAN记录，不经过ASC中间文件。

CANCSVSpec使用不可变的原始报文列布局并声明时间/进制/通道起点。CANCSVRead只读打开一次，
逐记录经标准库CSV语法解析后提取所需列，严格核时间、ID、帧型、DLC和载荷。
CSV记录可以跨物理行，但整条记录字节数有界；任何错误停止并关闭，不静默跳过。
数字时间必须明确单位，日内时间默认禁止回退。clock-ms-us-v1明确把最后两段
分别解释为毫秒和微秒，例如.151.2为.151002秒；普通clock不自动采用这一规则。
模块不加载DBC/旧reader，不解码或保存整文件，已返回记录的长期保留由消费层计费。

读法（FIX-CSV-01）：常见写法的来源按块整批解析（raw_csv_batch.scan_csv_block），个别读不通的行仍交给这里的逐行解析
（BoundCANCSVLayout.map_row、CSVClock.parse、_csv_frame），由它交出记录或报出原来的错误；不适合整批解析的来源、
出现双引号的文件从那一块起整段逐行解析。两种读法交出的记录、行号、计数与报错相同。BATCH_PARSE_ENABLED为False时
一律逐行解析，供同一输入对照两种读法。

只解析用得到的行（PERF-ROUND3-01/G4）：调用方只用得到几种报文时，整批解析先只读每一行的报文ID——ID读得出、又不是要用的报文，
这一行就此跳过，不再解析也不再核对它的时间、数据和其余单元格，其中的写法错误与时间回退不再报出；ID读不出的行、目标报文的行照常
完整核对。按ID跳行（selected_ids）一直这样做；只交出指定ID（emit_frame_ids）时由调用方用skip_unused_rows决定，那时每一块的
第一行与最后一行也完整解析，来源的首末时间由它们给出。这时两种读法只在写法规范的文件上交出相同的记录：逐行解析仍核对全部行。
同一种读法下，限定了ID的读取器还能把一段要交出的行整段给调用方（peek_run、commit_run、leave_run），供它不建记录直接解码。
"""

import codecs
from collections import deque
import csv
from dataclasses import dataclass, field
from datetime import timezone, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
import re

import numpy as np

from ..legacy.records import LegacyRawFrame
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..results.errors import BudgetExceededError
from ..timebase.conversion import convert_time, checked_add_ns, parse_datetime_ns, require_int64_ns
from .raw_can import RawCANRecord, CANTextError
from .raw_csv_batch import CSVBatchPlan, CSVBatchUnavailable, CSVBlock, CSV_BLOCK_BYTES, SCAN_COST_FACTOR, scan_csv_block
from .raw_csv_layout import CANCSVLayout, MAX_COLUMNS

# 同一表记录即使引号未闭合也不能无限累积；预算按整条记录的最坏文本/分列开销预约。
MAX_CSV_RECORD_BYTES = 65536
DAY_NS = 86400 * 10**9
FD_LENGTHS = (0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64)
# False时一律逐行解析，供同一输入对照两种读法（测试用）；正常运行保持True。
BATCH_PARSE_ENABLED = True
_INT64_MIN, _INT64_MAX = -(2**63), 2**63 - 1


@dataclass(frozen=True)
class CSVTimeSpec:
    """声明时间文字含义，固定偏移只施加一次，不用电脑日期或时区补值。"""

    format: str = 'numeric'  # numeric、clock、clock-ms-us-v1或iso8601，必须显式选择。
    unit: str = 's'  # numeric的s/ms/us/ns，其他格式只接受默认s，避免无效配置。
    offset_ns: int = 0  # 数值固定平移；日内时间可据明确原点映射到会话。
    timezone_offset_minutes: int | None = None  # 仅ISO无时区文本的显式补充。
    rollover_min_drop_ns: int | None = None  # 两种日内格式可选：回退至少此纳秒数才按次日解释。

    def __post_init__(self):
        """校验时间政策。参数: 无。返回: None。异常: 类型、格式、单位、时区或午夜规则非法。
        """
        # 每种写法只采用一种含义；不依文字长度猜秒/毫秒，也不默认跨午夜。
        if self.format not in ('numeric','clock','clock-ms-us-v1','iso8601') or self.unit not in ('s','ms','us','ns'):
            raise ValueError('Unsupported CSV time format or unit')
        # 日内和ISO文字已有单位，不能再额外乘一次numeric单位。
        if self.format != 'numeric' and self.unit != 's':
            raise ValueError('Non-numeric times cannot have a numeric unit')
        # 偏移必须能进入纳秒时间轴；只有无时区ISO文字可补显式时区。
        require_int64_ns(self.offset_ns)
        zone = self.timezone_offset_minutes
        if zone is not None and (self.format != 'iso8601' or type(zone) is not int or not -1439 <= zone <= 1439):
            raise ValueError('Only ISO times can have a time zone offset in whole minutes')
        # 午夜只适用于日内时钟；阈值为严格正值且小于一天，避免把任意乱序当作换日。
        drop = self.rollover_min_drop_ns
        if drop is not None and (self.format not in ('clock','clock-ms-us-v1') or type(drop) is not int or not 0 < drop < DAY_NS):
            raise ValueError('The midnight threshold needs a time-of-day format and integer nanoseconds between 0 and one day')


@dataclass(frozen=True)
class CANCSVSpec:
    """冻结单文件原始报文来源；布局/时间声明不打开输入或加载DBC。"""

    path: Path  # CSV/TXT只是文件名，不用于推断格式。
    layout: CANCSVLayout  # 编码、分隔符、列/中文映射及明确固定值。
    time: CSVTimeSpec = field(default_factory=CSVTimeSpec)  # 时间解释单独声明。
    id_base: int | str = 'auto'  # 0x十六进制、0b二进制、无前缀十进制；裸十六进制表可显式选16。
    length_base: int = 10  # DLC/字节数列的明确进制，原始CSV的0x08应设16。
    channel_origin: int = 0  # 原列从0或1开始，统一转换为0基通道。
    payload_style: str = 'spaced'  # spaced逐字节，或contiguous连续偶数位十六进制。

    def __post_init__(self):
        """核静态来源契约。参数: 无。返回: None。异常: 声明类型或不支持选项。
        """
        if not isinstance(self.path,Path) or type(self.layout) is not CANCSVLayout or type(self.time) is not CSVTimeSpec:
            raise TypeError('CANCSVSpec needs a Path, a CANCSVLayout and a CSVTimeSpec')
        # 逐物理行字节定位要求LF可单字节分隔，其他编码不能假报准确行号。
        if codecs.lookup(self.layout.encoding).name not in ('utf-8','utf-8-sig','ascii','gbk','cp1252','iso8859-1'):
            raise ValueError('Raw CAN CSV does not support this line encoding')
        # 进制与通道起点由配置决定，bool不能借Python的整数继承关系混入。
        if not (type(self.id_base) is str and self.id_base == 'auto'
                or type(self.id_base) is int and self.id_base in (10,16)):
            raise ValueError('The CSV ID base must be auto, 10 or 16')
        if type(self.length_base) is not int or self.length_base not in (10,16):
            raise ValueError('The CSV length base must be 10 or 16')
        if type(self.channel_origin) is not int or self.channel_origin not in (0,1) or self.payload_style not in ('spaced','contiguous'):
            raise ValueError('Wrong CSV channel origin or payload layout')


def _uint(value, base, maximum, label):
    """解析明确进制的非负整数。参数: value文字/int；base进制；maximum上限；label定位。

    返回: int。异常: ValueError为符号/字符/隐式转换或越界，不允许bool/下划线。
    """
    # 已映射整数直接校范围；文字仅允许声明进制的数字，不隐式接受float或bool。
    if type(value) is int:
        result = value
    elif type(value) is str:
        if base == 'auto':
            prefix = value[:2].lower()
            base = 16 if prefix == '0x' else 2 if prefix == '0b' else 10
            if prefix == '0b':
                value = value[2:]
        text = value[2:] if base == 16 and value[:2].lower() == '0x' else value
        pattern = r'[0-9a-fA-F]+' if base == 16 else r'[01]+' if base == 2 else r'[0-9]+'
        if not re.fullmatch(pattern,text):
            raise ValueError(label+' has an invalid character or number base')
        result = int(text,base)
    else:
        raise ValueError(label+' must be text or an integer')
    # 不按ID大小改变标准/扩展标志，也不截断超出字段范围的数值。
    if not 0 <= result <= maximum:
        raise ValueError(label+' is out of range')
    return result


def _payload(text, style):
    """严格读取十六进制载荷，不补零/截短。参数: text原文字、style布局。返回: bytes。异常: 格式/长度错误。
    """
    # 连续格式必须完整匹配偶数字符数，不能把缺半字节的文字补成一个字节。
    if style == 'contiguous':
        if len(text) > 128 or not re.fullmatch(r'(?:[0-9a-fA-F]{2})*',text):
            raise ValueError('A joined payload must be an even number of hex digits, at most 64 bytes')
        return bytes.fromhex(text)
    # 每字节允许一或两位hex，内部空白分隔；不吞0x前缀、控制字段或额外坏字节。
    parts = text.split()
    if len(parts) > 64 or any(not re.fullmatch(r'[0-9a-fA-F]{1,2}',value) for value in parts):
        raise ValueError('A separated payload must be at most 64 hex bytes')
    return bytes(int(value,16) for value in parts)


class CSVClock:
    """保存一次来源的时间进度，默认拒绝回退，显式阈值才把大幅日内回退解释为次日。"""

    def __init__(self, spec):
        """只建立状态。参数: spec为CSVTimeSpec。返回: 时钟。异常: 类型错误。
        """
        if type(spec) is not CSVTimeSpec:
            raise TypeError('CSVClock needs a CSVTimeSpec')
        self.spec, self._last_ns, self._last_clock_ns, self._day_offset = spec, None, None, 0

    def parse(self, value):
        """按声明转换并推进。参数: value映射后的时间文字/int。返回: (int64纳秒,量化bool)。异常: 格式/时区/回退/越界。
        """
        # 失败前只修改局部候选状态，错误时间不能污染下一次显式调用。
        if type(value) not in (str,int) or type(value) is str and len(value) > MAX_CSV_RECORD_BYTES:
            raise ValueError('A CSV time must be finite text or an integer')
        day_offset,last_clock = self._day_offset,self._last_clock_ns
        if self.spec.format == 'numeric':
            result = convert_time(value,self.spec.unit)
            ns, quantized = result.time_ns, result.quantized
        elif self.spec.format == 'iso8601':
            # 仅用声明的时区补充无时区ISO输入，不读取执行电脑的时区。
            zone = self.spec.timezone_offset_minutes
            tz = None if zone is None else timezone(timedelta(minutes=zone))
            result = parse_datetime_ns(value,source_timezone=tz)
            ns, quantized = result.time_ns, result.quantized
        else:
            # 两种日内格式各自严格匹配；不能根据一行文字临时切换时间含义。
            if type(value) is not str:
                raise ValueError('A time of day must be text with hours, minutes and seconds')
            grouped = self.spec.format == 'clock-ms-us-v1'
            pattern = (r'([0-9]{2}):([0-9]{2}):([0-9]{2})\.([0-9]{1,3})\.([0-9]{1,3})'
                       if grouped else r'(\d{2}):(\d{2}):(\d{2})(\.\d+)?')
            match = re.fullmatch(pattern,value)
            if match is None:
                expected = 'HH:MM:SS.ms.us, with the last two parts from 0 to 999' if grouped else 'HH:MM:SS[.fraction]; several fraction parts need clock-ms-us-v1'
                raise ValueError('A time of day must be '+expected)
            hour,minute,second = (int(match[index]) for index in (1,2,3))
            if hour > 23 or minute > 59 or second > 59:
                raise ValueError('Hours, minutes or seconds of the time of day are out of range')
            if grouped:
                # 两段是各自的整数单位，不按字符拼接小数；微秒规则不引入float舍入。
                clock_ns = (hour*3600+minute*60+second)*10**9 + int(match[4])*10**6 + int(match[5])*1000
                quantized = False
            else:
                # 普通小数秒仍沿既有Decimal转纳秒协议，保留更细输入的量化事实。
                with localcontext() as context:
                    context.prec = MAX_CSV_RECORD_BYTES + 32
                    seconds = Decimal(hour*3600+minute*60+second) + Decimal(match[4] or '0')
                    result = convert_time(seconds,'s')
                clock_ns, quantized = result.time_ns, result.quantized
            # 只在明确允许且回退量达到阈值时进入次日；小幅乱序仍是错误。
            if self._last_clock_ns is not None and clock_ns < self._last_clock_ns:
                drop = self.spec.rollover_min_drop_ns
                if drop is None or self._last_clock_ns-clock_ns < drop:
                    raise ValueError('The CSV time of day goes backwards without meeting the midnight rule')
                day_offset = checked_add_ns(day_offset,DAY_NS)
            ns = checked_add_ns(day_offset,clock_ns)
            last_clock = clock_ns
        ns = checked_add_ns(ns,self.spec.offset_ns)
        # 排序在公开纳秒时间轴核对；更细的文本精度由quantized和raw_time明确保留。
        if self._last_ns is not None and ns < self._last_ns:
            raise ValueError('Time goes backwards in the CSV source')
        self._last_ns,self._day_offset,self._last_clock_ns = ns,day_offset,last_clock
        return ns,quantized


def _csv_frame(values, spec, time_ns, flag_resolver=None):
    """把已明确映射的列转换成原帧，不按载荷/ID大小猜帧型。

    参数: values规范字段映射、spec来源声明、time_ns精确纳秒；flag_resolver仅补缺少的帧型。
    返回: (LegacyRawFrame, DLC编码或None)。异常: ID/通道/载荷/标志/DLC不一致。
    """
    # 布局已校验身份枚举；ID范围按显式标准/扩展标志决定，通道转为0基。
    fd,extended,frame_type = values.get('is_fd'),values.get('is_extended'),values['frame_kind']
    identifier = _uint(values['frame_id'],spec.id_base,0x1fffffff,'CSV ID')
    channel = _uint(values['channel'],10,65536,'CSV channel') - spec.channel_origin
    if channel < 0:
        raise ValueError('The CSV channel is below the channel origin')
    if fd is None or extended is None:
        if flag_resolver is None:
            raise ValueError('The CSV has no is_extended or is_fd; add them to the column mapping, or use an analysis with a DBC to detect them')
        extended, fd = flag_resolver(channel, identifier, extended, fd)
    if type(extended) is not bool or type(fd) is not bool or not extended and identifier > 0x7ff:
        raise ValueError('The CSV frame ID does not match the standard/extended setting')
    # DLC编码和载荷字节数分别解析，CAN FD的编码9对应12字节，不能混用。
    # 经典数据帧的DLC 9–15按CAN标准表示8字节（BUG-ASC-002），与ASC、BLF读取同一帧一致；
    # 经典远程帧和错误帧的编码上限仍为8。
    data = _payload(values['data'],spec.payload_style)
    code = (_uint(values['dlc_code'],spec.length_base,15 if fd or frame_type == 'data' else 8,'CSV DLC code')
            if 'dlc_code' in values else None)
    length = (_uint(values['payload_length'],spec.length_base,64 if fd else 8,'CSV payload length')
              if 'payload_length' in values else len(data))
    if len(data) != length:
        raise ValueError('The CSV payload length does not match the real number of bytes')
    if frame_type == 'remote':
        # 远程请求的DLC可非零，实际载荷必须为空；FD协议没有远程帧。
        if fd or data or code is None:
            raise ValueError('A remote frame must be classic CAN with no payload and a DLC code')
        dlc = code
    elif frame_type == 'error':
        # 当前错误帧格式不接受数据载荷；不伪造普通数据帧或用它参与DBC解码。
        if data or code not in (None,0):
            raise ValueError('A CSV error frame must have no payload and length 0')
        code,dlc = None,0
    else:
        # 数据帧必须同时满足实际载荷长度和协议DLC；缺编码时才由长度导出。
        # 经典帧编码9–15对应8字节；记录的DLC保留原编码（0–8时等于字节数），CAN FD记录实际字节数。
        expected = None if code is None else FD_LENGTHS[code] if fd else min(code, 8)
        if code is not None and expected != length:
            raise ValueError('The CSV DLC code does not match the payload length')
        if fd and length not in FD_LENGTHS:
            raise ValueError('The CAN FD byte count has no valid DLC code')
        if code is None:
            code = FD_LENGTHS.index(length) if fd else length
        dlc = length if fd else code
    brs,esi = values.get('bitrate_switch',False),values.get('error_state_indicator',False)
    # FD专用标志不能套在经典帧上；float秒仅为既有原帧模型的兼容表示。
    if not fd and (brs or esi):
        raise ValueError('Classic CAN cannot have the FD BRS/ESI flags')
    return LegacyRawFrame(timestamp=time_ns/10**9,arbitration_id=identifier,is_extended_id=extended,
                          is_remote_frame=frame_type=='remote',is_error_frame=frame_type=='error',channel=channel,
                          dlc=dlc,data=data,is_fd=fd,is_rx=values.get('is_rx'),bitrate_switch=brs,
                          error_state_indicator=esi),code


class _CSVLines:
    """把一次有界表记录的物理行交给标准CSV解析器，位置/字节累计由父reader持有。"""

    def __init__(self, owner):
        """借用父对象。参数: owner为CANCSVRead。返回: 行迭代器。异常: 无。
        """
        self.owner = owner

    def __iter__(self):
        """不重新打开文件。参数: 无。返回: self。异常: 无。
        """
        return self

    def __next__(self):
        """提供一个实际物理行。参数: 无。返回: 含换行str。异常: EOF、定位编码错、超限或取消。
        """
        owner = self.owner
        if owner._check_cancel is not None:
            owner._check_cancel()
        # 配额在CSV读取每条表记录前归零；跨引号的多行仍共用一个65536字节上限。
        remaining = MAX_CSV_RECORD_BYTES-owner._record_bytes
        raw = owner._file.readline(remaining+1)
        if not raw:
            raise StopIteration
        # 实际读到物理行才推进计数；超长记录定位其开始行，坏编码定位当前物理行。
        owner.line_number += 1
        owner._record_bytes += len(raw)
        if owner._record_bytes > MAX_CSV_RECORD_BYTES:
            raise CANTextError(owner.spec.path,owner._record_start,'A CSV record is longer than 65536 bytes')
        encoding = owner._encoding
        # BOM只在文件第一行解释；后续单元格开头相同字节应保留为实际内容。
        if encoding == 'utf-8-sig' and owner.line_number != 1:
            encoding = 'utf-8'
        try:
            return raw.decode(encoding,errors='strict')
        except UnicodeError as error:
            raise CANTextError(owner.spec.path,owner.line_number,'CSV encoding error') from error


class CANCSVRead:
    """拥有一个文件、CSV语法迭代器和时钟，正常/失败/取消均关闭自有资源。

    读法有两种，交出的记录相同：常见写法的来源按块整批解析（raw_csv_batch），个别读不通的行、不适合整批解析的来源
    与出现双引号之后的部分用标准库逐行解析。
    emit_frame_ids给出时只交出这些ID（channel给出时还要在这个0基通道上）的记录；其余行照常核对写法与时间先后，
    计入count与first_ns、last_ns，但不建记录——除非skip_unused_rows为True，那时其余行只读ID（见文件说明），都计入count，
    first_ns、last_ns取自实际解析了的行（目标行、每块首末行）。first_ns、last_ns为已读各行的最早、最晚时间
    （按ID跳过的行不计），first_line为其中第一行的物理行号。
    """

    def __init__(self, spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, flag_resolver=None,
                 selected_ids=None, emit_frame_ids: 'tuple[int, ...] | None' = None, channel: 'int | None' = None,
                 block_bytes: int = CSV_BLOCK_BYTES, skip_unused_rows: bool = False):
        """预约并只读打开一次。参数: spec为CANCSVSpec、budget共享预算、check_cancel无参取消回调；selected_ids仅在不需全原帧/来源时间的入口限定ID；
        emit_frame_ids为只交出的报文ID（全部行仍然核对）；channel为配合emit_frame_ids的0基通道（None表示不限通道）；block_bytes为整批解析每块的字节数（测试用小值）；
        skip_unused_rows配合emit_frame_ids（PERF-ROUND3-01/G4）：为True时，整批解析里ID不在emit_frame_ids内的行只读ID，
        不再解析和核对其余字段、也不参与时间先后的核对；每一块的第一行与最后一行仍完整解析，来源的首末时间由它们给出。
        逐行解析（来源不适合整批解析时）不受它影响，仍核对全部行。

        返回: reader，不预读数据。异常: 类型/预算/I/O原错；清理失败保raw_csv_cleanup_owner。
        """
        if type(retain_original) is not bool or type(retain_source_time) is not bool:
            raise TypeError('The original/export time choice must be bool')
        self._retain_original=retain_original
        self._retain_source_time=retain_source_time
        if flag_resolver is not None and not callable(flag_resolver):
            raise TypeError('flag_resolver must be callable')
        self._flag_resolver = flag_resolver
        for values in (selected_ids, emit_frame_ids):
            if values is not None and (type(values) is not tuple or len(values)>4096
                    or any(type(value) is not int or not 0 <= value <= 0x1fffffff for value in values)):
                raise ValueError('The needed CSV IDs must be a finite tuple of valid integers')
        if selected_ids is not None and emit_frame_ids is not None:
            raise ValueError('Skipping CSV rows by ID and giving out only some IDs cannot be used together')
        if channel is not None and (type(channel) is not int or channel < 0):
            raise ValueError('The CSV output channel must be a non-negative integer')
        if type(block_bytes) is not int or block_bytes < 1:
            raise ValueError('The CSV block size must be a positive integer')
        self._selected_ids = None
        # 构造错误在取得文件和预算之前拒绝，不向外暴露半初始化来源。
        if type(spec) is not CANCSVSpec or not isinstance(budget,ResourceBudget):
            raise TypeError('CANCSVRead needs a CANCSVSpec and a ResourceBudget')
        if check_cancel is not None and not callable(check_cancel):
            raise TypeError('The CSV cancel check must be callable')
        # 先登记全部资源归属和进度，构造任意后续步骤失败都可由同一close回收。
        self.spec,self._budget,self._check_cancel = spec,budget,check_cancel
        self._encoding = codecs.lookup(spec.layout.encoding).name
        self._file,self._reader,self._bound,self._clock = None,None,None,None
        self._fixed_cost,self._held_cost,self._closed,self._initialized = 0,0,False,False
        self.line_number,self.count,self._record_bytes,self._record_start = 0,0,0,1
        self._time_position = None
        # 整批解析的状态：做法、当前块的记录流、上一块剩下的半行、块的内存预约；帧格式查询结果按（通道，ID）缓存。
        self._plan,self._batch,self._carry,self._block_cost,self._block_bytes = None,None,b'',0,block_bytes
        # 整批解析时按“段”前进：_block为当前块，_pieces为它各段的生成器，_run_records为正在逐条交出的那一段的记录流，
        # _ahead为已经取出、还没处理的下一项（一段，或逐行解析出的一条记录）。_batch不再使用，保留属性供旧代码判断。
        self._block = self._pieces = self._run_records = self._ahead = None
        self._run_left = 0  # 正在逐条交出的那一段还剩几条没交。
        self._flag_cache = {}
        self._emit = self._emit_array = self._selected_array = None
        self._emit_channel = channel
        if type(skip_unused_rows) is not bool:
            raise TypeError('skip_unused_rows must be a bool')
        # 识别跨午夜时每一行都要推进时钟，不能只读ID。
        self._skip_unused = skip_unused_rows and emit_frame_ids is not None and spec.time.rollover_min_drop_ns is None
        self.first_ns = self.last_ns = self.first_line = None
        try:
            # 文本/分列/CSV引号缓存和有界表头一起计费；不加载或预分配整文件。
            _reserve_owned_ram(self,MAX_CSV_RECORD_BYTES*64+MAX_COLUMNS*256+8192+128*len(selected_ids or ()),'_fixed_cost')
            self._selected_ids = None if selected_ids is None else frozenset(selected_ids)
            if selected_ids is not None:
                self._selected_array = np.array(sorted(self._selected_ids),dtype=np.int64)
            if emit_frame_ids is not None:
                self._emit = frozenset(emit_frame_ids)
                self._emit_array = np.array(sorted(self._emit),dtype=np.int64)
            self._file = spec.path.open('rb')
            self._reader = csv.reader(_CSVLines(self),delimiter=spec.layout.delimiter,strict=True)
            self._clock = CSVClock(spec.time)
        except BaseException as error:
            _cleanup_owner(self,error,'raw_csv_cleanup_owner','raw CSV reading')
            raise

    @property
    def closed(self):
        """返回真实关闭事实。参数: 无。返回: bool。异常: 无。
        """
        return self._closed

    def __iter__(self):
        """迭代同次扫描。参数: 无。返回: self。异常: 无，不另开文件。
        """
        return self

    def _next_row(self):
        """取得一条有界CSV表记录。参数: 无。返回: str列表。异常: EOF/定位语法错/取消。
        """
        # 一条CSV记录可能跨多行，因此在请求首行前记住开始位置并重置整记录配额。
        self._record_bytes,self._record_start = 0,self.line_number+1
        try:
            row = next(self._reader)
        except csv.Error as error:
            # 保留CSV库的具体原因，同时提供文件与记录开始的物理行。
            raise CANTextError(self.spec.path,self._record_start,'CSV syntax error: '+str(error)) from error
        # 即便总字节有限，也限制空列造成的列表和字符串对象数量。
        if len(row) > MAX_COLUMNS:
            raise CANTextError(self.spec.path,self._record_start,'The CSV has more than 4096 columns')
        return row

    def _initialize(self):
        """按声明跳过记录/绑定表头一次。参数: 无。返回: None。异常: 缺表头/缺列或EOF。
        """
        # 跳过的是显式声明的CSV记录数；输入不足是错误，不能当作正常空数据。
        for _ in range(self.spec.layout.skip_rows):
            try:
                self._next_row()
            except StopIteration as error:
                raise CANTextError(self.spec.path,self.line_number+1,'The CSV skips more records than the input has') from error
        # 只有声明表头才消费这一条；绑定后所有数据行复用相同列位置。
        if self.spec.layout.has_header:
            try:
                header = self._next_row()
            except StopIteration as error:
                raise CANTextError(self.spec.path,self.line_number+1,'The CSV is missing a declared header') from error
        else:
            header = None
        try:
            self._bound = self.spec.layout.bind_header(header)
        except (ValueError,TypeError) as error:
            raise CANTextError(self.spec.path,self._record_start,str(error)) from error
        # 时间原文取原始单元格，strip/值映射之后仍保留它的输入证据。
        self._time_position = next(position for name,_,position in self._bound.bindings if name=='timestamp')
        self._initialized = True

    def _prepare_batch(self):
        """表头绑定之后决定是否整批解析。参数: 无。返回: None。异常: 预算回调的非额度错误（如取消）原样传出。

        不整批解析的情形：开关关闭；来源不适合（CSVBatchPlan.build返回None）；帧格式或CAN FD标志缺列而调用方没有给查询函数
        （逐行解析会在第一行报缺列）；按ID跳行又要识别跨午夜（被跳过的行也要推进时钟）；内存预算放不下一块的工作数组。
        这些情形下整文件逐行解析，结果相同。
        """
        if not BATCH_PARSE_ENABLED:
            return
        if self._selected_ids is not None and self.spec.time.rollover_min_drop_ns is not None:
            return
        plan = CSVBatchPlan.build(self.spec,self._bound,_uint)
        if plan is None or plan.needs_flags and self._flag_resolver is None:
            return
        try:
            _reserve_owned_ram(self,self._block_bytes*SCAN_COST_FACTOR,'_block_cost')
        except BudgetExceededError:
            return
        self._plan = plan

    def _observe(self, low: int, high: int, line: int) -> None:
        """把一段已读行的时间并入first_ns、last_ns。参数: low为这段里最早的分析纳秒；high为这段里最晚的分析纳秒；line为这段第一行的物理行号。
        返回: None。异常: 无。first_line只在第一次调用时记下，即本文件第一条已读行的行号。"""
        if self.first_ns is None:
            self.first_line = line
        self.first_ns = low if self.first_ns is None else min(self.first_ns,low)
        self.last_ns = high if self.last_ns is None else max(self.last_ns,high)

    def _row_record(self, row: list) -> 'RawCANRecord | None':
        """把一条已分列的表记录变成原始CAN记录；逐行解析的全部规则都在这里，整批解析读不通的行也走这里。

        参数: row为标准库CSV解析出的单元格列表；调用前self._record_start须是这条记录的物理行号，self.count是它的序号。
        返回: RawCANRecord；按ID跳过、或不在只交出的ID与通道之内时为None。两种情况count都加1。
        异常: CANTextError为数据问题（带行号）；预算、取消等其他错误原样传出。
        """
        try:
            if self._selected_ids is not None:
                # 仅消息汇总且无需来源时间/原帧时，先看ID；无关行不补造帧型。
                identity = self._bound.map_row(row, names=('frame_id',))
                identifier = _uint(identity['frame_id'],self.spec.id_base,0x1fffffff,'CSV ID')
                if identifier not in self._selected_ids:
                    # 显式跨午夜需所有日内时钟推进；只取这一个必要字段，仍不解析帧型和载荷。
                    if self.spec.time.rollover_min_drop_ns is not None:
                        clock = self._bound.map_row(row, names=('timestamp',))
                        self._clock.parse(clock['timestamp'])
                    self.count += 1
                    return None
            values = self._bound.map_row(row)
        except (ValueError,TypeError,OverflowError) as error:
            raise CANTextError(self.spec.path,self._record_start,str(error)) from error
        try:
            time_ns,quantized = self._clock.parse(values['timestamp'])
            frame,code = _csv_frame(values,self.spec,time_ns,self._flag_resolver)
            mapping = self.spec.layout.fields['timestamp']
            raw_time = (str(mapping.fixed) if self._time_position is None else row[self._time_position]) if self._retain_original else None
            # 时钟已完成换日/时区解释，撤去且仅撤去显式分析平移，保精确原坐标供导出。
            source_ns = require_int64_ns(time_ns-self.spec.time.offset_ns) if self._retain_source_time else None
            record = RawCANRecord(frame,time_ns,self.spec.path,self._record_start,self.count,
                                  raw_time,'raw-can-csv-v1',code,quantized,source_ns)
        except (ValueError,TypeError,OverflowError) as error:
            # 数据问题携带原行定位，不吞掉程序错误、取消或资源错误。
            raise CANTextError(self.spec.path,self._record_start,str(error)) from error
        # 序号包括按ID跳过的实际输入行；同刻不同原帧不合并。
        self.count += 1
        self._observe(time_ns,time_ns,self._record_start)
        if self._emit is not None and (frame.arbitration_id not in self._emit
                or self._emit_channel is not None and frame.channel != self._emit_channel):
            return None
        return record

    def _next_plain(self):
        """逐行解析，取下一条要交出的记录。参数: 无。返回: RawCANRecord，文件读完时为None。异常: 同_row_record与_next_row。"""
        while True:
            try:
                row = self._next_row()
            except StopIteration:
                return None
            record = self._row_record(row)
            if record is not None:
                return record

    def _switch_plain(self, position: int) -> None:
        """从文件的某个位置起改回逐行解析。参数: position为一块的起点（行首）在文件里的字节位置。返回: None。异常: 定位或预算归还错误。
        之前各块都没有双引号，所以没有哪条记录跨到这一块；行号与计数已经推进到这一块之前。"""
        self._file.seek(position)
        self._carry,self._batch,self._plan = b'',None,None
        self._block = self._pieces = self._run_records = self._ahead = None
        self._reader = csv.reader(_CSVLines(self),delimiter=self.spec.layout.delimiter,strict=True)
        _release_owned_ram(self,self._block_cost,'_block_cost')

    def _read_block(self):
        """读入下一块以换行符结尾的字节。参数: 无。
        返回: (这一块的bytes, 它在文件里的起点)；文件读完时bytes为None。一行超过单条记录的字节上限时改回逐行解析
        （由它按原来的文字报错），此时返回(None, None)且self._plan已为None。异常: 读文件错误。
        """
        while True:
            position = self._file.tell()-len(self._carry)
            data = self._file.read(self._block_bytes)
            raw = self._carry+data if self._carry else data
            if not raw:
                return None,position
            if not data:
                # 最后一行没有换行符：补一个再处理，行的内容不变。
                self._carry = b''
                return raw+b'\n',position
            cut = raw.rfind(b'\n')+1
            if cut:
                self._carry = raw[cut:]
                return (raw[:cut] if self._carry else raw),position
            if len(raw) > MAX_CSV_RECORD_BYTES:
                self._switch_plain(position)
                return None,None
            self._carry = raw

    def _resolve_flags(self, block: CSVBlock) -> tuple:
        """为缺帧格式或CAN FD标志列的来源，按（通道，ID）向调用方的查询函数取帧格式。

        参数: block为scan_csv_block的结果。返回: (整批读通的行的bool数组, 帧格式的int8数组)，都是新数组。
        异常: 无；查询函数报错、或答复是CAN FD、或标准帧ID超出11位的行改为不算读通，交逐行解析按原来的次序处理或报错。
        """
        fast,extended = block.fast.copy(),block.extended.copy()
        rows = np.flatnonzero(fast)
        if not rows.size:
            return fast,extended
        known = self._plan.flags['is_fd'][0] != 'absent'
        keys = (block.channel[rows] << 31) | (block.identifier[rows] << 2) | (extended[rows].astype(np.int64)+1)
        unique,inverse = np.unique(keys,return_inverse=True)
        answers = np.empty(unique.size,dtype=np.int8)
        for index,key in enumerate(unique.tolist()):
            answer = self._flag_cache.get(key)
            if answer is None:
                state = (key & 3)-1
                try:
                    wide,fd = self._flag_resolver(key >> 31,(key >> 2) & 0x1fffffff,None if state < 0 else bool(state),False if known else None)
                    answer = int(wide) if type(wide) is bool and fd is False else -1
                except Exception:
                    # 查询失败的原因由逐行解析在轮到这一行时报出，这里只记下“读不通”。
                    answer = -1
                self._flag_cache[key] = answer
            answers[index] = answer
        resolved = answers[inverse]
        extended[rows] = resolved
        fast[rows] = (resolved == 1) | ((resolved == 0) & (block.identifier[rows] <= 0x7ff))
        return fast,extended

    def _slow_record(self, block: CSVBlock, row: int, base_line: int, base_count: int) -> 'RawCANRecord | None':
        """把块里的一行交给逐行解析。参数: block为当前块；row为块内行号；base_line为这一块之前已读的物理行数；base_count为这一块之前已读的记录数。
        返回: RawCANRecord或None（同_row_record）。异常: CANTextError为这一行的编码、语法或数据问题，文字与整文件逐行解析时相同。
        """
        line = base_line+row+1
        raw = block.raw[int(block.start[row]):int(block.newline[row])+1]
        self.line_number,self._record_start,self._record_bytes,self.count = line,line,len(raw),base_count+row
        if len(raw) > MAX_CSV_RECORD_BYTES:
            raise CANTextError(self.spec.path,line,'A CSV record is longer than 65536 bytes')
        # BOM只在文件第一行解释，与逐行解析相同。
        encoding = 'utf-8' if self._encoding == 'utf-8-sig' and line != 1 else self._encoding
        try:
            text = raw.decode(encoding,errors='strict')
        except UnicodeError as error:
            raise CANTextError(self.spec.path,line,'CSV encoding error') from error
        try:
            cells = next(csv.reader([text],delimiter=self.spec.layout.delimiter,strict=True))
        except csv.Error as error:
            raise CANTextError(self.spec.path,line,'CSV syntax error: '+str(error)) from error
        if len(cells) > MAX_COLUMNS:
            raise CANTextError(self.spec.path,line,'The CSV has more than 4096 columns')
        return self._row_record(cells)

    def _fast_records(self, block: CSVBlock, rows: np.ndarray, times: np.ndarray, extended: np.ndarray, base_line: int, base_count: int):
        """为整批读通的若干行逐条建立记录。参数: block为当前块；rows为块内行号数组（升序）；times为这些行的分析纳秒；
        extended为帧格式数组；base_line为这一块之前已读的物理行数（含义同_slow_record）；base_count为这一块之前已读的记录数（含义同_slow_record）。返回: 生成器，逐条产出RawCANRecord。异常: 记录模型的校验错误。
        每交出一条之前把count、line_number推进到这一行，与逐行解析交出同一条记录时的值相同。
        """
        if not rows.size:
            return
        offset,path,keep_source,keep_text = self.spec.time.offset_ns,self.spec.path,self._retain_source_time,self._retain_original
        moments,numbers = times.tolist(),rows.tolist()
        identifier,channel = block.identifier[rows].tolist(),block.channel[rows].tolist()
        wide,receiving = (extended[rows] == 1).tolist(),block.rx[rows].tolist()
        dlc,size = block.dlc[rows].tolist(),block.size[rows].tolist()
        payload = block.data[rows].tobytes()
        begin,length = block.time_begin[rows].tolist(),block.time_length[rows].tolist()
        for position,row in enumerate(numbers):
            moment = moments[position]
            frame = LegacyRawFrame(timestamp=moment/10**9,arbitration_id=identifier[position],is_extended_id=wide[position],
                                   is_remote_frame=False,is_error_frame=False,channel=channel[position],dlc=dlc[position],
                                   data=payload[8*position:8*position+size[position]],is_fd=False,
                                   is_rx=None if receiving[position] < 0 else receiving[position] == 1,
                                   bitrate_switch=False,error_state_indicator=False)
            line = base_line+row+1
            self.line_number,self._record_start,self.count = line,line,base_count+row+1
            # 整批读通的行，时间单元格只有ASCII字符；原文按未去空格的单元格取，与逐行解析相同。
            raw_time = block.raw[begin[position]:begin[position]+length[position]].decode('ascii') if keep_text else None
            yield RawCANRecord(frame,moment,path,line,base_count+row,raw_time,'raw-can-csv-v1',dlc[position],False,
                               moment-offset if keep_source else None)

    def _block_pieces(self, block: CSVBlock):
        """按行的先后处理一块：整批读通的行整段核对时间并建记录，其余的行交逐行解析。

        参数: block为scan_csv_block的结果（没有双引号）。
        返回: 生成器，按行的先后产出两种东西：整批读通的一段行——(块内行号数组, 这些行的分析纳秒数组, 帧格式数组, 这一块之前的行数, 之前的记录数)；
            或逐行解析出的一条RawCANRecord（按ID跳过、不在交出范围内的不产出）。
        异常: CANTextError为某一行的数据问题或时间回退——它在轮到这一行时才抛出，之前的记录已经交出，次序与逐行解析相同。
        时间先后：一段连续读通的行里，时间（日内格式为当天时刻）不早于前一行的直接算出分析时间；
        第一条早于前一行的行交逐行解析，由CSVClock按跨午夜规则处理或报错，然后从它的下一行接着整段处理。
        按ID跳行时，只有选中的行和不能整批跳过的行参与；只交出指定ID时全部行都参与（由_next_piece再筛），
        除非调用方允许不看用不到的行（skip_unused_rows）——那时参与的是要交出的ID的行、不能只凭ID跳过的行和每块首末两行。
        """
        count = block.count
        base_line,base_count = self.line_number,self.count
        fast,extended = block.fast,block.extended
        if self._plan.needs_flags:
            fast,extended = self._resolve_flags(block)
        if block.rows is not None:
            # 整块扫描时已经只解析了用得到的行：就是这些行参与。
            rows = block.rows
        elif self._selected_ids is not None:
            rows = np.flatnonzero(~block.skip_ok | np.isin(block.identifier,self._selected_array))
        else:
            rows = np.arange(count)
        clocked,offset,clock = self.spec.time.format != 'numeric',self.spec.time.offset_ns,self._clock
        slow = np.flatnonzero(~fast[rows])
        cursor,pending,total = 0,0,int(rows.size)
        while cursor < total:
            stop = int(slow[pending]) if pending < slow.size else total
            if stop == cursor:
                record = self._slow_record(block,int(rows[cursor]),base_line,base_count)
                cursor += 1
                pending += 1
                if record is not None:
                    yield record
                continue
            run = rows[cursor:stop]
            stamp = block.stamp[run]
            previous = clock._last_clock_ns if clocked else None if clock._last_ns is None else clock._last_ns-offset
            before = np.empty(stamp.size,dtype=np.int64)
            before[0] = stamp[0] if previous is None else previous
            before[1:] = stamp[:-1]
            back = np.flatnonzero(stamp < before)
            good = int(back[0]) if back.size else int(stamp.size)
            shift = (clock._day_offset if clocked else 0)+offset
            # 加上跨日与偏移后须仍在int64内；越界的行交逐行解析报出原来的错误。
            if good and not (_INT64_MIN <= int(stamp[0])+shift and int(stamp[good-1])+shift <= _INT64_MAX):
                good = 0
            if good:
                times = stamp[:good]+shift
                clock._last_ns = int(times[-1])
                if clocked:
                    clock._last_clock_ns = int(stamp[good-1])
                self._observe(int(times[0]),int(times[-1]),base_line+int(run[0])+1)
                cursor += good
                yield run[:good],times,extended,base_line,base_count
            if good < stamp.size:
                record = self._slow_record(block,int(rows[cursor]),base_line,base_count)
                cursor += 1
                if record is not None:
                    yield record
        self.count,self.line_number = base_count+count,base_line+count

    def column_pieces(self, pool: 'ThreadPoolExecutor | None' = None, ahead: int = 1):
        """供直接导出按块取全部行的帧字段，不逐条建记录。

        参数: pool为可选线程池，给了就提前整批解析几块（结果仍按文件先后交出）；ahead为同时在途的块数。
        返回: 生成器，逐块产出(CSVBlock, 这一块的各段列表)，段的形状同_block_pieces。读完后自行关闭。
        异常: CSVBatchUnavailable为这个来源不适合整批解析、内存预算不够、出现双引号或一行过长（调用方改走逐条读取）；
            CANTextError为某一行的数据问题或时间回退；预算、取消等其他错误原样传出。
        只用于不限定ID的读取器；不与逐条迭代混用。
        """
        waiting = deque()
        try:
            if not self._initialized:
                self._initialize()
                self._prepare_batch()
            if self._plan is None:
                raise CSVBatchUnavailable('The CSV source cannot be read in blocks, or the memory budget is not enough')
            plan = self._plan
            while True:
                if self._check_cancel is not None:
                    self._check_cancel()
                raw,_ = self._read_block()
                if raw is None:
                    if self._plan is None:
                        raise CSVBatchUnavailable('A CSV line is longer than the byte limit of one record')
                    break
                waiting.append(scan_csv_block(plan,raw) if pool is None else pool.submit(scan_csv_block,plan,raw))
                if len(waiting) >= ahead:
                    yield self._column_block(waiting.popleft())
            while waiting:
                yield self._column_block(waiting.popleft())
            self.close()
        except GeneratorExit:
            raise
        except BaseException as error:
            _cleanup_owner(self,error,'raw_csv_cleanup_owner','raw CSV reading')
            raise
        finally:
            # 提前结束时还没取结果的块不再需要；已经在跑的让它跑完，结果丢弃。
            for item in waiting:
                if type(item) is not CSVBlock:
                    item.cancel()

    def _column_block(self, item: 'CSVBlock | Future') -> tuple:
        """取一块的解析结果并按行的先后切成各段。参数: item为CSVBlock或线程池里的Future。返回: (CSVBlock, 段列表)。
        异常: CSVBatchUnavailable为块里有双引号；其余同_block_pieces。"""
        block = item if type(item) is CSVBlock else item.result()
        if block.has_quote:
            raise CSVBatchUnavailable('The CSV has double quotes, so a cell may span lines')
        return block,list(self._block_pieces(block))

    def _next_piece(self):
        """整批解析时取下一项：一段整批读通且要交出的行，或逐行解析出的一条记录。

        参数: 无。
        返回: (块, 块内行号数组, 这些行的分析纳秒, 帧格式数组, 这一块之前的行数, 之前的记录数)，或RawCANRecord；
            返回None时，若self._plan仍在表示文件读完，若已为None表示从当前位置起改回逐行解析。
        异常: 同_block_pieces。只交出指定ID时，各段在这里按通道与ID筛选；筛完没有行的段跳过。
        """
        if self._ahead is not None:
            piece,self._ahead = self._ahead,None
            return piece
        while True:
            if self._pieces is not None:
                piece = next(self._pieces,None)
                if piece is None:
                    self._pieces = self._block = None
                    continue
                if type(piece) is RawCANRecord:
                    return piece
                part,times,extended,base_line,base_count = piece
                block = self._block
                if self._emit is not None:
                    keep = np.isin(block.identifier[part],self._emit_array)
                    if self._emit_channel is not None:
                        keep &= block.channel[part] == self._emit_channel
                    part,times = part[keep],times[keep]
                if not part.size:
                    continue
                return block,part,times,extended,base_line,base_count
            raw,position = self._read_block()
            if raw is None:
                return None
            # 按ID跳行时，被跳过的行只读ID（PERF-ROUND3-01/G4）；这些行本来就不看其他字段。
            # 只交出指定ID且调用方允许时同样只读ID，另把每块首末两行完整解析，用来统计来源的首末时间。
            if self._selected_ids is not None:
                block = scan_csv_block(self._plan,raw,self._selected_array)
            elif self._skip_unused:
                block = scan_csv_block(self._plan,raw,self._emit_array,True)
            else:
                block = scan_csv_block(self._plan,raw)
            if block.has_quote:
                # 双引号里的单元格可以跨行，整批切行不再可靠：从这一块的开头起改回逐行解析。
                self._switch_plain(position)
                return None
            self._block,self._pieces = block,self._block_pieces(block)

    def _next_batch(self):
        """整批解析，取下一条要交出的记录。参数: 无。
        返回: RawCANRecord；返回None时，若self._plan仍在表示文件读完，若已为None表示从当前位置起改回逐行解析。
        异常: 同_block_pieces；取消回调的异常原样传出。每取一条记录、每读一块都先检查取消。
        """
        while True:
            if self._check_cancel is not None:
                self._check_cancel()
            if self._run_records is not None:
                record = next(self._run_records,None)
                if record is not None:
                    self._run_left -= 1
                    return record
                self._run_records = None
            piece = self._next_piece()
            if piece is None or type(piece) is RawCANRecord:
                return piece
            self._run_records,self._run_left = self._fast_records(*piece),int(piece[1].size)

    @property
    def run_done(self) -> bool:
        """能整段给出的读法里（见peek_run），是否正停在两段之间（没有哪一段在逐条交出）。参数: 无。返回: bool；
        不是整批解析、没有限定ID或要保留原文与记录时间时为False。异常: 无。"""
        return self._runs_offered and (self._run_records is None or self._run_left == 0)

    @property
    def _runs_offered(self) -> bool:
        """这个读取器现在是否按段给出要交出的行。参数: 无。返回: bool。异常: 无。"""
        return (self._initialized and self._plan is not None and (self._emit is not None or self._selected_ids is not None)
                and not self._closed and not self._retain_original and not self._retain_source_time)

    def peek_run(self):
        """限定了ID的整批解析里（只交出指定ID，或按ID跳行），看下一段要交出的行（PERF-ROUND3-01/G4），供调用方整段解码；
        随后用commit_run或leave_run。按ID跳行时这一段里可以有别的通道上同ID的行，由调用方照逐条读取的规则处理。

        参数: 无。
        返回: (块, 块内行号数组, 这些行的分析纳秒, 帧格式数组, 这一块之前的行数, 之前的记录数)；
            现在不能整段给出时为None——还没读表头、不是整批解析或没有限定ID、某一段正在逐条交出、
            下一项是逐行解析出的一条记录、文件读完或已改回逐行解析。调用方照常逐条next。
        异常: 同_block_pieces（读下一块、轮到的行有问题时）。
        这一段的时间先后、首末时间已在取出时按逐条交出的同一套规则核对并计入。
        """
        if self._run_records is not None and self._run_left == 0:
            # 上一段的记录已逐条交完（生成器还停在最后一条之后）：收掉它。
            self._run_records.close()
            self._run_records = None
        if not self._runs_offered or self._run_records is not None:
            return None
        if self._check_cancel is not None:
            self._check_cancel()
        if self._ahead is None:
            self._ahead = self._next_piece()
        piece = self._ahead
        return None if piece is None or type(piece) is RawCANRecord else piece

    def commit_run(self) -> None:
        """peek_run给出的那一段已由调用方整段处理：行号与计数推进到这一段的最后一行，与逐条交出完这一段时相同。

        参数: 无。返回: None。异常: 无。
        """
        _,part,_,_,base_line,base_count = self._ahead
        self._ahead = None
        row = int(part[-1])
        line = base_line+row+1
        self.line_number,self._record_start,self.count = line,line,base_count+row+1

    def leave_run(self) -> None:
        """调用方看过peek_run给出的那一段后决定不整段处理：这一段改为逐条交出。参数: 无。返回: None。异常: 无。"""
        piece,self._ahead = self._ahead,None
        self._run_records,self._run_left = self._fast_records(*piece),int(piece[1].size)

    def run_frame(self, piece: tuple, index: int) -> LegacyRawFrame:
        """为一段里的某一行建一条原帧（内容与逐条交出时相同），供调用方确定这种报文怎样解码。

        参数: piece为peek_run的返回值；index为段内下标。
        返回: LegacyRawFrame。异常: 无。
        """
        block,part,times,extended,_,_ = piece
        row = int(part[index])
        moment,size,receiving = int(times[index]),int(block.size[row]),int(block.rx[row])
        return LegacyRawFrame(timestamp=moment/10**9,arbitration_id=int(block.identifier[row]),is_extended_id=bool(extended[row] == 1),
                              is_remote_frame=False,is_error_frame=False,channel=int(block.channel[row]),dlc=int(block.dlc[row]),
                              data=block.data[row,:size].tobytes(),is_fd=False,is_rx=None if receiving < 0 else receiving == 1,
                              bitrate_switch=False,error_state_indicator=False)

    def __next__(self):
        """返回下一原始CAN记录。参数: 无。返回: RawCANRecord。异常: EOF/定位坏行/预算/取消原错。
        """
        # 已关闭来源不会重新打开或重放已产出的记录。
        if self._closed:
            raise StopIteration
        try:
            if not self._initialized:
                self._initialize()
                self._prepare_batch()
            while True:
                if self._plan is None:
                    record = self._next_plain()
                else:
                    record = self._next_batch()
                    if record is None and self._plan is None:
                        continue
                if record is None:
                    self.close()
                    raise StopIteration
                return record
        except StopIteration:
            raise
        except BaseException as error:
            # 保留原错，关闭持续失败时把真实reader附回异常，供调用方重试清理。
            _cleanup_owner(self,error,'raw_csv_cleanup_owner','raw CSV reading')
            raise

    def close(self):
        """关闭文件和解析状态再归还自有预算，可重试。参数: 无。返回: None。异常: 关闭/预算原错。
        """
        # 关闭幂等；句柄关闭成功后才丢弃引用，失败时仍能对同一对象重试。
        if self._closed:
            return
        if self._file is not None:
            _close_file_handle(self._file)
            self._file = None
        # 文件已关闭才释放解析状态与本对象实际持有的预算，不能释放其他来源费用。
        self._reader,self._bound,self._clock = None,None,None
        for name in ('_run_records','_pieces'):
            if getattr(self,name) is not None:
                getattr(self,name).close()
        self._plan,self._batch,self._carry = None,None,b''
        self._block = self._pieces = self._run_records = self._ahead = None
        self._flag_cache = {}
        if self._block_cost:
            _release_owned_ram(self,self._block_cost,'_block_cost')
        if self._fixed_cost:
            _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed = True
        self._flag_resolver = self._selected_ids = None

    def __enter__(self):
        """提供受控读取上下文。参数: 无。返回: self。异常: 无。
        """
        return self

    def __exit__(self, exception_type, error, traceback):
        """保留原错并收尾。参数: exception_type/error/traceback异常信息。返回: False。异常: 无原错时关闭失败。
        """
        # 正常退出直接报告关闭错误；已有业务错误时保原错及必要的恢复owner。
        if error is None:
            self.close()
        else:
            _cleanup_owner(self,error,'raw_csv_cleanup_owner','raw CSV reading')
        return False
