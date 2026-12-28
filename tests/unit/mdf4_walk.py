"""按MDF 4的块结构逐个字节读文件的参考读法，只用标准库，不用被测代码（MF4-01/B1）。

2026-12-22 | [school] liuyaoze。
用途: 核对写出的文件：每个块的标记、长度、链接都要对得上，文件里没有不属于任何块的字节；记录、通道、换算按标准逐条取。
限制: 只读每组单独存放的定长记录；值按整字节小端取。慢，只用在小文件上。
"""
from fractions import Fraction
import struct
import zlib


class Walk:
    """一个文件的全部块。状态: data为内容；used为走到过的块{位置: 长度}；groups为各数据组的内容，见group；start为开始时刻纳秒；zone为(时差分钟, 夏令时分钟, 时间标志)。"""

    def __init__(self, data: bytes) -> None:
        """参数: data (bytes): 文件内容。返回: None。异常: AssertionError为结构不对。"""
        self.data, self.used = data, {}
        name, version, _, number, flags, custom = struct.unpack_from('<8s8s8s4xH30xHH', data)
        assert (name, version, number, flags, custom) == (b'MDF     ', b'4.10    ', 410, 0, 0), (name, version, number, flags, custom)
        links, body = self.block(64, b'HD')
        self.start, zone, daylight, time_flags, _, _, _, _ = struct.unpack('<QhhBBBxdd', body)
        self.zone = zone, daylight, time_flags
        after, note = self.block(links[1], b'FH')[0]
        assert after == 0 and b'<TX>' in self.block(note, b'MD')[1]
        self.groups, at = [], links[0]
        while at:
            (at, group, data_at, _), body = self.block(at, b'DG')
            assert body[0] == 0
            self.groups.append(self.group(group, data_at))
        # 从头到尾，除了补齐到8的倍数的零字节，每个字节都属于某一个块。
        end = 64
        for start in sorted(self.used):
            assert start == end, (start, end)
            size = self.used[start]
            end = start + size + -size % 8
            assert not any(data[start + size:end])
        assert end == len(data), (end, len(data))

    def block(self, at: int, tag: bytes) -> tuple:
        """取一个块。参数: at (int): 位置；tag (bytes): 应当是哪种块。返回: (各链接, 数据部分)。异常: AssertionError。"""
        mark, found, size, count = struct.unpack_from('<2s2s4xQQ', self.data, at)
        assert (mark, found) == (b'##', tag) and at % 8 == 0 and at + size <= len(self.data), (at, mark, found, size)
        self.used[at] = size
        return struct.unpack_from(f'<{count}Q', self.data, at + 24), self.data[at + 24 + 8 * count:at + size]

    def text(self, at: int) -> str:
        """取一段文字。参数: at (int): 位置，0为没有。返回: str。异常: AssertionError为没有以零结尾。"""
        if not at:
            return ''
        body = self.block(at, b'TX')[1]
        assert body.endswith(b'\0')
        return body.rstrip(b'\0').decode('utf-8')

    def group(self, at: int, data_at: int) -> dict:
        """读一组。参数: at (int): 通道组的位置；data_at (int): 数据的位置。返回: dict：name、flags、source（总线类型或None）、comment、count、spare（每条记录末尾有几个失效位字节）、channels（见channel）、records（各条记录的bytes，含失效位）。异常: AssertionError。"""
        (after, first, name, source, _, comment), body = self.block(at, b'CG')
        record_id, count, flags, separator, size, invalid = struct.unpack('<QQHH4xII', body)
        assert (after, record_id) == (0, 0)
        size += invalid
        raw = self.records(data_at, size)
        assert len(raw) == count * size
        found = dict(name=self.text(name), flags=flags, comment=self.text(comment), count=count, spare=invalid, source=None, channels={}, records=[raw[k:k + size] for k in range(0, len(raw), size)])
        if source:
            (path, _, _), body = self.block(source, b'SI')
            found['source'] = (body[0], body[1], self.text(path))
        self.channels(first, found['channels'])
        return found

    def records(self, at: int, size: int) -> bytes:
        """把一组的数据块按先后接起来，压缩、转置的还原。参数: at (int): 位置；size (int): 一条记录的字节数。返回: 全部记录。异常: AssertionError。"""
        (listed,), body = self.block(at, b'HL')
        assert struct.unpack('<HB5x', body) == (1, 1)
        links, body = self.block(listed, b'DL')
        flags, count, equal = struct.unpack('<B3xIQ', body)
        assert (links[0], flags, count) == (0, 1, len(links) - 1)
        out = b''
        for index, link in enumerate(links[1:]):
            _, body = self.block(link, b'DZ')
            kind, packing, width, full, packed = struct.unpack_from('<2sBxIQQ', body)
            assert (kind, packing, width, packed) == (b'DT', 1, size, len(body) - 24) and full <= 4 << 20
            assert full == equal if index < count - 1 else 0 < full <= equal
            plain, rows = zlib.decompress(body[24:]), full // size
            assert len(plain) == full == rows * size
            out += b''.join(bytes(plain[column * rows + row] for column in range(size)) for row in range(rows))
        return out

    def channels(self, at: int, found: dict, parent: 'tuple | None' = None) -> None:
        """读一串通道与它们的下级。参数: at (int): 第一个；found (dict): 按名字放进去；parent (tuple | None): 上级的(起点, 终点)字节。返回: None。异常: AssertionError。"""
        while at:
            (at, part, name, _, conversion, signal, unit, comment), body = self.block(at, b'CN')
            kind, sync, data_type, bit, place, bits, flags, gap, _, _, _ = struct.unpack_from('<BBBBIIIIBBH', body)
            assert (bit, bits % 8, signal) == (0, 0, 0)
            assert parent is None or parent[0] <= place and place + bits // 8 <= parent[1]
            label = self.text(name)
            assert label not in found
            found[label] = dict(kind=kind, sync=sync, type=data_type, at=place, size=bits // 8, flags=flags, gap=gap if flags & 2 else None, unit=self.text(unit), comment=self.text(comment), rule=self.conversion(conversion))
            self.channels(part, found, (place, place + bits // 8))

    def conversion(self, at: int) -> 'tuple | None':
        """读换算。参数: at (int): 位置，0为没有。返回: None；('linear', 偏移, 系数)；('text', {数: 文字})，表以外的数另有换算时再加上那个换算。异常: AssertionError为别的种类。"""
        if not at:
            return None
        links, body = self.block(at, b'CC')
        kind, _, _, references, count = struct.unpack_from('<BBHHH', body)
        values = struct.unpack_from(f'<{count}d', body, 24)
        assert len(links) == 4 + references and len(body) == 24 + 8 * count
        if kind == 1:
            return 'linear', *values
        assert kind == 7 and references == count + 1
        table = {value: self.text(link) for value, link in zip(values, links[4:])}
        return ('text', table, self.conversion(links[-1])) if links[-1] else ('text', table)


def missing(group: dict, name: str, row: int) -> bool:
    """一条记录里一个通道是不是标着没有值。参数: 见raw_value。返回: bool。异常: KeyError。"""
    gap = group['channels'][name]['gap']
    return gap is not None and bool(group['records'][row][-group['spare'] + gap // 8] >> gap % 8 & 1)


def raw_value(group: dict, name: str, row: int) -> object:
    """取一条记录里一个通道的原始值。参数: group (dict): Walk.groups的一项；name (str): 通道；row (int): 第几条。返回: int、float、str或bytes。异常: KeyError。"""
    channel = group['channels'][name]
    data = group['records'][row][channel['at']:channel['at'] + channel['size']]
    if channel['type'] in (0, 2):
        return int.from_bytes(data, 'little', signed=channel['type'] == 2)
    if channel['type'] == 4:
        return struct.unpack('<d' if len(data) == 8 else '<f', data)[0]
    return data.rstrip(b'\0').decode('utf-8') if channel['type'] == 7 else data


def stamp_ns(group: dict, name: str, row: int) -> Fraction:
    """一条记录的时间，纳秒，精确分数；系数按写出来的十进制理解。参数: group (dict)、name (str): 时间通道、row (int): 见raw_value。返回: Fraction。异常: AssertionError。"""
    kind, offset, factor = group['channels'][name]['rule']
    assert kind == 'linear' and offset == 0
    return raw_value(group, name, row) * Fraction(repr(factor)) * 10 ** 9
