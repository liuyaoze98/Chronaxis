"""PERF-COL-01/B：会话级计算按列驱动，结果与原逐组循环完全相同。

做法：同一份配置在同一份代码上各跑一次——一次走按列驱动（默认），一次把column_session.COLUMN_SESSION
置为False走原逐组循环——比较完整计算行或完整报错文字，并确认按列驱动确实被使用。另有五组直接检查：
整列表达式程序对逐点程序、整列归一化对逐值归一化、积分与时间统计的按列入口对逐点入口、
按列交付对逐点交付、失效通知并入截止的分段取最小。
输入是本测试临时目录生成的小型ASC、BLF和合成DBC（两种报文：电压/电流为整数系数；另一报文的temp为浮点系数、
level以mA为单位，与以A为单位的信号相加或比较时表达式里会自动插入单位换算），
不做性能计时。
"""
from copy import copy, deepcopy
import random
import struct
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core import expression_reference
from chronaxis.core.calculations import CalculationDefinition
from chronaxis.core.models import Interval
from chronaxis.core.scalar import _scalar_from_validated_fields as scalar
from chronaxis.core.types import QualityFlag as Q, SignalDType as D
from chronaxis.execution import column_session as module
from chronaxis.execution.calculation_values import _scalar_from_validated_column
from chronaxis.execution.raw_signal_groups import _reference_scalar
from chronaxis.execution.record_integral import RecordIntegral
from chronaxis.execution.record_time_calculation import RecordTimeCalculation
from chronaxis.execution.same_frame_integrals import compile_point_program
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.packing import pack_message_values

import test_p5_session_integrals as session_integrals

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 PowerFrame: 2 Node\n'
       ' SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node\n'
       ' SG_ Current : 8|8@1+ (1,0) [0|255] "A" Node\n'
       'BO_ 512 AuxFrame: 2 Node\n'
       ' SG_ Temp : 0|8@1+ (0.5,-40) [-40|87.5] "A" Node\n'
       ' SG_ Level : 8|8@1+ (1,0) [0|255] "mA" Node\n'
       'BA_DEF_ BO_ "GenMsgCycleTime" INT 0 100000;\n'
       'BA_ "GenMsgCycleTime" BO_ 256 125;\n'
       'BA_ "GenMsgCycleTime" BO_ 512 250;\n')
SIGNALS = (('voltage', '0x100', 'Voltage'), ('current', '0x100', 'Current'),
           ('temp', '0x200', 'Temp'), ('level', '0x200', 'Level'))
# 覆盖适用子集的全部节点：四则、取负、绝对值、比较、与或非；含除数为零、跨报文依赖。
OPERATIONS = (
    dict(name='energy', operation='integral', expr='voltage * current', unit='J'),
    dict(name='charge_energy', operation='integral', expr='voltage * current', condition='current > 5', unit='J'),
    dict(name='mixed_energy', operation='integral', expr='-(voltage * current) * abs(temp)',
         condition='current > 5 and temp < 30'),
    dict(name='ratio', operation='integral', expr='voltage / (current - 12)',
         condition='not (level >= 200) or current <= 3'),
    dict(name='hot_seconds', operation='duration', condition='temp >= 20'),
    dict(name='either_seconds', operation='duration', condition='current > 15 or temp < 0 or level == 7'),
    dict(name='both_seconds', operation='duration', condition='current != 10 and (temp > 10 or voltage < 150)'),
    dict(name='mean_power', operation='time_weighted_mean', expr='voltage * current'),
    dict(name='low_time', operation='min_time', expr='current - temp'),
    dict(name='high_time', operation='max_time', expr='current - temp', condition='voltage > 100'),
    dict(name='least', operation='sample_minimum', expr='current + level'),
    dict(name='most', operation='sample_maximum', expr='temp * 2', condition='current > 5'),
    dict(name='points', operation='sample_count', expr='voltage'),
    dict(name='average', operation='sample_mean', expr='current / voltage'),
)


def power(start, count, *, step=0.125, voltage=100, current=10, wave=0):
    """生成一串电压电流报文。

    参数: start首帧秒；count帧数；step间隔秒；voltage、current为原始字节值；
        wave大于0时电流按该周期在current与current+9之间变化。
    返回: tuple[(秒, ID, 字节)]。异常: 无。
    """
    return tuple((start + index * step, 256,
                  bytes((voltage, current + (index // wave % 2) * 9 if wave else current))) for index in range(count))


def aux(start, count, *, step=0.25, temp=120, level=7, wave=0):
    """生成一串温度液位报文。参数: 同power，temp、level为原始字节值。返回: tuple[(秒, ID, 字节)]。异常: 无。"""
    return tuple((start + index * step, 512,
                  bytes((temp + (index // wave % 2) * 40 if wave else temp, level))) for index in range(count))


def ordered(*groups):
    """把几串报文按时间排好，时间相同的保持给出的先后。参数: 各串报文。返回: tuple。异常: 无。"""
    return tuple(sorted((item for group in groups for item in group), key=lambda item: item[0]))


# 测试内部沿用旧名字concatenate、time_order区分两种接法；写进配置时换成用户取值（VOLUME-JOIN-01）。
CONFIG_MERGE = {'concatenate': 'strict_validation', 'time_order': 'merge_by_time'}


class ColumnSessionTests(unittest.TestCase):
    """按列驱动与逐组循环的完整结果相同；不适用的计划保持逐组循环。"""

    def setUp(self):
        """参数无；复用连续积分测试的临时目录与文件生成辅助，换成本测试的两报文DBC。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.h.dbc.write_text(DBC, encoding='utf-8')
        self.reason = None

    def config(self, files, *, calculations=OPERATIONS, mode='actual', ttl='1s', policy='error',
               merge='time_order', processes=1, domain=None, batch_rows=None, extras=None, backend='reference'):
        """生成只含会话级计算的配置。

        参数: files为路径项；calculations为计算项；mode为间隔方式（fixed、dbc以current为驱动）；ttl为有效期；
            policy为同信号同时间政策；merge、processes为多文件处理；domain为可选分析范围；
            batch_rows为可选读取批量；extras为{信号名: 额外声明字段}；backend为计算后端。
        返回: dict公开配置。异常: 无。
        """
        dataset = dict(name='column_session')
        if domain is not None:
            dataset['domain'] = domain
        interval = dict(mode=mode)
        if mode != 'actual':
            interval['driver'] = 'current'
        if mode == 'fixed':
            interval['value'] = '0.125s'
        execution = dict(backend=backend, process_count=processes)
        if batch_rows is not None:
            execution['batch_rows'] = batch_rows
        return dict(config_version=4, dataset=dataset,
            sources=[dict(name='bus', paths=deepcopy(files), file_merge=CONFIG_MERGE[merge], dbc_by_channel={'1': str(self.h.dbc)})],
            signals=[dict(name=name, source='bus', dtype='float64', valid_for=ttl, same_time_policy=policy,
                          field=dict(frame_id=frame, signal=signal), **(extras or {}).get(name, {}))
                     for name, frame, signal in SIGNALS],
            calculations=[dict(item, scope='session') for item in calculations],
            intervals=dict(default=interval), execution=execution, outputs=dict(tables='jsonl'))

    def run_plan(self, raw, *, columns):
        """运行一次并取完整计算行。

        参数: raw为公开配置；columns为True走按列驱动，False走逐组循环。
        返回: (计算行tuple, 按列驱动处理的批数)。异常: 原执行错误。
        """
        calls = []
        original = module.ColumnSession._run

        def counted(owner, *args):
            """原批处理入口前计数。参数: 同原入口。返回: None。异常: 原入口错误。"""
            calls.append(len(args[0]))
            return original(owner, *args)
        original_reason = module.column_session_reason

        def noted(session):
            """记下本次会话不适用按列驱动的原因。参数: 同原函数。返回: 原返回值。异常: 无。"""
            self.reason = original_reason(session)
            return self.reason
        with (patch.object(module.ColumnSession, '_run', counted), patch.object(module, 'COLUMN_SESSION', columns),
              patch.object(module, 'column_session_reason', noted)):
            work = self.h.root / ('work-' + str(len(list(self.h.root.iterdir()))) + ('c' if columns else 'g'))
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                rows = tuple(result.iter_calculations())
                budget = result.spool.budget
            self.assertEqual(budget.ram_bytes, 0)
            self.assertFalse(work.exists())
        return rows, len(calls)

    def compare(self, raw, *, used=True):
        """两条路径的完整计算行相同；按列驱动是否被使用符合预期。

        参数: raw为公开配置；used为True要求按列驱动确实处理过数据，False要求它没有被使用。
        返回: 按列驱动一侧的计算行。异常: 断言失败。
        """
        rows, calls = self.run_plan(raw, columns=True)
        reason, self.reason = self.reason, None
        old_rows, old_calls = self.run_plan(raw, columns=False)
        self.assertEqual(old_calls, 0)
        self.reason = reason
        self.assertEqual(calls > 0, used, self.reason)
        self.assertEqual(len(rows), len(old_rows))
        for row, old in zip(rows, old_rows):
            self.assertEqual(row, old)
        return rows

    def rich_frames(self):
        """一份覆盖多种情况的报文序列。

        参数: 无。返回: tuple[(秒, ID, 字节)]。异常: 无。
        内容：两种报文交错且部分同刻；电流有起伏并经过12（除数为零）；中间有超过有效期的缺口；
        缺口后温度先恢复、电流后恢复；末尾有晚于最后目标帧的其他报文。
        """
        return ordered(
            power(0.0, 40, current=3, wave=5), aux(0.0, 20, temp=100, wave=3),
            power(5.0, 8, current=12), aux(5.05, 6, temp=130, level=200),
            power(9.0, 30, voltage=70, current=8, wave=4), aux(8.0, 24, temp=60, wave=2),
            ((14.5, 768, bytes((1, 2))),))

    def test_operations_match_on_actual_intervals(self):
        """实际间隔下全部运算、条件组合、有效期缺口和末尾保持段：两条路径相同；小批量跨多次结算也相同。"""
        files = [self.h.source_file('asc', self.rich_frames())]
        rows = self.compare(self.config(files))
        self.assertEqual(len(rows), len(OPERATIONS))
        self.assertTrue(any(row.value not in (None, 0) for row in rows))
        self.assertEqual(self.compare(self.config(files, batch_rows=4)), rows)
        self.compare(self.config(files, ttl='0.3s'))
        self.compare(self.config(files, ttl='100s', domain=dict(start='1s', end='11s')))

    def test_invalid_values_and_ranges(self):
        """超范围、明示无效值、取值区间无效：依赖中途失效的截断与恢复，两条路径相同。"""
        files = [self.h.source_file('asc', self.rich_frames())]
        extras = dict(current=dict(valid_range=[0, 11]), temp=dict(invalid_values=[10.0]),
                      voltage=dict(invalid_values=[140]))
        self.compare(self.config(files, extras=extras))
        self.compare(self.config(files, extras=extras, ttl='0.3s', batch_rows=4))

    def test_fixed_and_dbc_intervals(self):
        """固定间隔与DBC周期：非驱动报文只更新最新值、其无效更新只截断上一驱动点，两条路径相同。"""
        files = [self.h.source_file('asc', self.rich_frames())]
        extras = dict(temp=dict(valid_range=[-40, 20]), level=dict(invalid_values=[200]))
        calculations = tuple(item for item in OPERATIONS
                             if item['operation'] in ('integral', 'duration', 'time_weighted_mean', 'min_time', 'max_time'))
        for mode in ('fixed', 'dbc'):
            with self.subTest(mode=mode):
                self.compare(self.config(files, calculations=calculations, mode=mode))
                # 默认批量下一批含多个驱动点：两个驱动点之间的失效通知并入前一个点的截止。
                self.compare(self.config(files, calculations=calculations, mode=mode, extras=extras))
                self.compare(self.config(files, calculations=calculations, mode=mode, extras=extras, ttl='0.2s'))
                self.compare(self.config(files, calculations=calculations, mode=mode, extras=extras, ttl='0.4s',
                                         batch_rows=4))
        # 非驱动报文落在两帧驱动报文之间且时有效时无效；批量很小时，失效通知常常落在下一批的开头，
        # 它要截断的是上一批最后一个驱动点。
        dense = [self.h.source_file('asc', ordered(
            power(0.0, 40, current=8, wave=3), aux(0.03, 60, step=0.085, temp=100, wave=2),
            aux(0.071, 20, step=0.3, level=200)))]
        for batch_rows in (2, 3, 5):
            with self.subTest(batch_rows=batch_rows):
                self.compare(self.config(dense, calculations=calculations, mode='fixed', extras=extras, ttl='0.4s',
                                         batch_rows=batch_rows))

    def test_files_formats_merges_and_processes(self):
        """ASC与BLF混合、两种多文件处理、单进程与多进程、跨多个列块：两条路径相同。"""
        first = ordered(power(0.5, 900, step=0.01, current=3, wave=7), aux(0.5, 300, step=0.03, wave=5))
        second = ordered(power(0.003, 700, step=0.013, current=12, wave=3), aux(0.2, 200, step=0.05, temp=90))
        third = ordered(power(11.0, 500, step=0.01, voltage=60, current=1, wave=4), ((30.0, 768, bytes((1, 2))),))
        for kinds in (('asc', 'asc', 'asc'), ('blf', 'asc', 'blf')):
            files = [self.h.source_file(kind, frames) for kind, frames in zip(kinds, (first, second, third))]
            for processes in (1, 2):
                with self.subTest(kinds=kinds, processes=processes):
                    self.compare(self.config(files, processes=processes, policy='last_by_sequence', ttl='0.05s'))
        ordered_files = [self.h.source_file('asc', frames) for frames in
                         (power(0.0, 600, step=0.01), power(6.0, 600, step=0.01, current=20), aux(12.5, 30))]
        for processes in (1, 2):
            with self.subTest(merge='concatenate', processes=processes):
                self.compare(self.config(ordered_files, merge='concatenate', processes=processes))

    def test_same_time_policies_and_error_text(self):
        """同刻相同值、同刻不同值取序号大者、同刻冲突报错：结果与报错文字两条路径相同。"""
        same = power(0.0, 8)
        twin = [self.h.source_file('asc', same), self.h.source_file('asc', same)]
        self.compare(self.config(twin, processes=2))
        other = [self.h.source_file('asc', same), self.h.source_file('asc', power(0.0, 8, voltage=90, current=20))]
        self.compare(self.config(other, policy='last_by_sequence', processes=2))
        message = self.h.failure(self.config(other, processes=2))
        with patch.object(module, 'COLUMN_SESSION', False):
            old = self.h.failure(self.config(other, processes=2))
        self.assertEqual(message, old)
        self.assertIn('Same signal, same time, different values', message)

    def test_sparse_and_empty_inputs(self):
        """没有目标报文、只有一条目标报文、只有非驱动报文：两条路径相同。"""
        only_other = [self.h.source_file('asc', ((0.0, 768, bytes((1, 2))), (1.0, 768, bytes((1, 2)))))]
        self.compare(self.config(only_other), used=False)
        single = [self.h.source_file('asc', ((0.0, 768, bytes((1, 2))),) + power(0.5, 1) + ((2.0, 768, bytes((1, 2))),))]
        self.compare(self.config(single))
        self.compare(self.config([self.h.source_file('asc', aux(0.0, 5))], mode='dbc',
                                 calculations=(OPERATIONS[4], OPERATIONS[1])))

    def test_plans_outside_conditions_keep_group_loop(self):
        """含where表达式的计划不满足适用条件，保持逐组循环并照常得出结果。

        带规则的计划自阶段C起适用按列驱动（阶段D起可以有多条规则），见test_column_rules与test_column_consumers。
        """
        files = [self.h.source_file('asc', self.rich_frames())]
        conditional = self.config(files, calculations=(
            dict(name='picked', operation='integral', expr='where(current > 5, current, temp)'),))
        rows, calls = self.run_plan(conditional, columns=True)
        self.assertEqual(calls, 0)
        self.assertTrue(rows)

    def test_numpy_backend_matches_group_loop(self):
        """NumPy后端（阶段C起适用）：全部运算、无效值、有效期缺口、小批量、固定与DBC间隔，两条路径相同。"""
        files = [self.h.source_file('asc', self.rich_frames())]
        rows = self.compare(self.config(files, backend='numpy'))
        self.assertTrue(any(row.value not in (None, 0) for row in rows))
        extras = dict(current=dict(valid_range=[0, 11]), temp=dict(invalid_values=[10.0]),
                      voltage=dict(invalid_values=[140]))
        self.compare(self.config(files, backend='numpy', extras=extras, ttl='0.3s', batch_rows=4))
        self.compare(self.config(files, backend='numpy', ttl='100s', batch_rows=7))
        for mode in ('fixed', 'dbc'):
            with self.subTest(mode=mode):
                self.compare(self.config(files, backend='numpy', mode=mode, calculations=OPERATIONS[:10]))

    def test_array_program_matches_point_program(self):
        """整列表达式程序与逐点程序在随机输入上逐位相同：有效性、无效原因、数值（含零的符号）。"""
        plan = AnalysisPlan.from_dict(self.config(['unused.asc'], calculations=OPERATIONS + (
            dict(name='tiny', operation='integral', expr='(voltage * current) * (temp * level)'),
            dict(name='twice', operation='integral', expr='(voltage * current) / (voltage * current)'),
            dict(name='sum', operation='integral', expr='current + level - temp * 2'),
            dict(name='chain', operation='duration', condition='0 <= current < temp and not (temp > level)'))))
        roots = [expression.root for item in plan.calculations for expression in (item.signal, item.condition)
                 if expression is not None]
        generator = random.Random(20261210)
        pool = (0.0, -0.0, 1.0, -1.0, 12.0, 0.5, 5e-324, -5e-324, 1e-200, 1e200, 1.7e308, -1.7e308, 3.0, 255.0)
        reasons = (Q.MISSING, Q.STALE, Q.OUT_OF_RANGE, Q.MISSING | Q.STALE, Q.NONFINITE)
        count, checked, unclosed = 400, 0, 0

        def walk(node):
            """遍历表达式树的全部节点。参数: node为根。返回: 节点迭代器。异常: 无。"""
            yield node
            for child in node.args:
                yield from walk(child)
        def no_leaf(node):
            """这些表达式应当整棵落在整列子集内，不该有原样求值的子树。参数: 节点。返回: 无。异常: 断言失败。"""
            self.fail('浮点表达式出现了原样求值的子树：' + node.operator)
        for root in roots:
            self.assertTrue(module._column_compilable(root))
            compiled = compile_point_program(root)
            if compiled is None:
                # 单独一个信号名或含重复子树的表达式没有逐点闭包，原路径用逐节点参考核求值；与它比较。
                unclosed += 1
                names = tuple(sorted({node.name for node in walk(root) if node.operator == 'name'}))

                def point(cell, root=root):
                    """用逐节点参考核求一个点。参数: cell为{名称: (数值, 原因)}。返回: (数值, 原因)。异常: 无。"""
                    value = expression_reference._evaluate(root, {
                        name: scalar(number, D.FLOAT64) if reason is None else scalar(None, D.FLOAT64, False, reason)
                        for name, (number, reason) in cell.items()}, {}).value
                    return (value.value, None) if value.valid else (None, value.quality)
            else:
                point, _, names = compiled
            run = module._compile_array_program(root, no_leaf)
            cells = {name: [(generator.choice(pool) if generator.random() < 0.6 else generator.uniform(-300, 300), None)
                            if generator.random() < 0.8 else (None, generator.choice(reasons))
                            for _ in range(count)] for name in names}
            context = {name: (np.array([reason is None for _, reason in column]),
                              np.array([0 if reason is None else int(reason) for _, reason in column], dtype=np.uint16),
                              np.array([0.0 if value is None else value for value, _ in column]))
                       for name, column in cells.items()}
            valid, quality, values = run(context, count)
            for index in range(count):
                number, reason = point({name: column[index] for name, column in cells.items()})
                self.assertEqual(bool(valid[index]), reason is None)
                if reason is None:
                    got = values[index].item()
                    self.assertIs(type(got), type(number))
                    if type(number) is float:
                        self.assertEqual(struct.pack('<d', got), struct.pack('<d', number))
                    else:
                        self.assertEqual(got, number)
                    self.assertEqual(int(quality[index]), 0)
                else:
                    self.assertEqual(int(quality[index]), int(reason))
                checked += 1
        self.assertGreater(checked, 5000)
        self.assertGreater(unclosed, 0)

    def test_normalizer_matches_reference(self):
        """整列归一化与逐值归一化相同：浮点列、整数列、混合列，含非有限、超范围、明示无效值和大整数。

        参考后端对照逐值的参考归一化；NumPy后端对照逐条归组对单个值所做的数组归一化。
        """
        plan = AnalysisPlan.from_dict(self.config(['unused.asc']))
        base = next(item.definition for item in plan.signals if item.definition.name == 'temp')

        def variant(**fields):
            """复制声明并直接改写若干字段，不经声明自身的单位一致性校验。

            参数: fields为要改写的字段。返回: 新的声明对象。异常: 无。
            这里只比较两种归一化在同一份声明上的结果，声明本身是否自洽不在本测试范围内。
            """
            changed = copy(base)
            for key, value in fields.items():
                object.__setattr__(changed, key, value)
            return changed
        definitions = (
            base, variant(scale=0.5, offset=-40.0), variant(scale=2, offset=1, valid_range=(-10.0, 90.0)),
            variant(invalid_values=(3, 7.5, True), invalid_ranges=((20, 25.5), (100.0, 100.0))),
            variant(scale=1e308, offset=0.0), variant(valid_range=(0, 2 ** 60)),
            variant(scale=2 ** 53 + 1), variant(invalid_ranges=((2 ** 62, 2 ** 63),)))
        floats = [0.0, -0.0, 3.0, 7.5, 20.0, 25.5, 26.0, 100.0, 1e308, -1e308, float('nan'), float('inf'),
                  float('-inf'), 5e-324, 89.99, 45.0]
        integers = [0, 3, 7, 20, 25, 26, 100, -5, 2 ** 53, 2 ** 53 + 1, -(2 ** 53) - 1, 2 ** 62, 2 ** 63 - 1, -(2 ** 63)]
        mixed = [None, True, False, 3, 7.5, 'x', 2 ** 64, 2 ** 64 - 1, -(2 ** 63) - 1, float('nan'), 100.0, 20]
        columns = (np.array(floats), np.array(integers[:9], dtype=np.int64), np.array(integers, dtype=np.int64), mixed)
        for definition in definitions:
            by_arrays = module._Normalizer(definition, 'numpy')
            for column in columns:
                valid, quality, values = by_arrays.columns('column', column, len(column))
                originals = column.tolist() if hasattr(column, 'dtype') else column
                for index, original in enumerate(originals):
                    scalar = _scalar_from_validated_column(pack_message_values(definition, (original,), 'numpy'), 0)
                    self.assertEqual(bool(valid[index]), scalar.valid, (definition.scale, original))
                    if scalar.valid:
                        self.assertEqual(struct.pack('<d', values[index].item()), struct.pack('<d', scalar.value))
                    else:
                        self.assertEqual(int(quality[index]), int(scalar.quality), (definition.scale, original))
                        self.assertEqual(values[index].item(), 0.0)
            normalizer = module._Normalizer(definition, 'reference')
            with self.assertRaises(module.AnalysisError):
                normalizer.columns('column', columns[0], len(columns[0]))
            for column in columns:
                valid, quality, values = normalizer.columns('reference', column, len(column))
                originals = column.tolist() if hasattr(column, 'dtype') else column
                for index, original in enumerate(originals):
                    scalar = _reference_scalar(definition, original)
                    self.assertEqual(bool(valid[index]), scalar.valid, (definition.scale, original))
                    if scalar.valid:
                        self.assertEqual(struct.pack('<d', values[index].item()), struct.pack('<d', scalar.value))
                    else:
                        self.assertEqual(int(quality[index]), int(scalar.quality), (definition.scale, original))
            valid, quality, _ = normalizer.columns('reference', None, 3)
            self.assertFalse(valid.any())
            self.assertEqual(set(quality.tolist()), {int(Q.MISSING)})

    def accumulator(self, operation, budget, window, *, conditioned, coverage=0.5, batch=64, kind=None):
        """建一个积分器或时间统计累计器（参考后端、实际间隔）。

        参数: operation为运算名；budget为共享预算；window为计算范围；conditioned指明是否带条件；
            coverage为覆盖率门槛；batch为逐点入口的结算批量；kind为可选的替代类（测试用子类）。
        返回: 累计器，测试结束时关闭。异常: 构造错误。
        """
        spec = CalculationDefinition('x', operation, window, 'report', None, minimum_coverage=coverage)
        if operation == 'integral':
            target = (kind or RecordIntegral)(budget, spec, 'W', D.FLOAT64, None, backend='reference',
                                              batch_intervals=batch, conditioned=conditioned)
        else:
            dtype, unit = (D.BOOL, '1') if operation == 'duration' else (D.FLOAT64, 'W')
            target = (kind or RecordTimeCalculation)(budget, spec, unit, dtype, None, backend='reference',
                                                     batch_intervals=batch, conditioned=conditioned,
                                                     work_dir=self.h.root)
        self.addCleanup(target.close)
        return target

    def assert_same_accumulation(self, first, second, note):
        """两个累计器的内部合计与最终结果相同。

        参数: first、second为同一运算的两个累计器；note为失败时显示的场景。返回: None。异常: 断言失败。
        时间加权均值另比较暂存的“值与权重”字节；时间统计另比较归约核里的时长、区间数与极值候选。
        """
        second._flush()
        for name in ('_covered_ns', '_known_ns', '_selected_ns', '_selected_unknown_ns', '_false_ns',
                     '_quality', '_coverage_value_ns', '_last_time', '_rows'):
            self.assertEqual(getattr(first, name), getattr(second, name), (name, note))
        if isinstance(first, RecordTimeCalculation):
            for name in ('_value_duration', '_selected_duration', '_terms', '_candidate'):
                left, right = getattr(first._reduction, name), getattr(second._reduction, name)
                self.assertEqual(left, right, (name, note))
                # 正零与负零相等但不是同一个值：极值候选须连符号一致。
                self.assertEqual(repr(left), repr(right), (name, note))
            self.assertEqual(first._record_count, second._record_count, note)
            stored = []
            for owner in (first, second):
                if owner._file is None:
                    stored.append(b'')
                else:
                    owner._file.seek(0)
                    stored.append(owner._file.read())
            self.assertEqual(stored[0], stored[1], note)
        self.assertEqual(first.finish(), second.finish(), note)

    def test_column_entry_matches_point_entry(self):
        """积分器与时间统计的按列入口和逐点入口在随机驱动点上结果相同：含截止、失效通知、无效值、三态条件、
        窗口裁剪、面积溢出与下溢、正负零、不同的分批方式。"""
        generator = random.Random(20261211)
        numbers = (0.0, -0.0, 1.0, -2.5, 300.0, 1e-300, 5e-324, 1.7e308, -1.7e308, 12.0, 0.125)
        reasons = (Q.MISSING, Q.STALE, Q.OUT_OF_RANGE, Q.NONFINITE)

        def scalar_of(kind):
            """随机生成一个数值或BOOL标量。参数: kind为D.FLOAT64或D.BOOL。返回: ScalarValue。异常: 无。"""
            if generator.random() < 0.15:
                return scalar(None, kind, False, generator.choice(reasons))
            return scalar(generator.choice(numbers) if kind is D.FLOAT64 else generator.random() < 0.6, kind)
        cases = 0
        for operation in ('integral', 'duration', 'min_time', 'max_time', 'time_weighted_mean'):
            dtype = D.BOOL if operation == 'duration' else D.FLOAT64
            for conditioned in (False, True):
                for trial in range(24):
                    step = generator.choice((1, 1000, 10 ** 9, 10 ** 12, 3 * 10 ** 14))
                    count = generator.randrange(1, 60)
                    times, current = [], generator.randrange(-5, 5) * step
                    for _ in range(count):
                        current += generator.randrange(1, 4) * step
                        times.append(current)
                    window = Interval(times[0] - step if trial % 3 else times[len(times) // 3],
                                      times[-1] + step if trial % 2 else times[-1] - (times[-1] - times[0]) // 4)
                    points = [(time, scalar_of(dtype),
                               time + generator.randrange(0, 3 * step) if generator.random() < 0.4 else None,
                               scalar_of(D.BOOL) if conditioned else None,
                               time + generator.randrange(0, 3 * step) if conditioned and generator.random() < 0.4 else None)
                              for time in times]
                    # 每个点之后可能有一次失效通知，时刻不早于该点。
                    notices = [(time + generator.randrange(0, 2 * step), generator.random() < 0.5 and conditioned)
                               if generator.random() < 0.3 else None for time in times]
                    budget = ResourceBudget()
                    coverage = 0.5 if trial % 2 else 0.0
                    by_point = self.accumulator(operation, budget, window, conditioned=conditioned, coverage=coverage,
                                                batch=generator.choice((1, 3, 64)))
                    by_column = self.accumulator(operation, budget, window, conditioned=conditioned, coverage=coverage)
                    self.assertTrue(by_column.accepts_columns)
                    for point, notice in zip(points, notices):
                        options = dict(conditions=(point[3],), condition_valid_until_ns=(point[4],)) if conditioned else {}
                        by_point.consume((point[:3],), **options)
                        if notice is not None:
                            by_point.expire_at(notice[0], condition=notice[1])
                    start = 0
                    while start < count:
                        stop = min(count, start + generator.randrange(1, 9))
                        batch = points[start:stop]
                        merged = []
                        for index in range(start, stop):
                            value_deadline, condition_deadline = points[index][2], points[index][4]
                            if notices[index] is not None and index < stop - 1:
                                # 批内两点之间的失效通知并入前一个点的截止，与按列驱动的做法相同。
                                moment, on_condition = notices[index]
                                if on_condition:
                                    condition_deadline = moment if condition_deadline is None else min(moment, condition_deadline)
                                else:
                                    value_deadline = moment if value_deadline is None else min(moment, value_deadline)
                            merged.append((value_deadline, condition_deadline))

                        def columns(position, deadlines):
                            """把一批点的某一列标量做成按列入口的五个数组。参数: 行内位置与截止list。返回: tuple。异常: 无。"""
                            items = [point[position] for point in batch]
                            kind = np.float64 if items[0].dtype is D.FLOAT64 else bool
                            return (np.array([item.valid for item in items]),
                                    np.array([int(item.quality) for item in items], dtype=np.uint16),
                                    np.array([item.value if item.valid else 0 for item in items], dtype=kind),
                                    np.array([item is not None for item in deadlines]),
                                    np.array([0 if item is None else item for item in deadlines], dtype=np.int64))
                        by_column.consume_columns(
                            np.array(times[start:stop], dtype=np.int64), columns(1, [item[0] for item in merged]),
                            points[stop - 1],
                            condition=columns(3, [item[1] for item in merged]) if conditioned else None)
                        if notices[stop - 1] is not None:
                            by_column.expire_at(notices[stop - 1][0], condition=notices[stop - 1][1])
                        start = stop
                    self.assert_same_accumulation(by_column, by_point, (operation, conditioned, trial))
                    cases += 1
        self.assertEqual(cases, 240)

    def test_time_extreme_keeps_first_of_equal_values(self):
        """时间极值遇到相等的候选（正零与负零）时保留最先出现的那个，批内与跨批都与逐点入口相同。"""
        window = Interval(0, 10 ** 10)
        for operation in ('min_time', 'max_time'):
            # 首尾不同的序列才能区分“保留最先的”与“保留最后的”。
            for values in ((0.0, -0.0, -0.0), (-0.0, 0.0, 0.0), (0.0, -0.0, 0.0, -0.0), (-0.0, -0.0, 0.0, 0.0)):
                for size in (1, 2, 4):
                    budget = ResourceBudget()
                    by_point = self.accumulator(operation, budget, window, conditioned=False)
                    by_column = self.accumulator(operation, budget, window, conditioned=False)
                    # 末尾多一个点只用来结束最后一个区间，它自己不成为候选。
                    points = [(index * 10 ** 9, scalar(number, D.FLOAT64), None, None, None)
                              for index, number in enumerate(values + (7.0,))]
                    for point in points:
                        by_point.consume((point[:3],))
                    for start in range(0, len(points), size):
                        batch = points[start:start + size]
                        count = len(batch)
                        by_column.consume_columns(
                            np.array([point[0] for point in batch], dtype=np.int64),
                            (np.ones(count, dtype=bool), np.zeros(count, dtype=np.uint16),
                             np.array([point[1].value for point in batch]), np.zeros(count, dtype=bool),
                             np.zeros(count, dtype=np.int64)), batch[-1])
                    self.assertEqual(repr(by_column._reduction._candidate), repr(values[0]))
                    self.assert_same_accumulation(by_column, by_point, (operation, values, size))

    def test_delivery_by_columns_matches_delivery_by_points(self):
        """同一批驱动点和失效通知，交给累计器的按列入口与逐点入口，累计结果相同。

        失效通知的时刻放在两个驱动点之间、一批的开头（属于上一批最后一个点）和一批的末尾，
        检查“并入前一个点的截止”和“最后一个点用显式通知”两种处理。
        """
        generator = random.Random(20261212)
        session = object.__new__(module.ColumnSession)
        window = Interval(0, 10 ** 12)
        for operation in ('integral', 'duration', 'min_time', 'max_time', 'time_weighted_mean'):
            base = RecordIntegral if operation == 'integral' else RecordTimeCalculation
            point_only = type('PointOnly', (base,), {'accepts_columns': False})
            kind = D.BOOL if operation == 'duration' else D.FLOAT64
            for conditioned in (False, True):
                for trial in range(12):
                    budget = ResourceBudget()
                    targets = [self.accumulator(operation, budget, window, conditioned=conditioned, batch=4, kind=item)
                               for item in (None, point_only)]
                    self.assertTrue(targets[0].accepts_columns)
                    current = 0
                    for batch in range(generator.randrange(1, 5)):
                        groups = generator.randrange(1, 30)
                        times, previous = [], current
                        for _ in range(groups):
                            current += generator.randrange(2, 2000) * 1000
                            times.append(current)
                        times = np.array(times, dtype=np.int64)
                        earlier = np.concatenate(([previous], times[:-1]))
                        rows = np.flatnonzero([generator.random() < 0.5 for _ in range(groups)])

                        def result(dtype):
                            """造一个表达式在本批的求值结果。参数: dtype为D.FLOAT64或D.BOOL。返回: dict。异常: 无。"""
                            count = len(rows)
                            valid = np.array([generator.random() < 0.85 for _ in range(count)], dtype=bool)
                            values = (np.array([generator.choice((0.0, -0.0, 1.5, -40.0, 1e300)) for _ in range(count)])
                                      if dtype is D.FLOAT64
                                      else np.array([generator.random() < 0.6 for _ in range(count)], dtype=bool))
                            has_deadline = np.array([generator.random() < 0.4 for _ in range(count)], dtype=bool)
                            expired = np.array([generator.random() < 0.4 for _ in range(groups)], dtype=bool)
                            # 失效时刻落在上一组之后、本组（含）之前；第一批第一组之前没有驱动点，通知不起作用。
                            expired_at = np.array([generator.randrange(int(low) + 1, int(high) + 1)
                                                   for low, high in zip(earlier, times)], dtype=np.int64)
                            return dict(rows=rows, moments=times[rows], dtype=dtype, valid=valid,
                                        quality=np.where(valid, 0, int(Q.MISSING)).astype(np.uint16), values=values,
                                        has_deadline=has_deadline & valid,
                                        deadline=times[rows] + np.array([generator.randrange(0, 4000000)
                                                                         for _ in range(count)], dtype=np.int64),
                                        expired=expired, expired_at=expired_at, times=None, scalars=None, deadlines=None, boxed=False)
                        value, condition = result(kind), result(D.BOOL) if conditioned else None
                        for target in targets:
                            # 每个累计器各用一份结果：逐点入口会在结果里缓存对象。
                            session._deliver(target, dict(value), None if condition is None else dict(condition), None)
                    self.assert_same_accumulation(targets[0], targets[1], (operation, conditioned, trial))

    def test_long_span_uses_point_entry_then_returns_to_columns(self):
        """一批的时间跨度达到2的53次方纳秒时改走逐点入口（整数时长转成浮点不再无损），之后的批回到按列入口；
        两种入口交替使用的累计结果与全程逐点相同。"""
        session = object.__new__(module.ColumnSession)
        far = 1 << 53
        window = Interval(0, far + 10 ** 11)
        for operation in ('integral', 'duration', 'time_weighted_mean'):
            base = RecordIntegral if operation == 'integral' else RecordTimeCalculation
            point_only = type('PointOnly', (base,), {'accepts_columns': False})
            budget = ResourceBudget()
            targets = [self.accumulator(operation, budget, window, conditioned=False, batch=4, kind=item)
                       for item in (None, point_only)]
            calls = []
            original = targets[0].consume
            targets[0].consume = lambda rows, **options: (calls.append(len(rows)), original(rows, **options))[1]
            for times in ((0, 10 ** 9), (far + 5 * 10 ** 9,), (far + 6 * 10 ** 9, far + 7 * 10 ** 9)):
                moments = np.array(times, dtype=np.int64)
                count = len(times)
                values = (np.array([True, False][:count]) if operation == 'duration'
                          else np.array([2.0, 3.0][:count]))
                value = dict(rows=np.arange(count), moments=moments, dtype=D.BOOL if operation == 'duration' else D.FLOAT64,
                             valid=np.ones(count, dtype=bool), quality=np.zeros(count, dtype=np.uint16), values=values,
                             has_deadline=np.zeros(count, dtype=bool), deadline=np.zeros(count, dtype=np.int64),
                             expired=np.zeros(count, dtype=bool), expired_at=np.zeros(count, dtype=np.int64),
                             times=None, scalars=None, deadlines=None, boxed=False)
                self.assertEqual(module.ColumnSession._span_fits(targets[0], moments), times[0] != far + 5 * 10 ** 9)
                for target in targets:
                    session._deliver(target, dict(value), None, None)
            # 只有跨度过大的那一批走了逐点入口。
            self.assertEqual(calls, [1])
            self.assert_same_accumulation(targets[0], targets[1], operation)

    def test_segment_minimum_and_expiry(self):
        """分段取最小在空段、末段和无通知时的结果；到期时刻在int64边界上的可表示性。"""
        result = dict(expired=np.array([False, True, False, True, True, False]),
                      expired_at=np.array([10, 20, 30, 40, 35, 60], dtype=np.int64))
        cuts = lambda bounds: module.ColumnSession._cuts(*module.ColumnSession._segment_minimum(result, bounds, 6))
        self.assertEqual(cuts(np.array([0, 1, 3, 6])), [None, 20, 35, None])
        self.assertEqual(cuts(np.array([0])), [20])
        self.assertEqual(module.ColumnSession._merged(None, None), None)
        self.assertEqual(module.ColumnSession._merged(5, None), 5)
        self.assertEqual(module.ColumnSession._merged(None, 7), 7)
        self.assertEqual(module.ColumnSession._merged(9, 7), 7)
        times = np.array([0, 10, -(2 ** 62)], dtype=np.int64)
        for valid_for in (1, 2 ** 63 - 11, 2 ** 63 - 10, 2 ** 63 + 5, 2 ** 64, 2 ** 65):
            reach, expires = module.ColumnSession._expiry(times, valid_for)
            for index, moment in enumerate(times.tolist()):
                self.assertEqual(bool(reach[index]), moment + valid_for < 2 ** 63)
                if reach[index]:
                    self.assertEqual(int(expires[index]), moment + valid_for)


if __name__ == '__main__':
    unittest.main()
