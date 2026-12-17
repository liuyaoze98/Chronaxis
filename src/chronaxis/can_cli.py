"""`chronaxis can`命令组（FRAME-CONVERT-01）：目前有`convert`（报文文件转换）。

参数定义在add_can_commands里，由cli._parser调用；执行在run_can_cli里，由cli.main调用。
convert的规则见can_convert模块说明；这里只负责把命令行参数交给convert_can_files、打印结果与给出退出码。
退出码与`chronaxis run`相同：成功0；配置或参数错误2；读写文件失败或转换失败1；取消130（由cli.main处理）。
"""

import json
import sys

CONVERT_HELP = 'Convert frame files to ASC, BLF or frame CSV, and cut time ranges; no analysis, no DBC needed'
CONVERT_EPILOG = '''Output file name (--name, required):
  Without extension; the extension for the format is added. When several files are written, use placeholders:
    {source}  replaced by the source file name (without extension); files are written per source file
              by default, so this is required with several source files
    {range}   replaced by the range name; required when cutting several ranges, and every range needs a name
  Example: three volumes can_1.asc, can_2.asc, can_3.asc with --name "{source}_joined"
      write can_1_joined.asc, can_2_joined.asc, can_3_joined.asc
  In PowerShell, put quotes around values with braces.

Cutting time ranges (--range, can repeat, one range each):
  Write [NAME=]START~END; the start is included and the end is not. Leave one end empty for no limit,
  for example "04:02:30~".
  Write times the way the file records them:
    ASC, BLF (with a date): date and time, for example "2026-07-03 04:02:30.5"
    Seconds stored in the ASC or BLF frames: FILE@SECONDS, for example can_2.asc@8.5~38.5 (when the end has
      no file name, the start file is used; with only one input file you can write just 8.5~38.5;
      across volumes write the file at both ends: can_2.asc@190~can_3.asc@10)
    Raw frame CSV (with a conversion config file): a date and time if the time column has a date,
      a time of day if it only has times, a timestamp if it holds numeric timestamps
  12-hour and 24-hour time: without am/pm the time is 24-hour (15:59:10 is 3:59:10 in the afternoon);
    with am/pm it is 12-hour (3:59:10 pm is the same as 15:59:10, 12:00:00 am is midnight).
    The date and time recorded in the file are compared.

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
  frames, the conversion record (conversion_record_<time>.txt), the file order and the filter.
  With --json, one JSON line is printed for programs; its details hold the whole conversion record
  (times in integer nanoseconds).

Examples:
  chronaxis can convert C:/data/can_*.asc --name "{source}_joined" --output results
  chronaxis can convert C:/data/can_*.blf --format asc --merge --name charge_session --output results
  chronaxis can convert C:/data/can_*.asc --range "2026-07-03 04:02:30~2026-07-03 04:03:00" --merge --name around_fault --output results
  chronaxis can convert C:/data/can_*.asc --range first=can_2.asc@8.5~38.5 --range second=can_2.asc@100~150 --name "{source}_{range}" --output results
  chronaxis can convert C:/data/can_*.blf --id 0x1E5 --id 0x100-0x1FF --channel 1 --merge --name channel1_frames --output results
  chronaxis can convert C:/data/can_*.blf --file-merge move_to_follow --merge --name joined --output results
  chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --name two_buses --output results
  chronaxis can convert convert.yaml --output results'''


def add_can_commands(commands: 'argparse._SubParsersAction') -> None:
    """在命令解析器里加`can`命令组。

    参数: commands (argparse._SubParsersAction): 顶层子命令集合。
    返回: None。异常: 无（参数错误在解析时由argparse报出）。
    """
    import argparse
    can = commands.add_parser('can', help='Frame file tools: convert formats and cut time ranges (no analysis, no DBC needed)')
    actions = can.add_subparsers(dest='can_command', required=True)
    convert = actions.add_parser('convert', help=CONVERT_HELP, description=CONVERT_HELP, epilog=CONVERT_EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    convert.add_argument('inputs', nargs='+', help='Input: ASC or BLF files, folders or wildcards (can be mixed), or one conversion config file (.yaml/.yml/.json)')
    convert.add_argument('--output', required=True, help='Result folder, created if missing; files are written straight into it and existing files are not overwritten')
    convert.add_argument('--name', default=None, help='Output file name (required, without extension); the placeholders {source} and {range} are explained below')
    convert.add_argument('--format', choices=('asc', 'blf', 'csv'), default=None,
                         help='Output format; when left out, all-ASC input writes ASC and all-BLF input writes BLF; required for mixed input')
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
    convert.add_argument('--process-count', type=int, default=None, help='Maximum processes for reading ASC; a positive integer; 1 or the config value when left out')
    # 结束时终端默认打印给人看的文本；--json改为打印一行JSON给程序读（--format已用于输出文件格式）。
    convert.add_argument('--json', action='store_true', help='Print one JSON line at the end (with the whole conversion record) for programs; prints text when left out')


def run_can_cli(arguments: 'argparse.Namespace') -> int:
    """执行`chronaxis can`的子命令。

    参数: arguments (argparse.Namespace): 解析后的参数（can_command为'convert'）。
    返回: 0成功；2为配置或参数错误；1为读写或转换失败（只删除本次自己的文件）。
    异常: 取消（KeyboardInterrupt）原样传出，由cli.main给出130；内存不足与程序内部错误原样传出，不伪装成普通失败。
    副作用: 在--output里写报文文件与转换记录；成功时打印概况：默认为文本（写出的各文件与帧数、首末帧时间、转换记录、
        文件衔接方式与说明），--json时为一行JSON（status、output、files、record、file_merge、可选file_merge_notes，
        以及details为转换记录的全部内容）。
    """
    from .can_convert import convert_can_files
    from .planning.checks import PlanValidationError
    try:
        result = convert_can_files(arguments.inputs if len(arguments.inputs) > 1 else arguments.inputs[0], arguments.output,
                                   name=arguments.name, format=arguments.format, merge=arguments.merge,
                                   file_merge=arguments.file_merge,
                                   ranges=arguments.ranges, ids=arguments.ids, exclude_ids=arguments.exclude_ids,
                                   channels=arguments.channels, channel_map=arguments.channel_map,
                                   time_shift=arguments.time_shift, process_count=arguments.process_count)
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
        if result.notes:
            summary['file_merge_notes'] = list(result.notes)
        summary['details'] = result.details
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(summary_text(result.details, result.record))
    return 0


_WIDTH = len('output folder') + 2  # 转换摘要里各行标签对齐到同一列。


def summary_text(details: dict, record: 'Path') -> str:
    """转换结束时打印的文本（CAN-TOOLS-01/D2）。

    参数: details (dict): ConvertResult.details；record (Path): 转换记录文件。
    返回: 多行文本，例如:
        converted      10 source files -> 1 BLF file
        output folder  C:/out
          通道1报文.blf  183,999 frames  2026-07-03 03:59:06.001 ~ 04:29:45.437
        record         C:/out/conversion_record_20261215_211300_000000.txt
        file order     merge_by_time (frames sorted by recorded time)
    异常: 无。每个输出文件一行：文件名、帧数、首末帧时间（同一天时终点只写时刻）；其余每行一项。
    """
    from .can_convert import filter_words, option_lines
    from .results.readable_text import MERGE_WORDS, count_text, display_width, label_lines, pad, time_text
    outputs = details['outputs']
    plural = lambda count, word: f'{count} {word}' + ('' if count == 1 else 's')
    lines = label_lines([('converted', plural(len(details['files']), 'source file') + ' -> '
                          + plural(len(outputs), details['format'].upper() + ' file')),
                         ('output folder', details['output'])], width=_WIDTH)
    # 文件名与帧数各自对齐成列；时间写日期时间，同一天时终点省去日期。
    name_width = max((display_width(item['file']) for item in outputs), default=0)
    frame_width = max((len(count_text(item['frames'])) for item in outputs), default=0)
    for item in outputs:
        dated = item['time_basis'] in ('recorded', 'capture_date')
        start, end = time_text(item['first_ns'], dated), time_text(item['last_ns'], dated)
        if dated and start and end and start[:10] == end[:10]:
            end = end[11:]
        span = f'{start} ~ {end}' if start else ''
        frames = 'frame ' if item['frames'] == 1 else 'frames'
        lines.append(f"  {pad(item['file'], name_width)}  {count_text(item['frames']).rjust(frame_width)} {frames}  {span}".rstrip())
    lines += label_lines([('record', str(record)),
                          ('file order', MERGE_WORDS.get(details['file_merge'], details['file_merge'])),
                          ('note', list(details['file_merge_notes'])),
                          ('filter', filter_words(details['filter']) if 'filter' in details else None),
                          ('channel map', option_lines(details, 'channel_map')),
                          ('time shift', option_lines(details, 'time_shift'))], width=_WIDTH)
    return '\n'.join(lines)
