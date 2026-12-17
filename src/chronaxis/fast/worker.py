"""在本工作进程内执行事先验证的参数，只上传本文件的少量结果。"""
from hashlib import sha256
import os
from pathlib import Path
from time import perf_counter
from .run import run_prepared
from .._batch_worker import _diagnostics
from ..dbc_loading import load_dbc_file

def _run_file(packet, directory, cancel):
    """在已持有该文件的工作进程直接分析并发布。返回任务状态及可选的小型汇总行。"""
    start = perf_counter()
    spec = packet['spec']
    facts = dict(job_id=packet['job_id'],plan_path=packet['path'],input_identity=str(spec['path']))
    try:
        if cancel.is_set():
            raise InterruptedError('Cancelled before the file started')
        database = None
        if packet['total']:
            # 求和要求同一份解码声明。核对本进程实际加载的 DBC，变动则该成员失败。
            import cantools
            dbc = Path(spec['dbc'])
            before = _dbc_digest(dbc)
            database = load_dbc_file(dbc, cantools)
            if before != spec['_dbc_digest'] or _dbc_digest(dbc) != before:
                raise ValueError('The template DBC changed while adding up the totals')
        directory.mkdir(exist_ok=False)
        # 是否回传结果小行由rows单独决定（省略时沿用total）；求总量时调度方同时请求小行。
        value = run_prepared(spec,directory/'output',engine='base_hpc_v1',
                             _return_rows=packet.get('rows', packet['total']), cancel_event=cancel,database=database,
                             _programs_checked=True)
        manifest, rows = value if packet.get('rows', packet['total']) else (value, None)
        return dict(**facts,status='completed',output_dir=manifest.parent,manifest_path=manifest,
                              run_id=directory.name,elapsed_seconds=perf_counter()-start), rows
    except InterruptedError as exc:
        return dict(**facts,status='cancelled',error_type='InterruptedError',
                              error_message=str(exc),elapsed_seconds=perf_counter()-start), None
    except Exception as exc:
        return dict(**facts,status='failed',error_type=type(exc).__name__,
                              error_message=str(exc),elapsed_seconds=perf_counter()-start), None


def _dbc_digest(path):
    """读取解码声明的摘要；只在请求跨文件求和时使用。"""
    with Path(path).open('rb') as source:
        return sha256(source.read()).hexdigest()


def file_response(packet, directory, cancel):
    """仅传已冻结的结果字段；接收方使用与通用批量相同的结果模型校验。"""
    try:
        result, rows = _run_file(packet, directory, cancel)
    except BaseException as exc:
        result = dict(job_id=packet['job_id'],status='failed',plan_path=packet.get('path'),
                      error_type=type(exc).__name__,error_message=str(exc),error_chain=_diagnostics(exc))
        rows = None
    result['worker_pid'] = os.getpid()
    response = ('fast_result', result, False)
    # 请求了小行就附带（失败时为None），调度方按四元消息取回；未请求保持原三元消息。
    return response + (rows,) if packet.get('rows', packet['total']) else response
