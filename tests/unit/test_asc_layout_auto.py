"""BUG-ASC-008：不指明写法时，按文件里的CAN FD行自动认出是标准写法还是Sclicer写法。

输入: 每个测试在自己的临时目录里写合成ASC（同一组帧分别按两种写法写出）。输出: 无，只做断言。
流程: 先测认写法的函数本身（开头、后面几段、切在行中间），再测读取器、整批扫描器、计划编译，最后从命令行入口
（inspect、can convert、can compare、can decode）直接给文件。预期值来自同一组帧的定义，不用被测代码生成。
依赖与副作用: 只读写临时目录；不读真实日志。
"""

from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import csv
import io
import tempfile
import unittest
from unittest import mock

from chronaxis import AnalysisPlan
from chronaxis.cli import main
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_asc import ASCFileScanner, ASCLayoutUnsupported
from chronaxis.sources import asc as asc_module
from chronaxis.sources.asc import ASCRead, ASCSpec, detect_asc_layout, resolved_asc_spec
from chronaxis.sources.raw_can import CANTextError

HEAD = 'date Tue Sep 15 03:09:36 PM 2026\nbase hex timestamps absolute\n'
# 同一组帧：(秒, 通道, ID, 是否CAN FD, BRS, 数据)。CAN FD帧有8、12、16个字节；通道3是经典帧。
FRAMES = [
    (0.000000, 3, 0x110, False, 0, bytes(8)),
    (0.000108, 4, 0x27E, True, 1, bytes(range(0xD0, 0xE0))),
    (0.000218, 4, 0x10A, True, 1, bytes([0x42, 0x00, 0x09, 0x00, 0x01, 0x00, 0x07, 0xAC])),
    (0.000567, 4, 0x092, True, 0, bytes(range(0x10, 0x1C))),
    (0.100000, 3, 0x110, False, 0, bytes([1, 2, 3, 4, 5, 6, 7, 8])),
    (0.100108, 4, 0x27E, True, 1, bytes(range(0xE0, 0xF0))),
]
DLC_CODE = {8: 8, 12: 9, 16: 10}


def classic_line(seconds: float, channel: int, ident: int, data: bytes) -> str:
    """写一条经典帧的行（两种写法相同）。

    参数:
        seconds: 行首时间，秒。
        channel: 通道号，从1起。
        ident: 报文ID。
        data: 数据字节。
    返回: 不带换行的一行。异常: 无。
    """
    return f'{seconds:.6f} {channel} {ident:x} Rx d {len(data)} {data.hex(" ")}'


def fd_line(layout: str, seconds: float, channel: int, ident: int, brs: int, data: bytes) -> str:
    """按指定写法写一条CAN FD数据行。

    参数:
        layout: 'vector'为“时间 CANFD 通道 方向 ID BRS ESI DLC 字节数 数据”，'sclicer'为“时间 CANFD 通道 ID 方向 BRS ESI d DLC 字节数 数据”（DLC为十进制）。
        seconds: 行首时间，秒。
        channel: 通道号，从1起。
        ident: 报文ID。
        brs: 位速率切换标志，0或1。
        data: 数据字节。
    返回: 不带换行的一行。异常: KeyError为不认识的字节数。
    """
    code, size, payload = DLC_CODE[len(data)], len(data), data.hex(' ')
    if layout == 'vector':
        return f'{seconds:.6f} CANFD {channel} Rx {ident:x} {brs} 0 {code:x} {size} {payload}'
    return f'{seconds:.6f} CANFD {channel} {ident:x} Rx {brs} 0 d {code} {size} {payload}'


def body(layout: str, frames: list = FRAMES) -> str:
    """把一组帧按指定写法写成文件正文。

    参数:
        layout: 'vector'或'sclicer'，只影响CAN FD行。
        frames: 帧的列表，每项为(秒, 通道, ID, 是否CAN FD, BRS, 数据)。
    返回: 各行以换行结尾的文字。异常: 无。
    """
    return ''.join((fd_line(layout, s, c, i, brs, d) if fd else classic_line(s, c, i, d)) + '\n' for s, c, i, fd, brs, d in frames)


def identity(record: object) -> tuple:
    """取一条记录里用来比较的内容。参数: record为RawCANRecord。返回: (纳秒, 通道从1起, ID, 是否CAN FD, BRS, 数据)。异常: 无。"""
    frame = record.frame
    return (record.time_ns, frame.channel + 1, frame.arbitration_id, frame.is_fd, int(frame.bitrate_switch), bytes(frame.data))


EXPECTED = [(round(s * 10**9), c, i, fd, brs, d) for s, c, i, fd, brs, d in FRAMES]


class ASCLayoutAutoTests(unittest.TestCase):
    """一个测试一个临时目录。"""

    def setUp(self):
        """建临时目录和资源账本。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.addCleanup(self._directory.cleanup)
        self.root = Path(self._directory.name)
        self.budget = ResourceBudget()

    def write(self, name: str, text: str) -> Path:
        """写一份ASC。

        参数:
            name: 文件名。
            text: 文件头之后的正文。
        返回: 文件路径。异常: OSError。
        """
        path = self.root / name
        path.write_bytes((HEAD + text).encode('ascii'))
        return path

    def records(self, path: Path, version: str) -> list:
        """用给定的parser_version读完整个文件。

        参数:
            path: ASC文件。
            version: ASCSpec的parser_version。
        返回: RawCANRecord列表。异常: 被测代码的原错误。
        """
        with ASCRead(ASCSpec(path, version), self.budget) as reader:
            return list(reader)

    def cli(self, *arguments: str) -> tuple:
        """从命令行入口运行一次。参数: arguments为命令行各项。返回: (退出码, 标准输出, 标准错误)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(item) for item in arguments])
        return code, out.getvalue(), err.getvalue()

    def test_detect_by_first_fd_line(self):
        """认写法的依据是CAN FD行里方向在第4个还是第5个字段。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(detect_asc_layout(self.write('v.asc', body('vector'))), 'vector-asc-v1')
        self.assertEqual(detect_asc_layout(self.write('s.asc', body('sclicer'))), 'sclicer-asc-v1')
        # 只有经典帧、空文件、打不开的文件：按标准写法（打不开的错误留给正式读取报）。
        self.assertEqual(detect_asc_layout(self.write('c.asc', body('vector', [f for f in FRAMES if not f[3]]))), 'vector-asc-v1')
        self.assertEqual(detect_asc_layout(self.write('e.asc', '')), 'vector-asc-v1')
        self.assertEqual(detect_asc_layout(self.root / 'missing.asc'), 'vector-asc-v1')
        # 方向不区分大小写；CAN FD通道上的错误帧行（时间 CANFD 通道 方向 ErrorFrame）是标准写法。
        self.assertEqual(detect_asc_layout(self.write('l.asc', '0.1 CANFD 1 123 rx 1 0 d 8 8 00 01 02 03 04 05 06 07\n')), 'sclicer-asc-v1')
        self.assertEqual(detect_asc_layout(self.write('t.asc', '   0.5 CANFD 1 TX 123 0 0 8 8 00 01 02 03 04 05 06 07\n')), 'vector-asc-v1')
        self.assertEqual(detect_asc_layout(self.write('x.asc', '   0.5 CANFD 1 Rx ErrorFrame\n')), 'vector-asc-v1')
        # 写坏的CAN FD行（两个位置都不是方向）不作依据，看后面的行。
        self.assertEqual(detect_asc_layout(self.write('b.asc', '0.1 CANFD 1 123 456 1 0\n' + body('sclicer'))), 'sclicer-asc-v1')

    def test_window_cut_inside_a_line(self):
        """读到的一段可以从行中间开始、在行中间结束：切开的字段不当成完整的。参数: 无。返回: None。异常: 断言失败。"""
        line = b'0.000108 CANFD 4 27e Rx 1 0 d 10 16 d0 d1\n'
        find = asc_module._layout_in
        self.assertEqual(find(line), 'sclicer-asc-v1')
        # 结束在第5个字段中间（“R”后面还没有空白）：认不出；再多一个字符与空白就认得出。
        cut = line.index(b' Rx') + 2
        self.assertIsNone(find(line[:cut]))
        self.assertEqual(find(line[:cut + 2]), 'sclicer-asc-v1')
        # 标准写法结束在方向后面的空白处已经可以认定。
        self.assertEqual(find(b'0.5 CANFD 1 Rx '), 'vector-asc-v1')
        self.assertIsNone(find(b'0.5 CANFD 1 R'))
        # 从行中间开始：CANFD之后的字段完整就能认；没有CANFD的一段不逐行匹配。
        self.assertEqual(find(b'08 CANFD 4 27e Rx 1 0 d 10 16\n'), 'sclicer-asc-v1')
        self.assertIsNone(find(b'0.1 1 123 Rx d 1 FF\n' * 100))

    def test_detect_looks_past_the_head(self):
        """开头1 MiB里没有CAN FD行时，再看文件1/4、1/2、3/4处与末尾；都没有才按标准写法。参数: 无。返回: None。异常: 断言失败。"""
        classic = classic_line(1.0, 1, 0x123, bytes(8)) + '\n'
        # 各行时间相同，免得CAN FD行夹在经典帧之间时时间回退。
        fd = fd_line('sclicer', 1.0, 4, 0x27E, 1, bytes(16)) + '\n'
        # unit是每一段的字节数（256 KiB）；开头读4段。下面的文件都约16段长（4 MiB），后面四段落在第4、8、12、15段。
        unit = asc_module._LAYOUT_PROBE_BYTES
        self.assertEqual(asc_module._LAYOUT_HEAD_BYTES, 4 * unit)
        per_unit = unit // len(classic)
        # CAN FD行只在文件末尾：末尾那一段找得到。
        tail = self.write('tail.asc', classic * (16 * per_unit) + fd * 3)
        self.assertEqual(detect_asc_layout(tail), 'sclicer-asc-v1')
        # CAN FD行从文件中间一直到末尾：1/2处那一段找得到。
        middle = self.write('middle.asc', classic * (7 * per_unit) + fd * (9 * unit // len(fd)))
        self.assertEqual(detect_asc_layout(middle), 'sclicer-asc-v1')
        # CAN FD行只有一条，在第6段里，各段都碰不到：认不出，按标准写法；读到这一行时报错，并说明该怎么写。
        before, after = 6 * per_unit + per_unit // 2, 9 * per_unit + per_unit // 2
        gap = self.write('gap.asc', classic * before + fd + classic * after)
        self.assertEqual(detect_asc_layout(gap), 'vector-asc-v1')
        with self.assertRaisesRegex(CANTextError, r'The ASC direction must be Rx or Tx\. .*sclicer-asc-v1'):
            self.records(gap, 'auto')
        self.assertEqual(len(self.records(gap, 'sclicer-asc-v1')), before + 1 + after)

    def test_reader_auto_matches_explicit_version(self):
        """auto读出的记录与显式写对版本读出的相同，记录里的parser_version是认出的版本。参数: 无。返回: None。异常: 断言失败。"""
        for layout, version in (('vector', 'vector-asc-v1'), ('sclicer', 'sclicer-asc-v1')):
            with self.subTest(layout=layout):
                path = self.write(layout + '.asc', body(layout))
                auto, explicit = self.records(path, 'auto'), self.records(path, version)
                self.assertEqual([identity(item) for item in auto], EXPECTED)
                self.assertEqual([identity(item) for item in explicit], EXPECTED)
                self.assertEqual({item.raw.parser_version if hasattr(item, 'raw') else item.parser_version for item in auto}, {version})
                self.assertEqual([(a.line_number, a.sequence, a.dlc_code) for a in auto], [(e.line_number, e.sequence, e.dlc_code) for e in explicit])
                resolved = resolved_asc_spec(ASCSpec(path, 'auto'))
                self.assertEqual((resolved.parser_version, resolved.path, resolved.encoding), (version, path, 'utf-8-sig'))
        # 不是auto的规格原样返回，不读文件。
        fixed = ASCSpec(self.root / 'missing.asc')
        self.assertIs(resolved_asc_spec(fixed), fixed)
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_explicit_version_stays_strict(self):
        """显式写了版本的仍严格按所写的读，不自动换写法。参数: 无。返回: None。异常: 断言失败。"""
        sclicer, vector = self.write('s.asc', body('sclicer')), self.write('v.asc', body('vector'))
        # 第4行是第一条CAN FD行（文件头2行、经典帧1行）。报错多一句说明：这一行是Sclicer写法，该怎么写。
        with self.assertRaisesRegex(CANTextError, r's\.asc:4: The ASC direction must be Rx or Tx\. This CAN FD line has the ID before the direction'):
            self.records(sclicer, 'vector-asc-v1')
        with self.assertRaises(CANTextError):
            self.records(vector, 'sclicer-asc-v1')
        # 方向写错、又不是Sclicer写法的行，报错文字与原来相同。
        bad = self.write('bad.asc', '0.1 CANFD 1 xx 123 0 0 8 8 00 01 02 03 04 05 06 07\n')
        with self.assertRaises(CANTextError) as caught:
            self.records(bad, 'auto')
        self.assertEqual(caught.exception.reason, 'The ASC direction must be Rx or Tx')
        # 同一个文件里混用两种写法不支持：按认出的第一种读，读到另一种的行时报错。
        mixed = self.write('mixed.asc', body('sclicer') + fd_line('vector', 0.2, 4, 0x27E, 1, bytes(16)) + '\n')
        with self.assertRaises(CANTextError):
            self.records(mixed, 'auto')

    def test_block_scanner_keeps_fast_path_for_standard_files(self):
        """auto认出是标准写法时仍整批处理；认出是Sclicer写法时改为按记录读（与显式写sclicer相同）。参数: 无。返回: None。异常: 断言失败。"""
        vector, sclicer = self.write('v.asc', body('vector')), self.write('s.asc', body('sclicer'))
        scanner = ASCFileScanner(ASCSpec(vector, 'auto'), self.budget)
        self.assertEqual(scanner.spec.parser_version, 'vector-asc-v1')
        with self.assertRaises(ASCLayoutUnsupported):
            ASCFileScanner(ASCSpec(sclicer, 'auto'), self.budget)
        # 读取器里按标准写法整块核对的读法只在认出标准写法时启用。
        with ASCRead(ASCSpec(vector, 'auto'), self.budget) as reader:
            self.assertTrue(reader._standard_fd)
        with ASCRead(ASCSpec(sclicer, 'auto'), self.budget) as reader:
            self.assertFalse(reader._standard_fd)

    def test_plan_default_is_auto_without_reading_files(self):
        """配置里不写reader.version时规格是auto，写了的照写；计划编译不打开ASC。参数: 无。返回: None。异常: 断言失败。"""
        # 文件不存在：能编译就说明编译时没有打开它。
        raw = {'config_version': 4, 'dataset': {'name': 'layout'}, 'sources': [{'paths': [str(self.root / 'not-there.asc')]}],
               'signals': [{'name': 'first', 'field': {'channel': 4, 'frame_id': '0x27E', 'bits': {'byte': 0}}, 'valid_for': '1s'}],
               'calculations': [{'name': 'top', 'operation': 'sample_maximum', 'expr': 'first'}]}
        with mock.patch.object(asc_module, 'detect_asc_layout', side_effect=AssertionError('compile must not read the file')):
            plan = AnalysisPlan.from_dict(raw)
            self.assertEqual(plan.sources[0].config.inputs[0].parser_version, 'auto')
            for version in ('auto', 'vector-asc-v1', 'sclicer-asc-v1'):
                raw['sources'][0]['reader'] = {'version': version}
                self.assertEqual(AnalysisPlan.from_dict(raw).sources[0].config.inputs[0].parser_version, version)

    def test_commands_read_sclicer_files_given_directly(self):
        """inspect、can convert、can compare、can decode直接给Sclicer写法的文件就能读，结果与同一组帧的标准写法文件相同。参数: 无。返回: None。异常: 断言失败。"""
        sclicer, vector = self.write('s.asc', body('sclicer')), self.write('v.asc', body('vector'))
        code, out, err = self.cli('inspect', sclicer)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('6 records: data frames 2, CAN FD 4', out)
        self.assertIn('channel 4 0x27E (FD): 2 frames', out)
        # 两种写法的文件逐帧相同。
        code, out, _ = self.cli('can', 'compare', sclicer, vector, '--no-report')
        self.assertEqual(code, 0)
        self.assertIn('identical', out.splitlines()[0])
        # 转成BLF：两种写法的文件转出的结果逐字节相同。两次各用自己的结果文件夹：同一个文件夹里两次转换落在同一时刻时，
        # 转换记录重名，第二次会报文件已存在（BUG-CONVERT-001；时钟刻度粗的机器上连续转换很小的文件会碰上，云端检查遇到过）。
        for name, source in (('s', sclicer), ('v', vector)):
            code, out, err = self.cli('can', 'convert', source, '--format', 'blf', '--name', name, '--output', self.root / ('blf-' + name), '--no-report')
            self.assertEqual(code, 0, out + err)
        self.assertEqual((self.root / 'blf-s/s.blf').read_bytes(), (self.root / 'blf-v/v.blf').read_bytes())
        # 转成ASC：Sclicer写法的CAN FD行按标准列宽重写，写出的文件与原文件逐帧相同。
        code, out, err = self.cli('can', 'convert', sclicer, '--format', 'asc', '--name', 's', '--output', self.root / 'asc', '--no-report')
        self.assertEqual(code, 0, out + err)
        self.assertIn(b' CANFD   4 Rx        27e ', (self.root / 'asc/s.asc').read_bytes())
        code, out, _ = self.cli('can', 'compare', sclicer, self.root / 'asc/s.asc', '--no-report')
        self.assertEqual((code, 'identical' in out.splitlines()[0]), (0, True))
        # 按字节定位解码导出：0x27E第0字节两帧的值是0xD0、0xE0。
        config = self.root / 'decode.yaml'
        config.write_text('sources:\n  - paths: s.asc\noutputs:\n  decoded_csv:\n    name: cells\n'
                          '    signals: [{name: first, channel: 4, frame_id: 0x27E, bits: {byte: 0}}]\n', encoding='utf-8')
        code, out, err = self.cli('can', 'decode', config, '--output', self.root / 'cells', '--no-report')
        self.assertEqual(code, 0, out + err)
        with (self.root / 'cells/cells.csv').open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        self.assertEqual([row[1] for row in rows[1:]], ['208', '224'])


if __name__ == '__main__':
    unittest.main()
