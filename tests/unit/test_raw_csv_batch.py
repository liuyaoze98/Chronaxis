"""核对原始报文CSV的整批解析与逐行解析交出同样的记录、行号、计数与报错（FIX-CSV-01）。

做法：同一份合成CSV读两遍——一遍整批解析（默认），一遍把raw_csv.BATCH_PARSE_ENABLED设为False只用逐行解析——
比较逐条记录、读完后的计数与行号、最早最晚时间；出错的文件比较出错前交出的记录和错误文字（含行号）。
合成数据覆盖多种列布局、时间格式、进制、分隔符、编码，以及整批读不通而要逐行兜底的各种行。
另用小到几十字节的块反复切分，核对结果不随块的切法变化；并核对干净的文件确实没有一行走逐行解析。
"""

import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import raw_csv
from chronaxis.sources.raw_can import CANTextError
from chronaxis.sources.raw_csv import CANCSVRead, CANCSVSpec, CSVTimeSpec
from chronaxis.sources.raw_csv_batch import CSVBatchPlan
from chronaxis.sources.raw_csv_layout import CANCSVLayout, ColumnMapping

DEVICE_HEAD = '序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,'


def device_layout(**overrides):
    """照旧设备导出文件的列布局。参数: overrides为要覆盖或增删的字段（值为None表示去掉）。返回: CANCSVLayout。异常: 配置错误。"""
    fields = {'timestamp': ColumnMapping(column='时间戳'), 'frame_id': ColumnMapping(column='ID'),
              'channel': ColumnMapping(column='通道'), 'is_rx': ColumnMapping(column='传输方向'),
              'is_extended': ColumnMapping(column='帧格式', value_map={'标准帧': False, '扩展帧': True}),
              'is_fd': ColumnMapping(fixed=False),
              'frame_kind': ColumnMapping(column='帧类型', value_map={'数据帧': 'data', '远程帧': 'remote'}),
              'dlc_code': ColumnMapping(column='长度'), 'data': ColumnMapping(column='数据')}
    for name, value in overrides.items():
        if value is None:
            fields.pop(name)
        else:
            fields[name] = value
    return CANCSVLayout(fields, encoding='gbk')


def device_row(index, moment, *, channel=1, sending=False, identifier=0x1AC, extended=False, kind='数据帧', dlc=8, data=None):
    """拼一行旧设备写法的报文。参数: index序号；moment为当天的微秒；其余为各列的值，data为None时按DLC生成字节。
    返回: 不带换行的一行文字。异常: 无。"""
    seconds, micro = divmod(moment, 10**6)
    clock = f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}.{micro // 1000:03d}.{micro % 1000}'
    if data is None:
        data = ' '.join(f'{(index * 7 + offset) % 256:02X}' for offset in range(min(dlc, 8))) + ' '
    return (f'{index},{channel},{"发送" if sending else "接收"},{clock},0x{identifier:08x},'
            f'{"扩展帧" if extended else "标准帧"},{kind},0x{dlc:02x},{data},')


class RawCSVBatchTests(unittest.TestCase):
    """每个用例自己建文件，用两种读法各读一遍再比较。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 目录创建失败。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        self.number = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def write(self, lines, encoding='gbk', ending='\n', final=True):
        """把若干行写成文件。参数: lines为行的列表；encoding编码；ending行尾；final为最后一行是否带行尾。返回: 路径。异常: I/O错误。"""
        self.number += 1
        path = self.root / f'case{self.number}.csv'
        text = ending.join(lines) + (ending if final else '')
        path.write_bytes(text.encode(encoding))
        return path

    def read(self, spec, batch, **options):
        """用一种读法读完一个来源。参数: spec为CANCSVSpec；batch为是否整批解析；options原样交给CANCSVRead。
        返回: 字典：records已交出的记录、error错误文字（没有出错为None）、count、line行号、first与last最早最晚时间、
        slow逐行解析的行数、ram读完后账本上的内存。异常: 无（数据错误记在error里）。"""
        budget = ResourceBudget()
        records, error = [], None
        with patch.object(raw_csv, 'BATCH_PARSE_ENABLED', batch), \
                patch.object(CANCSVRead, '_row_record', autospec=True, side_effect=CANCSVRead._row_record) as plain:
            reader = CANCSVRead(spec, budget, **options)
            try:
                for record in reader:
                    records.append(record)
            except CANTextError as failure:
                error = str(failure)
            result = dict(records=records, error=error, count=reader.count, line=reader.line_number,
                          first=reader.first_ns, last=reader.last_ns, slow=plain.call_count)
            reader.close()
        result['ram'] = budget.ram_bytes
        return result

    def both(self, spec, *, blocks=(37, 300, 1 << 20), slow=None, **options):
        """两种读法各读一遍并比较。参数: spec来源；blocks为整批解析要试的几种块大小；slow给出时核对整批解析里逐行兜底的行数；
        options原样交给CANCSVRead。返回: 逐行解析的结果字典。异常: 断言失败。"""
        expected = self.read(spec, False, **options)
        self.assertEqual(expected['ram'], 0)
        for size in blocks:
            actual = self.read(spec, True, block_bytes=size, **options)
            for key in ('records', 'error', 'count', 'line', 'first', 'last', 'ram'):
                self.assertEqual(actual[key], expected[key], f'block={size} {key}')
            if slow is not None:
                self.assertEqual(actual['slow'], slow, f'block={size}')
        return expected

    def device(self, rows, **overrides):
        """由若干行建立旧设备布局的来源。参数: rows为不含表头的行；overrides交给device_layout。返回: CANCSVSpec。异常: I/O或配置错误。"""
        path = self.write([DEVICE_HEAD, *rows])
        return CANCSVSpec(path, device_layout(**overrides), CSVTimeSpec(format='clock-ms-us-v1'), length_base=16, channel_origin=1)

    def test_device_layout_reads_whole_file_without_plain_rows(self):
        """干净的旧设备文件全部整批读通，记录与逐行解析相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 14346_000_000 + index * 137, channel=1 + index % 2, sending=index % 5 == 0,
                           identifier=0x18FF0000 + index if index % 7 == 0 else 0x100 + index % 0x600, extended=index % 7 == 0,
                           dlc=(index % 9) if index % 11 else 13) for index in range(400)]
        expected = self.both(self.device(rows), slow=0)
        self.assertEqual(len(expected['records']), 400)
        self.assertEqual(expected['records'][11].frame.dlc, 13)
        self.assertEqual(len(expected['records'][11].frame.data), 8)
        self.assertTrue(expected['records'][7].frame.is_extended_id)
        self.assertIs(expected['records'][5].frame.is_rx, False)

    def test_retained_time_text_and_source_time(self):
        """保留时间原文与来源时间的两种开关下记录相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 1_000_000 * index + 5) for index in range(30)]
        spec = self.device(rows)
        for original in (True, False):
            for source in (True, False):
                self.both(spec, slow=0, retain_original=original, retain_source_time=source)

    def test_rows_that_need_plain_parsing_keep_order(self):
        """整批读不通的行（远程帧、多余空格、一位十六进制、大小写不同的文字）逐行兜底，次序与内容不变。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 2_000_000 + index * 1000) for index in range(60)]
        rows[5] = device_row(5, 2_005_000, kind='远程帧', dlc=4, data='')
        rows[17] = device_row(17, 2_017_000, dlc=2, data='1 A')
        rows[18] = device_row(18, 2_018_000, dlc=2, data='  0b   Fe  ')
        rows[30] = rows[30].replace('0x000', '0X000', 1)
        rows[41] = rows[41].replace(',1,接收,', ', 1 ,接收,')
        expected = self.both(self.device(rows), slow=3)
        self.assertTrue(expected['records'][5].frame.is_remote_frame)
        self.assertEqual(expected['records'][17].frame.data, b'\x01\x0a')
        self.assertEqual(expected['records'][18].frame.data, b'\x0b\xfe')

    def test_bad_rows_raise_same_error_after_same_records(self):
        """各种坏行：错误文字、行号、出错前交出的记录都与逐行解析相同。参数: 无。返回: None。异常: 断言失败。"""
        good = [device_row(index, 3_000_000 + index * 1000) for index in range(40)]
        cases = {
            '缺列': (lambda rows: rows.__setitem__(20, '20,1,接收')),
            '坏十六进制': (lambda rows: rows.__setitem__(20, rows[20].replace('0x08,', '0x08,ZZ ', 1))),
            'ID越界': (lambda rows: rows.__setitem__(20, rows[20].replace('0x00000', '0x0f000', 1))),
            '长度不符': (lambda rows: rows.__setitem__(20, rows[20].replace(',0x08,', ',0x03,', 1))),
            '未登记文字': (lambda rows: rows.__setitem__(20, rows[20].replace('标准帧', '特殊帧', 1))),
            '时间写法': (lambda rows: rows.__setitem__(20, rows[20].replace('03.020.0', '03.0200', 1))),
            '时间回退': (lambda rows: rows.__setitem__(20, device_row(20, 2_999_000))),
            '空行': (lambda rows: rows.__setitem__(20, '')),
            '通道为零': (lambda rows: rows.__setitem__(20, rows[20].replace('20,1,', '20,0,', 1))),
        }
        for name, change in cases.items():
            with self.subTest(name):
                rows = list(good)
                change(rows)
                expected = self.both(self.device(rows))
                self.assertIsNotNone(expected['error'])
                self.assertIn(':22:', expected['error'])
                self.assertEqual(len(expected['records']), 20)

    def test_quotes_switch_to_plain_from_that_block(self):
        """出现双引号（含跨行的单元格）后改回逐行解析，行号与记录不变。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 4_000_000 + index * 1000) for index in range(50)]
        rows[25] = rows[25].replace('数据帧', '"数据帧"', 1)
        rows[40] = rows[40] + '"尾列\n第二行"'
        expected = self.both(self.device(rows))
        self.assertIsNone(expected['error'])
        self.assertEqual(len(expected['records']), 50)
        self.assertEqual(expected['records'][41].line_number, 44)

    def test_line_endings_and_missing_final_newline(self):
        """回车换行、最后一行没有换行符时结果相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 5_000_000 + index * 999) for index in range(25)]
        for ending in ('\n', '\r\n'):
            for final in (True, False):
                path = self.write([DEVICE_HEAD, *rows], ending=ending, final=final)
                spec = CANCSVSpec(path, device_layout(), CSVTimeSpec(format='clock-ms-us-v1'), length_base=16, channel_origin=1)
                self.assertEqual(len(self.both(spec, slow=0)['records']), 25)

    def test_midnight_rollover_and_offset(self):
        """跨午夜（声明阈值）与固定偏移下时间相同；没有声明阈值时报同样的回退错误。参数: 无。返回: None。异常: 断言失败。"""
        moments = [86_399_000_000 + index * 250_000 for index in range(12)]
        rows = [device_row(index, moment % 86_400_000_000) for index, moment in enumerate(moments)]
        path = self.write([DEVICE_HEAD, *rows])
        time = CSVTimeSpec(format='clock-ms-us-v1', offset_ns=123, rollover_min_drop_ns=43200 * 10**9)
        expected = self.both(CANCSVSpec(path, device_layout(), time, length_base=16, channel_origin=1))
        self.assertEqual(expected['records'][-1].time_ns, moments[-1] * 1000 + 123)
        plain = self.both(CANCSVSpec(path, device_layout(), CSVTimeSpec(format='clock-ms-us-v1'), length_base=16, channel_origin=1))
        self.assertIn('midnight', plain['error'])

    def test_emit_frame_ids_matches_filtered_plain_records(self):
        """只交出指定通道与ID：交出的记录等于全部记录按通道与ID筛出的那些，计数、行号、最早最晚时间仍按全部行。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 6_000_000 + index * 1000, channel=1 + index % 2, identifier=0x1AC if index % 3 == 0 else 0x200 + index % 5)
                for index in range(90)]
        rows[33] = device_row(33, 6_033_000, identifier=0x1AC, dlc=2, data='1 2')
        spec = self.device(rows)
        everything = self.read(spec, False)
        wanted = [record for record in everything['records'] if record.frame.channel == 0 and record.frame.arbitration_id == 0x1AC]
        expected = self.both(spec, emit_frame_ids=(0x1AC,), channel=0)
        self.assertEqual(expected['records'], wanted)
        self.assertEqual((expected['count'], expected['first'], expected['last']),
                         (90, everything['records'][0].time_ns, everything['records'][-1].time_ns))
        self.assertEqual(self.read(spec, True, emit_frame_ids=(0x1AC,), channel=0)['slow'], 1)
        any_channel = self.both(spec, emit_frame_ids=(0x1AC,))
        self.assertEqual(any_channel['records'], [record for record in everything['records'] if record.frame.arbitration_id == 0x1AC])

    def test_emit_still_reports_bad_unselected_row(self):
        """只交出指定ID时，无关的坏行照样报错。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 7_000_000 + index * 1000, identifier=0x1AC if index % 4 == 0 else 0x300) for index in range(40)]
        rows[21] = rows[21].replace('0x08,', '0x08,GG ', 1)
        expected = self.both(self.device(rows), emit_frame_ids=(0x1AC,), channel=0)
        self.assertIn(':23:', expected['error'])
        self.assertEqual(len(expected['records']), 6)

    def test_selected_ids_skips_rows_like_plain(self):
        """按ID跳行：无关的行即使别的列写坏了也照样跳过，选中的行相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 8_000_000 + index * 1000, identifier=0x1AC if index % 3 == 0 else 0x2AC) for index in range(60)]
        rows[10] = rows[10].replace('0x08,', '0x08,GG ', 1)
        rows[11] = rows[11].replace('标准帧', '怪帧', 1)
        expected = self.both(self.device(rows), selected_ids=(0x1AC,))
        self.assertIsNone(expected['error'])
        self.assertEqual(len(expected['records']), 20)
        self.assertEqual(expected['count'], 60)
        rows[12] = rows[12].replace('0x08,', '0x08,GG ', 1)
        self.assertIn(':14:', self.both(self.device(rows), selected_ids=(0x1AC,))['error'])

    def test_missing_flag_columns_use_resolver(self):
        """帧格式与CAN FD标志缺列时按（通道，ID）查询；查询报错的行在原来的位置报同样的错。参数: 无。返回: None。异常: 断言失败。"""
        rows = [device_row(index, 9_000_000 + index * 1000, identifier=0x100 + index % 4) for index in range(40)]
        spec = self.device(rows, is_extended=None, is_fd=None)
        calls = []

        def resolver(channel, identifier, extended, fd):
            """记录查询并给出答复。参数: 通道、ID与已知的两个标志。返回: (是否扩展帧, 是否CAN FD)。异常: ID为0x103时ValueError。"""
            calls.append((channel, identifier, extended, fd))
            if identifier == 0x103:
                raise ValueError('绑定有歧义')
            return identifier == 0x102, False

        expected = self.both(spec, flag_resolver=resolver)
        self.assertIn('绑定有歧义', expected['error'])
        self.assertEqual(len(expected['records']), 3)
        self.assertTrue(expected['records'][2].frame.is_extended_id)
        missing = self.both(spec)
        self.assertIn('The CSV has no is_extended or is_fd', missing['error'])

    def other_layout(self, **options):
        """另一种列布局：按列号取值、没有表头、数字时间。参数: options覆盖字段。返回: CANCSVLayout。异常: 配置错误。"""
        fields = {'timestamp': ColumnMapping(column=1), 'frame_id': ColumnMapping(column=2), 'data': ColumnMapping(column=4),
                  'payload_length': ColumnMapping(column=3), 'channel': ColumnMapping(fixed=0), 'is_rx': ColumnMapping(column=5),
                  'is_extended': ColumnMapping(column=6), 'is_fd': ColumnMapping(fixed=False)}
        fields.update(options.pop('fields', {}))
        return CANCSVLayout(fields, has_header=False, **options)

    def test_numeric_time_units_bases_and_delimiters(self):
        """数字时间的各单位、ID与长度的各进制、制表符与分号分隔、连续十六进制数据、UTF-8带BOM：两种读法相同。参数: 无。返回: None。异常: 断言失败。"""
        for unit, texts in (('s', ['0', '0.5', '1.000000001', '1783051146.25']), ('ms', ['10', '10.5', '11.000001']),
                            ('us', ['7', '7.125', '8']), ('ns', ['1', '2', '30'])):
            for delimiter in (',', ';', '\t'):
                for base, form in ((16, '{:x}'), (16, '0x{:X}'), (10, '{:d}'), ('auto', '0x{:x}'), ('auto', '{:d}')):
                    with self.subTest(unit=unit, delimiter=delimiter, base=base, form=form):
                        lines = [delimiter.join([text, form.format(0x120 + index), str(index + 1),
                                                 ''.join(f'{index + step:02x}' for step in range(index + 1)),
                                                 ('Rx', 'tx', 'TRUE')[index % 3], ('false', 'True', 'FALSE')[index % 3]])
                                 for index, text in enumerate(texts)]
                        path = self.write(lines, encoding='utf-8-sig')
                        spec = CANCSVSpec(path, self.other_layout(delimiter=delimiter), CSVTimeSpec(unit=unit, offset_ns=-5),
                                          id_base=base, payload_style='contiguous')
                        expected = self.both(spec, slow=1)
                        self.assertIsNone(expected['error'])
                        self.assertEqual(len(expected['records']), len(texts))

    def test_clock_fraction_and_strip_disabled(self):
        """clock格式的小数、不去空格的字段：规范写法整批读通，带空格的行与逐行解析同样处理。参数: 无。返回: None。异常: 断言失败。"""
        lines = ['00:00:01,123,2,01 02,rx,false', '00:00:01.5,124,1,ff,Tx,false', '00:00:02.123456789,125,0,,RX,true',
                 '23:59:59.999999999,1ffffff,8,00 11 22 33 44 55 66 77,rx,true']
        fields = {name: ColumnMapping(column=column, strip=False) for name, column in
                  (('timestamp', 1), ('frame_id', 2), ('payload_length', 3), ('data', 4))}
        spec = CANCSVSpec(self.write(lines, encoding='ascii'), self.other_layout(fields=fields), CSVTimeSpec(format='clock'), id_base=16)
        expected = self.both(spec, slow=0)
        self.assertEqual(expected['records'][2].time_ns, 2_123_456_789)
        spaced = list(lines)
        spaced[1] = '00:00:01.5, 124,1,ff,Tx,false'
        self.assertIn(':2:', self.both(CANCSVSpec(self.write(spaced, encoding='ascii'), self.other_layout(fields=fields),
                                                  CSVTimeSpec(format='clock'), id_base=16))['error'])
        fine = self.both(CANCSVSpec(self.write(spaced, encoding='ascii'), self.other_layout(), CSVTimeSpec(format='clock'), id_base=16), slow=0)
        self.assertIsNone(fine['error'])

    def test_unsuitable_sources_fall_back_to_plain(self):
        """不适合整批解析的来源（ISO时间、固定为CAN FD、字母作分隔符）不建立整批做法，结果仍与逐行解析相同。参数: 无。返回: None。异常: 断言失败。"""
        iso = CANCSVSpec(self.write(['2026-07-03T03:59:06+08:00,123,1,01,rx,false'], encoding='ascii'), self.other_layout(),
                         CSVTimeSpec(format='iso8601'), id_base=16)
        self.assertEqual(len(self.both(iso)['records']), 1)
        bound = iso.layout.bind_header(None)
        self.assertIsNone(CSVBatchPlan.build(iso, bound, raw_csv._uint))
        fd = self.other_layout(fields={'is_fd': ColumnMapping(fixed=True)})
        self.assertIsNone(CSVBatchPlan.build(CANCSVSpec(iso.path, fd), fd.bind_header(None), raw_csv._uint))
        lettered = self.other_layout(delimiter='x')
        self.assertIsNone(CSVBatchPlan.build(CANCSVSpec(iso.path, lettered), lettered.bind_header(None), raw_csv._uint))

    def test_tight_budget_reads_plain_and_releases(self):
        """内存预算放不下整批解析的工作数组时改用逐行解析，读完后账本归零。参数: 无。返回: None。异常: 断言失败。"""
        spec = self.device([device_row(index, 10_000_000 + index * 1000) for index in range(20)])
        budget = ResourceBudget(8 * 1024 * 1024)
        with patch.object(CANCSVRead, '_row_record', autospec=True, side_effect=CANCSVRead._row_record) as plain:
            records = list(CANCSVRead(spec, budget))
        self.assertEqual((len(records), plain.call_count, budget.ram_bytes), (20, 20, 0))

    def test_random_rows_match_for_many_block_sizes(self):
        """随机生成的行里随机夹杂各种写坏或少见的行，多种块大小下两种读法始终相同。参数: 无。返回: None。异常: 断言失败。"""
        randomizer = random.Random(20261213)
        for trial in range(12):
            moment, rows = 11_000_000, []
            for index in range(randomizer.randint(30, 120)):
                moment += randomizer.choice((0, 1, 250, 100_000))
                identifier = randomizer.choice((0x1AC, 0x7FF, 0x18DAF110))
                rows.append(device_row(index, moment, channel=randomizer.choice((1, 1, 2)), sending=randomizer.random() < 0.2,
                                       identifier=identifier, extended=identifier > 0x7FF, dlc=randomizer.choice((0, 1, 8, 8, 15))))
            for _ in range(randomizer.randint(0, 3)):
                position = randomizer.randrange(len(rows))
                rows[position] = randomizer.choice((
                    rows[position].replace('接收', ' 接收 '), rows[position].replace('数据帧', '远程帧'),
                    rows[position].replace('0x', '0X'), rows[position] + 'tail', rows[position].replace(',1,', ',x,', 1),
                    rows[position].replace('标准帧', '"标准帧"')))
            with self.subTest(trial=trial):
                self.both(self.device(rows), blocks=(29, 64, 211, 4096, 1 << 20))


if __name__ == '__main__':
    unittest.main()
