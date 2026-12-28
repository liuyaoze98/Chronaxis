"""把冻结批量计划交给同一调度器并保存完整报告，不重新实现分析算法。

正常返回的BatchReport包含所有独立任务的最终状态。调度或报告写出失败时，
原异常保留batch_report，使调用方能访问已完成结果并重试未关闭的资源。
"""

from dataclasses import replace
from pathlib import Path
from .models import BatchPlan, BatchReport
from .runner import BatchRunner
from .publication import html_report_path, write_batch_report


def run_batch(plan: BatchPlan, output_dir, *, process_count: int | None = None, cancel_event=None, device_label='pending', report: bool = True):
    """运行并发布批量报告。

    参数: plan为load_batch_plan取得的BatchPlan，规定本次独立任务及调度设置；process_count为可选正整数覆盖，None沿用计划；output_dir可复用目录；cancel_event为可选Event；device_label为实际标签；
        report (bool): 是否写HTML报告：批量一份（路径见返回值的html_report），各任务照自己的配置各一份；False时两层都不写。
    返回: BatchReport；failed/cancelled保留在报告，不伪装全部成功。
    异常: TypeError为非BatchPlan或取消对象类型不符；ValueError为无效并发、后端或
        任务声明；目录创建、调度、报告发布错误按原类型传播。单任务失败记录在jobs中，
        不等于本函数抛错。已产生报告后发生基础设施错误时，异常的batch_report保存
        当次实际报告，可检查已完成任务并调用close重试清理。
    """
    if not isinstance(plan, BatchPlan):
        raise TypeError('run_batch needs a BatchPlan')
    if process_count is not None:
        plan = replace(plan, process_count=process_count)
    runner = BatchRunner(plan.process_count, fail_fast=plan.fail_fast, backend=plan.backend)
    try:
        batch = runner.run(plan.jobs, output_dir, cancel_event=cancel_event, device_label=device_label, report=report)
    except BaseException as error:
        batch = getattr(error, 'batch_report', None)
        if batch is not None:
            batch = replace(batch, infrastructure_error=type(error).__name__ + ': ' + str(error))
            error.batch_report = batch
            try:
                batch = _published(batch, write_batch_report(batch))
                error.batch_report = batch
            except BaseException as diagnostic:
                if hasattr(diagnostic, 'published_report_path'):
                    batch = _published(batch, diagnostic.published_report_path)
                    error.batch_report = batch
                error.add_note(('The batch report was published but cleanup failed: ' if hasattr(diagnostic, 'published_report_path')
                                else 'The batch failure report was not published: ') + type(diagnostic).__name__)
        raise
    try:
        batch = _published(batch, write_batch_report(batch))
    except BaseException as error:
        # 已完成任务绝不因汇总文件失败而丢失，未清理资源仍可从原异常恢复。
        if hasattr(error, 'published_report_path'):
            batch = _published(batch, error.published_report_path)
        error.batch_report = batch
        raise
    return batch


def _published(batch: BatchReport, path: Path) -> BatchReport:
    """补上已经写出的文件。参数: batch (BatchReport): 批量结果；path (Path): 已经写出的汇总JSON，HTML报告先于它写出。返回: 带两个路径的BatchReport。异常: 无。"""
    return replace(batch, report_path=path, html_report=html_report_path(batch))
