"""CAN-TOOLS-04/B2：按位定位的状态用choices写文字——定值、取值表的点、取值文件的格子都能写。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）。通道1的0x1E5在0、1、2、3秒的第4字节是A0、A1、A2、A7，3.5秒那一帧只有4个字节；
    改写的位置都是第4字节的低4位，不查DBC。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第23小节的手算表Y1至Y6：字节与计数逐个断言，不从程序结果反推。
覆盖: 三种写法（value、points、取值文件的格子）的结果，数与文字混写，说明与摘要里的写法，各种写错时的位置、原因与改法，不写choices时不变。
"""

import io
from contextlib import redirect_stdout
import unittest

from convert_edit_case import BMS, MODE, ConvertEditCase, data_of, frame_lines, original

from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

STATE = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 4, 'bit': 0, 'bit_count': 4}}  # 第4字节的低4位，按位定位。
CHOICES = [[0, 'Idle'], [1, 'Charging'], [2, 'Discharging']]  # 各码的文字。
HEADER = 'mode_bits(1,0x1E5,bits)'  # 取值文件里这一列的表头。


def fourth(**bytes_at) -> dict:
    """只改第4字节的整帧预期。参数: bytes_at: 't'加秒数→第4字节，例如t1='A2'。返回: {时间文字: 整帧数据}，其余字节照原文件。异常: 无。"""
    result = {}
    for key, text in bytes_at.items():
        time = f'{int(key[1:])}.000000'
        cells = original('1E5', time).split()
        cells[4] = text
        result[time] = ' '.join(cells)
    return result


Y1 = fourth(t1='A2', t3='A0')  # Y1变了的帧：1秒A1→A2、3秒A7→A0；2秒原来就是A2。
Y1_COUNTS = dict(hit=5, changed=2, unchanged=1, outside_table=1, too_short=1)  # Y1的计数：0秒在表以外，3.5秒的帧太短。


class EditChoicesTests(ConvertEditCase):
    """choices在各处的结果与报错。"""

    def table(self, *rows) -> str:
        """写一份只有这一列的取值文件。参数: rows: (seconds, 格子的文字)。返回: 文件名。异常: OSError。"""
        (self.root / 'mode.csv').write_text(f'seconds,"{HEADER}"\n' + ''.join(f'{time},{cell}\n' for time, cell in rows), encoding='utf-8')
        return 'mode.csv'

    def declared(self, **extra) -> list:
        """取值文件的signals声明，只有这一个位置。参数: extra: 另写的键，例如choices。返回: signals的值。异常: 无。"""
        return [dict(STATE, name='mode_bits', **extra)]

    def test_y1_y4_points(self):
        """Y1：点写Discharging、Idle，1秒A1→A2，2秒已是A2，3秒A7→A0，高4位不变，说明里写文字与码；
        Y4：数2与文字Idle混写，字节、计数与写入值的说明都和Y1相同；只有写了数的才有取整误差（这里是0）。参数: 无。返回: None。异常: 断言失败。"""
        for points, rounding in (([[1, 'Discharging'], [3, 'Idle']], None), ([[1, 2], [3, 'Idle']], {'value': 0.0, 'code': 0.0, 'text': '0 (0 code)'})):
            with self.subTest(points=points):
                edit = dict(field=STATE, choices=CHOICES, points=points)
                record = self.check([edit], '1E5', Y1, **Y1_COUNTS)
                self.assertEqual((record['written']['text'], record['max_rounding']), ('Idle (code 0) to Discharging (code 2)', rounding))
                with redirect_stdout(io.StringIO()) as printed:
                    self.assertEqual(main(['can', 'convert', str(self.config([edit])), '--output', str(self.root / f'out_{self.serial}')]), 0)
                self.assertIn('values written Idle (code 0) to Discharging (code 2)', printed.getvalue())

    def fixed(self, **written) -> None:
        """核对一条写入码1的定值改写：0、2、3秒变成A1，1秒原来就是，其余帧不变，逐帧导出的结果相同。
        参数: written: value或raw。返回: None。异常: 断言失败。"""
        edits = [dict(field=STATE, choices=CHOICES, **written)]
        result = self.convert(edits)
        after = {line.split()[0]: data_of(line) for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}
        self.assertEqual(after, {**{time: original('1E5', time) for time in BMS}, **fourth(t0='A1', t2='A1', t3='A1')})
        record = result.details['edits'][0]['frames']
        self.assertEqual({key: record[key] for key in ('hit', 'changed', 'unchanged', 'too_short')}, dict(hit=5, changed=3, unchanged=1, too_short=1))
        payloads, records = self.by_frames(edits)
        self.assertEqual((payloads, records), ([data_of(line) for line in frame_lines(result.files[0])], [record]))

    def test_y2_value(self):
        """Y2：定值写Charging，0、2、3秒变成A1，1秒原来就是；说明与DBC取值表的信号写法相同。来源不配DBC也能用；raw照旧写码。
        参数: 无。返回: None。异常: 断言失败。"""
        for written in (dict(value='Charging'), dict(value=1), dict(raw=1)):
            with self.subTest(written=written):
                self.fixed(**written)
        result = self.convert([dict(field=STATE, choices=CHOICES, value='Charging')], dbc=False)
        self.assertEqual(result.details['edits'][0]['text'], 'edit 1: bits (byte 4 bits 0-3, unsigned, value = raw) in frames 0x1E5 on channel 1, '
                         'set to Charging = code 1 (0x1)')
        by_signal = self.convert([dict(field=MODE, value='Charging')])
        self.assertIn('set to Charging = code 1 (0x1)', by_signal.details['edits'][0]['text'])
        self.assertEqual(result.files[0].read_bytes(), by_signal.files[0].read_bytes())

    def test_y3_table(self):
        """Y3：取值文件的格子写文字，signals的声明里带choices，写出的文件、计数与Y1相同；这一列即使写connect: linear也按保持。
        格子里数与文字可以混写。参数: 无。返回: None。异常: 断言失败。"""
        points = self.convert([dict(field=STATE, choices=CHOICES, points=[[1, 'Discharging'], [3, 'Idle']])])
        for rows, options in ((((1, 'Discharging'), (3, 'Idle')), {}), (((1, 2), (3, 'Idle')), {}), (((1, 'Discharging'), (3, 'Idle')), dict(connect='linear'))):
            with self.subTest(rows=rows, options=options):
                edit = dict(table=self.table(*rows), signals=self.declared(choices=CHOICES), **options)
                record = self.check([edit], '1E5', Y1, **Y1_COUNTS)
                self.assertEqual(record['written']['text'], 'Idle (code 0) to Discharging (code 2)')
                self.assertEqual(self.convert([edit]).files[0].read_bytes(), points.files[0].read_bytes())

    def test_codes_are_raw(self):
        """choices里的码是原始码：位置写了factor、offset时文字仍换成这个码，数按换算（系数2、偏移1时值5是码2）；有符号的位置可以写负的码。
        参数: 无。返回: None。异常: 断言失败。"""
        scaled = dict(STATE, bits=dict(STATE['bits'], factor=2, offset=1))
        for first in ('Discharging', 5):
            self.check([dict(field=scaled, choices=CHOICES, points=[[1, first], [3, 'Idle']])], '1E5', Y1, **Y1_COUNTS)
        signed = dict(STATE, bits=dict(STATE['bits'], signed=True))
        # 4位补码的-6是1010（A），-8是1000。
        self.check([dict(field=signed, choices=[[-6, 'Reverse'], [-8, 'Lowest'], [7, 'Highest']], points=[[1, 'Reverse'], [3, 'Lowest']])], '1E5',
                   fourth(t1='AA', t2='AA', t3='A8'), hit=5, changed=3, outside_table=1, too_short=1)

    def test_y5_errors(self):
        """Y5：文字不在choices里（列出choices里的文字）、文字的点写linear、DBC信号写choices、choices本身写错、没写choices却写文字，
        三种写法都在检查配置时报错，指到出错的那一项并给出改法。参数: 无。返回: None。异常: 断言失败。"""
        listed = 'choices has Idle, Charging, Discharging'
        cases = ((dict(choices=CHOICES, points=[[1, 'Idle'], [3, 'Sleeping']]), '.points[1]',
                  ('Sleeping is not in the choices of the bits (byte 4 bits 0-3, unsigned', listed)),
                 (dict(choices=CHOICES, value='Sleeping'), '.value', ('Sleeping is not in the choices of the bits', listed)),
                 (dict(choices=CHOICES, points=[[1, 'Discharging'], [3, 'Idle']], connect='linear'), '.connect',
                  ('cannot be connected with straight lines', 'write connect: previous')),
                 (dict(choices=CHOICES, points=[[1, 'Discharging'], [3, 'Idle']], connect='smooth'), '.connect', ('cannot be connected with a smooth curve',)),
                 (dict(field=MODE, choices=CHOICES, value='Charging'), '.choices',
                  ('choices is only used with a position given by bits', 'delete choices, or write bits instead of signal in field')),
                 (dict(value='Charging'), '.value', ("'Charging' is a text, but this edit has no choices", 'add choices to this edit, for example choices: [[0, Idle], [1, Charging]], or write a number')),
                 (dict(points=[[1, 2], [2, 'Charging'], [3, 'Idle']]), '.points[1]', ("'Charging' is a text, but this edit has no choices", 'add choices to this edit')))
        for written, path, texts in cases:
            with self.subTest(written=written):
                self.rejected(dict(dict(field=STATE), **written), path, *texts)

    def test_y5_choices_written_wrong(self):
        """Y5里choices本身的错：码重复、文字重复、码放不下、码不是整数、文字为空或不是文字、某一项不是两个元素、不是非空列表；
        写在改写里与写在取值文件的signals里，报错都指到出错的那一项。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table((1, 1))
        cases = (([[0, 'Idle'], [1, 'Charging'], [1, 'On']], '[2]', ('code 1 is already used for Charging', 'write each code once')),
                 ([[0, 'Idle'], [1, 'Idle']], '[1]', ('the text Idle is already used for code 0', 'give each code its own text')),
                 ([[16, 'Idle']], '[0]', ('code 16 does not fit in the 4 bits of this position (unsigned, codes 0 to 15)', 'correct the code, or correct bits')),
                 ([[-1, 'Idle']], '[0]', ('code -1 does not fit in the 4 bits of this position',)),
                 ([[1.5, 'Idle']], '[0]', ('the code must be a whole number, and 1.5 is not', 'for example [1, Charging]')),
                 ([[True, 'Idle']], '[0]', ('the code must be a whole number, and True is not',)),
                 ([[0, 'Idle'], [1, '']], '[1]', ('code 1 needs a text that is not empty', 'for example [1, Charging]')),
                 ([[0, '  ']], '[0]', ('code 0 needs a text that is not empty',)),
                 ([[0, False]], '[0]', ('code 0 needs a text that is not empty', 'put a text such as true or 12 in quotes')),
                 ([[0, 'Idle', 'x']], '[0]', ('must be a pair [code, text]', 'for example [1, Charging]')),
                 ([[0, 'Idle'], 'Charging'], '[1]', ('must be a pair [code, text]',)),
                 ([], '', ('must be a list of pairs [code, text], for example choices: [[0, Idle], [1, Charging]]',)),
                 ({'0': 'Idle'}, '', ('must be a list of pairs [code, text]',)))
        for choices, path, texts in cases:
            with self.subTest(choices=choices):
                self.rejected(dict(field=STATE, choices=choices, value=1), '.choices' + path, *texts)
                self.rejected(dict(table=name, signals=self.declared(choices=choices)), '.signals[0].choices' + path, *texts)

    def test_y5_table_errors(self):
        """取值文件：格子的文字不在choices里（写出文件、行、列与choices里的文字）；声明没写choices却写了文字，提示写choices或写数；
        choices写在改写上而不是signals里，说明该写在哪里。解码导出的signals仍不收choices。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table((1, 'Idle'), (2, 'Sleeping'))
        self.rejected(dict(table=name, signals=self.declared(choices=CHOICES)), '.table',
                      f'mode.csv, row 3, column {HEADER}: "Sleeping" is not a number and not in the choices of its signals entry', 'choices has Charging, Discharging, Idle')
        self.rejected(dict(table=name, signals=self.declared()), '.table', f'mode.csv, row 2, column {HEADER}: "Idle" is not a number',
                      'write a number, or leave the cell empty', 'add choices to its signals entry, for example choices: [[0, Idle], [1, Charging]]')
        self.rejected(dict(table=name, choices=CHOICES, signals=self.declared()), '.choices', 'with table, choices belongs to the signals entry of its column', 'move it there')
        with self.assertRaises(PlanValidationError) as caught:
            decode_can_files([str(self.root / 'a.asc')], self.root / 'dec', name='d', signals=self.declared(choices=CHOICES))
        self.assertIn('choices', caught.exception.path)
        self.assertEqual(caught.exception.code, 'unknown_field')

    def test_y6_without_choices(self):
        """Y6：不写choices的按位定位改写不变（与B1的X4相同）：高4位在1、2秒写5，3秒写15。
        参数: 无。返回: None。异常: 断言失败。"""
        high = dict(STATE, bits={'byte': 4, 'bit': 4, 'bit_count': 4})
        self.check([dict(field=high, points=[[1, 5], [3, 15]])], '1E5', fourth(t1='51', t2='52', t3='F7'), hit=5, changed=3, outside_table=1, too_short=1)


if __name__ == '__main__':
    unittest.main()
