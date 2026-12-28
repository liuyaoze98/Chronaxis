"""解码导出写成MF4（MF4-01/D1）。

2026-12-22 | [school] liuyaoze。
真值依据: 数据与test_decoded_csv相同，取值对照那里的手算表T1；文件用mdf4_walk按标准的块结构逐字节读，不用被测的读取代码。
    其余输入与写法对照同一份请求写出的CSV。
"""
import csv
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

import can

import frame_edit_data as data
from mdf4_walk import Walk, missing, raw_value, stamp_ns
from test_decoded_csv import COOLANT, T1

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

START = 1783094346 * 10 ** 9  # ASC日期行2026-07-03 15:59:06，按UTC数值。
GROUPS = {'CAN1.BMS_Status': ('PackVoltage', 'PackCurrent', 'Mode', 'Temp', 'BMS_Counter', 'BMS_Checksum'), 'CAN1.VCU1': ('VehSpd', 'Torque', 'VCU_Counter', 'VCU_Checksum'),
          'CAN1.MuxMsg': ('Page',), 'CAN1.MuxMsg.Page=0': ('ValueA',), 'CAN1.MuxMsg.Page=1': ('ValueB',), 'CAN1.FloatMsg': ('F32',)}
WIDE_DBC = """VERSION ""
NS_ :
BS_:
BU_: A
BO_ 256 Wide: 64 A
 SG_ U64 : 0|64@1+ (1,0) [0|0] "" A
 SG_ I33 : 64|33@1- (1,0) [0|0] "" A
 SG_ U17 : 104|17@1+ (0.25,-3) [0|0] "m" A
 SG_ F64 : 128|64@1- (2,1) [0|0] "" A
 SG_ State : 192|8@1- (0.5,0) [0|0] "V" A
BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","J1939PG","r4","r5","r6","r7","r8","r9","r10","r11","r12","r13","StandardCAN_FD","ExtendedCAN_FD";
BA_DEF_DEF_ "VFrameFormat" "StandardCAN";
BA_ "VFrameFormat" BO_ 256 14;
VAL_ 256 State -1 "Off" 100 "Full" ;
SIG_VALTYPE_ 256 F64 : 2;
"""

NESTED_DBC = """VERSION ""
NS_ :
BS_:
BU_: A
BO_ 256 Nested: 8 A
 SG_ Outer M : 0|8@1+ (1,0) [0|0] "" A
 SG_ Inner m1M : 8|8@1+ (1,0) [0|0] "" A
 SG_ Deep m2 : 16|8@1+ (1,0) [0|0] "" A
SG_MUL_VAL_ 256 Inner Outer 1-1;
SG_MUL_VAL_ 256 Deep Inner 2-2,5-5;
"""


def values(walk: Walk, physical: bool = True) -> dict:
    """文件里每个信号的取值。参数: walk (Walk): 读好的文件；physical (bool): True为物理值，False为原始码。返回: {组名: {信号: [(秒, 值), ...]}}，标着没有值的不算。异常: 断言失败。"""
    result = {}
    for group in walk.groups:
        found = result.setdefault(group['name'], {})
        for name, channel in list(group['channels'].items())[1:]:
            rule = channel['rule']
            line = rule if rule and rule[0] == 'linear' else rule[2] if rule and len(rule) == 3 else ('linear', 0.0, 1.0)
            items = found.setdefault(name, [])
            for row in range(group['count']):
                raw = raw_value(group, name, row)
                if missing(group, name, row):
                    assert raw == 0
                    continue
                items.append((float(stamp_ns(group, 'time', row) / 10 ** 9), raw * line[2] + line[1] if physical and type(raw) is not bytes else raw))
    return result


def table(path: Path) -> list:
    """CSV里每个信号的取值，按列的先后。参数: path (Path): 数值表。返回: [[(秒, 值文字), ...], ...]。异常: 无。"""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.reader(stream))
    return [[(float(row[at]), row[at + 1]) for row in rows[1:] if row[at]] for at in range(0, len(rows[0]), 2)]


class DecodedMF4Tests(unittest.TestCase):
    """can decode写MF4。状态: root为临时目录，里面有DBC与ASC；serial为结果目录的编号。"""

    def setUp(self) -> None:
        """准备数据。参数: 无。返回: None。异常: 无。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.serial = Path(folder.name), 0
        data.write_files(self.root)

    def output(self) -> Path:
        """下一个结果目录。参数: 无。返回: Path。异常: 无。"""
        self.serial += 1
        return self.root / f'out_{self.serial}'

    def decode(self, inputs: object = 'a.asc', format: str = 'mf4', **options) -> 'DecodeResult':
        """用Python参数运行一次。参数: inputs (object): 输入文件名或列表；format (str): 格式；options: 其余参数。返回: DecodeResult。异常: 原样传出。"""
        options.setdefault('dbc_by_channel', {'1': str(self.root / 'accept.dbc')})
        names = [inputs] if type(inputs) is str else inputs
        return decode_can_files([str(self.root / name) for name in names], self.output(), format=format, name='all', **options)

    def test_hand_values(self) -> None:
        """每组有哪些信号、单位、换算、文字、取值与手算表相同；4个字节的短帧里放不下的四个信号标为没有值；记录与摘要。参数: 无。返回: None。异常: 断言失败。"""
        result = self.decode()
        self.assertEqual(([path.name for path in result.tables], result.signals), (['all.mf4'], None))
        self.assertEqual(sorted(item.name for item in result.record.parent.iterdir()), sorted(['all.mf4', result.record.name, result.html_report.name]))  # HTML-REPORT-01起默认另写报告。
        walk = Walk(result.tables[0].read_bytes())
        self.assertEqual((walk.start, walk.zone), (START, (0, 0, 1)))
        self.assertEqual({group['name']: tuple(group['channels'])[1:] for group in walk.groups}, GROUPS)
        found = values(walk)
        for group, names in GROUPS.items():
            for name in names:
                with self.subTest(signal=name):
                    self.assertEqual([(seconds, round(value, 9)) for seconds, value in found[group][name]], [(float(t), float(v)) for t, v in T1[name]])
        battery = walk.groups[0]
        self.assertEqual((battery['count'], battery['spare'], [missing(battery, name, 4) for name in GROUPS['CAN1.BMS_Status']]), (5, 1, [False, False, True, True, True, True]))
        self.assertEqual(battery['comment'], 'CAN channel 1, frame ID 0x1E5, accept.dbc')
        self.assertEqual([(channel['unit'], channel['rule'], channel['size'], channel['type']) for channel in battery['channels'].values()][1:5],
                         [('V', ('linear', 0.0, 0.1), 2, 0), ('A', ('linear', 0.0, 0.1), 2, 2), ('', ('text', {0.0: 'Idle', 1.0: 'Charging', 2.0: 'Discharging', 15.0: 'Invalid'}), 1, 0),
                          ('degC', ('linear', -40.0, 1.0), 1, 0)])
        self.assertEqual([group['spare'] for group in walk.groups], [1, 1, 0, 0, 0, 0])
        details = result.details
        self.assertEqual([(item['file'], item['groups'], item['records']) for item in details['tables']], [('all.mf4', 6, 5 + 7 + 4 + 2 + 1 + 2)])
        self.assertEqual((details['format'], details['frames']['read'], details['frames']['decoded'], details['signals'], details['without_values']), ('mf4', 22, 18, 14, []))
        self.assertNotIn('signal_list', details)

    def test_same_as_csv(self) -> None:
        """各种输入、选法与截取：每个信号的秒数与值，和同一份请求写出的CSV逐个相同。参数: 无。返回: None。异常: 断言失败。"""
        later = data.ASC_TEXT.replace('03:59:06', '03:59:16')
        (self.root / 'b.asc').write_text(later, 'ascii')
        blf = convert_can_files([self.root / 'a.asc'], self.root, format='blf', name='a')
        mf4 = convert_can_files([self.root / 'a.asc'], self.root, format='mf4', name='a')
        self.assertEqual((len(blf.files), len(mf4.files)), (1, 1))
        long = {'name': 'raw', 'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 1, 'byte_count': 3, 'byte_order': 'big_endian'}}
        for inputs, options in (('a.asc', {}), (['a.asc', 'b.asc'], {}), ('a.blf', {}), ('a.mf4', {}), ('a.asc', dict(ranges=['a.asc@1~a.asc@3'])), ('a.asc', dict(ids=['0x1E5', '0x3E8'])),
                                ('a.asc', dict(messages=['0x2AE'], signals=[dict(frame_id='0x1E5', signal='Mode'), COOLANT, long])), ('a.asc', dict(signals=[COOLANT], dbc_by_channel=None)),
                                ('a.asc', dict(dbc_by_channel={str(n): str(self.root / 'accept.dbc') for n in (1, 2)}))):
            with self.subTest(inputs=inputs, **options):
                texts = table(self.decode(inputs, 'csv', **options).tables[0])
                walk = Walk(self.decode(inputs, **options).tables[0].read_bytes())
                found = [items for group in values(walk).values() for items in group.values()]
                self.assertEqual(sorted([(t, round(float(v), 9)) for t, v in items] for items in texts), sorted([(t, round(v, 9)) for t, v in items] for items in found))
                codes = [items for group in values(walk, False).values() for items in group.values()]
                self.assertEqual(sorted([(t, float(v)) for t, v in items] for items in table(self.decode(inputs, 'csv', values='raw', **options).tables[0])), sorted([(t, float(v)) for t, v in items] for items in codes))

    def test_widths(self) -> None:
        """64位整数、33位有符号数、双精度、带系数的取值表、超过8个字节的一段：原始码一位不差，换算与DBC相同。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'wide.dbc').write_text(WIDE_DBC, 'ascii')
        rows = [((1 << 64) - 1, -(1 << 32), 131071, -0.1, -1), (1, (1 << 32) - 1, 0, 1e300, 100), (0, 0, 5, 0.0, 7)]
        payloads = [struct.pack('<Q', a) + (b % (1 << 33)).to_bytes(5, 'little') + c.to_bytes(3, 'little') + struct.pack('<db', d, e) + bytes(range(39)) for a, b, c, d, e in rows]
        with can.BLFWriter(str(self.root / 'w.blf')) as stream:
            for index, payload in enumerate(payloads):
                stream.on_message_received(can.Message(timestamp=1.7e9 + index, arbitration_id=256, is_extended_id=False, is_fd=True, data=payload, dlc=64, channel=0))
        tail = {'name': 'tail', 'channel': 1, 'frame_id': 256, 'bits': {'byte': 25, 'byte_count': 39}}
        walk = Walk(self.decode('w.blf', dbc_by_channel={'1': str(self.root / 'wide.dbc')}, messages=[256], signals=[tail]).tables[0].read_bytes())
        wide, tail = walk.groups
        self.assertEqual([tuple(raw_value(wide, name, row) for name in ('U64', 'I33', 'U17', 'F64', 'State')) for row in range(3)], rows)
        self.assertEqual([(item['size'], item['type'], item['unit'], item['rule']) for item in list(wide['channels'].values())[1:]],
                         [(8, 0, '', None), (8, 2, '', None), (4, 0, 'm', ('linear', -3.0, 0.25)), (8, 4, '', ('linear', 1.0, 2.0)), (1, 2, 'V', ('text', {-1.0: 'Off', 100.0: 'Full'}, ('linear', 0.0, 0.5)))])
        self.assertEqual((tail['name'], [raw_value(tail, 'tail', row) for row in range(3)]), ('CAN1.0x100', [bytes(range(39))] * 3))

    def test_nested_multiplexer(self) -> None:
        """两层复用：组名从外层写到里层，下级信号只在两层都符合的帧里有值。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'nested.dbc').write_text(NESTED_DBC, 'ascii')
        with can.BLFWriter(str(self.root / 'n.blf')) as stream:
            for index, head in enumerate(((1, 2), (1, 5), (1, 3), (0, 2))):
                stream.on_message_received(can.Message(timestamp=1.7e9 + index, arbitration_id=256, is_extended_id=False, data=bytes([*head, 7 + index, 0, 0, 0, 0, 0]), channel=0))
        found = values(Walk(self.decode('n.blf', dbc_by_channel={'1': str(self.root / 'nested.dbc')}).tables[0].read_bytes()))
        self.assertEqual({name: {key: [value for _, value in items] for key, items in group.items()} for name, group in found.items()},
                         {'CAN1.Nested': dict(Outer=[1, 1, 1, 0]), 'CAN1.Nested.Outer=1': dict(Inner=[2, 5, 3]), 'CAN1.Nested.Outer=1.Inner=2,5': dict(Deep=[7, 8])})

    def test_mixed_frame_types(self) -> None:
        """同一个ID既有经典帧又有CAN FD帧、短帧夹在中间：CSV与MF4里每个信号都按帧的先后（BUG-DECODE-001）。参数: 无。返回: None。异常: 断言失败。"""
        with can.BLFWriter(str(self.root / 'm.blf')) as stream:
            for index in range(12):
                size = 2 if index % 5 == 2 else 8
                stream.on_message_received(can.Message(timestamp=1.7e9 + index, arbitration_id=256, is_extended_id=False, is_fd=index % 3 == 1, data=bytes([index] * size), channel=0))
        signals = [{'name': name, 'channel': 1, 'frame_id': 256, 'bits': {'byte': byte}} for name, byte in (('near', 0), ('far', 7))]
        expected = [[(float(n), float(n)) for n in range(12)], [(float(n), float(n)) for n in range(12) if n % 5 != 2]]
        self.assertEqual([[(t, float(v)) for t, v in items] for items in table(self.decode('m.blf', 'csv', signals=signals, dbc_by_channel=None).tables[0])], expected)
        walk = Walk(self.decode('m.blf', signals=signals, dbc_by_channel=None).tables[0].read_bytes())
        self.assertEqual((len(walk.groups), list(values(walk)['CAN1.0x100'].values())), (1, expected))

    def test_read_back(self) -> None:
        """写出的文件作signal_mdf来源分析，与直接分析报文的结果相同；单位与取值表取自文件。参数: 无。返回: None。异常: 断言失败。"""
        made = self.decode()
        rows = {}
        for kind in ('frames', 'signals'):
            source = (dict(name='can', paths=['a.asc'], dbc_by_channel={'1': 'accept.dbc'}, reader=dict(decode_policy='partial')) if kind == 'frames' else dict(name='can', source_type='signal_mdf', paths=[str(made.tables[0])]))
            def field(message: str, frame: str, signal: str) -> dict:
                """信号的位置。参数: message (str)、frame (str)、signal (str): 报文名、ID、信号名。返回: field的写法。异常: 无。"""
                return dict(channel=1, frame_id=frame, signal=signal) if kind == 'frames' else dict(group='CAN1.' + message, channel=signal)
            signals = [dict(name='u', source='can', field=field('BMS_Status', '0x1E5', 'PackVoltage'), valid_for='2s'), dict(name='mode', source='can', field=field('BMS_Status', '0x1E5', 'Mode'), valid_for='2s'),
                       dict(name='speed', source='can', field=field('VCU1', '0x2AE', 'VehSpd'), valid_for='2s')]
            raw = dict(config_version=4, dataset={'name': 'x'}, sources=[source], signals=signals,
                       rules=[dict(name='charging', rule_type='condition_duration', condition='mode == "Charging" and u > 100', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')],
                       calculations=[dict(name='u_mean', operation='sample_mean', expr='u'), dict(name='distance', operation='integral', expr='speed', unit='km'),
                                     dict(name='u_charging', operation='integral', expr='u', scope=dict(rule='charging'))])
            with AnalysisRunner().run(AnalysisPlan.from_dict(raw, base_dir=self.root), work_dir=self.root / f'work_{kind}') as result:
                rows[kind] = [(item.calculation_id, item.value, item.unit, item.status) for item in result.iter_calculations()]
        self.assertEqual(len(rows['frames']), 3)
        self.assertEqual(rows['signals'], rows['frames'])

    def test_config_and_command(self) -> None:
        """配置文件与命令行：摘要、记录、--json；没取到值的信号列在记录里。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'decode.json'
        path.write_text(json.dumps(dict(sources=[dict(paths='a.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(decoded_mf4=dict(name='all', messages=['0x3E8'], filter=dict(ids=['0x3E8']))),
                                        ranges=[dict(start='a.asc@2', end='a.asc@3')])), 'utf-8')
        for extra in ([], ['--json']):
            text, target = io.StringIO(), self.output()
            with redirect_stdout(text):
                self.assertEqual(main(['can', 'decode', str(path), '--output', str(target), *extra]), 0)
            record = next(target.glob('decode_record_*.txt')).read_text('utf-8')
            self.assertIn('ValueB(1,MuxMsg,accept.dbc)', record)
            self.assertNotIn('ValueA(', record)
            self.assertRegex(record, r'values +raw codes with their conversion')
            if extra:
                found = json.loads(text.getvalue())
                self.assertEqual((found['signals'], found['details']['without_values'], found['details']['format']), (None, ['ValueB(1,MuxMsg,accept.dbc)'], 'mf4'))
            else:
                self.assertRegex(text.getvalue(), r'2 signals in 1 MF4 file')
                self.assertRegex(text.getvalue(), r'all\.mf4  2 groups, 2 records, [0-9,]+ bytes')
                self.assertRegex(text.getvalue(), r'no values +1 signal; the record lists them')

    def test_errors(self) -> None:
        """写法不对、写错命令、已有同名文件、没有取到值：报错，结果目录里不留东西。参数: 无。返回: None。异常: 断言失败。"""
        def run(outputs: dict, command: str = 'decode') -> tuple:
            """用配置文件运行一次。参数: outputs (dict): 配置的outputs；command (str): 命令。返回: (退出码, 报错)。异常: 无。"""
            path, errors = self.root / 'bad.json', io.StringIO()
            path.write_text(json.dumps(dict(sources=[dict(paths='a.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=outputs)), 'utf-8')
            with redirect_stderr(errors):
                return main(['can', command, str(path), '--output', str(self.output())]), errors.getvalue()
        for outputs, command, message in ((dict(decoded_mf4=dict(values='raw')), 'decode', r'\$\.outputs\.decoded_mf4\.values.*delete values'), (dict(decoded_mf4=dict(datetime=True)), 'decode', 'delete datetime'),
                                          (dict(decoded_mf4={}, decoded_csv={}), 'decode', 'this config has decoded_csv and decoded_mf4'), (dict(decoded_mf4={}), 'convert', r'outputs\.decoded_mf4\); run it with chronaxis can decode'),
                                          (dict(decoded_mf4=dict(name='x.csv')), 'decode', 'does not match the export format mf4'), (dict(decoded_mf4=dict(messages=['0x111'])), 'decode', r'decoded_mf4\.messages\[0\]'),
                                          (dict(decoded_mf4=dict(signals=[])), 'decode', r'decoded_mf4\.signals'), (dict(decoded_mf4=dict(filter=dict(ids=[]))), 'decode', r'decoded_mf4\.filter')):
            with self.subTest(message=message):
                code, text = run(outputs, command)
                self.assertEqual(code, 2)
                self.assertRegex(text, message)
                self.assertFalse(self.root.joinpath(f'out_{self.serial}').exists())
        with self.assertRaisesRegex(PlanValidationError, '^values '):
            self.decode(values='raw')
        with self.assertRaisesRegex(PlanValidationError, '^format '):
            self.decode(format='xlsx')
        made = self.decode()
        with self.assertRaisesRegex(PlanValidationError, r'all\.mf4'):
            decode_can_files(self.root / 'a.asc', made.record.parent, dbc_by_channel={'1': str(self.root / 'accept.dbc')}, name='all', format='mf4')
        decode_can_files(self.root / 'a.asc', made.record.parent, dbc_by_channel={'1': str(self.root / 'accept.dbc')}, name='all')
        with self.assertRaisesRegex(ValueError, 'None of the chosen signals has a value'):
            self.decode(ranges=['a.asc@3.4~a.asc@4'], signals=[dict(frame_id='0x1E5', signal='Mode')])
        self.assertEqual(list(self.root.joinpath(f'out_{self.serial}').iterdir()), [])

    def test_start_and_zone(self) -> None:
        """没有日期的来源：文件头不写日期，时间从0起。MF4来源的时差照抄。参数: 无。返回: None。异常: 断言失败。"""
        lines = data.ASC_TEXT.splitlines(True)
        (self.root / 'plain.asc').write_text(''.join(lines[1:3] + lines[4:-1]), 'ascii')
        walk = Walk(self.decode('plain.asc').tables[0].read_bytes())
        self.assertEqual((walk.start, float(stamp_ns(walk.groups[1], 'time', 0))), (0, 0.25e9))
        content = bytearray(convert_can_files([self.root / 'a.asc'], self.root, format='mf4', name='a').files[0].read_bytes())
        struct.pack_into('<QhhB', content, 136, START - 8 * 3600 * 10 ** 9, 480, 0, 2)
        (self.root / 'zone.mf4').write_bytes(content)
        walk = Walk(self.decode('zone.mf4').tables[0].read_bytes())
        self.assertEqual((walk.start, walk.zone), (START - 8 * 3600 * 10 ** 9, (480, 0, 2)))


if __name__ == '__main__':
    unittest.main()
