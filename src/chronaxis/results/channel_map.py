"""报文文件转换时给某个文件的报文改通道号（CHANNEL-MERGE-01，BL-10）。

2026-12-16 | [school] liuyaoze。用户要求：同一事件的几个通道分别录成了不同的文件（例如两台记录仪各录一路，都记成通道1），
合成一个文件时要能把其中一份改记成别的通道，否则合并后两路分不开。

写法:
    整份改号——这个文件的报文全部改记为一个通道：命令行`--channel-map B.blf=2`，转换配置文件项`{path: B.blf, channel_map: 2}`，
        Python `channel_map={'B.blf': 2}`。文件里出现第二个通道时报错（不把两路并成一路）。
    逐通道改号——文件有几个通道时逐个写：`--channel-map B.blf:1=3`，配置`channel_map: {"1": 3, "2": 4}`，
        Python `{'B.blf': {1: 3, 2: 4}}`；没写的通道不变。
    通道号从1起，与inspect的“通道1”、按通道筛选的--channel一致。新通道号为1至255（BLF的64字节CAN FD对象只用1个字节记通道）。
做法:
    直接导出（results.direct_frame_export）读每个文件的每一批帧时，先用ChannelState.apply按本文件的改号换掉帧字段里的通道，
    之后的筛选、归并与写出都只看新通道号；同格式照抄原行或原对象时，写出前由rewrite_asc_lines、rewrite_blf_objects
    把行里的通道数字或对象里的通道字段换成新值（row_channels给出每帧的新通道）。
    ChannelState同时记下本文件读到的原通道与改号后的通道：转换结束时据此判断写了没用上的改号、交叠文件是否同时录制的不同通道。
本模块不读写文件。
"""

from dataclasses import dataclass, replace
import re

import numpy as np

from .direct_frames import FrameColumns, KIND_REMOTE

NEW_CHANNEL_MAX = 255  # 新通道号的上限：BLF的64字节CAN FD对象（类型101）只用1个字节记通道。
OLD_CHANNEL_MAX = 65536  # 原通道号的上限：与ASC读取接受的范围相同。
_OPTION = re.compile(r'^(?P<file>.+?)(?::(?P<old>\d+))?=(?P<new>\d+)$')  # 命令行写法“文件=新号”或“文件:原号=新号”。


@dataclass(frozen=True)
class ChannelMap:
    """一个文件的通道改号。

    whole为整份改记的通道号（int），逐通道改号时为None；pairs为((原通道, 新通道), ...)，按原通道从小到大，整份改号时为空；
    label为用户的写法（报错与记录里引用，例如'--channel-map B.blf=2'或'$.sources[0].paths[1].channel_map'）。
    不变量: whole与pairs恰有一个有内容；通道号都是正整数，新通道号不超过NEW_CHANNEL_MAX。
    """

    whole: 'int | None'  # 整份改记的通道号；逐通道改号时为None。
    pairs: tuple  # ((原通道, 新通道), ...)；整份改号时为空元组。
    label: str  # 用户的写法，报错与转换记录引用。

    def words(self) -> str:
        """写成转换记录里的英文说明。参数: 无。返回: 例如'all frames -> channel 2'或'channel 1 -> 3, channel 2 -> 4'。异常: 无。"""
        if self.whole is not None:
            return f'all frames -> channel {self.whole}'
        return ', '.join(f'channel {old} -> {new}' for old, new in self.pairs)

    def to_record(self) -> 'int | dict':
        """写成转换记录（JSON）里的值，与配置写法相同。参数: 无。返回: int（整份改号）或{'原通道': 新通道}。异常: 无。"""
        return self.whole if self.whole is not None else {str(old): new for old, new in self.pairs}


def _number(value: 'int | str', where: str, upper: int, what: str) -> int:
    """读一个通道号。

    参数: value (int | str): 整数；原通道（what为'old'）另可写只含数字的文字（配置里映射的键都是文字）；
        where (str): 报错位置；upper (int): 上限（含）；what (str): 'new'或'old'。
    返回: int。异常: ValueError为不是正整数或超出1至upper（报错文字以where开头，英文）。
    """
    # bool是int的子类，配置里的true不能当通道1；新通道写成文字"2"时不猜，按写错报出。
    if what == 'old' and type(value) is str and value.isdigit():
        value = int(value)
    if type(value) is not int or not 1 <= value <= upper:
        raise ValueError(f'{where}: the {what} channel must be a whole number from 1 to {upper}, not {value!r}')
    return value


def channel_map_from_value(value: 'int | dict', where: str, label: str) -> ChannelMap:
    """读配置文件项或Python参数里的一个改号。

    参数:
        value (int | dict): 整数为整份改号；dict为逐通道改号{原通道: 新通道}（键可以是整数或数字文字）。
        where (str): 报错位置，例如'$.sources[0].paths[1].channel_map'。
        label (str): 记在ChannelMap里的写法，报错与记录里引用。
    返回: ChannelMap。异常: ValueError为写法不对（英文，以where开头）。
    """
    if type(value) is dict:
        if not value:
            raise ValueError(f'{where}: write at least one channel, for example {{"1": 2}}')
        pairs = {}
        for old, new in value.items():
            # 原通道写成键：配置里是文字"1"，Python里可以是整数1；新通道是值。
            pairs[_number(old, where, OLD_CHANNEL_MAX, 'old')] = _number(new, f'{where}.{old}', NEW_CHANNEL_MAX, 'new')
        return ChannelMap(None, tuple(sorted(pairs.items())), label)
    return ChannelMap(_number(value, where, NEW_CHANNEL_MAX, 'new'), (), label)


def parse_channel_map_option(text: str, where: str) -> tuple:
    """读命令行的一个--channel-map。

    参数:
        text (str): “文件=新号”或“文件:原号=新号”，文件可以是文件名、路径或带*、?的通配符。
        where (str): 报错位置，例如'--channel-map'。
    返回: (文件写法str, 原通道int或None, 新通道int)。异常: ValueError为写法不对（英文，以where开头）。
    """
    match = _OPTION.match(text.strip()) if type(text) is str else None
    if match is None:
        raise ValueError(f'{where}: write FILE=CHANNEL (for example B.blf=2) or FILE:OLD=NEW (for example B.blf:1=3), not {text!r}')
    old = match.group('old')
    # 命令行的数字都是文字，正则已保证只含数字，换成整数再核对范围。
    return (match.group('file'), None if old is None else _number(old, where, OLD_CHANNEL_MAX, 'old'),
            _number(int(match.group('new')), where, NEW_CHANNEL_MAX, 'new'))


def row_channels(kind: np.ndarray, columns: FrameColumns) -> np.ndarray:
    """给出一批帧每帧的通道号（从1起）。

    参数:
        kind (np.ndarray): 一批帧的帧型（KIND_*，uint8）。
        columns (FrameColumns): 这批帧的字段，错误帧、CAN FD帧在special里放原帧。
    返回: int64数组，长度与kind相同；原帧没有整数通道时为-1。异常: 无。
    做法: 经典数据帧与远程帧直接取channel列；逐帧处理的帧（帧型大于远程帧）从原帧取通道（原帧通道从0起，加1）。
    """
    channel = columns.channel.astype(np.int64)
    if columns.special is not None:
        for row in np.flatnonzero(kind > KIND_REMOTE):
            frame = columns.special[row]
            if frame is not None:
                channel[row] = frame.channel + 1 if type(frame.channel) is int else -1
    return channel


class ChannelState:
    """一个文件在一次导出里的通道情况。

    mapping为本文件的改号（ChannelMap）或None（只记通道、不改号）；name为文件名（报错用）。
    original为读到的原通道号集合，mapped为改号后的通道号集合（没有改号时与original相同）；都只增不减。
    """

    __slots__ = ('mapping', 'name', 'original', 'mapped')

    def __init__(self, mapping: 'ChannelMap | None', name: str) -> None:
        """保存改号与文件名。

        参数:
            mapping (ChannelMap | None): 本文件的改号；None表示只记下通道、不改号。
            name (str): 文件名，报错时引用。
        返回: None。异常: 无。
        """
        self.mapping, self.name = mapping, name
        self.original, self.mapped = set(), set()

    def apply(self, kind: np.ndarray, columns: FrameColumns) -> FrameColumns:
        """记下一批帧的通道，有改号时换成新通道。

        参数:
            kind (np.ndarray): 这一批帧的帧型（KIND_*）。
            columns (FrameColumns): 这一批的帧字段（不修改）。
        返回: 新的FrameColumns（没有改号或通道都没变时返回原对象）。
        异常: ValueError为整份改号的文件里读到第二个通道（英文，说明怎么逐通道写）。
        """
        channel = row_channels(kind, columns)
        found = set(np.unique(channel).tolist()) - {-1}
        self.original |= found
        mapping = self.mapping
        if mapping is None:
            self.mapped |= found
            return columns
        if mapping.whole is not None:
            # 整份改号只适用于只有一个通道的文件：把两路并成一路以后就分不开了。
            if len(self.original) > 1:
                seen = ' and '.join(str(item) for item in sorted(self.original))
                raise ValueError(f'{mapping.label} would put channels {seen} of {self.name} on one channel. Write one mapping per '
                                 f'channel, for example --channel-map {self.name}:1=3 --channel-map {self.name}:2=4 '
                                 '(in a conversion file: channel_map: {"1": 3, "2": 4})')
            new = np.where(channel >= 1, mapping.whole, channel)
        else:
            new = channel.copy()
            for old, target in mapping.pairs:
                new[channel == old] = target
        self.mapped |= set(np.unique(new).tolist()) - {-1}
        changed = new != channel
        if not changed.any():
            return columns
        # 经典帧换channel列；逐帧处理的帧换原帧里的通道（原帧通道从0起）。
        special = columns.special
        if special is not None:
            rows = np.flatnonzero(changed & (kind > KIND_REMOTE))
            if rows.size:
                special = special.copy()
                for row in rows.tolist():
                    special[row] = replace(special[row], channel=int(new[row]) - 1)
        plain = np.where(changed & (kind <= KIND_REMOTE), new, columns.channel.astype(np.int64)).astype(np.uint32)
        return FrameColumns(plain, columns.identifier, columns.flags, columns.dlc, columns.data, special)

    def unused(self) -> list:
        """写了却没用上的逐通道改号（文件里没有那个原通道）。参数: 无。返回: [(原通道, 新通道)]。异常: 无。"""
        if self.mapping is None:
            return []
        return [(old, new) for old, new in self.mapping.pairs if old not in self.original]
