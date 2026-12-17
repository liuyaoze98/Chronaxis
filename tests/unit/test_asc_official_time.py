"""验证ASC日期与触发块按Vector规范v1.4.6解释，并兼容常见的不规范写法。

规范：date行与Begin Triggerblock行是不带时区的当地日期时间，英文版12小时制带am/pm，
德文版24小时制及德文星期/月份；timestamps absolute为距测量开始的秒数。多触发块时以块开始
时刻核对，在“距测量开始”和“本块重新计时”两种解释中取首条事件最贴近块开始的一种。
只生成数行合成ASC；记录时钟以1970-01-01 00:00为零、不换算时区，预算在结束后归零。
"""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.raw_can import CANTextError

FRAME = '1 100 Rx d 2 01 05'


def wall(text: str) -> int:
    """把ISO当地时间文字转成不带时区的纳秒。参数: text如2026-10-23 14:05:40.123。返回: int。异常: 格式错误。"""
    value = datetime.fromisoformat(text)
    return round((value - datetime(1970, 1, 1)).total_seconds() * 10**6) * 1000


class ASCOfficialTimeTests(unittest.TestCase):
    """覆盖日期写法、首块参照选择、多触发块、relative累加、逐文件start和导出时钟。"""

    def setUp(self):
        """建立独立临时输入目录和共享预算。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='asc-official-time-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.number = 0
        self.budget = ResourceBudget()

    def read(self, text: str, **spec_options) -> list:
        """写入并完整读取一份ASC，保留导出时钟。参数: 文件全文、ASCSpec附加字段。

        返回: RawCANRecord列表。异常: 读取错误原样抛出；结束后检查预算归零。
        """
        self.number += 1
        path = self.root / f'input-{self.number}.asc'
        path.write_text(text, encoding='utf-8')
        if spec_options.get('time_reference') == 'epoch':
            spec_options.setdefault('timezone_offset_minutes', 480)
        with ASCRead(ASCSpec(path, **spec_options), self.budget, retain_source_time=True) as reader:
            rows = list(reader)
        self.assertEqual(self.budget.ram_bytes, 0)
        return rows

    def test_official_english_and_german_dates(self):
        """英文12小时制与德文24小时制得到同一记录时钟。参数: 无。返回: None。异常: 断言失败。"""
        english = ('date Fri Oct 23 02:05:40.123 pm 2026\nbase hex  timestamps absolute\ninternal events logged\n'
                   '// version 13.0.0\nBegin Triggerblock Fri Oct 23 02:05:40.123 pm 2026\n'
                   f'   0.000000 Start of measurement\n   0.500000 {FRAME}\nEnd TriggerBlock\n')
        german = ('date Fre Okt 23 14:05:40.123 2026\nbase hex timestamps absolute\ninternal events logged\n'
                  f'Begin Triggerblock Fre Okt 23 14:05:40.123 2026\n0.0000 Start der Messung\n0.5000 {FRAME}\nEnd TriggerBlock\n')
        for text in (english, german):
            with self.subTest(text=text.splitlines()[0]):
                row, = self.read(text)
                self.assertEqual(row.time_ns, 500_000_000)
                self.assertEqual(row.source_time_ns, wall('2026-10-23 14:05:40.623'))
                self.assertEqual(row.clock_anchor_ns, wall('2026-10-23 14:05:40.123'))

    def test_irregular_date_forms_are_accepted(self):
        """缺星期、大小写、日不补零、无毫秒、微秒、星期不符都按日期解释。参数: 无。返回: None。异常: 断言失败。"""
        cases = {
            'Oct 23 02:05:40.123 pm 2026': '2026-10-23 14:05:40.123',
            'FRI OCT 23 02:05:40 PM 2026': '2026-10-23 14:05:40',
            'Mon Mar 7 01:21:51 pm 2005': '2005-03-07 13:21:51',
            'Fri Oct 23 14:05:40.123456 2026': '2026-10-23 14:05:40.123456',
            'Mon Oct 23 12:00:00 am 2026': '2026-10-23 00:00:00',
            'Mi Mär 4 12:00:00 2026': '2026-03-04 12:00:00',
            'Mi Mrz 4 12:00:00 2026': '2026-03-04 12:00:00',
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                row, = self.read(f'date {text}\nbase hex timestamps absolute\n0.5 {FRAME}\n')
                self.assertEqual(row.clock_anchor_ns, wall(expected))
                self.assertEqual(row.source_time_ns, wall(expected) + 500_000_000)

    def test_real_sample_layouts_are_read(self):
        """真实样本中的版式：制表符与行尾空白、CRLF/LF混用、只有End、分卷注释、零点加日内秒。参数: 无。返回: None。异常: 断言失败。"""
        tabs = ('date Fri Oct 23 02:05:40 PM 2026\t\r\nbase hex timestamps absolute\t\r\n// version 7.0.0\r\n'
                '0.500000\t1 100\tRx\td\t2\t01 05 \n1.250000\t1 100\tRx\td\t2\t01 05 \nEnd Triggerblock\t\n')
        self.assertEqual([r.source_time_ns for r in self.read(tabs)], [wall('2026-10-23 14:05:40.5'), wall('2026-10-23 14:05:41.25')])
        split = ('date Fri Oct 23 02:05:40.000 pm 2026\nbase hex timestamps absolute\ninternal events logged\n// version 8.2.1\n'
                 f'// 60.0000 previous log file: part1.asc\nBegin Triggerblock Fri Oct 23 02:05:40.000 pm 2026\n60.5 {FRAME}\nEnd TriggerBlock\n')
        self.assertEqual(self.read(split)[0].source_time_ns, wall('2026-10-23 14:06:40.5'))
        midnight = f'date Fri Oct 23 12:00:00 AM 2026\nbase hex timestamps absolute\n50740.6230 {FRAME}\n'
        self.assertEqual(self.read(midnight)[0].source_time_ns, wall('2026-10-23 14:05:40.623'))

    def test_invalid_dates_are_rejected(self):
        """无法确定的日期报错，不按猜测继续。参数: 无。返回: None。异常: 断言失败。"""
        for text in ('Fri Foo 23 02:05:40 pm 2026', 'Fri Oct 23 13:05:40 pm 2026', 'Fri Oct 23 25:05:40 2026',
                     'Fri Oct 23 23:59:60 2026', 'Fri Feb 30 10:00:00 2026', 'Fri Oct 123 10:00:00 2026',
                     'Fri Oct 23 10:00:00 xm 2026', 'Fri Oct 23 10:00 2026'):
            with self.subTest(text=text), self.assertRaises(CANTextError):
                self.read(f'date {text}\nbase hex timestamps absolute\n0.5 {FRAME}\n')

    def test_first_block_reference_follows_block_start(self):
        """首块日期与date行不同时，按首条事件更贴近块开始的一种取参照。参数: 无。返回: None。异常: 断言失败。"""
        # python-can写法：date为建文件时刻、触发块为首帧时刻、行时间从0开始，参照取块日期。
        python_can = ('date Fri Oct 23 14:05:40.123 2026\nbase hex  timestamps absolute\ninternal events logged\n'
                      f'Begin Triggerblock Fri Oct 23 14:05:40.623 2026\n 0.000000 Start of measurement\n 0.000000 {FRAME}\n')
        row, = self.read(python_can)
        self.assertEqual((row.time_ns, row.source_time_ns), (0, wall('2026-10-23 14:05:40.623')))
        # 测量开始后38秒才开始记录：行时间距测量开始，参照取date行，不能再加38秒。
        delayed = ('date Fri Oct 23 02:05:00.000 pm 2026\nbase hex timestamps absolute\n'
                   f'Begin Triggerblock Fri Oct 23 02:05:38.000 pm 2026\n38.233900 {FRAME}\n')
        row, = self.read(delayed)
        self.assertEqual(row.source_time_ns, wall('2026-10-23 14:05:38.2339'))
        self.assertEqual(row.clock_anchor_ns, wall('2026-10-23 14:05:00'))
        # 强制本块重新计时时取块日期，用于确认解释可以由配置决定。
        row, = self.read(delayed, trigger_block_time='block')
        self.assertEqual(row.source_time_ns, wall('2026-10-23 14:06:16.2339'))

    def test_later_trigger_blocks_official_and_restarted(self):
        """后续触发块：时间接续按官方不重复加块时差；每块重计按块日期接续。参数: 无。返回: None。异常: 断言失败。"""
        head = 'date Fri Oct 23 02:05:40.000 pm 2026\nbase hex timestamps absolute\nno internal events logged\n'
        first = f'Begin Triggerblock Fri Oct 23 02:05:40.000 pm 2026\n0.500000 {FRAME}\n1.000000 {FRAME}\nEnd TriggerBlock\n'
        official = head + first + f'Begin Triggerblock Fri Oct 23 02:05:50.000 pm 2026\n10.500000 {FRAME}\n11.000000 {FRAME}\nEnd TriggerBlock\n'
        restarted = head + first + f'Begin Triggerblock Fri Oct 23 02:05:50.000 pm 2026\n0.500000 {FRAME}\n1.000000 {FRAME}\nEnd TriggerBlock\n'
        expected = [500_000_000, 1_000_000_000, 10_500_000_000, 11_000_000_000]
        for text in (official, restarted):
            for reference in ('relative', 'epoch'):
                with self.subTest(text=text[-60:], reference=reference):
                    rows = self.read(text, time_reference=reference)
                    base = 0 if reference == 'relative' else wall('2026-10-23 06:05:40')
                    self.assertEqual([r.time_ns - base for r in rows], expected)
                    self.assertEqual([r.source_time_ns for r in rows],
                                     [wall('2026-10-23 14:05:40') + value for value in expected])
        # 强制解释可覆盖自动判断：官方文件按块重计会重复加10秒。
        self.assertEqual(self.read(official, trigger_block_time='block')[2].time_ns, 20_500_000_000)
        with self.assertRaises(CANTextError):
            self.read(restarted, trigger_block_time='measurement')

    def test_relative_timestamps_continue_or_restart_with_blocks(self):
        """relative时间戳按官方跨块继续累加，重计时从块开始重新累加。参数: 无。返回: None。异常: 断言失败。"""
        head = 'date Fri Oct 23 02:05:40.000 pm 2026\nbase hex timestamps relative\n'
        first = f'Begin Triggerblock Fri Oct 23 02:05:40.000 pm 2026\n0.5 {FRAME}\n0.5 {FRAME}\n'
        continued = head + first + f'Begin Triggerblock Fri Oct 23 02:05:50.000 pm 2026\n9.5 {FRAME}\n'
        restarted = head + first + f'Begin Triggerblock Fri Oct 23 02:05:50.000 pm 2026\n0.5 {FRAME}\n'
        self.assertEqual([r.time_ns for r in self.read(continued)], [500_000_000, 1_000_000_000, 10_500_000_000])
        self.assertEqual([r.time_ns for r in self.read(restarted)], [500_000_000, 1_000_000_000, 10_500_000_000])

    def test_fast_and_full_paths_give_same_export_clock(self):
        """≤9位小数快路径与>9位小数完整路径的导出时钟一致。参数: 无。返回: None。异常: 断言失败。"""
        rows = self.read('date Fri Oct 23 02:05:40.123 pm 2026\nbase hex timestamps absolute\n'
                         f'0.500000001 {FRAME}\n0.5000000015 {FRAME}\n0.500000002 {FRAME}\n')
        anchor = wall('2026-10-23 14:05:40.123')
        self.assertEqual([r.source_time_ns - anchor for r in rows], [500_000_001, 500_000_002, 500_000_002])
        self.assertEqual({r.clock_anchor_ns for r in rows}, {anchor})

    def test_undated_file_and_start_override(self):
        """无日期文件导出用行时间加逐文件偏移；start给出开始时刻后可按epoch读取。参数: 无。返回: None。异常: 断言失败。"""
        text = f'base hex timestamps absolute\n0.5 {FRAME}\n1.25 {FRAME}\n'
        rows = self.read(text, offset_ns=100_000_000_000, file_offset_ns=100_000_000_000)
        self.assertEqual([(r.time_ns, r.source_time_ns, r.clock_anchor_ns) for r in rows],
                         [(100_500_000_000, 100_500_000_000, None), (101_250_000_000, 101_250_000_000, None)])
        with self.assertRaisesRegex(CANTextError, 'start'):
            self.read(text, time_reference='epoch')
        start = wall('2026-10-23 14:05:40')
        rows = self.read(text, time_reference='epoch', start_ns=start)
        self.assertEqual(rows[0].time_ns, start - 8 * 3600 * 10**9 + 500_000_000)
        self.assertEqual((rows[0].source_time_ns, rows[0].clock_anchor_ns), (start + 500_000_000, start))
        # 带日期的文件写start时整体平移记录时钟；relative分析时间不变。
        dated = f'date Fri Oct 23 02:05:40.123 pm 2026\nbase hex timestamps absolute\n0.5 {FRAME}\n'
        row, = self.read(dated, start_ns=start)
        self.assertEqual((row.time_ns, row.source_time_ns, row.clock_anchor_ns), (500_000_000, start + 500_000_000, start))

    def test_dates_after_records_are_rejected(self):
        """计时行之后再改date或在无日期记录后出现块日期都报错。参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaises(CANTextError):
            self.read(f'base hex timestamps absolute\n0.0 Start of measurement\ndate Fri Oct 23 02:05:40 pm 2026\n0.5 {FRAME}\n')
        with self.assertRaisesRegex(CANTextError, 'after records without a date'):
            self.read(f'base hex timestamps absolute\n0.5 {FRAME}\nBegin Triggerblock Fri Oct 23 02:05:40 pm 2026\n1.0 {FRAME}\n')

    def test_spec_rejects_invalid_time_options(self):
        """新增字段静态检查。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'x.asc'
        for options in ({'trigger_block_time': 'first'}, {'start_ns': True}, {'file_offset_ns': 1.5},
                        {'start_ns': 2**63}):
            with self.subTest(options=options), self.assertRaises((TypeError, ValueError, OverflowError)):
                ASCSpec(path, **options)


if __name__ == '__main__':
    unittest.main()
