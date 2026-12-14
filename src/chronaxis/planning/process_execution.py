"""静态检查单会话文件读取并行的支持范围，不打开日志或DBC。

进程数与文件归并分别检查，明确拒绝未接入的来源及嵌套并行。
只声明执行上限，不能凭校验成功证明文件内部有序或实际使用了多个进程。
"""

# 只由独立批量工作进程设置，不读取环境变量或根据CPU数量隐式改变用户配置。
IN_BATCH_WORKER = False


def process_execution_errors(plan):
    """核有效计划的进程与归并声明。参数: plan。返回: 错误tuple。异常: 无输入IO。
    """
    count = plan.execution.process_count
    if type(count) is not int or count < 1:
        return ('execution.process_count需要大于等于1的整数，不接受bool',)
    errors = []
    merged = False
    for source in plan.sources:
        merge = getattr(source.config, 'file_merge', 'concatenate')
        # auto在运行开始时才按文件头选定；选中time_order时由运行前的选择步骤核对同样的条件。
        if merge not in ('auto', 'concatenate', 'time_order'):
            errors.append(source.name + '的file_merge需要auto、concatenate或time_order')
        merged |= merge == 'time_order'
    if (count > 1 or merged) and (len(plan.sources) != 1 or plan.sources[0].source_type not in ('can_blf', 'can_asc', 'asc_or_blf')):
        errors.append('文件并行读取或时间归并当前需要一个ASC/BLF来源；其他来源或多个来源请使用process_count: 1及默认文件接续')
    if count > 1 or merged:
        if IN_BATCH_WORKER:
            errors.append('独立批量工作进程内不再建立文件读取进程池；请直接运行此连续分析计划')
        if any(getattr(source.config,'decode_scope','requested')=='all' for source in plan.sources):
            errors.append('并行读取及时间归并当前需要reader.decode_scope: requested')
    return tuple(errors)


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
    return parallel_point_inputs(chosen) is not None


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
        if source.source_type not in ('can_blf','can_asc','asc_or_blf'):
            continue
        if not isinstance(config,(LegacyCANSpec,CANTextSpec)):
            continue
        if source.source_type=='can_blf' and type(config) is not LegacyCANSpec:
            continue
        if source.source_type!='can_blf' and type(config) is not CANTextSpec:
            continue
        files=config.input_paths if source.source_type=='can_blf' else config.inputs
        requested=plan.execution.process_count
        merge=config.file_merge
        # 接续只有多文件且有效上限大于1才建读取进程；时间归并沿独立工作槽。
        # 纯BLF时间归并且有效上限为1时，普通路径在当前进程内存归并，不建读取进程、不写归并暂存；
        # 只算积分且由auto选中组点并行的计划仍用文件工作进程和暂存。
        from ..execution.serial_time_order import serial_time_order
        effective=min(requested,len(files))
        serial=serial_time_order(tuple(files),merge,requested) and not _point_workers(plan)
        limit=0 if serial else effective if effective>1 or merge=='time_order' else 0
        result.append(dict(source=source.name,file_count=len(files),file_merge=merge,
            read_process_limit=limit,continuous_session=True,
            temporary_merge_files=merge=='time_order' and not serial))
    return tuple(result)
