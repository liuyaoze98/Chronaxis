"""CAN-TOOLS-04/F2（BUG-RANGE-002）：时间段只写终点时，从第一帧起到终点为止、不含终点，不再以程序异常退出。

2026-12-22 | [school] liuyaoze。
要核对的问题: 只写终点（命令行“~终点”，配置里只写end）时，转换的截取用int64最小值作占位的起点去建Interval，它到终点的长度放不进int64，
    以TimeOverflowError退出；改写的ranges把“没有起点”的None直接换成整数，以TypeError退出；比对的两边是同一个文件时，“文件名@秒数”被当成重名。
数据: frame_edit_data的合成ASC（日期行2026-07-03 15:59:06，22帧）与DBC，由它转成的BLF，以及同样时刻的原始报文CSV。2秒以前有12帧
    （0、0.1、0.2、0.25、0.3、0.4、0.6、0.75、1.0、1.1、1.25、1.75秒），2秒整那一帧不算。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第49小节的手算用例H1至H8；应当留下的行直接取自输入文件的原文。
覆盖: 转换的--range与配置ranges、按时长切小的起点、改写的ranges、解码导出的ranges、比对的--range；ASC、BLF与原始报文CSV（三种时间列）；
    只写起点与两端都写的段照旧；终点不晚于第一帧；一端不限而时间整体挪到0以前。
"""

from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

import frame_edit_data as data
import test_direct_csv as csvflow

from chronaxis.can_compare import compare_can_files
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

LINES = [line for line in data.ASC_TEXT.splitlines() if ' d ' in line]  # a.asc的22行报文。
BEFORE = LINES[:12]  # 2秒以前的12行。
VOLTAGE = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}  # 第0、1字节，Intel，系数0.1。
ENDS = ('{name}@2', '2026-07-03 15:59:08')  # 同一个终点的两种写法。


def frames(path: Path) -> list:
    """取出ASC文件里的报文行。参数: path (Path): ASC文件。返回: 文字行列表，去掉行尾空白。异常: OSError。"""
    return [line.rstrip() for line in path.read_text(encoding='ascii').splitlines() if ' d ' in line]


def cells(line: str) -> tuple:
    """取一行报文的时间、通道、报文ID与数据字节（BLF转回ASC时列宽不同，按内容比）。参数: line (str): ASC报文行。
    返回: (时间文字, 通道, 报文ID, 数据字节文字)。异常: 无。"""
    parts = line.split()
    return parts[0], parts[1], parts[2].upper(), ' '.join(parts[6:]).upper()


class EndOnlyRangeTests(unittest.TestCase):
    """手算的用例H1至H8，三种原始报文CSV，以及同一处改动牵涉的几种情形。"""

    @classmethod
    def setUpClass(cls):
        """写出ASC与DBC，把ASC转成一份BLF。参数: 无。返回: None。异常: OSError与转换错误。"""
        cls._directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls._directory.name)
        cls.serial = 0
        data.write_files(cls.root)
        made = convert_can_files([str(cls.root / 'a.asc')], cls.root / 'made', name='a', format='blf')
        (cls.root / 'a.blf').write_bytes(made.files[0].read_bytes())

    @classmethod
    def tearDownClass(cls):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        cls._directory.cleanup()

    def output(self) -> Path:
        """给出一个没用过的结果目录。参数: 无。返回: Path。异常: 无。"""
        type(self).serial += 1
        return self.root / f'out_{self.serial}'

    def config(self, name: str = 'a.asc', dbc: bool = False, **body) -> Path:
        """写一份转换或解码导出配置。参数: name (str): 输入文件名；dbc (bool): 写不写dbc_by_channel；body: 顶层的其余项。返回: 配置路径。异常: OSError。"""
        type(self).serial += 1
        path = self.root / f'config_{self.serial}.json'
        source = dict(paths=name, **({'dbc_by_channel': {'1': 'accept.dbc'}} if dbc else {}))
        path.write_text(json.dumps(dict(sources=[source], **body)), encoding='utf-8')
        return path

    def test_h1_h2_h3_cut(self):
        """H1至H3：命令行只写终点，ASC、BLF输入，终点写成“文件名@秒数”或日期时间，都写出2秒以前的12帧，时间与内容同原文件；ASC到ASC时行文字也相同。
        参数: 无。返回: None。异常: 断言失败。"""
        for name in ('a.asc', 'a.blf'):
            for end in ENDS:
                with self.subTest(name=name, end=end):
                    output = self.output()
                    with redirect_stdout(io.StringIO()):
                        code = main(['can', 'convert', str(self.root / name), '--range', '~' + end.format(name=name), '--name', 'cut', '--format', 'asc', '--output', str(output)])
                    self.assertEqual(code, 0)
                    lines = frames(output / 'cut.asc')
                    self.assertEqual([cells(line) for line in lines], [cells(line) for line in BEFORE])
                    if name == 'a.asc':
                        self.assertEqual(lines, BEFORE)

    def test_h4_config_and_edit_ranges(self):
        """H4：转换配置的ranges只写end与命令行相同；改写的ranges只写end时只改0秒、1秒两帧（命中2、改了2），其余20帧不变，ASC与BLF输入相同。
        改写要从时间段的开始算时刻（origin: range）时仍要求写start。参数: 无。返回: None。异常: 断言失败。"""
        for name in ('a.asc', 'a.blf'):
            with self.subTest(name=name):
                span = [dict(end=f'{name}@2')]
                cut = convert_can_files(self.config(name, outputs=dict(can_frames=dict(name='cut', format='asc')), ranges=span), self.output())
                self.assertEqual([cells(line) for line in frames(cut.files[0])], [cells(line) for line in BEFORE])
                edit = dict(field=VOLTAGE, value=400, ranges=span)
                result = convert_can_files(self.config(name, dbc=True, outputs=dict(can_frames=dict(name='cut', format='asc', edits=[edit]))), self.output())
                expected = [list(cells(line)) for line in LINES]
                for index in (0, 8):  # 0秒与1秒的0x1E5，400 V是码4000＝0x0FA0，低字节在前。
                    expected[index][3] = 'A0 0F' + expected[index][3][5:]
                self.assertEqual([list(cells(line)) for line in frames(result.files[0])], expected)
                counts = result.details['edits'][0]['frames']
                self.assertEqual((counts['hit'], counts['changed']), (2, 2))
        moving = dict(field=VOLTAGE, points=[[0, 400]], origin='range', ranges=[dict(end='a.asc@2')])
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files(self.config(dbc=True, outputs=dict(can_frames=dict(name='cut', edits=[moving]))), self.output())
        self.assertIn('this time range has no start', str(caught.exception))

    def test_several_edit_ranges(self):
        """一条改写写两段，一段只写终点、一段两端都写：两段里的帧都改（0秒，与2秒、3秒）。参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=VOLTAGE, value=400, ranges=[dict(start='a.asc@2', end='a.asc@3.2'), dict(end='a.asc@0.5')])
        result = convert_can_files(self.config(dbc=True, outputs=dict(can_frames=dict(name='cut', edits=[edit]))), self.output())
        changed = [cells(new)[0] for new, old in zip(frames(result.files[0]), LINES) if new != old]
        self.assertEqual(changed, ['0.000000', '2.000000', '3.000000'])

    def test_h5_decode(self):
        """H5：解码导出的ranges只写end，PackVoltage只有0秒、1秒两行。参数: 无。返回: None。异常: 断言失败。"""
        for name in ('a.asc', 'a.blf'):
            with self.subTest(name=name):
                result = decode_can_files(self.config(name, dbc=True, outputs=dict(decoded_csv=dict(name='d', signals=[VOLTAGE])), ranges=[dict(end=f'{name}@2')]), self.output())
                with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
                    self.assertEqual(list(csv.reader(stream))[1:], [['0.000000', '401.2'], ['1.000000', '401.3']])

    def test_h6_compare(self):
        """H6：比对只写终点，两边同一个文件或一边ASC一边BLF，都比较12帧、全部相同；两边是同一个文件时“文件名@秒数”不算重名，
        同名而时间挪动不同时仍报重名。参数: 无。返回: None。异常: 断言失败。"""
        for second, span in (('a.asc', '~a.asc@2'), ('a.asc', 'a.asc@0~a.asc@2'), ('a.blf', '~a.asc@2'), ('a.blf', '~2026-07-03 15:59:08')):
            with self.subTest(second=second, span=span):
                result = compare_can_files(str(self.root / 'a.asc'), str(self.root / second), range=span)
                self.assertTrue(result.identical)
                self.assertEqual(result.counts['same'], 12)
        with self.assertRaises(PlanValidationError) as caught:
            path = self.root / 'shifted.json'
            path.write_text(json.dumps(dict(sources=[dict(paths='a.asc'), dict(paths=[dict(path='a.asc', time_shift='1s')])], ranges=[dict(end='a.asc@2')])), encoding='utf-8')
            compare_can_files(path)
        self.assertIn('the input has more than one a.asc', str(caught.exception))

    def test_h7_start_and_both(self):
        """H7：只写起点、两端都写的段照旧：起点包含、终点不含，行文字与原文件相同（与修改前逐字节相同另在开发时对照过）。
        参数: 无。返回: None。异常: 断言失败。"""
        for span, expected in (('a.asc@1~', LINES[8:]), ('a.asc@1~a.asc@2', LINES[8:12])):
            with self.subTest(span=span):
                result = convert_can_files([str(self.root / 'a.asc')], self.output(), name='cut', ranges=[span])
                self.assertEqual(frames(result.files[0]), expected)

    def test_h8_nothing_before_the_end(self):
        """H8：终点不晚于第一帧时，与两端都写而段里没有报文时一样报“这一段里没有报文”（退出码1、不留文件），不出程序异常；解码导出、比对也不出异常。
        参数: 无。返回: None。异常: 断言失败。"""
        messages = []
        for span in ('~a.asc@0', 'a.asc@3.6~a.asc@3.7'):
            output, printed = self.output(), io.StringIO()
            with redirect_stderr(printed), redirect_stdout(io.StringIO()):
                self.assertEqual(main(['can', 'convert', str(self.root / 'a.asc'), '--range', span, '--name', 'cut', '--output', str(output)]), 1)
            self.assertEqual(list(output.glob('*')), [])
            messages.append(printed.getvalue().replace(span, 'SPAN'))
        self.assertIn('No frames in these ranges:  (SPAN). The times recorded in the files run from a.asc@0 to a.asc@3.5', messages[0])
        self.assertEqual(messages[0], messages[1])
        with self.assertRaisesRegex(ValueError, 'No frames in these ranges'):
            decode_can_files(self.config(dbc=True, outputs=dict(decoded_csv=dict(name='d', signals=[VOLTAGE])), ranges=[dict(end='a.asc@0')]), self.output())

    def test_pieces(self):
        """按时长切小：没有起点时从写出的第一帧起切，每份1秒，2秒以前切成8帧与4帧两份（1秒整那一帧在第2份）。参数: 无。返回: None。异常: 断言失败。"""
        for name in ('a.asc', 'a.blf'):
            with self.subTest(name=name):
                result = convert_can_files([str(self.root / name)], self.output(), name='cut{piece}', format='asc', ranges=[f'~{name}@2'], piece_duration='1s')
                self.assertEqual([[cells(line) for line in frames(path)] for path in sorted(result.files)],
                                 [[cells(line) for line in BEFORE[:8]], [cells(line) for line in BEFORE[8:]]])

    def test_raw_csv(self):
        """原始报文CSV输入，时间列为数字时间戳、钟表时刻、ISO日期时间三种，终点照各自的写法写：都是2秒以前的12帧。参数: 无。返回: None。异常: 断言失败。"""
        base = 1783094346  # 2026-07-03 15:59:06 UTC距1970年的秒数。
        forms = {'numeric': (lambda second, part: f'{base + second}.{part}', dict(unit='s'), f'{base + 2}'),
                 'clock': (lambda second, part: f'15:59:{6 + second:02d}.{part}', dict(time_type='relative', unit='s'), '15:59:08'),
                 'iso8601': (lambda second, part: f'2026-07-03T15:59:{6 + second:02d}.{part}Z', dict(time_type='absolute', unit='ISO8601'), '2026-07-03 15:59:08Z')}
        for form, (cell, time, end) in forms.items():
            rows = []
            for line in LINES:
                moment, channel, frame_id, payload = cells(line)
                second, part = moment.split('.')
                rows.append(f'{cell(int(second), part)},{channel},Rx,0x{frame_id},std,{len(payload.split())},{payload}')
            (self.root / f'{form}.csv').write_text('\n'.join([csvflow.HEAD, *rows]) + '\n', encoding='utf-8')
            path = self.root / f'{form}.json'
            path.write_text(json.dumps(dict(sources=[dict(source_type='raw_can_csv', paths=f'{form}.csv', time=time,
                                                          reader=dict(time_format=form, channel_origin=1, layout=dict(fields=csvflow.FIELDS)))],
                                            outputs=dict(can_frames=dict(name='cut', format='asc')), ranges=[dict(end=end)])), encoding='utf-8')
            with self.subTest(form=form):
                lines = frames(convert_can_files(path, self.output()).files[0])
                self.assertEqual([cells(line)[1:] for line in lines], [cells(line)[1:] for line in BEFORE])

    def test_open_end_before_zero(self):
        """一端不限、另一端换算后早于0：时间整体往前挪5秒再只写起点，以前同样以TimeOverflowError退出，现在留下1秒起的14帧；只写终点留下1秒以前的8帧。
        参数: 无。返回: None。异常: 断言失败。"""
        for span, count in (('a.asc@1~', 14), ('~a.asc@1', 8)):
            with self.subTest(span=span):
                result = convert_can_files([str(self.root / 'a.asc')], self.output(), name='cut', ranges=[span], time_shift={'a.asc': '-5s'})
                self.assertEqual(result.details['outputs'][0]['frames'], count)


if __name__ == '__main__':
    unittest.main()
