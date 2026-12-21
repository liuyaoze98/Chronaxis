"""CAN-TOOLS-03/C3：改写后校正计数器与校验码（outputs.can_frames.fix_counter_checksum与protection）的测试。

2026-12-20 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（与主会话验收数据accept.dbc、a.asc相同），写在临时目录里；gap.asc是a.asc去掉VCU1在1.25秒的
    那一帧（计数器2），于是VCU1的计数器是0、1、3、4、5、6，有一处不连续（与主会话的gap.asc相同）。其余数据（20帧的计数器、两份分开录的文件）
    在各测试里按说明生成。
真值依据: 方案第十三节第10小节的手算表Q1至Q11（校验码由主会话先用四个公开校验值核对过的参考算法算出；这里逐字节断言，不从程序结果反推），
    与方案六.6：一帧里先改写、再定计数器、最后算校验码；校验码只在内容有变化的帧上重算；计数器在每个输出文件里从第一帧的原值起逐帧加1循环，
    接不上处以后的帧都改；先拿原文件核对算法，不符的帧超过一半时醒目提示。Q5另用测试里独立写的sum_xor_ff（字节相加取低8位再异或0xFF）核对。
    另覆盖：几个源文件合成一个文件时计数器跨文件接续、分开写出与切成几份时每个文件各自接续；整批分两次套用与一次套用相同；
    Motorola有符号的计数器与cantools取值相同；逐帧导出与直接导出相同。
"""

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import numpy as np

import frame_edit_data as data

from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

PV = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}  # Q1等改的电压。
SPEED = {'frame_id': '0x2AE', 'signal': 'VehSpd'}  # Q2等改的车速。
BMS = {'frame_id': '0x1E5', 'counter': 'BMS_Counter', 'checksum': 'BMS_Checksum', 'algorithm': 'sum_xor_ff'}  # 0x1E5的一项。
VCU = {'frame_id': '0x2AE', 'counter': 'VCU_Counter', 'checksum': 'VCU_Checksum', 'algorithm': 'sum_xor_ff'}  # 0x2AE的一项。
HEAD = data.ASC_TEXT.split('   0.000000')[0]  # a.asc的文件头（日期行到Begin TriggerBlock）。


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


def data_of(line: str) -> str:
    """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 例如'A0 0F 83 FF A0 41 50 9D'。异常: 无。"""
    parts = line.split()
    return ' '.join(parts[6:6 + int(parts[5], 16)]).upper()


def frames_of(path: Path, frame_id: str, channel: str = '1') -> list:
    """某个报文各帧的(时间文字, 数据字节)。参数: path (Path): ASC文件；frame_id (str): 例如'2AE'；channel (str): 通道。
    返回: 列表，按文件里的先后。异常: OSError。"""
    return [(line.split()[0], data_of(line)) for line in frame_lines(path) if line.split()[1:3] == [channel, frame_id]]


def sum_xor_ff(values: list) -> int:
    """测试自己的参考算法：字节相加取低8位，再与0xFF异或。参数: values (list): 参与计算的字节。返回: int。异常: 无。"""
    return (sum(values) & 0xFF) ^ 0xFF


class ProtectionTests(unittest.TestCase):
    """转换配置与分析配置里打开校正：计数器、校验码怎样改，原文件核对与报错。"""

    def setUp(self):
        """建临时目录并写入DBC、a.asc与gap.asc。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith('   1.250000 1  2AE')]
        (self.root / 'gap.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, edits: list, protection: 'list | None' = None, *, paths: object = 'a.asc', fix: object = True,
               **frames) -> dict:
        """组一份转换配置。参数: edits (list): outputs.can_frames.edits；protection (list | None): protection，None时为0x1E5与0x2AE两项；
        paths (object): 来源的paths；fix (object): fix_counter_checksum的值，None表示不写；frames: 并进outputs.can_frames的其余项。
        返回: 配置dict。异常: 无。"""
        can_frames = {'name': 'out', 'edits': edits, **frames}
        if fix is not None:
            can_frames['fix_counter_checksum'] = fix
        if protection is not False:
            can_frames['protection'] = [BMS, VCU] if protection is None else protection
        return {'sources': [{'paths': paths, 'dbc_by_channel': {'1': 'accept.dbc'}}], 'outputs': {'can_frames': can_frames}}

    def convert(self, config: dict) -> 'ConvertResult':
        """把配置写成文件并转换。参数: config (dict): 转换配置。返回: ConvertResult。异常: 转换错误原样传出。"""
        self.serial += 1
        path = self.root / f'convert_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        return convert_can_files(path, self.root / f'out_{self.serial}')

    def screen(self, config: dict) -> tuple:
        """经命令行转换一次，取屏幕摘要。参数: config (dict): 转换配置。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        self.serial += 1
        path = self.root / f'convert_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'convert', str(path), '--output', str(self.root / f'out_{self.serial}')])
        return code, out.getvalue(), err.getvalue()

    def protection(self, result: 'ConvertResult', frame_id: str) -> dict:
        """转换记录里某个报文的校正计数。参数: result (ConvertResult): 转换结果；frame_id (str): 例如'0x1E5'。
        返回: 那一项的frames。异常: StopIteration为没有这一项。"""
        return next(item for item in result.details['protection'] if f'({frame_id})' in item['message'])['frames']

    def test_q1_counter_kept_checksum_recalculated(self):
        """Q1：a.asc，PackVoltage写400——0x1E5四个8字节帧计数器不变、校验码重算；3.5秒的4字节短帧没有校验码字节，只改电压；
        通道2的0x1E5不在protection的通道里，不动。原文件核对：校验码0帧不符，计数器0处不连续。参数: 无。返回: None。异常: 断言失败。"""
        result = self.convert(self.config([{'field': PV, 'value': 400}]))
        self.assertEqual([item[1] for item in frames_of(result.files[0], '1E5')],
                         ['A0 0F 83 FF A0 41 50 9D', 'A0 0F 83 FF A1 41 51 9B', 'A0 0F 83 FF A2 41 52 99', 'A0 0F 83 FF A7 41 53 93', 'A0 0F 83 FF'])
        self.assertEqual(frames_of(result.files[0], '1E5', '2'), [('0.400000', 'AC 0F 83 FF A0 41 50 91')])
        bms = self.protection(result, '0x1E5')
        self.assertEqual((bms['frames'], bms['recalculated'], bms['renumbered'], bms['short']), (5, 4, 0, 1))
        self.assertEqual((bms['checked'], bms['mismatched'], bms['counted'], bms['gaps']), (4, 0, 4, 0))
        self.assertEqual(result.details['edit_note'], 'counters and checksums were corrected for the messages listed in protection: '
                                                      'checksums were recalculated only in frames whose content changed')

    def test_q2_every_vcu_frame(self):
        """Q2：a.asc，VehSpd写100——VCU1七帧变成27 10 9F 38 00 00 0j cc，j为0至6，cc依次F1、F0、EF、EE、ED、EC、EB。
        参数: 无。返回: None。异常: 断言失败。"""
        result = self.convert(self.config([{'field': SPEED, 'value': 100}]))
        self.assertEqual([item[1] for item in frames_of(result.files[0], '2AE')],
                         [f'27 10 9F 38 00 00 0{j} {cc}' for j, cc in enumerate(('F1', 'F0', 'EF', 'EE', 'ED', 'EC', 'EB'))])
        vcu = self.protection(result, '0x2AE')
        self.assertEqual((vcu['recalculated'], vcu['renumbered'], vcu['gaps'], vcu['mismatched']), (7, 0, 0, 0))

    def test_q3_q4_counter_gap(self):
        """Q3：gap.asc，VehSpd写100——VCU1六帧的计数器重排为0至5，校验码依次F1至EC；重排了4帧；原文件核对计数器1处不连续。
        Q4：只改[0, 0.5)秒——0.25秒那帧27 10 9F 38 00 00 00 F1；0.75秒那帧不变；之后四帧没被改写，但计数器重排、校验码重算。
        参数: 无。返回: None。异常: 断言失败。"""
        result = self.convert(self.config([{'field': SPEED, 'value': 100}], paths='gap.asc'))
        self.assertEqual([item[1] for item in frames_of(result.files[0], '2AE')],
                         [f'27 10 9F 38 00 00 0{j} {cc}' for j, cc in enumerate(('F1', 'F0', 'EF', 'EE', 'ED', 'EC'))])
        vcu = self.protection(result, '0x2AE')
        self.assertEqual((vcu['renumbered'], vcu['recalculated'], vcu['gaps'], vcu['counted']), (4, 6, 1, 6))
        code, out, err = self.screen(self.config([{'field': SPEED, 'value': 100}], paths='gap.asc'))
        self.assertEqual(code, 0, err)
        self.assertIn('checksum recalculated in 6 frames, counter renumbered in 4 frames', out)
        self.assertIn('source file: 0 of 6 checksums do not match the algorithm, 1 counter gap', out)
        result = self.convert(self.config([{'field': SPEED, 'value': 100, 'ranges': [{'start': 'gap.asc@0', 'end': 'gap.asc@0.5'}]}],
                                          paths='gap.asc'))
        self.assertEqual(frames_of(result.files[0], '2AE'),
                         [('0.250000', '27 10 9F 38 00 00 00 F1'), ('0.750000', '0D CA 9F 38 00 00 01 50'), ('1.750000', '0D D4 9F 38 00 00 02 45'),
                          ('2.250000', '0D D9 9F 38 00 00 03 3F'), ('2.750000', '0D DE 9F 38 00 00 04 39'), ('3.250000', '0D E3 9F 38 00 00 05 33')])
        vcu = self.protection(result, '0x2AE')
        self.assertEqual((vcu['renumbered'], vcu['recalculated']), (4, 5))

    def test_q5_counter_wraps(self):
        """Q5：自造20帧VCU1、4位计数器——原来逐帧加1、到15后回到0时一帧也不重排，原文件0处不连续；原来全是0时第2帧起改成
        1至15、0、1、2、3（第17帧回到0，本来就是0，不算重排，共重排18帧；相邻两帧都是0，原文件19处不连续），
        校验码按测试自己的sum_xor_ff核对。参数: 无。返回: None。异常: 断言失败。"""
        for name, counters, renumbered, gaps in (('wrap.asc', [index % 16 for index in range(20)], 0, 0), ('zero.asc', [0] * 20, 18, 19)):
            with self.subTest(name=name):
                rows = []
                for index, counter in enumerate(counters):
                    values = [0x0D, 0xC5, 0x9F, 0x38, 0, 0, counter]
                    rows.append(f'   {index * 0.1:.6f} 1  2AE             Rx   d 8 ' + ' '.join(f'{v:02X}' for v in values + [sum_xor_ff(values)]))
                (self.root / name).write_text(HEAD + '\n'.join(rows) + '\nEnd TriggerBlock\n', encoding='ascii')
                result = self.convert(self.config([{'field': SPEED, 'value': 100}], [VCU], paths=name))
                got = [bytes.fromhex(item[1]) for item in frames_of(result.files[0], '2AE')]
                self.assertEqual([frame[6] for frame in got], [index % 16 for index in range(20)])
                self.assertEqual([frame[7] for frame in got], [sum_xor_ff(list(frame[:7])) for frame in got])
                vcu = self.protection(result, '0x2AE')
                self.assertEqual((vcu['renumbered'], vcu['gaps']), (renumbered, gaps))

    def test_q6_algorithms(self):
        """Q6：对改后的帧27 10 9F 38 00 00 00换算法——sum得0E；xor得90；crc8（0x1D、0xFF、0xFF）得BD；crc8（0x2F、0xFF、0xFF）得2B。
        reflect用标准校验值核对：对“123456789”，CRC-8/MAXIM（0x31、0、0、reflect）得0xA1，CRC-8/DARC（0x39、0、0、reflect）得0x15；
        不反转的SAE J1850得0x4B、AUTOSAR CRC8H2F得0xDF。参数: 无。返回: None。异常: 断言失败。"""
        for algorithm, extra, expected in (('sum', {}, '0E'), ('xor', {}, '90'),
                                           ('crc8', {'polynomial': '0x1D', 'init': 255, 'xor_out': 255}, 'BD'),
                                           ('crc8', {'polynomial': 0x2F, 'init': 0xFF, 'xor_out': 0xFF}, '2B')):
            with self.subTest(algorithm=algorithm, extra=extra):
                result = self.convert(self.config([{'field': SPEED, 'value': 100}], [dict(VCU, algorithm=algorithm, **extra)]))
                self.assertEqual(frames_of(result.files[0], '2AE')[0][1], '27 10 9F 38 00 00 00 ' + expected)
        from chronaxis.results.frame_protection import Checksum
        payload = np.zeros((1, 64), dtype=np.uint8)
        payload[0, :9] = np.frombuffer(b'123456789', dtype=np.uint8)
        for polynomial, init, xor_out, reflect, expected in ((0x1D, 0xFF, 0xFF, False, 0x4B), (0x2F, 0xFF, 0xFF, False, 0xDF),
                                                             (0x31, 0, 0, True, 0xA1), (0x39, 0, 0, True, 0x15)):
            with self.subTest(polynomial=polynomial):
                check = Checksum('crc8', polynomial, init, xor_out, reflect)
                self.assertEqual(int(check.compute(payload, np.array([10]), 9)[0]), expected)

    def test_q7_algorithm_looks_wrong(self):
        """Q7：a.asc，0x1E5的算法故意写成sum——原文件核对4帧里4帧不符，超过一半，醒目提示算法、字节或信号可能写错了；
        仍按所写算法校正：四个8字节帧的校验码是相加取低8位62、64、66、6C。参数: 无。返回: None。异常: 断言失败。"""
        config = self.config([{'field': PV, 'value': 400}], [dict(BMS, algorithm='sum'), VCU])
        result = self.convert(config)
        self.assertEqual([item[1][-2:] for item in frames_of(result.files[0], '1E5')[:4]], ['62', '64', '66', '6C'])
        bms = self.protection(result, '0x1E5')
        self.assertEqual((bms['checked'], bms['mismatched']), (4, 4))
        warning = ('in the original file 4 of 4 frames of BMS_Status (0x1E5) on channel 1 do not match checksum sum: '
                   'the algorithm, the bytes or the counter and checksum signals in protection may be wrong')
        self.assertEqual(result.details['protection'][0]['warning'], warning)
        self.assertIsNone(result.details['protection'][1]['warning'])
        self.assertIn('WARNING  ', result.record.read_text(encoding='utf-8'))
        code, out, err = self.screen(config)
        self.assertEqual(code, 0, err)
        self.assertRegex(out, r'\nWARNING +' + re.escape(warning))

    def test_q8_config_errors(self):
        """Q8：打开校正又改写BMS_Counter或BMS_Checksum本身；protection里的信号不在那个报文里；校验码写成4位的Mode；同一报文写两项——
        检查配置时都报错。另：算法不认识、crc8缺参数、别的算法写了crc8的参数、bytes含校验码字节或超出报文长度。参数: 无。返回: None。异常: 断言失败。"""
        edit = [{'field': PV, 'value': 400}]
        cases = ((self.config([{'field': {'frame_id': '0x1E5', 'signal': 'BMS_Counter'}, 'raw': 3}]), 'edits[0]', 'the counter BMS_Counter'),
                 (self.config([{'field': {'frame_id': '0x1E5', 'signal': 'BMS_Checksum'}, 'raw': 3}]), 'edits[0]', 'the checksum BMS_Checksum'),
                 (self.config(edit, [dict(BMS, counter='VCU_Counter')]), 'protection[0].counter', 'has no signal VCU_Counter'),
                 (self.config(edit, [dict(BMS, checksum='Mode')]), 'protection[0].checksum', 'must be an 8-bit signal that fills one byte'),
                 (self.config(edit, [BMS, dict(BMS, algorithm='xor')]), 'protection[1].frame_id', 'already listed in $.outputs.can_frames.protection[0]'),
                 (self.config(edit, [dict(BMS, algorithm='crc16')]), 'protection[0].algorithm', 'must be one of sum_xor_ff, sum, xor, crc8'),
                 (self.config(edit, [dict(BMS, algorithm='crc8', polynomial=0x1D, init=0xFF)]), 'protection[0].xor_out', 'algorithm crc8 needs xor_out'),
                 (self.config(edit, [dict(BMS, polynomial=0x1D)]), 'protection[0].polynomial', 'only used with algorithm crc8'),
                 (self.config(edit, [dict(BMS, bytes=[0, 7])]), 'protection[0].bytes', 'the checksum is in byte 7, so bytes cannot include it'),
                 (self.config(edit, [dict(BMS, bytes=[8, 9])]), 'protection[0].bytes', 'BMS_Status has 8 bytes in the DBC'),
                 (self.config(edit, [dict(VCU, counter='VCU_Checksum')]), 'protection[0].checksum', 'the counter VCU_Checksum and the checksum VCU_Checksum share bits'))
        for config, path, text in cases:
            with self.subTest(path=path, text=text):
                with self.assertRaises(PlanValidationError) as caught:
                    self.convert(config)
                issue = caught.exception.diagnostics[0]
                self.assertEqual(issue.path, '$.outputs.can_frames.' + path)
                self.assertIn(text, issue.message)
        self.assertEqual(list((self.root).glob('out_*')), [])

    def test_q9_bytes(self):
        """Q9：0x1E5另写bytes: [0, 5]——0秒那帧的校验码按第0至5字节算，得ED。参数: 无。返回: None。异常: 断言失败。"""
        result = self.convert(self.config([{'field': PV, 'value': 400}], [dict(BMS, bytes=[0, 5]), VCU]))
        self.assertEqual(frames_of(result.files[0], '1E5')[0][1], 'A0 0F 83 FF A0 41 50 ED')
        self.assertIn('protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), '
                      'checksum BMS_Checksum (byte 7), sum_xor_ff over bytes 0-5', result.details['protection'][0]['text'])

    def test_q10_message_not_in_protection(self):
        """Q10：打开校正、改写了VCU1，但protection只写0x1E5——不报错；VCU1的校验码保持原值，摘要列出VCU1并注明未校正。
        参数: 无。返回: None。异常: 断言失败。"""
        config = self.config([{'field': SPEED, 'value': 100}], [BMS])
        result = self.convert(config)
        self.assertEqual([item[1] for item in frames_of(result.files[0], '2AE')],
                         [f'27 10 9F 38 00 00 0{j} {cc}' for j, cc in enumerate(('56', '50', '4A', '44', '3E', '38', '32'))])
        self.assertEqual(result.details['edits'][0]['not_corrected'], ['VCU1 (0x2AE) on channel 1'])
        code, out, err = self.screen(config)
        self.assertEqual(code, 0, err)
        self.assertIn('not corrected (not in protection): VCU1 (0x2AE) on channel 1', out)

    def test_python_arguments(self):
        """convert_can_files的fix_counter_checksum与protection两个参数与配置文件一一对应（决定第34项）：结果逐字节相同；
        报错位置写参数名（protection下保留各项的位置）；只给开关没给edits时报错；用配置文件时不能再给这两个参数。
        参数: 无。返回: None。异常: 断言失败。"""
        by_file = self.convert(self.config([{'field': SPEED, 'value': 100}], [VCU], paths='gap.asc'))
        arguments = dict(name='out', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, edits=[{'field': SPEED, 'value': 100}])
        by_python = convert_can_files([str(self.root / 'gap.asc')], self.root / 'python', fix_counter_checksum=True, protection=[VCU], **arguments)
        self.assertEqual(by_python.files[0].read_bytes(), by_file.files[0].read_bytes())
        self.assertEqual(by_python.details['protection'], by_file.details['protection'])
        cases = ((dict(fix_counter_checksum=True, protection=[dict(VCU, counter='Nope')], **arguments), 'protection[0].counter', 'has no signal Nope'),
                 (dict(fix_counter_checksum=True, **arguments), 'protection', 'fix_counter_checksum: true needs protection'),
                 (dict(name='out', fix_counter_checksum=True), 'fix_counter_checksum', 'is only used when signals are edited'))
        for index, (given, path, text) in enumerate(cases):
            with self.subTest(path=path):
                with self.assertRaises(PlanValidationError) as caught:
                    convert_can_files([str(self.root / 'gap.asc')], self.root / f'python_{index}', **given)
                self.assertEqual(caught.exception.path, path)
                self.assertIn(text, caught.exception.message)
        config = self.root / 'given.json'
        config.write_text(json.dumps(self.config([{'field': SPEED, 'value': 100}], [VCU], paths='gap.asc')), encoding='utf-8')
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files(config, self.root / 'python_config', protection=[VCU])
        self.assertEqual(caught.exception.path, 'protection')
        self.assertIn('must be written in the config file', caught.exception.message)

    def test_counter_across_files_and_pieces(self):
        """计数器按输出文件接续：两份分开录的文件（A里VCU1计数器0、1，B里3至6）合成一个文件时B的四帧接着改成2至5；
        按源文件分开写出时B从自己的第一帧接续，一帧也不重排。gap.asc按2秒切成两份时，第一份里1.75秒那帧改成2，第二份从自己的第一帧接续（共重排1帧）。
        参数: 无。返回: None。异常: 断言失败。"""
        vcu = [line for line in data.ASC_TEXT.splitlines() if ' 2AE ' in line and not line.startswith('   1.250000')]
        (self.root / 'part_a.asc').write_text(HEAD + '\n'.join(vcu[:2]) + '\nEnd TriggerBlock\n', encoding='ascii')
        (self.root / 'part_b.asc').write_text(HEAD + '\n'.join(vcu[2:]) + '\nEnd TriggerBlock\n', encoding='ascii')
        merged = self.convert(self.config([{'field': SPEED, 'value': 100}], [VCU], paths=['part_a.asc', 'part_b.asc'], split=False))
        self.assertEqual([bytes.fromhex(item[1])[6] for item in frames_of(merged.files[0], '2AE')], [0, 1, 2, 3, 4, 5])
        self.assertEqual(self.protection(merged, '0x2AE')['renumbered'], 4)
        apart = self.convert(self.config([{'field': SPEED, 'value': 100}], [VCU], paths=['part_a.asc', 'part_b.asc'], name='out_{source}'))
        self.assertEqual([[bytes.fromhex(item[1])[6] for item in frames_of(path, '2AE')] for path in apart.files], [[0, 1], [3, 4, 5, 6]])
        self.assertEqual(self.protection(apart, '0x2AE')['renumbered'], 0)
        pieces = self.convert(self.config([{'field': SPEED, 'value': 100}], [VCU], paths='gap.asc', pieces={'duration': '2s'}, name='out_{piece}'))
        self.assertEqual([[bytes.fromhex(item[1])[6] for item in frames_of(path, '2AE')] for path in pieces.files], [[0, 1, 2], [4, 5, 6]])
        self.assertEqual((self.protection(pieces, '0x2AE')['renumbered'], self.protection(pieces, '0x2AE')['gaps']), (1, 1))

    def test_batches_motorola_counter(self):
        """整批分两次套用（计数器跨批接续）与一次套用结果相同；把Motorola有符号12位的Torque当计数器时，取出的原始码与cantools相同，
        写回的码再由cantools解出也相同。参数: 无。返回: None。异常: 断言失败。"""
        import cantools
        from chronaxis.planning.frame_signals import load_dbc_channels
        from chronaxis.results.frame_protection import read_protection_items, ProtectionSet
        dbcs = load_dbc_channels({'1': 'accept.dbc'}, self.root, '$.sources[0].dbc_by_channel')
        items = read_protection_items([VCU], '$.protection', dbcs)
        rows = [bytes.fromhex(''.join(line.split()[6:14])) for line in data.ASC_TEXT.splitlines() if ' 2AE ' in line]
        rows = rows[:2] + rows[3:]  # 与gap.asc相同：去掉计数器2那一帧。
        original = np.zeros((len(rows), 64), dtype=np.uint8)
        original[:, :8] = np.frombuffer(b''.join(rows), dtype=np.uint8).reshape(-1, 8)
        arrays = dict(lengths=np.full(len(rows), 8), channel=np.ones(len(rows), dtype=np.int64), frame_id=np.full(len(rows), 0x2AE),
                      extended=np.zeros(len(rows), dtype=bool), fd=np.zeros(len(rows), dtype=bool), files=np.zeros(len(rows), dtype=np.int64))
        whole = original.copy()
        ProtectionSet(items).apply(original, whole, state={}, **arrays)
        halves, state, both = original.copy(), {}, ProtectionSet(items)
        for part in (slice(0, 2), slice(2, None)):
            final = halves[part].copy()
            both.apply(original[part], final, state=state, **{key: value[part] for key, value in arrays.items()})
            halves[part] = final
        self.assertTrue((halves == whole).all())
        self.assertEqual(list(whole[:, 6]), [0, 1, 2, 3, 4, 5])
        torque = read_protection_items([dict(VCU, counter='Torque')], '$.protection', dbcs)[0].targets[0]
        message = cantools.database.load_file(str(self.root / 'accept.dbc')).get_message_by_name('VCU1')
        codes = torque.read(original)
        self.assertEqual(list(codes), [message.decode(row, decode_choices=False, scaling=False)['Torque'] for row in rows])
        written = original.copy()
        torque.write(written, np.arange(len(rows)), np.array([-2048, -1, 0, 1, 2047, 5], dtype=np.int64))
        self.assertEqual([message.decode(bytes(row[:8]), scaling=False)['Torque'] for row in written], [-2048, -1, 0, 1, 2047, 5])
        self.assertEqual((torque.low, torque.high), (-2048, 2047))


class AnalysisProtectionTests(unittest.TestCase):
    """分析配置里的改写也能打开校正（Q11）。"""

    def setUp(self):
        """建临时目录并写入DBC与c.asc（a.asc去掉3.5秒短帧、末尾加一帧4秒的0x700作会话终点，与C2的测试相同）。
        参数: 无。返回: None。异常: OSError。"""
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

    def run_plan(self) -> tuple:
        """运行P1的分析配置加校正。参数: 无。返回: (导出的帧文件, 运行清单dict)。异常: 运行错误原样传出。"""
        from chronaxis import AnalysisPlan, AnalysisRunner
        config = dict(config_version=4, dataset=dict(name='edits'), sources=[dict(paths=['c.asc'], dbc_by_channel={'1': 'accept.dbc'})],
                      signals=[dict(name='mode', field=dict(frame_id='0x1E5', signal='Mode'), valid_for='1.5s'),
                               dict(name='pack_voltage', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1.5s')],
                      rules=[dict(name='on', rule_type='condition_duration', condition='mode >= 1', minimum_duration='0s', duration_comparison='>=')],
                      outputs=dict(can_frames=dict(format='asc', name='out', edits=[dict(signal='pack_voltage', value=0, when=dict(rule='on'))],
                                                   fix_counter_checksum=True, protection=[BMS])))
        self.serial += 1
        plan = AnalysisPlan.from_dict(config, base_dir=self.root)
        with AnalysisRunner().run(plan, work_dir=self.root / f'work_{self.serial}') as result:
            manifest = result.write(self.root / f'out_{self.serial}')
        folder = Path(manifest.manifest_path).parent
        return sorted(folder.glob('exports_*/export-*/out*.asc'))[0], json.loads(Path(manifest.manifest_path).read_text(encoding='utf-8'))

    def test_q11_analysis_edit_with_correction(self):
        """Q11：分析配置里的改写（同P1）加校正——0x1E5在1、2、3秒三帧变成00 00 83 FF A1 41 51 4A、00 00 83 FF A2 41 52 48、
        00 00 83 FF A7 41 53 42，0秒那帧不变；运行清单里有这个报文的计数；退回逐帧导出时结果与计数相同。参数: 无。返回: None。异常: 断言失败。"""
        import chronaxis.execution.record_exports as exports
        path, manifest = self.run_plan()
        expected = ['AC 0F 83 FF A0 41 50 91', '00 00 83 FF A1 41 51 4A', '00 00 83 FF A2 41 52 48', '00 00 83 FF A7 41 53 42']
        self.assertEqual([item[1] for item in frames_of(path, '1E5')], expected)
        record = manifest['run']['frame_protection'][0]
        self.assertEqual((record['frames']['recalculated'], record['frames']['renumbered'], record['frames']['mismatched']), (3, 0, 0))
        with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', False):
            by_frame, again = self.run_plan()
        self.assertEqual([item[1] for item in frames_of(by_frame, '1e5')], expected)
        self.assertEqual(again['run']['frame_protection'][0]['frames'], record['frames'])


if __name__ == '__main__':
    unittest.main()
