"""静态检查单会话文件读取并行的支持范围，不打开日志或DBC。

进程数与文件归并分别检查，明确拒绝未接入的来源及嵌套并行。
只声明执行上限，不能凭校验成功证明文件内部有序或实际使用了多个进程。
"""
from ..sources.frame_kinds import CAN_LOG_SOURCES

# 只由独立批量工作进程设置，不读取环境变量或根据CPU数量隐式改变用户配置。
IN_BATCH_WORKER = False


def process_execution_errors(plan):
    """核有效计划的进程与归并声明。参数: plan。返回: 错误tuple。异常: 无输入IO。
    """
    count = plan.execution.process_count
    if type(count) is not int or count < 1:
        return ('execution.process_count must be an integer of at least 1, not bool',)
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.file_merge_auto import time_order_block, unset_message
    errors = []
    merged = False
    for source in plan.sources:
        merge = getattr(source.config, 'file_merge', 'concatenate')
        if merge not in ('unset', 'concatenate', 'time_order', 'move_to_follow'):
            errors.append(source.name + ': file_merge must be strict_validation, merge_by_time or move_to_follow')
        # 显式merge_by_time（内部time_order）与原time_order相同，单个文件也走按时间排的读取，照原样核对。
        merged |= merge == 'time_order'
        # 没写与move_to_follow只在多个文件时起作用。
        if _file_count(source.config) < 2:
            continue
        # 没写file_merge时默认按时间排（VOLUME-JOIN-01）；做不到时在这里就报错，提示用户选另外两种接法。
        if merge == 'unset':
            reason = time_order_block(plan, source.config)
            if reason:
                errors.append(source.name + ': ' + unset_message(reason))
        if merge == 'move_to_follow' and isinstance(source.config, LegacyCANSpec):
            # 旧profile的BLF链整个来源只有一个偏移，不能逐文件平移；没写source_type时会自动选asc_or_blf。
            errors.append(source.name + ': ' + 'file_merge: move_to_follow needs source_type asc_or_blf (leave source_type out and it is chosen for you)')
    if (count > 1 or merged) and (len(plan.sources) != 1 or plan.sources[0].source_type not in CAN_LOG_SOURCES):
        errors.append('parallel file reading or merging by time needs one ASC/BLF/MF4 source; for other or several sources use process_count: 1 and the default file order')
    if count > 1 or merged:
        if IN_BATCH_WORKER:
            errors.append('a batch worker process does not start its own file reading pool; run this analysis plan directly')
        if any(getattr(source.config,'decode_scope','requested')=='all' for source in plan.sources):
            errors.append('parallel reading and merging by time need reader.decode_scope: requested')
    return tuple(errors)


def _file_count(config: object) -> int:
    """一个来源的文件数。参数: config (object): 来源声明。返回: int；没有文件列表的来源为1。异常: 无。"""
    if hasattr(config, 'input_paths'):
        return len(config.input_paths)
    inputs = getattr(config, 'inputs', None)
    return len(inputs) if type(inputs) is tuple else 1


def _point_workers(plan: 'AnalysisPlan') -> bool:
    """判断计划是否会先走time_order组点并行（该路径单进程也用文件工作进程和暂存）。

    参数: plan为有效计划。返回: bool；原后端为auto且组点并行的静态条件成立时为True。
    异常: 无；后端不可用时按False处理，由原计划校验报错。
    运行时若组点并行的准备阶段不适用，会退回普通路径；这里只给静态声明。
    原帧导出走直接导出时，运行按去掉原帧导出的计划做分析（导出在读取结束后另读文件写出），这里也按那份计划判断；
    否则带原帧导出的纯BLF时间归并计划会被声明成“不建读取进程、不写归并暂存”，与实际运行不符。
    """
    if plan.execution.backend != 'auto':
        return False
    from .backend_selection import execution_plan
    from ..execution.parallel_point_session import parallel_point_inputs
    from ..execution.record_exports import split_frame_export
    try:
        split = split_frame_export(plan)
    except ValueError:
        return False
    if split is not None:
        # 分析部分实际使用的计划。
        plan = split[1]
    try:
        chosen = execution_plan(plan)
    except ValueError:
        return False
    # PERF-ROUND3-01：按列路径处理更快的计划不走组点并行，这里的声明与实际运行保持一致。
    from ..execution.column_session import integrals_by_columns
    return parallel_point_inputs(chosen) is not None and not integrals_by_columns(chosen)


def source_execution_facts(plan):
    """解释文件组织与读取进程上限。参数: 有效计划。返回: 有限dict元组。异常: 无；不读输入。
    """
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.text_can_spec import CANTextSpec
    result=[]
    if type(plan.execution.process_count) is not int or plan.execution.process_count<1:
        return ()
    for source in plan.sources:
        config=source.config
        if source.source_type not in CAN_LOG_SOURCES:
            continue
        if not isinstance(config,(LegacyCANSpec,CANTextSpec)):
            continue
        if source.source_type=='can_blf' and type(config) is not LegacyCANSpec:
            continue
        if source.source_type!='can_blf' and type(config) is not CANTextSpec:
            continue
        files=config.input_paths if source.source_type=='can_blf' else config.inputs
        requested=plan.execution.process_count
        # 没写file_merge（unset）时运行开始才定下是否按时间排，这里按会按时间排给出上限；move_to_follow按先后接续。
        from ..sources.file_merge_auto import file_merge_choice
        merge='time_order' if config.file_merge=='unset' else config.file_merge
        # 接续只有多文件且有效上限大于1才建读取进程；时间归并沿独立工作槽。
        # 纯BLF时间归并且有效上限为1时，普通路径在当前进程内存归并，不建读取进程、不写归并暂存；
        # 只算积分且由auto选中组点并行的计划仍用文件工作进程和暂存。
        from ..execution.serial_time_order import serial_time_order
        effective=min(requested,len(files))
        serial=serial_time_order(tuple(files),merge,requested) and not _point_workers(plan)
        limit=0 if serial else effective if effective>1 or merge=='time_order' else 0
        result.append(dict(source=source.name,file_count=len(files),file_merge=file_merge_choice(config),
            read_process_limit=limit,continuous_session=True,
            temporary_merge_files=merge=='time_order' and not serial))
    return tuple(result)
