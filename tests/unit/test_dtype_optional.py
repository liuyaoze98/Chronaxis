"""FIX-DTYPE-01：信号表CSV与内存来源省略dtype时由程序确定类型；整数与小数信号可直接混算。

输入全部是合成数据。内存来源直接写在配置里，信号表写到临时目录。
检查三件事：
1. 省略dtype时确定的类型：信号表为float64；内存按各行值的原生类型；填了choices时按目标定bool或enum；
   内存字段含文字、或真假值与数字混在一起时报错并指明位置。
2. 省略与显式声明同一类型时，计算结果逐值相同（两种后端）。
3. 省略dtype后一个字段是整数、另一个是小数，直接相乘、比较都能算，数值与手算相同。
不读真实日志，不做性能计时。
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core.types import SignalDType as D
from chronaxis.planning.checks import PlanValidationError


def memory_config(fields, calculations, *, rows=None):
    """生成内存来源配置。

    参数:
        fields (dict): {信号名: 额外声明字段}；每个信号的原字段名与信号名相同，单位默认'1'、有效期3秒，
            不写dtype（要显式声明时放进额外字段）。
        calculations (list[dict]): 会话级计算项。
        rows (list[dict] | None): 各行的{字段: 值}，时间依次为0秒、1秒、2秒……；None时用默认三行。
    返回: dict公开配置。异常: 无。
    """
    rows = rows if rows is not None else [dict(count=2, ratio=.5), dict(count=4, ratio=.5), dict(count=4, ratio=.25)]
    signals = []
    for name, extra in fields.items():
        signal = dict(name=name, field=name, unit='1', valid_for='3s')
        signal.update(extra)
        signals.append(signal)
    return dict(config_version=4, dataset=dict(name='dtype_optional', domain=dict(start='0s', end=f'{len(rows) - 1}s')),
                sources=[dict(source_type='memory',
                              rows=[dict(time=f'{index}s', values=values) for index, values in enumerate(rows)])],
                signals=signals, calculations=calculations)


def dtypes(raw):
    """编译配置并取各信号最终的类型。参数: raw为公开配置。返回: {信号名: SignalDType}。异常: 配置错误原样抛出。"""
    return {item.definition.name: item.definition.dtype for item in AnalysisPlan.from_dict(raw).signals}


def values(raw, directory, label):
    """两种后端各运行一次并要求结果相同。

    参数: raw为公开配置；directory为临时目录；label为本次运行的子目录名。
    返回: {计算名: 值}。异常: 两种后端的值不同时AssertionError；运行错误原样抛出。
    """
    plan = AnalysisPlan.from_dict(deepcopy(raw))
    found = []
    for backend in ('reference', 'numpy'):
        with AnalysisRunner(backend).run(plan, work_dir=Path(directory) / f'{label}-{backend}') as result:
            found.append({row.calculation_id: row.value for row in result.iter_calculations()})
    assert found[0] == found[1], found
    return found[0]


class DtypeOptionalTests(unittest.TestCase):
    """省略dtype时的类型确定与混算。"""

    def test_memory_dtype_follows_native_values(self):
        """内存来源：真假值为bool，整数为int64（超过int64上限且无负数为uint64），含小数为float64，没有值为float64。"""
        rows = [dict(flag=True, count=-3, big=2 ** 63, mixed=1, real=1.5, empty=None),
                dict(flag=False, count=4, big=7, mixed=2.5, real=2.5, empty=None)]
        raw = memory_config({name: {} for name in ('flag', 'count', 'big', 'mixed', 'real', 'empty')},
                            [dict(name='n', operation='sample_count', expr='count')], rows=rows)
        self.assertEqual(dtypes(raw), dict(flag=D.BOOL, count=D.INT64, big=D.UINT64, mixed=D.FLOAT64,
                                          real=D.FLOAT64, empty=D.FLOAT64))
        # 空来源没有任何值可看，按float64；显式声明始终优先于按值确定。
        raw = memory_config({'count': {}, 'ratio': dict(dtype='float64')},
                            [dict(name='n', operation='sample_count', expr='count')], rows=[])
        raw['dataset']['domain'] = dict(start='0s', end='1s')
        self.assertEqual(dtypes(raw), dict(count=D.FLOAT64, ratio=D.FLOAT64))
        raw = memory_config({'count': dict(dtype='float64'), 'ratio': {}},
                            [dict(name='n', operation='sample_count', expr='count')])
        self.assertEqual(dtypes(raw), dict(count=D.FLOAT64, ratio=D.FLOAT64))

    def test_choices_decide_logical_dtype(self):
        """填了choices而省略dtype：目标是文字为enum，目标是真假值为bool；内存与信号表相同。"""
        rows = [dict(mode=0, on=1), dict(mode=7, on=0)]
        fields = {'mode': dict(choices=[[0, 'idle'], [7, 'running']]), 'on': dict(choices=[[0, False], [1, True]])}
        raw = memory_config(fields, [dict(name='run', operation='duration', condition='mode == "running" or on')],
                            rows=rows)
        self.assertEqual(dtypes(raw), dict(mode=D.ENUM, on=D.BOOL))
        with TemporaryDirectory(prefix='chronaxis-dtype-') as directory:
            table = Path(directory) / 'signals.csv'
            table.write_text('time,mode,on,power\n0,0,1,2\n1,7,0,4\n', encoding='utf-8')
            raw = dict(config_version=4, dataset=dict(name='csv_choices', domain=dict(start='0s', end='1s')),
                       sources=[dict(source_type='signal_csv', path=str(table), time_column='time', time=dict(unit='s'))],
                       signals=[dict(name=name, field=name, unit='1', valid_for='3s', **extra)
                                for name, extra in {**fields, 'power': {}}.items()],
                       calculations=[dict(name='run', operation='duration', condition='mode == "running"')])
            self.assertEqual(dtypes(raw), dict(mode=D.ENUM, on=D.BOOL, power=D.FLOAT64))

    def test_memory_values_that_cannot_decide_dtype(self):
        """内存字段含文字，或真假值与数字混在同一字段：报错位置是该信号的dtype，并说明怎样声明。"""
        calculations = [dict(name='n', operation='sample_count', expr='count')]
        for rows, word in (([dict(count=1, state='idle'), dict(count=2, state='run')], 'has text'),
                           ([dict(count=1, state=True), dict(count=2, state=3)], 'has both true/false values and numbers')):
            with self.subTest(word=word):
                raw = memory_config({'count': {}, 'state': {}}, calculations, rows=rows)
                with self.assertRaises(PlanValidationError) as caught:
                    AnalysisPlan.from_dict(raw)
                text = str(caught.exception)
                self.assertIn('$.signals[1].dtype', text)
                self.assertIn(word, text)
                # 按提示声明后可以通过。
                fixed = deepcopy(raw)
                fixed['signals'][1].update(dtype='enum', choices=[['idle', 'idle'], ['run', 'run'], [True, 'on'], [3, 'three']])
                self.assertEqual(dtypes(fixed)['state'], D.ENUM)

    def test_omitted_equals_declared(self):
        """省略dtype与显式写出同一类型：两种后端的全部计算值相同。信号表与内存各一份。"""
        calculations = [dict(name='area', operation='integral', expr='count * ratio'),
                        dict(name='top', operation='sample_maximum', expr='count'),
                        dict(name='mean', operation='time_weighted_mean', expr='ratio'),
                        dict(name='busy', operation='duration', condition='count > 3')]
        with TemporaryDirectory(prefix='chronaxis-dtype-') as directory:
            omitted = values(memory_config({'count': {}, 'ratio': {}}, calculations), directory, 'memory-omitted')
            declared = values(memory_config({'count': dict(dtype='int64'), 'ratio': dict(dtype='float64')}, calculations),
                              directory, 'memory-declared')
            self.assertEqual(omitted, declared)
            # 手算：count为2、4、4，ratio为0.5、0.5、0.25，各保持1秒，分析范围0—2秒（不含终点）。
            # 面积=2×0.5×1+4×0.5×1=3；最大值4；ratio时间加权平均0.5；count>3从1秒到2秒共1秒。
            self.assertEqual((omitted['area'], omitted['top'], omitted['mean'], omitted['busy']), (3., 4, .5, 1.))
            table = Path(directory) / 'signals.csv'
            table.write_text('time,count,ratio\n0,2,0.5\n1,4,0.5\n2,4,0.25\n', encoding='utf-8')

            def table_config(extra):
                """参数: extra为{信号名: 额外声明字段}。返回: 信号表配置dict。异常: 无。"""
                return dict(config_version=4, dataset=dict(name='csv_optional', domain=dict(start='0s', end='2s')),
                            sources=[dict(source_type='signal_csv', path=str(table), time_column='time',
                                          time=dict(unit='s'))],
                            signals=[dict(name=name, field=name, unit='1', valid_for='3s', **extra.get(name, {}))
                                     for name in ('count', 'ratio')],
                            calculations=calculations)
            self.assertEqual(dtypes(table_config({})), dict(count=D.FLOAT64, ratio=D.FLOAT64))
            omitted = values(table_config({}), directory, 'csv-omitted')
            declared = values(table_config({name: dict(dtype='float64') for name in ('count', 'ratio')}),
                              directory, 'csv-declared')
            self.assertEqual(omitted, declared)
            self.assertEqual((omitted['area'], omitted['top'], omitted['mean'], omitted['busy']), (3., 4., .5, 1.))
            # 信号表里把count声明成整数、ratio保持小数：混算结果不变。
            mixed = values(table_config({'count': dict(dtype='int64')}), directory, 'csv-mixed')
            self.assertEqual((mixed['area'], mixed['top'], mixed['busy']), (3., 4, 1.))

    def test_unit_is_still_required(self):
        """信号表与内存来源的unit没有默认来源，省略时仍报缺少字段。"""
        raw = memory_config({'count': {}}, [dict(name='n', operation='sample_count', expr='count')])
        del raw['signals'][0]['unit']
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(raw)
        self.assertIn('$.signals[0].unit', str(caught.exception))


# 单独执行只运行本文件的合成用例。
if __name__ == '__main__':
    unittest.main()
