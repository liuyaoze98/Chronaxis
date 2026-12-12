"""运行开始时决定连续分卷的实际衔接方式，并为ASC相对时间分卷补上逐文件偏移（FIX-RIGID-01/B）。

用户2026-12-10批准：`file_merge`新增`auto`并设为默认。validate/explain不读日志，`auto`在这里、在正式读取之前决定：
- 纯BLF：只读每个文件开头72字节的文件头，取开始、结束时刻（SYSTEMTIME，到毫秒）。前一文件结束晚于后一文件开始
  即交叠（判断时留1毫秒余量：文件头结束时刻截到毫秒，可能比最后一帧早不到1毫秒）。不交叠按文件顺序接续；交叠不超过
  1秒按时间归并（CANoe分卷的文件头开始时刻只到整秒，每卷开头常比上一卷结尾早0.1—0.3秒）；超过1秒报错，避免把
  顺序写错或不属于同一次记录的文件悄悄混在一起。文件头不可用时按文件顺序接续，由原读取链报告实际问题。
- 纯ASC：没有文件结束时刻，各文件时间可以比较（有日期或用户写了逐文件offset/start）时按时间归并，结果与无交叠时的
  文件顺序接续相同；有文件没有日期时按文件顺序接续。
- BLF与ASC混合：相对时间下两种格式的时间零点不同，保持按文件顺序接续。
ASC相对时间多文件（用户没有写逐文件offset/start时）读每个文件开头到第一条计时行，用与正式读取相同的日期参照规则：
各卷首条报文更贴近自己的日期时（各卷重新计时），按“本卷日期−首卷日期”补逐文件偏移，等于用户按报错建议手写offset；
更贴近首卷日期时（时间接着测量开始计），不补偏移，避免平移两次。该步骤不论file_merge取何值都执行。
只读文件开头，不做整文件扫描；读取失败时不补偏移、不改选择，由正式读取报告原错误。本模块不改RefProjects和旧读取链。
"""

from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
import struct
from decimal import Decimal

from .asc import ASCRead, ASCSpec, _calendar_ns
from .blf import BLFSpec

AUTO_OVERLAP_LIMIT_NS = 10**9  # 自动按时间归并的交叠上限：超过1秒多半是顺序写错或文件不属于同一次记录。
HEADER_MARGIN_NS = 10**6  # 文件头结束时刻只到毫秒，最后一帧可能晚它不到1毫秒。
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_HEAD_LINES = 1000  # ASC头部只有几行；超过仍没有计时行时不判断。
_HEAD_SKIP = ('internal events logged', 'no internal events logged', 'end triggerblock')


@dataclass(frozen=True)
class MergeDecision:
    """一个来源的实际衔接结果。

    file_merge为concatenate或time_order；inputs为（可能补了ASC逐文件偏移的）输入声明tuple；
    notes为写入运行清单的中文说明，没有可说明的事项时为空tuple。
    """

    file_merge: str  # 实际采用的衔接方式。
    inputs: tuple  # 与原输入一一对应；只有ASC相对时间对齐会改变offset_ns与file_offset_ns。
    notes: tuple[str, ...]  # 自动选择与对齐的说明。


def _systemtime_ns(fields):
    """把BLF文件头的SYSTEMTIME换成不带时区的当地时间纳秒。

    参数: fields为(年, 月, 星期, 日, 时, 分, 秒, 毫秒)八个整数。
    返回: int纳秒；年份为0或日期不存在时为None（读取库对无效文件头同样视为没有日期）。异常: 无。
    """
    year, month, _, day, hour, minute, second, millisecond = fields
    try:
        days = date(year, month, day).toordinal() - _EPOCH_ORDINAL
    except ValueError:
        return None
    if hour > 23 or minute > 59 or second > 59 or millisecond > 999:
        return None
    return ((((days * 24 + hour) * 60 + minute) * 60 + second) * 1000 + millisecond) * 10**6


def blf_header_span(path):
    """读BLF文件头的开始、结束时刻。

    参数: path为BLF路径。返回: (开始纳秒, 结束纳秒)，均为不带时区的当地时间；签名不符、读不到、
        日期无效或结束早于开始时为None。异常: 无；打开失败也返回None，由正式读取报告原错误。
    文件头布局（与python-can相同）：签名LOGG，偏移40处为开始、56处为结束的SYSTEMTIME（8个小端uint16）。
    """
    try:
        with Path(path).open('rb') as stream:
            head = stream.read(72)
    except OSError:
        return None
    if len(head) < 72 or head[:4] != b'LOGG':
        return None
    start = _systemtime_ns(struct.unpack_from('<8H', head, 40))
    stop = _systemtime_ns(struct.unpack_from('<8H', head, 56))
    if start is None or stop is None or stop < start:
        return None
    return start, stop


def _blf_shift(spec, start_ns):
    """BLF文件头时刻到分析时间的平移。参数: spec为BLFSpec；start_ns为文件头开始时刻。返回: int纳秒。异常: 无。
    与BLFRead一致：absolute时逐文件start替代文件头日期，relative时start不改变分析时间；两者都加offset_ns。
    时区平移对同一来源的全部文件相同，不影响先后比较，这里不计。"""
    if spec.start_ns is not None and spec.timezone_offset_minutes is not None:
        return spec.offset_ns + spec.start_ns - start_ns
    return spec.offset_ns


def asc_head(spec):
    """读ASC开头到第一条计时行，取正式读取所用的日期参照与该行时刻。

    参数: spec为ASCSpec。返回: (日期参照纳秒或None, 首个计时行时刻纳秒或None)；读不懂或读取失败为(None, None)。
    异常: 无；格式或打开错误留给正式读取报告。最多读_HEAD_LINES行，读到第一条计时行即停止。
    规则与ASCRead首个计时行相同：只有date行或触发块日期之一时直接采用；两者不同时按trigger_block_time，
    auto取首条事件更贴近块开始的一种（ASCRead._measurement_closer）。不占用资源账本，不改变正式读取。
    """
    header = pending = None
    try:
        with spec.path.open('r', encoding=spec.encoding, errors='replace') as stream:
            for number, raw in enumerate(stream):
                if number >= _HEAD_LINES:
                    return None, None
                line = raw.strip()
                lower = line.lower()
                if not line or line.startswith('//') or lower in _HEAD_SKIP or lower.startswith('base '):
                    continue
                if lower.startswith('date '):
                    header = _calendar_ns(line.split(None, 1)[1])[0]
                    continue
                if lower.startswith('begin triggerblock '):
                    pending = _calendar_ns(line.split(None, 2)[2])[0]
                    continue
                value = Decimal(line.split(None, 1)[0])
                if pending is None or header is None or header == pending:
                    reference = pending if pending is not None else header
                elif spec.trigger_block_time == 'measurement' or spec.trigger_block_time == 'auto' and ASCRead._measurement_closer(header, pending, value, value):
                    reference = header
                else:
                    reference = pending
                return reference, int(value.scaleb(9).to_integral_value())
    except (OSError, ValueError, ArithmeticError):
        return None, None
    return None, None


def _seconds(value_ns):
    """纳秒写成秒文字。参数: value_ns为整数纳秒。返回: 如0.152或392。异常: 无。"""
    text = f'{value_ns / 10**9:.3f}'.rstrip('0').rstrip('.')
    return text or '0'


def align_asc_inputs(inputs):
    """ASC相对时间多文件按首个文件日期对齐（各卷重新计时时补逐文件偏移）。

    参数: inputs为同一来源的输入声明tuple。返回: (新inputs, 说明tuple, 是否读到全部日期)。最后一项在不适用时为False，
        为True表示各卷时间都以日期为准、可以相互比较（不论是否补了偏移）。异常: 无。
    适用：全部为相对时间ASC、至少两个文件、没有任何逐文件offset或start。任一文件读不到日期或首条报文时不补偏移。
    判断：第k个文件日期Dk、首卷日期D0、首条报文按本卷日期计的时刻tk。“各卷重新计时”时报文真实时刻为Dk+tk，
    “接着测量开始计时”时为D0+tk；取首条报文更贴近本卷日期Dk的一种，相等时取后者（与原行为相同，不补偏移）。
    """
    if (len(inputs) < 2 or any(type(item) is not ASCSpec for item in inputs)
            or any(item.time_reference != 'relative' or item.start_ns is not None or item.file_offset_ns for item in inputs)):
        return inputs, (), False
    heads = [asc_head(item) for item in inputs]
    if any(anchor is None or first is None for anchor, first in heads):
        return inputs, (), False
    base = heads[0][0]
    result, shifted = [inputs[0]], []
    for item, (anchor, line) in zip(inputs[1:], heads[1:]):
        # line为本卷首个计时行按自己日期计的时刻（不含offset）。
        delta = anchor - base
        if delta and abs(line) < abs(line - delta):
            result.append(replace(item, offset_ns=item.offset_ns + delta, file_offset_ns=delta))
            shifted.append(f'{item.path.name}+{_seconds(delta)}秒')
        else:
            result.append(item)
    if not shifted:
        return inputs, (), True
    return tuple(result), ('ASC相对时间各卷从自己的日期重新计时，已按首个文件的日期接续：' + '、'.join(shifted),), True


def decide_file_merge(inputs, file_merge, *, time_order_allowed=True, blocked_reason=''):
    """为一个来源决定实际衔接方式（必要时先对齐ASC相对时间）。

    参数: inputs为ASCSpec/BLFSpec tuple；file_merge为声明值auto、concatenate或time_order；
        time_order_allowed为False时不能按时间归并（多来源、批量工作进程或decode_scope: all）；blocked_reason说明原因。
    返回: MergeDecision。显式concatenate/time_order保持不变，只可能补ASC对齐。
    异常: ValueError为auto发现BLF交叠超过1秒，或交叠需要按时间归并而当前计划不能使用。
    """
    inputs, notes, dated = align_asc_inputs(tuple(inputs))
    if file_merge != 'auto':
        return MergeDecision(file_merge, inputs, notes)
    if len(inputs) < 2:
        return MergeDecision('concatenate', inputs, notes)
    kinds = {type(item) for item in inputs}
    if kinds == {ASCSpec}:
        # 各卷都有日期（相对时间已按需补偏移）、日历时间或逐文件offset/start时，时间可以相互比较；
        # 按时间归并在没有交叠时与按顺序接续结果相同。
        comparable = dated or all(item.time_reference == 'epoch' or item.start_ns is not None or item.file_offset_ns
                                  for item in inputs[1:])
        if comparable and time_order_allowed:
            return MergeDecision('time_order', inputs, notes + ('file_merge: auto：ASC没有文件结束时刻，按时间归并（无交叠时与按文件顺序接续结果相同）',))
        reason = '有文件没有日期或逐文件offset' if not comparable else blocked_reason
        return MergeDecision('concatenate', inputs, notes + (f'file_merge: auto：{reason}，按文件顺序接续',))
    if kinds != {BLFSpec}:
        return MergeDecision('concatenate', inputs, notes + ('file_merge: auto：BLF与ASC混合，按文件顺序接续',))
    spans = []
    for item in inputs:
        span = blf_header_span(item.path)
        if span is None:
            return MergeDecision('concatenate', inputs, notes + (f'file_merge: auto：{item.path.name}的文件头没有有效起止时刻，按文件顺序接续',))
        shift = _blf_shift(item, span[0])
        spans.append((span[0] + shift, span[1] + shift))
    overlaps = [(inputs[k].path.name, spans[k - 1][1] - spans[k][0]) for k in range(1, len(spans))]
    crossing = [(name, value) for name, value in overlaps if value + HEADER_MARGIN_NS > 0]
    if not crossing:
        return MergeDecision('concatenate', inputs, notes + ('file_merge: auto：各文件时间不交叠，按文件顺序接续',))
    name, worst = max(crossing, key=lambda pair: pair[1])
    if worst > AUTO_OVERLAP_LIMIT_NS:
        raise ValueError(f'file_merge: auto发现{name}与上一文件时间交叠{_seconds(worst)}秒，超过自动按时间归并的上限1秒：'
                         '请核对paths的文件顺序与文件是否属于同一次记录；确属同一次记录时显式写file_merge: time_order')
    if not time_order_allowed:
        raise ValueError(f'file_merge: auto发现{len(crossing)}处文件交叠（最多{_seconds(max(worst, 0))}秒），需要按时间归并，'
                         f'但{blocked_reason}')
    return MergeDecision('time_order', inputs, notes + (
        f'file_merge: auto：{len(crossing)}处与上一文件交叠（最多{_seconds(max(worst, 0))}秒，BLF文件头开始时刻只到整秒时常见），按时间归并',))


def time_order_block(plan, config):
    """说明当前计划为什么不能按时间归并。参数: plan为分析计划；config为该来源声明。
    返回: 原因文字，可以归并时为空字符串。异常: 无。条件与静态校验process_execution_errors相同。"""
    from ..planning import process_execution
    if len(plan.sources) != 1:
        return '按时间归并当前只支持一个ASC/BLF来源'
    if process_execution.IN_BATCH_WORKER:
        return '独立批量任务内不能按时间归并'
    if getattr(config, 'decode_scope', 'requested') == 'all':
        return '按时间归并需要reader.decode_scope: requested'
    return ''


def resolve_plan_file_merge(plan):
    """在正式读取前决定计划中各ASC/BLF来源的实际衔接方式。

    参数: plan为AnalysisPlan。返回: 同一plan（无需改变时）或只替换了来源声明的新计划；计划身份不变。
    异常: ValueError同decide_file_merge。副作用: 读BLF文件头与多文件相对时间ASC的开头，不读其余内容。
    """
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.text_can_spec import CANTextSpec
    sources, changed = [], False
    for source in plan.sources:
        config = source.config
        if isinstance(config, CANTextSpec) and source.source_type in ('can_asc', 'asc_or_blf'):
            inputs = config.inputs
        elif isinstance(config, LegacyCANSpec):
            # 旧profile的BLF来源整体只有一个offset与时区，文件头先后关系不受平移影响。
            inputs = tuple(BLFSpec(path) for path in config.input_paths)
        else:
            sources.append(source)
            continue
        reason = time_order_block(plan, config)
        decision = decide_file_merge(inputs, config.file_merge, time_order_allowed=not reason, blocked_reason=reason)
        updates = dict(file_merge=decision.file_merge, file_merge_notes=decision.notes)
        if isinstance(config, CANTextSpec):
            updates['inputs'] = decision.inputs
        if all(getattr(config, key) == value for key, value in updates.items()):
            sources.append(source)
            continue
        sources.append(replace(source, config=replace(config, **updates)))
        changed = True
    return replace(plan, sources=tuple(sources)) if changed else plan


def resolve_fast_file_merge(spec):
    """fast会话的同一步骤：决定实际衔接方式，并为ASC相对时间分卷补逐文件偏移。

    参数: spec为fast编译声明dict（inputs为每文件dict，ASC带asc_options，BLF带blf_options）。
    返回: (新spec, 说明tuple)；单文件或没有inputs时原样返回。异常: ValueError同decide_file_merge。
    fast在一个会话内归并，不受普通分析的单来源、批量工作进程限制。首个文件的声明不变，顶层复制的首文件字段无需更新。
    """
    inputs = spec.get('inputs')
    if not inputs:
        return spec, ()
    specs = tuple(ASCSpec(Path(item['path']), **item['asc_options']) if 'asc_options' in item
                  else BLFSpec(Path(item['path']), **item.get('blf_options', {})) for item in inputs)
    decision = decide_file_merge(specs, spec.get('file_merge', 'concatenate'))
    changed = []
    for item, new in zip(inputs, decision.inputs):
        if 'asc_options' in item:
            item = dict(item, asc_options={key: value for key, value in asdict(new).items() if key != 'path'})
        changed.append(item)
    return dict(spec, inputs=changed, file_merge=decision.file_merge), decision.notes
