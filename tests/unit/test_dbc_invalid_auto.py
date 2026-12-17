"""FIX-INVALID-01/E：DBC取值表无效码默认自动判定（用户2026-12-09批准）。

识别规则：取值表文字含Invalid、Reserved、Not Available、SNA、Unused、无效、保留即为无效；以“~”结尾的文字覆盖到下一个
已列出的码之前（最后一项到位长上限）；Fault、Error、Init、Default、Unknown是正常状态，不算无效；GBK编码的中文文字按
cp1252读入后先还原再判断。判定结果是解码值闭区间，普通分析与fast都排除这些帧；dbc_invalid: ignore恢复旧行为。
夹具只在临时目录生成DBC与BLF：电流14位、0.1倍、−600偏移，取值表 0 "-600~"、12000 "600"、12001 "Reserved~"、
16382 "Reserved"、16383 "Invalid"；100帧（10ms一帧）中第40—44帧为16383、第60—64帧为12500（650A，落在Reserved~段）。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner

DBC_LINES = [
    'VERSION ""', '', 'NS_ :', '', 'BS_:', '', 'BU_: BMS', '',
    'BO_ 428 BMS1: 8 BMS',
    ' SG_ Cur : 0|14@1+ (0.1,-600) [-600|1038.3] "A" BMS',
    ' SG_ Vol : 16|14@1+ (0.1,0) [0|1638.3] "V" BMS',
    ' SG_ Mode : 32|3@1+ (1,0) [0|7] "" BMS',
    ' SG_ Neg : 40|8@1+ (-0.5,10) [-117.5|10] "A" BMS',
    ' SG_ Fault : 48|3@1+ (1,0) [0|7] "" BMS', '',
    'BO_ 429 BMS2: 4 BMS',
    ' SG_ Temp : 0|32@1+ (1,0) [0|0] "degC" BMS', '',
    'BA_DEF_ BO_  "GenMsgCycleTime" INT 0 65535;',
    'BA_DEF_DEF_  "GenMsgCycleTime" 0;',
    'BA_ "GenMsgCycleTime" BO_ 428 10;',
    'BA_ "GenMsgCycleTime" BO_ 429 10;',
    'VAL_ 428 Cur 0 "-600~" 12000 "600" 12001 "Reserved~" 16382 "Reserved" 16383 "Invalid" ;',
    'VAL_ 428 Mode 0 "Off" 1 "Charging" 2 "Driving" 6 "Not Available" 7 "SNA" ;',
    'VAL_ 428 Neg 0 "10~" 200 "Unused~" ;',
    'VAL_ 428 Fault 0 "No Fault" 1 "Level 1 Fault" 2 "Error" 3 "Init" 4 "Default" 5 "Unknown" ;',
    'SIG_VALTYPE_ 429 Temp : 1;',
    '',
]
INVALID_FRAMES = range(40, 45)
RESERVED_FRAMES = range(60, 65)


class DBCInvalidAutoTests(unittest.TestCase):
    """识别规则、计划诊断、普通分析与fast的排除结果，以及关闭开关。"""

    def setUp(self):
        """在临时目录写DBC与100帧BLF。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
            import cantools
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.temporary = TemporaryDirectory(prefix='dbc-invalid-auto-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        text = chr(10).join(DBC_LINES)
        (self.root / 'bms.dbc').write_text(text, encoding='utf-8')
        self.database = cantools.database.load_string(text, 'dbc')
        message = self.database.get_message_by_frame_id(428)
        self.times = []
        with can.BLFWriter(str(self.root / 'bms.blf')) as writer:
            for k in range(100):
                # 正常帧电流−15.6A（原始码5844）、电压437.0V；无效帧与保留段帧直接写原始码。
                current = 16383 if k in INVALID_FRAMES else 12500 if k in RESERVED_FRAMES else 5844
                data = message.encode(dict(Cur=current, Vol=4370, Mode=1, Neg=0, Fault=0), scaling=False)
                writer.on_message_received(can.Message(timestamp=1700000000.0 + k / 100, arbitration_id=428,
                                                       is_extended_id=False, channel=0, data=data))
        with can.BLFReader(str(self.root / 'bms.blf')) as reader:
            self.times = [item.timestamp for item in reader]

    def config(self, current=None, **extra):
        """组成普通分析配置。参数: current为电流信号附加字段；extra为追加的顶层字段。返回: 配置字典。异常: 无。"""
        config = dict(config_version=4, dataset=dict(name='dbc_invalid'),
                      sources=[dict(paths=[str(self.root / 'bms.blf')], dbc_by_channel={'1': str(self.root / 'bms.dbc')})],
                      signals=[dict(name='current', field=dict(frame_id=428, signal='Cur'), **(current or {})),
                               dict(name='voltage', field=dict(frame_id=428, signal='Vol'))],
                      calculations=[dict(name='energy', operation='integral', expr='-current * voltage', unit='J')])
        config.update(extra)
        return config

    def energy(self, config, name):
        """运行普通分析。参数: config配置；name运行目录名。返回: (积分值, 状态)。异常: 计划或运行错误传播。"""
        result = AnalysisRunner().run(AnalysisPlan.from_dict(config), work_dir=self.root / name)
        try:
            row, = list(result.iter_calculations())
            return row.value, row.status
        finally:
            result.close()

    def hand(self, excluded):
        """按BLF实际时间手算积分。参数: excluded为不计入的帧号集合。返回: 积分值（J）。异常: 无。

        每帧值保持到下一帧；电流、电压取DBC解码值；被排除的帧到下一帧之间不计。
        """
        current, voltage = 5844 * 0.1 - 600, 4370 * 0.1
        reserved = 12500 * 0.1 - 600
        total = 0.0
        for k in range(99):
            if k in excluded:
                continue
            value = current if k not in INVALID_FRAMES and k not in RESERVED_FRAMES else (
                16383 * 0.1 - 600 if k in INVALID_FRAMES else reserved)
            total += -value * voltage * (self.times[k + 1] - self.times[k])
        return total

    def test_recognition_rules(self):
        """“~”区间、关键词、排除词、负倍率和没有无效文字的信号。"""
        from chronaxis.planning.dbc_defaults import _decoded_interval, _invalid_raw_ranges
        message = self.database.get_message_by_frame_id(428)
        signal = {item.name: item for item in message.signals}
        self.assertEqual(_invalid_raw_ranges(signal['Cur']),
                         [(12001, 16381, 'Reserved~'), (16382, 16382, 'Reserved'), (16383, 16383, 'Invalid')])
        self.assertEqual(_invalid_raw_ranges(signal['Mode']), [(6, 6, 'Not Available'), (7, 7, 'SNA')])
        # Fault、Error、Init、Default、Unknown都是正常状态。
        self.assertEqual(_invalid_raw_ranges(signal['Fault']), [])
        # 最后一项以“~”结尾时覆盖到位长上限；倍率为负时解码区间两端对调。
        self.assertEqual(_invalid_raw_ranges(signal['Neg']), [(200, 255, 'Unused~')])
        self.assertEqual(_decoded_interval(signal['Neg'], 200, 255), (-117.5, -90.0))
        self.assertEqual(_decoded_interval(signal['Cur'], 12001, 16381), (600.1000000000001, 1038.1000000000001))

    def test_gbk_labels_are_repaired_before_matching(self):
        """GBK编码的“无效”“保留~”按cp1252读入成乱码，还原后识别，诊断显示中文。"""
        text = chr(10).join(DBC_LINES).replace('16382 "Reserved" 16383 "Invalid"', '16382 "保留；" 16383 "无效"')
        (self.root / 'bms.dbc').write_bytes(text.encode('gbk'))
        plan = AnalysisPlan.from_dict(self.config())
        current = plan.signals[0].definition
        self.assertEqual(current.dbc_invalid_status, 'found')
        self.assertIn('16382 (保留, decoded value 1038.2 A)', current.dbc_invalid_note)
        self.assertIn('16383 (无效, decoded value 1038.3000000000002 A)', current.dbc_invalid_note)

    def test_plan_status_and_validate_messages(self):
        """识别结果冻结在信号定义中，validate逐信号列出；没有无效文字、IEEE浮点与ignore分别处理。"""
        from chronaxis import validate_analysis_plan
        config = self.config()
        config['signals'] += [dict(name='temperature', field=dict(frame_id=429, signal='Temp')),
                              dict(name='mode', field=dict(frame_id=428, signal='Mode'), dbc_invalid='ignore')]
        plan = AnalysisPlan.from_dict(config)
        definitions = {item.definition.name: item.definition for item in plan.signals}
        self.assertEqual(definitions['current'].invalid_ranges,
                         ((600.1000000000001, 1038.1000000000001), (1038.2, 1038.2), (1038.3000000000002, 1038.3000000000002)))
        self.assertEqual([definitions[name].dbc_invalid_status for name in ('current', 'voltage', 'temperature', 'mode')],
                         ['found', 'none', 'float', 'ignored'])
        self.assertEqual(definitions['mode'].invalid_ranges, ())
        warnings = validate_analysis_plan(plan).warnings
        self.assertTrue(any(text.startswith('current: excluded automatically by the DBC value table: raw codes 12001~16381 (Reserved~') for text in warnings))
        self.assertTrue(any('mark no invalid codes' in text and 'voltage' in text for text in warnings))
        self.assertTrue(any('IEEE floats' in text and 'temperature' in text for text in warnings))
        # 识别结果进入计划身份：关闭判定后计划身份不同，不会复用旧结果。
        self.assertNotEqual(AnalysisPlan.from_dict(self.config(dict(dbc_invalid='ignore'))).identity, plan.identity)

    def test_normal_run_excludes_invalid_and_reserved_frames(self):
        """默认排除16383与Reserved~段帧，结果等于valid_range写法和手算；ignore时恢复旧结果。两种后端一致。"""
        excluded = set(INVALID_FRAMES) | set(RESERVED_FRAMES)
        auto = self.energy(self.config(), 'auto')
        self.assertEqual(auto[1], 'partial')
        self.assertAlmostEqual(auto[0], self.hand(excluded), delta=abs(auto[0]) * 1e-8)
        ranged = self.energy(self.config(dict(valid_range=[-600, 600], dbc_invalid='ignore')), 'range')
        self.assertEqual(auto[0], ranged[0])
        ignored = self.energy(self.config(dict(dbc_invalid='ignore')), 'ignore')
        self.assertEqual(ignored[1], 'complete')
        self.assertAlmostEqual(ignored[0], self.hand(set()), delta=abs(ignored[0]) * 1e-8)
        numpy = AnalysisRunner('numpy').run(AnalysisPlan.from_dict(self.config()), work_dir=self.root / 'numpy')
        try:
            self.assertEqual(next(numpy.iter_calculations()).value, auto[0])
        finally:
            numpy.close()

    def test_enum_invalid_codes_become_unknown(self):
        """枚举信号的Not Available/SNA码成为无效（未知），而不是名为该文字的状态；ignore时仍是状态。"""
        from chronaxis.core.numeric import normalize_reference
        config = self.config()
        config['signals'].append(dict(name='mode', field=dict(frame_id=428, signal='Mode'), dtype='enum'))
        mode = AnalysisPlan.from_dict(config).signals[2].definition
        self.assertFalse(normalize_reference(mode, 7).valid)
        self.assertTrue(normalize_reference(mode, 1).valid)
        config['signals'][2]['dbc_invalid'] = 'ignore'
        mode = AnalysisPlan.from_dict(config).signals[2].definition
        self.assertTrue(normalize_reference(mode, 7).valid)

    def test_decoded_sources_reject_the_switch(self):
        """已解码信号表没有DBC取值表，写dbc_invalid报错。"""
        csv = self.root / 'meter.csv'
        csv.write_text('time,current\n0,1.0\n1,2.0\n', encoding='utf-8')
        config = dict(config_version=4, dataset=dict(name='csv'),
                      sources=[dict(name='meter', source_type='signal_csv', path=str(csv), time_column='time', time=dict(unit='s'))],
                      signals=[dict(name='current', source='meter', field='current', dtype='float64', unit='A',
                                    valid_for='2s', dbc_invalid='auto')],
                      calculations=[dict(name='peak', operation='sample_maximum', expr='current', unit='A')])
        with self.assertRaises(Exception) as caught:
            AnalysisPlan.from_dict(config)
        self.assertIn('dbc_invalid only applies to CAN signals decoded with a DBC', str(caught.exception))

    def fast(self, current, name, bucket=None):
        """运行一次fast（每帧固定10ms）。参数: current为电流附加字段；name输出目录名；bucket为可选方向桶。
        返回: (结果行, 运行清单warnings)。异常: 配置或运行错误传播。"""
        from chronaxis.fast import run
        config = self.config(current)
        del config['calculations']
        calculation = dict(name='energy', update_message=dict(frame_id=428),
                           parameters=dict(frame_duration=dict(value=0.01, unit='s')),
                           expr='-current * voltage * frame_duration', unit='J')
        if bucket:
            calculation['split_by_sign'] = dict(signal='current', bucket=bucket)
        config['message_calculations'] = [calculation]
        path = self.root / (name + '.json')
        path.write_text(json.dumps(config), encoding='utf-8')
        manifest = run(path, self.root / name)
        record = json.loads(manifest.read_text(encoding='utf-8'))
        table = manifest.parent / record['outputs'][0]['name']
        lines = table.read_text(encoding='utf-8-sig').splitlines()
        return lines[1].split(','), record['warnings']

    def test_fast_excludes_invalid_frames(self):
        """fast用同一判定：排除10帧后结果部分有效、警告给出帧数；ignore时完整；全部被排除时无法确定。"""
        current, voltage = 5844 * 0.1 - 600, 4370 * 0.1
        row, warnings = self.fast(None, 'fast_auto')
        self.assertEqual(row[3], 'partial')
        self.assertAlmostEqual(float(row[1]), -current * voltage * 0.01 * 90, delta=1e-6)
        self.assertIn('energy: excluded 10 frames of invalid data (invalid codes in the DBC value table, or the declared invalid values or valid range)', warnings)
        row, warnings = self.fast(dict(dbc_invalid='ignore'), 'fast_ignore')
        self.assertEqual(row[3], 'complete')
        # 声明的valid_range在fast中同样生效（以前会被拒绝）。
        row, _ = self.fast(dict(dbc_invalid='ignore', valid_range=[-600, 600]), 'fast_range')
        self.assertEqual(row[3], 'partial')
        self.assertAlmostEqual(float(row[1]), -current * voltage * 0.01 * 90, delta=1e-6)
        # 所有帧都被排除时不报正常的0。
        row, _ = self.fast(dict(valid_range=[-600, -500]), 'fast_none')
        self.assertEqual((row[1], row[3]), ('', 'indeterminate'))


if __name__ == '__main__':
    unittest.main()
