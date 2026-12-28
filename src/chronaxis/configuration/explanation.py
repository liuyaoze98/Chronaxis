"""把已验证的分析声明讲成人可阅读的步骤；不加载来源、不展开运行时数据。

文本与JSON报告使用同一计划和能力报告。这里仅翻译已知术语、格式化精确时间，
并从原始声明区分显式设置与默认设置，不建立另一套配置默认值或执行规则。
说明先排成一条条Item（名称加几段话），屏幕文字与HTML报告（HTML-REPORT-01/D2）都从它写出，所以内容相同。
各来源、信号、规则、计算的条目由explanation_items给出，分析的HTML报告也用那一份；这里按explain、validate的先后组成整篇。
"""
from ..sources.frame_kinds import CAN_SOURCES
from .explanation_items import (OPERATIONS, SOURCES, Item, calculation_items, channel_text, derived_items, export_items, range_item, rule_items, sentence, sequence_items,
                                setting_item, setting_text, signal_place, source_files, time_text, window_items)


def check_words(validation: 'ValidationReport') -> str:
    """能不能运行的一句话。参数: validation (ValidationReport): 检查结果。返回: 英文句子。异常: 无。"""
    return ('Static check passed: the configuration can run as written.' if validation.valid and validation.execution_ready
            else 'Static check failed: fix the problems below.')


def check_scope(plan: 'AnalysisPlan') -> str:
    """这次检查读过什么、没有核对什么。参数: plan (AnalysisPlan): 已加载的计划。返回: 英文句子。异常: 无。"""
    # 测量信号来源在编译时要读文件里的通道说明才知道类型与单位；数据本身仍没有读。
    return (('This check read the channel descriptions of the MDF files, but no data and no other log, signal table or DBC'
             if any(source.source_type=='signal_mdf' for source in plan.sources) else 'This check did not read any log, signal table or DBC')
            +'; real fields, data coverage and peak memory are not checked.')


def _validation_lines(plan: 'AnalysisPlan',validation: 'ValidationReport'):
    """保留报告中全部错误与限制。参数: plan为已加载的计划；validation为ValidationReport。返回: 文本行。异常: 无。"""
    return [check_words(validation),*('Error: '+message for message in validation.errors),
            check_scope(plan),*('Note: '+message for message in validation.warnings)]


def size_item(plan: 'AnalysisPlan') -> Item:
    """分析的名称与它有几个来源、信号、规则、计算。参数: plan (AnalysisPlan): 已加载的计划。返回: Item。异常: 无。"""
    return Item('Analysis '+plan.dataset.dataset_id,(f'{len(plan.sources)} source(s)',f'{len(plan.signals)} signal(s)',f'{len(plan.rules)} event rule(s)',
        f'{len(plan.calculations)+len(plan.message_calculations)} calculation(s)'),joint=', ')


def validation_text(plan: 'AnalysisPlan',validation: 'ValidationReport') -> str:
    """生成简短校验说明。参数: plan (AnalysisPlan): 已加载的计划；validation (ValidationReport): 对它的检查结果。返回: 多行文本。异常: 无。"""
    return '\n'.join([size_item(plan).line()+'.',*_validation_lines(plan,validation)])


def explanation_text(plan: 'AnalysisPlan',report: 'ExplainReport',*,backend_override: 'str | None'=None) -> str:
    """按输入→信号→事件→计算→输出说明同一有效计划，排成屏幕文字。

    参数:
        plan (AnalysisPlan): 已加载的计划。
        report (ExplainReport): 对它的说明，含检查结果。
        backend_override (str | None): 命令行上指定的计算后端；没有指定时为None。
    返回: 多行文本。
    异常: 内部接口不符传播，不用默认文案掩盖未实现类型；无输入I/O。
    """
    lines=[]
    for title,items in explanation_groups(plan,report,backend_override=backend_override):
        # 开头几条没有组名，不缩进。
        if title is not None:
            lines.append(title+':')
        for item in items:
            lines.append(('' if title is None else '  ')+item.line())
            lines.extend('    '+detail for detail in item.details)
    lines.append('Check result:')
    lines.extend(_validation_lines(plan,report.validation))
    return '\n'.join(lines)


def explanation_groups(plan: 'AnalysisPlan', report: 'ExplainReport', *, backend_override: 'str | None' = None) -> list:
    """检查结果之外的全部说明，屏幕文字与HTML报告共用。

    参数:
        plan (AnalysisPlan): 已加载的计划。
        report (ExplainReport): 同一计划的说明。
        backend_override (str | None): 命令行上指定的计算后端；没有指定时为None。
    返回: [(组名, Item列表), ...]，先后固定；第一组没有组名，为None。没有派生量时没有Derived signals一组。
    异常: 内部接口不符传播，不用默认文案掩盖未实现类型；无输入I/O。
    """
    dataset=plan.dataset
    groups=[(None,[Item('Analysis '+dataset.dataset_id,('entity '+dataset.entity,'session '+dataset.session_id),joint=', '),range_item(plan)])]
    items=[]
    groups.append(('Sources',items))
    for source in plan.sources:
        config=source.config
        paths='data written in the config' if source.source_type=='memory' else ', '.join(map(str,source_files(source)))
        details=[]
        if source.source_type in CAN_SOURCES:
            details.append(channel_text(config)+('' if config.dbc_path is None else ' (signal settings left out are read from the DBC when needed; no frames were read)'))
        execution=next((item for item in report.source_execution if item['source']==source.name),None)
        if execution is not None:
            # 接法说明用英文（VOLUME-JOIN-01新写的文字）；file_merge为显示给用户的取值。
            choice=execution['file_merge']
            merge=('file_merge: strict_validation (files read in the given order)' if choice=='strict_validation' else
                   'file_merge: move_to_follow (each file is moved to follow the one before; shifts are worked out at run start)'
                   if choice=='move_to_follow' else
                   'file_merge: merge_by_time (frames sorted by time; may write temporary files)' if execution['temporary_merge_files'] else
                   'file_merge: merge_by_time (frames sorted by time in memory)')
            details.append(f"{execution['file_count']} files; {merge}; read process limit {execution['read_process_limit']}; kept as one continuous session (input times not checked yet)")
        items.append(Item(source.name,(SOURCES[source.source_type],paths,f'time unit {source.time_unit}, offset {time_text(config.offset_ns)}'),details=tuple(details)))
    items=[]
    groups.append(('Input signals',items))
    signal_paths={}
    for index,raw in enumerate(plan.raw_config.get('signals',())):
        if 'signals' in raw:
            for child_index,child in enumerate(raw['signals']):
                signal_paths[child['name']]=('signals',index,'signals',child_index)
        else:
            signal_paths[raw['name']]=('signals',index)
    source_types={source.name:source.source_type for source in plan.sources}
    for index,item in enumerate(plan.signals):
        signal=item.definition
        # 未读DBC时直说等待周期，不把None展示为没有有效期或假定无限保持。
        validity = ('3 times the DBC period (set at run time)' if signal.valid_for_ns is None
                    else time_text(signal.valid_for_ns))
        location=signal.source+(' ' if source_types[signal.source] in CAN_SOURCES else '.')+signal_place(signal,source_types[signal.source])
        items.append(Item(signal.name,(location,f'unit {signal.unit}',f'expire time valid_for={validity}',
            setting_text(plan,'sample policy','hold the latest valid value until it expires (backward_hold)',
                     *signal_paths.get(signal.name,('signals',index)),'sample_policy')),' ← '))
    items.append(sentence('The expire time is how long a valid sample is held. After it expires the value is unknown; an invalid update replaces the previous value; gaps are not filled with zero.'))
    if plan.derived:
        groups.append(('Derived signals',derived_items(plan)))
    # 窗口与请求响应和规则排在同一组里，名称前面写明是哪一种。
    groups.append(('Events and windows',[*rule_items(plan),*(item._replace(name='window '+item.name) for item in window_items(plan)),
                                         *(item._replace(name='sequence '+item.name) for item in sequence_items(plan))]
                   or [sentence('No events, windows or request-response sequences.')]))
    groups.append(('Calculations',calculation_items(plan) or [sentence('No calculations.')]))
    items=[]
    groups.append(('Intervals',items))
    choices=report.intervals.resolved if report.intervals is not None else ()
    for name,choice in choices:
        description={'actual':'actual gap between records','fixed':'fixed gap '+time_text(choice.step_ns),
                     'dbc':'DBC period (read at run time)'}[choice.mode]
        items.append(Item(name,(description,*(('driver signal '+choice.driver,) if choice.driver else ()))))
    if not choices:
        items.append(sentence('Nothing uses an interval.'))
    items.append(sentence('A fixed gap or DBC period does not extend a signal\'s expire time; the export grid is separate from the intervals.'))
    tables=setting_item(plan,'result table format',plan.outputs.tables,'outputs','tables')
    contributions={'none':'off','full':'every frame saved'}[plan.outputs.contributions]
    items=[tables._replace(parts=(*tables.parts,'manifest format JSON')),
        setting_item(plan,'per-message contributions',contributions,'outputs','contributions')]
    groups.append(('Outputs and defaults',items))
    if plan.outputs.event_report:
        items.append(Item('event report',('on','a text file with counts, times, durations and the input file of each event is written, '
                                          'and the event table gets three more columns')))
    if not plan.outputs.html_report:
        # 默认就写报告，只在关掉时说明。
        items.append(setting_item(plan,'HTML report',False,'outputs','html_report'))
    elif plan.rules:
        # 没有规则就没有曲线，不说明。
        options=plan.outputs.report_options
        place=('outputs','html_report')
        curves=setting_item(plan,'curves in the HTML report',options.curves,*place,'curves')
        items.append(curves._replace(parts=(*curves.parts,setting_text(plan,'extra_signals',', '.join(options.extra_signals) or 'none',*place,'extra_signals'),
            setting_text(plan,'pre',time_text(options.pre_ns),*place,'pre'),setting_text(plan,'post',time_text(options.post_ns),*place,'post')) if options.curves else curves.parts))
    items.extend(item if item.parts else item._replace(parts=('off (default)',)) for item in export_items(plan))
    items.append(setting_item(plan,'backend',plan.execution.backend,'execution','backend') if backend_override is None
                 else Item('backend',(backend_override+' (set on the command line)',),'='))
    if report.requested_backend == 'auto':
        items.append(Item('this run uses',(report.selected_backend,report.backend_reason),'='))
    for field,label in (('process_count','read and decode worker process limit'),('batch_rows','records per batch limit'),('memory_budget_bytes','analysis memory budget (bytes)'),
                        ('result_buffer_rows','result buffer rows'),('spool_quota_bytes','temporary disk budget (bytes)')):
        value=report.budget[field] if field=='process_count' else getattr(plan.execution,field)
        if field=='process_count' and value!=plan.execution.process_count:
            items.append(Item(label,(str(value)+' (set for this call)',),'='))
            continue
        items.append(setting_item(plan,label,'not set' if value is None else value,'execution',field))
    for field,label in (('trace','detailed trace'),('integrity','integrity diagnostics'),('retain_work','keep work files')):
        items.append(setting_item(plan,label,getattr(plan.diagnostics,field),'diagnostics',field))
    return groups
