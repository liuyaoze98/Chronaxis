"""从已提交的同刻信号状态取得所选驱动的数值或BOOL表达式，不保存输入历史。

输入是经过来源校验、归一化和同刻政策处理的LatestSignalState，以及静态
表达式声明；每个驱动更新最多返回一个(time, value, valid_until)计算点。
按实际更新时间判断valid_for，参考及生产逐点数值核独立；真正批量数组入口不变。固定周期
不进入此组件。最新值归state持有，临时求值空间在共享预算中预付。
参考后端对浮点四则、浮点比较和三值逻辑子集使用逐项复刻参考核的闭包；同一完整组内，
同一状态上身份与驱动相同的多个实例共用一次evaluate结果。
这是新按需执行的内部接点，不生成CompiledExpression或伪造EOF/绑定证据，
不改变公开表达式入口拒绝StaticExpression的契约。来源读取/同刻归组由调用方负责。
规则条件里的时间比较（TIME-COND-01）：每个时间比较在某一时刻的真假由切点（execution.time_cuts）给出，
以比较本身为键放进求值上下文，始终已知；切点与有效期到期一样作为“下一次可能变化的时刻”的候选，
由逐个候选重算决定整体条件是否真的变化。条件里没有时间比较时，这些步骤一概不做。
"""

from dataclasses import replace
from ..core import expression_reference
from ..core.expression import StaticExpression, validate_expression
from ..core.expression_point import PointProgram
from ..core.lookup import pack_requested_lookups
from ..core.where_updates import contains_where
from ..core.enum_codes import expire_value
from ..core.declarations import DeclarationBindings
from ..core.numeric import ScalarValue
from ..core.scalar import _scalar_from_validated_fields
from ..core.types import SignalDType as D, QualityFlag as Q
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from ..timebase.conversion import require_int64_ns
from .history import _metadata_bytes
from .static_metadata import static_metadata_bytes
from .state import LatestSignalState
from .where_state import before_context, group_updates, group_active

# 连续检查的切点数上限：time_of_day每天两个切点，若时间比较被其他条件遮住（例如与已知为假的信号“且”），
# 看完这么多切点仍不变就先在最后一个切点重查一次，不无限往后看。
_CUT_SCAN = 16


class DriverExpression:
    """借用最新状态，持有已核实的表达式树与依赖；不跨组缓存计算值。"""

    def __init__(self, static, state, driver, *, backend='numpy', derived=(), observation_ends=None, time_cuts: 'RuleTimeCuts | None' = None):
        """核对声明与实际状态映射，预付树和依赖引用费用。

        参数: static为StaticExpression；state为已校验来源的共享最新状态；
            driver为所选原信号别名；None用于实际间隔，每个完整必要更新组求值。
            backend选择数值核；derived为原派生声明。
            time_cuts (RuleTimeCuts | None): 规则条件里时间比较的切点（TIME-COND-01）；条件里有时间比较时可以先省略，
                在第一次求值之前用attach_time_cuts补上（信号表与内存来源要等读到第一条记录才能换算）。
        返回: 新owner。异常: 声明不一致、非数值/BOOL表达式、预算或取消错误；
            构造清理失败提供driver_expression_cleanup_owner重试句柄。
        """
        if (type(static) is not StaticExpression or type(static.bindings) is not DeclarationBindings
                or not isinstance(state, LatestSignalState)):
            raise TypeError('Driver evaluation needs a static expression and the real latest state')
        if backend not in ('reference', 'numpy'):
            raise ValueError('The driver evaluation backend must be reference or numpy')
        if static.root.dtype not in (D.FLOAT64, D.INT64, D.UINT64, D.BOOL,D.ENUM):
            raise ValueError('Driver evaluation needs a number, BOOL or ENUM expression')
        self._budget, self._state = state.budget, state
        self._held_cost = self._fixed_cost = self._work_cost = 0
        self._closed = self._closing = self._failed = False
        self._static = self._definitions = self._point_program = None
        self._compiled = None
        self._last_revision = 0
        self._last_group_time = None
        self._invalidated_at = None
        self._last_value = None
        self._driver, self._backend = driver, backend
        self._observation_ends = observation_ends
        # 条件里的时间比较（去重、按第一次出现的次序）与它们的切点；没有时间比较时为空元组与None，求值不走时间分支。
        from ..core.time_conditions import time_comparisons
        self._comparisons = tuple(dict.fromkeys(time_comparisons(static.root)))
        self._time_cuts = None
        try:
            # 新校验树、派生展开、点求值索引仍预付；bindings借用state/原计划，
            # 不再为每个指标复制计入整份信号声明。32倍只覆盖本次真实构造的树和临时结构。
            _reserve_owned_ram(self, 65536 + 32 * static_metadata_bytes(
                (static.root, static.text, static.normalized_ast, static.dependencies, derived)), '_fixed_cost')
            # 含时间比较的只能是规则条件，按规则条件重新编译核对。
            checked = validate_expression(static.text, static.bindings, derived=derived, unit=static.root.unit,
                                          time_conditions=bool(self._comparisons))
            if time_cuts is not None:
                self.attach_time_cuts(time_cuts)
            if checked != static:
                raise ValueError('The driver expression does not match the declaration')
            if static.bindings.session_id != state.session_id:
                raise ValueError('The driver expression does not belong to the current session')
            names = set(static.dependencies) | ({driver} if driver is not None else set())
            for name in names:
                declared = static.bindings.resolve(name)
                actual = state.definitions.get(name)
                # 唯一允许的启动补全是待DBC的有效期；字段、转换及其他身份仍逐项相同。
                if declared.valid_for_ns is None and actual is not None:
                    declared = replace(declared, valid_for_ns=actual.valid_for_ns)
                if actual != declared:
                    raise ValueError('The driver expression differs from the signal definition: ' + str(name))
            static.bindings.require_synchronized(tuple(sorted(names)))
            # 固定申请已覆盖完整点对及每点16字节的只读列，参考后端直接二分原点对。
            self._static = pack_requested_lookups(checked) if backend == 'numpy' else checked
            # 内建单点直接计算；NumPy宿主只在自己的列接口边界装箱。
            # 原固定预算已预付节点/常量/查表引用，准备结果随当前owner关闭。
            self._point_program = PointProgram(self._static.root) if backend == 'numpy' else None
            self._has_where = contains_where(checked.root)
            # 参考后端对已逐项复刻的浮点四则、浮点比较与三值逻辑子集用闭包求值，
            # 取值、有效性和原因与逐节点参考核相同；其余表达式仍用参考核。
            self._compiled = None
            if backend == 'reference' and not self._has_where:
                from .same_frame_integrals import compile_point_program
                self._compiled = compile_point_program(checked.root)
            self._definitions = tuple((name, state.definitions[name]) for name in static.dependencies)
            # 费用随表达式复杂度和依赖数增长，不随输入记录数增长。
            nodes, pending = 0, [checked.root]
            self._boolean_short_circuit = False
            while pending:
                node = pending.pop()
                nodes += 1
                self._boolean_short_circuit |= node.operator in ('and', 'or')
                pending.extend(node.args)
            self._workspace = 65536 + nodes * 4096 + len(self._definitions) * 4096
        except BaseException as exc:
            _cleanup_owner(self, exc, 'driver_expression_cleanup_owner', 'driver expression')
            raise
        finally:
            # 构造失败保留异常栈时，不让临时编译树在退款后继续存活。
            checked = pending = node = static = state = derived = None

    def _require_open(self):
        """拒绝失败或关闭后的求值。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._closing or self._failed or self._state.closed:
            raise ResultClosedError('The driver expression or the state it uses is closed or failed')

    def attach_time_cuts(self, time_cuts: 'RuleTimeCuts') -> None:
        """补上条件里时间比较的切点（TIME-COND-01），须在第一次求值之前。

        参数: time_cuts (RuleTimeCuts): 至少含本表达式每个时间比较的切点（可以多含同一规则其他条件的比较）。
        返回: None。异常: ValueError为本表达式没有时间比较、已经补过，或缺某个比较的切点。
        """
        if not self._comparisons or self._time_cuts is not None:
            raise ValueError('the converted times are attached once, and only to a condition that compares time')
        missing = [item.describe() for item in self._comparisons if item not in time_cuts.by_comparison]
        if missing:
            raise ValueError('the converted times are missing for: ' + '; '.join(missing))
        from .time_cuts import RuleTimeCuts
        # 只留本表达式用到的比较：候选切点不混进同一规则另一个条件的切点。
        self._time_cuts = RuleTimeCuts({item: time_cuts.by_comparison[item] for item in self._comparisons})

    def _add_times(self, context: dict, time_ns: int) -> dict:
        """把每个时间比较在time_ns的真假放进求值上下文（键是比较本身），始终已知。

        参数: context (dict): 信号名到ScalarValue的上下文，原地补充；time_ns (int): 分析时间纳秒。
        返回: 同一context。异常: ValueError为条件里有时间比较却还没有补上切点。
        """
        if self._time_cuts is None:
            raise ValueError('the times in this condition have not been converted to the analysis time yet')
        for comparison, cuts in self._time_cuts.by_comparison.items():
            context[comparison] = ScalarValue(cuts.value_at(time_ns), D.BOOL)
        return context

    def time_change_at(self, time_ns: int) -> bool:
        """条件里是否有时间比较恰在time_ns变值（time_ns是它的切点）。

        参数: time_ns (int): 分析时间纳秒。返回: bool；没有时间比较时为False。异常: 切点尚未补上时的ValueError。
        用途: 切点是条件确实改变的明确证据，规则时间线把这一刻的条件点当作更新，边沿因此可以落在切点上（TIME-COND-01）。
        """
        if not self._comparisons:
            return False
        if self._time_cuts is None:
            raise ValueError('the times in this condition have not been converted to the analysis time yet')
        return any(cuts.value_at(time_ns) != cuts.value_at(time_ns - 1) for cuts in self._time_cuts.by_comparison.values())

    def _before(self, names: tuple, time_ns: int, **options: object) -> dict:
        """构造同刻排除最近组的上下文（where_state.before_context），有时间比较时补上时间的真假。

        参数: names (tuple): 依赖信号名；time_ns (int): 分析时间纳秒；options (object): 交给before_context的视图选项
            （ends、continuous、left_limit等关键字）。
        返回: 上下文dict。异常: 同before_context与_add_times。
        做法: 左侧保持（left_limit）看的是time_ns之前一刻，时间比较取time_ns − 1纳秒的值；其余视图取time_ns的值。
        """
        context = before_context(self._state, names, time_ns, **options)
        if self._comparisons:
            self._add_times(context, time_ns - 1 if options.get('left_limit') else time_ns)
        return context

    def _time_deadline(self, after_ns: int, output: 'ScalarValue', deadlines: list) -> 'int | None':
        """含时间比较时，找出晚于after_ns、整体条件第一次可能改变的时刻。

        参数: after_ns (int): 分析时间纳秒（候选须晚于它）；output (ScalarValue): 当前值；
            deadlines (list): 有效期到期与来源末端的候选。
        返回: 截止纳秒；看不到变化时为None。异常: 候选上的求值错误。
        做法: 把有效期候选与切点按时间合在一起逐个重算，取第一个使有效性或取值改变的候选。时间比较可以让未知
            变成已知（未知且假 = 假），所以当前值未知时也要看切点；切点按需一个个往后取，连看_CUT_SCAN个切点仍没变化时，
            把最后一个看过的切点作为截止，到时再重查（多一个状态相同的条件点不改变检测结果）。
        """
        pending = sorted(set(value for value in deadlines if value > after_ns))
        cut = self._time_cuts.next_cut(after_ns)
        scanned = 0
        while pending or cut is not None:
            from_cut = cut is not None and (not pending or cut <= pending[0])
            if from_cut:
                candidate = cut
                if pending and pending[0] == cut:
                    pending.pop(0)
                scanned += 1
                cut = self._time_cuts.next_cut(candidate)
            else:
                candidate = pending.pop(0)
            future_context, _ = self._context_at(candidate, continuous=True)
            future = self._evaluate_values(future_context)
            if future.valid != output.valid or future.valid and future.value != output.value:
                return candidate
            if from_cut and scanned >= _CUT_SCAN:
                return candidate
        return None

    def _context_at(self, time_ns, *, continuous=False):
        """读取当前持有值在实际时刻的有效性。参数: time_ns整数ns。返回: context及未来到期点。异常: 模型/分配错误。

        条件里有时间比较时，上下文另含每个比较在time_ns的真假（TIME-COND-01）；未来到期点仍只有有效期与来源末端。
        """
        context, deadlines = {}, []
        for name, definition in self._definitions:
            sample = self._state.get(name)
            end = None if self._observation_ends is None else self._observation_ends.get(definition.source)
            if sample is None:
                # bool 的 choices 是输入编码到真假值的映射，只有 enum 才携带文字域。
                # 首样本未到时保持 MISSING，不把配置映射误当成观测值或枚举标签。
                value = ScalarValue(None, definition.dtype, False, Q.MISSING,
                                    tuple(dict.fromkeys(label for _, label in definition.choices))
                                    if definition.dtype is D.ENUM else ())
            elif end is not None and (time_ns >= end if continuous else time_ns > end):
                value = expire_value(sample.value, Q.MISSING)
            elif time_ns - sample.time_ns >= definition.valid_for_ns:
                value = expire_value(sample.value, Q.STALE)
            else:
                value = sample.value
                expires = sample.time_ns + definition.valid_for_ns
                available = value.valid or value.code is not None and value.code.valid
                if available and expires < (1 << 63):
                    deadlines.append(expires)
                if available and end is not None:
                    deadlines.append(end)
            context[name] = value
        if self._comparisons:
            self._add_times(context, time_ns)
        return context, deadlines

    def _evaluate_values(self, context, unobserved=None):
        """使用独立逐点实现。参数: typed值及可选规则缺项集合。返回: ScalarValue。异常: 原计算/分配错误。"""
        value = names = None
        cache = {}
        try:
            if self._compiled is not None:
                program, dtype, names = self._compiled
                number, reason = program({name: (item.value, None) if item.valid else (None, item.quality)
                                          for name, item in context.items()})
                value = (_scalar_from_validated_fields(number, dtype) if reason is None
                         else _scalar_from_validated_fields(None, dtype, False, reason))
            elif self._backend == 'reference':
                value = expression_reference._evaluate(self._static.root, context, cache).value
                names = (node.name for node in expression_reference.visited_nodes(cache) if node.operator == 'name')
            else:
                value = self._point_program.evaluate(context, cache).value
                names = self._point_program.used_names(cache)
            # 缺项和部分质量只来自实际访问的分支，不能扫描静态依赖全集。
            partial = value.partial
            for name in names:
                if unobserved is not None and self._state.get(name) is None:
                    unobserved.add(name)
                partial |= context[name].partial
            if value.valid and not value.partial and partial:
                value = replace(value,partial=True)
            return value
        finally:
            context = value = cache = names = None

    def actual_update_at(self, time_ns):
        """检查真实数值更新。参数: 完整组纳秒。返回: bool。异常: 状态/预算/后端错误。"""
        return self._point_evidence(time_ns, 'updated')

    def active_end_at(self, time_ns):
        """检查活动来源末端。参数: 查询纳秒。返回: bool。异常: 状态/预算/后端错误。"""
        return self._point_evidence(time_ns, 'source_end')

    def actual_unknown_at(self, time_ns, point):
        """区分真实中断与并列 TTL。参数: 完整组纳秒、已知无效点值。返回: bool。异常: 状态/求值错误。"""
        return self._point_evidence(time_ns, 'invalid', point)

    def _point_evidence(self, time_ns, kind, point=None):
        """检查点上的活动更新、未知原因或活动来源末端，不推进驱动。

        参数: 查询纳秒、证据种类，invalid 另传当前实际点。返回: bool。
        异常: 状态、预算及后端求值错误；失败后只允许关闭。
        """
        self._require_open()
        source_end = kind == 'source_end'
        if not source_end and self._state.last_time_ns != time_ns:
            return False
        names = self._static.dependencies
        ends = self._observation_ends or {}
        if source_end and not any(ends.get(d.source) == time_ns for _, d in self._definitions):
            return False
        if not self._has_where:
            return source_end or any((sample := self._state.get(name)) is not None and sample.time_ns == time_ns for name in names)
        primary = None
        try:
            _reserve_owned_ram(self, self._workspace, '_work_cost')
            current, _ = self._context_at(time_ns)
            if source_end:
                return group_active(self._static.root, current,
                    {name: ends.get(d.source) == time_ns for name, d in self._definitions}, self._backend,
                    point_program=self._point_program)
            flags = {name: (sample := self._state.get(name)) is not None and sample.time_ns == time_ns for name in names}
            if kind == 'invalid':
                # 判定实际中断使用“同一 t 排除真实更新”而非左侧保持；否则 TTL 到期
                # 与旁列真实有效更新恰好同刻，会被误判为样本导致的中断。
                invalid = {n: real and not self._state.get(n).value.valid for n, real in flags.items()}
                if group_active(self._static.root, current, invalid, self._backend, point_program=self._point_program):
                    return True
                prior = self._before(names, time_ns, ends=self._observation_ends)
                old = self._evaluate_values(prior)
                return old.valid or bool(point.quality & ~old.quality)
            previous = self._before(names, time_ns, ends=self._observation_ends, left_limit=True)
            return group_updates(self._static.root, current, previous, flags, self._backend,
                                 point_program=self._point_program)
        except BaseException as error:
            primary, self._failed = error, True
            raise
        finally:
            try:
                _release_owned_ram(self, self._work_cost, '_work_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Releasing activity input check memory failed: ' + type(cleanup).__name__)

    def _output_deadline(self, time, output, deadlines):
        """选取首次可见失效。参数: 当前纳秒、输出、TTL/来源候选末端。
        返回: 整数截止或 None。异常: 候选边界上的求值错误。
        """
        if self._comparisons:
            # 含时间比较（TIME-COND-01）：有效期候选与切点一起逐个重算；候选可以就在本时刻，所以从time − 1之后看起。
            return self._time_deadline(time - 1, output, [value for value in deadlines if value >= time])
        if not self._has_where and not (output.dtype is D.BOOL and self._boolean_short_circuit):
            return min(deadlines, default=None)
        if output.valid:
            for candidate in sorted(set(deadlines)):
                if candidate >= time:
                    future_context, _ = self._context_at(candidate, continuous=True)
                    future = self._evaluate_values(future_context)
                    if not future.valid or future.value != output.value:
                        return candidate
        return None

    def evaluate(self):
        """仅在最新完整组包含驱动更新时求值一次；其他组仅由state保存最新值。

        参数: 无，读取借用state的当前完整组。返回: None或(time_ns, ScalarValue,
            实际有效截止)；None截止表示所有依赖在int64时间域内没有未来过期点。
        异常: 跳过未消费组、预算、计算结构或取消错误；失败后不再交付结果。
        约束: 必须在每次完整组提交后调用，不能用最新状态补算丢掉的历史组。
        复用: 同一状态上、同一表达式身份和驱动的另一实例已为本组求值时，直接沿用
            它的结果及失效时刻。两者从同一状态起点逐组调用、输入完全相同，所以
            各自的上次值和上次组时间也相同，沿用不改变结果。
        """
        self._require_open()
        revision = self._state.revision
        # 已消费本组或跳过组的情况仍走原检查，不查共用结果。
        if revision != self._last_revision + 1:
            return self._evaluate_group()
        state = self._state
        if state._expression_memo_revision != revision:
            # 新组到来时丢弃上一组的全部条目，不跨组保留结果。
            state._expression_memo_revision, state._expression_memo = revision, {}
        # 同一条件写法、时间比较按不同来源换算时切点不同，切点对象也进键（没有时间比较时为None）。
        key = (self._static.identity, self._driver, self._backend, id(self._observation_ends), id(self._time_cuts))
        entry = state._expression_memo.get(key)
        if entry is not None:
            result, self._invalidated_at, self._last_value = entry
            self._last_group_time, self._last_revision = state.last_time_ns, revision
            return result
        result = self._evaluate_group()
        # 只登记本组已完整处理的结果；求值失败时上面的调用已抛出，不留下半成品。
        state._expression_memo[key] = (result, self._invalidated_at, self._last_value)
        return result

    def _evaluate_group(self):
        """evaluate的实际求值，不查共用结果。

        参数: 无。返回: 与evaluate相同。异常: 与evaluate相同；失败后不再交付结果。
        """
        self._require_open()
        context = result = output = sample = None
        primary = None
        try:
            revision = self._state.revision
            if revision == self._last_revision:
                return None
            if revision != self._last_revision + 1:
                raise ValueError('Driver evaluation cannot skip a committed complete group')
            time = self._state.last_time_ns
            previous_time, self._last_group_time = self._last_group_time, time
            self._invalidated_at = None
            # 非驱动依赖的无效更新也立即停止旧值保持，不能等下一条驱动才处理。
            # 只传必要的截止，不制造一个会参与N−1计数的驱动点。
            for name, _ in self._definitions:
                changed = self._state.get(name)
                definition = self._state.definitions[name]
                ended = None if self._observation_ends is None else self._observation_ends.get(definition.source)
                if ended is not None and ended <= time and (previous_time is None or ended > previous_time):
                    self._invalidated_at = ended if self._invalidated_at is None else min(ended,self._invalidated_at)
                if changed is not None and changed.time_ns == time and not changed.value.valid:
                    self._invalidated_at = time if self._invalidated_at is None else min(time,self._invalidated_at)
            driver_sample = self._state.get(self._driver) if self._driver is not None else None
            is_driver = self._driver is None or driver_sample is not None and driver_sample.time_ns == time
            # 已知FALSE and UNKNOWN等不能因为无关分支失效而被整体改成UNKNOWN。
            check_condition = (self._static.root.dtype is D.BOOL and self._boolean_short_circuit
                               and self._invalidated_at is not None)
            if not is_driver and not check_condition and not self._has_where:
                self._last_revision = revision
                return None
            _reserve_owned_ram(self, self._workspace, '_work_cost')
            context, deadlines = self._context_at(time, continuous=not is_driver)
            output = self._evaluate_values(context)
            if self._has_where:
                # EOF 可能随下一条真实记录才确定。按该时间上仍生效的旧组求值，
                # 避免把新分支的失效倒填到旧区间，或让未选来源提前截止。
                self._invalidated_at = None
                ends = self._observation_ends or {}
                cutoffs = {ends[d.source] for _, d in self._definitions if d.source in ends and
                           previous_time is not None and previous_time <= ends[d.source] <= time}
                for cutoff in sorted(cutoffs):
                    point = self._before(self._static.dependencies, cutoff, ends=ends)
                    if not group_active(self._static.root, point,
                            {n: ends.get(d.source) == cutoff for n, d in self._definitions}, self._backend,
                            point_program=self._point_program):
                        continue
                    prior = self._before(self._static.dependencies, cutoff, ends=ends, continuous=True)
                    if not self._evaluate_values(prior).valid:
                        self._invalidated_at = cutoff
                        break
                if self._invalidated_at is None and not output.valid:
                    self._invalidated_at = time
            if not is_driver:
                if (self._last_value is not None and output.valid and self._last_value.valid
                        and output.value == self._last_value.value):
                    self._invalidated_at = None
                self._last_revision = revision
                return None
            deadline = self._output_deadline(time, output, deadlines)
            if output.dtype is D.BOOL:
                if output.valid and self._last_value is not None and self._last_value.valid and output.value == self._last_value.value:
                    self._invalidated_at = None
            self._last_value = output if output.dtype is D.BOOL else None
            self._last_revision = revision
            return time, output, deadline
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            context = columns = result = output = sample = driver_sample = value = changed = None
            deadlines = future_context = future = None
            try:
                _release_owned_ram(self, self._work_cost, '_work_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up the driver expression failed: ' + type(cleanup).__name__)

    @property
    def invalidated_at(self):
        """当前已消费组使数值依赖失效的实际时刻。参数: 无。返回: int或None。异常: 关闭/失败。"""
        self._require_open()
        return self._invalidated_at

    def evaluate_at(self, time_ns, *, continuous=True, unobserved=None):
        """在当前最新状态上查询实际边界，供规则的TTL和等待调度使用。

        参数: time_ns不得早于已提交组；continuous=False查询实际点，True查询右侧保持；
            unobserved可收集当前活动路径从未观测的别名，不记录未来推算中的缺项。
        返回: (ScalarValue, 下一次可能改变已知结果的实际截止或None)。不提交组、
            不改变驱动游标，不制造报文，也不保存查询轨迹。
        异常: 时间/状态/预算/数值错误；失败后仅可关闭，费用释放失败仍保原责任。
        """
        self._require_open()
        context = output = future_context = future = deadlines = None
        primary = None
        try:
            time = require_int64_ns(time_ns,'expression.query_time')
            if type(continuous) is not bool or self._state.last_time_ns is not None and time < self._state.last_time_ns:
                raise ValueError('A boundary query needs a bool view and cannot read back an overwritten state')
            _reserve_owned_ram(self,self._workspace,'_work_cost')
            context,deadlines = self._context_at(time,continuous=continuous)
            output = self._evaluate_values(context, unobserved)
            deadline = None
            if self._comparisons:
                # 含时间比较（TIME-COND-01）：切点也是候选，当前值未知时也要看（未知且假 = 假）。
                deadline = self._time_deadline(time, output, deadlines)
            elif output.valid:
                for candidate in sorted(set(value for value in deadlines if value > time)):
                    if not self._boolean_short_circuit and not self._has_where:
                        deadline = candidate
                        break
                    future_context,_ = self._context_at(candidate,continuous=True)
                    future = self._evaluate_values(future_context)
                    if not future.valid or future.value != output.value:
                        deadline = candidate
                        break
            return output,deadline
        except BaseException as error:
            primary,self._failed = error,True
            raise
        finally:
            context = output = future_context = future = deadlines = None
            try:
                _release_owned_ram(self,self._work_cost,'_work_cost')
            except BaseException as cleanup:
                self._failed=True
                if primary is None:
                    raise
                primary.add_note('Releasing rule boundary evaluation memory failed: '+type(cleanup).__name__)

    def evaluate_point_right(self, time_ns: int) -> tuple:
        """一次取得规则需要的点值、右侧保持值及右侧截止。

        参数:
            time_ns (int): 查询时刻纳秒，不得早于已提交组。仅供无where表达式使用。
        返回: (点值ScalarValue, 右侧值ScalarValue, 截止int或None)，依次等于
            evaluate_at(time_ns, continuous=False)[0]和evaluate_at(time_ns)。
        异常: where表达式ValueError；其余与evaluate_at相同，失败后仅可关闭。
        做法: 点视图和右侧视图只在某依赖来源恰好在time_ns结束时不同；
            其余时刻两者的上下文完全相同，只求值一次。
        """
        if self._has_where:
            raise ValueError('A where expression needs the point value and the right-side value separately')
        self._require_open()
        ends = self._observation_ends or {}
        if any(ends.get(definition.source) == time_ns for _, definition in self._definitions):
            point, _ = self.evaluate_at(time_ns, continuous=False)
            right, deadline = self.evaluate_at(time_ns)
            return point, right, deadline
        right, deadline = self.evaluate_at(time_ns)
        return right, right, deadline

    def close(self):
        """释放自有树/费用，借用state保持原所有者负责。参数: 无。返回: None。异常: 释放失败可重试。"""
        if self._closed:
            return
        self._closing = True
        self._static = self._definitions = self._state = self._last_value = self._observation_ends = self._point_program = None
        self._compiled = self._time_cuts = None
        _release_owned_ram(self, self._work_cost, '_work_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
