"""只读概览输入文件：写分析配置前看清报文、时间范围、DBC信号单位与取值范围。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B2：评测中AI为看懂输入，常直接读原始日志/DBC或自写脚本逐行解析ASC；
本模块提供`python -m chronaxis inspect`的实现。
输入：ASC/BLF文件（可选DBC，按通道或对全部通道解码）或已解码信号CSV；输出：可直接json.dumps的概览字典。
流程：ASC/BLF用既有ASCRead/BLFRead按默认relative时间参照逐条读取（不改读取或解码实现），
按通道与报文ID累计帧数、首末时刻、最小/最大间隔与DLC；给了DBC时用同一cantools解码（decode_choices=False，
scaling=True，与fast一致）累计各信号最小/最大值。CSV只统计表头、行数及各列非空数与数值最小/最大，
不猜时间列含义；原始报文CSV不解析帧。
副作用：只读打开所给文件，每次调用扫描一遍；不写文件、不缓存。所有内存与报文ID/信号数成正比，与帧数无关。
"""

import csv
from datetime import datetime, timedelta
from pathlib import Path

from .results.readable_format import seconds

# 支持的输入扩展名；其他文件给出明确说明而不是猜格式。
CAN_SUFFIXES = ('.asc', '.blf')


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
            raise ValueError('--dbc 写法应为 DBC路径 或 通道=DBC路径（通道从1开始）：' + value)
        else:
            key, target = None, value
        if key in result:
            raise ValueError('同一通道重复指定DBC：' + ('全部通道' if key is None else str(key)))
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

    参数: path为文件Path；dbc为{通道或None: DBC Path}，可省略。
    返回: 概览dict：文件、日期参照、首末时刻、记录与错误/远程帧数、各报文统计及DBC说明。
    异常: CANTextError/OSError为读取失败；cantools错误为DBC无法加载；均由调用者按文件记录。
    """
    from .planning.dbc_defaults import load_dbc
    from .results.budget import ResourceBudget
    # 读取器与正式分析相同，默认relative时间参照；不修改输入、不做排序或去重。
    if path.suffix.lower() == '.asc':
        from .sources.asc import ASCRead, ASCSpec
        reader = ASCRead(ASCSpec(path), ResourceBudget(), retain_original=False, retain_source_time=False)
    else:
        from .sources.blf import BLFRead, BLFSpec
        reader = BLFRead(BLFSpec(path), ResourceBudget())
    databases = {key: load_dbc(value) for key, value in (dbc or {}).items()}
    indexes = {key: _decoder_index(database) for key, database in databases.items()}
    stats, records, errors, remotes = {}, 0, 0, 0
    first = last = None
    # 两种读取器都有close；BLF读取器没有上下文协议，统一用finally在完成、失败或取消时关闭。
    try:
        for record in reader:
            frame = record.frame
            records += 1
            first = record.time_ns if first is None else first
            last = record.time_ns
            # 错误帧与远程帧没有可解码载荷，只计数。
            if frame.is_error_frame:
                errors += 1
                continue
            if frame.is_remote_frame:
                remotes += 1
                continue
            # 通道对外从1开始，与配置中的dbc_by_channel一致。
            channel = frame.channel + 1 if isinstance(frame.channel, int) else frame.channel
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
    result = dict(path=str(path), format=path.suffix.lower()[1:], time_reference='relative',
                  date=_local_text(anchor), first_s=seconds(first), last_s=seconds(last), records=records,
                  error_frames=errors, remote_frames=remotes, messages=messages)
    if databases:
        seen = {(channel, int(frame_id, 16), extended) for channel, frame_id, extended in
                ((m['channel'], m['frame_id'], m['extended']) for m in messages)}
        result['dbc'] = [dict(channel='all' if key is None else key, path=str(dbc[key]),
                              messages_not_in_file=sorted(f'0x{m.frame_id:X}' for m in databases[key].messages
                                                          if not any(s[1] == m.frame_id and s[2] == m.is_extended_frame
                                                                     and (key is None or s[0] == key) for s in seen)))
                         for key in databases]
    return result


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

    参数: paths为文件路径序列；dbc为parse_dbc_options结果；encoding为CSV编码，只用于CSV；delimiter为CSV字段分隔符，只用于CSV。
    返回: {'files': [每个文件的概览或{'path','error'}]}。异常: 无（逐文件记录）。
    """
    files = []
    for value in paths:
        path = Path(value).absolute()
        try:
            suffix = path.suffix.lower()
            if suffix in CAN_SUFFIXES:
                files.append(overview_can(path, dbc))
            elif suffix in ('.csv', '.txt'):
                files.append(overview_csv(path, encoding=encoding, delimiter=delimiter))
            else:
                files.append(dict(path=str(path), error='只支持.asc、.blf与已解码信号.csv/.txt'))
        except Exception as error:  # noqa: BLE001 - 逐文件记录原因，不让一个坏文件挡住其他文件的概览
            files.append(dict(path=str(path), error=type(error).__name__ + ': ' + str(error)))
    return dict(files=files)


def overview_text(report: dict) -> str:
    """把概览写成中文文本。参数: report为overview返回值。返回: 多行文本。异常: 无。"""
    lines = []
    for item in report['files']:
        lines.append('文件：' + item['path'])
        if 'error' in item:
            lines.append('  读取失败：' + item['error'])
            continue
        if item['format'] == 'csv':
            lines.append(f"  已解码CSV：{item['rows']}行，{len(item['columns'])}列")
            for column in item['columns']:
                span = f"，范围 {column['min']} ~ {column['max']}" if column['numeric'] else ''
                lines.append(f"  - {column['name']}：非空{column['non_empty']}{span}，首个值 {column['first']}")
            continue
        lines.append(f"  {item['format'].upper()}：{item['records']}条记录（错误帧{item['error_frames']}，远程帧{item['remote_frames']}），"
                     f"时间 {item['first_s']} ~ {item['last_s']} s（relative），日期参照 {item['date'] or '无'}")
        # BLF在relative下沿用文件内时间戳（通常从1970年起计），配置的domain或offset按这个坐标写。
        if item['format'] == 'blf':
            lines.append('  （BLF的relative时间沿用文件内时间戳，通常是从1970年起计的秒数；domain与offset按此坐标填写）')
        for message in item['messages']:
            name = message.get('dbc_message')
            label = '' if 'dbc_message' not in message else (f' {name}' if name else ' （DBC中没有）')
            # 只有1帧时没有相邻间隔。
            gaps = ('—' if message['min_interval_ms'] is None
                    else f"{message['min_interval_ms']} ~ {message['max_interval_ms']} ms")
            lines.append(f"  - 通道{message['channel']} {message['frame_id']}{'（扩展）' if message['extended'] else ''}"
                         f"{'（FD）' if message['fd'] else ''}{label}：{message['count']}帧，{message['first_s']} ~ {message['last_s']} s，"
                         f"间隔 {gaps}，DLC {message['dlc']}")
            for signal in message.get('signals', ()):
                unit = '无单位' if signal['unit_missing'] else signal['unit']
                lines.append(f"      {signal['name']}：{unit}，系数{signal['scale']}/{signal['offset']}"
                             f"{'，有取值表' if signal['choices'] else ''}，范围 {signal['min']} ~ {signal['max']}")
            if message.get('decode_errors'):
                lines.append(f"      解码失败{message['decode_errors']}帧")
        for dbc in item.get('dbc', ()):
            if dbc['messages_not_in_file']:
                scope = '全部通道' if dbc['channel'] == 'all' else f"通道{dbc['channel']}"
                lines.append(f"  DBC（{scope}）中本文件没有的报文：" + ', '.join(dbc['messages_not_in_file']))
    return '\n'.join(lines)
