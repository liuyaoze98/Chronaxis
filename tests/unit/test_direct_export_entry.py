"""直接导出接入运行流程的几个部件：导出索引的预留序号、进入条件的判断，以及静态来源执行声明（FIX-EXPORT-01/D4、C1）。

输入: 测试内写的小文件与由面向用户的配置建立的计划。输出: 无，只断言。
预留序号: 直接导出在读取结束后才写出各份导出，先用reserve()占住序号；其间登记的其他导出取后面的序号，
    发布出来的索引仍按序号连续排列。
进入条件: direct_frame_source()只看计划，不读文件；不满足时返回None，原帧导出走原有路径。
静态声明: 原帧导出走直接导出时，分析按去掉原帧导出的计划运行；explain的来源执行声明（读取进程上限、是否写归并暂存）
    按同一份分析计划给出，与实际运行一致。
整条运行流程的对照见test_direct_export_flow。
"""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import json
import unittest

from chronaxis import AnalysisPlan
from chronaxis.core.models import Interval
from chronaxis.execution import record_exports
from chronaxis.execution.record_exports import DirectFrameSource, direct_frame_source, split_frame_export
from chronaxis.planning.process_execution import source_execution_facts
from chronaxis.results.artifact_exports import ArtifactExportStore
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import ResultClosedError
from chronaxis.sources.asc import ASCSpec
from chronaxis.sources.blf import BLFSpec
from chronaxis.sources.file_merge_auto import resolve_plan_file_merge


class DirectExportEntryTests(unittest.TestCase):
    """预留的导出序号按号登记；进入条件只在适用的计划上成立。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: I/O错误。"""
        self.temporary = TemporaryDirectory(prefix='direct-entry-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()
        self.dbc = Path(__file__).parents[2] / 'src/chronaxis/configuration/templates/shared/sample.dbc'

    @staticmethod
    def fill(path, text):
        """在一份导出的目录里写两个文件。参数: path为尚不存在的目录；text为数据文件内容。返回: None。异常: I/O错误。"""
        path.mkdir()
        (path / 'manifest.json').write_text('{}', encoding='utf-8')
        (path / 'frames.asc').write_text(text, encoding='utf-8')

    def test_reserved_numbers_are_registered_later_in_any_order(self):
        """预留的序号稍后登记、先后不限；其间的其他导出取后面的序号；发布的索引按序号连续。
        参数: 无。返回: None。异常: 断言失败。"""
        store = ArtifactExportStore(self.budget, self.root / 'exports', 'session', 'school', integrity=False)
        self.addCleanup(store.close)
        first, first_path = store.reserve()
        self.assertEqual((first, first_path.name), (0, 'export-00000000'))
        # 其间照常登记的一份导出取下一个序号。
        self.fill(store.next_path(), 'middle')
        store.append('signal_csv', 'session', Interval(0, 5))
        second, second_path = store.reserve()
        self.assertEqual((second, second_path.name, store.count), (2, 'export-00000002', 3))
        # 没有预留的序号、重复登记都被拒绝；这两次检查先于任何读写，不影响索引。
        for index in (1, 7, '0'):
            with self.assertRaises(ValueError):
                store.append('can_frames', 'segments', Interval(0, 1), index=index)
        # 有预留未登记时不能封口。
        with self.assertRaises(ResultClosedError):
            store.seal()
        self.fill(second_path, 'second-range')
        store.append('can_frames', 'segments', Interval(20, 30), segment_id='s2', index=second,
                     completed_files=[dict(name='frames.asc', bytes=12), dict(name='manifest.json', bytes=2)])
        self.fill(first_path, 'first')
        store.append('can_frames', 'segments', Interval(0, 10), segment_id='s1', index=first)
        with self.assertRaises(ValueError):
            store.append('can_frames', 'segments', Interval(0, 10), index=first)
        store.seal()
        published = self.root / 'published'
        published.mkdir()
        index = store.copy_to(published)
        records = [json.loads(line) for line in index.read_text(encoding='utf-8').splitlines()]
        self.assertEqual([(item['index'], item['directory'], item['export_type'], item['segment_id'], item['interval']) for item in records],
                         [(0, 'export-00000000', 'can_frames', 's1', [0, 10]), (1, 'export-00000001', 'signal_csv', None, [0, 5]),
                          (2, 'export-00000002', 'can_frames', 's2', [20, 30])])
        self.assertEqual([(published / 'exports' / item['directory'] / 'frames.asc').read_text(encoding='utf-8') for item in records],
                         ['first', 'middle', 'second-range'])
        store.close()
        self.assertEqual(self.budget.ram_bytes, 0)

    def plan(self, paths, **changes):
        """由面向用户的配置建立计划并确定文件合并方式。参数: paths为来源文件；changes覆盖顶层键或原帧导出项（键以export_开头）。
        返回: AnalysisPlan。异常: 配置校验错误。"""
        raw = dict(config_version=4, dataset=dict(name='entry'),
                   sources=[dict(paths=paths, dbc_by_channel={'1': str(self.dbc)})],
                   signals=[dict(name='voltage', field=dict(frame_id=256, signal='Voltage'), dtype='float64', unit='V', valid_for='3s')],
                   calculations=[dict(name='area', operation='integral', expr='voltage')],
                   outputs=dict(can_frames=dict(format='asc', name='frames')))
        for key, value in changes.items():
            if key.startswith('export_'):
                raw['outputs']['can_frames'][key[7:]] = value
            elif key.startswith('source_'):
                raw['sources'][0][key[7:]] = value
            else:
                raw[key] = value
        return resolve_plan_file_merge(AnalysisPlan.from_dict(raw))

    def blf_files(self, can):
        """用python-can写两份各一帧的BLF，第二份晚10秒。参数: can为python-can模块。返回: 两个路径字符串的列表。异常: 写文件错误。"""
        binaries = []
        for number, name in enumerate(('b1.blf', 'b2.blf')):
            path = self.root / name
            with can.BLFWriter(str(path)) as writer:
                writer.on_message_received(can.Message(timestamp=1700000000.0 + 10 * number, arbitration_id=0x100,
                                                       is_extended_id=False, data=b'\x05\x01'))
            binaries.append(str(path))
        return binaries

    def test_static_declaration_follows_the_analysis_plan(self):
        """explain的来源执行声明按分析实际使用的计划给出：原帧导出走直接导出时，与没有请求导出时相同。
        参数: 无。返回: None。异常: 断言失败或缺可选CAN依赖时跳过。
        纯BLF、按时间归并、读取进程上限为1、只算会话积分的计划，保留积分专用通道时（CHRONAXIS_DIRECT_INTEGRALS=1）由一个文件工作进程
        读取并写归并暂存。带上能走直接导出的原帧导出后，分析部分仍走这条路径，声明应相同；原帧导出走原有路径时要保留原帧，
        在当前进程归并，声明为不建读取进程、不写归并暂存。
        默认情况下这类计划改由按列路径处理（PERF-ROUND3-01），在当前进程归并，带不带直接导出的声明都是不建读取进程、不写归并暂存。
        开了完整性核对时原帧导出同样走直接导出（FIX-EXPORT-03/A2），声明与同一份配置不带导出时相同。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        binaries = self.blf_files(can)
        common = dict(source_file_merge='merge_by_time', source_time=dict(offset='-1700000000s'), execution=dict(process_count=1))

        def declared(plan):
            """取计划的(读取进程上限, 是否写归并暂存)。参数: plan为AnalysisPlan。返回: 二元组。异常: 无。"""
            facts = source_execution_facts(plan)
            self.assertEqual(len(facts), 1)
            return facts[0]['read_process_limit'], facts[0]['temporary_merge_files']

        with_export = self.plan(binaries, **common)
        without = replace(with_export, outputs=replace(with_export.outputs, can_frames=None))
        # 默认：按列路径处理，带不带直接导出声明相同。
        self.assertEqual(declared(without), (0, False))
        self.assertEqual(declared(with_export), (0, False))
        # 保留积分专用通道：由文件工作进程读取并写归并暂存，带不带直接导出声明仍相同。
        with mock.patch.dict('os.environ', {'CHRONAXIS_DIRECT_INTEGRALS': '1'}):
            self.assertEqual(declared(without), (1, True))
            self.assertEqual(declared(with_export), (1, True))
        # 分出去的分析计划不带原帧导出，导出声明仍是原计划里的那一项。
        direct, analysis, reduced, before = split_frame_export(with_export)
        self.assertIsNone(analysis.outputs.can_frames)
        self.assertIs(direct.option, with_export.outputs.can_frames)
        self.assertEqual((reduced.for_source(direct.option.source).active, before.active), (True, True))
        self.assertIsNone(split_frame_export(without))
        # 原帧导出走原有路径：总开关关闭。
        with mock.patch.object(record_exports, 'DIRECT_EXPORT_ENABLED', False), \
                mock.patch.dict('os.environ', {'CHRONAXIS_DIRECT_INTEGRALS': '1'}):
            self.assertIsNone(split_frame_export(with_export))
            self.assertEqual(declared(with_export), (0, False))
        # 开了完整性核对：原帧导出照样分出去走直接导出，分析部分的声明与不带导出时相同。
        checked = self.plan(binaries, diagnostics=dict(integrity=True), **common)
        self.assertIsNotNone(split_frame_export(checked))
        unchecked = replace(checked, outputs=replace(checked.outputs, can_frames=None))
        self.assertEqual(declared(checked), declared(unchecked))

    def test_entry_conditions(self):
        """ASC或BLF文件来源时走直接导出，重采样（未知报文原样保留或取最近邻）、开完整性核对或追溯时也适用；其余情况返回None。
        参数: 无。返回: None。异常: 断言失败或缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        texts = []
        for name in ('a1.asc', 'a2.asc'):
            path = self.root / name
            path.write_text('base hex  timestamps absolute\n   0.500000 1  100             Rx   d 2 05 01\n', encoding='ascii')
            texts.append(str(path))
        binaries = self.blf_files(can)
        # ASC来源：逐文件声明原样取用，合并方式为运行开始时确定的那一种。
        plan = self.plan(texts, source_file_merge='strict_validation')
        found = direct_frame_source(plan)
        self.assertIs(type(found), DirectFrameSource)
        self.assertEqual((found.files, found.file_merge, found.fallback), (plan.sources[0].config.inputs, 'concatenate', None))
        self.assertTrue(all(type(item) is ASCSpec for item in found.files))
        self.assertIs(found.option, plan.outputs.can_frames)
        # BLF来源：整个来源共用一个偏移与时区，逐文件声明与来源游标建立的相同。
        plan = self.plan(binaries, source_file_merge='merge_by_time', source_time=dict(offset='-1700000000s'))
        found = direct_frame_source(plan)
        self.assertEqual(found.file_merge, 'time_order')
        self.assertEqual(found.files, tuple(BLFSpec(Path(path), -1700000000 * 10**9, None) for path in binaries))
        # ASC与BLF混在一个来源里也适用。
        found = direct_frame_source(self.plan([texts[0], binaries[0]], source_file_merge='strict_validation',
                                              source_time=dict(offset='-1700000000s'), export_source_time_reference='epoch'))
        self.assertEqual([type(item) for item in found.files], [ASCSpec, BLFSpec])
        # 重采样：未知报文原样保留（默认，FIX-EXPORT-02）与取最近邻（FIX-EXPORT-03/N4）时都适用。
        rules = [{'channel': 1, 'frame_id': 256, 'is_extended': False, 'is_fd': False, 'continuous': ['Voltage'], 'protected': ['Mode']}]
        resampled = self.plan(texts, source_file_merge='strict_validation', calculations=[], export_resampling={
            'period': '0.5s', 'max_gap': '5s', 'messages': rules})
        self.assertIs(direct_frame_source(resampled).option, resampled.outputs.can_frames)
        nearest = self.plan(texts, source_file_merge='strict_validation', calculations=[], export_resampling={
            'period': '0.5s', 'max_gap': '5s', 'unknown_policy': 'nearest', 'max_distance': '1s', 'messages': rules})
        self.assertIs(direct_frame_source(nearest).option, nearest.outputs.can_frames)
        # 开完整性核对或追溯也适用（FIX-EXPORT-03/A2）。
        for diagnostics in (dict(integrity=True), dict(trace=True)):
            checked = self.plan(texts, source_file_merge='strict_validation', diagnostics=diagnostics)
            self.assertIs(direct_frame_source(checked).option, checked.outputs.can_frames)
        # 不适用：没有原帧导出、合并方式尚未确定、总开关关闭。
        plan = self.plan(texts, source_file_merge='strict_validation')
        self.assertIsNone(direct_frame_source(replace(plan, outputs=replace(plan.outputs, can_frames=None))))
        source = plan.sources[0]
        pending = replace(plan, sources=(replace(source, config=replace(source.config, file_merge='unset')),))
        self.assertIsNone(direct_frame_source(pending))
        with mock.patch.object(record_exports, 'DIRECT_EXPORT_ENABLED', False):
            self.assertIsNone(direct_frame_source(plan))
        self.assertIsNotNone(direct_frame_source(plan))


if __name__ == '__main__':
    unittest.main()
