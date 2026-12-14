"""把明确范围内的原帧写成新ASC或复用旧封装的BLF，同时保精确逐帧索引。

输入来自同次读取的新暂存，包含未参与分析和DBC未知的帧；不重新读日志/解码。筛选使用分析坐标，
写出时间来自读取时保留的导出时钟：来源带日期时（ASC日期行、BLF文件头或逐文件start）是不带时区的
记录时钟，写回原当地日期时间；没有日期时是行时间加逐文件偏移。来源对齐用的time.offset不进入导出，
只有显式output_offset_ns整体平移。ASC按Vector《ASC Logging Format Specification》v1.4.6写日期行、
单个触发块与CR+LF；BLF沿现有writer及float秒接口，把记录时钟原样写进文件头，精度和错误帧能力限制
在清单记录。关闭后独占发布目录。
"""

from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
import json
from math import isfinite

from ..core.models import Interval
from ..core.validation import require_identifier, require_text
from ..execution.history import _metadata_bytes
from ..legacy.records import LegacyRawFrame, StoredRawFrame, frame_to_dict
from ..legacy.export_write import LegacyCANProcessWrite
from ..sources.raw_can import RawCANRecord
from ..sources.text_can_decode import DecodedCANRecord
from ..timebase.conversion import require_int64_ns, checked_add_ns, convert_time
from .budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .export_files import ExportFiles

_EPOCH_ORDINAL = date(1970,1,1).toordinal()
_WEEKDAYS = ('Mon','Tue','Wed','Thu','Fri','Sat','Sun')
_MONTHS = ('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')


@dataclass(frozen=True)
class FrameExportSpec:
    """选择目标格式及写出时间的依据；范围仍使用分析坐标，不随平移变化。

    source_time_reference：auto按来源是否带日期决定（默认）；relative去掉日期只写经过秒数（BLF仍需
    capture_date）；epoch按记录时钟写出：来源带日期，或时间本身就是日历时间（原始CAN表的绝对时间、行首为自1970年起
    秒数的ASC），带日期与不带日期的文件可在此模式下一起写出。capture_date只用于没有日期的来源，是写出的当地日期；
    timezone_offset_minutes是写出日期时间所属的时区：配合capture_date时只记入清单，来源时区已知时
    把记录时钟换到该时区；source_timezone_offset_minutes为来源记录时钟的时区（未知为None）。
    """

    format: str = 'asc'
    output_offset_ns: int = 0
    source_time_reference: str = 'auto'
    capture_date: str | None = None
    timezone_offset_minutes: int | None = None
    source_timezone_offset_minutes: int | None = None  # 来源记录时钟的时区分钟数，由来源absolute声明得到；未知为None，此时不能换算目标时区。

    def __post_init__(self):
        """核格式与时间。参数: 无。返回: None。异常: 不支持格式、非法偏移/日期/时区或互相矛盾的声明。
        """
        # csv只由直接导出写出（FIX-CSV-01）；逐帧写出只有asc与blf。
        if self.format not in ('asc','blf','csv') or type(self.output_offset_ns) is not int:
            raise ValueError('原帧导出需要asc/blf/csv和整数偏移')
        require_int64_ns(self.output_offset_ns,'frame_export.output_offset_ns')
        # 时间依据是声明事实，不能按数字大小猜日期。
        if self.source_time_reference not in ('auto','relative','epoch'):
            raise ValueError('源时间依据只支持auto、relative或epoch，不能按数字大小猜日期')
        for zone in (self.timezone_offset_minutes,self.source_timezone_offset_minutes):
            if zone is not None and (type(zone) is not int or not -1439<=zone<=1439):
                raise ValueError('时区需-1439到1439整数分钟')
        if self.capture_date is not None:
            if (type(self.capture_date) is not str or len(self.capture_date)!=10
                    or date.fromisoformat(self.capture_date).isoformat()!=self.capture_date):
                raise ValueError('需要YYYY-MM-DD实际采集日期')
            if self.source_time_reference=='epoch':
                raise ValueError('已有日期的时间不能再叠加采集日期')
        # 目标时区只在来源时区已知时用于换算；不知道来源时区时不能假定两者相同或不同。
        elif self.timezone_offset_minutes is not None and self.source_timezone_offset_minutes is None:
            raise ValueError('来源未声明时区，不能换算到目标时区；时区相同时省略timezone')
        if self.format=='blf' and self.source_time_reference=='relative' and self.capture_date is None:
            raise ValueError('BLF文件头需要日期：按经过秒数导出BLF时必须填写capture_date')

    def date_origin_ns(self):
        """取得capture_date当地零点。参数: 无。返回: 不带时区的当地时间纳秒，未填写为0。异常: int64溢出。

        写出的ASC日期行与BLF文件头都是当地时间，日期零点不再按时区换算。
        """
        if self.capture_date is None:
            return 0
        value=(date.fromisoformat(self.capture_date).toordinal()-_EPOCH_ORDINAL)*86400*10**9
        require_int64_ns(value,'frame_export.date_origin_ns')
        return value

    def zone_shift_ns(self):
        """记录时钟换到目标时区的平移。参数: 无。返回: int纳秒；没有可换算的两个时区时为0。异常: 无。"""
        if (self.capture_date is not None or self.timezone_offset_minutes is None
                or self.source_timezone_offset_minutes is None):
            return 0
        return (self.timezone_offset_minutes-self.source_timezone_offset_minutes)*60*10**9


@dataclass(frozen=True)
class ExportCANFrame:
    """统一真实/生成记录；保分析坐标、原输出坐标、完整原帧和有限原始定位。"""

    sequence: int
    time_ns: int
    output_time_ns: int
    frame: LegacyRawFrame
    provenance: tuple[tuple[str,str | int | float | bool | None],...]
    frame_origin: str = 'passthrough'
    remote_dlc_known: bool = True  # 远程帧的长度是否由原记录明确给出；未知不能写成零。
    # 来源带日期时该帧的日期参照（不带时区的当地时间纳秒）；output_time_ns此时是记录时钟。None表示没有日期。
    clock_anchor_ns: int | None = None

    def __post_init__(self):
        """核静态字段。参数: 无。返回: None。异常: 类型、范围、重复定位或非有限值。
        """
        if type(self.sequence) is not int or self.sequence<0 or type(self.frame) is not LegacyRawFrame:
            raise TypeError('导出帧需要非负原序及LegacyRawFrame')
        if type(self.remote_dlc_known) is not bool or not self.remote_dlc_known and not self.frame.is_remote_frame:
            raise ValueError('只有远程帧可以缺少DLC')
        require_int64_ns(self.time_ns); require_int64_ns(self.output_time_ns)
        if self.clock_anchor_ns is not None:
            require_int64_ns(self.clock_anchor_ns)
        if self.frame_origin not in ('passthrough','generated') or type(self.provenance) is not tuple or len(self.provenance)>32:
            raise ValueError('导出帧种类或定位非法')
        keys=set()
        for pair in self.provenance:
            if (type(pair) is not tuple or len(pair)!=2 or type(pair[0]) is not str or not pair[0]
                    or type(pair[1]) not in (str,int,float,bool,type(None))):
                raise TypeError('帧定位需要有限键值tuple')
            if pair[0] in keys or type(pair[1]) is float and not isfinite(pair[1]):
                raise ValueError('帧定位重复或非有限')
            keys.add(pair[0])


@dataclass(frozen=True)
class SkippedCANFrame:
    """保存重建未生成的网格点；不是原帧，不进入ASC/BLF，也不伪装成零载荷。"""

    time_ns: int
    reason: str
    details: str

    def __post_init__(self):
        """核有界诊断。参数: 无。返回: None。异常: 时间、原因或文本非法。
        """
        require_int64_ns(self.time_ns)
        if type(self.reason) is not str or not self.reason or type(self.details) is not str or len(self.details.encode('utf-8'))>60000:
            raise ValueError('未生成帧需要有限原因及JSON说明文本')


def as_export_frame(record, *, compact=False):
    """保既有原帧及原坐标，转换有限导出外壳。参数: 真实文本/暂存/已统一帧，compact不构造追溯。返回: ExportCANFrame。异常: 类型错。
    """
    if type(record) is ExportCANFrame:
        return record
    if type(record) is StoredRawFrame:
        # 旧BLF原float秒与分析offset分开，不把映射后的时间回写原报文。
        converted=convert_time(record.frame.timestamp,'s')
        return ExportCANFrame(record.sequence,record.time_ns,converted.time_ns,record.frame,
            () if compact else (('profile','sclicer-functions-v1'),('yield_sequence',record.sequence),
             ('timestamp',record.frame.timestamp),('time_quantized',converted.quantized)))
    if type(record) in (RawCANRecord,DecodedCANRecord):
        raw=record.raw if type(record) is DecodedCANRecord else record
        provenance=() if compact else (('path',str(raw.path)),('line_number',raw.line_number),('parser_version',raw.parser_version),
            ('record_sequence',raw.sequence),('raw_time',raw.raw_time),('time_quantized',raw.time_quantized))
        if not compact and type(record) is DecodedCANRecord:
            provenance+=(('input_index',record.input_index),('decode_status',record.status))
        # 分析offset只决定筛选位置；导出日期应叠加原始日内时间，不能叠加归零后的分析时间。
        source_ns=raw.time_ns if raw.source_time_ns is None else raw.source_time_ns
        return ExportCANFrame(record.sequence,raw.time_ns,source_ns,raw.frame,provenance,
            remote_dlc_known=not (raw.frame.is_remote_frame and raw.dlc_code is None),
            clock_anchor_ns=raw.clock_anchor_ns if raw.source_time_ns is not None else None)
    raise TypeError('帧导出需要同次原始/解码暂存记录')


def _asc_date(value: int) -> str:
    """按规范英文版写date与Begin Triggerblock的日期时间。

    参数: value为不带时区的当地时间纳秒，已截到整毫秒。
    返回: 如Fri Oct 23 02:05:40.123 pm 2026（12小时制、小写am/pm、3位毫秒，与规范示例一致）。
    异常: ValueError为年份超出1至9999。
    """
    days,rest=divmod(value,86400*10**9)
    if not 1<=days+_EPOCH_ORDINAL<=date.max.toordinal():
        raise ValueError('写出日期超出ASC可表示范围')
    day=date.fromordinal(days+_EPOCH_ORDINAL)
    seconds,nanos=divmod(rest,10**9)
    hour,remainder=divmod(seconds,3600)
    minute,second=divmod(remainder,60)
    return (f'{_WEEKDAYS[day.weekday()]} {_MONTHS[day.month-1]} {day.day:02d} {hour%12 or 12:02d}:{minute:02d}:{second:02d}'
            f'.{nanos//10**6:03d} {"pm" if hour>=12 else "am"} {day.year}')


def _asc_time(value: int) -> str:
    """写ASC行首时间。参数: value为非负整数纳秒。返回: 能精确到微秒时6位小数（CANoe常见写法），否则9位。异常: 无。"""
    seconds,nanos=divmod(value,10**9)
    return f'{seconds}.{nanos//1000:06d}' if nanos%1000==0 else f'{seconds}.{nanos:09d}'


def _asc_line(record,output_ns):
    """写标准ASC数据行及无法表达的原字段名单。参数: record、非负精确行时间ns（距日期行）。返回: (bytes,losses)。异常: 格式不可表达。

    换行按规范使用CR+LF。
    """
    frame=record.frame
    if frame.is_rx is None:
        raise ValueError('原始报文导出需要收发方向is_rx，不能把未知方向写为Tx或Rx')
    if output_ns<0 or type(frame.channel) is not int or not 0<=frame.channel<65536:
        raise ValueError('ASC需要非负时间和明确0基整数通道')
    prefix=_asc_time(output_ns)
    channel=str(frame.channel+1); direction='Rx' if frame.is_rx else 'Tx'
    identifier=format(frame.arbitration_id,'x')+('x' if frame.is_extended_id else '')
    if not frame.is_extended_id and frame.arbitration_id>0x7ff:
        raise ValueError('ASC标准帧ID超出11位')
    if frame.is_error_frame:
        # 标准错误行不能保存数据帧附加字段；完整原值保在索引，清单明确格式损失。
        expected={'arbitration_id':0,'is_extended_id':False,'dlc':0,'data':b'',
                  'bitrate_switch':False,'error_state_indicator':False,'is_remote_frame':False}
        if not frame.is_fd:
            expected['is_rx']=True
        losses=tuple(k for k,v in expected.items() if getattr(frame,k)!=v)
        body=f'CANFD {channel} {direction} ErrorFrame' if frame.is_fd else f'{channel} ErrorFrame'
    else:
        losses=()
        if frame.is_remote_frame:
            if frame.is_fd or frame.data or not 0<=frame.dlc<=8:
                raise ValueError('ASC远程帧需要经典CAN、空数据和0至8 DLC')
            # ASC允许省略远程帧DLC；原记录没有提供时保持省略。
            suffix=f' {frame.dlc:x}' if record.remote_dlc_known else ''
            body=f'{channel} {identifier} {direction} r{suffix}'
        elif frame.is_fd:
            lengths=(0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64)
            if frame.dlc!=len(frame.data) or frame.dlc not in lengths:
                raise ValueError('ASC FD长度或DLC不一致')
            body=f'CANFD {channel} {direction} {identifier} {int(frame.bitrate_switch)} {int(frame.error_state_indicator)} {lengths.index(frame.dlc):x} {frame.dlc} '+frame.data.hex(' ')
        else:
            # 经典数据帧DLC 9–15按CAN标准表示8字节（BUG-ASC-002），按原编码写出（如d e），读回与原帧一致。
            if type(frame.dlc) is not int or not 0<=frame.dlc<=15 or min(frame.dlc,8)!=len(frame.data):
                raise ValueError('ASC经典帧长度不一致')
            body=f'{channel} {identifier} {direction} d {frame.dlc:x} '+frame.data.hex(' ')
        if not frame.is_fd:
            losses=tuple(k for k in ('bitrate_switch','error_state_indicator') if getattr(frame,k))
    return (prefix+' '+body.rstrip()+'\r\n').encode('ascii'),losses


class _OutputClock:
    """按范围内首帧确定写出依据，把每帧的导出时钟换成写出时刻，并给出ASC日期行。

    三种依据：recorded写回记录时钟（来源带日期，或显式epoch）；capture_date以采集日期零点加经过秒数；
    elapsed只写经过秒数（仅ASC）。除epoch外，同一次导出的帧必须都带日期或都不带，不能混合猜测；
    epoch由用户声明没有日期的时间本身就是日历时间，所有帧的导出时钟都按记录时钟写出。
    """

    def __init__(self, spec: 'FrameExportSpec'):
        """保存规格及固定平移。参数: spec为FrameExportSpec。返回: None。异常: 无。"""
        self.spec = spec
        self.mode = self.first_anchor = self.date_line_ns = None
        self._started = False

    def _start(self, record: 'ExportCANFrame') -> None:
        """由首帧确定写出依据。参数: record为首个范围内的帧。

        返回: None。异常: ValueError为带日期来源又填capture_date，或没有日期却要写BLF。
        """
        spec, anchor = self.spec, record.clock_anchor_ns
        self.first_anchor = anchor
        if spec.source_time_reference == 'epoch' or spec.source_time_reference == 'auto' and anchor is not None:
            if spec.capture_date is not None:
                raise ValueError('来源已带日期（ASC日期行、BLF文件头或start），不能再填capture_date；要整体平移请用output_offset')
            self.mode = 'recorded'
        else:
            self.mode = 'capture_date' if spec.capture_date is not None else 'elapsed'
            if spec.format == 'blf' and self.mode == 'elapsed':
                raise ValueError('来源没有日期，导出BLF需要capture_date；或在paths项为文件写start')
        self._started = True

    def output(self, record: 'ExportCANFrame') -> int:
        """计算一帧的写出时刻。参数: record为范围内的导出帧。返回: 不带时区的当地时间纳秒或经过纳秒。

        异常: ValueError为非epoch模式下带日期与不带日期的帧混合；int64越界。
        """
        anchor = record.clock_anchor_ns
        if not self._started:
            self._start(record)
        # 经过秒数和采集日期都以首帧是否带日期确定零点，混用时没有共同零点；epoch已由用户声明同一时钟轴。
        elif (anchor is None) != (self.first_anchor is None) and self.spec.source_time_reference != 'epoch':
            raise ValueError('来源中有的文件带日期、有的没有，不能统一写出时间；请为没有日期的文件在paths项写start；'
                             '没有日期的行时间本身就是日历时间（自1970年起的秒数）时，可设source_time_reference: epoch')
        spec = self.spec
        if self.mode == 'recorded':
            value = checked_add_ns(checked_add_ns(record.output_time_ns, spec.output_offset_ns), spec.zone_shift_ns())
            if self.date_line_ns is None:
                # 日期行取首帧所属文件的日期参照（加整体平移），使行时间与原文件相同；没有参照时取首帧整秒。
                base = value - value % 10**9 if anchor is None else checked_add_ns(
                    checked_add_ns(anchor, spec.output_offset_ns), spec.zone_shift_ns())
                self.date_line_ns = base - base % 10**6
            return value
        # 经过秒数：带日期的帧以首帧的日期参照为零点；没有日期的帧已是行时间加逐文件偏移。
        elapsed = record.output_time_ns - (self.first_anchor if anchor is not None else 0)
        value = checked_add_ns(checked_add_ns(elapsed, spec.output_offset_ns), spec.date_origin_ns())
        if self.mode == 'capture_date' and self.date_line_ns is None:
            base = checked_add_ns(spec.date_origin_ns(), spec.output_offset_ns)
            self.date_line_ns = base - base % 10**6
        return value


def _asc_head(date_line: int | None) -> bytes:
    """写ASC文件头。参数: date_line为日期行当地时间纳秒，None表示来源没有日期。返回: CR+LF分行的bytes。异常: 日期越界。

    有日期时按规范写date、base、内部事件行及唯一的Begin Triggerblock；没有日期时只写base与内部事件行，
    因为规范的触发块必须带日期。不写冒充CANoe版本的// version行，也不写Start of measurement事件。
    """
    lines = []
    if date_line is not None:
        lines.append('date ' + _asc_date(date_line))
    lines += ['base hex  timestamps absolute', 'no internal events logged']
    if date_line is not None:
        lines.append('Begin Triggerblock ' + _asc_date(date_line))
    return ''.join(line + '\r\n' for line in lines).encode('ascii')


def export_can_frames(records,spec,interval,destination,budget,*,source,device_label,check_cancel=None,compact=False,integrity=True,file_consumer=None,
                      include_end: bool = False):
    """逐条筛选并写出原始范围，完整消费新暂存后发布。

    参数: records同次可关闭原帧流；spec格式/时间依据；interval分析范围；destination可复用公开输出根，内部file_consumer仍独占新目录；
        budget共享账本；source来源名；device_label设备；check_cancel取消回调；
        compact关闭逐帧副本/三时间/误差计算，仅保目标帧和必要清单；
        include_end为True时包含恰在范围终点的原帧（整会话导出到最后观测时刻），否则按含起点不含终点。
    返回: 公开ExportManifest含实际目录/清单/文件路径；内部file_consumer模式返回Path。
    异常: 格式/时间/原历史/I/O/预算/取消错；写出时间倒退或早于日期行；持续清理失败保export_cleanup_owner。
    """
    if type(compact) is not bool:
        raise TypeError('compact必须为bool')
    if type(spec) is not FrameExportSpec or type(interval) is not Interval:
        raise TypeError('帧导出需要FrameExportSpec和Interval')
    require_identifier(source,'frame_export.source')
    require_text(device_label, 'device_label')
    if check_cancel is not None and not callable(check_cancel):
        raise ValueError('帧导出取消回调必须可调用')
    if type(include_end) is not bool:
        raise TypeError('include_end必须为bool')
    date_origin=spec.date_origin_ns()
    clock=_OutputClock(spec)
    if file_consumer is not None and not callable(file_consumer):
        raise TypeError('file_consumer须为回调')
    owner=ExportFiles(destination,budget,integrity=integrity,timestamped=file_consumer is None)
    try:
        if not compact:
            owner.open_file('frames.jsonl')
        if spec.format=='asc':
            # 文件头要等首帧确定日期行后再写；空导出在结束时补写不带日期的文件头。
            owner.select_file('frames.asc')
        else:
            try:
                owner.worker=LegacyCANProcessWrite(budget,owner.temporary/'frames.blf')
            except BaseException as error:
                owner.worker=getattr(error,'can_process_write_cleanup_owner',None)
                raise
        owner.reader=iter(records)
        reconstruction=getattr(owner.reader,'export_metadata',None)
        if reconstruction is not None:
            _reserve_owned_ram(owner,_metadata_bytes(reconstruction)*16,'_fixed_cost')
        count=generated=limited=skipped=0
        max_float_error=0
        last=last_output=None
        for raw in owner.reader:
            if check_cancel is not None:
                check_cancel()
            _reserve_owned_ram(owner,1048576+(_metadata_bytes(raw.provenance)*16
                               if type(raw) is ExportCANFrame else len(raw.details.encode('utf-8'))*16
                               if type(raw) is SkippedCANFrame else 0),'_row_cost')
            try:
                if type(raw) is SkippedCANFrame:
                    if last is not None and raw.time_ns<last:
                        raise ValueError('未生成帧记录时间回退')
                    last=raw.time_ns
                    if interval.start_ns<=raw.time_ns<interval.end_ns or include_end and raw.time_ns==interval.end_ns:
                        if not compact:
                            owner.select_file('skipped_frames.jsonl')
                            owner.append((json.dumps({'time_ns':raw.time_ns,'reason':raw.reason,'details':raw.details},
                                ensure_ascii=False,separators=(',',':'))+'\n').encode('utf-8'))
                        skipped+=1
                    continue
                record=as_export_frame(raw,compact=True) if compact else as_export_frame(raw)
                if last is not None and record.time_ns<last:
                    raise ValueError('导出帧时间回退，不能重排原记录')
                last=record.time_ns
                if not (interval.start_ns<=record.time_ns<interval.end_ns or include_end and record.time_ns==interval.end_ns):
                    continue
                if record.frame.is_rx is None:
                    raise ValueError('原始报文导出需要收发方向is_rx')
                output_ns=clock.output(record)
                # 写出文件的时间必须不减；逐文件偏移或日期不一致造成倒退时拒绝发布，不在写出时重排。
                if last_output is not None and output_ns<last_output:
                    raise ValueError('写出时间倒退：请核对逐文件offset、start或文件日期，导出不重排原记录')
                last_output=output_ns
                if spec.format=='asc':
                    if count==0:
                        owner.select_file('frames.asc'); owner.append(_asc_head(clock.date_line_ns))
                    line_ns=output_ns if clock.date_line_ns is None else output_ns-clock.date_line_ns
                    if line_ns<0:
                        raise ValueError('写出时间早于ASC日期行，请核对output_offset')
                    payload,losses=_asc_line(record,line_ns)
                    owner.select_file('frames.asc'); owner.append(payload)
                else:
                    # BLF写接口需要明确长度；不得把内部占位值0当作原始DLC。
                    if not record.remote_dlc_known:
                        raise ValueError('远程帧未提供DLC，不能无损导出BLF；请导出ASC或提供含明确DLC的输入')
                    # 不调用旧库的隐式“相对时间头归零”分支；缺日期先要求显式映射。写库按UTC数值写文件头，
                    # 传入的当地时间纳秒因此原样成为文件头的当地日期时间。
                    if output_ns<631152000*10**9:
                        raise ValueError('现有BLF写库不支持1990年以前的日期，不能改写为固定参考日期')
                    if type(record.frame.channel) is not int or not 0<=record.frame.channel<65535:
                        raise ValueError('BLF需要0至65534的明确整数通道，避免写库隐式改通道')
                    # 库接口仅接受float秒；记录转换误差，同时以整数索引保留精确真值。
                    timestamp=output_ns/10**9
                    if not compact:
                        delta=abs(Fraction(timestamp)*10**9-output_ns)
                        max_float_error=max(max_float_error,(delta.numerator+delta.denominator-1)//delta.denominator)
                    owner.worker.write(replace(record.frame,timestamp=timestamp))
                    losses=('error_frame_flags_or_payload',) if record.frame.is_error_frame else ()
                if not compact:
                    owner.select_file('frames.jsonl')
                    packet={'index':count,'source':source,'sequence':record.sequence,'analysis_time_ns':record.time_ns,
                        'source_time_ns':record.output_time_ns,'output_time_ns':output_ns,'frame_origin':record.frame_origin,
                        'provenance':dict(record.provenance),'frame':frame_to_dict(record.frame),'format_limits':losses}
                    if not record.remote_dlc_known:
                        packet['frame']['dlc']=None
                    owner.append((json.dumps(packet,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode('utf-8'))
                count+=1; generated+=record.frame_origin=='generated'; limited+=bool(losses)
            finally:
                _release_owned_ram(owner,owner._row_cost,'_row_cost')
        owner.close_reader()
        # ASC按规范以End TriggerBlock结束触发块；没有任何帧时只写不带日期的文件头。
        if spec.format=='asc':
            owner.select_file('frames.asc')
            owner.append(_asc_head(None) if count==0 else b'End TriggerBlock\r\n' if clock.date_line_ns is not None else b'')
        # 旧写进程真正结束后才能回读摘要；文件没关、摘要失败均不发布正式目录。
        if owner.worker is not None:
            owner.worker.finish()
            owner.worker=None
            owner.register_external('frames.blf')
        metadata={'frame_origin':'can_frames','device_label':device_label,'source':source,'format':spec.format,
            'range_ns':(interval.start_ns,interval.end_ns),'output_offset_ns':spec.output_offset_ns,
            'source_time_reference':spec.source_time_reference,'capture_date':spec.capture_date,
            'timezone_offset_minutes':spec.timezone_offset_minutes,'date_origin_ns':date_origin,
            'source_timezone_offset_minutes':spec.source_timezone_offset_minutes,
            'time_basis':clock.mode,'date_line_ns':clock.date_line_ns,'end_inclusive':include_end,
            'frames':count,'generated':generated,'passthrough':count-generated,'format_limited_frames':limited,
            'skipped_grid_points':skipped,
            'reconstruction':reconstruction,
            'time_precision':'integer_ns_text' if spec.format=='asc' else 'legacy_float_seconds',
            }
        if compact:
            metadata['row_format']='compact-v2'
        else:
            metadata.update(max_float_conversion_error_ns=max_float_error,exact_source_index='frames.jsonl')
        output=owner.finish(metadata)
        if file_consumer is not None: file_consumer(tuple(owner.files))
        return output
    except BaseException as error:
        owner._failed = True
        _cleanup_owner(owner,error,'export_cleanup_owner','原始报文导出')
        raise
