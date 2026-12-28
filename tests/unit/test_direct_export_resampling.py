"""报文重采样导出：直接导出与原有逐帧导出的对照（FIX-EXPORT-02/C3）。

输入与对照方法沿用test_direct_export_flow：测试内构造的小ASC与小BLF（各两份文件，每份8帧、间隔0.5秒）和样例DBC，
同一份配置跑两次——一次关掉直接导出（走原有逐帧路径），一次保持打开——再对照两次发布出来的全部内容，
并核对打开时确实只调用了直接导出。样例DBC里0x100报文的Voltage为8位、倍率2、偏移1，Mode为8位；
两份文件里偶数行是通道1的0x100报文（被重采样），其余是扩展帧、远程帧、错误帧（原样保留）。
对照: 结果表逐字节相同；运行清单、导出索引相同（字节数已知会不同的文件不比字节数）；各份导出的清单逐字段相同
    （含generated、passthrough、skipped_grid_points与reconstruction全部字段，time_precision与format_limited_frames除外）；
    帧文件——跨格式的ASC逐字节相同；ASC到ASC各行时间文字与读回的帧相同；目标BLF逐字节相同，或由python-can读回后逐帧相同
    （ID、通道、方向、帧型、DLC、数据全同，时刻相差不超过1微秒）。
已知不同: 原有路径把写出时刻换成浮点秒交给写库，网格时刻不是二进制整分数（如0.2秒）时写进BLF的纳秒数与直接导出差1纳秒左右，
    读回的浮点秒相同；其余同test_direct_export_flow的说明。
覆盖: 四种格式组合；几种网格周期与间隔上限（含跨文件插值、间隔过大不插值）；显式分析范围；按窗口片段导出；只导出不分析；
    两份文件时间交错（按时间归并）；按DBC周期的网格；同一时刻两帧的两种政策；带取值表的连续量与无效码；
    没有匹配到任何帧的规则；直接导出不处理而退回原有路径的几种情况（内存额度不够、最近邻的未知报文里有CAN FD帧）。
未知报文取最近邻（FIX-EXPORT-03/N4）: 四种格式组合、有无messages规则、max_distance的边界（恰好相等、差一点、一样近取较早的）、
    同一时刻内容不同的两帧、网格点恰在帧上、按窗口与显式范围，两条路径的结果相同且不退回。
CAN FD帧（FIX-EXPORT-03/N5）: 被点名的CAN FD报文（ASC与BLF来源、ASC与BLF目标）、取最近邻的未知CAN FD帧、一条规则先后匹配到经典帧与
    CAN FD帧（解码器的绑定报“请补充 is_fd”）、CAN FD帧帧长与DBC不符，两条路径相同且不退回。
开了完整性核对或追溯（FIX-EXPORT-03/A2）: 重采样同样走直接导出，按compare_diagnosed的口径对照。
内存记账（FIX-EXPORT-03验收第1轮）: 预算恰好差一个字节、装不下重建用的某一份临时数组时退回逐帧路径，结果相同，账本归零；
    核对与分组每段只处理3行、生成帧每块只放4帧时（样例都跨好几段、好几块），最近邻、数据问题与CAN FD帧的对照照样相同。
数据有问题时（FIX-EXPORT-03/N1）: 两条路径报同样类型、同样文字的错，且直接导出自己报出、没有退回逐帧路径重读。
    逐帧路径读取时就报、与导出范围无关的：被点名报文帧长不符（带文件与行号）、两条有定义的规则点名同一帧、一条规则先后匹配到标准帧与扩展帧；
    只对导出范围内的帧报的：DBC不认识这帧、一帧被两条规则点名而只有一条有定义、帧型与所选定义不符、partial政策下帧短于DBC；
    范围以外的这几种帧照常导出。重建计算报的错（插值结果超出DBC范围）原样报出。
"""

from contextlib import contextmanager
from copy import deepcopy
import json
import unittest
from unittest import mock

import test_direct_csv as csv_fixture
import test_direct_export_flow as flow

from chronaxis.execution import record_exports
from chronaxis.results import direct_frame_export, direct_rebuild
from chronaxis.results.errors import BudgetExceededError

# 带取值表与复用报文的DBC：0x100的Voltage把200至254标为Reserved、255标为Invalid（都是无效码）；
# 0x200是复用报文，Page为选择器，Level只在Page=1时存在，Temp只在Page=2时存在。
RICH_DBC = (
    'VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
    'BO_ 256 Frame: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n SG_ Mode : 8|8@1+ (1,0) [0|255] "" Node\n'
    'BO_ 512 Muxed: 3 Node\n SG_ Page M : 0|8@1+ (1,0) [0|255] "" Node\n'
    ' SG_ Level m1 : 8|16@1+ (0.5,0) [0|30000] "" Node\n SG_ Temp m2 : 8|8@1- (1,0) [-128|127] "" Node\n'
    'VAL_ 256 Voltage 200 "Reserved~" 255 "Invalid" ;\n')
# 0x100的Voltage范围只到10V：样例数据里0秒5V、1秒17V，两帧之间插值的网格点超出范围，重建计算报错。
NARROW_DBC = 'VERSION ""\nNS_ :\nBS_:\nBU_: Node\nBO_ 256 Frame: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|10] "V" Node\n SG_ Mode : 8|8@1+ (1,0) [0|255] "" Node\n'
# 0x100同时有标准帧与扩展帧两份带Voltage、Mode的定义（扩展帧ID在DBC里带最高位）。
BOTH_DBC = (NARROW_DBC.replace('[0|10]', '[0|511]')
            + 'BO_ 2147483904 FrameX: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n SG_ Mode : 8|8@1+ (1,0) [0|255] "" Node\n')
# 0x100的扩展帧另有一份不含Voltage的定义：DBC认识扩展帧0x100，但规则只能选中标准帧的定义。
OTHER_DBC = NARROW_DBC.replace('[0|10]', '[0|511]') + 'BO_ 2147483904 Other: 2 Node\n SG_ Level : 0|16@1+ (1,0) [0|65535] "" Node\n'
# 另有一份CAN FD报文0x300（12字节，VFrameFormat为StandardCAN_FD）：Level为16位连续量，Count为保护字段。
FD_DBC = (NARROW_DBC.replace('[0|10]', '[0|511]')
          + 'BO_ 768 Fd: 12 Node\n SG_ Level : 0|16@1+ (0.5,0) [0|30000] "" Node\n SG_ Count : 16|8@1+ (1,0) [0|255] "" Node\n'
          + 'BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","reserved","reserved","reserved","reserved",'
            '"reserved","reserved","reserved","reserved","reserved","reserved","reserved","StandardCAN_FD","ExtendedCAN_FD";\n'
          + 'BA_DEF_DEF_ "VFrameFormat" "StandardCAN";\nBA_ "VFrameFormat" BO_ 768 14;\n')
UNKNOWN_TEXT = 'A chosen message has no DBC decode identity, or its length is wrong'
MULTIPLE_TEXT = 'One frame matches several rebuild rules'
LENGTH_TEXT = 'The payload length of the chosen DBC message does not match'


# 测试内部沿用旧名字concatenate、time_order区分两种接法；写进配置时换成用户取值（VOLUME-JOIN-01）。
CONFIG_MERGE = {'concatenate': 'strict_validation', 'time_order': 'merge_by_time'}


class DirectResamplingFlowTests(flow.DirectExportFlowTests):
    """同一份重采样配置分别走两条导出路径，发布结果相同。输入构造与对照方法继承自DirectExportFlowTests。"""

    RULE = {'channel': 1, 'frame_id': 256, 'is_extended': False, 'is_fd': False, 'continuous': ['Voltage'], 'protected': ['Mode']}

    def resampled(self, paths, target, *, period='0.5s', max_gap='5s', rule=None, **changes):
        """建立一份带报文重采样的配置。

        参数: paths为来源文件；target为导出格式；period为网格周期（文字或{'mode': 'dbc'}）；max_gap为相邻两帧可以插值的最大间隔；
            rule为重建规则，省略时取RULE；changes覆盖或删除（值为None）顶层键。
        返回: 配置dict。异常: 无。
        """
        raw = self.config(paths, target, **changes)
        raw['outputs']['can_frames']['resampling'] = {'period': period, 'max_gap': max_gap, 'messages': [dict(rule or self.RULE)]}
        return raw

    def manifest(self, path, workers):
        """读运行清单并去掉每次运行都不同的内容；另去掉导出索引文件的字节数。参数: path为清单文件；workers为是否保留文件工作进程数。
        返回: dict。异常: I/O或JSON错误。
        导出索引里记着各帧文件的字节数；ASC到ASC保留原行的空白、目标BLF的清单文字不同，字节数的位数可能不同，索引文件的大小随之差一两个字节。"""
        document = super().manifest(path, workers)
        for item in document.get('outputs', ()):
            if item.get('name') == 'exports.jsonl':
                item.pop('bytes', None)
        return document

    def blf_frames(self, path):
        """由python-can读回一份BLF导出。参数: path为frames.blf。返回: [(时刻秒, 其余字段tuple)]。异常: 读取库的异常。"""
        with self.can.BLFReader(str(path)) as reader:
            return [(message.timestamp, (message.arbitration_id, message.is_extended_id, message.channel, message.dlc, bytes(message.data),
                                         message.is_rx, message.is_remote_frame, message.is_error_frame, message.is_fd)) for message in reader]

    def compare(self, raw, *, kept, workers=True, path='direct'):
        """同一份重采样配置走两条路径并对照。

        参数: raw为配置；kept为来源里是否有与导出同格式的文件；workers为False时不对照运行清单里的文件工作进程数；
            path为允许直接导出的那次预期实际走的路径（'direct'、'fallback'或'old'，含义同父类）。
        返回: (原有路径的结果, 直接路径的结果)。异常: 断言失败。
        与父类的差别只在帧文件：目标BLF允许“读回后逐帧相同、时刻相差不超过1微秒”，见模块说明的已知不同。
        """
        old, new = self.run_once(raw, False), self.run_once(raw, True)
        self.assertEqual((old[0], new[0]), ('ok', 'ok'), (old, new))
        self.assertEqual(old[-1]['direct'], 0)
        self.assertGreater(old[-1]['old'], 0)
        expected = (dict(direct=1, old=0, fallback=0) if path == 'direct' else dict(direct=1, old=old[-1]['old'], fallback=1)
                    if path == 'fallback' else old[-1])
        self.assertEqual(new[-1], expected)
        first, second = self.tree(old[1]), self.tree(new[1])
        self.assertEqual(list(second), list(first))
        target = raw['outputs']['can_frames']['format']
        direct = path == 'direct'
        for name in first:
            one, two = first[name], second[name]
            if name == 'run_manifest.json':
                self.assertEqual(self.manifest(two, workers), self.manifest(one, workers))
            elif name == 'exports.jsonl':
                loose = ('manifest.json', 'frames.asc', 'frames.blf') if direct else ()
                self.assertEqual(self.index(two, loose), self.index(one, loose))
            elif name.endswith('/manifest.json') and '"can_frames"' in one.read_text(encoding='utf-8'):
                self.export_manifest(one, two, target, kept and direct)
            elif name.endswith('/frames.asc') and kept and direct:
                self.kept_lines(one, two)
            elif name.endswith('/frames.blf') and direct and two.read_bytes() != one.read_bytes():
                before, after = self.blf_frames(one), self.blf_frames(two)
                self.assertEqual([item[1] for item in after], [item[1] for item in before], name)
                self.assertLessEqual(max((abs(x[0] - y[0]) for x, y in zip(before, after)), default=0.0), 1e-6, name)
            else:
                self.assertEqual(two.read_bytes(), one.read_bytes(), name)
        return old, new

    def counts(self, result):
        """读一次运行里各份原帧导出的计数。参数: result为compare()返回的一条路径的结果。
        返回: [(总帧数, 生成帧数, 原样保留帧数, 未生成的网格点数)]，按导出目录先后。异常: I/O或JSON错误。"""
        rows = []
        for name, path in self.tree(result[1]).items():
            if name.endswith('/manifest.json'):
                document = json.loads(path.read_text(encoding='utf-8'))
                if document.get('frame_origin') == 'can_frames':
                    rows.append((document['frames'], document['generated'], document['passthrough'], document['skipped_grid_points']))
        return rows

    def test_session_resampling_matches_for_all_format_pairs(self):
        """整会话重采样：四种格式组合、三种网格与间隔上限，带分析。参数: 无。返回: None。异常: 断言失败。

        依据: 每份文件里0x100报文在0、1、2、3秒各一帧，两份文件相隔10秒。周期0.5秒、间隔上限5秒时每份文件生成0至3秒共7个网格帧，
        两份文件之间因间隔过大不生成；间隔上限20秒时两份文件之间也插值；周期0.3秒、间隔上限0.9秒时相邻两帧（相隔1秒）都不能插值，
        只有恰在实测帧上的网格点输出。每份文件有4帧不是0x100报文，原样保留共8帧。
        """
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for period, gap in (('0.5s', '5s'), ('0.2s', '20s'), ('0.3s', '0.9s')):
                    with self.subTest(kind=kind, target=target, period=period, gap=gap):
                        old, new = self.compare(self.resampled(paths, target, period=period, max_gap=gap), kept=kind == target)
                        (frames, generated, kept, skipped), = self.counts(new)
                        self.assertEqual((kept, frames), (8, generated + 8))
                        self.assertGreater(skipped, 0)
                        self.assertEqual(self.counts(old), self.counts(new))
                        # BLF来源的分析时间是自1970年起的记录时刻（从…100.25秒起），0.3秒的网格没有一点落在实测帧上，一帧也不生成。
                        if (kind, period) != ('blf', '0.3s'):
                            self.assertGreater(generated, 0)

    def ending(self, kind: str, count: int) -> list:
        """写一份只有样例前count帧的来源文件。参数: kind为'asc'、'blf'或'csv'；count为帧数。返回: 只含一个路径字符串的列表。异常: I/O错误。"""
        name = f'end{count}.{kind}'
        if kind == 'asc':
            return [self.asc(name, self.asc_rows(0)[:count], '03:59:06.250')]
        if kind == 'csv':
            path = self.root / name
            path.write_text('\n'.join([csv_fixture.HEAD] + csv_fixture.rows(0, 0.0)[:count]) + '\n', encoding='utf-8')
            return [str(path)]
        with self.can.BLFReader(self.blf('whole.blf', 0, flow.BLF_START)) as reader, self.can.BLFWriter(str(self.root / name)) as writer:
            for message in list(reader)[:count]:
                writer.on_message_received(message)
        return [str(self.root / name)]

    def test_session_ending_with_a_rebuilt_frame(self):
        """整个记录的最后一帧就是被重建的报文时，最后一段照常生成，两条路径相同（BUG-RESAMPLE-004）。参数: 无。返回: None。异常: 断言失败。

        依据: ASC、BLF只留样例的前7帧，0x100报文在0、1、2、3秒，3秒那帧是最后一帧。网格0.5秒：ASC从0到2.5秒共6点（3秒是终点，不在网格范围内）；
        BLF的分析时间从…100.25秒起到…103.25秒止，100.5至103.0秒也是6点。其余3帧原样保留。CSV样例每0.125秒一帧、每4帧一条0x100，留前9帧：
        0x100在0、0.5、1秒，网格0.25秒从0到0.75秒共4点，其余6帧原样保留。ASC只留前6帧时最后一帧是0.5秒、2.5秒那种未知报文，
        取最近邻、网格0.25秒、最远0.75秒：从0到1.25秒6点、1.75到2.25秒3点。
        """
        for kind in ('asc', 'blf', 'csv'):
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    paths = self.ending(kind, 9 if kind == 'csv' else 7)
                    raw = self.resampled(paths, target, period='0.25s' if kind == 'csv' else '0.5s')
                    if kind == 'csv':
                        raw['sources'] = [dict(source_type='raw_can_csv', paths=paths, dbc_by_channel={'1': str(self.dbc)}, time=dict(unit='s'),
                                               reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=deepcopy(csv_fixture.FIELDS))))]
                        if target == 'blf':
                            raw['outputs']['can_frames']['capture_date'] = '2026-07-03'
                    old, new = self.compare(raw, kept=kind == target)
                    self.assertEqual([row[:3] for row in self.counts(new)], [(10, 4, 6) if kind == 'csv' else (9, 6, 3)])
                    self.assertEqual(self.counts(old), self.counts(new))
        with self.subTest(case='nearest'):
            old, new = self.compare(self.nearest(self.ending('asc', 6), 'asc', messages=False, calculations=None), kept=True, workers=False)
            self.assertEqual(self.counts(new)[0][1], 9)
            self.assertEqual(self.counts(old), self.counts(new))

    def test_explicit_domain_and_export_only(self):
        """显式分析范围（从第一份文件中间到第二份文件中间）与只导出不分析。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            first = 0.0 if kind == 'asc' else flow.BLF_START
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    domain = dict(start=f'{first + 1.0}s', end=f'{first + 11.5}s')
                    self.compare(self.resampled(paths, target, max_gap='20s', dataset=dict(name='flow', domain=domain)),
                                 kept=kind == target)
                    # 只导出时直接导出不建立来源游标，文件工作进程数与原有路径不同。
                    self.compare(self.resampled(paths, target, period='0.25s', calculations=None), kept=kind == target, workers=False)

    def test_window_resampling_keeps_numbering(self):
        """按窗口片段导出重采样后的报文：每个片段各自重建，目录编号与内容相同。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for scope in ({'windows': 'all'}, {'window': 'before'}):
                    with self.subTest(kind=kind, target=target, scope=scope):
                        raw = self.resampled(paths, target, period='0.25s')
                        self.windows(raw, scope)
                        old, new = self.compare(raw, kept=kind == target)
                        self.assertGreater(old[-1]['old'], 1)
                        self.assertTrue(any(row[1] for row in self.counts(new)))

    def test_interleaved_files_and_dbc_period(self):
        """两份文件时间交错（按时间归并）时的重采样，以及按DBC周期（样例DBC里0x100为1000毫秒）的网格。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    paths = self.paths(kind, gap=1.25)
                    raw = self.resampled(paths, target, period='0.25s')
                    raw['sources'][0]['file_merge'] = 'merge_by_time'
                    # 分出导出后分析部分走按时间归并的并行读取，文件工作进程数与原有路径不同。
                    old, new = self.compare(raw, kept=kind == target, workers=False)
                    self.assertGreater(self.counts(new)[0][1], 0)
                    raw = self.resampled(self.paths(kind), target, period={'mode': 'dbc'}, max_gap='20s')
                    old, new = self.compare(raw, kept=kind == target)
                    self.assertGreater(self.counts(new)[0][1], 0)

    @contextmanager
    def tuned(self, **tuning):
        """在这段代码里让直接导出用给定的块大小。参数: tuning为DirectFrameExport的块大小参数。返回: 上下文管理器。异常: 无。
        小文件默认只有一批；把块调小后一份文件分成许多批，生成帧要跨批、跨组确定先后。"""
        original = record_exports.export_frames_directly

        def small(*args, **kwargs):
            """加上块大小后原样调用。参数: 原参数。返回: 原返回值。异常: 原异常。"""
            return original(*args, **dict(kwargs, **tuning))
        with mock.patch.object(record_exports, 'export_frames_directly', small):
            yield

    def test_small_blocks_do_not_change_the_result(self):
        """把ASC每块调到一百多字节（两三行一批）：整会话、按窗口、时间交错三种情况的结果都与原有路径相同。参数: 无。返回: None。异常: 断言失败。"""
        with self.tuned(asc_block_bytes=130):
            for target in ('asc', 'blf'):
                with self.subTest(target=target):
                    paths = self.paths('asc')
                    self.compare(self.resampled(paths, target, period='0.2s', max_gap='20s'), kept=target == 'asc')
                    raw = self.resampled(paths, target, period='0.25s')
                    self.windows(raw, {'windows': 'all'})
                    self.compare(raw, kept=target == 'asc')
                    raw = self.resampled(self.paths('asc', gap=1.25), target, period='0.25s')
                    raw['sources'][0]['file_merge'] = 'merge_by_time'
                    self.compare(raw, kept=target == 'asc', workers=False)

    def rich_source(self):
        """写带取值表与复用报文的DBC和一份ASC。参数: 无。返回: 文件路径列表（一份ASC）。异常: I/O错误。

        0x100在0、1、2、3、4、5秒，电压原始值依次为2、8、255（无效码）、9、210（无效码区间）、7；其中1秒处另有一帧原始值为20的同刻帧。
        0x200在0.25秒起每0.5秒一帧，Page依次为1、1、2、2、1、1，Level或Temp随之变化。另有两帧别的报文原样保留。
        """
        self.dbc = self.root / 'rich.dbc'
        self.dbc.write_text(RICH_DBC, encoding='utf-8')
        lines = []
        for second, level in enumerate((2, 8, 255, 9, 210, 7)):
            lines.append((float(second), f'1  100             Rx   d 2 {level:02X} 01'))
        lines.append((1.0, '1  100             Rx   d 2 14 01'))
        for index, (page, value) in enumerate(((1, 100), (1, 300), (2, 20), (2, 30), (1, 500), (1, 700))):
            body = f'{value & 0xFF:02X} {value >> 8:02X}' if page == 1 else f'{value:02X} 00'
            lines.append((0.25 + index * 0.5, f'1  200             Rx   d 3 {page:02X} {body}'))
        lines.append((0.6, '2  18FF0001x       Tx   d 3 01 02 03'))
        lines.append((4.4, '1  1FF             Rx   r 2'))
        lines.sort(key=flow_order)
        return [self.asc('rich.asc', [f'{time:11.6f} {text}' for time, text in lines], '03:59:06.250')]

    def test_same_time_value_table_and_multiplexed_messages(self):
        """同一时刻两帧的两种政策、带取值表的连续量与无效码、复用报文：两条路径的结果相同。参数: 无。返回: None。异常: 断言失败。

        依据: 同刻政策为error时1秒前后的网格点不生成，为last_by_sequence时取后到的一帧；2秒、4秒处的电压是无效码，
        与它相邻的网格点不生成、它自己所在的网格点不输出；复用报文在Page由1变2、由2变1的两帧之间不插值。
        """
        paths = self.rich_source()
        for target in ('asc', 'blf'):
            for policy in ('error', 'last_by_sequence'):
                with self.subTest(target=target, policy=policy):
                    raw = self.resampled(paths, target, period='0.25s', max_gap='5s', calculations=None,
                                         rule=dict(frame_id=256, continuous=['Voltage'], protected=['Mode'], same_time_policy=policy))
                    raw['outputs']['can_frames']['resampling']['messages'].append(dict(frame_id='0x200', continuous=['Level', 'Temp']))
                    raw['signals'][0]['same_time_policy'] = 'last_by_sequence'
                    old, new = self.compare(raw, kept=target == 'asc', workers=False)
                    (frames, generated, kept, skipped), = self.counts(new)
                    self.assertEqual(kept, 2)
                    self.assertGreater(generated, 0)
                    self.assertGreater(skipped, 0)

    def test_csv_source_and_legacy_blf_chain(self):
        """原始报文CSV来源与旧BLF链（can_blf）来源的重采样：两条路径的结果相同。参数: 无。返回: None。异常: 断言失败。"""
        files = []
        for tag, start in ((0, 0.0), (1, 5.0)):
            path = self.root / f'c{tag}.csv'
            path.write_text('\n'.join([csv_fixture.HEAD] + csv_fixture.rows(tag, start)) + '\n', encoding='utf-8')
            files.append(str(path))
        for target in ('asc', 'blf'):
            with self.subTest(source='csv', target=target):
                raw = self.resampled(files, target, period='0.2s', max_gap='2s')
                raw['sources'] = [dict(source_type='raw_can_csv', paths=files, dbc_by_channel={'1': str(self.dbc)}, time=dict(unit='s'),
                                       reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=deepcopy(csv_fixture.FIELDS))))]
                if target == 'blf':
                    raw['outputs']['can_frames']['capture_date'] = '2026-07-03'
                old, new = self.compare(raw, kept=False)
                self.assertGreater(self.counts(new)[0][1], 0)
        paths = self.paths('blf')
        for target in ('asc', 'blf'):
            with self.subTest(source='can_blf', target=target):
                raw = self.resampled(paths, target, period='0.2s', max_gap='20s')
                raw['sources'][0].update(source_type='can_blf', time=dict(time_type='relative', unit='s', clock='legacy_fixture',
                                                                          offset=f'-{int(flow.BLF_START)}s'))
                old, new = self.compare(raw, kept=target == 'blf')
                self.assertGreater(self.counts(new)[0][1], 0)

    def test_asc_read_record_by_record(self):
        """写法不常见的ASC（十进制、中途另有触发块）按记录读也能重采样：两趟读取都按记录读，结果与原有路径相同、不退回（FIX-EXPORT-03/N3）。
        参数: 无。返回: None。异常: 断言失败。"""
        rows = self.asc_rows(0)
        decimal = [line.replace(' 100 ', ' 256 ').replace('18FF0000x', '419364864x').replace(' 1FF ', ' 511 ') for line in rows]
        blocks = rows + ['End TriggerBlock', 'Begin Triggerblock Fri Jul 3 03:59:10.250 am 2026'] + self.asc_rows(1, start=4.0)
        for name, head, lines, kept in (('dec.asc', 'base dec  timestamps absolute', decimal, False),
                                        ('blocks.asc', 'base hex  timestamps absolute', blocks, True)):
            path = self.layout_asc(name, head, lines)
            for target in ('asc', 'blf'):
                with self.subTest(name=name, target=target):
                    old, new = self.compare(self.resampled([path], target, period='0.25s', max_gap='5s'), kept=kept and target == 'asc')
                    self.assertGreater(self.counts(new)[0][1], 0)

    def test_many_identical_frames_at_one_time(self):
        """同一时刻连续十几帧内容完全相同（同刻政策为error时不算冲突，取第一帧作插值端点）：直接导出照常算出，不退回。
        参数: 无。返回: None。异常: 断言失败。
        依据: 1秒处的0x100重复12次；重建计算拿着第一帧直到下一时刻才用它生成网格帧，所依据的原帧要能在收集表里找回。"""
        rows = self.asc_rows(0)
        rows[2:3] = [rows[2]] * 12
        paths = [self.asc('same.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                old, new = self.compare(self.resampled(paths, target, period='0.25s', calculations=None), kept=target == 'asc',
                                        workers=False)
                self.assertGreater(self.counts(new)[0][1], 0)

    def test_rules_without_frames_and_failures(self):
        """规则点名的报文在来源里一帧也没有时全部原样保留；被点名报文的帧长与DBC不符时两条路径报同样的错。参数: 无。返回: None。异常: 断言失败。"""
        paths = self.rich_source()
        raw = self.resampled(paths[:0] + [self.asc('plain.asc', self.asc_rows(0), '03:59:06.250')], 'asc', calculations=None,
                             rule=dict(frame_id='0x200', continuous=['Level', 'Temp']))
        old, new = self.compare(raw, kept=True, workers=False)
        self.assertEqual(self.counts(new), [(8, 0, 8, 0)])
        rows = self.asc_rows(0)
        rows[4] = rows[4].replace('d 2 01 01', 'd 1 01')
        self.assertIn(' d 1 01', rows[4])
        short = [self.asc('short.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                flow.DirectExportFlowTests.compare(self, self.resampled(short, target, calculations=None), kept=target == 'asc',
                                                   expect='error')

    # ---- 数据有问题时直接报错（FIX-EXPORT-03/N1） ----

    def direct_failure(self, raw: dict, *, kept: bool, text: str) -> tuple:
        """同一份配置两条路径报同样的错，且直接导出自己报出、没有退回逐帧路径。
        参数: raw为配置；kept为来源里是否有与导出同格式的文件；text为期望出现在报错文字里的片段。
        返回: (原有路径的结果, 直接路径的结果)。异常: 断言失败。"""
        old, new = flow.DirectExportFlowTests.compare(self, raw, kept=kept, expect='error', text=text)
        self.assertEqual(new[-1], dict(direct=1, old=0, fallback=0), new)
        return old, new

    def use_dbc(self, text: str) -> None:
        """改用测试内写的DBC。参数: text为DBC文字。返回: None。异常: I/O错误。之后建立的配置都用它。"""
        self.dbc = self.root / f'dbc-{self.serial}-{len(text)}.dbc'
        self.dbc.write_text(text, encoding='utf-8')

    @staticmethod
    def domain(raw: dict, start: str, end: str) -> dict:
        """给配置写上显式分析范围。参数: raw为配置；start为范围起点的文字；end为范围终点的文字。返回: raw。异常: 无。"""
        raw['dataset'] = dict(name='flow', domain=dict(start=start, end=end))
        return raw

    def test_rebuild_errors_are_reported_directly(self):
        """重建计算报的错（插值结果超出DBC范围）原样报出：整会话与按窗口，四种格式组合。参数: 无。返回: None。异常: 断言失败。"""
        self.use_dbc(NARROW_DBC)
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    self.direct_failure(self.resampled(paths, target, calculations=None), kept=kind == target, text='A rebuilt target physical value is out of range')
            raw = self.resampled(paths, 'asc', period='0.25s')
            self.windows(raw, {'windows': 'all'})
            with self.subTest(kind=kind, windows=True):
                self.direct_failure(raw, kept=kind == 'asc', text='A rebuilt target physical value is out of range')

    def test_problem_frames_fail_only_inside_ranges(self):
        """只对导出范围内的帧报的错：范围内两条路径报同样的错，范围外照常导出且不退回。参数: 无。返回: None。异常: 断言失败。

        依据: 规则省略is_extended时也点名扩展帧0x100，样例DBC只认识标准帧0x100——逐帧路径对范围内的这种帧报“缺真实DBC解码身份”；
        恰在整会话终点上的不核对。两条规则（一条省略is_fd、一条写is_fd: false）都点名扩展帧0x100而都没有它的定义时报“匹配多个重建规则”。
        DBC另有不含Voltage的扩展帧0x100定义时，扩展帧算“认识”，改由改写器报帧型与定义不符。
        """
        rule = dict(frame_id=256, continuous=['Voltage'], protected=['Mode'])
        rows = self.asc_rows(0)
        rows[1] = '   0.500000 1  100x            Rx   d 2 05 01'
        unknown = [self.asc('unknown.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(case='unknown', target=target):
                self.direct_failure(self.resampled(unknown, target, calculations=None, rule=rule), kept=target == 'asc', text=UNKNOWN_TEXT)
                self.compare(self.domain(self.resampled(unknown, target, calculations=None, rule=rule), '1s', '4s'),
                             kept=target == 'asc', workers=False)
        # 按窗口：active窗口不含0.5秒（导出照常），before窗口往前多取1秒、含0.5秒（报错）。
        for scope, failing in (({'window': 'active'}, False), ({'window': 'before'}, True)):
            with self.subTest(case='unknown', scope=scope):
                raw = self.resampled(unknown, 'asc', period='0.25s', rule=rule)
                self.windows(raw, scope)
                if failing:
                    self.direct_failure(raw, kept=True, text=UNKNOWN_TEXT)
                else:
                    self.compare(raw, kept=True)
        # 恰在最后一帧的时刻（整会话写到最后一条记录）：它也在导出范围内，要作最后一段的右端点，核对与别处相同（BUG-RESAMPLE-004）；
        # 范围止于4秒（不含终点）时不在范围内，照常导出。
        last = self.asc('last.asc', self.asc_rows(0) + ['   4.000000 1  100x            Rx   d 2 05 01'], '03:59:06.250')
        with self.subTest(case='at_end'):
            raw = self.resampled([last], 'asc', calculations=None, rule=rule)
            self.direct_failure(raw, kept=True, text=UNKNOWN_TEXT)
            old, new = self.compare(self.domain(raw, '0s', '4s'), kept=True, workers=False)
            self.assertEqual(self.counts(new), self.counts(old))
        # 两条规则都点名扩展帧0x100，都没有它的定义：来源里没有标准帧0x100（否则读取时就报两条有定义的规则）。
        plain = [line.replace(' 100 ', ' 101 ') for line in self.asc_rows(0)]
        plain[1] = '   0.500000 1  100x            Rx   d 2 05 01'
        twice = [self.asc('twice.asc', plain, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(case='two_rules', target=target):
                raw = self.resampled(twice, target, calculations=None, rule=rule)
                raw['outputs']['can_frames']['resampling']['messages'].append(dict(rule, is_fd=False))
                self.direct_failure(raw, kept=target == 'asc', text=MULTIPLE_TEXT)
                self.compare(self.domain(raw, '1s', '4s'), kept=target == 'asc', workers=False)
        # DBC认识扩展帧0x100（另一份定义）：规则选中的是标准帧定义，帧型不符。
        self.use_dbc(OTHER_DBC)
        with self.subTest(case='mismatch'):
            self.direct_failure(self.resampled(unknown, 'asc', calculations=None, rule=rule), kept=True, text='The rebuilt frame does not match the chosen DBC frame type')
            self.compare(self.domain(self.resampled(unknown, 'asc', calculations=None, rule=rule), '1s', '4s'), kept=True, workers=False)

    def test_read_time_errors_match_regardless_of_range(self):
        """逐帧路径读取时就报的错：在不在导出范围内都报，直接导出报同样的错（帧长不符的行号相同）。参数: 无。返回: None。异常: 断言失败。

        依据: 第5行（第3帧0x100）只有1个数据字节，DBC为2字节；两条规则（省略is_extended与写is_extended: false）都有标准帧0x100的定义；
        DBC有标准帧与扩展帧两份0x100定义时，省略is_extended的规则先后匹配到两种帧型。显式范围[3.2秒, 3.6秒)里没有0x100报文。
        ASC每块调到一百多字节，出错的行在第二块以后，行号由块在文件里的位置算出。
        """
        rows = self.asc_rows(0)
        rows[4] = rows[4].replace('d 2 01 01', 'd 1 01')
        short = [self.asc('short.asc', rows, '03:59:06.250')]
        path = self.root / 'short.blf'
        with self.can.BLFWriter(str(path)) as writer:
            for index in range(6):
                writer.on_message_received(self.can.Message(timestamp=flow.BLF_START + index * 0.5, arbitration_id=0x100, channel=0,
                                                            is_extended_id=False, data=b'\x05' if index == 3 else bytes([index, 1])))
        csv_rows = csv_fixture.rows(0, 0.0)
        csv_rows[8] = csv_rows[8].rsplit(',', 2)[0] + ',1,05'
        csv_path = self.root / 'short.csv'
        csv_path.write_text('\n'.join([csv_fixture.HEAD] + csv_rows) + '\n', encoding='utf-8')
        cases = [('asc', short, '3.2s', '3.6s'), ('blf', [str(path)], f'{flow.BLF_START + 2.6}s', f'{flow.BLF_START + 2.7}s'),
                 ('csv', [str(csv_path)], '4.6s', '4.7s')]
        with self.tuned(asc_block_bytes=130):
            for kind, paths, start, end in cases:
                for target in ('asc', 'blf'):
                    with self.subTest(case='length', kind=kind, target=target):
                        raw = self.resampled(paths, target, calculations=None)
                        if kind == 'csv':
                            raw['sources'] = [dict(source_type='raw_can_csv', paths=paths, dbc_by_channel={'1': str(self.dbc)},
                                                   time=dict(unit='s'), reader=dict(time_format='numeric', channel_origin=1,
                                                                                     layout=dict(fields=deepcopy(csv_fixture.FIELDS))))]
                            if target == 'blf':
                                raw['outputs']['can_frames']['capture_date'] = '2026-07-03'
                        old, _ = self.direct_failure(raw, kept=kind == target, text=LENGTH_TEXT)
                        # ASC第9行（日期、base、internal events、Begin Triggerblock之后的第5行）；CSV第10行（表头之后的第9行）。
                        self.assertIn({'asc': ':9:', 'blf': ':binary record:', 'csv': ':10:'}[kind], old[2])
                        self.direct_failure(self.domain(raw, start, end), kept=kind == target, text=LENGTH_TEXT)
        # 两条有定义的规则点名同一帧；一条规则先后匹配到标准帧与扩展帧。
        rule = dict(frame_id=256, continuous=['Voltage'], protected=['Mode'])
        paths = self.paths('asc')
        raw = self.resampled(paths, 'asc', calculations=None, rule=rule)
        raw['outputs']['can_frames']['resampling']['messages'].append(dict(rule, is_extended=False))
        with self.subTest(case='two_defined_rules'):
            self.direct_failure(raw, kept=True, text='One frame matches several rebuild rules')
            self.direct_failure(self.domain(raw, '3.2s', '3.6s'), kept=True, text='One frame matches several rebuild rules')
        self.use_dbc(BOTH_DBC)
        rows = self.asc_rows(0)
        rows[5] = '   2.500000 1  100x            Rx   d 2 05 01'
        both = [self.asc('both.asc', rows, '03:59:06.250')]
        with self.subTest(case='two_kinds'):
            self.direct_failure(self.resampled(both, 'asc', calculations=None, rule=rule), kept=True, text='add is_extended')
            self.direct_failure(self.domain(self.resampled(both, 'asc', calculations=None, rule=rule), '0s', '1s'), kept=True,
                                text='add is_extended')

    def test_read_time_errors_with_parallel_reading(self):
        """逐帧路径分文件读取（按时间归并，或多个文件且进程数大于1）时，解码器的错误包成“路径: 类型: 原文字”；直接导出照样包。
        参数: 无。返回: None。异常: 断言失败。

        依据: 第二份ASC的第3行（1秒处的0x100）只有1个数据字节。两份文件逐帧交错时按时间归并（进程数为1）；
        相隔10秒、不交错时按文件先后接续，进程数为2或1。BLF两份文件按文件先后接续、进程数为2。
        """
        second = self.asc_rows(1)
        second[2] = second[2].replace('d 2 00 01', 'd 1 00')
        self.assertIn(' d 1 00', second[2])
        first = self.asc('p1.asc', self.asc_rows(0), '03:59:06.250')
        crossing = [first, self.asc('p2.asc', second, '03:59:07.500')]
        apart = [first, self.asc('p3.asc', second, '03:59:16.250')]
        for paths, merge, count, wrapped in ((crossing, 'time_order', 1, True), (apart, 'concatenate', 2, True),
                                             (apart, 'concatenate', 1, False)):
            with self.subTest(kind='asc', merge=merge, count=count):
                raw = self.resampled(paths, 'asc', calculations=None, execution=dict(process_count=count))
                raw['sources'][0]['file_merge'] = CONFIG_MERGE[merge]
                old, _ = self.direct_failure(raw, kept=True, text=LENGTH_TEXT)
                self.assertEqual(': CANTextError: ' in old[2], wrapped, old[2])
        first, other = self.root / 'q1.blf', self.root / 'q2.blf'
        for path, start, short in ((first, flow.BLF_START, None), (other, flow.BLF_START + 10, 2)):
            with self.can.BLFWriter(str(path)) as writer:
                for index in range(4):
                    writer.on_message_received(self.can.Message(timestamp=start + index * 0.5, arbitration_id=0x100, channel=0,
                                                                is_extended_id=False,
                                                                data=b'\x05' if index == short else bytes([index, 1])))
        with self.subTest(kind='blf'):
            raw = self.resampled([str(first), str(other)], 'asc', calculations=None, execution=dict(process_count=2))
            raw['sources'][0]['file_merge'] = 'strict_validation'
            old, _ = self.direct_failure(raw, kept=False, text=LENGTH_TEXT)
            self.assertIn(': CANTextError: ', old[2])

    def test_partial_policy_and_legacy_chain(self):
        """帧长核对随解码政策：partial允许短于DBC，读取时不报，范围内的由准备重建时报；旧BLF链（can_blf）的legacy政策同样只在范围内报。
        参数: 无。返回: None。异常: 断言失败。"""
        rows = self.asc_rows(0)
        rows[4] = rows[4].replace('d 2 01 01', 'd 1 01')
        short = [self.asc('short.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(policy='partial', target=target):
                raw = self.resampled(short, target, calculations=None)
                raw['sources'][0]['reader'] = dict(decode_policy='partial')
                self.direct_failure(raw, kept=target == 'asc', text=UNKNOWN_TEXT)
                self.compare(self.domain(raw, '2.5s', '4s'), kept=target == 'asc', workers=False)
        path = self.root / 'legacy.blf'
        with self.can.BLFWriter(str(path)) as writer:
            for index in range(8):
                writer.on_message_received(self.can.Message(timestamp=flow.BLF_START + index * 0.5, arbitration_id=0x100, channel=0,
                                                            is_extended_id=False, data=b'\x05' if index == 5 else bytes([index, 1])))
        for target in ('asc', 'blf'):
            with self.subTest(policy='can_blf', target=target):
                raw = self.resampled([str(path)], target, period='0.2s', max_gap='20s', calculations=None)
                raw['sources'][0].update(source_type='can_blf', time=dict(time_type='relative', unit='s', clock='legacy_fixture',
                                                                          offset=f'-{int(flow.BLF_START)}s'),
                                         reader=dict(decode_policy='legacy'))
                self.direct_failure(raw, kept=target == 'blf', text=UNKNOWN_TEXT)
                self.compare(self.domain(raw, '0s', '2.2s'), kept=target == 'blf', workers=False)

    def test_resampling_with_diagnostics(self):
        """开了完整性核对或追溯时的重采样也走直接导出（FIX-EXPORT-03/A2）：四种格式组合，另有一组未知报文取最近邻。
        参数: 无。返回: None。异常: 断言失败。
        对照口径见compare_diagnosed：输入追溯表与输入诊断的摘要等于只分析那次的值（BLF来源时也等于逐帧路径的值），其余与逐帧路径相同，
        开完整性核对时记下的摘要都等于文件实际内容的SHA-256。网格取0.5秒，生成帧的写出时刻在BLF里没有浮点舍入的差别。
        """
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for diagnostics in (dict(integrity=True), dict(trace=True)):
                    with self.subTest(kind=kind, target=target, diagnostics=diagnostics):
                        old, new, _ = self.compare_diagnosed(self.resampled(paths, target, diagnostics=diagnostics),
                                                             kept=kind == target, kind=kind)
                        self.assertEqual(self.counts(new), self.counts(old))
                        self.assertGreater(self.counts(new)[0][1], 0)
        with self.subTest(nearest=True):
            raw = self.nearest(self.paths('asc'), 'asc', diagnostics=dict(integrity=True, trace=True))
            old, new, _ = self.compare_diagnosed(raw, kept=True, kind='asc')
            self.assertEqual(self.counts(new), self.counts(old))

    # ---- 未知报文取最近邻（FIX-EXPORT-03/N4） ----

    def nearest(self, paths: list, target: str, *, distance: str = '0.75s', messages: bool = True, **changes) -> dict:
        """建立一份未知报文取最近邻的重采样配置（网格0.25秒、间隔上限5秒）。
        参数: paths为来源文件；target为导出格式；distance为max_distance；messages为False时不列重建规则（只对未知报文取最近邻）；
            changes覆盖或删除（值为None）顶层键。
        返回: 配置dict。异常: 无。"""
        raw = self.resampled(paths, target, period='0.25s', max_gap='5s', **changes)
        grid = raw['outputs']['can_frames']['resampling']
        grid.update(unknown_policy='nearest', max_distance=distance)
        if not messages:
            grid['messages'] = []
        return raw

    def test_nearest_unknown_messages_match_for_all_format_pairs(self):
        """未知报文取最近邻：四种格式组合、有无messages规则、整会话与只导出，两条路径的结果相同且只走直接导出。
        参数: 无。返回: None。异常: 断言失败。

        依据: 每份文件里通道2的扩展帧（样例DBC只对通道1有效，算未知报文）在0.5秒、2.5秒各一帧；网格0.25秒、最大距离0.75秒时，
        0至1.25秒、1.75至3.25秒的网格点由最近的一帧生成，1.5秒（离两帧都是1秒）不生成。0x100报文DBC认识：列入messages时插值，
        否则原样保留。远程帧、错误帧原样保留。
        """
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for messages in (True, False):
                    with self.subTest(kind=kind, target=target, messages=messages):
                        old, new = self.compare(self.nearest(paths, target, messages=messages, calculations=None),
                                                kept=kind == target, workers=False)
                        rows = self.counts(new)
                        self.assertEqual(rows, self.counts(old))
                        self.assertTrue(all(row[1] > 0 and row[3] > 0 for row in rows), rows)

    def test_nearest_distance_conflicts_and_ranges(self):
        """最近邻的边界：max_distance恰好相等时生成、小一点就不生成、一样近取较早的；同一时刻内容不同的两帧不生成；
        按窗口与显式分析范围。参数: 无。返回: None。异常: 断言失败。

        依据: 通道2的扩展帧在0.5秒、2.5秒。1.25秒离0.5秒恰0.75秒；1.5秒离两帧都是1秒，max_distance为1秒时取较早的0.5秒那帧。
        冲突的例子在0.5秒另有一帧同身份、内容不同的扩展帧，0.5秒附近的网格点因同刻冲突不生成。
        """
        paths = self.paths('asc')
        results = {}
        for distance in ('0.75s', '0.74s', '1s'):
            with self.subTest(distance=distance):
                old, new = self.compare(self.nearest(paths, 'asc', distance=distance, messages=False, calculations=None),
                                        kept=True, workers=False)
                results[distance] = self.counts(new)[0]
        # 最大距离从0.74秒放到0.75秒、再到1秒，每份文件各多生成一些网格点（总帧数随之变多）。
        self.assertLess(results['0.74s'][1], results['0.75s'][1])
        self.assertLess(results['0.75s'][1], results['1s'][1])
        rows = self.asc_rows(0)
        rows.insert(2, '   0.500000 2  18FF0000x       Tx   d 3 09 09 09')
        clash = [self.asc('clash.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            with self.subTest(case='same_time_conflict', target=target):
                old, new = self.compare(self.nearest(clash, target, messages=False, calculations=None), kept=target == 'asc',
                                        workers=False)
                self.assertGreater(self.counts(new)[0][3], 0)
        # 按窗口：active窗口不往前多取（before窗口往前1秒，网格点早于测量开始，两条路径都报“写出时间早于ASC日期行”）。
        with self.subTest(case='windows'):
            raw = self.nearest(paths, 'asc')
            self.windows(raw, {'window': 'active'})
            old, new = self.compare(raw, kept=True)
            self.assertGreater(old[-1]['old'], 1)
        with self.subTest(case='domain'):
            self.compare(self.domain(self.nearest(paths, 'blf', distance='1s'), '1s', '11.5s'), kept=False)

    def test_conditions_fall_back_to_the_existing_path(self):
        """直接导出不处理时退回原有路径，结果相同：内存额度不够收集被点名的帧。参数: 无。返回: None。异常: 断言失败。"""
        paths = self.paths('asc')
        raw = self.resampled(paths, 'blf')
        with mock.patch.object(direct_frame_export, '_WORK_COST', 1 << 60):
            self.compare(raw, kept=False, path='fallback')

    def test_budget_one_byte_short_of_temporary_arrays(self):
        """内存预算恰好差一个字节、装不下重建用的某一份临时数组时退回逐帧路径（FIX-EXPORT-03验收第1轮）。
        参数: 无。返回: None。异常: 断言失败。

        样例: 两份ASC，未知报文取最近邻，另有一条重建规则，导出BLF。对四份临时数组各做一次：把收集的帧接成整列（_seal_cost）、
        核对与分组的分段数组（第一笔_work_cost）、分组用的行号表（第二笔_work_cost）、整理生成帧（_finish_cost）。
        小样例里第一趟读文件的缓冲比这些临时数组大得多，在配置里写一个固定的预算到不了这一步；所以在选定的那笔预约之前
        把账本的上限改成“当前已用 + 这笔 − 1”，就是预算恰好差一个字节；这笔被拒之后恢复原上限，
        之后的逐帧导出与发布照常进行（样例的预算只比直接导出的固定工作内存多一点，留着它发布结果就不够用）。
        核对: 那一笔预约确实被拒；随后退回逐帧路径，结果与逐帧路径相同；两次运行结束时账本都归零（run_once核对）。
        """
        original = direct_rebuild._reserve_owned_ram
        raw = self.nearest(self.paths('asc'), 'blf')
        for slot, nth in (('_seal_cost', 1), ('_work_cost', 1), ('_work_cost', 2), ('_finish_cost', 1)):
            with self.subTest(slot=slot, nth=nth):
                seen, refused = [], []

                def short(owner, amount: int, name: str) -> None:
                    """到选定的那一笔预约时把上限调到恰好差一个字节，再照常预约；其余各笔照常预约。
                    参数: owner为记账的对象；amount为字节数；name为记账的字段名。返回: None。异常: 原预约的异常。"""
                    if name == slot:
                        seen.append(amount)
                        if len(seen) == nth:
                            budget, limit = owner._budget, owner._budget.memory_budget_bytes
                            budget.memory_budget_bytes = budget.ram_bytes + amount - 1
                            try:
                                original(owner, amount, name)
                            except BudgetExceededError:
                                refused.append(amount)
                                raise
                            finally:
                                budget.memory_budget_bytes = limit
                            return
                    original(owner, amount, name)

                with mock.patch.object(direct_rebuild, '_reserve_owned_ram', short):
                    self.compare(raw, kept=False, path='fallback')
                self.assertEqual(len(refused), 1)
                self.assertGreater(refused[0], 0)

    def test_small_chunks_and_blocks(self):
        """核对与分组每段只处理3行、生成帧每块只放4帧时，结果与逐帧路径照样相同（FIX-EXPORT-03验收第1轮）。
        参数: 无。返回: None。异常: 断言失败。

        真实数据每段十几万行、每块六万多帧，小样例只有一段一块，测不到段与段、块与块的交界；这里把两个数改小，
        再跑三组已有的对照：未知报文取最近邻的四种格式组合（分组跨段、生成帧跨块）、只对导出范围内的帧报的数据问题
        （核对跨段时先报的仍是同一帧）、CAN FD帧（跨段取原帧字段、跨块的生成帧对象）。
        """
        with mock.patch.object(direct_rebuild, '_CHUNK', 3), mock.patch.object(direct_rebuild, '_BLOCK', 4):
            self.test_nearest_unknown_messages_match_for_all_format_pairs()
            self.test_problem_frames_fail_only_inside_ranges()
            self.test_can_fd_frames()

    # ---- CAN FD帧（FIX-EXPORT-03/N5） ----

    @staticmethod
    def fd_line(time: float, identifier: int, level: int, count: int, *, size: int = 12) -> str:
        """写一行ASC的CAN FD数据帧（通道1、接收、BRS为1）。
        参数: time为行时间（秒）；identifier为ID；level为Level的原始值（16位，小端）；count为Count字节；size为数据字节数（12或8）。
        返回: 行文字。异常: 无。DLC编码按字节数取（12字节为9，8字节为8）。"""
        data = bytes([level & 0xFF, level >> 8, count] + [index for index in range(size - 3)])
        code = {8: 8, 12: 9}[size]
        return (f'{time:11.6f} CANFD   1 Rx        {identifier:x}                                   1 0 {code:x} {size} '
                + ' '.join(f'{value:02x}' for value in data))

    def fd_source(self, name: str, *, short: 'float | None' = None, classic: bool = False) -> list:
        """写一份含CAN FD帧的ASC：0x300在0、1、2、3秒（Level依次为100、700、300、900），0x301（DBC没有）在0.5、2.5秒，
        另有样例的经典帧。参数: name为文件名；short为把这一秒处的0x300改成8字节（与DBC的12字节不符）；
        classic为True时另在1.5秒加一帧经典的0x300。返回: [路径]。异常: I/O错误。"""
        lines = [(index * 0.5, line[12:]) for index, line in enumerate(self.asc_rows(0))]
        for second, level in enumerate((100, 700, 300, 900)):
            lines.append((float(second), self.fd_line(second, 0x300, level, second, size=8 if short == second else 12)[12:]))
        for second in (0.5, 2.5):
            lines.append((second, self.fd_line(second, 0x301, 5, 7)[12:]))
        if classic:
            lines.append((1.5, '1  300             Rx   d 8 01 02 03 04 05 06 07 08'))
        lines.sort(key=flow_order)
        return [self.asc(name, [f'{time:11.6f} {text}' for time, text in lines], '03:59:06.250')]

    def fd_blf(self, name: str) -> list:
        """用python-can写一份与fd_source内容对应的BLF（CAN FD帧带BRS）。参数: name为文件名。返回: [路径]。异常: 写文件错误。"""
        path = self.root / name
        frames = []
        for second, level in enumerate((100, 700, 300, 900)):
            frames.append((second, 0x300, bytes([level & 0xFF, level >> 8, second] + list(range(9)))))
        for second in (0.5, 2.5):
            frames.append((second, 0x301, bytes([5, 0, 7] + list(range(9)))))
        with self.can.BLFWriter(str(path)) as writer:
            for second, identifier, data in sorted(frames):
                writer.on_message_received(self.can.Message(timestamp=flow.BLF_START + second, arbitration_id=identifier,
                                                            is_extended_id=False, channel=0, is_fd=True, bitrate_switch=True,
                                                            data=data))
        return [str(path)]

    def test_can_fd_frames(self):
        """被重采样的报文是CAN FD帧、取最近邻的未知报文有CAN FD帧：直接导出逐帧按原帧处理，结果与原有路径相同、不退回。
        参数: 无。返回: None。异常: 断言失败。

        依据: 0x300（CAN FD，12字节）在0至3秒各一帧，网格0.25秒、间隔上限5秒时Level插值、Count与其余字节沿用较近的一帧；
        0x301是DBC没有的CAN FD帧，取最近邻时按网格整帧复制。一条规则省略is_fd而先后匹配到CAN FD帧与经典帧时，
        解码器的绑定在读取时就报“同一绑定匹配多种实际帧，请补充 is_fd: Level”；
        0x300有一帧只有8字节时，读取时就报帧长不符（带行号）。
        """
        self.use_dbc(FD_DBC)
        rule = dict(frame_id='0x300', continuous=['Level'], protected=['Count'])
        sources = (('asc', self.fd_source('fd.asc')), ('blf', self.fd_blf('fd.blf')))
        for kind, paths in sources:
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target, nearest=False):
                    old, new = self.compare(self.resampled(paths, target, period='0.25s', rule=rule, calculations=None),
                                            kept=kind == target, workers=False)
                    self.assertGreater(self.counts(new)[0][1], 0)
                with self.subTest(kind=kind, target=target, nearest=True):
                    old, new = self.compare(self.nearest(paths, target, distance='1s', calculations=None, rule=rule),
                                            kept=kind == target, workers=False)
                    self.assertGreater(self.counts(new)[0][1], 0)
        mixed = self.fd_source('mixed.asc', classic=True)
        with self.subTest(case='fd_and_classic'):
            self.direct_failure(self.resampled(mixed, 'asc', period='0.25s', rule=rule, calculations=None), kept=True,
                                text='One binding matches several frame types; add is_fd: Level')
        with self.subTest(case='fd_and_classic', merge='time_order'):
            # 按时间归并时逐帧路径分文件读取，解码器的错误包成“路径: ValueError: 原文字”。
            raw = self.resampled(mixed, 'asc', period='0.25s', rule=rule, calculations=None)
            raw['sources'][0]['file_merge'] = 'merge_by_time'
            old, _ = self.direct_failure(raw, kept=True, text='mixed.asc: ValueError: One binding matches several frame types')
        with self.subTest(case='short'):
            old, _ = self.direct_failure(self.resampled(self.fd_source('short.asc', short=2), 'asc', period='0.25s', rule=rule,
                                                        calculations=None), kept=True, text=LENGTH_TEXT)
            self.assertIn('short.asc:', old[2])


def flow_order(item):
    """ASC各行按时间排；同一时刻保持加入的先后。参数: item为(秒, 行文字)。返回: 秒。异常: 无。"""
    return item[0]


# 继承来的原帧导出对照已在test_direct_export_flow里运行，这里不重复。
for _name in [name for name in vars(flow.DirectExportFlowTests) if name.startswith('test_')]:
    setattr(DirectResamplingFlowTests, _name, None)


if __name__ == '__main__':
    unittest.main()
