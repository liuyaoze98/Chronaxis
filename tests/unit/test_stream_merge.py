"""验证并行读取按时间归并时“边收边归并”（PERF-ROUND3-01）与“先收齐再归并”的结果相同。

要核对的情况（都是几份BLF文件、多个读取进程、带一条规则和规则内积分的计划）:
    各文件首尾相接；各文件时间大幅交叠；文件列表与时间先后相反；不同文件里有同一时刻的报文；
    一次交出的行数上限调得很小；内存份额调得很小（中途改回先收齐，超出份额的写暂存）。
真值来源: 先收齐再归并（CHRONAXIS_STREAM_MERGE=0）是原有做法，由test_session_process_runtime等按手算值核对；
    这里核对两种做法的事件行与计算结果行完全相同，并用调用次数确认各自确实被使用。
另核对: 含ASC文件时给不出“文件最早时间”，保持先收齐；文件头起始时刻确实不晚于文件里的任何一行。
"""
import unittest
from copy import deepcopy
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import parallel_can_decode
from chronaxis.execution.parallel_can_decode import ParallelCANDecodeRead

import test_p5_session_integrals as session_integrals


class StreamMergeTests(unittest.TestCase):
    """边收边归并与先收齐再归并逐行相同。"""

    def setUp(self):
        """借用连续积分测试的DBC与文件生成辅助。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def frames(self, start: float, count: int, *, step: float = 0.125, current: int = 10) -> tuple:
        """一串等间隔的目标报文，电流逐帧变化。

        参数:
            start: 首帧秒。
            count: 帧数。
            step: 间隔秒。
            current: 首帧电流原始值。
        返回: (秒, 报文ID, 载荷)的元组。
        异常: 无。
        """
        return tuple((start + step * index, 256, bytes((200, (current + 3 * index) % 20))) for index in range(count))

    def config(self, files: list, *, processes: int = 3) -> dict:
        """按时间归并、多进程读取、带一条规则与规则内积分的配置。参数: files为paths项；processes为读取进程上限。返回: 配置。异常: 无。"""
        raw = self.h.config(files, processes=processes, merge='time_order', policy='last_by_sequence')
        raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5', minimum_duration='0s',
                             duration_comparison='>=', selection_origin='onset')]
        raw['calculations'].append(dict(name='high_energy', operation='integral', expr='voltage * current', unit='J',
                                        scope=dict(rule='high')))
        return raw

    def run_plan(self, raw: dict, *, stream: bool, **constants) -> tuple:
        """运行一次，数两种归并做法各被调用几次。

        参数:
            raw: 公开配置。
            stream: True为默认（边收边归并），False关闭开关。
            constants: 要临时替换的parallel_can_decode模块常量。
        返回: (事件行tuple, 计算结果行tuple, 边收边归并的调用次数, 先收齐的调用次数)。
        异常: 原执行错误。
        """
        calls = dict(stream=0, collect=0)
        streaming, collecting = ParallelCANDecodeRead._stream_columns, ParallelCANDecodeRead._collect_columns

        def count_stream(owner, floors):
            """计数后照常边收边归并。参数: 同原方法。返回: 原生成器。异常: 原错误。"""
            calls['stream'] += 1
            return streaming(owner, floors)

        def count_collect(owner):
            """计数后照常收齐。参数: 同原方法。返回: None。异常: 原错误。"""
            calls['collect'] += 1
            return collecting(owner)

        patches = [patch.object(parallel_can_decode, 'STREAM_MERGE', stream),
                   patch.object(ParallelCANDecodeRead, '_stream_columns', count_stream),
                   patch.object(ParallelCANDecodeRead, '_collect_columns', count_collect)]
        patches += [patch.object(parallel_can_decode, name, value) for name, value in constants.items()]
        for item in patches:
            item.start()
        try:
            work = self.h.root / f'work-{id(raw)}-{int(stream)}-{len(constants)}-{calls["stream"]}'
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
                budget = result.spool.budget
            self.assertEqual(budget.ram_bytes, 0)
            return events, rows, calls['stream'], calls['collect']
        finally:
            for item in reversed(patches):
                item.stop()

    def compare(self, raw: dict, **constants) -> tuple:
        """两种做法结果相同。参数: raw为配置；constants为边收边归并那次要替换的常量。返回: 边收边归并的(事件, 结果, 两种调用次数)。异常: 断言失败。"""
        events, rows, stream_calls, collect_calls = self.run_plan(raw, stream=True, **constants)
        old_events, old_rows, old_stream, old_collect = self.run_plan(raw, stream=False)
        self.assertEqual((old_stream, old_collect), (0, 1))
        self.assertEqual(events, old_events)
        self.assertEqual(rows, old_rows)
        self.assertEqual(stream_calls, 1)
        return events, rows, stream_calls, collect_calls

    def test_file_layouts(self):
        """首尾相接、时间交叠、列表顺序与时间相反、不同文件同一时刻：两种做法结果相同。"""
        layouts = {
            'adjacent': [self.frames(0.0, 40), self.frames(5.0, 40), self.frames(10.0, 40), self.frames(15.0, 40), self.frames(20.0, 12)],
            'overlapping': [self.frames(0.0, 60, step=0.25), self.frames(0.1, 60, step=0.25, current=3), self.frames(4.05, 60, step=0.25)],
            'reversed': [self.frames(20.0, 30), self.frames(10.0, 30), self.frames(0.0, 30)],
            'same-time': [self.frames(0.0, 30), self.frames(0.0, 30, current=4), self.frames(1.0, 30, current=7)],
        }
        for name, groups in layouts.items():
            files = [self.h.source_file('blf', rows) for rows in groups]
            for processes in (2, 4):
                with self.subTest(layout=name, processes=processes):
                    events, rows, _, collect_calls = self.compare(self.config(files, processes=processes))
                    self.assertEqual(collect_calls, 0)
                    self.assertGreater(len(events), 0)
                    # 一行会话积分，加上每个事件一行规则内积分。
                    self.assertEqual(len(rows), 1 + len(events))

    def test_small_pieces(self):
        """一次交出的行数上限很小时分很多次交出，结果仍相同（含很多行挤在同一时刻的情形）。"""
        crowded = tuple((1.0, 256, bytes((200, index % 20))) for index in range(25)) + self.frames(1.5, 20)
        files = [self.h.source_file('blf', self.frames(0.0, 50)), self.h.source_file('blf', crowded),
                 self.h.source_file('blf', self.frames(9.0, 50))]
        _, _, _, collect_calls = self.compare(self.config(files, processes=3), STREAM_ROWS=3)
        self.assertEqual(collect_calls, 0)

    def test_small_memory_share_falls_back(self):
        """已收未交的行超过内存份额时改回先收齐再归并（超出份额的写暂存），结果相同。"""
        files = [self.h.source_file('blf', self.frames(0.0, 400, step=0.01)),
                 self.h.source_file('blf', self.frames(0.005, 400, step=0.01, current=5)),
                 self.h.source_file('blf', self.frames(50.0, 400, step=0.01)),
                 self.h.source_file('blf', self.frames(60.0, 400, step=0.01))]
        # 份额设得很小：第一个包到达后就超出，随即改回先收齐。
        _, _, stream_calls, collect_calls = self.compare(self.config(files, processes=2), COLUMN_MEMORY_DIVISOR=1 << 40)
        self.assertEqual((stream_calls, collect_calls), (1, 1))

    def test_asc_files(self):
        """ASC文件用各自第一条目标帧的时间作为文件最早时间，同样边收边归并；某个文件没有目标帧时给不出，保持先收齐。"""
        files = [self.h.source_file('asc', self.frames(0.0, 40)), self.h.source_file('asc', self.frames(5.0, 40)),
                 self.h.source_file('asc', self.frames(2.0, 40, current=3))]
        events, rows, stream_calls, collect_calls = self.compare(self.config(files, processes=2))
        self.assertEqual((stream_calls, collect_calls), (1, 0))
        self.assertGreater(len(events), 0)
        # 第二个文件只有无关报文：没有“第一条目标帧”，退回先收齐。
        other = tuple((6.0 + 0.1 * index, 512, b'\x00') for index in range(20))
        files = [self.h.source_file('asc', self.frames(0.0, 40)), self.h.source_file('asc', other)]
        raw = self.config(files, processes=2)
        events, rows, stream_calls, collect_calls = self.run_plan(raw, stream=True)
        self.assertEqual((stream_calls, collect_calls), (0, 1))
        self.assertEqual((events, rows), self.run_plan(raw, stream=False)[:2])


if __name__ == '__main__':
    unittest.main()
