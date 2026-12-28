"""两路报文逐帧比对的核心（CAN-TOOLS-02/B2）：配对与四类差异、分批无关、只比内容、提示。

2026-12-18 | [school] liuyaoze。
输入: 测试里用元组写的合成帧（时间、通道、ID、数据、方向），直接建成FrameSet，不读文件。
真值依据: Docs/Plans/CAN-TOOLS-02.md第四节第2项的规则与例表：内容相同且时间差不超过容差为相同；剩下的同通道、ID、帧型且时间差
    不超过容差为内容不同；再剩下的内容相同且时间差不超过时间窗为时间不同；其余只有一边有。每一步在相同的key里按时间先后配对。
覆盖: 方案例表逐行；容差的边界（正好等于容差算相同）；同一组帧怎样分批交来结果都相同；不比通道、方向；两边整体差5毫秒时
    全部记为时间不同并给出时钟提示；只比内容时插入、删除、替换（含跨批的长序列）；按报文的计数。
"""

import unittest

import numpy as np

from chronaxis.results.frame_compare import (CONTENT, ONLY_A, ONLY_B, TIME, CompareRule, DifferenceSink, FrameComparer, FrameSet,
                                             pair_by_key, time_offset_hint)

MS = 10**6  # 1毫秒（纳秒）。


def frameset(rows: list, rule: CompareRule) -> FrameSet:
    """把合成帧建成FrameSet。

    参数: rows (list): 每项为(时间纳秒, 通道, ID, 数据bytes, 是否发送)；都是经典数据帧，DLC为数据长度，都来自第0个文件。
        rule (CompareRule): 比较口径（决定摘要去掉哪些项）。
    返回: FrameSet。异常: 无。
    """
    count = len(rows)
    data = np.zeros((count, 8), np.uint8)
    for row, item in enumerate(rows):
        data[row, :len(item[3])] = list(item[3])
    result = FrameSet(time=np.array([item[0] for item in rows], np.int64), file=np.zeros(count, np.int32),
                      ordinal=np.arange(1, count + 1, dtype=np.int64), channel=np.array([item[1] for item in rows], np.int64),
                      ident=np.array([item[2] for item in rows], np.int64), kind=np.zeros(count, np.uint8),
                      tx=np.array([item[4] for item in rows], bool), dlc=np.array([len(item[3]) for item in rows], np.uint8),
                      data=data, size=np.array([len(item[3]) for item in rows], np.int64), fd=np.zeros(count, np.uint8), message=np.zeros(count, np.uint64),
                      content=np.zeros(count, np.uint64))
    result._digest(rule)
    return result


def compare(rows_a: list, rows_b: list, rule: CompareRule = CompareRule(), cuts: tuple = ()) -> DifferenceSink:
    """比对两边的合成帧。参数: rows_a、rows_b (list): 两边的帧（按时间排好）；rule (CompareRule): 口径；
        cuts (tuple): 把两边各自在这些帧号处切开分批交给比对器（测试分批无关）。返回: DifferenceSink。异常: 无。"""
    sink = DifferenceSink()
    comparer = FrameComparer(rule, sink)
    for side, rows in ((0, rows_a), (1, rows_b)):
        bounds = [0] + [cut for cut in cuts if 0 < cut < len(rows)] + [len(rows)]
        for start, stop in zip(bounds, bounds[1:]):
            part = frameset(rows[start:stop], rule)
            comparer.add(side, part, int(part.time[-1]) if len(part) else 0)
    comparer.finish()
    return sink


def summary(sink: DifferenceSink) -> list:
    """把明细写成(类别, A时间或None, B时间或None)的列表。参数: sink (DifferenceSink)。返回: list。异常: 无。"""
    return [(item['kind'], item['a']['time_ns'] if item['a'] else None, item['b']['time_ns'] if item['b'] else None)
            for item in sink.details]


class PairingTests(unittest.TestCase):
    """按key按时间先后配对。"""

    def test_fast_and_slow_paths_agree(self):
        """两边帧数相同且逐个都在界限内的key整组配上；其余的key用两个指针，较早的一帧落单。"""
        key_a = np.array([1, 1, 2, 2, 3], np.uint64)
        time_a = np.array([0, 10, 0, 10, 0], np.int64)
        key_b = np.array([1, 1, 2, 3, 3], np.uint64)
        time_b = np.array([1, 11, 50, 0, 5], np.int64)
        found_a, found_b = pair_by_key(key_a, time_a, key_b, time_b, 1)
        self.assertEqual(sorted(zip(found_a.tolist(), found_b.tolist())), [(0, 0), (1, 1), (4, 3)])


class TimeCompareTests(unittest.TestCase):
    """按时间比：方案例表、边界、分批无关、不比的项与时钟提示。"""

    def test_plan_table(self):
        """方案第四节第2项的例表（容差1微秒、时间窗1秒）：相同、只有A有、内容不同（第3字节）、时间不同（B晚5毫秒）、只有B有。"""
        t = 10 * 10**9
        a = [(t, 1, 0x1E5, b'\x01\x02\x03', False), (t + 10 * MS, 1, 0x1E5, b'\x01\x02\x03', False),
             (t + 20 * MS, 1, 0x1E5, b'\x01\x02\x03', False), (t + 30 * MS, 1, 0x1E5, b'\x01\x02\x03', False)]
        b = [(t, 1, 0x1E5, b'\x01\x02\x03', False), (t + 20 * MS, 1, 0x1E5, b'\x01\x02\xFF', False),
             (t + 35 * MS, 1, 0x1E5, b'\x01\x02\x03', False), (t + 40 * MS, 1, 0x1E5, b'\x01\x02\x03', False)]
        sink = compare(a, b)
        self.assertEqual(sink.counts, {'same': 1, ONLY_A: 1, ONLY_B: 1, CONTENT: 1, TIME: 1})
        self.assertEqual(summary(sink), [(ONLY_A, t + 10 * MS, None), (CONTENT, t + 20 * MS, t + 20 * MS),
                                         (TIME, t + 30 * MS, t + 35 * MS), (ONLY_B, None, t + 40 * MS)])
        self.assertEqual(sink.details[1]['a']['data'], b'\x01\x02\x03')
        self.assertEqual(sink.details[1]['b']['data'], b'\x01\x02\xFF')
        self.assertEqual(sink.messages[(1, 0x1E5, 0)], [4, 4, 1, 1, 1, 1])
        self.assertFalse(sink.identical)

    def test_tolerance_boundary(self):
        """时间差正好等于容差算相同；多1纳秒算时间不同。"""
        rule = CompareRule(tolerance_ns=1000, window_ns=10**9)
        frame = lambda time: (time, 1, 0x100, b'\x00', False)
        self.assertEqual(compare([frame(0)], [frame(1000)], rule).counts['same'], 1)
        self.assertEqual(compare([frame(0)], [frame(1001)], rule).counts[TIME], 1)

    def test_batches_do_not_change_the_result(self):
        """周期10毫秒的报文跨过多个1秒的段，A缺两帧、B有一帧数据不同、一帧晚3毫秒：不论怎样分批交来，明细都相同。"""
        a = [(k * 10 * MS, 1, 0x200, bytes([k % 256]), False) for k in range(400) if k not in (57, 250)]
        b = [(k * 10 * MS + (3 * MS if k == 120 else 0), 1, 0x200, bytes([(k + (1 if k == 300 else 0)) % 256]), False)
             for k in range(400)]
        whole = summary(compare(a, b))
        self.assertEqual([kind for kind, _, _ in whole], [ONLY_B, TIME, ONLY_B, CONTENT])
        for cuts in ((1,), (37, 38, 39), (100, 200, 399), tuple(range(5, 400, 7))):
            self.assertEqual(summary(compare(a, b, cuts=cuts)), whole, cuts)

    def test_ignore_channel_and_direction(self):
        """两台设备：B的通道号不同、方向为发送。都比时全是内容不同；不比通道与方向时全部相同。"""
        a = [(k * MS, 1, 0x10, b'\x01', False) for k in range(5)]
        b = [(k * MS, 2, 0x10, b'\x01', True) for k in range(5)]
        self.assertEqual(compare(a, b).counts[ONLY_A], 5)
        same_channel = [(k * MS, 1, 0x10, b'\x01', True) for k in range(5)]
        self.assertEqual(compare(a, same_channel).counts[CONTENT], 5)
        rule = CompareRule(ignore=frozenset({'channel', 'direction'}))
        self.assertTrue(compare(a, b, rule).identical)

    def test_clock_offset_hint(self):
        """B整体晚5毫秒：全部记为时间不同，提示的时间差为5毫秒。"""
        a = [(k * 10 * MS, 1, 0x300, b'\x07', False) for k in range(50)]
        b = [(time + 5 * MS, *rest) for time, *rest in a]
        sink = compare(a, b)
        self.assertEqual(sink.counts[TIME], 50)
        self.assertEqual(time_offset_hint(sink), 5 * MS)


class OrderCompareTests(unittest.TestCase):
    """只比内容：每个报文按先后对齐。"""

    rule = CompareRule(ignore=frozenset({'time'}))

    def test_insert_delete_replace(self):
        """时间全不相同也不影响；A多一帧、B多一帧、中间一帧数据不同，各记一处。"""
        values = [bytes([k]) for k in range(20)]
        a = [(k * MS, 1, 0x1, values[k], False) for k in range(20) if k != 5]
        b_values = values[:12] + [b'\xEE'] + values[13:] + [b'\x99']
        b = [(10**12 + k * MS, 1, 0x1, value, False) for k, value in enumerate(b_values)]
        sink = compare(a, b, self.rule)
        kinds = sorted(item['kind'] for item in sink.details)
        self.assertEqual(kinds, sorted([ONLY_B, CONTENT, ONLY_B]))
        self.assertEqual(sink.counts['same'], 18)

    def test_long_sequences_across_blocks(self):
        """每个报文远多于一批（4096帧）、A中间缺一帧：只记一处只有B有，分批交来结果相同。"""
        b = [(k * MS, 1, 0x7, (k % 65536).to_bytes(2, 'little'), False) for k in range(20000)]
        a = [item for k, item in enumerate(b) if k != 9000]
        for cuts in ((), (5000, 12000), tuple(range(1000, 20000, 3333))):
            sink = compare(a, b, self.rule, cuts)
            self.assertEqual(summary(sink), [(ONLY_B, None, 9000 * MS)], cuts)
            self.assertEqual(sink.counts['same'], 19999)

    def test_message_only_on_one_side(self):
        """某个报文只在A出现：读完后它的帧都记为只有A有。"""
        a = [(k * MS, 1, 0x5, b'\x01', False) for k in range(3)] + [(k * MS, 1, 0x6, b'\x02', False) for k in range(3, 6)]
        b = [(k * MS, 1, 0x5, b'\x01', False) for k in range(3)]
        sink = compare(a, b, self.rule)
        self.assertEqual(sink.counts[ONLY_A], 3)


if __name__ == '__main__':
    unittest.main()
