"""验证只含积分的计划默认改由按列路径处理（PERF-ROUND3-01），结果与积分专用通道相同。

要核对的情况: 两份文件的连续记录，ASC与BLF两种格式，按先后读与按时间排两种接续方式，读取进程上限1与2，
    积分间隔取实际间隔、固定间隔与DBC周期。每种情况跑两遍：默认（按列路径）与保留专用通道
    （环境变量CHRONAXIS_DIRECT_INTEGRALS=1），比较完整的计算结果行。
真值来源: 专用通道的结果由它自己的测试（test_p5_session_integrals等）按手算值核对；这里核对两条路径逐行相同，
    并用构造次数确认默认情况下确实走了按列路径、保留开关时确实没有走。
另核对判定函数integrals_by_columns：带规则的计划、关掉按列驱动或按列读取时不改道。
"""
import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from chronaxis import AnalysisPlan
from chronaxis.execution import column_session, record_source_cursor
from chronaxis.execution.column_session import ColumnSession, integrals_by_columns
from chronaxis.planning.backend_selection import execution_plan

import test_p5_session_integrals as session_integrals


class IntegralsByColumnsTests(unittest.TestCase):
    """默认路径与专用通道逐行相同，且各自确实被使用。"""

    def setUp(self):
        """借用连续积分测试的DBC与文件生成辅助。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def files(self, kind: str) -> list:
        """两份首尾相接的文件：目标报文每0.125秒一帧，中间夹一帧无关报文。

        参数: kind为asc或blf。
        返回: 公开paths项的列表。
        异常: 写文件失败。
        """
        first = tuple((0.125 * index, 256, bytes((200, 10 + index))) for index in range(6)) + ((0.7, 512, b'\x00'),)
        second = tuple((1.0 + 0.125 * index, 256, bytes((200, 20 - index))) for index in range(5))
        return [self.h.source_file(kind, first), self.h.source_file(kind, second)]

    def run_rows(self, raw: dict, *, lanes: bool) -> tuple:
        """运行一次并数按列驱动的构造次数。

        参数:
            raw: 公开配置。
            lanes: True时保留积分专用通道，False为默认。
        返回: (计算结果行tuple, 按列驱动的构造次数)。
        异常: 原执行错误。
        """
        made = []
        original = ColumnSession.__init__

        def counted(owner, *args, **kwargs):
            """原构造成功后计数。参数: 同原构造。返回: None。异常: 原构造错误。"""
            original(owner, *args, **kwargs)
            made.append(owner)

        environment = dict(os.environ)
        environment.pop('CHRONAXIS_DIRECT_INTEGRALS', None)
        if lanes:
            environment['CHRONAXIS_DIRECT_INTEGRALS'] = '1'
        with patch.dict('os.environ', environment, clear=True), patch.object(ColumnSession, '__init__', counted):
            rows = self.h.run_rows(raw)
        return rows, len(made)

    def test_default_path_matches_dedicated_paths(self):
        """各种格式、接续方式、进程数与积分间隔下，默认路径与专用通道的结果行相同。"""
        for kind in ('asc', 'blf'):
            files = self.files(kind)
            for merge in ('concatenate', 'time_order'):
                for processes in (1, 2):
                    for mode in ('actual', 'fixed', 'dbc'):
                        with self.subTest(kind=kind, merge=merge, processes=processes, mode=mode):
                            raw = self.h.config(files, processes=processes, merge=merge, mode=mode)
                            rows, made = self.run_rows(raw, lanes=False)
                            kept, kept_made = self.run_rows(raw, lanes=True)
                            self.assertEqual(rows, kept)
                            self.assertEqual(len(rows), 1)
                            # 默认走按列路径；保留开关时这份计划由专用通道处理，不建按列驱动。
                            self.assertEqual((made, kept_made), (1, 0))

    def test_selection(self):
        """判定只对专用通道本来适用的计划为真；开关关闭或保留专用通道时为假。"""
        files = self.files('blf')
        plain = execution_plan(AnalysisPlan.from_dict(deepcopy(self.h.config(files, merge='time_order'))))
        with patch.dict('os.environ', {k: v for k, v in os.environ.items() if k != 'CHRONAXIS_DIRECT_INTEGRALS'}, clear=True):
            self.assertTrue(integrals_by_columns(plain))
            with patch.object(column_session, 'COLUMN_SESSION', False):
                self.assertFalse(integrals_by_columns(plain))
            with patch.object(record_source_cursor, 'COLUMN_BLOCKS', False):
                self.assertFalse(integrals_by_columns(plain))
            # 带规则的计划本来就不走专用通道，判定为假（它照常走按列路径，不经过这个判定）。
            ruled = self.h.config(files, merge='time_order')
            ruled['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5', minimum_duration='0s',
                                   duration_comparison='>=')]
            self.assertFalse(integrals_by_columns(execution_plan(AnalysisPlan.from_dict(ruled))))
        with patch.dict('os.environ', {'CHRONAXIS_DIRECT_INTEGRALS': '1'}):
            self.assertFalse(integrals_by_columns(plain))


if __name__ == '__main__':
    unittest.main()
