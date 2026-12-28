"""分析报告里只有写了导出时才有的几块：导出、改写、校正（HTML-REPORT-01/C1）。

2026-12-28 | [school] liuyaoze。
输入: 本次的临时文件夹里已经写好的导出索引exports.jsonl与各份导出自己的清单，以及运行信息里的改写与校正计数。输出: 若干块Section。
约束: 只读导出的索引与清单，不读导出的内容，也不读输入文件。多数任务没有导出，所以单独放一个模块，用到时才加载。
"""

from collections.abc import Iterator, Sequence
import json
from pathlib import Path

from .common import ID_ROWS
from .page import Column, Facts, Link, Section, Table
from ..results.readable_format import seconds

_EXPORTS = {'signal_csv': 'signal CSV', 'signal_mf4': 'signal MF4', 'can_frames': 'CAN frames'}  # 导出索引里export_type的说法。
_SCOPES = {'session': 'session', 'segments': 'window'}  # 导出索引里scope的说法。


def _export_rows(directory: Path, exports: Path) -> Iterator:
    """各份导出，从临时文件夹里的导出索引逐行读。

    参数: directory (Path): 本次的临时文件夹；exports (Path): 导出文件夹最终的绝对路径。
    返回: 迭代器，每项与“导出”表的列一一对应。异常: OSError为读不了索引。
    """
    with (directory / 'exports.jsonl').open(encoding='utf-8') as handle:
        for line in handle:
            record = json.loads(line)
            start, end = record['interval'] or (None, None)
            folder = f"{exports.name}/{record['directory']}/"
            yield (_EXPORTS[record['export_type']], _SCOPES[record['scope']], seconds(start), seconds(end),
                   [Link(item['name'], folder + item['name']) for item in record['files']])


def _dated(directory: Path) -> bool:
    """写出的报文时间有没有日期。

    参数: directory (Path): 本次的临时文件夹。返回: bool，取自这次报文导出自己的清单，同一次的各份导出相同。异常: OSError为读不了索引或清单。
    """
    with (directory / 'exports.jsonl').open(encoding='utf-8') as handle:
        record = next(item for item in map(json.loads, handle) if item['export_type'] == 'can_frames')
    manifest = json.loads((directory / 'exports' / record['directory'] / 'manifest.json').read_text(encoding='utf-8'))
    return manifest['time_basis'] in ('recorded', 'capture_date')


def export_sections(directory: Path, settings: Sequence, metadata: 'RunMetadata', exports: Path) -> tuple:
    """“导出”“改写”“校正”三块。

    参数:
        directory (Path): 本次的临时文件夹，导出已经写在里面。
        settings (Sequence): 写了的各种导出的设置，若干个(标签, 值)。
        metadata (RunMetadata): 这次运行的信息，取改写与校正的计数。
        exports (Path): 导出文件夹最终的绝对路径。
    返回: Section元组。异常: OSError为读不了导出的索引或清单。
    """
    columns = (Column('export'), Column('scope'), Column('from (s)', True), Column('to (s)', True), Column('files'))
    index = Link(exports.name + '.jsonl', exports.name + '.jsonl')
    sections = [Section('exports', 'Exports', (Facts(settings), Table(columns, _export_rows(directory, exports), limit=ID_ROWS, full=index)))]
    if metadata.frame_edits:
        # 与转换报告相同的几块；那个模块连带转换的代码，只在有改写时加载。
        from .convert_page import edit_section, protection_section
        from ..can_convert import EDIT_NOTE, tables_of
        from ..results.frame_protection import FIX_NOTE
        edits, protection = metadata.frame_edits, metadata.frame_protection
        document = dict(edits=edits, edit_tables=tables_of(edits), edit_note=FIX_NOTE if protection else EDIT_NOTE, protection=protection)
        sections += [edit_section(document, _dated(directory)), protection_section(document)]
    return tuple(sections)
