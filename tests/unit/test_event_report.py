"""事件报告（EVENT-REPORT-01/A2—A4）：报告的五块内容与Transitions一块、按需写出、事件表追加的三列、命令行开关。

2026-12-18 | [school] liuyaoze。
输入:
    - 写出器的用例：测试里直接写的文件范围、规则说明与事件（合成）。
    - 运行的用例：随册的两卷合成教学数据Docs/Current/examples/data/can/conditional-energy（part-1.asc为0～89秒，
      part-2.asc为90～123秒，报文0x100每秒一帧）；以及临时目录里现写的合成ASC。
输出: 对报告全文、事件表表头与各行、运行清单与结果文件清单的断言。
预期依据: 报告全文逐行手写。两卷数据里状态在0～59秒为2，60秒为0，61秒起又为2，直到122秒：
    “状态为2且电流不低于10 A、持续超过60秒”只有[61,122)这一段（前一段正好60秒，不算超过）；61秒在第一卷，122秒在第二卷。
    状态由0直接变成2只发生在61秒，此前0保持了1秒。这两卷没有日期，文件内时间就是行首的秒数。
约束: 每个用例各用一个全新的工作目录；随册数据只读。
"""

import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tracemalloc
import unittest
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError
from chronaxis.results.event_report import EventReportFacts, write_event_report
from chronaxis.results.file_spans import FileSpan, SourceFiles

ROOT = Path(__file__).absolute().parents[2]
DATA = ROOT / 'Docs/Current/examples/data/can/conditional-energy'
SECOND = 1_000_000_000
# 2026-07-03 15:59:16，不带时区的当地时间纳秒（1783094356秒）。
ANCHOR = 1783094356 * SECOND


def event(rule: str, start: float, end: float | None, status: str) -> dict:
    """一条事件的字段。参数: rule规则名；start、end为秒，end为None表示点事件；status为状态码。返回: dict。异常: 无。"""
    return dict(rule_id=rule, start_ns=int(start * SECOND), end_ns=None if end is None else int(end * SECOND), status=status)


def report(facts: EventReportFacts, events: list, *, outcomes: dict | None = None, jumps: dict | None = None) -> list:
    """用写出器写一份报告。参数: facts；events为事件字段列表（编号从1起）；outcomes、jumps见write_event_report。
    返回: 报告各行。异常: 无。"""
    handle = io.StringIO()
    write_event_report(handle, software='0.5.0', facts=facts, outcomes=outcomes or {}, jumps=jumps or {},
                       events=lambda: iter(enumerate(events, 1)))
    return handle.getvalue().splitlines()


class EventReportWriterTests(unittest.TestCase):
    """写出器本身：输入是现成的事实与事件，输出是文本。"""

    def test_full_report_with_gap_overlap_and_transitions(self):
        """两卷无日期文件（中间有空档）：规则表、按文件计数、明细与Transitions逐行核对。"""
        # a.asc覆盖0～10秒，b.asc覆盖12～20秒；b的行时间从0起，所以文件内时间要减12秒。
        files = (FileSpan('a.asc', '/data/a.asc', 0, 10 * SECOND, 0, None),
                 FileSpan('b.asc', '/data/b.asc', 12 * SECOND, 20 * SECOND, 12 * SECOND, None))
        facts = EventReportFacts('demo', (SourceFiles('bus', True, files),),
                                 (('long', 'condition held; condition x > 1', ('bus',)),
                                  ('edge', 'rising edge (false to true); condition y', ('bus',)),
                                  ('jump', 'strict jump from one state straight to another; from x == 0; to x == 1', ('bus',)),
                                  ('none', 'rising edge (false to true); condition z', ('bus',))))
        events = [event('edge', 11, None, 'point'),          # 11秒落在两卷之间的空档：归到a.asc并标明。
                  event('jump', 13, 15, 'closed'),            # 跳转规则：开始13秒，前面保持1秒，跳转在14秒。
                  event('long', 3, 14, 'closed'),             # 跨文件：3秒在a.asc，14秒在b.asc（文件内2秒）。
                  event('long', 18, 20, 'truncated')]
        lines = report(facts, events, outcomes=dict(none=('condition_not_met', 0)), jumps=dict(jump=(SECOND, None)))
        self.assertEqual(lines, [
            'Chronaxis event report',
            'software  0.5.0',
            'dataset   demo',
            'times     seconds on the analysis time axis, not reset to zero',
            'in file   time counted inside that file: the time at the start of an ASC line, or the time shown when the file is opened alone',
            'duration  end minus start; it is not the duration calculation, which adds up only the time a condition was known to be true',
            '',
            'Input files (bus)',
            'no.  file   first frame (s)  last frame (s)  date in file',
            '1    a.asc  0                10              none',
            '2    b.asc  12               20              none',
            '',
            'Rules',
            'rule  result                                count  total (s)  shortest (s)  longest (s)',
            # long两段：11秒与2秒，合计13秒。edge是点事件，没有持续时间。jump一段2秒。none没有事件，写出原因。
            'long  events found                          2      13         2             11',
            'edge  events found                          1',
            'jump  events found                          1      2          2             2',
            'none  the condition never held in the data  0',
            '',
            'Rule definitions',
            'long  condition held; condition x > 1',
            'edge  rising edge (false to true); condition y',
            'jump  strict jump from one state straight to another; from x == 0; to x == 1',
            'none  rising edge (false to true); condition z',
            '',
            'Count by file (counted in the file where an occurrence starts, or where a transition jumps; in an overlap of two files, the earlier one)',
            'file   long  edge  jump  none',
            # long：3秒开始的在a.asc，18秒开始的在b.asc。edge：11秒在空档，算在前一卷。jump：跳转时刻14秒在b.asc。
            'a.asc  1     1     0     0',
            'b.asc  1     0     1     0',
            '',
            'Occurrences',
            'no.  rule  start (s)  end (s)  duration (s)  status                            starts in  at (s)                 ends in  at (s)',
            '1    edge  11                                instant                           a.asc      11 (after last frame)',
            '2    jump  13         15       2             ended                             b.asc      1                      b.asc    3',
            '3    long  3          14       11            ended                             a.asc      3                      b.asc    2',
            '4    long  18         20       2             still active when the data ended  b.asc      6                      b.asc    8',
            '',
            'Transitions (the jump of each transition rule; last update is the last frame before a signal was lost)',
            'no.  rule  jump (s)  in file  at (s)  last update (s)  in file  at (s)',
            '2    jump  14        b.asc    2',
        ])

    def test_overlap_dates_and_lost_signal(self):
        """两卷带日期且时间交叠：交叠里的时刻两卷都列出并带钟表时间；掉线的规则另写最后一次更新。"""
        # a覆盖0～10秒，b覆盖9～20秒（b的行时间从0起，日期比a晚9秒）。
        files = (FileSpan('a.asc', '/data/a.asc', 0, 10 * SECOND, 0, ANCHOR),
                 FileSpan('b.asc', '/data/b.asc', 9 * SECOND, 20 * SECOND, 9 * SECOND, ANCHOR + 9 * SECOND))
        facts = EventReportFacts('demo', (SourceFiles('bus', True, files),), (('lost', 'x to no data', ('bus',)),))
        # 掉线判定在9.5秒（两卷交叠处），最后一次更新在6.5秒（只在a里）。
        lines = report(facts, [event('lost', 9.5, None, 'point')], jumps=dict(lost=(0, 3 * SECOND)))
        self.assertEqual(lines[8:11], ['no.  file   first frame (s)  last frame (s)  date in file',
                                       '1    a.asc  0                10              2026-07-03 15:59:16.000',
                                       '2    b.asc  9                20              2026-07-03 15:59:25.000'])
        # 按文件计数：交叠里的时刻算在排在前面的a.asc。
        self.assertEqual(lines[lines.index('file   lost') + 1:lines.index('file   lost') + 3], ['a.asc  1', 'b.asc  0'])
        occurrences = lines.index('Occurrences')
        self.assertEqual(lines[occurrences + 1:occurrences + 3], [
            'no.  rule  start (s)  end (s)  duration (s)  status   starts in    at (s)   clock                    ends in  at (s)  clock',
            # a里的行时间是9.5秒，b里是0.5秒；两边是同一个钟表时刻，只写一次。
            '1    lost  9.5                               instant  a.asc+b.asc  9.5+0.5  2026-07-03 15:59:25.500'])
        self.assertEqual(lines[-2:], [
            'no.  rule  jump (s)  in file      at (s)   clock                    last update (s)  in file  at (s)  clock',
            '1    lost  9.5       a.asc+b.asc  9.5+0.5  2026-07-03 15:59:25.500  6.5              a.asc    6.5     2026-07-03 15:59:22.500'])

    def test_no_events_unlocated_source_and_wide_names(self):
        """没有任何事件、来源不能定位、名称含中文：报告照写，对齐按显示宽度算。"""
        facts = EventReportFacts('演示', (SourceFiles('table', False, (FileSpan('表.csv', '/data/表.csv', None, None, None, None),),
                                                       'not available for this source type'),),
                                 (('充电', 'condition held; condition x', ('table',)), ('edge', 'rising edge; condition y', ('table',))))
        lines = report(facts, [], outcomes=dict(充电=('condition_not_met', 0), edge=('insufficient_data', 0)))
        self.assertEqual(lines[2], 'dataset   演示')
        self.assertEqual(lines[7:10], ['Input files (table)', 'no.  file    location', '1    表.csv  not available for this source type'])
        # “充电”占四格：第二列与下一行edge的第二列对齐。
        rules = lines.index('Rules')
        self.assertEqual(lines[rules + 1:rules + 4], [
            'rule  result                                             count  total (s)  shortest (s)  longest (s)',
            '充电  the condition never held in the data               0',
            'edge  not enough data to tell whether an event happened  0'])
        self.assertEqual(lines[lines.index('Rule definitions') + 1], '充电  condition held; condition x')
        counted = next(index for index, text in enumerate(lines) if text.startswith('Count by file'))
        self.assertEqual(lines[counted + 1], 'not available for this source type')
        # 明细只有表头；没有跳转规则，不写Transitions。
        self.assertEqual(lines[-2:], ['Occurrences', 'no.  rule  start (s)  end (s)  duration (s)  status  starts in  at (s)  ends in  at (s)'])
        # 有事件而来源不能定位时，文件一栏写明原因。
        lines = report(facts, [event('edge', 1, None, 'point')])
        self.assertEqual(lines[-1], '1    edge  1                                 instant  not available for this source type')

    def test_memory_does_not_grow_with_the_number_of_events(self):
        """事件很多时不把它们留在内存里：三万个事件的报告，写出期间的峰值内存与一百个事件时相差不大。"""
        files = (FileSpan('a.asc', '/data/a.asc', 0, 10**6 * SECOND, 0, None),)
        facts = EventReportFacts('demo', (SourceFiles('bus', True, files),), (('jump', 'x', ('bus',)),))

        class Counter:
            """只数字符数，不保存报告文本。"""
            size = 0

            def write(self, text: str) -> int:
                """累计长度。参数: text。返回: 字符数。异常: 无。"""
                self.size += len(text)
                return len(text)

        def peak(count: int) -> tuple[int, int]:
            """写count个事件的报告，返回(写出期间新增内存的峰值字节数, 明细行数)。参数: count。异常: 无。"""
            calls = []

            def events():
                """每次调用新建一个生成器。"""
                calls.append(1)
                return ((number, event('jump', number, number + 0.5, 'closed')) for number in range(1, count + 1))
            tracemalloc.start()
            before = tracemalloc.get_traced_memory()[0]
            written = write_event_report(Counter(), software='0.5.0', facts=facts, outcomes={}, jumps=dict(jump=(0, None)), events=events)
            top = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            # 事件读三遍：统计、明细、Transitions。
            self.assertEqual(len(calls), 3)
            return top - before, written
        small, few = peak(100)
        large, many = peak(30000)
        self.assertEqual((few, many), (100, 30000))
        self.assertLess(large, small + 200_000)


def plan_content(*, report: bool | None, backend: str = 'numpy', tables: str | None = None) -> dict:
    """两卷教学数据上的配置：一条持续条件规则、一条跳转规则。

    参数: report为None时不写outputs.event_report，否则写这个值；backend为计算后端；tables为outputs.tables或None。
    返回: 配置字典。异常: 无。
    """
    outputs = {}
    if report is not None:
        outputs['event_report'] = report
    if tables is not None:
        outputs['tables'] = tables
    content = dict(
        config_version=4, dataset=dict(name='report_run'),
        sources=[dict(paths=[str(DATA / 'part-1.asc'), str(DATA / 'part-2.asc')], dbc_by_channel={'1': str(DATA / 'signals.dbc')})],
        signals=[dict(name='state', field=dict(frame_id='0x100', signal='State')),
                 dict(name='current', field=dict(frame_id='0x100', signal='Current'))],
        rules=[dict(name='charging', rule_type='condition_duration', condition='state == 0x2 and current >= 10',
                    minimum_duration='60s', duration_comparison='>'),
               dict(name='into_charging', rule_type='transition', from_condition='state == 0x0', to_condition='state == 0x2',
                    from_minimum_duration='1s')],
        execution=dict(backend=backend))
    if outputs:
        content['outputs'] = outputs
    return content


class EventReportRuns(unittest.TestCase):
    """实际运行：按需写出、与事件表一致、不请求时没有任何变化。"""

    def setUp(self):
        """建临时目录。参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        self._runs = 0

    def publish(self, content: dict) -> tuple[dict, dict]:
        """运行并发布。参数: content为配置。返回: ({逻辑文件名: 文本各行}, 运行清单)。异常: 运行错误原样传出。"""
        self._runs += 1
        result = AnalysisRunner().run(AnalysisPlan.from_dict(content, base_dir=self.root), work_dir=self.root / f'work-{self._runs}')
        with result:
            written = result.write(self.root / f'out-{self._runs}')
            files = {path.name.split('_2')[0]: path.read_text(encoding='utf-8-sig').splitlines() for path in written.output_files}
            return files, json.loads(written.manifest_path.read_text(encoding='utf-8'))

    def test_report_matches_the_event_table_on_the_two_volume_example(self):
        """两卷教学数据：跨文件的片段、所在文件、文件内时间与事件表追加的三列。"""
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                files, manifest = self.publish(plan_content(report=True, backend=backend))
                self.assertEqual(sorted(files), ['event_report', 'event_results'])
                table = files['event_results']
                self.assertEqual(table[0], 'Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s),Duration (s),Start file,Start time in file (s)')
                # 条件从61秒成立到122秒，121秒过1纳秒时超过60秒：开始在第一卷，持续61秒。
                self.assertEqual(table[1], '1,charging,61,121.000000001,122,ended,,,61,part-1.asc,61')
                # 状态在61秒由0直接变成2，此前0从60秒起保持了1秒：结果是[60,61)，跳转在61秒。
                self.assertEqual(table[2], '2,into_charging,60,60,61,ended,,61,1,part-1.asc,60')
                text = files['event_report']
                self.assertEqual(text[:3], ['Chronaxis event report', 'software  ' + manifest['run']['software_version'], 'dataset   report_run'])
                self.assertEqual(text[7:11], ['Input files (source_1)',
                                              'no.  file        first frame (s)  last frame (s)  date in file',
                                              '1    part-1.asc  0                89              none',
                                              '2    part-2.asc  90               123             none'])
                rules = text.index('Rules')
                self.assertEqual(text[rules + 1:rules + 4], [
                    'rule           result        count  total (s)  shortest (s)  longest (s)',
                    'charging       events found  1      61         61            61',
                    'into_charging  events found  1      1          1             1'])
                counted = next(index for index, line in enumerate(text) if line.startswith('Count by file'))
                self.assertEqual(text[counted + 1:counted + 4], ['file        charging  into_charging',
                                                                 'part-1.asc  1         1',
                                                                 'part-2.asc  0         0'])
                occurrences = text.index('Occurrences')
                self.assertEqual(text[occurrences + 1:occurrences + 4], [
                    'no.  rule           start (s)  end (s)  duration (s)  status  starts in   at (s)  ends in     at (s)',
                    # 122秒在第二卷；这两卷的行时间是接着写的，第二卷里就是122秒那一行。
                    '1    charging       61         122      61            ended   part-1.asc  61      part-2.asc  122',
                    '2    into_charging  60         61       1             ended   part-1.asc  60      part-1.asc  61'])
                self.assertEqual(text[-2:], ['no.  rule           jump (s)  in file     at (s)  last update (s)  in file  at (s)',
                                             '2    into_charging  61        part-1.asc  61'])
                # 报告登记在清单的输出文件里。
                self.assertTrue(any(item['name'].startswith('event_report_') and item['name'].endswith('.txt') for item in manifest['outputs']))

    def test_instant_transition_rules_are_listed_in_transitions(self):
        """结果是一个时刻的跳转规则（不设保持时长）同样列在Transitions里：跳转时刻就是开始时刻。"""
        content = plan_content(report=True)
        # 状态由0直接变成2只发生在61秒。
        content['rules'] = [dict(name='jump', rule_type='transition', from_condition='state == 0x0', to_condition='state == 0x2')]
        files, _ = self.publish(content)
        self.assertEqual(files['event_results'], ['Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Duration (s),Start file,Start time in file (s)',
                                                  '1,jump,61,61,,instant,,,part-1.asc,61'])
        self.assertEqual(files['event_report'][-3:], [
            'Transitions (the jump of each transition rule; last update is the last frame before a signal was lost)',
            'no.  rule  jump (s)  in file     at (s)  last update (s)  in file  at (s)',
            '1    jump  61        part-1.asc  61'])

    def test_nothing_changes_when_the_report_is_not_requested(self):
        """不请求时：不读任何文件的首尾，没有报告文件，事件表没有那三列；写false与不写相同。"""
        with patch('chronaxis.results.file_spans.plan_source_files', side_effect=AssertionError('不请求时不得读取文件范围')):
            plain, plain_manifest = self.publish(plan_content(report=None))
            off, _ = self.publish(plan_content(report=False))
        self.assertEqual(sorted(plain), ['event_results'])
        self.assertEqual(plain['event_results'], off['event_results'])
        self.assertEqual(plain['event_results'][0], 'Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s)')
        self.assertFalse(any('event_report' in item['name'] for item in plain_manifest['outputs']))
        # 请求时除追加的三列外，事件表原有各列逐字相同。
        on, _ = self.publish(plan_content(report=True))
        self.assertEqual([','.join(line.split(',')[:8]) for line in on['event_results']], plain['event_results'])

    def test_report_needs_the_readable_tables(self):
        """事件报告的编号取自可读事件表：与csv、jsonl表一起请求时在计划检查阶段拒绝。"""
        for tables in ('csv', 'jsonl'):
            with self.subTest(tables=tables), self.assertRaises(PlanValidationError) as caught:
                AnalysisPlan.from_dict(plan_content(report=True, tables=tables), base_dir=self.root)
            self.assertIn('$.outputs.event_report [invalid_config]', str(caught.exception))
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(plan_content(report='yes'), base_dir=self.root)
        self.assertIn('$.outputs.event_report', str(caught.exception))

    def test_explain_and_resolved_defaults_mention_the_report(self):
        """explain在打开时写一行说明；展开默认值时写出event_report的实际取值。"""
        from chronaxis.configuration.explanation import explanation_text
        from chronaxis.configuration.resolution import resolved_configuration
        on = AnalysisPlan.from_dict(plan_content(report=True), base_dir=self.root)
        off = AnalysisPlan.from_dict(plan_content(report=None), base_dir=self.root)
        self.assertIn('  event report: on; ', explanation_text(on, AnalysisRunner().explain(on)))
        self.assertNotIn('event report', explanation_text(off, AnalysisRunner().explain(off)))
        path = self.root / 'plan.json'
        path.write_text(json.dumps(plan_content(report=None)), encoding='utf-8')
        self.assertIs(resolved_configuration(path, defaults=True)['outputs']['event_report'], False)

    def test_command_line_switch_writes_the_report_for_this_run_only(self):
        """命令行--event-report：配置里没写也写出报告；不带开关时没有。"""
        path = self.root / 'plan.json'
        path.write_text(json.dumps(plan_content(report=None)), encoding='utf-8')

        def run(*extra: str) -> list:
            """用命令行运行一次，返回结果目录里的文件名（去掉时间后缀）。参数: 额外的命令行参数。异常: 断言。"""
            self._runs += 1
            output = self.root / f'cli-{self._runs}'
            done = subprocess.run([sys.executable, '-B', '-m', 'chronaxis', 'run', str(path), '--output', str(output), *extra],
                                  capture_output=True, text=True, encoding='utf-8', timeout=120,
                                  env=dict(__import__('os').environ, PYTHONIOENCODING='utf-8'))
            self.assertEqual(done.returncode, 0, done.stderr)
            if extra:
                self.assertIn('event_report_', done.stdout)
            return sorted(item.name.split('_2')[0] for item in output.iterdir())
        # HTML-REPORT-01/C1：默认另写一份HTML报告（run_report），与文本事件报告的开关无关。
        self.assertEqual(run('--event-report'), ['event_report', 'event_results', 'run_manifest', 'run_report'])
        self.assertEqual(run(), ['event_results', 'run_manifest', 'run_report'])
        # 开关不改配置文件。
        self.assertNotIn('event_report', json.loads(path.read_text(encoding='utf-8')).get('outputs', {}))


if __name__ == '__main__':
    unittest.main()
