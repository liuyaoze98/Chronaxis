"""跳转规则的实际运行（TRANSITION-01/A3）：四种来源、两套计算后端、三种读法下结果相同；窗口、计数、按事件统计、配对与事件表的跳转时刻。

2026-12-18 | [school] liuyaoze。
输入: 测试临时目录里现写的合成数据，都不是车辆数据。报文0x123每秒一帧，第0字节依次为
    00 00 AA AA 00 55 AA 01 AA 00 00（0～10秒），11秒另有一帧无关的0x456，用来确定记录的终点。
    同样的取值另写成一份BLF、一份信号CSV和内存来源的行。
输出: 用AnalysisRunner实际运行后，对事件、窗口、计算、配对与结果文件的断言。
预期依据（手算）: 只有2秒那次是从00直接到AA（6秒前一帧是55，8秒前一帧是01）。
    - jump（不设保持时长）：2秒的一个时刻。
    - held（前2秒、后1秒）：00从0秒保持到2秒正好2秒，AA从2秒保持到4秒不少于1秒，结果是[0,3)。
    - long（后5秒）：AA只保持了2秒，没有结果。
约束: 每个用例各用一个全新的工作目录；不依赖仓库里的数据文件。
"""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import can

from chronaxis import AnalysisPlan, AnalysisRunner

SECOND = 1_000_000_000
STORY = (0x00, 0x00, 0xAA, 0xAA, 0x00, 0x55, 0xAA, 0x01, 0xAA, 0x00, 0x00)
BLF_BASE = 1000.0


def asc_text(first: int, last: int) -> str:
    """一卷ASC：first到last秒各一帧0x123；last为11时该秒写无关的0x456。参数: 首末秒。返回: 文件内容。异常: 无。"""
    lines = ['base hex timestamps absolute']
    for second in range(first, last + 1):
        if second < len(STORY):
            lines.append(f'{second}.0 1 123 Rx d 8 {STORY[second]:02X} 11 22 33 44 55 66 77')
        else:
            lines.append(f'{second}.0 1 456 Rx d 1 00')
    return '\n'.join(lines) + '\n'


RULES = [
    dict(name='jump', rule_type='transition', from_condition='mode == 0x00', to_condition='mode == 0xAA'),
    dict(name='held', rule_type='transition', from_condition='mode == 0x00', to_condition='mode == 0xAA',
         from_minimum_duration='2s', to_minimum_duration='1s'),
    dict(name='long', rule_type='transition', from_condition='mode == 0x00', to_condition='mode == 0xAA',
         to_minimum_duration='5s'),
]


def bits_signal() -> list:
    """不带DBC、按字节取第0字节的信号。参数: 无。返回: signals数组。异常: 无。"""
    return [dict(name='mode', valid_for='3s', field=dict(channel=1, frame_id='0x123', bits=dict(byte=0)))]


def config(sources: list, signals: list, *, extra: dict | None = None, execution: dict | None = None) -> dict:
    """拼一份带三条跳转规则的配置。参数: sources、signals为来源与信号；extra为并入根级的其他内容；execution为执行设置。
    返回: 配置字典。异常: 无。"""
    result = dict(config_version=4, dataset=dict(name='transition_run'), sources=sources, signals=signals,
                  rules=[dict(item) for item in RULES])
    result.update(extra or {})
    if execution:
        result['execution'] = execution
    return result


class TransitionRuns(unittest.TestCase):
    """实际运行的核对。"""

    def setUp(self):
        """建临时目录并写两卷ASC、一份BLF、一份信号CSV。参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        (self.root / 'part1.asc').write_text(asc_text(0, 5), encoding='ascii')
        (self.root / 'part2.asc').write_text(asc_text(6, 11), encoding='ascii')
        with can.BLFWriter(str(self.root / 'log.blf')) as writer:
            for second, value in enumerate(STORY):
                writer.on_message_received(can.Message(timestamp=BLF_BASE + second, arbitration_id=0x123, is_extended_id=False,
                                                       channel=0, dlc=8, data=bytes((value, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77))))
            writer.on_message_received(can.Message(timestamp=BLF_BASE + 11, arbitration_id=0x456, is_extended_id=False,
                                                   channel=0, dlc=1, data=b'\x00'))
        with (self.root / 'mode.csv').open('w', encoding='utf-8', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(('time', 'mode', 'other'))
            for second in range(12):
                writer.writerow((second, STORY[second] if second < len(STORY) else '', 1))
        self._runs = 0

    def run_config(self, content: dict, *, output: bool = False) -> dict:
        """运行一份配置并取回要比较的内容。

        参数: content为配置字典；output为True时另把结果写到目录并返回事件表的文字。
        返回: {'events': [(规则, 开始, 确认, 结束, 状态)], 'segments': [(窗口, 开始, 结束)],
            'calculations': {名称: 值}, 'sequences': [(配对, 状态, 延迟)]}，output时另有'table'与'manifest'。
        异常: 运行错误原样传出。
        """
        self._runs += 1
        plan = AnalysisPlan.from_dict(content, base_dir=self.root)
        result = AnalysisRunner().run(plan, work_dir=self.root / f'work-{self._runs}')
        with result:
            found = dict(
                events=sorted((row.rule_id, row.start_ns, row.confirmed_ns, row.end_ns, row.status) for row in result.iter_events()),
                segments=sorted((row.window_id, row.start_ns, row.end_ns) for row in result.iter_segments()),
                calculations={row.calculation_id: row.value for row in result.iter_calculations()},
                sequences=sorted((row.rule_id, row.status, row.delay_ns) for row in result.iter_sequences()))
            if output:
                folder = self.root / f'out-{self._runs}'
                written = result.write(folder)
                table = next(path for path in written.output_files if path.name.startswith('event_results'))
                found['table'] = table.read_text(encoding='utf-8-sig').splitlines()
                found['manifest'] = result.run_manifest['run']
        return found

    def expected_events(self, base_ns: int = 0) -> list:
        """手算的事件。参数: base_ns为第一帧的分析时刻。返回: 排序后的事件摘要。异常: 无。"""
        return sorted([('jump', base_ns + 2 * SECOND, base_ns + 2 * SECOND, None, 'point'),
                       ('held', base_ns, base_ns, base_ns + 3 * SECOND, 'closed')])

    def test_asc_bits_with_both_backends_and_read_modes(self):
        """ASC加位段信号（不带DBC）：两套后端、按先后读、按时间排、两个读取进程，结果都与手算相同。"""
        modes = [dict(execution=dict(backend=backend)) for backend in ('reference', 'numpy')]
        modes += [dict(source=dict(file_merge='strict_validation')), dict(source=dict(file_merge='merge_by_time')),
                  dict(source=dict(file_merge='strict_validation'), execution=dict(process_count=2)),
                  dict(source=dict(file_merge='merge_by_time'), execution=dict(process_count=2))]
        for mode in modes:
            with self.subTest(mode=mode):
                sources = [dict(paths=['part1.asc', 'part2.asc'], **mode.get('source', {}))]
                found = self.run_config(config(sources, bits_signal(), execution=mode.get('execution')))
                self.assertEqual(found['events'], self.expected_events())

    def test_blf_signal_csv_and_memory_sources(self):
        """BLF、信号CSV、内存来源：同样的取值得到同样的跳转。"""
        blf = self.run_config(config([dict(paths=['log.blf'])], bits_signal()))
        # BLF的时间轴带记录的绝对时刻，这里只核对相对第一帧的位置：held从第一帧开始。
        base = min(event[1] for event in blf['events'])
        self.assertEqual(blf['events'], self.expected_events(base))
        table = self.run_config(config(
            [dict(name='table', source_type='signal_csv', path='mode.csv', time_column='time', time=dict(unit='s'))],
            [dict(name='mode', source='table', field='mode', dtype='int64', unit='1', valid_for='3s')]))
        self.assertEqual(table['events'], self.expected_events())
        rows = [dict(time=f'{second}s', values=dict(mode=value)) for second, value in enumerate(STORY)]
        rows.append(dict(time='11s', values=dict(other=1)))
        memory = self.run_config(config(
            [dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
            [dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s'),
             dict(name='other', source='mem', field='other', dtype='int64', unit='1', valid_for='3s')]))
        self.assertEqual(memory['events'], self.expected_events())

    def test_windows_counts_event_statistics_and_pairing(self):
        """结果是时刻的规则按点事件、结果是一段的规则按活动，被窗口、计数、按事件统计和配对引用。"""
        extra = dict(
            rules=[dict(item) for item in RULES] + [dict(name='zero_again', rule_type='rising_edge', condition='mode == 0x00')],
            # 跳转时刻前后各1秒的窗口：[1,3)。held这一段前后各扩1秒：[-1,4)被记录起点截到[0,4)。
            windows=[dict(name='around_jump', rule='jump', anchor='point', pre='1s', post='1s'),
                     dict(name='around_held', rule='held', anchor='activity', pre='1s', post='1s')],
            calculations=[
                dict(name='jumps', operation='point_event_count', rule='jump'),
                dict(name='holds', operation='activity_count', rule='held'),
                # held这一段[0,3)里有0、1、2秒三个样本，最大值是2秒的0xAA＝170。
                dict(name='held_samples', operation='sample_count', expr='mode', scope=dict(rule='held')),
                dict(name='held_peak', operation='sample_maximum', expr='mode', scope=dict(rule='held')),
            ],
            # 2秒跳转之后，4秒第一次回到00：延迟2秒，在3秒的上限之内。
            sequences=[dict(name='jump_then_zero', start='jump', response='zero_again', max_delay='3s')])
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                found = self.run_config(config([dict(paths=['part1.asc', 'part2.asc'])], bits_signal(), extra=extra,
                                               execution=dict(backend=backend)))
                self.assertEqual([event for event in found['events'] if event[0] != 'zero_again'], self.expected_events())
                self.assertEqual(found['segments'], [('around_held', 0, 4 * SECOND), ('around_jump', SECOND, 3 * SECOND)])
                self.assertEqual({name: found['calculations'][name] for name in ('jumps', 'holds')}, dict(jumps=1, holds=1))
                self.assertEqual((found['calculations']['held_samples'], found['calculations']['held_peak']), (3, 170))
                self.assertEqual(found['sequences'], [('jump_then_zero', 'matched', 2 * SECOND)])

    def test_event_table_adds_the_jump_column_after_the_existing_ones(self):
        """事件表：有结果为一段的跳转规则时在原有列之后多一列Jump (s)；没有时与原来的列完全相同。"""
        found = self.run_config(config([dict(paths=['part1.asc', 'part2.asc'])], bits_signal()), output=True)
        self.assertEqual(found['table'], ['Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s)',
                                          '1,held,0,0,3,ended,,2',
                                          '2,jump,2,2,,instant,,2'])
        # 清单里记下每条跳转规则“跳转时刻晚于开始多少”：held前面保持2秒，另两条的跳转时刻就是开始时刻。
        self.assertEqual(found['manifest']['transition_times'],
                         dict(jump=dict(jump_after_start_ns=0), held=dict(jump_after_start_ns=2 * SECOND),
                              long=dict(jump_after_start_ns=0)))
        # 只留结果是一个时刻的规则：事件表没有多出来的列（跳转时刻就是开始时刻）。
        only_instant = config([dict(paths=['part1.asc', 'part2.asc'])], bits_signal())
        only_instant['rules'] = [dict(RULES[0])]
        found = self.run_config(only_instant, output=True)
        self.assertEqual(found['table'], ['Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note', '1,jump,2,2,,instant,'])
        self.assertEqual(found['manifest']['transition_times'], dict(jump=dict(jump_after_start_ns=0)))

    def test_a_hold_cut_short_by_the_end_of_the_recording_is_not_written(self):
        """记录在保持够之前结束：不出事件，摘要原因是数据不足以判断。"""
        # 只读第一卷（0～5秒）：2秒跳转后AA保持到4秒；再造一份到3秒就结束的记录，要求保持5秒。
        (self.root / 'short.asc').write_text('base hex timestamps absolute\n0.0 1 123 Rx d 1 00\n1.0 1 123 Rx d 1 AA\n'
                                             '2.0 1 123 Rx d 1 AA\n3.0 1 456 Rx d 1 00\n', encoding='ascii')
        content = config([dict(paths=['short.asc'])], bits_signal())
        content['rules'] = [dict(RULES[2])]
        self._runs += 1
        result = AnalysisRunner().run(AnalysisPlan.from_dict(content, base_dir=self.root), work_dir=self.root / f'work-{self._runs}')
        with result:
            self.assertEqual(list(result.iter_events()), [])
            outcome = result.run_manifest['run']['analysis_outcome']['rules'][0]
        self.assertEqual((outcome['rule_id'], outcome['status'], outcome['event_count']), ('long', 'insufficient_data', 0))


GAP_ASC = '''base hex timestamps absolute
0.0 1 123 Rx d 8 00 11 22 33 44 55 66 77
1.0 1 123 Rx d 8 00 11 22 33 44 55 66 77
2.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
3.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
4.0 1 456 Rx d 1 00
5.0 1 456 Rx d 1 00
6.0 1 456 Rx d 1 00
7.0 1 456 Rx d 1 00
8.0 1 456 Rx d 1 00
9.0 1 456 Rx d 1 00
10.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
11.0 1 123 Rx d 8 00 11 22 33 44 55 66 77
12.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
13.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
14.0 1 456 Rx d 1 00
'''
EDGE_ASC = '''base hex timestamps absolute
0.0 1 456 Rx d 1 00
1.0 1 456 Rx d 1 00
2.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
3.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
4.0 1 123 Rx d 8 FF 11 22 33 44 55 66 77
5.0 1 123 Rx d 8 AA 11 22 33 44 55 66 77
6.0 1 456 Rx d 1 00
7.0 1 456 Rx d 1 00
'''


def no_data_rules() -> list:
    """掉线与恢复各三条规则：不设保持时长、保持时长够、保持时长不够。参数: 无。返回: rules数组。异常: 无。"""
    lost = dict(rule_type='transition', from_condition='mode == 0xAA', to_no_data='mode')
    back = dict(rule_type='transition', from_no_data='mode', to_condition='mode == 0xAA')
    return [dict(lost, name='lost'), dict(lost, name='lost_3s', to_minimum_duration='3s'),
            dict(lost, name='lost_5s', to_minimum_duration='5s'),
            dict(back, name='back'), dict(back, name='back_after_4s', from_minimum_duration='4s'),
            dict(back, name='back_after_5s', from_minimum_duration='5s')]


class NoDataRuns(unittest.TestCase):
    """“无报文”作为起始或目标状态的实际运行（TRANSITION-01/A4）。

    数据一（GAP_ASC）：报文0x123在0、1秒为00，2、3秒为AA，之后停发，10秒恢复为AA，11秒00，12、13秒AA；
    别的报文一直有，记录到14秒；有效期3秒。手算：最后一帧3秒加有效期3秒，6秒判定为无报文；10秒恢复，
    无报文共4秒。13秒之后到记录结束只有1秒，没有再过期。
    数据二（EDGE_ASC）：0x123在2秒才出现，4秒来了一帧超出取值范围的FF，5秒之后停发，记录在7秒结束（5加3等于8，没到）。
    手算：这三种情况都不是无报文，掉线与恢复都没有结果。
    """

    def setUp(self):
        """建临时目录并写两份ASC。参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        (self.root / 'gap.asc').write_text(GAP_ASC, encoding='ascii')
        (self.root / 'edge.asc').write_text(EDGE_ASC, encoding='ascii')
        self._runs = 0

    def run_rules(self, path: str, signal: dict, *, backend: str = 'numpy') -> tuple[list, list, dict]:
        """运行六条无报文规则。参数: path为ASC文件名；signal为信号mode除name、field以外的设置；backend为计算后端。
        返回: (事件摘要, 事件表各行文字, 运行清单的run部分)。异常: 运行错误原样传出。"""
        self._runs += 1
        signals = [dict(dict(name='mode', field=dict(channel=1, frame_id='0x123', bits=dict(byte=0))), **signal)]
        content = dict(config_version=4, dataset=dict(name='no_data_run'), sources=[dict(paths=[path])], signals=signals,
                       rules=no_data_rules(), execution=dict(backend=backend))
        result = AnalysisRunner().run(AnalysisPlan.from_dict(content, base_dir=self.root), work_dir=self.root / f'work-{self._runs}')
        with result:
            events = sorted((row.rule_id, row.start_ns, row.confirmed_ns, row.end_ns, row.status) for row in result.iter_events())
            written = result.write(self.root / f'out-{self._runs}')
            table = next(item for item in written.output_files if item.name.startswith('event_results'))
            return events, table.read_text(encoding='utf-8-sig').splitlines(), result.run_manifest['run']

    def test_lost_and_back_with_both_backends(self):
        """掉线在判定时刻（6秒）、恢复在第一次更新（10秒）；保持时长从判定时刻起算。"""
        expected = sorted([
            ('lost', 6 * SECOND, 6 * SECOND, None, 'point'),
            # 无报文从6秒到10秒共4秒：要求3秒的算，结果是[6,9)；要求5秒的不算。
            ('lost_3s', 6 * SECOND, 6 * SECOND, 9 * SECOND, 'closed'),
            ('back', 10 * SECOND, 10 * SECOND, None, 'point'),
            # 恢复前无报文保持了4秒：要求4秒的算，结果是[6,10)；要求5秒的不算。
            ('back_after_4s', 6 * SECOND, 6 * SECOND, 10 * SECOND, 'closed'),
        ])
        for backend in ('reference', 'numpy'):
            # 有效期直接写3秒，或者写周期1秒（有效期按周期的三倍，同样是3秒），结果相同。
            for signal in (dict(valid_for='3s'), dict(period='1s')):
                with self.subTest(backend=backend, signal=signal):
                    events, table, manifest = self.run_rules('gap.asc', signal, backend=backend)
                    self.assertEqual(events, expected)
                    # 事件表在原有列之后多两列：跳转时刻；掉线的规则另有最后一次更新的时刻（6减3等于3秒）。
                    self.assertEqual(table, ['Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s),Last update (s)',
                                             '1,back,10,10,,instant,,10,',
                                             '2,back_after_4s,6,6,10,ended,,10,',
                                             '3,lost,6,6,,instant,,6,3',
                                             '4,lost_3s,6,6,9,ended,,6,3'])
                    lost = dict(jump_after_start_ns=0, last_update_before_jump_ns=3 * SECOND)
                    self.assertEqual(manifest['transition_times'], dict(
                        lost=lost, lost_3s=lost, lost_5s=lost, back=dict(jump_after_start_ns=0),
                        back_after_4s=dict(jump_after_start_ns=4 * SECOND), back_after_5s=dict(jump_after_start_ns=5 * SECOND)))
                    outcomes = {item['rule_id']: item['status'] for item in manifest['analysis_outcome']['rules']}
                    # 保持时长不够的两条：断了4秒是确定的事实，原因写“没有事件”，不写“数据不足”。
                    self.assertEqual((outcomes['lost_5s'], outcomes['back_after_5s']), ('no_event', 'no_event'))

    def test_late_start_invalid_value_and_end_of_recording_are_not_no_data(self):
        """信号晚出现、中间一帧取值无效、停发后记录很快结束：都不是无报文。"""
        events, table, manifest = self.run_rules('edge.asc', dict(valid_for='3s', valid_range=[0, 200]))
        self.assertEqual(events, [])
        # 没有任何事件时事件表只有表头（此时表头前面另带数据集等三列，是原有行为）；两个追加的列仍在最后。
        self.assertEqual(len(table), 1)
        self.assertTrue(table[0].endswith('Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s),Last update (s)'))
        # 本次没有发生掉线，最后一次更新与跳转时刻的差没有量到，清单里写null。
        self.assertEqual(manifest['transition_times']['lost'], dict(jump_after_start_ns=0, last_update_before_jump_ns=None))
        self.assertEqual({item['status'] for item in manifest['analysis_outcome']['rules']}, {'no_event'})


if __name__ == '__main__':
    unittest.main()
