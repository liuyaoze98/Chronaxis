"""CAN-TOOLS-03/C2：分析配置里按规则与窗口改写报文（outputs.can_frames.edits的when）的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC；c.asc是a.asc去掉3.5秒的短帧、末尾加一帧4秒的0x700作会话终点（分析的会话范围是[0, 4)秒），
    与主会话验收数据c.asc相同，在临时目录里生成。分析配置：信号mode取Mode、pack_voltage取PackVoltage（valid_for都是1.5s），
    原帧导出写ASC、不写scope（整会话）。Mode在0、1、2、3秒依次是0、1、2、7；电压依次是401.2、401.3、401.4、401.5。
真值依据: 方案第十三节第9小节的手算表P1至P9（主会话先手算；这里逐字节断言，不从程序结果反推）与方案六.2、六.4：
    when: {rule}只改每次活动[开始, 结束)里的帧（起止与scope: {rule}相同），时刻型事件只改恰在那一刻的帧，when: {window}只改片段里的帧；
    条件按原文件的值计算。另核对：退回逐帧导出时结果与直接导出相同；validate列出改写；运行清单里有各条改写的计数。
"""

import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import frame_edit_data as data

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError

SIGNALS = [dict(name='mode', field=dict(frame_id='0x1E5', signal='Mode'), valid_for='1.5s'),
           dict(name='pack_voltage', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1.5s')]  # 手算表里的两个信号。
RULES = {'on': dict(name='on', rule_type='condition_duration', condition='mode >= 1', minimum_duration='0s', duration_comparison='>='),
         'mid': dict(name='mid', rule_type='condition_duration', condition='mode >= 1 and mode <= 2', minimum_duration='0s', duration_comparison='>='),
         'late': dict(name='late', rule_type='condition_duration', condition='mode >= 0 and time >= "2026-07-03 15:59:07.5"',
                      minimum_duration='0s', duration_comparison='>='),
         'edge': dict(name='edge', rule_type='rising_edge', condition='mode >= 2'),
         'high': dict(name='high', rule_type='condition_duration', condition='pack_voltage > 401.25', minimum_duration='0s', duration_comparison='>=')}
AFTER = dict(name='after', rule='edge', anchor='point', pre='0s', post='1s', merge='none')  # P5的窗口：片段[2, 3)。


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


def data_of(line: str) -> str:
    """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 例如'00 00 83 FF A1 41 51 8E'。异常: 无。"""
    parts = line.split()
    return ' '.join(parts[6:6 + int(parts[5], 16)])


class AnalysisEditTests(unittest.TestCase):
    """分析配置里的改写：按规则的活动、时刻型事件、窗口片段改哪些帧。"""

    def setUp(self):
        """建临时目录并写入DBC与c.asc。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith('   3.500000')]
        lines.insert(lines.index('End TriggerBlock'), '   4.000000 1  700             Rx   d 8 00 00 00 00 00 00 00 00')
        (self.root / 'c.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, edits: 'list | None', rules: tuple = (), windows: tuple = (), **frames) -> dict:
        """组一份分析配置。参数: edits (list | None): outputs.can_frames.edits，None表示不改写；rules (tuple): 用到的规则名；
        windows (tuple): 窗口配置；frames: 并进outputs.can_frames的其余项。返回: 配置dict。异常: 无。"""
        can_frames = dict({'format': 'asc', 'name': 'out'}, **frames)
        if edits is not None:
            can_frames['edits'] = edits
        return dict(config_version=4, dataset=dict(name='edits'), sources=[dict(paths=['c.asc'], dbc_by_channel={'1': 'accept.dbc'})],
                    signals=SIGNALS, rules=[RULES[name] for name in rules], windows=list(windows), outputs=dict(can_frames=can_frames))

    def run_plan(self, config: dict) -> tuple:
        """运行一份分析配置。参数: config (dict): 配置。返回: (导出的帧文件列表, 运行清单dict)。异常: 运行错误原样传出。"""
        self.serial += 1
        plan = AnalysisPlan.from_dict(config, base_dir=self.root)
        with AnalysisRunner().run(plan, work_dir=self.root / f'work_{self.serial}') as result:
            manifest = result.write(self.root / f'out_{self.serial}')
        folder = Path(manifest.manifest_path).parent
        files = sorted(folder.glob('exports_*/export-*/out*.asc')) + sorted(folder.glob('exports_*/export-*/out*.blf'))
        return files, json.loads(Path(manifest.manifest_path).read_text(encoding='utf-8'))

    def changed(self, edits: list, rules: tuple = (), windows: tuple = (), **frames) -> dict:
        """运行带改写与不带改写的两份配置，逐行比较。

        参数: edits (list): 改写；rules (tuple): 规则名；windows (tuple): 窗口；frames: outputs.can_frames的其余项。
        返回: {行时间文字: 改后的数据字节}，只含不同的行。异常: 断言失败。
        """
        plain, _ = self.run_plan(self.config(None, rules, windows, **frames))
        edited, manifest = self.run_plan(self.config(edits, rules, windows, **frames))
        before, after = frame_lines(plain[0]), frame_lines(edited[0])
        self.assertEqual(len(before), len(after))
        self.last_manifest = manifest
        return {line.split()[0]: data_of(line) for line, old in zip(after, before) if line != old}

    def test_p1_activity_to_session_end(self):
        """P1：on（mode >= 1，活动[1, 4)到会话终点），pack_voltage写0——0x1E5在1、2、3秒三帧第0、1字节变成00 00，0秒那帧不变；
        运行清单里有这条改写的计数。参数: 无。返回: None。异常: 断言失败。"""
        changed = self.changed([dict(signal='pack_voltage', value=0, when=dict(rule='on'))], ('on',))
        self.assertEqual(changed, {'1.000000': '00 00 83 FF A1 41 51 8E', '2.000000': '00 00 83 FF A2 41 52 8B',
                                   '3.000000': '00 00 83 FF A7 41 53 84'})
        edits = self.last_manifest['run']['frame_edits']
        self.assertEqual((edits[0]['frames']['hit'], edits[0]['frames']['changed']), (3, 3))
        self.assertEqual(edits[0]['when'], {'rule': 'on'})

    def test_p2_p3_activity_and_time_condition(self):
        """P2：mid（活动[1, 3)），VehSpd写0——VCU1在1.25、1.75、2.25、2.75秒四帧变成00 00 9F 38 00 00 0j cc；
        P3：late（mode >= 0且time >= 15:59:07.5，活动[1.5, 4)），Torque写0——1.75、2.25、2.75、3.25秒四帧第2、3字节变成90 00。
        参数: 无。返回: None。异常: 断言失败。"""
        changed = self.changed([dict(field=dict(frame_id='0x2AE', signal='VehSpd'), value=0, when=dict(rule='mid'))], ('mid',))
        self.assertEqual(changed, {'1.250000': '00 00 9F 38 00 00 02 4A', '1.750000': '00 00 9F 38 00 00 03 44',
                                   '2.250000': '00 00 9F 38 00 00 04 3E', '2.750000': '00 00 9F 38 00 00 05 38'})
        changed = self.changed([dict(field=dict(frame_id='0x2AE', signal='Torque'), value=0, when=dict(rule='late'))], ('late',))
        self.assertEqual(changed, {'1.750000': '0D D4 90 00 00 00 03 44', '2.250000': '0D D9 90 00 00 00 04 3E',
                                   '2.750000': '0D DE 90 00 00 00 05 38', '3.250000': '0D E3 90 00 00 00 06 32'})

    def test_p4_p5_moment_and_window(self):
        """P4：edge（rising_edge，mode >= 2，时刻2秒）——甲PackVoltage写0只改恰在2秒的那一帧；乙VehSpd写0一帧也不改，
        摘要提醒时刻型事件只改同一时刻的帧。P5：窗口after（围绕edge，pre 0s、post 1s，片段[2, 3)），VehSpd写0——2.25、2.75秒两帧变。
        参数: 无。返回: None。异常: 断言失败。"""
        changed = self.changed([dict(signal='pack_voltage', value=0, when=dict(rule='edge'))], ('edge',))
        self.assertEqual(changed, {'2.000000': '00 00 83 FF A2 41 52 8B'})
        changed = self.changed([dict(field=dict(frame_id='0x2AE', signal='VehSpd'), value=0, when=dict(rule='edge'))], ('edge',))
        self.assertEqual(changed, {})
        record = self.last_manifest['run']['frame_edits'][0]
        self.assertIn('the activities of rule edge are moments', record['note'])
        changed = self.changed([dict(field=dict(frame_id='0x2AE', signal='VehSpd'), value=0, when=dict(window='after'))], ('edge',), (AFTER,))
        self.assertEqual(sorted(changed), ['2.250000', '2.750000'])

    def test_p6_p7_override_and_original_values(self):
        """P6：先PackVoltage写400（不写when），再写0配when: {rule: mid}——0、3秒是A0 0F，1、2秒是00 00，第一条有2帧被覆盖；
        P7：high（pack_voltage > 401.25，活动[1, 4)），pack_voltage写0——1、2、3秒三帧变成00 00，条件按原文件的值算。
        参数: 无。返回: None。异常: 断言失败。"""
        changed = self.changed([dict(signal='pack_voltage', value=400), dict(signal='pack_voltage', value=0, when=dict(rule='mid'))], ('mid',))
        self.assertEqual({key: value[:5] for key, value in changed.items()},
                         {'0.000000': 'A0 0F', '1.000000': '00 00', '2.000000': '00 00', '3.000000': 'A0 0F'})
        self.assertEqual(self.last_manifest['run']['frame_edits'][0]['frames']['overridden'], 2)
        changed = self.changed([dict(signal='pack_voltage', value=0, when=dict(rule='high'))], ('high',))
        self.assertEqual(sorted(changed), ['1.000000', '2.000000', '3.000000'])

    def test_p8_config_errors(self):
        """P8：when写了不存在的规则或窗口；signal引用了写有conversion的信号；edits与resampling同写；分析配置写ranges——检查配置时都报错。
        参数: 无。返回: None。异常: 断言失败。"""
        converted = dict(name='kilo', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1.5s', unit='kV')  # DBC里是V，换算成kV。
        cases = ((self.config([dict(signal='pack_voltage', value=0, when=dict(rule='nope'))], ('on',)), 'edits[0].when.rule', "'nope' is not a rule"),
                 (self.config([dict(signal='pack_voltage', value=0, when=dict(window='nope'))], ('on',)), 'edits[0].when.window', "'nope' is not a window"),
                 (dict(self.config([dict(signal='kilo', value=0)]), signals=SIGNALS + [converted]), 'edits[0].signal', 'has a conversion'),
                 (self.config([dict(signal='pack_voltage', value=0)], resampling=dict(period='1s', max_gap='2s', messages=[dict(frame_id='0x1E5', continuous=['PackVoltage'])])),
                  'edits', 'cannot be combined with resampling'),
                 (self.config([dict(signal='pack_voltage', value=0, ranges=[dict(start='0', end='1')])]), 'edits[0].ranges', 'not ranges'),
                 (self.config([dict(signal='nope', value=0)]), 'edits[0].signal', 'is not a signal defined in signals'))
        for config, path, text in cases:
            with self.subTest(path=path):
                with self.assertRaises(PlanValidationError) as caught:
                    AnalysisPlan.from_dict(config, base_dir=self.root)
                issue = caught.exception.diagnostics[0]
                self.assertEqual(issue.path, '$.outputs.can_frames.' + path)
                self.assertIn(text, issue.message)

    def test_p9_blf_and_window_scope(self):
        """P9：同P1，输出写BLF——用can decode解回来，PackVoltage在1、2、3秒是0、0秒是401.2；另一份写scope只导出窗口after里的报文：
        只写出片段[2, 3)里的帧，其中符合条件的0x1E5（2秒）是改过的。参数: 无。返回: None。异常: 断言失败。"""
        import csv
        from chronaxis.can_decode import decode_can_files
        files, _ = self.run_plan(self.config([dict(signal='pack_voltage', value=0, when=dict(rule='on'))], ('on',), format='blf'))
        config = dict(sources=[dict(paths=str(files[0]), dbc_by_channel={'1': str(self.root / 'accept.dbc')})],
                      outputs=dict(decoded_csv=dict(name='d', messages=['0x1E5'])))
        (self.root / 'decode.json').write_text(json.dumps(config), encoding='utf-8')
        result = decode_can_files(self.root / 'decode.json', self.root / 'decoded')
        with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
            table = list(csv.reader(stream))
        column = table[0].index('PackVoltage(1,BMS_Status,accept.dbc)')
        self.assertEqual([row[column] for row in table[1:] if row[column]], ['401.2', '0', '0', '0'])
        files, _ = self.run_plan(self.config([dict(signal='pack_voltage', value=0, when=dict(rule='on'))], ('on', 'edge'), (AFTER,),
                                             scope=dict(window='after'), name='out_{window}_{n}'))
        lines = frame_lines(files[0])
        self.assertTrue(all(2.0 <= float(line.split()[0]) < 3.0 for line in lines))
        self.assertEqual([data_of(line) for line in lines if ' 1E5 ' in line], ['00 00 83 FF A2 41 52 8B'])

    def test_frame_path_matches_direct_path(self):
        """退回逐帧导出（关掉直接导出）时结果与直接导出相同：P1、P5的改写写出的帧文件逐字节相同，计数也相同。
        参数: 无。返回: None。异常: 断言失败。"""
        import chronaxis.execution.record_exports as exports
        for edits, rules, windows in (([dict(signal='pack_voltage', value=0, when=dict(rule='on'))], ('on',), ()),
                                      ([dict(field=dict(frame_id='0x2AE', signal='VehSpd'), value=0, when=dict(window='after'))], ('edge',), (AFTER,))):
            with self.subTest(edits=edits):
                direct, direct_manifest = self.run_plan(self.config(edits, rules, windows))
                with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', False):
                    by_frame, frame_manifest = self.run_plan(self.config(edits, rules, windows))
                # 两条路径写ASC行的格式本来就不同（直接导出照抄原行，逐帧导出由字段生成）：比较每帧的时间、通道、ID与数据。
                content = lambda path: [(parts[0], parts[1], parts[2].upper(), data_of(line).upper()) for line in frame_lines(path)
                                        for parts in [line.split()]]
                self.assertEqual(content(by_frame[0]), content(direct[0]))
                self.assertEqual([item['frames'] for item in frame_manifest['run']['frame_edits']],
                                 [item['frames'] for item in direct_manifest['run']['frame_edits']])

    def test_validate_lists_edits(self):
        """validate列出每条改写：信号、所在报文与位、写入的物理值和原始码、when。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.planning.reports import frame_edit_messages
        plan = AnalysisPlan.from_dict(self.config([dict(signal='pack_voltage', value=0, when=dict(rule='on'))], ('on',)), base_dir=self.root)
        lines = frame_edit_messages(plan)
        self.assertEqual(lines[0], 'edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 0 V = code 0 (0x0000), '
                                   'bytes 0-1, little_endian, unsigned; when rule on')
        self.assertIn('checksums may no longer match', lines[-1])


if __name__ == '__main__':
    unittest.main()
