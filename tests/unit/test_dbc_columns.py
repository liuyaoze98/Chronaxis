"""验证DBC信号的整批取值（PERF-ROUND3-01/G6）逐值与cantools逐帧解码相同。

要核对的情况:
    随机生成的几百个信号：小端与大端、有符号与无符号、长度1到64位、各种起始位（含跨字节、跨8个字节）、
    系数与偏移为整数或小数或一整一小、带取值表的信号；每个信号在全0、全1、单个位为1和随机的数据上取值。
    几种不能整批取值的定义：多路复用报文、浮点编码的信号、可能超出int64的整数换算——应当返回None，交回逐帧解码。
真值来源: cantools对每一帧调用`decode(数据, decode_choices=False)`的结果。核对取值相等、Python类型相同（int对int、
    float对float），小数结果逐位相同（用十六进制写法比较，正零负零也区分）。
另核对: 报文定义里没有的信号名返回None；数据比报文长时只用前面的字节。
"""
import random
import unittest

import cantools
import numpy as np

from chronaxis.sources.dbc_columns import MessageColumns

HEADER = 'VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'


def exact(value: object) -> object:
    """把一个值换成可逐位比较的写法。参数: value为int或float。返回: (类型名, 整数或float的十六进制文本)。异常: 无。"""
    return (type(value).__name__, value.hex() if type(value) is float else value)


class DBCColumnTests(unittest.TestCase):
    """整批取值与cantools逐帧解码逐值相同。"""

    def payloads(self, generator: random.Random, length: int, count: int = 160) -> np.ndarray:
        """一批数据：全0、全1、每个位单独为1，再加随机的。参数: generator为随机源；length为字节数；count为随机行数。返回: uint8矩阵。异常: 无。"""
        rows = [bytes(length), bytes([255]) * length]
        for bit in range(length * 8):
            row = bytearray(length)
            row[bit // 8] = 1 << (bit % 8)
            rows.append(bytes(row))
        rows += [bytes(generator.randrange(256) for _ in range(length)) for _ in range(count)]
        return np.frombuffer(b''.join(rows), dtype=np.uint8).reshape(len(rows), length)

    def check(self, message: object, payloads: np.ndarray) -> int:
        """核对一种报文的全部信号。参数: message为cantools报文；payloads为数据矩阵。返回: 整批取出的信号个数。异常: 断言失败。"""
        columns = MessageColumns(message)
        expected = [message.decode(bytes(row), decode_choices=False) for row in payloads]
        taken = 0
        for signal in message.signals:
            got = columns.take(payloads, signal.name)
            if got is None:
                continue
            taken += 1
            self.assertEqual([exact(value) for value in got.tolist()], [exact(item[signal.name]) for item in expected],
                             (message.name, signal.name, signal.start, signal.length, signal.byte_order, signal.is_signed,
                              signal.conversion.scale, signal.conversion.offset))
        return taken

    def test_random_signals(self):
        """随机信号：各种字节序、符号、长度、起始位与换算，全部整批取出并与cantools相同。"""
        generator = random.Random(20261218)
        scales = (1, 2, 5, -3, 0.5, 0.1, 0.001, 1.25, -0.25, 0.392156862745098, 1e-6, 100)
        offsets = (0, 1, -40, 100, 0.5, -273.15, 0.0, 1000.25)
        lines, identifier = [HEADER], 256
        wanted = 0
        for _ in range(420):
            length = generator.choice((1, 2, 3, 4, 7, 8, 9, 12, 13, 16, 17, 24, 31, 32, 33, 40, 48, 56, 63))
            little = generator.random() < 0.5
            if little:
                start = generator.randrange(0, 64 - length + 1)
            else:
                # 大端信号的起始位是最高位：先按从数据开头数起的位号选位置，再换回DBC的写法。
                network = generator.randrange(0, 64 - length + 1)
                start = 8 * (network // 8) + (7 - network % 8)
            sign = '-' if generator.random() < 0.4 else '+'
            scale, offset = generator.choice(scales), generator.choice(offsets)
            lines.append(f'BO_ {identifier} M{identifier}: 8 Node\n SG_ S : {start}|{length}@{1 if little else 0}{sign} ({scale!r},{offset!r}) [0|0] "" Node\n')
            identifier += 1
            wanted += 1
        # 一种报文里放好几个互不重叠的信号，其中一个带取值表。
        lines.append('BO_ 100 Multi: 8 Node\n'
                     ' SG_ A : 0|8@1+ (2,0) [0|510] "V" Node\n'
                     ' SG_ B : 8|12@1- (0.25,-10) [0|0] "A" Node\n'
                     ' SG_ C : 31|16@0+ (1,0) [0|0] "" Node\n'
                     ' SG_ D : 40|4@1+ (1,0) [0|15] "" Node\n'
                     ' SG_ E : 55|10@0- (0.1,5) [0|0] "" Node\n'
                     'VAL_ 100 D 0 "off" 1 "on" 2 "fault" ;\n')
        database = cantools.database.load_string(''.join(lines), strict=False)
        taken, refused = 0, []
        for message in database.messages:
            payloads = self.payloads(generator, message.length)
            found = self.check(message, payloads)
            taken += found
            if found < len(message.signals):
                columns = MessageColumns(message)
                refused += [signal for signal in message.signals if columns.take(payloads, signal.name) is None]
        self.assertEqual(taken + len(refused), wanted + 5)
        # 没有整批取出的只应是“整数系数乘上去可能超出int64”的那几个（信号很长、系数是大于1的整数），其余全部取出。
        self.assertLess(len(refused), 20)
        for signal in refused:
            scale, offset = signal.conversion.scale, signal.conversion.offset
            self.assertIs(type(scale), int)
            self.assertGreater((1 << signal.length) * abs(scale) + (abs(offset) if type(offset) is int else 0), (1 << 63) - 1)

    def test_full_width_signals(self):
        """64位信号：有符号的整批取出；无符号的在有值超出int64时返回None，全在范围内时取出。"""
        database = cantools.database.load_string(
            HEADER + 'BO_ 1 Wide: 8 Node\n SG_ U : 0|64@1+ (1,0) [0|0] "" Node\nBO_ 2 Signed: 8 Node\n SG_ S : 0|64@1- (1,0) [0|0] "" Node\n'
            'BO_ 3 Big: 8 Node\n SG_ S : 7|64@0- (1,0) [0|0] "" Node\n', strict=False)
        generator = random.Random(5)
        payloads = self.payloads(generator, 8)
        for name in ('Signed', 'Big'):
            self.assertEqual(self.check(database.get_message_by_name(name), payloads), 1)
        wide = MessageColumns(database.get_message_by_name('Wide'))
        self.assertIsNone(wide.take(payloads, 'U'))
        small = payloads.copy()
        small[:, 7] &= 0x7F
        self.assertEqual(self.check(database.get_message_by_name('Wide'), small), 1)

    def test_irregular_definitions(self):
        """不能整批取值的定义返回None：多路复用报文、浮点编码的信号、整数换算可能超出int64、报文里没有的名字。"""
        database = cantools.database.load_string(
            HEADER + 'BO_ 10 Mux: 8 Node\n SG_ Selector M : 0|8@1+ (1,0) [0|0] "" Node\n SG_ First m0 : 8|8@1+ (1,0) [0|0] "" Node\n'
            ' SG_ Second m1 : 8|16@1+ (1,0) [0|0] "" Node\n'
            'BO_ 11 Float: 8 Node\n SG_ Value : 0|32@1- (1,0) [0|0] "" Node\n SG_ Plain : 32|8@1+ (1,0) [0|0] "" Node\n'
            'BO_ 12 Huge: 8 Node\n SG_ Big : 0|60@1+ (1000,7) [0|0] "" Node\n SG_ Small : 60|4@1+ (3,7) [0|0] "" Node\n'
            'SIG_VALTYPE_ 11 Value : 1;\n', strict=False)
        generator = random.Random(9)
        payloads = self.payloads(generator, 8)
        mux = MessageColumns(database.get_message_by_name('Mux'))
        self.assertTrue(all(mux.take(payloads, name) is None for name in ('Selector', 'First', 'Second')))
        float_message = database.get_message_by_name('Float')
        self.assertTrue(float_message.get_signal_by_name('Value').conversion.is_float)
        self.assertIsNone(MessageColumns(float_message).take(payloads, 'Value'))
        self.assertEqual(self.check(float_message, payloads), 1)
        huge = database.get_message_by_name('Huge')
        self.assertIsNone(MessageColumns(huge).take(payloads, 'Big'))
        self.assertEqual(self.check(huge, payloads), 1)
        self.assertIsNone(MessageColumns(huge).take(payloads, 'NoSuchSignal'))

    def test_longer_payload(self):
        """数据比报文长（报文2字节，数据8字节）：只用前面的字节，与cantools相同。"""
        database = cantools.database.load_string(
            HEADER + 'BO_ 20 Short: 2 Node\n SG_ A : 0|8@1+ (2,0) [0|0] "" Node\n SG_ B : 15|8@0- (0.5,1) [0|0] "" Node\n', strict=False)
        message = database.get_message_by_name('Short')
        payloads = self.payloads(random.Random(3), 8)
        self.assertEqual(self.check(message, payloads), 2)


if __name__ == '__main__':
    unittest.main()
