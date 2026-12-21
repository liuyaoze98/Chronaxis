"""跳转规则的状态机（TRANSITION-01/A2）：严格相邻、前后保持时长、未知与过期、记录终点、批次切分。

2026-12-18 | [school] liuyaoze。
输入: 测试里直接写的条件点序列（合成）。多数用例用“每秒一个取值”的写法：取值0表示起始条件成立，
    0xAA表示目标条件成立，其他数表示两个条件都不成立，EXPIRED表示这一刻信号过期（没有新的更新），
    INVALID表示这一刻来了更新但取值无效。
输出: 对检测器写出的事件（类型、开始、确认、结束、状态）的断言。
预期依据: 逐例手算，写在各用例的注释里；规则见Docs/Decisions/TRANSITION-01.md第2、3、4项。
约束: 只驱动状态机，不读文件、不经过计划编译与时间线。
"""

import unittest

from chronaxis.core.temporal import ConditionTick, TemporalRule
from chronaxis.core.transition import TransitionDetector, TransitionSpec
from chronaxis.core.types import QualityFlag as Q, Truth as T

SECOND = 1_000_000_000
EXPIRED, INVALID = 'expired', 'invalid'
# 来由里的例子：第0字节每秒一帧。
STORY = (0x00, 0x00, 0xAA, 0xAA, 0x00, 0x55, 0xAA, 0x01, 0xAA, 0x00, 0x00)


def truth(flag: bool | None) -> T:
    """把真、假、None换成三值状态。参数: flag。返回: Truth。异常: 无。"""
    return T.UNKNOWN if flag is None else T.TRUE if flag else T.FALSE


def tick(time_ns: int, state: T, *, actual: bool = True, terminal: bool = False, reason: Q = Q.STALE,
         point: T | None = None, invalid: bool = False) -> ConditionTick:
    """造一个条件点。

    参数: time_ns为时刻；state为从这一刻到下一刻的状态；actual为这一刻是否有实际更新；terminal为是否会话终点；
        reason为未知时的原因；point为这一刻的状态，省略时与state相同；invalid为未知是否由这次更新本身造成。
    返回: ConditionTick。会话终点的右侧状态按协议写成未知、原因带缺观测，这一刻的状态保留原值。
    异常: 条件点结构错误原样传出。
    """
    point = state if point is None else point
    point_quality = reason if point is T.UNKNOWN else Q.NONE
    if terminal:
        return ConditionTick(time_ns, T.UNKNOWN, Q.MISSING, actual_update=actual, terminal=True, point_state=point,
                             point_quality=point_quality, actual_unknown=invalid)
    return ConditionTick(time_ns, state, reason if state is T.UNKNOWN else Q.NONE, actual_update=actual,
                         point_state=point, point_quality=point_quality, actual_unknown=invalid)


def series(values: tuple, end: int, *, step_ns: int = SECOND) -> tuple[tuple, tuple]:
    """把“每个时刻一个取值”写成起始、目标两路条件点。

    参数: values为各时刻的取值，下标i对应时刻i*step_ns；数表示这一刻来了一帧，EXPIRED表示这一刻信号过期，
        INVALID表示这一刻来了一帧但取值无效，None表示这一刻什么都没发生（沿用上一刻的状态）；
        end为会话终点的下标，可以等于最后一个取值的下标（终点处正好有一帧），也可以更靠后（终点处没有帧）。
    返回: (起始条件点tuple, 目标条件点tuple)。起始条件是“取值等于0”，目标条件是“取值等于0xAA”。
    异常: 无。
    """
    start_ticks, target_ticks = [], []
    current = (None, None)
    for index in range(end + 1):
        value = values[index] if index < len(values) else None
        last = index == end
        # 会话起点总要有一组：第一帧还没来时两个条件都未知，原因是缺观测。
        if value is None and not last and index:
            continue
        actual = isinstance(value, int)
        if actual:
            current = (value == 0x00, value == 0xAA)
        elif value in (EXPIRED, INVALID):
            current = (None, None)
        reason = Q.OUT_OF_RANGE if value == INVALID else Q.MISSING if value is None and index == 0 else Q.STALE
        for ticks, flag in ((start_ticks, current[0]), (target_ticks, current[1])):
            ticks.append(tick(index * step_ns, truth(flag), actual=actual or value == INVALID, terminal=last,
                              reason=reason, invalid=value == INVALID))
    return tuple(start_ticks), tuple(target_ticks)


def run(pair: tuple, spec: TransitionSpec, *, end: int, split: int | None = None,
        step_ns: int = SECOND) -> tuple[list, TransitionDetector]:
    """把两路条件点送进检测器，并在检测器登记的保持到期时刻补一个没有实际更新的条件点（时间线的做法）。

    参数: pair为series的返回值；spec为规则参数；end为会话终点下标；split不为None时把输入在这个位置切成两批；
        step_ns为下标对应的时间步长。
    返回: (事件摘要列表, 检测器)。事件摘要为(类型, 开始, 确认, 结束, 状态)，时间以纳秒计。
    异常: 检测器错误原样传出。
    """
    rule = TemporalRule('jump', 'data', 'session', 'condition_duration' if spec.segment else 'rising_edge')
    detector = TransitionDetector(rule, 0, end * step_ns, spec)
    start_ticks, target_ticks = pair
    events = []

    def feed(first: tuple, second: tuple) -> None:
        """逐组推进；两组之间若有到期时刻，先补一个沿用上一组右侧状态的条件点。参数: 两路条件点。返回: None。异常: 无。"""
        for one, two in zip(first, second):
            deadline = detector.next_deadline_ns
            if deadline is not None and detector.last_time is not None and detector.last_time < deadline < one.time_ns:
                held = (tick(deadline, feed.last[0].state, actual=False, reason=feed.last[0].quality or Q.STALE),
                        tick(deadline, feed.last[1].state, actual=False, reason=feed.last[1].quality or Q.STALE))
                events.extend(detector.push((held[0],), (held[1],)))
            events.extend(detector.push((one,), (two,)))
            feed.last = (one, two)

    feed.last = None
    if split is None:
        feed(start_ticks, target_ticks)
    else:
        feed(start_ticks[:split], target_ticks[:split])
        feed(start_ticks[split:], target_ticks[split:])
    detector.finish()
    return [(item.event_type, item.start_ns, item.confirmed_ns, item.end_ns, item.status) for item in events], detector


def point(second: float) -> tuple:
    """一个时刻的事件摘要。参数: 秒。返回: 摘要元组。异常: 无。"""
    return ('point', int(second * SECOND), int(second * SECOND), None, 'point')


def span(start: float, end: float) -> tuple:
    """一段的事件摘要：开始与确认相同，状态为closed。参数: 起止秒。返回: 摘要元组。异常: 无。"""
    return ('activity', int(start * SECOND), int(start * SECOND), int(end * SECOND), 'closed')


class TransitionDetectorTests(unittest.TestCase):
    """每个用例各建一个检测器；预期全部手算。"""

    def test_only_a_direct_jump_counts(self):
        """来由里的数据：只有2秒那次是从00直接到AA。参数: 无。返回: None。异常: 断言。"""
        # 2秒：前一段是00，这一刻AA——算。6秒：前一段是55——不算。8秒：前一段是01——不算。
        events, detector = run(series(STORY, 11), TransitionSpec(), end=11)
        self.assertEqual(events, [point(2)])
        self.assertFalse(detector.unconfirmed)

    def test_hold_before_the_jump(self):
        """跳转前的保持：00从0秒保持到2秒，共2秒。参数: 无。返回: None。异常: 断言。"""
        # 要求至少2秒：正好等于，算；结果是[0,2)。
        self.assertEqual(run(series(STORY, 11), TransitionSpec(2 * SECOND), end=11)[0], [span(0, 2)])
        # 要求至少1秒：结果只取跳转前的1秒，[1,2)。
        self.assertEqual(run(series(STORY, 11), TransitionSpec(SECOND), end=11)[0], [span(1, 2)])
        # 要求至少3秒：只保持了2秒，不算。
        self.assertEqual(run(series(STORY, 11), TransitionSpec(3 * SECOND), end=11)[0], [])

    def test_hold_after_the_jump(self):
        """跳转后的保持：AA从2秒保持到4秒，共2秒。参数: 无。返回: None。异常: 断言。"""
        # 要求至少2秒：到4秒正好保持够，4秒这一刻变回00不影响；结果是[2,4)。
        self.assertEqual(run(series(STORY, 11), TransitionSpec(0, 2 * SECOND), end=11)[0], [span(2, 4)])
        # 要求至少3秒：4秒就变了，不算，也不写任何行。
        events, detector = run(series(STORY, 11), TransitionSpec(0, 3 * SECOND), end=11)
        self.assertEqual(events, [])
        self.assertFalse(detector.unconfirmed)
        # 前1秒、后1秒：结果是[1,3)。
        self.assertEqual(run(series(STORY, 11), TransitionSpec(SECOND, SECOND), end=11)[0], [span(1, 3)])

    def test_hold_deadline_between_updates(self):
        """保持到期的时刻落在两帧之间：靠检测器登记的到期时刻确认，不等下一帧。参数: 无。返回: None。异常: 断言。"""
        # 0秒00，1秒起一直AA，记录到5秒；要求跳转后保持1.5秒：2.5秒到期，结果是[1,2.5)。
        values = (0x00, 0xAA, 0xAA, 0xAA, 0xAA, 0xAA)
        self.assertEqual(run(series(values, 5), TransitionSpec(0, SECOND * 3 // 2), end=5)[0], [span(1, 2.5)])
        # 帧很稀：1秒跳到AA后直到9秒才有下一帧，保持1.5秒的结果仍然在2.5秒确认。
        sparse = (0x00, 0xAA, None, None, None, None, None, None, None, 0x00)
        self.assertEqual(run(series(sparse, 10), TransitionSpec(0, SECOND * 3 // 2), end=10)[0], [span(1, 2.5)])

    def test_an_expired_signal_breaks_the_jump(self):
        """报文中断：信号过期后再来的AA不算跳转；之后重新出现的00到AA才算。参数: 无。返回: None。异常: 断言。"""
        # 0、1秒是00，4秒过期，6秒AA（前一段判断不出来，不算），7秒00，8秒AA（算）。
        values = (0x00, 0x00, None, None, EXPIRED, None, 0xAA, 0x00, 0xAA)
        self.assertEqual(run(series(values, 9), TransitionSpec(), end=9)[0], [point(8)])
        # 过期也打断跳转前的保持：7秒才重新是00，到8秒只保持了1秒。
        self.assertEqual(run(series(values, 9), TransitionSpec(2 * SECOND), end=9)[0], [])
        # 过期也打断跳转后的保持：1秒跳到AA，3秒过期，要求保持3秒——不算。
        lost = (0x00, 0xAA, None, EXPIRED, None, None)
        self.assertEqual(run(series(lost, 6), TransitionSpec(0, 3 * SECOND), end=6)[0], [])
        # 同样的数据只要求保持2秒：3秒过期时正好保持够，结果是[1,3)。
        self.assertEqual(run(series(lost, 6), TransitionSpec(0, 2 * SECOND), end=6)[0], [span(1, 3)])

    def test_an_invalid_value_in_between_breaks_the_jump(self):
        """中间来过一帧无效取值：前一段判断不出来，不算。参数: 无。返回: None。异常: 断言。"""
        self.assertEqual(run(series((0x00, INVALID, 0xAA, 0x00, 0xAA), 5), TransitionSpec(), end=5)[0], [point(4)])

    def test_the_end_of_the_recording(self):
        """记录终点：终点处的那一帧可以是一次跳转；保持没等够就结束时不出事件，并记为观测不足。参数: 无。返回: None。异常: 断言。"""
        # 0秒00，1秒是终点且正好来了AA：不要求保持时就是1秒的一次跳转。
        self.assertEqual(run(series((0x00, 0xAA), 1), TransitionSpec(), end=1)[0], [point(1)])
        # 要求跳转后保持1秒：终点之后没有数据，无从核对。
        events, detector = run(series((0x00, 0xAA), 1), TransitionSpec(0, SECOND), end=1)
        self.assertEqual(events, [])
        self.assertTrue(detector.unconfirmed)
        # 1秒跳到AA，记录到3秒结束（终点没有帧）；要求保持5秒：只看到2秒。
        events, detector = run(series((0x00, 0xAA, 0xAA), 3), TransitionSpec(0, 5 * SECOND), end=3)
        self.assertEqual(events, [])
        self.assertTrue(detector.unconfirmed)
        # 同样的数据要求保持2秒：3秒正好保持够，结果是[1,3)。
        events, detector = run(series((0x00, 0xAA, 0xAA), 3), TransitionSpec(0, 2 * SECOND), end=3)
        self.assertEqual(events, [span(1, 3)])
        self.assertFalse(detector.unconfirmed)
        # 记录一开头就是AA：前面没有看到00，不算。
        self.assertEqual(run(series((0xAA, 0xAA, 0x00), 3), TransitionSpec(), end=3)[0], [])

    def test_splitting_the_input_into_batches_changes_nothing(self):
        """同一序列在任意位置切成两批送入，结果相同。参数: 无。返回: None。异常: 断言。"""
        for spec in (TransitionSpec(), TransitionSpec(SECOND, SECOND), TransitionSpec(0, 2 * SECOND)):
            whole = run(series(STORY, 11), spec, end=11)[0]
            for split in range(1, 12):
                with self.subTest(spec=spec, split=split):
                    self.assertEqual(run(series(STORY, 11), spec, end=11, split=split)[0], whole)

    def test_conditions_that_can_hold_together(self):
        """两个条件各看一个信号、能同时成立：起始状态要求目标条件为假，跳转时刻是目标条件由假变真。参数: 无。返回: None。异常: 断言。"""
        def pair(rows: tuple) -> tuple[tuple, tuple]:
            """按(起始条件, 目标条件)逐秒给出两路条件点，最后一行是会话终点。参数: rows。返回: 两路条件点。异常: 无。"""
            last = len(rows) - 1
            return (tuple(tick(i * SECOND, truth(a), terminal=i == last) for i, (a, _) in enumerate(rows)),
                    tuple(tick(i * SECOND, truth(b), terminal=i == last) for i, (_, b) in enumerate(rows)))
        # 起始条件一直为真；目标条件：假、真、假、真、终点。1秒、3秒各是一次跳转。
        rows = ((True, False), (True, True), (True, False), (True, True), (True, True))
        self.assertEqual(run(pair(rows), TransitionSpec(), end=4)[0], [point(1), point(3)])
        # 要求跳转前保持1秒：两次都是从上一秒起处于起始状态，正好1秒，都算；两段[0,1)、[2,3)不交叠。
        self.assertEqual(run(pair(rows), TransitionSpec(SECOND), end=4)[0], [span(0, 1), span(2, 3)])
        # 一开头两个条件都为真：不处于起始状态；1秒目标变假才进入，2秒目标变真是一次跳转。
        rows = ((True, True), (True, False), (True, True), (True, True))
        self.assertEqual(run(pair(rows), TransitionSpec(), end=3)[0], [point(2)])
        # 目标条件一开始判断不出来：不处于起始状态，1秒变真不算。
        rows = ((True, None), (True, True), (True, True))
        self.assertEqual(run(pair(rows), TransitionSpec(), end=2)[0], [])

    def test_protocol_errors_are_rejected(self):
        """接口约束：规则类型要与结果形状一致，只按实际时间计，两路条件点须同刻成对。参数: 无。返回: None。异常: 断言。"""
        point_rule = TemporalRule('jump', 'data', 'session', 'rising_edge')
        span_rule = TemporalRule('jump', 'data', 'session', 'condition_duration')
        with self.assertRaises(ValueError):
            TransitionDetector(span_rule, 0, SECOND, TransitionSpec())
        with self.assertRaises(ValueError):
            TransitionDetector(point_rule, 0, SECOND, TransitionSpec(SECOND))
        with self.assertRaises(ValueError):
            TransitionDetector(point_rule, 0, SECOND, TransitionSpec(), record_clock=True)
        with self.assertRaises(ValueError):
            TransitionDetector(point_rule, 0, SECOND, TransitionSpec(), backend='other')
        detector = TransitionDetector(point_rule, 0, SECOND, TransitionSpec())
        first = (tick(0, T.TRUE),)
        with self.assertRaises(ValueError):
            detector.push(first, ())
        with self.assertRaises(ValueError):
            detector.push(first, (tick(1, T.FALSE),))
        with self.assertRaises(ValueError):
            detector.push(first, (tick(0, T.FALSE),), advances=(0,))
        with self.assertRaises(ValueError):
            detector.finish()
        detector.push(first, (tick(0, T.FALSE),))
        detector.push((tick(SECOND, T.FALSE, terminal=True),), (tick(SECOND, T.TRUE, terminal=True),))
        # 终点处的跳转已写出，可以移交；结束后不能再推进。
        self.assertEqual(len(detector.drain_events()), 1)
        self.assertEqual(detector.finish(), ())
        with self.assertRaises(ValueError):
            detector.push((), ())


def presence(values: tuple, end: int) -> tuple:
    """按series同样的取值写法，给出“信号有值”这条条件的条件点：有值为真，过期、无效时未知，原因分别是过期与超范围；
    第一帧之前未知的原因是缺观测。参数: values、end同series。返回: 条件点tuple。异常: 无。"""
    ticks, state, reason = [], T.UNKNOWN, Q.MISSING
    for index in range(end + 1):
        value = values[index] if index < len(values) else None
        last = index == end
        if value is None and not last and index:
            continue
        actual = isinstance(value, int) or value == INVALID
        if isinstance(value, int):
            state = T.TRUE
        elif value == EXPIRED:
            state, reason = T.UNKNOWN, Q.STALE
        elif value == INVALID:
            state, reason = T.UNKNOWN, Q.OUT_OF_RANGE
        ticks.append(tick(index * SECOND, state, actual=actual, terminal=last, reason=reason, invalid=value == INVALID))
    return tuple(ticks)


def aligned(values: tuple, end: int) -> tuple[tuple, tuple, tuple]:
    """同一组取值的三路条件点：等于0、等于0xAA、信号有值；时刻逐一对齐。参数: values、end同series。返回: 三个tuple。异常: 无。"""
    zero, target = series(values, end)
    has_value = presence(values, end)
    assert [item.time_ns for item in zero] == [item.time_ns for item in has_value]
    return zero, target, has_value


class NoDataSideTests(unittest.TestCase):
    """起始或目标状态是“无报文”时的换算与判定；预期全部手算。实际时间线给出的条件点是否如此，由运行测试核对。"""

    def test_losing_the_signal_is_a_jump_at_the_expiry_time(self):
        """掉线：AA之后信号过期，判定时刻是一次跳转；之后保持多久从判定时刻起算。参数: 无。返回: None。异常: 断言。"""
        # 0秒00，1、2秒AA，5秒过期（2秒的最后一帧加3秒有效期），9秒恢复为AA，记录到11秒。
        values = (0x00, 0xAA, 0xAA, None, None, EXPIRED, None, None, None, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 11)
        # 起始条件“等于AA”就是target这一路；目标一侧是无报文。
        spec = TransitionSpec(0, 0, None, 'mode')
        events, detector = run((target, has_value), spec, end=11)
        self.assertEqual(events, [point(5)])
        # 检测器量出“判定时刻减最后一次更新”＝5－2＝3秒，就是有效期。
        self.assertEqual(detector.no_data_gap_ns, 3 * SECOND)
        # 断了4秒（5到9秒）：要求至少4秒，算，结果是[5,9)；要求至少5秒，不算。
        self.assertEqual(run((target, has_value), TransitionSpec(0, 4 * SECOND, None, 'mode'), end=11)[0], [span(5, 9)])
        self.assertEqual(run((target, has_value), TransitionSpec(0, 5 * SECOND, None, 'mode'), end=11)[0], [])
        # 要求掉线前AA至少保持3秒：AA从1秒保持到5秒共4秒，算，结果从2秒开始；要求5秒，不算。
        self.assertEqual(run((target, has_value), TransitionSpec(3 * SECOND, 0, None, 'mode'), end=11)[0], [span(2, 5)])
        self.assertEqual(run((target, has_value), TransitionSpec(5 * SECOND, 0, None, 'mode'), end=11)[0], [])

    def test_coming_back_is_a_jump_at_the_first_update(self):
        """恢复：无报文之后第一次更新且目标条件成立；无报文保持多久从判定时刻起算。参数: 无。返回: None。异常: 断言。"""
        values = (0x00, 0xAA, 0xAA, None, None, EXPIRED, None, None, None, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 11)
        # 起始一侧是无报文，目标条件“等于AA”。9秒恢复：算。
        self.assertEqual(run((has_value, target), TransitionSpec(0, 0, 'mode', None), end=11)[0], [point(9)])
        # 无报文从5秒到9秒共4秒：要求至少4秒，算，结果是[5,9)；要求5秒，不算。
        self.assertEqual(run((has_value, target), TransitionSpec(4 * SECOND, 0, 'mode', None), end=11)[0], [span(5, 9)])
        self.assertEqual(run((has_value, target), TransitionSpec(5 * SECOND, 0, 'mode', None), end=11)[0], [])
        # 恢复后的第一帧是00：目标条件不成立，不算；下一帧变成AA也不算（前一段已经有报文）。
        values = (0xAA, None, None, EXPIRED, None, 0x00, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 8)
        self.assertEqual(run((has_value, target), TransitionSpec(0, 0, 'mode', None), end=8)[0], [])

    def test_what_does_not_count_as_no_data(self):
        """不算无报文的三种情况：第一次更新之前、取值无效、记录结束。参数: 无。返回: None。异常: 断言。"""
        # 第一帧2秒才来：之前没有观测，不是无报文，2秒的AA不算“恢复”。
        values = (None, None, 0xAA, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 5)
        self.assertEqual(run((has_value, target), TransitionSpec(0, 0, 'mode', None), end=5)[0], [])
        # AA之后来了一帧无效取值：不是掉线。
        values = (0xAA, 0xAA, INVALID, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 5)
        self.assertEqual(run((target, has_value), TransitionSpec(0, 0, None, 'mode'), end=5)[0], [])
        # AA一直保持到记录结束，没有过期：不是掉线，也不算观测不足。
        values = (0x00, 0xAA, 0xAA)
        _, target, has_value = aligned(values, 3)
        events, detector = run((target, has_value), TransitionSpec(0, 0, None, 'mode'), end=3)
        self.assertEqual(events, [])
        self.assertFalse(detector.unconfirmed)
        # 掉线后要求保持5秒，但2秒后记录就结束了：不出事件，记为观测不足。
        values = (0x00, 0xAA, None, None, EXPIRED, None)
        _, target, has_value = aligned(values, 6)
        events, detector = run((target, has_value), TransitionSpec(0, 5 * SECOND, None, 'mode'), end=6)
        self.assertEqual(events, [])
        self.assertTrue(detector.unconfirmed)


if __name__ == '__main__':
    unittest.main()
