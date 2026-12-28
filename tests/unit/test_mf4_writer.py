"""MF4-01/B1、B2：写成MF4的报文文件。

2026-12-22 | [school] liuyaoze。
职责: 用mdf4_walk逐字节核对写出的文件（块、字段、时间、压缩），再核对can convert与分析导出写成MF4后读回来与原来的报文相同。
输入: 随机帧与test_mdf4_files的合成报文。约束: 分块大小调小，让几帧就跨块。
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import numpy as np

from chronaxis.can_compare import compare_can_files
from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results import mf4_writer
from chronaxis.results.budget import BudgetExceededError, ResourceBudget
from chronaxis.results.direct_frames import EXTENDED_BIT, FLAG_REMOTE, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE
from chronaxis.results.direct_mdf import frame_columns
from chronaxis.results.mf4_writer import MF4Field, MF4FrameWriter, MF4Output
from chronaxis.sources.mdf_can import CANFrames
from mdf4_walk import Walk, raw_value, stamp_ns
import test_mdf4_files as files
from test_mdf4_can import random_frame

NAMES = {KIND_DATA: 'CAN_DataFrame', KIND_FD: 'CAN_DataFrame', KIND_REMOTE: 'CAN_RemoteFrame', KIND_ERROR: 'CAN_ErrorFrame'}


def batch(rows: list) -> tuple:
    """把帧整理成写入器收的样子。参数: rows (list): [(纳秒, 帧型, 通道, ID, 标志, DLC, 数据)]。返回: (FrameColumns, 帧型, 时间)。异常: 无。"""
    data = np.zeros((len(rows), 64), np.uint8)
    for place, row in zip(data, rows):
        if row[1] == KIND_DATA:
            place[:] = 0xA5  # BLF里短帧后面的字节可能是任意值，写出时应当清零。
        place[:len(row[6])] = np.frombuffer(row[6], np.uint8)
    stamps, kinds, channels, identifiers, flags, codes = (np.array([row[k] for row in rows], kind) for k, kind in enumerate((np.int64, np.uint8, np.uint32, np.uint32, np.uint8, np.uint8)))
    frames = CANFrames(stamps, kinds, channels, identifiers, flags, codes, np.array([len(row[6]) for row in rows], np.uint8), data)
    return frame_columns(frames), kinds, stamps


def content(walk: Walk) -> list:
    """参考读法读出的全部帧，按组排。参数: walk (Walk): 文件。返回: 与batch的rows相同写法的列表。异常: AssertionError。"""
    found = []
    for group in walk.groups:
        name = group['name'].split(' ')[0]
        assert group['source'] == (2, 2, 'CAN') and group['flags'] == 6 and group['channels'][name]['type'] == 10
        for row in range(group['count']):
            value = {key.partition('.')[2]: raw_value(group, key, row) for key in group['channels'] if '.' in key}
            kind = {'CAN_RemoteFrame': KIND_REMOTE, 'CAN_ErrorFrame': KIND_ERROR}.get(name, KIND_FD if value.get('EDL') else KIND_DATA)
            data = value.get('DataBytes', b'')
            assert not any(data[value['DataLength']:])
            flags = FLAG_TX * value['Dir'] | FLAG_REMOTE * (kind == KIND_REMOTE) | 2 * value.get('BRS', 0) | 4 * value.get('ESI', 0)
            found.append((stamp_ns(group, 'Timestamp', row), kind, value['BusChannel'], value['ID'] | EXTENDED_BIT * value['IDE'], flags, value['DLC'], data[:value['DataLength']]))
    return found


class MF4WriterTests(unittest.TestCase):
    """状态: budget为内存额度，每个用例结束时应当全部退还。"""

    def setUp(self) -> None:
        """参数: 无。返回: None。异常: 无。"""
        self.budget = ResourceBudget()

    def written(self, batches: list, *, pool: object = None, start: 'int | None' = files.BASE * 10 ** 9, zone: 'tuple | None' = None) -> Walk:
        """写几批帧并用参考读法打开。参数: batches (list): 每批的rows；pool (object): 线程池；start (int | None)、zone (tuple | None): 开始时刻与时差。返回: Walk。异常: 写出错误。"""
        stream, before = io.BytesIO(), self.budget.spool_bytes
        writer = MF4FrameWriter(stream, self.budget, pool=pool, zone=zone)
        for rows in batches:
            writer.write(batch(rows), len(rows))
        writer.finish(start, None)
        self.assertEqual(self.budget.ram_bytes, 0)
        self.assertEqual(self.budget.spool_bytes - before, len(stream.getvalue()))
        return Walk(stream.getvalue())

    def test_every_field(self) -> None:
        """四种帧随机混写、分批写、块很小：参考读法读出的每个字段与写进去的相同，时间逐纳秒相同；有没有线程池结果一样。参数: 无。返回: None。异常: 断言失败。"""
        rng = random.Random(5)
        rows, stamp = [], 0
        for _ in range(700):
            stamp += rng.choice((0, 1, 333, 10 ** 9 + 7))
            rows.append((stamp, *random_frame(rng, rng.choice((KIND_DATA, KIND_DATA, KIND_FD, KIND_REMOTE, KIND_ERROR)))))
        # 错误帧的DLC与数据照原样，超过8个字节的数据只有CAN FD的错误帧才有。
        rows = [(*row[:5], len(row[6]), row[6]) if row[1] == KIND_ERROR else row for row in rows]
        order = {KIND_DATA: 0, KIND_FD: 1, KIND_REMOTE: 2, KIND_ERROR: 3}
        expected = sorted(rows, key=lambda row: order[row[1]])
        for size in (1, 700, 5000, 1 << 20):
            with self.subTest(size=size), mock.patch.object(mf4_writer, 'BLOCK_BYTES', size), ThreadPoolExecutor(3) as pool:
                for worker in (None, pool):
                    walk = self.written([rows[a:a + 150] for a in range(0, 700, 150)], pool=worker)
                    self.assertEqual([group['name'] for group in walk.groups], ['CAN_DataFrame', 'CAN_DataFrame', 'CAN_RemoteFrame', 'CAN_ErrorFrame'])
                    self.assertEqual(content(walk), expected)
                    time = walk.groups[0]['channels']['Timestamp']
                    self.assertEqual((time['kind'], time['sync'], time['unit'], time['rule']), (2, 1, 's', ('linear', 0.0, 1e-9)))

    def test_header_time(self) -> None:
        """只知道当地时刻、知道时差、只知道是UTC、没有日期四种文件头。参数: 无。返回: None。异常: 断言失败。"""
        rows, start = [(0, KIND_DATA, 1, 1, 0, 1, b'a')], files.BASE * 10 ** 9
        for zone, expected in ((None, (start, (0, 0, 1))), ((480,), (start - 8 * 3600 * 10 ** 9, (480, 0, 2))), ((-90,), (start + 5400 * 10 ** 9, (-90, 0, 2))), ((), (start, (0, 0, 0)))):
            with self.subTest(zone=zone):
                walk = self.written([rows], zone=zone)
                self.assertEqual((walk.start, walk.zone), expected)
        self.assertEqual((self.written([], start=None).start, self.written([]).groups), (0, []))
        with self.assertRaisesRegex(ValueError, 'before 1970'):
            self.written([rows], start=1, zone=(1,))

    def test_what_cannot_be_written(self) -> None:
        """不知道DLC的远程帧、通道超出范围：报错；写到一半放弃时内存全部退还；额度不够时报额度错误。参数: 无。返回: None。异常: 断言失败。"""
        for row, message in (((0, KIND_REMOTE, 1, 1, FLAG_REMOTE | FLAG_REMOTE_NO_DLC, 0, b''), 'no DLC'), ((0, KIND_DATA, 0, 1, 0, 1, b'a'), 'from 1 to 65535'), ((0, KIND_FD, 70000, 1, 0, 1, b'a'), 'from 1 to 65535')):
            with self.subTest(message=message):
                writer = MF4FrameWriter(io.BytesIO(), self.budget)
                writer.write(batch([(0, KIND_DATA, 1, 1, 0, 1, b'a')]), 1)
                with self.assertRaisesRegex(ValueError, message):
                    writer.write(batch([row]), 1)
                writer.close()
                self.assertEqual(self.budget.ram_bytes, 0)
        writer = MF4FrameWriter(io.BytesIO(), ResourceBudget(100_000))
        with self.assertRaises(BudgetExceededError):
            writer.write(batch([(0, KIND_DATA, 1, 1, 0, 1, b'a')]), 1)

    def test_signals(self) -> None:
        """测量信号用的几种列：有符号、浮点、文字、码到文字、单位与说明。参数: 无。返回: None。异常: 断言失败。"""
        stream = io.BytesIO()
        output = MF4Output(stream, self.budget)
        group = output.group('10ms', (MF4Field('time', 8, unit='s', master=True), MF4Field('温度', 2, mf4_writer.SIGNED, 'degC', comment='mean'), MF4Field('U', 8, mf4_writer.FLOAT, 'V'),
                                      MF4Field('Mode', 1, labels={2: 'Charging', 0: 'Idle'}), MF4Field('note', 6, mf4_writer.TEXT)))
        group.add([np.array([5, 7], '<u8'), np.array([-3, 300], '<i2'), np.array([0.1, -2.5]), np.array([2, 0], 'u1'), np.array(['开'.encode(), b'ab'], 'S6')], 2)
        output.finish(files.BASE * 10 ** 9)
        walk = Walk(stream.getvalue())
        found = walk.groups[0]
        self.assertEqual((found['name'], found['flags'], found['source']), ('10ms', 0, None))
        self.assertEqual([[raw_value(found, name, row) for name in found['channels']] for row in range(2)], [[5, -3, 0.1, 2, '开'], [7, 300, -2.5, 0, 'ab']])
        self.assertEqual([(item['unit'], item['comment'], item['rule']) for item in found['channels'].values()],
                         [('s', '', ('linear', 0.0, 1e-9)), ('degC', 'mean', None), ('V', '', None), ('', '', ('text', {0.0: 'Idle', 2.0: 'Charging'})), ('', '', None)])


class MF4ExportTests(files.MDF4FileToolTests):
    """can convert与分析导出写成MF4。状态: 见MDF4FileToolTests。"""

    def test_convert(self) -> None:
        """BLF、MF4写成MF4：内容相同；截取、筛选、合并、分文件、切份、改通道号、挪时间、改写后，与写成BLF的结果逐帧相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [files.traffic(200), files.traffic(60, first=1600), files.traffic(90, first=64, gap=12, number=2)]
        volumes = self.write(a=rows[0], b=rows[1], c=rows[2])
        dbc = {'1': str(self.root / 'x.dbc')}
        for options in (dict(merge=True, name='all'), dict(name='{source}_x'), dict(merge=True, name='some', ids=['0x1E5'], channels=[1]), dict(name='{source}_{piece}', piece_frames=33),
                        dict(merge=True, name='span', ranges=['2026-07-03 07:59:06.5~2026-07-03 07:59:08.25']), dict(merge=True, name='{piece}', piece_duration='0.5s'),
                        dict(merge=True, name='moved', channel_map=['a.*=4'], time_shift=['a.*=-0.25s']),
                        dict(merge=True, name='edit', dbc_by_channel=dbc, edits=[dict(field=dict(frame_id='0x1E5', signal='PackVoltage'), value=300)])):
            with self.subTest(**options):
                expected = convert_can_files(volumes['blf'], self.output(), format='blf', **options)
                self.assertGreater(len(expected.files), 0)
                for kind in ('blf', 'mf4'):
                    done = convert_can_files(volumes[kind], self.output(), format='mf4', **options)
                    self.assertEqual([path.stem for path in done.files], [path.stem for path in expected.files])
                    for one, other in zip(done.files, expected.files):
                        found = compare_can_files([one], [other])
                        self.assertTrue(found.identical, found.details['messages'][:2])
                        Walk(one.read_bytes())

    def test_format_must_be_written(self) -> None:
        """没写格式：全是MF4时写成MF4；混放时要求写明。来源没有日期时不能写MF4。参数: 无。返回: None。异常: 断言失败。"""
        volumes = self.write(a=files.traffic(20))
        self.assertEqual(convert_can_files(volumes['mf4'], self.output(), name='x').files[0].name, 'x.mf4')
        with self.assertRaisesRegex(PlanValidationError, 'write --format asc, blf, csv or mf4'):
            convert_can_files(volumes['mf4'] + volumes['blf'], self.output(), name='x', merge=True)
        (self.root / 'n.mf4').write_bytes(files.mf4_log(files.traffic(20), start=0))
        with self.assertRaisesRegex(ValueError, 'MF4 export needs capture_date'):
            convert_can_files([self.root / 'n.mf4'], self.output(), name='x')

    def test_local_dates(self) -> None:
        """MF4写成MF4时文件头照抄时差（写了时差、只有UTC、当地时刻三种）；BLF写成MF4时注明是当地时刻；配置写了时区时用配置的。参数: 无。返回: None。异常: 断言失败。"""
        rows, start = files.traffic(20), files.BASE * 10 ** 9
        heads = dict(zoned=(dict(zone=480), (start, (480, 0, 2))), utc=(dict(flags=0), (start, (0, 0, 0))), local=(dict(flags=1), (start, (0, 0, 1))))
        for name, (head, expected) in heads.items():
            (self.root / f'{name}.mf4').write_bytes(files.mf4_log(rows, **head))
            with self.subTest(name=name):
                walk = Walk(convert_can_files([self.root / f'{name}.mf4'], self.output(), name='x').files[0].read_bytes())
                self.assertEqual((walk.start, walk.zone), expected)
        files.blf_log(self.root / 'b.blf', rows)
        walk = Walk(convert_can_files([self.root / 'b.blf'], self.output(), name='x', format='mf4').files[0].read_bytes())
        self.assertEqual((walk.start, walk.zone), (start, (0, 0, 1)))
        config = self.root / 'zone.json'
        source = dict(paths=['b.blf'], time=dict(time_type='absolute', timezone='+08:00'))
        config.write_text(json.dumps(dict(sources=[source], outputs=dict(can_frames=dict(name='x', format='mf4')))), encoding='utf-8')
        walk = Walk(convert_can_files(config, self.output()).files[0].read_bytes())
        self.assertEqual((walk.start, walk.zone), (start - 8 * 3600 * 10 ** 9, (480, 0, 2)))

    def exported(self, paths: list, form: str, **more: object) -> list:
        """运行一次分析，取出报文导出的各个文件。参数: paths (list): 来源；form (str): 导出格式；more (object): 顶层键，can_frames的并进导出项，source的并进来源。返回: [Path]。异常: 断言失败为运行不成功。"""
        frames = {'name': 'x', 'format': form, **more.pop('can_frames', {})}
        raw = dict(config_version=4, dataset=dict(name='d'), sources=[dict(name='bus', paths=[str(path) for path in paths], dbc_by_channel={'1': str(self.root / 'x.dbc')}, **more.pop('source', {}))],
                   signals=[dict(name='u', source='bus', field=dict(frame_id='0x1E5', signal='PackVoltage'), valid_for='1s')],
                   calculations=[dict(name='mean', operation='sample_mean', expr='u')], outputs=dict(can_frames=frames), **more)
        config, out = self.root / f'run{self.turn}.json', self.output()
        config.write_text(json.dumps(raw), encoding='utf-8')
        text = io.StringIO()
        with redirect_stdout(text), redirect_stderr(text):
            code = main(['run', str(config), '--output', str(out)])
        self.assertEqual(code, 0, text.getvalue())
        return sorted(path for path in out.rglob('*.' + form))

    def test_analysis_export(self) -> None:
        """分析里导出报文：BLF与MF4两种来源、整段与事件前后两种范围、按源文件分开、重采样，写成MF4与写成BLF的逐帧相同。参数: 无。返回: None。异常: 断言失败。"""
        volumes = self.write(a=files.traffic(200), b=files.traffic(60, first=1600))
        around = dict(rules=[dict(name='low', rule_type='condition_duration', condition='u < 302', minimum_duration='0s', duration_comparison='>=')],
                      windows=[dict(name='around', rule='low', pre='0.1s', post='0.2s')], can_frames=dict(scope=dict(window='around')))
        grid = dict(period='0.05s', max_gap='1s', messages=[dict(frame_id='0x1E5', continuous=['PackVoltage'])])
        for options in ({}, around, dict(can_frames=dict(split=True, name='{source}')), dict(can_frames=dict(resampling=grid)), dict(can_frames=dict(timezone='+00:00'), source=dict(time=dict(time_type='absolute', timezone='+08:00')))):
            with self.subTest(**options):
                expected = self.exported(volumes['blf'], 'blf', **json.loads(json.dumps(options)))
                self.assertGreater(len(expected), 0)
                for kind in ('blf', 'mf4'):
                    if kind == 'mf4' and 'source' in options:
                        continue
                    done = self.exported(volumes[kind], 'mf4', **json.loads(json.dumps(options)))
                    self.assertEqual(len(done), len(expected))
                    for one, other in zip(done, expected):
                        self.assertTrue(compare_can_files([one], [other]).identical)
                        Walk(one.read_bytes())

    def test_frame_by_frame_export(self) -> None:
        """MF4来源不能走直接导出时改用逐帧导出：写出的ASC、BLF逐帧相同；写成MF4没有这条路，读文件之前就报错。参数: 无。返回: None。异常: 断言失败。"""
        volumes = self.write(a=files.traffic(200), b=files.traffic(60, first=1600))
        direct = {form: self.exported(volumes['mf4'], form) for form in ('asc', 'blf')}
        with mock.patch('chronaxis.execution.record_exports.DIRECT_EXPORT_ENABLED', False):
            found = {form: self.exported(volumes['mf4'], form) for form in direct}
            with self.assertRaisesRegex(AssertionError, 'Exporting as mf4 only works when direct export applies'):
                self.exported(volumes['mf4'], 'mf4')
        for form, expected in direct.items():
            with self.subTest(form=form):
                self.assertTrue(compare_can_files(found[form], expected).identical)


for _name in ('test_range_by_file_seconds', 'test_decode', 'test_compare', 'test_inspect'):
    # 只借用取样函数，这几项已在test_mdf4_files里跑过。
    setattr(MF4ExportTests, _name, None)


if __name__ == '__main__':
    unittest.main()
