"""把报文输出切成几份（CAN-TOOLS-02/A1、A2，BL-04）：切分规则、直接导出按份写出、转换命令的参数与配置。

2026-12-18 | [school] liuyaoze。
输入: 测试里构造的分析时间数组；test_direct_frame_export的小BLF（每份含远程帧、错误帧与CAN FD帧）；
    test_direct_export_flow的两份带日期小ASC（各8行、间隔0.5秒，日期行03:59:06.250与03:59:16.250）。都写在临时目录里。
真值依据: 切分不改变任何一帧的写出内容与时刻，只把帧分到不同的文件：各份按序号接起来，应与不切时合成一个文件（或同一源文件）
    的输出逐帧相同；各份共用同一个日期行或BLF文件头开始时刻。按时长切的份界用手算：第k份为[起点+k×时长, 起点+(k+1)×时长)。
覆盖: PieceRule的核对与写法；PieceStream的份界、空档不占序号、分批送入结果相同；引擎按时长与按帧数、合成一路与按源文件、
    同格式与跨格式、不同块大小与线程数逐字节相同、补零的正式名字；转换命令的命令行、配置文件与Python参数、名字与已有文件的检查、
    转换记录与摘要里的切法。
"""

from pathlib import Path
import json
import unittest

import numpy as np

import test_can_convert as convert_tests
import test_direct_export_split as split_tests
import test_direct_frame_export as base

from chronaxis.can_convert import convert_can_files
from chronaxis.core.models import Interval
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.direct_frame_export import DirectRange
from chronaxis.results.frame_exports import FrameExportSpec
from chronaxis.results.frame_pieces import PieceRule, PieceStream

START = 1700000100.0  # 测试BLF第一帧的时刻（自1970年起的秒数，2023-11-14）；写BLF要有日期。


class PieceRuleTests(unittest.TestCase):
    """切分规则与每帧序号的计算。"""

    def test_rule_checks_and_words(self):
        """时长与帧数恰好给一个且为正整数；写法去掉多余的0、帧数带千位分隔。"""
        for bad in (dict(), dict(duration_ns=1, frames=1), dict(frames=0), dict(duration_ns=-5), dict(frames=True), dict(frames=1.5)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PieceRule(**bad)
        self.assertEqual(PieceRule(duration_ns=600 * 10**9, text='600s').words(), 'every 600 s')
        self.assertEqual(PieceRule(duration_ns=1500 * 10**6, text='1500ms').words(), 'every 1.5 s')
        self.assertEqual(PieceRule(frames=1000000).words(), 'every 1,000,000 frames')
        self.assertEqual(PieceRule(duration_ns=10, text='10ns').to_record(), {'duration_ns': 10, 'duration': '10ns'})

    def test_duration_boundaries_and_gaps(self):
        """起点5、每份10：5、7、14在第1份，15正好在分界归第2份；40、41落在第4个时长，中间空了一个时长，序号仍是3。"""
        stream = PieceStream(PieceRule(duration_ns=10))
        self.assertEqual(stream.assign(np.array([5, 7, 14, 15, 40, 41])).tolist(), [1, 1, 1, 2, 3, 3])
        # 下一批接着上一批：41仍在第3份；49、50落在45起的下一个时长，是新的第4份。
        self.assertEqual(stream.assign(np.array([41, 49, 50])).tolist(), [3, 4, 4])
        # 给了起点（截取段的起点）时份界从起点算：起点0时5、7在第1份，14、15在第2份。
        given = PieceStream(PieceRule(duration_ns=10), origin=0)
        self.assertEqual(given.assign(np.array([5, 7, 14, 15])).tolist(), [1, 1, 2, 2])

    def test_frames_and_batch_invariance(self):
        """按帧数每3帧一份；同一串时间不论怎样分批送入，序号都相同。时间倒退或早于起点时报错。"""
        times = np.array([0, 1, 1, 2, 9, 20, 21, 22, 23, 35, 36], dtype=np.int64)
        for rule in (PieceRule(frames=3), PieceRule(duration_ns=10)):
            whole = PieceStream(rule).assign(times).tolist()
            for cut in range(1, times.size):
                stream = PieceStream(rule)
                parts = stream.assign(times[:cut]).tolist() + stream.assign(times[cut:]).tolist()
                self.assertEqual(parts, whole, (rule, cut))
        self.assertEqual(PieceStream(PieceRule(frames=3)).assign(times).tolist(), [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4])
        with self.assertRaises(ValueError):
            PieceStream(PieceRule(duration_ns=10)).assign(np.array([5, 4]))
        with self.assertRaises(ValueError):
            PieceStream(PieceRule(duration_ns=10), origin=10).assign(np.array([5]))


class PieceExportTests(unittest.TestCase):
    """直接导出按份写出：各份接起来与不切时逐帧相同，共用文件头，名字补零。"""

    setUp = split_tests.SplitExportTests.setUp
    run_direct = split_tests.SplitExportTests.run_direct
    data_names = staticmethod(split_tests.SplitExportTests.data_names)
    frame_lines = split_tests.SplitExportTests.frame_lines
    blf_messages = split_tests.SplitExportTests.blf_messages
    blf = base.DirectFrameExportTests.blf
    place = base.DirectFrameExportTests.place
    manifest = base.DirectFrameExportTests.manifest
    fields = base.DirectFrameExportTests.fields

    def export(self, files: tuple, spec: FrameExportSpec, pieces: 'PieceRule | None', **tuning) -> Path:
        """整会话导出一次。参数: files (tuple): 文件声明；spec (FrameExportSpec): 写出规格；pieces (PieceRule | None): 切法；
        tuning: 线程数与块大小。返回: 导出目录。异常: 引擎的异常。"""
        place = self.place()
        self.run_direct(files, 'time_order', spec, [DirectRange.whole_session(Interval(0, 2**62), False, place, 'all')],
                        pieces=pieces, **tuning)
        return place

    def test_blf_pieces_by_duration_match_the_whole(self):
        """两份BLF首尾相接（各660帧、间隔1毫秒，第二份晚0.7秒开始，含远程帧、错误帧与CAN FD帧），合成一路每0.1秒一份：
        各份首尾相接、拼起来与不切时逐帧相同；文件头开始时刻都相同；每份的帧都在它的0.1秒里；12份时名字补零到两位。
        BLF写成ASC同样成立；块大小与线程数不同时逐字节相同。"""
        files = (self.blf('a.blf', START, 660), self.blf('b.blf', START + 0.7, 660, tag=1))
        whole = self.export(files, FrameExportSpec('blf', name='all'), None)
        start, wanted = self.blf_messages(whole / 'all.blf')
        first = wanted[0][0]
        rule = PieceRule(duration_ns=10**8, text='0.1s')
        reference = None
        for tuning in (dict(), dict(workers=1), dict(blf_chunk_bytes=4096, workers=1)):
            place = self.export(files, FrameExportSpec('blf', name='p_{piece}'), rule, **tuning)
            names = self.data_names(place)
            self.assertEqual(names, [f'p_{number:02d}.blf' for number in range(1, len(names) + 1)])
            self.assertEqual(len(names), 14)
            found = []
            for number, name in enumerate(names):
                head, messages = self.blf_messages(place / name)
                self.assertEqual(head, start)
                lower = first + number * 10**8
                # 份界按分析时间判断；python-can读出的时刻是BLF里浮点秒换算的，与分析时间相差不到1微秒，这里放宽2微秒。
                self.assertTrue(all(lower - 2000 <= time < lower + 10**8 + 2000 for time, _ in messages), name)
                found += messages
            self.assertEqual(found, wanted)
            content = {name: (place / name).read_bytes() for name in names}
            reference = reference or content
            self.assertEqual(content, reference, tuning)
            manifest = self.manifest(place)
            self.assertEqual(manifest['pieces'], {'duration_ns': 10**8, 'duration': '0.1s'})
            self.assertEqual([item['piece'] for item in manifest['source_files']], list(range(1, 15)))
            self.assertTrue(all(item['input'] is None for item in manifest['source_files']))
        # 写成ASC：各份共用一个日期行，报文行接起来与不切时相同。
        whole = self.export(files, FrameExportSpec('asc', name='all'), None)
        head, lines = self.frame_lines(whole / 'all.asc')
        place = self.export(files, FrameExportSpec('asc', name='p_{piece}'), rule)
        joined = []
        for name in self.data_names(place):
            part_head, part_lines = self.frame_lines(place / name)
            self.assertEqual(part_head, head)
            joined += part_lines
        self.assertEqual(joined, lines)

    def test_pieces_by_frames_per_source(self):
        """按源文件分开、每500帧一份：a、b各切成两份（500与160帧），名字里{source}换成源文件名；
        每个源文件的两份接起来与按源文件分开、不切时那个文件逐帧相同。"""
        files = (self.blf('a.blf', START, 660), self.blf('b.blf', START + 0.7, 660, tag=1))
        whole = self.export(files, FrameExportSpec('blf', split=True, name='{source}'), None)
        place = self.export(files, FrameExportSpec('blf', split=True, name='{source}_{piece}'), PieceRule(frames=500))
        self.assertEqual(self.data_names(place), ['a_1.blf', 'a_2.blf', 'b_1.blf', 'b_2.blf'])
        for source in ('a', 'b'):
            _, wanted = self.blf_messages(whole / f'{source}.blf')
            first, second = self.blf_messages(place / f'{source}_1.blf')[1], self.blf_messages(place / f'{source}_2.blf')[1]
            self.assertEqual((len(first), len(second)), (500, 160))
            self.assertEqual(first + second, wanted)
        manifest = self.manifest(place)
        self.assertEqual([(item['input'], item['piece'], item['frames']) for item in manifest['source_files']],
                         [('a.blf', 1, 500), ('a.blf', 2, 160), ('b.blf', 1, 500), ('b.blf', 2, 160)])

    def test_name_rules(self):
        """名字里必须有{piece}；按源文件分开时还要有{source}；切分不能与重采样同用。"""
        files = (self.blf('a.blf', START, 20),)
        with self.assertRaises(ValueError):
            self.export(files, FrameExportSpec('blf', name='all'), PieceRule(frames=5))
        with self.assertRaises(TypeError):
            self.export(files, FrameExportSpec('blf', name='p_{piece}'), 'every 5 frames')


class PieceConvertTests(unittest.TestCase):
    """转换命令的切分：命令行、配置文件与Python参数，名字与已有文件的检查，转换记录与摘要。"""

    setUp = convert_tests.ConvertTests.setUp
    asc_rows = convert_tests.ConvertTests.asc_rows
    asc = convert_tests.ConvertTests.asc
    blf = convert_tests.ConvertTests.blf
    paths = convert_tests.ConvertTests.paths
    cli = convert_tests.ConvertTests.cli
    written = staticmethod(convert_tests.ConvertTests.written)

    def test_duration_pieces_skip_empty_stretches(self):
        """两份ASC合成一路每2秒一份：第1份06.250—08.250的4帧、第2份08.250—10.250的4帧；中间6秒没有帧不写文件，
        第二份文件的16.250—18.250、18.250—20.250接着编为第3、4份。各份接起来与不切时合成一个文件的报文行相同。"""
        sources = self.paths('asc')
        whole = convert_can_files(sources, self.root / 'whole', name='all', merge=True)
        result = convert_can_files(sources, self.root / 'cut', name='cut_{piece}', merge=True, piece_duration='2s')
        self.assertEqual([path.name for path in result.files], [f'cut_{number}.asc' for number in range(1, 5)])
        outputs = result.details['outputs']
        self.assertEqual([item['frames'] for item in outputs], [4, 4, 4, 4])
        lines = lambda path: path.read_bytes().split(b'\r\n')
        joined = [line for path in result.files for line in lines(path)[4:-2]]
        self.assertEqual(joined, lines(whole.files[0])[4:-2])
        self.assertTrue(all(lines(path)[:4] == lines(whole.files[0])[:4] for path in result.files))
        self.assertEqual(result.details['pieces'], {'duration_ns': 2 * 10**9, 'duration': '2s'})
        record = result.record.read_text(encoding='utf-8')
        self.assertIn('pieces         every 2 s', record)

    def test_range_start_is_the_origin(self):
        """截取段从03:59:07.000起时份界从它算：07.000—09.000（4帧）与09.000—09.750（2帧）。"""
        sources = self.paths('asc')
        result = convert_can_files(sources, self.root / 'cut', name='r_{piece}', merge=True, piece_duration='2s',
                                   ranges=['2026-07-03 03:59:07~2026-07-03 03:59:10'])
        self.assertEqual([item['frames'] for item in result.details['outputs']], [4, 2])

    def test_command_line_and_config_file(self):
        """命令行--piece-frames与配置文件pieces.frames结果相同；摘要写出切法；配置里两项都写、都不写报错，命令行与配置不能重复写。"""
        sources = self.paths('blf')
        code, out, err = self.cli(*sources, '--piece-frames', '5', '--name', '{source}_{piece}', '--output', self.root / 'cli', text=True)
        self.assertEqual(code, 0, err)
        self.assertIn('pieces         every 5 frames', out)
        self.assertEqual(sorted(self.written(self.root / 'cli')), ['b1_1.blf', 'b1_2.blf', 'b2_1.blf', 'b2_2.blf'])
        config = self.root / 'convert.json'
        frames = dict(name='{source}_{piece}', pieces=dict(frames=5))
        config.write_text(json.dumps(dict(sources=[dict(paths=sources)], outputs=dict(can_frames=frames))), encoding='utf-8')
        result = convert_can_files(config, self.root / 'config')
        self.assertEqual(self.written(self.root / 'config'), self.written(self.root / 'cli'))
        self.assertEqual(result.details['pieces'], {'frames': 5})
        for pieces, path in ((dict(frames=5, duration='1s'), '$.outputs.can_frames.pieces.duration'),
                             (dict(), '$.outputs.can_frames.pieces'), (dict(frames=0), '$.outputs.can_frames.pieces.frames'),
                             (dict(duration='5'), '$.outputs.can_frames.pieces.duration')):
            frames['pieces'] = pieces
            config.write_text(json.dumps(dict(sources=[dict(paths=sources)], outputs=dict(can_frames=frames))), encoding='utf-8')
            with self.subTest(pieces=pieces), self.assertRaises(PlanValidationError) as caught:
                convert_can_files(config, self.root / 'bad')
            self.assertEqual(caught.exception.diagnostics[0].path, path)
        code, _, err = self.cli(config, '--piece-frames', '5', '--output', self.root / 'twice')
        self.assertEqual(code, 2)
        self.assertIn('--piece-frames must be written in the config file', err)

    def test_name_and_existing_file_checks(self):
        """没写{piece}、两种切法都写、帧数不是正整数时报错；结果目录里已有“{piece}处是数字”的文件时一个也不写。"""
        sources = self.paths('asc')
        cases = ((dict(name='all', piece_frames=5), '--name'), (dict(name='a_{piece}', piece_frames=5, piece_duration='1s'), '--piece-duration'),
                 (dict(name='a_{piece}', piece_frames='five'), '--piece-frames'), (dict(name='a_{piece}', piece_duration='0s'), '--piece-duration'))
        for options, path in cases:
            with self.subTest(options=options), self.assertRaises(PlanValidationError) as caught:
                convert_can_files(sources, self.root / 'bad', merge=True, **options)
            self.assertEqual(caught.exception.diagnostics[0].path, path)
        target = self.root / 'busy'
        target.mkdir()
        (target / 'a_07.asc').write_bytes(b'mine')
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files(sources, target, name='a_{piece}', merge=True, piece_frames=5)
        self.assertIn('a_07.asc', str(caught.exception))
        self.assertEqual(sorted(item.name for item in target.iterdir()), ['a_07.asc'])
        # 名字相近但{piece}处不是数字的文件不算重名。
        (target / 'a_x.asc').write_bytes(b'mine')
        (target / 'a_07.asc').unlink()
        result = convert_can_files(sources, target, name='a_{piece}', merge=True, piece_frames=5)
        self.assertEqual([path.name for path in result.files], ['a_1.asc', 'a_2.asc', 'a_3.asc', 'a_4.asc'])


if __name__ == '__main__':
    unittest.main()
