"""AI-PROG-01/B3：DBC未给单位的信号在fast与通用配置检查中给出可照写的修法。

2026-12-05 | [school] liuyaoze。场景复刻AI评测T07：同一报文里Power带单位W、方向信号Dir在DBC中没有单位。
只检查静态配置（不读ASC），断言错误代码与拒绝条件不变、文字给出原因和写法，按写法修改后能通过。
"""
import json
from pathlib import Path
import unittest

from workspace_fixtures import TemporaryDirectory

from chronaxis.core.unit_conversion import affine_conversion
from chronaxis.fast.config import compile_config
from chronaxis.planning.checks import PlanValidationError


ROOT = Path(__file__).resolve().parents[2]
# Power有单位W；Dir为有符号8位、单位为空，与评测题T07的inverter.dbc相同。
DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Inverter\nBO_ 512 Inv: 3 Inverter\n'
       ' SG_ Power : 0|16@1+ (0.5,0) [0|32767.5] "W" Inverter\n'
       ' SG_ Dir : 16|8@1- (1,0) [-128|127] "" Inverter\n')


class FastUnitFixTests(unittest.TestCase):
    """每个用例在专用工作区写DBC与JSON配置，经实际compile_config入口检查。"""

    def setUp(self):
        """准备DBC与按方向分桶的放电能量配置；ASC文件不存在，静态检查不读取它。"""
        self.temp = TemporaryDirectory(dir=ROOT / 'work')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        (self.folder / 'inverter.dbc').write_text(DBC, encoding='ascii')
        self.raw = dict(config_version=4, dataset=dict(name='inverter'),
            sources=[dict(paths='absent.asc', dbc_by_channel={'1': 'inverter.dbc'})],
            signals=[dict(name='power', field=dict(frame_id='0x200', signal='Power')),
                     dict(name='direction', field=dict(frame_id='0x200', signal='Dir'), dtype='int64')],
            message_calculations=[dict(name='discharge_wh', update_message=dict(frame_id='0x200'),
                expr='power * dt', unit='Wh', parameters=dict(dt=dict(value=0.05, unit='s')),
                split_by_sign=dict(signal='direction', bucket='positive'))])

    def compile(self):
        """写出当前配置并经fast实际入口编译。返回: 会话声明。异常: PlanValidationError。"""
        path = self.folder / 'fast.json'
        path.write_text(json.dumps(self.raw), encoding='utf8')
        return compile_config(path)

    def errors(self):
        """返回编译失败的全部诊断与阻断记录；编译成功视为测试失败。"""
        with self.assertRaises(PlanValidationError) as raised:
            self.compile()
        return raised.exception.diagnostics, getattr(raised.exception, 'blocked_checks', ())

    def test_unverified_unit_names_signal_and_fix(self):
        """不写单位时通用检查通过、fast拒绝；报错指出DBC未给Dir单位，并给出unit与input_unit写法。"""
        errors, _ = self.errors()
        self.assertEqual(len(errors), 1)
        error = errors[0]
        # 错误代码与位置沿用原判定，只是原因与提示更具体。
        self.assertEqual((error.code, error.path), ('unsupported_fast', '$.message_calculations[0]'))
        self.assertIn('direction: unit or conversion not verified (unit unknown, input unit unknown)', error.message)
        self.assertIn('the DBC gives signal Dir no unit', error.hint)
        self.assertIn("unit: '1' and conversion: {input_unit: '1'}", error.hint)

    def test_target_unit_without_input_unit_points_to_conversion(self):
        """只写unit='1'时报换算原因与输入单位写法；分桶引用只记阻断，不再报“未知信号别名”。"""
        self.raw['signals'][1]['unit'] = '1'
        errors, blocked = self.errors()
        self.assertEqual([(e.path, e.message) for e in errors],
                         [('$.signals[1].conversion', 'the DBC gives signal Dir no unit, so it cannot be converted to 1')])
        self.assertIn("conversion: {input_unit: '1'}", errors[0].hint)
        self.assertFalse(any('未知信号别名' in e.message for e in errors))
        # 依赖阻断仍保留下游位置，说明它因上游无效而未检查。
        self.assertIn('$.message_calculations[0].split_by_sign.signal', [item['path'] for item in blocked])

    def test_following_the_hint_compiles(self):
        """按提示写unit='1'与conversion.input_unit='1'后，fast编译通过且方向信号保留原值。"""
        self.raw['signals'][1].update(unit='1', conversion={'input_unit': '1'})
        spec = self.compile()
        metric = spec['metrics'][0]
        self.assertEqual(metric['direction'], dict(signal='Dir', bucket='positive'))
        self.assertEqual(metric['signals']['direction']['scale'], 1)

    def test_dbc_unit_mismatch_lists_both_units(self):
        """声明输入单位kW而DBC为W时仍拒绝，报错列出两个单位并说明两种改法。"""
        self.raw['signals'][0].update(unit='W', conversion={'input_unit': 'kW'})
        self.raw['signals'][1].update(unit='1', conversion={'input_unit': '1'})
        errors, _ = self.errors()
        self.assertEqual(errors[0].message, 'power: the DBC unit W differs from the declared input unit kW')
        self.assertIn('in signals to use the DBC unit, or change it to W', errors[0].hint)

    def test_unknown_labels_message_lists_both_units(self):
        """两个未登记单位之间仍拒绝自动推导，原因中列出两端单位。"""
        with self.assertRaises(ValueError) as raised:
            affine_conversion('foo', 'bar')
        self.assertEqual(str(raised.exception), 'A conversion between unknown units cannot be worked out (foo → bar); give the full scale/offset')


if __name__ == '__main__':
    unittest.main()
