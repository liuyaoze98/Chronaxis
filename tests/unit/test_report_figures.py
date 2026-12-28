"""HTML报告的小图（HTML-REPORT-01/A2）：横坐标换算、刻度选择、按像素合并，以及写成的SVG。

2026-12-28 | [school] liuyaoze。
输入: 测试里直接写的整数纳秒与宽度（合成）。
输出: 对坐标、刻度与SVG标签的断言；SVG用标准库html.parser解析（report_page_check）。
预期依据: 全部手算，算式写在各用例的说明里。坐标单位是百分之一像素；多数用例取“100纳秒对应10像素”，
    即1纳秒等于10个单位，每个像素列10纳秒，能直接口算。
约束: 只在内存里算，不落盘。
"""

import io
import random
import re
import unittest

from chronaxis.report.figures import (Chart, ChartRow, RowShaper, RowShapes, block_chart, coordinate, drawn_range, merged_columns, row_shapes,
                                      time_position, time_ticks)
from chronaxis.report.page import Figure, Header, Markup, Section, State, write_page
from report_page_check import ParsedPage, check_offline

SECOND = 1_000_000_000
HOUR = 3600 * SECOND
# 2026-07-03 15:59:16，不带时区的当地时间纳秒（1783094356秒）；这一天零点是1783036800秒。
MOMENT = 1783094356 * SECOND


def texts(ticks: tuple) -> list:
    """取出各刻度的文字。参数: ticks (tuple): time_ticks的返回。返回: 文字列表。异常: 无。"""
    return [tick.text for tick in ticks]


class TimePositionTests(unittest.TestCase):
    """时间到横坐标的换算。"""

    def test_hand_computed_positions(self):
        """0～10秒画成1000像素：2.5秒在250.00像素。1小时画成1000像素：第1秒在1000÷3600＝0.2778像素，四舍五入成0.28。
        纪元秒那么大的时间也不丢精度。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(time_position(5 * SECOND // 2, 0, 10 * SECOND, 1000), 25000)
        self.assertEqual(time_position(MOMENT + SECOND, MOMENT, MOMENT + HOUR, 1000), 28)
        # 10分之7小时再加1纳秒：700像素零一点点，仍是700.00。
        self.assertEqual(time_position(MOMENT + HOUR * 7 // 10 + 1, MOMENT, MOMENT + HOUR, 1000), 70000)

    def test_rounding_is_half_up(self):
        """1像素宽（100个单位）：3等分处是33.3与66.7，取33与67；8等分处是12.5与37.5，正好一半时进一，取13与38。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual([time_position(time, 0, 3, 1) for time in range(4)], [0, 33, 67, 100])
        self.assertEqual([time_position(time, 0, 8, 1) for time in (1, 3)], [13, 38])

    def test_outside_and_zero_length_ranges(self):
        """范围外的按边界算；起止相同时前后各加半秒，这个时刻在正中；结束早于开始时报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual([time_position(time, 100, 200, 10) for time in (0, 100, 200, 999)], [0, 0, 1000, 1000])
        self.assertEqual(drawn_range(7, 7), (7 - SECOND // 2, 7 + SECOND // 2))
        self.assertEqual(drawn_range(*drawn_range(7, 7)), drawn_range(7, 7))
        self.assertEqual(time_position(7, 7, 7, 1000), 50000)
        with self.assertRaisesRegex(ValueError, 'before its start'):
            time_position(1, 2, 1, 10)


class TimeTickTests(unittest.TestCase):
    """刻度的间隔、位置与文字。需要的像素＝7×字符数＋14。"""

    def test_milliseconds(self):
        """0～12毫秒、1000像素：文字'0.012 s'7个字符，需要63像素；0.5毫秒只有41.7像素，1毫秒有83.3像素，取1毫秒，共13个。参数: 无。返回: None。异常: 断言失败。"""
        ticks = time_ticks(0, 12_000_000, 1000, False)
        self.assertEqual(texts(ticks), [f'0.{index:03d} s' for index in range(13)])
        self.assertEqual([tick.x for tick in ticks][:4], [0, 8333, 16667, 25000])
        self.assertEqual({tick.date for tick in ticks}, {''})

    def test_seconds_start_and_end_between_ticks(self):
        """3～88秒、1000像素（每秒11.76像素）：'88 s'4个字符，需要42像素；2秒23.5像素不够，5秒58.8像素够。
        第一个不早于3秒的整5秒是5秒，最后一个不晚于88秒的是85秒。5秒的横坐标＝2÷85×1000＝23.53。参数: 无。返回: None。异常: 断言失败。"""
        ticks = time_ticks(3 * SECOND, 88 * SECOND, 1000, False)
        self.assertEqual(texts(ticks), [f'{second} s' for second in range(5, 86, 5)])
        self.assertEqual((ticks[0].x, ticks[-1].x), (2353, 96471))

    def test_ticks_on_both_ends_are_kept(self):
        """0～10秒、200像素（每秒20像素）：'10 s'需要42像素，2秒40像素不够，5秒够；0、5、10都是刻度，10秒在最右边。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual([(tick.time_ns, tick.x) for tick in time_ticks(0, 10 * SECOND, 200, False)],
                         [(0, 0), (5 * SECOND, 10000), (10 * SECOND, 20000)])

    def test_hours_without_and_with_a_date(self):
        """7小时、1000像素。没有日期：始终写秒，'25200 s'7个字符需要63像素，1000秒39.7像素不够，取2000秒。
        有日期：文字5个字符但至少按日期的10个算，需要84像素；30分钟71.4像素不够，取1小时；
        16:00在开始后44秒，横坐标＝44÷25200×1000＝1.746，取1.75。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(texts(time_ticks(0, 7 * HOUR, 1000, False)), [f'{second} s' for second in range(0, 24001, 2000)])
        ticks = time_ticks(MOMENT, MOMENT + 7 * HOUR, 1000, True)
        self.assertEqual(texts(ticks), [f'{hour}:00' for hour in range(16, 23)])
        self.assertEqual(ticks[0].x, 175)
        self.assertEqual([tick.date for tick in ticks], ['2026-07-03'] + [''] * 6)

    def test_seconds_and_fractions_with_a_date(self):
        """有日期。90秒：'15:59:16'8个字符，按10个算需要84像素，5秒55.6像素不够，取10秒，跨过整点写16:00:00。
        1秒：0.1秒正好100像素，'15:59:16.0'10个字符需要84像素，够；0.05秒是11个字符、50像素，不够。参数: 无。返回: None。异常: 断言失败。"""
        ticks = time_ticks(MOMENT, MOMENT + 90 * SECOND, 1000, True)
        self.assertEqual(texts(ticks), ['15:59:20', '15:59:30', '15:59:40', '15:59:50', '16:00:00', '16:00:10', '16:00:20', '16:00:30', '16:00:40'])
        ticks = time_ticks(MOMENT, MOMENT + SECOND, 1000, True)
        self.assertEqual(texts(ticks)[:3] + texts(ticks)[-1:], ['15:59:16.0', '15:59:16.1', '15:59:16.2', '15:59:17.0'])

    def test_several_days(self):
        """有日期。3天：6小时83.3像素，不到需要的84像素，取12小时；第一个刻度和每次换日都带日期。
        40天：每天25像素，2天50像素不够，5天125像素够；间隔是整天时文字本身就是日期。参数: 无。返回: None。异常: 断言失败。"""
        ticks = time_ticks(MOMENT, MOMENT + 72 * HOUR, 1000, True)
        self.assertEqual([(tick.text, tick.date) for tick in ticks],
                         [('00:00', '2026-07-04'), ('12:00', ''), ('00:00', '2026-07-05'), ('12:00', ''), ('00:00', '2026-07-06'), ('12:00', '')])
        ticks = time_ticks(MOMENT, MOMENT + 40 * 24 * HOUR, 1000, True)
        self.assertEqual(texts(ticks)[:2], ['2026-07-06', '2026-07-11'])
        self.assertEqual({tick.date for tick in ticks}, {''})

    def test_negative_zero_length_and_narrow_ranges(self):
        """开始前的时间写负号；起止相同时正中有刻度；画图区窄得放不下一个间隔时没有刻度，不报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(texts(time_ticks(-2 * SECOND, 2 * SECOND, 300, False)), ['-2 s', '-1 s', '0 s', '1 s', '2 s'])
        middle = [tick for tick in time_ticks(MOMENT, MOMENT, 1000, True) if tick.x == 50000]
        self.assertEqual([tick.text for tick in middle], ['15:59:16.0'])
        self.assertEqual(time_ticks(3 * SECOND, 4 * SECOND, 10, False), ())


class RowShapeTests(unittest.TestCase):
    """一行里的色块、竖线与合并。画图范围0～100纳秒、10像素：1纳秒＝10个单位，一列＝10纳秒。"""

    def shapes(self, items: list, limit: int = 100) -> RowShapes:
        """按上面的范围算一行。参数: items (list): 各事件；limit (int): 上限。返回: RowShapes。异常: 被测代码的异常。"""
        return row_shapes(iter(items), 0, 100, 10, limit)

    def test_positions_and_widths_one_by_one(self):
        """[20,50)→横坐标2.00、宽3.00像素；[50,75)紧接着它，从5.00起、宽2.50；点40→4.00；[30,30)没有长度，按点画。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(self.shapes([(20, 50), (50, 75), (40, None), (30, 30)]),
                         RowShapes(((200, 300), (500, 250)), (400, 300), False))

    def test_blocks_outside_and_across_the_edges(self):
        """范围外：[-10,0)、[100,120)与点-1、101都不画（右端不含、左端含）；点0与点100画在两端。
        跨边界：[-10,30)从0起、宽3.00；[90,130)从9.00起、宽1.00；[-5,500)整行。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(self.shapes([(-10, 0), (100, 120), (-1, None), (101, None)]), RowShapes((), (), False))
        self.assertEqual(self.shapes([(0, None), (100, None)]).points, (0, 1000))
        self.assertEqual(self.shapes([(-10, 30), (90, 130), (-5, 500)]).blocks, ((0, 300), (900, 100), (0, 1000)))

    def test_short_blocks_stay_visible(self):
        """[60,61)本来只有0.10像素，画成1像素；[99,100)在最右边，往左移到贴着右边界，从9.00起。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(self.shapes([(60, 61), (99, 100)]).blocks, ((600, 100), (900, 100)))

    def test_same_start_and_end_of_the_chart(self):
        """画图范围起止都是7：加宽成前后各半秒后，点在正中50.00像素；[7,7+0.25秒)从正中起、宽25.00像素。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(row_shapes([(7, None), (7, 7 + SECOND // 4)], 7, 7, 100, 10), RowShapes(((5000, 2500),), (5000,), False))

    def test_reversed_blocks_are_refused(self):
        """止早于起的一段说明上游算错了。预期：报错，不画成别的样子。参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaisesRegex(ValueError, 'ends before it starts'):
            self.shapes([(5, 4)])

    def test_merging_starts_above_the_limit(self):
        """上限3。3个看得见的（另有1个在范围外，不算）照原样画；4个时整行合并成整像素列。
        [1,2)在第0列；[12,15)与点19在第1列；[40,61)盖住第4、5、6列；所以是第0～1列与第4～6列两段。参数: 无。返回: None。异常: 断言失败。"""
        three = [(1, 2), (12, 15), (40, 61)]
        self.assertEqual(self.shapes(three + [(200, 300)], 3), RowShapes(((10, 100), (120, 100), (400, 210)), (), False))
        self.assertEqual(self.shapes(three + [(19, None)], 3), RowShapes(((0, 200), (400, 300)), (), True))

    def test_columns_of_single_items(self):
        """半开区间落在列边界上：[9,10)只在第0列；[9,11)碰到第1列；点10在第1列；点100（范围的终点）算最后一列；
        [95,200)裁成[95,100)，在第9列；相邻的列连成一段。参数: 无。返回: None。异常: 断言失败。"""
        cases = {((9, 10),): ((0, 1),), ((9, 11),): ((0, 2),), ((10, None),): ((1, 2),), ((100, None),): ((9, 10),),
                 ((95, 200),): ((9, 10),), ((0, 100),): ((0, 10),), ((0, 1), (10, 11), (30, 31)): ((0, 2), (3, 4)), (): ()}
        for items, expected in cases.items():
            self.assertEqual(merged_columns(iter(items), 0, 100, 10), expected, items)

    def test_many_items_are_counted_without_being_kept(self):
        """5000个等距的点、上限2000：每列都有点，合并成一整段；迭代器只走一遍，合并前手里只有2001个。参数: 无。返回: None。异常: 断言失败。"""
        taken = []

        def items():
            """逐个给出5000个点并记下给了几个。参数: 无。返回: 迭代器。异常: 无。"""
            for index in range(5000):
                taken.append(index)
                yield index, None

        self.assertEqual(row_shapes(items(), 0, 5000, 1000, 2000), RowShapes(((0, 100000),), (), True))
        self.assertEqual(len(taken), 5000)


class BlockChartTests(unittest.TestCase):
    """写成的SVG。"""

    def chart(self, rows: list, **options: object) -> Chart:
        """0～10秒、1000像素的图。参数: rows (list): 各行；options (object): 换掉默认的参数。返回: Chart。异常: 被测代码的异常。"""
        return block_chart(rows, 0, 10 * SECOND, **(dict(dated=False, limit=2000, label='Events over time') | options))

    def test_svg_carries_the_computed_positions(self):
        """两行：第一行[2.5,5)秒与点7.5秒，第二行是文件[0,10)秒。预期：矩形从250.00起、宽250.00，竖线在750.00；
        第二行矩形整行宽，颜色不同；刻度11个（0～10秒），竖格线与文字的横坐标相同；横坐标都是两位小数。参数: 无。返回: None。异常: 断言失败。"""
        chart = self.chart([ChartRow('over 10 A', [(5 * SECOND // 2, 5 * SECOND), (15 * SECOND // 2, None)]),
                            ChartRow('files', iter([(0, 10 * SECOND)]), 'file')])
        self.assertEqual(chart.note, '')
        page = ParsedPage(chart.markup)
        self.assertEqual([(item['x'], item['width'], item['y']) for item in page.named('rect')],
                         [('250.00', '250.00', '5'), ('0.00', '1000.00', '29')])
        lines = page.named('line')
        self.assertIn({'x1': '750.00', 'y1': '2', 'x2': '750.00', 'y2': '22'}, lines)
        ticks = [f'{second * 100}.00' for second in range(11)]
        self.assertEqual([item['x1'] for item in lines if item['y1'] == '0' and item['y2'] == '48'], ticks)
        self.assertEqual([item['x'] for item in page.named('text')][2:], ticks)
        self.assertEqual(page.text_in('text'), ['over 10 A', 'files'] + [f'{second} s' for second in range(11)])
        self.assertEqual(page.named('svg')[0]['aria-label'], 'Events over time')
        self.assertEqual(len({item['fill'] for item in page.named('g') if item.get('stroke') == 'none'}), 2)
        for value in [item['x'] for item in page.named('rect')] + [item['width'] for item in page.named('rect')]:
            self.assertRegex(value, r'^\d+\.\d\d$')
        self.assertEqual([coordinate(value) for value in (0, 5, 50, 12345)], ['0.00', '0.05', '0.50', '123.45'])

    def test_neighboring_files_have_two_grays(self):
        """一行四个首尾相接的文件，写的先后与时间先后不同：[4,6)、[0,2)、[2,4)、[6,10)秒，另有一行只有一个文件、一行两个事件。
        预期：按时间先后轮流用两种灰（0与4秒开始的一种，2与6秒开始的另一种），位置与宽度不变；只有一个文件的那行用第一种灰，事件行只有蓝色；
        超过上限按像素合并的一行只用一种灰。参数: 无。返回: None。异常: 断言失败。"""
        spans = [(4 * SECOND, 6 * SECOND), (0, 2 * SECOND), (2 * SECOND, 4 * SECOND), (6 * SECOND, 10 * SECOND)]
        rows = [ChartRow('files', spans, 'file'), ChartRow('one file', spans[:1], 'file'), ChartRow('events', spans[:2])]

        def groups(chart: Chart) -> list:
            """各组色块。参数: chart (Chart): 画好的图。返回: [(颜色, [(横坐标, 宽度), ...]), ...]，先后照写出的。异常: 无。"""
            return [(color, re.findall(r'<rect x="([^"]+)" y="\d+" width="([^"]+)"', body))
                    for color, body in re.findall(r'<g fill="([^"]+)" stroke="none">\n(.*?)</g>', chart.markup, re.S)]
        light, dark, blue = '#8a94a3', '#565f6e', '#257de0'
        self.assertEqual(groups(self.chart(rows)), [
            (light, [('0.00', '200.00'), ('400.00', '200.00')]), (dark, [('200.00', '200.00'), ('600.00', '400.00')]),
            (light, [('400.00', '200.00')]), (blue, [('400.00', '200.00'), ('0.00', '200.00')])])
        self.assertEqual(groups(self.chart(rows[:1], limit=3)), [(light, [('0.00', '1000.00')])])

    def test_names_are_escaped_and_long_ones_cut(self):
        """名称带标签、名称几百个字符、图的说明带引号。预期：只以转义后的形式出现；太长的截到26个字符宽（含省略号），全名在<title>里。
        汉字占两个字符宽：25个字符宽放得下12个汉字。参数: 无。返回: None。异常: 断言失败。"""
        long, wide = 'signal_' * 60, '电流' * 30
        chart = self.chart([ChartRow('<script>&"', []), ChartRow(long, []), ChartRow(wide, [])], label='a "quoted" <b>')
        self.assertNotIn('<script', chart.markup)
        page = ParsedPage(chart.markup)
        self.assertEqual(page.named('svg')[0]['aria-label'], 'a "quoted" <b>')
        self.assertEqual(page.text_in('title'), [long, wide])
        self.assertEqual(page.text_in('text')[:3], ['<script>&"', long[:25] + '…', wide[:12] + '…'])

    def test_dates_are_written_under_the_first_tick_and_each_new_day(self):
        """跨一次零点的3天图。预期：三个日期各写一次，在对应刻度的下一行。参数: 无。返回: None。异常: 断言失败。"""
        chart = block_chart([ChartRow('a', [])], MOMENT, MOMENT + 72 * HOUR, dated=True, limit=10, label='x')
        dates = [text for text in ParsedPage(chart.markup).text_in('text') if text.startswith('2026-')]
        self.assertEqual(dates, ['2026-07-04', '2026-07-05', '2026-07-06'])

    def test_merged_rows_are_named_in_the_note(self):
        """上限2：第一行3个色块，合并；第二行2个，不合并。预期：说明里写明上限与第一行的名称，不提第二行。参数: 无。返回: None。异常: 断言失败。"""
        rows = [ChartRow('busy', [(SECOND * index, SECOND * index + 1) for index in range(3)]),
                ChartRow('quiet', [(0, SECOND), (SECOND * 5, SECOND * 6)])]
        chart = self.chart(rows, limit=2)
        self.assertEqual(chart.note, 'Rows with more than 2 items are drawn by pixel, and a block there means at least one item in that '
                                     'stretch of time: busy')
        # 0、1、2秒各1纳秒长：各占第0、100、200列。
        self.assertEqual([(item['x'], item['width']) for item in ParsedPage(chart.markup).named('rect')][:3],
                         [('0.00', '1.00'), ('100.00', '1.00'), ('200.00', '1.00')])

    def test_empty_chart_and_page_placement(self):
        """一行都没有时图是空的，放进页面后这一块不出现；有内容的图放进页面后整页仍然合规，写两次逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(self.chart([]), Chart(Markup(''), ''))

        def page(chart: Chart) -> str:
            """把图放进一份页面。参数: chart (Chart): 画好的图。返回: 页面文字。异常: 无。"""
            handle = io.StringIO()
            write_page(handle, Header('R', State('ok')), [Section('timeline', 'Timeline', (Figure(chart.markup, None, chart.note),))])
            return handle.getvalue()

        self.assertNotIn('Timeline', page(self.chart([])))
        rows = [ChartRow('a', [(0, SECOND)]), ChartRow('b', [(SECOND, None)])]
        text = page(self.chart(rows))
        check_offline(self, text)
        self.assertEqual(text, page(self.chart(rows)))
        self.assertIsNone(re.search(r'https?://', text))


class RowShaperTests(unittest.TestCase):
    """逐个交来的事件与一次给出全部事件画得一样。"""

    def test_same_drawing_as_giving_all_items_at_once(self):
        """三行各200个随机事件（种子固定，有点事件、范围外的与很短的），上限取0、1、199、200、201和更大。预期：先逐个交给RowShaper、再把算好的行给block_chart，
        与直接给事件时画出的SVG、说明逐字相同；上限200、201时没有合并，199时合并（范围外的不算，所以事件都放在范围里）。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(20261228)
        rows = []
        for _ in range(3):
            items = []
            for _ in range(200):
                begin = source.randrange(0, 90 * SECOND)
                items.append((begin, source.choice([None, begin, begin + source.randrange(1, 1000), begin + source.randrange(1, 9 * SECOND)])))
            rows.append(items)
        merged = []
        for limit in (0, 1, 199, 200, 201, 5000):
            ready = []
            for items in rows:
                shaper = RowShaper(0, 100 * SECOND, 1000, limit)
                for begin, end in items + [(-5 * SECOND, -1), (101 * SECOND, None)]:
                    shaper.add(begin, end)
                ready.append(shaper.shapes())
            merged.append(ready[0].merged)
            charts = [block_chart([ChartRow(f'row {index}', items) for index, items in enumerate(given)], 0, 100 * SECOND, dated=False, limit=limit, label='x')
                      for given in ([*map(iter, rows)], ready)]
            self.assertEqual(charts[0], charts[1])
        self.assertEqual(merged, [True, True, True, False, False, False])

    def test_items_are_not_kept_above_the_limit(self):
        """范围0～100纳秒、10像素，上限2个。收下[0,5)、点50之后还是两个单独的图形；再收[52,71)变成像素列：0、5、6、7列。
        之后再收十万个同样的事件，留在内存里的仍只有10个字节。参数: 无。返回: None。异常: 断言失败。"""
        shaper = RowShaper(0, 100, 10, 2)
        shaper.add(0, 5)
        shaper.add(50, None)
        self.assertEqual(shaper.shapes(), RowShapes(((0, 100),), (500,), False))
        self.assertEqual(shaper.runs(), ())
        shaper.add(52, 71)
        self.assertEqual(shaper.shapes(), RowShapes(((0, 100), (500, 300)), (), True))
        for _ in range(100_000):
            shaper.add(52, 71)
        self.assertEqual((shaper.shapes().blocks, shaper._kept, len(shaper._used)), (((0, 100), (500, 300)), [], 10))
        with self.assertRaises(ValueError):
            shaper.add(5, 4)


if __name__ == '__main__':
    unittest.main()
