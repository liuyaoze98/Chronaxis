"""规则条件里的时间换算成分析时间的切点（TIME-COND-01/A2）：time、elapsed、time_of_day的切点与切点处的变化方向。

2026-12-19 | [school] liuyaoze。
输入: 随册的三个合成ASC分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc（日期行依次是2026-07-03 15:59:06、
    15:59:16、15:59:26，每个分卷的报文秒数从0起）；由vol1.asc在临时目录改出的late.asc（删去第一帧）与nodate.asc（删去日期行）；
    examples/m3_text_input里数字时间戳的合成原始报文CSV；都不是车辆数据。
输出: 对切点的分析时间（整数纳秒）、切点处由假变真还是由真变假、某一时刻的值与报错文字的断言。
预期依据（手算）: relative时分析时间0是vol1.asc的日期行15:59:06，vol2、vol3按日期行接在10秒、20秒：
    "2026-07-03 15:59:13"为7秒，"vol2.asc@3"为10+3=13秒，"vol3.asc@1"为20+1=21秒，elapsed的5为5秒，time_of_day的"15:59:21"为15秒；
    absolute、+08:00时分析时间是UTC：2026-07-03 15:59:13在+08:00是07:59:13 UTC，即1783065553秒。
约束: 每个文件只读第一条报文；临时文件写在临时目录，用完删除。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, PlanValidationError
from chronaxis.core.time_conditions import TimeComparison
from chronaxis.execution.time_cuts import (DailyCuts, SourceClock, ThresholdCuts, TimeCut, elapsed_zero, read_source_clock,
                                           rule_time_cuts)
from chronaxis.sources.file_merge_auto import resolve_plan_file_merge

ROOT = Path(__file__).resolve().parents[2]  # 仓库根目录。
VOLUMES = ROOT / 'Docs' / 'Current' / 'examples' / 'data' / 'can' / 'convert'  # 三个合成ASC分卷。
SECOND = 10**9  # 一秒的纳秒数。
DAY = 86400 * SECOND  # 一天的纳秒数。
ABSOLUTE = dict(time_type='absolute', timezone='+08:00')  # absolute、+08:00的来源时间声明。


def prepared(condition: str, paths: tuple, *, time: dict | None = None, sources: list | None = None) -> AnalysisPlan:
    """编译一份ASC配置，并像运行开始时那样定下文件接法与逐文件偏移。

    参数: condition (str): 规则条件；paths (tuple): 输入文件路径；time (dict | None): 来源的时间声明，省略为relative；
        sources (list | None): 整个来源列表（给出时代替由paths拼的单个来源）。
    返回: resolve_plan_file_merge之后的AnalysisPlan。异常: PlanValidationError原样传出。
    """
    source = dict(paths=[str(path) for path in paths], **({'time': time} if time else {}))
    config = dict(config_version=4, dataset=dict(name='cuts'), sources=sources or [source],
                  signals=[dict(name='x', unit='1', valid_for='3s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))],
                  rules=[dict(name='r', rule_type='condition_duration', condition=condition)])
    return resolve_plan_file_merge(AnalysisPlan.from_dict(config))


def cuts_of(condition: str, paths: tuple = tuple(VOLUMES / f'vol{index}.asc' for index in (1, 2, 3)), **options) -> 'RuleTimeCuts':
    """换算一条规则的全部时间比较。

    参数: condition (str): 规则条件；paths (tuple): 输入文件，默认三个分卷；options: 交给prepared的其他参数。
    返回: RuleTimeCuts。异常: PlanValidationError原样传出。
    """
    plan = prepared(condition, paths, **options)
    rule = plan.rules[0]
    source = next(item for item in plan.sources if item.name == rule.time_source)
    return rule_time_cuts(rule.time_comparisons, read_source_clock(source), '$.rules[0].condition')


def first_cut(cuts: 'RuleTimeCuts', index: int = 0) -> tuple:
    """第index个比较从分析时间0起（含0）的第一个切点；time_of_day每天都有切点，所以从0之前1纳秒查起，不取前一天的。

    参数: cuts (RuleTimeCuts): 规则的切点；index (int): 比较的次序。返回: (切点纳秒, 从它起的值)。异常: 无。
    """
    return list(cuts.by_comparison.values())[index].next_cut(-1)


class TimeCutValueTests(unittest.TestCase):
    """手算值：三种时间、relative与absolute。"""

    def test_relative_hand_values(self):
        """relative：日期时间7秒、vol2.asc@3为13秒、vol3.asc@1为21秒、elapsed 5为5秒、time_of_day 15:59:21为15秒；>=都是由假变真。

        参数: 无。返回: None。异常: 断言。
        """
        cuts = cuts_of('time >= "2026-07-03 15:59:13" and time >= "vol2.asc@3" and time >= "vol3.asc@1" '
                       'and elapsed >= 5 and time_of_day >= "15:59:21"')
        self.assertEqual([first_cut(cuts, index) for index in range(5)],
                         [(7 * SECOND, True), (13 * SECOND, True), (21 * SECOND, True), (5 * SECOND, True), (15 * SECOND, True)])

    def test_absolute_hand_values(self):
        """absolute、+08:00：2026-07-03 15:59:13为1783065553秒；文件名@秒数与elapsed在同一坐标上平移。

        参数: 无。返回: None。异常: 断言。
        """
        cuts = cuts_of('time >= "2026-07-03 15:59:13" and time < "vol2.asc@3" and elapsed >= 5', time=ABSOLUTE)
        start = 1783065553 * SECOND - 7 * SECOND  # vol1.asc日期行15:59:06的UTC时刻。
        self.assertEqual([first_cut(cuts, index) for index in range(3)],
                         [(1783065553 * SECOND, True), (start + 13 * SECOND, False), (start + 5 * SECOND, True)])

    def test_operators_place_the_cut_on_the_nanosecond_grid(self):
        """>=、<的切点就是常量，>、<=在常量之后1纳秒；<、<=是由真变假，之前为真。参数: 无。返回: None。异常: 断言。"""
        cuts = cuts_of('elapsed >= 5 or elapsed > 5 or elapsed < 5 or elapsed <= 5')
        self.assertEqual([first_cut(cuts, index) for index in range(4)],
                         [(5 * SECOND, True), (5 * SECOND + 1, True), (5 * SECOND, False), (5 * SECOND + 1, False)])
        less = list(cuts.by_comparison.values())[2]
        self.assertEqual((less.value_at(5 * SECOND - 1), less.value_at(5 * SECOND)), (True, False))
        self.assertIsNone(less.next_cut(5 * SECOND))
        self.assertEqual((less.cuts(0, 5 * SECOND), less.cuts(5 * SECOND, 6 * SECOND)), ((), ((5 * SECOND, False),)))

    def test_elapsed_starts_at_the_date_line_not_the_first_frame(self):
        """late.asc（vol1.asc删去0秒那帧，第一帧是1秒的0x1E5）：elapsed的零点仍是日期行15:59:06，elapsed 5是15:59:11。

        依据: 决定9与方案页V4b。参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            lines = (VOLUMES / 'vol1.asc').read_text(encoding='utf-8').splitlines(keepends=True)
            late = Path(folder) / 'late.asc'
            late.write_text(''.join(line for line in lines if not line.strip().startswith('0.000000 1  100')), encoding='utf-8')
            cuts = cuts_of('elapsed >= 5 or time >= "2026-07-03 15:59:11"', (late,))
            clock = read_source_clock(prepared('elapsed >= 5', (late,)).sources[0])
        self.assertEqual(first_cut(cuts, 0), first_cut(cuts, 1))
        # 第一条报文是日期行之后1秒；零点若取第一条报文，切点会晚1秒。
        record = clock.clocks[0]
        self.assertEqual(record.first_ns - record.stamp_origin_ns, SECOND)
        self.assertEqual(elapsed_zero(clock, '$') + 5 * SECOND, first_cut(cuts, 0)[0])

    def test_time_of_day_repeats_every_day_and_is_generated_on_demand(self):
        """time_of_day：每天在记录时刻切换；次日零点在28854秒（15:59:06之后8小时0分54秒）；按需逐天生成。

        参数: 无。返回: None。异常: 断言。
        """
        cuts = cuts_of('"15:59:13" <= time_of_day < "15:59:21"')
        on, off = cuts.by_comparison.values()
        midnight = 28854 * SECOND
        # 第二天的15:59:13在7秒之后整一天；第三天零点在28854 + 86400 = 115254秒，仍在[0, 2天)即[0, 172800秒)里。
        self.assertEqual(on.cuts(0, 2 * DAY), ((7 * SECOND, True), (midnight, False), (DAY + 7 * SECOND, True), (midnight + DAY, False)))
        self.assertEqual(off.cuts(0, 2 * DAY), ((15 * SECOND, False), (midnight, True), (DAY + 15 * SECOND, False), (midnight + DAY, True)))
        self.assertEqual([on.value_at(6 * SECOND), on.value_at(7 * SECOND), on.value_at(midnight - 1), on.value_at(midnight)],
                         [False, True, True, False])
        # 下一个切点只看相邻几天：会话之后很多天的查询与会话内同样快速而准确。
        later = 1000 * DAY
        self.assertEqual(on.next_cut(later), (later + 7 * SECOND, True))
        self.assertEqual(cuts.next_cut(7 * SECOND), 15 * SECOND)
        merged = cuts.cuts(0, midnight + 1)
        self.assertEqual([(cut.time_ns, cut.comparison.operator, cut.value) for cut in merged],
                         [(7 * SECOND, 'ge', True), (15 * SECOND, 'lt', False), (midnight, 'ge', False), (midnight, 'lt', True)])
        self.assertIsInstance(merged[0], TimeCut)

    def test_time_of_day_that_always_or_never_holds_has_no_cuts(self):
        """>= "00:00"每天全天为真、< "00:00"永远为假：没有切点，值不变。参数: 无。返回: None。异常: 断言。"""
        always, never = cuts_of('time_of_day >= "00:00" or time_of_day < "00:00"').by_comparison.values()
        self.assertIsInstance(always, DailyCuts)
        self.assertEqual((always.value_at(0), always.next_cut(0), always.cuts(0, 3 * DAY)), (True, None, ()))
        self.assertEqual((never.value_at(0), never.next_cut(0), never.cuts(0, 3 * DAY)), (False, None, ()))

    def test_same_comparison_shares_one_cut_object(self):
        """一条规则里写了两次的相同比较共用一个切点对象；不同比较按第一次出现的次序。参数: 无。返回: None。异常: 断言。"""
        cuts = cuts_of('(elapsed >= 5 and x > 1) or (elapsed >= 5 and elapsed < 9)')
        self.assertEqual([item.comparison.text for item in cuts.by_comparison.values()], ['5', '9'])
        comparison = TimeComparison('elapsed', 'ge', '5', 'seconds', 5 * SECOND)
        self.assertEqual((cuts.value_at(comparison, 4 * SECOND), cuts.value_at(comparison, 5 * SECOND)), (False, True))
        self.assertIsInstance(cuts.by_comparison[comparison], ThresholdCuts)


class TimeCutSourceTests(unittest.TestCase):
    """来源没有日期、两个来源、原始报文CSV、信号表与内存来源。"""

    def test_asc_without_a_date_line_refuses_dates_and_times_of_day(self):
        """ASC没有日期行：带日期的time与time_of_day报错并提示改写“文件名@秒数”或elapsed；elapsed从文件的0秒算。

        依据: 决定11。参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            lines = (VOLUMES / 'vol1.asc').read_text(encoding='utf-8').splitlines(keepends=True)
            undated = Path(folder) / 'nodate.asc'
            undated.write_text(''.join(line for line in lines if not line.startswith(('date ', 'Begin TriggerBlock'))), encoding='utf-8')
            for condition in ('time >= "2026-07-03 15:59:13"', 'time_of_day >= "15:00"'):
                with self.subTest(condition=condition), self.assertRaises(PlanValidationError) as caught:
                    cuts_of(condition, (undated,))
                self.assertIn('nodate.asc has no date (no ASC date line)', str(caught.exception))
                self.assertIn('write "FILE@SECONDS" with time, or compare elapsed', str(caught.exception))
            self.assertEqual(first_cut(cuts_of('elapsed >= 5 or time >= "nodate.asc@3"', (undated,)), 0), (5 * SECOND, True))
            self.assertEqual(first_cut(cuts_of('elapsed >= 5 or time >= "nodate.asc@3"', (undated,)), 1), (3 * SECOND, True))

    def test_elapsed_starts_at_the_blf_header(self):
        """BLF文件头记的开始时刻（15:59:06）早于第一帧（15:59:07）：elapsed的零点是文件头，elapsed 1与15:59:07同一刻。

        依据: 决定9（第一个文件记下的开始时刻，BLF为文件头）。参数: 无。返回: None。异常: 断言。
        做法: 用python-can在临时目录写一个三帧的BLF，写之前把文件头开始时刻设成第一帧之前1秒。
        """
        import can
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'late.blf'
            writer = can.BLFWriter(str(path))
            writer.start_timestamp = 1783094346.0
            for index in range(3):
                writer.on_message_received(can.Message(timestamp=1783094347.0 + index, arbitration_id=0x100, channel=0,
                                                       data=bytes([16 + index] + [0] * 7), is_extended_id=False))
            writer.stop()
            cuts = cuts_of('elapsed >= 1 or time >= "2026-07-03 15:59:07" or time >= "late.blf@1"', (path,))
        self.assertEqual(first_cut(cuts, 0), first_cut(cuts, 1))
        self.assertEqual(first_cut(cuts, 0), first_cut(cuts, 2))

    def test_time_source_picks_the_file_clocks(self):
        """V14的两个来源：time_source为bus_b时，vol2.asc@3在vol2.asc的日期行15:59:16之后3秒（UTC 07:59:19）。参数: 无。返回: None。异常: 断言。"""
        sources = [dict(name='bus_a', paths=[str(VOLUMES / 'vol1.asc')], time=ABSOLUTE),
                   dict(name='bus_b', paths=[str(VOLUMES / 'vol2.asc')], time=ABSOLUTE)]
        plan = AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='two'), sources=sources,
            signals=[dict(name='x', source='bus_a', unit='1', valid_for='3s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))],
            rules=[dict(name='r', rule_type='condition_duration', condition='time >= "vol2.asc@3"', time_source='bus_b')]))
        plan = resolve_plan_file_merge(plan)
        rule = plan.rules[0]
        cuts = rule_time_cuts(rule.time_comparisons, read_source_clock(plan.sources[1]), '$.rules[0].condition')
        self.assertEqual(first_cut(cuts), (1783065559 * SECOND, True))

    def test_raw_frame_csv_with_numeric_timestamps(self):
        """原始报文CSV（数字时间戳，第一行0秒）：time "1.5"是1.5秒，elapsed的零点是第一条记录。参数: 无。返回: None。异常: 断言。"""
        import json
        config = json.loads((ROOT / 'examples' / 'm3_text_input' / 'csv-plan.json').read_text(encoding='utf-8'))
        source = config['sources'][0]
        source['path'] = str(ROOT / 'examples' / 'm3_text_input' / 'sample.csv')
        source['dbc_by_channel'] = {'1': str(ROOT / 'examples' / 'm3_text_input' / 'sample.dbc')}
        plan = AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='csv'), sources=[source], signals=config['signals'],
            rules=[dict(name='r', rule_type='condition_duration', condition='time >= "1.5" and elapsed >= 2')]))
        clock = read_source_clock(plan.sources[0])
        cuts = rule_time_cuts(plan.rules[0].time_comparisons, clock, '$.rules[0].condition')
        self.assertEqual([first_cut(cuts, 0), first_cut(cuts, 1)], [(SECOND * 3 // 2, True), (2 * SECOND, True)])
        self.assertEqual(elapsed_zero(clock, '$'), 0)

    def test_records_sources_only_have_elapsed(self):
        """相对时间的信号表与内存来源：调用方给出第一条记录的分析时间，elapsed从它算；time、time_of_day报错（没有日期）。

        绝对时间的这两种来源能换算time、time_of_day，见test_time_condition_sources（B4）。参数: 无。返回: None。异常: 断言。
        """
        clock = SourceClock('mem', first_record_ns=2 * SECOND)
        elapsed = TimeComparison('elapsed', 'ge', '5', 'seconds', 5 * SECOND)
        self.assertEqual(rule_time_cuts((elapsed,), clock, '$').next_cut(0), 7 * SECOND)
        for comparison in (TimeComparison('time', 'ge', '2026-07-03 15:59:13', 'datetime'),
                           TimeComparison('time_of_day', 'ge', '08:00', 'clock', 8 * 3600 * SECOND)):
            with self.subTest(kind=comparison.kind), self.assertRaises(PlanValidationError) as caught:
                rule_time_cuts((comparison,), clock, '$.rules[0].condition')
            self.assertIn("the times of source mem are relative: they count from the source's own start and have no date; "
                          'compare elapsed instead', str(caught.exception))

    def test_source_clock_needs_exactly_one_kind_of_time(self):
        """SourceClock要么有文件换算、要么有第一条记录时刻；读信号表或内存来源的文件时报错。参数: 无。返回: None。异常: 断言。"""
        for arguments in (dict(), dict(clocks=('x',), first_record_ns=0), dict(first_record_ns=1.5)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                SourceClock('s', **arguments)
        rows = [dict(time='0s', values=dict(mode=1))]
        plan = AnalysisPlan.from_dict(dict(config_version=4, dataset=dict(name='m'),
            sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
            signals=[dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s')]))
        with self.assertRaises(ValueError):
            read_source_clock(plan.sources[0])


if __name__ == '__main__':
    unittest.main()
