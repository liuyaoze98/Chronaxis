"""CAN-TOOLS-04/B4：改写的值写成原始码（values: raw），十六进制与二进制文字，取值表文字本身像数时的两种读法。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）：0x1E5在0、1、2、3秒与3.5秒的短帧里，PackVoltage的码是4012至4015与4012，PackCurrent都是-125
    （第2、3字节83 FF）；0x2AE七帧从0.25秒起每0.5秒一帧。随机对照另用test_frame_edit_points里的合成DBC，往返另用随机造的ASC。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第42小节的手算表V1至V12逐字节断言；V13与edit_run_case里逐帧用分数计算的参考做法对照（位版式写成系数1、
    偏移0、范围就是位数放得下的码），往返与普通转换逐字节比较。
覆盖: 转换配置与分析配置，两条写出路径，取值表、取值文件、定值、波形、相加相乘、from，有符号与无符号、大端与小端、DBC信号与按位定位，
    说明与摘要，配置写错时的位置与改法，配置规范。
"""

import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import random
import unittest

from jsonschema import Draft202012Validator

import frame_edit_data as data
from analysis_edit_case import AnalysisEditCase
from convert_edit_case import BMS, MODE, PV, ConvertEditCase, data_of, frame_lines, original
from edit_points_reference import Layout
from edit_run_case import EditReferenceCase, take
from test_frame_edit_points import LAYOUTS, SECOND

from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.frame_edit import read_edits

ROOT = Path(__file__).resolve().parents[2]
CURRENT = {'frame_id': '0x1E5', 'signal': 'PackCurrent'}  # 第2、3字节，Intel有符号16位，系数0.1。
SPEED = {'frame_id': '0x2AE', 'signal': 'VehSpd'}  # 第0、1字节，Motorola无符号16位，系数0.01。
FLOAT = {'frame_id': '0x3E9', 'signal': 'F32'}  # 第0至3字节，Intel单精度浮点。
SCALED = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 5, 'factor': 0.5, 'offset': -40}}  # 配了系数、偏移的按位定位。


def at_byte(frame_id: str, first: int, values: dict) -> dict:
    """只改几个连着的字节的整帧预期。参数: frame_id (str): 例如'1E5'；first (int): 从第几个字节起；values (dict): {时间文字: 这几个字节}。
    返回: {时间文字: 整帧数据}。异常: 无。"""
    result = {}
    for time, text in values.items():
        cells = original(frame_id, time).split()
        cells[first:first + len(text.split())] = text.split()
        result[time] = ' '.join(cells)
    return result


class ConvertRawTests(ConvertEditCase):
    """手算的用例V1至V9、V11、V12，从转换配置到写出的文件。"""

    def narrow(self) -> None:
        """把accept.dbc里PackVoltage的范围改成0至401.35 V（码0至4013）。参数: 无。返回: None。异常: OSError。"""
        text = data.DBC_TEXT.replace('(0.1,0) [0|6553.5] "V"', '(0.1,0) [0|401.35] "V"')
        self.assertNotEqual(text, data.DBC_TEXT)
        (self.root / 'accept.dbc').write_text(text, encoding='ascii')

    def test_v1_points(self):
        """V1：点里的数与十六进制文字都是码；说明与摘要写明值是原始码。参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=PV, values='raw', points=[[0, 4000], [2, '0x1068']])
        record = self.check([edit], '1E5', at_byte('1E5', 0, dict(zip(BMS, ('A0 0F', 'A0 0F', '68 10')))), hit=5, changed=3, outside_table=2)
        self.assertEqual((record['written']['text'], record['max_rounding']['text']), ('code 4000 to code 4200', '0 code'))
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(self.config([edit])), '--output', str(self.root / 'cli')]), 0)
        for text in ('set from 2 points (0 s to 2 s, ', 'bytes 0-1, little_endian, unsigned, values are raw codes', 'values written code 4000 to code 4200, max rounding error 0 code'):
            self.assertIn(text, printed.getvalue())

    def test_v2_fixed(self):
        """V2：定值就是码，不查DBC范围；放不下、不是整数时报错；不写values: raw时照旧查范围。与raw写同一个码，结果与说明都相同。参数: 无。返回: None。异常: 断言失败。"""
        self.narrow()
        texts = []
        for edit in (dict(values='raw', value=65535), dict(values='raw', value='0xFFFF'), dict(raw=65535), dict(raw='0xFFFF', values='raw')):
            self.check([dict(field=PV, **edit)], '1E5', at_byte('1E5', 0, dict.fromkeys(BMS, 'FF FF')), hit=5, changed=5)
            texts.append(self.convert([dict(field=PV, **edit)]).details['edits'][0]['text'])
        self.assertEqual(len(set(texts)), 1)
        self.assertIn('set to code 65535 (0xFFFF) = 6553.5 V', texts[0])
        self.rejected(dict(field=PV, values='raw', value=65536), '.value', 'code 65536 does not fit in the 16 bits of PackVoltage')
        self.rejected(dict(field=PV, values='raw', value=4000.5), '.value', 'value must be a whole number', 'delete values: raw to write a physical value')
        self.rejected(dict(field=PV, value=6553.5), '.value', '6553.5 is outside the DBC range of PackVoltage, 0 to 401.35')
        self.check([dict(field=PV, values='raw', points=[[0, 60000]], outside='hold')], '1E5', at_byte('1E5', 0, dict.fromkeys(BMS, '60 EA')), hit=5, changed=5)

    def test_v3_signed(self):
        """V3：有符号的位置写带符号的码；十六进制按位的样子读，'0xFF38'是-200，定值raw也这样读；没加引号的0xFF38读进来是65336，报错里说明加引号。
        参数: 无。返回: None。异常: 断言失败。"""
        self.check([dict(field=CURRENT, values='raw', points=[[0, -200], [2, '0x0064']], outside='hold')], '1E5',
                   at_byte('1E5', 2, dict(zip(BMS, ('38 FF', '38 FF', '64 00', '64 00', '64 00')))), hit=5, changed=5)
        for edit in (dict(values='raw', points=[[0, '0xFF38']], outside='hold'), dict(raw='0xFF38'), dict(values='raw', value='0XFF38'), dict(raw='0b1111111100111000'), dict(raw=-200)):
            with self.subTest(edit=edit):
                self.check([dict(field=CURRENT, **edit)], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '38 FF')), hit=5, changed=5)
        self.rejected(dict(field=CURRENT, raw=0xFF38), '.raw', 'code 65336 does not fit in the 16 bits of PackCurrent (signed, codes -32768 to 32767)',
                      "put the code in quotes: '0xFF38' is code -200")
        # 取值表的点也一样（CAN-TOOLS-04/E3）：values: raw的有符号信号与没配系数的有符号位段，没加引号的0xFF38给出同样的提示；
        # 写物理值的位置（没写values: raw）不给这条提示，那里的65336是物理值。
        bits = dict(channel=1, frame_id='0x1E5', bits=dict(byte=2, byte_count=2, byte_order='little_endian', signed=True))
        for field, extra in ((CURRENT, dict(values='raw')), (bits, {})):
            with self.subTest(field=field):
                self.rejected(dict(field=field, points=[[0, 0xFF38]], **extra), '.points[0]', '65336 is outside the range',
                              "put the code in quotes: '0xFF38' is code -200")
        message = self.rejected(dict(field=CURRENT, points=[[0, 0xFF38]]), '.points[0]', '65336 is outside the DBC range of PackCurrent')
        self.assertNotIn('put the code in quotes', message)

    def test_v4_v9_lines_and_waves(self):
        """V4：码连直线；端点写成十六进制文字也能连；V9：方波的两个码。算出的码取最近的整数。参数: 无。返回: None。异常: 断言失败。"""
        lines = ('04 E2', '06 D6', '08 CA', '0A BE', '0C B2', '0E A6')
        for ends in ((1000, 4000), ('0x03E8', '0x0FA0')):
            self.check([dict(field=SPEED, values='raw', points=[[0, ends[0]], [3, ends[1]]], connect='linear')], '2AE', self.speeds(lines), hit=7, changed=6, outside_table=1)
        record = self.check([dict(field=SPEED, values='raw', points=[[0.25, 1000], [1.25, 1003]], connect='linear')], '2AE', self.speeds(('03 E8', '03 EA', '03 EB')),
                            hit=7, changed=3, outside_table=4)
        self.assertEqual(record['max_rounding']['text'], '0.5 code')  # 0.75秒是1001.5，恰好半格取偶数1002。
        wave = {'type': 'pulse', 'low': 1000, 'high': 3000, 'period': '1s'}
        self.check([dict(field=SPEED, values='raw', wave=wave)], '2AE', self.speeds(('0B B8', '03 E8') * 3 + ('0B B8',)), hit=7, changed=7)

    def round_trip(self, name: str, wanted: list, paths: list, **options) -> tuple:
        """按原始码导出，加values: raw写回。

        参数: name (str): 本次用的文件夹名；wanted (list): 导出的信号；paths (list): 输入文件；options: 并进改写的其余项。
        返回: (导出的表, 写回的ConvertResult)。异常: 断言失败；运行错误原样传出。"""
        dbc = {'1': str(self.root / 'accept.dbc')}
        table = decode_can_files(paths, self.root / f'{name}_decoded', name='t', dbc_by_channel=dbc, signals=wanted, values='raw').tables[0]
        plain = convert_can_files(paths, self.root / f'{name}_plain', name='o').files[0]
        edit = dict(table=str(table), values='raw', **options)
        back = convert_can_files(paths, self.root / f'{name}_back', name='o', dbc_by_channel=dbc, edits=[edit])
        self.assertEqual(back.files[0].read_bytes(), plain.read_bytes())
        self.assertEqual([item['frames']['changed'] for item in back.details['edits']], [0] * len(back.details['edits']))
        return table, back

    def test_v5_round_trip(self):
        """V5：解码导出values: raw的表写回时加values: raw，不改则逐字节相同、改了为0，有系数的按位定位列、浮点信号也是；把PackCurrent一列全改成100，只有它变。
        参数: 无。返回: None。异常: 断言失败。"""
        signals = [PV, CURRENT, MODE, {'frame_id': '0x1E5', 'signal': 'Temp'}, {'frame_id': '0x2AE', 'signal': 'Torque'}, FLOAT, dict(SCALED, name='scaled')]
        table, back = self.round_trip('v5', signals, [str(self.root / 'a.asc')], signals=[dict(SCALED, name='scaled')])
        self.assertEqual(len(back.details['edits']), 7)
        self.assertGreater(sum(item['frames']['unchanged'] for item in back.details['edits']), 25)
        with table.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        place = rows[0].index('PackCurrent(1,BMS_Status,accept.dbc,raw)')
        with (self.root / 'edited.csv').open('w', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows([rows[0]] + [[('100' if index == place and cell else cell) for index, cell in enumerate(row)] for row in rows[1:]])
        self.check([dict(table='edited.csv', values='raw', columns=['PackCurrent(1,BMS_Status,accept.dbc,raw)'])], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '64 00')), hit=5, changed=5)

    def test_v6_v7_texts_of_bits(self):
        """V6：没配系数的按位定位，数本来就是码，点与定值都能写十六进制、二进制文字，不必写values: raw；V7：取值文件的格子也能写。配了choices时先按文字找。
        参数: 无。返回: None。异常: 断言失败。"""
        field = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 0}}
        for more in ({}, {'values': 'raw'}, {'choices': [[0, 'Off'], [170, 'On']]}):
            with self.subTest(more=more):
                self.check([dict(field=field, points=[[0, '0x00'], [1, '0xAA'], [3, '0b00001111']], **more)], '1E5',
                           at_byte('1E5', 0, dict(zip(BMS, ('00', 'AA', 'AA', '0F')))), hit=5, changed=4, outside_table=1)
        self.check([dict(field=field, value='0xAA')], '1E5', at_byte('1E5', 0, dict.fromkeys(BMS, 'AA')), hit=5, changed=5)
        self.check([dict(field=field, points=[[0, 'On'], [2, '0B1']], choices=[[0, 'Off'], [170, 'On']], outside='hold')], '1E5',
                   at_byte('1E5', 0, dict(zip(BMS, ('AA', 'AA', '01', '01', '01')))), hit=5, changed=5)
        (self.root / 'temp.csv').write_text('seconds,"temp(1,0x1E5,bits)"\n0,0x44\n2,0b1\n', encoding='utf-8')
        entry = {'name': 'temp', 'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 5}}
        self.check([dict(table='temp.csv', signals=[entry], outside='hold')], '1E5', at_byte('1E5', 5, dict(zip(BMS, ('44', '44', '01', '01')))), hit=5, changed=4, too_short=1)
        # 格子的文字又在choices里：两种读法的码相同照写，不同报错。
        for code, right in ((0x44, True), (3, False)):
            edit = dict(table='temp.csv', signals=[dict(entry, choices=[[code, '0x44'], [1, 'One']])], outside='hold')
            if right:
                self.check([edit], '1E5', at_byte('1E5', 5, dict(zip(BMS, ('44', '44', '01', '01')))), hit=5, changed=4, too_short=1)
            else:
                self.rejected(edit, '.table', 'temp.csv, row 2, column temp(1,0x1E5,bits): "0x44" can be read two ways: as a code it is 68, as a text from choices it is code 3')
        # 写成十六进制的格已经说明是码，不再与choices里数值相等的文字“10”比。
        (self.root / 'ten.csv').write_text('seconds,"temp(1,0x1E5,bits)"\n0,0x0A\n', encoding='utf-8')
        self.check([dict(table='ten.csv', signals=[dict(entry, choices=[[1, '10']])], outside='hold')], '1E5', at_byte('1E5', 5, dict.fromkeys(BMS[:4], '0A')), hit=5, changed=4, too_short=1)
        self.rejected(dict(field=field, value='0x0A', choices=[[5, '0x0A']]), '.value', "'0x0A' can be read two ways: as a code it is 10, as a text from choices it is code 5")

    def test_v8_apply(self):
        """V8：码上加10；DBC范围改窄后结果相同，没有“原值超出范围”；加的数写成十六进制文字也按位的样子读；乘的是倍数，不能写成码；原码是无效码也照加。
        参数: 无。返回: None。异常: 断言失败。"""
        right = at_byte('1E5', 0, dict(zip(BMS, ('B6 0F', 'B7 0F', 'B8 0F', 'B9 0F', 'B6 0F'))))
        for change in (lambda: None, self.narrow):
            change()
            for value in (10, '0x0A'):
                record = self.check([dict(field=PV, values='raw', value=value, apply='add')], '1E5', right, hit=5, changed=5)
            self.assertEqual(record['written']['text'], 'code 4022 to code 4025')
        self.check([dict(field=CURRENT, values='raw', value='0xFFFF', apply='add')], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '82 FF')), hit=5, changed=5)
        self.check([dict(field=PV, values='raw', points=[[0, '0x02'], [1, 0.5]], apply='add', outside='hold')], '1E5',
                   at_byte('1E5', 0, dict(zip((BMS[0], BMS[1], BMS[3]), ('AE 0F', 'AE 0F', 'B0 0F')))), hit=5, changed=3, unchanged=2)  # 1秒起加半个码，取偶数。
        self.check([dict(field=PV, values='raw', value=0.5, apply='multiply')], '1E5', at_byte('1E5', 0, dict(zip(BMS, ('D6 07', 'D6 07', 'D7 07', 'D8 07', 'D6 07')))), hit=5, changed=5)
        self.rejected(dict(field=PV, values='raw', value='0x02', apply='multiply'), '.value', 'with apply: multiply the value is a factor', 'write the factor as a number')
        # Mode的码先写成无效码15，再减1：按码算没有“原值无效”。
        self.check([dict(field=MODE, raw=15), dict(field=MODE, values='raw', value=-1, apply='add')], '1E5',
                   at_byte('1E5', 4, dict(zip(BMS[:4], ('AE', 'AE', 'AE', 'AE')))), hit=5, changed=4, too_short=1)

    def tiny(self, table: str) -> dict:
        """只有一个8位信号Gear的DBC与两帧（第0字节都是0）的ASC。参数: table (str): 取值表，例如'5 "1.0"'。返回: convert_can_files用的参数。异常: OSError。"""
        self.serial += 1
        folder = self.root / f'tiny_{self.serial}'
        folder.mkdir()
        (folder / 'tiny.dbc').write_text(f'VERSION ""\n\nBU_: X\n\nBO_ 256 M: 8 X\n SG_ Gear : 0|8@1+ (1,0) [0|0] "" X\n\nVAL_ 256 Gear {table} ;\n')
        lines = ''.join(f'   {index}.000000 1  100             Rx   d 8 00 00 00 00 00 00 00 00\n' for index in range(2))
        (folder / 'tiny.asc').write_text('date Fri Jul 3 03:59:06.000 pm 2026\nbase hex  timestamps absolute\ninternal events logged\n'
                                         'Begin Triggerblock Fri Jul 3 03:59:06.000 pm 2026\n' + lines + 'End TriggerBlock\n')
        return dict(inputs=[str(folder / 'tiny.asc')], output=folder / 'out', name='o', dbc_by_channel={'1': str(folder / 'tiny.dbc')})

    def test_v11_two_readings(self):
        """V11：取值表里码5的文字是1.0，格子（或加了引号的点）写1：两种读法的码不同，报错并提示用values: raw导出、写回；码1的文字是1.0时两种读法相同，照写码1。
        配置里写成数的1只有一种读法（决定第61项），是码1；写了values: raw时格子的1也只是码。参数: 无。返回: None。异常: 断言失败。"""
        gear = {'frame_id': '0x100', 'signal': 'Gear'}
        written = lambda options, edit: [data_of(line).split()[0] for line in frame_lines(convert_can_files(**options, edits=[edit]).files[0])]
        for code, same in ((5, False), (1, True)):
            for cell in ('1', '1.0', '1.00'):
                (self.root / 'gear.csv').write_text(f'seconds,"Gear(1,M,tiny.dbc)"\n0,{cell}\n1,{cell}\n', encoding='utf-8')
                for edit, place in ((dict(table=str(self.root / 'gear.csv')), 'gear.csv, row 2, column Gear(1,M,tiny.dbc): '), (dict(field=gear, points=[[0, cell]], outside='hold'), '')):
                    if place == '' and cell == '1.0':
                        continue  # 加了引号、与取值表完全相同的文字只有一种读法。
                    with self.subTest(code=code, cell=cell, place=place):
                        options = self.tiny(f'{code} "1.0" 9 "Off"')
                        if same:
                            self.assertEqual(written(options, edit), ['01', '01'])
                            continue
                        with self.assertRaises(PlanValidationError) as caught:
                            written(options, edit)
                        for text in (place, 'can be read two ways: as a number it is code 1, as ', f'it is code {code}'):
                            self.assertIn(text, caught.exception.message)
                        self.assertIn('values: raw', caught.exception.hint)
                        self.assertFalse(options['output'].exists())
        options = self.tiny('5 "1.0"')
        self.assertEqual(written(options, dict(field=gear, points=[[0, 1], [1, '1.0']])), ['01', '05'])
        (self.root / 'gear.csv').write_text('seconds,"Gear(1,M,tiny.dbc)"\n0,1\n1,5\n', encoding='utf-8')
        self.assertEqual(written(dict(options, output=self.root / 'codes'), dict(table=str(self.root / 'gear.csv'), values='raw')), ['01', '05'])

    def test_v12_config_errors(self):
        """V12：写错的values、该写码时写了文字、该写物理值时写了码、位数不够、浮点信号写了码，都在检查配置时报错并给出改法。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'code.csv').write_text('seconds,"PackVoltage(1,BMS_Status,accept.dbc)"\n0,0x0FA0\n', encoding='utf-8')
        (self.root / 'text.csv').write_text('seconds,"Mode(1,BMS_Status,accept.dbc)"\n0,1\n1,Charging\n', encoding='utf-8')
        (self.root / 'long.csv').write_text('seconds,"PackVoltage(1,BMS_Status,accept.dbc)"\n0,0x10000\n', encoding='utf-8')
        cases = ((dict(field=PV, value=1, values='bogus'), '.values', ("'bogus' is not a kind of value; it must be physical or raw", 'write values: raw when the numbers')),
                 (dict(field=PV, value=1, values='choices'), '.values', ('choices is only for tables written by chronaxis can decode', 'texts from the value table can already be written')),
                 (dict(field=MODE, value='Charging', values='raw'), '.value', ("'Charging' is a text, but with values: raw every value is a raw code", 'write its code (1), or delete values: raw')),
                 (dict(field=MODE, points=[[0, 1], [1, 'Charging']], values='raw'), '.points[1]', ("'Charging' is a text, but with values: raw", 'write its code (1)')),
                 (dict(field=MODE, points=[[0, 'Nothing']], values='raw'), '.points[0]', ('write the code, or delete values: raw',)),
                 (dict(table='text.csv', values='raw'), '.table', ("text.csv, row 3, column Mode(1,BMS_Status,accept.dbc): 'Charging' is a text", 'write its code (1)')),
                 (dict(field=PV, points=[[0, 1], [1, '0x0FA0']]), '.points[1]', ("'0x0FA0' is a code, but the values of this edit are physical values of PackVoltage", 'write values: raw')),
                 (dict(field=PV, value='0x0FA0'), '.value', ("'0x0FA0' is a code, but the values of this edit are physical values of PackVoltage", 'write values: raw')),
                 (dict(field=SCALED, value='0x0A'), '.value', ("'0x0A' is a code, but the values of this edit are physical values of", 'write values: raw')),
                 (dict(table='code.csv'), '.table', ("code.csv, row 2, column PackVoltage(1,BMS_Status,accept.dbc): '0x0FA0' is a code", 'write values: raw')),
                 (dict(field=PV, points=[[0, '0x10000']], values='raw'), '.points[0]', ('0x10000 does not fit in the 16 bits of PackVoltage (codes 0x0 to 0xFFFF)',)),
                 (dict(field=PV, raw='0x10000'), '.raw', ('0x10000 does not fit in the 16 bits of PackVoltage',)),
                 (dict(table='long.csv', values='raw'), '.table', ('long.csv, row 2', '0x10000 does not fit in the 16 bits of PackVoltage')),
                 (dict(field=FLOAT, value='0x3FC00000', values='raw'), '.value', ('F32 is a float32 signal, whose raw value is the number itself', 'write the number')),
                 (dict(field=FLOAT, points=[[0, '0x3FC00000']]), '.points[0]', ('F32 is a float32 signal, whose raw value is the number itself',)),
                 (dict(field=PV, points=[[0, 65536]], values='raw'), '.points[0]', ('65536 is outside the range PackVoltage can hold, 0 to 65535',)))
        for edit, path, texts in cases:
            with self.subTest(edit=edit):
                self.rejected(edit, path, *texts)

    def test_floats_and_bytes_are_the_same(self):
        """IEEE浮点信号的原始码就是那个数，字节串不经过码：写不写values: raw，写出的文件相同。参数: 无。返回: None。异常: 断言失败。"""
        block = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 5, 'byte_count': 3}}
        for edit in (dict(field=FLOAT, value=2.5), dict(field=FLOAT, points=[[0, 1.25], [3, 2]], connect='linear'), dict(field=FLOAT, value=2, apply='multiply'),
                     dict(field=block, raw='AA BB CC'), dict(field=block, points=[[0, '11 22 33']], outside='hold')):
            with self.subTest(edit=edit):
                files = [self.convert([dict(edit, **more)]).files[0].read_bytes() for more in ({}, {'values': 'raw'}, {'values': 'physical'})]
                self.assertNotEqual(files[0], self.convert(None).files[0].read_bytes())
                self.assertEqual(files[1:], files[:1] * 2)

    def test_v13_random_round_trip(self):
        """V13（往返）：随机的数据，DBC里能改的信号全部与几个按位定位的列按原始码导出，加values: raw写回，逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(20261222)
        head = data.ASC_TEXT.splitlines()[:4]
        names = {'0x1E5': ('PackVoltage', 'PackCurrent', 'Mode', 'Temp', 'BMS_Counter', 'BMS_Checksum'), '0x2AE': ('VehSpd', 'Torque', 'VCU_Counter', 'VCU_Checksum'),
                 '0x3E8': ('ValueA', 'ValueB'), '0x3E9': ('F32',)}
        for number in range(6):
            lines = []
            for index in range(60):
                frame_id = source.choice(('1E5', '2AE', '3E8', '3E9', '700'))
                payload = bytearray(source.randbytes(8))
                if frame_id == '3E8':
                    payload[0] = source.randint(0, 2)  # 多路复用的页。
                if frame_id == '3E9':
                    payload[3] = source.choice((0x3F, 0x41, 0xC2))  # 最高字节取这几个，免得是NaN或无穷大。
                lines.append(f'   {index * 0.05:.6f} 1  {frame_id}             Rx   d 8 {payload.hex(" ").upper()}')
            path = self.root / f'random_{number}.asc'
            path.write_text('\n'.join([*head, *lines, 'End TriggerBlock']) + '\n', encoding='ascii')
            places = []
            for index in range(4):
                # 每个位置各占两个字节里的一段，免得重叠；大端的占满两个字节。
                first = source.randint(0, 7)
                bits = source.choice((dict(start_bit=16 * index + first, bit_count=source.randint(1, 16 - first), byte_order='little_endian'),
                                      dict(byte=2 * index, byte_count=2, byte_order='big_endian')))
                bits = dict(bits, signed=source.random() < 0.5)
                places.append(dict(name=f'b{index}', channel=1, frame_id='0x700', bits=dict(bits, **source.choice(({}, dict(factor=0.25, offset=-7), dict(factor=-2))))))
            signals = [dict(frame_id=frame_id, signal=name) for frame_id, own in names.items() for name in own] + places
            with self.subTest(number=number):
                _, back = self.round_trip(f'random_{number}', signals, [str(path)], signals=places)
                self.assertEqual(len(back.details['edits']), 17)


class AnalysisRawTests(AnalysisEditCase):
    """V10与from：分析配置里的values: raw，以及配置规范。"""

    def test_v10_when_and_from(self):
        """V10：只在活动里写码4000；from取到的数就是码，不换单位；signal指的位置同样能写。参数: 无。返回: None。异常: 断言失败。"""
        right = {f'{time}.000000': head + ' 83 FF ' + tail for time, head, tail in ((1, 'A0 0F', 'A1 41 51 8E'), (2, 'A0 0F', 'A2 41 52 8B'))}
        for edit in (dict(field=PV, value=4000), dict(signal='pack_voltage', value='0x0FA0'), dict(field=PV, points=[[0, 4000]], outside='hold')):
            self.assertEqual(self.changed([dict(edit, values='raw', when=dict(rule='mid'))], ('mid',)), right)
        changed = self.changed([{'field': PV, 'from': 'pack_voltage', 'values': 'raw'}])
        self.assertEqual({time: data[:5] for time, data in changed.items()}, dict(zip(BMS[:4], ('91 01', '91 01', '91 01', '92 01'))))  # 401.2至401.4取401，401.5恰好半格取偶数402。
        self.assertIn('set from signal pack_voltage (V, used as the code), bytes 0-1, little_endian, unsigned, values are raw codes', self.last_manifest['run']['frame_edits'][0]['text'])
        state = dict(name='state', field=dict(channel=1, frame_id='0x1E5', bits=dict(byte=4, bit=0, bit_count=4)), valid_for='1.5s', choices=[[0, 'Idle'], [1, 'Charging']])
        config = self.config([{'field': MODE, 'from': 'state', 'values': 'raw'}])
        config['signals'] = [*config['signals'], state]
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config, base_dir=self.root)
        self.assertIn('signal state gives texts (Idle, Charging), but with values: raw every value is a raw code', caught.exception.diagnostics[0].message)

    def test_schema(self):
        """配置规范收values的两种写法，其余不收。参数: 无。返回: None。异常: 断言失败。"""
        validator = Draft202012Validator(json.loads((ROOT / 'Docs' / 'Schema' / 'analysis.schema.json').read_text(encoding='utf-8')))
        for values, right in (('raw', True), ('physical', True), ('choices', False), ('bogus', False)):
            for edit in (dict(field=PV, points=[[0, '0x0FA0'], [1, 4000]]), dict(table='a.csv')):
                self.assertEqual(validator.is_valid(self.config([dict(edit, values=values)])), right, values)


class RawReferenceTests(EditReferenceCase):
    """V13：随机的改写与逐帧的参考做法对照。"""

    @staticmethod
    def written(source: random.Random, layout: Layout, edit: dict) -> dict:
        """把一条改写里能写成码的数随机换成十六进制、二进制文字。参数: source (random.Random): 随机数；layout (Layout): 值就是码的位版式；edit (dict): 改写。
        返回: 新的改写。异常: 无。"""
        def text(value: object) -> object:
            """一个值。参数: value (object): 数或None。返回: 原来的值，或按位的样子写的文字。异常: 无。"""
            if type(value) is not int or not layout.allowed[0] <= value <= layout.allowed[1] or source.random() < 0.5:
                return value
            pattern = value & (1 << layout.length) - 1
            return source.choice((f'0x{pattern:X}', f'0X{pattern:0{(layout.length + 3) // 4}x}', f'0b{pattern:b}'))
        if edit['apply'] == 'multiply':
            return edit
        if 'value' in edit:
            return dict(edit, value=text(edit['value']))
        return dict(edit, points=[[time, text(value)] for time, value in edit['points']]) if 'points' in edit else edit

    def test_v13_random_edits(self):
        """有符号与无符号、大端与小端的DBC信号，与同样位置的按位定位（有的另配系数、偏移），values: raw下的定值、取值表、波形、相加相乘，几条改写依次作用：
        整批、分批交错与逐帧三种写法都与参考做法逐帧相同，计数相同；没有原值无效与超出范围；越界时都报错。参数: 无。返回: None。异常: 断言失败。"""
        seen = dict(errors=0, bits=0, signal=0, texts=0, clamped=0)
        for frame_id, physical in LAYOUTS.items():
            if physical.floating:
                continue
            source = random.Random(20261241 + frame_id)
            ends = (-(1 << physical.length - 1), (1 << physical.length - 1) - 1) if physical.signed else (0, (1 << physical.length) - 1)
            layout = Layout(physical.start, physical.length, physical.intel, physical.signed, '1', '0', ends)
            bits = dict(start_bit=physical.start, bit_count=physical.length, byte_order='little_endian' if physical.intel else 'big_endian', signed=physical.signed)
            for number in range(40):
                chain = [self.random_edit(source, layout, apply) for apply in [source.choice(('set', 'set', 'add', 'multiply')) for _ in range(source.randint(1, 3))]]
                field = {'channel': 1, 'frame_id': frame_id, 'signal': 'S'} if number % 2 else {'channel': 1, 'frame_id': frame_id,
                                                                                                'bits': dict(bits, **source.choice(({}, dict(factor=0.5, offset=-3))))}
                frames = sorted((source.choice((source.randint(-4, 20) * SECOND // 4, source.randint(-SECOND, 5 * SECOND))), 1, self.random_payload(source, layout)) for _ in range(30))
                edits = [dict(self.written(source, layout, edit), field=field, values='raw') for edit, _ in chain]
                with self.subTest(frame_id=frame_id, number=number, edits=edits):
                    requests, expected = read_edits(edits, '$', self.dbcs), self.expected(layout, chain, frames)
                    if expected is None:
                        for run in (self.run_split, self.run_frames):
                            with self.assertRaisesRegex(ValueError, 'Correct the '):
                                run(requests, frame_id, frames)
                        seen['errors'] += 1
                        continue
                    wanted, counts, loose = expected
                    payloads, records = self.run_split(requests, frame_id, frames)
                    self.assertEqual([None if place in loose else item for place, item in enumerate(payloads)], [None if place in loose else item for place, item in enumerate(wanted)])
                    for record, count in zip(records, counts):
                        self.assertEqual((record.get('original_invalid', 0), record.get('original_out_of_range', 0)), (0, 0))
                        for key in () if loose else ('changed', 'unchanged', 'clamped', 'overridden'):
                            self.assertEqual(record.get(key, 0), count[key], key)
                        seen['clamped'] += count['clamped']
                    self.assertEqual(self.run_split(requests, frame_id, frames, source), (payloads, records))
                    self.assertEqual(self.run_frames(requests, frame_id, frames), (payloads, records))
                    seen['signal' if number % 2 else 'bits'] += 1
                    seen['texts'] += "'0x" in str(edits).lower() or "'0b" in str(edits).lower()
        for name, count in seen.items():
            self.assertGreater(count, 10, name)
        self.assertEqual(take(LAYOUTS[257], bytes.fromhex('00000F3800000000')), -200)  # 参考做法自己读有符号Motorola的码。


if __name__ == '__main__':
    unittest.main()
