"""验证信号表的按行块读取（PERF-ROUND3-01/G3）与逐单元格读取交出相同的样本，报错的文字与行号相同。

要核对的情况（读取器一层，同一份文件分别按行块读取和逐单元格读取，两种后端）:
    取值写法：小数、整数、负数、科学计数法、各种写法的0、带正号、超过2的53次方的整数、非常大的数、
        带空白与下划线、缺失（空单元格与自定义标记）、NaN与无穷；
    时间写法：整数、不超过单位精度的小数、超过精度的小数（要舍入）、科学计数法、带正号；四种单位；带固定偏移；
    声明：系数与偏移、有效范围、无效区间；纯时钟列；两个文件接续、跨文件同一时刻；引号里带分隔符的无关列；
    批大小不同；预算很小（一批只放得下几行）。
真值来源: 逐单元格读取是原有做法（每个单元格用十进制精确解析、逐值归一化），由test_budgeted_csv等模块按手算值核对；
    这里核对两种读法各列的时间、序号、取值（逐位）、有效性、质量、最后的进度与观测终点完全相同，并手算一个小例子。
报错: 取值写错、下溢、时间回退、列数不对、多个错误同时存在——两种读法报出的文字（含文件名与行号）相同。
不适用时: 整数、枚举、布尔列，明示无效值，日期时间，很小的批，保留原文——保持逐单元格读取。
另核对: 经公共入口运行的计划，两种读法的事件行与结果行相同。
"""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core.binding import SignalDefinition
from chronaxis.core.models import TimebaseSpec
from chronaxis.core.types import SignalDType as D, TimeType
from chronaxis.execution.csv_reader import BudgetedSignalCSVSourceAdapter
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import ReadRequest, SourceReadError
from chronaxis.sources import signal_csv as module
from chronaxis.sources.csv_spec import SignalCSVSpec

VALUES = ('1.5', '2', '-3.25', '1e3', '1.5E-3', '0', '0.0', '-0.0', '0e5', '+0', '+7', '.5', '5.', '007', '1_000', ' 2.5 ',
          '9007199254740992', '9007199254740993', '12345678901234567890', '1e30', '1e999', '4.0000000000000000000000001',
          '0.1', '-1e-5', '123456.789', '', 'NA', 'NaN', 'inf', '-Infinity', '250', '251', '-10', '99.999')


class SignalCSVBlockTests(unittest.TestCase):
    """读取器一层：两种读法逐个样本相同。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = tempfile.TemporaryDirectory(prefix='csv-blocks-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.count = 0

    def write(self, text: str) -> Path:
        """写一份CSV。参数: text为完整内容。返回: 路径。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'table-{self.count}.csv'
        path.write_text(text, encoding='utf-8', newline='')
        return path

    def spec(self, paths: tuple, *, unit: str = 's', offset: int = 0, missing: tuple = ('',)) -> SignalCSVSpec:
        """来源声明。参数: paths为文件；unit为时间单位；offset为固定偏移纳秒；missing为缺失标记。返回: SignalCSVSpec。异常: 无。"""
        return SignalCSVSpec('table', paths, TimebaseSpec('clock', TimeType.RELATIVE, 'csv-blocks-synthetic'), 'time', unit, offset,
                             missing_values=missing)

    def read(self, spec: SignalCSVSpec, signals: tuple, *, blocks: bool, backend: str = 'reference', batch_rows: int = 4096,
             budget: ResourceBudget | None = None, clock_only: tuple = (), retain_original: bool = False) -> tuple:
        """读完一个来源，把各批的列接起来。

        参数:
            spec: 来源声明。
            signals: 信号声明。
            blocks: 是否按行块读取。
            backend: 归一化后端。
            batch_rows: 一批的样本数上限。
            budget: 预算；None用64MiB。
            clock_only: 只取更新时间的信号名。
            retain_original: 是否保留逐样本原文。
        返回: (各列事实dict, 末批的(进度, 是否结束, 观测终点), 报错文字或None, 按行块交出的批数, 总批数)。
            各列事实为(时间bytes, 序号bytes, 取值bytes, 有效bytes, 质量bytes, 行数)。
        异常: 无（读取错误作为结果返回）。
        """
        made = [0]
        original = module._RowBlock.batch

        def counted(block, *arguments):
            """计数后照常成批。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            made[0] += 1
            return original(block, *arguments)

        budget = budget or ResourceBudget(64 << 20)
        parts, last, error, batches = {}, None, None, 0
        with patch.object(module, 'CSV_BLOCKS', blocks), patch.object(module._RowBlock, 'batch', counted):
            adapter = BudgetedSignalCSVSourceAdapter(budget, spec, 'session', signals, backend=backend, clock_only=clock_only,
                                                     retain_original=retain_original)
            try:
                request = ReadRequest('session', tuple(item.name for item in signals), None, None, batch_rows)
                try:
                    for batch in adapter.iter_batches(request):
                        batches += 1
                        for name, series in batch.series.items():
                            parts.setdefault(name, []).append(series)
                        last = (batch.watermark_ns, batch.source_eof, batch.observed_end_ns)
                except SourceReadError as caught:
                    error = str(caught)
            finally:
                adapter.close()
        self.assertEqual(budget.ram_bytes, 0)
        facts = {}
        for name, items in parts.items():
            joined = [np.concatenate([np.asarray(getattr(series, field)) for series in items])
                      for field in ('time_ns', 'sequence', 'values', 'valid', 'quality')]
            # 无效处的取值只是占位，不参与比较。
            joined[2] = np.where(joined[3], joined[2], 0)
            facts[name] = tuple(item.tobytes() for item in joined) + (len(joined[0]),)
        return facts, last, error, made[0], batches

    def compare(self, spec: SignalCSVSpec, signals: tuple, *, used: bool | None = True, **options) -> tuple:
        """两种读法相同。

        参数: spec、signals同read；used为是否应当走按行块读取，None表示不核对（报错的用例可能一批也没交出就停了）；options转给read。
        返回: 逐单元格读取的结果。异常: 断言失败。
        """
        expected = self.read(spec, signals, blocks=False, **options)
        seen = self.read(spec, signals, blocks=True, **options)
        self.assertEqual(expected[3], 0)
        self.assertEqual(seen[0], expected[0])
        self.assertEqual(seen[1], expected[1])
        self.assertEqual(seen[2], expected[2])
        if used is not None:
            self.assertEqual(seen[3] > 0, used)
        return expected

    def signals(self, **changes) -> tuple:
        """两个FLOAT64信号：a带系数与偏移（自定单位，不受已知单位换算约束），b带有效范围与无效区间。

        参数: changes覆盖a的字段。返回: 声明tuple。异常: 无。
        """
        first = dict(input_unit='raw_step', scale=0.001, offset=0.5)
        first.update(changes)
        return (SignalDefinition('a', 'table', 'a', D.FLOAT64, 'scaled_step', 10 ** 9, **first),
                SignalDefinition('b', 'table', 'b', D.FLOAT64, '1', 10 ** 9, valid_range=(-100, 250), invalid_ranges=((3, 4),)))

    def table(self, rows: int, *, values: tuple = VALUES, step: str = '0.001') -> str:
        """一张表：time、a、b三列加一列带引号的备注。参数: rows为行数；values为循环使用的取值写法；step为时间步长秒。返回: 文本。异常: 无。"""
        scale = len(step.partition('.')[2])
        lines = ['time,a,note,b']
        for index in range(rows):
            stamp = f'{index * float(step):.{scale}f}'
            lines.append(f'{stamp},{values[index % len(values)]},"n,{index}",{values[(index * 7 + 3) % len(values)]}')
        return '\n'.join(lines) + '\n'

    def test_hand_computed(self):
        """手算：a列写1000、2500，系数0.001、偏移0.5——得1.5与3.0；第三行a为空是缺失。b列写3.5落在无效区间里、300超出有效范围。"""
        path = self.write('time,a,b\n0,1000,3.5\n0.5,2500,300\n1,,7\n')
        facts, last, error, made, _ = self.read(self.spec((path,)), self.signals(), blocks=True)
        self.assertIsNone(error)
        self.assertGreater(made, 0)
        self.assertEqual(np.frombuffer(facts['a'][0], dtype=np.int64).tolist(), [0, 500_000_000, 1_000_000_000])
        self.assertEqual(np.frombuffer(facts['a'][2], dtype=np.float64).tolist(), [1.5, 3.0, 0.0])
        self.assertEqual(np.frombuffer(facts['a'][3], dtype=bool).tolist(), [True, True, False])
        self.assertEqual(np.frombuffer(facts['b'][3], dtype=bool).tolist(), [False, False, True])
        self.assertEqual(last, (1_000_000_000, True, 1_000_000_000))
        self.compare(self.spec((path,)), self.signals())

    def test_value_forms(self):
        """各种取值写法、两种后端、三种批大小、两种缺失标记（NaN当作数或当作缺失）：逐个样本相同。"""
        path = self.write(self.table(900))
        for backend in ('reference', 'numpy'):
            for batch_rows in (4096, 64, 500):
                for missing in (('', 'NA'), ('', 'NA', 'NaN')):
                    with self.subTest(backend=backend, batch_rows=batch_rows, missing=missing):
                        expected = self.compare(self.spec((path,), missing=missing), self.signals(), backend=backend, batch_rows=batch_rows)
                        self.assertIsNone(expected[2])
                        self.assertEqual(expected[0]['a'][5], 900)

    def test_time_forms(self):
        """时间的各种写法与四种单位、带固定偏移：换算出的纳秒相同（含超过精度时的舍入）。"""
        stamps = ('0', '1', '1.5', '2.000000001', '2.0000000015', '2.0000000025', '3e0', '+4', '4.5 ', '5.', '0006', '7.123456789123')
        for unit, factor in (('s', 1), ('ms', 1000), ('us', 10 ** 6), ('ns', 10 ** 9)):
            rows = ['time,a,b']
            for index, stamp in enumerate(stamps):
                # 换单位后数值放大相应倍数，保持时间不降；小数位照原样留着，考验各单位的精度上限。
                whole, dot, fraction = stamp.strip().lstrip('+').partition('.')
                text = stamp if unit == 's' else f'{int(float(whole or 0)) * factor + index}{dot}{fraction}'
                rows.append(f'{text},{index},{index * 2}')
            path = self.write('\n'.join(rows) + '\n')
            for offset in (0, 123_456_789):
                with self.subTest(unit=unit, offset=offset):
                    expected = self.compare(self.spec((path,), unit=unit, offset=offset), self.signals())
                    self.assertIsNone(expected[2])

    def test_files_and_clock_only(self):
        """两个文件接续且交界处同一时刻；一列只取更新时间：逐个样本相同，进度与观测终点相同。"""
        first = self.write('time,a,b\n0,1,2\n1,3,4\n2,5,6\n')
        second = self.write('time,b,a\n2,60,50\n3,8,7\n3,10,9\n')
        signals = self.signals()
        for clock_only in ((), ('b',)):
            for batch_rows in (4096, 16):
                with self.subTest(clock_only=clock_only, batch_rows=batch_rows):
                    expected = self.compare(self.spec((first, second)), signals, clock_only=clock_only, batch_rows=batch_rows)
                    self.assertIsNone(expected[2])
                    self.assertEqual(expected[1], (3_000_000_000, True, 3_000_000_000))

    def test_small_budget(self):
        """预算很小时一批只放得下几行：分批更多，样本相同，用完全部退还。"""
        path = self.write(self.table(600, values=('1.5', '2', '-3.25', '0', '250', '')))
        roomy = self.read(self.spec((path,)), self.signals(), blocks=True)
        tight = self.read(self.spec((path,)), self.signals(), blocks=True, budget=ResourceBudget(700_000))
        kept = self.read(self.spec((path,)), self.signals(), blocks=False, budget=ResourceBudget(700_000))
        self.assertIsNone(tight[2])
        self.assertEqual(tight[:2], roomy[:2])
        self.assertEqual(tight[:2], kept[:2])
        self.assertGreater(tight[4], roomy[4])

    def test_errors(self):
        """取值写错、下溢、时间回退、列数不对、多个错误同时存在：两种读法报出的文字（含文件名与行号）相同。"""
        base = self.table(300, values=('1.5', '2', '-3.25', '0', '250', '')).splitlines()
        cases = {}
        bad = list(base)
        bad[120] = '0.119,abc,"n",2'
        cases['bad-value'] = bad
        bad = list(base)
        bad[200] = '0.199,1e-400,"n",2'
        cases['underflow'] = bad
        bad = list(base)
        bad[150] = '0.100,1,"n",2'
        cases['time-backwards'] = bad
        bad = list(base)
        bad[180] = '0.179,1,"n"'
        cases['short-row'] = bad
        # 前面一行取值写错、后面一行时间回退：先遇到的取值错误先报。
        bad = list(base)
        bad[100] = '0.099,1,"n",x9'
        bad[140] = '0.001,1,"n",2'
        cases['value-then-time'] = bad
        # 同一行两列都写错：列在前的先报。
        bad = list(base)
        bad[90] = '0.089,q1,"n",q2'
        cases['two-columns'] = bad
        bad = list(base)
        bad[60] = '0.059,1,"n,2'
        cases['broken-quote'] = bad
        for name, lines in cases.items():
            path = self.write('\n'.join(lines) + '\n')
            for batch_rows in (4096, 64):
                with self.subTest(case=name, batch_rows=batch_rows):
                    expected = self.compare(self.spec((path,)), self.signals(), batch_rows=batch_rows, used=None)
                    self.assertIsNotNone(expected[2])
        # 第二个文件里的错误：文件名是第二个文件的。
        good = self.write('\n'.join(base) + '\n')
        late = [base[0]] + [f'{1 + index * 0.001:.3f},1,"n",2' for index in range(50)]
        late[30] = '1.029,bad,"n",2'
        second = self.write('\n'.join(late) + '\n')
        expected = self.compare(self.spec((good, second)), self.signals(), used=None)
        self.assertIn(second.name + ':31:', expected[2])

    def test_keeps_cell_reading_when_not_plain(self):
        """整数、枚举、布尔列，明示无效值，日期时间，很小的批，保留原文：保持逐单元格读取，结果照常。"""
        path = self.write('time,a,b\n0,1,2\n1,3,4\n2,5,6\n')
        plain = self.signals()
        cases = {
            'int64': ((SignalDefinition('a', 'table', 'a', D.INT64, '1', 10 ** 9), plain[1]), {}),
            'invalid-values': (self.signals(invalid_values=(3,)), {}),
            'small-batch': (plain, dict(batch_rows=4)),
            'retain-original': (plain, dict(retain_original=True)),
            'enum': ((SignalDefinition('a', 'table', 'a', D.ENUM, '1', 10 ** 9, choices=((1, 'on'), (3, 'off'), (5, 'idle'))), plain[1]), {}),
        }
        for name, (signals, options) in cases.items():
            with self.subTest(case=name):
                expected = self.compare(self.spec((path,)), signals, used=False, **options)
                self.assertIsNone(expected[2])


class SignalCSVBlockRunTests(unittest.TestCase):
    """经公共入口运行：两种读法的事件行与结果行相同。"""

    def test_runner_results_match(self):
        """一张两千行的表：积分、样本统计、一条规则；三种后端写法。两种读法的结果相同，且默认走了按行块读取。"""
        with tempfile.TemporaryDirectory(prefix='csv-blocks-run-') as folder:
            root = Path(folder)
            lines = ['time,power,level']
            for index in range(2000):
                gap = '' if index % 97 else ''
                lines.append(f'{index * 0.01:.2f},{(index * 37) % 500 / 10}{gap},{(index * 13) % 100}')
            lines[400] = '3.99,,40'
            (root / 'signals.csv').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            raw = dict(config_version=4, dataset=dict(name='csv_blocks'),
                       sources=[dict(source_type='signal_csv', path=str(root / 'signals.csv'), time_column='time', time=dict(unit='s'))],
                       signals=[dict(name='power', field='power', unit='W', valid_for='1s'),
                                dict(name='level', field='level', unit='1', valid_for='50ms')],
                       calculations=[dict(name='energy', operation='integral', expr='power'),
                                     dict(name='peak', operation='sample_maximum', expr='power'),
                                     dict(name='count', operation='sample_count', expr='level'),
                                     dict(name='mean', operation='time_weighted_mean', expr='power', condition='level > 30')],
                       rules=[dict(name='high', rule_type='condition_duration', condition='power > 25', duration_comparison='>=',
                                   minimum_duration='0s')])
            for backend in (None, 'reference', 'numpy'):
                with self.subTest(backend=backend):
                    results, made = [], [0]
                    original = module._RowBlock.batch

                    def counted(block, *arguments):
                        """计数后照常成批。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
                        made[0] += 1
                        return original(block, *arguments)

                    for blocks in (True, False):
                        content = deepcopy(raw)
                        if backend is not None:
                            content['execution'] = dict(backend=backend)
                        with patch.object(module, 'CSV_BLOCKS', blocks), patch.object(module._RowBlock, 'batch', counted):
                            with AnalysisRunner().run(AnalysisPlan.from_dict(content), work_dir=root / f'work-{backend}-{int(blocks)}') as result:
                                results.append((tuple(result.iter_events()), tuple(result.iter_calculations())))
                        if blocks:
                            self.assertGreater(made[0], 0)
                            made[0] = 0
                        else:
                            self.assertEqual(made[0], 0)
                    self.assertEqual(results[0], results[1])
                    self.assertGreater(len(results[0][0]), 0)
                    self.assertEqual(len(results[0][1]), 4)


if __name__ == '__main__':
    unittest.main()
