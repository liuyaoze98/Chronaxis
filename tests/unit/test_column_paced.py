"""PERF-COL-01/D9、D10：事件时长、窗口、报警时长按固定间隔或DBC周期推进的计划按列驱动，结果与原逐组循环完全相同。

这三种功能的共同点是“不看时间戳的差，而是数驱动报文”：
- 事件时长与窗口要查“驱动时刻索引”（驱动信号每次到达的实际时刻）。原循环每处理一个时间组先把本组的
  驱动时刻写进索引，再让事件时长结算“右端已经有驱动报文”的等待事件；事件在某一组交付时，索引里恰好有
  到这一组为止的时刻。按列驱动整批写索引，事件时长改为逐点重放，查询前按重放到的组补写（_PacedIndexes）。
- 窗口在读取结束后才查索引，整批写入即可，不改变规则的推进方式。
- 报警时长按间隔累计时，规则要登记每一条驱动报文的到达；重放在每组的组前推进之后做这一步。

做法与test_column_rules相同：同一份配置在同一份代码上各跑一次（按列驱动与原逐组循环），比较完整的事件行、
片段行、计算行、选中行、汇总行（都含写出序号）、运行概况、条件点、事件历史、读取结束时的状态，
以及本任务新增的两项：读取结束时驱动时刻索引的全部内容、事件时长每次结算时索引里已有的条数与末时刻。
逐点重放的计划另跑第三次（略过条件点不变的时间组）。输入是两报文合成DBC与小型ASC文件；不做性能计时。
"""
import unittest

import numpy as np

from chronaxis.execution import column_session as module
from chronaxis.execution.record_time_indexes import RecordTimeIndexes
from chronaxis.results.budget import ResourceBudget

import test_column_consumers as consumers
import test_column_replay as replay
import test_column_series as tables
from test_column_consumers import SAMPLED, TIMED
from test_column_rules import SESSION_CALCULATIONS, duration_rule
from test_column_session import aux, ordered, power

# 电流报文每0.125秒一帧（DBC周期同为125毫秒）；两种间隔方式都以电流为驱动。
FIXED = dict(mode='fixed', driver='current', value='0.125s')
CYCLE = dict(mode='dbc', driver='current')
SPAN = dict(name='span', operation='duration', condition='True')


def paced(item, interval):
    """给一个计算项或窗口声明加上间隔方式。参数: item为声明dict；interval为间隔声明。返回: 新dict。异常: 无。"""
    return dict(item, interval=dict(interval))


class ColumnPacedTests(unittest.TestCase):
    """按间隔计时的事件时长、窗口、报警时长：按列驱动与逐组循环的全部结果行及其先后相同。"""

    def setUp(self):
        """参数无；复用多规则对照测试的配置生成，以及规则对照测试的运行与比较方法。"""
        self.h = consumers.ColumnConsumerTests('test_event_durations_without_condition')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.rules = self.h.rules

    def compare(self, raw, *, replays):
        """两条路径完全相同，按列驱动确实被使用，并且走的是预期的推进方式。

        参数: raw为公开配置；replays为True要求逐点重放，False要求整批推进。
        返回: 按列驱动一侧的结果dict。异常: 断言失败。
        """
        found = self.rules.compare(raw)
        self.assertIsNone(self.rules.reason)
        self.assertEqual(found['replays'] > 0, replays)
        return found

    def test_event_durations_paced_while_rule_runs_on_actual_time(self):
        """规则按实际时间推进、只有事件时长按间隔计：各种规则形态、两种间隔方式、有效期缺口、小批量。

        规则本身可以略过条件点不变的时间组（D8），事件时长的结算仍要落在原来的那一组。
        """
        cases = ((duration_rule('current > 5'), 'reference', None, '1s'),
                 (duration_rule('current > 5 and temp < 30', '0.2s', origin='confirmed'), 'numpy', 5, '0.3s'),
                 (dict(rule_type='rising_edge', condition='temp < 30'), 'reference', 3, '1s'),
                 (dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s', exit_delay='0.2s'),
                  'numpy', 4, '1s'),
                 (duration_rule('temp < 30'), 'numpy', None, '0.3s'))
        for rule, backend, batch, ttl in cases:
            for interval in (FIXED, CYCLE):
                with self.subTest(rule=rule, backend=backend, batch=batch, interval=interval['mode']):
                    found = self.compare(self.h.plan(
                        self.h.files(), dict(active=rule),
                        events=dict(active=(paced(SPAN, interval),) + TIMED[:2] + SAMPLED[:2]),
                        session=SESSION_CALCULATIONS, backend=backend, batch_rows=batch, ttl=ttl), replays=True)
                    spans = [row for row in found['calculations'] if row.calculation_id == 'active_span']
                    self.assertEqual(len(spans), len(found['events']))
                    self.assertTrue(any(call[0] == 'RecordEventDurations._calculate' and call[5] is not None
                                        for call in found['calls']))

    def test_everything_paced_by_the_default_interval(self):
        """间隔方式写在计划默认值上：规则、事件范围计算、事件时长和会话级计算都按固定间隔或DBC周期推进。"""
        cases = ((duration_rule('current > 5'), 'reference', None, '1s'),
                 (duration_rule('current > 5 and temp < 30', '0.25s'), 'numpy', 5, '0.3s'),
                 (dict(rule_type='falling_edge', condition='current > 5'), 'reference', 3, '1s'))
        for rule, backend, batch, ttl in cases:
            for mode in ('fixed', 'dbc'):
                with self.subTest(rule=rule, backend=backend, batch=batch, mode=mode):
                    found = self.compare(self.h.plan(
                        self.h.files(), dict(active=rule), events=dict(active=(SPAN,) + TIMED[:2] + SAMPLED[:1]),
                        session=SESSION_CALCULATIONS[:2], backend=backend, batch_rows=batch, ttl=ttl, mode=mode),
                        replays=True)
                    self.assertTrue(found['events'])

    def test_durations_wait_for_a_sparse_driver_among_other_rows(self):
        """驱动报文比事件稀疏：事件结束时右端还没有驱动报文，时长行要等下一条驱动报文到达的那一组才写出，
        其间别的规则的事件行、指标行照常写出，全部行的先后与逐组循环相同。

        温度每0.2秒翻转一次（每0.4秒一个事件）；电流报文每1.2秒才一帧，是“温暖”时长的驱动；
        液位报文每0.3秒一帧，是“翻转”时长的驱动。读取批量取小值时，等待跨越多批。
        """
        files = [self.rules.source(ordered(aux(0.0, 90, step=0.1, temp=60, wave=2),
                                           power(0.05, 8, step=1.2, current=3, wave=2),
                                           aux(0.02, 30, step=0.3, level=200)))]
        named = dict(warm=duration_rule('temp > 0'),
                     flip=dict(rule_type='rising_edge', condition='temp > 0'),
                     high=duration_rule('current > 5'))
        by_current = dict(mode='fixed', driver='current', value='1.2s')
        by_level = dict(mode='fixed', driver='level', value='0.3s')
        for backend, batch in (('reference', None), ('numpy', 6), ('reference', 3), ('numpy', 4)):
            with self.subTest(backend=backend, batch=batch):
                found = self.compare(self.h.plan(
                    files, named,
                    events=dict(warm=(paced(SPAN, by_current),) + TIMED[:2], flip=(paced(SPAN, by_level),),
                                high=(SPAN,) + SAMPLED[:2]),
                    session=SESSION_CALCULATIONS[:1], backend=backend, batch_rows=batch, ttl='5s'), replays=True)
                # 确实出现了“时长行晚于后面的事件行”：某个温暖事件的时长行，写在下一个温暖事件的事件行之后。
                warm = [row for row in found['events'] if row.rule_id == 'warm']
                written = {row.parent_id: row.sequence for row in found['calculations']
                           if row.calculation_id == 'warm_span'}
                self.assertEqual(len(written), len(warm))
                self.assertTrue(any(written[first.event_id] > second.sequence
                                    for first, second in zip(warm, warm[1:])))

    def test_durations_settle_at_the_first_group_of_the_next_batch(self):
        """等待中的事件恰好在下一批的第一组等到驱动报文：时长行写在那一组的其他行之前。

        电流报文每0.5秒一帧，温度每0.1秒一帧、每0.2秒翻转；读取批量取遍2到7，使“驱动报文所在的组”
        轮流落在批首、批中和批尾。
        """
        files = [self.rules.source(ordered(aux(0.0, 60, step=0.1, temp=60, wave=2),
                                           power(0.25, 12, step=0.5, current=12)))]
        interval = dict(mode='fixed', driver='current', value='0.5s')
        for batch in (2, 3, 4, 5, 6, 7):
            for backend in ('reference', 'numpy'):
                with self.subTest(batch=batch, backend=backend):
                    found = self.compare(self.h.plan(
                        files, dict(warm=duration_rule('temp > 0'),
                                    cold=dict(rule_type='rising_edge', condition='temp < 0')),
                        events=dict(warm=(paced(SPAN, interval),), cold=(paced(SPAN, interval),) + SAMPLED[:1]),
                        backend=backend, batch_rows=batch, ttl='5s'), replays=True)
                    self.assertTrue(found['events'])

    def test_windows_paced_without_paced_durations_keep_batch_advance(self):
        """只有窗口按间隔推进（事件时长按实际时间或没有）：规则仍整批推进，索引整批写入，片段与覆盖率相同。"""
        covered = dict(name='covered', operation='integral', expr='voltage * current', minimum_coverage=0.5)
        cases = ((dict(name='around', rule='active', anchor='activity', pre='0.25s', post='0.375s',
                       merge='overlap_and_adjacent'), 'reference', None),
                 (dict(name='around', rule='active', anchor='activity', merge='exit_delay', exit_delay='1.5s'),
                  'numpy', 5),
                 (dict(name='around', rule='active', anchor='activity', pre='0.125s', post='0.125s', merge='none'),
                  'numpy', 3))
        for window, backend, batch in cases:
            for interval in (FIXED, CYCLE):
                with self.subTest(window=window, backend=backend, batch=batch, interval=interval['mode']):
                    found = self.compare(self.h.plan(
                        self.h.files(), dict(active=duration_rule('current > 5')),
                        events=dict(active=(SPAN,) + TIMED[:1]), windows=(paced(window, interval),),
                        segments=dict(around=TIMED[:2] + SAMPLED[:1] + (covered,)),
                        session=(dict(name='pieces', operation='segment_count', window='around'),),
                        backend=backend, batch_rows=batch), replays=False)
                    self.assertTrue(found['segments'])
                    self.assertTrue(found['indexes']['current'])

    def test_windows_and_durations_paced_together(self):
        """窗口与事件时长都按间隔推进，多条规则、汇总：全部行及其先后相同。"""
        files = [self.rules.source(ordered(aux(0.0, 90, step=0.1, temp=60, wave=2),
                                           power(0.05, 8, step=1.2, current=3, wave=2),
                                           aux(0.02, 30, step=0.3, level=200)))]
        named = dict(warm=duration_rule('temp > 0'), high=duration_rule('current > 5'))
        choice = dict(mode='fixed', driver='current', value='1.2s')
        window = paced(dict(name='around', rule='warm', anchor='activity', pre='1.2s', post='2.4s', merge='overlap'),
                       choice)
        aggregations = (dict(name='span_total', source=dict(calculation='warm_span'), field='value',
                             operation='sum', group_by=['session_id']),)
        for backend, batch in (('reference', None), ('numpy', 6), ('reference', 4)):
            with self.subTest(backend=backend, batch=batch):
                found = self.compare(self.h.plan(
                    files, named, events=dict(warm=(paced(SPAN, choice),) + TIMED[:1], high=(paced(SPAN, choice),)),
                    windows=(window,), segments=dict(around=TIMED[:2]), aggregations=aggregations,
                    backend=backend, batch_rows=batch, ttl='5s'), replays=True)
                self.assertTrue(found['segments'])
                self.assertEqual(len(found['aggregations']), 1)

    def test_invalid_driver_values_files_processes_and_domain(self):
        """驱动信号有无效值（无效的更新仍算一条驱动报文）、多文件按时间归并与按文件顺序接续、BLF、
        两个读取进程、声明了分析范围：事件时长与窗口都按间隔推进，两条路径完全相同。"""
        frames = self.rules.base.rich_frames()
        extras = dict(current=dict(valid_range=[0, 11]), temp=dict(invalid_values=[10.0]),
                      voltage=dict(invalid_values=[140]))
        half = len(frames) // 2
        single = [self.rules.source(frames)]
        split = [self.rules.source(frames[:half]), self.rules.source(frames[half:], 'blf')]
        window = paced(dict(name='around', rule='active', anchor='activity', pre='0.25s', post='0.25s',
                            merge='overlap'), FIXED)
        cases = ((single, dict(extras=extras)), (single, dict(extras=extras, ttl='0.3s', batch_rows=4)),
                 (split, dict(merge='time_order', batch_rows=6)),
                 (split, dict(merge='concatenate', processes=2, batch_rows=5)),
                 (single, dict(domain=dict(start='1.01s', end='11.3s'), batch_rows=5)),
                 (single, dict(domain=dict(start='0s', end='9.5s'), extras=extras)))
        for files, options in cases:
            for backend, interval in (('reference', FIXED), ('numpy', CYCLE)):
                with self.subTest(options=options, backend=backend, interval=interval['mode']):
                    found = self.compare(self.h.plan(
                        files, dict(active=duration_rule('temp < 30', '0.3s')),
                        events=dict(active=(paced(SPAN, interval),) + TIMED[:1]), windows=(window,),
                        segments=dict(around=TIMED[:1]), backend=backend, **options), replays=True)
                    self.assertTrue(found['events'])
                    self.assertTrue(found['indexes']['current'])

    def test_signal_table_and_memory_sources(self):
        """信号表与内存来源：事件时长、窗口按固定间隔推进，报警时长按固定间隔累计。

        留空的格子读入后是一次“无效、缺失”的更新，同样算一条驱动报文；内存来源同一时刻可以有多行。
        """
        helper = tables.ColumnSeriesTests('test_csv_session_calculations')
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        rows = helper.rows()
        sources = dict(blank=helper.csv_source(rows), dense=helper.csv_source(rows, dense=True),
                       memory=helper.memory_source(rows))
        window = paced(dict(name='around', rule='active', anchor='activity', pre='0.25s', post='0.25s',
                            merge='overlap'), FIXED)
        threshold = dict(name='hot', preset_type='threshold_excursion', role_bindings=dict(signal='current'),
                         parameters=dict(enter_threshold=10, exit_threshold=5, enter_delay='0.2s',
                                         exit_delay='0.2s', unit='A'))
        for label, source in sources.items():
            for backend, batch in (('reference', None), ('numpy', 5)):
                with self.subTest(source=label, backend=backend, batch=batch, plan='durations'):
                    raw = helper.plan(source, named_rules=dict(active=duration_rule('temp > 15', '0.3s')),
                                      events=dict(active=(paced(SPAN, FIXED),) + TIMED[:1]), backend=backend,
                                      batch_rows=batch,
                                      extra=dict(windows=[dict(window)]))
                    raw['calculations'] += [dict(TIMED[0], name='around_energy', scope=dict(window='around'))]
                    found = helper.check(raw)
                    self.assertIsNone(helper.rules.reason)
                    self.assertTrue(found['replays'] and found['events'] and found['segments'])
                with self.subTest(source=label, backend=backend, batch=batch, plan='alarm'):
                    # 预设自己带规则，配置里没有rules项：直接用规则对照方法（helper.check会当成只有会话级计算）。
                    found = helper.rules.compare(helper.plan(
                        source, named_rules={}, session=(), backend=backend, batch_rows=batch,
                        interval=dict(FIXED), extra=dict(presets=[threshold])))
                    self.assertIsNone(helper.rules.reason)
                    self.assertTrue(any(call[0] == 'RecordAlarmDuration.driver' for call in found['calls']))

    def test_alarm_duration_counts_driver_frames(self):
        """阈值预设的报警时长按固定间隔或DBC周期累计：驱动报文与条件信号在同一报文或不同报文、
        声明了分析范围、有效期缺口、小批量；报警时长累计器收到的每一次调用及其先后与逐组循环相同。"""
        helper = replay.ColumnReplayTests('test_debounce')
        helper.setUp()
        self.addCleanup(helper.doCleanups)

        def threshold(signal, **fields):
            """一份阈值预设。参数: signal为被监视的信号；fields为覆盖的参数。返回: dict预设声明。异常: 无。"""
            parameters = dict(enter_threshold=10, exit_threshold=5, enter_delay='0.2s', exit_delay='0.2s', unit='A')
            parameters.update(fields)
            return dict(name='hot', preset_type='threshold_excursion', role_bindings=dict(signal=signal),
                        parameters=parameters)
        cases = ((threshold('current'), dict(mode='fixed', backend='reference')),
                 (threshold('current'), dict(mode='dbc', backend='numpy', batch_rows=5, ttl='0.3s')),
                 (threshold('temp', enter_threshold=15, exit_threshold=0), dict(mode='fixed', backend='numpy',
                                                                             batch_rows=3)),
                 (threshold('temp', enter_threshold=15, exit_threshold=0, enter_delay='0s', exit_delay='0s'),
                  dict(mode='dbc', backend='reference', batch_rows=4, ttl='0.4s')),
                 (threshold('current'), dict(mode='fixed', backend='numpy', batch_rows=6,
                                             domain=dict(start='1.01s', end='11.3s'))))
        for preset, options in cases:
            with self.subTest(signal=preset['role_bindings']['signal'], options=options):
                found = helper.check(helper.plan(helper.files(), {}, session=(), extra=dict(presets=[preset]),
                                                 **options))
                self.assertIsNone(helper.rules.reason)
                self.assertTrue(found['replays'])
                self.assertTrue(any(call[0] == 'RecordAlarmDuration.driver' for call in found['calls']))


class IndexEntryTests(unittest.TestCase):
    """驱动时刻索引的整批入口与逐组入口写出同样的内容；重放用的索引只补写到当前组。"""

    def index(self, drivers=('a', 'b')):
        """建一份索引。参数: drivers为驱动名称。返回: (RecordTimeIndexes, 预算)。异常: 构造错误。"""
        base = consumers.rules.base.ColumnSessionTests('test_operations_match_on_actual_intervals')
        base.setUp()
        self.addCleanup(base.doCleanups)
        budget = ResourceBudget(1 << 24, 1 << 24)
        indexes = RecordTimeIndexes(budget, base.h.root, drivers)
        self.addCleanup(indexes.close)
        return indexes, budget

    def test_bulk_entry_matches_group_entry(self):
        """同一串时刻，一种逐组写、一种分几段整批写：条数、末时刻、每一条、定位查询和暂存用量都相同。"""
        moments = [5, 9, 10, 40, 41, 1 << 40, (1 << 62) + 3]

        class Group:
            """只带时间和一条样本的时间组。"""

            def __init__(self, time_ns):
                """参数: time_ns为组时间。返回: None。异常: 无。"""
                self.time_ns, self.samples = time_ns, (module._Named('a'),)
        single, single_budget = self.index()
        for moment in moments:
            single.observe_group(Group(moment))
        for cuts in ((0, 7), (0, 1, 7), (0, 3, 3, 6, 7), (0, 2, 4, 6, 7)):
            with self.subTest(cuts=cuts):
                bulk, bulk_budget = self.index()
                for start, stop in zip(cuts, cuts[1:]):
                    bulk.observe_times('a', np.array(moments[start:stop], dtype=np.int64))
                self.assertEqual(bulk.count('a'), single.count('a'))
                self.assertEqual(bulk.last('a'), single.last('a'))
                self.assertEqual([bulk.at('a', position) for position in range(len(moments))], moments)
                for query in (0, 5, 7, 10, 11, 41, 42, (1 << 62) + 3, (1 << 62) + 4):
                    self.assertEqual(bulk.lower('a', query), single.lower('a', query))
                    self.assertEqual(bulk.position('a', query), single.position('a', query))
                self.assertEqual(bulk.shift('a', 10, -8, 4), single.shift('a', 10, -8, 4))
                self.assertEqual(bulk_budget.spool_bytes, single_budget.spool_bytes)
                self.assertEqual(bulk.count('b'), 0)

    def test_bulk_entry_rejects_time_going_back(self):
        """整批入口同样拒绝回退或重复的时刻，出错的那一批不写入。"""
        indexes, _ = self.index()
        indexes.observe_times('a', np.array([3, 8], dtype=np.int64))
        for bad in ([8, 9], [7], [10, 10], [12, 11]):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'goes backwards or repeats'):
                indexes.observe_times('a', np.array(bad, dtype=np.int64))
        self.assertEqual(indexes.count('a'), 2)
        indexes.observe_times('a', np.zeros(0, dtype=np.int64))
        self.assertEqual(indexes.last('a'), 8)

    def test_paced_view_reveals_only_up_to_the_current_group(self):
        """重放用的索引：查询时只补写不晚于当前组的时刻；批末全部写完。

        一批8个组，驱动a在第1、4、5组有更新（时刻10、40、50），驱动b在第7组（时刻70）。
        """
        indexes, _ = self.index()
        view = module._PacedIndexes(indexes, dict(a=[[1, 4, 5], np.array([10, 40, 50], dtype=np.int64), 0],
                                                  b=[[7], np.array([70], dtype=np.int64), 0]))
        self.assertEqual((view.count('a'), view.last('a')), (0, None))
        view.slot = 0
        self.assertEqual(view.count('a'), 0)
        view.slot = 1
        self.assertEqual((view.count('a'), view.last('a'), view.at('a', 0)), (1, 10, 10))
        self.assertEqual(indexes.count('a'), 1)
        view.slot = 3
        self.assertEqual(view.lower('a', 11), 1)
        view.slot = 4
        self.assertEqual(view.lower('a', 11), 1)
        self.assertEqual((view.count('a'), view.last('a')), (2, 40))
        # 没有被查到的驱动不提前写。
        self.assertEqual(indexes.count('b'), 0)
        view.slot = 6
        self.assertEqual(view.position('a', 45)[1], False)
        self.assertEqual(view.count('b'), 0)
        view.flush()
        self.assertEqual((indexes.count('a'), indexes.count('b'), indexes.last('b')), (3, 1, 70))
        view.flush()
        self.assertEqual(indexes.count('b'), 1)


if __name__ == '__main__':
    unittest.main()
