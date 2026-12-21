"""规则条件里引用时间在按列路径上的差分核对（TIME-COND-01/B2）：同一份配置分别走按列路径与逐组循环，写出的结果逐字相同。

2026-12-19 | [school] liuyaoze。
输入: 随册的三个合成ASC分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc（日期行15:59:06、16、26；
    通道1报文0x100每2秒一帧，第0字节x从16起），以及测试里写的内存来源；都是合成数据。
输出: 对两条路径写出的事件表、事件报告（含事件范围计算项的列）逐字相同的断言，以及按列路径确实被选中的断言。
预期依据: 逐组循环在B1已按方案页手算值验收（test_time_condition_runs）；这里要求按列路径与它逐字相同。
覆盖: 方案页V1—V13与V4b；切点在会话起点（15:59:06）与末尾（15:59:34）的写法；两帧之间连着几个切点；切点落在信号过期期间
    （有效期1秒）；time_of_day被另一条件遮住；>与<=；防抖、迟滞、开始结束、跳转（含保持时长）、起始窗口、门槛用>；
    几条规则加事件范围计算项；内存来源的elapsed；三个读取进程。
做法: 逐组循环用按列路径的内部开关（column_session.COLUMN_SESSION）关掉得到；每次运行用全新的临时目录。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import column_session
from test_time_condition_runs import ABSOLUTE, CASES, VOLUMES, config

LOCAL = '2026-07-03 15:59:'  # 记录日期与分钟，后接秒。

# 方案页之外的写法：规则字段（rule_type省略为condition_duration）。
EDGES = {
    'start_ge': dict(condition=f'x >= 18 or time >= "{LOCAL}06"'),
    'start_rise': dict(rule_type='rising_edge', condition=f'x >= 18 and time >= "{LOCAL}06"'),
    'start_rise_initial': dict(rule_type='rising_edge', condition=f'x >= 18 or time >= "{LOCAL}06"', emit_initial=True),
    'end_lt': dict(condition=f'x >= 18 and time < "{LOCAL}34"'),
    'end_le': dict(condition=f'x >= 18 and time <= "{LOCAL}34"'),
    'end_fall': dict(rule_type='falling_edge', condition=f'x >= 18 and time < "{LOCAL}34"'),
    'many_cuts': dict(condition=f'x >= 18 and ("{LOCAL}10.2" <= time < "{LOCAL}10.4" or "{LOCAL}10.6" <= time < "{LOCAL}10.8" '
                                f'or "{LOCAL}11.1" <= time < "{LOCAL}11.9")'),
    'tod_masked': dict(condition='x >= 100 and time_of_day >= "15:59:13"'),
    'gt_le': dict(condition=f'x >= 18 and time > "{LOCAL}13" and time <= "{LOCAL}21"'),
    'debounce': dict(rule_type='debounce', condition=f'x >= 18 and time >= "{LOCAL}13"', enter_delay='1s', exit_delay='500ms'),
    'hysteresis': dict(rule_type='hysteresis', enter_condition=f'x >= 18 and time >= "{LOCAL}13"',
                       exit_condition=f'x < 18 or time < "{LOCAL}13"'),
    'start_end': dict(rule_type='start_end', start_condition=f'x >= 18 and time >= "{LOCAL}13"', end_condition='time_of_day >= "15:59:21"'),
    'transition': dict(rule_type='transition', from_condition=f'time < "{LOCAL}13"', to_condition=f'time >= "{LOCAL}13" and x >= 18'),
    'transition_hold': dict(rule_type='transition', from_condition=f'time < "{LOCAL}13"', to_condition=f'time >= "{LOCAL}13" and x >= 18',
                            from_minimum_duration='2s', to_minimum_duration='3s'),
    'start_only': dict(rule_type='start_only', condition=f'x >= 18 and time >= "{LOCAL}13"', window_duration='2s'),
    'threshold_gt': dict(condition=f'"{LOCAL}13" <= time < "{LOCAL}21" and x >= 18', minimum_duration='3s', duration_comparison='>'),
}


def both_paths(content: dict) -> tuple[dict, dict, list]:
    """同一份配置分别走按列路径与逐组循环，读出写出的结果文件。

    参数: content (dict): 配置字典。
    返回: (按列路径的{文件种类: 全文}, 逐组循环的{文件种类: 全文}, 按列路径运行时column_session_reason的判定list)。
    异常: 运行错误原样传出。运行清单含运行编号与时间，不比较。
    """
    found = []
    for columns in (True, False):
        reasons = []
        original = column_session.column_session_reason

        def recorded(session):
            """调用原判定并记下结果。参数: session为会话。返回: 原判定结果。异常: 原判定的异常。"""
            reasons.append(original(session))
            return reasons[-1]

        with TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
                patch.object(column_session, 'COLUMN_SESSION', columns), patch.object(column_session, 'column_session_reason', recorded):
            with AnalysisRunner().run(AnalysisPlan.from_dict(content), work_dir=Path(folder) / 'work') as result:
                written = result.write(Path(folder) / 'out')
                texts = {path.name.split('_2')[0]: path.read_text(encoding='utf-8-sig') for path in written.output_files}
        found.append((texts, reasons))
    return found[0][0], found[1][0], found[0][1]


class TimeConditionColumnTests(unittest.TestCase):
    """按列路径与逐组循环逐字相同，并且确实走了按列路径。"""

    def same(self, content: dict, path: str | None = None) -> dict:
        """核对一份配置两条路径的结果相同、按列路径的判定符合预期。

        参数: content (dict): 配置字典；path (str | None): 预期的column_session_reason（None表示走按列路径）。
        返回: 按列路径写出的{文件种类: 全文}。异常: 不相同或路径不符时断言失败。
        """
        columns, rows, reasons = both_paths(content)
        self.assertEqual(sorted(columns), sorted(rows))
        for kind in columns:
            self.assertEqual(columns[kind], rows[kind], kind)
        self.assertEqual(reasons, [path])
        return columns

    def test_plan_cases_v1_to_v13(self):
        """V1—V13：relative配reference、absolute配NumPy，两条路径逐字相同；V9条件里没有信号，原有限制下不走按列路径。

        参数: 无。返回: None。异常: 断言。
        """
        for name, (rule, _, extra) in CASES.items():
            for options in (dict(backend='reference'), dict(backend='numpy', time=ABSOLUTE)):
                with self.subTest(case=name, backend=options['backend']):
                    self.same(config(rule, **dict(extra, **options)), 'not_column_blocks' if name == 'V9' else None)

    def test_v4b_single_file_elapsed(self):
        """V4b（late.asc：vol1.asc删去第一帧）两条路径相同。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            lines = (VOLUMES / 'vol1.asc').read_text(encoding='utf-8').splitlines(keepends=True)
            late = Path(folder) / 'late.asc'
            late.write_text(''.join(line for line in lines if not line.strip().startswith('0.000000 1  100')), encoding='utf-8')
            for backend in ('reference', 'numpy'):
                with self.subTest(backend=backend):
                    self.same(config(dict(condition='elapsed >= 5 and x >= 18'), files=(late,), backend=backend))

    def test_edge_writings_and_rule_types(self):
        """切点在会话起点与末尾、两帧之间连着几个切点、切点落在信号过期期间、被遮住的time_of_day、>与<=、
        各种规则类型：有效期3秒配reference（relative），有效期1秒配NumPy（absolute），两条路径逐字相同。

        参数: 无。返回: None。异常: 断言。
        """
        for name, rule in EDGES.items():
            for options in (dict(backend='reference'), dict(backend='numpy', time=ABSOLUTE, valid='1s')):
                with self.subTest(case=name, backend=options['backend']):
                    self.same(config(rule, **options))

    def test_several_rules_with_event_scoped_calculations(self):
        """三条规则加三项事件范围计算项（时长、积分、最大值）：事件表连同计算项的列两条路径逐字相同。

        依据: 规则r的活动[15:59:13, 15:59:34)上x的积分为19×1 + 2×(20+32+33+34+35+36+48+49+50+51) = 795。
        参数: 无。返回: None。异常: 断言。
        """
        for options in (dict(backend='reference'), dict(backend='numpy', time=ABSOLUTE)):
            with self.subTest(backend=options['backend']):
                content = config(dict(condition=f'x >= 18 and time >= "{LOCAL}13"'), **options)
                content['rules'] += [dict(name='second', rule_type='condition_duration', condition='elapsed >= 5 and x < 34'),
                                     dict(name='edge', rule_type='rising_edge', condition='x >= 18 and time_of_day >= "15:59:21"')]
                content['calculations'] = [dict(name='dur', operation='duration', scope={'rule': 'base'}, condition='True'),
                                           dict(name='xmax', operation='sample_maximum', expr='x', scope={'rule': 'second'}),
                                           dict(name='xint', operation='integral', expr='x', scope={'rule': 'base'}, unit='1*s')]
                table = self.same(content)['event_results'].splitlines()
                header = table[1 if table[0].startswith('Dataset') else 0].split(',')
                first = next(line.split(',') for line in table if ',base,' in line)
                self.assertEqual(first[header.index('xint (s)')], '795.0')

    def test_memory_source_on_the_column_path(self):
        """内存来源（elapsed零点是第一条记录）：按列路径在规则开始时取得首端，与逐组循环相同。参数: 无。返回: None。异常: 断言。"""
        rows = [dict(time=f'{1 + second}s', values=dict(mode=second)) for second in range(5)]
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                content = dict(config_version=4, dataset=dict(name='memory'),
                               sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
                               signals=[dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s')],
                               rules=[dict(name='r', rule_type='condition_duration', condition='mode >= 1 and elapsed >= 2.5')],
                               execution=dict(backend=backend))
                self.assertEqual(self.same(content)['event_results'].splitlines()[1], '1,r,3.5,3.5,5,still active when the data ended,missing')

    def test_three_reading_processes(self):
        """三个读取进程时两条路径仍逐字相同。参数: 无。返回: None。异常: 断言。"""
        for rule in (CASES['V1'][0], CASES['V8'][0], EDGES['transition']):
            with self.subTest(rule=str(rule)):
                self.same(config(rule, processes=3))


if __name__ == '__main__':
    unittest.main()
