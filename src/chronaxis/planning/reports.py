"""解释已构建计划的声明检查结果、计算依赖和当前能力限制。

输入为AnalysisPlan，validate_analysis_plan生成ValidationReport，explain_analysis_plan
生成ExplainReport，列出依赖节点、需要保留的历史时长和预算声明。
报告不重新读取CSV或DBC，不运行旧reader或数值内核。
valid与execution_ready表示当前声明使用已接入的公共执行路径；typed计划被
替换为不支持的来源、算子或后端时会报告明确errors。静态可执行不证明来源
已读、真实字段已核实或峰值RAM一定满足预算。预算与历史需求不是实测结果。
"""

# 冻结报告与只读映射，不维护跨任务状态。
from ..core.moments import MOMENTS
from ..core.quantiles import SAMPLE_QUANTILES
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping
# 报告只消费已经静态校验的计划。
from .plan import AnalysisPlan
from .models import MessageCalculationPlan
from ..core.counts_v4 import COUNT_OPERATIONS, OBJECT_COUNTS
from .message_calculations import require_message_calculation
from .legacy_execution import require_can_decode_scope
from .input_requirements import InputRequirements, collect_input_requirements
from .sequences import sequence_dependencies
from .backend_selection import BACKENDS, select_backend
from .intervals import IntervalPlan, DiagnosticPlan, require_interval_declarations
from .export_options import require_export_options,SignalCSVOutput,CANFramesOutput
# 只检查原冻结来源配置的类型，不导入会读输入的adapter或重建原memory行。
from ..core.models import SourceSpec
from ..sources.csv_spec import SignalCSVSpec
from ..sources.can_spec import LegacyCANSpec, can_field_from_key
from ..sources.mdf_spec import MDFSignalSpec
from ..sources.text_can_spec import CANTextSpec
from ..legacy.records import PROFILE_ID
from ..sources.frame_kinds import CAN_TEXT_SOURCES

# 静态校验和explain共用同一真实能力表，显式后端覆盖由调用方的有效plan view传入。
_BACKENDS = BACKENDS
_RULES = ('condition_duration', 'rising_edge', 'falling_edge', 'start_only', 'window_delta', 'debounce', 'hysteresis', 'start_end', 'transition')
_MERGES = ('none', 'overlap', 'overlap_and_adjacent', 'exit_delay')
_CALCULATIONS = ('integral', 'sample_minimum', 'sample_maximum', 'sample_mean', 'min_time',
            'max_time', 'time_weighted_mean', 'duration', 'select')


@dataclass(frozen=True)
class ValidationReport:
    """区分静态有效、来源元数据未核实及产品执行接线状态。

    warnings保存事实限制；capability_status不以类名或schema字段存在冒充支持。
    """

    valid: bool  # 静态配置检查结果。
    errors: tuple[str, ...]  # 不支持的typed替换声明等静态能力错误；合法计划为空。
    warnings: tuple[str, ...]  # 实际字段/范围/角色及当前平台能力等限制。
    capability_status: Mapping[str, str]  # 明确implemented/partial/unavailable/declared状态。
    execution_ready: bool  # 当前声明是否有公共执行路径，不代表输入已读或RAM实测通过。


@dataclass(frozen=True)
class ExplainNode:
    """保存单声明节点的实际依赖和预计执行层。

    backend说明数值实现、状态驱动或未接线；numpy路径包含内建逐点与批量数组，
    不表示每个步骤都使用数组。
    """

    node_id: str  # 当前计划节点身份。
    node_type: str  # derived/rule/window/calculation/message_calculation。
    dependencies: tuple[str, ...]  # 展开原信号别名。
    unit: str | None  # 单位适用时保留。
    backend: str  # numpy/reference/state_driver/unavailable。


@dataclass(frozen=True)
class ExplainReport:
    """保存计划依赖、历史需求和未执行的预算声明。

    validation沿用静态能力报告，plan_identity只识别配置和来源定位声明。
    source_names保持来源顺序，nodes保存计算节点和展开的原信号依赖。
    history_ns仅对实际普通样本依赖，按valid_for_ns和窗口pre取需要保留的时长；
    显式all额外产生的诊断样本不计作结果需求，warnings单独说明其读取与核验范围。
    budget原样报告资源限额。实例不保存运行状态，也不估算实测峰值内存。
    input_requirements保存各来源实际选择的检查策略和时间范围；它是计划声明，
    不能代替运行结果记录的实际检查计数和来源观测证明。
    """

    validation: ValidationReport  # 同一静态校验限制。
    plan_identity: str  # 声明身份，不等于实际文件内容身份。
    source_names: tuple[str, ...]  # 来源原序。
    nodes: tuple[ExplainNode, ...]  # 可解释依赖节点。
    history_ns: Mapping[str, int | None]  # TTL/pre纳秒；None表示还需DBC周期，不能伪造估计值。
    budget: Mapping[str, int | None]  # 配置预算，尚未实测峰值。
    input_requirements: InputRequirements | None = None  # 来源检查和时间范围声明；非法typed计划为空。
    intervals: IntervalPlan | None = None  # 当前有限声明；不含实际DBC周期或运行记录。
    diagnostics: DiagnosticPlan | None = None  # 独立诊断开关；声明不证明已执行。
    source_execution: tuple[Mapping, ...] = ()  # 每来源文件组织/读取进程上限；不是实际运行进程数。
    requested_backend: str | None = None  # 本次配置或调用覆盖；auto不代表一个独立数值实现。
    selected_backend: str | None = None  # 整个计划实际将使用的数值后端。
    backend_reason: str | None = None  # 静态选择依据，不是实测耗时。


def _window_available(window, rules) -> bool:
    """核窗口是否引用当前支持的真实规则、锚点与合并路径。

    参数: window为原WindowPlan；rules为本计划rule_id到原RulePlan的映射。
    返回: bool，同一判断供validation和explain节点使用。异常: 非法typed属性错误原样传播。
    副作用: 无，不构造窗口、事件或遍历输入样本。
    """
    # 未知规则没有产生父事件的执行路径，不能只靠窗口类名声明支持。
    rule = rules.get(window.event)
    if rule is None or rule.rule_type not in _RULES:
        return False
    # 活动规则保完整活动区间，其他已支持规则产生时间点；锚点须沿原含义。
    expected_anchor = 'activity' if rule.temporal_rule_type == 'condition_duration' else 'point'
    return window.merge in _MERGES and window.anchor == expected_anchor


def _can_source_available(source) -> bool:
    """核一个typed来源是否具有当前单BLF固定profile的声明能力。

    参数: source为当前SourcePlan，允许调用方以typed replace制造不匹配声明。
    返回: bool，供来源、raw输出和能力表共享。异常: 非法外部对象属性错误原样传播。
    副作用: 只查有限模型字段，不打开输入、DBC、writer或重建原始配置。
    """
    config = source.config
    # 纯BLF只在absolute时带文件头时区；文字声明与模型中的时区分钟必须同时存在或同时缺省。
    return (source.source_type == 'can_blf' and isinstance(config, LegacyCANSpec)
        and config.name == source.name and config.legacy_profile == PROFILE_ID and config.unit == 's'
        and source.time_unit == 's' and (source.timezone_text is None) == (config.timezone_offset_minutes is None))


def _static_errors(plan: AnalysisPlan) -> tuple[str, ...]:
    """依据已构建typed声明检查公共执行路径，不重新解析配置或输入。

    参数: plan为已确认类型的AnalysisPlan，可含测试明确替换的不支持声明。
    返回: 错误tuple；已支持的构建计划为空。异常: 非法模型属性错误原样传播。
    边界: 这不是第二套配置解析器，不重算AST、原rows、绑定或计划identity。
    """
    # 当前只执行配置4；auto须在运行前选定已接入后端，不以raw_config覆盖typed替换。
    errors = []
    if type(plan.config_version) is not int or plan.config_version != 4:
        errors.append('only config_version=4 can run')
    try:
        require_interval_declarations(plan)
        require_export_options(plan)
        from .record_execution import record_execution_errors
        errors.extend(record_execution_errors(plan))
    except (TypeError, ValueError, KeyError, StopIteration) as error:
        errors.append('invalid interval or diagnostics setting: ' + str(error))
    if plan.execution.backend not in _BACKENDS:
        errors.append(f'unsupported backend: {plan.execution.backend}')
    # 类型与kind须同时对应实际reader路径，legacy/profile不会借memory配置冒充支持。
    source_types = {'memory': SourceSpec, 'signal_csv': SignalCSVSpec, 'signal_mdf': MDFSignalSpec, 'can_blf': LegacyCANSpec,
                    'can_asc':CANTextSpec,'asc_or_blf':CANTextSpec,'can_mdf':CANTextSpec,'raw_can_csv':CANTextSpec}
    if len({source.name for source in plan.sources}) != len(plan.sources):
        errors.append('source names must be unique')
    for source in plan.sources:
        expected = source_types.get(source.source_type)
        if expected is None or not isinstance(source.config, expected):
            errors.append(f'{source.name}: unsupported or mismatched source kind: {source.source_type}')
        elif source.source_type == 'can_blf':
            # typed替换也不能跳过本profile的时间/名称能力限制；不重新读取或解析DBC。
            if not _can_source_available(source):
                errors.append(f'{source.name}: CAN only supports the fixed single-BLF profile with original seconds; a time zone is only set with absolute')
        elif source.source_type in CAN_TEXT_SOURCES and (source.config.source_type!=source.source_type or source.config.name!=source.name):
            errors.append(f'{source.name}: text CAN kind or name does not match the declaration')
    source_map = {source.name: source for source in plan.sources}
    for signal in plan.signals:
        source = source_map.get(signal.definition.source)
        if source is not None and isinstance(source.config, (LegacyCANSpec,CANTextSpec)):
            try:
                field = can_field_from_key(signal.definition.field)
                if field.channel != source.config.channel:
                    errors.append(f'{signal.definition.name}: CAN field channel does not match the source')
            except (TypeError, ValueError):
                errors.append(f'{signal.definition.name}: CAN field is not a standard six-part location')
    # 仅建立当前有限节点引用表，既不重编译表达式，也不访问来源内容。
    rules = {rule.rule_id: rule for rule in plan.rules}
    windows = {window.window_id: window for window in plan.windows}
    # 未支持状态机不能借已经构建的condition冒充可运行规则。
    for rule in plan.rules:
        if rule.rule_type not in _RULES:
            errors.append(f'{rule.rule_id}: unsupported rule kind: {rule.rule_type}')
    if type(plan.sequences) is not tuple:
        errors.append('sequences must be a frozen tuple')
    else:
        sequence_ids = set(rules) | set(windows) | {item.calculation_id for item in plan.calculations}
        sequence_ids.update(item.calculation_id for item in plan.message_calculations)
        for sequence in plan.sequences:
            try:
                sequence_dependencies(sequence, plan.rules, plan.bindings)
                if sequence.sequence_id in sequence_ids:
                    raise ValueError('duplicate plan ID: ' + sequence.sequence_id)
                sequence_ids.add(sequence.sequence_id)
            except (TypeError, ValueError) as error:
                errors.append('sequences: ' + str(error))
    # 窗口路径和explain沿同一能力判断，缺父引用明确报告而不触发字典索引异常。
    for window in plan.windows:
        if not _window_available(window, rules):
            errors.append(f'{window.window_id}: unsupported window merge/anchor or rule reference')
    # 数值与选择仅有明确九种口径，积分固定使用左侧保持；不接受legacy_sum或新插值。
    for calculation in plan.calculations:
        if (calculation.operation not in _CALCULATIONS + (COUNT_OPERATIONS + MOMENTS + SAMPLE_QUANTILES)
                and (plan.extensions is None or calculation.operation not in plan.extensions.reductions)):
            errors.append(f'{calculation.calculation_id}: unsupported calculation operation: {calculation.operation}')
        if calculation.operation in OBJECT_COUNTS:
            # typed计划同样须引用存在且对象类型相符的规则或窗口。
            target = calculation.count_target
            rule = rules.get(target)
            if (calculation.scope != 'session' or calculation.signal is not None or calculation.condition is not None
                    or calculation.unit != '1' or (target not in windows if calculation.operation == 'segment_count'
                    else rule is None or (rule.temporal_rule_type == 'condition_duration') != (calculation.operation == 'activity_count'))):
                errors.append(f'{calculation.calculation_id}: invalid entity count source or scope')
        if calculation.method != ('zoh' if calculation.operation == 'integral' else None):
            errors.append(f'{calculation.calculation_id}: unsupported calculation method: {calculation.method}')
        # 未知范围不进入explain的字典索引，不能让unsupported报告变成KeyError。
        if calculation.scope != 'session':
            scope, separator, target = calculation.scope.partition(':') if type(calculation.scope) is str else ('', '', '')
            known_event = scope == 'event' and target in rules
            known_segment = scope == 'segment' and target in windows
            if not separator or not (known_event or known_segment):
                errors.append(f'{calculation.calculation_id}: unsupported calculation scope: {calculation.scope}')
    # 新消息域独立于普通指标；typed替换仍核实际来源、完整定位和原声明身份。
    if type(plan.message_calculations) is not tuple:
        errors.append('message_calculations must be a frozen tuple')
    elif plan.message_calculations:
        ids = {item.rule_id for item in plan.rules} | {item.window_id for item in plan.windows}
        ids.update(item.calculation_id for item in plan.calculations)
        for calculation in plan.message_calculations:
            try:
                require_message_calculation(calculation, plan.sources, plan.bindings)
            except (TypeError, ValueError) as error:
                name = calculation.calculation_id if type(calculation) is MessageCalculationPlan else 'message_calculations'
                errors.append(f'{name}: unsupported per-message calculation: {error}')
                continue
            if calculation.calculation_id in ids:
                errors.append(f'{calculation.calculation_id}: duplicate plan ID')
            ids.add(calculation.calculation_id)
            # 按实际帧间隔累计只在fast实现（FIX-RIGID-02/D1）；普通分析按实际时间积分有calculations的integral。
            if calculation.interval_parameter is not None:
                errors.append(f'{calculation.calculation_id}: parameter {calculation.interval_parameter} set to actual only works with fast (python -m chronaxis fast run); '
                              'for a normal analysis that integrates over actual time, use operation: integral in calculations')
    # 新结果表/清单与原始BLF请求分别检查，不让typed错误靠原raw_config冒充合法。
    if plan.outputs.tables not in ('readable_csv', 'csv', 'jsonl') or plan.outputs.manifest != 'json':
        errors.append('unsupported result table or manifest format')
    if type(plan.outputs.contributions) is not str or plan.outputs.contributions not in ('none', 'full'):
        errors.append('outputs.contributions must be none or full')
    # typed替换不能借旧raw_config绕过requested门禁；这里只收集静态错误，不打开来源。
    try:
        require_can_decode_scope(plan)
    except (TypeError, ValueError) as error:
        errors.append(str(error))
    return tuple(errors)


def _extension_backend_errors(plan):
    """检查此次输出实际用到的宿主操作。参数: 已构建计划。返回: 后端诊断。异常: 非法计划。

    在打开日志前检查，只查看编译好的表达式与变换。未引用的函数不要求提供当前后端。
    """
    registry = plan.extensions
    if registry is None:
        return ()
    from .transforms import active_transforms
    expressions = [expr for rule in plan.rules for expr in rule.expressions]
    expressions.extend(expr for item in plan.calculations for expr in (item.condition, item.signal) if expr is not None)
    expressions.extend(item.expr for item in plan.message_calculations)
    expressions.extend(plan.edit_values)
    names = {alias for expr in expressions for alias in expr.dependencies}
    active = active_transforms(plan, names)
    expressions.extend(item.expression for item in active)
    required = {item.operation: registry.reductions[item.operation] for item in plan.calculations
                if item.operation in registry.reductions}
    required.update({item.operation: registry.transforms[item.operation] for item in active
                     if item.operation in registry.transforms})
    todo = [expr.root for expr in expressions]
    seen = set()
    while todo:
        node = todo.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if node.operator == 'host_function':
            required[node.name] = registry.functions[node.name]
        todo.extend(node.args)
    errors = []
    for name, spec in sorted(required.items()):
        try:
            spec.require_backend(select_backend(plan).selected)
        except ValueError as error:
            errors.append(f'{name}: {error}')
    return tuple(errors)


def dbc_invalid_messages(plan):
    """列出DBC取值表无效码的自动判定结果，并提醒没有标出无效码的信号（FIX-INVALID-01/E1）。

    参数: plan为AnalysisPlan。返回: 说明文字列表：每个已识别信号一条；取值表没有标出无效码、
        用户也没有写invalid_values或valid_range的信号合并一条；读不到DBC取值表的信号与IEEE浮点信号各合并一条。
        没有DBC信号时为空列表。
    异常: 无；只读计划中已冻结的识别结果，不重新读取DBC或日志。
    """
    messages, unmarked, floats, unavailable = [], [], [], []
    for item in plan.signals:
        definition = item.definition
        status = definition.dbc_invalid_status
        if status == 'found':
            messages.append(f'{definition.name}: excluded automatically by the DBC value table: {definition.dbc_invalid_note}; '
                            'if not wanted, write dbc_invalid: ignore for this signal.')
        elif status == 'none' and not definition.invalid_values and definition.valid_range is None:
            unmarked.append(definition.name)
        elif status == 'float':
            floats.append(definition.name)
        elif status == 'unavailable':
            unavailable.append(f'{definition.name} ({definition.dbc_invalid_note})')
    if unmarked:
        messages.append('The DBC value tables of these signals mark no invalid codes, so no value is treated as invalid: ' + ', '.join(unmarked)
                        + '. If the data specification has other invalid codes, write invalid_raw_codes or valid_range.')
    if unavailable:
        messages.append('The DBC value tables of these signals could not be read, so invalid codes were not checked: ' + ', '.join(unavailable)
                        + '. The run needs this DBC and these signal definitions too.')
    if floats:
        messages.append('These signals are IEEE floats in the DBC, so value tables are not used for invalid codes: ' + ', '.join(floats)
                        + '. If needed, write decoded values in invalid_values, or write valid_range.')
    return messages


def state_text_messages(plan):
    """提醒“带引号的数字文字”实际选中的状态码（FIX-STATE-01）。

    参数: plan为AnalysisPlan。
    返回: 提醒文字列表，每处一条，写明配置位置；没有这种写法时为空列表。
    异常: 无；只读计划中已冻结的配置副本、信号定义与预设绑定，不读取DBC或日志。
    流程: 在表达式字段中找“信号 与 带引号文字”的比较，以及充电预设mode_value中的文字；文字像数字、取值表里
        有这段文字、但对应的码不是这个数字时（例如取值表0 "1"、1 "0"时写state == "1"），提醒按文字比较选中的是哪个码。
        不改变比较结果，也不报错：码和文字交叉的取值表是合法写法。
    """
    import ast
    from collections.abc import Mapping
    from ..core.state_labels import numeric_text_notice
    from .dbc_defaults import _STATE_TEXT_KEYS
    signals = {item.definition.name: item.definition for item in plan.signals}
    messages = []
    pending = [(key, plan.raw_config.get(key, ())) for key in ('derived', 'rules', 'calculations', 'message_calculations', 'presets')]
    while pending:
        path, item = pending.pop(0)
        if isinstance(item, (tuple, list)):
            pending[0:0] = [(f'{path}[{index}]', child) for index, child in enumerate(item)]
        elif isinstance(item, Mapping):
            for key, value in item.items():
                if key == 'metadata':
                    continue
                if isinstance(value, (tuple, list, Mapping)):
                    pending.append((f'{path}.{key}', value))
                elif isinstance(value, str) and key in _STATE_TEXT_KEYS and ('"' in value or "'" in value):
                    try:
                        tree = ast.parse(value, mode='eval')
                    except (SyntaxError, ValueError):
                        continue
                    for node in ast.walk(tree):
                        if not isinstance(node, ast.Compare):
                            continue
                        operands = (node.left, *node.comparators)
                        for left, right in zip(operands, operands[1:]):
                            for target, literal in ((left, right), (right, left)):
                                if (isinstance(target, ast.Name) and target.id in signals
                                        and isinstance(literal, ast.Constant) and type(literal.value) is str):
                                    note = numeric_text_notice(signals[target.id], literal.value)
                                    if note:
                                        messages.append(f'{path}.{key}: {note}; write it as {target.id} == {literal.value.strip()}.')
    # 充电预设mode_value中的文字：mode角色的实际信号来自本次解析的预设绑定。
    for index, (spec, bindings) in enumerate(zip(plan.presets, plan.preset_bindings)):
        if spec.preset_type != 'charge_session':
            continue
        value = spec.parameters.get('mode_value')
        values = list(value) if isinstance(value, (tuple, list)) else [value]
        mode = next((item.definition for item in bindings if item.contract.role == 'mode'), None)
        for text in values:
            if mode is not None and type(text) is str:
                note = numeric_text_notice(mode, text)
                if note:
                    messages.append(f'presets[{index}].parameters.mode_value: {note}; write it as the number {text.strip()}.')
    return messages


def time_condition_messages(plan: AnalysisPlan) -> list:
    """说明规则条件里的时间比较与它们的执行方式（TIME-COND-01），validate、explain与run的摘要共用。

    参数: plan (AnalysisPlan): 已构建的计划。
    返回: 英文说明列表：每条有时间比较的规则一行（按哪个来源换算、各比较的含义），最后一行说明在切点上补查；没有时间比较时为空列表。
        按列路径与逐组循环都支持时间条件（TIME-COND-01/B2），这里不再说明退回。
    异常: 无；不读取文件。
    """
    timed = [rule for rule in plan.rules if rule.time_comparisons]
    if not timed:
        return []
    # 什么时候换算：CAN文件来源打开文件时，信号表与内存来源运行开始时（B4）。
    from .time_conditions import conversion_moment
    lines = [f'{rule.rule_id}: time conditions, read with the recorded times of source {rule.time_source} '
             f'(the analysis times are worked out {conversion_moment(plan.sources, rule.time_source)}): '
             + '; '.join(item.describe() for item in rule.time_comparisons) for rule in timed]
    lines.append('Rules with time conditions are checked again at each time written in them, '
                 'so an activity starts and ends exactly at that time even without a frame there.')
    return lines


def frame_edit_messages(plan: AnalysisPlan) -> list:
    """列出原帧导出里的每条改写（CAN-TOOLS-03/C2），validate、explain与run的摘要共用。

    参数: plan (AnalysisPlan): 已构建的计划。
    返回: 英文说明列表：每条改写一行（信号、所在报文与位、写入的物理值与原始码或取值来源、when），用了取值文件时最多列20条；打开校正时再每个报文一行（计数器、校验码与算法）
        及未校正的报文；最后一行说明计数器与校验码；没有改写时为空列表。
    异常: 无；不读取文件。
    """
    from .export_options import CANFramesOutput
    option = getattr(plan.outputs, 'can_frames', None)
    # validate也收到类型不对的计划（例如测试里换进去的未支持值）：不是原帧输出对象时没有改写可列，不在这里报错。
    if type(option) is not CANFramesOutput or not option.edits:
        return []
    # 取值文件一次可以有几百列，只列前20条（与转换命令的摘要相同，CAN-TOOLS-04/D1）。
    shown = option.edits[:20] if any(item.table is not None for item in option.edits) else option.edits
    lines = [item.text(number) for number, item in enumerate(shown, 1)]
    if len(shown) < len(option.edits):
        lines.append(f'... {len(option.edits) - len(shown)} more edits')
    from ..can_convert import EDIT_NOTE
    from ..results.frame_protection import FIX_NOTE
    protection = option.protection
    if protection is not None:
        # 打开校正时（C3）：列出各报文的计数器、校验码与算法，以及被改写却没写在protection里的报文。
        lines += [item.text(number) for number, item in enumerate(protection.items, 1)]
        if protection.uncovered:
            lines.append('not corrected (not in protection): ' + ', '.join(protection.uncovered))
    note = EDIT_NOTE if protection is None else FIX_NOTE
    lines.append('Frame edits: ' + note + '; conditions (when)' + (' and values taken with from' if any(item.taken is not None for item in option.edits) else '')
                 + ' are worked out from the original values')
    return lines


def time_source_errors(plan: AnalysisPlan, requirements: 'InputRequirements') -> tuple:
    """规则比较了elapsed、它的time_source是信号表或内存来源、这个来源却不会被读取时的错误（TIME-COND-01）。

    参数: plan (AnalysisPlan): 已构建的计划；requirements (InputRequirements): 同一计划的读取需求。
    返回: 英文错误文字的tuple；没有这种情况时为空tuple。
    异常: 无。
    原因: 这两种来源的elapsed从第一条记录算起；没有任何结果用到它的信号时它不会被读取，第一条记录无从得知。
        只比较time、time_of_day的规则不用第一条记录（绝对时间的来源按时间设置换算，B4），不报错；
        CAN文件来源不受影响：运行开始时直接读各文件的第一条报文。
    """
    kinds = {source.name: source.source_type for source in plan.sources}
    names = {'signal_csv': 'a signal table', 'memory': 'a memory source'}
    errors = []
    for rule in plan.rules:
        source = rule.time_source
        if (source is None or kinds.get(source) not in names or requirements.for_source(source).active
                or all(item.kind != 'elapsed' for item in rule.time_comparisons)):
            continue
        errors.append(f'{rule.rule_id}: elapsed is counted from the first record of time_source {source}, which is '
                      f'{names[kinds[source]]}, but no result of this config uses a signal of {source}, so it is not read '
                      f'and its first record is not known; use a signal of {source} in a condition or calculation, '
                      'or set time_source to a source that is read')
    return tuple(errors)


def validate_analysis_plan(plan: AnalysisPlan) -> ValidationReport:
    """报告静态配置有效性及当前读取、执行和发布能力限制。

    参数:
        plan (AnalysisPlan): from_dict或load_analysis_plan已经构建的不可变计划。
    返回:
        ValidationReport。合法已接入计划valid为True且errors为空；warnings保留尚未核实的
        字段、观测范围和单位状态，capability_status记录当前接入情况。
        execution_ready随静态能力错误为False或True，不表示已读取或保证实际RAM。
    异常:
        TypeError: 输入不是AnalysisPlan；配置构建错误应由构建入口先报告。
    副作用:
        无来源读取，不重新核实CSV、BLF/DBC、实际字段或物理测量含义。
    """
    # 不把自由配置或类名占位当已校验计划。
    if not isinstance(plan, AnalysisPlan):
        # 用户应先调用严格构建入口。
        raise TypeError('validate_analysis_plan needs an AnalysisPlan')
    # 限制逐来源保留，不以dataset.domain冒充观测范围。
    errors, warnings = _static_errors(plan) + _extension_backend_errors(plan), []
    # 仅实际会创建受管读取进程的来源检查当前Linux能力；普通串行不需该接口。
    from .process_execution import source_execution_facts
    from ..process_capabilities import managed_worker_warnings
    if not errors:
        warnings.extend(managed_worker_warnings(
            any(item['read_process_limit'] > 0 for item in source_execution_facts(plan)), 'this analysis plan'))
    # 明示待查周期，静态报告不能把None误解为无限保持或完成了DBC核实。
    pending_validity = tuple(item.definition.name for item in plan.signals
                             if item.definition.valid_for_ns is None)
    if pending_validity:
        warnings.append('valid_for of these signals will be 3 times the DBC period at run time: '
                        + ', '.join(pending_validity) + '. If the DBC has no period, write period or valid_for.')
    # DBC取值表无效码的识别结果与未标出提醒，run输出同样给出（FIX-INVALID-01/E1）。
    warnings.extend(dbc_invalid_messages(plan))
    # 带引号的数字文字实际选中的状态码（FIX-STATE-01），run输出同样给出。
    warnings.extend(state_text_messages(plan))
    requirements = None
    if not errors:
        try:
            requirements = collect_input_requirements(plan)
        except (TypeError, ValueError) as error:
            errors += ('cannot work out the input needs: ' + str(error),)
    if requirements is not None:
        # 时间按信号表、内存来源换算而那个来源不会被读取（TIME-COND-01）：elapsed的零点无从得知，检查配置时就报出。
        errors += time_source_errors(plan, requirements)
    # 状态来自当前实际接线，没有导入旧reader。
    capabilities = {'configuration_static': 'implemented', 'memory': 'implemented', 'signal_csv': 'implemented', 'signal_mdf': 'implemented',
                    'can_blf': 'implemented', PROFILE_ID: 'implemented', 'can_asc': 'implemented','asc_or_blf':'implemented','can_mdf':'implemented','raw_can_csv':'implemented',
                    'runner': 'implemented', 'bounded_result_publish': 'implemented',
                    'legacy_profiles': 'partial' if any(item.source_type == 'can_blf' for item in plan.sources) else 'unavailable',
                    'preset_expansion': 'implemented', 'legacy_sum': 'unavailable',
                    'time_calculations': 'implemented', 'selection_rows': 'implemented',
                    'window_segments': 'implemented', 'start_only': 'implemented'}
    if plan.sequences:
        capabilities['sequence_timeout'] = 'implemented' if not errors else 'unavailable'
        warnings.append('sequence pairs instant events first in, first out; the delay limits include both ends. No response is reported only when the response data are complete; missing data or an early end of file gives indeterminate.')
    if any(rule.stability is not None for rule in plan.rules):
        capabilities['stability'] = 'implemented' if not errors else 'unavailable'
        warnings.append('Hysteresis and debounce give activities after a change is confirmed; in between the previous state is kept, with no earlier data it is UNKNOWN, and overlapping enter and exit conditions are an error. State is not reset between files or batches; these rules cannot be used as sequence input yet.')
    if any(preset.preset_type == 'threshold_excursion' for preset in plan.presets):
        capabilities['threshold_excursion'] = 'implemented' if not errors else 'unavailable'
        warnings.append('threshold_excursion: enters at the high threshold and exits at the low threshold, both including equality; each event\'s duration is in seconds, and run.threshold_durations keeps the known alarm total and the unknown time of this run. With unknown time the full total is null, and with no data it is no_observation. A custom unit is only checked as the same name without conversion and stays unverified.')
    if any(rule.start_end is not None for rule in plan.rules):
        capabilities['start_end'] = 'implemented' if not errors else 'unavailable'
        warnings.append('start_end records from a new rising edge of the start condition to the end condition or the time limit; the first start can be configured. timeout means the time ran out while the end condition could be checked; missing data stays interrupted/truncated. A new start during an activity is not queued, and files or batches do not reset it.')
    if any(rule.transition is not None for rule in plan.rules):
        capabilities['transition'] = 'implemented' if not errors else 'unavailable'
        warnings.append('transition counts a jump only when the time right before it was in the from state (from true, to false) and the to state turns true at that moment; '
                        'any other value in between, an expired signal or an invalid value breaks it. Hold durations are minimums in recorded time; a jump whose hold cannot be confirmed before the data ends is not written.')
    # 规则条件里的时间比较（TIME-COND-01）：逐条列出，具体分析时间打开文件时才换算；执行走逐组循环。
    notes = time_condition_messages(plan)
    if notes:
        capabilities['time_conditions'] = 'implemented' if not errors else 'unavailable'
        warnings.extend(notes)
    # 原帧导出里按信号改写（CAN-TOOLS-03/C2）：逐条列出信号、位置、写入的值与码、when。
    edits = frame_edit_messages(plan)
    if edits:
        capabilities['frame_edits'] = 'implemented' if not errors else 'unavailable'
        warnings.extend(edits)
    if any(rule.rule_type == 'window_delta' for rule in plan.rules):
        capabilities['window_delta'] = 'implemented' if not errors else 'unavailable'
        warnings.append('window_delta is judged over a complete finite window that holds each value until the next one; a short window or a gap gives UNKNOWN. It outputs rising instant events, the window settings stay in the plan, and it cannot be used as sequence input yet.')
    if plan.message_calculations:
        # 只在显式请求新模式时增加能力事实；旧空计划报告不因新模型出现而改变。
        available = type(plan.message_calculations) is tuple
        if available:
            for calculation in plan.message_calculations:
                try:
                    require_message_calculation(calculation, plan.sources, plan.bindings)
                except (TypeError, ValueError):
                    available = False
        capabilities.update(legacy_sum='partial',
            legacy_sum_current_message='implemented' if available else 'unavailable',
            legacy_sum_profile_compat='unavailable')
        scope_text = 'each frame is matched within the requested [start,end)' if plan.dataset.domain_explicit else 'each frame of the whole file is matched, without a time filter'
        warnings.append('legacy_sum: only explicit current_message-v1 with session scope, ' + scope_text + '; a frame with a missing value is invalid and skipped, the previous value is not used, no normal TTL is applied, and it is not multiplied by the real dt')
        warnings.append('legacy_sum: the profile only uses the original decode path; legacy_evaluation_output=false is kept, the old ChrgInfo trigger/cache compatibility is not wired, and passing the static check does not prove the CAN capture or the results')
        warnings.append('legacy_sum: raw contributions are not rounded, and only the final summary uses round(raw_sum, 6); no evaluation or all skipped gives None, and no time coverage is filled in; history_ns only explains the hold needs of a normal analysis')
        if type(plan.message_calculations) is tuple and any(
                type(item) is MessageCalculationPlan and item.disjunction is not None for item in plan.message_calculations):
            capabilities['legacy_sum_disjunction'] = 'implemented' if available else 'unavailable'
            warnings.append('disjunction: each raw contribution goes to a bucket by the sign of its decoded field, without absolute values or extra scale/offset; zero goes to neither bucket, and a missing or non-finite direction keeps its reason; the static setting does not prove the real bucket results')
    # CSV表头/实际范围尚未打开，memory空也无观测证明。
    for source in plan.sources:
        # 所有来源实际观测范围须由运行进度另证明。
        if plan.dataset.domain_explicit:
            warnings.append(f'{source.name}: the requested domain does not prove the real data range')
        else:
            warnings.append(f'{source.name}: no time filter set; domain=None does not mean an empty file or no data')
        # file source尚未核实列/文件，metadata声明不等于verified。
        if source.source_type == 'signal_csv':
            # 无额外reader/DBC加载兑现静态字段验证。
            warnings.append(f'{source.name}: the file and its headers were not read yet, metadata_status=declared')
        elif source.source_type == 'can_blf':
            # 静态声明不能证明实际DBC字段/单位；进程行为由当前来源调度单独报告。
            warnings.append(f'{source.name}: the input, DBC fields and units are checked when reading, metadata_status=declared')
            warnings.append(f'{source.name}: a matching frame without a needed signal makes it invalid, and other frames do not update it; decoding follows this source\'s settings')
            warnings.append(f'{source.name}: the memory budget counts this layer\'s estimate, not the RSS limit of the reader library or worker processes')
            if isinstance(source.config, LegacyCANSpec) and source.config.decode_scope == 'requested':
                warnings.append(f'{source.name}: only the signals the results need and the frames of per-message selectors are decoded; '
                    'all frames are still read in their original order and other frames are not decoded; times are handled as their users need.')
            elif isinstance(source.config, LegacyCANSpec) and source.config.decode_scope == 'all':
                warnings.append(f'{source.name}: all is set, so every frame is decoded, samples are made for every declaration of this source, '
                    'and real fields and units are checked; history_ns still lists only the TTL/pre the results need, which does not mean these samples were trimmed.')
        elif source.source_type == 'memory' and isinstance(source.config, SourceSpec) and not source.config.rows:
            # 空memory也不伪造字段/覆盖。
            warnings.append(f'{source.name}: empty memory, no real fields or data')
    # 未注册单位标签保留unverified事实。
    for signal in plan.signals:
        # 普通分析允许未知单位标签，但不能称已核实转换。
        if signal.definition.unit_status != 'verified':
            # 预设角色契约后续需要额外严格检查。
            warnings.append(f'{signal.definition.name}: unit relation unverified')
    if requirements is not None:
        # 完整声明仍通过静态检查；这里不把声明、消息字段和实际普通样本混为一谈。
        used = set(requirements.required_aliases)
        diagnostic_sources = {source.name for source in plan.sources
            if source.source_type == 'can_blf' and isinstance(source.config, LegacyCANSpec)
            and source.config.decode_scope == 'all'}
        diagnostic_aliases = {item.definition.name for item in plan.signals
            if item.definition.source in diagnostic_sources}
        unused = tuple(item.definition.name for item in plan.signals
            if item.definition.name not in used and item.definition.name not in diagnostic_aliases)
        message_only = tuple(name for name in requirements.message_aliases
            if name not in requirements.ordinary_sample_aliases and name not in diagnostic_aliases)
        warnings.append('Signal declarations are separate from the real input needs: results need time samples only for normal analysis inputs, and per-message inputs use the current frame. This report has not checked any run-time values.')
        if unused:
            warnings.append('Signals no result uses get only the static check; their values are not read: ' + ', '.join(unused))
        if message_only:
            warnings.append('Used only by per-message calculations, so no normal samples or TTL history: ' + ', '.join(message_only))
        for source_requirement in requirements.sources:
            warnings.append(f'{source_requirement.source}: input_check={source_requirement.input_check}, '
                f'time_scope={source_requirement.time_scope}; ' + ' '.join(source_requirement.reasons))
            if source_requirement.time_scope == 'none':
                warnings.append(f'{source_requirement.source}: frame times are not collected, so no whole-file data range or full time check summary is made.')
            elif source_requirement.time_scope == 'selected':
                warnings.append(f'{source_requirement.source}: only the needed records go through the time filter; their range is not the data range of the whole file.')
            else:
                warnings.append(f'{source_requirement.source}: times of the whole source are kept; having no signal inputs does not mean the source can be skipped.')
    if plan.message_calculations:
        warnings.append('Per-message calculations use the current record stream; contributions are written only with outputs.contributions=full.')
    # ready只说明代码路径可用；真实输入、实际预算及发布成功仍由运行与write分别验证。
    warnings.append('The public AnalysisRunner, bounded temporary results and Windows publishing are wired; passing the static check does not prove the input was read or that peak RAM fits the budget')
    # 所有输出容器只读，调用者不能改能力状态。
    capabilities['interval_execution'] = 'implemented'
    capabilities['demand_lifecycle'] = 'implemented'
    warnings.append('By default this config writes no contributions, trace or integrity summary; intervals and on-demand execution are wired, and the real input and results still need a run to check.')
    return ValidationReport(not errors, errors, tuple(warnings), MappingProxyType(capabilities), not errors)


def explain_analysis_plan(plan: AnalysisPlan) -> ExplainReport:
    """列出计划依赖、各节点计算方式、历史需求和预算声明。

    参数:
        plan (AnalysisPlan): 已通过静态构建的不可变计划。
    返回:
        ExplainReport。包括同一校验限制、依赖节点、history_ns和budget只读映射。
        已有数值内核与尚未接入节点分别标记，不能将整份计划当作全数组执行。
    异常:
        TypeError: 输入不是AnalysisPlan。
    处理流程:
        展开派生、规则、窗口和指标依赖；事件或片段范围的条件也参与依赖收集。
        原信号有效期与所需窗口pre取较大时长，只报告需求，不修改输入读取范围。
    副作用:
        不运行分析、不读取数据，也不测量内存峰值。
    """
    # 与validate使用同一能力判断，避免两个入口不一致。
    validation = validate_analysis_plan(plan)
    requirements = collect_input_requirements(plan) if validation.valid else None
    # 节点依赖由实际白名单编译结果提供；有效view仅覆盖backend，不重建声明身份。
    nodes = []
    backend_selection = select_backend(plan)
    backend = backend_selection.selected
    for transform in plan.transforms:
        nodes.append(ExplainNode(transform.name,'transform:'+transform.operation,transform.expression.dependencies,
                                 transform.output.unit,backend))
    # 派生声明选择数值实现；实际执行可用生产逐点或批量数组核，此处不运行数据。
    for item, expression in zip(plan.derived, plan.derived_expressions):
        # 不把semantic名称当原依赖。
        nodes.append(ExplainNode(item.definition.name, 'derived', expression.dependencies, expression.root.unit, backend))
    for aggregation in plan.aggregations:
        nodes.append(ExplainNode(aggregation.name,'aggregation:'+aggregation.operation,
                                 (aggregation.source_id,),aggregation.unit,'state_driver'))
    # 活动/边沿生命周期允许状态驱动，不伪称数组ufunc。
    for rule in plan.rules:
        # 已接线规则保持state_driver，未知typed kind不能被名称占位冒充真实检测器。
        nodes.append(ExplainNode(rule.rule_id, 'rule:' + rule.rule_type, rule.dependencies, None,
            'state_driver' if rule.rule_type in _RULES else 'unavailable'))
    if type(plan.sequences) is tuple:
        for sequence in plan.sequences:
            try:
                dependencies = sequence_dependencies(sequence, plan.rules, plan.bindings)
            except (TypeError, ValueError):
                dependencies = ()
            nodes.append(ExplainNode(getattr(sequence, 'sequence_id', 'sequences'), 'sequence:timeout',
                dependencies, 'ns', 'state_driver' if validation.valid else 'unavailable'))
    # 窗口引用的实际规则依赖明确。
    rules = {item.rule_id: item for item in plan.rules}
    # 两个独立窗口扩展/合并/裁剪算法已有入口，原始导出能力另行报告。
    for window in plan.windows:
        # 原规则与窗口依赖明确保留。
        rule = rules.get(window.event)
        available = _window_available(window, rules)
        nodes.append(ExplainNode(window.window_id, 'window:' + window.merge,
            () if rule is None else rule.dependencies, None, backend if available else 'unavailable'))
    # segment范围必须定位产生窗口的原规则。
    windows = {item.window_id: item for item in plan.windows}
    # 结果统计范围的联合依赖已由解析器检查。
    for calculation in plan.calculations:
        # 值/条件依赖在报告中保留，不包含其他无关来源。
        used = {name for expression in (calculation.signal, calculation.condition) if expression is not None for name in expression.dependencies}
        # event/segment范围条件也是指标的真实依赖。
        available = (calculation.operation in _CALCULATIONS + (COUNT_OPERATIONS + MOMENTS + SAMPLE_QUANTILES)
                     or plan.extensions is not None and calculation.operation in plan.extensions.reductions) and calculation.method == ('zoh' if calculation.operation == 'integral' else None)
        if calculation.operation in OBJECT_COUNTS:
            target = calculation.count_target
            window = windows.get(target) if calculation.operation == 'segment_count' else None
            rule = rules.get(window.event if window is not None else target)
            if rule is not None:
                used.update(rule.dependencies)
        if calculation.scope != 'session':
            # 正常配置已验证；typed负例仍报告unavailable及errors，不以缺引用触发KeyError。
            scope, _, target = calculation.scope.partition(':') if type(calculation.scope) is str else ('', '', '')
            # segment间接关联原活动/点事件条件。
            window = windows.get(target) if scope == 'segment' else None
            event = target if scope == 'event' else None if window is None else window.event
            # 不遗漏仅用于定义统计范围的来源。
            rule = rules.get(event)
            if rule is None:
                available = False
            else:
                used.update(rule.dependencies)
                if rule.rule_type not in _RULES or window is not None and not _window_available(window, rules):
                    available = False
        # 排序只用于规范报告，不改变来源调用顺序。
        dependencies = tuple(sorted(used))
        # 数值节点采用有效backend；范围或算子不支持时明确保留unavailable。
        nodes.append(ExplainNode(calculation.calculation_id, 'calculation:' + calculation.operation, dependencies, calculation.unit,
            backend if available else 'unavailable'))
    if type(plan.message_calculations) is tuple:
        for calculation in plan.message_calculations:
            if type(calculation) is not MessageCalculationPlan:
                continue
            try:
                require_message_calculation(calculation, plan.sources, plan.bindings)
                available = True
            except (TypeError, ValueError):
                available = False
            # 参数不伪装成来源列；状态/累计为有序驱动，表达式使用本次真实后端。
            dependencies = calculation.expr.dependencies
            if calculation.disjunction is not None:
                dependencies = tuple(sorted(set((*dependencies, calculation.disjunction.signal))))
            nodes.append(ExplainNode(calculation.calculation_id, 'message_calculation:legacy_sum',
                dependencies, calculation.unit, backend if available else 'unavailable'))
    # 普通样本才有TTL/pre历史；逐消息字段与未引用声明不产生此项需求。
    for name,expected in (('signal_csv',SignalCSVOutput),('signal_mf4',SignalCSVOutput),('can_frames',CANFramesOutput)):
        option=getattr(plan.outputs,name)
        if type(option) is expected:
            dependencies=(option.source,) if name=='can_frames' else option.spec.signals
            if option.window is not None:
                dependencies=(*dependencies,option.window)
            nodes.append(ExplainNode('outputs.'+name,'output:'+name,dependencies,None,
                backend if validation.execution_ready else 'unavailable'))
    ordinary = () if requirements is None else requirements.ordinary_sample_aliases
    history = {item.definition.name: item.definition.valid_for_ns for item in plan.signals
               if item.definition.name in ordinary}
    if requirements is not None and requirements.transform_names:
        # 级联实际窗口的前史相加；固定周期的实际跨度需读到相邻原帧才确定。
        choices=dict(plan.intervals.resolved)
        horizons={}
        for t in plan.transforms:
            if t.name not in requirements.transform_names:
                continue
            own=t.max_gap_ns if t.max_gap_ns is not None else t.window_ns
            inherited=[horizons[n] for n in t.expression.dependencies if n in horizons]
            unknown=any(v is None for v in inherited) or (t.window_ns is not None and choices[t.name].mode!='actual')
            horizon=None if unknown else own+max(inherited,default=0)
            horizons[t.name]=horizon
            for n in t.physical:
                if n in history:
                    history[n]=None if history[n] is None or horizon is None else max(history[n],horizon)
    # 回看窗口也是必要历史，不能只报告TTL而漏掉新条件保留的片段。
    for rule in plan.rules:
        if rule.rule_type == 'window_delta':
            for name in rule.dependencies:
                if name in history and history[name] is not None:
                    history[name] = max(history[name], rule.window_delta.window_ns)
    # pre上下文可能需要原依赖更多历史，仅声明需求，不影响旧读范围。
    for window in plan.windows:
        rule = rules.get(window.event)
        if rule is None:
            continue
        # 同一原依赖保留更大必要上下文。
        for name in rule.dependencies:
            # typed非法计划没有可执行需求，不靠缺失依赖制造历史证明。
            if name in history and history[name] is not None:
                history[name] = max(history[name], window.pre_ns)
    # 片段内指标值/选择条件也可能需要pre历史。
    for calculation in plan.calculations:
        # 仅segment请求会把窗口pre应用于该指标。
        if type(calculation.scope) is str and calculation.scope.startswith('segment:'):
            # 引用已由严格解析器验证。
            window = windows.get(calculation.scope.partition(':')[2])
            if window is None:
                continue
            # 值及选择条件都保留必要历史声明。
            for expression in (calculation.signal, calculation.condition):
                # 未配置选择不制造依赖。
                if expression is not None:
                    # 原依赖的有效期与前置上下文pre取较大时长，声明必要历史范围。
                    for name in expression.dependencies:
                        # 不宣称整任务峰值内存或读取下推。
                        if name in history and history[name] is not None:
                            history[name] = max(history[name], window.pre_ns)
    # 原样报告配置限额，不能假称其已执行。
    budget = {'memory_budget_bytes': plan.execution.memory_budget_bytes, 'batch_rows': plan.execution.batch_rows,
              'result_buffer_rows': plan.execution.result_buffer_rows, 'spool_quota_bytes': plan.execution.spool_quota_bytes,
              'process_count': plan.execution.process_count}
    # 冻结所有结果容器以保留当前计划身份。
    from .process_execution import source_execution_facts
    return ExplainReport(validation, plan.identity, tuple(item.name for item in plan.sources),
        tuple(nodes), MappingProxyType(history), MappingProxyType(budget), requirements,
        plan.intervals if type(plan.intervals) is IntervalPlan else None,
        plan.diagnostics if type(plan.diagnostics) is DiagnosticPlan else None,
        tuple(MappingProxyType(item) for item in source_execution_facts(plan)),
        backend_selection.requested, backend_selection.selected, backend_selection.reason)
