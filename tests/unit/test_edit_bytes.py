"""CAN-TOOLS-04/B3：按字节写值——一段整字节（2至64个）按帧里的先后写成一串字节；解码导出把超过8个字节的位置写成字节串。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）；CAN FD的数据由本文件用python-can写出：ID 0x300、16个字节00 01 … 0F，在0、1、2秒各一帧。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第27小节的手算表Z1至Z6：字节与计数逐个断言，不从程序结果反推；随机对照用本文件里
    逐帧、逐点直接照规则写的参考做法。CAN FD的输出另用python-can读回核对。
覆盖: 定值（raw）、取值表（points）、取值文件（table）三种写法，ASC与BLF、经典帧与CAN FD帧，only_if、repeat、outside与空点，说明与摘要，
    各种写错时的位置、原因与改法，解码导出与原样写回，分析配置不收。
"""

import csv
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import random
import unittest

import can

from convert_edit_case import BMS, MODE, ConvertEditCase, data_of, frame_lines, original

from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.sources.bit_fields import BitFieldError, ByteField, looks_like_bytes

THREE = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 2, 'byte_count': 3}}  # 0x1E5的第2至4字节。
LONG = {'channel': 1, 'frame_id': '0x300', 'bits': {'byte': 4, 'byte_count': 12}}  # CAN FD报文0x300的第4至15字节。
NEW = 'A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB'  # Z4写入的12个字节。
FD_DATA = bytes(range(16))  # 0x300各帧原来的16个字节。
FD_START = 1783094346.0  # 0x300第一帧的时间（2026-07-03 15:59:06，东八区）。
Z1 = [[1, '11 22 33'], [3, 'AA BB CC']]  # Z1的两个点。


def replaced(time: str, first: int, text: str) -> str:
    """0x1E5里一帧换掉几个字节以后的整帧。参数: time (str): 时间文字；first (int): 从第几个字节起；text (str): 换成的字节。返回: 整帧数据。异常: 无。"""
    cells, new = original('1E5', time).split(), text.split()
    cells[first:first + len(new)] = new
    return ' '.join(cells)


class EditBytesTests(ConvertEditCase):
    """字节串在改写与解码导出里的结果与报错。"""

    def table(self, header: str, *rows, name: str = 'bytes.csv') -> str:
        """写一份只有一列的取值文件。参数: header (str): 数值列的表头；rows: (seconds, 格子的文字)；name (str): 文件名。返回: 文件名。异常: OSError。"""
        with (self.root / name).open('w', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows([('seconds', header), *rows])
        return name

    def fd_files(self) -> dict:
        """写出CAN FD的数据。参数: 无。返回: {'blf': 路径, 'asc': 路径}，内容相同（ASC由BLF转换得到）。异常: OSError或转换的错误。"""
        path = self.root / 'fd.blf'
        with can.BLFWriter(str(path)) as writer:
            for index in range(3):
                writer.on_message_received(can.Message(timestamp=FD_START + index, arbitration_id=0x300, data=FD_DATA, is_fd=True, bitrate_switch=True, channel=0,
                                                       is_extended_id=False))
        plain = self.fd_convert(path, None, 'asc')
        (self.root / 'fd.asc').write_bytes(plain.files[0].read_bytes())
        return {'blf': path, 'asc': self.root / 'fd.asc'}

    def fd_config(self, path: Path, outputs: dict) -> Path:
        """写一份只读一个CAN FD文件的配置。参数: path (Path): 来源文件；outputs (dict): 配置里的outputs。返回: 配置文件路径。异常: OSError。"""
        self.serial += 1
        config = self.root / f'fd_{self.serial}.json'
        source = dict(paths=str(path), **(dict(time=dict(time_type='absolute', unit='s', timezone='+08:00')) if path.suffix == '.blf' else {}))
        config.write_text(json.dumps(dict(sources=[source], outputs=outputs)), encoding='utf-8')
        return config

    def fd_convert(self, path: Path, edits: 'list | None', format: str) -> 'ConvertResult':
        """转换CAN FD的数据。参数: path (Path): 来源文件；edits (list | None): 改写；format (str): 写出的格式。返回: ConvertResult。异常: 运行错误。"""
        config = self.fd_config(path, dict(can_frames=dict({'name': 'out', 'format': format}, **({} if edits is None else {'edits': edits}))))
        return convert_can_files(config, self.root / f'out_{self.serial}')

    def fd_payloads(self, path: Path) -> list:
        """用python-can读出各帧的数据。参数: path (Path): BLF或ASC文件。返回: bytes列表。异常: 读取错误。"""
        with (can.BLFReader(str(path)) if path.suffix == '.blf' else can.ASCReader(str(path))) as reader:
            return [bytes(message.data) for message in reader]

    def test_z1_points(self):
        """Z1：0x1E5的第2至4字节，1、2秒写11 22 33、3秒写AA BB CC，其余字节不变；大小写都可以，写了byte_order也一样；
        说明写bytes 2-4，记录列出写入过的值，没有取整误差。参数: 无。返回: None。异常: 断言失败。"""
        expected = {'1.000000': replaced('1.000000', 2, '11 22 33'), '2.000000': replaced('2.000000', 2, '11 22 33'), '3.000000': replaced('3.000000', 2, 'AA BB CC')}
        self.assertEqual(expected['3.000000'], 'AF 0F AA BB CC 41 53 84')
        for points, bits in ((Z1, {}), ([[1, '11 22 33'], [3, 'aa bb Cc']], {}), (Z1, {'byte_order': 'little_endian'})):
            with self.subTest(points=points, bits=bits):
                edit = dict(field=dict(THREE, bits=dict(THREE['bits'], **bits)), points=points)
                record = self.check([edit], '1E5', expected, hit=5, changed=3, outside_table=1, too_short=1)
                self.assertEqual((record['written'], record['max_rounding']), ({'values': 2, 'text': '11 22 33, AA BB CC'}, None))
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(self.config([dict(field=THREE, points=Z1)])), '--output', str(self.root / f'out_{self.serial}')]), 0)
        self.assertIn('edit 1: bits (bytes 2-4) in frames 0x1E5 on channel 1, set from 2 points (1 s to 3 s, each value held until the next point, '
                      'frames outside the table unchanged)', printed.getvalue())
        self.assertIn('values written 11 22 33, AA BB CC\n', printed.getvalue())
        self.assertNotIn('rounding', printed.getvalue())

    def test_z2_raw(self):
        """Z2：第0、1字节写raw: '00 00'，五帧（含短帧）都变；逐帧导出的结果与计数相同；说明写set to 00 00。
        同一位置的两条改写后面的为准，写成数还是字节串不影响。参数: 无。返回: None。异常: 断言失败。"""
        edits = [dict(field=dict(THREE, bits={'byte': 0, 'byte_count': 2}), raw='00 00')]
        result = self.convert(edits)
        found = {line.split()[0]: data_of(line) for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}
        self.assertEqual(found, {time: '00 00' + original('1E5', time)[5:] for time in BMS})
        record = result.details['edits'][0]
        self.assertEqual({key: record['frames'][key] for key in ('hit', 'changed', 'unchanged', 'too_short')}, dict(hit=5, changed=5, unchanged=0, too_short=0))
        self.assertEqual(record['text'], 'edit 1: bits (bytes 0-1) in frames 0x1E5 on channel 1, set to 00 00')
        payloads, records = self.by_frames(edits)
        self.assertEqual((payloads, records), ([data_of(line) for line in frame_lines(result.files[0])], [record['frames']]))
        number = dict(field=dict(THREE, bits={'byte': 0, 'byte_count': 2, 'byte_order': 'big_endian'}), value=5)
        both = self.convert([number, edits[0]])
        self.assertEqual(both.files[0].read_bytes(), result.files[0].read_bytes())
        self.assertEqual(both.details['edits'][0]['frames']['overridden'], 5)

    def test_z3_number_and_bytes(self):
        """Z3：同一个位置写成数1122867（0x112233，big_endian）与写成字节串11 22 33，outside: hold时0至3秒的结果相同。
        参数: 无。返回: None。异常: 断言失败。"""
        expected = {time: replaced(time, 2, '11 22 33') for time in BMS[:4]}
        ordered = dict(THREE, bits=dict(THREE['bits'], byte_order='big_endian'))
        for field, value in ((ordered, 1122867), (ordered, '11 22 33'), (THREE, '11 22 33')):
            with self.subTest(field=field, value=value):
                self.check([dict(field=field, points=[[1, value]], outside='hold')], '1E5', expected, hit=5, changed=4, too_short=1)

    def test_z4_can_fd(self):
        """Z4：CAN FD报文的第4至15字节，只有1秒的一帧在表里；outside: hold时三帧都改。ASC、BLF的四种写法都用python-can读回核对。
        参数: 无。返回: None。异常: 断言失败。"""
        changed = FD_DATA[:4] + bytes.fromhex(NEW)
        files = self.fd_files()
        for start in ('blf', 'asc'):
            for format in ('blf', 'asc'):
                with self.subTest(start=start, format=format):
                    result = self.fd_convert(files[start], [dict(field=LONG, points=[[1, NEW]])], format)
                    self.assertEqual(self.fd_payloads(result.files[0]), [FD_DATA, changed, FD_DATA])
                    frames = result.details['edits'][0]['frames']
                    self.assertEqual([frames[key] for key in ('hit', 'changed', 'outside_table')], [3, 1, 2])
                    self.assertEqual(frames['written'], {'values': 1, 'text': NEW})
                    self.assertIn('bits (bytes 4-15) in frames 0x300 on channel 1', result.details['edits'][0]['text'])
        held = self.fd_convert(files['asc'], [dict(field=LONG, points=[[1, NEW]], outside='hold')], 'asc')
        self.assertEqual(self.fd_payloads(held.files[0]), [changed] * 3)
        fixed = self.fd_convert(files['blf'], [dict(field=dict(LONG, bits=dict(LONG['bits'], only_if={'3': 3})), raw=NEW.lower())], 'blf')
        self.assertEqual(self.fd_payloads(fixed.files[0]), [changed] * 3)
        self.assertIn('bits (bytes 4-15; only frames with byte 3 = 0x03) in frames 0x300 on channel 1, set to ' + NEW, fixed.details['edits'][0]['text'])

    def test_z5_decode_and_write_back(self):
        """Z5：解码导出0x300的第4至15字节，三格都是04至0F的字节串，说明表里系数、偏移等留空，values的三种写法相同；表不改写回时输出与普通转换相同、
        “改了”为0；1秒的一格换成Z4的12个字节，只有那一帧变。不超过8个字节的位置导出仍是数。参数: 无。返回: None。异常: 断言失败。"""
        signals = [dict(LONG, name='block'), dict(LONG, name='word', bits={'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian'}),
                   dict(LONG, name='all', bits={'byte': 0, 'byte_count': 16}), dict(LONG, name='absent', bits={'byte': 10, 'byte_count': 9})]
        text = '04 05 06 07 08 09 0A 0B 0C 0D 0E 0F'
        files = self.fd_files()
        for start, values in (('blf', 'physical'), ('asc', 'physical'), ('asc', 'raw'), ('asc', 'choices')):
            with self.subTest(start=start, values=values):
                config = self.fd_config(files[start], dict(decoded_csv=dict(name='d', signals=signals, values=values)))
                result = decode_can_files(config, self.root / f'dec_{self.serial}')
                with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
                    rows = list(csv.reader(stream))
                # 按原始码写时写成数的列表头带raw标记，字节串列不带（CAN-TOOLS-04/F1）。
                word = 'word(1,0x300,bits,raw)' if values == 'raw' else 'word(1,0x300,bits)'
                self.assertEqual(rows[0][1::2], ['block(1,0x300,bits)', word, 'all(1,0x300,bits)'])
                for header, value in (('block(1,0x300,bits)', text), (word, '1029'), ('all(1,0x300,bits)', '00 01 02 03 ' + text)):
                    place = rows[0].index(header)
                    self.assertEqual([row[place - 1:place + 1] for row in rows[1:]], [[f'{index}.000000', value] for index in range(3)])
                with result.signals.open(encoding='utf-8-sig', newline='') as stream:
                    listed = {row['signal']: row for row in csv.DictReader(stream)}
                self.assertEqual([listed['block'][key] for key in ('dbc', 'factor', 'offset', 'minimum', 'maximum', 'value_table', 'value_count')], ['bits', '', '', '', '', '', '3'])
                self.assertEqual((listed['word']['factor'], listed['absent']['value_count']), ('1', '0'))
        plain = self.fd_convert(files['asc'], None, 'asc')
        rows = [(f'{index}.000000', text) for index in range(3)]
        for changes, expected, count in (({}, [FD_DATA] * 3, 0), ({1: NEW}, [FD_DATA, FD_DATA[:4] + bytes.fromhex(NEW), FD_DATA], 1)):
            name = self.table('block(1,0x300,bits)', *[(time, changes.get(index, value)) for index, (time, value) in enumerate(rows)])
            back = self.fd_convert(files['asc'], [dict(table=name, signals=signals[:1])], 'asc')
            self.assertEqual(self.fd_payloads(back.files[0]), expected)
            self.assertEqual((back.details['edits'][0]['frames']['changed'], back.details['edits'][0]['frames']['unused_points']), (count, 0))
            self.assertEqual(back.files[0].read_bytes() == plain.files[0].read_bytes(), not changes)

    def test_g7_raw_export_written_back(self):
        """G7（CAN-TOOLS-04/F1）：12个字节的位置按原始码导出，表头不带raw标记，同表的2字节位置带标记；原样写回、不写values，与普通转换逐字节相同。
        参数: 无。返回: None。异常: 断言失败。"""
        signals = [dict(LONG, name='block'), dict(LONG, name='word', bits={'byte': 0, 'byte_count': 2, 'byte_order': 'big_endian'})]
        files = self.fd_files()
        table = decode_can_files(self.fd_config(files['asc'], dict(decoded_csv=dict(name='d', signals=signals, values='raw'))), self.root / 'g7').tables[0]
        with table.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(sorted(rows[0][1::2]), ['block(1,0x300,bits)', 'word(1,0x300,bits,raw)'])
        self.assertEqual({row[rows[0].index('block(1,0x300,bits)')] for row in rows[1:]}, {'04 05 06 07 08 09 0A 0B 0C 0D 0E 0F'})
        plain = self.fd_convert(files['asc'], None, 'asc')
        back = self.fd_convert(files['asc'], [dict(table=str(table), signals=signals)], 'asc')
        self.assertEqual(back.files[0].read_bytes(), plain.files[0].read_bytes())
        self.assertEqual([item['frames']['changed'] for item in back.details['edits']], [0, 0])

    def test_table_cells(self):
        """取值文件的格子写字节串：与Z1的points相同，不用写byte_order；空格子起不改；写了connect: linear时按保持并在说明里写明；
        同一个声明的格子写成数时按数读。参数: 无。返回: None。异常: 断言失败。"""
        entry = dict(THREE, name='three')
        expected = {'1.000000': replaced('1.000000', 2, '11 22 33'), '2.000000': replaced('2.000000', 2, '11 22 33'), '3.000000': replaced('3.000000', 2, 'AA BB CC')}
        rows = ((1, '11 22 33'), (3, 'aa bb cc'))
        for options in ({}, dict(connect='linear'), dict(overflow='clamp')):
            with self.subTest(options=options):
                record = self.check([dict(table=self.table('three(1,0x1E5,bits)', *rows), signals=[entry], **options)], '1E5', expected, hit=5, changed=3, outside_table=1, too_short=1)
                self.assertEqual(record['written']['text'], '11 22 33, AA BB CC')
        text = self.convert([dict(table='bytes.csv', signals=[entry], connect='smooth', overflow='clamp')]).details['edits'][0]['text']
        self.assertIn('each value held until the next point because the column has byte strings', text)
        self.assertNotIn('clamped', text)
        del expected['2.000000']
        self.check([dict(table=self.table('three(1,0x1E5,bits)', (1, '11 22 33'), (2, ''), (3, 'AA BB CC')), signals=[entry])], '1E5', expected,
                   hit=5, changed=2, outside_table=1, empty_point=1, too_short=1)
        ordered = dict(entry, bits=dict(entry['bits'], byte_order='big_endian'))
        self.check([dict(table=self.table('three(1,0x1E5,bits)', (1, 1122867)), signals=[ordered], outside='hold')], '1E5',
                   {time: replaced(time, 2, '11 22 33') for time in BMS[:4]}, hit=5, changed=4, too_short=1)
        # 只有时刻的模板、一行也没有的列：一帧也不改，不报错。
        for rows in (((1, ''),), ()):
            frames = self.convert([dict(table=self.table('three(1,0x1E5,bits)', *rows), signals=[entry])]).details['edits'][0]['frames']
            self.assertEqual((frames['hit'], frames['changed'], frames['written']), (5, 0, None))

    def test_against_reference(self):
        """随机的位置、点（含空点）、outside、repeat、only_if：转换的结果与本测试里照规则逐帧直接写的参考做法逐字节相同。
        参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(12)
        frames = {time: bytes.fromhex(original('1E5', time)) for time in BMS}
        for _ in range(40):
            count = source.randint(2, 8)
            first, moments = source.randint(0, 8 - count), sorted(source.sample((0, 0.5, 1, 1.5, 2, 3), source.randint(1, 4)))
            points = [[time, None if index and source.random() < 0.3 else bytes(source.randrange(256) for _ in range(count)).hex(' ')] for index, time in enumerate(moments)]
            edit = dict(field=dict(THREE, bits=dict({'byte': first, 'byte_count': count}, **({'only_if': {'4': source.choice((0xA1, 0xA2))}} if source.random() < 0.3 else {}))),
                        points=points, outside=source.choice(('keep', 'hold')))
            span = moments[-1] - moments[0]
            period = None
            if span and source.random() < 0.4:
                edit.update(repeat='forever', period=span + 0.5)
                period = span + 0.5
            expected = {}
            for time, data in frames.items():
                now, wanted = float(time), edit['field']['bits'].get('only_if')
                if len(data) < first + count or (wanted and (len(data) < 5 or data[4] != wanted['4'])):
                    continue
                if now < moments[0] or (period is None and now > moments[-1]):
                    if edit['outside'] == 'keep':
                        continue
                    value = next(item for _, item in points if item) if now < moments[0] else points[-1][1]
                else:
                    now = min(moments[0] + (now - moments[0]) % period, moments[-1]) if period else now
                    value = [item for moment, item in points if moment <= now][-1]
                if value is not None and data[first:first + count] != bytes.fromhex(value):
                    expected[time] = data[:first] + bytes.fromhex(value) + data[first + count:]
            with self.subTest(edit=edit):
                result = self.convert([edit])
                found = {line.split()[0]: bytes.fromhex(data_of(line)) for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}
                self.assertEqual({time: data for time, data in found.items() if data != frames[time]}, expected)

    def test_z6_errors(self):
        """Z6：字节数不符、不是十六进制、连直线、数与字节串混写、超过8个字节却写byte_order、factor、signed、choices或数、位置超出64个字节、写在value里、
        位置只有1个字节或按位写、DBC信号写字节串、与别的改写重叠，都在检查配置时报错，指到出错的那一项并给出改法。参数: 无。返回: None。异常: 断言失败。"""
        nine = {'byte': 0, 'byte_count': 9}
        cases = ((dict(points=[[1, '11 22 33'], [2, '11 22']]), '.points[1]', ("'11 22' has 2 bytes, but the position (bytes 2-4) has 3", 'write 3 bytes, or correct byte_count')),
                 (dict(raw='11 22 33 44'), '.raw', ("'11 22 33 44' has 4 bytes, but the position (bytes 2-4) has 3", 'write 3 bytes, or correct byte_count')),
                 (dict(raw='GG 11 22'), '.raw', ("'GG 11 22' is not a byte string; write two hexadecimal digits for each of the 3 bytes, with a space between bytes", "for example 'A0 A1 A2'")),
                 (dict(points=[[1, 'GG 11 22']]), '.points[0]', ("'GG 11 22' is not a byte string",)),
                 (dict(points=[[1, '0x11 0x22 0x33']]), '.points[0]', ("'0x11 0x22 0x33' is not a byte string",)),
                 (dict(points=Z1, connect='linear'), '.connect', ('byte strings cannot be connected with straight lines', 'write connect: previous')),
                 (dict(points=Z1, connect='smooth'), '.connect', ('byte strings cannot be connected with a smooth curve',)),
                 (dict(points=[[1, '11 22 33'], [3, 5]]), '.points[1]', ('5 is a number, but other values of this edit are byte strings', 'write all values of one edit the same way')),
                 (dict(points=[[1, '11 22 33'], [3, 'Idle']]), '.points[1]', ("'Idle' is not a byte string",)),
                 (dict(value='11 22 33'), '.value', ("'11 22 33' is a byte string; bytes are written with raw, not value", "write raw: '11 22 33'")),
                 (dict(points=Z1, choices=[[0, 'Idle']]), '.choices', ('the values of this edit are byte strings, which are written as they are', 'delete choices')),
                 (dict(points=Z1, bits=dict(THREE['bits'], factor=2)), '.field.bits.factor', ('a byte string is not a number, so factor has no meaning', 'delete factor')),
                 (dict(points=Z1, bits=dict(THREE['bits'], signed=True)), '.field.bits.signed', ('delete signed',)),
                 (dict(raw='11 22', bits={'byte': 2}), '.field.bits.byte_count', ('a byte string has at least 2 bytes, but this position has 1', 'write the value of one byte as a number')),
                 (dict(raw='11 22', bits={'start_bit': 16, 'bit_count': 16, 'byte_order': 'big_endian'}), '.field.bits.start_bit', ('a byte string covers whole bytes', 'write byte and byte_count')),
                 (dict(points=[[1, 5]], bits={'byte': 2, 'byte_count': 3}), '.field.bits.byte_order', ('a value of more than one byte needs byte_order',)),
                 (dict(raw='11 22 33', bits=dict(nine, byte_order='big_endian')), '.field.bits.byte_order', ('9 bytes are not a number (a number has at most 8), so byte_order has no meaning', 'delete byte_order')),
                 (dict(raw='11 22 33', bits=dict(nine, factor=0.1)), '.field.bits.factor', ('9 bytes are not a number', 'delete factor')),
                 (dict(raw=5, bits=nine), '.raw', ('5 is not a byte string; write two hexadecimal digits for each of the 9 bytes', "for example 'AA BB CC ...', 9 bytes in all")),
                 (dict(value=5, bits=nine), '.value', ('9 bytes are not a number, so there is no physical value', 'write the bytes with raw')),
                 (dict(points=[[1, 5]], bits=nine), '.points[0]', ('5 is a number, but 9 bytes are not a number', 'write each value as 9 bytes')),
                 (dict(raw='AA', bits=nine), '.raw', ("'AA' is not a byte string",)),
                 (dict(raw=1, bits=nine, choices=[[0, 'Idle']]), '.choices', ('9 bytes are not a number, so they have no code', 'delete choices')),
                 (dict(raw='11 22', bits={'byte': 60, 'byte_count': 12}), '.field.bits.byte', ('12 bytes from byte 60 on reach past byte 63', 'write a smaller byte or byte_count')),
                 (dict(raw='11 22', bits={'byte': 63, 'byte_count': 2}), '.field.bits.byte', ('2 bytes from byte 63 on reach past byte 63',)),
                 (dict(raw='11 22', bits={'byte': 0, 'byte_count': 65}), '.field.bits.byte_count', ('byte_count must be a whole number from 1 to 64',)),
                 (dict(field=MODE, raw='11 22'), '.raw', ("'11 22' is a byte string, which is only used with a position given by byte and byte_count", 'write raw as a whole number')))
        for written, path, texts in cases:
            with self.subTest(written=written):
                written = dict(written)
                field = dict(THREE, bits=written.pop('bits')) if 'bits' in written else THREE
                self.rejected(dict(dict(field=field), **written), path, *texts)
        edits = [dict(field={'frame_id': '0x1E5', 'signal': 'PackCurrent'}, value=1), dict(field=THREE, raw='11 22 33')]
        with self.assertRaises(PlanValidationError) as caught:
            self.convert(edits)
        self.assertIn('edit 2 (bits at bytes 2-4) and edit 1 (PackCurrent, bytes 2-3', caught.exception.message)

    def test_z6_table_errors(self):
        """Z6里的取值文件：一列里数与字节串混写（两种先后）、字节数不符、写错的字节串、没写byte_order却写成数、超过8个字节却写数或byte_order，
        都写出文件、行、列或指到声明里出错的键。参数: 无。返回: None。异常: 断言失败。"""
        header, entry = 'three(1,0x1E5,bits)', dict(THREE, name='three')
        ordered, nine = dict(entry, bits=dict(entry['bits'], byte_order='big_endian')), dict(entry, bits={'byte': 0, 'byte_count': 9})
        cases = ((((1, 5), (2, '11 22 33')), ordered, '.table', (f'row 3, column {header}: "11 22 33" is a byte string, but bytes.csv, row 2, column {header} holds "5"', 'write all values of a column the same way')),
                 (((1, '11 22 33'), (2, 5)), ordered, '.table', (f'row 3, column {header}: "5" is a number, but bytes.csv, row 2, column {header} holds the byte string "11 22 33"',)),
                 (((1, '11 22'),), entry, '.table', (f"row 2, column {header}: '11 22' has 2 bytes, but the position (bytes 2-4) has 3", 'write 3 bytes, or correct byte_count')),
                 (((1, '11 22 33'), (2, 'GG 22 33')), entry, '.table', ("row 3", "'GG 22 33' is not a byte string")),
                 (((1, 5),), entry, '.signals[0].bits.byte_order', ('a value of more than one byte needs byte_order',)),
                 (((1, 'abc'),), ordered, '.table', ('"abc" is not a number', 'to write bytes, write two hexadecimal digits per byte with spaces between, for example AA BB CC')),
                 (((1, 5),), nine, '.table', ("row 2", "'5' is not a byte string; write two hexadecimal digits for each of the 9 bytes")),
                 (((1, 5),), dict(nine, bits=dict(nine['bits'], byte_order='big_endian')), '.signals[0].bits.byte_order', ('9 bytes are not a number', 'delete byte_order')),
                 (((1, 5),), dict(nine, choices=[[0, 'Idle']]), '.signals[0].choices', ('9 bytes are not a number, so they have no code',)))
        for rows, signal, path, texts in cases:
            with self.subTest(rows=rows, signal=signal):
                self.rejected(dict(table=self.table(header, *rows), signals=[signal]), path, *texts)

    def test_z6_analysis_and_decode(self):
        """分析配置的信号写byte_count: 9报错，说明值必须是数、哪里能用更长的；解码导出超过8个字节时不能写factor，byte_count最多64。
        参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='bytes'), sources=[dict(paths=['a.asc'])], calculations=[dict(name='top', operation='sample_maximum', expr='x')],
                                        signals=[dict(name='x', field=dict(THREE, bits={'byte': 0, 'byte_count': 9}), valid_for='1s')]), base_dir=self.root)
        self.assertEqual(caught.exception.path, '$.signals[0].field.bits.byte_count')
        self.assertIn('9 bytes are not a number; here the value must be a number, which has at most 8 bytes', str(caught.exception))
        self.assertIn('longer byte strings can only be edited (outputs.can_frames.edits) or exported (chronaxis can decode)', str(caught.exception))
        for bits, key, text in (({'byte': 0, 'byte_count': 9, 'factor': 0.1}, 'factor', '9 bytes are not a number'),
                                ({'byte': 0, 'byte_count': 65}, 'byte_count', 'from 1 to 64'), ({'byte': 0, 'byte_count': 3}, 'byte_order', 'needs byte_order')):
            with self.subTest(bits=bits), self.assertRaises(PlanValidationError) as caught:
                decode_can_files(self.fd_config(self.root / 'a.asc', dict(decoded_csv=dict(name='d', signals=[dict(THREE, name='x', bits=bits)]))), self.root / 'dec')
            self.assertEqual(caught.exception.path, f'$.outputs.decoded_csv.signals[0].bits.{key}')
            self.assertIn(text, str(caught.exception))

    def test_byte_field(self):
        """一段字节自身的性质：占用的字节、至少要的帧长、only_if、说明；什么样的文字算想写字节串。参数: 无。返回: None。异常: 断言失败。"""
        field = ByteField.from_config({'byte': 4, 'byte_count': 60, 'only_if': {'1': 0x62}})
        self.assertEqual((field.needed_bytes, field.occupied()[0], field.occupied()[-1], len(field.occupied())), (64, (4, 0, 7), (63, 0, 7), 60))
        self.assertEqual(field.layout_text(), 'bytes 4-63; only frames with byte 1 = 0x62')
        self.assertTrue(field.matches(bytes([0, 0x62])) and not field.matches(bytes([0])) and not field.matches(bytes([0, 0x63])))
        self.assertEqual(ByteField.from_config({'byte': 0, 'byte_count': 64}).needed_bytes, 64)
        for raw, key in (('byte 1', ''), ({'byte': 0, 'byte_count': 2, 'bytes': 1}, 'bytes'), ({'byte_count': 2}, 'byte'), ({'byte': 0, 'byte_count': 2, 'byte_order': 'intel'}, 'byte_order')):
            with self.subTest(raw=raw), self.assertRaises(BitFieldError) as caught:
                ByteField.from_config(raw)
            self.assertEqual(caught.exception.key, key)
        for text, meant in (('AA BB', True), ('gg 1 2', True), ('11,22,33', True), (' 0x11 0x22 ', True), ('Idle', False), ('0x0FA0', False), ('-125', False), ('AABB', False),
                            ('Very fast', False), (5, False), (None, False)):
            with self.subTest(text=text):
                self.assertEqual(looks_like_bytes(text), meant)


if __name__ == '__main__':
    unittest.main()
