"""分析报告里的曲线（HTML-REPORT-01/E3、E4）：每条规则最前面的几个事件，前后各画一段；另有整段记录的总览。

2026-12-28 | [school] liuyaoze。
输入: 读取过程留下的取值（execution/curve_capture.py，每次取值一条：时刻、取值、是否有效），计划里各条件与数值常数的比较，以及逐个交来的事件。
输出: 报告里“Event charts”一块（EventCharts），与事件时间线下面的总览（Overview）。
流程: 运行结束时curve_facts从计划取好要用的事实；整理事件表的同一遍里，EventCharts.add逐个收下事件，当时就定下哪几个有图；
    拼页面时才按时间从文件里取出一段取值，换成阶梯线，画一张写一张，不把图都留在内存里。
画法: 一次取值保持到下一次取值；同一时刻有几次时用最后一次；无效处断开；过了有效期还没有下一次取值，线画到有效期结束为止。
    单位相同的数值信号画在同一栏，状态类信号各占一栏，按状态的文字分行，见drawn_as_states。取值超过CURVE_POINTS次时压缩，见reduce_steps。
坐标: 时间与横坐标都是整数；取值换成纵坐标时用浮点数算、四舍五入到整数。曲线的坐标单位是十分之一像素，写成相对位移，数字短、不会积累误差。
约束: 不读输入文件；有事件要画图时才加载，numpy此时已经加载过。上限都是固定的，不做成配置。
"""

from collections.abc import Iterator
from math import isfinite

import numpy as np

from .figures import _RIGHT, LABEL_WIDTH, PLOT_WIDTH, UNIT, RowShaper, axis_markup, coordinate, drawn_range, short_text, time_ticks
from .page import Markup, PageLink, Record, escape
from .run_facts import moment_text
from ..results.readable_format import seconds
from ..results.readable_text import count_text, display_width

RULE_EVENTS = 50  # 每条规则至多画几个事件。
ALL_EVENTS = 200  # 全部规则合计至多画几个事件，按规则条数平分；规则比它还多时，只画配置里最前面这么多条规则的。
CHART_SIGNALS = 8  # 一张事件图至多画几个信号。
OVERVIEW_SIGNALS = 12  # 总览至多画几个信号。
CURVE_POINTS = 2000  # 一条曲线至多多少个点；更多时压缩。
CURVE_SPANS = 999  # 压缩时把时间轴分成多少段：每段两个点，加上头尾两个，正好不超过CURVE_POINTS。
SHADED_EVENTS = 2000  # 一条规则至多记住多少个事件的起止，用来加底色。
_SHADES = 200  # 一张图里至多单独画多少块底色；更多时按像素合并。
_CHUNK = 1 << 16  # 画总览时一次从文件里读多少次取值。

_SCALE = 10  # 曲线坐标的单位是一像素的几分之一。
_PANE = 100  # 数值栏的高度（像素）。
_STATE = 16  # 状态栏里一个状态的高度（像素）。
_HEAD = 20  # 每栏上面写信号名称的高度（像素）；名称一行写不下时再加一行。
_GAP = 8  # 一栏下面留出的高度（像素）。
_CHARACTER = 7  # 估计文字宽度时一个字符的宽度（像素），按12像素的字体留有余量。
# 信号的颜色，按固定的先后用；名称写在每一栏上面，不靠颜色区分。
_COLORS = ('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647')
# 别的事件、这张图自己的事件：各是(一段时间的底色, 只有一个时刻时那条竖线的颜色)，竖线窄，颜色要深些才看得见。
_OTHERS, _OWN = ('#eceff4', '#c9d0dc'), ('#cdd6e4', '#8593ad')
_INK, _MUTED, _GRID = '#1c1c1c', '#4a4f57', '#e2e4e8'  # 名称、刻度文字与网格线的颜色。


class CurveSignal(Record):
    """一个要画的信号。"""

    name: str  # 信号名称。
    unit: str  # 单位，照计划。
    hold_ns: int  # 有效期（纳秒），读取时实际用的。
    states: dict = {}  # 取值到状态文字；没有取值表的数值信号为空。enum信号的取值是文字的序号，数值信号的取值就是数。
    slot: int = 0  # 用第几种颜色；同一单位的信号依次用，整份报告里同一个信号的颜色不变。


class RuleCurves(Record):
    """一条规则的图里画什么。"""

    signals: tuple  # 信号名称：规则自己用到的在前，照配置signals里的先后；另外指定的在后，照extra_signals里的先后。至多CHART_SIGNALS个。
    left_out: tuple  # 因为超过上限没有画的信号名称。
    lines: dict  # 信号名称到它在条件里比较的各个数值，用这个信号自己的单位。


class CurveFacts(Record):
    """画曲线要用、而取值里没有的事实。"""

    capture: 'CurveCapture'  # 读取时留下的取值。
    signals: dict  # 信号名称到CurveSignal。
    rules: dict  # 规则名称到RuleCurves；没有信号可画、排在ALL_EVENTS条以后的规则不在里面。
    no_signals: tuple  # 前ALL_EVENTS条里没有信号可画的规则名称，例如条件里只有时间比较的。
    limit: int  # 每条规则画最前面几个事件。
    pre_ns: int  # 事件开始之前画多长。
    post_ns: int  # 事件结束之后画多长。
    first_rules: 'int | None' = None  # 规则太多、只画了前几条规则时，是几条；否则为None。


def _signal_side(node: 'ExprNode') -> 'tuple | None':
    """比较的一侧是不是一个信号本身，可以带单位换算。

    参数: node (ExprNode): 比较的一侧。
    返回: (信号名称, 倍率, 偏移)，这一侧的值 = 信号的值 × 倍率 + 偏移；信号先做了别的运算时为None。异常: 无。
    """
    scale, offset, chain = 1.0, 0.0, []
    while node.operator in ('unit_convert', 'to_float'):
        if node.operator == 'unit_convert':
            chain.append(node.value)
        node = node.args[0]
    if node.operator != 'name':
        return None
    for factor, shift in reversed(chain):
        scale, offset = scale * factor, offset * factor + shift
    return node.name, scale, offset


def _constant_value(node: 'ExprNode') -> 'float | None':
    """比较的一侧是不是数值常数，例如3、-3、2*3、带单位的常数、计划里的参数。参数: node (ExprNode): 比较的一侧。返回: 数值；不是常数，或是文字、真假时为None。异常: 无。"""
    from ..core.expression_point import PointProgram
    waiting = [node]
    while waiting:
        part = waiting.pop()
        # 用户登记的函数不在这里执行。
        if part.operator == 'host_function' or not part.args and part.operator != 'const':
            return None
        waiting.extend(part.args)
    value = PointProgram(node).evaluate({}, {}).value
    if not value.valid or type(value.value) not in (int, float) or not isfinite(value.value):
        return None
    return float(value.value)


def compared_values(root: 'ExprNode') -> list:
    """找出条件里“信号与数值常数比较”的每一处；and、or、not里面的也算。

    参数: root (ExprNode): 编译好的条件。
    返回: [(信号名称, 数值), ...]，照书写的先后；数值换成这个信号自己的单位。异常: 无。
    不算的: 信号先做了运算再比较、与别的信号或派生量比较、状态文字与真假的比较、时间比较。isclose(信号, 常数, …)算比较，取那个常数。
    """
    found, waiting = [], [root]
    while waiting:
        node = waiting.pop()
        waiting.extend(reversed(node.args))
        if node.operator.startswith('int_literal_'):
            side = _signal_side(node.args[0])
            if side is not None:
                found.append((side[0], (float(node.value) - side[2]) / side[1]))
            continue
        if node.operator not in ('lt', 'le', 'gt', 'ge', 'eq', 'ne', 'isclose'):
            continue
        left, right = node.args[:2]
        # 两边都做了同一个换算时（信号与常数的单位本来相同），直接比换算之前的，免得换过去再换回来差一点。
        while left.operator == right.operator == 'unit_convert' and left.value == right.value:
            left, right = left.args[0], right.args[0]
        for one, other in ((left, right), (right, left)):
            side, value = _signal_side(one), _constant_value(other)
            if side is not None and value is not None:
                found.append((side[0], (value - side[2]) / side[1]))
                break
    return found


def curve_facts(plan: 'AnalysisPlan', valid_for: dict, capture: 'CurveCapture') -> CurveFacts:
    """从计划取好画曲线要用的事实。

    参数:
        plan (AnalysisPlan): 本次运行实际使用的计划。
        valid_for (dict): 信号名到本次实际用的有效期（纳秒）。
        capture (CurveCapture): 读取时留下的取值。
    返回: CurveFacts。异常: 无；不读任何文件。
    """
    from ..planning.transforms import physical_dependencies
    kept, options, signals, used = set(capture.names), plan.outputs.report_options, {}, {}
    for item in plan.signals:
        definition = item.definition
        if definition.name in kept:
            labels, unit = capture.labels[definition.name], definition.unit
            slot = 0 if labels else used.get(unit, 0)
            used[unit] = slot + (not labels)
            # 没有写dtype: enum、条件里又拿它与状态文字比较的信号，按数读入，它的取值表在state_labels里。
            states = dict(enumerate(labels)) if labels else {float(value): text for value, text in definition.state_labels}
            signals[definition.name] = CurveSignal(definition.name, unit, valid_for[definition.name], states, slot % len(_COLORS))
    rules, without = {}, []
    for rule in plan.rules[:ALL_EVENTS]:
        # 依赖本身按名称的字母排（s10在s5前面），这里照signals里定义的先后，与“Signals”一块、颜色的分配一致。
        own = {name for alias in rule.dependencies for name in physical_dependencies(plan, (alias,))}
        names = tuple(dict.fromkeys((*(name for name in signals if name in own), *(name for name in options.extra_signals if name in signals))))
        if not names:
            without.append(rule.rule_id)
        if names:
            lines = {}
            for name, value in dict.fromkeys(pair for expression in rule.expressions for pair in compared_values(expression.root)):
                # 名称也可能是处理后的信号，它没有这样的线。与状态文字比较编译成与那个状态的数比较，也不画线。
                if name in signals and value not in signals[name].states:
                    lines.setdefault(name, []).append(value)
            rules[rule.rule_id] = RuleCurves(names[:CHART_SIGNALS], names[CHART_SIGNALS:], lines)
    return CurveFacts(capture, signals, rules, tuple(without), min(RULE_EVENTS, max(1, ALL_EVENTS // len(plan.rules))), options.pre_ns, options.post_ns,
                      ALL_EVENTS if len(plan.rules) > ALL_EVENTS else None)


def held_steps(rows: 'np.ndarray', hold_ns: int, start_ns: int, end_ns: int, more: bool = False) -> tuple:
    """把取值换成一段段“从什么时候起、到什么时候止、是多少”。

    参数:
        rows (np.ndarray): 取值（CURVE_RECORD），时刻不降；开始之前的只有最后一条有用。
        hold_ns (int): 有效期（纳秒）。
        start_ns (int): 要画的开始。
        end_ns (int): 要画的结束，大于开始。
        more (bool): 最后一条后面还有取值、在下一批里：它只用来定前一条画到哪里，自己不给出。
    返回: (起, 止, 取值)三个等长的数组，按时间先后；前一段的止等于后一段的起时，两段相接。异常: 无。
    规则: 同一时刻有几条时只用最后一条。一条取值从它的时刻起，画到下一条取值的时刻或有效期结束，取较早的；范围以外的部分去掉。
        无效的一条不画，它前面的那段画到它的时刻为止。正好在范围结束时刻的取值没有长度，也给出，线在那里竖着走到它。
    """
    times = rows['time_ns'].astype(np.int64)
    if not len(times):
        return times, times, np.zeros(0)
    last = np.ones(len(times), dtype=bool)
    last[:-1] = times[1:] != times[:-1]
    if more:
        last[-1] = False
    ends = np.append(times[1:], np.iinfo(np.int64).max)
    # 有效期可以写得很长：先限制到够画为止，时刻加上它才不会超出整数范围。
    hold = min(hold_ns, max(end_ns - int(times[0]), 0) + 1)
    begin, stop = np.maximum(times, start_ns), np.minimum(np.minimum(ends, np.minimum(times, end_ns) + hold), end_ns)
    values = rows['value'].astype(np.float64)
    keep = last & (rows['valid'] != 0) & np.isfinite(values) & ((stop > begin) | (times == end_ns))
    return begin[keep], stop[keep], values[keep]


def join_equal(begin: 'np.ndarray', stop: 'np.ndarray', values: 'np.ndarray') -> tuple:
    """把相接而且取值相同的几段合成一段；画出来的线不变，点数少得多。

    参数: begin (np.ndarray): 各段的起；stop (np.ndarray): 各段的止；values (np.ndarray): 各段的取值。返回: 合并后的同样三个数组。异常: 无。
    """
    if len(begin) < 2:
        return begin, stop, values
    first = np.flatnonzero(np.append(True, (begin[1:] != stop[:-1]) | (values[1:] != values[:-1])))
    return begin[first], stop[np.append(first[1:], len(begin)) - 1], values[first]


def drawn_as_states(signal: CurveSignal, values: 'np.ndarray') -> bool:
    """这些取值按状态的文字分行画，还是按数值画。

    参数: signal (CurveSignal): 信号；values (np.ndarray): 要画的取值。返回: 是不是按状态画；没有取值表的为False。异常: 无。
    规则: 出现过的取值里，取值表里有的种数不少于没有的。enum与bool信号总是；一般的状态信号也是，个别没列在表里的状态写它的数；
        取值表只给几个特殊的数起了名字的测量值（例如65535表示无效），多半不是。
    """
    if not signal.states:
        return False
    found = np.unique(values).tolist()
    return 2 * sum(value in signal.states for value in found) >= len(found)


def reduce_steps(begin: 'np.ndarray', stop: 'np.ndarray', values: 'np.ndarray', start_ns: int, end_ns: int, states: bool = False) -> tuple:
    """点太多时压缩：把时间轴分成CURVE_SPANS段，数值信号每段留最小值与最大值各一个，状态类信号每段留下出现过的每一个状态。

    参数:
        begin (np.ndarray): 各段的起，按时间先后。
        stop (np.ndarray): 各段的止。
        values (np.ndarray): 各段的取值。
        start_ns (int): 图的开始。
        end_ns (int): 图的结束。
        states (bool): 是不是按状态画。
    返回: 同样三个数组；不超过CURVE_POINTS个时原样返回。异常: 无。
    规则: 同一段里按出现的先后，各取第一次出现的那个，所以整条曲线的最大值、最小值不变；头尾两个总是留着。
        断口不短于两段时，它前后的两个也留着；更短的断口在图上不到两个像素，当作接着的。
        数值信号至多CURVE_POINTS个：一个留下的断口至少盖住一整段，那一段没有别的点。
    """
    count = len(begin)
    if count <= CURVE_POINTS:
        return begin, stop, values
    width = -((start_ns - end_ns) // CURVE_SPANS)  # 一段多长（纳秒），除不尽时进一，所以段数不会多。
    span = (begin - start_ns) // width
    broken = np.append(begin[1:] - stop[:-1] >= 2 * width, True)
    keep = np.zeros(count, dtype=bool)
    keep[0] = True
    keep[broken] = True
    keep[1:][broken[:-1]] = True
    if states:
        kinds, codes = np.unique(values, return_inverse=True)
        keep[np.unique(span * len(kinds) + codes, return_index=True)[1]] = True
    else:
        first = np.flatnonzero(np.append(True, span[1:] != span[:-1]))
        sizes = np.diff(np.append(first, count))
        for extreme in (np.minimum, np.maximum):
            hit = np.flatnonzero(values == np.repeat(extreme.reduceat(values, first), sizes))
            keep[hit[np.append(True, span[hit[1:]] != span[hit[:-1]])]] = True
    chosen = np.flatnonzero(keep)
    until = np.append(begin[chosen[1:]], stop[-1])
    return begin[chosen], np.where(broken[chosen], stop[chosen], until), values[chosen]


class CurveLine(Record):
    """一条压缩好、可以画的曲线。"""

    begin: 'np.ndarray'  # 各段的起（纳秒）。
    stop: 'np.ndarray'  # 各段的止。
    values: 'np.ndarray'  # 各段的取值。
    states: bool = False  # 是不是按状态画，见drawn_as_states。


def curve_line(signal: CurveSignal, steps: tuple, start_ns: int, end_ns: int) -> CurveLine:
    """把held_steps给出的各段合并、压缩成一条可以画的曲线。

    参数: signal (CurveSignal): 信号；steps (tuple): (起, 止, 取值)三个数组；start_ns (int): 图的开始；end_ns (int): 图的结束。返回: CurveLine。异常: 无。
    """
    begin, stop, values = join_equal(*steps)
    states = drawn_as_states(signal, values)
    return CurveLine(*reduce_steps(begin, stop, values, start_ns, end_ns, states), states)


def x_positions(times: 'np.ndarray', start_ns: int, end_ns: int) -> 'np.ndarray':
    """把一组时间换成横坐标，算式与figures.time_position相同，单位是十分之一像素。

    参数: times (np.ndarray): 范围以内的时间（纳秒）；start_ns (int): 图的开始；end_ns (int): 图的结束。返回: 整数数组。异常: 无。
    """
    span, full = end_ns - start_ns, PLOT_WIDTH * _SCALE
    # 五天以上的范围，乘出来会超出64位整数：先一起缩小，差别远小于一个坐标单位。
    shrink = (2 * span * full + span) // np.iinfo(np.int64).max + 1
    span //= shrink
    return (2 * ((times - start_ns) // shrink) * full + span) // (2 * span)


def step_path(begin: 'np.ndarray', stop: 'np.ndarray', levels: 'np.ndarray', start_ns: int, end_ns: int) -> str:
    """写成SVG路径：一段横线接一段竖线，断开的地方另起一笔。

    参数:
        begin (np.ndarray): 各段的起。
        stop (np.ndarray): 各段的止。
        levels (np.ndarray): 各段的纵坐标，十分之一像素的整数。
        start_ns (int): 图的开始。
        end_ns (int): 图的结束。
    返回: 路径的d属性，例如'M0 250h1000v-50h30'；没有要画的时为空文字。异常: 无。
    """
    if not len(begin):
        return ''
    # 纵坐标相同的相接两段画出来是一条直线，再合一次。
    begin, stop, levels = join_equal(begin, stop, levels)
    fresh = np.append(True, begin[1:] != stop[:-1])  # 与前一段不相接，要另起一笔。
    left, right = x_positions(begin, start_ns, end_ns), x_positions(stop, start_ns, end_ns)
    moves = levels.copy()
    moves[1:] -= np.where(fresh[1:], 0, levels[:-1])
    cells = np.stack((left, moves, right - left), axis=1)
    used = np.ones(cells.shape, dtype=bool)
    used[:, 0] = fresh
    # 一次把全部整数套进模板，比逐个坐标排版快得多。
    pattern = ('M%d %dh%d' + 'v%dh%d' * (len(fresh) - 1) if fresh.sum() == 1 else ''.join(map(('v%dh%d', 'M%d %dh%d').__getitem__, fresh.tolist())))
    return pattern % tuple(cells[used].tolist())


def value_ticks(low: float, high: float) -> list:
    """选纵轴的刻度：间隔是1、2、5乘以10的整数次方，两个到六个。

    参数: low (float): 下边界；high (float): 上边界，大于下边界。返回: [(数值, 文字), ...]，从小到大；文字的小数位数都相同。异常: 无。
    """
    span, power = high - low, 0
    while 10.0 ** power > span / 5 and power > -300:
        power -= 1
    while 10.0 ** (power + 1) <= span / 5:
        power += 1
    # 这时10的power次方不大于五分之一的范围，而十倍大于它。
    factor = next(factor for factor in (2, 5, 10) if factor * 10.0 ** power > span / 5)
    step, digits = factor * 10.0 ** power, max(0, -power - (factor == 10))
    plain, ticks = abs(power) <= 6 and max(abs(low), abs(high)) < 1e9, []
    index = int(np.ceil(low / step))
    while index * step <= high and len(ticks) < 12:
        # 用整数乘除得到最接近的小数，不逐次累加。
        value = index * factor * 10 ** power if power >= 0 else index * factor / 10 ** -power
        ticks.append((float(value), f'{value:.{digits}f}' if plain else f'{value:.6g}'))
        index += 1
    return ticks


def line_text(value: float) -> str:
    """虚线右边写的数，放在<text>标签里面。

    参数: value (float): 数值。返回: 9个字符以内写得准确时照写，例如1234567；更长的写六位有效数字，鼠标停在上面能看到完整的数。异常: 无。
    """
    exact = f'{value:.15g}'
    return exact if len(exact) <= 9 else f'<title>{exact}</title>{value:.6g}'


class _Pane:
    """图里的一栏：单位相同的几个数值信号，或一个状态类信号。"""

    def __init__(self, signals: list, curves: dict, lines: dict, start_ns: int, end_ns: int):
        """定下纵轴与高度。

        参数:
            signals (list): 这一栏的CurveSignal。
            curves (dict): 信号名称到CurveLine。
            lines (dict): 信号名称到要画虚线的各个数值。
            start_ns (int): 图的开始。
            end_ns (int): 图的结束。
        返回: None。异常: 无。
        """
        self.signals, self.curves, self.start, self.end = signals, curves, start_ns, end_ns
        self.lines = [(signal, value) for signal in signals for value in lines.get(signal.name, ())]
        self.states, self.note = None, None
        found = [curves[signal.name].values for signal in signals if len(curves[signal.name].values)]
        if curves[signals[0].name].states:
            # 只列出出现过的状态，数大的在上；状态没有高低，不画阈值线。
            self.states, self.lines = np.unique(found[0]) if found else np.zeros(0), []
            self.height = max(1, len(self.states)) * _STATE
        else:
            self.height = _PANE
            edges = [float(edge(values)) for values in found for edge in (np.min, np.max)] + [value for _, value in self.lines]
            low, high = (min(edges), max(edges)) if edges else (0.0, 1.0)
            margin = (high - low) * 0.06 if high > low else abs(low) * 0.05 or 1.0
            self.low, self.high = low - margin, high + margin
            if not isfinite((self.high - self.low) * self.height * _SCALE):
                found, self.lines, self.note = [], [], 'values too large to draw'
        if not found and self.note is None:
            self.note = 'no data'
        self.empty = not found
        self.heads = self._head_rows()

    def _head_rows(self) -> list:
        """各信号的名称排成几行。参数: 无。返回: 各行的[(横坐标, CurveSignal, 文字), ...]。异常: 无。"""
        rows, x = [[]], 0
        for index, signal in enumerate(self.signals):
            text = signal.name + (' (no data)' if not self.empty and not len(self.curves[signal.name].values) else '')
            # 单位只在最后一个名称后面写一次。
            text += f' ({signal.unit})' if index == len(self.signals) - 1 and self.states is None and signal.unit != 'unknown' else ''
            size = 22 + display_width(text) * _CHARACTER + 16
            if x and x + size > PLOT_WIDTH:
                rows.append([])
                x = 0
            rows[-1].append((x, signal, text))
            x += size
        return rows

    def size(self) -> int:
        """整栏的高度，含名称与下面的空。参数: 无。返回: 像素数。异常: 无。"""
        return len(self.heads) * _HEAD + self.height + _GAP

    def _level(self, value: float) -> float:
        """一个数值的纵坐标。参数: value (float): 数值。返回: 从画图部分的上沿往下多少像素。异常: 无。"""
        return (self.high - value) / (self.high - self.low) * self.height

    def _levels(self, values: 'np.ndarray') -> 'np.ndarray':
        """各段的纵坐标。参数: values (np.ndarray): 取值。返回: 十分之一像素的整数数组。异常: 无。"""
        if self.states is not None:
            return ((len(self.states) - 1 - np.searchsorted(self.states, values)) * _STATE + _STATE // 2) * _SCALE
        return np.rint((self.high - values) / (self.high - self.low) * (self.height * _SCALE)).astype(np.int64)

    def markup(self, top: int) -> Iterator:
        """画出这一栏。参数: top (int): 上沿的纵坐标（像素）。返回: 各段标签的迭代器。异常: 无。"""
        for index, row in enumerate(self.heads):
            line = top + index * _HEAD
            for x, signal, text in row:
                yield (f'<path d="M{x} {line + 10}h16" stroke="{_COLORS[signal.slot]}" stroke-width="2"/>'
                       f'<text x="{x + 22}" y="{line + 14}" font-size="12" fill="{_INK}">{escape(text)}</text>\n')
        top += len(self.heads) * _HEAD
        if self.states is not None:
            names = self.signals[0].states
            ticks = [((len(self.states) - 1 - row) * _STATE + _STATE // 2, names.get(state, f'{state:.15g}')) for row, state in enumerate(self.states.tolist())]
        else:
            ticks = [] if self.empty and not self.lines else [(self._level(value), text) for value, text in value_ticks(self.low, self.high)]
        yield f'<path d="{"".join(f"M0 {top + y:.1f}h{PLOT_WIDTH}" for y, _ in ticks)}M0 {top + self.height}h{PLOT_WIDTH}" stroke="{_GRID}"/>\n'
        yield f'<g font-size="11" fill="{_MUTED}" text-anchor="end">'
        yield from (f'<text x="-8" y="{top + y + 4:.1f}">{short_text(text)}</text>' for y, text in ticks)
        yield '</g>\n'
        if self.note is not None:
            yield f'<text x="{PLOT_WIDTH // 2}" y="{top + self.height // 2 + 4}" font-size="12" fill="{_MUTED}" text-anchor="middle">{self.note}</text>\n'
        yield f'<g transform="translate(0 {top}) scale(.1)" fill="none" stroke-width="15" stroke-linejoin="round" stroke-linecap="round">\n'
        for signal in () if self.empty else self.signals:
            line = self.curves[signal.name]
            path = step_path(line.begin, line.stop, self._levels(line.values), self.start, self.end)
            if path:
                yield f'<path stroke="{_COLORS[signal.slot]}" d="{path}"/>\n'
        for signal, value in self.lines:
            yield f'<path stroke="{_COLORS[signal.slot]}" stroke-width="12" stroke-dasharray="60 45" stroke-linecap="butt" d="M0 {round(self._level(value) * _SCALE)}h{PLOT_WIDTH * _SCALE}"/>\n'
        yield '</g>\n'
        # 虚线的数值写在右边；挨得太近时往下错开，仍按从上到下的先后。
        previous = -20.0
        for y, text in sorted({(self._level(value), line_text(value)) for _, value in self.lines}):
            previous = max(y, previous + 11)
            yield f'<text x="{PLOT_WIDTH + 6}" y="{top + previous + 4:.1f}" font-size="11" fill="{_INK}">{text}</text>\n'


def curve_chart(signals: list, curves: dict, lines: dict, start_ns: int, end_ns: int, *, dated: bool, label: str, shades: Iterator = iter(())) -> Markup:
    """画一张曲线图：几栏上下排开，共用下面的时间轴。

    参数:
        signals (list): 要画的CurveSignal，先后即各栏的先后。
        curves (dict): 信号名称到CurveLine。
        lines (dict): 信号名称到要画虚线的各个数值。
        start_ns (int): 图的开始。
        end_ns (int): 图的结束，大于开始。
        dated (bool): 时间有没有日期，决定刻度写日期时间还是秒数。
        label (str): 图的文字说明，给读屏软件用。
        shades (Iterator): 底色，各块的(颜色, 横坐标, 宽度)，后两个是百分之一像素；先画的在下面。
    返回: SVG标签。异常: 无。
    """
    groups = {}
    for signal in signals:
        # 按状态画的信号各占一栏；单位不知道的信号不一定能放在一起比，也各占一栏。
        alone = curves[signal.name].states or signal.unit == 'unknown'
        groups.setdefault((signal.unit, signal.name if alone else None), []).append(signal)
    panes = [_Pane(group, curves, lines, start_ns, end_ns) for group in groups.values()]
    bottom, ticks = sum(pane.size() for pane in panes), time_ticks(start_ns, end_ns, PLOT_WIDTH, dated)
    axis, below = axis_markup(ticks, bottom, PLOT_WIDTH)
    width, height = LABEL_WIDTH + PLOT_WIDTH + _RIGHT, bottom + below
    out = [f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="{escape(label)}">\n<g transform="translate({LABEL_WIDTH} 0)">\n']
    out += [f'<rect x="{coordinate(x)}" y="0" width="{coordinate(size)}" height="{bottom}" fill="{color}"/>\n' for color, x, size in shades]
    out.append(f'<path d="{"".join(f"M{coordinate(tick.x)} 0v{bottom}" for tick in ticks)}" stroke="{_GRID}"/>\n')
    top = 0
    for pane in panes:
        out += pane.markup(top)
        top += pane.size()
    out.append(axis + '</g>\n</svg>')
    return Markup(''.join(out))


class _Event:
    """有图的一个事件。"""

    __slots__ = ('number', 'start', 'end', 'where')  # 依次是：事件表里的编号；起、止时刻（纳秒），止为None表示只有一个时刻；写在时间后面的所在文件。

    def __init__(self, start: int, end: 'int | None'):
        """参数: start (int): 开始时刻（纳秒）；end (int | None): 结束时刻，只有一个时刻的事件为None。返回: None。异常: 无；编号与所在文件随后填。"""
        self.start, self.end, self.number, self.where = start, end, '', ''


class _RuleEvents:
    """一个会话里一条规则的有图的事件，与加底色要用的事件起止。"""

    __slots__ = ('events', 'shades', 'right')  # 依次是：有图的_Event；加底色的各事件(起, 止)；有图的事件里画得最晚的时刻。

    def __init__(self):
        """参数: 无。返回: None。异常: 无。"""
        self.events, self.shades, self.right = [], [], None  # 在right以后开始的事件用不着记，见EventCharts.add。


class EventCharts:
    """报告里“Event charts”一块：逐个收下事件，拼页面时画图；也是页面的部件（has_content、write）。"""

    def __init__(self, facts: 'RunFacts'):
        """还没有事件。参数: facts (RunFacts): 运行结束时取好的事实，curves不为None、span不为None。返回: None。异常: 无。"""
        self.facts, self.curves = facts, facts.curves
        self.waiting = None  # 刚收下的事件有图时是它；事件表的这一行随后交来，用它给编号加链接。
        self._left = dict.fromkeys(self.curves.rules, self.curves.limit)  # 各规则还能画几个事件。
        self._without = set()  # 没有信号可画、却有事件的规则，表下那句话要列出来。
        self._rules = {}  # (会话, 规则名称) -> _RuleEvents，先后即第一个事件的先后。
        self._title = None  # 写会话小标题的函数，多个会话时才有用；写页面之前填。

    def add(self, session: tuple, rule: str, start: int, end: 'int | None') -> None:
        """收下一个事件，当时就定下它有没有图：每条规则取最前面的几个。

        参数: session (tuple): 所在的会话；rule (str): 规则名称；start (int): 开始时刻（纳秒）；end (int | None): 结束时刻，只有一个时刻的事件为None。
        返回: None；有图时waiting是这个事件。异常: 无。
        """
        self.waiting, key = None, (session, rule)
        entry = self._rules.get(key)
        if entry is None:
            if rule not in self._left:
                if rule in self.curves.no_signals:
                    self._without.add(rule)
                return
            entry = self._rules[key] = _RuleEvents()
        if self._left[rule]:
            self._left[rule] -= 1
            self.waiting = _Event(start, end)
            entry.events.append(self.waiting)
            right = self._range(self.waiting)[1]
            entry.right = right if entry.right is None else max(entry.right, right)
        elif entry.right is None or start > entry.right:
            return
        if len(entry.shades) < SHADED_EVENTS:
            entry.shades.append((start, start if end is None else end))

    def _range(self, event: _Event) -> tuple:
        """一个事件的图从什么时候画到什么时候。参数: event (_Event): 这个事件。返回: (开始, 结束)，纳秒。异常: 无。

        只画有数据、又在时间范围以内的部分；前后都不画、又只有一个时刻的事件，各加半秒才有宽度。
        """
        first, last = self.facts.span
        return drawn_range(max(event.start - self.curves.pre_ns, first), min((event.start if event.end is None else event.end) + self.curves.post_ns, last))

    def linked(self, cells: list, index: int, where: 'tuple | None') -> list:
        """给事件表的一行加上链接，并记下这个事件的编号与所在文件。只在waiting不为None时调用。

        参数: cells (list): 这一行各格的内容；index (int): 编号在第几格；where (tuple | None): 所在文件与文件内时间在第几格，没有这两列时为None。
        返回: 换好的一行，原来的不变。异常: 无。
        """
        event = self.waiting
        event.number = str(cells[index])
        if where is not None:
            # 说法与事件表的两列表头相同；第二列可能带着“在最后一帧之后”之类的说明。
            event.where = f'; start file {cells[where[0]]}' + (f', start time in file (s) {cells[where[1]]}' if cells[where[1]] else '')
        return [*cells[:index], PageLink(event.number, 'event-' + event.number), *cells[index + 1:]]

    def table_note(self) -> 'str | None':
        """写在事件表下面的一句话：哪些事件有图。参数: 无。返回: 一句话；一个有图的都没有，或曲线的数据已经放弃时为None。异常: 无。"""
        if not self.has_content() or not self.curves.capture.usable:
            return None
        rules = 'each rule' if self.curves.first_rules is None else f'each of the first {self.curves.first_rules:,} rules'
        have = f'The first event of {rules} has one.' if self.curves.limit == 1 else f'The first {self.curves.limit} events of {rules} have one.'
        if self._without:
            # 这些规则的事件编号没有链接，不说明会与“each rule”对不上；先后照配置。
            have = have[:-1] + ', except for rules whose conditions use no signals: ' + ', '.join(rule for rule in self.curves.no_signals if rule in self._without) + '.'
        return 'An event number with a link leads to a chart of that event. ' + have

    def has_content(self) -> bool:
        """有没有要画的事件。参数: 无。返回: bool。异常: 无。"""
        return any(entry.events for entry in self._rules.values())

    def drawn_rules(self) -> list:
        """有图的各规则。参数: 无。返回: RuleCurves的列表，先后照配置。异常: 无。"""
        used = {rule for (_, rule), entry in self._rules.items() if entry.events}
        return [chosen for rule, chosen in self.curves.rules.items() if rule in used]

    def set_titles(self, title: 'Callable') -> None:
        """交来写会话小标题的函数。参数: title (Callable): 参数是会话，返回小标题；只有一个会话时返回None。返回: None。异常: 无。"""
        self._title = title

    def write(self, handle: 'TextIO') -> None:
        """写出目录与各张图。

        参数: handle (TextIO): 可写文字的句柄。返回: None。异常: 句柄的写入错误原样传出。
        整理结果表的途中曲线的数据被放弃（额度要让给结果），或者画到一半读不出留下的取值时，已经写进表里的链接仍要有去处：
        没有图的事件各留一个位置，写明原因；曲线不影响分析的其他结果。
        """
        # 规则的先后照配置，不照哪条规则先有事件；多个会话时一个会话写完再写下一个。
        sessions = dict.fromkeys(session for session, _ in self._rules)
        entries = ((session, rule, self._rules.get((session, rule))) for session in sessions for rule in self.curves.rules)
        heads = [(', '.join(filter(None, (self._title and self._title(session), rule))), rule, entry) for session, rule, entry in entries if entry is not None and entry.events]
        if not self.curves.capture.usable:
            handle.write('<p>These events have no chart; the reason is under Notes.</p>\n<ul class="notes">\n')
            for head, _, entry in heads:
                numbers = ' '.join(f'<span id="event-{event.number}">{event.number}</span>' for event in entry.events)
                handle.write(f'<li>{escape(head)}: {numbers}</li>\n')
            handle.write('</ul>\n')
            return
        handle.write('<ul class="notes">\n')
        for head, _, entry in heads:
            links = ' '.join(PageLink(event.number, 'event-' + event.number).markup() for event in entry.events)
            handle.write(f'<li>{escape(head)}: {links}</li>\n')
        handle.write('</ul>\n')
        failed = False
        with self.curves.capture.reader() as reader:
            for head, rule, entry in heads:
                handle.write(f'<h3>{escape(head)}</h3>\n')
                shades = np.array(entry.shades, dtype=np.int64)
                for event in entry.events:
                    if not failed:
                        try:
                            figure = self._figure(reader, rule, event, shades)
                        except OSError as error:
                            failed = True
                            handle.write('<p>The curve data could not be read back from the temporary folder, so the events from here on have no chart: '
                                         f'{escape(error.strerror or str(error))}</p>\n')
                    handle.write(f'<p id="event-{event.number}">Event {event.number}: no chart</p>\n' if failed else figure)

    def _figure(self, reader: 'CurveReader', rule: str, event: _Event, shades: 'np.ndarray') -> str:
        """画一个事件。

        参数:
            reader (CurveReader): 读取值的对象。
            rule (str): 规则名称。
            event (_Event): 这个事件。
            shades (np.ndarray): 这条规则记住的各事件(起, 止)，止等于起的只有一个时刻。
        返回: <figure>标签一段，锚点是事件编号。异常: OSError为读不出留下的取值。
        """
        facts, curves, chosen = self.facts, self.curves, self.curves.rules[rule]
        last = event.start if event.end is None else event.end
        start, end = self._range(event)
        signals = [curves.signals[name] for name in chosen.signals]
        drawn = {signal.name: curve_line(signal, held_steps(reader.between(signal.name, start, end), signal.hold_ns, start, end), start, end) for signal in signals}
        when = moment_text(event.start, facts.recorded)
        if event.end is None:
            when += ', a single time'
        else:
            when += f' to {moment_text(event.end, facts.recorded)}, {seconds(event.end - event.start)} s'
        note = f'<figcaption>Not drawn, more than {CHART_SIGNALS} signals: {escape(", ".join(chosen.left_out))}</figcaption>\n' if chosen.left_out else ''
        chart = curve_chart(signals, drawn, chosen.lines, start, end, dated=facts.recorded is not None, label=f'Signals around event {event.number} of {rule}',
                            shades=_shade_blocks(shades, event.start, last, start, end))
        return f'<figure id="event-{event.number}">\n<h4>Event {event.number}: {escape(rule)}</h4>\n<p class="when">{escape(when + event.where)}</p>\n{chart}\n{note}</figure>\n'


def _shade_blocks(events: 'np.ndarray', own_start: int, own_end: int, start_ns: int, end_ns: int) -> Iterator:
    """一张图里各事件的底色，这张图自己的事件颜色更深，画在最上面。

    参数:
        events (np.ndarray): 这条规则的各事件(起, 止)。
        own_start (int): 这个事件的开始。
        own_end (int): 这个事件的结束；与开始相同表示只有一个时刻。
        start_ns (int): 图的开始。
        end_ns (int): 图的结束。
    返回: 各块的(颜色, 横坐标, 宽度)，后两个是百分之一像素；只有一个时刻的事件画成两个像素宽。异常: 无。
    """
    begin, stop = events[:, 0], events[:, 1]
    seen = events[(begin <= end_ns) & (stop >= start_ns) & ((begin != own_start) | (stop != own_end))]
    for (color, line), items in ((_OTHERS, seen.tolist()), (_OWN, ((own_start, own_end),))):
        shaper = RowShaper(start_ns, end_ns, PLOT_WIDTH, _SHADES)
        for first, last in items:
            shaper.add(first, last)
        shapes = shaper.shapes()
        yield from ((color, x, size) for x, size in shapes.blocks)
        yield from ((line, min(max(x - UNIT, 0), (PLOT_WIDTH - 2) * UNIT), 2 * UNIT) for x in shapes.points)


def whole_line(chunks: Iterator, signal: CurveSignal, start_ns: int, end_ns: int) -> CurveLine:
    """一个信号在整段记录里的曲线；分块算，占的内存与记录长短无关。

    参数: chunks (Iterator): 各块取值（CURVE_RECORD），连起来是整段记录；signal (CurveSignal): 信号；start_ns (int): 图的开始；end_ns (int): 图的结束。
    返回: CurveLine。异常: chunks的异常原样传出。
    规则: 每块先压缩一次，合起来再压缩一次；第二次的分段与第一次相同，所以每段的最大值、最小值与一次压缩时相同。
        有取值表的信号，只要有一块不能按状态画，整条就按数值画。
    """
    held, parts, states = np.zeros(0, dtype=[('time_ns', np.int64), ('value', np.float64), ('valid', bool)]), [], True
    for rows in chunks:
        rows = np.concatenate((held.astype(rows.dtype), rows))
        # 最后一条画到哪里要看下一块的第一条，留到下一块一起算。
        parts.append(curve_line(signal, held_steps(rows, signal.hold_ns, start_ns, end_ns, True), start_ns, end_ns))
        states &= parts[-1].states
        held = rows[-1:]
    parts.append(curve_line(signal, held_steps(held, signal.hold_ns, start_ns, end_ns), start_ns, end_ns))
    # 这里不再合并取值相同的段：压缩时越过了短断口，再合并会让后一段少掉它的代表点；画线时自会合并。
    steps = tuple(np.concatenate([getattr(part, name) for part in parts]) for name in ('begin', 'stop', 'values'))
    states = states and drawn_as_states(signal, steps[2])
    return CurveLine(*reduce_steps(*steps, start_ns, end_ns, states), states)


class Overview:
    """整段记录的总览，也是页面的部件：全部事件图用到的信号，与事件时间线用同一个时间范围、同一个宽度，上下对齐。"""

    def __init__(self, charts: EventCharts):
        """记下画什么。参数: charts (EventCharts): 已经收下全部事件。返回: None。异常: 无；写页面时才读取值。"""
        self._charts, rules = charts, charts.drawn_rules()
        self._names = list(dict.fromkeys(name for rule in rules for name in (*rule.signals, *rule.left_out)))
        self._lines = {}
        for rule in rules:
            for name, values in rule.lines.items():
                self._lines[name] = list(dict.fromkeys((*self._lines.get(name, ()), *values)))

    def has_content(self) -> bool:
        """有没有要画的信号。参数: 无。返回: bool；没有事件图，或曲线的数据已经放弃时为False。异常: 无。"""
        return bool(self._names) and self._charts.curves.capture.usable

    def write(self, handle: 'TextIO') -> None:
        """画出总览。参数: handle (TextIO): 可写文字的句柄。返回: None；读不出留下的取值时只写一句原因。异常: 句柄的写入错误原样传出。"""
        facts, curves, names = self._charts.facts, self._charts.curves, self._names
        (start, end), signals = drawn_range(*facts.span), [curves.signals[name] for name in names[:OVERVIEW_SIGNALS]]
        try:
            with curves.capture.reader() as reader:
                drawn = {signal.name: whole_line(reader.chunks(signal.name, _CHUNK), signal, start, end) for signal in signals}
        except OSError as error:
            handle.write(f'<p>The curves over the whole time range are missing because the curve data could not be read back from the temporary folder: {escape(error.strerror or str(error))}</p>\n')
            return
        note = 'The signals of the event charts over the whole time range.' + (' A dashed line is a value that a rule compares the signal with.' if self._lines else '')
        if len(names) > OVERVIEW_SIGNALS:
            note += f' Only {OVERVIEW_SIGNALS} of the {count_text(len(names))} signals are drawn; not drawn: ' + ', '.join(names[OVERVIEW_SIGNALS:])
        chart = curve_chart(signals, drawn, self._lines, start, end, dated=facts.recorded is not None, label='Signals over the whole time range')
        handle.write(f'<figure>\n{chart}\n<figcaption>{escape(note)}</figcaption>\n</figure>\n')
