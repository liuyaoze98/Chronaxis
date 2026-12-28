"""`chronaxis batch run`的HTML报告（HTML-REPORT-01/C4）。

2026-12-28 | [school] liuyaoze。
输入: 批量结束时的BatchReport，与batch_report_<时间后缀>.json的来源是同一个对象；另有批量开始的时刻、命令行参数与批量配置文件路径。
输出: batch_report_<时间后缀>.html；先写在本次的临时文件夹里，随后与JSON一起移进输出文件夹，JSON仍然最后出现。
内容: 共有的几块里适用的（运行、设置、提示、运行记录），以及“任务”一块：完成、失败、取消各几个，总耗时，每个任务一行。
    批量自己不读输入文件，各任务读了什么写在各任务自己的报告里，任务表链接到它们。
约束: 不读任何文件；每个任务的状态、耗时、结果文件夹、报错都照BatchJobResult，与JSON里的相同。
"""

from datetime import datetime
from pathlib import Path
from time import perf_counter_ns

from .common import ReportContent, RunInfo, RunTime, count_words, current_command, current_config, elapsed_text, file_link, filled_columns, relative_link, write_report
from .page import Column, Facts, Link, Section, State, Table
from .._version import software_version
from ..results.readable_text import count_text

_KINDS = {'completed': 'good', 'failed': 'bad', 'cancelled': 'warning'}  # 各状态的颜色。


def result_words(report: 'BatchReport') -> State:
    """一句话结果。

    参数: report (BatchReport): 批量结果。
    返回: 状态与个数，例如'completed: 3 jobs'、'failed: 1 of 3 jobs'；没有任务失败、批量本身没有做完时写'failed: the batch itself did not finish'。异常: 无。
    """
    status, total = report.status, len(report.jobs)
    count = sum(job.status == status for job in report.jobs)
    if status == 'completed':
        words = count_words(total, 'job')
    else:
        words = f'{count_text(count)} of {count_words(total, "job")}' if count else 'the batch itself did not finish'
    return State(f'{status}: {words}', _KINDS[status])


def _own_report(job: 'BatchJobResult', folder: Path) -> 'Link | str | None':
    """一个任务自己的报告。

    参数: job (BatchJobResult): 任务结果；folder (Path): 批量报告最终所在的文件夹。
    返回: 显示文件名的相对路径链接；这个任务没有报告时为None，这一格空着。异常: 无。
    """
    if job.html_report is None:
        return None
    target = relative_link(job.html_report, folder)
    return str(job.html_report) if target is None else Link(job.html_report.name, target)


def _job_section(report: 'BatchReport', elapsed_ns: int, folder: Path) -> Section:
    """“任务”一块：合计与任务表。

    参数:
        report (BatchReport): 批量结果。
        elapsed_ns (int): 整个批量的耗时（纳秒）；几个任务同时运行时小于各任务耗时之和。
        folder (Path): 批量报告最终所在的文件夹，链接相对于它。
    返回: Section。异常: 无。
    """
    jobs = report.jobs
    totals = Facts([*((status, count_text(sum(job.status == status for job in jobs))) for status in _KINDS), ('total time', elapsed_text(elapsed_ns))])
    # 全部完成时不留一整列空白的报错；报告一列总在，空着就是这个任务没有报告。
    columns = [(Column('job'), [job.job_id for job in jobs]), (Column('status'), [State(job.status, _KINDS[job.status]) for job in jobs]),
               (Column('time (s)', True), [f'{job.elapsed_seconds:.3f}' for job in jobs]),
               (Column('result folder'), [None if job.output_dir is None else file_link(job.output_dir, folder) for job in jobs]),
               (Column('report'), [_own_report(job, folder) for job in jobs]),
               *filled_columns([(Column('error'), [job.error_message.splitlines() if job.error_message else None for job in jobs])])]
    return Section('jobs', 'Jobs', (totals, Table([column for column, _ in columns], zip(*(values for _, values in columns)))))


def write_batch_page(path: Path, report: 'BatchReport', folder: Path, record: Path) -> Path:
    """写出批量报告。

    参数:
        path (Path): 要新建的文件，在本次的临时文件夹里。
        report (BatchReport): 批量结果，由BatchRunner.run得到（它记下了批量开始的时刻）。
        folder (Path): 批量的输出文件夹，也就是报告最终所在的文件夹，绝对路径。
        record (Path): batch_report_<时间后缀>.json最终的绝对路径。
    返回: path。异常: 见common.write_report。
    """
    finished, (started, began_ns) = datetime.now().astimezone(), report._started
    elapsed = perf_counter_ns() - began_ns
    pending = [job.job_id for job in report.jobs if job.recovery is not None and not job.recovery.closed]
    notes = [None if report.infrastructure_error is None else 'The batch itself failed: ' + report.infrastructure_error,
             'The batch was cancelled before all jobs had run.' if report.cancel_requested else None,
             'Some files or processes of these jobs were still open when this report was written: ' + ', '.join(pending) if pending else None]
    settings = (('stop after the first failure', 'on' if report.fail_fast else None), ('worker processes started', report.worker_process_count), ('output folder', str(folder)))
    return write_report(path, ReportContent(
        task='batch run', result=result_words(report), created=finished, version=software_version(),
        run=RunInfo(RunTime(started, finished, elapsed), current_config(), current_command(), report.process_count), settings=settings,
        sections=(_job_section(report, elapsed, folder),), notes=tuple(filter(None, notes)), records=(record,)), folder)
