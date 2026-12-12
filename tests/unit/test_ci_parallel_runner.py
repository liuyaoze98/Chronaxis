"""检查CI测试工具按模块并行运行（--jobs）时，报告与在一个进程里依次运行的报告内容相同。

做法分两部分：
1. 合并函数merge_results直接用编好的各模块结果核对：次序按清单而不是完成先后，失败、出错和跳过逐条
   传递，子进程没有写出结果或退出码与结果不符时记为出错。
2. 在自动清理的合成目录里放一份工具副本、一个把全部测试都算作公开的清单替身和几个很小的测试模块，
   实际运行工具：同一批模块分别用--jobs 1和--jobs 3各跑一次，比较两份报告。合成模块覆盖通过、
   失败、出错、跳过、导入失败、测试自己另起进程，以及分属两个组的情况。
合成模块不导入产品，不读取日志或联网；每次运行工具都另起解释器进程，所以这个模块要几秒钟。
没有覆盖：并行运行中途被打断时终止子进程的收尾，这一段只有人工核对。
"""

import json
from pathlib import Path
from runpy import run_path
from shutil import copyfile
import subprocess
import sys
import unittest
from unittest.mock import patch

from workspace_fixtures import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'tools/run_ci_tests.py'
with patch.object(sys, 'path', [str(ROOT / 'tools'), *sys.path]):
    HELPERS = run_path(str(TOOL))

# 清单替身：工具只从export_public_source取这三个名字。合成目录里的测试全部算公开、没有排除项。
INVENTORY_STUB = '''"""合成目录用的清单替身。"""
EXCLUDED_TESTS = set()
PUBLIC_TOOLS = set()


def included(name):
    """参数: name为相对文件名。返回: 恒为True。异常: 无。"""
    return True
'''

# 合成测试模块。名字里带csv的那个按工具的分组规则进入input组，其余进入core组。
MODULES = {
    'test_synthetic_pass': '''import unittest


class PassTests(unittest.TestCase):
    def test_one(self):
        self.assertTrue(True)

    def test_two(self):
        self.assertEqual(1 + 1, 2)
''',
    'test_synthetic_fail': '''import unittest


class FailTests(unittest.TestCase):
    def test_fails(self):
        self.assertEqual(1, 2)

    def test_errors(self):
        raise RuntimeError('synthetic error')

    def test_passes(self):
        self.assertTrue(True)
''',
    'test_synthetic_skip': '''import unittest


class SkipTests(unittest.TestCase):
    @unittest.skip('synthetic skip reason')
    def test_skipped(self):
        self.fail('must not run')

    def test_passes(self):
        self.assertTrue(True)
''',
    # 导入失败：unittest把它记成一条出错的测试，两种运行方式都应如此。
    'test_synthetic_missing': 'import module_that_does_not_exist_for_ci_parallel\n',
    # 测试自己用spawn方式另起进程：新进程会重新导入主程序（即工具脚本），不能因此把测试再跑一遍。
    'test_synthetic_spawn': '''import multiprocessing
import unittest


def work(queue):
    queue.put('done')


class SpawnTests(unittest.TestCase):
    def test_worker_runs_target_only(self):
        context = multiprocessing.get_context('spawn')
        queue = context.Queue()
        process = context.Process(target=work, args=(queue,))
        process.start()
        self.assertEqual(queue.get(timeout=120), 'done')
        process.join(120)
        self.assertEqual(process.exitcode, 0)
''',
    # 属于input组，在清单里排最后；补一段注释让它成为最大的文件，并行时最先启动，
    # 这样“启动次序”与“清单次序”不同，能查出合并时有没有按清单次序排。
    'test_synthetic_csv': '''import unittest


class CsvTests(unittest.TestCase):
    def test_fails(self):
        self.assertIn('x', 'abc')
''' + '# padding\n' * 200,
}
# 测试一结束就让解释器以退出码3结束，模拟崩溃：子进程不会写出结果。
CRASH_MODULE = '''import os
import unittest


class CrashTests(unittest.TestCase):
    def test_exits_interpreter(self):
        os._exit(3)
'''


def build_tree(root, modules):
    """在root下建立一棵能独立运行工具的合成源码树。

    参数: root为已存在的空目录；modules把模块名映射到源码文字。返回: None。
    异常: 文件系统错误原样传播。副作用: 只在root下写文件。
    """
    (root / 'tools').mkdir()
    (root / 'tests/unit').mkdir(parents=True)
    # 工具副本的源码根是合成目录，它启动的子进程也是这份副本。
    copyfile(TOOL, root / 'tools/run_ci_tests.py')
    (root / 'tools/export_public_source.py').write_text(INVENTORY_STUB, encoding='utf-8')
    for name, source in modules.items():
        (root / 'tests/unit' / (name + '.py')).write_text(source, encoding='utf-8')


def run_tool(root, name, *arguments):
    """在合成源码树里运行工具副本一次。

    参数: root为合成源码树；name为本次报告的文件名；arguments为追加的命令行参数。
    返回: (退出码, 报告字典或None, 输出文字)；工具没有写出报告时报告为None。
    异常: 超过300秒未结束时subprocess.TimeoutExpired。
    """
    report = root / 'reports' / (name + '.json')
    done = subprocess.run([sys.executable, '-X', 'utf8', '-B', str(root / 'tools/run_ci_tests.py'),
                           *arguments, '--report', str(report)],
                          cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    summary = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else None
    return done.returncode, summary, done.stdout.decode('utf-8', 'replace')


class MergeResultsTests(unittest.TestCase):
    """不起进程，直接核对各模块结果的合并规则。"""

    def test_merge_follows_inventory_order_and_carries_every_entry(self):
        """参数: 无。返回: None。异常: 断言失败；合并次序取清单次序，失败、出错、跳过逐条保留。"""
        outcomes = {
            # 故意按与清单相反的次序给出，合并结果不应受字典次序或完成先后影响。
            'b': {'result': {'tests_run': 3, 'failures': ['b.T.f'], 'errors': [],
                             'skipped': [{'test': 'b.T.s', 'reason': 'r'}], 'passed': False},
                  'exit_code': 1, 'seconds': 2.345},
            'a': {'result': {'tests_run': 2, 'failures': [], 'errors': ['a.T.e'], 'skipped': [], 'passed': False},
                  'exit_code': 1, 'seconds': 1.0},
            'c': {'result': {'tests_run': 4, 'failures': [], 'errors': [], 'skipped': [], 'passed': True},
                  'exit_code': 0, 'seconds': 0.5},
        }
        merged = HELPERS['merge_results'](['a', 'b', 'c'], outcomes)
        self.assertEqual(merged['tests_run'], 9)
        self.assertEqual(merged['failures'], ['b.T.f'])
        self.assertEqual(merged['errors'], ['a.T.e'])
        self.assertEqual(merged['skipped'], [{'test': 'b.T.s', 'reason': 'r'}])
        self.assertFalse(merged['passed'])
        self.assertEqual(merged['module_results'],
                         [{'module': 'a', 'tests_run': 2, 'seconds': 1.0, 'exit_code': 1, 'passed': False},
                          {'module': 'b', 'tests_run': 3, 'seconds': 2.35, 'exit_code': 1, 'passed': False},
                          {'module': 'c', 'tests_run': 4, 'seconds': 0.5, 'exit_code': 0, 'passed': True}])

    def test_merge_passes_only_when_every_module_passes(self):
        """参数: 无。返回: None。异常: 断言失败；全部模块通过才算通过。"""
        clean = {'tests_run': 1, 'failures': [], 'errors': [], 'skipped': [], 'passed': True}
        outcomes = {name: {'result': dict(clean), 'exit_code': 0, 'seconds': 0.1} for name in ('a', 'b')}
        merged = HELPERS['merge_results'](['a', 'b'], outcomes)
        self.assertTrue(merged['passed'])
        self.assertEqual((merged['tests_run'], merged['failures'], merged['errors']), (2, [], []))

    def test_merge_reports_missing_result_and_exit_code_mismatch(self):
        """参数: 无。返回: None。异常: 断言失败；没有结果、或结果通过而退出码非0，都记为出错且整体不通过。"""
        clean = {'tests_run': 1, 'failures': [], 'errors': [], 'skipped': [], 'passed': True}
        outcomes = {'a': {'result': None, 'exit_code': 3, 'seconds': 0.2},
                    'b': {'result': dict(clean), 'exit_code': 5, 'seconds': 0.2},
                    'c': {'result': dict(clean), 'exit_code': 0, 'seconds': 0.2}}
        merged = HELPERS['merge_results'](['a', 'b', 'c'], outcomes)
        self.assertFalse(merged['passed'])
        self.assertEqual(merged['tests_run'], 2)
        self.assertEqual(len(merged['errors']), 2)
        self.assertIn('a（', merged['errors'][0])
        self.assertIn('退出码3', merged['errors'][0])
        self.assertIn('b（', merged['errors'][1])
        self.assertIn('退出码为5', merged['errors'][1])
        self.assertEqual([item['passed'] for item in merged['module_results']], [False, False, True])
        self.assertIsNone(merged['module_results'][0]['tests_run'])

    def test_merge_refuses_incomplete_outcomes(self):
        """参数: 无。返回: None。异常: 断言失败；少了某个模块的结果不能悄悄算通过。"""
        with self.assertRaises(KeyError):
            HELPERS['merge_results'](['a', 'b'], {'a': {'result': None, 'exit_code': 1, 'seconds': 0.0}})


class ParallelRunTests(unittest.TestCase):
    """在合成源码树上实际运行工具，比较依次运行与并行运行的报告。"""

    @classmethod
    def setUpClass(cls):
        """建立合成源码树，并各运行一次依次方式和并行方式。

        参数: 无。返回: None。异常: 文件系统错误与超时原样传播。两次运行的结果供本类各测试共用，
        避免每个测试都重新起一批解释器进程。
        """
        cls.directory = TemporaryDirectory(prefix='ci-parallel-')
        cls.addClassCleanup(cls.directory.cleanup)
        cls.root = Path(cls.directory.name)
        build_tree(cls.root, MODULES)
        cls.sequential = run_tool(cls.root, 'sequential')
        cls.parallel = run_tool(cls.root, 'parallel', '--jobs', '3')

    def test_sequential_run_reports_the_expected_synthetic_results(self):
        """参数: 无。返回: None。异常: 断言失败；先确认合成模块在原有运行方式下的结果符合构造。"""
        code, summary, output = self.sequential
        self.assertEqual(code, 1, output)
        self.assertEqual(summary['groups']['core'],
                         ['test_synthetic_fail', 'test_synthetic_missing', 'test_synthetic_pass',
                          'test_synthetic_skip', 'test_synthetic_spawn'])
        self.assertEqual(summary['groups']['input'], ['test_synthetic_csv'])
        self.assertEqual(summary['tests_run'], 10)
        self.assertEqual(summary['failures'], ['test_synthetic_fail.FailTests.test_fails',
                                               'test_synthetic_csv.CsvTests.test_fails'])
        self.assertEqual(summary['errors'], ['test_synthetic_fail.FailTests.test_errors',
                                             'unittest.loader._FailedTest.test_synthetic_missing'])
        self.assertEqual(summary['skipped'], [{'test': 'test_synthetic_skip.SkipTests.test_skipped',
                                               'reason': 'synthetic skip reason'}])
        self.assertFalse(summary['passed'])
        # 依次运行的报告不带并行才有的项，格式与加入--jobs之前相同。
        for key in ('jobs', 'wall_seconds', 'module_results', 'module', 'result'):
            self.assertNotIn(key, summary)

    def test_parallel_report_equals_sequential_report(self):
        """参数: 无。返回: None。异常: 断言失败；并行与依次运行在项数、各类条目及其次序、结论和退出码上相同。"""
        code, summary, output = self.parallel
        self.assertEqual(code, self.sequential[0], output)
        for key in ('groups', 'excluded_internal_tests', 'group', 'executed', 'internal_checks',
                    'tests_run', 'failures', 'errors', 'skipped', 'passed'):
            self.assertEqual(summary[key], self.sequential[1][key], key)

    def test_parallel_report_adds_per_module_results_in_inventory_order(self):
        """参数: 无。返回: None。异常: 断言失败；并行报告另记进程数、总耗时和清单次序的逐模块结果。"""
        _, summary, output = self.parallel
        self.assertEqual(summary['jobs'], 3)
        self.assertGreater(summary['wall_seconds'], 0)
        modules = summary['module_results']
        self.assertEqual([item['module'] for item in modules],
                         summary['groups']['core'] + summary['groups']['input'])
        self.assertEqual({item['module']: item['tests_run'] for item in modules},
                         {'test_synthetic_fail': 3, 'test_synthetic_missing': 1, 'test_synthetic_pass': 2,
                          'test_synthetic_skip': 2, 'test_synthetic_spawn': 1, 'test_synthetic_csv': 1})
        self.assertEqual({item['module'] for item in modules if item['passed']},
                         {'test_synthetic_pass', 'test_synthetic_skip', 'test_synthetic_spawn'})
        for item in modules:
            self.assertEqual(item['exit_code'], 0 if item['passed'] else 1, item)
            self.assertGreater(item['seconds'], 0)
        # 没通过的模块在父进程的输出里带有它自己的失败内容，通过的模块只有一行进度。
        self.assertIn('synthetic error', output)
        self.assertIn('[6/6]', output)

    def test_module_option_runs_one_inventory_module(self):
        """参数: 无。返回: None。异常: 断言失败；--module只运行指定模块，清单外的名字被拒绝。"""
        code, summary, output = run_tool(self.root, 'one', '--module', 'test_synthetic_skip')
        self.assertEqual(code, 0, output)
        self.assertEqual((summary['module'], summary['tests_run'], summary['passed']), ('test_synthetic_skip', 2, True))
        self.assertEqual(summary['result']['skipped'], summary['skipped'])
        # 所选组里没有这个模块（它在core组），也按不在清单处理。
        for name, arguments in (('unknown', ('--module', 'test_not_in_inventory')),
                                ('other-group', ('--group', 'input', '--module', 'test_synthetic_skip'))):
            with self.subTest(name=name):
                code, summary, output = run_tool(self.root, name, *arguments)
                self.assertNotEqual(code, 0)
                self.assertIsNone(summary)
                self.assertIn('清单里没有这个模块', output)

    def test_jobs_must_be_positive(self):
        """参数: 无。返回: None。异常: 断言失败；--jobs小于1时报错，不当作依次运行。"""
        code, summary, output = run_tool(self.root, 'zero', '--jobs', '0')
        self.assertNotEqual(code, 0)
        self.assertIsNone(summary)
        self.assertIn('--jobs须为不小于1的整数', output)


class ParallelCrashTests(unittest.TestCase):
    """某个模块的子进程没有写出结果时，并行运行要报告它并且不算通过。"""

    def test_module_without_result_is_an_error_and_others_still_count(self):
        """参数: 无。返回: None。异常: 断言失败；崩溃的模块记为出错，其余模块的结果照常计入。"""
        with TemporaryDirectory(prefix='ci-parallel-crash-') as directory:
            root = Path(directory)
            build_tree(root, {'test_synthetic_pass': MODULES['test_synthetic_pass'],
                              'test_synthetic_skip': MODULES['test_synthetic_skip'],
                              'test_synthetic_crash': CRASH_MODULE})
            code, summary, output = run_tool(root, 'crash', '--jobs', '2')
        self.assertEqual(code, 1, output)
        self.assertFalse(summary['passed'])
        self.assertEqual(summary['tests_run'], 4)
        self.assertEqual(summary['failures'], [])
        self.assertEqual(summary['errors'], ['test_synthetic_crash（子进程没有写出结果，退出码3）'])
        crashed = [item for item in summary['module_results'] if item['module'] == 'test_synthetic_crash']
        self.assertEqual([(item['tests_run'], item['exit_code'], item['passed']) for item in crashed],
                         [(None, 3, False)])


if __name__ == '__main__':
    unittest.main()
