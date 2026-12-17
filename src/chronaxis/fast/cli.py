"""fast单会话及独立批量命令的JSON响应；静态命令不读取报文文件。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B1：run与batch在原字段之外直接给出本次文件路径、各计算项数值
和各任务结果，数值取自刚写入结果表的同一批行，不回读输入或另算。
"""

import json
from pathlib import Path
import sys

from .can_io import _prepare
from .config import compile_config
from .run import run_prepared
from ..planning.checks import PlanValidationError

# 摘要中最多列出的批量任务数；更多任务见批量报告。
JOB_LIMIT = 20


def execute(args):
    """参数为 CLI 已解析的配置路径和动作。成功返回 0，配置或执行失败返回非零。"""
    try:
        if args.fast_command == 'batch':
            return _batch(args)
        from .session import effective_spec, _worker_process_limit
        spec = effective_spec(compile_config(args.config,_with_database=True), getattr(args,'process_count',None))
        database = spec.pop('_database')
        if args.fast_command != 'run':
            _prepare(spec,database,_programs_checked=True)
    except (ValueError, OSError, TypeError) as error:
        details = {'valid':False,'errors':[item.to_dict() for item in error.diagnostics]
                   if isinstance(error,PlanValidationError) else [{'message':str(error)}]}
        if getattr(error,'blocked_checks',()):
            details['blocked_checks'] = error.blocked_checks
        print(json.dumps(details,ensure_ascii=False),file=sys.stderr)
        return 2
    if args.fast_command == 'run':
        try:
            # 同时取回刚写入结果表的行，摘要直接给出数值，不再回读结果文件。
            path, rows = run_prepared(spec,args.output,engine='base_hpc_v1',database=database,
                                      _programs_checked=True,_return_rows=True)
        except (ValueError,OSError,RuntimeError,ArithmeticError) as error:
            print(json.dumps({'errors':[{'message':str(error)}]},ensure_ascii=False),file=sys.stderr)
            return 1
        response = {'manifest_path':str(path),'files':_published(path),'results':[_plain_row(row) for row in rows]}
    elif args.fast_command == 'explain':
        response = dict(engine='base_hpc_v1', file_policy='single_continuous_session',
                        worker_process_limit=_worker_process_limit(spec['process_count'], len(spec['inputs'])),
                        error_policy='fail_session', evaluation='current_message_before_direction',
                        validity='only_current_message', **spec)
    else:
        response = dict(valid=True,engine='base_hpc_v1')
    if args.fast_command != 'run':
        # fast内联时间归并不创建工作进程，不能套用普通读取的time_order判断。
        from ..process_capabilities import managed_worker_warnings
        hints = managed_worker_warnings(
            _worker_process_limit(spec['process_count'], len(spec['inputs'])) > 0, 'this fast plan')
        if hints:
            response['warnings'] = hints
    # CAN-TOOLS-01/D3：fast run结束时默认打印文本（结果数值直接列出）；--format json与validate、explain仍打印JSON。
    if args.fast_command == 'run' and getattr(args, 'format', 'json') == 'text':
        from ..summary_text import fast_run_text
        print(fast_run_text(response))
    else:
        print(json.dumps(response,ensure_ascii=False,allow_nan=False))
    return 0


def _published(manifest_path: str | Path) -> list[str]:
    """列出fast单会话本次发布的结果表和清单绝对路径。

    参数: manifest_path为run_prepared返回的清单Path。
    返回: [结果表路径..., 清单路径]文本列表；清单不可读时只列清单路径。
    异常: 无主动异常；结果已发布，读取失败不改变本次运行的成功状态。
    """
    manifest_path = Path(manifest_path)
    try:
        # 清单outputs只记录本次结果表的实际文件名；表与清单在同一输出根。
        record = json.loads(manifest_path.read_text(encoding='utf-8'))
        tables = [str(manifest_path.parent / item['name']) for item in record['outputs']]
    except (OSError, ValueError, KeyError, TypeError):
        tables = []
    return tables + [str(manifest_path)]


def _plain_row(row: dict) -> dict:
    """把fast结果行限定为结果表的五个字段，供摘要输出。参数: row为结果行dict。返回: 新dict。异常: 无。"""
    return {key: row.get(key) for key in ('name', 'value', 'unit', 'status', 'reason')}


def _job_summaries(data: dict, rows: dict, limit: int = JOB_LIMIT) -> tuple[list[dict], bool]:
    """按报告顺序列出前limit个任务的状态、结果位置和（如有）结果行。

    参数: data为批量报告JSON；rows为job_id到结果行的映射，未完成任务为None；limit为正整数。
    返回: (任务摘要列表, 是否还有更多任务)。异常: 无主动异常。
    """
    jobs = data.get('jobs', [])
    items = []
    for job in jobs[:limit]:
        item = {key: job.get(key) for key in ('job_id', 'status', 'plan_path', 'input_identity', 'manifest_path', 'error_message')}
        # 只有完成且已取回行的任务才有数值；失败任务保持原错误说明，不补值。
        if rows.get(job.get('job_id')) is not None:
            item['results'] = [_plain_row(row) for row in rows[job['job_id']]]
        items.append(item)
    return items, len(jobs) > limit


def _batch(args):
    """执行一份独立文件清单。CLI 保留实际报告位置，失败和取消返回非零。"""
    from .batch import _run_batch
    # 收集各任务结果小行，仅用于本次命令行摘要；不写入报告。公开run_batch的签名不变。
    rows = {}
    try:
        path = _run_batch(args.config,args.output,total=args.total,process_count=getattr(args,'process_count',None),
                          cancel_event=None,job_rows=rows)
    except BaseException as exc:
        report = getattr(exc,'batch_report',None)
        if report is None:
            raise
        try:
            _print_batch({'status':report.status,'report_path':str(report.report_path),'error':str(exc)}, args)
        finally:
            report.close()
        return 1
    data = json.loads(path.read_text(encoding='utf-8'))
    # 在原状态与报告路径之外列出各任务结果，以及显式--total时报告中的总计。
    jobs, more = _job_summaries(data, rows)
    response = {'status':data['status'],'report_path':str(path),'jobs':jobs,'jobs_more':more}
    if 'totals' in data:
        response['totals'] = data['totals']
    _print_batch(response, args)
    return 0 if data['status']=='completed' else 130 if data['status']=='cancelled' else 1


def _print_batch(response: dict, args: 'argparse.Namespace') -> None:
    """打印fast batch的结束摘要（CAN-TOOLS-01/D3）。

    参数: response (dict): 原来的一行JSON内容；args (argparse.Namespace): 命令行参数，format为text时打印文本。
    返回: None。异常: 无。
    """
    if getattr(args, 'format', 'json') == 'text':
        from ..summary_text import fast_batch_text
        print(fast_batch_text(response))
    else:
        print(json.dumps(response,ensure_ascii=False,allow_nan=False))
