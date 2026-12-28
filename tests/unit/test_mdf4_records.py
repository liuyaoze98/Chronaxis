"""MDF 4未排序记录、变长数据与没有正常结束的文件（MF4-01/A3）。

职责: 造出几种记录混写、数据字节另存的文件，核对整批读出的定长记录与变长内容，与逐条、只用struct的参考读法相同；写到一半的文件能读多少读多少并留说明；
    损坏的文件报错。输入: mdf4_case拼出的文件。约束: 同test_mdf4_blocks。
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
from chronaxis.sources import mdf_blocks, mdf_records
from chronaxis.sources.mdf_blocks import MDF4File, MDFError
from chronaxis.sources.mdf_records import read_groups
from mdf4_case import Block, assemble, channel, data_group, group, header, listed, packed

FIXED = 12  # 定长记录的数据字节数：4字节序号加8字节的位置。


def mixed(rng: random.Random, count: int, *, id_bytes: int = 1, lengths: 'list | None' = None, first: bool = True, offsets: bool = True) -> tuple:
    """造一串混写的记录：两路定长记录（编号1、3）各带一路变长数据（编号2、4），另有一路用不到的记录（编号9，5个字节）。

    参数: rng (random.Random): 随机数；count (int): 定长记录条数；id_bytes (int): 编号字节数；lengths (list | None): 各条内容的长度，省略时0至64随机；
        first (bool): 定长记录写在它的内容前面还是后面；offsets (bool): False时位置一律写0（记录仪还没有回填）。
    返回: (字节, {1: [(定长数据, 内容)], 3: …})。异常: 无。
    """
    out, expected, places = bytearray(), {1: [], 3: []}, {1: 0, 3: 0}
    for number in range(count):
        key = rng.choice((1, 3))
        content = rng.randbytes(rng.randrange(65) if lengths is None else lengths[number])
        fixed = struct.pack('<IQ', number, places[key] if offsets else 0)
        pieces = [key.to_bytes(id_bytes, 'little') + fixed, (key + 1).to_bytes(id_bytes, 'little') + struct.pack('<I', len(content)) + content]
        out += b''.join(pieces if first else pieces[::-1])
        places[key] += 4 + len(content)
        expected[key].append((fixed, content))
        if rng.random() < 0.2:
            out += (9).to_bytes(id_bytes, 'little') + rng.randbytes(5)
    return bytes(out), expected


def unsorted_file(data: 'Block | None', counts: dict, id_bytes: int = 1, **more: object) -> bytes:
    """包成一个未排序的文件。参数: data (Block | None): 数据；counts (dict): 编号→记录数；id_bytes (int): 编号字节数；more (object): 传给assemble。返回: 文件内容。异常: 无。"""
    after = group(channel('x', 0, 0, 0, 40), counts.get(9, 0), 5, record_id=9)
    for key in (3, 1):
        store = group(None, counts.get(key, 0), 0, record_id=key + 1, flags=1, after=after)
        part = channel('n', 0, 0, 0, 32, after=channel('data', 1, 10, 4, 64, signal=store))
        after = group(part, counts.get(key, 0), FIXED, record_id=key, flags=2, name=f'CAN{key}', after=store)
    return assemble(header(data_group(after, data, id_bytes)), **more)


class MDF4RecordTests(unittest.TestCase):
    """状态: root为临时目录；budget为内存额度；notes为最近一次读取留下的说明。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.budget = Path(folder.name), ResourceBudget()

    def read(self, content: bytes, only: 'tuple | None' = None, **more: object) -> dict:
        """用被测代码读。参数: content (bytes): 文件；only (tuple | None): 只要哪几个编号；more (object): 传给MDF4File。返回: {编号: [(定长数据, 内容)]}。异常: 见read_groups。"""
        path = self.root / 'x.mf4'
        path.write_bytes(content)
        result = {}
        with MDF4File(path, self.budget, **more) as opened:
            item = opened.data_groups[0]
            wanted = {one: tuple(part for part in opened.channels(one) if part.kind == mdf_blocks.VLSD) for one in item.groups
                      if not one.flags & mdf_blocks.VLSD_GROUP and (only is None or one.record_id in only)}
            for one, block, values in (part for parts in read_groups(opened, item, wanted) for part in parts):
                fixed = [bytes(row) for row in block.field(item.id_bytes, one.data_bytes)]
                if 'data' in values:
                    matrix, lengths = values['data']
                    self.assertTrue(all(not row[size:].any() for row, size in zip(matrix, lengths)))
                    fixed = [(row, bytes(line[:size])) for row, line, size in zip(fixed, matrix, lengths)]
                result.setdefault(one.record_id, []).extend(fixed)
            self.notes = opened.notes
        self.assertEqual(self.budget.ram_bytes, 0)
        return result

    def counts(self, expected: dict, data: bytes = b'') -> dict:
        """各路的条数。参数: expected (dict): mixed的第二项；data (bytes): 不使用。返回: {编号: 条数}。异常: 无。"""
        return {key: len(rows) for key, rows in expected.items()}

    def test_unsorted_records_and_variable_data(self):
        """编号占1、2、4、8个字节；内容写在记录前或后；数据整块、在任意字节切段、压缩与转置，读出的与写进去的相同；帧长都相同时也相同。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(7)
        for id_bytes, first, lengths in ((1, True, None), (1, False, None), (2, True, None), (4, True, None), (8, False, None), (1, True, [8] * 300), (1, True, [0] * 300)):
            data, expected = mixed(rng, 300, id_bytes=id_bytes, lengths=lengths, first=first)
            cuts = sorted(rng.sample(range(1, len(data)), 6))
            parts = [data[a:b] for a, b in zip([0] + cuts, cuts + [len(data)])]
            layouts = {'one block': Block('DT', data=data), 'cut anywhere': listed([Block('DT', data=part) for part in parts]),
                       'compressed': listed([packed(part) for part in parts], True), 'transposed': listed([packed(part, 11) for part in parts], True)}
            for name, block in layouts.items():
                with self.subTest(id_bytes=id_bytes, first=first, layout=name, same=lengths and lengths[0]):
                    content = unsorted_file(block, {**self.counts(expected), 9: self.others(data, id_bytes)}, id_bytes)
                    got = self.read(content)
                    self.assertEqual({key: got[key] for key in (1, 3)}, expected)
                    self.assertEqual(len(got.get(9, [])), self.others(data, id_bytes))
                    self.assertEqual(self.read(content, only=(3,)), {3: expected[3]})
                    with ThreadPoolExecutor(3) as pool, mock.patch.object(mdf_blocks, 'BLOCK_BYTES', 200):
                        self.assertEqual(self.read(content, only=(1, 3), pool=pool), expected)

    @staticmethod
    def others(data: bytes, id_bytes: int) -> int:
        """参考读法：逐条走一遍，数编号9的记录。参数: data (bytes): 混写的记录；id_bytes (int): 编号字节数。返回: int。异常: AssertionError为编号不对。"""
        at, count = 0, 0
        while at < len(data):
            key = int.from_bytes(data[at:at + id_bytes], 'little')
            at += id_bytes
            assert key in (1, 2, 3, 4, 9)
            count += key == 9
            at += {1: FIXED, 3: FIXED, 9: 5}.get(key) or 4 + struct.unpack_from('<I', data, at)[0]
        return count

    def test_sorted_file_with_separate_data(self):
        """已排序的文件，内容另存在SD块里（整块、分段、压缩），记录与内容的分段对不齐也读得对。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(9)
        rows, store, place = [], bytearray(), 0
        for number in range(400):
            content = rng.randbytes(rng.choice((0, 3, 8, 8, 64)))
            rows.append((struct.pack('<IQ', number, place), content))
            store += struct.pack('<I', len(content)) + content
            place += 4 + len(content)
        plain, store = b''.join(row for row, _ in rows), bytes(store)
        cuts = [0, 5, 900, 901, 7000, len(store)]
        pieces = [store[a:b] for a, b in zip(cuts, cuts[1:])]
        for name, signal in {'one block': Block('SD', data=store), 'cut anywhere': listed([Block('SD', data=part) for part in pieces]),
                             'compressed': listed([packed(part, kind=b'SD') for part in pieces], True)}.items():
            for records in (Block('DT', data=plain), listed([packed(plain[a:a + FIXED * 90], FIXED) for a in range(0, len(plain), FIXED * 90)], True)):
                with self.subTest(signal=name):
                    part = channel('n', 0, 0, 0, 32, after=channel('data', 1, 10, 4, 64, signal=signal))
                    content = assemble(header(data_group(group(part, 400, FIXED), records)))
                    self.assertEqual(self.read(content), {0: rows})

    def test_recording_that_was_not_closed(self):
        """没有正常结束的文件：长度没回填的数据读到文件末尾；断在一条记录中间时丢掉那一条并说明；位置没回填时按先后对应；末尾的空白处停下。参数: 无。返回: None。异常: 断言失败。"""
        flags = mdf_blocks.COUNTERS_OPEN | mdf_blocks.LAST_BLOCK_OPEN
        mark = dict(mark=b'UnFinMF ')
        for offsets in (True, False):
            data, expected = mixed(random.Random(3), 80, offsets=offsets)
            more = dict(mark, flags=flags | (0 if offsets else mdf_blocks.OFFSETS_OPEN))
            for length in (0, 24, 10 ** 6):
                content = unsorted_file(None, {}, **more)
                # 数据块放在文件最后：先拼好其余部分，再把数据组的数据链接指到末尾。
                place = content.index(b'##DG') + 24 + 16
                content = content[:place] + struct.pack('<Q', len(content)) + content[place + 8:] + struct.pack('<4s4xQQ', b'##DT', length, 0) + data
                with self.subTest(offsets=offsets, length=length):
                    self.assertEqual(self.read(content, only=(1, 3)), expected)
                    self.assertEqual(self.notes, [])
                    self.assertEqual(self.read(content + bytes(50), only=(1, 3)), expected)
                    self.assertRegex(self.notes[0], 'stopped at an unknown record .record ID 0 is not declared.*50 bytes were not read')
                    last = max(expected, key=lambda key: expected[key][-1][0][:4][::-1])
                    short = self.read(content[:-1], only=(1, 3))
                    self.assertTrue(all(expected[key][:len(short[key])] == short[key] for key in short))
                    self.assertLessEqual(sum(map(len, expected.values())) - sum(map(len, short.values())), 1, last)
                    self.assertRegex(self.notes[0], 'not closed properly; .*dropped')
        # 已排序、记录数没回填：读到末尾；压缩段写到一半：丢掉那一段并说明。
        plain = bytes(range(FIXED * 6))
        content = assemble(header(data_group(group(channel('n', 0, 0, 0, 32), 0, FIXED), Block('DT', data=plain + b'xyz'))), flags=flags, **mark)
        path = self.root / 'y.mf4'
        path.write_bytes(content)
        with MDF4File(path, self.budget) as opened:
            blocks = list(opened.record_blocks(opened.data_groups[0]))
            self.assertEqual(b''.join(bytes(block.field(0, FIXED)) for block in blocks)[:len(plain)], plain)
        whole = listed([packed(plain, FIXED), packed(bytes(300), FIXED)], True)
        content = assemble(header(data_group(group(channel('n', 0, 0, 0, 32), 0, FIXED), whole)), flags=flags | 0x10, **mark)
        path.write_bytes(content[:-10])
        with MDF4File(path, self.budget) as opened:
            self.assertEqual(b''.join(bytes(block.field(0, FIXED)) for block in opened.record_blocks(opened.data_groups[0])), plain)
            self.assertRegex(opened.notes[0], 'stopped inside a compressed block')

    def test_starts_equal_a_step_by_step_walk(self):
        """整批找出的起点与逐条走的相同：编号宽度、记录种类、内容里恰好像编号的字节、比窗口长的记录、断在中间、没有声明的编号。

        参数: 无。返回: None。异常: 断言失败。
        """
        def walk(data: bytes, id_bytes: int, sizes: dict) -> tuple:
            """逐条走的参考。参数: data (bytes): 数据；id_bytes (int): 编号字节数；sizes (dict): 编号→字节数，0为变长。返回: ({编号: 起点列表}, 停下的位置)。异常: 无。"""
            place, found = 0, {key: [] for key in sizes}
            while place + id_bytes <= len(data):
                key = int.from_bytes(data[place:place + id_bytes], 'little')
                size = sizes.get(key, -1)
                if size == 0 and place + id_bytes + 4 <= len(data):
                    size = id_bytes + 4 + struct.unpack_from('<I', data, place + id_bytes)[0]
                if size <= 0 or place + size > len(data):
                    break
                found[key].append(place)
                place += size
            return found, place

        rng = random.Random(21)
        for case in range(500):
            id_bytes = rng.choice((0, 1, 1, 1, 2, 4, 8))
            few = min(4 if rng.random() < 0.8 else 1 << 30, 1 << 8 * id_bytes)
            sizes = {key: rng.choice((0, id_bytes + rng.randrange(30))) for key in rng.sample(range(few), rng.randint(1, min(4, few)))} if id_bytes else {0: 0}
            alphabet, lengths = rng.choice((range(256), range(4), (0,), (1, 2))), rng.choice(((8,), (0,), range(12), (3, 4, 200), (300, 70000)))
            parts = []
            for _ in range(rng.randrange(300 if max(lengths) < 1000 else 5)):
                key = rng.choice(list(sizes))
                size = sizes[key]
                body = bytes(rng.choices(alphabet, k=size - id_bytes if size else rng.choice(lengths)))
                parts.append(key.to_bytes(id_bytes, 'little') + (body if size else struct.pack('<I', len(body)) + body))
            data, middle = b''.join(parts), len(parts) // 2
            # 没有声明的编号：完全不认识的，或只有前两个字节相同的。
            stray = rng.randbytes(9) if id_bytes < 4 or rng.random() < 0.5 else rng.choice(list(sizes)).to_bytes(id_bytes, 'little')[:2] + rng.randbytes(id_bytes - 2)
            data = rng.choice((data, data[:rng.randrange(len(data) + 1)], b''.join((*parts[:middle], stray, *parts[middle:]))))
            with self.subTest(case=case), mock.patch.object(mdf_records, '_WINDOW', rng.choice((7, 64, 300, 1 << 16))), mock.patch.object(mdf_records, '_PRUNE_ROUNDS', rng.randrange(3)):
                layout, whole = mdf_records._Layout(id_bytes, sizes), np.frombuffer(data, np.uint8)
                starts, place = layout.starts(whole)
                self.assertEqual(({key: found.tolist() for key, found in layout.split(whole, starts).items()}, place), walk(data, id_bytes, sizes))

    def test_long_repeats(self):
        """一长段都是同样几条记录的排法：一次认完；中间换了长度、换了编号、断在一条中间、整段内容恰好像另一种排法时，与逐条走相同。参数: 无。返回: None。异常: 断言失败。"""
        rng, sizes = random.Random(9), {1: 13, 2: 0, 7: 6}
        def record(key: int, length: int = 8) -> bytes:
            """一条记录。参数: key (int): 编号；length (int): 变长内容的字节数。返回: 字节。异常: 无。"""
            return bytes([key]) + (struct.pack('<I', length) + rng.randbytes(length) if key == 2 else rng.randbytes(sizes[key] - 1))
        plain = lambda count: b''.join(record(1) + record(2) for _ in range(count))
        # 内容本身写满“编号2、长度8”的样子，看上去处处是起点。
        tricky = b''.join(record(1) + bytes([2]) + struct.pack('<I', 13) + bytes([2]) + struct.pack('<I', 8) + bytes(8) for _ in range(9000))
        cases = dict(one=b''.join(record(7) for _ in range(40000)), two=plain(9000), four=b''.join(record(1) + record(2, 3) + record(7) + record(2) for _ in range(6000)),
                     length=plain(6000) + record(1) + record(2, 5) + plain(6000), key=plain(6000) + record(7) + plain(5000), cut=plain(6000)[:-3], tricky=tricky,
                     # 一条加长的记录，内容里正好装着一对同样排法的记录：按编号看还在重复，按长度看不是。
                     inside=plain(5000) + record(1) + bytes([2]) + struct.pack('<I', 8 + 26) + bytes(8) + plain(1) + plain(5000),
                     long=plain(5000) + record(1) + record(2, 70000) + plain(5000), short=b''.join(plain(100) + record(7) for _ in range(120)))
        hits = []
        original = mdf_records._Layout._repeated
        def repeated(layout: object, data: np.ndarray, starts: np.ndarray, position: int) -> tuple:
            """记下整段认出了多少字节。参数: 见_Layout._repeated。返回: 原结果。异常: 无。"""
            found = original(layout, data, starts, position)
            hits.append(found[1])
            return found
        for name, data in cases.items():
            with self.subTest(name), mock.patch.object(mdf_records._Layout, '_repeated', repeated):
                hits.clear()
                expected, position = [], 0
                while position < len(data):
                    size = sizes[data[position]] or (5 + struct.unpack_from('<I', data, position + 1)[0] if position + 5 <= len(data) else len(data))
                    if position + size > len(data):
                        break
                    expected.append(position)
                    position += size
                found, stopped = mdf_records._Layout(1, sizes).starts(np.frombuffer(data, np.uint8))
                self.assertEqual((found.tolist(), stopped), (expected, position))
                self.assertGreaterEqual(sum(hits), 0 if name == 'short' else len(data) // 5)

    def test_damaged_records(self):
        """正常结束的文件：编号没有声明、编号重复、编号太大、断在记录中间、条数不符、位置指错或倒退、内容缺失，都报错。参数: 无。返回: None。异常: 断言失败。"""
        data, expected = mixed(random.Random(5), 40)
        counts = {**self.counts(expected), 9: self.others(data, 1)}
        good = unsorted_file(Block('DT', data=data), counts)
        self.assertEqual(self.read(good, only=(1, 3)), expected)
        two = [struct.pack('<BIQ', 1, 0, 0), struct.pack('<BIQ', 1, 1, 6), struct.pack('<BI', 2, 2) + b'ab', struct.pack('<BI', 2, 1) + b'c']
        only = {1: 2}
        self.assertEqual(self.read(unsorted_file(Block('DT', data=b''.join(two)), only), only=(1,)), {1: [(two[0][1:], b'ab'), (two[1][1:], b'c')]})
        cases = [(unsorted_file(Block('DT', data=data + b'\x07'), counts), 'record ID 7 is not declared'), (unsorted_file(Block('DT', data=data[:-1]), counts), 'ends inside a record'),
                 (unsorted_file(Block('DT', data=data), {**counts, 1: counts[1] + 1}), f'declares {counts[1] + 1} records in group 1, but it holds {counts[1]}'),
                 (unsorted_file(Block('DT', data=b''.join((two[0], struct.pack('<BIQ', 1, 1, 5), *two[2:]))), only), 'points at a wrong place'),
                 (unsorted_file(Block('DT', data=b''.join((two[1], two[0], *two[2:]))), only), 'not stored in record order'),
                 (unsorted_file(Block('DT', data=b''.join(two[:3])), only), 'data of 1 records in group 1 is missing'),
                 (assemble(header(data_group(group(None, 1, 1, after=group(None, 1, 1)), Block('DT', data=bytes(4)), 1))), 'missing or repeated'),
                 (assemble(header(data_group(group(None, 1, 1, record_id=1, after=group(None, 1, 1)), Block('DT', data=bytes(4)), 0))), 'missing or repeated'),
                 (assemble(header(data_group(group(None, 1, 1, record_id=256, after=group(None, 1, 1)), Block('DT', data=bytes(4)), 1))), 'does not fit into 1 bytes')]
        for content, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(MDFError, message):
                self.read(content)


if __name__ == '__main__':
    unittest.main()
