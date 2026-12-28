"""按报文ID与通道筛选要写出的报文（CAN-TOOLS-01/C1，BL-03）。

2026-12-15 | [school] liuyaoze。用户要求报文文件转换与分析配置的报文导出都能按ID或通道只写出一部分报文。

写法: ids只保留这些ID，exclude_ids去掉这些ID，channels只保留这些通道；三项都可省，至少写一项。
    ID写一个数（十六进制写0x开头，例如0x1E5；否则按十进制，例如485）或一个范围“0x100-0x1FF”（两端都含）；
    配置里也可以直接写整数。通道从1起，与配置的dbc_by_channel、inspect的“通道1”一致。
规则: ID按数值比较，标准帧与扩展帧数值相同时都算（用户2026-12-15确认）；写了ids又写exclude_ids时先选后去。
    错误帧没有ID：写了ids时不保留；只写exclude_ids或channels时按通道决定。远程帧与CAN FD帧按ID与通道筛选。
做法: 直接导出（results.direct_frame_export）每读一批帧，用FrameFilter.mask按帧字段算出数组掩码，去掉不要的帧后再归并、
    截取与写出；逐帧导出（results.frame_exports）用FrameFilter.accepts逐帧判断。两条路径的结果相同。
    不要的帧不写出、不计帧数；同格式照抄原行、原对象的写法不变。
FilterSeen在筛选的同时记下文件里出现过的ID与通道，只在筛选后一帧都没有时用来报错，提示文件里实际有哪些。
本模块不读写文件。
"""

from dataclasses import dataclass

import numpy as np

from .direct_frames import EXTENDED_BIT

_MAX_ID = 0x1FFFFFFF  # 扩展帧ID的最大值（29位）；标准帧ID不超过0x7FF。
_LISTED = 20  # 报错时最多列出的ID个数。
_HINT = 'write an ID as 0x1E5 (hex, starting with 0x) or 485 (decimal), and a range as 0x100-0x1FF (both ends included)'


def _id_text(value: int) -> str:
    """把ID写成十六进制文字。参数: value (int): 报文ID。返回: 例如'0x1E5'。异常: 无。"""
    return f'0x{value:X}'


def _single_id(text: str, where: str) -> int:
    """读一个ID的文字。

    参数: text (str): 去掉首尾空白的文字，例如'0x1E5'或'485'；where (str): 报错位置。
    返回: int。异常: ValueError为写法看不懂或超出0到0x1FFFFFFF（报错文字以where开头）。
    """
    try:
        # 0x开头按十六进制；只有数字按十进制。不按“含字母就是十六进制”去猜，免得1E5这类写法被误读。
        if text[:2].lower() == '0x':
            value = int(text[2:], 16)
        elif text.isdigit():
            value = int(text, 10)
        else:
            raise ValueError
    except ValueError:
        raise ValueError(f'{where}: cannot read "{text}"; {_HINT}') from None
    if not 0 <= value <= _MAX_ID:
        raise ValueError(f'{where}: {text} is outside the frame ID range 0 to 0x1FFFFFFF')
    return value


def parse_id_ranges(values: 'list | tuple', where: str) -> tuple:
    """读一组ID或ID范围。

    参数:
        values (list | tuple): 每项是整数、ID文字（'0x1E5'、'485'）或范围文字（'0x100-0x1FF'）。
        where (str): 报错位置，例如'--id'或'$.outputs.can_frames.filter.ids'。
    返回: ((下限, 上限), ...)的元组，两端都含；单个ID的上下限相同。次序与写法相同。
    异常: ValueError为某项不是整数或文字、写法看不懂、超出范围，或范围下限大于上限（报错文字以位置开头）。
    """
    result = []
    for index, value in enumerate(values):
        place = f'{where}[{index}]'
        # 布尔值也是int的子类，true/false不是ID，单独拒绝。
        if type(value) is int:
            if not 0 <= value <= _MAX_ID:
                raise ValueError(f'{place}: {value} is outside the frame ID range 0 to 0x1FFFFFFF')
            result.append((value, value))
            continue
        if type(value) is not str or not value.strip():
            raise ValueError(f'{place}: must be an ID number or text; {_HINT}')
        text = value.strip()
        # 范围的“-”在两个数之间；首字符的“-”不是范围（负数ID本来就不合法，交给单个ID报错）。
        low, sign, high = text[1:].partition('-')
        if sign:
            low = _single_id((text[0] + low).strip(), place)
            high = _single_id(high.strip(), place)
            if low > high:
                raise ValueError(f'{place}: range {text} has its low end above its high end')
            result.append((low, high))
        else:
            single = _single_id(text, place)
            result.append((single, single))
    return tuple(result)


def parse_channels(values: 'list | tuple', where: str) -> tuple:
    """读一组通道号。

    参数: values (list | tuple): 每项是正整数，或只有数字的文字（命令行）；where (str): 报错位置。
    返回: 去重后按写法先后排列的通道号元组。异常: ValueError为不是正整数（报错文字以位置开头）。
    """
    result = []
    for index, value in enumerate(values):
        # 命令行给的是文字，配置里是整数；两者都只接受从1起的整数，布尔值不算。
        number = int(value) if type(value) is str and value.strip().isdigit() else value
        if type(number) is not int or number < 1:
            raise ValueError(f'{where}[{index}]: a channel must be an integer from 1, for example 1')
        if number not in result:
            result.append(number)
    return tuple(result)


def _within(identifier: np.ndarray, ranges: tuple) -> np.ndarray:
    """判断各ID是否落在任一范围内。

    参数: identifier (np.ndarray): int64的ID数组（已去掉扩展帧标志）；ranges (tuple): ((下限, 上限), ...)。
    返回: 与identifier等长的bool数组。异常: 无。
    做法: 单个ID合在一起用一次isin；真正的范围逐个比较上下限（范围通常只有几个）。
    """
    singles = np.array([low for low, high in ranges if low == high], dtype=np.int64)
    result = np.isin(identifier, singles) if singles.size else np.zeros(identifier.size, dtype=bool)
    for low, high in ranges:
        if low != high:
            result |= (identifier >= low) & (identifier <= high)
    return result


class FilterSeen:
    """筛选时顺带记下文件里出现过的报文ID与通道（不论是否保留），供“筛选后一帧都没有”的报错使用。

    状态: standard为长2048的bool数组，标准帧ID出现过的位置为True；extended为出现过的扩展帧ID集合；
    channels为出现过的通道集合。只增不减；内存与不同ID的个数成正比，与帧数无关。
    before为各时间段里筛选前的帧数（HTML-REPORT-01），与ranges一一对应；没给ranges时为空列表，不数。
    """

    def __init__(self, ranges: tuple = ()) -> None:
        """建立空记录。参数: ranges (tuple): 要数筛选前帧数的各段((起点或None, 终点或None), ...)，纳秒，含起点、不含终点，None表示那一端不限；
        空元组表示不数。返回: None。异常: 无。"""
        self.standard = np.zeros(2048, dtype=bool)
        self.extended = set()
        self.channels = set()
        self.ranges = ranges
        self.before = [0] * len(ranges)

    def count(self, times: np.ndarray) -> None:
        """把一批帧（筛选之前的）计入各时间段的帧数。

        参数: times (np.ndarray): 各帧判断范围用的时间，int64纳秒，不减。返回: None。异常: 无。
        """
        for index, (lower, upper) in enumerate(self.ranges):
            start = 0 if lower is None else int(np.searchsorted(times, lower))
            stop = times.size if upper is None else int(np.searchsorted(times, upper))
            self.before[index] += max(0, stop - start)

    def note(self, identifier: np.ndarray, extended: np.ndarray, channel: np.ndarray, error: np.ndarray) -> None:
        """记下一批帧的ID与通道。

        参数: identifier (np.ndarray): int64的ID（已去掉扩展帧标志）；extended (np.ndarray): bool，是否扩展帧；
            channel (np.ndarray): int64的通道（从1起，未知为-1）；error (np.ndarray): bool，是否错误帧（没有ID，不记ID）。
        返回: None。异常: 无。
        """
        has_id = ~error
        standard = identifier[has_id & ~extended]
        # 标准帧ID不超过0x7FF；个别文件写出更大的标准帧ID时也照记，放进集合。
        inside = standard < self.standard.size
        self.standard[standard[inside]] = True
        self.extended.update(int(value) for value in np.unique(standard[~inside]))
        self.extended.update(int(value) for value in np.unique(identifier[has_id & extended]))
        self.channels.update(int(value) for value in np.unique(channel) if value >= 1)

    def describe(self) -> str:
        """写成一句说明。参数: 无。返回: 例如“文件里的报文ID：0x100、0x1E5（共2个）；通道：1、2”。异常: 无。"""
        identifiers = sorted(set(np.flatnonzero(self.standard).tolist()) | self.extended)
        listed = ', '.join(_id_text(value) for value in identifiers[:_LISTED])
        more = f' and more ({len(identifiers)} in all; chronaxis inspect lists them all)' if len(identifiers) > _LISTED else f' ({len(identifiers)} in all)'
        channels = ', '.join(str(value) for value in sorted(self.channels)) or 'none'
        if not identifiers:
            return f'No frames with an ID in the files; channels: {channels}'
        return f'Frame IDs in the files: {listed}{more}; channels: {channels}'


@dataclass(frozen=True)
class FrameFilter:
    """一组筛选条件（不可变）。

    ids为只保留的ID范围，exclude_ids为去掉的ID范围，均为((下限, 上限), ...)且两端都含，空元组表示不按这一项筛选；
    channels为只保留的通道（从1起），空元组表示不按通道筛选。三项不能都空。
    """

    ids: tuple = ()  # 只保留的ID范围((下限, 上限), ...)，两端都含；空表示不按ID选。
    exclude_ids: tuple = ()  # 去掉的ID范围，写法同ids；空表示不去掉。
    channels: tuple = ()  # 只保留的通道（从1起）；空表示不按通道选。

    def __post_init__(self) -> None:
        """核对各项。参数: 无。返回: None。异常: TypeError、ValueError为形状不对、超出范围或三项都空。"""
        for ranges in (self.ids, self.exclude_ids):
            if type(ranges) is not tuple or any(type(pair) is not tuple or len(pair) != 2 for pair in ranges):
                raise TypeError('ID ranges must be a tuple ((low, high), ...)')
            if any(type(low) is not int or type(high) is not int or not 0 <= low <= high <= _MAX_ID for low, high in ranges):
                raise ValueError('ID ranges must be integers from 0 to 0x1FFFFFFF, with the low end not above the high end')
        if type(self.channels) is not tuple or any(type(value) is not int or value < 1 for value in self.channels):
            raise ValueError('Channels must be a tuple of integers from 1')
        if not (self.ids or self.exclude_ids or self.channels):
            raise ValueError('A filter needs at least one of ids, exclude_ids or channels')

    def to_record(self) -> dict:
        """写进清单与转换记录的内容。参数: 无。
        返回: dict，只含写了的项；ID写成十六进制文字，范围写成“下限-上限”；各项为元组（清单元数据的内存估算只认元组，
            写成JSON后仍是数组）。异常: 无。"""
        record = {}
        for key, ranges in (('ids', self.ids), ('exclude_ids', self.exclude_ids)):
            if ranges:
                record[key] = tuple(_id_text(low) if low == high else f'{_id_text(low)}-{_id_text(high)}' for low, high in ranges)
        if self.channels:
            record['channels'] = self.channels
        return record

    def mask(self, kind: np.ndarray, columns: 'FrameColumns', seen: 'FilterSeen | None' = None) -> np.ndarray:
        """算出一批帧里要保留的帧。

        参数:
            kind (np.ndarray): 帧型（KIND_*，uint8）。
            columns (FrameColumns): 帧字段；错误帧与不规整的CAN FD帧在columns.special里放原帧。
            seen (FilterSeen | None): 给出时顺带记下这批帧的ID与通道。
        返回: 与kind等长的bool数组，True为保留。异常: 无。
        做法: 直接取字段列（通道从1起；ID最高位是扩展帧标志，去掉后比较）；放了原帧的帧从原帧取通道（原帧通道从0起，加1）、
            ID与是否错误帧。整批数组运算，放了原帧的才逐个看。
        """
        identifier = (columns.identifier & np.uint32(_MAX_ID)).astype(np.int64)
        extended = (columns.identifier & np.uint32(EXTENDED_BIT)) != 0
        channel = columns.channel.astype(np.int64)
        error = np.zeros(kind.size, dtype=bool)
        if columns.special is not None:
            for row in np.flatnonzero(columns.kept()).tolist():
                frame = columns.special[row]
                channel[row] = frame.channel + 1 if type(frame.channel) is int else -1
                identifier[row], extended[row], error[row] = frame.arbitration_id, frame.is_extended_id, frame.is_error_frame
        if seen is not None:
            seen.note(identifier, extended, channel, error)
        keep = np.ones(kind.size, dtype=bool)
        if self.channels:
            keep &= np.isin(channel, np.array(self.channels, dtype=np.int64))
        # 错误帧没有ID：写了ids时不保留，exclude_ids不去掉它。
        if self.ids:
            keep &= _within(identifier, self.ids) & ~error
        if self.exclude_ids:
            keep &= ~(_within(identifier, self.exclude_ids) & ~error)
        return keep

    def accepts(self, frame: 'LegacyRawFrame') -> bool:
        """逐帧判断是否保留（逐帧导出用），规则与mask相同。

        参数: frame (LegacyRawFrame): 原帧，通道从0起（加1后与筛选条件比较）。返回: bool。异常: 无。
        """
        channel = frame.channel + 1 if type(frame.channel) is int else None
        if self.channels and channel not in self.channels:
            return False
        if frame.is_error_frame:
            return not self.ids
        identifier = frame.arbitration_id
        if self.ids and not any(low <= identifier <= high for low, high in self.ids):
            return False
        return not any(low <= identifier <= high for low, high in self.exclude_ids)


def parse_frame_filter(value: object, where: str) -> 'FrameFilter | None':
    """读配置里的filter（分析配置与转换配置的outputs.can_frames.filter共用）。

    参数: value (object): 配置里的值，None表示没写；where (str): 字段位置，例如'$.outputs.can_frames.filter'。
    返回: FrameFilter；没写时为None。
    异常: PlanValidationError为不是对象、有不认识的键、某项不是列表、写法看不懂或三项都空（位置精确到列表项）。
    """
    from ..planning.checks import PlanValidationError, object_at
    if value is None:
        return None
    raw = object_at(value, where, (), ('ids', 'exclude_ids', 'channels'))
    parts = {}
    for key, reader in (('ids', parse_id_ranges), ('exclude_ids', parse_id_ranges), ('channels', parse_channels)):
        if key not in raw:
            parts[key] = ()
            continue
        if type(raw[key]) is not list:
            raise PlanValidationError(f'{where}.{key}', 'must be a list, for example [0x1E5, "0x100-0x1FF"]' if key != 'channels' else 'must be a list, for example [1, 2]')
        try:
            parts[key] = reader(raw[key], f'{where}.{key}')
        except ValueError as error:
            # 报错文字以“位置: ”开头（英文冒号加空格），拆出位置与原因。
            place, _, reason = str(error).partition(': ')
            raise PlanValidationError(place, reason) from error
    if not any(parts.values()):
        raise PlanValidationError(where, 'A filter needs at least one of ids, exclude_ids or channels')
    return FrameFilter(parts['ids'], parts['exclude_ids'], parts['channels'])
