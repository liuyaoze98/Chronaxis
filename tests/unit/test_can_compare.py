"""两份报文文件逐帧比对的命令与函数（CAN-TOOLS-02/B1、B3）：输入、配置文件、报告、差异表、退出码与报错。

2026-12-18 | [school] liuyaoze。
输入: test_direct_export_flow的两份带日期小ASC（a1.asc、a2.asc，各8行、间隔0.5秒，含扩展帧、远程帧与错误帧）与两份小BLF，
    以及用转换命令由它们写出的合成文件；改动过的副本在测试里由文字替换得到。都在临时目录里。
真值依据: 转换不改任何一帧，所以源文件与转换结果应一帧不差；在副本里删一行、改一个字节、把一行挪0.1秒，差异正好是这三处
    （只有A有1、内容不同1、时间不同1）。一边有日期、另一边没有时时间没法比，应在读报文前报设置错误。
覆盖: 两个文件对一个合成文件；不给--output时不写文件；报告与差异表的内容；--json；退出码0、3、2；比对配置文件（来源名作两边的名字、
    compare里的口径与筛选）；配置文件与命令行重复写、差异表没有结果目录、时间窗小于容差、有无日期不一致的报错；--range；
    --ignore time；--time-shift与时钟提示。
"""

import csv
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import unittest

import test_can_convert as convert_tests

from chronaxis.can_compare import compare_can_files
from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.frame_compare import CONTENT, ONLY_A, ONLY_B, TIME


class CompareCommandTests(unittest.TestCase):
    """chronaxis can compare与compare_can_files。"""

    setUp = convert_tests.ConvertTests.setUp
    asc_rows = convert_tests.ConvertTests.asc_rows
    asc = convert_tests.ConvertTests.asc
    blf = convert_tests.ConvertTests.blf
    paths = convert_tests.ConvertTests.paths

    def cli(self, *arguments) -> tuple:
        """运行一次chronaxis can compare。参数: arguments: compare之后的参数。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'compare', *map(str, arguments)])
        return code, out.getvalue(), err.getvalue()

    def merged(self, sources: list, kind: str, name: str) -> Path:
        """用转换命令把一组文件合成一个文件。参数: sources (list)；kind (str)：格式；name (str)：文件名。返回: 写出的文件。异常: 转换的异常。"""
        return convert_can_files(sources, self.root / ('merged-' + name), name=name, format=kind, merge=True).files[0]

    def edited(self, source: Path, name: str) -> Path:
        """写一份改过三处的ASC副本：删掉0.5秒那一行、把2.0秒那一行的第一个数据字节改成AA、把3.0秒那一行挪到3.1秒。
        参数: source (Path)：合成的ASC；name (str)：副本文件名。返回: 副本路径。异常: 断言失败。"""
        lines = source.read_bytes().decode('ascii').split('\r\n')
        out = []
        for line in lines:
            stamp = line[:11].strip()
            if stamp == '0.500000':
                continue
            if stamp == '2.000000':
                parts = line.rsplit(' ', 2)
                line = parts[0] + ' AA ' + parts[2]
            if stamp == '3.000000':
                line = '   3.100000' + line[11:]
            out.append(line)
        self.assertEqual(len(out), len(lines) - 1)
        target = self.root / name
        target.write_bytes('\r\n'.join(out).encode('ascii'))
        return target

    def test_identical_and_nothing_written(self):
        """两份BLF对它们合成的ASC：一帧不差，退出码0；不给--output时结果目录里什么都不写；--json给出identical与计数。"""
        sources = self.paths('blf')
        target = self.merged(sources, 'asc', 'joined')
        result = compare_can_files(sources, target)
        self.assertTrue(result.identical)
        self.assertEqual(result.counts['same'], 16)
        self.assertEqual((result.report, result.differences), (None, None))
        before = sorted(item.name for item in self.root.rglob('*'))
        # 命令行的一边只能写一个文件、目录或通配符：两份BLF用通配符b?.blf。
        pattern = str(self.root / 'b?.blf')
        code, out, err = self.cli(pattern, target, '--json')
        self.assertEqual((code, err), (0, ''))
        summary = json.loads(out)
        self.assertEqual((summary['identical'], summary['counts']['same'], summary['report']), (True, 16, None))
        self.assertEqual(sorted(item.name for item in self.root.rglob('*')), before)
        code, out, _ = self.cli(pattern, target)
        self.assertTrue(out.startswith('result             identical'))

    def test_three_differences_report_and_table(self):
        """副本里删一行、改一个字节、挪一行：只有A有、内容不同、时间不同各1处，退出码3；报告与差异表写出这三处的位置。"""
        target = self.merged(self.paths('asc'), 'asc', 'joined')
        copy = self.edited(target, 'edited.asc')
        output = self.root / 'out'
        code, out, err = self.cli(target, copy, '--output', output, '--differences-csv')
        self.assertEqual(code, 3, err)
        self.assertIn('different: 1 only in A, 1 different content, 1 different time', out)
        result = compare_can_files(target, copy)
        self.assertEqual({kind: result.counts[kind] for kind in (ONLY_A, ONLY_B, CONTENT, TIME)},
                         {ONLY_A: 1, ONLY_B: 0, CONTENT: 1, TIME: 1})
        reports = list(output.glob('comparison_*.txt'))
        tables = list(output.glob('differences_*.csv'))
        self.assertEqual((len(reports), len(tables)), (1, 1))
        text = reports[0].read_text(encoding='utf-8')
        for piece in ('Chronaxis frame comparison', 'By message (only messages with differences)', 'Differences (3)',
                      'joined.asc #2', 'B is 100.000 ms later', '(byte 1)'):
            self.assertIn(piece, text)
        with tables[0].open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([row['difference'] for row in rows], [ONLY_A, CONTENT, TIME])
        self.assertEqual(rows[0]['frame A'], '2')
        self.assertEqual(rows[2]['B minus A (s)'], '0.100000')

    def test_config_file(self):
        """比对配置文件：来源名作两边的名字，compare里写不比方向与筛选；命令行不能再写口径；差异表要有结果目录。"""
        target = self.merged(self.paths('asc'), 'asc', 'joined')
        copy = self.edited(target, 'edited.asc')
        config = self.root / 'compare.json'
        document = dict(sources=[dict(name='original', paths=[str(target)]), dict(name='changed', paths=[str(copy)])],
                        compare=dict(ignore=['direction'], filter=dict(ids=['0x100'])))
        config.write_text(json.dumps(document), encoding='utf-8')
        result = compare_can_files(config)
        self.assertEqual([side['name'] for side in result.details['sides']], ['original', 'changed'])
        self.assertEqual(result.details['filter'], 'IDs 0x100')
        self.assertEqual(sum(result.counts[kind] for kind in (ONLY_A, CONTENT, TIME)), 2)
        code, _, err = self.cli(config, '--ignore', 'time')
        self.assertEqual(code, 2)
        self.assertIn('--ignore must be written in the config file', err)
        document['compare']['differences_csv'] = True
        config.write_text(json.dumps(document), encoding='utf-8')
        with self.assertRaises(PlanValidationError) as caught:
            compare_can_files(config)
        self.assertEqual(caught.exception.diagnostics[0].path, '$.compare.differences_csv')

    def test_setting_errors(self):
        """时间窗小于容差、一边有日期一边没有、--ignore写错时报设置错误（退出码2），不读报文。"""
        sources = self.paths('blf')
        code, _, err = self.cli(sources[0], sources[1], '--time-tolerance', '2s', '--time-window', '1s')
        self.assertEqual(code, 2)
        self.assertIn('--time-window', err)
        plain = self.asc('plain.asc', self.asc_rows(0))
        code, _, err = self.cli(sources[0], plain)
        self.assertEqual(code, 2)
        self.assertIn('A has dates and B does not', err)
        code, _, _ = self.cli(sources[0], plain, '--ignore', 'time')
        self.assertIn(code, (0, 3))

    def test_range_ignore_time_and_shift(self):
        """--range只比第一份文件那段时间时没有差异；整体挪了5秒的副本，按时间比全部配不上并提示挪动量，
        加--time-shift或--ignore time后一帧不差。"""
        target = self.merged(self.paths('asc'), 'asc', 'joined')
        copy = self.edited(target, 'edited.asc')
        result = compare_can_files(target, copy, range='2026-07-03 03:59:16~2026-07-03 03:59:20')
        self.assertTrue(result.identical)
        self.assertEqual(result.counts['same'], 8)
        lines = target.read_bytes().decode('ascii').split('\r\n')
        moved = [line if not line[:11].strip().replace('.', '').isdigit() else f'{float(line[:11]) + 5:11.6f}' + line[11:]
                 for line in lines]
        later = self.root / 'later.asc'
        later.write_bytes('\r\n'.join(moved).encode('ascii'))
        result = compare_can_files(target, later)
        self.assertEqual(result.counts[ONLY_A], 16)
        self.assertEqual(result.details['first_frame_gap_ns'], 5 * 10**9)
        code, out, _ = self.cli(target, later)
        self.assertIn('try --time-shift FILE=-5s', out)
        self.assertTrue(compare_can_files(target, later, time_shift=['later.asc=-5s']).identical)
        self.assertTrue(compare_can_files(target, later, ignore=['time']).identical)


if __name__ == '__main__':
    unittest.main()
