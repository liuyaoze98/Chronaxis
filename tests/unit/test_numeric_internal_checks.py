"""检查数值数组的两条构造途径：公开构造完整检查，内部构造只核结构。

输入为手写的一维合成列，输出为unittest断言。公开NumericArray(...)无论开关
如何都逐值检查质量位、有效掩码、浮点有限和枚举编码；_array_from_checked_parts
在正常模式只检查类型、维度、dtype、长度、原码列和枚举域，测试模式
（CHRONAXIS_INTERNAL_CHECKS=1）与公开构造完全相同。_output和take走内部途径。
另在子进程中核对环境变量只在导入时读取。不读文件、不运行分析，也不作性能结论。
"""

# 子进程核对导入时读取环境变量，不改当前进程已导入模块的状态。
import os
import subprocess
import sys
# unittest报告实际失败；patch只临时替换模块开关，结束后恢复。
import unittest
from unittest.mock import patch
# NumPy构造明确dtype的输入列。
import numpy as np

# 被测模块：公开模型、内部构造及两处调用方。
from chronaxis.core import numeric_numpy as nn
from chronaxis.core.numeric_numpy import NumericArray, _array_from_checked_parts, _output
from chronaxis.core.types import SignalDType as D


def _parts(values, quality, dtype=D.FLOAT64, labels=(), code=None):
    """按值和质量生成构造参数，valid由quality == 0得到。

    参数: values为数值序列；quality为质量序列；dtype、labels、code同NumericArray。
    返回: (dtype, values, valid, quality, labels, code)元组，可直接展开传给两种构造。
    异常: 无；dtype不匹配时由被测构造报错。
    """
    reasons = np.array(quality, dtype=np.uint16)
    return dtype, np.array(values, dtype=nn.DTYPES[dtype]), reasons == 0, reasons, labels, code


# 只违反逐值不变量、结构完全合法的四种输入；公开构造各报一种ValueError。
CONTENT_FAULTS = {
    'unknown_quality_bit': (D.FLOAT64, np.array([1.0]), np.array([False]), np.array([1024], dtype=np.uint16), (), None),
    'valid_quality_mismatch': (D.FLOAT64, np.array([1.0]), np.array([True]), np.array([2], dtype=np.uint16), (), None),
    'valid_nonfinite_float': _parts([np.nan], [0]),
    'enum_code_out_of_range': _parts([5], [0], D.ENUM, ('off', 'on')),
}

# 结构错误：两种构造都必须报相同类型和文字的异常。
STRUCTURE_FAULTS = {
    'untyped_dtype': ('float64', np.array([1.0]), np.array([True]), np.array([0], dtype=np.uint16), (), None),
    'wrong_value_dtype': (D.INT64, np.array([1.0]), np.array([True]), np.array([0], dtype=np.uint16), (), None),
    'two_dimensional': (D.FLOAT64, np.array([[1.0]]), np.array([True]), np.array([0], dtype=np.uint16), (), None),
    'length_mismatch': (D.FLOAT64, np.array([1.0, 2.0]), np.array([True]), np.array([0], dtype=np.uint16), (), None),
    'enum_without_labels': _parts([0], [0], D.ENUM),
    'enum_duplicate_labels': _parts([0], [0], D.ENUM, ('on', 'on')),
    'labels_on_number': _parts([1.0], [0], D.FLOAT64, ('x',)),
    'code_on_number': _parts([1.0], [0], D.FLOAT64, (), NumericArray(*_parts([1], [0], D.INT64))),
}


class InternalConstructionTest(unittest.TestCase):
    """对照公开构造与内部构造在两种开关下的行为。"""

    def test_public_constructor_checks_content_in_both_modes(self):
        """公开构造不受开关影响，四种逐值错误始终报ValueError。"""
        for mode in (False, True):
            for name, parts in CONTENT_FAULTS.items():
                with self.subTest(mode=mode, fault=name), patch.object(nn, 'INTERNAL_CHECKS', mode):
                    with self.assertRaises(ValueError):
                        NumericArray(*parts)

    def test_internal_constructor_skips_content_scans_in_normal_mode(self):
        """正常模式下内部构造不扫描逐值不变量；这些不变量由调用方算法保证。"""
        with patch.object(nn, 'INTERNAL_CHECKS', False):
            for name, parts in CONTENT_FAULTS.items():
                with self.subTest(fault=name):
                    array = _array_from_checked_parts(*parts)
                    # 跳过检查不改变字段内容，只是不再报错。
                    np.testing.assert_array_equal(array.values, parts[1])
                    np.testing.assert_array_equal(array.quality, parts[3])

    def test_internal_constructor_matches_public_in_check_mode(self):
        """测试模式下内部构造与公开构造报相同的异常类型和文字。"""
        with patch.object(nn, 'INTERNAL_CHECKS', True):
            for name, parts in CONTENT_FAULTS.items():
                with self.subTest(fault=name):
                    with self.assertRaises(ValueError) as public:
                        NumericArray(*parts)
                    with self.assertRaises(ValueError) as internal:
                        _array_from_checked_parts(*parts)
                    self.assertEqual(str(internal.exception), str(public.exception))

    def test_structure_errors_match_public_in_both_modes(self):
        """结构错误在两种模式下都报出，异常类型与文字和公开构造相同。"""
        for mode in (False, True):
            for name, parts in STRUCTURE_FAULTS.items():
                with self.subTest(mode=mode, fault=name), patch.object(nn, 'INTERNAL_CHECKS', mode):
                    with self.assertRaises((TypeError, ValueError)) as public:
                        NumericArray(*parts)
                    with self.assertRaises(type(public.exception)) as internal:
                        _array_from_checked_parts(*parts)
                    self.assertEqual(str(internal.exception), str(public.exception))

    def test_valid_parts_build_identical_independent_readonly_arrays(self):
        """合法输入下两种构造字段相同，三列都是独立副本且只读。"""
        cases = (_parts([1.5, 0.0, -2.0], [0, 4, 0]),
                 _parts([3, 0], [0, 1], D.INT64),
                 _parts([1, 0], [0, 0], D.ENUM, ('off', 'on'), NumericArray(*_parts([7, 3], [0, 0], D.UINT64))))
        with patch.object(nn, 'INTERNAL_CHECKS', False):
            for parts in cases:
                with self.subTest(dtype=parts[0]):
                    public = NumericArray(*parts)
                    internal = _array_from_checked_parts(*parts)
                    self.assertIs(type(internal), NumericArray)
                    self.assertEqual((internal.dtype, internal.labels), (public.dtype, public.labels))
                    self.assertIs(internal.code, public.code)
                    for field, source in zip(('values', 'valid', 'quality'), parts[1:4]):
                        column = getattr(internal, field)
                        np.testing.assert_array_equal(column, getattr(public, field))
                        # 只读且不与调用者数组共享存储，调用者后续修改不影响结果。
                        self.assertFalse(column.flags.writeable)
                        self.assertFalse(np.shares_memory(column, source))
                    # 冻结数据类仍拒绝改字段。
                    with self.assertRaises(AttributeError):
                        internal.dtype = D.INT64

    def test_output_and_take_use_internal_path(self):
        """_output与take在正常模式只核结构，在测试模式逐值检查。"""
        nan_values = np.array([np.nan])
        valid_float = NumericArray(*_parts([1.0, 2.0], [0, 0]))
        with patch.object(nn, 'INTERNAL_CHECKS', False):
            # 构造一个违反有限性的内部结果，证明_output没有再扫描。
            self.assertTrue(np.isnan(_output(D.FLOAT64, nan_values, np.zeros(1, dtype=np.uint16)).values[0]))
            np.testing.assert_array_equal(valid_float.take(np.array([False, True])).values, [2.0])
            # 结构错误仍拦截：take结果不是一维。
            with self.assertRaises(TypeError):
                valid_float.take(np.array([[0]]))
        with patch.object(nn, 'INTERNAL_CHECKS', True):
            with self.assertRaises(ValueError):
                _output(D.FLOAT64, nan_values, np.zeros(1, dtype=np.uint16))


class EnvironmentSwitchTest(unittest.TestCase):
    """在新解释器中核对环境变量只按'1'打开测试模式。"""

    def _read_switch(self, value):
        """在子进程导入模块并返回开关值。

        参数: value为None表示删除变量，否则为变量文本。
        返回: 子进程打印的'True'或'False'。
        异常: 子进程失败时CalledProcessError传播。
        """
        environment = dict(os.environ)
        environment.pop('CHRONAXIS_INTERNAL_CHECKS', None)
        if value is not None:
            environment['CHRONAXIS_INTERNAL_CHECKS'] = value
        completed = subprocess.run(
            [sys.executable, '-B', '-c', 'import chronaxis.core.numeric_numpy as n; print(n.INTERNAL_CHECKS)'],
            env=environment, capture_output=True, text=True, check=True)
        return completed.stdout.strip()

    def test_switch_is_on_only_for_one(self):
        """未设置、'0'和其他文本都保持正常模式，只有'1'打开完整检查。"""
        for value, expected in ((None, 'False'), ('0', 'False'), ('true', 'False'), ('1', 'True')):
            with self.subTest(value=value):
                self.assertEqual(self._read_switch(value), expected)


if __name__ == '__main__':
    unittest.main()
