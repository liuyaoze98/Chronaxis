"""MDF 4块结构与已排序记录的读取（MF4-01/A2）。

职责: 手写小文件核对标识、文件头、通道组、通道、来源、单位逐个字段；各种分段与压缩布局读出的记录与参考读法逐字节相同；坏文件都有明白的报错。
输入: tests/unit/mdf4_case.py拼出的文件，写在临时目录。约束: 不需要第三方库；没有别的工具写的文件，兼容性不在这里证明。
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import numpy as np

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import mdf_blocks
from chronaxis.sources.mdf_blocks import MDF4File, MDFError
from mdf4_case import Block, assemble, channel, data_group, group, header, listed, packed, reference_records, text

SIZE = 7


def simple(data: 'Block | None', cycles: int, size: int = SIZE, **more: int) -> bytes:
    """只有一个组、一个时间通道的文件。参数: data (Block | None): 数据；cycles (int): 记录数；size (int): 记录长；more (int): 传给group的其余项与id_bytes。返回: 文件内容。异常: 无。"""
    id_bytes = more.pop('id_bytes', 0)
    return assemble(header(data_group(group(channel('t', 2, 0, 0, 32, sync=1), cycles, size, **more), data, id_bytes)))


class MDF4BlockTests(unittest.TestCase):
    """状态: root为临时目录；budget为每个用例自己的内存额度，结束时应当全部退还。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.budget = Path(folder.name), ResourceBudget()

    def open(self, content: bytes, **more: object) -> MDF4File:
        """写成文件并打开。参数: content (bytes): 内容；more (object): 传给MDF4File。返回: MDF4File，用例结束时关闭。异常: 见MDF4File。"""
        path = self.root / 'x.mf4'
        path.write_bytes(content)
        opened = MDF4File(path, self.budget, **more)
        self.addCleanup(opened.close)
        return opened

    def records(self, content: bytes, index: int = 0, **more: object) -> list:
        """用被测代码读出每条记录的字节。参数: content (bytes): 文件；index (int): 数据组序号；more (object): 见open。返回: bytes列表。异常: 见record_blocks。"""
        opened = self.open(content, **more)
        size = max(sum((opened.data_groups[index].id_bytes, opened.data_groups[index].groups[0].data_bytes, opened.data_groups[index].groups[0].invalid_bytes)), 0)
        rows = [bytes(row) for block in opened.record_blocks(opened.data_groups[index]) for row in block.field(0, size)]
        self.assertEqual(self.budget.ram_bytes, 0)
        self.notes = opened.notes
        return rows

    def test_structure(self):
        """标识、文件头、两个数据组、来源、结构通道、单位与失效位，逐个字段等于写进去的值。参数: 无。返回: None。异常: 断言失败。"""
        inner = channel('CAN_DataFrame.DLC', 0, 0, 13, 4, bit=4, after=channel('CAN_DataFrame.ID', 0, 0, 9, 29))
        frame = channel('CAN_DataFrame', 0, 10, 8, 80, part=inner, flags=1 << 10)
        first = channel('Timestamp', 2, 0, 0, 64, sync=1, unit='s', after=frame)
        source = Block('SI', [text('CAN1'), text('<SIcomment><TX>bus &lt;1&gt;</TX></SIcomment>', 'MD'), None], struct.pack('<BBB5x', 2, 2, 0))
        speed = channel('Speed', 0, 4, 4, 32, unit='km/h', flags=2, invalid=3)
        second = data_group(group(channel('t', 2, 4, 0, 32, after=speed), 0, 8, invalid=1, name='XCP_10ms'), None)
        content = assemble(header(data_group(group(first, 0, 18, flags=2, source=source, name='CAN'), None, 1, second), 1783065546123456789, 480, 60, 2), 411)
        opened = self.open(content)
        self.assertEqual((opened.version, opened.program, opened.unfinished, opened.start_ns, opened.zone_minutes, opened.daylight_minutes, opened.local_time, opened.offsets_known),
                         (411, 'test', False, 1783065546123456789, 480, 60, False, True))
        a, b = opened.groups()
        self.assertEqual((a.index, a.name, a.flags, a.data_bytes, a.invalid_bytes, a.cycles, opened.data_groups[0].id_bytes), (0, 'CAN', 2, 18, 0, 0, 1))
        self.assertEqual((a.source.name, a.source.path, a.source.kind, a.source.bus), ('CAN1', 'bus <1>', 2, mdf_blocks.BUS_CAN))
        self.assertEqual((b.index, b.name, b.source, b.invalid_bytes), (1, 'XCP_10ms', None, 1))
        time, can = opened.channels(a)
        self.assertEqual((time.name, time.unit, time.kind, time.sync, time.data_type, time.byte_offset, time.bit_count, time.invalid_bit), ('Timestamp', 's', mdf_blocks.MASTER, 1, 0, 0, 64, None))
        self.assertEqual([(item.name, item.byte_offset, item.bit_offset, item.bit_count) for item in can.children], [('CAN_DataFrame.DLC', 13, 4, 4), ('CAN_DataFrame.ID', 9, 0, 29)])
        self.assertEqual((opened.channels(b)[1].unit, opened.channels(b)[1].invalid_bit), ('km/h', 3))
        self.assertEqual([list(opened.record_blocks(item)) for item in opened.data_groups], [[], []])

    def test_layouts_match_the_reference(self):
        """各种分段与压缩布局，记录跨段、转置行长与记录长不同、带记录编号与失效位，都与逐条参考读法相同；开线程池也相同。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(4)
        for size, more in ((SIZE, {}), (SIZE + 3, dict(id_bytes=1, invalid=2, record_id=5))):
            count = 60
            plain = rng.randbytes(count * size)
            cuts = [0, 3, size * 5, size * 5 + 1, size * 33, size * 47 + 2, len(plain)]
            parts = [plain[a:b] for a, b in zip(cuts, cuts[1:])]
            aligned = [plain[a:a + size * 20] for a in range(0, len(plain), size * 20)]
            layouts = {
                'one block': Block('DT', data=plain), 'list': listed([Block('DT', data=part) for part in parts]),
                'deflate': packed(plain), 'transposed': packed(plain, size), 'transposed list': listed([packed(part, size) for part in aligned], True),
                'transposed, records cross blocks': listed([packed(part, size) for part in parts], True),
                'transposed with another row length': listed([packed(part, size + 2) for part in parts], True),
                # 前一段停在一条记录中间，后一段字节数恰好是记录长的整数倍：看着能按列交，其实每行都错位。
                'transposed but shifted': listed([Block('DT', data=plain[:size * 2 + 3]), packed(plain[size * 2 + 3:size * 6 + 3], size), packed(plain[size * 6 + 3:], size)], True),
                'mixed': listed([Block('DT', data=parts[0]), packed(parts[1]), packed(parts[2], size), Block('DT', data=parts[3]), packed(parts[4]), packed(parts[5], size)], True)}
            for name, data in layouts.items():
                with self.subTest(size=size, layout=name):
                    content = simple(data, count, SIZE, **dict(more))
                    expected = reference_records(content)
                    self.assertEqual(b''.join(expected), plain)
                    self.assertEqual(self.records(content), expected)
                    with ThreadPoolExecutor(3) as pool:
                        self.assertEqual(self.records(content, pool=pool), expected)
                    # 一块只放两条记录时，没压缩的大段会切成很多小块。
                    with mock.patch.object(mdf_blocks, 'BLOCK_BYTES', 2 * size):
                        self.assertEqual(self.records(content), expected)

    def test_columns_are_taken_without_rebuilding(self):
        """转置过、与记录对齐的段按列交出；两种形状取同一字段的结果相同，可以直接当数值看。参数: 无。返回: None。异常: 断言失败。"""
        rows = np.zeros(1000, np.dtype([('t', '<u4'), ('v', '<i2'), ('x', 'u1')]))
        rows['t'], rows['v'], rows['x'] = np.arange(1000), np.arange(1000) * -3, 7
        shapes = []
        for data in (packed(rows.tobytes(), SIZE), packed(rows.tobytes())):
            opened = self.open(simple(data, 1000))
            block, = opened.record_blocks(opened.data_groups[0])
            shapes.append((block.by_column, len(block)))
            self.assertTrue((block.field(4, 2).view('<i2')[:, 0] == rows['v']).all())
            self.assertTrue((block.field(0, 4).view('<u4')[:, 0] == rows['t']).all())
        self.assertEqual(shapes, [(True, 1000), (False, 1000)])

    def test_extra_and_missing_records(self):
        """数据比声明的多：只读声明的条数并记一条说明；比声明的少：报错写出差几条。没有数据字节的组照声明的条数。参数: 无。返回: None。异常: 断言失败。"""
        plain = bytes(range(SIZE * 10))
        for data in (Block('DT', data=plain), packed(plain, SIZE), listed([Block('DT', data=plain[:20]), Block('DT', data=plain[20:])])):
            self.assertEqual(self.records(simple(data, 4)), [plain[i * SIZE:(i + 1) * SIZE] for i in range(4)])
            self.assertEqual(self.notes, [f'x.mf4: {6 * SIZE} bytes after the last declared record of group 1 were not read'])
            with self.assertRaisesRegex(MDFError, 'declares 12 records in this group, but 2 of them are missing'):
                self.records(simple(data, 12))
        opened = self.open(simple(None, 5, 0))
        self.assertEqual([len(block) for block in opened.record_blocks(opened.data_groups[0])], [5])

    def test_damaged_and_unsupported_files(self):
        """不是MDF、版本2与3、截断、指到文件外、绕圈、块标识或长度不对、压缩损坏、新压缩、按列存放、未排序，各有明白的报错。参数: 无。返回: None。异常: 断言失败。"""
        plain = bytes(SIZE * 8)
        good = simple(packed(plain, SIZE), 8)
        at = good.index(b'##DZ') + 48
        cases = [
            (b'hello', 'not an MDF file'), (b'x' * 100, 'not an MDF file'), (b'MDF     3.30    ' + struct.pack('<8s4xH34x', b'', 330) + bytes(200), 'this is an MDF 3.30 file, which cannot hold CAN frames'),
            (good[:120], 'wrong length|ends too early'), (good[:at + 4], 'wrong length|ends too early'),
            (good[:at + 2] + bytes([good[at + 2] ^ 0xFF]) + good[at + 3:], 'damaged|length it declares'),
            (assemble(header(Block('XX', data=bytes(8)))), "expected a DG block here, found b'##XX'"), (assemble(header(None))[:64] + bytes(104), 'expected a HD block'),
            (assemble(Block('HD', [10 ** 9], bytes(32))), 'points outside the file'), (simple(Block('DT', data=plain, length=10 ** 9), 8), 'DT block has a wrong length'),
            (simple(packed(plain, SIZE, plain_size=9 * SIZE), 8), 'length it declares'), (simple(packed(plain, SIZE, plain_size=7 * SIZE), 7), 'length it declares'),
            (simple(packed(plain, SIZE, plain_size=1 << 40), 8), 'header of a compressed data block is damaged'), (simple(packed(plain, kind=b'SD'), 8), 'header of a compressed data block is damaged'),
            (simple(packed(plain, method=2), 8), 'zstd .MDF 4.3., which is not supported'), (simple(packed(plain, method=5), 8), 'LZ4 with transposition'),
            (simple(Block('DV', data=plain), 8), 'column by column'), (assemble(header(data_group(group(None, 1, 1, after=group(None, 1, 1)), Block('DT', data=plain), 1))), 'not sorted'),
            (assemble(header(data_group(group(None, 8, SIZE), None, 3))), 'record ID of 3 bytes')]
        loop = data_group(None, None)
        loop.links[0] = loop
        cases.append((assemble(header(loop)), 'link back to each other'))
        for content, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(MDFError, message):
                self.records(content)
        self.assertEqual(self.budget.ram_bytes, 0)
        with self.assertRaisesRegex(MDFError, r'^x\.mf4: .* \(at byte \d+\)$'):
            self.records(simple(Block('DV', data=plain), 8))

    def test_memory_and_cancel(self):
        """内存额度不够时报额度错误；取消回调的异常原样传出；两种情形额度都退还。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.results.errors import BudgetExceededError
        content = simple(packed(bytes(SIZE * 5000), SIZE), 5000)
        self.budget = ResourceBudget(10_000)
        with self.assertRaises(BudgetExceededError):
            self.records(content)
        self.assertEqual(self.budget.ram_bytes, 0)

        class Stop(Exception):
            """测试用的取消。"""

        def cancel():
            """参数: 无。返回: 不返回。异常: Stop。"""
            raise Stop

        self.budget = ResourceBudget()
        with self.assertRaises(Stop):
            self.records(content, check_cancel=cancel)
        self.assertEqual(self.budget.ram_bytes, 0)


if __name__ == '__main__':
    unittest.main()
