"""报文输出文件命名（FRAME-CONVERT-01/B2）的单元测试。

2026-12-15 | [school] liuyaoze。
覆盖: results.frame_names的name_template（核对名字与占位符）、fill_name（填占位符、加扩展名）、unique_names（重名）；
    分析配置outputs.can_frames.name必填、按场景限定占位符、分开写出时多个源文件必须有{source}。
输入: 计划部分用教学例配置（会读例子的DBC补信号元数据），多个源文件时其余为假路径；不读写日志文件。预期依据: 方案第五版“命名参数”一节。
"""

import tempfile
import unittest
from pathlib import Path

from chronaxis.configuration.yaml_parser import parse_yaml
from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.plan import AnalysisPlan
from chronaxis.results.frame_names import fill_name, name_template, unique_names

EXAMPLES = Path(__file__).resolve().parents[2] / 'Docs' / 'Current' / 'examples'  # 教学例配置及配套数据。


class NameTemplateTests(unittest.TestCase):
    """name_template与fill_name：允许的写法、扩展名、占位符和不允许的字符。"""

    def test_plain_names_and_extension(self):
        """不带扩展名时原样返回；写了与格式一致的扩展名（不分大小写）时去掉；不一致时报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(name_template('充电全程', 'asc'), '充电全程')
        self.assertEqual(name_template('充电全程.ASC', 'asc'), '充电全程')
        self.assertEqual(name_template('a.b', 'blf'), 'a.b')
        with self.assertRaises(ValueError) as caught:
            name_template('充电全程.blf', 'asc')
        self.assertIn('does not match the export format', str(caught.exception))
        self.assertEqual(fill_name('充电全程', 'asc'), '充电全程.asc')

    def test_placeholders_by_scene(self):
        """占位符只能用这个场景允许的；必须的占位符缺少时报错；不认识的占位符和多余的花括号报错。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(name_template('{source}_接续', 'asc', allowed=('source',), required=('source',)), '{source}_接续')
        self.assertEqual(fill_name('{source}_接续', 'asc', source='can_2'), 'can_2_接续.asc')
        self.assertEqual(fill_name('{window}_{n}', 'blf', window='故障', n=3), '故障_3.blf')
        cases = [
            ('{source}', (), (), 'Placeholder {source} cannot be used here'),
            ('{range}', ('source',), (), 'Placeholder {range} cannot be used here'),
            ('{时间}', ('source',), (), 'Unknown placeholder'),
            ('a{', ('source',), (), 'Braces in a file name are only for placeholders'),
            ('全程', ('source',), ('source',), 'must contain {source}'),
        ]
        for value, allowed, required, message in cases:
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    name_template(value, 'asc', allowed=allowed, required=required)
                self.assertIn(message, str(caught.exception))

    def test_bad_characters_and_length(self):
        """Windows文件名不允许的字符、空名、“.”“..”、以空格或句点结尾时报错；加扩展名超过128个字符时报错。
        参数: 无。返回: None。异常: 断言失败。"""
        for value in ('', '  ', 'a/b', 'a\\b', 'a:b', 'a*b', 'a?b', 'a"b', 'a<b', 'a|b', '..', 'a.', 'a '):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    name_template(value, 'asc')
        with self.assertRaises(ValueError):
            name_template(3, 'asc')
        self.assertEqual(fill_name('x' * 124, 'asc'), 'x' * 124 + '.asc')
        with self.assertRaises(ValueError) as caught:
            fill_name('x' * 125, 'asc')
        self.assertIn('is longer than 128 characters', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            fill_name('{source}', 'asc', source='a:b')
        self.assertIn('characters not allowed in file names', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            fill_name('{window}', 'asc')
        self.assertIn('has nothing to fill in here', str(caught.exception))

    def test_unique_names(self):
        """只差大小写也算重名，报错列出两个来处。参数: 无。返回: None。异常: 断言失败。"""
        unique_names(['a.asc', 'b.asc'], ['甲', '乙'])
        with self.assertRaises(ValueError) as caught:
            unique_names(['Run.asc', 'run.asc'], ['甲', '乙'])
        self.assertIn('甲 and 乙', str(caught.exception))


class PlanNameTests(unittest.TestCase):
    """分析配置里的outputs.can_frames.name：必填、按导出范围与split限定占位符。

    配置取自教学例export-can-minimal.yaml（整会话）与export-can-all-windows.yaml（全部窗口），只改can_frames与来源文件；
    计划阶段不读日志，多个源文件时其余路径指向临时目录里的假文件名。
    """

    def setUp(self):
        """建立临时目录放假文件名。参数: 无。返回: None。异常: 无。"""
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self.folder.cleanup()

    def config(self, frames: dict, files: int = 1, example: str = 'export-can-minimal.yaml') -> dict:
        """读教学例并替换导出设置。参数: frames (dict): can_frames的内容（format取asc）；files (int): 源文件个数；
        example (str): 教学例文件名。返回: 配置dict，路径已写成绝对路径。异常: 读取或YAML错误。"""
        raw, _ = parse_yaml((EXAMPLES / example).read_text(encoding='utf-8'), str(EXAMPLES / example))
        source = raw['sources'][0]
        first = str(EXAMPLES / source['paths'])
        source['paths'] = [first] + [str(self.root / f'can_{i}.asc') for i in range(2, files + 1)]
        source['dbc_by_channel'] = {key: str(EXAMPLES / value) for key, value in source['dbc_by_channel'].items()}
        scope = raw['outputs']['can_frames'].get('scope')
        raw['outputs']['can_frames'] = dict(format='asc', **({'scope': scope} if scope else {}), **frames)
        return raw

    def error(self, frames: dict, files: int = 1, example: str = 'export-can-minimal.yaml') -> PlanValidationError:
        """建立计划并取得报错。参数: 同config。返回: 捕获的PlanValidationError。异常: 断言失败（没有报错时）。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.config(frames, files, example), base_dir=EXAMPLES)
        return caught.exception

    def plan(self, frames: dict, files: int = 1, example: str = 'export-can-minimal.yaml') -> AnalysisPlan:
        """建立计划。参数: 同config。返回: AnalysisPlan。异常: 计划错误。"""
        return AnalysisPlan.from_dict(self.config(frames, files, example), base_dir=EXAMPLES)

    def test_name_is_required(self):
        """不写name时报错，位置是$.outputs.can_frames.name，并举例怎样写。参数: 无。返回: None。异常: 断言失败。"""
        error = self.error({})
        self.assertIn('$.outputs.can_frames.name', str(error))
        self.assertIn('without extension', str(error))

    def test_session_scope_names(self):
        """整会话：合成一个文件时不能用{source}；split为true且有多个源文件时必须有{source}；单个源文件时可以不写。
        省略split时为false。参数: 无。返回: None。异常: 断言失败。"""
        plan = self.plan({'name': '充电全程'}, files=3)
        self.assertFalse(plan.outputs.can_frames.spec.split)
        self.assertEqual(plan.outputs.can_frames.spec.name, '充电全程')
        self.assertIn('Placeholder {source} cannot be used here', str(self.error({'name': '{source}'}, files=3)))
        self.assertIn('must contain {source}', str(self.error({'name': '全程', 'split': True}, files=3)))
        self.plan({'name': '全程', 'split': True}, files=1)
        self.plan({'name': '{source}_接续', 'split': True}, files=3)
        self.assertIn('Placeholder {window} cannot be used here', str(self.error({'name': '{window}'})))
        self.assertIn('Placeholder {range} cannot be used here', str(self.error({'name': '{range}'})))

    def test_segment_scope_names(self):
        """按窗口导出：可以用{window}与{n}，不强制；名字过长按最长的窗口名与片段号试填后报错。参数: 无。返回: None。异常: 断言失败。"""
        windows = 'export-can-all-windows.yaml'
        self.plan({'name': '{window}_{n}'}, example=windows)
        self.plan({'name': '片段'}, example=windows)
        error = self.error({'name': 'x' * 118 + '{window}_{n}'}, example=windows)
        self.assertIn('is longer than 128 characters', str(error))


if __name__ == '__main__':
    unittest.main()
