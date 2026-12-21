"""CAN-TOOLS-03/A1：配置文件里给DBC、用field指定信号（planning.frame_signals）的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC（accept.dbc与只有BMS_Status的bms_only.dbc），写在临时目录里。
真值依据: 位版式取自DBC文本本身（例如PackVoltage写“0|16@1+ (0.1,0) [0|6553.5]”）；通道的规则取自方案第四节与决定第1、2项：
    只有一个通道配了DBC时可省channel；几个通道配了DBC又没写channel时指所有配了DBC、DBC里有这个报文的通道；
    写了channel而该通道没配DBC（且不是位段）时报错；只用位段时不用DBC，位段要写channel。
覆盖: dbc_by_channel的写法与加载（同一文件只加载一次）、通道省略的三种情形、位段、报文或信号不在DBC里时列出可选名字、
    多路复用的分支、取值表（含GBK中文文字还原）、浮点信号、Motorola的位置说明、帧类型的对应。
"""

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import frame_edit_data as data

from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.frame_signals import (DbcChannels, FrameTarget, _fd_rule, load_dbc_channels,
                                              resolve_signal_field)

WHERE = '$.outputs.can_frames.edits[0].field'  # 测试里field的配置位置。
DBC_WHERE = '$.sources[0].dbc_by_channel'  # 测试里dbc_by_channel的配置位置。


class FrameSignalTests(unittest.TestCase):
    """共用的DBC加载与信号定位。"""

    def setUp(self):
        """建临时目录并写入合成DBC。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        self.dbc, self.other, _ = data.write_files(self.root)

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def channels(self, mapping: dict) -> DbcChannels:
        """按dbc_by_channel的写法加载DBC。参数: mapping (dict): 通道文字→文件名（相对临时目录）。
        返回: DbcChannels。异常: PlanValidationError。"""
        return load_dbc_channels(mapping, self.root, DBC_WHERE)

    def error(self, field: dict, dbcs: DbcChannels) -> PlanValidationError:
        """解析一条应当报错的field。参数: field (dict): field原值；dbcs (DbcChannels): 各通道的DBC。
        返回: 报出的PlanValidationError。异常: 不报错时断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            resolve_signal_field(field, dbcs, WHERE)
        return caught.exception

    def test_one_dbc_channel_can_be_left_out(self):
        """只有通道1配了DBC、field没写channel：指通道1；位版式与DBC文本一致。参数: 无。返回: None。异常: 断言失败。"""
        found = resolve_signal_field({'frame_id': '0x1E5', 'signal': 'PackVoltage'}, self.channels({'1': 'accept.dbc'}), WHERE)
        self.assertEqual(len(found.targets), 1)
        target = found.targets[0]
        self.assertEqual((target.channel, target.frame_id, target.message, target.dbc), (1, 0x1E5, 'BMS_Status', self.dbc))
        layout = target.layout
        self.assertEqual((layout.name, layout.start_bit, layout.length, layout.byte_order, layout.signed),
                         ('PackVoltage', 0, 16, 'little_endian', False))
        self.assertEqual((layout.factor, layout.offset, layout.minimum, layout.maximum, layout.unit), (0.1, 0, 0, 6553.5, 'V'))
        self.assertEqual((layout.choices, layout.is_float, layout.is_multiplexer, layout.branch, layout.only_if), ((), False, False, (), ()))
        self.assertEqual(layout.place_text(), 'bytes 0-1, little_endian, unsigned')
        self.assertEqual(found.text(), 'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1')

    def test_several_channels_without_channel(self):
        """通道1、2都配了同一份DBC、没写channel：指通道1和2，同一份文件只加载一次；
        通道2配的DBC里没有VCU1时，VCU1的信号只指通道1。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.planning import dbc_defaults
        with mock.patch.object(dbc_defaults, 'load_dbc_entry', wraps=dbc_defaults.load_dbc_entry) as loader:
            both = self.channels({'1': 'accept.dbc', '2': 'accept.dbc'})
        self.assertEqual(loader.call_count, 1)
        self.assertIs(both.files[0].database, both.files[1].database)
        found = resolve_signal_field({'frame_id': 0x1E5, 'signal': 'PackVoltage'}, both, WHERE)
        self.assertEqual([item.channel for item in found.targets], [1, 2])
        self.assertEqual(found.targets[0].layout, found.targets[1].layout)
        self.assertEqual(found.text(), 'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channels 1 and 2')
        mixed = self.channels({'1': 'accept.dbc', '2': 'bms_only.dbc'})
        found = resolve_signal_field({'frame_id': 0x2AE, 'signal': 'VehSpd'}, mixed, WHERE)
        self.assertEqual([item.channel for item in found.targets], [1])
        found = resolve_signal_field({'frame_id': 0x1E5, 'signal': 'Mode'}, mixed, WHERE)
        self.assertEqual([(item.channel, item.dbc.name) for item in found.targets], [(1, 'accept.dbc'), (2, 'bms_only.dbc')])
        # 写了channel时只看这个通道。
        found = resolve_signal_field({'channel': 2, 'frame_id': 0x1E5, 'signal': 'Mode'}, both, WHERE)
        self.assertEqual([item.channel for item in found.targets], [2])

    def test_channel_without_dbc(self):
        """写了channel: 2而只有通道1配了DBC：报在field.channel，说出有DBC的通道与补法；一个通道都没配DBC时报在field.signal。
        参数: 无。返回: None。异常: 断言失败。"""
        issue = self.error({'channel': 2, 'frame_id': 0x1E5, 'signal': 'PackVoltage'}, self.channels({'1': 'accept.dbc'}))
        self.assertEqual(issue.path, WHERE + '.channel')
        self.assertIn('channel 2 has no DBC in $.sources[0].dbc_by_channel (channels with a DBC: 1)', issue.message)
        self.assertIn('"2": FILE.dbc', issue.hint)
        issue = self.error({'channel': 1, 'frame_id': 0x1E5, 'signal': 'PackVoltage'}, DbcChannels((), DBC_WHERE))
        self.assertEqual(issue.path, WHERE + '.signal')
        self.assertIn('the source has no dbc_by_channel', issue.message)
        issue = self.error({'frame_id': 0x1E5, 'signal': 'PackVoltage'}, DbcChannels((), DBC_WHERE))
        self.assertEqual(issue.path, WHERE + '.signal')

    def test_bits_need_no_dbc(self):
        """位段写了channel时不用DBC；没写channel时，只有一个通道配了DBC才可省，没有DBC或几个通道配了DBC都要写。
        位版式按bits换算：第4、5字节高字节在前即起始位39、16位big_endian。参数: 无。返回: None。异常: 断言失败。"""
        bits = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}
        found = resolve_signal_field({'channel': 1, 'frame_id': 0x7E8, 'bits': bits}, DbcChannels((), DBC_WHERE), WHERE)
        target = found.targets[0]
        self.assertEqual((target.channel, target.frame_id, target.message, target.dbc, target.is_extended, target.is_fd),
                         (1, 0x7E8, None, None, None, None))
        self.assertEqual((target.layout.start_bit, target.layout.length, target.layout.byte_order, target.layout.factor,
                          target.layout.offset), (39, 16, 'big_endian', 0.1, -40))
        self.assertEqual(target.layout.name, 'bits:39|16@0+(0.1,-40)')
        self.assertIn('in frames 0x7E8 on channel 1', found.text())
        found = resolve_signal_field({'frame_id': 0x7E8, 'bits': bits}, self.channels({'3': 'accept.dbc'}), WHERE)
        self.assertEqual(found.targets[0].channel, 3)
        for dbcs in (DbcChannels((), DBC_WHERE), self.channels({'1': 'accept.dbc', '2': 'accept.dbc'})):
            issue = self.error({'frame_id': 0x7E8, 'bits': bits}, dbcs)
            self.assertEqual(issue.path, WHERE + '.channel')
        # only_if随位段一起记下；bits的写法错误报到bits里的键。
        found = resolve_signal_field({'channel': 1, 'frame_id': 0x7E8, 'bits': dict(bits, only_if={'1': 0x62})},
                                     DbcChannels((), DBC_WHERE), WHERE)
        self.assertEqual(found.targets[0].layout.only_if, ((1, 0x62),))
        issue = self.error({'channel': 1, 'frame_id': 0x7E8, 'bits': dict(bits, byte_order='middle')}, DbcChannels((), DBC_WHERE))
        self.assertEqual(issue.path, WHERE + '.bits.byte_order')

    def test_names_not_in_dbc(self):
        """F8：信号不在这个报文里时列出报文里的信号；报文不在DBC里时列出DBC里的报文；几个通道都没有这个报文时一并说明。
        参数: 无。返回: None。异常: 断言失败。"""
        one = self.channels({'1': 'accept.dbc'})
        issue = self.error({'frame_id': 0x1E5, 'signal': 'PackVolt'}, one)
        self.assertEqual(issue.path, WHERE + '.signal')
        self.assertIn('message BMS_Status (0x1E5) in accept.dbc has no signal PackVolt', issue.message)
        self.assertEqual(issue.hint, 'its signals are PackVoltage, PackCurrent, Mode, Temp, BMS_Counter, BMS_Checksum')
        issue = self.error({'frame_id': 0x7E9, 'signal': 'X'}, one)
        self.assertEqual(issue.path, WHERE + '.frame_id')
        self.assertIn('accept.dbc (channel 1) has no message 0x7E9', issue.message)
        self.assertEqual(issue.hint, 'the messages in accept.dbc are 0x1E5 BMS_Status, 0x2AE VCU1, 0x3E8 MuxMsg, 0x3E9 FloatMsg')
        issue = self.error({'frame_id': 0x7E9, 'signal': 'X'}, self.channels({'1': 'accept.dbc', '2': 'bms_only.dbc'}))
        self.assertIn('0x7E9 is not in the DBC of any channel (channel 1: accept.dbc; channel 2: bms_only.dbc)', issue.message)

    def test_layout_details(self):
        """多路复用、取值表、浮点、Motorola：位版式与DBC文本一致。参数: 无。返回: None。异常: 断言失败。"""
        one = self.channels({'1': 'accept.dbc'})
        layout = lambda frame_id, name: resolve_signal_field({'frame_id': frame_id, 'signal': name}, one, WHERE).targets[0].layout
        value_a, value_b, page = layout(0x3E8, 'ValueA'), layout(0x3E8, 'ValueB'), layout(0x3E8, 'Page')
        self.assertTrue(page.is_multiplexer)
        self.assertEqual(page.branch, ())
        self.assertEqual([(item.selector.name, item.ids) for item in value_a.branch], [('Page', (0,))])
        self.assertEqual([(item.selector.name, item.ids) for item in value_b.branch], [('Page', (1,))])
        self.assertEqual(value_a.branch[0].selector, page)
        self.assertEqual(layout(0x1E5, 'Mode').choices, ((0, 'Idle'), (1, 'Charging'), (2, 'Discharging'), (15, 'Invalid')))
        self.assertEqual(layout(0x1E5, 'Mode').place_text(), 'byte 4 bits 0-3, unsigned')
        float_layout = layout(0x3E9, 'F32')
        self.assertEqual((float_layout.is_float, float_layout.length, float_layout.minimum, float_layout.maximum), (True, 32, None, None))
        self.assertEqual(float_layout.place_text(), 'bytes 0-3, little_endian, float32')
        speed = layout(0x2AE, 'VehSpd')
        self.assertEqual((speed.start_bit, speed.length, speed.byte_order), (7, 16, 'big_endian'))
        self.assertEqual(speed.place_text(), 'bytes 0-1, big_endian, unsigned')
        self.assertEqual(layout(0x2AE, 'Torque').place_text(), 'byte 2 bits 0-3, byte 3, big_endian, signed')

    def test_chinese_value_table_text(self):
        """取值表文字按计划编译的办法还原：DBC里是GBK字节的“空闲”“充电”，查到的取值表是可读中文，不是cp1252乱码。
        参数: 无。返回: None。异常: 断言失败。"""
        text = data.DBC_TEXT.replace('VAL_ 485 Mode 0 "Idle" 1 "Charging" 2 "Discharging" 15 "Invalid" ;',
                                     'VAL_ 485 Mode 0 "空闲" 1 "充电" ;')
        (self.root / 'gbk.dbc').write_bytes(text.encode('gbk'))
        found = resolve_signal_field({'frame_id': 0x1E5, 'signal': 'Mode'}, self.channels({'1': 'gbk.dbc'}), WHERE)
        self.assertEqual(found.targets[0].layout.choices, ((0, '空闲'), (1, '充电')))

    def test_field_shape_errors(self):
        """field的写法错误：不是对象、不认识的键、缺frame_id、signal与bits都写或都没写、标准帧ID超过0x7FF、帧类型标志不是布尔值。
        参数: 无。返回: None。异常: 断言失败。"""
        one = self.channels({'1': 'accept.dbc'})
        cases = (('PackVoltage', WHERE), ({'frame_id': 0x1E5, 'signal': 'Mode', 'message': 'BMS_Status'}, WHERE + '.message'),
                 ({'signal': 'Mode'}, WHERE + '.frame_id'), ({'frame_id': 0x1E5}, WHERE),
                 ({'frame_id': 0x1E5, 'signal': 'Mode', 'bits': {'byte': 1}}, WHERE + '.bits'),
                 ({'frame_id': 0x800, 'signal': 'Mode', 'is_extended': False}, WHERE + '.frame_id'),
                 ({'frame_id': 0x1E5, 'signal': 'Mode', 'is_fd': 1}, WHERE + '.is_fd'),
                 ({'frame_id': 'x1E5', 'signal': 'Mode'}, WHERE + '.frame_id'),
                 ({'channel': 0, 'frame_id': 0x1E5, 'signal': 'Mode'}, WHERE + '.channel'))
        for field, path in cases:
            with self.subTest(field=field):
                self.assertEqual(self.error(field, one).path, path)
        # 写了帧类型而DBC里的报文是另一种帧类型：报文找不到，并说明是帧类型不符。
        issue = self.error({'frame_id': 0x1E5, 'signal': 'Mode', 'is_extended': True}, one)
        self.assertIn('has no message 0x1E5 with the given frame type', issue.message)

    def test_dbc_by_channel_errors(self):
        """dbc_by_channel的写法：空对象、通道键写成0或01、文件读不了，都报错并指到出错的位置。参数: 无。返回: None。异常: 断言失败。"""
        for value, path in (({}, DBC_WHERE), ({'0': 'accept.dbc'}, DBC_WHERE), ({'01': 'accept.dbc'}, DBC_WHERE),
                            ({'1': 'missing.dbc'}, DBC_WHERE + '.1'), ({'1': 3}, DBC_WHERE + '.1')):
            with self.subTest(value=value):
                with self.assertRaises(PlanValidationError) as caught:
                    load_dbc_channels(value, self.root, DBC_WHERE)
                self.assertEqual(caught.exception.path, path)
        self.assertEqual(load_dbc_channels(None, self.root, DBC_WHERE).files, ())

    def test_frame_types(self):
        """帧类型的对应与分析解码选报文定义的规则相同：DBC标为经典帧的只对应经典帧；标为FD的也对应经典帧，
        但同一ID另有经典帧定义时经典帧归那一份；field写了is_fd时按写的。位段没写帧类型时都对应。参数: 无。返回: None。异常: 断言失败。"""
        classic = SimpleNamespace(is_extended_frame=False, is_fd=False)
        fd = SimpleNamespace(is_extended_frame=False, is_fd=True)
        self.assertFalse(_fd_rule(classic, [classic], {}))
        self.assertIsNone(_fd_rule(fd, [fd], {}))
        self.assertTrue(_fd_rule(fd, [classic, fd], {}))
        self.assertFalse(_fd_rule(fd, [fd], {'is_fd': False}))
        target = FrameTarget(1, 0x1E5, False, None, 'BMS_Status', None, None)
        self.assertTrue(target.accepts(False, True) and target.accepts(False, False))
        self.assertFalse(target.accepts(True, False))
        target = FrameTarget(1, 0x1E5, False, False, 'BMS_Status', None, None)
        self.assertFalse(target.accepts(False, True))
        self.assertTrue(FrameTarget(1, 0x7E8, None, None, None, None, None).accepts(True, True))


if __name__ == '__main__':
    unittest.main()
