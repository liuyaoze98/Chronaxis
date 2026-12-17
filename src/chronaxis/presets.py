"""校验领域预设的角色契约，展开为可序列化的类型化公共声明。

预设没有版本（PRESET-ONE-01）：每种预设只有一套参数，新增能力都是可选参数。

输入PresetSpec与当前SignalDefinition tuple，输出PlanFragment；不读取来源或执行分析。
先严格校验参数，再显式优先解析角色/检查转换后契约，最后生成简单别名表达式和节点。
候选语义名只属于本模块的角色契约，不是通用核心领域目录或行业标准。
声明会交给AnalysisPlan正常编译；不使用eval、不推断方向/位置/阈值或补造真实数据。
输入/输出均不可变；JSON序列化返回独立副本。执行、资源预算和报文导出由执行层负责。
"""

# 算法与公开声明模型分开，避免AnalysisPlan/构建器循环。
from .core.binding import SignalDefinition
from .core.expression import DerivedDefinition
from .core.types import SignalDType as D
from .core.windows import WindowSpec
from .planning.checks import (PlanValidationError, choice_at, duration_at, json_value,
                              array_at, number_at, object_at, text_at)
from .planning.preset_models import (RoleContract, RoleBinding, PresetSpec, PresetRule,
                                    PresetCalculation, PlanFragment, CHARGE_ROLES, FAULT_ROLES, COMMAND_ROLES,
                                    CHARGE_SIGNS, PresetAggregation)
from .planning.sequences import SequencePlan
from .timebase.conversion import INT64_MIN, INT64_MAX


def _parameters(spec, signals=()):
    """按kind检查工程参数，保持原数值并将时长转换为整数ns。

    参数: spec为PresetSpec；参数值来自独立JSON快照。
    返回: 新dict，仅内部使用已校验参数，不作为公开无类型片段。
    异常: PlanValidationError为缺项、未知参数、bool伪数值、非有限或错误范围。
    """
    # 将不可变快照还原为局部原生对象，严格拒绝未声明参数。
    path = '$.preset.parameters'
    if spec.preset_type == 'charge_session':
        result = _charge_parameters(spec, path)
    elif spec.preset_type == 'fault_context':
        # alarm_condition可代替布尔alarm角色（FIX-RIGID-01/D1，PRESET-ONE-01起不分版本）。
        raw = object_at(json_value(spec.parameters), path, (), ('pre', 'post', 'emit_initial', 'alarm_condition'))
        result = {'pre': duration_at(raw.get('pre', '0s'), path + '.pre'), 'post': duration_at(raw.get('post', '0s'), path + '.post'),
                  'emit_initial': choice_at(raw.get('emit_initial', False), (False, True), path + '.emit_initial')}
        if result['pre'] == result['post'] == 0:
            raise PlanValidationError(path, 'fault_context needs pre or post to be positive')
        result['alarm_condition'] = _condition_parameter(spec, raw, 'alarm_condition', 'alarm', path)
    elif spec.preset_type == 'threshold_excursion':
        # 默认高阈值进入、低阈值退出（direction: below相反）；拒绝重叠，不能在阈值相等时猜优先级。
        raw = object_at(json_value(spec.parameters), path, ('enter_threshold', 'exit_threshold'),
                        ('unit', 'enter_delay', 'exit_delay', 'direction'))
        if 'unit' in raw:
            unit = text_at(raw['unit'], path + '.unit')
        else:
            alias = spec.role_bindings.get('signal')
            candidates = [item for item in signals if item.name == alias]
            if len(candidates) != 1:
                raise PlanValidationError('$.preset.role_bindings.signal', 'Name exactly one bound signal so its unit can be used')
            unit = candidates[0].unit
        result = dict(unit=unit,
            enter_threshold=number_at(raw['enter_threshold'], path + '.enter_threshold'),
            exit_threshold=number_at(raw['exit_threshold'], path + '.exit_threshold'),
            enter_delay=duration_at(raw.get('enter_delay', '0ns'), path + '.enter_delay'),
            exit_delay=duration_at(raw.get('exit_delay', '0ns'), path + '.exit_delay'),
            # direction: below为“低于报警”（FIX-RIGID-01/C1）：低于等于进入阈值进入、高于等于退出阈值退出。
            direction=choice_at(raw.get('direction', 'above'), ('above', 'below'), path + '.direction'))
        if result['direction'] == 'above' and result['enter_threshold'] <= result['exit_threshold']:
            raise PlanValidationError(path, 'The enter threshold must be above the exit threshold; for an alarm above the threshold it enters at >= enter and exits at <= exit (both include equality)',
                hint='For an alarm below the threshold (low voltage, low temperature and so on), write direction: below; then the enter threshold must be below the exit threshold')
        if result['direction'] == 'below' and result['enter_threshold'] >= result['exit_threshold']:
            raise PlanValidationError(path, 'For an alarm below the threshold the enter threshold must be below the exit threshold; it enters at <= enter and exits at >= exit (both include equality)')
    else:
        # request_condition、response_condition可代替布尔角色（FIX-RIGID-01/D1，PRESET-ONE-01起不分版本）。
        raw = object_at(json_value(spec.parameters), path, ('max_delay',), ('min_delay', 'emit_initial', 'max_pending',
                        'request_condition', 'response_condition'))
        result = dict(min_delay=duration_at(raw.get('min_delay', '0s'), path + '.min_delay'),
            max_delay=duration_at(raw['max_delay'], path + '.max_delay'),
            emit_initial=choice_at(raw.get('emit_initial', False), (False, True), path + '.emit_initial'),
            max_pending=number_at(raw.get('max_pending', 65536), path + '.max_pending', integer=True, minimum=1))
        if result['min_delay'] > result['max_delay']:
            raise PlanValidationError(path, 'min_delay cannot be greater than max_delay')
        result['request_condition'] = _condition_parameter(spec, raw, 'request_condition', 'request', path)
        result['response_condition'] = _condition_parameter(spec, raw, 'response_condition', 'response', path)
    return result


def _condition_parameter(spec, raw, key, role, path):
    """读取代替一个布尔角色的条件表达式（FIX-RIGID-01/D1）。

    参数: spec为预设；raw为已检查键的参数对象；key为参数名；role为被代替的角色；path为参数对象位置。
    返回: 表达式文字，没有写时为None。
    异常: PlanValidationError为同时写了条件和该角色、不是文字或不是合法表达式。名称、类型由计划编译按普通规则检查。
    """
    import ast
    if key not in raw:
        return None
    if role in spec.role_bindings:
        raise PlanValidationError(path + '.' + key, f'{key} and role_bindings.{role}: write only one',
            hint=f'To decide by a condition, delete {role} from role_bindings; to bind a bool signal, delete {key}')
    text = text_at(raw[key], path + '.' + key)
    try:
        ast.parse(text, mode='eval')
    except SyntaxError as error:
        raise PlanValidationError(path + '.' + key, 'The condition is not a valid expression: ' + str(error.msg),
            hint='Write an expression like rules.condition, for example fault_level >= 2') from error
    return text


def _charge_parameters(spec, path):
    """检查充电预设的参数（PRESET-CHARGE-02，PRESET-ONE-01合并为唯一一套）。

    参数: spec为charge_session预设；path为参数对象的诊断位置。
    返回: 内部参数dict：mode_value为tuple（单值也化成一项）或None，current_min为数或None，extra_condition为文本或None，
        时长为整数ns，比较符、起点、能量单位为已检查的文本，compute_energy/compute_charge/session_total为bool。
    异常: PlanValidationError为未知键、类型或取值错误、没有任何判定条件、mode_value与mode角色不对应，
        或附加条件不是合法表达式（名称与类型由计划编译继续检查）。
    省略值：minimum_duration为0s、current_comparison为>、duration_comparison为>=、selection_origin为onset、
    energy_unit为kWh、compute_energy为“绑定了voltage角色”、compute_charge为true、session_total为false。
    """
    import ast
    raw = object_at(json_value(spec.parameters), path, (),
                    ('mode_value', 'extra_condition', 'current_min', 'current_comparison', 'minimum_duration',
                     'duration_comparison', 'selection_origin', 'energy_unit', 'compute_energy', 'compute_charge',
                     'session_total', 'minimum_coverage', 'partial_policy'))
    modes = None
    if 'mode_value' in raw:
        # 可写一个值或列表；单值化成一项，之后统一按“满足其一”处理。
        listed = type(raw['mode_value']) is list
        modes = tuple(array_at(raw['mode_value'], path + '.mode_value')) if listed else (raw['mode_value'],)
        if not modes:
            raise PlanValidationError(path + '.mode_value', 'mode_value needs at least one state', hint='If states are not used, delete mode_value and the mode role')
        for index, value in enumerate(modes):
            # bool是int的子类，不能当作状态码；整数码与取值表文字都可以写，与mode信号的对应在展开时检查。
            if type(value) not in (int, str):
                where = f'{path}.mode_value[{index}]' if listed else path + '.mode_value'
                raise PlanValidationError(where, 'A state must be an integer state code or text from the value table')
        if len({(type(value), value) for value in modes}) != len(modes):
            raise PlanValidationError(path + '.mode_value', 'mode_value has a duplicate state')
    extra = None
    if 'extra_condition' in raw:
        extra = text_at(raw['extra_condition'], path + '.extra_condition')
        # 只先检查语法，给出参数位置；名称、类型与单位仍由计划编译的表达式检查负责。
        try:
            ast.parse(extra, mode='eval')
        except SyntaxError as error:
            raise PlanValidationError(path + '.extra_condition', 'The extra condition is not a valid expression: ' + str(error.msg),
                hint='Write an expression like rules.condition, for example connection == 1') from error
    current_min = number_at(raw['current_min'], path + '.current_min') if 'current_min' in raw else None
    if 'current_comparison' in raw and current_min is None:
        raise PlanValidationError(path + '.current_comparison', 'current_comparison needs current_min too')
    result = dict(
        mode_value=modes, extra_condition=extra, current_min=current_min,
        current_comparison=choice_at(raw.get('current_comparison', '>'), ('>', '>='), path + '.current_comparison'),
        minimum_duration=duration_at(raw.get('minimum_duration', '0s'), path + '.minimum_duration'),
        duration_comparison=choice_at(raw.get('duration_comparison', '>='), ('>=', '>'), path + '.duration_comparison'),
        selection_origin=choice_at(raw.get('selection_origin', 'onset'), ('onset', 'confirmed'), path + '.selection_origin'),
        energy_unit=choice_at(raw.get('energy_unit', 'kWh'), ('kWh', 'Wh', 'J'), path + '.energy_unit'),
        compute_energy=choice_at(raw.get('compute_energy', 'voltage' in spec.role_bindings), (False, True), path + '.compute_energy'),
        compute_charge=choice_at(raw.get('compute_charge', True), (False, True), path + '.compute_charge'),
        session_total=choice_at(raw.get('session_total', False), (False, True), path + '.session_total'),
        minimum_coverage=number_at(raw.get('minimum_coverage', 0), path + '.minimum_coverage', minimum=0, maximum=1),
        partial_policy=choice_at(raw['partial_policy'], ('report', 'strict'), path + '.partial_policy') if 'partial_policy' in raw else None)
    if modes is None and current_min is None and extra is None:
        raise PlanValidationError(path, 'At least one charging condition is needed', hint='Write mode_value (states), current_min (current threshold) or extra_condition (extra condition)')
    # 两项计算都为false时只识别充电活动（与只写规则相同），不报错。
    if modes is None and 'mode' in spec.role_bindings:
        raise PlanValidationError(path + '.mode_value', 'When the mode role is bound, write mode_value', hint='If states are not used, delete mode from role_bindings')
    return result


def _mismatches(definition, contract, *, generic_unit=False):
    """列出转换后声明未满足的角色字段，不能用自由metadata放宽质量。

    参数: definition为SignalDefinition；contract为角色契约；generic_unit允许明确同名无转换的自定义单位。
    返回: tuple[str, ...]，空表示字段契约通过，不证明真实数据正确。
    异常: 无主动异常；输入类型由公共解析入口证明。
    """
    # 逐字段诊断方便缺项/歧义时列出候选不满足原因。
    errors = []
    if definition.dtype not in contract.dtypes:
        errors.append('dtype must be ' + '/'.join(item.value for item in contract.dtypes))
    identity_unit = (generic_unit and definition.input_unit == definition.unit
                     and definition.scale == 1 and definition.offset == 0 and definition.direction_factor == 1)
    # 充电预设的状态角色只按值比较状态，单位与是否核实无关；DBC状态信号通常没有单位，不要求补写。
    state_role = contract.role == 'mode'
    if not state_role and (definition.unit != contract.unit or definition.unit_status != 'verified' and not identity_unit):
        errors.append(f'the target unit must be {contract.unit} with relation verified')
    if contract.sign_convention is not None and definition.sign_convention != contract.sign_convention:
        errors.append('sign_convention must be ' + contract.sign_convention)
    # 充电预设的电流角色接受两种方向约定，展开时按约定决定是否取反。
    if contract.role == 'current' and definition.sign_convention not in CHARGE_SIGNS:
        errors.append('sign_convention must be ' + ' or '.join(CHARGE_SIGNS))
    if contract.measurement_location is not None and definition.measurement_location != contract.measurement_location:
        errors.append('measurement_location must be ' + contract.measurement_location)
    # DBC默认有效期在运行启动时核实；声明阶段不为角色校验额外加载DBC。
    if (definition.valid_for_ns is not None and definition.valid_for_ns <= 0
            or definition.sample_policy != 'backward_hold' or definition.identity()[-1] != contract.forbidden_quality):
        errors.append('positive valid_for, backward_hold and the fixed basic quality policy are not all met')
    return tuple(errors)


def resolve_preset_roles(spec: PresetSpec, signals: tuple[SignalDefinition, ...]) -> tuple[RoleBinding, ...]:
    """显式优先解析本次实际角色，否则按语义契约（semantic_id与semantic_contract_version）寻找唯一合格候选。

    参数: spec为公开不可变预设；signals为当前计划SignalDefinition tuple。
    返回: RoleBinding tuple，保留原定义与explicit/semantic_unique路径。
    异常: PlanValidationError为类型、重复别名、未知角色、缺项、候选歧义或契约冲突。
    边界: 显式别名无需semantic_id，仍检查类型/单位/方向/位置/质量；不选第一个候选。
    """
    if not isinstance(spec, PresetSpec) or not isinstance(signals, tuple) or any(not isinstance(item, SignalDefinition) for item in signals):
        raise PlanValidationError('$.preset', 'Needs a PresetSpec and a tuple of SignalDefinition')
    parameters = _parameters(spec, signals)
    if spec.preset_type == 'threshold_excursion':
        # 任意物理量显式绑定；未填单位则继承该信号，不猜温度等领域名称。
        if 'signal' not in spec.role_bindings:
            raise PlanValidationError('$.preset.role_bindings.signal', 'threshold_excursion must bind the signal role')
        from .planning.preset_models import RoleContract
        contracts = (RoleContract('signal', (D.INT64, D.UINT64, D.FLOAT64), parameters['unit'], 'threshold.signal'),)
    else:
        contracts = {'charge_session': CHARGE_ROLES, 'fault_context': FAULT_ROLES,
                     'command_response': COMMAND_ROLES}[spec.preset_type]
    catalog = {item.name: item for item in signals}
    if len(catalog) != len(signals):
        raise PlanValidationError('$.signals', 'Duplicate signal alias')
    unknown = set(spec.role_bindings) - {item.role for item in contracts}
    if unknown:
        raise PlanValidationError('$.preset.role_bindings', 'Unknown role: ' + ', '.join(sorted(unknown)))
    result = []
    for contract in contracts:
        # voltage只在请求能量或明确提供该可选绑定时检查，不强迫无能量任务配置电压。
        if contract.role == 'voltage' and not parameters['compute_energy'] and contract.role not in spec.role_bindings:
            continue
        # 充电预设只有写了mode_value才需要状态信号（是否绑定已在参数检查中核对）。
        if spec.preset_type == 'charge_session' and contract.role == 'mode' and parameters['mode_value'] is None:
            continue
        # 用条件表达式代替的布尔角色不再解析（FIX-RIGID-01/D1）。
        if parameters.get(contract.role + '_condition') is not None:
            continue
        path = '$.preset.role_bindings.' + contract.role
        if contract.role in spec.role_bindings:
            alias = spec.role_bindings[contract.role]
            if alias not in catalog:
                raise PlanValidationError(path, f'Unknown alias: {alias}; available: {", ".join(catalog)}')
            definition = catalog[alias]
            errors = _mismatches(definition, contract, generic_unit=spec.preset_type == 'threshold_excursion')
            if errors:
                raise PlanValidationError(path, f'{alias} does not meet the contract: {"; ".join(errors)}')
            result.append(RoleBinding(contract, definition, 'explicit'))
        else:
            # 只取本模块公开候选标识/版本，所有合格候选统计完才决定。
            candidates = [item for item in signals if item.semantic_id == contract.semantic_id]
            valid = [item for item in candidates if item.semantic_contract_version == contract.version and not _mismatches(item, contract)]
            if len(valid) != 1:
                details = '; '.join(item.name + ': ' + ', '.join(_mismatches(item, contract) +
                           (() if item.semantic_contract_version == contract.version else ('semantic_contract_version must be ' + contract.version,))) for item in candidates)
                reason = 'More than one candidate: ' + ', '.join(item.name for item in valid) if valid else 'No candidate meets the contract'
                raise PlanValidationError(path, reason + f' ({contract.semantic_id} v{contract.version}); ' + details)
            result.append(RoleBinding(contract, valid[0], 'semantic_unique'))
    return tuple(result)


def _mode_literals(mode, values):
    """把充电预设的mode_value换成条件里直接比较的字面量（FIX-STATE-01）。

    参数: mode为状态信号定义；values为mode_value的tuple，每项是整数状态码或取值表文字。
    返回: 字面量tuple，按“满足其一”使用。枚举信号为文字；数值信号为数值，一段文字对应多个码时全部列出。
    异常: PlanValidationError为文字不在取值表中（含近似写法提示）、码不在枚举取值表中、对应的码全部按无效处理、
        枚举码与其他码共用文字，或整数码超出mode信号的整数类型与valid_range。
    """
    from .core.state_labels import match_code, match_text
    path = '$.preset.parameters.mode_value'
    result = []
    for value in values:
        try:
            if type(value) is str:
                found = match_text(mode, value)
            elif mode.dtype is D.ENUM:
                found = (match_code(mode, value),)
            else:
                # 数值信号直接按数值比较；整数码须能由信号类型表示，并在声明的valid_range内。
                bounds = {D.INT64: (INT64_MIN, INT64_MAX), D.UINT64: (0, 2**64-1)}.get(mode.dtype)
                if (bounds is not None and not bounds[0] <= value <= bounds[1]
                        or mode.valid_range is not None and not mode.valid_range[0] <= value <= mode.valid_range[1]):
                    raise ValueError(f'State code {value} is outside the integer type or valid_range of {mode.name}')
                found = (value,)
        except ValueError as error:
            raise PlanValidationError(path, str(error),
                hint='Text must match the value table exactly (case, spaces, full-width or half-width characters and punctuation all count); you can also write the integer state code') from error
        for item in found:
            if not any(type(item) is type(other) and item == other for other in result):
                result.append(item)
    return tuple(result)


def _charge_session(spec, roles, parameters):
    """展开充电预设（PRESET-CHARGE-02，PRESET-ONE-01起只有这一套）。

    参数: spec为预设；roles为角色到信号定义的映射（mode按需）；parameters为_charge_parameters的结果。
    返回: PlanFragment：按需的充电电流取反与功率派生、一条持续规则、逐段能量/电量计算，以及可选的总量汇总。
    异常: PlanValidationError为状态码与mode信号不符。
    条件按“状态码之一 且 充电电流比较门槛 且 (附加条件)”拼接，只用已校验别名、原生有限字面量与语法已检查的附加条件，
    交计划编译按普通表达式规则检查；充电电流为负的约定用派生“-current”统一成充电为正，再与门槛比较和积分。
    """
    current = roles['current']
    derived = []
    charging = current.name
    if current.sign_convention == 'negative_is_charge':
        charging = spec.id + '_charge_current'
        derived.append(DerivedDefinition(charging, '-' + current.name, 'A'))
    parts = []
    if parameters['mode_value'] is not None:
        mode = roles['mode']
        literals = _mode_literals(mode, parameters['mode_value'])
        parts.append('(' + ' or '.join(f'{mode.name} == {value!r}' for value in literals) + ')')
    if parameters['current_min'] is not None:
        parts.append(f"{charging} {parameters['current_comparison']} {parameters['current_min']!r}")
    if parameters['extra_condition'] is not None:
        parts.append('(' + parameters['extra_condition'] + ')')
    rule = PresetRule(spec.id + '_activity', 'condition_duration', ' and '.join(parts), parameters['minimum_duration'],
                      parameters['selection_origin'], duration_comparison=parameters['duration_comparison'])
    calculations = []
    if parameters['compute_energy']:
        derived.append(DerivedDefinition(spec.id + '_power', roles['voltage'].name + ' * ' + charging, 'W'))
        calculations.append(PresetCalculation(spec.id + '_energy', 'event:' + rule.id, spec.id + '_power',
                                              parameters['energy_unit'], parameters['minimum_coverage'], parameters['partial_policy']))
    if parameters['compute_charge']:
        calculations.append(PresetCalculation(spec.id + '_charge', 'event:' + rule.id, charging, 'Ah',
                                              parameters['minimum_coverage'], parameters['partial_policy']))
    totals = tuple(PresetAggregation(item.id + '_total', item.id) for item in calculations) if parameters['session_total'] else ()
    return PlanFragment(tuple(derived), (rule,), (), tuple(calculations), aggregations=totals)


def build_preset(spec: PresetSpec, signals: tuple[SignalDefinition, ...]) -> PlanFragment:
    """校验预设并展开公共声明，不执行I/O或数值分析。

    参数: spec为PresetSpec，保存id/preset_type/显式角色及参数；signals为当前类型化信号tuple。
    返回: PlanFragment，生成请求的功率/能量/Ah、报警、阈值迟滞/逐段时长或响应配对。
    异常: PlanValidationError为参数/角色契约、模式编码范围及生成ID与信号冲突。
    流程: 检查角色→生成简单别名DSL→构造类型化节点→拒绝当前可见ID冲突。
        用户其他节点/多个预设的冲突由AnalysisPlan合入时继续检查。
    """
    resolved = resolve_preset_roles(spec, signals)
    roles = {item.contract.role: item.definition for item in resolved}
    parameters = _parameters(spec, signals)
    if spec.preset_type == 'charge_session':
        fragment = _charge_session(spec, roles, parameters)
    elif spec.preset_type == 'fault_context':
        # alarm_condition作为普通rising_edge条件，由计划编译按普通规则检查名称与类型。
        alarm = parameters['alarm_condition'] or roles['alarm'].name
        rule = PresetRule(spec.id + '_alarm', 'rising_edge', alarm, emit_initial=parameters['emit_initial'])
        window = WindowSpec(spec.id + '_context', rule.id, 'point', parameters['pre'], parameters['post'])
        fragment = PlanFragment((), (rule,), (window,), ())
    elif spec.preset_type == 'threshold_excursion':
        # 普通迟滞规则负责全部状态，逐段时长复用原duration核；总计由同一次状态推进保存。
        alias = roles['signal'].name
        # 高于报警：>=进入、<=退出；低于报警（direction: below）：<=进入、>=退出。
        enter, leave = ('>=', '<=') if parameters['direction'] == 'above' else ('<=', '>=')
        rule = PresetRule(spec.id + '_activity', 'hysteresis', None,
            enter_condition=f'{alias} {enter} {parameters["enter_threshold"]!r}',
            exit_condition=f'{alias} {leave} {parameters["exit_threshold"]!r}',
            enter_delay_ns=parameters['enter_delay'], exit_delay_ns=parameters['exit_delay'])
        calculation = PresetCalculation(spec.id + '_duration', 'event:' + rule.id, None, 's',
                              operation='duration', condition='True')
        fragment = PlanFragment(rules=(rule,), calculations=(calculation,))
    else:
        # 布尔角色变为两条普通rising_edge规则，配对仍走公开SequencePlan，没有隐藏计算器。
        # request_condition、response_condition作为普通rising_edge条件。
        request = PresetRule(spec.id + '_request', 'rising_edge', parameters['request_condition'] or roles['request'].name,
                             emit_initial=parameters['emit_initial'])
        response = PresetRule(spec.id + '_response', 'rising_edge', parameters['response_condition'] or roles['response'].name,
                              emit_initial=parameters['emit_initial'])
        sequence = SequencePlan(spec.id + '_pair', request.id, response.id,
            parameters['min_delay'], parameters['max_delay'], parameters['max_pending'])
        fragment = PlanFragment(rules=(request, response), sequences=(sequence,))
    # 不自动改生成名称，当前signal碰撞在公共构建器立即拒绝。
    generated = [item.name for item in fragment.derived] + [item.id for item in fragment.rules] + [item.window_id for item in fragment.windows] + [item.id for item in fragment.calculations]
    generated.extend(item.sequence_id for item in fragment.sequences)
    generated.extend(item.id for item in fragment.aggregations)
    conflicts = set(generated) & {item.name for item in signals}
    if conflicts:
        raise PlanValidationError('$.preset.name', 'Generated IDs clash: ' + ', '.join(sorted(conflicts)))
    return fragment


def expand_presets(config, signals):
    """在独立配置副本中合入预设片段，保留用户节点并拒绝全部生成ID冲突。

    参数: config为dict，是调用方复制后的配置映射；本函数原地合入生成节点。
        signals为tuple[SignalDefinition, ...]，提供当前信号定义和预设角色匹配依据。
    返回: (PresetSpec tuple, 各预设RoleBinding tuple)，供计划保留原声明及角色追溯。
    异常: PlanValidationError为预设/用户结构或生成ID与用户/其他预设重名。
    副作用: 仅修改传入的局部derived/rules/windows/calculations/sequences；不修改raw_config快照或来源。
    """
    raw_derived = config.get('derived', {})
    if type(raw_derived) is not dict:
        raise PlanValidationError('$.derived', 'derived must map aliases to definitions')
    # 全部当前用户名称及节点ID都保留，生成项不得隐藏覆盖。
    occupied = {item.name for item in signals} | set(raw_derived)
    arrays = {}
    # aggregations只在用户写了或预设生成时才写回配置，避免给无关计划添加空键改变计划身份。
    for key in ('rules', 'windows', 'calculations', 'sequences', 'aggregations'):
        arrays[key] = array_at(config.get(key, []), '$.' + key)
        for index, row in enumerate(arrays[key]):
            if type(row) is dict and 'id' in row:
                raise PlanValidationError(f'$.{key}[{index}].id', 'The name field is now name; replace id', 'unknown_field')
            if type(row) is not dict or 'name' not in row:
                raise PlanValidationError(f'$.{key}[{index}]', 'The node must have a name')
            occupied.add(text_at(row['name'], f'$.{key}[{index}].name', identifier=True))
    specs, bindings, preset_ids = [], [], set()
    for index, raw in enumerate(array_at(config.get('presets', []), '$.presets')):
        path = f'$.presets[{index}]'
        try:
            spec = PresetSpec.from_dict(raw)
            if spec.id in preset_ids:
                raise PlanValidationError('$.preset.name', 'Duplicate preset id: ' + spec.id)
            fragment = build_preset(spec, signals)
            bound = resolve_preset_roles(spec, signals)
            # to_dict承诺可直接合入用户配置；内部展开再转换到同一解析器形式。
            from .planning.config_groups import normalize_configuration
            serialized = normalize_configuration({'sources': [], 'signals': [], **fragment.to_dict()})
            generated = set(serialized['derived']) | {item['name'] for key in arrays for item in serialized.get(key, ())}
            if generated & occupied:
                raise PlanValidationError('$.preset.name', 'Generated IDs clash: ' + ', '.join(sorted(generated & occupied)))
        except PlanValidationError as error:
            # 外层配置位置替换统一公共spec路径，不丢角色/参数诊断。
            raise PlanValidationError(error.path.replace('$.preset', path, 1), error.message, error.code, hint=error.hint) from error
        # 校验整个片段后再合入，失败不发布半个公开计划。
        raw_derived.update(serialized['derived'])
        for key in arrays:
            arrays[key].extend(serialized.get(key, ()))
        occupied.update(generated)
        preset_ids.add(spec.id)
        specs.append(spec)
        bindings.append(bound)
    config['derived'] = raw_derived
    if not arrays['aggregations'] and 'aggregations' not in config:
        del arrays['aggregations']
    config.update(arrays)
    return tuple(specs), tuple(bindings)
