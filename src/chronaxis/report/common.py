"""所有报告都有的七块内容、报告的文件名与写出（HTML-REPORT-01/A3）。

2026-12-28 | [school] liuyaoze。
输入: 一份与任务类型无关的内容ReportContent，由各任务用已经算好的结果填写；这类任务自己的块放在它的sections里。
输出: 结果文件夹里的一个HTML文件。
流程: content_sections把内容排成固定先后的块（抬头、运行、输入文件、设置、任务自己的块、输出文件、提示、运行记录），
    没有内容的块由page跳过；write_report独占新建文件并写出，中途出错时删掉写了一半的文件，异常原样传出。
文件名: 与运行记录用同一个时间后缀，后缀不在这里产生。can convert、can decode、can compare在开始写之前自己取一次后缀，
    用report_name拼出报告名；inspect、validate、explain没有运行记录，也只写这一个文件，后缀用报告生成的时刻，写法相同；
    run与batch run的名字由results.publication.PublicationNames统一分配（它同时检查重名），把logical_name加进它的名单即可，
    拼出来的名字与report_name相同。
约束: 不读输入文件的内容，只查文件大小；除TaskClock计时外不取当前时间；不改变任何数值。只用标准库。
"""

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
import json
import os
from pathlib import Path
from time import perf_counter_ns
from typing import TextIO

from .page import Column, Facts, Header, Link, Notes, Record, Section, State, Table, write_page
from ..results.readable_text import count_text

# 各类任务的报告：命令 -> (文件名里时间后缀之前的部分, 标题)。
REPORTS = {
    'run': ('run_report', 'Chronaxis analysis report'),
    'batch run': ('batch_report', 'Chronaxis batch report'),
    'can convert': ('conversion_report', 'Chronaxis conversion report'),
    'can decode': ('decode_report', 'Chronaxis decode report'),
    'can compare': ('comparison', 'Chronaxis comparison report'),
    'inspect': ('inspect_report', 'Chronaxis input overview'),
    'validate': ('validate_report', 'Chronaxis configuration check'),
    'explain': ('explain_report', 'Chronaxis configuration explanation'),
}

# 报告里最多写出多少（方案HTML-REPORT-01第八节“上限”）。固定，不做成配置项：再多浏览器打开就慢了，完整内容在旁边的结果文件里。
ID_ROWS = 2000  # 解码的信号表、概况的ID表，以及别的每个报文或信号一行的表，最多几行。
RESULT_ROWS = 10000  # 分析的每张结果表最多几行。
DIFFERENCE_ROWS = 200  # 比对的差异明细最多几行。
CHART_ITEMS = 2000  # 时间线、差异位置图每一行最多单独画几个色块或竖线；更多时整行按像素合并。

# 当前这次命令的(参数文字, 配置文件路径)；没有经过命令行（从Python调用）时两项都是None。只在一次命令的范围内有效，不同线程、任务互不影响。
_COMMAND = ContextVar('chronaxis_report_command', default=(None, None))
# 不用加引号就能照抄回命令行的符号；字母（含中文等）与数字也不用。
_PLAIN = '_.:/\\=+,~-'


def logical_name(task: str) -> str:
    """没有时间后缀的报告名，交给PublicationNames分配带后缀的正式名字。

    参数: task (str): 任务类型，REPORTS的键。返回: 例如'run_report.html'。异常: KeyError为没有这类任务。
    """
    return REPORTS[task][0] + '.html'


def report_name(task: str, suffix: str) -> str:
    """带时间后缀的报告名。

    参数:
        task (str): 任务类型，REPORTS的键。
        suffix (str): 本次运行的时间后缀，与运行记录用的是同一个，例如'20261228_101530_123456'。
    返回: 例如'conversion_report_20261228_101530_123456.html'。异常: KeyError为没有这类任务。
    """
    return f'{REPORTS[task][0]}_{suffix}.html'


def time_suffix(moment: datetime) -> str:
    """没有运行记录的命令（inspect、validate、explain）的报告用的时间后缀，写法与别的结果文件相同。

    参数: moment (datetime): 报告生成的时刻。返回: 例如'20261228_101530_123456'，精确到微秒。异常: 无。
    """
    return moment.strftime('%Y%m%d_%H%M%S_%f')


def show_and_write(document: dict, text: 'str | None', write: Callable, stream: 'TextIO | None' = None) -> None:
    """inspect、validate、explain写了--output时用：先把结果给到屏幕上，再写报告，最后多写一行报告的路径。

    参数:
        document (dict): 命令的JSON内容；写出报告后加上html_report一项。
        text (str | None): 屏幕上的文字；None表示要的是JSON。
        write (Callable): 不带参数，写出报告并返回它的绝对路径。
        stream (TextIO | None): text写到哪里；None为标准输出，配置有错时是错误输出。报告的路径总写到标准输出。
    返回: None。异常: write的异常原样传出；这时结果已经在屏幕上（JSON里没有html_report），读了很久的输入不会白读。
    """
    if text is None:
        try:
            document['html_report'] = str(write())
        finally:
            print(json.dumps(document, ensure_ascii=False, allow_nan=False))
        return
    print(text, file=stream)
    # 这三个命令的文字没有对齐的标签列，标签与路径之间空两格即可。
    print(f'html report  {write()}')


def command_text(arguments: Sequence) -> str:
    """把命令行参数写回一行。

    参数: arguments (Sequence): chronaxis后面的各个参数，已经由系统分好、去掉了引号。
    返回: 例如'chronaxis can convert C:/data/a.blf --name "{source}_cut"'；含空格、花括号等的参数加双引号，里面的双引号写成\\"。异常: 无。
    """
    words = [text if text and all(mark.isalnum() or mark in _PLAIN for mark in text) else '"' + text.replace('"', '\\"') + '"' for text in arguments]
    return ' '.join(['chronaxis', *words])


@contextmanager
def command_line(arguments: 'Sequence | None', config: 'str | Path | None' = None) -> Iterator:
    """命令行入口用它包住一次任务，写报告的代码由current_command、current_config取得参数与配置文件；公开的Python函数因此不必多参数。

    参数:
        arguments (Sequence | None): chronaxis后面的各个参数；None表示不知道，报告里就不写。
        config (str | Path | None): 这次用的配置文件，照用户的写法；写报告的代码自己知道配置文件时不用给。
    返回: 上下文管理器，离开时恢复原来的内容。异常: 里面的异常原样传出。
    """
    token = _COMMAND.set((None if arguments is None else command_text(arguments), None if config is None else str(Path(config).absolute())))
    try:
        yield
    finally:
        _COMMAND.reset(token)


def current_command() -> 'str | None':
    """当前这次命令的参数文字。参数: 无。返回: command_text的结果；不是从命令行运行时为None。异常: 无。"""
    return _COMMAND.get()[0]


def current_config() -> 'str | None':
    """当前这次命令用的配置文件。参数: 无。返回: 绝对路径；命令行入口没有给，或不是从命令行运行时为None。异常: 无。"""
    return _COMMAND.get()[1]


def file_format(kind: str, path: 'str | Path') -> str:
    """输入文件表里写的格式名称。

    参数:
        kind (str): 报文文件的种类，sources.frame_kinds.frame_kind给出的'asc'、'blf'、'mdf'或'csv'。
        path (str | Path): 文件路径；MDF文件按扩展名写MF4或MDF。
    返回: 例如'BLF'。异常: 无。
    """
    return Path(path).suffix[1:].upper() if kind == 'mdf' else kind.upper()


class RunTime(Record):
    """一次任务的起止时刻与耗时。"""

    started: datetime  # 开始时刻，带时区。
    finished: datetime  # 结束时刻，带时区。
    elapsed_ns: int  # 耗时（纳秒）；用单调时钟量的，不受中途校准系统时间影响，所以不一定正好等于两个时刻的差。


class TaskClock:
    """给一次任务计时：任务开始时创建，写报告之前调用stop。"""

    def __init__(self):
        """记下开始时刻。参数: 无。返回: None。异常: 无。"""
        self.started = datetime.now().astimezone()
        self._begin = perf_counter_ns()

    def stop(self) -> RunTime:
        """量到此刻为止的耗时；可以调用多次，每次都从创建时算起。参数: 无。返回: RunTime。异常: 无。"""
        elapsed = perf_counter_ns() - self._begin
        return RunTime(self.started, datetime.now().astimezone(), elapsed)


def moment_text(moment: datetime) -> str:
    """把时刻写成与运行记录相同的样子。

    参数: moment (datetime): 时刻；带时区时写出与UTC的差。返回: 例如'2026-12-28 10:15:30 +08:00'，到秒为止，不四舍五入。异常: 无。
    """
    text = moment.isoformat(sep=' ', timespec='seconds')
    return text[:19] + (' ' + text[19:] if len(text) > 19 else '')


def elapsed_text(elapsed_ns: int) -> str:
    """把耗时写成给人看的样子。

    参数: elapsed_ns (int): 耗时（纳秒），不为负。
    返回: 不到1分钟写两位小数的秒，例如'3.47 s'；更长的四舍五入到整秒，写'2 min 05 s'或'1 h 02 min 05 s'。异常: 无。
    """
    hundredths = (elapsed_ns + 5_000_000) // 10_000_000
    if hundredths < 6000:
        return f'{hundredths // 100}.{hundredths % 100:02d} s'
    seconds = (elapsed_ns + 500_000_000) // 1_000_000_000
    minutes = f'{seconds // 60 % 60:02d} min {seconds % 60:02d} s'
    return f'{seconds // 3600} h {minutes}' if seconds >= 3600 else minutes.removeprefix('0')


def size_text(size: int) -> str:
    """把文件大小写成给人看的样子。

    参数: size (int): 字节数，不为负。
    返回: 不到1000字节写'532 bytes'；更大的按1000进位，四舍五入到一位小数，例如'1.9 MB'。异常: 无。
    """
    if size < 1000:
        return f'{size} byte' + ('' if size == 1 else 's')
    for power, unit in ((3, 'kB'), (6, 'MB'), (9, 'GB'), (12, 'TB')):
        tenths = (size * 10 + 10 ** power // 2) // 10 ** power
        # 四舍五入后满1000就换下一个单位，不写'1000.0 kB'。
        if tenths < 10_000 or unit == 'TB':
            break
    return f'{tenths // 10:,}.{tenths % 10} {unit}'


def count_words(count: int, unit: str) -> str:
    """把个数写成带单位的文字。

    参数:
        count (int): 个数，不为负。
        unit (str): 单数形式的英文单位，例如'row'、'frame'。
    返回: 例如'1 row'、'12,345 frames'。异常: 无。
    """
    return f'{count_text(count)} {unit}' + ('' if count == 1 else 's')


def relative_link(target: Path, folder: Path) -> 'str | None':
    """算出从报告所在文件夹到一个文件的相对路径，文件夹整体搬走后仍然有效。

    参数:
        target (Path): 文件的绝对路径；不要求已经存在。
        folder (Path): 报告最终所在的文件夹，绝对路径。
    返回: 用/分隔的相对路径；第一段里有冒号时前面加./，免得被当成网址协议。Windows上两者在不同盘时没有相对路径，返回None。
    异常: 无。
    """
    try:
        text = Path(os.path.relpath(target, folder)).as_posix()
    except ValueError:
        return None
    return './' + text if ':' in text.split('/')[0] else text


class InputFile(Record):
    """输入文件表的一行。用input_file构造，大小会自动查好。"""

    path: str  # 文件路径，照运行记录里的写法。
    format: str  # 格式，例如'BLF'、'ASC'。
    size: 'int | None'  # 字节数；写报告时文件已经不在了为None。
    frames: 'int | None' = None  # 帧数；任务没有统计时为None。
    first: 'str | None' = None  # 第一帧的时间，照运行记录里的写法；不知道时为None。
    last: 'str | None' = None  # 最后一帧的时间，照运行记录里的写法；不知道时为None。
    group: 'str | None' = None  # 属于哪一组，例如比对的A边；同一组的文件放在一张表里，组名是表的小标题。None表示不分组。


def input_file(path: 'str | Path', format: str, *, frames: 'int | None' = None, first: 'str | None' = None,
               last: 'str | None' = None, group: 'str | None' = None) -> InputFile:
    """查文件大小，拼出输入文件表的一行；不打开文件。

    参数:
        path (str | Path): 文件路径。
        format (str): 格式名称。
        frames (int | None): 帧数；任务本来就统计了时才给。
        first (str | None): 第一帧的时间文字；任务本来就知道时才给。
        last (str | None): 最后一帧的时间文字；任务本来就知道时才给。
        group (str | None): 属于哪一组，见InputFile；不分组时为None。
    返回: InputFile。异常: 无；查不到大小时（例如文件在任务结束前被移走）大小为None，不让已经完成的任务因此失败。
    """
    try:
        size = os.stat(path).st_size
    except OSError:
        size = None
    return InputFile(str(path), format, size, frames, first, last, group)


class OutputFile(Record):
    """输出文件表的一行。"""

    path: Path  # 文件最终的绝对路径；报告里写成相对链接。
    size: int  # 字节数。文件还在临时文件夹里时由调用方在那里查。
    count: 'int | None' = None  # 行数或帧数；没有时为None。
    unit: str = 'row'  # count的单位，单数形式，例如'row'、'frame'。
    first: 'str | None' = None  # 内容开始的时间，照运行记录里的写法；没有时为None。
    last: 'str | None' = None  # 内容结束的时间，照运行记录里的写法；没有时为None。
    extra: tuple = ()  # 这类任务另加的列的内容，个数与ReportContent.output_columns相同。


class RunInfo(Record):
    """“运行”一块的内容。"""

    time: RunTime  # 起止时刻与耗时。
    config: 'str | None' = None  # 配置文件路径；没有用配置文件时为None。
    command: 'str | None' = None  # 命令行参数，见current_command；从Python调用时为None。
    processes: 'int | None' = None  # 进程数；不适用时为None。
    backend: 'str | None' = None  # 计算后端；只有分析有。


class ReportContent(Record):
    """一份报告的全部内容，与任务类型无关；各类任务只往里填。没有内容的项留默认值，对应的块不会出现。"""

    task: str  # 任务类型，REPORTS的键，决定标题与文件名。
    result: State  # 一句话结果，文字与命令结束时屏幕上那句相同；颜色由调用方定。
    created: datetime  # 报告生成的时刻，由调用方给出，与运行记录里的相同。
    version: str  # 程序版本，由调用方给出。
    run: RunInfo  # 配置、起止时刻、耗时、进程数、后端。
    inputs: tuple = ()  # 各输入文件InputFile，按任务读取的先后。
    dbc_files: tuple = ()  # 用到的DBC路径。
    settings: tuple = ()  # 实际生效的设置，若干个(标签, 值)；值为None的不显示。
    outputs: tuple = ()  # 各输出文件OutputFile。
    output_columns: tuple = ()  # 输出文件表另加的列的表头文字。
    notes: tuple = ()  # 提示，每条一段文字。
    records: tuple = ()  # 运行记录文件最终的绝对路径Path；写报告时可以还没写出。
    sections: tuple = ()  # 这类任务自己的块Section，排在“设置”与“输出文件”之间。


def filled_columns(columns: Sequence) -> list:
    """去掉一个值都没有的列，不在报告里留整列空白。

    参数: columns (Sequence): 若干个(Column, 各行的值)；没有值的格子是None。返回: 至少有一个值的那些，先后不变。异常: 无。
    """
    return [(column, values) for column, values in columns if any(value is not None for value in values)]


def _input_table(files: Sequence, title: 'str | None') -> Table:
    """一组输入文件的表。

    参数:
        files (Sequence): 这一组的InputFile。
        title (str | None): 表的小标题；None表示不写。
    返回: Table；帧数与首末时间三列各自只在至少有一个文件给了值时才出现。异常: 无。
    """
    optional = filled_columns([
        (Column('frames', True), [None if item.frames is None else count_text(item.frames) for item in files]),
        (Column('first frame'), [item.first for item in files]), (Column('last frame'), [item.last for item in files])])
    columns = [Column('no.', True), Column('file'), Column('format'), Column('size', True)] + [column for column, _ in optional]
    rows = ((index + 1, item.path, item.format, 'not available' if item.size is None else size_text(item.size),
             *(values[index] for _, values in optional)) for index, item in enumerate(files))
    return Table(columns, rows, title=title)


def _input_parts(content: ReportContent) -> tuple:
    """“输入文件”一块。参数: content (ReportContent): 报告内容。返回: 各组的文件表（先后为各组第一个文件的先后）与DBC几个部件。异常: 无。"""
    groups = {}
    for item in content.inputs:
        groups.setdefault(item.group, []).append(item)
    return *(_input_table(files, title) for title, files in groups.items()), Facts([('DBC files', list(content.dbc_files))])


def file_link(path: Path, folder: Path) -> 'Link | str':
    """指向一个结果文件的链接，各处都用它写结果文件的名字。

    参数:
        path (Path): 文件最终的绝对路径。
        folder (Path): 报告最终所在的文件夹。
    返回: 显示相对路径的链接；没有相对路径（不在同一个盘）时只写绝对路径，不加链接。异常: 无。
    """
    target = relative_link(path, folder)
    return str(path) if target is None else Link(target.removeprefix('./'), target)


def _output_table(content: ReportContent, folder: Path) -> Table:
    """“输出文件”一块的表。

    参数:
        content (ReportContent): 报告内容。
        folder (Path): 报告最终所在的文件夹，链接相对于它。
    返回: Table；行数或帧数、起止时间各列只在至少有一个文件给了值时才出现。异常: 无；另加的列个数不对时写出时ValueError。
    """
    files = content.outputs
    optional = filled_columns([
        (Column('contents', True), [None if item.count is None else count_words(item.count, item.unit) for item in files]),
        (Column('from'), [item.first for item in files]), (Column('to'), [item.last for item in files])])
    columns = [Column('file'), Column('size', True)] + [column for column, _ in optional]
    rows = ((file_link(item.path, folder), size_text(item.size), *(values[index] for _, values in optional), *item.extra)
            for index, item in enumerate(files))
    return Table(columns + [Column(title) for title in content.output_columns], rows)


def content_sections(content: ReportContent, folder: Path) -> tuple:
    """把报告内容排成抬头与各块。

    参数:
        content (ReportContent): 报告内容。
        folder (Path): 报告最终所在的文件夹，绝对路径；输出文件与运行记录的链接相对于它。
    返回: (Header, Section列表)。七块的先后固定，任务自己的块在“设置”与“输出文件”之间；没有内容的块也在列表里，由write_page跳过。
    异常: KeyError为没有这类任务。
    """
    run = content.run
    header = Header(REPORTS[content.task][1], content.result,
                    (('created', moment_text(content.created)), ('version', content.version)))
    facts = Facts([('config file', run.config), ('command', run.command), ('started', moment_text(run.time.started)),
                   ('finished', moment_text(run.time.finished)), ('elapsed', elapsed_text(run.time.elapsed_ns)),
                   ('processes', run.processes), ('backend', run.backend)])
    return header, [Section('run', 'Run', (facts,)), Section('inputs', 'Input files', _input_parts(content)),
                    Section('settings', 'Settings', (Facts(content.settings),)), *content.sections,
                    Section('outputs', 'Output files', (_output_table(content, folder),)),
                    Section('notes', 'Notes', (Notes(content.notes),)),
                    Section('record', 'Run record', (Notes([file_link(path, folder) for path in content.records]),))]


def write_report(path: Path, content: ReportContent, folder: 'Path | None' = None) -> Path:
    """写出报告文件。

    参数:
        path (Path): 要新建的文件；所在文件夹必须已经存在。
        content (ReportContent): 报告内容；其中的迭代器在这里走完，所以同一份内容只能写一次。
        folder (Path | None): 报告最终所在的文件夹，绝对路径；先写在临时文件夹里、随后移走时要给出，None表示就是path所在的文件夹。
    返回: path。
    异常: FileExistsError为已有同名文件，原文件不动；其余异常（磁盘满、内容里的迭代器出错、取消）原样传出，
        传出前删掉本次写了一半的文件，删不掉时在异常里附一句说明。
    换行固定写\\n，不随系统变化，同样的内容在各系统上写出相同的字节。
    """
    header, sections = content_sections(content, path.absolute().parent if folder is None else folder)
    handle = path.open('x', encoding='utf-8', newline='')
    try:
        # 关闭也在里面：磁盘满时最后一次写入可能到关闭才报错。
        with handle:
            write_page(handle, header, sections)
    except BaseException as error:
        try:
            path.unlink()
        except OSError as cleanup:
            error.add_note('Report cleanup failed: ' + str(path) + ': ' + type(cleanup).__name__)
        raise
    return path
