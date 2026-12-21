"""验证并行读取按先后读时的多进程预读（PERF-ROUND3-01）不改变结果，也不改变报错的位置。

要核对的情况（几份文件按先后读、多个读取进程、带一条规则和规则内积分的计划）:
    ASC与BLF；文件数多于进程数（工作进程读完一个文件后提前接手后面的文件）；每个文件有好几块；
    后一卷与前一卷时间交叠、用move_to_follow挪到前一卷之后；内存份额调得很小（预读只收一块就停）。
真值来源: 关闭预读（CHRONAXIS_READ_AHEAD=0）是原有做法，由test_session_process_runtime等按手算值核对；
    这里核对开与关的事件行、计算结果行完全相同，并用取块次数确认预读确实发生。
报错位置: 前面的文件与后面的文件都有错时，报的必须是按先后读先遇到的那个；后面文件在第二块以后才出的错，
    不能抢在前面文件的错之前报出。开与关报出的文字相同。
"""
import unittest
from copy import deepcopy
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import parallel_can_decode
from chronaxis.execution.parallel_can_decode import ParallelCANDecodeRead

import test_p5_session_integrals as session_integrals


class ReadAheadTests(unittest.TestCase):
    """预读开与关逐行相同，报错相同。"""

    def setUp(self):
        """借用连续积分测试的DBC与文件生成辅助。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def frames(self, start: float, count: int, *, step: float = 0.01, current: int = 10) -> tuple:
        """一串等间隔的目标报文，电流逐帧变化，中间夹少量无关报文。

        参数:
            start: 首帧秒。
            count: 目标帧数。
            step: 间隔秒。
            current: 首帧电流原始值。
        返回: (秒, 报文ID, 载荷)的元组。
        异常: 无。
        """
        rows = []
        for index in range(count):
            rows.append((start + step * index, 256, bytes((200, (current + index // 7) % 20))))
            if index % 50 == 25:
                rows.append((start + step * index + step / 2, 512, b'\x00'))
        return tuple(rows)

    def config(self, files: list, *, processes: int, merge: str = 'strict_validation') -> dict:
        """按先后读、多进程、带一条规则与规则内积分的配置。参数: files为paths项；processes为读取进程上限；merge为file_merge取值。返回: 配置。异常: 无。"""
        raw = self.h.config(files, processes=processes, merge='concatenate', policy='last_by_sequence', ttl='1s')
        raw['sources'][0]['file_merge'] = merge
        raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5', minimum_duration='0s',
                             duration_comparison='>=', selection_origin='onset')]
        raw['calculations'].append(dict(name='high_energy', operation='integral', expr='voltage * current', unit='J',
                                        scope=dict(rule='high')))
        return raw

    def run_plan(self, raw: dict, *, ahead: bool, **constants) -> tuple:
        """运行一次，数从预读队列取块与直接向工作进程要块各多少次。

        参数:
            raw: 公开配置。
            ahead: True为默认（预读），False关闭开关。
            constants: 要临时替换的parallel_can_decode模块常量。
        返回: (事件行tuple, 计算结果行tuple, 报错文字或None, 从队列取块次数, 直接要块次数)。
        异常: 无（运行错误作为结果返回）。
        """
        calls = dict(queued=0, live=0)
        original = ParallelCANDecodeRead._take_block

        def counted(owner, index):
            """计数后照常取块。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            result = original(owner, index)
            calls['live' if result[3] else 'queued'] += 1
            return result

        waited = set()
        original_ahead = ParallelCANDecodeRead._read_ahead

        def patient(owner):
            """后面的文件第一次被预读之前，等它的工作进程交来第一块（最多30秒），再照常预读。

            参数: owner为并行读取器。返回: 原返回值。异常: 原错误。
            预读只收已经到达的块、不等待，所以“有没有块被预读”本来取决于进程调度的快慢（机器很忙时，后面文件的第一块
            可能在轮到它之后才到）。测试里等一下，使“确实从预读队列取过块”这条断言不受机器负载影响；产品行为不变。
            工作槽在就绪通知收下之后才登记，所以这里等到的就是它的第一块或一条报错。
            """
            for index, slot in list(owner._file_slots.items()):
                if index != owner._index and index not in waited and slot.get('reply') is None:
                    waited.add(index)
                    slot['control'].poll(30)
            return original_ahead(owner)

        patches = [patch.object(parallel_can_decode, 'READ_AHEAD', ahead), patch.object(ParallelCANDecodeRead, '_take_block', counted),
                   patch.object(ParallelCANDecodeRead, '_read_ahead', patient)]
        patches += [patch.object(parallel_can_decode, name, value) for name, value in constants.items()]
        for item in patches:
            item.start()
        events = rows = error = None
        try:
            work = self.h.root / f'work-{id(raw)}-{int(ahead)}-{len(constants)}'
            try:
                with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                    events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
                    budget = result.spool.budget
                self.assertEqual(budget.ram_bytes, 0)
            except Exception as caught:
                error = str(caught)
        finally:
            for item in reversed(patches):
                item.stop()
        return events, rows, error, calls['queued'], calls['live']

    def compare(self, raw: dict, **constants) -> tuple:
        """预读开与关结果相同。参数: raw为配置；constants为开着预读那次要替换的常量。返回: 开着预读的五元结果。异常: 断言失败。"""
        seen = self.run_plan(raw, ahead=True, **constants)
        kept = self.run_plan(raw, ahead=False)
        self.assertEqual(kept[3], 0)
        self.assertEqual(seen[:3], kept[:3])
        return seen

    def test_results_match_without_read_ahead(self):
        """ASC与BLF、文件数多于进程数、每个文件好几块：开与关的事件和结果相同，且确实从预读队列取过块。"""
        for kind in ('blf', 'asc'):
            files = [self.h.source_file(kind, self.frames(100.0 * number, 9000, current=number)) for number in range(5)]
            for processes in (2, 4):
                with self.subTest(kind=kind, processes=processes):
                    events, rows, error, queued, _ = self.compare(self.config(files, processes=processes))
                    self.assertIsNone(error)
                    self.assertGreater(len(events), 0)
                    self.assertEqual(len(rows), 1 + len(events))
                    self.assertGreater(queued, 0)

    def test_moved_volumes(self):
        """后一卷与前一卷时间交叠、用move_to_follow挪到前一卷之后：开与关结果相同。"""
        files = [self.h.source_file('blf', self.frames(0.0, 6000)), self.h.source_file('blf', self.frames(59.9, 6000, current=4)),
                 self.h.source_file('blf', self.frames(119.8, 6000, current=9))]
        events, rows, error, queued, _ = self.compare(self.config(files, processes=3, merge='move_to_follow'))
        self.assertIsNone(error)
        self.assertGreater(queued, 0)
        self.assertGreater(len(events), 0)

    def test_small_memory_share(self):
        """内存份额很小时预读收下一块就停，当前文件照常读完，结果相同。"""
        files = [self.h.source_file('blf', self.frames(100.0 * number, 9000, current=number)) for number in range(4)]
        events, rows, error, _, live = self.compare(self.config(files, processes=3), COLUMN_MEMORY_DIVISOR=1 << 40)
        self.assertIsNone(error)
        self.assertGreater(live, 0)

    def test_error_position(self):
        """前后文件都有错时报先遇到的那个；后面文件在第二块以后出的错不抢先。开与关报出的文字相同。"""
        good = self.frames(0.0, 9000)
        # 第二个文件整体早于第一个文件的结尾：按先后读到它的第一块时报分卷交界的时间回退。
        early = self.frames(50.0, 9000, current=3)
        # 第三个文件在第8000帧（第二块里）时间回退。
        broken = list(self.frames(300.0, 9000, current=6))
        broken[8200] = (300.0, 256, bytes((200, 1)))
        cases = {
            'boundary-before-late-error': [good, early, tuple(broken)],
            'late-error-only': [good, self.frames(100.0, 9000, current=3), tuple(broken)],
        }
        for name, groups in cases.items():
            files = [self.h.source_file('blf', rows) for rows in groups]
            with self.subTest(case=name):
                seen = self.run_plan(self.config(files, processes=3), ahead=True)
                kept = self.run_plan(self.config(files, processes=3), ahead=False)
                self.assertIsNotNone(kept[2])
                self.assertEqual(seen[2], kept[2])
                self.assertIn('backwards', kept[2])


if __name__ == '__main__':
    unittest.main()
