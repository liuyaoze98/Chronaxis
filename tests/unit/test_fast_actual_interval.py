"""FIX-RIGID-02/D1：fast按实际帧间隔累计（用户2026-12-10批准“继续做第二优先的内容”）。

参数写actual时，每条目标报文的时长取到下一条目标报文的实际间隔，最多到信号有效期；超出部分不计入，结果部分有效。
夹具只在临时目录生成：DBC功率信号（W，周期100ms，默认有效期300ms），BLF目标帧在0、0.1、0.2、0.3、1.0、1.1、1.2秒，
功率10 W。手算：0.3秒的帧只计到0.6秒（0.4秒间隙不计入），最后一帧在观测结尾，有效时长0.8秒，能量8 J；
普通积分在同一有效期规则下也是8 J。固定0.1秒参数时7帧共7 J，状态完整（原行为）。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError

DBC = '\n'.join(['VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: X', '',
                 'BO_ 256 P: 8 X', ' SG_ Power : 0|16@1+ (1,0) [0|65535] "W" X', '',
                 'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;', 'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
                 'BA_ "GenMsgCycleTime" BO_ 256 100;', ''])
TIMES = (0.0, 0.1, 0.2, 0.3, 1.0, 1.1, 1.2)


class FastActualIntervalTests(unittest.TestCase):
    """实际间隔的累计值、间隙提示、与普通积分一致、固定参数不变，以及各种拒绝。"""

    def setUp(self):
        """写DBC与BLF。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.temporary = TemporaryDirectory(prefix='fast-actual-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'p.dbc').write_text(DBC, encoding='utf-8')
        with can.BLFWriter(str(self.root / 'p.blf')) as writer:
            for time in TIMES:
                writer.on_message_received(can.Message(timestamp=1700000000.0 + time, arbitration_id=256,
                                                       is_extended_id=False, channel=0, data=bytes([10]) + bytes(7)))

    def config(self, parameter, expr='power * frame_duration'):
        """组成配置。参数: parameter为frame_duration的写法；expr为表达式。返回: 配置字典。异常: 无。"""
        return dict(config_version=4, dataset=dict(name='actual'),
                    sources=[dict(paths=[str(self.root / 'p.blf')], dbc_by_channel={'1': str(self.root / 'p.dbc')})],
                    signals=[dict(name='power', field=dict(frame_id=256, signal='Power'))],
                    message_calculations=[dict(name='energy', update_message=dict(frame_id=256),
                                               parameters=dict(frame_duration=parameter), expr=expr, unit='J')])

    def fast(self, raw, name):
        """运行fast。参数: raw配置；name输出目录名。返回: (结果行dict, 清单warnings)。异常: 配置或运行错误传播。"""
        from chronaxis.fast import run
        raw = dict(raw, outputs=dict(tables='jsonl'))
        path = self.root / (name + '.json')
        path.write_text(json.dumps(raw), encoding='utf-8')
        manifest = run(path, self.root / name)
        record = json.loads(manifest.read_text(encoding='utf-8'))
        table = manifest.parent / record['outputs'][0]['name']
        return json.loads(table.read_text(encoding='utf-8').splitlines()[0]), record['warnings']

    def test_actual_interval_matches_hand_and_integral(self):
        """actual得8 J、部分有效、提示0.4秒间隙；普通积分同为8 J。参数: 无。返回: None。异常: 断言。"""
        row, warnings = self.fast(self.config('actual'), 'actual')
        self.assertAlmostEqual(row['value'], 8.0)
        self.assertEqual((row['status'], row['reason']), ('partial', 'data_gaps'))
        self.assertIn('energy: 1 gaps between frames were longer than the expire time of 0.3 s; in total 0.4 s were not counted', warnings)
        normal = dict(self.config('actual'))
        del normal['message_calculations']
        normal['calculations'] = [dict(name='energy', operation='integral', expr='power', unit='J')]
        with AnalysisRunner().run(AnalysisPlan.from_dict(normal), work_dir=self.root / 'normal') as result:
            self.assertAlmostEqual(next(result.iter_calculations()).value, 8.0)

    def test_fixed_parameter_is_unchanged(self):
        """固定0.1秒参数：7帧共7 J，状态完整。参数: 无。返回: None。异常: 断言。"""
        row, warnings = self.fast(self.config(dict(value=0.1, unit='s')), 'fixed')
        self.assertAlmostEqual(row['value'], 7.0)
        self.assertEqual(row['status'], 'complete')
        self.assertFalse([item for item in warnings if '帧间隔' in item])

    def test_rejections(self):
        """表达式对actual参数不线性时报错；普通分析不接受actual。参数: 无。返回: None。异常: 断言。"""
        for expr in ('power * frame_duration * frame_duration', 'power / frame_duration', 'power + frame_duration * power'):
            with self.subTest(expr=expr), self.assertRaises(PlanValidationError):
                AnalysisPlan.from_dict(self.config('actual', expr=expr))
        report = AnalysisRunner().validate(AnalysisPlan.from_dict(self.config('actual')))
        self.assertTrue(any('actual only works with fast' in item for item in report.errors))
        # DBC没有报文周期、信号也没写有效期时，fast拒绝actual，不设上限地跨过间隙。
        (self.root / 'p.dbc').write_text(chr(10).join(line for line in DBC.split(chr(10)) if 'GenMsgCycleTime' not in line),
                                         encoding='utf-8')
        with self.assertRaisesRegex(Exception, 'needs an expire time'):
            self.fast(self.config('actual'), 'no_cycle')


if __name__ == '__main__':
    unittest.main()
