"""规则条件里引用时间（TIME-COND-01/B3）：各规则类型与配套功能的手算用例，每例两条路径、两种后端都核对。

2026-12-19 | [school] liuyaoze。
输入: 随册的三个合成ASC分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc（日期行15:59:06、16、26；通道1报文0x100
    每2秒一帧，第0字节x在15:59:06、08……34依次为16、17、18、19、20、32、33、34、35、36、48、49、50、51、52），以及测试里写的
    内存来源、临时目录里写的信号表CSV；都是合成数据。
输出: 对事件报告明细的起止记录时刻与状态、事件表、序列表、窗口表的断言；每例按列路径与逐组循环的全部结果文件逐字相同。
预期依据:
    - W1—W13：方案页第十二节第4小节（正式分支7faf2329c）的手算值。
    - T1—T5与固定间隔一例：本文件各用例说明里写出的手算过程。
组合: 每例reference与NumPy两种后端；每种后端都分别走按列路径与逐组循环（column_session.COLUMN_SESSION），结果文件逐字相同。
约束: 每次运行用全新的临时目录；随册数据只读。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_time_condition_columns import both_paths
from test_time_condition_runs import STILL, CUT, clock, config, spans

LOCAL = '2026-07-03 15:59:'  # 记录日期与分钟，后接秒。


def occurrences(report: str) -> list:
    """从事件报告全文切出明细表的起点clock、终点clock与状态。

    参数: report (str): 事件报告全文。返回: [(起点clock, 终点clock或'', 状态), ...]；没有明细时为空list。异常: 无。
    做法: 明细表各列左对齐、列宽随内容变；按表头里各列名的位置切出三列，与test_time_condition_runs.run相同。
    """
    lines = report.splitlines()
    start = lines.index('Occurrences') + 1
    header = lines[start]
    if 'clock' not in header:
        return []
    status, starts_in, ends_in = header.index('status'), header.index('starts in'), header.index('ends in')
    first_clock, last_clock = header.index('clock'), header.rindex('clock')
    found = []
    for line in lines[start + 1:]:
        if not line.strip():
            break
        found.append((line[first_clock:ends_in].strip(), line[last_clock:].strip(), line[status:starts_in].strip()))
    return found


class TimeConditionRuleTests(unittest.TestCase):
    """各规则类型、各条件字段、窗口、序列、事件范围计算、dataset.domain与按固定间隔计时。"""

    def run_both(self, content: dict) -> dict:
        """两种后端各跑一次按列路径与逐组循环，四次结果相同，返回其中一份。

        参数: content (dict): 配置字典（execution.backend会被覆盖）。返回: 按列路径、reference后端写出的{文件种类: 全文}。
        异常: 任何两份结果不同时断言失败。
        """
        first = None
        for backend in ('reference', 'numpy'):
            content = dict(content, execution=dict(content.get('execution', {}), backend=backend))
            columns, rows, _ = both_paths(content)
            self.assertEqual(columns, rows, backend)
            if first is None:
                first = columns
            else:
                self.assertEqual(columns, first)
        return first

    def expect(self, rule: dict, expected: list, **options: object) -> dict:
        """一条规则的配置跑两条路径、两种后端，核对明细等于手算值。

        参数: rule (dict): 规则字段；expected (list): spans给出的手算活动；options (object): 交给config的其他选项。
        返回: 写出的{文件种类: 全文}。异常: 不符时断言失败。
        """
        texts = self.run_both(config(rule, **options))
        self.assertEqual(occurrences(texts['event_report']), expected)
        return texts

    def test_w1_several_cuts_between_two_frames(self):
        """W1：两帧之间连着几个切点。依据: 方案页W1。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(condition=f'x >= 18 and (time < "{LOCAL}11.3" or ("{LOCAL}11.6" <= time < "{LOCAL}11.9") or time >= "{LOCAL}25.5")'),
                    spans(('10.000', '11.300', 'ended'), ('11.600', '11.900', 'ended'), ('25.500', '34.000', STILL)))

    def test_w2_transition_with_a_time_only_side(self):
        """W2：transition一侧只有时间，13秒处一个时刻事件。依据: 方案页W2。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(rule_type='transition', from_condition=f'time < "{LOCAL}13"', to_condition=f'x >= 19 and time >= "{LOCAL}13"'),
                    spans(('13.000', None, 'instant')))

    def test_w3_sequence_over_a_time_rule(self):
        """W3：序列配对带时间的上升沿：请求13秒、响应18秒、延迟5秒、responded。依据: 方案页W3。参数: 无。返回: None。异常: 断言。"""
        content = config(dict(condition='x >= 18'))
        content['rules'] = [dict(name='req', rule_type='rising_edge', condition=f'time >= "{LOCAL}13"'),
                            dict(name='rsp', rule_type='rising_edge', condition='x >= 33')]
        content['sequences'] = [dict(name='pair', start='req', response='rsp', max_delay='6s')]
        texts = self.run_both(content)
        self.assertEqual(occurrences(texts['event_report']), spans(('13.000', None, 'instant'), ('18.000', None, 'instant')))
        # 分析时间0是15:59:06：配对在18秒（第12秒）决定，延迟5秒。
        self.assertEqual(texts['pair_results'].splitlines()[1], '1,pair,1,2,12,5,responded,')

    def test_w4_event_and_window_integrals(self):
        """W4：V3的规则，窗口前2秒、后3秒；x在活动[13,21)内积分223，窗口[11,24)内积分364。

        依据: 方案页W4的手算：19×1＋20×2＋32×2＋33×2＋34×1＝223；18×1＋19×2＋20×2＋32×2＋33×2＋34×2＋35×2＝364。
        参数: 无。返回: None。异常: 断言。
        """
        content = config(dict(condition=f'"{LOCAL}13" <= time < "{LOCAL}21" and x >= 18'))
        content['windows'] = [dict(name='win', rule='base', pre='2s', post='3s')]
        content['calculations'] = [dict(name='ev', operation='integral', expr='x', scope={'rule': 'base'}, unit='1*s'),
                                   dict(name='seg', operation='integral', expr='x', scope={'window': 'win'}, unit='1*s')]
        texts = self.run_both(content)
        self.assertEqual(occurrences(texts['event_report']), spans(('13.000', '21.000', 'ended')))
        events = texts['event_results'].splitlines()
        self.assertEqual(events[1].split(',')[events[0].split(',').index('ev (s)')], '223.0')
        windows = texts['window_results'].splitlines()
        header, row = windows[0].split(','), windows[1].split(',')
        # 窗口[11,24)在分析时间上是第5至18秒。
        self.assertEqual((row[header.index('Start (s)')], row[header.index('End (s)')], row[header.index('seg (s)')]), ('5', '18', '364.0'))

    def test_w5_with_dataset_domain(self):
        """W5a、W5b：与dataset.domain同用；elapsed的零点仍是日期行15:59:06，不随domain移动。

        依据: 方案页W5a（[13,30)）、W5b（[14,30)；若零点随domain移动会从19秒开始）。参数: 无。返回: None。异常: 断言。
        """
        for name, condition, start, expected in (('W5a', f'x >= 18 and time >= "{LOCAL}13"', '6s', spans(('13.000', '30.000', STILL))),
                                                 ('W5b', 'elapsed >= 5 and x >= 18', '8s', spans(('14.000', '30.000', STILL)))):
            with self.subTest(case=name):
                content = config(dict(condition=condition))
                content['dataset']['domain'] = dict(start=start, end='24s')
                self.assertEqual(occurrences(self.run_both(content)['event_report']), expected)

    def test_w6_start_only(self):
        """W6：start_only，V1的条件，固定窗口4秒：13秒处一个时刻事件。依据: 方案页W6。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(rule_type='start_only', condition=f'x >= 18 and time >= "{LOCAL}13"', window_duration='4s'),
                    spans(('13.000', None, 'instant')))

    def test_w7_debounce_delays_count_from_the_cut(self):
        """W7：debounce，进入延时1.5秒、退出延时0.7秒都从切点算起：[14.5, 28.2) ended。依据: 方案页W7。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(rule_type='debounce', condition=f'x >= 18 and time >= "{LOCAL}13" and time < "{LOCAL}27.5"',
                         enter_delay='1500ms', exit_delay='700ms'), spans(('14.500', '28.200', 'ended')))

    def test_w8_hysteresis_with_time_on_both_sides(self):
        """W8：hysteresis，进入与退出条件都带时间：[13.25, 29.75) ended。依据: 方案页W8。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(rule_type='hysteresis', enter_condition=f'x >= 19 and elapsed >= 7.25 and time < "{LOCAL}29"',
                         exit_condition='time_of_day >= "15:59:29.75"'), spans(('13.250', '29.750', 'ended')))

    def test_w9_start_end_with_a_strict_bound(self):
        """W9：start_end，结束条件里time > "vol2.asc@2"的切点在18秒之后1纳秒：[9.5, 18.000000001) ended。

        依据: 方案页W9。参数: 无。返回: None。异常: 断言。
        """
        self.expect(dict(rule_type='start_end', start_condition=f'time >= "{LOCAL}09.5"', end_condition='x >= 33 and time > "vol2.asc@2"'),
                    spans(('09.500', '18.000000001', 'ended')))

    def test_w10_threshold_expiry_and_inclusive_end(self):
        """W10：有效期1秒，门槛>500毫秒，<=的终点：[10.25,11)，然后[12,13)……[28,29)都data interrupted，最后[30, 30.750000001) ended。

        依据: 方案页W10。参数: 无。返回: None。异常: 断言。
        """
        expected = spans(('10.250', '11.000', CUT), *((f'{second}.000', f'{second + 1}.000', CUT) for second in range(12, 29, 2)),
                         ('30.000', '30.750000001', 'ended'))
        self.expect(dict(condition=f'x >= 18 and "{LOCAL}10.25" <= time <= "{LOCAL}30.75"', minimum_duration='500ms',
                         duration_comparison='>'), expected, valid='1s')

    def test_w11_nanosecond_boundary(self):
        """W11：elapsed > 12.000000001的切点在18.000000002，上升沿就在那里。依据: 方案页W11。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(rule_type='rising_edge', condition='x >= 33 and elapsed > 12.000000001'), spans(('18.000000002', None, 'instant')))

    def test_w12_cut_at_the_session_start(self):
        """W12：切点在会话起点：没有事件；emit_initial为true时在06.000一个事件。依据: 方案页W12。参数: 无。返回: None。异常: 断言。"""
        rule = dict(rule_type='rising_edge', condition=f'x >= 16 and time >= "{LOCAL}06"')
        self.expect(rule, [])
        self.expect(dict(rule, emit_initial=True), spans(('06.000', None, 'instant')))

    def test_w13_cut_at_the_last_frame(self):
        """W13：切点在末帧：time < 34秒得[06,34) ended；time <= 34秒得[06,34)、数据结束时仍在进行。依据: 方案页W13。参数: 无。返回: None。异常: 断言。"""
        self.expect(dict(condition=f'x >= 16 and time < "{LOCAL}34"'), spans(('06.000', '34.000', 'ended')))
        self.expect(dict(condition=f'x >= 16 and time <= "{LOCAL}34"'), spans(('06.000', '34.000', STILL)))

    def test_t1_transition_hold_durations(self):
        """T1：transition前保持2秒、后保持3秒，from为time < 13秒，to为x >= 19 and time >= 13秒。

        手算: 13秒之前from一直成立（从06秒起，保持了7秒，够2秒）；13秒to变真（x从12秒起是19），之后x只增不减，to一直成立，
            16秒保持够3秒。结果是一段：从跳转前2秒到跳转后3秒，[11, 16) ended；跳转时刻13秒。参数: 无。返回: None。异常: 断言。
        """
        texts = self.expect(dict(rule_type='transition', from_condition=f'time < "{LOCAL}13"', to_condition=f'x >= 19 and time >= "{LOCAL}13"',
                                 from_minimum_duration='2s', to_minimum_duration='3s'), spans(('11.000', '16.000', 'ended')))
        transitions = texts['event_report'].splitlines()
        jump = transitions[transitions.index(next(line for line in transitions if line.startswith('Transitions'))) + 2]
        self.assertIn(clock('13.000'), jump)

    def test_t2_transition_from_no_data_to_time(self):
        """T2：有效期1秒，from_no_data: x，to为time >= 11.5秒。

        手算: x在10秒一帧、11秒过期，[11,12)里x没有数据；11.5秒to由假变真，此前一刻from（没有数据）成立：11.5秒一个时刻事件。
            12秒起x又有数据、to一直为真，不再跳转。参数: 无。返回: None。异常: 断言。
        """
        self.expect(dict(rule_type='transition', from_no_data='x', to_condition=f'time >= "{LOCAL}11.5"'),
                    spans(('11.500', None, 'instant')), valid='1s')

    def test_t3_transition_from_time_to_no_data(self):
        """T3：有效期1秒，from为time < 11.5秒，to_no_data: x。

        手算: x每2秒一帧、每帧1秒后过期，在07、09、11秒变成没有数据；这三个时刻from（time < 11.5秒）都成立，此前一刻to为假：
            07、09、11秒各一个时刻事件。13秒起from不成立，不再跳转。参数: 无。返回: None。异常: 断言。
        """
        self.expect(dict(rule_type='transition', from_condition=f'time < "{LOCAL}11.5"', to_no_data='x'),
                    spans(('07.000', None, 'instant'), ('09.000', None, 'instant'), ('11.000', None, 'instant')), valid='1s')

    def test_t4_start_end_timeout(self):
        """T4：start_end，开始条件x >= 18 and time >= 13秒，结束条件x >= 52，时限5秒。

        手算: 13秒开始（x是19）；x到34秒才是52，5秒的时限先到：[13, 18) timed out。参数: 无。返回: None。异常: 断言。
        """
        self.expect(dict(rule_type='start_end', start_condition=f'x >= 18 and time >= "{LOCAL}13"', end_condition='x >= 52', timeout='5s'),
                    spans(('13.000', '18.000', 'timed out')))

    def test_t5_falling_edge_with_elapsed(self):
        """T5：falling_edge，条件x >= 18 and elapsed < 15.5。

        手算: elapsed的零点是vol1日期行15:59:06，切点在21.5秒；x从10秒起不小于18、之后只增不减，条件在[10, 21.5)成立，
            21.5秒切点上由真变假：21.5秒一个时刻事件。参数: 无。返回: None。异常: 断言。
        """
        self.expect(dict(rule_type='falling_edge', condition='x >= 18 and elapsed < 15.5'), spans(('21.500', None, 'instant')))

    def test_fixed_interval_does_not_count_cut_points(self):
        """按固定间隔计时（interval: fixed 1s）：切点上的条件点不增加计时，确认只在驱动报文上累计。

        手算（x每2秒一帧，最短持续2.5秒，>=）：
            - x >= 18 and time >= 13秒：13秒是切点、不是驱动报文，候选从13秒开始、累计0；之后每到一帧加1秒：14秒累计1、16秒累计2、
              18秒累计3（不小于2.5），在18秒确认；条件一直成立到数据结束：活动[13, 34)，确认18秒。
            - 对照x >= 18：候选从10秒那帧开始，12、14、16秒累计到3，在16秒确认：活动[10, 34)，确认16秒。
            - x >= 18 and 13秒 <= time < 21秒：同第一例在18秒确认，21秒切点上条件变假结束：[13, 21) ended。
            活动的起止都是实际记录时刻；“等够多久”按驱动报文的个数乘以间隔累计。分析时间0是15:59:06，事件表的确认时刻
            依次是12、10、12秒。参数: 无。返回: None。异常: 断言。
        """
        timing = dict(minimum_duration='2.5s', duration_comparison='>=', interval=dict(mode='fixed', value='1s'))
        for condition, expected, confirmed in (
                (f'x >= 18 and time >= "{LOCAL}13"', spans(('13.000', '34.000', STILL)), '12'),
                ('x >= 18', spans(('10.000', '34.000', STILL)), '10'),
                (f'x >= 18 and "{LOCAL}13" <= time < "{LOCAL}21"', spans(('13.000', '21.000', 'ended')), '12')):
            with self.subTest(condition=condition):
                texts = self.expect(dict(timing, condition=condition), expected)
                table = texts['event_results'].splitlines()
                self.assertEqual(table[1].split(',')[table[0].split(',').index('Confirmed (s)')], confirmed)

    def test_records_sources_keep_the_first_record_as_zero_with_a_domain(self):
        """内存来源与信号表：写了dataset.domain时elapsed的零点仍是该来源的第一条记录，不随domain移动。

        手算: 每秒一行（0至9秒），mode依次为0至9，条件mode >= 1 and elapsed >= 2.5。零点是0秒的第一条记录，切点2.5秒：
            - 不写domain：[2.5, 9)；domain为[1.5s, 8s)：[2.5, 8)（若零点随domain移到2秒那条记录，会从4.5秒开始）；
            - domain为[4s, 8s)：从4秒开始，[4, 8)。都在数据结束时仍在进行。参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            table = Path(folder) / 'mode.csv'
            table.write_text('time,mode\n' + ''.join(f'{second},{second}\n' for second in range(10)), encoding='utf-8')
            rows = [dict(time=f'{second}s', values=dict(mode=second)) for second in range(10)]
            sources = {'memory': dict(name='src', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows),
                       'signal_csv': dict(name='src', source_type='signal_csv', path=str(table), time_column='time',
                                          time=dict(unit='s', clock='table'))}
            for kind, source in sources.items():
                for domain, expected in ((None, '2.5,2.5,9'), (('1.5s', '8s'), '2.5,2.5,8'), (('4s', '8s'), '4,4,8')):
                    with self.subTest(source=kind, domain=domain):
                        content = dict(config_version=4, dataset=dict(name='records'), sources=[source],
                                       signals=[dict(name='mode', source='src', field='mode', dtype='int64', unit='1', valid_for='3s')],
                                       rules=[dict(name='r', rule_type='condition_duration', condition='mode >= 1 and elapsed >= 2.5')])
                        if domain is not None:
                            content['dataset']['domain'] = dict(start=domain[0], end=domain[1])
                        texts = self.run_both(content)
                        self.assertEqual(texts['event_results'].splitlines()[1],
                                         f'1,r,{expected},still active when the data ended,missing')


if __name__ == '__main__':
    unittest.main()
