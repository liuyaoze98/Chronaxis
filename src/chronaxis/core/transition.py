"""检测从一个状态严格跳到另一个状态，并可要求跳转前后各保持一段时间。

输入是同一会话中按时间严格递增、同刻成对的两组ConditionTick：起始条件与目标条件。
“处于起始状态”指起始条件为真且目标条件为假；“跳转时刻”是目标条件由假变真的那一刻，
并且紧挨着的前一段时间处于起始状态。中间出现过别的情况（两个条件都不成立、
任一条件未知）就不算；因此信号过期后再恢复不算跳转。
两个保持时长都为0时输出点事件；否则输出一段[跳转时刻-前, 跳转时刻+后)的活动。
这是有界的有序状态转换，不读取来源、不保留全量历史，两套计算后端共用同一实现。
"""

from dataclasses import dataclass

from .temporal import ConditionTick, TemporalRule, make_event
from .temporal_reference import require_batch, require_detector
from .types import QualityFlag as Q, Truth as T
from ..timebase.conversion import require_int64_ns


@dataclass(frozen=True)
class TransitionSpec:
    """保存跳转规则的两个最短保持时长，以及哪一侧的状态是“无报文”。

    两个时长都是非负纳秒，0表示不设门槛。from_no_data、to_no_data是信号名称或None：
    填了名称的一侧，状态不是用户写的条件，而是“这个信号过了有效期还没有新的更新”。
    两侧不能同时是无报文。对象不可变，只保存配置，不保存检测状态。
    """

    from_minimum_ns: int = 0  # 跳转前起始状态至少连续保持的纳秒数。
    to_minimum_ns: int = 0  # 跳转后目标状态至少连续保持的纳秒数。
    from_no_data: str | None = None  # 起始状态为“无报文”时的信号名称。
    to_no_data: str | None = None  # 目标状态为“无报文”时的信号名称。

    def __post_init__(self):
        """检查时长非负、无报文至多一侧。参数: 无。返回: None。异常: 类型或取值错误。"""
        for field in ('from_minimum_ns', 'to_minimum_ns'):
            value = require_int64_ns(getattr(self, field), field)
            if value < 0:
                raise ValueError('The transition hold durations cannot be negative')
            object.__setattr__(self, field, value)
        for field in ('from_no_data', 'to_no_data'):
            value = getattr(self, field)
            if value is not None and (type(value) is not str or not value):
                raise TypeError('A no-data side of a transition names one signal')
        if self.from_no_data is not None and self.to_no_data is not None:
            raise ValueError('A transition cannot have no-data on both sides')

    @property
    def segment(self) -> bool:
        """结果是不是一段。参数: 无。返回: 任一保持时长大于0时为True，否则结果是一个时刻。异常: 无。"""
        return self.from_minimum_ns > 0 or self.to_minimum_ns > 0


def _side(tick: ConditionTick, no_data: bool) -> tuple[T, T]:
    """把一侧的条件点读成“这一侧的状态是否成立”。

    参数: tick为这一侧的条件点；no_data为True时该侧是“无报文”，tick来自信号的有值条件（有值为真，没有值为未知）。
    返回: (这一刻的状态, 从这一刻到下一刻的状态)。普通一侧原样返回条件点的两个状态。
        无报文一侧：信号有值时为假；因为过了有效期而没有值时为真；其余没有值的情况
        （从未有过观测、观测已结束、这一刻来的更新本身无效）都是未知。
    异常: 无。
    """
    if not no_data:
        return tick.point_state, tick.state

    def missing(state: T, quality: Q, real_update: bool) -> T:
        """单个状态的换算。参数: state为有值条件的状态；quality为未知的原因；real_update为未知是否由这次实际更新造成。返回: 无报文是否成立。异常: 无。"""
        if state is not T.UNKNOWN:
            return T.FALSE
        # 只有“过期”这一个原因才算无报文；掺有缺观测或取值无效的原因时说不清，按未知。
        return T.TRUE if quality == Q.STALE and not real_update else T.UNKNOWN

    point = missing(tick.point_state, tick.point_quality, tick.actual_unknown)
    # 会话终点与来源观测结束之后没有证据说明报文断了，右侧状态一律未知。
    right = (T.UNKNOWN if tick.terminal or tick.observation_end
             else missing(tick.state, tick.quality, tick.actual_unknown))
    return point, right


class TransitionDetector:
    """为单条跳转规则保存“起始状态从何时起一直成立”和至多一次待确认的跳转；批次边界不重置。

    每个时间组同时收到起始、目标两路条件点。处理次序固定：先结算到期的待确认跳转，
    再判断这一刻是否发生新的跳转，最后更新起始状态的保持起点。
    结果在写出时全部时间都已确定：点事件或状态为closed的活动；不满足条件时不写任何事件。
    unconfirmed记录“记录结束时还有一次跳转没等到保持够”，供运行摘要说明观测不足。
    source_refs在构造时固定，输出可drain移交，未移交事件才留在实例中。
    """

    def __init__(self, rule: TemporalRule, start_ns: int, end_ns: int, spec: TransitionSpec, source_refs: tuple = (), *,
                 backend: str = 'reference', record_clock: bool = False):
        """建立独立的跳转状态。

        参数: rule为TemporalRule，结果是时刻时类型须为rising_edge，是一段时须为门槛0的condition_duration；
            start_ns为会话域的起点纳秒；end_ns为会话域的终点纳秒；spec为TransitionSpec；source_refs为真实依赖引用；
            backend只接受reference/numpy（状态算法没有数值后端分叉）；record_clock必须为False。
        返回: None；初始化实例状态。异常: 规则、范围或参数错误。
        """
        require_detector(rule, start_ns, end_ns, source_refs)
        expected = 'condition_duration' if isinstance(spec, TransitionSpec) and spec.segment else 'rising_edge'
        if not isinstance(spec, TransitionSpec) or rule.rule_type != expected or rule.minimum_duration_ns != 0:
            raise ValueError('transition needs a TransitionSpec and an output rule that matches its result shape')
        if backend not in ('reference', 'numpy'):
            raise ValueError('The transition backend must be reference or numpy')
        # 保持时长这一版只按实际时间计；计划检查已拒绝其他时间依据，这里不悄悄改变含义。
        if record_clock is not False:
            raise ValueError('transition counts its hold durations in recorded time only')
        self.record_clock = False
        self.rule, self.spec, self.source_refs = rule, spec, source_refs
        self.start_ns, self.end_ns = int(start_ns), int(end_ns)
        # 起始状态从这一刻起一直成立；None表示上一段不处于起始状态。
        self.held_since = None
        # 待确认的跳转：(跳转时刻, 结果起点, 诊断)；只有to_minimum_ns大于0时使用。
        self.pending = None
        self.unconfirmed = False
        # 目标状态是无报文时：信号最近一次有值的更新时刻，以及第一次掉线时量出的“判定时刻减最后一次更新”（即有效期）。
        self.last_present_ns = None
        self.no_data_gap_ns = None
        self.last_time, self.ended, self.finished = None, False, False
        self.events = []

    @property
    def next_deadline_ns(self) -> int | None:
        """待确认跳转的保持到期时刻，供时间线在没有新更新时也推进到这一刻。

        参数: 无。返回: 域内的到期纳秒；没有待确认跳转或到期在会话终点之后时为None。异常: 无。
        """
        if self.pending is None:
            return None
        deadline = self.pending[0] + self.spec.to_minimum_ns
        return deadline if deadline <= self.end_ns else None

    def _emit(self, jump_ns: int, start_ns: int, diagnostic: Q) -> None:
        """写出一次已经满足全部条件的跳转。

        参数: jump_ns为跳转时刻；start_ns为结果起点（跳转时刻减前面的保持时长）；diagnostic为依赖诊断。
        返回: None。结果是时刻时写点事件；是一段时写[起点, 跳转时刻+后面的保持时长)，开始与确认同为起点。
        异常: 事件结构错误原样传播。
        """
        if not self.spec.segment:
            self.events.append(make_event(self.rule, jump_ns, jump_ns, None, 'point', Q.NONE, diagnostic,
                                          self.source_refs, trigger='rising_edge'))
            return
        self.events.append(make_event(self.rule, start_ns, start_ns, jump_ns + self.spec.to_minimum_ns,
                                      'closed', Q.NONE, diagnostic, self.source_refs))

    def _advance(self, start: ConditionTick, target: ConditionTick) -> None:
        """推进一个完整时间组。

        参数: start为这一刻的起始条件点；target为同一时刻的目标条件点。返回: None。异常: 输出构造错误。
        边界: 保持时长都是“至少”，到期时刻恰好等于当前时刻时先确认、再看这一刻的状态；
            会话终点不能证明之后还保持，终点处未到期的待确认跳转作废并记为观测不足。
        """
        time_ns = int(start.time_ns)
        from_point, from_right = _side(start, self.spec.from_no_data is not None)
        to_point, to_right = _side(target, self.spec.to_no_data is not None)
        if self.spec.to_no_data is not None and target.actual_update and to_point is T.FALSE:
            self.last_present_ns = time_ns
        # 一、结算待确认的跳转：此前各组都已核对目标状态未中断，到期即满足。
        if self.pending is not None:
            jump_ns, begin_ns, diagnostic = self.pending
            if jump_ns + self.spec.to_minimum_ns <= time_ns:
                self._emit(jump_ns, begin_ns, diagnostic)
                self.pending = None
            elif to_point is not T.TRUE or to_right is not T.TRUE:
                # 保持期间目标状态不成立或判断不出来：这次跳转不算。
                # 这一刻目标状态仍成立、只是观测到此为止的，另记观测不足。
                self.unconfirmed |= to_point is T.TRUE and (start.terminal or target.observation_end)
                self.pending = None
        # 二、判断新的跳转：上一段处于起始状态，这一刻目标状态成立。
        # 普通目标条件须由实际更新变真；无报文则是在没有更新的到期时刻成立。
        arrived = (to_point is T.TRUE and
                   (not target.actual_update if self.spec.to_no_data is not None else target.actual_update))
        if (arrived and self.pending is None and self.held_since is not None
                and time_ns - self.held_since >= self.spec.from_minimum_ns):
            begin_ns = time_ns - self.spec.from_minimum_ns
            diagnostic = start.diagnostic_quality | target.diagnostic_quality
            if self.spec.to_no_data is not None and self.no_data_gap_ns is None and self.last_present_ns is not None:
                self.no_data_gap_ns = time_ns - self.last_present_ns
            if self.spec.to_minimum_ns == 0:
                self._emit(time_ns, begin_ns, diagnostic)
            elif to_right is T.TRUE and not start.terminal:
                self.pending = (time_ns, begin_ns, diagnostic)
            else:
                # 这一刻刚到目标状态就结束观测：保持时长无从核对。
                self.unconfirmed |= start.terminal or target.observation_end
        # 三、更新起始状态的保持起点：起始一侧成立且目标一侧不成立才算处于起始状态。
        # 起始一侧是无报文时，目标条件通常引用同一个信号而无法判断，此时只要求它不为真。
        target_clear = to_right is not T.TRUE if self.spec.from_no_data is not None else to_right is T.FALSE
        if from_right is T.TRUE and target_clear and not start.terminal:
            if self.held_since is None:
                self.held_since = time_ns
        else:
            self.held_since = None

    def push(self, ticks: tuple, end_ticks: tuple, *, advances: tuple | None = None) -> tuple:
        """消费同域、同刻、完整的起始/目标条件批。

        参数: ticks为起始条件的ConditionTick tuple，可以为空；end_ticks为目标条件的ConditionTick tuple，须与ticks逐个同刻；
            advances是按周期计时的规则才用的增量，这条规则只按实际时间计，必须为None。
        返回: 本批新增Event tuple；同时保留到drain。异常: 协议、排序或结束后推进错误；输入失败不排序或补齐。
        """
        if self.finished:
            raise ValueError('The transition detector has finished')
        if advances is not None:
            raise ValueError('transition does not take period advances')
        require_batch(ticks, self.start_ns, self.end_ns, self.last_time, self.ended)
        require_batch(end_ticks, self.start_ns, self.end_ns, self.last_time, self.ended)
        if len(ticks) != len(end_ticks) or any(a.time_ns != b.time_ns for a, b in zip(ticks, end_ticks)):
            raise ValueError('Both transition conditions must be evaluated in the same complete time groups')
        first = len(self.events)
        for start, target in zip(ticks, end_ticks):
            self._advance(start, target)
            self.last_time, self.ended = int(start.time_ns), start.terminal
        return tuple(self.events[first:])

    def drain_events(self) -> tuple:
        """转交当前输出，不清跳转状态。参数: 无。返回: Event tuple。异常: 分配错误。"""
        result = tuple(self.events)
        self.events.clear()
        return result

    def finish(self) -> tuple:
        """仅在已收到真实末组后封闭。参数: 无。返回: 未移交Event tuple。异常: 协议错误。"""
        if self.finished or not self.ended:
            raise ValueError('transition needs one finish after the real terminal')
        self.finished = True
        return tuple(self.events)
