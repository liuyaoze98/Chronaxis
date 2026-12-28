"""can convert的HTML报告（HTML-REPORT-01/B1）。

2026-12-28 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（22帧，逐帧说明见该模块），每个用例现写一份。
输出: 对结果文件夹、屏幕文字与页面内容的断言；各命令共同的规则由report_command_case给出。
预期依据: 截取与筛选的帧数按a.asc里各帧的时间与ID手数（见各用例说明）；改写与校正的计数已有test_convert_edits等核对，
    这里只核对它们都写进了页面。
"""

import json
from pathlib import Path
import unittest

import frame_edit_data as data
from report_command_case import CommandReportTests, numbers_missing, section_rows

from chronaxis.can_convert import convert_can_files
from chronaxis.report.common import command_text, size_text

PV = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}
MODE = {'frame_id': '0x1E5', 'signal': 'Mode'}
SPEED = {'frame_id': '0x2AE', 'signal': 'VehSpd'}


class ConvertReportTests(CommandReportTests, unittest.TestCase):
    """有筛选、两段截取、三条改写与一项写错了算法的校正的一次转换，加上几种特别的情况。"""

    task = 'can convert'  # 任务类型。
    record_prefix = 'conversion_record_'  # 转换记录的文件名开头。
    report_prefix = 'conversion_report_'  # 报告的文件名开头，照方案第四节的表。
    page_module = 'chronaxis.report.convert_page'  # 写页面的模块。
    record_function = 'chronaxis.can_convert.record_text'  # 排转换记录文字的函数。

    def prepare(self) -> None:
        """写DBC、ASC与转换配置。参数: 无。返回: None。异常: OSError。"""
        data.write_files(self.root)
        self.config = self.write_config('convert.json', ranges=[dict(name='早', start='a.asc@0', end='a.asc@1.5'),
                                                                dict(name='late', start='a.asc@1.5', end='a.asc@3.6')],
            name='out_{range}', filter=dict(ids=['0x1E5', '0x2AE']), fix_counter_checksum=True,
            edits=[dict(field=PV, points=[[0, 350], [3, 351]], connect='linear'), dict(field=MODE, value='Charging'), dict(field=SPEED, value=40)],
            protection=[dict(frame_id='0x2AE', counter='VCU_Counter', checksum='VCU_Checksum', algorithm='xor')])

    def write_config(self, file_name: str, *, paths: object = 'a.asc', ranges: 'list | None' = None, source: 'dict | None' = None, **frames: object) -> Path:
        """写一份转换配置。

        参数: file_name (str): 配置文件名；paths (object): 来源的paths；ranges (list | None): 截取的时间段，None表示不写；
            source (dict | None): 并进来源的其余项；frames (object): outputs.can_frames的各项。
        返回: 配置文件路径。异常: OSError。
        """
        entry = dict({'paths': paths, 'dbc_by_channel': {'1': 'accept.dbc'}} if 'edits' in frames else {'paths': paths}, **(source or {}))
        config = dict(sources=[entry], outputs=dict(can_frames=frames), **(dict(ranges=ranges) if ranges else {}))
        path = self.root / file_name
        path.write_text(json.dumps(config), encoding='utf-8')
        return path

    def arguments(self) -> list:
        """见基类：运行prepare写的配置。参数: 无。返回: 参数列表。异常: 无。"""
        return ['can', 'convert', self.config]

    def failing(self) -> list:
        """见基类：筛选后一帧都没有，读完才知道。参数: 无。返回: 参数列表。异常: 无。"""
        return ['can', 'convert', self.root / 'a.asc', '--name', 'x', '--id', '0x7FF']

    def call(self, **options: object) -> 'ConvertResult':
        """见基类。参数: options (object): 另给的参数。返回: ConvertResult。异常: 运行错误。"""
        return convert_can_files(self.config, self.output, **options)

    def test_ranges_filter_edits_and_corrections(self) -> None:
        """a.asc在1.5秒前后各有11帧，其中0x1E5与0x2AE各有6帧、7帧（两段都含起点、不含终点）。预期：筛选前后的帧数按段写出；
        每条改写一行，各种计数、取整误差、写入值范围、首末时刻、未校正的说明都在自己的列里；写错算法的校正有醒目提示。
        参数: 无。返回: None。异常: 断言失败。"""
        self.succeed()
        text, page = self.report()
        self.assertEqual(page.text_in('h2'), ['Run', 'Input files', 'Settings', 'Time ranges', 'Filter', 'Edits', 'Counters and checksums', 'Output files', 'Run record'])
        self.assertEqual(section_rows(text, 'ranges')[1:], [['早', 'a.asc@0', 'a.asc@1.5', '6'], ['late', 'a.asc@1.5', 'a.asc@3.6', '7']])
        self.assertEqual(section_rows(text, 'filter')[1:], [['早', '11', '6'], ['late', '11', '7']])
        head, first, second, third = section_rows(text, 'edits')
        self.assertEqual(head, ['edit', 'frames hit', 'changed', 'already set', 'other counts', 'max rounding', 'values written', 'first change', 'last change', 'note'])
        note = 'not corrected (not in protection): BMS_Status (0x1E5) on channel 1'
        self.assertEqual(first[1:], ['5', '4', '0', 'outside table: 1', '0.0333333 V (0.333333 code)', '350 V to 351 V',
                                     '2026-07-03 15:59:06.000', '2026-07-03 15:59:09.000', note])
        self.assertEqual(second[1:], ['5', '3', '1', 'too short: 1', '', '', '2026-07-03 15:59:06.000', '2026-07-03 15:59:09.000', note])
        self.assertEqual(third[1:], ['7', '7', '0', '', '', '', '2026-07-03 15:59:06.250', '2026-07-03 15:59:09.250', ''])
        self.assertTrue(third[0].startswith('edit 3: VehSpd in VCU1 (0x2AE) of accept.dbc'))
        protection = section_rows(text, 'protection')[1]
        self.assertEqual(protection[1:], ['recalculated in 7 frames', 'renumbered in 0 frames', '7 of 7 checksums do not match the algorithm, 0 counter gaps'])
        self.assertIn('<span class="state warning">in the original file 7 of 7 frames of VCU1', text)
        # 输出文件表：大小照实际文件，另有出自哪个文件、哪一段、日期行与时间依据。
        head, *rows = section_rows(text, 'outputs')
        self.assertEqual(head, ['file', 'size', 'contents', 'from', 'to', 'sources', 'range', 'date line', 'times'])
        self.assertEqual(rows[0], ['out_早.asc', f"{(self.output / 'out_早.asc').stat().st_size} bytes", '6 frames', '2026-07-03 15:59:06.000', '2026-07-03 15:59:07.250',
                                   'a.asc', '早', '2026-07-03 15:59:06.000', 'recorded date and time'])
        # 运行与输入：配置文件的完整路径、DBC、格式与大小；转换这一版不写输入的帧数与首末时间。
        self.assertIn(str(self.config), page.text_in('td'))
        self.assertIn('channel 1: ' + str(self.root / 'accept.dbc'), page.text_in('td'))
        self.assertEqual(section_rows(text, 'inputs'), [['no.', 'file', 'format', 'size'], ['1', str(self.root / 'a.asc'), 'ASC', size_text((self.root / 'a.asc').stat().st_size)]])

    def test_filter_without_ranges(self) -> None:
        """不截取时按整个输入数：22帧里通道2只有1帧。预期：筛选前22、筛选后1；没有“时间段”一块；只截一段时写明是这一段里的帧数（1.5秒前11帧），
        同样内容的BLF数出来相同。参数: 无。返回: None。异常: 断言失败。"""
        code, _, err = self.cli('can', 'convert', self.root / 'a.asc', '--name', 'x', '--channel', '2', '--output', self.output)
        self.assertEqual(code, 0, err)
        page = self.report()[1]
        self.assertNotIn('Time ranges', page.text_in('h2'))
        values = page.text_in('td')
        self.assertEqual(values[values.index('22'):][:2], ['22', '1'])
        self.assertIn('frames before', page.text_in('th'))
        self.set_aside('first')
        code, _, err = self.cli('can', 'convert', self.root / 'a.asc', '--name', 'b', '--format', 'blf', '--output', self.root)
        self.assertEqual(code, 0, err)
        for name in ('a.asc', 'b.blf'):
            code, _, err = self.cli('can', 'convert', self.root / name, '--name', 'x', '--channel', '2', '--range', '~1.5', '--output', self.output)
            self.assertEqual(code, 0, err)
            page = self.report()[1]
            self.assertIn('frames before in the time range', page.text_in('th'))
            values = page.text_in('td')
            self.assertEqual(values[values.index('11'):][:2], ['11', '1'], name)
            self.assertIn('no limit', values)
            self.set_aside(name + ' done')

    def test_several_files_with_options(self) -> None:
        """两个文件合成一路再按帧数切开，另写了通道改号与时间挪动。预期：设置里各有一行；提示一块有挪动与交叠的说明；
        每份的来源写成“2 files (...)”，与转换记录相同；没有起名的段不出现range列。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'b.asc').write_text(data.ASC_TEXT.replace(' 2  1E5', ' 1  1E5'), encoding='ascii')
        code, _, err = self.cli('can', 'convert', self.root / 'a.asc', self.root / 'b.asc', '--name', 'all_{piece}', '--merge', '--piece-frames', '30',
                                '--channel-map', 'b.asc=3', '--time-shift', 'b.asc=0.05s', '--output', self.output)
        self.assertEqual(code, 0, err)
        text, page = self.report()
        for value in ('b.asc: all frames -> channel 3', 'b.asc: +0.050000 s', 'every 30 frames', 'ASC, merged into one file'):
            self.assertIn(value, page.text_in('td'))
        rows = section_rows(text, 'outputs')
        self.assertNotIn('range', rows[0])
        self.assertEqual([(row[2], row[5]) for row in rows[1:]], [('30 frames', '2 files (a.asc ... b.asc)'), ('14 frames', '2 files (a.asc ... b.asc)')])
        self.assertIn('Notes', page.text_in('h2'))
        self.assertEqual(numbers_missing(self.only('conversion_record_*.txt').read_text(encoding='utf-8'), page), [])

    def test_blf_and_nasty_names(self) -> None:
        """文件名带&、单引号与中文，改写用的取值文字带标签与引号，写成BLF。预期：页面正常、文字照原样显示；BLF没有日期行一列；
        输入表的格式写BLF；链接指得到文件。参数: 无。返回: None。异常: 断言失败。"""
        label = '<b>"开" & \'x\'</b>'
        name = "电流 & it's #1"
        code, _, err = self.cli('can', 'convert', self.root / 'a.asc', '--name', name, '--format', 'blf', '--output', self.root / 'blf', '--no-report')
        self.assertEqual(code, 0, err)
        config = self.write_config('nasty.json', paths=f'blf/{name}.blf', name='out & 1', format='blf',
                                   edits=[dict(field=dict(channel=1, frame_id='0x7E8', bits=dict(byte=4, byte_count=1)), choices=[[3, label]], value=label)])
        code, _, err = self.cli('can', 'convert', config, '--output', self.output)
        self.assertEqual(code, 0, err)
        text, page = self.report()
        self.assertTrue(any(label in cell for cell in page.text_in('td')))
        self.assertEqual(section_rows(text, 'inputs')[1][1:3], [str(self.root / 'blf' / (name + '.blf')), 'BLF'])
        self.assertNotIn('date line', section_rows(text, 'outputs')[0])
        self.assertIn('<a href="out%20%26%201.blf">out &amp; 1.blf</a>', text)

    def test_command_text(self) -> None:
        """写回命令行：普通参数照抄，含空格、花括号、空文字的加双引号，里面的双引号加反斜杠。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(command_text(['can', 'convert', 'C:/data/电流_1.blf', '--name', '{source}_x', '--range', '甲=1~2', 'a b', '', 'say "hi"']),
                         'chronaxis can convert C:/data/电流_1.blf --name "{source}_x" --range 甲=1~2 "a b" "" "say \\"hi\\""')


if __name__ == '__main__':
    unittest.main()
