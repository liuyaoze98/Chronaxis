"""整条运行流程里直接导出与原有导出的对照（FIX-EXPORT-01/D4）。

输入: 测试内构造的小ASC与小BLF（各两份文件）和样例DBC；配置用面向用户的写法，经AnalysisPlan.from_dict建立计划。
做法: 同一份配置跑两次——一次把execution.record_exports.DIRECT_EXPORT_ENABLED置为False（原帧导出走原有路径），
    一次保持True（走直接导出）——再对照两次发布出来的全部内容，并核对两次确实各走了预期的那条路径。
对照: 结果表逐字节相同；运行清单除运行编号、起止时刻、文件名里的时间后缀外逐字段相同；导出索引逐条相同；
    各份导出的清单与帧文件按test_direct_export_rules相同的规则对照（目标BLF与跨格式ASC逐字节相同，
    ASC到ASC各行时间文字与读回的帧相同）。运行失败时对照异常类型与文字。
覆盖: 分析加整会话导出、显式分析范围、窗口片段导出、只导出不分析、同时导出信号表、逐消息累计加导出、
    两份文件时间交错（按时间归并）、ASC与BLF混在一个来源里、两个来源、直接导出不处理或内存额度不够而退回原有导出、
    只在不参与计算的帧上出现的时间回退（文件内、文件交界）与写出时间规则报错；
    写法不常见的ASC（十进制、相对时间、其他解析版本、中途另有触发块、超过9位小数的时间）按记录读后由直接导出写出（FIX-EXPORT-03/N3）；
    开了完整性核对或追溯也走直接导出（FIX-EXPORT-03/A2），见compare_diagnosed的对照口径。
已知不同: 运行清单里的worker_process_count可能不同——只导出不分析时直接导出不启动文件工作进程；
    带分析时分析部分与没有请求导出时走同一条读取路径，启动的进程数与原有路径（要保留原帧）不一定相同；
    导出清单的time_precision、同格式时的format_limited_frames与ASC到ASC的字节数见test_direct_export_rules。
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import json
import re
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import record_exports
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.asc import ASCRead, ASCSpec

BLF_START = 1700000100.25  # 第一份BLF文件头的开始时刻（秒）。
ASC_EPOCH = 1783051146.25  # 带日期的ASC第一份文件日期行对应的时刻（按UTC解释，秒）。
STAMP = re.compile(r'_\d{8}_\d{6}_\d{6}')  # 发布文件名里的时间后缀。
VOLATILE = ('ended_at', 'manifest_file')  # 运行清单顶层每次运行都不同的字段。
# 两份文件里0x100报文的电压原始值（电压 = 原始值×2+1）；阈值10V把它们分成几段。
LEVELS = ((2, 8, 1, 9), (9, 0, 7, 7))


class DirectExportFlowTests(unittest.TestCase):
    """同一份配置分别走两条导出路径，发布结果相同。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 缺可选CAN依赖时跳过。"""
        try:
            import can
        except ModuleNotFoundError as error:
            self.skipTest('缺可选CAN依赖: ' + error.name)
        self.can = can
        self.temporary = TemporaryDirectory(prefix='direct-flow-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = Path(__file__).parents[2] / 'src/chronaxis/configuration/templates/shared/sample.dbc'
        self.serial = 0

    # ---- 输入 ----

    def asc_rows(self, tag, *, start=0.0):
        """生成一份ASC的8行数据，间隔0.5秒。参数: tag为0或1，选电压序列并写进扩展帧ID；start为第一行时间（秒）。
        返回: 行文字列表。异常: 无。偶数行是通道1的0x100报文（参与计算），奇数行依次是通道2的扩展帧、带DLC的远程帧、
        扩展帧、错误帧（都不参与计算）。"""
        lines = []
        for index in range(8):
            time = f'{start + index * 0.5:11.6f}'
            if index % 2 == 0:
                lines.append(f'{time} 1  100             Rx   d 2 {LEVELS[tag][index // 2]:02X} 01')
            elif index == 3:
                lines.append(f'{time} 1  1FF             Rx   r 2')
            elif index == 7:
                lines.append(f'{time} 1  ErrorFrame')
            else:
                lines.append(f'{time} 2  18FF00{tag:02X}x       Tx   d 3 01 02 03')
        return lines

    def asc(self, name, lines, clock=None):
        """写一份ASC。参数: name为文件名；lines为数据行；clock为日期行里的时刻文字，None表示不带日期。
        返回: 文件路径字符串。异常: I/O错误。"""
        head = ['base hex  timestamps absolute', 'internal events logged']
        if clock is not None:
            head = [f'date Fri Jul 3 {clock} am 2026'] + head + [f'Begin Triggerblock Fri Jul 3 {clock} am 2026']
        path = self.root / name
        path.write_bytes('\r\n'.join(head + lines + (['End TriggerBlock'] if clock is not None else [])).encode('ascii') + b'\r\n')
        return str(path)

    def blf(self, name, tag, start):
        """用python-can写一份BLF，内容与asc_rows对应。参数: name为文件名；tag为0或1；start为第一帧时刻（秒）。
        返回: 文件路径字符串。异常: 写文件错误。"""
        can, path = self.can, self.root / name
        with can.BLFWriter(str(path)) as writer:
            for index in range(8):
                time = start + index * 0.5
                if index % 2 == 0:
                    message = can.Message(timestamp=time, arbitration_id=0x100, is_extended_id=False, channel=0,
                                          data=bytes([LEVELS[tag][index // 2], 1]))
                elif index == 3:
                    message = can.Message(timestamp=time, arbitration_id=0x1FF, is_extended_id=False, channel=0,
                                          is_remote_frame=True, dlc=2)
                elif index == 7:
                    message = can.Message(timestamp=time, is_error_frame=True, channel=0, is_extended_id=False)
                else:
                    message = can.Message(timestamp=time, arbitration_id=0x18FF0000 + tag, is_extended_id=True, channel=1,
                                          data=b'\x01\x02\x03', is_rx=False)
                writer.on_message_received(message)
        return str(path)

    def paths(self, kind, *, gap=10.0):
        """写一个来源的两份文件。参数: kind为'asc'或'blf'；gap为第二份文件比第一份晚开始的秒数（1.25时两份文件逐帧交错）。
        返回: 两个路径字符串的列表。异常: I/O错误。ASC带日期行，各行时间从0起。"""
        if kind == 'asc':
            second = '03:59:16.250' if gap == 10.0 else '03:59:07.500'
            return [self.asc('a1.asc', self.asc_rows(0), '03:59:06.250'), self.asc('a2.asc', self.asc_rows(1), second)]
        return [self.blf('b1.blf', 0, BLF_START), self.blf('b2.blf', 1, BLF_START + gap)]

    def config(self, paths, target, **changes):
        """建立一份配置：电压积分加原帧导出。参数: paths为来源文件；target为导出格式；changes覆盖或删除（值为None）顶层键。
        返回: 配置dict。异常: 无。"""
        raw = dict(config_version=4, dataset=dict(name='flow'), metadata={'device_label': 'school'},
                   sources=[dict(paths=paths, dbc_by_channel={'1': str(self.dbc)})],
                   signals=[dict(name='voltage', field=dict(frame_id=256, signal='Voltage'), dtype='float64', unit='V', valid_for='3s')],
                   calculations=[dict(name='area', operation='integral', expr='voltage')],
                   outputs=dict(can_frames=dict(format=target, split=False, name='frames')))
        for key, value in changes.items():
            if value is None:
                raw.pop(key, None)
            else:
                raw[key] = value
        return raw

    @staticmethod
    def windows(raw, scope):
        """给配置加上阈值规则与两个窗口，并把原帧导出改成按窗口片段。参数: raw为配置；scope为导出范围的写法。
        返回: None。异常: 无。"""
        raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='voltage > 10',
                             duration_comparison='>=', minimum_duration='0s')]
        raw['windows'] = [dict(name='active', rule='high', pre='0s', post='0s'),
                          dict(name='before', rule='high', pre='1s', post='0.5s')]
        raw['outputs']['can_frames']['scope'] = scope

    # ---- 运行与对照 ----

    def run_once(self, raw: dict, direct: bool) -> tuple:
        """按一条导出路径跑一次并发布。参数: raw为配置；direct为是否允许直接导出。
        返回: ('ok', 发布目录, 发布清单, 调用次数dict)或('error', 异常类型, 文字, 调用次数dict)。异常: 无。
        调用次数: direct为直接导出，old为原有逐帧导出，fallback为从直接导出退回原有路径（另建游标重读来源）的次数——
        退回后在重读时就失败的情况old为0，要看fallback（FIX-EXPORT-03）。"""
        self.serial += 1
        calls = dict(direct=0, old=0, fallback=0)

        def counted(name, original):
            """包一层计数。参数: name为calls里的键；original为原函数。返回: 包装后的函数。异常: 无。"""
            def wrapped(*args, **kwargs):
                """计数后原样调用。参数: 原参数。返回: 原返回值。异常: 原异常。"""
                calls[name] += 1
                return original(*args, **kwargs)
            return wrapped

        work, output = self.root / f'work-{self.serial}', self.root / f'published-{self.serial}'
        with mock.patch.object(record_exports, 'DIRECT_EXPORT_ENABLED', direct), \
                mock.patch.object(record_exports, 'export_frames_directly', counted('direct', record_exports.export_frames_directly)), \
                mock.patch.object(record_exports, 'export_can_frames', counted('old', record_exports.export_can_frames)), \
                mock.patch.object(record_exports.RecordExports, '_fall_back', counted('fallback', record_exports.RecordExports._fall_back)):
            try:
                # 两条路径的结果要逐字节对照；HTML报告（默认写，HTML-REPORT-01/C1）写着生成时间与耗时，这里关掉。
                plan = AnalysisPlan.from_dict({**deepcopy(raw), 'outputs': {**deepcopy(raw['outputs']), 'html_report': False}})
                with AnalysisRunner().run(plan, work) as result:
                    budget = result.spool.budget
                    published = result.write(output)
            except Exception as error:
                # 失败后不留工作目录里的导出内容。
                self.assertEqual([item for item in work.rglob('frames.*')] if work.exists() else [], [])
                return 'error', type(error), str(error), calls
        self.assertEqual(budget.ram_bytes, 0)
        return 'ok', output, published, calls

    @staticmethod
    def plain(text):
        """去掉文字里的发布时间后缀。参数: text为文件名或清单文字。返回: str。异常: 无。"""
        return STAMP.sub('', text)

    def tree(self, output):
        """列出发布目录里的全部文件。参数: output为发布目录。返回: {去掉时间后缀的相对路径: Path}。异常: I/O错误。"""
        return {self.plain(item.relative_to(output).as_posix()): item for item in sorted(output.rglob('*')) if item.is_file()}

    def frames(self, path):
        """由原读取器读回一份ASC导出。参数: path为frames.asc。返回: [(行时间纳秒, 原帧, DLC码)]。异常: 读取器的异常。"""
        with ASCRead(ASCSpec(path), ResourceBudget(), retain_original=False, retain_source_time=True) as reader:
            return [(record.time_ns, record.frame, record.dlc_code) for record in reader]

    def compare(self, raw, *, kept, expect='ok', path='direct', workers=True, text=None, same_text=True):
        """同一份配置走两条路径并对照。

        参数: raw为配置；kept为来源里是否有与导出同格式的文件（这些文件的行或对象被直接导出原样保留）；
            expect为'ok'或'error'；path为允许直接导出的那次预期实际走的路径：'direct'只调用直接导出，
            'fallback'先调用直接导出、再退回原有导出，'old'不满足进入条件、只调用原有导出；
            workers为False时不对照运行清单里的文件工作进程数；text为期望出现在报错文字里的片段；
            same_text为False时只要求两条路径的异常类型相同（文字里带各自的字节数）。
        返回: (原有路径的结果, 直接路径的结果)。异常: 断言失败。
        """
        old, new = self.run_once(raw, False), self.run_once(raw, True)
        self.assertEqual(old[0], expect, old)
        self.assertEqual(old[-1]['direct'], 0)
        if expect == 'error':
            self.assertEqual(new[:3] if same_text else new[:2], old[:3] if same_text else old[:2])
            if text is not None:
                self.assertIn(text, old[2])
                self.assertIn(text, new[2])
            return old, new
        self.assertEqual(new[0], 'ok', new)
        self.assertGreater(old[-1]['old'], 0)
        if path == 'direct':
            self.assertEqual(new[-1], dict(direct=1, old=0, fallback=0))
        elif path == 'fallback':
            self.assertEqual(new[-1], dict(direct=1, old=old[-1]['old'], fallback=1))
        else:
            self.assertEqual(new[-1], old[-1])
        first, second = self.tree(old[1]), self.tree(new[1])
        self.assertEqual(list(second), list(first))
        target = raw['outputs']['can_frames']['format']
        for name in first:
            one, two = first[name], second[name]
            if name == 'run_manifest.json':
                self.assertEqual(self.manifest(two, workers), self.manifest(one, workers))
            elif name == 'exports.jsonl':
                loose = self.loose_sizes(target, kept) if path == 'direct' else ()
                self.assertEqual(self.index(two, loose), self.index(one, loose))
            elif name.endswith('/manifest.json') and '"can_frames"' in one.read_text(encoding='utf-8'):
                self.export_manifest(one, two, target, kept and path == 'direct')
            elif name.endswith('/frames.asc') and kept and path == 'direct':
                self.kept_lines(one, two)
            else:
                # 结果表、信号导出、目标BLF、跨格式的ASC，以及退回原有导出时的全部文件：逐字节相同。
                self.assertEqual(two.read_bytes(), one.read_bytes(), name)
        return old, new

    def manifest(self, path, workers):
        """读运行清单并去掉每次运行都不同的内容。参数: path为清单文件；workers为是否保留文件工作进程数。
        返回: dict。异常: I/O或JSON错误。"""
        document = json.loads(self.plain(path.read_text(encoding='utf-8')))
        for key in VOLATILE:
            document.pop(key, None)
        for key in ('run_id', 'started_at') + (() if workers else ('worker_process_count',)):
            document['run'].pop(key, None)
        return document

    @staticmethod
    def loose_sizes(target, kept):
        """列出原帧导出里字节数已知会不同的文件。参数: target为导出格式；kept为是否有原样保留的帧。返回: 文件名tuple。异常: 无。
        目标BLF时清单里time_precision的取值不同；保留原行时ASC行内空白不同，清单里的format_limited_frames也可能不同。"""
        return (('manifest.json',) if target == 'blf' or kept else ()) + (('frames.asc',) if kept else ())

    @staticmethod
    def index(path, loose):
        """读导出索引。参数: path为exports.jsonl；loose为原帧导出里不比较字节数的文件名。返回: 记录列表。异常: I/O或JSON错误。"""
        records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        for record in records:
            for item in record['files']:
                if record['export_type'] == 'can_frames' and item['name'] in loose:
                    item.pop('bytes')
        return records

    def export_manifest(self, old, new, target, kept):
        """对照一份原帧导出的清单。参数: old、new为两条路径的manifest.json；target为导出格式；kept为是否有原样保留的帧。
        返回: None。异常: 断言失败。"""
        first, second = json.loads(old.read_text(encoding='utf-8')), json.loads(new.read_text(encoding='utf-8'))
        different = {'files'} | ({'time_precision'} if target == 'blf' and second.get('time_precision') != first.get('time_precision')
                                 else set()) | ({'format_limited_frames'} if kept else set())
        self.assertEqual({key: value for key, value in second.items() if key not in different},
                         {key: value for key, value in first.items() if key not in different}, new)
        self.assertLessEqual(second['format_limited_frames'], first['format_limited_frames'])
        self.assertEqual([item['name'] for item in second['files']], [item['name'] for item in first['files']])

    def kept_lines(self, old, new):
        """对照ASC到ASC的帧文件：文件头与结尾相同，各行时间文字相同，读回的帧相同。参数: old、new为两份frames.asc。
        返回: None。异常: 断言失败。
        报文行以时间开头，前面可以有空格：直接导出照抄原行，逐帧导出按生成格式重写，生成的CAN FD行时间右对齐、前面有空格（BUG-ASC-005）。"""
        before, after = old.read_bytes().split(b'\r\n'), new.read_bytes().split(b'\r\n')
        self.assertEqual(len(after), len(before), new)
        for one, two in zip(before, after):
            if one.lstrip()[:1].isdigit():
                self.assertEqual(two.split()[0], one.split()[0], new)
            else:
                self.assertEqual(two, one, new)
        self.assertEqual(self.frames(new), self.frames(old), new)

    # ---- 情形 ----

    def test_session_export_with_analysis(self):
        """分析加整会话导出：四种格式组合，未限定与显式分析范围。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            first = 0.0 if kind == 'asc' else BLF_START
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    self.compare(self.config(paths, target), kept=kind == target)
                    # 显式范围从第一份文件中间到第二份文件中间；BLF来源未声明时区，分析时间是自文件头起的记录时刻。
                    domain = dict(start=f'{first + 1.0}s', end=f'{first + 11.5}s')
                    self.compare(self.config(paths, target, dataset=dict(name='flow', domain=domain)), kept=kind == target)

    def test_window_exports_keep_numbering(self):
        """按窗口片段导出：单个窗口与全部窗口，导出目录编号、片段归属与内容相同。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for scope in ({'windows': 'all'}, {'window': 'before'}):
                    with self.subTest(kind=kind, target=target, scope=scope):
                        raw = self.config(paths, target)
                        self.windows(raw, scope)
                        old, _ = self.compare(raw, kept=kind == target)
                        # 确实导出了不止一个片段。
                        self.assertGreater(old[-1]['old'], 1)

    def test_signal_table_and_frames_share_the_index(self):
        """同时导出信号表与原帧：两种导出交替登记，编号与原有路径相同。参数: 无。返回: None。异常: 断言失败。"""
        for kind, target in (('asc', 'asc'), ('blf', 'asc'), ('asc', 'blf')):
            with self.subTest(kind=kind, target=target):
                raw = self.config(self.paths(kind), target)
                self.windows(raw, {'windows': 'all'})
                raw['outputs']['signal_csv'] = dict(signals=['voltage'], scope={'window': 'active'})
                old, _ = self.compare(raw, kept=kind == target)
                types = [json.loads(line)['export_type'] for line in self.tree(old[1])['exports.jsonl'].read_text(encoding='utf-8').splitlines()]
                self.assertIn('signal_csv', types)
                self.assertIn('can_frames', types)
                raw = self.config(self.paths(kind), target)
                raw['outputs']['signal_csv'] = dict(signals=['voltage'])
                self.compare(raw, kept=kind == target)

    def test_export_only(self):
        """只导出不分析：不建立来源游标，结果与原有路径相同；空来源写出空导出。参数: 无。返回: None。异常: 断言失败。

        配置里仍声明了信号（signals是必填项），但没有任何计算、规则或信号导出用到它，来源只为原帧导出而读。
        """
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    raw = self.config(paths, target, calculations=None)
                    with mock.patch('chronaxis.execution.record_session_calculations.RecordSourceCursor',
                                    side_effect=AssertionError('只导出时不应建立来源游标')):
                        new = self.run_once(raw, True)
                    self.assertEqual(new[0], 'ok', new)
                    self.compare(raw, kept=kind == target, workers=False)
        empty = [self.asc('empty.asc', [], '03:59:06.250')]
        self.compare(self.config(empty, 'asc', calculations=None), kept=True, workers=False)

    def test_message_calculation_with_export(self):
        """逐消息累计加整会话导出：去掉导出后来源不再按整个来源观测时间，累计结果与导出仍相同。
        参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    raw = self.config(self.paths(kind), target, calculations=None, message_calculations=[dict(
                        name='sum', expr='voltage * period', unit='V*s', parameters=dict(period=dict(unit='s', value=0.5)),
                        update_message=dict(frame_id=256))])
                    raw['signals'][0].pop('valid_for')
                    raw['signals'][0]['period'] = '1s'
                    self.compare(raw, kept=kind == target)

    def test_interleaved_files_and_mixed_formats(self):
        """两份文件逐帧交错（按时间归并），以及ASC与BLF混在一个来源里。参数: 无。返回: None。异常: 断言失败。"""
        for kind in ('asc', 'blf'):
            paths = self.paths(kind, gap=1.25)
            for target in ('asc', 'blf'):
                with self.subTest(kind=kind, target=target):
                    raw = self.config(paths, target)
                    raw['sources'][0]['file_merge'] = 'merge_by_time'
                    # 走直接导出后，分析部分与没有请求导出时走同一条路径（这里是按时间归并的并行读取），
                    # 运行清单里的文件工作进程数随之不同；原有路径因为要保留原帧不走那条路径。
                    self.compare(raw, kept=kind == target, workers=False)
                    self.windows(raw, {'windows': 'all'})
                    self.compare(raw, kept=kind == target, workers=False)
        # ASC各行时间是自1970年起的秒数、没有日期行，BLF文件头带日期；整个来源平移回0附近，导出按记录时钟写出。
        rows = self.asc_rows(0, start=BLF_START)
        mixed = [self.asc('m1.asc', rows), self.blf('m2.blf', 1, BLF_START + 10)]
        for target in ('asc', 'blf'):
            with self.subTest(mixed=target):
                raw = self.config(mixed, target)
                raw['sources'][0]['time'] = dict(offset=f'-{int(BLF_START)}s')
                raw['outputs']['can_frames'].update(source_time_reference='epoch')
                self.compare(raw, kept=True)

    def test_move_to_follow_volumes(self):
        """两份文件逐帧交错时选file_merge: move_to_follow（VOLUME-JOIN-01）：后一份整体平移接在前一份后面。
        导出ASC时直接导出与原有导出按本模块的口径对照（结果表、运行清单含平移说明、导出索引与文件）。
        导出BLF时只对照读回的帧：原有导出经python-can按浮点秒写对象时间，直接导出写精确纳秒；本模块其余用例的时间都是
        二进制浮点能精确表示的值（0.25秒的倍数），两条路径逐字节相同；平移量带1微秒的间隔，第二份文件的对象时间在
        原有导出里有几十纳秒的浮点截断（实测47纳秒），读回成python-can的浮点秒后相同。参数: 无。返回: None。异常: 断言失败。"""
        import can
        for kind in ('asc', 'blf'):
            paths = self.paths(kind, gap=1.25)
            with self.subTest(kind=kind, target='asc'):
                raw = self.config(paths, 'asc')
                raw['sources'][0]['file_merge'] = 'move_to_follow'
                # 平移后按给出的先后接续读取，直接导出与原有导出的运行清单（含文件工作进程数）应完全相同。
                self.compare(raw, kept=kind == 'asc')
            with self.subTest(kind=kind, target='blf'):
                raw = self.config(paths, 'blf')
                raw['sources'][0]['file_merge'] = 'move_to_follow'
                frames, notes = [], []
                for direct in (False, True):
                    outcome = self.run_once(raw, direct)
                    self.assertEqual(outcome[0], 'ok', outcome)
                    tree = self.tree(outcome[1])
                    name = next(item for item in tree if item.endswith('frames.blf'))
                    with can.BLFReader(str(tree[name])) as reader:
                        frames.append([(message.timestamp, message.arbitration_id, message.channel, bytes(message.data))
                                       for message in reader])
                    notes.append(json.loads(tree['run_manifest.json'].read_text(encoding='utf-8'))['run']['file_merge_notes'])
                self.assertEqual(frames[1], frames[0])
                self.assertEqual(notes[1], notes[0])
                self.assertTrue(any(note.startswith('move_to_follow: ') for note in notes[0]))

    def test_unsupported_content_falls_back(self):
        """直接导出不处理的内容：丢弃已写内容，重读来源走原有导出，发布结果与原有路径逐字节相同。
        参数: 无。返回: None。异常: 断言失败。

        第一份文件中途另有一个触发块，块内时间从0重新计（原读取器按“本块重新计时”解释，日期参照随之改变）：
        直接导出假定一个文件内日期参照不变，按记录读时发现后交回原有路径（FIX-EXPORT-03起，小数多于9位的时间改为按记录读，不再退回）。
        """
        rows = self.asc_rows(0)
        rows[4:4] = ['End TriggerBlock', 'Begin Triggerblock Fri Jul 3 05:00:00.000 am 2026']
        rows[6:] = [f'{index * 0.5:11.6f}' + line[11:] for index, line in enumerate(rows[6:])]
        paths = [self.asc('f1.asc', rows, '03:59:06.250'), self.asc('f2.asc', self.asc_rows(1), '06:00:00.000')]
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                self.compare(self.config(paths, target), kept=True, path='fallback')
                raw = self.config(paths, target)
                self.windows(raw, {'windows': 'all'})
                raw['outputs']['signal_csv'] = dict(signals=['voltage'])
                self.compare(raw, kept=True, path='fallback')
                self.compare(self.config(paths, target, calculations=None), kept=True, path='fallback', workers=False)

    def layout_asc(self, name, head, lines):
        """写一份头部写法可以指定的ASC（带日期行与触发块）。参数: name为文件名；head为base行；lines为数据行。
        返回: 文件路径字符串。异常: I/O错误。"""
        clock = 'Fri Jul 3 03:59:06.250 am 2026'
        text = [f'date {clock}', head, 'internal events logged', f'Begin Triggerblock {clock}'] + lines + ['End TriggerBlock']
        path = self.root / name
        path.write_bytes('\r\n'.join(text).encode('ascii') + b'\r\n')
        return str(path)

    def test_asc_layouts_read_record_by_record(self):
        """写法不常见的ASC按记录读，仍由直接导出写出，结果与原有路径相同、不退回（FIX-EXPORT-03/N3）。参数: 无。返回: None。异常: 断言失败。

        整个文件按记录读（十进制、相对时间、统计尾专用与Sclicer解析版本）时各行由字段生成，ASC到ASC也逐字节相同；
        读到中途才改为按记录读（第二个触发块按“距测量开始”解释、超过9位小数的时间）时前一部分保留原行，按保留原行的规则对照。
        """
        rows = self.asc_rows(0)
        decimal = [line.replace(' 100 ', ' 256 ').replace('18FF0000x', '419364864x').replace(' 1FF ', ' 511 ') for line in rows]
        relative = [f'{0.0 if index == 0 else 0.5:11.6f}' + line[11:] for index, line in enumerate(rows)]
        # 第二个触发块从测量开始后4秒起，块内行时间仍从测量开始算（4秒起）。
        blocks = rows + ['End TriggerBlock', 'Begin Triggerblock Fri Jul 3 03:59:10.250 am 2026'] + self.asc_rows(1, start=4.0)
        precise = list(rows)
        precise[1] = precise[1].replace('0.500000', '0.5000000001')
        whole = [('decimal', [self.layout_asc('dec.asc', 'base dec  timestamps absolute', decimal)], None),
                 ('relative', [self.layout_asc('rel.asc', 'base hex  timestamps relative', relative)], None),
                 ('statistics', [self.layout_asc('stat.asc', 'base hex  timestamps absolute', rows)], 'vector-asc-statistics-v1'),
                 ('sclicer', [self.layout_asc('scl.asc', 'base hex  timestamps absolute', rows)], 'sclicer-asc-v1')]
        partly = [('blocks', [self.layout_asc('blocks.asc', 'base hex  timestamps absolute', blocks)], None),
                  ('precise', [self.layout_asc('precise.asc', 'base hex  timestamps absolute', precise)], None)]
        for kept, cases in ((False, whole), (True, partly)):
            for name, paths, version in cases:
                for target in ('asc', 'blf'):
                    with self.subTest(case=name, target=target):
                        raw = self.config(paths, target)
                        if version is not None:
                            raw['sources'][0]['reader'] = dict(version=version)
                        self.compare(raw, kept=kept and target == 'asc')
        # 按窗口导出，以及与普通写法的文件交错按时间归并。
        with self.subTest(case='decimal', windows=True):
            raw = self.config(whole[0][1], 'asc')
            self.windows(raw, {'windows': 'all'})
            self.compare(raw, kept=False)
        mixed = [self.layout_asc('dec2.asc', 'base dec  timestamps absolute', decimal),
                 self.asc('hex2.asc', self.asc_rows(1), '03:59:07.500')]
        for target in ('asc', 'blf'):
            with self.subTest(case='time_order', target=target):
                raw = self.config(mixed, target)
                raw['sources'][0]['file_merge'] = 'merge_by_time'
                self.compare(raw, kept=target == 'asc', workers=False)

    def test_small_memory_budget_falls_back(self):
        """内存额度不够直接导出时退回原有导出，不因此失败。参数: 无。返回: None。异常: 断言失败。

        直接导出要先预约64 MiB的工作内存，额度恰为64 MiB时加上导出对象自己的记账就不够；原有导出逐帧写出，用得少。
        """
        for kind, target in (('asc', 'blf'), ('blf', 'asc')):
            with self.subTest(kind=kind, target=target):
                raw = self.config(self.paths(kind), target, execution=dict(memory_budget_bytes=64 * 1024 * 1024))
                self.compare(raw, kept=False, path='fallback')

    def test_two_sources(self):
        """两个来源：被导出的来源也参与计算、或用户写了分析范围时走直接导出；否则保持原有路径。参数: 无。返回: None。异常: 断言失败。

        被导出的来源不参与计算、又未限定分析范围时，原有路径把它的首末时间计入了分析范围；
        分出去会改变另一个来源的计算所见的范围，所以这种情况不走直接导出。
        """
        bus = [self.asc('s1.asc', self.asc_rows(0), '03:59:06.250')]
        other = [self.asc('s2.asc', self.asc_rows(1, start=2.0), '03:59:06.250')]

        def config(exported, signals):
            """建立两个来源的配置。参数: exported为被导出的来源名；signals为[(信号名, 来源名)]。返回: 配置dict。异常: 无。"""
            raw = self.config(bus, 'asc', execution=dict(process_count=1))
            raw['sources'] = [dict(name='bus', paths=bus, dbc_by_channel={'1': str(self.dbc)}, time=dict(clock='shared')),
                              dict(name='other', paths=other, dbc_by_channel={'1': str(self.dbc)}, time=dict(clock='shared'))]
            raw['signals'] = [dict(name=name, source=source, field=dict(channel=1, frame_id=256, signal='Voltage'), dtype='float64',
                                   unit='V', valid_for='3s') for name, source in signals]
            raw['calculations'] = [dict(name='area_' + name, operation='integral', expr=name) for name, _ in signals]
            raw['outputs']['can_frames']['source'] = exported
            return raw

        self.compare(config('bus', [('voltage', 'bus'), ('second', 'other')]), kept=True)
        self.compare(config('other', [('voltage', 'bus')]), kept=True, path='old')
        # 写了分析范围时，分析所见的范围不随被导出来源的首末时间变：它不参与计算也走直接导出（FIX-EXPORT-03）。
        for domain in (dict(start='0.5s', end='4s'), dict(start='0s', end='60s')):
            with self.subTest(domain=domain):
                raw = config('other', [('voltage', 'bus')])
                raw['dataset'] = dict(name='flow', domain=domain)
                self.compare(raw, kept=True, workers=False)

    # ---- 开了完整性核对或追溯（FIX-EXPORT-03/A2） ----

    @staticmethod
    def diagnosis_facts(document: dict) -> tuple:
        """取运行清单里随分析读法变的两样：各来源输入诊断的摘要，以及输入追溯表在发布清单里的一项（字节数与摘要）。
        参数: document为manifest()读出的运行清单。返回: (摘要列表, 输入追溯表那一项的列表)。异常: 无。"""
        digests = [item.get('sha256') for item in document['run'].get('input_diagnostics', ())]
        return digests, [item for item in document.get('outputs', ()) if 'input_trace' in item.get('name', '')]

    @staticmethod
    def without_diagnosis(document: dict) -> dict:
        """去掉运行清单里随分析读法变的部分与导出索引一项的字节数、摘要，供两条路径对照其余内容。
        参数: document为manifest()读出的运行清单（原地修改）。返回: document。异常: 无。
        导出索引的内容另由index()逐条对照；它记着各导出文件的字节数与摘要，保留原行时这些已知会不同。"""
        for item in document['run'].get('input_diagnostics', ()):
            item.pop('sha256', None)
        for item in document.get('outputs', ()):
            if 'input_trace' in item.get('name', '') or item.get('name') == 'exports.jsonl':
                item.pop('bytes', None)
                item.pop('sha256', None)
        return document

    def assert_digests(self, tree: dict) -> None:
        """核对一次发布里记下的每个摘要都等于该文件实际内容的SHA-256：运行清单的发布文件、导出索引与各份导出清单里的文件。
        参数: tree为tree()的结果。返回: None。异常: 断言失败。"""
        checked = 0
        manifest = json.loads(self.plain(tree['run_manifest.json'].read_text(encoding='utf-8')))
        for item in manifest.get('outputs', ()):
            if 'sha256' in item:
                self.assertEqual(sha256(tree[item['name']].read_bytes()).hexdigest(), item['sha256'], item['name'])
                checked += 1
        if 'exports.jsonl' in tree:
            for line in tree['exports.jsonl'].read_text(encoding='utf-8').splitlines():
                record = json.loads(line)
                for item in record['files']:
                    path = tree[f'exports/{record["directory"]}/{item["name"]}']
                    self.assertEqual(sha256(path.read_bytes()).hexdigest(), item['sha256'], path)
                    checked += 1
                listed = json.loads(tree[f'exports/{record["directory"]}/manifest.json'].read_text(encoding='utf-8'))
                for item in listed['files']:
                    self.assertEqual(sha256(tree[f'exports/{record["directory"]}/{item["name"]}'].read_bytes()).hexdigest(),
                                     item['sha256'])
                    checked += 1
        self.assertGreater(checked, 0)

    def compare_diagnosed(self, raw: dict, *, kept: bool, kind: str, workers: bool = True) -> tuple:
        """开了完整性核对或追溯时对照：逐帧路径、直接导出，以及同一份配置去掉原帧导出后只分析的一次。

        参数: raw为配置（diagnostics里开了integrity或trace）；kept为来源里是否有与导出同格式的文件；kind为来源格式'asc'或'blf'；
            workers为False时不对照运行清单里的文件工作进程数。
        返回: (原有路径的结果, 直接路径的结果, 只分析的结果)。异常: 断言失败。
        口径（BUG-TRACE-001，用户定为“与只分析时一致”）: 允许直接导出的那次只调用直接导出；结果表、导出索引、各份导出的清单与帧文件
            按compare()的规则与逐帧路径相同；输入追溯表与运行清单里输入诊断的摘要等于只分析那次的值——BLF来源时同样等于逐帧路径的值，
            ASC来源时逐帧路径数全部报文的记录序号，这两样与它不同；开了完整性核对时记下的每个摘要都等于文件实际内容的SHA-256。
        """
        analysis = deepcopy(raw)
        analysis['outputs'] = {key: value for key, value in raw['outputs'].items() if key != 'can_frames'}
        alone, old, new = self.run_once(analysis, True), self.run_once(raw, False), self.run_once(raw, True)
        self.assertEqual((alone[0], old[0], new[0]), ('ok', 'ok', 'ok'), (alone, old, new))
        self.assertEqual(old[-1]['direct'], 0)
        self.assertGreater(old[-1]['old'], 0)
        self.assertEqual(new[-1], dict(direct=1, old=0, fallback=0))
        first, second, single = self.tree(old[1]), self.tree(new[1]), self.tree(alone[1])
        self.assertEqual(list(second), list(first))
        target = raw['outputs']['can_frames']['format']
        loose = self.loose_sizes(target, kept)
        diagnostics = raw.get('diagnostics', {})
        for name in first:
            one, two = first[name], second[name]
            if name == 'run_manifest.json':
                before, after, only = (self.manifest(path, workers) for path in (one, two, single[name]))
                self.assertEqual(self.diagnosis_facts(after), self.diagnosis_facts(only))
                if kind == 'blf':
                    self.assertEqual(self.diagnosis_facts(after), self.diagnosis_facts(before))
                self.assertEqual(self.without_diagnosis(after), self.without_diagnosis(before))
            elif 'input_trace' in name:
                self.assertEqual(two.read_bytes(), single[name].read_bytes(), name)
                if kind == 'blf':
                    self.assertEqual(two.read_bytes(), one.read_bytes(), name)
            elif name == 'exports.jsonl':
                strip = [self.index(path, loose) for path in (one, two)]
                for records in strip:
                    for record in records:
                        for item in record['files']:
                            if item['name'] in loose:
                                item.pop('sha256', None)
                self.assertEqual(strip[1], strip[0])
            elif name.endswith('/manifest.json') and '"can_frames"' in one.read_text(encoding='utf-8'):
                self.export_manifest(one, two, target, kept)
            elif name.endswith('/frames.asc') and kept:
                self.kept_lines(one, two)
            else:
                self.assertEqual(two.read_bytes(), one.read_bytes(), name)
        if diagnostics.get('integrity'):
            self.assert_digests(second)
        if diagnostics.get('trace'):
            self.assertTrue(any('input_trace' in name for name in second))
        return old, new, alone

    def test_diagnostics_use_direct_export(self):
        """开了完整性核对或追溯也走直接导出（FIX-EXPORT-03/A2）：四种格式组合，整会话与按窗口。参数: 无。返回: None。异常: 断言失败。

        样例ASC里不参与计算的报文（扩展帧、远程帧、错误帧）与0x100报文交替：逐帧路径保留原帧时原记录序号数全部报文（0,2,4…），
        只分析与直接导出只数参与计算的报文（0,1,2…），输入追溯表与输入诊断的摘要因此只在ASC来源时与逐帧路径不同。
        """
        for kind in ('asc', 'blf'):
            paths = self.paths(kind)
            for target in ('asc', 'blf'):
                for diagnostics in (dict(integrity=True), dict(trace=True)):
                    with self.subTest(kind=kind, target=target, diagnostics=diagnostics):
                        old, new, _ = self.compare_diagnosed(self.config(paths, target, diagnostics=diagnostics),
                                                             kept=kind == target, kind=kind)
                        if kind == 'asc' and 'trace' in diagnostics:
                            # 已知不同确实出现：ASC来源的输入追溯表与逐帧路径不同（原记录序号的数法不同）。
                            name = next(item for item in self.tree(old[1]) if 'input_trace' in item)
                            self.assertNotEqual(self.tree(new[1])[name].read_bytes(), self.tree(old[1])[name].read_bytes())
                    with self.subTest(kind=kind, target=target, diagnostics=diagnostics, windows=True):
                        raw = self.config(paths, target, diagnostics=diagnostics)
                        self.windows(raw, {'windows': 'all'})
                        old, _, _ = self.compare_diagnosed(raw, kept=kind == target, kind=kind)
                        self.assertGreater(old[-1]['old'], 1)

    def test_empty_window_segment(self):
        """窗口片段与观测没有交集（实际范围为None）时，直接导出照样写出一份空导出并按原有导出的方式登记（FIX-EXPORT-03/A2发现）。
        参数: 无。返回: None。异常: 断言失败。

        依据: 0x100在0、1、2、3秒，最后一帧（3秒）电压从3V升到19V；start_only规则在3秒触发，窗口[3秒, 4秒)与观测[0秒, 3秒]
        只相接于3秒，这个片段没有实际范围。此前直接导出遇到这种片段报TypeError；开着诊断的配置走原有导出，所以没有暴露。
        """
        rows = [f'{second:11.6f} 1  100             Rx   d 2 {level:02X} 01' for second, level in ((0, 2), (1, 1), (2, 1), (3, 9))]
        paths = [self.asc('edge.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            for diagnostics in ({}, dict(integrity=True)):
                with self.subTest(target=target, diagnostics=diagnostics):
                    raw = self.config(paths, target, dataset=dict(name='flow', domain=dict(start='0s', end='6s')),
                                      **({'diagnostics': diagnostics} if diagnostics else {}))
                    raw['rules'] = [dict(name='rise', rule_type='start_only', condition='voltage > 10', emit_initial=True,
                                         window_duration='1s')]
                    raw['windows'] = [dict(name='after', rule='rise', anchor='point', pre='0s', post='1s', merge='none')]
                    raw['outputs']['can_frames']['scope'] = {'windows': 'all'}
                    if diagnostics:
                        old, new, _ = self.compare_diagnosed(raw, kept=target == 'asc', kind='asc')
                    else:
                        old, new = self.compare(raw, kept=target == 'asc')
                    records = [json.loads(line) for line in self.tree(new[1])['exports.jsonl'].read_text(encoding='utf-8').splitlines()]
                    self.assertEqual([record['interval'] for record in records], [None])

    def test_conditions_that_keep_the_existing_path(self):
        """开启完整性核对或追溯不再让原帧导出改走原有路径（FIX-EXPORT-03/A2），对照见test_diagnostics_use_direct_export；
        总开关关闭时仍走原有路径。参数: 无。返回: None。异常: 断言失败。

        重采样自FIX-EXPORT-02（未知报文原样保留）与FIX-EXPORT-03（未知报文取最近邻）起走直接导出，两条路径的对照在
        test_direct_export_resampling。
        """
        paths = self.paths('asc')
        for diagnostics in (dict(integrity=True), dict(trace=True)):
            with self.subTest(diagnostics=diagnostics):
                raw = self.config(paths, 'asc', diagnostics=diagnostics)
                old, new = self.run_once(raw, False), self.run_once(raw, True)
                self.assertEqual((old[0], new[0]), ('ok', 'ok'), (old, new))
                self.assertEqual((old[-1]['direct'], new[-1]), (0, dict(direct=1, old=0, fallback=0)))
                self.assertGreater(old[-1]['old'], 0)

    def test_failures_report_the_same_error(self):
        """运行失败时两条路径报同样的错。参数: 无。返回: None。异常: 断言失败。

        时间回退只出现在不参与计算的帧上：原有路径在读取时发现，直接导出在写出时发现，说明相同。
        """
        # 文件内回退：第二行（扩展帧）的时间早于第一行。
        rows = self.asc_rows(0, start=1.0)
        rows[1] = rows[1].replace('1.500000', '0.250000')
        inside = [self.asc('e1.asc', rows, '03:59:06.250')]
        for target in ('asc', 'blf'):
            self.compare(self.config(inside, target), kept=True, expect='error', text='backwards')
        # 文件交界回退：按文件顺序接续，第二份文件的第一帧（扩展帧）早于第一份文件的最后一帧，0x100报文本身不回退。
        second = self.asc_rows(1, start=4.0)
        second.insert(0, '   3.200000 2  18FF0001x       Tx   d 3 01 02 03')
        border = [self.asc('e2.asc', self.asc_rows(0)), self.asc('e3.asc', second)]
        for target in ('asc',):
            raw = self.config(border, target)
            raw['sources'][0]['file_merge'] = 'strict_validation'
            self.compare(raw, kept=True, expect='error', text='backwards')
        # 写出时间规则：不带日期的来源写经过秒数，整体平移为负。
        plain = [self.asc('e4.asc', self.asc_rows(0))]
        raw = self.config(plain, 'asc')
        raw['outputs']['can_frames']['output_offset'] = '-1s'
        self.compare(raw, kept=True, expect='error', text='Output time is earlier than the ASC date line')
        # BLF来源里标准帧ID超出11位：直接导出不处理，退回后原有导出报错。
        path = self.root / 'e5.blf'
        with self.can.BLFWriter(str(path)) as writer:
            writer.on_message_received(self.can.Message(timestamp=BLF_START, arbitration_id=0x100, is_extended_id=False, data=b'\x05\x01'))
            writer.on_message_received(self.can.Message(timestamp=BLF_START + 1, arbitration_id=0x800, is_extended_id=False, dlc=0))
        old, new = self.compare(self.config([str(path)], 'asc'), kept=False, expect='error')
        self.assertEqual(new[-1]['direct'], 1)
        # 磁盘配额不够写出导出：两条路径都以配额超限失败，不留下导出内容。
        raw = self.config(self.paths('blf'), 'asc', execution=dict(spool_quota_bytes=300))
        old, new = self.compare(raw, kept=False, expect='error', text='spool_quota_bytes', same_text=False)
        self.assertEqual(new[-1]['direct'], 1)


if __name__ == '__main__':
    unittest.main()
