"""`chronaxis inspect --output`的HTML报告（HTML-REPORT-01/D1）。

2026-12-28 | [school] liuyaoze。
输入: input_overview.overview返回的字典，与屏幕文字、JSON输出是同一份；另加运行时间、输入的写法、DBC与CSV的读法。
输出: 结果文件夹里的inspect_report_<时间后缀>.html；这个命令没有运行记录，文件夹里只多这一个文件。
内容: 共有的几块之外，有“各文件”“各文件覆盖的时间”（两个及以上文件时才有）“报文ID”“DBC信号”“测量信号”“CSV的列”几块，
    输入里没有那种内容时不出现。屏幕上有的每一项这里都有，说明文字由input_overview里排屏幕文字的同一批函数给出。
约束: 不读输入文件，只查文件大小；不改变任何数值。覆盖图与交界处的说明只用字典里已有的首末时间。
    报文ID、信号、通道与列各最多列ID_ROWS行，完整内容在--format json的输出里。
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path

from .common import (CHART_ITEMS, ID_ROWS, InputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, input_file, report_name, time_suffix,
                     write_report)
from .page import Column, Facts, Figure, Notes, Section, State, Table
from .._version import software_version
from ..input_overview import FOLLOW_SKIPPED, _short, date_reference, recorded_ns, relation_words, relative_words, same_time_lines, undated_words
from ..results.readable_format import seconds
from ..results.readable_text import MERGE_WORDS, count_text

_ALL = ('The JSON output (--format json) has all of them.',)  # 行数超过上限时说明完整内容在哪里。


def overview_words(document: dict) -> State:
    """一句话结果：读了几个文件，有没有读不出来的。

    参数: document (dict): overview的返回值。返回: State；有文件读不出来时用醒目的颜色，这时命令的退出码是1。异常: 无。
    """
    total, failed = len(document['files']), sum('error' in item for item in document['files'])
    if not failed:
        return State(f"read: {count_words(total, 'file')}", 'good')
    return State(f"read: {count_text(total - failed)} of {count_words(total, 'file')}; {count_text(failed)} could not be read", 'bad' if failed == total else 'warning')


def _names(files: Sequence) -> list:
    """各文件在表与图里的叫法。参数: files (Sequence): overview给出的各文件。返回: 文件名；有别的文件同名时写完整路径，免得分不清。异常: 无。"""
    counts = Counter(Path(item['path']).name for item in files)
    return [item['path'] if counts[Path(item['path']).name] > 1 else Path(item['path']).name for item in files]


def _moment(item: dict, key: str) -> 'str | None':
    """一个文件里记录的首末时间。参数: item (dict): 一个文件的概览；key (str): 'start'或'end'。返回: 文字，没有日期时带单位s；没有这个时间时为None。异常: 无。"""
    recorded = item.get('recorded')
    if recorded is None or recorded[key] is None:
        return None
    return _short(recorded[key]) + ('' if recorded['dated'] else ' s')


def _inputs(document: dict) -> tuple:
    """“输入文件”一块。参数: document (dict): overview的返回值。返回: InputFile元组；读不出来的文件也在里面，格式按扩展名写。异常: 无。"""
    def row(item: dict) -> InputFile:
        """一个文件。参数: item (dict): 概览。返回: InputFile。异常: 无。"""
        format = item.get('format') or Path(item['path']).suffix[1:] or 'unknown'
        if 'messages' not in item:
            # 这张表的首末时间说的是报文；测量文件的时间在“各文件”一块。
            return input_file(item['path'], format.upper())
        return input_file(item['path'], format.upper(), frames=item['records'], first=_moment(item, 'start'), last=_moment(item, 'end'))
    return tuple(row(item) for item in document['files'])


def _file_section(files: Sequence, names: Sequence) -> Section:
    """“各文件”一块：读不出来的文件与原因；报文文件各类帧的个数与通道；记录时间、日期参照与分析时间；信号CSV与测量文件的大概。

    参数:
        files (Sequence): overview给出的各文件。
        names (Sequence): 各文件的叫法，与files一一对应。
    返回: Section。异常: 无。
    """
    pairs = list(zip(names, files))
    failed = Table((Column('file'), Column('why it could not be read')), ((name, State(item['error'], 'bad')) for name, item in pairs if 'error' in item))
    pairs = [(name, item) for name, item in pairs if 'error' not in item]
    # 只有MF4文件会有没读的内容（例如LIN帧），都没有时不留一列空白。
    partly = any(item.get('not_read') for _, item in pairs)
    frames = Table((Column('file'), Column('records', True), Column('data frames', True), Column('CAN FD', True), Column('remote', True), Column('error', True),
                    Column('extended', True), Column('frames on each channel'), *((Column('not read'),) if partly else ())),
                   ((name, *(count_text(item[key]) for key in ('records', 'data_frames', 'fd_frames', 'remote_frames', 'error_frames', 'extended_frames')),
                     [f"channel {entry['channel']}: {count_text(entry['frames'])}" for entry in item['channels']],
                     *(([f'{count_text(count)} {what}' for what, count in item.get('not_read', {}).items()],) if partly else ())) for name, item in pairs if 'messages' in item),
                   title='CAN frames')

    def time_rows() -> Iterator:
        """各文件的时间。参数: 无。返回: 迭代器，每项与下面的列一一对应。异常: 无。"""
        for name, item in pairs:
            if 'recorded' in item:
                # 一条记录都没有的文件说不出时间从哪里起算；有记录而不知道何时结束的（几组混写的测量文件）照实说明。
                empty = item['recorded']['start'] is None
                origin = 'no frames in the file' if empty and 'messages' in item else 'no records in the file' if empty else \
                    date_reference(item) if item['recorded']['dated'] else undated_words(item)
                end = _moment(item, 'end') or (None if empty else 'not known')
                yield name, _moment(item, 'start'), end, origin, item['first_s'], item['last_s']
    times = Table((Column('file'), Column('recorded from'), Column('recorded to'), Column('where the recorded time comes from'),
                   Column('analysis time from (s)', True), Column('analysis time to (s)', True)), time_rows(), title='Times')
    measured = Table((Column('file'), Column('MDF version'), Column('groups', True), Column('channels', True)),
                     ((name, item['version'], count_text(len(item['groups'])), count_text(sum(len(group['channels']) for group in item['groups'])))
                      for name, item in pairs if 'version' in item), title='Measurement files')
    tables = Table((Column('file'), Column('rows', True), Column('columns', True)),
                   ((name, count_text(item['rows']), count_text(len(item['columns']))) for name, item in pairs if 'columns' in item), title='Decoded signal CSV files')
    words = [text for _, item in pairs if 'messages' in item for text in relative_words(item)]
    if any('recorded' in item for _, item in pairs):
        words = ['write domain and offset in the config with the analysis time', *dict.fromkeys(words)]
    return Section('files', 'Files', (failed, frames, times, Notes(words), measured, tables))


def _joins(document: dict, names: dict) -> list:
    """两个及以上文件时，各文件与前一个文件的时间关系。

    参数: document (dict): overview的返回值；names (dict): 路径到叫法。
    返回: [(文件的概览, 叫法, 与前一个文件的关系或None, move_to_follow要挪多少秒或None), ...]。异常: 无。
    两个及以上报文文件时，它们的关系字典里已经算好，与屏幕上的相同；其余文件（测量信号文件，或只有一个报文文件时的全部文件）
    字典里没有，按给的先后用同样的算法从首末时间算，接在后面。
    """
    overviews = {item['path']: item for item in document['files'] if 'recorded' in item}
    rows = []
    for index, entry in enumerate(document['volumes']['files'] if 'volumes' in document else ()):
        rows.append((overviews[entry['path']], names[entry['path']], relation_words(entry['after_previous_s']) if index else None,
                     entry['move_to_follow_s'] if index else None))
    previous = None
    for item in [item for item in overviews.values() if 'volumes' not in document or 'messages' not in item]:
        recorded = item['recorded']
        relation = None
        if previous is not None:
            known = previous['dated'] and recorded['dated'] and previous['end'] is not None and recorded['start'] is not None
            relation = (relation_words(seconds(recorded_ns(recorded['start'], True) - recorded_ns(previous['end'], True))) if known
                        else 'cannot be compared with the previous volume: no date, no records or an unknown end')
        rows.append((item, names[item['path']], relation, None))
        previous = recorded
    return rows


def _coverage_section(document: dict, names: Sequence) -> Section:
    """“各文件覆盖的时间”一块：图上每个文件占时间轴的哪一段，表里写交界处的重叠或空档，以及分析与转换时怎样衔接。

    参数:
        document (dict): overview的返回值。
        names (Sequence): 各文件的叫法，与document['files']一一对应。
    返回: Section；只有一个文件时没有内容。异常: 无。
    没有日期的文件，时间是从它自己开头数的秒数，与别的文件不在一把尺子上，不画进图里并说明。
    """
    timed = [(item, name) for item, name in zip(document['files'], names) if 'recorded' in item]
    if len(timed) < 2:
        return Section('coverage', 'When each file was recorded', ())
    parts, notes = [], []
    drawn = [(item['recorded'], name) for item, name in timed if item['recorded']['dated'] and item['recorded']['start'] is not None and item['recorded']['end'] is not None]
    if len(drawn) > 1:
        # 画图的代码只在有图要画时加载。
        from .figures import ChartRow, block_chart
        spans = [(recorded_ns(recorded['start'], True), recorded_ns(recorded['end'], True)) for recorded, _ in drawn]
        chart = block_chart([ChartRow(name, (span,), 'file') for (_, name), span in zip(drawn, spans)], min(first for first, _ in spans), max(last for _, last in spans),
                            dated=True, limit=CHART_ITEMS, label='When each file was recorded, one row for each file')
        parts.append(Figure(chart.markup))
    left = [name for item, name in timed if not any(item['recorded'] is recorded for recorded, _ in drawn)] if len(drawn) > 1 else []
    if left:
        notes.append('Not in the chart, because the file has no date, no records or an unknown end: ' + ', '.join(left))
    elif len(drawn) < 2:
        notes.append('No chart: fewer than two files have a date and a known start and end, so there is nothing to put on one time axis.')
    rows = _joins(document, dict(zip((item['path'] for item in document['files']), names)))
    moved = any(shift is not None for *_, shift in rows)
    heads = (Column('no.', True), Column('file'), Column('recorded from'), Column('recorded to'), Column('compared with the previous file'))
    parts.append(Table(heads + (Column('moved by move_to_follow (s)', True),) if moved else heads,
                       ((number, name, _moment(item, 'start'), _moment(item, 'end'), relation) + ((shift,) if moved else ())
                        for number, (item, name, relation, shift) in enumerate(rows, 1)), title='In the given order'))
    if 'volumes' in document:
        volumes, follow = document['volumes'], document['volumes']['move_to_follow']
        plain = ('chronaxis run and can convert stop with this error: ' + volumes['error'] if volumes['error'] is not None
                 else f"chronaxis run and can convert use {MERGE_WORDS[volumes['file_merge']]}")
        shifted = FOLLOW_SKIPPED if follow['skipped'] else None if follow['error'] is None else 'they stop with this error: ' + follow['error']
        parts.append(Facts([('without file_merge', plain), ('with file_merge: move_to_follow', shifted)]))
        notes += [*volumes['notes'], *('\n'.join(same_time_lines(item)) for item in volumes['same_time']),
                  *(note for note in follow['notes'] if note.startswith('Warning:'))]
    return Section('coverage', 'When each file was recorded', (*parts, Notes(notes)))


def _file_columns(pairs: Sequence) -> tuple:
    """几个文件的内容放在一张表里时，表的第一列写是哪个文件；只有一个文件时不要这一列。

    参数: pairs (Sequence): (叫法, 概览)，只含有这种内容的文件。返回: (第一列的Column元组, {叫法: 第一格的元组})；只有一个文件时两样都是空元组。异常: 无。
    """
    many = len(pairs) > 1
    return (Column('file'),) if many else (), {name: (name,) if many else () for name, _ in pairs}


def _id_section(pairs: Sequence) -> Section:
    """“报文ID”一块：每个文件里每个通道上的每个ID一行。

    参数: pairs (Sequence): (叫法, 概览)，只含报文文件。返回: Section；一帧数据帧都没有时没有内容。异常: 无。
    """
    first, cells = _file_columns(pairs)
    decoded = any('dbc_message' in message for _, item in pairs for message in item['messages'])
    failed = any(message.get('decode_errors') for _, item in pairs for message in item['messages'])

    def rows() -> Iterator:
        """逐个ID给出一行。参数: 无。返回: 迭代器，每项与下面的列一一对应。异常: 无。"""
        for name, item in pairs:
            for message in item['messages']:
                kind = ('extended' if message['extended'] else 'standard') + (', FD' if message['fd'] else '')
                # 没给这个通道的DBC时不写报文名；给了而DBC里没有这个ID时写明。
                known = (message['dbc_message'] or 'not in the DBC') if 'dbc_message' in message else None
                yield (*cells[name], message['channel'], message['frame_id'], kind, *((known,) if decoded else ()), count_text(message['count']), message['first_s'],
                       message['last_s'], message['min_interval_ms'], message['max_interval_ms'], ', '.join(map(str, message['dlc'])),
                       *((count_text(message['decode_errors']) if message.get('decode_errors') else None,) if failed else ()))
    heads = (*first, Column('channel', True), Column('ID'), Column('type'), *((Column('DBC message'),) if decoded else ()), Column('frames', True),
             Column('first (s)', True), Column('last (s)', True), Column('shortest period (ms)', True), Column('longest period (ms)', True), Column('DLC'),
             *((Column('decode failed (frames)', True),) if failed else ()))
    return Section('ids', 'CAN IDs', (Table(heads, rows(), ID_ROWS, advice=_ALL),))


def _signal_section(pairs: Sequence) -> Section:
    """“DBC信号”一块：每个信号的单位、换算与取值范围；DBC里有而文件里没有的报文。

    参数: pairs (Sequence): (叫法, 概览)，只含报文文件。返回: Section；没有给DBC时没有内容。异常: 无。
    """
    first, cells = _file_columns(pairs)

    def rows() -> Iterator:
        """逐个信号给出一行。参数: 无。返回: 迭代器，每项与下面的列一一对应。异常: 无。"""
        for name, item in pairs:
            for message in item['messages']:
                for signal in message.get('signals', ()):
                    yield (*cells[name], signal['name'], message['dbc_message'], message['frame_id'], message['channel'], 'no unit' if signal['unit_missing'] else signal['unit'],
                           signal['scale'], signal['offset'], 'yes' if signal['choices'] else None, count_text(signal['decoded']), signal['min'], signal['max'])
    heads = (*first, Column('signal'), Column('message'), Column('ID'), Column('channel', True), Column('unit'), Column('scale', True), Column('offset', True),
             Column('value table'), Column('values', True), Column('smallest', True), Column('largest', True))
    missing = Table((*first, Column('DBC'), Column('messages not in the file')),
                    ((*cells[name], 'all channels' if dbc['channel'] == 'all' else f"channel {dbc['channel']}", ', '.join(dbc['messages_not_in_file']))
                     for name, item in pairs for dbc in item.get('dbc', ()) if dbc['messages_not_in_file']), title='In the DBC, but not in the file')
    return Section('signals', 'DBC signals', (Table(heads, rows(), ID_ROWS, advice=_ALL), missing))


def _channel_section(pairs: Sequence) -> Section:
    """“测量信号”一块：MDF文件里的各组与各通道。

    参数: pairs (Sequence): (叫法, 概览)，只含有测量信号的文件。返回: Section；没有这样的文件时没有内容。异常: 无。
    """
    first, cells = _file_columns(pairs)
    broken_groups = any(group['problem'] for _, item in pairs for group in item['groups'])  # 都能用时不留一列空白。
    groups = Table((*first, Column('group', True), Column('name'), Column('records', True), Column('first (s)', True), Column('last (s)', True),
                    Column('usual interval (ms)', True), *((Column('cannot be used'),) if broken_groups else ())),
                   ((*cells[name], group['group'], group['name'], 'not known' if group['records'] is None else count_text(group['records']), group['first_s'], group['last_s'],
                     group['interval_ms'], *((group['problem'],) if broken_groups else ())) for name, item in pairs for group in item['groups']), ID_ROWS, title='Groups', advice=_ALL)

    def rows() -> Iterator:
        """逐个通道给出一行。参数: 无。返回: 迭代器，每项与下面的列一一对应。异常: 无。"""
        for name, item in pairs:
            for group in item['groups']:
                for channel in group['channels']:
                    broken = channel['problem']
                    yield (*cells[name], group['group'], channel['name'], channel['unit'] or (None if broken else 'no unit'), channel['type'], 'yes' if channel['choices'] else None,
                           State('cannot be used: ' + broken, 'warning') if broken else channel['note'])
    channels = Table((*first, Column('group', True), Column('channel'), Column('unit'), Column('type'), Column('value table'), Column('note')), rows(), ID_ROWS,
                     title='Channels', advice=_ALL)
    mixed = any('messages' in item for _, item in pairs)
    return Section('channels', 'Measured signals', (Notes(['read them with source_type: signal_mdf'] if mixed else ()), groups, channels))


def _column_section(pairs: Sequence) -> Section:
    """“CSV的列”一块。参数: pairs (Sequence): (叫法, 概览)，只含已解码信号CSV。返回: Section；没有这样的文件时没有内容。异常: 无。"""
    first, cells = _file_columns(pairs)
    rows = ((*cells[name], column['name'], count_text(column['non_empty']), column['min'], column['max'], column['first']) for name, item in pairs for column in item['columns'])
    return Section('columns', 'CSV columns', (Table((*first, Column('column'), Column('non-empty', True), Column('smallest', True), Column('largest', True), Column('first value')),
                                                    rows, ID_ROWS, advice=_ALL),))


def write_inspect_report(folder: Path, document: dict, *, clock: TaskClock, inputs: Sequence, dbc: 'dict | None', encoding: str, delimiter: str) -> Path:
    """写出输入概况的报告。

    参数:
        folder (Path): 结果文件夹的绝对路径，已经存在。
        document (dict): input_overview.overview的返回值。
        clock (TaskClock): 从命令开始时计时的时钟；停下的时刻也用作报告的生成时间与文件名里的时间后缀。
        inputs (Sequence): 用户在命令行上写的各个输入，原样。
        dbc (dict | None): parse_dbc_options的结果，{通道号或None: Path}；没有给DBC时为空。
        encoding (str): 读CSV用的编码；有CSV时才写。
        delimiter (str): CSV的分隔符；有CSV时才写。
    返回: 报告的绝对路径。
    异常: FileExistsError为已有同名文件；OSError为写不出。传出前写了一半的报告已删除。
    """
    time = clock.stop()
    files, names = document['files'], _names(document['files'])

    def of(key: str) -> list:
        """有某种内容的文件。参数: key (str): 概览里的键，例如'messages'。返回: [(叫法, 概览), ...]，没有时为空。异常: 无。"""
        return [(name, item) for name, item in zip(names, files) if item.get(key)]
    settings = [('input', [str(item) for item in inputs]), ('output folder', str(folder))]
    if of('columns'):
        settings += [('CSV encoding', encoding), ('CSV delimiter', 'tab' if delimiter == '\t' else delimiter)]
    content = ReportContent(
        task='inspect', result=overview_words(document), created=time.finished, version=software_version(), run=RunInfo(time, command=current_command()),
        inputs=_inputs(document), settings=tuple(settings),
        dbc_files=tuple(('all channels' if channel is None else f'channel {channel}') + f': {path}' for channel, path in (dbc or {}).items()),
        notes=tuple(f'{name}: {note}' for name, item in zip(names, files) for note in item.get('notes', ())),
        sections=(_file_section(files, names), _coverage_section(document, names), _id_section(of('messages')), _signal_section(of('messages')),
                  _channel_section(of('groups')), _column_section(of('columns'))))
    return write_report(folder / report_name('inspect', time_suffix(time.finished)), content)
