"""PERF-COL-01/D8：略过“与上一个完全相同的条件点”，各逐点对象的输出和状态不变。

按列驱动逐点重放（column_session.ColumnSession._advance_replay）不把条件点与上一个完全相同的时间组交给规则。
依据是各个逐点对象共有的一条性质：一个条件点如果与上一个完全相同，时间又早于对象正在等待的截止，
把它交进去不会产生事件，也不会改变对象的状态，只是让对象记下一个新的“上一个点的时间”；所以只要保留
每段不变区间的最后一个点，后面的处理就与逐点交入完全一样。
本文件直接在逐点对象上检查这条性质，不经过读取、求值和规则时间线：
1. 用固定的随机种子生成很多串条件点：有大段不变的区间，也有真、假、几种原因的未知之间的切换，
   当前点与右侧取值偶尔不同，来源偶尔恰在某一点结束；
2. 同一串条件点交给两份对象：一份逐点全部交入，另一份照重放的做法略过一部分（见QuietTickTests.follow）；
3. 每交入一个点之后两份对象的状态相同、产生的事件相同，被略过的点在逐点交入的那一份里没有产生事件。
被检查的对象：参考检测器与NumPy检测器（持续条件、上升沿、下降沿、start_only）、防抖、迟滞、开始结束、
序列检测器、报警时长。整份计划上的对照见test_column_replay与test_column_rules。
"""
import random
import unittest

from chronaxis.core.models import Interval
from chronaxis.core.sequence import SequenceRule, SequenceTick
from chronaxis.core.sequence_reference import SequenceDetector
from chronaxis.core.stability import StabilityDetector, StabilitySpec
from chronaxis.core.start_end import StartEndDetector, StartEndSpec
from chronaxis.core.temporal import ConditionTick, TemporalRule, make_event
from chronaxis.core.temporal_numpy import NumpyTemporalDetector
from chronaxis.core.temporal_reference import ReferenceTemporalDetector
from chronaxis.core.types import QualityFlag as Q, Truth as T
from chronaxis.execution.record_alarm_duration import RecordAlarmDuration
from chronaxis.results.budget import ResourceBudget

# 一个条件在某一时刻可能的取值：真、假，或带原因的未知。
VALUES = (T.TRUE, T.FALSE, T.TRUE, T.FALSE, Q.MISSING, Q.STALE, Q.STALE | Q.NONFINITE)
# 每种对象、每种参数生成多少串条件点。
ROUNDS = 120
# 与上一个点比较的字段；“是否实际更新”只在状态未知时比较（见repeats）。
COMPARED = ('state', 'quality', 'point_state', 'point_quality', 'diagnostic_quality', 'observation_end', 'terminal',
            'actual_unknown')


def repeats(previous, current):
    """一组条件点是否与上一组完全相同（略过它不改变逐点对象的状态）。

    参数: previous、current为同一条规则在相邻两个时间组的条件点tuple（防抖一个；迟滞、开始结束两个，
        缺少的那个记为None）。
    返回: bool。异常: 无。
    每个条件点都要满足：不是终点、不在来源末端；当前点与右侧的状态和原因相同；状态、各原因位、
    “实际更新导致未知”与上一个相同；状态未知时“是否实际更新”也与上一个相同。
    状态已知时不比较“是否实际更新”：这个标志只在状态发生变化的那个点上起作用。
    """
    for before, tick in zip(previous, current):
        if tick is None or before is None:
            if tick is not before:
                return False
            continue
        if (tick.terminal or tick.observation_end or tick.point_state is not tick.state
                or tick.point_quality != tick.quality):
            return False
        if any(getattr(tick, name) != getattr(before, name) for name in COMPARED):
            return False
        if tick.state is T.UNKNOWN and tick.actual_update != before.actual_update:
            return False
    return True


def tick(time_ns, point, right, actual, *, closing=False, terminal=False):
    """由“当前点取值、右侧取值、依赖是否真实更新”生成一个条件点，做法同规则时间线。

    参数: time_ns为时刻；point、right为Truth（已知）或QualityFlag（未知及其原因）；actual为依赖是否真实更新；
        closing为来源是否恰在此刻结束；terminal为是否会话终点。
    返回: ConditionTick。异常: 条件点自身的校验错误。
    """
    point_state, point_quality = (point, Q.NONE) if isinstance(point, T) else (T.UNKNOWN, point)
    state, quality = (right, Q.NONE) if isinstance(right, T) else (T.UNKNOWN, right)
    return ConditionTick(time_ns, T.UNKNOWN if terminal else state, quality | Q.MISSING if terminal else quality,
                         actual_update=actual, observation_end=closing, terminal=terminal, point_state=point_state,
                         point_quality=point_quality, actual_unknown=actual and point_state is T.UNKNOWN,
                         diagnostic_quality=point_quality | quality)


def change(rng):
    """随机取一个条件的“当前点取值、右侧取值、是否真实更新”；多数时候当前点与右侧相同。

    参数: rng为random.Random。返回: (点取值, 右侧取值, bool)。异常: 无。
    """
    right = rng.choice(VALUES)
    return (right if rng.random() < 0.85 else rng.choice(VALUES)), right, rng.random() < 0.7


def exclusive(current):
    """迟滞不允许进入与退出条件同时成立：同时为真时把退出条件改成假。

    参数: current为(进入条件取值, 退出条件取值)。返回: 同形tuple。异常: 无。
    """
    (enter_point, enter_right, enter_actual), (exit_point, exit_right, exit_actual) = current
    if enter_point is T.TRUE and exit_point is T.TRUE:
        exit_point = T.FALSE
    if enter_right is T.TRUE and exit_right is T.TRUE:
        exit_right = T.FALSE
    return (enter_point, enter_right, enter_actual), (exit_point, exit_right, exit_actual)


def condition_ticks(rng, end, width, adjust=None):
    """生成一串条件点：首点在0，末点在end并且是会话终点，中间大段不变、偶尔变化。

    参数: rng为random.Random；end为会话终点；width为每个时刻的条件个数（1或2）；
        adjust为可选的取值修正函数（迟滞用exclusive）。
    返回: list，每项为同一时刻各条件的ConditionTick tuple。异常: 无。
    不变的区间里“是否真实更新”仍随机变化：状态已知时它不影响“完全相同”，状态未知时会打断不变区间。
    """
    times = [0] + sorted(rng.sample(range(1, end), rng.randint(10, 70)))
    found, current = [], None
    for time_ns in times:
        if current is None or rng.random() < 0.25:
            current = tuple(change(rng) for _ in range(width))
            if adjust is not None:
                current = adjust(current)
        else:
            current = tuple((right, right, rng.random() < 0.5) for _, right, _ in current)
        closing = rng.random() < 0.03
        found.append(tuple(tick(time_ns, point, right, actual, closing=closing) for point, right, actual in current))
    last = tuple(change(rng) for _ in range(width))
    if adjust is not None:
        last = adjust(last)
    found.append(tuple(tick(end, point, right, actual, closing=True, terminal=True) for point, right, actual in last))
    return found


def plain(target):
    """取一个逐点对象的全部标量状态，内含的检测器一并展开。

    参数: target为检测器对象。返回: dict。异常: 无。
    事件列表、规则声明、来源引用不是状态，不取。
    """
    found = {}
    for name, value in vars(target).items():
        if value is None or isinstance(value, (bool, int, float, str, T)):
            found[name] = value
        elif isinstance(value, (ReferenceTemporalDetector, NumpyTemporalDetector)):
            found[name] = plain(value)
    return found


class Core:
    """把参考检测器或NumPy检测器包成follow使用的四个动作。"""

    def __init__(self, kind, rule, end):
        """参数: kind为检测器类；rule为TemporalRule；end为会话终点。返回: None。异常: 检测器的构造错误。"""
        self.detector = kind(rule, 0, end, ())

    def push(self, item):
        """交入一个时刻的条件点并取走新事件。参数: item为一个条件点的tuple。返回: 事件tuple。异常: 检测器的原错误。"""
        self.detector.push((item[0],))
        return self.detector.drain_events()

    def deadline(self):
        """对象正在等待的截止。参数: 无。返回: int或None。异常: 无。"""
        return self.detector.next_deadline_ns

    def state(self):
        """对象的全部标量状态。参数: 无。返回: dict。异常: 无。"""
        return plain(self.detector)

    def finish(self):
        """会话结束。参数: 无。返回: 尚未取走的事件。异常: 检测器的原错误。"""
        return self.detector.finish()


class Stable(Core):
    """防抖（只给进入条件）或迟滞（进入、退出两个条件）。"""

    def __init__(self, rule, end, spec, backend):
        """参数: rule为零时长的持续规则；end为会话终点；spec为StabilitySpec；backend为reference或numpy。
        返回: None。异常: 检测器的构造错误。"""
        self.detector = StabilityDetector(rule, 0, end, spec, (), backend=backend)

    def push(self, item):
        """交入一个时刻的进入（和退出）条件点并取走新事件。参数: item为一个或两个条件点的tuple。
        返回: 事件tuple。异常: 检测器的原错误。"""
        self.detector.push((item[0],), (item[1],) if len(item) > 1 else None)
        return self.detector.drain_events()


class Spanning(Core):
    """开始结束检测器：开始条件与结束条件各一个条件点。"""

    def __init__(self, rule, end, spec, backend):
        """参数: rule为零时长的持续规则；end为会话终点；spec为StartEndSpec；backend为reference或numpy。
        返回: None。异常: 检测器的构造错误。"""
        self.detector = StartEndDetector(rule, 0, end, spec, (), backend=backend)

    def push(self, item):
        """交入一个时刻的开始、结束条件点并取走新事件。参数: item为两个条件点的tuple。返回: 事件tuple。
        异常: 检测器的原错误。"""
        self.detector.push((item[0],), (item[1],))
        return self.detector.drain_events()


class Pairing:
    """序列检测器：每个时刻一个SequenceTick（响应条件的条件点，加这一刻的请求与响应事件）。"""

    def __init__(self, rule, end):
        """参数: rule为SequenceRule；end为会话终点。返回: None。异常: 检测器的构造错误。"""
        self.detector = SequenceDetector(rule, 0, end)

    def push(self, item):
        """交入一个时刻并取回新确定的结果。参数: item为SequenceTick。返回: 结果tuple。异常: 检测器的原错误。"""
        return self.detector.push((item,))

    def deadline(self):
        """最早一个等待中的请求的截止。参数: 无。返回: int或None。异常: 无。"""
        return self.detector.next_deadline_ns

    def state(self):
        """等待中的请求及其截止、当前的未知原因、已处理到的时刻。参数: 无。返回: tuple。异常: 无。

        各种未知原因出现过的次数不在其内：每处理一个未知的点它就加一，略过点之后数值不同；
        结果只看一个请求等待期间它有没有增加，这由结果行相同来检查。
        """
        detector = self.detector
        return (tuple((event.event_id, deadline) for event, _, deadline in detector._pending), detector._quality,
                detector._cursor, detector._last_time, detector._ended)

    def finish(self):
        """会话结束。参数: 无。返回: None。异常: 检测器的原错误。"""
        return self.detector.finish()


class QuietTickTests(unittest.TestCase):
    """各逐点对象：逐点全部交入，与略过“和上一个完全相同”的点，事件与状态相同。"""

    def follow(self, make, items, rng, *, same=repeats, when=lambda item: item[0].time_ns):
        """同一串条件点分别“全部交入”和“照重放的做法略过一部分”交给两份对象，要求事件与状态处处相同。

        参数: make为建立对象的函数（返回带push、deadline、state、finish的包装）；items为各时刻的条件点；
            rng决定每次略过到哪里；same(上一项, 当前项)判断是否完全相同；when(项)取时刻。
        返回: 被略过的点数。异常: 断言失败。
        略过的做法与ColumnSession._advance_replay相同：上一个点刚交入之后，看后面连续“与各自上一个完全相同”
        的一段，其中时间早于对象等待的截止的部分可以略过，但要交入其中的最后一个；也可以少略过一些。
        """
        full, quiet = make(), make()
        index, total, skipped = 0, len(items), 0
        while index < total:
            produced = full.push(items[index])
            self.assertEqual(quiet.push(items[index]), produced, '交入同一个点后产生的事件不同')
            self.assertEqual(quiet.state(), full.state(), '交入同一个点后对象的状态不同')
            index += 1
            # 从下一个点起连续与各自上一个完全相同的一段，last是其中最后一个的下标。
            last = index
            while last < total and same(items[last - 1], items[last]):
                last += 1
            last -= 1
            deadline = quiet.deadline()
            while deadline is not None and last >= index and when(items[last]) >= deadline:
                last -= 1
            if last > index:
                reach = last if rng.random() < 0.7 else rng.randint(index, last)
                for position in range(index, reach):
                    self.assertEqual(tuple(full.push(items[position])), (), '与上一个完全相同的点不应产生事件')
                    skipped += 1
                index = reach
        self.assertEqual(quiet.finish(), full.finish())
        return skipped

    def test_reference_and_numpy_detectors(self):
        """参考检测器与NumPy检测器：持续条件（零时长、带时长、严格超过）、上升沿、下降沿、start_only。"""
        forms = (('condition_duration', 0, False, 0, '>='), ('condition_duration', 7, False, 0, '>='),
                 ('condition_duration', 7, False, 0, '>'), ('rising_edge', 0, False, 0, '>='),
                 ('rising_edge', 0, True, 0, '>='), ('falling_edge', 0, False, 0, '>='),
                 ('start_only', 0, False, 9, '>='), ('start_only', 0, True, 9, '>='))
        for kind in (ReferenceTemporalDetector, NumpyTemporalDetector):
            for rule_type, minimum, initial, window, comparison in forms:
                rule = TemporalRule('r', 'd', 's', rule_type, minimum, initial, window, duration_comparison=comparison)
                with self.subTest(kind=kind.__name__, rule=rule_type, minimum=minimum, initial=initial,
                                  comparison=comparison):
                    skipped = 0
                    for seed in range(ROUNDS):
                        rng = random.Random(seed)
                        end = rng.randint(120, 400)
                        skipped += self.follow(lambda: Core(kind, rule, end), condition_ticks(rng, end, 1), rng)
                    self.assertGreater(skipped, ROUNDS)

    def test_debounce_and_hysteresis(self):
        """防抖与迟滞：进入、退出各种等待时长，两种后端；迟滞的进入与退出条件各自变化。"""
        rule = TemporalRule('r', 'd', 's', 'condition_duration', 0, False, 0, duration_comparison='>=')
        for backend in ('reference', 'numpy'):
            for enter, leave in ((0, 0), (9, 0), (0, 9), (13, 6), (40, 25)):
                for width in (1, 2):
                    with self.subTest(backend=backend, enter=enter, leave=leave, conditions=width):
                        spec, skipped = StabilitySpec(enter, leave), 0
                        for seed in range(ROUNDS):
                            rng = random.Random(seed)
                            end = rng.randint(120, 400)
                            items = condition_ticks(rng, end, width, exclusive if width == 2 else None)
                            skipped += self.follow(lambda: Stable(rule, end, spec, backend), items, rng)
                        self.assertGreater(skipped, ROUNDS)

    def test_start_end(self):
        """开始结束：不限时与带最长等待、首次开始条件为真是否算开始。"""
        rule = TemporalRule('r', 'd', 's', 'condition_duration', 0, False, 0, duration_comparison='>=')
        for backend in ('reference', 'numpy'):
            for timeout, initial in ((None, True), (None, False), (17, True), (60, False)):
                with self.subTest(backend=backend, timeout=timeout, initial=initial):
                    spec, skipped = StartEndSpec(timeout, initial), 0
                    for seed in range(ROUNDS):
                        rng = random.Random(seed)
                        end = rng.randint(120, 400)
                        skipped += self.follow(lambda: Spanning(rule, end, spec, backend),
                                               condition_ticks(rng, end, 2), rng)
                    self.assertGreater(skipped, ROUNDS)

    def test_sequences(self):
        """序列检测器：没有请求、没有响应、响应条件的条件点与上一个完全相同的时刻可以不处理。

        这里不要求保留每段不变区间的最后一个点以外的任何点；请求到期的时刻由序列自己在“不早于截止的
        下一个处理点”结算，所以被略过的点都早于最早一个请求的截止。
        """
        asked = TemporalRule('asked', 'd', 's', 'rising_edge')
        answered = TemporalRule('answered', 'd', 's', 'rising_edge')

        def same(previous, current):
            """这一刻没有事件且响应条件不变。参数: 相邻两个SequenceTick。返回: bool。异常: 无。"""
            return (not current.starts and not current.responses
                    and repeats((previous.condition,), (current.condition,)))
        for minimum, maximum in ((0, 30), (5, 12), (0, 200), (20, 20)):
            with self.subTest(minimum=minimum, maximum=maximum):
                rule, skipped, results = SequenceRule('pair', 'd', 's', 'asked', 'answered', minimum, maximum), 0, 0
                for seed in range(ROUNDS):
                    rng = random.Random(seed)
                    end = rng.randint(120, 400)
                    items = []
                    for (condition,) in condition_ticks(rng, end, 1):
                        moment = condition.time_ns
                        starts = (make_event(asked, moment, moment, None, 'point', Q.NONE, Q.NONE, (),
                                             trigger='rising_edge'),) if rng.random() < 0.12 else ()
                        known = condition.point_state is not T.UNKNOWN
                        responses = (make_event(answered, moment, moment, None, 'point', Q.NONE, Q.NONE, (),
                                                trigger='rising_edge'),) if known and rng.random() < 0.1 else ()
                        items.append(SequenceTick(condition, starts, responses))
                    collected = []

                    def make(collected=collected):
                        """建立一份序列检测器，并把它的结果记入collected。参数: 无。返回: 包装。异常: 构造错误。"""
                        wrapped = Pairing(rule, end)
                        original = wrapped.push

                        def push(item, original=original):
                            """交入并记下结果。参数: item为SequenceTick。返回: 结果tuple。异常: 原错误。"""
                            found = original(item)
                            collected.extend(found)
                            return found
                        wrapped.push = push
                        return wrapped
                    skipped += self.follow(make, items, rng, same=same, when=lambda item: item.condition.time_ns)
                    results += len(collected)
                self.assertGreater(skipped, ROUNDS)
                self.assertGreater(results, ROUNDS)

    def test_alarm_duration(self):
        """报警时长：状态不变的连续几次登记只留最后一次，累计的报警秒数与完整程度相同。"""
        states = (T.TRUE, T.FALSE, T.UNKNOWN)
        for seed in range(ROUNDS):
            rng = random.Random(seed)
            end = 1000
            window = Interval(rng.randint(0, 300), rng.randint(600, end))
            times = [0] + sorted(rng.sample(range(1, end), 40)) + [end]
            calls, state = [], rng.choice(states)
            for moment in times:
                if rng.random() < 0.3:
                    state = rng.choice(states)
                calls.append((moment, state))
            full = RecordAlarmDuration(ResourceBudget(), None, 'reference', window)
            quiet = RecordAlarmDuration(ResourceBudget(), None, 'reference', window)
            self.addCleanup(full.close)
            self.addCleanup(quiet.close)
            skipped = 0
            for index, (moment, state) in enumerate(calls):
                full.consume(moment, state)
                inside = 0 < index < len(calls) - 1
                if inside and calls[index - 1][1] is state and calls[index + 1][1] is state:
                    skipped += 1
                    continue
                quiet.consume(moment, state)
            self.assertGreater(skipped, 0)
            self.assertEqual(quiet.finish(), full.finish())


if __name__ == '__main__':
    unittest.main()
