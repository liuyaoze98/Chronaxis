"""FIX-RIGID-02/A1：部分有效结果写出有效覆盖率（用户2026-12-10选择“只写出覆盖率”，状态规则不变）。

数据为内存来源，功率10 W，有效期1秒：0—4秒每秒一行，之后7、8、9、10秒各一行；4—5秒有效，5—7秒数值未知（2秒）。
统计范围为观测首末[0,10)秒，有效覆盖=(10−2)/10=80%；积分只统计有效部分80 J，状态仍为部分有效。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.results.summary import SummaryCalculationRow
from chronaxis.results.codec import decode_row, encode_row

TIMES = (0, 1, 2, 3, 4, 7, 8, 9, 10)


def config(times=TIMES, tables=None):
    """组成配置。参数: times为有数据的秒；tables为outputs.tables，None时用默认。返回: 配置字典。异常: 无。"""
    rows = [dict(time=f'{t}s', values=dict(power=10.0)) for t in times]
    result = dict(config_version=4, dataset=dict(name='coverage'), sources=[dict(name='mem', source_type='memory', rows=rows)],
                  signals=[dict(name='power', source='mem', field='power', dtype='float64', unit='W', valid_for='1s')],
                  calculations=[dict(name='energy', operation='integral', expr='power', unit='J')])
    if tables is not None:
        result['outputs'] = dict(tables=tables)
    return result


class PartialCoverageTests(unittest.TestCase):
    """覆盖率数值、行模型与版本、交换表列、可读说明与运行清单。"""

    def run_plan(self, raw, folder):
        """运行并发布。参数: raw配置；folder临时目录。返回: (计算行列表, 清单dict, 发布目录)。异常: 运行错误传播。"""
        with AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=Path(folder) / 'work') as result:
            rows = list(result.iter_calculations())
            manifest = result.write(Path(folder) / 'out')
        return rows, json.loads(Path(manifest.manifest_path).read_text(encoding='utf-8')), Path(folder) / 'out'

    def test_partial_row_carries_coverage(self):
        """部分有效的积分带80%覆盖率，值80 J，状态与原因不变。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            rows, manifest, _ = self.run_plan(config(), folder)
        row, = rows
        self.assertEqual((row.status, row.reason), ('partial', 'partial_coverage'))
        self.assertAlmostEqual(row.value, 80.0)
        self.assertAlmostEqual(row.coverage, 0.8)
        self.assertAlmostEqual(manifest['run']['analysis_outcome']['calculations']['lowest_coverage'], 0.8)

    def test_complete_row_is_unchanged(self):
        """完整结果不带覆盖率，行版本仍为7。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            rows, manifest, _ = self.run_plan(config(times=tuple(range(11))), folder)
        self.assertIsNone(rows[0].coverage)
        self.assertEqual(rows[0].status, 'complete')
        self.assertNotIn('lowest_coverage', manifest['run']['analysis_outcome']['calculations'])

    def test_readable_and_exchange_tables(self):
        """可读表说明写“有效覆盖80.00%”；csv交换表只在出现部分有效行时多一列coverage。参数: 无。返回: None。异常: 断言。"""
        with TemporaryDirectory() as folder:
            _, manifest, out = self.run_plan(config(), folder)
            text = '\n'.join(path.read_text(encoding='utf-8-sig') for path in out.glob('*.csv'))
            self.assertIn('only the valid part counted (valid coverage 80.00%)', text)
            self.assertTrue(any('lowest valid coverage 80.00%' in item for item in manifest.get('result_messages', [])))
        with TemporaryDirectory() as folder:
            _, _, out = self.run_plan(config(tables='csv'), folder)
            table = next(path for path in out.glob('*.csv') if 'calculation' in path.name)
            header = next(csv.reader(table.open(encoding='utf-8')))
            self.assertEqual(header[-1], 'coverage')
        with TemporaryDirectory() as folder:
            _, _, out = self.run_plan(config(times=tuple(range(11)), tables='csv'), folder)
            table = next(path for path in out.glob('*.csv') if 'calculation' in path.name)
            self.assertNotIn('coverage', next(csv.reader(table.open(encoding='utf-8'))))

    def test_codec_round_trip_and_validation(self):
        """带覆盖率的行以版本17写入暂存并原样读回；完整结果或越界的覆盖率被拒绝。参数: 无。返回: None。异常: 断言。"""
        from chronaxis.core.types import QualityFlag as Q
        row = SummaryCalculationRow(0, 'd', 'e', 's', 'energy', 'integral', 'session', None, 80.0, 'J', 'partial',
                                    'partial_coverage', Q.STALE, coverage=0.8)
        payload = encode_row(row, 65536)
        self.assertEqual(json.loads(payload)['row_schema_version'], 17)
        self.assertEqual(decode_row(payload, 65536), row)
        for status, coverage in (('complete', 0.8), ('partial', 1.5)):
            with self.subTest(status=status, coverage=coverage), self.assertRaises(ValueError):
                SummaryCalculationRow(0, 'd', 'e', 's', 'energy', 'integral', 'session', None, 80.0, 'J', status,
                                      'partial_coverage', Q.STALE, coverage=coverage)


if __name__ == '__main__':
    unittest.main()
