"""把已验证的分析声明讲成人可阅读的步骤；不加载来源、不展开运行时数据。

文本与JSON报告使用同一计划和能力报告。这里仅翻译已知术语、格式化精确时间，
并从原始声明区分显式设置与默认设置，不建立另一套配置默认值或执行规则。
"""
from collections.abc import Mapping

from ..planning.time_conditions import conversion_moment


OPERATIONS={
    'integral':'integral (hold the previous value)',
    'sample_mean':'sample mean (each valid sample has the same weight)',
    'time_weighted_mean':'time-weighted mean (weighted by valid duration)',
    'sample_minimum':'minimum of valid samples','sample_maximum':'maximum of valid samples',
    'min_time':'minimum over valid time','max_time':'maximum over valid time',
    'duration':'total time the condition held','select':'select records that meet the condition',
    'sample_count':'number of valid samples',
    'point_event_count':'number of point events','activity_count':'number of activities',
    'segment_count':'number of final segments',
    'sample_variance':'variance of valid samples','sample_stddev':'standard deviation of valid samples',
    'sample_rms':'root mean square of valid samples',
    'time_variance':'variance over valid time (weighted by valid duration)',
    'time_stddev':'standard deviation over valid time (weighted by valid duration)',
    'time_rms':'root mean square over valid time (weighted by valid duration)',
    'sample_quantile':'quantile of valid samples (linear interpolation)',
    'sample_median':'median of valid samples',
}
RULES={'condition_duration':'condition held','rising_edge':'rising edge (false to true)',
       'falling_edge':'falling edge (true to false)','start_only':'fixed window after a trigger',
       'window_delta':'change within a look-back window','debounce':'debounced condition','hysteresis':'different conditions to enter and exit',
       'start_end':'a start condition starts it, an end condition stops it',
       'transition':'strict jump from one state straight to another'}
SOURCES={'memory':'in-memory data in the config','signal_csv':'decoded signal CSV',
         'can_blf':'CAN binary BLF','can_asc':'CAN text ASC','asc_or_blf':'CAN ASC/BLF volumes','raw_can_csv':'raw CAN frame CSV'}


def time_text(nanoseconds):
    """无损显示纳秒时长。参数: 整数或None。返回: 带单位文本。异常: 无。"""
    if nanoseconds is None:
        return 'not set'
    for divisor,unit in ((10**9,'s'),(10**6,'ms'),(1000,'us')):
        if nanoseconds and nanoseconds%divisor==0:
            return str(nanoseconds//divisor)+unit
    return str(nanoseconds)+'ns'


def _declared(plan,*parts):
    """检查原声明是否包含字段。参数: 计划/路径。返回: bool。异常: 无；不取文件默认值。"""
    current=plan.raw_config
    for part in parts:
        if isinstance(current,Mapping) and part in current:
            current=current[part]
        elif type(current) is tuple and type(part) is int and 0<=part<len(current):
            current=current[part]
        else:
            return False
    return True


def _setting(plan,label,value,*parts):
    """显示实际生效值及其来源。参数: 计划/标签/值/路径。返回: 文本。异常: 无。"""
    if type(value) is bool:
        value='on' if value else 'off'
    source='set in config' if _declared(plan,*parts) else 'default'
    return f'{label}={value} ({source})'


def _scope(value):
    """解释计算/输出范围。参数: 已校验范围文本。返回: 英文说明及具体ID。异常: 无。"""
    if value=='session':
        return 'the whole session'
    prefix,_,identifier=value.partition(':')
    return ('each event ' if prefix=='event' else 'each window ')+identifier


def _validation_lines(validation):
    """保留报告中全部错误与限制。参数: ValidationReport。返回: 文本行。异常: 无。"""
    lines=['Static check passed: the configuration can run as written.' if validation.valid and validation.execution_ready
           else 'Static check failed: fix the problems below.']
    lines.extend('Error: '+message for message in validation.errors)
    lines.append('This check did not read any log, signal table or DBC; real fields, data coverage and peak memory are not checked.')
    lines.extend('Note: '+message for message in validation.warnings)
    return lines


def validation_text(plan,validation):
    """生成简短校验说明。参数: 已加载计划/同次报告。返回: 多行文本。异常: 无。"""
    return '\n'.join([f'Analysis {plan.dataset.dataset_id}: {len(plan.sources)} source(s), '
        f'{len(plan.signals)} signal(s), {len(plan.rules)} event rule(s), '
        f'{len(plan.calculations)+len(plan.message_calculations)} calculation(s).',
        *_validation_lines(validation)])


def _rule_lines(plan):
    """说明事件、窗口和请求响应的有效声明。参数: 计划。返回: 文本行。异常: 内部模型不符。"""
    lines=[]
    rule_indices={item['name']:index for index,item in enumerate(plan.raw_config.get('rules',()))}
    for rule in plan.rules:
        index=rule_indices.get(rule.rule_id)
        if rule.transition is not None:
            # 跳转规则写出两侧状态、两个保持时长及其来源，以及结果是一个时刻还是一段。
            spec=rule.transition
            line=(f'  {rule.rule_id}: {RULES[rule.rule_type]}; from '
                +(f'no data on {spec.from_no_data}' if spec.from_no_data is not None else rule.condition.text)+'; to '
                +(f'no data on {spec.to_no_data}' if spec.to_no_data is not None else rule.exit_condition.text)+'; '
                +_setting(plan,'minimum hold before the jump',time_text(spec.from_minimum_ns),'rules',index,'from_minimum_duration')+', '
                +_setting(plan,'minimum hold after the jump',time_text(spec.to_minimum_ns),'rules',index,'to_minimum_duration')
                +('; result: one span from the first hold to the end of the second' if spec.segment else '; result: one instant at the jump'))
            if rule.time_comparisons:
                # 两侧条件里的时间比较（TIME-COND-01），写法与其他规则相同。
                line+=(f'; time conditions (recorded times of source {rule.time_source}, converted '
                       f'{conversion_moment(plan.sources, rule.time_source)}): '
                       +'; '.join(item.describe() for item in rule.time_comparisons))
            lines.append(line)
            continue
        line=f'  {rule.rule_id}: {RULES[rule.rule_type]}; condition {rule.condition.text}'
        if rule.minimum_duration_ns is not None:
            line+=('; held for more than ' if rule.duration_comparison == '>' else '; held for at least ')+time_text(rule.minimum_duration_ns)
            line+='; statistics start at the '+('first true' if rule.selection_origin=='onset' else 'confirmation')+' time'
        if rule.window_duration_ns is not None:
            line+='; fixed window '+time_text(rule.window_duration_ns)
        if rule.exit_condition is not None:
            line+='; exit condition '+rule.exit_condition.text
        if rule.stability is not None:
            line+='; stable to enter '+time_text(rule.stability.enter_ns)+', stable to exit '+time_text(rule.stability.exit_ns)
        if rule.window_delta is not None:
            spec=rule.window_delta
            line+=f'; look back {time_text(spec.window_ns)}, threshold {spec.threshold}, direction {spec.direction}, monotonic {spec.monotonic}'
        if rule.start_end is not None:
            line+='; wait limit '+('none' if rule.start_end.timeout_ns is None else time_text(rule.start_end.timeout_ns))
        # 时间比较（TIME-COND-01）：explain不读日志，具体的分析时间打开文件时（信号表与内存来源是运行开始时）才换算。
        if rule.time_comparisons:
            line+=(f'; time conditions (recorded times of source {rule.time_source}, converted '
                   f'{conversion_moment(plan.sources, rule.time_source)}): '
                   +'; '.join(item.describe() for item in rule.time_comparisons))
        # 开始/结束规则的首次策略存于专用规格；活动和稳定性规则没有该配置项。
        if rule.rule_type not in ('condition_duration','debounce','hysteresis'):
            emit=rule.start_end.emit_initial if rule.start_end is not None else rule.emit_initial
            setting=_setting(plan,'trigger on the first known condition',emit,'rules',index,'emit_initial')
            line+='; '+(setting if index is not None else setting.replace(' (default)',' (from the preset)'))
        lines.append(line)
    for window in plan.windows:
        merge={'none':'kept separate','overlap':'merge overlapping windows','overlap_and_adjacent':'merge overlapping or touching windows',
               'exit_delay':'merge by exit delay'}[window.merge]
        lines.append(f'  window {window.window_id}: from event {window.event}, before {time_text(window.pre_ns)}, '
            f'after {time_text(window.post_ns)}, {merge}, exit delay {time_text(window.exit_delay_ns)}')
    for sequence in plan.sequences:
        lines.append(f'  sequence {sequence.sequence_id}: request {sequence.start_rule} → response {sequence.response_rule}; '
            f'allowed delay [{time_text(sequence.min_delay_ns)}, {time_text(sequence.max_delay_ns)}] (both ends included); '
            f'waits for at most {sequence.max_pending} requests')
    return lines or ['  No events, windows or request-response sequences.']


def explanation_text(plan,report,*,backend_override=None):
    """按输入→信号→事件→计算→输出说明同一有效计划。参数: 计划/报告/CLI后端。返回: 多行文本。

    异常: 内部接口不符传播，不用默认文案掩盖未实现类型；无输入I/O。
    """
    dataset=plan.dataset
    domain=dataset.domain
    declared_domain=plan.raw_config['dataset'].get('domain',{})
    start=declared_domain.get('start',time_text(domain.start_ns) if domain is not None else '')
    end=declared_domain.get('end',time_text(domain.end_ns) if domain is not None else '')
    lines=[f'Analysis {dataset.dataset_id}: entity {dataset.entity}, session {dataset.session_id}',
        'Requested range: '+('whole files (no time filter)' if domain is None else
        f'[{start}, {end}), start included, end not included'),
        'Sources:']
    for source in plan.sources:
        config=source.config
        if source.source_type=='memory':
            paths='data written in the config'
        elif source.source_type=='signal_csv':
            paths=', '.join(map(str,config.paths))
        elif source.source_type=='can_blf':
            paths=', '.join(map(str,config.paths or (config.path,)))
        else:
            paths=', '.join(str(item.path) for item in config.inputs)
        lines.append(f'  {source.name}: {SOURCES[source.source_type]}; {paths}; time unit {source.time_unit}, offset {time_text(config.offset_ns)}')
        if source.source_type in ('can_blf','can_asc','asc_or_blf','raw_can_csv'):
            if config.dbc_path is None and config.channel is not None:
                # 没有DBC但有解码通道：来源只用位段信号，直接按字节和位取值（BIT-SIGNAL-01）。
                lines.append(f'    channel {config.channel + 1}, no DBC (the signals take bits straight from the frames)')
            elif config.dbc_path is None:
                # 没有DBC的来源只能导出、转换原帧（FRAME-CONVERT-01）。
                lines.append('    no DBC (raw frames are only exported or converted; signals are not decoded)')
            else:
                lines.append(f'    channel {config.channel + 1}, DBC {config.dbc_path} (signal settings left out are read from the DBC when needed; no frames were read)')
        execution=next((item for item in report.source_execution if item['source']==source.name),None)
        if execution is not None:
            # 接法说明用英文（VOLUME-JOIN-01新写的文字）；file_merge为显示给用户的取值。
            choice=execution['file_merge']
            merge=('file_merge: strict_validation (files read in the given order)' if choice=='strict_validation' else
                   'file_merge: move_to_follow (each file is moved to follow the one before; shifts are worked out at run start)'
                   if choice=='move_to_follow' else
                   'file_merge: merge_by_time (frames sorted by time; may write temporary files)' if execution['temporary_merge_files'] else
                   'file_merge: merge_by_time (frames sorted by time in memory)')
            lines.append(f"    {execution['file_count']} files; {merge}; read process limit {execution['read_process_limit']}; kept as one continuous session (input times not checked yet)")
    lines.append('Input signals:')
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
        location=f'{signal.source}.{signal.field}'
        if source_types[signal.source] in ('can_blf','can_asc','asc_or_blf','raw_can_csv'):
            # 人读说明沿用配置通道；内部规范键和机器报告仍保持0基模型合同。
            from ..sources.can_spec import can_field_from_key
            field=can_field_from_key(signal.field)
            # 位段信号（BIT-SIGNAL-01）写出占用的字节与位、字节序、符号和换算，供用户对照报文核对写法。
            from ..sources.bit_fields import BitField, is_bit_field
            what=('bits: '+BitField.parse(field.signal).layout_text() if is_bit_field(field.signal)
                  else f'signal {field.signal}')
            location=(f'{signal.source} channel {field.channel+1}, frame 0x{field.frame_id:X}'
                      f' ({field.frame_id}), {what}')
        lines.append(f'  {signal.name} ← {location}; unit {signal.unit}; '
            f'expire time valid_for={validity}; '
            +_setting(plan,'sample policy','hold the latest valid value until it expires (backward_hold)',
                      *signal_paths.get(signal.name,('signals',index)),'sample_policy'))
    lines.append('  The expire time is how long a valid sample is held. After it expires the value is unknown; an invalid update replaces the previous value; gaps are not filled with zero.')
    if plan.derived:
        lines.append('Derived signals:')
        lines.extend(f'  {item.definition.name} = {item.definition.expr}; unit {expression.root.unit}'
                     for item,expression in zip(plan.derived,plan.derived_expressions))
    lines.append('Events and windows:')
    lines.extend(_rule_lines(plan))
    lines.append('Calculations:')
    for index,calculation in enumerate(plan.calculations):
        signal='no single signal' if calculation.signal is None else calculation.signal.text
        condition='' if calculation.condition is None else '; filter '+calculation.condition.text
        # 表里没有的运算（例如扩展登记的归约）直接写运算名，不让说明因为缺一条译文而中断。
        operation=OPERATIONS.get(calculation.operation,calculation.operation)
        # 对象计数写出数的是哪条规则或哪个窗口；分位数和方差类写出实际采用的q与ddof。
        if calculation.count_target is not None:
            operation+=(' of window ' if calculation.operation=='segment_count' else ' of rule ')+calculation.count_target
        if calculation.q is not None:
            operation+=f', q={calculation.q}'
        if calculation.ddof is not None:
            operation+=', '+_setting(plan,'ddof',calculation.ddof,'calculations',index,'ddof')
        lines.append(f'  {calculation.calculation_id}: {operation}; '
            f'{_scope(calculation.scope)}; signal {signal}; result unit {calculation.unit}{condition}; '
            +_setting(plan,'minimum valid coverage',calculation.minimum_coverage,'calculations',index,'minimum_coverage')
            +f', partial result policy {calculation.partial_policy}')
    for calculation in plan.message_calculations:
        lines.append(f'  {calculation.calculation_id}: per-message total; source {calculation.source}; '
            f'expression {calculation.expr.text}; unit {calculation.unit}; evaluated with each frame\'s values, not multiplied by a time interval')
    if not plan.calculations and not plan.message_calculations:
        lines.append('  No calculations.')
    lines.append('Intervals:')
    choices=report.intervals.resolved if report.intervals is not None else ()
    for name,choice in choices:
        description={'actual':'actual gap between records','fixed':'fixed gap '+time_text(choice.step_ns),
                     'dbc':'DBC period (read at run time)'}[choice.mode]
        lines.append(f'  {name}: {description}'+('; driver signal '+choice.driver if choice.driver else ''))
    if not choices:
        lines.append('  Nothing uses an interval.')
    lines.append('  A fixed gap or DBC period does not extend a signal\'s expire time; the export grid is separate from the intervals.')
    lines.append('Outputs and defaults:')
    lines.append('  '+_setting(plan,'result table format',plan.outputs.tables,'outputs','tables')+'; manifest format JSON')
    contributions={'none':'off','full':'every frame saved'}[plan.outputs.contributions]
    lines.append('  '+_setting(plan,'per-message contributions',contributions,'outputs','contributions'))
    if plan.outputs.event_report:
        lines.append('  event report: on; a text file with counts, times, durations and the input file of each event is written, '
                     'and the event table gets three more columns')
    for name,label,output in (('signal_csv','signal CSV export',plan.outputs.signal_csv),
                              ('can_frames','CAN frame export',plan.outputs.can_frames)):
        if output is None:
            lines.append('  '+label+': off (default)')
            continue
        description='on, scope '+output.scope+(', window '+output.window if output.window else '')
        grid=output.spec.resampling if name=='signal_csv' else output.resampling
        if name=='signal_csv':
            description+='; signals '+', '.join(output.spec.signals)
        else:
            description+='; source '+output.source+', format '+output.spec.format
        if grid is None:
            description+='; original samples kept, no resampling'
        else:
            description+='; separate export grid '+('DBC period read at run time' if grid.period_ns is None else time_text(grid.period_ns))
        lines.append('  '+label+': '+description)
    backend=plan.execution.backend if backend_override is None else backend_override
    lines.append('  backend='+backend+(' (set on the command line)' if backend_override is not None else
        ' (set in config)' if _declared(plan,'execution','backend') else ' (default)'))
    if report.requested_backend == 'auto':
        lines.append('  this run uses='+report.selected_backend+'; '+report.backend_reason)
    for field,label in (('process_count','read and decode worker process limit'),('batch_rows','records per batch limit'),('memory_budget_bytes','analysis memory budget (bytes)'),
                        ('result_buffer_rows','result buffer rows'),('spool_quota_bytes','temporary disk budget (bytes)')):
        value=report.budget[field] if field=='process_count' else getattr(plan.execution,field)
        if field=='process_count' and value!=plan.execution.process_count:
            lines.append('  '+label+'='+str(value)+' (set for this call)')
            continue
        lines.append('  '+_setting(plan,label,'not set' if value is None else value,'execution',field))
    for field,label in (('trace','detailed trace'),('integrity','integrity diagnostics'),('retain_work','keep work files')):
        lines.append('  '+_setting(plan,label,getattr(plan.diagnostics,field),'diagnostics',field))
    lines.append('Check result:')
    lines.extend(_validation_lines(report.validation))
    return '\n'.join(lines)
