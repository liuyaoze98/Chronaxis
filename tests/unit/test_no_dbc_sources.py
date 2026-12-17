"""不带DBC的CAN来源（FRAME-CONVERT-01/C1、C2）的测试：只导出原始报文时可以不写dbc_by_channel，要解码时在计划阶段报错。

2026-12-15 | [school] liuyaoze。
输入: 沿用test_direct_export_flow的输入构造（各两份小ASC或小BLF，带日期），配置用面向用户的写法，经AnalysisPlan.from_dict建立计划。
真值依据: DBC只用于解码信号，不改变原始报文：同一组文件、同一导出设置，带DBC（并做电压积分）与不带DBC（不做计算）
    导出的帧文件逐字节相同。分别比较直接导出、关掉直接导出的逐帧导出（来源游标读取原帧），以及逐帧导出时两个进程读取
    （跨进程传递来源声明与元数据）。
覆盖: 运行三条读取路径；信号、报文重采样用到没有DBC的来源时报错并指向$.sources[0].dbc_by_channel；原始报文CSV没有DBC
    又没有通道列时报错；explain说明来源没有DBC；直接调用旧BLF读取链时报错。
"""

from copy import deepcopy
from pathlib import Path
import unittest

import test_direct_export_flow as flow
import test_direct_csv as csvflow
from published_paths import export_root, published_file

from chronaxis import AnalysisPlan, AnalysisRunner, PlanValidationError
from chronaxis.configuration.explanation import explanation_text


class NoDBCSourceTests(unittest.TestCase):
    """不写dbc_by_channel的CAN来源：导出与带DBC时逐字节相同，解码类配置在计划阶段报错。"""

    # 复用整条流程对照测试的输入构造与运行方法，不继承它的测试用例。
    setUp = flow.DirectExportFlowTests.setUp
    asc_rows = flow.DirectExportFlowTests.asc_rows
    asc = flow.DirectExportFlowTests.asc
    blf = flow.DirectExportFlowTests.blf
    paths = flow.DirectExportFlowTests.paths
    config = flow.DirectExportFlowTests.config
    run_once = flow.DirectExportFlowTests.run_once

    def without_dbc(self, raw: dict) -> dict:
        """去掉DBC与要解码的配置项。参数: raw (dict): config()建立的配置。返回: 新配置dict（不改原配置）。异常: 无。"""
        result = deepcopy(raw)
        result['sources'][0].pop('dbc_by_channel')
        result['signals'] = []
        result.pop('calculations', None)
        return result

    def frames(self, outcome: tuple) -> bytes:
        """取出一次运行唯一导出目录里的帧文件内容。参数: outcome (tuple): run_once的返回值。返回: bytes。异常: 断言失败或I/O错误。"""
        self.assertEqual(outcome[0], 'ok', outcome)
        published = outcome[2]
        import json
        records = [json.loads(line) for line in published_file(published, 'exports.jsonl').read_text(encoding='utf-8').splitlines()]
        record, = [item for item in records if item['export_type'] == 'can_frames']
        place = export_root(published) / record['directory']
        files = [item for item in place.iterdir() if item.name != 'manifest.json']
        self.assertEqual([item.name for item in files], ['frames.' + files[0].suffix[1:]])
        return files[0].read_bytes()

    def test_frames_match_with_dbc(self):
        """两种来源、两种目标：不带DBC导出的帧文件与带DBC时逐字节相同；三条读取路径各跑一次。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            sources = self.paths(kind)
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    raw = self.config(sources, target)
                    bare = self.without_dbc(raw)
                    direct = self.run_once(bare, True)
                    self.assertEqual(direct[-1]['direct'], 1)
                    self.assertEqual(self.frames(direct), self.frames(self.run_once(raw, True)))
                    old = self.run_once(bare, False)
                    self.assertEqual(old[-1], dict(direct=0, old=1, fallback=0))
                    self.assertEqual(self.frames(old), self.frames(self.run_once(raw, False)))
                    # 两个进程读取：来源声明（DBC为空）与读取元数据跨进程传递。
                    two = deepcopy(bare)
                    two['execution'] = dict(process_count=2)
                    self.assertEqual(self.frames(self.run_once(two, False)), self.frames(old))

    def test_decoding_needs_dbc(self):
        """信号与报文重采样用到没有DBC的来源时报错，位置为$.sources[0].dbc_by_channel，说明是哪一项要解码。
        参数: 无。返回: None。异常: 断言失败。"""
        raw = self.config(self.paths('asc'), 'asc')
        signal = deepcopy(raw)
        signal['sources'][0].pop('dbc_by_channel')
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(signal)
        self.assertIn('$.sources[0].dbc_by_channel', str(caught.exception))
        self.assertIn('signal voltage', str(caught.exception))
        grid = self.without_dbc(raw)
        grid['outputs']['can_frames']['resampling'] = {'period': '0.25s', 'max_gap': '5s',
                                                       'messages': [dict(frame_id=256, continuous=['Voltage'])]}
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(grid)
        self.assertIn('$.sources[0].dbc_by_channel', str(caught.exception))
        self.assertIn('frame resampling', str(caught.exception))

    def test_explain_and_legacy_reader(self):
        """explain说明来源没有DBC；把计划里的BLF来源直接交给旧读取链时报错。参数: 无。返回: None。异常: 断言失败。"""
        plan = AnalysisPlan.from_dict(self.without_dbc(self.config(self.paths('asc'), 'asc')))
        self.assertIn('no DBC', explanation_text(plan, AnalysisRunner().explain(plan)))
        blf = AnalysisPlan.from_dict(self.without_dbc(self.config(self.paths('blf'), 'blf')))
        source = blf.sources[0]
        self.assertEqual((source.source_type, source.config.dbc_path, source.config.channel), ('can_blf', None, None))
        from chronaxis.execution.can_reader import BudgetedLegacyCANSourceAdapter
        from chronaxis.results.budget import ResourceBudget
        with self.assertRaises(ValueError) as caught:
            BudgetedLegacyCANSourceAdapter(ResourceBudget(), source.config, blf.dataset.session_id, (), work_dir=self.root / 'legacy')
        self.assertIn('needs a DBC', str(caught.exception))


class NoDBCRawCSVTests(unittest.TestCase):
    """不写dbc_by_channel的原始报文CSV：有通道列时可以导出，没有通道列时报错。"""

    setUp = csvflow.DirectCSVTests.setUp

    def test_channel_column(self):
        """layout映射了通道列时计划成立；去掉通道列又没有DBC时报错，位置为parser.layout.fields.channel。
        参数: 无。返回: None。异常: 断言失败。"""
        fields = deepcopy(csvflow.FIELDS)
        source = dict(source_type='raw_can_csv', paths=[str(self.root / 'a.csv')], time=dict(unit='s'),
                      reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=fields)))
        raw = dict(config_version=4, dataset=dict(name='nodbc'), sources=[source], signals=[],
                   outputs=dict(can_frames=dict(format='asc', name='frames')))
        AnalysisPlan.from_dict(deepcopy(raw))
        fields.pop('channel')
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(raw)
        self.assertIn('layout.fields.channel', str(caught.exception))
        self.assertIn('channel column', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
