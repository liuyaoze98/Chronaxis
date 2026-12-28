"""分析配置里的改写（outputs.can_frames.edits）的测试共用的办法——组配置、运行、与不改写的导出逐行比较。

2026-12-22 | [school] liuyaoze。由test_analysis_edits移出，供它与test_analysis_edit_values（CAN-TOOLS-04/D1）共用。
数据: frame_edit_data的合成DBC与ASC；c.asc是a.asc去掉3.5秒的短帧、末尾加一帧4秒的0x700作会话终点。
"""

import json
from pathlib import Path
import re
import tempfile
import unittest

import frame_edit_data as data

from chronaxis import AnalysisPlan, AnalysisRunner

SIGNALS = [dict(name='mode', field=dict(frame_id='0x1E5', signal='Mode'), valid_for='1.5s'),
           dict(name='pack_voltage', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1.5s')]  # 手算表里的两个信号。
RULES = {'on': dict(name='on', rule_type='condition_duration', condition='mode >= 1', minimum_duration='0s', duration_comparison='>='),
         'mid': dict(name='mid', rule_type='condition_duration', condition='mode >= 1 and mode <= 2', minimum_duration='0s', duration_comparison='>='),
         'late': dict(name='late', rule_type='condition_duration', condition='mode >= 0 and time >= "2026-07-03 15:59:07.5"',
                      minimum_duration='0s', duration_comparison='>='),
         'edge': dict(name='edge', rule_type='rising_edge', condition='mode >= 2'),
         'high': dict(name='high', rule_type='condition_duration', condition='pack_voltage > 401.25', minimum_duration='0s', duration_comparison='>=')}
AFTER = dict(name='after', rule='edge', anchor='point', pre='0s', post='1s', merge='none')  # P5的窗口：片段[2, 3)。


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


def data_of(line: str) -> str:
    """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 例如'00 00 83 FF A1 41 51 8E'。异常: 无。"""
    parts = line.split()
    return ' '.join(parts[6:6 + int(parts[5], 16)])


class AnalysisEditCase(unittest.TestCase):
    """一个测试一个临时目录；没有测试方法，由各测试类继承。"""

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

    def config(self, edits: 'list | None', rules: tuple = (), windows: tuple = (), **frames) -> dict:
        """组一份分析配置。参数: edits (list | None): outputs.can_frames.edits，None表示不改写；rules (tuple): 用到的规则名；
        windows (tuple): 窗口配置；frames: 并进outputs.can_frames的其余项。返回: 配置dict。异常: 无。"""
        can_frames = dict({'format': 'asc', 'name': 'out'}, **frames)
        if edits is not None:
            can_frames['edits'] = edits
        return dict(config_version=4, dataset=dict(name='edits'), sources=[dict(paths=['c.asc'], dbc_by_channel={'1': 'accept.dbc'})],
                    signals=SIGNALS, rules=[RULES[name] for name in rules], windows=list(windows), outputs=dict(can_frames=can_frames))

    def run_plan(self, config: dict) -> tuple:
        """运行一份分析配置。参数: config (dict): 配置。返回: (导出的帧文件列表, 运行清单dict)。异常: 运行错误原样传出。"""
        self.serial += 1
        plan = AnalysisPlan.from_dict(config, base_dir=self.root)
        with AnalysisRunner().run(plan, work_dir=self.root / f'work_{self.serial}') as result:
            manifest = result.write(self.root / f'out_{self.serial}')
        folder = Path(manifest.manifest_path).parent
        files = sorted(folder.glob('exports_*/export-*/out*.asc')) + sorted(folder.glob('exports_*/export-*/out*.blf'))
        return files, json.loads(Path(manifest.manifest_path).read_text(encoding='utf-8'))

    def changed(self, edits: list, rules: tuple = (), windows: tuple = (), **frames) -> dict:
        """运行带改写与不带改写的两份配置，逐行比较。

        参数: edits (list): 改写；rules (tuple): 规则名；windows (tuple): 窗口；frames: outputs.can_frames的其余项。
        返回: {行时间文字: 改后的数据字节}，只含不同的行。异常: 断言失败。
        """
        plain, _ = self.run_plan(self.config(None, rules, windows, **frames))
        edited, manifest = self.run_plan(self.config(edits, rules, windows, **frames))
        before, after = frame_lines(plain[0]), frame_lines(edited[0])
        self.assertEqual(len(before), len(after))
        self.last_manifest = manifest
        return {line.split()[0]: data_of(line) for line, old in zip(after, before) if line != old}
