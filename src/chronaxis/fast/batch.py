"""先检查整批 fast 配置，再交给文件级工作进程；结果按声明顺序发布。"""

from dataclasses import replace
from pathlib import Path

from ..batch.models import BatchPlan
from ..batch.publication import _write_batch_report
from ..batch.runner import BatchRunner
from ..configuration import ConfigurationError, load_configuration
from ..configuration.diagnostics import locate_error
from ..planning.checks import PlanValidationError, configuration_error
from ..planning.dbc_defaults import scoped_dbc_cache
from .config import compile_config
from .worker import _dbc_digest


@scoped_dbc_cache()
def prepare_batch(plan_path):
    """返回批量计划、按输入顺序的可序列化文件参数及模板标识。此时不读报文。"""
    path = Path(plan_path).absolute()
    try:
        document = load_configuration(path)
    except ConfigurationError as exc:
        raise configuration_error(exc) from exc
    raw = document.data
    try:
        plan = BatchPlan.from_dict(raw,base_dir=path.parent)
        if 'backend' in raw:
            raise PlanValidationError('$.backend','the fast batch entry decides how to run; backend cannot be set')
    except PlanValidationError as exc:
        raise locate_error(exc,document)
    template = 'template' in raw
    specs, errors, blocked = {}, [], []
    for job in plan.jobs:
        try:
            if template:
                from .config import compile_template_plan
                specs[job.job_id] = compile_template_plan(job.plan,template_path=path.parent/raw['template'])
            else:
                specs[job.job_id] = compile_config(job.plan)
            if specs[job.job_id].get('process_count', 1) != 1:
                raise PlanValidationError('$.execution.process_count','an independent fast batch job cannot ask for several processes')
        except PlanValidationError as exc:
            errors.extend(exc.diagnostics)
            blocked.extend(exc.blocked_checks)
    if errors:
        raise PlanValidationError.from_diagnostics(errors,blocked)
    return plan, specs, template


def run_batch(plan_path, output, *, process_count=None, cancel_event=None, total=False):
    """运行独立 fast jobs/template 配置，返回本次带时间的批量报告路径。

    失败或取消任务的报告仍可打开。基础设施异常保留 batch_report 以供检查或重试清理。
    process_count 省略时使用批量计划配置，total 只接收显式布尔值。
    """
    # 公开签名保持不变；命令行摘要经内部入口另取各文件结果小行（AI-PROG-01/B1）。
    return _run_batch(plan_path, output, process_count=process_count, cancel_event=cancel_event, total=total,
                      job_rows=None)


def _run_batch(plan_path: str | Path, output: str | Path, *, process_count: int | None, cancel_event: object | None,
               total: bool, job_rows: dict | None) -> Path:
    """run_batch的实现，另可把各文件结果小行交给调用者。

    参数: plan_path为fast批量YAML/JSON路径（str或Path）；output为可复用的批量结果目录；
        process_count为None（沿用批量计划）或正整数覆盖；cancel_event为None或带is_set的取消事件；
        total为bool，True时对同一模板可比指标求总量；job_rows为None或空dict，给dict时运行后按job_id
        填入各文件结果小行（未完成为None），只供命令行摘要，不写入报告。
    返回: 本次批量报告路径。异常: 同run_batch。
    """
    _job_rows = job_rows
    if type(total) is not bool:
        raise TypeError('total must be true or false')
    plan, specs, template = prepare_batch(plan_path)
    accumulator = outcomes = None
    # 摘要或求总量任一需要时才让工作进程回传小行；两者都不需要时保持原调度。
    if total or _job_rows is not None:
        outcomes = dict.fromkeys(specs)
    if total:
        from .totals import FastTotals
        accumulator = FastTotals.from_specs(specs,template=template)
        if specs:
            digest = _dbc_digest(next(iter(specs.values()))['dbc'])
            for spec in specs.values():
                spec['_dbc_digest'] = digest
    count = plan.process_count if process_count is None else process_count
    runner = BatchRunner(count,fail_fast=plan.fail_fast)
    extra = dict(engine='base_hpc_v1',budget_scope='managed_streaming_per_job')
    try:
        # 只有显式total才让工作进程核对DBC一致性；摘要单独取小行不改变各文件的执行方式。
        report = runner._run(plan.jobs,output,cancel_event=cancel_event,device_label='pending',
                             fast_specs=specs,fast_rows=outcomes,fast_total=total)
    except BaseException as exc:
        report = getattr(exc,'batch_report',None)
        if report is not None:
            try:
                path = _write_batch_report(report,extra)
                exc.batch_report = replace(report,report_path=path)
            except BaseException as publication_error:
                exc.add_note('Cannot finish the batch failure report: ' + str(publication_error))
        raise
    if _job_rows is not None:
        # 交给命令行摘要的是同一批已发布结果行；报告内容不因此增加。
        _job_rows.update(outcomes)
    try:
        if accumulator is not None:
            try:
                extra['totals'] = accumulator.finish(outcomes)
            except OverflowError as exc:
                report = replace(report,infrastructure_error='Total overflow: '+str(exc))
        return _write_batch_report(report,extra)
    finally:
        report.close()
