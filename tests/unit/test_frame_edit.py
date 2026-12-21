"""CAN-TOOLS-03/A2：位版式与原始码换算（results.frame_edit.encode_edit与FrameEdit.apply）的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC（与主会话验收数据accept.dbc相同），写在临时目录里，经planning.frame_signals查出各信号的位版式。
真值依据: 方案第十三节第3小节的手算表。E1至E16的原始码与“预期帧”（在原帧上只改该信号所占的位之后的整帧）由主会话先手算、
    再用cantools核对；这里逐字节断言，不从程序结果反推。F1至F8是应当报错的写法。另把改后的帧用cantools整条报文解回来，
    核对目标信号等于写入值、其余信号不变（方案六.3“测试里把改后的帧解回来核对”）。
覆盖: Intel与Motorola跨字节、有符号负数、系数偏移、取值表文字、多路复用（分支外的帧不改）、单精度浮点与实际写入的值、
    位段与only_if、短帧不改不补长、原值已等于目标值、CAN FD 64字节帧、raw的几种写法、各种报错的位置与说明。
"""

from pathlib import Path
import tempfile
import unittest

import frame_edit_data as data

from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.frame_signals import DbcChannels, load_dbc_channels, resolve_signal_field
from chronaxis.results.frame_edit import (CHANGED, NOT_ONLY_IF, OTHER_BRANCH, TOO_SHORT, UNCHANGED, encode_edit)

WHERE = '$.outputs.can_frames.edits[0]'  # 测试里一条改写的配置位置。
BMS = bytes.fromhex('AC0F83FFA0415091')  # a.asc第0秒的BMS_Status：电压401.2、电流-12.5、模式0、温度25、计数0。
VCU = bytes.fromhex('0DC59F3800000056')  # a.asc第0.25秒的VCU1：车速35.25、扭矩-100。
BITS = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}  # 0x7E8的位段（E13）。


class FrameEditTests(unittest.TestCase):
    """写入值换成原始码、编成掩码与字节、对一帧套用。"""

    @classmethod
    def setUpClass(cls):
        """写入合成DBC并加载一次。参数: 无。返回: None。异常: OSError、PlanValidationError。"""
        cls._directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        data.write_files(cls.root)
        cls.dbcs = load_dbc_channels({'1': 'accept.dbc'}, cls.root, '$.sources[0].dbc_by_channel')
        cls.database = cls.dbcs.files[0].database

    @classmethod
    def tearDownClass(cls):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        cls._directory.cleanup()

    def layout(self, frame_id: int, name: str) -> 'SignalLayout':
        """查一个DBC信号的位版式。参数: frame_id (int): 报文ID；name (str): 信号名。返回: SignalLayout。异常: PlanValidationError。"""
        return resolve_signal_field({'frame_id': frame_id, 'signal': name}, self.dbcs, WHERE + '.field').targets[0].layout

    def bits(self, bits: dict) -> 'SignalLayout':
        """查一个位段（通道1、0x7E8）的位版式。参数: bits (dict): bits的写法。返回: SignalLayout。异常: PlanValidationError。"""
        return resolve_signal_field({'channel': 1, 'frame_id': 0x7E8, 'bits': bits}, DbcChannels((), '$'), WHERE + '.field').targets[0].layout

    def decoded(self, frame_id: int, payload: bytes) -> dict:
        """用cantools整条报文解码（参考，不是被测代码）。参数: frame_id (int): 报文ID；payload (bytes): 数据字节。
        返回: {信号名: 值}（不换取值表文字，短帧里取得到的照取）。异常: cantools解码错误。"""
        return self.database.get_message_by_frame_id(frame_id).decode(payload, decode_choices=False, allow_truncated=True)

    def check(self, frame_id: int, name: str, frame: bytes, expected: str, *, value=None, raw=None, code=None) -> 'FrameEdit':
        """套用一条改写并逐字节核对预期帧，再解回来核对：目标信号等于实际写入的值，其余信号不变。

        参数: frame_id (int): 报文ID；name (str): 信号名；frame (bytes): 原帧；expected (str): 预期帧的十六进制；
            value、raw: 写入值（二选一）；code: 预期的原始码，None表示不核对码。
        返回: FrameEdit。异常: 断言失败。
        """
        edit = encode_edit(self.layout(frame_id, name), value=value, raw=raw, where=WHERE)
        if code is not None:
            self.assertEqual(edit.code, code)
        result, outcome = edit.apply(frame)
        self.assertEqual(result.hex().upper(), expected)
        self.assertEqual(outcome, CHANGED if result != frame else UNCHANGED)
        before, after = self.decoded(frame_id, frame), self.decoded(frame_id, result)
        self.assertEqual(after[name], edit.written)
        self.assertEqual({key: item for key, item in after.items() if key != name},
                         {key: item for key, item in before.items() if key != name})
        return edit

    def test_e1_to_e6_bms_status(self):
        """E1至E6（BMS_Status，Intel）：电压400→码4000、电流100→1000、电流-0.1→-1（补码0xFFFF）、模式Charging→1
        （第4字节高4位A不变）、温度-40→0与215→255。参数: 无。返回: None。异常: 断言失败。"""
        self.check(0x1E5, 'PackVoltage', BMS, 'A00F83FFA0415091', value=400, code=4000)
        self.check(0x1E5, 'PackCurrent', BMS, 'AC0FE803A0415091', value=100, code=1000)
        self.check(0x1E5, 'PackCurrent', BMS, 'AC0FFFFFA0415091', value=-0.1, code=-1)
        edit = self.check(0x1E5, 'Mode', BMS, 'AC0F83FFA1415091', value='Charging', code=1)
        self.assertEqual(edit.text(), 'set to Charging = code 1 (0x1), byte 4 bits 0-3, unsigned')
        self.check(0x1E5, 'Temp', BMS, 'AC0F83FFA0005091', value=-40, code=0)
        self.check(0x1E5, 'Temp', BMS, 'AC0F83FFA0FF5091', value=215, code=255)

    def test_e7_to_e10_vcu1_motorola(self):
        """E7至E10（VCU1，Motorola）：车速100→码10000（第0、1字节27 10）；扭矩50→100、-1024→-2048、1023.5→2047
        （第2字节高4位9不变）。参数: 无。返回: None。异常: 断言失败。"""
        edit = self.check(0x2AE, 'VehSpd', VCU, '27109F3800000056', value=100, code=10000)
        self.assertEqual(edit.text(), 'set to 100 km/h = code 10000 (0x2710), bytes 0-1, big_endian, unsigned')
        self.check(0x2AE, 'Torque', VCU, '0DC5906400000056', value=50, code=100)
        self.check(0x2AE, 'Torque', VCU, '0DC5980000000056', value=-1024, code=-2048)
        self.check(0x2AE, 'Torque', VCU, '0DC597FF00000056', value=1023.5, code=2047)

    def test_e11_multiplexed(self):
        """E11：ValueA写4661→码0x1235，Page=0的帧得00 35 12 …；同一条改写遇到Page=1的帧（ValueB的分支）与
        DBC里没有的Page=2都不改。参数: 无。返回: None。异常: 断言失败。"""
        edit = self.check(0x3E8, 'ValueA', bytes.fromhex('0034120000000000'), '0035120000000000', value=4661, code=4661)
        for frame in (bytes.fromhex('0164000000000000'), bytes.fromhex('0200000000000000')):
            with self.subTest(frame=frame.hex()):
                self.assertEqual(edit.apply(frame), (frame, OTHER_BRANCH))
        # 选择信号都取不到的空帧不知道分支：按帧太短不改。
        self.assertEqual(edit.apply(b''), (b'', TOO_SHORT))

    def test_e12_float(self):
        """E12：F32写0.1→单精度0x3DCCCCCD，第0至3字节CD CC CC 3D；实际写入的值是0.100000001490116…，说明里给出。
        参数: 无。返回: None。异常: 断言失败。"""
        edit = self.check(0x3E9, 'F32', bytes.fromhex('0000C03F00000000'), 'CDCCCC3D00000000', value=0.1)
        self.assertEqual(edit.written, 0.10000000149011612)
        self.assertIn('(written as 0.10000000149011612)', edit.text())

    def test_e13_bits(self):
        """E13：位段（第4、5字节高字节在前，系数0.1、偏移-40）写40→码800（0x0320），得00 00 00 00 03 20 00 00。
        位段写了only_if时只改满足的帧。参数: 无。返回: None。异常: 断言失败。"""
        edit = encode_edit(self.bits(BITS), value=40, where=WHERE)
        self.assertEqual(edit.code, 800)
        frame = bytes.fromhex('0000000004E70000')
        self.assertEqual(edit.apply(frame), (bytes.fromhex('0000000003200000'), CHANGED))
        guarded = encode_edit(self.bits(dict(BITS, only_if={'1': 0x62})), value=40, where=WHERE)
        self.assertEqual(guarded.apply(frame), (frame, NOT_ONLY_IF))
        self.assertEqual(guarded.apply(bytes.fromhex('0062000004E70000')), (bytes.fromhex('0062000003200000'), CHANGED))

    def test_e14_e15_raw(self):
        """E14：PackVoltage写raw 0xFFFF→第0、1字节FF FF；E15：PackCurrent写raw -125，原值已经是-125，帧不变、结果为“没有变化”。
        raw也可以写十六进制、二进制、十进制文字。参数: 无。返回: None。异常: 断言失败。"""
        self.check(0x1E5, 'PackVoltage', BMS, 'FFFF83FFA0415091', raw=0xFFFF, code=65535)
        edit = encode_edit(self.layout(0x1E5, 'PackCurrent'), raw=-125, where=WHERE)
        result, outcome = edit.apply(BMS)
        self.assertEqual((result, outcome), (BMS, UNCHANGED))
        self.assertIs(result, BMS)
        for text, code in (('0x0FA0', 4000), ('0b1010', 10), ('4000', 4000)):
            with self.subTest(text=text):
                self.assertEqual(encode_edit(self.layout(0x1E5, 'PackVoltage'), raw=text, where=WHERE).code, code)
        self.assertEqual(encode_edit(self.layout(0x1E5, 'PackCurrent'), raw='-125', where=WHERE).code, -125)

    def test_e16_short_frame(self):
        """E16：4字节短帧AC 0F 83 FF——PackVoltage写400得A0 0F 83 FF；Mode写Charging时第4字节不在帧里，不改、不补长，结果为“帧太短”。
        参数: 无。返回: None。异常: 断言失败。"""
        short = bytes.fromhex('AC0F83FF')
        self.assertEqual(encode_edit(self.layout(0x1E5, 'PackVoltage'), value=400).apply(short), (bytes.fromhex('A00F83FF'), CHANGED))
        self.assertEqual(encode_edit(self.layout(0x1E5, 'Mode'), value='Charging').apply(short), (short, TOO_SHORT))

    def test_long_frames(self):
        """按帧长各编一份：CAN FD 64字节帧里也只改目标信号所占的字节（Intel的第0、1字节，Motorola的第0、1字节），
        其余62个字节不变；多于64个字节报错。参数: 无。返回: None。异常: 断言失败。"""
        frame = bytes(range(64))
        for frame_id, name, value in ((0x1E5, 'PackVoltage', 400), (0x2AE, 'VehSpd', 100)):
            with self.subTest(name=name):
                edit = encode_edit(self.layout(frame_id, name), value=value)
                self.assertEqual(edit.needed_bytes, 2)
                self.assertIsNone(edit.patches[1])
                result, outcome = edit.apply(frame)
                self.assertEqual(outcome, CHANGED)
                self.assertEqual(result[2:], frame[2:])
                self.assertEqual(result[:2], bytes.fromhex('A00F' if name == 'PackVoltage' else '2710'))
        with self.assertRaises(ValueError):
            encode_edit(self.layout(0x1E5, 'PackVoltage'), value=400).apply(bytes(65))

    def error(self, layout: 'SignalLayout', **written) -> PlanValidationError:
        """编一条应当报错的改写。参数: layout (SignalLayout): 位版式；written: value、raw与message。
        返回: 报出的PlanValidationError。异常: 不报错时断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            encode_edit(layout, where=WHERE, **written)
        return caught.exception

    def test_f1_to_f3_physical_values(self):
        """F1：PackVoltage写400.05不是能表示的值，给出最近的400.0（码4000）、400.1（码4001）；F2：写7000超出DBC范围0至6553.5，
        提示确要写越界的码用raw；F3：Temp写216超出-40至215。报错都在value下面。参数: 无。返回: None。异常: 断言失败。"""
        issue = self.error(self.layout(0x1E5, 'PackVoltage'), value=400.05)
        self.assertEqual(issue.path, WHERE + '.value')
        self.assertEqual(issue.message, '400.05 is not a value PackVoltage can hold; the nearest are 400.0 (code 4000) and 400.1 (code 4001)')
        issue = self.error(self.layout(0x1E5, 'PackVoltage'), value=7000)
        self.assertEqual(issue.message, '7000 is outside the DBC range of PackVoltage, 0 to 6553.5')
        self.assertIn('use raw', issue.hint)
        issue = self.error(self.layout(0x1E5, 'Temp'), value=216)
        self.assertEqual(issue.message, '216 is outside the DBC range of Temp, -40 to 215')

    def test_f4_raw_bits(self):
        """F4：PackVoltage写raw 65536，16位放不下；写raw -1，无符号信号不能写负的码。报错在raw下面并写出码的范围。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.error(self.layout(0x1E5, 'PackVoltage'), raw=65536)
        self.assertEqual((issue.path, issue.message), (WHERE + '.raw', 'code 65536 does not fit in the 16 bits of PackVoltage (unsigned, codes 0 to 65535)'))
        issue = self.error(self.layout(0x1E5, 'PackVoltage'), raw=-1)
        self.assertEqual(issue.message, 'PackVoltage is unsigned, so its code cannot be negative (codes 0 to 65535)')
        issue = self.error(self.layout(0x2AE, 'Torque'), raw=2048)
        self.assertIn('(signed, codes -2048 to 2047)', issue.message)
        for raw in (1.5, '0x', True, 'FF'):
            with self.subTest(raw=raw):
                self.assertIn('raw must be a whole number', self.error(self.layout(0x1E5, 'PackVoltage'), raw=raw).message)

    def test_f5_value_table(self):
        """F5：Mode写Sleeping不在取值表里，列出Idle、Charging、Discharging、Invalid；没有取值表的信号写文字也报错。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.error(self.layout(0x1E5, 'Mode'), value='Sleeping')
        self.assertEqual((issue.path, issue.message), (WHERE + '.value', 'Sleeping is not in the value table of Mode'))
        self.assertEqual(issue.hint, 'the value table has Idle, Charging, Discharging, Invalid')
        self.assertIn('has no value table', self.error(self.layout(0x1E5, 'PackVoltage'), value='High').message)

    def test_f6_f7_multiplexer_and_value_or_raw(self):
        """F6：改Page（多路选择信号）报错，报在field.signal；F7：value与raw都写或都没写报错；value不是数也不是文字报错。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.error(self.layout(0x3E8, 'Page'), value=1, message='MuxMsg')
        self.assertEqual(issue.path, WHERE + '.field.signal')
        self.assertIn('Page is the multiplexer of MuxMsg', issue.message)
        self.assertEqual(self.error(self.layout(0x1E5, 'Mode'), value=1, raw=1).path, WHERE + '.raw')
        self.assertEqual(self.error(self.layout(0x1E5, 'Mode')).path, WHERE)
        for value in (True, [1]):
            with self.subTest(value=value):
                self.assertIn('value must be a number', self.error(self.layout(0x1E5, 'PackVoltage'), value=value).message)

    def test_float64(self):
        """双精度浮点信号（SIG_VALTYPE_ 2）按8字节写入：0.1写进去就是0.1本身。参数: 无。返回: None。异常: 断言失败。"""
        text = data.DBC_TEXT.replace(' SG_ F32 : 0|32@1- (1,0) [0|0] "" Vector__XXX', ' SG_ F64 : 0|64@1- (1,0) [0|0] "" Vector__XXX')
        text = text.replace('SIG_VALTYPE_ 1001 F32 : 1;', 'SIG_VALTYPE_ 1001 F64 : 2;')
        (self.root / 'f64.dbc').write_text(text, encoding='ascii')
        dbcs = load_dbc_channels({'1': 'f64.dbc'}, self.root, '$')
        layout = resolve_signal_field({'frame_id': 0x3E9, 'signal': 'F64'}, dbcs, '$').targets[0].layout
        edit = encode_edit(layout, value=0.1)
        result, _ = edit.apply(bytes(8))
        import struct
        self.assertEqual(result, struct.pack('<d', 0.1))
        self.assertEqual(edit.written, 0.1)


if __name__ == '__main__':
    unittest.main()
