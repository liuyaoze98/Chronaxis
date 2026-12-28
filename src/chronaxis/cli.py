"""提供当前配置检查、分析发布、独立批量、高性能积分器、报文文件转换及指南/手册定位入口。

参数为命令行选项；按命令延迟导入实现，帮助只依赖标准库。
检查按需读取配置和DBC元数据，运行命令才扫描业务输入并发布结果。
结果目录可复用；完成清单最后写入，失败不报告正常完成。
"""

import argparse
import json
import os
from pathlib import Path
import sys

# 命令行参数里出现引号时的修改提示（WIN-PATH-01）：Windows把引号里结尾的\"当作一个普通的引号字符，
# 路径就多了一个引号，后面的参数也会被并进同一个参数。
QUOTE_HINT = ('on Windows a quoted path that ends with \\ keeps the closing quote and takes in the arguments after it; '
              'write "C:\\my out" instead of "C:\\my out\\"')


def quoted_argument(arguments: 'list[str]', *, windows: bool = os.name == 'nt') -> 'str | None':
    """找出命令行参数里带引号字符的一项（WIN-PATH-01），给出报错文字。

    参数:
        arguments (list[str]): 命令名之后的全部参数（与sys.argv[1:]相同）。
        windows (bool): 是否按Windows处理；省略时看当前系统。不是Windows时不检查（那里的文件名可以含引号，
            也没有“结尾的反斜杠吞掉引号”的问题）。
    返回: 报错文字（一行，含修改提示）；没有问题时为None。
    异常: 无。
    Windows的路径、报文名、时间段、ID等参数本来都不能含引号；参数里有引号只会是引号里以\结尾造成的，
    所以不分参数种类，只要有就报错。参数是“--选项=值”或跟在“--选项”后面时报出选项名，否则报出它是第几个参数。
    """
    # 只在Windows上检查：问题来自Windows拆分命令行的规则。
    if not windows:
        return None
    for index, item in enumerate(arguments):
        # 没有引号字符的参数照常交给argparse。
        if '"' not in item:
            continue
        # 写成“--选项=值”时选项名就在本项里；跟在“--选项”后面时用前一项；都不是时说它是第几个参数。
        if item.startswith('--') and '=' in item:
            where = item.split('=', 1)[0]
        elif index and arguments[index - 1].startswith('--') and not item.startswith('-'):
            where = arguments[index - 1]
        else:
            where = f'argument {index + 1}'
        return f'Argument error: {where} has a quotation mark: {item}. Fix: {QUOTE_HINT}'
    return None


def _parser() -> argparse.ArgumentParser:
    """定义已交付命令，未知命令和缺参数由argparse定位。

    参数: 无。返回: ArgumentParser，不读取任何配置或来源。
    异常: 原参数构造错误传播；解析时的帮助/坏参数分别SystemExit(0/2)。
    """
    parser = argparse.ArgumentParser(prog='chronaxis', description='Chronaxis: check and run analysis configurations')
    commands = parser.add_subparsers(dest='command', required=True)
    fast = commands.add_parser('fast', help='Check, explain or run a single-session same-frame integration')
    actions = fast.add_subparsers(dest='fast_command',required=True)
    for action in ('validate','explain','run'):
        sub = actions.add_parser(action)
        sub.add_argument('config')
        sub.add_argument('--process-count', type=int, default=None, help='Worker process limit for reading, decoding and per-frame evaluation in this run (overrides the config)')
        if action == 'run':
            sub.add_argument('--output',required=True)
            # CAN-TOOLS-01/D3：结束时默认打印文本摘要，json给程序读（内容与原来的一行JSON相同）。
            sub.add_argument('--format', choices=('text','json'), default='text', help='Summary at the end: text by default, json for programs')
    fast_batch = actions.add_parser('batch',help='Run independent files in parallel and publish a batch report')
    fast_batch.add_argument('config')
    fast_batch.add_argument('--output',required=True)
    fast_batch.add_argument('--process-count', type=int, default=None, help='Number of worker processes for independent jobs (overrides the config); no nested pools')
    fast_batch.add_argument('--total',action='store_true',help='Add up comparable metrics within one template')
    fast_batch.add_argument('--format', choices=('text','json'), default='text', help='Summary at the end: text by default, json for programs')
    # AI-PROG-01/B2：写配置前只读概览输入；不写文件，每次调用扫描一遍所给文件。
    inspect = commands.add_parser('inspect', help='Overview of inputs without changing them: frame IDs, time ranges, DBC signal units and value ranges, measured signals in MDF files')
    inspect.add_argument('inputs', nargs='+', help='ASC/BLF/MF4, MDF measurement or decoded signal CSV files, folders or wildcards; several allowed. For several ASC/BLF/MF4 files the joins between volumes are also listed')
    inspect.add_argument('--dbc', action='append', help='DBC path (decodes all channels) or CHANNEL=DBC path; can repeat')
    inspect.add_argument('--encoding', default='utf-8-sig', help='CSV encoding, default utf-8-sig')
    inspect.add_argument('--delimiter', default=',', help='CSV delimiter, default comma')
    inspect.add_argument('--format', choices=('text', 'json'), default='text', help='text by default, json for programs')
    # HTML-REPORT-01/D：不写--output时与原来完全一样，不写任何文件。
    inspect.add_argument('--output', help='Optional folder for an HTML report of the overview, inspect_report_<time>.html, to open in a browser; created if missing')
    # FRAME-CONVERT-01：报文文件工具（转换格式、截取时间段、比对，不分析、不需要DBC；CAN-TOOLS-03的解码导出要DBC或位段）；参数定义在can_cli。
    from .can_cli import NO_REPORT_HELP, add_can_commands
    add_can_commands(commands)
    guide = commands.add_parser('guide', help='Show the path of the AI guide')
    guide.add_argument('--language', choices=('zh', 'en'), default='zh', help='Guide language, default zh; writes no file')
    guide.add_argument('--output', help='Optional: save the full bilingual ZIP; the parent folder must exist and the target must not')
    manual = commands.add_parser('manual', help='Show the path of the Markdown user manual in the package')
    manual.add_argument('--language', choices=('zh', 'en'), default='zh', help='Manual language, default zh; writes no file')
    configuration = commands.add_parser('config', help='Create and check config files')
    configuration_actions = configuration.add_subparsers(dest='config_command', required=True)
    initialize = configuration_actions.add_parser('init', help='Create a new folder from a sample scenario')
    initialize.add_argument('scene', nargs='?', help='Scenario name; use --list to see the scenarios')
    initialize.add_argument('--list', action='store_true', help='List all scenarios; writes no file')
    initialize.add_argument('--output', help='New folder; its parent folder must exist')
    initialize.add_argument('--style', choices=('minimal','annotated'), default='annotated', help='default: the fully commented version')
    convert = configuration_actions.add_parser('convert', help='Convert between JSON and YAML, keeping types and values; comments are not kept')
    convert.add_argument('input', help='Analysis or batch config')
    convert.add_argument('--output', required=True, help='New .json/.yaml/.yml file; a config with relative paths must be written to the same folder')
    resolve = configuration_actions.add_parser('resolve', help='Show the effective config with absolute paths; can also show the defaults in use')
    resolve.add_argument('input', help='Analysis or batch config')
    resolve.add_argument('--output', help='Optional new JSON/YAML file; prints to the terminal when left out')
    resolve.add_argument('--format', choices=('json','yaml'), help='yaml in the terminal by default; for a file the extension decides')
    resolve.add_argument('--defaults', action='store_true', help='Also write the defaults that apply (execution, outputs, signals, rules and so on)')
    # 来源报告只按请求生成，不混入可重新加载的resolve输出。
    origins = configuration_actions.add_parser('origins', help='Show which config file each definition comes from; input data is not read')
    origins.add_argument('input', help='Analysis or batch config')
    origins.add_argument('--fields', action='store_true', help='List every field written in the configs; by default lists sources, signals and derived definitions')
    origins.add_argument('--format', choices=('text','json'), default='text', help='text by default, json for programs')
    # 静态命令只接受配置和明确后端；--output只写一份HTML报告（HTML-REPORT-01/D），帮助里写明是什么，免得误以为已经运行。
    for name, help_text in (('validate', 'Check the config, the bindings and whether it can run'),
                            ('explain', 'Show dependencies, backends and budgets')):
        check = commands.add_parser(name, help=help_text)
        check.add_argument('plan', help='Analysis plan in YAML or JSON; relative source paths are read from the config file folder')
        check.add_argument('--backend', choices=('reference', 'numpy', 'auto'), default=None,
                           help='Backend for this run (overrides the plan); the plan setting is used when left out')
        check.add_argument('--process-count', type=int, default=None, help='Read and decode process limit for this run (overrides the config); a positive integer; the config value is used when left out')
        check.add_argument('--format', choices=('text','json'), default='text',
                           help='readable text by default, json for programs')
        check.add_argument('--output', help=f'Optional folder for an HTML report of this {"check" if name == "validate" else "explanation"}, {name}_report_<time>.html, to open in a browser; '
                                            'created if missing; nothing is run')
    # 结果目录可复用；文件由本次时间区分，数值与格式仍来自同一个计划。
    execute = commands.add_parser('run', help='Run an analysis plan and publish results with time-stamped file names')
    execute.add_argument('plan', help='Analysis plan in YAML or JSON')
    execute.add_argument('--output', required=True, help='Result folder; can be reused; existing files are not overwritten')
    execute.add_argument('--work-dir', default=None, help='Optional new work folder; when left out AnalysisRunner uses its own temporary folder')
    execute.add_argument('--backend', choices=('reference', 'numpy', 'auto'), default=None,
                         help='Backend for this run (overrides the plan); the plan setting is used when left out')
    execute.add_argument('--process-count', type=int, default=None, help='Read and decode process limit for this run (overrides the config); a positive integer; the config value is used when left out')
    # EVENT-REPORT-01：只对本次运行打开事件报告，不改配置文件；配置里写outputs.event_report: true效果相同。
    execute.add_argument('--event-report', action='store_true',
                         help='Also write an event report text file for this run: counts, times, durations and the input file of each event')
    execute.add_argument('--no-report', action='store_true', help=NO_REPORT_HELP)
    # CAN-TOOLS-01/D3：结束时默认打印文本摘要；json为原来的一行JSON（含各结果表前20行预览），给程序读。
    execute.add_argument('--format', choices=('text', 'json'), default='text',
                         help='Summary at the end: text by default (result files, row counts, exports and notes); json for programs, which also has the first 20 rows of each result table')
    batch = commands.add_parser('batch', help='Run independent analysis jobs as a batch')
    batch_actions = batch.add_subparsers(dest='batch_command', required=True)
    batch_run = batch_actions.add_parser('run', help='Run a batch YAML or JSON and save the status of each job')
    batch_run.add_argument('plan', help='Batch YAML or JSON; job plan paths are relative to its folder')
    batch_run.add_argument('--output', required=True, help='Batch result folder; can be reused; each batch gets its own time stamp')
    batch_run.add_argument('--process-count', type=int, default=None, help='Optional number of jobs run at the same time; a positive integer')
    batch_run.add_argument('--no-report', action='store_true', help='Do not write the HTML reports of the batch and of its jobs')
    batch_run.add_argument('--format', choices=('text', 'json'), default='text', help='Summary at the end: text by default, json for programs')
    return parser


def _run_inspect(arguments: argparse.Namespace, given: 'list[str]') -> int:
    """执行chronaxis inspect：概览输入，写了--output时另写一份HTML报告（HTML-REPORT-01/D1）。

    参数:
        arguments (argparse.Namespace): 解析后的命令参数。
        given (list[str]): 命令名之后的全部参数，写进报告的命令行。
    返回: 0为全部文件读出，1为有文件读不出（其余文件照常概览，报告照写）。
    异常: ValueError为--dbc写法不对；OSError为建不了文件夹或写不出报告；由main统一报错。
    """
    from .input_overview import overview, overview_text, parse_dbc_options
    dbc = parse_dbc_options(arguments.dbc)
    options = dict(dbc=dbc, encoding=arguments.encoding, delimiter=arguments.delimiter)
    if arguments.output is None:
        report = overview(arguments.inputs, **options)
        print(json.dumps(report, ensure_ascii=False, allow_nan=False) if arguments.format == 'json' else overview_text(report))
    else:
        # 报告的代码只在写了--output时加载；文件夹在读输入之前建好，建不了时马上报错，不等读完。
        from functools import partial
        from .report.common import TaskClock, command_line, show_and_write
        from .report.inspect_page import write_inspect_report
        clock, folder = TaskClock(), Path(arguments.output).absolute()
        folder.mkdir(parents=True, exist_ok=True)
        report = overview(arguments.inputs, **options)
        with command_line(given):
            show_and_write(report, None if arguments.format == 'json' else overview_text(report),
                           partial(write_inspect_report, folder, report, clock=clock, inputs=arguments.inputs, **options))
    # 逐文件记录读取失败并继续其他文件；任一文件失败时退出码为1。
    return 1 if any('error' in item for item in report['files']) else 0


def main(argv=None) -> int:
    """执行共享CLI并给出固定退出码，完整事实保在报告和原异常中。

    参数: argv为参数字符串序列或None（使用进程参数）。
    返回: 0成功、130取消；失败按入口/阶段返回1或2。普通文件失败为1，
        fast单会话准备失败（含文件错误）为2、运行失败为1；批量规则见手册CLI。
    异常: argparse帮助/参数错误按标准抛SystemExit；MemoryError及内部编程错误不伪装配置错误。
    副作用: 静态命令只读计划；run分析后发布本次时间文件到可复用目录。
    """
    # Windows上引号里以\结尾的路径会多出一个引号、吞掉后面的参数（WIN-PATH-01）：在argparse之前先查，
    # 否则被吞掉的必填参数会报成“缺少参数”，看不出真正原因。
    given = sys.argv[1:] if argv is None else list(argv)
    problem = quoted_argument(given)
    if problem is not None:
        print(problem, file=sys.stderr)
        return 2
    arguments = _parser().parse_args(given)
    operation = {'guide': 'Guide', 'manual': 'Guide'}.get(arguments.command, 'Plan')
    try:
        if arguments.command == 'guide':
            # 默认只定位已经存在的README；显式output才生成独立副本。
            from .user_guide import export_guide, guide_path
            print(export_guide(arguments.output) if arguments.output else guide_path(arguments.language))
            return 0
        if arguments.command == 'manual':
            # 只显示随包手册首页路径；不复制、不解压，也不读取业务数据。
            from .user_guide import manual_path
            print(manual_path(arguments.language))
            return 0
        if arguments.command == 'inspect':
            return _run_inspect(arguments, given)
        if arguments.command == 'fast':
            from .fast.cli import execute
            return execute(arguments)
        if arguments.command == 'config':
            from .configuration.cli import run_configuration_cli
            return run_configuration_cli(arguments)
        if arguments.command == 'batch':
            from .batch.cli import run_batch_cli
            return run_batch_cli(arguments, given)
        if arguments.command == 'can':
            # 报文文件转换：配置错误2、文件或转换失败1，失败时只删除本次自己的文件。
            from .can_cli import run_can_cli
            return run_can_cli(arguments, given)
        # 帮助和参数错误先由argparse结束；只有实际计划命令才加载计划依赖。
        from .analysis_cli import run_analysis, run_static, run_static_report
        if arguments.command == 'run':
            return run_analysis(arguments, given)
        return run_static(arguments) if arguments.output is None else run_static_report(arguments, given)
    except KeyboardInterrupt:
        # 发布器已尝试最小收尾并保恢复owner；CLI退出后系统还会关闭进程持有的FD。
        if arguments.command == 'run':
            message = 'Analysis cancelled; output may already be published, check the folder ' + str(Path(arguments.output).absolute())
        elif arguments.command == 'can' and arguments.can_command == 'compare':
            # 比对可能不写文件（没给--output）：只说本次写的文件已删除（CAN-TOOLS-02）。
            message = 'Comparison cancelled; this run\'s files were deleted'
        elif arguments.command == 'can' and arguments.can_command == 'decode':
            # 解码导出（CAN-TOOLS-03）：暂存与已写的文件都已删除。
            message = 'Decode cancelled; this run\'s temporary files and written files were deleted, and files already in the result folder are unchanged: ' + str(Path(arguments.output).absolute())
        elif arguments.command == 'can':
            message = 'Conversion cancelled; this run\'s temporary files and moved files were deleted, and files already in the result folder are unchanged: ' + str(Path(arguments.output).absolute())
        elif arguments.command == 'batch':
            message = 'Batch cancelled; check the job results and the batch report folder ' + str(Path(arguments.output).absolute())
        else:
            message = 'Plan operation cancelled.'
        print(message, file=sys.stderr)
        return 130
    except NotImplementedError as error:
        print(operation + ' feature not available: ' + str(error), file=sys.stderr)
        return 1
    except OSError as error:
        # 只看不算的三个命令自己读不到文件时另有报错，走到这里的只有建文件夹与写HTML报告。
        if arguments.command in ('inspect', 'validate', 'explain') and getattr(arguments, 'output', None) is not None:
            operation = 'Report'
        print(operation + ' file operation failed: ' + str(error), file=sys.stderr)
        return 1
    except ValueError as error:
        if arguments.command in ('run', 'batch'):
            # run只把明确的配置异常归为2；未包装的内部ValueError仍保原异常传播。
            from .planning.checks import PlanValidationError
            if not isinstance(error, PlanValidationError):
                raise
        from .analysis_cli import configuration_failure
        code, document, text = configuration_failure(error, operation)
        if arguments.command in ('validate','explain') and arguments.format=='json' and document is not None:
            print(json.dumps(document,ensure_ascii=False,allow_nan=False))
        else:
            print(text, file=sys.stderr)
        return code
