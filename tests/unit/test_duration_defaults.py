"""FIX-RIGID-03：持续规则不设时长门槛时三项可省略（用户2026-12-10批准方案B）。

不写minimum_duration（或写0s）时按0秒；duration_comparison省略按>=；此时确认时刻等于开始时刻，onset与confirmed相同，
被计算引用时selection_origin也可省略，按onset。写了大于0的门槛时比较符与（被引用时）起点仍必填。
数据为内存来源：功率2/4/6 W依次保持1秒，开关0—3秒为1；无门槛时活动[0,3)，积分12 J。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError


def config(**rule):
    """建立内存功率与开关的计划配置。参数: 规则字段（不写的不出现）。返回: 配置字典。异常: 无。"""
    rows = [dict(time=f'{time}s', values=dict(power=value, active=active))
            for time, value, active in ((0, 2, 1), (1, 4, 1), (2, 6, 1), (3, 99, 0))]
    return dict(config_version=4, dataset=dict(name='data', domain=dict(start='0s', end='3s')),
                sources=[dict(name='input', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
                signals=[dict(name=name, source='input', field=name, dtype='float64', unit=unit, valid_for='10s')
                         for name, unit in (('power', 'W'), ('active', '1'))],
                rules=[dict(name='activity', rule_type='condition_duration', condition='active > 0', **rule)],
                calculations=[dict(name='energy', operation='integral', expr='power', unit='J', scope=dict(rule='activity'))])


class DurationDefaultsTests(unittest.TestCase):
    """省略与显式写法结果相同；需要用户决定的情形仍报错；resolve写出默认值。"""

    def energy(self, raw):
        """运行。参数: 配置。返回: (事件区间秒列表, 积分值列表)。异常: 计划或运行错误传播。"""
        with TemporaryDirectory() as folder, AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=Path(folder) / 'w') as result:
            events = [(row.start_ns / 1e9, row.end_ns / 1e9) for row in result.iter_events()]
            return events, [row.value for row in result.iter_calculations()]

    def test_omitted_fields_equal_explicit_zero_threshold(self):
        """三项都不写、只写0s、显式0s/>=/onset、显式confirmed，结果相同：活动[0,3)，积分12 J。参数: 无。返回: None。异常: 断言。"""
        expected = self.energy(config(minimum_duration='0s', duration_comparison='>=', selection_origin='onset'))
        self.assertEqual(expected, ([(0.0, 3.0)], [12.0]))
        for rule in (dict(), dict(minimum_duration='0s'), dict(selection_origin='confirmed')):
            with self.subTest(rule=rule):
                self.assertEqual(self.energy(config(**rule)), expected)
        plan = AnalysisPlan.from_dict(config())
        rule = plan.rules[0]
        self.assertEqual((rule.minimum_duration_ns, rule.duration_comparison, rule.selection_origin), (0, '>=', 'onset'))

    def test_threshold_still_requires_choices(self):
        """写了大于0的门槛：漏写比较符报错；被引用时漏写起点报原错误；0秒但显式>被引用时也要写起点。参数: 无。返回: None。异常: 断言。"""
        cases = ((dict(minimum_duration='1s', selection_origin='onset'), '$.rules[0].duration_comparison'),
                 (dict(minimum_duration='1s', duration_comparison='>='), '$.rules[0].selection_origin'),
                 (dict(duration_comparison='>'), '$.rules[0].selection_origin'))
        for rule, path in cases:
            with self.subTest(rule=rule):
                with self.assertRaises(PlanValidationError) as caught:
                    AnalysisPlan.from_dict(config(**rule))
                paths = [item.path for item in (caught.exception._diagnostics or (caught.exception,))]
                self.assertIn(path, paths)

    def test_resolve_writes_defaults(self):
        """config resolve展开结果写出实际采用的0ns、>=与onset。参数: 无。返回: None。异常: 断言。"""
        import json
        from chronaxis.configuration.resolution import resolved_configuration
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'analysis.json'
            path.write_text(json.dumps(config()), encoding='utf-8')
            resolved = resolved_configuration(path, defaults=True)
        rule = (resolved if isinstance(resolved, dict) else resolved[0] if isinstance(resolved, tuple) else resolved.data)['rules'][0]
        self.assertEqual((rule['minimum_duration'], rule['duration_comparison'], rule['selection_origin']), ('0ns', '>=', 'onset'))


if __name__ == '__main__':
    unittest.main()
