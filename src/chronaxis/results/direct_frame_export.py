"""直接导出的流程：一个来源的多个文件按时间归并，一趟读取写出一份或多份原始报文导出（FIX-EXPORT-01）。

输入: 来源的文件声明（ASCSpec、BLFSpec、MDFSpec或原始报文CSV的CANCSVSpec，按配置里的先后）、文件合并方式、写出规格FrameExportSpec、一组导出范围。
输出: 每个范围一个新目录，里面是帧文件与完成清单manifest.json；清单字段与原有导出相同。帧文件名由用户给（FRAME-CONVERT-01）：
    范围自带的名字（调用方已填好窗口名、片段号或段名）优先，否则用spec.name；不带扩展名，按导出格式加上。
    分开写出（spec.split为True，EXPORT-SPLIT-01）时目录里是每个有帧的源文件各一个输出文件（名字里的{source}换成源文件名）
    与清单：一份导出里的各文件共用同一个写出依据（日期行、BLF文件头开始时刻），所以时间接续；各文件内保持归并先后，
    文件之间的交叠照原样保留。清单另记split与source_files（各输出文件对应的源文件名与帧数）。
    写成CSV（FIX-CSV-01）只有这条路径：各帧一律由帧字段整批写成原始报文CSV行，时间戳为写出时刻的时分秒。
流程: 每个文件一个扫描器，按块交出一批一批的帧。file_merge为time_order时按（时间、文件先后、文件内先后）归并：
    文件到了该它出帧的时候才开始读，内存只与同时交叠的文件数有关；为concatenate时按文件先后逐个处理，只核对交界处时间不回退。
    归并出的每一组帧，按各个范围筛出属于它的那一段，算出写出时间；来源与目标同格式时只改时间
    （ASC改行首的时间文字、其余字节原样，BLF改对象里的时间、对象原样），不同格式时由帧字段整批生成；
    原始报文CSV来源（FIX-CSV-01）一律由帧字段生成，多个文件只按文件先后接续。整批处理不认写法的ASC文件按记录读
    （FIX-EXPORT-03，见direct_asc的“按记录读”），这些帧也由帧字段生成；是否只改时间按每一批有没有原行的字节决定。
    一趟读取同时服务所有范围（整会话一个，或每个窗口片段一个）；窗口范围在时间走过它的终点后立即收尾，不同时开着大量文件。
    全部范围两侧都有界时（按窗口导出，或显式分析范围的整会话导出），ASC文件只读这些范围附近的字节（FIX-EXPORT-02，
    见direct_asc的“按时间范围读”）：文件的首帧、末帧时间另由文件开头与末尾取得，清单的范围与多文件交界的核对不受影响；
    被跳过的字节不检查。RANGE_SEEK_ENABLED为False时一律从头读到尾，供同一输入对照。
    调用方允许的进程数大于1、ASC文件合计不小于PROCESS_MIN_BYTES时，另起一个进程池给ASC文件做整批切分（FIX-EXPORT-02，
    见direct_asc的“多进程切分”），此时ASC每块改用256 KiB；进程数不超过调用方给的数，也不超过DIRECT_WORKERS。
    结果与不起进程时逐字节相同。进程池由本对象拥有，close()时结束。
写出时间的规则（记录时钟、capture_date、经过秒数、日期行、时区与output_offset）与原有导出的_OutputClock相同，报错文字也相同。
报文重采样（FIX-EXPORT-02）：给了重采样声明时读两趟。第一趟只收集被重建规则点名的帧（results.direct_rebuild；未知报文取最近邻时
    连同未知报文，FIX-EXPORT-03），读完后对每个范围用现有的重建计算算出生成帧；第二趟照上面的流程写出，范围内收集过的原帧丢掉，
    生成帧按时间插在其间（同一时刻原帧在前），
    沿用所依据原帧所在文件的记录时钟与日期参照。清单照常记generated、passthrough、skipped_grid_points与reconstruction。
不在范围内的内容（扫描器认不出的写法、内存预算不够）抛DirectExportUnsupported，由调用方改走原有的逐帧路径；
重采样时被点名报文的数据有问题（帧长不符、规则与帧型的歧义、范围内的帧DBC不认识等）与重建计算的错误，直接报出与逐帧路径
相同类型、相同文字的错误，不再退回重读（FIX-EXPORT-03，各项的报错时机见results.direct_rebuild）。
抛出任何异常前都先删掉本次已经写出的目录与文件，不留半成品。
本模块只读输入文件，只写调用方给的新目录；不解码信号，不使用python-can读写普通报文。
"""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from decimal import Decimal
from operator import attrgetter
import multiprocessing
import os

import numpy as np

from ..core.models import Interval
from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.mdf import MDFSpec
from ..sources.file_boundaries import boundary_message
from ..sources.frame_kinds import frame_kind, unhandled_kind
from ..sources.protocol import SourceReadError
from ..sources.raw_can import CANTextError
from ..sources.raw_csv import CANCSVSpec
from ..sources.raw_csv_batch import CSV_BLOCK_BYTES
from ..timebase.conversion import checked_add_ns
from .budget import _release_owned_ram, _reserve_owned_ram, _close_file_handle
from .direct_asc import (ASC_BLOCK_BYTES, ASC_PROCESS_BLOCK_BYTES, ASCFileScanner, ASCLayoutUnsupported, ASCRecordScanner,
                         build_asc_lines, rewrite_asc_lines)
from .direct_blf import BLF_CHUNK_BYTES, BLFContainerWriter, BLFFileScanner, build_blf_objects, rewrite_blf_objects
from .direct_csv import CSV_HEAD, CSVFileScanner, build_csv_lines
from .direct_mdf import MDFFileScanner
from .mf4_writer import MF4FrameWriter
from .channel_map import row_channels
from .direct_frames import DirectExportUnsupported, FrameBatch, FrameColumns, gather_rows
from .direct_rebuild import DirectRebuild, DirectResampling, MatchedFrames, RuleMatcher
from .errors import BudgetExceededError
from .export_files import ExportFiles
from .frame_exports import FrameExportSpec, _asc_head, split_output_names
from .frame_names import fill_name, name_template, partial_name, unique_names
from .frame_pieces import PieceRule, PieceStream
from .owned_directory import directory_identity, remove_owned_directory

DIRECT_WORKERS = max(1, min(4, os.cpu_count() or 1))  # 整批找帧、解压与压缩用的线程数。
_WORK_COST = 64 * 1024 * 1024  # 归并、改写与待写出的工作数组，按这个固定数额预约。
_BUILD_SLICE = 40000  # 跨格式写ASC行时，一段交给一个线程的帧数。
_TIME_SLACK_NS = 1000  # BLF的分析时间带读取库浮点秒的尾数，与归并用的时间相差不超过1微秒。
_BLF_EARLIEST_NS = 631152000 * 10**9  # 1990年；BLF文件头不能表示更早的日期。
_ORDINAL_COST = 8  # 重采样时被点名帧的文件内序号（int64），每帧8字节，存到第二趟写完（FIX-EXPORT-03验收第1轮）。
RANGE_SEEK_ENABLED = True  # False时ASC文件一律从头读到尾；测试用它对照按范围读的结果。
PROCESS_MIN_BYTES = 64 * 1024 * 1024  # ASC文件合计不到这么多字节时不起切分进程：进程启动要一两秒，小文件得不偿失。


def _drop_writer(writer: object) -> None:
    """没有收尾的写入器：MF4的要退还它预约的内存。参数: writer (object): 写入器或None。返回: None。异常: 无。"""
    if type(writer) is MF4FrameWriter:
        writer.close()


def _output_kind(export_format: str) -> tuple:
    """输出格式拆成四个互斥的真假值，供写出各步逐种列明。

    参数: export_format (str): 输出格式。返回: (是不是ASC, 是不是CSV, 是不是BLF, 是不是MF4)，恰好一个为True。异常: RuntimeError为没有列出的格式。
    """
    flags = export_format == 'asc', export_format == 'csv', export_format == 'blf', export_format == 'mf4'
    if not any(flags):
        raise unhandled_kind(export_format, 'writing frames')
    return flags


class DirectRange:
    """一份导出的范围与去处。

    lower_ns、upper_ns为分析时间范围（含起点、不含终点），None表示那一侧不限；destination为这份导出的新目录；
    label为调用方自己的标记，原样带回结果。session为True表示整会话导出：清单里的范围在读完后按观测到的首末时间确定，
    此时domain_start_ns、domain_end_ns、domain_explicit为配置的分析范围及它是否由用户显式给出。
    name为这份导出的文件名（不带扩展名，窗口名、片段号、段名已填好，分开写出时可含{source}），None表示用spec.name（FRAME-CONVERT-01）。
    """

    __slots__ = ('lower_ns', 'upper_ns', 'destination', 'label', 'session', 'domain_start_ns', 'domain_end_ns', 'domain_explicit',
                 'name')

    def __init__(self, lower_ns, upper_ns, destination, label, session, domain_start_ns, domain_end_ns, domain_explicit,
                 name: 'str | None' = None):
        """保存各项。参数: 见类说明；name (str | None)为这份导出的文件名。返回: None。异常: 无；请用window()或whole_session()建立。"""
        self.lower_ns, self.upper_ns, self.destination, self.label = lower_ns, upper_ns, destination, label
        self.session, self.domain_start_ns, self.domain_end_ns = session, domain_start_ns, domain_end_ns
        self.domain_explicit, self.name = domain_explicit, name

    @classmethod
    def window(cls, interval, destination, label=None, name: 'str | None' = None):
        """建立一个窗口片段的范围。参数: interval为Interval（含起点、不含终点）；destination为新目录；label为调用方标记；
        name (str | None)为这份导出的文件名（见类说明）。
        返回: DirectRange。异常: TypeError为interval不是Interval。"""
        if type(interval) is not Interval:
            raise TypeError('A window range must be an Interval')
        return cls(interval.start_ns, interval.end_ns, destination, label, False, interval.start_ns, interval.end_ns, True, name)

    @classmethod
    def whole_session(cls, domain, explicit, destination, label=None, name: 'str | None' = None):
        """建立整会话的范围。参数: domain为配置的分析范围Interval；explicit为它是否由用户显式给出（否则导出全部帧）；
        destination为新目录；label为调用方标记；name (str | None)为这份导出的文件名（见类说明）。
        返回: DirectRange。异常: TypeError为参数类型不对。"""
        if type(domain) is not Interval or type(explicit) is not bool:
            raise TypeError('A whole-session range needs an Interval and a bool')
        return cls(domain.start_ns if explicit else None, domain.end_ns if explicit else None, destination, label, True,
                   domain.start_ns, domain.end_ns, explicit, name)

    @classmethod
    def segment(cls, lower_ns: 'int | None', upper_ns: 'int | None', destination: 'Path', label: object = None, name: 'str | None' = None) -> 'DirectRange':
        """建立报文文件工具截取的一段，两端可以有一端不限（BUG-RANGE-002）。

        参数: lower_ns (int | None): 起点，分析时间纳秒，包含；None为不限；upper_ns (int | None): 终点，分析时间纳秒，不含；None为不限；
            destination (Path): 这份导出的新目录；label (object): 调用方标记，原样带回结果；name (str | None): 这份导出的文件名（见类说明）。
        返回: DirectRange，写法同整会话的范围：清单里的范围在读完后按观测到的首末时间确定。异常: 无（起点早于终点由调用方核对过）。
        做法: 不限的一端用int64的最小、最大值占位，切份与按范围读都认这个写法。不经过Interval：它要求整段的长度也放得进int64，
            没有起点、终点又不早于0时，占位的起点到终点超过int64，以前就在这里以TimeOverflowError退出。
        """
        lower, upper = -(2**63) if lower_ns is None else lower_ns, 2**63 - 1 if upper_ns is None else upper_ns
        return cls(lower, upper, destination, label, True, lower, upper, True, name)


class DirectResult:
    """一份导出的结果。label为调用方给的标记；files为写出的各文件的名称与字节数（交给导出索引登记）；
    actual为这份导出实际覆盖的分析范围（整会话且没有可导出的范围时为None）；frames为写出的帧数；
    spans为各帧文件写出的首末时刻（CAN-TOOLS-01，转换记录用）：((文件名, 首帧写出时刻纳秒, 末帧写出时刻纳秒), ...)，
    只含写了帧的文件；写出时刻就是文件里写的时间（有日期时为当地日期时间，没有日期时为经过时间）。"""

    __slots__ = ('label', 'files', 'actual', 'frames', 'spans')

    def __init__(self, label, files, actual, frames, spans=()):
        """保存各项。参数: 见类说明。返回: None。异常: 无。"""
        self.label, self.files, self.actual, self.frames, self.spans = label, files, actual, frames, spans


class _Clock:
    """按范围内首帧确定写出依据，把导出时钟整批换成写出时刻；规则与原有导出的_OutputClock相同。

    三种依据：recorded写回记录时钟（来源带日期，或显式epoch）；capture_date以采集日期零点加经过秒数；elapsed只写经过秒数（仅ASC）。
    """

    __slots__ = ('spec', 'mode', 'first_anchor', 'date_line_ns', '_offset', '_zone', '_origin')

    def __init__(self, spec):
        """保存规格与固定平移。参数: spec为FrameExportSpec。返回: None。异常: 日期越界。"""
        self.spec = spec
        self.mode = self.first_anchor = self.date_line_ns = None
        self._offset, self._zone, self._origin = spec.output_offset_ns, spec.zone_shift_ns(), spec.date_origin_ns()

    def start(self, anchor):
        """由范围内第一帧所属文件的日期参照确定写出依据。参数: anchor为日期参照纳秒或None。返回: None。
        异常: ValueError为带日期来源又填capture_date，或没有日期却要写BLF。"""
        spec = self.spec
        self.first_anchor = anchor
        if spec.source_time_reference == 'epoch' or spec.source_time_reference == 'auto' and anchor is not None:
            if spec.capture_date is not None:
                raise ValueError('The source already has a date (ASC date line, BLF file header or start), so capture_date cannot be written; to shift all times use output_offset')
            self.mode = 'recorded'
        else:
            self.mode = 'capture_date' if spec.capture_date is not None else 'elapsed'
            if spec.format in ('blf', 'mf4') and self.mode == 'elapsed':
                raise ValueError(f'The source has no date, so {spec.format.upper()} export needs capture_date; or write start for the file in its paths item')

    def values(self, out_ns, anchor):
        """把同一个文件的若干帧的导出时钟换成写出时刻。

        参数: out_ns为int64数组（按先后，不为空）；anchor为该文件的日期参照或None。返回: int64数组，不带时区的当地时间纳秒或经过纳秒。
        异常: ValueError为非epoch模式下带日期与不带日期的文件混合；时间越界错误与原有导出相同。
        """
        if (anchor is None) != (self.first_anchor is None) and self.spec.source_time_reference != 'epoch':
            raise ValueError('Some source files have a date and some do not, so their times cannot be written together; write start in the paths item of each file without a date. If the times in a file without a date are already calendar times (seconds since 1970), set source_time_reference: epoch')
        if self.mode == 'recorded':
            first, second = self._offset, self._zone
        else:
            # 经过秒数：带日期的帧以首帧的日期参照为零点；没有日期的帧已是行时间加逐文件偏移。
            out_ns = out_ns - (self.first_anchor if anchor is not None else 0)
            first, second = self._offset, self._origin
        # 整批相加不查溢出；先用首末两帧按原有的逐帧算法走一遍，越界时报出相同的错误。
        for edge in (int(out_ns[0]), int(out_ns[-1])):
            checked_add_ns(checked_add_ns(edge, first), second)
        return out_ns + (first + second)

    def date_line(self, anchor, value):
        """由范围内第一帧确定ASC日期行（BLF也记入清单）。参数: anchor为第一帧所属文件的日期参照或None；value为第一帧的写出时刻。
        返回: None。异常: 时间越界。"""
        if self.mode == 'recorded':
            # 日期行取首帧所属文件的日期参照（加整体平移），使行时间与原文件相同；没有参照时取首帧整秒。
            base = value - value % 10**9 if anchor is None else checked_add_ns(checked_add_ns(anchor, self._offset), self._zone)
            self.date_line_ns = base - base % 10**6
        elif self.mode == 'capture_date':
            base = checked_add_ns(self._origin, self._offset)
            self.date_line_ns = base - base % 10**6


class _Source:
    """归并中的一个文件：扫描器、读取进度与当前这一批帧。

    index为文件在配置里的先后；rows为True表示来源与目标同格式（只改时间），否则跨格式（由帧字段生成）。
    lower为本文件所有帧的时间下界。batch为当前批，keys为其中各帧归并用的时间，used为已经交出去的帧数；
    taken为当前批之前已经读过的帧数（当前批第k帧是本文件的第taken+k帧），文件读完后就是它读到的总帧数。
    ranges不为None时只请扫描器读这些时间范围附近的帧（仅ASC）。
    frame_filter不为None时每批读入后先按ID与通道去掉不要的帧（CAN-TOOLS-01），seen为顺带记下ID与通道的FilterSeen或None。
    筛掉的帧不进归并、不计taken：重采样两趟按同一条件筛选，“文件内第几帧”在两趟里一致。
    exact为True时，用来判断范围的时间是文件里记录的精确时刻（报文文件工具用，BUG-RANGE-001）；False时是分析时间（分析里的导出用，
    BLF的分析时间带读取库浮点秒的舍入，窗口与活动的起止也是这种时间）。两者相差不到1微秒，ASC与原始报文CSV完全相同。
    channel_state不为None时（CHANNEL-MERGE-01）每批读入后、筛选之前，先由它记下本批的通道并按本文件的改号换成新通道；
    之后筛选、归并与写出都只看新通道号。
    """

    __slots__ = ('index', 'spec', 'scanner', 'rows', 'lower', 'generator', 'batch', 'keys', 'used', 'taken', 'ranges',
                 'frame_filter', 'seen', 'raw_first', 'raw_last', 'channel_state', 'exact')

    def __init__(self, index, spec, scanner, rows, ranges=None, frame_filter: 'FrameFilter | None' = None,
                 seen: 'FilterSeen | None' = None, channel_state: 'ChannelState | None' = None, exact: bool = False):
        """保存各项。参数: index文件先后；spec文件声明；scanner扫描器；rows是否同格式；ranges为要读的时间范围列表或None；
            frame_filter为FrameFilter或None；seen为FilterSeen或None；channel_state为本文件的ChannelState或None；
            exact (bool): 判断范围用文件里记录的精确时刻，见类说明。
        返回: None。异常: 无。
        raw_first、raw_last为筛选前读到的帧的最早、最晚分析时间（开了筛选时才记，没有帧时为None）：观测范围按全部帧算，
        与逐帧导出相同，筛选只决定写出哪些帧，不改变整会话导出的范围。"""
        self.index, self.spec, self.scanner, self.rows, self.ranges = index, spec, scanner, rows, ranges
        self.frame_filter, self.seen, self.channel_state, self.exact = frame_filter, seen, channel_state, exact
        self.raw_first = self.raw_last = None
        first = getattr(scanner, 'first_key', None)
        self.lower = scanner.key_base if first is None else first
        self.generator = self.batch = self.keys = None
        self.used = self.taken = 0

    def range_ns(self, stamp_ns: np.ndarray) -> np.ndarray:
        """把文件内时间换成判断范围用的时间。参数: stamp_ns (np.ndarray): 文件内时间，int64纳秒。
        返回: int64数组，与stamp_ns等长：exact为True时是精确的整数相加，否则是分析时间。异常: 同扫描器的analysis_ns。"""
        return stamp_ns + self.scanner.key_base if self.exact else self.scanner.analysis_ns(stamp_ns)

    def load(self):
        """读入下一批不为空的帧。参数: 无。返回: bool，False表示文件已读完。
        异常: 扫描器的异常；内存预算不够时改抛DirectExportUnsupported。"""
        if self.generator is None:
            self.generator = self.scanner.batches() if self.ranges is None else self.scanner.batches(self.ranges)
        if self.batch is not None:
            self.taken += len(self.batch)
        self.batch = self.keys = None
        self.used = 0
        while True:
            try:
                batch = next(self.generator)
            except StopIteration:
                return False
            except BudgetExceededError as error:
                raise DirectExportUnsupported('The memory budget is not enough for direct export') from error
            if len(batch) and self.channel_state is not None:
                # 先记下通道并改号（开了改号或要记通道时扫描器总会给出帧字段，见_open_sources），筛选按新通道号。
                batch.columns = self.channel_state.apply(batch.kind, batch.columns)
            if len(batch) and self.frame_filter is not None:
                # 先记下筛选前的首末分析时间（文件内不减，取这一批首末即可），观测范围按全部帧算。
                edge = self.range_ns(batch.stamp_ns[[0, -1]])
                self.raw_first = int(edge[0]) if self.raw_first is None else self.raw_first
                self.raw_last = int(edge[1])
                # 报告要写筛选前的帧数时（HTML-REPORT-01）按时间段数一遍；文件内时间不减，每段只查两个位置。
                if self.seen is not None and self.seen.ranges:
                    self.seen.count(self.range_ns(batch.stamp_ns))
                # 按ID与通道筛选：开了筛选时扫描器总会给出帧字段（_open_sources），整批算掩码后只留要写出的帧。
                keep = self.frame_filter.mask(batch.kind, batch.columns, self.seen)
                if not keep.all():
                    batch = batch.take(keep)
            if len(batch):
                self.batch, self.keys = batch, batch.stamp_ns + self.scanner.key_base
                return True

    def close(self):
        """结束读取并归还扫描器预约的内存。参数: 无。返回: None。异常: 生成器收尾时的异常。"""
        if self.generator is not None:
            self.generator.close()
            self.generator = None
        self.batch = self.keys = None


class _Target:
    """一份导出的写出状态：范围、写出时钟、输出文件与计数。

    重采样时generated为这份范围的重建结果（GeneratedFrames，其中used是已经写出的生成帧数），made为已写出的生成帧数，
    seen为范围内读到的原帧数（被点名的也算）；不重采样时generated为None。count是已写出的总帧数（原样保留的加生成的）。
    first_output、last_output为合成一个文件时首帧、末帧的写出时刻（没写帧时为None；first_output供转换记录，CAN-TOOLS-01）。
    """

    __slots__ = ('range', 'position', 'lower', 'upper', 'clock', 'owner', 'stream', 'writer', 'count', 'limited',
                 'first_output', 'last_output', 'start_ns', 'finished', 'identity', 'result', 'generated', 'made', 'seen',
                 'parts', 'file_name', 'names', 'streams', 'protection')

    def __init__(self, spec, position, item):
        """建立尚未写出任何内容的状态。参数: spec为FrameExportSpec；position为在调用方列表里的位置；item为DirectRange。
        返回: None。异常: 日期越界。"""
        self.range, self.position, self.lower, self.upper = item, position, item.lower_ns, item.upper_ns
        self.clock = _Clock(spec)
        self.owner = self.stream = self.writer = self.last_output = self.start_ns = self.identity = self.result = None
        self.first_output = None
        self.generated = None
        self.count = self.limited = self.made = self.seen = 0
        self.finished = False
        # 分开写出时：源文件先后 → 这份导出里它对应的输出文件（_Part）；合成一个文件时不用。
        # 切成几份时（CAN-TOOLS-02）键为(这一路, 份的序号)，这一路是源文件先后（按源文件分开时）或0（合成一路时）。
        self.parts = {}
        # 切成几份时每一路的切分状态（PieceStream），键为这一路；不切时为空。
        self.streams = {}
        # 文件名（FRAME-CONVERT-01）：合成一个文件时为file_name；分开写出时names与各源文件一一对应。由DirectFrameExport填。
        self.file_name, self.names = None, ()
        # 按信号改写时这份导出的接续状态：计数器（CAN-TOOLS-03/C3，results.frame_protection.ProtectionSet.apply）与噪声的随机数发生器
        # （CAN-TOOLS-04/C1，results.frame_edit.FrameEditSet）；都没有时一直为空。
        self.protection = {}


class _Part:
    """分开写出时，一份导出里某个源文件对应的输出文件（EXPORT-SPLIT-01）。

    name为输出文件名；stream为打开着的文件（收尾后为None）；writer为BLF容器写入器（ASC、CSV为None）；
    count为已写出的帧数，CSV的行序号从它接着编；last_output为最后一帧的写出时刻（BLF文件头的结束时刻用它）；
    first_output为第一帧的写出时刻（转换记录用，CAN-TOOLS-01）；
    closed为True表示已收尾并登记，之后不能再写。不变量：只有写过至少一帧的源文件才有_Part，所以不会产生空文件。
    """

    __slots__ = ('name', 'stream', 'writer', 'count', 'first_output', 'last_output', 'closed')

    def __init__(self, name: str) -> None:
        """建立尚未打开文件的状态。参数: name为输出文件名。返回: None。异常: 无。"""
        self.name = name
        self.stream = self.writer = self.first_output = self.last_output = None
        self.count = 0
        self.closed = False


def _target_order(target):
    """给出范围的处理次序：两侧不限的整会话范围在前，其余按起点先后，起点相同按调用方给出的先后。
    参数: target为_Target。返回: 可比较的元组。异常: 无。"""
    return target.lower is not None, target.lower or 0, target.position


class DirectFrameExport:
    """一次直接导出：拥有扫描器、线程池、各份导出的输出文件，以及归并用的内存预约。

    用法: 构造后调用一次run()；成功后close()。任何异常下调用abandon()，它关闭全部资源并删掉本次写出的目录。
    通常经export_frames_directly()使用。
    """

    def __init__(self, files, file_merge, spec, ranges, budget, *, source, device_label, check_cancel=None,
                 workers=DIRECT_WORKERS, asc_block_bytes=ASC_BLOCK_BYTES, blf_chunk_bytes=BLF_CHUNK_BYTES,
                 csv_block_bytes: int = CSV_BLOCK_BYTES, resampling: 'DirectResampling | None' = None, processes: int = 1,
                 asc_process_block_bytes: int = ASC_PROCESS_BLOCK_BYTES, integrity: bool = False,
                 filter_seen: 'FilterSeen | None' = None, channels: 'Sequence[ChannelState | None] | None' = None,
                 pieces: 'PieceRule | None' = None, edits: 'FrameEditSet | None' = None, exact_ranges: bool = False):
        """核对参数；不打开任何文件。

        参数: files为ASCSpec、BLFSpec、MDFSpec或CANCSVSpec的序列（配置里的先后）；file_merge为'time_order'或'concatenate'；spec为FrameExportSpec；
            ranges为DirectRange的序列；budget为共享资源账本；source为来源名；device_label为设备标签（记入清单）；
            check_cancel为可选的无参取消回调；workers为线程数（1表示不用线程池）；asc_block_bytes、blf_chunk_bytes、
            csv_block_bytes为每块字节数，测试用小值核对结果不随块的切法变化；
            resampling为报文重采样的声明（DirectResampling），None表示原样导出；
            processes为允许用来切分ASC文本的进程数上限（配置的execution.process_count），1表示不起进程；
            asc_process_block_bytes为起了进程时ASC每块的字节数；
            integrity为True时（配置开了diagnostics.integrity）各份导出写完后回读帧文件算SHA-256，记入清单与导出索引；
            filter_seen为FilterSeen或None：spec写了筛选条件时，读到的帧的ID与通道（不论是否保留）记在这里，
            调用方在筛选后一帧都没有时用它报错（CAN-TOOLS-01）；
            channels为None，或与files一一对应的ChannelState或None（CHANNEL-MERGE-01）：给了的文件读入时记下通道、按它的改号换通道，
            调用方在导出结束后从这些对象读出各文件的通道。
            pieces为None，或切成几份的规则PieceRule（CAN-TOOLS-02）：每一路输出按时长或帧数切成几个文件，名字里的{piece}换成份的序号；
            按源文件分开写出（spec.split）时每个源文件各自切，否则全部源文件合成一路再切。不能与重采样同用。
            edits为None，或按信号改写报文的FrameEditSet（CAN-TOOLS-03/C1）：每一批要写出的帧先套用改写，再照原样写出——同格式时
            原行、原对象只换了数据字节，跨格式与CSV由改后的帧字段生成；每条改写的计数累计在edits.stats里。不能与重采样同用；
            exact_ranges (bool): True时一帧在不在范围里、在不在改写的时间段里都按文件里记录的精确时刻判断（报文文件工具用，BUG-RANGE-001），ranges与改写的
            时间段也须是精确换算的；False时按分析时间判断（分析里的导出用）。只有BLF的两种时间不同，相差不到1微秒。
        返回: None。异常: TypeError、ValueError为参数不合要求。
        """
        # 切成几份只给转换命令用，不与重采样同用：重采样的生成帧可能在源文件读完后才到期，份的收尾时机会乱。
        if pieces is not None and (type(pieces) is not PieceRule or resampling is not None):
            raise TypeError('Pieces need a PieceRule and cannot be combined with resampling')
        self._pieces = pieces
        # 按信号改写（CAN-TOOLS-03/C1）不与重采样同用：重建的帧再改写，语义不清（决定第16项）。
        from .frame_edit import FrameEditSet
        if edits is not None and (type(edits) is not FrameEditSet or resampling is not None):
            raise TypeError('Edits need a FrameEditSet and cannot be combined with resampling')
        self._edits, self._exact = edits, exact_ranges
        if type(integrity) is not bool:
            raise TypeError('integrity must be bool')
        from .frame_filter import FilterSeen
        if filter_seen is not None and type(filter_seen) is not FilterSeen:
            raise TypeError('filter_seen must be a FilterSeen')
        self._filter_seen = filter_seen
        from .channel_map import ChannelState
        if channels is not None and (len(channels) != len(files)
                                     or any(item is not None and type(item) is not ChannelState for item in channels)):
            raise TypeError('channels must give a ChannelState or None for each file')
        self._channels = tuple(channels) if channels is not None else (None,) * len(files)
        if type(processes) is not int or processes < 1:
            raise ValueError('The process count must be an integer of at least 1')
        if resampling is not None and type(resampling) is not DirectResampling:
            raise TypeError('The resampling setting must be a DirectResampling')
        if type(spec) is not FrameExportSpec or file_merge not in ('time_order', 'concatenate'):
            raise TypeError('Direct export needs a FrameExportSpec and a decided file merge mode')
        if not files or any(type(item) not in (ASCSpec, BLFSpec, MDFSpec, CANCSVSpec) for item in files):
            raise TypeError('Direct export needs an ASCSpec, BLFSpec, MDFSpec or CANCSVSpec')
        if any(type(item) is not DirectRange for item in ranges):
            raise TypeError('The direct export range must be a DirectRange')
        if check_cancel is not None and not callable(check_cancel):
            raise ValueError('The cancel callback must be callable')
        self._files, self._merge, self._spec, self._budget = tuple(files), file_merge, spec, budget
        self._source, self._device, self._cancel = source, device_label, check_cancel
        self._workers, self._asc_block, self._blf_chunk = int(workers), int(asc_block_bytes), int(blf_chunk_bytes)
        self._csv_block = int(csv_block_bytes)
        # 按起点排好，逐组处理时只看时间上够得着的那几份。
        self._targets = sorted((_Target(spec, position, item) for position, item in enumerate(ranges)), key=_target_order)
        self._front = 0  # 这之前的范围都已收尾。
        self._ranges = self._seek_ranges()  # ASC文件要读的时间范围；None表示从头读到尾。
        self._sources, self._pool = [], None
        # ASC切分用的进程池（没有起时为None）、进程数上限与起了进程时的块大小。
        self._processes, self._process_count = None, min(processes, DIRECT_WORKERS)
        self._asc_process_block = int(asc_process_block_bytes)
        self._integrity = integrity
        self._by_index = {}  # 文件先后 → 归并中的那个文件。
        self._held_cost = self._work_cost = self._generated_cost = self._dropped_cost = 0
        # 重采样：声明、第一趟的收集表与重建计算（用完即关）、各文件被点名帧的文件内序号（收集时按批存在_ordinals里，
        # 收集完接成_dropped）、各文件的总帧数。
        self._resampling, self._matched, self._rebuild = resampling, None, None
        self._dropped, self._ordinals, self._file_frames = {}, {}, {}
        # 分开写出（EXPORT-SPLIT-01）。_retire_files为True时，一个源文件读完就给它的输出文件收尾；只在写出那一趟、且不重采样时打开
        # （重采样的生成帧可能在源文件读完之后才到期，那时各输出文件保留到这份导出收尾）。
        # 切成几份（CAN-TOOLS-02）也走分开写出的路：每份一个输出文件；不按源文件分开时，全部源文件同属一路（键0）。
        self._split = spec.split or pieces is not None
        # 各份导出的文件名（FRAME-CONVERT-01）：范围自带的名字优先，否则用spec.name；在打开任何文件前算好并核对。
        for target in self._targets:
            template = target.range.name if target.range.name is not None else spec.name
            if template is None:
                raise ValueError('Frame export needs a file name (name)')
            piece = ('piece',) if pieces is not None else ()
            template = name_template(template, spec.format, allowed=(('source',) if spec.split else ()) + piece, required=piece)
            if pieces is not None:
                # {piece}要到写出时才知道：这里先按每一路填好{source}，留下{piece}；各路的名字不能相同。
                paths = [item.path for item in self._files] if spec.split else [None]
                target.names = tuple(partial_name(template, source=None if path is None else path.stem) for path in paths)
                unique_names([name.casefold() for name in target.names], [str(path) for path in paths])
            elif spec.split:
                target.names = split_output_names([item.path for item in self._files], spec.format, template)
            else:
                target.file_name = fill_name(template, spec.format)
        self._retire_files = False
        self._closed = False
        self.observed = (None, None)  # 全部帧的最早与最晚分析时间。

    @property
    def closed(self):
        """返回是否已关闭。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def _seek_ranges(self):
        """算出ASC文件要读的时间范围。参数: 无。返回: 按先后排好、互不重叠的(起点, 终点)列表；有范围一侧不限或总开关关闭时为None。
        异常: 无。各份导出的范围两端各放宽一点余量后，把相接或重叠的并成一段。"""
        if not RANGE_SEEK_ENABLED or not self._targets or any(target.lower is None or target.upper is None for target in self._targets):
            return None
        spans = sorted((target.lower - _TIME_SLACK_NS, target.upper + _TIME_SLACK_NS) for target in self._targets)
        merged = [list(spans[0])]
        for low, high in spans[1:]:
            if low <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], high)
            else:
                merged.append([low, high])
        return [(low, high) for low, high in merged]

    def _observed(self, first: 'int | None', last: 'int | None') -> tuple:
        """把按范围读的ASC文件的首帧、末帧时间并进观测范围。
        参数: first为读到的帧里最早的分析时间，没有帧时为None；last为读到的帧里最晚的分析时间，没有帧时为None。
        返回: (最早, 最晚)。异常: 扫描器取末帧时间时的异常。没有按范围读时原样返回。
        开了筛选时，first、last只来自写出的帧；这里再并进各文件筛选前的首末时间，观测范围与不筛选、与逐帧导出相同。"""
        for source in self._sources:
            if source.raw_first is not None:
                first = source.raw_first if first is None else min(first, source.raw_first)
                last = source.raw_last if last is None else max(last, source.raw_last)
        if self._ranges is not None:
            for source in self._sources:
                scanner = source.scanner
                if type(scanner) is ASCFileScanner and not scanner.empty:
                    tail = scanner.tail_key()
                    first = scanner.first_key if first is None else min(first, scanner.first_key)
                    last = tail if last is None else max(last, tail)
        return first, last

    def run(self):
        """读全部文件并写出所有范围（原样导出读一趟，重采样读两趟）。参数: 无。返回: DirectResult列表，次序与构造时的ranges相同。
        异常: DirectExportUnsupported为内容或预算不在直接导出范围内；ValueError为写出时间规则不满足（文字与原有导出相同），
            或重采样的两趟读取之间来源文件发生了变化；CANTextError为来源时间回退；I/O、磁盘配额与取消的异常原样传出。"""
        try:
            _reserve_owned_ram(self, _WORK_COST, '_work_cost')
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export') from error
        if self._workers > 1:
            self._pool = ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix='direct-export')
        self._start_processes()
        if self._resampling is not None:
            self._collect()
        self._open_sources(False)
        self._retire_files = self._split and self._resampling is None
        first = last = None
        groups = self._ordered() if self._merge == 'time_order' else self._sequential()
        for pieces, order, horizon in groups:
            if self._cancel is not None:
                self._cancel()
            # 观测范围：每个文件内时间不减，取每段首末即可；与判断范围用同一种时间，边界上的帧才不会漏看。
            edges = [piece[0].range_ns(piece[1].stamp_ns[[0, -1]]) for piece in pieces]
            low, high = min(int(edge[0]) for edge in edges), max(int(edge[1]) for edge in edges)
            first, last = low if first is None else min(first, low), high if last is None else max(last, high)
            self._deliver(pieces, order, low, high, horizon)
        self.observed = self._observed(first, last)
        if self._resampling is not None and {source.index: source.taken for source in self._sources} != self._file_frames:
            # 被点名的帧按“文件内第几帧”认：两趟读到的帧数不同，说明文件在导出期间被改写，结果不可信。
            raise ValueError('A source file changed during the export; the resampling export was abandoned')
        for target in self._targets:
            if not target.finished:
                self._finish(target)
        return [target.result for target in sorted(self._targets, key=attrgetter('position'))]

    def read_groups(self):
        """只读不写（CAN-TOOLS-02比对用）：读全部文件，按归并先后逐组交出帧，每批都带帧字段。

        参数: 无（构造时ranges须为空、spec.format为'csv'，这样每个文件的扫描器都给出帧字段）。
        返回: 生成器（调用时已打开各文件），每项为(片段列表, 组内先后或None, 之后的帧不早于的分析时间)；片段为(_Source, FrameBatch, 归并时间数组,
            片段第一帧在文件内的序号（从0起）)，与写出时的分组相同（file_merge、筛选、改通道与挪时间都照旧）。
        异常: TypeError为构造时给了导出范围；其余同run()。调用方用完（或出错）后须调用close()归还内存与线程。
        """
        if self._targets:
            raise TypeError('Reading frames for comparison takes no export ranges')
        try:
            _reserve_owned_ram(self, _WORK_COST, '_work_cost')
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough to read the frames') from error
        if self._workers > 1:
            self._pool = ThreadPoolExecutor(max_workers=self._workers, thread_name_prefix='frame-compare')
        self._start_processes()
        # 先打开各文件的扫描器（读文件头与第一帧），调用方在取第一组之前就能用file_clocks()。
        self._open_sources(False)
        return self._yield_groups()

    def _yield_groups(self):
        """read_groups的生成器部分。参数: 无。返回: 生成器（见read_groups）。异常: 同run()。"""
        groups = self._ordered() if self._merge == 'time_order' else self._sequential()
        for group in groups:
            # 每组之间给调用方的取消回调一个机会，中途停下时由调用方close()。
            if self._cancel is not None:
                self._cancel()
            yield group

    def file_clocks(self) -> list:
        """各文件“记录时钟减分析时间”的固定差与有没有日期（read_groups之后可用，CAN-TOOLS-02比对用）。

        参数: 无。返回: 与构造时的files一一对应的(差值纳秒, 有日期)列表；分析时间加差值就是文件里记录的时间
            （有日期时为不带时区的当地日期时间纳秒，没有日期时为经过的时间）。异常: 无。
        比对按记录时间比：ASC按相对时间读时分析时间从0起，BLF按文件里的时间戳读，两者要换到同一种时间才能比。
        """
        return [(source.scanner.out_base - source.scanner.key_base, source.scanner.anchor_ns is not None) for source in self._sources]

    def _start_processes(self):
        """需要时起一个给ASC文本做整批切分的进程池。参数: 无。返回: None，结果在_processes。异常: 无。
        条件: 允许的进程数大于1；有ASC文件且合计不小于PROCESS_MIN_BYTES；当前进程可以再起子进程。
        起不来（系统不允许、文件大小取不到）时不起，照常用线程。"""
        if self._process_count < 2 or multiprocessing.current_process().daemon:
            return
        try:
            total = sum(item.path.stat().st_size for item in self._files if type(item) is ASCSpec)
            if total and total >= PROCESS_MIN_BYTES:
                self._processes = ProcessPoolExecutor(max_workers=self._process_count, mp_context=multiprocessing.get_context('spawn'))
        except OSError:
            self._processes = None

    def _open_sources(self, collect: bool) -> None:
        """为一趟读取建立各文件的扫描器。参数: collect为True表示重采样的第一趟（每批都要带帧字段，不写出）。
        返回: None，结果放在_sources。异常: DirectExportUnsupported为文件不在直接导出范围内或内存预算不够。
        ASC文件的写法整批处理不认（ASCLayoutUnsupported）时改用按记录读的扫描器，它不按范围读、一律由帧字段生成行。"""
        self._close_sources()
        for index, item in enumerate(self._files):
            # 来源与目标同格式时只改时间（rows）；原始报文CSV与MF4来源一律由帧字段生成。
            # 写成CSV时也一律由帧字段生成。
            kind = frame_kind(item)
            rows = not collect and kind in ('asc', 'blf') and self._spec.format == kind
            # 开了筛选时同格式也要帧字段（取ID与通道算掩码）；照抄原行、原对象的写法不变。
            # 要改通道号或记下通道的文件同样要帧字段（CHANNEL-MERGE-01）。
            state = self._channels[index]
            # 按信号改写时同格式也要帧字段：按ID、通道与数据判断哪些帧要改、改成什么。
            columns = not rows or self._spec.frame_filter is not None or state is not None or self._edits is not None
            try:
                if kind == 'csv':
                    scanner = CSVFileScanner(item, self._budget, block_bytes=self._csv_block,
                                             check_cancel=self._cancel, pool=self._pool)
                elif kind == 'asc':
                    try:
                        if self._processes is not None:
                            scanner = ASCFileScanner(item, self._budget, want_columns=columns, block_bytes=self._asc_process_block,
                                                     check_cancel=self._cancel, pool=self._pool, processes=self._processes,
                                                     process_workers=self._process_count)
                        else:
                            scanner = ASCFileScanner(item, self._budget, want_columns=columns, block_bytes=self._asc_block,
                                                     check_cancel=self._cancel, pool=self._pool)
                    except ASCLayoutUnsupported:
                        scanner, rows = ASCRecordScanner(item, self._budget, check_cancel=self._cancel), False
                elif kind == 'blf':
                    scanner = BLFFileScanner(item, self._budget, want_columns=columns, chunk_bytes=self._blf_chunk,
                                             check_cancel=self._cancel, pool=self._pool)
                elif kind == 'mdf':
                    scanner = MDFFileScanner(item, self._budget, check_cancel=self._cancel, pool=self._pool)
                else:
                    raise unhandled_kind(kind, 'opening an input file for export')
            except BudgetExceededError as error:
                raise DirectExportUnsupported('The memory budget is not enough for direct export') from error
            self._sources.append(_Source(index, item, scanner, rows, self._ranges if type(scanner) is ASCFileScanner else None,
                                         self._spec.frame_filter, self._filter_seen, state, self._exact))
            self._by_index[index] = self._sources[-1]

    def _close_sources(self):
        """结束当前这一趟的读取。参数: 无。返回: None。异常: 扫描器收尾时的异常。"""
        for source in self._sources:
            source.close()
        self._sources, self._by_index = [], {}

    def _session_range(self, item: DirectRange) -> tuple:
        """按观测到的首末时间确定整会话导出实际覆盖的范围。参数: item为整会话的DirectRange。
        返回: (Interval或None, 是否包含终点)；来源没有帧或与配置的分析范围不相交时为(None, False)。异常: 无。
        范围为配置的分析范围与观测首末的交集；到最后观测时刻为止都写出时终点算在内。"""
        first, last = self.observed
        if first is None:
            return None, False
        start, end = (item.domain_start_ns, item.domain_end_ns) if item.domain_explicit else (first, last)
        start, end = max(start, first), min(end, last)
        if start > end:
            return None, False
        return Interval(start, end), not item.domain_explicit or last < item.domain_end_ns

    def _collect(self):
        """重采样的第一趟：读全部文件，收集被重建规则点名的帧，再为每个范围算出生成帧。

        参数: 无。返回: None；结果记在各范围的generated、_dropped与_file_frames，并确定observed。
        异常: CANTextError为被点名报文帧长不符（带文件与行号）、ValueError为规则与帧型的歧义、范围内的帧不符合重建要求
            或重建计算报错——文字都与逐帧路径相同（FIX-EXPORT-03）；DirectExportUnsupported为解码报错、内存预算不够、
            有帧被没有确定DBC定义的规则点名；扫描器与取消的异常原样传出。
        归并的先后与第二趟相同：被点名的帧按“文件内第几帧”记下，第二趟据此把它们丢掉；按归并先后编的号给同一时刻的帧排先后，
        也决定读取时的核对先报哪一处（逐帧路径按同样的先后读到这些帧）。各份范围按调用方给出的先后计算，与逐帧路径逐份导出的先后相同。
        清单里的输入帧数是各份导出范围内的原帧数，在第二趟写出时数（_write），与读了多少范围以外的帧无关。
        """
        resampling = self._resampling
        self._open_sources(True)
        matcher = RuleMatcher(resampling)
        matched = self._matched = MatchedFrames(self._budget)
        self._ordinals = {index: [] for index in range(len(self._files))}
        first = last = None
        sequence = 0
        groups = self._ordered() if self._merge == 'time_order' else self._sequential()
        for pieces, order, _ in groups:
            if self._cancel is not None:
                self._cancel()
            edges = [piece[0].scanner.analysis_ns(piece[1].stamp_ns[[0, -1]]) for piece in pieces]
            low, high = min(int(edge[0]) for edge in edges), max(int(edge[1]) for edge in edges)
            first, last = low if first is None else min(first, low), high if last is None else max(last, high)
            total = sum(len(piece[1]) for piece in pieces)
            rank = None
            if order is not None:
                # order把各片段首尾相接后的下标排成归并先后；反过来得到每一帧在这一组里排第几。
                rank = np.empty(total, dtype=np.int64)
                rank[order] = np.arange(total, dtype=np.int64)
            offset = 0
            found, events = [], []
            for source, batch, _, start in pieces:
                batch.columns = matcher.originals(batch.columns, batch.kind)
                result = matcher.match(batch.columns, batch.kind)
                if result.hit.size:
                    place = offset + result.hit
                    numbers = sequence + (place if rank is None else rank[place])
                    found.append((source, batch, start, result, numbers))
                    # 读取时的核对点：每种帧的第一帧（先交解码器的绑定核对，最后交DBC上下文observe），
                    # 以及本片段里第一个帧长不符的帧（之后的不会先报）。
                    firsts = np.flatnonzero(result.observe).tolist()
                    events.extend((int(numbers[position]), 0, len(found) - 1, position) for position in firsts)
                    bad = np.flatnonzero(result.length_bad)
                    if bad.size:
                        events.append((int(numbers[bad[0]]), 1, len(found) - 1, int(bad[0])))
                    events.extend((int(numbers[position]), 2, len(found) - 1, position) for position in firsts)
                offset += len(batch)
            # 按归并先后逐个核对；同一帧依逐帧路径的先后：解码器的绑定、解码器的帧长、DBC上下文的observe。
            # 解码器的错误在逐帧路径分文件读取时由工作进程包成“路径: 类型: 原文字”一层文字（见serial_time_order._wrapped），照样包。
            for _, step, number, position in sorted(events):
                source, batch, start, result, _ = found[number]
                row = int(result.hit[position])
                if step == 0:
                    try:
                        matcher.bind(batch.columns, row)
                    except ValueError as error:
                        if resampling.wrap_read_errors:
                            raise SourceReadError(f'{source.spec.path}: {type(error).__name__}: {error}') from error
                        raise
                elif step == 1:
                    error = matcher.length_error(batch.columns, row)
                    failure = CANTextError(source.spec.path, source.scanner.frame_line(batch, row, start + row), str(error))
                    if resampling.wrap_read_errors:
                        raise SourceReadError(f'{source.spec.path}: {type(failure).__name__}: {failure}') from error
                    raise failure from error
                else:
                    matcher.observe(batch.columns, row)
            if found:
                self._keep(matched, found, order is not None and len(found) > 1)
            sequence += total
        self.observed = self._observed(first, last)
        self._file_frames = {source.index: source.taken for source in self._sources}
        self._close_sources()
        self._dropped = {index: self._ordinals_of(index) for index in range(len(self._files))}
        matched.seal()
        engine = self._rebuild = DirectRebuild(resampling, matched, self._budget, check_cancel=self._cancel)
        for target in sorted(self._targets, key=attrgetter('position')):
            item = target.range
            if item.session:
                actual, include_end = self._session_range(item)
                interval = actual or Interval(item.domain_start_ns, item.domain_start_ns)
            else:
                interval, include_end = Interval(item.lower_ns, item.upper_ns), False
            target.generated = engine.run(interval, include_end)
            try:
                _reserve_owned_ram(self, target.generated.cost, '_generated_cost')
            except BudgetExceededError as error:
                raise DirectExportUnsupported('The memory budget is not enough for direct export: generated frames waiting to be written') from error
        # 生成帧已经各自成列，收集表与改写器不再需要。
        engine.close()
        self._rebuild = None
        matched.close()
        self._matched = None

    def _keep(self, matched: MatchedFrames, found: list, interleaved: bool) -> None:
        """把一组帧里被点名的帧交给收集表，并按文件记下它们的文件内序号。

        参数: matched为收集表；found为这一组里各片段的(_Source, FrameBatch, 片段第一帧在文件内的序号, MatchResult, 归并先后号)，
            按文件先后排列；interleaved为True表示各片段的帧按归并先后交错（按时间归并的一组里有两个以上的文件）。
        返回: None。异常: DirectExportUnsupported为内存预算不够。
        收集表要求按归并先后收下（FIX-EXPORT-03验收第1轮）：一组里各片段先接起来，交错时再按归并先后号排一次；
        这些都是一组之内的临时数组。文件内序号按文件分批存下，每帧预约_ORDINAL_COST字节。
        """
        legacy = self._resampling.legacy
        parts = []
        for source, batch, start, result, numbers in found:
            hit, scanner = result.hit, source.scanner
            try:
                _reserve_owned_ram(self, int(hit.size) * _ORDINAL_COST, '_dropped_cost')
            except BudgetExceededError as error:
                raise DirectExportUnsupported('The memory budget is not enough for direct export: in-file numbers of the named frames') from error
            self._ordinals[source.index].append(start + hit)
            matched.deltas[source.index] = scanner.rebuild_delta(legacy)
            parts.append((np.full(hit.size, source.index, dtype=np.int32), numbers, scanner.analysis_ns(batch.stamp_ns[hit]),
                          result.rule, result.hits, result.known, batch.columns.take(hit)))
        if len(parts) == 1:
            matched.add(*parts[0])
            return
        joined = [np.concatenate([part[position] for part in parts]) for position in range(6)]
        columns = FrameColumns.concatenate([part[6] for part in parts])
        if interleaved:
            order = np.argsort(joined[1], kind='stable')
            joined = [values[order] for values in joined]
            columns = columns.take(order)
        matched.add(*joined, columns)

    def _ordinals_of(self, index: int) -> np.ndarray:
        """把一个文件分批存下的文件内序号接成一列。参数: index为文件先后。返回: 升序int64数组。
        异常: DirectExportUnsupported为内存预算不够。接的时候各批与整列并存，这一份临时字节先预约、接好即还。"""
        parts, self._ordinals[index] = self._ordinals[index], []
        if not parts:
            return np.empty(0, dtype=np.int64)
        if len(parts) == 1:
            return parts[0]
        size = sum(int(part.size) for part in parts) * _ORDINAL_COST
        try:
            _reserve_owned_ram(self, size, '_dropped_cost')
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export: in-file numbers of the named frames') from error
        joined = np.concatenate(parts)
        del parts
        _release_owned_ram(self, size, '_dropped_cost')
        return joined

    def _ordered(self):
        """按（时间、文件先后、文件内先后）归并各文件，逐组交出可以确定先后的帧。

        参数: 无。返回: 生成器，每项为(各文件的片段列表, 组内先后或None, 之后的帧不早于的时间)；
            片段为(_Source, FrameBatch, 归并时间数组, 片段第一帧在文件内的序号)，按文件先后排列；
            组内先后是把各片段首尾相接后的下标排列，None表示首尾相接就是正确的先后。
        异常: 扫描器的异常。
        做法: 每个已开始读的文件拿着当前一批帧；尚未读到的帧不早于各文件当前批的最后一帧，也不早于还没开始读的文件的时间下界。
            取这些界限中最小的T：早于T的帧先后已定；恰等于T的帧，只有文件先后不晚于“界限等于T的最靠前的文件”的才已定。
        """
        pending = sorted((source for source in self._sources if not source.scanner.empty), key=attrgetter('lower', 'index'))
        active = []
        while pending or active:
            # 还没开始读的文件，时间下界不晚于眼下最早的一帧时就得开始读，否则它的帧可能排在前面。
            while pending:
                earliest = min((int(source.keys[source.used]) for source in active), default=None)
                if earliest is not None and pending[0].lower > earliest:
                    break
                source = pending.pop(0)
                if source.load():
                    active.append(source)
                    active.sort(key=attrgetter('index'))
                else:
                    source.close()
                    self._retired(source)
            if not active:
                continue
            bounds = [(int(source.keys[-1]), source.index) for source in active] + [(source.lower, source.index) for source in pending]
            limit = min(bound for bound, _ in bounds)
            holder = min(index for bound, index in bounds if bound == limit)
            pieces = []
            for source in active:
                stop = int(np.searchsorted(source.keys, limit, side='right' if source.index <= holder else 'left'))
                if stop > source.used:
                    part = slice(source.used, stop)
                    pieces.append((source, source.batch.take(part) if part != slice(0, len(source.batch)) else source.batch,
                                   source.keys[part], source.taken + part.start))
                    source.used = stop
            order = None
            # 后一个文件的第一帧早于前一个文件的最后一帧时才需要排序；时间相同按文件先后，首尾相接已经满足。
            if any(int(later[2][0]) < int(earlier[2][-1]) for earlier, later in zip(pieces, pieces[1:])):
                order = np.argsort(np.concatenate([piece[2] for piece in pieces]), kind='stable')
            yield pieces, order, limit
            for source in list(active):
                if source.used == len(source.batch) and not source.load():
                    source.close()
                    active.remove(source)
                    # 这个文件的帧都已交出并写完（上面的yield返回时调用方已处理完这一组）。
                    self._retired(source)

    def _sequential(self):
        """按文件先后逐个交出各批帧，核对后一个文件不早于前一个文件的结尾。

        参数: 无。返回: 生成器，项的形状与_ordered()相同（每组只有一个片段）。
        异常: CANTextError为交界处时间回退，说明文字与逐帧读取相同；扫描器的异常。
        """
        previous = anchor = None
        for source in self._sources:
            scanner = source.scanner
            if scanner.empty:
                continue
            opening = True
            while source.load():
                if anchor is None:
                    anchor = scanner.anchor_ns
                current = int(source.keys[0])
                if opening and previous is not None and current < previous:
                    # ASC与CSV的报错带第一帧的行号；按经过时间接续的无日期ASC另给逐文件偏移的建议。
                    kind = frame_kind(source.spec)
                    text = kind == 'asc'
                    raise CANTextError(source.spec.path, scanner.first_line if kind in ('asc', 'csv') else None, boundary_message(
                        Decimal(f'{previous}e-9'), Decimal(f'{current}e-9'),
                        relative=text and source.spec.time_reference == 'relative' and not source.spec.file_offset_ns,
                        name=source.spec.path.name, current_anchor=scanner.anchor_ns, first_anchor=anchor,
                        current_fraction=scanner.anchor_has_fraction))
                opening = False
                previous = int(source.keys[-1])
                yield [(source, source.batch, source.keys, source.taken)], None, previous
            if source.ranges is not None and previous is not None:
                # 按范围读时没有读到文件末尾：交界的核对仍按这个文件真正的最后一帧。
                previous = max(previous, scanner.tail_key())
            source.close()
            self._retired(source)

    def _name_pieces(self, target: _Target) -> None:
        """切成几份时（CAN-TOOLS-02），导出收尾前把各份的暂存名改成正式名字并登记。

        参数: target为范围的写出状态（各份都已收尾）。返回: None。异常: 改名、登记与磁盘错误；名字超长或含不允许的字符。
        正式名字的{piece}为份的序号，同一路切出10份及以上时补零到同样位数（共12份写01至12），按文件名排序就是时间先后。
        """
        counts = {}
        for lane, _ in target.parts:
            counts[lane] = counts.get(lane, 0) + 1
        for key in sorted(target.parts):
            part = target.parts[key]
            lane, number = key
            final = fill_name(target.names[lane if self._spec.split else 0], self._spec.format,
                              piece=str(number).zfill(len(str(counts[lane]))))
            (target.owner.temporary / part.name).rename(target.owner.temporary / final)
            part.name = final
            target.owner.register_external(final)

    def _retired(self, source: _Source) -> None:
        """一个源文件读完后，给各份导出里它对应的输出文件收尾，使同时开着的输出文件只与同时交叠的源文件数有关。

        参数: source为刚读完并关闭的文件。返回: None。异常: 收尾时的写文件、配额与摘要错误。
        只在分开写出的写出那一趟、且不重采样时起作用（见_retire_files）；已收尾的导出不再动。
        """
        if not self._retire_files:
            return
        # 切成几份但合成一路时，读完一个源文件不代表这一路的当前份写完了（后面的源文件还会接着写），不收尾。
        if self._pieces is not None and not self._spec.split:
            return
        for target in self._targets:
            for key, part in list(target.parts.items()):
                owner = key[0] if self._pieces is not None else key
                if owner == source.index and not part.closed and not target.finished:
                    self._close_part(target, part)

    def _deliver(self, pieces, order, low, high, horizon):
        """把一组帧交给时间上够得着的各个范围，并给已经走过终点的范围收尾。

        参数: pieces、order为一组帧（见_ordered）；low、high为这组帧的最早与最晚分析时间；horizon为之后的帧不早于的归并时间。
        返回: None。异常: 写出与收尾的异常。
        """
        analysis = None
        # 之后的帧的分析时间不早于passed；终点不晚于它的范围不会再有帧。
        passed = horizon - _TIME_SLACK_NS
        reach = max(high, passed)
        position = self._front
        while position < len(self._targets):
            target = self._targets[position]
            position += 1
            if target.lower is not None and target.lower > reach:
                break
            if target.finished:
                continue
            overlap = (target.lower is None or target.lower <= high) and (target.upper is None or target.upper > low)
            # 重采样：网格时刻早于horizon的生成帧，先后已经确定，即使这一组没有它范围内的原帧也要写出。
            waiting = target.generated
            due = waiting is not None and waiting.used < len(waiting) and int(waiting.time_ns[waiting.used]) < horizon
            if overlap or due:
                if overlap and analysis is None and (target.lower is not None or target.upper is not None):
                    analysis = [piece[0].range_ns(piece[1].stamp_ns) for piece in pieces]
                self._write(target, pieces if overlap else (), order if overlap else None, analysis, horizon)
            if not target.range.session and target.upper <= passed:
                self._finish(target)
        while self._front < len(self._targets) and self._targets[self._front].finished:
            self._front += 1

    def _write(self, target: _Target, pieces: 'Sequence[tuple]', order: 'np.ndarray | None', analysis: 'list | None',
               horizon: 'int | None' = None) -> None:
        """把一组帧里属于某个范围的那一段写进它的文件；重采样时同时丢掉被点名的原帧、插入已经确定先后的生成帧。

        参数: target为范围的写出状态；pieces、order为一组帧（pieces可为空，此时只写生成帧）；
            analysis为各片段的分析时间数组（范围两侧都不限时可为None）；horizon为之后的帧不早于的归并时间，
            网格时刻早于它的生成帧在这次写出，None表示把剩下的生成帧全部写出（范围收尾时）。
        返回: None。异常: ValueError为写出时间规则不满足；DirectExportUnsupported为有帧不能整批写出；I/O与配额错误。
        生成帧的位置：排在归并时间不晚于它的网格时刻的原帧之后；它的写出时刻是网格时刻换到所依据原帧所在文件的记录时钟。
        """
        generated = target.generated
        # chosen的每项为(所属文件, 一段帧, 是否只改时间)；marks记下各段在“各片段首尾相接”里的位置与留下的帧。
        # 只改时间要有原行的字节：ASC读到中途改为按记录读后交出的批没有，由帧字段生成行。
        chosen, marks, kept_keys, offset = [], [], [], 0
        for number, (source, batch, keys, start) in enumerate(pieces):
            size = len(batch)
            begin = 0 if target.lower is None else int(np.searchsorted(analysis[number], target.lower, side='left'))
            end = size if target.upper is None else int(np.searchsorted(analysis[number], target.upper, side='left'))
            keep = None
            if generated is not None and end > begin:
                target.seen += end - begin
                # 被点名的帧按文件内序号认；范围内的这些原帧不写出。
                gone = self._dropped[source.index]
                low, high = np.searchsorted(gone, (start + begin, start + end), side='left')
                if high > low:
                    keep = np.ones(end - begin, dtype=bool)
                    keep[gone[low:high] - (start + begin)] = False
            if end > begin and (keep is None or bool(keep.any())):
                same = source.rows and batch.buffer is not None
                if keep is None:
                    chosen.append((source, batch if (begin, end) == (0, size) else batch.take(slice(begin, end)), same))
                    kept_keys.append(keys[begin:end])
                else:
                    picked = begin + np.flatnonzero(keep)
                    chosen.append((source, batch.take(picked), same))
                    kept_keys.append(keys[picked])
                marks.append((offset + begin, offset + end, keep))
            offset += size
        # 组内先后：只留下选中的帧，下标换成“选中各段首尾相接”后的位置；没有交错时不必搬动。
        merged = None
        if order is not None and len(chosen) > 1:
            mask = np.zeros(offset, dtype=bool)
            for begin, end, keep in marks:
                mask[begin:end] = True if keep is None else keep
            merged = (np.cumsum(mask) - 1)[order[mask[order]]]
            if bool((merged[1:] > merged[:-1]).all()):
                merged = None
        if generated is not None and generated.used < len(generated):
            stop = len(generated) if horizon is None else int(np.searchsorted(generated.time_ns, horizon, side='left'))
            if stop > generated.used:
                times, files = generated.time_ns[generated.used:stop], generated.file[generated.used:stop]
                count = sum(len(batch) for _, batch, _ in chosen)
                if count:
                    # 原帧按归并时间不减；生成帧排在归并时间不晚于它的原帧之后（同一时刻原帧在前）。
                    joined = kept_keys[0] if len(kept_keys) == 1 else np.concatenate(kept_keys)
                    place = np.searchsorted(joined if merged is None else joined[merged], times, side='right')
                else:
                    place = np.zeros(times.size, dtype=np.int64)
                index = np.empty(times.size, dtype=np.int64)
                running = count
                for file in np.unique(files).tolist():
                    # 生成帧沿用所依据原帧所在文件的时间常数：网格时刻减去分析时间基准，就是它在那个文件里的“文件内时间”。
                    where = np.flatnonzero(files == file)
                    source = self._by_index[file]
                    chosen.append((source, FrameBatch(times[where] - source.scanner.key_base, generated.kind[generated.used + where],
                                                      columns=generated.columns.take(generated.used + where)), False))
                    index[where] = running + np.arange(where.size, dtype=np.int64)
                    running += int(where.size)
                merged = np.insert(np.arange(count, dtype=np.int64) if merged is None else merged, place, index)
                if bool((merged[1:] > merged[:-1]).all()):
                    merged = None
                generated.used = stop
                target.made += int(times.size)
        if not chosen:
            return
        sizes = [len(batch) for _, batch, _ in chosen]
        leading = 0 if merged is None else int(np.searchsorted(np.cumsum(sizes), int(merged[0]), side='right'))
        clock, fresh = target.clock, target.count == 0
        if fresh:
            clock.start(chosen[leading][0].scanner.anchor_ns)
        values = [clock.values(batch.stamp_ns + source.scanner.out_base, source.scanner.anchor_ns) for source, batch, _ in chosen]
        joined = values[0] if len(values) == 1 else np.concatenate(values)
        ordered = joined if merged is None else joined[merged]
        opening = int(ordered[0])
        # 日期行在改写之前定下：取值表里的秒数从它算起（CAN-TOOLS-04/A1），与解码导出的seconds同一个起点。
        if fresh:
            clock.date_line(chosen[leading][0].scanner.anchor_ns, opening)
        numbers = None
        if self._edits is not None:
            # 按信号改写（CAN-TOOLS-03/C1）：写出之前对这一组帧套用改写；同格式时在原行、原对象的副本里换数据字节，
            # 之后改时间、改通道、写出的各条路径都不变。按分析时间判断落没落在改写的时间范围里，按写出时刻记首末改写的时间。
            # 校正计数器与校验码（C3）要按写出先后、按输出文件接续：给出组内先后与每帧所属的输出文件；切成几份时份的序号在这里先算好，
            # 写出时沿用（_write_pieces不再重算）。
            files = None
            if self._edits.protecting and self._split:
                files, numbers = self._edit_files(target, chosen, merged, kept_keys)
            # 写出时刻与文件记录的时间之差在一份导出里固定：换算一个0得到它，取值表从时间段的开始算起时用（CAN-TOOLS-04/A3）。
            shift = int(clock.values(np.zeros(1, dtype=np.int64), clock.first_anchor)[0])
            edited = self._edits.apply_group([batch for _, batch, _ in chosen],
                                             [source.range_ns(batch.stamp_ns) for source, batch, _ in chosen], values,
                                             [self._spec.format if same_format else None for _, _, same_format in chosen],
                                             merged, files, target.protection, clock.date_line_ns, shift)
            chosen = [(source, batch, same_format) for (source, _, same_format), batch in zip(chosen, edited)]
        # 写出文件的时间必须不减；逐文件偏移或日期不一致造成倒退时拒绝，不在写出时重排。
        backward = 'Output time goes backwards: check the per-file offset, start or file dates. Export does not reorder the original records'
        if target.last_output is not None and opening < target.last_output:
            raise ValueError(backward)
        asc, csv, blf, mf4 = _output_kind(self._spec.format)
        # ASC的行时间从日期行算起；CSV直接写当天的时刻；BLF与MF4的时间从文件头的开始时刻算起。
        base = (clock.date_line_ns or 0) if asc else 0 if csv else target.start_ns
        if asc and opening - base < 0:
            raise ValueError('Output time is earlier than the ASC date line; check output_offset')
        if (blf or mf4) and fresh:
            if mf4 and opening < 10**6:
                raise ValueError('MF4 cannot store dates before 1970')
            if blf and opening < _BLF_EARLIEST_NS:
                raise ValueError('The BLF writer does not support dates before 1990, and the date is not replaced with a fixed reference date')
            base = opening - opening % 10**6  # 文件头开始时刻取整到毫秒（BLF只能存到毫秒），各帧的时间从它算起。
        if ordered.size > 1 and bool((ordered[1:] < ordered[:-1]).any()):
            raise ValueError(backward)
        if self._split:
            # 分开写出：写出依据与上面的核对与合成一个文件时完全相同（按归并先后的整组时间不减），
            # 只是各段不交错成一个流，而是写进各自源文件的输出文件（EXPORT-SPLIT-01）。
            if fresh:
                self._open(target)
                target.start_ns = None if asc or csv else base
            if self._pieces is not None:
                # 切成几份：按每帧所属的份写进各自的文件（分析时间用来按时长切）；校正时份的序号已经算好。
                self._write_pieces(target, chosen, values, merged, base, kept_keys, numbers)
            else:
                self._write_split(target, chosen, values, merged, base)
            target.count += int(ordered.size)
            target.first_output = int(ordered[0]) if target.first_output is None else target.first_output
            target.last_output = int(ordered[-1])
            return
        parts, lengths = [], []
        if csv or mf4:
            # 先把各段的帧字段按组内先后排好，再整批写：CSV的序号按写出的先后连续编号，MF4按列存放。
            columns = FrameColumns.concatenate([batch.columns for _, batch, _ in chosen])
            kinds = np.concatenate([batch.kind for _, batch, _ in chosen])
            if merged is not None:
                columns, kinds = columns.take(merged), kinds[merged]
            parts, sizes, merged, chosen = [self._build_whole(columns, kinds, ordered, target.count, base)], [int(ordered.size)], None, []
        for (source, batch, same_format), value in zip(chosen, values):
            stamp = value - base
            # 给这个文件改了通道号时，照抄原行、原对象也要把通道换成新值（CHANNEL-MERGE-01）。
            moved = (row_channels(batch.kind, batch.columns) if same_format and source.channel_state is not None
                     and source.channel_state.mapping is not None else None)
            if asc and same_format:
                rows, _, length = rewrite_asc_lines(batch.buffer, batch.start, batch.length, batch.field, stamp, moved)
            elif asc:
                rows, length, limited = self._build_lines(batch, stamp)
                target.limited += limited
            elif same_format:
                rows, length = rewrite_blf_objects(batch.buffer, batch.start, batch.length, stamp, moved)
            else:
                rows, length, limited = build_blf_objects(batch.columns, batch.kind, stamp)
                target.limited += limited
            parts.append(rows)
            lengths.append(length)
        if merged is not None:
            # 两个文件的帧交错：把各段生成的字节接起来，再按组内先后搬成一段。
            length = np.concatenate(lengths)
            parts = [gather_rows(np.concatenate(parts), (np.cumsum(length) - length)[merged], length[merged])]
        if fresh:
            self._open(target)
            target.start_ns = None if asc or csv else base
            if asc:
                self._append(target, _asc_head(clock.date_line_ns))
            elif csv:
                self._append(target, CSV_HEAD)
            else:
                target.writer = self._new_writer(target.stream)
        for rows, size in zip(parts, sizes if merged is None else [int(ordered.size)]):
            if asc or csv:
                self._append(target, rows)
            else:
                target.writer.write(rows, size)
        target.count += int(ordered.size)
        # 写出时刻按归并先后不减：首帧记第一次写出的那一组的第一个，末帧随每组更新。
        target.first_output = int(ordered[0]) if target.first_output is None else target.first_output
        target.last_output = int(ordered[-1])

    def _build_rows(self, target: _Target, chosen: list, values: list, base: int) -> list:
        """按段生成要写出的行或对象（切成几份时用；CSV要按文件编序号、MF4按列写，这里不生成）。

        参数: target为范围的写出状态；chosen为各段(所属文件, 一段帧, 是否只改时间)；values为各段的写出时刻；
            base为行时间或对象时间的起点（ASC为日期行，BLF为文件头开始时刻，CSV为0）。
        返回: 与chosen一一对应的(源文件先后, 字节数组或None, 每帧字节长度或None)列表；CSV与MF4时后两项为None。
        异常: 生成行或对象的异常。生成方式与_write_split相同。
        """
        spec = self._spec
        asc, csv, _, mf4 = _output_kind(spec.format)
        built = []
        for (source, batch, same_format), value in zip(chosen, values):
            if csv or mf4:
                built.append((source.index, None, None))
                continue
            stamp = value - base
            # 给这个文件改了通道号时，照抄原行、原对象也要把通道换成新值（CHANNEL-MERGE-01）。
            moved = (row_channels(batch.kind, batch.columns) if same_format and source.channel_state is not None
                     and source.channel_state.mapping is not None else None)
            if asc and same_format:
                rows, _, length = rewrite_asc_lines(batch.buffer, batch.start, batch.length, batch.field, stamp, moved)
            elif asc:
                rows, length, limited = self._build_lines(batch, stamp)
                target.limited += limited
            elif same_format:
                rows, length = rewrite_blf_objects(batch.buffer, batch.start, batch.length, stamp, moved)
            else:
                rows, length, limited = build_blf_objects(batch.columns, batch.kind, stamp)
                target.limited += limited
            built.append((source.index, rows, length))
        return built

    def _edit_files(self, target: _Target, chosen: list, merged: 'np.ndarray | None', keys: list) -> tuple:
        """分开写出或切成几份时，每帧写进哪个输出文件（校正计数器要按输出文件接续，CAN-TOOLS-03/C3）。

        参数: target (_Target): 范围的写出状态；chosen (list): 各段(所属文件, 一段帧, 是否只改时间)；
            merged (np.ndarray | None): 各段首尾相接后的归并先后（None表示首尾相接就是先后）；keys (list): 各段的分析时间（按时长切时用）。
        返回: (files, numbers)：files为首尾相接后每帧所属输出文件的编号（int64）；numbers在切成几份时为{这一路: 这一路的帧按写出先后的份序号}，
            交给_write_pieces沿用，不切时为None。
        异常: ValueError为按时长切时时间倒退（PieceStream.assign）。
        编号: 按源文件分开、不切时为源文件先后；切成几份时为“这一路×2^32＋份的序号”（这一路是源文件先后，合成一路时为0）。
        """
        sizes = [len(batch) for _, batch, _ in chosen]
        owners = np.repeat(np.array([source.index if self._spec.split else 0 for source, _, _ in chosen], dtype=np.int64), sizes)
        if self._pieces is None:
            return owners, None
        total = int(sum(sizes))
        stamps = keys[0] if len(keys) == 1 else np.concatenate(keys)
        order = np.arange(total, dtype=np.int64) if merged is None else merged
        sequence = owners[order]
        files = np.empty(total, dtype=np.int64)
        numbers = {}
        lanes, first = np.unique(sequence, return_index=True)
        # 与_write_pieces相同：各路按第一次出现的先后，这一路的帧按写出先后交给它的PieceStream编份的序号（只编一次）。
        for lane in lanes[np.argsort(first)].tolist():
            pick = order[sequence == lane]
            numbers[lane] = self._piece_stream(target, lane).assign(stamps[pick])
            files[pick] = lane * (1 << 32) + numbers[lane]
        return files, numbers

    def _piece_stream(self, target: _Target, lane: int) -> 'PieceStream':
        """取得某一路的切分状态；第一次用到时建立。参数: target (_Target): 范围的写出状态；lane (int): 这一路（源文件先后或0）。
        返回: PieceStream。异常: 无。"""
        stream = target.streams.get(lane)
        if stream is None:
            # 按时长切的起点：截取段有起点时用它，否则取这一路的第一帧（INT64最小值表示截取段一端不限）。
            origin = target.lower if target.lower is not None and target.lower > -(2**63) else None
            stream = target.streams[lane] = PieceStream(self._pieces, origin)
        return stream

    def _write_pieces(self, target: _Target, chosen: list, values: list, merged: 'np.ndarray | None', base: int,
                      keys: list, numbers: 'dict | None' = None) -> None:
        """切成几份时（CAN-TOOLS-02），把一组里选中的各段帧按所属的份写进各自的文件。

        参数: target为范围的写出状态；chosen为各段(所属文件, 一段帧, 是否只改时间)；values为各段的写出时刻（int64纳秒数组，与chosen一一对应）；
            merged为“各段首尾相接”后的归并先后（None表示首尾相接就是先后）；base为行时间或对象时间的起点（ASC为日期行，BLF为文件头开始时刻，CSV为0）；
            keys为与chosen一一对应的各段分析时间（int64数组，按时长切时用）；
            numbers (dict | None)为校正计数器时_edit_files已算好的各路份序号（这里沿用，不再推进切分状态）；None时在这里算。
        返回: None。异常: 生成行或对象的异常；时间倒退；写文件与磁盘配额错误。
        做法: 各段生成的行或对象接成一串，按归并先后取出每一路（源文件或合成的一路）的帧；这一路的PieceStream给每帧算出
            份的序号，同一序号的帧照原先后写进同一个文件，新的一份开始时前一份收尾。行与对象的生成与不切时相同。
        """
        whole = self._spec.format in ('csv', 'mf4')  # 由帧字段整批写，不先生成各帧的字节。
        built = self._build_rows(target, chosen, values, base)
        sizes = [len(batch) for _, batch, _ in chosen]
        total = sum(sizes)
        # 每帧属于哪一路：按源文件分开时是源文件先后，合成一路时都是0。
        owners = np.repeat(np.array([item[0] if self._spec.split else 0 for item in built], dtype=np.int64), sizes)
        joined = values[0] if len(values) == 1 else np.concatenate(values)
        stamps = keys[0] if len(keys) == 1 else np.concatenate(keys)
        order = np.arange(total, dtype=np.int64) if merged is None else merged
        if whole:
            columns = FrameColumns.concatenate([batch.columns for _, batch, _ in chosen])
            kinds = np.concatenate([batch.kind for _, batch, _ in chosen])
        else:
            data = built[0][1] if len(built) == 1 else np.concatenate([item[1] for item in built])
            length = built[0][2] if len(built) == 1 else np.concatenate([item[2] for item in built])
            starts = np.cumsum(length) - length
        sequence = owners[order]
        # 各路按它在这一组里第一次出现的先后处理；路与路之间的先后不影响结果，只让写出次序确定。
        lanes, first = np.unique(sequence, return_index=True)
        for lane in lanes[np.argsort(first)].tolist():
            pick = order[sequence == lane]
            assigned = numbers[lane] if numbers is not None else self._piece_stream(target, lane).assign(stamps[pick])
            # 同一序号的帧在pick里连成一段（序号不减），逐段写进各自的文件。
            cuts = np.flatnonzero(assigned[1:] != assigned[:-1]) + 1
            for chunk, chunk_numbers in zip(np.split(pick, cuts), np.split(assigned, cuts)):
                part = self._piece_part(target, lane, int(chunk_numbers[0]))
                count = int(chunk.size)
                if whole:
                    rows = self._build_whole(columns.take(chunk), kinds[chunk], joined[chunk], part.count, base)
                elif merged is None and int(chunk[-1]) - int(chunk[0]) + 1 == count:
                    # 帧在原串里连着：直接取这段字节，不必逐行搬动。
                    rows = data[int(starts[chunk[0]]):int(starts[chunk[-1]] + length[chunk[-1]])]
                else:
                    rows = gather_rows(data, starts[chunk], length[chunk])
                self._put(part, rows, count)
                part.count += count
                part.first_output = int(joined[chunk[0]]) if part.first_output is None else part.first_output
                part.last_output = int(joined[chunk[-1]])

    def _piece_part(self, target: _Target, lane: int, number: int) -> _Part:
        """取得某一路第number份的输出文件；第一次用到时创建，并给这一路之前的份收尾。

        参数: target为范围的写出状态（暂存目录已建立）；lane为这一路（源文件先后或0）；number为份的序号（从1起）。
        返回: _Part。异常: RuntimeError为这一份已经收尾；建文件、写文件与磁盘配额错误。
        暂存时的文件名把{piece}填成9位序号，导出收尾时（_finish）再按这一路的份数改成补零到同样位数的正式名字。
        """
        key = (lane, number)
        part = target.parts.get(key)
        if part is not None:
            if part.closed:
                raise RuntimeError('This piece is already finished and cannot be written to')
            return part
        # 序号只增不减：新的一份开始，这一路还开着的前几份不会再有帧，先收尾。
        for other, earlier in list(target.parts.items()):
            if other[0] == lane and not earlier.closed:
                self._close_part(target, earlier)
        template = target.names[lane if self._spec.split else 0]
        return self._part(target, key, fill_name(template, self._spec.format, piece=f'{number:09d}'))

    def _write_split(self, target: _Target, chosen: list, values: list, merged: 'np.ndarray | None', base: int) -> None:
        """分开写出时，把一组里选中的各段帧写进各自源文件的输出文件（EXPORT-SPLIT-01）。

        参数: target为范围的写出状态；chosen为各段(所属文件, 一段帧, 是否只改时间)，与_write里的相同；
            values为各段的写出时刻（int64纳秒数组，与chosen一一对应）；merged为“各段首尾相接”后的归并先后（None表示首尾相接就是先后）；
            base为行时间或对象时间的起点（ASC为日期行，BLF为文件头开始时刻，CSV为0）。
        返回: None。异常: 生成行或对象的异常；写文件与磁盘配额错误。
        每个文件里的帧保持归并先后；行与对象的生成方式与合成一个文件时相同。CSV的行序号在每个文件里各自从头编。
        """
        whole = self._spec.format in ('csv', 'mf4')  # 由帧字段整批写，不先生成各帧的字节。
        # 先按段生成行或对象（CSV要按文件编序号、MF4按列写，留到分好文件再生成）；生成方式与切成几份时共用_build_rows。
        built = self._build_rows(target, chosen, values, base)
        if merged is None:
            # 首尾相接就是先后：同一个文件的各段在chosen里也按先后出现，逐段写进它的文件即可，不必搬动字节。
            for (index, rows, _), (_, batch, _), value in zip(built, chosen, values):
                part = self._part(target, index)
                if whole:
                    rows = self._build_whole(batch.columns, batch.kind, value, part.count, base)
                self._put(part, rows, len(batch))
                part.count += len(batch)
                part.first_output = int(value[0]) if part.first_output is None else part.first_output
                part.last_output = int(value[-1])
            return
        # 各段的帧按归并先后交错（交界处两个文件交叠，或重采样的生成帧插在原帧之间）：按所属文件挑出各自的帧，保持归并先后。
        sizes = [len(batch) for _, batch, _ in chosen]
        owners = np.repeat(np.array([item[0] for item in built], dtype=np.int64), sizes)
        joined = np.concatenate(values)
        if whole:
            columns = FrameColumns.concatenate([batch.columns for _, batch, _ in chosen])
            kinds = np.concatenate([batch.kind for _, batch, _ in chosen])
        else:
            data = np.concatenate([item[1] for item in built])
            length = np.concatenate([item[2] for item in built])
            starts = np.cumsum(length) - length
        sequence = owners[merged]
        # 各文件按它在这一组里第一次出现的先后处理；文件之间的先后不影响结果，只是让写出次序确定。
        files, first = np.unique(sequence, return_index=True)
        for index in files[np.argsort(first)].tolist():
            pick = merged[sequence == index]
            part = self._part(target, index)
            if whole:
                rows = self._build_whole(columns.take(pick), kinds[pick], joined[pick], part.count, base)
            else:
                rows = gather_rows(data, starts[pick], length[pick])
            self._put(part, rows, int(pick.size))
            part.count += int(pick.size)
            part.first_output = int(joined[pick[0]]) if part.first_output is None else part.first_output
            part.last_output = int(joined[pick[-1]])

    def _part(self, target: _Target, index: 'int | tuple', name: 'str | None' = None) -> _Part:
        """取得一份导出里某个源文件的输出文件；第一次用到时创建文件并写文件头。

        参数: target为范围的写出状态（暂存目录已建立）；index为源文件先后，切成几份时为(这一路, 份的序号)；
            name (str | None)为新建时用的文件名，省略时用这个源文件的输出名（切成几份时由_piece_part给出暂存名）。
        返回: _Part。
        异常: RuntimeError为这个文件的输出已经收尾（源文件读完后不应再有它的帧）；建文件、写文件与磁盘配额错误。
        ASC的文件头用这份导出共同的日期行；BLF的对象时间从这份导出共同的文件头开始时刻算起，在收尾时回填。
        """
        part = target.parts.get(index)
        if part is not None:
            if part.closed:
                raise RuntimeError('The output for this source file is already finished and cannot be written to')
            return part
        part = target.parts[index] = _Part(target.names[index] if name is None else name)
        part.stream = (target.owner.temporary / part.name).open('xb')
        if self._spec.format == 'asc':
            self._append_part(part, _asc_head(target.clock.date_line_ns))
        elif self._spec.format == 'csv':
            self._append_part(part, CSV_HEAD)
        elif self._spec.format in ('blf', 'mf4'):
            part.writer = self._new_writer(part.stream)
        else:
            raise unhandled_kind(self._spec.format, 'starting an output file')
        return part

    def _new_writer(self, stream: object) -> 'BLFContainerWriter | MF4FrameWriter':
        """为一个BLF或MF4输出文件建立写入器。参数: stream为可定位的二进制输出流。返回: 写入器。异常: 写文件或磁盘配额错误。"""
        if self._spec.format == 'mf4':
            return MF4FrameWriter(stream, self._budget, pool=self._pool, zone=self.start_zone())
        return BLFContainerWriter(stream, self._budget, pool=self._pool)

    def start_zone(self) -> 'tuple | None':
        """MF4文件头里开始时刻的时差：配置写了时区用配置的；没写而来源全是MF4、文件头又都写得一样时照抄；其余只注明是当地时刻。

        参数: 无。返回: 见MF4Output.finish的zone。异常: 无。日期由capture_date给出时来源的时差不适用。
        """
        for minutes in (self._spec.timezone_offset_minutes, self._spec.source_timezone_offset_minutes):
            if minutes is not None:
                return (minutes,)
        zones = {getattr(source.scanner, 'zone', None) for source in self._sources}
        return next(iter(zones)) if len(zones) == 1 and self._spec.capture_date is None else None

    def _put(self, part: _Part, rows: object, count: int) -> None:
        """把一段已生成的行、对象或帧字段写进一个输出文件。参数: part为输出文件；rows为字节（uint8数组或bytes），MF4时见_build_whole；count为其中的帧数。
        返回: None。异常: 写文件与磁盘配额错误。BLF、MF4交给写入器，ASC、CSV直接追加。"""
        if part.writer is not None:
            part.writer.write(rows, count)
        else:
            self._append_part(part, rows)

    def _append_part(self, part: _Part, data: 'np.ndarray | bytes') -> None:
        """往一个输出文件追加字节。参数: part为输出文件；data为bytes或uint8数组。返回: None。
        异常: 磁盘配额或写文件错误。先登记磁盘用量再写。"""
        view = memoryview(data)
        self._budget.reserve_spool(view.nbytes)
        part.stream.write(view)

    def _close_part(self, target: _Target, part: _Part) -> None:
        """给一个输出文件收尾：写文件尾、关闭文件并登记到这份导出。

        参数: target为范围的写出状态；part为它的一个输出文件（至少写过一帧）。返回: None。
        异常: 写文件、磁盘配额与回读摘要的错误。ASC以End TriggerBlock结束触发块（没有日期行时不写，与合成一个文件时相同）；
        BLF、MF4回填文件头：开始时刻为这份导出共同的开始时刻，结束时刻为本文件最后一帧。
        """
        if self._spec.format == 'asc':
            self._append_part(part, b'End TriggerBlock\r\n' if target.clock.date_line_ns is not None else b'')
        elif part.writer is not None:
            part.writer.finish(target.start_ns, part.last_output)
            part.writer = None
        _close_file_handle(part.stream)
        part.stream = None
        part.closed = True
        # 切成几份时暂存名还要在导出收尾时改成正式名字，到那时再登记（CAN-TOOLS-02）。
        if self._pieces is None:
            target.owner.register_external(part.name)

    def _build_whole(self, columns: FrameColumns, kinds: np.ndarray, values: np.ndarray, first: int, base: int) -> object:
        """由帧字段整批写的两种格式：CSV生成各行，MF4把帧字段原样交给写入器。

        参数: columns (FrameColumns): 帧字段；kinds (np.ndarray): 帧型；values (np.ndarray): 写出的时间；first (int): 第一行的序号；前四项细节见_build_csv；
            base (int): MF4文件头的开始时刻，各帧的时间从它算起。
        返回: CSV为uint8数组，MF4为(帧字段, 帧型, 距开始时刻的纳秒)。异常: 见_build_csv。
        """
        if self._spec.format == 'mf4':
            return columns, kinds, values - base
        return self._build_csv(columns, kinds, values, first)

    def _build_csv(self, columns: FrameColumns, kinds: np.ndarray, values: np.ndarray, first: int) -> np.ndarray:
        """把一批帧由字段写成CSV行；帧多且有线程池时切成几段同时做，结果按原先后接起来。

        参数: columns为FrameColumns；kinds为帧型数组；values为各帧的写出时刻（int64纳秒）；first为这批第一帧的序号。
        返回: uint8数组，各行首尾相接。异常: build_csv_lines的异常。
        """
        count = int(values.size)
        if self._pool is None or count < 2 * _BUILD_SLICE:
            return build_csv_lines(columns, kinds, values, first)[0]
        cuts = [slice(begin, begin + _BUILD_SLICE) for begin in range(0, count, _BUILD_SLICE)]
        done = self._pool.map(build_csv_lines, [columns.take(cut) for cut in cuts], [kinds[cut] for cut in cuts],
                              [values[cut] for cut in cuts], [first + cut.start for cut in cuts])
        return np.concatenate([item[0] for item in done])

    def _build_lines(self, batch, stamp):
        """把一批帧由字段写成ASC文本行；帧多且有线程池时切成几段同时做，结果按原先后接起来。

        参数: batch为带帧字段的FrameBatch；stamp为各行时间（int64纳秒，距日期行）。
        返回: 与build_asc_lines相同：(各行首尾相接的uint8数组, 各行字节数, 丢了字段的帧数)。异常: build_asc_lines的异常。
        """
        count = len(batch)
        if self._pool is None or count < 2 * _BUILD_SLICE:
            return build_asc_lines(batch.columns, batch.kind, stamp)
        cuts = [slice(begin, begin + _BUILD_SLICE) for begin in range(0, count, _BUILD_SLICE)]
        done = list(self._pool.map(build_asc_lines, [batch.columns.take(cut) for cut in cuts], [batch.kind[cut] for cut in cuts],
                                   [stamp[cut] for cut in cuts]))
        return (np.concatenate([item[0] for item in done]), np.concatenate([item[1] for item in done]),
                sum(item[2] for item in done))

    def _open(self, target):
        """为一份导出建立暂存目录并打开数据文件。参数: target为范围的写出状态。返回: None。异常: 目录已存在、I/O或预算错误。
        分开写出时只建暂存目录：各源文件的输出文件在第一次写到它时才建立（_part），目录里最多放源文件数加一个清单。"""
        if self._split:
            # 切成几份时份数事先不知道，不限文件数（CAN-TOOLS-02）；只按源文件分开时最多源文件数加一个清单。
            target.owner = ExportFiles(target.range.destination, self._budget, integrity=self._integrity, timestamped=False,
                                       max_files=10**6 if self._pieces is not None else len(self._files) + 1)
            return
        target.owner = ExportFiles(target.range.destination, self._budget, integrity=self._integrity, timestamped=False)
        target.stream = (target.owner.temporary / target.file_name).open('xb')

    def _append(self, target, data):
        """往一份导出的数据文件里追加字节。参数: target为范围的写出状态；data为bytes或uint8数组。返回: None。
        异常: 磁盘配额或写文件错误。先登记磁盘用量再写。"""
        view = memoryview(data)
        self._budget.reserve_spool(view.nbytes)
        target.stream.write(view)

    def _finish(self, target):
        """给一份导出收尾：写文件尾、关闭文件、写完成清单并把暂存目录安置到位。

        参数: target为范围的写出状态。返回: None，结果记在target.result。异常: I/O、配额或清单错误。
        """
        spec, clock, item = self._spec, target.clock, target.range
        generated = target.generated
        if generated is not None and generated.used < len(generated):
            # 范围内的原帧都已写完，剩下的生成帧排在最后。
            self._write(target, (), None, None)
        if target.owner is None:
            self._open(target)
        if self._split:
            # 分开写出：还开着的各输出文件依次收尾（按源文件先后）；一帧都没有时目录里只有清单，不写空文件。
            for index in sorted(target.parts):
                part = target.parts[index]
                if not part.closed:
                    self._close_part(target, part)
            if self._pieces is not None:
                self._name_pieces(target)
        else:
            if spec.format == 'asc':
                # ASC按规范以End TriggerBlock结束触发块；没有任何帧时只写不带日期的文件头。
                self._append(target, _asc_head(None) if target.count == 0 else b'End TriggerBlock\r\n' if clock.date_line_ns is not None else b'')
            elif spec.format == 'csv':
                # CSV没有文件尾；没有任何帧时只写表头。
                if target.count == 0:
                    self._append(target, CSV_HEAD)
            elif spec.format not in ('blf', 'mf4'):
                raise unhandled_kind(spec.format, 'finishing an output file')
            else:
                if target.writer is None:
                    target.writer = self._new_writer(target.stream)
                target.writer.finish(target.start_ns, target.last_output)
                target.writer = None
            _close_file_handle(target.stream)
            target.stream = None
            target.owner.register_external(target.file_name)
        if item.session:
            # 整会话：范围为配置的分析范围与观测到的首末时间的交集；到最后观测时刻为止都写出时终点算在内。
            actual, include_end = self._session_range(item)
            written = actual or Interval(item.domain_start_ns, item.domain_start_ns)
        else:
            actual = written = Interval(item.lower_ns, item.upper_ns)
            include_end = False
        reconstruction, skipped = None, 0
        if generated is not None:
            if target.made != len(generated):
                raise ValueError('Not all generated resampling frames were written')
            reconstruction = dict(generated.metadata, passthrough=target.count - target.made, input_frames=target.seen)
            skipped = generated.skipped
        metadata = {'frame_origin': 'can_frames', 'device_label': self._device, 'source': self._source, 'format': spec.format,
                    'range_ns': (written.start_ns, written.end_ns), 'output_offset_ns': spec.output_offset_ns,
                    'source_time_reference': spec.source_time_reference, 'capture_date': spec.capture_date,
                    'timezone_offset_minutes': spec.timezone_offset_minutes, 'date_origin_ns': spec.date_origin_ns(),
                    'source_timezone_offset_minutes': spec.source_timezone_offset_minutes,
                    'time_basis': clock.mode, 'date_line_ns': clock.date_line_ns, 'end_inclusive': include_end,
                    'frames': target.count, 'generated': target.made, 'passthrough': target.count - target.made,
                    'format_limited_frames': target.limited, 'skipped_grid_points': skipped, 'reconstruction': reconstruction,
                    'time_precision': {'asc': 'integer_ns_text', 'csv': 'microsecond_text'}.get(spec.format, 'integer_ns'),
                    'row_format': 'compact-v2', 'split': spec.split}
        # 写了筛选条件时记进清单（CAN-TOOLS-01）；没写时不加这一项，清单与原来相同。
        if spec.frame_filter is not None:
            metadata['filter'] = spec.frame_filter.to_record()
        if self._split:
            # 每个输出文件对应的源文件（只记文件名，完整路径在运行清单里）与帧数，按源文件先后。
            # 用元组：清单元数据的内存估算只认元组这种序列（写成JSON后仍是数组）。
            if self._pieces is None:
                metadata['source_files'] = tuple({'name': target.parts[index].name, 'input': self._files[index].path.name,
                                                  'frames': target.parts[index].count} for index in sorted(target.parts))
            else:
                # 切成几份：每个文件记份的序号；按源文件分开时另记源文件名，合成一路时input为None（来自全部源文件）。
                metadata['source_files'] = tuple({'name': target.parts[key].name, 'piece': key[1], 'frames': target.parts[key].count,
                                                  'input': self._files[key[0]].path.name if self._spec.split else None}
                                                 for key in sorted(target.parts))
                metadata['pieces'] = self._pieces.to_record()
        destination = target.owner.finish(metadata)
        target.identity = directory_identity(destination)
        # 各帧文件的首末写出时刻（只含写了帧的文件），供转换记录写成日期时间；清单不记，避免同一时间多一份写法。
        if self._split:
            spans = tuple((target.parts[index].name, target.parts[index].first_output, target.parts[index].last_output)
                          for index in sorted(target.parts))
        else:
            spans = ((target.file_name, target.first_output, target.last_output),) if target.count else ()
        target.result = DirectResult(item.label, tuple(target.owner.files), actual, target.count, spans)
        target.owner = None
        target.finished = True

    def close(self):
        """关闭扫描器、线程池与未完成的输出文件，归还内存；不删除已完成的导出。参数: 无。返回: None。
        异常: 关闭时的原异常，可再次调用。"""
        if self._closed:
            return
        self._close_sources()
        for slot in ('_rebuild', '_matched'):
            owner = getattr(self, slot)
            if owner is not None:
                owner.close()
                setattr(self, slot, None)
        if self._processes is not None:
            self._processes.shutdown(wait=True, cancel_futures=True)
            self._processes = None
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
        for target in self._targets:
            if target.stream is not None:
                _close_file_handle(target.stream)
                target.stream = None
            _drop_writer(target.writer)
            target.writer = None
            # 分开写出时还没收尾的输出文件只关闭不登记；它们在暂存目录里，随下面删除暂存目录一起删掉。
            for part in target.parts.values():
                if part.stream is not None:
                    _close_file_handle(part.stream)
                    part.stream = None
                _drop_writer(part.writer)
                part.writer = None
            if target.owner is not None:
                # 没有收尾的导出是半成品：关闭后连同暂存目录一起删掉。
                owner = target.owner
                owner._failed = True
                owner.close()
                remove_owned_directory(owner.temporary, owner._temporary_identity)
                target.owner = None
        for target in self._targets:
            target.generated = None
        self._dropped, self._ordinals = {}, {}
        _release_owned_ram(self, self._dropped_cost, '_dropped_cost')
        _release_owned_ram(self, self._generated_cost, '_generated_cost')
        _release_owned_ram(self, self._work_cost, '_work_cost')
        self._closed = True

    def abandon(self):
        """失败或改走原有路径时调用：关闭全部资源，并删掉本次已经完成的导出目录。参数: 无。返回: None。
        异常: 关闭或删除时的原异常。只删本次新建并登记了身份的目录。"""
        self.close()
        for target in self._targets:
            if target.finished and target.identity is not None:
                remove_owned_directory(target.range.destination, target.identity)
                target.identity = None


def export_frames_directly(files, file_merge, spec, ranges, budget, *, source, device_label, check_cancel=None,
                           resampling: 'DirectResampling | None' = None, **tuning):
    """直接导出一个来源的原始报文：一趟读取写出全部范围；给了重采样声明时读两趟，写出重采样后的报文。

    参数: files为ASCSpec、BLFSpec、MDFSpec或CANCSVSpec的序列（配置里的先后）；file_merge为'time_order'或'concatenate'；spec为FrameExportSpec；
        ranges为DirectRange的序列；budget为共享资源账本；source为来源名；device_label为设备标签；check_cancel为可选取消回调；
        resampling为报文重采样的声明（DirectResampling），None表示原样导出；
        tuning为进程数上限processes、筛选时记下ID与通道的filter_seen、逐文件改通道号并记下通道的channels（CHANNEL-MERGE-01）、
            按信号改写的edits（CAN-TOOLS-03/C1）、按精确时刻判断范围的exact_ranges（BUG-RANGE-001）
            （见DirectFrameExport）以及线程数与块大小（测试用）。
    返回: (DirectResult列表，次序与ranges相同；(全部帧的最早分析时间, 最晚分析时间)，没有帧时为(None, None))。
    异常: 同DirectFrameExport.run()。任何异常传出前，本次写出的目录与文件都已删除；清理本身失败时附在原异常的说明里。
    """
    engine = DirectFrameExport(files, file_merge, spec, ranges, budget, source=source, device_label=device_label,
                               check_cancel=check_cancel, resampling=resampling, **tuning)
    try:
        results = engine.run()
        engine.close()
    except BaseException as error:
        try:
            engine.abandon()
        except BaseException as cleanup:
            error.add_note('Failed to clean up the direct export: ' + type(cleanup).__name__)
        raise
    return results, engine.observed
