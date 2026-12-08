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
        self.assertIn('通道1 0x200：5帧，0 ~ 0.35 s，间隔 50.0 ~ 150.0 ms，DLC [1, 3]', text)

    def test_text_marks_missing_unit_and_unknown_message(self):
        """中文文本标出“无单位”、DBC中没有的报文、解码失败帧数和DBC中本文件没有的报文。"""
        code, text = run_cli(self.folder / 'inverter.asc', '--dbc', self.folder / 'inverter.dbc')
        self.assertEqual(code, 0)
        self.assertIn('Dir：无单位，系数1/0，范围 -1 ~ 1', text)
        self.assertIn('通道1 0x7DF （DBC中没有）', text)
        self.assertIn('解码失败1帧', text)
        self.assertIn('DBC（全部通道）中本文件没有的报文：0x300', text)

    def test_blf_reports_file_date_and_time_coordinate(self):
        """随包BLF：日期参照来自文件头，relative时刻沿用文件内时间戳；文本给出坐标说明。"""
        code, text = run_cli(EXAMPLES / 'data/power.blf', '--dbc', EXAMPLES / 'data/power.dbc', '--format', 'json')
        self.assertEqual(code, 0)
        item, = json.loads(text)['files']
        self.assertEqual((item['format'], item['date'], item['first_s']), ('blf', '2023-11-14T22:13:20', '1700000000'))
        self.assertIn('通常是从1970年起计的秒数', overview_text(dict(files=[item])))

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
        self.assertIn('只支持', notes['error'])
        self.assertEqual(good['records'], 8)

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
