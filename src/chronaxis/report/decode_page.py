"""`chronaxis can decode`的HTML报告（HTML-REPORT-01/B2）。

2026-12-28 | [school] liuyaoze。
输入: 解码记录用的同一份字典（can_decode.DecodeResult.details）；各信号的说明取自写说明表<名称>_signals.csv的同一批
    results.frame_decoding.DecodedColumn（写MF4时没有说明表，这些内容也在）；另加运行时间、输入文件的格式、配置文件路径与进程数。
输出: 结果文件夹里的decode_report_<时间后缀>.html。
内容: 共有的七块之外，有“帧数”（读到、解出、按原因跳过，按报文列出跳过的帧）与“信号”两块；输出文件表多列数与精确的字节数。
约束: 不读输入文件，也不回头读写出的表；不改变任何数值。信号表与跳过的报文表有行数上限，完整内容分别在说明表与解码记录里。
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from .common import (ID_ROWS, OutputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, file_format, file_link, input_file,
                     report_name, write_report)
from .page import Column, Facts, Section, State, Table
from .._version import software_version
from ..can_convert import filter_words, option_lines
from ..planning.frame_signals import frame_id_text
from ..results.readable_text import MERGE_WORDS, count_text, time_text

# 按报文列出的几种跳过：记录里frames的键 -> (总数一行的标签, 总数后面的说明, 表里“原因”一列的文字)。
_LISTED = {
    'not_in_dbc': ('not in the DBC', 'of messages not in the DBC', 'not in the DBC'),
    'shorter_than_dbc': ('short frames', 'shorter than the DBC; the signals in the bytes that are there were taken', 'shorter than the DBC'),
    'longer_than_dbc': ('long frames', 'longer than the DBC', 'longer than the DBC'),
    'unknown_page': ('mux pages', 'with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages '
                     'have no value in these frames', 'multiplexer page not in the DBC'),
}
# 只有总数的几种跳过：键 -> (标签, 总数后面的说明)。
_COUNTED = {
    'no_dbc_channel': ('no DBC', 'on channels without a DBC'),
    'not_chosen': ('not chosen', 'of DBC messages not in messages or signals'),
    'error': ('error frames', '(error frames carry no signals)'),
    'remote': ('remote frames', '(remote frames carry no signals)'),
}


def decoded_words(details: dict) -> str:
    """一句话结果，与命令结束时屏幕第一行说的相同。

    参数: details (dict): 解码记录的内容。返回: 例如'decoded: 22 frames read, 18 decoded -> 14 signals in 1 CSV file'。异常: 无。
    """
    frames, tables = details['frames'], len(details['tables'])
    signals = count_words(details['signals'] - details['signals_without_values'], 'signal')
    return (f"decoded: {count_words(frames['read'], 'frame')} read, {count_text(frames['decoded'])} decoded -> {signals} in "
            + count_words(tables, 'MF4 file' if details['format'] == 'mf4' else 'CSV file'))


def _settings(details: dict) -> list:
    """“设置”一块。

    参数: details (dict): 解码记录的内容。返回: [(标签, 值), ...]，标签与解码记录里的相同；没有写的项值为None。异常: 无。
    """
    values = ('raw codes with their conversion' if details['format'] == 'mf4'
              else details['values'] + (', with date and time columns' if details['datetime'] else ''))
    # 设备未知时记录里是pending这个内部取值，不显示。
    device = details['device_label'] if details['device_label'] != 'pending' else None
    span = details['range']
    return [('device', device), ('input', list(details['inputs'])), ('output folder', details['output']), ('values', values),
            ('file order', MERGE_WORDS.get(details['file_merge'], details['file_merge'])),
            ('filter', filter_words(details['filter']) if 'filter' in details else None),
            ('channel map', option_lines(details, 'channel_map')), ('time shift', option_lines(details, 'time_shift')),
            ('range', f"{span['start'] or ''} ~ {span['end'] or ''}".strip() if span else None),
            ('date line', time_text(details['date_line_ns'], True))]


def _frame_section(details: dict, record: Path, folder: Path) -> Section:
    """“帧数”一块：读到、解出、按原因跳过的帧数；按报文列出的几种各占一行。

    参数:
        details (dict): 解码记录的内容。
        record (Path): 解码记录的绝对路径，报文太多列不下时指向它。
        folder (Path): 结果文件夹，链接相对于它。
    返回: Section。异常: 无。
    """
    frames = details['frames']
    facts = [('frames read', count_text(frames['read'])), ('decoded', count_text(frames['decoded']))]
    facts += [(label, count_words(sum(item['frames'] for item in frames[key]), 'frame') + ' ' + words)
              for key, (label, words, _) in _LISTED.items() if frames[key]]
    facts += [(label, count_words(frames[key], 'frame') + ' ' + words) for key, (label, words) in _COUNTED.items() if frames[key]]

    def rows():
        """逐个给出有帧被跳过（或只解出一部分）的报文。参数: 无。返回: 迭代器，每项(原因, 报文, 帧数)。异常: 无。"""
        for key, (_, _, reason) in _LISTED.items():
            for item in frames[key]:
                # DBC里没有的报文只知道ID与通道，其余几种记录的是报文名。
                message = item['message'] if 'message' in item else f"{frame_id_text(item['frame_id'])} on channel {item['channel']}"
                yield reason, message, count_text(item['frames'])

    return Section('frames', 'Frames', (Facts(facts), Table((Column('why'), Column('message'), Column('frames', True)), rows(), ID_ROWS,
                                                            file_link(record, folder))))


def _signal_section(details: dict, columns: Sequence, folder: Path) -> Section:
    """“信号”一块：每个信号一行，先后与说明表相同。

    参数:
        details (dict): 解码记录的内容。
        columns (Sequence): 全部信号的DecodedColumn，按列的先后，包括一次也没取到值的。
        folder (Path): 结果文件夹，链接相对于它。
    返回: Section；分成几个文件时另有一列写信号在哪个文件里。异常: 无。
    """
    listing = file_link(folder / details['signal_list'], folder) if details.get('signal_list') else None
    temporary = details.get('temporary_bytes')
    facts = Facts([('signals', f"{details['signals']} ({details['signals_without_values']} without values)"), ('signal list', listing),
                   ('split', details['split']['reason'] if details.get('split') else None),
                   ('temporary', None if temporary is None else f'{count_words(temporary, "byte")} used while decoding, deleted')])
    several = len(details['tables']) > 1

    def rows():
        """逐个信号给出一行。参数: 无。返回: 迭代器，每项与下面的列一一对应。异常: 无。"""
        for column in columns:
            # 没有DBC文件名的是按字节和位定位的信号，写法与说明表相同。
            cells = (column.name, column.message.name if column.message is not None else None, frame_id_text(column.frame_id), column.channel,
                     column.dbc or 'bits', column.unit, count_text(column.count) if column.count else 'no values')
            yield cells + (list(column.files),) if several else cells

    heads = (Column('signal'), Column('message'), Column('ID'), Column('channel', True), Column('DBC'), Column('unit'), Column('values', True))
    return Section('signals', 'Signals', (facts, Table(heads + (Column('file'),) if several else heads, rows(), ID_ROWS, listing)))


def _outputs(details: dict, folder: Path) -> tuple:
    """“输出文件”表的各行与另加的列。

    参数:
        details (dict): 解码记录的内容。
        folder (Path): 结果文件夹，输出文件已经在里面。
    返回: (OutputFile元组, 另加各列的表头元组)；MF4写组数与记录数，CSV写列数与行数，说明表排在最后。异常: OSError为查不到说明表的大小。
    """
    mf4, dated = details['format'] == 'mf4', details['time_basis'] == 'recorded'
    rows = [OutputFile(folder / item['file'], item['bytes'], item['records' if mf4 else 'rows'], 'record' if mf4 else 'row',
                       time_text(item['first_ns'], dated), time_text(item['last_ns'], dated),
                       (count_text(item['groups' if mf4 else 'columns']), count_text(item['bytes']))) for item in details['tables']]
    if details.get('signal_list'):
        path = folder / details['signal_list']
        size = path.stat().st_size
        rows.append(OutputFile(path, size, details['signals'], 'row', extra=(None, count_text(size))))
    return tuple(rows), ('groups' if mf4 else 'columns', 'bytes')


def write_decode_report(folder: Path, suffix: str, details: dict, columns: Sequence, *, record: Path, clock: TaskClock, formats: Sequence,
                        config: 'str | None', processes: int) -> Path:
    """写出解码报告。

    参数:
        folder (Path): 结果文件夹的绝对路径，输出文件已经在里面。
        suffix (str): 本次运行的时间后缀，与解码记录相同。
        details (dict): 解码记录的内容，见can_decode.DecodeResult.details。
        columns (Sequence): 全部信号的results.frame_decoding.DecodedColumn，按列的先后。
        record (Path): 解码记录的绝对路径，这时还没有写出。
        clock (TaskClock): 从解码开始时计时的时钟。
        formats (Sequence): 各输入文件的种类（sources.frame_kinds.frame_kind的结果），与details['files']一一对应。
        config (str | None): 解码配置文件的绝对路径；没有用配置文件时为None。
        processes (int): 最多用几个进程。
    返回: 报告的绝对路径。
    异常: FileExistsError为已有同名文件；OSError为写不出或查不到输出文件的大小。传出前写了一半的报告已删除。
    """
    outputs, titles = _outputs(details, folder)
    content = ReportContent(
        task='can decode', result=State(decoded_words(details), 'good'), created=datetime.fromisoformat(details['created']),
        version=software_version(), run=RunInfo(clock.stop(), config, current_command(), processes),
        inputs=tuple(input_file(path, file_format(kind, path)) for path, kind in zip(details['files'], formats, strict=True)),
        dbc_files=tuple(f"channel {item['channel']}: {item['path']}" for item in details['dbc']), settings=tuple(_settings(details)),
        outputs=outputs, output_columns=titles, notes=tuple(details['file_merge_notes']), records=(record,),
        sections=(_frame_section(details, record, folder), _signal_section(details, columns, folder)))
    return write_report(folder / report_name('can decode', suffix), content)
