"""`chronaxis can`命令组（FRAME-CONVERT-01）：`convert`（报文文件转换）、`compare`（两份报文文件逐帧比对，CAN-TOOLS-02）
与`decode`（解码后的值导出为CSV，CAN-TOOLS-03）。

参数定义在add_can_commands里，由cli._parser调用；执行在run_can_cli里，由cli.main调用。
convert的规则见can_convert模块说明；这里只负责把命令行参数交给convert_can_files、打印结果与给出退出码。
退出码与`chronaxis run`相同：成功0；配置或参数错误2；读写文件失败或转换失败1；取消130（由cli.main处理）。
"""

import json
import sys

NO_REPORT_HELP = 'Do not write the HTML report'  # 几个命令共用；报告默认写（HTML-REPORT-01）。
CONVERT_HELP = ('Convert frame files to ASC, BLF, MF4 or frame CSV, and cut time ranges; no analysis. A conversion config file can also '
                'edit signal values (outputs.can_frames.edits); only that needs a DBC')
CONVERT_EPILOG = '''Output file name (--name, required):
  Without extension; the extension for the format is added. When several files are written, use placeholders:
    {source}  replaced by the source file name (without extension); files are written per source file
              by default, so this is required with several source files
    {range}   replaced by the range name; required when cutting several ranges, and every range needs a name
    {piece}   replaced by the piece number (1, 2, ...); required with --piece-duration or --piece-frames
  Example: three volumes can_1.asc, can_2.asc, can_3.asc with --name "{source}_joined"
      write can_1_joined.asc, can_2_joined.asc, can_3_joined.asc
  In PowerShell, put quotes around values with braces.

Cutting time ranges (--range, can repeat, one range each):
  Write [NAME=]START~END; the start is included and the end is not. Leave one end empty for no limit,
  for example "04:02:30~".
  Write times the way the file records them:
    ASC, BLF (with a date): date and time, for example "2026-07-03 04:02:30.5"
    Seconds stored in the ASC, BLF or MF4 frames: FILE@SECONDS, for example can_2.asc@8.5~38.5 (when the end has
      no file name, the start file is used; with only one input file you can write just 8.5~38.5;
      across volumes write the file at both ends: can_2.asc@190~can_3.asc@10)
    Raw frame CSV (with a conversion config file): a date and time if the time column has a date,
      a time of day if it only has times, a timestamp if it holds numeric timestamps
  12-hour and 24-hour time: without am/pm the time is 24-hour (15:59:10 is 3:59:10 in the afternoon);
    with am/pm it is 12-hour (3:59:10 pm is the same as 15:59:10, 12:00:00 am is midnight).
    The date and time recorded in the file are compared.

Cutting the output into pieces (--piece-duration or --piece-frames, use one):
  --piece-duration 600s    each piece holds at most 600 seconds (units s, ms, us, ns; 10 minutes is 600s)
  --piece-frames 1000000   each piece holds at most 1,000,000 frames; the last piece can hold fewer
  Pieces by duration start at the start of the --range (or at the first frame) and include their start time;
  a frame exactly on a boundary goes to the next piece. A stretch without frames gets no file, and the numbers
  do not skip. With 10 or more pieces the numbers get leading zeros (01 to 12), so the names sort in time order.
  Pieces are cut after --range, the filter and --file-merge. Without --merge each source file is cut on its own
  (write {source} and {piece} in the name). All pieces share one date line, and their times run on, so loaded
  together in CANoe they follow each other instead of lying on top of each other.

Filtering by frame ID or channel (--id, --exclude-id, --channel, all can repeat):
  Write one ID or a range: 0x means hex (0x1E5), otherwise decimal (485); a range is 0x100-0x1FF
  (both ends included).
  Standard and extended frames with the same ID number both match. With --id and --exclude-id,
  IDs are picked first and then removed.
  Error frames have no ID: with --id they are not written; with only --exclude-id or --channel
  their channel decides.
  If no frame is left after filtering, it stops with an error that lists the IDs and channels in the files
  (you can also check them first with chronaxis inspect).

Joining files in time (--file-merge):
  merge_by_time      all frames are sorted by time; file times are not changed (default)
  strict_validation  files are read in the given order; stops with an error if time goes back
  move_to_follow     each file is moved so it starts right after the previous file ends
                     (1 microsecond later); the moves are written in the record
  --file-merge is not --merge: --merge writes one output file.

Files recorded at the same time on different channels (--channel-map, --time-shift):
  When two loggers each recorded one bus and both wrote it as channel 1, merge them with
  --merge and give one file another channel, for example --channel-map B.blf=2.
  --channel-map B.blf=2      all frames of B.blf go to channel 2 (B.blf must have one channel)
  --channel-map B.blf:1=3    frames of B.blf on channel 1 go to channel 3; other channels stay
  --time-shift B.blf=-0.35s  move all times of B.blf by -0.35 s (when the two loggers' clocks differ)
  FILE is a file name, a path when two inputs have the same name, or a pattern such as B_*.blf.
  New channels are 1 to 255. --channel picks channels after --channel-map.

What is printed at the end:
  Text by default: the files written and their frame counts, the date and time of the first and last
  frames, the conversion record (conversion_record_<time>.txt), the HTML report
  (conversion_report_<time>.html, to open in a browser), the file order and the filter.
  With --no-report the HTML report is not written.
  With --json, one JSON line is printed for programs; its details hold the whole conversion record
  (times in integer nanoseconds).

Examples:
  chronaxis can convert C:/data/can_*.asc --name "{source}_joined" --output results
  chronaxis can convert C:/data/can_*.blf --format asc --merge --name charge_session --output results
  chronaxis can convert C:/data/can_*.asc --range "2026-07-03 04:02:30~2026-07-03 04:03:00" --merge --name around_fault --output results
  chronaxis can convert C:/data/can_*.asc --range first=can_2.asc@8.5~38.5 --range second=can_2.asc@100~150 --name "{source}_{range}" --output results
  chronaxis can convert C:/data/can_*.blf --id 0x1E5 --id 0x100-0x1FF --channel 1 --merge --name channel1_frames --output results
  chronaxis can convert C:/data/can_*.blf --file-merge move_to_follow --merge --name joined --output results
  chronaxis can convert C:/data/big.blf --piece-duration 600s --name "big_{piece}" --output results
  chronaxis can convert C:/data/can_*.blf --merge --piece-frames 1000000 --name "session_{piece}" --output results
  chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --name two_buses --output results
  chronaxis can convert convert.yaml --output results'''


COMPARE_HELP = 'Compare two frame files (or two groups of files) frame by frame; no analysis, no DBC needed'
COMPARE_EPILOG = '''Inputs:
  A and B are each a file, a folder or a wildcard; several files on one side are joined in time like
  chronaxis can convert does (--file-merge, default merge_by_time). A and B can be different formats.
  Raw frame CSV needs a comparison config file (give the config file as the only input).

What is compared (by default everything):
  channel, ID (standard and extended are different), frame type, DLC, data bytes and direction;
  CAN FD frames also BRS and ESI; error frames only channel, time and direction.
  1. same              same content, times differ by at most --time-tolerance (default 1us)
  2. different content same channel, ID and frame type at the same time, but other data, DLC or direction
  3. different time    same content, times differ by more than the tolerance and at most --time-window (default 1s)
  4. only in A, only in B   the frames left over
  In each step frames are paired in time order, the closest first, and each frame is paired once.
  --ignore channel, --ignore direction   do not compare these (useful for two loggers on one bus)
  --ignore time   do not compare times: the frames of each message are lined up in order, like comparing
                  two texts; useful when times were changed on purpose (for example move_to_follow)
  --time-shift FILE=TIME, --channel-map FILE=CHANNEL   move the times or channels of a file first
                  (written like chronaxis can convert; FILE can be on either side)
  --id, --exclude-id, --channel, --range   compare only some messages or one time range

What is written:
  Without --output only the result and the first 20 differences are printed; no file is written.
  With --output the report comparison_<time>.txt is written: the result, the files of both sides, what was
  compared, the messages with differences and the first 1,000 differences (time, file and frame number on
  each side, channel, ID and what differs). --differences-csv also writes differences_<time>.csv with all of them.
  comparison_<time>.html is a page with the same result to open in a browser, with a chart of when the differences are
  and the first 200 of them; it is not written with --no-report.

Exit code: 0 the two sides are the same, 3 they differ, 1 a file could not be read or written, 2 a setting is wrong.

Examples:
  chronaxis can compare C:/data/can_*.blf C:/out/joined.asc
  chronaxis can compare C:/data/session.blf C:/out/session.asc --output C:/out
  chronaxis can compare logger1.blf logger2.blf --ignore channel --ignore direction --time-window 50ms --output C:/out
  chronaxis can compare logger1.blf logger2.blf --time-shift logger2.blf=-0.35s --output C:/out
  chronaxis can compare compare.yaml --output C:/out'''


DECODE_HELP = 'Decode frame files with a DBC (or bits positions) and write the signal values to one CSV or MF4 file; needs a decode config file'
DECODE_EPILOG = '''The decode config file:
  It is written like a conversion config, with outputs.decoded_csv or outputs.decoded_mf4 instead of outputs.can_frames:
    sources:
      - paths: A.blf                      # input files, folders or wildcards
        dbc_by_channel: {"1": car.dbc}    # the DBC of each channel
    outputs:
      decoded_csv:
        name: A_decoded                   # file name without extension; the first input file name when left out
        messages: ['0x1E5', '0x2AE']      # all signals of these messages; all messages when messages and signals are left out
        signals:                          # also some single signals
          - {frame_id: '0x1F1', signal: Mode}
          - {name: coolant_temp, frame_id: '0x7E8', unit: degC,
             bits: {byte: 4, byte_count: 2, byte_order: big_endian, factor: 0.1, offset: -40}}
        values: physical                  # physical (default), choices (value-table text) or raw (codes)
        datetime: false                   # true adds a date-and-time column for each signal
  decoded_mf4 is written the same way, without values and datetime: the MF4 file holds the raw codes with their conversion,
  unit and value table, and the start date.
  ranges (at most one), filter (next to name), file_merge, channel_map and time_shift are written like in a
  conversion config. A config writes one kind of output: frame files (chronaxis can convert) or decoded values.

What is written into the result folder:
  NAME.csv        each signal has its own pair of columns, seconds and value; row n holds the n-th value of each
                  signal, so the rows of different signals do not line up in time. Above the Excel limits
                  (1048576 rows, 16384 columns) the table is split into NAME_p1.csv, ... by time and NAME_g1.csv, ...
                  by signals.
  NAME_signals.csv  one row per signal: unit, factor, offset, range, value table, value count and file
  NAME.mf4        with decoded_mf4, instead of the CSV files: one group per message, for example CAN1.BMS_Status, whose
                  signals share one time channel; the signals of each multiplexer page have their own group
  decode_record_<time>.txt   what was read, decoded and skipped
  decode_report_<time>.html  the same as a page to open in a browser; not written with --no-report
  Existing files are not overwritten.

The command line takes only the config file, --output, --process-count, --json and --no-report.

Example:
  chronaxis can decode decode.yaml --output results'''

# chronaxis can decode只收配置文件：转换命令的这些选项写在配置里；写在命令行上时给出清楚的报错（不是argparse的“不认识的参数”）。
_CONVERT_ONLY = (('--name', None), ('--format', None), ('--merge', 'store_true'), ('--file-merge', None), ('--range', 'append'),
                 ('--id', 'append'), ('--exclude-id', 'append'), ('--channel', 'append'), ('--channel-map', 'append'),
                 ('--time-shift', 'append'), ('--piece-duration', None), ('--piece-frames', None))


def add_can_commands(commands: 'argparse._SubParsersAction') -> None:
    """在命令解析器里加`can`命令组。

    参数: commands (argparse._SubParsersAction): 顶层子命令集合。
    返回: None。异常: 无（参数错误在解析时由argparse报出）。
    """
    import argparse
    can = commands.add_parser('can', help='Frame file tools: convert formats, cut time ranges and compare files (no DBC needed); '
                              'export decoded values and edit signal values (need a DBC or bits positions)')
    actions = can.add_subparsers(dest='can_command', required=True)
    convert = actions.add_parser('convert', help=CONVERT_HELP, description=CONVERT_HELP, epilog=CONVERT_EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    convert.add_argument('inputs', nargs='+', help='Input: ASC, BLF or MF4 files, folders or wildcards (can be mixed), or one conversion config file (.yaml/.yml/.json)')
    convert.add_argument('--output', required=True, help='Result folder, created if missing; files are written straight into it and existing files are not overwritten')
    convert.add_argument('--name', default=None, help='Output file name (required, without extension); the placeholders {source} and {range} are explained below')
    convert.add_argument('--format', choices=('asc', 'blf', 'csv', 'mf4'), default=None,
                         help='Output format; when left out, all-ASC input writes ASC, all-BLF input writes BLF and all-MF4 input writes MF4; required for mixed input')
    convert.add_argument('--merge', action='store_true', help='Merge into one file; when left out each source file gets its own file')
    # 文件在时间上怎么接（VOLUME-JOIN-01）；说明用英文（用户2026-12-15要求新写的提示用英文）。
    convert.add_argument('--file-merge', choices=('strict_validation', 'merge_by_time', 'move_to_follow'), default=None,
                         dest='file_merge', help='how to join the files in time; default merge_by_time (see below)')
    # 显示名不用方括号：argparse折行用法说明时遇到方括号可能出错。
    convert.add_argument('--range', action='append', default=None, dest='ranges', metavar='NAME=START~END',
                         help='Time range to cut, can repeat; NAME= can be left out when cutting one range; time formats are explained below')
    # 按报文ID或通道筛选（CAN-TOOLS-01）：都可重复；ID写法见下文。
    convert.add_argument('--id', action='append', default=None, dest='ids', metavar='ID_OR_RANGE',
                         help='Write only these frame IDs, can repeat; for example 0x1E5, 485, 0x100-0x1FF')
    convert.add_argument('--exclude-id', action='append', default=None, dest='exclude_ids', metavar='ID_OR_RANGE',
                         help='Do not write these frame IDs, can repeat, written like --id; with --id, IDs are picked first and then removed')
    convert.add_argument('--channel', action='append', default=None, dest='channels', metavar='CHANNEL',
                         help='Write only these channels (from 1), can repeat')
    # 给某个文件改通道号、把某个文件的时间整体挪动（CHANNEL-MERGE-01）；说明用英文（新写的提示用英文）。
    convert.add_argument('--channel-map', action='append', default=None, dest='channel_map', metavar='FILE=CHANNEL',
                         help='put the frames of one file on another channel; repeatable; FILE=CHANNEL or FILE:OLD=NEW (see below)')
    convert.add_argument('--time-shift', action='append', default=None, dest='time_shift', metavar='FILE=TIME',
                         help='move the times of one file, for example B.blf=-0.35s; repeatable (see below)')
    convert.add_argument('--piece-duration', default=None, dest='piece_duration', metavar='DURATION',
                         help='Cut the output into pieces of at most this long, for example 600s; the name needs {piece} (see below)')
    convert.add_argument('--piece-frames', default=None, dest='piece_frames', metavar='FRAMES',
                         help='Cut the output into pieces of at most this many frames, for example 1000000; use instead of --piece-duration')
    convert.add_argument('--process-count', type=int, default=None, help='Maximum processes for reading ASC; a positive integer; 1 or the config value when left out')
    # 结束时终端默认打印给人看的文本；--json改为打印一行JSON给程序读（--format已用于输出文件格式）。
    convert.add_argument('--json', action='store_true', help='Print one JSON line at the end (with the whole conversion record) for programs; prints text when left out')
    convert.add_argument('--no-report', action='store_true', help=NO_REPORT_HELP)
    # CAN-TOOLS-02/B1：两份报文文件逐帧比对。
    compare = actions.add_parser('compare', help=COMPARE_HELP, description=COMPARE_HELP, epilog=COMPARE_EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    compare.add_argument('a', metavar='A', help='A side: a file, folder or wildcard; or one comparison config file (.yaml/.yml/.json)')
    compare.add_argument('b', metavar='B', nargs='?', default=None, help='B side: a file, folder or wildcard; left out with a config file')
    compare.add_argument('--output', default=None, help='Result folder for the report; created if missing; when left out nothing is written')
    compare.add_argument('--time-tolerance', default=None, dest='time_tolerance', metavar='TIME',
                         help='Two frames at most this far apart count as the same time; default 1us')
    compare.add_argument('--time-window', default=None, dest='time_window', metavar='TIME',
                         help='Same content further apart than the tolerance but at most this far is a time difference; default 1s')
    compare.add_argument('--ignore', action='append', default=None, choices=('time', 'channel', 'direction'),
                         help='Do not compare this; can repeat (see below)')
    compare.add_argument('--id', action='append', default=None, dest='ids', metavar='ID_OR_RANGE',
                         help='Compare only these frame IDs, can repeat; written like chronaxis can convert --id')
    compare.add_argument('--exclude-id', action='append', default=None, dest='exclude_ids', metavar='ID_OR_RANGE',
                         help='Do not compare these frame IDs, can repeat')
    compare.add_argument('--channel', action='append', default=None, dest='channels', metavar='CHANNEL',
                         help='Compare only these channels (from 1), can repeat')
    compare.add_argument('--range', default=None, metavar='START~END', help='Compare only this time range; written like chronaxis can convert --range')
    compare.add_argument('--file-merge', choices=('strict_validation', 'merge_by_time', 'move_to_follow'), default=None,
                         dest='file_merge', help='How to join several files of one side in time; default merge_by_time')
    compare.add_argument('--channel-map', action='append', default=None, dest='channel_map', metavar='FILE=CHANNEL',
                         help='Put the frames of one file on another channel before comparing; repeatable')
    compare.add_argument('--time-shift', action='append', default=None, dest='time_shift', metavar='FILE=TIME',
                         help='Move the times of one file before comparing, for example B.blf=-0.35s; repeatable')
    compare.add_argument('--differences-csv', action='store_true', dest='differences_csv',
                         help='Also write all differences to differences_<time>.csv (needs --output)')
    compare.add_argument('--process-count', type=int, default=None, help='Maximum processes for reading ASC; a positive integer; 1 when left out')
    compare.add_argument('--no-report', action='store_true', help=NO_REPORT_HELP)
    compare.add_argument('--json', action='store_true', help='Print one JSON line at the end for programs; prints text when left out')
    # CAN-TOOLS-03/B1：解码后的值导出为CSV，只收配置文件。
    decode = actions.add_parser('decode', help=DECODE_HELP, description=DECODE_HELP, epilog=DECODE_EPILOG,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    decode.add_argument('config', nargs='+', help='One decode config file (.yaml/.yml/.json)')
    decode.add_argument('--output', required=True, help='Result folder, created if missing; existing files are not overwritten')
    decode.add_argument('--process-count', type=int, default=None, help='Maximum processes for reading ASC; a positive integer; 1 or the config value when left out')
    decode.add_argument('--json', action='store_true', help='Print one JSON line at the end (with the whole decode record) for programs; prints text when left out')
    decode.add_argument('--no-report', action='store_true', help=NO_REPORT_HELP)
    # 转换命令的选项不显示在帮助里，只为写错时给出清楚的报错（_run_decode）。
    for option, action in _CONVERT_ONLY:
        decode.add_argument(option, dest='convert_' + option[2:].replace('-', '_'), action=action or 'store', default=None, help=argparse.SUPPRESS)


def with_command(given: 'list | None', report: bool, config: 'str | None' = None) -> 'AbstractContextManager':
    """运行一个任务时包在外面：要写报告时让报告知道命令行参数（HTML-REPORT-01）。

    参数: given (list | None): 命令行原来的参数；不知道时为None。
        report (bool): 这次写不写报告；不写时不加载报告的代码。
        config (str | None): 配置文件，照用户的写法；写报告的代码自己知道配置文件时为None。
    返回: 上下文管理器。异常: 无。
    """
    from contextlib import nullcontext
    if not report:
        return nullcontext()
    from .report.common import command_line
    return command_line(given, config)


def run_can_cli(arguments: 'argparse.Namespace', given: 'list | None' = None) -> int:
    """执行`chronaxis can`的子命令。

    参数: arguments (argparse.Namespace): 解析后的参数（can_command为'convert'、'compare'或'decode'）；
        given (list | None): 命令行原来的参数，写进HTML报告；None时报告里不写命令行。
    返回: 0成功；2为配置或参数错误；1为读写或转换失败（只删除本次自己的文件）。
    异常: 取消（KeyboardInterrupt）原样传出，由cli.main给出130；内存不足与程序内部错误原样传出，不伪装成普通失败。
    副作用: 在--output里写报文文件、HTML报告（--no-report时不写）与转换记录；成功时打印概况：默认为文本（写出的各文件与帧数、首末帧时间、
        转换记录、报告、文件衔接方式与说明），--json时为一行JSON（status、output、files、record、写了报告时的html_report、file_merge、
        可选file_merge_notes，以及details为转换记录的全部内容）。
    """
    from .planning.checks import PlanValidationError
    if arguments.can_command == 'compare':
        return _run_compare(arguments, given)
    if arguments.can_command == 'decode':
        return _run_decode(arguments, given)
    from .can_convert import convert_can_files
    report = not arguments.no_report
    try:
        with with_command(given, report):
            result = convert_can_files(arguments.inputs if len(arguments.inputs) > 1 else arguments.inputs[0], arguments.output,
                                       name=arguments.name, format=arguments.format, merge=arguments.merge,
                                       file_merge=arguments.file_merge,
                                       ranges=arguments.ranges, ids=arguments.ids, exclude_ids=arguments.exclude_ids,
                                       channels=arguments.channels, channel_map=arguments.channel_map,
                                       time_shift=arguments.time_shift, piece_duration=arguments.piece_duration,
                                       piece_frames=arguments.piece_frames, process_count=arguments.process_count, report=report)
    except PlanValidationError as error:
        # 读不到输入文件或配置文件时也会包成配置错误；原因链里有OSError时按文件错误给1。
        from .analysis_cli import _cause_chain
        file_error = any(isinstance(cause, OSError) for issue in error.diagnostics for cause in _cause_chain(issue))
        print(('Conversion file operation failed: ' if file_error else 'Conversion configuration error: ') + str(error), file=sys.stderr)
        return 1 if file_error else 2
    except (OSError, ValueError) as error:
        print('Conversion failed (this run\'s files in the result folder were deleted; existing files are unchanged): ' + str(error), file=sys.stderr)
        return 1
    if arguments.json:
        summary = dict(status='completed', output=str(result.record.parent), files=[str(path) for path in result.files],
                       record=str(result.record), file_merge=result.file_merge)
        if result.html_report is not None:
            summary['html_report'] = str(result.html_report)
        if result.notes:
            summary['file_merge_notes'] = list(result.notes)
        summary['details'] = result.details
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(summary_text(result.details, result.record, result.html_report))
    return 0


def _run_compare(arguments: 'argparse.Namespace', command: 'list | None' = None) -> int:
    """执行`chronaxis can compare`（CAN-TOOLS-02）。

    参数: arguments (argparse.Namespace): 解析后的参数；command (list | None): 命令行原来的参数，写进HTML报告；None时不写。
    返回: 0为两边相同；3为有差异；2为配置或参数错误；1为读写或比对失败（只删除本次自己的文件）。
    异常: 取消与内存不足、程序内部错误原样传出（由cli.main处理）。
    副作用: 给了--output时写比对报告（文本与HTML各一份，--no-report时没有HTML）与要求的全部差异表；打印结论：默认为文本，--json时为一行JSON。
    """
    from .can_compare import compare_can_files, json_summary, summary_text
    from .planning.checks import PlanValidationError
    # 没有--output时没有地方放报告，与现在一样只在屏幕上给结论。
    report = not arguments.no_report and arguments.output is not None
    try:
        with with_command(command, report):
            result = compare_can_files(arguments.a, arguments.b, arguments.output, time_tolerance=arguments.time_tolerance,
                                       time_window=arguments.time_window, ignore=arguments.ignore, ids=arguments.ids,
                                       exclude_ids=arguments.exclude_ids, channels=arguments.channels, range=arguments.range,
                                       file_merge=arguments.file_merge, channel_map=arguments.channel_map,
                                       time_shift=arguments.time_shift, differences_csv=arguments.differences_csv,
                                       process_count=arguments.process_count, report=report)
    except PlanValidationError as error:
        from .analysis_cli import _cause_chain
        file_error = any(isinstance(cause, OSError) for issue in error.diagnostics for cause in _cause_chain(issue))
        print(('Comparison file operation failed: ' if file_error else 'Comparison configuration error: ') + str(error), file=sys.stderr)
        return 1 if file_error else 2
    except (OSError, ValueError) as error:
        print('Comparison failed (this run\'s files were deleted): ' + str(error), file=sys.stderr)
        return 1
    print(json_summary(result) if arguments.json else summary_text(result.details, result.report, result.differences, result.html_report))
    return 0 if result.identical else 3


def _run_decode(arguments: 'argparse.Namespace', command: 'list | None' = None) -> int:
    """执行`chronaxis can decode`（CAN-TOOLS-03/B1）。

    参数: arguments (argparse.Namespace): 解析后的参数；command (list | None): 命令行原来的参数，写进HTML报告；None时不写。
    返回: 0成功；2为配置或参数错误；1为读写或解码失败（只删除本次自己的文件）。
    异常: 取消与内存不足、程序内部错误原样传出（由cli.main处理）。
    副作用: 在--output里写数值表、<name>_signals.csv、HTML报告（--no-report时不写）与记录；打印概况：默认为文本，--json时为一行JSON（含记录的全部内容）。
    """
    from .can_decode import decode_can_files
    from .planning.checks import PlanValidationError
    given = [option for option, _ in _CONVERT_ONLY if getattr(arguments, 'convert_' + option[2:].replace('-', '_')) not in (None, False)]
    if given or len(arguments.config) != 1:
        what = (', '.join(given) + ' cannot be given here; ') if given else 'give exactly one config file; '
        print('Decode configuration error: chronaxis can decode takes only a decode config file, --output, --process-count and --json, '
              'and --no-report to write no HTML report; '
              + what + 'write the other settings (ranges, filter, file_merge, channel_map, time_shift, name) in the config file', file=sys.stderr)
        return 2
    report = not arguments.no_report
    try:
        with with_command(command, report):
            result = decode_can_files(arguments.config[0], arguments.output, process_count=arguments.process_count, report=report)
    except PlanValidationError as error:
        from .analysis_cli import _cause_chain
        file_error = any(isinstance(cause, OSError) for issue in error.diagnostics for cause in _cause_chain(issue))
        print(('Decode file operation failed: ' if file_error else 'Decode configuration error: ') + str(error), file=sys.stderr)
        return 1 if file_error else 2
    except (OSError, ValueError) as error:
        print('Decode failed (this run\'s files in the result folder were deleted; existing files are unchanged): ' + str(error), file=sys.stderr)
        return 1
    from .can_decode import decode_summary_text, json_summary
    print(json_summary(result) if arguments.json else decode_summary_text(result.details, result.record, result.html_report))
    return 0


_WIDTH = len('output folder') + 2  # 转换摘要里各行标签对齐到同一列。
_SHOWN = 20  # 转换摘要里最多列出的输出文件数；更多的只说还有几个（全部在转换记录里）。


def summary_text(details: dict, record: 'Path', report: 'Path | None' = None) -> str:
    """转换结束时打印的文本（CAN-TOOLS-01/D2）。

    参数: details (dict): ConvertResult.details；record (Path): 转换记录文件；report (Path | None): HTML报告，没有写时为None，不显示这一行。
    返回: 多行文本，例如:
        converted      10 source files -> 1 BLF file
        output folder  C:/out
          通道1报文.blf  183,999 frames  2026-07-03 03:59:06.001 ~ 04:29:45.437
        record         C:/out/conversion_record_20261215_211300_000000.txt
        html report    C:/out/conversion_report_20261215_211300_000000.html
        file order     merge_by_time (frames sorted by recorded time)
    异常: 无。每个输出文件一行：文件名、帧数、首末帧时间（同一天时终点只写时刻）；其余每行一项。
    """
    from .can_convert import filter_words, option_lines, piece_words
    from .results.readable_text import MERGE_WORDS, count_text, display_width, label_lines, pad, time_text
    outputs = details['outputs']
    plural = lambda count, word: f'{count} {word}' + ('' if count == 1 else 's')
    lines = label_lines([('converted', plural(len(details['files']), 'source file') + ' -> '
                          + plural(len(outputs), details['format'].upper() + ' file')),
                         ('output folder', details['output'])], width=_WIDTH)
    # 文件名与帧数各自对齐成列；时间写日期时间，同一天时终点省去日期。
    name_width = max((display_width(item['file']) for item in outputs), default=0)
    frame_width = max((len(count_text(item['frames'])) for item in outputs), default=0)
    # 切得很细时文件很多（CAN-TOOLS-02）：屏幕只列前20个，转换记录里列全。
    for item in outputs[:_SHOWN]:
        dated = item['time_basis'] in ('recorded', 'capture_date')
        start, end = time_text(item['first_ns'], dated), time_text(item['last_ns'], dated)
        if dated and start and end and start[:10] == end[:10]:
            end = end[11:]
        span = f'{start} ~ {end}' if start else ''
        frames = 'frame ' if item['frames'] == 1 else 'frames'
        lines.append(f"  {pad(item['file'], name_width)}  {count_text(item['frames']).rjust(frame_width)} {frames}  {span}".rstrip())
    if len(outputs) > _SHOWN:
        lines.append(f'  ... {len(outputs) - _SHOWN} more files; the record lists them all')
    lines += label_lines([('record', str(record)), ('html report', None if report is None else str(report)),
                          ('file order', MERGE_WORDS.get(details['file_merge'], details['file_merge'])),
                          ('note', list(details['file_merge_notes'])),
                          ('filter', filter_words(details['filter']) if 'filter' in details else None),
                          ('channel map', option_lines(details, 'channel_map')),
                          ('time shift', option_lines(details, 'time_shift')),
                          ('pieces', piece_words(details))], width=_WIDTH)
    if 'edits' in details:
        # 按信号改写（CAN-TOOLS-03/C1）：每条一行说明、一行计数，最后提醒计数器与校验码没有重算（或打开校正时的说明）。
        from .can_convert import edit_details, edit_words, table_lines
        from .results.frame_protection import not_corrected_text, summary_lines
        from .results.readable_text import time_text
        dated = bool(outputs) and outputs[0]['time_basis'] in ('recorded', 'capture_date')
        rows = []
        # 取值文件一次可以有几百列：用了取值文件而改写超过20条时，屏幕只列前20条，转换记录里列全。
        shown = details['edits'][:_SHOWN] if 'edit_tables' in details else details['edits']
        for item in shown:
            frames = item['frames']
            span = (f", first {time_text(frames['first_ns'], dated)}, last {time_text(frames['last_ns'], dated)}"
                    if frames['first_ns'] is not None else '')
            rows += [item['text'], '  ' + edit_words(frames) + span] + ['  ' + line for line in edit_details(frames)]
            # 打开校正而这条改写的报文没写在protection里（Q10）：注明未校正。
            if not_corrected_text(item):
                rows.append('  ' + not_corrected_text(item))
        # 打开校正时（C3）：各报文的校验码、计数器计数与原文件的核对；原文件里不符的帧超过一半时另起醒目的WARNING。
        checks, warnings = summary_lines(details.get('protection', ()))
        if len(shown) < len(details['edits']):
            rows.append(f"... {len(details['edits']) - len(shown)} more edits; the record lists them all")
        lines += label_lines([('edit table', table_lines(details)), ('edits', rows), ('protection', checks), ('WARNING', warnings), ('note', details['edit_note'])], width=_WIDTH)
    return '\n'.join(lines)
