"""PERF-COL-01/D2、D4：带窗口、不带条件的事件时长、汇总和多条规则的计划按列驱动，结果与原逐组循环完全相同。

做法与test_column_rules相同：同一份配置在同一份代码上各跑一次（按列驱动与原逐组循环），比较完整的事件行、
片段行、计算行、选中行、汇总行（都含写出序号，所以各种行之间的先后次序也在比较之内）、运行概况、
交给检测器的条件点、写入事件历史的点和读取结束时的状态。

这些计划的共同点是“事件出现之后还有别的东西要处理”：
- 不带条件的事件时长：事件一出现就算出它的时长并写一行；
- 窗口：读取结束后由全部事件生成片段，片段范围的计算再查事件历史；
- 汇总：每写出一行结果就累计一次，最后写汇总行；
- 多条规则：各规则的事件行与各自的指标行交错写出。逐组处理时，一个事件在“晚于它触发时刻的第一组”
  交付，同组内按规则先后；事件指标要等右端有驱动点才写出。按列驱动须重放同样的先后。
输入沿用test_column_session的两报文合成DBC与小型ASC文件；不做性能计时。
"""
import unittest

import test_column_rules as rules
import test_column_types as types
from test_column_rules import EVENT_CALCULATIONS, duration_rule
from test_column_session import aux, ordered, power

# 事件范围内按时间累计的几项与样本类的几项。
TIMED = tuple(item for item in EVENT_CALCULATIONS
              if item['operation'] in ('integral', 'duration', 'time_weighted_mean', 'min_time'))
SAMPLED = tuple(item for item in EVENT_CALCULATIONS if item['operation'].startswith('sample_'))


class ColumnConsumerTests(unittest.TestCase):
    """窗口、事件时长、汇总、多条规则：按列驱动与逐组循环的全部结果行及其先后相同。"""

    def setUp(self):
        """参数无；复用规则对照测试的文件生成、运行与比较方法。"""
        self.rules = rules.ColumnRuleTests('test_duration_rule_matches_group_loop')
        self.rules.setUp()
        self.addCleanup(self.rules.doCleanups)

    def files(self):
        """一份两种报文交错、带有效期缺口的输入。参数: 无。返回: 路径项list。异常: 写入错误。"""
        return [self.rules.source(self.rules.base.rich_frames())]

    def plan(self, files, named_rules, *, events=(), session=(), windows=(), segments=(), aggregations=(),
             backend='reference', **options):
        """生成一份多规则配置。

        参数: files为路径项；named_rules为{规则名: 规则声明}，第一条是主规则；
            events为{规则名: 该规则事件范围的计算项序列}（计算项名称前加规则名）；session为会话级计算项；
            windows为窗口声明序列；segments为{窗口名: 片段范围的计算项序列}；aggregations为汇总声明序列；
            backend为计算后端；options传给会话级对照测试的config（ttl、batch_rows等）。
        返回: dict公开配置。异常: 无。
        """
        names = list(named_rules)
        raw = self.rules.config(files, named_rules[names[0]], events=(), session=session, backend=backend,
                                more_rules=[dict(named_rules[name], name=name) for name in names[1:]], **options)
        raw['rules'][0]['name'] = names[0]
        for name, items in dict(events).items():
            raw['calculations'] += [dict(item, name=name + '_' + item['name'], scope=dict(rule=name))
                                    for item in items]
        for name, items in dict(segments).items():
            raw['calculations'] += [dict(item, name=name + '_' + item['name'], scope=dict(window=name))
                                    for item in items]
        if windows:
            raw['windows'] = [dict(item) for item in windows]
        if aggregations:
            raw['aggregations'] = [dict(item) for item in aggregations]
        return raw

    def test_event_durations_without_condition(self):
        """不带条件的事件时长与其他事件指标混用：每个事件的各行及其先后相同。"""
        span = dict(name='span', operation='duration', condition='True')
        for rule, backend, ttl in ((duration_rule('current > 5'), 'reference', '1s'),
                                   (duration_rule('current > 5 and temp < 30', '0.2s', origin='confirmed'), 'numpy',
                                    '0.3s'),
                                   (dict(rule_type='rising_edge', condition='temp < 30'), 'reference', '1s')):
            with self.subTest(rule=rule, backend=backend):
                found = self.rules.compare(self.plan(
                    self.files(), dict(active=rule), events=dict(active=(span,) + TIMED[:2] + SAMPLED[:2]),
                    session=rules.SESSION_CALCULATIONS, backend=backend, ttl=ttl))
                self.assertTrue(any(row.calculation_id == 'active_span' for row in found['calculations']))

    def test_windows_and_segment_calculations(self):
        """窗口与片段范围的计算：活动窗口带前后延伸与各种合并方式，点事件窗口；片段行与指标行相同。"""
        activity = duration_rule('current > 5')
        cases = (
            (activity, dict(name='around', rule='active', anchor='activity', pre='0.2s', post='0.3s',
                            merge='overlap_and_adjacent'), 'reference'),
            (activity, dict(name='around', rule='active', anchor='activity', merge='exit_delay', exit_delay='1.5s'),
             'numpy'),
            (activity, dict(name='around', rule='active', anchor='activity', pre='0.1s', post='0.1s', merge='none'),
             'numpy'),
            (dict(rule_type='rising_edge', condition='temp < 30'),
             dict(name='around', rule='active', anchor='point', pre='0.3s', post='0.6s', merge='overlap'),
             'reference'))
        for rule, window, backend in cases:
            with self.subTest(window=window, backend=backend):
                found = self.rules.compare(self.plan(
                    self.files(), dict(active=rule), events=dict(active=TIMED[:2]), windows=(window,),
                    segments=dict(around=TIMED[:3] + SAMPLED[:2]),
                    session=(dict(name='pieces', operation='segment_count', window='around'),), backend=backend))
                self.assertTrue(found['segments'])

    def test_aggregations_over_event_results(self):
        """汇总在事件指标行上再统计：汇总行相同。"""
        aggregations = (
            dict(name='energy_median', source=dict(calculation='active_energy'), field='value', operation='median',
                 group_by=['session_id']),
            dict(name='energy_total', source=dict(calculation='active_energy'), field='value', operation='sum',
                 group_by=['session_id']),
            dict(name='mean_p90', source=dict(calculation='active_mean_power'), field='value', operation='quantile',
                 q=0.9, group_by=['session_id']))
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                found = self.rules.compare(self.plan(
                    self.files(), dict(active=duration_rule('current > 5')), events=dict(active=TIMED),
                    session=rules.SESSION_CALCULATIONS[:2], aggregations=aggregations, backend=backend))
                self.assertEqual(len(found['aggregations']), 3)

    def test_several_rules_write_rows_in_the_same_order(self):
        """三条规则各带事件指标：不同规则的事件行与指标行交错写出，先后与逐组循环相同。

        三条规则的条件分别看电流、温度和两者的组合，事件此起彼伏；读取批量取小值，使同一批里只有部分
        规则有事件、事件的指标要等到下一批才写出等情况都出现。
        """
        named = dict(high=duration_rule('current > 5'),
                     cool=dict(rule_type='rising_edge', condition='temp < 30', emit_initial=True),
                     both=duration_rule('current > 5 and temp < 30', '0.2s'),
                     drop=dict(rule_type='falling_edge', condition='voltage > 150'))
        span = dict(name='span', operation='duration', condition='True')
        for backend, batch, ttl in (('reference', None, '1s'), ('numpy', 5, '1s'), ('reference', 3, '0.3s'),
                                    ('numpy', None, '0.3s')):
            with self.subTest(backend=backend, batch=batch, ttl=ttl):
                found = self.rules.compare(self.plan(
                    self.files(), named,
                    events=dict(high=(span,) + TIMED[:2], cool=SAMPLED[:2], both=(span,) + TIMED[2:4]),
                    session=rules.SESSION_CALCULATIONS, backend=backend, batch_rows=batch, ttl=ttl))
                self.assertGreater(len({row.rule_id for row in found['events']}), 2)

    def test_several_rules_with_sparse_drivers_windows_and_aggregations(self):
        """多条规则，部分事件指标按固定间隔推进且驱动报文稀疏，同时有窗口和汇总：全部行及其先后相同。"""
        files = [self.rules.source(ordered(aux(0.0, 90, step=0.1, temp=60, wave=2),
                                           power(0.05, 8, step=1.2, current=3, wave=2),
                                           aux(0.02, 30, step=0.3, level=200)))]
        named = dict(warm=duration_rule('temp > 0'),
                     flip=dict(rule_type='rising_edge', condition='temp > 0'),
                     high=duration_rule('current > 5'))
        window = dict(name='around', rule='warm', anchor='activity', pre='0.1s', post='0.2s', merge='overlap')
        aggregations = (dict(name='warm_total', source=dict(calculation='warm_energy'), field='value',
                             operation='sum', group_by=['session_id']),)
        choice = dict(mode='fixed', driver='current', value='1.2s')
        for backend, batch in (('reference', None), ('numpy', 6)):
            with self.subTest(backend=backend, batch=batch):
                raw = self.plan(files, named, events=dict(warm=TIMED, flip=TIMED[:2], high=TIMED[:2]),
                                windows=(window,), segments=dict(around=SAMPLED[:2]), aggregations=aggregations,
                                backend=backend, batch_rows=batch, ttl='5s')
                for item in raw['calculations']:
                    if item['name'].startswith(('warm_', 'flip_')):
                        item['interval'] = dict(choice)
                found = self.rules.compare(raw)
                self.assertGreater(len({row.rule_id for row in found['events']}), 1)
                self.assertTrue(found['segments'])

    def test_event_calculations_wait_for_two_different_drivers(self):
        """同一个事件的两项指标各等各的驱动报文，其中一种驱动报文恰好落在事件结束的时刻：
        指标行在两种驱动报文都到达之后写出，与其他事件行的先后同逐组循环。

        温度每0.2秒翻转，事件在0.4、0.8、1.2秒……结束；状态报文在0.4、2.0、3.6秒……（与部分事件的结束
        同刻），电流报文在0.05、0.55、1.05秒……。0.4秒结束的事件：状态报文已到，再等到0.55秒的电流报文
        就结算；0.8秒结束的事件要等到2.0秒的状态报文。读取批量取小值时，“已到的那种驱动报文”落在
        更早的批里。
        """
        helper = types.ColumnTypeTests('test_files_and_formats')
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        row = (1, 1, 0, 5, 7)
        files = [helper.source(ordered(aux(0.0, 80, step=0.1, temp=60, wave=2),
                                       types.states(0.4, [row] * 5, step=1.6),
                                       power(0.05, 16, step=0.5, current=8)))]
        events = (dict(name='by_state', operation='integral', expr='current',
                       interval=dict(mode='fixed', driver='count', value='1.6s')),
                  dict(name='by_power', operation='time_weighted_mean', expr='current',
                       interval=dict(mode='fixed', driver='current', value='0.5s')))
        for backend, batch in (('reference', None), ('numpy', 4), ('reference', 3)):
            with self.subTest(backend=backend, batch=batch):
                found = helper.rules.compare(helper.config(
                    files, rule=duration_rule('temp > 0'), events=events, backend=backend, ttl='5s',
                    batch_rows=batch))
                order = [row.sequence for row in found['events']]
                # 有的事件行紧跟着它的指标行，有的事件行之后先出现别的事件行。
                gaps = {right - left for left, right in zip(order, order[1:])}
                self.assertTrue(1 in gaps and len(gaps) > 1, gaps)

    def test_fixed_interval_durations_use_columns(self):
        """事件时长按固定间隔推进时要查驱动时刻索引：PERF-COL-01/D9起按列驱动（逐点重放），结果同逐组循环。

        更多情形见test_column_paced。
        """
        span = dict(name='span', operation='duration', condition='True',
                    interval=dict(mode='fixed', driver='current', value='0.125s'))
        raw = self.plan(self.files(), dict(active=duration_rule('current > 5')), events=dict(active=(span,)))
        found = self.rules.compare(raw)
        self.assertIsNone(self.rules.reason)
        self.assertTrue(found['replays'])
        self.assertTrue(found['calculations'])


if __name__ == '__main__':
    unittest.main()
