"""计划编译里的跳转规则（TRANSITION-01/A1）：transition各字段的解析、结果类型、时间依据限制、报错位置与说明文字。

2026-12-18 | [school] liuyaoze。
输入: 测试里直接写的配置字典（合成的内存来源，不是车辆数据）。
输出: 对RulePlan里两侧条件、保持时长、无报文一侧、结果是时刻还是一段的断言，以及各种写错时报错位置和错误码的断言。
预期依据: Docs/Decisions/TRANSITION-01.md的八项决定。
约束: 只编译计划，不运行分析；只有“展开默认值”一项往临时目录写一份配置文件。
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError
from chronaxis.configuration.explanation import explanation_text
from chronaxis.core.transition import TransitionSpec
from chronaxis.planning.models import RulePlan

BASIC = dict(from_condition='mode == 0', to_condition='mode == 0xAA')


def config(rule: dict, *, default_interval: dict | None = None) -> dict:
    """拼一份只有一条跳转规则的最小配置。

    参数: rule为规则里除name、rule_type以外的字段；default_interval为intervals.default，省略时不写intervals。
    返回: 配置字典：一个内存来源、一个整数信号mode、一个派生信号shifted、一条名为jump的规则。异常: 无。
    """
    rows = [dict(time=f'{second}s', values=dict(mode=value)) for second, value in enumerate((0, 0, 170, 170, 0))]
    result = dict(config_version=4, dataset=dict(name='transition'),
                  sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
                  signals=[dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s')],
                  derived=dict(shifted=dict(expr='mode + 1')),
                  rules=[dict(dict(name='jump', rule_type='transition'), **rule)])
    if default_interval is not None:
        result['intervals'] = dict(default=default_interval)
    return result


def compiled(rule: dict, **options) -> AnalysisPlan:
    """编译配置。参数: 同config。返回: AnalysisPlan。异常: PlanValidationError原样传出。"""
    return AnalysisPlan.from_dict(config(rule, **options))


class TransitionPlanningTests(unittest.TestCase):
    """跳转规则在计划编译阶段的全部行为；每个用例各自编译一份独立计划。"""

    def rejected(self, rule: dict, path: str, code: str = 'invalid_config', **options) -> PlanValidationError:
        """要求编译被拒绝，并核对报错位置与错误码。

        参数: rule、options同config；path为期望的配置位置；code为期望的错误码。
        返回: 捕获的PlanValidationError，供用例继续核对说明文字。异常: 没有被拒绝或位置、错误码不符时断言失败。
        """
        with self.assertRaises(PlanValidationError) as caught:
            compiled(rule, **options)
        self.assertIn(f'{path} [{code}]', str(caught.exception))
        return caught.exception

    def test_two_conditions_without_durations_give_a_point_rule(self):
        """只写两个条件：保持时长都是0，结果是一个时刻。参数: 无。返回: None。异常: 断言。"""
        rule = compiled(BASIC).rules[0]
        self.assertEqual(rule.rule_type, 'transition')
        self.assertEqual(rule.transition, TransitionSpec(0, 0, None, None))
        self.assertFalse(rule.transition.segment)
        # 结果是时刻：窗口、计数与配对按点事件规则对待它。
        self.assertEqual(rule.temporal_rule_type, 'rising_edge')
        self.assertEqual((rule.condition.text, rule.exit_condition.text), ('mode == 0', 'mode == 0xAA'))
        self.assertEqual(rule.dependencies, ('mode',))

    def test_either_duration_gives_an_activity_rule(self):
        """写了任一保持时长：结果是一段，时长按纳秒保存。参数: 无。返回: None。异常: 断言。"""
        for durations, expected in ((dict(from_minimum_duration='2s'), (2_000_000_000, 0)),
                                    (dict(to_minimum_duration='500ms'), (0, 500_000_000)),
                                    (dict(from_minimum_duration='2s', to_minimum_duration='1s'), (2_000_000_000, 1_000_000_000))):
            with self.subTest(durations=durations):
                rule = compiled(dict(BASIC, **durations)).rules[0]
                self.assertEqual((rule.transition.from_minimum_ns, rule.transition.to_minimum_ns), expected)
                self.assertTrue(rule.transition.segment)
                self.assertEqual(rule.temporal_rule_type, 'condition_duration')
        # 写成0s与不写相同，结果仍是一个时刻。
        self.assertEqual(compiled(dict(BASIC, from_minimum_duration='0s', to_minimum_duration='0s')).rules[0].temporal_rule_type,
                         'rising_edge')

    def test_no_data_side_names_a_signal_and_keeps_its_presence_condition(self):
        """无报文一侧：记下信号名，条件换成“该信号有值”的条件。参数: 无。返回: None。异常: 断言。"""
        lost = compiled(dict(from_condition='mode == 0xAA', to_no_data='mode', to_minimum_duration='5s')).rules[0]
        self.assertEqual((lost.transition.from_no_data, lost.transition.to_no_data), (None, 'mode'))
        self.assertEqual(lost.exit_condition.text, 'mode == mode')
        self.assertEqual(lost.condition.text, 'mode == 0xAA')
        back = compiled(dict(from_no_data='mode', to_condition='mode == 0')).rules[0]
        self.assertEqual((back.transition.from_no_data, back.transition.to_no_data), ('mode', None))
        self.assertEqual(back.condition.text, 'mode == mode')
        self.assertEqual(back.dependencies, ('mode',))

    def test_each_wrong_field_is_reported_at_its_own_place(self):
        """每种写错都指到具体字段。参数: 无。返回: None。异常: 断言。"""
        cases = (
            # 两种写法都没写、都写了：提示只写其中一个。
            (dict(to_condition='mode == 1'), '$.rules[0].from_condition', 'missing_field'),
            (dict(from_condition='mode == 0'), '$.rules[0].to_condition', 'missing_field'),
            (dict(BASIC, from_no_data='mode'), '$.rules[0].from_condition', 'invalid_config'),
            (dict(BASIC, to_no_data='mode'), '$.rules[0].to_condition', 'invalid_config'),
            # 两侧都是无报文：没有任何条件可判断。
            (dict(from_no_data='mode', to_no_data='mode'), '$.rules[0]', 'invalid_config'),
            # 无报文只接受signals里定义的信号：派生信号、不存在的名字都拒绝。
            (dict(from_condition='mode == 0', to_no_data='shifted'), '$.rules[0].to_no_data', 'invalid_config'),
            (dict(from_no_data='nothing', to_condition='mode == 0'), '$.rules[0].from_no_data', 'invalid_config'),
            # 条件必须是真假表达式。
            (dict(from_condition='mode + 1', to_condition='mode == 1'), '$.rules[0].from_condition', 'invalid_config'),
            (dict(from_condition='mode == 0', to_condition='mode'), '$.rules[0].to_condition', 'invalid_config'),
            # 时长要带单位、不能为负。
            (dict(BASIC, from_minimum_duration='-1s'), '$.rules[0].from_minimum_duration', 'invalid_duration'),
            (dict(BASIC, to_minimum_duration=2), '$.rules[0].to_minimum_duration', 'invalid_type'),
            # 别的规则的字段不能混进来。
            (dict(BASIC, timeout='1s'), '$.rules[0].timeout', 'unknown_field'),
            (dict(BASIC, emit_initial=True), '$.rules[0].emit_initial', 'unknown_field'),
            (dict(BASIC, condition='mode == 0'), '$.rules[0].condition', 'unknown_field'),
        )
        for rule, path, code in cases:
            with self.subTest(rule=rule):
                self.rejected(rule, path, code)
        error = self.rejected(dict(to_condition='mode == 1'), '$.rules[0].from_condition', 'missing_field')
        self.assertIn('write exactly one of from_condition and from_no_data', str(error))

    def test_hold_durations_count_recorded_time_only(self):
        """时间依据不是实际时间时：有保持时长的跳转规则被拒绝，在规则上改回actual即可。参数: 无。返回: None。异常: 断言。"""
        fixed = dict(mode='fixed', value='100ms')
        held = dict(BASIC, from_minimum_duration='2s')
        error = self.rejected(held, '$.intervals.overrides.jump', default_interval=fixed)
        self.assertIn('in recorded time only', str(error))
        self.assertIn('interval: {mode: actual}', str(error))
        plan = compiled(dict(held, interval=dict(mode='actual')), default_interval=fixed)
        self.assertEqual(dict(plan.intervals.resolved)['jump'].mode, 'actual')
        # 没有保持时长的跳转规则只看相邻状态，不使用帧间时长：默认的实际时间下不出现在时间依据的使用者里。
        self.assertEqual(dict(compiled(BASIC).intervals.resolved), {})
        self.assertEqual(dict(compiled(held).intervals.resolved)['jump'].mode, 'actual')

    def test_explain_states_both_sides_durations_and_result_shape(self):
        """explain写出两侧状态、两个保持时长及其来源、结果是时刻还是一段。参数: 无。返回: None。异常: 断言。"""
        def line(rule):
            plan = compiled(rule)
            text = explanation_text(plan, AnalysisRunner().explain(plan))
            return next(item for item in text.splitlines() if item.startswith('  jump: '))
        self.assertEqual(line(BASIC),
            '  jump: strict jump from one state straight to another; from mode == 0; to mode == 0xAA; '
            'minimum hold before the jump=0ns (default), minimum hold after the jump=0ns (default); '
            'result: one instant at the jump')
        self.assertEqual(line(dict(from_condition='mode == 0xAA', to_no_data='mode', to_minimum_duration='5s')),
            '  jump: strict jump from one state straight to another; from mode == 0xAA; to no data on mode; '
            'minimum hold before the jump=0ns (default), minimum hold after the jump=5s (set in config); '
            'result: one span from the first hold to the end of the second')

    def test_resolved_configuration_writes_out_the_default_durations(self):
        """展开默认值时写出两个保持时长的实际取值。参数: 无。返回: None。异常: 断言。"""
        from chronaxis.configuration.resolution import resolved_configuration
        # 展开入口只接受配置文件路径，所以把配置写到临时目录再读。
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'plan.json'
            path.write_text(json.dumps(config(dict(BASIC, to_minimum_duration='1s'))), encoding='utf-8')
            rule = resolved_configuration(path, defaults=True)['rules'][0]
        # 0写成0ns，与其他规则展开后的写法相同。
        self.assertEqual((rule['from_minimum_duration'], rule['to_minimum_duration']), ('0ns', '1s'))

    def test_other_rules_do_not_accept_the_transition_settings(self):
        """模型层：跳转规格只属于跳转规则，其他规则带上它、或跳转规则缺它都拒绝。参数: 无。返回: None。异常: 断言。"""
        rule = compiled(BASIC).rules[0]
        with self.assertRaises(ValueError):
            RulePlan('edge', 'rising_edge', rule.condition, None, None, False, None, transition=TransitionSpec())
        with self.assertRaises(TypeError):
            RulePlan('jump', 'transition', rule.condition, None, None, False, None, exit_condition=rule.exit_condition)
        with self.assertRaises(TypeError):
            RulePlan('jump', 'transition', rule.condition, None, None, False, None, transition=TransitionSpec())
        with self.assertRaises(ValueError):
            RulePlan('jump', 'transition', rule.condition, 0, None, False, None,
                     exit_condition=rule.exit_condition, transition=TransitionSpec())
        # 规格自身：时长不能为负，两侧不能都是无报文。
        with self.assertRaises(ValueError):
            TransitionSpec(-1, 0)
        with self.assertRaises(ValueError):
            TransitionSpec(0, 0, 'a', 'b')
        with self.assertRaises(TypeError):
            TransitionSpec(0, 0, '', None)


if __name__ == '__main__':
    unittest.main()
