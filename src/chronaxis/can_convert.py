"""报文文件转换（FRAME-CONVERT-01）：`chronaxis can convert`命令与`convert_can_files`函数。

做什么: 读一组ASC、BLF或原始报文CSV文件，不分析、不解码，按需要截取时间段，写成ASC、BLF或报文CSV文件。
    默认每个源文件写一个输出文件（各文件共用一个日期行，时间接着往下走，在CANoe里一起加载不会叠在一起）；
    merge为True时合成一个文件。不需要DBC。
    转换配置里写了按信号改写（outputs.can_frames.edits，CAN-TOOLS-03，检查在can_convert_signals）时可以写dbc_by_channel；
    这一版还不能执行改写，写了时检查完就报错停下，什么文件也不写。解码后的值导出为CSV由chronaxis can decode（can_decode）运行，
    转换配置写了outputs.decoded_csv时报错并提示改用它。
    可按报文ID或通道只写出一部分（CAN-TOOLS-01：ids、exclude_ids、channels，规则见results.frame_filter）；
    筛选后一帧都没有时报错，并列出文件里实际有的ID与通道。
    可按时长或帧数把输出切成几份（CAN-TOOLS-02：piece_duration、piece_frames，规则见results.frame_pieces），
    文件名里的{piece}换成份的序号；各份共用这次输出的日期行或BLF文件头开始时刻，时间接着往下走。
    可给某个文件的报文改通道号、把某个文件的时间整体挪动（CHANNEL-MERGE-01：channel_map、time_shift，规则见can_convert_files），
    用于把同一事件分通道录制的几个文件合成一个文件；交叠的文件按通道写说明或警告。
输入: 文件、目录或通配符（展开规则与配置里的paths相同），或一个转换配置文件（.yaml/.yml/.json）。
输出: 报文文件直接写进output目录（不另建子文件夹），文件名由用户的name给出（必填，见results.frame_names）；
    另写一份给人看的文本转换记录`conversion_record_<时间后缀>.txt`（CAN-TOOLS-01改为文本），记下输入、各段、筛选条件、各输出文件对应的源文件、帧数与首末帧的日期时间；同样内容以字典放在ConvertResult.details。
    默认再写一份同一时间后缀的HTML报告（HTML-REPORT-01，report.convert_page），内容取自同一份字典；report为False时不写，也不加载报告的代码。
流程:
    1. 把命令行参数或转换配置文件整理成一份“只导出、不分析、没有DBC”的分析配置，交AnalysisPlan.from_dict核对
       （来源的时间、逐文件start与offset、导出的时间依据与日期等规则与分析配置完全相同）。
    2. 运行开始规则（file_merge的接法与move_to_follow的平移、ASC相对时间分卷按日期补偏移）与分析运行相同（sources.file_merge_auto）。
    3. 截取时间段换算成分析时间范围（can_convert_ranges），每段一个直接导出范围；全部段一趟读取写出。
    4. 先写进output里本次独占的暂存文件夹，全部写完后逐个移进output；移入时不覆盖已有文件，开始前也按全部可能的
       文件名检查过一遍，有同名文件时一个也不写。失败时只删除本次自己的暂存与已移入的文件。
依赖: 直接导出引擎（results.direct_frame_export），不退回逐帧导出：走不了直接导出时报错并说明原因。
约束: 不读写RefProjects；不覆盖、不删除用户已有文件；不保存原帧副本或逐帧旁表。
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import shutil

from .planning.checks import PlanValidationError
from .results.frame_names import FORMATS
from .sources.frame_kinds import CAN_SOURCES, LOG_SUFFIXES, frame_kind, path_kind

CONFIG_SUFFIXES = ('.yaml', '.yml', '.json')  # 只给一个这种后缀的参数时按转换配置文件读。
RECORD_PREFIX = 'conversion_record_'  # 转换记录文件名的前缀，后接本次时间后缀。
# 改写后计数器与校验码保持原值（校正在C3）：摘要与转换记录里的提醒。
EDIT_NOTE = 'counters and checksums of edited frames were kept as they were, so their checksums may no longer match'
CAN_TYPES = CAN_SOURCES  # 能转换的来源种类。
# 转换配置不接受的分析内容：写了就提示改用chronaxis run。
_ANALYSIS_KEYS = ('config_version', 'dataset', 'signals', 'signal_groups', 'calculations', 'rules', 'windows', 'intervals',
                  'message_calculations', 'presets', 'derived', 'overrides', 'imports', 'diagnostics')
# 转换配置outputs.can_frames可写的项（name必填）；scope、resampling、source等分析导出才有的项不接受。
_FRAME_KEYS = ('format', 'split', 'output_offset', 'source_time_reference', 'capture_date', 'timezone', 'filter', 'pieces')
# 切成几份（CAN-TOOLS-02）的两种写法：命令行参数名、配置pieces里的键与Python参数名一一对应。
_PIECE_OPTIONS = (('--piece-duration', 'duration'), ('--piece-frames', 'frames'))
_SOURCE_NAME = 'can'  # 命令行输入没有来源名，用这个名字（只出现在转换记录里）。
# 按ID与通道筛选（CAN-TOOLS-01）：命令行参数名、配置filter里的键与Python参数名一一对应。
_FILTER_OPTIONS = (('--id', 'ids'), ('--exclude-id', 'exclude_ids'), ('--channel', 'channels'))
_PLAN_PATHS = (('$.outputs.can_frames.filter.ids', '--id'), ('$.outputs.can_frames.filter.exclude_ids', '--exclude-id'),
               ('$.outputs.can_frames.filter.channels', '--channel'),
               ('$.outputs.can_frames.name', '--name'), ('$.outputs.can_frames.format', '--format'),
               ('$.outputs.can_frames.split', '--merge'), ('$.execution.process_count', '--process-count'),
               ('$.outputs.can_frames.edits', 'edits'), ('$.sources[0].dbc_by_channel', 'dbc_by_channel'),
               ('$.outputs.can_frames.fix_counter_checksum', 'fix_counter_checksum'), ('$.outputs.can_frames.protection', 'protection'),
               ('$.sources[0].file_merge', '--file-merge'),
               ('$.sources[0]', 'input files'))  # 命令行输入时，把配置字段位置换成参数名。


@dataclass(frozen=True)
class ConvertResult:
    """一次转换的结果。

    files为写进output的报文文件（绝对路径，按段、源文件先后）；record为转换记录文件的绝对路径；
    file_merge为文件在时间上的接法（strict_validation、merge_by_time或move_to_follow）；
    notes为说明与警告：ASC分卷对齐、move_to_follow平移（与run的file_merge_notes相同），以及交叠文件按通道的说明与没用上的改号（CHANNEL-MERGE-01）；
    details为转换记录的内容（字典，供程序读；时间为纳秒整数），文本转换记录由它排版而成；
    html_report为HTML报告的绝对路径，没有写报告时为None。
    """

    files: tuple[Path, ...]  # 写进结果目录的报文文件（绝对路径），按段、源文件先后；不含转换记录。
    record: Path  # 转换记录“conversion_record_<时间后缀>.txt”（给人看的文本）的绝对路径。
    file_merge: str  # 文件在时间上的接法：strict_validation、merge_by_time或move_to_follow（没写时为merge_by_time）。
    notes: tuple[str, ...]  # 说明与警告：ASC分卷对齐、没写file_merge时按先后读的原因、move_to_follow每个文件挪了多少、交叠文件按通道的说明、没用上的通道改号；没有可说明的事项时为空元组。
    details: dict  # 转换记录的内容（字典）：kind、created、device_label、inputs、files（源文件）、output、format、split、file_merge、file_merge_notes、ranges、可选filter、可选pieces（切法：duration_ns与duration，或frames）、可选channel_map（每项file与map）与time_shift（每项file与shift_ns），以及outputs（每个输出文件的file、range、sources、frames、first_ns、last_ns、date_line_ns、time_basis）；时间为纳秒整数，与文本记录里的日期时间是同一时刻。
    html_report: 'Path | None' = None  # HTML报告“conversion_report_<时间后缀>.html”的绝对路径，时间后缀与转换记录相同；没有写报告时为None。


@dataclass(frozen=True)
class _Request:
    """整理后的转换请求。

    config为交给AnalysisPlan的配置dict；base为相对路径的基准目录；output为结果目录（绝对路径）；
    name为用户的名字（未填占位符）；ranges为can_convert_ranges.RangeRequest元组（没有截取时为空）；
    from_file为是否来自转换配置文件；inputs为用户原样给的输入文字（写进转换记录）。
    """

    config: dict  # 交给AnalysisPlan.from_dict的只导出配置（没有信号、计算与DBC）。
    base: Path  # 配置里相对路径的基准目录：命令行时为当前目录，配置文件时为它所在的目录。
    output: Path  # 结果目录的绝对路径。
    name: str  # 用户给的输出文件名，占位符尚未填写。
    ranges: tuple  # can_convert_ranges.RangeRequest元组；没有截取时为空元组。
    from_file: bool  # True表示请求来自转换配置文件，报错位置写配置字段；False写命令行参数名。
    inputs: tuple[str, ...]  # 用户原样给的输入文字，写进转换记录。
    options: 'FileOptions | None' = None  # 逐文件的通道改号与时间挪动（CHANNEL-MERGE-01）；都没写时为None。
    pieces: 'PieceRule | None' = None  # 按时长或帧数切成几份的规则（CAN-TOOLS-02）；不切时为None。
    signals: 'SignalOptions | None' = None  # 解码导出与改写用的项（CAN-TOOLS-03，can_convert_signals）；命令行输入时为None。

    def where(self, item: str) -> str:
        """给出报错位置的写法：命令行时写参数名，配置文件时写字段位置。

        参数: item (str): 'name'、'ranges'、'inputs'或'output'。
        返回: 文字，例如'--name'或'$.outputs.can_frames.name'。异常: 无。
        """
        if item == 'output':
            return '--output'
        if self.from_file:
            return {'name': '$.outputs.can_frames.name', 'ranges': '$.ranges', 'inputs': '$.sources[0].paths'}[item]
        return {'name': '--name', 'ranges': '--range', 'inputs': 'input files'}[item]


def convert_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None' = None,
                      format: 'str | None' = None, merge: bool = False, file_merge: 'str | None' = None,
                      ranges: 'list[str | dict] | None' = None,
                      ids: 'list[str | int] | None' = None, exclude_ids: 'list[str | int] | None' = None,
                      channels: 'list[int | str] | None' = None,
                      channel_map: 'dict | list[str] | None' = None, time_shift: 'dict | list[str] | None' = None,
                      piece_duration: 'str | None' = None, piece_frames: 'int | str | None' = None,
                      dbc_by_channel: 'dict | None' = None, edits: 'list[dict] | None' = None,
                      fix_counter_checksum: 'bool | None' = None, protection: 'list[dict] | None' = None,
                      process_count: 'int | None' = None, check_cancel: 'Callable[[], None] | None' = None,
                      report: bool = True) -> ConvertResult:
    """把报文文件转换成ASC、BLF、MF4或报文CSV，可截取时间段、按报文ID或通道只写出一部分、按信号改写报文；不分析，只有改写时才要DBC。

    参数:
        inputs (str | Path | list): 输入文件、目录或通配符（可混写ASC、BLF与MF4，只给一个文件也可以）；
            或一个转换配置文件路径（.yaml/.yml/.json），用配置文件时name、format、merge、file_merge、ranges、ids、exclude_ids、channels、
            channel_map、time_shift、dbc_by_channel、edits、fix_counter_checksum、protection都写在配置里，这里不能再给。
        output (str | Path): 结果目录，不存在时新建；报文文件直接写在里面，不覆盖已有文件。
        name (str): 输出文件名（必填，不含扩展名，程序按格式加上）。多个源文件分开写出时必须含{source}（换成各源文件名），
            截多段时必须含{range}（换成段名）。
        format (str | None): 'asc'、'blf'、'mf4'或'csv'；省略时输入全是ASC就写ASC、全是BLF就写BLF、全是MF4就写MF4，混合时必须给。
        merge (bool): False（默认）每个在范围内有报文的源文件写一个文件；True合成一个文件。
        file_merge (str | None): 多个源文件在时间上怎么接（VOLUME-JOIN-01）：'merge_by_time'所有报文按时间先后排（省略时用它）；
            'strict_validation'按给出的先后一个接一个读，时间不改，后一个文件开头比前一个结尾早就报错；
            'move_to_follow'后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒。
        ranges (list | None): 截取的时间段。每项是与命令行--range相同写法的文字“[段名=]起点~终点”，
            或含name、start、end的字典；起点包含、终点不含，一端不限时省略或留空。时间写法跟文件里记录时间的方式一致：
            文件有日期写日期时间（如2026-07-03 04:02:30.5），只有时刻写时刻，数字时间戳写时间戳；ASC、BLF与MF4另可写
            报文自带的秒数“文件名@秒数”（只有一个输入文件时可省文件名）。没写am/pm按24小时制，写了按12小时制；
            比较的是文件里记录的日期时间。
        ids (list[str | int] | None): 只写出这些报文ID；每项是一个ID（'0x1E5'十六进制、'485'或485十进制）或一个范围
            '0x100-0x1FF'（两端都含）。标准帧与扩展帧数值相同时都算。错误帧没有ID，写了ids时不写出。省略表示不按ID选。
        exclude_ids (list[str | int] | None): 不写出这些报文ID，写法同ids；与ids同时给时先选后去。错误帧不受它影响。
        channels (list[int | str] | None): 只写出这些通道（从1起，按改号以后的通道）；省略表示不按通道选。
        channel_map (dict | list[str] | None): 给某个文件的报文改通道号（CHANNEL-MERGE-01）：{'B.blf': 2}把B.blf的报文全部改记为通道2
            （文件里只能有一个通道）；{'B.blf': {1: 3, 2: 4}}逐个通道改，没写的通道不变。新通道号为1至255。文件写文件名，
            同名时写路径，可带*、?通配符。也接受命令行写法的文字列表['B.blf=2', 'B.blf:1=3']。省略表示不改号。
        time_shift (dict | list[str] | None): 把某个文件的报文时间整体挪动（CHANNEL-MERGE-01）：{'B.blf': '-0.35s'}，单位s、ms、us或ns；
            分析时间与写出时间一起挪，做法与move_to_follow的平移相同。也接受['B.blf=-0.35s']。省略表示不挪动。
        piece_duration (str | None): 按时长切成几份（CAN-TOOLS-02）：每份最多这么长时间，写法如'600s'（单位s、ms、us或ns）。
            第一份从截取段的起点开始（没截取或起点不限时从这一路的第一帧开始），每份含起点、不含终点；
            某个时长里一帧都没有时不写空文件，序号不跳号。与piece_frames二选一；文件名必须含{piece}。省略表示不切。
        piece_frames (int | str | None): 按帧数切成几份：每份最多这么多帧（正整数），最后一份可以不满。与piece_duration二选一。
            merge为False（每个源文件一份）时每个源文件的输出各自切，截多段时每段各自切。省略表示不切。
        dbc_by_channel (dict | None): 各通道的DBC，例如{'1': 'car.dbc'}，只用于按信号改写（edits）；通道是改号以后的通道。省略表示没有DBC。
        edits (list[dict] | None): 按信号改写报文（CAN-TOOLS-03），写法与转换配置的outputs.can_frames.edits相同：每项写field
            （{'frame_id': ..., 'signal': ...}或{'channel': ..., 'frame_id': ..., 'bits': {...}}）与value、raw、points、wave之一，可写ranges只改这些时间段。
            field写bits时可另写choices（各码的文字，例如[[0, 'Idle'], [1, 'Charging']]，CAN-TOOLS-04），value与points里就能写这些文字。
            bits写byte与byte_count（2至64个字节）时，raw与points的值可以写成一串字节，例如'AA BB CC'，按帧里的先后原样写；超过8个字节的位置只能这样写。
            points是取值表（CAN-TOOLS-04），例如[[2, 350], [6, 420]]：每帧按写出时刻取值；另可写connect（'previous'、'linear'或'smooth'）、
            outside（'keep'或'hold'）、overflow（'error'或'clamp'）、origin（'file'或'range'，从每个ranges段的开始算起）、
            repeat（'forever'或遍数）与period（一遍的时长）。写table代替field时，值取自一个或几个CSV文件（版式与can decode写出的表相同），
            每个数值列各成一条改写；另可写columns（只取这些表头）与signals（按位定位的列的位置，也可写choices）。
            写wave代替points时，值由内置波形算出，例如{'type': 'sine', 'offset': 20, 'amplitude': 10, 'period': '2s'}，type还有'pulse'、'saw'、'exp'、'noise'。
            apply为'add'或'multiply'时，与帧里原来的值相加或相乘（省略为'set'，替换）；raw、文字与字节串只能替换。
            values为'raw'时，这条改写里的数都是原始码（省略为'physical'，物理值）；取值文件里表头末尾有raw的列
            （解码导出values='raw'时加上）总是原始码，不用写它；没有这个标记的原始码表（0.6.0导出的）写回时必须写。
            按列出的先后应用，同一个信号的后一条作用在前一条改完的值上；不打开fix_counter_checksum时计数器与校验码保持原值。省略表示不改写。
        fix_counter_checksum (bool | None): 改写后是否校正计数器与校验码（CAN-TOOLS-03/C3），与转换配置的outputs.can_frames.fix_counter_checksum
            相同：True时按protection校正，必须同时给edits与protection；False或省略时保持原值。只给它而没给edits时报错。
        protection (list[dict] | None): 带计数器、校验码的报文及算法，写法与转换配置的outputs.can_frames.protection相同：每项写frame_id、
            counter、checksum（DBC里的信号名）与algorithm（'sum_xor_ff'、'sum'、'xor'或'crc8'；crc8另写polynomial、init、xor_out，可写reflect），
            可写channel与bytes（[起, 止]，两端都含）。只在fix_counter_checksum为True时给；省略表示不校正。
        process_count (int | None): 读ASC时最多用几个进程；省略沿用配置（没有配置时为1）。
        check_cancel (callable | None): 可选的无参取消回调，读写中途调用，抛出异常即中止（已写的暂存全部删除）。
        report (bool): True（默认）时另写一份HTML报告conversion_report_<时间后缀>.html，给人在浏览器里看；False时不写。转换失败时不写报告。
    返回: ConvertResult（写出的文件、转换记录与HTML报告的路径、实际文件衔接方式与说明；改写时details里有各条改写的计数，校正时另有各报文的校正计数）。
    异常: PlanValidationError为参数或配置不对（名字、时间写法、范围、格式、ID或通道写法、文件不存在、结果目录已有同名文件等，
            写出前报出）；
        ValueError为某一段一帧都没有（列出文件记录的起止时刻）、筛选后一帧都没有（列出文件里实际有的ID与通道），
            来源内容不在直接导出支持的范围内，或改写在某一帧算出的值越界（overflow为error）；
        OSError为读写失败（写HTML报告失败时也一样）。任何异常传出前，本次的暂存与已移入的文件都已删除。
    """
    clock = None
    if report:
        # 报告的代码只在要写时才加载；从这里开始计时，命令行与Python调用都算在内。
        from .report.common import TaskClock
        clock = TaskClock()
    request = _request(inputs, output, name=name, format=format, merge=merge, file_merge=file_merge, ranges=ranges,
                       selection=dict(ids=ids, exclude_ids=exclude_ids, channels=channels), process_count=process_count,
                       channel_map=channel_map, time_shift=time_shift, pieces=dict(duration=piece_duration, frames=piece_frames),
                       dbc_by_channel=dbc_by_channel, edits=edits, correction=dict(fix_counter_checksum=fix_counter_checksum,
                                                                                    protection=protection))
    plan = _plan(request)
    from .sources.file_merge_auto import resolve_plan_file_merge
    from .execution.record_exports import direct_frame_source
    from .can_convert_files import apply_time_shifts
    # 时间挪动在定下文件接法之前做：之后的接法、交叠判断都用挪过的时间。
    try:
        plan = apply_time_shifts(plan, request.options.shifts) if request.options else plan
    except PlanValidationError as error:
        if request.from_file:
            raise
        issue = error.diagnostics[0]
        raise PlanValidationError('--time-shift', issue.message) from error
    # 转换结束后才按通道写交叠的说明（CHANNEL-MERGE-01）：运行开始时只记下交叠或挪动超过1秒的相邻文件。
    pairs = []
    try:
        plan = resolve_plan_file_merge(plan, pairs=pairs)
    except ValueError as error:
        # 接法用不了等：属于输入与配置问题，开始写之前报出。
        raise PlanValidationError(request.where('inputs'), str(error)) from error
    direct = direct_frame_source(plan)
    if direct is None:
        raise PlanValidationError(request.where('inputs'), 'Conversion only supports ASC, BLF and MF4 files, or input that is all raw frame CSV')
    from .can_convert_ranges import resolve_ranges
    segments = resolve_ranges(request.ranges, direct.files, plan.sources[0], request.where('ranges'))
    names = _names(request, direct.files, segments, plan.outputs.can_frames.spec)
    edit_set = None
    if request.signals is not None and request.signals.active:
        # 每条改写的ranges换成分析时间范围，写法与截取的段相同（起点包含、终点不含）。
        from .results.frame_edit import check_ranges_apart
        intervals, starts, known = [], [], {(): ()}
        for item in request.signals.edits:
            try:
                # 换算要读每个输入文件的第一帧；取值文件的几百列共用同一组时间段，只换算一次。
                if item.ranges not in known:
                    known[item.ranges] = resolve_ranges(item.ranges, direct.files, plan.sources[0], item.where + '.ranges')
                parts = known[item.ranges]
                intervals.append(tuple((part.lower_ns, part.upper_ns) for part in parts))
                starts.append(tuple(part.start_ns for part in parts))
                check_ranges_apart(item, intervals[-1])
            except PlanValidationError as error:
                raise _renamed(error) if not request.from_file else error
        edit_set = request.signals.edit_set(tuple(intervals), tuple(starts))
    return _write(request, plan, direct, segments, names, check_cancel, pairs, edit_set, clock)


def _request(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None', format: 'str | None',
             merge: bool, file_merge: 'str | None', ranges: 'list[str | dict] | None', selection: dict,
             process_count: 'int | None', channel_map: 'dict | list | None' = None,
             time_shift: 'dict | list | None' = None, pieces: 'dict | None' = None, dbc_by_channel: 'dict | None' = None,
             edits: 'list | None' = None, correction: 'dict | None' = None) -> _Request:
    """把参数或转换配置文件整理成_Request。

    参数:
        inputs (str | Path | list): 输入文件、目录、通配符，或一个转换配置文件路径。
        output (str | Path): 结果目录。
        name (str | None): 输出文件名（命令行输入时必填；用配置文件时须为None）。
        format (str | None): 输出格式asc、blf、csv或mf4；None按输入决定。
        merge (bool): True合成一个文件。
        file_merge (str | None): strict_validation、merge_by_time或move_to_follow；None表示没写（按merge_by_time）。
        ranges (list | None): 截取的各段（文字或字典）；None表示不截取。
        selection (dict): 筛选条件{'ids': 列表或None, 'exclude_ids': 列表或None, 'channels': 列表或None}；全为None表示不筛选。
        process_count (int | None): 读ASC的进程数上限；None沿用配置或默认。
        channel_map (dict | list | None): 逐文件的通道改号；time_shift (dict | list | None): 逐文件的时间挪动（写法见convert_can_files）。
        pieces (dict | None): 切成几份的写法{'duration': 文字或None, 'frames': 整数、文字或None}（CAN-TOOLS-02）；None表示不切。
        dbc_by_channel (dict | None): Python参数给的各通道DBC（只用于改写）；None表示没给。
        edits (list | None): Python参数给的改写（写法同转换配置的edits）；None表示没给。
        correction (dict | None): Python参数给的校正{'fix_counter_checksum': 值或None, 'protection': 值或None}（CAN-TOOLS-03/C3）；
            None或两项都是None表示没给。
    返回: _Request。
    异常: PlanValidationError为参数类型或写法不对、配置文件里有不认识或分析才用的内容、与命令行重复给出、输入文件展开失败。
    """
    from .can_convert_ranges import parse_range
    items = [inputs] if isinstance(inputs, (str, Path)) else list(inputs) if isinstance(inputs, (list, tuple)) else None
    if not items or any(not isinstance(item, (str, Path)) for item in items):
        raise PlanValidationError('input files', 'needs at least one input file, folder or wildcard, or one conversion config file')
    if not isinstance(output, (str, Path)) or not str(output):
        raise PlanValidationError('--output', 'needs a result folder')
    if type(merge) is not bool:
        raise PlanValidationError('--merge', 'must be true or false')
    from .sources.file_merge_auto import FILE_MERGE_CHOICES
    if file_merge is not None and file_merge not in FILE_MERGE_CHOICES:
        raise PlanValidationError('--file-merge', 'must be strict_validation, merge_by_time or move_to_follow')
    if process_count is not None and (type(process_count) is not int or process_count < 1):
        raise PlanValidationError('--process-count', 'must be a positive integer')
    if ranges is not None and not isinstance(ranges, (list, tuple)):
        raise PlanValidationError('--range', 'must be a list with one range per item')
    target = Path(output).absolute()
    texts = tuple(str(item) for item in items)
    if len(items) == 1 and Path(items[0]).suffix.lower() in CONFIG_SUFFIXES:
        # 转换配置文件：其余内容都写在配置里，命令行只能再给结果目录与进程数（避免两处说法）。
        given = [label for label, value in (('--name', name), ('--format', format), ('--range', ranges)) if value]
        given += [label for label, key in _FILTER_OPTIONS if selection[key]]
        if merge:
            given.append('--merge')
        if file_merge is not None:
            given.append('--file-merge')
        given += [label for label, value in (('--channel-map', channel_map), ('--time-shift', time_shift)) if value]
        given += [label for label, key in _PIECE_OPTIONS if pieces and pieces.get(key) is not None]
        given += [label for label, value in (('dbc_by_channel', dbc_by_channel), ('edits', edits)) if value is not None]
        given += [label for label, value in (correction or {}).items() if value is not None]
        if given:
            raise PlanValidationError(given[0], 'With a conversion config file, ' + ', '.join(given) + ' must be written in the config file, not on the command line')
        return _from_file(Path(items[0]).absolute(), target, texts, process_count)
    if format is not None and format not in FORMATS:
        raise PlanValidationError('--format', 'must be asc, blf, csv or mf4')
    if type(name) is not str:
        from .results.frame_names import HINT
        raise PlanValidationError('--name', 'write an output file name without extension, for example --name charge_session; ' + HINT, 'missing_field')
    parsed = tuple(parse_range(item, f'--range (no. {index + 1})') for index, item in enumerate(ranges or ()))
    base = Path.cwd()
    from .planning.input_paths import expand_source_files
    try:
        files = expand_source_files({'paths': list(texts)}, base, 'input files')[0]
    except PlanValidationError as error:
        raise _renamed(error) from error
    if not {path.suffix.lower() for path in files} <= LOG_SUFFIXES:
        raise PlanValidationError('input files', 'The command line only accepts ASC, BLF and MF4 files; raw frame CSV needs a column mapping, so use a conversion config file')
    if format is None:
        format = _same_format(files)
        if format is None:
            raise PlanValidationError('--format', 'The input files have different formats; write --format asc, blf, csv or mf4')
    frames = dict(format=format, name=name, split=not merge)
    chosen = _selection(selection)
    if chosen:
        frames['filter'] = chosen
    source = dict(name=_SOURCE_NAME, paths=[str(path) for path in files])
    if file_merge is not None:
        source['file_merge'] = file_merge
    from .can_convert_files import file_options
    options = file_options(files, channel_map, time_shift) if channel_map or time_shift else None
    if options is not None and any(item is not None for item in options.shifts):
        from .can_convert_files import per_file_source
        source = per_file_source(source, len(files))
    config = dict(sources=[source], outputs=dict(can_frames=frames))
    rule = piece_rule((pieces or {}).get('duration'), (pieces or {}).get('frames'), [label for label, _ in _PIECE_OPTIONS])
    signals = None
    # 校正的两个参数（C3）：给了的才写进can_frames，没给的与配置文件里没写相同。
    corrected = {key: value for key, value in (correction or {}).items() if value is not None}
    if dbc_by_channel is not None or edits is not None or corrected:
        # Python参数里的改写（CAN-TOOLS-03/C1）与校正（C3）：与转换配置同一套检查，报错位置换成参数名。
        from .can_convert_signals import read_signal_options
        written = dict(({} if edits is None else {'edits': edits}), **corrected)
        try:
            _, signals = read_signal_options(dbc_by_channel, {'can_frames': written}, base)
        except PlanValidationError as error:
            raise _renamed(error) from error
    return _Request(_analysis_config(config, process_count), base, target, name, parsed, False, texts, options, rule, signals)


def _selection(selection: dict) -> dict:
    """核对命令行或Python参数给的筛选条件，整理成配置filter的写法。

    参数: selection (dict): {'ids', 'exclude_ids', 'channels'}，各为列表或None。
    返回: 只含给了的项的dict（原样的值，交给计划核对时再读一遍）；都没给时为空dict。
    异常: PlanValidationError为某项不是列表、或写法看不懂（位置写参数名与第几项，例如--id[1]）。
    做法: 先按参数名核对一遍，报错写参数名而不是配置字段位置；读法与配置filter相同（results.frame_filter）。
    """
    from .results.frame_filter import parse_channels, parse_id_ranges
    result = {}
    for label, key in _FILTER_OPTIONS:
        values = selection[key]
        if values is None:
            continue
        if not isinstance(values, (list, tuple)) or not values:
            raise PlanValidationError(label, 'must be a list with at least one item')
        try:
            parsed = (parse_channels if key == 'channels' else parse_id_ranges)(values, label)
        except ValueError as error:
            place, _, reason = str(error).partition(': ')
            raise PlanValidationError(place, reason) from error
        # 通道在配置里是整数（命令行给的是文字，换成读出的整数）；ID保留原样写法，配置接受文字与整数。
        result[key] = list(parsed) if key == 'channels' else list(values)
    return result


def _from_file(path: Path, output: Path, texts: tuple, process_count: 'int | None') -> _Request:
    """读转换配置文件。

    参数: path (Path): 配置文件绝对路径；output (Path): 结果目录；texts (tuple): 原样输入文字；
        process_count (int | None): 命令行给的进程数，优先于配置里的execution.process_count。
    返回: _Request。
    异常: PlanValidationError为语法、结构或内容不对（位置为配置字段）；读文件失败时原因链里带OSError。
    """
    from .configuration import ConfigurationError, load_configuration
    from .planning.checks import configuration_error, number_at, object_at
    from .can_convert_ranges import parse_range
    try:
        document = load_configuration(path)
    except ConfigurationError as error:
        raise configuration_error(error) from error
    raw = document.data
    if type(raw) is not dict:
        raise PlanValidationError('$', 'A conversion config must be an object with at least sources and outputs')
    analysis = [key for key in raw if key in _ANALYSIS_KEYS]
    if analysis:
        raise PlanValidationError('$.' + analysis[0], 'A conversion config has no analysis settings (' + ', '.join(analysis) + '); to analyse, use chronaxis run')
    raw = object_at(raw, '$', ('sources', 'outputs'), ('ranges', 'execution', 'metadata'))
    sources = raw['sources']
    if type(sources) is not list or len(sources) != 1 or type(sources[0]) is not dict:
        raise PlanValidationError('$.sources', 'A conversion config needs exactly one source (one set of frame files)')
    # dbc_by_channel只给解码导出与改写用（CAN-TOOLS-03/A1），先取下，由can_convert_signals另行核对；转换计划不读DBC。
    source = dict(sources[0])
    dbc = source.pop('dbc_by_channel', None)
    # 文件项里的channel_map、time_shift（CHANNEL-MERGE-01）先取下，计划只看到path、offset、start。
    from .can_convert_files import item_options
    first, options = item_options(source, path.parent, '$.sources[0]')
    if options is not None and any(item is not None for item in options.shifts):
        if first.get('source_type') not in (None, 'asc_or_blf', 'can_asc', 'can_mdf'):
            raise PlanValidationError('$.sources[0].source_type', 'time_shift needs source_type asc_or_blf, can_asc or can_mdf '
                                      '(leave source_type out and it is chosen for you)')
        from .can_convert_files import per_file_source
        first = per_file_source(first, len(options.shifts))
    sources = [first]
    # 一份配置只写一种输出（CAN-TOOLS-03决定第23项）：写了解码导出（decoded_csv、decoded_mf4）时提示改用chronaxis can decode。
    from .can_convert_signals import FRAME_SIGNAL_KEYS, one_output, read_signal_options
    one_output(raw['outputs'], 'convert')
    outputs = object_at(raw['outputs'], '$.outputs', ('can_frames',), ())
    # 内存额度先读出来：改写的取值文件在检查配置时读入，点数计入它（CAN-TOOLS-04/A4）。
    execution = object_at(raw.get('execution', {}), '$.execution', (), ('process_count', 'memory_budget_bytes'))
    memory = (number_at(execution['memory_budget_bytes'], '$.execution.memory_budget_bytes', integer=True, minimum=1)
              if 'memory_budget_bytes' in execution else None)
    from .results.budget import ResourceBudget
    frames_raw, signals = read_signal_options(dbc, outputs, path.parent, ResourceBudget() if memory is None else ResourceBudget(memory))
    # 改写各项已取下；允许的键里仍列出它们，写错键名时提示里能给出这些名字。
    frames = dict(object_at(frames_raw, '$.outputs.can_frames', ('name',), _FRAME_KEYS + FRAME_SIGNAL_KEYS))
    # 切成几份（CAN-TOOLS-02）只由转换处理：从交给计划的配置里取下，另行核对。
    rule = None
    if 'pieces' in frames:
        where = '$.outputs.can_frames.pieces'
        written = object_at(frames.pop('pieces'), where, (), tuple(key for _, key in _PIECE_OPTIONS))
        rule = piece_rule(written.get('duration'), written.get('frames'), [f'{where}.{key}' for _, key in _PIECE_OPTIONS], where)
    # 转换命令默认按源文件分开写出；写split: false合成一个文件。
    frames.setdefault('split', True)
    if 'format' not in frames:
        # 省略format时与命令行相同：输入全是ASC写ASC、全是BLF写BLF、全是MF4写MF4；原始报文CSV与混合输入要写明。
        from .planning.input_paths import expand_source_files
        files = expand_source_files(sources[0], path.parent, '$.sources[0]')[0]
        declared = sources[0].get('source_type')
        same = 'mf4' if declared == 'can_mdf' else None if declared == 'raw_can_csv' else _same_format(files)
        if same is None:
            raise PlanValidationError('$.outputs.can_frames.format', 'The input files are not all ASC, all BLF or all MF4; write format: asc, blf, csv or mf4',
                                      'missing_field')
        frames['format'] = same
    entries = raw.get('ranges', [])
    if type(entries) is not list:
        raise PlanValidationError('$.ranges', 'must be a list; write name, start and end in each item')
    parsed = tuple(parse_range(item, f'$.ranges[{index}]') for index, item in enumerate(entries))
    count = process_count if process_count is not None else execution.get('process_count')
    source = dict(sources[0])
    source.setdefault('name', _SOURCE_NAME)
    config = dict(sources=[source], outputs=dict(can_frames=frames))
    if 'metadata' in raw:
        config['metadata'] = raw['metadata']
    return _Request(_analysis_config(config, count, memory), path.parent, output, frames['name'], parsed, True, texts, options, rule, signals)


def _same_format(files: list) -> 'str | None':
    """没写输出格式时用哪一种：输入全是ASC写ASC，全是BLF写BLF，全是MF4写MF4。

    参数: files (list): 展开后的输入文件。返回: 'asc'、'blf'、'mf4'；混合输入为None，由调用方要求写明。异常: ValueError为扩展名认不出来。
    """
    kinds = {path_kind(path) for path in files}
    if len(kinds) != 1:
        return None
    kind = kinds.pop()
    return 'mf4' if kind == 'mdf' else kind


def piece_rule(duration: object, frames: object, where: 'list[str]', group: 'str | None' = None) -> 'PieceRule | None':
    """核对切成几份的写法（CAN-TOOLS-02），整理成PieceRule。

    参数:
        duration (object): 每份的时长文字，例如'600s'；None表示没写。
        frames (object): 每份的帧数，正整数或只含数字的文字（命令行给的是文字）；None表示没写。
        where (list[str]): 两项报错位置，依次对应duration与frames（命令行写参数名，配置写字段位置）。
        group (str | None): 配置里pieces对象的位置；两项都没写时报在这里。命令行为None（两项都没写表示不切）。
    返回: PieceRule；命令行两项都没写时为None。
    异常: PlanValidationError为两项都写了、配置里两项都没写、时长不是带单位的正数、帧数不是正整数。
    """
    from .results.frame_pieces import PieceRule
    from .timebase.conversion import parse_duration
    if duration is None and frames is None:
        if group is not None:
            raise PlanValidationError(group, 'write duration (for example 600s) or frames (for example 1000000)', 'missing_field')
        return None
    if duration is not None and frames is not None:
        raise PlanValidationError(where[0], 'write only one of the piece duration and the piece frame count')
    if duration is not None:
        # 时长写法与全产品相同：数字加s、ms、us或ns；0会切出无穷多份，拒绝。
        try:
            value = parse_duration(duration).time_ns if type(duration) is str else None
        except (TypeError, ValueError, OverflowError) as error:
            raise PlanValidationError(where[0], str(error) + ', for example 600s') from error
        if value is None or value <= 0:
            raise PlanValidationError(where[0], 'must be a duration longer than 0 with a unit (s, ms, us or ns), for example 600s')
        return PieceRule(duration_ns=value, text=duration.strip())
    # 帧数：整数（不接受True、False与小数），命令行的文字只能是数字。
    count = frames if type(frames) is int else int(frames) if type(frames) is str and frames.strip().isdigit() else None
    if count is None or count < 1:
        raise PlanValidationError(where[1], 'must be a whole number of frames of at least 1, for example 1000000')
    return PieceRule(frames=count)


def _analysis_config(config: dict, process_count: 'int | None', memory: 'int | None' = None) -> dict:
    """补上分析配置要求的项，得到一份只导出、不分析的配置。

    参数: config (dict): 含sources、outputs（及可选metadata）的转换内容；process_count (int | None): 进程数；
        memory (int | None): 内存额度（字节），None为没写，按省略时的额度。
    返回: 新dict（不改参数）。异常: 无。
    做法: 不写信号与计算；名字里的{range}先换成“range”，让分析配置的名字检查照常核对其余部分（{range}由本模块另行核对与填写）。
    """
    result = dict(config_version=4, dataset=dict(name='convert'), signals=[], **config)
    frames = dict(result['outputs']['can_frames'])
    if type(frames.get('name')) is str:
        # {range}、{piece}（CAN-TOOLS-02）只有转换才有，由本模块另行核对与填写。
        frames['name'] = frames['name'].replace('{range}', 'range').replace('{piece}', 'piece')
    result['outputs'] = dict(can_frames=frames)
    execution = {key: value for key, value in (('process_count', process_count), ('memory_budget_bytes', memory)) if value is not None}
    if execution:
        result['execution'] = execution
    return result


def _renamed(error: PlanValidationError) -> PlanValidationError:
    """命令行输入时，把报错里的配置字段位置换成参数名（例如$.outputs.can_frames.name→--name）。

    参数: error (PlanValidationError): 计划核对报出的错误（可含多项）。返回: 新的PlanValidationError（单项）。异常: 无。
    """
    issue = error.diagnostics[0]
    path = issue.path
    for prefix, label in _PLAN_PATHS:
        if path == prefix or path.startswith(prefix + '.') or path.startswith(prefix + '['):
            # Python参数的改写、DBC与校正保留下面的位置（例如edits[0].value、protection[0].counter），其余换成参数名。
            path = label + path[len(prefix):] if label in ('edits', 'dbc_by_channel', 'protection') else label
            break
    message = issue.message if len(error.diagnostics) == 1 else str(error)
    return PlanValidationError(path, message, issue.code, hint=issue.hint)


def _plan(request: _Request):
    """建立只导出的计划，并核对来源是能转换的报文文件。

    参数: request (_Request): 整理后的转换请求。返回: AnalysisPlan。
    异常: PlanValidationError为配置不对；命令行输入时位置换成参数名。
    """
    from .planning.plan import AnalysisPlan
    try:
        plan = AnalysisPlan.from_dict(request.config, base_dir=request.base)
    except PlanValidationError as error:
        if request.from_file:
            raise
        raise _renamed(error) from error
    if plan.sources[0].source_type not in CAN_TYPES:
        raise PlanValidationError(request.where('inputs'), 'Conversion only accepts ASC, BLF, MF4 or raw frame CSV sources')
    return plan


def _names(request: _Request, files: tuple, segments: list, spec: 'FrameExportSpec') -> list:
    """核对用户的名字并算出各段的文件名写法；检查重名与结果目录里已有的同名文件。

    参数:
        request (_Request): 转换请求。files: 直接导出要读的各文件声明（有path属性）。
        segments (list): can_convert_ranges.Segment列表（没有截取时为一个不限范围的段）。
        spec (FrameExportSpec): 写出规格（split、format）。
    返回: 与segments一一对应的名字列表：{range}已换成段名，分开写出时仍含{source}（由直接导出按源文件填）。
    异常: PlanValidationError为名字不合规则（占位符、字符、长度）、截多段时有段没起名、文件名重名，
        或结果目录里已有将要写出的同名文件（列出这些文件，一个也不写）。
    做法: 分开写出时哪些源文件在段内有报文要读完才知道，这里按每段×每个源文件的全部可能名字检查，宁严勿漏。
    """
    from .results.frame_names import fill_name, name_template, partial_name, unique_names
    named = any(item.name is not None for item in segments)
    # 切成几份（CAN-TOOLS-02）时名字里必须有{piece}；{piece}要到写出时才知道，这里先把它换成占位的“#”号核对其余部分。
    cut = request.pieces is not None
    allowed = (('source',) if spec.split else ()) + (('range',) if named else ()) + (('piece',) if cut else ())
    required = ((('source',) if spec.split and len(files) > 1 else ()) + (('range',) if len(segments) > 1 else ())
                + (('piece',) if cut else ()))
    if len(segments) > 1 and any(item.name is None for item in segments):
        raise PlanValidationError(request.where('ranges'), 'When cutting several ranges, name each one: write "NAME=START~END"')
    try:
        template = name_template(request.name, spec.format, allowed=allowed, required=required)
        result, names, owners = [], [], []
        for segment in segments:
            item = template.replace('{range}', segment.name or '')
            result.append(item)
            if spec.split:
                for source in files:
                    names.append(fill_name(partial_name(item, source=source.path.stem), spec.format, piece='#' if cut else None))
                    owners.append(f'range {segment.name} of {source.path.name}' if segment.name else source.path.name)
            else:
                names.append(fill_name(item, spec.format, piece='#' if cut else None))
                owners.append(f'range {segment.name}' if segment.name else 'output')
        unique_names(names, owners)
    except ValueError as error:
        raise PlanValidationError(request.where('name'), str(error)) from error
    if cut:
        # 份数要写完才知道：结果目录里已有“{piece}处是数字”的同名文件就一个也不写（与不覆盖已有文件的规则一致）。
        import re
        patterns = [re.compile(re.escape(item).replace('\\#', '[0-9]+'), re.IGNORECASE) for item in names]
        present = sorted(entry.name for entry in request.output.iterdir()) if request.output.is_dir() else []
        existing = [entry for entry in present if any(pattern.fullmatch(entry) for pattern in patterns)]
    else:
        existing = [item for item in names if (request.output / item).exists()]
    if existing:
        raise PlanValidationError(request.where('output'), f'The result folder {request.output} already has files with these names: ' + ', '.join(existing[:20])
                                  + (' and more' if len(existing) > 20 else '') + '; use another name or result folder. Existing files are not overwritten')
    return result


def _write(request: _Request, plan: 'AnalysisPlan', direct: 'DirectFrameSource', segments: list, names: list,
           check_cancel: 'Callable[[], None] | None', pairs: 'list | None' = None, edits: 'FrameEditSet | None' = None,
           clock: 'TaskClock | None' = None) -> ConvertResult:
    """一趟读取写出全部段，移进结果目录，写HTML报告与转换记录。

    参数:
        request (_Request): 整理后的转换请求（结果目录、用户原样输入）。
        plan (AnalysisPlan): 已按运行开始规则确定文件衔接方式的只导出计划。
        direct (DirectFrameSource): 直接导出要读的各文件声明与衔接方式。
        segments (list): can_convert_ranges.Segment列表，每段一个直接导出范围。
        names (list): _names的返回，与segments一一对应的文件名写法。
        check_cancel (Callable[[], None] | None): 可选取消回调，交给直接导出在读写中途调用。
        pairs (list | None): 运行开始时记下的交叠或挪动超过1秒的相邻文件（见sources.file_merge_auto.decide_file_merge）。
        edits (FrameEditSet | None): 按信号改写（CAN-TOOLS-03/C1）；None表示不改写。
        clock (TaskClock | None): 从转换开始时计时的report.common.TaskClock；None表示不写HTML报告。
    返回: ConvertResult。
    异常: ValueError为某一段一帧都没有，或来源内容不在直接导出支持的范围内；OSError为读写失败；
        取消回调抛出的异常原样传出。任何异常传出前本次的暂存与已移入的文件都已删除。
    """
    from .core.models import Interval
    from .results.budget import ResourceBudget
    from .results.direct_frame_export import DirectRange, export_frames_directly
    from .results.direct_frames import DirectExportUnsupported
    from .results.platform_files import move_no_replace
    from .can_convert_ranges import crosses_midnight, empty_segments_message
    from .sources.file_merge_auto import file_merge_choice
    output = request.output
    output.mkdir(parents=True, exist_ok=True)
    suffix = datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f')
    temporary = _own_directory(output, suffix)
    moved = []
    try:
        ranges = []
        for index, (segment, name) in enumerate(zip(segments, names)):
            place = temporary / f'part-{index:04d}'
            if segment.lower_ns is None and segment.upper_ns is None:
                ranges.append(DirectRange.whole_session(Interval(0, 0), False, place, label=index, name=name))
            else:
                ranges.append(DirectRange.segment(segment.lower_ns, segment.upper_ns, place, label=index, name=name))
        spec = plan.outputs.can_frames.spec
        budget = ResourceBudget(plan.execution.memory_budget_bytes, plan.execution.spool_quota_bytes)
        if edits is not None:
            # 取值表在写出期间一直占着内存，先计入额度（CAN-TOOLS-04/A4）。
            budget.reserve_ram(sum(item.points.ram_bytes for item in edits.requests if item.points is not None))
        from .results.frame_filter import FilterSeen
        # 开了筛选时顺带记下文件里实际有的ID与通道，筛选后一帧都没有时用来提示。
        # 要写报告时另按各段数出筛选前的帧数。
        seen = FilterSeen(tuple((segment.lower_ns, segment.upper_ns) for segment in segments) if clock is not None else ()) \
            if spec.frame_filter is not None else None
        # 要改号的文件、交叠或挪动超过1秒的文件读入时记下通道（CHANNEL-MERGE-01）；都没有时不取帧字段。
        from .can_convert_files import FileOptions, channel_notes, channel_states
        from .sources.mdf import clock_notes
        options = request.options or FileOptions.empty(len(direct.files))
        pairs = pairs or []
        states = channel_states(direct.files, options.maps, pairs)
        try:
            results, observed = export_frames_directly(direct.files, direct.file_merge, spec, ranges, budget,
                source=plan.sources[0].name, device_label=plan.metadata.get('device_label', 'pending'),
                check_cancel=check_cancel, processes=plan.execution.process_count, filter_seen=seen, channels=states,
                pieces=request.pieces, edits=edits, exact_ranges=True)
        except DirectExportUnsupported as error:
            raise ValueError('Conversion failed: the source content is not supported by direct export (' + str(error) + ')') from error
        except PlanValidationError as error:
            # 写出时才能发现的配置问题（取值表写了日期时间而来源没有日期）；Python参数时位置换成参数名。
            if request.from_file:
                raise
            raise _renamed(error) from error
        # 只写时刻的段要求文件记录不跨午夜，否则无法确定是哪一天（写出后、移入前核对，失败时一个文件也不留）。
        if crosses_midnight(segments, observed):
            raise ValueError('The file passes midnight, and times without a date cannot tell which day it is; give the time column a date in the conversion config, or convert each day separately')
        # 开了筛选：任何一段（包括不截取时的整个输入）一帧都没有都报错，说明筛选条件与文件里实际有的ID、通道。
        if seen is not None:
            filtered = [segment for segment, result in zip(segments, results) if result.frames == 0]
            if filtered:
                raise ValueError(_filtered_message(filtered, spec.frame_filter, seen))
        empty = [segment for segment, result in zip(segments, results)
                 if result.frames == 0 and (segment.lower_ns is not None or segment.upper_ns is not None)]
        if empty:
            raise ValueError(empty_segments_message(empty, observed))
        outputs = []
        for index, (segment, result) in enumerate(zip(segments, results)):
            place = temporary / f'part-{index:04d}'
            manifest = json.loads((place / 'manifest.json').read_text(encoding='utf-8'))
            frames = [item['name'] for item in result.files if item['name'] != 'manifest.json']
            details = {item['name']: item for item in manifest.get('source_files', ())}
            # 各帧文件首末帧的写出时刻（直接导出记下的），写进转换记录时换成日期时间。
            spans = {name: (first, last) for name, first, last in result.spans}
            for item in frames:
                target = output / item
                move_no_replace(place / item, target)
                moved.append(target)
                detail = details.get(item)
                first, last = spans.get(item, (None, None))
                # 切成几份且合成一路时，每份可能来自多个源文件（input为None），与合成一个文件时一样列出全部源文件。
                outputs.append({'file': item, 'range': segment.name,
                                'sources': [detail['input']] if detail and detail.get('input') else [file.path.name for file in direct.files],
                                'frames': detail['frames'] if detail else manifest['frames'],
                                'first_ns': first, 'last_ns': last,
                                'date_line_ns': manifest.get('date_line_ns'), 'time_basis': manifest.get('time_basis')})
        # 说明的先后：文件接法（ASC对齐、move_to_follow平移与警告）、没用上的改号、按通道判断的交叠说明。
        # 时间挪动记在转换记录的time_shift一项里，不另写说明。
        notes = tuple(plan.sources[0].config.file_merge_notes) + clock_notes(direct.files) + channel_notes(direct.files, states, pairs)
        # 转换记录给人看，写成文本（CAN-TOOLS-01/D1，BL-08）；同样的内容以字典放进ConvertResult.details，供程序读。
        record = output / f'{RECORD_PREFIX}{suffix}.txt'
        document = {'kind': 'chronaxis-can-convert', 'created': datetime.now().astimezone().isoformat(timespec='seconds'),
                    'device_label': plan.metadata.get('device_label', 'pending'), 'inputs': list(request.inputs),
                    'files': [str(file.path) for file in direct.files], 'output': str(output), 'format': spec.format,
                    'split': spec.split, 'file_merge': file_merge_choice(plan.sources[0].config),
                    'file_merge_notes': list(notes),
                    'ranges': [segment.to_record() for segment in segments if segment.text is not None],
                    'outputs': outputs}
        # 写了通道改号或时间挪动时记进转换记录（CHANNEL-MERGE-01）；没写时不加这两项。
        document.update(options.record(tuple(file.path for file in direct.files)))
        # 写了筛选条件时记进转换记录；没写时不加这一项。
        if spec.frame_filter is not None:
            document['filter'] = {key: list(values) for key, values in spec.frame_filter.to_record().items()}
        # 切成几份时记下切法（CAN-TOOLS-02）；不切时不加这一项。
        if request.pieces is not None:
            document['pieces'] = request.pieces.to_record()
        # 按信号改写时记下各条的计数与提醒（CAN-TOOLS-03/C1）；没写改写时不加这两项。
        # 打开校正时（C3）提醒换成校正的说明，另记各报文的计数器、校验码计数与原文件核对结果。
        if edits is not None:
            from .results.frame_protection import FIX_NOTE
            document['edits'] = edits.records()
            tables = edit_tables(edits.requests)
            if tables:
                document['edit_tables'] = tables
            document['edit_note'] = EDIT_NOTE if edits.protection is None else FIX_NOTE
            if edits.protection is not None:
                document['protection'] = edits.protection.records()
        written, page = tuple(moved), None
        if clock is not None:
            # 报告在转换记录之前写：记录出现时，这次的文件都已经齐了（HTML-REPORT-01）。
            from .report.convert_page import write_conversion_report
            page = write_conversion_report(output, suffix, document, record=record, clock=clock,
                formats=[frame_kind(file) for file in direct.files], config=str(Path(request.inputs[0]).absolute()) if request.from_file else None,
                dbc_files=[f'channel {item.channel}: {item.path}' for item in request.signals.dbcs.files] if request.signals is not None else [],
                processes=plan.execution.process_count,
                filtered=None if seen is None else list(zip(seen.before, (result.frames for result in results))))
            moved.append(page)
        with record.open('x', encoding='utf-8') as stream:
            stream.write(record_text(document))
        moved.append(record)
        shutil.rmtree(temporary)
        return ConvertResult(written, record, file_merge_choice(plan.sources[0].config), notes, document, page)
    except BaseException as error:
        # 只删除本次自己的东西：已移入结果目录的文件与暂存文件夹；用户已有文件从未被覆盖。
        for item in reversed(moved):
            try:
                item.unlink()
            except OSError as cleanup:
                error.add_note('Conversion cleanup failed (moved files): ' + str(item) + ': ' + type(cleanup).__name__)
        try:
            if temporary.exists():
                shutil.rmtree(temporary)
        except OSError as cleanup:
            error.add_note('Conversion cleanup failed (temporary folder): ' + str(temporary) + ': ' + type(cleanup).__name__)
        raise


def filter_words(record: dict) -> str:
    """把筛选条件写成一句英文短语（转换记录与命令行摘要用）。

    参数: record (dict): FrameFilter.to_record()的结果（ids、exclude_ids、channels，只含写了的项）。
    返回: 例如'IDs 0x1AC, 0x100-0x1FF; channels 1'。异常: 无。
    """
    labels = (('ids', 'IDs'), ('exclude_ids', 'excluded IDs'), ('channels', 'channels'))
    return '; '.join(f'{label} ' + ', '.join(str(value) for value in record[key]) for key, label in labels if key in record)


def piece_words(document: dict) -> 'str | None':
    """把切法写成一句英文（转换记录与命令行摘要用，CAN-TOOLS-02）。

    参数: document (dict): 转换记录的内容。返回: 例如'every 600 s'、'every 1,000,000 frames'；没切时为None。异常: 无。
    """
    from .results.frame_pieces import PieceRule
    record = document.get('pieces')
    if record is None:
        return None
    rule = PieceRule(frames=record['frames']) if 'frames' in record else PieceRule(duration_ns=record['duration_ns'], text=record['duration'])
    return rule.words()


def option_lines(document: dict, key: str) -> 'list | None':
    """把逐文件的通道改号或时间挪动写成每个文件一行（转换记录与命令行摘要用，CHANNEL-MERGE-01）。

    参数:
        document (dict): 转换记录的内容。
        key (str): 'channel_map'或'time_shift'。
    返回: 例如['B.blf: all frames -> channel 2']、['B.blf: -0.350000 s']；没写这一项时为None。异常: 无。
    """
    from .results.channel_map import channel_map_from_value
    from .sources.file_follow import seconds_text
    if key not in document:
        return None
    if key == 'channel_map':
        return [f"{item['file']}: " + channel_map_from_value(item['map'], key, key).words() for item in document[key]]
    return [f"{item['file']}: {seconds_text(item['shift_ns'])}" for item in document[key]]


def record_text(document: dict) -> str:
    """把转换记录的内容排成给人看的文本（CAN-TOOLS-01/D1）。

    参数: document (dict): 转换记录的内容（字段见ConvertResult.details）。
    返回: 多行文本，以换行结尾。异常: 无。
    写法: 每行一项，标签为直白的英文、按段对齐；时间写成文件里写的日期时间（没有日期的写秒数并注明），计数千位分隔；
        依次为生成时间与设备、输入与源文件、输出目录与格式、衔接方式与说明、筛选条件、截取的时间段、各输出文件。
    """
    from .results.readable_text import BASIS_WORDS, MERGE_WORDS, count_text, label_lines, time_text
    created = document['created']
    # ISO写法的'T'与时区之前补空格，例如2026-12-15 15:58:42 +08:00。
    created = created[:10] + ' ' + created[11:19] + (' ' + created[19:] if len(created) > 19 else '')
    # 全部值左端对齐到同一列：顶层标签列宽15，缩进2、4的块相应减去缩进。
    width = len('output format') + 2
    lines = ['Chronaxis conversion record']
    # 设备未知（命令行没给device_label）时不写这一行，不显示pending这种内部取值。
    device = document['device_label'] if document['device_label'] != 'pending' else None
    lines += label_lines([('created', created), ('device', device)], width=width)
    sources = document['files']
    digits = len(str(len(sources)))
    lines.append('')
    lines += label_lines([('input', list(document['inputs'])), ('source files', len(sources))], width=width)
    lines += [f'  {index:>{digits}}  {path}' for index, path in enumerate(sources, 1)]
    layout = 'one file per source file' if document['split'] else 'merged into one file'
    lines.append('')
    lines += label_lines([('output folder', document['output']), ('output format', f"{document['format'].upper()}, {layout}"),
                          ('file order', MERGE_WORDS.get(document['file_merge'], document['file_merge'])),
                          ('note', list(document['file_merge_notes'])),
                          ('filter', filter_words(document['filter']) if 'filter' in document else None),
                          ('channel map', option_lines(document, 'channel_map')),
                          ('time shift', option_lines(document, 'time_shift')),
                          ('pieces', piece_words(document))], width=width)
    if document['ranges']:
        lines.append('')
        lines += label_lines([('ranges', len(document['ranges']))], width=width)
        # 每段一行：段名（没起名时写range）与“起点 ~ 终点”，按用户原样写法；一端不限时空着。
        lines += label_lines([(item['name'] or 'range', f"{item['start'] or ''} ~ {item['end'] or ''}".strip())
                              for item in document['ranges']], indent=2, width=width - 2)
    lines.append('')
    # 改写与校正的两节（CAN-TOOLS-03）各自之后空一行；都没有时与原来相同，只空一行就是输出文件一节。
    if 'edits' in document:
        lines += label_lines([('edits', len(document['edits'])), ('edit table', table_lines(document)), ('note', document['edit_note'])], width=width)
        dated = bool(document['outputs']) and document['outputs'][0]['time_basis'] in ('recorded', 'capture_date')
        from .results.frame_protection import not_corrected_text, protection_rows
        for item in document['edits']:
            lines.append('  ' + item['text'])
            lines += label_lines(edit_rows(item['frames'], dated), indent=4, width=width - 4)
            # 打开校正而这条改写的报文没写在protection里（Q10）：注明未校正。
            if not_corrected_text(item):
                lines.append('    ' + not_corrected_text(item))
        lines.append('')
    if 'protection' in document:
        # 打开校正时（C3）：每个报文一行说明，下面是校验码、计数器的计数与原文件的核对；不符的帧超过一半时醒目提示。
        lines += label_lines([('protection', len(document['protection']))], width=width)
        for item in document['protection']:
            lines.append('  ' + item['text'])
            lines += label_lines(protection_rows(item['frames']) + [('WARNING', item['warning'])], indent=4, width=width - 4)
        lines.append('')
    lines += label_lines([('output files', len(document['outputs']))], width=width)
    for item in document['outputs']:
        basis = item['time_basis']
        # recorded与capture_date写的是日期时间；elapsed只有经过时间。
        dated = basis in ('recorded', 'capture_date')
        sources = item['sources']
        source = sources[0] if len(sources) == 1 else f'{len(sources)} files ({sources[0]} ... {sources[-1]})'
        lines.append('  ' + item['file'])
        lines += label_lines([('range', item['range']), ('sources', source), ('frames', count_text(item['frames'])),
                              ('from', time_text(item['first_ns'], dated)), ('to', time_text(item['last_ns'], dated)),
                              ('date line', time_text(item['date_line_ns'], True) if document['format'] == 'asc' else None),
                              ('times', BASIS_WORDS.get(basis, basis))], indent=4, width=width - 4)
    return '\n'.join(lines) + '\n'


def edit_rows(frames: dict, dated: bool) -> list:
    """一条改写的计数写成几行（转换记录用；摘要用edit_words）。

    参数: frames (dict): EditStats.record()的结果；dated (bool): 写出时刻有没有日期。
    返回: [(标签, 文字), ...]；为0的跳过项不写。按取值表、波形改写时另有饱和的帧数（为0不写）、最大取整误差、写入值的范围，取值表还有没用上的点。异常: 无。
    """
    from .results.readable_text import count_text, time_text
    rows = [('frames hit', count_text(frames['hit'])), ('changed', count_text(frames['changed'])),
            ('already set', count_text(frames['unchanged']))]
    for key, label in (('outside_table', 'outside table'), ('empty_point', 'empty point'), ('before_start', 'before the start'), ('no_source_value', 'no source value'), ('original_invalid', 'original invalid'), ('original_out_of_range', 'original out of range'),
                       ('other_branch', 'other mux page'),
                       ('not_only_if', 'not only_if'), ('too_short', 'too short'), ('overridden', 'overridden'), ('clamped', 'clamped')):
        if frames.get(key):
            rows.append((label, count_text(frames[key])))
    rows += [('max rounding', _table_text(frames, 'max_rounding')), ('values', _table_text(frames, 'written')),
             ('unused points', _unused_text(frames)), ('note', _no_values_text(frames))]
    rows += [('first change', time_text(frames['first_ns'], dated)), ('last change', time_text(frames['last_ns'], dated))]
    return rows


def _table_text(frames: dict, key: str) -> 'str | None':
    """取出按取值表改写的一项说明文字（最大取整误差或写入值的范围）。

    参数: frames (dict): EditStats.record()的结果；key (str): 'max_rounding'或'written'。
    返回: 例如'0.05 V (0.5 code)'、'350 V to 420 V'；定值改写或没有这一项时为None。异常: 无。
    """
    return frames[key]['text'] if frames.get(key) else None


def _unused_text(frames: dict) -> 'str | None':
    """取值表里有几个点没用上（值变化比报文快，或那段时间没有这个报文）。

    参数: frames (dict): EditStats.record()的结果。返回: 英文；定值改写或都用上了时为None。异常: 无。
    """
    from .results.readable_text import count_text
    if not frames.get('unused_points'):
        return None
    return (f"{count_text(frames['unused_points'])} of {count_text(frames['points'])} had no effect, because no edited frame falls in their part "
            'of the table (values are only written into frames that exist)')


def edit_details(frames: dict) -> list:
    """按取值表改写时，命令行摘要在计数下面另写的几行：写入值的范围与最大取整误差、没用上的点（CAN-TOOLS-04/A1）。

    参数: frames (dict): EditStats.record()的结果。
    返回: 文字列表，例如['values written 350 V to 420 V, max rounding error 0.05 V (0.5 code)']；定值改写为空列表。异常: 无。
    """
    written, rounding, unused = _table_text(frames, 'written'), _table_text(frames, 'max_rounding'), _unused_text(frames)
    lines = [f'values written {written}' + (f', max rounding error {rounding}' if rounding else '')] if written else []
    empty = _no_values_text(frames)
    return lines + ([f'unused points: {unused}'] if unused else []) + ([f'note: {empty}'] if empty else [])


def _no_values_text(frames: dict) -> 'str | None':
    """取值文件的一列一个值也没有（只有时刻的模板，或空列）时的提醒。

    参数: frames (dict): EditStats.record()的结果。返回: 英文；定值改写或这一列有值时为None。异常: 无。
    """
    return 'this table column has no values, so it changed no frame' if frames.get('valued_points') == 0 else None


def edit_tables(requests: tuple) -> list:
    """改写用了哪些取值文件（转换记录与--json用，CAN-TOOLS-04/A4）。

    参数: requests (tuple): EditRequest元组，按列出的先后。
    返回: 每条写table的配置一个dict：where、files（[{'name', 'rows'}, ...]，rows为取用的列里最多有几行）、columns（取用几列）、
        edits（[第一条, 最后一条]改写的编号，从1起）；没用取值文件时为空列表。异常: 无。
    """
    result, seen = [], {}
    for number, request in enumerate(requests, 1):
        table = request.table
        if table is None:
            continue
        if id(table) not in seen:
            seen[id(table)] = {'where': table.where, 'files': [{'name': name, 'rows': rows} for name, rows in table.files], 'columns': 0, 'edits': [number, number]}
            result.append(seen[id(table)])
        seen[id(table)]['columns'] += 1
        seen[id(table)]['edits'][1] = number
    return result


def tables_of(records: list) -> list:
    """由运行清单里各条改写的记录整理出用了哪些取值文件，写法同edit_tables（CAN-TOOLS-04/D1）。

    参数: records (list): 运行清单的frame_edits，值取自取值文件的各项有table。返回: 见edit_tables。异常: 无。
    """
    result, seen = [], {}
    for record in records:
        table = record.get('table')
        if table is None:
            continue
        # 一条配置的各列在清单里各成一项，配置位置相同。
        if table['where'] not in seen:
            seen[table['where']] = dict(table, columns=0, edits=[record['edit'], record['edit']])
            result.append(seen[table['where']])
        seen[table['where']]['columns'] += 1
        seen[table['where']]['edits'][1] = record['edit']
    return result


def table_lines(document: dict) -> 'list | None':
    """把用到的取值文件写成每条配置一行（转换记录与命令行摘要用）。

    参数: document (dict): 转换记录的内容。
    返回: 例如['vehicle_edit.csv (7 rows): 14 columns used as edits 1 to 14']；没用取值文件时为None。异常: 无。
    """
    from .results.readable_text import count_text
    lines = []
    for item in document.get('edit_tables', ()):
        files = ', '.join(f"{file['name']} ({count_text(file['rows'])} row{'' if file['rows'] == 1 else 's'})" for file in item['files'])
        first, last = item['edits']
        used = f'1 column used as edit {first}' if first == last else f"{count_text(item['columns'])} columns used as edits {first} to {last}"
        lines.append(f'{files}: {used}')
    return lines or None


def edit_words(frames: dict) -> str:
    """一条改写的计数写成一句（命令行摘要用）。

    参数: frames (dict): EditStats.record()的结果。
    返回: 例如'5 frames hit, 3 changed, 1 already had the value, 1 too short'。异常: 无。
    """
    from .results.readable_text import count_text
    parts = [f"{count_text(frames['hit'])} frame{'' if frames['hit'] == 1 else 's'} hit", f"{count_text(frames['changed'])} changed"]
    for key, words in (('unchanged', 'already had the value'), ('outside_table', 'outside the table'), ('empty_point', 'after an empty point'),
                       ('before_start', 'before the start of the wave'), ('no_source_value', 'without a value of the source'), ('original_invalid', 'with an invalid original value'),
                       ('original_out_of_range', 'with an original value outside the DBC range'), ('other_branch', 'on another multiplexer page'), ('not_only_if', 'not matching only_if'), ('too_short', 'too short'),
                       ('overridden', 'overridden by a later edit'), ('clamped', 'clamped')):
        if frames.get(key):
            parts.append(f'{count_text(frames[key])} {words}')
    return ', '.join(parts)


def _filtered_message(segments: list, frame_filter: 'FrameFilter', seen: 'FilterSeen') -> str:
    """组织“筛选后一帧都没有”的报错。

    参数: segments (list): 一帧都没有的Segment；frame_filter (FrameFilter): 筛选条件；seen (FilterSeen): 读到的ID与通道。
    返回: 文字，例如“按筛选条件（ID 0x7FF；通道 3）整个输入一帧都没有。文件里的报文ID：0x100、0x1E5（共2个）；通道：1、2”。
    异常: 无。
    """
    record = frame_filter.to_record()
    labels = (('ids', 'ID'), ('exclude_ids', 'excluded ID'), ('channels', 'channel'))
    condition = '; '.join(f'{label} ' + ', '.join(str(value) for value in record[key]) for key, label in labels if key in record)
    bounded = any(item.lower_ns is not None or item.upper_ns is not None for item in segments)
    named = [item.name for item in segments if item.name]
    # 截了时间段时，空的可能是时间段本身没有报文，一并请用户核对。
    scope = 'these ranges: ' + ', '.join(named) if named else 'the cut time ranges' if bounded else 'the whole input'
    tail = '; check the filter and the time ranges' if bounded else '; check the filter'
    return f'No frames match the filter ({condition}) in {scope}. {seen.describe()}{tail}'


def _own_directory(output: Path, suffix: str) -> Path:
    """在结果目录里建本次独占的暂存文件夹。

    参数: output (Path): 结果目录；suffix (str): 本次时间后缀。返回: 新建的文件夹路径。
    异常: OSError为建不了文件夹。做法: 同名已存在（同一微秒的另一次转换）时加序号再试，不复用别人的文件夹。
    """
    index = 0
    while True:
        place = output / (f'.chronaxis-convert-{suffix}' + (f'_{index}' if index else ''))
        try:
            place.mkdir()
            return place
        except FileExistsError:
            index += 1
