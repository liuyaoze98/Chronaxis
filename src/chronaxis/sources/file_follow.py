"""分卷首尾接续（VOLUME-JOIN-01，BL-07）：file_merge: move_to_follow 的首末帧读取与平移量计算。

2026-12-15 | [school] liuyaoze。用户确认：后一个文件整体平移，让它的第一帧排在前一个文件最后一帧之后FOLLOW_GAP_NS（1微秒）；
平移量逐个文件累计；用户选了就照做，不加“整秒、1秒以内”等限制，超出建议条件时写英文警告（写进运行清单、转换记录与终端说明）。

输入: 同一来源的各文件读取声明（ASCSpec、BLFSpec，按配置里的先后；已按运行开始规则补好ASC相对时间的逐文件偏移）。
输出: MoveToFollow——平移后的各文件声明、每个文件的平移量（纳秒）与英文说明、警告。
流程:
    1. 每个文件只读开头与结尾，取第一帧、最后一帧的分析时间（运行里比较先后、检查时间回退用的时间；与写出时间只差一个
       同一来源相同的常数）。ASC用直接导出的扫描器（读开头到第一条记录、读文件末尾一段）；BLF读文件头与第一个数据块取第一帧，
       再按对象头跳过各个数据块、只解压最后一个数据块取最后一帧。整批读不认的ASC写法与BLF结构退回逐条读全文件。
       分析时间按文件里的整数值精确计算，不带读取库浮点秒的舍入。
    2. 第1个文件不动；第k个文件的平移量＝前一个文件平移后的最后一帧时间＋1微秒－第k个文件第一帧时间（可正可负）。
       用户确认的方案是间隔取0；实测BLF逐帧读取的时间带读取库浮点秒的舍入（十个真实文件最大116纳秒），间隔为0时后一个文件
       第一帧可能比前一个文件最后一帧早几纳秒，被顺序检查当成时间回退，所以留1微秒（远小于约0.2毫秒的帧间隔）。
    3. 平移换成读取声明：有日期的文件把记录开始时刻（start）设为原日期参照加平移量——写出时间随之平移；按absolute读取时分析时间
       也随start平移，按relative读取时另把平移量加到offset。没有日期的文件把平移量加到offset与逐文件偏移（两者一起决定分析时间
       与写出时间）。这与用户手写逐文件start、offset的效果相同。
约束: 只读输入文件的开头与结尾（退回时读全文件），不写任何文件；不改旧读取链。新写的说明与警告用英文（用户2026-12-15要求）。
"""

from dataclasses import dataclass, replace
from pathlib import Path
import zlib

from .asc import ASCSpec
from .blf import BLFSpec
from .frame_kinds import frame_kind, unhandled_kind

FOLLOW_GAP_NS = 1000  # 后一个文件第一帧排在前一个文件最后一帧之后的间隔：大于读取库浮点秒的舍入（不到0.25微秒）。
ONE_SECOND_NS = 10**9  # 平移量超过1秒时写警告：日期只写到整秒时，真实开头与它最多差不到1秒。
_BROKEN = object()  # 解析BLF对象流时“这个起点接不上”的标记。
_TAIL_CONTAINERS = 8  # BLF最后几个数据块里还找不到报文时，最多往前多解压这么多块，再不行就读全文件。


@dataclass(frozen=True)
class FileEdges:
    """一个文件的首末帧分析时间与日期参照。

    first_ns、last_ns为第一帧、最后一帧的分析时间（纳秒），文件没有报文时都为None；
    anchor_ns为日期参照（没有日期时为None）；anchor_has_fraction为日期参照是否写到秒以下；
    key_base为“分析时间减文件内时间”的固定差，事件报告用它把分析时间换回文件里看到的时间（EVENT-REPORT-01）。
    """

    path: Path  # 文件路径。
    first_ns: int | None  # 第一帧的分析时间（纳秒）；没有报文时为None。
    last_ns: int | None  # 最后一帧的分析时间（纳秒）；没有报文时为None。
    anchor_ns: int | None  # 日期参照（不带时区的当地时间纳秒）；没有日期时为None。
    anchor_has_fraction: bool  # 日期参照是否带小数秒；带小数时“舍到整秒”的前提不成立，平移时写警告。
    key_base: int | None = None  # 文件内时间加它得到分析时间（纳秒）；逐条读全文件的退回办法取不到时为None。
    zone_minutes: int | None = None  # 日期参照所用的时差（分钟）；只有MF4知道，其余为None。


@dataclass(frozen=True)
class MoveToFollow:
    """move_to_follow的结果。

    inputs为平移后的读取声明（与原输入一一对应）；shifts为每个文件的平移量（纳秒，第1个为0）；
    notes为写进运行清单与转换记录的英文说明（每个被平移的文件一条，例如“move_to_follow: can_2.blf moved by +0.152402 s”）；warnings为英文警告（超出建议条件时）。
    """

    inputs: tuple  # 平移后的ASCSpec、BLFSpec，与原输入一一对应。
    shifts: tuple[int, ...]  # 每个文件的平移量（纳秒），第1个文件为0；正数为往后挪，负数为往前挪。
    notes: tuple[str, ...]  # 每个被平移的文件一条英文说明。
    warnings: tuple[str, ...]  # 超出建议条件时的英文警告，以“Warning:”开头。


def seconds_text(value_ns: int) -> str:
    """把纳秒写成带符号、到微秒的秒数文字。参数: value_ns (int): 纳秒。返回: 例如'+0.152402 s'、'-0.789000 s'。异常: 无。"""
    sign = '-' if value_ns < 0 else '+'
    whole, fraction = divmod(abs(value_ns), 10**9)
    return f'{sign}{whole}.{fraction // 1000:06d} s'


def file_edges(spec: 'ASCSpec | BLFSpec', *, full_read: bool = True) -> 'FileEdges | None':
    """读一个文件的首末帧分析时间与日期参照，只读文件开头与结尾。

    参数: spec (ASCSpec | BLFSpec): 一个输入文件的读取声明；
        full_read (bool): 整批读不认的写法是否退回逐条读全文件；为False时这种情况返回None（只用于写警告时不值得读全文件）。
    返回: FileEdges；full_read为False且只读首尾做不到时为None。
    异常: 读取或格式错误原样传出（与正式读取时相同的报错）。
    """
    from ..results.budget import ResourceBudget
    from ..results.direct_frames import DirectExportUnsupported
    kind = frame_kind(spec)
    if kind == 'asc':
        from ..results.direct_asc import ASCFileScanner, ASCLayoutUnsupported
        try:
            scanner = ASCFileScanner(spec, ResourceBudget())
            if scanner.empty:
                return FileEdges(spec.path, None, None, scanner.anchor_ns, scanner.anchor_has_fraction, scanner.key_base)
            # 扫描器的first_key、tail_key就是分析时间（行时间加key_base）。
            return FileEdges(spec.path, scanner.first_key, scanner.tail_key(), scanner.anchor_ns, scanner.anchor_has_fraction,
                             scanner.key_base)
        except (ASCLayoutUnsupported, DirectExportUnsupported):
            return read_edges(spec) if full_read else None
    if kind == 'mdf':
        from .mdf import MDFRead
        reader = MDFRead(spec, ResourceBudget())
        try:
            found = reader.edges()
            clock = reader.clock
        finally:
            reader.close()
        if found is None:
            return read_edges(spec) if full_read else None
        return FileEdges(spec.path, *found, clock.anchor_ns, reader.anchor_has_fraction, clock.analysis_ns, clock.zone_minutes)
    if kind != 'blf':
        raise unhandled_kind(kind, 'reading the first and last frame')
    from ..results.direct_blf import BLFFileScanner
    try:
        scanner = BLFFileScanner(spec, ResourceBudget())
        first = _blf_first_stamp(scanner)
        if first is None:
            return FileEdges(spec.path, None, None, scanner.anchor_ns, scanner.anchor_has_fraction, scanner.key_base)
        last = blf_last_stamp(spec.path)
        if last is None:
            return read_edges(spec) if full_read else None
        # 对象时间加key_base得到分析时间（文件头开始时刻按毫秒精确值，不带浮点尾数）。
        return FileEdges(spec.path, first + scanner.key_base, last + scanner.key_base, scanner.anchor_ns,
                         scanner.anchor_has_fraction, scanner.key_base)
    except DirectExportUnsupported:
        return read_edges(spec) if full_read else None


def read_edges(spec: 'ASCSpec | BLFSpec') -> FileEdges:
    """逐条读全文件取首末帧分析时间（整批读不认时的退回办法，也供测试独立核对；BLF带读取库浮点秒的舍入）。

    参数: spec (ASCSpec | BLFSpec): 一个输入文件的读取声明。返回: FileEdges。异常: 读取或格式错误原样传出。
    """
    from ..results.budget import ResourceBudget
    from .asc import ASCRead
    from .blf import BLFRead
    budget = ResourceBudget()
    kind = frame_kind(spec)
    if kind == 'asc':
        reader = ASCRead(spec, budget, retain_original=False, retain_source_time=True)
    elif kind == 'blf':
        reader = BLFRead(spec, budget, retain_source_time=True)
    elif kind == 'mdf':
        from .mdf import MDFRead
        reader = MDFRead(spec, budget)
        try:
            # 整批看时间，不为每一帧建记录。
            stamps = [(int(part.stamp_ns[0]), int(part.stamp_ns[-1])) for part in reader.frame_parts()]
        finally:
            reader.close()
        clock = reader.clock
        first, last = (stamps[0][0] + clock.analysis_ns, stamps[-1][1] + clock.analysis_ns) if stamps else (None, None)
        return FileEdges(spec.path, first, last, clock.anchor_ns, reader.anchor_has_fraction, clock.analysis_ns, clock.zone_minutes)
    else:
        raise unhandled_kind(kind, 'reading a file for its first and last frame')
    first = last = None
    try:
        for record in reader:
            first = record.time_ns if first is None else first
            last = record.time_ns
        anchor, fraction = reader.anchor_ns, reader.anchor_has_fraction
    finally:
        reader.close()
    return FileEdges(spec.path, first, last, anchor, fraction)


def _blf_first_stamp(scanner: 'BLFFileScanner') -> 'int | None':
    """取BLF第一帧的对象时间（相对文件头开始时刻，纳秒）。

    参数: scanner (BLFFileScanner): 已打开文件头的扫描器。返回: int；文件里没有报文时为None。
    异常: 同扫描器。只读到第一个含报文的数据块为止，读完即关闭生成器。
    """
    generator = scanner.batches()
    try:
        for batch in generator:
            if len(batch):
                return int(batch.stamp_ns[0])
        return None
    finally:
        generator.close()


def blf_last_stamp(path: Path) -> 'int | None':
    """取BLF最后一帧的对象时间（相对文件头开始时刻，纳秒），只解压文件末尾的数据块。

    参数: path (Path): BLF文件。
    返回: int；解析不出时为None（调用方退回逐条读）。
    异常: OSError为读文件失败。
    做法: 按16字节对象头跳过各个数据块（不解压），记下最后几个数据块的位置；先只解压最后一块，在解压后的对象流里找一个能
        一路接到末尾的对象起点（数据块之间可能切断一个对象，开头的半个对象要跳过），取其中最后一个报文对象的时间；
        最后一块里没有报文时把前一块接在前面再找，最多_TAIL_CONTAINERS块。
    """
    from ..results.direct_blf import _CONTAINER, _FILE_HEADER, _OBJECT_BASE, _TYPE_CONTAINER
    with path.open('rb') as stream:
        head = stream.read(_FILE_HEADER.size)
        if len(head) < _FILE_HEADER.size or head[:4] != b'LOGG':
            return None
        position = _FILE_HEADER.unpack(head)[1]
        containers = []
        # 只读对象头，按对象长度（加对齐）跳到下一个对象。
        while True:
            stream.seek(position)
            base = stream.read(_OBJECT_BASE.size)
            if len(base) < _OBJECT_BASE.size:
                break
            if base[:4] != b'LOBJ':
                return None
            _, _, _, size, kind = _OBJECT_BASE.unpack(base)
            if size < _OBJECT_BASE.size:
                return None
            if kind == _TYPE_CONTAINER:
                containers.append((position, size))
                containers = containers[-_TAIL_CONTAINERS:]
            position += size + size % 4
        data = b''
        for start, size in reversed(containers):
            stream.seek(start + _OBJECT_BASE.size)
            body = stream.read(size - _OBJECT_BASE.size)
            if len(body) < _CONTAINER.size:
                return None
            method, _ = _CONTAINER.unpack_from(body)
            try:
                plain = zlib.decompress(body[_CONTAINER.size:]) if method == 2 else body[_CONTAINER.size:] if method == 0 else None
            except zlib.error:
                return None
            if plain is None:
                return None
            data = plain + data
            stamp = _last_frame_stamp(data)
            if stamp is not _BROKEN and stamp is not None:
                return stamp
    return None


def _last_frame_stamp(data: bytes) -> object:
    """在一段对象流里找最后一个报文对象的时间。

    参数: data (bytes): 解压后的对象流（开头可能是半个对象）。
    返回: int纳秒；这段里接得上但没有报文时为None；找不到能接到末尾的起点时为_BROKEN。异常: 无。
    """
    index = data.find(b'LOBJ')
    while index >= 0:
        stamp = _chain_last(data, index)
        if stamp is not _BROKEN:
            return stamp
        index = data.find(b'LOBJ', index + 1)
    return _BROKEN


def _chain_last(data: bytes, start: int) -> object:
    """从一个起点按对象长度一路往后接，接到末尾时给出其中最后一个报文对象的时间。

    参数: data (bytes): 对象流；start (int): 起点（一个“LOBJ”的位置）。
    返回: int纳秒、None（接到末尾但没有报文）或_BROKEN（接不上，或末尾是不完整的对象）。异常: 无。
    规则与直接导出的_walk相同：下一个对象头在上一个对象结束处起8个字节以内；时间单位标志为1时是10微秒，否则是纳秒。
    """
    from ..results.direct_blf import _FRAME_TYPES, _HEADER_BYTES, _OBJECT_BASE
    total, position, last = len(data), start, None
    while position < total:
        found = data.find(b'LOBJ', position, position + 8)
        if found < 0:
            # 剩下的只是对齐填充（不足8字节）就是接到了末尾，否则这个起点接不上。
            return last if total - position < 8 else _BROKEN
        if found + _OBJECT_BASE.size > total:
            return _BROKEN
        _, _, version, size, kind = _OBJECT_BASE.unpack_from(data, found)
        if size < _OBJECT_BASE.size or found + size > total:
            return _BROKEN
        # 报文对象的时间在对象开头起第24字节；第16字节是时间单位标志（1为10微秒，其余为纳秒）。
        if kind in _FRAME_TYPES and version in _HEADER_BYTES and size >= 32:
            unit = int.from_bytes(data[found + 16:found + 20], 'little')
            stamp = int.from_bytes(data[found + 24:found + 32], 'little')
            last = stamp * 10000 if unit == 1 else stamp
        position = found + size
    return last


def move_to_follow(inputs: tuple) -> MoveToFollow:
    """算出每个文件的平移量并改写读取声明。

    参数: inputs (tuple): 同一来源的ASCSpec、BLFSpec（按配置里的先后）。
    返回: MoveToFollow。
    异常: 读取或格式错误原样传出（在读报文之前报出）。
    警告（照样平移）: 被平移的文件没有日期；日期参照带小数秒；平移量为负（与前一个文件之间原有空档被合拢）；平移量超过1秒；
        文件里没有报文（不平移，后面的文件接在再前一个文件之后）。
    """
    edges = [file_edges(spec) for spec in inputs]
    moved, shifts, notes, warnings = [], [], [], []
    previous = None  # 前一个有报文的文件平移后的最后一帧记录时间；还没有时为None。
    for spec, edge in zip(inputs, edges):
        name = spec.path.name
        # 没有报文的文件不动，后面的文件接在再前一个有报文的文件之后。
        if edge.first_ns is None:
            moved.append(spec)
            shifts.append(0)
            warnings.append(f'Warning: {name} has no frames, so it was not moved.')
            continue
        # 第一个有报文的文件不动，只记下它的最后一帧。
        if previous is None:
            moved.append(spec)
            shifts.append(0)
            previous = edge.last_ns
            continue
        delta = previous + FOLLOW_GAP_NS - edge.first_ns
        previous = edge.last_ns + delta
        shifts.append(delta)
        moved.append(_moved(spec, edge, delta))
        notes.append(f'move_to_follow: {name} moved by {seconds_text(delta)}')
        # 下面几种情况照样平移（用户选了就照做），只写警告提醒核对。
        if edge.anchor_ns is None:
            warnings.append(f'Warning: {name} has no date, so its place in time comes only from its frame times. '
                            'Check that the files are in the right order.')
        elif edge.anchor_has_fraction:
            warnings.append(f'Warning: the start time of {name} has fractions of a second, so the file time is probably '
                            'exact. Moving it may be wrong; check the result.')
        if delta < 0:
            warnings.append(f'Warning: {name} was moved earlier by {seconds_text(-delta)[1:]}. '
                            'There was a gap after the previous file, and moving closed it.')
        elif delta > ONE_SECOND_NS:
            warnings.append(f'Warning: {name} was moved later by {seconds_text(delta)[1:]}, more than 1 s. '
                            'Check the file order and that the files are from the same recording.')
    return MoveToFollow(tuple(moved), tuple(shifts), tuple(notes), tuple(warnings))


def _moved(spec: 'ASCSpec | BLFSpec', edge: FileEdges, delta: int) -> 'ASCSpec | BLFSpec':
    """按平移量改写一个文件的读取声明。

    参数: spec (ASCSpec | BLFSpec): 原声明；edge (FileEdges): 它的首末帧与日期参照；delta (int): 平移量（纳秒）。
    返回: 新声明；平移量为0时原样返回。异常: 平移后超出int64纳秒时由声明的核对报出。
    规则: 有日期——start设为原日期参照加平移量（写出时间随之平移）；按absolute读取（ASC的epoch、BLF有时区）时分析时间也随start
        平移，按relative读取时分析时间不看start，另把平移量加到offset。没有日期——平移量加到offset与逐文件偏移。
    """
    if delta == 0:
        return spec
    if edge.anchor_ns is not None:
        kind = frame_kind(spec)
        if kind == 'asc':
            absolute = spec.time_reference == 'epoch'
        elif kind == 'blf':
            absolute = spec.timezone_offset_minutes is not None
        elif kind == 'mdf':
            absolute = spec.absolute
        else:
            raise unhandled_kind(kind, 'moving a file to follow the previous one')
        changes = dict(start_ns=edge.anchor_ns + delta)
        if absolute and kind == 'mdf':
            # 日期参照是当地时刻，换回绝对时间要用同一个时差；文件与配置都没有写时当地时刻就是UTC。
            changes['timezone_offset_minutes'] = edge.zone_minutes or 0
        if not absolute:
            changes['offset_ns'] = spec.offset_ns + delta
        return replace(spec, **changes)
    return replace(spec, offset_ns=spec.offset_ns + delta, file_offset_ns=spec.file_offset_ns + delta)
