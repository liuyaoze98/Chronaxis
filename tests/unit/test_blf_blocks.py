"""验证BLF整块扫描（PERF-ROUND3-01）与python-can逐帧读取给出相同的帧、相同的顺序和相同的报错。

真值来源: 同一个文件用`can.BLFReader`逐帧读出的消息序列及其抛出的异常，是被测扫描必须逐项重现的对象。
构造的情况: python-can写出的文件（经典帧、扩展帧、远程帧、错误帧、CAN FD、多通道、收发方向，容器很小使对象跨容器）；
    手工拼出的对象流（第二版对象头、带额外字段的CAN_MESSAGE2、CAN_FD_MESSAGE_64、未知类型对象、10微秒时间单位、
    超过2的53次方的时间整数、对象间填充、载荷里出现"LOBJ"、不压缩的容器）；
    不规整与损坏的内容（对象之间夹杂垃圾字节、未知对象头版本、对象长度不够放下字段、文件在对象或容器头中间截断、
    容器标记错误、未知压缩方式）。每种情况都用多种块大小扫描，小到1字节，使对象跨块、标记被切开。
读取器一层另核对: 同一文件分别用整块扫描和逐帧读法经`BLFRead`读取，交出的记录与每条记录交出时读取器的
    帧数、最早最晚时间、顺序比较点都相同；时间回退的报错文字相同。
"""
import logging
import os
import random
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

import can
import can.io.blf as canblf

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import blf as blf_module
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.blf_blocks import BLFBlockScanner

FIELDS = ('timestamp', 'arbitration_id', 'is_extended_id', 'is_remote_frame', 'is_error_frame', 'channel', 'dlc', 'is_fd',
          'is_rx', 'bitrate_switch', 'error_state_indicator')
BLOCK_SIZES = (1, 37, 100, 1000, 4096, 1 << 19)
# 文件头里的起始时刻：2026-07-03 15:58:53.250（年、月、星期、日、时、分、秒、毫秒）。
SYSTEM_TIME = (2026, 7, 5, 3, 15, 58, 53, 250)


def describe(message) -> tuple:
    """把消息化成可比较的元组（值与类型都比）。参数: message为can.Message。返回: 元组。异常: 无。"""
    values = [getattr(message, name) for name in FIELDS]
    return tuple(values) + tuple(type(value) for value in values) + (bytes(message.data), type(message))


def by_frames(path: Path) -> tuple:
    """用python-can逐帧读。参数: path为BLF文件。返回: (消息描述列表, 异常或None)。异常: 无（异常作为结果返回）。"""
    seen, error = [], None
    with path.open('rb') as handle:
        try:
            for message in can.BLFReader(handle):
                seen.append(describe(message))
        except Exception as caught:
            error = caught
    return seen, error


def by_blocks(path: Path, block_bytes: int) -> tuple:
    """用整块扫描读，并核对各列与消息一致。

    参数:
        path: BLF文件。
        block_bytes: 每块的目标字节数。
    返回: (消息描述列表, 异常或None, 走数组路径的块数, 总块数)。
    异常: AssertionError为块内各列与建出的消息不一致。
    """
    seen, error, regular, total = [], None, 0, 0
    with path.open('rb') as handle:
        reader = can.BLFReader(handle)
        scanner = BLFBlockScanner(handle, reader.start_timestamp, can.Message, canblf.BLFParseError, block_bytes=block_bytes)
        try:
            for block in scanner:
                total += 1
                regular += block._messages is None
                for index in range(block.count):
                    message = block.message(index)
                    # 筛选用的三列必须与消息本身一致；时间用字节相等判断，不用近似。
                    assert struct.pack('<d', float(block.seconds[index])) == struct.pack('<d', message.timestamp)
                    assert int(block.channel[index]) == message.channel and int(block.arbitration_id[index]) == message.arbitration_id
                    seen.append(describe(message))
        except Exception as caught:
            error = caught
    return seen, error, regular, total


def file_header() -> bytes:
    """拼一个144字节的BLF文件头。参数: 无。返回: 字节串。异常: 无。"""
    head = canblf.FILE_HEADER_STRUCT.pack(b'LOGG', canblf.FILE_HEADER_SIZE, 5, 0, 0, 0, 2, 6, 8, 1, 0, 0, 0, 0,
                                          *SYSTEM_TIME, *SYSTEM_TIME)
    return head.ljust(canblf.FILE_HEADER_SIZE, b'\x00')


def container(content: bytes, *, method: int = 2) -> bytes:
    """把一段对象流包成一个日志容器。参数: content为对象流的一段；method为压缩方式（2压缩，0不压缩）。返回: 字节串。异常: 无。"""
    body = zlib.compress(content) if method == 2 else content
    size = canblf.OBJ_HEADER_BASE_STRUCT.size + canblf.LOG_CONTAINER_STRUCT.size + len(body)
    packed = canblf.OBJ_HEADER_BASE_STRUCT.pack(b'LOBJ', canblf.OBJ_HEADER_BASE_STRUCT.size, 1, size, canblf.LOG_CONTAINER)
    return packed + canblf.LOG_CONTAINER_STRUCT.pack(method, len(content)) + body + b'\x00' * (size % 4)


def blf_object(obj_type: int, payload: bytes, timestamp: int, *, version: int = 1, flags: int = 2, pad: int | None = None,
               declared: int | None = None) -> bytes:
    """拼一个对象。

    参数:
        obj_type: 对象类型编号。
        payload: 对象头之后的内容。
        timestamp: 对象头里的时间整数。
        version: 对象头版本（1或2；其他值用来构造未知版本）。
        flags: 时间单位标志（1为10微秒，2为纳秒）。
        pad: 对象之后的填充字节数；省略时按对象长度除以4的余数。
        declared: 写进对象头的对象长度；省略时为实际长度。
    返回: 字节串。
    异常: 无。
    """
    if version == 2:
        head = canblf.OBJ_HEADER_V2_STRUCT.pack(flags, 0, 0, timestamp)
    else:
        head = canblf.OBJ_HEADER_V1_STRUCT.pack(flags, 0, 0, timestamp)
    size = canblf.OBJ_HEADER_BASE_STRUCT.size + len(head) + len(payload)
    base = canblf.OBJ_HEADER_BASE_STRUCT.pack(b'LOBJ', canblf.OBJ_HEADER_BASE_STRUCT.size + len(head), version,
                                              size if declared is None else declared, obj_type)
    return base + head + payload + b'\x00' * (size % 4 if pad is None else pad)


def classic(channel: int, can_id: int, data: bytes, *, flags: int = 0, extra: bytes = b'') -> bytes:
    """经典CAN帧的载荷。参数: channel为文件里的通道号；can_id含扩展位；data为数据；flags为帧标志；extra为CAN_MESSAGE2的额外字段。返回: 字节串。异常: 无。"""
    return canblf.CAN_MSG_STRUCT.pack(channel, flags, len(data), can_id, data.ljust(8, b'\x00')) + extra


class BLFBlockScannerTests(unittest.TestCase):
    """整块扫描与逐帧读取逐项相同。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='blf-blocks-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        # python-can对未知对象头版本、未知压缩方式会告警；测试里两种读法都会触发，不让它刷屏。
        logging.getLogger('can.io.blf').setLevel(logging.ERROR)
        self.addCleanup(logging.getLogger('can.io.blf').setLevel, logging.NOTSET)

    def write(self, name: str, stream: bytes, *, cuts=(), methods=(2,), raw_tail: bytes = b'') -> Path:
        """把对象流按给定位置切成若干容器写成文件。

        参数:
            name: 文件名。
            stream: 全部对象首尾相接的字节。
            cuts: 切分位置（对象流内的偏移，升序）；对象可以被切开。
            methods: 各容器依次使用的压缩方式，循环取用。
            raw_tail: 最后一个容器之后原样追加的字节（用于构造损坏的容器头）。
        返回: 文件路径。
        异常: 写文件失败。
        """
        edges = [0, *cuts, len(stream)]
        body = b''.join(container(stream[edges[index]:edges[index + 1]], method=methods[index % len(methods)])
                        for index in range(len(edges) - 1))
        path = self.root / name
        path.write_bytes(file_header() + body + raw_tail)
        return path

    def check(self, path: Path, *, expect_error: type | None = None, minimum: int = 1) -> list:
        """各种块大小下都与逐帧读取相同。

        参数:
            path: BLF文件。
            expect_error: 逐帧读取应当抛出的异常类型；None表示不应抛出。
            minimum: 逐帧读取至少应读出的帧数，防止两边都是空而误判相同。
        返回: 逐帧读取的消息描述列表。
        异常: AssertionError为任一块大小下结果不同。
        """
        expected, error = by_frames(path)
        self.assertGreaterEqual(len(expected), minimum)
        self.assertIs(type(error), type(None) if expect_error is None else expect_error)
        for block_bytes in BLOCK_SIZES:
            with self.subTest(block_bytes=block_bytes):
                seen, caught, _, _ = by_blocks(path, block_bytes)
                self.assertEqual(len(seen), len(expected))
                self.assertEqual(seen, expected)
                self.assertIs(type(caught), type(error))
                self.assertEqual(str(caught), str(error))
        return expected

    def test_files_written_by_python_can(self):
        """python-can写出的各类帧：经典、扩展、远程、错误帧、CAN FD，多通道，容器很小使对象跨容器。"""
        generator = random.Random(20261218)
        for size in (300, 5000, 128 * 1024):
            path = self.root / f'written-{size}.blf'
            writer = can.BLFWriter(path, max_container_size=size)
            moment = 1783065533.25
            for _ in range(2500):
                moment += generator.choice((0.0, 0.0001, 0.01, 0.37))
                kind = generator.randrange(10)
                extended = generator.random() < 0.3
                identifier = generator.randrange(1 << 29) if extended else generator.randrange(1 << 11)
                common = dict(timestamp=moment, arbitration_id=identifier, is_extended_id=extended, channel=generator.randrange(4),
                              is_rx=generator.random() < 0.8)
                if kind == 0:
                    message = can.Message(is_error_frame=True, dlc=8, data=bytes(generator.randrange(256) for _ in range(8)), **common)
                elif kind == 1:
                    message = can.Message(is_remote_frame=True, dlc=generator.randrange(9), **common)
                elif kind in (2, 3):
                    length = generator.choice((0, 3, 8, 12, 16, 24, 48, 64))
                    message = can.Message(is_fd=True, bitrate_switch=generator.random() < 0.5, error_state_indicator=generator.random() < 0.2,
                                          data=bytes(generator.randrange(256) for _ in range(length)), **common)
                else:
                    message = can.Message(data=bytes(generator.randrange(256) for _ in range(generator.randrange(9))), **common)
                writer.on_message_received(message)
            writer.stop()
            with self.subTest(container=size):
                expected = self.check(path, minimum=2500)
                # 文件里确实有各类帧，这次比较才覆盖到它们（下标依次是错误帧、远程帧、CAN FD）。
                self.assertTrue(any(item[4] for item in expected) and any(item[3] for item in expected) and any(item[7] for item in expected))

    def test_crafted_object_kinds(self):
        """手工对象流：两种对象头版本、带额外字段的经典帧、两种CAN FD对象、错误帧、未知类型、两种时间单位、大时间整数、各种填充。"""
        generator = random.Random(7)
        parts, moment = [], 1000
        for index in range(1200):
            moment += generator.randrange(0, 5_000_000)
            version = 2 if generator.random() < 0.25 else 1
            flags = 1 if generator.random() < 0.2 else 2
            stamp = moment // 10000 if flags == 1 else moment
            if index == 600:
                # 超过2的53次方的时间整数：换成float64有舍入，必须与python-can的十进制换算逐位相同。
                stamp, flags = (1 << 53) + 12345, 2
            if index == 601:
                stamp, flags = (1 << 60) + 7, 1
            data = bytes(generator.randrange(256) for _ in range(generator.randrange(9)))
            channel, can_id = generator.randrange(1, 5), generator.randrange(1 << 29) | (0x80000000 if generator.random() < 0.3 else 0)
            kind = generator.randrange(12)
            common = dict(version=version, flags=flags)
            if kind < 4:
                parts.append(blf_object(canblf.CAN_MESSAGE, classic(channel, can_id, data, flags=generator.choice((0, 1, 0x80, 0x81))), stamp, **common))
            elif kind < 7:
                parts.append(blf_object(canblf.CAN_MESSAGE2, classic(channel, can_id, data, extra=struct.pack('<LBB2x', 100, 64, 0)), stamp, **common))
            elif kind == 7:
                payload = canblf.CAN_ERROR_EXT_STRUCT.pack(channel, 8, 0, 1, 2, len(data), 0, can_id, 0, data.ljust(8, b'\x00'))
                parts.append(blf_object(canblf.CAN_ERROR_EXT, payload, stamp, **common))
            elif kind == 8:
                valid = generator.choice((0, 5, 8, 20, 64))
                payload = canblf.CAN_FD_MSG_STRUCT.pack(channel, generator.choice((0, 1, 0x80)), generator.randrange(16), can_id, 0, 0,
                                                        generator.randrange(8), valid, bytes(generator.randrange(256) for _ in range(64)))
                parts.append(blf_object(canblf.CAN_FD_MESSAGE, payload, stamp, **common))
            elif kind == 9:
                valid, present = generator.choice((0, 8, 12, 64)), generator.choice((0, 4, 8, 64))
                fd_flags = generator.choice((0x1000, 0x3000, 0x5010, 0))
                payload = canblf.CAN_FD_MSG_64_STRUCT.pack(channel & 0xFF, generator.randrange(16), valid, 0, can_id, 0, fd_flags, 0, 0, 0, 0, 0,
                                                           generator.randrange(2), generator.choice((0, 0, 60)), 0)
                parts.append(blf_object(canblf.CAN_FD_MESSAGE_64, payload + bytes(generator.randrange(256) for _ in range(present)), stamp, **common))
            elif kind == 10:
                # 未知类型的对象：长度任意（含奇数），内容里带"LOBJ"，不能被当成对象标记。
                noise = bytes(generator.randrange(256) for _ in range(generator.randrange(1, 90))) + b'LOBJ' + b'\x07' * generator.randrange(5)
                parts.append(blf_object(65, noise, stamp, pad=generator.randrange(5), **common))
            else:
                # 经典帧的数据里出现"LOBJ"，对象之后带0到4字节填充。
                parts.append(blf_object(canblf.CAN_MESSAGE, classic(channel, can_id, b'LOBJLOBJ'), stamp, pad=generator.randrange(5), **common))
        stream = b''.join(parts)
        cuts = sorted(generator.sample(range(1, len(stream)), 60))
        expected = self.check(self.write('crafted.blf', stream, cuts=cuts, methods=(2, 0, 2)), minimum=900)
        self.assertGreater(len({item[0] for item in expected}), 800)

    def test_uniform_stream_takes_array_path(self):
        """全是等长经典帧（真实日志的常见情形）时各块都走数组路径，且与逐帧读取相同。"""
        stream = b''.join(blf_object(canblf.CAN_MESSAGE2, classic(1 + index % 2, 0x100 + index % 7, bytes([index % 256] * 8),
                                                                 extra=struct.pack('<LBB2x', 100, 64, 0)), 1_000_000 * index)
                          for index in range(5000))
        path = self.write('uniform.blf', stream, cuts=range(999, len(stream), 131071))
        expected = self.check(path, minimum=5000)
        seen, error, regular, total = by_blocks(path, 1 << 16)
        self.assertEqual((seen, error), (expected, None))
        self.assertGreaterEqual(total, 3)
        self.assertEqual(regular, total)

    def test_irregular_and_damaged_streams(self):
        """不规整与损坏的内容：读出的帧、停下的位置和报错都与逐帧读取相同。"""
        def frames(count: int, start: int = 0) -> list:
            """一串经典帧对象。参数: count为个数；start为起始序号。返回: 对象字节串的列表。异常: 无。"""
            return [blf_object(canblf.CAN_MESSAGE, classic(1, 0x321, bytes([index % 256] * 4)), 1_000_000 * (start + index))
                    for index in range(count)]
        good = frames(400)
        whole = b''.join(good)
        cases = {
            'garbage-between': (b''.join(good[:150]) + b'\xAA' * 9 + b''.join(good[150:]), canblf.BLFParseError, {}),
            'garbage-short': (b''.join(good[:150]) + b'\xAA' * 3 + b''.join(good[150:]), None, {}),
            'unknown-version': (b''.join(good[:100]) + blf_object(canblf.CAN_MESSAGE, classic(1, 0x321, b'\x01'), 5, version=7)
                                + b''.join(good[100:]), None, {}),
            # 对象头里写的长度比实际多4字节：python-can从写的长度之后找下一个标记，找不到而报错。
            'wrong-length': (b''.join(good[:100]) + blf_object(canblf.CAN_MESSAGE, b'', 5, declared=36) + b''.join(good[100:]),
                             canblf.BLFParseError, {}),
            # 经典帧对象只带8字节内容（少了数据段）：python-can照样按16字节取，取到的后半是下一个对象的开头。
            'undersized-frame': (b''.join(good[:100]) + blf_object(canblf.CAN_MESSAGE, classic(1, 0x321, b'')[:8], 5)
                                 + b''.join(good[100:]), None, {}),
            'cut-in-object': (whole[:-20], None, {}),
            'cut-in-header': (whole[:-41], None, {}),
            'trailing-bytes': (whole + b'\x00' * 5, None, {}),
            'trailing-garbage': (whole + b'\x55' * 30, canblf.BLFParseError, {}),
            'broken-container-header': (whole, struct.error, dict(raw_tail=b'LOBJ\x10\x00')),
            'wrong-container-mark': (whole, canblf.BLFParseError, dict(raw_tail=b'XXXX' + b'\x00' * 40)),
            'unknown-compression': (whole, None, dict(methods=(2, 9, 2), cuts=(4800, 9600))),
        }
        for name, (stream, error, options) in cases.items():
            with self.subTest(case=name):
                options = dict(options)
                options.setdefault('cuts', (len(stream) // 3, len(stream) // 3 + 777))
                self.check(self.write(name + '.blf', stream, **options), expect_error=error, minimum=100)

    def test_truncated_file(self):
        """文件在任意位置截断：两种读法读出的帧相同，报错相同。"""
        stream = b''.join(blf_object(canblf.CAN_MESSAGE, classic(1, 0x10 + index % 3, bytes([index % 256] * 8)), 2_000_000 * index)
                          for index in range(600))
        complete = self.write('complete.blf', stream, cuts=(5000, 12345, 20000)).read_bytes()
        generator = random.Random(3)
        for length in sorted(generator.sample(range(canblf.FILE_HEADER_SIZE + 40, len(complete)), 25)):
            path = self.root / f'truncated-{length}.blf'
            path.write_bytes(complete[:length])
            expected, error = by_frames(path)
            for block_bytes in (1, 500, 1 << 19):
                with self.subTest(length=length, block_bytes=block_bytes):
                    seen, caught, _, _ = by_blocks(path, block_bytes)
                    self.assertEqual(seen, expected)
                    self.assertEqual((type(caught), str(caught)), (type(error), str(error)))


class BLFReadBlockTests(unittest.TestCase):
    """读取器用整块扫描与逐帧读法交出相同的记录、相同的读取器状态和相同的报错。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='blf-read-blocks-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def stream_file(self, name: str, stamps, identifiers, channels=None) -> Path:
        """按给定的时间整数、报文ID和通道写一个文件。

        参数:
            name: 文件名。
            stamps: 各帧对象头里的时间（纳秒整数）。
            identifiers: 各帧的报文ID。
            channels: 各帧在文件里的通道号；省略时全为1。
        返回: 文件路径。
        异常: 写文件失败。
        """
        channels = channels or [1] * len(stamps)
        stream = b''.join(blf_object(canblf.CAN_MESSAGE, classic(channel, identifier, bytes([index % 256] * 8)), stamp)
                          for index, (stamp, identifier, channel) in enumerate(zip(stamps, identifiers, channels)))
        cuts = list(range(4001, len(stream), 4001))
        path = self.root / name
        path.write_bytes(file_header() + b''.join(container(stream[low:high]) for low, high in zip([0, *cuts], [*cuts, len(stream)])))
        return path

    def read(self, path: Path, blocks: bool, **options) -> tuple:
        """读一个文件，记下每条记录和它交出时读取器的状态。

        参数:
            path: BLF文件。
            blocks: 是否用整块扫描。
            options: 传给BLFRead的读法选项。
        返回: (逐条记录与状态的列表, 结束后的状态, (异常类型, 文字)或None, 是否用了整块扫描)。
        异常: 无（读取的异常作为结果返回）。
        """
        previous = os.environ.get('CHRONAXIS_BLF_BLOCKS')
        os.environ['CHRONAXIS_BLF_BLOCKS'] = '1' if blocks else '0'
        try:
            reader = BLFRead(BLFSpec(path), ResourceBudget(), **options)
        finally:
            if previous is None:
                del os.environ['CHRONAXIS_BLF_BLOCKS']
            else:
                os.environ['CHRONAXIS_BLF_BLOCKS'] = previous
        used = reader._blocks is not None

        def state() -> tuple:
            """读取器当前对外可见的事实。参数: 无。返回: 元组。异常: 无。"""
            return reader.count, reader.first_ns, reader.last_ns, reader.first_order_ns, reader.last_order_ns

        rows, error = [], None
        try:
            for record in reader:
                frame = record.frame
                rows.append((getattr(record, 'time_ns', None), record.sequence, frame.arbitration_id, frame.channel, bytes(frame.data), state()))
        except Exception as caught:
            error = (type(caught), str(caught))
        final = state()
        reader.close()
        return rows, final, error, used

    def compare(self, path: Path, **options) -> tuple:
        """两种读法逐项相同。参数: path为文件；options为读法选项。返回: 逐帧读法的(记录, 结束状态, 报错)。异常: AssertionError为不同。"""
        expected = self.read(path, False, **options)
        seen = self.read(path, True, **options)
        self.assertFalse(expected[3])
        self.assertTrue(seen[3])
        self.assertEqual(len(seen[0]), len(expected[0]))
        self.assertEqual(seen[:3], expected[:3])
        return expected[:3]

    def test_ordered_file(self):
        """时间不降的文件：目标帧之间跳过的帧按块计入，交出的记录与读取器状态和逐帧读法相同。"""
        generator = random.Random(11)
        stamps, moment = [], 0
        for _ in range(6000):
            moment += generator.choice((0, 1000, 250_000, 3_000_000))
            stamps.append(moment)
        identifiers = [generator.choice((0x1AC, 0x200, 0x201, 0x3E0, 0x7FF)) for _ in stamps]
        channels = [generator.choice((1, 1, 2)) for _ in stamps]
        path = self.stream_file('ordered.blf', stamps, identifiers, channels)
        for options in (dict(time_scope='source', time_check_all=True), dict(time_scope='source', time_check_all=False),
                        dict(time_scope='selected', time_check_all=False), dict(time_scope='none', time_check_all=False)):
            for channel in (0, 1, None):
                with self.subTest(channel=channel, **options):
                    rows, final, error = self.compare(path, emit_frame_ids=frozenset({0x1AC, 0x3E0}), channel=channel,
                                                      projection_only=True, **options)
                    self.assertIsNone(error)
                    self.assertGreater(len(rows), 500)
                    self.assertEqual(final[0], 6000)

    def test_target_absent_and_rare(self):
        """目标报文不存在或只有几帧：整块都是跳过的帧，帧数与首末时间仍与逐帧读法相同。"""
        stamps = [index * 1_000_000 for index in range(5000)]
        identifiers = [0x100 + index % 5 for index in range(5000)]
        identifiers[4321] = 0x1AC
        path = self.stream_file('rare.blf', stamps, identifiers)
        for wanted, count in ((frozenset({0x1AC}), 1), (frozenset({0x555}), 0)):
            with self.subTest(wanted=sorted(wanted)):
                rows, final, error = self.compare(path, emit_frame_ids=wanted, channel=0, projection_only=True,
                                                  time_scope='source', time_check_all=True)
                self.assertEqual((len(rows), error, final[0]), (count, None, 5000))
                self.assertEqual((final[1], final[2]), (self.read(path, False, emit_frame_ids=wanted, channel=0, projection_only=True,
                                                                  time_scope='source', time_check_all=True)[1][1:3]))

    def test_backward_times(self):
        """原始时间有回退：舍入成同一纳秒的不算回退，真正回退的在同一帧报同样的错。"""
        base = [index * 500_000 for index in range(3000)]
        identifiers = [0x1AC if index % 9 == 0 else 0x200 + index % 4 for index in range(3000)]
        cases = {}
        # 跳过的帧里有一帧比前一帧早：检查全部帧时报错，只检查目标帧时照常读完。
        late = list(base)
        late[1502] = late[1500]
        late[1501] = late[1500] + 400_000
        cases['skipped-backward'] = late
        # 目标帧比前面的目标帧还早：不论检查全部帧还是只检查目标帧都要报错。
        target = list(base)
        target[1503] = target[1000]
        target_ids = list(identifiers)
        target_ids[1503] = 0x1AC
        cases['target-backward'] = target
        # 相等的时间不算回退。
        equal = list(base)
        equal[2000] = equal[1999]
        cases['equal'] = equal
        for name, stamps in cases.items():
            path = self.stream_file(name + '.blf', stamps, target_ids if name == 'target-backward' else identifiers)
            for check_all in (True, False):
                with self.subTest(case=name, check_all=check_all):
                    rows, final, error = self.compare(path, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True,
                                                      time_scope='source', time_check_all=check_all)
                    if name == 'equal' or name == 'skipped-backward' and not check_all:
                        self.assertIsNone(error)
                    else:
                        self.assertIsNotNone(error)
                        self.assertIn('Time goes backwards', error[1])

    def test_times_beyond_convertible_range(self):
        """对象时间大到换算成纳秒会超出64位范围：不论落在跳过的帧还是目标帧上，两种读法在同一帧报同样的错。"""
        base = [index * 1_000_000 for index in range(1500)]
        identifiers = [0x1AC if index % 7 == 0 else 0x200 for index in range(1500)]
        huge = (1 << 63) + 12345
        for name, position in (('skipped', 1202), ('target', 1204), ('first', 0)):
            stamps = list(base)
            stamps[position] = huge
            path = self.stream_file(f'range-{name}.blf', stamps, identifiers)
            for check_all in (True, False):
                with self.subTest(case=name, check_all=check_all):
                    rows, final, error = self.compare(path, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True,
                                                      time_scope='source', time_check_all=check_all)
                    self.assertIsNotNone(error)
                    self.assertEqual(len(rows), sum(1 for index in range(position) if index % 7 == 0))

    def test_previous_file_boundary(self):
        """接着上一文件读：本文件第一帧早于上一文件结尾时，两种读法报同样的分卷交界错误。"""
        stamps = [index * 1_000_000 for index in range(2000)]
        identifiers = [0x1AC if index % 5 == 0 else 0x300 for index in range(2000)]
        path = self.stream_file('second.blf', stamps, identifiers)
        probe = self.read(path, False, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True, time_scope='source',
                          time_check_all=True, binary_time=False)
        first = probe[0][0][0]
        for previous, fails in ((first - 1, False), (first, False), (first + 5_000_000, True)):
            with self.subTest(previous=previous - first):
                rows, final, error = self.compare(path, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True,
                                                  time_scope='source', time_check_all=True, previous_order_ns=previous)
                self.assertEqual(error is not None, fails)

    def test_small_budget_keeps_frame_reading(self):
        """预算余量不足时保持逐帧读法，不因换读法而超预算。"""
        path = self.stream_file('budget.blf', [index * 1000 for index in range(50)], [0x1AC] * 50)
        budget = ResourceBudget(blf_module.BLOCK_HEADROOM)
        reader = BLFRead(BLFSpec(path), budget, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True)
        try:
            self.assertIsNone(reader._blocks)
            self.assertEqual(len(list(reader)), 50)
        finally:
            reader.close()
        roomy = ResourceBudget(blf_module.BLOCK_HEADROOM * 2)
        reader = BLFRead(BLFSpec(path), roomy, emit_frame_ids=frozenset({0x1AC}), channel=0, projection_only=True)
        try:
            self.assertIsNotNone(reader._blocks)
            self.assertEqual(len(list(reader)), 50)
        finally:
            reader.close()
        self.assertEqual((budget.ram_bytes, roomy.ram_bytes), (0, 0))


if __name__ == '__main__':
    unittest.main()
