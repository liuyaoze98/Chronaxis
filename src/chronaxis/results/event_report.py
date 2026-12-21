"""事件报告（EVENT-REPORT-01）：把本次运行的事件汇成一份文本——各规则出现的次数、时间、持续时间、出自哪个文件、文件里的时间。

2026-12-18 | [school] liuyaoze。
输入: 本次运行已经算好的事件（编号与事件表的Event no.相同）、各规则的结果原因、输入文件的时间范围（file_spans）、
    规则的说明文字，以及跳转规则补写时刻所需的时间差。
输出: 一份英文文本（程序输出一律英文，规则名与文件名照原样）。依次是：抬头；输入文件表；规则表与规则说明；
    按文件计数表；明细表（每个事件一行）；配置里有跳转规则时另有Transitions一块。
流程: 事件读两遍（有跳转规则时三遍）。第一遍累计规则表与按文件计数表，并量出明细各列的宽度；第二遍逐行写明细；
    第三遍写Transitions。
    内存只随“规则数×文件数”增长，不随事件数增长。
约束: 只在用户请求时生成；不重读输入日志，不改事件；持续时间是“结束减开始”，不替代duration计算。
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TextIO
from unicodedata import east_asian_width

from .file_spans import AFTER_LAST, BEFORE_FIRST, SourceFiles, clock_text, in_file_ns, locate
from .readable_format import OUTCOMES, STATES, seconds

UNAVAILABLE = 'not available for this source type'


@dataclass(frozen=True)
class EventReportFacts:
    """写事件报告所需、来自分析计划的事实；运行结束时取一次，随结果保存到发布。

    dataset是数据集名称；sources是各来源的输入文件及时间范围；rules每项为(规则名, 说明文字, 规则用到的来源名)，顺序与配置相同。
    """

    dataset: str  # 数据集名称，写在报告抬头。
    sources: tuple[SourceFiles, ...]  # 与计划的来源一一对应。
    rules: tuple[tuple[str, str, tuple[str, ...]], ...]  # (规则名, explain里的说明行, 来源名tuple)。


def plan_event_report_facts(plan: 'AnalysisPlan') -> EventReportFacts:
    """从已定下文件时间偏移的计划取事件报告所需的事实。

    参数: plan为本次运行实际使用的分析计划。返回: EventReportFacts。
    异常: 读取或格式错误原样传出。副作用: 每个ASC／BLF输入文件读一次开头与结尾。
    """
    from ..configuration.explanation import _rule_lines
    from .file_spans import plan_source_files
    # explain为每条规则写一行说明，顺序与plan.rules相同；这里照用，不另写一套措辞。
    lines = _rule_lines(plan)[:len(plan.rules)] if plan.rules else []
    rules = []
    for rule, line in zip(plan.rules, lines):
        sources = tuple(dict.fromkeys(plan.bindings.resolve(name).source for name in rule.dependencies))
        # 条件里只有时间比较、没有信号的规则（TIME-COND-01）：按时间比较所用的来源定位文件。
        if not sources and rule.time_source is not None:
            sources = (rule.time_source,)
        rules.append((rule.rule_id, line.strip().partition(': ')[2], sources))
    return EventReportFacts(plan.dataset.dataset_id, plan_source_files(plan), tuple(rules))


def _width(text: str) -> int:
    """按显示宽度算文字长度：中日韩全角字符占两格。参数: text为要量的文字。返回: 格数。异常: 无。"""
    return sum(2 if east_asian_width(character) in ('W', 'F') else 1 for character in text)


def _pad(text: str, width: int) -> str:
    """右侧补空格到指定显示宽度。参数: text为原文字；width为目标显示宽度。返回: 补齐后的文字。异常: 无。"""
    return text + ' ' * max(0, width - _width(text))


def _table(rows: list) -> list:
    """把若干行文字排成左对齐的列，列间两个空格。参数: rows为等长的文字列表（第一行是表头）。返回: 文本行列表。异常: 无。"""
    widths = [max(_width(row[index]) for row in rows) for index in range(len(rows[0]))]
    return [_line(row, widths) for row in rows]


def _line(row: list, widths: list) -> str:
    """按给定列宽排一行，行尾不留空格。参数: row为各列文字；widths为各列显示宽度。返回: 一行文字。异常: 无。"""
    return '  '.join(_pad(cell, width) for cell, width in zip(row, widths)).rstrip()


class _Locator:
    """把一条规则的某个时刻写成“所在文件、文件内时间、钟表时间”三段文字。"""

    def __init__(self, facts: EventReportFacts):
        """按来源名建索引。参数: facts为事件报告所需的事实。返回: None。异常: 无。"""
        self.sources = {item.source: item for item in facts.sources}
        self.rule_sources = {rule: sources for rule, _, sources in facts.rules}
        # 只要有一个文件带日期，明细里就多出钟表时间两列。
        self.dated = any(span.anchor_ns is not None for item in facts.sources if item.located for span in item.files)

    def located_sources(self, rule: str) -> list:
        """这条规则用到、且能做文件定位的来源。参数: rule为规则名。返回: SourceFiles列表。异常: 无。"""
        return [self.sources[name] for name in self.rule_sources.get(rule, ()) if name in self.sources and self.sources[name].located]

    def first_file(self, rule: str, time_ns: int) -> str | None:
        """按文件计数用：这个时刻算在哪个文件。参数: rule为规则名；time_ns为分析时刻。返回: 文件名；不能定位时为None。异常: 无。
        落在两个文件的交叠里时算在排在前面的那个；落在空档或末尾之后时算在前一个文件。"""
        for source in self.located_sources(rule):
            where, _ = locate(source.files, time_ns)
            if where:
                return where[0].name
        return None

    def position(self, rule: str, time_ns: int | None) -> tuple[str, str, str]:
        """一个时刻的三段文字。参数: rule为规则名；time_ns为分析时刻，None表示没有这个时刻（如点事件的结束）。
        返回: (所在文件, 文件内时间, 钟表时间)。两个文件交叠时用+连接；不在任何文件范围内时在文件内时间后标明；
        规则用到的来源都不能定位时，所在文件写UNAVAILABLE，其余为空。异常: 无。"""
        if time_ns is None:
            return '', '', ''
        sources = self.located_sources(rule)
        if not sources:
            return UNAVAILABLE, '', ''
        names, inside, clocks = [], [], []
        for source in sources:
            where, note = locate(source.files, time_ns)
            if not where:
                continue
            names.append('+'.join(span.name for span in where))
            times = '+'.join('-' if in_file_ns(span, time_ns) is None else seconds(in_file_ns(span, time_ns)) for span in where)
            inside.append(times + (f' ({note})' if note in (AFTER_LAST, BEFORE_FIRST) else ''))
            clock = [clock_text(span, time_ns) for span in where]
            # 交叠的两个文件给出的通常是同一个钟表时刻，相同时只写一次。
            same = len(set(clock)) == 1
            clocks.append((clock[0] or '') if same else '+'.join(item or '-' for item in clock))
        return '; '.join(names), '; '.join(inside), '; '.join(item for item in clocks if item)


def write_event_report(handle: TextIO, *, software: str, facts: EventReportFacts, outcomes: dict, jumps: dict,
                       events: Callable[[], Iterator[tuple[int, dict]]]) -> int:
    """写出事件报告。

    参数:
        handle (TextIO): 已打开、可写文字的句柄；本函数只调用它的write。
        software (str): 软件版本。
        facts (EventReportFacts): 数据集名称、输入文件与规则说明。
        outcomes (dict): 规则名到(结果状态码, 事件数)，来自本次运行的结果概况。
        jumps (dict): 跳转规则名到(跳转时刻晚于事件开始的纳秒数, 最后一次更新早于跳转时刻的纳秒数或None)。
        events (Callable): 无参可调用对象，每次调用返回一个新的迭代器，逐个给出(编号, 事件字段dict)；
            字段含rule_id、start_ns、end_ns、status。本函数调用它两次，有跳转规则时三次。
    返回: 写出的明细行数。异常: 句柄写入错误原样传出。
    """
    locator = _Locator(facts)
    rule_names = [rule for rule, _, _ in facts.rules]
    stats = {rule: [0, 0, None, None] for rule in rule_names}  # 次数、持续时间合计、最短、最长。
    by_file = {}
    detail_head = ['no.', 'rule', 'start (s)', 'end (s)', 'duration (s)', 'status', 'starts in', 'at (s)']
    detail_head += (['clock'] if locator.dated else []) + ['ends in', 'at (s)'] + (['clock'] if locator.dated else [])
    jump_head = ['no.', 'rule', 'jump (s)', 'in file', 'at (s)'] + (['clock'] if locator.dated else [])
    jump_head += ['last update (s)', 'in file', 'at (s)'] + (['clock'] if locator.dated else [])

    def detail(number: int, row: dict) -> list:
        """一个事件在明细表里的一行。参数: number为事件编号；row为事件字段。返回: 文字列表。异常: 无。"""
        start, end = row['start_ns'], row['end_ns']
        first = locator.position(row['rule_id'], start)
        last = locator.position(row['rule_id'], end)
        cells = [str(number), row['rule_id'], seconds(start), seconds(end), '' if end is None else seconds(end - start),
                 STATES.get(row['status'], row['status']), first[0], first[1]]
        return cells + ([first[2]] if locator.dated else []) + [last[0], last[1]] + ([last[2]] if locator.dated else [])

    def jump(number: int, row: dict) -> list | None:
        """跳转规则的事件在Transitions里的一行；不是跳转规则时为None。参数: number为事件编号；row为事件字段。返回: 文字列表或None。异常: 无。"""
        if row['rule_id'] not in jumps:
            return None
        offset, gap = jumps[row['rule_id']]
        moment = row['start_ns'] + offset
        where = locator.position(row['rule_id'], moment)
        update = None if gap is None else moment - gap
        before = locator.position(row['rule_id'], update)
        cells = [str(number), row['rule_id'], seconds(moment), where[0], where[1]] + ([where[2]] if locator.dated else [])
        return cells + [seconds(update), before[0], before[1]] + ([before[2]] if locator.dated else [])

    # 第一遍：规则表、按文件计数表，以及明细与跳转两张表各列的宽度。
    detail_widths = [_width(cell) for cell in detail_head]
    jump_widths = [_width(cell) for cell in jump_head]
    for number, row in events():
        rule = row['rule_id']
        entry = stats.setdefault(rule, [0, 0, None, None])
        entry[0] += 1
        if row['end_ns'] is not None:
            length = row['end_ns'] - row['start_ns']
            entry[1] += length
            entry[2] = length if entry[2] is None else min(entry[2], length)
            entry[3] = length if entry[3] is None else max(entry[3], length)
        # 跳转规则算在跳转时刻所在的文件，其他规则算在开始时刻所在的文件。
        counted = locator.first_file(rule, row['start_ns'] + (jumps[rule][0] if rule in jumps else 0))
        if counted is not None:
            by_file[counted, rule] = by_file.get((counted, rule), 0) + 1
        detail_widths = [max(width, _width(cell)) for width, cell in zip(detail_widths, detail(number, row))]
        cells = jump(number, row)
        if cells is not None:
            jump_widths = [max(width, _width(cell)) for width, cell in zip(jump_widths, cells)]

    lines = ['Chronaxis event report']
    lines += _table([['software', software], ['dataset', facts.dataset],
                     ['times', 'seconds on the analysis time axis, not reset to zero'],
                     ['in file', 'time counted inside that file: the time at the start of an ASC line, or the time shown when the file is opened alone'],
                     ['duration', 'end minus start; it is not the duration calculation, which adds up only the time a condition was known to be true']])
    for source in facts.sources:
        lines += ['', f'Input files ({source.source})']
        if not source.located:
            lines += _table([['no.', 'file', 'location']] + [[str(index), span.name, source.reason]
                                                          for index, span in enumerate(source.files, 1)]) if source.files else [source.reason]
            continue
        from ..input_overview import recorded_text
        lines += _table([['no.', 'file', 'first frame (s)', 'last frame (s)', 'date in file']] + [
            [str(index), span.name, seconds(span.first_ns) or 'no frames', seconds(span.last_ns) or 'no frames',
             'none' if span.anchor_ns is None else recorded_text(span.anchor_ns, True)] for index, span in enumerate(source.files, 1)])
    lines += ['', 'Rules']
    rows = [['rule', 'result', 'count', 'total (s)', 'shortest (s)', 'longest (s)']]
    for rule in stats:
        count, total, shortest, longest = stats[rule]
        status = outcomes.get(rule, ('events_found' if count else 'no_event', count))[0]
        timed = shortest is not None
        rows.append([rule, OUTCOMES.get(status, status), str(count), seconds(total) if timed else '',
                     seconds(shortest) if timed else '', seconds(longest) if timed else ''])
    lines += _table(rows) if len(rows) > 1 else ['no rules in this analysis']
    if facts.rules:
        lines += ['', 'Rule definitions'] + _table([[rule, text] for rule, text, _ in facts.rules])
    located = [span.name for source in facts.sources if source.located for span in source.files]
    lines += ['', 'Count by file (counted in the file where an occurrence starts, or where a transition jumps; '
                  'in an overlap of two files, the earlier one)']
    if located and rule_names:
        lines += _table([['file'] + rule_names] + [[name] + [str(by_file.get((name, rule), 0)) for rule in rule_names] for name in located])
    else:
        lines += [UNAVAILABLE if not located else 'no rules in this analysis']
    lines += ['', 'Occurrences', _line(detail_head, detail_widths)]
    handle.write('\n'.join(lines) + '\n')
    # 第二遍：逐行写明细。
    written = 0
    for number, row in events():
        handle.write(_line(detail(number, row), detail_widths) + '\n')
        written += 1
    # 有跳转规则时再读一遍写Transitions；不把这些行攒在内存里。
    if jumps:
        handle.write('\nTransitions (the jump of each transition rule; last update is the last frame before a signal was lost)\n')
        handle.write(_line(jump_head, jump_widths) + '\n')
        for number, row in events():
            cells = jump(number, row)
            if cells is not None:
                handle.write(_line(cells, jump_widths) + '\n')
    return written
