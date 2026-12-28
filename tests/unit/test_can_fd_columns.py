"""CAN FD帧整批读写与逐帧处理的对照（MF4-01/E1）。

2026-12-22 | [school] liuyaoze。输入由can_fd_case按格式手写。被测的是整批处理：BLF、ASC一块里的CAN FD帧直接读成字段列，
按字段列整批写出、比对、解码。对照的一方是逐帧处理：原读取器逐帧给出的帧、原有导出逐帧写出的字节。
"""

from collections import Counter
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import json
import random
import unittest

import numpy as np

import can_fd_case as case
from chronaxis.can_compare import compare_can_files, json_summary
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.results import direct_blf
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_asc import build_asc_lines, scan_asc_block
from chronaxis.results.direct_blf import BLFFileScanner, build_blf_objects
from chronaxis.results.direct_frames import EXTENDED_BIT, FLAG_BRS, FLAG_ESI, FLAG_TX, KIND_ERROR, KIND_FD, FrameColumns, frame_rows
from chronaxis.results.frame_exports import _asc_line
from chronaxis.sources import asc as asc_module
from chronaxis.sources.asc import ASCRead, ASCSpec, _repository_frame
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.mdf import MDFRead, MDFSpec

DBC = '''VERSION ""
BS_:
BU_: ECU
BO_ 512 Wide: 8 ECU
 SG_ W0 : 0|16@1+ (0.5,0) [0|0] "A" ECU
'''


def fields(columns: FrameColumns, kind: np.ndarray, row: int) -> tuple:
    """把字段列的一行写成可以比较的元组，CAN FD帧放在列里还是保留原帧都写成同一种样子。

    参数: columns为字段列；kind为帧型；row为行号。返回: (帧型, 通道（从1起）, 带扩展标志的ID, 标志, DLC编码；CAN FD帧为字节数, 数据)。异常: 无。"""
    kept = None if columns.special is None else columns.special[row]
    if kept is not None:
        flags = FLAG_TX * (not kept.is_rx) | FLAG_BRS * bool(kept.bitrate_switch) | FLAG_ESI * bool(kept.error_state_indicator)
        return int(kind[row]), kept.channel + 1, kept.arbitration_id | (EXTENDED_BIT if kept.is_extended_id else 0), flags, kept.dlc, bytes(kept.data)
    code, size = int(columns.dlc[row]), int(columns.sizes(kind)[row])
    return (int(kind[row]), int(columns.channel[row]), int(columns.identifier[row]), int(columns.flags[row]), size if kind[row] == KIND_FD else code,
            columns.data[row, :size].tobytes() if not columns.data[row, max(size, 8):].any() else 'CAN FD帧数据之外不为0')


class FDColumnTests(unittest.TestCase):
    """整批处理与逐帧处理逐项相同。"""

    def setUp(self) -> None:
        """建立临时目录与资源账本。参数: 无。返回: None。异常: I/O错误。"""
        temporary = TemporaryDirectory(prefix='fd-')
        self.addCleanup(temporary.cleanup)
        self.root, self.budget = Path(temporary.name), ResourceBudget()

    def assert_rows(self, seen: list, wanted: list) -> None:
        """两份逐帧结果相同；不同时只报第一处不同的那一帧（整份列表交给assertEqual的话，排出差异要好几分钟）。
        参数: seen为被测结果；wanted为预期。返回: None。异常: 断言失败。"""
        for index, (one, other) in enumerate(zip(seen, wanted)):
            if one != other:
                self.assertEqual(one, other, f'第{index}帧')
        self.assertEqual(len(seen), len(wanted))

    def scan_blf(self, path: Path) -> tuple:
        """用直接导出的扫描器读一个BLF。参数: path为文件。返回: (时间, 帧型, FrameColumns)。异常: 读取错误。"""
        batches = list(BLFFileScanner(BLFSpec(path), self.budget, want_columns=True).batches())
        return (np.concatenate([item.stamp_ns for item in batches]), np.concatenate([item.kind for item in batches]),
                FrameColumns.concatenate([item.columns for item in batches]))

    def test_blf_objects_match_reader(self) -> None:
        """长短不一的CAN FD对象、不规整的对象、放在CAN FD对象里的经典帧、两种对象头，跨容器切开：每一帧与原读取器逐帧读出的相同。

        规整的帧都在字段列里，只有错误帧与不规整的CAN FD帧保留原帧。参数: 无。返回: None。异常: 断言失败。"""
        for irregular, box in ((False, 8000), (True, 8000), (False, 777), (True, 131072)):
            with self.subTest(irregular=irregular, box=box):
                path = case.write_blf(self.root / f'{irregular}-{box}.blf', case.mixed_objects(3, 1200, irregular=irregular), box=box)
                expected = [record.frame for record in BLFRead(BLFSpec(path), self.budget, retain_source_time=True)]
                _, kind, columns = self.scan_blf(path)
                wanted_kind, wanted = frame_rows(expected, [frame.dlc for frame in expected])
                self.assert_rows(kind.tolist(), wanted_kind.tolist())
                self.assert_rows([fields(columns, kind, row) for row in range(len(expected))], [fields(wanted, wanted_kind, row) for row in range(len(expected))])
                # 有一种不规整的对象（头长写得不对）读取库读出来是规整的帧，字段列里仍保留原帧，所以只要求该保留的都保留了。
                self.assertFalse((wanted.kept() & ~columns.kept()).any())
                self.assertTrue(irregular or (columns.kept() == wanted.kept()).all())
                self.assertEqual(bool((columns.kept() & (kind == KIND_FD)).any()), irregular)
                self.assertGreater(int((kind == KIND_FD).sum()), 400)

    def test_blf_objects_written_like_one_by_one(self) -> None:
        """按字段列整批写出的BLF对象与逐帧写出的逐字节相同：各种长度的CAN FD帧、经典帧、远程帧、错误帧交错。参数: 无。返回: None。异常: 断言失败。"""
        path = case.write_blf(self.root / 'a.blf', case.mixed_objects(4, 1500, irregular=True))
        stamp, kind, columns = self.scan_blf(path)
        built, length, _ = build_blf_objects(columns, kind, stamp)
        frames = [record.frame for record in BLFRead(BLFSpec(path), self.budget, retain_source_time=True)]
        pieces = [direct_blf._special_object(frame, int(value)) if kind[row] in (KIND_FD, KIND_ERROR)
                  else build_blf_objects(columns.take(slice(row, row + 1)), kind[row:row + 1], stamp[row:row + 1])[0].tobytes()
                  for row, (frame, value) in enumerate(zip(frames, stamp.tolist()))]
        self.assertTrue((length == [len(piece) for piece in pieces]).all())
        places = np.cumsum(length) - length
        self.assert_rows([built[at:at + size].tobytes() for at, size in zip(places.tolist(), length.tolist())], pieces)

    def test_asc_lines_match_reader(self) -> None:
        """一块ASC里整批核对通过的行，每一行都是原读取器接受的，字段、时间也相同；写坏的行都没有混进来；再整批写出，与逐帧写出的逐字节相同。
        参数: 无。返回: None。异常: 断言失败。"""
        lines = case.asc_lines(5, 6000, damaged=.3)
        block = scan_asc_block(('\r\n'.join(lines) + '\r\n').encode('ascii'), True)
        self.assertGreater(int((block.fast_kind == KIND_FD).sum()), 3000)
        self.assertGreater(block.slow_index.size, 800)
        self.assertTrue((np.diff(block.fast_index) > 0).all(), '各行要按文件里的先后给出')
        frames, codes, text = [], [], b''
        for line, stamp in zip(block.fast_index.tolist(), block.fast_stamp.tolist()):
            first, *tokens = lines[line].split()
            frame, code = _repository_frame(tokens, 16, 0.0, 'vector-asc-v1')
            self.assertEqual(stamp, int(Decimal(first) * 10**9))
            self.assertEqual(lines[line].index(first) + len(first), int(block.fast_field[len(frames)]))
            frames.append(frame)
            codes.append(code)
            text += _asc_line(SimpleNamespace(frame=frame, remote_dlc_known=True), stamp)[0]
        kind, columns = frame_rows(frames, codes)
        self.assert_rows(block.fast_kind.tolist(), kind.tolist())
        self.assert_rows([fields(block.columns, kind, row) for row in range(len(frames))], [fields(columns, kind, row) for row in range(len(frames))])
        built, length, limited = build_asc_lines(block.columns, block.fast_kind, block.fast_stamp)
        self.assert_rows(built.tobytes().split(b'\r\n'), text.split(b'\r\n'))
        self.assertEqual(([size - 2 for size in length.tolist()] == [len(line) for line in text.split(b'\r\n')[:-1]], limited), (True, 0))
        # 写得规整的行都要整批通过，不能悄悄都交给逐行解析。
        good = case.asc_lines(6, 3000)
        self.assertEqual(scan_asc_block(('\n'.join(good) + '\n').encode('ascii'), False).slow_index.tolist(), [])

    def read_asc(self, path: Path, version: str, **options) -> tuple:
        """读一个ASC，报错也作为结果。参数: path为文件；version为解析版本；options传给ASCRead。返回: (各帧, 首末时间, 帧数, 错误文字或None)。异常: 无。"""
        reader, records, error = ASCRead(ASCSpec(path, parser_version=version), self.budget, retain_original=False, **options), [], None
        span = (None, None)
        try:
            for record in reader:
                records.append((record.frame, record.time_ns, record.line_number, record.dlc_code, record.source_time_ns))
                span = (record.time_ns if span[0] is None else span[0], record.time_ns)
        except ValueError as problem:
            error = str(problem)
        # 不挑报文时读取器不记首末时间，由各帧的时间得到。
        return records, span if reader.first_ns is None else (reader.first_ns, reader.last_ns), reader.count, error

    def test_asc_chosen_messages_skip_whole_lines(self) -> None:
        """只要指定报文时，别的报文的规整CAN FD行整段跳过，其余照旧：交出的帧、首末时间、帧数、报错的行号与文字都与把整份文件逐行读完再挑相同；
        被跳过的行确实没有逐行解析。参数: 无。返回: None。异常: 断言失败。"""
        lines = case.asc_lines(7, 3000)
        bad = [('1.4999999 CANFD 1 Rx 7ff 1 0 f 64 11 22', 1500), ('9.0 CANFD 1 Rx 7ff 0 2 1 1 11', 3000), ('9.0 CANFD 1 Rx 800 0 0 1 1 11', 3000),
               ('9.0 CANFD 1 Rx 7ff 0 0 9 8 ' + ' '.join(['11'] * 8), 3000), ('9.0 CANFD 1 123 Rx 0 1 d 1 1 07', 3000), ('9.0 CANFD 1 Rx ErrorFrame', 3000)]
        for version in ('vector-asc-v1', 'sclicer-asc-v1'):
            for number, change in enumerate([None] + bad):
                path = self.root / f'{version}-{number}.asc'
                if version == 'sclicer-asc-v1':
                    # 这种布局的字段先后不同：第一行按它写，后面标准写法的行，不论是不是要的报文，都要照样报错。
                    lines = ['0.0000001 CANFD 1 7ff Rx 0 1 d 1 1 07'] + [line for line in lines if 'CANFD' in line and '200  ' not in line]
                body = lines if change is None else lines[:change[1]] + [change[0]] + lines[change[1]:]
                path.write_bytes(('\r\n'.join(case.ASC_HEAD + body) + '\r\n').encode('ascii'))
                for ids, channel in ((frozenset({0x200}), 0), (frozenset({0x18FF1234, 0x123}), None)):
                    with self.subTest(version=version, change=change, ids=ids):
                        chosen = lambda frame: frame.arbitration_id in ids and channel in (None, frame.channel) and not frame.is_error_frame
                        options = dict(time_selector=chosen, project_ids=ids, project_channel=channel)
                        with patch.object(ASCRead, '_physical', autospec=True, side_effect=ASCRead._physical) as physical:
                            seen = self.read_asc(path, version, **options)
                        with patch.object(asc_module, 'ASC_BLOCKS', False):
                            wanted = self.read_asc(path, version)
                        self.assert_rows([item for item in seen[0] if chosen(item[0])], [item for item in wanted[0] if chosen(item[0])])
                        self.assertEqual(seen[1:], wanted[1:])
                        if version == 'vector-asc-v1' and wanted[3] is None:
                            self.assertGreater(len(seen[0]), 100)
                            self.assertLess(physical.call_count, len(seen[0]) + 20)

    def test_asc_single_lines_parsed_alike(self) -> None:
        """逐行读取时CAN FD行的快速解析与完整解析给出相同的帧、时间、DLC编码与错误。参数: 无。返回: None。异常: 断言失败。"""
        lines = case.asc_lines(8, 1500, damaged=.3)
        path = self.root / 'one.asc'
        for number, line in enumerate(lines[:700]):
            path.write_bytes(('\r\n'.join(case.ASC_HEAD + ['0.0 Start of measurement', line]) + '\r\n').encode('ascii'))
            seen = self.read_asc(path, 'vector-asc-v1')
            with patch.object(ASCRead, '_fast_data_line', lambda *_: None):
                self.assertEqual(seen, self.read_asc(path, 'vector-asc-v1'), line)
        with patch.object(ASCRead, '_fast_data_line', autospec=True, side_effect=ASCRead._fast_data_line) as fast:
            path.write_bytes(('\r\n'.join(case.ASC_HEAD + ['0.0 Start of measurement'] + case.asc_lines(9, 300)) + '\r\n').encode('ascii'))
            with patch.object(asc_module, '_repository_frame', side_effect=AssertionError('走了完整解析')):
                self.assertEqual(len(self.read_asc(path, 'vector-asc-v1')[0]), 300)
        self.assertGreater(fast.call_count, 299)

    def frames_of(self, path: Path) -> list:
        """用逐帧读取器读出一个文件的各帧。参数: path为BLF、ASC或MF4。返回: 每帧一个元组：距第一帧的微秒数（逐帧读BLF时时间经过浮点秒，差不到1微秒）、通道（从1起）、ID、扩展帧、CAN FD帧、远程帧、
        方向、BRS、ESI、数据。异常: 读取错误。"""
        reader = {'.blf': lambda: BLFRead(BLFSpec(path), self.budget), '.asc': lambda: ASCRead(ASCSpec(path), self.budget),
                  '.mf4': lambda: MDFRead(MDFSpec(path), self.budget)}[path.suffix]()
        rows = [(record.time_ns, record.frame) for record in reader]
        return [(round((moment - rows[0][0]) / 1000), frame.channel + 1, frame.arbitration_id, frame.is_extended_id, frame.is_fd, frame.is_remote_frame, frame.is_rx,
                 bool(frame.bitrate_switch), bool(frame.error_state_indicator), bytes(frame.data)) for moment, frame in rows]

    def test_conversion_keeps_every_frame(self) -> None:
        """选ID、改通道号、按位改写后写成三种格式，再逐帧读回：每一帧都等于在Python里逐帧做同样的事得到的结果。

        源文件里CAN FD帧与经典帧、远程帧交错，被改写的0x200每帧至少8个字节；写成BLF与MF4的另掺入10个字节的CAN FD帧（写法不规整，
        ASC写不出这种帧，一向报错；MF4里字节数要与DLC相符，补0到12个字节）。参数: 无。返回: None。异常: 断言失败。"""
        for name, irregular in (('blf', True), ('mf4', True), ('asc', False)):
            with self.subTest(format=name):
                self.convert_and_check(name, irregular)

    def convert_and_check(self, name: str, irregular: bool) -> None:
        """上一项的一种格式。参数: name为输出格式；irregular为是否掺入不规整的CAN FD帧。返回: None。异常: 断言失败。"""
        source, objects = random.Random(11), []
        for index in range(600):
            code, marks = source.randrange(8, 16), source.choice((0, 0x2000, 0x4000, 0x6000))
            data, identifier, channel, tx = source.randbytes(case.SIZES[code]), source.choice((0x200, 0x300, 0x98FF1234)), source.choice((1, 2)), index % 3 == 0
            kind, body = source.choice(((1, case.classic(channel, identifier, data[:8], tx=tx)), (101, case.fd_long(channel, identifier, code, data, tx=tx, marks=0x1000 | marks)),
                                        (100, case.fd_short(channel, identifier, code, data, tx=tx, marks=1 | marks >> 12))))
            if irregular and index % 20 == 7:
                kind, body = 100, case.fd_short(channel, identifier, 9, data[:8] + b'\x05\x06', tx=tx)
            elif index % 20 == 13:
                kind, body = 1, case.classic(channel, 0x300, b'', tx=tx, remote=True, dlc=5)
            objects.append(case.blf_object(kind, index * 1003000, body))
        path = case.write_blf(self.root / 'a.blf', objects)
        expected = []
        for moment, channel, identifier, extended, fast, remote, receive, switch, passive, data in self.frames_of(path):
            if identifier in (0x200, 0x18FF1234):
                channel = 7 if channel == 2 else channel
                if identifier == 0x200 and channel == 7:
                    data = data[:2] + b'\xab\xcd' + data[4:]
                expected.append((moment, channel, identifier, extended, fast, remote, receive, switch, passive, data))
        expected = [(row[0] - expected[0][0], *row[1:-1], row[-1] + bytes(2) if name == 'mf4' and len(row[-1]) == 10 else row[-1]) for row in expected]
        self.assertGreater(sum(row[4] and row[1] == 7 and row[2] == 0x200 for row in expected), 30)
        self.assertEqual(sum(row[4] and row[-1][8:10] == b'\x05\x06' for row in expected) > 5, irregular)
        result = convert_can_files([str(path)], self.root / name, format=name, name='b', ids=['0x200', '0x18FF1234'], channel_map={'a.blf': {2: 7}},
                                   edits=[{'field': {'frame_id': '0x200', 'channel': 7, 'bits': {'byte': 2, 'byte_count': 2}}, 'raw': 'AB CD'}])
        self.assert_rows(self.frames_of(result.files[0]), expected)

    def test_classic_frames_inside_fd_objects(self) -> None:
        """BUG-BLF-002：CAN FD通道上的经典帧常存成CAN FD对象（没有CAN FD标志）；解码按经典帧取值，比对与普通经典帧相同。

        手算：0x200的前两个字节为小端10、20、30，系数0.5，依次为5、10、15安。参数: 无。返回: None。异常: 断言失败。"""
        values = [struct_value.to_bytes(2, 'little') + bytes(6) for struct_value in (10, 20, 30)]
        plain = case.write_blf(self.root / 'plain.blf', [case.blf_object(1, index * 10**6, case.classic(1, 0x200, data)) for index, data in enumerate(values)])
        boxed = case.write_blf(self.root / 'boxed.blf', [case.blf_object(kind, index * 10**6, body(1, 0x200, 8, data, marks=0)) for index, (data, (kind, body)) in
                                                          enumerate(zip(values, ((100, case.fd_short), (101, case.fd_long), (100, case.fd_short))))])
        dbc = self.root / 'a.dbc'
        dbc.write_text(DBC, encoding='utf-8')
        for path in (plain, boxed):
            result = decode_can_files([str(path)], self.root / f'out-{path.stem}', dbc_by_channel={'1': str(dbc)})
            table = result.tables[0].read_text(encoding='utf-8-sig').splitlines()
            self.assertEqual([line.split(',')[-1] for line in table[1:]], ['5', '10', '15'])
        counts = json.loads(json_summary(compare_can_files([str(plain)], [str(boxed)], self.root / 'compare')))['counts']
        self.assertEqual({name: count for name, count in counts.items() if count}, {'same': 3})

    def test_compare_sees_every_fd_field(self) -> None:
        """两个文件逐对只差一处的CAN FD帧：BRS、ESI、最后一个字节、长度（多出来的字节都是0）各报一处内容不同，完全相同的一对不报。
        参数: 无。返回: None。异常: 断言失败。"""
        data = bytes(range(64))
        pairs = [((15, data, 0x1000), (15, data, 0x1000)), ((15, data, 0x1000), (15, data, 0x3000)), ((15, data, 0x3000), (15, data, 0x7000)),
                 ((15, data, 0x1000), (15, data[:63] + b'\0', 0x1000)), ((9, bytes(12), 0x1000), (10, bytes(16), 0x1000)), ((3, b'\1\2\3', 0x1000), (4, b'\1\2\3\0', 0x1000))]
        paths = [case.write_blf(self.root / f'{side}.blf', [case.blf_object(101, index * 10**6, case.fd_long(1, 0x100 + index, pair[side][0], pair[side][1], marks=pair[side][2]))
                                                            for index, pair in enumerate(pairs)]) for side in (0, 1)]
        summary = json.loads(json_summary(compare_can_files([str(paths[0])], [str(paths[1])], self.root / 'compare')))
        self.assertEqual({name: count for name, count in summary['counts'].items() if count}, {'same': 1, 'different content': 5})

    def test_compare_ignores_bytes_beyond_dlc(self) -> None:
        """BUG-COMPARE-001：BLF的经典帧固定存8个字节，DLC以外的残值不算这一帧的内容；DLC以内不同仍要报出。参数: 无。返回: None。异常: 断言失败。"""
        left = [case.classic(1, 0x100, b'\x01\x02'), case.classic(1, 0x100, b'', remote=True, dlc=2), case.classic(1, 0x100, b'\x01\x02\x03')]
        right = [case.classic(1, 0x100, b'\x01\x02\x03\x04\x05\x06\x07\x08', dlc=2), case.classic(1, 0x100, b'\x09' * 8, remote=True, dlc=2),
                 case.classic(1, 0x100, b'\x01\x02\x04\x05', dlc=3)]
        paths = [case.write_blf(self.root / f'{name}.blf', [case.blf_object(1, index * 10**6, body) for index, body in enumerate(bodies)])
                 for name, bodies in (('left', left), ('right', right))]
        summary = json.loads(json_summary(compare_can_files([str(paths[0])], [str(paths[1])], self.root / 'compare')))
        self.assertEqual(Counter({name: count for name, count in summary['counts'].items() if count}), Counter({'same': 2, 'different content': 1}))


if __name__ == '__main__':
    unittest.main()
