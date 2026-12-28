"""报告里的曲线（report/curves.py）：阶梯线、压点、阈值、分栏、底色，以及事件曲线那一块的个数、链接与没有图时的说明；另有整段记录的总览，以及配置outputs.html_report的写法。

2026-12-28 | [school] liuyaoze。HTML-REPORT-01/E3—E5，方案见Docs/Plans/HTML-REPORT-01.md第七节。
真值依据: 小例子的横坐标、纵坐标都手算，算式写在各测试的说明里；随机数据与逐个判断的直白写法对照。
坐标: 画图区宽1000像素；曲线的坐标单位是十分之一像素，所以横向0～10000；数值栏高100像素，上下各留取值范围的6%。
"""

from fractions import Fraction
import json
import re
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError, load_analysis_plan
from chronaxis.execution import column_session
from chronaxis.execution.curve_capture import CURVE_RECORD
from chronaxis.planning.models import HTMLReportOptions
from chronaxis.report.curves import (_COLORS, CURVE_POINTS, CURVE_SPANS, CurveSignal, compared_values, curve_chart, curve_line, drawn_as_states, held_steps, join_equal, line_text,
                                     reduce_steps, step_path, value_ticks, whole_line, x_positions)
from report_page_check import ParsedPage, check_offline
from report_run_case import DBC, RunReportCase

SECOND = 10 ** 9
MEMORY = [dict(name='current', field='c', dtype='float64', unit='A'), dict(name='speed', field='s', dtype='float64', unit='km/h'), dict(name='n', field='n', dtype='int64', unit='1'),
          dict(name='flag', field='f', dtype='bool', unit='1'), dict(name='mode', field='m', dtype='enum', unit='1', choices=[[0, 'off'], [1, 'on']])]


def records(*rows: tuple) -> np.ndarray:
    """几次取值。参数: rows (tuple): 各次的(秒, 取值)，取值为None是无效的一次。返回: CURVE_RECORD数组。异常: 无。"""
    return np.array([(round(second * SECOND), 0.0 if value is None else value, value is not None) for second, value in rows], dtype=CURVE_RECORD)


def listed(steps: tuple) -> list:
    """把一段段的结果写成好核对的样子。参数: steps (tuple): (起, 止, 取值)三个数组。返回: [(起秒, 止秒, 取值), ...]。异常: 无。"""
    return [(begin / SECOND, stop / SECOND, value) for begin, stop, value in zip(*(item.tolist() for item in steps))]


def drawing(text: str, number: int) -> str:
    """页面里一个事件的图。参数: text (str): 页面；number (int): 事件编号。返回: <figure>一段。异常: 没有时TypeError。"""
    return re.search(rf'<figure id="event-{number}">.*?</figure>', text, re.S)[0]


class StepTests(unittest.TestCase):
    """把取值换成阶梯线的各步，不经过分析运行。"""

    def test_held_steps(self) -> None:
        """手算：范围2～10秒，有效期2.5秒。取值：0秒1（开始之前，不要）、1秒2（带进来，从2秒画起）、3秒先3后4（用4）、4秒无效（断开）、5秒5（只到7.5秒）、
        9秒6（到范围结束）、10秒7（正好在结束，没有长度）。只差1纳秒的有效期不够接上时断开。参数: 无。返回: None。异常: 断言失败。"""
        rows = records((1, 2), (3, 3), (3, 4), (4, None), (5, 5), (9, 6), (10, 7))
        self.assertEqual(listed(held_steps(rows, 5 * SECOND // 2, 2 * SECOND, 10 * SECOND)), [(2, 3, 2), (3, 4, 4), (5, 7.5, 5), (9, 10, 6), (10, 10, 7)])
        # 开始之前的取值在开始之前就过期：不画；最后一条留到下一批时不给出，前一条照样画到它为止。
        self.assertEqual(listed(held_steps(rows, SECOND, 2 * SECOND, 10 * SECOND, True)), [(3, 4, 4), (5, 6, 5), (9, 10, 6)])
        for hold, expected in ((SECOND, [(0, 1, 1), (1, 2, 2)]), (SECOND - 1, [(0, 1 - 1e-9, 1), (1, 2 - 1e-9, 2)])):
            self.assertEqual(listed(held_steps(records((0, 1), (1, 2)), hold, 0, 5 * SECOND)), expected)
        # 有效期写得极长，时间又很晚：不超出整数范围。
        late = records((0, 1))
        late['time_ns'] = 2 ** 62
        self.assertEqual(held_steps(late, 2 ** 62, 2 ** 62, 2 ** 62 + SECOND)[1].tolist(), [2 ** 62 + SECOND])
        self.assertEqual(listed(held_steps(records(), SECOND, 0, SECOND)), [])
        # 有效但不是有限数的取值画不出来，与无效一样断开。
        self.assertEqual(listed(held_steps(records((0, 1), (1, float('inf')), (2, 3)), 9 * SECOND, 0, 3 * SECOND)), [(0, 1, 1), (2, 3, 3)])

    def test_join_and_path(self) -> None:
        """手算：范围0～10秒，一秒1000。相接又相同的两段合成一段；纵坐标相同的也接着画；断开的另起一笔；结束那一刻的取值只有竖线。
        参数: 无。返回: None。异常: 断言失败。"""
        steps = join_equal(*held_steps(records((0, 1), (1, 1), (2, 5), (3, 5), (6, 5), (10, 1)), 2 * SECOND, 0, 10 * SECOND))
        self.assertEqual(listed(steps), [(0, 2, 1), (2, 5, 5), (6, 8, 5), (10, 10, 1)])
        self.assertEqual(step_path(*steps[:2], np.array([900, 100, 100, 900]), 0, 10 * SECOND), 'M0 900h2000v-800h3000M6000 100h2000M10000 900h0')
        self.assertEqual(step_path(*steps[:2], np.array([100, 100, 100, 900]), 0, 10 * SECOND), 'M0 100h5000M6000 100h2000M10000 900h0')
        whole = held_steps(records((0, 1), (4, 2), (10, 1)), 9 * SECOND, 0, 10 * SECOND)
        self.assertEqual(step_path(*whole[:2], np.array([900, 100, 900]), 0, 10 * SECOND), 'M0 900h4000v-800h6000v800h0')
        nothing = held_steps(records(), SECOND, 0, SECOND)
        self.assertEqual(step_path(*join_equal(*nothing)[:2], np.zeros(0, np.int64), 0, SECOND), '')

    def test_positions(self) -> None:
        """横坐标与用分数算出来再四舍五入（正好一半时进一）的相同；范围长到几十年时差别不超过一个坐标单位。参数: 无。返回: None。异常: 断言失败。"""
        random = np.random.default_rng(1)
        for span in (7, 10_000, 12_345_678_901, 86_400 * SECOND, 30 * 365 * 86_400 * SECOND):
            start = 1_800_000_000 * SECOND
            times = np.append(start + random.integers(0, span, 300), (start, start + span))
            wanted = [int(Fraction(time - start, span) * 10_000 + Fraction(1, 2)) for time in times.tolist()]
            found = x_positions(times, start, start + span).tolist()
            self.assertEqual(found[-2:], [0, 10_000])
            self.assertLessEqual(max(abs(one - other) for one, other in zip(found, wanted)), 0 if span < 5 * 86_400 * SECOND else 1)

    def test_few_points_are_kept(self) -> None:
        """正好CURVE_POINTS个时一个都不少。参数: 无。返回: None。异常: 断言失败。"""
        begin = np.arange(CURVE_POINTS)
        steps = (begin, begin + 1, begin * 7.0 % 31)
        self.assertIs(reduce_steps(*steps, 0, CURVE_POINTS)[0], begin)

    def test_reduced_numbers(self) -> None:
        """压缩后点数在上限以内，整条与每一段的最大最小值都不变，留下的都是原来的点；头尾、长断口都在；分布很不均匀、断口很多时也一样。
        每段的最大最小值用逐个判断的写法另算。参数: 无。返回: None。异常: 断言失败。"""
        random = np.random.default_rng(5)
        for name, times, hold in (('even', np.arange(0, 10 ** 6, 20), 20), ('uneven', np.unique((random.random(60_000) ** 6 * 10 ** 6).astype(np.int64)), 700),
                                  ('gaps', np.arange(0, 10 ** 6, 37), 9), ('long gaps', np.unique(np.concatenate([np.arange(k * 5000, k * 5000 + 1500, 3) for k in range(200)])), 3),
                                  ('two every span', np.sort(np.concatenate((np.arange(0, 10 ** 6, 3003), np.arange(500, 10 ** 6, 3003), np.arange(0, 60_000, 11)))), 3)):
            with self.subTest(name):
                times = np.unique(times)
                rows = np.zeros(len(times), CURVE_RECORD)
                rows['time_ns'], rows['value'], rows['valid'] = times, random.normal(size=len(times)), True
                begin, stop, values = held_steps(rows, hold, 0, 10 ** 6)
                self.assertGreater(len(begin), CURVE_POINTS)
                found = reduce_steps(begin, stop, values, 0, 10 ** 6)
                self.assertLessEqual(len(found[0]), CURVE_POINTS)
                original = dict(zip(begin.tolist(), zip(stop.tolist(), values.tolist())))
                self.assertTrue(all(original[time][1] == value for time, value in zip(found[0].tolist(), found[2].tolist())))
                self.assertEqual((found[0][0], found[0][-1], found[1][-1]), (begin[0], begin[-1], stop[-1]))
                width = -(-10 ** 6 // CURVE_SPANS)
                spans = {}
                for time, value in zip(begin.tolist(), values.tolist()):
                    spans.setdefault(time // width, []).append(value)
                kept = {}
                for time, value in zip(found[0].tolist(), found[2].tolist()):
                    kept.setdefault(time // width, []).append(value)
                self.assertEqual({key: (min(items), max(items)) for key, items in kept.items()}, {key: (min(items), max(items)) for key, items in spans.items()})
                # 不短于两段的断口原样留着，更短的接上；除此以外各段首尾相接。
                holes = [(end, start) for end, start in zip(stop[:-1].tolist(), begin[1:].tolist()) if start - end >= 2 * width]
                self.assertEqual([(end, start) for end, start in zip(found[1][:-1].tolist(), found[0][1:].tolist()) if start != end], holes)

    def test_reduced_states(self) -> None:
        """状态类信号每段留下出现过的每一个状态，包括只有一瞬间的。参数: 无。返回: None。异常: 断言失败。"""
        begin = np.arange(0, 10 ** 6, 25)
        values = np.where(np.arange(len(begin)) % 2 == 0, 0.0, 1.0)
        values[12_345], values[20_001] = 3.0, 2.0
        found = reduce_steps(begin, begin + 25, values, 0, 10 ** 6, True)
        width = -(-10 ** 6 // CURVE_SPANS)
        pairs = lambda times, items: set(zip((times // width).tolist(), items.tolist()))
        self.assertEqual(pairs(found[0], found[2]), pairs(begin, values))
        self.assertLess(len(found[0]), 2 * CURVE_SPANS + 5)

    def test_whole_record_in_pieces(self) -> None:
        """整段记录分块算：点不多时与一次算完的相同（块的接缝处可以多断成两段）；点多时每段的最大最小值、断口与一次算完的相同，点数在上限以内。块切在同一时刻的重复取值中间时也一样。
        参数: 无。返回: None。异常: 断言失败。"""
        random = np.random.default_rng(8)
        for count, sizes in ((900, (1, 7, 250, 5000)), (40_000, (333, 4096, 65_536))):
            rows = np.zeros(count, CURVE_RECORD)
            rows['time_ns'], rows['value'], rows['valid'] = np.sort(random.integers(-50, 10 ** 6, count)), random.integers(0, 9, count), random.random(count) > 0.05
            rows['time_ns'][count // 2:] += (rows['time_ns'][count // 2:] > 600_000) * 9000
            for signal in (CurveSignal('a', 'V', 1500), CurveSignal('m', '1', 1500, dict.fromkeys(range(9), 's'))):
                whole = curve_line(signal, held_steps(rows, 1500, 0, 1_010_000), 0, 1_010_000)
                for size in sizes:
                    with self.subTest(count=count, size=size, signal=signal.name):
                        found = whole_line(iter([rows[start:start + size] for start in range(0, count, size)]), signal, 0, 1_010_000)
                        self.assertEqual(found.states, signal.name == 'm')
                        if count < CURVE_POINTS:
                            self.assertEqual([item.tolist() for item in join_equal(found.begin, found.stop, found.values)], [item.tolist() for item in (whole.begin, whole.stop, whole.values)])
                            continue
                        if signal.name == 'a':
                            self.assertLessEqual(len(found.begin), CURVE_POINTS)
                        width, spans = -(-1_010_000 // CURVE_SPANS), []
                        for line in (found, whole):
                            kept = {}
                            for time, value in zip((line.begin // width).tolist(), line.values.tolist()):
                                kept.setdefault(time, set()).add(value)
                            holes = [(end, start) for end, start in zip(line.stop[:-1].tolist(), line.begin[1:].tolist()) if start - end >= 2 * width]
                            spans.append(({key: items if signal.name == 'm' else {min(items), max(items)} for key, items in kept.items()}, holes, line.stop[-1]))
                        self.assertEqual(*spans)
        # 取值表只有一个文字、前一块全是它、后一块全是别的数：整条按数值画；一次取值都没有时为空。
        rows = np.zeros(20, CURVE_RECORD)
        rows['time_ns'], rows['value'], rows['valid'] = np.arange(20), np.maximum(np.arange(20) - 9, 0), True
        partly = CurveSignal('p', 'W', 5, {0.0: 'none'})
        self.assertFalse(whole_line(iter([rows[:10], rows[10:]]), partly, 0, 20).states)
        self.assertEqual(len(whole_line(iter(()), partly, 0, 20).begin), 0)

    def test_states_or_numbers(self) -> None:
        """有取值表的信号按状态画还是按数值画：表里有的取值种数不少于没有的就按状态画。参数: 无。返回: None。异常: 断言失败。"""
        mode, measured = CurveSignal('m', '1', SECOND, {0.0: 'off', 1.0: 'on', 2.0: 'fault'}), CurveSignal('p', 'W', SECOND, {65535.0: 'not available'})
        for signal, values, expected in ((mode, [0, 1, 0, 1], True), (mode, [0, 7], True), (mode, [0, 7, 8], False), (mode, [], True), (measured, [65535, 65535], True),
                                         (measured, [65535, 100, 101], False), (CurveSignal('x', 'W', SECOND), [1], False)):
            with self.subTest(signal=signal.name, values=values):
                self.assertEqual(drawn_as_states(signal, np.array(values, dtype=float)), expected)

    def test_ticks(self) -> None:
        """刻度的间隔是1、2、5乘十的整数次方，都在范围里，两个到六个；很大、很小的数写成能读的样子。参数: 无。返回: None。异常: 断言失败。"""
        for low, high, expected in ((35, 315, ['100', '200', '300']), (41, 209, ['50', '100', '150', '200']), (-1.05, 1.05, ['-1.0', '-0.5', '0.0', '0.5', '1.0']),
                                    (0.0102, 0.0134, ['0.011', '0.012', '0.013']), (2e12, 5e12, ['2e+12', '3e+12', '4e+12', '5e+12']), (3e-9, 8e-9, ['4e-09', '6e-09', '8e-09'])):
            with self.subTest(low=low):
                self.assertEqual([text for _, text in value_ticks(low, high)], expected)
        random = np.random.default_rng(2)
        for _ in range(500):
            low = float(random.normal() * 10.0 ** random.integers(-8, 9))
            high = low + float((random.random() + 0.01) * 10.0 ** random.integers(-3, 9))
            values = [value for value, _ in value_ticks(low, high)]
            self.assertTrue(2 <= len(values) <= 6 and low <= values[0] and values[-1] <= high, (low, high, values))


class ChartTests(unittest.TestCase):
    """一张图的分栏、颜色与没有数据时的写法。"""

    def chart(self, signals: list, values: dict, lines: 'dict | None' = None, **options: object) -> tuple:
        """画一张0～10秒的图，每个信号从0秒起一直保持。

        参数: signals (list): CurveSignal；values (dict): 信号名到取值，没有的信号没有数据；lines (dict | None): 阈值；options (object): curve_chart的其余参数。
        返回: (标签, ParsedPage)。异常: 断言失败。
        """
        curves = {signal.name: curve_line(signal, held_steps(records(*((0, values[signal.name]),) if signal.name in values else ()), 20 * SECOND, 0, 10 * SECOND), 0, 10 * SECOND)
                  for signal in signals}
        text = str(curve_chart(signals, curves, lines or {}, 0, 10 * SECOND, **(dict(dated=False, label='l') | options)))
        return text, ParsedPage(text)

    def test_panes(self) -> None:
        """同单位的一栏，不同单位、每个状态类、每个不知道单位的信号各一栏；颜色按给定的先后，单位写在栏的最后一个名称后面。
        预期高度：5栏，每栏名称20、下面8，三个数值栏各100、一个状态栏16（只列出现过的一个状态）……合计5×28+4×100+16=556，再加时间轴38。
        参数: 无。返回: None。异常: 断言失败。"""
        signals = [CurveSignal('a', 'V', SECOND), CurveSignal('m', '1', SECOND, {0: 'off', 1: 'on'}), CurveSignal('b', 'A', SECOND), CurveSignal('c', 'V', SECOND, {}, 1),
                   CurveSignal('u', 'unknown', SECOND), CurveSignal('w', 'unknown', SECOND, {}, 1)]
        text, page = self.chart(signals, dict(a=1.0, m=1.0, b=2.0, c=3.0, u=4.0, w=5.0))
        names = [line for line in page.text_in('text') if line.split(' ')[0] in 'a m b c u w'.split()]
        self.assertEqual(names, ['a', 'c (V)', 'm', 'b (A)', 'u', 'w'])
        self.assertEqual(page.named('svg')[0]['height'], str(5 * 28 + 4 * 100 + 16 + 38))
        self.assertEqual(re.findall(r'<path stroke="(#\w+)" d="', text), [_COLORS[index] for index in (0, 1, 0, 0, 0, 1)])
        self.assertIn('>on</text>', text)
        self.assertNotIn('>off</text>', text)

    def test_no_data_and_limits(self) -> None:
        """没有数据的信号：单独一栏时栏里写no data，与别的同栏时写在名称后面；阈值照画。取值大得算不出坐标时也写明，不出错。
        参数: 无。返回: None。异常: 断言失败。"""
        signals = [CurveSignal('a', 'V', SECOND), CurveSignal('b', 'A', SECOND), CurveSignal('c', 'A', SECOND, {}, 1), CurveSignal('m', '1', SECOND, {0: 'off', 1: 'on'})]
        text, page = self.chart(signals, dict(b=2.0), dict(a=[5.0]))
        self.assertEqual(page.text_in('text').count('no data'), 2)
        self.assertIn('c (no data) (A)', page.text_in('text'))
        # a没有数据，只有一条5的虚线：上下各留5%即0.25，线在正中。
        self.assertRegex(text, r'stroke-dasharray="60 45"[^>]*d="M0 500h10000"')
        text, page = self.chart(signals[:1], dict(a=1.7e308), dict(a=[-1.7e308]))
        self.assertIn('values too large to draw', page.text_in('text'))
        self.assertNotIn('nan', text)
        self.assertNotIn('inf', text)

    def test_many_names_and_close_lines(self) -> None:
        """名称一行放不下时换行，图随着变高；几条虚线挨得很近时，数值仍从上到下排开、不重叠；名称里的标签字符转义。参数: 无。返回: None。异常: 断言失败。"""
        signals = [CurveSignal(f'<b>{index}' + 'x' * 40, 'V', SECOND, {}, index) for index in range(4)]
        text, page = self.chart(signals, {signal.name: 50.0 for signal in signals}, {signals[0].name: [0.0, 50.0, 50.5, 51.0, 100.0]})
        self.assertEqual(page.named('svg')[0]['height'], str(2 * 20 + 100 + 8 + 38))
        found = [(float(values['y']), line) for values, line in zip(page.named('text'), page.text_in('text')) if values['x'] == '1006']
        self.assertEqual([line for _, line in found], ['100', '51', '50.5', '50', '0'])
        self.assertEqual([line_text(value) for value in (1234567.0, -0.1 - 0.2, 100 / 3)], ['1234567', '-0.3', '<title>33.3333333333333</title>33.3333'])
        self.assertTrue(all(other[0] - one[0] >= 10.9 for one, other in zip(found, found[1:])))


class ComparedValueTests(unittest.TestCase):
    """条件里“信号与数值常数比较”的每一处。"""

    def values(self, condition: str) -> list:
        """编译一个条件并取出各处比较。参数: condition (str): 条件。返回: compared_values的结果。异常: 计划的检查错误。"""
        plan = AnalysisPlan.from_dict(dict(
            config_version=4, dataset=dict(name='d'), signals=[dict(item, source='t', valid_for='1s') for item in MEMORY],
            sources=[dict(name='t', source_type='memory', rows=[dict(time='0s', values=dict(c=1.0, s=1.0, n=1, f=True, m=1))])],
            derived=dict(power=dict(expr='current * 2', unit='A')), rules=[dict(name='r', rule_type='condition_duration', minimum_duration='0s', condition=condition)]))
        return compared_values(plan.rules[0].condition.root)

    def test_found(self) -> None:
        """常数在哪一边、连着写、写在and、or、not里、写成算式、整数信号、带单位的都算；换算过单位的换回信号自己的单位：10 m/s即36 km/h。
        参数: 无。返回: None。异常: 断言失败。"""
        for condition, expected in (('current > 100', [('current', 100)]), ('100 < current', [('current', 100)]), ('10 < current < 20', [('current', 10), ('current', 20)]),
                                    ('not (current > 5 or n == 3) and speed > 10', [('current', 5), ('n', 3), ('speed', 10)]), ('current > 2*3', [('current', 6)]), ('current > -3', [('current', -3)]),
                                    ('n > 2.5', [('n', 2.5)]), ('n >= 3', [('n', 3)]), ('current != 0', [('current', 0)]), ('isclose(current, 5, atol=1, rtol=0)', [('current', 5)]),
                                    ('speed > quantity(10, "m/s")', [('speed', 36)]), ('speed > 12.3', [('speed', 12.3)])):
            with self.subTest(condition):
                found = self.values(condition)
                self.assertEqual([name for name, _ in found], [name for name, _ in expected])
                for (_, value), (_, wanted) in zip(found, expected):
                    self.assertAlmostEqual(value, wanted, 9)
        # 信号与常数单位相同时，一位也不能差：图上写的数就是条件里写的数。
        self.assertEqual(self.values('speed > 12.3'), [('speed', 12.3)])

    def test_not_found(self) -> None:
        """先做了运算再比、派生量、状态文字、真假、时间都不算。参数: 无。返回: None。异常: 断言失败。"""
        for condition in ('abs(current) > 3', '-current > 3', 'current + 1 > 3', 'power > 100', 'mode == "on"', 'flag', 'flag == True', 'not flag', 'elapsed > 3', 'current > current + 1'):
            with self.subTest(condition):
                self.assertEqual(self.values(condition), [])


class EventChartTests(RunReportCase, unittest.TestCase):
    """经过真实的分析运行，核对报告里的“Event charts”一块。"""

    def charts(self, text: str) -> list:
        """有图的事件编号。参数: text (str): 页面。返回: 按页面先后的编号。异常: 无。"""
        return [int(number) for number in re.findall(r'<figure id="event-(\d+)">', text)]

    def linked(self, text: str) -> list:
        """事件表里带链接的编号。参数: text (str): 页面。返回: 按表里先后的编号。异常: 断言失败，包括链接的文字与目标不同。"""
        part = re.search(r'<section id="results">.*?</section>', text, re.S)[0]
        found = re.findall(r'<a href="#event-(\d+)">(\d+)</a>', part)
        self.assertTrue(all(target == shown for target, shown in found))
        return [int(shown) for _, shown in found]

    def test_example(self) -> None:
        """例子里的功率，阈值100。规则high的第一个事件[1, 3)：图从0到8秒，一秒1250；取值50、200、50、300、50，7秒起的50保持到图的右边。
        纵轴50～300各让6%即35～315：50在(315−50)÷280×1000=946，200在411，300在54，阈值100在768。底色：[4, 7)在500宽375，自己[1, 3)在125宽250。
        规则jump在24秒的一次：图从19到24秒，一秒2000；7秒的取值早已过期，从20秒画起；纵轴41～209：200在54，50在946；结束那一刻升到200。
        参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text, page = self.report()
        self.assertEqual((self.linked(text), self.charts(text)), ([1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6]))
        first = drawing(text, 1)
        self.assertIn('d="M0 946h1250v-535h2500v535h1250v-892h3750v892h1250"', first)
        self.assertRegex(first, r'stroke-dasharray="60 45"[^>]*d="M0 768h10000"')
        self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="0" width="([\d.]+)" height="128" fill="(#\w+)"', first), [('500.00', '375.00', '#eceff4'), ('125.00', '250.00', '#cdd6e4')])
        self.assertIn('>100</text>', first)
        words = ''.join(line for _, line in ParsedPage(first).texts)
        self.assertIn('Event 1: high', words)
        self.assertIn("1 s to 3 s, 2 s; start file 电压&'.asc, start time in file (s) 1", words)
        self.assertIn('power (W)', words)
        last = drawing(text, 6)
        self.assertIn('d="M2000 54h4000v892h4000v-892h0"', last)
        self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="0" width="([\d.]+)" height="128" fill="(#\w+)"', last), [('998.00', '2.00', '#8593ad')])
        self.assertIn('24 s, a single time; start file b.asc', last)
        # 这一块在最后，前面是目录：按规则分组的链接；没有事件的规则不列。
        sections = re.findall(r'<section id="(\w[\w-]*)">', text)
        self.assertEqual(sections[sections.index('quality'):][:3], ['quality', 'exports', 'charts'])
        part = ParsedPage(re.search(r'<section id="charts">.*?</section>', text, re.S)[0])
        self.assertEqual(part.text_in('h3'), ['high', 'jump'])
        self.assertEqual(part.references, [f'#event-{number}' for number in range(1, 7)])
        self.assertIn('An event number with a link leads to a chart of that event. The first 50 events of each rule have one.', page.text_in('p'))

    def other_file(self, condition: str, **changes: object) -> dict:
        """另写一个文件，两个信号的有效期、断开、无效、状态都有，见test_states_and_gaps。参数: condition (str): 规则hot的条件；changes (object): 换掉的顶层字段。返回: write的参数。异常: OSError。"""
        frames = ((0, 50, 0), (1, 150, 1), (2, 9999, 1), (3, 150, 0), (3, 250, 1), (4, 250, 1), (5, 50, 1), (9.5, 50, 7), (11, 50, 0))
        lines = [f'{second:.6f} 1 200 Rx d 3 {power * 2 % 256:02X} {power * 2 // 256:02X} {state:02X}\n' for second, power, state in frames]
        (self.root / 'c.asc').write_text('date Mon Jan 01 08:00:00.000 2024\nbase hex  timestamps absolute\n' + ''.join(lines), encoding='ascii')
        signal = lambda name, title, **more: dict(name=name, field=dict(channel=1, frame_id='0x200', signal=title), same_time_policy='last_by_sequence', **more)
        return dict(sources=[dict(name='bus', paths=['c.asc'], dbc_by_channel={'1': 'x.dbc'})],
                    signals=[signal('power', 'Power', valid_for='2500ms', valid_range=[0, 1000]), signal('state', 'State', valid_for='1500ms')],
                    rules=[dict(name='hot', rule_type='condition_duration', condition=condition, minimum_duration='0s')], windows=[], calculations=[]) | changes

    def test_states_and_gaps(self) -> None:
        """状态信号没有写dtype，按数读入，条件里与状态文字比较。手算：事件[3, 5)，图从0到10秒，一秒1000。功率：0秒50、1秒150、2秒无效（断开）、3秒的后一帧250、5秒50只画到7.5秒、9.5秒50到右边；
        纵轴50～250各让12即38～262：50在946，150在500，250在54，阈值200在277。状态单独一栏，从上到下是取值表里没有的7（80）、on（240）、off（400）：
        5秒的on只画到6.5秒。写成dtype: enum时，7是无效的一次，不画，另两行上移。状态栏没有虚线。参数: 无。返回: None。异常: 断言失败。"""
        plan = self.other_file('power > 200 and state == "<b>on&"')
        for kind, path, names in (('int64', 'M0 400h1000v-160h5500M9500 80h500', {'<b>on&', 'off', '7'}), ('enum', 'M0 240h1000v-160h5500', {'<b>on&', 'off'})):
            with self.subTest(kind):
                plan['signals'][1]['dtype'] = kind
                self.run_plan(config=self.write('c.json', **plan))
                text = self.report()[0]
                self.assertEqual(self.charts(text), [1])
                figure = drawing(text, 1)
                self.assertIn('d="M0 946h1000v-446h1000M3000 54h2000v892h2500M9500 946h500"', figure)
                self.assertIn(f'd="{path}"', figure)
                self.assertRegex(figure, r'stroke-dasharray="60 45"[^>]*d="M0 277h10000"')
                self.assertEqual(figure.count('stroke-dasharray'), 1)
                page = ParsedPage(figure)
                self.assertEqual({line for line in page.text_in('text') if line in ('<b>on&', 'off', '7', 'state', 'power (W)')}, names | {'state', 'power (W)'})
                self.assertEqual(page.named('svg')[0]['height'], str(28 + 16 * len(names) + 28 + 100 + 38))
                self.set_aside(kind)

    def overview(self, text: str) -> str:
        """时间线那一块里总览的图。参数: text (str): 页面。返回: 标签；没有总览时为空文字。异常: 断言失败，包括有几张。"""
        part = re.search(r'<section id="timeline">.*?</section>', text, re.S)[0]
        found = [figure for figure in re.findall(r'<figure>.*?</figure>', part, re.S) if 'Signals over the whole time range' in figure]
        self.assertLessEqual(len(found), 1)
        return found[0] if found else ''

    def test_overview(self) -> None:
        """时间范围是0～10秒，与事件图相同，所以总览的曲线、虚线与test_states_and_gaps手算的事件图相同；与时间线同宽、刻度的位置相同，没有底色。
        信号超过上限时写明没画哪些；读不出取值时写原因，事件图照常；没有事件有图时没有总览。参数: 无。返回: None。异常: 断言失败。"""
        plan = self.other_file('power > 200 and state == "<b>on&"', dataset=dict(name='pack', domain=dict(start='0s', end='10s')))
        self.run_plan(config=self.write('c.json', **plan))
        text = self.report()[0]
        figure = self.overview(text)
        for path in ('M0 946h1000v-446h1000M3000 54h2000v892h2500M9500 946h500', 'M0 400h1000v-160h5500M9500 80h500', 'M0 277h10000'):
            self.assertIn(f'd="{path}"', figure)
        self.assertNotIn('<rect', figure)
        self.assertIn('A dashed line is a value that a rule compares the signal with.', figure)
        timeline = re.search(r'<svg .*?</svg>', text, re.S)[0]
        self.assertEqual(*(re.findall(r'<text x="([\d.]+)" y="\d+">(\d+ s)</text>', part) for part in (timeline, figure)))
        self.assertEqual(*(ParsedPage(part).named('svg')[0]['width'] for part in (timeline, figure)))
        self.set_aside('one')
        with patch('chronaxis.report.curves.OVERVIEW_SIGNALS', 1):
            self.run_plan(config=self.write('c.json', **plan))
        self.assertRegex(self.overview(self.report()[0]), 'Only 1 of the 2 signals are drawn; not drawn: (power|state)<')
        self.set_aside('two')
        with patch('chronaxis.execution.curve_capture.CurveReader.chunks', side_effect=OSError(5, 'Input/output error')):
            self.run_plan(config=self.write('c.json', **plan))
        text = self.report()[0]
        self.assertEqual((self.overview(text), self.charts(text)), ('', [1]))
        self.assertIn('could not be read back from the temporary folder: Input/output error', text)
        self.set_aside('three')
        self.run_plan(config=self.write('c.json', **self.other_file('power > 900')))
        text = self.report()[0]
        self.assertEqual(self.charts(text), [])
        self.assertNotIn('Signals over the whole time range', text)

    def test_number_of_charts(self) -> None:
        """每条规则至多min(50, 200÷规则条数)个，至少一个；超过200条规则时只画前200条的。上限改小了核对：上限2、合计5、三条规则，每条1个（5÷3取整）；
        两条规则时每条2个；规则比合计还多时，只画配置里最前面几条的，表下面写明。表里的链接都指向有的图。参数: 无。返回: None。异常: 断言失败。"""
        rules = [dict(name=name, rule_type='rising_edge', condition='power > 100') for name in ('zeta', 'beta', 'alpha')]
        cases = ((rules, 5, 'The first event of each rule has one.', dict(zeta=1, beta=1, alpha=1)), (rules[:2], 5, 'The first 2 events of each rule have one.', dict(zeta=2, beta=2)),
                 (rules, 2, 'The first event of each of the first 2 rules has one.', dict(zeta=1, beta=1)))
        for index, (chosen, total, words, expected) in enumerate(cases):
            with self.subTest(words), patch('chronaxis.report.curves.ALL_EVENTS', total), patch('chronaxis.report.curves.RULE_EVENTS', 2):
                self.run_plan(config=self.write('n.json', rules=chosen, windows=[], calculations=[]))
                text, page = self.report()
                self.assertIn('An event number with a link leads to a chart of that event. ' + words, page.text_in('p'))
                rows = self.table('event_results')
                number, rule = rows[0].index('Event no.'), rows[0].index('Rule')
                wanted = {name: [int(row[number]) for row in rows[1:] if row[rule] == name][:count] for name, count in expected.items()}
                self.assertEqual(self.linked(text), sorted(sum(wanted.values(), [])))
                # 图按配置里规则的先后，不按结果表的先后。
                self.assertEqual(self.charts(text), sum(wanted.values(), []))
                self.set_aside(f'kept{index}')

    def test_fifty_events(self) -> None:
        """真的有六十个事件：功率每秒在50与200之间换一次，120秒，规则只有一条。预期前50个有图，表里另外10个没有链接；图里的底色只有看得见的事件。
        参数: 无。返回: None。异常: 断言失败。"""
        lines = [f'{second}.000000 1 200 Rx d 3 {50 * 2 if second % 2 == 0 else 200 * 2 - 256:02X} {second % 2:02X} 00\n' for second in range(121)]
        (self.root / 'd.asc').write_text('date Mon Jan 01 08:00:00.000 2024\nbase hex  timestamps absolute\n' + ''.join(lines), encoding='ascii')
        self.run_plan(config=self.write('d.json', sources=[dict(name='bus', paths=['d.asc'], dbc_by_channel={'1': 'x.dbc'})], windows=[], calculations=[],
                                        rules=[dict(name='high', rule_type='condition_duration', condition='power > 100', minimum_duration='0s')]))
        text = self.report()[0]
        self.assertEqual((self.linked(text), self.charts(text)), ([*range(1, 51)], [*range(1, 51)]))
        self.assertEqual(len(self.table('event_results')), 61)
        # 第10个事件[19, 20)：图从14到25秒，看得见的是[15,16)、[17,18)、[21,22)、[23,24)与它自己。
        self.assertEqual(drawing(text, 10).count('fill="#eceff4"'), 4)
        self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="0" width="([\d.]+)"[^>]*fill="#cdd6e4"', drawing(text, 10)), [('454.55', '90.90')])

    def test_too_many_signals(self) -> None:
        """规则用到的信号超过一张图的上限时画前几个，图下写明没画哪些。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.report.curves.CHART_SIGNALS', 1):
            self.run_plan(config=self.write('c.json', **self.other_file('power > 200 and state == "<b>on&"')))
        figure = ParsedPage(drawing(self.report()[0], 1))
        named = [line for line in figure.text_in('text') if line in ('state', 'power (W)')]
        self.assertEqual(len(named), 1)
        self.assertEqual(figure.text_in('figcaption'), ['Not drawn, more than 1 signals: ' + ('power' if named == ['state'] else 'state')])

    def test_order_of_signals(self) -> None:
        """一张图里信号的先后：规则自己用到的照signals里定义的先后，不照名称的字母（s10不在s5前面），也不照条件里书写的先后；另外指定的排在后面，照它书写的先后。
        超过上限时略去的是靠后的。参数: 无。返回: None。异常: 断言失败。"""
        lines = [f'{second}.000000 1 100 Rx d 8 ' + ' '.join(f'{(second + byte) % 9:02X}' for byte in range(8)) + '\n' for second in range(12)]
        (self.root / 's.asc').write_text('date Mon Jan 01 08:00:00.000 2024\nbase hex  timestamps absolute\n' + ''.join(lines), encoding='ascii')
        plan = dict(sources=[dict(name='bus', paths=['s.asc'])], windows=[], calculations=[],
                    signals=[dict(name=f's{number}', valid_for='5s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=number % 8))) for number in range(13)],
                    rules=[dict(name='many', rule_type='condition_duration', condition='s12 >= 0 and s5 > 3 and s10 >= 0 and s11 >= 0', minimum_duration='0s')],
                    outputs=dict(signal_csv=dict(signals=['s5']), html_report=dict(extra_signals=['s9', 's11', 's2'])))
        shown = lambda: [line.split()[0] for line in ParsedPage(drawing(self.report()[0], 1)).text_in('text') if re.fullmatch(r's\d+( \(.*\))?', line)]
        self.run_plan(config=self.write('s.json', **plan))
        self.assertEqual(shown(), ['s5', 's10', 's11', 's12', 's9', 's2'])
        self.set_aside('kept')
        with patch('chronaxis.report.curves.CHART_SIGNALS', 3):
            self.run_plan(config=self.write('s.json', **plan))
        self.assertEqual(shown(), ['s5', 's10', 's11'])
        self.assertIn('Not drawn, more than 3 signals: s12, s9, s2', self.report()[0])

    def test_shades_of_single_times(self) -> None:
        """只有一个时刻的事件，前后都写0：图前后各加了半秒，落在里面的别的事件都有竖线，包括没有图的。信号每0.1秒在0、1之间跳一次，121帧，60次上升沿。
        第50个在9.9秒，图从9.4到10.4秒：9.5、9.7、10.1、10.3秒的四条在100、300、700、900（各宽两像素，左边差一像素），自己的在500。
        参数: 无。返回: None。异常: 断言失败。"""
        lines = [f'{tick / 10:.6f} 1 100 Rx d 1 {tick % 2:02X}\n' for tick in range(121)]
        (self.root / 'e.asc').write_text('date Mon Jan 01 08:00:00.000 2024\nbase hex  timestamps absolute\n' + ''.join(lines), encoding='ascii')
        self.run_plan(config=self.write('e.json', sources=[dict(name='bus', paths=['e.asc'])], windows=[], calculations=[],
                                        signals=[dict(name='level', valid_for='1s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))],
                                        rules=[dict(name='up', rule_type='rising_edge', condition='level > 0')], outputs=dict(signal_csv=dict(signals=['level']), html_report=dict(pre='0s', post='0s'))))
        text = self.report()[0]
        self.assertEqual((len(self.table('event_results')), self.charts(text)), (61, [*range(1, 51)]))
        figure = drawing(text, 50)
        self.assertIn('9.9 s, a single time', figure)
        self.assertEqual([round(float(x)) for x in re.findall(r'<rect x="([\d.]+)" y="0" width="2.00" [^>]*fill="#c9d0dc"', figure)], [99, 299, 699, 899])
        self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="0" width="2.00" [^>]*fill="#8593ad"', figure), ['499.00'])

    def test_events_without_signals(self) -> None:
        """只有时间比较的规则没有信号可画：没有图、没有链接；同一份计划里别的规则照常，表下那句话把有事件的这种规则列出来，没有事件的不列。
        一个有图的都没有时不写那句话。参数: 无。返回: None。异常: 断言失败。"""
        rules = [dict(name='later', rule_type='condition_duration', condition='elapsed > 3', minimum_duration='0s'), dict(name='jump', rule_type='rising_edge', condition='power > 100'),
                 dict(name='never', rule_type='condition_duration', condition='elapsed > 1000', minimum_duration='0s'), dict(name='early', rule_type='condition_duration', condition='elapsed < 2', minimum_duration='0s')]
        self.run_plan(config=self.write('t.json', rules=rules, windows=[], calculations=[]))
        text = self.report()[0]
        numbers = [int(row[0]) for row in self.table('event_results')[1:] if row[1] == 'jump']
        self.assertEqual((self.linked(text), self.charts(text), len(numbers)), (numbers, numbers, 3))
        self.assertIn('An event number with a link leads to a chart of that event. The first 50 events of each rule have one, except for rules whose conditions use no signals: later, early.',
                      ParsedPage(text).text_in('p'))
        self.set_aside('kept')
        self.run_plan(config=self.write('u.json', rules=rules[:1], windows=[], calculations=[]))
        text = self.report()[0]
        self.assertEqual((self.linked(text), self.charts(text)), ([], []))
        self.assertNotIn('Event charts', text)
        self.assertNotIn('An event number with a link', text)

    def test_reasons_without_curves(self) -> None:
        """读取时就没有留下曲线：没有链接、没有这一块，提示里写原因。整理结果表时才让出：已经写出的链接仍有去处，那里写明没有图。
        同一个结果再写一次，两份报告除时间外逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        plan = AnalysisPlan.from_dict(self.loaded())
        with AnalysisRunner().run(plan, work_dir=self.root / 'w1') as result:
            capture = result._report_facts.curves.capture
            once, twice = (result.write(self.root / name).html_report.read_text(encoding='utf-8') for name in ('one', 'two'))
            plain = lambda text: re.sub(r'\d{8}_\d{6}_\d{6}', 'STAMP', re.sub(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \+08:00|<td>[\d.]+ s</td>', 'TIME', text)).replace('two', 'one')
            self.assertEqual(plain(once), plain(twice))
            from chronaxis.report.run_page import RunReport
            reason = ['This report has no curves. The temporary disk budget (execution.spool_quota_bytes) left no room for the curve data.']
            original = RunReport.write

            def given_up(report: RunReport, *arguments: object) -> object:
                """表都整理好、还没有拼页面时放弃曲线。参数: report (RunReport): 报告；arguments (object): 原参数。返回: 原返回值。异常: 原异常。"""
                capture.give_up('disk')
                return original(report, *arguments)
            with patch.object(RunReport, 'write', given_up):
                text = result.write(self.root / 'three').html_report.read_text(encoding='utf-8')
            page = check_offline(self, text)
            self.assertEqual((self.linked(text), self.charts(text)), ([1, 2, 3, 4, 5, 6], []))
            self.assertIn('These events have no chart; the reason is under Notes.', page.text_in('p'))
            self.assertNotIn('An event number with a link', text)
            self.assertEqual(reason, [line for line in page.text_in('li') if line.startswith('This report has no curves.')])
            text = result.write(self.root / 'four').html_report.read_text(encoding='utf-8')
        page = check_offline(self, text)
        self.assertEqual((self.linked(text), self.charts(text)), ([], []))
        self.assertNotIn('Event charts', text)
        self.assertEqual(reason, [line for line in page.text_in('li') if line.startswith('This report has no curves.')])

    def test_curve_data_that_cannot_be_read_back(self) -> None:
        """画到第3张图时读不出留下的取值：前两张照常，后面的各留一个位置，写明原因；发布照常完成。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.execution.curve_capture import CurveReader
        original, calls = CurveReader.between, []

        def between(reader: CurveReader, *arguments: object) -> np.ndarray:
            """第3次起报错。参数: reader (CurveReader): 读取的对象；arguments (object): 原参数。返回: 原返回值。异常: OSError。"""
            calls.append(arguments)
            if len(calls) > 2:
                raise OSError(5, 'Input/output error')
            return original(reader, *arguments)
        with patch.object(CurveReader, 'between', between):
            self.run_plan()
        text, page = self.report()
        self.assertEqual((len(calls), self.linked(text), self.charts(text)), (3, [1, 2, 3, 4, 5, 6], [1, 2]))
        self.assertEqual([line for line in page.text_in('p') if line.endswith('no chart')], [f'Event {number}: no chart' for number in range(3, 7)])
        self.assertIn('so the events from here on have no chart: Input/output error', text)

    def loaded(self) -> dict:
        """读回例子的配置，路径换成完整路径，好在本进程里直接编成计划。参数: 无。返回: 配置dict。异常: OSError。"""
        raw = json.loads(self.config.read_text(encoding='utf-8'))
        raw['sources'][0]['paths'] = [str(self.root / name) for name in raw['sources'][0]['paths']]
        raw['sources'][0]['dbc_by_channel'] = {'1': str(self.root / 'x.dbc')}
        return raw

    def options(self, value: object, **changes: object) -> HTMLReportOptions:
        """写一份配置并加载。参数: value (object): outputs.html_report；changes (object): 换掉的顶层字段。返回: 编好的HTMLReportOptions。异常: 配置的检查错误。"""
        return load_analysis_plan(self.write('o.json', outputs=dict(html_report=value), **changes)).outputs.report_options

    def test_configuration(self) -> None:
        """outputs.html_report写成一段：各项都可以不写，默认画曲线、不多画信号、前后各5秒；时长的写法与窗口相同，可以是0。
        写错时指明位置：不认识的键、不是真假、负的时长、没有单位的时长、重复的名字；多画的信号写错时列出可用的名字，写了派生量、处理后的信号时说明原因。
        参数: 无。返回: None。异常: 断言失败。"""
        for value, expected in ((True, HTMLReportOptions()), ({}, HTMLReportOptions(True, (), 5 * SECOND, 5 * SECOND)), (dict(curves=False), HTMLReportOptions(False)),
                                (dict(extra_signals=['state', 'power'], pre='0s', post='1500ms'), HTMLReportOptions(True, ('state', 'power'), 0, 3 * SECOND // 2))):
            with self.subTest(value=value):
                self.assertEqual(self.options(value), expected)
        more = dict(derived=dict(double=dict(expr='power * 2')), transforms=[dict(name='smooth', operation='rolling_time_mean', expr='power', window='1s', step='1s')])
        for value, place, words in ((dict(curve=True), 'curve', 'unknown field: curve'), (dict(curves='yes'), 'curves', 'must be true/false'), (dict(pre='-1s'), 'pre', 'does not have the required format'),
                                    (dict(post=5), 'post', 'must be text'), (dict(post='5'), 'post', 'does not have the required format'), (dict(extra_signals='power'), 'extra_signals', 'must be list'),
                                    (dict(extra_signals=['power', 'state', 'power']), 'extra_signals[2]', 'power is listed more than once; current value: "power". Fix: list each signal once'),
                                    (dict(extra_signals=['power', 'Power']), 'extra_signals[1]', 'Power is not defined under signals; current value: "Power". Fix: available: power, state'),
                                    (dict(extra_signals=['double']), 'extra_signals[0]', 'double is a derived signal; the report draws only signals that are defined under signals; current value: "double". Fix: available: power, state'),
                                    (dict(extra_signals=['smooth']), 'extra_signals[0]', 'smooth is the result of a transform; the report draws only')):
            with self.subTest(value=value), self.assertRaises(PlanValidationError) as caught:
                self.options(value, **more)
            self.assertIn('$.outputs.html_report.' + place, str(caught.exception))
            self.assertIn(words, str(caught.exception))

    def test_pre_post_and_more_signals(self) -> None:
        """事件[1, 3)前0.5秒、后1秒：图从0.5到4秒，一秒10000÷3.5。取值50、200、50：1秒在1429，3秒在7143，到10000，4秒那一刻升到300；
        纵轴35～315，50在946，200在411，300在54。规则没有用到的state照配置多画在下面，
        它的有效期1.5秒，每秒一次，不断开。前后都写0时图正好是事件的起止，3秒那一刻降到50；
        只有一个时刻的事件前后各画半秒。参数: 无。返回: None。异常: 断言失败。"""
        options = dict(extra_signals=['state'], pre='500ms', post='1s')
        self.run_plan(config=self.write('p.json', outputs=dict(html_report=options)))
        figure = drawing(self.report()[0], 1)
        self.assertIn('d="M0 946h1429v-535h5714v535h2857v-892h0"', figure)
        self.assertIn('d="M0 80h10000"', figure)
        self.assertEqual([line for line in ParsedPage(figure).text_in('text') if line in ('state', 'power (W)')], ['power (W)', 'state'])
        self.set_aside('one')
        self.run_plan(config=self.write('q.json', outputs=dict(html_report=dict(pre='0s', post='0s'))))
        text = self.report()[0]
        self.assertIn('d="M0 54h10000v892h0"', drawing(text, 1))
        # 事件4是规则jump在1秒的一次：图从0.5到1.5秒，取值50升到200正在正中。
        self.assertIn('d="M0 946h5000v-892h5000"', drawing(text, 4))

    def test_without_curves(self) -> None:
        """curves写false：报告照写，没有曲线与链接，与--no-report以外的其他内容相同；不加载画曲线的代码由test_curve_capture核对。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan(config=self.write('w.json', outputs=dict(html_report=dict(curves=False))))
        text = self.report()[0]
        self.assertEqual((self.linked(text), self.charts(text)), ([], []))
        for words in ('Event charts', 'An event number with a link', 'Signals over the whole time range', 'has no curves'):
            self.assertNotIn(words, text)
        self.assertIn('Event timeline', text)

    def test_more_signals_keep_the_whole_batch_path(self) -> None:
        """配置里多画一个不参与任何计算的信号：仍走整批处理，事件与计算结果表逐字节不变，计划身份不变。参数: 无。返回: None。异常: 断言失败。"""
        reasons, tables, identities = [], [], []
        original = column_session.column_session_reason

        def noted(session: object) -> 'str | None':
            """记下走哪条路。参数: session (object): 会话。返回: 原返回值，None是整批处理。异常: 无。"""
            reasons.append(original(session))
            return reasons[-1]
        for index, value in enumerate((False, True, dict(extra_signals=['state']))):
            # 去掉用到state的规则，别的计算本来就没有用它。
            config = self.write('m.json', rules=[dict(name='high', rule_type='condition_duration', condition='power > 100', minimum_duration='0s')], windows=[],
                                calculations=[dict(name='mean', operation='sample_mean', expr='power')], outputs=dict(html_report=value))
            identities.append(load_analysis_plan(config).identity)
            with patch.object(column_session, 'column_session_reason', noted):
                self.run_plan(config=config)
            tables.append({path.name.split('_2')[0]: path.read_bytes() for path in self.output.glob('*_results_*.csv')})
            self.assertEqual(len(tables[-1]), 2)
            if index == 2:
                self.assertIn('>state</text>', drawing(self.report()[0], 1))
            self.set_aside(f'kept{index}')
        self.assertEqual(reasons, [None, None, None])
        self.assertEqual((tables[1], tables[2]), (tables[0], tables[0]))
        self.assertEqual(len(set(identities)), 1)

    def test_explain_and_resolve(self) -> None:
        """explain写出曲线的几项与来源；没有规则、关了报告时不写。resolve --defaults把写成一段时没写的几项补上，补好的配置编出同样的设置；写成true的不展开。
        参数: 无。返回: None。异常: 断言失败。"""
        for value, line in ((True, 'curves in the HTML report=on (default); extra_signals=none (default); pre=5s (default); post=5s (default)'),
                            (dict(extra_signals=['state'], pre='500ms'), 'curves in the HTML report=on (default); extra_signals=state (set in config); pre=500ms (set in config); post=5s (default)'),
                            (dict(curves=False, pre='1s'), 'curves in the HTML report=off (set in config)')):
            with self.subTest(value=value):
                code, out, _ = self.cli('explain', self.write('e.json', outputs=dict(html_report=value)))
                self.assertEqual(code, 0)
                self.assertIn(line, [item.strip() for item in out.splitlines()])
        for changes in (dict(outputs=dict(html_report=False)), dict(rules=[], windows=[], calculations=[])):
            self.assertNotIn('curves in the HTML report', self.cli('explain', self.write('e.json', **changes))[1])
        for value, expected in ((dict(post='1s'), dict(curves=True, extra_signals=[], pre='5000000000ns', post='1s')), (True, True)):
            path = self.write('r.json', outputs=dict(html_report=value))
            code, out, err = self.cli('config', 'resolve', path, '--defaults', '--format', 'json')
            self.assertEqual((code, err), (0, ''))
            document = json.loads(out)
            self.assertEqual(document['outputs']['html_report'], expected)
            self.assertEqual(AnalysisPlan.from_dict(document).outputs.report_options, load_analysis_plan(path).outputs.report_options)

    def test_range_limits_the_chart(self) -> None:
        """写了时间范围：图只画到范围为止。范围2～6秒里事件[2, 3)与[4, 6)，第二张图从2秒画到6秒。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan(config=self.write('r.json', dataset=dict(name='pack', domain=dict(start='2s', end='6s')), windows=[], calculations=[],
                                        rules=[dict(name='high', rule_type='condition_duration', condition='power > 100', minimum_duration='0s')]))
        text = self.report()[0]
        self.assertEqual(self.charts(text), [1, 2])
        # 一秒2500：2秒的200、3秒的50、4秒起的300画到6秒；纵轴50～300。
        for number, own in ((1, ('0.00', '250.00')), (2, ('500.00', '500.00'))):
            self.assertIn('d="M0 411h2500v535h2500v-892h5000"', drawing(text, number))
            self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="0" width="([\d.]+)"[^>]*fill="#cdd6e4"', drawing(text, number)), [own])


if __name__ == '__main__':
    unittest.main()
