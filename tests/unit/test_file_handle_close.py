"""验证共用文件关闭步骤_close_file_handle在底层文件关闭失败后可以反复重试，且各Python版本结果一致。

2026-12-16 | [school] liuyaoze；PY314-01，BUG-PY-001。
背景：Python 3.14起，带缓冲的文件在底层文件关闭失败后，再调用close直接返回、不再关闭底层文件；
产品的暂存、读取与导出对象允许关闭失败后再次关闭，所以统一改用_close_file_handle。
做法：用真实FileIO子类作底层文件，让它的close按设定次数抛出取消（KeyboardInterrupt），再分别包成
带缓冲读取、文本读取、带缓冲写入，或直接使用无缓冲FileIO，反复调用_close_file_handle，核对每次是否抛错、
底层close被调用的次数、最后是否真正关上，以及写入的数据是否已经写盘。
不读CAN/DBC，不改产品数据；所有文件写在本仓库work目录下的新子目录，测试结束后删除。
"""

import io
from pathlib import Path
import shutil
import unittest
from uuid import uuid4

from chronaxis.results.budget import _close_file_handle


WORK = Path(__file__).resolve().parents[2] / 'work/file-handle-close'


class FailingRaw(io.FileIO):
    """真实FileIO子类：close在真正关闭前按剩余次数抛出给定取消，并记下每次被调用。

    状态: failures为还要失败的次数；calls为文件未关时close被调用的次数（已关后再调用不计）。
    不变量: 计数都放在实例上，别的对象被回收时调用close不会改动本对象的计数。
    """

    def __init__(self, path, mode, failures):
        """打开真实文件。参数: path路径；mode为'rb'或'wb'；failures为close先失败的次数。返回: FileIO。异常: 原open错误。"""
        super().__init__(path, mode)
        self.failures = failures
        self.calls = 0

    def close(self):
        """文件未关时计一次调用；还有失败次数就抛KeyboardInterrupt，否则真正关闭。参数: 无。返回: None。异常: 设定的取消。"""
        # 已关的文件再关是空操作，和FileIO本身一致，不计入调用次数。
        if not self.closed:
            self.calls += 1
            if self.failures > 0:
                self.failures -= 1
                raise KeyboardInterrupt('raw close')
        super().close()


class FileHandleCloseTests(unittest.TestCase):
    """覆盖带缓冲读取、文本读取、带缓冲写入、无缓冲文件和已关闭文件五种情况。"""

    def setUp(self):
        """建本测试独占的新目录。参数: 无。返回: None。异常: 目录创建失败。"""
        self.root = WORK / uuid4().hex
        self.root.mkdir(parents=True)
        self.raws = []

    def tearDown(self):
        """关掉仍开着的底层文件后删除目录。参数: 无。返回: None。异常: 删除失败。"""
        # 断言失败时底层文件可能还开着；先关上，否则Windows上目录删不掉。
        for raw in self.raws:
            raw.failures = 0
            raw.close()
        shutil.rmtree(self.root)

    def raw(self, mode, failures, content=b'abc\n'):
        """建一个底层文件。参数: mode为'rb'或'wb'；failures为close先失败的次数；content为读取用的文件内容。
        返回: FailingRaw。异常: 写入或打开失败。
        """
        path = self.root / f'{uuid4().hex}.bin'
        if mode == 'rb':
            path.write_bytes(content)
        raw = FailingRaw(path, mode, failures)
        self.raws.append(raw)
        return raw

    def assert_retries_until_closed(self, handle, raw, failures):
        """前failures次调用都抛出取消、每次只让底层close一次，下一次关上，之后再调用不碰底层文件。

        参数: handle为要关闭的文件对象；raw为它的底层文件；failures为设定的失败次数。返回: None。异常: 断言失败。
        """
        for attempt in range(1, failures + 1):
            with self.assertRaises(KeyboardInterrupt):
                _close_file_handle(handle)
            self.assertEqual(raw.calls, attempt)
            self.assertFalse(raw.closed)
        _close_file_handle(handle)
        self.assertTrue(raw.closed and handle.closed)
        self.assertEqual(raw.calls, failures + 1)
        # 已经关好的文件再调用不做任何事。
        _close_file_handle(handle)
        self.assertEqual(raw.calls, failures + 1)

    def test_buffered_reader_retry_closes_raw(self):
        """带缓冲读取：底层close先失败两次，第三次调用关上（3.14起没有本函数时会一直开着）。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.raw('rb', 2)
        handle = io.BufferedReader(raw)
        self.assertEqual(handle.read(), b'abc\n')
        self.assert_retries_until_closed(handle, raw, 2)

    def test_text_reader_retry_closes_raw(self):
        """文本读取：底层在buffer.raw，同样先失败两次、第三次关上。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.raw('rb', 2)
        handle = io.TextIOWrapper(io.BufferedReader(raw), encoding='utf-8')
        self.assertEqual(handle.read(), 'abc\n')
        self.assert_retries_until_closed(handle, raw, 2)

    def test_unbuffered_file_retry(self):
        """无缓冲FileIO：没有缓冲层，直接由自己的close重试。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.raw('rb', 2)
        self.assert_retries_until_closed(raw, raw, 2)

    def test_buffered_writer_keeps_data_and_eventually_closes(self):
        """带缓冲写入：第一次调用失败时缓冲数据已经写盘，反复调用最终关上底层文件。

        3.14、3.15实测为两次取消后第三次关上；3.12实测在两次取消后还会由缓冲层多报一次ValueError
        （flush of closed file），下一次才关上，这是3.12自身的行为，所以这里只要求抛出的是这两类错误，
        并在至多五次调用内关上。参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.raw('wb', 2)
        handle = io.BufferedWriter(raw)
        handle.write(b'xyz')
        raised = []
        for _ in range(5):
            try:
                _close_file_handle(handle)
                break
            except (KeyboardInterrupt, ValueError) as error:
                raised.append(type(error).__name__)
                # 第一次失败前缓冲已写出：数据在盘上，不随关闭失败丢失。
                self.assertEqual(Path(raw.name).read_bytes(), b'xyz')
        self.assertTrue(raw.closed)
        self.assertEqual(raised[:2], ['KeyboardInterrupt', 'KeyboardInterrupt'])
        self.assertLessEqual(len(raised), 3)

    def test_closed_file_is_left_alone(self):
        """正常关闭只调用一次底层close，再调用本函数不重复关闭。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.raw('rb', 0)
        handle = io.BufferedReader(raw)
        self.assert_retries_until_closed(handle, raw, 0)


if __name__ == '__main__':
    unittest.main()
