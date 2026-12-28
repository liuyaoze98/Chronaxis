"""MDF 4里未排序的记录与变长数据（MF4-01/A3）。

职责: 数据记录仪为了写得快，把几种记录按到达先后混写在一个数据组里，每条前面带编号；CAN的数据字节还常常另存成变长数据，定长记录里只留它的
    位置。这里把混写的记录按种类分开、把变长数据对回各条记录，整批交出。已排序的数据组也走同一个入口。
输入: MDF4File、数据组、要的通道组与其中的变长通道。输出: 每读完一段交出一个列表，各项是(通道组, RecordBlock, {通道名: (内容矩阵, 长度)})。
流程: 只看编号与变长记录的长度，整批找出各条的起点（见_Layout）；之后全部用numpy按起点整批取。
约束: 不逐条建对象。变长数据须按记录先后存放（记录仪与公开说明都是这样），否则报错。
"""
from bisect import bisect_left
from collections import deque
from collections.abc import Iterator, Mapping
from struct import Struct

import numpy as np

from ..results.budget import _release_owned_ram, _reserve_owned_ram
from .mdf_blocks import OFFSETS_OPEN, VLSD_GROUP, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock

_LENGTH = Struct('<I')  # 变长数据每一项前面的长度。
_WINDOW = 1 << 16  # 一次在多少字节里找起点：处理器缓存放得下。
_PRUNE_ROUNDS = 2  # 去掉几遍没有谁指向的位置；再多几乎去不掉什么。
_LEAST_REPEATS = 256  # 重复不到这么多遍，整段认就不划算。
_WALK_RAM = 8 << 20  # 找起点时的临时数组预约多少内存。


class VariableBlock:
    """一批变长数据：data为uint8数组，starts、lengths为各项内容的起点与长度，keys为各项的编号（在整串里的位置，或第几项），递增。"""

    __slots__ = ('data', 'starts', 'lengths', 'keys')  # 只允许这些属性，含义见类说明。

    def __init__(self, data: np.ndarray, starts: np.ndarray, lengths: np.ndarray, keys: np.ndarray) -> None:
        """参数: data (np.ndarray): 全部内容；starts (np.ndarray): 各项的起点；lengths (np.ndarray): 各项的长度；keys (np.ndarray): 各项的编号。返回: None。异常: 无。"""
        self.data, self.starts, self.lengths, self.keys = data, starts, lengths, keys


class VariableFeed:
    """一个变长通道的内容：陆续收进VariableBlock，再按记录里写的位置整批取出。

    状态: 只留还可能用到的那几批；count为收过的项数，position为下一项在整串里的位置。by_order为True时记录里的位置不可信（没有回填），
    第几条记录就取第几项。
    """

    def __init__(self, file: MDF4File, name: str, by_order: bool) -> None:
        """参数: file (MDF4File): 文件，报错用；name (str): 通道名；by_order (bool): 见类说明。返回: None。异常: 无。"""
        self._file, self._name, self._by_order = file, name, by_order
        self._blocks, self._asked = deque(), 0
        self.count = self.position = 0

    def add(self, data: np.ndarray, starts: np.ndarray, lengths: np.ndarray) -> None:
        """收进一批。参数: data (np.ndarray): uint8；starts (np.ndarray): 各项长度字段的位置；lengths (np.ndarray): 各项内容的长度。返回: None。异常: 无。"""
        if not len(starts):
            return
        ends = np.cumsum(lengths + _LENGTH.size)
        keys = self.count + np.arange(len(starts)) if self._by_order else self.position + ends - lengths - _LENGTH.size
        self._blocks.append(VariableBlock(data, starts + _LENGTH.size, lengths, keys))
        self.count += len(starts)
        self.position += int(ends[-1])

    def ready(self, keys: np.ndarray) -> int:
        """这些位置里，从头数有几个的内容已经收到。参数: keys (np.ndarray): 各条记录里的位置，不减。返回: int。异常: 无。"""
        return int(np.searchsorted(keys, self._blocks[-1].keys[-1], 'right')) if self._blocks else 0

    def keys(self, block: RecordBlock, channel: MDFChannel, id_bytes: int) -> np.ndarray:
        """取一批记录里写的位置。参数: block (RecordBlock): 记录；channel (MDFChannel): 变长通道；id_bytes (int): 记录编号字节数。返回: int64数组。异常: MDFError为位置倒退。"""
        if self._by_order:
            keys = self._asked + np.arange(len(block))
        else:
            keys = self._file.field(block, id_bytes, channel, 8).view('<u8')[:, 0].astype(np.int64)
            if (keys[1:] < keys[:-1]).any():
                raise MDFError(self._file.path, f'the data of channel {self._name} is not stored in record order, which is not supported')
        self._asked += len(block)
        return keys

    def take(self, keys: np.ndarray) -> tuple:
        """取出这些位置的内容。参数: keys (np.ndarray): 位置，都已收到。返回: (uint8矩阵，短的右边补0；int64长度)。异常: MDFError为位置上没有内容。"""
        parts, done = [], 0
        while done < len(keys):
            block = self._blocks[0]
            stop = done + int(np.searchsorted(keys[done:], block.keys[-1], 'right'))
            if stop == done:
                self._blocks.popleft()
                continue
            index = np.searchsorted(block.keys, keys[done:stop])
            if (block.keys[index] != keys[done:stop]).any():
                raise MDFError(self._file.path, f'a record points at a wrong place in the data of channel {self._name}')
            parts.append((block, index))
            done = stop
        lengths = np.concatenate([block.lengths[index] for block, index in parts]) if parts else np.zeros(0, np.int64)
        width, columns = int(lengths.max(initial=0)), []
        for block, index in parts:
            size = block.lengths[index]
            # 短的一项按同样的宽取会带上后面的字节，超出长度的部分清零。
            content = _rows(block.data, block.starts[index], width)
            if (size != width).any():
                content[np.arange(width) >= size[:, None]] = 0
            columns.append(content)
        return np.concatenate(columns) if columns else np.zeros((0, 0), np.uint8), lengths


def read_groups(file: MDF4File, item: MDFDataGroup, wanted: Mapping) -> Iterator:
    """读一个数据组里要的几个通道组，一趟读完。

    参数: file (MDF4File): 文件；item (MDFDataGroup): 数据组；wanted (Mapping): MDFGroup→要取内容的变长通道（MDFChannel元组，可以为空）。
    返回: 迭代器，每读完一段交出一个列表（可以为空），各项是(MDFGroup, RecordBlock, {通道名: (内容矩阵, 长度)})。同一组的严格按记录先后；
        一个列表里各组的记录来自文件的同一段，彼此的先后要靠时间判断。
    异常: MDFError为结构不对、编号没有声明、记录数或内容对不上；其余见MDF4File.plain_parts。
    """
    pending = {group.record_id: _Pending(file, item, group, channels) for group, channels in wanted.items()}
    if len(item.groups) == 1 and not item.groups[0].flags & VLSD_GROUP:
        for one in pending.values():
            streams = [_stored_values(file, channel.signal_data_at) for channel in one.channels]
            for block in file.record_blocks(item):
                one.blocks.append(block)
                # 记录与内容分开存放：内容收到够用为止。
                for feed, stream in zip(one.feeds, streams):
                    while not one.satisfied(feed) and (part := next(stream, None)) is not None:
                        feed.add(*part)
                yield list(one.emit())
            one.finish(True)
        return
    owners = {}
    for one in pending.values():
        for channel, feed in zip(one.channels, one.feeds):
            owners.setdefault(channel.signal_data_at, []).append(feed)
    feeds = {group.record_id: owners.get(group.address, ()) for group in item.groups if group.flags & VLSD_GROUP}
    for data, starts in _split(file, item):
        for record_id, places in starts.items():
            if record_id in feeds:
                if feeds[record_id] and len(places):
                    begin = places + item.id_bytes
                    lengths = _lengths(data, begin)
                    for feed in feeds[record_id]:
                        feed.add(data, begin, lengths)
            elif record_id in pending and len(places):
                pending[record_id].blocks.append(pending[record_id].gather(data, places))
        yield [part for one in pending.values() for part in one.emit()]
    for one in pending.values():
        one.finish(False)


class _Pending:
    """一个要读的通道组：已经分出来、变长内容还没到齐的记录。blocks为记录；feeds与channels一一对应；seen为交出过的条数。"""

    def __init__(self, file: MDF4File, item: MDFDataGroup, group: MDFGroup, channels: tuple) -> None:
        """参数: file (MDF4File): 所在的文件；item (MDFDataGroup): 数据组；group (MDFGroup): 通道组；channels (tuple): 变长通道。返回: None。异常: 无。"""
        self.file, self.item, self.group, self.channels = file, item, group, tuple(channels)
        self.size = item.id_bytes + group.data_bytes + group.invalid_bytes
        by_order = file.unfinished and bool(file.open_steps & OFFSETS_OPEN)
        self.feeds = [VariableFeed(file, channel.name, by_order) for channel in self.channels]
        self.blocks, self.ready, self.seen = deque(), deque(), 0

    def gather(self, data: np.ndarray, starts: np.ndarray) -> RecordBlock:
        """按起点整批取出记录。参数: data (np.ndarray): uint8；starts (np.ndarray): 各条的起点。返回: RecordBlock。异常: 无。"""
        step = int(starts[1] - starts[0]) if len(starts) > 1 else self.size
        if step >= self.size and starts[-1] - starts[0] == step * (len(starts) - 1) and (np.diff(starts) == step).all():
            # 间隔相同（帧长都一样）时不用逐条搬，直接看成一个矩阵。
            first = int(starts[0])
            return RecordBlock(np.lib.stride_tricks.as_strided(data[first:], (len(starts), self.size), (step, 1), writeable=False))
        return RecordBlock(_rows(data, starts, self.size))

    def _keyed(self) -> None:
        """给新来的记录取出各变长通道的位置。参数: 无。返回: None。异常: 见VariableFeed.keys。"""
        while self.blocks:
            block = self.blocks.popleft()
            self.ready.append((block, [feed.keys(block, channel, self.item.id_bytes) for feed, channel in zip(self.feeds, self.channels)]))

    def satisfied(self, feed: VariableFeed) -> bool:
        """一个变长通道的内容够不够现有的记录用。参数: feed (VariableFeed): 通道。返回: bool。异常: 见VariableFeed.keys。"""
        self._keyed()
        place = self.feeds.index(feed)
        return not self.ready or feed.ready(self.ready[-1][1][place]) == len(self.ready[-1][0])

    def emit(self) -> Iterator:
        """交出内容已经到齐的记录。参数: 无。返回: 迭代器，各项见read_groups。异常: 见VariableFeed.take。"""
        self._keyed()
        while self.ready:
            block, keys = self.ready[0]
            count = min([len(block)] + [feed.ready(item) for feed, item in zip(self.feeds, keys)])
            if not count:
                return
            whole = count == len(block)
            part = block if whole else block.head(count)
            yield self.group, part, {channel.name: feed.take(item[:count]) for channel, feed, item in zip(self.channels, self.feeds, keys)}
            self.seen += count
            if whole:
                self.ready.popleft()
                continue
            rest = RecordBlock(block.data[:, count:] if block.by_column else block.data[count:], block.by_column)
            self.ready[0] = rest, [item[count:] for item in keys]
            return

    def finish(self, sorted_group: bool) -> None:
        """数据读完后核对。参数: sorted_group (bool): 是否已排序（条数由record_blocks核对过）。返回: None。
        异常: MDFError为正常结束的文件里内容缺失或条数与声明不符。没有正常结束的文件只记一条说明。"""
        waiting = sum(len(block) for block, _ in self.ready)
        if self.file.unfinished:
            if waiting:
                self.file.notes.append(f'{self.file.path.name}: the recording was not closed properly; the last {waiting} records have no data and were dropped')
            return
        if waiting:
            raise MDFError(self.file.path, f'the data of {waiting} records in group {self.group.number} is missing')
        if not sorted_group and self.seen != self.group.cycles:
            raise MDFError(self.file.path, f'the file declares {self.group.cycles} records in group {self.group.number}, but it holds {self.seen}')


def _stored_values(file: MDF4File, at: int) -> Iterator:
    """已排序文件里单独存放的变长数据。参数: file (MDF4File): 文件；at (int): 数据的位置。返回: 迭代器，每项是VariableFeed.add的三个参数。异常: MDFError。"""
    for data, starts in _walk_chunks(file, at, b'SD', 0, {0: 0}):
        if len(starts[0]):
            yield data, starts[0], _lengths(data, starts[0])


def _split(file: MDF4File, item: MDFDataGroup) -> Iterator:
    """把混写的记录按编号分开。参数: file (MDF4File): 文件；item (MDFDataGroup): 数据组。返回: 迭代器，每项(uint8数组, {编号: 起点数组})。异常: MDFError。"""
    if not item.id_bytes or len({group.record_id for group in item.groups}) != len(item.groups):
        raise MDFError(file.path, 'this data group holds several kinds of records, but their record IDs are missing or repeated', item.address)
    if max(group.record_id for group in item.groups) >> 8 * item.id_bytes:
        raise MDFError(file.path, f'a record ID of this data group does not fit into {item.id_bytes} bytes', item.address)
    sizes = {group.record_id: 0 if group.flags & VLSD_GROUP else item.id_bytes + group.data_bytes + group.invalid_bytes for group in item.groups}
    return _walk_chunks(file, item.data_at, b'DT', item.id_bytes, sizes)


def _walk_chunks(file: MDF4File, at: int, kind: bytes, id_bytes: int, sizes: dict) -> Iterator:
    """顺着记录走一遍，一段一段交出各条的起点。

    参数: file (MDF4File): 文件；at (int): 数据的位置；kind (bytes): 数据块的种类；id_bytes (int): 编号字节数，0时只有一种（编号当作0）；
        sizes (dict): 编号→一条的字节数（含编号），0表示变长（编号后是4字节长度与内容）。
    返回: 迭代器，每项(uint8数组, {编号: 起点数组})。异常: MDFError为编号没有声明、数据在一条记录中间结束；没有正常结束的文件改为记一条说明。
    """
    layout, carry, stopped = _Layout(id_bytes, sizes), b'', False
    _reserve_owned_ram(file, _WALK_RAM, '_walk_cost')
    try:
        for segment, part in file.plain_parts(at, kind):
            data = file.restored(segment, part)
            if carry:
                data = carry + data
            whole = np.frombuffer(data, np.uint8)
            starts, position = layout.starts(whole)
            if position < len(data) and layout.size_at(whole, position) < 0:
                stopped = _unknown(file, int.from_bytes(data[position:position + id_bytes], 'little'), len(data) - position)
            carry = data[position:]
            if position:
                yield whole, layout.split(whole, starts)
            if stopped:
                # 停下之前分好的记录照样交出，后面的不再读。
                return
        if carry:
            if not file.unfinished:
                raise MDFError(file.path, f'the data ends inside a record ({len(carry)} bytes left)', at)
            file.dropped(len(carry))
    finally:
        _release_owned_ram(file, _WALK_RAM, '_walk_cost')


class _Layout:
    """一份数据里有哪几种记录，以及怎样整批找出每条的起点。

    做法: 每条记录的起点要顺着前一条的长度才知道，逐条走很慢。这里先把所有“看起来像起点”的位置都找出来（编号是声明过的），算出各自的下一条
        在哪里；没有谁指向的位置不会是起点，去掉。剩下的位置里，只要从开头起每个位置的下一条恰好就是后面那个位置，这一串就一定是对的；
        接不上的地方跳到它真正指向的位置继续。所以结果与逐条走完全相同，与猜得准不准无关。
        报文大多一样长，这时后面一长段只是重复前几条的排法：核对每一遍的编号与长度都相同，就一次认完（见_repeated）。
    """

    def __init__(self, id_bytes: int, sizes: dict) -> None:
        """参数: id_bytes (int)、sizes (dict): 见_walk_chunks。返回: None。异常: 无。"""
        self._id_bytes, self._sizes, self._prefix = id_bytes, sizes, id_bytes + _LENGTH.size
        self._keys, self._steps = tuple(sizes), np.array([-1, *sizes.values()], np.int64)
        # 编号→第几种，0为没有声明。编号超过两个字节的少见，逐条走。
        self._table = None
        if id_bytes and max(sizes) < 1 << 16:
            self._table = np.zeros(1 << 8 * min(id_bytes, 2), np.uint16)
            self._table[list(sizes)] = np.arange(1, len(sizes) + 1)
        self._firsts = sorted({key & 255 for key in sizes})  # 编号的第一个字节可能是哪些。

    def size_at(self, data: np.ndarray, position: int) -> int:
        """一条记录的字节数。参数: data (np.ndarray): uint8；position (int): 起点。返回: int；编号没有声明为-1，数据在编号或长度字段中间结束为0。异常: 无。"""
        head = data[position:position + self._prefix].tobytes()
        if len(head) < self._id_bytes:
            return 0
        size = self._sizes.get(int.from_bytes(head[:self._id_bytes], 'little'), -1)
        if size:
            return size
        return self._prefix + _LENGTH.unpack_from(head, self._id_bytes)[0] if len(head) == self._prefix else 0

    def starts(self, data: np.ndarray) -> tuple:
        """从头起一条接一条地找。参数: data (np.ndarray): uint8，第一个字节是一条记录的起点。返回: (各条完整记录的起点，停下的位置)；停在不完整的
        最后一条、没有声明的编号，或末尾。异常: 无。"""
        parts, position, end, skip, wait = [], 0, len(data), 0, 1
        while position < end:
            if parts and not skip:
                found, moved = self._repeated(data, parts[-1], position)
                if moved:
                    parts.append(found)
                    position, wait = position + moved, 1
                    continue
                # 不重复的数据里隔得越来越久才再试一次，免得白费时间。
                skip = wait = min(2 * wait, 64)
            skip = max(skip - 1, 0)
            found, moved = self._follow(data[position:position + _WINDOW])
            if not moved:
                # 这一条没有认出来（比一个窗口还长、编号没有声明、不完整）：单独看。
                moved = self.size_at(data, position)
                if moved <= 0 or position + moved > end:
                    break
                found = np.zeros(1, np.int64)
            parts.append(found + position)
            position += moved
        return np.concatenate(parts) if parts else np.zeros(0, np.int64), position

    def _repeated(self, data: np.ndarray, starts: np.ndarray, position: int) -> tuple:
        """看后面是不是一直重复刚才几条记录的排法。参数: data (np.ndarray): uint8；starts (np.ndarray): 刚找到的起点；position (int): 下一条的起点。
        返回: (各条起点，走过的字节数)；不重复或重复得太少时走过0个字节。异常: 无。"""
        recent = starts[-16:]
        # 最近几条的(编号, 长度)；两种记录可能恰好一样长，所以要连编号一起比。
        shapes = [(data[at:at + self._id_bytes].tobytes(), after - at) for at, after in zip(recent.tolist(), [*recent[1:].tolist(), position])]
        for count in (1, 2, 3, 4):
            # 最近的记录要按这个间隔重复过两遍以上才算。
            if len(shapes) >= 3 * count and shapes[count:] == shapes[:-count]:
                break
        else:
            return np.zeros(0, np.int64), 0
        sample = recent[-count:]
        period, places = position - int(sample[0]), sample - sample[0] + position
        repeats = (len(data) - position) // period
        if repeats < _LEAST_REPEATS:
            return np.zeros(0, np.int64), 0
        same = np.ones(repeats, bool)
        for origin, place in zip(sample.tolist(), places.tolist()):
            variable = not self._sizes[int.from_bytes(data[origin:origin + self._id_bytes].tobytes(), 'little')]
            for at in range(self._prefix if variable else self._id_bytes):
                same &= data[place + at::period][:repeats] == data[origin + at]
        if not same.all():
            repeats = int(np.argmin(same))
            if repeats < _LEAST_REPEATS:
                return np.zeros(0, np.int64), 0
        return (np.arange(repeats)[:, None] * period + places).reshape(-1), repeats * period

    def _follow(self, data: np.ndarray) -> tuple:
        """在一个窗口里整批找。参数: data (np.ndarray): uint8，第一个字节是一条记录的起点。返回: (各条完整记录的起点，停下的位置)；第一条就认不出时
        停下的位置是0。异常: 无。"""
        count, nothing = len(data), (np.zeros(0, np.int64), 0)
        if count < self._prefix + 1 or self._id_bytes and self._table is None:
            return nothing
        if self._id_bytes:
            # 先只比编号的第一个字节（整批比较很快），留下的位置再核对整个编号。
            first = data[:count - self._id_bytes + 1]
            alike = first == self._firsts[0]
            for value in self._firsts[1:]:
                alike |= first == value
            places = np.flatnonzero(alike)
            which = self._which(data, places)
            if len(self._firsts) != len(self._keys) or self._id_bytes > 1:
                places, which = places[which > 0], which[which > 0]
            step = self._steps[which]
        else:
            # 只有一种变长数据时没有编号可认：长度不到65536的位置都算，更长的由starts单独走。
            places = np.flatnonzero((data[2:-1] == 0) & (data[3:] == 0))
            step = np.zeros(len(places), np.int64)
        if not len(places) or places[0]:
            return nothing
        variable = np.flatnonzero(step == 0)
        if len(variable):
            # 长度字段不全的那几条，不管取到什么，编号加长度字段已经超出窗口。
            step[variable] = self._prefix + _lengths(data, np.minimum(places[variable] + self._id_bytes, count - _LENGTH.size))
        after = places + step
        for _ in range(_PRUNE_ROUNDS):
            pointed = np.zeros(count + 1, bool)
            pointed[np.minimum(after, count)] = True
            pointed[0] = True
            keep = np.flatnonzero(pointed[places])
            if len(keep) == len(places):
                break
            places, after = places[keep], after[keep]
        breaks, last = np.flatnonzero(after[:-1] != places[1:]).tolist(), len(places) - 1
        used, at = np.zeros(last + 2, np.int8), 0
        while True:
            near = bisect_left(breaks, at)
            stop = breaks[near] if near < len(breaks) else last
            moved = int(after[stop])
            whole = moved <= count
            used[at] += 1
            used[stop + whole] -= 1
            if moved >= count:
                break
            at = int(np.searchsorted(places, moved))
            if at > last or places[at] != moved:
                break
        return places[np.cumsum(used[:-1], dtype=np.int8) > 0], moved if whole else int(places[stop])

    def _which(self, data: np.ndarray, places: np.ndarray) -> np.ndarray:
        """这些位置上的编号是第几种（从1起，0为没有声明）。参数: data (np.ndarray): uint8；places (np.ndarray): 位置，后面的编号是完整的。返回: uint16数组。异常: 无。"""
        if self._id_bytes == 1:
            return self._table[data[places]]
        which = self._table[data[places] | data[places + 1].astype(np.uint16) << 8]
        for place in range(2, self._id_bytes):
            which[data[places + place] != 0] = 0
        return which

    def split(self, data: np.ndarray, starts: np.ndarray) -> dict:
        """按编号分开。参数: data (np.ndarray): uint8；starts (np.ndarray): 各条的起点。返回: {编号: 起点数组}。异常: 无。"""
        if len(self._keys) == 1:
            return {self._keys[0]: starts}
        if self._table is not None:
            which = self._which(data, starts)
            return {key: starts[np.flatnonzero(which == place + 1)] for place, key in enumerate(self._keys)}
        found = {key: [] for key in self._keys}
        for start in starts.tolist():
            found[int.from_bytes(data[start:start + self._id_bytes].tobytes(), 'little')].append(start)
        return {key: np.array(places, np.int64) for key, places in found.items()}


def _rows(data: np.ndarray, starts: np.ndarray, width: int) -> np.ndarray:
    """从若干起点各取同样多的字节。参数: data (np.ndarray): uint8；starts (np.ndarray): 起点，不减；width (int): 字节数。返回: 新的uint8矩阵；
    超出data末尾的部分是0。异常: 无。"""
    if not width or not len(starts):
        return np.zeros((len(starts), width), np.uint8)
    inside = int(np.searchsorted(starts, len(data) - width, 'right'))
    if inside == len(starts):
        return np.lib.stride_tricks.sliding_window_view(data, width)[starts]
    result = np.zeros((len(starts), width), np.uint8)
    if inside:
        result[:inside] = np.lib.stride_tricks.sliding_window_view(data, width)[starts[:inside]]
    # 靠近末尾的没有几条。
    for row in range(inside, len(starts)):
        tail = data[int(starts[row]):]
        result[row, :len(tail)] = tail
    return result


def _lengths(data: np.ndarray, at: np.ndarray) -> np.ndarray:
    """取若干位置上的4字节长度。参数: data (np.ndarray): uint8；at (np.ndarray): 位置，都在范围内。返回: int64数组。异常: 无。"""
    return np.ndarray((len(data) - 3,), '<u4', data, strides=(1,))[at].astype(np.int64)


def _unknown(file: MDF4File, key: int, left: int) -> bool:
    """遇到没有声明的记录编号。参数: file (MDF4File): 文件；key (int): 编号；left (int): 后面还有几个字节。返回: True（没有正常结束的文件，记一条说明后停止读取）。
    异常: MDFError为正常结束的文件。"""
    message = f'record ID {key} is not declared in this data group'
    if not file.unfinished:
        raise MDFError(file.path, message + '; the file is damaged')
    file.notes.append(f'{file.path.name}: the recording was not closed properly; reading stopped at an unknown record ({message}), {left} bytes were not read')
    return True
