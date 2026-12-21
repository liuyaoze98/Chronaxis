"""CAN-TOOLS-03/A1、B1：转换配置里的dbc_by_channel、outputs.can_frames.edits、fix_counter_checksum的检查，以及转换配置不收outputs.decoded_csv。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC，写在临时目录里；转换配置写成JSON文件，经chronaxis can convert（命令行）或convert_can_files运行。
真值依据: 方案第十三节第3小节的K1至K6与决定第1、2、15项：
    K1 写了dbc_by_channel却没写edits时报错，说明DBC只用于解码导出（chronaxis can decode）和改写；
    K2 改DBC信号而那个通道没配DBC时报错，指出缺哪个通道的DBC；K3 只用位段（写了channel）时不用DBC；
    K4 field省略channel的三种情形；K5 fix_counter_checksum没写edits时报错；
    K6 A阶段还不能执行改写时运行带改写的配置报错停下；C1接上后去掉这个拦截，这里改为核对照常写出，要求校正时仍报错（C3）。
    B1起（决定第23项）一份配置只写一种输出：转换配置写了decoded_csv时报错并提示改用chronaxis can decode（N3），
    can_frames与decoded_csv同写报错（N4）；解码导出本身的测试在test_can_decode。
    另有F7（value与raw都写或都没写）、改写里写when、空的value；A2起检查配置时就把值换成原始码，F1至F8的报错写在配置字段上。
    没写这些新项的转换不受影响由test_can_convert等原有测试核对。
"""

from copy import deepcopy
import io
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import tempfile
import unittest

import frame_edit_data as data

from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

PACK_VOLTAGE = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}  # 改写里常用的DBC信号field。
BITS = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}  # 0x7E8里的位段（85.5、40那两帧）。


class ConvertSignalConfigTests(unittest.TestCase):
    """转换配置里解码导出与改写用的项：放对地方、DBC与信号位置的检查，以及这一版的临时拦截。"""

    def setUp(self):
        """建临时目录并写入合成DBC与ASC。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, dbc: 'dict | None' = None, **frames) -> dict:
        """组一份转换配置。参数: dbc (dict | None): dbc_by_channel，None表示不写；frames: 追加到outputs.can_frames的项。
        返回: 配置dict。异常: 无。"""
        source = {'paths': 'a.asc'}
        if dbc is not None:
            source['dbc_by_channel'] = dbc
        return {'sources': [source], 'outputs': {'can_frames': dict(name='out', **frames)}}

    def run_config(self, config: dict) -> tuple:
        """把配置写成文件，经命令行运行一次。参数: config (dict): 转换配置。
        返回: (退出码, 错误输出, 结果目录)。异常: 无。"""
        self.serial += 1
        path = self.root / f'config_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        output = self.root / f'out_{self.serial}'
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'convert', str(path), '--output', str(output)])
        return code, err.getvalue(), output

    def rejected(self, config: dict) -> PlanValidationError:
        """经Python函数运行一份应当报错的配置，并核对结果目录里什么也没写。参数: config (dict): 转换配置。
        返回: 报出的PlanValidationError。异常: 不报错或写了文件时断言失败。"""
        self.serial += 1
        path = self.root / f'config_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        output = self.root / f'out_{self.serial}'
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files(path, output)
        self.assertFalse(output.exists() and any(output.iterdir()), 'nothing may be written')
        return caught.exception

    def accepted(self, config: dict) -> 'ConvertResult':
        """经Python函数运行一份应当照常写出的配置（C1起改写照常执行）。参数: config (dict): 转换配置。
        返回: ConvertResult。异常: 运行错误原样传出。"""
        self.serial += 1
        path = self.root / f'config_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        return convert_can_files(path, self.root / f'out_{self.serial}')

    def test_k1_dbc_without_decode_or_edits(self):
        """K1：写了dbc_by_channel却没写edits，报在dbc_by_channel，说明DBC只用于解码导出和改写；命令行退出码2。
        参数: 无。返回: None。异常: 断言失败。"""
        code, err, output = self.run_config(self.config({'1': 'accept.dbc'}))
        self.assertEqual(code, 2)
        self.assertIn('$.sources[0].dbc_by_channel', err)
        self.assertIn('a DBC is only used to export decoded values (chronaxis can decode) and to edit signals (outputs.can_frames.edits)', err)
        self.assertFalse(output.exists())

    def test_k2_signal_needs_the_channel_dbc(self):
        """K2：改DBC信号而那个通道没配DBC——写了channel: 2而只有通道1有DBC、或来源没写dbc_by_channel——报错并指出缺哪个通道的DBC。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.rejected(self.config({'1': 'accept.dbc'}, edits=[{'field': dict(PACK_VOLTAGE, channel=2), 'value': 400}]))
        self.assertEqual(issue.path, '$.outputs.can_frames.edits[0].field.channel')
        self.assertIn('channel 2 has no DBC', issue.message)
        issue = self.rejected(self.config(edits=[{'field': dict(PACK_VOLTAGE, channel=1), 'value': 400}]))
        self.assertEqual(issue.path, '$.outputs.can_frames.edits[0].field.signal')
        self.assertIn('of channel 1, but the source has no dbc_by_channel', issue.message)

    def test_k3_bits_without_dbc(self):
        """K3：只用位段（写了channel）、不写DBC时配置检查通过，照常写出（C1起改写执行；A阶段这里停在临时拦截上）；
        记录里的说明是这个位段，位置只写一遍。参数: 无。返回: None。异常: 断言失败。"""
        result = self.accepted(self.config(edits=[{'field': {'channel': 1, 'frame_id': '0x7E8', 'bits': BITS}, 'value': 40}]))
        self.assertEqual(result.details['edits'][0]['text'], 'edit 1: bits (bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40) '
                         'in frames 0x7E8 on channel 1, set to 40 = code 800 (0x0320)')

    def test_k4_channel_left_out(self):
        """K4：field省略channel——只有通道1配了DBC时指通道1；通道1、2都配了同一份DBC时指通道1和2（说明里列出两个）；
        写了channel: 2而通道2没配DBC时报错。参数: 无。返回: None。异常: 断言失败。"""
        edits = [{'field': PACK_VOLTAGE, 'value': 400}]
        result = self.accepted(self.config({'1': 'accept.dbc'}, edits=edits))
        self.assertIn('edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0)',
                      result.details['edits'][0]['text'])
        self.assertEqual(result.details['edits'][0]['frames']['hit'], 5)
        result = self.accepted(self.config({'1': 'accept.dbc', '2': 'accept.dbc'}, edits=edits))
        self.assertIn('edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channels 1 and 2, set to 400 V = code 4000 (0x0FA0)',
                      result.details['edits'][0]['text'])
        # 通道2那一帧也改了：命中6帧。
        self.assertEqual(result.details['edits'][0]['frames']['hit'], 6)
        issue = self.rejected(self.config({'1': 'accept.dbc'}, edits=[{'field': dict(PACK_VOLTAGE, channel=2), 'value': 400}]))
        self.assertEqual(issue.path, '$.outputs.can_frames.edits[0].field.channel')

    def test_k5_fix_counter_checksum_needs_edits(self):
        """K5：fix_counter_checksum没写edits时报错（写true、写false都报，决定第15项），说明开关只用于改写；protection同样；
        写了edits时开关要是true或false。参数: 无。返回: None。异常: 断言失败。"""
        for key, value in (('fix_counter_checksum', True), ('fix_counter_checksum', False), ('protection', [])):
            with self.subTest(key=key, value=value):
                issue = self.rejected(self.config(**{key: value}))
                self.assertEqual(issue.path, f'$.outputs.can_frames.{key}')
                self.assertIn('is only used when signals are edited (outputs.can_frames.edits)', issue.message)
        issue = self.rejected(self.config({'1': 'accept.dbc'}, edits=[{'field': PACK_VOLTAGE, 'value': 400}], fix_counter_checksum='yes'))
        self.assertEqual(issue.path, '$.outputs.can_frames.fix_counter_checksum')
        self.assertIn('must be true or false', issue.message)

    def test_k6_edits_run_and_one_output(self):
        """K6的临时拦截在C1去掉：带edits的配置照常写出，命令行退出码0；打开校正却没写protection时报错停下、什么也不写（C3）。
        N3：转换配置写了decoded_csv（只写它，或另写dbc_by_channel）报错并提示改用chronaxis can decode；N4：can_frames与decoded_csv同写报错。
        参数: 无。返回: None。异常: 断言失败。"""
        code, err, output = self.run_config(self.config({'1': 'accept.dbc'}, edits=[{'field': PACK_VOLTAGE, 'value': 400}]))
        self.assertEqual(code, 0, err)
        self.assertTrue((output / 'out.asc').exists())
        code, err, output = self.run_config(self.config({'1': 'accept.dbc'}, edits=[{'field': PACK_VOLTAGE, 'value': 400}], fix_counter_checksum=True))
        self.assertEqual(code, 2)
        self.assertIn('$.outputs.can_frames.protection [missing_field] fix_counter_checksum: true needs protection', err)
        self.assertFalse(output.exists() and any(output.iterdir()))
        decoded = {'sources': [{'paths': 'a.asc', 'dbc_by_channel': {'1': 'accept.dbc'}}], 'outputs': {'decoded_csv': {'name': 'dec'}}}
        code, err, output = self.run_config(decoded)
        self.assertEqual(code, 2)
        self.assertIn('$.outputs.decoded_csv [invalid_config] this config exports decoded values (outputs.decoded_csv); '
                      'run it with chronaxis can decode, not chronaxis can convert', err)
        self.assertFalse(output.exists())
        both = deepcopy(decoded)
        both['outputs']['can_frames'] = {'name': 'out'}
        issue = self.rejected(both)
        self.assertEqual(issue.path, '$.outputs')
        self.assertIn('a config writes one kind of output', issue.message)

    def test_edit_item_errors(self):
        """一条改写的写法：F7 value与raw都写或都没写；value写了却是空的；edits是空列表；改写里写when（转换配置没有规则）；
        ranges写法不对。合法的ranges照常接受（说明里写段数；只改段内的帧见test_convert_edits）。参数: 无。返回: None。异常: 断言失败。"""
        dbc = {'1': 'accept.dbc'}
        cases = (([{'field': PACK_VOLTAGE, 'value': 400, 'raw': 4000}], '$.outputs.can_frames.edits[0].raw', 'not both'),
                 ([{'field': PACK_VOLTAGE}], '$.outputs.can_frames.edits[0]', 'write value'),
                 ([{'field': PACK_VOLTAGE, 'value': None}], '$.outputs.can_frames.edits[0].value', 'value is empty'),
                 ([], '$.outputs.can_frames.edits', 'at least one edit'),
                 ([{'field': PACK_VOLTAGE, 'value': 400, 'when': {'rule': 'hot'}}], '$.outputs.can_frames.edits[0].when', 'no rules'),
                 ([{'field': PACK_VOLTAGE, 'value': 400, 'ranges': []}], '$.outputs.can_frames.edits[0].ranges', 'list of time ranges'),
                 ([{'field': PACK_VOLTAGE, 'value': 400, 'value_table': 1}], '$.outputs.can_frames.edits[0].value_table', 'unknown fields'))
        for edits, path, text in cases:
            with self.subTest(path=path):
                issue = self.rejected(self.config(dbc, edits=edits))
                self.assertEqual(issue.path, path)
                self.assertIn(text, issue.message)
        result = self.accepted(self.config(dbc, edits=[{'field': PACK_VOLTAGE, 'raw': 4000, 'ranges': [{'start': 'a.asc@1', 'end': 'a.asc@2'}]}]))
        self.assertTrue(result.details['edits'][0]['text'].endswith('set to code 4000 (0x0FA0) = 400.0 V, bytes 0-1, little_endian, unsigned, 1 time range'))
        self.assertEqual(result.details['edits'][0]['frames']['hit'], 1)

    def test_value_errors_in_config(self):
        """A2起检查配置时就把值换成原始码：F1、F2、F4、F5、F6、F8的报错位置写成配置字段，命令行退出码2，什么也不写。
        参数: 无。返回: None。异常: 断言失败。"""
        dbc = {'1': 'accept.dbc'}
        cases = (({'field': PACK_VOLTAGE, 'value': 400.05}, '.value', 'the nearest are 400.0 (code 4000) and 400.1 (code 4001)'),
                 ({'field': PACK_VOLTAGE, 'value': 7000}, '.value', 'outside the DBC range of PackVoltage, 0 to 6553.5'),
                 ({'field': PACK_VOLTAGE, 'raw': 65536}, '.raw', 'does not fit in the 16 bits'),
                 ({'field': {'frame_id': '0x1E5', 'signal': 'Mode'}, 'value': 'Sleeping'}, '.value', 'not in the value table of Mode'),
                 ({'field': {'frame_id': '0x3E8', 'signal': 'Page'}, 'value': 1}, '.field.signal', 'Page is the multiplexer of MuxMsg'),
                 ({'field': {'frame_id': '0x1E5', 'signal': 'Volt'}, 'value': 1}, '.field.signal', 'has no signal Volt'),
                 ({'field': {'frame_id': '0x7E9', 'signal': 'Volt'}, 'value': 1}, '.field.frame_id', 'has no message 0x7E9'))
        for edit, path, text in cases:
            with self.subTest(edit=edit):
                issue = self.rejected(self.config(dbc, edits=[edit]))
                self.assertEqual(issue.path, '$.outputs.can_frames.edits[0]' + path)
                self.assertIn(text, issue.message)
        code, err, output = self.run_config(self.config(dbc, edits=[{'field': PACK_VOLTAGE, 'value': 400.05}]))
        self.assertEqual(code, 2)
        self.assertIn('$.outputs.can_frames.edits[0].value', err)
        self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
