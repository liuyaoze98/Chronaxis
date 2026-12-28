"""`chronaxis run`的HTML报告（HTML-REPORT-01/C1）。

2026-12-28 | [school] liuyaoze。
输入: 运行信息RunMetadata、运行结束时取好的事实RunFacts，以及整理结果表的同一遍里逐行交来的内容：每个事件的起止、每项不完整的计算、各结果表的每一行。
输出: run_report_<时间后缀>.html；先写在本次的临时文件夹里，随结果文件一起移进结果文件夹。
内容: 共有的七块之外，有“信号”“定义”“规则”“事件时间线”“结果表”“数据质量”几块，写了导出时还有run_exports给出的“导出”“改写”“校正”，没有内容的不出现。
流程: 发布结果时先建RunReport；results.readable.ReadableWriter每读到一行就交给它：汇总与时间线只累计，结果表的行写成临时文件夹里的片段，
    都不留在内存里；各文件的最终名字定下来以后write_page拼出整页，片段随即删掉。
约束: 不读输入文件，只查文件大小；数值照结果行，只做求和与比较。多个会话时按会话分开，只有一个会话时页面上不出现这一层。
"""

from datetime import datetime
from pathlib import Path
from shutil import rmtree
from time import perf_counter_ns

from .common import (CHART_ITEMS, ID_ROWS, RESULT_ROWS, OutputFile, ReportContent, RunInfo, RunTime, count_words, current_command, current_config, input_file, logical_name,
                     write_report)
from .figures import PLOT_WIDTH, ChartRow, RowShaper, block_chart
from .page import Column, Facts, Figure, Link, Notes, Section, State, StoredTable, Table
from .run_facts import moment_text
from ..results.readable_format import OUTCOMES, outcome_messages, percent_text, seconds
from ..results.readable_text import count_text, table_words

# 各结果表的小标题，先后就是页面上的先后；说法与结果文件名对应。
_TABLES = {'calculations': 'Session results', 'events': 'Events', 'segments': 'Windows', 'sequences': 'Pairs', 'aggregations': 'Aggregations'}
# 结果表里写数的列除了带单位的和编号，还有聚合表里的结果与这些个数。
_COUNTS = ('Result', 'Candidates', 'Used', 'Partial values used', 'Matched', 'Timed out', 'Not enough data', 'Pending')


class _Rule:
    """一条规则在一个会话里的次数、持续时间与时间线上的一行；时长的算法与文本事件报告相同：只有一个时刻的事件只计次数。"""

    def __init__(self, span: 'tuple | None'):
        """还没有事件。参数: span (tuple | None): 时间线的(起点, 终点)纳秒；不画时间线时为None。返回: None。异常: 无。"""
        self.count = self.total = 0
        self.shortest = self.longest = None  # 还没有带结束时刻的事件时为None。
        self.row = None if span is None else RowShaper(*span, PLOT_WIDTH, CHART_ITEMS)

    def add(self, start: int, end: 'int | None') -> None:
        """计入一个事件。参数: start (int): 开始时刻（纳秒）；end (int | None): 结束时刻，只有一个时刻的事件为None。返回: None。异常: 无。"""
        self.count += 1
        if self.row is not None:
            self.row.add(start, end)
        if end is None:
            return
        length = end - start
        self.total += length
        # 每个事件都经过这里，比较比调用min、max快。
        if self.shortest is None:
            self.shortest = self.longest = length
        elif length < self.shortest:
            self.shortest = length
        elif length > self.longest:
            self.longest = length

    def cells(self) -> tuple:
        """表里的四格。参数: 无。返回: (次数, 合计, 最短, 最长)，后三个是秒的文字；没有带结束时刻的事件时为空。异常: 无。"""
        timed = self.shortest is not None
        return count_text(self.count), seconds(self.total) if timed else None, seconds(self.shortest), seconds(self.longest)


class RunReport:
    """一次分析的报告：先逐行收下要用的内容，最后写成一页。只能写一次。"""

    name = logical_name('run')  # 报告在临时文件夹里的名字；发布时加上时间后缀。
    scratch = '.report'  # 临时文件夹里放结果表片段的文件夹；写完页面就删掉，不发布。

    def __init__(self, facts: 'RunFacts', metadata: 'RunMetadata', directory: Path):
        """记下事实，还没有任何结果。

        参数:
            facts (RunFacts): 运行结束时取好的事实。
            metadata (RunMetadata): 这次运行的信息，与运行清单里的相同。
            directory (Path): 本次发布的临时文件夹。
        返回: None。异常: 无。
        """
        self.facts, self.metadata, self.directory = facts, metadata, directory
        self.varying = ()  # 有几种取值的身份：((字段名, 表头), ...)，由整理结果表的代码在交来第一行之前填好；只有一个会话时为空。
        self._rules = {}  # 会话 -> {规则名: _Rule}；会话用有几种取值的那几个身份的值表示。
        self._tables = {}  # (会话, 结果表名) -> StoredTable；一张表里会话各列一张。
        self._charts = None  # 事件曲线（curves.EventCharts）；这次运行没有留下曲线的数据时为None。
        if facts.curves is not None and facts.curves.capture.usable and facts.span is not None:
            from .curves import EventCharts
            self._charts = EventCharts(facts)
        self._incomplete = {}  # (会话, 计算名, 范围, 状态, 原因) -> [个数, 最低覆盖率或None]。

    def _session(self, row: dict) -> tuple:
        """一行结果属于哪个会话。参数: row (dict): 结果行的平坦字段。返回: 有几种取值的那几个身份的值；只有一个会话时为空元组。异常: 无。"""
        return tuple(row[name] for name, _ in self.varying)

    def add_event(self, row: dict) -> None:
        """收下一个事件。参数: row (dict): 事件的平坦字段。返回: None。异常: 无。"""
        session, name = self._session(row) if self.varying else (), row['rule_id']
        rules = self._rules.get(session)
        if rules is None:
            rules = self._rules[session] = {}
        rule = rules.get(name)
        if rule is None:
            rule = rules[name] = _Rule(self.facts.span)
        rule.add(row['start_ns'], row['end_ns'])
        if self._charts is not None:
            self._charts.add(session, name, row['start_ns'], row['end_ns'])

    def begin_table(self, table: str, columns: 'Sequence') -> 'Callable':
        """准备收下一张结果表的各行。

        参数:
            table (str): 结果表名，例如'events'。
            columns (Sequence): 表头，与结果CSV的完全相同；多个会话时最前面几列是身份。
        返回: 收一行的函数，参数是这一行各格的内容，与CSV的一行相同。异常: 无。
        """
        heads, width = tuple(Column(title, title.endswith((')', ' no.')) or title.startswith('Excluded by ') or title in _COUNTS) for title in columns), len(self.varying)

        def stored(session: tuple) -> StoredTable:
            """建一个会话的表。参数: session (tuple): 见_session。返回: 还没有行的StoredTable，已经登记。异常: 无。"""
            found = self._tables[session, table] = StoredTable(self.directory / self.scratch / f'{len(self._tables)}.part', heads, RESULT_ROWS)
            return found
        if not width:
            return self._linking(stored(()).add, table, columns)

        def add(cells: list) -> None:
            """按最前面几列的身份交给那个会话的表。参数: cells (list): 一行各格的内容。返回: None。异常: 同StoredTable.add。"""
            session = tuple(cells[:width])
            (self._tables.get((session, table)) or stored(session)).add(cells)
        return self._linking(add, table, columns)

    def _linking(self, add: 'Callable', table: str, columns: 'Sequence') -> 'Callable':
        """事件表的行在交给表之前，给有图的事件的编号加上链接；别的表、没有曲线时原样返回。

        参数: add (Callable): 收一行的函数；table (str): 结果表名；columns (Sequence): 表头。返回: 收一行的函数。异常: 无。
        """
        charts = self._charts
        if charts is None or table != 'events':
            return add
        number, titles = columns.index('Event no.'), ('Start file', 'Start time in file (s)')
        where = tuple(map(columns.index, titles)) if titles[0] in columns else None

        def linked(cells: list) -> None:
            """收一行；这一行的事件刚由add_event交来过。参数: cells (list): 一行各格的内容。返回: None。异常: 同StoredTable.add。"""
            add(cells if charts.waiting is None else charts.linked(cells, number, where))
        return linked

    def add_incomplete(self, row: dict, name: str, scope: str, state: str, reason: str) -> None:
        """收下一项状态不是complete的计算结果；同样的计算、状态与原因只累计个数，所以占的内存与结果行数无关。

        参数:
            row (dict): 结果行的平坦字段，取会话与覆盖率。
            name (str): 计算的名称。
            scope (str): 算在什么范围上，例如'event'。
            state (str): 状态，写法与结果表相同。
            reason (str): 原因，写法与结果表相同，不带覆盖率的数。
        返回: None。异常: 无。
        """
        entry = self._incomplete.setdefault((self._session(row), name, scope, state, reason), [0, None])
        entry[0] += 1
        coverage = row.get('coverage')
        if coverage not in (None, ''):
            entry[1] = coverage if entry[1] is None else min(entry[1], coverage)

    def _title(self, session: tuple) -> 'str | None':
        """一个会话的小标题。参数: session (tuple): 见_session。返回: 例如'Session day_2'；只有一个会话时为None。异常: 无。"""
        return ', '.join(f'{label} {value}' for (_, label), value in zip(self.varying, session)) or None

    def _signal_section(self) -> Section:
        """“信号”一块。参数: 无。返回: Section；没有信号时没有内容。异常: 无。"""
        signals = self.facts.signals
        # 只有一个来源时不留一整列相同的名字。
        many = len({item.source for item in signals}) > 1
        columns = [Column('signal'), *([Column('source')] if many else ()), Column('read from'), Column('unit'), Column('expires after')]
        return Section('signals', 'Signals', (Table(columns, ((item.name, *([item.source] if many else ()), item.place, item.unit, item.valid_for) for item in signals),
                                                    limit=ID_ROWS),))

    def _definition_section(self) -> Section:
        """“定义”一块：派生量、计算、窗口、配对各一张表。参数: 无。返回: Section；一种都没有时没有内容。异常: 无。"""
        return Section('definitions', 'Definitions', [Table((Column('name'), Column('what it is')), rows, title=title) for title, rows in self.facts.definitions])

    def _rule_section(self) -> Section:
        """“规则”一块：说明、结果、次数与持续时间；多个会话时说明与结果写一张表，次数与时间每个会话一张。参数: 无。返回: Section；没有规则时没有内容。异常: 无。"""
        outcome = self.metadata.analysis_outcome
        results = {} if outcome is None else {item.rule_id: OUTCOMES[item.status] for item in outcome.rules}
        durations = (Column('count', True), Column('total (s)', True), Column('shortest (s)', True), Column('longest (s)', True))
        head = (Column('rule'), Column('what it looks for'), Column('result'))
        none = _Rule(None)

        def row(name: str, parts: tuple) -> tuple:
            """说明与结果三格。参数: name (str): 规则名；parts (tuple): 说明的各段文字。返回: 三格。异常: 无。"""
            return name, list(parts), results.get(name)
        if len(self._rules) < 2:
            counted = next(iter(self._rules.values()), {})
            return Section('rules', 'Rules', (Table(head + durations, ((*row(name, parts), *counted.get(name, none).cells()) for name, parts in self.facts.rules)),))
        tables = [Table(head, (row(name, parts) for name, parts in self.facts.rules))]
        for session, counted in self._rules.items():
            tables.append(Table((Column('rule'), *durations), [(name, *counted.get(name, none).cells()) for name, _ in self.facts.rules], title=self._title(session)))
        return Section('rules', 'Rules', tables)

    def _input_times(self) -> list:
        """各输入文件的帧数与首末时间。请求了文本事件报告时，读取过程没有留下的首末时间取那时已经读好的。

        参数: 无。返回: InputFact的列表，先后照配置。异常: 无；不读输入文件。
        """
        known = {}
        if self.metadata.event_report is not None:
            for source in self.metadata.event_report.sources:
                known.update({(source.source, item.path): (item.first_ns, item.last_ns) for item in source.files})
        items = []
        for item in self.facts.files:
            first, last = known.get((item.source, item.path), (None, None)) if item.first_ns is None else (item.first_ns, item.last_ns)
            items.append(item.replace(first_ns=first, last_ns=last))
        return items

    def _file_rows(self) -> list:
        """时间线下面表示输入文件的行：每个来源一行，一个文件一段。

        参数: 无。返回: ChartRow的列表；有的文件不知道首末时间的来源没有这一行，里面没有帧的文件不画。异常: 无。
        """
        sources = {}
        for item in self._input_times():
            sources.setdefault(item.source, []).append(item)
        return [ChartRow('input files' if len(sources) == 1 else 'input files of ' + name, [(item.first_ns, item.last_ns) for item in files if item.first_ns is not None], 'file')
                for name, files in sources.items() if any(item.first_ns is not None for item in files) and all(item.first_ns is not None or item.frames == 0 for item in files)]

    def _timeline_section(self) -> Section:
        """“事件时间线”一块：每个会话一张图，每条规则一行，最下面是输入文件；再下面是各信号的总览。

        参数: 无。返回: Section；没有事件或没有可画的时间范围时没有内容。异常: 无。
        """
        span, dated, figures, below = self.facts.span, self.facts.recorded is not None, [], self._file_rows()
        axis = ('The recorded date and time; the result tables give the same times in seconds.' if dated else
                'Seconds on the analysis time axis, the same as in the result tables.')
        for session, counted in self._rules.items() if span is not None else ():
            rows = [*(ChartRow(name, counted[name].row.shapes() if name in counted else ()) for name, _ in self.facts.rules), *below]
            chart = block_chart(rows, *span, dated=dated, limit=CHART_ITEMS, label='Events of each rule over time')
            notes = (axis, 'A line is an event with a single time.',
                     'Gray blocks show the time that each input file covers.' if below else '',
                     'Light and dark gray take turns, so you can see where one file ends and the next begins.' if any(len(row.items) > 1 for row in below) else '', chart.note)
            figures.append(Figure(chart.markup, self._title(session), ' '.join(filter(None, notes))))
        if self._charts is not None:
            from .curves import Overview
            figures.append(Overview(self._charts))
        return Section('timeline', 'Event timeline', figures)

    def _result_section(self, names: dict, files: dict) -> Section:
        """“结果表”一块：各表的行与结果CSV相同；多个会话时按会话分开。

        参数:
            names (dict): 临时文件夹里的名字到最终名字。
            files (dict): 结果表名到(临时文件夹里的文件名, 是不是列与报告里相同的可读结果表)。
        返回: Section；一行结果都没有时没有内容。异常: 无。
        """
        parts = []
        for session in dict.fromkeys(session for session, _ in self._tables):
            for table, title in _TABLES.items():
                part = self._tables.get((session, table))
                if part is None:
                    continue
                part.title = ': '.join(filter(None, (self._title(session), title)))
                file, same = files[table]
                link = Link(names[file], names[file])
                if same:
                    part.full = link
                else:
                    part.advice = ('All of them are in ', link, ', which has other columns.')
                if table == 'events' and self._charts is not None:
                    part.note = self._charts.table_note()
                parts.append(part)
        return Section('results', 'Results', parts)

    def _quality_section(self) -> Section:
        """“数据质量”一块：各种状态的计算各有几项、最低覆盖率、不完整的计算与原因、各规则的结果说明、帧格式、分卷衔接与时间条件的说明。

        参数: 无。返回: Section。异常: 无。
        """
        metadata, outcome = self.metadata, self.metadata.analysis_outcome
        facts = []
        if outcome is not None and outcome.complete + outcome.partial + outcome.indeterminate:
            facts = [('complete results', count_text(outcome.complete)), ('partial results', count_text(outcome.partial)),
                     ('indeterminate results', count_text(outcome.indeterminate)), ('results without data', count_text(outcome.no_observation)),
                     ('lowest valid coverage', None if outcome.lowest_coverage is None else percent_text(outcome.lowest_coverage))]
        keys = [label.lower() for _, label in self.varying]
        columns = (*(Column(label) for label in keys), Column('calculation'), Column('scope'), Column('status'), Column('reason'), Column('how many', True),
                   Column('lowest valid coverage', True))
        rows = ((*session, name, scope, state, reason, count_text(count), None if lowest is None else percent_text(lowest))
                for (session, name, scope, state, reason), (count, lowest) in self._incomplete.items())
        times = metadata.time_condition_notes + (self.facts.time_notes if metadata.time_condition_notes else ())
        return Section('quality', 'Data quality', (
            Facts(facts), Table(columns, rows, title='Results that are not complete'), Notes(outcome_messages(outcome), title='Results in words'),
            Notes(metadata.limitations, title='Frame format'), Notes(metadata.file_merge_notes, title='How the files were joined'),
            Notes(times, title='Time conditions')))

    def _chart_section(self) -> tuple:
        """“事件曲线”一块。参数: 无。返回: 一个Section，或者没有曲线的数据、没有事件有图时为空。异常: 无；图在写页面时才画。"""
        if self._charts is None or not self._charts.has_content():
            return ()
        self._charts.set_titles(self._title)
        return Section('charts', 'Event charts', (self._charts,)),

    def _curve_notes(self) -> tuple:
        """没有曲线，或有的信号没有画时的原因，写在提示里。参数: 无。返回: 各条文字。异常: 无。"""
        curves = self.facts.curves
        problem = None if curves is None else curves.capture.problem
        return (*self.facts.curve_notes, *(() if problem is None else ('This report has no curves. ' + problem,)))

    def write(self, destination: Path, names: dict, outputs: 'Sequence', counts: dict, files: dict) -> Path:
        """拼出整页，写进临时文件夹；结果表的片段用完就删掉。

        参数:
            destination (Path): 结果文件夹的绝对路径。
            names (dict): 临时文件夹里的名字到最终名字，由PublicationNames分配；运行清单也在里面。
            outputs (Sequence): 各结果文件(临时文件夹里的名字, 字节数, 行数或None)，先后与运行清单相同。
            counts (dict): 各结果表的行数，与运行清单相同。
            files (dict): 见_result_section。
        返回: 临时文件夹里报告的路径。异常: 见write_report；OSError另有读不了导出索引的情形。
        """
        facts, metadata = self.facts, self.metadata
        finished = datetime.now().astimezone()
        time = RunTime(datetime.fromisoformat(metadata.started_at).astimezone(), finished, perf_counter_ns() - facts.began_ns)
        many, exports = len({item.source for item in facts.files}) > 1, ()
        if 'exports' in names:
            # 没有导出时不加载这部分代码。
            from .run_exports import export_sections
            exports = export_sections(self.directory, facts.exports, metadata, destination / names['exports'])
        content = ReportContent(
            task='run', result=State('completed: ' + table_words(counts), 'good'), created=finished, version=metadata.software_version,
            run=RunInfo(time, current_config(), current_command(), metadata.process_count, metadata.backend),
            inputs=tuple(input_file(item.path, Path(item.path).suffix[1:].upper() or 'unknown', frames=item.frames,
                                    first=moment_text(item.first_ns, facts.recorded), last=moment_text(item.last_ns, facts.recorded),
                                    group='source ' + item.source if many else None) for item in self._input_times()),
            dbc_files=facts.dbc_files, settings=(*facts.settings, ('worker processes started', metadata.worker_process_count), ('output folder', str(destination))),
            outputs=tuple(OutputFile(destination / names[name], size, count, 'export' if name == 'exports.jsonl' else 'row') for name, size, count in outputs),
            notes=(*facts.notes, *self._curve_notes()), records=(destination / names['run_manifest.json'],),
            sections=(self._signal_section(), self._definition_section(), self._rule_section(), self._timeline_section(), self._result_section(names, files),
                      self._quality_section(), *exports, *self._chart_section()))
        page = write_report(self.directory / self.name, content, destination)
        if (self.directory / self.scratch).exists():
            rmtree(self.directory / self.scratch)
        return page
