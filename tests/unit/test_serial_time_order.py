"""PERF-READ-01/B：纯BLF按时间归并在单进程时改为当前进程内存归并，结果与原暂存归并完全相同。

每个用例把同一份配置分别交给新路径（默认）和原暂存归并（把serial_time_order补丁为False，
即本任务之前的ParallelCANDecodeRead单工作进程路径），比较完整事件行、计算行和报错文字；
同时确认新路径确实被使用。输入是本测试临时目录生成的小型BLF和合成DBC，不做性能计时。
"""
from copy import deepcopy
import json
import multiprocessing
import unittest
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import record_exports as exports_module
from chronaxis.execution import serial_time_order as serial_module
from chronaxis.planning.process_execution import source_execution_facts

import test_p5_session_integrals as session_integrals
from published_paths import export_root, published_file


class SerialTimeOrderTests(unittest.TestCase):
    """新内存归并与原暂存归并在交叠、同刻、缺口、空文件和出错时结果一致。"""

    def setUp(self):
        """参数无；复用连续积分测试的DBC与BLF生成辅助；记录已有子进程。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.children = {process.pid for process in multiprocessing.active_children()}

    def tearDown(self):
        """参数无；断言没有遗留本测试启动的子进程。"""
        self.assertEqual({process.pid for process in multiprocessing.active_children()} - self.children, set())

    def config(self, files, *, rules=True, mean=False, ttl='1s', policy='error'):
        """生成纯BLF按时间归并的单进程配置。

        参数:
            files (list): source_file返回的BLF路径项。
            rules (bool): 是否加一条电流大于5的持续规则及规则内积分。
            mean (bool): 是否加一项电压样本均值。
            ttl (str): 信号有效期。
            policy (str): 同信号同时间政策。
        返回: dict公开配置。异常: 无。
        """
        raw = self.h.pure_blf_config(files, processes=1)
        raw['sources'][0]['file_merge'] = 'merge_by_time'
        for signal in raw['signals']:
            signal.update(valid_for=ttl, same_time_policy=policy)
        if rules:
            raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5',
                                 minimum_duration='0s', duration_comparison='>=', selection_origin='onset')]
            raw['calculations'].append(dict(name='high_energy', operation='integral', expr='voltage * current',
                                            unit='J', scope=dict(rule='high')))
        if mean:
            raw['calculations'].append(dict(name='mean_voltage', operation='sample_mean', expr='voltage'))
        return raw

    def run_plan(self, raw, *, serial):
        """运行一次并取完整事件行和计算行。

        参数:
            raw (dict): 公开配置。
            serial (bool): True用新内存归并（默认），False把serial_time_order补丁为False走原暂存归并。
        返回: (事件行tuple, 计算行tuple, 新路径构造次数)。异常: 原执行错误。
        """
        made = []
        original = serial_module.SerialTimeOrderDecodeRead.__init__

        def counted(owner, *args, **kwargs):
            """原构造成功后计数。参数: 同原构造。返回: None。异常: 原构造错误。"""
            original(owner, *args, **kwargs)
            made.append(owner)
        patches = [patch.object(serial_module.SerialTimeOrderDecodeRead, '__init__', counted)]
        if not serial:
            patches.append(patch.object(serial_module, 'serial_time_order', lambda *args: False))
        for item in patches:
            item.start()
        try:
            work = self.h.root / ('work-' + str(len(made)) + ('s' if serial else 'p') + str(id(raw)))
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
                budget = result.spool.budget
            self.assertEqual(budget.ram_bytes, 0)
            return events, rows, len(made)
        finally:
            for item in reversed(patches):
                item.stop()

    def compare(self, raw):
        """新内存归并与原暂存归并的完整结果相同，且新路径确实被使用。

        参数: raw (dict) 公开配置。返回: 新路径的(事件行, 计算行)。异常: 断言失败。
        """
        events, rows, made = self.run_plan(raw, serial=True)
        old_events, old_rows, old_made = self.run_plan(raw, serial=False)
        self.assertEqual((made, old_made), (1, 0))
        self.assertEqual(events, old_events)
        self.assertEqual(rows, old_rows)
        return events, rows

    def frames(self, start, count, *, step=0.125, current=10, identifier=256):
        """生成一串等间隔目标或非目标报文。

        参数:
            start (float): 首帧秒。
            count (int): 帧数。
            step (float): 间隔秒。
            current (int): 电流原始字节值；电压固定为200V（原始100）。
            identifier (int): 报文ID，256为目标帧。
        返回: tuple[(秒, ID, 字节)]。异常: 无。
        """
        return tuple((start + index * step, identifier, bytes((100, current))) for index in range(count))

    def test_interleaved_files_match_spooled_merge(self):
        """三个时间交叠、列表顺序与时间顺序不同的文件，规则、积分和均值都相同。"""
        files = [self.h.source_file('blf', self.frames(0.5, 8, current=3)),
                 self.h.source_file('blf', self.frames(0.01, 10, step=0.2, current=12)),
                 self.h.source_file('blf', self.frames(0.33, 6, step=0.3, current=7) + self.frames(5.0, 2, identifier=512))]
        events, rows = self.compare(self.config(files, mean=True))
        self.assertTrue(events)
        self.assertEqual(len(rows), len(events) + 2)  # 每个事件一行规则内积分，另有会话积分和均值两行。

    def test_gaps_empty_and_non_target_files(self):
        """有效期缺口、空文件和只有非目标帧的文件。"""
        files = [self.h.source_file('blf', self.frames(0.0, 4) + self.frames(3.0, 4, current=2)),
                 self.h.source_file('blf', ()),
                 self.h.source_file('blf', self.frames(1.0, 5, identifier=512)),
                 self.h.source_file('blf', self.frames(6.0, 3, current=9))]
        self.compare(self.config(files, ttl='0.5s'))

    def test_same_time_across_files(self):
        """不同文件同一时刻的相同值不冲突；不同值按last_by_sequence取文件列表靠后者。"""
        same = self.frames(0.0, 4)
        self.compare(self.config([self.h.source_file('blf', same), self.h.source_file('blf', same)]))
        other = self.frames(0.0, 4, current=20)
        self.compare(self.config([self.h.source_file('blf', same), self.h.source_file('blf', other)],
                                 policy='last_by_sequence'))

    def test_single_file_and_integral_only_plan(self):
        """只有一个文件，以及只有积分、没有规则的计划。"""
        self.compare(self.config([self.h.source_file('blf', self.frames(0.0, 6))]))
        self.compare(self.config([self.h.source_file('blf', self.frames(0.0, 6)),
                                  self.h.source_file('blf', self.frames(0.1, 6))], rules=False, mean=True))

    def resampled(self, raw, name):
        """走原有逐帧路径做一次报文重采样导出，取回写出的ASC文本与清单。

        参数:
            raw (dict): 公开配置，本方法给它加上对PowerFrame的重采样导出。
            name (str): 本次运行的目录名。
        返回: (frames.asc的字节, 清单dict, 单进程内存归并读取器的构造次数)。异常: 原执行错误。
        直接导出关掉，使读取器带着导出用的DBC对象读来源（BUG-RESAMPLE-002出错的那条路径）。
        """
        raw = deepcopy(raw)
        raw['outputs']['can_frames'] = dict(source='bus', format='asc', split=False, resampling=dict(
            period='100ms', max_gap='2s', messages=[dict(channel=1, frame_id='0x100', continuous=['Voltage'])]), name='frames')
        made = []
        original = serial_module.SerialTimeOrderDecodeRead.__init__

        def counted(owner, *args, **kwargs):
            """原构造成功后计数。参数: 同原构造。返回: None。异常: 原构造错误。"""
            original(owner, *args, **kwargs)
            made.append(owner)
        with patch.object(serial_module.SerialTimeOrderDecodeRead, '__init__', counted), \
                patch.object(exports_module, 'DIRECT_EXPORT_ENABLED', False):
            with AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=self.h.root / ('work-' + name)) as result:
                published = result.write(self.h.root / ('out-' + name))
                budget = result.spool.budget
        self.assertEqual(budget.ram_bytes, 0)
        row = json.loads(published_file(published, 'exports.jsonl').read_text(encoding='utf-8'))
        directory = export_root(published) / row['directory']
        return ((directory / 'frames.asc').read_bytes(), json.loads((directory / 'manifest.json').read_text(encoding='utf-8')),
                len(made))

    def test_resampling_export_with_serial_merge(self):
        """BUG-RESAMPLE-002：纯BLF、按时间归并、读取进程为1时，报文重采样导出能完成，结果与不经过这个读取器时相同。

        构造：一个文件写file_merge: merge_by_time，对照是同一文件按先后接续（strict_validation）读取；
        两个时间交叠的文件、process_count为1，对照是process_count为2（走多进程读取，不经过单进程归并读取器）。
        依据：单进程归并与其他读法交出的记录逐条相同，重采样的输入相同，输出应逐字节相同。
        """
        # 文件内的帧须按时间先后写入：目标帧每0.125秒一帧，另有三帧别的报文插在其间。
        single = [self.h.source_file('blf', tuple(sorted(self.frames(0.0, 9) + self.frames(0.05, 3, step=0.4, identifier=512))))]
        text, manifest, made = self.resampled(self.config(single, rules=False), 'single-serial')
        plain = self.config(single, rules=False)
        plain['sources'][0]['file_merge'] = 'strict_validation'
        expected, _, other = self.resampled(plain, 'single-plain')
        self.assertEqual((made, other), (1, 0))
        self.assertEqual(text, expected)
        self.assertGreater(manifest['generated'], 0)
        self.assertEqual(manifest['passthrough'], 3)
        pair = [self.h.source_file('blf', self.frames(0.0, 6, step=0.25)),
                self.h.source_file('blf', tuple(sorted(self.frames(0.125, 6, step=0.25, current=20)
                                                       + self.frames(0.3, 2, identifier=512))))]
        text, manifest, made = self.resampled(self.config(pair, rules=False, policy='last_by_sequence'), 'pair-serial')
        parallel = self.config(pair, rules=False, policy='last_by_sequence')
        parallel['execution']['process_count'] = 2
        expected, wide, other = self.resampled(parallel, 'pair-parallel')
        self.assertEqual((made, other), (1, 0))
        self.assertEqual(text, expected)
        self.assertEqual((manifest['generated'], manifest['passthrough']), (wide['generated'], wide['passthrough']))
        self.assertGreater(manifest['generated'], 0)

    def test_regression_error_text_matches(self):
        """文件内目标帧时间回退时，两条路径报出相同的完整错误文字。"""
        good = self.h.source_file('blf', self.frames(0.0, 4))
        bad = self.h.source_file('blf', self.frames(0.1, 3) + ((0.05, 256, bytes((100, 10))),))
        raw = self.config([good, bad])
        message = self.h.failure(raw)
        with patch.object(serial_module, 'serial_time_order', lambda *args: False):
            old = self.h.failure(raw)
        self.assertEqual(message, old)
        self.assertIn('backwards', message)

    def test_explain_facts(self):
        """单进程纯BLF时间归并不再声明读取进程和归并暂存；多进程或接续保持原声明。"""
        files = [self.h.source_file('blf', self.frames(0.0, 2)), self.h.source_file('blf', self.frames(0.1, 2))]
        raw = self.config(files)
        fact, = source_execution_facts(AnalysisPlan.from_dict(deepcopy(raw)))
        self.assertEqual((fact['read_process_limit'], fact['temporary_merge_files']), (0, False))
        raw['execution']['process_count'] = 2
        fact, = source_execution_facts(AnalysisPlan.from_dict(deepcopy(raw)))
        self.assertEqual((fact['read_process_limit'], fact['temporary_merge_files']), (2, True))
        raw['execution']['process_count'] = 1
        # 只算积分的计划默认改由按列路径处理（PERF-ROUND3-01），与带规则的计划一样在当前进程归并。
        integral_only = self.config(files, rules=False)
        fact, = source_execution_facts(AnalysisPlan.from_dict(deepcopy(integral_only)))
        self.assertEqual((fact['read_process_limit'], fact['temporary_merge_files']), (0, False))
        # 保留积分专用通道时，auto选中组点并行，单进程也用文件工作进程和暂存。
        with patch.dict('os.environ', {'CHRONAXIS_DIRECT_INTEGRALS': '1'}):
            fact, = source_execution_facts(AnalysisPlan.from_dict(deepcopy(integral_only)))
        self.assertEqual((fact['read_process_limit'], fact['temporary_merge_files']), (1, True))
        raw['sources'][0]['file_merge'] = 'strict_validation'
        fact, = source_execution_facts(AnalysisPlan.from_dict(deepcopy(raw)))
        self.assertEqual((fact['read_process_limit'], fact['temporary_merge_files']), (0, False))

    def test_selection_helper(self):
        """只有时间归并、实际读取进程为1且全部为BLF时才启用。"""
        decide = serial_module.serial_time_order
        self.assertTrue(decide(('a.blf', 'b.BLF'), 'time_order', 1))
        self.assertTrue(decide(('a.blf',), 'time_order', 4))
        self.assertFalse(decide(('a.blf', 'b.blf'), 'time_order', 2))
        self.assertFalse(decide(('a.blf', 'b.asc'), 'time_order', 1))
        self.assertFalse(decide(('a.blf', 'b.blf'), 'concatenate', 1))
        self.assertFalse(decide((), 'time_order', 1))


if __name__ == '__main__':
    unittest.main()
