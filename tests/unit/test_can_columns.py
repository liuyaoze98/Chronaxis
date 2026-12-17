"""PERF-COL-01/A：目标报文按列块读取、传输、归并和归组，结果与逐条路径完全相同。

前半部分直接检查列块模块：由记录建块、打包解包后逐值逐类型不变；多文件按时间归并的输出顺序
与“按时间、文件位置、文件内先后”逐条排序相同。后半部分把同一份配置分别交给按块路径（默认）
和逐条路径（把record_source_cursor.COLUMN_BLOCKS置为False），比较完整事件行、计算行和报错文字，
并确认按块路径确实被使用。输入是本测试临时目录生成的小型ASC、BLF和合成DBC，不做性能计时。
"""
from copy import deepcopy
import heapq
import multiprocessing
import random
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import can_columns as columns
from chronaxis.execution import column_session as session_module
from chronaxis.execution import parallel_can_decode as parallel_module
from chronaxis.execution import raw_signal_groups as groups_module
from chronaxis.execution import record_source_cursor as cursor_module
from chronaxis.execution.can_block_codec import CANBlockError
from chronaxis.sources.protocol import SourceReadError

import test_p5_session_integrals as session_integrals

FACTS = dict(count=0, first_ns=None, last_ns=None, decode_calls=0, first_order_time=None,
             last_order_time=None, anchor_ns=None, anchor_fraction=False)


def record(time_ns, sequence, values, *, frame_id=0x100, channel=0, extended=False, fd=False, final=None):
    """构造一条只含列块所需属性的解码记录。

    参数: time_ns为纳秒或None；sequence为文件内帧序号；values为((字段键, 值), ...)；其余为帧身份；
        final为已编好的最终序号，缺省与sequence相同。
    返回: 具有raw、sequence、values属性的对象。异常: 无。
    """
    frame = SimpleNamespace(channel=channel, arbitration_id=frame_id, is_extended_id=extended, is_fd=fd,
                            is_remote_frame=False, is_error_frame=False)
    return SimpleNamespace(raw=SimpleNamespace(time_ns=time_ns, sequence=sequence, frame=frame),
                           sequence=sequence if final is None else final, values=tuple(values))


def rows_of(chunk):
    """把列块还原成逐行内容，供与原记录比较。

    参数: chunk为列块。返回: list，每项为(时间或None, 序号, 帧身份, ((字段键, 值), ...))；值为Python原生类型。
    异常: 无。
    """
    slots, ordinals = chunk.row_index()
    result = []
    for row in range(len(chunk)):
        identity, keys = chunk.layouts[slots[row]]
        values = []
        for key, column in zip(keys, chunk.columns[slots[row]]):
            value = column[ordinals[row]]
            values.append((key, value.item() if isinstance(value, np.generic) else value))
        absent = chunk.missing is not None and bool(chunk.missing[row])
        result.append((None if absent else int(chunk.times[row]), int(chunk.sequences[row]), identity, tuple(values)))
    return result


def expected_row(item):
    """返回一条测试记录应当对应的逐行内容。参数: item为record的结果。返回: 与rows_of单项同形的tuple。异常: 无。"""
    frame = item.raw.frame
    return (item.raw.time_ns, item.raw.sequence,
            (frame.channel, frame.arbitration_id, frame.is_extended_id, frame.is_fd, False, False), item.values)


def same_values(test, actual, expected):
    """逐行比较，并要求每个值的类型也相同（int与float、bool与int不能互换，nan按位置相同）。

    参数: test为用例；actual、expected为rows_of形式的list。返回: None。异常: 断言失败。
    """
    test.assertEqual(len(actual), len(expected))
    for got, want in zip(actual, expected):
        test.assertEqual(got[:3], want[:3])
        test.assertEqual([key for key, _ in got[3]], [key for key, _ in want[3]])
        for (_, left), (_, right) in zip(got[3], want[3]):
            test.assertIs(type(left), type(right))
            if isinstance(right, float) and right != right:
                test.assertTrue(left != left)
            else:
                test.assertEqual(left, right)
                if isinstance(right, float):
                    # 正零与负零也要分清。
                    test.assertEqual(np.signbit(left), np.signbit(right))


class ColumnChunkTests(unittest.TestCase):
    """列块模型：建块、打包解包、切片拼接和按时间归并。"""

    def build(self, items):
        """把测试记录收成一个列块。参数: items为记录序列。返回: 列块。异常: 无。"""
        builder = columns.ChunkBuilder(raw_sequence=True)
        for item in items:
            builder.add(item)
        return builder.finish()

    def test_round_trip_keeps_every_value_and_type(self):
        """浮点列、整数列和混合列（None、bool、超出int64的整数、int与float混合、非有限值）往返后逐值逐类型不变。"""
        items = [
            record(10, 0, (('电压', 1.5), ('count', 7), ('flag', True), ('mixed', None))),
            record(10, 1, (('电压', -0.0), ('count', -(2 ** 63)), ('flag', False), ('mixed', 2 ** 64 - 1))),
            record(25, 2, (('电压', float('inf')), ('count', 2 ** 63 - 1), ('flag', True), ('mixed', 3))),
            record(40, 5, (('电压', float('nan')), ('count', 0), ('flag', False), ('mixed', 2.25))),
        ]
        chunk = self.build(items)
        kinds = [type(column) for column in chunk.columns[0]]
        self.assertEqual([kind is np.ndarray for kind in kinds], [True, True, False, False])
        same_values(self, rows_of(chunk), [expected_row(item) for item in items])
        packet = columns.encode_chunk(3, chunk, True, dict(FACTS, count=4), source='bus', path='a.blf')
        self.assertEqual(columns.decode_chunk_prefix(packet)[:2], (3, True))
        number, decoded, eof, facts = columns.decode_chunk(packet, source='bus', path='a.blf')
        self.assertEqual((number, eof, facts['count']), (3, True, 4))
        same_values(self, rows_of(decoded), [expected_row(item) for item in items])

    def test_layouts_missing_time_and_empty_block(self):
        """多种报文交错、没有时间的行、无字段的报文和空块都能往返。"""
        items = [
            record(5, 0, (('a', 1.0),)),
            record(None, 1, (), frame_id=0x200, channel=1),
            record(7, 2, (('b', 2), ('c', 3.5)), frame_id=0x18FF0001, extended=True, fd=True),
            record(7, 3, (('a', 4.0),)),
            record(9, 4, (('a', 5.0), ('extra', 1)),),
        ]
        chunk = self.build(items)
        self.assertEqual(len(chunk.layouts), 4)
        packet = columns.encode_chunk(0, chunk, False, FACTS, source='bus', path='p')
        decoded = columns.decode_chunk(packet, source='bus', path='p')[1]
        same_values(self, rows_of(decoded), [expected_row(item) for item in items])
        empty = columns.decode_chunk(columns.encode_chunk(1, self.build([]), True, FACTS, source='bus', path='p'),
                                     source='bus', path='p')
        self.assertEqual((len(empty[1]), empty[2]), (0, True))

    def test_final_sequence_mode_and_block_limits(self):
        """进程内读取取记录上的最终序号；行数到上限即收块。"""
        builder = columns.ChunkBuilder(raw_sequence=False)
        builder.add(record(1, 0, (('a', 1.0),), final=41))
        self.assertEqual(rows_of(builder.finish())[0][1], 41)
        builder = columns.ChunkBuilder(raw_sequence=True)
        for index in range(columns.MAX_ROWS):
            self.assertFalse(builder.full)
            builder.add(record(index, index, (('a', float(index)),)))
        self.assertTrue(builder.full)
        packet = columns.encode_chunk(0, builder.finish(), False, FACTS, source='bus', path='p')
        self.assertLess(len(packet), 524288)

    def test_packet_identity_and_damage_are_rejected(self):
        """来源或文件身份不符、版本错误、截断和多余字节都报错，不返回部分内容。"""
        chunk = self.build([record(1, 0, (('a', 1.0),)), record(2, 1, (('a', 2.0),))])
        packet = columns.encode_chunk(0, chunk, False, FACTS, source='bus', path='p')
        for arguments in (dict(source='other', path='p'), dict(source='bus', path='q')):
            with self.assertRaisesRegex(CANBlockError, 'identity does not match'):
                columns.decode_chunk(packet, **arguments)
        for damaged in (b'XXXX' + packet[4:], packet[:-3], packet + b'\x00', packet[:6]):
            with self.assertRaises(CANBlockError):
                columns.decode_chunk(damaged, source='bus', path='p')

    def test_slice_concat_and_take_keep_rows(self):
        """切片、拼接和重排只改变行的位置，不改变任何一行的内容。"""
        items = [record(index * 3, index, (('a', float(index)),) if index % 3 else (('b', index), ('c', None)),
                        frame_id=0x100 if index % 3 else 0x200) for index in range(50)]
        chunk = self.build(items)
        expected = [expected_row(item) for item in items]
        same_values(self, rows_of(columns.slice_rows(chunk, 7, 31)), expected[7:31])
        joined = columns.concat_chunks((columns.slice_rows(chunk, 20, 50), columns.slice_rows(chunk, 0, 20)))
        same_values(self, rows_of(joined), expected[20:] + expected[:20])
        order = np.array(list(reversed(range(50))), dtype=np.intp)
        same_values(self, rows_of(columns.take_rows(chunk, order)), list(reversed(expected)))

    def test_merge_matches_record_by_record_order(self):
        """随机生成多个文件（含同刻、交叠、空文件、不同块长），归并输出与逐条按键排序完全相同。"""
        generator = random.Random(20261210)
        for _ in range(40):
            files = []
            for index in range(generator.randint(1, 6)):
                time_ns, items = generator.randint(0, 50), []
                for sequence in range(generator.choice((0, 1, 5, 40, 300))):
                    time_ns += generator.choice((0, 0, 1, 2, 10, 500))
                    identifier = generator.choice((0x100, 0x200))
                    values = (('a', float(sequence)),) if identifier == 0x100 else (('b', sequence), ('c', None))
                    items.append(record(time_ns, sequence, values, frame_id=identifier, channel=index))
                files.append(items)
            expected = [expected_row(item) for _, _, _, item in sorted(
                ((item.raw.time_ns, index, item.raw.sequence, item) for index, items in enumerate(files) for item in items),
                key=lambda entry: entry[:3])]
            # 与原逐条堆归并使用的键相同；这里再用堆核一遍排序结果。
            heap = [(item.raw.time_ns, index, item.raw.sequence) for index, items in enumerate(files) for item in items]
            heapq.heapify(heap)
            self.assertEqual([(row[0], row[2][0], row[1]) for row in expected],
                             [heapq.heappop(heap) for _ in range(len(heap))])

            def stream(items, size):
                """按给定块长把一个文件的记录切成列块流。参数: 记录list和块长。返回: 生成器。异常: 无。"""
                for start in range(0, len(items), size):
                    yield self.build(items[start:start + size])
                if not items:
                    yield self.build([])
            held = []
            merged = list(columns.merge_time_order(
                [stream(items, generator.choice((1, 3, 17, 4096))) for items in files], held.append))
            actual = [row for chunk in merged for row in rows_of(chunk)]
            same_values(self, actual, expected)
            self.assertTrue(all(len(chunk) for chunk in merged))
            self.assertEqual(bool(held), bool(expected))

    def test_merge_rejects_regression_and_missing_time(self):
        """文件内时间回退或报文没有时间时归并报错，不给出乱序结果。"""
        back = [self.build([record(5, 0, (('a', 1.0),))]), self.build([record(4, 1, (('a', 2.0),))])]
        with self.assertRaisesRegex(SourceReadError, 'The merged CAN output time goes backwards'):
            list(columns.merge_time_order([iter(back)]))
        inside = [self.build([record(5, 0, (('a', 1.0),)), record(3, 1, (('a', 2.0),))])]
        with self.assertRaisesRegex(SourceReadError, 'The merged CAN output time goes backwards'):
            list(columns.merge_time_order([iter(inside)]))
        with self.assertRaisesRegex(SourceReadError, 'Merging by time needs frame times'):
            list(columns.merge_time_order([iter([self.build([record(None, 0, (('a', 1.0),))])])]))


class ColumnPipelineTests(unittest.TestCase):
    """同一配置走按块路径与逐条路径，完整结果相同；覆盖三种文件组合、两种归并、单进程与多进程、两种后端。"""

    def setUp(self):
        """参数无；复用连续积分测试的DBC与文件生成辅助；记录已有子进程。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.children = {process.pid for process in multiprocessing.active_children()}

    def tearDown(self):
        """参数无；断言没有遗留本测试启动的子进程。"""
        self.assertEqual({process.pid for process in multiprocessing.active_children()} - self.children, set())

    def frames(self, start, count, *, step=0.125, current=10, identifier=256, wave=0):
        """生成一串等间隔报文。

        参数: start首帧秒；count帧数；step间隔秒；current电流原始字节值；identifier报文ID（256为目标帧）；
            wave大于0时电流按该周期在current与current+9之间变化，使规则多次成立与结束。
        返回: tuple[(秒, ID, 字节)]。异常: 无。
        """
        return tuple((start + index * step, identifier,
                      bytes((100, current + (index // wave % 2) * 9 if wave else current))) for index in range(count))

    def config(self, files, *, merge='time_order', processes=1, ttl='1s', policy='error', rules=True):
        """生成走通用记录路径的配置：一条持续规则、规则内积分、会话积分和电压均值。

        参数: files为source_file返回的路径项；merge为连续文件处理方式；processes为进程上限；
            ttl为信号有效期；policy为同信号同时间政策；rules为False时去掉规则和规则内积分。
        返回: dict公开配置。异常: 无。
        """
        raw = self.h.config(files, processes=processes, policy=policy, ttl=ttl, merge=merge)
        raw['calculations'].append(dict(name='mean_voltage', operation='sample_mean', expr='voltage'))
        if rules:
            raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5',
                                 minimum_duration='0s', duration_comparison='>=', selection_origin='onset')]
            raw['calculations'].append(dict(name='high_energy', operation='integral', expr='voltage * current',
                                            unit='J', scope=dict(rule='high')))
        return raw

    def run_plan(self, raw, *, blocks, backend=None, spill=False, session=False):
        """运行一次并取完整事件行和计算行。

        参数: raw为公开配置；blocks为True走按块路径，False走逐条路径；backend为可选后端；
            spill为True时把并行归并的内存份额压到0，强制全部包写暂存；
            session为False时关掉阶段B、C的按列驱动，列块交给按块归组和原逐组循环（本模块要测的组合），
            为True时照默认设置，适用的计划由按列驱动直接消费列块，不经过按块归组。
        返回: (事件行tuple, 计算行tuple, 按块归组处理的行数)。异常: 原执行错误。
        按块归组每次收到的段的行数另记在self.pieces里（按列驱动直接消费列块时为空），供需要核对分段的用例读取。
        """
        calls = []
        original = groups_module.RawSignalGroups.consume_columns

        def counted(owner, chunk, projection):
            """原按块入口成功前计数。参数: 同原入口。返回: None。异常: 原入口错误。"""
            calls.append(len(chunk))
            return original(owner, chunk, projection)
        patches = [patch.object(groups_module.RawSignalGroups, 'consume_columns', counted),
                   patch.object(cursor_module, 'COLUMN_BLOCKS', blocks),
                   patch.object(session_module, 'COLUMN_SESSION', session)]
        if spill:
            patches.append(patch.object(parallel_module, 'COLUMN_MEMORY_DIVISOR', 10 ** 12))
        for item in patches:
            item.start()
        try:
            work = self.h.root / ('work-' + str(len(list(self.h.root.iterdir()))) + ('b' if blocks else 'r'))
            with AnalysisRunner(backend).run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
                budget = result.spool.budget
            self.assertEqual(budget.ram_bytes, 0)
            self.assertFalse(work.exists())
            self.pieces = tuple(calls)
            return events, rows, sum(calls)
        finally:
            for item in reversed(patches):
                item.stop()

    def compare(self, raw, *, backend=None, spill=False):
        """按块路径与逐条路径的完整结果相同，且按块路径确实被使用、逐条路径确实没有用它。

        参数: raw为公开配置；backend、spill同run_plan。返回: 按块路径的(事件行, 计算行)。异常: 断言失败。
        前两次运行关掉按列驱动，比较“按块归组＋逐组循环”与“逐条归组＋逐组循环”；第三次照默认设置再跑
        一遍（适用的计划这时由按列驱动处理），结果也须相同。
        """
        events, rows, used = self.run_plan(raw, blocks=True, backend=backend, spill=spill)
        old_events, old_rows, old_used = self.run_plan(raw, blocks=False, backend=backend)
        self.assertGreater(used, 0)
        self.assertEqual(old_used, 0)
        self.assertEqual(events, old_events)
        self.assertEqual(rows, old_rows)
        default_events, default_rows, _ = self.run_plan(raw, blocks=True, backend=backend, spill=spill, session=True)
        self.assertEqual(default_events, events)
        self.assertEqual(default_rows, rows)
        return events, rows

    def three_files(self, kinds):
        """生成三个时间交叠、列表顺序与时间顺序不同的文件，夹带非目标帧。

        参数: kinds为三个文件各自的格式。返回: 路径项list。异常: 无。
        """
        return [self.h.source_file(kinds[0], self.frames(0.5, 40, current=3, wave=5)),
                self.h.source_file(kinds[1], self.frames(0.01, 60, step=0.2, current=12)
                                   + self.frames(20.0, 3, identifier=512)),
                self.h.source_file(kinds[2], self.frames(0.33, 30, step=0.3, current=1, wave=4))]

    def test_time_order_formats_processes_and_backends(self):
        """按时间归并：ASC、BLF、混合 × 单进程与两进程 × 两种后端，结果都相同且有事件。"""
        for kinds in (('asc', 'asc', 'asc'), ('blf', 'blf', 'blf'), ('asc', 'blf', 'asc')):
            files = self.three_files(kinds)
            for processes in (1, 2):
                for backend in ('reference', 'numpy'):
                    with self.subTest(kinds=kinds, processes=processes, backend=backend):
                        events, rows = self.compare(self.config(files, processes=processes), backend=backend)
                        self.assertTrue(events)
                        self.assertEqual(len(rows), len(events) + 2)

    def test_concatenate_formats_and_processes(self):
        """按文件顺序接续：三种文件组合 × 单进程与两进程，含只有非目标帧的文件和空文件。"""
        for kind in ('asc', 'blf'):
            files = [self.h.source_file(kind, self.frames(0.0, 50, wave=6)),
                     self.h.source_file(kind, self.frames(7.0, 5, identifier=512)),
                     self.h.source_file(kind, ()),
                     self.h.source_file(kind, self.frames(8.0, 70, step=0.1, current=2, wave=9))]
            for processes in (1, 2):
                with self.subTest(kind=kind, processes=processes):
                    events, _ = self.compare(self.config(files, merge='concatenate', processes=processes))
                    self.assertTrue(events)

    def test_many_rows_cross_block_and_piece_limits(self):
        """行数超过一个列块时，块与交付段的边界不改变结果；内存归并与强制写暂存相同。

        默认设置下每段最多4096行（一段通常就是一整块）；batch_rows调小后每段随之变小，结果不变。
        """
        files = [self.h.source_file('asc', self.frames(0.0, 4700, step=0.01, wave=3)),
                 self.h.source_file('asc', self.frames(0.004, 4300, step=0.011, current=2, wave=2))]
        # 两个文件的时间会有重合，同刻不同值按序号取后者，避免把同刻冲突当成本例要测的内容。
        # 不带规则：几千个事件的规则内积分在两条路径上都会超出默认内存预算（原有限制），不是本例要测的内容。
        raw = self.config(files, processes=2, ttl='0.5s', policy='last_by_sequence', rules=False)
        events, rows = self.compare(raw)
        self.assertEqual((events, len(rows)), ((), 2))
        spilled = self.run_plan(raw, blocks=True, spill=True)
        self.assertEqual((spilled[0], spilled[1]), (events, rows))
        self.assertEqual(spilled[2], 9000)
        # 默认设置下这份计划由按列驱动处理，强制写暂存时结果同样不变。
        self.assertEqual(self.run_plan(raw, blocks=True, spill=True, session=True)[:2], (events, rows))
        single = self.config([files[0]], merge='concatenate', processes=1, ttl='0.5s', rules=False)
        self.compare(single)
        # 进程内读取：默认batch_rows为65536，每段上限是4096行，4700行分成一整段和余下的604行。
        self.run_plan(single, blocks=True)
        self.assertEqual(self.pieces, (4096, 604))
        # 两进程按时间归并：每段不超过4096行，并且确实出现了比原上限256行大的段。
        self.run_plan(raw, blocks=True)
        self.assertLessEqual(max(self.pieces), 4096)
        self.assertGreater(max(self.pieces), 256)
        self.assertEqual(sum(self.pieces), 9000)
        # batch_rows调到256：每段最多256行（原来写死的上限），一个列块要切成多段交付，段的边界不改变结果。
        small = deepcopy(raw)
        small['execution']['batch_rows'] = 256
        self.assertEqual(self.compare(small), (events, rows))
        self.run_plan(small, blocks=True)
        self.assertEqual((max(self.pieces), sum(self.pieces)), (256, 9000))
        self.assertGreater(len(self.pieces), 9000 // 4096 + 1)

    def test_gaps_same_time_and_policies(self):
        """有效期缺口、跨文件同刻相同值、同刻不同值按序号取后者，两条路径相同。"""
        same = self.frames(0.0, 6)
        gap = [self.h.source_file('asc', self.frames(0.0, 4) + self.frames(3.0, 4, current=2)),
               self.h.source_file('asc', self.frames(6.0, 3, current=9))]
        self.compare(self.config(gap, ttl='0.5s', processes=2))
        self.compare(self.config([self.h.source_file('asc', same), self.h.source_file('asc', same)], processes=2))
        other = self.frames(0.0, 6, current=20)
        self.compare(self.config([self.h.source_file('asc', same), self.h.source_file('asc', other)],
                                 policy='last_by_sequence', processes=2))

    def failure_pair(self, raw):
        """取同一份失败配置在两条路径上的完整报错文字。参数: raw为公开配置。返回: (按块, 逐条)。异常: 断言失败。"""
        message = self.h.failure(raw)
        with patch.object(cursor_module, 'COLUMN_BLOCKS', False):
            old = self.h.failure(raw)
        return message, old

    def test_error_texts_match(self):
        """文件内时间回退、接续时文件边界回退、同刻冲突：两条路径报出相同的完整错误文字。"""
        good = self.h.source_file('asc', self.frames(0.0, 4))
        bad = self.h.source_file('asc', self.frames(0.1, 3) + ((0.05, 256, bytes((100, 10))),))
        for processes in (1, 2):
            with self.subTest(case='backwards', processes=processes):
                message, old = self.failure_pair(self.config([good, bad], processes=processes))
                self.assertEqual(message, old)
                self.assertIn('backwards', message)
        late = self.h.source_file('asc', self.frames(5.0, 4))
        for processes in (1, 2):
            with self.subTest(case='边界', processes=processes):
                message, old = self.failure_pair(self.config([late, good], merge='concatenate', processes=processes))
                self.assertEqual(message, old)
                self.assertIn('backwards', message)
        clash = [self.h.source_file('asc', self.frames(0.0, 4)), self.h.source_file('asc', self.frames(0.0, 4, current=20))]
        with self.subTest(case='同刻冲突'):
            message, old = self.failure_pair(self.config(clash, processes=2))
            self.assertEqual(message, old)

    def test_plans_outside_conditions_keep_record_path(self):
        """开启完整性核对的计划不满足适用条件，保持逐条路径且结果照常得出。"""
        raw = self.config(self.three_files(('asc', 'asc', 'asc')), processes=2)
        raw['diagnostics'] = dict(integrity=True)
        events, rows, used = self.run_plan(raw, blocks=True)
        self.assertEqual(used, 0)
        self.assertTrue(events and rows)


if __name__ == '__main__':
    unittest.main()
