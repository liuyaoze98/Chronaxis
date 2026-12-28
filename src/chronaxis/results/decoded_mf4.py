"""解码后的值写成MF4（MF4-01/D1）：边读边写，存原始码加换算。

输入: 与写CSV相同的请求与只读计划；按列解码由results.frame_decoding给出，每批按信号组交来。
输出: 暂存文件夹里的一个<name>.mf4与记录的内容；移进结果目录、写记录、失败时清理由results.decoded_csv.write_decoded做。
分组: 同一报文、同一多路分支的信号放在一组，共用一条时间轴。组名为“CAN通道.报文名”，多路分支再加上选择信号的取值，例如
    CAN1.BMS_Status、CAN1.MuxMsg.Page=1；按位定位的信号用报文ID，例如CAN1.0x7E8。
取值: 存能装下原始码的最小整数，系数、偏移、单位与取值表写成通道的换算；IEEE浮点信号存浮点数；超过8个字节的位段存原字节。
    帧比DBC短、放不下某个信号时，这条记录里该信号标为无效。
时间: 整数纳秒，从文件头的开始时刻算起；开始时刻与写CSV时秒数的零点相同，所以两种格式里的秒数一样。
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .budget import ResourceBudget
from .mf4_writer import BYTES, FLOAT, SIGNED, UNSIGNED, MF4Field, MF4Output

_BLOCK = 1 << 17  # 每组的缓冲：组可能有上千个，不能像写报文那样各留1 MiB。
_THREADS = 2  # 压缩用的线程数。
_TIME = MF4Field('time', 8, unit='s', master=True)


def signal_field(column: 'DecodedColumn') -> MF4Field:
    """一个信号写成什么样的通道。参数: column (DecodedColumn): 信号。返回: MF4Field。异常: 无。"""
    layout, unit = column.layout, column.unit or ''
    if layout.is_bytes:
        return MF4Field(column.name, layout.length // 8, BYTES, unit)
    width = next(size for size in ((4, 8) if layout.is_float else (1, 2, 4, 8)) if 8 * size >= layout.length)
    kind = FLOAT if layout.is_float else SIGNED if layout.signed else UNSIGNED
    return MF4Field(column.name, width, kind, unit, labels=dict(layout.choices) or None, factor=layout.factor, offset=layout.offset)


def group_name(column: 'DecodedColumn') -> str:
    """信号所在的组名。参数: column (DecodedColumn): 组里任一个信号。返回: 例如'CAN1.MuxMsg.Page=1'。异常: 无。"""
    place = column.message.name if column.message is not None else f'0x{column.frame_id:X}'
    branches = [f'{branch.selector.name}=' + ','.join(map(str, branch.ids)) for branch in reversed(column.layout.branch)]
    return '.'.join([f'CAN{column.channel}', place, *branches, *(f'byte{byte}={value}' for byte, value in column.layout.only_if)])


class SignalGroups:
    """把解出的取值写进一个MF4文件。用法: begin一次，take若干次（FrameDecoder.decode的sink），finish；出错时close。

    状态: first、last为写过的最早、最晚时刻；_groups为SignalSet到（MF4的组, 各列在记录里的类型）。
    """

    def __init__(self, stream: object, budget: ResourceBudget) -> None:
        """参数: stream (object): 可定位的二进制输出流；budget (ResourceBudget): 内存与磁盘额度。返回: None。异常: 写文件与额度错误。"""
        self._pool = ThreadPoolExecutor(max_workers=_THREADS, thread_name_prefix='mf4-signals')
        self.output = MF4Output(stream, budget, pool=self._pool, block_bytes=_BLOCK)
        self._groups, self._start, self._zone = {}, None, None
        self.first = self.last = None

    def begin(self, start_ns: 'int | None', zone: 'tuple | None') -> None:
        """定下时间的零点。参数: start_ns (int | None): 日期行（当地时刻，纳秒），来源没有日期时为None；zone (tuple | None): 见MF4Output.finish。返回: None。异常: 无。"""
        self._start, self._zone = start_ns, zone

    def take(self, group: 'SignalSet', times: np.ndarray, values: list) -> None:
        """写一组信号的一段取值。参数: group (SignalSet): 同一种报文的一组信号；times (np.ndarray): 各帧的写出时刻（int64纳秒）；
        values (list): 每个信号一项(原始码, 哪些帧取得到)，都取得到时后一项为None。返回: None。异常: 写文件与额度错误。"""
        if group not in self._groups:
            fields = [signal_field(column) for column in group.columns]
            first = group.columns[0]
            made = self.output.group(group_name(first), (_TIME, *fields), gaps=group.least != group.most,
                                     comment=f'CAN channel {first.channel}, frame ID 0x{first.frame_id:X}' + (f', {first.dbc}' if first.dbc else ''))
            self._groups[group] = made, [None if field.kind == BYTES else np.dtype(f'<{ {UNSIGNED: "u", SIGNED: "i", FLOAT: "f"}[field.kind] }{field.width}') for field in fields]
        target, kinds = self._groups[group]
        cells, gaps = [(times - (self._start or 0)).astype('<u8')], []
        for index, (kind, (codes, good)) in enumerate(zip(kinds, values), 1):
            if good is not None:
                full = np.zeros(times.size, codes.dtype)
                full[good] = codes
                codes = full
                gaps.append((index, ~good))
            cells.append(codes if kind is None else codes.astype(kind))
        target.add(cells, times.size, gaps)
        self.first = int(times[0]) if self.first is None else min(self.first, int(times[0]))
        self.last = int(times[-1]) if self.last is None else max(self.last, int(times[-1]))

    def finish(self) -> None:
        """写完剩余的记录与说明，各组按通道、报文ID排。参数: 无。返回: None。异常: 见MF4Output.finish。"""
        self.output.groups = [made for _, (made, _) in sorted(self._groups.items(), key=lambda item: item[0].columns[0].order)]
        self.output.finish(self._start, self._zone)

    def close(self) -> None:
        """退还内存与线程；可以重复调用。参数: 无。返回: None。异常: 无。"""
        self.output.close()
        self._pool.shutdown(wait=True, cancel_futures=True)


def write_groups(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str,
                 pairs: list, check_cancel: 'Callable[[], None] | None', folder: Path, created: 'datetime') -> tuple:
    """在暂存文件夹里写出<name>.mf4。

    参数: request (can_decode._Request): 核对过的解码请求；plan (AnalysisPlan): 只含这个来源的计划；direct (DirectFrameSource): 报文来源；
        segment (Segment): 要写的时间段；name (str): 输出文件名，不含扩展名；pairs (list): 交叠或挪动超过1秒的相邻文件；
        check_cancel (Callable | None): 取消检查；细节都见decoded_csv.write_decoded；folder (Path): 本次的暂存文件夹；created (datetime): 开始时间。
    返回: ([文件名], 记录的内容, 全部信号的DecodedColumn，按列的先后)。异常: 见decoded_csv.write_decoded；ValueError为开始时刻早于1970年。
    """
    from .decoded_csv import chosen_columns, common_details, read_values
    path = folder / (name + '.mf4')
    budget = ResourceBudget(plan.execution.memory_budget_bytes, plan.execution.spool_quota_bytes)
    with path.open('xb') as stream:
        groups = SignalGroups(stream, budget)
        try:
            reading = read_values(request, plan, direct, segment, pairs, groups.take, check_cancel, budget=budget, begin=groups.begin)
            listed, present = chosen_columns(reading['decoder'])
            groups.finish()
        finally:
            groups.close()
    details = common_details(request, plan, direct, segment, reading, listed, created)
    made = groups.output.groups
    details['tables'] = [{'file': path.name, 'groups': len(made), 'records': sum(group.count for group in made), 'bytes': path.stat().st_size,
                          'first_ns': groups.first, 'last_ns': groups.last}]
    details['without_values'] = [column.header for column in listed if not column.count]
    return [path.name], details, listed
