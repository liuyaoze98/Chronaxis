"""CAN-TOOLS-03/B1：`chronaxis can decode`命令、解码导出配置与decode_can_files入口的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（与主会话验收数据accept.dbc、a.asc相同），写在临时目录里；配置写成JSON文件。
真值依据: 方案第十三节第5小节的N1至N11与决定第23项（一份配置只写一种输出）：
    N2 配置没有decoded_csv却用can decode运行报错，只有can_frames时提示改用can convert；N3、N4见test_convert_signal_config；
    N4 can_frames与decoded_csv同写报错；N5 报文、信号查不到时报错并列出可选的名字；N6 values写错时列出三种写法；
    N7 位段信号没写name、两个位段信号同名、只写位段而没配DBC也没写channel，都报错；N9 结果目录里已有同名文件时报错、不覆盖；
    N10 命令行写转换命令的选项时报错，说明can decode只收配置文件、--output、--process-count、--json。
    N1、N8、N11与表的内容在B2的测试里核对（要读帧写表）。
"""

import io
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import tempfile
import unittest

import frame_edit_data as data

from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

BITS = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}  # 0x7E8里的位段（85.5、40那两帧）。


class DecodeConfigTests(unittest.TestCase):
    """解码导出的配置检查与命令行。"""

    def setUp(self):
        """建临时目录并写入合成DBC与ASC。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, decoded: 'dict | None' = None, *, dbc: 'dict | None' = None, **extra) -> dict:
        """组一份解码导出配置（来源a.asc，默认通道1配accept.dbc）。

        参数: decoded (dict | None): outputs.decoded_csv，None时为{'name': 'all'}；dbc (dict | None): dbc_by_channel，
            None时为{'1': 'accept.dbc'}，写空dict表示不写；extra: 追加到配置顶层的项。
        返回: 配置dict。异常: 无。
        """
        source = {'paths': 'a.asc'}
        dbc = {'1': 'accept.dbc'} if dbc is None else dbc
        if dbc:
            source['dbc_by_channel'] = dbc
        return dict({'sources': [source], 'outputs': {'decoded_csv': {'name': 'all'} if decoded is None else decoded}}, **extra)

    def path(self, config: dict) -> Path:
        """把配置写成文件。参数: config (dict): 配置。返回: 文件路径。异常: OSError。"""
        self.serial += 1
        path = self.root / f'decode_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        return path

    def cli(self, *arguments: str) -> tuple:
        """运行一次chronaxis can decode。参数: arguments: decode之后的参数。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'decode', *map(str, arguments)])
        return code, out.getvalue(), err.getvalue()

    def rejected(self, config: dict) -> PlanValidationError:
        """经Python函数运行一份应当报错的配置，并核对结果目录里什么也没写。参数: config (dict): 配置。
        返回: 报出的PlanValidationError。异常: 不报错或写了文件时断言失败。"""
        output = self.root / f'out_{self.serial + 1}'
        with self.assertRaises(PlanValidationError) as caught:
            decode_can_files(self.path(config), output)
        self.assertFalse(output.exists() and any(output.iterdir()), 'nothing may be written')
        return caught.exception

    def test_n2_needs_decoded_csv(self):
        """N2：配置没有decoded_csv——只有can_frames时报错并提示改用chronaxis can convert；outputs是空对象时报缺decoded_csv。
        参数: 无。返回: None。异常: 断言失败。"""
        code, _, err = self.cli(self.path({'sources': [{'paths': 'a.asc'}], 'outputs': {'can_frames': {'name': 'x'}}}), '--output', self.root / 'n2')
        self.assertEqual(code, 2)
        self.assertIn('$.outputs.can_frames', err)
        self.assertIn('run it with chronaxis can convert', err)
        # N2b：outputs是空对象，或根本没写outputs：说明can decode要outputs.decoded_csv。
        for config in ({'sources': [{'paths': 'a.asc'}], 'outputs': {}}, {'sources': [{'paths': 'a.asc'}]}):
            issue = self.rejected(config)
            self.assertEqual(issue.path, '$.outputs.decoded_csv')
            self.assertIn('chronaxis can decode needs outputs.decoded_csv', issue.message)

    def test_n4_one_kind_of_output(self):
        """N4：can_frames与decoded_csv同写，can decode也报错，说明一份配置只写一种输出。参数: 无。返回: None。异常: 断言失败。"""
        config = self.config()
        config['outputs']['can_frames'] = {'name': 'x'}
        issue = self.rejected(config)
        self.assertEqual(issue.path, '$.outputs')
        self.assertIn('a config writes one kind of output', issue.message)

    def test_n5_names_not_in_dbc(self):
        """N5：messages写0x999时报错并列出DBC里的报文；signals写BMS_Status里没有的信号Nope时报错并列出它的信号。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.rejected(self.config({'name': 'all', 'messages': ['0x999']}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.messages[0]')
        self.assertIn('0x999 is not in the DBC of any channel (channel 1: accept.dbc)', issue.message)
        self.assertEqual(issue.hint, 'the messages in accept.dbc are 0x1E5 BMS_Status, 0x2AE VCU1, 0x3E8 MuxMsg, 0x3E9 FloatMsg')
        issue = self.rejected(self.config({'name': 'all', 'signals': [{'frame_id': '0x1E5', 'signal': 'Nope'}]}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.signals[0].signal')
        self.assertIn('has no signal Nope', issue.message)
        self.assertIn('PackVoltage, PackCurrent, Mode', issue.hint)

    def test_n6_values(self):
        """N6：values写text时报错，列出physical、choices、raw；datetime不是true或false也报错。参数: 无。返回: None。异常: 断言失败。"""
        issue = self.rejected(self.config({'name': 'all', 'values': 'text'}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.values')
        self.assertIn("('physical', 'choices', 'raw')", issue.message)
        self.assertEqual(self.rejected(self.config({'name': 'all', 'datetime': 'yes'})).path, '$.outputs.decoded_csv.datetime')

    def test_n7_bits_signals(self):
        """N7：位段信号没写name；两个位段信号同名；只写位段、没配DBC、位段又没写channel——都报错。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.rejected(self.config({'name': 'all', 'signals': [{'frame_id': '0x7E8', 'bits': BITS}]}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.signals[0].name')
        self.assertIn('a bits signal needs a name, which is used as its column header', issue.message)
        twice = [{'name': 'coolant_temp', 'frame_id': '0x7E8', 'bits': BITS}, {'name': 'coolant_temp', 'frame_id': '0x7E8', 'bits': dict(BITS, byte=2)}]
        issue = self.rejected(self.config({'name': 'all', 'signals': twice}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.signals[1].name')
        self.assertIn('already used by $.outputs.decoded_csv.signals[0]', issue.message)
        issue = self.rejected(self.config({'name': 'all', 'signals': [{'name': 'coolant_temp', 'frame_id': '0x7E8', 'bits': BITS}]}, dbc={}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.signals[0].channel')
        # 位段信号不收分析用的项。
        issue = self.rejected(self.config({'name': 'all', 'signals': [{'name': 't', 'frame_id': '0x7E8', 'bits': BITS, 'valid_for': '1s'}]}))
        self.assertEqual(issue.path, '$.outputs.decoded_csv.signals[0].valid_for')

    def test_other_config_errors(self):
        """其余写法：没有DBC也没写位段信号时无从解码；messages要DBC；ranges超过一段或写了段名；
        decoded_csv里不认识的项；filter写法不对时报在decoded_csv.filter下面。参数: 无。返回: None。异常: 断言失败。"""
        cases = ((self.config(dbc={}), '$.sources[0].dbc_by_channel', 'nothing to decode'),
                 (self.config({'messages': ['0x1E5']}, dbc={}), '$.outputs.decoded_csv.messages', 'no dbc_by_channel'),
                 (self.config(ranges=[{'start': '0', 'end': '1'}, {'start': '1', 'end': '2'}]), '$.ranges', 'at most one range'),
                 (self.config(ranges=[{'name': 'a', 'start': 'a.asc@0', 'end': 'a.asc@1'}]), '$.ranges[0].name', 'no name'),
                 (self.config({'name': 'all', 'layout': 'long'}), '$.outputs.decoded_csv.layout', 'unknown fields'),
                 (self.config({'name': 'all', 'filter': {'ids': ['0xZZ']}}), '$.outputs.decoded_csv.filter.ids[0]', ''))
        for config, path, text in cases:
            with self.subTest(path=path):
                issue = self.rejected(config)
                self.assertEqual(issue.path, path)
                self.assertIn(text, issue.message)

    def test_n9_existing_files(self):
        """N9：结果目录里已有all.csv（或all_signals.csv、分文件时的名字）时报错、不覆盖，原文件内容不变。参数: 无。返回: None。异常: 断言失败。"""
        for existing in ('all.csv', 'all_signals.csv', 'ALL_p1.csv'):
            with self.subTest(existing=existing):
                output = self.root / f'n9_{existing}'
                output.mkdir()
                (output / existing).write_text('mine', encoding='utf-8')
                code, _, err = self.cli(self.path(self.config()), '--output', output)
                self.assertEqual(code, 2)
                self.assertIn('already has files with these names: ' + existing, err)
                self.assertEqual([item.name for item in output.iterdir()], [existing])
                self.assertEqual((output / existing).read_text(encoding='utf-8'), 'mine')

    def test_n10_command_line_options(self):
        """N10：命令行写--range、--format、--name、--merge等转换命令的选项，或给了两个文件时报错，说明can decode只收配置文件、
        --output、--process-count、--json。参数: 无。返回: None。异常: 断言失败。"""
        path = self.path(self.config())
        for extra in (('--range', '1~2'), ('--format', 'csv'), ('--name', 'x'), ('--merge',), ('--id', '0x1E5'), ('--channel-map', 'a.asc=2')):
            with self.subTest(extra=extra):
                code, _, err = self.cli(path, '--output', self.root / 'n10', *extra)
                self.assertEqual(code, 2)
                self.assertIn('chronaxis can decode takes only a decode config file, --output, --process-count and --json', err)
                self.assertIn(extra[0] + ' cannot be given here', err)
        # 给了两个文件（命令行的输入写在选项前面）。
        for extra in ((path,),):
            with self.subTest(extra=extra):
                code, _, err = self.cli(path, *extra, '--output', self.root / 'n10')
                self.assertEqual(code, 2)
                self.assertIn('chronaxis can decode takes only a decode config file, --output, --process-count and --json', err)
        self.assertFalse((self.root / 'n10').exists())

    def test_python_arguments(self):
        """decode_can_files的Python参数与配置一一对应：用配置文件时不能再给别的参数；直接给参数时报错位置写参数名。
        参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            decode_can_files(self.path(self.config()), self.root / 'p', values='raw')
        self.assertEqual(caught.exception.path, 'values')
        with self.assertRaises(PlanValidationError) as caught:
            decode_can_files(str(self.root / 'a.asc'), self.root / 'p', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, values='text')
        self.assertEqual(caught.exception.path, 'values')
        with self.assertRaises(PlanValidationError) as caught:
            decode_can_files(str(self.root / 'a.asc'), self.root / 'p', dbc_by_channel={'1': str(self.root / 'accept.dbc')},
                             messages=['0x999'])
        self.assertEqual(caught.exception.path, 'messages[0]')


if __name__ == '__main__':
    unittest.main()
