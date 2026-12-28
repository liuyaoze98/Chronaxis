"""验证“另写信号CSV”由按列路径供数（PERF-ROUND3-01/G4）时，写出的文件与逐组处理时逐字相同。

要核对的情况（经公共入口运行并发布结果，同一份配置分别按列驱动和逐组处理，比较全部结果文件的字节）:
    导出两个信号（来自同一种报文）与只导出其中一个；带重采样网格与不带；
    同一时刻有重复报文（各自都写一行）；超出有效范围的值（写成空值并带原因）；
    两个文件接续；只分析一段时间（范围两端切在数据中间）；1个与2个读取进程。
真值来源: 逐组处理是原有做法（每个时间组的样本依次交给写出器），由test_signal_csv_export等模块按手写预期核对；
    这里核对两种做法发布的每个文件逐字相同（运行清单除外，它带时间与耗时），并手算一个小例子的行。
另核对: 默认确实由按列路径供数；导出里有不参与计算的信号时保持逐组处理。
"""
import re
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import column_session
from chronaxis.execution.column_session import ColumnSession

import test_p5_session_integrals as session_integrals


class SignalExportColumnTests(unittest.TestCase):
    """另写信号CSV：按列驱动与逐组处理发布的文件逐字相同。"""

    def setUp(self):
        """借用连续积分测试的DBC与文件生成辅助。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.count = 0

    def frames(self, count: int, *, start: float = 0.0) -> tuple:
        """一批0x100报文（电压、电流）与无关报文，夹着同刻重复与超范围的电流。

        参数: count为0x100的帧数；start为首帧的秒。
        返回: (秒, 报文ID, 载荷)的元组，时间不降。
        异常: 无。
        """
        rows = []
        for index in range(count):
            second = round(start + 0.01 * index, 6)
            current = (index * 13) % 200
            rows.append((second, 256, bytes((40 + index % 50, current))))
            if index % 37 == 5:
                # 同一时刻的第二帧：计算按序号取后一帧，导出两帧各写一行。
                rows.append((second, 256, bytes((40 + index % 50, (current + 9) % 256))))
            if index % 11 == 3:
                rows.append((round(second + 0.004, 6), 512, b'\x00'))
        return tuple(rows)

    def config(self, files: list, *, signals: list, resampling: dict | None = None, domain: dict | None = None, processes: int = 1) -> dict:
        """拼一份带信号CSV导出的配置。

        参数: files为paths项；signals为导出的信号名；resampling为导出的重采样设置或None；domain为分析范围或None；processes为读取进程上限。
        返回: 配置字典。
        异常: 无。
        """
        raw = self.h.config(files, processes=processes, policy='last_by_sequence', ttl='1s', domain=domain)
        raw['signals'][1]['valid_range'] = [0, 180]
        raw['calculations'].append(dict(name='current_max', operation='sample_maximum', expr='current', scope='session'))
        raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 100', minimum_duration='0s',
                             duration_comparison='>=', selection_origin='onset')]
        export = dict(signals=signals)
        if resampling is not None:
            export['resampling'] = resampling
        # 各文件要逐字节对照；HTML报告（默认写，HTML-REPORT-01/C1）写着生成时间与耗时，这里关掉。
        raw['outputs'] = dict(signal_csv=export, html_report=False)
        return raw

    def publish(self, raw: dict, *, columns: bool) -> tuple:
        """运行并发布一次，读回全部结果文件。

        参数: raw为配置；columns为是否按列驱动。
        返回: (文件名去掉时间后缀到内容bytes的dict, 按列路径交给导出对象的次数)。
        异常: 运行错误原样传出。
        """
        calls = [0]
        original = ColumnSession._deliver_exports

        def counted(session):
            """计数后照常交出。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            calls[0] += 1
            return original(session)

        self.count += 1
        folder = self.h.root / f'run-{self.count}'
        with patch.object(column_session, 'COLUMN_SESSION', columns), patch.object(ColumnSession, '_deliver_exports', counted):
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=folder / 'work') as result:
                result.write(folder / 'out')
        files = {}
        for path in sorted((folder / 'out').rglob('*')):
            if path.is_file() and 'run_manifest' not in path.name:
                files[re.sub(r'_\d{8}_\d{6}(_\d+)?', '', path.name)] = path.read_bytes()
        return files, calls[0]

    def compare(self, raw: dict) -> dict:
        """两种做法发布的文件逐字相同。参数: raw为配置。返回: 逐组处理发布的文件。异常: 断言失败。"""
        seen, calls = self.publish(raw, columns=True)
        kept, none = self.publish(raw, columns=False)
        self.assertEqual(none, 0)
        self.assertEqual(sorted(seen), sorted(kept))
        for name in kept:
            self.assertEqual(seen[name], kept[name], name)
        self.assertGreater(calls, 0)
        return kept

    def test_hand_computed(self):
        """手算：三帧，电压字节50（×2=100伏）、电流10、20、30安；导出到最后一帧为止，三帧的取值都写出（SIGNAL-END-01）。"""
        files = [self.h.source_file('blf', tuple((0.5 * index, 256, bytes((50, 10 * (index + 1)))) for index in range(3)))]
        kept = self.compare(self.config(files, signals=['voltage', 'current']))
        lines = kept['original.csv'].decode('utf-8').splitlines()
        self.assertEqual(lines[0], 'time_ns,signal,value,unit,quality')
        self.assertEqual(lines[1:], ['0,voltage,100.0,V,0', '0,current,10.0,A,0', '500000000,voltage,100.0,V,0', '500000000,current,20.0,A,0',
                                     '1000000000,voltage,100.0,V,0', '1000000000,current,30.0,A,0'])

    def test_files_match(self):
        """两个信号或一个、带与不带重采样、有无分析范围、一个与两个文件、1与2个读取进程：发布的文件逐字相同。"""
        first = self.h.source_file('blf', self.frames(3000))
        second = self.h.source_file('blf', self.frames(2000, start=30.0))
        grid = dict(period='50ms', max_gap='500ms', continuous=['current'])
        for files in ([first], [first, second]):
            for signals, resampling in ((['voltage', 'current'], None), (['current'], None), (['voltage', 'current'], grid)):
                for domain, processes in ((None, 1), (dict(start='3.333s', end='17.5s'), 1), (None, 2)):
                    with self.subTest(files=len(files), signals=signals, grid=resampling is not None, domain=domain, processes=processes):
                        kept = self.compare(self.config(files, signals=signals, resampling=resampling, domain=domain, processes=processes))
                        self.assertIn('exports.jsonl', kept)
                        self.assertTrue(any(name.endswith('.csv') and name not in ('session_results.csv', 'event_results.csv') for name in kept))

    def test_export_only_signals(self):
        """导出的信号有的不参与计算，或整份配置只导出、不计算：也按列供数，发布的文件与逐组处理相同（MF4-01/D2起；以前走逐组处理）。"""
        files = [self.h.source_file('blf', self.frames(600))]
        for calculations in ([dict(name='current_max', operation='sample_maximum', expr='current', scope='session')], []):
            for resampling in (None, dict(period='50ms', max_gap='500ms', continuous=['voltage'])):
                raw = self.config(files, signals=['voltage', 'current'], resampling=resampling)
                raw['calculations'], raw['rules'] = calculations, []
                with self.subTest(calculations=len(calculations), grid=resampling is not None):
                    self.assertTrue(any(name.endswith('.csv') for name in self.compare(raw)))


if __name__ == '__main__':
    unittest.main()
