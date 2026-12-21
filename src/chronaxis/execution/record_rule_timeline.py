"""用最新必要信号在线推进一条规则，不保存输入历史或第二时间轴。

只暂留一个完整条件组，等下一组或真实EOF确定其是否为末点。实际模式调度
必要TTL和规则截止；记录周期模式只在选定驱动更新时增加等待量。输出直接
交调用方结果消费者，输入/共享状态和结果仓不归本对象所有。
调用方允许事件稍后交付时，单条件规则把已确定的条件点最多攒64个再一次推给
检测器；条件进入或离开TRUE、遇到终点或检测器有待确认截止时立即推送，
因此每组读到的确认截止与逐点推送相同，事件内容与次序不变。
按列驱动（PERF-COL-01阶段C）时，条件点由调用方整列算好后经push_columns交来：本对象只更新条件概况、
把列交给检测器并交付事件；条件点的内容与次序由调用方保证与逐组处理相同。
按列驱动逐点重放（阶段D）时，调用方照原次序调用before_group、after_group；条件点与上一个完全相同的
时间组它可以不调用（见quiet_capable、quiet_deadline），本对象不知道也不需要知道哪些组被略过。
条件里有时间比较（TIME-COND-01）时，本对象换算切点交给各条件；切点经条件返回的截止进入_next_expiry，
在切点上即使没有报文也补一个条件点，活动的起止因此落在切点上。按列驱动（column_session）在两组之间同样补这些点。
"""

from dataclasses import replace
import numpy as np
from ..core.temporal import ConditionTick, TemporalRule
from ..core.types import Truth as T, QualityFlag as Q
from ..results.errors import ResultClosedError
from ..results.spool import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .driver_expression import DriverExpression
from .temporal_buffer import BudgetedTemporalDetector
from .history import _metadata_bytes
from .record_alarm_duration import RecordAlarmDuration
from .record_delta_condition import RecordDeltaCondition

# 成批推送时最多暂存的条件点数。实测每批64点与4096点推送耗时相同，
# 小批让检测器每次按批申请的工作区保持在几MB以内。
_TICK_BATCH = 64
# 暂存一个条件点的保守字节数，成批模式构造时按_TICK_BATCH一次预付。
_TICK_BYTES = 4096


class RecordRuleTimeline:
    """拥有规则表达式、检测器和一个待定条件组；原始组由父会话原子提交。"""

    def __init__(self,plan,request,state,budget,step_ns,driver,observation_ends,consumer,step_consumer=None,*,batch_ticks=False,
                 time_clock: 'SourceClock | None' = None):
        """建立有限声明，不读来源，也不把请求域当作已观测范围。

        参数: plan/request同计划规则、state共享最新值、budget共享预算、step_ns
            为None或周期，driver为所选别名，observation_ends借用EOF终点，consumer接事件。
            batch_ticks为True表示调用方的事件消费者允许事件稍后交付（只写结果和事件指标），
            此时单条件、按实际更新推进且没有防抖、报警、window_delta、序列的规则成批推送条件点。
            time_clock (SourceClock | None): 规则条件里有时间比较（TIME-COND-01）、time_source是CAN文件来源时，
                调用方在读取前取得的记录时间；这时在构造里就换算切点。信号表与内存来源为None，切点在begin里按该来源的
                第一条记录换算。规则没有时间比较时为None。
        返回: 新owner。异常: 原构造错误附record_rule_cleanup_owner；切点换算错误（PlanValidationError，例如来源没有日期）同样附上。
        """
        if type(batch_ticks) is not bool:
            raise TypeError('batch_ticks must be bool')
        self._plan,self._request,self._state,self._budget=plan,request,state,budget
        self._step,self._driver,self._ends,self._consumer=step_ns,driver,observation_ends,consumer
        self._step_consumer=step_consumer
        # 只有逐点推送与成批推送产生相同事件、且事件晚交付不影响消费者时才成批。
        self._batching=(batch_ticks and step_ns is None and step_consumer is None and request.stability is None
                        and request.window_delta is None and request.start_end is None
                        and len(request.expressions)==1)
        # 已提交但尚未推给检测器的条件点，按时间顺序。
        self._queue=[]
        # 最后一个入队条件点的(右侧状态, 点状态)；初值与检测器起始的未知状态一致。
        self._queue_states=(T.UNKNOWN,T.UNKNOWN)
        self._held_cost=self._fixed_cost=0
        self._expressions=[]
        self._detector=self._pending_owner=self._batch=None
        self._alarm=self._delta=None
        self._delta_emitted=False
        # 常量大小的业务概况，不保留条件轨迹；关闭仍由原固定预算负责。
        self._seen_true=self._seen_false=self._seen_unknown=False
        # 仅对象计数请求需要发现缺口的原因，并忽略EOF人为封口的UNKNOWN状态。
        self._count_quality = Q.NONE
        self._track_count = any(c.count_target == request.rule_id for c in plan.calculations
                                if c.operation in ('point_event_count', 'activity_count')) or any(
            w.event == request.rule_id and any(c.operation == 'segment_count' and c.count_target == w.window_id
                                               for c in plan.calculations) for w in plan.windows)
        self._event_count=0
        if plan.aggregations and not self._track_count:
            from .result_aggregations import discovery_rules
            self._track_count=any(request.rule_id in discovery_rules(plan,agg) for agg in plan.aggregations)
        self._required_aliases=set()
        self._pending=None
        self._next_expiry=self._last_driver=None
        self._start=None
        self._end=plan.dataset.domain.end_ns
        self._full_domain=not plan.dataset.domain_explicit
        self._closed=self._closing=self._failed=self._finished=False
        # 条件里时间比较的切点（TIME-COND-01）；没有时间比较、或要等第一条记录才能换算时为None。
        self._time_cuts=None
        try:
            _reserve_owned_ram(self,131584+32*_metadata_bytes(request)
                               +(_TICK_BATCH*_TICK_BYTES if self._batching else 0),'_fixed_cost')
            for expression in request.expressions:
                try:
                    owner=DriverExpression(expression,state,None,backend=plan.execution.backend,
                        derived=tuple(item.definition for item in plan.derived),observation_ends=observation_ends)
                except BaseException as error:
                    self._pending_owner=getattr(error,'driver_expression_cleanup_owner',None)
                    raise
                self._expressions.append(owner)
                if not owner._has_where:
                    self._required_aliases.update(expression.dependencies)
            if time_clock is not None and request.time_comparisons:
                # CAN文件来源的记录时间读取前就已取得：现在换算，写错的时间常量在读取前报出。
                self._attach_time_cuts(time_clock)
            if request.rule_type=='window_delta':
                try:
                    self._delta=RecordDeltaCondition(budget,request.window_delta,
                        request.condition.root.dtype,plan.execution.backend,step_ns)
                except BaseException as error:
                    self._delta=getattr(error,'record_delta_cleanup_owner',None)
                    raise
            from ..planning.transforms import physical_dependencies
            names=physical_dependencies(plan,set(request.dependencies)|({driver} if driver else set()))
            self.sources=frozenset(state.definitions[name].source for name in names)
            if not self.sources:
                self.sources=frozenset(source.name for source in plan.sources)
            if request.stability is not None and request.stability.track_duration:
                try:
                    self._alarm=RecordAlarmDuration(budget,step_ns,plan.execution.backend,plan.dataset.domain)
                except BaseException as error:
                    self._alarm=getattr(error,'record_alarm_cleanup_owner',None)
                    raise
        except BaseException as error:
            _cleanup_owner(self,error,'record_rule_cleanup_owner','live rule setup')
            raise

    @property
    def column_capable(self):
        """本规则能否由按列驱动推进。

        参数: 无。返回: bool。须同时满足：用的是普通检测器（持续条件、上升沿、下降沿、带抑制窗口的起始
            规则，参考与NumPy后端均可）；按实际更新推进、单条件、没有防抖、报警、window_delta、开始结束和
            逐点消费者；条件表达式不含where；没有声明分析范围（以实际观测首末为范围）。
        异常: 无。事件能否晚于逐点交付由会话按其他消费者判断，不在这里。
        """
        request=self._request
        return (self._plan.execution.backend in ('reference','numpy') and self._step is None and self._driver is None
                and self._step_consumer is None and request.stability is None and request.window_delta is None
                and request.start_end is None and len(request.expressions)==1 and self._alarm is None
                and self._delta is None and self._full_domain and not self._expressions[0]._has_where)

    @property
    def quiet_capable(self):
        """按列驱动逐点重放时，条件点与上一个完全相同的时间组能否不交给本规则。

        参数: 无。返回: bool。须同时满足：参考或NumPy后端；按实际时间推进（不按固定间隔或DBC周期，
            也没有选定驱动信号）；不是window_delta。异常: 无。
        依据：一个时间组的条件点若各项都与上一个相同、当前点与右侧取值也相同，而且它的时刻还没到检测器
        正在等的截止，那么把它交给检测器只会改“上一个点的时间”——持续条件、边沿、起始规则、防抖与迟滞、
        开始结束这几种检测器都是在条件变化或到达截止时才改变状态、产生事件；报警时长按“上一个状态乘以
        经过的时间”累计，中间少一个相同状态的点，总和不变；交给序列的也只是一个没有事件、条件不变的点。
        按固定间隔或DBC周期推进的规则每个驱动点都要记一步，window_delta每个点都要进窗口，所以不在此列。
        """
        return (self._plan.execution.backend in ('reference','numpy') and self._step is None and self._driver is None
                and self._delta is None)

    def quiet_deadline(self):
        """按列驱动逐点重放在略过时间组之前询问：上一个条件点是否已经交给检测器，以及本规则接下来要等的时刻。

        参数: 无。返回: (能否略过, 检测器等待的截止int或None, 本规则的范围终点int)。
            第一项为False表示规则尚未开始、已经结束或失效，或还有条件点没有交给检测器，此时后两项为None。
        异常: 检测器已关闭或失败时的原错误。
        调用方据此保证：略过的时间组都早于截止（截止时刻要补一个条件点，由下一次before_group照常处理），
        并且不越过范围终点（越过终点的第一组要由before_group照常收尾）。
        """
        if (self._closed or self._closing or self._failed or self._finished or self._start is None
                or self._pending is not None):
            return False,None,None
        return True,self._detector.next_deadline_ns,self._end

    def column_carry(self):
        """借出按列生成条件点所需的检测器跨批事实。

        参数: 无。返回: (检测规则, 上一个条件点之后是否仍在TRUE区间内, 尚未确认的候选的确认截止或None,
            上一个条件点的连续状态码：0为TRUE、1为FALSE、2为UNKNOWN)。异常: 检测器已关闭或失败。
        两种检测器都用candidate_start表示“当前在TRUE区间内”；上一个连续状态NumPy检测器存状态码，
        参考检测器存Truth。
        """
        core=self._detector._detector
        previous=core.last_state if hasattr(core,'last_state') else (T.TRUE,T.FALSE,T.UNKNOWN).index(core.last_truth)
        return self._detector.rule,core.candidate_start is not None,self._detector.next_deadline_ns,int(previous)

    def seal_columns(self,end_ns):
        """按列驱动在交付最后一批条件点之前，把检测上界收为实际观测终点，与finish开头相同。

        参数: end_ns为必要来源的联合末端。返回: None。异常: 终点不在尚未交付的范围内时的原错误。
        """
        self._open()
        try:
            self._detector.set_observed_end(end_ns)
            self._end=end_ns
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def push_columns(self,columns,maximum_events,collector=None):
        """接收一批按列算好的条件点：更新条件概况，交给检测器，并按原顺序交付事件。

        参数: columns为TickColumns，内容与次序须与逐组处理生成的条件点相同；maximum_events为本批事件数上界；
            collector为None时事件立即交给本规则的事件消费者，为list时只按原顺序追加到其中，由调用方
            稍后调用deliver交付（多条规则、或事件指标要等稀疏的驱动点时，调用方要先排好各事件的先后）。
        返回: None。异常: 检测器或事件消费者原错；失败后只能关闭。
        """
        self._open()
        primary=None
        try:
            if not len(columns):
                return
            # 条件概况：终点只看点状态（EOF人为补出的UNKNOWN不算数据缺口），其余点看右侧状态和点状态。
            inner=~columns.terminal
            for code,name in ((0,'_seen_true'),(1,'_seen_false'),(2,'_seen_unknown')):
                if bool(((columns.states==code) & inner).any()) or bool((columns.points==code).any()):
                    setattr(self,name,True)
            if self._track_count:
                bits=int(np.bitwise_or.reduce(columns.diagnostic)) & int(Q.ESTIMATED)
                bits|=int(np.bitwise_or.reduce(columns.point_quality[columns.points==2],initial=0))
                bits|=int(np.bitwise_or.reduce(columns.quality[inner & (columns.states==2)],initial=0))
                self._count_quality|=Q(bits)
            self._batch=self._detector.push_columns(columns,maximum_events)
            events=self._batch.events
            self._event_count+=len(events)
            if collector is not None:
                collector.extend(events)
            else:
                for event in events:
                    self._consumer(event)
        except BaseException as error:
            primary=error
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise
        finally:
            event=events=None
            if self._batch is not None:
                try:
                    self._batch.close()
                    self._batch=None
                except BaseException as cleanup:
                    self._failed=True
                    if primary is None:
                        raise
                    primary.add_note('Cleaning up a rule output batch failed: '+type(cleanup).__name__)

    def deliver(self,event):
        """交付一个先前由push_columns收集起来的事件。参数: 本规则检测出的事件。返回: None。异常: 消费者原错。"""
        try:
            self._consumer(event)
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def finish_columns(self):
        """按列驱动在终点条件点已经交付之后封闭检测器，与finish末尾相同。

        参数: 无。返回: None。异常: 检测器未见终点等原错；失败后只能关闭。
        """
        self._open()
        try:
            self._batch=self._detector.finish()
            self._batch.close();self._batch=None
            self._finished=True
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def extend_observation(self, end_ns):
        """更新单遍读取已见的末端；最后条件组仍等待后继或EOF。参数: 实际末端。返回: None。异常: 回退。"""
        if not self._full_domain or self._finished:
            return
        self._end=end_ns
        if self._detector is not None:
            # 已暂存的条件点先按原终点推送，与逐点推送时的先后次序相同。
            self._flush_ticks()
            self._detector.extend_observed_end(end_ns)
        if self._alarm is not None:
            self._alarm._window=self._plan.dataset.domain

    def _open(self):
        """拒绝失效实例。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('The live rule is closed or failed')

    def _attach_time_cuts(self, clock: 'SourceClock') -> None:
        """换算条件里时间比较的切点（TIME-COND-01），交给含时间比较的每个条件。

        参数: clock (SourceClock): 规则time_source的记录时间。返回: None。
        异常: PlanValidationError为时间常量与来源不符（例如来源没有日期、文件没有报文）；条件已有切点时的ValueError。
        """
        from .time_cuts import rule_time_cuts
        request=self._request
        self._time_cuts=rule_time_cuts(request.time_comparisons,clock,f'rule {request.rule_id}')
        for expression in self._expressions:
            if expression._comparisons:
                expression.attach_time_cuts(self._time_cuts)

    @property
    def waits_for_first_record(self) -> bool:
        """规则的时间比较是否还要等time_source的第一条记录才能换算（信号表与内存来源：比较了elapsed，或时间是相对的）。

        参数: 无。返回: bool。异常: 无。
        """
        return self._time_cuts is None and bool(self._request.time_comparisons)

    def begin(self,observed_start,source_starts: 'dict | None' = None):
        """用实际观察起点建立检测器，空来源由父跳过。

        参数: observed_start实际首端。
            source_starts (dict | None): 各来源实际首端（来源名到纳秒）；只在waits_for_first_record为True时需要，
                用time_source的首端作信号表、内存来源elapsed的零点（TIME-COND-01）。
        返回: None。异常: 构造/范围错误附可清理owner；需要首端却没有时的PlanValidationError。
        """
        self._open()
        if self._start is not None:
            raise ValueError('The live rule cannot start twice')
        if self.waits_for_first_record:
            try:
                first=(source_starts or {}).get(self._request.time_source)
                if first is None:
                    from ..planning.checks import PlanValidationError
                    raise PlanValidationError(f'rule {self._request.rule_id}', f'source {self._request.time_source} has no records, '
                                              'so the time conditions of this rule have no start to count elapsed from')
                # 信号表与内存来源：第一条记录作elapsed的零点；绝对时间的还带上time.offset与time.timezone（B4）。
                from .time_cuts import records_source_clock
                source=next(item for item in self._plan.sources if item.name==self._request.time_source)
                self._attach_time_cuts(records_source_clock(source,first))
            except BaseException as error:
                self._failed=True
                error.record_rule_cleanup_owner=self
                raise
        start=max(observed_start,self._plan.dataset.domain.start_ns)
        if start>self._end:
            self._finished=True
            return
        request=self._request
        rule=TemporalRule(request.rule_id,self._plan.dataset.dataset_id,self._plan.dataset.session_id,
            request.temporal_rule_type,request.minimum_duration_ns or 0,request.emit_initial,request.window_duration_ns or 0,
            duration_comparison=request.duration_comparison)
        try:
            self._detector=BudgetedTemporalDetector(self._budget,rule,start,self._end,
                backend=self._plan.execution.backend,
                stability=replace(request.stability,track_duration=False) if self._alarm is not None else request.stability,
                start_end=request.start_end,transition=request.transition,
                record_clock=self._step is not None)
            self._start=start
        except BaseException as error:
            self._detector=getattr(error,'temporal_detector_cleanup_owner',None)
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def _snapshot(self,time_ns,actual,terminal=False):
        """收齐进出条件的点/右侧值，保一个必要组。参数: 实际时间/更新/EOF。返回: None。异常: 求值原错。"""
        ticks=[]
        deadlines=[]
        selected=self._state.get(self._driver) if self._driver else None
        is_driver=actual and selected is not None and selected.time_ns==time_ns
        for expression in self._expressions:
            if expression._has_where:
                evidence=self._required_aliases
                point,_=expression.evaluate_at(time_ns,continuous=False,unobserved=evidence)
                right,deadline=expression.evaluate_at(time_ns,unobserved=evidence if not terminal else None)
            else:
                # 无where时两次查询都不收集缺项；点值与右侧值仅在来源恰在此刻结束时不同。
                point,right,deadline=expression.evaluate_point_right(time_ns)
            if self._delta is not None:
                point,right=self._delta.update(time_ns,point,right,deadline,driver=is_driver)
                deadline=self._delta.next_deadline
            point_state=T.TRUE if point.valid and point.value else T.FALSE if point.valid else T.UNKNOWN
            right_state=T.TRUE if right.valid and right.value else T.FALSE if right.valid else T.UNKNOWN
            point_quality=Q.NONE if point.valid else point.quality
            quality=Q.NONE if right.valid else right.quality
            observed_end=any(self._ends.get(source)==time_ns for source in self.sources)
            if observed_end and expression._has_where:
                observed_end=expression.active_end_at(time_ns)
            real=self._delta is not None or (actual and expression.actual_update_at(time_ns))
            # 时间比较在这一刻变值（TIME-COND-01）也算条件的更新：切点是条件确实改变的明确证据，边沿可以落在切点上。
            # “实际中断”仍只按真实报文更新判定，切点上因信号过期而得的未知不算报文造成的中断。
            updated=real or (bool(expression._comparisons) and expression.time_change_at(time_ns))
            actual_unknown=real and not point.valid
            if actual_unknown and expression._has_where and self._delta is None:
                actual_unknown=expression.actual_unknown_at(time_ns,point)
            ticks.append(ConditionTick(time_ns,T.UNKNOWN if terminal else right_state,
                quality|Q.MISSING if terminal else quality,actual_update=updated,
                observation_end=observed_end,terminal=terminal,point_state=point_state,point_quality=point_quality,
                actual_unknown=actual_unknown,diagnostic_quality=point.quality|right.quality|
                (Q.ESTIMATED if point.partial or right.partial and not terminal else Q.NONE)))
            if deadline is not None:
                deadlines.append(deadline)
        advance=None
        is_driver=False
        if self._step is not None:
            selected=self._state.get(self._driver)
            is_driver=actual and selected is not None and selected.time_ns==time_ns
            advance=self._step if is_driver and self._last_driver is not None else 0
            if is_driver:
                self._last_driver=time_ns
        self._pending=(tuple(ticks),advance,is_driver)
        self._next_expiry=min(deadlines) if deadlines else None

    def _commit(self):
        """交付一个完整条件组和增量事件，消费失败不返回前缀。参数: 无。返回: None。异常: 原错。

        成批模式只记账并入队；_must_flush判定需要时再整批推送。
        """
        ticks,advance,driver=self._pending
        if self._batching:
            self._note_ticks(ticks)
            tick=ticks[0]
            previous,self._queue_states=self._queue_states,(tick.state,tick.point_state)
            self._queue.append(tick)
            if self._must_flush(tick,previous):
                self._flush_ticks()
            self._pending=None
            return
        self._batch=self._detector.push((ticks[0],),None if len(ticks)==1 else (ticks[1],),
            advances=None if advance is None else (advance,))
        events=self._batch.events
        if self._delta is not None and self._request.retrigger=='once':
            if self._delta_emitted:
                events=()
            elif events:
                self._delta_emitted=True
        self._note_ticks(ticks)
        self._event_count += len(events)
        primary=None
        try:
            if self._alarm is not None:
                state=T.UNKNOWN if ticks[0].terminal else self._detector._detector.state
                self._alarm.consume(ticks[0].time_ns,state)
            if self._step_consumer is not None:
                self._step_consumer(self._request.rule_id,ticks[0],events)
            for event in events:
                self._consumer(event)
        except BaseException as error:
            primary=error
            raise
        finally:
            event=ticks=None
            try:
                self._batch.close()
                self._batch=None
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Cleaning up a rule output batch failed: '+type(cleanup).__name__)
        self._pending=None

    def _must_flush(self,tick: ConditionTick,previous: tuple) -> bool:
        """判断刚入队的条件点之后是否必须推送整批。

        参数:
            tick (ConditionTick): 刚入队的条件点。
            previous (tuple[Truth, Truth]): 入队前最后一个点的(右侧状态, 点状态)。
        返回: bool。异常: 无。
        依据: 父对象每组都读取检测器的确认截止。检测器只在条件进入或离开TRUE、遇到观测终点、
            会话终点或真实未知时改变候选，因而改变截止；状态不变的点只会延续原候选。
            所以遇到这些点、或检测器已有待确认截止时立即推送，其余点可以暂存，
            暂存期间读到的截止与逐点推送时相同。
        """
        return (len(self._queue)>=_TICK_BATCH or tick.terminal or tick.observation_end or tick.actual_unknown
                or (tick.state,tick.point_state)!=previous or self._detector.next_deadline_ns is not None)

    def _flush_ticks(self) -> None:
        """把暂存条件点按原顺序一次推给检测器，并交付期间产生的事件。

        参数: 无。返回: None。异常: 检测器或事件消费者原错；批清理失败附在原错上。
        """
        if not self._queue:
            return
        ticks=tuple(self._queue)
        self._queue.clear()
        self._batch=self._detector.push(ticks)
        events=self._batch.events
        self._event_count += len(events)
        primary=None
        try:
            for event in events:
                self._consumer(event)
        except BaseException as error:
            primary=error
            raise
        finally:
            event=ticks=None
            try:
                self._batch.close()
                self._batch=None
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Cleaning up a rule output batch failed: '+type(cleanup).__name__)

    def _note_ticks(self,ticks: tuple) -> None:
        """更新本规则的条件概况与计数质量，不推进检测器。

        参数:
            ticks (tuple[ConditionTick, ...]): 本组的条件点，单条件规则只有一个。
        返回: None。异常: 无。
        """
        # 真实末点可以说明当时条件，但EOF人为补出的UNKNOWN不算数据缺口。
        tick=ticks[0]
        truths=(tick.point_state,) if tick.terminal else (tick.state,tick.point_state)
        self._seen_true |= T.TRUE in truths
        if self._track_count:
            for item in ticks:
                self._count_quality |= item.diagnostic_quality & Q.ESTIMATED
            for item in ticks:
                if item.point_state == T.UNKNOWN:
                    self._count_quality |= item.point_quality
                if not item.terminal and item.state == T.UNKNOWN:
                    self._count_quality |= item.quality
        self._seen_false |= T.FALSE in truths
        self._seen_unknown |= any(T.UNKNOWN in ((item.point_state,) if item.terminal
                                  else (item.state,item.point_state)) for item in ticks)

    def _drain_before(self,time_ns):
        """只推进已经由后续观测证明存在的区间。参数: 下个实际边界。返回: None。异常: 原推进错。"""
        if self._pending is None and self._detector._detector.last_time is None and not self._queue and self._start<time_ns:
            self._snapshot(self._start,False)
        while True:
            if self._pending is not None:
                if self._pending[0][0].time_ns>=time_ns:
                    return
                self._commit()
            next_times=[value for value in (self._next_expiry,self._detector.next_deadline_ns) if value is not None]
            if not next_times or min(next_times)>=time_ns:
                return
            self._snapshot(min(next_times),False)

    def before_group(self,time_ns):
        """父提交新组前处理旧状态上的TTL和实际等待。参数: 新组时间。返回: None。异常: 原错。"""
        self._open()
        if self._finished or self._start is None or time_ns<self._start:
            return
        try:
            if time_ns>self._end:
                self.finish(self._end)
            else:
                self._drain_before(time_ns)
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def after_group(self,time_ns):
        """父原子提交后保存新条件组；实际终点在同刻更新之后结算。

        参数: 新组时间。返回: None。异常: 原求值/事件错误，失败只能关闭。
        """
        self._open()
        if self._finished or self._start is None or time_ns<self._start:
            return
        try:
            terminal=time_ns==self._end and not self._full_domain
            self._snapshot(time_ns,True,terminal=terminal)
            if terminal:
                self._commit()
                self._batch=self._detector.finish()
                self._batch.close();self._batch=None
                self._finished=True
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def clock_group(self,group):
        """待定旧条件已经交付后，接收报警累计所需的完整驱动对。

        参数: 新的真实同刻组。返回: None。异常: 累计顺序/预算错误。
        不改变事件坐标，也不把请求域外样本算入报警；只借它们确定裁剪分母。
        """
        if self._alarm is not None and self._step is not None and any(s.name==self._driver for s in group.samples):
            self._alarm.driver(group.time_ns)

    def finish(self,observed_end):
        """所有必要来源EOF后按真实末端封口，不外推到请求结束。

        参数: observed_end必要来源联合末端。返回: None。异常: 原错，未完成不发布结果。
        """
        self._open()
        if self._finished or self._start is None:
            return
        try:
            end=min(observed_end,self._end)
            if end<self._start:
                self._finished=True
                return
            # 暂存点先按原终点推送，再收紧终点，次序与逐点推送相同。
            self._flush_ticks()
            self._detector.set_observed_end(end)
            self._end=end
            self._drain_before(end)
            if self._pending is not None and self._pending[0][0].time_ns==end:
                ticks,advance,driver=self._pending
                self._pending=(tuple(replace(t,terminal=True,state=T.UNKNOWN,quality=t.quality|Q.MISSING) for t in ticks),advance,driver)
            else:
                self._snapshot(end,False,terminal=True)
            self._commit()
            self._batch=self._detector.finish()
            self._batch.close();self._batch=None
            self._finished=True
        except BaseException as error:
            self._failed=True
            error.record_rule_cleanup_owner=self
            raise

    def outcome(self):
        """冻结规则结果原因，不读取输入。参数: 无。返回: RuleOutcome。异常: 未完成或已关闭。

        有事件时始终保留计数；缺信号和UNKNOWN不被解释成条件为假。
        """
        self._open()
        if not self._finished and self._start is not None:
            raise ValueError('The rule has not finished; no result summary yet')
        from ..results.analysis_outcome import RuleOutcome
        # 无观测只报告实际求值需要且一直没有观测的别名。静态绑定仍校验两个分支。
        missing=tuple(name for name in self._request.dependencies if self._state.get(name) is None
                      and (self._start is None or name in self._required_aliases))
        spec=self._request.transition
        no_data=spec is not None and (spec.from_no_data is not None or spec.to_no_data is not None)
        # 已产生的事件与未观测/未知事实并存；无事件时才用数据充分性解释原因。
        if self._event_count:
            status='events_found'
        elif self._start is None or missing:
            status='no_observation'
        elif getattr(self._detector._detector,'unconfirmed',False) or self._seen_unknown and not no_data:
            # 跳转规则在记录结束时还有一次跳转没等到保持够，同样属于数据不足以判断。
            # 有无报文一侧的跳转规则把“过期”当作已知状态，条件出现未知不说明数据不足。
            status='insufficient_data'
        elif self._request.rule_type=='condition_duration' and self._seen_true:
            status='duration_not_met'
        elif not self._seen_true:
            status='condition_not_met'
        else:
            status='no_event'
        return RuleOutcome(self._request.rule_id,status,self._event_count,self._seen_unknown,missing)

    @property
    def transition_times(self):
        """给出结果表为跳转规则补写时刻所需的两个时间差。

        参数: 无。返回: 不是跳转规则时为None；否则为(规则名, 跳转时刻晚于事件开始的纳秒数, 结果是否为一段,
            是否检测掉线, 最后一次更新早于跳转时刻的纳秒数或None)。最后一项由检测器在第一次掉线时量出，
            就是该信号的有效期；没有发生过掉线时为None。
        异常: 规则已关闭时的原错误。只读规则参数与检测器已有状态，不读取输入。
        """
        self._open()
        spec=self._request.transition
        if spec is None:
            return None
        gap=None if self._start is None else getattr(self._detector._detector,'no_data_gap_ns',None)
        return self._request.rule_id,spec.from_minimum_ns,spec.segment,spec.to_no_data is not None,gap

    def time_condition_notes(self) -> tuple:
        """写出条件里每个时间比较实际换算到的分析时间（TIME-COND-01），供run的摘要与运行清单使用。

        参数: 无。返回: 英文说明的tuple，每个比较一行；规则没有时间比较时为空tuple。
        异常: 规则已关闭时的原错误。
        写法: time与elapsed写出切点，例如“base: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis”，切点在数据之前或之后时注明；
            time_of_day写出写下的时刻在数据范围内每天出现的分析时间（午夜的复位不算）：恰好一次写“(once within the data)”，
            两到四次写“(N times within the data)”，多于四次只写前四个并注明“(the first 4 times within the data)”；
            一次也没有写“does not occur within the data”；规则没有数据、比较恒真或恒假时另有说明。
            程序输出用平实英文，不用手册术语cut。秒数与结果表相同，是分析时间轴上的秒。
        """
        self._open()
        if self._time_cuts is None:
            return ()
        from ..can_convert_ranges import format_record
        from .time_cuts import DailyCuts
        lines = []
        for comparison, cuts in self._time_cuts.by_comparison.items():
            head = f'{self._request.rule_id}: {comparison.kind} {comparison.symbol} {comparison.text}' + (' s' if comparison.kind == 'elapsed' else '')
            if type(cuts) is DailyCuts:
                # 恒真（例如>= "00:00"）或恒假（例如< "00:00"）的比较没有切点，与数据无关，先说明。
                if cuts.constant is not None:
                    lines.append(head + (' -> true all day, so it limits nothing' if cuts.constant else ' -> never true'))
                    continue
                if self._start is None:
                    lines.append(head + ' -> no data, so it was not converted')
                    continue
                # 写下的时刻：>=、>每天由假变真的那一刻，<、<=每天由真变假的那一刻；午夜的复位不是写下的时刻，不列。
                # 多取一个（最多5个），用来判断是否多于四次。
                written = comparison.operator in ('ge', 'gt')
                found = [moment for moment, value in cuts.cuts(self._start, self._end + 1) if value is written][:5]
                if not found:
                    lines.append(head + ' -> does not occur within the data')
                    continue
                shown = ', '.join(format_record(moment, 'seconds') + ' s' for moment in found[:4])
                count = ('once within the data' if len(found) == 1 else f'{len(found)} times within the data' if len(found) <= 4
                         else 'the first 4 times within the data')
                lines.append(head + f' -> {shown} on the analysis time axis ({count})')
                continue
            where = ''
            if self._start is not None and cuts.cut_ns < self._start:
                where = ' (before the data starts)'
            elif self._start is not None and cuts.cut_ns > self._end:
                where = ' (after the data ends)'
            lines.append(head + f' -> {format_record(cuts.cut_ns, "seconds")} s on the analysis time axis{where}')
        return tuple(lines)

    def count_evidence(self, domain):
        """判定规则实际观测是否覆盖整个目标会话，保留发现是否完整的证据。

        参数: domain为最终会话域；None表示没有声明dataset.domain。返回: 已观测、至少部分可判定、完整、质量位。
        异常: 规则尚未结束或已关闭时沿outcome检查传播。
        没有声明分析范围时，以实际观测的首末时刻作为请求范围（FIX-RIGID-02/B1，用户批准）：观测到即覆盖请求；
        期间出现未知、有未观测信号或估计质量时仍不完整。原来此时恒判为不完整，汇总总量因此一律“总体不完整”。
        """
        outcome = self.outcome()
        observed = self._start is not None and outcome.status != 'no_observation'
        known = self._seen_true or self._seen_false
        # 已确认的末点可以产生点事件；显式请求域超出来源实际首末时仍有缺口。
        covers_request = observed and (domain is None
                                       or self._start <= domain.start_ns and self._end >= domain.end_ns)
        complete = covers_request and not self._seen_unknown and not outcome.unobserved_signals and not self._count_quality & Q.ESTIMATED
        quality = self._count_quality
        if not covers_request or outcome.unobserved_signals:
            quality |= Q.MISSING
        return observed, known, complete, quality

    @property
    def duration_result(self):
        """借出明确请求的最终累计；空来源返回无观测。参数: 无。返回: tuple或None。异常: 未完成错误。"""
        if self._alarm is None:
            return None
        if not self._finished and self._start is not None:
            raise ValueError('The alarm has not finished')
        return self._alarm.finish()

    @property
    def closed(self):
        """返回资源关闭状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """释放自有批、表达式和检测器，保留失败槽供重试。参数: 无。返回: None。异常: 原关闭错。"""
        if self._closed:
            return
        self._closing=True
        for slot in ('_batch','_pending_owner','_detector','_alarm','_delta'):
            owner=getattr(self,slot)
            if owner is not None:
                owner.close()
                setattr(self,slot,None)
        for index,owner in enumerate(self._expressions):
            if owner is not None:
                owner.close();self._expressions[index]=None
        self._pending=self._consumer=self._step_consumer=self._state=self._plan=self._ends=self._required_aliases=None
        self._queue=[]
        _release_owned_ram(self,self._fixed_cost,'_fixed_cost')
        self._closed=True
