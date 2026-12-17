"""AI-PROG-01/B2：inspect只读概览ASC/BLF与已解码CSV，计数、时刻、单位与取值范围和手算一致。

2026-12-05 | [school] liuyaoze。合成ASC复刻评测T07的报文形态：0x200含Power（W，系数0.5）与无单位的Dir，
另有丢帧间隔、短帧、DBC未定义的0x7DF、第二通道同ID与一条错误帧；预期值均由下方载荷手算。
BLF使用随包教学数据；CSV在测试内写出。命令行经chronaxis.cli.main进程内调用，核对不写任何文件。
"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest

from workspace_fixtures import TemporaryDirectory

from chronaxis.cli import main
from chronaxis.input_overview import overview, overview_text, parse_dbc_options


ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / 'Docs/Current/examples'
DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Inverter\nBO_ 512 Inv: 3 Inverter\n'
       ' SG_ Power : 0|16@1+ (0.5,0) [0|32767.5] "W" Inverter\n'
       ' SG_ Dir : 16|8@1- (1,0) [-128|127] "" Inverter\n'
       'BO_ 768 Unused: 1 Inverter\n SG_ Flag : 0|8@1+ (1,0) [0|255] "" Inverter\n')
# Power原始值0x03E8=1000→500W、0x01F4=500→250W、0→0W、0x07D0=2000→1000W；Dir依次1、-1、0、1。
# 0.35s的0x200只有1字节，按DBC长度3解码失败；0.4s的0x7DF不在DBC中；通道2另有一帧0x200（Power 8W）。
ASC = ('date Mon Jan 01 08:00:00.000 2024\nbase hex  timestamps absolute\nno internal events logged\n'
       '0.000000 1 200 Rx d 3 E8 03 01\n0.050000 1 200 Rx d 3 F4 01 FF\n0.100000 1 200 Rx d 3 00 00 00\n'
       '0.250000 1 200 Rx d 3 D0 07 01\n0.300000 2 200 Rx d 3 10 00 01\n0.350000 1 200 Rx d 1 05\n'
       '0.400000 1 7DF Rx d 8 02 01 0C 00 00 00 00 00\n0.450000 1 ErrorFrame\n')


def run_cli(*arguments):
    """进程内运行inspect并返回(退出码, 标准输出文本)。参数: 命令行参数。返回: tuple。异常: 原错误。"""
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = main(['inspect', *[str(item) for item in arguments]])
    return code, buffer.getvalue()


class InputOverviewTests(unittest.TestCase):
    """每例在专用工作区写输入；断言目录在命令前后内容相同，证明inspect不写文件。"""

    def setUp(self):
        """写出合成DBC与ASC。参数: 无。返回: None。异常: 写文件失败。"""
        self.temp = TemporaryDirectory(dir=ROOT / 'work')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        (self.folder / 'inverter.dbc').write_text(DBC, encoding='ascii')
        (self.folder / 'inverter.asc').write_text(ASC, encoding='ascii')

    def listing(self):
        """返回工作区文件名与大小，用于核对没有新增或改写文件。"""
        return sorted((path.name, path.stat().st_size) for path in self.folder.iterdir())

    def test_asc_with_dbc_matches_hand_counts(self):
        """全部通道用同一DBC：帧数、首末时刻、间隔、DLC、信号单位与最小/最大值、解码失败与未定义ID均与手算一致。"""
        before = self.listing()
        code, text = run_cli(self.folder / 'inverter.asc', '--dbc', self.folder / 'inverter.dbc', '--format', 'json')
        self.assertEqual(code, 0)
        self.assertEqual(self.listing(), before)
        item, = json.loads(text)['files']
        self.assertEqual((item['format'], item['records'], item['error_frames'], item['remote_frames']), ('asc', 8, 1, 0))
        self.assertEqual((item['date'], item['first_s'], item['last_s']), ('2024-01-01T08:00:00', '0', '0.45'))
        messages = {(m['channel'], m['frame_id']): m for m in item['messages']}
        self.assertEqual(list(messages), [(1, '0x200'), (1, '0x7DF'), (2, '0x200')])
        main_frame = messages[(1, '0x200')]
        self.assertEqual((main_frame['count'], main_frame['first_s'], main_frame['last_s']), (5, '0', '0.35'))
        self.assertEqual((main_frame['min_interval_ms'], main_frame['max_interval_ms'], main_frame['dlc']), (50.0, 150.0, [1, 3]))
        self.assertEqual((main_frame['dbc_message'], main_frame['decode_errors']), ('Inv', 1))
        power, direction = main_frame['signals']
        self.assertEqual((power['unit'], power['unit_missing'], power['scale'], power['decoded'], power['min'], power['max']),
                         ('W', False, 0.5, 4, 0.0, 1000.0))
        self.assertEqual((direction['unit'], direction['unit_missing'], direction['min'], direction['max']), (None, True, -1, 1))
        self.assertIsNone(messages[(1, '0x7DF')]['dbc_message'])
        self.assertEqual(messages[(2, '0x200')]['signals'][0]['max'], 8.0)
        dbc, = item['dbc']
        self.assertEqual((dbc['channel'], dbc['messages_not_in_file']), ('all', ['0x300']))

    def test_channel_specific_dbc_only_decodes_that_channel(self):
        """--dbc 1=… 只解码通道1；通道2的同ID报文只列计数，不给DBC名称或信号。"""
        code, text = run_cli(self.folder / 'inverter.asc', '--dbc', '1=' + str(self.folder / 'inverter.dbc'), '--format', 'json')
        self.assertEqual(code, 0)
        item, = json.loads(text)['files']
        second = next(m for m in item['messages'] if m['channel'] == 2)
        self.assertNotIn('dbc_message', second)
        self.assertNotIn('signals', second)
        self.assertEqual(item['dbc'][0]['channel'], 1)

    def test_without_dbc_lists_frames_only(self):
        """不给DBC时只列帧统计，不出现DBC名称、信号或DBC说明字段。"""
        report = overview([self.folder / 'inverter.asc'])
        item, = report['files']
        self.assertNotIn('dbc', item)
        self.assertTrue(all('signals' not in m and 'dbc_message' not in m for m in item['messages']))
        text = overview_text(report)
        self.assertIn('channel 1 0x200: 5 frames, 0 ~ 0.35 s, period 50.0 ~ 150.0 ms, DLC [1, 3]', text)

    def test_text_marks_missing_unit_and_unknown_message(self):
        """中文文本标出“无单位”、DBC中没有的报文、解码失败帧数和DBC中本文件没有的报文。"""
        code, text = run_cli(self.folder / 'inverter.asc', '--dbc', self.folder / 'inverter.dbc')
        self.assertEqual(code, 0)
        self.assertIn('Dir: no unit, scale/offset 1/0, range -1 ~ 1', text)
        self.assertIn('channel 1 0x7DF (not in the DBC)', text)
        self.assertIn('decode failed for 1 frames', text)
        self.assertIn('DBC (all channels) messages not in this file: 0x300', text)

    def test_blf_reports_file_date_and_time_coordinate(self):
        """随包BLF：日期参照来自文件头，relative时刻沿用文件内时间戳；文本给出坐标说明。"""
        code, text = run_cli(EXAMPLES / 'data/power.blf', '--dbc', EXAMPLES / 'data/power.dbc', '--format', 'json')
        self.assertEqual(code, 0)
        item, = json.loads(text)['files']
        self.assertEqual((item['format'], item['date'], item['first_s']), ('blf', '2023-11-14T22:13:20', '1700000000'))
        self.assertIn('usually seconds since 1970', overview_text(dict(files=[item])))

    def test_csv_columns_and_numeric_ranges(self):
        """已解码CSV：行数、各列非空数、数值列范围；含文字的列不给范围。"""
        (self.folder / 'signals.csv').write_text('time,current,mode\n0,1.5,A\n1,,B\n2,-2,A\n', encoding='utf-8')
        report = overview([self.folder / 'signals.csv'])
        item, = report['files']
        self.assertEqual(item['rows'], 3)
        columns = {column['name']: column for column in item['columns']}
        self.assertEqual((columns['current']['non_empty'], columns['current']['min'], columns['current']['max']), (2, -2.0, 1.5))
        self.assertEqual((columns['mode']['numeric'], columns['mode']['min']), (False, None))

    def test_failed_file_is_reported_and_others_continue(self):
        """缺失文件与不支持的扩展名逐个记录原因，其他文件照常概览，退出码为1。"""
        (self.folder / 'notes.md').write_text('x', encoding='utf-8')
        code, text = run_cli(self.folder / 'missing.asc', self.folder / 'notes.md', self.folder / 'inverter.asc', '--format', 'json')
        self.assertEqual(code, 1)
        missing, notes, good = json.loads(text)['files']
        self.assertIn('FileNotFoundError', missing['error'])
        self.assertIn('only .asc', notes['error'])
        self.assertEqual(good['records'], 8)

    def test_frame_types_channels_and_recorded_span(self):
        """CAN-TOOLS-01/B1：帧型计数四类相加等于记录数，各通道含错误帧；记录起止为日期行加每行秒数。
        手算：通道1有0x200四帧、短帧一帧、0x7DF一帧、错误帧一帧，共7；通道2一帧；首条0.000、末条0.450。"""
        item, = overview([self.folder / 'inverter.asc'])['files']
        self.assertEqual((item['data_frames'], item['fd_frames'], item['remote_frames'], item['error_frames'],
                          item['extended_frames']), (7, 0, 0, 1, 0))
        self.assertEqual(item['channels'], [dict(channel=1, frames=7), dict(channel=2, frames=1)])
        self.assertEqual(item['recorded'], dict(start='2024-01-01 08:00:00.000', end='2024-01-01 08:00:00.450', dated=True))
        text = overview_text(dict(files=[item]))
        self.assertIn('ASC, 8 records: data frames 7, CAN FD 0, remote 0, error 1; extended 0', text)
        self.assertIn('Recorded time: 2024-01-01 08:00:00.000 ~ 08:00:00.450', text)
        self.assertIn('Channels: channel 1: 7 frames, channel 2: 1 frames', text)

    def test_undated_file_reports_line_seconds(self):
        """没有日期的ASC：记录起止写每行开头的秒数（至少三位小数），不写日期。"""
        (self.folder / 'nodate.asc').write_text('base hex  timestamps absolute\n1.5 1 200 Rx d 1 00\n2.25 1 200 Rx d 1 01\n',
                                                encoding='ascii')
        item, = overview([self.folder / 'nodate.asc'])['files']
        self.assertEqual(item['recorded'], dict(start='1.500', end='2.250', dated=False))
        self.assertIn('Recorded time: 1.500 ~ 2.250 s (the file has no date; these are the seconds at the start of each line)', overview_text(dict(files=[item])))

    def write_volume(self, name, date_second, line_times):
        """写一卷带日期的ASC。参数: name文件名；date_second日期行的秒（08:00:xx）；line_times各帧行时间（秒）。
        返回: Path。异常: 写文件失败。"""
        head = f'date Mon Jan 01 08:00:{date_second:02d}.000 2024\nbase hex  timestamps absolute\nno internal events logged\n'
        body = ''.join(f'{value:.6f} 1 100 Rx d 1 00\n' for value in line_times)
        path = self.folder / name
        path.write_text(head + body, encoding='ascii')
        return path

    def test_volumes_report_overlap_gap_and_default_merge(self):
        """通配符按自然序展开（vol_2在vol_10前）；相邻两卷按记录时间比较；没写file_merge时与运行开始相同按merge_by_time，
        另给move_to_follow的平移量（VOLUME-JOIN-01）。
        手算：vol_1记录到08:00:00.900；vol_2日期08:00:01、首行0.000→相隔0.1秒，末行0.500→08:00:01.500；
        vol_10日期08:00:01、首行0.300→08:00:01.300，比上一卷末条早0.2秒（交叠）。三卷都有日期，各卷按日期补偏移后按时间排。
        move_to_follow：vol_2第一帧排在vol_1最后一帧之后1微秒，挪−0.099999秒，末帧变成08:00:01.400001；
        vol_10挪+0.100002秒。"""
        self.write_volume('vol_1.asc', 0, [0.0, 0.5, 0.9])
        self.write_volume('vol_2.asc', 1, [0.0, 0.5])
        self.write_volume('vol_10.asc', 1, [0.3, 0.8])
        before = self.listing()
        code, text = run_cli(self.folder / 'vol_*.asc', '--format', 'json')
        self.assertEqual(code, 0)
        self.assertEqual(self.listing(), before)
        report = json.loads(text)
        self.assertEqual([Path(item['path']).name for item in report['files']], ['vol_1.asc', 'vol_2.asc', 'vol_10.asc'])
        volumes = report['volumes']
        self.assertEqual([entry['after_previous_s'] for entry in volumes['files']], [None, '0.1', '-0.2'])
        self.assertEqual((volumes['file_merge'], volumes['error']), ('merge_by_time', None))
        self.assertTrue(any('joined by the date of the first file' in note for note in volumes['notes']))
        self.assertEqual([entry['move_to_follow_s'] for entry in volumes['files']], ['0', '-0.099999', '0.100002'])
        self.assertIsNone(volumes['move_to_follow']['error'])
        code, text = run_cli(self.folder / 'vol_*.asc')
        self.assertIn('2  vol_2.asc (gap after the previous volume: 0.100 s)', text)
        self.assertIn('3  vol_10.asc (overlaps the previous volume by 0.200 s)', text)
        self.assertIn('     2024-01-01 08:00:01.300 ~ 08:00:01.800', text)
        self.assertIn('Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).', text)
        self.assertIn('  2  vol_2.asc  -0.099999 s', text)
        self.assertIn('  3  vol_10.asc  +0.100002 s', text)
        self.assertIn('Warning: vol_2.asc was moved earlier by 0.099999 s.', text)

    def test_volumes_without_date_cannot_be_compared(self):
        """有一卷没有日期：与上一卷无法比较；没写file_merge时与运行开始相同按先后读并说明；move_to_follow照样平移并提醒。"""
        self.write_volume('vol_1.asc', 0, [0.0, 0.5])
        (self.folder / 'vol_2.asc').write_text('base hex  timestamps absolute\n0.1 1 100 Rx d 1 00\n', encoding='ascii')
        report = overview([self.folder / 'vol_1.asc', self.folder / 'vol_2.asc'])
        volumes = report['volumes']
        self.assertEqual([entry['after_previous_s'] for entry in volumes['files']], [None, None])
        self.assertEqual((volumes['file_merge'], volumes['error']), ('strict_validation', None))
        self.assertTrue(any('some ASC files have no date' in note for note in volumes['notes']))
        self.assertEqual([entry['move_to_follow_s'] for entry in volumes['files']], ['0', '0.400001'])
        self.assertTrue(any('vol_2.asc has no date' in note for note in volumes['move_to_follow']['notes']))
        text = overview_text(report)
        self.assertIn('2  vol_2.asc (cannot be compared with the previous volume: no date or no frames)', text)
        self.assertIn('Without file_merge, chronaxis run and can convert use strict_validation (one file after another).', text)

    def test_blf_overlap_over_one_second_warns(self):
        """两份BLF交叠2.4秒：没写file_merge时照样按时间排，只写警告（VOLUME-JOIN-01不再报错）；move_to_follow挪2.4秒多，
        超过1秒也写警告。每份9.9秒，交叠不到较短一份的一半，仍当分卷看（交叠超过一半时当作同时录制，见test_channel_map）。"""
        import can
        for name, start in (('a.blf', 1_700_000_000.0), ('b.blf', 1_700_000_007.5)):
            writer = can.BLFWriter(self.folder / name)
            try:
                for k in range(100):
                    writer.on_message_received(can.Message(timestamp=start + k * 0.1, arbitration_id=0x100,
                                                           is_extended_id=False, channel=0, data=b'\x01'))
            finally:
                writer.stop()
        report = overview([self.folder / 'a.blf', self.folder / 'b.blf'])
        volumes = report['volumes']
        self.assertEqual((volumes['file_merge'], volumes['error']), ('merge_by_time', None))
        self.assertTrue(any('b.blf overlaps the previous file by 2.4 s' in note for note in volumes['notes']))
        # python-can以浮点秒写时间戳，1.7e9附近有约0.2微秒的舍入，按1微秒比较。
        self.assertAlmostEqual(float(volumes['files'][1]['after_previous_s']), -2.4, delta=1e-6)
        self.assertAlmostEqual(float(volumes['files'][1]['move_to_follow_s']), 2.400001, delta=1e-6)
        self.assertTrue(any('more than 1 s' in note for note in volumes['move_to_follow']['notes']))
        self.assertIn('Warning: b.blf overlaps the previous file by 2.4 s', overview_text(report))

    def test_directory_and_unmatched_wildcard(self):
        """目录只取ASC/BLF（不取同目录的DBC与CSV）；没有匹配的通配符逐项记录原因，退出码为1。"""
        (self.folder / 'signals.csv').write_text('time,x\n0,1\n', encoding='utf-8')
        report = overview([self.folder, self.folder / 'none_*.blf'])
        names = [Path(item['path']).name for item in report['files']]
        self.assertEqual(names, ['inverter.asc', 'none_*.blf'])
        self.assertIn('no input file matches', report['files'][1]['error'])
        code, _ = run_cli(self.folder / 'none_*.blf')
        self.assertEqual(code, 1)

    def test_dbc_option_forms(self):
        """--dbc接受“路径”（全部通道，含盘符路径）与“通道=路径”；坏通道与重复通道报错。"""
        parsed = parse_dbc_options(['D:\\data\\a.dbc', '2=b.dbc'])
        self.assertEqual(set(parsed), {None, 2})
        with self.assertRaises(ValueError):
            parse_dbc_options(['x=b.dbc'])
        with self.assertRaises(ValueError):
            parse_dbc_options(['1=a.dbc', '1=b.dbc'])


if __name__ == '__main__':
    unittest.main()
