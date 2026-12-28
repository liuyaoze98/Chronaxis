"""MDF 4文件的块结构与已排序记录的整批读取（MF4-01/A2）。

职责: 读文件标识与文件头；列出数据组、通道组、通道、来源与单位；把一个数据组的数据段（可以分成多段、可以压缩）拼成整块记录，
    按“第几个字节起、几个字节”整批取一个字段。总线记录与测量信号两类来源共用，这里不解释字段的含义，也不做单位换算。
输入: 一个MDF 4文件（只读）、内存额度、可选线程池。输出: 结构描述对象与RecordBlock。
流程: 打开→标识与文件头→data_groups→channels（用到才读）→record_blocks逐块交出记录。
依据: ASAM公开的MDF概念说明，字段次序另与asammdf的块文档、python-can的读写互相核对过；没有标准原文，也没有别的工具写的文件核对过。
约束: 不支持的写法（4.3的zstd与LZ4压缩、4.2的按列存放）与损坏的文件都报MDFError，写明是哪个块、在第几个字节；不返回半截数据。
    没有正常结束的文件（记录仪断电时常见）按标志能读多少读多少，丢掉的尾巴记在notes里。未排序的数据组与变长数据见mdf_records。
"""
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from html import unescape
from itertools import chain
from pathlib import Path
import re
from struct import Struct, error as StructError
import zlib

import numpy as np

from ..results.budget import ResourceBudget, _release_owned_ram, _reserve_owned_ram
from .protocol import SourceReadError

_HEAD = Struct('<4s4xQQ')  # 每个块的开头：标识、总长度（含开头）、链接个数。
_ID = Struct('<8s8s8s4xH30xHH')  # 文件标识：文件类型、版本文字、程序名、版本号、未完成标志两种。
_HD = Struct('<QhhBBBxdd')  # 文件头：开始时刻（纳秒）、时区与夏令时偏移（分钟）、时间标志、时间质量、标志、起始角度与距离。
_CG = Struct('<QQHH4xII')  # 通道组：记录编号、记录数、标志、路径分隔符、数据字节数、失效位字节数。
_CN = Struct('<BBBBIIII')  # 通道：种类、同步方式、数据类型、位偏移、字节偏移、位数、标志、失效位的位置。
_SI = Struct('<BBB5x')  # 来源：种类、总线种类、标志。
_CC = Struct('<BBHHHdd')  # 换算：种类、小数位数、标志、引用个数、数值个数、下限与上限；数值跟在后面。
_DZ = Struct('<2sBxIQQ')  # 压缩段：原来的块种类、压缩办法、转置时一行的字节数、原长度、压缩后长度。

BLOCK_BYTES = 1 << 20  # 没压缩的数据一批读多少：几个文件会同时打开，太大占内存，太小则批数多。
_LARGEST_PLAIN = 256 << 20  # 压缩段声明的原长度超过这个数就当成损坏，免得照着错误的数字申请内存。
_WINDOW = 64 << 10  # 读结构时一次读进这么多字节，相邻的小块不用反复读盘。
_LARGEST_TEXT = 16 << 20  # 文字块的上限，防止照着错误的长度读。
_NEW_ZIP = {2: 'zstd', 3: 'zstd with transposition', 4: 'LZ4', 5: 'LZ4 with transposition'}
_COLUMN_BLOCKS = {b'##DV', b'##DI', b'##LD'}

BUS_CAN = 2  # MDFSource.bus：CAN总线。
VLSD_GROUP, BUS_EVENT = 1, 2  # MDFGroup.flags：只装变长数据的组；总线事件。
COUNTERS_OPEN, LAST_BLOCK_OPEN, OFFSETS_OPEN = 0x01, 0x04, 0x40  # MDF4File.open_steps：记录数、最后一段的长度、变长数据的位置还没有回填。
_ALL = 1 << 62  # 不知道有几条记录时当作的条数。
FIXED, VLSD, MASTER, VIRTUAL_MASTER, SYNC, MLSD, VIRTUAL = range(7)  # MDFChannel.kind。


class MDFError(SourceReadError):
    """MDF文件读不了：不是MDF 4、用了不支持的写法，或内容损坏。文字含文件名，能定位时含第几个字节。"""

    def __init__(self, path: Path, message: str, position: 'int | None' = None) -> None:
        """拼出报错文字。参数: path (Path): 文件；message (str): 英文说明；position (int | None): 文件内的字节位置。返回: None。异常: 无。"""
        self.path, self.position = path, position
        super().__init__(f'{path.name}: {message}' + ('' if position is None else f' (at byte {position})'))


@dataclass(frozen=True, slots=True)
class MDFSource:
    """数据从哪里来。name、path为文字；kind为来源种类（2是总线）；bus为总线种类（2是CAN，3是LIN）。"""
    name: str  # 来源的名字，文字。
    path: str  # 来源的路径，文字。
    kind: int  # 来源种类的编号，2是总线。
    bus: int  # 总线种类的编号，2是CAN，3是LIN。


@dataclass(frozen=True, slots=True)
class MDFChannel:
    """一个通道，也就是记录里的一个字段。

    name、unit为文字；kind为通道种类（本模块的FIXED至VIRTUAL）；data_type为MDF的数据类型编号；byte_offset、bit_offset、bit_count说明它
    在记录里的位置（字节偏移不含记录编号）；invalid_bit为它的失效位在失效位区里的序号，没有时为None；conversion_at、signal_data_at为换算块、
    变长数据的位置，0为没有；children为结构通道的下级通道；is_array为True时是数组通道（下级不展开）。
    """
    name: str  # 通道名。
    unit: str  # 单位，没有写时为空文字。
    kind: int  # 通道种类，本模块的FIXED至VIRTUAL。
    sync: int  # 主通道的种类，1为时间，0为不是主通道。
    data_type: int  # MDF的数据类型编号。
    byte_offset: int  # 在记录里从第几个字节起，不含记录编号。
    bit_offset: int  # 从那个字节的第几位起。
    bit_count: int  # 占多少位。
    flags: int  # 文件里的标志位。
    invalid_bit: 'int | None'  # 失效位在失效位区里的序号；没有时为None。
    conversion_at: int  # 换算块的位置，0为没有。
    signal_data_at: int  # 变长数据的位置，0为没有。
    children: tuple = ()  # 结构通道的下级通道。
    is_array: bool = False  # True表示数组通道，下级不展开。


@dataclass(frozen=True, slots=True)
class MDFConversion:
    """原始数值怎样换算成物理值。kind为换算种类（0照原值，1线性）；values为各参数（线性时依次为偏移与系数）；unit为换算后的单位；
    refs为引用的文字块或下一级换算块的位置。"""
    kind: int  # 换算种类，0照原值，1线性，其余见mdf_rules。
    values: tuple  # 各参数；线性时依次为偏移与系数。
    unit: str  # 换算后的单位。
    refs: tuple  # 引用的文字块或下一级换算块的位置。


@dataclass(frozen=True, slots=True)
class MDFGroup:
    """一个通道组：同一种布局的记录。

    index为全文件里的序号（从0起，按数据组再按组的先后）；cycles为记录数；data_bytes、invalid_bytes为一条记录里数据与失效位的字节数；
    name为采集名；source为来源或None；channels_at为第一个通道的位置，通道用MDF4File.channels取。
    """
    index: int  # 全文件里的序号，从0起，按数据组再按组的先后。
    address: int  # 组这一块在文件里的位置。
    name: str  # 采集名。
    source: 'MDFSource | None'  # 数据从哪里来；没有写时为None。
    record_id: int  # 记录编号，几种记录混写时用它分辨。
    cycles: int  # 记录数。
    flags: int  # 文件里的标志位。
    data_bytes: int  # 一条记录里数据的字节数。
    invalid_bytes: int  # 一条记录里失效位的字节数。
    channels_at: int  # 第一个通道的位置，通道用MDF4File.channels取。

    @property
    def number(self) -> int:
        """给用户看的组号，从1起，inspect、报错与配置里的组号都是它。参数: 无。返回: int。异常: 无。"""
        return self.index + 1


@dataclass(frozen=True, slots=True)
class MDFDataGroup:
    """一个数据组：id_bytes为每条记录前的记录编号占几个字节（0为没有）；data_at为数据的位置，0为没有数据；groups为其中的通道组。"""
    address: int  # 数据组这一块在文件里的位置。
    id_bytes: int  # 每条记录前的记录编号占几个字节，0为没有编号。
    data_at: int  # 数据的位置，0为没有数据。
    groups: tuple  # 其中的通道组（MDFGroup）。


@dataclass(frozen=True, slots=True)
class MDFSegment:
    """一段存放的数据：at、stored为文件里的位置与字节数，plain为解开后的字节数；row为0时按原样存放，大于0时是转置过的，一行row个字节；
    packed为是否压缩。"""
    at: int  # 在文件里的位置。
    stored: int  # 在文件里占多少字节。
    plain: int  # 解开后的字节数。
    row: int = 0  # 0为按原样存放；大于0时是转置过的，一行这么多字节。
    packed: bool = False  # True表示压缩过。


class RecordBlock:
    """一块完整的记录。data为uint8矩阵；by_column为False时形状是(记录数, 记录长)，为True时是(记录长, 记录数)——压缩前转置过的段不必还原。"""

    __slots__ = ('data', 'by_column')  # 只允许这些属性，含义见类说明。

    def __init__(self, data: np.ndarray, by_column: bool = False) -> None:
        """参数: data (np.ndarray): uint8矩阵；by_column (bool): 见类说明。返回: None。异常: 无。"""
        self.data, self.by_column = data, by_column

    def __len__(self) -> int:
        """记录数。参数: 无。返回: int。异常: 无。"""
        return self.data.shape[1 if self.by_column else 0]

    def field(self, offset: int, width: int) -> np.ndarray:
        """取一个字段的全部字节。参数: offset (int): 从记录的第几个字节起（含记录编号）；width (int): 几个字节。
        返回: 新的uint8矩阵，形状(记录数, width)，按行连续，可以直接用view换成数值；超出记录的部分取不到，所以取通道要用MDF4File.field。异常: 无。"""
        if self.by_column:
            return self.data[offset:offset + width].T.copy()
        return self.data[:, offset:offset + width].copy()

    def rows(self, chosen: np.ndarray) -> 'RecordBlock':
        """只留其中几条。参数: chosen (np.ndarray): 下标，升序。返回: 新的RecordBlock。异常: 无。"""
        return RecordBlock(self.data[:, chosen] if self.by_column else self.data[chosen], self.by_column)

    def head(self, count: int) -> 'RecordBlock':
        """只留前几条。参数: count (int): 条数。返回: RecordBlock，与原来共用内存。异常: 无。"""
        return RecordBlock(self.data[:, :count] if self.by_column else self.data[:count], self.by_column)


class MDF4File:
    """一个打开的MDF 4文件。

    字段: path；version为版本号（410表示4.10）；program为写文件的程序名；unfinished为True时文件没有正常结束，
    open_steps为其中还没有做完的步骤（本模块的COUNTERS_OPEN等）；start_ns为开始时刻
    （从1970-01-01起的纳秒）；local_time为True时它是当地时间、否则是UTC；offsets_known为True时zone_minutes、daylight_minutes有效；
    data_groups为数据组；notes为读的过程中要告诉用户的事（英文句子）。
    状态: 用完要close，也可以用with。不是线程安全的；线程池只用来解压。
    """

    def __init__(self, path: Path, budget: ResourceBudget, *, pool: object = None, check_cancel: object = None) -> None:
        """打开文件，读标识、文件头与全部数据组、通道组（通道用到才读）。

        参数: path (Path): 文件；budget (ResourceBudget): 内存额度；pool (object): 可选线程池，用来同时解压几段；
            check_cancel (object): 可选的无参取消回调。返回: None。异常: MDFError、OSError，取消回调的异常。
        """
        self.path, self._budget, self._pool, self._cancel = Path(path), budget, pool, check_cancel
        self._held_cost = self._block_cost = self._walk_cost = 0
        self._window, self._window_at = b'', 0
        self._channels, self.notes = {}, []
        self._stream = self.path.open('rb')
        try:
            self.size = self._stream.seek(0, 2)
            self._read_identification()
            self._read_header()
            self.data_groups = tuple(self._read_data_groups())
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> 'MDF4File':
        """参数: 无。返回: 自己。异常: 无。"""
        return self

    def __exit__(self, *_: object) -> None:
        """关闭文件。参数: _ (object): 异常信息，不使用。返回: None。异常: 关闭错误。"""
        self.close()

    def close(self) -> None:
        """关闭文件并退还内存额度；可以重复调用。参数: 无。返回: None。异常: 关闭错误。"""
        _release_owned_ram(self, self._block_cost, '_block_cost')
        self._window = b''
        self._stream.close()

    def groups(self) -> tuple:
        """全部通道组，按全文件的先后。参数: 无。返回: MDFGroup元组。异常: 无。"""
        return tuple(group for item in self.data_groups for group in item.groups)

    # ---- 读结构 ----

    def _bytes(self, at: int, count: int) -> bytes:
        """读文件里的一小段（经过读窗）。参数: at (int): 位置；count (int): 字节数。返回: bytes。异常: MDFError为超出文件。"""
        if at < 0 or count < 0 or at + count > self.size:
            raise MDFError(self.path, 'the file ends too early, or a block points outside the file', at)
        start = at - self._window_at
        if start < 0 or start + count > len(self._window):
            self._stream.seek(at)
            self._window, self._window_at, start = self._stream.read(max(count, _WINDOW)), at, 0
        return self._window[start:start + count]

    def _block(self, at: int, *kinds: bytes) -> tuple:
        """读一个块的开头与链接。参数: at (int): 位置；kinds (bytes): 允许的标识，如b'##CG'。
        返回: (标识, 链接元组, 数据的位置, 数据的字节数)。异常: MDFError为标识不对或长度不合理。"""
        kind, length, count = _HEAD.unpack(self._bytes(at, _HEAD.size))
        if kind not in kinds:
            if kind in _COLUMN_BLOCKS:
                raise MDFError(self.path, 'the data is stored column by column (MDF 4.2), which is not supported; save it again in the usual record layout', at)
            expected = ' or '.join(item[2:].decode() for item in kinds)
            raise MDFError(self.path, f'expected a {expected} block here, found {kind!r}; the file is damaged or not a valid MDF 4 file', at)
        body = _HEAD.size + 8 * count
        if length < body or at + length > self.size:
            raise MDFError(self.path, f'the {kind[2:].decode()} block has a wrong length ({length} bytes)', at)
        links = Struct(f'<{count}Q').unpack(self._bytes(at + _HEAD.size, 8 * count))
        return kind, links, at + body, length - body

    def _unpack(self, layout: Struct, at: int, count: int, block: str) -> tuple:
        """按固定布局取块里的数据。参数: layout (Struct): 布局；at (int): 位置；count (int): 块里有几个数据字节；block (str): 块名，报错用。
        返回: 各字段。异常: MDFError为块太短。"""
        if count < layout.size:
            raise MDFError(self.path, f'the {block} block is too short', at)
        return layout.unpack(self._bytes(at, layout.size))

    def _text(self, at: int) -> str:
        """读一段文字。参数: at (int): 文字块的位置，0为没有。返回: 文字；带XML的块取其中TX元素的文字。异常: MDFError。"""
        if not at:
            return ''
        kind, _, start, count = self._block(at, b'##TX', b'##MD')
        if count > _LARGEST_TEXT:
            raise MDFError(self.path, 'a text block is unreasonably long', at)
        text = self._bytes(start, count).split(b'\0', 1)[0].decode('utf-8', 'replace')
        if kind == b'##MD':
            found = re.search(r'<(?:\w+:)?TX\b[^>]*>(.*?)</(?:\w+:)?TX>', text, re.S)
            text = unescape(found.group(1)) if found else ''
        return text.strip()

    def _chain(self, at: int, kind: bytes) -> Iterator:
        """顺着“下一个”链接走一串同种的块。参数: at (int): 第一个的位置，0为没有；kind (bytes): 标识。
        返回: 迭代器，每项(位置, 链接, 数据位置, 数据字节数)。异常: MDFError为链接绕成了圈或块不对。"""
        seen = set()
        while at:
            if at in seen:
                raise MDFError(self.path, f'the {kind[2:].decode()} blocks link back to each other', at)
            seen.add(at)
            _, links, start, count = self._block(at, kind)
            yield at, links, start, count
            at = self._link(links, 0)

    @staticmethod
    def _link(links: tuple, index: int) -> int:
        """取第几个链接，块里没有这么多时为0。参数: links (tuple): 链接；index (int): 序号。返回: int。异常: 无。"""
        return links[index] if index < len(links) else 0

    def _read_identification(self) -> None:
        """读文件标识。参数: 无。返回: None。异常: MDFError为不是MDF、是MDF 2或3。"""
        if self.size < 64:
            raise MDFError(self.path, 'not an MDF file (too short)')
        mark, _, program, self.version, flags, custom = _ID.unpack(self._bytes(0, 64))
        if mark not in (b'MDF     ', b'UnFinMF '):
            raise MDFError(self.path, 'not an MDF file')
        if self.version < 400:
            raise MDFError(self.path, f'this is an MDF {self.version / 100:.2f} file, which cannot hold CAN frames; read its measured signals with source_type: signal_mdf')
        self.program = program.split(b'\0', 1)[0].decode('latin-1').strip()
        self.unfinished, self.open_steps = mark == b'UnFinMF ' or bool(flags or custom), flags

    def _read_header(self) -> None:
        """读文件头。参数: 无。返回: None。异常: MDFError。"""
        _, links, start, count = self._block(64, b'##HD')
        self.start_ns, self.zone_minutes, self.daylight_minutes, time_flags, *_ = self._unpack(_HD, start, count, 'HD')
        self.local_time, self.offsets_known = bool(time_flags & 1), bool(time_flags & 2)
        self._first_data_group = self._link(links, 0)

    def _read_data_groups(self) -> Iterator:
        """依次读数据组与其中的通道组。参数: 无。返回: MDFDataGroup的迭代器。异常: MDFError。"""
        index = 0
        for at, links, start, count in self._chain(self._first_data_group, b'##DG'):
            id_bytes = self._bytes(start, 1)[0] if count else 0
            if id_bytes not in (0, 1, 2, 4, 8):
                raise MDFError(self.path, f'a record ID of {id_bytes} bytes is not valid', at)
            groups = []
            for address, inner, begin, size in self._chain(self._link(links, 1), b'##CG'):
                record_id, cycles, flags, _, data_bytes, invalid_bytes = self._unpack(_CG, begin, size, 'CG')
                groups.append(MDFGroup(index, address, self._text(self._link(inner, 2)), self._source(self._link(inner, 3)), record_id, cycles,
                                       flags, data_bytes, invalid_bytes, self._link(inner, 1)))
                index += 1
            yield MDFDataGroup(at, id_bytes, self._link(links, 2), tuple(groups))

    def _source(self, at: int) -> 'MDFSource | None':
        """读来源说明。参数: at (int): 位置，0为没有。返回: MDFSource或None。异常: MDFError。"""
        if not at:
            return None
        _, links, start, count = self._block(at, b'##SI')
        kind, bus, _ = self._unpack(_SI, start, count, 'SI')
        return MDFSource(self._text(self._link(links, 0)), self._text(self._link(links, 1)), kind, bus)

    def channels(self, group: MDFGroup) -> tuple:
        """一个通道组的通道（第一次用到时读，之后记住）。参数: group (MDFGroup): 通道组。返回: MDFChannel元组。异常: MDFError。"""
        if group.address not in self._channels:
            self._channels[group.address] = self._read_channels(group.channels_at, 0)
        return self._channels[group.address]

    def _read_channels(self, at: int, depth: int) -> tuple:
        """读一串通道与各自的下级通道。参数: at (int): 第一个通道的位置；depth (int): 第几层，防止结构绕圈。返回: MDFChannel元组。异常: MDFError。"""
        if depth > 16:
            raise MDFError(self.path, 'the channel structure is nested too deeply', at)
        result = []
        for _, links, start, count in self._chain(at, b'##CN'):
            kind, sync, data_type, bit_offset, byte_offset, bit_count, flags, invalid = self._unpack(_CN, start, count, 'CN')
            part, children, is_array = self._link(links, 1), (), False
            if part:
                is_array = self._block(part, b'##CN', b'##CA')[0] == b'##CA'
                children = () if is_array else self._read_channels(part, depth + 1)
            # 标志第0位：全部样本无效；第1位：失效位有效。
            result.append(MDFChannel(self._text(self._link(links, 2)), self._text(self._link(links, 6)), kind, sync, data_type, byte_offset,
                                     bit_offset, bit_count, flags, invalid if flags & 2 else None, self._link(links, 4),
                                     self._link(links, 5), children, is_array))
        return tuple(result)

    def conversion(self, at: int) -> 'MDFConversion | None':
        """读换算块。参数: at (int): 位置，0为没有。返回: MDFConversion或None。异常: MDFError。"""
        if not at:
            return None
        _, links, start, count = self._block(at, b'##CC')
        kind, _, _, refs, values, _, _ = self._unpack(_CC, start, count, 'CC')
        if _CC.size + 8 * values > count or 4 + refs > len(links):
            raise MDFError(self.path, 'the CC block is too short', at)
        numbers = Struct(f'<{values}d').unpack(self._bytes(start + _CC.size, 8 * values))
        return MDFConversion(kind, numbers, self._text(self._link(links, 1)), links[4:4 + refs])

    def reference(self, ref: object) -> 'str | MDFConversion | None':
        """换算块引用的一项。参数: ref (object): MDFConversion.refs中的一项，这里是块的位置。返回: 文字；引用的是另一个换算时为MDFConversion；没有或文字为空时为None。异常: MDFError。"""
        if not ref:
            return None
        return self.conversion(ref) if self._block(ref, b'##TX', b'##MD', b'##CC')[0] == b'##CC' else self._text(ref) or None

    # ---- 读数据 ----

    def segments(self, at: int, kind: bytes = b'DT') -> Iterator:
        """列出一份数据的各段，不读内容。

        参数: at (int): 数据的位置（DT、DZ、DL或HL块），0为没有数据；kind (bytes): b'DT'为记录，b'SD'为变长数据。
        返回: MDFSegment的迭代器，按先后。异常: MDFError为块不对、链接绕圈、压缩办法不支持。
        没有正常结束的文件：写到一半的最后一段算到文件末尾；写到一半的压缩段解不开，不交出，记进notes。
        """
        whole = b'##' + kind
        if not at:
            return
        found = self._bytes(at, 4)
        if found == b'##HL':
            at = self._link(self._block(at, b'##HL')[1], 0)
        if found in (b'##HL', b'##DL'):
            # 列表里还没有填的链接是0，跳过。
            items = (item for _, links, _, _ in self._chain(at, b'##DL') for item in links[1:] if item)
        else:
            items = (at,)
        for item in items:
            segment = self._segment(item, whole)
            if segment is not None:
                yield segment

    def _segment(self, at: int, whole: bytes) -> 'MDFSegment | None':
        """认出一个数据块是怎样存的。参数: at (int): 位置；whole (bytes): 不压缩时的标识。返回: MDFSegment，读不了的最后一段为None。异常: MDFError。"""
        if self.unfinished:
            kind, length, links = _HEAD.unpack(self._bytes(at, _HEAD.size))
            body = at + _HEAD.size + 8 * links
            if kind == whole and (length <= body - at or at + length > self.size) and body <= self.size:
                return MDFSegment(body, self.size - body, self.size - body)
            if kind == b'##DZ' and at + length > self.size:
                self.notes.append(f'{self.path.name}: the recording stopped inside a compressed block; the last {self.size - at} bytes cannot be read')
                return None
        kind, _, start, count = self._block(at, whole, b'##DZ')
        if kind == whole:
            return MDFSegment(start, count, count)
        original, method, row, plain, stored = self._unpack(_DZ, start, count, 'DZ')
        if method > 1:
            name = _NEW_ZIP.get(method, f'method {method}')
            raise MDFError(self.path, f'the data is compressed with {name} (MDF 4.3), which is not supported; save the file again with deflate compression', at)
        if original != whole[2:] or stored > count - _DZ.size or plain > _LARGEST_PLAIN or (method == 1 and row < 1):
            raise MDFError(self.path, 'the header of a compressed data block is damaged', at)
        return MDFSegment(start + _DZ.size, stored, plain, row if method == 1 else 0, True)

    def _read(self, at: int, count: int) -> bytes:
        """直接读一段数据（不经过读窗）。参数: at (int): 位置；count (int): 字节数。返回: bytes。异常: MDFError为文件提前结束。"""
        self._stream.seek(at)
        data = self._stream.read(count)
        if len(data) != count:
            raise MDFError(self.path, 'the file ends too early', at)
        return data

    def _expand(self, segment: MDFSegment, data: bytes) -> bytes:
        """解压一段。参数: segment (MDFSegment): 段；data (bytes): 压缩后的字节。返回: 解开的字节（转置过的不还原）。
        异常: MDFError为压缩数据损坏或长度与声明不符。可以在线程里调用。"""
        try:
            worker = zlib.decompressobj()
            plain = worker.decompress(data, segment.plain + 1)
        except zlib.error as error:
            raise MDFError(self.path, f'a compressed data block is damaged ({error})', segment.at) from error
        if len(plain) != segment.plain or not worker.eof:
            raise MDFError(self.path, 'a compressed data block does not have the length it declares', segment.at)
        return plain

    def plain_parts(self, at: int, kind: bytes = b'DT', row: int = 1) -> Iterator:
        """依次交出一份数据的各段内容。

        参数: at (int)、kind (bytes): 见segments；row (int): 一条记录的字节数，没压缩的大段按它的整数倍分批读。
        返回: 迭代器，每项(MDFSegment, bytes)；压缩段是解开后的字节，转置过的仍是转置后的次序。异常: MDFError、OSError、内存额度与取消。
        做法: 压缩过又有线程池时，先把后面几段读进来同时解压，按先后交出；同时在手里的段数固定，内存按它预约。
        """
        step = max(BLOCK_BYTES // row, 1) * row
        waiting, reserved = deque(), 0

        def pieces():
            """把没压缩的大段切成几块。参数: 无。返回: MDFSegment的迭代器。异常: 见segments。"""
            for segment in self.segments(at, kind):
                if segment.packed or segment.plain <= step:
                    yield segment
                else:
                    for offset in range(0, segment.plain, step):
                        size = min(step, segment.plain - offset)
                        yield MDFSegment(segment.at + offset, size, size)

        try:
            source = pieces()
            first = next(source, None)
            # 没压缩的数据不用等解压，预读只会多占内存。
            ahead = 4 if self._pool is not None and first is not None and first.packed else 1
            source, more = chain((first,), source), first is not None
            while waiting or more:
                while more and len(waiting) < ahead:
                    segment = next(source, None)
                    if segment is None:
                        more = False
                        break
                    if self._cancel is not None:
                        self._cancel()
                    # 一段最多同时有压缩前后两份，再加交给调用方拼接的一份；按见过的最大一段乘以同时在手的段数预约。
                    need = (segment.stored + 2 * segment.plain) * (ahead + 1)
                    if need > reserved:
                        _reserve_owned_ram(self, need - reserved, '_block_cost')
                        reserved = need
                    data = self._read(segment.at, segment.stored)
                    waiting.append((segment, data if not segment.packed else self._pool.submit(self._expand, segment, data)
                                    if self._pool is not None else self._expand(segment, data)))
                if waiting:
                    segment, data = waiting.popleft()
                    yield segment, data if type(data) is bytes else data.result()
        finally:
            _release_owned_ram(self, min(reserved, self._block_cost), '_block_cost')

    @staticmethod
    def restored(segment: MDFSegment, data: bytes) -> bytes:
        """把转置过的一段还原成一条条记录的次序；没转置的原样返回。参数: segment (MDFSegment): 段；data (bytes): plain_parts交出的字节。返回: bytes。异常: 无。"""
        if not segment.row:
            return data
        # 不能整除的尾巴不转置，原样跟在后面。
        rows = segment.plain // segment.row
        body = rows * segment.row
        return np.frombuffer(data, np.uint8, body).reshape(segment.row, rows).T.tobytes() + data[body:]

    def counted(self, group: MDFGroup) -> bool:
        """文件里写的记录数能不能信。参数: group (MDFGroup): 通道组。返回: bool；没有正常结束、记录数还没回填时为False。异常: 无。"""
        return not self.unfinished or not self.open_steps & COUNTERS_OPEN and group.cycles > 0

    def dropped(self, count: int) -> None:
        """记下没有正常结束的文件末尾丢掉的字节。参数: count (int): 字节数，0时不记。返回: None。异常: 无。"""
        if count:
            self.notes.append(f'{self.path.name}: the recording was not closed properly; {count} bytes of an incomplete last record were dropped')

    def record_at(self, item: MDFDataGroup, index: int) -> RecordBlock:
        """只读一条记录，不读其余的数据；用来看第一条与最后一条。

        参数: item (MDFDataGroup): 只有一个通道组的数据组；index (int): 第几条，从0起，要小于记录数。返回: 一条记录的RecordBlock。
        异常: MDFError为数据比声明的记录数少；其余见plain_parts。
        """
        group = item.groups[0]
        size = item.id_bytes + group.data_bytes + group.invalid_bytes
        begin, at, pieces = index * size, 0, []
        for segment in self.segments(item.data_at) if size else ():
            low, high = max(begin - at, 0), min(begin + size - at, segment.plain)
            at += segment.plain
            if low >= high:
                continue
            if segment.packed:
                need = segment.stored + 2 * segment.plain
                _reserve_owned_ram(self, need, '_block_cost')
                try:
                    pieces.append(self.restored(segment, self._expand(segment, self._read(segment.at, segment.stored)))[low:high])
                finally:
                    _release_owned_ram(self, need, '_block_cost')
            else:
                pieces.append(self._read(segment.at + low, high - low))
            if at >= begin + size:
                break
        data = b''.join(pieces)
        if len(data) != size:
            raise MDFError(self.path, f'the file declares {group.cycles} records in this group, but some of them are missing', item.address)
        return RecordBlock(np.frombuffer(data, np.uint8).reshape(1, size))

    def field(self, block: RecordBlock, id_bytes: int, channel: MDFChannel, width: int) -> np.ndarray:
        """取一个通道的全部字节。参数: block (RecordBlock): 记录；id_bytes (int): 记录编号字节数；channel (MDFChannel): 通道；width (int): 几个字节。
        返回: 见RecordBlock.field。异常: MDFError为通道写在记录外面（文件损坏）。"""
        content = block.field(id_bytes + channel.byte_offset, width)
        if content.shape[1] != width:
            raise MDFError(self.path, f'channel {channel.name} lies outside its records')
        return content

    def record_blocks(self, item: MDFDataGroup) -> Iterator:
        """整块交出一个已排序数据组的全部记录。

        参数: item (MDFDataGroup): 只有一个通道组的数据组。返回: RecordBlock的迭代器，按先后；一条记录从记录编号（有的话）的第一个字节起。
        异常: MDFError为未排序、数据比声明的记录数少；其余见plain_parts。
        做法: 记录可以跨段，上一段剩下的字节接到下一段前面。转置过的段恰好从一条记录的开头开始、一行就是一条记录时，不还原，
            直接按列交出，取字段时只碰用到的那几行。
        """
        if len(item.groups) != 1 or item.groups[0].flags & VLSD_GROUP:
            raise MDFError(self.path, 'this data group is not sorted', item.address)
        group = item.groups[0]
        known = self.counted(group)
        size, left, carry = item.id_bytes + group.data_bytes + group.invalid_bytes, group.cycles if known else _ALL, b''
        if not size:
            # 只有虚拟通道的组没有数据字节，记录数仍然有效。
            if group.cycles:
                yield RecordBlock(np.empty((group.cycles, 0), np.uint8))
            return
        extra = 0
        for segment, data in self.plain_parts(item.data_at, row=size):
            if not left:
                extra += segment.plain
                continue
            if segment.row == size and not carry and segment.plain % size == 0:
                rows = segment.plain // size
                block = RecordBlock(np.frombuffer(data, np.uint8).reshape(size, rows), True)
                extra += max(rows - left, 0) * size
                block = block.head(left) if rows > left else block
                left -= len(block)
                yield block
                continue
            data = self.restored(segment, data)
            if carry:
                data = carry + data
            count = min(len(data) // size, left)
            carry = data[count * size:] if count < left else b''
            extra += len(data) - count * size - len(carry)
            left -= count
            if count:
                yield RecordBlock(np.frombuffer(data, np.uint8, count * size).reshape(count, size))
        if not known:
            self.dropped(len(carry))
        elif left:
            raise MDFError(self.path, f'the file declares {group.cycles} records in this group, but {left} of them are missing', item.address)
        if extra:
            self.notes.append(f'{self.path.name}: {extra} bytes after the last declared record of group {group.number} were not read')
