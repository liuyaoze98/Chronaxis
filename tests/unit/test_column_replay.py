"""PERF-COL-01/D3、D4：按列驱动“逐点重放”的规则形态与序列，结果与原逐组循环完全相同。

逐点重放是指：规则原来的时间线对象和检测器照原循环的次序逐组推进，只是条件的取值取自整批算好的数组。
走这条路的是不能整批推进的规则——防抖、迟滞（含阈值预设的报警时长）、开始结束、window_delta、
按固定间隔或DBC周期推进、声明了分析范围——以及带序列的计划（含指令预设）。

做法与test_column_rules相同：同一份配置在同一份代码上各跑一次（按列驱动与原逐组循环），比较完整的事件行、
序列行、片段行、计算行、选中行、汇总行（都含写出序号）、运行概况、各规则的检测器收到的条件点、
写入事件历史的点和读取结束时的状态。输入沿用test_column_session的两报文合成DBC与小型ASC、BLF文件；
不做性能计时。
PERF-COL-01/D8起，重放不把“条件点与上一个完全相同”的时间组交给规则。rules.compare因此对每份重放的计划
再跑第三次（默认方式）并核对结果相同、被略过的都是重复的条件点；本文件另有一组长时间不变的输入
（steady_files）专门让这种略过大量发生，QuietGroupTests对着手算结果核对“跳到哪一组”的两张表。
"""
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis.execution import column_session as module
from chronaxis.results.spool import ResultSpool

import test_column_rules as rules
import test_column_types as types
from test_column_rules import EVENT_CALCULATIONS, SESSION_CALCULATIONS, duration_rule
from test_column_session import aux, ordered, power

# 事件范围内按时间累计的几项与样本类的几项。
TIMED = tuple(item for item in EVENT_CALCULATIONS
              if item['operation'] in ('integral', 'duration', 'time_weighted_mean', 'min_time'))
SAMPLED = tuple(item for item in EVENT_CALCULATIONS if item['operation'].startswith('sample_'))


def steady_frames(dips=(), shift=0.0):
    """一串长时间不变的合成报文：电流和温度各自在一个取值上停留几秒，只有几次变化。

    参数: dips为温度另外降到-10的时刻（秒，0.1的整数倍），每处连续两帧；shift为温度报文整体推后的秒数
        （不为0时温度报文与电流报文不在同一时刻，时间组里就有“只含温度报文”的组）。
    返回: tuple[(秒, 报文ID, 字节)]，已按时间排好。异常: 无。
    电流（每0.05秒一帧）：0—4秒为3，4—9秒为12，9.0与9.05秒两帧回到3，9.1—14秒为12，
    14—16秒没有报文，16—20秒为3。温度（每0.1秒一帧，到20.2秒）：一直是20，只有11.0—11.2秒三帧
    和dips给出的各处为-10。
    """
    low = {110, 111, 112} | {round(moment * 10) + offset for moment in dips for offset in (0, 1)}
    return ordered(power(0.0, 80, step=0.05, current=3), power(4.0, 100, step=0.05, current=12),
                   power(9.0, 2, step=0.05, current=3), power(9.1, 98, step=0.05, current=12),
                   power(16.0, 80, step=0.05, current=3),
                   *(aux(shift + index / 10, 1, temp=60 if index in low else 120) for index in range(203)))


class ColumnReplayTests(unittest.TestCase):
    """各种规则形态与序列：按列驱动（逐点重放）与逐组循环的全部结果行及其先后相同。"""

    def setUp(self):
        """参数无；复用规则对照测试的文件生成、运行与比较方法。"""
        self.rules = rules.ColumnRuleTests('test_duration_rule_matches_group_loop')
        self.rules.setUp()
        self.addCleanup(self.rules.doCleanups)

    def files(self, kind='asc'):
        """一份两种报文交错、带有效期缺口的输入。参数: kind为asc或blf。返回: 路径项list。异常: 写入错误。"""
        return [self.rules.base.h.source_file(kind, self.rules.base.rich_frames())]

    def plan(self, files, named_rules, *, events=None, session=SESSION_CALCULATIONS[:2], extra=None, **options):
        """生成一份配置。

        参数: files为路径项；named_rules为{规则名: 规则声明}；events为{规则名: 事件范围计算项序列}，
            省略时第一条规则带两项按时间累计的计算与两项样本类计算；session为会话级计算项；
            extra为并入配置顶层的其他声明（sequences、windows、aggregations、presets、intervals等）；
            options传给会话级对照测试的config（backend、ttl、batch_rows、domain、mode等）。
        返回: dict公开配置。异常: 无。
        """
        names = list(named_rules)
        raw = self.rules.base.config(files, calculations=(), **options)
        raw['rules'] = [dict(named_rules[name], name=name) for name in names]
        if events is None:
            events = {names[0]: TIMED[:2] + SAMPLED[:2]} if names else {}
        raw['calculations'] = [dict(item, name=name + '_' + item['name'], scope=dict(rule=name))
                               for name, items in events.items() for item in items]
        raw['calculations'] += [dict(item, scope='session') for item in session]
        raw.update(extra or {})
        return raw

    def check(self, raw, *, events=True):
        """两条路径完全相同且按列驱动确实推进了规则。

        参数: raw为公开配置；events为True时另要求确实有事件。返回: 按列驱动一侧的结果dict。异常: 断言失败。
        """
        found = self.rules.compare(raw)
        if events:
            self.assertTrue(found['events'])
        return found

    def test_debounce(self):
        """防抖：进入与退出延时的各种组合（含0、短于和长于条件的翻转间隔）、有效期缺口、小批量。"""
        cases = (('0.3s', '0.2s', 'reference', None, '1s'), ('0s', '0.5s', 'numpy', 5, '1s'),
                 ('1s', '0s', 'reference', 3, '0.3s'), ('0.7s', '0.7s', 'numpy', None, '0.3s'),
                 ('0.125s', '0.125s', 'reference', 7, '100s'))
        for enter, leave, backend, batch, ttl in cases:
            with self.subTest(enter=enter, leave=leave, backend=backend, batch=batch, ttl=ttl):
                rule = dict(rule_type='debounce', condition='current > 5', enter_delay=enter, exit_delay=leave)
                self.check(self.plan(self.files(), dict(active=rule), backend=backend, batch_rows=batch, ttl=ttl))

    def test_hysteresis(self):
        """迟滞：进入与退出各一个条件（同一信号的两个门槛，或两种报文上的两个信号），带或不带延时。"""
        cases = ((dict(enter_condition='current > 10', exit_condition='current < 5'), 'reference', None, '1s'),
                 (dict(enter_condition='current > 10', exit_condition='current < 5', enter_delay='0.3s',
                       exit_delay='0.2s'), 'numpy', 4, '1s'),
                 (dict(enter_condition='temp > 15 and current > 5', exit_condition='current < 5', exit_delay='0.4s'),
                  'reference', 6, '0.3s'),
                 (dict(enter_condition='current > 10 and temp > 5', exit_condition='current < 5 or temp < 0',
                       enter_delay='0.2s'), 'numpy', None, '0.6s'))
        for fields, backend, batch, ttl in cases:
            with self.subTest(fields=fields, backend=backend, batch=batch, ttl=ttl):
                self.check(self.plan(self.files(), dict(active=dict(fields, rule_type='hysteresis')),
                                     backend=backend, batch_rows=batch, ttl=ttl))

    def test_start_end(self):
        """开始结束：开始条件与结束条件在不同报文上，带或不带超时，首个状态是否算开始。"""
        cases = ((dict(start_condition='current > 10', end_condition='temp > 15'), 'reference', None, '1s'),
                 (dict(start_condition='current > 10', end_condition='temp > 15', timeout='0.5s'), 'numpy', 5, '1s'),
                 (dict(start_condition='temp > 15', end_condition='current > 10', emit_initial=False), 'reference', 3,
                  '0.4s'),
                 (dict(start_condition='current > 5', end_condition='current < 5', timeout='2s'), 'numpy', None,
                  '0.3s'))
        for fields, backend, batch, ttl in cases:
            with self.subTest(fields=fields, backend=backend, batch=batch, ttl=ttl):
                self.check(self.plan(self.files(), dict(active=dict(fields, rule_type='start_end')),
                                     backend=backend, batch_rows=batch, ttl=ttl))

    def test_window_delta(self):
        """window_delta：上升、下降、任意方向，单调与否，只触发一次或每次进入都触发，首个状态是否触发。"""
        cases = ((dict(signal='current', window='1s', direction='rise', threshold=5), 'reference', None, '1s'),
                 (dict(signal='current', window='1.5s', direction='fall', threshold=5), 'numpy', 5, '1s'),
                 (dict(signal='current', window='1.5s', direction='fall', threshold=5, monotonic=True), 'numpy', 6,
                  '1s'),
                 (dict(signal='temp', window='2s', direction='any', threshold=15, retrigger='once'), 'reference', 4,
                  '1s'),
                 (dict(signal='current * 2', window='0.5s', direction='rise', threshold=10, emit_initial=True),
                  'numpy', None, '0.3s'))
        for fields, backend, batch, ttl in cases:
            with self.subTest(fields=fields, backend=backend, batch=batch, ttl=ttl):
                # 要求单调的那一组在这份输入上没有事件，只比较两条路径相同。
                self.check(self.plan(self.files(), dict(active=dict(fields, rule_type='window_delta')),
                                     backend=backend, batch_rows=batch, ttl=ttl),
                           events=not fields.get('monotonic'))

    def test_declared_domain(self):
        """声明了分析范围：范围两端落在数据中间、落在缺口里、超出数据，各种规则形态。"""
        forms = (duration_rule('current > 5', '0.3s'), dict(rule_type='rising_edge', condition='temp > 15'),
                 dict(rule_type='debounce', condition='current > 5', enter_delay='0.2s', exit_delay='0.2s'))
        domains = (dict(start='1s', end='11s'), dict(start='6.5s', end='12.3s'), dict(start='0s', end='30s'),
                   dict(start='2.5s', end='7s'))
        index = 0
        for rule in forms:
            for domain in domains:
                backend, batch = (('reference', None), ('numpy', 5), ('reference', 3))[index % 3]
                index += 1
                with self.subTest(rule=rule['rule_type'], domain=domain, backend=backend, batch=batch):
                    self.check(self.plan(self.files(), dict(active=rule), backend=backend, batch_rows=batch,
                                         domain=domain), events=False)

    def test_rules_advanced_by_fixed_or_dbc_interval(self):
        """规则按固定间隔或DBC周期推进（以电流报文为驱动）：持续条件、防抖、window_delta、上升沿。"""
        forms = (duration_rule('current > 5', '0.3s'), duration_rule('temp > 15', '0.25s', origin='confirmed'),
                 dict(rule_type='debounce', condition='current > 5', enter_delay='0.25s', exit_delay='0.125s'),
                 dict(rule_type='window_delta', signal='current', window='1s', direction='rise', threshold=5),
                 dict(rule_type='rising_edge', condition='temp > 15'))
        index = 0
        for rule in forms:
            for mode in ('fixed', 'dbc'):
                backend, batch = (('reference', None), ('numpy', 5))[index % 2]
                index += 1
                with self.subTest(rule=rule['rule_type'], mode=mode, backend=backend, batch=batch):
                    # 事件时长或窗口按固定间隔推进时仍走原循环，所以这里的事件范围计算都带表达式。
                    self.check(self.plan(self.files(), dict(active=rule), backend=backend, batch_rows=batch,
                                         mode=mode), events=False)

    def test_first_group_at_time_zero_without_the_driver_signal(self):
        """输入从0时刻开始，而作驱动的电流报文稍后才出现：0时刻那一组不算驱动信号的更新。

        “从未观测”的信号在最近更新表里时间记作0。若不看它是否观测过，0时刻的组会被当成驱动信号的一次更新，
        按固定间隔或DBC周期推进的规则就会早推进一步，window_delta也会多记一个驱动点。
        """
        frames = ordered(aux(0.0, 40, temp=100, wave=3), power(0.35, 60, current=3, wave=5))
        files = [self.rules.base.h.source_file('asc', frames)]
        forms = (duration_rule('temp > 15', '0.25s', origin='confirmed'),
                 dict(rule_type='debounce', condition='temp > 15', enter_delay='0.25s', exit_delay='0.125s'),
                 dict(rule_type='window_delta', signal='current', window='1s', direction='rise', threshold=5),
                 dict(rule_type='rising_edge', condition='temp > 15'))
        index = 0
        for rule in forms:
            for mode in ('fixed', 'dbc', 'actual'):
                backend, batch = (('reference', None), ('numpy', 5))[index % 2]
                index += 1
                with self.subTest(rule=rule['rule_type'], mode=mode, backend=backend, batch=batch):
                    found = self.check(self.plan(files, dict(active=rule), backend=backend, batch_rows=batch,
                                                 mode=mode), events=False)
                    self.assertTrue(found['events'])

    def test_sequences(self):
        """序列：两条边沿规则配对，最短与最长间隔、等待上限、按固定间隔推进；规则另带事件范围计算。"""
        named = dict(asked=dict(rule_type='rising_edge', condition='current > 10'),
                     answered=dict(rule_type='rising_edge', condition='temp > 15'))
        cases = ((dict(max_delay='2s'), 'reference', None, 'actual'),
                 (dict(max_delay='0.5s', min_delay='0.1s'), 'numpy', 5, 'actual'),
                 (dict(max_delay='3s', max_pending=4), 'reference', 3, 'actual'),
                 (dict(max_delay='1s'), 'numpy', None, 'fixed'), (dict(max_delay='1s'), 'reference', 6, 'dbc'))
        for fields, backend, batch, mode in cases:
            with self.subTest(fields=fields, backend=backend, batch=batch, mode=mode):
                extra = dict(sequences=[dict(fields, name='pair', start='asked', response='answered')])
                found = self.check(self.plan(
                    self.files(), named, events=dict(asked=TIMED[:2], answered=SAMPLED[:2]), extra=extra,
                    backend=backend, batch_rows=batch, mode=mode))
                self.assertTrue(found['sequences'])

    def test_threshold_preset_with_alarm_duration(self):
        """阈值预设（迟滞加报警时长）：实际间隔、固定间隔、DBC周期下都按列驱动。

        按固定间隔或DBC周期累计时，规则要登记每一条驱动报文的到达（PERF-COL-01/D10）：重放在每组的
        组前推进之后做这一步，报警时长累计器收到的调用（状态与驱动时刻，含先后）与逐组循环相同。
        更多情形见test_column_paced。"""
        threshold = dict(name='hot', preset_type='threshold_excursion', role_bindings=dict(signal='current'),
                         parameters=dict(enter_threshold=10, exit_threshold=5, enter_delay='0.2s',
                                         exit_delay='0.2s', unit='A'))
        for backend, batch in (('reference', None), ('numpy', 5), ('reference', 3)):
            with self.subTest(backend=backend, batch=batch):
                found = self.check(self.plan(self.files(), {}, session=(), extra=dict(presets=[threshold]),
                                             backend=backend, batch_rows=batch))
                self.assertTrue(any(call[0] == 'RecordAlarmDuration.consume' for call in found['calls']))
        for mode, backend, batch in (('fixed', 'reference', None), ('dbc', 'numpy', 5), ('fixed', 'numpy', 3)):
            with self.subTest(mode=mode, backend=backend, batch=batch):
                found = self.check(self.plan(self.files(), {}, session=(), extra=dict(presets=[threshold]),
                                             mode=mode, backend=backend, batch_rows=batch))
                self.assertIsNone(self.rules.reason)
                self.assertTrue(any(call[0] == 'RecordAlarmDuration.driver' for call in found['calls']))

    def test_command_preset_with_pairing(self):
        """指令预设（请求、响应两条规则加序列）：两条路径相同。

        预设要求两个角色是无单位的布尔信号，所以借用test_column_types带状态报文的DBC：
        “就绪”作请求、“故障”作响应。
        """
        helper = types.ColumnTypeTests('test_files_and_formats')
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        command = dict(name='ask', preset_type='command_response',
                       role_bindings=dict(request='ready', response='fault'), parameters=dict(max_delay='2s'))
        files = [helper.source(helper.frames())]
        for backend, batch in (('reference', None), ('numpy', 5)):
            with self.subTest(backend=backend, batch=batch):
                raw = helper.config(files, backend=backend, batch_rows=batch)
                raw['presets'] = [command]
                found = helper.rules.compare(raw)
                self.assertTrue(found['sequences'])
                self.assertTrue(any(call[0] == 'RecordSequences.observe' for call in found['calls']))

    def test_replay_on_typed_signals(self):
        """整数、枚举、布尔信号上的重放：条件是状态比较的防抖与迟滞；window_delta看整数信号的变化
        （它的取值不是浮点数，逐组带的是求值核给出的取值对象）。"""
        helper = types.ColumnTypeTests('test_files_and_formats')
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        files = [helper.source(helper.frames())]
        forms = (dict(rule_type='debounce', condition='ready and mode == "charging"', enter_delay='0.3s',
                      exit_delay='0.2s'),
                 dict(rule_type='hysteresis', enter_condition='count > 5', exit_condition='count < 3',
                      exit_delay='0.2s'),
                 dict(rule_type='window_delta', signal='count', window='1s', direction='any', threshold=3),
                 dict(rule_type='window_delta', signal='steps', window='2s', direction='rise', threshold=1,
                      emit_initial=True),
                 dict(rule_type='start_end', start_condition='mode == "charging"', end_condition='fault'))
        for index, rule in enumerate(forms):
            backend, batch = (('reference', None), ('numpy', 5), ('reference', 4))[index % 3]
            with self.subTest(rule=rule, backend=backend, batch=batch):
                raw = helper.config(files, rule=rule, events=types.TYPED_CALCULATIONS[:6],
                                    session=types.TYPED_CALCULATIONS[:3], backend=backend, batch_rows=batch)
                found = helper.rules.compare(raw)
                self.assertTrue(found['events'])

    def test_mixed_rule_forms_with_windows_aggregations_and_sparse_drivers(self):
        """几种规则形态混在一起，带序列、窗口、汇总，部分事件指标等稀疏的驱动报文：全部行及其先后相同。"""
        files = [self.rules.source(ordered(aux(0.0, 90, step=0.1, temp=60, wave=2),
                                           power(0.05, 14, step=0.7, current=3, wave=2),
                                           aux(0.02, 30, step=0.3, level=200)))]
        named = dict(warm=duration_rule('temp > 0'),
                     settled=dict(rule_type='debounce', condition='temp > 0', enter_delay='0.15s', exit_delay='0.05s'),
                     high=dict(rule_type='rising_edge', condition='current > 5'),
                     cold=dict(rule_type='falling_edge', condition='temp > 0'),
                     swing=dict(rule_type='hysteresis', enter_condition='current > 10', exit_condition='current < 5'))
        extra = dict(
            sequences=[dict(name='pair', start='high', response='cold', max_delay='1s')],
            windows=[dict(name='around', rule='settled', anchor='activity', pre='0.1s', post='0.2s',
                          merge='overlap')],
            aggregations=[dict(name='warm_total', source=dict(calculation='warm_energy'), field='value',
                               operation='sum', group_by=['session_id'])])
        choice = dict(mode='fixed', driver='current', value='0.7s')
        span = dict(name='span', operation='duration', condition='True')
        for backend, batch in (('reference', None), ('numpy', 6), ('reference', 4)):
            with self.subTest(backend=backend, batch=batch):
                raw = self.plan(files, named, events=dict(warm=TIMED, settled=(span,) + TIMED[:2],
                                                           swing=SAMPLED[:2]),
                                extra=extra, backend=backend, batch_rows=batch, ttl='5s')
                raw['calculations'].append(dict(name='pieces', operation='segment_count', window='around',
                                                scope='session'))
                for item in raw['calculations']:
                    if item['name'].startswith('warm_'):
                        item['interval'] = dict(choice)
                found = self.check(raw)
                self.assertGreater(len({row.rule_id for row in found['events']}), 2)
                self.assertTrue(found['segments'])

    def test_blf_and_several_files(self):
        """BLF输入、多文件接续与多进程下的重放：两条路径相同。"""
        rule = dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s', exit_delay='0.2s')
        self.check(self.plan(self.files('blf'), dict(active=rule), backend='numpy'))
        frames = self.rules.base.rich_frames()
        middle = len(frames) // 2
        split = [self.rules.source(frames[:middle]), self.rules.source(frames[middle:])]
        self.check(self.plan(split, dict(active=rule), merge='concatenate', processes=2))

    def test_errors_raised_inside_replay_are_the_same(self):
        """重放途中规则自己报错（迟滞的进入与退出条件同时成立）：两条路径报出同一句话，之后资源照常归还。"""
        rule = dict(rule_type='hysteresis', enter_condition='temp > 15', exit_condition='current < 5',
                    exit_delay='0.4s')
        for backend, batch in (('reference', None), ('numpy', 4)):
            with self.subTest(backend=backend, batch=batch):
                raw = self.plan(self.files(), dict(active=rule), backend=backend, batch_rows=batch, ttl='0.3s')
                message = self.rules.base.h.failure(raw)
                with patch.object(module, 'COLUMN_SESSION', False):
                    old = self.rules.base.h.failure(raw)
                self.assertEqual(message, old)
                self.assertIn('enter and exit conditions both hold at once', message)

    def test_failure_while_writing_event_results_keeps_original_error(self):
        """事件范围计算的结果写不进暂存（磁盘满）：两条路径报出同一个原始错误，不被收尾步骤的报错盖住。

        三种规则写法分别走逐点重放（防抖）、多条规则按原次序交付（两条持续条件）、单条规则整批推进。
        按列驱动在一批的收尾要把事件指标“已到达时刻”恢复成默认；这一步在事件指标已经失败之后也要能做，
        否则报出来的是“事件指标已关闭或失败”，用户看不到真正的原因。
        """
        original = ResultSpool.append
        steady = duration_rule('current > 5', '0.3s')
        shapes = (dict(active=dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s',
                                   exit_delay='0.2s')),
                  dict(active=steady, cool=duration_rule('temp < 15', '0.3s')),
                  dict(active=steady))
        for named in shapes:
            for backend, batch in (('reference', None), ('numpy', 4)):
                with self.subTest(rules=tuple(named), backend=backend, batch=batch):
                    raw = self.plan(self.files(), named, backend=backend, batch_rows=batch)
                    texts = []
                    for columns in (True, False):
                        seen = []

                        def append(spool, row, seen=seen):
                            """第一行事件范围计算结果写入后报磁盘满。参数: 同原方法。返回: 原返回值。异常: OSError。"""
                            value = original(spool, row)
                            if type(row).__name__ == 'SummaryCalculationRow' and row.scope == 'event' and not seen:
                                seen.append(row.sequence)
                                raise OSError(28, 'event result disk full')
                            return value
                        with patch.object(ResultSpool, 'append', new=append),                                 patch.object(module, 'COLUMN_SESSION', columns):
                            texts.append(self.rules.base.h.failure(raw))
                        self.assertEqual(len(seen), 1)
                    self.assertEqual(texts[0], texts[1])
                    self.assertIn('event result disk full', texts[0])

    def steady_files(self, *, dips=(), shift=0.0):
        """把steady_frames的报文写成一份ASC输入。参数: 同steady_frames。返回: 路径项list。异常: 写入错误。"""
        return [self.rules.base.h.source_file('asc', steady_frames(dips, shift))]

    def test_values_that_expire_exactly_on_a_group(self):
        """有效期恰等于时间组的间隔：温度在没有温度报文的那一组上恰好到期——这一组的当前点仍有效、右侧已过期。

        温度每0.1秒一帧、有效期0.05秒，时间组每0.05秒一个。条件是“温度高于15或电流大于5”：
        电流为3时，条件在有温度报文的组上为真，在下一组（恰好到期）上当前点为真、右侧未知，如此交替，
        每0.1秒一段事件；电流升到12之后（4.0秒起）条件一直为真。4.0秒这一组的当前点与上一组相同（都是真），
        但上一组的右侧是未知——条件是在这一组上从未知回到真的，所以这一组不能略过，事件从4.0秒开始；
        之后长段不变的组照常略过。
        """
        files = self.steady_files()
        for rule, backend, batch in (
                (duration_rule('temp > 15 or current > 5'), 'reference', None),
                (dict(rule_type='debounce', condition='temp > 15 or current > 5', enter_delay='0s',
                      exit_delay='0s'), 'numpy', 16)):
            with self.subTest(rule=rule['rule_type'], backend=backend, batch=batch):
                found = self.check(self.plan(files, dict(active=rule), ttl='0.05s', backend=backend,
                                             batch_rows=batch, domain=dict(start='0s', end='19s')))
                starts = [row.start_ns for row in found['events']]
                self.assertIn(4_000_000_000, starts)
                self.assertGreater(len(starts), 50)
                self.assertGreater(self.rules.skipped, 100)

    def test_values_that_expire_between_groups_are_not_skipped(self):
        """有效期短于报文间隔：信号在两组之间过期、下一帧又恢复，各组上的取值看起来一直相同。

        温度每0.1秒一帧、有效期0.07秒：每帧之后0.07秒过期，再过0.03秒下一帧恢复为同一个值。时间组每0.05秒
        一个（电流报文），所以相邻几组上条件都是真，而两组之间有一小段未知。这样的组不能略过——
        过期的那一刻规则要补一个未知的条件点，恢复的那一组要照常取样。两条路径的事件（每0.1秒一段）相同。
        """
        files = self.steady_files()
        for rule, backend, batch in (
                (dict(rule_type='debounce', condition='temp > 15', enter_delay='0s', exit_delay='0s'),
                 'reference', None),
                (dict(rule_type='debounce', condition='temp > 15', enter_delay='0.02s', exit_delay='0s'), 'numpy', 9),
                (duration_rule('temp > 15 or current > 5'), 'reference', 16)):
            with self.subTest(rule=rule, backend=backend, batch=batch):
                found = self.check(self.plan(files, dict(active=rule), ttl='0.07s', backend=backend,
                                             batch_rows=batch, domain=dict(start='0s', end='19s')))
                self.assertGreater(len(found['events']), 20)

    def test_unknown_stretches_follow_actual_updates(self):
        """条件长时间未知，而“依赖是否真实更新”在各组之间交替：这样的组不算与上一组完全相同。

        条件是电压除以（电流减12）小于0：电流为3时为真，电流为12时除数为零、结果未知。温度报文推后0.025秒，
        时间组里就有不含电流报文的组——在这些组上条件的依赖没有更新。未知期间相邻两组的这个标志不同，
        规则照常收到每一组；电流为3的区间里条件一直为真，照常略过。
        """
        rule = dict(rule_type='debounce', condition='voltage / (current - 12) < 0', enter_delay='0.2s',
                    exit_delay='0.1s')
        for backend, batch in (('reference', None), ('numpy', 13)):
            with self.subTest(backend=backend, batch=batch):
                self.check(self.plan(self.steady_files(shift=0.025), dict(active=rule), backend=backend,
                                     batch_rows=batch))
                self.assertGreater(self.rules.skipped, 50)

    def test_timeout_events_keep_their_place_among_other_rules(self):
        """开始结束规则的最长等待在不变的区间里到期：超时事件仍在到期后的第一组写出，排在别的规则稍后的事件之前。

        “限时”规则在电流升过5时开始（4.0秒、9.1秒），结束条件一直不成立，3秒后超时（7.0秒、12.1秒）。
        另一条规则在温度降到0以下时触发（8.0秒、11.0秒）。7.0秒的超时事件要先于8.0秒的事件写出；
        如果重放越过检测器等待的截止继续略过，超时事件会拖到9.0秒电流变化时才写出，先后就变了。
        """
        named = dict(limited=dict(rule_type='start_end', start_condition='current > 5',
                                  end_condition='current > 200', timeout='3s'),
                     cold=dict(rule_type='rising_edge', condition='temp < 0'))
        for backend, batch in (('reference', None), ('numpy', 16)):
            with self.subTest(backend=backend, batch=batch):
                found = self.check(self.plan(self.steady_files(dips=(8.0,)), named,
                                             events=dict(limited=TIMED[:2], cold=SAMPLED[:2]), backend=backend,
                                             batch_rows=batch))
                # 按写出序号排列的事件行：7.0秒超时、8.0秒、11.0秒、12.1秒超时。
                order = [(row.rule_id, row.status, row.end_ns)
                         for row in sorted(found['events'], key=lambda row: row.sequence)]
                self.assertEqual(order, [('limited', 'timeout', 7_000_000_000), ('cold', 'point', None),
                                         ('cold', 'point', None), ('limited', 'timeout', 12_100_000_000)])
                self.assertGreater(self.rules.skipped, 200)

    def test_long_stretches_without_change(self):
        """条件长时间不变的输入：重放不把条件点不变的时间组交给规则，全部结果仍与逐组循环相同。

        各组针对的情形：进入、退出的等待在不变的区间里到期（截止恰在某一组上，或落在两组之间）；
        短于退出等待的回落；信号过期后长时间未知；迟滞、开始结束（带最长等待）；声明的分析范围两端
        落在不变的区间中间或恰在某一组上；持续条件的确认时刻落在不变的区间里。
        每组都要求确实略过了大量时间组（rules.compare另跑一次默认方式并核对被略过的都是重复的条件点）。
        """
        files = self.steady_files()
        debounce = dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s', exit_delay='0.2s')
        # 每组为(规则, 配置选项, 至少应略过的时间组数)。每批的第一组和最后一组不会被略过，
        # 所以读取批量很小的那一组略过得少一些。
        cases = (
            (debounce, dict(ttl='1s'), 100),
            (debounce, dict(ttl='100s', backend='numpy', batch_rows=7), 100),
            (dict(debounce, enter_delay='0.33s', exit_delay='0.07s'), dict(ttl='0.12s', batch_rows=16), 100),
            (dict(rule_type='hysteresis', enter_condition='current > 10', exit_condition='current < 5',
                  exit_delay='0.4s'), dict(backend='numpy', batch_rows=16), 100),
            (dict(rule_type='start_end', start_condition='current > 5', end_condition='temp < 0', timeout='3s'),
             dict(), 100),
            (debounce, dict(domain=dict(start='2.02s', end='12.52s'), batch_rows=5), 50),
            (duration_rule('current > 5', '0.33s'), dict(domain=dict(start='4s', end='13s'), backend='numpy'), 100),
            (dict(rule_type='rising_edge', condition='current > 5'),
             dict(domain=dict(start='1s', end='18.01s'), batch_rows=9), 100),
        )
        for rule, options, least in cases:
            with self.subTest(rule=rule, options=options):
                self.check(self.plan(files, dict(active=rule), **options))
                self.assertGreater(self.rules.skipped, least)

    def test_sequences_over_long_stretches(self):
        """序列在长时间不变的输入上：请求的等待在不变的区间里到期，或被之后的响应配上。

        请求是电流升过5（4.0秒与9.1秒），响应是温度降到0以下（11.0秒）。四组等待上限分别让：
        第一个请求在6.0秒超时（恰在某一组上）、第二个在11.0秒配上；两个请求都在两组之间的时刻超时；
        第一个请求配上而第二个因为最短间隔不够、一直等到16.6秒超时；第二个请求在截止的同一刻配上。
        这些时刻上两条规则的条件点都没有变化，结算由序列自己在请求到期的那一组补做。
        """
        named = dict(asked=dict(rule_type='rising_edge', condition='current > 5'),
                     answered=dict(rule_type='rising_edge', condition='temp < 0'))
        cases = ((dict(max_delay='2s'), 'reference', None), (dict(max_delay='0.33s'), 'numpy', 7),
                 (dict(max_delay='7.5s', min_delay='2s'), 'reference', 16),
                 (dict(max_delay='1.9s', max_pending=4), 'numpy', None))
        for fields, backend, batch in cases:
            with self.subTest(fields=fields, backend=backend, batch=batch):
                extra = dict(sequences=[dict(fields, name='pair', start='asked', response='answered')])
                found = self.check(self.plan(self.steady_files(), named,
                                             events=dict(asked=TIMED[:2], answered=SAMPLED[:2]), extra=extra,
                                             backend=backend, batch_rows=batch))
                self.assertEqual(len(found['sequences']), 2)
                self.assertGreater(self.rules.skipped, 100)

    def test_sequence_timeouts_keep_their_place_among_other_rows(self):
        """序列的请求在不变的区间里超时：超时的那一行仍在到期后的第一组写出，排在稍后写出的事件行之前。

        两组情形，请求都是电流在4.0秒升过5：
        - 等待上限2秒，6.0秒超时；另有一条不参与序列的“限时”规则在7.0秒写出超时事件，温度在8.0秒才变化。
          6.0到8.0秒之间两条参与序列的规则都没有新的条件点，超时行要由序列自己在6.0秒那一组补做，
          否则会拖到8.0秒、排到7.0秒的事件之后。
        - 等待上限0.05秒，4.05秒超时——正是请求规则开始被略过的第一组；温度在4.1秒降到0以下（一次响应，
          来得太晚）。超时行要先于这次响应的事件行写出。
        - 同上，但响应规则换成“电流小于5的上升沿”：它的条件与请求规则的条件都在4.0秒变化，所以两条参与序列的
          规则在4.05秒同时开始被略过，这一组上没有任何规则把点交给序列。另有一条不参与序列的规则在4.1秒
          （温度降到0以下）出事件，超时行要先于它写出。
        """
        asked = dict(rule_type='rising_edge', condition='current > 5')
        answered = dict(rule_type='rising_edge', condition='temp < 0')
        limited = dict(rule_type='start_end', start_condition='current > 5', end_condition='current > 200',
                       timeout='3s')
        cases = ((dict(asked=asked, answered=answered, limited=limited), (8.0,), '2s', 'limited', 6_000_000_000),
                 (dict(asked=asked, answered=answered), (4.1,), '0.05s', 'answered', 4_050_000_000),
                 (dict(asked=asked, answered=dict(rule_type='rising_edge', condition='current < 5'), cold=answered),
                  (4.1,), '0.05s', 'cold', 4_050_000_000))
        for named, dips, delay, later, decided in cases:
            for backend, batch in (('reference', None), ('numpy', 16)):
                with self.subTest(delay=delay, later=later, backend=backend, batch=batch):
                    extra = dict(sequences=[dict(name='pair', start='asked', response='answered', max_delay=delay)])
                    found = self.check(self.plan(self.steady_files(dips=dips), named,
                                                 events={later: SAMPLED[:2]}, extra=extra, backend=backend,
                                                 batch_rows=batch))
                    first = min(found['sequences'], key=lambda row: row.sequence)
                    self.assertEqual((first.status, first.decided_ns), ('no_response', decided))
                    # 超时行先于另一条规则的第一个事件行写出。
                    self.assertLess(first.sequence, min(row.sequence for row in found['events']
                                                        if row.rule_id == later))
                    self.assertGreater(self.rules.skipped, 200)

    def test_mixed_rules_over_long_stretches(self):
        """几种规则混在一起（其中window_delta每一组都要推进），带序列、窗口和汇总：各规则各自略过，结果相同。"""
        named = dict(warm=duration_rule('temp > 0'),
                     settled=dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s',
                                  exit_delay='0.2s'),
                     high=dict(rule_type='rising_edge', condition='current > 5'),
                     cold=dict(rule_type='rising_edge', condition='temp < 0'),
                     swing=dict(rule_type='hysteresis', enter_condition='current > 10', exit_condition='current < 5',
                                exit_delay='0.4s'),
                     drift=dict(rule_type='window_delta', signal='current', window='1s', direction='rise',
                                threshold=5))
        extra = dict(
            sequences=[dict(name='pair', start='high', response='cold', max_delay='7.5s', min_delay='2s')],
            windows=[dict(name='around', rule='settled', anchor='activity', pre='0.1s', post='0.2s',
                          merge='overlap')],
            aggregations=[dict(name='warm_total', source=dict(calculation='warm_energy'), field='value',
                               operation='sum', group_by=['session_id'])])
        for backend, batch in (('reference', None), ('numpy', 11)):
            with self.subTest(backend=backend, batch=batch):
                found = self.check(self.plan(self.steady_files(), named,
                                             events=dict(warm=TIMED, settled=TIMED[:2], swing=SAMPLED[:2]),
                                             extra=extra, backend=backend, batch_rows=batch))
                self.assertGreater(len({row.rule_id for row in found['events']}), 3)
                self.assertTrue(found['sequences'])
                self.assertGreater(self.rules.skipped, 500)

    def test_rules_that_need_every_group_are_never_skipped(self):
        """按固定间隔或DBC周期推进的规则、window_delta、按记录周期等待响应的序列：每一组都照常交给规则。"""
        files = self.steady_files()
        debounce = dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s', exit_delay='0.2s')
        drift = dict(rule_type='window_delta', signal='current', window='1s', direction='rise', threshold=5)
        pair = dict(sequences=[dict(name='pair', start='active', response='cold', max_delay='2s')])
        cold = dict(rule_type='rising_edge', condition='temp < 0')
        cases = ((dict(active=debounce), dict(mode='fixed')), (dict(active=debounce), dict(mode='dbc')),
                 (dict(active=drift), dict()),
                 (dict(active=dict(rule_type='rising_edge', condition='current > 5'), cold=cold),
                  dict(mode='fixed', extra=pair)))
        for named, options in cases:
            with self.subTest(rules=named, options=options):
                self.check(self.plan(files, named, events={'active': SAMPLED[:2]}, **options))
                self.assertEqual(self.rules.skipped, 0)

    def test_rule_condition_with_where_keeps_group_loop(self):
        """条件含where的规则不能整列求值，仍走原逐组循环并照常得出结果。"""
        rule = dict(rule_type='debounce', condition='where(current > 5, temp, level) > 6', enter_delay='0.2s')
        found = self.rules.compare(self.plan(self.files(), dict(active=rule)), used=False)
        self.assertEqual(self.rules.reason, 'rules')
        self.assertTrue(found['calculations'])


class ReplayProxyTests(unittest.TestCase):
    """重放时借给规则时间线的两个代理对象自身的约定。

    规则时间线目前只在时间组上问“有没有真实更新”和“驱动信号最近何时更新”，所以整份计划的对照测试
    看不出代理在别的时刻答错；这里直接查代理，保证它在任何时刻的回答都与被它代替的对象一致。
    """

    class Owner:
        """只带代理用到的几个字段的ColumnSession替身；现场求值的请求记在queries里。"""

        def __init__(self):
            """参数无。返回: None。异常: 无。"""
            self._replay_row, self._replay_latest, self.queries = -1, None, []

        def _replay_query(self, item, time_ns):
            """记下一次现场求值。参数: item为表达式条目；time_ns为时刻。返回: 标记元组。异常: 无。"""
            self.queries.append((item, time_ns))
            return 'query', time_ns

    def test_expression_answers_from_arrays_only_at_the_current_group_time(self):
        """整批算好的取值只用于当前组的时刻；其他时刻（两组之间、第一组之前）现场求值，且不算真实更新。"""
        owner = self.Owner()
        proxy = module._ReplayExpression(owner, 'item')
        proxy.load([100, 200], ['p0', 'p1'], ['r0', 'r1'], [None, 250], [True, True])
        # 本批第一组之前。
        self.assertEqual(proxy.evaluate_point_right(50), ('query', 50))
        self.assertFalse(proxy.actual_update_at(100))
        owner._replay_row = 0
        self.assertEqual(proxy.evaluate_point_right(100), ('p0', 'r0', None))
        self.assertTrue(proxy.actual_update_at(100))
        # 第0组之后、第1组之前的时刻（例如某个到期时刻）：不能拿第0组的数组作答。
        self.assertEqual(proxy.evaluate_point_right(150), ('query', 150))
        self.assertFalse(proxy.actual_update_at(150))
        owner._replay_row = 1
        self.assertEqual(proxy.evaluate_point_right(200), ('p1', 'r1', 250))
        self.assertTrue(proxy.actual_update_at(200))
        self.assertEqual(owner.queries, [('item', 50), ('item', 150)])

    def test_state_answers_none_until_the_signal_is_seen(self):
        """信号从未观测时答None（最近更新表里它的时间是占位的0，不能当成一次更新）；观测后答更新时间。"""
        owner = self.Owner()
        state = module._ReplayState(owner)
        owner._replay_latest = dict(current=(None, None, np.array([False, True, True]),
                                             np.array([0, 200, 200], dtype=np.int64)))
        self.assertIsNone(state.get('current'))
        owner._replay_row = 0
        self.assertIsNone(state.get('current'))
        owner._replay_row = 1
        self.assertEqual(state.get('current').time_ns, 200)
        owner._replay_row = 2
        self.assertEqual(state.get('current').time_ns, 200)


class QuietGroupTests(unittest.TestCase):
    """重放略过时间组用的两张“跳到哪里”的表：对着手算的结果核对。

    取值码：-1为真，-2为假，非负为未知的原因位。每个表达式一项：(点值码, 右侧值码, 依赖是否真实更新,
    是否恰在来源末端, 有没有右侧截止, 右侧截止)。
    """

    @staticmethod
    def part(point, right=None, actual=None, closing=(), has=(), deadline=None):
        """拼出一个表达式的六个数组。

        参数: point为各组的点值码；right省略时与point相同；actual省略时全为真；closing、has为取真的组下标；
            deadline为{组下标: 截止}。返回: 六个数组的tuple。异常: 无。
        """
        total = len(point)
        flags = lambda rows: np.isin(np.arange(total), list(rows))
        limits = np.full(total, np.iinfo(np.int64).max, dtype=np.int64)
        for row, moment in (deadline or {}).items():
            limits[row] = moment
        return (np.array(point, dtype=np.int64), np.array(point if right is None else right, dtype=np.int64),
                np.ones(total, dtype=bool) if actual is None else np.array(actual, dtype=bool),
                flags(closing), flags(has), limits)

    def test_limits(self):
        """从每一组起最远可以直接跳到第几组：不大于自己的下标表示这一组不能略过。"""
        limits = module.ColumnSession._quiet_limits
        times = np.arange(6, dtype=np.int64) * 10
        # 真真真假假假：第1组可跳到第2组（第2组是这一段的最后一个，照常交）；第4组可跳到第5组。
        # 第0组的上一个点在上一批，第3组取值变了，都不能略过。
        self.assertEqual(limits([self.part([-1, -1, -1, -2, -2, -2])], times), [-1, 2, 2, 2, 5, 5])
        # 第1组之后、第2组之前有依赖到期（截止15早于20）：第1组只能是跳到的终点，不能被略过。
        self.assertEqual(limits([self.part([-1, -1, -1, -2, -2, -2], has=(1,), deadline={1: 15})], times),
                         [-1, 1, 2, 2, 5, 5])
        # 截止恰在下一组上（20）不算两组之间。
        self.assertEqual(limits([self.part([-1, -1, -1, -2, -2, -2], has=(1,), deadline={1: 20})], times),
                         [-1, 2, 2, 2, 5, 5])
        # 当前点与右侧取值不同的组（第2组）不算相同，它后面那一组（点值与上一组不同）也不算。
        self.assertEqual(limits([self.part([-1, -1, -2, -1, -1, -1], right=[-1] * 6)], times), [-1, 1, 1, 2, 5, 5])
        # 未知（原因位2）：依赖是否真实更新与上一组不同的组不算相同；取值已知时不看这个标志。
        self.assertEqual(limits([self.part([2, 2, 2, 2, 2, 2], actual=[1, 1, 0, 0, 0, 1])], times),
                         [-1, 1, 1, 4, 4, 4])
        self.assertEqual(limits([self.part([-2] * 6, actual=[1, 1, 0, 0, 0, 1])], times), [-1, 5, 5, 5, 5, 5])
        # 原因不同的未知不算相同。
        self.assertEqual(limits([self.part([2, 2, 3, 3, 3, 3])], times), [-1, 1, 1, 5, 5, 5])
        # 恰在来源末端的组及其后一组不算相同。
        self.assertEqual(limits([self.part([-1] * 6, closing=(3,))], times), [-1, 2, 2, 2, 3, 5])
        # 当前点与右侧取值一直不同（点为假、右侧为真）：每一组都不算相同。
        self.assertEqual(limits([self.part([-2] * 4, right=[-1] * 4)], times[:4]), [-1, 0, 1, 2])
        # 第1组的当前点与右侧不同；第2组的当前点与上一组相同、右侧与上一组不同：仍不算相同。
        self.assertEqual(limits([self.part([-1, -2, -2], right=[-1, -1, -2])], times[:3]), [-1, 0, 1])
        # 两个表达式（迟滞的进入与退出条件）：都不变才算相同。
        self.assertEqual(limits([self.part([-1, -1, -1, -1, -1, -1]), self.part([-2, -2, -2, -1, -1, -1])], times),
                         [-1, 2, 2, 2, 5, 5])

    def test_reach(self):
        """跳到的那一组要早于检测器等待的截止，并且不越过规则的范围终点。"""

        class Owner:
            """只回答quiet_deadline的规则时间线替身。"""

            def __init__(self, answer):
                """参数: answer为quiet_deadline的返回值。返回: None。异常: 无。"""
                self.answer = answer

            def quiet_deadline(self):
                """参数: 无。返回: 构造时给的(能否略过, 截止, 范围终点)。异常: 无。"""
                return self.answer
        reach = module.ColumnSession._quiet_reach
        times = [0, 10, 20, 30, 40, 50]
        # 规则不能略过（已有待交的点、已结束等）：留在当前组。
        self.assertEqual(reach(Owner((False, None, None)), 5, times, 1), 1)
        # 没有等待中的截止，范围终点在后面：跳到表里给的上限。
        self.assertEqual(reach(Owner((True, None, 1000)), 5, times, 1), 5)
        # 截止35在第3、4组之间：跳到第3组，第4组的before_group再处理截止。
        self.assertEqual(reach(Owner((True, 35, 1000)), 5, times, 1), 3)
        # 截止恰在第3组上：只能跳到第2组。
        self.assertEqual(reach(Owner((True, 30, 1000)), 5, times, 1), 2)
        # 截止在下一组之前：不能略过。
        self.assertEqual(reach(Owner((True, 15, 1000)), 5, times, 1), 1)
        self.assertEqual(reach(Owner((True, 10, 1000)), 5, times, 1), 1)
        # 范围终点25在第2、3组之间：跳到第2组，第3组的before_group负责收尾。
        self.assertEqual(reach(Owner((True, None, 25)), 5, times, 1), 2)
        # 范围终点恰在第3组上：跳到第3组，由它照常取样收尾。
        self.assertEqual(reach(Owner((True, None, 30)), 5, times, 1), 3)
        # 截止与范围终点同时存在时取较早的一个。
        self.assertEqual(reach(Owner((True, 45, 25)), 5, times, 1), 2)
        self.assertEqual(reach(Owner((True, 25, 45)), 5, times, 1), 2)


if __name__ == '__main__':
    unittest.main()
