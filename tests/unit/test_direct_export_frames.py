"""FIX-EXPORT-01/D1：直接导出公共部分的单元测试（浮点秒换纳秒、搬行、写时间文字）。

预期值都来自独立的写法：浮点秒换纳秒对照逐帧读取用的_float_seconds_ns（Python整数比算法）；
搬行对照逐行切片拼接；时间文字对照原有导出的_asc_time。不读写文件。
"""
import unittest

import numpy as np

from chronaxis.execution.can_batch_reader import _float_seconds_ns
from chronaxis.results.direct_frames import (DirectExportUnsupported, FrameBatch, FrameColumns, asc_time_width,
                                             decimal_digits, float_seconds_ns, gather_rows, write_asc_times)
from chronaxis.results.frame_exports import _asc_time


class DirectFramesTests(unittest.TestCase):
    """公共函数逐值对照独立算法；随机数用固定种子，失败可以重现。"""

    def test_float_seconds_matches_scalar_reader(self):
        """各个量级的浮点秒换成纳秒，与逐帧读取的换算逐位相同。参数: 无。返回: None。异常: 断言失败。

        覆盖：小于2秒（逐个整数计算的分支）、几秒到几千秒、带日期的约17亿秒、接近上限；
        另取“奇数÷1024”一类恰好落在半个纳秒上的值，核对向偶数舍入。
        """
        random = np.random.default_rng(20261213)
        ties = np.arange(1, 400001, 2, dtype=np.float64) / 1024.0  # 乘10^9后小数部分恰为0.5。
        values = np.concatenate((
            random.uniform(0.0, 2.0, 2000), random.uniform(2.0, 5000.0, 20000),
            1.7e9 + random.uniform(0.0, 4000.0, 20000), random.uniform(8.0e9, 8589934591.0, 2000), ties,
            1.7e9 + ties, np.array([0.0, 2.0, 1.9999999999999998, 8589934591.999999])))
        expected = [_float_seconds_ns(float(value))[0] for value in values.tolist()]
        self.assertEqual(float_seconds_ns(values).tolist(), expected)
        self.assertEqual(float_seconds_ns(np.empty(0)).size, 0)

    def test_float_seconds_rejects_values_outside_range(self):
        """负数、非有限值和2^33秒以上交给原有路径。参数: 无。返回: None。异常: 断言失败。"""
        for value in (-1e-9, 8589934592.0, float('inf'), float('nan')):
            with self.assertRaises(DirectExportUnsupported):
                float_seconds_ns(np.array([1.0, value]))

    def test_gather_rows_both_strategies(self):
        """搬行的两种做法都与逐行切片拼接相同。参数: 无。返回: None。异常: 断言失败。

        连续的行走“逐段复制”；两处来源交替出现的行（段数多）走“差分下标”。行可以重复、可以不按起点排序。
        """
        random = np.random.default_rng(7)
        buffer = random.integers(0, 256, 60000, dtype=np.uint8)
        length = random.integers(1, 40, 2000).astype(np.int64)
        start = np.cumsum(length) - length
        for order in (np.arange(2000), np.arange(2000).reshape(2, 1000).T.reshape(-1), random.integers(0, 2000, 3000),
                      np.array([5]), np.arange(10, 20)):
            picked_start, picked_length = start[order], length[order]
            expected = b''.join(buffer[int(a):int(a + b)].tobytes() for a, b in zip(picked_start, picked_length))
            result = gather_rows(buffer, picked_start, picked_length)
            self.assertEqual(result.tobytes(), expected)
            self.assertTrue(result.flags.writeable)
        self.assertEqual(gather_rows(buffer, start[:0], length[:0]).size, 0)

    def test_write_times_right_aligned_like_existing_export(self):
        """时间文字与原有导出相同，在字段里右对齐，字段前面补空格、字段以外不动。参数: 无。返回: None。异常: 断言失败。"""
        values = np.array([0, 1000, 999999000, 1000000000, 1, 123456789012, 59999999999000, 7000000123, 10**18 + 5],
                          dtype=np.int64)
        texts = [_asc_time(int(value)) for value in values]
        self.assertEqual(asc_time_width(values).tolist(), [len(text) for text in texts])
        for extra in (0, 3):
            width = asc_time_width(values) + extra
            row = int(width.max()) + 4
            buffer = np.full(values.size * row, ord('#'), dtype=np.uint8)
            end = np.arange(values.size, dtype=np.int64) * row + 2 + width
            write_asc_times(buffer, end, width, values)
            for index, text in enumerate(texts):
                line = buffer[index * row:(index + 1) * row].tobytes().decode('ascii')
                used = int(width[index])
                self.assertEqual(line, '##' + text.rjust(used) + '#' * (row - 2 - used))
        # 全部6位或全部9位小数时走不混合的分支。
        for values in (np.array([5000, 12000000000], dtype=np.int64), np.array([5001, 12000000007], dtype=np.int64)):
            width = asc_time_width(values)
            buffer = np.full(64, ord('#'), dtype=np.uint8)
            end = np.array([20, 50], dtype=np.int64)
            write_asc_times(buffer, end, width, values)
            for index in range(2):
                text = buffer[int(end[index] - width[index]):int(end[index])].tobytes().decode('ascii')
                self.assertEqual(text, _asc_time(int(values[index])))
        write_asc_times(np.empty(0, dtype=np.uint8), np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64),
                        np.empty(0, dtype=np.int64))

    def test_decimal_digits_and_containers(self):
        """位数计算，以及帧批、字段列的取行与拼接。参数: 无。返回: None。异常: 断言失败。"""
        values = np.array([0, 9, 10, 99, 100, 999999999, 1000000000, 10**18], dtype=np.int64)
        self.assertEqual(decimal_digits(values).tolist(), [len(str(int(value))) for value in values])
        columns = FrameColumns(np.array([1, 2, 3], np.uint32), np.array([16, 32, 48], np.uint32), np.array([0, 1, 0], np.uint8),
                               np.array([8, 2, 0], np.uint8), np.arange(24, dtype=np.uint8).reshape(3, 8))
        joined = FrameColumns.concatenate([columns, columns.take(np.array([2, 0]))])
        self.assertEqual(joined.channel.tolist(), [1, 2, 3, 3, 1])
        self.assertEqual(joined.data[4].tolist(), list(range(8)))
        self.assertIs(FrameColumns.concatenate([columns]), columns)
        self.assertEqual(FrameColumns.empty(2).data.shape, (2, 8))
        buffer = np.zeros(8, dtype=np.uint8)
        batch = FrameBatch(np.array([5, 6, 7]), np.array([0, 1, 0], np.uint8), buffer=buffer, start=np.array([0, 2, 4]),
                           length=np.array([2, 2, 2]), field=None, columns=columns)
        part = batch.take(np.array([True, False, True]))
        self.assertEqual((len(batch), len(part)), (3, 2))
        self.assertIs(part.buffer, buffer)
        self.assertIsNone(part.field)
        self.assertEqual((part.stamp_ns.tolist(), part.start.tolist(), part.columns.channel.tolist()), ([5, 7], [0, 4], [1, 3]))


if __name__ == '__main__':
    unittest.main()
