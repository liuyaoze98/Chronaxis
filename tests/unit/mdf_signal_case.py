"""测量信号测试用的小工具：同一份测量写成MDF 4或MDF 3文件（MF4-01/C）。

职责: 只用struct拼文件，不用被测代码；一次测量用Track列表描述，两种版本由同一份描述写出，用来互相对照。
约束: 只在测试里用；布局按公开的块说明，不代表别的工具也这样写。
"""
from dataclasses import dataclass, field as item_field
import struct

from mdf4_case import Block, assemble, channel, data_group, group, header, listed, packed, text

_CODES_4 = {'u': 0, 'i': 2, 'f': 4, 's': 6}  # 种类→MDF 4数据类型编号（低字节在前），高字节在前的加1。
_CODES_3 = {'u': (13, 9), 'i': (14, 10), 'f': (16, 12), 's': (7, 7)}  # 种类→MDF 3编号（低字节在前, 高字节在前）；float32另算。


@dataclass
class Item:
    """一个通道。name为名字；kind为'u1'这类种类加字节数，s为文字；values为各条记录的原始值；unit为单位；rule为(换算种类, 数值, 文字或换算)，没有为None；
    big为True时高字节在前；invalid为标着无效的记录序号。"""
    name: str
    kind: str
    values: list
    unit: str = ''
    rule: 'tuple | None' = None
    big: bool = False
    invalid: tuple = ()

    @property
    def width(self) -> int:
        """字节数。参数: 无。返回: int。异常: 无。"""
        return int(self.kind[1:])

    def pack(self, value: object) -> bytes:
        """一个值的字节。参数: value (object): 原始值。返回: bytes。异常: struct.error。"""
        if self.kind[0] == 's':
            return value.encode('utf-8').ljust(self.width, b'\0')
        if self.kind[0] == 'f':
            return struct.pack('<>'[self.big] + {4: 'f', 8: 'd'}[self.width], value)
        return value.to_bytes(self.width, 'big' if self.big else 'little', signed=self.kind[0] == 'i')


@dataclass
class Track:
    """一个组。name为组名；times为各条记录的时间，整数个tick秒；items为通道；tick为时间的换算系数。"""
    name: str
    times: list
    items: list = item_field(default_factory=list)
    tick: float = 1e-9

    def rows(self) -> list:
        """各条记录的字节，时间为8字节整数。参数: 无。返回: bytes列表。异常: struct.error。"""
        return [struct.pack('<Q', time) + b''.join(item.pack(item.values[index]) for item in self.items) for index, time in enumerate(self.times)]


def rule_block(kind: int, values: list, refs: list = (), unit: str = '') -> Block:
    """MDF 4的换算块。参数: kind (int): 种类；values (list): 数值；refs (list): 文字、换算块或None；unit (str): 单位。返回: Block。异常: 无。"""
    links = [text(item) if type(item) is str else item for item in refs]
    return Block('CC', [None, text(unit) if unit else None, None, None, *links],
                 struct.pack('<BBHHHdd', kind, 0, 0, len(links), len(values), 0.0, 0.0) + struct.pack(f'<{len(values)}d', *values))


def mdf4_file(tracks: list, *, start: int = 0, zone: int = 0, daylight: int = 0, flags: int = 0, mixed: bool = False, zipped: bool = False) -> bytes:
    """写成MDF 4。参数: tracks (list): 各组；start (int)、zone (int)、daylight (int)、flags (int): 文件头的时间字段；mixed (bool): 几组混写在一个数据组里；zipped (bool): 压缩、分段。
    返回: 文件内容。异常: struct.error。"""
    groups, rows = [], []
    for number, track in enumerate(tracks):
        size, chain, marked, bits = 8 + sum(item.width for item in track.items), None, [], 0
        at = size
        for item in reversed(track.items):
            at -= item.width
            if item.invalid:
                marked.append((bits, item.invalid))
            code = _CODES_4[item.kind[0]] + item.big + (item.kind[0] == 's')
            chain = channel(item.name, 0, code, at, 8 * item.width, after=chain, unit=item.unit, conversion=rule_block(*item.rule) if item.rule else None,
                            flags=2 if item.invalid else 0, invalid=bits if item.invalid else 0)
            bits += bool(item.invalid)
        chain = channel('time', 2, 0, 0, 64, sync=1, unit='s', after=chain, conversion=rule_block(1, [0.0, track.tick]))
        groups.append(dict(channels=chain, cycles=len(track.times), size=size, invalid=1 if bits else 0, name=track.name))
        body = [row + (bytes([sum(1 << bit for bit, where in marked if index in where)]) if bits else b'') for index, row in enumerate(track.rows())]
        rows.append([(time * track.tick, number, row) for time, row in zip(track.times, body)])

    def stored(data: bytes, size: int) -> 'Block | None':
        """参数: data (bytes): 数据；size (int): 一行的字节数。返回: 数据块。异常: 无。"""
        if not zipped:
            return Block('DT', data=data)
        step = size * 7
        return listed([packed(data[at:at + step], size) for at in range(0, len(data), step)], True) if data else None

    if mixed:
        after = None
        for number in reversed(range(len(groups))):
            after = group(record_id=number + 1, after=after, **groups[number])
        data = b''.join(bytes([number + 1]) + row for _, number, row in sorted((item for part in rows for item in part), key=lambda item: item[0]))
        first = data_group(after, stored(data, 16), 1)
    else:
        first = None
        for number in reversed(range(len(groups))):
            data = b''.join(row for _, _, row in rows[number])
            first = data_group(group(**groups[number]), stored(data, groups[number]['size'] + groups[number]['invalid']), 0, first)
    return assemble(header(first, start, zone, daylight, flags))


class Old:
    """一个MDF 3的块，用法同Block：links为下级块，fields为链接之后的内容；at为拼好后的位置。"""

    def __init__(self, kind: str, links: list, data: bytes = b'') -> None:
        """参数: 见类说明。返回: None。异常: 无。"""
        self.kind, self.links, self.data, self.at = kind, links, data, 0

    @property
    def size(self) -> int:
        """字节数；kind为空的是纯数据。参数: 无。返回: int。异常: 无。"""
        return (4 if self.kind else 0) + 4 * len(self.links) + len(self.data)


def old_text(value: str) -> Old:
    """文字块。参数: value (str): 文字。返回: Old。异常: 无。"""
    return Old('TX', [], value.encode('latin-1') + b'\0')


def old_rule(order: str, unit: str, rule: 'tuple | None') -> 'Old | None':
    """MDF 3的换算块。参数: order (str): '<'或'>'；unit (str): 单位；rule (tuple | None): (MDF 3的换算种类, 数值, 文字)。返回: Old。异常: struct.error。"""
    kind, values, texts = (tuple(rule) + ((),))[:3] if rule else (65535, (), ())
    count = {1: 2, 2: 2, 12: 2}.get(kind, 1)
    count = len(values) // count
    head = struct.pack(order + 'H2d20s2H', 0, 0.0, 0.0, unit.encode('latin-1'), kind, count + (kind == 12))
    if kind == 11:
        return Old('CC', [], head + b''.join(struct.pack(order + 'd32s', value, word.encode('latin-1')) for value, word in zip(values, texts)))
    if kind == 12:
        # 第一项的上下限不用，文字给表以外的值；文字在另外的块里，位置在拼装时填。
        refs = [old_text(word) if word else None for word in (texts[-1], *texts[:-1])]
        return _ranges(order, head, [(0.0, 0.0), *zip(values[0::2], values[1::2])], refs)
    return Old('CC', [], head + struct.pack(order + f'{len(values)}d', *values))


class _ranges(Old):
    """带文字引用的换算块：文字的位置在数值中间。状态: rows为各项的上下限；refs为文字块。"""

    def __init__(self, order: str, head: bytes, rows: list, refs: list) -> None:
        """参数: order (str): 字节序；head (bytes): 数值之前的部分；rows (list): 上下限；refs (list): 文字块。返回: None。异常: 无。"""
        super().__init__('CC', [])
        self.order, self.head, self.rows, self.refs = order, head, rows, refs

    @property
    def data(self) -> bytes:
        """参数: 无。返回: 填好文字位置的内容。异常: struct.error。"""
        return self.head + b''.join(struct.pack(self.order + '2dI', low, high, ref.at if ref else 0) for (low, high), ref in zip(self.rows, self.refs))

    @data.setter
    def data(self, value: bytes) -> None:
        """基类构造时赋值，不用。参数: value (bytes): 不用。返回: None。异常: 无。"""


def mdf3_file(tracks: list, *, day: str = '14:11:2023', clock: str = '22:13:20', start: int = 0, order: str = '<', version: int = 330, mixed: int = 0, long_names: bool = True, extra: int = 0) -> bytes:
    """写成MDF 3（或2）。参数: tracks (list): 各组，rule用MDF 3的换算种类；day (str)、clock (str): 开始日期与时间；start (int): 纳秒值，3.2起才写；order (str): 整个文件的字节序；
    version (int): 版本；mixed (int): 0为每组单独存放，1、2为混写、记录编号写一遍或两遍；long_names (bool): 名字放在长名字段里；extra (int): 字节位置里有几个字节写在附加字节一栏，数据前面空出这么多。返回: 文件内容。异常: struct.error。"""
    made, bodies = [], []
    for number, track in enumerate(tracks):
        chain, at = None, 8 + extra + sum(item.width for item in track.items)
        size = at
        for item in reversed(track.items):
            at -= item.width
            code = _CODES_3[item.kind[0]][item.big] - (item.kind == 'f4')
            chain = _old_channel(order, version, long_names, item.name, 0, code, at, 8 * item.width, old_rule(order, item.unit, item.rule), chain, extra)
        chain = _old_channel(order, version, long_names, 'time', 1, 13, extra, 64, old_rule(order, 's', (0, (0.0, track.tick))), chain, extra)
        made.append((chain, old_text(track.name) if track.name else None, number + 1, len(track.items) + 1, size, len(track.times)))
        bodies.append([(time * track.tick, number, row) for time, row in zip(track.times, (bytes(extra) + row for row in track.rows()))])

    def old_group(item: tuple, after: 'Old | None') -> Old:
        """参数: item (tuple): made的一项；after (Old | None): 下一个组。返回: CG块。异常: struct.error。"""
        return Old('CG', [after, item[0], item[1]], struct.pack(order + '3HI', *item[2:]))

    first = None
    if mixed:
        chain = None
        for item in reversed(made):
            chain = old_group(item, chain)
        data = b''.join(bytes([number + 1]) + row + bytes([number + 1]) * (mixed - 1) for _, number, row in sorted((item for part in bodies for item in part), key=lambda item: item[0]))
        first = Old('DG', [None, chain, None, Old('', [], data)], struct.pack(order + '2H', len(made), mixed))
    else:
        for item, body in reversed(list(zip(made, bodies))):
            first = Old('DG', [first, old_group(item, None), None, Old('', [], b''.join(row for _, _, row in body))], struct.pack(order + '2H', 1, 0))
    more = struct.pack(order + 'QhH32s', start, 0, 0, b'test') if version >= 320 else b''
    head = Old('HD', [first, None, None], struct.pack(order + 'H10s8s128s', len(tracks), day.encode(), clock.encode(), b'') + more)
    order_list, waiting, seen = [], [head], set()
    while waiting:
        block = waiting.pop(0)
        if id(block) not in seen:
            seen.add(id(block)); order_list.append(block)
            waiting += [item for item in (*block.links, *getattr(block, 'refs', ())) if item is not None]
    at = 64
    for block in order_list:
        block.at, at = at, at + block.size
    out = bytearray(struct.pack(order + '8s8s8s4H32x', b'MDF     ', f'{version / 100:.2f}'.encode(), b'test', 0 if order == '<' else 1, 0, version, 0))
    for block in order_list:
        if block.kind:
            out += block.kind.encode() + struct.pack(order + 'H', block.size)
        out += struct.pack(order + f'{len(block.links)}I', *(0 if item is None else item.at for item in block.links)) + block.data
    return bytes(out)


def _old_channel(order: str, version: int, long_names: bool, name: str, kind: int, code: int, at: int, bits: int, rule: 'Old | None', after: 'Old | None', extra: int = 0) -> Old:
    """MDF 3的通道块。参数: order (str)、version (int)、long_names (bool): 见mdf3_file；name (str): 名字；kind (int): 1为时间；code (int): 数据类型；at (int): 字节偏移；bits (int): 位数；
    rule (Old | None): 换算；after (Old | None): 下一个通道；extra (int): 偏移里写在附加字节一栏的字节数。返回: Old。异常: struct.error。"""
    long_name = old_text(name) if long_names and version >= 212 else None
    data = struct.pack(order + 'H32s128s4H3d', kind, name.encode('latin-1')[:31], b'', 8 * (at - extra), bits, code, 0, 0.0, 0.0, 0.0)
    return _named(order, [after, rule, None, None, None], data, long_name, extra) if version >= 212 else Old('CN', [after, rule, None, None, None], data)


class _named(Old):
    """带长名字的通道块：名字的位置写在末尾。状态: refs为名字块。"""

    def __init__(self, order: str, links: list, data: bytes, name: 'Old | None', extra: int) -> None:
        """参数: order (str): 字节序；links (list): 链接；data (bytes): 名字之前的内容；name (Old | None): 名字块；extra (int): 附加字节。返回: None。异常: 无。"""
        self.order, self.body, self.refs, self.extra = order, data, (name,), extra
        super().__init__('CN', links)

    @property
    def data(self) -> bytes:
        """参数: 无。返回: 填好名字位置的内容。异常: struct.error。"""
        name = self.refs[0]
        return self.body + struct.pack(self.order + 'IIH', name.at if name else 0, 0, self.extra)

    @data.setter
    def data(self, value: bytes) -> None:
        """基类构造时赋值，不用。参数: value (bytes): 不用。返回: None。异常: 无。"""
