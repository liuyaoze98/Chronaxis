"""分析声明的一条条说明：来源、信号、规则、窗口、计算、导出与设置各写成Item（HTML-REPORT-01/C）。

2026-12-28 | [school] liuyaoze。
输入: 已加载的分析计划。输出: Item与几段文字；explain的整篇说明（explanation.py）、文本事件报告与分析的HTML报告共用，所以内容相同。
约束: 只看计划，不打开、也不查任何文件；只翻译已知术语、格式化时间，不建立另一套默认值。
    分析报告默认就写，每次都要加载本模块，所以只有explain与validate才用到的内容留在explanation.py。
"""
from collections.abc import Mapping
from typing import NamedTuple

from ..planning.time_conditions import conversion_moment
from ..sources.frame_kinds import CAN_SOURCES
from ..sources.mdf_spec import MDFField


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
SOURCES={'memory':'in-memory data in the config','signal_csv':'decoded signal CSV','signal_mdf':'measured signals in an MDF file',
         'can_blf':'CAN binary BLF','can_asc':'CAN text ASC','can_mdf':'CAN frames in MF4','asc_or_blf':'CAN ASC/BLF/MF4 volumes','raw_can_csv':'raw CAN frame CSV'}


class Item(NamedTuple):
    """说明里的一条：一个来源、信号、规则、计算或设置，或者一句不属于哪个名称的话。"""

    name: str | None  # 名称；None表示整条就是一句话。
    parts: tuple  # 各段说明，每段一个意思。
    mark: str = ': '  # 屏幕上名称与说明之间的符号。
    joint: str = '; '  # 屏幕上各段之间的符号。
    details: tuple = ()  # 屏幕上写在下面、多缩进一层的几行。

    def line(self) -> str:
        """屏幕上的一行，不含缩进与details。参数: 无。返回: str。异常: 无。"""
        return ('' if self.name is None else self.name + self.mark) + self.joint.join(self.parts)


def sentence(text: str) -> Item:
    """一句话。参数: text (str): 英文句子。返回: 没有名称的Item。异常: 无。"""
    return Item(None, (text,))


def time_text(nanoseconds: 'int | None') -> str:
    """无损显示纳秒时长。参数: nanoseconds (int | None): 时长；没有设置时为None。返回: 带单位的文字，例如'500ms'。异常: 无。"""
    if nanoseconds is None:
        return 'not set'
    for divisor,unit in ((10**9,'s'),(10**6,'ms'),(1000,'us')):
        if nanoseconds and nanoseconds%divisor==0:
            return str(nanoseconds//divisor)+unit
    return str(nanoseconds)+'ns'


def _declared(plan: 'AnalysisPlan',*parts: 'str | int | None') -> bool:
    """检查原声明是否包含字段。参数: plan (AnalysisPlan): 已加载的计划；parts (str | int | None): 字段在配置里的位置，逐层的键与序号。返回: bool。异常: 无；不取文件默认值。"""
    current=plan.raw_config
    for part in parts:
        if isinstance(current,Mapping) and part in current:
            current=current[part]
        elif type(current) is tuple and type(part) is int and 0<=part<len(current):
            current=current[part]
        else:
            return False
    return True


def setting_item(plan: 'AnalysisPlan', label: str, value: object, *path: 'str | int | None') -> Item:
    """一项设置的实际生效值及其来源。

    参数: plan (AnalysisPlan): 计划；label (str): 显示的名称；value (object): 生效的值，布尔值写on、off；path (str | int | None): 它在配置里的位置，逐层的键与序号。
    返回: Item。异常: 无。
    """
    if type(value) is bool:
        value='on' if value else 'off'
    return Item(label,(f"{value} ({'set in config' if _declared(plan,*path) else 'default'})",),'=')


def setting_text(plan: 'AnalysisPlan',label: str,value: object,*parts: 'str | int | None') -> str:
    """把一项设置写成一段文字，用在别的说明中间。

    参数: plan (AnalysisPlan): 已加载的计划；label (str): 设置的名称；value (object): 生效的值；parts (str | int | None): 见setting_item的path。
    返回: 例如'ddof=0 (default)'。异常: 无。
    """
    return setting_item(plan,label,value,*parts).line()


def _scope(value: str) -> str:
    """解释计算的范围。参数: value (str): 已校验的范围，例如'session'、'event:名称'。返回: 英文说明及具体名称。异常: 无。"""
    if value=='session':
        return 'the whole session'
    prefix,_,identifier=value.partition(':')
    return ('each event ' if prefix=='event' else 'each window ')+identifier


def range_item(plan: 'AnalysisPlan') -> Item:
    """要分析的时间范围，起止照配置里的写法。参数: plan (AnalysisPlan): 已加载的计划。返回: Item。异常: 无。"""
    domain=plan.dataset.domain
    declared=plan.raw_config['dataset'].get('domain',{})
    start=declared.get('start',time_text(domain.start_ns) if domain is not None else '')
    end=declared.get('end',time_text(domain.end_ns) if domain is not None else '')
    return Item('Requested range',('whole files (no time filter)',) if domain is None else (f'[{start}, {end})','start included','end not included'),joint=', ')


def source_files(source: 'SourcePlan') -> list:
    """一个来源的输入文件。参数: source (SourcePlan): 计划里的一个来源。返回: 路径列表，先后照配置；数据写在配置里的来源没有文件，为空列表。异常: 无；不打开也不查文件。"""
    config=source.config
    if source.source_type=='memory':
        return []
    if source.source_type in ('signal_csv','signal_mdf'):
        return list(config.paths)
    return list(config.paths or (config.path,)) if source.source_type=='can_blf' else [item.path for item in config.inputs]


def dbc_files(plan: 'AnalysisPlan') -> tuple:
    """各来源用到的DBC。参数: plan (AnalysisPlan): 已加载的计划。返回: 路径文字的元组，同一个文件只写一次。异常: 无；不打开文件。"""
    return tuple(dict.fromkeys(str(source.config.dbc_path) for source in plan.sources if source.source_type in CAN_SOURCES and source.config.dbc_path is not None))


def rule_items(plan: 'AnalysisPlan') -> list:
    """说明各条规则的有效声明。参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，个数与先后都与plan.rules相同。异常: 内部模型不符。"""
    items=[]
    rule_indices={item['name']:index for index,item in enumerate(plan.raw_config.get('rules',()))}
    for rule in plan.rules:
        index=rule_indices.get(rule.rule_id)
        if rule.transition is not None:
            # 跳转规则写出两侧状态、两个保持时长及其来源，以及结果是一个时刻还是一段。
            spec=rule.transition
            parts=[RULES[rule.rule_type],
                'from '+(f'no data on {spec.from_no_data}' if spec.from_no_data is not None else rule.condition.text),
                'to '+(f'no data on {spec.to_no_data}' if spec.to_no_data is not None else rule.exit_condition.text),
                setting_text(plan,'minimum hold before the jump',time_text(spec.from_minimum_ns),'rules',index,'from_minimum_duration')+', '
                +setting_text(plan,'minimum hold after the jump',time_text(spec.to_minimum_ns),'rules',index,'to_minimum_duration'),
                'result: one span from the first hold to the end of the second' if spec.segment else 'result: one instant at the jump']
            # 两侧条件里的时间比较（TIME-COND-01），写法与其他规则相同。
            items.append(Item(rule.rule_id,(*parts,*_time_condition_parts(plan,rule))))
            continue
        parts=[RULES[rule.rule_type],'condition '+rule.condition.text]
        if rule.minimum_duration_ns is not None:
            parts.append(('held for more than ' if rule.duration_comparison == '>' else 'held for at least ')+time_text(rule.minimum_duration_ns))
            parts.append('statistics start at the '+('first true' if rule.selection_origin=='onset' else 'confirmation')+' time')
        if rule.window_duration_ns is not None:
            parts.append('fixed window '+time_text(rule.window_duration_ns))
        if rule.exit_condition is not None:
            parts.append('exit condition '+rule.exit_condition.text)
        if rule.stability is not None:
            parts.append('stable to enter '+time_text(rule.stability.enter_ns)+', stable to exit '+time_text(rule.stability.exit_ns))
        if rule.window_delta is not None:
            spec=rule.window_delta
            parts.append(f'look back {time_text(spec.window_ns)}, threshold {spec.threshold}, direction {spec.direction}, monotonic {spec.monotonic}')
        if rule.start_end is not None:
            parts.append('wait limit '+('none' if rule.start_end.timeout_ns is None else time_text(rule.start_end.timeout_ns)))
        parts.extend(_time_condition_parts(plan,rule))
        # 开始/结束规则的首次策略存于专用规格；活动和稳定性规则没有该配置项。
        if rule.rule_type not in ('condition_duration','debounce','hysteresis'):
            emit=rule.start_end.emit_initial if rule.start_end is not None else rule.emit_initial
            setting=setting_text(plan,'trigger on the first known condition',emit,'rules',index,'emit_initial')
            parts.append(setting if index is not None else setting.replace(' (default)',' (from the preset)'))
        items.append(Item(rule.rule_id,tuple(parts)))
    return items


def window_items(plan: 'AnalysisPlan') -> list:
    """说明各个窗口。参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，先后照配置。异常: 内部模型不符。"""
    items=[]
    for window in plan.windows:
        merge={'none':'kept separate','overlap':'merge overlapping windows','overlap_and_adjacent':'merge overlapping or touching windows',
               'exit_delay':'merge by exit delay'}[window.merge]
        items.append(Item(window.window_id,(f'from event {window.event}',f'before {time_text(window.pre_ns)}',
            f'after {time_text(window.post_ns)}',merge,f'exit delay {time_text(window.exit_delay_ns)}'),joint=', '))
    return items


def sequence_items(plan: 'AnalysisPlan') -> list:
    """说明各组请求与响应。参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，先后照配置。异常: 内部模型不符。"""
    items=[]
    for sequence in plan.sequences:
        items.append(Item(sequence.sequence_id,(f'request {sequence.start_rule} → response {sequence.response_rule}',
            f'allowed delay [{time_text(sequence.min_delay_ns)}, {time_text(sequence.max_delay_ns)}] (both ends included)',
            f'waits for at most {sequence.max_pending} requests')))
    return items


def _time_condition_parts(plan: 'AnalysisPlan', rule: 'RulePlan') -> tuple:
    """规则条件里的时间比较（TIME-COND-01）。

    参数: plan (AnalysisPlan): 已加载的计划；rule (RulePlan): 其中一条规则。
    返回: 一段说明的元组；条件里没有时间比较时为空。explain不读日志，具体的分析时间打开文件时（信号表与内存来源是运行开始时）才换算。异常: 无。
    """
    if not rule.time_comparisons:
        return ()
    return (f'time conditions (recorded times of source {rule.time_source}, converted {conversion_moment(plan.sources, rule.time_source)}): '
            +'; '.join(item.describe() for item in rule.time_comparisons),)


def signal_place(signal: 'SignalDefinition', source_type: str) -> str:
    """一个信号在来源里的位置，explain与运行报告共用。

    参数: signal (SignalDefinition): 信号定义；source_type (str): 它所属来源的种类。
    返回: CAN信号写通道、报文ID与信号名（位段信号写占用的字节与位、字节序、符号和换算，供对照报文核对）；测量文件写通道；其余写列名。异常: 无。
    """
    if source_type=='signal_mdf':
        return str(MDFField.from_key(signal.field))
    if source_type not in CAN_SOURCES:
        return signal.field
    from ..sources.bit_fields import BitField, is_bit_field
    from ..sources.can_spec import can_field_from_key
    field=can_field_from_key(signal.field)
    what='bits: '+BitField.parse(field.signal).layout_text() if is_bit_field(field.signal) else f'signal {field.signal}'
    # 人读说明沿用配置里从1开始的通道号；内部规范键和机器报告仍从0开始。
    return f'channel {field.channel+1}, frame 0x{field.frame_id:X} ({field.frame_id}), {what}'


def channel_text(config: 'LegacyCANSpec | CANTextSpec') -> str:
    """一个CAN来源从哪个通道、按哪个DBC取信号，explain与运行报告共用。参数: config (LegacyCANSpec | CANTextSpec): 来源的读取声明。返回: 英文说明。异常: 无。"""
    if config.dbc_path is None and config.channel is not None:
        # 没有DBC但有解码通道：来源只用位段信号，直接按字节和位取值（BIT-SIGNAL-01）。
        return f'channel {config.channel + 1}, no DBC (the signals take bits straight from the frames)'
    if config.dbc_path is None:
        # 没有DBC的来源只能导出、转换原帧（FRAME-CONVERT-01）。
        return 'no DBC (raw frames are only exported or converted; signals are not decoded)'
    return f'channel {config.channel + 1}, DBC {config.dbc_path}'


def export_items(plan: 'AnalysisPlan') -> list:
    """三种导出各自的声明，explain与运行报告共用。

    参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，固定三条：信号CSV、信号MF4、原始报文；没有写的那条parts为空。异常: 无。
    """
    items=[]
    for name,label,output in (('signal_csv','signal CSV export',plan.outputs.signal_csv),
                              ('signal_mf4','signal MF4 export',plan.outputs.signal_mf4),
                              ('can_frames','CAN frame export',plan.outputs.can_frames)):
        if output is None:
            items.append(Item(label,()))
            continue
        parts=['on, scope '+output.scope+(', window '+output.window if output.window else '')]
        grid=output.resampling if name=='can_frames' else output.spec.resampling
        if name!='can_frames':
            parts.append('signals '+', '.join(output.spec.signals))
        else:
            parts.append('source '+output.source+', format '+output.spec.format)
        if grid is None:
            parts.append('original samples kept, no resampling')
        else:
            parts.append('separate export grid '+('DBC period read at run time' if grid.period_ns is None else time_text(grid.period_ns)))
        items.append(Item(label,tuple(parts)))
    return items


def derived_items(plan: 'AnalysisPlan') -> list:
    """说明各个派生量怎样算。参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，先后照配置。异常: 无。"""
    return [Item(item.definition.name,(item.definition.expr,f'unit {expression.root.unit}'),' = ')
            for item,expression in zip(plan.derived,plan.derived_expressions)]


def calculation_items(plan: 'AnalysisPlan') -> list:
    """说明各项计算，含逐报文累计。参数: plan (AnalysisPlan): 已加载的计划。返回: Item列表，先后照配置，逐报文累计排在最后。异常: 内部模型不符。"""
    items=[]
    for index,calculation in enumerate(plan.calculations):
        signal='no single signal' if calculation.signal is None else calculation.signal.text
        condition=() if calculation.condition is None else ('filter '+calculation.condition.text,)
        # 表里没有的运算（例如扩展登记的归约）直接写运算名，不让说明因为缺一条译文而中断。
        operation=OPERATIONS.get(calculation.operation,calculation.operation)
        # 对象计数写出数的是哪条规则或哪个窗口；分位数和方差类写出实际采用的q与ddof。
        if calculation.count_target is not None:
            operation+=(' of window ' if calculation.operation=='segment_count' else ' of rule ')+calculation.count_target
        if calculation.q is not None:
            operation+=f', q={calculation.q}'
        if calculation.ddof is not None:
            operation+=', '+setting_text(plan,'ddof',calculation.ddof,'calculations',index,'ddof')
        items.append(Item(calculation.calculation_id,(operation,_scope(calculation.scope),f'signal {signal}',f'result unit {calculation.unit}',*condition,
            setting_text(plan,'minimum valid coverage',calculation.minimum_coverage,'calculations',index,'minimum_coverage')
            +f', partial result policy {calculation.partial_policy}')))
    for calculation in plan.message_calculations:
        items.append(Item(calculation.calculation_id,('per-message total',f'source {calculation.source}',f'expression {calculation.expr.text}',
            f'unit {calculation.unit}','evaluated with each frame\'s values, not multiplied by a time interval')))
    return items
