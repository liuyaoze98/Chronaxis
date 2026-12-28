"""CAN-TOOLS-03/B2：解码后的值写成CSV——表、说明表、摘要与记录、自动分文件的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（与主会话验收数据accept.dbc、a.asc相同），写在临时目录里；第二卷b.asc是a.asc的日期行
    改为15:59:16（晚10秒）；BLF由现有的can convert从a.asc生成；原始报文CSV按a.asc的各帧写成数值时间的表。
真值依据: 方案第十三节第5小节的手算表T1至T11与N1、N8、N11（主会话先手算、再用cantools核对；这里逐条断言，不从程序结果反推），
    以及决定第24项（物理值按十进制精确计算后写最短的数字）、第25项（多路页不在DBC里）、第26项（分文件的细则）。
    另核对：整批取原始码与cantools逐帧取值相同；物理值与分析配置outputs.signal_csv导出的值按数值相同（相对误差不超过1e-12）；
    原始报文CSV输入的秒数与can convert把它写成ASC时行首的秒数相同；暂存文件夹正常结束与失败时都删掉。
"""

import csv
import io
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import numpy as np

import frame_edit_data as data

from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
import chronaxis.results.decoded_csv as decoded_csv

BITS = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}  # 0x7E8里的位段（85.5、40那两帧）。
COOLANT = {'name': 'coolant_temp', 'channel': 1, 'frame_id': '0x7E8', 'unit': 'degC', 'bits': BITS}  # T5、T6的位段信号。
ORDER = ('PackVoltage', 'PackCurrent', 'Mode', 'Temp', 'BMS_Counter', 'BMS_Checksum', 'VehSpd', 'Torque', 'VCU_Counter',
         'VCU_Checksum', 'Page', 'ValueA', 'ValueB', 'F32')  # T1的14个信号，也是列的先后。
MESSAGE = dict.fromkeys(ORDER[:6], 'BMS_Status') | dict.fromkeys(ORDER[6:10], 'VCU1') | dict.fromkeys(ORDER[10:13], 'MuxMsg') | {'F32': 'FloatMsg'}
# T1的手算取值：信号→[(秒, 值文字), ...]。
T1 = {'PackVoltage': [(0, '401.2'), (1, '401.3'), (2, '401.4'), (3, '401.5'), (3.5, '401.2')],
      'PackCurrent': [(t, '-12.5') for t in (0, 1, 2, 3, 3.5)],
      'Mode': [(0, '0'), (1, '1'), (2, '2'), (3, '7')],
      'Temp': [(t, '25') for t in (0, 1, 2, 3)],
      'BMS_Counter': [(0, '0'), (1, '1'), (2, '2'), (3, '3')],
      'BMS_Checksum': [(0, '145'), (1, '142'), (2, '139'), (3, '132')],
      'VehSpd': list(zip((0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25), ('35.25', '35.3', '35.35', '35.4', '35.45', '35.5', '35.55'))),
      'Torque': [(t, '-100') for t in (0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25)],
      'VCU_Counter': [(t, str(n)) for n, t in enumerate((0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25))],
      'VCU_Checksum': list(zip((0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25), ('86', '80', '74', '68', '62', '56', '50'))),
      'Page': [(0.1, '0'), (1.1, '1'), (2.1, '0'), (3.1, '2')],
      'ValueA': [(0.1, '4660'), (2.1, '4661')],
      'ValueB': [(1.1, '200')],
      'F32': [(0.2, '1.5'), (2.2, '-0.25')]}
FIRST_ROW = ('0.000000,401.2,0.000000,-12.5,0.000000,0,0.000000,25,0.000000,0,0.000000,145,0.250000,35.25,0.250000,-100,'
             '0.250000,0,0.250000,86,0.100000,0,0.100000,4660,1.100000,200,0.200000,1.5')  # T1第一行数据全文（主会话手算）。
SEVENTH_ROW = ',,,,,,,,,,,,3.250000,35.55,3.250000,-100,3.250000,6,3.250000,50,,,,,,,,'  # T1第七行全文。


def header(name: str) -> str:
    """T1里一个DBC信号的表头。参数: name (str): 信号名。返回: 例如'PackVoltage(1,BMS_Status,accept.dbc)'。异常: 无。"""
    return f'{name}(1,{MESSAGE[name]},accept.dbc)'


def series(path: Path) -> dict:
    """按列读出一个数值表里每个信号的“秒→值”。

    参数: path (Path): 数值表。
    返回: {表头: [(秒(float), 值文字, 日期时间文字或None), ...]}，空格子不算；保留表头的先后。异常: 无。
    """
    with path.open(encoding='utf-8-sig', newline='') as stream:
        table = list(csv.reader(stream))
    head, rows = table[0], table[1:]
    result, column = {}, 0
    while column < len(head):
        width = 3 if column + 1 < len(head) and head[column + 1] == 'time' else 2
        name = head[column + width - 1]
        items = []
        for row in rows:
            if row[column]:
                items.append((float(row[column]), row[column + width - 1], row[column + 1] if width == 3 else None))
        result[name] = items
        column += width
    return result


class DecodedCsvTests(unittest.TestCase):
    """解码导出的整个流程。"""

    def setUp(self):
        """建临时目录，写入DBC、两卷ASC与原始报文CSV。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        text = data.ASC_TEXT.replace('03:59:06.000 pm', '03:59:16.000 pm')
        (self.root / 'b.asc').write_text(text, encoding='ascii')
        self.serial = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def run_decode(self, decoded: 'dict | None' = None, *, paths: object = 'a.asc', dbc: 'dict | None' = None, rows: 'int | None' = None,
                   columns: 'int | None' = None, source: 'dict | None' = None, **extra) -> 'DecodeResult':
        """写一份解码导出配置并运行。

        参数: decoded (dict | None): outputs.decoded_csv，None时为{'name': 'all'}；paths (object): 来源的paths；
            dbc (dict | None): dbc_by_channel，None时为{'1': 'accept.dbc'}，空dict表示不写；rows (int | None): 调小的行数上限；
            columns (int | None): 调小的列数上限；source (dict | None): 并进来源的其余项；extra: 配置顶层的其余项。
        返回: DecodeResult。异常: 运行错误原样传出。
        """
        item = dict(paths=paths, **(source or {}))
        dbc = {'1': 'accept.dbc'} if dbc is None else dbc
        if dbc:
            item['dbc_by_channel'] = dbc
        config = dict(sources=[item], outputs=dict(decoded_csv={'name': 'all'} if decoded is None else decoded), **extra)
        self.serial += 1
        path = self.root / f'decode_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        patches = [mock.patch.object(decoded_csv, key, value) for key, value in (('EXCEL_ROWS', rows), ('EXCEL_COLUMNS', columns))
                   if value is not None]
        for patch in patches:
            patch.start()
        try:
            return decode_can_files(path, self.root / f'out_{self.serial}')
        finally:
            for patch in patches:
                patch.stop()

    def assert_t1_values(self, tables: dict, expected: dict = T1) -> None:
        """核对每个信号的“秒→值”与T1手算表相同。参数: tables (dict): series的结果；expected (dict): 手算表。返回: None。异常: 断言失败。"""
        self.assertEqual(list(tables), [header(name) for name in expected])
        for name, items in expected.items():
            with self.subTest(signal=name):
                self.assertEqual([(seconds, value) for seconds, value, _ in tables[header(name)]], [(float(t), v) for t, v in items])

    def test_t1_default_table(self):
        """T1：全部报文、物理值。14个信号28列7行数据，第一行与第七行全文、每个信号的取值、表头与引号、UTF-8带BOM、
        signals.csv的14行（取值次数、取值表、单位、系数、偏移、范围、所在文件）、摘要的各项帧数。参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode()
        self.assertEqual([path.name for path in result.tables], ['all.csv'])
        raw = result.tables[0].read_bytes()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        lines = raw.decode('utf-8-sig').splitlines()
        self.assertEqual(lines[0], ','.join(f'seconds,"{header(name)}"' for name in ORDER))
        self.assertEqual((len(lines) - 1, lines[1], lines[7]), (7, FIRST_ROW, SEVENTH_ROW))
        self.assert_t1_values(series(result.tables[0]))
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            listed = list(csv.DictReader(stream))
        self.assertEqual([item['column'] for item in listed], [header(name) for name in ORDER])
        self.assertEqual([int(item['value_count']) for item in listed], [5, 5, 4, 4, 4, 4, 7, 7, 7, 7, 4, 2, 1, 2])
        by_name = {item['signal']: item for item in listed}
        self.assertEqual(by_name['Mode']['value_table'], '0=Idle;1=Charging;2=Discharging;15=Invalid')
        self.assertEqual([by_name['PackVoltage'][key] for key in ('unit', 'factor', 'offset', 'minimum', 'maximum', 'dbc', 'file', 'frame_id')],
                         ['V', '0.1', '0', '0', '6553.5', 'accept.dbc', 'all.csv', '0x1E5'])
        self.assertEqual(by_name['Temp']['offset'], '-40')
        self.assertTrue(result.signals.read_bytes().startswith(b'\xef\xbb\xbf'))
        frames = result.details['frames']
        self.assertEqual((frames['read'], frames['decoded'], frames['no_dbc_channel']), (22, 18, 1))
        self.assertEqual(frames['not_in_dbc'], [{'channel': 1, 'frame_id': 0x700, 'frames': 1}, {'channel': 1, 'frame_id': 0x7E8, 'frames': 2}])
        self.assertEqual(frames['shorter_than_dbc'], [{'message': 'BMS_Status', 'frames': 1}])
        self.assertEqual(frames['unknown_page'], [{'message': 'MuxMsg', 'frames': 1}])
        self.assertEqual(result.details['tables'][0]['rows'], 7)
        self.assertEqual(result.details['tables'][0]['columns'], 28)
        # 暂存文件夹已删掉，结果目录里只有这四个文件（HTML-REPORT-01起默认另写报告）。
        self.assertEqual(sorted(item.name for item in result.record.parent.iterdir()),
                         sorted(['all.csv', 'all_signals.csv', result.record.name, result.html_report.name]))
        self.assertEqual(result.signals.name, 'all_signals.csv')

    def test_t2_t3_values(self):
        """T2 values: choices——Mode写Idle、Charging、Discharging、7（7不在取值表里写数字），其余同T1；
        T3 values: raw——PackVoltage 4012…、PackCurrent -125、Temp 65、VehSpd 3525起每次加5、Torque -200、ValueB 100、F32仍是1.5与-0.25。
        参数: 无。返回: None。异常: 断言失败。"""
        choices = dict(T1, Mode=[(0, 'Idle'), (1, 'Charging'), (2, 'Discharging'), (3, '7')])
        self.assert_t1_values(series(self.run_decode({'name': 'all', 'values': 'choices'}).tables[0]), choices)
        raw = dict(T1, PackVoltage=list(zip((0, 1, 2, 3, 3.5), ('4012', '4013', '4014', '4015', '4012'))),
                   PackCurrent=[(t, '-125') for t in (0, 1, 2, 3, 3.5)], Temp=[(t, '65') for t in (0, 1, 2, 3)],
                   VehSpd=[(t, str(3525 + 5 * n)) for n, (t, _) in enumerate(T1['VehSpd'])],
                   Torque=[(t, '-200') for t, _ in T1['Torque']], ValueB=[(1.1, '100')])
        # 按原始码写时每个数值列的表头末尾带raw标记（CAN-TOOLS-04/F1），去掉标记以后与物理值的表头相同。
        found = series(self.run_decode({'name': 'all', 'values': 'raw'}).tables[0])
        self.assertTrue(all(name.endswith(',raw)') for name in found))
        self.assert_t1_values({name.replace(',raw)', ')'): items for name, items in found.items()}, raw)

    def test_t4_datetime(self):
        """T4 datetime: true——42列，每个信号依次seconds、time、数值；PackVoltage第一个time是2026-07-03 15:59:06.000000，
        VehSpd第一个是15:59:06.250000，F32第二个是15:59:08.200000。参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode({'name': 'all', 'datetime': True})
        head = result.tables[0].read_text(encoding='utf-8-sig').splitlines()[0].split(',')
        self.assertEqual(result.details['tables'][0]['columns'], 42)
        self.assertEqual(head[:3], ['seconds', 'time', '"PackVoltage(1'])
        tables = series(result.tables[0])
        self.assertEqual(tables[header('PackVoltage')][0][2], '2026-07-03 15:59:06.000000')
        self.assertEqual(tables[header('VehSpd')][0][2], '2026-07-03 15:59:06.250000')
        self.assertEqual(tables[header('F32')][1][2], '2026-07-03 15:59:08.200000')
        self.assert_t1_values({key: [(s, v, None) for s, v, _ in items] for key, items in tables.items()})

    def test_t5_t6_selection_and_bits(self):
        """T5 messages ['0x2AE']加signals里的Mode与位段coolant_temp：6个信号12列，先后是Mode、VCU1的四个、coolant_temp(1,0x7E8,bits)；
        coolant_temp为0.6→85.5、2.6→40，signals.csv里它的DBC文件一栏写bits。T6不配DBC、只写位段：2列2行。
        参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode({'name': 'all', 'messages': ['0x2AE'], 'signals': [{'frame_id': '0x1E5', 'signal': 'Mode'}, COOLANT]})
        tables = series(result.tables[0])
        names = ['Mode', 'VehSpd', 'Torque', 'VCU_Counter', 'VCU_Checksum']
        self.assertEqual(list(tables), [header(name) for name in names] + ['coolant_temp(1,0x7E8,bits)'])
        self.assertEqual([(s, v) for s, v, _ in tables['coolant_temp(1,0x7E8,bits)']], [(0.6, '85.5'), (2.6, '40')])
        for name in names:
            self.assertEqual([(s, v) for s, v, _ in tables[header(name)]], [(float(t), v) for t, v in T1[name]])
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            listed = {item['signal']: item for item in csv.DictReader(stream)}
        self.assertEqual([listed['coolant_temp'][key] for key in ('dbc', 'unit', 'factor', 'offset')], ['bits', 'degC', '0.1', '-40'])
        result = self.run_decode({'name': 'all', 'signals': [COOLANT]}, dbc={})
        self.assertEqual(result.details['tables'][0]['columns'], 2)
        self.assertEqual(result.details['tables'][0]['rows'], 2)

    def test_t7_range(self):
        """T7 ranges [a.asc@1, a.asc@3)：只有段内的帧，秒数仍是原记录的秒数。参数: 无。返回: None。异常: 断言失败。"""
        tables = series(self.run_decode(ranges=[{'start': 'a.asc@1', 'end': 'a.asc@3'}]).tables[0])
        expected = {'PackVoltage': [(1, '401.3'), (2, '401.4')], 'VehSpd': [(1.25, '35.35'), (1.75, '35.4'), (2.25, '35.45'), (2.75, '35.5')],
                    'Page': [(1.1, '1'), (2.1, '0')], 'ValueA': [(2.1, '4661')], 'ValueB': [(1.1, '200')], 'F32': [(2.2, '-0.25')]}
        for name, items in expected.items():
            self.assertEqual([(s, v) for s, v, _ in tables[header(name)]], [(float(t), v) for t, v in items])

    def test_t8_two_volumes(self):
        """T8 paths [a.asc, b.asc]：第二卷接在10秒处，PackVoltage在0、1、2、3、3.5、10、11、12、13、13.5，值是T1那五个重复两遍；
        VehSpd 14次；数据14行。参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode(paths=['a.asc', 'b.asc'])
        tables = series(result.tables[0])
        self.assertEqual([(s, v) for s, v, _ in tables[header('PackVoltage')]],
                         [(float(t + shift), v) for shift in (0, 10) for t, v in T1['PackVoltage']])
        self.assertEqual(len(tables[header('VehSpd')]), 14)
        self.assertEqual(result.details['tables'][0]['rows'], 14)

    def test_t9_blf_and_raw_csv(self):
        """T9 输入换成BLF（由can convert从a.asc写出）：表与signals.csv与ASC输入逐字节相同。原始报文CSV（数值时间）输入：取值与T1相同，
        秒数与can convert把这份CSV写成ASC时行首的秒数相同。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.can_convert import convert_can_files
        convert_can_files([str(self.root / 'a.asc')], self.root / 'blf', name='a', format='blf')
        (self.root / 'a.blf').write_bytes((self.root / 'blf' / 'a.blf').read_bytes())
        by_asc, by_blf = self.run_decode(), self.run_decode(paths='a.blf')
        self.assertEqual(by_blf.tables[0].read_bytes(), by_asc.tables[0].read_bytes())
        self.assertEqual(by_blf.signals.read_bytes(), by_asc.signals.read_bytes())
        rows = ['time,channel,dir,id,ext,dlc,data']
        for line in data.ASC_TEXT.splitlines():
            found = re.match(r'\s+([\d.]+) (\d)\s+([0-9A-F]+)\s+Rx\s+d (\d) (.*)$', line)
            if found:
                rows.append(f'{found[1]},{found[2]},Rx,0x{found[3]},std,{found[4]},{found[5].strip()}')
        (self.root / 'raw.csv').write_text('\n'.join(rows) + '\n', encoding='ascii')
        fields = dict(timestamp='time', channel='channel', is_rx='dir', frame_id='id', dlc_code='dlc', data='data',
                      is_extended=dict(column='ext', value_map={'std': False, 'ext': True}), is_fd=dict(fixed=False))
        reader = dict(time_format='numeric', channel_origin=1, layout=dict(fields=fields))
        raw = dict(source_type='raw_can_csv', time=dict(unit='s'), reader=reader)
        result = self.run_decode(paths=['raw.csv'], source=raw)
        self.assert_t1_values(series(result.tables[0]))
        config = dict(sources=[dict(paths=['raw.csv'], **raw)], outputs=dict(can_frames=dict(name='conv', format='asc')))
        (self.root / 'conv.json').write_text(json.dumps(config), encoding='utf-8')
        convert_can_files(self.root / 'conv.json', self.root / 'conv')
        asc = [line.split()[0] for line in (self.root / 'conv' / 'conv.asc').read_text(encoding='ascii').splitlines()
               if re.match(r'^\s*\d+\.\d+ ', line)]
        self.assertEqual(asc[0], '0.000000')
        self.assertEqual([item[0] for item in series(result.tables[0])[header('PackVoltage')]], [float(asc[i]) for i in (0, 8, 12, 18, 21)])

    def test_t10_split_by_time(self):
        """T10 行数上限调成3行：分三个文件、表头相同——all_p1管到1.75秒之前，all_p2管[1.75, 3.25)，all_p3管3.25秒以后；
        signals.csv的所在文件列出三个文件。参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode(rows=3)
        self.assertEqual([path.name for path in result.tables], ['all_p1.csv', 'all_p2.csv', 'all_p3.csv'])
        heads = {path.read_text(encoding='utf-8-sig').splitlines()[0] for path in result.tables}
        self.assertEqual(len(heads), 1)
        pieces = [series(path) for path in result.tables]
        times = lambda piece, name: [s for s, _, _ in piece[header(name)]]
        self.assertEqual(times(pieces[0], 'VehSpd'), [0.25, 0.75, 1.25])
        self.assertEqual((times(pieces[0], 'PackVoltage'), times(pieces[0], 'Page'), times(pieces[0], 'ValueA'), times(pieces[0], 'ValueB'),
                          times(pieces[0], 'F32')), ([0, 1], [0.1, 1.1], [0.1], [1.1], [0.2]))
        self.assertEqual(times(pieces[1], 'VehSpd'), [1.75, 2.25, 2.75])
        self.assertEqual((times(pieces[1], 'PackVoltage'), times(pieces[1], 'Page'), times(pieces[1], 'ValueA'), times(pieces[1], 'F32')),
                         ([2, 3], [2.1, 3.1], [2.1], [2.2]))
        # 手算表里VCU1只写了VehSpd，它的其余三个信号在同一帧里，时间相同。
        self.assertEqual({name: times(pieces[2], name) for name in ORDER if times(pieces[2], name)},
                         dict(dict.fromkeys(ORDER[6:10], [3.25]), PackVoltage=[3.5], PackCurrent=[3.5]))
        self.assertIn('Excel allows at most 1048576 rows and 16384 columns', result.details['split']['reason'])
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual({item['file'] for item in csv.DictReader(stream)}, {'all_p1.csv;all_p2.csv;all_p3.csv'})

    def test_t11_split_by_columns(self):
        """T11 列数上限调成8列（4个信号）：分四组——g1是PackVoltage、PackCurrent、Mode、Temp；g2是BMS_Counter、BMS_Checksum；
        g3是VCU1的四个；g4是Page、ValueA、ValueB、F32；signals.csv写出各自的组。参数: 无。返回: None。异常: 断言失败。"""
        result = self.run_decode(columns=8)
        self.assertEqual([path.name for path in result.tables], ['all_g1.csv', 'all_g2.csv', 'all_g3.csv', 'all_g4.csv'])
        groups = [list(series(path)) for path in result.tables]
        self.assertEqual(groups, [[header(name) for name in part] for part in (ORDER[:4], ORDER[4:6], ORDER[6:10], ORDER[10:])])
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            files = [item['file'] for item in csv.DictReader(stream)]
        self.assertEqual(files, ['all_g1.csv'] * 4 + ['all_g2.csv'] * 2 + ['all_g3.csv'] * 4 + ['all_g4.csv'] * 4)

    def test_n1_n11_command_and_python(self):
        """N1：命令行写出all.csv、signals.csv、decode_record_<时间>.txt，屏幕上有读到与解码的帧数；--json给出同样的记录。
        N11：Python参数与N1相同时，数值表与说明表逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        config = dict(sources=[dict(paths='a.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(decoded_csv=dict(name='all')))
        (self.root / 'D1.json').write_text(json.dumps(config), encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'decode', str(self.root / 'D1.json'), '--output', str(self.root / 'n1')])
        self.assertEqual(code, 0, err.getvalue())
        written = sorted(item.name for item in (self.root / 'n1').iterdir())
        self.assertEqual(written[:2], ['all.csv', 'all_signals.csv'])
        self.assertRegex(written[2], r'^decode_record_\d{8}_\d{6}_\d{6}\.txt$')
        self.assertIn('22 frames read, 18 decoded -> 14 signals in 1 CSV file', out.getvalue())
        record = (self.root / 'n1' / written[2]).read_text(encoding='utf-8')
        self.assertIn('frames read', record)
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'decode', str(self.root / 'D1.json'), '--output', str(self.root / 'n1j'), '--json']), 0)
        summary = json.loads(printed.getvalue())
        self.assertEqual((summary['status'], summary['details']['frames']['read']), ('completed', 22))
        result = decode_can_files(str(self.root / 'a.asc'), self.root / 'n11', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, name='all')
        self.assertEqual(result.tables[0].read_bytes(), (self.root / 'n1' / 'all.csv').read_bytes())
        self.assertEqual(result.signals.read_bytes(), (self.root / 'n1' / 'all_signals.csv').read_bytes())

    def test_n8_datetime_without_date(self):
        """N8：来源是没有日期行的ASC时写datetime: true报错（检查配置错误，退出码2），结果目录里什么也不留。参数: 无。返回: None。异常: 断言失败。"""
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith(('date', 'Begin', 'End'))]
        (self.root / 'nodate.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        with self.assertRaises(PlanValidationError) as caught:
            self.run_decode({'name': 'all', 'datetime': True}, paths='nodate.asc')
        self.assertEqual(caught.exception.path, '$.outputs.decoded_csv.datetime')
        self.assertIn('has no date', caught.exception.message)
        self.assertEqual(list((self.root / f'out_{self.serial}').iterdir()), [])
        # 不要日期时间时照常写出，秒数就是行时间。
        tables = series(self.run_decode(paths='nodate.asc').tables[0])
        self.assertEqual([s for s, _, _ in tables[header('PackVoltage')]], [0, 1, 2, 3, 3.5])

    def test_value_table_order_and_short_lists(self):
        """取值表按码从小到大写（DBC里按从大到小列出时也一样）；屏幕摘要里按报文列出的清单只写前8项，其余写个数并指向记录，
        记录与--json里写全（决定第29、31项）。参数: 无。返回: None。异常: 断言失败。"""
        text = data.DBC_TEXT.replace('VAL_ 485 Mode 0 "Idle" 1 "Charging" 2 "Discharging" 15 "Invalid" ;',
                                     'VAL_ 485 Mode 15 "Invalid" 2 "Discharging" 1 "Charging" 0 "Idle" ;')
        (self.root / 'reverse.dbc').write_text(text, encoding='ascii')
        result = self.run_decode(dbc={'1': 'reverse.dbc'})
        with result.signals.open(encoding='utf-8-sig', newline='') as stream:
            listed = {item['signal']: item for item in csv.DictReader(stream)}
        self.assertEqual(listed['Mode']['value_table'], '0=Idle;1=Charging;2=Discharging;15=Invalid')
        # 十个DBC里没有的报文ID：屏幕写前8个，记录里写全10个。
        rows = [line for line in data.ASC_TEXT.splitlines() if not line.startswith('End')]
        rows += [f'   {4 + n * 0.1:.6f} 1  {0x600 + n:X}             Rx   d 1 00' for n in range(10)] + ['End TriggerBlock']
        (self.root / 'many.asc').write_text('\n'.join(rows) + '\n', encoding='ascii')
        from chronaxis.can_decode import decode_summary_text, record_text
        result = self.run_decode(paths='many.asc')
        line = next(item for item in decode_summary_text(result.details, result.record).splitlines() if item.startswith('not in the DBC'))
        self.assertIn('and 4 more; the record lists them all', line)
        self.assertEqual(line.count(' on channel '), 8)
        record = next(item for item in record_text(result.details).splitlines() if item.startswith('not in the DBC'))
        self.assertEqual(record.count(' on channel '), 12)
        self.assertEqual(len(result.details['frames']['not_in_dbc']), 12)

    def test_failure_cleans_up(self):
        """写表时出错：暂存文件夹与已写的文件都删掉，结果目录里只剩用户原有的文件。参数: 无。返回: None。异常: 断言失败。"""
        output = self.root / 'fail'
        output.mkdir()
        (output / 'mine.txt').write_text('keep', encoding='utf-8')
        config = dict(sources=[dict(paths='a.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(decoded_csv=dict(name='all')))
        (self.root / 'fail.json').write_text(json.dumps(config), encoding='utf-8')
        with mock.patch.object(decoded_csv, '_write_signals', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                decode_can_files(self.root / 'fail.json', output)
        self.assertEqual([item.name for item in output.iterdir()], ['mine.txt'])

    def test_codes_match_cantools(self):
        """整批取原始码与cantools逐帧取值（scaling=False）相同：accept.dbc的全部信号与一个位段，随机数据、各种帧长；
        IEEE浮点与没有整批计划的信号走逐帧取值，结果同样相同。参数: 无。返回: None。异常: 断言失败。"""
        from cantools.database.utils import create_encode_decode_formats, decode_data
        from chronaxis.planning.frame_signals import DbcChannels, load_dbc_channels, resolve_signal_field
        from chronaxis.results.frame_decoding import DecodedColumn
        dbcs = load_dbc_channels({'1': 'accept.dbc'}, self.root, '$')
        generator = np.random.default_rng(7)
        payloads = generator.integers(0, 256, size=(200, 8), dtype=np.uint8)
        targets = [target for message in dbcs.files[0].database.messages for signal in message.signals
                   for target in resolve_signal_field({'frame_id': message.frame_id, 'signal': signal.name}, dbcs, '$').targets]
        targets += list(resolve_signal_field({'channel': 1, 'frame_id': 0x7E8, 'bits': dict(BITS, signed=True)}, DbcChannels((), '$'), '$').targets)
        for target in targets:
            with self.subTest(signal=target.layout.name):
                message = None if target.message is None else dbcs.files[0].database.get_message_by_name(target.message)
                column = DecodedColumn((1, target.layout.name), target.layout, 1, target.frame_id, target.is_extended, message,
                                       'accept.dbc' if message else None, target.layout.name, None, ())
                got = column.codes(payloads, np.full(200, 8, dtype=np.int64)).tolist()
                formats = create_encode_decode_formats([target.layout.signal], 8)
                expected = [decode_data(row.tobytes(), 8, [target.layout.signal], formats, False, False, False, False)[target.layout.signal.name]
                            for row in payloads]
                # 浮点信号在随机数据上可以是NaN：按“同为NaN或相等”比较（取值的位与cantools相同）。
                self.assertEqual(len(got), len(expected))
                for mine, theirs in zip(got, expected):
                    self.assertTrue(mine == theirs or (mine != mine and theirs != theirs), (mine, theirs))

    def test_exact_decimals(self):
        """物理值按十进制精确计算（决定第24项）：系数0.1的4012写401.2（不是401.20000000000005），0.01的3530写35.3，
        0.5的-200写-100，系数0.1偏移-40的855写45.5；无符号64位的大码按Python整数算；浮点写最短往返写法、整数值不带“.0”。
        参数: 无。返回: None。异常: 断言失败。"""
        from types import SimpleNamespace
        from chronaxis.results.decoded_csv import ValueText, seconds_texts

        def texts(factor, offset, codes, *, length=16, signed=True, is_float=False, dtype=np.int64):
            """按给定换算写一组码。返回: 文字列表。"""
            layout = SimpleNamespace(factor=factor, offset=offset, length=length, signed=signed, is_float=is_float, choices=())
            return [str(item) for item in ValueText(layout, 'physical').texts(np.array(codes, dtype=dtype)).tolist()]

        self.assertEqual(texts(0.1, 0, [4012, 4000, -1, 0]), ['401.2', '400', '-0.1', '0'])
        self.assertEqual(texts(0.01, 0, [3530, 3525, -5]), ['35.3', '35.25', '-0.05'])
        self.assertEqual(texts(0.5, 0, [-200, 1]), ['-100', '0.5'])
        self.assertEqual(texts(0.1, -40, [855, 400, 0]), ['45.5', '0', '-40'])
        self.assertEqual(texts(2, 0, [100]), ['200'])
        big = 2 ** 64 - 1
        self.assertEqual(texts(0.001, 0, [big], length=64, signed=False, dtype=np.uint64), ['18446744073709551.615'])
        # 单精度浮点、系数1偏移0：写单精度下最短的数字（决定第28项）；双精度或带系数时写双精度下最短的数字。
        self.assertEqual(texts(1, 0, [1.5, -0.25, 2.0, 0.10000000149011612], length=32, is_float=True, dtype=np.float64),
                         ['1.5', '-0.25', '2', '0.1'])
        self.assertEqual(texts(1, 0, [0.1, 0.10000000149011612], length=64, is_float=True, dtype=np.float64),
                         ['0.1', '0.10000000149011612'])
        self.assertEqual(texts(2, 0, [0.10000000149011612], length=32, is_float=True, dtype=np.float64), ['0.20000000298023224'])
        self.assertEqual(seconds_texts(np.array([0, 250_000_000, 1_000_000_001, -500_000_000], dtype=np.int64)).tolist(),
                         ['0.000000', '0.250000', '1.000000001', '-0.500000'])

    def test_same_values_as_analysis(self):
        """取值与分析逐个相同：同一份文件、同一组信号，can decode的物理值与分析配置outputs.signal_csv导出的值按数值相同（相对误差
        不超过1e-12，决定第24项）。分析用decode_policy: partial（短帧里取得到的信号照取，与解码导出口径相同）。
        两处已知的差别在这里排除：分析的会话范围是[第一帧, 最后一帧)，最后一帧那一刻不在范围里，所以在a.asc末尾另加一帧
        （4秒的0x700），让3.5秒的短帧落在范围内；分析在不属于本分支的多路帧上记一条“没有值”的更新（value为空），解码导出不记，
        比较时只比有值的。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis import AnalysisPlan, AnalysisRunner
        text = data.ASC_TEXT.replace('End TriggerBlock', '   4.000000 1  700             Rx   d 8 01 02 03 04 05 06 07 08\nEnd TriggerBlock')
        (self.root / 'a.asc').write_text(text, encoding='ascii')
        names = {'pv': ('0x1E5', 'PackVoltage'), 'speed': ('0x2AE', 'VehSpd'), 'torque': ('0x2AE', 'Torque'), 'value_b': ('0x3E8', 'ValueB')}
        signals = [dict(name=name, field=dict(frame_id=frame_id, signal=signal), valid_for='2s') for name, (frame_id, signal) in names.items()]
        signals.append(dict(name='coolant', field=dict(frame_id='0x7E8', channel=1, bits=BITS), valid_for='3s', unit='degC'))
        config = dict(config_version=4, dataset=dict(name='same'), signals=signals,
                      sources=[dict(paths=['a.asc'], dbc_by_channel={'1': 'accept.dbc'}, reader=dict(decode_policy='partial'))],
                      outputs=dict(signal_csv=dict(signals=list(names) + ['coolant'])))
        with AnalysisRunner().run(AnalysisPlan.from_dict(config, base_dir=self.root), work_dir=self.root / 'analysis-work') as result:
            manifest = result.write(self.root / 'analysis-out')
        exported = sorted(Path(manifest.manifest_path).parent.glob('exports_*/export-*/original.csv'))[0]
        with exported.open(encoding='utf-8-sig', newline='') as stream:
            analysis = {}
            for row in csv.DictReader(stream):
                if row['value']:
                    analysis.setdefault(row['signal'], []).append(float(row['value']))
        decoded = series(self.run_decode({'name': 'all', 'messages': ['0x1E5', '0x2AE', '0x3E8'], 'signals': [COOLANT]}).tables[0])
        heads = {'pv': header('PackVoltage'), 'speed': header('VehSpd'), 'torque': header('Torque'), 'value_b': header('ValueB'),
                 'coolant': 'coolant_temp(1,0x7E8,bits)'}
        for name, head in heads.items():
            with self.subTest(signal=name):
                values = [float(value) for _, value, _ in decoded[head]]
                self.assertEqual(len(values), len(analysis[name]))
                if name == 'pv':
                    self.assertEqual(len(values), 5)  # 包括3.5秒的4字节短帧。
                for mine, theirs in zip(values, analysis[name]):
                    self.assertLessEqual(abs(mine - theirs), 1e-12 * max(1.0, abs(theirs)))


if __name__ == '__main__':
    unittest.main()
