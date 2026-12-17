"""FIX-RIGID-01/C1、D1：超阈值、故障上下文、请求响应三种预设的可选参数（PRESET-ONE-01起不分版本）。

threshold_excursion可写direction: below做“低于报警”（低于等于进入阈值进入、高于等于退出阈值退出），省略为高于报警；
fault_context可用alarm_condition、command_response可用request_condition/response_condition代替布尔角色，
表达式与rules.condition相同，由计划编译检查。预设没有version字段，写了报错。
数据为内存来源，0—7秒每秒一行（有效期2秒）：电压V 400,300,290,310,330,360,280,400；故障等级 0,1,2,3,0,2,2,0；
请求挡位 0,3,3,3,3,0,0,0；实际挡位 0,0,0,3,3,3,0,0。
"""
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError

VOLTAGE = (400, 300, 290, 310, 330, 360, 280, 400)
FAULT = (0, 1, 2, 3, 0, 2, 2, 0)
REQUEST = (0, 3, 3, 3, 3, 0, 0, 0)
ACTUAL = (0, 0, 0, 3, 3, 3, 0, 0)


class PresetOptionTests(unittest.TestCase):
    """每种预设的可选参数与手算结果比较，并核对报错。"""

    def config(self, preset):
        """组成配置。参数: preset为一个预设对象。返回: 配置字典。异常: 无。"""
        rows = [dict(time=f'{t}s', values=dict(voltage=float(v), fault=f, request=r, actual=a))
                for t, (v, f, r, a) in enumerate(zip(VOLTAGE, FAULT, REQUEST, ACTUAL))]
        signals = [dict(name='voltage', source='mem', field='voltage', dtype='float64', unit='V', valid_for='2s'),
                   dict(name='fault_level', source='mem', field='fault', dtype='int64', unit='1', valid_for='2s'),
                   dict(name='gear_request', source='mem', field='request', dtype='int64', unit='1', valid_for='2s'),
                   dict(name='gear_actual', source='mem', field='actual', dtype='int64', unit='1', valid_for='2s')]
        return dict(config_version=4, dataset=dict(name='preset_options'),
                    sources=[dict(name='mem', source_type='memory', rows=rows)], signals=signals, presets=[preset])

    def run_config(self, config):
        """运行。参数: 配置。返回: (事件列表[(规则, 起秒, 止秒或None)], 配对延时秒列表)。异常: 计划或运行错误传播。"""
        with AnalysisRunner().run(AnalysisPlan.from_dict(config)) as result:
            events = [(row.rule_id, row.start_ns / 1e9, None if row.end_ns is None else row.end_ns / 1e9)
                      for row in result.iter_events()]
            delays = [None if row.delay_ns is None else row.delay_ns / 1e9 for row in result.iter_sequences()]
        return events, delays

    def threshold(self, **parameters):
        """超阈值预设。参数: parameters参数。返回: 预设对象。异常: 无。"""
        return dict(name='low', preset_type='threshold_excursion',
                    role_bindings=dict(signal='voltage'), parameters=parameters)

    def test_threshold_below(self):
        """低于等于300V进入、高于等于350V退出：[1,5)与[6,7)两段。参数: 无。返回: None。异常: 断言。"""
        events, _ = self.run_config(self.config(self.threshold(direction='below', enter_threshold=300, exit_threshold=350)))
        self.assertEqual([(start, end) for _, start, end in events], [(1.0, 5.0), (6.0, 7.0)])

    def test_threshold_above_is_default(self):
        """省略direction即高于报警：高于等于390V进入、低于等于320V退出，与显式above相同。参数: 无。返回: None。异常: 断言。"""
        above = dict(enter_threshold=390, exit_threshold=320)
        self.assertEqual(self.run_config(self.config(self.threshold(**above))),
                         self.run_config(self.config(self.threshold(direction='above', **above))))

    def test_threshold_errors(self):
        """低于报警阈值顺序写反报错；高于报警阈值顺序写反时提示可用direction: below。参数: 无。返回: None。异常: 断言。"""
        with self.assertRaisesRegex(PlanValidationError, 'For an alarm below the threshold the enter threshold must be below the exit threshold'):
            AnalysisPlan.from_dict(self.config(self.threshold(direction='below', enter_threshold=350, exit_threshold=300)))
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.config(self.threshold(enter_threshold=300, exit_threshold=350)))
        self.assertIn('direction: below', caught.exception.hint or '')

    def test_fault_context_condition(self):
        """alarm_condition写fault_level >= 2：条件在2秒与5秒两次由假变真，得到两次报警。参数: 无。返回: None。异常: 断言。"""
        preset = dict(name='fault', preset_type='fault_context',
                      parameters=dict(alarm_condition='fault_level >= 2', pre='1s', post='1s'))
        events, _ = self.run_config(self.config(preset))
        self.assertEqual([start for rule, start, _ in events if rule == 'fault_alarm'], [2.0, 5.0])

    def test_command_response_conditions(self):
        """请求挡位变为3（1秒）到实际挡位变为3（3秒）：配对延时2秒。参数: 无。返回: None。异常: 断言。"""
        preset = dict(name='shift', preset_type='command_response',
                      parameters=dict(request_condition='gear_request == 3', response_condition='gear_actual == 3', max_delay='5s'))
        _, delays = self.run_config(self.config(preset))
        self.assertEqual(delays, [2.0])

    def test_condition_errors(self):
        """条件与角色同时写、条件语法错误、条件引用未知名称均报错。参数: 无。返回: None。异常: 断言。"""
        cases = (
            dict(role_bindings=dict(alarm='fault_level'), parameters=dict(alarm_condition='fault_level >= 2', post='1s')),
            dict(parameters=dict(alarm_condition='fault_level >=', post='1s')),
            dict(parameters=dict(alarm_condition='level >= 2', post='1s')),
        )
        for case in cases:
            with self.subTest(case=case), self.assertRaises(PlanValidationError):
                AnalysisPlan.from_dict(self.config(dict(name='fault', preset_type='fault_context', **case)))

    def test_version_field_is_rejected(self):
        """预设没有version字段（PRESET-ONE-01）：写"1"或"2"都报错。参数: 无。返回: None。异常: 断言。"""
        for version in ('1', '2'):
            preset = dict(name='fault', preset_type='fault_context', version=version,
                          parameters=dict(alarm_condition='fault_level >= 2', post='1s'))
            with self.subTest(version=version), self.assertRaises(PlanValidationError) as caught:
                AnalysisPlan.from_dict(self.config(preset))
            # 结构检查先于预设解析，报“未知字段：version”并提示删除；直接用PresetSpec.from_dict时另有专门说明。
            self.assertIn('unknown field: version', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
