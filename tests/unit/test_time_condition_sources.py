"""规则条件里引用时间：绝对时间的信号表与内存来源也能写time、time_of_day（TIME-COND-01/B4）。

2026-12-19 | [school] liuyaoze。
输入: 测试自己写的合成数据——15条记录，2026-07-03 15:59:06（+08:00）起每2秒一条，x依次为16、17、18、19、20、32、33、34、35、36、
    48、49、50、51、52，与随册三卷ASC的计数相同。四种时间列写进临时目录的信号表：带+08:00的ISO时间、不带时区的ISO时间、
    UTC秒数、相对秒数；内存来源用同样的时刻与数值。S14、S15另用随册三卷ASC（Docs/Current/examples/data/can/convert）。
输出: 对事件表起止与状态的断言（每例reference与默认后端，按列路径与逐组循环逐字相同），对各种写错的报错位置与原文的断言。
预期依据: 方案页第十二节第8小节的手算表（S1至S15、X1至X7）。2026-07-03 15:59:06（+08:00）是UTC秒数1783065546，记作E；
    绝对时间来源的分析时间就是UTC秒数（加time.offset），所以条件只写x >= 18时活动是[E+4, E+28)，15:59:13是E+7、15:59:21是E+15。
约束: 每次运行用全新的临时目录；随册数据只读。本机没有时区数据库，X7的地区名时区用自己写的tzinfo替身与直接调用检查函数核对。
"""

from dataclasses import replace
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError
from chronaxis.core.time_conditions import TimeComparison
from chronaxis.execution.time_cuts import SourceClock, rule_time_cuts
from chronaxis.planning.time_conditions import _check_records_constant
from test_time_condition_columns import both_paths
from test_time_condition_runs import VOLUMES

E = 1783065546  # 2026-07-03 15:59:06（+08:00）的UTC秒数。
SECONDS = [2 * index for index in range(15)]  # 各条记录距第一条的秒数。
VALUES = [16, 17, 18, 19, 20, 32, 33, 34, 35, 36, 48, 49, 50, 51, 52]  # 各条记录的x。
STILL = 'still active when the data ended'  # 数据结束时仍在进行的状态文字。
LOCAL = '2026-07-03 15:59:'  # 记录日期与分钟（+08:00），后接秒。


def clock_text(offset: int) -> str:
    """第一条记录之后offset秒的当地时刻（两位秒数）。参数: offset (int): 秒。返回: 例如'15:59:06'。异常: 无。"""
    return f'15:59:{6 + offset:02d}'


TIMES = {  # 四种时间列的写法：每条记录的时间单元格。
    'iso': [f'2026-07-03T{clock_text(second)}+08:00' for second in SECONDS],
    'naive': [f'2026-07-03T{clock_text(second)}' for second in SECONDS],
    'epoch': [str(E + second) for second in SECONDS],
    'rel': [str(second) for second in SECONDS],
}


def write_table(folder: Path, kind: str) -> Path:
    """把一种时间列的信号表写进临时目录。参数: folder (Path): 临时目录；kind (str): TIMES的键。返回: 文件路径。异常: 写文件错误。"""
    path = folder / f'sig_{kind}.csv'
    path.write_text('time,x\n' + ''.join(f'{time},{value}\n' for time, value in zip(TIMES[kind], VALUES)), encoding='utf-8')
    return path


def table_source(folder: Path, kind: str, **time: str) -> dict:
    """信号表来源tab。参数: folder (Path): 临时目录；kind (str): 时间列的写法；time: 来源时间设置的其余键（timezone、offset）。
    返回: 来源字典。异常: 写文件错误。说明: ISO两种写法unit为ISO8601，UTC秒数为s（都是absolute）；相对秒数为relative、s。"""
    settings = (dict(time_type='absolute', unit='ISO8601') if kind in ('iso', 'naive') else
                dict(time_type='absolute', unit='s') if kind == 'epoch' else dict(unit='s'))
    return dict(name='tab', source_type='signal_csv', path=str(write_table(folder, kind)), time_column='time', time=dict(settings, **time))


def memory_source(absolute: bool = True, **time: str) -> dict:
    """内存来源tab：绝对时间时行时间是带+08:00的ISO时间，相对时间时是秒数。参数: absolute (bool)；time: 时间设置的其余键。
    返回: 来源字典。异常: 无。"""
    rows = [dict(time=(TIMES['iso'][index] if absolute else f'{second}s'), values=dict(x=value))
            for index, (second, value) in enumerate(zip(SECONDS, VALUES))]
    settings = dict(time_type='absolute', unit='ISO8601') if absolute else dict(time_type='relative', unit='s')
    return dict(name='tab', source_type='memory', time=dict(settings, **time), rows=rows)


def config(source: dict, condition: str, *, backend: str = 'reference', **rule: str) -> dict:
    """一条condition_duration规则的配置（x的有效期3秒）。

    参数: source (dict): 来源；condition (str): 规则条件；backend (str): 计算后端；rule: 规则的其他键（time_source）。
    返回: 配置字典。异常: 无。
    """
    return dict(config_version=4, dataset=dict(name='sources'), sources=[source],
                signals=[dict(name='x', source='tab', field='x', unit='1', valid_for='3s')],
                rules=[dict(name='base', rule_type='condition_duration', condition=condition, **rule)],
                execution=dict(backend=backend, process_count=1))


def two_sources(folder: Path, condition: str, *, backend: str = 'reference', **rule: str) -> dict:
    """S14、S15的两个来源：随册三卷ASC（bus，absolute、+08:00、按先后读）与带+08:00的信号表（tab）；xa取ASC报文0x100第0字节。

    参数: folder (Path): 临时目录；condition (str): 规则条件；backend (str): 计算后端；rule: 规则的其他键（time_source）。
    返回: 配置字典。异常: 写文件错误。
    """
    bus = dict(name='bus', paths=[str(VOLUMES / f'vol{index}.asc') for index in (1, 2, 3)], file_merge='strict_validation',
               time=dict(time_type='absolute', timezone='+08:00'))
    content = config(table_source(folder, 'iso'), condition, backend=backend, **rule)
    content['sources'].insert(0, bus)
    content['signals'].insert(0, dict(name='xa', source='bus', unit='1', valid_for='3s',
                                      field=dict(channel=1, frame_id='0x100', bits=dict(byte=0))))
    return content


def spans(*items: tuple) -> list:
    """把手算的活动写成事件表的样子。参数: items (tuple): (起点秒, 终点秒, 状态)，秒数相对E，起点可以是写好的文字。
    返回: [(起点文字, 终点文字, 状态), ...]。异常: 无。"""
    return [(start if isinstance(start, str) else str(E + start), str(E + end), status) for start, end, status in items]


S1 = spans((7, 28, STILL))  # x >= 18且不早于15:59:13：[E+7, E+28)，数据结束时仍在进行。


class FixedLikeRegion(tzinfo):
    """地区名时区的替身：不说固定偏移（utcoffset(None)为None），具体日期按+08:00。本机没有时区数据库，用它代替Asia/Shanghai。"""

    def utcoffset(self, moment: 'datetime | None') -> 'timedelta | None':
        """参数: moment (datetime | None): 当地时刻。返回: 没有日期时None，有日期时8小时。异常: 无。"""
        return None if moment is None else timedelta(hours=8)

    def dst(self, moment: 'datetime | None') -> 'timedelta | None':
        """参数: moment (datetime | None): 当地时刻。返回: 没有夏令时，0或None。异常: 无。"""
        return None if moment is None else timedelta(0)

    def tzname(self, moment: 'datetime | None') -> str:
        """参数: moment (datetime | None): 当地时刻。返回: 'Asia/Shanghai'。异常: 无。"""
        return 'Asia/Shanghai'


class RecordsSourceTimeTests(unittest.TestCase):
    """S1至S15：绝对时间的信号表与内存来源上的time、time_of_day、elapsed；X1至X7：各种写错。"""

    def events(self, content: dict) -> list:
        """reference与默认后端各跑一次，每种后端按列路径与逐组循环逐字相同，读出事件表的起止与状态。

        参数: content (dict): 配置（execution.backend会被覆盖）。返回: [(Start (s), End (s), Status), ...]。异常: 结果不同时断言失败。
        """
        first = None
        for backend in ('reference', 'auto'):
            content = dict(content, execution=dict(content['execution'], backend=backend))
            columns, rows, _ = both_paths(content)
            self.assertEqual(columns, rows, backend)
            if first is None:
                first = columns
            else:
                self.assertEqual(columns, first)
        lines = first['event_results'].splitlines()
        header = lines[0].split(',')
        found = []
        for line in lines[1:]:
            cells = line.split(',')
            found.append(tuple(cells[header.index(name)] for name in ('Start (s)', 'End (s)', 'Status')))
        return found

    def rejected(self, content: dict, path: str, *phrases: str) -> None:
        """要求检查配置时报错，核对位置与说明里的语句。参数: content (dict)；path (str): 期望的配置位置；phrases (str): 说明里的语句。
        返回: None。异常: 没有报错或位置、说明不符时断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(content)
        text = str(caught.exception)
        self.assertIn(f'{path} [invalid_config]', text)
        for phrase in phrases:
            self.assertIn(phrase, text)

    def test_s1_to_s4_time_on_iso_tables(self):
        """S1至S4：ISO时间列上的time。常量带时区时以常量为准（S4），不带时按来源的time.timezone（S3）。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            cases = (('S1', table_source(folder, 'iso'), f'x >= 18 and time >= "{LOCAL}13+08:00"', S1),
                     ('S2', table_source(folder, 'iso'), f'x >= 18 and time < "{LOCAL}21+08:00"', spans((4, 15, 'ended'))),
                     ('S3', table_source(folder, 'naive', timezone='+08:00'), f'x >= 18 and time >= "{LOCAL}13"', S1),
                     ('S4', table_source(folder, 'iso'), 'x >= 18 and time >= "2026-07-03 07:59:13+00:00"', S1))
            for name, source, condition, expected in cases:
                with self.subTest(case=name):
                    self.assertEqual(self.events(config(source, condition)), expected)

    def test_s5_s6_time_of_day_by_the_source_time_zone(self):
        """S5、S6：time_of_day按来源的time.timezone取当地时刻（S6：15:59:13+08:00就是16:59:13+09:00）。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertEqual(self.events(config(table_source(folder, 'iso', timezone='+08:00'),
                                                'x >= 16 and (time_of_day >= "15:59:30" or time_of_day < "15:59:10")')),
                             spans((0, 4, 'ended'), (24, 28, STILL)))
            self.assertEqual(self.events(config(table_source(folder, 'iso', timezone='+09:00'), 'x >= 18 and time_of_day >= "16:59:13"')), S1)

    def test_s7_s8_s9_elapsed_strict_bound_and_offset(self):
        """S7：elapsed（原有功能）；S8：>的切点在常量之后1纳秒；S9：time.offset在常量对应的UTC时刻之后照加。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertEqual(self.events(config(table_source(folder, 'iso'), 'x >= 18 and elapsed >= 7')), S1)
            self.assertEqual(self.events(config(table_source(folder, 'iso'), f'x >= 18 and time > "{LOCAL}13+08:00"')),
                             spans((f'{E + 7}.000000001', 28, STILL)))
            self.assertEqual(self.events(config(table_source(folder, 'iso', offset='100s'), f'x >= 18 and time >= "{LOCAL}13+08:00"')),
                             spans((107, 128, STILL)))

    def test_s10_s11_utc_seconds(self):
        """S10、S11：时间列是UTC秒数。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertEqual(self.events(config(table_source(folder, 'epoch'), f'x >= 18 and time >= "{LOCAL}13+08:00"')), S1)
            self.assertEqual(self.events(config(table_source(folder, 'epoch', timezone='+08:00'), 'x >= 18 and time_of_day >= "15:59:13"')), S1)

    def test_s12_s13_memory_sources(self):
        """S12、S13：绝对时间的内存来源。参数: 无。返回: None。异常: 断言。"""
        self.assertEqual(self.events(config(memory_source(), f'x >= 18 and time >= "{LOCAL}13+08:00"')), S1)
        self.assertEqual(self.events(config(memory_source(timezone='+08:00'), 'x >= 18 and time_of_day < "15:59:21"')),
                         spans((4, 15, 'ended')))

    def test_s14_s15_with_a_can_source(self):
        """S14：两个来源、规则只用信号表的x，不写time_source时按信号表换算；S15：两个来源的信号都用，按哪个来源换算都得到同一段。

        参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertEqual(self.events(two_sources(folder, f'x >= 18 and time >= "{LOCAL}13+08:00"')), S1)
            for source, constant in (('tab', f'{LOCAL}13+08:00'), ('bus', f'{LOCAL}13')):
                with self.subTest(time_source=source):
                    self.assertEqual(self.events(two_sources(folder, f'x >= 18 and xa >= 18 and time >= "{constant}"', time_source=source)), S1)

    def test_only_time_does_not_need_the_first_record(self):
        """规则只比较time、time_of_day时，time_source的信号表即使不会被读取也能换算；比较了elapsed才要求它被读取。

        依据: 方案页第8小节“规则只比较time、time_of_day时，换算不需要第一条记录”。参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            folder = Path(folder)
            content = two_sources(folder, f'xa >= 18 and time >= "{LOCAL}13+08:00"', time_source='tab')
            content['signals'].pop()  # 去掉信号表的x：信号表不会被读取。
            self.assertEqual(self.events(content), S1)
            content = two_sources(folder, 'xa >= 18 and elapsed >= 7', time_source='tab')
            content['signals'].pop()
            report = AnalysisRunner().validate(AnalysisPlan.from_dict(content))
            self.assertFalse(report.valid)
            self.assertEqual(report.errors, ('base: elapsed is counted from the first record of time_source tab, which is a signal table, '
                                             'but no result of this config uses a signal of tab, so it is not read and its first record '
                                             'is not known; use a signal of tab in a condition or calculation, or set time_source to a '
                                             'source that is read',))

    def test_validate_and_explain_say_when_a_table_is_converted(self):
        """信号表：validate与explain写“运行开始时换算”（没有要打开的文件）；常量写了时区时注明按所写时区。

        参数: 无。返回: None。异常: 断言。
        """
        from chronaxis.configuration.explanation import explanation_text
        with TemporaryDirectory() as folder:
            plan = AnalysisPlan.from_dict(config(table_source(Path(folder), 'iso', timezone='+08:00'),
                                                 f'x >= 18 and time >= "{LOCAL}13+08:00" and time_of_day < "16:00"'))
        expected = (f'time >= {LOCAL}13+08:00 (recorded time, in the time zone written); '
                    'time_of_day < 16:00 (recorded local time of day, every day)')
        report = AnalysisRunner().validate(plan)
        self.assertTrue(report.valid)
        line = next(item for item in report.warnings if item.startswith('base: time conditions'))
        self.assertEqual(line, 'base: time conditions, read with the recorded times of source tab '
                               '(the analysis times are worked out when the run starts): ' + expected)
        text = explanation_text(plan, AnalysisRunner().explain(plan))
        self.assertIn('time conditions (recorded times of source tab, converted when the run starts): ' + expected, text)

    def test_x1_to_x4_wrong_writings_on_absolute_sources(self):
        """X1至X4：常量和来源都没有时区、没有时区却比较time_of_day、time只写时刻、写文件内秒数。参数: 无。返回: None。异常: 断言。"""
        where = '$.rules[0].condition'
        with TemporaryDirectory() as folder:
            source = table_source(Path(folder), 'iso')
            self.rejected(config(source, f'time >= "{LOCAL}13"'), where, f'"{LOCAL}13" has no time zone, and source tab sets none',
                          f'add a time zone after the time, for example {LOCAL}13+08:00, or set timezone in the time settings of source tab')
            self.rejected(config(source, 'time_of_day >= "15:59:13"'), where, 'time_of_day needs the local time of day, but source tab sets no time zone',
                          'set timezone in the time settings of source tab, for example timezone: "+08:00"')
            self.rejected(config(source, 'time >= "15:59:13"'), where, '"15:59:13" has only a time of day; source tab records dates and times',
                          'to compare only the time of day each day, use time_of_day')
            for constant in ('sig_iso.csv@3', '3'):
                with self.subTest(constant=constant):
                    self.rejected(config(source, f'time >= "{constant}"'), where,
                                  f'"{constant}" counts seconds within an ASC, BLF or MF4 file, but source tab is a signal table whose times are dates and times',
                                  'or compare elapsed (seconds since the first record)')

    def test_x5_x6_relative_sources_have_no_dates(self):
        """X5、X6：相对时间的信号表与内存来源比较time、time_of_day都报错，提示改用elapsed。参数: 无。返回: None。异常: 断言。"""
        where = '$.rules[0].condition'
        with TemporaryDirectory() as folder:
            for name, source, what in (('X5', table_source(Path(folder), 'rel'), 'a signal table'), ('X6', memory_source(False), 'a memory source')):
                for condition in (f'time >= "{LOCAL}13+08:00"', 'time_of_day >= "15:59:13"'):
                    with self.subTest(case=name, condition=condition):
                        kind = condition.split(' ')[0]
                        self.rejected(config(source, condition), where,
                                      f"{kind} needs dates and times, but source tab is {what} with relative times: "
                                      "they count from the source's own start and have no date",
                                      'compare elapsed (seconds since the first record) instead')

    def test_x7_time_of_day_needs_a_fixed_time_zone(self):
        """X7：time_of_day要固定时区。本机没有时区数据库，地区名在读配置时就报time zone not available，
        所以检查函数直接拿一个timezone_text改成Asia/Shanghai的来源核对；换算按地区名替身tzinfo核对time与time_of_day。

        参数: 无。返回: None。异常: 断言。
        """
        with TemporaryDirectory() as folder:
            plan = AnalysisPlan.from_dict(config(table_source(Path(folder), 'naive', timezone='+08:00'), 'x >= 18'))
        region = replace(plan.sources[0], timezone_text='Asia/Shanghai')
        moment = TimeComparison('time_of_day', 'ge', '15:59:13', 'clock', (15 * 3600 + 59 * 60 + 13) * 10**9)
        with self.assertRaises(PlanValidationError) as caught:
            _check_records_constant(moment, region, '$.rules[0].condition')
        self.assertIn('time_of_day needs a fixed time zone (UTC or ±HH:MM), but source tab sets Asia/Shanghai', str(caught.exception))
        # 换算：地区名时区下不带时区的日期时间按该地当天的偏移；time_of_day仍拒绝。
        clock = SourceClock('tab', utc=True, zone=FixedLikeRegion(), zone_text='Asia/Shanghai')
        time = TimeComparison('time', 'ge', f'{LOCAL}13', 'datetime')
        self.assertEqual(rule_time_cuts((time,), clock, '$').next_cut(0), (E + 7) * 10**9)
        with self.assertRaises(PlanValidationError):
            rule_time_cuts((moment,), clock, '$')


if __name__ == '__main__':
    unittest.main()
