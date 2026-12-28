"""分析报告要用、而结果与运行信息里没有的事实（HTML-REPORT-01/C1）：信号、派生量、计算、窗口、配对与规则的说明，输入文件、设置、分析的时间范围。

2026-12-28 | [school] liuyaoze。
输入: 本次运行实际使用的计划，以及读取过程留下的几样：各信号实际用的有效期、实际读到的时间范围、各报文文件的帧数与首末时间。
输出: RunFacts，运行结束、输入还没有关闭时取一次，随结果保存到写出时用。
约束: 不读输入文件与DBC，也不查文件大小；计划里没有写的，照实写成没有。只在要写HTML报告时加载和调用。
"""

from .page import Record
from ..configuration.explanation_items import (SOURCES, calculation_items, channel_text, dbc_files, derived_items, export_items, range_item, rule_items, sequence_items,
                                               signal_place, source_files, time_text, window_items)
from ..planning.reports import dbc_invalid_messages, state_text_messages, time_condition_messages
from ..results.readable_format import seconds
from ..results.readable_text import MERGE_WORDS, time_text as clock_text
from ..sources.file_merge_auto import file_merge_choice
from ..sources.frame_kinds import CAN_LOG_SOURCES, CAN_SOURCES, frame_kind

_YEAR_NS = 365 * 86_400 * 1_000_000_000  # 一年的纳秒数。文件头没有日期时分析时间从0附近开始，一次记录不会有一年长。


class SignalFact(Record):
    """信号表的一行。"""

    name: str  # 信号名称。
    source: str  # 来源名称。
    place: str  # 在来源里的位置，写法与explain相同。
    unit: str  # 单位，照计划。
    valid_for: str  # 有效期。


class InputFact(Record):
    """一个输入文件。"""

    source: str  # 来源名称。
    path: str  # 文件路径。
    frames: 'int | None' = None  # 帧数；不是报文文件，或只导出原始报文、没有别的读取时为None。
    first_ns: 'int | None' = None  # 第一帧的分析时间（纳秒）；读取时不知道、文件里没有帧时为None。
    last_ns: 'int | None' = None  # 最后一帧的分析时间（纳秒），同上。


class RunFacts(Record):
    """一次分析里来自计划与读取过程的事实。"""

    rules: tuple  # 各规则(名称, 说明的各段文字)，先后照配置。
    signals: tuple  # 各信号SignalFact，先后照配置。
    files: tuple  # 各输入文件InputFact，先后照配置；数据写在配置里的来源没有文件。
    dbc_files: tuple  # 用到的DBC路径。
    settings: tuple  # 实际生效的设置，若干个(标签, 值)。
    exports: tuple  # 写了的各种导出的设置，若干个(标签, 值)。
    notes: tuple  # 计划层面的提示：DBC取值表里的无效码、按文字比较的状态。
    time_notes: tuple  # 有规则写了时间比较时，说明这些规则怎样执行的一句话。
    span: 'tuple | None'  # 分析的时间范围(起点, 终点)，分析时间的纳秒；一条数据也没读到时为None。
    began_ns: int  # 运行开始时单调时钟的读数，用来算耗时。
    recorded: 'str | None' = None  # 分析时间就是文件里记录的日期时间时，是哪一种文件（'blf'或'mdf'），见recorded_kind；否则为None，页面上的时刻写成秒。
    curves: 'CurveFacts | None' = None  # 画曲线要用的事实与读取时留下的取值（curves.py）；不画曲线、没有规则，或规则没有用到信号时为None。
    curve_notes: tuple = ()  # 要画而这次画不了的信号，各说明一句（英文）。
    definitions: tuple = ()  # 派生量、计算、窗口与配对的说明，((小标题, ((名称, 说明), ...)), ...)，见_definitions。


def recorded_kind(plan: 'AnalysisPlan', earliest: 'int | None') -> 'str | None':
    """判断分析时间是不是就是文件里记录的日期时间。报告里凡是要写时刻的地方都用这一个判断，免得一页里两种写法。

    参数:
        plan (AnalysisPlan): 本次运行实际使用的计划，各文件的时间偏移已经定下。
        earliest (int | None): 读到的最早的分析时间（纳秒）；什么都没读到时为None。
    返回: 是的话为文件种类'blf'或'mdf'，否则为None。异常: 无；不读任何文件。
    规则: 下面几条全部满足才算，缺一条就写成秒，不猜。
        1. 每个来源都是报文文件或测量信号文件，全部输入文件是同一种，而且是BLF或MF4。ASC的零点是文件里的首个日期、表格的零点由配置定，都不是日期时间。
        2. 每个文件都没有平移、没有另写开始时刻，也没有按绝对时间（带时区）读：前两种改了时间，后一种换算成了UTC。move_to_follow平移过的文件
           在计划里就是写了偏移的，不必另外判断。
        3. 读到的最早时间在1971年以后：文件头没有日期时分析时间从0附近开始。
    """
    if earliest is None or earliest < _YEAR_NS:
        return None
    kinds = set()
    for source in plan.sources:
        if source.source_type not in CAN_LOG_SOURCES and source.source_type != 'signal_mdf':
            return None
        # can_blf来源的偏移与时区写在来源上，各文件相同；其余来源逐文件声明。
        legacy = source.source_type == 'can_blf'
        for item in (source.config,) if legacy else source.config.inputs:
            kind = 'blf' if legacy else frame_kind(item)
            absolute = item.absolute if kind == 'mdf' else item.timezone_offset_minutes is not None
            if kind == 'asc' or absolute or item.offset_ns or getattr(item, 'start_ns', None) is not None:
                return None
            kinds.add(kind)
    return kinds.pop() if len(kinds) == 1 else None


def moment_text(value_ns: 'int | None', recorded: 'str | None') -> 'str | None':
    """把一个分析时间写成给人看的时刻。

    参数: value_ns (int | None): 分析时间（纳秒）；recorded (str | None): recorded_kind的判断结果，即RunFacts.recorded。
    返回: 分析时间就是记录的日期时间时，写法与转换报告相同，例如'2026-07-03 04:02:30.500079'；否则是秒数，与结果表相同，例如'8.5 s'；
        value_ns为None时为None。异常: 无。
    规则: BLF的分析时间由读取库给出的浮点秒换算而来，与文件里记录的时刻最多差0.12微秒，所以先四舍五入到微秒，否则截到微秒时会少1微秒；
        MF4的分析时间是准确的整数，照转换报告截到微秒。
    """
    if value_ns is None or recorded is None:
        return None if value_ns is None else seconds(value_ns) + ' s'
    return clock_text((value_ns + 500) // 1000 * 1000 if recorded == 'blf' else value_ns, True)


def _validity(signal: 'SignalDefinition', resolved: dict) -> str:
    """一个信号的有效期。

    参数:
        signal (SignalDefinition): 计划里的信号定义。
        resolved (dict): 信号名到本次实际用的有效期（纳秒）；没有读到的信号不在里面。
    返回: 配置里写了的照写；没写、按DBC周期补出来的写出实际的值；连周期也没读到（例如没有用到的信号）时只说明规则。异常: 无。
    """
    if signal.valid_for_ns is not None:
        return time_text(signal.valid_for_ns)
    actual = resolved.get(signal.name)
    return '3 times the DBC period' if actual is None else time_text(actual) + ' (3 times the DBC period)'


def _source_setting(source: 'SourcePlan') -> list:
    """一个来源的设置。参数: source (SourcePlan): 计划里的一个来源。返回: 文字列表：种类、通道与DBC、时间单位与偏移、多个文件时的衔接方式；没有特别之处的不写。异常: 无。"""
    config = source.config
    lines = [SOURCES[source.source_type]]
    can = source.source_type in CAN_SOURCES
    if can:
        lines.append(channel_text(config))
    if config.offset_ns:
        lines.append('offset ' + time_text(config.offset_ns))
    if can and len(source_files(source)) > 1:
        choice = file_merge_choice(config)
        lines.append('file order: ' + MERGE_WORDS.get(choice, choice))
    return lines


def _settings(plan: 'AnalysisPlan') -> tuple:
    """“设置”一块。参数: plan (AnalysisPlan): 本次运行实际使用的计划。返回: ((标签, 值), ...)；诊断类的开关只在打开时写，值为None的不显示。异常: 无。"""
    dataset, scope = plan.dataset, range_item(plan)
    # 实体与会话多半没有单独起名，与数据集同名时不重复。
    named = [('dataset', dataset.dataset_id), ('entity', None if dataset.entity == dataset.dataset_id else dataset.entity),
             ('session', None if dataset.session_id == dataset.dataset_id else dataset.session_id)]
    switches = [('per-message contributions', plan.outputs.contributions == 'full'), ('event report', plan.outputs.event_report), ('detailed trace', plan.diagnostics.trace),
                ('integrity diagnostics', plan.diagnostics.integrity), ('keep work files', plan.diagnostics.retain_work)]
    return (*named, ('time range', scope.joint.join(scope.parts)), *(('source ' + source.name, _source_setting(source)) for source in plan.sources),
            ('result tables', plan.outputs.tables), *((label, 'on' if on else None) for label, on in switches))


def _definitions(plan: 'AnalysisPlan') -> tuple:
    """配置里定义的派生量、计算、窗口与配对各是什么。说明就是explain对同一项写的那句话，不另写一套；聚合与处理后的信号在explain里没有这样的说明，这里也不列。

    参数: plan (AnalysisPlan): 本次运行实际使用的计划。
    返回: ((小标题, ((名称, 说明), ...)), ...)，小标题与结果表的一致，每种里的先后照配置；一项都没有的种类不在里面。异常: 无。
    """
    kinds = (('Derived signals', derived_items), ('Calculations', calculation_items), ('Windows', window_items), ('Pairs', sequence_items))
    found = ((title, tuple((item.name, item.joint.join(item.parts)) for item in items(plan))) for title, items in kinds)
    return tuple((title, rows) for title, rows in found if rows)


def _input_facts(source: 'SourcePlan', read: tuple) -> list:
    """一个来源的各输入文件。

    参数:
        source (SourcePlan): 计划里的一个来源。
        read (tuple): 读取时留下的各文件(帧数, 最早, 最晚)，先后照配置；没有时为空。
    返回: InputFact的列表。异常: ValueError为文件数对不上。
    """
    paths = source_files(source)
    return [InputFact(source.name, str(path), *fact) for path, fact in zip(paths, read or ((),) * len(paths), strict=True)]


def collect_facts(plan: 'AnalysisPlan', began_ns: int, valid_for: dict, observed: 'tuple | None', read: dict, curves: 'CurveCapture | None' = None,
                  curve_notes: tuple = ()) -> RunFacts:
    """从计划与读取过程取报告要用的事实。

    参数:
        plan (AnalysisPlan): 本次运行实际使用的计划，各文件的时间偏移已经定下。
        began_ns (int): 运行开始时time.perf_counter_ns的读数。
        valid_for (dict): 信号名到本次实际用的有效期（纳秒）。
        observed (tuple | None): 实际读到的最早与最晚时间（分析时间的纳秒）；什么都没读到时为None。
        read (dict): 来源名到读取时留下的各文件(帧数, 最早, 最晚)；拿不到的来源没有或为空。
        curves (CurveCapture | None): 读取时留下的曲线数据；不画曲线时为None。
        curve_notes (tuple): 要画而这次画不了的信号，各说明一句。
    返回: RunFacts。异常: 无；不读任何文件。
    """
    span, domain = observed, plan.dataset.domain
    if span is not None and domain is not None:
        # 写了时间范围时，画图的横轴只到这个范围；范围里一条数据也没有时不画。
        start, end = max(span[0], domain.start_ns), min(span[1], domain.end_ns)
        span = (start, end) if start <= end else None
    files = tuple(item for source in plan.sources for item in _input_facts(source, read.get(source.name, ())))
    earliest = min((item.first_ns for item in files if item.first_ns is not None), default=None)
    if observed is not None and (earliest is None or observed[0] < earliest):
        earliest = observed[0]
    if curves is not None:
        # 画曲线的代码只在有取值留下时加载。
        from .curves import curve_facts
        curves = curve_facts(plan, valid_for, curves)
    kinds = {source.name: source.source_type for source in plan.sources}
    signals = tuple(SignalFact(item.definition.name, item.definition.source, signal_place(item.definition, kinds[item.definition.source]), item.definition.unit,
                               _validity(item.definition, valid_for)) for item in plan.signals)
    return RunFacts(tuple((item.name, item.parts) for item in rule_items(plan)), signals, files, dbc_files(plan), _settings(plan),
                    tuple((item.name, '; '.join(item.parts)) for item in export_items(plan) if item.parts),
                    (*dbc_invalid_messages(plan), *state_text_messages(plan)), tuple(time_condition_messages(plan)[-1:]), span, began_ns,
                    recorded_kind(plan, earliest), curves, curve_notes, _definitions(plan))
