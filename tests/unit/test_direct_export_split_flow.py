"""按源文件分开写出（EXPORT-SPLIT-01）在整条运行流程里的测试：发布、导出索引、走不了直接导出时报错、重采样、配置校验。

输入: 沿用test_direct_export_flow的输入构造（各两份小ASC或小BLF，样例DBC，电压积分加原帧导出的配置），
    另构造300个文件名很长的ASC分卷。配置用面向用户的写法，经AnalysisPlan.from_dict建立计划。
真值依据: 同一份配置写split: false（合成一个文件）跑一次作对照：分开写出的各文件合起来与合成文件逐帧相同
    （ASC比报文行的多重集合，BLF比python-can读回的各帧），每个文件里的帧按时间不减；文件名由name: "{source}"给出，
    即源文件名换扩展名。
覆盖: 写split: true时分开写出（两种来源、两种目标、整会话与全部窗口；FRAME-CONVERT-01起split省略时为false）；
    300个源文件且文件名很长（导出目录与导出索引超过原来16个文件、64 KiB一行的上限）；关掉直接导出或直接导出不处理时报错并提示
    删去split或写false，写split: false时照旧走逐帧导出；重采样时生成帧写进所依据原帧所在源文件的输出；
    split的取值、重名在计划阶段报错；resolve显示省略split时的默认值false。
"""

from copy import deepcopy
from pathlib import Path
from unittest import mock
import json
import unittest

import test_direct_export_flow as flow
import test_direct_export_resampling as resampling
from published_paths import export_root, published_file

from chronaxis import AnalysisPlan, PlanValidationError
from chronaxis.execution import record_exports
from chronaxis.results.direct_frames import DirectExportUnsupported


class SplitFlowTests(unittest.TestCase):
    """分开写出（split: true，name含{source}）的整条流程：发布结果与合成一个文件逐帧对应，不能分开时如实报错。"""

    # 复用整条流程对照测试的输入构造与运行方法，不继承它的测试用例。
    setUp = flow.DirectExportFlowTests.setUp
    asc_rows = flow.DirectExportFlowTests.asc_rows
    asc = flow.DirectExportFlowTests.asc
    blf = flow.DirectExportFlowTests.blf
    paths = flow.DirectExportFlowTests.paths
    run_once = flow.DirectExportFlowTests.run_once
    windows = staticmethod(flow.DirectExportFlowTests.windows)

    def config(self, paths: list, target: str, **changes) -> dict:
        """建立与test_direct_export_flow相同、但写split: true与name: "{source}"（按源文件命名）的配置。
        参数: paths (list): 来源文件。target (str): 导出格式。changes: 覆盖或删除（值为None）顶层键。返回: 配置dict。异常: 无。"""
        raw = flow.DirectExportFlowTests.config(self, paths, target, **changes)
        raw['outputs']['can_frames'].update(split=True, name='{source}')
        return raw

    def exports(self, published) -> list:
        """读发布结果里的导出索引。参数: published: result.write的返回值。返回: [(导出目录Path, 索引记录dict)]。异常: I/O错误。"""
        records = [json.loads(line) for line in published_file(published, 'exports.jsonl').read_text(encoding='utf-8').splitlines()]
        return [(export_root(published) / record['directory'], record) for record in records if record['export_type'] == 'can_frames']

    def frames(self, path: Path) -> list:
        """读一个帧文件里的各帧，供多重集合比较。参数: path (Path): ASC或BLF文件。
        返回: ASC为报文行（bytes）列表；BLF为(纳秒, ID, 扩展, 远程, 错误帧, 通道, DLC, 数据)列表。异常: 读取错误。"""
        if path.suffix == '.asc':
            # 直接导出写的ASC固定是4行文件头、报文行、End TriggerBlock与行尾的空串。
            lines = path.read_bytes().split(b'\r\n')
            self.assertEqual(lines[-2:], [b'End TriggerBlock', b''], path)
            return lines[4:-2]
        with self.can.BLFReader(str(path)) as reader:
            return [(round(m.timestamp * 10**9), m.arbitration_id, m.is_extended_id, m.is_remote_frame, m.is_error_frame, m.channel,
                     m.dlc, bytes(m.data)) for m in reader]

    @staticmethod
    def stamp(item) -> float:
        """取一帧的时刻，用来核对每个文件里时间不减。参数: item: frames()返回的一项。返回: float。异常: 无。"""
        return float(item.split()[0]) if type(item) is bytes else item[0]

    def compare(self, raw: dict, sources: list) -> list:
        """分开写出与split: false各跑一次直接导出并对照。

        参数: raw (dict): 写split: true的配置。sources (list): 来源文件路径。返回: 分开写出那次的[(导出目录, 索引记录)]。
        异常: 断言失败。核对见模块说明；还核对两次都只调用了直接导出，导出索引登记的文件与目录里的文件一致。
        """
        target = raw['outputs']['can_frames']['format']
        merged = deepcopy(raw)
        merged['outputs']['can_frames'].update(split=False, name='frames')
        one, two = self.run_once(merged, True), self.run_once(raw, True)
        for outcome in (one, two):
            self.assertEqual(outcome[0], 'ok', outcome)
            self.assertEqual(outcome[-1], dict(direct=1, old=0, fallback=0))
        stems = {Path(path).stem + '.' + target for path in sources}
        first, second = self.exports(one[2]), self.exports(two[2])
        self.assertEqual(len(first), len(second))
        for (whole, _), (place, record) in zip(first, second):
            names = sorted(item.name for item in place.iterdir() if item.name != 'manifest.json')
            self.assertTrue(set(names) <= stems, names)
            self.assertEqual(sorted(item['name'] for item in record['files']), sorted(names + ['manifest.json']))
            manifest = json.loads((place / 'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual((manifest['split'], [item['name'] for item in manifest['source_files']]), (True, names))
            pieces = []
            for name in names:
                found = self.frames(place / name)
                self.assertEqual([self.stamp(item) for item in found], sorted(self.stamp(item) for item in found), name)
                pieces += found
            reference = self.frames(whole / ('frames.' + target))
            self.assertEqual(sorted(pieces, key=repr), sorted(reference, key=repr))
            other = json.loads((whole / 'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual({key: manifest[key] for key in ('frames', 'generated', 'passthrough', 'date_line_ns', 'range_ns')},
                             {key: other[key] for key in ('frames', 'generated', 'passthrough', 'date_line_ns', 'range_ns')})
        return second

    # ---- 用例 ----

    def test_split_writes_one_file_per_source(self):
        """写split: true：两种来源、两种目标，整会话与全部窗口，两份文件首尾相接或逐帧交错。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            for gap in (10.0, 1.25):
                sources = self.paths(kind, gap=gap)
                for target in ('asc', 'blf'):
                    with self.subTest(kind=kind, gap=gap, target=target):
                        raw = self.config(sources, target)
                        if gap < 10.0:
                            # 两份BLF交叠超过1秒，自动选择会报错；确属同一次记录时显式按时间归并（ASC写了也一样）。
                            raw['sources'][0]['file_merge'] = 'merge_by_time'
                        exported = self.compare(raw, sources)
                        self.assertEqual(len(exported), 1)
                        self.assertEqual(len(exported[0][1]['files']), 3)
                        self.windows(raw, {'windows': 'all'})
                        self.compare(raw, sources)

    def test_many_long_named_sources(self):
        """600个文件名很长的ASC分卷各写一个文件：导出目录601个文件，导出索引的一行超过64 KiB。参数: 无。返回: None。异常: 断言失败。

        各卷的日期行依次晚1秒，每卷一行0x100报文；文件名125个字符（输出文件名上限128）。发布后的索引记录去掉了文件身份，
        仍超过64 KiB，内部索引那一行（另带身份）更长，所以必须用放大的行上限才能完成。
        """
        sources, count = [], 600
        for number in range(count):
            total = 59 * 60 + 6 + number  # 自03:00:00起的秒数。
            clock = f'{3 + total // 3600:02d}:{total // 60 % 60:02d}:{total % 60:02d}.250'
            sources.append(self.asc(f'volume_{"x" * 110}_{number:03d}.asc', [f'   0.100000 1  100             Rx   d 2 {number % 200:02X} 01'],
                                    clock))
        raw = self.config(sources, 'asc')
        # 各卷首尾相接：按文件先后接续。按时间归并时分析读取按文件数估算内存，600个文件超过默认预算（与本任务无关）。
        raw['sources'][0]['file_merge'] = 'strict_validation'
        outcome = self.run_once(raw, True)
        self.assertEqual(outcome[0], 'ok', outcome)
        (place, record), = self.exports(outcome[2])
        self.assertEqual(len(record['files']), count + 1)
        self.assertGreater(len(json.dumps(record, ensure_ascii=False).encode('utf-8')), 65536)
        names = sorted(item.name for item in place.iterdir() if item.name != 'manifest.json')
        self.assertEqual(names, sorted(Path(path).name for path in sources))
        # 第number卷的那一行写在共同日期行（第0卷）之后number+0.1秒处。
        for number in (0, 1, 2, count - 1):
            line = (place / Path(sources[number]).name).read_bytes().split(b'\r\n')[4]
            self.assertEqual(line.split()[0], f'{number + 0.1:.6f}'.encode('ascii'))

    def test_reports_when_direct_export_is_not_used(self):
        """写split: true而走不了直接导出（关掉直接导出、直接导出不处理）时报错并提示删去split或写false；写split: false照旧完成。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        raw = self.config(sources, 'blf')
        outcome = self.run_once(raw, False)
        self.assertEqual(outcome[0], 'error', outcome)
        self.assertIn('remove split or set it to false', outcome[2])
        self.assertEqual(outcome[-1], dict(direct=0, old=0, fallback=0))
        merged = deepcopy(raw)
        merged['outputs']['can_frames'].update(split=False, name='frames')
        self.assertEqual(self.run_once(merged, False)[0], 'ok')

        def refuse(*args, **kwargs):
            """模拟直接导出不处理这批内容。参数: 原参数。返回: 无。异常: DirectExportUnsupported。"""
            raise DirectExportUnsupported('测试：不认这批内容')

        with mock.patch.object(record_exports, 'export_frames_directly', refuse):
            outcome = self.run_once(raw, True)
            self.assertEqual(outcome[0], 'error', outcome)
            self.assertIn('Writing one file per source file failed', outcome[2])
            self.assertIn('测试：不认这批内容', outcome[2])
            self.assertEqual(outcome[-1]['fallback'], 0)
            self.assertEqual(self.run_once(merged, True)[-1]['fallback'], 1)

    def test_resampling_writes_generated_frames_with_their_source(self):
        """重采样时分开写出：各文件合起来与合成一个文件相同（含生成帧），每个文件里时间不减。参数: 无。返回: None。异常: 断言失败。"""
        for gap in (10.0, 1.25):
            sources = self.paths('asc', gap=gap)
            for target in ('asc', 'blf'):
                with self.subTest(gap=gap, target=target):
                    raw = self.config(sources, target)
                    raw['outputs']['can_frames']['resampling'] = {'period': '0.25s', 'max_gap': '5s',
                                                                  'messages': [dict(resampling.DirectResamplingFlowTests.RULE)]}
                    (place, _), = self.compare(raw, sources)
                    manifest = json.loads((place / 'manifest.json').read_text(encoding='utf-8'))
                    self.assertGreater(manifest['generated'], 0)
                    self.assertEqual(len(manifest['source_files']), 2)

    def test_configuration_checks(self):
        """split只接受true、false；两个源文件得到同一个输出名时在计划阶段报错（位置为name）；省略split时resolve --defaults写明split: false。
        参数: 无。返回: None。异常: 断言失败。"""
        sources = self.paths('asc')
        for value in ('yes', None, 1):
            raw = self.config(sources, 'asc')
            raw['outputs']['can_frames']['split'] = value
            with self.assertRaises(PlanValidationError) as caught:
                AnalysisPlan.from_dict(raw)
            self.assertIn('$.outputs.can_frames.split', str(caught.exception))
        twin = self.root / 'other'
        twin.mkdir()
        copy = twin / Path(sources[0]).name
        copy.write_bytes(Path(sources[0]).read_bytes())
        raw = self.config([sources[0], str(copy)], 'blf')
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(raw)
        self.assertIn('$.outputs.can_frames.name', str(caught.exception))
        self.assertIn('get the same output file name', str(caught.exception))
        raw['outputs']['can_frames'].update(split=False, name='frames')
        self.assertFalse(AnalysisPlan.from_dict(raw).outputs.can_frames.spec.split)
        from chronaxis.configuration.resolution import resolved_configuration
        path = self.root / 'resolve.json'
        omitted = self.config(sources, 'asc')
        omitted['outputs']['can_frames'].pop('split')
        omitted['outputs']['can_frames']['name'] = 'frames'
        path.write_text(json.dumps(omitted, ensure_ascii=False), encoding='utf-8')
        self.assertIs(resolved_configuration(path, defaults=True)['outputs']['can_frames']['split'], False)


if __name__ == '__main__':
    unittest.main()
