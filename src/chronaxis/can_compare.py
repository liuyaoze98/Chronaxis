"""两份报文文件逐帧比对（CAN-TOOLS-02/B1—B3，BL-05）：`chronaxis can compare`命令与`compare_can_files`函数。

做什么: 比较两份（或两组）ASC、BLF报文文件是否一帧不差（用配置文件时还可比原始报文CSV），报告缺帧、多帧、内容不同、
    时间不同的位置与数量。例如核对转换、导出前后，或两台设备记录的同一段数据。不分析、不解码、不需要DBC。
输入: A边与B边各是一个文件、目录或通配符（命令行），或一个比对配置文件（.yaml/.yml/.json，sources写两个来源）。
    一边有多个文件时按file_merge接成一路（默认按时间排，与转换命令相同；ASC分卷按日期对齐、move_to_follow都照旧）。
比较口径: 见results.frame_compare。默认全部内容都比、时间容差1微秒、时间窗1秒；可不比时间、通道或方向；
    可给某个文件挪时间、改通道号后再比；可只比一部分报文（ID、通道）或一段时间。
输出: 不写--output时只在屏幕上给结论与前20处差异，不写文件；写了时在结果目录写比对报告`comparison_<时间后缀>.txt`
    （纯文本、英文：结论、两边的文件、比较口径、按报文的统计、前1000处差异），默认另写给人在浏览器里看的`comparison_<时间后缀>.html`
    （HTML-REPORT-01，见report.compare_page），要求时另写全部差异表`differences_<时间后缀>.csv`。
    文件不覆盖已有文件；失败时只删本次自己写的文件。
退出码（命令行）: 两边相同0；有差异3；读写失败1；参数或配置错误2。
依赖: 读取复用直接导出的扫描器与按时间归并（results.direct_frame_export的read_groups），配对见results.frame_compare。
约束: 不读写RefProjects；不修改输入文件；内存只与一个时间窗内的帧数有关（只比内容时与每个报文的一批帧有关）。
"""

from collections.abc import Callable
import csv
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path

from .planning.checks import PlanValidationError
from .sources.frame_kinds import LOG_SUFFIXES

CONFIG_SUFFIXES = ('.yaml', '.yml', '.json')  # 只给一个这种后缀的参数时按比对配置文件读。
REPORT_PREFIX = 'comparison_'  # 比对报告文件名的前缀，后接本次时间后缀。
TABLE_PREFIX = 'differences_'  # 全部差异表文件名的前缀。
SCREEN_DIFFERENCES = 20  # 屏幕上最多列出的差异处数。
_COMPARE_KEYS = ('time_tolerance', 'time_window', 'ignore', 'filter', 'differences_csv')  # 比对配置compare里可写的项。
_FILTER_OPTIONS = (('--id', 'ids'), ('--exclude-id', 'exclude_ids'), ('--channel', 'channels'))  # 筛选：命令行参数与配置键。


@dataclass(frozen=True)
class CompareResult:
    """一次比对的结果。

    identical为两边是否一帧不差；counts为各类帧对数（same、only in A、only in B、different content、different time）；
    report为比对报告文件（没写--output时为None）；differences为全部差异表文件（没要求时为None）；html_report为HTML报告（没写时为None）；
    details为比对的全部内容（字典，供程序读与屏幕摘要用；时间为纳秒整数）。
    """

    identical: bool  # 两边一帧不差时为True。
    counts: dict  # 相同的帧对数与四类差异各多少处，键为same、only in A、only in B、different content、different time。
    report: 'Path | None'  # 比对报告“comparison_<时间后缀>.txt”的绝对路径；没写output时为None。
    differences: 'Path | None'  # 全部差异表“differences_<时间后缀>.csv”的绝对路径；没要求时为None。
    details: dict  # 比对的全部内容：created、device_label、sides（两边的名字、文件、帧数与首末帧）、rule（口径）、counts、messages、differences（前1000处）、可选hint与range、filter。
    html_report: 'Path | None' = None  # HTML报告“comparison_<时间后缀>.html”的绝对路径，时间后缀与report相同；没写output或没有写报告时为None。


@dataclass
class _Side:
    """一边的读取准备与读到的情况。

    name为名字（命令行为A、B，配置文件为来源的name）；direct为直接导出要读的文件与接法；plan为这一边的只读计划；
    states为逐文件的ChannelState或None；options为逐文件选项（FileOptions）；files为各文件的统计
    [{'path', 'frames', 'first_ns', 'last_ns', 'shift_ns', 'dated'}]，读的时候填。
    """

    name: str  # 报告里这一边的名字。
    plan: object  # 这一边的只读计划（AnalysisPlan）。
    direct: object  # 直接导出要读的文件与接法（DirectFrameSource）。
    options: object  # 逐文件的通道改号与时间挪动（FileOptions）。
    states: 'tuple | None'  # 逐文件的ChannelState；不改号、不需要记通道时为None。
    notes: tuple  # 文件接法的说明与警告（ASC对齐、move_to_follow平移等）。
    files: list  # 各文件的统计，读的时候填。


def compare_can_files(a: 'str | Path | list[str | Path]', b: 'str | Path | list[str | Path] | None' = None,
                      output: 'str | Path | None' = None, *, time_tolerance: 'str | None' = None,
                      time_window: 'str | None' = None, ignore: 'list[str] | None' = None,
                      ids: 'list[str | int] | None' = None, exclude_ids: 'list[str | int] | None' = None,
                      channels: 'list[int | str] | None' = None, range: 'str | dict | None' = None,
                      file_merge: 'str | None' = None, channel_map: 'dict | list[str] | None' = None,
                      time_shift: 'dict | list[str] | None' = None, differences_csv: bool = False,
                      process_count: 'int | None' = None, check_cancel: 'Callable[[], None] | None' = None,
                      report: bool = True) -> CompareResult:
    """逐帧比较两份（或两组）报文文件，找出缺帧、多帧、内容不同与时间不同。

    参数:
        a (str | Path | list): A边的文件、目录或通配符（可写多个，按file_merge接成一路）；或一个比对配置文件（.yaml/.yml/.json），
            此时b、file_merge、time_tolerance、time_window、ignore、ids、exclude_ids、channels、range、channel_map、time_shift、
            differences_csv都写在配置里，这里不能再给。
        b (str | Path | list | None): B边的文件、目录或通配符；用配置文件时为None。
        output (str | Path | None): 结果目录，不存在时新建；None表示不写文件，只返回结果（命令行只在屏幕上给结论）。
        time_tolerance (str | None): 两帧时间相差不超过它就算同一时刻，写法如'1us'（单位s、ms、us或ns）；省略为1us。
        time_window (str | None): 内容相同、时间差超过容差但不超过它时记为时间不同；省略为1s；不能小于容差。
        ignore (list[str] | None): 不比的项，可含'time'（只比内容，按每个报文的先后对齐）、'channel'（不比通道号）、
            'direction'（不比收发方向）；省略表示都比。
        ids (list[str | int] | None): 只比这些报文ID，写法与转换命令的--id相同（如'0x1E5'、485、'0x100-0x1FF'）；省略表示不按ID选。
        exclude_ids (list[str | int] | None): 不比这些报文ID，写法同ids；与ids同时给时先选后去。
        channels (list[int | str] | None): 只比这些通道（从1起，按改号以后的通道）；省略表示不按通道选。
        range (str | dict | None): 只比这段时间，写法与转换命令的--range相同（一段，不起名），如'2026-07-03 04:02:30~2026-07-03 04:03:00'；
            “文件名@秒数”可写任一边的文件；省略表示全部。
        file_merge (str | None): 一边有多个文件时怎样接：'merge_by_time'（省略时用它）、'strict_validation'或'move_to_follow'，两边相同。
        channel_map (dict | list[str] | None): 给某个文件的报文改通道号后再比，写法与转换命令相同（如['B.blf=2']）；文件可在任一边。
        time_shift (dict | list[str] | None): 把某个文件的报文时间整体挪动后再比，写法与转换命令相同（如['B.blf=-0.35s']）；
            用于两台设备的时钟不同。
        differences_csv (bool): True时另写全部差异表（要给output）；默认False。
        process_count (int | None): 读ASC时最多用几个进程；省略为1（或配置里的值）。
        check_cancel (callable | None): 可选的无参取消回调，读的中途调用，抛出异常即中止（本次写的文件全部删除）。
        report (bool): True（默认）时另写一份HTML报告comparison_<时间后缀>.html，给人在浏览器里看；False时不写。没有output时总是不写。
    返回: CompareResult。
    异常: PlanValidationError为参数或配置不对（写法、文件不存在、一边有日期另一边没有而又要比时间等，读文件前报出）；
        ValueError为读到的内容不在支持的范围内；OSError为读写失败。任何异常传出前，本次写的文件都已删除。
    """
    clock = None
    if report and output is not None:
        # 报告的代码只在要写时才加载；从这里开始计时，命令行与Python调用都算在内（HTML-REPORT-01）。
        from .report.common import TaskClock
        clock = TaskClock()
    request = _request(a, b, output, time_tolerance=time_tolerance, time_window=time_window, ignore=ignore,
                       selection=dict(ids=ids, exclude_ids=exclude_ids, channels=channels), range=range, file_merge=file_merge,
                       channel_map=channel_map, time_shift=time_shift, differences_csv=differences_csv, process_count=process_count)
    return _run(request, check_cancel, clock)


@dataclass(frozen=True)
class _Request:
    """整理后的比对请求。

    sides为两边的来源dict（交给计划核对）；base为相对路径的基准目录；output为结果目录或None；rule为CompareRule（尚未填时间范围）；
    range为RangeRequest或None；filter为筛选条件dict（配置filter的写法）或None；options为两边的FileOptions；
    differences_csv为是否写全部差异表；process_count为进程数；from_file为是否来自配置文件；inputs为用户原样给的输入文字。
    """

    sides: tuple  # 两边的来源dict（name、paths、可选file_merge等），交给计划核对。
    base: Path  # 相对路径的基准目录：命令行时为当前目录，配置文件时为它所在的目录。
    output: 'Path | None'  # 结果目录的绝对路径；不写文件时为None。
    rule: object  # 比较口径CompareRule（时间范围在读文件前另行填入）。
    range: object  # 要比的那段时间（RangeRequest）；不限时为None。
    filter: 'dict | None'  # 按ID与通道筛选（配置filter的写法）；不筛选时为None。
    options: tuple  # 两边的逐文件选项（FileOptions或None）。
    differences_csv: bool  # 是否另写全部差异表。
    process_count: 'int | None'  # 读ASC的进程数上限；None沿用默认。
    from_file: bool  # True表示请求来自比对配置文件，报错位置写配置字段。
    inputs: tuple  # 用户原样给的输入文字，写进报告。


def _duration(value: object, default: str, where: str) -> int:
    """核对一个时长写法。参数: value (object)：用户写的时长或None；default (str)：省略时的写法；where (str)：报错位置。
    返回: 纳秒（int，可以为0）。异常: PlanValidationError为不是带单位的非负时长。"""
    from .timebase.conversion import parse_duration
    text = default if value is None else value
    if type(text) is not str:
        raise PlanValidationError(where, 'must be a duration with a unit (s, ms, us or ns), for example 1us')
    try:
        return parse_duration(text).time_ns
    except (TypeError, ValueError, OverflowError) as error:
        raise PlanValidationError(where, str(error) + ', for example 1us') from error


def _rule(tolerance: object, window: object, ignore: object, where: tuple) -> 'CompareRule':
    """整理比较口径。参数: tolerance (object): 容差的写法或None；window (object): 时间窗的写法或None；ignore (object): 不比的项列表或None；
        where (tuple): 三项的报错位置。
    返回: CompareRule。异常: PlanValidationError为写法不对、时间窗小于容差、ignore有不认识的项。"""
    from .results.frame_compare import IGNORABLE, CompareRule
    tolerance_ns = _duration(tolerance, '1us', where[0])
    window_ns = _duration(window, '1s', where[1])
    if window_ns < tolerance_ns:
        raise PlanValidationError(where[1], 'the time window cannot be shorter than the time tolerance')
    items = [] if ignore is None else ignore
    if not isinstance(items, (list, tuple)) or any(item not in IGNORABLE for item in items):
        raise PlanValidationError(where[2], 'each item must be time, channel or direction')
    return CompareRule(tolerance_ns=tolerance_ns, window_ns=window_ns, ignore=frozenset(items))


def _request(a: 'str | Path | list[str | Path]', b: 'str | Path | list[str | Path] | None', output: 'str | Path | None', *,
             time_tolerance: 'str | None', time_window: 'str | None', ignore: 'list[str] | None', selection: dict,
             range: 'str | dict | None', file_merge: 'str | None', channel_map: 'dict | list[str] | None',
             time_shift: 'dict | list[str] | None', differences_csv: bool, process_count: 'int | None') -> _Request:
    """把参数或比对配置文件整理成_Request。

    参数:
        a (str | Path | list): A边的文件、目录或通配符，或一个比对配置文件。
        b (str | Path | list | None): B边的文件、目录或通配符；用配置文件时为None。
        output (str | Path | None): 结果目录；None表示不写文件。
        time_tolerance (str | None): 同一时刻的容差写法，None为1us。
        time_window (str | None): 时间不同的最大时间差写法，None为1s。
        ignore (list[str] | None): 不比的项（time、channel、direction）；None表示都比。
        selection (dict): 筛选条件{'ids', 'exclude_ids', 'channels'}，各为列表或None。
        range (str | dict | None): 只比的那段时间（与--range相同的写法），None表示全部。
        file_merge (str | None): 一边多个文件时的接法；None表示没写（按merge_by_time）。
        channel_map (dict | list[str] | None): 逐文件的通道改号，写法同转换命令；None表示不改。
        time_shift (dict | list[str] | None): 逐文件的时间挪动，写法同转换命令；None表示不挪。
        differences_csv (bool): 是否另写全部差异表。
        process_count (int | None): 读ASC的进程数上限；None沿用默认。
    返回: _Request。异常: PlanValidationError为参数写法不对、配置文件内容不对、命令行与配置文件重复给出。
    """
    from .can_convert import _selection
    from .can_convert_ranges import parse_range
    from .sources.file_merge_auto import FILE_MERGE_CHOICES
    if output is not None and (not isinstance(output, (str, Path)) or not str(output)):
        raise PlanValidationError('--output', 'must be a result folder')
    target = None if output is None else Path(output).absolute()
    if type(differences_csv) is not bool:
        raise PlanValidationError('--differences-csv', 'must be true or false')
    if process_count is not None and (type(process_count) is not int or process_count < 1):
        raise PlanValidationError('--process-count', 'must be a positive integer')
    first = [a] if isinstance(a, (str, Path)) else list(a) if isinstance(a, (list, tuple)) else None
    if not first or any(not isinstance(item, (str, Path)) for item in first):
        raise PlanValidationError('A input', 'needs a file, folder or wildcard, or one comparison config file')
    if b is None and len(first) == 1 and Path(first[0]).suffix.lower() in CONFIG_SUFFIXES:
        given = [label for label, value in (('--time-tolerance', time_tolerance), ('--time-window', time_window),
                                            ('--ignore', ignore), ('--range', range), ('--file-merge', file_merge),
                                            ('--channel-map', channel_map), ('--time-shift', time_shift)) if value]
        given += [label for label, key in _FILTER_OPTIONS if selection[key]]
        if differences_csv:
            given.append('--differences-csv')
        if given:
            raise PlanValidationError(given[0], 'With a comparison config file, ' + ', '.join(given)
                                      + ' must be written in the config file, not on the command line')
        return _from_file(Path(first[0]).absolute(), target, process_count)
    second = [b] if isinstance(b, (str, Path)) else list(b) if isinstance(b, (list, tuple)) else None
    if not second or any(not isinstance(item, (str, Path)) for item in second):
        raise PlanValidationError('B input', 'needs a file, folder or wildcard (or give one comparison config file as the only input)')
    if file_merge is not None and file_merge not in FILE_MERGE_CHOICES:
        raise PlanValidationError('--file-merge', 'must be strict_validation, merge_by_time or move_to_follow')
    if differences_csv and target is None:
        raise PlanValidationError('--differences-csv', 'needs --output: the table is written into the result folder')
    rule = _rule(time_tolerance, time_window, ignore, ('--time-tolerance', '--time-window', '--ignore'))
    chosen = _selection(selection)
    wanted = None if range is None else parse_range(range, '--range')
    if wanted is not None and wanted.name is not None:
        raise PlanValidationError('--range', 'comparison takes one range without a name; write START~END')
    base = Path.cwd()
    from .planning.input_paths import expand_source_files
    sides, files = [], []
    for label, items in (('A', first), ('B', second)):
        texts = [str(item) for item in items]
        try:
            found = expand_source_files({'paths': texts}, base, f'{label} input')[0]
        except PlanValidationError as error:
            issue = error.diagnostics[0]
            raise PlanValidationError(f'{label} input', issue.message, issue.code, hint=issue.hint) from error
        if not {path.suffix.lower() for path in found} <= LOG_SUFFIXES:
            raise PlanValidationError(f'{label} input', 'The command line only accepts ASC, BLF and MF4 files; raw frame CSV needs a column mapping, so use a comparison config file')
        source = dict(name=label, paths=[str(path) for path in found])
        if file_merge is not None:
            source['file_merge'] = file_merge
        sides.append(source)
        files.append(tuple(found))
    options = _split_options(files, channel_map, time_shift)
    return _Request(tuple(sides), base, target, rule, wanted, chosen or None, options, differences_csv, process_count, False,
                    tuple(str(item) for item in first + second))


def _split_options(files: list, channel_map: object, time_shift: object) -> tuple:
    """把命令行的逐文件选项按两边分开。

    参数: files (list): 两边展开后的文件（各为Path的tuple）；channel_map (object): 通道改号的命令行或Python写法（见转换命令）；
        time_shift (object): 时间挪动的命令行或Python写法。
    返回: (A边FileOptions或None, B边FileOptions或None)。异常: PlanValidationError为写法不对或文件对不上。
    做法: 两边的文件接在一起交给转换命令的同一个解析函数（文件名在两边都有时要写路径区分），再按先后切回两边。
    """
    if not channel_map and not time_shift:
        return (None, None)
    from .can_convert_files import FileOptions, file_options
    joined = files[0] + files[1]
    options = file_options(joined, channel_map, time_shift)
    size = len(files[0])
    halves = (FileOptions(options.maps[:size], options.shifts[:size]), FileOptions(options.maps[size:], options.shifts[size:]))
    return tuple(item if any(value is not None for value in item.maps + item.shifts) else None for item in halves)


def _from_file(path: Path, output: 'Path | None', process_count: 'int | None') -> _Request:
    """读比对配置文件。

    参数: path (Path)：配置文件绝对路径；output (Path | None)：结果目录；process_count (int | None)：命令行给的进程数。
    返回: _Request。异常: PlanValidationError为语法、结构或内容不对（位置为配置字段）。
    配置写法: sources写两个来源（name、paths、file_merge、文件项里的offset、start、channel_map、time_shift等与转换配置文件相同；
        原始报文CSV写source_type与列的对应）；compare写time_tolerance、time_window、ignore、filter、differences_csv；
        ranges最多写一段（start、end）；execution.process_count可选。
    """
    from .configuration import ConfigurationError, load_configuration
    from .planning.checks import configuration_error, object_at
    from .can_convert_files import item_options, per_file_source
    from .can_convert_ranges import parse_range
    try:
        document = load_configuration(path)
    except ConfigurationError as error:
        raise configuration_error(error) from error
    raw = document.data
    if type(raw) is not dict:
        raise PlanValidationError('$', 'A comparison config must be an object with sources')
    raw = object_at(raw, '$', ('sources',), ('compare', 'ranges', 'execution', 'metadata'))
    sources = raw['sources']
    if type(sources) is not list or len(sources) != 2 or any(type(item) is not dict for item in sources):
        raise PlanValidationError('$.sources', 'A comparison config needs exactly two sources: the A side and the B side')
    sides, options = [], []
    for index, source in enumerate(sources):
        where = f'$.sources[{index}]'
        if 'dbc_by_channel' in source:
            raise PlanValidationError(where + '.dbc_by_channel', 'Comparison does not decode frames and needs no DBC; remove dbc_by_channel')
        first, item = item_options(source, path.parent, where)
        if item is not None and any(value is not None for value in item.shifts):
            first = per_file_source(first, len(item.shifts))
        first = dict(first)
        first.setdefault('name', 'AB'[index])
        sides.append(first)
        options.append(item)
    if sides[0]['name'] == sides[1]['name']:
        raise PlanValidationError('$.sources[1].name', 'the two sources need different names')
    settings = object_at(raw.get('compare', {}), '$.compare', (), _COMPARE_KEYS)
    rule = _rule(settings.get('time_tolerance'), settings.get('time_window'), settings.get('ignore'),
                 ('$.compare.time_tolerance', '$.compare.time_window', '$.compare.ignore'))
    chosen = None
    if 'filter' in settings:
        chosen = dict(object_at(settings['filter'], '$.compare.filter', (), ('ids', 'exclude_ids', 'channels')))
    differences = settings.get('differences_csv', False)
    if type(differences) is not bool:
        raise PlanValidationError('$.compare.differences_csv', 'must be true or false')
    if differences and output is None:
        raise PlanValidationError('$.compare.differences_csv', 'needs --output: the table is written into the result folder')
    entries = raw.get('ranges', [])
    if type(entries) is not list or len(entries) > 1:
        raise PlanValidationError('$.ranges', 'write at most one range with start and end')
    wanted = parse_range(entries[0], '$.ranges[0]') if entries else None
    if wanted is not None and wanted.name is not None:
        raise PlanValidationError('$.ranges[0].name', 'the comparison range has no name')
    execution = object_at(raw.get('execution', {}), '$.execution', (), ('process_count',))
    count = process_count if process_count is not None else execution.get('process_count')
    return _Request(tuple(sides), path.parent, output, rule, wanted, chosen, tuple(options), differences, count, True, (str(path),))


def _side(request: _Request, index: int) -> _Side:
    """建立一边的只读计划并定下文件接法。

    参数: request (_Request): 整理后的比对请求；index (int): 0为A、1为B。返回: _Side（files尚为空）。
    异常: PlanValidationError为来源配置不对（命令行时报错位置写“A input”或“B input”）。
    做法: 与转换命令相同，拼一份“只导出、不分析、没有DBC”的配置交计划核对；导出写成CSV只是为了让每帧都带帧字段，实际不写文件。
    """
    from .can_convert import CAN_TYPES, _analysis_config
    from .can_convert_files import FileOptions, apply_time_shifts, channel_states
    from .execution.record_exports import direct_frame_source
    from .planning.plan import AnalysisPlan
    from .sources.file_merge_auto import resolve_plan_file_merge
    source = dict(request.sides[index])
    label = 'AB'[index] + ' input'
    options = request.options[index]
    if not request.from_file and options is not None and any(value is not None for value in options.shifts):
        from .can_convert_files import per_file_source
        source = per_file_source(source, len(options.shifts))
    frames = dict(format='csv', name='compare', split=False)
    if request.filter:
        frames['filter'] = request.filter
    config = _analysis_config(dict(sources=[source], outputs=dict(can_frames=frames)), request.process_count)
    try:
        plan = AnalysisPlan.from_dict(config, base_dir=request.base)
        if plan.sources[0].source_type not in CAN_TYPES:
            raise PlanValidationError('$.sources[0]', 'Comparison only accepts ASC, BLF, MF4 or raw frame CSV sources')
        plan = apply_time_shifts(plan, options.shifts) if options is not None else plan
        pairs = []
        try:
            plan = resolve_plan_file_merge(plan, pairs=pairs)
        except ValueError as error:
            raise PlanValidationError('$.sources[0]', str(error)) from error
    except PlanValidationError as error:
        if request.from_file:
            raise
        issue = error.diagnostics[0]
        place = issue.path.replace('$.outputs.can_frames.filter.ids', '--id').replace('$.outputs.can_frames.filter.exclude_ids', '--exclude-id')
        place = place.replace('$.outputs.can_frames.filter.channels', '--channel')
        place = label if place.startswith('$.sources') else place
        raise PlanValidationError(place, issue.message, issue.code, hint=issue.hint) from error
    direct = direct_frame_source(plan)
    if direct is None:
        raise PlanValidationError(label, 'Comparison only supports ASC, BLF and MF4 files, or input that is all raw frame CSV')
    options = options or FileOptions.empty(len(direct.files))
    states = channel_states(direct.files, options.maps, pairs)
    return _Side(source['name'], plan, direct, options, states, tuple(plan.sources[0].config.file_merge_notes), [])


def _run(request: _Request, check_cancel: 'Callable[[], None] | None', clock: 'TaskClock | None' = None) -> CompareResult:
    """读两边、比对、写报告。

    参数: request (_Request): 整理后的比对请求；check_cancel (callable | None): 取消回调；
        clock (TaskClock | None): 从比对开始时计时的report.common.TaskClock；None表示不写HTML报告。
    返回: CompareResult。
    异常: 见compare_can_files。写了一半的文件在异常传出前删除。
    """
    from dataclasses import replace
    from .can_convert_ranges import resolve_ranges
    from .results.frame_compare import DifferenceSink, FrameComparer
    sides = (_side(request, 0), _side(request, 1))
    rule = request.rule
    if request.range is not None:
        where = '$.ranges[0]' if request.from_file else '--range'
        segment = resolve_ranges((request.range,), sides[0].direct.files + sides[1].direct.files, sides[0].plan.sources[0], where)[0]
        bounds = (segment.lower_ns, segment.upper_ns)
    else:
        segment, bounds = None, (None, None)
    created = datetime.now().astimezone()
    suffix = created.strftime('%Y%m%d_%H%M%S_%f')
    written = []
    try:
        table = writer = None
        if request.output is not None:
            request.output.mkdir(parents=True, exist_ok=True)
        if request.differences_csv:
            table_path = request.output / f'{TABLE_PREFIX}{suffix}.csv'
            stream = table_path.open('x', encoding='utf-8-sig', newline='')
            written.append(table_path)
            writer = csv.writer(stream)
            writer.writerow(TABLE_COLUMNS)
            table = (table_path, stream)
        count = [0]

        def write_row(item: dict) -> None:
            """把一处差异写进差异表。参数: item (dict)：DifferenceSink的明细。返回: None。异常: 写文件错误。"""
            count[0] += 1
            writer.writerow(_table_row(count[0], item, sides))

        sink = DifferenceSink(write_row if writer is not None else None, keep_times=clock is not None)
        comparer = FrameComparer(rule, sink)
        _read(sides, rule, comparer, request.process_count, check_cancel, segment)
        if table is not None:
            table[1].close()
        details = _details(request, sides, rule, sink, created, bounds)
        report = page = None
        if request.output is not None:
            report = request.output / f'{REPORT_PREFIX}{suffix}.txt'
        if clock is not None:
            # HTML报告在文本报告之前写：文本报告出现时，这次的文件都已经齐了。
            from .report.compare_page import write_comparison_report
            from .sources.frame_kinds import frame_kind
            page = write_comparison_report(request.output, suffix, details, sides=sides, times=sink.times, text_report=report,
                                           table=table[0] if table else None, clock=clock,
                                           formats=[[frame_kind(spec) for spec in side.direct.files] for side in sides],
                                           config=request.inputs[0] if request.from_file else None)
            written.append(page)
        if report is not None:
            with report.open('x', encoding='utf-8') as stream:
                written.append(report)
                stream.write(report_text(details))
        return CompareResult(sink.identical, dict(sink.counts), report, table[0] if table else None, details, page)
    except BaseException as error:
        # 只删本次自己写的文件；用户已有文件从未被覆盖（都用独占新建）。
        if table is not None and not table[1].closed:
            table[1].close()
        for item in reversed(written):
            try:
                item.unlink()
            except OSError as cleanup:
                error.add_note('Comparison cleanup failed: ' + str(item) + ': ' + type(cleanup).__name__)
        raise


def _read(sides: tuple, rule: 'CompareRule', comparer: 'FrameComparer', process_count: 'int | None',
          check_cancel: 'Callable[[], None] | None', segment: 'Segment | None' = None) -> None:
    """读两边的帧交给比对器：每次从“读得落后”的一边取下一组，两边一起往前走，内存只与比对器待处理的帧有关。

    参数: sides为两边的_Side；rule为口径；comparer为比对器；process_count为进程数；check_cancel为取消回调；
        segment (Segment | None)为只比的那段时间（can_convert_ranges.Segment）；None表示全比。
    返回: None（各边的文件统计写进_Side.files）。异常: 读取与比对的异常；一边有日期另一边没有而又要比时间时ValueError。
    按时间比时“落后”指已读到的时间较早；只比内容时指已读的帧数较少。
    """
    import numpy as np
    from .results.budget import ResourceBudget
    from .results.direct_frame_export import DirectFrameExport
    from .results.direct_frames import DirectExportUnsupported
    from .results.frame_compare import FrameSet
    readers, groups = [], []
    try:
        for side in sides:
            plan = side.plan
            budget = ResourceBudget(plan.execution.memory_budget_bytes, plan.execution.spool_quota_bytes)
            reader = DirectFrameExport(side.direct.files, side.direct.file_merge, plan.outputs.can_frames.spec, [], budget,
                                       source=side.name, device_label=plan.metadata.get('device_label', 'pending'),
                                       check_cancel=check_cancel, processes=plan.execution.process_count, channels=side.states)
            readers.append(reader)
            groups.append(reader.read_groups())
            # 按文件里记录的时间比（分析时间加各文件的固定差）：ASC按相对时间读、BLF按时间戳读时两者的分析时间不在同一种时间上。
            side.files = [{'path': spec.path, 'frames': 0, 'first_ns': None, 'last_ns': None, 'shift_ns': shift, 'dated': dated}
                          for spec, (shift, dated) in zip(side.direct.files, reader.file_clocks())]
        _check_dates(sides, rule)
        # 一边以后交来的帧，记录时间不早于“分析时间下界＋这一边最小的固定差”。
        least = [min((item['shift_ns'] for item in side.files), default=0) for side in sides]
        done, reach, taken = [False, False], [None, None], [0, 0]
        while not all(done):
            # 选落后的一边：还没读过的边优先；按时间比看已读到的时间，只比内容看已读的帧数。
            open_sides = [k for k in (0, 1) if not done[k]]
            if rule.by_time:
                index = min(open_sides, key=lambda k: (reach[k] is not None, reach[k] or 0))
            else:
                index = min(open_sides, key=lambda k: taken[k])
            try:
                pieces, order, horizon = next(groups[index])
            except StopIteration:
                done[index] = True
                comparer.close_side(index)
                continue
            except DirectExportUnsupported as error:
                raise ValueError('Comparison failed: the content of a file is not supported (' + str(error) + ')') from error
            parts = []
            for source, batch, keys, start in pieces:
                info = sides[index].files[source.index]
                shift = info['shift_ns']
                inside = np.ones(keys.size, dtype=bool)
                if segment is not None:
                    # 只比一段时间：两端与帧都用文件里记录的时刻比，两边一份ASC、一份BLF时也对得上（两者的分析时间不是同一种时间）。
                    # 两端与这个文件一个有日期、一个没有，或来源是原始报文CSV时，记录的时刻没法比，仍按分析时间比。
                    recorded = segment.dated is not None and segment.dated == info['dated']
                    times, limits = (keys + shift, (segment.start_ns, segment.stop_ns)) if recorded else (keys, (segment.lower_ns, segment.upper_ns))
                    if limits[0] is not None:
                        inside &= times >= limits[0]
                    if limits[1] is not None:
                        inside &= times < limits[1]
                part = FrameSet.from_batch(batch, keys + shift, source.index, start, rule)
                parts.append(part if inside.all() else part.take(inside))
            frames = FrameSet.concatenate(parts)
            if order is not None and len(parts) > 1:
                frames = FrameSet.concatenate(parts).take(np.argsort(frames.time, kind='stable'))
            _record_files(sides[index], frames)
            taken[index] += len(frames)
            reach[index] = horizon + least[index]
            comparer.add(index, frames, reach[index])
        comparer.finish()
    finally:
        for reader in readers:
            reader.close()


def _record_files(side: _Side, frames: 'FrameSet') -> None:
    """累计一边各文件参与比较的帧数与首末帧的记录时间（只比一段时间时frames已只含段内的帧）。

    参数: side (_Side): 这一边；frames (FrameSet): 刚读到的一组帧。返回: None。异常: 无。
    """
    import numpy as np
    for file in np.unique(frames.file).tolist():
        times = frames.time[frames.file == file]
        info = side.files[file]
        info['frames'] += int(times.size)
        info['first_ns'] = int(times.min()) if info['first_ns'] is None else min(info['first_ns'], int(times.min()))
        info['last_ns'] = int(times.max()) if info['last_ns'] is None else max(info['last_ns'], int(times.max()))


def _check_dates(sides: tuple, rule: 'CompareRule') -> None:
    """按时间比时，一边有日期、另一边没有，时间就没法比：报错并说明怎么办。

    参数: sides (tuple): 两边的_Side（各文件的日期参照已填好）；rule (CompareRule): 比较口径，只比内容时不检查。返回: None。异常: PlanValidationError（英文，属于设置问题，命令行退出码2）。
    看各文件的日期参照（打开文件时已读到），在读报文之前判断。
    """
    if not rule.by_time:
        return
    dated = [{item['dated'] for item in side.files if item['dated'] is not None} for side in sides]
    if all(dated) and (True in dated[0]) != (True in dated[1]):
        with_date = sides[0].name if True in dated[0] else sides[1].name
        without = sides[1].name if with_date == sides[0].name else sides[0].name
        raise PlanValidationError(f'{without} input', f'{with_date} has dates and {without} does not, so their times cannot be compared',
                                  hint=f'compare with --ignore time, or give the files of {without} their recording start '
                                       '(start in the paths items of a comparison config file)')


def _details(request: _Request, sides: tuple, rule: 'CompareRule', sink: 'DifferenceSink', created: datetime,
             bounds: tuple = (None, None)) -> dict:
    """整理比对的全部内容（供报告、屏幕与程序读）。

    参数: request (_Request): 比对请求；sides (tuple): 两边的_Side；rule (CompareRule): 比较口径；sink (DifferenceSink): 比对结果的汇总；
        created (datetime): 本次开始的时刻；bounds (tuple): 只比的那段时间（分析时间纳秒，起点或None、终点或None）。返回: dict。异常: 无。
    """
    from .results.frame_compare import time_offset_hint
    document = {
        'kind': 'chronaxis-can-compare', 'created': created.isoformat(timespec='seconds'),
        'device_label': sides[0].plan.metadata.get('device_label', 'pending'), 'inputs': list(request.inputs),
        'identical': sink.identical, 'counts': dict(sink.counts),
        'rule': {'tolerance_ns': rule.tolerance_ns, 'window_ns': rule.window_ns, 'ignore': sorted(rule.ignore)},
        'sides': [{'name': side.name, 'frames': sink.frames[k], 'file_merge_notes': list(side.notes),
                   'files': [dict(item, path=str(item['path'])) for item in side.files]} for k, side in enumerate(sides)],
        'messages': [{'channel': key[0], 'id': key[1], 'kind': key[2], 'a_frames': value[0], 'b_frames': value[1],
                      'only_a': value[2], 'only_b': value[3], 'content': value[4], 'time': value[5]}
                     for key, value in sorted(sink.messages.items())],
        'differences': sink.details,
    }
    if request.range is not None:
        document['range'] = {'start': request.range.start, 'end': request.range.end, 'lower_ns': bounds[0], 'upper_ns': bounds[1]}
    if request.filter:
        document['filter'] = _filter_text(request.filter)
    offset = time_offset_hint(sink) if rule.by_time else None
    if offset is not None:
        document['hint_offset_ns'] = offset
    elif rule.by_time and sink.counts['same'] == 0 and all(sink.frames):
        firsts = [min((item['first_ns'] for item in side.files if item['first_ns'] is not None), default=None) for side in sides]
        if None not in firsts:
            document['first_frame_gap_ns'] = firsts[1] - firsts[0]
    return document


def _filter_text(record: dict) -> str:
    """把筛选条件写成一句英文。参数: record (dict)：ids、exclude_ids、channels（写了的项）。返回: str。异常: 无。"""
    labels = (('ids', 'IDs'), ('exclude_ids', 'excluded IDs'), ('channels', 'channels'))
    return '; '.join(f'{label} ' + ', '.join(str(value) for value in record[key]) for key, label in labels if key in record)


# ---- 给人看的文字 ----

TABLE_COLUMNS = ('number', 'difference', 'time A', 'time B', 'file A', 'frame A', 'file B', 'frame B', 'channel', 'id', 'type',
                 'dlc A', 'dlc B', 'data A', 'data B', 'direction A', 'direction B', 'B minus A (s)')  # 全部差异表的列。
_LABEL = len('different content') + 2  # 报告与屏幕上各行标签对齐到同一列。


def id_text(ident: int) -> str:
    """报文ID的写法。参数: ident (int)：ID，扩展帧带EXTENDED_BIT，错误帧为-1。返回: 例如'0x1E5'、'0x18FF0001 ext'、'-'。异常: 无。"""
    from .results.direct_frames import EXTENDED_BIT
    if ident < 0:
        return '-'
    if ident & EXTENDED_BIT:
        return f'0x{ident & 0x1FFFFFFF:X} ext'
    return f'0x{ident:X}'


def _side_time(sides: tuple, side: int, frame: dict) -> str:
    """一边一帧的显示时间：换回文件里记录的时钟；有日期写日期时间，没有写秒数。
    参数: sides (tuple): 两边的_Side或报告里两边的字典；side (int): 0为A、1为B；frame (dict): 明细里那一边的帧。返回: str。异常: 无。"""
    from .results.readable_text import time_text
    info = sides[side]['files'][frame['file']] if isinstance(sides[side], dict) else sides[side].files[frame['file']]
    return time_text(frame['time_ns'], bool(info['dated']))


def _file_name(sides: tuple, side: int, frame: dict) -> str:
    """一边一帧所在的文件名。参数: sides (tuple): 两边的_Side或报告里两边的字典；side (int): 0为A、1为B；frame (dict): 明细里那一边的帧。返回: 文件名（不含目录）。异常: 无。"""
    info = sides[side]['files'][frame['file']] if isinstance(sides[side], dict) else sides[side].files[frame['file']]
    return Path(info['path']).name


def _frame_words(frame: dict, kind: int) -> str:
    """一帧的内容写法：数据字节、远程帧或错误帧，发送方向时加Tx。参数: frame (dict): 明细里一边的帧；kind (int): 帧型。返回: str。异常: 无。"""
    from .results.direct_frames import KIND_ERROR, KIND_REMOTE
    if kind == KIND_ERROR:
        text = 'error frame'
    elif kind == KIND_REMOTE:
        text = f"remote, DLC {frame['dlc']}"
    else:
        text = frame['data'].hex(' ').upper() or 'no data'
    return text + (' Tx' if frame['tx'] else '')


def _difference_words(item: dict) -> str:
    """一处差异的说明。参数: item (dict)：DifferenceSink的明细。返回: str。异常: 无。
    内容不同时写出两边不同的地方（第几个字节、DLC、方向）；时间不同时写B比A早或晚多少。"""
    from .results.frame_compare import CONTENT, TIME
    kind = item['message'][2]
    a, b = item['a'], item['b']
    if item['kind'] == TIME:
        delta = b['time_ns'] - a['time_ns']
        return f"B is {delta_text(abs(delta))} {'later' if delta > 0 else 'earlier'}"
    if item['kind'] == CONTENT:
        parts = []
        if a['dlc'] != b['dlc']:
            parts.append(f"DLC {a['dlc']} -> {b['dlc']}")
        changed = [str(k + 1) for k in range(max(len(a['data']), len(b['data'])))
                   if a['data'][k:k + 1] != b['data'][k:k + 1]]
        if changed:
            parts.append(f"{a['data'].hex(' ').upper()} -> {b['data'].hex(' ').upper()} (byte {', '.join(changed)})")
        if a['tx'] != b['tx']:
            parts.append(f"{'Tx' if a['tx'] else 'Rx'} -> {'Tx' if b['tx'] else 'Rx'}")
        if a['fd'] != b['fd']:
            parts.append('FD flags differ')
        if a['channel'] != b['channel']:
            parts.append(f"channel {a['channel']} -> {b['channel']}")
        return '; '.join(parts) or 'content differs'
    return _frame_words(a or b, kind)


def difference_rows(document: dict) -> 'Iterator':
    """逐处给出留下的差异明细，文本报告、屏幕与HTML报告共用。

    参数: document (dict): 比对的全部内容（取differences与sides）。
    返回: 迭代器，每项为文字元组：序号、差异的类别、时间、A边与B边的“文件名 #第几帧”、通道、报文ID（不是数据帧时带帧型）、说明。异常: 无。
    """
    from .results.direct_frames import KIND_DATA
    from .results.frame_compare import KIND_WORDS
    sides = document['sides']
    for number, item in enumerate(document['differences'], 1):
        a, b = item['a'], item['b']
        time = _side_time(sides, 0, a) if a else _side_time(sides, 1, b)
        where_a = f"{_file_name(sides, 0, a)} #{a['ordinal']:,}" if a else '-'
        where_b = f"{_file_name(sides, 1, b)} #{b['ordinal']:,}" if b else '-'
        channel, ident, kind = item['message']
        label = id_text(ident) + ('' if kind == KIND_DATA else f" {KIND_WORDS.get(kind, '')}")
        yield str(number), item['kind'], time, where_a, where_b, str(channel), label, _difference_words(item)


def _difference_lines(document: dict, limit: int) -> list:
    """差异明细的各行（对齐成列）。参数: document (dict): 比对的全部内容（取differences与sides）；limit (int): 最多几处。返回: 行列表。异常: 无。"""
    from itertools import islice
    from .results.readable_text import pad
    rows = list(islice(difference_rows(document), limit))
    if not rows:
        return []
    head = ('#', 'Difference', 'Time', 'A (file #frame)', 'B (file #frame)', 'Ch', 'ID', 'Details')
    widths = [max(len(head[k]), *(len(row[k]) for row in rows)) for k in range(len(head) - 1)]
    lines = ['  ' + '  '.join(pad(head[k], widths[k]) for k in range(len(widths))) + '  ' + head[-1]]
    lines += ['  ' + '  '.join(pad(row[k], widths[k]) for k in range(len(widths))) + '  ' + row[-1] for row in rows]
    return lines


def _result_words(document: dict) -> str:
    """结论的一句话。参数: document (dict): 比对的全部内容（_details的结果）。返回: 例如'identical'或'different: 1 only in A, 2 different content'。异常: 无。"""
    from .results.frame_compare import DIFFERENCE_KINDS
    counts = document['counts']
    if document['identical']:
        return 'identical'
    return 'different: ' + ', '.join(f'{counts[kind]:,} {kind}' for kind in DIFFERENCE_KINDS if counts[kind])


def delta_text(value_ns: int) -> str:
    """把时间差写成好读的写法：不到1毫秒写us、不到1秒写ms（3位小数），否则写s（6位小数）。
    参数: value_ns (int)：非负纳秒。返回: 例如'0.500 us'、'5.000 ms'、'1.250000 s'。异常: 无。"""
    if value_ns < 10**6:
        return f'{value_ns / 10**3:.3f} us'
    if value_ns < 10**9:
        return f'{value_ns / 10**6:.3f} ms'
    return f'{value_ns / 10**9:.6f} s'


def shift_text(value_ns: int) -> str:
    """把时间差写成--time-shift能直接用的写法（数字紧跟单位s，去掉多余的0）。参数: value_ns (int): 时间差（纳秒，可为负）。返回: 例如'-0.35s'。异常: 无。"""
    from decimal import Decimal
    return format(Decimal(value_ns).scaleb(-9).normalize(), 'f') + 's'


def duration_text(value_ns: int) -> str:
    """把时长写成最顺手的单位：整秒写s、整毫秒写ms、整微秒写us，否则写ns。参数: value_ns (int): 非负时长（纳秒）。返回: 例如'1 us'、'50 ms'。异常: 无。"""
    for unit, size in (('s', 10**9), ('ms', 10**6), ('us', 10**3)):
        if value_ns % size == 0:
            return f'{value_ns // size} {unit}'
    return f'{value_ns} ns'


def _rule_lines(document: dict) -> list:
    """比较口径的几行。参数: document (dict): 比对的全部内容（取rule、range、filter）。返回: [(标签, 值)]。异常: 无。"""
    rule = document['rule']
    ignored = set(rule['ignore'])
    items = [item for item in ('channel', 'ID', 'frame type', 'DLC', 'data', 'direction')
             if not (item == 'channel' and 'channel' in ignored) and not (item == 'direction' and 'direction' in ignored)]
    compared = ', '.join(items) + ('' if not ignored - {'time'} else ' (not compared: ' + ', '.join(sorted(ignored - {'time'})) + ')')
    duration = duration_text
    if 'time' in ignored:
        time = 'not compared: frames of each message are lined up in order'
    else:
        time = (f"same time when A and B differ by up to {duration(rule['tolerance_ns'])}; "
                f"different time up to {duration(rule['window_ns'])}")
    rows = [('compared', compared), ('time', time)]
    if 'range' in document:
        rows.append(('range', f"{document['range']['start'] or ''} ~ {document['range']['end'] or ''}".strip()))
    if 'filter' in document:
        rows.append(('filter', document['filter']))
    return rows


def _hint(document: dict) -> 'str | None':
    """时钟不同的提示。参数: document (dict): 比对的全部内容（取hint_offset_ns或first_frame_gap_ns与两边的名字）。返回: 一句英文或None。异常: 无。"""
    sides = document['sides']
    if 'hint_offset_ns' in document:
        offset = document['hint_offset_ns']
        word = 'later' if offset > 0 else 'earlier'
        return (f"most differences are time differences of about {delta_text(abs(offset))}: {sides[1]['name']} is "
                f"{word} than {sides[0]['name']}; if the two loggers' clocks differ, compare again with "
                f"--time-shift FILE={shift_text(-offset)} for the files of {sides[1]['name']}")
    if 'first_frame_gap_ns' in document:
        gap = document['first_frame_gap_ns']
        word = 'after' if gap >= 0 else 'before'
        return (f"no frame matched; the first frame of {sides[1]['name']} is {delta_text(abs(gap))} {word} the first frame of "
                f"{sides[0]['name']}; if the clocks differ, try --time-shift FILE={shift_text(-gap)}, or compare with --ignore time")
    return None


def _side_lines(document: dict, width: int) -> list:
    """两边的文件：每边一行总数，每个文件一行帧数与首末帧时间。参数: document (dict): 比对的全部内容（取sides）；width (int): 标签列宽。返回: 行列表。异常: 无。"""
    from .results.readable_text import count_text, display_width, label_lines, pad, time_text
    lines = []
    for label, side in zip(('A', 'B'), document['sides']):
        files = side['files']
        counted = f"{len(files)} file{'s' if len(files) != 1 else ''}, {count_text(side['frames'])} frames"
        # 命令行时两边的名字就是A、B，不再重复写；配置文件里起了名字时写“名字 (几个文件, 多少帧)”。
        title = counted if side['name'] == label else f"{side['name']} ({counted})"
        lines += label_lines([(label, title)], width=width)
        name_width = max(display_width(Path(item['path']).name) for item in files)
        frame_width = max(len(count_text(item['frames'])) for item in files)
        for item in files:
            dated = bool(item['dated'])
            start = time_text(item['first_ns'], dated) if item['first_ns'] is not None else ''
            end = time_text(item['last_ns'], dated) if item['last_ns'] is not None else ''
            if dated and start and end and start[:10] == end[:10]:
                end = end[11:]
            span = f'{start} ~ {end}' if start else ''
            lines.append(f"  {pad(Path(item['path']).name, name_width)}  {count_text(item['frames']).rjust(frame_width)} frames  {span}".rstrip())
        lines += label_lines([('note', side['file_merge_notes'])], indent=2, width=width - 2)
    return lines


def message_rows(document: dict) -> list:
    """按报文的统计，只列有差异的报文，文本报告与HTML报告共用。

    参数: document (dict): 比对的全部内容（取messages）。
    返回: 各行的文字元组：通道、报文ID、帧型、A与B的帧数、只有A有、只有B有、内容不同、时间不同。异常: 无。
    """
    from .results.frame_compare import KIND_WORDS
    from .results.readable_text import count_text
    return [(str(item['channel']), id_text(item['id']), KIND_WORDS.get(item['kind'], ''))
            + tuple(count_text(item[key]) for key in ('a_frames', 'b_frames', 'only_a', 'only_b', 'content', 'time'))
            for item in document['messages'] if item['only_a'] or item['only_b'] or item['content'] or item['time']]


def _message_lines(document: dict) -> list:
    """按报文的统计，对齐成列。参数: document (dict): 比对的全部内容（取messages）。返回: 行列表；没有差异时为空。异常: 无。"""
    table = message_rows(document)
    if not table:
        return []
    head = ('Channel', 'ID', 'Type', 'A frames', 'B frames', 'Only A', 'Only B', 'Content', 'Time')
    widths = [max(len(head[k]), *(len(row[k]) for row in table)) for k in range(len(head))]
    align = lambda row: '  ' + '  '.join(row[k].ljust(widths[k]) if k < 3 else row[k].rjust(widths[k]) for k in range(len(row)))
    return [align(head)] + [align(row) for row in table]


def report_text(document: dict) -> str:
    """比对报告的全文（纯文本、英文）。

    参数: document (dict)：_details的结果。返回: 多行文本，以换行结尾。异常: 无。
    写法: 每行一项，标签对齐；时间写文件里记录的日期时间（没有日期写秒数）；计数千位分隔。依次为生成时间与设备、结论、
        比较口径、提示、两边的文件、各类计数、按报文的统计、差异明细（前1000处）。
    """
    from .results.frame_compare import DETAIL_LIMIT, DIFFERENCE_KINDS
    from .results.readable_text import count_text, label_lines
    created = document['created']
    created = created[:10] + ' ' + created[11:19] + (' ' + created[19:] if len(created) > 19 else '')
    device = document['device_label'] if document['device_label'] != 'pending' else None
    lines = ['Chronaxis frame comparison']
    lines += label_lines([('created', created), ('device', device), ('input', list(document['inputs']))], width=_LABEL)
    lines.append('')
    lines += label_lines([('result', _result_words(document))] + _rule_lines(document) + [('hint', _hint(document))], width=_LABEL)
    lines.append('')
    lines += _side_lines(document, _LABEL)
    lines.append('')
    counts = document['counts']
    lines += label_lines([('same', f"{count_text(counts['same'])} frame pairs")]
                         + [(kind, count_text(counts[kind])) for kind in DIFFERENCE_KINDS], width=_LABEL)
    messages = _message_lines(document)
    if messages:
        lines += ['', 'By message (only messages with differences)'] + messages
    total = sum(counts[kind] for kind in DIFFERENCE_KINDS)
    if total:
        shown = min(total, DETAIL_LIMIT)
        title = f'Differences ({count_text(total)})' if shown == total else \
            f'Differences (first {count_text(shown)} of {count_text(total)}; write --differences-csv for all of them)'
        lines += ['', title] + _difference_lines(document, DETAIL_LIMIT)
    return '\n'.join(lines) + '\n'


def summary_text(document: dict, report: 'Path | None', table: 'Path | None', page: 'Path | None' = None) -> str:
    """命令行结束时打印的文本。参数: document (dict): 比对的全部内容；report (Path | None): 比对报告；table (Path | None): 全部差异表；
        page (Path | None): HTML报告，没有写时为None，不显示这一行。
    返回: 多行文本：结论、口径、提示、两边的文件、各类计数、前20处差异与写出的文件。异常: 无。"""
    from .results.frame_compare import DIFFERENCE_KINDS
    from .results.readable_text import count_text, label_lines
    lines = label_lines([('result', _result_words(document))] + _rule_lines(document) + [('hint', _hint(document))], width=_LABEL)
    lines += _side_lines(document, _LABEL)
    counts = document['counts']
    lines += label_lines([('same', f"{count_text(counts['same'])} frame pairs")]
                         + [(kind, count_text(counts[kind])) for kind in DIFFERENCE_KINDS if counts[kind]], width=_LABEL)
    total = sum(counts[kind] for kind in DIFFERENCE_KINDS)
    if total:
        lines += _difference_lines(document, SCREEN_DIFFERENCES)
        if total > SCREEN_DIFFERENCES:
            lines.append(f'  ... {count_text(total - SCREEN_DIFFERENCES)} more'
                         + ('; see the report' if report else '; write --output to get the report'))
    lines += label_lines([('report', str(report) if report else None), ('html report', str(page) if page else None),
                          ('table', str(table) if table else None)], width=_LABEL)
    return '\n'.join(lines)


def _table_row(number: int, item: dict, sides: tuple) -> list:
    """全部差异表的一行。参数: number (int)：序号；item (dict)：明细；sides (tuple)：两边的_Side。返回: 与TABLE_COLUMNS对应的列表。
    异常: 无。"""
    from .results.frame_compare import KIND_WORDS
    from .sources.file_follow import seconds_text
    a, b = item['a'], item['b']
    channel, ident, kind = item['message']
    delta = seconds_text(b['time_ns'] - a['time_ns']).lstrip('+').replace(' s', '') if a and b else ''
    return [number, item['kind'], _side_time(sides, 0, a) if a else '', _side_time(sides, 1, b) if b else '',
            _file_name(sides, 0, a) if a else '', a['ordinal'] if a else '', _file_name(sides, 1, b) if b else '',
            b['ordinal'] if b else '', channel, id_text(ident), KIND_WORDS.get(kind, ''),
            a['dlc'] if a else '', b['dlc'] if b else '', a['data'].hex(' ').upper() if a else '', b['data'].hex(' ').upper() if b else '',
            ('Tx' if a['tx'] else 'Rx') if a else '', ('Tx' if b['tx'] else 'Rx') if b else '', delta]


def json_summary(result: CompareResult) -> str:
    """命令行--json时打印的一行JSON。参数: result (CompareResult): 比对的结果。返回: str。异常: 无。
    数据字节写成十六进制文字，文件写成路径文字，其余与details相同；写了HTML报告时另有html_report。"""
    def plain(value: object) -> object:
        """把bytes、Path换成文字。参数: value (object): 明细里的任意值（可嵌套dict、list）。返回: 可写成JSON的值。异常: 无。"""
        if isinstance(value, bytes):
            return value.hex(' ').upper()
        if isinstance(value, Path):
            return str(value)
        if isinstance(value, dict):
            return {key: plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [plain(item) for item in value]
        return value
    summary = dict(status='completed', identical=result.identical, counts=result.counts,
                   report=str(result.report) if result.report else None,
                   **({'html_report': str(result.html_report)} if result.html_report else {}),
                   differences=str(result.differences) if result.differences else None, details=plain(result.details))
    return json.dumps(summary, ensure_ascii=False)
