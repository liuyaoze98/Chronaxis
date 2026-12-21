"""检查规则条件里的时间比较与它们的来源（TIME-COND-01/A1），不读取任何文件。

输入: 已编译的规则条件（含time_compare节点）、规则原配置、声明绑定与已解析的来源。
处理:
    1. 保留名：信号、派生量、时间序列变换不能叫time、elapsed、time_of_day（require_not_time_name）。
    2. 时间按哪个来源的记录时间换算（rule_time_source）：写了time_source用它；没写时，条件里的信号都来自
       同一个来源就用它，条件里只有时间而配置只有一个来源也用它；其余情况要求写time_source。
       规则没有时间比较却写了time_source时报错，避免写了不起作用。
    3. 常量与来源的关系（_check_constant）：与can convert --range相同的写法规则与报错——ASC、BLF写带日期的
       日期时间（不写时区）、“文件名@秒数”（文件须是这个来源的输入）或只有一个输入文件时的秒数；原始报文CSV
       按时间列的写法。信号表与内存来源按时间设置分（B4）：绝对时间（time.time_type: absolute）时time写带日期的
       日期时间（常量写时区，或按来源的time.timezone），time_of_day要来源写固定时区；相对时间没有日期，只能用elapsed。
输出: 规则实际采用的来源名（没有时间比较时为None），记进RulePlan.time_source。
约束: 只看配置声明与文件路径，不打开文件；ASC有没有日期行、各文件第一条报文的时刻在运行开始时核对（execution.time_cuts）。
"""

import re

from ..core.time_conditions import TIME_NAMES, time_comparisons
from .checks import PlanValidationError, text_at

_KINDS = {'signal_csv': 'a signal table', 'memory': 'a memory source'}  # 没有输入文件可读的来源（时间来自时间列或行），报错时的称呼。
_FIXED_ZONE = re.compile(r'UTC|Z|[+-]\d{2}:\d{2}')  # 固定时区的写法（与配置检查时区的写法相同）；其余是地区名，偏移随季节变化。


def conversion_moment(sources: tuple, name: str) -> str:
    """validate、explain与run说明里“什么时候换算成分析时间”的用词（TIME-COND-01/B4）。

    参数: sources (tuple): 计划的SourcePlan序列；name (str): 规则的time_source。
    返回: CAN文件来源为'when the files are opened'（读各文件第一条报文才知道）；信号表与内存来源为'when the run starts'
        （按来源的时间设置或第一条记录换算，没有要打开的文件）。异常: 无。
    """
    kind = next((source.source_type for source in sources if source.name == name), None)
    return 'when the run starts' if kind in _KINDS else 'when the files are opened'


def require_not_time_name(name: str, path: str, what: str) -> None:
    """名字不能是三个时间名之一。

    参数: name (str): 已检查过写法的名字；path (str): 报错位置；what (str): 名字属于什么，例如'signal'、'derived item'。
    返回: None。异常: PlanValidationError为名字是time、elapsed或time_of_day。
    """
    if name in TIME_NAMES:
        raise PlanValidationError(path, f'{name} is reserved for time conditions in rules (time, elapsed and time_of_day), '
                                  f'so a {what} cannot be named {name}',
                                  hint=f'rename this {what}, for example to {name}_value or record_{name}, and update the expressions that use it')


def rule_time_source(raw: dict, path: str, fields: tuple, bindings: 'DeclarationBindings', sources: tuple) -> 'str | None':
    """确定一条规则的时间按哪个来源换算，并核对条件里每个时间常量与这个来源相符。

    参数: raw (dict): 已检查键的规则原配置；path (str): 规则位置，例如$.rules[0]；
        fields (tuple): 规则的条件，((配置字段名, StaticExpression), ...)，例如(('condition', 条件),)；
        bindings (DeclarationBindings): 当前计划的名称与来源声明；sources (tuple): 已解析的SourcePlan序列。
    返回: 来源名；规则没有时间比较时为None。
    异常: PlanValidationError为没有时间比较却写了time_source、time_source不是已定义的来源、需要写time_source却没写、
        或常量与来源不符（写法、文件名、来源种类）。
    """
    found = [(key, item) for key, expression in fields for item in time_comparisons(expression.root)]
    if not found:
        if 'time_source' in raw:
            raise PlanValidationError(path + '.time_source', 'time_source is only used when a condition of this rule compares time, elapsed or time_of_day',
                                      hint='delete time_source, or add a time comparison to the condition')
        return None
    catalog = {source.name: source for source in sources}
    if 'time_source' in raw:
        chosen = text_at(raw['time_source'], path + '.time_source', identifier=True)
        if chosen not in catalog:
            raise PlanValidationError(path + '.time_source', f'unknown source: {chosen}', 'invalid_reference',
                                      hint='write a name defined in sources: ' + ', '.join(catalog))
    else:
        dependencies = tuple(dict.fromkeys(name for _, expression in fields for name in expression.dependencies))
        chosen = _inferred_source(dependencies, bindings, tuple(catalog), path)
    source = catalog.get(chosen)
    if source is None:
        # 只在调用方没有传入来源时出现（配置入口总会传）：没有来源的文件信息就无法核对时间常量。
        raise PlanValidationError(path, f'source {chosen} of the time comparisons is not among the parsed sources')
    for key, comparison in found:
        _check_constant(comparison, source, f'{path}.{key}')
    return chosen


def _inferred_source(dependencies: tuple, bindings: 'DeclarationBindings', names: tuple, path: str) -> str:
    """没写time_source时，按条件里的信号所在来源确定。

    参数: dependencies (tuple): 规则全部条件展开后的信号名；bindings (DeclarationBindings): 名称与来源声明；
        names (tuple): 全部来源名（声明顺序）；path (str): 规则位置。
    返回: 来源名。
    异常: PlanValidationError为条件里的信号来自几个来源，或条件里只有时间而配置有几个来源。
    """
    inputs = dict(bindings.temporal_inputs)
    # 时间序列变换的名字展开成它的原信号，与同步检查的做法相同。
    aliases = tuple(alias for name in dependencies for alias in inputs.get(name, (name,)))
    used = sorted({bindings.resolve(alias).source for alias in aliases})
    if len(used) == 1:
        return used[0]
    if not used and len(names) == 1:
        return names[0]
    if used:
        message = (f'the conditions of this rule use signals from sources {", ".join(used)}, so write time_source '
                   'to say whose recorded time time, elapsed and time_of_day follow')
    else:
        message = (f'the conditions of this rule compare only time, elapsed or time_of_day and the config has several sources '
                   f'({", ".join(names)}), so write time_source to say whose recorded time they follow')
    raise PlanValidationError(path + '.time_source', message, 'missing_field',
                              hint=f'add time_source: NAME to the rule, for example time_source: {(used or names)[0]}')


def _file_entries(source: 'SourcePlan') -> tuple:
    """列出来源的输入文件（不打开文件）。

    参数: source (SourcePlan): 已解析的来源。
    返回: ((路径, 种类'asc'、'blf'或'csv', CSV的时间声明或None), ...)；信号表与内存来源为空元组。异常: 无。
    """
    from ..sources.asc import ASCSpec
    from ..sources.blf import BLFSpec
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.raw_csv import CANCSVSpec
    from ..sources.text_can_spec import CANTextSpec
    config = source.config
    if isinstance(config, LegacyCANSpec):
        return tuple((path, 'blf', None) for path in config.input_paths)
    if isinstance(config, CANTextSpec):
        kinds = {ASCSpec: 'asc', BLFSpec: 'blf', CANCSVSpec: 'csv'}
        return tuple((item.path, kinds[type(item)], item.time if type(item) is CANCSVSpec else None) for item in config.inputs)
    return ()


def _check_constant(comparison: 'TimeComparison', source: 'SourcePlan', where: str) -> None:
    """核对一个时间常量与来源相符（与--range相同的规则与报错文字）。

    参数: comparison (TimeComparison): 时间比较；source (SourcePlan): 规则采用的来源；where (str): 条件字段位置（报错用）。
    返回: None。
    异常: PlanValidationError为写法与来源记录时间的方式不符（含相对时间的信号表、内存来源比较time、time_of_day）、
        文件不是这个来源的输入。
    """
    if comparison.kind == 'elapsed':
        # 经过的时间对每种来源都能算：零点是开始时刻或第一条记录，运行开始时取得。
        return
    if source.source_type in _KINDS:
        _check_records_constant(comparison, source, where)
        return
    entries = _file_entries(source)
    if not entries:
        raise PlanValidationError(where, f'{comparison.kind} needs the times recorded in ASC, BLF or raw frame CSV files; '
                                  f'source {source.name} is {_KINDS.get(source.source_type, "not a CAN file source")}',
                                  hint='compare elapsed (seconds since the first record) instead, for example elapsed >= 600')
    if all(kind == 'csv' for _, kind, _ in entries):
        _check_csv_constant(comparison, source, entries[0][2], where)
        return
    if comparison.kind == 'time_of_day':
        # ASC日期行、BLF文件头记有当地日期时间；ASC没有日期行时在运行开始时报错。
        return
    text, form = comparison.text, comparison.form
    if form == 'clock':
        raise PlanValidationError(where, f'"{text}" has only a time of day; ASC and BLF files record dates and times, so write the date too, '
                                  'for example 2026-07-03 04:02:30, or write "FILE@SECONDS"; to compare only the time of day use time_of_day')
    if form == 'datetime':
        from ..can_convert_ranges import _date_time
        if _date_time(text, where)[1] is not None:
            raise PlanValidationError(where, 'ASC and BLF are compared by the local date and time recorded in the file; do not write a time zone')
        return
    if form == 'seconds':
        if len(entries) > 1:
            raise PlanValidationError(where, f'"{text}" is seconds stored in the frames; with several input files write "FILE@SECONDS", '
                                      f'for example {entries[0][0].name}@{text}')
        return
    # 文件名@秒数：按--range的规则（先比完整路径，再比文件名，不分大小写）在来源的输入里找。
    from ..can_convert_ranges import FileClock, _named
    stubs = tuple(FileClock(path, kind, 'datetime', None, None, None) for path, kind, _ in entries)
    try:
        _named(text.rpartition('@')[0].strip(), stubs, where)
    except PlanValidationError as error:
        raise PlanValidationError(where, f'{error.message} (times in this rule are read from source {source.name})',
                                  hint='write a file of this source, or set time_source to the source that has the file') from error


def _check_records_constant(comparison: 'TimeComparison', source: 'SourcePlan', where: str) -> None:
    """核对信号表、内存来源的time、time_of_day常量（TIME-COND-01/B4）。

    参数: comparison (TimeComparison): time或time_of_day的比较；source (SourcePlan): 信号表或内存来源；where (str): 报错位置。
    返回: None。
    异常: PlanValidationError为来源是相对时间（没有日期）；time只写时刻、写“文件名@秒数”或只写秒数；日期时间常量没有时区、
        来源也没写time.timezone；time_of_day遇到来源没写time.timezone，或写的是地区名（偏移随季节变化）。
    规则: 绝对时间时记录的时间就是UTC时刻；常量写了时区以常量为准，没写按来源的time.timezone；time_of_day按来源的
        time.timezone取当地时刻，须是固定时区。与--range相同，日期时间也可以写12小时制。
    """
    from ..core.models import TimeType
    what = _KINDS[source.source_type]
    if source.config.timebase.time_type is not TimeType.ABSOLUTE:
        raise PlanValidationError(where, f'{comparison.kind} needs dates and times, but source {source.name} is {what} with relative times: '
                                  "they count from the source's own start and have no date",
                                  hint='compare elapsed (seconds since the first record) instead, for example elapsed >= 600')
    zone = source.timezone_text
    if comparison.kind == 'time_of_day':
        if zone is None:
            raise PlanValidationError(where, f'time_of_day needs the local time of day, but source {source.name} sets no time zone, '
                                      'so only the UTC time of its records is known',
                                      hint=f'set timezone in the time settings of source {source.name}, for example timezone: "+08:00"')
        if not _FIXED_ZONE.fullmatch(zone):
            raise PlanValidationError(where, f'time_of_day needs a fixed time zone (UTC or ±HH:MM), but source {source.name} sets {zone}, '
                                      'whose offset can change during the year',
                                      hint=f'set timezone of source {source.name} to a fixed offset, for example timezone: "+08:00"')
        return
    text, form = comparison.text, comparison.form
    if form == 'clock':
        raise PlanValidationError(where, f'"{text}" has only a time of day; source {source.name} records dates and times, '
                                  'so write the date too, for example 2026-07-03 15:59:13+08:00',
                                  hint='to compare only the time of day each day, use time_of_day')
    if form in ('stamp', 'seconds'):
        raise PlanValidationError(where, f'"{text}" counts seconds within an ASC or BLF file, but source {source.name} is {what} '
                                  'whose times are dates and times',
                                  hint='write a date and time, for example 2026-07-03 15:59:13+08:00, '
                                       'or compare elapsed (seconds since the first record)')
    from ..can_convert_ranges import _date_time
    if _date_time(text, where)[1] is None and zone is None:
        raise PlanValidationError(where, f'"{text}" has no time zone, and source {source.name} sets none, so the moment it means is not known',
                                  hint=f'add a time zone after the time, for example {text}+08:00, '
                                       f'or set timezone in the time settings of source {source.name}')


def _check_csv_constant(comparison: 'TimeComparison', source: 'SourcePlan', clock: 'CSVTimeSpec', where: str) -> None:
    """核对原始报文CSV来源的时间常量（与--range的_csv_bound相同的规则与报错文字）。

    参数: comparison (TimeComparison): 时间比较；source (SourcePlan): 来源；clock (CSVTimeSpec): 时间列的声明；where (str): 报错位置。
    返回: None。异常: PlanValidationError为写法与时间列不符，或ISO时间列没有时区却要比较日期时间或时刻。
    """
    text, form = comparison.text, comparison.form
    if clock.format == 'numeric':
        if comparison.kind == 'time_of_day':
            raise PlanValidationError(where, f'the time column of source {source.name} holds numeric timestamps, which have no time of day',
                                      hint='compare elapsed (seconds since the first record), or time with a timestamp in quotes')
        if form != 'seconds':
            raise PlanValidationError(where, f'the time column holds numeric timestamps; write only a timestamp (a number like those in the file), not "{text}"')
        return
    if clock.format == 'iso8601':
        if comparison.kind == 'time_of_day':
            if clock.timezone_offset_minutes is None:
                raise PlanValidationError(where, f'the dates and times in the time column of source {source.name} are read as UTC, so the local time of day is not known',
                                          hint=f'set timezone in the time settings of source {source.name}, for example timezone: "+08:00"')
            return
        if form != 'datetime':
            raise PlanValidationError(where, f'the time column holds dates and times; write the date too, for example 2026-07-03 04:02:30.5, not "{text}"')
        from ..can_convert_ranges import _date_time
        if _date_time(text, where)[1] is None and clock.timezone_offset_minutes is None:
            raise PlanValidationError(where, 'the dates and times in the time column are UTC; add a time zone after the time, for example 2026-07-03 04:02:30+08:00')
        return
    # 只记时刻的时间列：time写时刻，time_of_day照常。
    if comparison.kind == 'time' and form != 'clock':
        if form == 'datetime':
            raise PlanValidationError(where, 'the time column has times without a date; write only a time, for example 04:02:30.5')
        raise PlanValidationError(where, f'cannot read the time "{text}"; write 04:02:30.5 (24-hour) or 4:02:30.5 am (12-hour)')
