"""报文文件种类的判断，以及各处遇到没有列出的种类时明确报错、不当成BLF读（MF4-01/A1）。

职责: 核对frame_kinds的三个函数；用一个假的种类名核对读首末帧、取时间换算、挪动分卷、建扫描器、写出五步都报错。
输入: 只在临时目录里写一个很小的ASC文件。约束: 原有ASC、BLF、CSV的行为由各自的既有测试核对，这里不重复。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from chronaxis import can_convert_ranges
from chronaxis.results import direct_frame_export, frame_exports
from chronaxis.sources import file_follow, frame_kinds
from chronaxis.sources.asc import ASCSpec
from chronaxis.sources.blf import BLFSpec

ASC = ('date Fri Jul 03 03:59:06.000 pm 2026\nbase hex  timestamps absolute\ninternal events logged\n'
       'Begin TriggerBlock Fri Jul 03 03:59:06.000 pm 2026\n   0.500000 1  100             Rx   d 2 01 02\nEnd TriggerBlock\n')


class FrameKindTests(unittest.TestCase):
    """种类判断与没有列出的种类。状态: root为临时目录，asc为其中的ASC文件。"""

    def setUp(self):
        """建临时目录与一个ASC文件。参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.asc = Path(folder.name) / 'a.asc'
        self.asc.write_text(ASC, encoding='utf-8')

    def test_kinds(self):
        """声明与扩展名各认出对应的种类；不认识的声明、扩展名报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(frame_kinds.frame_kind(ASCSpec(self.asc)), 'asc')
        self.assertEqual(frame_kinds.frame_kind(BLFSpec(Path('b.blf'))), 'blf')
        self.assertEqual([frame_kinds.path_kind(Path(name)) for name in ('a.asc', 'A.ASC', 'b.Blf', 'c.mf4', 'd.MDF')], ['asc', 'asc', 'blf', 'mdf', 'mdf'])
        with self.assertRaises(TypeError):
            frame_kinds.frame_kind(object())
        for name in ('c.csv', 'c.dat', 'c'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                frame_kinds.path_kind(Path(name))

    def test_unlisted_input_kind_is_an_error(self):
        """读取一侧：种类没有列出时报错，不去按BLF打开。参数: 无。返回: None。异常: 断言失败。"""
        spec = ASCSpec(self.asc)
        edge = file_follow.file_edges(spec)
        calls = {file_follow: (lambda: file_follow.file_edges(spec), lambda: file_follow.read_edges(spec),
                               lambda: file_follow._moved(spec, edge, 1)),
                 frame_kinds: (lambda: can_convert_ranges._clock(spec, None),)}
        for module, steps in calls.items():
            for step in steps:
                with mock.patch.object(module, 'frame_kind', return_value='new'), self.assertRaisesRegex(RuntimeError, "no branch for the frame file format 'new'"):
                    step()

    def test_unlisted_output_format_is_an_error(self):
        """写出一侧：格式没有列出时报错，不去写成BLF。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual([direct_frame_export._output_kind(name) for name in ('asc', 'csv', 'blf', 'mf4')],
                         [tuple(place == index for place in range(4)) for index in range(4)])
        with self.assertRaisesRegex(RuntimeError, "'new'"):
            direct_frame_export._output_kind('new')
        # 逐帧导出不写CSV：以前会当成BLF去写，现在报错并且不留下目录。
        from chronaxis.core.models import Interval
        from chronaxis.results.budget import ResourceBudget
        target = self.asc.parent / 'out'
        with self.assertRaisesRegex(RuntimeError, "'csv'"):
            frame_exports.export_can_frames(iter(()), frame_exports.FrameExportSpec('csv', name='o'), Interval(0, 1), target, ResourceBudget(),
                                            source='bus', device_label='school')
        self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
