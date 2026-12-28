"""报文文件转换的逐文件选项：通道改号与时间挪动，以及转换结束后按通道写的说明（CHANNEL-MERGE-01，BL-10）。

2026-12-16 | [school] liuyaoze。用户确认的方案（Docs/Plans/CHANNEL-MERGE-01.md）：同一事件的几个通道分别录成了不同的文件时，
合成一个文件前可以给其中一份改通道号、把它的时间整体挪动；交叠提示按两份文件的通道判断。

写法:
    命令行（可重复）: --channel-map B.blf=2、--channel-map B.blf:1=3；--time-shift B.blf=-0.35s。
    Python: channel_map={'B.blf': 2}或{'B.blf': {1: 3}}；time_shift={'B.blf': '-0.35s'}。
    文件写文件名；输入里有同名文件时写路径；可带*、?通配符（例如B_*.blf，一次给B的各个分卷）。
    转换配置文件: 写在paths的文件项里，与offset、start相同：{path: B.blf, channel_map: 2}、{path: B.blf, time_shift: -0.35s}；
        文件项写的是目录或通配符时，作用于其中每个文件。分析配置不接受这两项（读配置前从文件项取下，计划只看到path、offset、start）。
流程:
    1. file_options / item_options把写法对应到展开后的每个输入文件，得到与文件一一对应的改号（results.channel_map.ChannelMap）
       与平移纳秒；写法不对、对不上文件、同一文件写了互相矛盾的两项时报PlanValidationError（英文）。
    2. apply_time_shifts在定下文件接法之前改写读取声明（与move_to_follow的平移相同：有日期的文件改start，写出时间随之挪动；
       没日期的改offset），之后的接法与交叠判断都用挪过的时间。
    3. channel_states给要改号的文件，以及运行开始时与相邻文件交叠超过1秒、或被move_to_follow往后挪了超过1秒的文件，
       各建一个ChannelState交给直接导出：读入时改号并记下文件里的通道。
    4. channel_notes在转换结束后写说明与警告：写了却没用上的改号；交叠的两份通道完全不同时写“同时录制的不同通道”的说明，
       有相同通道时写警告并给出改号写法；move_to_follow挪了超过1秒而两份通道完全不同时，提示改用merge_by_time。
本模块只读文件头与首末帧（时间挪动需要日期参照），不写文件。新写的提示与输出为英文。
"""

from dataclasses import dataclass, replace
from fnmatch import fnmatch
import os
from pathlib import Path

from .planning.checks import PlanValidationError, coordinate_at
from .results.channel_map import ChannelMap, ChannelState, channel_map_from_value, parse_channel_map_option


@dataclass(frozen=True)
class FileOptions:
    """与输入文件一一对应的逐文件选项。

    maps为ChannelMap或None的tuple；shifts为平移纳秒（int）或None的tuple；两者长度都等于输入文件数。
    """

    maps: tuple  # 各文件的通道改号；不改号为None。
    shifts: tuple  # 各文件的时间挪动（纳秒）；不挪动为None。

    @classmethod
    def empty(cls, count: int) -> 'FileOptions':
        """没有任何逐文件选项。参数: count (int): 输入文件数。返回: FileOptions。异常: 无。"""
        return cls((None,) * count, (None,) * count)

    def record(self, files: tuple) -> dict:
        """写进转换记录的内容。

        参数: files (tuple): 输入文件路径（Path），与选项一一对应。
        返回: dict，可含channel_map（[{file, map}]，map与配置写法相同）与time_shift（[{file, shift_ns}]）；都没有时为空dict。
        异常: 无。
        """
        result = {}
        maps = [{'file': files[k].name, 'map': item.to_record()} for k, item in enumerate(self.maps) if item is not None]
        shifts = [{'file': files[k].name, 'shift_ns': item} for k, item in enumerate(self.shifts) if item is not None]
        if maps:
            result['channel_map'] = maps
        if shifts:
            result['time_shift'] = shifts
        return result


def _matches(files: tuple, key: str, where: str) -> list:
    """找出一个文件写法对应的输入文件。

    参数: files (tuple): 展开后的输入文件（Path，绝对路径）；key (str): 文件名、路径或带*、?的通配符；where (str): 报错位置。
    返回: 对应文件的序号list（至少一个）。
    异常: PlanValidationError为对不上任何文件，或不带通配符的文件名对上了好几个同名文件（英文）。
    规则: 写了路径分隔符时按完整路径比（相对路径从当前目录算起），否则只比文件名；Windows上不分大小写。
    """
    wildcard = any(char in key for char in '*?')
    if '/' in key or '\\' in key:
        target = os.path.normcase(str(Path(key).absolute()))
        texts = [os.path.normcase(str(item)) for item in files]
    else:
        target = os.path.normcase(key)
        texts = [os.path.normcase(item.name) for item in files]
    hits = [k for k, text in enumerate(texts) if (fnmatch(text, target) if wildcard else text == target)]
    if not hits:
        names = ', '.join(item.name for item in files[:10]) + (' ...' if len(files) > 10 else '')
        raise PlanValidationError(where, f'no input file matches {key!r} (input files: {names})')
    if len(hits) > 1 and not wildcard:
        paths = ', '.join(str(files[k]) for k in hits)
        raise PlanValidationError(where, f'{key} matches {len(hits)} input files ({paths}); write the path of the one you mean')
    return hits


def _maps(files: tuple, channel_map: 'list | tuple | dict | None') -> list:
    """把命令行或Python参数的改号对应到各文件。

    参数: files (tuple): 输入文件；channel_map: 命令行的文字列表（'B.blf=2'、'B.blf:1=3'），或Python的
        {文件: 新通道或{原通道: 新通道}}，或None。
    返回: 与files一一对应的ChannelMap或None的list。
    异常: PlanValidationError为写法不对、对不上文件、同一文件既写整份改号又写逐通道改号、或同一原通道写了两次（英文）。
    """
    whole, pairs = {}, {}  # 文件序号 → (新通道, 写法)；文件序号 → {原通道: (新通道, 写法)}。
    entries = []
    if isinstance(channel_map, (list, tuple)):
        for text in channel_map:
            try:
                key, old, new = parse_channel_map_option(text, '--channel-map')
            except ValueError as error:
                raise PlanValidationError('--channel-map', str(error).partition(': ')[2]) from error
            entries.append((key, old, new, f'--channel-map {text}', '--channel-map'))
    elif isinstance(channel_map, dict):
        for key, value in channel_map.items():
            where = f'channel_map[{key!r}]'
            if type(key) is not str:
                raise PlanValidationError('channel_map', f'keys must be file names, not {key!r}')
            try:
                parsed = channel_map_from_value(value, where, where)
            except ValueError as error:
                raise PlanValidationError(where, str(error).partition(': ')[2]) from error
            if parsed.whole is not None:
                entries.append((key, None, parsed.whole, where, where))
            entries.extend((key, old, new, where, where) for old, new in parsed.pairs)
    elif channel_map is not None:
        raise PlanValidationError('channel_map', 'must be a dict such as {"B.blf": 2}')
    for key, old, new, label, where in entries:
        for index in _matches(files, key, where):
            if old is None:
                if index in whole or index in pairs:
                    raise PlanValidationError(where, f'{files[index].name} has more than one channel mapping; write either '
                                              'FILE=CHANNEL for the whole file or FILE:OLD=NEW for each channel')
                whole[index] = (new, label)
            else:
                if index in whole:
                    raise PlanValidationError(where, f'{files[index].name} has more than one channel mapping; write either '
                                              'FILE=CHANNEL for the whole file or FILE:OLD=NEW for each channel')
                if old in pairs.get(index, {}):
                    raise PlanValidationError(where, f'{files[index].name} has more than one mapping for channel {old}')
                pairs.setdefault(index, {})[old] = (new, label)
    result = []
    for index in range(len(files)):
        if index in whole:
            result.append(ChannelMap(whole[index][0], (), whole[index][1]))
        elif index in pairs:
            found = pairs[index]
            labels = ' '.join(dict.fromkeys(label for _, label in found.values()))
            result.append(ChannelMap(None, tuple(sorted((old, new) for old, (new, _) in found.items())), labels))
        else:
            result.append(None)
    return result


def _shifts(files: tuple, time_shift: 'list | tuple | dict | None') -> list:
    """把命令行或Python参数的时间挪动对应到各文件。

    参数: files (tuple): 输入文件；time_shift: 命令行的文字列表（'B.blf=-0.35s'），或Python的{文件: '-0.35s'}，或None。
    返回: 与files一一对应的平移纳秒或None的list。
    异常: PlanValidationError为写法不对、对不上文件、同一文件写了两次（英文）。
    """
    entries = []
    if isinstance(time_shift, (list, tuple)):
        for text in time_shift:
            key, sign, value = text.rpartition('=') if type(text) is str else ('', '', '')
            if not sign or not key.strip():
                raise PlanValidationError('--time-shift', f'write FILE=TIME (for example B.blf=-0.35s), not {text!r}')
            entries.append((key.strip(), value.strip(), '--time-shift'))
    elif isinstance(time_shift, dict):
        for key, value in time_shift.items():
            if type(key) is not str:
                raise PlanValidationError('time_shift', f'keys must be file names, not {key!r}')
            entries.append((key, value, f'time_shift[{key!r}]'))
    elif time_shift is not None:
        raise PlanValidationError('time_shift', 'must be a dict such as {"B.blf": "-0.35s"}')
    result = [None] * len(files)
    for key, value, where in entries:
        if type(value) is not str:
            raise PlanValidationError(where, f'write the time with a unit, for example "-0.35s", not {value!r}')
        shift = coordinate_at(value, where)
        for index in _matches(files, key, where):
            if result[index] is not None:
                raise PlanValidationError(where, f'{files[index].name} has more than one time shift')
            result[index] = shift
    return result


def file_options(files: tuple, channel_map: 'dict | list | None', time_shift: 'dict | list | None') -> FileOptions:
    """命令行或Python参数给的逐文件选项。

    参数:
        files (tuple): 展开后的输入文件（Path）。
        channel_map (dict | list | None): 通道改号：命令行写法的文字列表（'B.blf=2'、'B.blf:1=3'），或Python的{文件: 新通道或{原通道: 新通道}}；None表示没写。
        time_shift (dict | list | None): 时间挪动：命令行写法的文字列表（'B.blf=-0.35s'），或Python的{文件: '-0.35s'}；None表示没写。
    返回: FileOptions。异常: PlanValidationError（英文）。
    """
    return FileOptions(tuple(_maps(files, channel_map)), tuple(_shifts(files, time_shift)))


def item_options(source: dict, base: Path, where: str) -> tuple:
    """从转换配置文件来源的paths文件项里取下channel_map与time_shift。

    参数:
        source (dict): 配置里的来源（不修改）。
        base (Path): 相对路径的基准目录，即配置文件所在目录。
        where (str): 来源的位置，例如'$.sources[0]'，报错位置由它拼出。
    返回: (去掉这两项后的来源dict, FileOptions或None)；没有任何文件项写这两项时第二项为None（不再展开文件）。
    异常: PlanValidationError为写法不对（位置为文件项里的字段，英文）。
    做法: 逐个文件项分别展开（与计划展开的先后相同），文件项的改号与挪动作用于它展开出的每个文件。
    """
    key = 'paths' if 'paths' in source else 'path' if 'path' in source else None
    if key is None:
        return source, None
    value = source[key]
    entries = [value] if type(value) in (str, dict) else value if type(value) is list else None
    if entries is None or not any(type(item) is dict and ('channel_map' in item or 'time_shift' in item) for item in entries):
        return source, None
    from .planning.input_paths import expand_source_files
    cleaned, maps, shifts = [], [], []
    for index, item in enumerate(entries):
        place = f'{where}.{key}' + (f'[{index}]' if type(value) is list else '')
        mapping = shift = None
        if type(item) is dict and ('channel_map' in item or 'time_shift' in item):
            item = dict(item)
            if 'channel_map' in item:
                try:
                    mapping = channel_map_from_value(item.pop('channel_map'), place + '.channel_map', place + '.channel_map')
                except ValueError as error:
                    raise PlanValidationError(place + '.channel_map', str(error).partition(': ')[2]) from error
            if 'time_shift' in item:
                shift = coordinate_at(item.pop('time_shift'), place + '.time_shift')
            # 只剩path时写回文字，与原来的写法相同。
            if set(item) == {'path'}:
                item = item['path']
        cleaned.append(item)
        # 文件项可以带start，按计划展开时的同一规则数出它展开成几个文件。
        count = len(expand_source_files({'paths': [item], **({'source_type': source['source_type']} if 'source_type' in source else {})},
                                        base, place, with_starts=True)[0])
        maps.extend([mapping] * count)
        shifts.extend([shift] * count)
    result = dict(source)
    result[key] = cleaned if type(value) is list else cleaned[0]
    return result, FileOptions(tuple(maps), tuple(shifts))


def per_file_source(source: dict, count: int) -> dict:
    """让来源按逐文件的读取声明读（时间挪动要改写各文件的声明）。

    参数:
        source (dict): 配置里的来源（已取下channel_map、time_shift）。
        count (int): 展开后的文件数，补的offsets有这么多项。
    返回: 新的来源dict；已经会按逐文件声明读时原样返回。异常: 无。
    原因: 只读BLF、没写逐文件offset或start时，计划用旧profile的BLF来源（整个来源一个偏移），不能逐文件挪动；
        写了逐文件offsets时计划改用逐文件声明（source_type asc_or_blf）。这里补上全为0秒的offsets：它是已有的配置字段，
        0秒不改变任何时间，只让计划选逐文件声明。写了文件项offset、start或来源offsets时不用补。
    """
    key = 'paths' if 'paths' in source else 'path'
    value = source.get(key)
    entries = [value] if type(value) in (str, dict) else value if type(value) is list else []
    if 'offsets' in source or any(type(item) is dict and ('offset' in item or 'start' in item) for item in entries):
        return source
    return dict(source, offsets=['0s'] * count)


def apply_time_shifts(plan: 'AnalysisPlan', shifts: tuple) -> 'AnalysisPlan':
    """按各文件的时间挪动改写计划里的读取声明（在定下文件接法之前调用）。

    参数:
        plan (AnalysisPlan): 只导出的转换计划（恰好一个来源）。
        shifts (tuple): 与输入文件一一对应的平移纳秒或None。
    返回: 新计划；都不挪动时原样返回。挪了多少记在转换记录的time_shift一项里，不另写说明。
    异常: PlanValidationError为来源不是逐文件声明的ASC/BLF/MF4（旧profile的BLF来源、原始报文CSV），英文。
    副作用: 读要挪动的文件的开头与结尾（取日期参照）。
    """
    if not any(item is not None for item in shifts):
        return plan
    from .sources.asc import ASCSpec
    from .sources.blf import BLFSpec
    from .sources.file_follow import _moved, file_edges
    from .sources.mdf import MDFSpec
    from .sources.text_can_spec import CANTextSpec
    source = plan.sources[0]
    config = source.config
    if not isinstance(config, CANTextSpec) or any(type(item) not in (ASCSpec, BLFSpec, MDFSpec) for item in config.inputs):
        raise PlanValidationError('time_shift', 'time_shift works with ASC, BLF and MF4 files read with source_type asc_or_blf, can_asc or can_mdf '
                                  '(leave source_type out and it is chosen for you)')
    inputs = []
    for spec, shift in zip(config.inputs, shifts):
        if shift:
            # 与move_to_follow相同的改写：有日期时start设为日期参照加平移量（写出时间随之挪动），没日期时加到offset。
            spec = _moved(spec, file_edges(spec), shift)
        inputs.append(spec)
    return replace(plan, sources=(replace(source, config=replace(config, inputs=tuple(inputs))),) + plan.sources[1:])


def channel_states(files: tuple, maps: tuple, pairs: list) -> 'tuple | None':
    """为要改号、要看通道的文件建ChannelState。

    参数:
        files (tuple): 直接导出要读的文件声明。
        maps (tuple): 与之对应的ChannelMap或None。
        pairs (list): 运行开始时记下的('overlap'或'moved', 前, 后, 纳秒)。
    返回: 与files一一对应的ChannelState或None的tuple；一个都不需要时为None（直接导出不必取帧字段）。异常: 无。
    """
    needed = {k for k, item in enumerate(maps) if item is not None}
    needed.update(index for _, before, after, _ in pairs for index in (before, after))
    if not needed:
        return None
    return tuple(ChannelState(maps[k], files[k].path.name) if k in needed else None for k in range(len(files)))


def _channel_list(channels: set) -> str:
    """通道集合写成文字。参数: channels (set): 通道号。返回: 例如'1'或'1 and 2'或'1, 2 and 3'。异常: 无。"""
    items = [str(item) for item in sorted(channels)]
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def channel_notes(files: tuple, states: 'tuple | None', pairs: list) -> tuple:
    """转换结束后按各文件的通道写说明与警告。

    参数:
        files (tuple): 直接导出读的文件声明。
        states (tuple | None): channel_states的结果（导出已读完）；None表示没有要看通道的文件。
        pairs (list): 运行开始时记下的('overlap'或'moved', 前, 后, 纳秒)。
    返回: 英文说明与警告的tuple，先写没用上的改号，再按文件先后写各对的说明。异常: 无。
    规则: 交叠超过1秒的两份文件——两份读到的通道（改号以后）完全不同：说明是同时录制的不同通道；有相同通道：警告两份分不开，
        给出改号写法（新号取两份用到的最大通道号加1）；有一份没读到帧（例如被截取的时间段跳过）：写原来的交叠警告。
        move_to_follow往后挪了超过1秒的两份文件通道完全不同时，提示它们可能是同时录制的不同通道、应改用merge_by_time。
    """
    from .sources.file_merge_auto import _seconds, overlap_warning
    notes = []
    for state in states or ():
        if state is None:
            continue
        for old, new in state.unused():
            notes.append(f'Warning: {state.name} has no frames on channel {old}, so the mapping channel {old} -> {new} was not used.')
    for kind, before, after, value in pairs:
        first, second = files[before].path.name, files[after].path.name
        left, right = states[before].mapped, states[after].mapped
        if kind == 'overlap':
            if not left or not right:
                notes.append(overlap_warning(second, value))
            elif not left & right:
                notes.append(f'{first} and {second} were recorded at the same time on different channels '
                             f'({first}: {_channel_list(left)}; {second}: {_channel_list(right)}), so their frames were sorted by time.')
            else:
                free = max(left | right) + 1
                notes.append(f'Warning: {first} and {second} overlap by {_seconds(value)} s and both have frames on channel '
                             f'{_channel_list(left & right)}. If they come from different buses, give one of them another channel '
                             f'(for example --channel-map {second}={free}, or channel_map: {free} on its file item in a conversion file). '
                             'If they are parts of one recording, check the file order.')
        elif left and right and not left & right:
            notes.append(f'{first} and {second} have no channel in common. If they were recorded at the same time on different '
                         'channels, use merge_by_time, which keeps their times.')
    return tuple(notes)
