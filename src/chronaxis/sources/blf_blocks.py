"""BLF文件的整块扫描：一次解出一批对象的头部字段，只为需要的帧建立消息对象。

职责: 顺序读取一个BLF文件的日志容器，解压后把连续几个容器的内容拼成一块，用数组运算一次找出这一块里
    全部对象的位置、类型、时间、通道和报文ID；调用方按通道和ID挑出需要的帧，只对这些帧建立`can.Message`。
    得到的帧序列（哪些对象算一帧、先后顺序、每帧的时间和各字段）与python-can的`BLFReader`逐帧读取相同。
输入: 已由`can.BLFReader`读完文件头的二进制文件句柄（位置在文件头之后）与该读取器给出的起始时间。
输出: `BLFBlock`序列；每块给出帧数、各帧的秒、通道、报文ID三列，以及按下标建立原消息的方法。
流程: 读容器并解压 -> 拼块 -> 按四种字节对齐找全部"LOBJ"标记 -> 核对标记首尾相接（规整）-> 取字段。
    任何一处不规整（标记落在别的对象内部、对象头版本未知、对象长度不够放下其类型的字段等）时，这一块改由
    `_walk`逐对象处理；`_walk`与python-can的`_parse_data`逐句对应，报错和告警也相同。
依赖与副作用: 依赖numpy、zlib与python-can的`Message`、`BLFParseError`；只读文件，不关闭文件；不写日志以外的东西。
约束: 不改变python-can读出的任何帧内容；对象跨容器时与python-can一样留到下一块；文件在对象中间结束时
    与python-can一样丢掉不完整的对象。读容器时出错（文件头截断、标记不对、解压失败）先把已读到的内容交出，
    再把原错误抛出，使出错之前的帧与逐帧读取时一样先到达调用方。
"""
import logging
import struct
import zlib
from decimal import Decimal
from typing import BinaryIO, Iterator

import numpy as np

# 以下结构与常量取自BLF格式本身，与python-can（can/io/blf.py）中的定义逐项相同。
_OBJ_HEADER_BASE = struct.Struct('<4sHHLL')  # 标记"LOBJ"、头长度、头版本、对象长度、对象类型。
_OBJ_HEADER_V1 = struct.Struct('<LHHQ')  # 标志、客户端序号、对象版本、时间。
_OBJ_HEADER_V2 = struct.Struct('<LBxHQ8x')  # 标志、时间状态、对象版本、时间、原始时间。
_LOG_CONTAINER = struct.Struct('<H6xL4x')  # 压缩方式、解压后长度。
_CAN_MSG = struct.Struct('<HBBL8s')  # 通道、标志、DLC、报文ID、数据。
_CAN_FD_MSG = struct.Struct('<HBBLLBBB5x64s')
_CAN_FD_MSG_64 = struct.Struct('<BBBBLLLLLLLHBBL')
_CAN_ERROR_EXT = struct.Struct('<HHLBBBxLLH2x8s')
_CAN_MESSAGE, _LOG_CONTAINER_TYPE, _CAN_ERROR_EXT_TYPE, _CAN_MESSAGE2, _CAN_FD_MESSAGE, _CAN_FD_MESSAGE_64 = 1, 10, 73, 86, 100, 101
_NO_COMPRESSION, _ZLIB_DEFLATE = 0, 2
_CAN_MSG_EXT, _REMOTE_FLAG, _DIR = 0x80000000, 0x80, 0x1
_TEN_MICS, _ONE_NANS = Decimal('1e-5'), Decimal('1e-9')
_SIGNATURE = b'LOBJ'
_SIGNATURE_WORD = int.from_bytes(_SIGNATURE, 'little')
_EXACT_FLOAT_LIMIT = 1 << 53  # 小于该值的整数换成float64没有舍入，除法结果才与十进制换算逐位相同。
# 各帧类型在对象头之后要读的字节数；对象比这短时python-can会读到后面的对象里，交给逐对象处理。
_PAYLOAD_BYTES = {_CAN_MESSAGE: _CAN_MSG.size, _CAN_MESSAGE2: _CAN_MSG.size, _CAN_ERROR_EXT_TYPE: _CAN_ERROR_EXT.size,
                  _CAN_FD_MESSAGE: _CAN_FD_MSG.size, _CAN_FD_MESSAGE_64: _CAN_FD_MSG_64.size}
_FRAME_TYPES = np.array(sorted(_PAYLOAD_BYTES), dtype=np.uint32)
# 头版本1的经典CAN帧：对象头32字节后依次是通道、标志、DLC、报文ID；一次取前40字节即可得到筛选要用的全部字段。
_HEAD = np.dtype([('signature', '<u4'), ('header_size', '<u2'), ('header_version', '<u2'), ('obj_size', '<u4'), ('obj_type', '<u4'),
                  ('flags', '<u4'), ('client', '<u2'), ('version', '<u2'), ('timestamp', '<u8'),
                  ('channel', '<u2'), ('message_flags', 'u1'), ('dlc', 'u1'), ('can_id', '<u4')])
_HEAD_OFFSETS = np.arange(_HEAD.itemsize, dtype=np.int64)
_HEAD_BY_STRIDE = {}


def _head_dtype(stride: int) -> np.dtype:
    """字段与`_HEAD`相同、每条记录占stride字节的类型：对象等距排列时可以不复制，直接把内容看成记录数组。

    参数: stride为相邻对象标记的间隔（字节），不小于40。
    返回: numpy结构化类型。
    异常: 无。
    """
    found = _HEAD_BY_STRIDE.get(stride)
    if found is None:
        if len(_HEAD_BY_STRIDE) > 256:
            _HEAD_BY_STRIDE.clear()
        found = _HEAD_BY_STRIDE[stride] = np.dtype({'names': list(_HEAD.names), 'formats': [_HEAD[name] for name in _HEAD.names],
                                                    'offsets': [_HEAD.fields[name][1] for name in _HEAD.names], 'itemsize': stride})
    return found


# 按对象类型查它在对象头之后要读的字节数；下标是对象类型，其余类型为0。
_PAYLOAD_LOOKUP = np.zeros(_CAN_FD_MESSAGE_64 + 1, dtype=np.int64)
for _kind, _bytes in _PAYLOAD_BYTES.items():
    _PAYLOAD_LOOKUP[_kind] = _bytes
_LOG = logging.getLogger('can.io.blf')  # 与python-can同一个记录器，未知对象头版本、未知压缩方式的告警去向不变。


def _dlc_to_length(dlc: int) -> int:
    """CAN FD的DLC换成数据字节数，与python-can的dlc2len相同。参数: dlc为0到15的整数。返回: 字节数。异常: 无。"""
    from can.util import dlc2len
    return dlc2len(dlc)


def _all_equal(values: np.ndarray, expected: int) -> bool:
    """数组各项是否都等于给定整数。参数: values为整数数组；expected为期望值。返回: 是否全部相等。异常: 无。"""
    return int(values.min()) == expected == int(values.max())


def _seconds(raw: int, flags: int, start: float) -> float:
    """按python-can的写法把对象时间换成秒。

    参数:
        raw: 对象头里的时间整数。
        flags: 对象头里的标志；等于1时单位是10微秒，否则是纳秒。
        start: 文件头给出的起始时间（秒）。
    返回: 秒（float）。
    异常: 无。
    """
    return float(Decimal(raw) * (_TEN_MICS if flags == 1 else _ONE_NANS)) + start


def seconds_to_ns(seconds: np.ndarray) -> np.ndarray:
    """把一批float秒换成整数纳秒，逐个与`convert_time(秒, 's')`相同（按这个float的精确二进制值、最近偶数舍入）。

    参数: seconds为float64数组，形状(N,)；须都是有限值。
    返回: int64数组，形状(N,)。
    异常: convert_time的原错误（换算后超出int64范围）。
    做法: float的值是“53位整数除以2的若干次方”。把它拆成整数秒和不足一秒的分子，分子乘十的九次方再除以同一个2的幂，
        商是纳秒、余数决定舍入；全程是64位整数运算，没有浮点舍入。不在常见范围内的值（不为正、小于约52万秒、
        不小于90亿秒）逐个交给convert_time。
    """
    from ..timebase.conversion import convert_time
    mantissa, exponent = np.frexp(seconds)
    shift = 53 - exponent.astype(np.int64)
    # shift不超过33时“不足一秒的分子”乘十的九次方不会超出int64；秒数小于90亿时整数秒乘十的九次方也不会。
    fast = (seconds > 0) & (shift >= 1) & (shift <= 33) & (seconds < 9.0e9)
    result = np.zeros(len(seconds), dtype=np.int64)
    whole_mantissa = np.ldexp(mantissa[fast], 53).astype(np.int64)
    bits = shift[fast]
    mask = (np.int64(1) << bits) - 1
    scaled = (whole_mantissa & mask) * 1_000_000_000
    part, remainder = scaled >> bits, scaled & mask
    half = np.int64(1) << (bits - 1)
    result[fast] = (whole_mantissa >> bits) * 1_000_000_000 + part + ((remainder > half) | ((remainder == half) & ((part & 1) == 1)))
    for index in np.flatnonzero(~fast).tolist():
        result[index] = convert_time(float(seconds[index]), 's').time_ns
    return result


def _message_at(data: bytes, position: int, start: float, message_type: type):
    """在给定位置按python-can的规则解出一个对象；是一帧时返回消息，否则返回None。

    参数:
        data: 解压后的一块内容。
        position: 对象标记"LOBJ"在data里的位置。
        start: 文件头给出的起始时间（秒）。
        message_type: python-can的Message类。
    返回: `can.Message`，或对象不是CAN帧时为None。
    异常: struct.error表示data里剩下的字节不够这个对象的字段（调用方按"数据不足"处理）。
    """
    _, header_size, header_version, obj_size, obj_type = _OBJ_HEADER_BASE.unpack_from(data, position)
    pos = position + _OBJ_HEADER_BASE.size
    if header_version == 1:
        flags, _, _, raw = _OBJ_HEADER_V1.unpack_from(data, pos)
        pos += _OBJ_HEADER_V1.size
    elif header_version == 2:
        flags, _, _, raw = _OBJ_HEADER_V2.unpack_from(data, pos)
        pos += _OBJ_HEADER_V2.size
    else:
        _LOG.warning('Unknown object header version (%d)', header_version)
        return None
    timestamp = _seconds(raw, flags, start)
    if obj_type in (_CAN_MESSAGE, _CAN_MESSAGE2):
        channel, flags, dlc, can_id, can_data = _CAN_MSG.unpack_from(data, pos)
        return message_type(timestamp=timestamp, arbitration_id=can_id & 0x1FFFFFFF, is_extended_id=bool(can_id & _CAN_MSG_EXT),
                            is_remote_frame=bool(flags & _REMOTE_FLAG), is_rx=not bool(flags & _DIR), dlc=dlc, data=can_data[:dlc],
                            channel=channel - 1)
    if obj_type == _CAN_ERROR_EXT_TYPE:
        members = _CAN_ERROR_EXT.unpack_from(data, pos)
        channel, dlc, can_id, can_data = members[0], members[5], members[7], members[9]
        return message_type(timestamp=timestamp, is_error_frame=True, is_extended_id=bool(can_id & _CAN_MSG_EXT),
                            arbitration_id=can_id & 0x1FFFFFFF, dlc=dlc, data=can_data[:dlc], channel=channel - 1)
    if obj_type == _CAN_FD_MESSAGE:
        channel, flags, dlc, can_id, _, _, fd_flags, valid_bytes, can_data = _CAN_FD_MSG.unpack_from(data, pos)
        return message_type(timestamp=timestamp, arbitration_id=can_id & 0x1FFFFFFF, is_extended_id=bool(can_id & _CAN_MSG_EXT),
                            is_remote_frame=bool(flags & _REMOTE_FLAG), is_fd=bool(fd_flags & 0x1), is_rx=not bool(flags & _DIR),
                            bitrate_switch=bool(fd_flags & 0x2), error_state_indicator=bool(fd_flags & 0x4),
                            dlc=_dlc_to_length(dlc), data=can_data[:valid_bytes], channel=channel - 1)
    if obj_type == _CAN_FD_MESSAGE_64:
        (channel, dlc, valid_bytes, _, can_id, _, fd_flags, _, _, _, _, _, direction, ext_data_offset, _) = _CAN_FD_MSG_64.unpack_from(data, pos)
        # 有效字节数可能大于对象里实际带的数据：不足的部分补0，与CANoe和python-can相同。
        length = min(valid_bytes, (ext_data_offset or obj_size) - header_size - _CAN_FD_MSG_64.size)
        offset = pos + _CAN_FD_MSG_64.size
        payload = data[offset:offset + length].ljust(valid_bytes, b'\x00')
        return message_type(timestamp=timestamp, arbitration_id=can_id & 0x1FFFFFFF, is_extended_id=bool(can_id & _CAN_MSG_EXT),
                            is_remote_frame=bool(fd_flags & 0x0010), is_fd=bool(fd_flags & 0x1000), is_rx=not direction,
                            bitrate_switch=bool(fd_flags & 0x2000), error_state_indicator=bool(fd_flags & 0x4000),
                            dlc=_dlc_to_length(dlc), data=payload, channel=channel - 1)
    return None


class BLFBlock:
    """一块内容里的全部CAN帧。

    字段:
        count: 这一块的帧数（python-can逐帧读取时会给出的消息个数）。
        seconds: 各帧的时间（秒，float64，长度count），与python-can给出的`timestamp`逐位相同。
        channel: 各帧的通道（int64，长度count），已按python-can的规则减1。
        arbitration_id: 各帧的报文ID（int64，长度count），已去掉扩展帧标记位。
        classic: 这一块的帧全是头版本1的经典CAN帧时为(标志, DLC, 带扩展位的原报文ID)三个长度count的数组，否则为None；
            供“按列统计全部帧”的读法（`inspect`）使用——标志的0x80位是远程帧、0x01位是发送，原报文ID的最高位是扩展帧。
    不变量: 三列与`message(index)`建立的消息一一对应；对象创建后不再修改。
    """

    __slots__ = ('count', 'seconds', 'channel', 'arbitration_id', 'classic', '_data', '_positions', '_messages', '_start', '_message_type')

    def __init__(self, seconds: np.ndarray, channel: np.ndarray, arbitration_id: np.ndarray, *, data: bytes | None = None,
                 positions: np.ndarray | None = None, messages: list | None = None, start: float = 0.0, message_type: type | None = None,
                 classic: tuple | None = None):
        """记下一块的三列与建立消息所需的内容。

        参数:
            seconds: 各帧的秒。
            channel: 各帧的通道。
            arbitration_id: 各帧的报文ID。
            data: 这一块解压后的内容；整块扫描得到的块才有。
            positions: 各帧对象标记在data里的位置；与data同时给出。
            messages: 逐对象处理时已经建好的全部消息；与data二选一。
            start: 文件头给出的起始时间（秒）。
            message_type: python-can的Message类。
            classic: 全是头版本1的经典CAN帧时的(标志, DLC, 原报文ID)，否则None。
        返回: None。
        异常: 无。
        """
        self.count = len(seconds)
        self.seconds, self.channel, self.arbitration_id = seconds, channel, arbitration_id
        self.classic = classic
        self._data, self._positions, self._messages = data, positions, messages
        self._start, self._message_type = start, message_type

    def payloads(self, indexes: np.ndarray) -> np.ndarray:
        """取若干经典CAN帧的8个数据字节（只在classic不为None的块上可用）。

        参数: indexes为帧下标数组（0到count-1）。
        返回: uint8数组，形状(len(indexes), 8)；每帧实际有效的字节数是它的DLC（不超过8）。
        异常: TypeError为这一块不是全经典帧（没有按位置取数据的依据）。
        头版本1的经典帧：对象头32字节，其后通道2、标志1、DLC 1、报文ID 4，再后面是8个数据字节。
        """
        if self.classic is None:
            raise TypeError('This block is not made of classic CAN frames only')
        starts = self._positions[indexes] + 40
        return np.frombuffer(self._data, np.uint8)[starts[:, None] + np.arange(8)]

    def message(self, index: int):
        """建立第index帧的`can.Message`。参数: index为0到count-1的下标。返回: 消息。异常: IndexError为下标越界。"""
        if self._messages is not None:
            return self._messages[index]
        return _message_at(self._data, int(self._positions[index]), self._start, self._message_type)


class BLFBlockScanner:
    """按块读一个BLF文件。

    状态: `_tail`是上一块末尾没有凑成完整对象的字节；`_finished`表示文件已读完；`_pending`是读容器时遇到、
        要等已读内容交出后再抛的错误。
    不变量: 各块的帧按文件顺序首尾相接，合起来就是python-can逐帧读取的全部帧。
    """

    def __init__(self, file: BinaryIO, start_timestamp: float, message_type: type, parse_error: type, *, block_bytes: int = 4 << 20):
        """接管已读完文件头的文件句柄。

        参数:
            file: 位置在BLF文件头之后的二进制文件。
            start_timestamp: `can.BLFReader`从文件头得到的起始时间（秒）。
            message_type: python-can的Message类。
            parse_error: python-can的BLFParseError类。
            block_bytes: 每块解压后内容的目标字节数；至少读一个容器，所以实际可能更大。
        返回: None。
        异常: ValueError为block_bytes不是正整数。
        """
        if type(block_bytes) is not int or block_bytes < 1:
            raise ValueError('block_bytes must be a positive integer')
        self._file, self._start, self._message_type, self._parse_error = file, start_timestamp, message_type, parse_error
        self._block_bytes = block_bytes
        self._tail = b''
        self._finished = False
        self._pending = None

    def __iter__(self) -> Iterator[BLFBlock]:
        """依次给出各块；没有帧的块不给出。返回: 迭代器。异常: 与python-can读同一文件时相同的错误。"""
        while not self._finished:
            data = self._fill()
            block = self._scan(data)
            if block is not None and block.count:
                yield block
            if self._pending is not None:
                error, self._pending = self._pending, None
                raise error

    def _fill(self) -> bytes:
        """读若干容器并解压，接在上一块的剩余字节之后。

        返回: 这一块要扫描的全部字节。
        异常: 不直接抛出；读容器时的错误记在`_pending`，由`__iter__`在交出本块之后抛出。
        """
        parts, size, read = [self._tail], len(self._tail), self._file.read
        first = True
        try:
            # 至少读一个容器：剩余字节本身已超过目标大小（一个对象特别大）时仍要前进。
            while first or size < self._block_bytes:
                first = False
                head = read(_OBJ_HEADER_BASE.size)
                if not head:
                    self._finished = True
                    break
                signature, _, _, obj_size, obj_type = _OBJ_HEADER_BASE.unpack(head)
                if signature != _SIGNATURE:
                    raise self._parse_error()
                body = read(obj_size - _OBJ_HEADER_BASE.size)
                read(obj_size % 4)
                if obj_type != _LOG_CONTAINER_TYPE:
                    continue
                method, _ = _LOG_CONTAINER.unpack_from(body)
                content = body[_LOG_CONTAINER.size:]
                if method == _ZLIB_DEFLATE:
                    content = zlib.decompressobj().decompress(content)
                elif method != _NO_COMPRESSION:
                    _LOG.warning('Unknown compression method (%d)', method)
                    continue
                parts.append(content)
                size += len(content)
        except BaseException as error:
            self._pending, self._finished = error, True
        return parts[0] if len(parts) == 1 else b''.join(parts)

    def _scan(self, data: bytes) -> BLFBlock | None:
        """取出一块里的全部帧，并记下没有凑成完整对象的剩余字节。

        参数: data为这一块的全部字节。
        返回: 这一块的帧；规整时用数组一次取出，否则逐对象处理。
        异常: 与python-can处理同样内容时相同的BLFParseError。
        """
        block = self._scan_regular(data)
        if block is None:
            block = self._walk(data)
        return block

    def _scan_regular(self, data: bytes) -> BLFBlock | None:
        """用数组一次取出一块里的全部帧；内容不规整时返回None，不改任何状态。

        参数: data为这一块的全部字节。
        返回: 帧块；不规整时为None。
        异常: 无。
        """
        size = len(data)
        if size < 8:
            # python-can在剩余不足8字节且找不到标记时等待更多内容；标记是否存在交给逐对象处理判断。
            return None
        found = self._runs(data, size)
        if found is None:
            found = self._marks(data, size)
            if found is None:
                return None
        marks, sizes, fields, last_end = found
        if not marks.size:
            self._tail = data[last_end:]
            return self._empty()
        versions, types = fields['header_version'], fields['obj_type']
        first_version = versions == 1
        if not first_version.all() and np.any(~first_version & (versions != 2)):
            # 未知的对象头版本：python-can逐个告警并跳过，交给逐对象处理。
            return None
        plain_type = (types == _CAN_MESSAGE) | (types == _CAN_MESSAGE2)
        if first_version.all() and plain_type.all():
            # 全是头版本1的经典CAN帧（最常见）：各列直接取，不需要筛选。
            if int(sizes.min()) < 48:
                return None
            self._tail = data[last_end:]
            return BLFBlock(self._frame_seconds(fields['timestamp'], fields['flags']), fields['channel'].astype(np.int64) - 1,
                            (fields['can_id'] & 0x1FFFFFFF).astype(np.int64), data=data, positions=marks, start=self._start,
                            message_type=self._message_type, classic=(fields['message_flags'], fields['dlc'], fields['can_id']))
        frames = plain_type | np.isin(types, _FRAME_TYPES)
        if not frames.any():
            self._tail = data[last_end:]
            return self._empty()
        plain = first_version & plain_type
        channel, can_id = fields['channel'].astype(np.int64), fields['can_id'].astype(np.int64)
        if int(sizes[plain].min(initial=48)) < 48:
            return None
        special = np.flatnonzero(frames & ~plain)
        if special.size:
            # 头版本2、CAN FD与错误帧：通道和报文ID的位置随头版本和对象类型变化，单独取。
            octets = np.frombuffer(data, np.uint8)
            kinds = types[special]
            payload = marks[special] + np.where(first_version[special], 32, 40)
            needed = payload - marks[special] + _PAYLOAD_LOOKUP[kinds]
            if np.any(sizes[special] < needed):
                # 对象比它的类型要读的字段短：python-can会读到后面的对象里，逐对象处理才能保持一致。
                return None
            wide = octets[payload].astype(np.int64) | (octets[payload + 1].astype(np.int64) << 8)
            channel[special] = np.where(kinds == _CAN_FD_MESSAGE_64, octets[payload].astype(np.int64), wide)
            can_id[special] = self._word(octets, payload + np.where(kinds == _CAN_ERROR_EXT_TYPE, 16, 4))
        self._tail = data[last_end:]
        # 夹着别的对象、但帧本身全是头版本1的经典帧时，同样给出原字段。
        classic = None if special.size else (fields['message_flags'][frames], fields['dlc'][frames], fields['can_id'][frames])
        return BLFBlock(self._frame_seconds(fields['timestamp'][frames], fields['flags'][frames]), channel[frames] - 1,
                        can_id[frames] & 0x1FFFFFFF, data=data, positions=marks[frames], start=self._start, message_type=self._message_type,
                        classic=classic)

    def _runs(self, data: bytes, size: int):
        """沿对象逐段前进：一段里各对象长度相同、间隔相同，整段直接看成记录数组（不复制、不逐个解包）。

        参数:
            data: 这一块的全部字节。
            size: data的长度，不小于8。
        返回: (各完整对象的标记位置, 各对象长度, 各字段的数组, 最后一个完整对象的结束位置)；
            遇到这里不处理的情形（对象不足40字节、段太碎、找不到下一个标记）时为None，由`_marks`按一般办法处理。
        异常: 无。
        依据: python-can每处理完一个对象，就从它的结束位置起在8字节内找下一个"LOBJ"。标记是4个各不相同的字节，
            两个标记不可能相距不到4字节，所以只要下一个标记在结束位置后4字节以内，找到的就是它，与别处有没有同样的字节无关。
        """
        position = data.find(_SIGNATURE, 0, 8)
        if position < 0:
            return None
        views, starts, strides, last_end, objects = [], [], [], 0, 0
        while True:
            if position + _OBJ_HEADER_BASE.size > size:
                break
            obj_size = int.from_bytes(data[position + 8:position + 12], 'little')
            if position + obj_size > size:
                break
            if obj_size < _HEAD.itemsize:
                return None
            following = data.find(_SIGNATURE, position + obj_size, position + obj_size + 8)
            if following < 0:
                # 这个对象完整，但后面找不到标记：只有剩余不足8字节时python-can才停下等更多内容，否则它在这里报错。
                if position + obj_size + 8 <= size:
                    return None
                stride, count = max(obj_size, _HEAD.itemsize), 1
            else:
                stride = following - position
                count = (size - position) // stride
            heads = np.frombuffer(data, _head_dtype(stride), count, position)
            if count > 1:
                same = (heads['signature'] == _SIGNATURE_WORD) & (heads['obj_size'] == obj_size)
                if not same.all():
                    count = int(np.argmin(same))
                    heads = heads[:count]
            views.append(heads)
            starts.append(position)
            strides.append(stride)
            objects += count
            last_end = position + (count - 1) * stride + obj_size
            if len(views) > 64 and objects < 8 * len(views):
                # 对象长短交错、每段只有几个：逐段前进不划算，改用一般办法。
                return None
            if following < 0:
                break
            position = data.find(_SIGNATURE, last_end, last_end + 8)
            if position < 0:
                if last_end + 8 <= size:
                    return None
                break
        if not views:
            return np.empty(0, np.int64), np.empty(0, np.int64), {}, 0
        if len(views) == 1:
            heads = views[0]
            marks = starts[0] + strides[0] * np.arange(heads.size, dtype=np.int64)
            return marks, heads['obj_size'].astype(np.int64), heads, last_end
        marks = np.concatenate([start + stride * np.arange(view.size, dtype=np.int64) for view, start, stride in zip(views, starts, strides)])
        fields = {name: np.concatenate([view[name] for view in views])
                  for name in ('header_version', 'obj_size', 'obj_type', 'flags', 'timestamp', 'channel', 'can_id', 'message_flags', 'dlc')}
        return marks, fields['obj_size'].astype(np.int64), fields, last_end

    def _marks(self, data: bytes, size: int):
        """一般办法：在整块里找出全部"LOBJ"标记，核对它们首尾相接，再按位置取各对象的字段。

        参数:
            data: 这一块的全部字节。
            size: data的长度，不小于8。
        返回: 与`_runs`相同的四项；内容不规整（标记落在别的对象内部、对象间隔超过4字节等）时为None。
        异常: 无。
        """
        found = []
        for shift in range(4):
            words = np.frombuffer(data, '<u4', (size - shift) // 4, shift)
            hits = np.flatnonzero(words == _SIGNATURE_WORD)
            if hits.size:
                found.append(hits * 4 + shift)
        if not found:
            return None
        marks = found[0] if len(found) == 1 else np.sort(np.concatenate(found))
        if marks[0] > 4:
            return None
        octets = np.frombuffer(data, np.uint8)
        # 对象头16字节不全的标记只可能在块尾：python-can找到它后因字节不够而停下，等更多内容。
        headed = int(np.searchsorted(marks, size - _OBJ_HEADER_BASE.size, 'right'))
        sizes = self._word(octets, marks[:headed] + 8)
        ends = marks[:headed] + sizes
        complete = ends <= size
        # 完整对象从头连续排到第一个不完整的对象为止；之后的内容留到下一块。
        total = headed if complete.all() else int(np.argmin(complete))
        if total == 0:
            return np.empty(0, np.int64), np.empty(0, np.int64), {}, 0
        sizes, ends = sizes[:total], ends[:total]
        if int(sizes.min()) < 32:
            return None
        # 每个完整对象之后4字节内必须紧跟下一个标记：这样标记不会落在别的对象内部，python-can逐个找到的就是这些标记。
        following = marks[1:total + 1]
        gaps = following - ends[:following.size]
        if gaps.size and (int(gaps.min()) < 0 or int(gaps.max()) > 4):
            return None
        last_end = int(ends[-1])
        if marks.size == total and last_end + 8 <= size:
            # 最后一个完整对象之后还有至少8字节却没有标记：python-can在这里报错。
            return None
        marks = marks[:total]
        if int(marks[-1]) + _HEAD.itemsize > size:
            # 最后一个对象不足40字节且贴着块尾：极少见，交给逐对象处理。
            return None
        return marks, sizes, octets[marks[:, None] + _HEAD_OFFSETS].view(_HEAD).reshape(total), last_end

    def _frame_seconds(self, raw: np.ndarray, flags: np.ndarray) -> np.ndarray:
        """把一批对象头里的时间换成秒，结果与python-can逐个用十进制换算的逐位相同。

        参数:
            raw: 各帧对象头里的时间整数（uint64数组）。
            flags: 各帧对象头里的标志（等于1时单位是10微秒，否则是纳秒）。
        返回: 各帧的秒（float64数组，已加上文件起始时间）。
        异常: 无。
        """
        seconds = raw.astype(np.float64)
        ten = flags == 1
        # 小于2的53次方的整数换成float64没有舍入，再做一次除法得到的就是十进制换算后最接近的float64。
        seconds = np.where(ten, seconds / 1e5, seconds / 1e9) if ten.any() else seconds / 1e9
        for index in np.flatnonzero(raw >= _EXACT_FLOAT_LIMIT):
            # 整数太大、换成float64已有舍入：这几帧改用与python-can相同的十进制换算。
            seconds[index] = float(Decimal(int(raw[index])) * (_TEN_MICS if flags[index] == 1 else _ONE_NANS))
        return seconds + self._start

    @staticmethod
    def _word(octets: np.ndarray, positions: np.ndarray) -> np.ndarray:
        """在任意位置读小端32位无符号整数。参数: octets为字节数组；positions为起始位置。返回: int64数组。异常: 无。"""
        return (octets[positions].astype(np.int64) | (octets[positions + 1].astype(np.int64) << 8)
                | (octets[positions + 2].astype(np.int64) << 16) | (octets[positions + 3].astype(np.int64) << 24))

    def _empty(self) -> BLFBlock:
        """没有帧的块。返回: 帧数为0的块。异常: 无。"""
        return BLFBlock(np.empty(0, np.float64), np.empty(0, np.int64), np.empty(0, np.int64), messages=[])

    def _walk(self, data: bytes) -> BLFBlock:
        """逐对象处理一块，步骤与python-can的`_parse_data`、`_parse_container`逐句对应。

        参数: data为这一块的全部字节。
        返回: 这一块的帧（消息已全部建好）。
        异常: BLFParseError为找不到下一个对象或标记不对。
        """
        messages, limit, pos, kept = [], len(data), 0, 0
        try:
            while True:
                kept = pos
                try:
                    pos = data.index(_SIGNATURE, pos, pos + 8)
                except ValueError:
                    if pos + 8 > limit:
                        break
                    raise self._parse_error('Could not find next object') from None
                obj_size = _OBJ_HEADER_BASE.unpack_from(data, pos)[3]
                next_pos = pos + obj_size
                if next_pos > limit:
                    break
                message = _message_at(data, pos, self._start, self._message_type)
                if message is not None:
                    messages.append(message)
                pos = next_pos
        except struct.error:
            # 剩下的字节不够一个结构：与python-can一样停在这个对象之前，等下一块。
            pass
        except BaseException as error:
            # 报错之前已解出的帧先交出，再抛出原错误（python-can是边解边给出的）。
            # 这里的错误出在已读内容里，位置早于读后续容器时记下的错误，所以以它为准。
            self._pending = error
            self._finished = True
        self._tail = data[kept:]
        return BLFBlock(np.array([message.timestamp for message in messages], dtype=np.float64),
                        np.array([message.channel for message in messages], dtype=np.int64),
                        np.array([message.arbitration_id for message in messages], dtype=np.int64), messages=messages)
