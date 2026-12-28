"""can decode的HTML报告（HTML-REPORT-01/B2）。

2026-12-28 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（22帧，逐帧说明见该模块），每个用例现写一份；报文很多的例子另造DBC。
输出: 对结果文件夹、屏幕文字与页面内容的断言；各命令共同的规则由report_command_case给出。
预期依据: 帧数与取值次数按a.asc里各帧手数（见各用例说明）；表的内容已有test_decoded_csv、test_decoded_mf4核对，这里只核对它们都写进了页面。
"""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import frame_edit_data as data
from report_command_case import CommandReportTests, numbers_missing, section_rows

from chronaxis.can_decode import decode_can_files
from chronaxis.report.common import size_text

BITS = dict(byte=4, byte_count=2, byte_order='big_endian', factor=0.1, offset=-40)  # 0x7E8里的位段。


class DecodeReportTests(CommandReportTests, unittest.TestCase):
    """导出全部报文的一次解码（各种跳过的帧都有），加上MF4、分成几个文件、信号太多与特别的名称。"""

    task = 'can decode'  # 任务类型。
    record_prefix = 'decode_record_'  # 解码记录的文件名开头。
    report_prefix = 'decode_report_'  # 报告的文件名开头，照方案第四节的表。
    page_module = 'chronaxis.report.decode_page'  # 写页面的模块。
    record_function = 'chronaxis.can_decode.record_text'  # 排解码记录文字的函数。

    def prepare(self) -> None:
        """写DBC、ASC与解码配置。参数: 无。返回: None。异常: OSError。"""
        data.write_files(self.root)
        self.config = self.write_config('decode.json', ranges=[dict(start='a.asc@0', end='a.asc@3.6')])

    def write_config(self, file_name: str, output: str = 'decoded_csv', *, dbc: 'str | None' = 'accept.dbc', paths: object = 'a.asc',
                     ranges: 'list | None' = None, **decoded: object) -> Path:
        """写一份解码配置。

        参数: file_name (str): 配置文件名；output (str): decoded_csv或decoded_mf4；dbc (str | None): 通道1的DBC，None表示不写；
            paths (object): 来源的paths；ranges (list | None): 截取的时间段，None表示不写；decoded (object): 输出里除名字以外的各项，名字固定为all。
        返回: 配置文件路径。异常: OSError。
        """
        source = {'paths': paths, **({'dbc_by_channel': {'1': dbc}} if dbc else {})}
        config = dict(sources=[source], outputs={output: {'name': 'all', **decoded}}, **(dict(ranges=ranges) if ranges else {}))
        path = self.root / file_name
        path.write_text(json.dumps(config), encoding='utf-8')
        return path

    def arguments(self) -> list:
        """见基类：运行prepare写的配置。参数: 无。返回: 参数列表。异常: 无。"""
        return ['can', 'decode', self.config]

    def failing(self) -> list:
        """见基类：截取的时间段里没有帧，读完才知道。参数: 无。返回: 参数列表。异常: OSError。"""
        return ['can', 'decode', self.write_config('empty.json', ranges=[dict(start='a.asc@100', end='a.asc@200')])]

    def call(self, **options: object) -> 'DecodeResult':
        """见基类。参数: options (object): 另给的参数。返回: DecodeResult。异常: 运行错误。"""
        return decode_can_files(self.config, self.output, **options)

    def decode(self, config: Path) -> tuple:
        """运行一份配置并读报告。参数: config (Path): 配置文件。返回: (页面文字, ParsedPage)。异常: 断言失败。"""
        code, _, err = self.cli('can', 'decode', config, '--output', self.output)
        self.assertEqual(code, 0, err)
        return self.report()

    def test_frames_signals_and_tables(self) -> None:
        """22帧：0x700一帧、0x7E8两帧不在DBC里，通道2的一帧没有DBC，其余18帧解出；3.5秒的0x1E5只有4个字节；3.1秒的0x3E8页号2不在DBC里。
        PackVoltage在五帧里都有值，Mode（第4字节）只有四帧。预期：这些数与各信号的报文、ID、单位都在表里；DBC写明通道；输出文件表含说明表。
        参数: 无。返回: None。异常: 断言失败。"""
        self.succeed()
        text, page = self.report()
        self.assertEqual(page.text_in('h2'), ['Run', 'Input files', 'Settings', 'Frames', 'Signals', 'Output files', 'Run record'])
        values = page.text_in('td')
        for value in ('3 frames of messages not in the DBC', '1 frame on channels without a DBC', 'channel 1: ' + str(self.root / 'accept.dbc'),
                      'a.asc@0 ~ a.asc@3.6', '14 (0 without values)', '2026-07-03 15:59:06.000'):
            self.assertIn(value, values)
        self.assertEqual(values[values.index('22'):][:2], ['22', '18'])
        self.assertEqual(section_rows(text, 'frames'), [['why', 'message', 'frames'], ['not in the DBC', '0x700 on channel 1', '1'],
            ['not in the DBC', '0x7E8 on channel 1', '2'], ['shorter than the DBC', 'BMS_Status', '1'],
            ['multiplexer page not in the DBC', 'MuxMsg', '1']])
        rows = section_rows(text, 'signals')
        self.assertEqual(rows[0], ['signal', 'message', 'ID', 'channel', 'DBC', 'unit', 'values'])
        self.assertEqual(rows[1], ['PackVoltage', 'BMS_Status', '0x1E5', '1', 'accept.dbc', 'V', '5'])
        self.assertIn(['Mode', 'BMS_Status', '0x1E5', '1', 'accept.dbc', '', '4'], rows)
        self.assertEqual(len(rows), 15)
        head, table, listing = section_rows(text, 'outputs')
        self.assertEqual(head, ['file', 'size', 'contents', 'from', 'to', 'columns', 'bytes'])
        size = (self.output / 'all.csv').stat().st_size
        self.assertEqual(table, ['all.csv', size_text(size), '7 rows', '2026-07-03 15:59:06.000', '2026-07-03 15:59:09.500', '28', f'{size:,}'])
        self.assertEqual(listing[0::2], ['all_signals.csv', '14 rows', '', f"{(self.output / 'all_signals.csv').stat().st_size:,}"])

    def test_mf4(self) -> None:
        """写成MF4，选了两个报文、又把其中一个的帧筛掉。预期：输出文件表写组数与记录数（1个报文1组，5帧），没有说明表与暂存；没取到值的信号在信号表里写no values；
        解码记录里的每个数页面上都有，只有没取到值的信号的表头F32(1,FloatMsg,accept.dbc)在页面上分在几格里。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.decode(self.write_config('mf4.json', 'decoded_mf4', dbc='accept.dbc', messages=['0x1E5', '0x3E9'], filter=dict(exclude_ids=['0x3E9'])))
        head, table = section_rows(text, 'outputs')
        self.assertEqual(head[-2:], ['groups', 'bytes'])
        self.assertEqual((table[0], table[2], table[-2]), ('all.mf4', '5 records', '1'))
        self.assertIn(['F32', 'FloatMsg', '0x3E9', '1', 'accept.dbc', '', 'no values'], section_rows(text, 'signals'))
        self.assertIn('raw codes with their conversion', page.text_in('td'))
        self.assertNotIn('temporary', page.text_in('th'))
        self.assertEqual(numbers_missing(self.only('decode_record_*.txt').read_text(encoding='utf-8'), page), ['1,FloatMsg,accept.dbc'])

    def test_split_tables(self) -> None:
        """把一个文件的行数上限调成4。预期：每个数值表一行，信号表多一列写在哪些文件里，设置里写分文件的原因。参数: 无。返回: None。异常: 断言失败。"""
        with patch('chronaxis.results.decoded_csv.EXCEL_ROWS', 4):
            text, page = self.decode(self.config)
        self.assertEqual([row[0] for row in section_rows(text, 'outputs')[1:]], ['all_p1.csv', 'all_p2.csv', 'all_signals.csv'])
        head, first = section_rows(text, 'signals')[:2]
        self.assertEqual((head[-1], first[-1]), ('file', 'all_p1.csv | all_p2.csv'))
        self.assertIn('split', page.text_in('th'))
        self.assertEqual(numbers_missing(self.only('decode_record_*.txt').read_text(encoding='utf-8'), page), [])

    def test_more_signals_than_the_limit(self) -> None:
        """2100个信号（35个报文各60个1位信号），每个报文一帧。预期：信号表只列前2000个，写明一共2,100个，完整内容指向说明表；说明表里一个不少。
        参数: 无。返回: None。异常: 断言失败。"""
        messages = [f'BO_ {256 + k} M{k}: 8 ECU\n' + ''.join(f' SG_ S{k}_{bit} : {bit}|1@1+ (1,0) [0|1] "" Vector__XXX\n' for bit in range(60)) for k in range(35)]
        (self.root / 'many.dbc').write_text('VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: ECU\n\n' + '\n'.join(messages), encoding='ascii')
        head, tail = data.ASC_TEXT.split('   0.000000')[0], 'End TriggerBlock\n'
        frames = ''.join(f'   {k / 100:.6f} 1  {256 + k:X}             Rx   d 8 00 00 00 00 00 00 00 00\n' for k in range(35))
        (self.root / 'many.asc').write_text(head + frames + tail, encoding='ascii')
        text, page = self.decode(self.write_config('many.json', dbc='many.dbc', paths='many.asc'))
        rows = section_rows(text, 'signals')
        self.assertEqual((len(rows), rows[-1][0]), (2001, 'S33_19'))
        self.assertIn('<p class="more">Only the first 2,000 of 2,100 rows are listed. All rows: <a href="all_signals.csv">all_signals.csv</a></p>', text)
        self.assertEqual(len((self.output / 'all_signals.csv').read_text(encoding='utf-8-sig').splitlines()), 2101)

    def test_nasty_names(self) -> None:
        """DBC里的单位、位段信号的单位带标签和引号，文件名带&、单引号与中文。预期：页面正常，文字照原样显示；位段信号没有报文名。
        参数: 无。返回: None。异常: 断言失败。"""
        unit = "<b>V & 'x'"
        dbc = "电池 & it's.dbc"
        (self.root / dbc).write_text(data.DBC_TEXT.replace('"V"', f'"{unit}"'), encoding='ascii')
        (self.root / "a & 'b' 电流.asc").write_text(data.ASC_TEXT, encoding='ascii')
        config = self.write_config('nasty.json', dbc=dbc, paths="a & 'b' 电流.asc",
                                   signals=[dict(frame_id='0x1E5', signal='PackVoltage'), dict(name='temp', frame_id='0x7E8', unit='"度"', bits=BITS)])
        text, page = self.decode(config)
        self.assertEqual(section_rows(text, 'signals')[1:], [['PackVoltage', 'BMS_Status', '0x1E5', '1', dbc, unit, '5'], ['temp', '', '0x7E8', '1', 'bits', '"度"', '2']])
        self.assertIn('channel 1: ' + str(self.root / dbc), page.text_in('td'))
        self.assertIn(str(self.root / "a & 'b' 电流.asc"), page.text_in('td'))


if __name__ == '__main__':
    unittest.main()
