"""PERF-COL-01/C：带一条规则和事件范围计算的计划按列驱动，结果与原逐组循环完全相同。

做法：同一份配置在同一份代码上各跑一次——一次走按列驱动（默认），一次把column_session.COLUMN_SESSION
置为False走原逐组循环——比较六样东西：
1. 完整事件行（含写出序号，所以事件行与事件指标行的先后次序也在比较之内）；
2. 完整计算行（事件范围的每段指标与会话级结果）和选中行；
3. 运行概况（规则有没有事件、条件是否出现过未知等）；
4. 两条路径交给检测器的条件点序列：时间、右侧状态、点状态、各原因位、更新与终点标志逐项相同。
   这一项直接核对按列生成的条件点，不依赖事件恰好相同。
5. 两条路径写入事件历史的点：时间、取值、截止、条件、条件截止和更新标志逐点相同。
   这一项直接核对按列写入的历史，不依赖计算结果恰好相同。
6. 读取结束时状态里各信号的最近更新（按列驱动在最后一批装回，收尾计算要查询它）相同。
7. 事件时长或窗口按固定间隔、DBC周期推进时（PERF-COL-01/D9）另比较“驱动时刻索引”：读取结束时各驱动的
   全部时刻相同；事件时长每次结算时索引里已有的条数和末时刻相同（这一项直接核对“逐组处理到这一组时
   索引里有什么”，不依赖时长结果恰好相同）。
逐点重放的计划再跑第三次：前两次让重放把每个时间组都交给规则（column_session.COLUMN_QUIET置为False），
第4项因此可以逐点比较；第三次按默认方式略过“条件点与上一个完全相同”的时间组，要求全部结果行、概况、
事件历史与状态仍然相同，规则和逐点对象收到的是逐组循环所收到内容的一个子序列，并且缺少的条件点
确实都与各自的上一个完全相同（见assert_quiet）。
参考后端与NumPy后端都比较：前者用逐点推进的参考检测器（充电预设在auto下走的就是它），后者用数组检测器。
输入沿用test_column_session的两报文合成DBC与小型ASC、BLF文件；不做性能计时。
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core.stability import StabilityDetector
from chronaxis.core.start_end import StartEndDetector
from chronaxis.core.temporal_numpy import NumpyTemporalDetector, TickColumns
from chronaxis.core.temporal_reference import ReferenceTemporalDetector
from chronaxis.execution.record_alarm_duration import RecordAlarmDuration
from chronaxis.execution.record_delta_condition import RecordDeltaCondition
from chronaxis.execution.record_event_durations import RecordEventDurations
from chronaxis.execution.record_sequences import RecordSequences
from chronaxis.execution.record_session_calculations import RecordSessionCalculations
from chronaxis.execution.record_value_history import RecordValueHistory
from chronaxis.execution.temporal_buffer import BudgetedTemporalDetector
from chronaxis.core.types import QualityFlag as Q, Truth as T
from chronaxis.execution import column_session as module
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import AnalysisError

import test_column_session as base
from test_column_session import aux, ordered, power
from test_quiet_ticks import repeats

# 条件点的十列，与TickColumns的构造参数同序。
FIELDS = ('times', 'states', 'quality', 'points', 'point_quality', 'diagnostic', 'actual',
          'observation_end', 'terminal', 'actual_unknown')
# 事件范围内的各种运算：按列累计的（积分、时长、时间极值、时间加权均值）与逐点累计的（样本类）混在一起。
EVENT_CALCULATIONS = (
    dict(name='energy', operation='integral', expr='voltage * current', unit='J'),
    dict(name='picked_energy', operation='integral', expr='voltage * current', condition='temp < 30', unit='J'),
    dict(name='hot_seconds', operation='duration', condition='temp >= 20'),
    dict(name='mean_power', operation='time_weighted_mean', expr='voltage * current'),
    dict(name='low_time', operation='min_time', expr='current - temp'),
    dict(name='high_time', operation='max_time', expr='current - temp', condition='voltage > 80'),
    dict(name='least', operation='sample_minimum', expr='current + level'),
    dict(name='most', operation='sample_maximum', expr='temp * 2', condition='current > 5'),
    dict(name='points', operation='sample_count', expr='voltage'),
    dict(name='average', operation='sample_mean', expr='current / voltage'),
)
SESSION_CALCULATIONS = (
    dict(name='total_energy', operation='integral', expr='voltage * current', unit='J'),
    dict(name='warm_seconds', operation='duration', condition='temp >= 20'),
    dict(name='overall_mean', operation='sample_mean', expr='current'),
)


def duration_rule(condition, minimum='0s', comparison='>=', origin='onset'):
    """一条持续条件规则。参数: 条件、确认时长、比较方式、统计起点。返回: dict规则声明。异常: 无。"""
    return dict(rule_type='condition_duration', condition=condition, minimum_duration=minimum,
                duration_comparison=comparison, selection_origin=origin)


class ColumnRuleTests(unittest.TestCase):
    """规则计划：按列驱动与逐组循环的事件、指标、概况和条件点序列相同；不适用的计划保持逐组循环。"""

    def setUp(self):
        """参数无；复用会话级对照测试的临时目录、文件生成和合成DBC。"""
        self.base = base.ColumnSessionTests('test_operations_match_on_actual_intervals')
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.reason = None
        # 最近一次compare里，略过安静时间组的那次运行比逐组循环少交给规则的条件点个数（没有重放时为0）。
        self.skipped = 0

    def source(self, frames, kind='asc'):
        """写一个输入文件。参数: frames为(秒, ID, 字节)序列；kind为asc或blf。返回: 路径项。异常: 写入错误。"""
        return self.base.h.source_file(kind, frames)

    def config(self, files, rule, *, events=EVENT_CALCULATIONS, session=SESSION_CALCULATIONS, backend='numpy',
               more_rules=(), **options):
        """生成“一条规则＋事件范围计算＋会话级计算”的配置。

        参数: files为路径项；rule为规则声明（不含名称）；events、session为事件范围与会话级计算项；
            backend为计算后端；more_rules为额外规则声明（含名称）；options传给会话级对照测试的config
            （ttl、policy、merge、processes、domain、batch_rows、extras等）。
        返回: dict公开配置。异常: 无。
        """
        raw = self.base.config(files, calculations=(), **options)
        raw['execution']['backend'] = backend
        raw['rules'] = [dict(rule, name='active')] + [dict(item) for item in more_rules]
        raw['calculations'] = ([dict(item, scope=dict(rule='active')) for item in events]
                               + [dict(item, scope='session') for item in session])
        return raw

    def run_plan(self, raw, *, columns, quiet=False):
        """运行一次，取结果行、运行概况和交给检测器的条件点。

        参数: raw为公开配置；columns为True走按列驱动，False走逐组循环；quiet为True时逐点重放按默认方式
            略过条件点不变的时间组，False时每一组都交给规则（便于与逐组循环逐点比较）。
        返回: dict：events、calculations、selections、segments、aggregations、sequences为完整行tuple（配置里
            没有窗口、汇总、序列或预设时相应项为空）；outcome为运行概况dict；
            ticks为{规则ID: 该规则的检测器依次处理的条件点}，每点一个十项tuple（次序同FIELDS，状态用0、1、2
            表示真、假、未知）。各规则分开记：逐组循环在每一组里轮流推进各条规则，按列驱动让每条规则走完
            一整批再换下一条，规则之间的先后不同，每条规则自己收到的点序列则必须相同；
            batches为按列驱动推进规则的次数（整批生成条件点与逐点重放都算）；histories为各份事件历史关闭前的全部点；
            latest为读取结束时状态里各信号的最近更新（收尾计算要查询它）；
            overdue为按原次序交付的各批结束时，已经可以结算却仍在等待的事件ID（应当为空）；
            indexes为读取结束时驱动时刻索引里各驱动的全部时刻（没有索引时为空dict）；
            calls为规则时间线向防抖、开始结束、window_delta、报警时长、序列等逐点对象发出的调用，按先后排列；
            fed为{规则ID: 规则时间线逐点交给检测器的(条件点, 退出或结束条件点或None)}，防抖、迟滞、
            开始结束在这里还是规则自己求出的原始条件；replays为逐点重放的批数。
        异常: 原执行错误。
        """
        pushed, batches, fed, replays = {}, [], {}, []
        original_advance = NumpyTemporalDetector._advance

        def recorded(detector, tick_columns, advances):
            """数组检测器处理一批条件点之前逐点记下。参数: 同原入口。返回: 原返回值。异常: 原入口错误。"""
            pushed.setdefault(detector.rule.rule_id, []).extend(
                zip(*(getattr(tick_columns, name).tolist() for name in FIELDS)))
            return original_advance(detector, tick_columns, advances)
        original_consume = ReferenceTemporalDetector._consume
        codes = {T.TRUE: 0, T.FALSE: 1, T.UNKNOWN: 2}

        def consumed(detector, tick, advance=None):
            """参考检测器处理一个条件点之前记下。参数: 同原入口。返回: None。异常: 原入口错误。"""
            pushed.setdefault(detector.rule.rule_id, []).append(
                (tick.time_ns, codes[tick.state], int(tick.quality), codes[tick.point_state],
                 int(tick.point_quality), int(tick.diagnostic_quality), tick.actual_update,
                 tick.observation_end, tick.terminal, tick.actual_unknown))
            return original_consume(detector, tick, advance)
        original_rule = module.ColumnSession._advance_rule

        def counted(owner, *args):
            """按列生成条件点之前计数。参数: 同原入口。返回: None。异常: 原入口错误。"""
            batches.append(1)
            return original_rule(owner, *args)
        original_replay = module.ColumnSession._advance_replay

        def replay_counted(owner, *args):
            """逐点重放一批之前计数。参数: 同原入口。返回: None。异常: 原入口错误。"""
            batches.append(1)
            replays.append(1)
            return original_replay(owner, *args)
        original_push = BudgetedTemporalDetector.push

        def pushing(detector, ticks, exit_ticks=None, **kwargs):
            """规则时间线把条件点交给检测器之前逐点记下。参数: 同原入口。返回: 原返回值。异常: 原入口错误。"""
            fed.setdefault(detector.rule.rule_id, []).extend(
                zip(ticks, exit_ticks if exit_ticks is not None else (None,) * len(ticks)))
            return original_push(detector, ticks, exit_ticks, **kwargs)
        original_reason = module.column_session_reason

        def noted(session):
            """记下本次会话不适用按列驱动的原因。参数: 同原函数。返回: 原返回值。异常: 无。"""
            self.reason = original_reason(session)
            return self.reason
        histories = []
        original_close = RecordValueHistory.close

        def closing(history):
            """事件历史关闭之前读出其中全部的点。参数: 同原方法。返回: None。异常: 原关闭错误。"""
            if not history.closed:
                try:
                    histories.append(tuple(history.rows(-(1 << 62), 1 << 62)))
                except Exception as error:
                    # 运行失败后的清理中历史可能已不可读；只记类型，不遮住原错误。
                    histories.append(type(error).__name__)
            return original_close(history)
        latest, indexes = {}, {}
        original_complete = RecordSessionCalculations._complete_results

        def completing(session, *args):
            """读取结束、开始收尾之前，记下状态里各信号的最近更新。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            if session._state is not None:
                latest.update(session._state.latest)
                latest['(last_time_ns)'] = session._state.last_time_ns
            if session._time_indexes is not None:
                for driver in session._time_indexes._counts:
                    indexes[driver] = tuple(session._time_indexes.at(driver, position)
                                            for position in range(session._time_indexes.count(driver)))
            return original_complete(session, *args)
        # 规则时间线向各个逐点对象发出的调用，按发生的先后记在一起：防抖与开始结束检测器收到的成对条件点、
        # window_delta收到的取值、报警时长收到的状态与驱动时刻、序列收到的条件点和事件。只有逐点重放
        # 和原循环会走到这些对象；记下来直接比较，不依赖最后的结果恰好相同。
        calls = []

        def settled(target, args, kwargs):
            """事件时长结算一次时的记录：计算项、事件、两端，以及此刻索引里该驱动已有的条数与末时刻。

            参数: target为RecordEventDurations；args为(请求, 事件ID, 起点, 终点[, 是否估计])。
            返回: 可比较的tuple；按实际时间推进的时长没有驱动，索引两项记为None。异常: 索引的原读取错误。
            """
            request = args[0]
            driver = target._choices[request.calculation_id].driver
            seen = (None, None)
            if target._indexes is not None and driver is not None:
                seen = (target._indexes.count(driver), target._indexes.last(driver))
            return (request.calculation_id, args[1], args[2], args[3]) + seen

        def logged(kind, original, describe):
            """包住一个方法：先记下调用，再照常执行。

            参数: kind为记录用的标签；original为原方法；describe为callable(对象, 位置参数, 关键字参数)->可比较的tuple。
            返回: 替换用的函数。异常: 无。
            """
            def wrapper(target, *args, **kwargs):
                """参数: 同原方法。返回: 原返回值。异常: 原方法的错误。"""
                calls.append((kind,) + describe(target, args, kwargs))
                return original(target, *args, **kwargs)
            return wrapper
        hooks = (
            (StabilityDetector, 'push', lambda target, args, kwargs: (
                target.rule.rule_id, args[0], args[1] if len(args) > 1 else None, kwargs.get('advances'))),
            (StartEndDetector, 'push', lambda target, args, kwargs: (
                target.rule.rule_id, args[0], args[1], kwargs.get('advances'))),
            (RecordDeltaCondition, 'update', lambda target, args, kwargs: (
                args[0], repr(args[1]), repr(args[2]), args[3], kwargs.get('driver', False))),
            (RecordAlarmDuration, 'consume', lambda target, args, kwargs: tuple(args)),
            (RecordAlarmDuration, 'driver', lambda target, args, kwargs: tuple(args)),
            (RecordEventDurations, '_calculate', settled),
            (RecordSequences, 'observe', lambda target, args, kwargs: (
                args[0], args[1], tuple(event.event_id for event in args[2]))),
            (RecordSequences, 'flush_before', lambda target, args, kwargs: tuple(args)))
        patches = [patch.object(owner, name, logged(owner.__name__ + '.' + name, getattr(owner, name), describe))
                   for owner, name, describe in hooks]
        overdue = []
        original_ordered = module.ColumnSession._advance_ordered

        def replayed(owner, *args):
            """按原次序交付完一批之后，检查没有“已经可以结算却还留在等待队列里”的事件。

            参数: 同原入口。返回: None。异常: 原入口错误。
            逐组处理在每一组之后都结算一次；按列驱动每批结束时也要结算到底，否则等待中的事件一直占着
            预算和历史（行的先后不一定因此改变，所以要单独检查）。
            """
            original_ordered(owner, *args)
            scope = owner._scope
            for item in (scope._queue if scope is not None else ()):
                reached = [scope._reach(scope._request_stream[request.calculation_id]) for request in item[2]]
                if all(last is not None and last >= item[0] for last in reached):
                    overdue.append(item[3])
        root = self.base.h.root
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        with (patch.object(NumpyTemporalDetector, '_advance', recorded),
              patch.object(module.ColumnSession, '_advance_ordered', replayed),
              patch.object(RecordSessionCalculations, '_complete_results', completing),
              patch.object(ReferenceTemporalDetector, '_consume', consumed),
              patch.object(RecordValueHistory, 'close', closing),
              patch.object(module.ColumnSession, '_advance_rule', counted),
              patch.object(module.ColumnSession, '_advance_replay', replay_counted),
              patch.object(BudgetedTemporalDetector, 'push', pushing),
              patch.object(module, 'COLUMN_SESSION', columns),
              patch.object(module, 'COLUMN_QUIET', quiet),
              patch.object(module, 'column_session_reason', noted)):
            work = root / ('rule-' + str(len(list(root.iterdir()))) + ('c' if columns else 'g'))
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                found = dict(events=tuple(result.iter_events()), calculations=tuple(result.iter_calculations()),
                             selections=tuple(result.iter_selections()),
                             segments=tuple(result.iter_segments()) if raw.get('windows') else (),
                             aggregations=tuple(result.iter_aggregations()) if raw.get('aggregations') else (),
                             sequences=(tuple(result.iter_sequences())
                                        if raw.get('sequences') or raw.get('presets') else ()),
                             outcome=result.metadata.analysis_outcome.to_dict())
                budget = result.spool.budget
            self.assertEqual(budget.ram_bytes, 0)
            self.assertFalse(work.exists())
        for item in patches:
            item.stop()
        found['calls'] = calls
        found['ticks'] = pushed
        found['batches'] = len(batches)
        found['fed'] = fed
        found['replays'] = len(replays)
        found['histories'] = histories
        found['latest'] = latest
        found['indexes'] = indexes
        found['overdue'] = overdue
        return found

    def compare(self, raw, *, used=True):
        """两条路径的事件、指标、概况、条件点序列和事件历史内容相同；按列驱动是否被使用符合预期。

        参数: raw为公开配置；used为True要求按列驱动确实为规则生成过条件点，False要求它没有被使用，
            None不检查（没有目标报文的输入两种都可能）。
        返回: 按列驱动一侧（重放时每一组都交给规则的那次）的结果dict。异常: 断言失败。
        逐点重放的计划另跑一次默认方式（略过条件点不变的时间组），按assert_quiet检查，略过的条件点个数
        记在self.skipped。
        """
        new = self.run_plan(raw, columns=True)
        reason, self.reason = self.reason, None
        old = self.run_plan(raw, columns=False)
        self.assertEqual(old['batches'], 0)
        if used is not None:
            self.assertEqual(new['batches'] > 0, used, reason)
        self.assertEqual(sorted(new['ticks']), sorted(old['ticks']), '收到条件点的规则不同')
        for rule_id, expected_ticks in old['ticks'].items():
            self.assertEqual(len(new['ticks'][rule_id]), len(expected_ticks), '条件点个数不同：' + rule_id)
            for tick, expected in zip(new['ticks'][rule_id], expected_ticks):
                self.assertEqual(tick, expected, rule_id + '的条件点不同，各项依次为' + ', '.join(FIELDS))
        self.assertTrue(old['ticks'] or old['calls'] or not old['events'])
        # 逐点对象收到的调用：内容与先后都要相同。
        self.assertEqual(len(new['calls']), len(old['calls']), '逐点对象收到的调用次数不同')
        for call, expected in zip(new['calls'], old['calls']):
            self.assertEqual(call, expected, '逐点对象收到的调用不同')
        # 事件历史：每个表达式流一份，按关闭先后排列；点的时间、取值、截止、条件、条件截止和更新标志都要相同。
        self.assertEqual(len(new['histories']), len(old['histories']), '事件历史份数不同')
        for points, expected in zip(new['histories'], old['histories']):
            self.assertEqual(points, expected, '写入事件历史的点不同')
        for key in ('events', 'calculations', 'selections', 'segments', 'aggregations', 'sequences'):
            self.assertEqual(len(new[key]), len(old[key]), key)
            for row, expected in zip(new[key], old[key]):
                self.assertEqual(row, expected)
        self.assertEqual(new['outcome'], old['outcome'])
        # 读取结束时装回状态的最近更新：时间、序号、取值（含枚举标签与代码）、来源都要相同。
        self.assertEqual(new['latest'], old['latest'], '读取结束时各信号的最近更新不同')
        self.assertEqual(new['indexes'], old['indexes'], '读取结束时驱动时刻索引的内容不同')
        self.assertEqual(new['overdue'], [], '一批结束时还有已经可以结算的事件没有结算')
        self.skipped = 0
        if new['replays']:
            self.skipped = self.assert_quiet(self.run_plan(raw, columns=True, quiet=True), old)
        self.reason = reason
        return new

    def assert_quiet(self, fast, old):
        """略过安静时间组的重放与逐组循环：全部结果相同，规则收到的条件点只少了“与上一个完全相同”的那些。

        参数: fast为按列驱动、允许略过的那次运行的结果；old为逐组循环的结果。
        返回: 被略过的条件点个数。异常: 断言失败。
        三层检查：结果行（含写出序号）、运行概况、事件历史、读取结束时的状态逐项相同；每条规则交给检测器的
        条件点是逐组循环那一串的子序列，缺少的每一个都与它在逐组循环里的上一个完全相同
        （test_quiet_ticks.repeats，那里直接检查了检测器不受这样的点影响）；
        防抖、开始结束、报警时长、序列等逐点对象收到的调用也是逐组循环那一串的子序列（没有多出来或改了内容的调用）。
        """
        for key in ('events', 'calculations', 'selections', 'segments', 'aggregations', 'sequences'):
            self.assertEqual(len(fast[key]), len(old[key]), '略过时间组后行数不同：' + key)
            for row, expected in zip(fast[key], old[key]):
                self.assertEqual(row, expected, '略过时间组后结果行不同：' + key)
        self.assertEqual(fast['outcome'], old['outcome'], '略过时间组后运行概况不同')
        self.assertEqual(len(fast['histories']), len(old['histories']), '略过时间组后事件历史份数不同')
        for points, expected in zip(fast['histories'], old['histories']):
            self.assertEqual(points, expected, '略过时间组后写入事件历史的点不同')
        self.assertEqual(fast['latest'], old['latest'], '略过时间组后读取结束时各信号的最近更新不同')
        self.assertEqual(fast['indexes'], old['indexes'], '略过时间组后驱动时刻索引的内容不同')
        self.assertEqual(fast['overdue'], [], '略过时间组后一批结束时还有可以结算的事件没有结算')
        self.assertEqual(sorted(fast['fed']), sorted(old['fed']), '略过时间组后收到条件点的规则不同')
        skipped = 0
        for rule_id, full in old['fed'].items():
            kept = iter(fast['fed'][rule_id])
            wanted = next(kept, None)
            for index, pair in enumerate(full):
                if wanted is not None and pair == wanted:
                    wanted = next(kept, None)
                    continue
                self.assertTrue(index and repeats(full[index - 1], pair),
                                rule_id + '被略过的条件点与上一个并不相同：' + repr(pair)[:400])
                skipped += 1
            self.assertIsNone(wanted, rule_id + '收到了逐组循环没有的条件点：' + repr(wanted)[:400])
        remaining = iter(old['calls'])
        for call in fast['calls']:
            self.assertTrue(any(candidate == call for candidate in remaining),
                            '略过时间组后逐点对象收到了逐组循环没有的调用：' + repr(call)[:400])
        return skipped

    def test_duration_rule_matches_group_loop(self):
        """持续条件规则：不同确认时长、比较方式、统计起点、有效期和读取批量，两条路径完全相同。"""
        files = [self.source(self.base.rich_frames())]
        for backend in ('reference', 'numpy'):
            first = self.compare(self.config(files, duration_rule('current > 5'), backend=backend))
            self.assertTrue(first['events'])
            self.assertTrue(any(row.value not in (None, 0) for row in first['calculations']))
            for minimum, comparison, origin, ttl, batch in (
                    ('0s', '>', 'onset', '1s', None), ('0.3s', '>=', 'onset', '1s', 4),
                    ('0.3s', '>', 'confirmed', '0.3s', 7), ('1s', '>=', 'confirmed', '0.3s', None),
                    ('0.5s', '>=', 'onset', '100s', 3), ('2.5s', '>=', 'onset', '1s', None),
                    ('100s', '>=', 'onset', '100s', 5)):
                with self.subTest(backend=backend, minimum=minimum, comparison=comparison, origin=origin, ttl=ttl,
                                  batch=batch):
                    self.compare(self.config(files, duration_rule('current > 5', minimum, comparison, origin),
                                             backend=backend, ttl=ttl, batch_rows=batch))

    def test_conditions_with_and_or_and_cross_frame_dependencies(self):
        """条件含与或非、跨报文依赖、算术：依赖先后到期、其中一侧到期不改变整体结果的情况，两条路径完全相同。"""
        files = [self.source(self.base.rich_frames())]
        cases = [(condition, ttl, batch, minimum)
                 for condition in ('current > 5 and temp < 30', 'not (level >= 200) or current <= 3',
                                   'current > 15 or temp < 0 or level == 7', 'voltage * current > 500',
                                   'current != 10 and (temp > 10 or voltage < 150)', 'voltage / (current - 12) > 10')
                 for ttl, batch, minimum in (('1s', None, '0.3s'), ('0.3s', 4, '0s'), ('0.7s', 7, '0.5s'))]
        for index, (condition, ttl, batch, minimum) in enumerate(cases):
            # 两种后端轮流：每个条件、每种有效期两种后端都至少各出现一次。
            for backend in (('reference', 'numpy') if index % 3 == 0 else (('reference', 'numpy')[index % 2],)):
                with self.subTest(condition=condition, ttl=ttl, batch=batch, backend=backend):
                    self.compare(self.config(files, duration_rule(condition, minimum), backend=backend, ttl=ttl,
                                             batch_rows=batch))

    def test_confirmation_between_groups(self):
        """确认时长恰好落在两组之间、落在某一组上、落在依赖到期的时刻、落在批的交界：条件点与事件都相同。"""
        # 电流每0.5秒一帧；1.0秒起大于5，3.0秒回落；末尾另有晚于最后目标帧的其他报文。
        frames = ordered(power(0.0, 2, step=0.5, current=3), power(1.0, 4, step=0.5, current=9),
                         power(3.0, 3, step=0.5, current=3), ((6.0, 768, bytes((1, 2))),))
        files = [self.source(frames)]
        for backend in ('reference', 'numpy'):
            for minimum in ('0.2s', '0.25s', '0.5s', '0.75s', '1.9s', '2s', '2.1s'):
                for comparison in ('>=', '>'):
                    for batch in (None, 2, 3):
                        with self.subTest(backend=backend, minimum=minimum, comparison=comparison, batch=batch):
                            self.compare(self.config(files, duration_rule('current > 5', minimum, comparison),
                                                     backend=backend, ttl='10s', batch_rows=batch, session=()))
        # 有效期0.6秒：最后一帧大电流之后0.6秒条件变为未知，确认时长与它相同、略短、略长。
        tail = [self.source(ordered(power(0.0, 3, step=0.5, current=9), ((5.0, 768, bytes((1, 2))),)))]
        for backend in ('reference', 'numpy'):
            for minimum in ('1.5s', '1.6s', '1.7s', '0.6s'):
                with self.subTest(backend=backend, minimum=minimum):
                    self.compare(self.config(tail, duration_rule('current > 5', minimum), backend=backend, ttl='0.6s'))

    def test_edge_rules(self):
        """上升沿、下降沿和带抑制窗口的起始规则：点事件的时刻与次序相同。"""
        files = [self.source(self.base.rich_frames())]
        rules = (dict(rule_type='rising_edge', condition='current > 5', emit_initial=True),
                 dict(rule_type='rising_edge', condition='current > 5 and temp < 30', emit_initial=False),
                 dict(rule_type='falling_edge', condition='current > 5'),
                 dict(rule_type='start_only', condition='current > 5', window_duration='1s', emit_initial=True),
                 dict(rule_type='start_only', condition='temp < 30', window_duration='0.4s', emit_initial=False))
        for rule in rules:
            for backend, ttl, batch in (('reference', '1s', None), ('numpy', '1s', None),
                                        ('reference', '0.3s', 4), ('numpy', '0.3s', 4)):
                with self.subTest(rule=rule, backend=backend, ttl=ttl, batch=batch):
                    found = self.compare(self.config(files, rule, events=(), backend=backend, ttl=ttl,
                                                     batch_rows=batch))
                    self.assertTrue(found['events'])

    def test_source_edges(self):
        """来源首末的各种情况：首帧不是目标帧、末帧是或不是目标帧、只有一条目标帧、没有目标帧。"""
        other = lambda second: ((second, 768, bytes((1, 2))),)
        cases = dict(
            other_first=ordered(other(0.0), power(1.0, 6, current=9), other(3.0)),
            target_last=ordered(power(0.0, 6, current=9), aux(0.0, 3)),
            falls_at_end=ordered(power(0.0, 6, current=9), power(0.75, 1, current=3)),
            single=ordered(other(0.0), power(0.5, 1, current=9), other(2.0)),
            single_at_end=ordered(other(0.0), power(0.5, 1, current=9)),
            only_one_frame=power(0.5, 1, current=9),
            never_true=ordered(power(0.0, 6, current=3), other(2.0)))
        for name, frames in cases.items():
            files = [self.source(frames)]
            for backend in ('reference', 'numpy'):
                for minimum, ttl in (('0s', '1s'), ('0.3s', '0.2s'), ('0.3s', '100s')):
                    with self.subTest(case=name, backend=backend, minimum=minimum, ttl=ttl):
                        self.compare(self.config(files, duration_rule('current > 5', minimum), backend=backend,
                                                 ttl=ttl))
        # 没有任何目标报文：按列驱动没有可处理的组，但规则仍要在观测首末之间给出“没有观测”。
        for backend in ('reference', 'numpy'):
            empty = self.config([self.source(ordered(other(0.0), other(1.0)))], duration_rule('current > 5'),
                                backend=backend)
            self.compare(empty, used=None)

    def test_invalid_values_files_and_processes(self):
        """无效值与取值区间、多文件按时间归并与按文件顺序接续、BLF、两个读取进程：两条路径完全相同。"""
        frames = self.base.rich_frames()
        files = [self.source(frames)]
        extras = dict(current=dict(valid_range=[0, 11]), temp=dict(invalid_values=[10.0]),
                      voltage=dict(invalid_values=[140]))
        rule = duration_rule('current > 5 and temp < 30', '0.3s')
        half = len(frames) // 2
        split = [self.source(frames[:half]), self.source(frames[half:], 'blf')]
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                self.compare(self.config(files, rule, backend=backend, extras=extras))
                self.compare(self.config(files, rule, backend=backend, extras=extras, ttl='0.3s', batch_rows=4))
                self.compare(self.config(split, rule, backend=backend, merge='time_order'))
                self.compare(self.config(split, rule, backend=backend, merge='concatenate', processes=2,
                                         batch_rows=5))

    def test_same_time_conflict_reports_the_same_error(self):
        """同一信号同一时刻取值不同且政策为error：两条路径报同一句话。"""
        frames = ordered(power(0.0, 4, current=9), ((0.25, 256, bytes((100, 3))),), power(1.0, 2, current=9))
        for backend in ('reference', 'numpy'):
            raw = self.config([self.source(frames)], duration_rule('current > 5'), backend=backend, policy='error')
            texts = []
            for columns in (True, False):
                with self.assertRaises((AnalysisError, ValueError)) as caught:
                    self.run_plan(raw, columns=columns)
                texts.append(str(caught.exception))
            self.assertEqual(texts[0], texts[1])
            self.assertIn('Same signal, same time, different values', texts[0])
            self.compare(self.config([self.source(frames)], duration_rule('current > 5'), backend=backend,
                                     policy='last_by_sequence'))

    def test_event_calculations_with_fixed_and_dbc_intervals(self):
        """规则按实际时间推进，部分事件范围计算项单独改用固定间隔或DBC周期（以current为驱动）：两条路径相同。

        这时事件历史只在驱动报文处有点，另一帧报文的无效更新只截断上一个驱动点；读取批量很小时，
        这类失效通知常落在一批的开头，要截断的是上一批留在历史里的末点。温度在10与30之间交替，
        有效范围上限为20，所以带温度条件的计算项其条件时有效时无效；两组计算项轮流改用驱动间隔，
        使“只截断数值”和“只截断条件”两种情况都出现。
        """
        timed = tuple(item for item in EVENT_CALCULATIONS
                      if item['operation'] in ('integral', 'duration', 'time_weighted_mean', 'min_time', 'max_time'))
        # 条件只依赖另一帧的温度、数值只依赖驱动帧：条件被截断与数值被截断在已知时长上有区别。
        cooled = (dict(name='cool_mean', operation='time_weighted_mean', expr='voltage * current', condition='temp < 30'),
                  dict(name='cool_peak', operation='max_time', expr='current * 3', condition='temp < 30'))
        extras = dict(temp=dict(valid_range=[-40, 20]), level=dict(invalid_values=[200]))
        dense = [self.source(ordered(power(0.0, 40, current=8, wave=3), aux(0.03, 60, step=0.085, temp=100, wave=2),
                                     aux(0.071, 20, step=0.3, level=200)))]
        for mode in ('fixed', 'dbc'):
            choice = dict(mode=mode, driver='current', **(dict(value='0.125s') if mode == 'fixed' else {}))
            for backend in ('reference', 'numpy'):
                for batch in (2, 3, None):
                    for offset in (0, 1):
                        with self.subTest(mode=mode, backend=backend, batch=batch, offset=offset):
                            stepped = {item['name'] for item in timed[offset::2] + cooled}
                            raw = self.config(dense, duration_rule('current > 5', '0.3s'), events=timed + cooled, session=(),
                                              backend=backend, extras=extras, ttl='0.4s', batch_rows=batch)
                            for item in raw['calculations']:
                                if item['name'] in stepped:
                                    item['interval'] = dict(choice)
                            found = self.compare(raw)
                            self.assertTrue(found['events'])

    def test_event_calculations_wait_for_sparse_driver(self):
        """事件范围计算按固定间隔推进、驱动报文比事件稀疏：指标行要等驱动报文到达才写出，其间出现的
        后续事件行排在它前面；两条路径的写出次序相同。

        温度每0.2秒翻转一次，规则每0.4秒一个事件；驱动报文1.5秒一帧，所以每帧驱动报文到达前已有三四个事件在等。
        """
        files = [self.source(ordered(aux(0.0, 80, step=0.1, temp=60, wave=2), power(0.05, 6, step=1.5, current=8)))]
        timed = tuple(item for item in EVENT_CALCULATIONS
                      if item['operation'] in ('integral', 'duration', 'time_weighted_mean', 'min_time'))
        choice = dict(mode='fixed', driver='current', value='1.5s')
        for rule in (duration_rule('temp > 0'), dict(rule_type='rising_edge', condition='temp > 0')):
            for backend, batch in (('reference', None), ('numpy', 7)):
                with self.subTest(rule=rule['rule_type'], backend=backend, batch=batch):
                    raw = self.config(files, rule, events=timed, session=(), backend=backend, ttl='5s',
                                      batch_rows=batch)
                    for item in raw['calculations']:
                        item['interval'] = dict(choice)
                    found = self.compare(raw)
                    order = [row.sequence for row in found['events']]
                    # 确实出现了“后一个事件行排在前一个事件的指标行之前”的情况。
                    self.assertTrue(any(right == left + 1 for left, right in zip(order, order[1:])))

    def test_reference_detector_receives_ticks_in_chunks(self):
        """参考检测器分块接收条件点：把每块的点数压到3，一批条件点跨多块时结果与逐组循环相同。"""
        from chronaxis.execution import temporal_buffer
        files = [self.source(self.base.rich_frames())]
        chunks = []
        original = TickColumns.to_ticks

        def noted(columns, start=0, stop=None):
            """记下每次还原的点数。参数: 同原方法。返回: 原返回值。异常: 无。"""
            ticks = original(columns, start, stop)
            chunks.append(len(ticks))
            return ticks
        with patch.object(temporal_buffer, '_COLUMN_TICKS', 3), patch.object(TickColumns, 'to_ticks', noted):
            for rule in (duration_rule('current > 5 and temp < 30', '0.3s'),
                         dict(rule_type='rising_edge', condition='current > 5', emit_initial=True)):
                with self.subTest(rule=rule['rule_type']):
                    found = self.compare(self.config(files, rule, backend='reference', ttl='0.3s'))
                    self.assertTrue(found['events'])
        # 确实分了块：每块不超过3点，且有一批用了不止一块。
        self.assertTrue(chunks and max(chunks) == 3 and len(chunks) > found['batches'])

    def test_plans_outside_conditions_keep_group_loop(self):
        """条件含where：不满足适用条件，保持逐组循环并照常得出结果。

        多条规则与不带条件的事件时长已能按列驱动，见test_column_consumers；声明了分析范围及防抖等
        其他规则形态由逐点重放按列驱动，见test_column_replay。
        """
        files = [self.source(self.base.rich_frames())]
        cases = dict(
            where=(self.config(files, duration_rule('where(current > 5, temp, level) > 6')), 'rules'))
        for name, (raw, expected) in cases.items():
            for backend in ('reference', 'numpy'):
                with self.subTest(case=name, backend=backend):
                    raw['execution']['backend'] = backend
                    found = self.run_plan(raw, columns=True)
                    self.assertEqual(found['batches'], 0, self.reason)
                    self.assertEqual(self.reason, expected)
                    self.assertTrue(found['calculations'])

    def test_detector_column_entry_matches_tick_entry(self):
        """检测器的两个入口：同一批条件点按列交入与装成ConditionTick交入，事件与跨批状态相同；列不自洽时拒绝。"""
        from chronaxis.core.temporal import ConditionTick, TemporalRule
        from chronaxis.core.types import Truth as T
        truths = (T.TRUE, T.FALSE, T.UNKNOWN)
        for kind, minimum in (('condition_duration', 3), ('condition_duration', 0), ('rising_edge', 0),
                              ('falling_edge', 0)):
            rule = TemporalRule('r', 'd', 's', kind, minimum, False, 0, duration_comparison='>=')
            # 状态依次经过真、假、未知，含真实更新导致的未知、观测终点和会话终点。
            states = (2, 0, 0, 0, 1, 0, 0, 2, 0, 1, 1, 0, 0)
            ticks = []
            for index, code in enumerate(states):
                terminal = index == len(states) - 1
                actual = index % 3 != 2
                state = T.UNKNOWN if terminal else truths[code]
                point = truths[code]
                ticks.append(ConditionTick(
                    index * 2, state, Q.MISSING if state is T.UNKNOWN else Q.NONE, actual_update=actual,
                    observation_end=terminal, terminal=terminal, point_state=point,
                    point_quality=Q.STALE if point is T.UNKNOWN else Q.NONE,
                    actual_unknown=actual and point is T.UNKNOWN,
                    diagnostic_quality=Q.STALE if point is T.UNKNOWN else Q.NONE))
            for cut in (1, 4, 7, len(ticks)):
                with self.subTest(kind=kind, minimum=minimum, cut=cut):
                    by_ticks = NumpyTemporalDetector(rule, 0, ticks[-1].time_ns, ())
                    by_columns = NumpyTemporalDetector(rule, 0, ticks[-1].time_ns, ())
                    for part in (tuple(ticks[:cut]), tuple(ticks[cut:])):
                        by_ticks.push(part)
                        by_columns.push_columns(TickColumns.from_ticks(part) if part else TickColumns(
                            *(np.zeros(0, dtype=kind_) for kind_ in (np.int64, np.int8, np.uint16, np.int8, np.uint16,
                                                                     np.uint16, bool, bool, bool, bool))))
                        self.assertEqual(by_ticks.drain_events(), by_columns.drain_events())
                        self.assertEqual((by_ticks.last_time, by_ticks.last_state, by_ticks.candidate_start,
                                          by_ticks.next_deadline_ns, by_ticks.ended),
                                         (by_columns.last_time, by_columns.last_state, by_columns.candidate_start,
                                          by_columns.next_deadline_ns, by_columns.ended))
        detector = NumpyTemporalDetector(TemporalRule('r', 'd', 's', 'condition_duration', 0, False, 0,
                                                      duration_comparison='>='), 0, 10, ())
        good = TickColumns.from_ticks((ConditionTick(0, T.TRUE, Q.NONE, point_state=T.TRUE),
                                       ConditionTick(4, T.FALSE, Q.NONE, point_state=T.FALSE)))

        def altered(**changes):
            """把一列换成给定内容。参数: 列名到新数组。返回: TickColumns。异常: 无。"""
            return TickColumns(*(changes.get(name, getattr(good, name)) for name in FIELDS))
        for bad, error in ((altered(times=np.array([0, 0], dtype=np.int64)), ValueError),
                           (altered(times=np.array([1, 4], dtype=np.int64)), ValueError),
                           (altered(times=np.array([0, 11], dtype=np.int64)), ValueError),
                           (altered(states=np.array([0, 2], dtype=np.int8)), ValueError),
                           (altered(quality=np.array([1, 0], dtype=np.uint16)), ValueError),
                           (altered(terminal=np.array([True, False])), ValueError),
                           (altered(actual_unknown=np.array([True, False])), ValueError),
                           (altered(states=np.array([0, 1], dtype=np.int64)), TypeError),
                           (altered(actual=np.array([True])), TypeError)):
            with self.assertRaises(error):
                detector.push_columns(bad)
        with self.assertRaises(TypeError):
            detector.push_columns((good,))
        self.assertIsNone(detector.last_time)

    def test_history_column_entry_matches_point_entry(self):
        """事件历史的两个入口：按列写入与逐点写入后，逐点读出和按块读出的内容都相同。"""
        from chronaxis.core.scalar import _scalar_from_validated_fields as scalar
        from chronaxis.core.types import SignalDType as D
        from chronaxis.execution.record_value_history import RecordValueHistory
        root = self.base.h.root
        for conditioned in (False, True):
            for sampled in (False, True):
                with self.subTest(conditioned=conditioned, sampled=sampled):
                    budgets = [ResourceBudget(1 << 26, 1 << 26) for _ in range(2)]
                    histories = [RecordValueHistory(budget, root, D.FLOAT64, conditioned, sample_updates=sampled)
                                 for budget in budgets]
                    count = 23
                    times = np.arange(count, dtype=np.int64) * 10 + 5
                    valid = np.arange(count) % 5 != 3
                    quality = np.where(valid, 0, int(Q.STALE)).astype(np.uint16)
                    values = np.where(valid, np.arange(count) * 1.5 - 7, 0.0)
                    has = np.arange(count) % 4 != 1
                    deadlines = np.where(has, times + 7, 0)
                    chosen = np.arange(count) % 3 == 0
                    chosen_valid = np.arange(count) % 7 != 2
                    chosen_quality = np.where(chosen_valid, 0, int(Q.MISSING)).astype(np.uint16)
                    updates = np.arange(count) % 2 == 0

                    def row(index):
                        """第index个点的逐点形式。参数: 下标。返回: (值行, 条件行或None, 是否更新)。异常: 无。"""
                        value = (scalar(float(values[index]), D.FLOAT64) if valid[index]
                                 else scalar(None, D.FLOAT64, False, Q.STALE))
                        selected = None
                        if conditioned:
                            selected = (scalar(bool(chosen[index]), D.BOOL) if chosen_valid[index]
                                        else scalar(None, D.BOOL, False, Q.MISSING))
                        moment = int(times[index])
                        return ((moment, value, int(deadlines[index]) if has[index] else None),
                                None if selected is None else (moment, selected, moment + 3), bool(updates[index]))
                    for index in range(count):
                        value, selected, updated = row(index)
                        histories[0].append(value, selected, actual_update=updated)
                    # 按列一侧分三批写入，批的交界处上一批的末点先留在内存再落盘。
                    for low, high in ((0, 1), (1, 9), (9, count)):
                        value, selected, updated = row(high - 1)
                        last = value + ((selected[1], selected[2]) if conditioned else (None, None))
                        if sampled:
                            last += (updated,)
                        part = slice(low, high)
                        histories[1].append_columns(
                            times[part], (valid[part], quality[part], values[part], has[part], deadlines[part]), last,
                            condition=(chosen_valid[part], chosen_quality[part], chosen[part] & chosen_valid[part],
                                       np.ones(high - low, dtype=bool), times[part] + 3) if conditioned else None,
                            updates=updates[part] if sampled else None)
                    for start, end in ((0, 1000), (5, 5), (17, 96), (100, 101), (225, 225), (226, 400)):
                        expected = tuple(histories[0].rows(start, end))
                        self.assertEqual(tuple(histories[1].rows(start, end)), expected)
                        for history in histories:
                            got = []
                            for moments, value, selected, last in history.column_blocks(start, end, limit=4):
                                for index in range(len(moments)):
                                    got.append((int(moments[index]), bool(value[0][index]), int(value[1][index]),
                                                float(value[2][index]), bool(value[3][index]),
                                                int(value[4][index]) if value[3][index] else None)
                                               + (() if selected is None else (
                                                   bool(selected[0][index]), int(selected[1][index]),
                                                   bool(selected[2][index]), int(selected[4][index]))))
                                self.assertEqual(last[0], int(moments[-1]))
                            wanted = [(point[0], point[1].valid, int(point[1].quality),
                                       point[1].value if point[1].valid else 0.0, point[2] is not None, point[2])
                                      + (() if not conditioned else (
                                          point[3].valid, int(point[3].quality),
                                          bool(point[3].value) if point[3].valid else False, point[4]))
                                      for point in expected]
                            self.assertEqual(got, wanted)
                    for history in histories:
                        history.close()
                    # 暂存文件的记账两种写法相同；内存费用关闭后归零。
                    self.assertEqual(budgets[0].spool_bytes, budgets[1].spool_bytes)
                    self.assertEqual((budgets[0].ram_bytes, budgets[1].ram_bytes), (0, 0))


if __name__ == '__main__':
    unittest.main()
