"""PERF-COL-01/D5：信号表（CSV）与内存来源的计划按列驱动，结果与原逐组循环完全相同。

这两种来源交来的是已经归一化的整批信号列。原循环把每个样本做成对象、按时间归成组再一组一组处理；
按列驱动直接收下整批信号列，按读取进度放行完整的时间组，之后与原始报文来源走同一套整批计算。

做法与test_column_rules相同：同一份配置在同一份代码上各跑一次（按列驱动与原逐组循环），比较完整的结果行
（含写出序号）、运行概况、检测器收到的条件点、写入事件历史的点和读取结束时的状态。
数据由test_column_session的合成报文换算成信号表：电压、电流来自一种报文，温度、液位来自另一种，
所以表里两组信号交替更新；不做性能计时。
"""
import unittest
from unittest.mock import patch

from chronaxis.execution import column_session as module
from chronaxis.sources.memory import MemorySourceAdapter

import test_column_replay as replay
import test_column_rules as rules
import test_column_types as types
from test_column_rules import EVENT_CALCULATIONS, SESSION_CALCULATIONS, duration_rule
from test_column_session import OPERATIONS, aux, ordered, power

# 信号名与单位：与合成DBC里四个信号的单位相同，test_column_session的计算项可以原样使用。
UNITS = (('voltage', 'V'), ('current', 'A'), ('temp', 'A'), ('level', 'mA'))
# 状态类信号的声明：枚举与布尔要写出取值映射（原始报文来源由DBC给出）。
SWITCH = dict(choices=[[0, False], [1, True]])
TYPED = (('mode', 'enum', dict(choices=[[0, 'idle'], [1, 'charging'], [2, 'driving'], [3, 'fault']])),
         ('ready', 'bool', SWITCH), ('fault', 'bool', SWITCH), ('count', 'int64', {}), ('steps', 'uint64', {}))


def table(frames):
    """把合成报文换算成信号表的行。

    参数: frames为(秒, 报文ID, 字节)序列。返回: list[(秒, {信号名: 物理值})]，保持原先后；其他报文不出行。
    异常: 无。换算与合成DBC相同：电压为原值乘2，电流、液位为原值，温度为原值乘0.5减40。
    """
    rows = []
    for seconds, identifier, data in frames:
        if identifier == 256:
            rows.append((seconds, dict(voltage=data[0] * 2, current=data[1])))
        elif identifier == 512:
            rows.append((seconds, dict(temp=data[0] * 0.5 - 40, level=data[1])))
        elif identifier == 1024:
            # 状态报文：低3位为模式、第3位就绪、第4位故障，其后是有符号计数和步数。
            rows.append((seconds, dict(mode=data[0] & 7, ready=data[0] >> 3 & 1, fault=data[0] >> 4 & 1,
                                       count=data[1] - 256 if data[1] > 127 else data[1], steps=data[2])))
    return rows


class ColumnSeriesTests(unittest.TestCase):
    """信号表与内存来源：按列驱动与逐组循环的全部结果行及其先后相同。"""

    def setUp(self):
        """参数无；复用规则对照测试的临时目录、运行与比较方法。"""
        self.rules = rules.ColumnRuleTests('test_duration_rule_matches_group_loop')
        self.rules.setUp()
        self.addCleanup(self.rules.doCleanups)
        self.count = 0

    def rows(self):
        """一份两组信号交替更新、带有效期缺口的信号表行。参数: 无。返回: 同table。异常: 无。"""
        return table(self.rules.base.rich_frames())

    def csv_source(self, rows, names=None, *, dense=False, **options):
        """把行写成宽表CSV（同一时刻的行合成一行）并给出来源声明。

        参数: rows为table的结果；names为表头里的信号名，省略为四个数值信号；
            dense为False时没有更新的格子留空（读入后是一次“无效、缺失”的更新），为True时填上该信号上一次的值
            （首次更新之前仍留空）；options并入来源声明。
        返回: dict来源声明。异常: 写入错误。
        """
        merged = {}
        for seconds, values in rows:
            merged.setdefault(seconds, {}).update(values)
        if dense:
            known = {}
            for seconds in sorted(merged):
                known.update(merged[seconds])
                merged[seconds] = dict(known)
        self.count += 1
        path = self.rules.base.h.root / f'table{self.count}.csv'
        names = [name for name, _ in UNITS] if names is None else list(names)
        lines = ['time,' + ','.join(names)]
        lines += [repr(seconds) + ',' + ','.join(repr(values[name]) if name in values else '' for name in names)
                  for seconds, values in sorted(merged.items())]
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return dict(dict(name='table', source_type='signal_csv', path=str(path), time_column='time',
                         time=dict(unit='s')), **options)

    @staticmethod
    def memory_source(rows):
        """把行原样做成内存来源声明（同一时刻可以有多行）。参数: rows为table的结果。返回: dict。异常: 无。"""
        return dict(name='table', source_type='memory',
                    rows=[dict(time=f'{round(seconds * 1000)}ms', values=dict(values)) for seconds, values in rows])

    def plan(self, source, *, named_rules=None, events=None, session=SESSION_CALCULATIONS, extra=None, ttl='1s',
             policy='error', backend='reference', batch_rows=None, domain=None, interval=None, typed=False):
        """生成一份配置。

        参数: source为来源声明；named_rules为{规则名: 规则声明}；events为{规则名: 事件范围计算项序列}；
            session为会话级计算项；extra为并入配置顶层的其他声明；ttl为有效期；policy为同信号同时间政策；
            backend为计算后端；batch_rows为可选读取批量；domain为可选分析范围；interval为可选的默认间隔声明；
            typed为True时另声明五个状态类信号。
        返回: dict公开配置。异常: 无。
        """
        dataset = dict(name='column_series')
        if domain is not None:
            dataset['domain'] = domain
        execution = dict(backend=backend, process_count=1)
        if batch_rows is not None:
            execution['batch_rows'] = batch_rows
        raw = dict(config_version=4, dataset=dataset, sources=[source],
                   signals=[dict(name=name, source='table', field=name, dtype='float64', unit=unit, valid_for=ttl,
                                 same_time_policy=policy) for name, unit in UNITS],
                   rules=[dict(rule, name=name) for name, rule in (named_rules or {}).items()],
                   calculations=[dict(item, name=name + '_' + item['name'], scope=dict(rule=name))
                                 for name, items in (events or {}).items() for item in items]
                   + [dict(item, scope='session') for item in session],
                   intervals=dict(default=interval or dict(mode='actual')), execution=execution,
                   outputs=dict(tables='jsonl'))
        if typed:
            raw['signals'] += [dict(name=name, source='table', field=name, dtype=dtype, unit='1', valid_for=ttl,
                                    same_time_policy=policy, **fields) for name, dtype, fields in TYPED]
        raw.update(extra or {})
        return raw

    def check(self, raw):
        """两条路径完全相同且按列驱动确实被使用。参数: raw为公开配置。返回: 按列驱动一侧的结果。异常: 断言失败。"""
        if raw['rules']:
            return self.rules.compare(raw)
        return self.rules.base.compare(raw)

    def test_csv_session_calculations(self):
        """信号表：只含会话级计算，全部运算、两种后端、几种有效期与读取批量；格子留空与填满两种表。"""
        sources = dict(blank=self.csv_source(self.rows()), dense=self.csv_source(self.rows(), dense=True))
        for index, (backend, batch, ttl) in enumerate((('reference', None, '1s'), ('numpy', 5, '1s'),
                                                       ('reference', 3, '0.3s'), ('numpy', None, '100s'),
                                                       ('reference', 1, '1s'), ('numpy', 2, '0.3s'))):
            for label, source in sources.items():
                with self.subTest(table=label, backend=backend, batch=batch, ttl=ttl):
                    rows = self.check(self.plan(source, session=OPERATIONS, backend=backend, batch_rows=batch,
                                                ttl=ttl))
                    self.assertTrue(rows)

    def test_csv_rules_and_event_calculations(self):
        """信号表：持续条件与边沿规则（整批推进）带事件范围计算，含声明的分析范围、按固定间隔推进的计算项。"""
        source, filled = self.csv_source(self.rows()), self.csv_source(self.rows(), dense=True)
        cases = ((source, duration_rule('current > 5', '0.3s'), 'reference', None, None),
                 (filled, duration_rule('current > 5 and temp < 30', '0s', origin='confirmed'), 'numpy', 5, None),
                 (filled, dict(rule_type='rising_edge', condition='temp > 15'), 'reference', 3, None),
                 (filled, dict(rule_type='falling_edge', condition='current > 5 or level > 100'), 'numpy', None, None),
                 (source, duration_rule('current > 5', '0.3s'), 'numpy', 4, dict(start='1s', end='11s')),
                 (filled, duration_rule('temp > 15', '0.3s'), 'reference', 2, dict(start='2.5s', end='30s')))
        for source, rule, backend, batch, domain in cases:
            with self.subTest(rule=rule, backend=backend, batch=batch, domain=domain):
                found = self.check(self.plan(source, named_rules=dict(active=rule),
                                             events=dict(active=EVENT_CALCULATIONS), backend=backend,
                                             batch_rows=batch, domain=domain))
                self.assertTrue(found['events'])
        choice = dict(mode='fixed', driver='current', value='0.125s')
        raw = self.plan(source, named_rules=dict(active=duration_rule('temp > 15')),
                        events=dict(active=EVENT_CALCULATIONS[:4]), batch_rows=6)
        for item in raw['calculations']:
            if item['operation'] in ('integral', 'duration', 'time_weighted_mean'):
                item['interval'] = dict(choice)
        self.assertTrue(self.check(raw)['events'])

    def test_csv_other_rule_forms_and_sequences(self):
        """信号表：防抖、迟滞、开始结束、window_delta与序列（逐点重放），多条规则带窗口与汇总。"""
        source = self.csv_source(self.rows(), dense=True)
        forms = (dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s', exit_delay='0.2s'),
                 dict(rule_type='hysteresis', enter_condition='current > 10', exit_condition='current < 5',
                      exit_delay='0.2s'),
                 dict(rule_type='start_end', start_condition='current > 10', end_condition='temp > 15',
                      timeout='0.5s'),
                 dict(rule_type='window_delta', signal='current', window='1s', direction='rise', threshold=5))
        for index, rule in enumerate(forms):
            backend, batch = (('reference', None), ('numpy', 5))[index % 2]
            with self.subTest(rule=rule['rule_type'], backend=backend, batch=batch):
                found = self.check(self.plan(source, named_rules=dict(active=rule),
                                             events=dict(active=EVENT_CALCULATIONS[:4]), backend=backend,
                                             batch_rows=batch))
                self.assertTrue(found['events'])
        named = dict(asked=dict(rule_type='rising_edge', condition='current > 10'),
                     answered=dict(rule_type='rising_edge', condition='temp > 15'),
                     warm=duration_rule('temp > 0'))
        extra = dict(sequences=[dict(name='pair', start='asked', response='answered', max_delay='2s')],
                     windows=[dict(name='around', rule='warm', anchor='activity', pre='0.1s', post='0.2s',
                                   merge='overlap')],
                     aggregations=[dict(name='total', source=dict(calculation='warm_energy'), field='value',
                                        operation='sum', group_by=['session_id'])])
        for backend, batch in (('reference', None), ('numpy', 4)):
            with self.subTest(case='several', backend=backend, batch=batch):
                found = self.check(self.plan(source, named_rules=named,
                                             events=dict(warm=EVENT_CALCULATIONS[:3], asked=EVENT_CALCULATIONS[6:8]),
                                             extra=extra, backend=backend, batch_rows=batch, ttl='5s'))
                self.assertTrue(found['sequences'])
                self.assertTrue(found['segments'])

    def test_memory_rows(self):
        """内存来源：同一时刻两组信号各占一行；会话级计算与带规则的计划，几种读取批量。"""
        source = self.memory_source(self.rows())
        for backend, batch in (('reference', None), ('numpy', 5), ('reference', 2)):
            with self.subTest(case='session', backend=backend, batch=batch):
                self.assertTrue(self.check(self.plan(source, session=OPERATIONS, backend=backend, batch_rows=batch)))
            with self.subTest(case='rule', backend=backend, batch=batch):
                found = self.check(self.plan(source, named_rules=dict(active=duration_rule('current > 5', '0.3s')),
                                             events=dict(active=EVENT_CALCULATIONS), backend=backend,
                                             batch_rows=batch))
                self.assertTrue(found['events'])

    def test_read_progress_behind_delivered_samples(self):
        """读取进度落后于已交来的样本：进度之后的样本要留到进度赶上或读取结束，两条路径留的组相同。

        现有的两种来源交来的样本从不超过读取进度太多（只多出最后一个时间组），所以这里把内存来源报出的
        读取进度人为调低：落后0.25秒（恰好落在样本时刻上）、落后0.3秒（落在两个样本之间），或者一直不报。
        信号批的约定允许这三种情况。哪些组留到读取结束才处理，会影响它们按不按“已知来源末端”计算，
        所以留错了会在事件历史的比较里显出来。
        """
        original = MemorySourceAdapter._make_batch
        source = self.memory_source(self.rows())
        for lag in (250_000_000, 300_000_000, None):

            def lagging(adapter, pending, watermark, eof, observed_end, lag=lag):
                """把报出的读取进度调低。参数: 同原方法；lag为落后的纳秒数或None（不报）。返回: SignalBatch。异常: 原错。"""
                return original(adapter, pending, None if lag is None or watermark is None else watermark - lag,
                                eof, observed_end)
            for backend, batch in (('reference', 5), ('numpy', 3)):
                with self.subTest(lag=lag, backend=backend, batch=batch),                         patch.object(MemorySourceAdapter, '_make_batch', lagging):
                    self.assertTrue(self.check(self.plan(source, session=OPERATIONS, backend=backend,
                                                         batch_rows=batch)))
                    found = self.check(self.plan(
                        source, named_rules=dict(active=duration_rule('current > 5', '0.3s')),
                        events=dict(active=EVENT_CALCULATIONS), backend=backend, batch_rows=batch))
                    self.assertTrue(found['events'])

    def test_long_stretches_released_at_the_end(self):
        """长时间不变的内存来源，读取进度落后或一直不报：许多时间组留到读取结束才一起处理。

        原始报文来源读到末尾时，最后一批只剩最后一个时间组；信号批来源的读取进度落后时，会有许多组留到
        读取结束才放行，于是“时间恰等于来源末端的最后一组”和它前面长段不变的组在同一批里。逐点重放在这一批里
        照样略过条件点不变的组；每条规则在最后一组上取样之后立即收尾（与逐组循环相同），才轮到下一条规则——
        window_delta规则的取样、交给序列的点的先后都取决于这一点。
        数据与test_column_replay的长段输入相同；规则有持续条件、防抖、两条上升沿（配成序列）和window_delta。
        """
        original = MemorySourceAdapter._make_batch
        source = self.memory_source(table(replay.steady_frames()))
        named = dict(warm=duration_rule('temp > 0'),
                     settled=dict(rule_type='debounce', condition='current > 5', enter_delay='0.3s',
                                  exit_delay='0.2s'),
                     high=dict(rule_type='rising_edge', condition='current > 5'),
                     cold=dict(rule_type='rising_edge', condition='temp < 0'),
                     drift=dict(rule_type='window_delta', signal='current', window='1s', direction='rise',
                                threshold=5))
        extra = dict(sequences=[dict(name='pair', start='high', response='cold', max_delay='7.5s', min_delay='2s')])
        for lag in (0, 5_000_000_000, None):

            def lagging(adapter, pending, watermark, eof, observed_end, lag=lag):
                """把报出的读取进度调低。参数: 同原方法；lag为落后的纳秒数或None（不报）。返回: SignalBatch。异常: 原错。"""
                return original(adapter, pending, None if lag is None or watermark is None else watermark - lag,
                                eof, observed_end)
            for backend, batch in (('reference', None), ('numpy', 64)):
                with self.subTest(lag=lag, backend=backend, batch=batch), \
                        patch.object(MemorySourceAdapter, '_make_batch', lagging):
                    found = self.check(self.plan(source, named_rules=named,
                                                 events=dict(warm=EVENT_CALCULATIONS[:3]), extra=extra,
                                                 backend=backend, batch_rows=batch, ttl='5s'))
                    self.assertEqual(len(found['sequences']), 2)
                    self.assertGreater(self.rules.skipped, 500)

    def test_same_time_updates_of_one_signal(self):
        """同一信号在同一时刻出现两次：取值相同照常计算；不同时按政策取序号大者，或报同一句错。"""
        base = table(ordered(power(0.0, 12, current=3, wave=2), aux(0.0, 6, temp=100, wave=3)))
        same = sorted(base + base[4:10], key=lambda row: row[0])
        self.assertTrue(self.check(self.plan(self.memory_source(same), session=OPERATIONS[:9], batch_rows=4)))
        other = sorted(base + [(seconds, {name: value + 1 for name, value in values.items()})
                               for seconds, values in base[4:10]], key=lambda row: row[0])
        for batch in (None, 3):
            with self.subTest(policy='last_by_sequence', batch=batch):
                raw = self.plan(self.memory_source(other), session=OPERATIONS[:9], policy='last_by_sequence',
                                batch_rows=batch)
                self.assertTrue(self.check(raw))
            with self.subTest(policy='error', batch=batch):
                raw = self.plan(self.memory_source(other), session=OPERATIONS[:9], batch_rows=batch)
                message = self.rules.base.h.failure(raw)
                with patch.object(module, 'COLUMN_SESSION', False):
                    old = self.rules.base.h.failure(raw)
                self.assertEqual(message, old)
                self.assertIn('Same signal, same time, different values', message)

    def test_typed_signals(self):
        """信号表与内存来源里的整数、枚举、布尔信号（含取值不在映射里的无效值）：两条路径相同。"""
        frames = ordered(power(0.0, 60, current=3, wave=5), aux(0.0, 30, temp=100, wave=3),
                         types.states(0.0, types.PATTERN), power(9.0, 30, voltage=70, current=8, wave=4))
        rows = table(frames)
        names = [name for name, _ in UNITS] + [name for name, _, _ in TYPED]
        calculations = types.TYPED_CALCULATIONS
        for label, source in (('csv', self.csv_source(rows, names)), ('memory', self.memory_source(rows))):
            for backend, batch in (('reference', None), ('numpy', 5)):
                with self.subTest(source=label, backend=backend, batch=batch):
                    self.assertTrue(self.check(self.plan(source, session=calculations, typed=True,
                                                         backend=backend, batch_rows=batch)))
                with self.subTest(source=label, backend=backend, batch=batch, rule=True):
                    found = self.check(self.plan(
                        source, named_rules=dict(active=duration_rule('ready and mode == "charging"')),
                        events=dict(active=calculations[:9]), session=calculations[:4], typed=True,
                        backend=backend, batch_rows=batch))
                    self.assertTrue(found['events'])

    def test_plans_outside_conditions_keep_group_loop(self):
        """表达式含where、两个来源联合分析：不满足适用条件，保持逐组循环并照常得出结果。"""
        rows = self.rows()
        conditional = self.plan(self.csv_source(rows), session=(
            dict(name='picked', operation='integral', expr='where(current > 5, current, temp)'),))
        found, calls = self.rules.base.run_plan(conditional, columns=True)
        self.assertEqual((calls, self.rules.base.reason), (0, 'expression'))
        self.assertTrue(found)
        # 电压、电流来自信号表，温度、液位来自内存来源；两个来源声明同一个时钟才能联合计算。
        first = self.csv_source([(seconds, values) for seconds, values in rows if 'current' in values],
                                ('voltage', 'current'), time=dict(unit='s', clock='shared'))
        second = dict(self.memory_source([(seconds, values) for seconds, values in rows if 'temp' in values]),
                      name='other', time=dict(clock='shared'))
        joint = self.plan(first, session=OPERATIONS[:4])
        joint['sources'].append(second)
        for item in joint['signals']:
            if item['name'] in ('temp', 'level'):
                item['source'] = 'other'
        found, calls = self.rules.base.run_plan(joint, columns=True)
        self.assertEqual((calls, self.rules.base.reason), (0, 'sources'))
        self.assertTrue(found)

    def test_time_offset_and_small_sources(self):
        """来源带时间偏移；只有一行、只有一个时刻、没有数据行的信号表：两条路径相同。"""
        rows = self.rows()
        shifted = dict(unit='s', offset='2s')
        self.assertTrue(self.check(self.plan(self.csv_source(rows, time=shifted), session=OPERATIONS[:6],
                                             batch_rows=5)))
        rule = dict(active=duration_rule('current > 5'))
        for count in (1, 2):
            with self.subTest(rows=count):
                self.rules.compare(self.plan(self.csv_source(rows[:count]), named_rules=rule,
                                             events=dict(active=EVENT_CALCULATIONS[:3])), used=None)
        with self.subTest(rows=0):
            self.rules.compare(self.plan(self.csv_source([]), named_rules=rule,
                                         events=dict(active=EVENT_CALCULATIONS[:3])), used=None)


if __name__ == '__main__':
    unittest.main()
