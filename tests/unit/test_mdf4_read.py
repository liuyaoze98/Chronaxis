"""MF4总线记录的分析读取器（MF4-01/A5）。

职责: 核对时间参照的各条规则（UTC、时差、当地时间、没有日期、显式开始时刻、absolute与relative）；逐帧与整段两种取法给出同样的帧、序号、
    帧数与首末时间；按ID与通道筛选；失败时关闭文件并退还额度。
输入: mdf4_case拼出的文件。约束: 同test_mdf4_blocks。
"""
from pathlib import Path
import random
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import mdf
from chronaxis.sources.mdf import MDFRead, MDFSpec
from chronaxis.sources.mdf_blocks import MDFError
from chronaxis.sources.raw_can import CANTextError
from mdf4_case import Block, assemble, channel, data_group, group, header

START = 1783065546123456789  # 2026-07-03 07:59:06.123456789 UTC。
HOUR = 3600 * 10 ** 9


def bus_file(rows: list, *, start: int = START, zone: int = 0, daylight: int = 0, flags: int = 0, mixed: bool = False, unfinished: bool = False) -> bytes:
    """数据帧。参数: rows (list): [(纳秒, 通道, ID, 是否CAN FD, 数据)]；mixed (bool): 每个通道一组、几组的记录混写；unfinished (bool): 没有正常结束，记录数没有写；
        其余为文件头的时间字段。返回: 文件内容。异常: 无。"""
    linear = Block('CC', [None] * 4, struct.pack('<BBHHHdddd', 1, 0, 0, 0, 2, 0, 0, 0.0, 1e-9))
    places = (('BusChannel', 8, 1), ('ID', 9, 4), ('EDL', 13, 1), ('DataLength', 14, 1), ('DataBytes', 15, 64))
    after = None
    for name, at, size in reversed(places):
        after = channel(f'CAN_DataFrame.{name}', 0, 10 if name == 'DataBytes' else 0, at, 8 * size, after=after)
    first = channel('t', 2, 0, 0, 64, sync=1, conversion=linear, after=after)
    records = [struct.pack('<QBIBB64s', stamp, number, identifier, fast, len(content), content) for stamp, number, identifier, fast, content in rows]
    groups, numbers = None, sorted({row[1] for row in rows}, reverse=True) if mixed else [0]
    for number in numbers:
        groups = group(first, 0 if unfinished else sum(row[1] == number or not mixed for row in rows), 79, flags=2, record_id=number, after=groups)
    data = b''.join(bytes([row[1]]) * mixed + record for row, record in zip(rows, records))
    return assemble(header(data_group(groups, Block('DT', data=data), int(mixed)), start, zone, daylight, flags),
                    **(dict(mark=b'UnFinMF ', flags=1) if unfinished else {}))


class MDFReadTests(unittest.TestCase):
    """状态: path为临时文件；budget为内存额度，用例结束时应当全部退还。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path, self.budget = Path(folder.name) / 'x.mf4', ResourceBudget()

    def reader(self, content: bytes, *, read: 'dict | None' = None, **spec: object) -> MDFRead:
        """写成文件并打开。参数: content (bytes): 内容；read (dict | None): 传给MDFRead；spec (object): 传给MDFSpec。返回: MDFRead。异常: 见MDFRead。"""
        self.path.write_bytes(content)
        return MDFRead(MDFSpec(self.path, **spec), self.budget, **(read or {}))

    def test_time_reference(self):
        """每种文件头与配置的组合：分析时间、记录时刻、日期参照等于手算的值。参数: 无。返回: None。异常: 断言失败。"""
        rows, given = [(5, 1, 1, 0, b'a')], 1_000_000 * 10 ** 9
        utc, zoned, local, none = {}, dict(zone=480, daylight=60, flags=2), dict(flags=1), dict(start=0)
        wall = START + 9 * HOUR
        for head, spec, expected in (
                (utc, {}, (START, START, START)), (utc, dict(timezone_offset_minutes=120), (START + 2 * HOUR,) * 3), (utc, dict(absolute=True), (START, START, START)),
                (utc, dict(absolute=True, timezone_offset_minutes=120), (START, START + 2 * HOUR, START + 2 * HOUR)),
                (zoned, {}, (wall, wall, wall)), (zoned, dict(absolute=True), (START, wall, wall)), (zoned, dict(absolute=True, timezone_offset_minutes=540, offset_ns=7), (START + 7, wall, wall)),
                (local, {}, (START, START, START)), (local, dict(absolute=True, timezone_offset_minutes=60), (START - HOUR, START, START)),
                (none, {}, (0, 0, None)), (none, dict(offset_ns=9, file_offset_ns=4), (9, 4, None)),
                (none, dict(start_ns=given), (0, given, given)), (zoned, dict(start_ns=given), (wall, given, given)),
                (none, dict(start_ns=given, absolute=True, timezone_offset_minutes=60), (given - HOUR, given, given)), (zoned, dict(start_ns=given, absolute=True), (given - 9 * HOUR, given, given))):
            with self.subTest(head=head, spec=spec):
                reader = self.reader(bus_file(rows, **head), read=dict(retain_source_time=True), **spec)
                record = next(reader)
                self.assertEqual((record.time_ns - 5, record.source_time_ns - 5, record.clock_anchor_ns), expected)
                self.assertEqual((reader.anchor_ns, reader.anchor_has_fraction), (expected[2], bool(expected[2] and expected[2] % 10 ** 9)))
                self.assertRaises(StopIteration, next, reader)
        for head, spec, message in ((zoned, dict(timezone_offset_minutes=480), r'says its local time is UTC\+09:00, but the config says UTC\+08:00'), (none, dict(absolute=True), 'has no date'),
                                    (local, dict(absolute=True), 'without a time zone'), (none, dict(absolute=True, start_ns=given), 'without a time zone'), (dict(zone=9999, flags=2), {}, 'time zone in the MF4 file header is not valid')):
            with self.subTest(message=message), self.assertRaisesRegex(CANTextError, message):
                self.reader(bus_file(rows, **head), **spec)
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_runs_equal_single_frames(self):
        """整段取与逐帧取：帧、时间、序号、走过的帧数与首末时间都相同；有CAN FD帧的段只能逐帧取；筛选ID与通道。参数: 无。返回: None。异常: 断言失败。"""
        rng, stamp, rows = random.Random(3), 0, []
        for _ in range(900):
            stamp += rng.choice((0, 1, 10 ** 6))
            fast = rng.random() < 0.004
            rows.append((stamp, rng.randint(1, 2), rng.choice((1, 2, 3, 0x7FF)), fast, rng.randbytes(12 if fast else rng.randrange(9))))
        content = bus_file(rows, start=0)
        with mock.patch.object(mdf, 'RUN_ROWS', 50):
            for only in ({}, dict(emit_frame_ids=(2,)), dict(emit_frame_ids=(1, 3), channel=1), dict(emit_frame_ids=(9,))):
                with self.subTest(only=only):
                    ids, number = only.get('emit_frame_ids'), only.get('channel')
                    expected = [(index, row) for index, row in enumerate(rows) if (ids is None or row[2] in ids) and (number is None or row[1] == number + 1)]
                    single, seen = self.reader(content, read=only), []
                    for record in single:
                        frame = record.frame
                        seen.append((record.sequence, (record.time_ns, frame.channel + 1, frame.arbitration_id, frame.is_fd, frame.data)))
                        self.assertEqual((single.count, single.last_ns), (record.sequence + 1, record.time_ns))
                        self.assertEqual((frame.dlc, frame.is_rx, record.dlc_code, record.parser_version), (len(frame.data), True, None, 'mdf4-v1'))
                    self.assertEqual(seen, expected)
                    ends = (single.count, single.first_ns, single.last_ns)
                    self.assertEqual(ends, (900, rows[0][0], rows[-1][0]))
                    runs, got, whole = self.reader(content, read=only), [], 0
                    while True:
                        self.assertTrue(runs.run_done)
                        piece = runs.peek_run()
                        if piece is None:
                            # 有CAN FD帧的段，或已读完：逐帧取到这一段结束。
                            record = next(runs, None)
                            if record is None:
                                break
                            while True:
                                got.append((record.sequence, record.time_ns, record.frame.data))
                                if runs.run_done:
                                    break
                                self.assertIsNone(runs.peek_run())
                                record = next(runs)
                            continue
                        frames = piece.frames
                        got += [(int(number), int(moment), frames.data[row, :frames.length[row]].tobytes()) for row, (number, moment) in enumerate(zip(piece.rows, piece.times))]
                        self.assertEqual(runs.run_frame(piece, 0).data, got[-len(frames)][2])
                        runs.commit_run()
                        self.assertEqual((runs.count, runs.last_ns), (got[-1][0] + 1, got[-1][1]))
                        whole += 1
                    self.assertEqual(got, [(index, row[0], row[4]) for index, row in expected])
                    self.assertEqual((runs.count, runs.first_ns, runs.last_ns), ends)
                    self.assertEqual(whole > 0, bool(expected))
        reader = self.reader(content, read=dict(emit_frame_ids=(2,)))
        reader.peek_run()
        reader.leave_run()
        self.assertIsNone(reader.peek_run())
        self.assertEqual(next(reader).frame.arbitration_id, 2)
        reader.close()
        self.assertEqual(self.budget.ram_bytes, 0)

    def test_failures_close_the_file(self):
        """打不开、读到一半出错、取消：错误原样报出，文件关闭（可以删除），额度退还。参数: 无。返回: None。异常: 断言失败。"""
        rows = [(1, 1, 1, 0, b'a'), (0, 1, 1, 0, b'b')]
        reader = self.reader(bus_file(rows))
        with self.assertRaisesRegex(MDFError, 'time goes backwards at record 1'):
            list(reader)
        self.assertTrue(reader.closed)
        with self.assertRaisesRegex(MDFError, 'not an MDF file'):
            self.reader(b'nothing')

        class Stop(Exception):
            """测试用的取消。"""

        def cancel():
            """参数: 无。返回: 不返回。异常: Stop。"""
            raise Stop

        self.assertRaises(Stop, list, self.reader(bus_file(rows[:1]), read=dict(check_cancel=cancel)))
        self.path.unlink()
        self.assertEqual(self.budget.ram_bytes, 0)
        self.assertRaises(ValueError, MDFSpec, self.path, timezone_offset_minutes=9999)
        self.assertRaises(TypeError, MDFSpec, self.path, offset_ns=1.5)


if __name__ == '__main__':
    unittest.main()
