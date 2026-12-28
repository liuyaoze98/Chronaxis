"""把公共AnalysisRunner的检查、解释和实际分析接到CLI，提供文本和JSON报告。

输入为解析后的命令参数，load_analysis_plan只读取指定JSON/YAML并按配置目录解释来源路径。
validate和explain直接调用同一AnalysisRunner接口，不读取CSV、DBC或旧日志，不建立
运行目录；写了--output时另写一份HTML报告（HTML-REPORT-01/D2），内容与屏幕上的相同，不为它多读任何文件。
序列化逐项选择公开报告字段，不遍历任意对象或另做一套配置校验。
报告中的预算和有效期是声明，execution_ready不证明实际输入已核实。
run先检查输出根与独占工作路径，再交给AnalysisRunner运行，在同一结果上write并关闭。
只有真实关闭成功才打印成功摘要；失败保留原原因链和现存产物，不假报回滚。

本模块仅在实际计划命令时加载；CLI帮助与参数错误仍只需要标准库。
"""

import json
from pathlib import Path
import sys

# 这些接口只有计划命令实际执行时才加载；取得AnalysisRunner类不会创建运行会话。
from . import AnalysisRunner, load_analysis_plan
from .planning.checks import PlanValidationError
from .results.errors import AnalysisError


def validation_json(report) -> dict:
    """保留公共校验报告的全部固定字段和未验证警告。

    参数: report为AnalysisRunner.validate返回的ValidationReport。
    返回: 原生JSON字典；元组和只读映射转换为列表和dict，不改变字段含义。
    异常: 接口不符的编程错误原样传播，不靠反射补缺失属性。
    """
    # 显式白名单避免漏掉能力限制，也避免把内部状态或任意元数据输出到控制台。
    return dict(valid=report.valid, errors=list(report.errors), warnings=list(report.warnings),
                capability_status=dict(report.capability_status), execution_ready=report.execution_ready)


def explanation_json(report) -> dict:
    """将依赖、节点后端、历史需求和预算声明完整交给CLI使用者。

    参数: report为AnalysisRunner.explain返回的ExplainReport。
    返回: 固定JSON字典，节点保持原顺序，plan_identity保持原配置身份。
    异常: 接口不符的编程错误原样传播；不推算实测峰值或来源观测范围。
    """
    # 各节点只含原公开报告字段；state_driver与数值后端沿原报告区别显示。
    nodes = [dict(node_id=node.node_id, node_type=node.node_type, dependencies=list(node.dependencies),
                  unit=node.unit, backend=node.backend) for node in report.nodes]
    requirements = report.input_requirements
    scopes = ([] if requirements is None else [dict(source=item.source, input_check=item.input_check,
        time_scope=item.time_scope, required_aliases=list(item.required_aliases),
        decode_frame_ids=list(item.decode_frame_ids), reasons=list(item.reasons)) for item in requirements.sources])
    if report.intervals is not None and requirements is not None:
        for item,scope in zip(requirements.sources,scopes):
            scope['active']=item.active
    output = dict(source_execution=[dict(item) for item in report.source_execution],
                input_requirements=scopes, validation=validation_json(report.validation), plan_identity=report.plan_identity,
                source_names=list(report.source_names), nodes=nodes,
                history_ns=dict(report.history_ns), budget=dict(report.budget),
                requested_backend=report.requested_backend, selected_backend=report.selected_backend,
                backend_reason=report.backend_reason)
    # 解释已解析的间隔声明，不推测DBC周期或输出第二时间轴。
    if report.intervals is not None:
        choices = {}
        for name, choice in report.intervals.resolved:
            choices[name] = dict(mode=choice.mode, step_ns=choice.step_ns, driver=choice.driver)
        output['intervals'] = choices
    if report.diagnostics is not None:
        output['diagnostics'] = dict(trace=report.diagnostics.trace,
            integrity=report.diagnostics.integrity, retain_work=report.diagnostics.retain_work)
    return output


def configuration_failure(error: ValueError, operation: str) -> tuple:
    """把一个配置错误换成命令行要给出的内容；validate、explain写报告时与主CLI共用，两处的文字与退出码因此相同。

    参数: error (ValueError): 加载或检查配置时的错误；operation (str): 报错开头的词，例如'Plan'。
    返回: (退出码, JSON内容或None, 错误输出的文字)。原因链里有读不到文件时退出码为1，否则为2；不是PlanValidationError时没有JSON内容。
    异常: 无。
    """
    # 共享语法加载增加一层配置错误，仍沿有限原异常链区分真实文件失败。
    file_error = any(isinstance(cause, OSError) for issue in getattr(error, 'diagnostics', (error,)) for cause in _cause_chain(issue))
    document = None
    if isinstance(error, PlanValidationError):
        document = dict(valid=False, errors=[item.to_dict() for item in error.diagnostics])
        if error.blocked_checks:
            document['blocked_checks'] = error.blocked_checks
    return 1 if file_error else 2, document, operation + (' file operation failed: ' if file_error else ' configuration error: ') + str(error)


def run_static_report(arguments: 'argparse.Namespace', given: 'list[str]') -> int:
    """validate、explain写了--output时：屏幕输出照旧，另写一份HTML报告，最后多一行它的路径（HTML-REPORT-01/D2）。

    参数:
        arguments (argparse.Namespace): 解析后的命令参数，output不为None。
        given (list[str]): 命令名起的全部参数，写进报告的命令行。
    返回: 与不写--output时相同的退出码。
    异常: OSError为建不了文件夹或写不出报告；不是PlanValidationError的配置错误与取消原样传播，由主CLI处理。
    配置有错、连计划都建不起来时，两个命令都照样写报告：列出每条报错、位置与改法，正是要检查配置的人想要的；
    explain这时没有东西可说明，但报错的内容与处理和validate完全相同，不另设一条不写的规则。
    """
    from functools import partial
    from .report.check_page import write_check_report, write_problem_report
    from .report.common import TaskClock, command_line, show_and_write
    clock, folder = TaskClock(), Path(arguments.output).absolute()
    # 文件夹在加载配置之前建好，建不了时马上报错。
    folder.mkdir(parents=True, exist_ok=True)
    as_json = arguments.format == 'json'
    common = dict(clock=clock, config=arguments.plan, overrides=dict(backend=arguments.backend, process_count=arguments.process_count))
    with command_line(given):
        try:
            plan, validation, report = _static_reports(arguments)
        except PlanValidationError as error:
            code, document, text = configuration_failure(error, 'Plan')
            show_and_write(document, None if as_json else text, partial(write_problem_report, folder, arguments.command, error, **common), sys.stderr)
            return code
        show_and_write(validation_json(validation) if report is None else explanation_json(report), None if as_json else _static_text(arguments, plan, validation, report),
                       partial(write_check_report, folder, arguments.command, plan, validation, report, **common))
    return _static_code(validation)


def _static_reports(arguments: 'argparse.Namespace') -> tuple:
    """加载配置并检查或说明它，不读数据。

    参数: arguments (argparse.Namespace): 解析后的命令参数。
    返回: (计划, 检查结果, 说明)；validate没有说明，为None。异常: 配置加载错误原样传播。
    """
    # 只构建静态计划和无状态AnalysisRunner；这些步骤不验证来源文件是否存在或可读。
    plan = load_analysis_plan(arguments.plan)
    runner = AnalysisRunner(backend=arguments.backend)
    # 两种命令使用相同有效计划，覆盖后端不会伪造新的配置或输入身份。
    if arguments.command == 'validate':
        return plan, runner.validate(plan, process_count=arguments.process_count), None
    report = runner.explain(plan, process_count=arguments.process_count)
    return plan, report.validation, report


def _static_text(arguments: 'argparse.Namespace', plan: 'AnalysisPlan', validation: 'ValidationReport', report: 'ExplainReport | None') -> str:
    """屏幕上的文字。参数: arguments (argparse.Namespace): 命令参数；plan (AnalysisPlan): 计划；validation (ValidationReport): 检查结果；report (ExplainReport | None): 说明。返回: 多行文字。异常: 无。"""
    from .configuration.explanation import explanation_text, validation_text
    return validation_text(plan, validation) if report is None else explanation_text(plan, report, backend_override=arguments.backend)


def _static_code(validation: 'ValidationReport') -> int:
    """退出码。参数: validation (ValidationReport): 检查结果。返回: 能按现在的写法运行为0，否则为2。异常: 无。"""
    return 0 if validation.valid and validation.execution_ready and not validation.errors else 2


def run_static(arguments: 'argparse.Namespace') -> int:
    """只加载配置并输出共享AnalysisRunner报告，不触碰来源或创建分析产物。

    参数: arguments (argparse.Namespace): 含command=validate或explain、plan路径和可选backend覆盖；没有写output。
    返回: 0表示静态有效且当前有执行路径，2表示报告中存在能力错误。
    异常: 配置加载、依赖、JSON输出或取消错误向主CLI传播，由统一边界处理。
    副作用: 只读取计划JSON、写stdout；来源路径按load_analysis_plan解释，不按CLI另猜。
    """
    plan, validation, report = _static_reports(arguments)
    # 人读输出复用同一计划及报告；机器格式保持明确字段，不重新解析输入。
    if arguments.format=='json':
        print(json.dumps(validation_json(validation) if report is None else explanation_json(report), ensure_ascii=False, allow_nan=False))
    else:
        print(_static_text(arguments,plan,validation,report))
    return _static_code(validation)


def _new_output(arguments) -> Path:
    """在扫描来源前检查可复用输出根和冲突工作路径。

    参数: arguments包含output和可选work_dir，由argparse限定为路径文本。
    返回: 绝对输出Path；不创建目录，工作目录实际分配仍归AnalysisRunner。
    异常: FileExistsError或原lstat错误为文件失败；PlanValidationError为路径冲突。
    """
    output = Path(arguments.output).absolute()
    # 输出根可复用，工作目录仍须独占；两者都保留原来的存在性检查。
    candidates = (output,) if arguments.work_dir is None else (output, Path(arguments.work_dir).absolute())
    if arguments.work_dir is not None:
        work = Path(arguments.work_dir).absolute().resolve()
        destination = output.resolve()
        # AnalysisRunner会先建立work；若它位于output内部，随后发布必因output已存在而失败。
        if work == destination or destination in work.parents:
            raise PlanValidationError('$.cli.work_dir', 'The work folder cannot be the output folder or inside it')
    for path in candidates:
        try:
            # 工作路径必须新建；输出允许已有目录，悬空链接不允许。
            # 最终输出安装的竞态仍由原write检查，运行会话也保留原工作目录检查。
            path.lstat()
        except FileNotFoundError:
            continue
        if path == output and path.is_dir() and not path.is_symlink():
            continue
        raise FileExistsError('The work folder must be new, and the output target must be a folder: ' + str(path))
    return output


def _cause_chain(error) -> tuple:
    """取得有限且不重复的真实cause链，供诊断和致命异常判断共用。

    参数: error为实际异常。返回: 最多16个原异常对象，保持外层到根因顺序。
    异常: 无主动异常；不访问任意业务对象，不解析日志或重建错误。
    """
    chain, seen = [], set()
    current = error
    # 防御外部异常的cause循环；不因诊断无限遍历而阻塞清理或退出。
    while current is not None and id(current) not in seen and len(chain) < 16:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__
    return tuple(chain)


def run_analysis(arguments, given: 'list[str] | None' = None) -> int:
    """复用真实分析和发布，成功关闭所有结果资源后才报告completed。

    参数: arguments (argparse.Namespace): 解析后的命令参数，含plan、output、可选backend及work_dir；输出目录可复用；
        given (list[str] | None): 命令名起的全部参数，写进HTML报告的命令行；None时报告里不写命令行。
    返回: 成功0；已知分析/发布/关闭失败1，并说明输出可能已经发布。
    异常: 配置/路径错误交主CLI分类；取消原样传播；MemoryError及已知编程错误
        的直接或AnalysisError原因链继续抛出，不伪装成普通业务错误。
    副作用: AnalysisRunner建立专用暂存并读来源，write在输出根新增本次文件；不删除已有产物。
    """
    plan = load_analysis_plan(arguments.plan)
    if getattr(arguments, 'event_report', False) and not plan.outputs.event_report:
        # 命令行开关只对本次运行生效；与配置里写outputs.event_report: true走同一条路，限制也相同。
        from dataclasses import replace
        from .planning.checks import PlanValidationError
        if plan.outputs.tables != 'readable_csv':
            raise PlanValidationError('$.outputs.tables', '--event-report is written together with the readable result tables only',
                hint='leave outputs.tables out (readable_csv), or run without --event-report')
        plan = replace(plan, outputs=replace(plan.outputs, event_report=True))
    if getattr(arguments, 'no_report', False):
        # 同样只对本次运行生效；与配置里写outputs.html_report: false走同一条路。
        from dataclasses import replace
        plan = replace(plan, outputs=replace(plan.outputs, html_report=False))
    output = _new_output(arguments)
    runner = AnalysisRunner(backend=arguments.backend)
    manifest = None
    try:
        # 结果拥有其真实仓和资源；write不重新运行来源，退出上下文完成实际close。
        from .can_cli import with_command
        with (with_command(given, plan.outputs.html_report, arguments.plan),
              runner.run(plan, work_dir=arguments.work_dir, process_count=arguments.process_count) as result):
            manifest = result.write(output)
            summary = dict(status=manifest.status, run_id=manifest.run_id,
                plan_identity=result.metadata.plan_hash, backend=result.metadata.backend,
                output=str(manifest.output_dir), manifest=str(manifest.manifest_path),
                row_counts=dict(manifest.row_counts), device_label=result.metadata.device_label)
            if manifest.html_report is not None:
                summary['html_report'] = str(manifest.html_report)
            if result.metadata.analysis_outcome is not None:
                summary['analysis_outcome']=result.metadata.analysis_outcome.to_dict()
            # 与validate相同的DBC无效码判定说明，让只看运行输出的用户也知道排除了哪些码（FIX-INVALID-01/E1）。
            from .planning.reports import dbc_invalid_messages
            invalid_notes = dbc_invalid_messages(plan)
            if invalid_notes:
                summary['dbc_invalid_messages'] = invalid_notes
            # 带引号的数字文字按取值表文字比较，选中的码不是这个数字时提醒（FIX-STATE-01）。
            from .planning.reports import state_text_messages
            text_notes = state_text_messages(plan)
            if text_notes:
                summary['state_text_messages'] = text_notes
            # 规则条件里的时间比较与执行方式（TIME-COND-01）：与validate相同的说明，含不走按列路径的原因。
            from .planning.reports import time_condition_messages
            time_notes = time_condition_messages(plan)
            if time_notes:
                # 运行后各时间比较已换算成分析时间：写实际切点（运行清单的time_condition_notes），末行“在切点上补查”的说明照旧。
                runtime = list(result.metadata.time_condition_notes)
                summary['time_condition_messages'] = runtime + time_notes[-1:] if runtime else time_notes
            # 原帧导出里各条改写的计数（CAN-TOOLS-03/C2），口径与转换命令相同。
            if result.metadata.frame_edits:
                summary['frame_edits'] = [dict(item) for item in result.metadata.frame_edits]
            # 打开校正时各报文的计数器、校验码计数与原文件核对（C3）。
            if result.metadata.frame_protection:
                summary['frame_protection'] = [dict(item) for item in result.metadata.frame_protection]
            # ASC分卷对齐、move_to_follow平移的说明与警告（FIX-RIGID-01/B、VOLUME-JOIN-01）。
            if result.metadata.file_merge_notes:
                summary['file_merge_notes'] = list(result.metadata.file_merge_notes)
            # 各规则与计算状态的说明（英文）：文本摘要总是列出；JSON只在可读结果表时带（与原来相同）。
            from .results.readable_format import outcome_messages
            messages = outcome_messages(result.metadata.analysis_outcome)
            if result.table_format == 'readable_csv':
                summary['result_files'] = [path.name for path in manifest.output_files]
                summary['result_messages'] = messages
            # AI-PROG-01/B1：直接给出本次文件绝对路径、导出位置和各结果表前20行，免去再找、再读文件。
            from .results.run_preview import export_entries, published_files, table_preview
            summary['files'] = published_files(manifest)
            try:
                exports = export_entries(manifest)
                if exports is not None:
                    summary['exports'] = exports
                summary['preview'] = table_preview(result)
            except (AnalysisError, OSError, ValueError, KeyError) as error:
                # 结果已经完整发布；预览只是附加说明，失败时如实写出原因，不把本次运行判为失败。
                summary['preview_error'] = type(error).__name__ + ': ' + str(error)
    except (AnalysisError, OSError) as error:
        chain = _cause_chain(error)
        # AnalysisRunner可能包装构造内存/编程错误；保留该公开异常及原cause，不归类普通失败。
        if any(isinstance(item, (MemoryError, TypeError, AttributeError, AssertionError, NameError)) for item in chain):
            raise
        causes = ' <- '.join(type(item).__name__ + ': ' + str(item).replace('\n', ' ') for item in chain)
        completed = manifest or next((getattr(item, 'completed_manifest') for item in chain
                                      if getattr(item, 'completed_manifest', None) is not None), None)
        if completed is not None:
            print('Results published. Manifest: ' + str(completed.manifest_path) + '; cleanup failed: ' + causes, file=sys.stderr)
            return 1
        # 目录可能已安装后才发生close错误，非零退出不证明输出被撤销。
        print('Analysis or publishing failed (output may already be published; check the folder ' + str(output) + '): ' + causes,
              file=sys.stderr)
        return 1
    # 本行在with真实退出之后，不能提前把analysis_complete当成发布和关闭成功。
    # CAN-TOOLS-01/D3：默认打印给人看的文本；--format json打印原来的一行JSON（含预览）给程序读。
    if getattr(arguments, 'format', 'json') == 'json':
        print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    else:
        from .summary_text import run_text
        print(run_text(summary, messages))
    return 0
