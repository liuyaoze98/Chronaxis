"""从MDF 2、3、4文件里取测量信号，按时间归并成信号批次（MF4-01/C）。

职责: 按组名与通道名找到通道；一次打开按先后读几个文件；只取用到的组与通道；换算成物理数值或状态文字；把不同时间轴的组按时间归并，
    交出现有的SignalBatch，后面的规则、计算与窗口全部照用。
输入: MDFSignalSpec、信号定义。输出: SignalBatch的迭代器；list_groups给inspect列出组与通道。
流程: 打开→找通道→各数据组逐块读→换算与归一化→时间都已到齐的部分按时间先后切成批次交出。
时间: 坐标与报文来源can_mdf相同（见mdf模块），所以同一次测量的报文与信号可以放在一起分析；几个文件按开始时刻排先后，时间不能重叠。
约束: 不逐个样本建对象；内存按在手的数据预约。不带时间通道的组不能用。
"""
from collections import deque
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path

import numpy as np

from ..core.binding import SignalDefinition
from ..core.models import SourceRef
from ..core.numeric_numpy import DTYPES, NumericArray
from ..core.types import QualityFlag, SignalDType
from ..core.validation import require_identifier
from ..results.budget import ResourceBudget, _release_owned_ram, _reserve_owned_ram
from ..timebase.conversion import checked_add_ns
from .descriptions import describe_fields, source_timebase_identity
from .mdf import file_clock
from .mdf3_blocks import open_mdf
from .mdf_blocks import MASTER, VIRTUAL_MASTER, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock, VLSD_GROUP
from .mdf_records import read_groups
from .mdf_rules import ValueRule, value_rule
from .mdf_spec import MDFField, MDFSignalSpec
from .mdf_values import MasterClock, invalid_rows, raw_numbers, raw_texts
from .models import ReadRequest, SignalBatch, SignalSeries, SourceCapabilities, SourceDescription
from .protocol import BatchValidator, SourceClosedError, SourceReadError

_MISSING = int(QualityFlag.MISSING)


@dataclass(frozen=True, slots=True)
class FoundChannel:
    """找到的通道。item、group为所在的数据组与通道组；channel为通道；rule为换算。"""
    item: MDFDataGroup  # 所在的数据组。
    group: MDFGroup  # 所在的通道组。
    channel: MDFChannel  # 通道。
    rule: ValueRule  # 怎样换算。


def flat_channels(file: MDF4File, group: MDFGroup) -> Iterator:
    """一个组的全部通道，结构通道的下级也列出。参数: file (MDF4File)、group (MDFGroup): 文件与组。返回: MDFChannel的迭代器。异常: MDFError。"""
    waiting = deque(file.channels(group))
    while waiting:
        channel = waiting.popleft()
        yield channel
        waiting.extendleft(reversed(channel.children))


class ChannelIndex:
    """按名字找通道；一个打开的文件用一个，各组的通道只列一遍。状态: _by_name为通道名→[(数据组, 组, 通道)]，第一次不写组名地找时建立。"""

    def __init__(self, file: MDF4File) -> None:
        """参数: file (MDF4File): 打开的文件。返回: None。异常: 无。"""
        self.file, self._by_name = file, None

    def _pairs(self) -> list:
        """有记录的各组。参数: 无。返回: [(数据组, 组)]。异常: MDFError。"""
        return [(item, group) for item in self.file.data_groups for group in item.groups if not group.flags & VLSD_GROUP]

    def _names(self, pairs: list) -> dict:
        """列出这些组的通道。参数: pairs (list): 见_pairs。返回: 通道名→[(数据组, 组, 通道)]。异常: MDFError。"""
        found = {}
        for item, group in pairs:
            for channel in flat_channels(self.file, group):
                if not channel.is_array:
                    found.setdefault(channel.name, []).append((item, group, channel))
        return found

    def find(self, field: MDFField) -> FoundChannel:
        """找一个通道。参数: field (MDFField): 要找的。返回: FoundChannel。
        异常: MDFError为没有这个组或通道（列出相近的名字）、几个组里都有却没写是哪一组、换算不支持。"""
        path = self.file.path
        if field.group is None:
            if self._by_name is None:
                self._by_name = self._names(self._pairs())
            names = self._by_name
        else:
            pairs = self._pairs()
            chosen = [pair for pair in pairs if (pair[1].number == field.group if type(field.group) is int else pair[1].name == field.group)]
            if not chosen:
                raise MDFError(path, f'there is no group {field.group!r}; the groups are: {_few([_label(group) for _, group in pairs])}')
            names = self._names(chosen)
        found = names.get(field.channel, ())
        if not found:
            near = get_close_matches(field.channel, names, 3, 0.5)
            raise MDFError(path, f'there is no channel {field}' + (f'; similar names: {", ".join(near)}' if near else '') + '. chronaxis inspect lists all groups and channels')
        if len(found) > 1:
            raise MDFError(path, f'channel {field} is in several groups ({_few([_label(group) for _, group, _ in found])}); write field: '
                                 f'{{group: {found[0][1].number}, channel: {field.channel}}} with the group name or number you need')
        item, group, channel = found[0]
        return FoundChannel(item, group, channel, value_rule(self.file, channel))


def _label(group: MDFGroup) -> str:
    """组的叫法。参数: group (MDFGroup): 组。返回: 组号，有名字时加名字。异常: 无。"""
    return f'{group.number} {group.name}'.strip()


def _few(names: list) -> str:
    """最多列十个名字。参数: names (list): 文字。返回: str。异常: 无。"""
    return ', '.join(names[:10]) + (f' and {len(names) - 10} more' if len(names) > 10 else '')


class _Column:
    """一个信号在一个文件里怎样取。definition为信号定义；found为通道；normalizer为整列归一化器；plain为True时整数原样就是结果。"""

    def __init__(self, definition: SignalDefinition, found: FoundChannel, backend: str) -> None:
        """参数: definition (SignalDefinition)、found (FoundChannel): 见类说明；backend (str): 'reference'或'numpy'。返回: None。异常: 无。"""
        from ..execution.column_session import _Normalizer
        self.definition, self.found, self.state = definition, found, MDFField.from_key(definition.field).state
        self.mode = 'column' if backend == 'numpy' else 'reference'
        self.normalizer = _Normalizer(definition, backend)
        one = definition
        self.plain = (one.dtype in (SignalDType.INT64, SignalDType.UINT64) and one.scale == 1 and one.offset == 0 and one.direction_factor == 1
                      and not (one.choices or one.invalid_values or one.invalid_ranges or one.valid_range or one.capture_code))

    def _fits(self, raw: object) -> bool:
        """一批原始值能不能原样放进声明的整数类型。参数: raw (object): 数组或文字列表。返回: bool。异常: 无。"""
        if getattr(raw, 'dtype', None) not in (np.dtype(np.int64), np.dtype(np.uint64)):
            return False
        if self.definition.dtype is SignalDType.INT64:
            return raw.dtype == np.int64
        return raw.dtype == np.uint64 or not len(raw) or int(raw.min()) >= 0

    def take(self, file: MDF4File, block: RecordBlock) -> tuple:
        """取一批记录的值。参数: file (MDF4File): 文件；block (RecordBlock): 记录。返回: (有效, 原因, 取值, 原码列或None)。异常: MDFError、归一化的错误。"""
        found, count, code = self.found, len(block), None
        if found.rule.is_text:
            raw = raw_texts(file, block, found.item.id_bytes, found.channel)
        else:
            raw = raw_numbers(file, block, found.item.id_bytes, found.channel)
            raw = found.rule.codes(raw) if self.state else found.rule.numbers(raw)
            if raw.dtype == np.uint64 and (not count or int(raw.max()) < 1 << 63):
                raw = raw.view(np.int64)
        if self.plain and self._fits(raw):
            valid, quality, values = np.ones(count, bool), np.zeros(count, np.uint16), raw.astype(self.normalizer.dtype, copy=False)
        else:
            # 超过int64的无符号数逐个按整数处理，不先变成浮点数。
            raw = raw.tolist() if getattr(raw, 'dtype', None) == np.uint64 else raw
            valid, quality, values = self.normalizer.columns(self.mode, raw, count)
        bad = invalid_rows(block, found.item.id_bytes, found.group, found.channel)
        if self.definition.capture_code:
            from ..core.enum_codes import code_column
            distinct, inverse = np.unique(raw if hasattr(raw, 'dtype') else np.array(raw, object), return_inverse=True)
            code = [getattr(code_column(self.definition, tuple(distinct.tolist())), name)[inverse.reshape(-1)] for name in ('values', 'valid', 'quality')]
        if bad is not None and bad.any():
            # 文件标着无效的样本：没有可用的值。
            valid, quality, values = valid & ~bad, np.where(bad, _MISSING, quality).astype(np.uint16), np.where(bad, np.zeros(1, values.dtype), values)
            if code is not None:
                code = [np.where(bad, np.zeros(1, code[0].dtype), code[0]), code[1] & ~bad, np.where(bad, _MISSING, code[2]).astype(np.uint16)]
        return valid, quality, values, code


class _Lane:
    """一个通道组里要取的信号，与已经读到、还没有交出的部分。

    columns为_Column，空的表示只看时间；parts为(时间, {信号: 取值})；last为读到的最后时刻；done为读完；row为已经编过的样本序号。
    """

    def __init__(self, file: MDF4File, item: MDFDataGroup, group: MDFGroup, columns: list, row: int) -> None:
        """参数: file (MDF4File): 文件；item (MDFDataGroup): 所在的数据组；group (MDFGroup): 所在的通道组；columns (list): 要取的信号；row (int): 第一个样本的序号。返回: None。异常: MDFError为没有时间通道。"""
        self.file, self.item, self.group, self.columns, self.row = file, item, group, columns, row
        self.clock = MasterClock(file, group, item.id_bytes)
        self.parts, self.last, self.done = deque(), None, False

    def add(self, block: RecordBlock, base: int, values: bool) -> int:
        """收下一批记录。参数: block (RecordBlock): 记录；base (int): 文件开始时刻的分析坐标；values (bool): False时只要时间。返回: 占用的字节数。异常: MDFError为时间倒退。"""
        stamps = self.clock.stamps(block)
        if not len(stamps):
            return 0
        if (np.diff(stamps) < 0).any() or self.last is not None and int(stamps[0]) + base < self.last:
            raise MDFError(self.file.path, f'time goes backwards in group {_label(self.group)}, so its signals cannot be read in order')
        checked_add_ns(int(stamps[-1]), base)
        checked_add_ns(int(stamps[0]), base)
        stamps = stamps + base
        taken = {column.definition.name: column.take(self.file, block) for column in self.columns} if values else {}
        self.last = int(stamps[-1])
        self.parts.append((stamps, taken))
        return stamps.nbytes * 2 + sum(part.nbytes for item in taken.values() for part in (*item[:3], *(item[3] or ())))

    def release(self, before: 'int | None') -> 'tuple | None':
        """取出时间早于某个时刻的样本。参数: before (int | None): 时刻（不含），None为全部。返回: (时间, {信号: 取值}, 第一个样本的序号)；没有时为None。异常: 无。"""
        ready = []
        while self.parts:
            stamps, taken = self.parts[0]
            count = len(stamps) if before is None else int(np.searchsorted(stamps, before, 'left'))
            if not count:
                break
            if count == len(stamps):
                ready.append(self.parts.popleft())
                continue
            ready.append((stamps[:count], {name: _cut(item, slice(None, count)) for name, item in taken.items()}))
            self.parts[0] = stamps[count:], {name: _cut(item, slice(count, None)) for name, item in taken.items()}
            break
        if not ready:
            return None
        first, self.row = self.row, self.row + sum(len(stamps) for stamps, _ in ready)
        if len(ready) == 1:
            return *ready[0], first
        merged = {name: tuple(np.concatenate(parts) for parts in zip(*(taken[name][:3] for _, taken in ready))) + (
            None if item[3] is None else [np.concatenate(parts) for parts in zip(*(taken[name][3] for _, taken in ready))],) for name, item in ready[0][1].items()}
        return np.concatenate([stamps for stamps, _ in ready]), merged, first


def _cut(item: tuple, where: slice) -> tuple:
    """取一段样本。参数: item (tuple): _Column.take的结果；where (slice): 哪一段。返回: 同样的四项。异常: 无。"""
    return *(part[where] for part in item[:3]), None if item[3] is None else [part[where] for part in item[3]]


class MDFSignalAdapter:
    """测量信号来源的读取器，用法与信号表的相同：iter_batches给出一次读取，用完close。状态: closed为已关闭；reads为还开着的读取。"""

    def __init__(self, budget: ResourceBudget, spec: MDFSignalSpec, session_id: str, signals: tuple, *, backend: str = 'numpy', clock_only: tuple = (),
                 retain_original: bool = False, threads: int = 1) -> None:
        """参数: budget (ResourceBudget): 内存额度；spec (MDFSignalSpec): 声明；session_id (str): 会话；signals (tuple): 信号定义，要属于这个来源；backend (str): 归一化用的后端；
        clock_only (tuple): 只要更新时间的信号名；retain_original (bool): 要不要保留换算前的值，这个来源不提供；threads (int): 用几个线程解压。返回: None。异常: TypeError、ValueError。"""
        if type(spec) is not MDFSignalSpec or type(signals) is not tuple or backend not in ('reference', 'numpy'):
            raise TypeError('A measurement source needs its spec, a tuple of signals and a backend')
        require_identifier(session_id, 'mdf.session_id')
        if any(item.source != spec.name for item in signals) or len({item.name for item in signals}) != len(signals):
            raise ValueError(f'{spec.name}: signals have conflicting sources or names')
        if retain_original:
            raise ValueError('A measurement source does not keep original values')
        self.budget, self.spec, self.session_id, self.signals, self.backend = budget, spec, session_id, signals, backend
        self.clock_only, self.threads, self.closed, self.reads = frozenset(clock_only), threads, False, set()

    def describe(self) -> SourceDescription:
        """来源说明。参数: 无。返回: SourceDescription，数据范围要读了才知道。异常: SourceClosedError。"""
        self._ensure_open()
        fields = describe_fields(self.spec.name, self.signals, {'offset_ns': self.spec.offset_ns,
                                                                'source_timebase_sha256': source_timebase_identity(self.spec.timebase, self.spec.offset_ns)})
        return SourceDescription(self.spec.name, fields, self.spec.timebase.timebase_id, None, None,
                                 SourceCapabilities(True, False, True, False, (), ('no raw frame export',)), metadata_status='declared')

    def iter_batches(self, request: ReadRequest, *, observe_bounds: bool = False) -> 'MDFSignalRead':
        """开始一次读取。参数: request (ReadRequest): 要哪些信号、一批最多多少样本；observe_bounds (bool): 与信号表的写法一致，本来源总是记首末时刻。返回: MDFSignalRead。异常: 见MDFSignalRead。"""
        self._ensure_open()
        if not isinstance(request, ReadRequest) or request.session_id != self.session_id:
            raise ValueError(f'{self.spec.name}: wrong session in the request')
        read = MDFSignalRead(self, request)
        self.reads.add(read)
        return read

    def _ensure_open(self) -> None:
        """参数: 无。返回: None。异常: SourceClosedError为已关闭。"""
        if self.closed:
            raise SourceClosedError(f'{self.spec.name}: the source is closed')

    def close(self) -> None:
        """关闭还开着的读取；可以重复调用。参数: 无。返回: None。异常: 关闭错误。"""
        self.closed = True
        for read in tuple(self.reads):
            read.close()


class MDFSignalRead:
    """一次读取，逐个交出SignalBatch。状态: closed为已关闭；observed_start为第一个样本的时刻；notes为要告诉用户的事（英文句子）。"""

    def __init__(self, owner: MDFSignalAdapter, request: ReadRequest) -> None:
        """参数: owner (MDFSignalAdapter): 来源；request (ReadRequest): 请求。返回: None。异常: ValueError为请求了没有的信号。"""
        self.owner, self.request, self._budget = owner, request, owner.budget
        self._validator = BatchValidator(owner.describe(), request)
        by_name = {item.name: item for item in owner.signals}
        self._definitions = tuple(by_name[name] for name in request.signal_names)
        self._refs = {item.name: SourceRef(owner.session_id, owner.spec.name, item.field) for item in self._definitions}
        self._held_cost = self._part_cost = 0
        self._rules = {}  # 信号名→第一个文件里的换算，后面的文件要与它一致。
        self.closed, self.observed_start, self.notes = False, None, []
        self._file = self._pool = None
        self._batches = self._iterate()

    def __iter__(self) -> 'MDFSignalRead':
        """参数: 无。返回: 自己。异常: 无。"""
        return self

    def __next__(self) -> SignalBatch:
        """下一批。参数: 无。返回: SignalBatch，最后一批的source_eof为True。异常: StopIteration；SourceReadError、MDFError、额度错误。出错后自动关闭。"""
        self.owner._ensure_open()
        try:
            return next(self._batches)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """关闭文件，退还额度；可以重复调用。参数: 无。返回: None。异常: 关闭错误。"""
        self._batches.close()
        self._close_file()
        if self._pool is not None:
            self._pool.shutdown()
            self._pool = None
        _release_owned_ram(self, self._part_cost, '_part_cost')
        self.closed = True
        self.owner.reads.discard(self)

    def _close_file(self) -> None:
        """参数: 无。返回: None。异常: 关闭错误。"""
        if self._file is not None:
            self._file.close()
            self._file = None

    def _open(self, path: Path) -> MDF4File:
        """打开一个文件。参数: path (Path): 路径。返回: 打开的文件。异常: MDFError、OSError。"""
        if self._pool is None and self.owner.threads > 1:
            self._pool = ThreadPoolExecutor(self.owner.threads)
        return open_mdf(path, self._budget, pool=self._pool)

    def _ordered(self) -> list:
        """各文件与它的开始时刻的分析坐标，按先后。参数: 无。返回: [(路径, 坐标)]。异常: MDFError为几个文件里有的没有日期；见file_clock。"""
        spec, found = self.owner.spec, []
        for item in spec.inputs:
            with open_mdf(item.path, self._budget) as file:
                clock = file_clock(file, item)
            if clock.anchor_ns is None and len(spec.inputs) > 1:
                raise MDFError(item.path, 'the file has no start date, so it cannot be put in order with the other files; write start for it in its paths item, or read it on its own')
            found.append((item.path, clock.analysis_ns))
        return sorted(found, key=lambda item: item[1])

    def _iterate(self) -> Iterator:
        """依次读各个文件。参数: 无。返回: SignalBatch的迭代器。异常: 见__next__。"""
        last, rows, before = None, 0, None  # rows为已经编过的最大样本序号：换了文件，信号的分组可能不同，接着编就不会重复。
        for path, base in self._ordered():
            self._file = self._open(path)
            lanes = self._lanes(rows)
            for released, mark in self._released(lanes, base):
                first = min(int(item[1][0]) for item in released)
                if last is not None and first < last:
                    raise MDFError(path, f'this file starts before {before} ends, so the two cannot be read one after the other')
                self.observed_start = first if self.observed_start is None else self.observed_start
                last = max(int(item[1][-1]) for item in released)
                if self._definitions:
                    yield from self._cut(released, mark)
            rows = max([rows, *(lane.row for lane in lanes)])
            self.notes += [note for note in self._file.notes if note not in self.notes]
            self._close_file()
            before = path.name
        batch = SignalBatch(self.owner.spec.name, self.owner.session_id, {}, last, True, last)
        self._validator.accept(batch)
        yield batch

    def _lanes(self, rows: int) -> list:
        """在当前文件里找到各个信号，按通道组归到一起；没有信号时取全部有时间通道的组。参数: rows (int): 前面的文件用到的样本序号。返回: _Lane列表。异常: MDFError。"""
        if not self._definitions:
            return [_Lane(self._file, item, group, [], rows) for item in self._file.data_groups for group in item.groups
                    if not group.flags & VLSD_GROUP and any(channel.sync == 1 and channel.kind in (MASTER, VIRTUAL_MASTER) for channel in self._file.channels(group))]
        by_group, index = {}, ChannelIndex(self._file)
        for definition in self._definitions:
            found = index.find(MDFField.from_key(definition.field))
            first = self._rules.setdefault(definition.name, found.rule)
            if (found.rule.unit, found.rule.texts, found.rule.other, found.rule.is_text) != (first.unit, first.texts, first.other, first.is_text):
                raise MDFError(self._file.path, f'channel {found.channel.name} has another unit or another value table here than in the first file; read these files as separate sources')
            by_group.setdefault(found.group.number, []).append(_Column(definition, found, self.owner.backend))
        return [_Lane(self._file, columns[0].found.item, columns[0].found.group, columns, rows) for columns in by_group.values()]

    def _released(self, lanes: list, base: int) -> Iterator:
        """读当前文件，时间到齐的部分就交出。

        参数: lanes (list): 各组；base (int): 文件开始时刻的分析坐标。返回: 迭代器，每项([(组, 时间, {信号: 取值}, 起始序号)], 已经到齐的时刻)。异常: MDFError、额度。
        做法: 每次读最落后的那个数据组；所有没读完的组都读到了的时刻之前，不会再有新样本。
        """
        feeds = {}
        for lane in lanes:
            feeds.setdefault(lane.item.address, (lane.item, []))[1].append(lane)
        active = []
        for item, members in feeds.values():
            active.append((read_groups(self._file, item, {lane.group: () for lane in members}), {lane.group.number: lane for lane in members}))
        while active:
            place = min(range(len(active)), key=lambda index: min(-1 << 63 if lane.last is None else lane.last for lane in active[index][1].values()))
            source, members = active[place]
            parts = next(source, None)
            if parts is None:
                active.pop(place)
                for lane in members.values():
                    lane.done = True
            for group, block, _ in parts or ():
                lane = members[group.number]
                cost = lane.add(block, base, any(column.definition.name not in self.owner.clock_only for column in lane.columns))
                _reserve_owned_ram(self, cost, '_part_cost')
            waiting = [lane.last for lane in lanes if not lane.done]
            if None in waiting:
                continue
            edge = min(waiting) if waiting else None
            released = [(lane, *part) for lane in lanes if (part := lane.release(edge)) is not None]
            if released:
                yield released, max(int(item[1][-1]) for item in released) if edge is None else edge - 1
                kept = sum(part.nbytes for lane in lanes for stamps, taken in lane.parts for part in (stamps, stamps, *(one for item in taken.values() for one in (*item[:3], *(item[3] or ())))))
                _release_owned_ram(self, max(self._part_cost - kept, 0), '_part_cost')

    def _cut(self, released: list, mark: int) -> Iterator:
        """把一段到齐的样本切成批次。参数: released (list)、mark (int): 见_released。返回: SignalBatch的迭代器。异常: 批次校验错误。
        各批的样本总数不超过请求的上限；切口按时间先后定，同一时刻的样本可以分在两批，那时进度不越过这个时刻。"""
        limit, units = self.request.batch_rows, []
        for lane, stamps, taken, first in released:
            names = [column.definition.name for column in lane.columns]
            units += [(stamps, names, taken, first)] if len(names) <= limit else [(stamps, [name], taken, first) for name in names]
        total = sum(len(stamps) * len(names) for stamps, names, _, _ in units)
        if total <= limit:
            yield self._batch([(unit, slice(None)) for unit in units], mark)
            return
        if len(units) == 1:
            size, step = len(units[0][0]), limit // len(units[0][1])
            cuts = [[min(at, size)] for at in range(step, size + step, step)]
            following = [int(units[0][0][cut[0]]) if cut[0] < size else None for cut in cuts]
        else:
            stamps = np.concatenate([unit[0] for unit in units])
            order = np.argsort(stamps, kind='stable')
            owners = np.repeat(np.arange(len(units)), [len(unit[0]) for unit in units])[order]
            weight = np.cumsum(np.array([len(unit[1]) for unit in units])[owners])
            ends, at = [], 0
            while at < len(order):
                at = int(np.searchsorted(weight, (weight[at - 1] if at else 0) + limit, 'right'))
                ends.append(at)
            counts = np.stack([np.concatenate(([0], np.cumsum(owners == index)))[ends] for index in range(len(units))], 1)
            cuts, following = counts.tolist(), [int(stamps[order[end]]) if end < len(order) else None for end in ends]
        begin = [0] * len(units)
        for cut, after in zip(cuts, following):
            yield self._batch([(unit, slice(low, high)) for unit, low, high in zip(units, begin, cut) if high > low], mark if after is None else min(after - 1, mark))
            begin = cut

    def _batch(self, pieces: list, mark: int) -> SignalBatch:
        """做成一批并校验。参数: pieces (list): [((时间, 信号名, 取值, 起始序号), 哪一段)]；mark (int): 进度。返回: SignalBatch。异常: SourceReadError为批次不符合约定。"""
        owner, series = self.owner, {}
        definitions = {item.name: item for item in self._definitions}
        for (stamps, names, taken, first), where in pieces:
            times = stamps[where]
            low = where.start or 0
            sequences = np.arange(first + low, first + low + len(times), dtype=np.int64)
            for name in names:
                definition, ref = definitions[name], self._refs[name]
                if name in owner.clock_only:
                    # 只提供更新时间，没有取值。
                    valid, quality, values, code = np.zeros(len(times), bool), np.full(len(times), _MISSING, np.uint16), np.zeros(len(times), DTYPES[definition.dtype]), None
                else:
                    valid, quality, values, code = _cut(taken[name], where)
                labels = tuple(dict.fromkeys(label for _, label in definition.choices)) if definition.dtype is SignalDType.ENUM else ()
                if code is not None:
                    code = NumericArray(definition.code_dtype, code[0], code[1], code[2])
                series[name] = SignalSeries(name, definition.dtype, definition.unit, times, values, valid, quality, sequences, (ref,) * len(times), labels, None, code)
        batch = SignalBatch(owner.spec.name, owner.session_id, series, mark, False, None)
        try:
            self._validator.accept(batch)
        except ValueError as error:
            raise SourceReadError(f'{owner.spec.name}: {error}') from error
        return batch
