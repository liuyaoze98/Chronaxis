"""从严格批量配置调用公共API，打印精简计数并保留完整逐任务报告。

成功退出0、任一任务失败退出1、取消退出130；配置错误沿外层CLI退出2。
输出失败保已完成任务，原异常恢复报告在传播前尝试关闭，不清除诊断文件。
"""

from dataclasses import replace
import json
import os
import sys
from ..planning.checks import PlanValidationError
from ..results.spool import _cleanup_owner
from .api import run_batch
from .config import load_batch_plan
from .runner import _new_root

# 摘要中最多列出的任务数；更多任务见批量报告（AI-PROG-01/B1）。
JOB_LIMIT = 20


def run_batch_cli(arguments, given: 'list | None' = None) -> int:
    """执行真实批量入口。参数: argparse参数；given (list | None): 命令行原来的参数，写进HTML报告，None时报告里不写命令行。返回: 0/1/130。异常: 外层CLI处理的原错或配置错。"""
    plan = load_batch_plan(arguments.plan)
    try:
        if arguments.process_count is not None:
            plan = replace(plan, process_count=arguments.process_count)
        _new_root(arguments.output)
    except ValueError as error:
        raise PlanValidationError('$.cli', str(error)) from error
    label = os.environ.get('CHRONAXIS_DEVICE_LABEL', '').strip() or 'pending'
    page = not getattr(arguments, 'no_report', False)
    from ..can_cli import with_command
    try:
        with with_command(given, page, arguments.plan):
            report = run_batch(plan, arguments.output, device_label=label, report=page)
    except BaseException as error:
        report = getattr(error, 'batch_report', None)
        if report is not None:
            _cleanup_owner(report, error, 'batch_report', 'batch error report')
        raise
    # 一般失败已经清理完；持续故障再尝试，完整报告仍保存初始失败及恢复位置。
    cleanup_failed = False
    try:
        report.close()
    except Exception as error:
        cleanup_failed = True
        print('Failed to clean up the batch results: ' + type(error).__name__ + ': ' + str(error), file=sys.stderr)
    document = report.to_dict()
    # AI-PROG-01/B1：按报告顺序列出前20个任务的状态、结果清单与错误，免去再打开报告查找；完整列表仍在报告中。
    jobs = [{key: job.get(key) for key in ('job_id', 'status', 'plan_path', 'input_identity', 'manifest_path', 'error_message')}
            for job in document['jobs'][:JOB_LIMIT]]
    summary = dict(status=report.status, counts=document['counts'],
        output=str(report.output_dir), report=str(report.report_path),
        cleanup_pending=cleanup_failed, device_label=label,
        jobs=jobs, jobs_more=len(document['jobs']) > JOB_LIMIT)
    if report.html_report is not None:
        summary['html_report'] = str(report.html_report)
    # CAN-TOOLS-01/D3：默认打印给人看的文本；--format json打印原来的一行JSON给程序读。
    if getattr(arguments, 'format', 'json') == 'json':
        print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    else:
        from ..summary_text import batch_text
        print(batch_text(summary))
    if cleanup_failed or report.status == 'failed':
        return 1
    return 130 if report.status == 'cancelled' else 0
