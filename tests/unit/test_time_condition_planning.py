"""规则条件里引用时间（TIME-COND-01/A1）：time、elapsed、time_of_day的编译、常量与来源的核对、保留名、time_source、
validate与explain的列出，以及方案页第十二节V15的八组写错（run的临时拦截已在B1去掉，实际运行见test_time_condition_runs）。

2026-12-19 | [school] liuyaoze。
输入: 测试里拼的配置字典。ASC来源引用随册的三个合成分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc，
    原始报文CSV来源引用examples/m3_text_input里的合成表与DBC，另有内存来源；都不是车辆数据。
输出: 对编译出的时间比较节点、RulePlan.time_source、报告文字的断言，以及各种写错时报错位置、错误码与说明文字的断言。
预期依据: Docs/Decisions/TIME-COND-01.md的13条决定与Docs/Plans/TIME-COND-01.md第四、五、十二节。
约束: 只编译计划，不运行分析；只有“展开默认值”与高性能积分器两项往临时目录写配置文件。
"""

from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError
from chronaxis.configuration.explanation import explanation_text
from chronaxis.core.time_conditions import TimeComparison, misplaced_time_comparison, time_comparisons

ROOT = Path(__file__).resolve().parents[2]  # 仓库根目录。
VOLUMES = ROOT / 'Docs' / 'Current' / 'examples' / 'data' / 'can' / 'convert'  # 三个合成ASC分卷。
TEXT_INPUT = ROOT / 'examples' / 'm3_text_input'  # 合成的原始报文CSV与DBC。
SECOND = 10**9  # 一秒的纳秒数。


def asc_config(condition: str, *, rule: dict | None = None, files: tuple = ('vol1.asc', 'vol2.asc', 'vol3.asc')) -> dict:
    """拼一份验收基线配置（方案页第十二节）：三个ASC分卷、按位取第0字节的信号x、一条持续条件规则。

    参数: condition (str): 规则的condition；rule (dict | None): 整条规则（给出时代替默认的持续条件规则）；
        files (tuple): 输入的分卷文件名。
    返回: 配置字典。异常: 无。
    """
    return dict(config_version=4, dataset=dict(name='time_cond'),
                sources=[dict(paths=[str(VOLUMES / name) for name in files])],
                signals=[dict(name='x', unit='1', valid_for='3s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))],
                rules=[rule or dict(name='base', rule_type='condition_duration', condition=condition)])


def two_source_config(condition: str, **rule) -> dict:
    """拼方案页V14的两个来源：bus_a只有vol1.asc，bus_b只有vol2.asc，都是absolute、+08:00；信号x来自bus_a。

    参数: condition (str): 规则条件；rule: 规则的其他字段（例如time_source）。返回: 配置字典。异常: 无。
    """
    time = dict(time_type='absolute', timezone='+08:00')
    return dict(config_version=4, dataset=dict(name='two'),
                sources=[dict(name='bus_a', paths=[str(VOLUMES / 'vol1.asc')], time=time),
                         dict(name='bus_b', paths=[str(VOLUMES / 'vol2.asc')], time=time)],
                signals=[dict(name='x', source='bus_a', unit='1', valid_for='3s',
                              field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))],
                rules=[dict(name='r', rule_type='condition_duration', condition=condition, **rule)])


def memory_config(condition: str) -> dict:
    """拼一份内存来源配置：每秒一行的整数信号mode。

    参数: condition (str): 规则条件。返回: 配置字典。异常: 无。
    """
    rows = [dict(time=f'{second}s', values=dict(mode=second)) for second in range(5)]
    return dict(config_version=4, dataset=dict(name='memory'),
                sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
                signals=[dict(name='mode', source='mem', field='mode', dtype='int64', unit='1', valid_for='3s')],
                rules=[dict(name='r', rule_type='condition_duration', condition=condition)])


def csv_config(condition: str, time_format: str, *, timezone: str | None = None) -> dict:
    """拼一份原始报文CSV来源配置（取自examples/m3_text_input/csv-plan.json），只换时间列写法与规则条件。

    参数: condition (str): 规则条件；time_format (str): 'numeric'、'clock'或'iso8601'；
        timezone (str | None): ISO时间列补的时区，省略为不写。
    返回: 配置字典。异常: 无。
    """
    original = json.loads((TEXT_INPUT / 'csv-plan.json').read_text(encoding='utf-8'))
    source = deepcopy(original['sources'][0])
    source['path'] = str(TEXT_INPUT / 'sample.csv')
    source['dbc_by_channel'] = {'1': str(TEXT_INPUT / 'sample.dbc')}
    source['reader']['time_format'] = time_format
    if time_format == 'iso8601':
        source['time'] = dict(time_type='absolute', unit='ISO8601', **({'timezone': timezone} if timezone else {}))
    elif time_format == 'clock':
        source['time'] = dict(time_type='relative', unit='s', clock='synthetic_clock')
    return dict(config_version=4, dataset=dict(name='csv'), sources=[source], signals=original['signals'],
                rules=[dict(name='r', rule_type='condition_duration', condition=condition)])


class TimeConditionPlanningTests(unittest.TestCase):
    """时间比较在计划编译阶段的全部行为；每个用例各自编译独立计划。"""

    def rejected(self, config: dict, path: str, *phrases: str, code: str = 'invalid_config') -> PlanValidationError:
        """要求编译被拒绝，核对报错位置、错误码与说明里的关键语句。

        参数: config (dict): 配置字典；path (str): 期望的配置位置；phrases (str): 说明里必须出现的语句；
            code (str): 期望的错误码。
        返回: 捕获的PlanValidationError。异常: 没有被拒绝或位置、错误码、说明不符时断言失败。
        """
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config)
        text = str(caught.exception)
        self.assertIn(f'{path} [{code}]', text)
        for phrase in phrases:
            self.assertIn(phrase, text)
        return caught.exception

    def test_comparison_compiles_to_a_known_bool_node_without_signal_dependencies(self):
        """time >= 常量编成time_compare节点：布尔、单位1、不依赖信号；规则的依赖只有信号x，来源按x推定。

        依据: 决定6（总是已知）与方案页第六节（编译成节点，记种类、比较符、常量）。参数: 无。返回: None。异常: 断言。
        """
        rule = AnalysisPlan.from_dict(asc_config('x >= 18 and time >= "2026-07-03 15:59:13"')).rules[0]
        node = rule.condition.root.args[1]
        self.assertEqual((node.operator, node.dtype.value, node.unit, node.unit_status, node.aliases, node.constant),
                         ('time_compare', 'bool', '1', 'verified', (), False))
        self.assertEqual(node.value, TimeComparison('time', 'ge', '2026-07-03 15:59:13', 'datetime'))
        self.assertEqual(rule.dependencies, ('x',))
        self.assertEqual(rule.time_source, 'source_1')
        self.assertEqual(rule.time_comparisons, (node.value,))

    def test_constant_on_the_left_reverses_the_operator_and_chains_expand_to_and(self):
        """常量写在左边时比较符反过来；连写展开成“且”，连写里不含时间名的一对仍按普通比较编译。

        依据: 方案页第四节规则1。参数: 无。返回: None。异常: 断言。
        """
        rule = AnalysisPlan.from_dict(asc_config('"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21" and x >= 18')).rules[0]
        self.assertEqual([(item.operator, item.text) for item in rule.time_comparisons],
                         [('ge', '2026-07-03 15:59:13'), ('lt', '2026-07-03 15:59:21')])
        chain = rule.condition.root.args[0]
        self.assertEqual((chain.operator, [arg.operator for arg in chain.args]), ('and', ['time_compare', 'time_compare']))
        # x < 30 < elapsed：第一对是信号比较，第二对是elapsed > 30。
        mixed = AnalysisPlan.from_dict(asc_config('x < 30 < elapsed')).rules[0]
        self.assertEqual([arg.operator for arg in mixed.condition.root.args], ['int_literal_lt', 'time_compare'])
        self.assertEqual(mixed.time_comparisons, (TimeComparison('elapsed', 'gt', '30', 'seconds', 30 * SECOND),))

    def test_elapsed_constants_are_seconds_or_quantity_in_whole_nanoseconds(self):
        """elapsed的常量：秒数（整数、小数、负数）或quantity(数, 时间单位)，都换成整数纳秒。

        依据: 决定2（秒，别的单位用quantity）；0.25 min = 15 s（V5）。参数: 无。返回: None。异常: 断言。
        """
        for text, expected, written in (('5', 5 * SECOND, '5'), ('0.5', SECOND // 2, '0.5'), ('-1', -SECOND, '-1'),
                                        ('quantity(0.25, "min")', 15 * SECOND, '15'), ('quantity(1500, "ms")', 3 * SECOND // 2, '1.5'),
                                        ('quantity(2, "h")', 7200 * SECOND, '7200')):
            with self.subTest(text=text):
                comparison = AnalysisPlan.from_dict(asc_config(f'elapsed < {text}')).rules[0].time_comparisons[0]
                self.assertEqual((comparison.value_ns, comparison.text, comparison.form), (expected, written, 'seconds'))
        self.rejected(asc_config('elapsed > 1.0000000001'), '$.rules[0].condition', 'more than 9 decimal places')
        self.rejected(asc_config('elapsed > quantity(1, "A")'), '$.rules[0].condition', 'must use a time unit')
        self.rejected(asc_config('elapsed > quantity(1, "parsec")'), '$.rules[0].condition', 'registered unit')
        self.rejected(asc_config('elapsed > quantity(x, "s")'), '$.rules[0].condition', 'must be a number')

    def test_time_of_day_constants_follow_the_range_clock_rules(self):
        """time_of_day的常量：时:分、时:分:秒（可带小数），写am/pm按12小时制；换成当天零点起的纳秒。

        依据: 决定2与can convert --range的时刻写法。参数: 无。返回: None。异常: 断言。
        """
        for text, expected in (('08:00', 8 * 3600 * SECOND), ('15:59:13.5', (15 * 3600 + 59 * 60 + 13) * SECOND + SECOND // 2),
                               ('4:02:30 pm', (16 * 3600 + 2 * 60 + 30) * SECOND), ('12:00 am', 0)):
            with self.subTest(text=text):
                comparison = AnalysisPlan.from_dict(asc_config(f'time_of_day >= "{text}"')).rules[0].time_comparisons[0]
                self.assertEqual((comparison.value_ns, comparison.form), (expected, 'clock'))
        self.rejected(asc_config('time_of_day >= "2026-07-03 08:00"'), '$.rules[0].condition', 'without a date')
        self.rejected(asc_config('time_of_day >= "8 o\'clock"'), '$.rules[0].condition', 'cannot read the time of day')

    def test_time_forms_on_asc_sources(self):
        """ASC来源的time常量：带日期的日期时间、文件名@秒数（文件须是本来源的输入）、只有一个文件时的秒数。

        依据: 决定2与--range的写法；V6的vol2.asc@3、vol3.asc@1。参数: 无。返回: None。异常: 断言。
        """
        rule = AnalysisPlan.from_dict(asc_config('x >= 18 and time >= "vol2.asc@3" and time < "vol3.asc@1"')).rules[0]
        self.assertEqual([(item.form, item.text) for item in rule.time_comparisons], [('stamp', 'vol2.asc@3'), ('stamp', 'vol3.asc@1')])
        # 文件名不分大小写，与--range相同。
        AnalysisPlan.from_dict(asc_config('time >= "VOL2.ASC@3"'))
        single = AnalysisPlan.from_dict(asc_config('time >= "3"', files=('vol1.asc',))).rules[0]
        self.assertEqual(single.time_comparisons[0].form, 'seconds')

    def test_every_rule_type_accepts_time_in_each_condition_field(self):
        """有条件字段的八种规则，每个条件字段都能写时间；window_delta的signal不能写，也不收time_source。

        依据: 决定5（所有规则的条件字段）。参数: 无。返回: None。异常: 断言。
        """
        late = 'time >= "2026-07-03 15:59:13"'
        cases = (dict(rule_type='condition_duration', condition=f'x > 1 and {late}'),
                 dict(rule_type='rising_edge', condition=f'x > 1 and {late}'),
                 dict(rule_type='falling_edge', condition=f'x > 1 and {late}'),
                 dict(rule_type='start_only', condition=f'x > 1 and {late}', window_duration='1s'),
                 dict(rule_type='debounce', condition=f'x > 1 and {late}'),
                 dict(rule_type='hysteresis', enter_condition=f'x > 20 and {late}', exit_condition='x < 10 or elapsed >= 20'),
                 dict(rule_type='start_end', start_condition=f'x > 20 and {late}', end_condition='time_of_day >= "15:59:30"'),
                 dict(rule_type='transition', from_condition='x < 20', to_condition=f'x >= 20 and {late}'))
        for rule in cases:
            with self.subTest(rule_type=rule['rule_type']):
                plan = AnalysisPlan.from_dict(asc_config('', rule=dict(name='r', **rule)))
                self.assertTrue(plan.rules[0].time_comparisons)
                self.assertEqual(plan.rules[0].time_source, 'source_1')
        hysteresis = AnalysisPlan.from_dict(asc_config('', rule=dict(name='r', **cases[5]))).rules[0]
        self.assertEqual([item.kind for item in hysteresis.time_comparisons], ['time', 'elapsed'])
        delta = dict(name='r', rule_type='window_delta', signal='x', window='2s', direction='rise', threshold=1)
        self.rejected(asc_config('', rule=dict(delta, signal='x + elapsed')), '$.rules[0].signal', 'can only be used in rule conditions')
        self.rejected(asc_config('', rule=dict(delta, time_source='source_1')), '$.rules[0].time_source', code='unknown_field')

    def test_rules_without_time_are_unchanged(self):
        """不写时间的规则：time_source为None，没有时间比较，报告里没有时间的说明与能力项。

        依据: 并入前正式分支行为不变（决定“开工”一节）。参数: 无。返回: None。异常: 断言。
        """
        plan = AnalysisPlan.from_dict(asc_config('x >= 18'))
        self.assertEqual((plan.rules[0].time_source, plan.rules[0].time_comparisons), (None, ()))
        report = AnalysisRunner().validate(plan)
        self.assertNotIn('time_conditions', report.capability_status)
        self.assertFalse([item for item in report.warnings if 'time condition' in item.lower()])

    def test_validate_and_explain_list_every_time_comparison(self):
        """validate的说明与explain的规则行逐个列出时间比较，注明打开文件时才换算与执行方式；能力状态为implemented（B1起逐组路径能执行）。

        依据: 方案页第六节（validate、explain列出每个时间比较，explain不读日志）。参数: 无。返回: None。异常: 断言。
        """
        plan = AnalysisPlan.from_dict(asc_config('x >= 18 and "2026-07-03 15:59:13" <= time < "vol3.asc@1" and elapsed >= 2 '
                                                 'and time_of_day < "16:00"'))
        expected = ['time >= 2026-07-03 15:59:13 (recorded local time)', 'time < vol3.asc@1 (1 s into vol3.asc)',
                    'elapsed >= 2 s (time since the recording started)', 'time_of_day < 16:00 (recorded local time of day, every day)']
        report = AnalysisRunner().validate(plan)
        self.assertTrue(report.valid and report.execution_ready)
        self.assertEqual(report.capability_status['time_conditions'], 'implemented')
        line = next(item for item in report.warnings if item.startswith('base: time conditions'))
        self.assertIn('source source_1', line)
        self.assertIn('worked out when the files are opened', line)
        self.assertIn('; '.join(expected), line)
        # B2起按列路径也支持时间条件：说明只写“在切点上补查”，不再提退回按列路径。
        self.assertTrue(any('checked again at each time written in them' in item for item in report.warnings))
        text = explanation_text(plan, AnalysisRunner().explain(plan))
        self.assertIn('time conditions (recorded times of source source_1, converted when the files are opened): ' + '; '.join(expected), text)

    def test_v15_1_equality_is_refused_with_a_range_hint(self):
        """V15-1：==、!=报错，提示改写成一段。依据: 决定3。参数: 无。返回: None。异常: 断言。"""
        self.rejected(asc_config('time == "2026-07-03 15:59:13"'), '$.rules[0].condition', 'cannot be compared with == or !=',
                      '"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"')
        self.rejected(asc_config('elapsed != 5'), '$.rules[0].condition', 'cannot be compared with == or !=', '5 <= elapsed < 6')

    def test_v15_2_no_arithmetic_signal_comparison_or_function_argument(self):
        """V15-2：时间不能运算、不能与信号比较、不能作函数参数，也不能放进where。依据: 决定2、13。参数: 无。返回: None。异常: 断言。"""
        for condition in ('time + 5 > 3', 'elapsed * 2 > 10', 'abs(elapsed) > 3'):
            with self.subTest(condition=condition):
                self.rejected(asc_config(condition), '$.rules[0].condition', 'can only be compared with a constant using <, <=, > or >=')
        self.rejected(asc_config('time >= x'), '$.rules[0].condition', 'not with the signal x')
        self.rejected(asc_config('elapsed > x + 1'), '$.rules[0].condition', 'not with a calculation')
        self.rejected(asc_config('time < time_of_day'), '$.rules[0].condition', 'cannot be compared with each other')
        self.rejected(asc_config('where(elapsed > 5, x, 0) > 3'), '$.rules[0].condition', 'combined with signal conditions by and, or and not')
        self.rejected(asc_config('(elapsed > 5) == (x > 3)'), '$.rules[0].condition', 'combined with signal conditions by and, or and not')

    def test_v15_3_constant_types(self):
        """V15-3：time与time_of_day要引号文字，elapsed要不带引号的数字。依据: 决定2。参数: 无。返回: None。异常: 断言。"""
        self.rejected(asc_config('time >= 5'), '$.rules[0].condition', 'time is compared with text in quotes')
        self.rejected(asc_config('elapsed >= "5"'), '$.rules[0].condition', 'number of seconds without quotes')
        self.rejected(asc_config('time_of_day >= 13'), '$.rules[0].condition', 'time_of_day is compared with a time of day in quotes')
        self.rejected(asc_config('time >= ""'), '$.rules[0].condition', 'empty text')

    def test_v15_4_constant_formats_and_files(self):
        """V15-4：有日期的来源只写时刻、坏格式、时刻越界、不是本来源的文件；多个文件只写秒数、ASC写时区也报错。

        依据: 决定2、11与--range的报错写法。参数: 无。返回: None。异常: 断言。
        """
        self.rejected(asc_config('time >= "15:59:13"'), '$.rules[0].condition', 'has only a time of day', 'use time_of_day')
        for text in ('2026-07-03', 'yesterday', '2026-07-03 25:00:00'):
            with self.subTest(text=text):
                self.rejected(asc_config(f'time >= "{text}"'), '$.rules[0].condition')
        self.rejected(asc_config('time >= "2026-02-30 10:00:00"'), '$.rules[0].condition', 'does not exist')
        self.rejected(asc_config('time_of_day >= "25:00"'), '$.rules[0].condition', 'the hour must be 0 to 23')
        self.rejected(asc_config('time >= "nofile.asc@3"'), '$.rules[0].condition', '"nofile.asc" is not one of the input files',
                      'vol1.asc, vol2.asc, vol3.asc')
        self.rejected(asc_config('time >= "vol2.asc@x"'), '$.rules[0].condition', 'must be a number')
        self.rejected(asc_config('time >= "@3"'), '$.rules[0].condition', 'file name before @')
        self.rejected(asc_config('time >= "3"'), '$.rules[0].condition', 'with several input files write "FILE@SECONDS"')
        self.rejected(asc_config('time >= "2026-07-03 15:59:13+08:00"'), '$.rules[0].condition', 'do not write a time zone')

    def test_v15_5_reserved_names(self):
        """V15-5：信号、派生量、时间序列变换不能叫time、elapsed、time_of_day，报错在定义处并给改名提示。

        依据: 决定4。参数: 无。返回: None。异常: 断言。
        """
        for name in ('time', 'elapsed', 'time_of_day'):
            with self.subTest(name=name):
                config = asc_config('x > 1')
                config['signals'][0]['name'] = name
                config['rules'][0]['condition'] = f'{name} > 1'
                error = self.rejected(config, '$.signals[0].name', f'{name} is reserved for time conditions')
                self.assertEqual(error.diagnostics[0].hint, f'rename this signal, for example to {name}_value or record_{name}, and update the expressions that use it')
                derived = asc_config('x > 1')
                derived['derived'] = {name: dict(expr='x * 2')}
                self.rejected(derived, f'$.derived.{name}', 'a derived item cannot be named')
        transform = asc_config('x > 1')
        transform['transforms'] = [dict(name='elapsed', operation='rolling_time_mean', expr='x', window='2s', step='1s')]
        self.rejected(transform, '$.transforms[0].name', 'a transform cannot be named elapsed')

    def test_v15_6_derived_and_calculation_expressions_cannot_use_time(self):
        """V15-6：派生量与计算项的expr（以及计算项的condition、逐消息公式）不能写时间。依据: 决定5、13。参数: 无。返回: None。异常: 断言。"""
        config = asc_config('x > 1')
        config['derived'] = dict(late=dict(expr='elapsed > 5'))
        self.rejected(config, '$.derived.late.expr', 'elapsed can only be used in rule conditions')
        for key, text in (('expr', 'where(time_of_day > "10:00", x, 0)'), ('condition', 'elapsed > 5')):
            with self.subTest(key=key):
                config = asc_config('x > 1')
                calculation = dict(name='c', operation='sample_maximum', expr='x')
                calculation[key] = text
                config['calculations'] = [calculation]
                self.rejected(config, f'$.calculations[0].{key}', 'can only be used in rule conditions')
        # 规则条件引用写了时间的派生量：派生量处报错，规则被阻断而不是再报一次。
        config = asc_config('late and x > 1')
        config['derived'] = dict(late=dict(expr='elapsed > 5'))
        error = self.rejected(config, '$.derived.late.expr', 'can only be used in rule conditions')
        self.assertTrue(any(item['path'] == '$.rules[0].condition' for item in error.blocked_checks))

    def test_v15_7_time_source(self):
        """V15-7：几个来源时只有时间的条件要写time_source；写了不存在的来源、来源里没有所写文件、没有时间却写time_source都报错。

        依据: 决定10与方案页V14。参数: 无。返回: None。异常: 断言。
        """
        rule = AnalysisPlan.from_dict(two_source_config('time >= "vol2.asc@3"', time_source='bus_b')).rules[0]
        self.assertEqual(rule.time_source, 'bus_b')
        self.rejected(two_source_config('time >= "vol2.asc@3"'), '$.rules[0].time_source', 'compare only time, elapsed or time_of_day',
                      'bus_a, bus_b', code='missing_field')
        self.rejected(two_source_config('time >= "vol2.asc@3"', time_source='bus_c'), '$.rules[0].time_source', 'unknown source: bus_c',
                      code='invalid_reference')
        self.rejected(two_source_config('time >= "vol2.asc@3"', time_source='bus_a'), '$.rules[0].condition',
                      '"vol2.asc" is not one of the input files', 'read from source bus_a')
        self.rejected(two_source_config('x > 1', time_source='bus_a'), '$.rules[0].time_source', 'time_source is only used when')
        # 条件里的信号都来自bus_a：不写time_source也按bus_a换算；显式写别的来源也可以。
        self.assertEqual(AnalysisPlan.from_dict(two_source_config('x > 1 and time >= "vol1.asc@3"')).rules[0].time_source, 'bus_a')
        self.assertEqual(AnalysisPlan.from_dict(two_source_config('x > 1 and elapsed > 3', time_source='bus_b')).rules[0].time_source, 'bus_b')

    def test_v15_8_fast_integrator_refuses_time(self):
        """V15-8：高性能积分器不收时间条件：规则由它原有的检查拒绝，逐消息公式里的时间由表达式检查拒绝；fast代码不改动。

        依据: 决定12。参数: 无。返回: None。异常: 断言。
        """
        from chronaxis.fast.config import compile_config
        with TemporaryDirectory() as folder:
            target = Path(folder) / 'fast'
            shutil.copytree(ROOT / 'Docs' / 'Current' / 'examples' / 'fast', target)
            original = (target / 'analysis.yaml').read_text(encoding='utf-8')
            (target / 'rule.yaml').write_text(original + 'rules:\n  - name: late\n    rule_type: condition_duration\n'
                                              '    condition: power > 1 and elapsed >= 5\n', encoding='utf-8')
            (target / 'expr.yaml').write_text(original.replace('expr: power * frame_duration ', 'expr: power * frame_duration * where(elapsed > 5, 1, 0) '),
                                              encoding='utf-8')
            for name, path, phrase in (('rule.yaml', '$.rules', 'fast only runs per-frame number formulas'),
                                       ('expr.yaml', '$.message_calculations[0].expr', 'elapsed can only be used in rule conditions')):
                with self.subTest(name=name), self.assertRaises(PlanValidationError) as caught:
                    compile_config(target / name)
                self.assertEqual(caught.exception.diagnostics[0].path, path)
                self.assertIn(phrase, caught.exception.diagnostics[0].message)

    def test_sources_without_recorded_dates(self):
        """内存来源只能用elapsed；原始报文CSV按时间列写法：数字时间戳、时刻、ISO日期时间（time_of_day要时区）。

        依据: 决定2、9、11与--range对原始报文CSV的写法。参数: 无。返回: None。异常: 断言。
        """
        self.assertEqual(AnalysisPlan.from_dict(memory_config('mode > 1 and elapsed >= 2')).rules[0].time_source, 'mem')
        self.rejected(memory_config('time >= "2026-07-03 15:59:13"'), '$.rules[0].condition', 'source mem is a memory source')
        self.rejected(memory_config('time_of_day >= "08:00"'), '$.rules[0].condition', 'compare elapsed')
        # 数字时间戳：time写引号里的数字；写日期时间或比较time_of_day报错。
        AnalysisPlan.from_dict(csv_config('voltage > 5 and time >= "1.5"', 'numeric'))
        self.rejected(csv_config('time >= "2026-07-03 15:59:13"', 'numeric'), '$.rules[0].condition', 'holds numeric timestamps')
        self.rejected(csv_config('time_of_day >= "08:00"', 'numeric'), '$.rules[0].condition', 'which have no time of day')
        # 只记时刻：time写时刻，time_of_day照常；写日期时间报错。
        AnalysisPlan.from_dict(csv_config('time >= "04:02:30" and time_of_day < "05:00"', 'clock'))
        self.rejected(csv_config('time >= "2026-07-03 04:02:30"', 'clock'), '$.rules[0].condition', 'times without a date')
        # ISO日期时间：写日期时间，来源没写时区时常量要带时区；time_of_day要来源写时区。
        AnalysisPlan.from_dict(csv_config('time >= "2026-07-03 04:02:30+08:00"', 'iso8601'))
        self.rejected(csv_config('time >= "2026-07-03 04:02:30"', 'iso8601'), '$.rules[0].condition', 'add a time zone after the time')
        self.rejected(csv_config('time_of_day >= "08:00"', 'iso8601'), '$.rules[0].condition', 'local time of day is not known')
        AnalysisPlan.from_dict(csv_config('time_of_day >= "08:00" and time >= "2026-07-03 04:02:30"', 'iso8601', timezone='+08:00'))
        self.rejected(csv_config('time >= "04:02:30"', 'iso8601'), '$.rules[0].condition', 'write the date too')

    def test_config_resolve_writes_the_time_source(self):
        """展开默认值时写出实际采用的time_source；展开结果可以再次编译。依据: 展开默认值的约定。参数: 无。返回: None。异常: 断言。"""
        from chronaxis.configuration.resolution import resolved_configuration
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'plan.json'
            path.write_text(json.dumps(asc_config('x >= 18 and elapsed >= 5')), encoding='utf-8')
            resolved = resolved_configuration(path, defaults=True)
        self.assertEqual(resolved['rules'][0]['time_source'], 'source_1')
        self.assertEqual(AnalysisPlan.from_dict(resolved).rules[0].time_source, 'source_1')


class TimeComparisonModelTests(unittest.TestCase):
    """TimeComparison模型与树上的查找函数。"""

    def test_model_checks_kind_operator_and_form(self):
        """种类、比较符、写法要相互对应；elapsed与time_of_day带纳秒，time不带。参数: 无。返回: None。异常: 断言。"""
        for arguments in (('date', 'ge', 'x', 'datetime'), ('time', 'eq', 'x', 'datetime'), ('time', 'ge', 'x', 'clockwise'),
                          ('elapsed', 'ge', '5', 'seconds'), ('time', 'ge', 'x', 'datetime', 5), ('time_of_day', 'lt', '08:00', 'datetime', 1)):
            with self.subTest(arguments=arguments), self.assertRaises(ValueError):
                TimeComparison(*arguments)
        self.assertEqual(TimeComparison('elapsed', 'le', '5', 'seconds', 5 * SECOND).describe(), 'elapsed <= 5 s (time since the recording started)')

    def test_tree_helpers(self):
        """time_comparisons按书写顺序列出；时间比较在and、or、not以外的位置算位置不对。参数: 无。返回: None。异常: 断言。"""
        plan = AnalysisPlan.from_dict(asc_config('not (elapsed < 1) or (x > 3 and time_of_day >= "08:00")'))
        root = plan.rules[0].condition.root
        self.assertEqual([item.kind for item in time_comparisons(root)], ['elapsed', 'time_of_day'])
        self.assertFalse(misplaced_time_comparison(root))


if __name__ == '__main__':
    unittest.main()
