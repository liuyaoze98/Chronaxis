"""直接导出的BLF部分：解压容器并找出每个报文对象、原位改写对象时间、整批生成报文对象、压缩写出（FIX-EXPORT-01）。

BLF文件的结构（与python-can的读写一致）：144字节文件头，之后是一个个容器对象；每个容器里是一段压缩过的字节，
全部容器解压后首尾相接成一条“对象流”，流里是一个个对象（报文、错误帧、说明文字等），对象可以跨两个容器。
每个对象以16字节的基本头开始（标记LOBJ、头长、头版本、对象长度、对象类型），接着是含时间的对象头，再接内容。
读（BLFFileScanner）：逐个容器解压，顺着对象头往下走；连续的同类型同长度对象整批认出，用数组运算读出时间与字段；长短交错时
改为一次找出整块里的全部对象，按类型分组取字段。规整的CAN FD对象同样整批处理（MF4-01/E1），错误帧与不规整的CAN FD对象逐帧处理。
只认python-can会交出的五种报文对象（类型1、86为经典帧，73为错误帧，100、101为CAN FD帧），其余对象跳过，与它相同。
遇到认不出的结构抛DirectExportUnsupported，由调用方改走原有路径；文件内时间回退按原读取器的文字报错。
写：rewrite_blf_objects把选中的对象复制出来，只改时间单位标志和8字节时间；build_blf_objects把帧字段整批拼成报文对象，
字段取值与python-can写出的相同；BLFContainerWriter把对象流按128 KiB切成容器压缩写出，最后回填文件头。
时间常数的规则不在这里重写：构造时用原读取器BLFRead打开文件头，取它算出的平移与日期参照。
本模块读输入文件、往调用方给的输出流里写；不使用python-can读写报文。
"""

from datetime import date
from functools import partial
import io
import struct
import zlib

import numpy as np

from ..sources.blf import BLFRead, BLFSpec
from ..sources.blf_blocks import frame_fields, object_marks, place_field
from ..sources.raw_can import CANTextError
from ..timebase.conversion import convert_time
from .budget import _release_owned_ram, _reserve_owned_ram
from .direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE, FLAG_REMOTE_NO_DLC,
                            FLAG_TX, FrameBatch, FrameColumns, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE,
                            float_seconds_ns, gather_rows, record_view)

BLF_CHUNK_BYTES = 8 * 1024 * 1024  # 攒够这么多解压后的字节就处理一次。
_CHUNK_COST_FACTOR = 6  # 处理一块时按块大小的这个倍数预约内存。
CONTAINER_BYTES = 128 * 1024  # 写出时每个容器装的对象流字节数，与python-can相同。
_WRITE_BATCH = 32  # 攒够这么多个容器一起压缩。
_FILE_HEADER = struct.Struct('<4sLBBBBBBBBQQLL8H8H')
_FILE_HEADER_BYTES = 144
_OBJECT_BASE = struct.Struct('<4sHHLL')
_CONTAINER = struct.Struct('<H6xL4x')
_OBJECT_TIME = struct.Struct('<LHHQ')  # 版本1对象头的后半：时间单位标志、两个保留字段、时间。
_ERROR_BODY = struct.Struct('<HHLBBBxLLH2x8s')  # 类型73错误帧的内容：通道、长度、标志、错误码、位置、DLC、帧长、ID、扩展标志、数据。
_FD_BODY = struct.Struct('<HBBLLBBB5x64s')  # 类型100 CAN FD帧的内容：通道、标志、DLC、ID、帧长、位数、FD标志、有效字节数、数据。
_TYPE_CONTAINER = 10
_FRAME_TYPES = {1: 16, 86: 16, 73: 32, 100: 84, 101: 40}  # 报文对象类型与对象头之后最少要有的字节数。
# 对象头版本对应的头长（含16字节基本头）：版本1为32字节，版本2多8字节的原始时间，共40字节；时间都在对象开头起第24字节。
# 与读取库相同，内容的位置按版本定，不看对象里自己写的头长。
_HEADER_BYTES = {1: 32, 2: 40}
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_MESSAGE = np.dtype([('signature', 'S4'), ('header_size', '<u2'), ('header_version', '<u2'), ('object_size', '<u4'),
                     ('object_type', '<u4'), ('time_flags', '<u4'), ('client_index', '<u2'), ('object_version', '<u2'),
                     ('timestamp', '<u8'), ('channel', '<u2'), ('flags', 'u1'), ('dlc', 'u1'), ('identifier', '<u4'),
                     ('data', 'u1', (8,))])  # 类型1的经典报文对象，48字节，逐字段与python-can写出的相同。
_FD_MESSAGE = np.dtype(_MESSAGE.descr[:-1] + [('frame_length', '<u4'), ('bit_count', 'u1'), ('fd_flags', 'u1'), ('valid', 'u1'), ('reserved', 'V5'),
                                              ('data', 'u1', (64,))])  # 类型100的CAN FD报文对象，116字节，同上。
_CHECK_RUNS = 64  # 每遇到这么多段同长度对象，看一次是不是太碎。


def _strided(data, offset, stride, count, dtype):
    """把字节串里等间隔的定长字段看成一个数组（不复制）。

    参数: data为bytes；offset为第一个字段的位置；stride为相邻两个字段的间隔；count为个数；dtype为字段类型（可带形状）。
    返回: 只读数组，长度count。异常: 无；调用方保证最后一个字段不越界。
    """
    return np.ndarray(shape=(count,), dtype=dtype, buffer=data, offset=offset, strides=(stride,))


class BLFFileScanner:
    """按块读一个BLF文件，交出一批一批的帧；并给出本文件的时间常数。

    key_base为归并用的分析时间基准（对象时间加它），out_base为导出时钟基准（对象时间加它），
    anchor_ns为日期参照（没有日期时为None）。analysis_ns()给出与逐帧读取逐位相同的分析时间，用来按范围筛选；
    它带读取库浮点秒的舍入（1微秒以内），key_base则不带，这样跨文件归并的先后与写出时间的先后一致。
    """

    def __init__(self, spec, budget, *, want_columns=False, chunk_bytes=BLF_CHUNK_BYTES, check_cancel=None, pool=None):
        """打开文件头并确定时间常数。

        参数: spec为BLFSpec；budget为共享资源账本；want_columns为True时每批带帧字段（跨格式导出用）；
            chunk_bytes为每次处理的解压后字节数；check_cancel为可选的无参取消回调；pool为可选线程池，用来同时解压多个容器。
        返回: None。异常: DirectExportUnsupported为原读取器不能打开或确定时间（含absolute读取缺日期）；TypeError为spec类型不对。
        """
        if type(spec) is not BLFSpec:
            raise TypeError('BLFFileScanner needs a BLFSpec')
        self.spec, self._budget, self._want_columns = spec, budget, want_columns
        self._chunk_bytes, self._check_cancel, self._pool = int(chunk_bytes), check_cancel, pool
        self._held_cost = self._chunk_cost = 0
        self.frames = 0  # 已交出的帧数，也是报错时的原记录序号。
        self.empty = False
        try:
            probe = BLFRead(spec, budget, retain_source_time=True)
        except Exception as error:
            raise DirectExportUnsupported(str(error)) from error
        try:
            start = getattr(probe._reader, 'start_timestamp', 0)
            shift, anchor = probe.time_shift_ns, probe.anchor_ns
            self._export_delta = probe._export_delta
            self.anchor_has_fraction = probe.anchor_has_fraction
        finally:
            probe.close()
        self._start_seconds, self._shift_ns, self.anchor_ns = float(start), shift, anchor
        converted = convert_time(start, 's').time_ns if start else 0
        exact = round(start * 1000) * 10**6 if start else 0
        # 写了start且按absolute读取时，分析平移里已经减去浮点换算的起点，两者相加是干净的整数；
        # 其余情况用文件头的毫秒精确值代替浮点换算值，去掉1微秒以内的尾数。
        clean = converted if spec.start_ns is not None and spec.timezone_offset_minutes is not None else exact
        self.key_base = shift + clean
        self.out_base = anchor if anchor is not None else spec.file_offset_ns

    def analysis_ns(self, stamp_ns):
        """把对象时间换成分析时间，与逐帧读取逐位相同。

        参数: stamp_ns为int64数组（纳秒）。返回: int64数组。异常: DirectExportUnsupported为时间超出换算范围。
        读取库的算法是“对象时间换成浮点秒，加上文件头开始时刻的浮点秒”，原读取器再把这个浮点秒精确换回纳秒并加平移。
        """
        return float_seconds_ns(stamp_ns.astype(np.float64) / 1e9 + self._start_seconds) + self._shift_ns

    def rebuild_delta(self, legacy: bool) -> int:
        """给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差逐位相同。

        参数: legacy为True表示来源走旧BLF链（can_blf）：它的导出时钟是读取库的浮点秒直接换成纳秒，差值就是分析平移取反；
            否则是新读取器BLFRead的记录时钟，差值为它的导出差值减分析平移（含文件头毫秒值与浮点换算值之差）。
        返回: int纳秒。异常: 无。
        报文重建用这个差判断相邻两帧能否插值（两帧的差不同即不插值），所以这里照逐帧读取的算法取值，不用去掉尾数的时间常数。
        """
        return -self._shift_ns if legacy else self._export_delta - self._shift_ns

    def frame_line(self, batch: FrameBatch, index: int, ordinal: int) -> None:
        """给出一帧的物理行号；BLF是二进制记录，没有行号（原读取器报错时也写“二进制记录”）。
        参数: batch不使用；index不使用；ordinal不使用。返回: None。异常: 无。"""
        return None

    def batches(self):
        """从头读文件，逐块交出FrameBatch（可能为空批）。

        参数: 无。返回: 生成器。异常: DirectExportUnsupported为文件结构不在直接导出范围内；
            CANTextError为文件内时间回退；OSError为读文件失败；取消回调的异常原样传出。
        """
        state = {'last': None}
        _reserve_owned_ram(self, self._chunk_bytes * _CHUNK_COST_FACTOR, '_chunk_cost')
        try:
            with self.spec.path.open('rb') as stream:
                head = stream.read(_FILE_HEADER.size)
                if len(head) < _FILE_HEADER.size or head[:4] != b'LOGG':
                    raise DirectExportUnsupported('Not a BLF file')
                stream.seek(_FILE_HEADER.unpack(head)[1])
                tail, blobs, pending = b'', [], 0
                while True:
                    if self._check_cancel is not None:
                        self._check_cancel()
                    base = stream.read(_OBJECT_BASE.size)
                    if not base:
                        break
                    if len(base) < _OBJECT_BASE.size or base[:4] != b'LOBJ':
                        raise DirectExportUnsupported('The BLF file layer is not a complete object header')
                    _, _, _, size, kind = _OBJECT_BASE.unpack(base)
                    body = stream.read(size - _OBJECT_BASE.size)
                    stream.read(size % 4)
                    if kind != _TYPE_CONTAINER:
                        continue
                    if len(body) < size - _OBJECT_BASE.size or len(body) < _CONTAINER.size:
                        raise DirectExportUnsupported('Incomplete BLF container')
                    method, declared = _CONTAINER.unpack_from(body)
                    if method not in (0, 2):
                        raise DirectExportUnsupported('Unknown BLF container compression')
                    blobs.append((method, body[_CONTAINER.size:]))
                    pending += declared if method else len(body) - _CONTAINER.size
                    if pending >= self._chunk_bytes:
                        batch, tail = self._walk(tail, blobs, state, final=False)
                        blobs, pending = [], 0
                        yield batch
                batch, tail = self._walk(tail, blobs, state, final=True)
                yield batch
        finally:
            _release_owned_ram(self, self._chunk_cost, '_chunk_cost')

    def _inflate(self, blobs):
        """解压一组容器。参数: blobs为(压缩方式, 字节)列表。返回: bytes列表。异常: DirectExportUnsupported为压缩数据损坏。"""
        packed = [data for method, data in blobs if method == 2]
        try:
            plain = iter(list(self._pool.map(zlib.decompress, packed)) if self._pool is not None and len(packed) > 1
                         else [zlib.decompress(data) for data in packed])
        except zlib.error as error:
            raise DirectExportUnsupported('Failed to decompress a BLF container') from error
        return [next(plain) if method == 2 else data for method, data in blobs]

    def _walk(self, tail, blobs, state, final):
        """解压一组容器，接在上一块剩下的字节后面，找出其中完整的报文对象。

        参数: tail为上一块末尾不完整的对象字节；blobs为本块的容器；state为跨块状态（上一帧的时间）；final为文件是否已读完。
        返回: (FrameBatch, 本块末尾不完整的对象字节)。异常: 同batches()。
        """
        data = b''.join([tail, *self._inflate(blobs)])
        groups, position, ordered = self._locate(data)
        parts = [self._fields(data, *group) for group in groups]
        if not parts:
            empty = np.empty(0, dtype=np.int64)
            return FrameBatch(empty, np.empty(0, dtype=np.uint8), buffer=np.empty(0, dtype=np.uint8), start=empty,
                              length=empty, columns=FrameColumns.empty(0) if self._want_columns else None), data[position:]
        starts, lengths = (np.concatenate([group[index] for group in groups]) for index in (3, 4))
        stamp, kinds = (np.concatenate([part[index] for part in parts]) for index in (0, 1))
        columns = FrameColumns.concatenate([part[2] for part in parts]) if self._want_columns else None
        if not ordered:
            # 按类型分组取的字段，换回文件里的先后。
            order = np.argsort(starts)
            starts, lengths, stamp, kinds = starts[order], lengths[order], stamp[order], kinds[order]
            columns = None if columns is None else columns.take(order)
        previous = np.empty(stamp.size, dtype=np.int64)
        previous[0] = stamp[0] if state['last'] is None else state['last']
        previous[1:] = stamp[:-1]
        backward = np.flatnonzero(stamp < previous)
        if backward.size:
            raise CANTextError(self.spec.path, None, f'Time goes backwards at record {self.frames + int(backward[0])}')
        state['last'] = int(stamp[-1])
        self.frames += int(stamp.size)
        batch = FrameBatch(stamp, kinds, buffer=np.frombuffer(data, dtype=np.uint8), start=starts, length=lengths, columns=columns)
        return batch, (b'' if final else data[position:])

    def _locate(self, data: bytes):
        """找出一块里的全部报文对象，分成若干组，每组的对象类型与头版本相同。

        参数: data为一块解压后的字节。
        返回: (各组, 最后一个完整对象的结束位置, 各组首尾相接后是否就是文件里的先后)；一组为(取字段的函数, 对象类型, 头长, 各对象的起点, 各对象的长度)，
            取字段的函数为read(位置, numpy类型)，给出各对象里从该位置起的一条记录，位置从对象开头算起。
        异常: DirectExportUnsupported为找不到下一个对象或对象长度不对。
        """
        total = len(data)
        position, groups, runs, objects = 0, [], 0, 0
        while True:
            # 下一个对象头在上一个对象结束处起8个字节以内（中间是对齐填充）。
            found = data.find(b'LOBJ', position, position + 8)
            if found < 0:
                if position + 8 > total:
                    break
                raise DirectExportUnsupported('The next object cannot be found in the BLF object stream')
            if found + _OBJECT_BASE.size > total:
                break
            _, _, version, size, kind = _OBJECT_BASE.unpack_from(data, found)
            if size < _OBJECT_BASE.size:
                raise DirectExportUnsupported('Wrong BLF object length')
            if found + size > total:
                break
            # 连续的同类型同长度对象：后面每隔stride字节的16字节基本头与当前的完全相同，就整批认下。
            # 先比一小段，全部相同再加长；长短交错的文件不必每换一次长度就把整块比一遍。
            stride = size + size % 4
            count, step = 1, 16
            room = (total - found - size) // stride
            while room >= count:
                some = min(step, room - count + 1)
                same = (_strided(data, found + count * stride, stride, some, (np.uint8, 16))
                        == np.frombuffer(data, dtype=np.uint8, count=16, offset=found)).all(axis=1)
                different = np.flatnonzero(~same)
                if different.size:
                    count += int(different[0])
                    break
                count, step = count + some, step * 16
            position = found + (count - 1) * stride + size
            runs, objects = runs + 1, objects + count
            # 不是报文对象，或对象头版本不认识的，与读取库一样跳过。
            if kind in _FRAME_TYPES and version in _HEADER_BYTES:
                groups.append((partial(_run_field, data, found, stride, count), kind, _HEADER_BYTES[version],
                               found + np.arange(count, dtype=np.int64) * stride, np.full(count, size, dtype=np.int64)))
            if runs == _CHECK_RUNS:
                if objects < 8 * runs and (scattered := self._scattered(data)) is not None:
                    return *scattered, False
                runs = objects = 0
        return groups, position, True

    def _scattered(self, data: bytes):
        """对象长短交错时的找法：一次找出整块里的全部对象，按类型与头版本分组。

        参数: data为一块解压后的字节，同_locate。返回: (各组, 最后一个完整对象的结束位置)，组的内容同_locate；对象不是首尾相接时为None，由_locate接着逐段往下走。
        异常: 无。
        """
        located = object_marks(data, len(data))
        if located is None or not located[0].size:
            return None
        marks, sizes, position = located
        # 对象类型在第12字节起（4字节），头版本在第6字节起（2字节）；不认识的类型与版本不进任何一组。
        kinds, versions = record_view(data, '<u4')[marks + 12], record_view(data, '<u2')[marks + 6]
        groups = []
        for kind in _FRAME_TYPES:
            for version, header in _HEADER_BYTES.items():
                rows = np.flatnonzero((kinds == kind) & (versions == version))
                if rows.size:
                    groups.append((partial(place_field, data, marks[rows]), kind, header, marks[rows], sizes[rows]))
        return groups, position

    def _fields(self, data: bytes, read: object, kind: int, header: int, starts: np.ndarray, sizes: np.ndarray):
        """取出一组对象的时间、帧型与各字段。

        参数: data为一块解压后的字节；read为取字段的函数，见_locate；kind为对象类型；header为对象头的字节数；starts为各对象的起点；
            sizes为各对象的长度；后五项是_locate给出的一组。
        返回: (对象时间int64纳秒, 帧型uint8, FrameColumns或None)。
        异常: DirectExportUnsupported为对象比它的类型需要的短、时间太大，或读取库不认其中的特殊帧。
        """
        if int(sizes.min()) < header + _FRAME_TYPES[kind]:
            raise DirectExportUnsupported('A BLF frame object is shorter than its type needs')
        stamp = read(24, '<u8')
        stamp = np.where(read(16, '<u4') == 1, stamp * np.uint64(10000), stamp)
        if (stamp >= np.uint64(2**53)).any():
            raise DirectExportUnsupported('A BLF object time is out of the range direct export can convert')
        stamp, count = stamp.astype(np.int64), int(sizes.size)
        kinds, columns, regular = frame_fields(data, read, kind, header, starts, sizes, self._want_columns)
        # 不规整的CAN FD帧与错误帧：同格式导出整个保留，不看内容；跨格式导出时请读取库解释出原帧，写出时逐帧处理。
        if self._want_columns and (kind == 73 or not regular.all()):
            rows = np.arange(count) if kind == 73 else np.flatnonzero(~regular)
            frames = _library_frames([data[start:start + size] for start, size in zip(starts[rows].tolist(), sizes[rows].tolist())])
            columns.special = np.full(count, None, dtype=object)
            columns.special[rows] = frames
            for values in (columns.channel, columns.identifier, columns.flags, columns.dlc):
                values[rows] = 0
        return stamp, kinds, columns


def _run_field(data: bytes, found: int, stride: int, count: int, offset: int, dtype: object):
    """等间隔排列的一段对象里取一个字段。参数: data为bytes；found为第一个对象的起点；stride为间隔；count为个数；offset为字段在对象里的位置；
    dtype为字段类型。返回: 只读数组（不复制）。异常: 无。"""
    return _strided(data, found + offset, stride, count, dtype)


def _library_frames(objects):
    """让读取库解释若干个不常见的报文对象（错误帧、CAN FD），得到与逐帧读取相同的原帧。

    参数: objects为对象字节的列表（每个含完整对象头，不含对齐字节）。返回: LegacyRawFrame列表，与objects逐个对应。
    异常: DirectExportUnsupported为读取库不认这些对象，或解释出来的帧数不符。
    做法: 把这些对象放进一个不压缩的容器、配上文件头，在内存里交给python-can的BLFReader读；只用它的公开接口。
    """
    import can
    from ..legacy.worker import _frame
    body = b''.join(item + bytes(len(item) % 4) for item in objects)
    size = _OBJECT_BASE.size + _CONTAINER.size + len(body)
    container = b''.join((_OBJECT_BASE.pack(b'LOBJ', _OBJECT_BASE.size, 1, size, _TYPE_CONTAINER), _CONTAINER.pack(0, len(body)),
                          body, bytes(size % 4)))
    header = _FILE_HEADER.pack(b'LOGG', _FILE_HEADER_BYTES, 5, 0, 0, 0, 2, 6, 8, 1, _FILE_HEADER_BYTES + len(container),
                               _FILE_HEADER_BYTES + size, len(objects), 0, *((0,) * 16)).ljust(_FILE_HEADER_BYTES, b'\x00')
    try:
        with can.BLFReader(io.BytesIO(header + container)) as reader:
            frames = [_frame(message) for message in reader]
    except Exception as error:
        raise DirectExportUnsupported('The reader library cannot read a special frame object in the BLF file') from error
    if len(frames) != len(objects):
        raise DirectExportUnsupported('The number of special BLF frame objects differs from what the reader library read')
    return frames


def rewrite_blf_objects(buffer, start, length, stamp_ns, channel=None):
    """把选中的报文对象复制出来，只改时间（给了channel时另改通道）。

    参数: buffer为来源对象流的字节（不修改）；start、length为各对象的起点与长度（int64）；
        stamp_ns为各对象要写的时间（非负int64纳秒，距输出文件头的开始时刻）；
        channel为None，或各对象要写的通道号（int64，从1起；CHANNEL-MERGE-01给文件改通道号时传入）。
    返回: (uint8数组，各对象首尾相接，长度不是4的倍数的对象后面按格式补对齐字节；各对象连同对齐字节的长度)。异常: 无。
    每个对象开头起第16字节的时间单位标志改为2（纳秒），第24字节起的8字节时间改为新值；对象类型与其余字节原样保留。
    给了channel时，对象内容开头的通道字段（紧接在对象头之后，头长见基本头第4、5字节）改为新值：64字节CAN FD对象（类型101）
    占1个字节，其余四种报文对象（类型1、86、73、100）占2个字节（小端）。调用方已保证新通道号不超过255（ChannelMap的上限）。
    """
    rows = gather_rows(buffer, start, length)
    position = np.cumsum(length) - length
    padding = length % 4
    if padding.any():
        rows = np.insert(rows, np.repeat(position + length, padding), 0)
        length = length + padding
        position = np.cumsum(length) - length
    if position.size:
        rows[position[:, None] + np.arange(16, 20)] = np.array([2, 0, 0, 0], dtype=np.uint8)
        rows[position[:, None] + np.arange(24, 32)] = stamp_ns.astype('<u8').view(np.uint8).reshape(-1, 8)
        if channel is not None:
            # 对象头长在基本头第4、5字节（版本1为32、版本2为40）；对象类型在第12至15字节。通道紧接在对象头之后。
            header = rows[position + 4].astype(np.int64) | (rows[position + 5].astype(np.int64) << 8)
            kind = rows[position + 12].astype(np.int64) | (rows[position + 13].astype(np.int64) << 8)
            at = position + header
            rows[at] = (channel & 0xFF).astype(np.uint8)
            wide = kind != 101
            rows[at[wide] + 1] = ((channel[wide] >> 8) & 0xFF).astype(np.uint8)
    return rows, length


def _special_object(frame, stamp_ns):
    """把一帧错误帧或CAN FD帧写成报文对象，字段取值与python-can写出的相同。

    参数: frame为LegacyRawFrame；stamp_ns为对象时间（非负纳秒，距输出文件头的开始时刻）。返回: bytes（长度是4的倍数）。
    异常: ValueError为通道不能写成BLF，文字与原有导出相同；DirectExportUnsupported为既不是错误帧也不是CAN FD帧，
        或收发方向未知（由原有路径报错）。
    错误帧写成类型73（只保留通道、DLC、ID与前8个数据字节），CAN FD帧写成类型100。
    """
    if type(frame.channel) is not int or not 0 <= frame.channel < 65535:
        raise ValueError('BLF needs an explicit integer channel from 0 to 65534, so the writer does not change channels silently')
    if frame.is_rx is None:
        raise DirectExportUnsupported('A special frame has an unknown direction')
    identifier = frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0)
    # 与写库相同的长度到DLC换算：不超过8时原样，超过时取能装下的最小CAN FD长度档。
    code = frame.dlc if frame.dlc <= 8 else min(int(np.searchsorted(FD_SIZES, frame.dlc)), 15)
    if frame.is_error_frame:
        kind, body = 73, _ERROR_BODY.pack(frame.channel + 1, 0, 0, 0, 0, code, 0, identifier, 0, frame.data)
    elif frame.is_fd:
        flags = (FLAG_REMOTE if frame.is_remote_frame else 0) | (0 if frame.is_rx else FLAG_TX)
        marks = 1 | (2 if frame.bitrate_switch else 0) | (4 if frame.error_state_indicator else 0)
        kind, body = 100, _FD_BODY.pack(frame.channel + 1, flags, code, identifier, 0, 0, marks, len(frame.data), frame.data)
    else:
        raise DirectExportUnsupported('A special frame that is not an error frame or CAN FD frame cannot be written as a BLF object')
    return _OBJECT_BASE.pack(b'LOBJ', 32, 1, 32 + len(body), kind) + _OBJECT_TIME.pack(2, 0, 0, stamp_ns) + body


def build_blf_objects(columns, kind, stamp_ns):
    """把一批帧整批拼成报文对象，字段取值与python-can写出的相同。

    参数: columns为FrameColumns；kind为帧型数组；stamp_ns为各对象的时间（非负int64纳秒，距输出文件头的开始时刻）。
    返回: (uint8数组，各对象首尾相接；各对象字节数的int64数组；写成BLF时丢了字段的帧数，即错误帧的个数)。
    异常: ValueError为远程帧没有DLC或通道超出范围，文字与原有导出相同；
        DirectExportUnsupported为特殊帧没有原帧可用。
    经典数据帧与远程帧写成类型1的对象（48字节），CAN FD帧写成类型100的对象（116字节），两种都整批生成；放了原帧的帧逐帧生成。
    """
    if not (kind == KIND_DATA).all():
        return _build_mixed(columns, kind, stamp_ns)
    objects = _classic_objects(columns, kind, stamp_ns)
    return objects.view(np.uint8).reshape(-1), np.full(objects.size, _MESSAGE.itemsize, dtype=np.int64), 0


def _object_heads(dtype: np.dtype, object_type: int, columns: 'FrameColumns', stamp_ns: np.ndarray):
    """建立一批报文对象并填好共同的字段。参数: dtype为对象的记录类型；object_type为对象类型；columns为这些帧的字段列；
    stamp_ns为各帧距文件开始时刻的纳秒（int64）；后两项同build_blf_objects。    返回: 记录数组，数据字节与CAN FD专有字段为0。异常: ValueError为通道超出范围。"""
    channel = columns.channel
    if channel.size and (int(channel.min()) < 1 or int(channel.max()) > 65535):
        raise ValueError('BLF needs an explicit integer channel from 0 to 65534, so the writer does not change channels silently')
    objects = np.zeros(channel.size, dtype=dtype)
    objects['signature'], objects['header_size'], objects['header_version'] = b'LOBJ', 32, 1
    objects['object_size'], objects['object_type'], objects['time_flags'] = dtype.itemsize, object_type, 2
    objects['timestamp'], objects['channel'] = stamp_ns, channel
    objects['flags'] = columns.flags & (FLAG_TX | FLAG_REMOTE)
    objects['dlc'], objects['identifier'] = columns.dlc, columns.identifier
    return objects


def _classic_objects(columns: 'FrameColumns', kind: np.ndarray, stamp_ns: np.ndarray):
    """把一批经典数据帧与远程帧拼成类型1的对象。

    参数: columns为这些帧的字段列；kind为各帧的帧型，只有数据帧与远程帧；stamp_ns为各帧距文件开始时刻的纳秒（int64）。
    返回: 记录数组。异常: ValueError为通道超出范围。"""
    objects = _object_heads(_MESSAGE, 1, columns, stamp_ns)
    # 远程帧不带数据；数据帧只有前min(DLC, 8)个字节有效，其余为0。
    used = np.arange(8) < np.where(kind == KIND_REMOTE, 0, np.minimum(columns.dlc, 8))[:, None]
    objects['data'] = np.where(used, columns.data[:, :8], 0)
    return objects


def _fd_objects(columns: 'FrameColumns', stamp_ns: np.ndarray):
    """把一批规整的CAN FD帧拼成类型100的对象。

    参数: columns为这些帧的字段列，都是规整的CAN FD帧；stamp_ns为各帧距文件开始时刻的纳秒（int64）。
    返回: 记录数组。异常: ValueError为通道超出范围。"""
    objects = _object_heads(_FD_MESSAGE, 100, columns, stamp_ns)
    objects['fd_flags'] = 1 | (columns.flags & (FLAG_BRS | FLAG_ESI))
    objects['valid'] = FD_SIZES[columns.dlc]
    objects['data'][:, :columns.data.shape[1]] = columns.data
    return objects


def _build_mixed(columns: 'FrameColumns', kind: np.ndarray, stamp_ns: np.ndarray):
    """build_blf_objects遇到不只是经典数据帧的一批时的做法：各种帧分别生成，再放到各自的位置。

    参数: columns为这批帧的字段列；kind为各帧的帧型；stamp_ns为各帧距文件开始时刻的纳秒（int64）。返回、异常: 同build_blf_objects。"""
    kept = columns.kept()
    plain, fast = np.flatnonzero(kind <= KIND_REMOTE), np.flatnonzero((kind == KIND_FD) & ~kept)
    if (columns.flags[plain] & FLAG_REMOTE_NO_DLC).any():
        raise ValueError('A remote frame has no DLC, so it cannot be exported to BLF without loss; export ASC instead, or give input with an explicit DLC')
    whole = [(rows, _classic_objects(columns.take(rows), kind[rows], stamp_ns[rows]) if rows is plain else _fd_objects(columns.take(rows), stamp_ns[rows]))
             for rows in (plain, fast) if rows.size]
    if (kind[~kept] == KIND_ERROR).any():
        raise DirectExportUnsupported('A special frame has no original frame, so it cannot be written as a BLF object')
    length = np.zeros(kind.size, dtype=np.int64)
    for rows, objects in whole:
        length[rows] = objects.itemsize
    pieces = {row: _special_object(columns.special[row], int(stamp_ns[row])) for row in np.flatnonzero(kept).tolist()}
    for row, piece in pieces.items():
        length[row] = len(piece)
    start = np.cumsum(length) - length
    result = np.empty(int(length.sum()), dtype=np.uint8)
    for rows, objects in whole:
        record_view(result, f'V{objects.itemsize}')[start[rows]] = objects.view(f'V{objects.itemsize}')
    for row, piece in pieces.items():
        result[start[row]:start[row] + len(piece)] = np.frombuffer(piece, dtype=np.uint8)
    return result, length, sum(bool(columns.special[row].is_error_frame) for row in pieces)


def _system_time(value_ns, round_up):
    """把不带时区的时间换成文件头里的八个字段。

    参数: value_ns为纳秒（按UTC数值解释，与python-can写文件头的做法相同）；None或早于1990年时全部为0；
        round_up为True时四舍五入到毫秒（结束时刻），False时截到毫秒（开始时刻）。
    返回: (年, 月, 星期, 日, 时, 分, 秒, 毫秒)，星期日为0。异常: 无。
    """
    if value_ns is None or value_ns < 631152000 * 10**9:
        return (0,) * 8
    millis = (value_ns + 500000) // 10**6 if round_up else value_ns // 10**6
    days, rest = divmod(millis, 86400000)
    day = date.fromordinal(days + _EPOCH_ORDINAL)
    seconds, milli = divmod(rest, 1000)
    hour, remainder = divmod(seconds, 3600)
    minute, second = divmod(remainder, 60)
    return day.year, day.month, day.isoweekday() % 7, day.day, hour, minute, second, milli


class BLFContainerWriter:
    """把对象流切成容器压缩写出，结束时回填文件头。

    用法: 构造后多次write()追加对象字节，最后finish()给出开始、结束时刻。写出的结构与python-can相同：
    每个容器装128 KiB对象流（最后一个可以不满），zlib默认压缩级别；文件头的应用标识、版本号、各计数的算法也相同。
    """

    def __init__(self, stream, budget, *, pool=None):
        """写入占位文件头。参数: stream为可定位的二进制输出流；budget为资源账本（按写出字节登记磁盘用量）；
        pool为可选线程池，用来同时压缩多个容器。返回: None。异常: 写文件或磁盘额度错误。"""
        self._stream, self._budget, self._pool = stream, budget, pool
        self._pending = bytearray()
        self._uncompressed, self.objects = _FILE_HEADER_BYTES, 0
        budget.reserve_spool(_FILE_HEADER_BYTES)
        stream.write(bytes(_FILE_HEADER_BYTES))

    def write(self, data, objects):
        """追加一段对象字节。参数: data为bytes或uint8数组，须由完整对象（含对齐字节）组成；objects为其中的对象个数。
        返回: None。异常: 写文件或磁盘额度错误。攒够一批容器才压缩写盘。"""
        self._pending += memoryview(np.ascontiguousarray(data)) if isinstance(data, np.ndarray) else data
        self.objects += objects
        if len(self._pending) >= CONTAINER_BYTES * _WRITE_BATCH:
            self._flush(final=False)

    def _flush(self, final):
        """压缩并写出已攒够的容器。参数: final为True时连同不满一个容器的尾部一起写。返回: None。异常: 写文件或磁盘额度错误。"""
        usable = len(self._pending) if final else len(self._pending) - len(self._pending) % CONTAINER_BYTES
        pieces = [bytes(self._pending[begin:begin + CONTAINER_BYTES]) for begin in range(0, usable, CONTAINER_BYTES)]
        del self._pending[:usable]
        packed = (list(self._pool.map(zlib.compress, pieces)) if self._pool is not None and len(pieces) > 1
                  else [zlib.compress(piece) for piece in pieces])
        for piece, blob in zip(pieces, packed):
            size = _OBJECT_BASE.size + _CONTAINER.size + len(blob)
            record = b''.join((_OBJECT_BASE.pack(b'LOBJ', _OBJECT_BASE.size, 1, size, _TYPE_CONTAINER),
                               _CONTAINER.pack(2, len(piece)), blob, bytes(size % 4)))
            self._budget.reserve_spool(len(record))
            self._stream.write(record)
            self._uncompressed += _OBJECT_BASE.size + _CONTAINER.size + len(piece)

    def finish(self, start_ns, stop_ns):
        """写完剩余的容器并回填文件头。

        参数: start_ns为文件头开始时刻（不带时区的纳秒，须已截到毫秒；没有任何帧时为None）；stop_ns为最后一帧的写出时刻或None。
        返回: None。异常: 写文件或磁盘额度错误。本方法不关闭输出流。
        """
        self._flush(final=True)
        size = self._stream.tell()
        header = _FILE_HEADER.pack(b'LOGG', _FILE_HEADER_BYTES, 5, 0, 0, 0, 2, 6, 8, 1, size, self._uncompressed, self.objects, 0,
                                   *_system_time(start_ns, False), *_system_time(stop_ns, True))
        self._stream.seek(0)
        self._stream.write(header)
        self._stream.seek(size)
