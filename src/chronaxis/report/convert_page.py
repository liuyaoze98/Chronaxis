"""`chronaxis can convert`的HTML报告（HTML-REPORT-01/B1）。

2026-12-28 | [school] liuyaoze。
输入: 转换记录用的同一份字典（can_convert.ConvertResult.details），另加字典里没有的几样——运行时间、输入文件的格式、配置文件与DBC路径、
    进程数，以及写了筛选条件时各时间段筛选前后的帧数。
输出: 结果文件夹里的conversion_report_<时间后缀>.html。
内容: 共有的七块之外，有“时间段”“筛选”“改写”“校正”四块，没有写的不出现；输出文件表多出自哪些源文件、哪个时间段、时间按什么写，
    ASC另有日期行。转换记录里有的每一项这里都有，文字由can_convert与frame_protection里排转换记录的同一批函数给出。
约束: 不读输入文件，只查输入与输出文件的大小；不改变任何数值。
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from .common import OutputFile, ReportContent, RunInfo, TaskClock, current_command, file_format, input_file, report_name, write_report
from .page import Column, Facts, Notes, Section, State, Table
from .._version import software_version
from ..can_convert import edit_rows, filter_words, option_lines, piece_words, table_lines
from ..results.readable_text import BASIS_WORDS, MERGE_WORDS, count_text, time_text

# 改写表里单独成列的计数与说明（标签由edit_rows给出）；其余的标签是各种跳过的原因与少见的说明，合写在后面两列里。
_EDIT_COLUMNS = ('frames hit', 'changed', 'already set', 'max rounding', 'values', 'first change', 'last change')
_EDIT_NOTES = ('unused points', 'note')


def _plural(count: int, words: str) -> str:
    """个数加单位，写法与命令结束时屏幕上的相同（没有千位分隔）。参数: count (int): 个数；words (str): 单数形式的单位。返回: 例如'3 BLF files'。异常: 无。"""
    return f'{count} {words}' + ('' if count == 1 else 's')


def converted_words(document: dict) -> str:
    """一句话结果，与命令结束时屏幕第一行说的相同。

    参数: document (dict): 转换记录的内容。返回: 例如'converted: 10 source files -> 1 BLF file'。异常: 无。
    """
    return ('converted: ' + _plural(len(document['files']), 'source file') + ' -> '
            + _plural(len(document['outputs']), document['format'].upper() + ' file'))


def _dated(item: dict) -> bool:
    """一个输出文件的时间有没有日期。参数: item (dict): 转换记录里outputs的一项。返回: bool。异常: 无。"""
    return item['time_basis'] in ('recorded', 'capture_date')


def _settings(document: dict) -> list:
    """“设置”一块。

    参数: document (dict): 转换记录的内容。返回: [(标签, 值), ...]，标签与转换记录里的相同；没有写的项值为None。异常: 无。
    """
    layout = 'one file per source file' if document['split'] else 'merged into one file'
    # 设备未知时记录里是pending这个内部取值，不显示。
    device = document['device_label'] if document['device_label'] != 'pending' else None
    return [('device', device), ('input', list(document['inputs'])), ('output folder', document['output']),
            ('output format', f"{document['format'].upper()}, {layout}"),
            ('file order', MERGE_WORDS.get(document['file_merge'], document['file_merge'])),
            ('filter', filter_words(document['filter']) if 'filter' in document else None),
            ('channel map', option_lines(document, 'channel_map')), ('time shift', option_lines(document, 'time_shift')),
            ('pieces', piece_words(document))]


def _range_section(document: dict) -> Section:
    """“时间段”一块：每段的名字、起点与终点（照用户的写法）、写出了多少帧。

    参数: document (dict): 转换记录的内容。返回: Section；没有截取时没有内容。异常: 无。
    """
    frames = {}
    for item in document['outputs']:
        frames[item['range']] = frames.get(item['range'], 0) + item['frames']
    rows = ((item['name'] or 'range', item['start'] or 'no limit', item['end'] or 'no limit', count_text(frames.get(item['name'], 0)))
            for item in document['ranges'])
    return Section('ranges', 'Time ranges', (Table((Column('range'), Column('start (included)'), Column('end (not included)'),
                                                    Column('frames written', True)), rows),))


def _filter_section(document: dict, filtered: 'Sequence | None') -> Section:
    """“筛选”一块：条件，以及筛选前后的帧数；截了几段时每段一行。

    参数:
        document (dict): 转换记录的内容。
        filtered (Sequence | None): 各时间段(筛选前的帧数, 筛选后的帧数)，与截取的段一一对应，没有截取时只有一项；没有写筛选条件时为None。
    返回: Section；没有写筛选条件时没有内容。异常: 无。
    """
    if filtered is None:
        return Section('filter', 'Filter', ())
    facts = [('filter', filter_words(document['filter']))]
    if len(filtered) == 1:
        # 截了一段时，两个数都只算这一段里的帧。
        before, after = filtered[0]
        place = ' in the time range' if document['ranges'] else ''
        return Section('filter', 'Filter', (Facts(facts + [('frames before' + place, count_text(before)), ('frames after' + place, count_text(after))]),))
    rows = ((item['name'], count_text(before), count_text(after)) for item, (before, after) in zip(document['ranges'], filtered))
    return Section('filter', 'Filter', (Facts(facts), Table((Column('range'), Column('frames before the filter', True),
                                                             Column('frames after the filter', True)), rows)))


def _edit_cells(item: dict, dated: bool) -> tuple:
    """改写表的一行。

    参数:
        item (dict): 转换记录里edits的一项，或分析清单里frame_edits的一项。
        dated (bool): 写出的时间有没有日期。
    返回: 各格，先后与edit_section的列相同；转换记录里这条改写下面的每一行都在其中一格里。异常: 无。
    """
    rows = [(label, text) for label, text in edit_rows(item['frames'], dated) if text is not None]
    values = dict(rows)
    skipped = [f'{label}: {text}' for label, text in rows if label not in _EDIT_COLUMNS + _EDIT_NOTES]
    # 同一个标签（note）可能出现不止一次，所以逐行取，不从字典里取。
    notes = [text if label == 'note' else f'{label}: {text}' for label, text in rows if label in _EDIT_NOTES]
    if item.get('note'):
        # 分析里按规则改写时，对这一条另有的提醒；转换没有。
        notes.append(item['note'])
    missing = None
    if item.get('not_corrected'):
        # 打开校正而这条改写的报文没写在protection里时注明未校正。那个模块较大，只在用得到时加载。
        from ..results.frame_protection import not_corrected_text
        missing = not_corrected_text(item)
    return (item['text'], *(values.get(label) for label in _EDIT_COLUMNS[:3]), skipped or None,
            *(values.get(label) for label in _EDIT_COLUMNS[3:]), notes + ([missing] if missing else []) or None)


def edit_section(document: dict, dated: bool) -> Section:
    """“改写”一块：用到的取值文件、关于计数器与校验码的说明，以及每条改写一行；转换与分析的报告共用。

    参数:
        document (dict): 转换记录的内容；分析时是同样写法的edits、edit_tables与edit_note三项。
        dated (bool): 写出的时间有没有日期。
    返回: Section；没有改写时没有内容。异常: 无。
    """
    if 'edits' not in document:
        return Section('edits', 'Edits', ())
    columns = (Column('edit'), Column('frames hit', True), Column('changed', True), Column('already set', True), Column('other counts'),
               Column('max rounding'), Column('values written'), Column('first change'), Column('last change'), Column('note'))
    return Section('edits', 'Edits', (Facts([('edits', count_text(len(document['edits']))), ('edit table', table_lines(document)),
                                             ('note', document['edit_note'])]),
                                      Table(columns, (_edit_cells(item, dated) for item in document['edits']))))


def protection_section(document: dict) -> Section:
    """“校正”一块：每个报文一行，计数器、校验码各处理了多少帧，原文件里有多少对不上；多半写错了算法时用醒目的颜色提醒。转换与分析的报告共用。

    参数: document (dict): 转换记录的内容；分析时是同样写法的protection一项。返回: Section；没有打开校正时没有内容。异常: 无。
    """
    items = document.get('protection', ())
    if not items:
        return Section('protection', 'Counters and checksums', ())
    # 那个模块较大，只在打开了校正时加载。
    from ..results.frame_protection import protection_rows
    counts = [dict(protection_rows(item['frames'])) for item in items]
    # “太短”只在有这样的帧时才有，都没有时不留一列空白。
    labels = [label for label in ('checksum', 'counter', 'too short', 'source file') if any(label in values for values in counts)]
    rows = ((item['text'], *(values.get(label) for label in labels)) for item, values in zip(items, counts))
    return Section('protection', 'Counters and checksums',
                   (Notes([State(item['warning'], 'warning') for item in items if item['warning']]),
                    Table((Column('message'), *(Column(label) for label in labels)), rows)))


def _outputs(document: dict, folder: Path) -> tuple:
    """“输出文件”表的各行与另加的列。

    参数:
        document (dict): 转换记录的内容。
        folder (Path): 结果文件夹，输出文件已经在里面。
    返回: (OutputFile元组, 另加各列的表头元组)。没有起名的时间段、不是ASC时的日期行整列不出现。异常: OSError为查不到输出文件的大小。
    """
    files = document['outputs']

    def source(item: dict) -> str:
        """出自哪些源文件，写法与转换记录相同。参数: item (dict): 一个输出文件。返回: 文件名；不止一个时写个数与首尾两个。异常: 无。"""
        names = item['sources']
        return names[0] if len(names) == 1 else f'{len(names)} files ({names[0]} ... {names[-1]})'

    columns = [('sources', [source(item) for item in files]), ('range', [item['range'] for item in files]),
               ('date line', [time_text(item['date_line_ns'], True) if document['format'] == 'asc' else None for item in files]),
               ('times', [BASIS_WORDS.get(item['time_basis'], item['time_basis']) for item in files])]
    columns = [(title, values) for title, values in columns if any(value is not None for value in values)]
    rows = []
    for index, item in enumerate(files):
        path = folder / item['file']
        rows.append(OutputFile(path, path.stat().st_size, item['frames'], 'frame', time_text(item['first_ns'], _dated(item)),
                               time_text(item['last_ns'], _dated(item)), tuple(values[index] for _, values in columns)))
    return tuple(rows), tuple(title for title, _ in columns)


def write_conversion_report(folder: Path, suffix: str, document: dict, *, record: Path, clock: TaskClock, formats: Sequence,
                            config: 'str | None', dbc_files: Sequence, processes: int, filtered: 'Sequence | None') -> Path:
    """写出转换报告。

    参数:
        folder (Path): 结果文件夹的绝对路径，输出文件已经在里面。
        suffix (str): 本次运行的时间后缀，与转换记录相同。
        document (dict): 转换记录的内容，见can_convert.ConvertResult.details。
        record (Path): 转换记录的绝对路径，这时还没有写出。
        clock (TaskClock): 从转换开始时计时的时钟。
        formats (Sequence): 各输入文件的种类（sources.frame_kinds.frame_kind的结果），与document['files']一一对应。
        config (str | None): 转换配置文件的绝对路径；没有用配置文件时为None。
        dbc_files (Sequence): 用到的DBC，每个通道一条文字，例如'channel 1: C:/data/car.dbc'。
        processes (int): 最多用几个进程。
        filtered (Sequence | None): 各时间段(筛选前的帧数, 筛选后的帧数)；没有写筛选条件时为None。
    返回: 报告的绝对路径。
    异常: FileExistsError为已有同名文件；OSError为写不出或查不到输出文件的大小。传出前写了一半的报告已删除。
    """
    outputs, columns = _outputs(document, folder)
    dated = bool(document['outputs']) and _dated(document['outputs'][0])
    content = ReportContent(
        task='can convert', result=State(converted_words(document), 'good'), created=datetime.fromisoformat(document['created']),
        version=software_version(), run=RunInfo(clock.stop(), config, current_command(), processes),
        inputs=tuple(input_file(path, file_format(kind, path)) for path, kind in zip(document['files'], formats, strict=True)),
        dbc_files=tuple(dbc_files), settings=tuple(_settings(document)), outputs=outputs, output_columns=columns,
        notes=tuple(document['file_merge_notes']), records=(record,),
        sections=(_range_section(document), _filter_section(document, filtered), edit_section(document, dated), protection_section(document)))
    return write_report(folder / report_name('can convert', suffix), content)
