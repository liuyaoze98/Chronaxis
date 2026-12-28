"""报文文件转换（FRAME-CONVERT-01/D1—D4）的测试：命令行、转换配置文件与Python函数。

2026-12-15 | [school] liuyaoze。
输入: 沿用test_direct_export_flow的输入构造（两份带日期的小ASC，各8行，间隔0.5秒；或两份小BLF），在临时目录里生成。
真值依据: 转换不分析，写出与同一组文件在分析配置里只导出原帧（写同样的split与name）逐字节相同；截取的段用文件里记录的
    时间手算：两份ASC的日期行分别为03:59:06.250与03:59:16.250，各行时间0、0.5……3.5秒。
覆盖: 默认按源文件分开写出、--merge、默认格式与混合时要--format；--name必填与占位符规则、结果目录已有同名文件时一个也不写；
    截取段的几种写法（文件名@秒数、只写秒数、日期时间、12小时制）、多段要起名、空段报错并列出记录起止、起点不早于终点；
    转换配置文件（含不接受分析内容、不接受DBC、命令行不能重复写）；失败时只删除本次自己的文件；时刻的12/24小时制换算。
"""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest import mock

import test_direct_export_flow as flow

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.can_convert import convert_can_files
from chronaxis.can_convert_ranges import _time_of_day, parse_range
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError


class ConvertTests(unittest.TestCase):
    """命令行与Python函数的转换：写出、命名、截取、配置文件与失败清理。"""

    setUp = flow.DirectExportFlowTests.setUp
    asc_rows = flow.DirectExportFlowTests.asc_rows
    asc = flow.DirectExportFlowTests.asc
    blf = flow.DirectExportFlowTests.blf
    paths = flow.DirectExportFlowTests.paths

    def cli(self, *arguments, text: bool = False) -> tuple:
        """运行一次命令行并截取标准输出与错误输出。参数: arguments: chronaxis can convert之后的参数；
        text (bool): False（默认）时追加--json，让结束摘要成为可解析的一行JSON；True时取默认的文本摘要。
        返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        import io
        from contextlib import redirect_stderr, redirect_stdout
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'convert', *map(str, arguments), *(() if text else ('--json',))])
        return code, out.getvalue(), err.getvalue()

    def exported(self, paths: list, target: str, split: bool, name: str, frame_filter: 'dict | None' = None) -> dict:
        """用分析配置只导出原帧作对照。参数: paths (list): 输入；target (str): 格式；split (bool)；name (str): 名字；
        frame_filter (dict | None): 分析配置outputs.can_frames.filter（CAN-TOOLS-01），None表示不筛选。
        返回: {文件名: 内容bytes}。异常: 运行错误。"""
        raw = dict(config_version=4, dataset=dict(name='ref'), sources=[dict(paths=paths)], signals=[],
                   outputs=dict(can_frames=dict(format=target, split=split, name=name)))
        if frame_filter is not None:
            raw['outputs']['can_frames']['filter'] = frame_filter
        work, output = self.root / f'ref-work-{self.serial}', self.root / f'ref-out-{self.serial}'
        self.serial += 1
        with AnalysisRunner().run(AnalysisPlan.from_dict(raw), work) as result:
            result.write(output)
        files = [item for item in output.rglob('*.' + target)]
        return {item.name: item.read_bytes() for item in files}

    @staticmethod
    def written(folder: Path) -> dict:
        """读结果目录里的报文文件。参数: folder (Path)。返回: {文件名: 内容bytes}（不含转换记录）。异常: I/O错误。"""
        return {item.name: item.read_bytes() for item in folder.iterdir() if item.suffix in ('.asc', '.blf', '.csv')}

    def test_split_merge_and_format(self):
        """默认按源文件分开写出，与分析配置split: true逐字节相同；--merge与split: false相同；BLF输入默认写BLF；
        ASC与BLF混合时要--format。参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        code, out, err = self.cli(*sources, '--name', '{source}', '--output', self.root / 'a')
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertEqual(len(summary['files']), 2)
        self.assertEqual(self.written(self.root / 'a'), self.exported(sources, 'asc', True, '{source}'))
        record = summary['details']
        # 每份ASC 8行都是报文（数据帧、扩展帧、远程帧、错误帧），各写进自己的输出文件。
        self.assertEqual((record['split'], record['format'], [item['frames'] for item in record['outputs']],
                          [item['sources'] for item in record['outputs']]), (True, 'asc', [8, 8], [['a1.asc'], ['a2.asc']]))
        code, out, err = self.cli(*sources, '--merge', '--name', '全程', '--output', self.root / 'b')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.written(self.root / 'b'), self.exported(sources, 'asc', False, '全程'))
        blf = self.paths('blf')
        code, out, err = self.cli(*blf, '--name', '{source}_转', '--output', self.root / 'c')
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.written(self.root / 'c')), ['b1_转.blf', 'b2_转.blf'])
        code, out, err = self.cli(sources[0], blf[0], '--name', '{source}', '--output', self.root / 'd')
        self.assertEqual(code, 2)
        self.assertIn('--format', err)

    def test_names(self):
        """--name必填；多个源文件分开写出必须有{source}；合成一个文件不能用{source}；结果目录已有同名文件时报错且一个也不写。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        for arguments, message in ((('--output', self.root / 'x'), '--name'),
                                   (('--name', '全程', '--output', self.root / 'x'), '{source}'),
                                   (('--merge', '--name', '{source}', '--output', self.root / 'x'), '{source}'),
                                   (('--name', '{source}_{range}', '--output', self.root / 'x'), '{range}')):
            with self.subTest(arguments=arguments):
                code, _, err = self.cli(*sources, *arguments)
                self.assertEqual(code, 2, err)
                self.assertIn(message, err)
        folder = self.root / 'y'
        folder.mkdir()
        (folder / 'a2.asc').write_text('已有', encoding='utf-8')
        code, _, err = self.cli(*sources, '--name', '{source}', '--output', folder)
        self.assertEqual(code, 2)
        self.assertIn('a2.asc', err)
        self.assertEqual(sorted(item.name for item in folder.iterdir()), ['a2.asc'])

    def test_ranges(self):
        """截取：文件名@秒数、只有一个文件时只写秒数、日期时间（24小时制与12小时制）；多段要起名并用{range}；
        空段报错列出记录起止且一个也不写；起点不早于终点在开始前报错。参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        # a2.asc日期行03:59:16.250，行时间1.0、1.5秒的两帧（偶数行通道1，奇数行通道2扩展帧）。
        code, out, err = self.cli(*sources, '--range', 'a2.asc@1~2', '--merge', '--name', '一段', '--output', self.root / 'r1')
        self.assertEqual(code, 0, err)
        lines = (self.root / 'r1' / '一段.asc').read_bytes().split(b'\r\n')[4:-2]
        self.assertEqual([line.split()[0] for line in lines], [b'1.000000', b'1.500000'])
        code, _, err = self.cli(sources[1], '--range', '1~2', '--name', '一段', '--output', self.root / 'r2')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.written(self.root / 'r2'), self.written(self.root / 'r1'))
        for text in ('2026-07-03 03:59:17.250~2026-07-03 03:59:18.250', '2026-07-03 3:59:17.25 am~2026-07-03 3:59:18.25 am'):
            with self.subTest(text=text):
                folder = self.root / ('r3' + str(len(text)))
                code, _, err = self.cli(*sources, '--range', text, '--merge', '--name', '一段', '--output', folder)
                self.assertEqual(code, 0, err)
                self.assertEqual(self.written(folder)['一段.asc'], self.written(self.root / 'r1')['一段.asc'])
        code, _, err = self.cli(*sources, '--range', '甲=a1.asc@0~1', '--range', 'a2.asc@0~1', '--name', '{source}_{range}',
                                '--output', self.root / 'r4')
        self.assertEqual(code, 2)
        self.assertIn('name each one', err)
        code, out, err = self.cli(*sources, '--range', '甲=a1.asc@0~1', '--range', '乙=a2.asc@0~1', '--name', '{source}_{range}',
                                  '--output', self.root / 'r5')
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.written(self.root / 'r5')), ['a1_甲.asc', 'a2_乙.asc'])
        code, _, err = self.cli(*sources, '--range', '2026-07-03 15:59:17~2026-07-03 15:59:18', '--merge', '--name', '下午',
                                '--output', self.root / 'r6')
        self.assertEqual(code, 1)
        self.assertIn('No frames in these ranges', err)
        self.assertIn('2026-07-03 03:59:06.25', err)
        self.assertEqual(list((self.root / 'r6').iterdir()), [])
        code, _, err = self.cli(*sources, '--range', 'a2.asc@2~1', '--merge', '--name', '倒', '--output', self.root / 'r7')
        self.assertEqual(code, 2)
        self.assertIn(' is not earlier than end ', err)
        self.assertFalse((self.root / 'r7').exists())

    def test_configuration_file(self):
        """转换配置文件：sources、outputs.can_frames、ranges；省略split时分开写出；不接受分析内容；没写解码导出与改写时不接受DBC
        （CAN-TOOLS-03/A1起，DBC只用于这两项，报错说明随之改）；命令行不能重复写name。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        config = dict(sources=[dict(paths=sources)], outputs=dict(can_frames=dict(name='{source}_{range}')),
                      ranges=[dict(name='甲', start='a1.asc@0', end='1')])
        path = self.root / '转换.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        code, out, err = self.cli(path, '--output', self.root / 'k1')
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.written(self.root / 'k1')), ['a1_甲.asc'])
        code, _, err = self.cli(path, '--name', 'x', '--output', self.root / 'k2')
        self.assertEqual(code, 2)
        self.assertIn('config file', err)
        for change, message in ((dict(signals=[]), 'chronaxis run'),
                                (dict(sources=[dict(paths=sources, dbc_by_channel={'1': 'x.dbc'})]), 'converting frames needs no DBC')):
            with self.subTest(change=list(change)):
                bad = dict(deepcopy(config), **change)
                path.write_text(json.dumps(bad, ensure_ascii=False), encoding='utf-8')
                code, _, err = self.cli(path, '--output', self.root / 'k3')
                self.assertEqual(code, 2)
                self.assertIn(message, err)

    def test_raw_csv_configuration(self):
        """原始报文CSV（数值时间列）只能用配置文件：省略format时报错；按时间戳截[1, 2)秒，写出第8到15帧，行时间与文件相同。
        输入为test_direct_csv.rows(0, 0.0)：40帧，间隔0.125秒。参数: 无。返回: None。异常: 断言失败。"""
        import test_direct_csv as csvflow
        csv = self.root / 'raw.csv'
        csv.write_text('\n'.join([csvflow.HEAD, *csvflow.rows(0, 0.0)]) + '\n', encoding='utf-8')
        source = dict(source_type='raw_can_csv', paths=[str(csv)], time=dict(unit='s'),
                      reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=deepcopy(csvflow.FIELDS))))
        config = dict(sources=[source], outputs=dict(can_frames=dict(name='一段')), ranges=[dict(start='1', end='2')])
        path = self.root / 'csv.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        code, _, err = self.cli(path, '--output', self.root / 'v1')
        self.assertEqual(code, 2)
        self.assertIn('format', err)
        config['outputs']['can_frames']['format'] = 'asc'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        code, _, err = self.cli(path, '--output', self.root / 'v2')
        self.assertEqual(code, 0, err)
        # 报文行以秒数开头（来源没有日期时不带日期行，行首也不补空格）。
        import re
        lines = [line for line in (self.root / 'v2' / '一段.asc').read_text(encoding='ascii').splitlines()
                 if re.match(r'^\s*\d+\.\d+ ', line)]
        self.assertEqual([line.split()[0] for line in lines], [f'{1 + index * 0.125:.6f}' for index in range(8)])

    def test_text_summary_and_record(self):
        """CAN-TOOLS-01/D1—D2：默认打印给人看的文本摘要，转换记录是文本文件；时间写成日期时间、帧数千位分隔、标签为直白的英文。
        手算：两份ASC日期行03:59:06.250与03:59:16.250，各8行0—3.5秒；只要0x100（每份在0、1、2、3秒）时合成一个文件后首帧03:59:06.250、末帧03:59:19.250，共8帧。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        target = self.root / 'text'
        code, out, err = self.cli(*sources, '--merge', '--name', '全程', '--output', target, '--id', '0x100', text=True)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(lines[0], 'converted      2 source files -> 1 ASC file')
        self.assertIn('  全程.asc  8 frames  2026-07-03 03:59:06.250 ~ 03:59:19.250', lines)
        # VOLUME-JOIN-01起接法写成取值加说明（results.readable_text.MERGE_WORDS）；当时漏改本用例，CHANNEL-MERGE-01回归时补上。
        self.assertIn('file order     merge_by_time (frames sorted by recorded time)', lines)
        self.assertIn('filter         IDs 0x100', lines)
        record = next(target.glob('conversion_record_*.txt'))
        self.assertTrue(any(line.startswith('record         ') and line.endswith(record.name) for line in lines))
        text = record.read_text(encoding='utf-8').splitlines()
        self.assertEqual(text[0], 'Chronaxis conversion record')
        for expected in ('output format  ASC, merged into one file', 'filter         IDs 0x100', '  全程.asc',
                         '    sources    2 files (a1.asc ... a2.asc)', '    frames     8',
                         '    from       2026-07-03 03:59:06.250', '    to         2026-07-03 03:59:19.250',
                         '    date line  2026-07-03 03:59:06.250', '    times      recorded date and time'):
            self.assertIn(expected, text)
        self.assertEqual(sorted(item.suffix for item in target.iterdir()), ['.asc', '.html', '.txt'])  # HTML-REPORT-01起默认另写一份HTML报告。

    def test_filter_options(self):
        """CAN-TOOLS-01/C2：--id、--exclude-id、--channel只写出要的报文，与分析配置写同样filter只导出原帧逐字节相同；
        转换记录记下筛选条件与各文件帧数。手算（每份8行）：通道1的0x100四帧、0x1FF远程帧一帧、错误帧一帧，通道2扩展帧两帧。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        cases = ((('--id', '0x100'), {'ids': ['0x100']}, 8),
                 (('--channel', '2'), {'channels': [2]}, 4),
                 (('--exclude-id', '0x100'), {'exclude_ids': ['0x100']}, 8),
                 (('--id', '0x100-0x1FF', '--exclude-id', '511'), {'ids': ['0x100-0x1FF'], 'exclude_ids': ['0x1FF']}, 8))
        for index, (options, recorded, frames) in enumerate(cases):
            with self.subTest(options=options):
                target = self.root / f'filter-{index}'
                code, out, err = self.cli(*sources, *options, '--merge', '--name', '选出', '--output', target)
                self.assertEqual(code, 0, err)
                record = json.loads(out)['details']
                self.assertEqual((record['filter'], [item['frames'] for item in record['outputs']]), (recorded, [frames]))
                # 记录里的写法（十六进制文字、整数通道）直接就是合法的配置filter。
                self.assertEqual(self.written(target), self.exported(sources, 'asc', False, '选出', recorded))

    def test_filter_errors_and_nothing_left(self):
        """写法不对按参数名与第几项报错（退出码2）；筛选后一帧都没有时报错（退出码1），列出文件里实际有的ID与通道，
        一个文件也不留；用转换配置文件时命令行不能再写--id。参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        code, _, err = self.cli(*sources, '--id', '0x100', '--id', '1FF', '--name', '{source}', '--output', self.root / 'e1')
        self.assertEqual(code, 2)
        self.assertIn('--id[1]', err)
        code, _, err = self.cli(*sources, '--channel', '0', '--name', '{source}', '--output', self.root / 'e2')
        self.assertEqual(code, 2)
        self.assertIn('--channel[0]', err)
        target = self.root / 'e3'
        code, _, err = self.cli(*sources, '--id', '0x7FF', '--channel', '1', '--name', '{source}', '--output', target)
        self.assertEqual(code, 1)
        self.assertIn('No frames match the filter (ID 0x7FF; channel 1) in the whole input', err)
        self.assertIn('Frame IDs in the files: 0x100, 0x1FF, 0x18FF0000, 0x18FF0001 (4 in all); channels: 1, 2', err)
        self.assertEqual(list(target.iterdir()), [])
        config = dict(sources=[dict(paths=sources)], outputs=dict(can_frames=dict(name='{source}', filter=dict(ids=[256]))))
        path = self.root / '筛选.json'
        path.write_text(json.dumps(config, ensure_ascii=False), encoding='utf-8')
        code, out, err = self.cli(path, '--output', self.root / 'e4')
        self.assertEqual(code, 0, err)
        record = json.loads(out)['details']
        self.assertEqual((record['filter'], [item['frames'] for item in record['outputs']]), ({'ids': ['0x100']}, [4, 4]))
        code, _, err = self.cli(path, '--id', '0x100', '--output', self.root / 'e5')
        self.assertEqual(code, 2)
        self.assertIn('--id', err)

    def test_failure_removes_own_files(self):
        """移入第二个文件时失败：已移入的第一个文件与暂存文件夹都删除，用户已有文件不动。参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        folder = self.root / 'f'
        folder.mkdir()
        (folder / '已有.txt').write_text('x', encoding='utf-8')
        from chronaxis.results import platform_files
        original = platform_files.move_no_replace
        calls = []

        def failing(source, target):
            """第二次移动时失败。参数: 同move_no_replace。返回: None。异常: 第二次时OSError。"""
            calls.append(target)
            if len(calls) == 2:
                raise OSError('测试：移动失败')
            original(source, target)

        with mock.patch.object(platform_files, 'move_no_replace', failing):
            with self.assertRaises(OSError):
                convert_can_files(sources, folder, name='{source}')
        self.assertEqual(sorted(item.name for item in folder.iterdir()), ['已有.txt'])

    def test_help(self):
        """--help写明命名占位符、时间写法、文件名@秒数与12/24小时制，并给出例子。参数: 无。返回: None。异常: 断言失败。"""
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as caught:
            main(['can', 'convert', '--help'])
        self.assertEqual(caught.exception.code, 0)
        for text in ('{source}', '{range}', 'FILE@SECONDS', '24-hour', '12-hour', '12:00:00 am', 'chronaxis can convert'):
            self.assertIn(text, out.getvalue())

    def test_time_parsing(self):
        """时刻的12/24小时制与段的写法。参数: 无。返回: None。异常: 断言失败。"""
        hour = 3600 * 10**9
        self.assertEqual(_time_of_day('15:59:10', 'x'), 15 * hour + 59 * 60 * 10**9 + 10 * 10**9)
        self.assertEqual(_time_of_day('3:59:10 pm', 'x'), _time_of_day('15:59:10', 'x'))
        self.assertEqual(_time_of_day('12:00:00 am', 'x'), 0)
        self.assertEqual(_time_of_day('12:00:00 PM', 'x'), 12 * hour)
        self.assertEqual(_time_of_day('04:02:30.5', 'x'), 4 * hour + 150 * 10**9 + 5 * 10**8)
        for text in ('24:00:00', '13:00:00 pm', '0:30:00 am', '04:61:00'):
            with self.subTest(text=text):
                with self.assertRaises(PlanValidationError):
                    _time_of_day(text, 'x')
        request = parse_range('第一段=can_2.asc@8.5~38.5', 'x')
        self.assertEqual((request.name, request.start, request.end), ('第一段', 'can_2.asc@8.5', '38.5'))
        request = parse_range('2026-07-03 04:02:30~', 'x')
        self.assertEqual((request.name, request.start, request.end), (None, '2026-07-03 04:02:30', None))
        for text in ('8.5', '~', 'a/b=1~2', '1~2~3'):
            with self.subTest(text=text):
                with self.assertRaises(PlanValidationError):
                    parse_range(text, 'x')


if __name__ == '__main__':
    unittest.main()
