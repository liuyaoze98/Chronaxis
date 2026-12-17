"""BUG-ASC-003：经典帧DLC 9–15（按CAN标准表示8字节）在分析、fast与按DBC重建导出中按8字节处理。

2026-12-17 | [school] liuyaoze；FIX-DLC-01。
背景：BUG-ASC-001让ASC读取接受`d E`后跟8字节这类行（DLC保留原编码14、数据8字节，与读取BLF同一帧一致），
但分析前的长度检查仍要求DLC等于字节数，于是inspect能读、一分析就报长度不符；fast另有“经典帧DLC大于8”的检查，
按DBC重建导出的逐帧与向量化两条路径也直接比DLC与字节数。修复后统一按“DLC所表示的字节数”比较。
做法：测试内写一份8字节报文的小DBC（0x100的Power为16位整数，单位W）与三帧合成数据——0秒0 W、1秒10 W、4秒0 W，
信号有效期4秒，按实际时间积分为10 W × 3 s = 30 J（手算）；同一组数据分别写成DLC 8与DLC 9–15，结果须相同。
覆盖：长度规则本身；ASC与BLF在strict、partial、legacy三种解码政策下的分析；fast逐消息累计；
按DBC重采样导出的逐帧路径与向量化（直接导出）路径。仍报错的情况：DLC 9–15但不是8字节、经典帧DLC超过15、长于DBC报文。
所有文件写在临时目录，测试结束删除。
"""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

import can

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import record_exports
from chronaxis.fast.run import run as run_fast
from chronaxis.legacy.decode_policy import check_decode_length, stated_payload_length

# 8字节报文0x100；Power占前16位（小端、无符号、倍率1），其余6字节为0。
DBC = ('VERSION ""\n\nNS_ :\n\nBS_:\n\nBU_: Test\n\n'
       'BO_ 256 PowerFrame: 8 Test\n SG_ Power : 0|16@1+ (1,0) [0|65535] "W" Test\n')
# (时刻秒, Power值)：手算积分为1秒到4秒的10 W × 3 s = 30 J。
SAMPLES = ((0, 0), (1, 10), (4, 0))
LENGTH_TEXT = 'The payload length of the chosen DBC message does not match'


def payload(value):
    """Power值写成8字节载荷。参数: value为0–65535的整数。返回: bytes（8字节）。异常: 无。"""
    return value.to_bytes(2, 'little') + bytes(6)


class ClassicDLCDecodeTests(unittest.TestCase):
    """同一组数据写成DLC 8与DLC 9–15，分析、fast与重建导出的结果相同；长度不符的帧照常报错。"""

    def setUp(self):
        """建立临时目录并写入DBC。参数: 无。返回: None。异常: 目录或文件创建失败。"""
        temporary = TemporaryDirectory(prefix='classic-dlc-decode-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'test.dbc').write_text(DBC, encoding='utf-8')
        self.number = 0

    def asc(self, code):
        """写一份三帧ASC，DLC列写给定编码（十六进制）。参数: code为0–15。返回: 文件名（相对临时目录）。异常: 写入失败。"""
        self.number += 1
        name = f'input-{self.number}.asc'
        lines = ''.join(f'{second} 1 100 Rx d {code:X} ' + payload(value).hex(' ').upper() + '\n' for second, value in SAMPLES)
        (self.root / name).write_text('base hex timestamps absolute\n' + lines, encoding='utf-8')
        return name

    def blf(self, code):
        """用python-can写一份三帧BLF，经典帧DLC取给定编码、数据8字节。参数: code为8–15。返回: 文件名。异常: 写入库的异常。"""
        self.number += 1
        name = f'input-{self.number}.blf'
        with can.BLFWriter(str(self.root / name)) as writer:
            for second, value in SAMPLES:
                writer.on_message_received(can.Message(timestamp=1700000000.0 + second, arbitration_id=0x100, is_extended_id=False,
                                                       channel=0, dlc=code, data=payload(value), is_fd=False))
        return name

    def plan(self, path, *, policy=None, outputs=None):
        """建立一份积分配置。参数: path为输入文件名；policy为解码政策（None不写，取默认strict）；outputs为可选的导出设置。
        返回: AnalysisPlan。异常: 配置错误。"""
        source = {'paths': path, 'dbc_by_channel': {'1': 'test.dbc'}}
        if policy is not None:
            source['reader'] = {'decode_policy': policy}
        raw = {'config_version': 4, 'dataset': {'name': 'classic_dlc'}, 'sources': [source],
               'signals': [{'name': 'power', 'field': {'frame_id': '0x100', 'signal': 'Power'}, 'valid_for': '4s'}],
               'calculations': [{'name': 'energy', 'operation': 'integral', 'expr': 'power'}],
               'execution': {'process_count': 1}}
        if outputs is not None:
            raw['outputs'] = outputs
        return AnalysisPlan.from_dict(raw, base_dir=self.root)

    def energy(self, plan):
        """运行配置并取积分结果。参数: plan为AnalysisPlan。返回: (数值, 状态)。异常: 分析错误原样传播。"""
        with AnalysisRunner().run(plan) as result:
            rows = tuple(result.iter_calculations())
        (row,) = rows
        return row.value, row.status

    def test_stated_length_rule(self):
        """经典帧DLC 9–15表示8字节，0–8与CAN FD帧为DLC本身；长度检查据此接受或报错。参数: 无。返回: None。异常: 断言失败。"""
        frame = lambda dlc, size, fd=False: SimpleNamespace(dlc=dlc, data=bytes(size), is_fd=fd)
        for dlc in range(16):
            with self.subTest(dlc=dlc):
                self.assertEqual(stated_payload_length(frame(dlc, min(dlc, 8))), min(dlc, 8))
        self.assertEqual(stated_payload_length(frame(12, 12, True)), 12)
        # 经典帧DLC 9–15带8字节：strict（DBC 8字节）与partial（DBC 8字节）都接受。
        for dlc in range(9, 16):
            for policy in ('strict', 'partial'):
                with self.subTest(dlc=dlc, policy=policy):
                    self.assertIsNone(check_decode_length(frame(dlc, 8), 8, policy))
        self.assertIsNone(check_decode_length(frame(12, 12, True), 12, 'strict'))
        # 仍报错：DLC 9–15但不是8字节、经典帧DLC超过15、strict下DBC长度不同、partial下长于DBC。
        for case, expected, policy in ((frame(14, 7), 8, 'strict'), (frame(20, 8), 8, 'strict'), (frame(14, 8), 6, 'strict'),
                                       (frame(14, 8), 6, 'partial'), (frame(9, 9), 8, 'strict')):
            with self.subTest(dlc=case.dlc, size=len(case.data), expected=expected, policy=policy):
                with self.assertRaisesRegex(ValueError, LENGTH_TEXT):
                    check_decode_length(case, expected, policy)

    def test_asc_analysis_for_all_policies(self):
        """ASC的DLC写8、9、E、F，三种解码政策下积分都等于手算30 J（修复前DLC 9–15在三种政策下都报长度不符）。
        参数: 无。返回: None。异常: 断言失败。"""
        for code in (8, 9, 0xE, 0xF):
            name = self.asc(code)
            for policy in (None, 'strict', 'partial', 'legacy'):
                with self.subTest(code=code, policy=policy):
                    self.assertEqual(self.energy(self.plan(name, policy=policy)), (30.0, 'complete'))

    def test_blf_analysis_for_all_policies(self):
        """BLF的经典帧DLC写8与14，三种解码政策下积分都等于30 J（修复前DLC 14只有legacy能过）。
        参数: 无。返回: None。异常: 断言失败。"""
        for code in (8, 14):
            name = self.blf(code)
            for policy in (None, 'partial', 'legacy'):
                with self.subTest(code=code, policy=policy):
                    self.assertEqual(self.energy(self.plan(name, policy=policy)), (30.0, 'complete'))

    def test_dlc_with_short_payload_still_fails(self):
        """DBC报文长于实际数据时照常报长度不符：DLC E（8字节）对一份10字节的DBC报文。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'test.dbc').write_text(DBC.replace('PowerFrame: 8', 'PowerFrame: 10'), encoding='utf-8')
        name = self.asc(0xE)
        with self.assertRaisesRegex(Exception, LENGTH_TEXT):
            self.energy(self.plan(name, policy='strict'))

    def test_fast_message_calculation(self):
        """fast逐消息累计：每条0x100贡献Power × 1 s，三条合计10 J；DLC 8与E相同（修复前E报“经典CAN载荷不能超过8字节”）。
        参数: 无。返回: None。异常: 断言失败。"""
        values = []
        for code in (8, 0xE):
            name = self.asc(code)
            config = self.root / f'fast-{code}.yaml'
            config.write_text('\n'.join((
                'config_version: 4', 'dataset:', '  name: fast_dlc', 'sources:', f'  - paths: {name}',
                '    dbc_by_channel:', "      '1': test.dbc", 'signals:', '  - name: power', '    field:',
                '      frame_id: 0x100', '      signal: Power', 'message_calculations:', '  - name: energy',
                '    update_message:', '      frame_id: 0x100', '    parameters:', '      frame_duration: {value: 1, unit: s}',
                '    expr: power * frame_duration', '    unit: J', '')), encoding='utf-8')
            output = self.root / f'fast-out-{code}'
            run_fast(config, output)
            (table,) = output.glob('results_*.csv')
            with table.open(encoding='utf-8-sig', newline='') as stream:
                values.append([(row['Calculation'], row['Result'], row['Status']) for row in csv.DictReader(stream)])
        self.assertEqual(values, [[('energy', '10.0', 'complete')]] * 2)

    def test_resampling_export_both_paths(self):
        """按DBC重采样导出ASC：逐帧路径与向量化（直接导出）路径下，DLC E的输入与DLC 8生成的帧数据相同，DLC保留原编码。
        修复前DLC E在读取时报长度不符。参数: 无。返回: None。异常: 断言失败。"""
        outputs = {'can_frames': {'format': 'asc', 'name': 'grid', 'resampling': {
            'period': '1s', 'max_gap': '4s', 'messages': [{'channel': 1, 'frame_id': 256, 'continuous': ['Power']}]}}}
        frames = {}
        for code in (8, 0xE):
            name = self.asc(code)
            for direct in (False, True):
                calls = {'direct': 0, 'old': 0}

                def counted(key, original):
                    """记下某条导出路径被调用的次数。参数: key为路径名；original为原函数。返回: 包装函数。异常: 无。"""
                    def wrapped(*args, **kwargs):
                        """计数后调用原函数。参数: 原参数。返回: 原返回值。异常: 原异常。"""
                        calls[key] += 1
                        return original(*args, **kwargs)
                    return wrapped

                output = self.root / f'grid-{code}-{direct}'
                with mock.patch.object(record_exports, 'DIRECT_EXPORT_ENABLED', direct), \
                        mock.patch.object(record_exports, 'export_frames_directly', counted('direct', record_exports.export_frames_directly)), \
                        mock.patch.object(record_exports, 'export_can_frames', counted('old', record_exports.export_can_frames)):
                    with AnalysisRunner().run(self.plan(name, outputs=outputs)) as result:
                        result.write(output)
                # 确认这次确实走了要测的那条路径。
                self.assertEqual((calls['direct'] > 0, calls['old'] > 0), (direct, not direct), (code, direct))
                (exported,) = output.rglob('grid.asc')
                lines = [line.split() for line in exported.read_text(encoding='utf-8').splitlines() if line[:1].isdigit()]
                self.assertTrue(lines, (code, direct))
                # 第6列为DLC，保留输入的编码；时刻、ID与数据字节逐帧比较。
                self.assertEqual({line[5].upper() for line in lines}, {f'{code:X}'}, (code, direct))
                frames[code, direct] = [(line[0], line[2], line[6:]) for line in lines]
        self.assertEqual(frames[0xE, False], frames[8, False])
        self.assertEqual(frames[0xE, True], frames[8, True])
        self.assertEqual(frames[8, True], frames[8, False])


if __name__ == '__main__':
    unittest.main()
