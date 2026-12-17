"""ASC文件按时间范围读（二分定位、跳读）与多进程切分的单元测试（FIX-EXPORT-02/D1、D2、E1）。

输入: 测试内生成的ASC（每份约两万行，行时间逐行增大，中间夹不带时间的注释行与不产生帧的计时行）；块大小与定位窗口调小，
    使这些不大的文件也要定位、跳读多次。输出: 临时目录里的导出目录。
真值依据: 从头读到尾的结果（把direct_frame_export.RANGE_SEEK_ENABLED置为False，即本任务之前的读法）。
核对: 扫描器按范围读时，范围内的帧一帧不少、先后不变，确实跳过了字节，末帧时间与从头读到的相同；
    直接导出按窗口、显式分析范围导出时，帧文件与清单同从头读逐字节相同（重采样也一样）；
    多文件交界的时间回退照常报错；范围以内的文件内时间回退照常报错且行号正确；范围以外的回退不再被发现（按范围读的已知代价）；
    起进程池切分ASC文本时，帧文件与清单同不起进程逐字节相同（整会话、按窗口、重采样，含最后一行没有换行符的文件）。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import json
import unittest

import numpy as np

from chronaxis.core.models import Interval
from chronaxis.results import direct_asc, direct_frame_export
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_asc import ASCFileScanner
from chronaxis.results.direct_frame_export import DirectRange, export_frames_directly
from chronaxis.results.direct_rebuild import DirectResampling
from chronaxis.results.frame_exports import FrameExportSpec
from chronaxis.results.frame_patch import FrameRebuildRule
from chronaxis.results.frame_rebuild import FrameGridSpec
from chronaxis.sources.asc import ASCSpec
from chronaxis.sources.raw_can import CANTextError

DAY_SECOND = 1783051146  # 2026-07-03 03:59:06（日期行按不带时区的当地时间解释）距1970年的秒数。
SECOND = 10**9
STEP_NS = 2_500_000  # 相邻两帧相隔2.5毫秒。
BLOCK = 8192  # 测试用的块大小（字节）。


def lines(count, *, start_ns=0, tag=0):
    """生成一份文件的数据行。参数: count为帧数；start_ns为第一帧的行时间；tag写进扩展帧ID，区分不同文件。
    返回: 行文字列表。异常: 无。
    每8帧里有一帧通道1的0x100报文（两字节，样例DBC的电压报文），其余是别的ID；第100帧之后夹一段不带时间的注释行，
    每500帧夹一行不产生帧的计时行（总线状态事件）。"""
    rows = []
    for index in range(count):
        time = start_ns + index * STEP_NS
        stamp = f'{time // SECOND:4d}.{time % SECOND // 1000:06d}'
        if index % 8 == 0:
            rows.append(f'{stamp} 1  100             Rx   d 2 {index // 8 % 200:02X} 01')
        elif index % 8 == 3:
            rows.append(f'{stamp} 2  18FF{tag:02X}{index % 256:02X}x       Tx   d 3 01 02 {index % 256:02X}')
        else:
            rows.append(f'{stamp} 1  {0x200 + index % 7:X}             Rx   d 4 {index % 256:02X} 00 FF 10')
        if index == 100:
            rows.extend(f'// comment line {number} without a time stamp' for number in range(60))
        if index % 500 == 499:
            rows.append(f'{stamp} CAN 1 Status:chip status error active')
    return rows


class ASCRangeTests(unittest.TestCase):
    """按范围读与从头读的结果相同，并且确实少读了字节。"""

    def setUp(self):
        """建立临时目录与资源账本，并把定位用的几个字节数调小。参数: 无。返回: None。异常: 无。"""
        self.temporary = TemporaryDirectory(prefix='asc-ranges-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()
        self.serial = 0
        self.dbc = Path(__file__).parents[2] / 'src/chronaxis/configuration/templates/shared/sample.dbc'
        for name, value in (('HEAD_BYTES', 2048), ('SEEK_WINDOW', 4096)):
            patcher = mock.patch.object(direct_asc, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def asc(self, name, rows, clock='03:59:06.000'):
        """写一份带日期的ASC。参数: name为文件名；rows为数据行；clock为日期行里的时刻文字。返回: ASCSpec。异常: I/O错误。
        声明按日期行的日历时间读（时区偏移为0），各文件的分析时间因此落在同一条时间轴上。"""
        head = [f'date Fri Jul 3 {clock} am 2026', 'base hex  timestamps absolute', 'internal events logged',
                f'Begin Triggerblock Fri Jul 3 {clock} am 2026', '   0.000000 Start of measurement']
        path = self.root / name
        path.write_bytes('\r\n'.join(head + rows + ['End TriggerBlock']).encode('ascii') + b'\r\n')
        return ASCSpec(path, time_reference='epoch', timezone_offset_minutes=0)

    def stamps(self, scanner, ranges=None):
        """读一遍扫描器，取全部帧的分析时间。参数: scanner为ASCFileScanner；ranges为要读的范围或None。返回: int64数组。异常: 扫描器的异常。"""
        parts = [scanner.analysis_ns(batch.stamp_ns) for batch in scanner.batches(ranges)]
        self.assertEqual(self.budget.ram_bytes, 0)
        return np.concatenate(parts) if parts else np.empty(0, dtype=np.int64)

    def test_scanner_reads_ranges_and_skips_the_rest(self):
        """扫描器按范围读：范围内的帧与从头读到的相同，范围外的大部分字节被跳过；末帧时间相同。参数: 无。返回: None。异常: 断言失败。"""
        spec = self.asc('one.asc', lines(20000))
        size = spec.path.stat().st_size
        base = DAY_SECOND * SECOND
        full = self.stamps(ASCFileScanner(spec, self.budget, block_bytes=BLOCK))
        self.assertEqual(full.size, 20000)
        cases = {'一段': [(base + 20 * SECOND, base + 22 * SECOND)],
                 '三段': [(base + 5 * SECOND, base + 5 * SECOND + 1), (base + 30 * SECOND, base + 31 * SECOND),
                        (base + 49 * SECOND, base + 60 * SECOND)],
                 '相邻两段不值得跳': [(base + 10 * SECOND, base + 10 * SECOND + 5 * STEP_NS),
                              (base + 10 * SECOND + 40 * STEP_NS, base + 10 * SECOND + 80 * STEP_NS)],
                 '早于文件': [(base - 9 * SECOND, base - 5 * SECOND)],
                 '晚于文件': [(base + 500 * SECOND, base + 600 * SECOND)],
                 '整个文件': [(base - SECOND, base + 600 * SECOND)]}
        for label, ranges in cases.items():
            with self.subTest(label):
                scanner = ASCFileScanner(spec, self.budget, block_bytes=BLOCK)
                part = self.stamps(scanner, ranges)
                wanted = np.zeros(full.size, dtype=bool)
                for low, high in ranges:
                    wanted |= (full >= low) & (full < high)
                # 读到的是原序列的子序列（先后不变、没有重复），并且包住了范围内的全部帧。
                self.assertTrue(bool((part[1:] >= part[:-1]).all()))
                position = np.searchsorted(full, part, side='left')
                self.assertTrue(bool((full[position] == part).all()))
                self.assertEqual(np.unique(part).size, np.unique(full[np.isin(full, part)]).size)
                self.assertTrue(bool(np.isin(full[wanted], part).all()))
                if label == '整个文件':
                    self.assertEqual((part.size, scanner.skipped_bytes), (full.size, 0))
                else:
                    # 只读了一小部分帧；范围在文件开头之后时，前面那段是定位跳过去的，范围之后的部分直接不读。
                    self.assertLess(part.size, full.size // 4)
                    self.assertEqual(scanner.skipped_bytes > size // 10, label != '早于文件')
                skipped = scanner.skipped_bytes
                self.assertEqual(scanner.tail_key(), int(full[-1]))
                self.assertEqual(scanner.tail_key(), int(full[-1]))
                self.assertEqual(scanner.skipped_bytes, skipped)
        # 线程池提前读入几块时结果相同。
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(3) as pool:
            scanner = ASCFileScanner(spec, self.budget, block_bytes=BLOCK, pool=pool)
            again = self.stamps(scanner, cases['三段'])
        alone = self.stamps(ASCFileScanner(spec, self.budget, block_bytes=BLOCK), cases['三段'])
        self.assertTrue(bool(np.isin(alone, again).all()))
        empty = ASCFileScanner(self.asc('empty.asc', []), self.budget, block_bytes=BLOCK)
        self.assertIsNone(empty.tail_key())
        self.assertEqual(self.stamps(empty, cases['一段']).size, 0)
        self.assertEqual(self.budget.ram_bytes, 0)

    def place(self):
        """给出一个尚不存在的导出目录。参数: 无。返回: Path。异常: 无。"""
        self.serial += 1
        return self.root / 'out' / f'export-{self.serial:04d}'

    def export(self, files, merge, target, windows, *, seek, session=None, resampling=None, explicit=True, **tuning):
        """跑一次直接导出并读回各份导出。

        参数: files为文件声明；merge为文件合并方式；target为导出格式；windows为各窗口的(起点, 终点)分析时间；
            seek为是否按范围读；session不为None时改为整会话导出（给Interval），explicit为这个范围是否由用户显式给出
            （否则导出全部帧）；resampling为重采样声明或None；tuning为进程数上限等参数，原样交给直接导出。
        返回: [(帧文件字节, 清单dict)]，按范围先后。异常: 引擎的异常。
        """
        spec = FrameExportSpec(target, split=False, name='frames')
        if session is not None:
            ranges = [DirectRange.whole_session(session, explicit, self.place())]
        else:
            ranges = [DirectRange.window(Interval(low, high), self.place()) for low, high in windows]
        # 调用方可能还开着DBC上下文（它自己预约着内存）：导出前后账本上的数额应当相同。
        held = self.budget.ram_bytes
        with mock.patch.object(direct_frame_export, 'RANGE_SEEK_ENABLED', seek):
            try:
                export_frames_directly(files, merge, spec, ranges, self.budget, source='can', device_label='school',
                                       asc_block_bytes=BLOCK, resampling=resampling, **tuning)
            finally:
                self.assertEqual(self.budget.ram_bytes, held)
        found = []
        for item in ranges:
            manifest = json.loads((item.destination / 'manifest.json').read_text(encoding='utf-8'))
            manifest.pop('files')
            found.append(((item.destination / f'frames.{target}').read_bytes(), manifest))
        return found

    def test_window_and_domain_exports_equal_full_scan(self):
        """按窗口、显式分析范围导出：按范围读与从头读的帧文件、清单逐字节相同。参数: 无。返回: None。异常: 断言失败。

        三份文件各两万帧（各50秒），首尾相接；另一组里第二份与第一份时间交叠，按时间归并。
        """
        base = DAY_SECOND * SECOND
        chain = [self.asc('c1.asc', lines(20000, tag=1)), self.asc('c2.asc', lines(20000, tag=2), '03:59:56.000'),
                 self.asc('c3.asc', lines(20000, tag=3), '04:00:46.000')]
        overlap = [self.asc('o1.asc', lines(20000, tag=1)), self.asc('o2.asc', lines(20000, tag=2), '03:59:26.001')]
        windows = [(base + 3 * SECOND, base + 4 * SECOND), (base + 3500 * 10**6, base + 5 * SECOND),
                   (base + 48 * SECOND, base + 53 * SECOND), (base + 120 * SECOND, base + 121 * SECOND + 7)]
        for label, files, merge in (('接续', chain, 'concatenate'), ('交叠', overlap, 'time_order')):
            for target in ('asc', 'blf'):
                with self.subTest(label, target=target):
                    full = self.export(files, merge, target, windows, seek=False)
                    part = self.export(files, merge, target, windows, seek=True)
                    self.assertEqual(part, full)
                    self.assertGreater(sum(item[1]['frames'] for item in part), 1000)
                    domain = Interval(base + 40 * SECOND, base + 70 * SECOND)
                    self.assertEqual(self.export(files, merge, target, (), seek=True, session=domain),
                                     self.export(files, merge, target, (), seek=False, session=domain))
                    # 分析范围超出文件末尾：清单的范围取到真正的最后一帧，终点算在内。
                    beyond = Interval(base + 140 * SECOND, base + 900 * SECOND)
                    late = self.export(files, merge, target, (), seek=True, session=beyond)
                    self.assertEqual(late, self.export(files, merge, target, (), seek=False, session=beyond))
                    if label == '接续':
                        self.assertTrue(late[0][1]['end_inclusive'])
                        self.assertEqual(late[0][1]['range_ns'][1], base + 100 * SECOND + 19999 * STEP_NS)

    def test_resampling_with_ranges_equals_full_scan(self):
        """重采样加按范围读：帧文件与清单同从头读逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.execution.frame_capture import FrameDBCContext
        base = DAY_SECOND * SECOND
        files = [self.asc('r1.asc', lines(20000, tag=1)), self.asc('r2.asc', lines(20000, tag=2), '03:59:56.000')]
        windows = [(base + 10 * SECOND, base + 12 * SECOND), (base + 49 * SECOND, base + 52 * SECOND)]
        rule = FrameRebuildRule(0, 0x100, ('Voltage',), False, False, ('Mode',))
        results = {}
        for seek in (False, True):
            context = FrameDBCContext(self.dbc, (rule,), self.budget, integrity=False)
            try:
                resampling = DirectResampling(FrameGridSpec(5_000_000, 0, 100_000_000), context, 0, 'numpy')
                results[seek] = self.export(files, 'concatenate', 'asc', windows, seek=seek, resampling=resampling)
            finally:
                context.close()
        self.assertEqual(self.budget.ram_bytes, 0)
        for (data, manifest), (full_data, full_manifest) in zip(results[True], results[False]):
            self.assertEqual(data, full_data)
            self.assertGreater(manifest['generated'], 100)
            self.assertEqual(manifest, full_manifest)
            # 清单里的输入帧数是本份范围内的原帧数：原样保留的帧加被重建报文的原帧（每8帧一帧）。
            record = manifest['reconstruction']
            self.assertEqual(record['input_frames'] - record['passthrough'], round(record['input_frames'] / 8))

    def test_worker_processes_do_not_change_the_output(self):
        """起进程池切分ASC文本：帧文件与清单同不起进程逐字节相同。参数: 无。返回: None。异常: 断言失败。

        两份时间交叠的文件按时间归并，第二份的最后一行没有换行符；进程数上限为2、每块8 KiB，把“文件够大才起进程”的门槛调到1字节。
        情形: 整会话写ASC与BLF、按窗口（同时按范围读）、重采样。另直接调用工作进程里的函数，核对它与本进程整批处理的结果相同。
        """
        from chronaxis.execution.frame_capture import FrameDBCContext
        base = DAY_SECOND * SECOND
        first = self.asc('p1.asc', lines(20000, tag=1))
        second = self.asc('p2.asc', lines(20000, tag=2), '03:59:26.001')
        raw = second.path.read_bytes()
        cut = raw.index(b'\r\nEnd TriggerBlock')
        second.path.write_bytes(raw[:cut])
        files = [first, second]
        everything = Interval(0, 1)
        windows = [(base + 10 * SECOND, base + 12 * SECOND), (base + 49 * SECOND, base + 52 * SECOND)]
        rule = FrameRebuildRule(0, 0x100, ('Voltage',), False, False, ('Mode',))
        pooled = dict(processes=2, asc_process_block_bytes=BLOCK)
        with mock.patch.object(direct_frame_export, 'PROCESS_MIN_BYTES', 1):
            for target in ('asc', 'blf'):
                with self.subTest(target=target):
                    alone = self.export(files, 'time_order', target, (), seek=True, session=everything, explicit=False)
                    self.assertEqual(self.export(files, 'time_order', target, (), seek=True, session=everything, explicit=False, **pooled),
                                     alone)
                    self.assertEqual(alone[0][1]['frames'], 40000)
            self.assertEqual(self.export(files, 'time_order', 'asc', windows, seek=True, **pooled),
                             self.export(files, 'time_order', 'asc', windows, seek=True))
            results = []
            for tuning in ({}, pooled):
                context = FrameDBCContext(self.dbc, (rule,), self.budget, integrity=False)
                try:
                    resampling = DirectResampling(FrameGridSpec(5_000_000, 0, 100_000_000), context, 0, 'numpy')
                    results.append(self.export(files, 'time_order', 'blf', windows, seek=True, resampling=resampling, **tuning))
                finally:
                    context.close()
            self.assertEqual(results[1], results[0])
            self.assertGreater(results[0][0][1]['generated'], 100)
        # 工作进程里的函数：按位置读出的一段与本进程拿着的字节整批处理的结果相同；最后一行没有换行符时补上行尾。
        data = second.path.read_bytes()
        start = data.index(b'\n', 3000) + 1
        end = data.index(b'\n', 9000) + 1
        for want in (False, True):
            for offset, length, padded in ((start, end - start, False), (end, len(data) - end, True)):
                piece = data[offset:offset + length] + (b'\r\n' if padded else b'')
                local = direct_asc.scan_asc_block(piece, want)
                remote = direct_asc.scan_asc_span(str(second.path), offset, length, padded, want)
                self.assertIsNone(remote.buffer)
                for name in ('line_start', 'line_end', 'fast_index', 'fast_stamp', 'fast_field', 'slow_index'):
                    self.assertTrue(np.array_equal(getattr(remote, name), getattr(local, name)), name)
                if want:
                    for name in ('channel', 'identifier', 'flags', 'dlc', 'data'):
                        self.assertTrue(np.array_equal(getattr(remote.columns, name), getattr(local.columns, name)), name)
                self.assertGreater(local.fast_index.size, 10)
        with self.assertRaises(OSError):
            direct_asc.scan_asc_span(str(second.path), len(data) - 10, 100, False, False)
        for stream in direct_asc._SPAN_FILES.values():
            stream.close()
        direct_asc._SPAN_FILES.clear()
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_time_regressions_inside_and_outside_the_ranges(self):
        """范围以内的时间回退照常报错、行号正确；多文件交界的回退照常报错；范围以外、被跳过的回退不再被发现。参数: 无。返回: None。异常: 断言失败。"""
        base = DAY_SECOND * SECOND
        rows = lines(20000)
        # 第12000帧（30秒处）的时间改成比前一帧早：它在文件里的行号是文件头5行加上它在数据行里的位置（数据行含注释与状态事件行）。
        position = next(index for index, text in enumerate(rows) if text.startswith('  30.000000 '))
        rows[position] = rows[position].replace('  30.000000 ', '  29.000000 ')
        broken = self.asc('broken.asc', rows)
        inside = [(base + 29500 * 10**6, base + 31 * SECOND)]
        outside = [(base + 5 * SECOND, base + 6 * SECOND)]
        for seek in (False, True):
            with self.assertRaises(CANTextError) as caught:
                self.export([broken], 'concatenate', 'asc', inside, seek=seek)
            self.assertIn('Time goes backwards in the ASC source', str(caught.exception))
            self.assertEqual(caught.exception.line_number, 5 + position + 1, seek)
        with self.assertRaises(CANTextError):
            self.export([broken], 'concatenate', 'asc', outside, seek=False)
        part = self.export([broken], 'concatenate', 'asc', outside, seek=True)
        self.assertEqual(part[0][1]['frames'], 400)
        # 第二份文件比第一份的结尾早开始：交界的核对用第一份文件真正的最后一帧，按范围读时同样报错。
        files = [self.asc('b1.asc', lines(20000, tag=1)), self.asc('b2.asc', lines(20000, tag=2), '03:59:50.000')]
        messages = []
        for seek in (False, True):
            with self.assertRaises(CANTextError) as caught:
                self.export(files, 'concatenate', 'asc', outside, seek=seek)
            messages.append(str(caught.exception))
        self.assertEqual(messages[0], messages[1])
        self.assertIn('backwards', messages[0])


if __name__ == '__main__':
    unittest.main()
