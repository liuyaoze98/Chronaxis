"""贡献块的有界二进制编码。浮点使用binary64，时间和记录序号保持整数。

同一帧多个贡献共享时间和记录位置；CRC检查暂存意外损坏。只处理本次会话
内部数据，不加载任意对象，不保存完整CAN帧或解码字典。
"""
import math
import struct
import zlib

ROWS = 1024
LIMIT = 262144
RAM = 4 * 1048576
HEADER = struct.Struct('<4sQQI')  # 固定版本、文件号、块号、帧数。
FRAME = struct.Struct('<qQI')
ENTRY = struct.Struct('<IdB')
CRC = struct.Struct('<I')


def encode(file_index, number, records):
    """编码一个有界块。参数: 文件号/块号/贡献记录。返回: bytes。
    异常: 超大块或非法数值；不会改成低精度或丢弃尾部。
    """
    payload = bytearray(HEADER.pack(b'CFS1', file_index, number, len(records)))
    if not 0 < len(records) <= ROWS:
        raise ValueError('Invalid contribution block record count')
    for timestamp, sequence, entries in records:
        payload.extend(FRAME.pack(timestamp, sequence, len(entries)))
        for metric, value, keep in entries:
            # 入选标志：1入选、0未入方向桶、2本帧输入无效已排除（FIX-INVALID-01/E2）。
            if type(value) is not float or not math.isfinite(value) or keep not in (True, False, None) or (
                    keep is not None and type(keep) is not bool):
                raise ValueError('A contribution must be a finite float64 with a selected flag (True/False/None)')
            payload.extend(ENTRY.pack(metric, value, 2 if keep is None else int(keep)))
        if len(payload) + CRC.size > LIMIT:
            raise ValueError('The contribution block is larger than the byte limit')
    payload.extend(CRC.pack(zlib.crc32(payload)))
    return bytes(payload)


def decode(payload, file_index, number, metric_count):
    """核验并逐帧解码。参数: bytes/预期身份/计算项数。返回: 记录生成器。
    异常: 身份、长度、CRC、序号、计算项或数值非法；不接受重复项。
    """
    if not HEADER.size + CRC.size <= len(payload) <= LIMIT:
        raise ValueError('Invalid contribution block length')
    magic, actual_file, actual_number, count = HEADER.unpack_from(payload)
    if (magic, actual_file, actual_number) != (b'CFS1', file_index, number) or not 0 < count <= ROWS:
        raise ValueError('The contribution block identity or count does not match')
    end = len(payload) - CRC.size
    if zlib.crc32(memoryview(payload)[:end]) != CRC.unpack_from(payload, end)[0]:
        raise ValueError('The contribution block failed its integrity check')
    offset = HEADER.size
    previous = -1
    for _ in range(count):
        if offset + FRAME.size > end:
            raise ValueError('The contribution block has no frame header')
        timestamp, sequence, size = FRAME.unpack_from(payload, offset)
        offset += FRAME.size
        if sequence <= previous or not 0 < size <= metric_count or offset + size * ENTRY.size > end:
            raise ValueError('Invalid contribution record order or count')
        previous = sequence
        entries = []
        seen = set()
        for _ in range(size):
            metric, value, keep = ENTRY.unpack_from(payload, offset)
            offset += ENTRY.size
            if metric >= metric_count or metric in seen or keep not in (0, 1, 2) or not math.isfinite(value):
                raise ValueError('Invalid contribution calculation or value')
            seen.add(metric)
            entries.append((metric, value, None if keep == 2 else bool(keep)))
        yield timestamp, sequence, tuple(entries)
    if offset != end:
        raise ValueError('The contribution block has a leftover tail')


def batches(stream):
    """按记录数及字节双上限切块。参数: 单文件贡献流。返回: 有限列表生成器。
    异常: 单帧超限；不会拆散同帧元数据或整文件载入。
    """
    block = []
    size = HEADER.size + CRC.size
    for record in stream:
        cost = FRAME.size + ENTRY.size * len(record[2])
        if cost + HEADER.size + CRC.size > LIMIT:
            raise ValueError('One frame\'s contribution is larger than the byte limit')
        if len(block) == ROWS or size + cost > LIMIT:
            yield block
            block = []
            size = HEADER.size + CRC.size
        block.append(record)
        size += cost
    if block:
        yield block
