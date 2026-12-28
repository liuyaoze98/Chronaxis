"""把三格式共用的已解码更新交给实时完整同刻组消费者，不写历史文件。

只归一化当前声明需要的字段；同刻组跨读取批/连续文件保持，看到下一个相关
时间后才交付上一组，EOF显式finish交付末组。每条待交付样本预付有限预算，
大同刻组超预算明确失败。跨来源调用方必须先按实际时间合并；本组件不重排
原文件、不解码DBC、不查询完整性证明，不把单个来源EOF当整个会话EOF。

按块入口consume_columns（PERF-COL-01）：读取器把一批报文按列交来时，同一种报文的字段
匹配只做一次，归一化按列进行，然后仍然逐条按时间归组、交付同样的DecodedTimeGroup。
匹配规则、缺字段处理、时间检查、报错文字和交付顺序与逐条入口consume相同。
按列整理入口column_updates（PERF-COL-01阶段B）：做同样的匹配与时间检查，但不生成样本和时间组，
只交出每个信号在哪些行更新及其原值列，由会话级按列驱动（column_session）继续处理。
同一个实例只使用其中一种入口。
"""

import numpy as np

from ..core.models import SourceRef
from ..legacy.updates import LegacyDecodedUpdate
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from ..sources.can_spec import can_field_from_key
from ..sources.bit_fields import is_bit_field
from ..sources.packing import pack_message_values
from .groups import DecodedTimeGroup
from .can_columns import _typed
from .history import _metadata_bytes
from .record_sample import _record_from_validated_fields
from .calculation_values import _scalar_from_validated_column
from ..core.numeric import ScalarValue, normalize_reference
from ..core.scalar import _scalar_from_validated_fields
from ..core.types import QualityFlag as Q,SignalDType as D


def _reference_scalar(definition: 'SignalDefinition', original: 'int | float | bool | str | None') -> ScalarValue:
    """按参考核归一化一条报文中的一个数值或BOOL字段，直接得到标量。

    参数:
        definition (SignalDefinition): 本字段的声明；调用方已排除ENUM和要求原码的声明。
        original (int | float | bool | str | None): 本条报文解码出的原值，缺字段为None。
    返回:
        ScalarValue: 有效时取值、类型与pack_message_values加_scalar_from_validated_column的
        往返结果相同；无效时不保留原值，只带无效原因，与该往返中数值数组不存原值一致。
    异常:
        TypeError: 原值不是原生标量，沿用normalize_reference的检查。
    """
    normalized = normalize_reference(definition, original)
    # 有效值已是目标类型的原生int、float或bool，数组存取不会改变它，可直接使用。
    if normalized.valid:
        return _scalar_from_validated_fields(normalized.value, definition.dtype)
    # 无效值的原值只用于诊断，数组往返本来就丢弃它；这里同样只留原因。
    return _scalar_from_validated_fields(None, definition.dtype, False, normalized.quality)


def _merged_update(entry: tuple, positions: 'np.ndarray', column: object) -> tuple:
    """把同一个信号在另一种报文布局里的更新并进已有的一项（column_updates用）。

    参数: entry为已有的(定义, 来源引用, 取值方式, 行位置数组, 原值列)；positions为另一种布局里该信号更新所在的
        保留行下标（升序int64数组）；column为与positions等长的原值列（float64数组、int64数组、list），或None表示全部缺值。
    返回: 同样形状的一项：行位置为两部分合并后升序，原值列按相同顺序排列。
    异常: 无。一行报文只属于一种布局，所以两部分的行位置不会重复。
    原值逐个保留，不改类型：先各自还原成Python值的list再合并，最后由列块同一个_typed决定能否收成数组。
    """
    definition, ref, mode, first_positions, first_column = entry
    joined = np.concatenate((first_positions, positions))
    order = np.argsort(joined, kind='stable')
    values = []
    for part, count in ((first_column, len(first_positions)), (column, len(positions))):
        values.extend([None] * count if part is None else part.tolist() if hasattr(part, 'dtype') else part)
    return definition, ref, mode, joined[order], _typed([values[index] for index in order.tolist()])


class _FrameIdentity:
    """列块中一种报文的帧身份，供报文投影按原规则匹配字段；属性名与原始帧对象相同。"""

    __slots__ = ('channel', 'arbitration_id', 'is_extended_id', 'is_fd', 'is_remote_frame', 'is_error_frame')

    def __init__(self, identity):
        """保存六项帧身份。参数: identity为(通道, ID, 扩展帧, FD, 远程帧, 错误帧)。返回: None。异常: 无。"""
        (self.channel, self.arbitration_id, self.is_extended_id, self.is_fd,
         self.is_remote_frame, self.is_error_frame) = identity


class RawSignalGroups:
    """保存当前同刻的必要更新；组交付后立即释放，消费方另行承担最新值状态。"""

    def __init__(self, budget, definitions, session_id, consumer, *, backend='numpy',clock_only=(), counted: 'tuple | None' = None):
        """建立所需帧/信号索引和固定来源引用，不打开原始文件。

        参数: budget共享账本；definitions仅本次所需信号tuple；session_id会话；
            consumer同步借用完整DecodedTimeGroup；backend选择原归一化内核。
            clock_only只使用对应报文的更新时间，共用无效占位而不逐帧归一化无关值。
            counted (tuple | None): 计入分析预算的定义，None为全部（见RecordSourceCursor._counted）。
        返回: owner。异常: 配置、预算或取消；构造恢复句柄raw_groups_cleanup_owner。
        """
        if not isinstance(budget, ResourceBudget) or type(definitions) is not tuple or not callable(consumer):
            raise TypeError('Live raw signal groups need a budget, a definition tuple and a consumer')
        if backend not in ('reference', 'numpy'):
            raise ValueError('Wrong live raw signal group backend')
        self._budget, self._backend, self._session = budget, backend, session_id
        self._held_cost = self._fixed_cost = self._group_cost = self._work_cost = 0
        self._closed = self._closing = self._failed = self._finished = False
        self._consumer = self._fields = self._samples = None
        # 按列驱动要导出信号CSV时置真：column_updates另给出各信号每次更新在所属报文里的次序（update_ranks）。
        self.want_ranks = False
        self.update_ranks = {}
        self._time = None
        self._clock_values=None
        self._clock_candidates={}
        self._automatic_names=set()
        # 按块入口的布局匹配结果；只与当前读取使用的投影对应，投影更换时清空。
        self._layout_plans={}
        self._layout_projection=None
        try:
            _reserve_owned_ram(self, 65536 + 32 * _metadata_bytes((definitions if counted is None else counted, session_id)), '_fixed_cost')
            if len({item.name for item in definitions}) != len(definitions):
                raise ValueError('Live raw signal groups cannot declare a name twice')
            self._fields = {}
            if not set(clock_only)<={item.name for item in definitions}:
                raise ValueError('A clock-only field must belong to the group definition')
            self._clock_values={item.name:ScalarValue(None,item.dtype,False,Q.MISSING,
                tuple(dict.fromkeys(label for _,label in item.choices)) if item.dtype is D.ENUM else ())
                for item in definitions if item.name in clock_only}
            for definition in definitions:
                field = can_field_from_key(definition.field)
                # 自动类型需辨别“不是本帧字段”；显式类型的低层缺键仍表示缺值。
                # 位段信号（BIT-SIGNAL-01）同样按“更新里有没有它”判断：only_if不符或帧太短的帧不带它，不能记成缺值。
                if field.is_extended is None or field.is_fd is None or is_bit_field(field.signal):
                    self._automatic_names.add(definition.name)
                key = (definition.source, field.channel, field.frame_id, field.is_extended, field.is_fd)
                ref = SourceRef(session_id, definition.source, definition.field)
                self._fields.setdefault(key, []).append((definition, field.signal, ref))
            self._fields = {key: tuple(items) for key, items in self._fields.items()}
            self._samples, self._consumer = [], consumer
        except BaseException as exc:
            _cleanup_owner(self, exc, 'raw_groups_cleanup_owner', 'live raw signal groups')
            raise
        finally:
            definitions = definition = field = ref = consumer = None

    def _require_open(self):
        """拒绝失败/关闭后的输入。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('The live raw signal groups failed or are closed')

    def configure_metadata(self, facts):
        """借用同次DBC候选识别纯时钟字段，不解码或读取额外记录。

        参数: facts为已加载字段事实。返回: None。异常: 定位结构错误。
        副作用: 仅保存当前纯时钟字段的有限候选，费用包含在定义固定预算中。
        """
        self._require_open()
        from ..legacy.records import field_from_dict
        # 同物理字段可能有多个时钟别名，按别名共享候选，不把后一别名覆盖掉。
        by_field={field_from_dict(dict(fact['locator'])).key: fact['dbc_frames']
                  for fact in facts if 'dbc_frames' in fact}
        self._clock_candidates={definition.name: by_field[definition.field]
            for items in self._fields.values() for definition, _, _ in items
            if definition.name in self._clock_values and definition.field in by_field}

    def consume(self, update):
        """接收一条已投影更新，仅所需帧参与时间检查与同刻归组。

        参数: update为LegacyDecodedUpdate；缺失的匹配字段仍生成无效更新覆盖旧值。
        返回: None。异常: 身份/时间回退、预算、归一化或消费者错误；失败后禁止finish。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('The live raw signal groups have finished')
        column = sample = value = fields = None
        primary = None
        try:
            if not isinstance(update, LegacyDecodedUpdate) or update.source_ref.session_id != self._session:
                raise ValueError('The update does not belong to the current session')
            # 每种选择器只有一个键；最多查询四种明确/省略类型组合，不扫描全部信号。
            prefix = (update.source, update.channel, update.frame_id)
            fields = tuple(item for extended in (update.is_extended, None) for fd in (update.is_fd, None)
                           for item in self._fields.get((*prefix, extended, fd), ()))
            # 投影会为属于本帧但解码失败的字段保留None；未出现的键才是另一帧的字段。
            # 纯时钟不要求解码值，使用初始化时已有的DBC候选判定所属帧。
            fields = tuple(item for item in fields if
                (item[0].name not in self._clock_values and
                    (item[0].name not in self._automatic_names or item[1] in update.values))
                or (item[0].name in self._clock_values and
                    (item[0].name not in self._clock_candidates or any(
                        extended == update.is_extended and (fd == update.is_fd or fd and not update.is_fd)
                        for extended, fd in self._clock_candidates[item[0].name]))))
            if not fields or update.is_remote or update.is_error:
                return
            if update.time_ns is None:
                raise ValueError('The driver expression needs the actual time of the related frames')
            if self._time is not None and update.time_ns < self._time:
                raise ValueError('Related frames go backwards; several sources must first be merged by actual time')
            if self._time is not None and update.time_ns > self._time:
                self._flush()
            self._time = update.time_ns
            _reserve_owned_ram(self, 16384 + 4096 * len(fields), '_work_cost')
            for definition, name, ref in fields:
                # 本条缺字段同样归一化为无效；不保原值副本或逐条原帧定位。
                _reserve_owned_ram(self, 8192, '_group_cost')
                if definition.name in self._clock_values:
                    value=self._clock_values[definition.name]
                    array_value=False if definition.dtype is D.BOOL else 0. if definition.dtype is D.FLOAT64 else 0
                elif self._backend == 'reference' and definition.dtype is not D.ENUM and not definition.capture_code:
                    # 参考后端的单条值直接归一化成标量，不再建一元素数组再取回；
                    # 取值、有效性和原因与数组往返逐位相同，见_reference_scalar。
                    value = _reference_scalar(definition, update.values.get(name))
                    array_value = None
                else:
                    column = pack_message_values(definition, (update.values.get(name),), self._backend)
                    value = _scalar_from_validated_column(column, 0)
                    array_value=column.values[0].item() if definition.dtype is D.ENUM else None
                # 两条归一化路径都刚完成数值检查；时间/序号来自已校验更新。
                sample = _record_from_validated_fields(definition.name, update.time_ns, update.sequence,
                    value, definition.unit, ref, array_value if definition.dtype is D.ENUM else None)
                self._samples.append(sample)
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            column = sample = value = update = fields = None
            try:
                _release_owned_ram(self, self._work_cost, '_work_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up live raw signal group memory failed: ' + type(cleanup).__name__)

    def _layout_plan(self, projection, identity, keys, values, sequence, time_ns):
        """确定一种报文布局要生成哪些样本，结果与逐条入口对该报文的处理相同。

        参数: projection为本次读取的报文投影；identity为帧身份六元组；keys为该布局的字段键元组；
            values、sequence、time_ns为该布局首条报文的解码值字典、序号和时间，只用于构造一条更新以执行
            与逐条入口相同的身份校验。
        返回: None表示这种报文不产生样本；否则为tuple，每项是(定义, 来源引用, 值列位置或None, 取值方式)。
            值列位置为None表示本帧没有该字段，按缺值处理；取值方式为'clock'、'reference'或'column'。
        异常: 投影的歧义报错、更新模型的身份校验错误和会话不符错误，文字与逐条入口相同。
        """
        frame = _FrameIdentity(identity)
        # 与逐条交付相同：投影不认识的帧不构造更新。
        if not projection.accepts_frame(frame):
            return None
        update = projection.build(frame, sequence, values, time_ns, canonical_keys=True)
        if update.source_ref.session_id != self._session:
            raise ValueError('The update does not belong to the current session')
        # 每个信号名对应的字段键与投影挑选值时相同：同名字段后者覆盖前者。
        signal_keys = {}
        for field in projection.fields_for(frame):
            if field in projection._value_fields:
                signal_keys[field.signal] = projection._canonical_key(field)
        prefix = (update.source, update.channel, update.frame_id)
        fields = tuple(item for extended in (update.is_extended, None) for fd in (update.is_fd, None)
                       for item in self._fields.get((*prefix, extended, fd), ()))
        # 与consume相同的两条筛选：自动类型须确属本帧；纯时钟按DBC候选判断所属帧。
        fields = tuple(item for item in fields if
            (item[0].name not in self._clock_values and
                (item[0].name not in self._automatic_names or item[1] in update.values))
            or (item[0].name in self._clock_values and
                (item[0].name not in self._clock_candidates or any(
                    extended == update.is_extended and (fd == update.is_fd or fd and not update.is_fd)
                    for extended, fd in self._clock_candidates[item[0].name]))))
        if not fields or update.is_remote or update.is_error:
            return None
        positions = {key: index for index, key in enumerate(keys)}
        plan = []
        for definition, name, ref in fields:
            if definition.name in self._clock_values:
                plan.append((definition, ref, None, 'clock'))
                continue
            # 投影没有挑出该信号，或本帧解码值里没有这个键，都按缺值（None）处理。
            position = positions.get(signal_keys.get(name)) if name in signal_keys else None
            direct = self._backend == 'reference' and definition.dtype is not D.ENUM and not definition.capture_code
            plan.append((definition, ref, position, 'reference' if direct else 'column'))
        return tuple(plan)

    def consume_columns(self, chunk, projection):
        """接收一批按列存放的报文，逐条按时间归组并交付，结果与逐条调用consume相同。

        参数: chunk为CANColumnChunk（行按交付顺序）；projection为本次读取的报文投影。
        返回: None。
        异常: 身份、时间缺失（'驱动表达式需要相关报文的实际时间'）、时间回退、预算、归一化或消费者错误；
            失败后禁止finish。
        做法：同一种报文的字段匹配只在首次出现时做一次；每个字段在本批内的值整列归一化成标量；
        随后按行生成样本，时间变化时交付上一组。归一化是逐值独立的，所以整列与逐条的取值、有效性
        和原因相同。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('The live raw signal groups have finished')
        if projection is not self._layout_projection:
            self._layout_plans = {}
            self._layout_projection = projection
        primary = None
        scalars = codes = plans = column = None
        try:
            count = len(chunk)
            slots, ordinals = chunk.row_index()
            times, sequences = chunk.times.tolist(), chunk.sequences.tolist()
            missing = None if chunk.missing is None else chunk.missing.tolist()
            # 本批的临时空间：每行一份定位，另加各字段的标量列，按每个值4096字节预约一次。
            _reserve_owned_ram(self, 16384 + 64 * count + 4096 * sum(
                len(columns) * len(rows) for rows, columns in zip(chunk.rows, chunk.columns)), '_work_cost')
            plans = [False] * len(chunk.layouts)
            scalars = [None] * len(chunk.layouts)
            codes = [None] * len(chunk.layouts)
            for row in range(count):
                slot = slots[row]
                plan = plans[slot]
                time_ns = None if missing is not None and missing[row] else times[row]
                if plan is False:
                    # 这种报文在本批第一次出现：取出或建立它的匹配结果，再把各字段整列归一化。
                    identity, keys = chunk.layouts[slot]
                    cache_key = (identity, keys)
                    if cache_key in self._layout_plans:
                        plan = self._layout_plans[cache_key]
                    else:
                        ordinal = ordinals[row]
                        first = {key: (column[ordinal].item() if hasattr(column, 'dtype') else column[ordinal])
                                 for key, column in zip(keys, chunk.columns[slot])}
                        plan = self._layout_plans[cache_key] = self._layout_plan(
                            projection, identity, keys, first, sequences[row], time_ns)
                    plans[slot] = plan
                    if plan is not None:
                        scalars[slot], codes[slot] = self._layout_scalars(plan, chunk.columns[slot], len(chunk.rows[slot]))
                if plan is None:
                    continue
                if time_ns is None:
                    raise ValueError('The driver expression needs the actual time of the related frames')
                if self._time is not None and time_ns < self._time:
                    raise ValueError('Related frames go backwards; several sources must first be merged by actual time')
                if self._time is not None and time_ns > self._time:
                    self._flush()
                self._time = time_ns
                # 待交付样本的费用与逐条入口相同：每个样本8192字节，交付后整组退还。
                _reserve_owned_ram(self, 8192 * len(plan), '_group_cost')
                ordinal, sequence = ordinals[row], sequences[row]
                values, enum_codes = scalars[slot], codes[slot]
                for index, (definition, ref, _, _) in enumerate(plan):
                    self._samples.append(_record_from_validated_fields(definition.name, time_ns, sequence,
                        values[index][ordinal], definition.unit, ref,
                        None if enum_codes[index] is None else enum_codes[index][ordinal]))
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            scalars = codes = plans = column = chunk = None
            try:
                _release_owned_ram(self, self._work_cost, '_work_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up live raw signal group memory failed: ' + type(cleanup).__name__)

    def column_updates(self, chunk, projection):
        """把一批按列存放的报文整理成“每个信号在哪些行更新、原值是什么”，不生成样本和时间组。

        供会话级按列驱动使用（PERF-COL-01阶段B）。报文匹配、时间缺失和时间回退的检查及报错文字
        与consume_columns相同，检查顺序也相同：按行号从小到大，先看该行所属报文能否匹配，再看时间。

        参数: chunk为CANColumnChunk（行按交付顺序）；projection为本次读取的报文投影。
        返回: (times, sequences, updates)。times、sequences为产生样本的那些行的时间与序号（int64数组，
            顺序不变，下称“保留行”）；updates为list，每项是(定义, 来源引用, 取值方式, 行位置数组, 原值列)：
            行位置是该信号更新所在的保留行下标（升序int64数组）；原值列与行位置等长，是float64数组、
            int64数组或list，本帧没有该字段时为None（全部按缺值处理）；取值方式为'clock'或'reference'等，
            含义同_layout_plan。
        异常: 与consume_columns相同的身份、时间缺失、时间回退、预算错误；失败后禁止继续使用。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('The live raw signal groups have finished')
        if projection is not self._layout_projection:
            self._layout_plans = {}
            self._layout_projection = projection
        primary = None
        try:
            count = len(chunk)
            _reserve_owned_ram(self, 16384 + 64 * count, '_work_cost')
            # 各种报文按首次出现的行号依次匹配；匹配报错时记下行号，只有更早的行还要检查时间。
            order = sorted((int(rows[0]), slot) for slot, rows in enumerate(chunk.rows) if len(rows))
            plans, failure, limit = {}, None, count
            for first_row, slot in order:
                identity, keys = chunk.layouts[slot]
                cache_key = (identity, keys)
                if cache_key not in self._layout_plans:
                    first = {key: (column[0].item() if hasattr(column, 'dtype') else column[0])
                             for key, column in zip(keys, chunk.columns[slot])}
                    time_ns = (None if chunk.missing is not None and chunk.missing[first_row]
                               else int(chunk.times[first_row]))
                    try:
                        self._layout_plans[cache_key] = self._layout_plan(
                            projection, identity, keys, first, int(chunk.sequences[first_row]), time_ns)
                    except BaseException as error:
                        failure, limit = error, first_row
                        break
                if self._layout_plans[cache_key] is not None:
                    plans[slot] = self._layout_plans[cache_key]
            # 保留行：能匹配出样本的报文所占的行，按原顺序。
            kept = (np.sort(np.concatenate([chunk.rows[slot] for slot in plans])) if plans
                    else np.zeros(0, dtype=np.intp))
            if limit < count:
                kept = kept[kept < limit]
            times = chunk.times[kept]
            if len(kept):
                # 先找第一条没有时间的保留行；它之前的行还要检查时间是否回退。
                absent = None
                if chunk.missing is not None:
                    hits = np.flatnonzero(chunk.missing[kept])
                    absent = int(hits[0]) if len(hits) else None
                checked = times if absent is None else times[:absent]
                if len(checked):
                    previous = np.empty(len(checked), dtype=np.int64)
                    previous[1:] = checked[:-1]
                    previous[0] = checked[0] if self._time is None else self._time
                    if (checked < previous).any():
                        raise ValueError('Related frames go backwards; several sources must first be merged by actual time')
                if absent is not None:
                    raise ValueError('The driver expression needs the actual time of the related frames')
            if failure is not None:
                raise failure
            if len(kept):
                self._time = int(times[-1])
            updates = []
            entry_of = {}
            ranks = {}
            for slot, plan in plans.items():
                positions = np.searchsorted(kept, chunk.rows[slot]).astype(np.int64)
                if self.want_ranks:
                    # 一条报文生成的各个样本的先后就是它在安排里的次序；导出信号CSV按这个先后写行。
                    for index, item in enumerate(plan):
                        ranks.setdefault(item[0].name, []).append((positions, index))
                for definition, ref, position, mode in plan:
                    column = None if position is None else chunk.columns[slot][position]
                    at = entry_of.get(definition.name)
                    if at is None:
                        entry_of[definition.name] = len(updates)
                        updates.append((definition, ref, mode, positions, column))
                    else:
                        # 同一个信号出现在本批的两种报文布局里：位段信号（BIT-SIGNAL-01）的only_if与帧长
                        # 使同一报文ID的帧带的字段不同。下游每个信号只认一项，所以并成一项、行位置升序。
                        updates[at] = _merged_update(updates[at], positions, column)
            if self.want_ranks:
                found = {}
                for name, items in ranks.items():
                    joined = np.concatenate([np.full(len(part), index, dtype=np.int64) for part, index in items])
                    if len(items) > 1:
                        # 同一个信号出现在两种布局里：按行位置升序排，与_merged_update合并更新时相同。
                        joined = joined[np.argsort(np.concatenate([part for part, _ in items]), kind='stable')]
                    found[name] = joined
                self.update_ranks = found
            return times, chunk.sequences[kept], updates
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            chunk = plans = updates = failure = None
            try:
                _release_owned_ram(self, self._work_cost, '_work_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up live raw signal group memory failed: ' + type(cleanup).__name__)

    def _layout_scalars(self, plan, columns, count):
        """把一种报文在本批内的各字段值整列归一化成标量。

        参数: plan为_layout_plan的结果；columns为该布局的值列元组；count为该布局在本批的行数。
        返回: (标量列list, 枚举码列list)，与plan逐项对应；每个标量列长度为count。
            非ENUM字段的枚举码列为None。
        异常: 归一化的类型、数值或内存错误原样传播。
        纯时钟字段共用初始化时建立的无效占位；参考后端逐值调用参考归一化；其余走数组归一化。
        """
        values, enum_codes = [], []
        for definition, _, position, mode in plan:
            if mode == 'clock':
                values.append([self._clock_values[definition.name]] * count)
                # 与逐条入口相同：纯时钟的ENUM样本带占位码0，其他类型不带码。
                enum_codes.append([0] * count if definition.dtype is D.ENUM else None)
                continue
            if position is None:
                originals = [None] * count
            else:
                column = columns[position]
                originals = column.tolist() if hasattr(column, 'dtype') else column
            if mode == 'reference':
                values.append([_reference_scalar(definition, original) for original in originals])
                enum_codes.append(None)
                continue
            packed = pack_message_values(definition, tuple(originals), self._backend)
            values.append([_scalar_from_validated_column(packed, index) for index in range(count)])
            enum_codes.append(packed.values.tolist() if definition.dtype is D.ENUM else None)
        return values, enum_codes

    def _flush(self):
        """同步借出完整组后释放本组，不保输出副本。参数: 无。返回: None。异常: 消费/清理错误。"""
        if not self._samples:
            return
        group = None
        try:
            group = DecodedTimeGroup(self._time, tuple(self._samples))
            self._consumer(group)
        finally:
            group = None
        self._samples.clear()
        _release_owned_ram(self, self._group_cost, '_group_cost')

    def finish(self):
        """所有输入EOF并成功关闭后交付末组，不创建末尾周期。参数: 无。返回: None。异常: 消费/清理错误。"""
        self._require_open()
        if self._finished:
            return
        try:
            self._flush()
            self._finished = True
        except BaseException:
            self._failed = True
            raise

    def close(self):
        """仅退自有费用，不替调用方完成剩余组。参数: 无。返回: None。异常: 释放失败可重试。"""
        if self._closed:
            return
        self._closing = True
        self._samples = self._fields = self._consumer = self._clock_values = None
        self._layout_plans={}
        self._layout_projection=None
        self._clock_candidates={}
        self._automatic_names.clear()
        _release_owned_ram(self, self._work_cost, '_work_cost')
        _release_owned_ram(self, self._group_cost, '_group_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
