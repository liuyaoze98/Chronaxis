"""报文文件转换的截取时间段（FRAME-CONVERT-01/D3）：读用户写的时间段，换算成分析时间范围。

写法: 一段写成“[段名=]起点~终点”（命令行--range、Python函数的文字），或转换配置里的{name, start, end}。包含起点、不含终点；
    一端不限时空着（或省略）。时间怎么写，跟文件里记录时间的方式一致：
    - 文件有日期（ASC日期行、BLF文件头、ISO 8601时间列的原始报文CSV）：写日期时间，例如2026-07-03 04:02:30.5；
    - 文件只有时刻（日内时刻时间列的原始报文CSV）：只写时刻，例如04:02:30.5；
    - 文件是数字时间戳（数值时间列的原始报文CSV）：只写时间戳，与文件里的数一样；
    - ASC与BLF另可写报文自带的秒数：ASC每行开头的秒数、BLF距本文件文件头开始时刻的秒数（不是自1970年起的秒数）。
      多个文件时写“文件名@秒数”；终点不写文件名时沿用起点的文件；只有一个输入文件时可以只写秒数。
    时刻没写am/pm按24小时制，写了按12小时制（12:00:00 am是零点，12:00:00 pm是中午）。
换算: 每个文件先只读第一条报文，得到“文件里记录的时间”与分析时间之差（直接导出写出时用同样的换算）。
    这里的分析时间是精确的：BLF取文件头开始时刻加对象里的整数时间戳，不经过读取库的浮点秒（BUG-RANGE-001），调用方也用同样的精确时间判断
    一帧在不在段里（results.direct_frame_export的exact_ranges）。BLF在分析里用的时间另带不到1微秒的浮点尾数，规则里的时间条件
    （execution.time_cuts）仍按那个时间换算，所以_clock与_exact_clock分开。
    日期时间与时刻按记录时间比较：取记录开始不晚于这个时刻的最后一个文件的换算；“文件名@秒数”用所写文件的换算。
输出: Segment列表，每段为分析时间的[lower_ns, upper_ns)，一端不限时为None；另带两端在文件记录的时间里是多少。
约束: 只读每个文件的第一条报文；不改输入；不按电脑所在时区或日期猜值。
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
import re

from .planning.checks import PlanValidationError

DAY_NS = 86400 * 10**9  # 一天的纳秒数。
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_FORBIDDEN = frozenset('\\/:*?"<>|=~{}')  # 段名不能含的字符：段名会进文件名，且不能与写法里的=、~混淆。
_CLOCK = re.compile(r'^(\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?\s*([aApP][mM])?$')  # 时刻，秒与小数可省。
_DATE = re.compile(r'^(\d{4})-(\d{1,2})-(\d{1,2})[ T]+(.+?)\s*(Z|[+-]\d{2}:\d{2})?$')  # 日期时间，可带时区（只用于ISO时间列）。
_NUMBER = re.compile(r'^[+-]?(\d+(\.\d*)?|\.\d+)$')  # 数字（秒数或时间戳）。
_UNITS = {'s': 10**9, 'ms': 10**6, 'us': 10**3, 'ns': 1}  # 数值时间列各单位的纳秒数。


@dataclass(frozen=True)
class RangeRequest:
    """用户写的一段（尚未换算）。name为段名（没写为None）；start、end为起点、终点文字（不限为None）；
    text为原样写法（写进转换记录）；where为报错位置。"""

    name: str | None  # 段名；没写时为None（只截一段时可以不写）。
    start: str | None  # 起点文字（包含）；不限时为None。
    end: str | None  # 终点文字（不含）；不限时为None。
    text: str  # 用户原样写法，写进转换记录。
    where: str  # 报错位置，例如“--range（第1个）”或“$.ranges[0]”。


@dataclass(frozen=True)
class FileClock:
    """一个输入文件的时间换算（只读第一条报文得到）。

    path为文件路径；kind为'asc'、'blf'或'csv'；form为这个文件该怎么写时间（'datetime'、'time'、'timestamp'）；
    shift_ns为分析时间减记录时间（同一文件内固定）；first_ns为第一条报文的记录时间（文件没有报文时为None）；
    stamp_origin_ns为“报文自带秒数”为0时的记录时间（ASC与BLF；有日期时为日期参照，没有日期时为逐文件偏移）；
    unit_ns为数值时间列一单位的纳秒数（其他为None）；zone为ISO时间列没有时区时补的时区分钟数（其他为None）。
    """

    path: 'Path'  # 文件路径。
    kind: str  # 文件种类：'asc'、'blf'或'csv'。
    form: str  # 这个文件该怎样写时间：'datetime'日期时间、'time'只写时刻、'timestamp'数字时间戳、'stamp'只能写报文自带秒数。
    shift_ns: int | None  # 分析时间减记录时间（纳秒，同一文件内固定）；文件没有报文时为None。
    first_ns: int | None  # 第一条报文的记录时间（纳秒）；文件没有报文时为None。
    stamp_origin_ns: int | None  # 报文自带秒数为0时的记录时间（纳秒）：有日期时为日期参照，没有日期时为逐文件偏移；CSV为None。
    unit_ns: int | None = None  # 数值时间列一单位的纳秒数；其他写法为None。
    zone: int | None = None  # ISO时间列没有时区时补的时区分钟数（来源声明）；其他为None。


@dataclass(frozen=True)
class Segment:
    """换算后的一段。name为段名；lower_ns、upper_ns为分析时间范围（不限为None）；text、start、end为用户原样写法
    （不截取时都为None）；form为起点或终点所用写法；clocks为各文件的时间换算（报错时列出文件记录的起止，不参与比较）。"""

    name: str | None  # 段名；没写或不截取时为None。
    lower_ns: int | None  # 分析时间范围起点（纳秒，包含）；不限时为None。
    upper_ns: int | None  # 分析时间范围终点（纳秒，不含）；不限时为None。
    text: str | None = None  # 用户原样写法；不截取时为None。
    start: str | None = None  # 起点原样文字；不限或不截取时为None。
    end: str | None = None  # 终点原样文字；不限或不截取时为None。
    form: str | None = None  # 起点或终点所用写法（datetime、time、timestamp、stamp），报错时按它写记录起止。
    clocks: tuple = field(default=(), compare=False, repr=False)  # 各文件的FileClock，报错时列出文件记录的起止，不参与比较。
    start_ns: 'int | None' = field(default=None, compare=False)  # 起点在文件记录的时间里是多少（纳秒，按用户写的文字精确换算）；不限时为None。
    stop_ns: 'int | None' = field(default=None, compare=False)  # 终点在文件记录的时间里是多少，写法同start_ns；不限时为None。
    dated: 'bool | None' = field(default=None, compare=False)  # start_ns、stop_ns是带日期的当地时间（True）还是没有日期的经过时间（False）；两端不同，或来源是原始报文CSV时为None。

    def to_record(self) -> dict:
        """写进转换记录的内容。参数: 无。返回: dict（段名、原样写法、分析时间范围）。异常: 无。"""
        return {'name': self.name, 'text': self.text, 'start': self.start, 'end': self.end,
                'range_ns': [self.lower_ns, self.upper_ns]}


def check_segment_name(name: object, where: str) -> str:
    """核对段名：会进文件名，也不能与写法里的=、~混淆。

    参数: name (object): 段名；where (str): 报错位置。返回: 段名（去掉首尾空白）。
    异常: PlanValidationError为不是非空文字，含\\ / : * ? " < > | = ~ { }或控制字符，是“.”“..”，或以句点结尾。
    """
    if type(name) is not str or not name.strip():
        raise PlanValidationError(where, 'a range name must be non-empty text')
    name = name.strip()
    if any(char in _FORBIDDEN or ord(char) < 32 for char in name) or name in ('.', '..') or name.endswith('.'):
        raise PlanValidationError(where, f'range name "{name}" cannot contain \\ / : * ? " < > | = ~ {{ }} or control characters, and cannot end with a period')
    return name


def parse_range(value: 'str | dict', where: str) -> RangeRequest:
    """读一段的写法。

    参数:
        value (str | dict): 文字“[段名=]起点~终点”，或含name、start、end（都可省，但起点终点至少一个）的字典；
            字典里的start、end可以是文字或数字（数字按原样转成文字；时间戳位数多时请写成文字以免精度损失）。
        where (str): 报错位置，例如“--range（第1个）”或“$.ranges[0]”。
    返回: RangeRequest。
    异常: PlanValidationError为不是文字或字典、没有“~”或有多个“~”、起点终点都空、段名不合规则、字典有其他键。
    """
    if isinstance(value, dict):
        unknown = [key for key in value if key not in ('name', 'start', 'end')]
        if unknown:
            raise PlanValidationError(f'{where}.{unknown[0]}', 'a range only has name, start and end')
        name = None if value.get('name') is None else check_segment_name(value['name'], where + '.name')
        bounds = []
        for key in ('start', 'end'):
            item = value.get(key)
            if item is not None and (type(item) not in (str, int, float) or type(item) is bool):
                raise PlanValidationError(f'{where}.{key}', 'must be time text or a number')
            bounds.append(None if item is None or str(item).strip() == '' else str(item).strip())
        text = (name + '=' if name else '') + (bounds[0] or '') + '~' + (bounds[1] or '')
    elif type(value) is str:
        text = value.strip()
        name = None
        head, sign, rest = text.partition('=')
        # 段名在第一个“=”前，且不含“~”与“@”（否则“=”属于时间或文件名，没有段名）。
        if sign and '~' not in head and '@' not in head:
            name, text_rest = check_segment_name(head, where), rest
        else:
            text_rest = text
        if text_rest.count('~') != 1:
            raise PlanValidationError(where, 'write a range as "START~END" (one ~ in the middle), for example "2026-07-03 04:02:30~2026-07-03 04:03:00"; leave one end empty for no limit, for example "04:02:30~"')
        start, end = (part.strip() or None for part in text_rest.split('~'))
        bounds = [start, end]
    else:
        raise PlanValidationError(where, 'a range must be the text "START~END" or an object with name, start and end')
    if bounds[0] is None and bounds[1] is None:
        raise PlanValidationError(where, 'write at least the start or the end')
    return RangeRequest(name, bounds[0], bounds[1], text, where)


def resolve_ranges(requests: tuple, files: tuple, source: 'SourcePlan', where: str) -> list:
    """把各段换算成分析时间范围。

    参数:
        requests (tuple): RangeRequest序列；为空时返回一个不限范围的段（转换全部报文）。
        files (tuple): 直接导出要读的各文件声明（ASCSpec、BLFSpec、MDFSpec或CANCSVSpec，已按运行开始规则补好偏移）。
        source (SourcePlan): 计划里的来源（用来取时区声明）。
        where (str): 段的报错位置总称（'--range'或'$.ranges'）。
    返回: Segment列表，次序与requests相同。
    异常: PlanValidationError为段名重复、时间写法看不懂、写法与文件记录时间的方式不符、文件名@里的文件不在输入里、
        起点不早于终点、ISO时间列没有时区又没写时区；读第一条报文出错时原样传出（OSError、ValueError）。
    """
    if not requests:
        return [Segment(None, None, None)]
    seen = {}
    for item in requests:
        if item.name is not None:
            key = item.name.casefold()
            if key in seen:
                raise PlanValidationError(item.where, f'range name "{item.name}" is already used by {seen[key]}')
            seen[key] = item.where
    clocks = tuple(_exact_clock(spec, source) for spec in files)
    result = []
    for item in requests:
        lower, form, anchor, start = (None,) * 4 if item.start is None else _bound(item.start, clocks, None, item.where + ' (start)')
        upper, end_form, end_anchor, stop = (None,) * 4 if item.end is None else _bound(item.end, clocks, anchor, item.where + ' (end)')
        if lower is not None and upper is not None and lower >= upper:
            raise PlanValidationError(item.where, f'start {item.start} is not earlier than end {item.end}')
        # 两端各看是不是带日期的时间：写日期时间的是，写“文件名@秒数”的看那个文件有没有日期。
        dated = {end == 'datetime' or chosen.form == 'datetime' for end, chosen in ((form, anchor), (end_form, end_anchor)) if end in ('datetime', 'stamp')}
        whole = len(dated) == 1 and all(clock.kind != 'csv' for clock in clocks)
        result.append(Segment(item.name, lower, upper, item.text, item.start, item.end, form or end_form, clocks, start, stop, dated.pop() if whole else None))
    return result


def _exact_clock(spec: 'ASCSpec | BLFSpec | MDFSpec | CANCSVSpec', source: 'SourcePlan') -> FileClock:
    """一个文件的时间换算，全部是精确的整数纳秒（报文文件工具用，BUG-RANGE-001）。

    参数: spec (ASCSpec | BLFSpec | MDFSpec | CANCSVSpec): 一个输入文件的读取声明；source (SourcePlan): 来源（取时区声明）。
    返回: FileClock；ASC与原始报文CSV的时间是十进制文字精确换算的，MF4的时间本来就是整数，都与_clock相同。
    异常: 见_clock。
    BLF: 读取库把对象时间换成浮点秒，分析时间因此带不到1微秒的尾数，恰在边界上的帧会被判到另一边。这里取直接读取器给出的整数时间常数
        （BLFFileScanner的key_base、out_base）与第一帧的整数对象时间；直接读取器打不开的文件退回_clock（这种文件写出时本来就会报错）。
    """
    from .results.budget import ResourceBudget
    from .results.direct_blf import BLFFileScanner
    from .results.direct_frames import DirectExportUnsupported
    from .sources.blf import BLFSpec
    from .sources.file_follow import _blf_first_stamp
    if type(spec) is not BLFSpec:
        return _clock(spec, source)
    try:
        scanner = BLFFileScanner(spec, ResourceBudget())
        first = _blf_first_stamp(scanner)
    except DirectExportUnsupported:
        return _clock(spec, source)
    if first is None:
        return FileClock(spec.path, 'blf', 'datetime', None, None, None)
    return FileClock(spec.path, 'blf', 'datetime' if scanner.anchor_ns is not None else 'stamp', scanner.key_base - scanner.out_base,
                     first + scanner.out_base, scanner.out_base)


def _clock(spec: 'ASCSpec | BLFSpec | MDFSpec | CANCSVSpec', source: 'SourcePlan') -> FileClock:
    """只读一个文件的第一条报文，得到它的时间换算。

    参数: spec (ASCSpec | BLFSpec | MDFSpec | CANCSVSpec): 一个输入文件的读取声明；source (SourcePlan): 来源（取时区声明）。返回: FileClock。
    异常: 读取或格式错误原样传出（与转换正式读取时相同的报错）。
    """
    from .results.budget import ResourceBudget
    from .sources.asc import ASCRead
    from .sources.blf import BLFRead
    from .sources.frame_kinds import frame_kind, unhandled_kind
    from .sources.raw_csv import CANCSVRead
    budget, kind = ResourceBudget(), frame_kind(spec)
    if kind == 'mdf' and source.source_type == 'signal_mdf':
        # 测量信号没有“第一条报文”：文件头的开始时刻就是零点。
        from .sources.mdf import file_clock
        from .sources.mdf3_blocks import open_mdf
        with open_mdf(spec.path, budget) as file:
            clock = file_clock(file, spec)
        return FileClock(spec.path, kind, 'datetime' if clock.anchor_ns is not None else 'stamp', clock.analysis_ns - clock.record_ns, clock.record_ns, clock.record_ns)
    if kind == 'asc':
        reader = ASCRead(spec, budget, retain_original=False, retain_source_time=True)
    elif kind == 'blf':
        reader = BLFRead(spec, budget, retain_source_time=True)
    elif kind == 'mdf':
        from .sources.mdf import MDFRead
        reader = MDFRead(spec, budget, retain_source_time=True)
    elif kind == 'csv':
        # 原始报文CSV缺帧型列时本来要查DBC补；这里只取时间，没有DBC，缺列时照常报“请补充列映射”。
        from .legacy.binding import FrameBindingResolver
        reader = CANCSVRead(spec, budget, retain_original=False, retain_source_time=True,
                            flag_resolver=FrameBindingResolver(None, ()).missing_flags)
    else:
        raise unhandled_kind(kind, 'reading the clock of a file')
    try:
        record = next(iter(reader), None)
    finally:
        reader.close()
    if kind == 'csv':
        time = spec.time
        form = {'numeric': 'timestamp', 'iso8601': 'datetime'}.get(time.format, 'time')
        unit = _UNITS[time.unit] if form == 'timestamp' else None
        zone = time.timezone_offset_minutes
        if record is None:
            return FileClock(spec.path, kind, form, None, None, None, unit, zone)
        return FileClock(spec.path, kind, form, record.time_ns - record.source_time_ns, record.source_time_ns, None, unit, zone)
    if record is None:
        return FileClock(spec.path, kind, 'datetime', None, None, None)
    anchor = record.clock_anchor_ns
    origin = anchor if anchor is not None else spec.file_offset_ns
    return FileClock(spec.path, kind, 'datetime' if anchor is not None else 'stamp',
                     record.time_ns - record.source_time_ns, record.source_time_ns, origin)


def _bound(text: str, clocks: tuple, anchor: 'FileClock | None', where: str) -> tuple:
    """换算一个端点。

    参数: text (str): 用户写的时间；clocks (tuple): 各文件的FileClock；anchor (FileClock | None): 起点用“文件名@秒数”时的文件，
        终点只写秒数时沿用；where (str): 报错位置。
    返回: (分析时间纳秒, 写法, 用到“文件名@秒数”时的FileClock否则None, 文件记录的时间纳秒)。
    异常: PlanValidationError为看不懂、与文件记录方式不符、文件不在输入里、文件没有报文或没有日期。
    """
    kinds = {item.kind for item in clocks}
    if kinds == {'csv'}:
        return _csv_bound(text, clocks, where)
    stamp_file, sign, seconds = text.rpartition('@')
    if sign or _NUMBER.match(text):
        # 报文自带的秒数：文件名@秒数，或只有一个文件（或终点沿用起点的文件）时只写秒数。
        if sign:
            chosen = _named(stamp_file.strip(), clocks, where)
        elif anchor is not None:
            chosen = anchor
        elif len(clocks) == 1:
            chosen = clocks[0]
        else:
            raise PlanValidationError(where, f'"{text}" is seconds stored in the frames; with several input files write "FILE@SECONDS", '
                                      f'for example {clocks[0].path.name}@{text}')
        value = _decimal(seconds if sign else text, where)
        if chosen.shift_ns is None:
            raise PlanValidationError(where, f'{chosen.path.name} has no frames, so it cannot be used to cut')
        return chosen.stamp_origin_ns + value + chosen.shift_ns, 'stamp', chosen, chosen.stamp_origin_ns + value
    moment = _date_time(text, where)
    if moment is None:
        if _CLOCK.match(text):
            raise PlanValidationError(where, f'"{text}" has only a time of day; ASC, BLF and MF4 files record dates and times, so write the date too, '
                                      'for example 2026-07-03 04:02:30, or write "FILE@SECONDS"')
        raise PlanValidationError(where, f'cannot read the time "{text}"; for ASC, BLF and MF4 write a date and time (2026-07-03 04:02:30.5) or "FILE@SECONDS"')
    record, zone = moment
    if zone is not None:
        raise PlanValidationError(where, 'ASC, BLF and MF4 are compared by the date and time recorded in the file; do not write a time zone')
    dated = [item for item in clocks if item.form == 'datetime' and item.shift_ns is not None]
    if not dated:
        raise PlanValidationError(where, 'the input file has no date (no ASC date line), so a date and time cannot be used; write "FILE@SECONDS"')
    if any(item.form != 'datetime' for item in clocks if item.shift_ns is not None):
        raise PlanValidationError(where, 'some input files have no date, so a date and time cannot be used; write "FILE@SECONDS"')
    chosen = dated[0]
    for item in dated:
        if item.first_ns <= record:
            chosen = item
    return record + chosen.shift_ns, 'datetime', None, record


def _csv_bound(text: str, clocks: tuple, where: str) -> tuple:
    """换算原始报文CSV的一个端点（数值时间戳、时刻或ISO日期时间，与时间列一致）。

    参数: text (str): 用户写的时间；clocks (tuple): 各文件的FileClock（同一来源，写法相同）；where (str): 报错位置。
    返回: (分析时间纳秒, 写法, None, 文件记录的时间纳秒)。
    异常: PlanValidationError为写法与时间列不符、看不懂、ISO时间列没有时区又没写时区、文件都没有报文。
    """
    form = clocks[0].form
    known = [item for item in clocks if item.shift_ns is not None]
    if not known:
        raise PlanValidationError(where, 'the input files have no frames, so nothing can be cut')
    shift = known[0].shift_ns
    if form == 'timestamp':
        if not _NUMBER.match(text):
            raise PlanValidationError(where, f'the time column holds numeric timestamps; write only a timestamp (a number like those in the file), not "{text}"')
        value = int((Decimal(text) * clocks[0].unit_ns).to_integral_value())
        return value + shift, 'timestamp', None, value
    if form == 'time':
        if _DATE.match(text):
            raise PlanValidationError(where, 'the time column has times without a date; write only a time, for example 04:02:30.5')
        value = _time_of_day(text, where)
        if value is None:
            raise PlanValidationError(where, f'cannot read the time "{text}"; write 04:02:30.5 (24-hour) or 4:02:30.5 am (12-hour)')
        return value + shift, 'time', None, value
    moment = _date_time(text, where)
    if moment is None:
        raise PlanValidationError(where, f'the time column holds dates and times; write the date too, for example 2026-07-03 04:02:30.5, not "{text}"')
    record, zone = moment
    if zone is None:
        zone = clocks[0].zone
    if zone is None:
        raise PlanValidationError(where, 'the dates and times in the time column are UTC; add a time zone after the time, for example 2026-07-03 04:02:30+08:00')
    record -= zone * 60 * 10**9
    return record + shift, 'datetime', None, record


def _named(name: str, clocks: tuple, where: str):
    """按“文件名@秒数”里的文件名找输入文件（先比完整路径，再比文件名，不分大小写）。

    参数: name (str): 用户写的文件名或路径；clocks (tuple): 各文件的FileClock；where (str): 报错位置。
    返回: FileClock。异常: PlanValidationError为不在输入里，或同名文件不止一个。
    同一个文件出现几次（比对时两边是同一个文件）、时间换算又相同时不算重名：写哪一次都是同一个时刻。
    """
    from pathlib import Path
    wanted = Path(name)
    exact = [item for item in clocks if str(item.path).casefold() == str(wanted.absolute()).casefold()]
    matches = exact or [item for item in clocks if item.path.name.casefold() == wanted.name.casefold()]
    if not matches:
        raise PlanValidationError(where, f'"{name}" is not one of the input files; the input files are: '
                                  + ', '.join(item.path.name for item in clocks[:10]) + (' and more' if len(clocks) > 10 else ''))
    if any(item != matches[0] for item in matches[1:]):
        raise PlanValidationError(where, f'the input has more than one {wanted.name}; write the full path')
    return matches[0]


def _decimal(text: str, where: str) -> int:
    """秒数文字换成纳秒（精确到纳秒，更细的位数报错）。参数: text (str): 秒数文字，例如8.5；where (str): 报错位置。返回: int纳秒。
    异常: PlanValidationError为不是数字或小数超过9位。"""
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or not _NUMBER.match(text.strip()):
        raise PlanValidationError(where, f'seconds "{text}" must be a number, for example 8.5')
    scaled = value.scaleb(9)
    if scaled != scaled.to_integral_value():
        raise PlanValidationError(where, f'seconds "{text}" has more than 9 decimal places (nanoseconds)')
    return int(scaled)


def _time_of_day(text: str, where: str):
    """时刻文字换成当日零点起的纳秒；没写am/pm按24小时制，写了按12小时制。

    参数: text (str): 例如04:02:30.5、4:02:30 pm；where (str): 报错位置。
    返回: int纳秒；不是时刻写法时为None。异常: PlanValidationError为时、分、秒越界（例如24小时制写25点、12小时制写13点）。
    """
    match = _CLOCK.match(text.strip())
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    second = int(match.group(3) or 0)
    fraction = int((match.group(4) or '').ljust(9, '0') or 0)
    marker = (match.group(5) or '').lower()
    if marker:
        # 12小时制：1—12点；12 am是零点，12 pm是中午。
        if not 1 <= hour <= 12:
            raise PlanValidationError(where, f'"{text}" has {marker}, so as 12-hour time the hour must be 1 to 12')
        hour = (0 if hour == 12 else hour) + (12 if marker == 'pm' else 0)
    elif hour > 23:
        raise PlanValidationError(where, f'"{text}" has no am/pm, so as 24-hour time the hour must be 0 to 23')
    if minute > 59 or second > 59:
        raise PlanValidationError(where, f'"{text}" has minutes or seconds above 59')
    return ((hour * 60 + minute) * 60 + second) * 10**9 + fraction


def _date_time(text: str, where: str):
    """日期时间文字换成不带时区的当地时间纳秒（自1970-01-01零点）。

    参数: text (str): 例如2026-07-03 04:02:30.5、2026-07-03 4:02:30 pm、2026-07-03T04:02:30+08:00；where (str): 报错位置。
    返回: (纳秒, 时区分钟数或None)；不是日期时间写法时为None。异常: PlanValidationError为日期不存在或时刻越界。
    """
    match = _DATE.match(text.strip())
    if match is None:
        return None
    try:
        day = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError as error:
        raise PlanValidationError(where, f'the date "{text}" does not exist') from error
    clock = _time_of_day(match.group(4), where)
    if clock is None:
        raise PlanValidationError(where, f'cannot read the time in "{text}"; write it as 2026-07-03 04:02:30.5')
    zone_text = match.group(5)
    zone = None
    if zone_text is not None:
        zone = 0 if zone_text == 'Z' else (1 if zone_text[0] == '+' else -1) * (int(zone_text[1:3]) * 60 + int(zone_text[4:6]))
    return (day.toordinal() - _EPOCH_ORDINAL) * DAY_NS + clock, zone


def format_record(value_ns: int, form: str) -> str:
    """把记录时间写成与用户写法相同的文字，用于报错。参数: value_ns (int): 记录时间（纳秒）；form (str): 写法，'datetime'、'time'或其他（写秒数）。
    返回: 文字（日期时间、时刻或秒数）。异常: 无。"""
    days, rest = divmod(value_ns, DAY_NS)
    seconds, fraction = divmod(rest, 10**9)
    clock = f'{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}.{fraction:09d}'.rstrip('0').rstrip('.')
    if form == 'datetime':
        return date.fromordinal(days + _EPOCH_ORDINAL).isoformat() + ' ' + clock
    if form == 'time':
        return clock
    return format(Decimal(value_ns).scaleb(-9).normalize(), 'f')


def empty_segments_message(segments: list, observed: tuple) -> str:
    """组织“某些段一帧都没有”的报错，列出文件记录的起止时刻。

    参数: segments (list): 没有报文的Segment；observed (tuple): 直接导出给出的(全部帧最早分析时间, 最晚分析时间)，没有帧时为(None, None)。
    返回: 文字。异常: 无。
    做法: 起止按段用的写法给出——日期时间或时刻写成记录时间；“文件名@秒数”写成首个与最后一个文件的秒数。
    """
    names = ', '.join((item.name or '') + ' (' + (item.start or '') + '~' + (item.end or '') + ')' for item in segments)
    clocks = [item for item in segments[0].clocks if item.shift_ns is not None]
    if not clocks or observed[0] is None:
        return f'No frames in these ranges: {names}; the input files have no frames'
    form = segments[0].form
    first, last = clocks[0], clocks[-1]
    if form == 'stamp':
        start = f'{first.path.name}@{format_record(first.first_ns - first.stamp_origin_ns, "seconds")}'
        end = f'{last.path.name}@{format_record(observed[1] - last.shift_ns - last.stamp_origin_ns, "seconds")}'
    elif form in ('datetime', 'time'):
        start, end = format_record(first.first_ns, form), format_record(observed[1] - last.shift_ns, form)
    else:
        unit = first.unit_ns or 10**9
        start = format(Decimal(first.first_ns) / unit, 'f')
        end = format(Decimal(observed[1] - last.shift_ns) / unit, 'f')
    return (f'No frames in these ranges: {names}. The times recorded in the files run from {start} to {end} (compared with the times recorded in the files; '
            'a time without am/pm is 24-hour, with am/pm it is 12-hour)')


def crosses_midnight(segments: list, observed: tuple) -> bool:
    """只写时刻的段，文件记录是否跨过午夜（这时只写时刻无法确定是哪一天）。

    参数: segments (list): 全部Segment；observed (tuple): 全部帧最早、最晚分析时间。返回: bool。异常: 无。
    """
    timed = [item for item in segments if item.form == 'time']
    if not timed or observed[0] is None:
        return False
    clocks = [item for item in timed[0].clocks if item.shift_ns is not None]
    if not clocks:
        return False
    return (observed[0] - clocks[0].shift_ns) // DAY_NS != (observed[1] - clocks[-1].shift_ns) // DAY_NS
