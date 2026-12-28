"""FIX-EXPORT-01/D1：直接导出BLF部分的单元测试（找出报文对象、原位改时间、整批生成对象、压缩写出）。

预期值来自独立的实现：每帧的时间与字段对照原读取器BLFRead（它用python-can逐帧读）；
写出的文件交给python-can读回，并与python-can写同样的帧得到的文件逐字节比较。夹具只在临时目录生成。
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import io
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

import numpy as np

from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_blf import (BLFContainerWriter, BLFFileScanner, _system_time, build_blf_objects,
                                          rewrite_blf_objects)
from chronaxis.results.direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FLAG_REMOTE,
                                             FLAG_REMOTE_NO_DLC, FLAG_TX, FrameColumns, KIND_DATA, KIND_ERROR, KIND_FD,
                                             KIND_REMOTE)
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.raw_can import CANTextError

BASE = 1700000000.25  # 文件头开始时刻：秒带小数，文件头精确到毫秒。


class DirectBLFTests(unittest.TestCase):
    """扫描结果与原读取器逐帧一致；写出的文件python-can能读回，经典帧的文件与python-can写出的逐字节相同。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='direct-blf-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()

    def messages(self, count, *, special=True):
        """生成一组报文。参数: count为个数；special为True时前50个里夹入远程帧、错误帧与CAN FD帧。
        返回: can.Message列表，时间从BASE起每137微秒一帧。异常: 无。"""
        can, result = self.can, []
        for index in range(count):
            time, kind = BASE + index * 0.000137, index % 7
            if kind == 3:
                result.append(can.Message(timestamp=time, arbitration_id=0x18FF1234, is_extended_id=True, dlc=8,
                                          data=bytes(range(8)), channel=1, is_rx=False))
            elif special and kind == 4 and index < 50:
                result.append(can.Message(timestamp=time, arbitration_id=0x100, is_extended_id=False, is_remote_frame=True,
                                          dlc=index % 3, channel=0))
            elif special and kind == 5 and index < 50:
                result.append(can.Message(timestamp=time, is_error_frame=True, channel=0, is_extended_id=False))
            elif special and kind == 6 and index < 50:
                result.append(can.Message(timestamp=time, arbitration_id=0x200, is_extended_id=False, is_fd=True, dlc=12,
                                          data=bytes(range(12)), channel=2))
            else:
                size = index % 9
                result.append(can.Message(timestamp=time, arbitration_id=0x23D + index % 3, is_extended_id=False, dlc=size,
                                          data=bytes((index + offset) % 256 for offset in range(size)), channel=index % 4))
        return result

    def write(self, name, items):
        """用python-can写一个BLF。参数: name为文件名；items为can.Message列表。返回: Path。异常: 写文件错误。"""
        path = self.root / name
        with self.can.BLFWriter(str(path)) as writer:
            for message in items:
                writer.on_message_received(message)
        return path

    def scan(self, spec, **options):
        """用直接导出的扫描器读全文件。参数: spec为BLFSpec；options传给BLFFileScanner。
        返回: (扫描器, 批列表)。异常: 扫描器的异常。"""
        scanner = BLFFileScanner(spec, self.budget, **options)
        return scanner, [batch for batch in scanner.batches() if len(batch)]

    def assert_same_as_reader(self, spec, **options):
        """核对扫描结果与原读取器逐帧一致。参数: spec为BLFSpec；options传给扫描器。返回: 帧数。异常: 断言失败。

        分析时间须逐位相同（按范围筛选要与逐帧读取选出同一批帧）；导出时钟与归并用的时间是去掉浮点尾数的精确值，
        与原读取器相差不超过1微秒。
        """
        expected = list(BLFRead(spec, self.budget, retain_original=True, retain_source_time=True))
        scanner, batches = self.scan(spec, want_columns=True, **options)
        stamp = np.concatenate([batch.stamp_ns for batch in batches]) if batches else np.empty(0, dtype=np.int64)
        self.assertEqual(stamp.size, len(expected))
        self.assertEqual(scanner.frames, len(expected))
        if not expected:
            return 0
        analysis = scanner.analysis_ns(stamp)
        self.assertEqual(analysis.tolist(), [record.time_ns for record in expected])
        source = np.array([record.source_time_ns for record in expected], dtype=np.int64)
        self.assertLessEqual(int(np.abs(stamp + scanner.out_base - source).max()), 1000)
        self.assertLessEqual(int(np.abs(stamp + scanner.key_base - analysis).max()), 1000)
        self.assertEqual(scanner.anchor_ns, expected[0].clock_anchor_ns)
        kind = np.concatenate([batch.kind for batch in batches])
        columns = FrameColumns.concatenate([batch.columns for batch in batches])
        for index, record in enumerate(expected):
            frame = record.frame
            wanted = KIND_ERROR if frame.is_error_frame else KIND_FD if frame.is_fd else KIND_REMOTE if frame.is_remote_frame else KIND_DATA
            self.assertEqual(int(kind[index]), wanted)
            if wanted in (KIND_DATA, KIND_REMOTE):
                flags = (0 if frame.is_rx else FLAG_TX) | (FLAG_REMOTE if frame.is_remote_frame else 0)
                self.assertEqual((int(columns.channel[index]), int(columns.identifier[index]), int(columns.flags[index]), int(columns.dlc[index])),
                                 (frame.channel + 1, frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0), flags, frame.dlc))
            if wanted == KIND_DATA:
                self.assertEqual(columns.data[index].tobytes(), bytes(frame.data).ljust(columns.data.shape[1], b'\x00'))
            if wanted == KIND_FD and (columns.special is None or columns.special[index] is None):
                # 写法规整的CAN FD帧（MF4-01/E1）：字段列记DLC编码与BRS、ESI，字节数以外的数据列为0。
                code = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64).index(frame.dlc)
                self.assertEqual((int(columns.channel[index]), int(columns.identifier[index]), int(columns.flags[index]), int(columns.dlc[index])),
                                 (frame.channel + 1, frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0),
                                  (0 if frame.is_rx else 1) | 2 * frame.bitrate_switch | 4 * frame.error_state_indicator, code))
                self.assertEqual(columns.data[index].tobytes(), bytes(frame.data).ljust(columns.data.shape[1], b'\x00'))
            elif wanted in (KIND_ERROR, KIND_FD):
                # 错误帧与写法不规整的CAN FD帧：保留与逐帧读取相同的原帧（时间除外，写出时另算）。
                self.assertEqual(replace(columns.special[index], timestamp=frame.timestamp), frame)
        self.assertEqual(self.budget.ram_bytes, 0)
        return len(expected)

    def test_scanner_matches_reader_for_every_clock_setting(self):
        """三种时间设置、三种块大小下，帧数、时间、帧型与字段都与原读取器相同。参数: 无。返回: None。异常: 断言失败。

        时间设置：默认（relative）、absolute带时区与偏移、用start替代文件头日期。块取默认、1000字节（对象跨块）与20万字节。
        小文件含远程帧、错误帧与CAN FD帧；大文件3万帧，跨多个容器。
        """
        for count in (60, 30000):
            path = self.write(f'm{count}.blf', self.messages(count))
            for spec in (BLFSpec(path), BLFSpec(path, offset_ns=5 * 10**9, timezone_offset_minutes=480),
                         BLFSpec(path, timezone_offset_minutes=0, start_ns=1800000000500000000),
                         BLFSpec(path, offset_ns=7, file_offset_ns=7, start_ns=1800000000500000000)):
                for chunk in ((8 * 1024 * 1024, 1000, 200000) if count == 60 or spec.offset_ns == 0 else (200000,)):
                    self.assertEqual(self.assert_same_as_reader(spec, chunk_bytes=chunk), count)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(self.assert_same_as_reader(BLFSpec(path), chunk_bytes=400000, pool=pool), 30000)

    def test_same_format_rewrite_read_back_by_python_can(self):
        """只改时间后写出的BLF，python-can读回的每个字段与原文件相同，时间按给定值平移。参数: 无。返回: None。异常: 断言失败。"""
        items = self.messages(3000)
        scanner, batches = self.scan(BLFSpec(self.write('in.blf', items)), chunk_bytes=50000)
        start = 1700000100 * 10**9
        stream = io.BytesIO()
        writer = BLFContainerWriter(stream, self.budget)
        for batch in batches:
            value = batch.stamp_ns + 123000000
            before = batch.buffer.tobytes()
            writer.write(rewrite_blf_objects(batch.buffer, batch.start, batch.length, value)[0], len(batch))
            self.assertEqual(batch.buffer.tobytes(), before)
            last = int(value[-1])
        writer.finish(start, start + last)
        (self.root / 'out.blf').write_bytes(stream.getvalue())
        with self.can.BLFReader(str(self.root / 'out.blf')) as reader:
            back = list(reader)
        self.assertEqual(len(back), len(items))
        for original, copy in zip(items, back):
            self.assertLess(abs((copy.timestamp - 1700000100.123) - (original.timestamp - BASE)), 2e-6)
            for name in ('arbitration_id', 'is_extended_id', 'is_remote_frame', 'is_error_frame', 'is_fd', 'dlc', 'channel', 'is_rx'):
                self.assertEqual(getattr(copy, name), getattr(original, name), name)
            self.assertEqual(bytes(copy.data), bytes(original.data))
        self.assertEqual((reader.start_timestamp, reader.object_count, reader.file_size), (1700000100.0, 3000, len(stream.getvalue())))
        self.assertAlmostEqual(reader.stop_timestamp, 1700000100.0 + round(last / 1e9, 3), places=6)
        self.assertEqual(self.budget.spool_bytes, len(stream.getvalue()))

    def test_built_file_is_byte_identical_to_python_can(self):
        """由帧字段整批生成对象并写出，整个文件与python-can写同样的帧逐字节相同。参数: 无。返回: None。异常: 断言失败。

        时间取0.5秒的整数倍，python-can内部的浮点换算没有尾数，两边的时间字段才可以逐字节比较。
        3万帧跨多个容器；用线程池压缩与不用，结果相同。
        """
        count = 30000
        source = self.messages(count, special=False)
        for index in range(0, 40, 4):
            source[index] = self.can.Message(arbitration_id=0x321, is_extended_id=False, is_remote_frame=True, dlc=index % 9, channel=3,
                                             is_rx=index % 8 == 0)
        stamp = np.arange(count, dtype=np.int64) * 500000000
        start = 1700000100.0
        shifted = [self.can.Message(timestamp=start + index * 0.5, arbitration_id=item.arbitration_id, is_extended_id=item.is_extended_id,
                                    is_remote_frame=item.is_remote_frame, dlc=item.dlc, data=item.data, channel=item.channel, is_rx=item.is_rx)
                   for index, item in enumerate(source)]
        reference = self.write('reference.blf', shifted).read_bytes()
        _, batches = self.scan(BLFSpec(self.root / 'reference.blf'), want_columns=True)
        columns = FrameColumns.concatenate([batch.columns for batch in batches])
        kind = np.concatenate([batch.kind for batch in batches])
        for pool in (None, ThreadPoolExecutor(3)):
            stream = io.BytesIO()
            writer = BLFContainerWriter(stream, self.budget, pool=pool)
            for begin in range(0, count, 7001):
                part = slice(begin, begin + 7001)
                writer.write(build_blf_objects(columns.take(part), kind[part], stamp[part])[0], int(kind[part].size))
            writer.finish(int(start) * 10**9, int(start) * 10**9 + int(stamp[-1]))
            if pool is not None:
                pool.shutdown()
            self.assertEqual(stream.getvalue(), reference)

    def test_built_special_objects_match_python_can(self):
        """错误帧与CAN FD帧夹在普通帧之间时逐帧生成对象，整个文件仍与python-can写同样的帧逐字节相同。
        参数: 无。返回: None。异常: 断言失败。

        原帧由扫描器从python-can写出的文件里取得；错误帧写成BLF只保留通道、DLC、ID与数据，每个计一次丢字段。
        """
        can, start = self.can, 1700000100.0
        items = []
        for index in range(600):
            time, kind = start + index * 0.5, index % 6
            if kind == 1:
                items.append(can.Message(timestamp=time, is_error_frame=True, channel=index % 3, is_extended_id=False))
            elif kind == 2:
                items.append(can.Message(timestamp=time, arbitration_id=0x1ABCDE00 + index, is_extended_id=True, is_fd=True,
                                         bitrate_switch=index % 4 == 2, error_state_indicator=index % 12 == 2, dlc=(8, 12, 48, 64)[index % 4],
                                         data=bytes((index + offset) % 256 for offset in range((8, 12, 48, 64)[index % 4])),
                                         channel=1, is_rx=index % 5 != 0))
            elif kind == 3:
                items.append(can.Message(timestamp=time, arbitration_id=0x55, is_extended_id=False, is_remote_frame=True, dlc=3, channel=0))
            else:
                items.append(can.Message(timestamp=time, arbitration_id=0x23D, is_extended_id=False, dlc=index % 9,
                                         data=bytes(index % 9), channel=2))
        reference = self.write('special.blf', items).read_bytes()
        _, batches = self.scan(BLFSpec(self.root / 'special.blf'), want_columns=True, chunk_bytes=4096)
        columns = FrameColumns.concatenate([batch.columns for batch in batches])
        kind = np.concatenate([batch.kind for batch in batches])
        stamp = np.arange(600, dtype=np.int64) * 500000000
        stream = io.BytesIO()
        writer = BLFContainerWriter(stream, self.budget)
        total = 0
        for begin in range(0, 600, 77):
            part = slice(begin, begin + 77)
            built, length, limited = build_blf_objects(columns.take(part), kind[part], stamp[part])
            self.assertEqual(int(length.sum()), built.size)
            total += limited
            writer.write(built, int(kind[part].size))
        writer.finish(int(start) * 10**9, int(start) * 10**9 + int(stamp[-1]))
        self.assertEqual(stream.getvalue(), reference)
        self.assertEqual(total, 100)

    def test_built_objects_refuse_what_existing_export_refuses(self):
        """没有原帧可用的错误帧不转换；远程帧没有DLC、通道超出范围时报与原有导出相同的错。参数: 无。返回: None。异常: 断言失败。"""
        def one(**changes):
            """建立只有一帧的输入并可改其中一项。参数: changes为要覆盖的项。返回: (FrameColumns, kind, stamp)。异常: 无。"""
            values = dict(channel=1, flags=0, kind=KIND_DATA)
            values.update(changes)
            columns = FrameColumns(np.array([values['channel']], np.uint32), np.array([0x123], np.uint32),
                                   np.array([values['flags']], np.uint8), np.array([2], np.uint8), np.full((1, 8), 255, np.uint8))
            return columns, np.array([values['kind']], np.uint8), np.array([1000], np.int64)

        built, length, limited = build_blf_objects(*one())
        self.assertEqual((length.tolist(), limited), ([48], 0))
        self.assertEqual(built.tobytes(), struct.pack('<4sHHLLLHHQHBBL8s', b'LOBJ', 32, 1, 48, 1, 2, 0, 0, 1000, 1, 0, 2, 0x123,
                                                      b'\xff\xff' + bytes(6)))
        with self.assertRaises(DirectExportUnsupported):
            build_blf_objects(*one(kind=KIND_ERROR))
        with self.assertRaisesRegex(ValueError, 'A remote frame has no DLC, so it cannot be exported to BLF without loss'):
            build_blf_objects(*one(kind=KIND_REMOTE, flags=FLAG_REMOTE | FLAG_REMOTE_NO_DLC))
        for channel in (0, 65536):
            with self.assertRaisesRegex(ValueError, 'BLF needs an explicit integer channel from 0 to 65534'):
                build_blf_objects(*one(channel=channel))
        self.assertEqual(build_blf_objects(FrameColumns.empty(0), np.empty(0, np.uint8), np.empty(0, np.int64))[0].size, 0)

    def test_rewrite_pads_odd_sized_objects(self):
        """对象长度不是4的倍数时，改时间后按格式补对齐字节；时间单位标志改为纳秒。参数: 无。返回: None。异常: 断言失败。"""
        sizes = [48, 50, 53, 48, 51]
        pieces, start = [], []
        position = 0
        for index, size in enumerate(sizes):
            body = bytes([index + 1]) * (size - 32)
            pieces.append(struct.pack('<4sHHLLLHHQ', b'LOBJ', 32, 1, size, 86, 1, 0, 0, 999) + body + b'\xee' * (size % 4))
            start.append(position)
            position += len(pieces[-1])
        buffer = np.frombuffer(b''.join(pieces), dtype=np.uint8)
        order = np.array([4, 1, 0, 2, 2])
        value = np.array([5, 6, 2**40, 8, 9], dtype=np.int64)
        rows, length = rewrite_blf_objects(buffer, np.array(start)[order], np.array(sizes)[order], value)
        result = rows.tobytes()
        self.assertEqual(length.tolist(), [sizes[index] + sizes[index] % 4 for index in order.tolist()])
        expected = b''
        for index, stamp in zip(order.tolist(), value.tolist()):
            size = sizes[index]
            expected += (struct.pack('<4sHHLLLHHQ', b'LOBJ', 32, 1, size, 86, 2, 0, 0, stamp) + bytes([index + 1]) * (size - 32)
                         + bytes(size % 4))
        self.assertEqual(result, expected)
        self.assertEqual(rewrite_blf_objects(buffer, np.empty(0, np.int64), np.empty(0, np.int64), np.empty(0, np.int64))[0].size, 0)

    def test_other_object_types_header_versions_and_time_units(self):
        """手工拼的对象流：跳过不认识的对象，认出两种头版本与两种时间单位，与python-can读出的相同。参数: 无。返回: None。异常: 断言失败。"""
        def classic(kind, version, unit, stamp, identifier):
            """拼一个经典报文对象。参数: kind对象类型；version头版本；unit时间单位标志；stamp时间；identifier报文ID。返回: bytes。异常: 无。"""
            payload = struct.pack('<HBBL8s', 2, 0, 3, identifier, b'\x01\x02\x03' + bytes(5))
            if version == 1:
                return struct.pack('<4sHHLLLHHQ', b'LOBJ', 32, 1, 48, kind, unit, 0, 0, stamp) + payload
            return struct.pack('<4sHHLLLBxHQ8x', b'LOBJ', 40, 2, 56, kind, unit, 0, 0, stamp) + payload

        other = struct.pack('<4sHHLLLHHQ', b'LOBJ', 32, 1, 41, 65, 2, 0, 0, 5) + b'abcdefghi' + bytes(1)  # 长度41，后面补1个字节。
        stream = b''.join((other, classic(1, 1, 2, 1000000, 0x10), classic(86, 1, 2, 2000000, 0x11), other,
                           classic(86, 2, 2, 3000000, 0x12), classic(1, 1, 1, 400, 0x13), classic(86, 1, 2, 5000000, 0x14), other))
        packed = zlib.compress(stream)
        container = struct.pack('<4sHHLL', b'LOBJ', 16, 1, 32 + len(packed), 10) + struct.pack('<H6xL4x', 2, len(stream)) + packed
        container += bytes(len(container) % 4)
        plain = struct.pack('<4sHHLL', b'LOBJ', 16, 1, 32 + 48, 10) + struct.pack('<H6xL4x', 0, 48) + classic(1, 1, 2, 6000000, 0x15)
        header = struct.pack('<4sLBBBBBBBBQQLL8H8H', b'LOGG', 144, 5, 0, 0, 0, 2, 6, 8, 1, 0, 0, 6, 0,
                             2023, 11, 2, 14, 22, 13, 20, 250, 2023, 11, 2, 14, 22, 13, 21, 0).ljust(144, b'\x00')
        path = self.root / 'manual.blf'
        path.write_bytes(header + container + plain)
        with self.can.BLFReader(str(path)) as reader:
            expected = list(reader)
        self.assertEqual([message.arbitration_id for message in expected], [0x10, 0x11, 0x12, 0x13, 0x14, 0x15])
        self.assertEqual(self.assert_same_as_reader(BLFSpec(path)), 6)
        scanner, batches = self.scan(BLFSpec(path), chunk_bytes=64)
        self.assertEqual(np.concatenate([batch.stamp_ns for batch in batches]).tolist(), [1000000, 2000000, 3000000, 4000000, 5000000, 6000000])
        self.assertEqual(np.concatenate([batch.length for batch in batches]).tolist(), [48, 48, 56, 48, 48, 48])

    def test_file_without_date_and_without_frames(self):
        """文件头没有日期的BLF按relative读取与原读取器相同，按absolute读取交回原路径报错；没有帧的文件不报错。参数: 无。返回: None。异常: 断言失败。"""
        _, batches = self.scan(BLFSpec(self.write('dated.blf', self.messages(500, special=False))))
        stream = io.BytesIO()
        writer = BLFContainerWriter(stream, self.budget)
        for batch in batches:
            writer.write(rewrite_blf_objects(batch.buffer, batch.start, batch.length, batch.stamp_ns * 37)[0], len(batch))
        writer.finish(None, None)
        path = self.root / 'nodate.blf'
        path.write_bytes(stream.getvalue())
        with self.can.BLFReader(str(path)) as reader:
            self.assertEqual(reader.start_timestamp, 0)
        for spec in (BLFSpec(path), BLFSpec(path, offset_ns=3 * 10**9, file_offset_ns=3 * 10**9)):
            self.assertEqual(self.assert_same_as_reader(spec), 500)
            self.assertIsNone(BLFFileScanner(spec, self.budget).anchor_ns)
            self.assertEqual(BLFFileScanner(spec, self.budget).out_base, spec.file_offset_ns)
        with self.assertRaises(DirectExportUnsupported):
            BLFFileScanner(BLFSpec(path, timezone_offset_minutes=0), self.budget)
        stream = io.BytesIO()
        BLFContainerWriter(stream, self.budget).finish(None, None)
        self.assertEqual(len(stream.getvalue()), 144)
        empty = self.root / 'empty.blf'
        empty.write_bytes(stream.getvalue())
        with self.can.BLFReader(str(empty)) as reader:
            self.assertEqual(list(reader), [])
        self.assertEqual(self.scan(BLFSpec(empty))[1], [])
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_time_going_backwards_reports_record(self):
        """文件内时间回退直接报错并指出是第几条记录。参数: 无。返回: None。异常: 断言失败。"""
        items = self.messages(40, special=False)
        items[25].timestamp = items[20].timestamp
        path = self.write('back.blf', items)
        for chunk in (8 * 1024 * 1024, 600):
            with self.assertRaises(CANTextError) as caught:
                self.scan(BLFSpec(path), chunk_bytes=chunk)
            self.assertEqual((caught.exception.line_number, caught.exception.reason), (None, 'Time goes backwards at record 25'))
            self.assertEqual(self.budget.ram_bytes, 0)

    def test_damaged_files_go_back_to_existing_path(self):
        """文件被截断、容器损坏或不是BLF时交回原路径，不猜测内容。参数: 无。返回: None。异常: 断言失败。"""
        data = self.write('whole.blf', self.messages(5000, special=False)).read_bytes()
        cases = {'cut.blf': data[:len(data) - 500], 'noise.blf': data[:144] + b'JUNKJUNKJUNKJUNK' + data[160:],
                 'method.blf': data[:160] + struct.pack('<H', 7) + data[162:],
                 'zlib.blf': data[:176] + bytes(64) + data[240:]}
        for name, content in cases.items():
            path = self.root / name
            path.write_bytes(content)
            with self.assertRaises(DirectExportUnsupported, msg=name):
                self.scan(BLFSpec(path))
            self.assertEqual(self.budget.ram_bytes, 0)
        wrong = self.root / 'wrong.blf'
        wrong.write_bytes(b'not a blf file' * 20)
        with self.assertRaises(DirectExportUnsupported):
            BLFFileScanner(BLFSpec(wrong), self.budget)

    def test_cancel_and_header_time_fields(self):
        """取消回调的异常原样传出并归还内存；文件头时间字段与python-can的换算相同。参数: 无。返回: None。异常: 断言失败。"""
        path = self.write('cancel.blf', self.messages(30000, special=False))
        calls = []

        def cancel():
            """第四次调用时取消。参数: 无。返回: None。异常: KeyboardInterrupt。"""
            calls.append(1)
            if len(calls) == 4:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.scan(BLFSpec(path), chunk_bytes=100000, check_cancel=cancel)
        self.assertEqual(self.budget.ram_bytes, 0)
        from can.io.blf import timestamp_to_systemtime
        for value in (631152000 * 10**9, 1700000000250000000, 1783051146999000000, 4102444799999000000, 951782400 * 10**9):
            self.assertEqual(_system_time(value, False), timestamp_to_systemtime(value / 1e9))
        self.assertEqual(_system_time(1700000000250499999, True), timestamp_to_systemtime(1700000000.250))
        self.assertEqual(_system_time(1700000000999600000, True), timestamp_to_systemtime(1700000001.0))
        self.assertEqual(_system_time(1700000000999999999, False), timestamp_to_systemtime(1700000000.999))
        self.assertEqual(_system_time(None, False), (0,) * 8)
        self.assertEqual(_system_time(631152000 * 10**9 - 1, True), (0,) * 8)


if __name__ == '__main__':
    unittest.main()
