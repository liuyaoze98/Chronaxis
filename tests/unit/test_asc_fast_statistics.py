"""PERF-ASC-01/C：ASC快速解析接受标准统计尾与经典DLC 9–F后，结果与完整解析逐字段相同。

每份合成ASC分别用默认读取（快速解析可用）和把_fast_data_line补丁为始终返回None
（全部走原_repository_frame/_frame）读取，比较全部记录的repr以及报错类型和文字。
覆盖合格行（DLC 0–F、带或不带统计尾、标准/扩展ID、大小写方向与十六进制）以及
各类不合格的统计尾与载荷；不合格行必须由完整解析报出原错误。不做性能计时。
"""
import random
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.asc import ASCRead, ASCSpec


def classic_line(generator, seconds):
    """生成一行合格的经典数据帧，随机带标准统计尾。

    参数:
        generator (random.Random): 随机源。
        seconds (float): 本行时间秒。
    返回: str，含行尾换行。异常: 无。
    """
    extended = generator.random() < 0.2
    identifier = generator.randrange(0x20000000 if extended else 0x800)
    code = generator.randrange(16)
    data = ' '.join(f'{generator.randrange(256):02{generator.choice("xX")}}' for _ in range(min(code, 8)))
    text = f'{identifier:X}' + ('x' if extended else '')
    direction = generator.choice(('Rx', 'Tx', 'rx', 'TX'))
    line = f'{seconds:.6f} {generator.randrange(1, 4)}  {text}  {direction}   d {code:X} {data}'
    if generator.random() < 0.7:
        line += f'  Length = {generator.randrange(10**6)} BitCount = {generator.randrange(300)} ID = {identifier}'
    return line + '\n'


class ASCFastStatisticsTests(unittest.TestCase):
    """快速解析与完整解析在合格与不合格行上交出相同记录或相同错误。"""

    def setUp(self):
        """建立独立临时目录与预算。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='asc-fast-statistics-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.number = 0
        self.budget = ResourceBudget()

    def read(self, path, *, fast):
        """读取整份文件。

        参数:
            path (Path): ASC文件。
            fast (bool): False时把_fast_data_line补丁为返回None，全部走完整解析。
        返回: (记录repr列表, (错误类型, 错误文字)或None)。异常: 无；读取错误作为返回值。
        """
        records, error = [], None
        context = patch.object(ASCRead, '_fast_data_line', lambda reader, line: None) if not fast else None
        if context is not None:
            context.start()
        try:
            reader = ASCRead(ASCSpec(path), self.budget)
            try:
                for record in reader:
                    records.append(repr(record))
            except Exception as caught:
                error = (type(caught).__name__, str(caught))
            finally:
                reader.close()
        finally:
            if context is not None:
                context.stop()
        self.assertEqual(self.budget.ram_bytes, 0)
        return records, error

    def compare(self, body):
        """写一份ASC并比较两种读取结果。

        参数: body (str) 头部之后的数据行。返回: (记录repr列表, 错误)。异常: 两种结果不同则断言失败。
        """
        self.number += 1
        path = self.root / f'input-{self.number}.asc'
        path.write_text('date Fri Jul 3 03:59:06.000 am 2026\nbase hex  timestamps absolute\n'
                        'internal events logged\n// version 10.0.1\n' + body, encoding='utf8')
        fast, slow = self.read(path, fast=True), self.read(path, fast=False)
        self.assertEqual(fast, slow)
        return fast

    def test_random_valid_lines_match(self):
        """随机合格行（DLC 0–F、统计尾有无、扩展ID、大小写）全部相同。"""
        generator = random.Random(20261208)
        for case in range(40):
            seconds, lines = 0.0, []
            for _ in range(generator.randint(1, 60)):
                seconds += generator.choice((0.0, 0.000001, 0.0001, 0.01))
                lines.append(classic_line(generator, seconds))
            with self.subTest(case=case):
                records, error = self.compare(''.join(lines))
                self.assertIsNone(error)
                self.assertEqual(len(records), len(lines))

    def test_invalid_variants_report_same_error(self):
        """各类不合格的统计尾与载荷，由完整解析报出相同错误。"""
        payload = '01 02 03 04 05 06 07 08'
        good = f'0.000001 1  123  Rx   d 8 {payload}  Length = 5 BitCount = 6 ID = 291\n'
        variants = (
            f'0.000002 1  123  Rx   d 8 {payload}  Length = 5 BitCount = 6 ID = 292\n',
            f'0.000002 1  123  Rx   d 8 {payload}  Length = 5 BitCount = 6\n',
            f'0.000002 1  123  Rx   d 8 {payload}  Length = 5 BitCount = 6 ID = 291 extra\n',
            f'0.000002 1  123  Rx   d 8 {payload}  Length : 5 BitCount = 6 ID = 291\n',
            f'0.000002 1  123  Rx   d 8 {payload}  Length = 0x5 BitCount = 6 ID = 291\n',
            f'0.000002 1  123  Rx   d 8 {payload}  Length = 18446744073709551616 BitCount = 6 ID = 291\n',
            f'0.000002 1  123  Rx   d E 01 02 03 04 05 06 07  Length = 5 BitCount = 6 ID = 291\n',
            f'0.000002 1  123  Rx   d F {payload} 09\n',
            f'0.000002 1  123  Rx   d G {payload}\n',
            f'0.000002 1  123  Rx   d 8 01 02 03 04 05 06 07 108\n',
            f'0.000002 1  800  Rx   d 8 {payload}  Length = 5 BitCount = 6 ID = 2048\n',
            '0.000002 1  123  Rx   r 9\n',
            '0.0000005 1  123  Rx   d 2 01 02\n',
        )
        for variant in variants:
            with self.subTest(variant=variant):
                records, error = self.compare(good + variant)
                if variant.startswith('0.0000005'):  # 早于前一行，构成时间回退。
                    self.assertIsNotNone(error)

    def test_valid_edge_lines_match(self):
        """合格的边界行：DLC 9–F、统计数值上限、小写十六进制、尾部ID为扩展帧十进制值。"""
        lines = (
            '0.000001 1  123  Rx   d 9 01 02 03 04 05 06 07 08  Length = 0 BitCount = 0 ID = 291\n',
            '0.000002 2  1FFFFFFFx  Tx   d f aa bb cc dd ee ff 00 11  Length = 18446744073709551615 BitCount = 1 ID = 536870911\n',
            '0.000003 1  7ff  rx   d 0\n',
            '0.000004 1  1AC  Rx   d 8 66 03 E9 57 7C 7D 18 26  Length = 56160 BitCount = 126 ID = 428\n',
        )
        records, error = self.compare(''.join(lines))
        self.assertIsNone(error)
        self.assertEqual(len(records), len(lines))


if __name__ == '__main__':
    unittest.main()
