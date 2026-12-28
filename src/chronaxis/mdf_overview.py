"""只读概览MDF文件里的测量信号：有哪些组、哪些通道、单位、类型、多久一个样本（MF4-01/C1）。

职责: 给chronaxis inspect列出写signal_mdf配置要知道的东西；同一个文件里的CAN报文由input_overview另外统计。
输入: MDF 2、3、4文件。输出: 可直接json.dumps的字典，与对应的英文文字行。
约束: 不读完全部数据：排序过的组只取第一条、最后一条与开头一段，几组混写的只取开头一段，所以混写的组不知道结束时间。
    一个组的时间通道或一个通道的换算不能用时写明原因，不影响其余的。
"""
from pathlib import Path

import numpy as np

from .input_overview import _local_text, _milliseconds, _span_text, date_reference, recorded_text, undated_words
from .results.budget import ResourceBudget
from .results.readable_format import seconds
from .sources.mdf import MDFClock, file_clock, zone_text
from .sources.mdf3_blocks import open_mdf
from .sources.mdf_blocks import BUS_EVENT, MASTER, VIRTUAL_MASTER, MDF4File, MDFDataGroup, MDFError, MDFGroup, VLSD_GROUP
from .sources.mdf_can import can_kind
from .sources.mdf_records import read_groups
from .sources.mdf_rules import plain_dtype, value_rule
from .sources.mdf_signal import flat_channels
from .sources.mdf_spec import MDFSpec
from .sources.mdf_values import MasterClock

_HEAD_PARTS = 2  # 混写的数据组最多读开头几段，用来估计多久一个样本。


def clock_zone(clock: MDFClock, local_time: bool) -> 'str | None':
    """日期时间是哪个时区的。参数: clock (MDFClock): 时间参照；local_time (bool): 文件头写明是当地时间。返回: 'UTC'、'UTC+08:00'这类文字；没有日期、只说是当地时间时为None。异常: 无。"""
    if clock.anchor_ns is None or clock.zone_minutes is None and local_time:
        return None
    return 'UTC' + (zone_text(clock.zone_minutes) if clock.zone_minutes else '')


def measurement(path: Path) -> tuple:
    """列出一个文件里的测量信号。

    参数: path (Path): MDF文件。
    返回: (有没有CAN报文, 概览)。概览的字段: path、format（固定为'mdf'）、version、time_reference、time_zone、date、first_s、last_s（分析时间）、
        recorded（文件里记录的时间）、groups与notes；groups每项为{group: 组号, name, records, first_s, last_s, interval_ms, channels, problem}，
        records、last_s、interval_ms不知道时为None；channels每项为{name, unit, type, choices, note, problem}，choices为有没有状态文字表，note为换算里没有照用的部分。
    异常: MDFError、OSError。
    """
    with open_mdf(path, ResourceBudget()) as file:
        clock = file_clock(file, MDFSpec(path))
        frames = any(can_kind(file, group) is not None for item in file.data_groups for group in item.groups if not group.flags & VLSD_GROUP)
        groups, firsts, lasts = [], [], []
        for item in file.data_groups:
            # 总线记录（CAN、LIN等的原始帧）不是测量信号，不在这里列。
            wanted = [group for group in item.groups if not group.flags & (VLSD_GROUP | BUS_EVENT) and can_kind(file, group) is None]
            for group, (first, last, gap, problem) in zip(wanted, _times(file, item, wanted)):
                firsts += [first] * (first is not None)
                lasts.append(last)
                at = lambda stamp: None if stamp is None else seconds(stamp + clock.analysis_ns)
                groups.append(dict(group=group.number, name=group.name, records=group.cycles if file.counted(group) else None, first_s=at(first), last_s=at(last),
                                   interval_ms=_milliseconds(gap), channels=_channels(file, group), problem=problem))
        first, last = min(firsts, default=None), max((value for value in lasts if value is not None), default=None)
        dated = clock.anchor_ns is not None
        text = lambda stamp: recorded_text(None if stamp is None else stamp + clock.record_ns, dated)
        return frames, dict(path=str(path), format='mdf', version=f'{file.version / 100:.2f}', time_reference='relative', time_zone=clock_zone(clock, file.local_time),
                            date=_local_text(clock.anchor_ns), first_s=None if first is None else seconds(first + clock.analysis_ns), last_s=None if last is None else seconds(last + clock.analysis_ns),
                            recorded=dict(start=text(first), end=text(last), dated=dated), groups=groups, notes=list(file.notes))


def _times(file: MDF4File, item: MDFDataGroup, wanted: list) -> list:
    """各组的第一个、最后一个样本的时间与通常的间隔。

    参数: file (MDF4File): 文件；item (MDFDataGroup): 数据组；wanted (list): 其中要看的通道组。
    返回: 每组一项(第一个, 最后一个, 间隔, 不能用的原因)，时间为距文件开始时刻的纳秒，不知道的为None。异常: MDFError为文件损坏。
    """
    clocks, problems = {}, {}
    for group in wanted:
        try:
            clocks[group] = MasterClock(file, group, item.id_bytes)
        except MDFError as error:
            problems[group] = str(error).partition(': ')[2]
    stamps = {}
    if any(group.cycles or not file.counted(group) for group in clocks):
        source = read_groups(file, item, {group: () for group in clocks})
        for _ in range(_HEAD_PARTS):
            for group, block, _ in next(source, ()):
                if group not in stamps and len(block):
                    stamps[group] = clocks[group].stamps(block)
            if len(stamps) == len(clocks):
                break
        source.close()
    found = []
    for group in wanted:
        head = stamps.get(group)
        first = last = gap = None
        if head is not None:
            first, gap = int(head[0]), int(np.median(np.diff(head))) if len(head) > 1 else None
            if len(item.groups) == 1 and file.counted(group):
                last = int(clocks[group].stamps(file.record_at(item, group.cycles - 1), group.cycles - 1)[0])
        found.append((first, last, gap, problems.get(group)))
    return found


def _channels(file: MDF4File, group: MDFGroup) -> list:
    """一个组的通道，不含时间通道。参数: file (MDF4File)、group (MDFGroup): 文件与组。返回: 见measurement。异常: MDFError为文件损坏。"""
    found = []
    for channel in flat_channels(file, group):
        if channel.kind in (MASTER, VIRTUAL_MASTER) or channel.children:
            continue
        entry = dict(name=channel.name, unit=channel.unit or None, type=None, choices=False, note=None, problem=None)
        try:
            if channel.is_array:
                raise MDFError(file.path, 'arrays are not supported')
            rule = value_rule(file, channel)
            entry.update(unit=rule.unit or None, type='text' if rule.is_text else plain_dtype(rule, channel), choices=bool(rule.texts), note=rule.note or None)
        except MDFError as error:
            entry['problem'] = str(error).partition(': ')[2]
        found.append(entry)
    return found


def measurement_lines(item: dict) -> list:
    """只有测量信号的文件：文件的概要与各组。参数: item (dict): measurement给出的概览。返回: 英文文字行。异常: 无。"""
    count = sum(len(group['channels']) for group in item['groups'])
    lines = [f"  MDF {item['version']} measurement file: {len(item['groups']):,} group{'s' if len(item['groups']) != 1 else ''}, {count:,} channel{'s' if count != 1 else ''}"]
    recorded = item['recorded']
    if recorded['start'] is None:
        lines.append('  Recorded time: no records in the file')
        return lines + group_lines(item)
    span = _span_text(recorded['start'], recorded['end'], recorded['dated']) if recorded['end'] else 'from ' + recorded['start']
    if recorded['dated']:
        lines += ['  Recorded time: ' + span, '  Date reference: ' + date_reference(item)]
    else:
        lines.append(f'  Recorded time: {span} ({undated_words(item)})')
    lines.append(f"  Analysis time (relative): {_range(item)}; write domain and offset in the config with this time")
    lines += ['  Note: ' + note for note in item['notes']]
    return lines + group_lines(item)


def _range(item: dict) -> str:
    """分析时间的起止。参数: item (dict): 文件或组。返回: 英文文字；不知道结束时间时只写开始。异常: 无。"""
    return f"{item['first_s']} ~ {item['last_s']} s" if item['last_s'] is not None else f"from {item['first_s']} s"


def group_lines(item: dict) -> list:
    """各组与通道，一个通道一行。参数: item (dict): 带groups的概览。返回: 英文文字行。异常: 无。"""
    lines = []
    for group in item['groups']:
        parts = ['unknown number of records' if group['records'] is None else f"{group['records']:,} record{'s' if group['records'] != 1 else ''}"]
        if group['first_s'] is not None:
            parts.append(_range(group))
        if group['interval_ms'] is not None:
            parts.append(f"usually every {group['interval_ms']} ms")
        lines.append(f"  Group {group['group']}{' ' + group['name'] if group['name'] else ''}: {', '.join(parts)}")
        if group['problem']:
            lines.append('    Cannot be used: ' + group['problem'])
        for channel in group['channels']:
            what = 'cannot be used: ' + channel['problem'] if channel['problem'] else f"{channel['unit'] or 'no unit'}, {channel['type']}{', has a value table' if channel['choices'] else ''}{'; ' + channel['note'] if channel['note'] else ''}"
            lines.append(f"  - {channel['name']}: {what}")
    return lines
