"""BUG-AI-009：DBC取值表中的无效原始码可直接声明，永远命中不了的invalid_values在计划编译时报错。

修复前，invalid_values只能按解码后的值与类型精确比较：DBC取值表给的是原始码（电流16383=Invalid），
解码为1038.3000000000002；写16383或1038.3都不会命中，Invalid帧照常参与积分且结果显示完整。
修复后：invalid_raw_codes按DBC换算成与运行时解码完全相同的值；invalid_values中解码永远得不到的数值报错，
并给出精确值或原始码写法。原有精确比较规则不变：已写对的值、valid_range与新字段三种写法结果相同。
夹具只在临时目录生成一份DBC和一个100帧的BLF（10ms一帧，第50—54帧电流为Invalid原始码），不读取历史数据。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner

# 合成DBC：BMS1含电流（0.1倍、−600偏移，16383=Invalid）、电压、整数标志（255=Invalid）和一个IEEE单精度浮点信号。
DBC_LINES = [
    'VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: BMS', '',
    'BO_ 428 BMS1: 8 BMS',
    ' SG_ Cur : 0|14@1+ (0.1,-600) [-600|1038.3] "A" BMS',
    ' SG_ Vol : 16|14@1+ (0.1,0) [0|1638.3] "V" BMS',
    ' SG_ Flag : 32|8@1+ (1,0) [0|255] "" BMS', '',
    'BO_ 429 BMS2: 4 BMS',
    ' SG_ Temp : 0|32@1+ (1,0) [0|0] "degC" BMS', '',
    'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;',
    'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
    'BA_ "GenMsgCycleTime" BO_ 428 10;',
    'BA_ "GenMsgCycleTime" BO_ 429 10;',
    'VAL_ 428 Cur 16383 "Invalid" 16382 "Reserved" ;',
    'VAL_ 428 Flag 255 "Invalid" ;',
    'SIG_VALTYPE_ 429 Temp : 1;',
    '',
]
INVALID_FRAMES = range(50, 55)


class InvalidRawCodeTests(unittest.TestCase):
    """三种正确写法结果一致；常见错误写法在编译时报出并给出修法；不需要时不读取DBC。"""

    def setUp(self):
        """在临时目录写DBC与BLF。参数: 无。返回: None。异常: 依赖缺失时跳过，文件写入失败传播。"""
        try:
            import can
            import cantools
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.temporary = TemporaryDirectory(prefix='invalid-raw-codes-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'bms.dbc').write_text(chr(10).join(DBC_LINES), encoding='utf-8')
        message = cantools.database.load_string(chr(10).join(DBC_LINES), 'dbc').get_message_by_frame_id(428)
        with can.BLFWriter(str(self.root / 'bms.blf')) as writer:
            for k in range(100):
                # 正常帧电流−15.6A（原始码5844）、电压437.0V；Invalid帧直接写原始码16383。
                current = 16383 if k in INVALID_FRAMES else 5844
                data = message.encode(dict(Cur=current, Vol=4370, Flag=7), scaling=False)
                writer.on_message_received(can.Message(timestamp=1700000000.0 + k / 100, arbitration_id=428,
                                                       is_extended_id=False, channel=0, data=data))
        self.decoded = message.decode(message.encode(dict(Cur=16383, Vol=4370, Flag=7), scaling=False), decode_choices=False)

    def config(self, current=None, flag=None, temperature=None):
        """组成分析配置。参数: current/flag/temperature为对应信号的附加字段（None表示不声明该信号或无附加）。
        返回: 配置字典：会话积分energy=−电流×电压（J）。异常: 无。"""
        signals = [dict(name='current', field=dict(frame_id=428, signal='Cur'), **(current or {})),
                   dict(name='voltage', field=dict(frame_id=428, signal='Vol'))]
        if flag is not None:
            signals.append(dict(name='flag', field=dict(frame_id=428, signal='Flag'), **flag))
        if temperature is not None:
            signals.append(dict(name='temperature', field=dict(frame_id=429, signal='Temp'), **temperature))
        return dict(config_version=4, dataset=dict(name='invalid_codes'),
                    sources=[dict(paths=[str(self.root / 'bms.blf')], dbc_by_channel={'1': str(self.root / 'bms.dbc')})],
                    signals=signals,
                    calculations=[dict(name='energy', operation='integral', expr='-current * voltage', unit='J')])

    def energy(self, config, name):
        """编译并运行配置。参数: config配置；name运行目录名。返回: (积分值, 状态)。异常: 计划或运行错误传播。"""
        result = AnalysisRunner().run(AnalysisPlan.from_dict(config), work_dir=self.root / name)
        try:
            row, = [row for row in result.iter_calculations() if row.calculation_id.endswith('energy')]
            return row.value, row.status
        finally:
            result.close()

    def error_text(self, config):
        """编译应失败的配置。参数: config配置。返回: 报错全文加修法（汇总报错时修法在各项文字中）。异常: 编译成功则断言失败。"""
        with self.assertRaises(Exception) as caught:
            AnalysisPlan.from_dict(config)
        return str(caught.exception) + ' ' + str(getattr(caught.exception, 'hint', '') or '')

    def test_raw_codes_match_valid_range_and_exact_values(self):
        """invalid_raw_codes、valid_range与写对的精确解码值三种写法结果逐位相同；不处理时Invalid帧被积进去。

        自FIX-INVALID-01/E起，DBC取值表中的Invalid默认自动排除，“不处理”须写dbc_invalid: ignore；
        不写任何无效声明（默认自动判定）时结果与三种写法相同。

        构造：100帧中第50—54帧为Invalid；按无效处理时这5帧到下一帧的50ms不计。期望值按cantools解码值逐帧手算。
        """
        exact = self.decoded['Cur']
        self.assertEqual(exact, 1038.3000000000002)
        raw = self.energy(self.config(dict(invalid_raw_codes=[16383])), 'raw')
        ranged = self.energy(self.config(dict(valid_range=[-600, 600])), 'range')
        values = self.energy(self.config(dict(invalid_values=[exact])), 'values')
        plain = self.energy(self.config(dict(dbc_invalid='ignore')), 'plain')
        automatic = self.energy(self.config(), 'automatic')
        self.assertEqual(raw, ranged[:1] + (raw[1],))
        self.assertEqual(raw, values)
        self.assertEqual(raw, automatic)
        self.assertNotEqual(raw[0], plain[0])
        # 手算：有效帧k=0—98中去掉50—54，每帧持续到下一帧；时间取BLF读回的实际时间戳（写入时按浮点保存，
        # 与10ms有不到1微秒的偏差），电流、电压取DBC解码值（与运行时同一计算）。容差1e-6远小于Invalid帧造成的约1%偏差。
        import can
        with can.BLFReader(str(self.root / 'bms.blf')) as reader:
            times = [message.timestamp for message in reader]
        current, voltage = 5844 * 0.1 - 600, 4370 * 0.1
        expected = sum(-current * voltage * (times[k + 1] - times[k]) for k in range(99) if k not in INVALID_FRAMES)
        self.assertAlmostEqual(raw[0], expected, delta=abs(expected) * 1e-6)
        self.assertGreater(abs(plain[0] - expected) / expected, 0.005)

    def test_unreachable_invalid_values_are_rejected_with_the_fix(self):
        """写四舍五入值、原始码、超范围值或类型不对的值时，编译报错并给出正确写法。"""
        cases = (
            (self.config(dict(invalid_values=[1038.3])), ('1038.3000000000002', 'invalid_raw_codes: [16383]')),
            (self.config(dict(invalid_values=[16383])), ('raw code', 'invalid_raw_codes: [16383]', '1038.3000000000002')),
            (self.config(dict(invalid_values=[5000.5])), ('outside', '1038.3000000000002')),
            (self.config(flag=dict(invalid_values=[255.0])), ('different type', 'write 255')),
        )
        for config, fragments in cases:
            with self.subTest(fragments=fragments):
                text = self.error_text(config)
                for fragment in fragments:
                    self.assertIn(fragment, text)
                self.assertIn('valid_range', text)

    def test_raw_code_declaration_errors(self):
        """原始码超出位长、IEEE浮点信号写原始码、原始码不是整数时报错。"""
        self.assertIn('is outside the 14-bit unsigned range 0~16383 of signal Cur', self.error_text(self.config(dict(invalid_raw_codes=[20000]))))
        self.assertIn('IEEE float', self.error_text(self.config(temperature=dict(invalid_raw_codes=[0]))))
        self.assertIn('invalid_raw_codes', self.error_text(self.config(dict(invalid_raw_codes=[16383.0]))))

    def test_signal_group_members_accept_raw_codes(self):
        """按报文分组声明时，子信号写invalid_raw_codes与单独声明结果相同；组内写错的invalid_values同样报错。"""
        single = self.energy(self.config(dict(invalid_raw_codes=[16383])), 'single')
        config = self.config()
        # 把电流、电压改成同一报文的信号组；子信号只写DBC信号名，定位继承组级frame_id。
        config['signals'] = [dict(frame_id=428, signals=[dict(name='current', signal='Cur', invalid_raw_codes=[16383]),
                                                         dict(name='voltage', signal='Vol')])]
        self.assertEqual(self.energy(config, 'group'), single)
        config['signals'][0]['signals'][0] = dict(name='current', signal='Cur', invalid_values=[1038.3])
        self.assertIn('invalid_raw_codes: [16383]', self.error_text(config))

    def test_valid_declarations_still_compile(self):
        """整数信号写整数无效值、字符串无效值（不做可命中检查）照常编译，原比对规则不变。"""
        AnalysisPlan.from_dict(self.config(flag=dict(invalid_values=[255])))
        AnalysisPlan.from_dict(self.config(flag=dict(invalid_values=['NA'])))
        AnalysisPlan.from_dict(self.config(temperature=dict(invalid_values=[-1.5])))

    def test_decoded_csv_source_rejects_raw_codes(self):
        """已解码信号表没有DBC原始码，写invalid_raw_codes报错并提示用invalid_values。"""
        csv = self.root / 'meter.csv'
        csv.write_text('time,current\n0,1.0\n1,2.0\n', encoding='utf-8')
        config = dict(config_version=4, dataset=dict(name='csv'),
                      sources=[dict(name='meter', source_type='signal_csv', path=str(csv), time_column='time', time=dict(unit='s'))],
                      signals=[dict(name='current', source='meter', field='current', dtype='float64', unit='A',
                                    valid_for='2s', invalid_raw_codes=[1])],
                      calculations=[dict(name='peak', operation='sample_maximum', expr='current', unit='A')])
        text = self.error_text(config)
        self.assertIn('invalid_raw_codes only applies to CAN signals decoded with a DBC', text)
        # 去掉新字段后同一配置能编译，证明上面的报错只来自invalid_raw_codes。
        del config['signals'][0]['invalid_raw_codes']
        AnalysisPlan.from_dict(config)

    def test_dbc_is_opened_only_when_needed(self):
        """类型、单位都写明且关闭自动判定、没有无效值声明时不读取DBC；默认自动判定或写了invalid_raw_codes时
        两个信号共用一次读取（AGENTS 8.4.2例外：计划编译只读DBC定义，每份每次最多一次）。"""
        import chronaxis.planning.dbc_defaults as module
        # 版本4的输入单位写在conversion.input_unit；类型、单位与输入单位都写明时补全不需要DBC。
        explicit = dict(dtype='float64', unit='A', conversion=dict(input_unit='A'), dbc_invalid='ignore')
        voltage = dict(dtype='float64', unit='V', conversion=dict(input_unit='V'), dbc_invalid='ignore')
        calls = []
        original = module.load_dbc_entry

        def counting(path):
            """记录调用并转交原加载（FIX-RIGID-01起计划编译经load_dbc_entry读取）。参数: path。返回: (数据库, 取值表原始文字)。异常: 原样传播。"""
            calls.append(path)
            return original(path)
        with patch.object(module, 'load_dbc_entry', counting):
            config = self.config(dict(explicit))
            config['signals'][1].update(voltage)
            AnalysisPlan.from_dict(config)
            self.assertEqual(calls, [])
            config = self.config(dict(explicit, invalid_raw_codes=[16383]))
            config['signals'][1].update(voltage)
            AnalysisPlan.from_dict(config)
            self.assertEqual(len(calls), 1)
            # 默认自动判定：两个信号都要看取值表，仍只读取一次。
            config = self.config(dict(dtype='float64', unit='A', conversion=dict(input_unit='A')))
            config['signals'][1].update(dtype='float64', unit='V', conversion=dict(input_unit='V'))
            AnalysisPlan.from_dict(config)
            self.assertEqual(len(calls), 2)


if __name__ == '__main__':
    unittest.main()
