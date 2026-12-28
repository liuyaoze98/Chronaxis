"""FIX-EXPORT-01/D1：直接导出ASC部分的单元测试（按块找帧、原位改时间、整批写行）。

预期值来自原有实现：哪些行是一帧、每帧的时间与字段，对照原读取器ASCRead逐帧读出的结果；
改时间对照一个逐行的Python写法；整批写行对照原有导出的_asc_line。夹具只在临时目录生成。
按记录读（FIX-EXPORT-03/N3）：整批处理不认的写法（相对时间、十进制、其他解析版本）由ASCRecordScanner读，
读到中途才遇到的（另有触发块、超过9位小数的时间）由ASCFileScanner接着按记录读；交出的帧同样与原读取器逐帧相同，
日期参照中途改变时交回原路径。
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from chronaxis.legacy.records import LegacyRawFrame
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_asc import (ASCFileScanner, ASCLayoutUnsupported, ASCRecordScanner, build_asc_lines,
                                          rewrite_asc_lines, scan_asc_block)
from chronaxis.results.direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FLAG_BRS, FLAG_ESI, FLAG_REMOTE,
                                             FLAG_REMOTE_NO_DLC, FLAG_TX, FrameColumns, KIND_DATA, KIND_ERROR, KIND_FD,
                                             KIND_REMOTE)
from chronaxis.results.frame_exports import _asc_line, _asc_time
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.raw_can import CANTextError

HEAD = ['date Fri Jul 3 03:59:06.250 am 2026', 'base hex  timestamps absolute', 'internal events logged',
        '// version 10.0.1', 'Begin Triggerblock Fri Jul 3 03:59:06.250 am 2026', '   0.000000 Start of measurement']
# 各种行型：带统计尾的定列数据行、扩展帧发送、DLC大于8的经典帧、两种远程帧、状态事件、错误帧、空数据、
# 制表符开头的小写行、9位小数、CAN FD行。
BODY = ['   0.001000 2  23D             Rx   d 8 00 11 22 33 44 55 66 F7  Length = 234000 BitCount = 121 ID = 573',
        '   0.002000 1  18FF1234x       Tx   d 8 01 02 03 04 05 06 07 08',
        '   0.002500 1  100             Rx   d F 01 02 03 04 05 06 07 08',
        '   0.003000 1  100             Rx   r',
        '   0.003500 1  100             Rx   r 4',
        '   0.004000 CAN 1 Status:chip status error active',
        '   0.004500 1  ErrorFrame',
        '   0.005000 1  7FF             Rx   d 0',
        '\t0.006000 1  1             rx   d 1 aB',
        '   0.007000123 3  2             TX   d 2 00 01',
        '   0.008000 CANFD   1 Rx        300                                   1 0 9 12 00 01 02 03 04 05 06 07 08 09 0a 0b',
        '  12.500000 65536  0             Rx   d 3 ff 00 7f']
TAIL = ['End TriggerBlock']


def frame_kind(frame):
    """把原读取器的一帧归成直接导出的帧型。参数: frame为LegacyRawFrame。返回: KIND_*。异常: 无。"""
    if frame.is_error_frame:
        return KIND_ERROR
    return KIND_FD if frame.is_fd else KIND_REMOTE if frame.is_remote_frame else KIND_DATA


def reference_rewrite(line, value):
    """逐行的改时间写法，作为rewrite_asc_lines的对照。参数: line为含行尾的一行字节；value为新时间纳秒。
    返回: bytes。异常: 无。新时间右对齐写进“行首空白加原时间”占的位置，放不下就加宽；行尾统一成CR+LF。"""
    text = line.rstrip(b'\r\n')
    stripped = text.lstrip(b' \t')
    field = len(text) - len(stripped) + len(stripped.split()[0])
    return _asc_time(value).encode('ascii').rjust(field) + text[field:] + b'\r\n'


class DirectASCTests(unittest.TestCase):
    """扫描结果与原读取器逐帧一致；认不出的内容明确交回原路径；写出的字节与原有写法相同。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: I/O错误。"""
        self.temporary = TemporaryDirectory(prefix='direct-asc-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()

    def write(self, lines, *, newline='\r\n', final=True, name='a.asc', prefix=b''):
        """写一份ASC。参数: lines为各行文字；newline为行尾；final为最后一行是否带行尾；name为文件名；prefix为文件开头附加字节。
        返回: ASCSpec。异常: I/O错误。"""
        path = self.root / name
        path.write_bytes(prefix + newline.join(lines).encode('utf-8') + (newline.encode() if final else b''))
        return ASCSpec(path)

    def scan(self, spec, **options):
        """用直接导出的扫描器读全文件。参数: spec为ASCSpec；options传给ASCFileScanner。
        返回: (扫描器, 各帧行时间列表, 帧型列表, 各帧原行字节列表, 各帧时间字段宽度列表, 合并的FrameColumns或None)。异常: 扫描器的异常。"""
        scanner = ASCFileScanner(spec, self.budget, **options)
        stamps, kinds, lines, fields, columns = [], [], [], [], []
        for batch in scanner.batches():
            stamps += batch.stamp_ns.tolist()
            kinds += batch.kind.tolist()
            if batch.buffer is None:
                # 读到中途改为按记录读后交出的批没有原行的字节（FIX-EXPORT-03）。
                fields += [None] * len(batch)
                lines += [None] * len(batch)
            else:
                fields += batch.field.tolist()
                lines += [batch.buffer[int(a):int(a + b)].tobytes() for a, b in zip(batch.start, batch.length)]
            if batch.columns is not None:
                columns.append(batch.columns)
        return scanner, stamps, kinds, lines, fields, FrameColumns.concatenate(columns) if columns else None

    def assert_row(self, columns, index, record):
        """核对字段列里的一行与原读取器给出的一帧相同。参数: columns为FrameColumns；index为行号；record为RawCANRecord。返回: None。异常: 断言失败。

        数据帧、远程帧、CAN FD帧都在字段列里，字节数以外的数据列为0；CAN FD帧记DLC编码与BRS、ESI（MF4-01/E1）。错误帧保留原帧。"""
        frame, kept = record.frame, None if columns.special is None else columns.special[index]
        if frame.is_error_frame:
            self.assertEqual(kept, frame)
            return
        flags = (0 if frame.is_rx else FLAG_TX) | (FLAG_REMOTE if frame.is_remote_frame else 0) | 2 * frame.bitrate_switch | 4 * frame.error_state_indicator
        if frame.is_remote_frame and record.dlc_code is None:
            flags |= FLAG_REMOTE_NO_DLC
        self.assertIsNone(kept)
        self.assertEqual((int(columns.channel[index]), int(columns.identifier[index]), int(columns.flags[index]),
                          int(columns.dlc[index]), columns.data[index].tobytes()),
                         (frame.channel + 1, frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0),
                          flags, record.dlc_code if frame.is_fd else frame.dlc, bytes(frame.data).ljust(columns.data.shape[1], b'\x00')))

    def assert_same_as_reader(self, spec, source_lines, **options):
        """核对扫描结果与原读取器逐帧一致。参数: spec为ASCSpec；source_lines为文件各物理行的字节（不含行尾），按行号取用；
        options传给扫描器。返回: 帧数。异常: 断言失败。"""
        expected = list(ASCRead(spec, self.budget, retain_original=False, retain_source_time=True))
        scanner, stamps, kinds, lines, fields, columns = self.scan(spec, **options)
        self.assertEqual(len(stamps), len(expected))
        self.assertEqual(scanner.frames, len(expected))
        self.assertEqual([stamp + scanner.key_base for stamp in stamps], [record.time_ns for record in expected])
        self.assertEqual(scanner.analysis_ns(np.array(stamps, dtype=np.int64)).tolist(), [record.time_ns for record in expected])
        self.assertEqual([stamp + scanner.out_base for stamp in stamps], [record.source_time_ns for record in expected])
        self.assertEqual(kinds, [frame_kind(record.frame) for record in expected])
        if expected:
            self.assertFalse(scanner.empty)
            self.assertEqual(scanner.anchor_ns, expected[0].clock_anchor_ns)
        for index, record in enumerate(expected):
            original = source_lines[record.line_number - 1]
            self.assertEqual(lines[index].rstrip(b'\r\n'), original)
            self.assertTrue(lines[index].endswith(b'\n'))
            stripped = original.lstrip(b' \t')
            self.assertEqual(fields[index], len(original) - len(stripped) + len(stripped.split()[0]))
            if columns is not None:
                self.assert_row(columns, index, record)
        self.assertEqual(self.budget.ram_bytes, 0)
        return len(expected)

    def test_every_line_kind_matches_reader_at_any_block_size(self):
        """各种行型、各种块大小下，帧的个数、时间、帧型、原行与字段都与原读取器相同。参数: 无。返回: None。异常: 断言失败。

        块大小取默认、64字节（几乎每行一块）和200字节，结果不随块的切法变化。
        """
        lines = HEAD + BODY + TAIL
        spec = self.write(lines)
        raw = [line.encode('utf-8') for line in lines]
        for columns in (False, True):
            for block in (4 * 1024 * 1024, 64, 200):
                count = self.assert_same_as_reader(spec, raw, want_columns=columns, block_bytes=block)
                self.assertEqual(count, 11)
        # 用线程池同时处理几块，交出的次序与内容不变。
        with ThreadPoolExecutor(3) as pool:
            for block in (64, 200):
                self.assertEqual(self.assert_same_as_reader(spec, raw, want_columns=True, block_bytes=block, pool=pool), 11)
        scanner = ASCFileScanner(spec, self.budget)
        self.assertEqual((scanner.first_key, scanner.first_line), (1000000, len(HEAD) + 1))

    def test_line_endings_final_line_and_byte_order_mark(self):
        """只有LF的行尾、最后一行没有行尾、文件带字节序标记时结果不变。参数: 无。返回: None。异常: 断言失败。"""
        lines = HEAD + BODY
        raw = [line.encode('utf-8') for line in lines]
        for newline, final, prefix in (('\n', True, b''), ('\r\n', False, b''), ('\n', False, b'\xef\xbb\xbf')):
            spec = self.write(lines, newline=newline, final=final, prefix=prefix)
            self.assertEqual(self.assert_same_as_reader(spec, raw, block_bytes=128), 11)
        # 最后一行没有行尾时，扫描器给它补上CR+LF，写出时就是完整的一行。
        _, _, _, got, _, _ = self.scan(self.write(lines, final=False))
        self.assertEqual(got[-1], raw[-1] + b'\r\n')

    def test_many_plain_lines_with_statistics_tail(self):
        """大量普通数据行（一半带统计尾）整批处理，与原读取器逐帧相同。参数: 无。返回: None。异常: 断言失败。"""
        random = np.random.default_rng(3)
        body = []
        for index in range(6000):
            size = int(random.integers(0, 9))
            code = size if size < 8 or index % 5 else int(random.integers(8, 16))
            identifier = int(random.integers(0, 0x800)) if index % 3 else int(random.integers(0, 0x20000000))
            data = ' '.join(f'{int(value):02X}' for value in random.integers(0, 256, min(code, 8)))
            line = (f'{index * 0.000731:11.6f} {index % 4 + 1}  {identifier:X}{"x" if index % 3 == 0 else ""}'.ljust(30)
                    + f'{"Tx" if index % 7 == 0 else "Rx"}   d {code:X} {data}')
            if index % 2:
                line = line.rstrip() + f'  Length = {index * 10} BitCount = {index % 130} ID = {identifier}'
            body.append(line.rstrip())
        lines = HEAD + body + TAIL
        spec = self.write(lines)
        raw = [line.encode('utf-8') for line in lines]
        self.assertEqual(self.assert_same_as_reader(spec, raw, want_columns=True), 6000)
        self.assertEqual(self.assert_same_as_reader(spec, raw, want_columns=True, block_bytes=5000), 6000)
        # 这些行都应当整批通过，不落到逐行解释。
        block = scan_asc_block(('\r\n'.join(body) + '\r\n').encode(), True)
        self.assertEqual(block.fast_index.size, 6000)
        self.assertEqual(block.slow_index.size, 0)

    def test_batch_check_never_accepts_what_reader_would_refuse(self):
        """写法有偏差的数据行不整批接受，一律逐行交给原读取器判断。参数: 无。返回: None。异常: 断言失败。

        每行只有一处偏差：数据字节不够、多一个字节、ID超出11位、通道为0、方向写错、DLC不是十六进制、
        时间小数超过9位、时间带正号、统计尾不完整、统计尾ID不符、含制表符、含非ASCII字符。
        """
        good = '   0.001000 1  123             Rx   d 2 0A 0B'
        variants = ['   0.001000 1  123             Rx   d 2 0A', '   0.001000 1  123             Rx   d 2 0A 0B 0C',
                    '   0.001000 1  800             Rx   d 2 0A 0B', '   0.001000 0  123             Rx   d 2 0A 0B',
                    '   0.001000 1  123             rX   d 2 0A 0B', '   0.001000 1  123             Rx   d G 0A 0B',
                    '   0.0010000000 1  123             Rx   d 2 0A 0B', '  +0.001000 1  123             Rx   d 2 0A 0B',
                    '   0.001000 1  123             Rx   d 2 0A 0B  Length = 1 BitCount = 2',
                    '   0.001000 1  123             Rx   d 2 0A 0B  Length = 1 BitCount = 2 ID = 292',
                    '   0.001000 1  123             Rx   d 2 0A\t0B', '   0.001000 1  123             Rx   d 2 0A 0B é',
                    '   0.001000 1  1234567890x     Rx   d 2 0A 0B', '   0.001000 1  123             Rx   D 2 0A 0B',
                    '   0.001000 1  123             Rx   d 2 0A 0', '   .001000 1  123             Rx   d 2 0A 0B',
                    '   1. 1  123             Rx   d 2 0A 0B', '   0.001000 70000  123             Rx   d 2 0A 0B']
        block = scan_asc_block(('\r\n'.join([good] + variants + [good]) + '\r\n').encode('utf-8'), True)
        self.assertEqual(block.fast_index.tolist(), [0, len(variants) + 1])
        self.assertEqual(block.slow_index.tolist(), list(range(1, len(variants) + 1)))
        self.assertEqual(block.fast_stamp.tolist(), [1000000, 1000000])
        self.assertEqual(block.fast_field.tolist(), [11, 11])
        # 整个文件的结论跟随原读取器：它报错就交回原路径；它接受时逐帧相同。时间文字超出整数纳秒能精确表示的写法
        # （小数多于9位）整批处理不认，从这一块起改为按记录读，帧仍与原读取器相同（FIX-EXPORT-03）。
        for variant in variants:
            lines = HEAD + [good, variant] + TAIL
            spec = self.write(lines)
            try:
                list(ASCRead(spec, self.budget, retain_original=False, retain_source_time=True))
            except ValueError:
                with self.assertRaises(DirectExportUnsupported, msg=variant):
                    self.scan(spec)
            else:
                if variant.split()[0] == '0.0010000000':
                    self.assert_frames_like_reader(ASCFileScanner(spec, self.budget, want_columns=True), spec)
                else:
                    self.assert_same_as_reader(spec, [line.encode('utf-8') for line in lines])
            self.assertEqual(self.budget.ram_bytes, 0)

    def assert_frames_like_reader(self, scanner, spec, ranges=None):
        """核对扫描器交出的帧（可以含按记录读的批）与原读取器逐帧相同：分析时间、导出时钟、帧型、字段、物理行号。
        参数: scanner为带帧字段的ASCFileScanner或ASCRecordScanner；spec为同一文件的ASCSpec；ranges为None时核对全部帧，
            否则只要求这些(起点, 终点)分析时间范围内的帧都在、且交出的每一帧都与原读取器的那一帧相同。
        返回: 交出的帧数。异常: 断言失败。"""
        expected = list(ASCRead(spec, self.budget, retain_original=False, retain_source_time=True))
        by_line = {record.line_number: record for record in expected}
        got = []
        for batch in (scanner.batches() if ranges is None else scanner.batches(ranges)):
            for index in range(len(batch)):
                got.append((scanner.frame_line(batch, index, 0), int(batch.stamp_ns[index]), int(batch.kind[index]), batch.columns, index))
        self.assertEqual(scanner.frames, len(got))
        lines = [line for line, *_ in got]
        if ranges is None:
            self.assertEqual(lines, [record.line_number for record in expected])
        else:
            self.assertEqual(lines, sorted(lines))
            inside = [record.line_number for record in expected if any(low <= record.time_ns < high for low, high in ranges)]
            self.assertLessEqual(set(inside), set(lines))
        for line, stamp, kind, columns, index in got:
            record = by_line[line]
            frame = record.frame
            self.assertEqual((stamp + scanner.key_base, stamp + scanner.out_base, kind),
                             (record.time_ns, record.source_time_ns, frame_kind(frame)))
            self.assert_row(columns, index, record)
        if expected:
            self.assertEqual((scanner.anchor_ns, scanner.empty), (expected[0].clock_anchor_ns, False))
        self.assertEqual(self.budget.ram_bytes, 0)
        return len(got)

    def test_layouts_read_record_by_record(self):
        """相对时间、十进制、统计尾专用与Sclicer解析版本：ASCFileScanner不认（ASCLayoutUnsupported），ASCRecordScanner逐条读出的帧
        与原读取器相同（FIX-EXPORT-03/N3）。参数: 无。返回: None。异常: 断言失败。"""
        relative = ['date Fri Jul 3 03:59:06.250 am 2026', 'base hex  timestamps relative', 'internal events logged',
                    '   0.001000 1  123             Rx   d 2 0A 0B', '   0.500000 1  ErrorFrame', '   0.250000 2  1FFx            Tx   d 1 05',
                    '   0.000001 1  100             Rx   r 2']
        decimal = ['date Fri Jul 3 03:59:06.250 am 2026', 'base dec  timestamps absolute',
                   '   0.001000 1  291             Rx   d 2 10 11', '   0.002000 2  419364864x      Tx   d 3 0 255 7']
        cases = [(self.write(relative, name='relative.asc'), 4), (self.write(decimal, name='decimal.asc'), 2)]
        plain = self.write(HEAD + BODY[:10] + TAIL, name='plain.asc')
        for version in ('vector-asc-statistics-v1', 'sclicer-asc-v1'):
            # BODY前10行里有一行状态事件，不是帧。
            cases.append((ASCSpec(plain.path, parser_version=version), 9))
        for spec, count in cases:
            with self.subTest(name=spec.path.name, version=spec.parser_version):
                with self.assertRaises(ASCLayoutUnsupported):
                    ASCFileScanner(spec, self.budget)
                scanner = ASCRecordScanner(spec, self.budget)
                with ASCRead(spec, self.budget, retain_original=False) as reader:
                    self.assertEqual(scanner.first_line, next(reader).line_number)
                self.assertEqual(self.assert_frames_like_reader(scanner, spec), count)
        empty = ASCRecordScanner(self.write(['base dec  timestamps absolute'], name='empty.asc'), self.budget)
        self.assertTrue(empty.empty)

    def test_switch_to_records_in_the_middle(self):
        """读到中途才遇到整批处理不认的写法（第二个触发块按“距测量开始”解释、超过9位小数的时间）：从那一块起按记录读，
        之前整批交出的帧不重复，全部帧与原读取器相同；按范围读时也一样（FIX-EXPORT-03/N3）。参数: 无。返回: None。异常: 断言失败。

        第二个触发块的日期是测量开始后0.020秒，块内第一行写0.021秒：按“距测量开始”解释时离块开始0.001秒，
        比“本块重新计时”（0.021秒）更近，原读取器取前者，日期参照不变。
        """
        data = '   {:.6f} 1  123             Rx   d 2 0A 0B'
        body = [data.format(index * 0.001 + 0.001) for index in range(40)]
        cases = [body[:20] + ['End TriggerBlock', 'Begin Triggerblock Fri Jul 3 03:59:06.270 am 2026'] + body[20:],
                 body[:25] + ['   0.0250000001 1  123             Rx   d 2 0A 0B'] + body[25:]]
        for number, middle in enumerate(cases):
            spec = self.write(HEAD + middle + TAIL, name=f'middle{number}.asc')
            with ThreadPoolExecutor(3) as pool:
                for options in (dict(block_bytes=200), dict(block_bytes=200, pool=pool), dict()):
                    with self.subTest(case=number, options=sorted(options)):
                        scanner = ASCFileScanner(spec, self.budget, want_columns=True, **options)
                        self.assertEqual(self.assert_frames_like_reader(scanner, spec), len(body) + number)
            with self.subTest(case=number, ranges=True):
                ranges = [(5_000_000, 8_000_000), (30_000_000, 33_000_000)]
                scanner = ASCFileScanner(spec, self.budget, want_columns=True, block_bytes=200)
                self.assert_frames_like_reader(scanner, spec, ranges)

    def test_changing_reference_goes_back_to_existing_path(self):
        """按记录读时日期参照中途改变（第二个触发块按“本块重新计时”解释）、认不出的行：交回原路径。参数: 无。返回: None。异常: 断言失败。"""
        data = '   0.001000 1  123             Rx   d 2 0A 0B'
        restart = HEAD + [data, 'End TriggerBlock', 'Begin Triggerblock Fri Jul 3 05:00:00.000 am 2026', data]
        with self.assertRaises(DirectExportUnsupported):
            self.scan(self.write(restart, name='restart.asc'))
        self.assertEqual(self.budget.ram_bytes, 0)
        relative = ['date Fri Jul 3 03:59:06.250 am 2026', 'base hex  timestamps relative', 'Begin Triggerblock Fri Jul 3 03:59:06.250 am 2026',
                    data, 'End TriggerBlock', 'Begin Triggerblock Fri Jul 3 05:00:00.000 am 2026', data]
        scanner = ASCRecordScanner(self.write(relative, name='relative.asc'), self.budget)
        with self.assertRaises(DirectExportUnsupported):
            list(scanner.batches())
        self.assertEqual(self.budget.ram_bytes, 0)
        for lines in (HEAD + [data, 'this line is not ASC'], HEAD + [data, '   0.002000 1  123             Rx   x 2 0A 0B']):
            with self.assertRaises(DirectExportUnsupported, msg=lines[-1]):
                self.scan(self.write(lines))
            self.assertEqual(self.budget.ram_bytes, 0)

    def test_time_going_backwards_reports_line(self):
        """文件内时间回退直接报错并指出行号，文字与原读取器相同。参数: 无。返回: None。异常: 断言失败。

        回退的一行是整批通过的普通数据行，或是逐行解释的事件行，两种都能查出；跨块时也一样。
        """
        data = '   {} 1  123             Rx   d 2 0A 0B'
        for late in (data.format('0.002999'), '   0.002999 1  ErrorFrame'):
            lines = HEAD + [data.format('0.001000'), data.format('0.003000'), late, data.format('0.004000')]
            spec = self.write(lines)
            with self.assertRaises(CANTextError) as reader_error:
                list(ASCRead(spec, self.budget, retain_original=False, retain_source_time=True))
            for block in (4 * 1024 * 1024, 48):
                with self.assertRaises(CANTextError) as caught:
                    self.scan(spec, block_bytes=block)
                self.assertEqual((caught.exception.line_number, caught.exception.reason), (9, 'Time goes backwards in the ASC source'))
                self.assertEqual(str(caught.exception), str(reader_error.exception))
                self.assertEqual(self.budget.ram_bytes, 0)

    def test_files_without_frames(self):
        """空文件、只有文件头的文件没有帧，也不报错。参数: 无。返回: None。异常: 断言失败。"""
        for lines in ([], HEAD[:3], HEAD + TAIL):
            spec = self.write(lines, final=bool(lines))
            scanner, stamps, _, _, _, _ = self.scan(spec)
            self.assertTrue(scanner.empty)
            self.assertEqual(stamps, [])
            self.assertEqual(self.budget.ram_bytes, 0)

    def test_cancel_is_checked_between_blocks(self):
        """取消回调每块调用一次，它抛出的异常原样传出并归还预约的内存。参数: 无。返回: None。异常: 断言失败。"""
        spec = self.write(HEAD + BODY + TAIL)
        calls = []

        def cancel():
            """第三次调用时取消。参数: 无。返回: None。异常: KeyboardInterrupt。"""
            calls.append(1)
            if len(calls) == 3:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.scan(spec, block_bytes=64, check_cancel=cancel)
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_rewrite_changes_only_the_time_field(self):
        """改时间后的行与逐行写法逐字节相同：时间右对齐、放不下时加宽、行尾统一CR+LF，其余字节不动。参数: 无。返回: None。异常: 断言失败。"""
        lines = HEAD + BODY + TAIL
        for newline in ('\r\n', '\n'):
            spec = self.write(lines, newline=newline)
            scanner = ASCFileScanner(spec, self.budget)
            for shift in (0, 5000000000, 12345000000007, 99999999000000000):
                expected, result = b'', b''
                for batch in scanner.batches():
                    value = batch.stamp_ns + shift
                    rows, position, length = rewrite_asc_lines(batch.buffer, batch.start, batch.length, batch.field, value)
                    self.assertEqual(int(length.sum()), rows.size)
                    self.assertEqual(position.tolist(), (np.cumsum(length) - length).tolist())
                    result += rows.tobytes()
                    for a, b, stamp in zip(batch.start.tolist(), batch.length.tolist(), value.tolist()):
                        expected += reference_rewrite(batch.buffer[a:a + b].tobytes(), stamp)
                self.assertEqual(result, expected)
        # 同一批可以取其中几行、换个先后、重复取，来源缓冲不被改动。
        batch = next(iter(ASCFileScanner(spec, self.budget).batches()))
        before = batch.buffer.tobytes()
        order = np.array([4, 0, 4, 2])
        value = np.array([10**9, 2 * 10**9, 3 * 10**9 + 1, 4 * 10**9], dtype=np.int64)
        rows, _, _ = rewrite_asc_lines(batch.buffer, batch.start[order], batch.length[order], batch.field[order], value)
        expected = b''.join(reference_rewrite(batch.buffer[int(batch.start[i]):int(batch.start[i] + batch.length[i])].tobytes(), int(v))
                            for i, v in zip(order, value))
        self.assertEqual(rows.tobytes(), expected)
        self.assertEqual(batch.buffer.tobytes(), before)

    def test_built_lines_equal_existing_export(self):
        """由帧字段整批写出的行与原有导出逐字节相同。参数: 无。返回: None。异常: 断言失败。

        随机取标准帧与扩展帧、收与发、DLC 0到15、6位与9位小数的时间、1位到10位的整数秒，并夹入带DLC与不带DLC的远程帧。
        """
        random = np.random.default_rng(11)
        count = 4000
        extended = random.integers(0, 2, count).astype(bool)
        identifier = np.where(extended, random.integers(0, 0x20000000, count), random.integers(0, 0x800, count))
        identifier[:4] = [0, 0x7ff, 0x1fffffff, 0x10]
        extended[:4] = [False, False, True, True]
        remote = random.integers(0, 40, count) == 0
        code = np.where(remote, random.integers(0, 9, count), random.integers(0, 16, count))
        nodlc = remote & (random.integers(0, 2, count) == 0)
        transmit = random.integers(0, 2, count).astype(bool)
        channel = random.integers(1, 65537, count)
        data = random.integers(0, 256, (count, 8)).astype(np.uint8)
        data[np.arange(8) >= np.minimum(code, 8)[:, None]] = 0
        data[remote] = 0
        line_ns = np.sort(random.integers(0, 10**13, count)) * np.where(random.integers(0, 2, count), 1000, 1)
        line_ns[:3] = [0, 999999000, 1]
        line_ns[-1] = 9223372036 * 10**9 + 123456789
        flags = (np.where(transmit, FLAG_TX, 0) | np.where(remote, FLAG_REMOTE, 0) | np.where(nodlc, FLAG_REMOTE_NO_DLC, 0)).astype(np.uint8)
        columns = FrameColumns(channel.astype(np.uint32), (identifier | np.where(extended, EXTENDED_BIT, 0)).astype(np.uint32), flags,
                               np.where(nodlc, 0, code).astype(np.uint8), data)
        kind = np.where(remote, KIND_REMOTE, KIND_DATA).astype(np.uint8)
        expected = b''
        for index in range(count):
            size = 0 if remote[index] else min(int(code[index]), 8)
            frame = LegacyRawFrame(timestamp=0.0, arbitration_id=int(identifier[index]), is_extended_id=bool(extended[index]),
                                   is_remote_frame=bool(remote[index]), is_error_frame=False, channel=int(channel[index]) - 1,
                                   dlc=int(columns.dlc[index]), data=data[index, :size].tobytes(), is_fd=False,
                                   is_rx=not transmit[index], bitrate_switch=False, error_state_indicator=False)
            expected += _asc_line(SimpleNamespace(frame=frame, remote_dlc_known=not nodlc[index]), int(line_ns[index]))[0]
        lines, length, limited = build_asc_lines(columns, kind, line_ns)
        self.assertEqual(lines.tobytes(), expected)
        # 各行长度逐行相符（多个文件的帧交错时要按它搬行）；这些帧写成文本不丢字段。
        self.assertEqual(length.tolist(), [len(line) + 2 for line in expected.split(b'\r\n')[:-1]])
        self.assertEqual(limited, 0)
        # 没有远程帧时不走插入的分支；空批得到空数组。
        plain = np.flatnonzero(~remote)
        self.assertEqual(build_asc_lines(columns.take(plain), kind[plain], line_ns[plain])[0].tobytes(),
                         b''.join(expected.split(b'\r\n')[index] + b'\r\n' for index in plain.tolist()))
        self.assertEqual(build_asc_lines(FrameColumns.empty(0), kind[:0], line_ns[:0])[0].size, 0)

    def test_built_lines_write_special_frames_like_existing_export(self):
        """错误帧、远程帧与CAN FD帧夹在普通帧之间时，写法与先后都和原有导出逐帧写的相同。参数: 无。返回: None。异常: 断言失败。

        原帧取自一份含各种行型的ASC（经原读取器读出）；期望值是原有导出逐帧写出的结果，丢字段的帧数也相同。
        """
        spec = self.write(HEAD + BODY + TAIL)
        expected = list(ASCRead(spec, self.budget, retain_original=False, retain_source_time=True))
        _, stamps, kinds, _, _, columns = self.scan(spec, want_columns=True)
        line_ns = np.array(stamps, dtype=np.int64) * 3 + 1
        wanted, losses = b'', 0
        for record, value in zip(expected, line_ns.tolist()):
            text, lost = _asc_line(SimpleNamespace(frame=record.frame, remote_dlc_known=record.dlc_code is not None
                                                   or not record.frame.is_remote_frame), value)
            wanted += text
            losses += bool(lost)
        lines, length, limited = build_asc_lines(columns, np.array(kinds, dtype=np.uint8), line_ns)
        self.assertEqual(lines.tobytes(), wanted)
        self.assertEqual(int(length.sum()), len(wanted))
        self.assertEqual(limited, losses)
        self.assertEqual(sorted(set(kinds)), [KIND_DATA, KIND_REMOTE, KIND_ERROR, KIND_FD])

    def test_fd_lines_use_the_column_layout_canoe_reads(self):
        """程序生成的CAN FD数据行按CANoe的列宽写，并带规范的8个附加字段（BUG-ASC-005）。参数: 无。返回: None。异常: 断言失败。

        依据: 前三行逐字取自用户2026-12-23在CANoe里打开、信号有数据的样本（`10_fixed_columns_zero_values_lowercase.asc`）：
        时间右对齐11列，通道右对齐3列，方向后3个空格，ID右对齐8列，两个空格加名称一栏32个空格，字节数右对齐2列；
        附加字段依次是持续时间、位数、Flags、CRC与4个位时序，程序不知道的量写0，Flags为0x1000（CAN FD帧）加0x2000（BRS）、0x4000（ESI）。
        单空格的旧写法CANoe读不出这些帧。后四行按同一规则手写：发送的扩展帧、ESI、9位小数的时间、四位数通道与没有数据的帧。
        整批写出（build_asc_lines）与逐帧写出（_asc_line）都要得到这些行，并能被本程序与python-can读回。
        """
        name, tail = ' ' * 35, '        0    0     %s 0        0        0        0        0\r\n'
        cells = bytes([0xe4, 0x0c] + [0] * 20 + [0x48, 0x0d])
        cases = [(10_000_000, 1, 0x400, FLAG_BRS, cells, '   0.010000 CANFD   1 Rx        400' + name + '1 0 c 24 ' + cells.hex(' ') + tail % '3000'),
                 (20_000_000, 1, 0x401, 0, bytes(range(8)), '   0.020000 CANFD   1 Rx        401' + name + '0 0 8  8 00 01 02 03 04 05 06 07' + tail % '1000'),
                 (30_000_000, 2, 0x402, FLAG_BRS, bytes(range(64)), '   0.030000 CANFD   2 Rx        402' + name + '1 0 f 64 ' + bytes(range(64)).hex(' ') + tail % '3000'),
                 (1000, 1, 0x18FF1234 | EXTENDED_BIT, FLAG_TX | FLAG_BRS, b'\xab\xcd', '   0.000001 CANFD   1 Tx   18ff1234x' + name + '1 0 2  2 ab cd' + tail % '3000'),
                 (12_345_000_000_000, 12, 0x7, FLAG_ESI, b'\x01', '12345.000000 CANFD  12 Rx          7' + name + '0 1 1  1 01' + tail % '5000'),
                 (1_500_000_001, 1234, 0x1ABCDEF | EXTENDED_BIT, FLAG_BRS | FLAG_ESI, bytes(12), '1.500000001 CANFD 1234 Rx   1abcdefx' + name + '1 1 9 12 ' + bytes(12).hex(' ') + tail % '7000'),
                 (2_000_000_000, 1, 0x123, 0, b'', '   2.000000 CANFD   1 Rx        123' + name + '0 0 0  0' + tail % '1000')]
        sizes = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64]
        data = np.zeros((len(cases), 64), np.uint8)
        for row, case in enumerate(cases):
            data[row, :len(case[4])] = np.frombuffer(case[4], np.uint8)
        columns = FrameColumns(np.array([c[1] for c in cases], np.uint32), np.array([c[2] for c in cases], np.uint32), np.array([c[3] for c in cases], np.uint8),
                               np.array([sizes.index(len(c[4])) for c in cases], np.uint8), data)
        wanted = [c[5].encode('ascii') for c in cases]
        lines, length, limited = build_asc_lines(columns, np.full(len(cases), KIND_FD, np.uint8), np.array([c[0] for c in cases], np.int64))
        self.assertEqual(lines.tobytes().split(b'\n'), b''.join(wanted).split(b'\n'))
        self.assertEqual((length.tolist(), limited), ([len(text) for text in wanted], 0))
        import can
        for (stamp, channel, identifier, flags, payload, _), text in zip(cases, wanted):
            frame = can.Message(arbitration_id=identifier & 0x1fffffff, is_extended_id=bool(identifier & EXTENDED_BIT), channel=channel - 1, is_rx=not flags & FLAG_TX,
                                is_fd=True, bitrate_switch=bool(flags & FLAG_BRS), error_state_indicator=bool(flags & FLAG_ESI), dlc=len(payload), data=payload)
            self.assertEqual(_asc_line(SimpleNamespace(frame=frame, remote_dlc_known=True), stamp), (text, ()))
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'fd.asc'
            # 读回时各行要按时间先后排。
            order = sorted(range(len(cases)), key=lambda row: cases[row][0])
            path.write_bytes(b'base hex  timestamps absolute\r\nno internal events logged\r\n' + b''.join(wanted[row] for row in order))
            budget = ResourceBudget()
            with ASCRead(ASCSpec(path), budget) as reader:
                back = [(r.time_ns, r.frame.channel + 1, r.frame.arbitration_id, r.frame.is_extended_id, r.frame.is_rx, r.frame.is_fd, r.frame.bitrate_switch,
                         r.frame.error_state_indicator, bytes(r.frame.data)) for r in reader]
            other = [(round(m.timestamp * 10 ** 9), m.channel + 1, m.arbitration_id, m.is_extended_id, m.is_rx, m.is_fd, m.bitrate_switch, m.error_state_indicator, bytes(m.data))
                     for m in can.ASCReader(str(path))]
        expected = [(c[0], c[1], c[2] & 0x1fffffff, bool(c[2] & EXTENDED_BIT), not c[3] & FLAG_TX, True, bool(c[3] & FLAG_BRS), bool(c[3] & FLAG_ESI), c[4])
                    for c in (cases[row] for row in order)]
        self.assertEqual(back, expected)
        self.assertEqual([item[1:] for item in other], [item[1:] for item in expected])
        self.assertEqual(budget.ram_bytes, 0)

    def test_built_lines_refuse_what_existing_export_refuses(self):
        """没有原帧可用的错误帧和原有导出不接受的字段不整批写，交回原路径。参数: 无。返回: None。异常: 断言失败。"""
        def one(**changes):
            """建立只有一帧的输入并可改其中一项。参数: changes为要覆盖的项。返回: (FrameColumns, kind, line_ns)。异常: 无。"""
            values = dict(channel=1, identifier=0x123, flags=0, dlc=2, kind=KIND_DATA, line_ns=1000)
            values.update(changes)
            columns = FrameColumns(np.array([values['channel']], np.uint32), np.array([values['identifier']], np.uint32),
                                   np.array([values['flags']], np.uint8), np.array([values['dlc']], np.uint8), np.zeros((1, 8), np.uint8))
            return columns, np.array([values['kind']], np.uint8), np.array([values['line_ns']], np.int64)

        self.assertEqual(build_asc_lines(*one())[0].tobytes(), b'0.000001 1 123 Rx d 2 00 00\r\n')
        self.assertEqual(build_asc_lines(*one(kind=KIND_FD, flags=3, identifier=0x80000123))[0].tobytes(), (b'   0.000001 CANFD   1 Tx       123x' + b' ' * 35 + b'1 0 2  2 00 00        0    0     3000 0        0        0        0        0\r\n'))
        for changes in (dict(kind=KIND_ERROR), dict(kind=KIND_FD, dlc=16), dict(kind=KIND_FD, identifier=0x800), dict(kind=KIND_FD, channel=0), dict(channel=0), dict(channel=65537), dict(identifier=0x800),
                        dict(dlc=16), dict(kind=KIND_REMOTE, flags=FLAG_REMOTE, dlc=9), dict(line_ns=-1)):
            with self.assertRaises(DirectExportUnsupported, msg=str(changes)):
                build_asc_lines(*one(**changes))


if __name__ == '__main__':
    unittest.main()
