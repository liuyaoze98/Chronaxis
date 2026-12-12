"""FIX-RIGID-02/C1：单位表补登记车用常用单位（用户2026-12-10批准“继续做第二优先的内容”）。

新增km、cm、mm、min、h、mAh、kJ、MJ、MWh、mW、MW、kV、kA、MPa、kN、Nm、L、mL；组合写法（km/h等）沿用乘除幂解析。
数据为内存来源，0—10秒每秒一行（有效期2秒）：车速36 km/h、电流1 A，手算：10秒行驶0.1 km、电量10/3.6 mAh。
"""
from fractions import Fraction
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core.unit_registry import REGISTRY_VERSION, conversion, resolve_unit
from chronaxis.planning.checks import PlanValidationError


class VehicleUnitTests(unittest.TestCase):
    """换算系数、积分单位推导，以及量纲相同但量种不同的单位不互换。"""

    def config(self, calculations, speed_unit='km/h'):
        """组成配置。参数: calculations为计算列表；speed_unit为车速单位。返回: 配置字典。异常: 无。"""
        rows = [dict(time=f'{t}s', values=dict(speed=36.0, current=1.0, torque=5.0)) for t in range(11)]
        signals = [dict(name='speed', source='mem', field='speed', dtype='float64', unit=speed_unit, valid_for='2s'),
                   dict(name='current', source='mem', field='current', dtype='float64', unit='A', valid_for='2s'),
                   dict(name='torque', source='mem', field='torque', dtype='float64', unit='Nm', valid_for='2s')]
        return dict(config_version=4, dataset=dict(name='units'), sources=[dict(name='mem', source_type='memory', rows=rows)],
                    signals=signals, calculations=calculations)

    def values(self, config):
        """运行。参数: 配置。返回: {计算名: (值, 单位)}。异常: 计划或运行错误传播。"""
        with AnalysisRunner().run(AnalysisPlan.from_dict(config)) as result:
            return {row.calculation_id: (row.value, row.unit) for row in result.iter_calculations()}

    def test_conversion_factors(self):
        """km/h与m/s、km/h·s与km、mAh与Ah、MWh与kWh、L与m^3的换算系数。参数: 无。返回: None。异常: 断言。"""
        cases = (('km/h', 'm/s', Fraction(5, 18)), ('km/h*s', 'km', Fraction(1, 3600)), ('mAh', 'Ah', Fraction(1, 1000)),
                 ('MWh', 'kWh', Fraction(1000)), ('L', 'm^3', Fraction(1, 1000)), ('min', 's', Fraction(60)), ('h', 'min', Fraction(60)))
        for source, target, factor in cases:
            with self.subTest(source=source):
                scale, offset = conversion(resolve_unit(source), resolve_unit(target))
                self.assertEqual((scale.factor, scale.pi_power, offset), (factor, 0, 0))
        self.assertEqual(REGISTRY_VERSION, 'chronaxis-units-v4.3')

    def test_speed_integrates_to_distance(self):
        """36 km/h持续10秒：km为0.1，m为100；电流1 A持续10秒为10/3.6 mAh。参数: 无。返回: None。异常: 断言。"""
        values = self.values(self.config([
            dict(name='distance_km', operation='integral', expr='speed', unit='km'),
            dict(name='distance_m', operation='integral', expr='speed', unit='m'),
            dict(name='charge', operation='integral', expr='current', unit='mAh')]))
        self.assertAlmostEqual(values['distance_km'][0], 0.1)
        self.assertAlmostEqual(values['distance_m'][0], 100.0)
        self.assertAlmostEqual(values['charge'][0], 10 / 3.6)
        self.assertEqual([values[name][1] for name in ('distance_km', 'distance_m', 'charge')], ['km', 'm', 'mAh'])

    def test_torque_is_not_energy(self):
        """Nm是力矩，与J量纲相同但量种不同，不能当能量换算。参数: 无。返回: None。异常: 断言。"""
        with self.assertRaises(ValueError):
            conversion(resolve_unit('Nm'), resolve_unit('J'))
        with self.assertRaises(PlanValidationError):
            AnalysisPlan.from_dict(self.config([dict(name='bad', operation='mean', expr='torque', unit='J')]))


if __name__ == '__main__':
    unittest.main()
