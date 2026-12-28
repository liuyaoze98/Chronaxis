"""关闭批量汇总JSON后独占安装正式报告，保留各任务已发布的独立输出。

报告只汇总状态、身份和错误，不合并指标或把失败会话当作零结果。沿现有结果
发布使用平台不覆盖移动；不支持的环境明确拒绝，失败暂存保留。
BatchRunner.run为HTML报告留了名字时（默认），同一次发布里另写一份HTML报告，先于JSON出现（HTML-REPORT-01/C4）。
"""

import json
from pathlib import Path
import platform
import tempfile
from .models import BatchReport

HTML_NAME = 'batch_report.html'  # HTML报告没有时间后缀的名字；本批的名单里有它才写报告。


def write_batch_report(report: BatchReport) -> Path:
    """发布带本批时间的汇总文件；BatchRunner.run没有关掉报告时同时发布HTML报告，路径见html_report_path。

    参数: report实际结果。返回: 汇总JSON的实际路径。
    异常: 类型、只读路径、未支持平台、已有目标或原文件错误；关闭失败不安装正式文件。
    副作用: 只写本批目录的唯一暂存文件，失败不删除任务结果或覆盖已有报告。
    """
    return _write_batch_report(report, {})


def html_report_path(report: BatchReport) -> 'Path | None':
    """本批HTML报告的路径。参数: report (BatchReport): 批量结果。返回: 绝对路径，与汇总JSON同一个时间后缀；这一批不写报告时为None。异常: 无；不检查文件是否已经写出。"""
    names = {} if report._publication is None else report._publication.names
    return report.output_dir.absolute() / names[HTML_NAME] if HTML_NAME in names else None


def _write_batch_report(report, extra):
    """先完成可选的 fast 总量计算，再一次发布同一批报告。"""
    if not isinstance(report, BatchReport):
        raise TypeError('needs a BatchReport')
    root = report.output_dir.absolute()
    # 本函数也可独立调用；平台和已有结果的发布规则仍须在此检查。
    from ..results.platform_files import require_publication_platform
    require_publication_platform()
    from ..results.publication import PublicationNames
    publication = report._publication or PublicationNames(root, ('batch_report.json',))
    destination = root / publication.names['batch_report.json']
    from ..results.owned_directory import directory_identity, remove_owned_directory
    temporary = identity = None
    # 编码、写入和真实close全部成功才安装；Windows rename在目标已存在时拒绝。
    try:
        temporary = Path(tempfile.mkdtemp(prefix='.batch-report-', suffix='.incomplete', dir=root))
        identity = directory_identity(temporary)
        with (temporary/'batch_report.json').open('x', encoding='utf-8', newline='') as stream:
            json.dump(dict(report.to_dict(), **extra), stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write('\n')
        names = ('batch_report.json',)
        if HTML_NAME in publication.names:
            # 报告的代码只在要写时加载；名单里JSON在最后，所以它仍然最后出现。
            from ..report.batch_page import write_batch_page
            write_batch_page(temporary / HTML_NAME, report, root, destination)
            names = (HTML_NAME, *names)
        publication.publish(temporary, 'batch_report.json', only=names)
        temporary.rmdir()
        return destination
    except BaseException as error:
        if publication.completed:
            error.published_report_path = destination
        # 不撤销已完成任务；只清理本次报告临时目录，保留最初的写出错误。
        try:
            if temporary is not None and identity is not None:
                remove_owned_directory(temporary, identity)
        except BaseException as cleanup:
            error.add_note('Failed to clean up the temporary batch report: ' + str(cleanup))
        try:
            publication.close()
        except BaseException as cleanup:
            error.add_note('Failed to release the batch name lock: ' + str(cleanup))
        raise
