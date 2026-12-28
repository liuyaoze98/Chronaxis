"""运行开始时定下连续分卷的实际接法（file_merge），并为ASC相对时间分卷补上逐文件偏移。

2026-12-15 | [school] liuyaoze（VOLUME-JOIN-01）：用户定file_merge的取值为strict_validation、merge_by_time、move_to_follow，
删去auto，不写时默认merge_by_time。原auto（FIX-RIGID-01/B，2026-12-10）的“按文件头判断交叠”保留为merge_by_time的内部优化。
取值在配置读入时换成读取声明里的内部值（见FILE_MERGE_SPEC_VALUES），在这里、正式读取之前换成执行用的接法：
- strict_validation（内部concatenate）：按给出的先后一个接一个读，时间不改，后一个文件开头比前一个结尾早就报错。
- merge_by_time（内部time_order；没写时内部为unset）：所有文件的报文按时间先后排，时间不改。显式写的与原time_order
  完全相同。没写时：纯BLF只读每个文件开头72字节的文件头判断交叠，都不交叠时结果与按先后接续完全相同，执行时改走按先后
  接续（更省内存，与原auto相同）。两种都只多写警告：交叠超过1秒（纯BLF按文件头，纯ASC读开头与结尾取首末帧，读不了就不
  判断）、显式写了而有ASC文件没有日期或BLF与ASC混用。没写file_merge而做不到按时间排时报错，提示写strict_validation或
  move_to_follow：一个分析里多个来源、批量任务、decode_scope: all（用户确认）。没写而时间不能相互比较时（有ASC文件没有
  日期、BLF与ASC混用）与原auto相同按给出的先后读，并写英文说明（手册写明这两种不写file_merge也能读）。
- move_to_follow：后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒（sources.file_follow），之后按先后接续。
  平移后各文件不再交叠，按时间排与按先后接续顺序完全相同：纯BLF且能按时间排时执行用time_order（只处理目标报文，十个
  真实文件43秒；通用读取器按先后接续要为每一帧建完整记录，235秒），其余执行用concatenate。输入已平移，用户的选择另记在
  来源声明的file_merge_choice里（显示用）。
ASC相对时间多文件（用户没有写逐文件offset/start时）读每个文件开头到第一条计时行，用与正式读取相同的日期参照规则：
各卷首条报文更贴近自己的日期时（各卷重新计时），按“本卷日期−首卷日期”补逐文件偏移，等于用户按报错建议手写offset；
更贴近首卷日期时（时间接着测量开始计），不补偏移，避免平移两次。该步骤不论file_merge取何值都执行。
只读文件开头（move_to_follow与ASC交叠检查另读文件结尾），不做整文件扫描；读取失败时由正式读取报告原错误。
新写的说明、警告与报错用英文（用户2026-12-15要求）；ASC对齐说明在EN-OUTPUT-01中改为英文。本模块不改RefProjects和旧读取链。
"""

from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
import struct
from decimal import Decimal

from .asc import ASCRead, ASCSpec, _calendar_ns
from .blf import BLFSpec
from .mdf_spec import MDFSpec

FILE_MERGE_CHOICES = ('strict_validation', 'merge_by_time', 'move_to_follow')  # 用户在配置与命令行里可写的取值。
# 读取声明里的取值：unset为没写（运行开始时按merge_by_time处理，做不到时报错），其余三个与用户取值一一对应。
FILE_MERGE_SPEC_VALUES = ('unset', 'concatenate', 'time_order', 'move_to_follow')
_SPEC_VALUE = {'strict_validation': 'concatenate', 'merge_by_time': 'time_order', 'move_to_follow': 'move_to_follow'}
_CHOICE = {'unset': 'merge_by_time', 'concatenate': 'strict_validation', 'time_order': 'merge_by_time',
           'move_to_follow': 'move_to_follow'}
_RENAMED = {'concatenate': 'strict_validation', 'time_order': 'merge_by_time'}  # 旧取值到新取值，报错时提示。
OVERLAP_WARNING_NS = 10**9  # merge_by_time下相邻文件交叠超过1秒时写警告：多半是顺序写错或文件不属于同一次记录。
HEADER_MARGIN_NS = 10**6  # 文件头结束时刻只到毫秒，最后一帧可能晚它不到1毫秒。
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_HEAD_LINES = 1000  # ASC头部只有几行；超过仍没有计时行时不判断。
_HEAD_SKIP = ('internal events logged', 'no internal events logged', 'end triggerblock')


@dataclass(frozen=True)
class MergeDecision:
    """一个来源的实际衔接结果。

    file_merge为执行用的接法：concatenate或time_order（move_to_follow的输入已平移，执行用concatenate）；
    inputs为（可能补了ASC逐文件偏移、或按move_to_follow平移过的）输入声明tuple；
    notes为写入运行清单、转换记录与终端说明的说明和警告（警告以“Warning:”开头），没有时为空tuple；
    choice为用户看到的取值（strict_validation、merge_by_time或move_to_follow；没写时为merge_by_time）。
    """

    file_merge: str  # 执行用的接法。
    inputs: tuple  # 与原输入一一对应；ASC相对时间对齐与move_to_follow会改变offset_ns、file_offset_ns或start_ns。
    notes: tuple[str, ...]  # 对齐、平移的说明与警告。
    choice: str  # 显示给用户的取值。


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
            shifted.append(f'{item.path.name}+{_seconds(delta)} s')
        else:
            result.append(item)
    if not shifted:
        return inputs, (), True
    return tuple(result), ('ASC relative time restarts at each volume\'s own date; the volumes were joined by the date of the first file: ' + ', '.join(shifted),), True


def spec_file_merge(choice: str) -> str:
    """把用户写的取值换成读取声明里的内部值。

    参数: choice (str): 配置或命令行里写的file_merge。
    返回: str：concatenate、time_order或move_to_follow。
    异常: ValueError为取值不认识（旧取值另提示新名字，英文）。
    """
    if choice in _SPEC_VALUE:
        return _SPEC_VALUE[choice]
    if choice in _RENAMED:
        raise ValueError(f"file_merge: '{choice}' was renamed to '{_RENAMED[choice]}'")
    if choice == 'auto':
        raise ValueError("file_merge: 'auto' was removed. Leave file_merge out to sort by time (merge_by_time), "
                         'or write strict_validation or move_to_follow')
    raise ValueError('file_merge must be strict_validation, merge_by_time or move_to_follow')


def file_merge_choice(config: object) -> str:
    """给出一个来源显示给用户的file_merge取值。

    参数: config (object): 来源声明（CANTextSpec、LegacyCANSpec等，可能没有file_merge）。
    返回: str：运行开始后为实际选择；之前按读取声明里的值换算，没有file_merge的来源为strict_validation。异常: 无。
    """
    chosen = getattr(config, 'file_merge_choice', '')
    return chosen or _CHOICE.get(getattr(config, 'file_merge', 'concatenate'), 'strict_validation')


def unset_message(reason: str) -> str:
    """没写file_merge、又不能按时间排时的报错文字（静态检查与运行开始共用）。

    参数: reason (str): 英文原因。返回: str。异常: 无。
    """
    return (f'file_merge is not set, so the files would be sorted by time (merge_by_time), but {reason}. '
            'Write file_merge: strict_validation (read the files in the given order) '
            'or file_merge: move_to_follow (move each file to follow the one before)')


def _unset_error(reason: str) -> ValueError:
    """没写file_merge、又不能按时间排时的报错。参数: reason (str): 英文原因。返回: ValueError。异常: 无。"""
    return ValueError(unset_message(reason))


def overlap_warning(name: str, overlap_ns: int) -> str:
    """相邻文件交叠超过1秒时的警告文字。

    参数:
        name (str): 后一个文件名。
        overlap_ns (int): 交叠的纳秒数。
    返回: 英文警告。异常: 无。
    """
    return (f'Warning: {name} overlaps the previous file by {_seconds(overlap_ns)} s. '
            'Check the file order and that the files are from the same recording.')


def _overlap_warnings(inputs: tuple, spans: list, pairs: 'list | None' = None) -> tuple:
    """相邻文件交叠超过1秒时的警告。

    参数: inputs (tuple): 输入声明；spans (list): 与inputs一一对应的(开始, 结束)分析时间，未知时为None；
        pairs (list | None): 给了列表时（报文文件转换，CHANNEL-MERGE-01）不写警告，改为记下('overlap', 前一个序号, 后一个序号, 交叠纳秒)，
        由转换结束后按两个文件的通道决定写说明还是警告。
    返回: 警告tuple（给了pairs时为空）。异常: 无。
    """
    warnings = []
    for k in range(1, len(inputs)):
        if spans[k - 1] is None or spans[k] is None:
            continue
        overlap = spans[k - 1][1] - spans[k][0]
        if overlap > OVERLAP_WARNING_NS:
            if pairs is not None:
                pairs.append(('overlap', k - 1, k, overlap))
            else:
                warnings.append(overlap_warning(inputs[k].path.name, overlap))
    return tuple(warnings)


def _asc_spans(inputs: tuple) -> list:
    """读各ASC文件首末帧的分析时间（只读开头与结尾，整批读不认的写法不读）。

    参数: inputs (tuple): ASCSpec tuple。返回: 与inputs一一对应的(开始, 结束)或None。异常: 无；读取错误留给正式读取。
    """
    from .file_follow import file_edges
    spans = []
    for item in inputs:
        try:
            edges = file_edges(item, full_read=False)
        except Exception:  # noqa: BLE001 - 只用于警告；正式读取会报出同样的错误
            edges = None
        spans.append(None if edges is None or edges.first_ns is None else (edges.first_ns, edges.last_ns))
    return spans


def _mdf_spans(inputs: tuple) -> 'tuple | None':
    """纯MF4时看各文件有没有日期、首末帧的分析时间。

    参数: inputs (tuple): 输入声明。返回: (是否都有日期, 与inputs一一对应的(开始, 结束)列表)，不是纯MF4时为None；几种记录混写、要读完才知道的
        文件是None，没有帧的文件也是None。异常: 无；读取错误留给正式读取。
    """
    if {type(item) for item in inputs} != {MDFSpec}:
        return None
    from .file_follow import file_edges
    from ..results.budget import ResourceBudget
    from .mdf_blocks import MDF4File
    dated, spans = True, []
    for item in inputs:
        try:
            with MDF4File(item.path, ResourceBudget()) as opened:
                dated &= bool(opened.start_ns or item.start_ns is not None or item.file_offset_ns)
            edges = file_edges(item, full_read=False)
        except Exception:  # noqa: BLE001 - 只用来定接法；正式读取会报出同样的错误
            edges = None
        spans.append(None if edges is None or edges.first_ns is None else (edges.first_ns, edges.last_ns))
    return dated, spans


def _unfinished_notes(inputs: tuple) -> tuple:
    """没有正常结束的MF4文件各写一条说明，不管结果有没有受影响。参数: inputs (tuple): 输入声明。返回: 英文说明tuple。异常: 无；打不开的留给正式读取报错。"""
    if not any(type(item) is MDFSpec for item in inputs):
        # 没有MF4文件时不加载它的读取模块。
        return ()
    from ..results.budget import ResourceBudget
    from .mdf_blocks import MDF4File
    notes = []
    for item in inputs:
        if type(item) is MDFSpec:
            try:
                with MDF4File(item.path, ResourceBudget()) as opened:
                    unfinished = opened.unfinished
            except Exception:  # noqa: BLE001 - 同上，正式读取会报出同样的错误
                continue
            if unfinished:
                notes.append(f'{item.path.name}: the recording was not closed properly (power loss, or still recording); '
                             'it is read up to its last complete record')
    return tuple(notes)


def _merge_warnings(inputs: tuple, dated: bool, spans: 'list | None', pairs: 'list | None' = None) -> tuple:
    """按时间排时值得核对的情况（照样执行，只写警告）。

    参数: inputs (tuple): 输入声明；dated (bool): ASC、MF4各文件日期是否都读到；
        spans (list | None): 纯BLF时各文件头的、纯MF4时首末帧的(开始, 结束)分析时间，其他情况为None；
        pairs (list | None): 见_overlap_warnings（给了时交叠不写警告，记进这个列表）。
    返回: 英文警告tuple。异常: 无；读不了的文件不判断，由正式读取报错。
    情况: 相邻文件交叠超过1秒；有ASC、MF4文件没有日期（各文件时间未必从同一时刻算起）；几种格式混在一起（相对时间零点可能不同）。
    """
    kinds = {type(item) for item in inputs}
    if kinds == {BLFSpec}:
        return () if spans is None else _overlap_warnings(inputs, spans, pairs)
    if kinds == {ASCSpec}:
        comparable = dated or all(item.time_reference == 'epoch' or item.start_ns is not None or item.file_offset_ns
                                  for item in inputs[1:])
        undated = () if comparable else (
            'Warning: some ASC files have no date, so sorting by time assumes their times count from the same start. '
            'Check the result.',)
        return undated + _overlap_warnings(inputs, _asc_spans(inputs), pairs)
    if kinds == {MDFSpec}:
        undated = () if dated else (
            'Warning: some MF4 files have no date, so sorting by time assumes their times count from the same start. '
            'Check the result.',)
        return undated + (() if spans is None else _overlap_warnings(inputs, spans, pairs))
    return (f'Warning: the files mix {_mixed_names(kinds)}, so sorting by time assumes their times are comparable. Check the result.',)


def _mixed_names(kinds: set) -> str:
    """混放的几种格式的名字，用在说明里。参数: kinds (set): 读取声明的类型。返回: 如'BLF and ASC'。异常: 无。"""
    names = [name for kind, name in ((BLFSpec, 'BLF'), (ASCSpec, 'ASC'), (MDFSpec, 'MF4')) if kind in kinds]
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def _blf_spans(inputs: tuple) -> 'list | None':
    """纯BLF时读各文件头的起止时刻并换成分析时间。参数: inputs (tuple): 输入声明。
    返回: [(开始, 结束)]；不是纯BLF或有文件头读不到时为None。异常: 无。"""
    if {type(item) for item in inputs} != {BLFSpec}:
        return None
    spans = []
    for item in inputs:
        span = blf_header_span(item.path)
        if span is None:
            return None
        shift = _blf_shift(item, span[0])
        spans.append((span[0] + shift, span[1] + shift))
    return spans


def decide_file_merge(inputs, file_merge, *, time_order_allowed=True, blocked_reason='', pairs=None):
    """为一个来源定下执行用的接法（必要时先对齐ASC相对时间）。

    参数: inputs (tuple): ASCSpec/BLFSpec/MDFSpec；file_merge (str): 读取声明里的值unset、concatenate、time_order或move_to_follow；
        time_order_allowed (bool): 为False时不能按时间排（多来源、批量任务或decode_scope: all）；
        blocked_reason (str): 不能按时间排的英文原因；
        pairs (list | None): 报文文件转换给的空列表（CHANNEL-MERGE-01）：相邻文件交叠超过1秒时不写警告，记下('overlap', 前, 后, 交叠纳秒)；
            move_to_follow把文件往后挪了超过1秒时照常写警告，另记下('moved', 前, 后, 平移纳秒)。转换结束后按两个文件的通道补说明。
    返回: MergeDecision。
    异常: ValueError为没写file_merge而不能按时间排，或显式merge_by_time而不能按时间排（英文）。
    副作用: 读BLF文件头、ASC开头、MF4的文件头与首末帧；move_to_follow与ASC交叠检查另读文件结尾。
    规则: 显式merge_by_time与原time_order完全相同（单个文件也走按时间排的读取），只多写警告；没写时单个文件按先后读，
        纯BLF文件头、纯MF4首末帧都不交叠时执行改走按先后接续（结果相同），时间不能相互比较时按先后读并说明，其余按时间排；
        做不到按时间排时报错。
    """
    inputs, notes, dated = align_asc_inputs(tuple(inputs))
    notes += _unfinished_notes(inputs)
    choice, spans = _CHOICE[file_merge], None
    if file_merge == 'concatenate':
        return MergeDecision('concatenate', inputs, notes, choice)
    if file_merge == 'move_to_follow':
        if len(inputs) < 2:
            return MergeDecision('concatenate', inputs, notes, choice)
        from .file_follow import move_to_follow
        moved = move_to_follow(inputs)
        if pairs is not None:
            from .file_follow import ONE_SECOND_NS
            pairs.extend(('moved', k - 1, k, shift) for k, shift in enumerate(moved.shifts) if k and shift > ONE_SECOND_NS)
        # 平移后各文件首尾不再交叠（相隔1微秒），按给出的先后接续读取。
        return MergeDecision('concatenate', moved.inputs, notes + moved.notes + moved.warnings, choice)
    if file_merge == 'time_order':
        if len(inputs) < 2:
            return MergeDecision('time_order', inputs, notes, choice)
        if not time_order_allowed:
            raise ValueError(f'file_merge: merge_by_time cannot be used here: {blocked_reason}')
        measured = _mdf_spans(inputs)
        dated, spans = (dated, _blf_spans(inputs)) if measured is None else measured
        return MergeDecision('time_order', inputs, notes + _merge_warnings(inputs, dated, spans, pairs), choice)
    # 没写file_merge（unset）。
    if len(inputs) < 2:
        return MergeDecision('concatenate', inputs, notes, choice)
    if not time_order_allowed:
        raise _unset_error(blocked_reason)
    # 时间不能相互比较时按时间排没有意义：与原auto相同按给出的先后读（时间回退照样报错），并写说明（VOLUME-JOIN-01）。
    # 用户手册写明混合格式、没有日期的ASC分卷不写file_merge也能读，这里不改成报错。
    kinds, measured = {type(item) for item in inputs}, _mdf_spans(inputs)
    dated, spans = (dated, None) if measured is None else measured
    reason = ('some ASC files have no date' if kinds == {ASCSpec} and not (
        dated or all(item.time_reference == 'epoch' or item.start_ns is not None or item.file_offset_ns for item in inputs[1:]))
        else 'some MF4 files have no date' if kinds == {MDFSpec} and not dated
        else f'the files mix {_mixed_names(kinds)}' if len(kinds) > 1 else '')
    if reason:
        return MergeDecision('concatenate', inputs, notes + (
            f'file_merge is not set and {reason}, so their times cannot be compared: the files are read in the given '
            'order (strict_validation). Write file_merge to choose another way.',), 'strict_validation')
    margin = 0
    if measured is None:
        # BLF只看文件头，时刻精确到毫秒，留出余量；MF4看的是首末帧本身。
        spans, margin = _blf_spans(inputs), HEADER_MARGIN_NS
    warnings = _merge_warnings(inputs, dated, spans, pairs)
    if spans is not None and None not in spans:
        crossing = [k for k in range(1, len(spans)) if spans[k - 1][1] - spans[k][0] + margin > 0]
        # 都不交叠时按时间排与按先后接续结果完全相同，执行时改走按先后接续；显示给用户的仍是merge_by_time。
        if not crossing:
            return MergeDecision('concatenate', inputs, notes + warnings, choice)
    return MergeDecision('time_order', inputs, notes + warnings, choice)


def time_order_block(plan, config):
    """说明当前计划为什么不能按时间排。参数: plan为分析计划；config为该来源声明。
    返回: 英文原因，可以按时间排时为空字符串。异常: 无。条件与静态校验process_execution_errors相同。"""
    from ..planning import process_execution
    if len(plan.sources) != 1:
        return 'sorting by time works only with one ASC/BLF/MF4 source in the analysis'
    if process_execution.IN_BATCH_WORKER:
        return 'sorting by time cannot be used inside a batch task'
    if getattr(config, 'decode_scope', 'requested') == 'all':
        return 'sorting by time needs reader.decode_scope: requested'
    return ''


def resolve_plan_file_merge(plan, pairs=None):
    """在正式读取前定下计划中各ASC/BLF/MF4来源的执行接法。

    参数: plan为AnalysisPlan；pairs为None，或报文文件转换给的空列表（只有一个来源，见decide_file_merge）。返回: 同一plan（无需改变时）或只替换了来源声明的新计划；计划身份不变。
    异常: ValueError同decide_file_merge，另有旧profile的BLF来源不能用move_to_follow。
    副作用: 读BLF文件头与多文件相对时间ASC的开头；move_to_follow与ASC交叠检查另读文件结尾。
    """
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.text_can_spec import CANTextSpec
    sources, changed = [], False
    for source in plan.sources:
        config = source.config
        if isinstance(config, CANTextSpec) and source.source_type in ('can_asc', 'asc_or_blf', 'can_mdf'):
            inputs = config.inputs
        elif isinstance(config, LegacyCANSpec):
            # 旧profile的BLF来源整体只有一个offset与时区，文件头先后关系不受平移影响；不能逐文件平移。
            if config.file_merge == 'move_to_follow' and len(config.input_paths) > 1:
                raise ValueError('file_merge: move_to_follow needs source_type asc_or_blf (leave source_type out and it is chosen for you)')
            inputs = tuple(BLFSpec(path) for path in config.input_paths)
        else:
            sources.append(source)
            continue
        reason = time_order_block(plan, config)
        decision = decide_file_merge(inputs, config.file_merge, time_order_allowed=not reason, blocked_reason=reason, pairs=pairs)
        updates = dict(file_merge=decision.file_merge, file_merge_notes=decision.notes, file_merge_choice=decision.choice)
        if isinstance(config, CANTextSpec):
            updates['inputs'] = decision.inputs
        if all(getattr(config, key) == value for key, value in updates.items()):
            sources.append(source)
            continue
        sources.append(replace(source, config=replace(config, **updates)))
        changed = True
    return replace(plan, sources=tuple(sources)) if changed else plan


def resolve_fast_file_merge(spec):
    """fast会话的同一步骤：定下执行接法，为ASC相对时间分卷补逐文件偏移，按move_to_follow平移输入。

    参数: spec为fast编译声明dict（inputs为每文件dict，ASC带asc_options，BLF带blf_options）。
    返回: (新spec, 说明tuple)；没有inputs时原样返回。异常: ValueError同decide_file_merge。
    fast在一个会话内归并，不受普通分析的单来源、批量工作进程限制。顶层复制的首文件字段随首个文件更新（move_to_follow不动首个文件）。
    """
    inputs = spec.get('inputs')
    if not inputs:
        return spec, ()
    specs = tuple(ASCSpec(Path(item['path']), **item['asc_options']) if 'asc_options' in item
                  else BLFSpec(Path(item['path']), **item.get('blf_options', {})) for item in inputs)
    decision = decide_file_merge(specs, spec.get('file_merge', 'concatenate'))
    changed = []
    for item, old, new in zip(inputs, specs, decision.inputs):
        options = {key: value for key, value in asdict(new).items() if key != 'path'}
        if 'asc_options' in item:
            item = dict(item, asc_options=options)
        elif new != old:
            # 只改被move_to_follow平移过的BLF：声明的大小计入fast的内存估算，没变的项保持原样。
            item = dict(item, blf_options=options, offset_ns=new.offset_ns)
        changed.append(item)
    return dict(spec, inputs=changed, file_merge=decision.file_merge), decision.notes
