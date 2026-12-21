"""把一个CAN来源编译成fast会话，共用Chronaxis的单位、类型与来源位置规则。

会话保存完整输入序列、合并方式及资源额度，工作进程接收其中一个文件的声明。
"""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from ..configuration import ConfigurationError, load_configuration
from ..configuration.diagnostics import locate_error
from ..configuration.imports import expand_document_imports
from ..legacy.binding import dbc_candidates
from ..planning.checks import PlanValidationError, configuration_error
from ..planning.dbc_defaults import load_dbc, scoped_dbc_cache
from ..planning.plan import AnalysisPlan
from ..sources.asc import ASCSpec
from ..sources.can_spec import LegacyCANSpec, can_field_from_key
from .compute import encode_program, _prepare_program_metric


class _FastFix(ValueError):
    """fast子集拒绝某个信号声明时，携带可直接照写的修法（AI-PROG-01/B3，2026-12-05 school liuyaoze）。

    参数: message为违反的约束；hint为针对该声明的具体修改说明。
    状态: hint只读文本；错误代码和拒绝条件仍由调用处原判定决定，不放宽fast子集。
    """

    def __init__(self, message: str, hint: str):
        """保存原因与修法。

        参数: message为违反的约束说明；hint为针对该声明、可直接照写的修改说明。
        返回: None。异常: 无。
        """
        super().__init__(message)
        # 修法随异常传给_compile_plan，替换通用提示；不改变错误代码或路径。
        self.hint = hint


def _unsupported(path: str, message: str, hint: str | None = None) -> PlanValidationError:
    """构造可由已有配置诊断和 CLI 消费的错误。

    参数: path为配置位置；message为原因；hint为具体修法，省略时用通用提示。
    返回: PlanValidationError，代码固定unsupported_fast。异常: 无。
    """
    # 没有专门修法的能力限制仍沿用原通用提示。
    return PlanValidationError(path, message, 'unsupported_fast', hint=hint or 'change the config, or use the general chronaxis run')


def _unit_fix(name: str, signal: str, definition: 'SignalDefinition') -> _FastFix:
    """说明fast为何不能核实信号单位，并给出可照写的配置。

    参数: name为分析别名；signal为DBC信号名；definition为已解析SignalDefinition。
    返回: _FastFix；原因含实际unit与输入单位。异常: 无（由调用者抛出）。
    """
    detail = f' (unit {definition.unit}, input unit {definition.input_unit})'
    # DBC没有单位时公共补全写unknown；这是最常见原因，修法需要同时写目标单位和输入单位。
    if 'unknown' in (definition.unit, definition.input_unit):
        return _FastFix(name + ': unit or conversion not verified' + detail,
                        f"the DBC gives signal {signal} no unit. fast only accepts signals with checked units: for a signal without a unit (such as a direction, mode or count) "
                        f"write unit: '1' and conversion: {{input_unit: '1'}} under {name} in signals; "
                        "for a physical unit write the real unit, and set conversion.input_unit to the unit of the decoded values")
    # 其余情况是单位文本不在登记表中，程序不能猜测其倍率。
    return _FastFix(name + ': unit or conversion not verified' + detail,
                    'the unit is not a registered unit, so fast cannot check the conversion; write it as in the manual\'s unit table, or use the general chronaxis run')


def _capabilities(raw):
    """仅检查显式请求，避免把通用计划的默认设置误判为用户要求。"""
    errors = []
    for key in ('derived', 'lookups', 'rules', 'windows', 'sequences', 'calculations', 'presets',
                'aggregations', 'transforms', 'intervals', 'preset_bindings'):
        if raw.get(key):
            errors.append(_unsupported('$.' + key, 'fast only runs per-frame number formulas'))
    for key in ('execution', 'diagnostics'):
        group = raw.get(key)
        if isinstance(group, dict):
            for field, value in group.items():
                if key == 'execution' and field in ('process_count', 'memory_budget_bytes', 'spool_quota_bytes'):
                    continue
                if key == 'diagnostics' and value is False:
                    continue
                errors.append(_unsupported(f'$.{key}.{field}', 'fast does not run this resource or diagnostics setting'))
    outputs = raw.get('outputs')
    if isinstance(outputs, dict):
        for key in ('signal_csv', 'can_frames'):
            if outputs.get(key) is not None:
                errors.append(_unsupported('$.outputs.' + key, 'fast only publishes calculation totals'))
        if outputs.get('contributions', 'none') != 'none':
            errors.append(_unsupported('$.outputs.contributions', 'fast does not write per-frame details'))
    sources = raw.get('sources')
    if isinstance(sources, list):
        if len(sources) != 1:
            errors.append(_unsupported('$.sources', 'a fast job needs one source'))
        for i, src in enumerate(sources):
            if not isinstance(src, dict):
                continue
            if 'legacy_profile' in src:
                errors.append(_unsupported(f'$.sources[{i}].legacy_profile', 'the reader setting conflicts with fast'))
            reader = src.get('reader')
            if isinstance(reader, dict):
                for key, value in reader.items():
                    if (key,value) not in (('input_check','auto'), ('decode_scope','requested'), ('decode_policy','strict')):
                        errors.append(_unsupported(f'$.sources[{i}].reader.{key}', 'fast only supports on-demand reading with strict length checks'))
    metrics = raw.get('message_calculations')
    if not metrics:
        errors.append(_unsupported('$.message_calculations', 'needs at least one per-message total'))
    elif isinstance(metrics, list):
        for i, item in enumerate(metrics):
            if isinstance(item, dict) and 'profile' in item:
                errors.append(_unsupported(f'$.message_calculations[{i}].profile', 'the decoder setting conflicts with fast'))
    return errors


def _source(plan):
    """展开同一来源的文件和时间解释，不打开日志。

    参数: 静态AnalysisPlan。返回: 可序列化会话声明。异常: 不支持来源或解码策略。
    """
    source, = plan.sources
    cfg = source.config
    if source.source_type not in ('can_blf', 'can_asc', 'asc_or_blf'):
        raise _unsupported('$.sources[0]', 'fast only reads ASC/BLF')
    if cfg.dbc_path is None:
        # 没有DBC的来源只用位段信号（BIT-SIGNAL-01）；高性能积分器有自己的解码入口，这一版不取位段。
        raise _unsupported('$.sources[0].dbc_by_channel',
                           'chronaxis fast needs a DBC: it does not read signals that take bits straight from the frame (field.bits); '
                           'run the same config with chronaxis run')
    if cfg.decode_policy != 'strict':
        raise _unsupported('$.sources[0].reader', 'fast needs strict frame lengths')
    inputs = []
    if isinstance(cfg, LegacyCANSpec):
        # BLF时区随读取规格传给工作进程，由读取器按文件头确定实际分析平移。
        inputs = [dict(path=str(path), offset_ns=cfg.offset_ns,
                       blf_options=dict(offset_ns=cfg.offset_ns, timezone_offset_minutes=cfg.timezone_offset_minutes))
                  for path in cfg.input_paths]
    else:
        for item in cfg.inputs:
            if isinstance(item, ASCSpec):
                inputs.append(dict(path=str(item.path), asc_options={k:v for k,v in asdict(item).items() if k != 'path'}))
            else:
                inputs.append(dict(path=str(item.path), offset_ns=item.offset_ns,
                                   blf_options={k:v for k,v in asdict(item).items() if k != 'path'}))
    if not inputs:
        raise _unsupported('$.sources[0].paths', 'fast needs at least one input file')
    domain = plan.dataset.domain
    return dict(**inputs[0], inputs=inputs, dbc=str(cfg.dbc_path), channel=cfg.channel + 1,
                domain_ns=[domain.start_ns, domain.end_ns] if domain else None,
                table_format=plan.outputs.tables, file_merge=cfg.file_merge,
                process_count=plan.execution.process_count,
                memory_budget_bytes=plan.execution.memory_budget_bytes,
                spool_quota_bytes=plan.execution.spool_quota_bytes)


def _flag(selector, fields, name):
    """合并同一公式中每个信号和选择器的身份限制；显式矛盾不可合并。"""
    flags = {getattr(v,name) for v in (selector,*fields)} - {None}
    if len(flags) > 1:
        raise ValueError('The ' + name + ' of formulas on the same frame conflict')
    return next(iter(flags), None)


def _metric(plan, item, database):
    """静态验证本次请求的信号及原单位，将已检查的表达式树编码为简单数值指令。"""
    required = set(item.expr.dependencies)
    if item.disjunction:
        required.add(item.disjunction.signal)
    signals, fields = {}, {}
    for name in sorted(required):
        definition = plan.bindings.resolve(name)
        if definition.dtype.value not in ('int64','uint64','float64'):
            raise ValueError(name + ' needs a numeric type')
        # 先取得DBC信号名，未核实单位的报错才能指出具体信号和写法；拒绝条件不变。
        field = can_field_from_key(definition.field)
        if definition.unit_status != 'verified':
            raise _unit_fix(name, field.signal, definition)
        fields[name] = field
        signals[name] = dict(signal=field.signal, dtype=definition.dtype.value,
                             scale=definition.scale, offset=definition.offset)
        if definition.input_dtype is not None:
            signals[name]['input_dtype'] = definition.input_dtype.value
        # 无效判定（FIX-INVALID-01/E2）：明示无效值、DBC取值表无效区间在额外换算前比较，valid_range在换算后比较；
        # 任一输入无效的帧不累计。只带数值项，字符串/布尔/非有限值不可能等于数值解码结果。
        numeric = [value for value in definition.invalid_values
                   if type(value) in (int, float) and value == value and value not in (float('inf'), float('-inf'))]
        if numeric:
            signals[name]['invalid_values'] = numeric
        if definition.invalid_ranges:
            signals[name]['invalid_ranges'] = [list(pair) for pair in definition.invalid_ranges]
        if definition.valid_range is not None:
            signals[name]['valid_range'] = list(definition.valid_range)
    selector = item.update_message
    extended = _flag(selector, fields.values(), 'is_extended')
    fd = _flag(selector, fields.values(), 'is_fd')
    # 高性能积分器有自己的解码入口，这一版不取位段信号（BIT-SIGNAL-01）；同一份配置可以用chronaxis run运行。
    from ..sources.bit_fields import is_bit_field
    if any(is_bit_field(v.signal) for v in fields.values()):
        raise ValueError('chronaxis fast does not read signals that take bits straight from the frame (field.bits); '
                         'run the same config with chronaxis run, or define these signals in a DBC')
    messages = dbc_candidates(database, selector.frame_id, [v.signal for v in fields.values()], extended, fd)
    if len(messages) != 1:
        raise ValueError('More than one DBC candidate; add the extended or FD flag')
    message, = messages
    if message.is_container or message.is_multiplexed():
        raise ValueError('fast does not support container or multiplex messages')
    for name, field in fields.items():
        unit = message.get_signal_by_name(field.signal).unit
        declared = plan.bindings.resolve(name).input_unit
        if unit and unit != declared:
            # 两个单位都列出，避免用户再去翻DBC；仍拒绝，不替用户选哪一个。
            raise _FastFix(f'{name}: the DBC unit {unit} differs from the declared input unit {declared}',
                           f'delete conversion.input_unit of {name} in signals to use the DBC unit, or change it to {unit}')
    direction = item.disjunction
    spec = dict(name=item.calculation_id,frame_id=selector.frame_id,is_extended=message.is_extended_frame,
                is_fd=fd,expr=item.expr.text,unit=item.unit,signals=signals,
                parameters={p.name:p.value for p in item.parameters},
                direction=dict(signal=fields[direction.signal].signal,bucket=direction.bucket) if direction else None,
                output_scale=1,program=encode_program(item.expr.root))
    if item.interval_parameter is not None:
        # 按实际帧间隔累计（FIX-RIGID-02/D1）：参数已按1秒编码，主进程乘以本帧到下一条目标帧的实际秒数；
        # 一帧最多计到所用信号中最短的有效期，超出部分是间隙，不计入。没有有效期时不设上限。
        # 与普通分析相同：没写valid_for/period的信号，有效期为本报文DBC周期的3倍；两者都没有时拒绝，
        # 不能不设上限地跨过任意长的间隙。
        from ..legacy.dbc_cycles import cycle_time_ns
        default = 3 * cycle_time_ns(message.cycle_time) if message.cycle_time else None
        holds = [plan.bindings.resolve(name).valid_for_ns for name in sorted(required)]
        missing = [name for name, value in zip(sorted(required), holds) if value is None and default is None]
        if missing:
            raise _FastFix(f'{item.interval_parameter} set to actual needs an expire time, but {", ".join(missing)} has no valid_for/period and the DBC frame has no period',
                           f'write valid_for for {", ".join(missing)} in signals (for example valid_for: 30ms), or use a fixed duration parameter')
        holds = [default if value is None else value for value in holds]
        spec['interval'] = dict(parameter=item.interval_parameter, max_hold_ns=min(holds))
    # 公共编译器已检查原式；只绑定已编码指令，避免第二套文本语法重新解释同一公式。
    _prepare_program_metric(spec)
    return spec, message


def _compile_plan(plan, with_database):
    """编译公共静态计划的单会话声明，保留全部分卷；仅加载本计划的DBC元数据。"""
    import cantools
    errors = []
    result = _source(plan)
    try:
        before = sha256(Path(result['dbc']).read_bytes()).hexdigest()
        database = load_dbc(result['dbc'])
        if sha256(Path(result['dbc']).read_bytes()).hexdigest() != before:
            raise ValueError('The DBC changed while compiling')
        result['_dbc_digest'] = before
    except (OSError, ValueError, cantools.database.errors.Error) as exc:
        raise PlanValidationError('$.sources[0].dbc_by_channel', str(exc)) from exc
    metrics = []
    bindings = {}
    for i, item in enumerate(plan.message_calculations):
        try:
            metric, message = _metric(plan,item,database)
            # 同一实际帧只解码一次。不同公式若各自选中不同定义，不能等到 worker 才拒绝。
            fd = metric['is_fd']
            for actual_fd in ((False, True) if fd is None else (fd,)):
                key = (metric['frame_id'], metric['is_extended'], actual_fd)
                decoder = None if actual_fd and not message.is_fd else message
                if bindings.setdefault(key,decoder) is not decoder:
                    raise ValueError(f'ID {key[0]:#x} matches several DBC definitions for one frame type')
            metrics.append(metric)
        except (TypeError, ValueError, OverflowError) as exc:
            # 有具体修法的拒绝带上自身提示；其他能力限制沿用通用提示。
            errors.append(_unsupported(f'$.message_calculations[{i}]', str(exc), getattr(exc, 'hint', None)))
    if errors:
        raise PlanValidationError.from_diagnostics(errors)
    result['metrics'] = metrics
    if with_database:
        result['_database'] = database
    return result


def compile_template_plan(plan, *, template_path=None, _with_database=False):
    """为 batch.template_jobs 展开的一个真实文件编译 fast 任务。

    只使用原模板中显式声明的选项判断能力冲突，不把通用缺省值解释为用户要求。
    模板绑定错误带模板路径及当前文件说明。此步骤不执行分析或打开原始日志。
    """
    from ..planning.checks import json_value
    raw = json_value(plan.raw_config)
    try:
        errors = _capabilities(raw)
        if errors:
            raise PlanValidationError.from_diagnostics(errors)
        return _compile_plan(plan, _with_database)
    except PlanValidationError as exc:
        if template_path is not None:
            source = raw['sources'][0]
            input_path = source.get('path', source.get('paths', ''))
            for diagnostic in exc.diagnostics:
                diagnostic.source = str(template_path)
                diagnostic.hint = f'template input {input_path}. ' + (diagnostic.hint or '')
                diagnostic.refresh_text()
            exc.source = str(template_path)
            exc.refresh_text()
        raise


@scoped_dbc_cache()
def compile_config(path, *, _with_database=False):
    """读取配置和导入定义，验证DBC与fast子集。默认返回可序列化会话声明。

    参数 path 是 JSON/YAML 文件路径；_with_database 仅给同进程立即执行时复用数据库。
    错误带配置路径。此入口只准备计算，不打开日志或创建输出目录。
    """
    target = Path(path).absolute()
    try:
        doc = expand_document_imports(load_configuration(target))
    except ConfigurationError as exc:
        raise configuration_error(exc) from exc
    try:
        if not isinstance(doc.data,dict):
            raise _unsupported('$', 'needs a single-job analysis config')
        errors = _capabilities(doc.data)
        if errors:
            raise PlanValidationError.from_diagnostics(errors)
        plan = AnalysisPlan.from_dict(doc.data,base_dir=target.parent)
        return _compile_plan(plan, _with_database)
    except PlanValidationError as exc:
        raise locate_error(exc,doc)
