"""只读概览输入文件：写分析配置前看清报文、时间范围、DBC信号单位与取值范围。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B2：评测中AI为看懂输入，常直接读原始日志/DBC或自写脚本逐行解析ASC；
本模块提供`python -m chronaxis inspect`的实现。
输入：ASC/BLF文件（可选DBC，按通道或对全部通道解码）或已解码信号CSV；输出：可直接json.dumps的概览字典。
流程：ASC/BLF用既有ASCRead/BLFRead按默认relative时间参照逐条读取（不改读取或解码实现），
按通道与报文ID累计帧数、首末时刻、最小/最大间隔与DLC；给了DBC时用同一cantools解码（decode_choices=False，
scaling=True，与fast一致）累计各信号最小/最大值。CSV只统计表头、行数及各列非空数与数值最小/最大，
不猜时间列含义；原始报文CSV不解析帧。
副作用：只读打开所给文件，每次调用扫描一遍；不写文件、不缓存。所有内存与报文ID/信号数成正比，与帧数无关。

CAN-TOOLS-01/B1（2026-12-15 | [school] liuyaoze，BL-06）补充：
- 输入可写目录与通配符，展开规则与配置的paths、转换命令相同（目录按自然序）。
- 每个ASC/BLF文件另给文件里记录的起止时间（有日期写日期时间，没有日期写每行开头或距文件头的秒数，
  正是转换命令--range要写的时间）、数据帧/CAN FD帧/扩展帧计数与各通道帧数。
- 给了两个及以上ASC/BLF文件时另给“分卷”：每卷记录起止、与上一卷交叠或相隔多少，以及chronaxis run与
  chronaxis can convert的文件衔接方式（调用运行开始时的同一段判断代码，只读文件开头）。
VOLUME-JOIN-01/C4（2026-12-15 | [school] liuyaoze，BL-07）：auto已删去。分卷一节改为给出没写file_merge时（默认merge_by_time）
运行与转换会怎样（或会报的错），以及选move_to_follow时每卷的平移量与警告；都调用运行开始时的同一段代码。新写的文字用英文。
"""

import csv
from datetime import date, datetime, timedelta
from pathlib import Path

from decimal import Decimal

from .results.readable_format import seconds
from .sources.file_follow import seconds_text

# 支持的输入扩展名；其他文件给出明确说明而不是猜格式。
CAN_SUFFIXES = ('.asc', '.blf')
_DAY_NS = 86400 * 10**9  # 一天的纳秒数。
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()  # 1970-01-01的序数，记录时间纳秒以它为零点。


def _clock_text(value_ns: int) -> tuple:
    """把一天内的纳秒写成时刻文字。

    参数: value_ns (int): 记录时间纳秒（以1970-01-01零点为零）。
    返回: (天序号int, 时刻文字str)；时刻至少到毫秒，有更细的小数时到实际位数，例如'04:02:22.152431'。异常: 无。
    """
    days, rest = divmod(value_ns, _DAY_NS)
    whole, fraction = divmod(rest, 10**9)
    digits = f'{fraction:09d}'.rstrip('0')
    # 至少写三位小数，便于各行对齐；更细的位数原样保留，不四舍五入（用户可能照抄到--range）。
    digits = digits if len(digits) >= 3 else (digits + '000')[:3]
    return days, f'{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d}.{digits}'


def recorded_text(value_ns: int | None, dated: bool) -> str | None:
    """把文件里记录的时间写成文字。

    参数: value_ns (int | None): 记录时间纳秒；None表示没有报文。
        dated (bool): 文件有日期（ASC日期行或BLF文件头）为True，此时写日期时间；否则写秒数。
    返回: 文字，例如'2026-07-03 04:02:22.152'或'0.450'；value_ns为None时为None。异常: 无。
    """
    if value_ns is None:
        return None
    days, clock = _clock_text(value_ns)
    if dated:
        return date.fromordinal(days + _EPOCH_ORDINAL).isoformat() + ' ' + clock
    # 没有日期：记录时间就是每行开头（ASC）或距文件头（BLF）的秒数，可能超过一天，按秒写。
    whole, fraction = divmod(value_ns, 10**9)
    digits = f'{fraction:09d}'.rstrip('0')
    return f'{whole}.' + (digits if len(digits) >= 3 else (digits + '000')[:3])


def _short(text: str) -> str:
    """文本显示用：小数超过6位（微秒以下）时截到6位，免得纳秒位数让各行长短不一。

    参数: text (str): recorded_text的结果。返回: 文字。异常: 无。JSON里仍是完整的记录时间。
    """
    head, dot, fraction = text.rpartition('.')
    return text if not dot or len(fraction) <= 6 else f'{head}.{fraction[:6]}'


def _span_text(start: str, end: str, dated: bool) -> str:
    """把记录起止写成一段文字（文本显示用，最细到微秒）；同一天时终点只写时刻。

    参数: start (str): 起点文字（recorded_text的结果）；end (str): 终点文字；dated (bool): 是否为日期时间写法。
    返回: 例如'2026-07-03 03:59:06.000 ~ 04:02:22.152401'，或'0.000 ~ 0.450 s'。异常: 无。
    """
    start, end = _short(start), _short(end)
    if not dated:
        return f'{start} ~ {end} s'
    # 日期时间写法为“日期 时刻”；日期相同时终点省去日期，跨天时两端都写全。
    if start.split(' ', 1)[0] == end.split(' ', 1)[0]:
        end = end.split(' ', 1)[1]
    return f'{start} ~ {end}'


def _local_text(value: int | None) -> str | None:
    """把不带时区的当地时间纳秒写成ISO文本。参数: value为整数纳秒或None。返回: 文本或None。异常: 无。"""
    if value is None:
        return None
    # 只做显示：整数纳秒拆成秒与微秒以内部分，不经过系统时区。
    whole, fraction = divmod(value, 10**9)
    text = (datetime(1970, 1, 1) + timedelta(seconds=whole)).isoformat()
    return text + ('.' + f'{fraction:09d}'.rstrip('0') if fraction else '')


def _milliseconds(value: int | None) -> float | None:
    """把整数纳秒间隔写成毫秒数值。参数: value为整数纳秒或None。返回: float或None。异常: 无。"""
    return None if value is None else value / 10**6


def parse_dbc_options(values: list[str] | None) -> dict[int | None, Path]:
    """解析--dbc参数。

    参数: values为文本列表，每项为“DBC路径”（用于全部通道）或“通道=DBC路径”（通道从1开始）。
    返回: {通道号或None: Path}，None表示全部通道。
    异常: ValueError为通道不是正整数或同一通道重复指定。
    """
    result = {}
    for value in values or ():
        channel, separator, path = value.partition('=')
        # 只有等号前是正整数才视为通道；Windows盘符路径（如D:\\a.dbc）不含等号，按全部通道处理。
        if separator and channel.strip().isdigit() and int(channel) >= 1:
            key, target = int(channel), path
        elif separator:
            raise ValueError('--dbc must be a DBC path or CHANNEL=DBC path (channels start at 1): ' + value)
        else:
            key, target = None, value
        if key in result:
            raise ValueError('More than one DBC for the same channel: ' + ('all channels' if key is None else str(key)))
        result[key] = Path(target).absolute()
    return result


class _MessageStats:
    """一个(通道, ID, 扩展帧, FD)组合的累计量。

    状态: count帧数；first/last首末分析时刻（整数纳秒）；最小/最大相邻间隔；DLC集合；
    signals为信号名到[解码次数, 最小值, 最大值]；decode_errors为解码失败帧数。不保存逐帧数据。
    """

    def __init__(self):
        """建立空累计量。参数: 无。返回: None。异常: 无。"""
        self.count = 0
        self.first = self.last = self.min_gap = self.max_gap = None
        self.dlcs = set()
        self.signals = {}
        self.decode_errors = 0

    def add(self, time_ns: int, dlc: int) -> None:
        """计入一帧的时间与DLC。参数: time_ns为该帧的分析时刻（整数纳秒）；dlc为该帧的DLC整数。返回: None。异常: 无。"""
        # 相邻间隔按文件内实际顺序计算；时间顺序已由读取器核对。
        if self.last is not None:
            gap = time_ns - self.last
            self.min_gap = gap if self.min_gap is None else min(self.min_gap, gap)
            self.max_gap = gap if self.max_gap is None else max(self.max_gap, gap)
        if self.first is None:
            self.first = time_ns
        self.last = time_ns
        self.count += 1
        self.dlcs.add(dlc)

    def decoded(self, values: dict) -> None:
        """计入一帧解码后的信号值。参数: values为信号名到数值的dict。返回: None。异常: 无。"""
        for name, value in values.items():
            # 只累计数值；多路复用等返回的非数值保持只计次数。
            entry = self.signals.setdefault(name, [0, None, None])
            entry[0] += 1
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                entry[1] = value if entry[1] is None else min(entry[1], value)
                entry[2] = value if entry[2] is None else max(entry[2], value)


def _decoder_index(database: 'cantools.database.can.Database') -> dict:
    """按(ID, 扩展帧)建立DBC报文索引。参数: database为cantools数据库。返回: dict。异常: 无。"""
    return {(message.frame_id, message.is_extended_frame): message for message in database.messages}


def overview_can(path: Path, dbc: dict[int | None, Path] | None = None) -> dict:
    """逐条读取一个ASC/BLF文件并累计概览。

    参数: path (Path): ASC或BLF文件；dbc (dict[int | None, Path] | None): {通道或None: DBC Path}，可省略。
    返回: 概览dict，见_scan_can。异常: 同_scan_can。
    """
    return _scan_can(path, dbc)[0]


def _scan_can(path: Path, dbc: dict[int | None, Path] | None) -> tuple:
    """逐条读取一个ASC/BLF文件并累计概览，另给记录时间首末纳秒供分卷比较。

    参数: path (Path): ASC或BLF文件；dbc (dict[int | None, Path] | None): {通道或None: DBC Path}，可省略。
    返回: 概览dict：文件、日期参照、分析时间与记录时间的首末、记录数与各帧型计数、各通道帧数、各报文统计及DBC说明。
    异常: CANTextError/OSError为读取失败；cantools错误为DBC无法加载；均由调用者按文件记录。
    """
    from .planning.dbc_defaults import load_dbc
    from .results.budget import ResourceBudget
    # 读取器与正式分析相同，默认relative时间参照；另取记录时间（文件里写的时间），供记录起止与分卷比较。
    # 不修改输入、不做排序或去重。
    if path.suffix.lower() == '.asc':
        from .sources.asc import ASCRead, ASCSpec
        reader = ASCRead(ASCSpec(path), ResourceBudget(), retain_original=False, retain_source_time=True)
    else:
        from .sources.blf import BLFRead, BLFSpec
        reader = BLFRead(BLFSpec(path), ResourceBudget(), retain_source_time=True)
    databases = {key: load_dbc(value) for key, value in (dbc or {}).items()}
    indexes = {key: _decoder_index(database) for key, database in databases.items()}
    stats, records, errors, remotes, fds, extended_count, channels = {}, 0, 0, 0, 0, 0, {}
    first = last = recorded_first = recorded_last = clock_anchor = None
    # 两种读取器都有close；BLF读取器没有上下文协议，统一用finally在完成、失败或取消时关闭。
    try:
        for record in reader:
            frame = record.frame
            records += 1
            first = record.time_ns if first is None else first
            last = record.time_ns
            # 记录时间：有日期时为日期参照加报文自带时间，没有日期时为报文自带的秒数；首条报文时取日期参照。
            if recorded_first is None:
                recorded_first, clock_anchor = record.source_time_ns, record.clock_anchor_ns
            recorded_last = record.source_time_ns
            # 通道对外从1开始，与配置中的dbc_by_channel一致；错误帧也有通道，计入各通道帧数。
            channel = frame.channel + 1 if isinstance(frame.channel, int) else frame.channel
            channels[channel] = channels.get(channel, 0) + 1
            # 错误帧与远程帧没有可解码载荷，只计数。
            if frame.is_error_frame:
                errors += 1
                continue
            # 扩展帧是ID的写法，与帧型独立：远程帧、数据帧与CAN FD帧都可能是扩展帧。
            extended_count += bool(frame.is_extended_id)
            if frame.is_remote_frame:
                remotes += 1
                continue
            fds += bool(frame.is_fd)
            key = (channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd)
            item = stats.setdefault(key, _MessageStats())
            item.add(record.time_ns, frame.dlc)
            index = indexes.get(channel, indexes.get(None))
            message = None if index is None else index.get((frame.arbitration_id, frame.is_extended_id))
            if message is not None:
                try:
                    item.decoded(message.decode(frame.data, decode_choices=False, scaling=True))
                except Exception:  # noqa: BLE001 - 载荷与DBC长度/复用不符时计数，不中断概览
                    item.decode_errors += 1
        # 日期参照在读到首个计时记录后才确定；没有日期的文件为None。
        anchor = reader.anchor_ns
    finally:
        reader.close()
    messages = []
    # 按通道、报文ID数值、帧类型排序；非整数通道（极少见）排在整数通道之后，按文本比较。
    order = lambda pair: ((0, pair[0][0], '') if isinstance(pair[0][0], int) else (1, 0, str(pair[0][0])),) + pair[0][1:]
    for (channel, frame_id, extended, fd), item in sorted(stats.items(), key=order):
        index = indexes.get(channel, indexes.get(None))
        message = None if index is None else index.get((frame_id, extended))
        entry = dict(channel=channel, frame_id=f'0x{frame_id:X}', extended=extended, fd=fd, count=item.count,
                     first_s=seconds(item.first), last_s=seconds(item.last),
                     min_interval_ms=_milliseconds(item.min_gap), max_interval_ms=_milliseconds(item.max_gap),
                     dlc=sorted(item.dlcs))
        if index is not None:
            entry['dbc_message'] = None if message is None else message.name
        if message is not None:
            signals = []
            for signal in message.signals:
                count, low, high = item.signals.get(signal.name, [0, None, None])
                # 单位为空时明确标出，配置中需要写unit与conversion.input_unit。
                signals.append(dict(name=signal.name, unit=signal.unit or None, unit_missing=not signal.unit,
                                    scale=signal.scale, offset=signal.offset, choices=bool(signal.choices),
                                    decoded=count, min=low, max=high))
            entry['signals'] = signals
            entry['decode_errors'] = item.decode_errors
        messages.append(entry)
    # 数据帧指经典CAN数据帧；数据帧、CAN FD帧、远程帧、错误帧四类相加等于记录数。
    dated = clock_anchor is not None
    # 通道排序与报文相同：整数通道在前，非整数通道按文字排在后面。
    channel_order = sorted(channels, key=lambda key: (0, key, '') if isinstance(key, int) else (1, 0, str(key)))
    result = dict(path=str(path), format=path.suffix.lower()[1:], time_reference='relative',
                  date=_local_text(anchor), first_s=seconds(first), last_s=seconds(last),
                  recorded=dict(start=recorded_text(recorded_first, dated), end=recorded_text(recorded_last, dated),
                                dated=dated),
                  records=records, data_frames=records - errors - remotes - fds, fd_frames=fds,
                  remote_frames=remotes, error_frames=errors, extended_frames=extended_count,
                  channels=[dict(channel=key, frames=channels[key]) for key in channel_order], messages=messages)
    if databases:
        seen = {(channel, int(frame_id, 16), extended) for channel, frame_id, extended in
                ((m['channel'], m['frame_id'], m['extended']) for m in messages)}
        result['dbc'] = [dict(channel='all' if key is None else key, path=str(dbc[key]),
                              messages_not_in_file=sorted(f'0x{m.frame_id:X}' for m in databases[key].messages
                                                          if not any(s[1] == m.frame_id and s[2] == m.is_extended_frame
                                                                     and (key is None or s[0] == key) for s in seen)))
                         for key in databases]
    return result, (recorded_first, recorded_last)


def overview_csv(path: Path, *, encoding: str = 'utf-8-sig', delimiter: str = ',') -> dict:
    """统计已解码信号CSV的表头、行数及各列非空数与数值范围。

    参数: path为CSV Path；encoding为CSV编码，与分析配置reader的encoding同义；delimiter为字段分隔符，与reader的delimiter同义。
    返回: 概览dict；不猜时间列，不解析原始报文。异常: OSError/UnicodeDecodeError/csv.Error由调用者按文件记录。
    """
    with path.open(encoding=encoding, newline='') as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        header = next(reader, None)
        if header is None:
            return dict(path=str(path), format='csv', columns=[], rows=0)
        # 每列只保存计数与范围；数值列指全部非空值都能解析为有限数的列。
        columns = [dict(name=name, non_empty=0, numeric=True, min=None, max=None, first=None) for name in header]
        rows = 0
        for row in reader:
            rows += 1
            for column, value in zip(columns, row):
                text = value.strip()
                if not text:
                    continue
                column['non_empty'] += 1
                if column['first'] is None:
                    column['first'] = text
                if not column['numeric']:
                    continue
                try:
                    number = float(text)
                except ValueError:
                    column['numeric'] = False
                    continue
                if number != number or number in (float('inf'), float('-inf')):
                    column['numeric'] = False
                    continue
                column['min'] = number if column['min'] is None else min(column['min'], number)
                column['max'] = number if column['max'] is None else max(column['max'], number)
    for column in columns:
        # 非数值或全空列不给范围，避免把部分解析结果当作该列取值范围。
        if not column['numeric'] or column['non_empty'] == 0:
            column['numeric'] = column['non_empty'] > 0 and column['numeric']
            column['min'] = column['max'] = None
    return dict(path=str(path), format='csv', columns=columns, rows=rows)


def overview(paths: list[str | Path], *, dbc: dict[int | None, Path] | None = None, encoding: str = 'utf-8-sig',
             delimiter: str = ',') -> dict:
    """依次概览多个输入文件；某个文件失败时记录原因并继续其余文件。

    参数:
        paths (list[str | Path]): 文件、目录或通配符；目录只取ASC与BLF文件，通配符按所写扩展名取（展开规则见_expand_inputs）。
        dbc (dict[int | None, Path] | None): parse_dbc_options的结果；None表示不解码。
        encoding (str): CSV编码，只用于CSV。
        delimiter (str): CSV字段分隔符，只用于CSV。
    返回: {'files': [每个文件的概览或{'path','error'}]}；读到两个及以上ASC/BLF文件时另有'volumes'（见_volumes）。
    异常: 无（逐文件记录）。
    """
    files, scanned = [], []
    for path, problem in _expand_inputs(paths):
        if problem is not None:
            files.append(dict(path=str(path), error=problem))
            continue
        try:
            suffix = path.suffix.lower()
            if suffix in CAN_SUFFIXES:
                result, recorded = _scan_can(path, dbc)
                files.append(result)
                scanned.append((path, result, recorded))
            elif suffix in ('.csv', '.txt'):
                files.append(overview_csv(path, encoding=encoding, delimiter=delimiter))
            else:
                files.append(dict(path=str(path), error='only .asc, .blf and decoded signal .csv/.txt are supported'))
        except Exception as error:  # noqa: BLE001 - 逐文件记录原因，不让一个坏文件挡住其他文件的概览
            files.append(dict(path=str(path), error=type(error).__name__ + ': ' + str(error)))
    report = dict(files=files)
    if len(scanned) >= 2:
        report['volumes'] = _volumes(scanned)
    return report


def _expand_inputs(values: list[str | Path]) -> list:
    """展开inspect的输入：目录与通配符按配置paths的同一规则展开，明确的文件原样保留。

    参数: values (list[str | Path]): 命令行给出的文件、目录或通配符，次序即输出次序。
    返回: [(绝对Path, 错误文字或None)]；目录或通配符展不出文件时该项带错误文字，其余项照常。
    异常: 无。
    规则: 不含*、?且不是目录的写法当作文件，不检查是否存在（读取时按文件记录错误）；目录只取ASC与BLF（与配置paths相同），
        通配符以.csv或.txt结尾时取已解码信号CSV，否则取ASC与BLF；同一项展开的文件按自然序（file2在file10前）。
    """
    from .planning.checks import PlanValidationError
    from .planning.input_paths import expand_source_files
    items = []
    for value in values:
        text = str(value)
        path = Path(text).absolute()
        wildcard = any(char in text for char in '*?')
        # 明确的文件不访问磁盘，与原行为相同：不存在或格式不支持的文件在读取时逐个记录原因。
        if not wildcard and not path.is_dir():
            items.append((path, None))
            continue
        raw = {'paths': [text]}
        # 通配符写了CSV扩展名时按已解码信号CSV展开；其余（目录、ASC/BLF通配符）只取ASC与BLF。
        if wildcard and Path(text).suffix.lower() in ('.csv', '.txt'):
            raw['source_type'] = 'signal_csv'
        try:
            found = expand_source_files(raw, Path.cwd(), 'input')[0]
        except PlanValidationError as error:
            # 只给原因（例如“目录或通配符没有匹配的输入文件”）；位置就是这一项本身，已写在path里。
            items.append((path, error.message))
            continue
        items.extend((item, None) for item in found)
    return items


def _volumes(scanned: list) -> dict:
    """把读到的各ASC/BLF文件当作同一次记录的分卷，给出相邻两卷的关系与运行时的衔接方式。

    参数: scanned (list): [(Path, 概览dict, (记录时间首纳秒, 末纳秒))]，按输入先后，至少两项。
    返回: dict：files为[{path, after_previous_s, move_to_follow_s}]（after_previous_s为与上一卷的记录时间之差：本卷首条减
        上一卷末条，负数为交叠，正数为相隔；两卷任一没有日期或没有报文时为None。move_to_follow_s为选move_to_follow时
        本卷的平移量，第1卷为'0'，算不出时为None）；file_merge为没写file_merge时chronaxis run与can convert采用的取值
        （通常为merge_by_time，时间不能相互比较时为strict_validation；会报错时为None）；notes为同一段代码给出的说明与警告；
        error为没写时会报的错误或None；
        move_to_follow为{notes: 平移说明与警告, error: 会报的错误或None, skipped: 有同时录制的文件时为True}；
        same_time为同时录制的文件对（CHANNEL-MERGE-01，见_same_time）。
    异常: 无；判断代码报错时写进error。
    有同时录制的文件时不当分卷看：它们之间的交叠不写“检查文件顺序”的警告，也不给move_to_follow的平移量（照着挪会把同时发生的报文错开）。
    """
    from .sources.asc import ASCSpec
    from .sources.blf import BLFSpec
    from .sources.file_merge_auto import align_asc_inputs, decide_file_merge
    from .sources.file_follow import move_to_follow
    entries, previous = [], None
    for path, result, (first, last) in scanned:
        dated = result['recorded']['dated']
        after = None
        # 只有两卷都有日期、都有报文时记录时间才能相互比较；没有日期的时间是各自的秒数，不能相减。
        if previous is not None and previous[1] and dated and previous[0] is not None and first is not None:
            after = seconds(first - previous[0])
        entries.append(dict(path=str(path), after_previous_s=after))
        previous = (last, dated)
    # 与运行开始时相同：按文件顺序建立读取声明，调用同一段判断（只读BLF文件头与ASC开头）。
    specs = tuple(ASCSpec(path) if path.suffix.lower() == '.asc' else BLFSpec(path) for path, _, _ in scanned)
    same = _same_time(scanned)
    together = {frozenset(item['index']) for item in same}
    try:
        # 相邻文件交叠超过1秒的对先记下来：同时录制的那几对由下面的说明代替，其余照常写交叠警告。
        pairs = []
        decision = decide_file_merge(specs, 'unset', pairs=pairs)
        from .sources.file_merge_auto import overlap_warning
        overlaps = [overlap_warning(specs[after].path.name, value) for kind, before, after, value in pairs
                    if kind == 'overlap' and frozenset((before, after)) not in together]
        default = dict(file_merge=decision.choice, notes=list(decision.notes) + overlaps, error=None)
    except ValueError as error:
        default = dict(file_merge=None, notes=[], error=str(error))
    # 选move_to_follow时的平移量：先做与运行开始相同的ASC对齐，再算平移（只读各文件开头与结尾）。
    # 有同时录制的文件时不给平移量：照着挪会把同时发生的报文错开（CHANNEL-MERGE-01）。
    if same:
        for entry in entries:
            entry['move_to_follow_s'] = None
        return dict(files=entries, **default, move_to_follow=dict(notes=[], error=None, skipped=True), same_time=same)
    try:
        moved = move_to_follow(align_asc_inputs(specs)[0])
        for entry, shift in zip(entries, moved.shifts):
            entry['move_to_follow_s'] = seconds(shift)
        follow = dict(notes=list(moved.notes + moved.warnings), error=None, skipped=False)
    except (OSError, ValueError) as error:
        for entry in entries:
            entry['move_to_follow_s'] = None
        follow = dict(notes=[], error=str(error), skipped=False)
    return dict(files=entries, **default, move_to_follow=follow, same_time=same)


def _same_time(scanned: list) -> list:
    """找出同时录制的文件对（CHANNEL-MERGE-01）。

    参数: scanned (list): [(Path, 概览dict, (记录时间首纳秒, 末纳秒))]，按输入先后。
    返回: list，每项为{index: [前, 后]（scanned里的序号）, files: [文件名, 文件名], overlap_s, channels: [[通道…], [通道…]],
        shared_channels: [通道…], shared_ids: ['0x73', …], free_channel: 建议改成的通道号（有相同通道时，否则None）}。
    异常: 无。
    判定: 两份都有日期、都有报文，交叠超过较短那份时长的一半（用户2026-12-16确认）。同一次录制的分卷只在交界处交叠零点几秒，
        不会被当成同时录制。任意两份都比较，不只相邻的两份。
    """
    found = []
    for i in range(len(scanned)):
        for j in range(i + 1, len(scanned)):
            (_, left, (first_i, last_i)), (_, right, (first_j, last_j)) = scanned[i], scanned[j]
            if not (left['recorded']['dated'] and right['recorded']['dated']) or None in (first_i, last_i, first_j, last_j):
                continue
            shorter = min(last_i - first_i, last_j - first_j)
            overlap = min(last_i, last_j) - max(first_i, first_j)
            if shorter <= 0 or overlap * 2 <= shorter:
                continue
            channels = [sorted(item['channel'] for item in side['channels'] if isinstance(item['channel'], int)) for side in (left, right)]
            shared = sorted(set(channels[0]) & set(channels[1]))
            ids = [{item['frame_id'] for item in side['messages']} for side in (left, right)]
            found.append(dict(index=[i, j], files=[scanned[i][0].name, scanned[j][0].name], overlap_s=seconds(overlap),
                              channels=channels, shared_channels=shared,
                              shared_ids=sorted(ids[0] & ids[1], key=lambda text: int(text, 16)),
                              free_channel=(max(channels[0] + channels[1]) + 1) if shared else None))
    return found


def _same_time_lines(item: dict) -> list:
    """同时录制的一对文件的说明（英文，CHANNEL-MERGE-01）。参数: item (dict): _same_time的一项。返回: 文字行list。异常: 无。"""
    first, second = item['files']
    lines = [f"  {first} and {second} were recorded at the same time (overlap {float(item['overlap_s']):.3f} s)."]
    ids = item['shared_ids']
    listed = ', '.join(ids[:3]) + (', ...' if len(ids) > 3 else '')
    on_both = f"{len(ids)} ID{'s are' if len(ids) != 1 else ' is'} on both ({listed})" if ids else 'no ID is on both'
    channels = [' and '.join(str(value) for value in side) or 'no channel' for side in item['channels']]
    if item['shared_channels']:
        shared = ' and '.join(str(value) for value in item['shared_channels'])
        lines.append(f"  Both use channel {shared}, and {on_both}.")
        lines.append(f"  To keep them apart in one file, give one of them another channel: --channel-map {second}={item['free_channel']}")
    else:
        lines.append(f"  {first} uses channel {channels[0]} and {second} uses channel {channels[1]}, so they stay apart when merged; "
                     f"{on_both}.")
    lines.append('  Merge them with merge_by_time (the default). If they are parts of one recording, check the file order.')
    return lines


def overview_text(report: dict) -> str:
    """把概览写成英文文本：每个文件一组，每行一项；有分卷时最后列分卷。

    参数: report (dict): overview的返回值。返回: 多行文本。异常: 无。
    """
    lines = []
    for item in report['files']:
        lines.append('File: ' + item['path'])
        if 'error' in item:
            lines.append('  Read failed: ' + item['error'])
            continue
        if item['format'] == 'csv':
            lines.append(f"  Decoded CSV: {item['rows']} rows, {len(item['columns'])} columns")
            for column in item['columns']:
                span = f", range {column['min']} ~ {column['max']}" if column['numeric'] else ''
                lines.append(f"  - {column['name']}: non-empty {column['non_empty']}{span}, first value {column['first']}")
            continue
        lines.extend(_can_lines(item))
        for message in item['messages']:
            name = message.get('dbc_message')
            label = '' if 'dbc_message' not in message else (f' {name}' if name else ' (not in the DBC)')
            # 只有1帧时没有相邻间隔。
            gaps = ('—' if message['min_interval_ms'] is None
                    else f"{message['min_interval_ms']} ~ {message['max_interval_ms']} ms")
            lines.append(f"  - channel {message['channel']} {message['frame_id']}{' (extended)' if message['extended'] else ''}"
                         f"{' (FD)' if message['fd'] else ''}{label}: {message['count']} frames, {message['first_s']} ~ {message['last_s']} s, "
                         f"period {gaps}, DLC {message['dlc']}")
            for signal in message.get('signals', ()):
                unit = 'no unit' if signal['unit_missing'] else signal['unit']
                lines.append(f"      {signal['name']}: {unit}, scale/offset {signal['scale']}/{signal['offset']}"
                             f"{', has a value table' if signal['choices'] else ''}, range {signal['min']} ~ {signal['max']}")
            if message.get('decode_errors'):
                lines.append(f"      decode failed for {message['decode_errors']} frames")
        for dbc in item.get('dbc', ()):
            if dbc['messages_not_in_file']:
                scope = 'all channels' if dbc['channel'] == 'all' else f"channel {dbc['channel']}"
                lines.append(f"  DBC ({scope}) messages not in this file: " + ', '.join(dbc['messages_not_in_file']))
    if 'volumes' in report:
        lines.extend(_volume_lines(report))
    return '\n'.join(lines)


def _can_lines(item: dict) -> list:
    """一个ASC/BLF文件的概要几行（报文明细之前）。

    参数: item (dict): _scan_can给出的概览。返回: 文字行list，每行一项。异常: 无。
    """
    recorded = item['recorded']
    # 帧数用千位分隔，便于一眼看出数量级。
    lines = [f"  {item['format'].upper()}, {item['records']:,} records: data frames {item['data_frames']:,}, CAN FD {item['fd_frames']:,}, "
             f"remote {item['remote_frames']:,}, error {item['error_frames']:,}; extended {item['extended_frames']:,}"]
    if recorded['start'] is None:
        lines.append('  Recorded time: no frames in the file')
    elif recorded['dated']:
        # 日期来源：ASC为日期行（或触发块日期），BLF为文件头开始时刻；分卷交界常比实际早一点（只到整秒）。
        origin = 'ASC date line' if item['format'] == 'asc' else 'BLF header start time'
        lines.append('  Recorded time: ' + _span_text(recorded['start'], recorded['end'], True))
        lines.append(f"  Date reference: {item['date'].replace('T', ' ')} ({origin})")
    else:
        where = 'the seconds at the start of each line' if item['format'] == 'asc' else 'the seconds from the file header'
        lines.append('  Recorded time: ' + _span_text(recorded['start'], recorded['end'], False) + f' (the file has no date; these are {where})')
    if item['channels']:
        lines.append('  Channels: ' + ', '.join(f"channel {entry['channel']}: {entry['frames']:,} frames" for entry in item['channels']))
    # 分析时间是配置domain、offset所用的坐标；BLF在relative下沿用文件内时间戳（通常从1970年起计）。
    lines.append(f"  Analysis time (relative): {item['first_s']} ~ {item['last_s']} s; write domain and offset in the config with this time")
    if item['format'] == 'blf':
        lines.append('  (relative time for BLF keeps the timestamps in the file, usually seconds since 1970)')
    return lines


def _volume_lines(report: dict) -> list:
    """分卷一节：每卷两行（序号与文件名及与上一卷的关系；记录起止），最后是衔接方式与说明。

    参数: report (dict): overview的返回值，含volumes。返回: 文字行list。异常: 无。
    """
    volumes = report['volumes']
    overviews = {item['path']: item for item in report['files'] if 'recorded' in item}
    lines = ['', f"Volumes: {len(volumes['files'])} ASC/BLF files, in the given order"]
    # 序号按最大序号的位数右对齐，文件名与下一行的起止左端对齐。
    width = len(str(len(volumes['files'])))
    for index, entry in enumerate(volumes['files'], 1):
        item = overviews[entry['path']]
        relation = ''
        if index > 1:
            after = entry['after_previous_s']
            # 负数为交叠（本卷首条早于上一卷末条），正数为相隔；文本显示到毫秒，JSON里是完整值。不能比较时说明原因。
            if after is None:
                relation = ' (cannot be compared with the previous volume: no date or no frames)'
            elif after == '0':
                relation = ' (right after the previous volume)'
            elif after.startswith('-'):
                relation = f' (overlaps the previous volume by {float(after[1:]):.3f} s)'
            else:
                relation = f' (gap after the previous volume: {float(after):.3f} s)'
        lines.append(f"  {index:>{width}}  {Path(entry['path']).name}{relation}")
        recorded = item['recorded']
        lines.append(' ' * (width + 4) + ('no frames' if recorded['start'] is None
                                         else _span_text(recorded['start'], recorded['end'], recorded['dated'])))
    # 没写file_merge时（默认merge_by_time）运行与转换会怎样；新写的文字用英文。
    from .results.readable_text import MERGE_WORDS
    if volumes['error'] is not None:
        lines.append('  Without file_merge, chronaxis run and can convert stop with this error:')
        lines.append('  ' + volumes['error'])
    else:
        lines.append(f"  Without file_merge, chronaxis run and can convert use {MERGE_WORDS[volumes['file_merge']]}.")
    lines.extend('  - ' + note for note in volumes['notes'])
    # 同时录制的文件对（CHANNEL-MERGE-01）：各自的通道、两边都有的ID与改号写法。
    for item in volumes.get('same_time', ()):
        lines.extend(_same_time_lines(item))
    # 选move_to_follow时每卷的平移量（第1卷不动）。
    follow = volumes['move_to_follow']
    if follow.get('skipped'):
        lines.append('  move_to_follow is not suggested: some files were recorded at the same time, '
                     'and moving them would put frames that happened together at different times.')
    elif follow['error'] is not None:
        lines.append('  With file_merge: move_to_follow they stop with this error:')
        lines.append('  ' + follow['error'])
    else:
        lines.append('  With file_merge: move_to_follow the files would be moved by:')
        for index, entry in enumerate(volumes['files'], 1):
            if index > 1:
                shift = int(Decimal(entry['move_to_follow_s']).scaleb(9))
                lines.append(f"  {index:>{width}}  {Path(entry['path']).name}  {seconds_text(shift)}")
        lines.extend('  - ' + note for note in follow['notes'] if note.startswith('Warning:'))
    return lines
