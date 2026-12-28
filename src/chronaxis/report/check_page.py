"""`chronaxis validate --output`与`chronaxis explain --output`的HTML报告（HTML-REPORT-01/D2）。

2026-12-28 | [school] liuyaoze。
输入: 已加载的计划与检查结果（ValidationReport、ExplainReport），与屏幕文字、JSON输出是同一份；配置有错、没有计划时是那一个配置错误。
输出: 结果文件夹里的validate_report_<时间后缀>.html或explain_report_<时间后缀>.html；这两个命令没有运行记录，文件夹里只多这一个文件。
内容: 抬头写能不能运行；不能时“要改的地方”列出每条报错、位置与改法。explain另有各来源、信号、规则、计算、间隔与设置的说明，
    文字由configuration.explanation排屏幕文字的同一批条目给出；再加各步骤用到的信号与计算后端、要读什么、样本保留多久。
约束: 不读输入文件与DBC，只查文件大小；加载计划时读过什么由planning决定，这里不再读。
"""

from collections.abc import Mapping, Sequence
from pathlib import Path

from .common import InputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, filled_columns, input_file, report_name, time_suffix, write_report
from .page import Column, Facts, Notes, Section, State, Table
from .._version import software_version
from ..configuration.explanation import check_scope, check_words, explanation_groups, size_item
from ..configuration.explanation_items import dbc_files, source_files, time_text

# 各步骤的种类，照ExplainNode.node_type冒号前面的部分；冒号后面是具体做法，写在括号里。
_STEPS = {'derived': 'derived signal', 'transform': 'processed signal', 'aggregation': 'statistic over events', 'rule': 'rule', 'sequence': 'request and response',
          'window': 'window', 'calculation': 'calculation', 'message_calculation': 'per-message calculation', 'output': 'export'}


def _inputs(plan: 'AnalysisPlan') -> tuple:
    """“输入文件”一块。参数: plan (AnalysisPlan): 已加载的计划。返回: InputFile元组；不止一个来源时按来源分组。只查文件大小，文件不在时表里写明。异常: 无。"""
    many = len(plan.sources) > 1

    def row(source: 'SourcePlan', path: Path) -> InputFile:
        """一个文件。参数: source (SourcePlan): 所属的来源；path (Path): 路径。返回: InputFile。异常: 无。"""
        return input_file(path, Path(path).suffix[1:].upper() or 'unknown', group='source ' + source.name if many else None)
    return tuple(row(source, path) for source in plan.sources for path in source_files(source))


def _error_section(errors: Sequence) -> Section:
    """计划已经建好、但按现在的写法不能运行时，“要改的地方”一块。参数: errors (Sequence): 检查结果里的各条英文说明。返回: Section；没有错误时没有内容。异常: 无。"""
    return Section('problems', 'Problems to fix', (Table((Column('no.', True), Column('problem')), ((number, State(text, 'bad')) for number, text in enumerate(errors, 1))),))


def _group_section(title: str, items: Sequence) -> Section:
    """explain里的一组说明。

    参数:
        title (str): 组名，例如'Input signals'。
        items (Sequence): configuration.explanation给出的各条Item。
    返回: Section：有名称的各条排成表，第一段说明是“是什么”，其余各段是细节；不属于哪个名称的话写在表下面。异常: 无。
    """
    named = [item for item in items if item.name is not None]
    # 每一条都只有一段说明时（例如各处的计算间隔），不留一列空白。
    columns = filled_columns([(Column('name'), [item.name for item in named]), (Column('what it is'), [item.parts[0] for item in named]),
                              (Column('details'), [[text for text in (item.joint.join(item.parts[1:]), *item.details) if text] or None for item in named])])
    table = Table([column for column, _ in columns], zip(*(values for _, values in columns)))
    return Section(title.lower().replace(' ', '-'), title, (table, Notes([item.line() for item in items if item.name is None])))


def _step_section(report: 'ExplainReport') -> Section:
    """各步骤用到哪些原始信号、由什么计算。参数: report (ExplainReport): 计划的说明。返回: Section；一步都没有时没有内容。异常: 无。"""
    def kind(text: str) -> str:
        """步骤的种类。参数: text (str): ExplainNode.node_type，例如'rule:condition_duration'。返回: 例如'rule (condition_duration)'。异常: 无。"""
        name, _, method = text.partition(':')
        return _STEPS.get(name, name) + (f' ({method})' if method and name != 'output' else '')
    # 事件与窗口按时间先后逐个推进状态，不归哪个数值后端；state_driver是内部名称，不写给用户看。
    rows = ((node.node_id, kind(node.node_type), ', '.join(node.dependencies), node.unit, 'in time order' if node.backend == 'state_driver' else node.backend)
            for node in report.nodes)
    return Section('steps', 'Steps and the signals they use', (Table((Column('name'), Column('step'), Column('uses'), Column('unit'), Column('computed by')), rows),))


def _reading_section(report: 'ExplainReport') -> Section:
    """运行时要从各来源读什么，样本至少保留多久。参数: report (ExplainReport): 计划的说明。返回: Section；计划不能运行时没有内容。异常: 无。"""
    needs = report.input_requirements
    rows = () if needs is None else ((item.source, item.input_check, item.time_scope, ', '.join(item.required_aliases), ', '.join(f'0x{number:X}' for number in item.decode_frame_ids),
                                      list(item.reasons)) for item in needs.sources)
    sources = Table((Column('source'), Column('input_check'), Column('time_scope'), Column('signals needed'), Column('frame IDs decoded'), Column('why')), rows)
    history = Table((Column('signal'), Column('samples kept for at least')),
                    ((name, 'set at run time from the DBC period' if kept is None else time_text(kept)) for name, kept in report.history_ns.items()), title='How long samples are kept')
    return Section('reading', 'What will be read', (sources, history))


def _explanation_sections(plan: 'AnalysisPlan', report: 'ExplainReport', backend: 'str | None') -> tuple:
    """explain自己的各块。

    参数:
        plan (AnalysisPlan): 已加载的计划。
        report (ExplainReport): 同一计划的说明。
        backend (str | None): 命令行上指定的计算后端；没有指定时为None。
    返回: Section元组，先后与屏幕上的相同，步骤与读取两块排在设置之前。异常: 无。
    """
    groups = explanation_groups(plan, report, backend_override=backend)
    (_, heads), *middle, defaults = groups
    analysis = Section('analysis', 'Analysis', (Facts([(item.name, item.joint.join(item.parts)) for item in heads] + [('plan identity', report.plan_identity)]),))
    return (analysis, *(_group_section(title, items) for title, items in middle), _step_section(report), _reading_section(report), _group_section(*defaults))


def write_check_report(folder: Path, task: str, plan: 'AnalysisPlan', validation: 'ValidationReport', report: 'ExplainReport | None', *, clock: TaskClock,
                       config: 'str | Path', overrides: Mapping) -> Path:
    """配置能加载时，写出validate或explain的报告。

    参数:
        folder (Path): 结果文件夹的绝对路径，已经存在。
        task (str): 'validate'或'explain'。
        plan (AnalysisPlan): 已加载的计划。
        validation (ValidationReport): 检查结果。
        report (ExplainReport | None): 计划的说明；validate没有，为None。
        clock (TaskClock): 从命令开始时计时的时钟；停下的时刻也用作报告的生成时间与文件名里的时间后缀。
        config (str | Path): 配置文件，照用户的写法。
        overrides (Mapping): 命令行上另给的设置，键为backend与process_count；没有给的值为None。
    返回: 报告的绝对路径。
    异常: FileExistsError为已有同名文件；OSError为写不出。传出前写了一半的报告已删除。
    """
    ready = validation.valid and validation.execution_ready and not validation.errors
    sections, facts = [_error_section(validation.errors)], ()
    if report is not None:
        sections += _explanation_sections(plan, report, overrides['backend'])
    else:
        size = size_item(plan)
        facts = ((size.name, size.joint.join(size.parts)),)
    return _write(folder, task, clock, config, overrides, result=State(check_words(validation), 'good' if ready else 'bad'), inputs=_inputs(plan), dbc_files=dbc_files(plan),
                  facts=facts, sections=tuple(sections), notes=(check_scope(plan), *validation.warnings))


def write_problem_report(folder: Path, task: str, error: 'PlanValidationError', *, clock: TaskClock, config: 'str | Path', overrides: Mapping) -> Path:
    """配置有错、加载不了时，写出validate或explain的报告：每条报错、位置与改法，以及因此还没有检查的部分。

    参数:
        folder (Path): 结果文件夹的绝对路径，已经存在。
        task (str): 'validate'或'explain'。
        error (PlanValidationError): 加载时的错误，里面可以有好几条。
        clock (TaskClock): 从命令开始时计时的时钟，见write_check_report。
        config (str | Path): 配置文件，照用户的写法。
        overrides (Mapping): 命令行上另给的设置，见write_check_report。
    返回: 报告的绝对路径。
    异常: 同write_check_report。
    """
    main = str(Path(config).absolute())

    def place(item: 'PlanValidationError') -> 'list | None':
        """出错的位置。参数: item (PlanValidationError): 一条错误。返回: 行列；不在主配置文件里（例如在它导入的文件里）时先写那个文件；都不知道时为None。异常: 无。"""
        words = [] if item.source is None or str(item.source) == main else [str(item.source)]
        if item.location is not None:
            words.append(f'line {item.location.line}, column {item.location.column}')
        return words or None
    errors = error.diagnostics
    # 条目名写在字段下面、种类写在原因下面，不另占两列，改法才不会被挤到要横向滚动的地方；没有内容的列不留空白。
    columns = filled_columns([(Column('no.', True), range(1, len(errors) + 1)), (Column('where'), [place(item) for item in errors]),
                              (Column('field and item'), [[text for text in (item.path, item.object_name) if text] for item in errors]),
                              (Column('problem and its kind'), [[State(item.message, 'bad'), item.code] for item in errors]),
                              (Column('how to fix it'), [item.hint for item in errors]), (Column('current value'), [item.value_preview for item in errors])])
    problems = Table([column for column, _ in columns], zip(*(values for _, values in columns)))
    blocked = Table((Column('field'), Column('why')), ((item['path'], item['reason']) for item in error.blocked_checks), title='Not checked yet')
    return _write(folder, task, clock, config, overrides, result=State(f"the configuration cannot be used: {count_words(len(errors), 'problem')} to fix", 'bad'),
                  sections=(Section('problems', 'Problems to fix', (problems, blocked)),))


def _write(folder: Path, task: str, clock: TaskClock, config: 'str | Path', overrides: Mapping, *, facts: tuple = (), **content: object) -> Path:
    """两种情形共用的部分：运行时间、命令行、设置与写出。

    参数:
        folder (Path): 结果文件夹。
        task (str): 'validate'或'explain'。
        clock (TaskClock): 计时的时钟。
        config (str | Path): 配置文件，照用户的写法。
        overrides (Mapping): 命令行上另给的设置。
        facts (tuple): 设置一块开头另加的(标签, 值)。
        content (object): ReportContent的其余各项。
    返回: 报告的绝对路径。异常: 同write_report。
    """
    time = clock.stop()
    settings = (*facts, ('backend on the command line', overrides['backend']), ('process count on the command line', overrides['process_count']), ('output folder', str(folder)))
    return write_report(folder / report_name(task, time_suffix(time.finished)), ReportContent(
        task=task, created=time.finished, version=software_version(), run=RunInfo(time, config=str(Path(config).absolute()), command=current_command()), settings=settings, **content))
