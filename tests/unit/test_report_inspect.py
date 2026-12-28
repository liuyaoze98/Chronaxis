"""`chronaxis inspect --output`写出的HTML报告（HTML-REPORT-01/D1）。

2026-12-28 | [school] liuyaoze。
输入: 测试现写的ASC、BLF、MF4、测量文件、信号CSV与DBC；帧的内容只有几个字节，数值由载荷手算。
输出: 对页面各表、覆盖图的色块位置与屏幕文字的断言。
预期依据: 屏幕与JSON里的数由test_input_overview等模块核对过，这里核对页面与它们一致；覆盖图的位置由各文件的首末时间手算。
"""

from pathlib import Path
import re
import unittest

from chronaxis.input_overview import recorded_ns, recorded_text
from chronaxis.report import inspect_page
from mdf_signal_case import Item, Track, mdf4_file
from report_command_case import section_rows
from report_static_case import StaticReportTests, page_text
from test_mdf4_files import blf_log, mf4_log, traffic
from unittest.mock import patch

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: X\nBO_ 512 Inv: 3 X\n SG_ Power : 0|16@1+ (0.5,0) [0|32767.5] "W<&" X\n'
       ' SG_ Dir : 16|8@1- (1,-2) [-128|127] "" X\nBO_ 768 Unused: 1 X\n SG_ Flag : 0|8@1+ (1,0) [0|255] "" X\nVAL_ 512 Dir 1 "on" 0 "off" ;\n')
MS = 10 ** 6


def asc(clock: 'str | None', lines: list) -> str:
    """一个ASC文件。参数: clock (str | None): 日期行里的时刻，例如'08:00:00.000'，没有日期行时为None；lines (list): (秒, 通道, 报文ID, 载荷十六进制)。返回: 文件内容。异常: 无。"""
    head = 'base hex  timestamps absolute\n' if clock is None else f'date Mon Jan 01 {clock} 2024\nbase hex  timestamps absolute\n'
    return head + ''.join(f'{time:.6f} {channel} {name} Rx d {len(data.split())} {data}\n' for time, channel, name, data in lines)


class InspectReportTests(StaticReportTests, unittest.TestCase):
    """共同规则之外，核对各块的内容、覆盖图、多个文件的衔接与上限。"""

    task = 'inspect'
    page_module = 'chronaxis.report.inspect_page'
    code = 1  # 例子里有一个读不出来的文件。

    def prepare(self) -> None:
        """写好几种输入。参数: 无。返回: None。异常: OSError。"""
        (self.root / 'x.dbc').write_text(DBC, encoding='ascii')
        # 0x200的Power原始值1000→500、500→250，Dir原始值1→-1、-1→-3；第三帧只有1个字节，解不出来。
        self.write('a.asc', asc('08:00:00.000', [(0, 1, '200', 'E8 03 01'), (4, 1, '200', 'F4 01 FF'), (5, 2, '7DF', '01 02'), (10, 1, '200', '05')]))
        self.write('b.asc', asc('08:00:20.000', [(0, 1, '200', '00 00 00'), (10, 1, '18FF1234x', '00')]))
        blf_log(self.root / 'c.blf', traffic(60))
        self.write('d.mf4', mf4_log(traffic(1100, first=480)))
        self.write('e.asc', asc(None, [(1.5, 1, '200', '02 00 00')]))
        self.write('m.dat', mdf4_file([Track('fast', [index * 10 * MS for index in range(1200)], [Item('Speed', 'u2', [index % 400 for index in range(1200)], 'km/h')]),
                                       Track('odd', [0, 5 * MS], [Item('formula', 'u1', [1, 2], rule=(3, [], ['X'])), Item('word', 's4', ['a', 'b'])])], start=1_700_000_000 * 10 ** 9, zone=480, flags=2))
        self.write('s.csv', 'time,Voltage\n0,12.5\n1,\n2,-3\n')
        self.write('bad.mf4', b'text')

    def write(self, name: str, content: 'str | bytes') -> Path:
        """写一个文件。参数: name (str): 文件名；content (str | bytes): 内容。返回: 路径。异常: OSError。"""
        path = self.root / name
        path.write_bytes(content if type(content) is bytes else content.encode('utf-8'))
        return path

    def arguments(self) -> list:
        """各种文件都有：ASC（有日期、没日期）、BLF、含报文的MF4、测量文件、信号CSV、坏文件。参数: 无。返回: chronaxis后面的参数。异常: 无。"""
        return ['inspect', *(self.root / name for name in ('a.asc', 'b.asc', 'c.blf', 'd.mf4', 'e.asc', 'm.dat', 's.csv', 'bad.mf4')), '--dbc', self.root / 'x.dbc']

    def test_every_name_and_reason_is_in_the_report(self) -> None:
        """屏幕上的文字内容。预期：各报文、信号、通道、列的名字，读不出来的原因、各文件的提示、文件之间的关系、move_to_follow为什么不行，页面上都有原话；
        一句话结果写明有几个读不出来。参数: 无。返回: None。异常: 断言失败。"""
        out = self.cli(*self.arguments())[1]
        text, page = self.written(*self.arguments(), code=1)
        shown = page_text(page)
        self.assertEqual(page.text_in('span')[0], 'read: 7 of 8 files; 1 could not be read')
        wanted = ['Inv', 'Power', 'W<&', 'Dir', 'Speed', 'km/h', 'word', 'fast', 'odd', 'Voltage', '0x7DF', '0x18FF1234', 'BLF header start time', 'ASC date line', 'MF4 header start time, UTC', 'MDF header start time, UTC+08:00',
                  'the file has no date; these are the seconds at the start of each line', 'relative time for BLF keeps the timestamps in the file, usually seconds since 1970', 'text formula']
        wanted += re.findall(r'Read failed: (.*)', out) + re.findall(r'Note: (.*)', out) + re.findall(r'^\s+\d  \S+ \((.*)\)$', out, re.M) + re.findall(r'^  - (file_merge.*)', out, re.M)
        self.assertGreater(len(wanted), 22)
        for part in wanted:
            self.assertIn(part, shown)
        self.assertEqual([item for item in re.findall(r'id="(\w+)"', text)], ['run', 'inputs', 'settings', 'files', 'coverage', 'ids', 'signals', 'channels', 'columns', *(['notes'] if 'Note: ' in out else [])])

    def test_tables_by_hand(self) -> None:
        """两个ASC加DBC。预期：帧数、首末时间、周期、长度、信号范围与手算一致；没有的内容不出现对应的列与块。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.written('inspect', self.root / 'a.asc', self.root / 'b.asc', '--dbc', '1=' + str(self.root / 'x.dbc'))
        self.assertEqual(page.text_in('span')[0], 'read: 2 files')
        sizes = [f'{(self.root / name).stat().st_size} bytes' for name in ('a.asc', 'b.asc')]
        self.assertEqual([row[1:] for row in section_rows(text, 'inputs')][1:], [[str(self.root / 'a.asc'), 'ASC', sizes[0], '4', '2024-01-01 08:00:00.000', '2024-01-01 08:00:10.000'],
                                                                                [str(self.root / 'b.asc'), 'ASC', sizes[1], '2', '2024-01-01 08:00:20.000', '2024-01-01 08:00:30.000']])
        self.assertIn('channel 1: ' + str(self.root / 'x.dbc'), page_text(page))
        self.assertEqual(section_rows(text, 'files'), [
            ['file', 'records', 'data frames', 'CAN FD', 'remote', 'error', 'extended', 'frames on each channel'],
            ['a.asc', '4', '4', '0', '0', '0', '0', 'channel 1: 3 | channel 2: 1'], ['b.asc', '2', '2', '0', '0', '0', '1', 'channel 1: 2'],
            ['file', 'recorded from', 'recorded to', 'where the recorded time comes from', 'analysis time from (s)', 'analysis time to (s)'],
            ['a.asc', '2024-01-01 08:00:00.000', '2024-01-01 08:00:10.000', '2024-01-01 08:00:00 (ASC date line)', '0', '10'],
            ['b.asc', '2024-01-01 08:00:20.000', '2024-01-01 08:00:30.000', '2024-01-01 08:00:20 (ASC date line)', '0', '10']])
        self.assertEqual(section_rows(text, 'ids'), [
            ['file', 'channel', 'ID', 'type', 'DBC message', 'frames', 'first (s)', 'last (s)', 'shortest period (ms)', 'longest period (ms)', 'DLC', 'decode failed (frames)'],
            ['a.asc', '1', '0x200', 'standard', 'Inv', '3', '0', '10', '4000.0', '6000.0', '1, 3', '1'], ['a.asc', '2', '0x7DF', 'standard', '', '1', '5', '5', '', '', '2', ''],
            ['b.asc', '1', '0x200', 'standard', 'Inv', '1', '0', '0', '', '', '3', ''], ['b.asc', '1', '0x18FF1234', 'extended', 'not in the DBC', '1', '10', '10', '', '', '1', '']])
        self.assertEqual(section_rows(text, 'signals'), [
            ['file', 'signal', 'message', 'ID', 'channel', 'unit', 'scale', 'offset', 'value table', 'values', 'smallest', 'largest'],
            ['a.asc', 'Power', 'Inv', '0x200', '1', 'W<&', '0.5', '0', '', '2', '250.0', '500.0'], ['a.asc', 'Dir', 'Inv', '0x200', '1', 'no unit', '1', '-2', 'yes', '2', '-3', '-1'],
            ['b.asc', 'Power', 'Inv', '0x200', '1', 'W<&', '0.5', '0', '', '1', '0.0', '0.0'], ['b.asc', 'Dir', 'Inv', '0x200', '1', 'no unit', '1', '-2', 'yes', '1', '-2', '-2'],
            ['file', 'DBC', 'messages not in the file'], ['a.asc', 'channel 1', '0x300'], ['b.asc', 'channel 1', '0x300']])
        self.assertEqual(re.findall(r'<section id="(\w+)"', text), ['run', 'inputs', 'settings', 'files', 'coverage', 'ids', 'signals'])

    def test_one_file(self) -> None:
        """一个没给DBC的文件。预期：没有覆盖图一块，也没有file、DBC message与decode failed几列。参数: 无。返回: None。异常: 断言失败。"""
        text = self.written('inspect', self.root / 'a.asc')[0]
        self.assertEqual(section_rows(text, 'ids')[0][:4], ['channel', 'ID', 'type', 'frames'])
        self.assertEqual(re.findall(r'<section id="(\w+)"', text), ['run', 'inputs', 'settings', 'files', 'ids'])

    def test_coverage_chart(self) -> None:
        """三个文件：8:00:00到10秒，20到30秒，25到40秒。预期：横轴共40秒、1000像素，三个色块依次从0宽250、从500宽250、从625宽375；
        表里写空档10秒与重叠5秒，与屏幕上的原话相同。参数: 无。返回: None。异常: 断言失败。"""
        self.write('c.asc', asc('08:00:25.000', [(0, 1, '200', '00'), (15, 1, '200', '00')]))
        names = [self.root / name for name in ('a.asc', 'b.asc', 'c.asc')]
        out = self.cli('inspect', *names)[1]
        text = self.written('inspect', *names)[0]
        self.assertEqual(re.findall(r'<rect x="([\d.]+)" y="(\d+)" width="([\d.]+)"', text), [('0.00', '5', '250.00'), ('500.00', '29', '250.00'), ('625.00', '53', '375.00')])
        rows = section_rows(text, 'coverage')[1:]
        self.assertEqual([(row[1], row[4]) for row in rows], [('a.asc', ''), ('b.asc', 'gap after the previous volume: 10.000 s'), ('c.asc', 'overlaps the previous volume by 5.000 s')])
        for row in rows[1:]:
            self.assertIn(f'{row[1]} ({row[4]})', out)

    def test_files_recorded_at_the_same_time(self) -> None:
        """两个文件的时间几乎完全重合。预期：写明同时录制、两边都有的通道与ID、怎样错开，以及为什么不建议平移，与屏幕上的原话相同；没有平移那一列。
        参数: 无。返回: None。异常: 断言失败。"""
        self.write('c.asc', asc('08:00:21.000', [(0, 1, '200', '00'), (8, 1, '200', '00')]))
        out = self.cli('inspect', self.root / 'b.asc', self.root / 'c.asc')[1]
        text = self.written('inspect', self.root / 'b.asc', self.root / 'c.asc')[0]
        for line in ('b.asc and c.asc were recorded at the same time (overlap 8.000 s).', 'Both use channel 1, and 1 ID is on both (0x200).',
                     'To keep them apart in one file, give one of them another channel: --channel-map c.asc=2', 'not suggested: some files were recorded at the same time'):
            self.assertIn(line, out)
            self.assertIn(line, text)
        self.assertEqual(len(section_rows(text, 'coverage')[0]), 5)

    def test_moving_files_to_follow(self) -> None:
        """两个隔10秒的文件。预期：列出move_to_follow要挪多少秒（往前10秒，再让开1微秒），与屏幕上的相同；写明不写file_merge时怎样衔接，
        以及平移的提醒。参数: 无。返回: None。异常: 断言失败。"""
        out = self.cli('inspect', self.root / 'a.asc', self.root / 'b.asc')[1]
        text = self.written('inspect', self.root / 'a.asc', self.root / 'b.asc')[0]
        rows = section_rows(text, 'coverage')
        self.assertEqual([row[5] for row in rows], ['moved by move_to_follow (s)', '', '-9.999999'])
        self.assertIn('2  b.asc  -9.999999 s', out)
        for line in ('chronaxis run and can convert use merge_by_time (frames sorted by recorded time)', 'Warning: b.asc was moved earlier by 9.999999 s. There was a gap after the previous file, and moving closed it.'):
            self.assertIn(line, out)
            self.assertIn(line, text)

    def test_files_without_a_known_time(self) -> None:
        """没有日期的文件、空文件、只有测量信号的文件。预期：不能放在同一时间轴上的不画并写明；测量文件之间也写空档。参数: 无。返回: None。异常: 断言失败。"""
        self.write('n.asc', asc(None, [(1.5, 1, '200', '02')]))
        self.write('empty.asc', asc('08:00:00.000', []))
        text = self.written('inspect', self.root / 'a.asc', self.root / 'n.asc', self.root / 'empty.asc')[0]
        self.assertNotIn('<svg', text)
        self.assertIn('No chart: fewer than two files have a date and a known start and end', text)
        self.assertEqual([row[4] for row in section_rows(text, 'coverage')[1:]], [''] + ['cannot be compared with the previous volume: no date or no frames'] * 2)
        self.assertIn(['empty.asc', '', '', 'no frames in the file', '', ''], section_rows(text, 'files'))
        self.output.rename(self.root / 'first')
        # 开始时刻相差10秒，各录0.02秒：空档是9.98秒。
        for name, second in (('p.mf4', 0), ('q.mf4', 10)):
            self.write(name, mdf4_file([Track('fast', [0, 20 * MS], [Item('Speed', 'u1', [1, 2])])], start=(1_700_000_000 + second) * 10 ** 9, flags=2))
        text = self.written('inspect', self.root / 'p.mf4', self.root / 'q.mf4', self.root / 'n.asc')[0]
        self.assertEqual([(row[1], row[4]) for row in section_rows(text, 'coverage')[1:]],
                         [('p.mf4', ''), ('q.mf4', 'gap after the previous volume: 9.980 s'), ('n.asc', 'cannot be compared with the previous volume: no date, no records or an unknown end')])
        self.assertIn('Not in the chart, because the file has no date, no records or an unknown end: n.asc', text)
        self.assertEqual(text.count('<rect '), 2)

    def test_special_characters(self) -> None:
        """文件名、列名、组名与通道名里有<、&、引号与中文；两个文件同名。预期：页面正常，名字原样显示；同名的写完整路径。参数: 无。返回: None。异常: 断言失败。"""
        odd = '<b>&"电压\''
        first = self.write("a&'电压.csv", 'time,"<b>&""电压\'"\n0,1\n')
        (self.root / 'sub').mkdir()
        second = self.write("sub/a&'电压.csv", 'time,x\n0,1\n')
        third = self.write('t.mf4', mdf4_file([Track(odd, [0], [Item(odd, 'u1', [1], odd)])]))
        text, page = self.written('inspect', first, second, third)
        self.assertIn([str(first), odd, '1', '1.0', '1.0', '1'], section_rows(text, 'columns'))
        self.assertIn([str(second), 'x', '1', '1.0', '1.0', '1'], section_rows(text, 'columns'))
        self.assertEqual([row[1:3] for row in section_rows(text, 'channels') if row[1] == odd], [[odd, '1'], [odd, odd]])
        self.assertEqual(text.count('<b>'), 0)

    def test_row_limits(self) -> None:
        """每张表最多两行（把上限改小）。预期：报文ID、信号、列各只列两行，下面写明共几行、完整内容在哪里。参数: 无。返回: None。异常: 断言失败。"""
        table = self.write('s.csv', 'time,a,b,c\n0,1,2,3\n')
        with patch.object(inspect_page, 'ID_ROWS', 2):
            text, page = self.written('inspect', self.root / 'a.asc', self.root / 'b.asc', table, '--dbc', self.root / 'x.dbc')
        self.assertEqual([len(section_rows(text, key)) for key in ('ids', 'columns')], [3, 3])
        shown = page_text(page)
        self.assertIn('The JSON output (--format json) has all of them.', shown)
        self.assertEqual(len(re.findall(r'first 2 of 4 rows', shown)), 3, shown[-1500:])

    def test_recorded_time_back_to_nanoseconds(self) -> None:
        """记录时间的文字换算回纳秒。预期：有日期、没日期、1970年以前、纳秒位都与原来的整数相同。参数: 无。返回: None。异常: 断言失败。"""
        for dated, values in ((True, (0, 1, -1, 1_783_094_346_000_000_000, 1_783_094_346_123_456_789, 86_399_999_999_999)), (False, (0, 1, 89 * 10 ** 9, 123_456_789_012))):
            for value in values:
                with self.subTest(dated=dated, value=value):
                    self.assertEqual(recorded_ns(recorded_text(value, dated), dated), value)


if __name__ == '__main__':
    unittest.main()
