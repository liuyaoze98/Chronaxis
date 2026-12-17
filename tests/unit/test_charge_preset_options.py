"""PRESET-CHARGE-02、PRESET-ONE-01：充电预设charge_session（唯一一套参数）。

用内存来源构造可手算的数据：0—5秒每秒一行，电压400V；模式与电流按用例设置，每行保持到下一行（有效期2秒）。
手算：功率=电压×充电电流，能量=功率×时长；1A·s=1/3600Ah，1J=1/3600000kWh。核对各参数：能量单位、
状态（单值、列表、文字）、附加条件、两种电流方向、门槛比较符、持续比较符、起点、总量、默认值与各种报错。
"""
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError

# 每行：(秒, 模式, 电流A, 插头)。默认数据：模式1在[1,2)与[3,4)，模式2在[4,5)；电流在[1,5)为10A。
ROWS = ((0, 0, 0, 0), (1, 1, 10, 1), (2, 0, 10, 1), (3, 1, 10, 0), (4, 2, 10, 1), (5, 0, 0, 0))


class ChargePresetOptionTests(unittest.TestCase):
    """每个用例只改一个参数，结果与手算比较。"""

    def config(self, parameters, *, negative=False, roles=None, rows=ROWS, mode_dtype='int64'):
        """组成配置。参数: parameters为预设参数；negative为True时电流取反并声明充电为负；roles为角色绑定（默认三个都绑）；
        rows为数据行；mode_dtype为模式信号类型。返回: 配置字典。异常: 无。"""
        sign = -1 if negative else 1
        source = dict(name='mem', source_type='memory',
                      rows=[dict(time=f'{t}s', values=dict(mode=m, current=float(sign * i), voltage=400.0, plug=p))
                            for t, m, i, p in rows])
        mode = dict(name='mode', source='mem', field='mode', dtype=mode_dtype, unit='1', valid_for='2s')
        if mode_dtype == 'enum':
            mode['choices'] = [[0, 'idle'], [1, 'ac'], [2, 'dc']]
        signals = [mode,
                   dict(name='current', source='mem', field='current', dtype='float64', unit='A', valid_for='2s',
                        sign_convention='negative_is_charge' if negative else 'positive_is_charge', measurement_location='pack_terminal'),
                   dict(name='voltage', source='mem', field='voltage', dtype='float64', unit='V', valid_for='2s',
                        measurement_location='pack_terminal'),
                   dict(name='plug', source='mem', field='plug', dtype='int64', unit='1', valid_for='2s')]
        preset = dict(name='chg', preset_type='charge_session', parameters=parameters,
                      role_bindings=roles if roles is not None else dict(mode='mode', current='current', voltage='voltage'))
        return dict(config_version=4, dataset=dict(name='charge_options'), sources=[source], signals=signals, presets=[preset])

    def run_config(self, config):
        """运行。参数: 配置。返回: (事件区间秒列表, {计算名: [(值, 单位)]}, {汇总名: 值})。异常: 计划或运行错误传播。"""
        with AnalysisRunner().run(AnalysisPlan.from_dict(config)) as result:
            events = [(row.start_ns / 1e9, row.end_ns / 1e9) for row in result.iter_events()]
            values = {}
            for row in result.iter_calculations():
                values.setdefault(row.calculation_id, []).append((row.value, row.unit))
            totals = {row.aggregation_id: row.value for row in result.iter_aggregations()}
        return events, values, totals

    def test_defaults_give_kwh_and_ah_per_period(self):
        """默认能量kWh、电量Ah，绑定了电压即算能量；模式1两段各1秒、10A、400V：每段4000J与10A·s。单值与一项列表相同。"""
        events, values, totals = self.run_config(self.config(dict(mode_value=1)))
        self.assertEqual((events, values, totals), self.run_config(self.config(dict(mode_value=[1]))))
        self.assertEqual(events, [(1.0, 2.0), (3.0, 4.0)])
        self.assertEqual([unit for _, unit in values['chg_energy']], ['kWh', 'kWh'])
        for value, _ in values['chg_energy']:
            self.assertAlmostEqual(value, 4000 / 3600000)
        for value, unit in values['chg_charge']:
            self.assertEqual(unit, 'Ah')
            self.assertAlmostEqual(value, 10 / 3600)
        self.assertEqual(totals, {})

    def test_several_state_codes_and_session_total(self):
        """模式1或2：[1,2)与[3,5)两段；session_total给出两段之和12000J。"""
        events, values, totals = self.run_config(self.config(dict(mode_value=[1, 2], session_total=True, energy_unit='J')))
        self.assertEqual(events, [(1.0, 2.0), (3.0, 5.0)])
        # 结果行按事件ID排列，与时间先后无关，按数值比较。
        self.assertEqual(sorted(value for value, _ in values['chg_energy']), [4000.0, 8000.0])
        self.assertAlmostEqual(totals['chg_energy_total'], 12000.0)
        self.assertAlmostEqual(totals['chg_charge_total'], 30 / 3600)

    def test_negative_charging_current_gives_the_same_result(self):
        """电流取反并声明negative_is_charge：预设内部取反，事件与结果与正向约定完全相同。"""
        positive = self.run_config(self.config(dict(mode_value=[1, 2], current_min=5)))
        negative = self.run_config(self.config(dict(mode_value=[1, 2], current_min=5), negative=True))
        self.assertEqual(positive, negative)

    def test_extra_condition_and_current_only(self):
        """附加条件plug == 1把模式1的第二段（插头0）排除；只写电流门槛时按电流判断[1,5)。"""
        events, _, _ = self.run_config(self.config(dict(mode_value=[1], extra_condition='plug == 1')))
        self.assertEqual(events, [(1.0, 2.0)])
        events, values, _ = self.run_config(self.config(dict(current_min=5), roles=dict(current='current', voltage='voltage')))
        self.assertEqual(events, [(1.0, 5.0)])
        self.assertAlmostEqual(values['chg_energy'][0][0], 16000 / 3600000)

    def test_comparison_operators_and_origin(self):
        """门槛10A：>排除10A本身、>=保留；持续1s：>=保留1秒段、>排除；起点confirmed从确认时刻算起。"""
        events, _, _ = self.run_config(self.config(dict(mode_value=[1], current_min=10)))
        self.assertEqual(events, [])
        events, _, _ = self.run_config(self.config(dict(mode_value=[1], current_min=10, current_comparison='>=')))
        self.assertEqual(events, [(1.0, 2.0), (3.0, 4.0)])
        events, _, _ = self.run_config(self.config(dict(mode_value=[1, 2], minimum_duration='1s')))
        self.assertEqual(events, [(1.0, 2.0), (3.0, 5.0)])
        events, _, _ = self.run_config(self.config(dict(mode_value=[1, 2], minimum_duration='1s', duration_comparison='>')))
        self.assertEqual(events, [(3.0, 5.0)])
        _, values, _ = self.run_config(self.config(dict(mode_value=[2], minimum_duration='0.5s', selection_origin='confirmed', energy_unit='J')))
        self.assertAlmostEqual(values['chg_energy'][0][0], 2000.0)

    def test_enum_state_and_units(self):
        """模式为枚举时写文字或码都可以（FIX-STATE-01），结果相同；能量单位Wh与kWh相差1000倍；没绑定电压时只算电量；
        两项计算都关闭时只识别活动。"""
        by_text = self.run_config(self.config(dict(mode_value=['ac'], energy_unit='Wh'), mode_dtype='enum'))
        self.assertAlmostEqual(by_text[1]['chg_energy'][0][0], 4000 / 3600)
        self.assertEqual(by_text, self.run_config(self.config(dict(mode_value=1, energy_unit='Wh'), mode_dtype='enum')))
        self.assertEqual(by_text, self.run_config(self.config(dict(mode_value=['ac', 1], energy_unit='Wh'), mode_dtype='enum')))
        _, values, _ = self.run_config(self.config(dict(mode_value=[1]), roles=dict(mode='mode', current='current')))
        self.assertEqual(set(values), {'chg_charge'})
        events, values, _ = self.run_config(self.config(dict(mode_value=1, compute_energy=False, compute_charge=False)))
        self.assertEqual((events, values), ([(1.0, 2.0), (3.0, 4.0)], {}))

    def test_numeric_looking_state_text(self):
        """枚举模式取值表0 idle、1 "2"、2 "1"：mode_value写"1"按文字选码2（[4,5)），检查报告提醒文字'1'对应状态码2；
        写数字1按码选[1,2)与[3,4)，不提醒。"""
        from chronaxis import validate_analysis_plan
        config = self.config(dict(mode_value='1', energy_unit='J'), mode_dtype='enum')
        config['signals'][0]['choices'] = [[0, 'idle'], [1, '2'], [2, '1']]
        events, _, _ = self.run_config(config)
        self.assertEqual(events, [(4.0, 5.0)])
        warnings = validate_analysis_plan(AnalysisPlan.from_dict(config)).warnings
        self.assertTrue(any('presets[0].parameters.mode_value' in item and "text '1' is state code 2, not state code 1" in item
                            for item in warnings), warnings)
        config['presets'][0]['parameters']['mode_value'] = 1
        events, _, _ = self.run_config(config)
        self.assertEqual(events, [(1.0, 2.0), (3.0, 4.0)])
        self.assertFalse(any('对应状态码' in item for item in validate_analysis_plan(AnalysisPlan.from_dict(config)).warnings))

    def test_clear_errors(self):
        """缺少判定条件、绑定mode却没写状态、状态文字不在取值表（含只差大小写的提示）、码不在枚举取值表、
        数值信号没有取值表却写文字、语法错误、比较符缺门槛、写version都报错。"""
        cases = (
            (self.config({}), 'At least one charging condition is needed'),
            (self.config(dict(current_min=5)), 'When the mode role is bound, write mode_value'),
            (self.config(dict(mode_value=['fast']), mode_dtype='enum'), "the value table has no text 'fast'"),
            (self.config(dict(mode_value='AC'), mode_dtype='enum'), "the value table writes it as 'ac'"),
            (self.config(dict(mode_value=5), mode_dtype='enum'), 'state code 5 is not in the value table of mode'),
            (self.config(dict(mode_value='ac')), 'signal mode has no value table'),
            (self.config(dict(mode_value=[1], extra_condition='plug ==')), 'The extra condition is not a valid expression'),
            (self.config(dict(mode_value=[1], current_comparison='>=')), 'current_comparison needs current_min too'),
        )
        for config, text in cases:
            with self.subTest(text=text):
                with self.assertRaises(PlanValidationError) as caught:
                    AnalysisPlan.from_dict(config)
                self.assertIn(text, str(caught.exception) + str(caught.exception.hint or ''))
        config = self.config(dict(mode_value=[1]))
        # 预设没有版本（PRESET-ONE-01），写version报错。
        config['presets'][0].update(version='1')
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config)
        # 结构检查先于预设解析，报“未知字段：version”并提示删除。
        self.assertIn('unknown field: version', str(caught.exception))

if __name__ == '__main__':
    unittest.main()
