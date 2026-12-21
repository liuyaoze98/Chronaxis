"""验证样本计数与样本极值的按列入口（PERF-ROUND3-01/G2）与逐点入口给出相同的结果行。

要核对的情况（经公共入口运行，同一份配置分别走按列入口和逐点入口）:
    一个信号、同帧两个信号的乘积、带条件（条件来自同一报文，也来自另一种时间节奏不同的报文）；
    有效期比报文间隔短（区间里有过期部分）与比间隔长；分析范围切在数据中间；同一时刻多帧；
    无效值（超出valid_range）；读取批很小（每批只有几行，左端点反复接上）与默认批大小；1个与2个读取进程。
真值来源: 逐点入口是原有做法（sample_series加参考核push），由test_record_sample*等模块按手算值核对；
    这里核对两种入口的每一行结果（取值、单位、状态、原因、质量、覆盖）完全相同，并手算一个最简单的例子。
另核对: 默认确实走了按列入口；关掉后一次也不走；样本均值等不支持的运算保持逐点入口。
"""
import unittest
from copy import deepcopy
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution.record_time_calculation import RecordTimeCalculation

import test_p5_session_integrals as session_integrals

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 PowerFrame: 2 Node\n'
       ' SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node\n'
       ' SG_ Current : 8|8@1+ (1,0) [0|255] "A" Node\n'
       'BO_ 512 StateFrame: 2 Node\n'
       ' SG_ Level : 0|8@1+ (0.5,0) [0|127.5] "" Node\n'
       ' SG_ Mode : 8|8@1+ (1,0) [0|255] "" Node\n')


class SampleColumnTests(unittest.TestCase):
    """样本计数、样本最小值、样本最大值：按列入口与逐点入口逐行相同。"""

    def setUp(self):
        """借用连续积分测试的文件生成辅助，DBC换成带两种报文的。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.h.dbc.write_text(DBC, encoding='utf-8')

    def frames(self, count: int = 400) -> tuple:
        """一段节奏不齐的报文：0x100约每0.1秒一帧但有几处长间隔与同刻重复，0x200每0.37秒一帧。

        参数: count为0x100的帧数。
        返回: 按时间排好的(秒, 报文ID, 载荷)元组。
        异常: 无。
        """
        rows, second = [], 0.0
        for index in range(count):
            # 每隔一段有一处2.5秒的长间隔（比1秒的有效期长），其余间隔0.1秒。
            second += 2.5 if index and index % 61 == 0 else 0.1
            voltage, current = 40 + (index * 7) % 90, (index * 13) % 200
            rows.append((round(second, 6), 256, bytes((voltage, current))))
            if index % 53 == 20:
                # 同一时刻的第二帧：按序号取后一帧。
                rows.append((round(second, 6), 256, bytes((voltage, (current + 50) % 256))))
        for index in range(int(second / 0.37) + 1):
            rows.append((round(0.05 + 0.37 * index, 6), 512, bytes(((index * 17) % 200, index % 4))))
        return tuple(sorted(rows, key=lambda item: item[0]))

    def config(self, files: list, calculations: list, *, ttl: str = '1s', domain: dict | None = None, batch_rows: int | None = None,
               processes: int = 1) -> dict:
        """拼一份配置。

        参数:
            files: paths项。
            calculations: 计算项列表。
            ttl: 四个信号的有效期。
            domain: 分析范围或None。
            batch_rows: 读取批行数或None（默认）。
            processes: 读取进程上限。
        返回: 配置字典。
        异常: 无。
        """
        raw = self.h.config(files, processes=processes, policy='last_by_sequence', ttl=ttl, domain=domain)
        raw['signals'][1]['valid_range'] = [0, 180]
        raw['signals'] += [dict(name=name, source='bus', dtype='float64', valid_for=ttl, same_time_policy='last_by_sequence',
                                unit='1', conversion=dict(input_unit='1'), field=dict(frame_id='0x200', signal=signal))
                           for name, signal in (('level', 'Level'), ('mode', 'Mode'))]
        raw['calculations'] = calculations
        if batch_rows is not None:
            raw['execution']['batch_rows'] = batch_rows
        return raw

    def run_plan(self, raw: dict, *, columns: bool) -> tuple:
        """运行一次，数样本统计走了几次按列入口。

        参数: raw为配置；columns为False时让样本统计一律走逐点入口。
        返回: (结果行tuple, 按列入口调用次数)。
        异常: 运行错误原样传出。
        """
        calls = [0]
        original_entry = RecordTimeCalculation._accept_sample_columns
        original_flag = RecordTimeCalculation.accepts_columns

        def counted(owner, *arguments):
            """计数后照常累计。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            calls[0] += 1
            return original_entry(owner, *arguments)

        patches = [patch.object(RecordTimeCalculation, '_accept_sample_columns', counted)]
        if not columns:
            patches.append(patch.object(RecordTimeCalculation, 'accepts_columns',
                                        property(lambda owner: False if owner._samples else original_flag.fget(owner))))
        for item in patches:
            item.start()
        try:
            work = self.h.root / f'work-{id(raw)}-{int(columns)}'
            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                rows = tuple(result.iter_calculations())
        finally:
            for item in reversed(patches):
                item.stop()
        return rows, calls[0]

    def compare(self, raw: dict) -> tuple:
        """两种入口逐行相同，且默认确实走了按列入口。参数: raw为配置。返回: 按列入口的结果行。异常: 断言失败。"""
        seen, used = self.run_plan(raw, columns=True)
        kept, unused = self.run_plan(raw, columns=False)
        self.assertGreater(used, 0)
        self.assertEqual(unused, 0)
        self.assertEqual(seen, kept)
        return seen

    def calculations(self, *, condition: str | None = None) -> list:
        """三种运算各算一个信号和一个乘积。参数: condition为条件表达式或None。返回: 计算项列表。异常: 无。"""
        items = []
        for operation in ('sample_count', 'sample_minimum', 'sample_maximum'):
            for label, expression in (('current', 'current'), ('power', 'voltage * current'), ('level', 'level')):
                item = dict(name=f'{label}_{operation}', operation=operation, expr=expression, scope='session')
                if condition is not None:
                    item['condition'] = condition
                items.append(item)
        return items

    def test_hand_computed(self):
        """最简单的例子手算：四帧电流1、5、3、9。统计范围是半开的（到最后一帧的时刻为止、不含这一刻），
        所以计入前三帧——计数3，最小1，最大5；最后一帧的9不计入。"""
        files = [self.h.source_file('asc', tuple((0.1 * index, 256, bytes((50, value))) for index, value in enumerate((1, 5, 3, 9))))]
        rows = self.compare(self.config(files, [dict(name='count', operation='sample_count', expr='current', scope='session'),
                                               dict(name='low', operation='sample_minimum', expr='current', scope='session'),
                                               dict(name='high', operation='sample_maximum', expr='current', scope='session')]))
        self.assertEqual({row.calculation_id: row.value for row in rows}, {'count': 3, 'low': 1.0, 'high': 5.0})

    def test_matches_point_entry(self):
        """不带条件：两种有效期、有无分析范围、三种批大小、1与2个读取进程，逐行相同。"""
        files = [self.h.source_file('asc', self.frames())]
        for ttl in ('1s', '10s', '150ms'):
            for domain in (None, dict(start='7.25s', end='33.3s')):
                for batch_rows, processes in ((None, 1), (7, 1), (64, 2)):
                    with self.subTest(ttl=ttl, domain=domain, batch_rows=batch_rows, processes=processes):
                        rows = self.compare(self.config(files, self.calculations(), ttl=ttl, domain=domain, batch_rows=batch_rows,
                                                        processes=processes))
                        self.assertEqual(len(rows), 9)
                        self.assertTrue(all(row.value is not None for row in rows))

    def test_matches_point_entry_with_conditions(self):
        """带条件：条件来自同一报文、来自另一种报文、两者组合；有效期比间隔短时条件也会过期。逐行相同。"""
        files = [self.h.source_file('asc', self.frames())]
        for condition in ('voltage > 150', 'level > 40', 'mode == 2 or voltage < 120', 'level > 1000'):
            for ttl in ('1s', '300ms'):
                for batch_rows in (None, 5):
                    with self.subTest(condition=condition, ttl=ttl, batch_rows=batch_rows):
                        rows = self.compare(self.config(files, self.calculations(condition=condition), ttl=ttl, batch_rows=batch_rows,
                                                        domain=dict(start='2s', end='40s')))
                        self.assertEqual(len(rows), 9)

    def test_two_files(self):
        """两个文件接续（中间隔开几秒）：跨文件的左端点与有效期照常，逐行相同。"""
        first = self.frames(150)
        later = tuple((second + 60.0, identifier, data) for second, identifier, data in self.frames(150))
        files = [self.h.source_file('asc', first), self.h.source_file('asc', later)]
        for processes in (1, 2):
            with self.subTest(processes=processes):
                rows = self.compare(self.config(files, self.calculations(condition='level > 20'), processes=processes))
                self.assertEqual(len(rows), 9)

    def test_other_sample_operations_keep_point_entry(self):
        """样本均值、标准差、分位数不走按列入口（它们要逐个样本的数值），结果照常给出。"""
        files = [self.h.source_file('asc', self.frames(120))]
        calculations = [dict(name='mean', operation='sample_mean', expr='current', scope='session'),
                        dict(name='count', operation='sample_count', expr='current', scope='session')]
        rows, used = self.run_plan(self.config(files, calculations), columns=True)
        # 有样本均值的计划自动选NumPy后端，样本计数也随之走逐点入口。
        self.assertEqual(used, 0)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row.value is not None for row in rows))


if __name__ == '__main__':
    unittest.main()
