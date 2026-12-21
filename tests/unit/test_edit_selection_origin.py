"""CAN-TOOLS-03/D3：改写的when引用设了门槛的持续条件规则时必须写selection_origin（决定第36项）。

2026-12-20 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC；c.asc与test_analysis_edits相同（a.asc去掉3.5秒的短帧、末尾加一帧4秒的0x700作会话终点），
    在临时目录里生成。通道1的0x1E5在0、1、2、3秒各一帧，Mode依次为0、1、2、7。规则hold的条件是mode >= 1：
    1秒起成立，到会话终点仍成立，活动是[1, 4)。改写都是把pack_voltage写成0（第0、1字节变成00 00），不打开校正。
真值依据: 方案第十三节第15小节的手算表S1至S10（主会话先手算；这里逐字节断言，不从程序结果反推）：
    规则设了门槛（minimum_duration大于0，或比较为>）且被改写的when: {rule}引用、没写selection_origin时，计划检查报错，
    位置$.rules[i].selection_origin、类别missing_field，判断条件与计算项的scope.rule相同；一条规则只报一条。
    经窗口引用、规则没被引用、不设门槛（0秒且>=）时不要求；只被计算引用时报错文字与原来逐字相同。
"""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import re
import tempfile
import unittest

import frame_edit_data as data

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

SIGNALS = [dict(name='mode', field=dict(frame_id='0x1E5', signal='Mode'), valid_for='1.5s'),
           dict(name='pack_voltage', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1.5s')]  # 手算表里的两个信号。
ZERO = [dict(signal='pack_voltage', value=0, when=dict(rule='hold'))]  # 各例共用的改写：hold活动期间把pack_voltage写成0。
F0, F1, F2, F3 = (('0.000000', '00 00 83 FF A0 41 50 91'), ('1.000000', '00 00 83 FF A1 41 51 8E'),
                  ('2.000000', '00 00 83 FF A2 41 52 8B'), ('3.000000', '00 00 83 FF A7 41 53 84'))  # 0x1E5四帧改后的字节。
ORIGINS = 'onset starts when the condition first holds, confirmed starts when it is confirmed'  # 各种报错文字共用的结尾。
HINT = 'add selection_origin: onset or selection_origin: confirmed to this rule'  # 沿用原来的hint。


def hold(minimum: str, comparison: str, origin: 'str | None' = None) -> dict:
    """组规则hold。参数: minimum (str): minimum_duration；comparison (str): duration_comparison；
    origin (str | None): selection_origin，None表示不写。返回: 规则dict。异常: 无。"""
    rule = dict(name='hold', rule_type='condition_duration', condition='mode >= 1', minimum_duration=minimum, duration_comparison=comparison)
    if origin is not None:
        rule['selection_origin'] = origin
    return rule


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


def data_of(line: str) -> str:
    """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 例如'00 00 83 FF A1 41 51 8E'。异常: 无。"""
    parts = line.split()
    return ' '.join(parts[6:6 + int(parts[5], 16)])


def problems(error: PlanValidationError) -> list:
    """取出一次计划检查的全部报错。参数: error (PlanValidationError): 捕获的异常。返回: 各条报错的列表。异常: 无。"""
    return list(error._diagnostics or (error,))


class EditSelectionOriginTests(unittest.TestCase):
    """改写引用设了门槛的规则时必写起点；不要求的情形照常改写；与计算项共用一条报错。"""

    def setUp(self):
        """建临时目录并写入DBC与c.asc。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith('   3.500000')]
        lines.insert(lines.index('End TriggerBlock'), '   4.000000 1  700             Rx   d 8 00 00 00 00 00 00 00 00')
        (self.root / 'c.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, rule: dict, edits: 'list | None' = ZERO, windows: tuple = (), calculations: tuple = (), **frames) -> dict:
        """组一份分析配置。参数: rule (dict): 规则hold；edits (list | None): outputs.can_frames.edits，None表示不改写；
        windows (tuple): 窗口配置；calculations (tuple): 计算项；frames: 并进outputs.can_frames的其余项。返回: 配置dict。异常: 无。"""
        can_frames = dict({'format': 'asc', 'name': 'out'}, **frames)
        if edits is not None:
            can_frames['edits'] = edits
        made = dict(config_version=4, dataset=dict(name='edits'), sources=[dict(paths=['c.asc'], dbc_by_channel={'1': 'accept.dbc'})],
                    signals=SIGNALS, rules=[rule], windows=list(windows), outputs=dict(can_frames=can_frames))
        if calculations:
            made['calculations'] = list(calculations)
        return made

    def refused(self, config: dict) -> list:
        """编译一份应被拒绝的配置。参数: config (dict): 配置。返回: 各条报错的列表。异常: 没报错时断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config, base_dir=self.root)
        return problems(caught.exception)

    def only_origin_error(self, config: dict) -> PlanValidationError:
        """编译应只报一条起点报错的配置。参数: config (dict): 配置。返回: 那一条报错。异常: 断言失败。"""
        found = self.refused(config)
        self.assertEqual([(item.path, item.code) for item in found], [('$.rules[0].selection_origin', 'missing_field')])
        self.assertEqual(found[0].hint, HINT)
        return found[0]

    def run_plan(self, config: dict) -> list:
        """运行一份分析配置。参数: config (dict): 配置。返回: 导出的ASC文件列表。异常: 计划或运行错误原样传出。"""
        self.serial += 1
        plan = AnalysisPlan.from_dict(config, base_dir=self.root)
        with AnalysisRunner().run(plan, work_dir=self.root / f'work_{self.serial}') as result:
            manifest = result.write(self.root / f'out_{self.serial}')
        return sorted(Path(manifest.manifest_path).parent.glob('exports_*/export-*/out*.asc'))

    def changed(self, rule: dict, edits: list = ZERO, windows: tuple = ()) -> dict:
        """运行带改写与不带改写的两份配置，逐行比较。参数: rule (dict): 规则hold；edits (list): 改写；windows (tuple): 窗口。
        返回: {行时间文字: 改后的数据字节}，只含不同的行。异常: 断言失败。"""
        before = frame_lines(self.run_plan(self.config(rule, None, windows))[0])
        after = frame_lines(self.run_plan(self.config(rule, edits, windows))[0])
        self.assertEqual(len(before), len(after))
        return {line.split()[0]: data_of(line) for line, old in zip(after, before) if line != old}

    def cli(self, *arguments: str) -> tuple:
        """在本进程里运行命令行。参数: arguments (str): 命令与参数。返回: (退出码, 屏幕输出与报错合起来的文字)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(arguments))
        return code, out.getvalue() + err.getvalue()

    def test_s1_s6_threshold_needs_origin(self):
        """S1：1.5s、>=，没写起点，when: {rule: hold}——报一条，文字点到规则hold、edit 1，说明onset、confirmed各是什么；
        S6：0s、>（确认晚于开始）——同样报错。参数: 无。返回: None。异常: 断言失败。"""
        expected = ('edit 1 changes frames only while rule hold is active (when: {rule: hold}), and where each activity starts '
                    'changes which frames are edited, so write selection_origin: ' + ORIGINS)
        for rule in (hold('1.5s', '>='), hold('0s', '>')):
            with self.subTest(rule=rule):
                self.assertEqual(self.only_origin_error(self.config(rule)).message, expected)

    def test_s1_run_validate_explain(self):
        """S1在run、validate、explain三个命令里都以2退出、报同一条；run不建结果目录。参数: 无。返回: None。异常: 断言失败。"""
        import json
        path = self.root / 'S1.json'
        path.write_text(json.dumps(self.config(hold('1.5s', '>='))), encoding='utf-8')
        output = self.root / 'result'
        for arguments in (('run', str(path), '--output', str(output)), ('validate', str(path)), ('explain', str(path))):
            with self.subTest(command=arguments[0]):
                code, text = self.cli(*arguments)
                self.assertEqual(code, 2, text)
                self.assertIn('$.rules[0].selection_origin', text)
                self.assertIn('edit 1 changes frames only while rule hold is active', text)
        self.assertFalse(output.exists())

    def test_s10_calculation_and_edit_share_one_error(self):
        """S10：同S1的规则，另有计算项held（sample_mean，scope: {rule: hold}）——只报一条，文字里held与edit 1都点到。
        参数: 无。返回: None。异常: 断言失败。"""
        held = dict(name='held', expr='pack_voltage', operation='sample_mean', scope=dict(rule='hold'))
        error = self.only_origin_error(self.config(hold('1.5s', '>='), calculations=(held,)))
        self.assertEqual(error.message, 'rule hold is counted per event by calculations held, and edit 1 changes frames only while rule hold '
                                        'is active (when: {rule: hold}); where each activity starts changes both the results and which frames '
                                        'are edited, so write selection_origin: ' + ORIGINS)

    def test_calculation_only_text_unchanged(self):
        """只被计算引用（没有改写）时报错文字与原来逐字相同。参数: 无。返回: None。异常: 断言失败。"""
        held = dict(name='held', expr='pack_voltage', operation='sample_mean', scope=dict(rule='hold'))
        error = self.only_origin_error(self.config(hold('1.5s', '>='), None, calculations=(held,)))
        self.assertEqual(error.message, 'rule hold is counted per event by calculations held, and the statistics start changes the results, '
                                        'so write selection_origin: ' + ORIGINS)

    def test_several_edits_are_listed(self):
        """三条改写里第1、3条用when: {rule: hold}、第2条没写when——只报一条，文字写edits 1, 3。参数: 无。返回: None。异常: 断言失败。"""
        edits = [ZERO[0], dict(field=dict(frame_id='0x2AE', signal='VehSpd'), value=0),
                 dict(field=dict(frame_id='0x2AE', signal='Torque'), value=0, when=dict(rule='hold'))]
        error = self.only_origin_error(self.config(hold('1.5s', '>='), edits))
        self.assertTrue(error.message.startswith('edits 1, 3 change frames only while rule hold is active (when: {rule: hold})'), error.message)

    def test_outputs_error_adds_no_origin_error(self):
        """outputs那一段解析失败（改写写了不存在的信号）时按没有改写引用处理：只报outputs里的错，不再报起点。
        参数: 无。返回: None。异常: 断言失败。"""
        found = self.refused(self.config(hold('1.5s', '>='), [dict(signal='no_such', value=0, when=dict(rule='hold'))]))
        paths = [item.path for item in found]
        self.assertTrue(paths and all(path.startswith('$.outputs') for path in paths), paths)

    def test_s2_s3_written_origin(self):
        """S2：写onset——改1、2、3秒三帧；S3：写confirmed——2.5秒确认，只改3秒一帧。参数: 无。返回: None。异常: 断言失败。"""
        self.assertEqual(self.changed(hold('1.5s', '>=', 'onset')), dict([F1, F2, F3]))
        self.assertEqual(self.changed(hold('1.5s', '>=', 'confirmed')), dict([F3]))

    def test_s7_s8_s9_not_required(self):
        """S7：只经窗口around（围绕hold的整段活动，pre、post为0s）引用——不报错，改1、2、3秒三帧；
        S8：改写不写when（规则没被引用）——不报错，改0、1、2、3秒四帧；S9：0s、>=（不设门槛）——不报错，改1、2、3秒三帧；
        另核对导出（scope按围绕hold的窗口取范围，导出没有scope: {rule}的写法）仍可省略起点。参数: 无。返回: None。异常: 断言失败。"""
        window = dict(name='around', rule='hold', anchor='activity', pre='0s', post='0s', merge='none')
        self.assertEqual(self.changed(hold('1.5s', '>='), [dict(signal='pack_voltage', value=0, when=dict(window='around'))], (window,)),
                         dict([F1, F2, F3]))
        self.assertEqual(self.changed(hold('1.5s', '>='), [dict(signal='pack_voltage', value=0)]), dict([F0, F1, F2, F3]))
        self.assertEqual(self.changed(hold('0s', '>=')), dict([F1, F2, F3]))
        AnalysisPlan.from_dict(self.config(hold('1.5s', '>='), None, (window,), scope=dict(window='around')), base_dir=self.root)


if __name__ == '__main__':
    unittest.main()
