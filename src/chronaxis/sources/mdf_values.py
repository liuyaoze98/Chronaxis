"""从MDF的整批记录里取数值（MF4-01/A4）。

职责: 按通道的位置、位数与字节序，把一批记录里的一个字段变成numpy数组；把主通道的值换成整数纳秒。总线记录与测量信号共用。
约束: 整数不经过浮点；时间是整数加线性换算时全程用整数算，浮点秒取最近的纳秒。
"""
from decimal import Decimal
from fractions import Fraction

import numpy as np

from ..results.direct_frames import DirectExportUnsupported, float_seconds_ns
from .mdf_blocks import FIXED, MASTER, VIRTUAL_MASTER, MDF4File, MDFChannel, MDFError, MDFGroup, RecordBlock

_ENCODINGS = {6: 'latin-1', 7: 'utf-8', 8: 'utf-16-le', 9: 'utf-16-be'}  # 文字类型的编码。
_SECONDS = {'', 's', 'sec', 'second', 'seconds'}


def raw_numbers(file: MDF4File, block: RecordBlock, id_bytes: int, channel: MDFChannel) -> np.ndarray:
    """取一个数值通道的原始值。

    参数: file (MDF4File): 文件，报错用；block (RecordBlock): 一批记录；id_bytes (int): 记录编号字节数；channel (MDFChannel): 通道。
    返回: uint64、int64或float64数组。异常: MDFError为不是数值类型、位数不对，或通道在记录外面。
    """
    kind, bits, shift = channel.data_type, channel.bit_count, channel.bit_offset
    if kind not in range(6) or not 0 < bits <= 64 or not 0 <= shift < 8 or kind > 3 and (bits not in (16, 32, 64) or shift):
        raise MDFError(file.path, f'channel {channel.name} does not hold plain numbers (data type {kind}, {bits} bits)')
    width = (shift + bits + 7) // 8
    content = file.field(block, id_bytes, channel, width)
    if kind & 1:
        # 高字节在前：倒过来就与低字节在前相同。
        content = content[:, ::-1].copy()
    if kind > 3:
        return content.view(f'<f{width}')[:, 0].astype(np.float64)
    if width in (1, 2, 4, 8) and not shift and bits == 8 * width:
        return content.view(f'<{"i" if kind > 1 else "u"}{width}')[:, 0].astype(np.int64 if kind > 1 else np.uint64)
    padded = np.zeros((len(block), 8), np.uint8)
    padded[:, :min(width, 8)] = content[:, :8]
    values = padded.view('<u8')[:, 0] >> np.uint64(shift)
    if width == 9:
        # 64位以内的字段从字节中间开始时会占到第9个字节。
        values |= content[:, 8].astype(np.uint64) << np.uint64(64 - shift)
    if bits < 64:
        values &= np.uint64((1 << bits) - 1)
        if kind > 1:
            sign = np.uint64(1 << (bits - 1))
            return ((values ^ sign) - sign).view(np.int64)
    return values.view(np.int64) if kind > 1 else values


def raw_texts(file: MDF4File, block: RecordBlock, id_bytes: int, channel: MDFChannel) -> list:
    """取一个定长文字通道的内容，参数同raw_numbers。

    参数: file (MDF4File): 所在的文件；block (RecordBlock): 记录；id_bytes (int): 记录编号的字节数；channel (MDFChannel): 通道。
    返回: 文字列表，去掉结尾的零。异常: MDFError为不是定长文字。同样的字节只解码一次。"""
    if channel.kind != FIXED or channel.data_type not in _ENCODINGS or channel.bit_count % 8 or channel.bit_offset or not channel.bit_count:
        raise MDFError(file.path, f'channel {channel.name} holds text of varying length, which is not supported')
    width = channel.bit_count // 8
    distinct, inverse = np.unique(file.field(block, id_bytes, channel, width).view(f'V{width}')[:, 0], return_inverse=True)
    words = [_word(item.tobytes(), _ENCODINGS[channel.data_type]) for item in distinct]
    return [words[index] for index in inverse.reshape(-1).tolist()]


def _word(data: bytes, encoding: str) -> str:
    """一段定长文字，去掉结尾的零。参数: data (bytes): 字节；encoding (str): 文件写明的编码。返回: str。异常: 无，解不出的字符换成问号方块。
    写明是Latin-1的先按UTF-8试：不少工具写的其实是UTF-8。"""
    if encoding == 'latin-1':
        try:
            return data.split(b'\0', 1)[0].decode('utf-8')
        except UnicodeDecodeError:
            pass
    return data.decode(encoding, 'replace').split('\0', 1)[0]


def invalid_rows(block: RecordBlock, id_bytes: int, group: MDFGroup, channel: MDFChannel) -> 'np.ndarray | None':
    """哪些记录里这个通道标着无效。参数: block (RecordBlock): 记录；id_bytes (int): 记录编号字节数；group (MDFGroup): 所在的组；channel (MDFChannel): 通道。
    返回: 布尔数组，没有失效位时为None。异常: 无。"""
    if channel.flags & 1:
        return np.ones(len(block), bool)
    if channel.invalid_bit is None or channel.invalid_bit >= 8 * group.invalid_bytes:
        return None
    place = id_bytes + group.data_bytes + channel.invalid_bit // 8
    return (block.field(place, 1)[:, 0] >> (channel.invalid_bit % 8) & 1).astype(bool)


class MasterClock:
    """一个通道组的时间：把主通道换成距文件开始时刻的整数纳秒。状态: 只有虚拟主通道（时间按记录序号算）时用到_seen，为已经交出的条数。"""

    def __init__(self, file: MDF4File, group: MDFGroup, id_bytes: int) -> None:
        """找到时间通道与它的换算。参数: file (MDF4File)、group (MDFGroup): 文件与通道组；id_bytes (int): 记录编号字节数。返回: None。
        异常: MDFError为没有时间通道、主通道不是时间、单位不是秒、换算不是线性。"""
        self._file, self._id_bytes, self._seen = file, id_bytes, 0
        found = [item for item in file.channels(group) if item.kind in (MASTER, VIRTUAL_MASTER)]
        where = f'group {group.number}' + (f' ({group.name})' if group.name else '')
        if len(found) != 1 or found[0].sync != 1:
            raise MDFError(file.path, f'{where} has no time channel, so its records have no time')
        self.channel = found[0]
        rule = file.conversion(self.channel.conversion_at)
        unit = (self.channel.unit or (rule.unit if rule else '')).lower()
        if unit not in _SECONDS:
            raise MDFError(file.path, f'the time channel of {where} is in {unit!r}, not in seconds')
        if rule is None or rule.kind == 0:
            offset, factor = 0.0, 1.0
        elif rule.kind == 1 and len(rule.values) >= 2 and all(np.isfinite(rule.values[:2])):
            offset, factor = rule.values[:2]
        else:
            raise MDFError(file.path, f'the time channel of {where} uses a conversion that is not linear')
        self._offset, self._factor = offset, factor
        # 系数按写出来的十进制数理解：1e-09就是恰好1纳秒，不带二进制浮点的尾数。
        self._step, self._base = (Fraction(Decimal(repr(value))) * 10 ** 9 for value in (factor, offset))

    def stamps(self, block: RecordBlock, first: 'int | None' = None) -> np.ndarray:
        """各条记录的时间。参数: block (RecordBlock): 一批；first (int | None): 这批的第一条是第几条，None为接着上一批。返回: 距开始时刻的int64纳秒。异常: MDFError为超出范围。"""
        if self.channel.kind == VIRTUAL_MASTER:
            first = self._seen if first is None else first
            raw = np.arange(first, first + len(block), dtype=np.uint64)
            self._seen = first + len(block)
        else:
            raw = raw_numbers(self._file, block, self._id_bytes, self.channel)
        if not len(raw):
            return np.zeros(0, np.int64)
        if raw.dtype == np.float64:
            seconds = raw if (self._offset, self._factor) == (0.0, 1.0) else raw * self._factor + self._offset
            try:
                return np.where(seconds < 0, -1, 1) * float_seconds_ns(np.abs(seconds))
            except DirectExportUnsupported as error:
                raise MDFError(self._file.path, 'a time value is not a number or is out of range') from error
        low, high = int(raw.min()), int(raw.max())
        step, base = self._step, self._base
        top = max(abs(low), abs(high)) * abs(step.numerator) + abs(base.numerator) * step.denominator + step.denominator
        if base.denominator == 1 and top < 1 << 63:
            value = raw.astype(np.int64) * step.numerator
            if step.denominator > 1:
                value = (2 * value + step.denominator) // (2 * step.denominator) if 2 * top < 1 << 63 else self._slow(raw, step)
            return value + base.numerator
        return self._slow(raw, step, base)

    def _slow(self, raw: np.ndarray, step: Fraction, base: Fraction = Fraction(0)) -> np.ndarray:
        """64位整数装不下中间结果时逐个算。参数: raw (np.ndarray): 原始值；step (Fraction): 每单位的纳秒数；base (Fraction): 起点的纳秒数。返回: int64。异常: MDFError为超出范围。"""
        half = Fraction(1, 2)
        values = [(value * step + base + half).__floor__() for value in raw.tolist()]
        if not -(1 << 63) <= min(values) <= max(values) < 1 << 63:
            raise MDFError(self._file.path, 'a time value is out of range')
        return np.array(values, np.int64)
