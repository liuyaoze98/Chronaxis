"""直接导出流程的单元测试：多文件按时间归并、分块、一趟写出多个范围、清单与失败清理（FIX-EXPORT-01/D2）。

输入: 测试内构造的小ASC（手写行）与小BLF（python-can写出）。输出: 临时目录里的导出目录。
真值依据: 归并次序与写出时间由手算给出；跨格式与多范围的内容以原读取器逐帧读出的结果为准（同一批输入、同样的范围）。
同格式导出核对“只改时间、其余字节原样”；块大小与线程数不同时核对输出逐字节相同。
写出时间规则（capture_date、时区、逐文件偏移等）与原有导出的逐项对照在test_direct_export_rules。
"""

from operator import itemgetter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock
import json
import unittest

import numpy as np

from chronaxis.core.models import Interval
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_frame_export import DirectRange, export_frames_directly
from chronaxis.results.direct_frames import DirectExportUnsupported
from chronaxis.results.frame_exports import FrameExportSpec, _asc_head, _asc_line
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.raw_can import CANTextError

# 2026-07-03 03:59:06（ASC日期行按不带时区的当地时间解释）距1970年的秒数。
DAY_SECOND = 1783051146
A_LINES = ['   0.001000 1  A1              Rx   d 2 01 02  Length = 100 BitCount = 50 ID = 161',
           '   0.002000 2  18FF00A2x       Tx   d 1 A2',
           '   0.500000 1  A3              Rx   d 0',
           '   1.000000 1  A4              Rx   r',
           '   1.750000 1  A5              Rx   d 3 05 05 05']
B_LINES = ['   0.000000 1  B1              Rx   d 1 B1',
           '\t0.250000 1  B2              Rx   d 1 b2',
           '   0.500000 3  B3              Tx   d 8 00 01 02 03 04 05 06 07',
           '   2.000000 1  B4              Rx   d 1 B4']


class Cancelled(Exception):
    """测试用的取消异常。"""


class DirectFrameExportTests(unittest.TestCase):
    """归并次序、范围、输出字节与清单符合约定；失败不留半成品。"""

    def setUp(self):
        """建立临时目录与资源账本。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='direct-export-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()
        self.serial = 0

    def asc(self, name, clock, lines, **options):
        """写一份带日期的ASC。参数: name为文件名；clock为日期行里的时刻文字（如'03:59:06.250'）；lines为各数据行；
        options传给ASCSpec。返回: ASCSpec。异常: I/O错误。"""
        head = [f'date Fri Jul 3 {clock} am 2026', 'base hex  timestamps absolute', 'internal events logged',
                f'Begin Triggerblock Fri Jul 3 {clock} am 2026', '   0.000000 Start of measurement']
        path = self.root / name
        path.write_bytes('\r\n'.join(head + lines + ['End TriggerBlock']).encode('ascii') + b'\r\n')
        return ASCSpec(path, **options)

    def blf(self, name, start, count, *, step=0.001, special=True, tag=0):
        """用python-can写一个BLF。参数: name为文件名；start为第一帧的时刻（秒）；count为帧数；step为帧间隔（秒）；
        special为True时夹入远程帧、错误帧与CAN FD帧；tag写进ID，区分不同文件的帧。返回: BLFSpec。异常: 写文件错误。"""
        can, path = self.can, self.root / name
        with can.BLFWriter(str(path)) as writer:
            for index in range(count):
                time, kind = start + index * step, index % 11
                if special and kind == 4:
                    message = can.Message(timestamp=time, arbitration_id=0x100 + tag, is_extended_id=False, is_remote_frame=True,
                                          dlc=index % 9, channel=0)
                elif special and kind == 5:
                    message = can.Message(timestamp=time, is_error_frame=True, channel=1, is_extended_id=False)
                elif special and kind == 6:
                    message = can.Message(timestamp=time, arbitration_id=0x200 + tag, is_extended_id=False, is_fd=True, dlc=12,
                                          data=bytes(range(12)), channel=2, bitrate_switch=True)
                elif kind == 7:
                    message = can.Message(timestamp=time, arbitration_id=0x18FF0000 + tag, is_extended_id=True, dlc=8,
                                          data=bytes(range(8)), channel=1, is_rx=False)
                else:
                    size = index % 9
                    message = can.Message(timestamp=time, arbitration_id=0x300 + tag, is_extended_id=False, dlc=size,
                                          data=bytes((index + offset) % 256 for offset in range(size)), channel=index % 4)
                writer.on_message_received(message)
        return BLFSpec(path)

    def place(self):
        """给出一个尚不存在的导出目录。参数: 无。返回: Path。异常: 无。"""
        self.serial += 1
        return self.root / 'out' / f'export-{self.serial:04d}'

    def run_direct(self, files, merge, spec, ranges, **tuning):
        """跑一次直接导出。参数: files文件声明；merge文件合并方式；spec写出规格；ranges范围列表；tuning为线程数与块大小。
        返回: (结果列表, 观测首末时间)。异常: 引擎的异常。结束后账本上不应留有内存预约。"""
        try:
            return export_frames_directly(files, merge, spec, ranges, self.budget, source='can', device_label='school', **tuning)
        finally:
            self.assertEqual(self.budget.ram_bytes, 0)

    def manifest(self, directory):
        """读一份导出的完成清单。参数: directory为导出目录。返回: dict。异常: 清单缺失或不是JSON。"""
        return json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))

    def records(self, files):
        """用原读取器逐帧读出各文件，按（分析时间、文件先后、文件内先后）排好。

        参数: files为文件声明序列。返回: 记录列表（原读取器的记录，带分析时间time_ns与导出时钟source_time_ns）。异常: 读取器的异常。
        测试里各帧的时间相隔远大于BLF读取库的浮点尾数（不到1微秒），这个次序与直接导出的归并次序相同。
        """
        found = []
        for number, spec in enumerate(files):
            reader = (ASCRead(spec, self.budget, retain_original=False, retain_source_time=True) if type(spec) is ASCSpec
                      else BLFRead(spec, self.budget, retain_original=True, retain_source_time=True))
            found += [(record.time_ns, number, position, record) for position, record in enumerate(reader)]
        return [item[3] for item in sorted(found, key=itemgetter(0, 1, 2))]

    def assert_leftovers_removed(self):
        """核对失败后没有留下导出目录或暂存目录。参数: 无。返回: None。异常: 断言失败。"""
        out = self.root / 'out'
        self.assertEqual([item.name for item in out.iterdir()] if out.exists() else [], [])
        self.assertEqual(self.budget.ram_bytes, 0)

    def interleaved(self, **options):
        """两份时间交错的ASC：b的日期比a晚0.75秒。参数: options传给两个ASCSpec。返回: (a的声明, b的声明)。异常: I/O错误。"""
        options = dict(dict(time_reference='epoch', timezone_offset_minutes=0), **options)
        return self.asc('a.asc', '03:59:06.250', A_LINES, **options), self.asc('b.asc', '03:59:07.000', B_LINES, **options)

    def test_time_order_interleaves_files_and_ties_follow_file_order(self):
        """两份ASC时间交错时按时间归并，同一时刻的帧按文件先后；原行除时间外逐字节保留。参数: 无。返回: None。异常: 断言失败。

        手算: a的日期03:59:06.250，各帧在其后0.001、0.002、0.5、1.0、1.75秒；b的日期03:59:07.000（晚0.75秒），各帧在其后0、0.25、0.5、2.0秒，
        即a的零点之后0.75、1.0、1.25、2.75秒。归并后为A1 A2 A3 B1 A4 B2 B3 A5 B4，其中A4与B2同为1.0秒，a在前。
        输出的日期行取第一帧所在文件a的日期，b的各行时间加0.75秒；时间文字右对齐写在原来的位置，制表符开头的行也一样。
        """
        files = self.interleaved()
        origin = (DAY_SECOND * 1000 + 250) * 10**6
        wanted = (_asc_head(origin) + b'\r\n'.join(line.encode('ascii') for line in [
            A_LINES[0], A_LINES[1], A_LINES[2], '   0.750000 1  B1              Rx   d 1 B1', A_LINES[3],
            ' 1.000000 1  B2              Rx   d 1 b2', '   1.250000 3  B3              Tx   d 8 00 01 02 03 04 05 06 07',
            A_LINES[4], '   2.750000 1  B4              Rx   d 1 B4']) + b'\r\nEnd TriggerBlock\r\n')
        first, last = origin + 1000000, origin + 2750000000
        for tuning in (dict(), dict(workers=1), dict(asc_block_bytes=64), dict(asc_block_bytes=150, workers=1)):
            place = self.place()
            results, observed = self.run_direct(files, 'time_order', FrameExportSpec('asc', split=False, name='frames'),
                                                [DirectRange.whole_session(Interval(0, 2**62), False, place, 'all')], **tuning)
            self.assertEqual((place / 'frames.asc').read_bytes(), wanted, str(tuning))
            self.assertEqual(observed, (first, last))
            result = results[0]
            self.assertEqual((result.label, result.frames, result.actual), ('all', 9, Interval(first, last)))
            self.assertEqual(result.files[0], {'name': 'frames.asc', 'bytes': len(wanted)})
            self.assertEqual(result.files[1]['name'], 'manifest.json')
            manifest = self.manifest(place)
            self.assertEqual(manifest['files'], [dict(item) for item in result.files[:1]])
            expected = {'frame_origin': 'can_frames', 'device_label': 'school', 'source': 'can', 'format': 'asc',
                        'range_ns': [first, last], 'end_inclusive': True, 'frames': 9, 'generated': 0, 'passthrough': 9,
                        'format_limited_frames': 0, 'skipped_grid_points': 0, 'reconstruction': None, 'time_basis': 'recorded',
                        'date_line_ns': origin, 'output_offset_ns': 0, 'source_time_reference': 'auto', 'capture_date': None,
                        'time_precision': 'integer_ns_text', 'row_format': 'compact-v2', 'status': 'completed', 'export_version': 1}
            self.assertEqual({key: manifest[key] for key in expected}, expected)

    def test_concatenate_checks_only_the_boundary(self):
        """concatenate按文件先后写出；后一个文件开头早于前一个文件结尾时报与逐帧读取相同的说明，不留输出。
        参数: 无。返回: None。异常: 断言失败。

        交错的两份文件：b开头在a零点后0.75秒，早于a结尾的1.75秒，回退1秒。把b的日期改晚到03:59:09后两份首尾相接，输出为a的全部行接b的全部行。
        """
        files = self.interleaved()
        with self.assertRaises(CANTextError) as caught:
            self.run_direct(files, 'concatenate', FrameExportSpec('asc', split=False, name='frames'),
                            [DirectRange.whole_session(Interval(0, 2**62), False, self.place())])
        self.assertIn('Time goes backwards by 1 s between files: this file starts before the previous file ends', str(caught.exception))
        self.assert_leftovers_removed()
        later = self.asc('c.asc', '03:59:09.000', B_LINES, time_reference='epoch', timezone_offset_minutes=0)
        place = self.place()
        results, _ = self.run_direct((files[0], later), 'concatenate', FrameExportSpec('asc', split=False, name='frames'),
                                     [DirectRange.whole_session(Interval(0, 2**62), False, place)], asc_block_bytes=64)
        text = (place / 'frames.asc').read_bytes().split(b'\r\n')
        self.assertEqual(text[4:9], [line.encode('ascii') for line in A_LINES])
        # c的日期比a晚2.75秒，各行时间加2.75秒。
        self.assertEqual([line.split()[0] for line in text[9:13]], [b'2.750000', b'3.000000', b'3.250000', b'4.750000'])
        self.assertEqual(results[0].frames, 9)

    def read_back(self, directory, origin_ns=None):
        """读回一份导出，得到各帧的（写出时刻纳秒, 帧字段）。

        参数: directory为导出目录；origin_ns为ASC导出的日期行时刻（BLF不用）。返回: 列表，每项为(纳秒, 可比较的字段元组)。
        异常: 读取器的异常。ASC由原读取器读（行时间加日期行时刻）；BLF由python-can读（秒换成纳秒，四舍五入）。
        """
        from chronaxis.legacy.worker import _frame
        found = []
        if (directory / 'frames.asc').exists():
            spec = ASCSpec(directory / 'frames.asc', time_reference='epoch', timezone_offset_minutes=0)
            for record in ASCRead(spec, self.budget, retain_original=False, retain_source_time=True):
                found.append((record.time_ns, self.fields(record.frame)))
            return found
        with self.can.BLFReader(str(directory / 'frames.blf')) as reader:
            for message in reader:
                found.append((round(message.timestamp * 10**9), self.fields(_frame(message))))
        return found

    def fields(self, frame):
        """取一帧可以跨格式比较的字段。参数: frame为LegacyRawFrame。返回: 元组。异常: 无。
        错误帧只比较类型与通道（两种格式都不保留它的其余内容）。"""
        if frame.is_error_frame:
            return ('error', frame.channel)
        return (frame.arbitration_id, frame.is_extended_id, frame.is_remote_frame, frame.is_fd, frame.channel, frame.dlc,
                bytes(frame.data), frame.is_rx)

    def test_one_pass_serves_every_range_in_every_format_pair(self):
        """一趟读取同时写出整会话与多个窗口；四种格式组合下各范围的帧与原读取器按同样范围筛出的相同。
        参数: 无。返回: None。异常: 断言失败。

        来源两份文件首尾相接（每份660帧、间隔1毫秒，第二份从0.7秒开始），含远程帧、错误帧与CAN FD帧。
        范围: 整会话（显式分析范围0.1至0.9秒）、跨两份文件的窗口、两个互相重叠的窗口、落在两份文件之间空隙里的窗口、
        所有帧之后的窗口。块取很小的值使每个范围都跨多块；默认块大小与多线程下输出逐字节相同。
        """
        start = 1700000100.0
        base = int(start) * 10**9
        blf_files = (self.blf('p1.blf', start, 660, tag=1), self.blf('p2.blf', start + 0.7, 660, tag=2))
        # 把同样的帧转成ASC作ASC来源：用直接导出先做一份BLF到ASC（整会话、未限定范围），再按文件拆开重写太绕，直接逐文件导出。
        asc_files = []
        for number, spec in enumerate(blf_files):
            place = self.place()
            self.run_direct((spec,), 'concatenate', FrameExportSpec('asc', split=False, name='frames'), [DirectRange.whole_session(Interval(0, 2**62), False, place)])
            asc_files.append(ASCSpec(place / 'frames.asc', time_reference='epoch', timezone_offset_minutes=0))
        spans = [(100, 900), (600, 760), (200, 300), (250, 420), (670, 695), (5000, 6000)]
        for files, source_format in ((blf_files, 'blf'), (tuple(asc_files), 'asc')):
            expected = self.records(files)
            for target_format in ('asc', 'blf'):
                outputs = []
                for tuning in (dict(asc_block_bytes=2048, blf_chunk_bytes=4096, workers=1), dict()):
                    places = [self.place() for _ in spans]
                    ranges = [DirectRange.whole_session(Interval(base + spans[0][0] * 10**6, base + spans[0][1] * 10**6), True, places[0], 0)]
                    ranges += [DirectRange.window(Interval(base + low * 10**6, base + high * 10**6), place, label)
                               for label, ((low, high), place) in enumerate(zip(spans[1:], places[1:]), 1)]
                    # 范围故意不按时间先后给出，结果仍与给出的次序对应。
                    shuffled = [ranges[index] for index in (3, 0, 5, 1, 4, 2)]
                    results, observed = self.run_direct(files, 'concatenate', FrameExportSpec(target_format, split=False, name='frames'), shuffled, **tuning)
                    self.assertEqual([result.label for result in results], [3, 0, 5, 1, 4, 2])
                    self.assertLessEqual(abs(observed[0] - expected[0].time_ns) + abs(observed[1] - expected[-1].time_ns), 2000)
                    outputs.append([(place / ('frames.' + target_format)).read_bytes() for place in places])
                    by_label = {result.label: result for result in results}
                    for label, ((low, high), place) in enumerate(zip(spans, places)):
                        chosen = [record for record in expected if base + low * 10**6 <= record.time_ns < base + high * 10**6]
                        manifest = self.manifest(place)
                        self.assertEqual(by_label[label].frames, len(chosen), (source_format, target_format, label))
                        self.assertEqual((manifest['frames'], manifest['end_inclusive']), (len(chosen), False))
                        self.assertEqual(manifest['range_ns'], [base + low * 10**6, base + high * 10**6])
                        self.assertEqual(by_label[label].actual, Interval(base + low * 10**6, base + high * 10**6))
                        back = self.read_back(place)
                        self.assertEqual([item[1] for item in back], [self.fields(record.frame) for record in chosen])
                        for (written, _), record in zip(back, chosen):
                            self.assertLessEqual(abs(written - record.source_time_ns), 2000)
                        # 丢字段的帧数与原有导出的算法相同：写BLF时每个错误帧计一次，写ASC时按行写法给出的丢失字段计；
                        # 同格式原样保留，不计。
                        if source_format == target_format:
                            limited = 0
                        elif target_format == 'blf':
                            limited = sum(record.frame.is_error_frame for record in chosen)
                        else:
                            limited = sum(bool(_asc_line(SimpleNamespace(frame=record.frame, remote_dlc_known=True), 0)[1])
                                          for record in chosen)
                        self.assertEqual(manifest['format_limited_frames'], limited)
                        self.assertEqual(manifest['time_precision'], 'integer_ns_text' if target_format == 'asc' else 'integer_ns')
                    self.assertGreater(by_label[0].frames, 500)
                    self.assertEqual((by_label[4].frames, by_label[5].frames), (0, 0))
                self.assertEqual(outputs[0], outputs[1], (source_format, target_format))

    def test_time_order_interleaves_in_every_format_pair(self):
        """两份文件的帧一帧隔一帧交错时，四种格式组合下写出的次序与内容都与原读取器归并的结果相同。
        参数: 无。返回: None。异常: 断言失败。

        第二份文件比第一份晚100.5毫秒开始，两份都是每毫秒一帧：重叠的部分两份文件的帧交替出现，各自生成的字节要按帧重新排好。
        第三份文件与前两份不重叠，接在后面。范围取整会话和一个落在交错区里的窗口；块大小取小值与默认值，输出逐字节相同。
        默认设置那一轮把“写ASC行时一段交给一个线程的帧数”调小到50，使分段并行写行的分支也被走到。
        """
        start = 1700000100.0
        base = int(start) * 10**9
        blf_files = (self.blf('m1.blf', start, 300, tag=1), self.blf('m2.blf', start + 0.1005, 300, tag=2),
                     self.blf('m3.blf', start + 0.6, 100, tag=3))
        asc_files = []
        for spec in blf_files:
            place = self.place()
            self.run_direct((spec,), 'concatenate', FrameExportSpec('asc', split=False, name='frames'), [DirectRange.whole_session(Interval(0, 2**62), False, place)])
            asc_files.append(ASCSpec(place / 'frames.asc', time_reference='epoch', timezone_offset_minutes=0))
        window = Interval(base + 150 * 10**6, base + 250 * 10**6)
        for files in (blf_files, tuple(asc_files), (blf_files[0], asc_files[1], blf_files[2])):
            expected = self.records(files)
            # 交错确实发生：归并后的前400帧里两份文件的帧都有，且有大量相邻帧来自不同文件。
            names = [record.frame.arbitration_id & 3 for record in expected if not record.frame.is_error_frame][:400]
            self.assertGreater(sum(first != second for first, second in zip(names, names[1:])), 150)
            for target_format in ('asc', 'blf'):
                outputs = []
                for tuning in (dict(asc_block_bytes=2048, blf_chunk_bytes=4096, workers=1), dict()):
                    places = [self.place(), self.place()]
                    with mock.patch('chronaxis.results.direct_frame_export._BUILD_SLICE', 50 if not tuning else 40000):
                        results, _ = self.run_direct(files, 'time_order', FrameExportSpec(target_format, split=False, name='frames'), [
                            DirectRange.whole_session(Interval(0, 2**62), False, places[0]), DirectRange.window(window, places[1])],
                            **tuning)
                    outputs.append([(place / ('frames.' + target_format)).read_bytes() for place in places])
                    for place, chosen in ((places[0], expected),
                                          (places[1], [record for record in expected if window.start_ns <= record.time_ns < window.end_ns])):
                        back = self.read_back(place)
                        self.assertEqual([item[1] for item in back], [self.fields(record.frame) for record in chosen])
                        for (written, _), record in zip(back, chosen):
                            self.assertLessEqual(abs(written - record.source_time_ns), 2000)
                    self.assertEqual([result.frames for result in results], [700, 200])
                self.assertEqual(outputs[0], outputs[1])

    def test_same_format_keeps_original_bytes_and_cross_format_matches_existing_writer(self):
        """BLF到BLF保留原对象（含类型与内容，只改时间）；BLF到ASC的各行与原有导出的行写法逐字节相同。
        参数: 无。返回: None。异常: 断言失败。

        BLF到BLF: 输出由python-can读回，各字段与来源相同，时间相差不到2微秒；文件头的开始时刻为第一帧时刻截到毫秒。
        BLF到ASC: 每行时间之后的文字与原有导出的_asc_line写出的相同（时间另按数值比较，直接导出不带读取库的浮点尾数）。
        """
        start = 1700000100.0
        spec = self.blf('one.blf', start + 0.0504, 300)
        records = self.records((spec,))
        place = self.place()
        self.run_direct((spec,), 'concatenate', FrameExportSpec('blf', split=False, name='frames'), [DirectRange.whole_session(Interval(0, 2**62), False, place)])
        with self.can.BLFReader(str(place / 'frames.blf')) as reader:
            back = list(reader)
            self.assertEqual((reader.start_timestamp, reader.object_count), (start + 0.05, 300))
        with self.can.BLFReader(str(spec.path)) as reader:
            original = list(reader)
        for copy, source in zip(back, original):
            self.assertLess(abs(copy.timestamp - source.timestamp), 2e-6)
            self.assertTrue(copy.equals(source, timestamp_delta=None, check_channel=True, check_direction=True))
        place = self.place()
        self.run_direct((spec,), 'concatenate', FrameExportSpec('asc', split=False, name='frames'), [DirectRange.whole_session(Interval(0, 2**62), False, place)],
                        blf_chunk_bytes=4096)
        lines = (place / 'frames.asc').read_bytes().split(b'\r\n')[4:-2]
        origin = self.manifest(place)['date_line_ns']
        self.assertEqual(origin, int(start) * 10**9 + 50 * 10**6)
        self.assertEqual(len(lines), len(records))
        for line, record in zip(lines, records):
            wanted, _ = _asc_line(SimpleNamespace(frame=record.frame, remote_dlc_known=True), record.source_time_ns - origin)
            self.assertEqual(line.split(b' ', 1)[1], wanted.rstrip(b'\r\n').split(b' ', 1)[1])
            self.assertLess(abs(float(line.split(b' ', 1)[0]) * 1e9 - (record.source_time_ns - origin)), 2000)

    def test_empty_exports(self):
        """范围内没有帧、来源没有帧时仍产出完整的导出：ASC只有不带日期的文件头，BLF只有文件头。参数: 无。返回: None。异常: 断言失败。"""
        spec = self.blf('one.blf', 1700000100.0, 50, special=False)
        empty = self.root / 'empty.blf'
        with self.can.BLFWriter(str(empty)):
            pass
        base = 1700000100 * 10**9
        for target_format in ('asc', 'blf'):
            places = [self.place(), self.place(), self.place()]
            results, observed = self.run_direct((spec,), 'time_order', FrameExportSpec(target_format, split=False, name='frames'), [
                DirectRange.window(Interval(base - 5 * 10**9, base - 10**9), places[0]),
                DirectRange.whole_session(Interval(base + 10**9, base + 2 * 10**9), True, places[1])])
            self.assertEqual([(result.frames, result.actual) for result in results],
                             [(0, Interval(base - 5 * 10**9, base - 10**9)), (0, None)])
            # 整会话的分析范围整个在观测范围之后：没有可导出的范围，清单里写分析范围的起点。
            self.assertEqual((self.manifest(places[1])['range_ns'], self.manifest(places[1])['end_inclusive']), ([base + 10**9] * 2, False))
            results, observed = self.run_direct((BLFSpec(empty),), 'time_order', FrameExportSpec(target_format, split=False, name='frames'),
                                                [DirectRange.whole_session(Interval(0, 10**9), False, places[2])])
            self.assertEqual((results[0].frames, results[0].actual, observed), (0, None, (None, None)))
            for place in places:
                if target_format == 'asc':
                    self.assertEqual((place / 'frames.asc').read_bytes(), _asc_head(None))
                else:
                    with self.can.BLFReader(str(place / 'frames.blf')) as reader:
                        self.assertEqual((list(reader), reader.object_count), ([], 0))
                self.assertEqual((self.manifest(place)['frames'], self.manifest(place)['time_basis']), (0, None))

    def test_windows_finish_as_soon_as_time_passes_them(self):
        """窗口范围在时间走过它的终点后立即收尾，不等全部文件读完。参数: 无。返回: None。异常: 断言失败。

        六份首尾相接的文件（每份0.4秒），每份开头0.2秒一个窗口。每读一块调用一次取消回调，回调里记下当时已经完成的导出目录数：
        这个数随读取逐个增加，最后一份文件还没读完时六个窗口都已完成。
        """
        start, base = 1700000100.0, 1700000100 * 10**9
        files = [self.blf(f'w{number}.blf', start + number, 400, special=False, tag=number) for number in range(6)]
        places = [self.place() for _ in files]
        seen = []

        def watch():
            """记下此刻已经完成的导出目录数。参数: 无。返回: None。异常: 无。"""
            seen.append(sum(place.exists() for place in places))

        ranges = [DirectRange.window(Interval(base + number * 10**9, base + number * 10**9 + 2 * 10**8), place, number)
                  for number, place in enumerate(places)]
        results, _ = self.run_direct(files, 'time_order', FrameExportSpec('blf', split=False, name='frames'), ranges, blf_chunk_bytes=4096, check_cancel=watch)
        self.assertEqual([result.frames for result in results], [200] * 6)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(sorted(set(seen)), [0, 1, 2, 3, 4, 5, 6])

    def test_failure_leaves_nothing_behind(self):
        """取消、内存预算不够、内容不在范围内、磁盘配额不够时，本次写出的目录（含已经完成的窗口）全部删除。参数: 无。返回: None。异常: 断言失败。"""
        start, base = 1700000100.0, 1700000100 * 10**9
        files = [self.blf(f'f{number}.blf', start + number, 400, special=False) for number in range(3)]

        def ranges():
            """每份文件一个窗口，再加整会话。参数: 无。返回: DirectRange列表。异常: 无。"""
            windows = [DirectRange.window(Interval(base + number * 10**9, base + number * 10**9 + 10**8), self.place()) for number in range(3)]
            return windows + [DirectRange.whole_session(Interval(0, 2**62), False, self.place())]

        calls = []

        def cancel():
            """前两个窗口完成后取消。参数: 无。返回: None。异常: Cancelled。"""
            out = self.root / 'out'
            calls.append(len([item for item in out.iterdir() if not item.name.startswith('.')]) if out.exists() else 0)
            if calls[-1] >= 2:
                raise Cancelled()

        with self.assertRaises(Cancelled):
            self.run_direct(files, 'time_order', FrameExportSpec('blf', split=False, name='frames'), ranges(), blf_chunk_bytes=4096, check_cancel=cancel)
        self.assertEqual(calls[-1], 2)
        self.assert_leftovers_removed()
        # 内存预算不够：改走原有路径，由DirectExportUnsupported告知。
        self.budget = ResourceBudget(memory_budget_bytes=32 * 1024 * 1024)
        with self.assertRaises(DirectExportUnsupported):
            self.run_direct(files, 'time_order', FrameExportSpec('blf', split=False, name='frames'), ranges())
        self.assert_leftovers_removed()
        self.budget = ResourceBudget()
        # 第三份文件中途损坏：前两个窗口已经写完，仍全部删除。
        data = bytearray(files[2].path.read_bytes())
        data[len(data) // 2:len(data) // 2 + 64] = bytes(64)
        files[2].path.write_bytes(bytes(data))
        with self.assertRaises(DirectExportUnsupported):
            self.run_direct(files, 'time_order', FrameExportSpec('blf', split=False, name='frames'), ranges(), blf_chunk_bytes=4096)
        self.assert_leftovers_removed()
        # 标准帧ID超出11位的对象原有导出不写成ASC：直接导出不处理，交回原路径报错。
        wide = self.root / 'wide.blf'
        with self.can.BLFWriter(str(wide)) as writer:
            writer.on_message_received(self.can.Message(timestamp=start, arbitration_id=0x800, is_extended_id=False, dlc=0))
        with self.assertRaises(DirectExportUnsupported):
            self.run_direct((BLFSpec(wide),), 'time_order', FrameExportSpec('asc', split=False, name='frames'),
                            [DirectRange.whole_session(Interval(0, 2**62), False, self.place())])
        self.assert_leftovers_removed()
        # 磁盘配额不够是用户能处理的错误，照常报出。
        from chronaxis.results.errors import BudgetExceededError
        self.budget = ResourceBudget(spool_quota_bytes=2000)
        with self.assertRaises(BudgetExceededError):
            self.run_direct(files[:2], 'time_order', FrameExportSpec('blf', split=False, name='frames'), ranges()[3:])
        self.assert_leftovers_removed()

    def test_arguments_are_checked(self):
        """参数类型不对时在打开任何文件前拒绝。参数: 无。返回: None。异常: 断言失败。"""
        spec = self.blf('one.blf', 1700000100.0, 5, special=False)
        good = [DirectRange.window(Interval(0, 1), self.place())]
        for files, merge, export, ranges in (((), 'time_order', FrameExportSpec('asc', split=False, name='frames'), good),
                                             ((spec,), 'sorted', FrameExportSpec('asc', split=False, name='frames'), good),
                                             ((spec,), 'time_order', 'asc', good),
                                             ((str(spec.path),), 'time_order', FrameExportSpec('asc', split=False, name='frames'), good),
                                             ((spec,), 'time_order', FrameExportSpec('asc', split=False, name='frames'), [Interval(0, 1)])):
            with self.assertRaises(TypeError):
                self.run_direct(files, merge, export, ranges)
        with self.assertRaises(TypeError):
            DirectRange.window((0, 1), self.place())
        with self.assertRaises(TypeError):
            DirectRange.whole_session(Interval(0, 1), 1, self.place())
        self.assert_leftovers_removed()


if __name__ == '__main__':
    unittest.main()
