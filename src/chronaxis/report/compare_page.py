"""`chronaxis can compare`的HTML报告（HTML-REPORT-01/B3）。

2026-12-28 | [school] liuyaoze。
输入: 比对报告（文本）用的同一份字典（can_compare.CompareResult.details）；各类差异的时刻（results.frame_compare.DifferenceTimes，
    比对时顺带记下）；另加运行时间、两边文件的格式与接法、逐文件的通道改号与时间挪动、全部差异表的位置。
输出: 结果文件夹里的comparison_<时间后缀>.html，与文本报告comparison_<时间后缀>.txt同名、只是扩展名不同。
内容: 共有的七块之外，有“计数”（五种计数与按报文的差异表）与“差异”（差异位置图与前200处差异）两块；输入文件按A、B两边各一张表。
约束: 不读输入文件；不改变任何数值。位置图的横轴是两边全部文件首末帧之间的时间，用文件里记录的时间，与差异表的时间相同；
    有的文件有日期、有的没有时（只比内容时才会这样）两种时间不在一把尺子上，不画图并说明。
"""

from collections.abc import Sequence
from datetime import datetime
from itertools import islice
from pathlib import Path

from .common import (CHART_ITEMS, DIFFERENCE_ROWS, ID_ROWS, OutputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, file_format,
                     file_link, input_file, report_name, write_report)
from .page import Column, Facts, Figure, Section, State, Table
from .._version import software_version
from ..can_compare import _hint, _result_words, _rule_lines, difference_rows, message_rows
from ..can_convert import option_lines
from ..results.frame_compare import DIFFERENCE_KINDS
from ..results.readable_text import MERGE_WORDS, count_text, time_text
from ..sources.file_merge_auto import file_merge_choice

NO_CHART = 'No chart shows when the differences are: some files have dates and others do not, so their times cannot be put on one axis.'


def _inputs(details: dict, formats: Sequence) -> tuple:
    """两边的输入文件，A边在前。

    参数:
        details (dict): 比对的全部内容。
        formats (Sequence): 两边各文件的种类，各为一个列表，与details['sides'][k]['files']一一对应。
    返回: InputFile元组；每边一组，组名写明有几个文件、比了多少帧。异常: 无。
    """
    rows = []
    for label, side, kinds in zip('AB', details['sides'], formats, strict=True):
        counted = f"{count_words(len(side['files']), 'file')}, {count_words(side['frames'], 'frame')}"
        # 命令行时两边的名字就是A、B，不再重复写；配置文件里起了名字时一起写出来。
        group = f'{label}: {counted}' if side['name'] == label else f"{label}: {side['name']} ({counted})"
        rows += [input_file(item['path'], file_format(kind, item['path']), frames=item['frames'], first=time_text(item['first_ns'], bool(item['dated'])) or None,
                            last=time_text(item['last_ns'], bool(item['dated'])) or None, group=group)
                 for item, kind in zip(side['files'], kinds, strict=True)]
    return tuple(rows)


def _settings(details: dict, sides: Sequence, folder: Path) -> list:
    """“设置”一块：比较口径，以及两边各自的接法、通道改号与时间挪动。

    参数:
        details (dict): 比对的全部内容。
        sides (Sequence): 两边的can_compare._Side。
        folder (Path): 结果文件夹。
    返回: [(标签, 值), ...]，标签与文本报告里的相同；没有写的项值为None。异常: 无。
    """
    # 设备未知时是pending这个内部取值，不显示。
    device = details['device_label'] if details['device_label'] != 'pending' else None
    joined = [(side.name, file_merge_choice(side.plan.sources[0].config)) for side in sides if len(side.files) > 1]
    rows = [('device', device), ('input', list(details['inputs'])), ('output folder', str(folder)), *_rule_lines(details),
            ('file order', [f'{name}: {MERGE_WORDS.get(merge, merge)}' for name, merge in joined])]
    for key, label in (('channel_map', 'channel map'), ('time_shift', 'time shift')):
        rows.append((label, [f'{side.name}: {line}' for side in sides
                             for line in option_lines(side.options.record([spec.path for spec in side.direct.files]), key) or ()]))
    return rows


def _count_section(details: dict, text_report: Path, folder: Path) -> Section:
    """“计数”一块：相同的帧对与四类差异各多少，有差异的报文各一行。

    参数:
        details (dict): 比对的全部内容。
        text_report (Path): 文本报告的绝对路径，报文太多列不下时指向它。
        folder (Path): 结果文件夹，链接相对于它。
    返回: Section。异常: 无。
    """
    counts = details['counts']
    facts = Facts([('same', count_words(counts['same'], 'frame pair'))] + [(kind, count_text(counts[kind])) for kind in DIFFERENCE_KINDS])
    heads = (Column('channel', True), Column('ID'), Column('type'), Column('A frames', True), Column('B frames', True), Column('only in A', True),
             Column('only in B', True), Column('content', True), Column('time', True))
    return Section('counts', 'Counts', (facts, Table(heads, message_rows(details), ID_ROWS, file_link(text_report, folder),
                                                     title='By message (only messages with differences)')))


def _chart(details: dict, times: dict) -> tuple:
    """差异位置图：横轴是时间，四种差异各一行。

    参数:
        details (dict): 比对的全部内容。
        times (dict): 每类差异的时刻，{差异的写法: DifferenceTimes}。
    返回: (部件列表, 提示列表)；没有差异时都为空，画不成图时只有提示。异常: 无。
    """
    # 段内一帧都没有的文件没有首末时间；有差异时至少有一个文件有。
    files = [item for side in details['sides'] for item in side['files'] if item['first_ns'] is not None]
    if details['identical']:
        return [], []
    # 画图的代码只在有差异时加载：两边相同是常见的结果，不必为它多花加载时间。
    from .figures import ChartRow, block_chart
    dated = {bool(item['dated']) for item in files}
    if len(dated) > 1:
        return [], [NO_CHART]
    rows = [ChartRow(kind, times[kind].items(CHART_ITEMS)) for kind in DIFFERENCE_KINDS]
    chart = block_chart(rows, min(item['first_ns'] for item in files), max(item['last_ns'] for item in files), dated=dated.pop(), limit=CHART_ITEMS,
                        label='When the differences are, one row for each kind of difference')
    return [Figure(chart.markup, 'When the differences are', chart.note)], []


def _rest_words(details: dict, text_report: Path, folder: Path, config: 'str | None') -> tuple:
    """没有要全部差异表、差异又列不下时，明细表下面接着写的一句话：文本报告里还有多少，怎样得到全部。

    参数:
        details (dict): 比对的全部内容；其中的differences就是文本报告列出的那些（最多1000处）。
        text_report (Path): 文本报告的绝对路径。
        folder (Path): 结果文件夹，链接相对于它。
        config (str | None): 比对配置文件的路径；用配置文件时差异表要在配置里打开，命令行上不能给。
    返回: 几段文字与链接，直接相连，见page.TableWriter.close。异常: 无。
    """
    listed, total = len(details['differences']), sum(details['counts'][kind] for kind in DIFFERENCE_KINDS)
    amount = 'all of them' if listed == total else f'the first {count_text(listed)}'
    switch = 'add --differences-csv' if config is None else 'set differences_csv: true under compare in the config file'
    return file_link(text_report, folder), f' lists {amount}; {switch} to write all of them to a CSV file.'


def write_comparison_report(folder: Path, suffix: str, details: dict, *, sides: Sequence, times: dict, text_report: Path, table: 'Path | None',
                            clock: TaskClock, formats: Sequence, config: 'str | None') -> Path:
    """写出比对报告的HTML文件。

    参数:
        folder (Path): 结果文件夹的绝对路径；要求了全部差异表时它已经在里面、写完并关闭。
        suffix (str): 本次运行的时间后缀，与文本报告相同。
        details (dict): 比对的全部内容，见can_compare.CompareResult.details。
        sides (Sequence): 两边的can_compare._Side，取文件的接法、通道改号与时间挪动。
        times (dict): 每类差异的时刻，{差异的写法: results.frame_compare.DifferenceTimes}。
        text_report (Path): 文本报告的绝对路径，这时还没有写出。
        table (Path | None): 全部差异表的绝对路径；没有要求时为None。
        clock (TaskClock): 从比对开始时计时的时钟。
        formats (Sequence): 两边各文件的种类（sources.frame_kinds.frame_kind的结果），各为一个列表。
        config (str | None): 比对配置文件的绝对路径；没有用配置文件时为None。
    返回: HTML文件的绝对路径。
    异常: FileExistsError为已有同名文件；OSError为写不出或查不到差异表的大小。传出前写了一半的文件已删除。
    """
    total = sum(details['counts'][kind] for kind in DIFFERENCE_KINDS)
    figures, notes = _chart(details, times)
    heads = (Column('#', True), Column('difference'), Column('time'), Column('A (file #frame)'), Column('B (file #frame)'), Column('channel', True),
             Column('ID'), Column('details'))
    listed = Table(heads, islice(difference_rows(details), DIFFERENCE_ROWS), DIFFERENCE_ROWS, None if table is None else file_link(table, folder),
                   title='The differences one by one', total=total, advice=_rest_words(details, text_report, folder, config))
    hint = _hint(details)
    notes = ([] if hint is None else [hint]) + notes + [f"{side['name']}: {note}" for side in details['sides'] for note in side['file_merge_notes']]
    content = ReportContent(
        task='can compare', result=State(_result_words(details), 'good' if details['identical'] else 'bad'),
        created=datetime.fromisoformat(details['created']), version=software_version(),
        run=RunInfo(clock.stop(), config, current_command(), sides[0].plan.execution.process_count), inputs=_inputs(details, formats),
        settings=tuple(_settings(details, sides, folder)), outputs=() if table is None else (OutputFile(table, table.stat().st_size, total),),
        notes=tuple(notes), records=(text_report,),
        sections=(_count_section(details, text_report, folder), Section('differences', 'Differences', (*figures, listed))))
    return write_report(folder / report_name('can compare', suffix), content)
