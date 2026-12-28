"""CAN-TOOLS-04/B1：bits的bit简写——byte加bit取一个字节里的一位或连续几位，凡是收bits的地方都能用。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）。通道1的0x1E5在0、1、2、3秒的第4字节是A0、A1、A2、A7，第5字节都是41，
    第6字节是50、51、52、53；3.5秒那一帧只有4个字节。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第20小节的手算表X1至X9：取值与字节逐个断言，不从程序结果反推。
覆盖: 解码导出、转换里的改写、取值文件的signals、分析配置里的信号四个入口；与start_bit写法得到同一个位版式；写错时的报错与改法；
    配置规范接受这个写法。
"""

import csv
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator

import frame_edit_data as data
from convert_edit_case import BMS, ConvertEditCase, data_of, frame_lines, original

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.can_decode import decode_can_files
from chronaxis.planning.checks import PlanValidationError
from chronaxis.sources.bit_fields import BitField, BitFieldError

ROOT = Path(__file__).resolve().parents[2]
LOW, HIGH = {'byte': 4, 'bit': 0, 'bit_count': 4}, {'byte': 4, 'bit': 4, 'bit_count': 4}  # 第4字节的低4位（DBC信号Mode的位置）与高4位。


class BitsShorthandTests(ConvertEditCase):
    """byte加bit的写法在各个入口的结果。"""

    def field(self, bits: dict) -> dict:
        """0x1E5里一段位的定位。参数: bits (dict): bits的写法。返回: 改写的field。异常: 无。"""
        return {'channel': 1, 'frame_id': '0x1E5', 'bits': bits}

    def decode(self, **signals) -> tuple:
        """解码导出0x1E5里的几段位。参数: signals: 名字→bits的写法。返回: ({名字: [(秒数, 值), ...]}, 说明表的行)。异常: 运行错误。"""
        self.serial += 1
        path = self.root / f'decode_{self.serial}.json'
        items = [dict(name=name, channel=1, frame_id='0x1E5', bits=bits) for name, bits in signals.items()]
        path.write_text(json.dumps(dict(sources=[dict(paths='a.asc')], outputs=dict(decoded_csv=dict(name='d', signals=items)))), encoding='utf-8')
        result = decode_can_files(path, self.root / f'dec_{self.serial}')
        with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            listed = list(csv.reader(stream))
        values = {head.split('(')[0]: [(row[index - 1], row[index]) for row in rows[1:] if row[index]] for index, head in enumerate(rows[0]) if head != 'seconds'}
        return values, listed

    def test_x1_x2_x3_decode(self):
        """X1：第4字节的低4位4次取值0、1、2、7，短帧没有取值；X2：高4位4次都是10；X3：第6字节的最低位0、1、0、1。
        参数: 无。返回: None。异常: 断言失败。"""
        values, _ = self.decode(low=LOW, high=HIGH, last={'byte': 6, 'bit': 0})
        self.assertEqual(values, {'low': list(zip(BMS, '0127')), 'high': [(time, '10') for time in BMS[:4]], 'last': list(zip(BMS, '0101'))})

    def test_x4_x5_edit(self):
        """X4：高4位在1、2秒写5、3秒写15，低4位不变：A1→51、A2→52、A7→F7，0秒在表以外，短帧太短；X5：第6字节的第4位写0，50至53变成40至43。
        说明里写出是哪几位、单独一位时写出是哪一位。参数: 无。返回: None。异常: 断言失败。"""
        frame = lambda time, byte, text: ' '.join(text if index == byte else item for index, item in enumerate(original('1E5', time).split()))
        self.check([dict(field=self.field(HIGH), points=[[1, 5], [3, 15]])], '1E5',
                   {'1.000000': frame('1.000000', 4, '51'), '2.000000': frame('2.000000', 4, '52'), '3.000000': frame('3.000000', 4, 'F7')},
                   hit=5, changed=3, outside_table=1, too_short=1)
        self.check([dict(field=self.field({'byte': 6, 'bit': 4}), points=[[0, 0]], outside='hold')], '1E5',
                   {time: frame(time, 6, f'4{index}') for index, time in enumerate(BMS[:4])}, hit=5, changed=4, too_short=1)
        texts = [self.convert([dict(field=self.field(bits), value=1)]).details['edits'][0]['text'] for bits in (HIGH, {'byte': 6, 'bit': 4})]
        self.assertIn('edit 1: bits (byte 4 bits 4-7, unsigned, value = raw) in frames 0x1E5 on channel 1, set to 1', texts[0])
        self.assertIn('edit 1: bits (byte 6 bit 4, unsigned, value = raw) in frames 0x1E5 on channel 1, set to 1', texts[1])

    def test_x6_same_as_start_bit(self):
        """X6：byte 5、bit 2、bit_count 3与start_bit 42、bit_count 3、little_endian得到同一个位版式：解码的取值、说明表、改写的结果与说明都相同。
        每个字节的每一段位都这样对应；signed、factor、offset、only_if照常可用，byte_order写了不起作用。参数: 无。返回: None。异常: 断言失败。"""
        short, long = {'byte': 5, 'bit': 2, 'bit_count': 3}, {'start_bit': 42, 'bit_count': 3, 'byte_order': 'little_endian'}
        first, second = self.decode(part=short), self.decode(part=long)
        self.assertEqual(first, second)
        # 第5字节41是0100 0001，第2、3、4位都是0。
        self.assertEqual(first[0], {'part': [(time, '0') for time in BMS[:4]]})
        edits = [self.convert([dict(field=self.field(bits), points=[[0, 5], [2, 3]])]) for bits in (short, long)]
        self.assertEqual(edits[0].files[0].read_bytes(), edits[1].files[0].read_bytes())
        self.assertEqual(edits[0].details['edits'], edits[1].details['edits'])
        # 41里第2至4位写5（101）得55，写3（011）得4D。
        found = [data_of(line).split()[5] for line in frame_lines(edits[0].files[0]) if line.split()[1:3] == ['1', '1E5'] and line.split()[5] == '8']
        self.assertEqual(found, ['55', '55', '4D', '41'])
        extra = {'signed': True, 'factor': 0.5, 'offset': -1, 'only_if': {'1': 0x62}}
        for byte in (0, 7, 63):
            for bit in range(8):
                for count in range(1, 9 - bit):
                    expected = BitField.from_config(dict(extra, start_bit=byte * 8 + bit, bit_count=count, byte_order='little_endian'))
                    self.assertEqual(BitField.from_config(dict(extra, byte=byte, bit=bit, bit_count=count)), expected)
                    self.assertEqual(BitField.from_config(dict(extra, byte=byte, bit=bit, bit_count=count, byte_order='big_endian')), expected)
        self.assertEqual(BitField.from_config({'byte': 3, 'bit': 5}), BitField(29, 1, 'little_endian'))
        # 取满8位就是整个字节，与只写byte相同。
        self.assertEqual(BitField.from_config({'byte': 3, 'bit': 0, 'bit_count': 8}), BitField.from_config({'byte': 3}))

    def test_x7_analysis(self):
        """X7：分析配置里用bit简写定义的信号与DBC信号Mode写同一条规则“等于1”，检查配置通过，事件的起止相同；配置规范也接受这个写法。
        数据去掉3.5秒的短帧（分析里用DBC信号时，长度与DBC不符的帧按错误处理，与本写法无关），另加4秒一帧作会话的末尾。
        参数: 无。返回: None。异常: 断言失败。"""
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith('   3.500000')]
        lines.insert(lines.index('End TriggerBlock'), '   4.000000 1  700             Rx   d 8 00 00 00 00 00 00 00 00')
        (self.root / 'c.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        schema = Draft202012Validator(json.loads((ROOT / 'Docs' / 'Schema' / 'analysis.schema.json').read_text(encoding='utf-8')))
        found = []
        for field in (dict(channel=1, frame_id='0x1E5', signal='Mode'), self.field(LOW)):
            config = dict(config_version=4, dataset=dict(name='bits'), sources=[dict(paths=['c.asc'], dbc_by_channel={'1': 'accept.dbc'})],
                          signals=[dict(name='mode', field=field, valid_for='1.5s')],
                          rules=[dict(name='on', rule_type='condition_duration', condition='mode == 1', minimum_duration='0s', duration_comparison='>=')])
            schema.validate(config)
            self.serial += 1
            with AnalysisRunner().run(AnalysisPlan.from_dict(config, base_dir=self.root), work_dir=self.root / f'work_{self.serial}') as result:
                found.append([(event.start_ns, event.end_ns) for event in result.iter_events()])
        self.assertEqual(found[0], found[1])
        self.assertEqual([(end - start) / 1e9 for start, end in found[0]], [1.0])
        with self.assertRaises(Exception):
            schema.validate(dict(config, signals=[dict(name='mode', field=self.field({'byte': 4, 'bit': 8}), valid_for='1.5s')]))

    def test_x8_table_signals(self):
        """X8：取值文件的signals声明里用bit简写，与写start_bit的声明写出的文件、计数与说明都相同。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'edit.csv').write_text('seconds,"high(1,0x1E5,bits)"\n1,5\n3,15\n', encoding='utf-8')
        results = [self.convert([dict(table='edit.csv', signals=[dict(name='high', channel=1, frame_id='0x1E5', bits=bits)])])
                   for bits in (HIGH, {'start_bit': 36, 'bit_count': 4, 'byte_order': 'little_endian'})]
        self.assertEqual(results[0].files[0].read_bytes(), results[1].files[0].read_bytes())
        self.assertEqual(results[0].details['edits'], results[1].details['edits'])
        self.assertEqual(results[0].details['edits'][0]['frames']['changed'], 3)

    def test_x9_errors(self):
        """X9：bit不是0至7的整数、bit加bit_count超出这个字节、与byte_count或start_bit同写、没写bit却写bit_count，都报错，说明原因并给出改法；
        四个入口的报错都指到bits里出错的键。参数: 无。返回: None。异常: 断言失败。"""
        cases = (({'byte': 4, 'bit': 8}, 'bit', 'bit must be a whole number from 0 to 7', None),
                 ({'byte': 4, 'bit': -1}, 'bit', 'bit must be a whole number from 0 to 7', None),
                 ({'byte': 4, 'bit': 1.5}, 'bit', 'bit must be a whole number from 0 to 7', None),
                 ({'byte': 4, 'bit': True}, 'bit', 'bit must be a whole number from 0 to 7', None),
                 ({'byte': 4, 'bit': 6, 'bit_count': 3}, 'bit_count', '3 bits from bit 6 up reach past bit 7, the highest bit of byte 4', 'write start_bit with bit_count and byte_order'),
                 ({'byte': 4, 'bit': 0, 'bit_count': 9}, 'bit_count', 'bit_count must be a whole number from 1 to 8', None),
                 ({'byte': 4, 'bit': 0, 'bit_count': 0}, 'bit_count', 'bit_count must be a whole number from 1 to 8', None),
                 ({'byte': 4, 'bit': 0, 'byte_count': 1}, 'byte_count', 'with bit, write bit_count', 'delete byte_count, or delete bit to take whole bytes'),
                 ({'bit': 0, 'start_bit': 32, 'bit_count': 4}, 'bit', 'it goes with byte, not with start_bit', 'write byte and bit, for example {byte: 3, bit: 5}'),
                 ({'byte': 4, 'bit': 0, 'start_bit': 32}, 'start_bit', 'write the position one way only', None),
                 ({'bit': 0}, 'bit', 'bit is a position inside one byte, so it goes with byte', 'write byte and bit'),
                 ({'byte': 4, 'bit_count': 4}, 'bit_count', 'bit_count goes with start_bit or with bit; with byte alone, write byte_count', 'also write bit (the lowest of them, 0 to 7)'),
                 ({'byte': 64, 'bit': 0}, 'byte', 'byte must be a whole number from 0 to 63', None),
                 ({'byte': 4, 'bit': 0, 'byte_order': 'intel'}, 'byte_order', 'byte_order must be big_endian', None))
        for bits, key, message, hint in cases:
            with self.subTest(bits=bits):
                with self.assertRaises(BitFieldError) as caught:
                    BitField.from_config(bits)
                self.assertEqual(caught.exception.key, key)
                self.assertIn(message, str(caught.exception))
                if hint is not None:
                    self.assertIn(hint, caught.exception.hint)
                self.rejected(dict(field=self.field(bits), value=1), f'.field.bits.{key}', message, *([hint] if hint else []))
        bits, text = {'byte': 4, 'bit': 6, 'bit_count': 3}, 'reach past bit 7'
        with self.assertRaises(PlanValidationError) as caught:
            self.decode(part=bits)
        self.assertEqual(caught.exception.path, '$.outputs.decoded_csv.signals[0].bits.bit_count')
        (self.root / 'edit.csv').write_text('seconds,"high(1,0x1E5,bits)"\n1,5\n', encoding='utf-8')
        self.rejected(dict(table='edit.csv', signals=[dict(name='high', channel=1, frame_id='0x1E5', bits=bits)]), '.signals[0].bits.bit_count', text)
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='bits'), sources=[dict(paths=['a.asc'])], calculations=[dict(name='top', operation='sample_maximum', expr='x')],
                                        signals=[dict(name='x', field=self.field(bits), valid_for='1s')]), base_dir=self.root)
        self.assertIn('$.signals[0].field.bits.bit_count', str(caught.exception))
        self.assertIn(text, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
