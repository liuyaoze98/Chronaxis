"""验证原帧导出写回原记录的日期时间，并按Vector ASC规范v1.4.6写出文件头。

经公开入口运行合成ASC/BLF：带日期来源写回记录时钟（ASC日期行与触发块、BLF文件头为当地时间），
没有日期的来源写经过秒数并用逐文件offset接续；来源对齐用的time.offset不进入导出。核对capture_date
与带日期来源冲突、日期混用、写出倒退、时区换算、整会话末帧及清单字段。导出文件再用本程序与
python-can读回，确认记录时钟一致。
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisRunner, load_analysis_plan
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import AnalysisError
from chronaxis.sources.asc import ASCRead, ASCSpec
from published_paths import export_root, published_file

DBC = 'VERSION ""\nNS_ :\nBS_:\nBU_: Node\nBO_ 256 Frame: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n'
DATED = ('date Fri Oct 23 02:05:40.123 pm 2026\nbase hex  timestamps absolute\ninternal events logged\n'
         'Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026\n0.000000 Start of measurement\n'
         '0.500000 1 100 Rx d 2 01 05\n1.250000 1 100 Rx d 2 03 06\n2.000000 1 100 Rx d 2 01 07\nEnd TriggerBlock\n')
UNDATED = 'base hex timestamps absolute\n0.000000 1 100 Rx d 2 01 05\n1.000000 1 100 Rx d 2 03 06\n'
WALL = 1792764340123000000  # 2026-10-23 14:05:40.123，不带时区的当地时间纳秒。


class FrameExportTimeTests(unittest.TestCase):
    """公开入口的写出时间、文件头与清单。"""

    def setUp(self):
        """建立临时目录、DBC与输入。参数: 无。返回: None。异常: 写入失败。"""
        self.temporary = TemporaryDirectory(prefix='frame-export-time-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'net.dbc').write_text(DBC, encoding='utf-8')
        (self.root / 'dated.asc').write_text(DATED, encoding='utf-8')
        (self.root / 'part1.asc').write_text(UNDATED, encoding='utf-8')
        (self.root / 'part2.asc').write_text(UNDATED, encoding='utf-8')
        self.count = 0

    def blf(self, name: str, seconds) -> str:
        """用python-can写BLF（文件头为首帧时刻的数值）。参数: 文件名、各帧秒。返回: 文件名。异常: 写库错误。"""
        import can
        writer = can.BLFWriter(self.root / name)
        try:
            for value in seconds:
                writer.on_message_received(can.Message(timestamp=value, arbitration_id=256, is_extended_id=False,
                                                       channel=0, data=bytes((1, 5))))
        finally:
            writer.stop()
        return name

    def run_export(self, paths: str, export: str, time: str = '', dataset: str = ''):
        """运行并发布一次导出。参数: paths的YAML文字、can_frames下的字段文字、来源time块、dataset附加行。

        返回: (导出目录Path, 清单dict)。异常: 规划或运行错误原样抛出。
        """
        self.count += 1
        path = self.root / f'analysis-{self.count}.yaml'
        path.write_text('config_version: 4\ndataset:\n  name: t\n' + dataset + 'sources:\n  - paths: ' + paths + '\n'
                        "    dbc_by_channel:\n      '1': net.dbc\n" + time
                        + 'signals:\n  - name: v\n    field:\n      frame_id: 256\n      signal: Voltage\n'
                        '    dtype: float64\n    valid_for: 10s\ncalculations:\n  - name: area\n    operation: integral\n'
                        '    expr: v\noutputs:\n  can_frames:\n    name: frames\n' + export, encoding='utf-8')
        with AnalysisRunner().run(load_analysis_plan(path), self.root / f'work-{self.count}') as result:
            published = result.write(self.root / f'out-{self.count}')
        record = json.loads(published_file(published, 'exports.jsonl').read_text(encoding='utf-8').splitlines()[0])
        directory = export_root(published) / record['directory']
        return directory, json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))

    def read_asc(self, path: Path, **options) -> list:
        """用本程序读回导出的ASC。参数: 文件与ASCSpec选项。返回: RawCANRecord列表。异常: 读取错误。"""
        with ASCRead(ASCSpec(path, **options), ResourceBudget(), retain_source_time=True) as reader:
            return list(reader)

    def test_asc_round_trip_keeps_date_lines_and_official_layout(self):
        """ASC导出ASC：日期行、单个触发块、CR+LF、6位小数，行时间与原文件相同，含最后时刻帧。参数: 无。返回: None。异常: 断言失败。"""
        directory, manifest = self.run_export('dated.asc', '    format: asc\n', "    time:\n      offset: 5s\n")
        data = (directory / 'frames.asc').read_bytes()
        self.assertEqual(data.decode('ascii').split('\r\n'), [
            'date Fri Oct 23 02:05:40.123 pm 2026', 'base hex  timestamps absolute', 'no internal events logged',
            'Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026', '0.500000 1 100 Rx d 2 01 05',
            '1.250000 1 100 Rx d 2 03 06', '2.000000 1 100 Rx d 2 01 07', 'End TriggerBlock', ''])
        self.assertEqual((manifest['time_basis'], manifest['date_line_ns'], manifest['end_inclusive']), ('recorded', WALL, True))
        rows = self.read_asc(directory / 'frames.asc')
        self.assertEqual([r.source_time_ns for r in rows], [WALL + 500_000_000, WALL + 1_250_000_000, WALL + 2_000_000_000])
        import can
        reader = can.ASCReader(str(directory / 'frames.asc'))
        self.assertEqual([round(m.timestamp, 6) for m in reader], [0.5, 1.25, 2.0])

    def test_blf_and_asc_exchange_local_wall_clock(self):
        """ASC绝对时间导出BLF写当地时间；BLF导出BLF与ASC保留文件头日期。参数: 无。返回: None。异常: 断言失败。"""
        import can
        absolute = "    time:\n      time_type: absolute\n      timezone: '+08:00'\n"
        directory, _ = self.run_export('dated.asc', '    format: blf\n', absolute)
        reader = can.BLFReader(str(directory / 'frames.blf'))
        try:
            self.assertEqual(reader.start_timestamp, (WALL + 500_000_000) / 10**9)
        finally:
            reader.stop()
        name = self.blf('dated.blf', ((WALL + 500_000_000) / 10**9, (WALL + 1_250_000_000) / 10**9))
        directory, manifest = self.run_export(name, '    format: blf\n')
        reader = can.BLFReader(str(directory / 'frames.blf'))
        try:
            self.assertEqual(reader.start_timestamp, (WALL + 500_000_000) / 10**9)
        finally:
            reader.stop()
        self.assertEqual(manifest['source_time_reference'], 'auto')
        directory, _ = self.run_export(name, '    format: asc\n')
        lines = (directory / 'frames.asc').read_text(encoding='ascii').splitlines()
        self.assertEqual(lines[0], 'date Fri Oct 23 02:05:40.623 pm 2026')
        self.assertEqual(lines[4:6], ['0.000000 1 100 Rx d 2 01 05', '0.750000 1 100 Rx d 2 01 05'])

    def test_capture_date_conflicts_and_mixed_dates(self):
        """带日期来源不能再填capture_date；日期混用与写出倒退报错。参数: 无。返回: None。异常: 断言失败。"""
        name = self.blf('c.blf', ((WALL) / 10**9,))
        with self.assertRaisesRegex(PlanValidationError, 'capture_date'):
            self.run_export(name, "    format: blf\n    capture_date: '2026-10-23'\n")
        with self.assertRaisesRegex(AnalysisError, 'capture_date cannot be written'):
            self.run_export('dated.asc', "    format: asc\n    capture_date: '2026-10-23'\n")
        with self.assertRaisesRegex(AnalysisError, 'Some source files have a date and some do not'):
            self.run_export('[{path: dated.asc, offset: 0s}, {path: part1.asc, offset: 100s}]', '    format: asc\n')
        # 相对时间下按offset接续，但第二个文件的日期比第一个早：写回记录时钟会倒退，拒绝发布。
        (self.root / 'early.asc').write_text(DATED.replace('02:05:40.123 pm', '01:05:40.123 pm'), encoding='utf-8')
        with self.assertRaisesRegex(AnalysisError, 'Output time goes backwards'):
            self.run_export('[{path: dated.asc, offset: 0s}, {path: early.asc, offset: 10s}]', '    format: asc\n')

    def test_undated_files_use_file_offsets_not_source_offset(self):
        """没有日期的分卷按逐文件offset接续，来源time.offset不进入导出。参数: 无。返回: None。异常: 断言失败。"""
        directory, manifest = self.run_export('[{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]',
                                              '    format: asc\n', '    time:\n      offset: 7s\n')
        self.assertEqual((directory / 'frames.asc').read_text(encoding='ascii').splitlines(), [
            'base hex  timestamps absolute', 'no internal events logged', '0.000000 1 100 Rx d 2 01 05',
            '1.000000 1 100 Rx d 2 03 06', '100.000000 1 100 Rx d 2 01 05', '101.000000 1 100 Rx d 2 03 06'])
        self.assertEqual((manifest['time_basis'], manifest['date_line_ns']), ('elapsed', None))
        directory, manifest = self.run_export('part1.asc', "    format: asc\n    capture_date: '2026-10-23'\n")
        lines = (directory / 'frames.asc').read_text(encoding='ascii').splitlines()
        self.assertEqual((lines[0], lines[4]), ('date Fri Oct 23 12:00:00.000 am 2026', '0.000000 1 100 Rx d 2 01 05'))
        self.assertEqual(manifest['time_basis'], 'capture_date')

    def test_relative_reference_and_timezone_conversion(self):
        """显式relative去掉日期；声明来源时区后可换到目标时区。参数: 无。返回: None。异常: 断言失败。"""
        directory, _ = self.run_export('dated.asc', '    format: asc\n    source_time_reference: relative\n')
        lines = (directory / 'frames.asc').read_text(encoding='ascii').splitlines()
        self.assertEqual(lines[:3], ['base hex  timestamps absolute', 'no internal events logged', '0.500000 1 100 Rx d 2 01 05'])
        absolute = "    time:\n      time_type: absolute\n      timezone: '+08:00'\n"
        directory, manifest = self.run_export('dated.asc', "    format: asc\n    timezone: UTC\n", absolute)
        self.assertEqual((directory / 'frames.asc').read_text(encoding='ascii').splitlines()[0],
                         'date Fri Oct 23 06:05:40.123 am 2026')
        self.assertEqual((manifest['source_timezone_offset_minutes'], manifest['timezone_offset_minutes']), (480, 0))
        with self.assertRaisesRegex(PlanValidationError, 'The source has no time zone'):
            self.run_export('dated.asc', '    format: asc\n    timezone: UTC\n')

    def test_sub_microsecond_lines_and_empty_export(self):
        """行时间不能精确到微秒时写9位；范围内没有帧时只写不带日期的文件头。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'fine.asc').write_text(DATED.replace('0.500000 1 100', '0.500000001 1 100'), encoding='utf-8')
        directory, _ = self.run_export('fine.asc', '    format: asc\n')
        self.assertIn('0.500000001 1 100 Rx d 2 01 05', (directory / 'frames.asc').read_text(encoding='ascii'))
        directory, manifest = self.run_export('dated.asc', '    format: asc\n', '',
                                              '  domain:\n    start: 100s\n    end: 200s\n')
        self.assertEqual((directory / 'frames.asc').read_bytes(), b'base hex  timestamps absolute\r\nno internal events logged\r\n')
        self.assertIsNone(manifest['time_basis'])


if __name__ == '__main__':
    unittest.main()
