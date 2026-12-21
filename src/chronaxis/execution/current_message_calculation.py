"""用三格式共用的消息计算一项逐报文累计，不建立消息历史或原帧副本。

输入是CAN读取进程投影后的有限LegacyDecodedUpdate批，公式使用本条值，不保持上一条。
复用既有归一化、参考/NumPy表达式、正负分桶及原序求和；period已经在公式
中时不再乘dt。结果是累计快照；来源是否完整读完由拥有读取器的调用方确认。
此组件由当前记录执行器调用，不创建旧绑定证明或额外核验扫描。
"""

from ..core import expression_reference, expression_numpy
from ..core.expression import validate_expression
from ..core.models import Interval
from ..core.numeric import to_float_reference
from ..core.numeric_numpy import to_float_numpy
from ..core.types import QualityFlag as Q
from ..core.where_updates import contains_where, numpy_active, reference_active
from ..core.enum_codes import code_dependencies
from dataclasses import replace
from ..legacy.sum import LegacySumAccumulator, LegacySumContribution, LegacySkipReason
from ..legacy.updates import LegacyDecodedUpdate
from ..planning.message_calculations import require_message_calculation
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from ..sources.can_spec import can_field_from_key
from ..sources.packing import pack_message_values
from .calculation_values import scalar_from_column, direction_bucket_state, direction_skip_reason
from .history import _metadata_bytes
from ..core.lookup import pack_requested_lookups


class CurrentMessageCalculation:
    """持有一项公式与固定累计状态；输入批及明细回调都只在consume期间借用。"""

    def __init__(self, calculation, sources, bindings, session_id, budget, *, backend='numpy',
                 batch_rows=64, domain=None, contribution_consumer=None):
        """先核有限声明，再预约公式和累计状态，不读输入或DBC。

        参数: calculation/sources/bindings为同一计划声明；session_id为会话；budget为
            共享预算；backend为独立数值核；batch_rows为批上限；domain为可选
            实际时间筛选；contribution_consumer仅显式请求明细时接收(贡献,本次质量)。
        返回: 新累计组件。异常: 声明/预算/取消错误；失败构造携带可重试清理句柄。
        """
        require_message_calculation(calculation, sources, bindings)
        if not isinstance(budget, ResourceBudget) or backend not in ('reference', 'numpy'):
            raise TypeError('Per-message calculation needs a shared budget and an explicit backend')
        if type(batch_rows) is not int or not 1 <= batch_rows <= 4096:
            raise ValueError('The per-message calculation batch limit must be from 1 to 4096')
        if domain is not None and not isinstance(domain, Interval):
            raise TypeError('The frame time filter must be an Interval or None')
        if contribution_consumer is not None and not callable(contribution_consumer):
            raise TypeError('The contribution consumer must be callable or None')
        self._budget = budget
        self._held_cost = self._fixed_cost = self._batch_cost = 0
        self._accumulator = self._compiled = self._fields = self._match_fields = None
        self._closed = self._failed = self._closing = False
        self._calculation, self._domain = calculation, domain
        self._session, self._backend, self._batch_rows = session_id, backend, batch_rows
        self._consumer = contribution_consumer
        self._quality = Q.NONE
        try:
            # 配置仅保存一次；批内列空间另按当前实际条数预约，不保逐条原文或证明。
            _reserve_owned_ram(self, 65536 + 32 * _metadata_bytes(calculation), '_fixed_cost')
            self._compiled = validate_expression(calculation.expr.text, calculation.expr.bindings, unit=calculation.unit)
            self._has_where = contains_where(self._compiled.root)
            if (self._compiled.normalized_ast != calculation.expr.normalized_ast
                    or repr(self._compiled.root) != repr(calculation.expr.root)):
                raise ValueError('The frame formula differs from the checked declaration')
            if backend == 'numpy':
                self._compiled = pack_requested_lookups(self._compiled)
            self._fields = tuple((name, bindings.resolve(name), can_field_from_key(bindings.resolve(name).field))
                                 for name in self._compiled.dependencies)
            requested_codes = code_dependencies(self._compiled.root)
            if requested_codes:
                self._fields = tuple((name, replace(item, capture_code=True) if name in requested_codes else item, field)
                                     for name, item, field in self._fields)
            # 树只在初始化数一次；运行批次不为计费重新遍历或编码公式。
            pending, node_count = [self._compiled.root], 0
            while pending:
                node = pending.pop()
                node_count += 1
                pending.extend(node.args)
            self._row_cost = 2048 + 2048 * len(self._fields) + 512 * node_count
            self._direction = (None if calculation.disjunction is None else
                               can_field_from_key(bindings.resolve(calculation.disjunction.signal).field))
            # 固定类型约束只整理一次，不在每帧构造新的依赖列表。
            self._match_fields = tuple(field for _, _, field in self._fields)
            if self._direction is not None:
                self._match_fields += (self._direction,)
            self._actual_identity = None
            # 按列入口用：各种布局是否属于本项的判断，按读取用的投影缓存。
            self._layout_projection, self._layout_plans = None, {}
            import numpy
            self._np = numpy
            # 单条累计需要的固定工作区在读输入前预留；多条批仅申请超出部分。
            self._accumulator = LegacySumAccumulator(budget, session_id, calculation.source,
                legacy_policy=calculation.message_policy, backend=backend, max_batch_rows=batch_rows,
                prepay_single=True)
        except BaseException as exc:
            child = getattr(exc, 'legacy_sum_cleanup_owner', None)
            if child is not None:
                self._accumulator = child
            _cleanup_owner(self, exc, 'current_message_calculation_cleanup_owner', 'shared frame calculation')
            raise

    def _require_open(self):
        """阻止失败后继续交付结果。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('The shared frame calculation is closed, failed or being cleaned up')

    def _matches(self, update):
        """核真实消息来源后选择本指标帧。参数: update。返回: bool。异常: 类型/身份错。"""
        if not isinstance(update, LegacyDecodedUpdate):
            raise TypeError('The shared frame calculation needs projected real updates')
        if update.source != self._calculation.source or update.source_ref.session_id != self._session:
            raise ValueError('The frame does not belong to the current source or session')
        selector = self._calculation.update_message
        if (update.is_remote or update.is_error or
                (update.channel, update.frame_id) != (selector.channel, selector.frame_id)
                or selector.is_extended is not None and selector.is_extended != update.is_extended
                or selector.is_fd is not None and selector.is_fd != update.is_fd):
            return False
        # 选择器未限制类型时，各依赖仍须来自本条实际帧，不能拿另一帧的同名信号。
        if any(field.is_extended is not None and field.is_extended != update.is_extended
               or field.is_fd is not None and field.is_fd != update.is_fd for field in self._match_fields):
            return False
        # 自动绑定的投影只保留本帧所属信号；真正解码缺值会显式保留None。
        # 显式类型的低层调用仍允许缺键表示缺值，保持原有输入合同。
        if any((field.is_extended is None or field.is_fd is None)
               and field.signal not in update.values for field in self._match_fields):
            return False
        identity = (update.is_extended, update.is_fd)
        if self._actual_identity is not None and self._actual_identity != identity:
            raise ValueError('The per-message selection matches several frame types; add is_extended or is_fd')
        self._actual_identity = identity
        if self._domain is not None:
            if update.time_ns is None:
                raise ValueError('Frames with a time filter must have a time')
            return self._domain.start_ns <= update.time_ns < self._domain.end_ns
        return True

    def consume(self, updates):
        """按原序计算有限批；默认只累计，明细仅交给显式回调，不保存历史。

        参数: updates为最多batch_rows条更新的tuple。返回: None。
        异常: 输入/数值/预算/回调/取消错误原样传播；失败后只能close。
        """
        self._require_open()
        selected = columns = directions = values = reasons = contributions = qualities = None
        primary = None
        try:
            if type(updates) is not tuple or len(updates) > self._batch_rows:
                raise ValueError('The shared frame calculation needs a tuple within the batch limit')
            if not updates:
                return
            # 借用输入值，不复制原消息；预付筛选、归一化列、表达式临时列和贡献包装。
            cost = 16384 + len(updates) * self._row_cost
            _reserve_owned_ram(self, cost, '_batch_cost')
            selected = tuple(update for update in updates if self._matches(update))
            if not selected:
                return
            columns = {name: pack_message_values(definition, tuple(update.values.get(field.signal)
                       for update in selected), self._backend) for name, definition, field in self._fields}
            directions = (None if self._direction is None
                          else [update.values.get(self._direction.signal) for update in selected])
            values, reasons, qualities = self._outcomes(columns, len(selected), directions)
            contributions = [LegacySumContribution(update, value, reason)
                             for update, value, reason in zip(selected, values, reasons)]
            if self._consumer is not None:
                # 明细里的质量另含更新自带的质量位。
                qualities = [update.quality | quality for update, quality in zip(selected, qualities)]
            self._accumulator.consume(tuple(contributions))
            if self._consumer is not None:
                for contribution, quality in zip(contributions, qualities):
                    self._consumer(contribution, quality)
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            # 清理先断当前有限列；释放失败仍保owner费用，不能继续累计或返回快照。
            selected = columns = directions = values = reasons = contributions = qualities = None
            try:
                _release_owned_ram(self, self._batch_cost, '_batch_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up shared frame batch memory failed: ' + type(cleanup).__name__)

    def _outcomes(self, columns: dict, count: int, directions: list | None) -> tuple:
        """逐行求值并判定贡献或跳过原因；逐条入口consume与按列入口consume_columns共用。

        参数:
            columns: 各依赖信号已归一化的列（pack_message_values的结果），行数都是count。
            count: 本批行数。
            directions: 各行正负分桶信号的原值；没有正负分桶时为None。
        返回: (各行贡献值或None的list, 各行跳过原因或None的list, 各行本次求值质量的list)。
        异常: 数值与表达式错误原样传播。
        副作用: 把实际参与计算的质量并入self._quality；未选中的另一桶不计入。
        """
        arrays = floats = missing = nonfinite = context = None
        if self._backend == 'numpy':
            arrays = expression_numpy._evaluate(self._compiled.root, columns, count, {})
            floats = to_float_numpy(arrays.value)
            if self._has_where and not floats.valid.all():
                # 输入错误与算术错误必须分开；只看每条消息实际选到的输入。
                missing, nonfinite = (numpy_active(self._compiled.root, columns,
                    {name: (col.quality & int(flag)) != 0 for name, col in columns.items()},
                    count) for flag in (Q.MISSING, Q.NONFINITE))
        values, reasons, qualities = [], [], []
        for index in range(count):
            if self._backend == 'reference':
                context = {name: scalar_from_column(column, index) for name, column in columns.items()}
                value = to_float_reference(expression_reference._evaluate(self._compiled.root, context, {}).value)
            else:
                value = scalar_from_column(floats, index)
            # 保旧原因优先级，缺值明确跳过，不能恢复上一条有效值。
            reason = None
            if not value.valid:
                if self._has_where and self._backend == 'reference':
                    has_missing, has_nonfinite = (reference_active(self._compiled.root, context,
                        {name: bool(item.quality & flag) for name, item in context.items()})
                        for flag in (Q.MISSING, Q.NONFINITE))
                elif self._has_where:
                    has_missing, has_nonfinite = missing[index], nonfinite[index]
                else:
                    flags = [int(column.quality[index]) for column in columns.values()]
                    has_missing = any(flag & int(Q.MISSING) for flag in flags)
                    has_nonfinite = any(flag & int(Q.NONFINITE) for flag in flags)
                reason = (LegacySkipReason.MISSING_INPUT if has_missing
                          else LegacySkipReason.NONFINITE_INPUT if has_nonfinite
                          else LegacySkipReason.EVALUATION_ERROR)
            row_quality = value.quality
            if self._direction is not None:
                quality, keep = direction_bucket_state(directions[index], self._calculation.disjunction.bucket)
                reason = direction_skip_reason(value, reason, quality, keep)
                row_quality |= quality
            # 业务结果需要的质量直接来自本次求值；未选中的另一桶不制造缺失诊断。
            if reason is not LegacySkipReason.CONDITION_FALSE:
                self._quality |= value.quality
                if self._direction is not None:
                    self._quality |= quality
            values.append(value.value if value.valid and reason is None else None)
            reasons.append(reason)
            qualities.append(row_quality)
        return values, reasons, qualities

    def _layout_plan(self, layout: tuple, projection: 'CANUpdateProjection'):
        """判断列块里一种布局的帧是否属于本项，并给出各依赖信号取自哪一列；规则与_matches逐条判断相同。

        参数:
            layout: (帧身份六元组, 规范字段键元组)。
            projection: 本次读取的报文投影。
        返回: None表示这种帧不参与本项；否则(帧身份六元组, {信号名: 值列下标或None})。
        异常: ValueError为帧不属于本来源或会话。
        """
        if self._layout_projection is not projection:
            # 每次读取用自己的投影；换了读取就不能沿用上一次的判断。
            self._layout_projection, self._layout_plans = projection, {}
        if layout in self._layout_plans:
            return self._layout_plans[layout]
        identity, keys = layout
        result = None
        found = projection.layout_signals(identity, keys)
        if found is not None:
            reference, present = found
            if projection.source != self._calculation.source or reference.session_id != self._session:
                raise ValueError('The frame does not belong to the current source or session')
            channel, frame_id, is_extended, is_fd, is_remote, is_error = identity
            selector = self._calculation.update_message
            matched = not (is_remote or is_error or (channel, frame_id) != (selector.channel, selector.frame_id)
                           or selector.is_extended is not None and selector.is_extended != is_extended
                           or selector.is_fd is not None and selector.is_fd != is_fd)
            # 选择器未限制类型时，各依赖仍须来自本条实际帧；自动绑定的字段还须确实在这一帧里。
            if matched and any(field.is_extended is not None and field.is_extended != is_extended
                               or field.is_fd is not None and field.is_fd != is_fd for field in self._match_fields):
                matched = False
            if matched and any((field.is_extended is None or field.is_fd is None) and field.signal not in present
                               for field in self._match_fields):
                matched = False
            if matched:
                result = (identity, present)
        self._layout_plans[layout] = result
        return result

    def consume_columns(self, chunk: 'CANColumnChunk', projection: 'CANUpdateProjection') -> None:
        """按列累计一个列块里属于本项的报文，不逐条建更新对象；结果与逐条交付后consume相同（PERF-ROUND3-01）。

        参数:
            chunk: 读取器交来的CANColumnChunk，行按交付顺序排列。
            projection: 本次读取的报文投影，决定每种布局带哪些信号。
        返回: None。
        异常: 输入/数值/预算/取消错误原样传播；失败后只能close。
        前提: 没有逐条明细回调——明细要逐条交付，仍由consume处理。
        流程: 逐种布局判断是否属于本项 -> 按时间范围筛行 -> 几种布局的行按原顺序合在一起 ->
            每批不超过批上限，归一化、求值、判定原因（与consume共用_outcomes）-> 按行交给累计器。
        """
        self._require_open()
        parts = values = directions = columns = outcome = None
        primary = None
        try:
            if self._consumer is not None:
                raise TypeError('Column delivery cannot produce per-message contributions')
            parts = []
            identity = None
            for layout, rows, value_columns in zip(chunk.layouts, chunk.rows, chunk.columns):
                if not len(rows):
                    continue
                plan = self._layout_plan(layout, projection)
                if plan is None:
                    continue
                identity, present = plan
                kind = (identity[2], identity[3])
                if self._actual_identity is not None and self._actual_identity != kind:
                    raise ValueError('The per-message selection matches several frame types; add is_extended or is_fd')
                self._actual_identity = kind
                keep = None
                if self._domain is not None:
                    if chunk.missing is not None and bool(chunk.missing[rows].any()):
                        raise ValueError('Frames with a time filter must have a time')
                    times = chunk.times[rows]
                    keep = (times >= self._domain.start_ns) & (times < self._domain.end_ns)
                    if keep.all():
                        keep = None
                    else:
                        rows = rows[keep]
                        if not len(rows):
                            continue
                names = [field.signal for _, _, field in self._fields]
                if self._direction is not None:
                    names.append(self._direction.signal)
                taken = {}
                for name in dict.fromkeys(names):
                    position = present.get(name)
                    if position is None:
                        taken[name] = [None] * len(rows)
                        continue
                    column = value_columns[position]
                    if keep is not None:
                        column = column[keep] if hasattr(column, 'dtype') else [item for item, flag in zip(column, keep.tolist()) if flag]
                    taken[name] = column.tolist() if hasattr(column, 'dtype') else list(column)
                parts.append((rows, taken))
            if not parts:
                return
            if len(parts) == 1:
                rows, values = parts[0]
            else:
                # 同一报文落在几种布局里（例如有的帧少带一个字段）：按行号合回原顺序。
                rows = self._np.concatenate([part[0] for part in parts])
                order = self._np.argsort(rows, kind='stable')
                rows = rows[order]
                order = order.tolist()
                values = {}
                for name in parts[0][1]:
                    flat = [item for part in parts for item in part[1][name]]
                    values[name] = [flat[index] for index in order]
            sequences = chunk.sequences[rows].tolist()
            times = chunk.times[rows].tolist()
            if chunk.missing is not None:
                absent = chunk.missing[rows].tolist()
                times = None if all(absent) else [None if flag else value for value, flag in zip(times, absent)]
            directions = None if self._direction is None else values[self._direction.signal]
            start = 0
            while start < len(sequences):
                # 一批的行数不超过批上限，也不超过预算余量放得下的行数（至少1行）：批上限写得比预算能容纳的大时
                # 提前分批计算，与逐条交付时“为计算留出空间”的做法一致。
                # 只用余量的一半，并把累计器每行另要的空间算进去，剩下的留给累计器和读取器的下一块。
                room = (self._budget.memory_budget_bytes - self._budget.ram_bytes - 65536) // 2
                stop = min(len(sequences), start + max(1, min(self._batch_rows, room // (self._row_cost + 512))))
                # 与consume相同：预付归一化列、表达式临时列和判定结果的空间。
                _reserve_owned_ram(self, 16384 + (stop - start) * self._row_cost, '_batch_cost')
                columns = {name: pack_message_values(definition, tuple(values[field.signal][start:stop]), self._backend)
                           for name, definition, field in self._fields}
                outcome = self._outcomes(columns, stop - start, None if directions is None else directions[start:stop])
                self._accumulator.consume_rows(None if times is None else times[start:stop], sequences[start:stop],
                                               identity, outcome[0], outcome[1])
                columns = outcome = None
                _release_owned_ram(self, self._batch_cost, '_batch_cost')
                start = stop
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            parts = values = directions = columns = outcome = None
            try:
                _release_owned_ram(self, self._batch_cost, '_batch_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up shared frame batch memory failed: ' + type(cleanup).__name__)

    def snapshot(self):
        """读取当前累计，不冒充文件EOF。参数: 无。返回: LegacySumSnapshot。异常: 状态错。"""
        self._require_open()
        return self._accumulator.snapshot()

    @property
    def quality(self):
        """读取实际参与计算的质量汇总，不构造逐条诊断。参数: 无。返回: QualityFlag。异常: 状态错。"""
        self._require_open()
        return self._quality

    @property
    def closed(self):
        """读取释放完成状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """仅关闭自有累计与费用。参数: 无。返回: None。异常: 释放失败保留句柄供重试。"""
        if self._closed:
            return
        self._closing = True
        if self._accumulator is not None:
            self._accumulator.close()
        self._compiled = self._fields = self._match_fields = self._calculation = self._consumer = self._direction = None
        self._actual_identity = None
        _release_owned_ram(self, self._batch_cost, '_batch_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
