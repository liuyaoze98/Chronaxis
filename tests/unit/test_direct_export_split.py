"""按源文件分开写出（EXPORT-SPLIT-01）的单元测试：直接导出引擎、文件名规则、计划校验与逐帧导出的拒绝。

输入: 测试内构造的小ASC（带日期行、手写行）与小BLF（python-can写出）。输出: 临时目录里的导出目录。
真值依据: 分开写出与合成一个文件（split=False）用同一个写出依据，各帧的写出时刻相同，只是按源文件分到不同的文件里。
    所以“各文件的帧合起来”应与同一输入、同一范围合成一个文件的导出逐帧相同，各文件的文件头（ASC日期行、BLF文件头开始时刻）
    与合成文件相同，每个文件里的帧都来自同名源文件、按时间不减。第一例的ASC各行另由手算给出。
覆盖: ASC两卷交错时共用第一帧所在文件的日期行；四种格式组合加写成CSV；整会话、窗口与显式分析范围（只有部分源文件有帧、
    一帧都没有）；中途取消、内容不在范围内与磁盘配额不够时不留文件；20个源文件（超过默认的16个）且文件名带中文、
    开着完整性核对时每个文件各有摘要；输出文件名的重名、过长与非法字符；配置里split的取值与重名在计划阶段报错；
    逐帧导出拒绝分开写出。整条运行流程（发布、导出索引、走不了直接导出时报错、重采样）见test_direct_export_split_flow。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

import numpy as np

import test_direct_frame_export as base

from chronaxis.core.models import Interval
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_frame_export import DirectRange, export_frames_directly
from chronaxis.results.direct_frames import DirectExportUnsupported
from chronaxis.results.errors import BudgetExceededError
from chronaxis.results.frame_exports import FrameExportSpec, _asc_head, export_can_frames, split_output_names
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFSpec


class SplitExportTests(unittest.TestCase):
    """分开写出的各文件与合成一个文件的导出逐帧对应，文件头相同；失败不留文件。"""

    # 复用合成一个文件那组测试的输入构造（写ASC、写BLF、取导出目录、读清单、原读取器读出），不继承它的测试用例。
    asc = base.DirectFrameExportTests.asc
    blf = base.DirectFrameExportTests.blf
    place = base.DirectFrameExportTests.place
    manifest = base.DirectFrameExportTests.manifest
    records = base.DirectFrameExportTests.records
    fields = base.DirectFrameExportTests.fields
    interleaved = base.DirectFrameExportTests.interleaved
    assert_leftovers_removed = base.DirectFrameExportTests.assert_leftovers_removed

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='direct-split-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()
        self.serial = 0

    def run_direct(self, files: tuple, merge: str, spec: FrameExportSpec, ranges: list, **tuning) -> tuple:
        """跑一次直接导出。
        参数: files (tuple): 文件声明。merge (str): 文件合并方式。spec (FrameExportSpec): 写出规格。ranges (list): DirectRange列表。
            tuning: 线程数、块大小与完整性核对等。
        返回: (结果列表, 观测首末时间)。异常: 引擎的异常。结束后账本上不应留有内存预约。"""
        try:
            return export_frames_directly(files, merge, spec, ranges, self.budget, source='can', device_label='school', **tuning)
        finally:
            self.assertEqual(self.budget.ram_bytes, 0)

    @staticmethod
    def data_names(directory: Path) -> list:
        """列出导出目录里除清单以外的文件名。参数: directory (Path): 导出目录。返回: 排好的文件名列表。异常: I/O错误。"""
        return sorted(item.name for item in directory.iterdir() if item.name != 'manifest.json')

    def frame_lines(self, path: Path) -> tuple:
        """取一份ASC导出的文件头与报文行。参数: path (Path): ASC文件。返回: (前4行文件头, 报文行列表)。异常: I/O错误。
        直接导出写的ASC固定是4行文件头、报文行、End TriggerBlock与行尾的空串。"""
        lines = path.read_bytes().split(b'\r\n')
        self.assertEqual(lines[-2:], [b'End TriggerBlock', b''])
        return lines[:4], lines[4:-2]

    def blf_messages(self, path: Path) -> tuple:
        """用python-can读一份BLF导出。参数: path (Path): BLF文件。返回: (文件头开始时刻（秒）, [(纳秒, 帧字段)])。异常: 读取错误。"""
        from chronaxis.legacy.worker import _frame
        with self.can.BLFReader(str(path)) as reader:
            found = [(round(message.timestamp * 10**9), self.fields(_frame(message))) for message in reader]
            return reader.start_timestamp, found

    # ---- 用例 ----

    def test_asc_volumes_share_one_date_line(self):
        """两卷ASC交错时，各写一个同名文件，共用第一帧所在文件a的日期行；b的各行时间加0.75秒。参数: 无。返回: None。异常: 断言失败。

        手算与test_direct_frame_export的第一例相同：b的日期比a晚0.75秒，b的各帧在a的零点之后0.75、1.0、1.25、2.75秒。
        a.asc原样保留a的各行；b.asc的各行时间文字右对齐写在原来的位置，制表符开头的那行也一样。
        块大小与线程数不同时输出逐字节相同。
        """
        files = self.interleaved()
        origin = (base.DAY_SECOND * 1000 + 250) * 10**6
        head = _asc_head(origin)
        wanted = {'a.asc': head + b'\r\n'.join(line.encode('ascii') for line in base.A_LINES) + b'\r\nEnd TriggerBlock\r\n',
                  'b.asc': head + b'\r\n'.join(line.encode('ascii') for line in [
                      '   0.750000 1  B1              Rx   d 1 B1', ' 1.000000 1  B2              Rx   d 1 b2',
                      '   1.250000 3  B3              Tx   d 8 00 01 02 03 04 05 06 07', '   2.750000 1  B4              Rx   d 1 B4'])
                  + b'\r\nEnd TriggerBlock\r\n'}
        for tuning in (dict(), dict(workers=1), dict(asc_block_bytes=64), dict(asc_block_bytes=150, workers=1)):
            place = self.place()
            results, _ = self.run_direct(files, 'time_order', FrameExportSpec('asc', split=True, name='{source}'),
                                         [DirectRange.whole_session(Interval(0, 2**62), False, place, 'all')], **tuning)
            self.assertEqual(self.data_names(place), ['a.asc', 'b.asc'], str(tuning))
            for name, content in wanted.items():
                self.assertEqual((place / name).read_bytes(), content, (name, tuning))
            result = results[0]
            self.assertEqual(result.frames, 9)
            self.assertEqual([item['name'] for item in result.files], ['a.asc', 'b.asc', 'manifest.json'])
            manifest = self.manifest(place)
            self.assertEqual((manifest['split'], manifest['frames'], manifest['date_line_ns']), (True, 9, origin))
            self.assertEqual(manifest['source_files'], [{'name': 'a.asc', 'input': 'a.asc', 'frames': 5},
                                                        {'name': 'b.asc', 'input': 'b.asc', 'frames': 4}])
            self.assertEqual(manifest['files'], [dict(item) for item in result.files[:2]])
        # 合成一个文件时清单里split为False、没有source_files。
        place = self.place()
        self.run_direct(files, 'time_order', FrameExportSpec('asc', split=False, name='frames'), [DirectRange.whole_session(Interval(0, 2**62), False, place)])
        manifest = self.manifest(place)
        self.assertEqual((manifest['split'], 'source_files' in manifest), (False, False))

    def compare_with_one_file(self, files: tuple, merge: str, target: str, count: int, ranges: callable, **tuning) -> list:
        """同一输入、同一组范围分别合成一个文件与分开写出，核对两者逐帧对应。

        参数: files (tuple): 文件声明。merge (str): 文件合并方式。target (str): 导出格式。count (int): 范围个数。
            ranges (callable): 给count个新目录建范围列表的函数，参数为目录列表。tuning: 线程数与块大小。
        返回: 分开写出的各导出目录。异常: 断言失败。
        核对: 每份导出里分开写出的文件名是“源文件名换扩展名”；ASC各文件的文件头与合成文件相同、报文行合起来与合成文件的报文行
            作为多重集合相同；BLF各文件的文件头开始时刻与合成文件相同、帧合起来按时间排好后与合成文件相同；CSV去掉序号后行相同、
            每个文件的序号从0连续编起。每个文件里的帧时间不减，帧数等于清单source_files里记的数。
        """
        one, split = [self.place() for _ in range(count)], [self.place() for _ in range(count)]
        self.run_direct(files, merge, FrameExportSpec(target, split=False, name='frames'), ranges(one), **tuning)
        results, _ = self.run_direct(files, merge, FrameExportSpec(target, split=True, name='{source}'), ranges(split), **tuning)
        stems = {spec.path.stem + '.' + target: spec.path.name for spec in files}
        for merged, place, result in zip(one, split, results):
            names = self.data_names(place)
            self.assertTrue(set(names) <= set(stems), names)
            manifest = self.manifest(place)
            self.assertEqual({item['name']: item['input'] for item in manifest['source_files']}, {name: stems[name] for name in names})
            counts = {item['name']: item['frames'] for item in manifest['source_files']}
            self.assertEqual(sum(counts.values()), result.frames)
            if self.manifest(merged)['frames'] == 0:
                # 范围里一帧都没有：合成一个文件时是只有文件头的空文件，分开写出时目录里只有清单。
                self.assertEqual((names, result.frames), ([], 0))
                continue
            if target == 'asc':
                head, joined = self.frame_lines(merged / 'frames.asc')
                pieces = []
                for name in names:
                    own_head, lines = self.frame_lines(place / name)
                    self.assertEqual(own_head, head, name)
                    times = [float(line.split()[0]) for line in lines]
                    self.assertEqual(times, sorted(times), name)
                    self.assertEqual(len(lines), counts[name])
                    pieces += lines
                self.assertEqual(sorted(pieces), sorted(joined))
            elif target == 'blf':
                start, joined = self.blf_messages(merged / 'frames.blf')
                pieces = []
                for name in names:
                    own_start, found = self.blf_messages(place / name)
                    self.assertEqual(own_start, start, name)
                    self.assertEqual([item[0] for item in found], sorted(item[0] for item in found), name)
                    self.assertEqual(len(found), counts[name])
                    pieces += found
                self.assertEqual(sorted(pieces, key=repr), sorted(joined, key=repr))
            else:
                rows = (merged / 'frames.csv').read_bytes().split(b'\n')
                self.assertEqual(rows[-1], b'')
                head, joined = rows[0], [row.split(b',', 1)[1] for row in rows[1:-1]]
                pieces = []
                for name in names:
                    own = (place / name).read_bytes().split(b'\n')
                    self.assertEqual((own[0], own[-1]), (head, b''))
                    self.assertEqual([int(row.split(b',', 1)[0]) for row in own[1:-1]], list(range(counts[name])))
                    pieces += [row.split(b',', 1)[1] for row in own[1:-1]]
                self.assertEqual(sorted(pieces), sorted(joined))
            self.assertEqual(manifest['frames'], self.manifest(merged)['frames'])
        return split

    def test_every_format_pair_matches_one_file(self):
        """三份文件（前两份逐帧交错、第三份接在后面），ASC、BLF与混合来源，写ASC、BLF与CSV，整会话与落在交错区里的窗口。
        参数: 无。返回: None。异常: 断言失败。

        各种组合下分开写出的各文件与合成一个文件的导出逐帧对应（见compare_with_one_file）；块大小取小值与默认值都对应。
        CSV只表示经典数据帧与远程帧，那一组用不含错误帧与CAN FD帧的输入。
        """
        start = 1700000100.0
        window = Interval(int(start) * 10**9 + 150 * 10**6, int(start) * 10**9 + 250 * 10**6)
        for special in (True, False):
            blf_files = (self.blf(f'm1{special}.blf', start, 300, tag=1, special=special),
                         self.blf(f'm2{special}.blf', start + 0.1005, 300, tag=2, special=special),
                         self.blf(f'm3{special}.blf', start + 0.6, 100, tag=3, special=special))
            asc_files = []
            for spec in blf_files:
                place = self.place()
                self.run_direct((spec,), 'concatenate', FrameExportSpec('asc', split=False, name='frames'),
                                [DirectRange.whole_session(Interval(0, 2**62), False, place)])
                copy = self.root / (spec.path.stem + 'a.asc')
                copy.write_bytes((place / 'frames.asc').read_bytes())
                asc_files.append(ASCSpec(copy, time_reference='epoch', timezone_offset_minutes=0))
            targets = ('asc', 'blf') if special else ('csv',)
            for files in (blf_files, tuple(asc_files), (blf_files[0], asc_files[1], blf_files[2])):
                for target in targets:
                    for tuning in (dict(asc_block_bytes=2048, blf_chunk_bytes=4096, workers=1), dict()):
                        with self.subTest(special=special, files=[spec.path.name for spec in files], target=target, tuning=tuning):
                            places = self.compare_with_one_file(files, 'time_order', target, 2, lambda places: [
                                DirectRange.whole_session(Interval(0, 2**62), False, places[0]),
                                DirectRange.window(window, places[-1])], **tuning)
                            self.assertEqual(len(self.data_names(places[0])), 3)
                            # 窗口落在前两份文件的交错区里：只有这两份文件有帧。
                            self.assertEqual(len(self.data_names(places[1])), 2)

    def test_ranges_and_empty_exports(self):
        """按窗口与显式分析范围导出：只有部分源文件有帧时只写这几个文件；一帧都没有时目录里只有清单。参数: 无。返回: None。异常: 断言失败。

        三份首尾相接的BLF（每份0.4秒），窗口分别只覆盖第一份、跨第一与第二份、落在第二与第三份之间的空隙里；
        整会话的显式分析范围只覆盖第三份——这时写出依据取第三份里的第一帧，与合成一个文件时相同。
        """
        start, origin = 1700000100.0, 1700000100 * 10**9
        files = tuple(self.blf(f'r{number}.blf', start + number, 400, special=False, tag=number) for number in range(3))
        spans = [(100, 300), (300, 1200), (1500, 1800)]
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                places = self.compare_with_one_file(files, 'concatenate', target, 4, lambda places: [
                    DirectRange.window(Interval(origin + low * 10**6, origin + high * 10**6), place)
                    for (low, high), place in zip(spans, places[:3])] + [
                    DirectRange.whole_session(Interval(origin + 2 * 10**9, origin + 3 * 10**9), True, places[-1])])
                self.assertEqual([self.data_names(place) for place in places],
                                 [['r0.' + target], ['r0.' + target, 'r1.' + target], [], ['r2.' + target]])
                empty = self.manifest(places[2])
                self.assertEqual((empty['frames'], empty['source_files'], empty['files']), (0, [], []))
        # 来源一帧都没有。
        hollow = self.root / 'hollow.blf'
        with self.can.BLFWriter(str(hollow)):
            pass
        place = self.place()
        results, observed = self.run_direct((BLFSpec(hollow),), 'time_order', FrameExportSpec('asc', split=True, name='{source}'),
                                            [DirectRange.whole_session(Interval(0, 10**9), False, place)])
        self.assertEqual((results[0].frames, observed, self.data_names(place)), (0, (None, None), []))
        self.assertEqual([item['name'] for item in results[0].files], ['manifest.json'])

    def test_failure_leaves_nothing_behind(self):
        """取消、内容不在范围内、磁盘配额不够时，已经写出的各文件与目录全部删除。参数: 无。返回: None。异常: 断言失败。

        取消发生在第一份文件的输出已经收尾、第二份正在写的时候（每读一块调用一次回调，第二次看到暂存目录里有文件时取消）。
        """
        start = 1700000100.0
        files = [self.blf(f'f{number}.blf', start + number, 400, special=False) for number in range(3)]
        seen = []

        def cancel():
            """暂存目录里出现输出文件后再读两块就取消。参数: 无。返回: None。异常: base.Cancelled。"""
            out = self.root / 'out'
            written = [item for item in out.rglob('*') if item.is_file()] if out.exists() else []
            seen.append(len(written))
            if len([value for value in seen if value]) >= 3:
                raise base.Cancelled()

        with self.assertRaises(base.Cancelled):
            self.run_direct(files, 'concatenate', FrameExportSpec('blf', split=True, name='{source}'),
                            [DirectRange.whole_session(Interval(0, 2**62), False, self.place())], blf_chunk_bytes=4096,
                            check_cancel=cancel)
        self.assertGreater(max(seen), 0)
        self.assert_leftovers_removed()
        data = bytearray(files[2].path.read_bytes())
        data[len(data) // 2:len(data) // 2 + 64] = bytes(64)
        files[2].path.write_bytes(bytes(data))
        with self.assertRaises(DirectExportUnsupported):
            self.run_direct(files, 'time_order', FrameExportSpec('blf', split=True, name='{source}'),
                            [DirectRange.whole_session(Interval(0, 2**62), False, self.place())], blf_chunk_bytes=4096)
        self.assert_leftovers_removed()
        self.budget = ResourceBudget(spool_quota_bytes=2000)
        with self.assertRaises(BudgetExceededError):
            self.run_direct(files[:2], 'time_order', FrameExportSpec('asc', split=True, name='{source}'),
                            [DirectRange.whole_session(Interval(0, 2**62), False, self.place())])
        self.assert_leftovers_removed()

    def test_many_sources_with_chinese_names_and_digests(self):
        """20个源文件（超过默认每个导出目录16个文件的上限），文件名带中文；开着完整性核对时每个文件各有摘要。
        参数: 无。返回: None。异常: 断言失败。"""
        from hashlib import sha256
        start = 1700000100.0
        files = tuple(self.blf(f'分卷{number:02d}.blf', start + number * 0.05, 20, special=False, tag=number) for number in range(20))
        place = self.place()
        results, _ = self.run_direct(files, 'concatenate', FrameExportSpec('asc', split=True, name='{source}'),
                                     [DirectRange.whole_session(Interval(0, 2**62), False, place)], integrity=True)
        names = [f'分卷{number:02d}.asc' for number in range(20)]
        self.assertEqual(self.data_names(place), names)
        facts = {item['name']: item for item in results[0].files}
        self.assertEqual(sorted(facts), sorted(names + ['manifest.json']))
        for name in names:
            self.assertEqual(facts[name]['sha256'], sha256((place / name).read_bytes()).hexdigest())
            self.assertEqual(len(self.frame_lines(place / name)[1]), 20)

    def test_output_names(self):
        """输出文件名把name里的{source}换成源文件名（不含扩展名）再加导出格式的扩展名；重名（含只差大小写、不同目录下同名、
        ASC与BLF同名）、过长与带冒号时报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(split_output_names(['d/a.asc', 'd/b.blf', 'e/数据.part.blf'], 'blf', '{source}'), ('a.blf', 'b.blf', '数据.part.blf'))
        self.assertEqual(split_output_names(['d/a.asc', 'd/b.blf'], 'asc', '{source}_接续'), ('a_接续.asc', 'b_接续.asc'))
        for paths in (['d/x.asc', 'e/x.asc'], ['d/x.asc', 'd/x.blf'], ['d/Run.asc', 'd/run.asc']):
            with self.assertRaises(ValueError) as caught:
                split_output_names(paths, 'asc', '{source}')
            self.assertIn('get the same output file name', str(caught.exception))
            self.assertIn('{source}', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            split_output_names(['d/' + 'x' * 125 + '.asc'], 'asc', '{source}')
        self.assertIn('is longer than 128 characters', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            split_output_names(['d/a:b.asc'], 'asc', '{source}')
        self.assertIn('characters not allowed in file names', str(caught.exception))
        self.assertEqual(split_output_names(['d/' + 'x' * 124 + '.asc'], 'asc', '{source}'), ('x' * 124 + '.asc',))

    def test_existing_frame_by_frame_export_rejects_split(self):
        """逐帧导出不能分开写出：split为True时在读任何帧之前报错，提示删去split或写false。参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaises(ValueError) as caught:
            export_can_frames(iter(()), FrameExportSpec('asc', split=True, name='{source}'), Interval(0, 1), self.place(), self.budget,
                              source='can', device_label='school')
        self.assertIn('remove split or set it to false', str(caught.exception))
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_spec_checks_split_type(self):
        """FrameExportSpec的split只接受bool，默认False（FRAME-CONVERT-01改回合成一个文件）。参数: 无。返回: None。异常: 断言失败。"""
        self.assertFalse(FrameExportSpec('asc', name='frames').split)
        for value in (1, 'true', None):
            with self.assertRaises(ValueError):
                FrameExportSpec('asc', split=value, name='frames')


if __name__ == '__main__':
    unittest.main()
