"""CAN-TOOLS-04/F1：解码导出按原始码写（values: raw）时表头带raw标记，写回时由表头就知道格子里是原始码。

2026-12-22 | [school] liuyaoze。
要解决的问题: 按原始码导出的表原来与按物理值导出的表头相同，写回时忘了写values: raw，码就被当成物理值，写出的值差几十倍而不报错。
数据: frame_edit_data的合成DBC与ASC（见convert_edit_case、analysis_edit_case）：0x1E5在0、1、2、3秒与3.5秒的短帧里，PackVoltage的码是4012至4015与4012，
    PackCurrent都是-125，第5字节是65（短帧没有）；0x3E9两帧的F32是1.5与-0.25。没有标记的表由带标记的表去掉标记得到，与0.6.0导出的相同。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第49小节的手算用例G1至G6、G8、G9；字节串列的G7在test_edit_bytes。
覆盖: 导出的表头与说明表，物理值与取值表文字的表头不变，写回（不写values、写raw、写physical），带标记与不带标记的列混用，两份文件一份带一份不带，
    columns写表头全文，分析配置，格子写错时的说明，随机往返。
"""

import csv
import io
from contextlib import redirect_stdout
from pathlib import Path
import random
import unittest

import frame_edit_data as data
from analysis_edit_case import AnalysisEditCase
from convert_edit_case import BMS, MODE, PV, ConvertEditCase, frame_lines, data_of
from test_edit_values_raw import CURRENT, FLOAT, SCALED, at_byte

from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.frame_edit_table import is_marked

HALF = dict(SCALED, name='half')  # 第5字节，系数0.5、偏移-40。
SIGNALS = [PV, CURRENT, FLOAT, HALF]
HEADERS = ['PackVoltage(1,BMS_Status,accept.dbc,raw)', 'PackCurrent(1,BMS_Status,accept.dbc,raw)', 'half(1,0x1E5,bits,raw)', 'F32(1,FloatMsg,accept.dbc,raw)']


def read_rows(path: Path) -> list:
    """读一个CSV文件。参数: path (Path): 文件。返回: 各行的格子。异常: OSError。"""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.reader(stream))


def write_rows(path: Path, rows: list) -> str:
    """写一个CSV文件。参数: path (Path): 文件；rows (list): 各行的格子。返回: 文件名。异常: OSError。"""
    with path.open('w', encoding='utf-8', newline='') as stream:
        csv.writer(stream).writerows(rows)
    return path.name


def replaced(rows: list, header: str, value: str) -> list:
    """把一列的格子全改成同一个值，空格子不动。参数: rows (list): 各行；header (str): 列的表头；value (str): 新的值。返回: 新的各行。异常: ValueError为没有这一列。"""
    place = rows[0].index(header)
    return [rows[0]] + [[value if index == place and cell else cell for index, cell in enumerate(row)] for row in rows[1:]]


class RawHeaderTests(ConvertEditCase):
    """手算的用例G1至G6与G9，从导出到写回。"""

    def decode(self, name: str, signals: list = SIGNALS, **options) -> 'DecodeResult':
        """导出a.asc（只给通道1配DBC）。参数: name (str): 结果文件夹；signals (list): 要导出的信号；options: 其余参数（values等）。返回: DecodeResult。异常: 运行错误。"""
        return decode_can_files([str(self.root / 'a.asc')], self.root / name, name='t', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, signals=signals, **options)

    def exported(self) -> list:
        """按原始码导出一份，存成raw.csv。参数: 无。返回: 各行的格子。异常: 运行错误。"""
        table = self.decode(f'raw_{self.serial}', values='raw').tables[0]
        (self.root / 'raw.csv').write_bytes(table.read_bytes())
        return read_rows(table)

    def same_as_plain(self, edit: dict) -> list:
        """核对一条改写写回以后与普通转换逐字节相同、各条“改了”都是0。参数: edit (dict): 改写。返回: 各条改写的记录。异常: 断言失败。"""
        result = self.convert([edit])
        self.assertEqual(result.files[0].read_bytes(), self.convert(None).files[0].read_bytes())
        self.assertEqual({item['frames']['changed'] for item in result.details['edits']}, {0})
        return result.details['edits']

    def test_g1_headers(self):
        """G1：按原始码导出，各取值列（含按位定位的列与浮点信号）表头末尾带raw，格子里的数是码；说明表的列名带同样的标记。
        参数: 无。返回: None。异常: 断言失败。"""
        result = self.decode('g1', values='raw', datetime=True)
        rows = read_rows(result.tables[0])
        self.assertEqual(rows[0], [cell for header in HEADERS for cell in ('seconds', 'time', header)])
        columns = [[row[index] for row in rows[1:] if row[index]] for index in range(2, 12, 3)]
        self.assertEqual(columns, [['4012', '4013', '4014', '4015', '4012'], ['-125'] * 5, ['65'] * 4, ['1.5', '-0.25']])
        self.assertEqual([row[0] for row in read_rows(result.signals)[1:]], HEADERS)

    def test_g2_other_values(self):
        """G2：values省略、写physical或choices时表头没有标记（两份文件与修改前逐字节相同另在开发时对照过）；三种写法只差表头与格子。参数: 无。返回: None。异常: 断言失败。"""
        plain = [header.replace(',raw)', ')') for header in HEADERS]
        for name, options in (('omitted', {}), ('physical', dict(values='physical')), ('choices', dict(values='choices'))):
            with self.subTest(name=name):
                result = self.decode(name, **options)
                self.assertEqual(read_rows(result.tables[0])[0][1::2], plain)
                self.assertEqual([row[0] for row in read_rows(result.signals)[1:]], plain)

    def test_g3_g5_write_back(self):
        """G3、G5：带标记的表原样写回，不写values或写values: raw都与普通转换逐字节相同，摘要写明值是原始码；写values: physical在检查配置时报错并给出改法。
        参数: 无。返回: None。异常: 断言失败。"""
        self.exported()
        edit = dict(table='raw.csv', signals=[HALF])
        texts = []
        for more in ({}, dict(values='raw')):
            records = self.same_as_plain(dict(edit, **more))
            self.assertEqual(len(records), 4)
            self.assertEqual(records[0]['frames']['written']['text'], 'code 4012 to code 4015')
            texts.append([item['text'] for item in records])
        self.assertEqual(texts[0], texts[1])
        self.assertTrue(all('values are raw codes' in text for text in texts[0]))
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(self.config([edit])), '--output', str(self.root / 'cli')]), 0)
        self.assertIn('values are raw codes', printed.getvalue())
        self.assertIn('code 4012 to code 4015', printed.getvalue())
        self.rejected(dict(edit, values='physical'), '.values', 'values is physical, but column PackVoltage(1,BMS_Status,accept.dbc,raw) was exported as raw codes: its header ends in raw',
                      'delete values; the header of each column says whether it holds raw codes')
        # 没有用到的列带标记不算：只取不带标记的列时可以写physical。
        rows = self.exported()
        rows[0][1] = 'PackVoltage(1,BMS_Status,accept.dbc)'
        write_rows(self.root / 'mixed.csv', replaced(rows, rows[0][1], '350'))
        self.check([dict(table='mixed.csv', values='physical', columns=[rows[0][1]])], '1E5', at_byte('1E5', 0, dict.fromkeys(BMS, 'AC 0D')), hit=5, changed=5)

    def test_g4_one_column(self):
        """G4：PackCurrent一列全改成100，不写values，五帧的第2、3字节都变成64 00；columns写表头全文，带标记的要带上标记，不带时列出表里有的。
        参数: 无。返回: None。异常: 断言失败。"""
        write_rows(self.root / 'edited.csv', replaced(self.exported(), HEADERS[1], '100'))
        self.check([dict(table='edited.csv', columns=[HEADERS[1]])], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '64 00')), hit=5, changed=5)
        result = self.convert([dict(table='edited.csv', signals=[HALF])])
        self.assertEqual([item['frames']['changed'] for item in result.details['edits']], [0, 5, 0, 0])
        self.rejected(dict(table='edited.csv', columns=['PackCurrent(1,BMS_Status,accept.dbc)']), '.columns[0]', 'PackCurrent(1,BMS_Status,accept.dbc) is not a value column of the table', HEADERS[1])

    def test_g6_without_marks(self):
        """G6：没有标记的原始码表（0.6.0导出的）写values: raw写回，与普通转换逐字节相同；不写values按物理值读，4012至4015 V写成码40120至40150。
        参数: 无。返回: None。异常: 断言失败。"""
        rows = self.exported()
        write_rows(self.root / 'old.csv', [[cell.replace(',raw)', ')') for cell in rows[0]], *rows[1:]])
        self.same_as_plain(dict(table='old.csv', signals=[HALF], values='raw'))
        expected = dict(zip(BMS, ('B8 9C', 'C2 9C', 'CC 9C', 'D6 9C', 'B8 9C')))
        self.check([dict(table='old.csv', columns=['PackVoltage(1,BMS_Status,accept.dbc)'])], '1E5', at_byte('1E5', 0, expected), hit=5, changed=5)

    def test_mixed_columns(self):
        """一张表里PackVoltage按物理值、PackCurrent按原始码：各按各的表头读，都不写values；两份文件一份带标记、一份不带也一样；
        加了values: raw时两列都是码。参数: 无。返回: None。异常: 断言失败。"""
        volts, amps = 'PackVoltage(1,BMS_Status,accept.dbc)', HEADERS[1]
        write_rows(self.root / 'mixed.csv', [['seconds', volts, 'seconds', amps], ['0', '350', '0', '100'], ['3.5', '350', '3.5', '100']])
        write_rows(self.root / 'one.csv', [['seconds', volts], ['0', '350'], ['3.5', '350']])
        write_rows(self.root / 'two.csv', [['seconds', amps], ['0', '100'], ['3.5', '100']])
        for table in ('mixed.csv', ['one.csv', 'two.csv']):
            with self.subTest(table=table):
                result = self.convert([dict(table=table)])
                self.assertEqual({data_of(line)[:11] for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}, {'AC 0D 64 00'})
                self.assertEqual(['values are raw codes' in item['text'] for item in result.details['edits']], [False, True])
        result = self.convert([dict(table='mixed.csv', values='raw')])
        self.assertEqual({data_of(line)[:11] for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}, {'5E 01 64 00'})  # 350＝0x015E。

    def test_cells_of_a_marked_column(self):
        """带标记的列里可以写十六进制的码；写文字、放不下的码时在检查配置时报错，改法不提这条改写里没有的values；signals里的名字对不上时写出两种表头。
        参数: 无。返回: None。异常: 断言失败。"""
        write_rows(self.root / 'hex.csv', [['seconds', HEADERS[1]], ['0', '0xFF38'], ['3.5', '-200']])
        self.check([dict(table='hex.csv')], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '38 FF')), hit=5, changed=5)
        mode = 'Mode(1,BMS_Status,accept.dbc,raw)'
        write_rows(self.root / 'text.csv', [['seconds', mode], ['0', '1'], ['1', 'Charging']])
        self.rejected(dict(table='text.csv'), '.table', f"text.csv, row 3, column {mode}: 'Charging' is a text, but the header of this column ends in raw, so every value in it is a raw code",
                      'write its code (1), or export the table again without values: raw to write texts and physical values')
        write_rows(self.root / 'wide.csv', [['seconds', mode], ['0', '16']])
        self.rejected(dict(table='wide.csv'), '.table', '16 is outside the range Mode can hold, 0 to 15')
        write_rows(self.root / 'half.csv', [['seconds', HEADERS[2]], ['0', '65']])
        self.rejected(dict(table='half.csv', signals=[HALF, dict(HALF, name='other', bits={'byte': 6})]), '.signals[1]',
                      'its header would be other(1,0x1E5,bits), with ,raw after bits when it holds raw codes')

    def test_header_reading(self):
        """认标记的写法：末尾的raw前后可以有空格（手写的表）；报文名、文件名里有raw不算标记。参数: 无。返回: None。异常: 断言失败。"""
        for header, marked in ((HEADERS[0], True), (HEADERS[2], True), ('PackVoltage(1,BMS_Status,accept.dbc, raw)', True), ('PackVoltage(1,BMS_Status,accept.dbc)', False),
                               ('raw(1,raw,raw)', False), ('raw(1,raw,raw.dbc)', False), ('x(1,M,a,raw.dbc)', False), ('raw', False), ('x(1,M,a (2).dbc,raw)', True)):
            with self.subTest(header=header):
                self.assertEqual(is_marked(header), marked)
        spaced = 'PackCurrent(1,BMS_Status,accept.dbc, raw)'
        write_rows(self.root / 'spaced.csv', [['seconds', spaced], ['0', '100'], ['3.5', '100']])
        self.check([dict(table='spaced.csv')], '1E5', at_byte('1E5', 2, dict.fromkeys(BMS, '64 00')), hit=5, changed=5)

    def test_g9_random_round_trip(self):
        """G9：随机的数据，DBC信号与随机的按位定位的列按原始码导出，原样写回、不写values，逐字节相同；两个文件一起导出、加日期时间列时也一样。
        参数: 无。返回: None。异常: 断言失败。"""
        source, head = random.Random(20261222), data.ASC_TEXT.splitlines()[:4]
        wanted = [dict(frame_id=frame_id, signal=name) for frame_id, names in (('0x1E5', ('PackVoltage', 'PackCurrent', 'Mode', 'Temp')), ('0x2AE', ('VehSpd', 'Torque')),
                                                                               ('0x3E8', ('ValueA', 'ValueB')), ('0x3E9', ('F32',))) for name in names]
        dbc = {'1': str(self.root / 'accept.dbc')}
        for number in range(6):
            paths = []
            for part in range(2):
                lines = []
                for index in range(40):
                    frame_id, payload = source.choice(('1E5', '2AE', '3E8', '3E9', '700')), bytearray(source.randbytes(8))
                    if frame_id == '3E8':
                        payload[0] = source.randint(0, 2)  # 多路复用的页。
                    if frame_id == '3E9':
                        payload[3] = source.choice((0x3F, 0x41, 0xC2))  # 最高字节取这几个，免得是NaN或无穷大。
                    lines.append(f'   {index * 0.05 + part * 10:.6f} 1  {frame_id}             Rx   d 8 {payload.hex(" ").upper()}')
                paths.append(self.root / f'random_{number}_{part}.asc')
                paths[-1].write_text('\n'.join([*head, *lines, 'End TriggerBlock']) + '\n', encoding='ascii')
            places = [dict(name=f'b{index}', channel=1, frame_id='0x700', bits=dict(start_bit=16 * index + source.randint(0, 3), bit_count=source.randint(1, 12), byte_order='little_endian',
                                                                                   signed=source.random() < 0.5, **source.choice(({}, dict(factor=0.25, offset=-7), dict(factor=-2)))))
                      for index in range(4)]
            inputs = [str(path) for path in paths]
            with self.subTest(number=number):
                table = decode_can_files(inputs, self.root / f'd_{number}', name='t', dbc_by_channel=dbc, signals=wanted + places, values='raw', datetime=number % 2 == 1).tables[0]
                self.assertTrue(all(is_marked(cell) for cell in read_rows(table)[0] if cell not in ('seconds', 'time')))
                plain = convert_can_files(inputs, self.root / f'p_{number}', name='o_{source}', format='asc')
                back = convert_can_files(inputs, self.root / f'b_{number}', name='o_{source}', format='asc', dbc_by_channel=dbc, edits=[dict(table=str(table), signals=places)])
                self.assertEqual([path.read_bytes() for path in back.files], [path.read_bytes() for path in plain.files])
                self.assertEqual({item['frames']['changed'] for item in back.details['edits']}, {0})


class AnalysisRawHeaderTests(AnalysisEditCase):
    """G8：分析配置里用带标记的表。"""

    def test_g8_analysis_config(self):
        """G8：PackVoltage一列改成3500，只在规则mid的活动里改：1秒、2秒两帧写AC 0D；写values: physical时检查配置报错。参数: 无。返回: None。异常: 断言失败。"""
        table = decode_can_files([str(self.root / 'c.asc')], self.root / 'g8', name='t', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, signals=[PV, MODE], values='raw').tables[0]
        write_rows(self.root / 'edited.csv', replaced(read_rows(table), HEADERS[0], '3500'))
        edit = dict(table='edited.csv', when=dict(rule='mid'))
        changed = self.changed([edit], ('mid',))
        self.assertEqual({time: payload[:5] for time, payload in changed.items()}, {'1.000000': 'AC 0D', '2.000000': 'AC 0D'})
        self.assertIn('values are raw codes', self.last_manifest['run']['frame_edits'][0]['text'])
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.config([dict(edit, values='physical')], ('mid',)), base_dir=self.root)
        self.assertIn('was exported as raw codes', caught.exception.diagnostics[0].message)


if __name__ == '__main__':
    unittest.main()
