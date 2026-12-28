"""MF4-01/A6：inspect、can convert、can decode、can compare读MF4，结果与同一批报文的BLF相同。

2026-12-22 | [school] liuyaoze。
输入: 临时目录里的小文件：BLF由python-can写，MF4由mdf4_case按字节拼出（三种帧各一个数据组），两边互不依赖。
约束: 时间取1/512秒的倍数，每个文件从1/8秒的倍数开始，这样BLF的浮点秒与只到毫秒的文件头都没有误差；文件头都写同一个时刻，MF4注明时差为0。
"""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

import can

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.can_compare import compare_can_files
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.input_overview import overview, overview_text
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.direct_frames import EXTENDED_BIT, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE
import frame_edit_data
from published_paths import export_root
from mdf4_case import Block, assemble, channel, data_group, group, header
from test_mdf4_can import CAN, chained, linear

BASE = 1783065546  # 2026-07-03 07:59:06 UTC；文件头的时刻。
STEP = 1_953_125  # 1/512秒。
FIELDS = (('BusChannel', 0, 1), ('ID', 1, 4), ('IDE', 5, 1), ('DLC', 6, 1), ('DataLength', 7, 1), ('DataBytes', 8, 64), ('Dir', 72, 1), ('EDL', 73, 1), ('BRS', 74, 1), ('ESI', 75, 1))
NAMES = {KIND_DATA: 'CAN_DataFrame', KIND_FD: 'CAN_DataFrame', KIND_REMOTE: 'CAN_RemoteFrame', KIND_ERROR: 'CAN_ErrorFrame'}


def mf4_log(rows: list, *, start: int = BASE * 10 ** 9, flags: int = 2, zone: int = 0) -> bytes:
    """三种帧各一个数据组。参数: rows (list): [(纳秒, 帧型, 通道, 含扩展标志的ID, 标志, DLC, 数据)]；start (int)、flags (int)、zone (int): 文件头的时刻、时间标志与时差分钟。返回: 文件内容。异常: 无。"""
    after = None
    for name in ('CAN_ErrorFrame', 'CAN_RemoteFrame', 'CAN_DataFrame'):
        records = [struct.pack('<QBIBBB64sBBBB', stamp, number, identifier & EXTENDED_BIT - 1, identifier >> 31, dlc, len(data), data, mark & FLAG_TX, kind == KIND_FD, bool(mark & 2), bool(mark & 4))
                   for stamp, kind, number, identifier, mark, dlc, data in rows if NAMES[kind] == name]
        parts = chained([channel(f'{name}.{field}', 0, 10 if field == 'DataBytes' else 0, 8 + at, 8 * size) for field, at, size in FIELDS])
        time = channel('time', 2, 0, 0, 64, sync=1, conversion=linear(1e-9), after=channel(name, 0, 10, 8, 8 * 76, part=parts))
        after = data_group(group(time, len(records), 84, flags=6, source=CAN), Block('DT', data=b''.join(records)), after=after)
    return assemble(header(after, start, zone, 0, flags))


def blf_log(path: Path, rows: list) -> None:
    """同一批帧写成BLF。参数: path (Path): 文件；rows (list): 见mf4_log。返回: None。异常: 写入错误。"""
    with can.BLFWriter(path) as writer:
        for stamp, kind, number, identifier, mark, dlc, data in rows:
            writer.on_message_received(can.Message(
                timestamp=BASE + stamp / 10 ** 9, arbitration_id=identifier & EXTENDED_BIT - 1, is_extended_id=bool(identifier & EXTENDED_BIT), channel=number - 1, data=data,
                dlc=len(data) if kind == KIND_FD else dlc, is_fd=kind == KIND_FD, is_remote_frame=kind == KIND_REMOTE, is_error_frame=kind == KIND_ERROR, is_rx=not mark & FLAG_TX,
                bitrate_switch=bool(mark & 2), error_state_indicator=bool(mark & 4)))


def traffic(count: int, *, first: int = 0, gap: int = 8, number: int = 1, special: bool = True) -> list:
    """一段报文：0x1E5带计数，夹着扩展ID、发送方向、CAN FD、远程帧、错误帧。

    参数: count (int): 帧数；first (int): 首帧的格数（每格1/512秒）；gap (int): 相邻两帧隔几格；number (int): 通道；special (bool): 要不要后三种。返回: 见mf4_log的rows。异常: 无。
    """
    rows = []
    for index in range(count):
        stamp, turn = (first + gap * index) * STEP, index % 8
        if turn == 3:
            row = (KIND_DATA, number, 0x18FF0102 | EXTENDED_BIT, FLAG_TX, 5, bytes(range(5)))
        elif special and turn == 5:
            row = (KIND_FD, number, 0x300, 2, 9, bytes(range(index % 100, index % 100 + 12)))
        elif special and index % 32 == 6:
            row = (KIND_REMOTE, number, 0x301, 0, 4, b'')
        elif special and index % 32 == 7:
            row = (KIND_ERROR, number, 0, 0, 0, b'')
        else:
            row = (KIND_DATA, number, 0x1E5, 0, 8, struct.pack('<HhBBBB', 3000 + index, 2 * index - 100, index % 3, 60, index % 16, 0))
        rows.append((stamp, *row))
    return rows


class MDF4FileToolTests(unittest.TestCase):
    """状态: root为临时目录，里面有DBC（frame_edit_data）与按需写出的同名BLF、MF4。"""

    def setUp(self) -> None:
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.turn = Path(folder.name), 0
        (self.root / 'x.dbc').write_text(frame_edit_data.DBC_TEXT, encoding='utf-8')

    def write(self, **volumes: list) -> dict:
        """每卷各写一个BLF与一个MF4。参数: volumes (list): 文件名=各帧。返回: {'blf': [Path], 'mf4': [Path]}。异常: 写入错误。"""
        for name, rows in volumes.items():
            blf_log(self.root / f'{name}.blf', rows)
            # python-can把第一帧的时刻写进BLF文件头，MF4的文件头也这样写。
            first = rows[0][0]
            (self.root / f'{name}.mf4').write_bytes(mf4_log([(row[0] - first, *row[1:]) for row in rows], start=BASE * 10 ** 9 + first))
        return {kind: [self.root / f'{name}.{kind}' for name in volumes] for kind in ('blf', 'mf4')}

    def output(self) -> Path:
        """参数: 无。返回: 还没有用过的结果目录。异常: 无。"""
        self.turn += 1
        return self.root / f'out{self.turn}'

    @staticmethod
    def frames(path: Path) -> list:
        """读出一个转换结果的内容。参数: path (Path): 文件。返回: 文本文件为各行的字节，BLF为各帧的全部字段。异常: 读取错误。"""
        if path.suffix != '.blf':
            return path.read_bytes().splitlines()
        with can.BLFReader(path) as reader:
            return [(reader.start_timestamp, round(item.timestamp * 10 ** 6), item.channel, item.arbitration_id, item.is_extended_id, item.is_rx, item.is_fd, item.is_remote_frame, item.is_error_frame,
                     item.bitrate_switch, item.error_state_indicator, item.dlc, bytes(item.data)) for item in reader]

    def same_output(self, files: dict, **options: object) -> dict:
        """两种输入各转换一次，核对输出相同。参数: files (dict): write的返回值；options (object): 传给convert_can_files。返回: MF4那次的结果。异常: 断言失败。"""
        found = {kind: convert_can_files(paths, self.output(), **options) for kind, paths in files.items()}
        self.assertEqual([path.name for path in found['mf4'].files], [path.name for path in found['blf'].files])
        self.assertEqual([note.replace('.mf4', '.blf') for note in found['mf4'].notes], list(found['blf'].notes))
        for one, other in zip(found['mf4'].files, found['blf'].files):
            self.assertGreater(len(self.frames(one)), 0)
            self.assertEqual(self.frames(one), self.frames(other))
        return found['mf4']

    def test_convert(self) -> None:
        """三种输出格式，含远程帧、错误帧、CAN FD、扩展ID与收发方向；按时间段、按报文、分文件、改通道号、挪动时间、改写。参数: 无。返回: None。异常: 断言失败。"""
        for form in ('asc', 'blf', 'csv'):
            # 报文CSV不能写CAN FD与错误帧。
            special = form != 'csv'
            files = self.write(a=traffic(200, special=special), b=traffic(60, first=200 * 8, special=special), c=traffic(90, first=64, gap=12, number=2, special=special))
            first = {kind: paths[:1] for kind, paths in files.items()}
            for options in (dict(merge=True, name='all'), dict(name='{source}_x'), dict(merge=True, name='some', ids=['0x1E5'], channels=[1]),
                            dict(merge=True, name='span', ranges=['2026-07-03 07:59:06.5~2026-07-03 07:59:08.25'])):
                with self.subTest(format=form, **options):
                    self.same_output(files, format=form, **options)
            with self.subTest(format=form, case='one file'):
                self.same_output(first, format=form, name='cut_{piece}', piece_frames=70)
                self.same_output(first, format=form, name='from', ranges=['~2026-07-03 07:59:07'], channel_map=['a.*=4'], time_shift=['a.*=-0.25s'])
                self.same_output(first, format=form, name='edit', dbc_by_channel={'1': str(self.root / 'x.dbc')}, edits=[dict(field=dict(frame_id='0x1E5', signal='PackVoltage'), value=300)])

    def test_export_from_analysis(self) -> None:
        """分析里按窗口与整段导出报文：来源的时间整体平移过，写出的帧仍与BLF来源的相同。参数: 无。返回: None。异常: 断言失败。"""
        files = self.write(a=traffic(200), b=traffic(60, first=200 * 8))
        rule = dict(name='on', rule_type='condition_duration', condition='volt > 302 and volt < 304', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')
        window = dict(name='around', rule='on', anchor='activity', pre='250ms', post='100ms', merge='none')
        for name, outputs in (('window', dict(scope=dict(window='around'), name='w_{n}')), ('session', dict(name='all'))):
            found = {}
            for kind, paths in files.items():
                self.turn += 1
                raw = dict(config_version=4, dataset=dict(name='set'), sources=[dict(name='bus', paths=[str(path) for path in paths], dbc_by_channel={'1': str(self.root / 'x.dbc')}, time=dict(offset='7.5s'))],
                           signals=[dict(name='volt', field=dict(frame_id='0x1E5', signal='PackVoltage'), dtype='float64', valid_for='1s')], rules=[rule], windows=[window],
                           outputs=dict(can_frames=dict(source='bus', format='asc', **outputs)))
                with AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=self.root / f'work{self.turn}') as result:
                    made = result.write(self.output())
                found[kind] = {path.name: self.frames(path) for path in sorted(export_root(made).rglob('*.asc'))}
            with self.subTest(name):
                self.assertGreater(sum(map(len, found['mf4'].values())), 30)
                self.assertEqual(found['mf4'], found['blf'])

    def test_range_by_file_seconds(self) -> None:
        """“文件名@秒数”按文件记录的时刻；只写时刻会提示要写日期。参数: 无。返回: None。异常: 断言失败。"""
        files = self.write(a=traffic(200))
        with self.assertRaisesRegex(PlanValidationError, 'MF4'):
            convert_can_files(files['mf4'], self.output(), format='asc', name='x', ranges=['07:59:06~07:59:07'])
        without = self.root / 'n.mf4'
        without.write_bytes(mf4_log(traffic(200, special=False), start=0))
        done = convert_can_files([without], self.output(), format='csv', name='x', ranges=['n.mf4@0.5~1'])
        # 每1/64秒一帧，包含起点、不含终点。
        self.assertEqual(done.details['outputs'][0]['frames'], 32)

    def test_decode(self) -> None:
        """解码导出的各个数值表与BLF相同。参数: 无。返回: None。异常: 断言失败。"""
        files, dbc = self.write(a=traffic(200), b=traffic(60, first=200 * 8)), {'1': str(self.root / 'x.dbc')}
        for options in (dict(), dict(messages=['0x1E5'], values='choices', datetime=True)):
            with self.subTest(**options):
                tables = []
                for kind in ('blf', 'mf4'):
                    out = self.output()
                    decode_can_files(files[kind], out, name='v', dbc_by_channel=dbc, **options)
                    tables.append([self.frames(path) for path in sorted(out.glob('v*.csv')) if 'signals' not in path.name])
                self.assertGreater(len(tables[0][0]), 100)
                self.assertEqual(tables[1], tables[0])

    def test_compare(self) -> None:
        """同一批报文的BLF与MF4逐帧相同；少一帧、改一个字节时能找出来。参数: 无。返回: None。异常: 断言失败。"""
        rows = traffic(200)
        files = self.write(a=rows)
        self.assertTrue(compare_can_files(files['blf'], files['mf4']).identical)
        changed = [row for index, row in enumerate(rows) if index != 17]
        changed[40] = (*changed[40][:6], b'\x01' + changed[40][6][1:])
        (self.root / 'b.mf4').write_bytes(mf4_log(changed))
        found = compare_can_files(files['blf'], [self.root / 'b.mf4'])
        self.assertFalse(found.identical)
        self.assertEqual([found.counts[key] for key in ('only in A', 'only in B', 'different content', 'different time')], [1, 0, 1, 0])

    def test_inspect(self) -> None:
        """每个文件的统计与BLF相同（错误帧、远程帧、CAN FD、信号最大最小值），几卷的接法也相同；另写时区。参数: 无。返回: None。异常: 断言失败。"""
        files = self.write(a=traffic(200), b=traffic(60, first=200 * 8))
        dbc = {None: self.root / 'x.dbc'}
        found = {kind: json.loads(json.dumps(overview(paths, dbc=dbc)).replace('.' + kind, '.log')) for kind, paths in files.items()}
        extra = [{key: item.pop(key) for key in ('time_zone', 'not_read', 'notes')} for item in found['mf4']['files']]
        self.assertEqual(extra, [dict(time_zone='UTC', not_read={}, notes=[])] * 2)
        for item in found['blf']['files'] + found['mf4']['files']:
            item.pop('format')
        self.assertGreater(found['blf']['files'][0]['fd_frames'], 0)
        self.assertEqual(found['mf4'], found['blf'])
        text = overview_text(overview(files['mf4']))
        self.assertIn('Date reference: 2026-07-03 07:59:06 (MF4 header start time, UTC)', text)

    def test_local_dates(self) -> None:
        """文件头写了时差的按当地时刻写日期；只有UTC的提醒一次，照提示写配置后得到当地日期。参数: 无。返回: None。异常: 断言失败。"""
        rows = traffic(20, special=False)
        for name, head in (('zoned', dict(zone=480)), ('utc', dict(flags=0))):
            (self.root / f'{name}.mf4').write_bytes(mf4_log(rows, **head))
        config = self.root / 'local.json'
        source = dict(paths=['utc.mf4'], time=dict(time_type='absolute', timezone='+08:00'))
        config.write_text(json.dumps(dict(sources=[source], outputs=dict(can_frames=dict(name='x', format='csv')))), encoding='utf-8')
        zoned, utc = (convert_can_files([self.root / f'{name}.mf4'], self.output(), format='csv', name='x') for name in ('zoned', 'utc'))
        local = convert_can_files(config, self.output())
        self.assertEqual(self.frames(zoned.files[0]), self.frames(local.files[0]))
        self.assertNotEqual(self.frames(utc.files[0]), self.frames(local.files[0]))
        self.assertEqual((zoned.notes, len(utc.notes), local.notes), ((), 1, ()))
        self.assertIn('dates are in UTC', utc.notes[0])

    def test_format_must_be_written(self) -> None:
        """几种格式混放又没写输出格式：报错并列出能写的格式。参数: 无。返回: None。异常: 断言失败。"""
        files = self.write(a=traffic(8))
        with self.assertRaisesRegex(PlanValidationError, 'write --format asc, blf, csv or mf4'):
            convert_can_files(files['mf4'] + files['blf'], self.output(), name='x', merge=True)


if __name__ == '__main__':
    unittest.main()
