"""按公开源码清单运行CI分组，并记录全部测试模块的唯一归属。

输入是当前源码树及core/input/docs/install分组；所有公开unit测试均进入一个组，
没有专门分类的新测试默认进入core。仅沿用公开导出已有的内部测试排除清单，
不会因导入失败、缺少Node或资料锁漂移而跳过。报告写到显式路径；运行状态原样返回。
运行测试前设置CHRONAXIS_INTERNAL_CHECKS=1（调用者已显式设置时保持原值），
让程序内部算出的数值数组也做完整逐值检查；测试启动的子进程继承该设置。

两种运行方式，测试内容与分组相同：
- 默认（--jobs 1）：在本进程里依次装载并运行所选组的全部模块。
- --jobs N（N大于1）：每个测试模块各起一个子进程（本脚本加--module），同时最多N个；本进程不装载
  测试，只分派、等待并把各模块的结果按清单次序合并成同样格式的报告，另记每个模块的耗时。
  各模块之间不再共用进程内的状态，共用同一个源码根和临时目录。
--module只运行清单里的一个模块，环境与整组运行相同；并行时的子进程就是这样启动的。
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import locale
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import perf_counter
import unittest

from export_public_source import EXCLUDED_TESTS, PUBLIC_TOOLS, included


ROOT = Path(__file__).resolve().parents[1]
GROUPS = ('core', 'input', 'docs', 'install')
INSTALL_MODULES = {'test_software_version', 'test_user_flow_dependencies'}
DOC_PREFIXES = ('test_ai_', 'test_english_', 'test_manual_', 'test_guide_')
INPUT_TOKENS = ('asc', 'blf', 'can', 'csv', 'dbc', 'input', 'export')


def group_for(module):
    """确定unit模块的唯一执行组，没有专门分类的新模块默认进入core。

    参数: module为相对于tests/unit的点分模块名称。返回: 四种分组名之一。
    异常: 无；不导入或执行测试，分组不决定是否纳入测试总集。
    """
    name = module.rsplit('.', 1)[-1]
    if name in INSTALL_MODULES:
        return 'install'
    if name.startswith(DOC_PREFIXES):
        return 'docs'
    if any(token in name.removeprefix('test_').split('_') for token in INPUT_TOKENS):
        return 'input'
    return 'core'


def inventory(root=ROOT):
    """枚举全部公开unit及已发布的文档工具测试，并验证无遗漏或重复。

    参数: root为当前仓库或独立公开树根目录。返回: 各组模块列表及实际排除文件列表。
    异常: ValueError为不存在的测试目录、模块重名、缺项或重复；不运行测试。
    """
    root = Path(root)
    unit = root / 'tests/unit'
    if not unit.is_dir():
        raise ValueError('缺少公开unit测试目录：' + str(unit))
    groups = {name: [] for name in GROUPS}
    excluded, expected = [], []
    # 递归发现新增测试，不能因未更新一份手工文件名列表而静默漏跑。
    for path in sorted(unit.rglob('test_*.py')):
        relative = path.relative_to(root).as_posix()
        if not included(relative):
            if path.name not in EXCLUDED_TESTS:
                raise ValueError('公开测试出现未说明的排除项：' + relative)
            excluded.append(relative)
            continue
        module = '.'.join(path.relative_to(unit).with_suffix('').parts)
        expected.append(module)
        groups[group_for(module)].append(module)
    # 工具测试也以发布白名单为准；与unit同名会造成import命中错误，因此直接报错。
    for path in sorted((root / 'tools').glob('test_*.py')):
        if path.name in PUBLIC_TOOLS:
            expected.append(path.stem)
            groups['docs'].append(path.stem)
    actual = [module for group in groups.values() for module in group]
    if not expected or len(actual) != len(set(actual)) or sorted(actual) != sorted(expected):
        raise ValueError('公开测试分组存在遗漏、重复或空测试总集')
    return groups, excluded


def run_in_process(modules):
    """在本进程装载并运行给定模块，返回测试结果。

    参数: modules为点分模块名列表，按给定次序装载；调用前须已把测试目录加入查找路径并切到源码根。
    返回: 字典，含tests_run、failures、errors、跳过项skipped（各带原因）和是否全部通过passed。
    异常: 模块导入时抛出ImportError以外的错误原样传播；ImportError由unittest记成一条出错的测试。
    """
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(module) for module in modules)
    # buffer=True只在测试没通过时显示它的输出；verbosity=1每项打印一个字符。
    result = unittest.TextTestRunner(verbosity=1, buffer=True).run(suite)
    return {'tests_run': result.testsRun,
            'failures': [test.id() for test, _ in result.failures],
            'errors': [test.id() for test, _ in result.errors],
            'skipped': [{'test': test.id(), 'reason': reason} for test, reason in result.skipped],
            'passed': result.wasSuccessful()}


def merge_results(modules, outcomes):
    """把各模块子进程的结果按清单次序合并成一份结果。

    参数: modules为清单次序的模块名；outcomes把模块名映射到字典，其中result是该子进程报告里的测试结果
          （没有写出报告时为None），exit_code是子进程退出码，seconds是从启动到结束的秒数。
    返回: 字典，前五项与run_in_process相同；module_results逐模块列出项数、耗时、退出码和是否通过。
    异常: outcomes缺少某个模块时KeyError，表示分派有遗漏，不当作通过。
    """
    merged = {'tests_run': 0, 'failures': [], 'errors': [], 'skipped': [], 'passed': True, 'module_results': []}
    for module in modules:
        outcome = outcomes[module]
        result, code = outcome['result'], outcome['exit_code']
        if result is None:
            # 子进程没有写出报告：解释器崩溃、被终止，或模块导入时抛出了ImportError以外的错误。
            merged['errors'].append(f'{module}（子进程没有写出结果，退出码{code}）')
            passed = False
        else:
            merged['tests_run'] += result['tests_run']
            for key in ('failures', 'errors', 'skipped'):
                merged[key].extend(result[key])
            # 报告说通过而退出码不是0（例如测试跑完后进程在退出时出错）也算没通过，并留下一条说明。
            passed = bool(result['passed']) and code == 0
            if result['passed'] and code != 0:
                merged['errors'].append(f'{module}（测试结果为通过，但子进程退出码为{code}）')
        merged['passed'] = merged['passed'] and passed
        merged['module_results'].append({'module': module, 'tests_run': None if result is None else result['tests_run'],
                                         'seconds': round(outcome['seconds'], 2), 'exit_code': code, 'passed': passed})
    return merged


def interpreter_flags():
    """返回要原样传给子进程的解释器选项，使子进程与本进程的文本编码和字节码设置相同。

    参数: 无。返回: 选项列表，可能含'-X', 'utf8'和'-B'。异常: 无。
    """
    flags = []
    if sys.flags.utf8_mode:
        flags += ['-X', 'utf8']
    if sys.dont_write_bytecode:
        flags.append('-B')
    return flags


def emit(text):
    """打印一行并立即送出；终端编码写不出的字符换成替代符，不让进度输出中断测试运行。

    参数: text为要打印的一行文字，不带换行。返回: None。异常: 输出流已关闭等系统错误原样传播。
    """
    encoding = sys.stdout.encoding or 'utf-8'
    sys.stdout.write(text.encode(encoding, 'replace').decode(encoding) + '\n')
    sys.stdout.flush()


def run_in_children(modules, jobs):
    """每个模块起一个子进程运行，同时最多jobs个，返回合并后的结果。

    参数: modules为清单次序的模块名；jobs为同时运行的子进程数，须大于1。
    返回: merge_results的返回值，另加jobs和整体耗时wall_seconds。
    异常: 子进程无法启动等系统错误原样传播；传播前终止本次已启动、仍在运行的子进程。
    副作用: 逐模块打印一行进度；没通过的模块打印它的完整输出。临时报告目录在返回时删除。
    """
    unit = ROOT / 'tests/unit'

    def source_size(module):
        """返回模块源文件的字节数；工具目录里的文档测试不在tests/unit下，另找一处。"""
        path = unit / (module.replace('.', '/') + '.py')
        return (path if path.is_file() else ROOT / 'tools' / (module + '.py')).stat().st_size

    # 文件大的模块通常更慢，先启动它们，避免最后只剩一个长模块独自运行。
    # 依据：2026-12-12一次试跑的各模块耗时，按这个次序估算的总耗时比清单次序少约4%，接近按实际耗时排序。
    order = sorted(modules, key=source_size, reverse=True)
    # 子进程输出只供人看：本进程是UTF-8模式时子进程也是，否则子进程按系统默认编码写管道。
    encoding = 'utf-8' if sys.flags.utf8_mode else locale.getpreferredencoding(False)
    # running是已启动、还没结束的子进程；stopping置位后不再启动新的子进程。两者都在guard保护下读写。
    running, guard, stopping = set(), Lock(), Event()
    outcomes = {}

    def run_one(module, report):
        """运行一个模块的子进程并计时。参数: 模块名与它的临时报告路径。返回: (模块名, 结果字典, 输出文本)。"""
        command = [sys.executable, *interpreter_flags(), str(Path(__file__).resolve()),
                   '--module', module, '--report', str(report)]
        started = perf_counter()
        # 启动与登记放在同一把锁里：收尾时要么看得到这个子进程并终止它，要么它根本没有启动。
        with guard:
            if stopping.is_set():
                raise RuntimeError('并行运行已中止，不再启动：' + module)
            # 标准输入不交给子进程，避免多个子进程争读同一个终端；标准错误并入标准输出，保持原来的先后次序。
            process = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            running.add(process)
        try:
            output = process.communicate()[0]
        finally:
            with guard:
                running.discard(process)
        seconds = perf_counter() - started
        # 报告缺失或读不出来都按“没有写出结果”处理，由merge_results记成出错。
        try:
            result = json.loads(report.read_text(encoding='utf-8'))['result']
        except (OSError, ValueError, KeyError):
            result = None
        # 子进程在Windows上按回车加换行结束每一行；统一成换行，转给本进程的输出时不会多出空行。
        return module, {'result': result, 'exit_code': process.returncode, 'seconds': seconds}, \
            output.decode(encoding, 'replace').replace('\r\n', '\n')

    started = perf_counter()
    with TemporaryDirectory(prefix='ci-jobs-') as directory:
        pool = ThreadPoolExecutor(max_workers=jobs)
        try:
            futures = [pool.submit(run_one, module, Path(directory) / f'{index}.json')
                       for index, module in enumerate(order)]
            for done, future in enumerate(as_completed(futures), 1):
                module, outcome, output = future.result()
                outcomes[module] = outcome
                ok = outcome['result'] is not None and outcome['result']['passed'] and outcome['exit_code'] == 0
                tests = '无结果' if outcome['result'] is None else f"{outcome['result']['tests_run']}项"
                emit(f"[{done}/{len(order)}] {module} {tests} {outcome['seconds']:.1f}秒 {'通过' if ok else '没通过'}")
                # 没通过的模块给出它的完整输出（失败的测试、回溯），通过的模块只留上面一行。
                if not ok:
                    emit(output)
        except BaseException:
            # 出错或被打断：不再启动排队中的模块，并终止已启动的子进程，不留下继续占用处理器的测试。
            # 只终止子进程本身；测试自己另起的进程不在这里追踪。
            pool.shutdown(wait=False, cancel_futures=True)
            with guard:
                stopping.set()
                for process in running:
                    process.kill()
            raise
        finally:
            pool.shutdown(wait=True)
    merged = merge_results(modules, outcomes)
    merged.update(jobs=jobs, wall_seconds=round(perf_counter() - started, 1))
    return merged


def main(argv=None):
    """运行所选组，保存模块清单和实际测试结果，失败返回非零退出码。

    参数: argv为可选命令行参数；--list-only只检查分组；--report为可选JSON报告；
          --jobs为同时运行的模块数（默认1，在本进程依次运行）；--module只运行清单里的一个模块。
    返回: int，全部通过或仅清单检查为0，任何测试错误/失败为1。
    异常: 文件系统和分组错误直接传播；不吞掉测试导入失败或变相跳过缺失工具。
          --jobs小于1、--module不在所选组的清单里时ValueError。
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--group', choices=(*GROUPS, 'all'), default='all')
    parser.add_argument('--list-only', action='store_true')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--jobs', type=int, default=1,
                        help='同时运行的测试模块数；大于1时每个模块各起一个子进程（默认1）')
    parser.add_argument('--module', help='只运行清单里的这一个模块')
    args = parser.parse_args(argv)
    if args.jobs < 1:
        raise ValueError('--jobs须为不小于1的整数：' + str(args.jobs))
    groups, excluded = inventory()
    summary = {'device_label': os.environ.get('CHRONAXIS_DEVICE_LABEL', 'pending'),
               'groups': groups, 'excluded_internal_tests': excluded,
               'group': args.group, 'executed': False}
    code = 0
    if not args.list_only:
        # 必须在加载测试模块（进而导入产品）之前设置；产品只在导入时读一次。子进程继承这个值。
        os.environ.setdefault('CHRONAXIS_INTERNAL_CHECKS', '1')
        summary['internal_checks'] = os.environ['CHRONAXIS_INTERNAL_CHECKS']
        modules = [module for group, items in groups.items()
                   if args.group in ('all', group) for module in items]
        if not modules:
            raise ValueError('所选CI组没有测试：' + args.group)
        if args.module is not None:
            if args.module not in modules:
                raise ValueError('所选CI组的清单里没有这个模块：' + args.module)
            modules = [args.module]
            summary['module'] = args.module
        if args.jobs > 1 and len(modules) > 1:
            # 并行：本进程不装载测试，也不需要测试目录在查找路径里；各子进程自己准备。
            result = run_in_children(modules, args.jobs)
        else:
            # 产品通过前置pip install -e .[test]导入；这里只加入测试及文档工具模块路径。
            for directory in (ROOT, ROOT / 'tools', ROOT / 'tests/unit'):
                sys.path.insert(0, str(directory))
            os.chdir(ROOT)
            result = run_in_process(modules)
        summary.update(executed=True, **result)
        # 并行时父进程靠这一项取回子进程的结果；与上面展开的各项内容相同。
        if args.module is not None:
            summary['result'] = result
        code = 0 if result['passed'] else 1
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # 控制台仅给数目和结果；完整模块清单及跳过原因由报告明确保存。
    print(json.dumps({'groups': {name: len(items) for name, items in groups.items()},
                      'excluded': len(excluded), 'tests_run': summary.get('tests_run'),
                      'passed': summary.get('passed'), 'report': str(args.report) if args.report else None},
                     ensure_ascii=False))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
