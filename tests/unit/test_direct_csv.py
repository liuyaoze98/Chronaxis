"""原始报文CSV来源的直接导出：读取部分与读取器逐帧对照，整条运行流程与原有逐帧导出对照（FIX-CSV-01）。

输入: 测试内写的小CSV（两份文件，数字时间，列为time,channel,dir,id,ext,dlc,data）与样例DBC。
读取部分: CSVFileScanner交出的每一帧（时间、通道、ID、帧格式、方向、DLC、数据、帧型）与CANCSVRead逐条读出的相同，
    块切得很小、用线程池提前解析时也相同；不适合整批解析的来源（双引号在开头或读到中途才出现、ISO时间文字）改为逐条读，
    交出的帧同样相同（FIX-EXPORT-03/N2）；缺收发方向、缺帧格式（要靠DBC识别）的抛DirectExportUnsupported。
整条流程: 同一份面向用户的配置跑两次——一次把execution.record_exports.DIRECT_EXPORT_ENABLED置为False（原有逐帧导出），
    一次保持True（直接导出）——对照结果表、导出清单与帧文件：写ASC时帧文件逐字节相同、清单逐项相同；
    写BLF时用python-can读回逐帧相同，清单只有time_precision与文件字节数不同。并核对两次确实各走了预期的路径。
覆盖: 只导出、分析并导出、显式分析范围截取、含远程帧、出现双引号、ISO时间文字、固定为CAN FD的来源（后三种逐条读，不退回原有导出）、
    缺采集日期时两条路径报同样的错。
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import json
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import record_exports
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.direct_csv import CSVFileScanner
from chronaxis.results.direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FLAG_REMOTE, FLAG_TX, KIND_DATA,
                                             KIND_REMOTE)
from chronaxis.sources.raw_csv import CANCSVRead, CANCSVSpec, CSVTimeSpec
from chronaxis.sources.raw_csv_layout import CANCSVLayout, ColumnMapping

HEAD = 'time,channel,dir,id,ext,dlc,data'
TARGET_BYTES = 2  # 样例DBC里0x100报文的字节数。
FIELDS = dict(timestamp='time', channel='channel', is_rx='dir', frame_id='id',
              is_extended=dict(column='ext', value_map={'std': False, 'ext': True}), is_fd=dict(fixed=False),
              dlc_code='dlc', data='data')


def rows(tag, start, count=40):
    """生成一份文件的报文行。参数: tag区分两份文件的数据；start为第一帧的秒数；count为帧数。返回: 行的列表。异常: 无。
    每4帧一条0x100（样例DBC的电压报文），其余是别的ID；夹一条扩展帧、一条发送帧、一条DLC为13的帧。"""
    lines = []
    for index in range(count):
        identifier = 0x100 if index % 4 == 0 else 0x18FF0000 + index if index % 9 == 5 else 0x200 + index % 7
        dlc = 13 if index == 6 else TARGET_BYTES if index % 4 == 0 else index % 9
        data = ' '.join(f'{(tag * 16 + index + step) % 256:02x}' for step in range(min(dlc, 8)))
        lines.append(f'{start + index * 0.125:.6f},{1 + index % 2 if index % 4 else 1},{"Tx" if index % 10 == 3 else "Rx"},'
                     f'0x{identifier:X},{"ext" if identifier > 0x7FF else "std"},{dlc},{data}')
    return lines


class DirectCSVTests(unittest.TestCase):
    """每例独立的临时目录。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: I/O错误。"""
        self.temporary = TemporaryDirectory(prefix='direct-csv-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = Path(__file__).parents[2] / 'src/chronaxis/configuration/templates/shared/sample.dbc'
        self.serial = 0

    def write(self, name, lines):
        """写一份CSV。参数: name文件名；lines为不含表头的行。返回: 路径字符串。异常: I/O错误。"""
        path = self.root / name
        path.write_text('\n'.join([HEAD, *lines]) + '\n', encoding='utf-8')
        return str(path)

    def spec(self, path, **time):
        """建立一份文件的读取声明（与配置里的写法等价）。参数: path文件；time为时间声明的覆盖项。返回: CANCSVSpec。异常: 配置错误。"""
        layout = CANCSVLayout({name: ColumnMapping.from_dict(value) for name, value in FIELDS.items()})
        return CANCSVSpec(Path(path), layout, CSVTimeSpec(**time), channel_origin=1)

    # ---- 读取部分 ----

    def scanned(self, spec, **options):
        """用CSVFileScanner读完一个文件。参数: spec为CANCSVSpec；options交给扫描器。
        返回: [(分析纳秒, 通道, ID, 是否扩展, 是否发送, DLC, 数据bytes, 帧型)]。异常: 扫描器的异常。"""
        scanner = CSVFileScanner(spec, ResourceBudget(), **options)
        frames = []
        for batch in scanner.batches():
            columns = batch.columns
            for index in range(len(batch)):
                size = 0 if batch.kind[index] == KIND_REMOTE else min(int(columns.dlc[index]), 8)
                frames.append((int(batch.stamp_ns[index]) + scanner.key_base, int(columns.channel[index]),
                               int(columns.identifier[index]) & 0x1FFFFFFF, bool(int(columns.identifier[index]) & EXTENDED_BIT),
                               bool(columns.flags[index] & FLAG_TX), int(columns.dlc[index]), bytes(columns.data[index][:size]),
                               int(batch.kind[index])))
        self.assertEqual(scanner.frames, len(frames))
        return frames

    def test_scanner_frames_equal_reader_records(self):
        """扫描器交出的帧与读取器逐条读出的相同（含逐行兜底的行、固定偏移、小块、线程池）。参数: 无。返回: None。异常: 断言失败。"""
        lines = rows(1, 10.0)
        # 一位十六进制的字节不是规范写法，这一行由读取器逐行解释。
        lines[9] = '11.125,2,Rx,0x321,std,2,1 a'
        spec = self.spec(self.write('scan.csv', lines), offset_ns=7)
        expected = [(record.time_ns, record.frame.channel + 1, record.frame.arbitration_id, record.frame.is_extended_id,
                     not record.frame.is_rx, record.frame.dlc, bytes(record.frame.data),
                     KIND_REMOTE if record.frame.is_remote_frame else KIND_DATA)
                    for record in CANCSVRead(spec, ResourceBudget(), retain_original=False)]
        self.assertEqual(len(expected), 40)
        with ThreadPoolExecutor(3) as pool:
            for options in (dict(), dict(block_bytes=64), dict(block_bytes=200, pool=pool)):
                self.assertEqual(self.scanned(spec, **options), expected)
        first = CSVFileScanner(spec, ResourceBudget())
        self.assertEqual((first.empty, first.first_key, first.first_line, first.anchor_ns, first.key_base, first.out_base),
                         (False, 10_000_000_007, 2, None, 7, 0))

    @staticmethod
    def records(spec):
        """用读取器逐条读完一个文件，整理成scanned()的形状。参数: spec为CANCSVSpec。返回: 同scanned()。异常: 读取器的异常。"""
        return [(record.time_ns, record.frame.channel + 1, record.frame.arbitration_id, record.frame.is_extended_id,
                 not record.frame.is_rx, record.frame.dlc, bytes(record.frame.data),
                 KIND_REMOTE if record.frame.is_remote_frame else KIND_DATA)
                for record in CANCSVRead(spec, ResourceBudget(), retain_original=False)]

    def test_scanner_reads_sources_it_cannot_batch(self):
        """不能整批解析的来源改为逐条读，交出的帧与读取器逐条读出的相同（FIX-EXPORT-03/N2）；缺收发方向、缺帧格式的仍交回原有路径。
        参数: 无。返回: None。异常: 断言失败。

        情形: 双引号在第2行（一开始就不能整批解析）；双引号在第31行、每块64字节（前面已经整批交出十几批，从头逐条读并跳过这些帧）；
        时间为ISO文字。另核对逐条读时一批不超过RECORD_BATCH帧。
        """
        lines = rows(2, 0.0, 40)
        early, late = list(lines), list(lines)
        early[1] = early[1].replace('Rx', '"Rx"')
        late[30] = late[30].replace('Rx', '"Rx"')
        stamps = [f'2026-07-03T03:59:{6 + index // 8:02d}.{index % 8 * 125:03d}+08:00' for index in range(40)]
        iso = [stamp + line[line.index(','):] for stamp, line in zip(stamps, lines)]
        with ThreadPoolExecutor(3) as pool:
            for name, content, time, options in (('early.csv', early, {}, {}), ('late.csv', late, {}, dict(block_bytes=64)),
                                                 ('late.csv', late, {}, dict(block_bytes=64, pool=pool)),
                                                 ('iso.csv', iso, dict(format='iso8601'), {})):
                with self.subTest(name=name, options=sorted(options)):
                    spec = self.spec(self.write(name, content), **time)
                    expected = self.records(spec)
                    self.assertEqual(len(expected), 40)
                    self.assertEqual(self.scanned(spec, **options), expected)
        with mock.patch('chronaxis.results.direct_csv.RECORD_BATCH', 7):
            scanner = CSVFileScanner(self.spec(self.write('small.csv', early)), ResourceBudget())
            self.assertEqual([len(batch) for batch in scanner.batches()], [7] * 5 + [5])
        plain = self.write('plain.csv', lines)
        fields = {name: ColumnMapping.from_dict(value) for name, value in FIELDS.items() if name != 'is_rx'}
        with self.assertRaises(DirectExportUnsupported):
            CSVFileScanner(CANCSVSpec(Path(plain), CANCSVLayout(fields), CSVTimeSpec(), channel_origin=1), ResourceBudget())
        fields = {name: ColumnMapping.from_dict(value) for name, value in FIELDS.items() if name != 'is_extended'}
        with self.assertRaises(DirectExportUnsupported):
            CSVFileScanner(CANCSVSpec(Path(plain), CANCSVLayout(fields), CSVTimeSpec(), channel_origin=1), ResourceBudget())
        empty = CSVFileScanner(self.spec(self.write('empty.csv', [])), ResourceBudget())
        self.assertTrue(empty.empty)

    # ---- 整条流程 ----

    def config(self, paths, target, **changes):
        """建立一份配置：电压积分加原帧导出。参数: paths为来源文件；target为导出格式；changes覆盖或删除（值为None）顶层键。
        返回: 配置dict。异常: 无。"""
        frames = dict(format=target, split=False, name='frames')
        if target == 'blf':
            frames['capture_date'] = '2026-07-03'
        raw = dict(config_version=4, dataset=dict(name='csvflow'), metadata={'device_label': 'school'},
                   sources=[dict(source_type='raw_can_csv', paths=paths, dbc_by_channel={'1': str(self.dbc)}, time=dict(unit='s'),
                                 reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=deepcopy(FIELDS))))],
                   signals=[dict(name='voltage', field=dict(frame_id=256, signal='Voltage'), dtype='float64', unit='V', valid_for='3s')],
                   calculations=[dict(name='area', operation='integral', expr='voltage')],
                   outputs=dict(can_frames=frames))
        for key, value in changes.items():
            if value is None:
                raw.pop(key, None)
            else:
                raw[key] = value
        return raw

    def run_once(self, raw, direct):
        """按一条导出路径跑一次并发布。参数: raw为配置；direct为是否允许直接导出。
        返回: ('ok', 发布目录, 调用次数dict)或('error', 异常类型, 文字, 调用次数dict)。异常: 无。"""
        self.serial += 1
        calls = dict(direct=0, old=0)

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
                mock.patch.object(record_exports, 'export_can_frames', counted('old', record_exports.export_can_frames)):
            try:
                plan = AnalysisPlan.from_dict(deepcopy(raw))
                with AnalysisRunner().run(plan, work) as result:
                    result.write(output)
            except Exception as error:
                return 'error', type(error), str(error), calls
        return 'ok', output, calls

    @staticmethod
    def blf_frames(path):
        """用python-can读回一份BLF。参数: path文件。返回: [(微秒, 通道, ID, 是否扩展, 是否远程, 是否接收, DLC, 数据)]。异常: 读文件错误。"""
        import can
        reader = can.BLFReader(str(path))
        try:
            return [(round(message.timestamp * 1_000_000), message.channel, message.arbitration_id, message.is_extended_id,
                     message.is_remote_frame, message.is_rx, message.dlc, bytes(message.data)) for message in reader]
        finally:
            reader.stop()

    def compare(self, raw, target, *, direct_calls=1, old_calls=0):
        """两条路径各跑一次并对照。参数: raw为配置；target为导出格式；direct_calls、old_calls为允许直接导出那一次里两条路径应被调用的次数。
        返回: 直接导出那一次的导出清单。异常: 断言失败。"""
        old, new = self.run_once(raw, False), self.run_once(raw, True)
        self.assertEqual((old[0], new[0]), ('ok', 'ok'), (old, new))
        self.assertEqual((old[2]['direct'], old[2]['old']), (0, 1))
        self.assertEqual((new[2]['direct'], new[2]['old']), (direct_calls, old_calls))
        tables = [sorted(path.name.split('_')[0] for path in output.glob('*.csv')) for output in (old[1], new[1])]
        self.assertEqual(tables[0], tables[1])
        for name in tables[0]:
            first, second = (next(output.glob(name + '_*.csv')).read_bytes() for output in (old[1], new[1]))
            self.assertEqual(first, second, name)
        folders = [next(output.glob('exports_*')) / 'export-00000000' for output in (old[1], new[1])]
        manifests = [json.loads((folder / 'manifest.json').read_text(encoding='utf-8')) for folder in folders]
        files = [folder / ('frames.' + target) for folder in folders]
        if target == 'asc':
            self.assertEqual(files[0].read_bytes(), files[1].read_bytes())
            self.assertEqual(manifests[0], manifests[1])
        else:
            self.assertEqual(self.blf_frames(files[0]), self.blf_frames(files[1]))
            loose = [{key: value for key, value in item.items() if key not in ('files', 'time_precision')} for item in manifests]
            self.assertEqual(loose[0], loose[1])
            if old_calls == 0:
                self.assertEqual((manifests[0]['time_precision'], manifests[1]['time_precision']), ('legacy_float_seconds', 'integer_ns'))
        return manifests[1]

    def test_export_only_and_with_analysis_match_existing_path(self):
        """只导出、分析并导出：两条路径的结果表、清单与帧相同。参数: 无。返回: None。异常: 断言失败。"""
        paths = [self.write('a.csv', rows(1, 100.0)), self.write('b.csv', rows(2, 105.0))]
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                manifest = self.compare(self.config(paths, target), target)
                self.assertEqual(manifest['frames'], 80)
                self.compare(self.config(paths, target, signals=[], calculations=None), target)

    def test_domain_cut_and_remote_frame(self):
        """显式分析范围截取一段，其中有一条远程帧：两条路径相同。参数: 无。返回: None。异常: 断言失败。"""
        fields = dict(FIELDS, frame_kind=dict(column='kind', value_map={'d': 'data', 'r': 'remote'}))
        lines = [line + ',d' for line in rows(3, 50.0)]
        lines[10] = '51.25,1,Rx,0x321,std,4,,r'
        path = self.root / 'kind.csv'
        path.write_text('\n'.join([HEAD + ',kind', *lines]) + '\n', encoding='utf-8')
        for target in ('asc', 'blf'):
            with self.subTest(target=target):
                raw = self.config([str(path)], target, dataset=dict(name='cut', domain=dict(start='50.5s', end='53s')))
                raw['sources'][0]['reader']['layout']['fields'] = deepcopy(fields)
                manifest = self.compare(raw, target)
                self.assertEqual(manifest['frames'], 20)

    def test_sources_read_record_by_record_match_existing_path(self):
        """不能整批解析的来源逐条读，仍由直接导出写出，结果与原有路径相同、不退回（FIX-EXPORT-03/N2）。参数: 无。返回: None。异常: 断言失败。

        情形: 文件里有双引号（两份文件，第二份才有）；时间为ISO文字（写BLF时按记录时钟）；布局把is_fd固定为true（全部是CAN FD帧，逐帧写出）。
        """
        lines = rows(4, 3.0, 16)
        lines[5] = lines[5].replace('Rx', '"Rx"')
        quoted = [self.write('plain.csv', rows(4, 0.0, 16)), self.write('quoted.csv', lines)]
        stamps = [f'2026-07-03T03:59:{6 + index // 8:02d}.{index % 8 * 125:03d}+08:00' for index in range(40)]
        iso = self.write('iso.csv', [stamp + line[line.index(','):] for stamp, line in zip(stamps, rows(5, 0.0, 40))])
        fd = self.write('fd.csv', [line for line in rows(6, 0.0, 24) if ',13,' not in line])
        for target in ('asc', 'blf'):
            with self.subTest(case='quoted', target=target):
                self.compare(self.config(quoted, target), target)
            with self.subTest(case='iso', target=target):
                raw = self.config([iso], target)
                raw['sources'][0]['time'] = dict(time_type='absolute', unit='ISO8601')
                raw['sources'][0]['reader']['time_format'] = 'iso8601'
                if target == 'blf':
                    raw['outputs']['can_frames'] = dict(format='blf', source_time_reference='epoch', split=False, name='frames')
                self.compare(raw, target)
            with self.subTest(case='fd', target=target):
                raw = self.config([fd], target, calculations=None)
                raw['sources'][0]['reader']['layout']['fields']['is_fd'] = dict(fixed=True)
                self.compare(raw, target)

    def test_missing_capture_date_fails_the_same_way(self):
        """没有日期的CSV导出BLF而不写采集日期：两条路径报同样的错。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.config([self.write('nodate.csv', rows(5, 0.0, 8))], 'blf')
        del raw['outputs']['can_frames']['capture_date']
        old, new = self.run_once(raw, False), self.run_once(raw, True)
        self.assertEqual((old[0], new[0]), ('error', 'error'))
        self.assertEqual(old[1:3], new[1:3])
        self.assertIn('capture_date', new[2])
        # BUG-EXPORT-001：这个错在建立计划时就报出，两条导出路径都还没有开始读文件。
        self.assertEqual((new[1].__name__, new[3], old[3]), ('PlanValidationError', dict(direct=0, old=0), dict(direct=0, old=0)))
        self.assertIn('$.outputs.can_frames.capture_date', new[2])


READ_BACK = dict(timestamp='时间戳', frame_id='ID', channel='通道', is_rx='传输方向',
                 is_extended=dict(column='帧格式', value_map={'标准帧': False, '扩展帧': True}), is_fd=dict(fixed=False),
                 frame_kind='帧类型', dlc_code='长度', data='数据')


class ExportToCSVTests(unittest.TestCase):
    """导出为CSV（outputs.can_frames.format: csv）：行的写法、读回、与不适用情形的报错。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: I/O错误。"""
        self.temporary = TemporaryDirectory(prefix='to-csv-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = Path(__file__).parents[2] / 'src/chronaxis/configuration/templates/shared/sample.dbc'
        self.serial = 0

    def test_lines_are_written_in_the_documented_form(self):
        """逐字节核对几种帧写出的行：标准与扩展、接收与发送、DLC大于8、远程帧、微秒不补零、序号接续。参数: 无。返回: None。异常: 断言失败。"""
        import numpy as np
        from chronaxis.results.direct_csv import CSV_HEAD, build_csv_lines
        from chronaxis.results.direct_frames import FrameColumns
        data = np.zeros((4, 8), dtype=np.uint8)
        data[0] = [0x66, 0x03, 0xE9, 0x57, 0x7C, 0x7D, 0x18, 0x26]
        data[1, :2] = [0x0A, 0xFF]
        data[2] = range(8)
        columns = FrameColumns(np.array([1, 2, 12, 1], dtype=np.uint32),
                               np.array([0x1AC, 0x18DAF110 | EXTENDED_BIT, 0x7FF, 0x321], dtype=np.uint32),
                               np.array([0, FLAG_TX, 0, FLAG_REMOTE], dtype=np.uint8), np.array([8, 2, 13, 4], dtype=np.uint8), data)
        kinds = np.array([KIND_DATA, KIND_DATA, KIND_DATA, KIND_REMOTE], dtype=np.uint8)
        day = 86400 * 10**9
        values = np.array([day * 20000 + 14346 * 10**9, 14346 * 10**9 + 18_999, day + 86399_999_999_999, 5_000_000], dtype=np.int64)
        rows, lengths = build_csv_lines(columns, kinds, values, 98)
        text = bytes(rows).decode('gbk')
        self.assertEqual(text.splitlines(), [
            '98,1,接收,03:59:06.000.0,0x000001ac,标准帧,数据帧,0x08,66 03 E9 57 7C 7D 18 26 ,',
            '99,2,发送,03:59:06.000.18,0x18daf110,扩展帧,数据帧,0x02,0A FF ,',
            '100,12,接收,23:59:59.999.999,0x000007ff,标准帧,数据帧,0x0d,00 01 02 03 04 05 06 07 ,',
            '101,1,接收,00:00:00.005.0,0x00000321,标准帧,远程帧,0x04,,'])
        self.assertEqual([int(item) for item in lengths], [len(line.encode('gbk')) + 1 for line in text.splitlines()])
        self.assertEqual(CSV_HEAD.decode('gbk'), '序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,\n')
        with self.assertRaises(ValueError):
            build_csv_lines(columns, np.array([0, 0, 3, 0], dtype=np.uint8), values, 0)

    def run_config(self, raw):
        """跑一次并发布。参数: raw为配置。返回: ('ok', 发布目录)或('error', 文字)。异常: 无。"""
        self.serial += 1
        work, output = self.root / f'work-{self.serial}', self.root / f'published-{self.serial}'
        try:
            plan = AnalysisPlan.from_dict(deepcopy(raw))
            with AnalysisRunner().run(plan, work) as result:
                result.write(output)
        except Exception as error:
            return 'error', str(error)
        return 'ok', output

    def csv_source(self, lines, name='source.csv'):
        """写一份CSV并给出来源配置。参数: lines为不含表头的行；name文件名。返回: 来源配置dict。异常: I/O错误。"""
        path = self.root / name
        path.write_text('\n'.join([HEAD, *lines]) + '\n', encoding='utf-8')
        return dict(source_type='raw_can_csv', paths=[str(path)], dbc_by_channel={'1': str(self.dbc)}, time=dict(unit='s'),
                    reader=dict(time_format='numeric', channel_origin=1, layout=dict(fields=deepcopy(FIELDS))))

    def config(self, source, **frames):
        """建立只导出的配置。参数: source为来源配置；frames为原帧导出项的字段。返回: 配置dict。异常: 无。"""
        return dict(config_version=4, dataset=dict(name='tocsv'), sources=[source], signals=[],
                    outputs=dict(can_frames=dict(format='csv', split=False, **{'name': 'frames', **frames})))

    def read_back(self, output):
        """用原始报文CSV读取器读回导出的frames.csv。参数: output为发布目录。返回: (记录列表, 清单dict)。异常: 读取错误。"""
        folder = next(output.glob('exports_*')) / 'export-00000000'
        layout = CANCSVLayout({name: ColumnMapping.from_dict(value) for name, value in READ_BACK.items()}, encoding='gbk')
        spec = CANCSVSpec(folder / 'frames.csv', layout, CSVTimeSpec(format='clock-ms-us-v1'), length_base=16, channel_origin=1)
        return list(CANCSVRead(spec, ResourceBudget(), retain_original=False)), json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))

    def test_csv_source_exports_to_csv_and_reads_back(self):
        """CSV来源导出为CSV再读回：帧的内容与次序相同，时间为经过时间。参数: 无。返回: None。异常: 断言失败。"""
        lines = rows(6, 3600.0)
        status, output = self.run_config(self.config(self.csv_source(lines)))
        self.assertEqual(status, 'ok', output)
        records, manifest = self.read_back(output)
        original = list(CANCSVRead(DirectCSVTests.spec(self, str(self.root / 'source.csv')), ResourceBudget(), retain_original=False))
        self.assertEqual((manifest['format'], manifest['frames'], manifest['time_precision'], manifest['files'][0]['name']),
                         ('csv', 40, 'microsecond_text', 'frames.csv'))
        self.assertEqual([(r.time_ns, r.frame.channel, r.frame.arbitration_id, r.frame.is_extended_id, r.frame.is_rx, r.frame.dlc, r.frame.data)
                          for r in records],
                         [(r.time_ns, r.frame.channel, r.frame.arbitration_id, r.frame.is_extended_id, r.frame.is_rx, r.frame.dlc, r.frame.data)
                          for r in original])

    def test_asc_source_exports_to_csv_with_clock_time(self):
        """带日期的ASC导出为CSV：时间戳是日期行的时刻加行时间，远程帧写成远程帧。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'dated.asc'
        path.write_text('date Fri Jul 3 03:59:06.250 am 2026\nbase hex  timestamps absolute\n'
                        '   0.000000 1  100             Rx   d 2 05 00\n   1.500001 2  18DAF110x       Tx   d 1 AB\n'
                        '   2.000000 1  321             Rx   r 4\n', encoding='ascii')
        status, output = self.run_config(self.config(dict(paths=[str(path)], dbc_by_channel={'1': str(self.dbc)})))
        self.assertEqual(status, 'ok', output)
        text = (next(output.glob('exports_*')) / 'export-00000000' / 'frames.csv').read_bytes().decode('gbk')
        self.assertEqual(text.splitlines()[1:], ['0,1,接收,03:59:06.250.0,0x00000100,标准帧,数据帧,0x02,05 00 ,',
                                               '1,2,发送,03:59:07.750.1,0x18daf110,扩展帧,数据帧,0x01,AB ,',
                                               '2,1,接收,03:59:08.250.0,0x00000321,标准帧,远程帧,0x04,,'])
        records, _ = self.read_back(output)
        self.assertEqual([record.frame.is_remote_frame for record in records], [False, False, True])

    def test_csv_with_integrity_and_trace(self):
        """导出为CSV时开完整性核对或追溯（FIX-EXPORT-03/A2）：照常写出，读回的帧与来源相同；开完整性核对时导出清单、导出索引与
        运行清单记下的摘要都等于文件实际内容的SHA-256。参数: 无。返回: None。异常: 断言失败。"""
        from hashlib import sha256
        source = self.csv_source(rows(8, 0.0, 20), 'checked.csv')
        original = list(CANCSVRead(DirectCSVTests.spec(self, str(self.root / 'checked.csv')), ResourceBudget(), retain_original=False))
        for diagnostics in (dict(integrity=True), dict(trace=True)):
            with self.subTest(diagnostics=diagnostics):
                raw = self.config(source)
                raw['diagnostics'] = diagnostics
                status, output = self.run_config(raw)
                self.assertEqual(status, 'ok', output)
                records, manifest = self.read_back(output)
                self.assertEqual([(r.frame.arbitration_id, r.frame.is_rx, r.frame.data) for r in records],
                                 [(r.frame.arbitration_id, r.frame.is_rx, r.frame.data) for r in original])
                folder = next(output.glob('exports_*'))
                if 'integrity' in diagnostics:
                    digest = sha256((folder / 'export-00000000' / 'frames.csv').read_bytes()).hexdigest()
                    self.assertEqual(manifest['files'][0]['sha256'], digest)
                    index = json.loads(next(output.glob('exports_*.jsonl')).read_text(encoding='utf-8').splitlines()[0])
                    listed = {item['name']: item['sha256'] for item in index['files']}
                    self.assertEqual(listed['frames.csv'], digest)
                    self.assertEqual(listed['manifest.json'],
                                     sha256((folder / 'export-00000000' / 'manifest.json').read_bytes()).hexdigest())
                else:
                    self.assertNotIn('sha256', manifest['files'][0])

    def test_conditions_that_cannot_write_csv_are_reported(self):
        """重采样、来源缺帧格式列：都给出说明，不写出半成品；有双引号的来源可以写出。参数: 无。返回: None。异常: 断言失败。
        开了完整性核对或追溯不再是限制（FIX-EXPORT-03/A2），见test_csv_with_integrity_and_trace。"""
        source = self.csv_source(rows(7, 0.0, 12))
        grid = dict(period='100ms', max_gap='1s', messages=[dict(frame_id=256, continuous=['Voltage'])])
        status, text = self.run_config(self.config(source, resampling=grid))
        self.assertEqual(status, 'error')
        self.assertIn('does not support resampling', text)
        # 缺帧格式列（要靠DBC识别标准帧与扩展帧）：直接导出不处理，也没有逐帧路径可退。缺收发方向的布局在建立计划时就被拒绝。
        source = self.csv_source(rows(7, 0.0, 12), 'noformat.csv')
        del source['reader']['layout']['fields']['is_extended']
        status, text = self.run_config(self.config(source))
        self.assertEqual(status, 'error')
        self.assertIn('not supported by direct export', text)
        # 有双引号的来源逐条读（FIX-EXPORT-03/N2），能写成CSV，读回的帧与来源相同。
        quoted = rows(7, 0.0, 12)
        quoted[4] = quoted[4].replace('Rx', '"Rx"')
        status, output = self.run_config(self.config(self.csv_source(quoted, 'quoted.csv')))
        self.assertEqual(status, 'ok', output)
        records, _ = self.read_back(output)
        original = list(CANCSVRead(DirectCSVTests.spec(self, str(self.root / 'quoted.csv')), ResourceBudget(), retain_original=False))
        self.assertEqual([(r.frame.arbitration_id, r.frame.is_rx, r.frame.data) for r in records],
                         [(r.frame.arbitration_id, r.frame.is_rx, r.frame.data) for r in original])


if __name__ == '__main__':
    unittest.main()
