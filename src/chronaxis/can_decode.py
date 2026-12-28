"""解码后的值导出为CSV或MF4（CAN-TOOLS-03，BL-18；MF4-01/D1）：`chronaxis can decode`命令与`decode_can_files`函数。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节，决定见Docs/Decisions/CAN-TOOLS-03.md第1至9、16、17、23至26项。

做什么: 读一组ASC、BLF、MF4或原始报文CSV文件，按DBC（或位段）把报文解出来，全部报文写进一个CSV：每个信号固定占“时间（秒）、数值”两列，
    第几行就是这个信号的第几次取值；另写说明表<name>_signals.csv与给人看的记录decode_record_<时间>.txt。不分析、不改报文。
    outputs里改写decoded_mf4时写成一个MF4文件：同一报文的信号共用一条时间轴，存原始码与换算，单位与取值表都在文件里，所以没有说明表。
输入: 一个解码导出配置文件（.yaml/.yml/.json），写法是转换配置的写法，outputs里写decoded_csv：
    - sources：恰好一个来源；paths、文件项里的offset、start、channel_map、time_shift，file_merge，原始报文CSV的列映射，与转换配置相同；
      dbc_by_channel给各通道的DBC（可写几个通道，键是改号以后的通道；只用位段信号时可以不写）。
    - outputs.decoded_csv：name（输出文件名，省略时用第一个输入文件的名字）、messages（这些报文的全部信号）、signals（另外只导出某几个
      信号：DBC信号写frame_id与signal，位段信号写name、frame_id、bits，可写channel、unit；bits的byte_count超过8（最多64）时，
      取值写成帧里先后的一串字节，如04 05 06）、values（physical、choices、raw）、
      datetime（true时每个信号另加一列日期时间）、filter（按ID与通道筛选，写法与转换配置outputs.can_frames.filter相同）。
      messages与signals都省略时导出DBC里定义、文件里出现过的全部报文的全部信号。
    - ranges：最多一段（start、end，写法与转换配置相同，不写段名）；execution.process_count；metadata。
    也可以在Python里直接给参数（与配置文件一一对应，见decode_can_files）。
    - outputs.decoded_mf4：与decoded_csv相同，只是没有values与datetime（MF4里物理值、文字、原始码、开始时刻都有）。
输出: 结果目录里的<name>.csv（超过Excel上限时自动分成几个文件）、<name>_signals.csv，或<name>.mf4；以及decode_record_<时间>.txt；
    默认另写一份HTML报告decode_report_<时间>.html（HTML-REPORT-01，见report.decode_page）。已有同名文件时报错，不覆盖。
流程:
    1. 读配置并检查（一份配置只写一种输出：写了can_frames时提示改用chronaxis can convert），加载DBC，查出要导出的信号；
    2. 与转换命令相同地建立只读计划、定下文件接法、换算截取的时间段；
    3. 由results.decoded_csv读帧、解码、写出：CSV分两步（先暂存，再按行块写表），MF4边读边写（results.decoded_mf4）。
依赖: 读帧复用比对用的只读入口（results.direct_frame_export.DirectFrameExport.read_groups）；信号位置由planning.frame_signals查出。
约束: 不读写RefProjects；不覆盖、不删除用户已有文件；暂存是本次自有的，正常结束与失败时都清理。
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .planning.checks import PlanValidationError
from .sources.frame_kinds import LOG_SUFFIXES

RECORD_PREFIX = 'decode_record_'  # 记录文件名的前缀，后接本次时间后缀。
SIGNALS_SUFFIX = '_signals.csv'  # 说明表的文件名是<name>加这个后缀（决定第29项）。
SHOWN = 8  # 屏幕摘要里按报文列出的清单最多写几项，其余写个数并指向记录文件（决定第31项）。
VALUES = ('physical', 'choices', 'raw')  # values的三种写法：物理值、取值表文字、原始码。
_DECODED_KEYS = ('name', 'messages', 'signals', 'values', 'datetime', 'filter')  # outputs.decoded_csv可写的项。
_CSV_ONLY = ('values', 'datetime')  # 其中decoded_mf4没有的项。
_BITS_KEYS = ('channel', 'frame_id', 'bits', 'is_extended', 'is_fd')  # 位段信号里交给信号定位的键（另有name、unit）。
_DBC_KEYS = ('channel', 'frame_id', 'signal', 'is_extended', 'is_fd')  # DBC信号可写的键。
_SOURCE_NAME = 'can'  # 来源没写名字时用这个名字（只出现在记录里）。
# Python参数输入时，把配置字段位置换成参数名。
_PARAMETER_PATHS = (('$.outputs.decoded_csv.filter.ids', 'ids'), ('$.outputs.decoded_csv.filter.exclude_ids', 'exclude_ids'),
                    ('$.outputs.decoded_csv.filter.channels', 'channels'), ('$.outputs.can_frames.filter.ids', 'ids'),
                    ('$.outputs.can_frames.filter.exclude_ids', 'exclude_ids'), ('$.outputs.can_frames.filter.channels', 'channels'),
                    ('$.outputs.decoded_mf4.filter.ids', 'ids'), ('$.outputs.decoded_mf4.filter.exclude_ids', 'exclude_ids'),
                    ('$.outputs.decoded_mf4.filter.channels', 'channels'), ('$.outputs.decoded_mf4', None),
                    ('$.outputs.decoded_csv', None), ('$.sources[0].dbc_by_channel', 'dbc_by_channel'),
                    ('$.sources[0].file_merge', 'file_merge'), ('$.ranges', 'ranges'), ('$.execution.process_count', 'process_count'),
                    ('$.sources[0]', 'inputs'))


@dataclass(frozen=True)
class DecodeResult:
    """一次解码导出的结果。

    tables为写出的数值表（绝对路径，按文件名排序；没分文件时只有一个<name>.csv），写MF4时为<name>.mf4；signals为说明表<name>_signals.csv，
    写MF4时没有，为None；record为记录文件；
    details为记录的内容（字典，供程序读；时间为纳秒整数），文本记录由它排版而成；html_report为HTML报告，没有写时为None。
    """

    tables: tuple  # 写出的数值文件（Path），按文件名排序；CSV没有超过Excel上限时只有<name>.csv一个，MF4总是<name>.mf4一个。
    signals: 'Path | None'  # 说明表<name>_signals.csv的绝对路径：每个信号一行，含单位、系数、偏移、范围、取值表、取值次数与所在文件；写MF4时为None。
    record: Path  # 记录“decode_record_<时间后缀>.txt”（给人看的文本）的绝对路径。
    details: dict  # 记录的内容：输入、输出文件（各自的行数、列数、字节数、起止时间；MF4为组数与记录数）、各项帧数（读到、解码、DBC里没有、通道没有DBC、比DBC短、多路页不在DBC里等）、暂存用量；时间为纳秒整数。
    html_report: 'Path | None' = None  # HTML报告“decode_report_<时间后缀>.html”的绝对路径，时间后缀与记录相同；没有写报告时为None。


@dataclass(frozen=True)
class SignalChoice:
    """signals里的一项：一个DBC信号或位段信号，查出了位置。"""

    where: str  # 这一项在配置里的位置，例如'$.outputs.decoded_csv.signals[1]'。
    field: 'SignalField'  # 查到的信号位置（planning.frame_signals.SignalField）。
    name: 'str | None'  # 位段信号的名字（表头用）；DBC信号为None（表头用DBC里的信号名）。
    unit: 'str | None'  # 位段信号写的单位；DBC信号与没写时为None（DBC信号的单位取DBC）。


@dataclass(frozen=True)
class DecodeChoice:
    """要导出哪些信号、怎样写。

    messages与signals都为空时every为True：导出DBC里定义、文件里出现过的全部报文的全部信号。
    """

    messages: tuple  # messages里每个报文ID在各通道DBC里的定义：((通道, DbcFile, cantools报文), ...)，按写的先后。
    signals: tuple  # SignalChoice元组，按写的先后。
    every: bool  # True表示messages与signals都省略，导出全部报文。
    values: str  # 'physical'、'choices'或'raw'。
    datetime: bool  # True时每个信号另加一列日期时间。


@dataclass(frozen=True)
class _Request:
    """整理后的解码导出请求。"""

    config: dict  # 交给AnalysisPlan.from_dict的只读配置（写成CSV只是为了让每帧都带帧字段，实际不写报文文件；没有DBC）。
    base: Path  # 相对路径的基准目录：Python参数时为当前目录，配置文件时为它所在的目录。
    output: Path  # 结果目录的绝对路径。
    name: 'str | None'  # 用户写的输出文件名（不含扩展名）；None表示用第一个输入文件的名字。
    range: 'RangeRequest | None'  # 截取的时间段（can_convert_ranges.RangeRequest）；不截取时为None。
    from_file: bool  # True表示请求来自配置文件，报错位置写配置字段；False写参数名。
    inputs: tuple  # 用户原样给的输入文字，写进记录。
    options: 'FileOptions | None'  # 逐文件的通道改号与时间挪动；都没写时为None。
    dbcs: 'DbcChannels'  # 各通道的DBC。
    choice: DecodeChoice  # 要导出的信号与写法。
    format: str = 'csv'  # 写成什么：'csv'或'mf4'。


def decode_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *,
                     dbc_by_channel: 'dict | None' = None, name: 'str | None' = None,
                     messages: 'list[str | int] | None' = None, signals: 'list[dict] | None' = None,
                     values: 'str | None' = None, datetime: 'bool | None' = None, ranges: 'list[str | dict] | None' = None,
                     ids: 'list[str | int] | None' = None, exclude_ids: 'list[str | int] | None' = None,
                     channels: 'list[int | str] | None' = None, file_merge: 'str | None' = None,
                     channel_map: 'dict | list[str] | None' = None, time_shift: 'dict | list[str] | None' = None,
                     process_count: 'int | None' = None, check_cancel: 'Callable[[], None] | None' = None,
                     format: 'str | None' = None, report: bool = True) -> DecodeResult:
    """把报文文件按DBC或位段解码，全部报文的信号写进一个CSV（每个信号一对“时间、数值”列），另写说明表与记录；也可以写成一个MF4文件。

    参数:
        inputs (str | Path | list): 一个解码导出配置文件（.yaml/.yml/.json），这时其余内容都写在配置里，这里不能再给；
            或输入的ASC、BLF、MF4文件、目录、通配符（原始报文CSV要写列映射，只能用配置文件）。
        output (str | Path): 结果目录，不存在时新建；已有同名文件时报错，不覆盖。
        dbc_by_channel (dict | None): 各通道的DBC，例如{'1': 'car.dbc'}；通道是改号以后的通道，可写几个通道；只用位段信号时可省略。
        name (str | None): 输出文件名，不含扩展名；None时用第一个输入文件的名字。说明表写成<name>_signals.csv。
        messages (list[str | int] | None): 导出这些报文的全部信号，每项是一个报文ID（'0x1E5'或485）；None表示不按报文选。
        signals (list[dict] | None): 另外只导出某几个信号。DBC信号写{'frame_id': ..., 'signal': ...}；位段信号写
            {'name': ..., 'frame_id': ..., 'bits': {...}}，可写channel、unit；channel的省略规则与改写的field相同。bits的byte_count超过8
            （最多64）时取值写成一串字节，如'04 05 06'。
            messages与signals都为None时导出DBC里定义、文件里出现过的全部报文的全部信号。
        values (str | None): 'physical'物理值（None时用它）、'choices'有取值表的写取值表文字、'raw'原始码
            （数值列的表头末尾加raw，写回报文时由它认出原始码）。只用于CSV：MF4里几样都有。
        datetime (bool | None): True时每个信号另加一列日期时间（来源要有日期）；None或False只写秒数。只用于CSV：MF4文件里记着开始时刻。
        ranges (list | None): 截取的时间段，最多一段，写法与转换命令的ranges相同（文字“起点~终点”或含start、end的字典），不写段名。
        ids (list[str | int] | None): 只读这些报文ID，写法与转换命令的ids相同；None表示不按ID筛选。
        exclude_ids (list[str | int] | None): 不读这些报文ID；None表示不排除。
        channels (list[int | str] | None): 只读这些通道（从1起，按改号以后的通道）；None表示不按通道筛选。
        file_merge (str | None): 多个文件在时间上怎么接：'merge_by_time'（None时用它）、'strict_validation'或'move_to_follow'，与转换命令相同。
        channel_map (dict | list[str] | None): 给某个文件的报文改通道号，写法与转换命令的channel_map相同；None表示不改号。
        time_shift (dict | list[str] | None): 把某个文件的报文时间整体挪动，写法与转换命令的time_shift相同；None表示不挪动。
        process_count (int | None): 读ASC时最多用几个进程；None沿用配置（没有配置时为1）。
        check_cancel (Callable[[], None] | None): 可选的无参取消回调，读写中途调用，抛出异常即中止（暂存与已写的文件全部删除）。
        format (str | None): 写成什么：'csv'（None时用它）或'mf4'。MF4里同一报文的信号共用一条时间轴，存原始码与换算，单位与取值表也在文件里，没有说明表。
        report (bool): True（默认）时另写一份HTML报告decode_report_<时间后缀>.html，给人在浏览器里看；False时不写。解码失败时不写报告。
    返回: DecodeResult（数值表、说明表、记录与记录内容、HTML报告）。
    异常: PlanValidationError为参数或配置不对（一份配置写了两种输出、报文或信号不在DBC里、values不认识、位段信号没写名字或重名、
            来源没有日期却要datetime、结果目录已有同名文件等，写出前报出）；
        ValueError为截取的时间段里一帧都没有、选中的信号一次都没取到值，或来源内容不在直接读取支持的范围内；
        OSError为读写失败（写HTML报告失败时也一样）。任何异常传出前，本次的暂存与已写的文件都已删除。
    """
    clock = None
    if report:
        # 报告的代码只在要写时才加载；从这里开始计时，命令行与Python调用都算在内（HTML-REPORT-01）。
        from .report.common import TaskClock
        clock = TaskClock()
    request = _request(inputs, output, dict(dbc_by_channel=dbc_by_channel, name=name, messages=messages, signals=signals, values=values,
                                            datetime=datetime, ranges=ranges, ids=ids, exclude_ids=exclude_ids, channels=channels,
                                            file_merge=file_merge, channel_map=channel_map, time_shift=time_shift, format=format), process_count)
    plan, direct, segment, pairs = _prepare(request)
    name = _output_name(request, direct)
    from .results.decoded_csv import write_decoded
    return write_decoded(request, plan, direct, segment, name, pairs, check_cancel, clock=clock)


def _request(inputs: object, output: object, given: dict, process_count: 'int | None') -> _Request:
    """把参数或配置文件整理成_Request。

    参数: inputs (object): 输入文字或配置文件；output (object): 结果目录；given (dict): 其余Python参数（没给的为None）；
        process_count (int | None): 进程数上限。
    返回: _Request。
    异常: PlanValidationError为参数类型或写法不对、用配置文件时又给了别的参数、配置文件的内容不对。
    """
    from .can_convert import CONFIG_SUFFIXES
    items = [inputs] if isinstance(inputs, (str, Path)) else list(inputs) if isinstance(inputs, (list, tuple)) else None
    if not items or any(not isinstance(item, (str, Path)) for item in items):
        raise PlanValidationError('inputs', 'needs one decode config file, or at least one input file, folder or wildcard')
    if not isinstance(output, (str, Path)) or not str(output):
        raise PlanValidationError('--output', 'needs a result folder')
    if process_count is not None and (type(process_count) is not int or process_count < 1):
        raise PlanValidationError('--process-count', 'must be a positive integer')
    target = Path(output).absolute()
    texts = tuple(str(item) for item in items)
    if len(items) == 1 and Path(items[0]).suffix.lower() in CONFIG_SUFFIXES:
        # 配置文件：其余内容都写在配置里，避免两处说法。
        extra = [key for key, value in given.items() if value is not None]
        if extra:
            raise PlanValidationError(extra[0], 'With a decode config file, ' + ', '.join(extra) + ' must be written in the config file, not as arguments')
        return _from_file(Path(items[0]).absolute(), target, texts, process_count)
    return _from_arguments(items, target, texts, given, process_count)


def _from_arguments(items: list, output: Path, texts: tuple, given: dict, process_count: 'int | None') -> _Request:
    """Python参数输入：拼成与配置文件同样的内容再核对，报错位置换成参数名。

    参数: items (list): 输入的文件、目录或通配符；output (Path): 结果目录；texts (tuple): 原样输入文字；
        given (dict): 其余参数；process_count (int | None): 进程数上限。
    返回: _Request。异常: PlanValidationError（位置为参数名）。
    """
    from .planning.input_paths import expand_source_files
    try:
        files = expand_source_files({'paths': [str(item) for item in items]}, Path.cwd(), 'inputs')[0]
    except PlanValidationError as error:
        raise _renamed(error) from error
    if not {path.suffix.lower() for path in files} <= LOG_SUFFIXES:
        raise PlanValidationError('inputs', 'Python arguments only accept ASC, BLF and MF4 files; raw frame CSV needs a column mapping, so use a decode config file')
    source = dict(paths=[str(path) for path in files])
    for key in ('dbc_by_channel', 'file_merge'):
        if given[key] is not None:
            source[key] = given[key]
    decoded = {key: given[key] for key in ('name', 'messages', 'signals', 'values', 'datetime') if given[key] is not None}
    chosen = {key: given[key] for key in ('ids', 'exclude_ids', 'channels') if given[key] is not None}
    if chosen:
        decoded['filter'] = chosen
    from .planning.checks import choice_at
    kind = 'decoded_' + choice_at(given['format'] or 'csv', ('csv', 'mf4'), 'format')
    raw = dict(sources=[source], outputs={kind: decoded})
    if given['ranges'] is not None:
        raw['ranges'] = given['ranges']
    options = None
    if given['channel_map'] is not None or given['time_shift'] is not None:
        from .can_convert_files import file_options
        options = file_options(files, given['channel_map'], given['time_shift'])
    try:
        return _document(raw, Path.cwd(), output, texts, process_count, from_file=False, options=options)
    except PlanValidationError as error:
        raise _renamed(error) from error


def _renamed(error: PlanValidationError) -> PlanValidationError:
    """Python参数输入时，把报错里的配置字段位置换成参数名（例如$.outputs.decoded_csv.values→values）。

    参数: error (PlanValidationError): 核对报出的错误。返回: 新的PlanValidationError（单项）。异常: 无。
    """
    issue = error.diagnostics[0]
    path = issue.path
    for prefix, label in _PARAMETER_PATHS:
        if path == prefix or path.startswith(prefix + '.') or path.startswith(prefix + '['):
            # decoded_csv下面的项换成同名参数，例如$.outputs.decoded_csv.signals[0].bits→signals[0].bits。
            path = path[len(prefix) + 1:] if label is None and len(path) > len(prefix) else label or 'inputs'
            break
    return PlanValidationError(path, issue.message if len(error.diagnostics) == 1 else str(error), issue.code, hint=issue.hint)


def _from_file(path: Path, output: Path, texts: tuple, process_count: 'int | None') -> _Request:
    """读解码导出配置文件。

    参数: path (Path): 配置文件绝对路径；output (Path): 结果目录；texts (tuple): 原样输入文字；
        process_count (int | None): 命令行给的进程数，优先于配置里的execution.process_count。
    返回: _Request。
    异常: PlanValidationError为语法、结构或内容不对（位置为配置字段）；读文件失败时原因链里带OSError。
    """
    from .configuration import ConfigurationError, load_configuration
    from .planning.checks import configuration_error
    try:
        document = load_configuration(path)
    except ConfigurationError as error:
        raise configuration_error(error) from error
    return _document(document.data, path.parent, output, texts, process_count, from_file=True, options=None)


def _document(raw: object, base: Path, output: Path, texts: tuple, process_count: 'int | None', *, from_file: bool,
              options: 'FileOptions | None') -> _Request:
    """核对解码导出配置的内容（配置文件与Python参数共用）。

    参数:
        raw (object): 配置内容。
        base (Path): 相对路径的基准目录。
        output (Path): 结果目录。
        texts (tuple): 原样输入文字。
        process_count (int | None): 进程数上限，优先于配置里的execution.process_count。
        from_file (bool): True表示来自配置文件（逐文件的channel_map、time_shift写在paths的文件项里）。
        options (FileOptions | None): Python参数给的逐文件选项（配置文件时为None，由文件项取得）。
    返回: _Request。
    异常: PlanValidationError为结构或内容不对：有分析内容、来源不是恰好一个、一份配置写了两种输出、没写decoded_csv或decoded_mf4、
        其中的项不对、ranges超过一段或写了段名、DBC读不了、报文或信号查不到。
    检查的先后: 先查结构与各项放对了地方，再加载DBC，最后查要导出的报文与信号。
    """
    from .can_convert import _ANALYSIS_KEYS, _analysis_config
    from .can_convert_files import item_options, per_file_source
    from .can_convert_ranges import parse_range
    from .can_convert_signals import OUTPUT_KINDS, one_output
    from .planning.checks import object_at
    from .planning.frame_signals import load_dbc_channels
    if type(raw) is not dict:
        raise PlanValidationError('$', 'A decode config must be an object with at least sources and outputs')
    analysis = [key for key in raw if key in _ANALYSIS_KEYS]
    if analysis:
        raise PlanValidationError('$.' + analysis[0], 'A decode config has no analysis settings (' + ', '.join(analysis) + '); to analyse, use chronaxis run')
    if 'outputs' not in raw or (type(raw['outputs']) is dict and not set(raw['outputs']) & set(OUTPUT_KINDS)):
        # 没写outputs或其中没有输出：直接说明解码导出要写什么，不给通用的“缺少字段”。
        raise PlanValidationError('$.outputs.decoded_csv', 'chronaxis can decode needs outputs.decoded_csv or outputs.decoded_mf4, for example '
                                  'outputs: {decoded_csv: {name: decoded}}', 'missing_field')
    raw = object_at(raw, '$', ('sources', 'outputs'), ('ranges', 'execution', 'metadata'))
    sources = raw['sources']
    if type(sources) is not list or len(sources) != 1 or type(sources[0]) is not dict:
        raise PlanValidationError('$.sources', 'A decode config needs exactly one source (one set of frame files)')
    # dbc_by_channel由这里加载，不交给计划（只读计划不解码）；文件项里的channel_map、time_shift也先取下。
    source = dict(sources[0])
    dbc = source.pop('dbc_by_channel', None)
    if from_file:
        source, options = item_options(source, base, '$.sources[0]')
    if options is not None and any(item is not None for item in options.shifts):
        if source.get('source_type') not in (None, 'asc_or_blf', 'can_asc', 'can_mdf'):
            raise PlanValidationError('$.sources[0].source_type', 'time_shift needs source_type asc_or_blf, can_asc or can_mdf '
                                      '(leave source_type out and it is chosen for you)')
        source = per_file_source(source, len(options.shifts))
    # 一份配置只写一种输出（决定第23项）：只写了can_frames时提示改用chronaxis can convert。
    one_output(raw['outputs'], 'decode')
    kind = 'decoded_mf4' if type(raw['outputs']) is dict and 'decoded_mf4' in raw['outputs'] else 'decoded_csv'
    outputs, where = object_at(raw['outputs'], '$.outputs', (kind,), ()), '$.outputs.' + kind
    decoded = dict(object_at(outputs[kind], where, (), _DECODED_KEYS))
    extra = [key for key in _CSV_ONLY if kind == 'decoded_mf4' and key in decoded]
    if extra:
        raise PlanValidationError(f'{where}.{extra[0]}', 'an MF4 file keeps the raw codes, the physical values, the value texts and the start date together, so there is nothing to choose; '
                                  f'delete {extra[0]}, or write decoded_csv')
    entries = raw.get('ranges', [])
    if type(entries) is not list or len(entries) > 1:
        raise PlanValidationError('$.ranges', 'write at most one range with start and end; one decode writes one table')
    wanted = parse_range(entries[0], '$.ranges[0]') if entries else None
    if wanted is not None and wanted.name is not None:
        raise PlanValidationError('$.ranges[0].name', 'the decode range has no name; delete name')
    execution = object_at(raw.get('execution', {}), '$.execution', (), ('process_count',))
    count = process_count if process_count is not None else execution.get('process_count')
    name = _name_at(decoded['name'], where + '.name', kind[-3:]) if 'name' in decoded else None
    dbcs = load_dbc_channels(dbc, base, '$.sources[0].dbc_by_channel')
    choice = read_choice(decoded, dbcs, where)
    # 只读计划：写成CSV只是为了让每帧都带帧字段，实际不写报文文件；筛选条件照转换的写法交给计划核对。
    frames = dict(format='csv', name='decode', split=False)
    if 'filter' in decoded:
        # 先按这里的位置核对一遍（报错写用户写的位置），计划再按同一规则读一次。
        from .results.frame_filter import parse_frame_filter
        parse_frame_filter(decoded['filter'], where + '.filter')
        frames['filter'] = decoded['filter']
    source.setdefault('name', _SOURCE_NAME)
    config = dict(sources=[source], outputs=dict(can_frames=frames))
    if 'metadata' in raw:
        config['metadata'] = raw['metadata']
    return _Request(_analysis_config(config, count), base, output, name, wanted, from_file, texts, options, dbcs, choice, kind[-3:])


def _name_at(value: object, where: str, format: str) -> str:
    """核对输出文件名。

    参数: value (object): 配置里的name；where (str): 报错位置；format (str): 'csv'或'mf4'。
    返回: 不带扩展名的名字。
    异常: PlanValidationError为不合文件名规则（字符、占位符、扩展名与格式不符）。
    """
    from .results.frame_names import name_template
    try:
        text = name_template(value, format)
    except ValueError as error:
        raise PlanValidationError(where, str(error)) from error
    return text


def signals_file(name: str) -> str:
    """说明表的文件名。参数: name (str): 输出文件名（不带扩展名）。返回: 例如'all_signals.csv'。异常: 无。"""
    return name + SIGNALS_SUFFIX


def read_choice(decoded: dict, dbcs: 'DbcChannels', where: str) -> DecodeChoice:
    """核对messages、signals、values、datetime，查出要导出的报文与信号。

    参数: decoded (dict): decoded_csv或decoded_mf4的原对象（键已核对）；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。
    返回: DecodeChoice。
    异常: PlanValidationError为messages、signals不是非空列表；报文ID不在任何通道的DBC里（列出可选的报文）；
        DBC信号或位段写法不对、查不到（见planning.frame_signals.resolve_signal_field）；位段信号没写name、名字不合规则或重名；
        values不是physical、choices、raw之一；datetime不是true或false；要导出全部报文或写了messages却没有DBC。
    """
    from .planning.checks import choice_at
    values = choice_at(decoded.get('values', 'physical'), VALUES, where + '.values')
    stamp = decoded.get('datetime', False)
    if type(stamp) is not bool:
        raise PlanValidationError(where + '.datetime', 'must be true or false')
    messages = _messages(decoded['messages'], dbcs, where + '.messages') if 'messages' in decoded else ()
    signals = _signals(decoded['signals'], dbcs, where + '.signals') if 'signals' in decoded else ()
    every = 'messages' not in decoded and 'signals' not in decoded
    if every and not dbcs.files:
        # 没有DBC也没写位段信号：没有可以解码的东西。
        raise PlanValidationError('$.sources[0].dbc_by_channel', 'nothing to decode: the source has no dbc_by_channel and '
                                  f'{where[2:]} lists no bits signals', 'missing_field',
                                  hint=f'write dbc_by_channel, for example {{"1": vehicle.dbc}}, or list bits signals in {where[2:]}.signals')
    return DecodeChoice(messages, signals, every, values, stamp)


def _messages(value: object, dbcs: 'DbcChannels', where: str) -> tuple:
    """核对messages：每个报文ID在哪些通道的DBC里有定义。

    参数: value (object): 配置里messages的值；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。
    返回: ((通道, DbcFile, cantools报文), ...)，按写的先后，同一ID在各通道、各份定义各一项；重复写的ID只算一次。
    异常: PlanValidationError为不是非空列表、ID写法不对、来源没有DBC、ID不在任何通道的DBC里（提示里列出DBC里的报文）。
    """
    from .legacy.records import normalize_frame_id
    from .planning.frame_signals import _message_hint, frame_id_text
    if type(value) is not list or not value:
        raise PlanValidationError(where, "must be a list of frame IDs, for example ['0x1E5', '0x2AE']")
    if not dbcs.files:
        raise PlanValidationError(where, 'messages are looked up in a DBC, but the source has no dbc_by_channel', 'missing_field',
                                  hint='write dbc_by_channel in the source, for example {"1": vehicle.dbc}')
    result, seen = [], set()
    for index, item in enumerate(value):
        place = f'{where}[{index}]'
        try:
            frame_id = normalize_frame_id(item)
        except (TypeError, ValueError) as error:
            raise PlanValidationError(place, str(error)) from error
        found = [(dbc.channel, dbc, message) for dbc in dbcs.files for message in dbc.database.messages if message.frame_id == frame_id]
        if not found:
            names = '; '.join(f'channel {dbc.channel}: {dbc.path.name}' for dbc in dbcs.files)
            raise PlanValidationError(place, f'{frame_id_text(frame_id)} is not in the DBC of any channel ({names})', hint=_message_hint(dbcs.files[0]))
        for entry in found:
            key = (entry[0], id(entry[2]))
            if key not in seen:
                seen.add(key)
                result.append(entry)
    return tuple(result)


def bit_signal(item: dict, place: str, names: dict, dbcs: 'DbcChannels', extra: tuple = (), as_bytes: 'bool | None' = None) -> SignalChoice:
    """核对signals里按位定位的一项（解码导出，与改写的取值文件共用，CAN-TOOLS-04/A4）。

    参数: item (dict): 这一项，含bits；place (str): 它在配置里的位置；names (dict): 已用的名字（不分大小写）→位置，核对后加入这一项；
        dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道；extra (tuple): 另外允许写的键，由调用方自己核对（改写的取值文件为choices，解码导出没有）；
        as_bytes (bool | None): bits指的一段当作数还是字节串，见planning.frame_signals.resolve_signal_field；省略时超过8个字节的是字节串。
    返回: SignalChoice。异常: PlanValidationError为没写name、名字不合规则或已用过、键不对，或位置写法不对。
    写法与分析配置里定义位段信号相同：name必填（表头用），unit可写；valid_for、period这类分析用的项不收。
    """
    from .planning.checks import object_at, text_at
    from .planning.frame_signals import resolve_signal_field
    if 'name' not in item:
        raise PlanValidationError(place + '.name', 'a bits signal needs a name, which is used as its column header, for example '
                                  'name: coolant_temp gives the header coolant_temp(1,0x7E8,bits)', 'missing_field')
    item = object_at(item, place, ('name', 'frame_id', 'bits'), ('channel', 'unit', 'is_extended', 'is_fd', *extra))
    name = text_at(item['name'], place + '.name', identifier=True)
    if name.casefold() in names:
        raise PlanValidationError(place + '.name', f'bits signal name {name} is already used by {names[name.casefold()]}; give each bits signal its own name')
    names[name.casefold()] = place
    unit = text_at(item['unit'], place + '.unit') if 'unit' in item else None
    return SignalChoice(place, resolve_signal_field({key: item[key] for key in _BITS_KEYS if key in item}, dbcs, place, as_bytes), name, unit)


def _signals(value: object, dbcs: 'DbcChannels', where: str) -> tuple:
    """核对signals：每项是DBC信号或位段信号。

    参数: value (object): 配置里signals的值；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。
    返回: SignalChoice元组，按写的先后。
    异常: PlanValidationError为不是非空列表、某项不是对象、键不对、位段信号没写name或名字不合规则、位段信号重名、查不到信号。
    """
    from .planning.checks import object_at
    from .planning.frame_signals import resolve_signal_field
    if type(value) is not list or not value:
        raise PlanValidationError(where, 'must be a list of signals, for example [{frame_id: 0x1E5, signal: Mode}]')
    result, names = [], {}
    for index, item in enumerate(value):
        place = f'{where}[{index}]'
        if type(item) is dict and 'bits' in item:
            result.append(bit_signal(item, place, names, dbcs))
        else:
            # DBC信号：写法与改写的field相同。
            if type(item) is dict:
                item = object_at(item, place, ('frame_id', 'signal'), _DBC_KEYS)
            result.append(SignalChoice(place, resolve_signal_field(item, dbcs, place), None, None))
    return tuple(result)


def _prepare(request: _Request) -> tuple:
    """建立只读计划，定下文件接法，换算截取的时间段。

    参数: request (_Request): 整理后的请求。
    返回: (AnalysisPlan, DirectFrameSource, can_convert_ranges.Segment, 交叠或挪动超过1秒的相邻文件列表)。
    异常: PlanValidationError为来源配置不对、不是报文文件、文件接法用不了、截取的时间写法不对（Python参数时位置换成参数名）。
    做法: 与转换命令相同（can_convert._plan之后的几步），只是不写报文文件。
    """
    from .can_convert import CAN_TYPES
    from .can_convert_files import apply_time_shifts
    from .can_convert_ranges import resolve_ranges
    from .execution.record_exports import direct_frame_source
    from .planning.plan import AnalysisPlan
    from .sources.file_merge_auto import resolve_plan_file_merge
    try:
        plan = AnalysisPlan.from_dict(request.config, base_dir=request.base)
        if plan.sources[0].source_type not in CAN_TYPES:
            raise PlanValidationError('$.sources[0]', 'Decoding only accepts ASC, BLF, MF4 or raw frame CSV sources')
        plan = apply_time_shifts(plan, request.options.shifts) if request.options else plan
        pairs = []
        try:
            plan = resolve_plan_file_merge(plan, pairs=pairs)
        except ValueError as error:
            raise PlanValidationError('$.sources[0]', str(error)) from error
        direct = direct_frame_source(plan)
        if direct is None:
            raise PlanValidationError('$.sources[0]', 'Decoding only supports ASC, BLF and MF4 files, or input that is all raw frame CSV')
        segment = resolve_ranges((request.range,) if request.range is not None else (), direct.files, plan.sources[0], '$.ranges')[0]
    except PlanValidationError as error:
        if request.from_file:
            raise
        raise _renamed(error) from error
    return plan, direct, segment, pairs


def _output_name(request: _Request, direct: 'DirectFrameSource') -> str:
    """定下输出文件名，并核对结果目录里没有将要写出的同名文件。

    参数: request (_Request): 请求；direct (DirectFrameSource): 要读的各文件声明。
    返回: 不带扩展名的名字（没写name时为第一个输入文件的名字）。
    异常: PlanValidationError为第一个输入文件的名字不能作文件名（这时要写name），或结果目录里已有<name>.csv、分文件时可能用到的
        <name>_p序号、<name>_g序号的CSV或<name>_signals.csv，写MF4时只看<name>.mf4（列出这些文件，一个也不写）。
    """
    import re
    name = request.name
    if name is None:
        where = f'$.outputs.decoded_{request.format}.name' if request.from_file else 'name'
        name = _name_at(direct.files[0].path.stem, where, request.format)
    pattern = re.compile(re.escape(name) + (r'(_p[0-9]+)?(_g[0-9]+)?\.csv' if request.format == 'csv' else r'\.mf4'), re.IGNORECASE)
    present = sorted(entry.name for entry in request.output.iterdir()) if request.output.is_dir() else []
    listing = signals_file(name).casefold() if request.format == 'csv' else None
    existing = [entry for entry in present if pattern.fullmatch(entry) or entry.casefold() == listing]
    if existing:
        raise PlanValidationError('--output', f'The result folder {request.output} already has files with these names: ' + ', '.join(existing[:20])
                                  + (' and more' if len(existing) > 20 else '') + '; use another name or result folder. Existing files are not overwritten')
    return name


_WIDTH = len('not in the DBC') + 2  # 摘要与记录里各行标签对齐到同一列（取最长的标签）。


def _plural(count: int, word: str) -> str:
    """写“数量 名词”，数量不是1时名词加s。参数: count (int): 数量；word (str): 单数名词。返回: 例如'3 frames'。异常: 无。"""
    from .results.readable_text import count_text
    return f'{count_text(count)} {word}' + ('' if count == 1 else 's')


def _skipped_lines(frames: dict, shown: 'int | None' = SHOWN) -> list:
    """把没解码的帧写成几行说明（摘要与记录共用）。

    参数: frames (dict): 记录里的frames一项；shown (int | None): 按报文列出的清单最多写几项（屏幕摘要用SHOWN），None表示全部列出（记录用）。
    返回: [(标签, 文字或文字列表), ...]；没有这类帧的项不写。异常: 无。
    """
    from .planning.frame_signals import frame_id_text
    from .results.readable_text import count_text
    rows = []
    if frames['not_in_dbc']:
        total = sum(item['frames'] for item in frames['not_in_dbc'])
        listed = ', '.join(f"{frame_id_text(item['frame_id'])} on channel {item['channel']}: {count_text(item['frames'])}"
                           for item in frames['not_in_dbc'][:shown])
        more = _more(len(frames['not_in_dbc']), shown)
        rows.append(('not in the DBC', f"{_plural(total, 'frame')} of messages not in the DBC ({listed}{more})"))
    if frames['no_dbc_channel']:
        rows.append(('no DBC', f"{_plural(frames['no_dbc_channel'], 'frame')} on channels without a DBC"))
    if frames['not_chosen']:
        rows.append(('not chosen', f"{_plural(frames['not_chosen'], 'frame')} of DBC messages not in messages or signals"))
    for key, label, words in (('error', 'error frames', 'error frame'), ('remote', 'remote frames', 'remote frame')):
        if frames[key]:
            rows.append((label, f"{_plural(frames[key], words)} (they carry no signals)"))
    for key, label, words in (('shorter_than_dbc', 'short frames', 'shorter than the DBC; the signals in the bytes that are there were taken'),
                              ('longer_than_dbc', 'long frames', 'longer than the DBC'),
                              ('unknown_page', 'mux pages', 'with a multiplexer page not in the DBC; the multiplexer was taken, '
                               'the signals of the other pages have no value in these frames')):
        if frames[key]:
            total = sum(item['frames'] for item in frames[key])
            listed = ', '.join(f"{item['message']}: {count_text(item['frames'])}" for item in frames[key][:shown])
            rows.append((label, f"{_plural(total, 'frame')} {words} ({listed}{_more(len(frames[key]), shown)})"))
    return rows


def _more(count: int, shown: 'int | None') -> str:
    """清单截断时补的一句。参数: count (int): 清单的总项数；shown (int | None): 写出了几项，None表示全部写出。
    返回: 例如' and 39 more; the record lists them all'；没有截断时为空。异常: 无。"""
    if shown is None or count <= shown:
        return ''
    return f' and {count - shown} more; the record lists them all'


def _span(item: dict, dated: bool) -> str:
    """一个数值表的起止时间。参数: item (dict): 数值表的记录；dated (bool): 来源有没有日期。返回: 例如'2026-07-03 15:59:06.000 ~ 15:59:09.500'。异常: 无。"""
    from .results.readable_text import time_text
    start, end = time_text(item['first_ns'], dated), time_text(item['last_ns'], dated)
    if not start:
        return ''
    if dated and end and start[:10] == end[:10]:
        end = end[11:]
    return f'{start} ~ {end}'


def decode_summary_text(details: dict, record: Path, report: 'Path | None' = None) -> str:
    """解码导出结束时打印的文本。

    参数: details (dict): DecodeResult.details；record (Path): 记录文件；report (Path | None): HTML报告，没有写时为None，不显示这一行。
    返回: 多行文本，例如:
        decoded        22 frames read, 18 decoded -> 14 signals in 1 CSV file
        output folder  C:/out
          all.csv  7 rows, 28 columns, 1,021 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500
        signal list    C:/out/all_signals.csv
        record         C:/out/decode_record_20261219_231000_000000.txt
        html report    C:/out/decode_report_20261219_231000_000000.html
        写MF4时每个文件一行组数与记录数，没有signal list、split、temporary几行，没取到值的信号个数另起一行。
    异常: 无。每个数值表一行；没解码的帧、分了文件的原因、暂存用量各一行。
    """
    from .results.readable_text import count_text, display_width, label_lines, pad
    frames, tables, mf4 = details['frames'], details['tables'], details['format'] == 'mf4'
    lines = label_lines([('decoded', f"{_plural(frames['read'], 'frame')} read, {count_text(frames['decoded'])} decoded -> "
                          f"{_plural(details['signals'] - details['signals_without_values'], 'signal')} in {_plural(len(tables), 'MF4 file' if mf4 else 'CSV file')}"),
                         ('output folder', details['output'])], width=_WIDTH)
    dated = details['time_basis'] == 'recorded'
    width = max(display_width(item['file']) for item in tables)
    for item in tables[:20]:
        size = (f"{_plural(item['groups'], 'group')}, {_plural(item['records'], 'record')}" if mf4 else
                f"{_plural(item['rows'], 'row')}, {_plural(item['columns'], 'column')}")
        lines.append(f"  {pad(item['file'], width)}  {size}, "
                     f"{_plural(item['bytes'], 'byte')}  {_span(item, dated)}".rstrip())
    if len(tables) > 20:
        lines.append(f'  ... {len(tables) - 20} more files; the record lists them all')
    without, page = details['signals_without_values'], ('html report', None if report is None else str(report))
    if mf4:
        return '\n'.join(lines + label_lines([('no values', f"{_plural(without, 'signal')}; the record lists them" if without else None),
                                               ('record', str(record)), page] + _skipped_lines(frames), width=_WIDTH))
    lines += label_lines([('signal list', str(Path(details['output']) / details['signal_list'])
                           + (f' (signals without values: {without}, listed only there)' if without else '')),
                          ('record', str(record)), page,
                          ('split', details['split']['reason'] if details['split'] else None)]
                         + _skipped_lines(frames)
                         + [('temporary', f"{_plural(details['temporary_bytes'], 'byte')} used while decoding, deleted")], width=_WIDTH)
    return '\n'.join(lines)


def record_text(details: dict) -> str:
    """把记录的内容排成给人看的文本（decode_record_<时间>.txt）。

    参数: details (dict): DecodeResult.details。
    返回: 多行文本，以换行结尾。异常: 无。
    写法: 每行一项，标签为直白的英文、按段对齐；依次为生成时间与设备、输入与DBC、输出与写法、各种帧数、各数值表。
    """
    from .can_convert import filter_words, option_lines
    from .results.readable_text import MERGE_WORDS, count_text, label_lines, time_text
    created = details['created']
    created = created[:10] + ' ' + created[11:19] + (' ' + created[19:] if len(created) > 19 else '')
    lines = ['Chronaxis decode record']
    device = details['device_label'] if details['device_label'] != 'pending' else None
    lines += label_lines([('created', created), ('device', device)], width=_WIDTH)
    sources = details['files']
    digits = len(str(len(sources)))
    lines.append('')
    lines += label_lines([('input', list(details['inputs'])), ('source files', len(sources))], width=_WIDTH)
    lines += [f'  {index:>{digits}}  {path}' for index, path in enumerate(sources, 1)]
    lines += label_lines([('dbc', [f"channel {item['channel']}: {item['path']}" for item in details['dbc']] or None)], width=_WIDTH)
    lines.append('')
    mf4 = details['format'] == 'mf4'
    choice = 'raw codes with their conversion' if mf4 else details['values'] + (', with date and time columns' if details['datetime'] else '')
    span = details['range']
    lines += label_lines([('output folder', details['output']), ('values', choice),
                          ('file order', MERGE_WORDS.get(details['file_merge'], details['file_merge'])),
                          ('note', list(details['file_merge_notes'])),
                          ('filter', filter_words(details['filter']) if 'filter' in details else None),
                          ('channel map', option_lines(details, 'channel_map')),
                          ('time shift', option_lines(details, 'time_shift')),
                          ('range', f"{span['start'] or ''} ~ {span['end'] or ''}".strip() if span else None),
                          ('date line', time_text(details['date_line_ns'], True) if details['date_line_ns'] is not None else None)],
                         width=_WIDTH)
    frames = details['frames']
    lines.append('')
    lines += label_lines([('frames read', count_text(frames['read'])), ('decoded', count_text(frames['decoded']))] + _skipped_lines(frames, None),
                         width=_WIDTH)
    lines.append('')
    lines += label_lines([('signals', f"{details['signals']} ({details['signals_without_values']} without values)"),
                          ('no values', (details['without_values'] if mf4 else None) or None),
                          ('signal list', details.get('signal_list')), ('files' if mf4 else 'tables', len(details['tables'])),
                          ('split', details['split']['reason'] if details.get('split') else None),
                          ('temporary', None if mf4 else f"{count_text(details['temporary_bytes'])} bytes")], width=_WIDTH)
    dated = details['time_basis'] == 'recorded'
    for item in details['tables']:
        lines.append('  ' + item['file'])
        lines += label_lines([('groups' if mf4 else 'rows', count_text(item['groups' if mf4 else 'rows'])),
                              ('records' if mf4 else 'columns', count_text(item['records' if mf4 else 'columns'])),
                              ('size', f"{count_text(item['bytes'])} bytes"), ('from', time_text(item['first_ns'], dated)),
                              ('to', time_text(item['last_ns'], dated))], indent=4, width=_WIDTH - 4)
    return '\n'.join(lines) + '\n'


def json_summary(result: DecodeResult) -> str:
    """--json时打印的一行JSON。参数: result (DecodeResult): 结果。
    返回: JSON文字：status、output、tables、signals、record、写了报告时的html_report与details（记录的全部内容）。异常: 无。"""
    import json
    summary = dict(status='completed', output=str(result.record.parent), tables=[str(path) for path in result.tables],
                   signals=str(result.signals) if result.signals else None, record=str(result.record),
                   **({} if result.html_report is None else {'html_report': str(result.html_report)}), details=result.details)
    return json.dumps(summary, ensure_ascii=False)
