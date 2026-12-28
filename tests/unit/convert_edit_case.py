"""CAN-TOOLS-04：按取值表改写的整条转换测试共用的办法——写配置、运行、逐帧核对、与逐帧导出对照、核对报错。

2026-12-22 | [school] liuyaoze。由test_convert_edit_points移出，供它与test_convert_edit_tables（取值文件）共用。
数据: frame_edit_data的合成DBC与ASC，每个测试各写一份在临时目录里。a.asc里通道1的0x1E5在0、1、2、3秒各一帧，3.5秒有一帧只有4个字节；
    0x2AE在0.25秒起每0.5秒一帧共7帧。
"""

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import re
import tempfile
import unittest

import frame_edit_data as data

from chronaxis.can_convert import convert_can_files
from chronaxis.can_convert_signals import read_signal_options
from chronaxis.cli import main
from chronaxis.core.models import Interval
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.frame_exports import FrameExportSpec, export_can_frames
from chronaxis.sources.asc import ASCRead, ASCSpec

PV = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}  # 第0、1字节，Intel无符号16位，系数0.1，范围0至6553.5 V。
MODE = {'frame_id': '0x1E5', 'signal': 'Mode'}  # 第4字节低4位，取值表0=Idle、1=Charging、2=Discharging、15=Invalid。
BMS = ('0.000000', '1.000000', '2.000000', '3.000000', '3.500000')  # 通道1的0x1E5五帧的时间。
VCU = ('0.250000', '0.750000', '1.250000', '1.750000', '2.250000', '2.750000', '3.250000')  # 0x2AE七帧的时间。
V1 = [[1, 350], [3, 420]]  # V1等用的两个点：1秒350 V、3秒420 V。
V1_BYTES = {'1.000000': 'AC 0D', '2.000000': '0A 0F', '3.000000': '68 10'}  # V1的预期：350、385、420 V（码3500、3850、4200）的第0、1字节。


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


def data_of(line: str) -> str:
    """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 大写，例如'A0 0F 83 FF A0 41 50 91'。异常: 无。"""
    parts = line.split()
    return ' '.join(parts[6:6 + int(parts[5], 16)]).upper()


def original(frame_id: str, time: str) -> str:
    """原文件里一帧的数据字节。参数: frame_id (str): 例如'1E5'；time (str): 时间文字。返回: 例如'AC 0F 83 FF'。异常: StopIteration为没有这一帧。"""
    return next(data_of(line) for line in data.ASC_TEXT.splitlines() if line.split()[:3] == [time, '1', frame_id])


class ConvertEditCase(unittest.TestCase):
    """一个测试一个临时目录；没有测试方法，由各测试类继承。"""

    def setUp(self):
        """建临时目录，写入DBC与ASC。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def config(self, edits: 'list | None', *, paths: object = 'a.asc', frames: 'dict | None' = None, dbc: bool = True, **extra) -> Path:
        """写一份转换配置。

        参数: edits (list | None): outputs.can_frames.edits，None表示不改写；paths (object): 来源的paths；frames (dict | None): 并进outputs.can_frames的其余项；
            dbc (bool): 有改写时写不写dbc_by_channel；extra: 配置顶层的其余项。
        返回: 配置文件路径。异常: OSError。
        """
        source, can_frames = dict(paths=paths), {'name': 'out', **(frames or {})}
        if edits is not None:
            can_frames['edits'] = edits
            if dbc:
                source['dbc_by_channel'] = {'1': 'accept.dbc'}
        self.serial += 1
        path = self.root / f'config_{self.serial}.json'
        path.write_text(json.dumps(dict(sources=[source], outputs=dict(can_frames=can_frames), **extra)), encoding='utf-8')
        return path

    def convert(self, edits: 'list | None', **options) -> 'ConvertResult':
        """写一份转换配置并运行。参数: edits (list | None): 改写；options: 见config。返回: ConvertResult。异常: 运行错误原样传出。"""
        path = self.config(edits, **options)
        return convert_can_files(path, self.root / f'out_{self.serial}')

    def by_frames(self, edits: list, frames: 'dict | None' = None, spans: tuple = ()) -> tuple:
        """用逐帧导出写一遍同样的改写（FrameEditSet.apply_frame）。

        参数: edits (list): 改写（不含ranges）；frames (dict | None): 校正用的项；spans (tuple): 只改这几段时间（离第一帧的秒数），空元组表示不限。
        返回: (各行的数据字节, 各条改写的计数)。异常: 运行错误原样传出。
        """
        records = list(ASCRead(ASCSpec(self.root / 'a.asc'), ResourceBudget(), retain_original=False, retain_source_time=True))
        first = records[0].time_ns
        _, signals = read_signal_options({'1': 'accept.dbc'}, {'can_frames': dict(frames or {}, edits=self.with_ranges(edits, spans))}, self.root)
        intervals = tuple((first + int(start * 10**9), first + int(stop * 10**9)) for start, stop in spans)
        begin = records[0].source_time_ns  # 第一帧在文件记录的时间里是多少，时间段的起点按它换算。
        # 写取值文件的一条成为几条改写，所以按读出来的条数给出时间段。
        count = len(signals.edits)
        edit_set = signals.edit_set((intervals,) * count, (tuple(begin + int(start * 10**9) for start, _ in spans),) * count)
        self.serial += 1
        folder = self.root / f'frames_{self.serial}'
        manifest = export_can_frames(records, FrameExportSpec(split=False, name='out'), Interval(first, records[-1].time_ns), folder, ResourceBudget(),
                                     source='can', device_label='test', include_end=True, edits=edit_set)
        path = next(Path(item) for item in [*folder.rglob('*.asc')])
        self.assertIsNotNone(manifest)
        return [data_of(line) for line in frame_lines(path)], [item.record() for item in edit_set.stats]

    @staticmethod
    def with_ranges(edits: list, spans: tuple) -> list:
        """给每条改写写上时间段。参数: edits (list): 改写；spans (tuple): 离第一帧的秒数((起, 止), ...)，空元组表示不写。返回: 新的改写列表。异常: 无。"""
        return [dict(item, ranges=[{'start': f'a.asc@{start}', 'end': f'a.asc@{stop}'} for start, stop in spans]) for item in edits] if spans else edits

    def check(self, edits: list, frame_id: str, expected: dict, *, frames: 'dict | None' = None, spans: tuple = (), **counts) -> dict:
        """跑一次转换，核对只有预期的帧变了、变成预期的字节，再与逐帧导出对照。

        参数: edits (list): 改写；frame_id (str): 被改报文的ID，例如'1E5'；expected (dict): {时间文字: 改后整帧的数据字节}，写的是全部与原文件不同的帧；
            frames (dict | None): 并进outputs.can_frames的其余项；spans (tuple): 改写的时间段（离第一帧的秒数，写成ranges），空元组表示不写；
            counts: 第一条改写的预期计数，没写的跳过项应为0。
        返回: 第一条改写的计数记录。异常: 断言失败。
        """
        result = self.convert(self.with_ranges(edits, spans), frames=frames)
        before, after = data.ASC_TEXT.splitlines(), result.files[0].read_text(encoding='ascii').splitlines()
        before, after = [line for line in before if re.match(r'^\s*\d+\.\d+ ', line)], frame_lines(result.files[0])
        self.assertEqual(len(after), len(before))
        changed = {line.split()[0]: line for line, old in zip(after, before) if line != old}
        self.assertEqual({key: data_of(line) for key, line in changed.items()}, expected)
        # 变了的行只有数据字节的字符不同，行的其余文字与原行逐字相同。
        for line, old in zip(after, before):
            self.assertEqual(line, old.replace(data_of(old), data_of(line)))
            self.assertTrue(line == old or line.split()[2] == frame_id)
        frames_record = result.details['edits'][0]['frames']
        # 波形的计数里没有“表以外”“空点”这两项，另有“起点之前”（CAN-TOOLS-04/C1）；相加、相乘时另有“原值无效”“原值超出范围”（C2）。
        for key in ('hit', 'changed', 'unchanged', 'outside_table', 'empty_point', 'before_start', 'original_invalid', 'original_out_of_range', 'other_branch', 'not_only_if', 'too_short', 'overridden', 'clamped'):
            self.assertEqual(frames_record.get(key, 0), counts.get(key, 0), key)
        self.assertEqual(frames_record['hit'], sum(frames_record.get(key, 0) for key in ('changed', 'unchanged', 'outside_table', 'empty_point', 'before_start', 'original_invalid', 'original_out_of_range',
                                                                                        'other_branch', 'not_only_if', 'too_short')))
        payloads, records = self.by_frames(edits, frames, spans)
        self.assertEqual(payloads, [data_of(line) for line in after])
        self.assertEqual(records, [item['frames'] for item in result.details['edits']])
        return frames_record

    def voltages(self, heads: dict) -> dict:
        """由第0、1字节写出0x1E5整帧的预期。参数: heads (dict): {时间文字: 第0、1字节}。返回: {时间文字: 整帧数据}，其余字节照原文件。异常: 无。"""
        return {time: head + original('1E5', time)[5:] for time, head in heads.items()}

    def rejected(self, edit: dict, path: str, *texts, **options) -> str:
        """一条应当在检查配置时报错的改写：核对位置与说明、命令行退出码2、什么也不写。

        参数: edit (dict): 改写；path (str): 报错位置里edits[0]以后的部分；texts: 报错里应有的文字；options: 见config。
        返回: 报错全文。异常: 断言失败。
        """
        config = self.config([edit], **options)
        output = self.root / f'out_{self.serial}'
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files(config, output)
        self.assertEqual(caught.exception.path, '$.outputs.can_frames.edits[0]' + path)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(output)]), 2)
        for text in texts:
            self.assertIn(text, printed.getvalue())
        self.assertFalse(output.exists() and any(output.iterdir()), 'nothing may be written')
        return printed.getvalue()

    def speeds(self, heads: tuple) -> dict:
        """由第0、1字节写出0x2AE各帧的预期。参数: heads (tuple): 从0.25秒起各帧的第0、1字节，不改的写None。返回: {时间文字: 整帧数据}。异常: 无。"""
        return {time: head + original('2AE', time)[5:] for time, head in zip(VCU, heads) if head is not None}

    def two_volumes(self) -> list:
        """写出日期行晚10秒的第二卷b.asc（内容与a.asc相同）。参数: 无。返回: 两卷的文件名列表。异常: OSError。"""
        (self.root / 'b.asc').write_text(data.ASC_TEXT.replace('03:59:06.000 pm', '03:59:16.000 pm'), encoding='ascii')
        return ['a.asc', 'b.asc']
