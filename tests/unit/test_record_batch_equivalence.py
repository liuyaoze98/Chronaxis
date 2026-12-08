"""PERF-RULE-01：逐组处理提速前后的做法逐项对照，结果必须完全相同。

覆盖四处改动：单条报文值直接归一化、参考后端闭包求值、规则点值与右侧值合并查询、
同一完整组内同一表达式共用一次求值，以及规则条件点成批推给检测器。每项都用
原做法在同一输入上算出对照结果，不用手写期望代替原实现。
"""

from configuration_fixtures import current_fixture

from itertools import product
from math import inf, nan
import unittest

from chronaxis import AnalysisPlan
from chronaxis.core import expression_reference
from chronaxis.core.binding import SignalDefinition
from chronaxis.core.expression import validate_expression
from chronaxis.core.types import QualityFlag as Q, SignalDType as D
from chronaxis.core.numeric import ScalarValue
from chronaxis.execution.calculation_values import _scalar_from_validated_column
from chronaxis.execution.driver_expression import DriverExpression
from chronaxis.execution.groups import DecodedTimeGroup
from chronaxis.execution.raw_signal_groups import _reference_scalar
from chronaxis.execution.record_rule_timeline import RecordRuleTimeline
from chronaxis.execution.same_frame_integrals import compile_point_program
from chronaxis.execution.state import LatestSignalState
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.packing import pack_message_values
from test_stream_state import make_sample


def float_config(rule=None, *, age=150, end=1000):
    """给出两个float64信号a、b的内存计划配置。

    参数: rule为可选规则字典；age为两信号有效期纳秒；end为请求终点纳秒。
    返回: dict，可交AnalysisPlan.from_dict。异常: 无。
    """
    raw = dict(config_version=4,
        dataset=dict(name='sample', entity='device', session='session', domain=dict(start='0ns', end=f'{end}ns')),
        sources=[dict(name='input', source_type='memory', time=dict(time_type='relative', unit='ns', origin='clock'),
                      rows=[dict(time='0ns', values={'a': 1.0, 'b': 2.0})])],
        signals=[dict(name=name, source='input', field=name, dtype='float64', unit='V', valid_for=f'{age}ns')
                 for name in ('a', 'b')],
        execution=dict(batch_rows=2, result_buffer_rows=1, memory_budget_bytes=256 * 1024 ** 2, backend='reference'),
        outputs=dict(tables='jsonl'), metadata=dict(device_label='school', data_kind='synthetic'))
    if rule is not None:
        raw['rules'] = [rule]
    return raw


def fields(value):
    """取标量全部字段及取值类型，供逐项比较。参数: ScalarValue。返回: tuple。异常: 无。"""
    return (type(value.value), value.value, value.dtype, value.valid, int(value.quality),
            value.labels, value.code, value.partial)


class ReferenceScalarTests(unittest.TestCase):
    """单条报文值直接归一化，与“建一元素数组再取回”的原做法逐字段相同。"""

    def test_matches_array_round_trip(self):
        """数值、BOOL声明在缺失、非有限、超宽、越界、显式无效和换算下都相同。"""
        definitions = (
            SignalDefinition('f', 'input', 'f', D.FLOAT64, 'raw', 100, scale=0.5, offset=-1,
                             valid_range=(-10, 10), invalid_values=(255,)),
            SignalDefinition('g', 'input', 'g', D.FLOAT64, 'V', 100),
            SignalDefinition('i', 'input', 'i', D.INT64, 'raw', 100, scale=2),
            SignalDefinition('u', 'input', 'u', D.UINT64, 'count', 100),
            SignalDefinition('p', 'input', 'p', D.BOOL, '1', 100),
            SignalDefinition('q', 'input', 'q', D.BOOL, '1', 100, choices=((0, False), (1, True))),
        )
        originals = (None, 0, 1, -1, 255, 3.5, -0.0, 1e308, -1e308, 1e-320, nan, inf, -inf,
                     (1 << 63) - 1, 1 << 63, (1 << 64) - 1, 1 << 64, -(1 << 63), -(1 << 63) - 1,
                     (1 << 53) + 1, True, False, 'x')
        for definition, original in product(definitions, originals):
            with self.subTest(definition=definition.name, original=original):
                try:
                    expected = _scalar_from_validated_column(
                        pack_message_values(definition, (original,), 'reference'), 0)
                except Exception as error:
                    with self.assertRaises(type(error)):
                        _reference_scalar(definition, original)
                    continue
                self.assertEqual(fields(_reference_scalar(definition, original)), fields(expected))


class CompiledProgramTests(unittest.TestCase):
    """闭包求值与逐节点参考核在各种有效、无效输入组合下取值、有效性和原因都相同。"""

    def test_matches_reference_evaluator(self):
        """比较、与或非、四则、取负与绝对值的组合，对照参考核_evaluate的结果。"""
        plan = AnalysisPlan.from_dict(current_fixture(float_config()))
        texts = ('a > 0', 'a >= b', 'a < b * 2', 'a == b', 'a != 0', 'a <= -1',
                 'a > 0 and b < 1', 'a > 0 or b > 0', 'not (a > b)', 'a / b > 1',
                 '(a > 0 and b > 0) or not (a == b)', 'abs(a) > 1', '-a > b',
                 'a * b', 'a - b / 2', 'abs(a - b)', 'a > 0 and (b > 0 or a < b) and not (b == 0)')
        values = (ScalarValue(2.5, D.FLOAT64), ScalarValue(-0.0, D.FLOAT64), ScalarValue(0.0, D.FLOAT64),
                  ScalarValue(1e308, D.FLOAT64), ScalarValue(-3.0, D.FLOAT64), ScalarValue(1e-320, D.FLOAT64),
                  ScalarValue(None, D.FLOAT64, False, Q.MISSING), ScalarValue(None, D.FLOAT64, False, Q.STALE),
                  ScalarValue(None, D.FLOAT64, False, Q.MISSING | Q.STALE))
        for text in texts:
            expression = validate_expression(text, plan.bindings)
            compiled = compile_point_program(expression.root)
            self.assertIsNotNone(compiled, text)
            program, dtype, names = compiled
            self.assertEqual(set(names), set(expression.dependencies))
            for a, b in product(values, repeat=2):
                with self.subTest(text=text, a=a, b=b):
                    context = {'a': a, 'b': b}
                    expected = expression_reference._evaluate(expression.root, context, {}).value
                    number, reason = program({name: (item.value, None) if item.valid else (None, item.quality)
                                              for name, item in context.items()})
                    actual = (ScalarValue(number, dtype) if reason is None
                              else ScalarValue(None, dtype, False, reason))
                    self.assertEqual(fields(actual), fields(expected))

    def test_outside_subset_is_not_compiled(self):
        """裸信号名和整数信号表达式不编译，仍交参考核。"""
        raw = float_config()
        raw['signals'].append(dict(name='n', source='input', field='n', dtype='int64', unit='count', valid_for='150ns'))
        raw['sources'][0]['rows'][0]['values']['n'] = 1
        plan = AnalysisPlan.from_dict(current_fixture(raw))
        for text in ('a', 'n > 1', 'n + 1'):
            self.assertIsNone(compile_point_program(validate_expression(text, plan.bindings).root), text)


class DriverQueryTests(unittest.TestCase):
    """规则合并查询、跨实例共用求值与原来的分别查询、独立求值结果相同。"""

    POINTS = ((0, 2.0, 1.0), (40, None, 1.0), (100, 3.0, 4.0), (100.5, None, None), (400, -1.0, 0.5),
              (450, 0.0, 0.0), (700, 5.0, None), (900, 5.0, 5.0))

    def drive(self, text, check):
        """逐组提交a、b并在每组后调用check。

        参数: text为表达式；check(state, ends, time, expressions)在每组提交后执行。
        返回: None。异常: 原求值错误。末组同时登记来源终点900，覆盖终点同刻查询。
        """
        plan = AnalysisPlan.from_dict(current_fixture(float_config()))
        budget = ResourceBudget()
        state = LatestSignalState(budget, tuple(s.definition for s in plan.signals), 'session')
        ends = {}
        expressions = [DriverExpression(validate_expression(text, plan.bindings), state, None,
                                        backend='reference', observation_ends=ends) for _ in range(2)]
        try:
            sequence = 0
            for time, a, b in self.POINTS:
                if type(time) is not int:
                    continue
                samples = []
                for name, raw in (('a', a), ('b', b)):
                    samples.append(make_sample(state.definitions[name], time, sequence, raw))
                    sequence += 1
                if time == 900:
                    ends['input'] = 900
                state.apply(DecodedTimeGroup(time, tuple(samples)))
                check(state, ends, time, expressions)
        finally:
            for expression in expressions:
                expression.close()
            state.close()
        self.assertEqual(budget.ram_bytes, 0)

    def test_point_right_matches_two_queries(self):
        """组时刻、组间、有效期到期点及来源终点同刻，合并查询等于两次分别查询。"""
        for text in ('a > 1', 'a > 0 and b > 0', 'a * b', 'a > 0 or b > 2'):
            def check(state, ends, time, expressions):
                """在本组时刻及其后几个时刻对照。参数: 状态/终点/时刻/表达式。返回: None。异常: 断言错误。"""
                expression = expressions[0]
                for query in (time, time + 1, time + 150, time + 149):
                    if query > 900 and ends:
                        continue
                    point, _ = expression.evaluate_at(query, continuous=False)
                    right, deadline = expression.evaluate_at(query)
                    merged = expression.evaluate_point_right(query)
                    self.assertEqual((fields(merged[0]), fields(merged[1]), merged[2]),
                                     (fields(point), fields(right), deadline), (text, query))
            with self.subTest(text=text):
                self.drive(text, check)

    def test_shared_evaluation_matches_independent(self):
        """两个同身份实例共用本组结果，与清掉共用表后各自求值的结果及失效时刻相同。"""
        for text in ('a > 1', 'a * b', 'a > 0 and b > 0'):
            seen = []

            def check(state, ends, time, expressions):
                """第一个实例正常求值，第二个先清共用表再独立求值，两者对照。参数同drive。返回: None。异常: 断言错误。"""
                first = expressions[0].evaluate()
                shared = state._expression_memo.copy()
                state._expression_memo_revision, state._expression_memo = None, {}
                second = expressions[1].evaluate()
                state._expression_memo = shared
                self.assertEqual(repr(first), repr(second), text)
                self.assertEqual(expressions[0].invalidated_at, expressions[1].invalidated_at, text)
                seen.append(first)

            with self.subTest(text=text):
                self.drive(text, check)
                self.assertTrue(any(item is not None for item in seen))

    def test_second_instance_reuses_result(self):
        """第二个同身份实例直接取共用结果，返回同一对象且失效时刻一致。"""
        def check(state, ends, time, expressions):
            """先后调用两个实例。参数同drive。返回: None。异常: 断言错误。"""
            first, second = expressions[0].evaluate(), expressions[1].evaluate()
            self.assertIs(first, second)
            self.assertEqual(expressions[0].invalidated_at, expressions[1].invalidated_at)
        self.drive('a > 1', check)


class BatchedTicksTests(unittest.TestCase):
    """规则条件点成批推送与逐点推送得到相同事件、规则概况和预算归零。"""

    def run_case(self, rule, points, *, batch, age=150, end=1000, observed_end=None, explicit_end=False):
        """逐组驱动规则时间线。

        参数: rule规则字典；points为(时间, a值)序列；batch是否成批；age有效期；end请求终点；
            observed_end来源实际终点，省略为末点时间；explicit_end为True时用显式请求范围0到end，
            否则与省略范围的运行相同：范围从首点开始，随每组读到的时间推进。
        返回: (事件tuple, 规则概况)。异常: 原执行错误。
        """
        plan = AnalysisPlan.from_dict(current_fixture(float_config(rule, age=age, end=end)))
        if not explicit_end:
            from dataclasses import replace
            from chronaxis.core.models import Interval
            first = points[0][0]
            plan = replace(plan, dataset=replace(plan.dataset, domain=Interval(first, first), domain_explicit=False))
        budget = ResourceBudget()
        state = LatestSignalState(budget, tuple(s.definition for s in plan.signals), 'session')
        events, ends = [], {}
        owner = RecordRuleTimeline(plan, plan.rules[0], state, budget, None, None, ends, events.append,
                                   batch_ticks=batch)
        try:
            owner.begin(points[0][0])
            for index, (time, value) in enumerate(points):
                if not explicit_end:
                    owner.extend_observation(time)
                if index == len(points) - 1:
                    ends['input'] = time if observed_end is None else observed_end
                owner.before_group(time)
                definition = state.definitions['a']
                state.apply(DecodedTimeGroup(time, (make_sample(definition, time, index, value),)))
                owner.after_group(time)
            if not explicit_end and observed_end is not None:
                owner.extend_observation(observed_end)
            owner.finish(points[-1][0] if observed_end is None else observed_end)
            return tuple(events), owner.outcome()
        finally:
            owner.close()
            state.close()
            self.assertEqual(budget.ram_bytes, 0)

    def test_batched_matches_single(self):
        """持续/边沿/启动抑制规则，在有效期缺口、未知值、终点截断与长序列下两种推送相同。"""
        rules = (
            dict(name='r', rule_type='condition_duration', duration_comparison='>=', condition='a > 1', minimum_duration='0ns'),
            dict(name='r', rule_type='condition_duration', duration_comparison='>=', condition='a > 1', minimum_duration='100ns'),
            dict(name='r', rule_type='condition_duration', duration_comparison='>', condition='a > 1', minimum_duration='100ns'),
            dict(name='r', rule_type='condition_duration', duration_comparison='>=', condition='a > 1', minimum_duration='100ns',
                 selection_origin='confirmed'),
            dict(name='r', rule_type='rising_edge', condition='a > 1'),
            dict(name='r', rule_type='falling_edge', condition='a > 1'),
            dict(name='r', rule_type='start_only', condition='a > 1', window_duration='250ns'),
        )
        long = tuple((10 * index, 2.0 if (index // 7) % 3 else 0.5) for index in range(90))
        cases = (
            dict(points=((0, 2.0), (120, 2.0), (300, 2.0), (900, 0.5))),
            dict(points=((0, 2.0), (500, 2.0), (600, 0.5))),
            dict(points=((0, 2.0), (50, None), (60, 2.0), (200, 2.0), (210, 0.5), (220, 3.0))),
            dict(points=((0, 0.5), (100, 2.0), (180, 2.0), (260, 2.0)), observed_end=400),
            dict(points=((0, 2.0), (100, 2.0), (1000, 2.0)), explicit_end=True),
            dict(points=long),
            dict(points=long, age=15),
        )
        for rule, case in product(rules, cases):
            with self.subTest(rule=rule, case=case['points'][:3]):
                single = self.run_case(rule, batch=False, **case)
                batched = self.run_case(rule, batch=True, **case)
                self.assertEqual(batched, single)

    def test_batching_only_for_supported_rules(self):
        """防抖规则即使调用方允许也不成批。"""
        plan = AnalysisPlan.from_dict(current_fixture(float_config(
            dict(name='r', rule_type='debounce', condition='a > 1', enter_delay='10ns', exit_delay='10ns'))))
        budget = ResourceBudget()
        state = LatestSignalState(budget, tuple(s.definition for s in plan.signals), 'session')
        owner = RecordRuleTimeline(plan, plan.rules[0], state, budget, None, None, {}, list().append, batch_ticks=True)
        try:
            self.assertFalse(owner._batching)
        finally:
            owner.close()
            state.close()


if __name__ == '__main__':
    unittest.main()
