"""位段模型（BIT-SIGNAL-01/A1）：两种位置写法的换算、规范文字的往返、占用字节的计算，以及与DBC定义解码逐值相同。

2026-12-17 | [school] liuyaoze。
输入: 测试里直接写的bits对象、手写的数据字节，以及由同一组位段参数拼出的一小段DBC文字（合成数据，不是车辆数据）。
输出: 对BitField各项结果的断言。预期值的依据: 手算（例如05 62 F1 90 12 34的第4、5字节按高字节在前为0x1234＝4660，
    乘0.1减40得426.0）与cantools对等价DBC定义的解码结果。
约束: 不读日志、不写文件；需要cantools（项目的必需依赖）。
"""

import unittest

import cantools

from chronaxis.sources.bit_fields import BitField, BitFieldError, MAX_FRAME_BYTES, is_bit_field

OPTIONS = dict(decode_choices=False, allow_truncated=True)
REPLY = bytes.fromhex('0562F19012340000')  # 诊断应答：服务号0x62，标识0xF190，数据0x1234。


def decode(field: BitField, data: bytes) -> object:
    """用位段自己的定义解一帧数据。参数: field为位段；data为数据字节。返回: 解码值；帧太短时为None。异常: cantools错误传出。"""
    return field.decoder().decode(data, **OPTIONS).get(field.name)


class PositionForms(unittest.TestCase):
    """按字节与按位两种写法都换成DBC文件的起始位与位数。"""

    def test_bytes_big_endian_starts_at_highest_bit(self):
        """高字节在前：起始位是首字节的第7位；第4、5字节得到0x1234，换算后426.0。"""
        field = BitField.from_config({'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40})
        self.assertEqual((field.start_bit, field.bit_count, field.byte_order), (39, 16, 'big_endian'))
        self.assertEqual(decode(field, REPLY), 0x1234 * 0.1 - 40)
        self.assertEqual(decode(field, REPLY), 426.0)

    def test_bytes_little_endian_starts_at_lowest_bit(self):
        """低字节在前：起始位是首字节的第0位；第4、5字节12 34得到0x3412。"""
        field = BitField.from_config({'byte': 4, 'byte_count': 2, 'byte_order': 'little_endian'})
        self.assertEqual((field.start_bit, field.bit_count), (32, 16))
        self.assertEqual(decode(field, REPLY), 0x3412)

    def test_single_byte_needs_no_byte_order_and_has_one_spelling(self):
        """只占一个字节时不用写字节序；写不写、写哪种，得到的都是同一个位段。"""
        plain = BitField.from_config({'byte': 1})
        self.assertEqual(plain, BitField.from_config({'byte': 1, 'byte_count': 1, 'byte_order': 'big_endian'}))
        self.assertEqual(plain.name, 'bits:8|8@1+(1,0)')
        self.assertEqual(decode(plain, REPLY), 0x62)

    def test_bit_form_keeps_the_dbc_numbers(self):
        """按位写：数字原样使用。12 34 56里从第12位起的12位（低字节在前）是(0x563412>>12)&0xFFF。"""
        field = BitField.from_config({'start_bit': 12, 'bit_count': 12, 'byte_order': 'little_endian'})
        self.assertEqual((field.start_bit, field.bit_count), (12, 12))
        self.assertEqual(decode(field, bytes.fromhex('123456')), (0x563412 >> 12) & 0xFFF)

    def test_signed_and_integer_results(self):
        """有符号的0xFF是-1；factor、offset都是整数时结果保持整数，有一个是小数时结果为小数。
        整数值的小数（2.0）与整数（2）是同一个位段：cantools对两者都给出整数结果。"""
        self.assertEqual(decode(BitField.from_config({'byte': 0, 'signed': True}), b'\xff'), -1)
        whole = decode(BitField.from_config({'byte': 0, 'factor': 2, 'offset': 1}), b'\x05')
        self.assertEqual((whole, type(whole)), (11, int))
        part = decode(BitField.from_config({'byte': 0, 'factor': 0.5, 'offset': 1}), b'\x05')
        self.assertEqual((part, type(part)), (3.5, float))
        same = BitField.from_config({'byte': 0, 'factor': 2.0, 'offset': 1.0})
        self.assertEqual(same, BitField.from_config({'byte': 0, 'factor': 2, 'offset': 1}))
        self.assertEqual((type(same.factor), type(same.offset), same.name), (int, int, 'bits:0|8@1+(2,1)'))
        self.assertEqual((decode(same, b'\x05'), type(decode(same, b'\x05'))), (11, int))


class CanonicalName(unittest.TestCase):
    """规范文字放进定位模型的signal，任何进程都能还原出同一个位段。"""

    def test_round_trip(self):
        """各种参数写成文字再读回，对象相等，文字不变。"""
        cases = (
            BitField(39, 16, 'big_endian', False, 0.1, -40, ((1, 0x62), (2, 0xF1), (3, 0x90))),
            BitField(0, 1, 'little_endian'),
            BitField(0, 64, 'little_endian', True, -1, 5),
            BitField(7, 12, 'big_endian', True, 1e-05, 2.5),
            BitField(8, 8, 'little_endian', False, 1.0, 0),
        )
        for field in cases:
            with self.subTest(name=field.name):
                again = BitField.parse(field.name)
                self.assertEqual(again, field)
                self.assertEqual(again.name, field.name)
                self.assertEqual((type(again.factor), type(again.offset)), (type(field.factor), type(field.offset)))
                self.assertTrue(is_bit_field(field.name))

    def test_example_text(self):
        """文字采用DBC的记法：起始位|位数@字节序 符号(factor,offset)，only_if接在问号后。"""
        field = BitField.from_config({'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40,
                                      'only_if': {'3': 0x90, '1': 0x62, '2': 0xF1}})
        self.assertEqual(field.name, 'bits:39|16@0+(0.1,-40)?1=98&2=241&3=144')

    def test_only_canonical_text_is_accepted(self):
        """同一位段只接受一种文字；多余的0、空格、未知片段、不合法参数都拒绝。"""
        for text in ('bits:08|8@1+(1,0)', 'bits:8|8@1+(01,0)', 'bits:8|8@1+(1,0) ', 'bits:8|8@2+(1,0)', 'bits:8|0@1+(1,0)',
                     'bits:8|65@1+(1,0)', 'bits:8|8@1+(0,0)', 'bits:8|8@1+(1.50,0)', 'bits:8|8@1+(2.0,0)', 'bits:8|8@1+(nan,0)', 'bits:8|8@1+(1,0)?2=1&1=1',
                     'bits:8|8@1+(1,0)?1=256', 'bits:8|8@1+(1,0)?1=1&1=2', 'Power', 'bits:', 8):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    BitField.parse(text)
        self.assertFalse(is_bit_field('Power'))
        self.assertFalse(is_bit_field(None))


class OccupiedBytes(unittest.TestCase):
    """占用的字节与位：决定帧够不够长，也用于给人看的版式说明。"""

    def test_examples(self):
        """手算的几个例子。高字节在前：从起始位往低位数，用完接下一个字节的第7位。"""
        self.assertEqual(BitField(12, 12, 'little_endian').occupied(), ((1, 4, 7), (2, 0, 7)))
        self.assertEqual(BitField(3, 10, 'big_endian').occupied(), ((0, 0, 3), (1, 2, 7)))
        self.assertEqual(BitField(39, 16, 'big_endian').occupied(), ((4, 0, 7), (5, 0, 7)))
        self.assertEqual(BitField(5, 3, 'big_endian').occupied(), ((0, 3, 5),))
        self.assertEqual(BitField(39, 16, 'big_endian').needed_bytes, 6)

    def test_needed_bytes_is_exact(self):
        """所需字节数不多不少：按它造的定义cantools接受，少一个字节cantools拒绝；占用的位数加起来等于位数。"""
        from cantools.database.can import Message
        for order in ('little_endian', 'big_endian'):
            for start in range(0, 24):
                for count in (1, 2, 7, 8, 9, 15, 16, 17, 33, 64):
                    field = BitField(start, count, order)
                    with self.subTest(order=order, start=start, count=count):
                        self.assertEqual(sum(high - low + 1 for _, low, high in field.occupied()), count)
                        self.assertEqual(field.decoder().length, field.needed_bytes)
                        if field.needed_bytes > 1:
                            with self.assertRaises(Exception):
                                Message(0, 'short', field.needed_bytes - 1, [field.signal()])

    def test_frame_length(self):
        """帧比位段长时只用前面的字节；短时没有这个信号的值，不报错。"""
        field = BitField.from_config({'byte': 1, 'byte_count': 2, 'byte_order': 'little_endian'})
        self.assertEqual(decode(field, bytes(range(16))), 0x0201)
        self.assertIsNone(decode(field, bytes([1, 2])))

    def test_overlapping_fields_decode_separately(self):
        """一个整字节和它的低4位各自一条定义，互不影响。"""
        data = bytes.fromhex('00A5')
        self.assertEqual(decode(BitField.from_config({'byte': 1}), data), 0xA5)
        self.assertEqual(decode(BitField.from_config({'start_bit': 8, 'bit_count': 4, 'byte_order': 'little_endian'}), data), 0x5)


class SameAsDBC(unittest.TestCase):
    """同一段位，用位段参数造的定义与DBC定义的解码值、结果类型都相同。"""

    def test_against_equivalent_dbc(self):
        """把几个位段写成一段DBC文字交给cantools，再与位段各自解码的结果逐值比较。"""
        layouts = ((0, 8, 'little_endian', False, 1, 0), (8, 16, 'little_endian', True, 0.1, -40), (31, 12, 'big_endian', False, 0.5, 0),
                   (35, 4, 'big_endian', True, 1, 0), (40, 24, 'little_endian', False, 2, 10))
        lines = ['VERSION ""', 'NS_ :', 'BS_:', 'BU_: N', 'BO_ 256 M: 8 N']
        for index, (start, count, order, signed, factor, offset) in enumerate(layouts):
            lines.append(f' SG_ S{index} : {start}|{count}@{1 if order == "little_endian" else 0}{"-" if signed else "+"} ({factor},{offset}) [0|0] "" N')
        message = cantools.database.load_string('\n'.join(lines) + '\n', database_format='dbc').get_message_by_frame_id(256)
        # 固定的一组数据：递增、全0、全1和几种混合，覆盖符号位为0与为1。
        payloads = [bytes((seed * 37 + index * 91) % 256 for index in range(8)) for seed in range(40)] + [bytes(8), b'\xff' * 8]
        for payload in payloads:
            expected = message.decode(payload, **OPTIONS)
            for index, layout in enumerate(layouts):
                value = decode(BitField(*layout), payload)
                with self.subTest(payload=payload.hex(), layout=layout):
                    self.assertEqual(value, expected[f'S{index}'])
                    self.assertIs(type(value), type(expected[f'S{index}']))


class OnlyIf(unittest.TestCase):
    """only_if：只有指定字节等于给定值的帧才带这个信号。"""

    def test_matches(self):
        """读F190的应答符合；读别的标识的应答、否定应答、太短的帧都不符合。没有only_if时每帧都符合。"""
        field = BitField.from_config({'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'only_if': {'1': 0x62, '2': 0xF1, '3': 0x90}})
        self.assertTrue(field.matches(REPLY))
        self.assertFalse(field.matches(bytes.fromhex('0562F18C002A0000')))
        self.assertFalse(field.matches(bytes.fromhex('037F223100000000')))
        self.assertFalse(field.matches(bytes.fromhex('0562F1')))
        self.assertTrue(BitField.from_config({'byte': 1}).matches(b''))

    def test_integer_keys_are_accepted_too(self):
        """Python里直接给的整数键与配置文件里带引号的数字键等价。"""
        self.assertEqual(BitField.from_config({'byte': 0, 'only_if': {1: 2}}), BitField.from_config({'byte': 0, 'only_if': {'1': 2}}))


class Validation(unittest.TestCase):
    """写错时指出是bits里的哪个键。"""

    def test_errors_name_the_key(self):
        """每种错误写法对应的键。空字符串表示整个bits对象。"""
        cases = (
            ({'byte': 1, 'start_bit': 3}, 'start_bit'), ({}, ''), ('byte 1', ''), ({'byte': 1, 'byte_count': 2}, 'byte_order'),
            ({'start_bit': 0, 'bit_count': 8}, 'byte_order'), ({'start_bit': 0, 'byte_order': 'little_endian'}, 'bit_count'),
            ({'byte': 1, 'bit_count': 8}, 'bit_count'), ({'start_bit': 1, 'bit_count': 8, 'byte_count': 1, 'byte_order': 'big_endian'}, 'byte_count'),
            ({'byte': 1, 'factor': 0}, 'factor'), ({'byte': 1, 'factor': '0.1'}, 'factor'), ({'byte': 1, 'offset': float('inf')}, 'offset'),
            ({'byte': 1, 'signed': 1}, 'signed'), ({'byte': True}, 'byte'), ({'byte': 64}, 'byte'), ({'byte': 1, 'byte_count': 9}, 'byte_count'),
            ({'byte': 63, 'byte_count': 2, 'byte_order': 'big_endian'}, 'byte'), ({'byte': 1, 'byte_count': 2, 'byte_order': 'motorola'}, 'byte_order'),
            ({'start_bit': 511, 'bit_count': 2, 'byte_order': 'little_endian'}, 'start_bit'), ({'start_bit': 0, 'bit_count': 65, 'byte_order': 'little_endian'}, 'bit_count'),
            ({'byte': 1, 'only_if': {}}, 'only_if'), ({'byte': 1, 'only_if': {'1': 256}}, 'only_if'), ({'byte': 1, 'only_if': {'x': 1}}, 'only_if'),
            ({'byte': 1, 'only_if': {'64': 1}}, 'only_if'), ({'byte': 1, 'only_if': {'1': True}}, 'only_if'), ({'byte': 1, 'only_if': {1: 2, '1': 3}}, 'only_if'),
            ({'byte': 1, 'length': 8}, 'length'),
        )
        for raw, key in cases:
            with self.subTest(raw=raw):
                with self.assertRaises(BitFieldError) as caught:
                    BitField.from_config(raw)
                self.assertEqual(caught.exception.key, key)

    def test_limits(self):
        """最后一个字节是63（CAN FD）；刚好够的写法可以用。"""
        self.assertEqual(BitField.from_config({'byte': 62, 'byte_count': 2, 'byte_order': 'big_endian'}).needed_bytes, MAX_FRAME_BYTES)
        self.assertEqual(BitField.from_config({'start_bit': 448, 'bit_count': 64, 'byte_order': 'little_endian'}).needed_bytes, MAX_FRAME_BYTES)


class LayoutText(unittest.TestCase):
    """给人核对用的版式说明。"""

    def test_text(self):
        """整字节只写字节；不满一个字节的写出位号；只在一个字节里的不写字节序。"""
        self.assertEqual(BitField.from_config({'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40,
                                               'only_if': {'1': 0x62}}).layout_text(),
                         'bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62')
        self.assertEqual(BitField.from_config({'byte': 1}).layout_text(), 'byte 1, unsigned, value = raw')
        self.assertEqual(BitField(12, 12, 'little_endian', True, 1, 5).layout_text(),
                         'byte 1 bits 4-7, byte 2, little_endian, signed, value = raw + 5')
        self.assertEqual(BitField(3, 1, 'big_endian').layout_text(), 'byte 0 bit 3, unsigned, value = raw')


if __name__ == '__main__':
    unittest.main()
