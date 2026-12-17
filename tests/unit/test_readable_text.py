"""给人看的文本排版（CAN-TOOLS-01/D1，results.readable_text）的单元测试。

2026-12-15 | [school] liuyaoze。真值为手写的期望文字：时间的写法（日期时间到毫秒或微秒、没有日期写秒数）、
千位分隔、标签对齐（含中文按两列计）与跳过空值的规则。
"""

import unittest

from chronaxis.results.readable_text import count_text, display_width, label_lines, pad, time_text

# 2026-07-03 04:02:30距1970-01-01零点的秒数（不带时区的当地时间）。
SECOND = 1783051350


class ReadableTextTests(unittest.TestCase):
    """排版函数的写法与边界。"""

    def test_time_text(self):
        """有日期：只到毫秒写3位小数，否则写6位并截到微秒（不四舍五入）；没有日期写秒数加s；None原样返回None。"""
        self.assertEqual(time_text(SECOND * 10**9 + 500_000_000, True), '2026-07-03 04:02:30.500')
        self.assertEqual(time_text(SECOND * 10**9 + 2_530_999, True), '2026-07-03 04:02:30.002530')
        self.assertEqual(time_text(SECOND * 10**9, True), '2026-07-03 04:02:30.000')
        self.assertEqual(time_text(8_500_000_000, False), '8.500 s')
        self.assertEqual(time_text(123_456_789_012, False), '123.456789 s')
        self.assertIsNone(time_text(None, True))

    def test_counts_and_widths(self):
        """千位分隔；中文与全角字符按两列计，补空格后列宽一致。"""
        self.assertEqual(count_text(9355304), '9,355,304')
        self.assertEqual((display_width('前段'), display_width('range')), (4, 5))
        self.assertEqual(pad('前段', 6), '前段  ')

    def test_label_lines(self):
        """一组标签按最长者加两格对齐；给width时与它取大者；值为None或空列表的行跳过；列表的后几项另起一行与首项对齐。"""
        rows = [('created', '2026-12-15'), ('device', None), ('note', ['first', 'second']), ('empty', [])]
        self.assertEqual(label_lines(rows), ['created  2026-12-15', 'note     first', '         second'])
        self.assertEqual(label_lines([('前段', 'a ~ b'), ('range', 'c')], indent=2, width=9),
                         ['  前段     a ~ b', '  range    c'])
        self.assertEqual(label_lines([('x', None)]), [])


if __name__ == '__main__':
    unittest.main()
