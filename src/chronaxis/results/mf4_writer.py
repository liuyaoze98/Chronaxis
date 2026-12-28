"""写MF4文件（MDF 4.10）：块、压缩的定长记录组，以及CAN总线记录（MF4-01/B1）。

职责: MF4Output管文件结构：各组记录一边写一边压缩落盘，结束时写组与通道的说明并回填文件头；MF4FrameWriter在它上面写CAN帧，
    方法与BLFContainerWriter相同。写测量信号（decoded_mf4、signal_mf4）也用MF4Output。
输入: 可定位的二进制输出流、内存额度、可选线程池。输出: 已完成、每组单独存放、转置加deflate压缩的文件。
压缩: 记录按字节位置转置后压缩：同一字段的字节挨在一起，时间、报文ID这类变化慢的字节压得很小。各列直接按转置后的样子存放，不先拼成记录再转置。
约束: 时间是整数纳秒加1e-9的线性换算，读回来逐纳秒相同；结束之前文件不完整，由调用方放在暂存目录里，写完才移到正式位置。
"""
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
import struct
import time
import zlib

import numpy as np

from .._version import software_version
from .direct_frames import (EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE,
                            DirectExportUnsupported, FrameColumns)

BLOCK_BYTES = 1 << 20  # 一个压缩块解开后最多这么多字节（标准要求不超过4 MiB）。
_LEVEL = 1  # deflate级别：比6级快一倍多，文件只大一成多。
_WAITING = 8  # 最多同时压缩、排队等着写的块数。
_HEAD = 64 + 104  # 标识块与文件头块的字节数，先占位，结束时回填。
UNSIGNED, SIGNED, FLOAT, TEXT, BYTES = 0, 2, 4, 7, 10  # 通道的数据类型：小端无符号、有符号、浮点、UTF-8文字、字节串。
_BUS = 1 << 10  # 通道标志：总线事件的字段。


@dataclass(frozen=True, slots=True)
class MF4Field:
    """一个通道。name为名字；width为占几个字节；kind为数据类型（UNSIGNED等）；unit为单位；master为True表示时间通道（整数纳秒）；
    comment为说明；factor、offset为换算，物理值＝存的数×factor＋offset；labels为码到文字的对照（{整数: 文字}）或None，不在表里的数照样换算；
    parts为组成它的下级字段，各占其中一段，合起来等于width。"""
    name: str  # 通道名。
    width: int  # 占几个字节。
    kind: int = UNSIGNED  # 数据类型，取本模块的UNSIGNED、SIGNED、FLOAT等。
    unit: str = ''  # 单位，空文字表示不写。
    master: bool = False  # True表示时间通道（整数纳秒）。
    comment: str = ''  # 写进文件的说明。
    labels: 'dict | None' = None  # 码到文字的对照{整数: 文字}；None表示没有。
    parts: tuple = ()  # 组成它的下级字段，各占其中一段，合起来等于width。
    factor: float = 1  # 换算的系数，物理值＝存的数×factor＋offset。
    offset: float = 0  # 换算的偏移。


class _Group:
    """一组定长记录：按列收，攒满一块就交去压缩。"""

    def __init__(self, output: 'MF4Output', name: str, fields: Sequence, *, bus: bool, comment: str, gaps: bool) -> None:
        """参数: output (MF4Output): 所属文件；name (str): 组名；fields (Sequence): MF4Field，第一个是时间；bus (bool): 是不是CAN总线记录；comment (str): 说明；
            gaps (bool): 会不会有字段在某些记录里没有值，True时每条记录末尾带失效位。返回: None。异常: 无。"""
        self.output, self.name, self.fields, self.bus, self.comment = output, name, tuple(fields), bus, comment
        self.spare = (len(self.fields) + 6) // 8 if gaps else 0
        self.gaps = set()
        self.size = sum(field.width for field in self.fields) + self.spare
        self.rows = max(1, output.block_bytes // self.size)
        self.count = self._used = 0
        self._cells, self.blocks = None, []

    def add(self, columns: Sequence, count: int, gaps: Sequence = ()) -> None:
        """追加若干条记录。参数: columns (Sequence): 按记录里的先后，各列（可以把相邻几列合成一列）；第一维为条数，字节数合起来等于一条记录（不算失效位）；count (int): 条数；
            gaps (Sequence): (第几个字段, 布尔数组)，布尔数组里为True的记录没有这个字段的值；时间是第0个，不能没有。返回: None。异常: 额度与写文件错误。"""
        if self.spare:
            bits = np.zeros((count, self.spare), np.uint8)
            for place, missing in gaps:
                bits[:, (place - 1) // 8] |= missing.astype(np.uint8) << (place - 1) % 8
                self.gaps.add(place)
            columns = [*columns, bits]
        cells = []
        for column in columns:
            plain = np.ascontiguousarray(column)
            cells.append(plain.view(np.uint8).reshape(count, -1).T)
        done = 0
        while done < count:
            if self._cells is None:
                self.output.budget.reserve_ram(self.size * self.rows)
                self._cells = np.empty((self.size, self.rows), np.uint8)
            take = min(count - done, self.rows - self._used)
            at = 0
            for part in cells:
                self._cells[at:at + len(part), self._used:self._used + take] = part[:, done:done + take]
                at += len(part)
            self._used += take
            done += take
            if self._used == self.rows:
                self.flush()
        self.count += count

    def flush(self) -> None:
        """把攒着的记录交去压缩。参数: 无。返回: None。异常: 额度与写文件错误。"""
        if self._used:
            self.output.pack(self, self._cells[:, :self._used].tobytes())
            self._used = 0

    def release(self) -> None:
        """退还缓冲的额度。参数: 无。返回: None。异常: 无。"""
        if self._cells is not None:
            self._cells = None
            self.output.budget.release_ram(self.size * self.rows)


class MF4Output:
    """一个正在写的MF4文件。用法: 构造；group()建组并往组里add；finish()收尾。异常: 各方法都可能抛出磁盘额度与写文件错误。

    状态: end为已写到的位置（8的倍数）；waiting为交去压缩、还没有写盘的块，先交先写。
    """

    def __init__(self, stream: object, budget: object, *, pool: object = None, block_bytes: int = BLOCK_BYTES) -> None:
        """写入占位的文件头。

        参数: stream (object): 可定位的二进制输出流；budget (object): 内存与磁盘额度；pool (object): 可选线程池，用来同时压缩几块；
            block_bytes (int): 一个压缩块解开后最多几个字节，也是每组缓冲的大小；组很多时要小一些。返回: None。异常: 见类说明。"""
        self.stream, self.budget, self._pool, self.block_bytes = stream, budget, pool, block_bytes
        self.groups, self._waiting, self._shared = [], deque(), {}
        self.end = 0
        self._write(bytes(_HEAD))

    def _write(self, data: bytes) -> int:
        """在文件末尾写一段，补齐到8的倍数。参数: data (bytes): 内容。返回: 这一段的位置。异常: 见类说明。"""
        at, padding = self.end, -len(data) % 8
        self.budget.reserve_spool(len(data) + padding)
        self.stream.write(data)
        self.stream.write(bytes(padding))
        self.end = at + len(data) + padding
        return at

    def block(self, tag: bytes, links: Sequence = (), data: bytes = b'') -> int:
        """写一个块。参数: tag (bytes): 两个字母；links (Sequence): 指向别的块的位置，0为没有；data (bytes): 数据部分。返回: 块的位置。异常: 见类说明。"""
        return self._write(_block(tag, links, data))

    def text(self, value: str) -> int:
        """写一段文字，相同的只写一次。参数: value (str): 文字，可以为空。返回: 位置；空文字为0。异常: 见类说明。"""
        if not value:
            return 0
        if value not in self._shared:
            self._shared[value] = self.block(b'TX', data=value.encode('utf-8') + b'\0')
        return self._shared[value]

    def group(self, name: str, fields: Sequence, *, bus: bool = False, comment: str = '', gaps: bool = False) -> _Group:
        """新建一组记录，参数的细节见_Group。

        参数: name (str): 组名；fields (Sequence): 各通道（MF4Field），第一个是时间；bus (bool): True表示按总线记录写；comment (str): 组的说明；
            gaps (bool): True表示有的记录里有些通道没有值，每条记录另带失效位。
        返回: _Group。异常: 无；第一次add时才占内存。"""
        self.groups.append(_Group(self, name, fields, bus=bus, comment=comment, gaps=gaps))
        return self.groups[-1]

    def pack(self, group: _Group, raw: bytes) -> None:
        """压缩一块已转置的记录，排队写盘。参数: group (_Group): 所属的组；raw (bytes): 内容。返回: None。异常: 见类说明。"""
        self.budget.reserve_ram(len(raw))
        job = None if self._pool is None else self._pool.submit(zlib.compress, raw, _LEVEL)
        self._waiting.append((group, raw, job))
        if job is None or len(self._waiting) > _WAITING:
            self._store()

    def _store(self) -> None:
        """写出排在最前面的一块。参数: 无。返回: None。异常: 见类说明。"""
        group, raw, job = self._waiting.popleft()
        packed = zlib.compress(raw, _LEVEL) if job is None else job.result()
        self.budget.release_ram(len(raw))
        group.blocks.append(self.block(b'DZ', data=struct.pack('<2sBBIQQ', b'DT', 1, 0, group.size, len(raw), len(packed)) + packed))

    def close(self) -> None:
        """放弃或写完后退还全部内存额度；可以重复调用。参数: 无。返回: None。异常: 无。"""
        while self._waiting:
            _, raw, job = self._waiting.popleft()
            if job is not None:
                job.cancel()
            self.budget.release_ram(len(raw))
        for group in self.groups:
            group.release()

    def finish(self, start_ns: 'int | None', zone: 'tuple | None' = None) -> None:
        """写完剩余的记录与各组说明，回填文件头。没有记录的组不写。

        参数: start_ns (int | None): 记录开始的当地时刻，纳秒，按UTC数值解释；None表示没有日期；zone (tuple | None): None表示只知道是当地时刻；(分钟,)为当地时刻的时差；
            ()表示start_ns本来就是UTC，时差不知道。返回: None。异常: 见类说明；ValueError为开始时刻不能表示。
        """
        for group in self.groups:
            group.flush()
        while self._waiting:
            self._store()
        after = 0
        for group in reversed(self.groups):
            if group.count:
                after = self._describe(group, after)
        minutes, flags = (0, 1) if zone is None else (0, 0) if zone == () else (zone[0], 2)
        utc = 0 if start_ns is None else start_ns - minutes * 60 * 10 ** 9
        if start_ns is not None and utc <= 0:
            raise ValueError('MF4 cannot store a start time before 1970')
        note = f'<FHcomment><TX>created</TX><tool_id>Chronaxis</tool_id><tool_vendor>liuyaoze</tool_vendor><tool_version>{software_version()}</tool_version></FHcomment>'
        history = self.block(b'FH', (0, self.block(b'MD', data=note.encode('utf-8') + b'\0')), struct.pack('<QhhB3x', time.time_ns(), 0, 0, 0))
        head = struct.pack('<8s8s8s4xH30xHH', b'MDF     ', b'4.10    ', b'Chronax ', 410, 0, 0)
        head += _block(b'HD', (after, history, 0, 0, 0, 0), struct.pack('<QhhBBBxdd', utc, minutes, 0, flags, 0, 0, 0.0, 0.0))
        self.stream.seek(0)
        self.stream.write(head)
        self.stream.seek(self.end)
        self.close()

    def _describe(self, group: _Group, after: int) -> int:
        """写一组的说明：数据块清单、通道、通道组、数据组。参数: group (_Group): 一组，至少有一条记录；after (int): 下一个数据组的位置。返回: 数据组的位置。异常: 见类说明。"""
        listed = self.block(b'DL', (0, *group.blocks), struct.pack('<B3xIQ', 1, len(group.blocks), group.rows * group.size))
        data = self.block(b'HL', (listed,), struct.pack('<HB5x', 1, 1))
        source = self.block(b'SI', (self.text('CAN'), self.text('CAN'), 0), struct.pack('<BBB5x', 2, 2, 0)) if group.bus else 0
        places, at = [], 0
        for field in group.fields:
            places.append(at)
            at += field.width
        first = 0
        for index in range(len(places) - 1, -1, -1):
            first = self._channel(group.fields[index], places[index], first, group.bus, index - 1 if index in group.gaps else None)
        flags = 6 if group.bus else 0
        described = self.block(b'CG', (0, first, self.text(group.name), source, 0, self.text(group.comment)), struct.pack('<QQHH4xII', 0, group.count, flags, ord('.') if group.bus else 0, group.size - group.spare, group.spare))
        return self.block(b'DG', (after, described, data, 0), struct.pack('<B7x', 0))

    def _channel(self, field: MF4Field, at: int, after: int, bus: bool, gap: 'int | None' = None) -> int:
        """写一个通道与它的下级字段。

        参数: field (MF4Field): 声明；at (int): 在记录里的位置；after (int): 下一个通道的位置；bus (bool): 是不是总线记录；gap (int | None): 用第几个失效位，None为每条记录都有值。
        返回: 通道的位置。异常: 见类说明。"""
        part, inner = 0, at + field.width
        for item in reversed(field.parts):
            inner -= item.width
            part = self._channel(item, inner, part, bus)
        conversion = 0
        if field.master:
            conversion = self._linear(0, 1e-9)
        elif field.factor != 1 or field.offset != 0:
            conversion = self._linear(field.offset, field.factor)
        if field.labels:
            keys = sorted(field.labels)
            names = [self.text(field.labels[key]) for key in keys]
            # 最后一个链接管不在表里的数：有系数时照样换算，没有时就是原数。
            conversion = self.block(b'CC', (0, 0, 0, 0, *names, conversion), struct.pack('<BBHHHdd', 7, 0, 0, len(keys) + 1, len(keys), 0, 0) + struct.pack(f'<{len(keys)}d', *keys))
        fixed = struct.pack('<BBBBIIIIBBH6d', 2 if field.master else 0, 1 if field.master else 0, field.kind, 0, at, 8 * field.width, (_BUS if bus and not field.master else 0) | (0 if gap is None else 2), gap or 0, 0xFF, 0, 0, *([0.0] * 6))
        return self.block(b'CN', (after, part, self.text(field.name), 0, conversion, 0, self.text(field.unit), self.text(field.comment)), fixed)

    def _linear(self, offset: float, factor: float) -> int:
        """线性换算块，同样的换算只写一次。参数: offset (float): 偏移；factor (float): 系数。返回: 位置。异常: 见类说明。"""
        if (offset, factor) not in self._shared:
            self._shared[offset, factor] = self.block(b'CC', (0, 0, 0, 0), struct.pack('<BBHHHdddd', 1, 0, 0, 0, 2, 0, 0, offset, factor))
        return self._shared[offset, factor]


def _block(tag: bytes, links: Sequence, data: bytes) -> bytes:
    """拼一个块。参数: tag (bytes): 两个字母；links (Sequence): 各链接；data (bytes): 数据部分。返回: 字节。异常: 无。"""
    return struct.pack(f'<2s2s4xQQ{len(links)}Q', b'##', tag, 24 + 8 * len(links) + len(data), len(links), *links) + data


def _frame_fields(name: str, size: int, fast: bool) -> tuple:
    """一种帧的通道。参数: name (str): 如CAN_DataFrame；size (int): 数据字节数，0为不带数据；fast (bool): 是否带CAN FD的三个标志。返回: MF4Field的元组。异常: 无。"""
    places = [('BusChannel', 2, UNSIGNED), ('ID', 4, UNSIGNED), ('IDE', 1, UNSIGNED), ('Dir', 1, UNSIGNED), ('DLC', 1, UNSIGNED), ('DataLength', 1, UNSIGNED)]
    places += [(item, 1, UNSIGNED) for item in ('EDL', 'BRS', 'ESI') if fast] + [('DataBytes', size, BYTES)] * bool(size)
    parts = tuple(MF4Field(f'{name}.{item}', width, kind) for item, width, kind in places)
    return MF4Field('Timestamp', 8, unit='s', master=True), MF4Field(name, sum(part.width for part in parts), BYTES, parts=parts)


class MF4FrameWriter:
    """把CAN帧写成MF4总线记录；方法与BLFContainerWriter相同，只是write收的是帧字段。

    经典数据帧、CAN FD帧、远程帧、错误帧各成一组：经典帧每条不必留64个字节。各组内的先后不变；不同组里同一时刻的帧，读回来按这里的次序。
    """

    def __init__(self, stream: object, budget: object, *, pool: object = None, zone: 'tuple | None' = None) -> None:
        """参数: stream (object): 可写、可定位的文件；budget (object): 资源预算；pool (object): 压缩用的线程池；三项细节见MF4Output；
            zone (tuple | None): 见MF4Output.finish。返回: None。异常: 见MF4Output。"""
        self._output, self._zone = MF4Output(stream, budget, pool=pool), zone
        names = ((KIND_DATA, 'CAN_DataFrame', 8, False), (KIND_FD, 'CAN_DataFrame', 64, True), (KIND_REMOTE, 'CAN_RemoteFrame', 0, False), (KIND_ERROR, 'CAN_ErrorFrame', 64, True))
        self._groups = {kind: self._output.group(name, _frame_fields(name, size, fast), bus=True) for kind, name, size, fast in names}

    def write(self, rows: tuple, count: int) -> None:
        """追加一批帧。参数: rows (tuple): (FrameColumns, 帧型数组, 距开始时刻的int64纳秒数组)；count (int): 帧数，不使用。返回: None。
        异常: ValueError为远程帧没有DLC或通道超出范围；DirectExportUnsupported为特殊帧没有原帧或收发方向未知；其余见MF4Output。"""
        columns, kinds, stamps = rows
        special = kinds > KIND_REMOTE
        if (columns.flags[~special] & FLAG_REMOTE_NO_DLC).any():
            raise ValueError('A remote frame has no DLC, so it cannot be exported to MF4 without loss; export ASC instead, or give input with an explicit DLC')
        channel = columns.channel[~special]
        if channel.size and (int(channel.min()) < 1 or int(channel.max()) > 65535):
            raise ValueError('MF4 needs a channel number from 1 to 65535, so the writer does not change channels silently')
        found = np.unique(kinds).tolist()
        for kind in found:
            if len(found) == 1:
                chosen, moments = columns, stamps
            else:
                where = np.flatnonzero(kinds == kind)
                chosen, moments = columns.take(where), stamps[where]
            if kind > KIND_REMOTE:
                self._special(kind, chosen, moments)
            else:
                self._plain(kind, chosen, moments)

    def _plain(self, kind: int, columns: FrameColumns, stamps: np.ndarray) -> None:
        """追加经典数据帧或远程帧。参数: kind (int): 帧型；columns (FrameColumns): 帧字段；stamps (np.ndarray): 时间。返回: None。异常: 见MF4Output。"""
        length = np.minimum(columns.dlc, 8).astype(np.uint8) if kind == KIND_DATA else np.zeros(len(stamps), np.uint8)
        parts = [stamps.astype('<u8'), columns.channel.astype('<u2'), (columns.identifier & np.uint32(EXTENDED_BIT - 1)).astype('<u4'), (columns.identifier >> np.uint32(31)).astype(np.uint8),
                 (columns.flags & FLAG_TX).astype(np.uint8), columns.dlc.astype(np.uint8), length]
        if kind == KIND_DATA:
            # 只有前DataLength个字节有效，其余写0。
            data = columns.data[:, :8]
            if len(length) and int(length.min()) < 8:
                data = np.where(np.arange(8) < length[:, None], data, 0).astype(np.uint8)
            parts.append(data)
        self._groups[kind].add(parts, len(stamps))

    def _special(self, kind: int, columns: FrameColumns, stamps: np.ndarray) -> None:
        """追加CAN FD帧或错误帧。规整的CAN FD帧整批取字段；放了原帧的逐帧取自原帧。

        参数: kind (int): 帧型，KIND_FD或KIND_ERROR；columns (FrameColumns): 这些帧的字段列；stamps (np.ndarray): 各帧距开始时刻的纳秒。
        返回: None。异常: 见write。"""
        kept = columns.kept()
        if kind == KIND_ERROR and not kept.all():
            raise DirectExportUnsupported('A special frame has no original frame, so it cannot be written to MF4')
        channel = columns.channel[~kept]
        if channel.size and (int(channel.min()) < 1 or int(channel.max()) > 65535):
            raise ValueError('MF4 needs a channel number from 1 to 65535, so the writer does not change channels silently')
        records = np.zeros(len(stamps), _SPECIAL_ROW)
        if kind == KIND_FD:
            for name, values in (('stamp', stamps), ('channel', columns.channel), ('identifier', columns.identifier & np.uint32(EXTENDED_BIT - 1)),
                                 ('extended', columns.identifier >> np.uint32(31)), ('sending', columns.flags & FLAG_TX), ('dlc', columns.dlc),
                                 ('size', FD_SIZES[columns.dlc]), ('fast', 1), ('switch', (columns.flags & FLAG_BRS) != 0), ('passive', (columns.flags & FLAG_ESI) != 0)):
                records[name] = values
            records['data'][:, :columns.data.shape[1]] = columns.data
        packed = records.view(np.uint8).reshape(len(records), _SPECIAL.size)
        for row in np.flatnonzero(kept).tolist():
            frame = columns.special[row]
            if type(frame.channel) is not int or not 0 <= frame.channel < 65535:
                raise ValueError('MF4 needs a channel number from 1 to 65535, so the writer does not change channels silently')
            if frame.is_rx is None:
                raise DirectExportUnsupported('A special frame has an unknown direction')
            # CAN FD的dlc是字节数，换成能装下它的最小一档；错误帧照原样。
            code, size = frame.dlc, min(len(frame.data), 64)
            if kind == KIND_FD:
                code = int(np.searchsorted(FD_SIZES, frame.dlc))
                size = int(FD_SIZES[code])
            packed[row] = np.frombuffer(_SPECIAL.pack(int(stamps[row]), frame.channel + 1, frame.arbitration_id, bool(frame.is_extended_id), not frame.is_rx,
                                                      min(code, 255), size, bool(frame.is_fd), bool(frame.bitrate_switch), bool(frame.error_state_indicator),
                                                      bytes(frame.data[:64])), np.uint8)
        self._groups[kind].add([packed], len(records))

    def finish(self, start_ns: 'int | None', stop_ns: 'int | None') -> None:
        """收尾。参数: start_ns (int | None): 文件头的开始时刻（当地时刻，纳秒）；一帧都没有时为None；stop_ns (int | None): MF4不记，不使用。返回: None。异常: 见MF4Output.finish。"""
        self._output.finish(start_ns, self._zone)

    def close(self) -> None:
        """放弃时退还内存额度。参数: 无。返回: None。异常: 无。"""
        self._output.close()


_SPECIAL = struct.Struct('<QHIBBBBBBB64s')
_SPECIAL_ROW = np.dtype([('stamp', '<u8'), ('channel', '<u2'), ('identifier', '<u4'), ('extended', 'u1'), ('sending', 'u1'), ('dlc', 'u1'), ('size', 'u1'),
                         ('fast', 'u1'), ('switch', 'u1'), ('passive', 'u1'), ('data', 'u1', (64,))])  # 与_SPECIAL逐项相同，整批填写用。
