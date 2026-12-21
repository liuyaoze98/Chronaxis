"""规则条件里引用时间的实际运行（TIME-COND-01/B1、B2）：方案页第十二节验收用例V1—V14的结果与实际走的路径。

2026-12-19 | [school] liuyaoze。
输入: 随册的三个合成ASC分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc（日期行依次是2026-07-03 15:59:06、
    15:59:16、15:59:26）；通道1的报文0x100每2秒一帧，第0字节x在15:59:06、08……34依次为16、17、18、19、20、32、33、34、35、36、48、49、50、51、52。
    V4b的late.asc由vol1.asc删去第一帧（0.000000 1  100）在临时目录生成。都是合成数据，不是车辆数据。
输出: 对事件报告Occurrences表里每次活动的起止记录时刻（clock两列）与状态的断言，V12a另核对事件表的确认时刻。
预期依据: Docs/Plans/TIME-COND-01.md第十二节的手算值（不是程序跑出的结果）。基线配置是“x >= 18、一次更新最多沿用3秒”，
    基线活动为[15:59:10, 15:59:34)，数据结束时仍在进行。
组合: 每个用例在relative下用reference与默认后端各跑一次，在absolute（+08:00）下用默认后端跑一次，三次的clock列必须相同；
    另挑几个用例用三个读取进程再跑一次。
约束: 每次运行用全新的临时目录；随册数据只读。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner

ROOT = Path(__file__).resolve().parents[2]  # 仓库根目录。
VOLUMES = ROOT / 'Docs' / 'Current' / 'examples' / 'data' / 'can' / 'convert'  # 三个合成ASC分卷。
ABSOLUTE = dict(time_type='absolute', timezone='+08:00')  # absolute、+08:00的来源时间声明。
STILL = 'still active when the data ended'  # 数据结束时仍在进行。
CUT = 'data interrupted'  # 信号过期而中断。


def clock(seconds: str) -> str:
    """15:59分里的某一秒写成事件报告的clock文字。参数: seconds (str): 例如'13.000'。返回: 例如'2026-07-03 15:59:13.000'。异常: 无。"""
    return '2026-07-03 15:59:' + seconds


def spans(*items: tuple) -> list:
    """把手算的活动写成待比较的形式。

    参数: items (tuple): 每项(起点秒文字, 终点秒文字或None, 状态)，秒指15:59分里的秒。
    返回: [(起点clock, 终点clock或'', 状态), ...]。异常: 无。
    """
    return [(clock(start), clock(end) if end is not None else '', status) for start, end, status in items]


def config(rule: dict, *, valid: str = '3s', files: tuple | None = None, time: dict | None = None,
           sources: list | None = None, backend: str = 'auto', processes: int = 1) -> dict:
    """拼验收基线配置（方案页第十二节），只换规则与几个开关。

    参数: rule (dict): 规则里除name以外的字段，rule_type省略为condition_duration；valid (str): 信号x的valid_for；
        files (tuple | None): 输入文件，省略为三个分卷；time (dict | None): 来源的时间声明，省略为relative；
        sources (list | None): 整个来源列表（V14两个来源时给出，信号x属于bus_a）；backend (str): 计算后端；
        processes (int): 读取进程上限。
    返回: 配置字典（打开事件报告）。异常: 无。
    """
    source = dict(paths=[str(path) for path in (files or tuple(VOLUMES / f'vol{index}.asc' for index in (1, 2, 3)))])
    if time is not None:
        source['time'] = time
    signal = dict(name='x', unit='1', valid_for=valid, field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))
    if sources is not None:
        signal['source'] = 'bus_a'
    return dict(config_version=4, dataset=dict(name='time_cond_accept'), sources=sources or [source], signals=[signal],
                rules=[dict(dict(name='base', rule_type='condition_duration'), **rule)],
                outputs=dict(event_report=True), execution=dict(backend=backend, process_count=processes))


def run(content: dict) -> tuple[list, list, list]:
    """运行并发布一次，读出事件报告的明细与事件表，并记下按列路径的判定。

    参数: content (dict): 配置字典。
    返回: ([(起点clock, 终点clock或'', 状态), ...], 事件表各行, column_session_reason每次返回的值)；判定为None表示走了按列路径。
    异常: 运行错误原样传出。
    做法: 明细表各列左对齐、列宽随内容变；按表头里各列名的位置切出起点clock、终点clock与状态。
    """
    from chronaxis.execution import column_session
    reasons = []
    original = column_session.column_session_reason

    def recorded(session):
        """调用原判定并记下结果。参数: session为会话。返回: 原判定结果。异常: 原判定的异常。"""
        reasons.append(original(session))
        return reasons[-1]

    with TemporaryDirectory(ignore_cleanup_errors=True) as folder, patch.object(column_session, 'column_session_reason', recorded):
        with AnalysisRunner().run(AnalysisPlan.from_dict(content), work_dir=Path(folder) / 'work') as result:
            written = result.write(Path(folder) / 'out')
            texts = {path.name.split('_2')[0]: path.read_text(encoding='utf-8-sig').splitlines() for path in written.output_files}
    report = texts['event_report']
    start = report.index('Occurrences') + 1
    header = report[start]
    status, starts_in, ends_in = header.index('status'), header.index('starts in'), header.index('ends in')
    first_clock, last_clock = header.index('clock'), header.rindex('clock')
    found = []
    for line in report[start + 1:]:
        if not line.strip():
            break
        found.append((line[first_clock:ends_in].strip(), line[last_clock:].strip(), line[status:starts_in].strip()))
    return found, texts['event_results'], reasons


# 用例名到(规则字段, 手算的活动, 其他配置选项)。手算值照方案页第十二节第3小节。
CASES = {
    'V1': (dict(condition='x >= 18 and time >= "2026-07-03 15:59:13"'), spans(('13.000', '34.000', STILL)), {}),
    'V2': (dict(condition='x >= 18 and time < "2026-07-03 15:59:21"'), spans(('10.000', '21.000', 'ended')), {}),
    'V3': (dict(condition='"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21" and x >= 18'), spans(('13.000', '21.000', 'ended')), {}),
    'V4': (dict(condition='elapsed >= 5 and x >= 18'), spans(('11.000', '34.000', STILL)), {}),
    'V5': (dict(condition='x >= 18 and elapsed < quantity(0.25, "min")'), spans(('10.000', '21.000', 'ended')), {}),
    'V6': (dict(condition='x >= 18 and time >= "vol2.asc@3" and time < "vol3.asc@1"'), spans(('19.000', '27.000', 'ended')), {}),
    'V7': (dict(condition='x >= 18 and "15:59:13" <= time_of_day < "15:59:21"'), spans(('13.000', '21.000', 'ended')), {}),
    'V8': (dict(condition='x >= 18 and (time_of_day < "15:59:13" or time_of_day >= "15:59:21")'),
           spans(('10.000', '13.000', 'ended'), ('21.000', '34.000', STILL)), {}),
    'V9': (dict(condition='"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21"'), spans(('13.000', '21.000', 'ended')), {}),
    'V10a': (dict(condition='x >= 18 and time >= "2026-07-03 15:59:14"'), spans(('14.000', '34.000', STILL)), {}),
    'V10b': (dict(condition='x >= 18 and time < "2026-07-03 15:59:16"'), spans(('10.000', '16.000', 'ended')), {}),
    # 一次更新只沿用1秒：基线是[10,11)、[12,13)……[32,33)共12次；11.5秒处信号已过期，未知且真仍是未知，不产生活动。
    'V11a': (dict(condition='x >= 18 and time >= "2026-07-03 15:59:11.5"'),
             spans(*((f'{second}.000', f'{second + 1}.000', CUT) for second in range(12, 33, 2))), dict(valid='1s')),
    'V11b': (dict(condition='x >= 18 and time >= "2026-07-03 15:59:10.5"'),
             spans(('10.500', '11.000', CUT), *((f'{second}.000', f'{second + 1}.000', CUT) for second in range(12, 33, 2))),
             dict(valid='1s')),
    'V11c': (dict(condition='x >= 18 and time < "2026-07-03 15:59:12.5"'),
             spans(('10.000', '11.000', CUT), ('12.000', '12.500', 'ended')), dict(valid='1s')),
    'V12a': (dict(condition='"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21" and x >= 18', minimum_duration='3s',
                  duration_comparison='>='), spans(('13.000', '21.000', 'ended')), {}),
    'V12b': (dict(condition='"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:15" and x >= 18', minimum_duration='3s',
                  duration_comparison='>='), [], {}),
    'V13a': (dict(rule_type='rising_edge', condition='x >= 18 and time >= "2026-07-03 15:59:13"'), spans(('13.000', None, 'instant')), {}),
    'V13b': (dict(rule_type='falling_edge', condition='x >= 18 and time < "2026-07-03 15:59:21"'), spans(('21.000', None, 'instant')), {}),
}


class TimeConditionRunTests(unittest.TestCase):
    """V1—V14的实际运行结果（单来源、条件里有信号的用例走按列路径）。"""

    def check(self, name: str, **options: object) -> list:
        """按一个用例的手算值核对一次运行，并核对实际走的路径。

        参数: name (str): 用例名；options (object): 交给config的配置选项（覆盖用例自带的）。
        返回: 事件表各行（供用例另核确认时刻）。异常: 结果与手算值不符、或没有走预期的路径时断言失败。
        路径: 时间条件由按列路径直接处理（TIME-COND-01/B2），判定应为None；只有V9例外——条件里没有信号，来源不按列块
            读取（原有的not_column_blocks），走逐组循环。
        """
        rule, expected, extra = CASES[name]
        found, table, reasons = run(config(rule, **dict(extra, **options)))
        self.assertEqual(found, expected)
        self.assertEqual(reasons, ['not_column_blocks' if name == 'V9' else None])
        return table

    def test_v1_to_v13_relative_and_absolute_on_both_backends(self):
        """V1—V13：relative下reference与默认后端、absolute下默认后端，起止记录时刻与状态都等于手算值。

        依据: 方案页第十二节第3小节；relative与absolute的clock列必须相同。参数: 无。返回: None。异常: 断言。
        """
        for name in CASES:
            for options in (dict(backend='reference'), dict(), dict(time=ABSOLUTE)):
                with self.subTest(case=name, **{key: str(value) for key, value in options.items()}):
                    self.check(name, **options)

    def test_v12a_is_confirmed_three_seconds_after_the_cut(self):
        """V12a：持续门槛3秒从切点15:59:13算起，确认时刻是15:59:16。

        依据: 方案页V12a。relative下分析时间0是15:59:06，确认在第10秒；absolute下是15:59:16 +08:00，即1783065556秒。
        参数: 无。返回: None。异常: 断言。
        """
        for options, confirmed in ((dict(), '10'), (dict(time=ABSOLUTE), '1783065556')):
            with self.subTest(time='absolute' if options else 'relative'):
                table = self.check('V12a', **options)
                header = table[0].split(',')
                self.assertEqual(table[1].split(',')[header.index('Confirmed (s)')], confirmed)

    def test_v4b_elapsed_counts_from_the_date_line(self):
        """V4b：late.asc（vol1.asc删去第一帧）只有一个文件，零点仍是日期行15:59:06：[15:59:11, 15:59:14)，数据结束时仍在进行。

        依据: 方案页V4b（若零点取第一条记录，会从12秒开始）。参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            lines = (VOLUMES / 'vol1.asc').read_text(encoding='utf-8').splitlines(keepends=True)
            late = Path(folder) / 'late.asc'
            late.write_text(''.join(line for line in lines if not line.strip().startswith('0.000000 1  100')), encoding='utf-8')
            for options in (dict(backend='reference'), dict(), dict(time=ABSOLUTE)):
                with self.subTest(**{key: str(value) for key, value in options.items()}):
                    found, _, reasons = run(config(dict(condition='elapsed >= 5 and x >= 18'), files=(late,), **options))
                    self.assertEqual(found, spans(('11.000', '14.000', STILL)))
                    self.assertEqual(reasons, [None])

    def test_v14_time_source_with_two_sources(self):
        """V14：bus_a只有vol1.asc、bus_b只有vol2.asc，条件只有时间、按bus_b换算：[15:59:19, 15:59:24)，数据结束时仍在进行。

        依据: 方案页V14；条件里只有时间时，条件在整个会话范围内已知。参数: 无。返回: None。异常: 断言。
        """
        sources = [dict(name='bus_a', paths=[str(VOLUMES / 'vol1.asc')], time=ABSOLUTE),
                   dict(name='bus_b', paths=[str(VOLUMES / 'vol2.asc')], time=ABSOLUTE)]
        for backend in ('reference', 'auto'):
            with self.subTest(backend=backend):
                found, _, reasons = run(config(dict(condition='time >= "vol2.asc@3"', time_source='bus_b'), sources=sources, backend=backend))
                self.assertEqual(found, spans(('19.000', '24.000', STILL)))
                # 两个来源：按列路径只接一个来源（原有限制sources），与时间条件无关。
                self.assertEqual(reasons, ['sources'])

    def test_memory_source_counts_elapsed_from_the_first_record(self):
        """内存来源只能用elapsed，零点是第一条记录：每秒一行、mode依次为0至4，条件mode >= 1 and elapsed >= 2.5。

        依据: 决定9、17。记录从0秒起时mode从1秒起不小于1，elapsed 2.5在2.5秒，活动[2.5, 4)；记录从1秒起时零点是1秒，
        mode从2秒起不小于1，elapsed 2.5在3.5秒，活动[3.5, 5)；两种都在数据结束时仍在进行。内存来源没有文件，
        这里核对事件表的分析时间。参数: 无。返回: None。异常: 断言。
        """
        for first, expected in ((0, '1,r,2.5,2.5,4,still active when the data ended,missing'),
                                (1, '1,r,3.5,3.5,5,still active when the data ended,missing')):
            rows = [dict(time=f'{first + second}s', values=dict(mode=second)) for second in range(5)]
            content = dict(config_version=4, dataset=dict(name='memory'),
                           sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
                           signals=[dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s')],
                           rules=[dict(name='r', rule_type='condition_duration', condition='mode >= 1 and elapsed >= 2.5')])
            for backend in ('reference', 'numpy'):
                with self.subTest(first=first, backend=backend), TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                    content['execution'] = dict(backend=backend)
                    with AnalysisRunner().run(AnalysisPlan.from_dict(content), work_dir=Path(folder) / 'work') as result:
                        written = result.write(Path(folder) / 'out')
                        table = next(path for path in written.output_files if path.name.startswith('event_results'))
                        self.assertEqual(table.read_text(encoding='utf-8-sig').splitlines()[1], expected)

    def test_three_reading_processes_give_the_same_results(self):
        """三个读取进程（--process-count 3）：几个代表用例的结果与手算值相同。参数: 无。返回: None。异常: 断言。"""
        for name in ('V1', 'V6', 'V8', 'V9', 'V11c', 'V13a'):
            with self.subTest(case=name):
                self.check(name, processes=3)


class TimeConditionPathTests(unittest.TestCase):
    """路径选择：带时间条件的规则由按列路径直接处理；不带时间条件的配置不读文件开头、按原路径执行。"""

    def test_time_rules_stay_on_the_column_path(self):
        """同一基线配置：写不写时间条件，按列路径都能处理（判定为None）。依据: TIME-COND-01/B2。参数: 无。返回: None。异常: 断言。"""
        self.assertEqual(run(config(dict(condition='x >= 18')))[2], [None])
        self.assertEqual(run(config(CASES['V1'][0]))[2], [None])

    def test_rules_without_time_read_no_file_starts(self):
        """不带时间条件的配置不读任何文件的第一条报文来换算时间，结果与基线相同。

        依据: B1要求“没有时间比较的规则不产生任何候选、不读任何文件开头”；基线活动[15:59:10, 15:59:34)。
        参数: 无。返回: None。异常: 断言。
        """
        with patch('chronaxis.execution.time_cuts.read_source_clock', side_effect=AssertionError('no time cuts without time conditions')):
            found, _, reasons = run(config(dict(condition='x >= 18')))
        self.assertEqual(found, spans(('10.000', '34.000', STILL)))
        self.assertEqual(reasons, [None])

    def test_validate_explain_and_run_state_how_time_rules_run(self):
        """validate的说明、run的摘要都写明时间比较与“在切点上补查”，不再说退回按列路径。参数: 无。返回: None。异常: 断言。"""
        from chronaxis.planning.reports import time_condition_messages
        plan = AnalysisPlan.from_dict(config(CASES['V1'][0]))
        report = AnalysisRunner().validate(plan)
        self.assertEqual(report.capability_status['time_conditions'], 'implemented')
        notes = time_condition_messages(plan)
        self.assertEqual(notes, ['base: time conditions, read with the recorded times of source source_1 (the analysis times are worked '
                                 'out when the files are opened): time >= 2026-07-03 15:59:13 (recorded local time)',
                                 'Rules with time conditions are checked again at each time written in them, so an activity starts '
                                 'and ends exactly at that time even without a frame there.'])
        self.assertTrue(set(notes) <= set(report.warnings))
        self.assertFalse(any('column path' in item for item in report.warnings))
        self.assertEqual(time_condition_messages(AnalysisPlan.from_dict(config(dict(condition='x >= 18')))), [])


if __name__ == '__main__':
    unittest.main()
