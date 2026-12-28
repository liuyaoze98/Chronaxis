"""CAN-TOOLS-04/A4：转换配置里用取值文件改写报文（outputs.can_frames.edits的table）的整条转换与配置检查。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case），取值文件由测试写出，或由chronaxis can decode导出再改几格。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第15小节的手算表T1至T10，字节沿用A1的用例：逐字节断言，不从程序结果反推（T11的随机对照在
    test_frame_edit_points）。每个结果另与“把同样的点写成points”的转换、与逐帧导出核对。
另覆盖: 格子既像数又是取值表文字、取值表文字带首尾空格（第25小节，决定第61、62项），几个文件的表头不同时取并集，只有时刻的模板与空列，内存额度，摘要与记录的写法，一次改很多列时屏幕只列前20条，十进制文字的精确换算。
"""

import csv
from decimal import Decimal
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import random
import unittest

from convert_edit_case import PV, V1, V1_BYTES, ConvertEditCase, data_of, frame_lines, original

from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.frame_edit_table import _decimals

VOLT, SPEED, STATE = 'PackVoltage(1,BMS_Status,accept.dbc)', 'VehSpd(1,VCU1,accept.dbc)', 'Mode(1,BMS_Status,accept.dbc)'  # 数值列的表头。
COOLANT = 'coolant_temp(1,0x7E8,bits)'  # 按位定位的列的表头。
BITS = {'name': 'coolant_temp', 'channel': 1, 'frame_id': '0x7E8',
        'bits': {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}}  # coolant_temp的位置，写法与解码导出的signals相同。
SPEED_HEADS = ('03 E8', '05 DC', '07 D0', '09 C4', '0B B8', '0D AC', '0F A0')  # V10：车速10至40 km/h连直线时7帧的第0、1字节。
RAMPS = ((VOLT, ((1, 350), (3, 420))), (SPEED, ((0.25, 10), (3.25, 40))))  # T3的两列。
SIGNALS = [{'frame_id': '0x1E5', 'signal': name} for name in ('PackVoltage', 'PackCurrent', 'Mode', 'Temp', 'BMS_Counter', 'BMS_Checksum')] \
    + [{'frame_id': '0x2AE', 'signal': name} for name in ('VehSpd', 'Torque', 'VCU_Counter', 'VCU_Checksum')] \
    + [{'frame_id': '0x3E8', 'signal': 'ValueA'}, {'frame_id': '0x3E8', 'signal': 'ValueB'}, {'frame_id': '0x3E9', 'signal': 'F32'}, BITS]  # T1导出的14个信号。


class ConvertEditTableTests(ConvertEditCase):
    """取值文件里取用的每一列各成一条改写。"""

    def table(self, *columns, name: str = 'edit.csv', start: 'str | None' = None) -> str:
        """写一份取值文件。

        参数: columns: 各列(表头, ((seconds, 值), ...))，值为None写成空格子，两项都写成给出的文字；name (str): 文件名；
            start (str | None): 起点的日期时分，例如'2026-07-03 15:59'，给出时每组加time列，秒数为6加seconds。
        返回: 文件名。异常: OSError。
        """
        height = max(len(rows) for _, rows in columns)
        with (self.root / name).open('w', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow([cell for header, _ in columns for cell in (('seconds', header) if start is None else ('seconds', 'time', header))])
            for index in range(height):
                row = []
                for _, rows in columns:
                    seconds, value = rows[index] if index < len(rows) else ('', '')
                    stamp = [] if start is None else [f'{start}:{6 + float(seconds):09.6f}' if seconds != '' else '']
                    row += [seconds, *stamp, '' if value is None else value]
                writer.writerow(row)
        return name

    def changed(self, result: 'ConvertResult', paths: object = 'a.asc') -> dict:
        """与不改写的同一次转换相比，哪些帧变了。参数: result (ConvertResult): 改写后的转换；paths (object): 来源。
        返回: {(报文ID, 时间文字): 改后的数据字节}。异常: 断言失败（行数不同，或行里除数据字节外有变化）。"""
        plain = self.convert(None, paths=paths, frames=dict(split=False))
        before, after = frame_lines(plain.files[0]), frame_lines(result.files[0])
        self.assertEqual(len(before), len(after))
        for old, new in zip(before, after):
            self.assertEqual(new, old.replace(data_of(old), data_of(new)))
        return {(new.split()[2], new.split()[0]): data_of(new) for old, new in zip(before, after) if old != new}

    def edit(self, edits: list, expected: dict, *, paths: object = 'a.asc') -> list:
        """按取值文件转换一次，核对变了的帧，再与逐帧导出对照。

        参数: edits (list): 改写；expected (dict): 见changed的返回；paths (object): 来源（逐帧导出只对照单个文件的情形）。
        返回: 转换记录里各条改写的说明与计数。异常: 断言失败。
        """
        result = self.convert(edits, paths=paths, frames=dict(split=False))
        self.assertEqual(self.changed(result, paths), expected)
        if paths == 'a.asc':
            payloads, records = self.by_frames(edits)
            self.assertEqual(payloads, [data_of(line) for line in frame_lines(result.files[0])])
            self.assertEqual(records, [item['frames'] for item in result.details['edits']])
        return result.details['edits']

    def bytes_of(self, voltage: dict, speeds: tuple = ()) -> dict:
        """由第0、1字节写出预期。参数: voltage (dict): 0x1E5的{时间文字: 第0、1字节}；speeds (tuple): 0x2AE从0.25秒起各帧的第0、1字节。
        返回: {(报文ID, 时间文字): 整帧数据}。异常: 无。"""
        return {**{('1E5', time): item for time, item in self.voltages(voltage).items()}, **{('2AE', time): item for time, item in self.speeds(speeds).items()}}

    def decode(self, **decoded) -> Path:
        """用chronaxis can decode导出SIGNALS里的信号。参数: decoded: paths、ranges与decoded_csv里的其余项。返回: 数值表的路径。异常: 运行错误。"""
        source = dict(paths=decoded.pop('paths', 'a.asc'), dbc_by_channel={'1': 'accept.dbc'})
        extra = {key: decoded.pop(key) for key in ('ranges',) if key in decoded}
        self.serial += 1
        path = self.root / f'decode_{self.serial}.json'
        path.write_text(json.dumps(dict(sources=[source], outputs=dict(decoded_csv=dict(name='all', signals=SIGNALS, **decoded)), **extra)), encoding='utf-8')
        return decode_can_files(path, self.root / f'dec_{self.serial}').tables[0]

    def rewrite(self, path: Path, name: str, changes: dict, drop: str = '') -> str:
        """把导出的表另存一份，改几格，也可以去掉一种列。参数: path (Path): 导出的表；name (str): 新文件名；changes (dict): {(表头, 数据行序号从0起): 新值}；
        drop (str): 去掉这种表头的列，例如'time'。返回: 新文件名。异常: OSError。"""
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        for (header, index), value in changes.items():
            rows[index + 1][rows[0].index(header)] = value
        keep = [index for index, cell in enumerate(rows[0]) if cell != drop]
        with (self.root / name).open('w', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows([[row[index] for index in keep] for row in rows])
        return name

    def test_t1_t2_decoded_table(self):
        """T1：解码导出的14列不改直接写回，写出的文件与不改写时逐字节相同，每一列“改了”都是0、点都用上了（两个分卷、带time列也成立）；
        T2：把PackVoltage在1、2、3秒的值改成350、385、420，只有这三帧变，与V1相同。参数: 无。返回: None。异常: 断言失败。"""
        for paths, options in (('a.asc', {}), ('a.asc', dict(datetime=True)), (self.two_volumes(), {}), (self.two_volumes(), dict(datetime=True))):
            with self.subTest(paths=paths, options=options):
                name = self.rewrite(self.decode(paths=paths, **options), 'back.csv', {})
                result = self.convert([dict(table=name, signals=[BITS])], paths=paths, frames=dict(split=False))
                plain = self.convert(None, paths=paths, frames=dict(split=False))
                self.assertEqual(result.files[0].read_bytes(), plain.files[0].read_bytes())
                self.assertEqual(len(result.details['edits']), 14)
                for item in result.details['edits']:
                    frames = item['frames']
                    self.assertEqual((frames['changed'], frames['unchanged'], frames['unused_points']), (0, frames['points'], 0), item['text'])
        name = self.rewrite(self.decode(), 'edit.csv', {(VOLT, 1): '350', (VOLT, 2): '385', (VOLT, 3): '420'})
        self.edit([dict(table=name, signals=[BITS])], self.bytes_of(V1_BYTES))

    def test_t3_t7_two_columns_and_choice(self):
        """T3：两列各自连直线，与V1、V10合起来相同，各是一条改写；T7：columns只写车速那一列，电压不动；与把同样的点写成points的两条改写，
        写出的文件与计数都相同。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table(*RAMPS)
        records = self.edit([dict(table=name, connect='linear')], self.bytes_of(V1_BYTES, SPEED_HEADS))
        self.assertEqual([item['edit'] for item in records], [1, 2])
        self.assertIn('set from 2 points of table column PackVoltage(1,BMS_Status,accept.dbc) (1 s to 3 s, straight lines between points', records[0]['text'])
        points = self.convert([dict(field=PV, points=V1, connect='linear'), dict(field={'frame_id': '0x2AE', 'signal': 'VehSpd'}, points=[[0.25, 10], [3.25, 40]],
                                                                               connect='linear')], frames=dict(split=False))
        self.assertEqual([item['frames'] for item in points.details['edits']], [item['frames'] for item in records])
        records = self.edit([dict(table=name, connect='linear', columns=[SPEED])], self.bytes_of({}, SPEED_HEADS))
        self.assertEqual(len(records), 1)

    def test_t4_t6_empty_cells_and_bits(self):
        """T4：1秒的取值为空，这一刻起不改，与V6相同；T6：按位定位的列由signals说明位置，与V12相同，省略channel时取唯一配了DBC的通道。
        参数: 无。返回: None。异常: 断言失败。"""
        name = self.table((VOLT, ((0, 350), (1, None), (2, 420))))
        frames = self.edit([dict(table=name)], self.bytes_of({'0.000000': 'AC 0D', '2.000000': '68 10'}))[0]['frames']
        self.assertEqual([frames[key] for key in ('hit', 'changed', 'empty_point', 'outside_table')], [5, 2, 1, 2])
        name = self.table((COOLANT, ((0.6, 50), (2.6, 60))))
        expected = {('7E8', '0.600000'): '00 00 00 00 03 84 00 00', ('7E8', '2.600000'): '00 00 00 00 03 E8 00 00'}
        for signals in (BITS, {key: value for key, value in BITS.items() if key != 'channel'}):
            self.edit([dict(table=name, signals=[signals], connect='linear')], expected)

    def test_t5_time_columns(self):
        """T5：每组加time列（15:59:06加seconds），结果与T3相同；有一行的time晚了1秒时报错。解码导出时只截第二卷并写time列，把第二卷第1秒那一帧
        （15:59:17）改成420，整份两卷写回，改到的是第二卷那一帧；同一张表去掉time列时，秒数从第一卷的日期算起，改到的是第一卷第1秒那一帧。
        参数: 无。返回: None。异常: 断言失败。"""
        name = self.table(*RAMPS, start='2026-07-03 15:59')
        self.edit([dict(table=name, connect='linear')], self.bytes_of(V1_BYTES, SPEED_HEADS))
        text = (self.root / name).read_text(encoding='utf-8')
        self.assertIn('2026-07-03 15:59:09.000000', text)
        (self.root / 'late.csv').write_text(text.replace('15:59:09.000000', '15:59:10.000000'), encoding='utf-8')
        self.rejected(dict(table='late.csv', connect='linear'), '.table', f'late.csv, row 3, column {VOLT}: the time 2026-07-03 15:59:10.000000 minus 3 s is '
                      '2026-07-03 15:59:07, but the rows before give 2026-07-03 15:59:06', 'spreadsheet programs often rewrite this column')
        paths = self.two_volumes()
        table = self.decode(paths=paths, datetime=True, ranges=[{'start': 'b.asc@0'}])
        self.assertIn('2026-07-03 15:59:17.000000', table.read_text(encoding='utf-8-sig').splitlines()[2])
        frame = '68 10' + original('1E5', '1.000000')[5:]
        for drop, time in (('', '11.000000'), ('time', '1.000000')):
            with self.subTest(drop=drop):
                name = self.rewrite(table, 'cut.csv', {(VOLT, 1): '420'}, drop)
                self.edit([dict(table=name, signals=[BITS])], {('1E5', time): frame}, paths=paths)

    def test_t8_texts_are_held(self):
        """T8：Mode的列里是取值表文字，写了linear也按保持，与V9相同，说明里写明；同一条改写里的PackVoltage仍连直线，与V1相同。
        数字与文字可以在同一列里混写。参数: 无。返回: None。异常: 断言失败。"""
        expected = self.voltages(V1_BYTES)
        expected = {('1E5', time): item for time, item in expected.items()}
        for time, byte in (('1.000000', 'A2'), ('3.000000', 'A0')):
            expected['1E5', time] = expected['1E5', time][:12] + byte + expected['1E5', time][14:]
        for last in ('Idle', '0'):
            name = self.table((STATE, ((1, 'Discharging'), (3, last))), (VOLT, ((1, 350), (3, 420))))
            records = self.edit([dict(table=name, connect='linear')], expected)
            self.assertIn('(1 s to 3 s, each value held until the next point because the column has texts, frames outside', records[0]['text'])
            self.assertIn('straight lines between points', records[1]['text'])
            self.assertEqual([records[0]['frames'][key] for key in ('changed', 'unchanged', 'outside_table', 'too_short')], [2, 1, 1, 1])

    def test_t9_several_files(self):
        """T9：PackVoltage的两行分在两个文件里，按写的先后接起来，两行之间照样连直线，与V1相同；另一个文件里的别的列也取用（表头取并集）。
        文件写反时报时刻倒退，指出是第二个文件的第几行。参数: 无。返回: None。异常: 断言失败。"""
        first = self.table((VOLT, ((1, 350),)), name='p1.csv')
        second = self.table((SPEED, RAMPS[1][1]), (VOLT, ((3, 420),)), name='p2.csv')
        result = self.convert([dict(table=[first, second], connect='linear')])
        self.assertEqual(self.changed(result), self.bytes_of(V1_BYTES, SPEED_HEADS))
        self.assertEqual(result.details['edit_tables'], [{'where': '$.outputs.can_frames.edits[0].table', 'files': [{'name': 'p1.csv', 'rows': 1}, {'name': 'p2.csv', 'rows': 2}],
                                                          'columns': 2, 'edits': [1, 2]}])
        self.rejected(dict(table=[second, first]), '.table', f'p1.csv, row 2, column {VOLT}: the time 1 s is earlier than the row before it (3 s)')
        self.table((VOLT, ((3, 420),)), name='p3.csv', start='2026-07-03 15:59')
        self.rejected(dict(table=[first, 'p3.csv']), '.table', 'some of the files have time columns and others do not')
        self.rejected(dict(table=[first, first]), '.table[1]', 'p1.csv is listed twice')

    def test_t10_header_errors(self):
        """T10里与文件、表头有关的：文件不存在；不是UTF-8；数值列前面没有seconds；认不出的表头；DBC里没有的报文、信号；DBC文件名不符；通道没配DBC；
        按位定位的列没有声明、声明不符、声明了但表里没有；多路选择信号；同一表头两次；columns里的表头不在表里；与field等同写。
        参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'gbk.csv').write_bytes(f'seconds,"{STATE}"\n0,充电\n'.encode('gbk'))
        (self.root / 'none.csv').write_text('', encoding='utf-8')
        plain = lambda *cells: (self.root / 'x.csv').write_text(','.join(f'"{cell}"' for cell in cells) + '\n' + ','.join('1' for _ in cells) + '\n', encoding='utf-8')
        cases = ((None, dict(table='missing.csv'), '.table', ('missing.csv does not exist',)),
                 (None, dict(table='gbk.csv'), '.table', ('gbk.csv is not UTF-8 text', 'CSV UTF-8')),
                 (None, dict(table='none.csv'), '.table', ('none.csv has no header row',)),
                 (None, dict(table=[]), '.table', ('must be the path of a table file, or a list of paths',)),
                 ((VOLT,), {}, '.table', (f'x.csv: column 1 ({VOLT}) has no seconds column right before it', 'list the ones to use in columns')),
                 (('seconds', VOLT, SPEED), {}, '.table', (f'x.csv: column 3 ({SPEED}) has no seconds column right before it',)),
                 (('seconds', VOLT, 'seconds'), {}, '.table', ('x.csv: column 3 (seconds) has no value column after it',)),
                 (('seconds', 'My voltage'), {}, '.table', ('x.csv: column 2 (My voltage) is not a header such as', 'to skip this column, list the ones to use in columns')),
                 (('seconds', 'Volt(1,BMS_Status,accept.dbc)'), {}, '.table', ('message BMS_Status in accept.dbc has no signal Volt', 'its signals are PackVoltage')),
                 (('seconds', 'PackVoltage(1,BMS,accept.dbc)'), {}, '.table', ('accept.dbc has no message BMS', 'its messages are BMS_Status')),
                 (('seconds', 'PackVoltage(1,BMS_Status,other.dbc)'), {}, '.table', ('was made with other.dbc, but channel 1 uses accept.dbc',)),
                 (('seconds', 'PackVoltage(2,BMS_Status,accept.dbc)'), {}, '.table', ('is on channel 2, which has no DBC in $.sources[0].dbc_by_channel',)),
                 (('seconds', COOLANT), {}, '.table', ('is a bits column, but signals has no entry named coolant_temp', 'add signals:')),
                 (('seconds', 'coolant_temp(1,0x7E9,bits)'), dict(signals=[BITS]), '.table', ('says channel 1 and frame ID 0x7E9',)),
                 (('seconds', VOLT), dict(signals=[BITS]), '.signals[0]', (f'no used column of the table belongs to coolant_temp; its header would be {COOLANT}',)),
                 (('seconds', VOLT), dict(signals=[PV]), '.signals[0]', ('DBC signals are found by their column header',)),
                 (('seconds', 'Page(1,MuxMsg,accept.dbc)'), {}, '.table', ('is the multiplexer of MuxMsg', 'list the ones to use in columns')),
                 (('seconds', VOLT, 'seconds', VOLT), {}, '.table', (f'x.csv: columns 2 and 4 have the same header {VOLT}',)),
                 (('seconds', VOLT), dict(columns=[SPEED]), '.columns[0]', (f'{SPEED} is not a value column of the table', f'its value columns are {VOLT}')),
                 (('seconds', VOLT), dict(columns=[]), '.columns', ('must be a list of value column headers',)),
                 (('seconds', VOLT), dict(field=PV), '.field', ('write table without field',)),
                 (('seconds', VOLT), dict(points=V1), '.points', ('write table without points',)),
                 (('seconds', VOLT), dict(connect='cubic'), '.connect', ('must be previous, linear or smooth',)),
                 (('seconds', VOLT), dict(values='bogus'), '.values', ('must be physical or raw',)),
                 (('seconds', VOLT, 'seconds', 'time', SPEED), {}, '.table', ('some value columns have a time column and others do not',)))
        for cells, options, path, texts in cases:
            with self.subTest(cells=cells, options=options):
                if cells is not None:
                    plain(*cells)
                self.rejected(dict(dict(table='x.csv'), **options), path, *texts)
        for key in ('columns', 'signals'):
            self.rejected(dict(field=PV, value=400, **{key: [VOLT]}), '.' + key, f'{key} is only used with table')
        # 写了columns时，不取用的列不解析：认不出的表头、没有seconds的列、多路选择信号都不碍事。DBC文件名不分大小写。
        plain('note', 'seconds', 'Page(1,MuxMsg,accept.dbc)', 'seconds', 'PackVoltage(1,BMS_Status,ACCEPT.DBC)')
        result = self.convert([dict(table='x.csv', columns=['PackVoltage(1,BMS_Status,ACCEPT.DBC)'], outside='hold')])
        self.assertEqual(result.details['edits'][0]['frames']['changed'], 5)

    def test_t10_cell_errors(self):
        """T10里与各行有关的：seconds倒退、第三行同一时刻、不是数、不是整数纳秒；数值列写abc、文字不在取值表里、越界、太大；一列结束以后又有内容；
        seconds空而取值不空；一行比表头长；time写法不对；origin: range而表里有time列；一列只有一个时刻却写了repeat。
        参数: 无。返回: None。异常: 断言失败。"""
        rows = lambda *cells: tuple(cells)
        cases = ((rows((2, 1), (1, 2)), {}, (f'edit.csv, row 3, column {VOLT}: the time 1 s is earlier than the row before it (2 s)',)),
                 (rows((1, 1), (1, 2), (1, 3)), {}, ('row 4', 'this is the third row with the time 1 s; one time can have at most two rows')),
                 (rows((1, 1), ('soon', 2)), {}, ('row 3', 'the seconds "soon" are not a number')),
                 (rows(('0.0000000001', 1),), {}, ('row 2', 'the seconds must be a whole number of nanoseconds, and 0.0000000001 is not')),
                 (rows((1e12, 1),), {}, ('row 2', 'are too large')),
                 (rows((1, 1), (2, 'abc')), {}, (f'edit.csv, row 3, column {VOLT}: "abc" is not a number', 'write a number, or leave the cell empty')),
                 (rows((1, 1), (2, '1,000')), {}, ('row 3', '"1,000" is not a number')),
                 (rows((1, '1e9999'),), {}, ('row 2', '"1e9999" is too large or too small')),
                 (rows((1, 350), (2, 7000)), {}, ('row 3', '7000 is outside the DBC range of PackVoltage, 0 to 6553.5', 'overflow: clamp')),
                 (rows((1, 1), ('', None), (3, 3)), {}, ('row 4', 'there is content here, but the column ended in row 3, where both cells are empty')),
                 (rows((1, 1), ('', 5)), {}, ('row 3', 'the seconds are empty')))
        for cells, options, texts in cases:
            with self.subTest(cells=cells):
                self.rejected(dict(table=self.table((VOLT, cells)), **options), '.table', *texts)
        self.rejected(dict(table=self.table((STATE, ((1, 'Idle'), (2, 'Sleeping'))))), '.table', f'row 3, column {STATE}: "Sleeping" is not a number and not in the value table',
                      'the value table has Charging, Discharging, Idle, Invalid')
        (self.root / 'long.csv').write_text(f'seconds,"{VOLT}"\n1,2\n2,3,4\n', encoding='utf-8')
        self.rejected(dict(table='long.csv'), '.table', 'long.csv, row 3 has more cells than the header row')
        name = self.table((VOLT, ((1, 350),)), start='2026-07-03 15:59')
        self.rejected(dict(table=name, origin='range', ranges=[{'start': 'a.asc@1'}]), '.table', 'the table has time columns (dates and times), but origin: range')
        for stamp in ('2026/7/3 15:59', '2026-07-03 15:59', '15:59:07'):
            (self.root / 'stamp.csv').write_text(f'seconds,time,"{VOLT}"\n1,{stamp},350\n', encoding='utf-8')
            self.rejected(dict(table='stamp.csv'), '.table', f'cannot read the time "{stamp}"; it must look like 2026-07-03 15:59:06.000000')
        (self.root / 'stamp.csv').write_text(f'seconds,time,"{VOLT}"\n1,2026-02-30 15:59:07,350\n', encoding='utf-8')
        self.rejected(dict(table='stamp.csv'), '.table', 'the date "2026-02-30 15:59:07" does not exist')
        name = self.table((VOLT, ((1, 350),)))
        self.rejected(dict(table=name, repeat='forever'), '.repeat', f'column {VOLT}: all points have the same time')
        self.rejected(dict(table=name, origin='range'), '.origin', 'but this edit has no ranges')

    def test_options_apply_to_every_column(self):
        """outside、repeat、period、origin、ranges对取用的全部列生效，结果与逐列写points相同（省略period时，一遍的时长按各列自己的首末两点算）；
        相对路径从配置文件所在的目录算起；也可以经Python参数给出。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table((VOLT, ((0, 350), (1, 420))), (SPEED, ((0.25, 0), (0.75, 20))))
        shared = (dict(connect='linear', repeat='forever'), dict(connect='smooth', outside='hold', repeat=2, period='1500ms'),
                  dict(connect='linear', origin='range', ranges=[{'start': 'a.asc@1', 'end': 'a.asc@2.5'}, {'start': 'a.asc@3'}]))
        for options in shared:
            with self.subTest(options=options):
                table = self.convert([dict(table=name, **options)])
                points = self.convert([dict(field=PV, points=[[0, 350], [1, 420]], **options),
                                       dict(field={'frame_id': '0x2AE', 'signal': 'VehSpd'}, points=[[0.25, 0], [0.75, 20]], **options)])
                self.assertEqual(table.files[0].read_bytes(), points.files[0].read_bytes())
                self.assertEqual([item['frames'] for item in table.details['edits']], [item['frames'] for item in points.details['edits']])
                self.assertGreater(table.details['edits'][0]['frames']['changed'], 0)
        from chronaxis.can_convert import convert_can_files
        by_arguments = convert_can_files([str(self.root / 'a.asc')], self.root / 'python', name='out', dbc_by_channel={'1': str(self.root / 'accept.dbc')},
                                         edits=[dict(table=str(self.root / name), **shared[0])])
        self.assertEqual(by_arguments.files[0].read_bytes(), self.convert([dict(table=name, **shared[0])]).files[0].read_bytes())

    def test_columns_without_values(self):
        """只有时刻的模板与一行也没有的列：这一列一帧也不改，不报错，摘要与记录里提醒；同一张表里别的列照常改。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table((VOLT, ((1, 350), (3, 420))), (SPEED, ((0.25, None), (3.25, None))), (STATE, ()))
        # 一遍4秒：3.5秒在第一遍里最后一个点以后，保持420；0秒在表前，hold时写350。
        for outside, extra in (('keep', {}), ('hold', {'0.000000': 'AC 0D'})):
            records = self.edit([dict(table=name, connect='linear', outside=outside, repeat='forever', period='4s')],
                                self.bytes_of({**extra, **V1_BYTES, '3.500000': '68 10'}))
            frames = [item['frames'] for item in records]
            self.assertEqual([item['valued_points'] for item in frames], [2, 0, 0])
            self.assertEqual((frames[1]['hit'], frames[1]['empty_point'], frames[1]['changed']), (7, 7, 0))
            self.assertEqual((frames[2]['hit'], frames[2]['outside_table'], frames[2]['too_short']), (5, 4, 1))
        self.assertIn(f'set from 0 points of table column {STATE} (the column is empty)', records[2]['text'])
        config = self.config([dict(table=name, connect='linear')])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        self.assertEqual(printed.getvalue().count('note: this table column has no values, so it changed no frame'), 2)
        record = next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8')
        self.assertEqual(record.count('this table column has no values, so it changed no frame'), 2)

    def test_memory_budget_and_summary(self):
        """点数计入内存额度：额度太小时在检查配置时报错并提示调大execution.memory_budget_bytes，够用时照常。摘要与记录写出文件、行数、列数与编号；
        一次改22列时屏幕只列前20条，记录里列全。参数: 无。返回: None。异常: 断言失败。"""
        name = self.table(*RAMPS)
        self.rejected(dict(table=name), '.table', 'edit.csv has more points than the memory budget of 100 bytes allows (reached row 3',
                      'write a larger execution.memory_budget_bytes', execution=dict(memory_budget_bytes=100))
        self.convert([dict(table=name)], execution=dict(memory_budget_bytes=2 * 1024**3, process_count=1))
        many = [dict(name=f'b{index}', channel=1, frame_id='0x700', bits=dict(start_bit=index, bit_count=1, byte_order='little_endian')) for index in range(22)]
        name = self.table(*((f'b{index}(1,0x700,bits)', ((0.3, 1),)) for index in range(22)), name='many.csv')
        config = self.config([dict(field=PV, value=400), dict(table=name, signals=many)])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        line = 'many.csv (1 row): 22 columns used as edits 2 to 23'
        self.assertIn('edit table     ' + line, printed.getvalue())
        self.assertIn('edit 20: ', printed.getvalue())
        self.assertNotIn('edit 21: ', printed.getvalue())
        self.assertIn('... 3 more edits; the record lists them all', printed.getvalue())
        record = next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8')
        self.assertIn('edit table     ' + line, record)
        self.assertIn('  edit 23: ', record)

    def tiny(self, table: str, *data: str, scale: str = '(1,0) [0|0]') -> dict:
        """写一份只有一个8位信号Gear（报文M，ID 0x100）的DBC与一份ASC，用解码导出按取值表文字导出，得到改写用的配置。

        参数: table (str): 取值表，例如'1 "10" 2 "20"'；data (str): 从0秒起每秒一帧的第0字节，例如'01'；scale (str): DBC里的系数、偏移与范围。
        返回: {'paths', 'dbc', 'table'}：来源、DBC与导出的取值文件，路径都是绝对路径。异常: 运行错误。
        """
        self.serial += 1
        folder = self.root / f'tiny_{self.serial}'
        folder.mkdir()
        (folder / 'tiny.dbc').write_text('VERSION ""\n\nBU_: X\n\nBO_ 256 M: 8 X\n SG_ Gear : 0|8@1+ ' + scale + ' "" X\n\nVAL_ 256 Gear ' + table + ' ;\n')
        lines = ''.join(f'   {index}.000000 1  100             Rx   d 8 {byte} 00 00 00 00 00 00 00\n' for index, byte in enumerate(data))
        (folder / 'tiny.asc').write_text('date Fri Jul 3 03:59:06.000 pm 2026\nbase hex  timestamps absolute\ninternal events logged\n'
                                         'Begin Triggerblock Fri Jul 3 03:59:06.000 pm 2026\n' + lines + 'End TriggerBlock\n')
        dbc = {'1': str(folder / 'tiny.dbc')}
        decoded = decode_can_files([str(folder / 'tiny.asc')], folder / 'dec', name='t', dbc_by_channel=dbc, signals=[{'frame_id': '0x100', 'signal': 'Gear'}],
                                   values='choices')
        return {'paths': [str(folder / 'tiny.asc')], 'dbc': dbc, 'table': str(decoded.tables[0])}

    def write_back(self, files: dict, **edit) -> list:
        """把tiny导出的取值文件不改写回。参数: files (dict): tiny的结果；edit: 改写里另写的项。返回: 各帧的第0字节。异常: 转换的错误原样传出。"""
        from chronaxis.can_convert import convert_can_files
        self.serial += 1
        result = convert_can_files(files['paths'], self.root / f'back_{self.serial}', name='o', dbc_by_channel=files['dbc'], edits=[dict({'table': files['table']}, **edit)])
        return [data_of(line).split()[0] for line in frame_lines(result.files[0])]

    def test_texts_that_look_like_numbers(self):
        """取值表文字本身像数时：码1是10、码2是20，按文字导出的表写回时，格子10按数是码10、按文字是码1，报错并写出两种读法与改法；
        两种读法的码相同就照写（码10的文字是10；系数0.5时码20的文字是10；数在DBC范围以外时也照写）；配置里的points不受影响。
        参数: 无。返回: None。异常: 断言失败。"""
        files = self.tiny('1 "10" 2 "20"', '01', '02')
        self.assertEqual([row.split(',')[1] for row in Path(files['table']).read_text(encoding='utf-8-sig').splitlines()[1:]], ['10', '20'])
        with self.assertRaises(PlanValidationError) as caught:
            self.write_back(files)
        self.assertTrue(caught.exception.path.endswith('edits[0].table'))
        self.assertIn('t.csv, row 2, column Gear(1,M,tiny.dbc): "10" can be read two ways: as a number it is code 10, as a text from the value table it is code 1',
                      caught.exception.message)
        self.assertIn('export the table again with values: raw or values: physical; if the numbers are raw codes, write values: raw in this edit; if they are physical values,', caught.exception.hint)
        self.assertIn('write these points in the config, where 10 is the number and "10" in quotes is the text', caught.exception.hint)
        for table, data, scale in (('10 "10" 20 "20" 0 "Idle"', ('0A', '14', '00'), '(1,0) [0|0]'), ('20 "10" 40 "20"', ('14', '28'), '(0.5,0) [0|0]'),
                                   ('10 "10" 200 "200"', ('0A', 'C8'), '(1,0) [0|100]')):
            with self.subTest(table=table):
                self.assertEqual(self.write_back(self.tiny(table, *data, scale=scale)), list(data))
        # 同一个信号写在points里：数10是码10，加引号的'10'是码1。
        from chronaxis.can_convert import convert_can_files
        result = convert_can_files(files['paths'], self.root / 'points', name='o', dbc_by_channel=files['dbc'],
                                   edits=[dict(field={'frame_id': '0x100', 'signal': 'Gear'}, points=[[0, 10], [1, '10']])])
        self.assertEqual([data_of(line).split()[0] for line in frame_lines(result.files[0])], ['0A', '01'])
        # 按位定位的列照choices核对，改法是换一段不像数的文字。
        entry = dict(name='gear', channel=1, frame_id='0x100', bits={'byte': 0}, choices=[[1, '10'], [2, 'Two']])
        Path(files['table']).write_text('seconds,"gear(1,0x100,bits)"\n0,Two\n1,10\n', encoding='utf-8')
        with self.assertRaises(PlanValidationError) as caught:
            self.write_back(files, signals=[entry])
        self.assertIn('row 3, column gear(1,0x100,bits): "10" can be read two ways: as a number it is code 10, as a text from choices it is code 1', caught.exception.message)
        self.assertIn('give this code a text in choices that is not a number', caught.exception.hint)

    def test_texts_with_spaces_around(self):
        """取值表文字带首尾空格时，按文字导出的表原样写回，字节不变；去掉空格后两个码是同一段文字时，用到它就报错，没用到不报错。
        参数: 无。返回: None。异常: 断言失败。"""
        data = ('03', '01', '03')
        self.assertEqual(self.write_back(self.tiny('1 " Run" 3 "Idle "', *data)), list(data))
        table = '0 "Idle" 1 "Run" 3 "Idle "'
        self.assertEqual(self.write_back(self.tiny(table, '01', '01')), ['01', '01'])
        with self.assertRaises(PlanValidationError) as caught:
            self.write_back(self.tiny(table, '01', '03'))
        self.assertIn('row 3, column Gear(1,M,tiny.dbc): the value table of the signal gives "Idle" to several codes (0, 3)', caught.exception.message)
        self.assertEqual(caught.exception.hint, 'write the physical value as a number')

    def test_decimal_texts_are_exact(self):
        """十进制文字换成整数与小数位数是精确的：随机的数写成普通小数、带正负号、科学计数法、位数很多的写法，换算结果与Decimal相同；
        看不懂的写法给出是第几格。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(5)
        for _ in range(300):
            cells = []
            for _ in range(source.randint(1, 30)):
                digits = source.choice((0, 1, 3, 6, 9, 15)) if source.random() < 0.9 else 25
                number = Decimal(source.randint(-10**source.randint(1, 18), 10**source.randint(1, 18))).scaleb(-digits)
                cells.append(source.choice((f'{number:f}', f'{number:f}', f'{number:e}', f'+{abs(number):f}')) if source.random() < 0.3 else f'{number:f}')
            values, digits, bad = _decimals(cells)
            self.assertIsNone(bad)
            self.assertEqual([Decimal(int(value)).scaleb(-digits) for value in values], [Decimal(cell) for cell in cells])
        for cells, bad in ((['1', '1-2'], 1), (['.', '1'], 0), (['1.2.3'], 0), (['1', 'nan'], 1), (['1_0'], 0), (['0x10'], 0), (['１'], 0), (['2', '1e500'], 1)):
            with self.subTest(cells=cells):
                self.assertEqual(_decimals(cells)[2], bad)


if __name__ == '__main__':
    unittest.main()
