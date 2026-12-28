"""MDF 2与MDF 3文件的块结构（MF4-01/C3）。

职责: 把旧版的文件头、数据组、通道组、通道与换算读成与MDF 4相同的描述对象，后面按块取记录、取字段、换算、归并都与MDF 4共用一套。
输入: 一个MDF 2.x或3.x文件（只读）。输出: MDF3File，用法与MDF4File相同。
与MDF 4的差别: 位置是32位；整个文件用同一种字节序，写在文件标识里；数据连续存放、不压缩，长度由记录数算出；没有变长数据与失效位；
    开始时刻是文字的当地日期时间，3.2起另有纳秒值。
依据: 公开的MDF 3资料，字段次序与asammdf、mdfreader的说明互相核对过；没有标准原文，也没有别的工具写的文件核对过。
约束: 没有正常结束的旧版文件不读，报错说明；不支持的写法与损坏的文件报MDFError。
"""
from datetime import datetime, timezone
from pathlib import Path
from struct import Struct

from ..results.budget import ResourceBudget
from .mdf_blocks import FIXED, MASTER, MDF4File, MDFChannel, MDFConversion, MDFDataGroup, MDFError, MDFGroup, MDFSegment, VIRTUAL_MASTER
from .mdf_rules import (EXPONENTIAL, FORMULA, IDENTITY, INTERPOLATED, LINEAR, LOGARITHMIC, NEAREST, POLYNOMIAL, RATIONAL, TEXT_RANGES, TEXTS)

_KINDS = {0: LINEAR, 1: INTERPOLATED, 2: NEAREST, 6: POLYNOMIAL, 7: EXPONENTIAL, 8: LOGARITHMIC, 9: RATIONAL, 10: FORMULA, 11: TEXTS, 12: TEXT_RANGES, 65535: IDENTITY}
# 数据类型→(MDF 4的编号, 字节序：None照文件的、True高字节在前、False低字节在前)。
_TYPES = {0: (0, None), 1: (2, None), 2: (4, None), 3: (4, None), 7: (6, None), 8: (10, None), 9: (0, True), 10: (2, True), 11: (4, True), 12: (4, True),
          13: (0, False), 14: (2, False), 15: (4, False), 16: (4, False)}
_HOUR_NS = 3600 * 10 ** 9


class MDF3File(MDF4File):
    """一个打开的MDF 2或MDF 3文件。字段与MDF4File相同：local_time总是True，start_ns为当地时刻（日期写错时为0，等于没有日期）；
    data_size为各数据组的数据字节数，按数据的位置查。"""

    def __init__(self, path: Path, budget: ResourceBudget, *, pool: object = None, check_cancel: object = None) -> None:
        """打开文件，细节见MDF4File。

        参数: path (Path): 文件；budget (ResourceBudget): 资源预算；pool (object): 用不到，旧版不压缩；check_cancel (object): 取消检查。
        返回: None。异常: MDFError、OSError。"""
        self.data_size, self._order = {}, '<'
        super().__init__(path, budget, pool=pool, check_cancel=check_cancel)

    def _old_block(self, at: int, kind: bytes, layout: str) -> tuple:
        """读一个旧版的块。参数: at (int): 位置；kind (bytes): 两个字母的标识；layout (str): 标识与长度之后的字段布局。返回: (各字段, 块的字节数)。异常: MDFError。"""
        head = Struct(self._order + '2sH')
        mark, size = head.unpack(self._bytes(at, head.size))
        if mark != kind:
            raise MDFError(self.path, f'expected a {kind.decode()} block here, found {mark!r}; the file is damaged or not a valid MDF 3 file', at)
        body = Struct(self._order + layout)
        if size < head.size + body.size or at + size > self.size:
            raise MDFError(self.path, f'the {kind.decode()} block has a wrong length ({size} bytes)', at)
        return body.unpack(self._bytes(at + head.size, body.size)), size

    def _old_text(self, at: int) -> str:
        """读一个TX块的文字。参数: at (int): 位置，0为没有。返回: str。异常: MDFError。"""
        if not at:
            return ''
        _, size = self._old_block(at, b'TX', '')
        return _words(self._bytes(at + 4, size - 4))

    def _old_chain(self, at: int, kind: bytes, layout: str) -> 'object':
        """顺着第一个字段（下一个）走一串同种的块。参数: at (int): 第一个的位置；kind (bytes): 块的标识；
            layout (str): 标识与长度之后的字段布局；后两项见_old_block。
        返回: 迭代器，每项(位置, 各字段, 块的字节数)。异常: MDFError为绕成了圈或块不对。"""
        seen = set()
        while at:
            if at in seen:
                raise MDFError(self.path, f'the {kind.decode()} blocks link back to each other', at)
            seen.add(at)
            fields, size = self._old_block(at, kind, layout)
            yield at, fields, size
            at = fields[0]

    def _read_identification(self) -> None:
        """读文件标识，定下字节序。参数: 无。返回: None。异常: MDFError为不是MDF 2或3、没有正常结束。"""
        if self.size < 64:
            raise MDFError(self.path, 'not an MDF file (too short)')
        mark, _, program = Struct('<8s8s8s').unpack(self._bytes(0, 24))
        self._order = '>' if any(self._bytes(24, 2)) else '<'
        self.version = Struct(self._order + 'H').unpack(self._bytes(28, 2))[0]
        if mark == b'UnFinMF ':
            raise MDFError(self.path, 'this MDF 3 file was not closed properly, which is only supported for MDF 4; open it once in the tool that recorded it and save it again')
        if mark != b'MDF     ' or not 200 <= self.version < 400:
            raise MDFError(self.path, 'not an MDF 2 or MDF 3 file')
        self.program, self.unfinished, self.open_steps = _words(program), False, 0

    def _read_header(self) -> None:
        """读文件头与开始时刻。参数: 无。返回: None。异常: MDFError。"""
        (self._first_data_group, _, _, _, day, clock), size = self._old_block(64, b'HD', '3IH10s8s')
        self.start_ns = _local_start(day, clock)
        self.zone_minutes = self.daylight_minutes = 0
        self.local_time, self.offsets_known = True, False
        if self.start_ns and self.version >= 320 and size >= 172:
            stamp = Struct(self._order + 'Q').unpack(self._bytes(64 + 164, 8))[0]
            # 纳秒值与文字时间差整数个小时（时差与夏令时，各家写法不一）时，只取它的秒以下的部分，不猜它按哪个时区写。
            if stamp and (stamp - stamp % 10 ** 9 - self.start_ns) % _HOUR_NS == 0 and abs(stamp - self.start_ns) < 15 * _HOUR_NS:
                self.start_ns += stamp % 10 ** 9

    def _read_data_groups(self) -> 'object':
        """依次读数据组与其中的通道组。参数: 无。返回: MDFDataGroup的迭代器。异常: MDFError。"""
        index = 0
        for at, (_, first, _, data_at, count, id_bytes), _ in self._old_chain(self._first_data_group, b'DG', '4I2H'):
            if id_bytes > 2:
                raise MDFError(self.path, f'{id_bytes} record IDs per record are not valid', at)
            groups, total = [], 0
            for address, (_, channels_at, comment, record_id, _, size, cycles), _ in self._old_chain(first, b'CG', '3I3HI'):
                # 记录编号写两遍时，第二遍跟在记录后面，当作记录的最后一个字节。
                size += id_bytes == 2
                groups.append(MDFGroup(index, address, self._old_text(comment), None, record_id, cycles, 0, size, 0, channels_at))
                total += cycles * (size + min(id_bytes, 1))
                index += 1
            if data_at and data_at + total > self.size:
                raise MDFError(self.path, f'the file declares {total} bytes of data here, but ends before that', data_at)
            self.data_size[data_at] = total
            yield MDFDataGroup(at, min(id_bytes, 1), data_at, tuple(groups))

    def _read_channels(self, at: int, depth: int) -> tuple:
        """读一串通道。参数: at (int): 第一个通道的位置；depth (int): 旧版没有下级通道，不用。返回: MDFChannel元组。异常: MDFError。"""
        result = []
        for place, fields, size in self._old_chain(at, b'CN', '5IH32s128s4H'):
            _, conversion_at, _, _, _, kind, short, _, start, bits, data_type, _ = fields
            name, extra = _words(short), 0
            if size >= 222:
                name = self._old_text(Struct(self._order + 'I').unpack(self._bytes(place + 218, 4))[0]) or name
            if size >= 228:
                extra = Struct(self._order + 'H').unpack(self._bytes(place + 226, 2))[0]
            kind_4, high_first = _TYPES.get(data_type, (99, False))
            if kind_4 < 6:
                # MDF 4里数值类型的奇数编号是高字节在前。
                kind_4 += self._order == '>' if high_first is None else high_first
            master = kind == 1
            kind = (MASTER if bits else VIRTUAL_MASTER) if master else FIXED
            unit = self._unit(conversion_at)
            result.append(MDFChannel(name, unit, kind, int(master), kind_4, extra + start // 8, start % 8, bits, 0, None, conversion_at, 0))
        return tuple(result)

    def _unit(self, at: int) -> str:
        """换算块里的单位。参数: at (int): 换算块的位置，0为没有。返回: str。异常: MDFError。"""
        return '' if not at else _words(self._old_block(at, b'CC', 'H2d20s2H')[0][3])

    def conversion(self, at: int) -> 'MDFConversion | None':
        """读换算块，换成与MDF 4相同的写法；文字表的文字直接放在refs里。参数: at (int): 位置，0为没有。返回: MDFConversion或None。异常: MDFError。"""
        if not at:
            return None
        (_, _, _, unit, code, count), size = self._old_block(at, b'CC', 'H2d20s2H')
        kind, start, room = _KINDS.get(code), at + 46, size - 46
        if kind is None:
            raise MDFError(self.path, f'conversion type {code} is not known', at)
        if kind in (IDENTITY, FORMULA):
            return MDFConversion(kind, (), _words(unit), ())
        row = {INTERPOLATED: '2d', NEAREST: '2d', TEXTS: 'd32s', TEXT_RANGES: '2dI'}.get(kind)
        if row is None:
            count = {LINEAR: 2, RATIONAL: 6, POLYNOMIAL: 6}.get(kind, 7)
            row = 'd'
        layout = Struct(self._order + row)
        if count * layout.size > room:
            raise MDFError(self.path, 'the CC block is too short', at)
        rows = [layout.unpack(self._bytes(start + index * layout.size, layout.size)) for index in range(count)]
        if kind == TEXTS:
            return MDFConversion(kind, tuple(value for value, _ in rows), _words(unit), tuple(_words(text) for _, text in rows))
        if kind == TEXT_RANGES:
            # 第一项的上下限不用，它的文字给表以外的值。
            texts = [self._old_text(link) for _, _, link in rows]
            return MDFConversion(kind, tuple(value for low, high, _ in rows[1:] for value in (low, high)), _words(unit), tuple(texts[1:] + texts[:1]))
        return MDFConversion(kind, tuple(value for item in rows for value in item), _words(unit), ())

    def reference(self, ref: object) -> 'str | None':
        """文字表的一项。参数: ref (object): conversion给出的refs中的一项，已经是文字。返回: 文字，空的为None。异常: 无。"""
        return ref or None

    def segments(self, at: int, kind: bytes = b'DT') -> 'object':
        """数据连续存放，只有一段。参数: at (int): 数据的位置，0为没有；kind (bytes): 旧版只有记录，不用。返回: MDFSegment的迭代器。异常: 无。"""
        size = self.data_size.get(at, 0)
        if at and size:
            yield MDFSegment(at, size, size)


def _words(data: bytes) -> str:
    """定长文字字段。参数: data (bytes): 字节，以零结尾。返回: 去掉首尾空白的文字；先按UTF-8读，不合时按Latin-1（标准规定的编码）。异常: 无。"""
    data = data.split(b'\0', 1)[0]
    try:
        return data.decode('utf-8').strip()
    except UnicodeDecodeError:
        return data.decode('latin-1').strip()


def _local_start(day: bytes, clock: bytes) -> int:
    """文字的开始日期与时间。参数: day (bytes): “日:月:年”；clock (bytes): “时:分:秒”。返回: 从1970-01-01当地零点起的纳秒；写得不对时为0。异常: 无。"""
    try:
        d, m, y = (int(item) for item in _words(day).replace('.', ':').split(':'))
        h, minute, second = (int(item) for item in _words(clock).split(':'))
        moment = datetime(y, m, d, h, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return 0
    return max(int((moment - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds()), 0) * 10 ** 9


def open_mdf(path: Path, budget: ResourceBudget, *, pool: object = None, check_cancel: object = None) -> MDF4File:
    """打开任一版本的MDF文件，版本看文件标识，不看扩展名。

    参数: path (Path): 文件；budget (ResourceBudget): 资源预算；pool (object): 解压用的线程池；check_cancel (object): 取消检查；细节见MDF4File。
    返回: MDF4File或MDF3File。异常: MDFError、OSError。"""
    with Path(path).open('rb') as stream:
        head = stream.read(32)
    # 主版本号是标识里“3.30”这类文字的第一个字符；旧文件的版本号字段字节序不定，文字最可靠。
    old = head[:8] in (b'MDF     ', b'UnFinMF ') and head[8:9] in (b'2', b'3')
    return (MDF3File if old else MDF4File)(path, budget, pool=pool, check_cancel=check_cancel)
