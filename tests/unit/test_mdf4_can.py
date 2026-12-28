"""MDF 4总线记录里的CAN帧（MF4-01/A4）。

职责: 核对整批读出的帧（时刻、帧型、通道、ID、方向、DLC、长度、数据）与逐条、按位的参考读法相同：记录仪那样按位挤在一起、数据另存、几组混写的写法，
    以及每帧留64字节、浮点秒、各组分开的写法；时间换算逐纳秒准确；几组按时间合成一路的先后固定；字段缺失与错误有明白的报错。
输入: mdf4_case拼出的文件。约束: 同test_mdf4_blocks。
"""
from fractions import Fraction
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import numpy as np

from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_frames import EXTENDED_BIT, FLAG_REMOTE, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE
from chronaxis.sources import mdf_blocks
from chronaxis.sources.mdf_blocks import MDF4File, MDFError
from chronaxis.sources.mdf_can import FD_SIZES, FLAG_BRS, FLAG_ESI, CANGroups
from chronaxis.sources.mdf_values import raw_numbers
from mdf4_case import Block, assemble, channel, data_group, group, header, listed, packed, text

CAN = Block('SI', [text('CAN'), text('CAN'), None], struct.pack('<BBB5x', 2, 2, 0))


def linear(factor: float, offset: float = 0.0, unit: str = '') -> Block:
    """线性换算块。参数: factor (float)、offset (float): 系数与偏移；unit (str): 单位。返回: Block。异常: 无。"""
    return Block('CC', [None, text(unit) if unit else None, None, None], struct.pack('<BBHHHdddd', 1, 0, 0, 0, 2, 0, 0, offset, factor))


def chained(items: list) -> Block:
    """把几个通道串起来。参数: items (list): CN块，按先后。返回: 第一个。异常: 无。"""
    for one, after in zip(items, items[1:]):
        one.links[0] = after
    return items[0]


# 记录仪那样的写法：时间40位（每格50微秒），其余字段按位挤在3至9字节；(名字, 起始位, 位数)。
PACKED = (('BusChannel', 40, 2), ('ID', 42, 29), ('IDE', 71, 1), ('DLC', 72, 4), ('DataLength', 76, 7), ('Dir', 83, 1), ('EDL', 84, 1), ('BRS', 85, 1), ('ESI', 86, 1), ('DataBytes', 88, 64))


def packed_group(kind: str, cycles: int, record_id: int, store: 'Block | None', after: 'Block | None', drop: tuple = ()) -> Block:
    """按位挤在一起的一组。参数: kind (str): 如CAN_DataFrame；cycles (int): 记录数；record_id (int): 编号；store (Block | None): 数据字节所在的变长组；
    after (Block | None): 下一组；drop (tuple): 不写的字段。返回: CG块。异常: 无。"""
    parts = [channel(f'{kind}.{name}', 1 if name == 'DataBytes' else 0, 10 if name == 'DataBytes' else 0, at // 8, bits, bit=at % 8, signal=store if name == 'DataBytes' else None)
             for name, at, bits in PACKED if name not in drop and (store or name != 'DataBytes')]
    time = channel('Timestamp', 2, 0, 0, 40, sync=1, unit='s', conversion=linear(5e-05))
    return group(chained([time, channel(kind, 0, 10, 5, 48, part=chained(parts))]), cycles, 19, record_id=record_id, flags=2, name=f'{kind} {record_id}', source=CAN, after=after)


def random_frame(rng: random.Random, kind: int) -> tuple:
    """随机一帧。参数: rng (random.Random): 随机数；kind (int): 帧型。返回: (帧型, 通道, 含扩展标志的ID, 标志, DLC, 数据)。异常: 无。"""
    extended = rng.random() < 0.4
    identifier = rng.randrange(1 << 29) | EXTENDED_BIT if extended else rng.randrange(1 << 11)
    flags, dlc = rng.choice((0, FLAG_TX)), rng.randrange(16)
    if kind == KIND_REMOTE:
        return kind, rng.randint(1, 3), identifier, flags | FLAG_REMOTE, dlc, b''
    if kind == KIND_FD:
        return kind, rng.randint(1, 3), identifier, flags | rng.choice((0, FLAG_BRS)) | rng.choice((0, FLAG_ESI)), dlc, rng.randbytes(int(FD_SIZES[dlc]))
    return kind, rng.randint(1, 3), identifier, flags, dlc, rng.randbytes(min(dlc, 8))


def bits_of(frame: tuple, ticks: int, place: int) -> bytes:
    """按PACKED把一帧写成定长记录。参数: frame (tuple): 见random_frame；ticks (int): 时间格数；place (int): 数据字节的位置。返回: 19个字节。异常: 无。"""
    kind, number, identifier, flags, dlc, data = frame
    fields = dict(BusChannel=number, ID=identifier & 0x7FFFFFFF, IDE=identifier >> 31, DLC=dlc, DataLength=len(data), Dir=flags & 1, EDL=kind == KIND_FD, BRS=bool(flags & 2), ESI=bool(flags & 4), DataBytes=place)
    value = ticks
    for name, at, _ in PACKED:
        value |= int(fields[name]) << at
    return value.to_bytes(19, 'little')


class MDF4CANTests(unittest.TestCase):
    """状态: root为临时目录；budget为内存额度。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.budget = Path(folder.name), ResourceBudget()

    def read(self, content: bytes) -> list:
        """用被测代码读全部帧。参数: content (bytes): 文件。返回: [(时刻, 帧型, 通道, ID, 标志, DLC, 数据)]。异常: 见CANGroups。"""
        path = self.root / 'x.mf4'
        path.write_bytes(content)
        rows = []
        with MDF4File(path, self.budget) as opened:
            found = CANGroups(opened)
            self.others = found.others
            for part in found.frames():
                self.assertTrue(all(not row[size:].any() for row, size in zip(part.data, part.length)))
                rows += [(int(a), int(b), int(c), int(d), int(e), int(f), bytes(h[:g])) for a, b, c, d, e, f, g, h in
                         zip(part.stamp_ns, part.kind, part.channel, part.identifier, part.flags, part.dlc, part.length, part.data)]
        self.assertEqual(self.budget.ram_bytes, 0)
        return rows

    def recorder_file(self, rng: random.Random, count: int, cut: int = 700) -> tuple:
        """记录仪那样的文件：数据帧、远程帧、错误帧与它们的数据混写。参数: rng (random.Random): 随机数；count (int): 帧数；cut (int): 每段字节数。返回: (文件, 期望的帧)。异常: 无。"""
        plan = {KIND_DATA: (1, 2), KIND_REMOTE: (3, None), KIND_ERROR: (5, 6)}
        out, places, counts, expected, ticks = bytearray(), {2: 0, 6: 0}, {1: 0, 3: 0, 5: 0}, [], 0
        for _ in range(count):
            ticks += rng.choice((0, 0, 1, 7, 400000))
            kind = rng.choice((KIND_DATA,) * 6 + (KIND_FD,) * 6 + (KIND_REMOTE, KIND_ERROR))
            frame = random_frame(rng, kind)
            fixed, store = plan[KIND_DATA if kind == KIND_FD else kind]
            out += bytes([fixed]) + bits_of(frame, ticks, places.get(store, 0))
            if store:
                out += struct.pack('<BI', store, len(frame[5])) + frame[5]
                places[store] += 4 + len(frame[5])
            expected.append((ticks * 50000, fixed, counts[fixed], frame))
            counts[fixed] += 1
        errors = group(None, counts[5], 0, record_id=6, flags=1)
        data = group(None, counts[1], 0, record_id=2, flags=1)
        after = packed_group('CAN_ErrorFrame', counts[5], 5, errors, errors)
        after = packed_group('CAN_RemoteFrame', counts[3], 3, None, after)
        after = self._linked(packed_group('CAN_DataFrame', counts[1], 1, data, data), data, after)
        parts = [Block('DT', data=bytes(out[a:a + cut])) for a in range(0, len(out), cut)]
        # 同一时刻：先按组在文件里的先后，再按组内先后。
        ordered = [(stamp, *frame) for stamp, _, _, frame in sorted(expected, key=lambda item: item[:3])]
        return assemble(header(data_group(after, listed(parts), 1), 1783065546000000000)), ordered

    @staticmethod
    def _linked(first: Block, last: Block, after: Block) -> Block:
        """把两串通道组接起来。参数: first (Block): 前一串的开头；last (Block): 前一串的末尾；after (Block): 后一串。返回: first。异常: 无。"""
        last.links[0] = after
        return first

    def test_recorder_layout(self):
        """按位挤在一起、数据另存、三种帧混写：每个字段都与写进去的相同；段切得很碎、暂存时间很短时结果不变。参数: 无。返回: None。异常: 断言失败。"""
        for seed in range(4):
            content, expected = self.recorder_file(random.Random(seed), 500)
            with self.subTest(seed=seed):
                self.assertEqual(self.read(content), expected)
                with mock.patch('chronaxis.sources.mdf_can._SLACK_NS', 1):
                    self.assertEqual(self.read(content), expected)

    def test_wide_records_in_separate_groups(self):
        """每帧留64字节、浮点秒、三种帧各在自己的数据组：与写进去的相同，同一时刻按组的先后；压缩与不压缩相同。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(11)
        layout = (('BusChannel', 0, 1), ('ID', 1, 4), ('IDE', 5, 1), ('DLC', 6, 1), ('DataLength', 7, 1), ('DataBytes', 8, 64), ('Dir', 72, 1), ('EDL', 73, 1), ('BRS', 74, 1), ('ESI', 75, 1))
        rows, expected = {name: b'' for name in ('CAN_DataFrame', 'CAN_ErrorFrame', 'CAN_RemoteFrame')}, []
        names = list(rows)
        stamps = sorted(rng.randrange(0, 4 * 10 ** 6) * 1000 for _ in range(300))
        for stamp in stamps:
            place = rng.choice((0, 0, 0, 1, 2))
            kind = (rng.choice((KIND_DATA, KIND_FD)), KIND_ERROR, KIND_REMOTE)[place]
            frame = random_frame(rng, kind)
            _, number, identifier, flags, dlc, data = frame
            # 数据后面的字节故意写成非零：不能当成数据。
            rows[names[place]] += struct.pack('<dBIBBB64sBBBB', stamp / 1e9, number, identifier & 0x7FFFFFFF, identifier >> 31, dlc, len(data), data.ljust(64, b'\xEE'), flags & 1, kind == KIND_FD, bool(flags & 2), bool(flags & 4))
            expected.append((stamp, place, len(rows[names[place]]), frame))
        expected = [(stamp, *frame) for stamp, _, _, frame in sorted(expected, key=lambda item: item[:3])]
        for compress in (False, True):
            after = None
            for name in reversed(names):
                parts = chained([channel(f'{name}.{field}', 0, 10 if field == 'DataBytes' else 0, 8 + at, 8 * size) for field, at, size in layout])
                time = channel('time', 2, 4, 0, 64, sync=1, after=channel(name, 0, 10, 8, 8 * 76, part=parts))
                size = 84
                data = listed([packed(rows[name][a:a + 40 * size], size) for a in range(0, len(rows[name]), 40 * size)], True) if compress else Block('DT', data=rows[name])
                after = data_group(group(time, len(rows[name]) // size, size, flags=6, source=CAN), data, after=after)
            with self.subTest(compress=compress):
                self.assertEqual(self.read(assemble(header(after))), expected)

    def one_group(self, records: bytes, count: int, *, time: 'Block | None' = None, fields: tuple = (), size: int = 24, **more: object) -> bytes:
        """一组数据帧：时间8字节，ID 4字节，长度1字节，数据8字节，其余补空。参数: records (bytes): 记录；count (int): 条数；time (Block | None): 时间通道；
        fields (tuple): 另加的字段(名字, 字节, 位数)；size (int): 记录长；more (object): 传给group。返回: 文件。异常: 无。"""
        parts = [channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 13, 64)]
        parts += [channel(f'CAN_DataFrame.{name}', 0, 0, at, bits) for name, at, bits in fields]
        time = time or channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9))
        more.setdefault('flags', 2)
        return assemble(header(data_group(group(chained([time, *parts]), count, size, **more), Block('DT', data=records))))

    def test_field_outside_the_record(self):
        """字段写在记录外面（文件损坏）：ID、长度、数据字节、时间都报错写出通道名，不补0。参数: 无。返回: None。异常: 断言失败。"""
        records = bytes(24) * 3
        self.assertEqual(len(self.read(self.one_group(records, 3))), 3)
        for name, at, bits in (('ID', 22, 32), ('DataLength', 24, 8), ('BusChannel', 23, 16)):
            parts = {'ID': (8, 32), 'DataLength': (12, 8), 'DataBytes': (13, 64)} | {name: (at, bits)}
            time = channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9))
            fields = [channel(f'CAN_DataFrame.{item}', 0, 10 if item == 'DataBytes' else 0, *place) for item, place in parts.items()]
            with self.subTest(name=name), self.assertRaisesRegex(MDFError, f'channel CAN_DataFrame.{name} lies outside its records'):
                self.read(assemble(header(data_group(group(chained([time, *fields]), 3, 24, flags=2), Block('DT', data=records)))))
        filled = b''.join(struct.pack('<QIB8sxxx', n, 5, 8, b'abcdefgh') for n in range(3))
        fields = [channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 20, 64)]
        time = channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9))
        with self.assertRaisesRegex(MDFError, 'DataBytes lies outside its records'):
            self.read(assemble(header(data_group(group(chained([time, *fields]), 3, 24, flags=2), Block('DT', data=filled)))))

    def test_exact_time(self):
        """时间换算与按分数精确计算的结果逐纳秒相同：整数配1纳秒、50微秒、三分之一毫秒、带偏移，大到64位放不下中间结果；浮点秒；负数。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(2)

        def expected(raw, factor, offset):
            """参考算法：系数按十进制写法取分数，取最近的整数。参数: raw为原始值；factor、offset为系数与偏移。返回: int。异常: 无。"""
            from decimal import Decimal
            return ((raw if isinstance(raw, int) else Fraction(raw)) * Fraction(Decimal(repr(factor))) * 10 ** 9 + Fraction(Decimal(repr(offset))) * 10 ** 9 + Fraction(1, 2)).__floor__()

        big = 2 ** 53 + 1
        for code, form, factor, offset, values in ((0, 'Q', 1e-9, 0.0, [0, 1, big, 2 ** 62 + 1]), (0, 'Q', 5e-05, 0.0, [0, 3, 10 ** 9 + 7]), (0, 'Q', 1e-9, -2.5, [0, 10 ** 9]), (0, 'Q', 1 / 3000, 0.0, [0, 1, 2, 10 ** 7 + 1]),
                                                   (2, 'q', 1e-9, 0.0, [-5, 0, 7]), (0, 'Q', 1.25e-10, 0.0, [0, 1, 3, 5, 2 ** 61 + 5]), (1, '>Q', 1e-6, 0.0, [0, 9, 10 ** 12 + 1]),
                                                   (4, 'd', 1.0, 0.0, sorted(rng.uniform(0, 1e6) for _ in range(50)) + [1e9 + 0.1])):
            records = b''.join(struct.pack(form if form[0] == '>' else '<' + form, value).ljust(24, b'\0') for value in values)
            time = channel('t', 2, code, 0, 64, sync=1, conversion=linear(factor, offset, 's'))
            with self.subTest(form=form, factor=factor):
                self.assertEqual([row[0] for row in self.read(self.one_group(records, len(values), time=time))], [expected(value, factor, offset) for value in values])
        records = b''.join(struct.pack('<d', value).ljust(24, b'\0') for value in (-0.25, 0.0, 1.5))
        self.assertEqual([row[0] for row in self.read(self.one_group(records, 3, time=channel('t', 2, 4, 0, 64, sync=1)))], [-250_000_000, 0, 1_500_000_000])
        virtual = channel('t', 3, 0, 0, 0, sync=1, conversion=linear(0.01))
        with mock.patch.object(mdf_blocks, 'BLOCK_BYTES', 48):
            self.assertEqual([row[0] for row in self.read(self.one_group(bytes(24 * 5), 5, time=virtual))], [0, 10 ** 7, 2 * 10 ** 7, 3 * 10 ** 7, 4 * 10 ** 7])

    def test_optional_fields(self):
        """没有通道号当作通道1，没有方向当作接收；扩展标志写在ID最高位；失效位标着的可选字段当作没写；远程帧没有DLC时记下来；没有DLC的CAN FD帧。参数: 无。返回: None。异常: 断言失败。"""
        row = struct.pack('<QIB8s', 1000, 0x123, 2, b'ab').ljust(24, b'\0')
        high = struct.pack('<QIB8s', 2000, 0x80000123, 1, b'c').ljust(24, b'\0')
        self.assertEqual(self.read(self.one_group(row + high, 2)), [(1000, KIND_DATA, 1, 0x123, 0, 2, b'ab'), (2000, KIND_DATA, 1, EXTENDED_BIT | 0x123, 0, 1, b'c')])
        # 方向字段的失效位在失效位区第1位：第一条有效，第二条无效。
        parts = chained([channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9)), channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8),
                         channel('CAN_DataFrame.DataBytes', 0, 10, 13, 64), channel('CAN_DataFrame.Dir', 0, 0, 21, 8, flags=2, invalid=1)])
        one = row[:21] + b'\x01\0\0'
        content = assemble(header(data_group(group(parts, 2, 24, invalid=1, flags=2), Block('DT', data=one + b'\x00' + one + b'\x02'))))
        self.assertEqual([item[4] for item in self.read(content)], [FLAG_TX, 0])
        remote = chained([channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9)), channel('CAN_RemoteFrame.ID', 0, 0, 8, 32)])
        content = assemble(header(data_group(group(remote, 1, 24, flags=2), Block('DT', data=row))))
        self.assertEqual(self.read(content), [(1000, KIND_REMOTE, 1, 0x123, FLAG_REMOTE | FLAG_REMOTE_NO_DLC, 0, b'')])
        wide = chained([channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9)), channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 13, 512)])
        data = struct.pack('<QIB64s', 5, 1, 12, bytes(range(12)))
        self.assertEqual(self.read(assemble(header(data_group(group(wide, 1, 77, flags=2), Block('DT', data=data))))), [(5, KIND_FD, 1, 1, 0, 9, bytes(range(12)))])

    def test_other_buses_and_errors(self):
        """LIN只计数；没有CAN帧、缺时间、单位不对、时间倒退、长度与DLC不符、ID过大、分不清通道，各有明白的报错。参数: 无。返回: None。异常: 断言失败。"""
        lin = group(chained([channel('t', 2, 0, 0, 64, sync=1), channel('LIN_Frame', 0, 10, 8, 64)]), 7, 16, flags=2)
        row = struct.pack('<QIB8s', 1000, 0x123, 2, b'ab').ljust(24, b'\0')
        content = self.one_group(row, 1)
        self.read(content)
        self.assertEqual(self.others, {})
        parts = chained([channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9)), channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 13, 64)])
        both = data_group(group(parts, 1, 24, flags=2), Block('DT', data=row), after=data_group(lin, Block('DT', data=bytes(16 * 7))))
        self.assertEqual(len(self.read(assemble(header(both)))), 1)
        self.assertEqual(self.others, {'LIN_Frame': 7})
        time = channel('t', 2, 0, 0, 64, sync=1)
        two = [group(chained([channel('t', 2, 0, 0, 64, sync=1), channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 13, 64)]), 1, 24, flags=2, name=name) for name in ('CAN_A', 'CAN_B')]
        cases = [(assemble(header(data_group(lin, None))), 'holds no CAN frames; if it holds measured signals, write source_type: signal_mdf'),
                 (self.one_group(row, 1, time=channel('t', 0, 0, 0, 64)), 'has no time channel'), (self.one_group(row, 1, time=channel('t', 2, 0, 0, 64, sync=2)), 'has no time channel'),
                 (self.one_group(row, 1, time=channel('t', 2, 0, 0, 64, sync=1, unit='ms')), "is in 'ms', not in seconds"),
                 (self.one_group(row, 1, time=channel('t', 2, 0, 0, 64, sync=1, conversion=Block('CC', [None] * 4, struct.pack('<BBHHHdd6d', 2, 0, 0, 0, 6, 0, 0, *[1.0] * 6)))), 'not linear'),
                 (self.one_group(row + struct.pack('<QIB8s', 999, 1, 0, b'').ljust(24, b'\0'), 2), 'time goes backwards at record 1 of group 1'),
                 (self.one_group(row, 1, fields=(('DLC', 21, 8),)), 'record 0 in group 1 has 2 data bytes, but its DLC is 0'),
                 (self.one_group(row, 1, fields=(('IDE', 21, 8),)).replace(struct.pack('<I', 0x123), struct.pack('<I', 0x923)), 'CAN ID of record 0 in group 1 is too large'),
                 (self.one_group(row[:12] + b'\x09' + row[13:], 1), 'more data bytes than the 8 stored'),
                 (assemble(header(data_group(two[0], Block('DT', data=row), after=data_group(two[1], Block('DT', data=row))))), 'several CAN buses .CAN_A, CAN_B.'),
                 (self.one_group(row[:21] + b'\x02\0\0' + row, 2, fields=(('BusChannel', 21, 8),)), 'mixes frames with and without a CAN channel number'),
                 (assemble(header(data_group(group(chained([time, channel('CAN_DataFrame.ID', 0, 0, 8, 32)]), 1, 24, flags=2), Block('DT', data=row)))), 'without DataBytes')]
        for content, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(MDFError, message):
                self.read(content)
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_numbers_at_any_bit(self):
        """整数字段从任意一位开始、1至64位、有无符号、两种字节序，浮点两种字节序，与把整条记录当成一个大整数再移位的参考算法相同。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(6)
        rows = np.frombuffer(rng.randbytes(20 * 40), np.uint8).reshape(40, 20)
        blocks = (mdf_blocks.RecordBlock(rows), mdf_blocks.RecordBlock(rows.T.copy(), True))
        with MDF4File(self._empty(), self.budget) as opened:
            for bits in (1, 5, 8, 13, 16, 31, 32, 33, 57, 63, 64):
                for shift in range(8):
                    for code in range(4):
                        part = mdf_blocks.MDFChannel('x', '', 0, 0, code, 3, shift, bits, 0, None, 0, 0)
                        width, expected = (shift + bits + 7) // 8, []
                        for row in rows:
                            value = int.from_bytes(bytes(row[5:5 + width]), 'big' if code & 1 else 'little') >> shift & (1 << bits) - 1
                            expected.append(value - (1 << bits) if code > 1 and value >> (bits - 1) else value)
                        for block in blocks:
                            self.assertEqual(raw_numbers(opened, block, 2, part).tolist(), expected, (bits, shift, code))
            floats = np.array([[1.5, -2.25, 1000.0]], np.float64)
            for code, form in ((4, '<'), (5, '>')):
                for bits, kind in ((16, 'f2'), (32, 'f4'), (64, 'f8')):
                    data = floats.astype(form + kind)
                    block = mdf_blocks.RecordBlock(np.frombuffer(data.tobytes(), np.uint8).reshape(3, -1))
                    part = mdf_blocks.MDFChannel('x', '', 0, 0, code, 0, 0, bits, 0, None, 0, 0)
                    self.assertEqual(raw_numbers(opened, block, 0, part).tolist(), data[0].astype(np.float64).tolist())
            for part in (mdf_blocks.MDFChannel('x', '', 0, 0, 7, 0, 0, 8, 0, None, 0, 0), mdf_blocks.MDFChannel('x', '', 0, 0, 0, 0, 0, 65, 0, None, 0, 0), mdf_blocks.MDFChannel('x', '', 0, 0, 4, 0, 0, 24, 0, None, 0, 0)):
                with self.assertRaisesRegex(MDFError, 'channel x does not hold plain numbers'):
                    raw_numbers(opened, blocks[0], 0, part)

    def _empty(self) -> Path:
        """写一个没有数据组的文件。参数: 无。返回: 路径。异常: 无。"""
        path = self.root / 'empty.mf4'
        path.write_bytes(assemble(header(None)))
        return path

    def test_equal_times_across_blocks(self):
        """两组各在自己的数据组，同一时刻的帧横跨分段：先交出前一组的全部，再交出后一组的，分段大小不影响先后。参数: 无。返回: None。异常: 断言失败。"""
        def rows(first, stamps):
            """参数: first为ID起点；stamps为各条时刻。返回: 记录字节。异常: 无。"""
            return b''.join(struct.pack('<QIB8s', stamp, first + n, 1, b'a').ljust(24, b'\0') for n, stamp in enumerate(stamps))
        data = [rows(0x100, [1, 2, 2, 2, 2, 3]), rows(0x200, [2, 2, 2, 3, 3])]
        after = None
        for name, content in (('b', data[1]), ('a', data[0])):
            parts = chained([channel('t', 2, 0, 0, 64, sync=1, conversion=linear(1e-9)), channel('CAN_DataFrame.ID', 0, 0, 8, 32), channel('CAN_DataFrame.DataLength', 0, 0, 12, 8), channel('CAN_DataFrame.DataBytes', 0, 10, 13, 64)])
            after = data_group(group(parts, len(content) // 24, 24, flags=2, source=CAN), Block('DT', data=content), after=after)
        for size in (24, 48, 72, 1000):
            with self.subTest(size=size), mock.patch.object(mdf_blocks, 'BLOCK_BYTES', size):
                self.assertEqual([row[3] for row in self.read(assemble(header(after)))], [0x100, 0x101, 0x102, 0x103, 0x104, 0x200, 0x201, 0x202, 0x105, 0x203, 0x204])

    def test_records_written_late(self):
        """混写的文件里后写的记录晚到10秒以内照常归位；超过时报错，不交出次序错乱的帧。参数: 无。返回: None。异常: 断言失败。"""
        def content(late):
            """两组远程帧，第二组晚到late格（每格50微秒）。参数: late为格数。返回: 文件。异常: 无。"""
            rows = b''.join(b'\x01' + bits_of((KIND_REMOTE, 1, 1, 0, 0, b''), 10 ** 6 + n * 1000, 0) for n in range(200))
            rows += b'\x02' + bits_of((KIND_REMOTE, 2, 2, 0, 0, b''), 10 ** 6 + 199 * 1000 - late, 0)
            rows += b''.join(b'\x01' + bits_of((KIND_REMOTE, 1, 1, 0, 0, b''), 10 ** 6 + n * 1000, 0) for n in range(200, 1000))
            groups = packed_group('CAN_RemoteFrame', 1000, 1, None, packed_group('CAN_RemoteFrame', 1, 2, None, None))
            return assemble(header(data_group(groups, listed([Block('DT', data=rows[a:a + 800]) for a in range(0, len(rows), 800)]), 1)))
        rows = self.read(content(150000))
        self.assertEqual([row[0] for row in rows], sorted(row[0] for row in rows))
        self.assertEqual(sum(row[2] == 2 for row in rows), 1)
        with mock.patch('chronaxis.sources.mdf_can._SLACK_NS', 10 ** 9), self.assertRaisesRegex(MDFError, 'group 2 were written more than 1 s late'):
            self.read(content(150000))


if __name__ == '__main__':
    unittest.main()
