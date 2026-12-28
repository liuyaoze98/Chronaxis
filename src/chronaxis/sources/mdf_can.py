"""从MDF 4的总线记录里整批读CAN帧（MF4-01/A4）。

职责: 认出哪些通道组是CAN的数据帧、远程帧、错误帧；把各组整批变成统一的列；几组按时间合成一路；说明文件里还有哪些没有读的总线记录。
输入: MDF4File。输出: CANPart（走过的帧的时刻与要的那些帧，见CANFrames），时间是距文件开始时刻的整数纳秒，按时间不减；同一时刻按组在文件里的先后、组内的先后。
流程: CANGroups找组→每个数据组一条流→各流按“已经读到的时刻”推进，早于所有流进度的帧才交出→合并。
约束: 字段名按ASAM总线记录的规定（CAN_DataFrame.ID等）。没有写的字段：方向当作接收，FD标志当作经典CAN；通道号见CANGroups。
    经典帧的数据长度须等于min(DLC, 8)，CAN FD帧须等于DLC对应的长度，不符就报错。
"""
from collections import deque
from collections.abc import Callable, Iterator

import numpy as np

from ..results.budget import _release_owned_ram, _reserve_owned_ram
from ..results.direct_frames import (EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR,
                                     KIND_FD, KIND_REMOTE, stacked_data)
from .mdf_blocks import BUS_CAN, BUS_EVENT, MLSD, VLSD, VLSD_GROUP, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock
from .mdf_records import read_groups
from .mdf_values import MasterClock, invalid_rows, raw_numbers

_KINDS = {'CAN_DataFrame': KIND_DATA, 'CAN_RemoteFrame': KIND_REMOTE, 'CAN_ErrorFrame': KIND_ERROR}
_SLACK_NS = 10 * 10 ** 9  # 混写的几组之间，后写的记录最多比先写的早这么多。
_START = -(1 << 63)  # 比任何时刻都早。


class CANFrames:
    """一批CAN帧，按先后排列，各数组长度相同。

    stamp_ns为距文件开始时刻的纳秒（int64）；kind为帧型（KIND_*，uint8）；channel为通道号（从1起，uint32）；identifier为报文ID，最高位为
    扩展帧标志（uint32）；flags为FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC、FLAG_BRS、FLAG_ESI的组合（uint8）；dlc为DLC编码、
    length为数据字节数（uint8）；data形状为(帧数, 宽度)，宽度至少8、按最长的一帧取，用不到的字节为0。
    """

    __slots__ = ('stamp_ns', 'kind', 'channel', 'identifier', 'flags', 'dlc', 'length', 'data')  # 只允许这些属性，含义见类说明。

    def __init__(self, stamp_ns: np.ndarray, kind: np.ndarray, channel: np.ndarray, identifier: np.ndarray, flags: np.ndarray, dlc: np.ndarray,
                 length: np.ndarray, data: np.ndarray) -> None:
        """收下各列，不复制；含义与类型见类说明。

        参数: stamp_ns (np.ndarray): 时刻；kind (np.ndarray): 帧型；channel (np.ndarray): 通道号；identifier (np.ndarray): 报文ID；
            flags (np.ndarray): 标志；dlc (np.ndarray): DLC编码；length (np.ndarray): 数据字节数；data (np.ndarray): 数据字节矩阵。
        返回: None。异常: 无。"""
        self.stamp_ns, self.kind, self.channel, self.identifier = stamp_ns, kind, channel, identifier
        self.flags, self.dlc, self.length, self.data = flags, dlc, length, data

    def __len__(self) -> int:
        """帧数。参数: 无。返回: int。异常: 无。"""
        return len(self.stamp_ns)

    @property
    def nbytes(self) -> int:
        """各列占的内存。参数: 无。返回: 字节数。异常: 无。"""
        return sum(getattr(self, name).nbytes for name in self.__slots__)

    def take(self, selection: 'slice | np.ndarray') -> 'CANFrames':
        """取其中若干帧。参数: selection (slice | np.ndarray): 切片、布尔或下标数组。返回: CANFrames。异常: 无。"""
        return CANFrames(*(getattr(self, name)[selection] for name in self.__slots__))

    @classmethod
    def concatenate(cls, parts: list) -> 'CANFrames':
        """首尾相接，数据宽度取最宽的。参数: parts (list): CANFrames列表，至少一个。返回: CANFrames。异常: 无。"""
        if len(parts) == 1:
            return parts[0]
        return cls(*(np.concatenate([getattr(part, name) for part in parts]) for name in cls.__slots__[:-1]), stacked_data([part.data for part in parts]))


class CANPart:
    """走过的一段帧与其中要的那些。

    stamp_ns为这一段全部帧的时刻，按先后；rows为要的帧在这一段里是第几条（从0起，升序）；frames为要的帧（CANFrames，与rows一一对应）。
    """

    __slots__ = ('stamp_ns', 'rows', 'frames')  # 只允许这些属性，含义见类说明。

    def __init__(self, stamp_ns: np.ndarray, rows: np.ndarray, frames: CANFrames) -> None:
        """参数: stamp_ns (np.ndarray): 全部帧的时刻；rows (np.ndarray): 要的帧是第几条；frames (CANFrames): 要的帧。返回: None。异常: 无。"""
        self.stamp_ns, self.rows, self.frames = stamp_ns, rows, frames

    def __len__(self) -> int:
        """走过的帧数，含不要的。参数: 无。返回: int。异常: 无。"""
        return len(self.stamp_ns)

    @property
    def nbytes(self) -> int:
        """占的内存。参数: 无。返回: 字节数。异常: 无。"""
        return self.stamp_ns.nbytes + self.rows.nbytes + self.frames.nbytes

    def split(self, count: int) -> tuple:
        """分成前后两段。参数: count (int): 前一段走过几帧。返回: (前一段, 后一段)。异常: 无。"""
        at = int(np.searchsorted(self.rows, count, 'left'))
        return (CANPart(self.stamp_ns[:count], self.rows[:at], self.frames.take(slice(0, at))),
                CANPart(self.stamp_ns[count:], self.rows[at:] - count, self.frames.take(slice(at, None))))

    @classmethod
    def merge(cls, parts: list) -> 'CANPart':
        """几段合成按时间先后的一段；同一时刻的按给出的先后。参数: parts (list): CANPart列表，至少一个，各自已按时间排好。返回: CANPart。异常: 无。"""
        if len(parts) == 1:
            return parts[0]
        starts = np.cumsum([0] + [len(part) for part in parts[:-1]])
        stamps = np.concatenate([part.stamp_ns for part in parts])
        rows = np.concatenate([part.rows + start for part, start in zip(parts, starts)])
        frames = CANFrames.concatenate([part.frames for part in parts])
        if (stamps[1:] < stamps[:-1]).any():
            order = np.argsort(stamps, kind='stable')
            place = np.empty(len(order), np.int64)
            place[order] = np.arange(len(order))
            stamps, rows = stamps[order], place[rows]
            chosen = np.argsort(rows)
            rows, frames = rows[chosen], frames.take(chosen)
        return cls(stamps, rows, frames)


def can_kind(file: MDF4File, group: MDFGroup) -> 'int | None':
    """一个通道组里是哪种CAN帧。参数: file (MDF4File)、group (MDFGroup): 文件与通道组。返回: 帧型KIND_*；不是CAN帧时为None。异常: MDFError为文件损坏。"""
    return next((_KINDS[prefix] for channel in file.channels(group) if (prefix := channel.name.partition('.')[0]) in _KINDS), None)


class CANGroups:
    """文件里的CAN记录。

    字段: groups为[(MDFDataGroup, MDFGroup, 帧型)]，按文件先后；others为没有读的总线记录，{名字: 记录数}（LIN、FlexRay、CAN过载帧等）。
    通道号: 取文件里的BusChannel。没有写（没有这个字段或全是0）时，只有一路CAN就算通道1；有几路就报错并列出各组名。
    """

    def __init__(self, file: MDF4File) -> None:
        """找出各组。参数: file (MDF4File): 打开的文件。返回: None。异常: MDFError为没有CAN记录，或分不清通道。"""
        self.file, self.groups, self.others = file, [], {}
        for item in file.data_groups:
            for group in item.groups:
                if group.flags & VLSD_GROUP:
                    continue
                kind = can_kind(file, group)
                if kind is not None:
                    self.groups.append((item, group, kind))
                elif group.flags & BUS_EVENT:
                    name = next((channel.name.partition('.')[0] for channel in file.channels(group)[1:]), group.name)
                    self.others[name] = self.others.get(name, 0) + group.cycles
        if not self.groups:
            raise MDFError(file.path, 'this file holds no CAN frames; if it holds measured signals, write source_type: signal_mdf')
        routes = {}
        for _, group, _ in self.groups:
            source, label = group.source, group.name or f'group {group.number}'
            # 同一路CAN的数据帧、远程帧、错误帧分在几组里，来源相同。
            routes.setdefault((source.path or source.name) if source and source.bus == BUS_CAN else label, label)
        self._routes = routes

    def frames(self) -> Iterator:
        """按时间先后交出全部CAN帧。参数: 无。返回: CANFrames的迭代器。异常: 见parts。"""
        for part in self.parts():
            yield part.frames

    def parts(self, pick: 'Callable | None' = None) -> Iterator:
        """按时间先后走过全部CAN帧，只取要的那些的内容。

        参数: pick (Callable | None): 输入含扩展标志的ID与通道两个数组，返回要哪些帧的布尔数组；None为全要。不要的帧只计数与核对时间先后，不看长度、DLC与数据。
        返回: CANPart的迭代器。异常: MDFError为字段或时间不对；其余见read_groups。
        """
        streams = []
        for item in self.file.data_groups:
            wanted = [(group, kind) for owner, group, kind in self.groups if owner is item]
            if wanted:
                streams.append(_Stream(self, item, wanted, pick))
        held = 0
        try:
            while True:
                unfinished = [stream for stream in streams if not stream.done]
                # 每条流以后只会再来不早于horizon的帧，所以早于全部horizon的已经齐了。
                frontier = min((stream.horizon for stream in unfinished), default=None)
                ready = [part for stream in streams for part in stream.take(frontier)]
                if ready:
                    ready.sort(key=lambda item: item[0])
                    yield CANPart.merge([part for _, part in ready])
                if not unfinished:
                    return
                min(unfinished, key=lambda stream: stream.horizon).pull(_START if frontier is None else frontier)
                # 等着合并的帧与合并出的一份都算进内存额度。
                need = 2 * sum(stream.held for stream in streams)
                if need > held:
                    _reserve_owned_ram(self.file, need - held, '_held_cost')
                    held = need
        finally:
            _release_owned_ram(self.file, min(held, self.file._held_cost), '_held_cost')

    def edges(self) -> 'tuple | None':
        """只读各组的第一条与最后一条，得到全部CAN帧的最早与最晚时刻。

        参数: 无。返回: (最早, 最晚)，距开始时刻的纳秒；没有帧时是(None, None)。几种记录混写、记录数没有写的文件要读完才知道，返回None。
        异常: MDFError为时间通道不对或记录缺失。
        """
        if any(len(item.groups) != 1 or not self.file.counted(group) for item, group, _ in self.groups):
            return None
        found = []
        for item, group, _ in self.groups:
            if group.cycles:
                clock = MasterClock(self.file, group, item.id_bytes)
                found += [int(clock.stamps(self.file.record_at(item, index), index)[0]) for index in (0, group.cycles - 1)]
        return (min(found), max(found)) if found else (None, None)

    def missing_channel(self) -> int:
        """文件没有写通道号时用几号。参数: 无。返回: 1。异常: MDFError为有几路CAN，分不清。"""
        if len(self._routes) > 1:
            raise MDFError(self.file.path, f'the CAN channel numbers are not recorded, and there are several CAN buses ({", ".join(self._routes.values())}); '
                                           'export the file again with channel numbers')
        return 1


class _Stream:
    """一个数据组里的CAN帧，一趟读完。

    状态: horizon为以后来的帧不会早于的时刻；done为读完；_parts为读到、还没交出的(组序号, CANPart)。只有一组时horizon就是读到的最后一帧；
    几组混写时，少见的那组（例如错误帧）下一条在哪里不知道，按“混写的记录大致按时间先后”取已见的最晚时刻减去_SLACK_NS，来得更晚就报错。
    """

    def __init__(self, owner: CANGroups, item: MDFDataGroup, wanted: list, pick: 'Callable | None') -> None:
        """参数: owner (CANGroups): 所属；item (MDFDataGroup): 数据组；wanted (list): [(MDFGroup, 帧型)]；pick (Callable | None): 见CANGroups.parts。返回: None。异常: 见_GroupFields。"""
        self._file, self._pick = owner.file, pick
        self._fields = {group: _GroupFields(owner, item, group, kind) for group, kind in wanted}
        self._source = read_groups(owner.file, item, {group: fields.variable for group, fields in self._fields.items()})
        self._last, self._counts, self._parts = {}, {}, deque()
        self.horizon, self.done = _START, False

    def pull(self, handed: int) -> None:
        """再读一段。参数: handed (int): 早于这个时刻的帧已经交出。返回: None。异常: MDFError为时间倒退。"""
        found = next(self._source, None)
        if found is None:
            self.done = True
            return
        for group, block, values in found:
            seen, last = self._counts.get(group, 0), self._last.get(group, _START)
            if not len(block):
                continue
            part = self._fields[group].part(block, values, seen, self._pick)
            stamps = part.stamp_ns
            back = np.flatnonzero(stamps[1:] < stamps[:-1])
            if stamps[0] < last or back.size:
                place = seen + (0 if stamps[0] < last else int(back[0]) + 1)
                raise MDFError(self._file.path, f'time goes backwards at record {place} of group {group.number}')
            if stamps[0] < handed:
                raise MDFError(self._file.path, f'the records of group {group.number} were written more than {_SLACK_NS // 10 ** 9} s late; sort the file with the recording tool first')
            self._last[group], self._counts[group] = int(stamps[-1]), seen + len(part)
            self._parts.append((group.index, part))
        # 同一段里各组都收到以后才能推进：先收到的组已经走到这一段的末尾，后收到的组还从开头算起。
        if self._last:
            newest = max(self._last.values())
            self.horizon = newest if len(self._fields) == 1 else newest - _SLACK_NS

    @property
    def held(self) -> int:
        """还没交出的帧占的内存。参数: 无。返回: 字节数。异常: 无。"""
        return sum(part.nbytes for _, part in self._parts)

    def take(self, frontier: 'int | None') -> list:
        """取走早于某时刻的帧。参数: frontier (int | None): 时刻，None为全部。返回: [(组序号, CANPart)]，同一组的按先后。异常: 无。"""
        result, rest = [], deque()
        for index, part in self._parts:
            count = len(part) if frontier is None else int(np.searchsorted(part.stamp_ns, frontier, 'left'))
            if count == len(part):
                result.append((index, part))
            elif not count:
                rest.append((index, part))
            else:
                before, after = part.split(count)
                result.append((index, before))
                rest.append((index, after))
        self._parts = rest
        return result


class _GroupFields:
    """一个CAN通道组的各字段在记录里的位置。variable为要另外取内容的变长通道（数据字节存成变长时才有）。"""

    def __init__(self, owner: CANGroups, item: MDFDataGroup, group: MDFGroup, kind: int) -> None:
        """参数: owner (CANGroups): 所属；item (MDFDataGroup): 数据组；group (MDFGroup): 通道组；kind (int): 帧型。返回: None。
        异常: MDFError为缺时间、ID或数据，数据字节的写法不认识。"""
        self._owner, self._file, self._group, self._kind, self._id_bytes = owner, owner.file, group, kind, item.id_bytes
        self._clock = MasterClock(owner.file, group, item.id_bytes)
        self._places = {}
        waiting = list(owner.file.channels(group))
        while waiting:
            channel = waiting.pop(0)
            prefix, _, name = channel.name.rpartition('.')
            if prefix in _KINDS:
                self._places.setdefault(name, channel)
            waiting += channel.children
        missing = [name for name in (('ID', 'DataBytes') if kind == KIND_DATA else ('ID',) if kind == KIND_REMOTE else ()) if name not in self._places]
        if missing:
            raise MDFError(self._file.path, f'group {group.number} is a CAN frame group without {" and ".join(missing)}')
        data = self._places.get('DataBytes')
        if data is not None and (data.data_type != 10 or data.bit_offset or data.bit_count % 8 or data.kind not in (0, VLSD, MLSD)):
            raise MDFError(self._file.path, f'the data bytes of group {group.number} are stored in a way that is not supported')
        self.variable = (data,) if data is not None and data.kind == VLSD else ()

    def _number(self, block: RecordBlock, name: str, dtype: type, default: 'int | None' = 0) -> 'np.ndarray | None':
        """取一个整数字段。参数: block (RecordBlock): 记录；name (str): 字段名；dtype (type): 结果类型；default (int | None): 没有这个字段时的值。
        返回: 数组；没有字段且default为None时为None。异常: MDFError为不是整数、必需的字段标着无效。"""
        channel = self._places.get(name)
        if channel is None:
            return None if default is None else np.full(len(block), default, dtype)
        values = raw_numbers(self._file, block, self._id_bytes, channel)
        if values.dtype == np.float64:
            raise MDFError(self._file.path, f'{channel.name} is not an integer')
        bad = invalid_rows(block, self._id_bytes, self._group, channel)
        if bad is not None and bad.any():
            if name == 'ID':
                raise MDFError(self._file.path, f'{channel.name} is marked as invalid in group {self._group.number}')
            values = np.where(bad, np.uint64(default or 0), values.astype(np.uint64))
        return values.astype(dtype)

    def part(self, block: RecordBlock, values: dict, seen: int, pick: 'Callable | None') -> CANPart:
        """把一批记录变成CAN帧。参数: block (RecordBlock): 记录；values (dict): 变长数据，见read_groups；seen (int): 这组前面已有几条，报错用；
        pick (Callable | None): 见CANGroups.parts。返回: CANPart。异常: MDFError为ID超出范围、长度不对、分不清通道。"""
        kind, stamps = self._kind, self._clock.stamps(block)
        identifier = self._number(block, 'ID', np.uint32)
        extended = self._number(block, 'IDE', np.uint32, None)
        # 没有IDE字段时，看ID的最高位；都没有写就按大小判断。
        extended = (identifier & EXTENDED_BIT != 0) | (identifier & 0x7FFFFFFF > 0x7FF) if extended is None else extended != 0
        identifier = identifier & np.uint32(0x7FFFFFFF)
        wrong = identifier > np.where(extended, 0x1FFFFFFF, 0x7FF)
        if wrong.any():
            raise MDFError(self._file.path, f'the CAN ID of record {seen + int(np.argmax(wrong))} in group {self._group.number} is too large')
        identifier = np.where(extended, identifier | np.uint32(EXTENDED_BIT), identifier).astype(np.uint32)
        channel = self._number(block, 'BusChannel', np.uint32)
        if not channel.all():
            if channel.any():
                raise MDFError(self._file.path, f'group {self._group.number} mixes frames with and without a CAN channel number')
            channel[:] = self._owner.missing_channel()
        rows, every = np.arange(len(block)), stamps
        if pick is not None:
            rows = np.flatnonzero(pick(identifier, channel))
            if len(rows) < len(block):
                # 其余字段只取要的帧的，不要的帧不再往下看。
                block, stamps, identifier, channel = block.rows(rows), stamps[rows], identifier[rows], channel[rows]
                values = {name: (data[rows], length[rows]) for name, (data, length) in values.items()}
        count = len(block)
        flags = np.where(self._number(block, 'Dir', np.uint8) != 0, FLAG_TX, 0).astype(np.uint8)
        dlc = self._number(block, 'DLC', np.uint8, None)
        if kind == KIND_REMOTE:
            flags |= FLAG_REMOTE if dlc is not None else FLAG_REMOTE | FLAG_REMOTE_NO_DLC
            empty = np.zeros(count, np.uint8)
            dlc = empty if dlc is None else dlc
            kinds, length, data = np.full(count, kind, np.uint8), empty, np.zeros((count, 8), np.uint8)
        else:
            data, length = self._content(block, values, dlc)
            fast = (self._number(block, 'EDL', np.uint8) != 0) | (length > 8)
            expected = np.where(fast, FD_SIZES[np.minimum(dlc, 15)], np.minimum(dlc, 8)) if dlc is not None else length
            if dlc is None:
                dlc = np.searchsorted(FD_SIZES, length).astype(np.uint8)
                expected = np.where(fast, FD_SIZES[dlc], length)
            if kind == KIND_DATA and (length != expected).any():
                at = int(np.argmax(length != expected))
                raise MDFError(self._file.path, f'record {seen + int(rows[at])} in group {self._group.number} has {int(length[at])} data bytes, but its DLC is {int(dlc[at])}')
            # DLC只有4位；写成更大的数时，CAN FD帧按最长的一档算，上面已核对过长度。
            dlc = np.where(fast, np.minimum(dlc, 15), dlc).astype(np.uint8)
            for name, mark in (('BRS', FLAG_BRS), ('ESI', FLAG_ESI)):
                flags |= np.where(fast & (self._number(block, name, np.uint8) != 0), mark, 0).astype(np.uint8)
            kinds = np.full(count, kind, np.uint8) if kind == KIND_ERROR else np.where(fast, KIND_FD, KIND_DATA).astype(np.uint8)
        return CANPart(every, rows, CANFrames(stamps, kinds, channel, identifier, flags, dlc, length.astype(np.uint8), data))

    def _content(self, block: RecordBlock, values: dict, dlc: 'np.ndarray | None') -> tuple:
        """取数据字节。参数: block (RecordBlock): 记录；values (dict): 变长数据；dlc (np.ndarray | None): 各帧的DLC编码，文件里没有时为None。返回: (uint8矩阵，宽度至少8；int64长度)。异常: MDFError为长度超过存放的宽度。"""
        channel = self._places.get('DataBytes')
        if channel is None:
            return np.zeros((len(block), 8), np.uint8), np.zeros(len(block), np.int64)
        if channel.kind == VLSD:
            data, length = values[channel.name]
        else:
            room = channel.bit_count // 8
            length = self._number(block, 'DataLength', np.int64, None)
            if length is None:
                fast = self._number(block, 'EDL', np.uint8) != 0
                length = np.full(len(block), room) if dlc is None else np.where(fast, FD_SIZES[np.minimum(dlc, 15)], np.minimum(dlc, 8))
            if (length > room).any() or (length < 0).any():
                raise MDFError(self._file.path, f'a frame in group {self._group.number} declares more data bytes than the {room} stored')
            # 只取最长的一帧用到的字节：很多文件给每帧都留64字节。
            data = self._file.field(block, self._id_bytes, channel, int(length.max(initial=0)))
            unused = np.arange(data.shape[1]) >= length[:, None]
            if unused.any():
                data[unused] = 0
        if length.max(initial=0) > 64:
            raise MDFError(self._file.path, f'a frame in group {self._group.number} has more than 64 data bytes')
        if data.shape[1] < 8:
            data = np.concatenate([data, np.zeros((len(block), 8 - data.shape[1]), np.uint8)], axis=1)
        return data, length
