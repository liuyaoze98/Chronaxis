"""MF4-01/A5：同一份报文分别写成BLF与MF4，分析结果必须相同。

2026-12-22 | [school] liuyaoze。
输入: 本测试临时目录里生成的小型BLF、ASC、MF4与合成DBC。BLF由python-can写，MF4由mdf4_case按字节拼出，两边互不依赖。
做法: 同一份配置只换文件，比较完整的事件行与计算行；时间都取1/8秒的倍数，BLF的浮点秒与精确到毫秒的文件头都没有误差。
"""
from copy import deepcopy
import unittest

import can

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.file_spans import plan_source_files
from chronaxis.sources.file_merge_auto import resolve_plan_file_merge

from test_mdf4_read import bus_file
import test_p5_session_integrals as session_integrals

BASE = 1700000000  # 2023-11-14 22:13:20 UTC；各文件的时间从这里算起。


class MDF4AnalysisTests(unittest.TestCase):
    """状态: h提供DBC、临时目录与BLF写法。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def write(self, kind, rows, name):
        """写一个文件。参数: kind (str): 'blf'、'asc'或'mf4'；rows (list): [(秒, ID, 数据)]；name (str): 不带扩展名的文件名。返回: 公开paths项。异常: 写入错误。"""
        if kind != 'mf4':
            return self.h.source_file(kind, rows, name=name)
        path, first = self.h.root / (name + '.mf4'), min((row[0] for row in rows), default=0)
        path.write_bytes(bus_file([(int((second - first) * 10 ** 9), 1, identifier, 0, data) for second, identifier, data in rows], start=BASE * 10 ** 9 + int(first * 10 ** 9)))
        return dict(path=str(path), offset=f'-{BASE}s')

    def frames(self, start, count, *, step=0.125, current=10, identifier=256):
        """等间隔的报文。参数: start (float): 首帧秒；count (int): 帧数；step (float): 间隔秒；current (int): 电流字节的起始值，逐帧加1；identifier (int): ID。返回: list。异常: 无。"""
        return [(start + index * step, identifier, bytes((100, (current + index) % 256))) for index in range(count)]

    def config(self, files, *, processes=1, merge=None, mode='actual', policy='last_by_sequence'):
        """带规则、规则内积分、全程积分与均值的配置。参数: files (list): paths项；processes (int): 读取进程数；merge (str | None): 接法；mode (str): 积分间隔；policy (str): 同时间政策。返回: dict。异常: 无。"""
        raw = self.h.config(files, processes=processes, mode=mode, policy=policy)
        raw['sources'][0].pop('file_merge')
        if merge:
            raw['sources'][0]['file_merge'] = merge
        raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5 and elapsed >= 0.25', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')]
        raw['calculations'] += [dict(name='high_energy', operation='integral', expr='voltage * current', unit='J', scope=dict(rule='high')),
                                dict(name='mean_voltage', operation='sample_mean', expr='voltage')]
        return raw

    def run_plan(self, raw):
        """运行一次。参数: raw (dict): 配置。返回: (事件行, 计算行)。异常: 原执行错误；内存额度没有全部退还时断言失败。"""
        self.runs = getattr(self, 'runs', 0) + 1
        with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=self.h.root / f'work-{self.runs}') as result:
            events, rows, budget = tuple(result.iter_events()), tuple(result.iter_calculations()), result.spool.budget
            self.notes = result.metadata.file_merge_notes
        self.assertEqual(budget.ram_bytes, 0)
        return events, rows

    def same(self, volumes, configs):
        """同一批报文写成BLF与MF4，逐个配置比较完整结果。

        参数: volumes (list): 每个文件的报文；configs (list): 传给config的关键字。返回: None。异常: 断言失败。
        """
        files = {kind: [self.write(kind, rows, f'f{index}') for index, rows in enumerate(volumes)] for kind in ('blf', 'mf4')}
        for options in configs:
            with self.subTest(**options):
                found = {kind: self.run_plan(self.config(paths, **options)) for kind, paths in files.items()}
                self.assertTrue(found['blf'][0] and found['blf'][1])
                self.assertEqual(found['mf4'], found['blf'])

    def test_files_one_after_another(self):
        """不交叠的几个文件（含只有别的报文的、没有报文的）：直接接续，或移到前一个之后。参数: 无。返回: None。异常: 断言失败。"""
        volumes = [self.frames(0, 9), self.frames(2, 5, identifier=512), [], self.frames(4, 9, current=1) + self.frames(8, 3)]
        self.same(volumes, [dict(merge=merge, processes=processes) for merge in (None, 'move_to_follow') for processes in (1, 2)] + [dict(mode='fixed')])

    def test_files_at_the_same_time(self):
        """时间交叠的几个文件按时间归并。参数: 无。返回: None。异常: 断言失败。"""
        volumes = [self.frames(0.5, 8, current=3), self.frames(0.125, 10, step=0.25, current=12), self.frames(0.375, 6, step=0.25) + self.frames(5, 2, identifier=512)]
        self.same(volumes, [dict(processes=processes, mode=mode) for processes in (1, 2) for mode in ('actual', 'fixed')])

    def bus(self, rows, name, **options):
        """同一批任意报文写成BLF与MF4。参数: rows (list): [(纳秒, 通道, ID, 是否CAN FD, 数据)]；name (str): 文件名；options (object): 传给bus_file。返回: 按格式的paths项。异常: 写入错误。"""
        files = {kind: dict(path=str(self.h.root / f'{name}.{kind}'), offset=f'-{BASE}s') for kind in ('blf', 'mf4')}
        with can.BLFWriter(files['blf']['path']) as writer:
            for stamp, number, identifier, fast, data in rows:
                writer.on_message_received(can.Message(timestamp=BASE + stamp / 10 ** 9, arbitration_id=identifier, is_extended_id=identifier > 0x7FF, channel=number - 1, is_fd=bool(fast), data=data))
        with open(files['mf4']['path'], 'wb') as stream:
            stream.write(bus_file(rows, start=BASE * 10 ** 9, **options))
        return files

    def test_other_frames_in_between(self):
        """夹着别的通道、扩展ID、CAN FD的帧，正常写、几组混写、没有正常结束三种文件：与BLF相同；没有正常结束的写一条说明。参数: 无。返回: None。异常: 断言失败。"""
        step, noise = 10 ** 9 // 8, ((2, 256, 0, b'\x01\x02'), (1, 0x18FF0100, 0, bytes(8)), (1, 300, 1, bytes(64)), (3, 1, 0, b''))
        rows = [row for index in range(40) for row in ((index * step, 1, 256, 0, bytes((100, index % 20))), (index * step + step // 2, *noise[index % 4]))]
        for name, options in (('plain', {}), ('mixed', dict(mixed=True)), ('cut', dict(mixed=True, unfinished=True))):
            files = self.bus(rows, name, **options)
            for processes in (1, 2):
                with self.subTest(name=name, processes=processes):
                    expected = self.run_plan(self.config([files['blf']], processes=processes))
                    self.assertTrue(expected[0])
                    self.assertEqual(self.run_plan(self.config([files['mf4']], processes=processes)), expected)
                    self.assertEqual(['not closed properly' in note for note in self.notes], [True] * (name == 'cut'))

    def test_target_frames_in_fd(self):
        """要解码的报文本身以CAN FD发出，前后各有一段经典帧：结果与BLF相同。参数: 无。返回: None。异常: 断言失败。"""
        rows = [(index * 10 ** 9 // 8, 1, 256, 10 <= index < 20, bytes((100, index % 20))) for index in range(30)]
        files = self.bus(rows, 'fd')
        found = [self.run_plan(self.config([files[kind]])) for kind in ('blf', 'mf4')]
        self.assertTrue(found[0][0])
        self.assertEqual(found[1], found[0])

    def test_formats_together(self):
        """MF4与BLF、ASC放在一个来源里按时间归并，与把MF4换成BLF相同；不写接法时说明混了哪几种格式。参数: 无。返回: None。异常: 断言失败。"""
        volumes = [self.frames(0.5, 8, current=3), self.frames(0.125, 10, step=0.25, current=12), self.frames(3, 6, step=0.25)]
        blf, others = ([self.write(kind, rows, f'{kinds[0]}{k}') for k, (kind, rows) in enumerate(zip(kinds, volumes))] for kinds in (('blf', 'blf', 'asc'), ('mf4', 'blf', 'asc')))
        expected = self.run_plan(self.config(blf, merge='merge_by_time'))
        for processes in (1, 2):
            with self.subTest(processes=processes):
                self.assertEqual(self.run_plan(self.config(others, merge='merge_by_time', processes=processes)), expected)
                self.assertIn('the files mix BLF, ASC and MF4', self.notes[0])
        self.run_plan(self.config([self.write('blf', volumes[0], 'x0'), self.write('mf4', volumes[2], 'x1')]))
        self.assertIn('file_merge is not set and the files mix BLF and MF4', self.notes[0])

    def test_dates(self):
        """绝对时间：MF4的文件头是UTC，可以不写时区；写了时区时，与文件头记当地时刻的BLF在“每天几点”的条件下结果相同。没有日期的几个文件按先后读并说明。
        参数: 无。返回: None。异常: 断言失败。"""
        rows, hours = self.frames(0, 40), 8
        local, zoned = self.write('blf', rows, 'local'), self.write('mf4', rows, 'zoned')
        content = (self.h.root / 'zoned.mf4').read_bytes()
        (self.h.root / 'zoned.mf4').write_bytes(content.replace((BASE * 10 ** 9).to_bytes(8, 'little'), ((BASE - hours * 3600) * 10 ** 9).to_bytes(8, 'little')))
        found = []
        for item in (local, zoned):
            raw = self.config([item['path']])
            raw['sources'][0]['time'] = dict(time_type='absolute', timezone='+08:00')
            raw['rules'][0]['condition'] = "time_of_day >= '22:13:22' and current > 5"
            found.append(self.run_plan(raw))
        self.assertEqual(found[0][0][0].start_ns, (BASE - hours * 3600 + 2) * 10 ** 9)
        self.assertEqual(found[1], found[0])
        raw = self.config([zoned['path']])
        raw['sources'][0]['time'], raw['rules'][0]['condition'] = dict(time_type='absolute'), 'current > 5'
        rows_of = lambda result: [(row.calculation_id, row.value) for row in result[1] if row.scope == 'session']
        self.assertEqual(rows_of(self.run_plan(raw)), rows_of(found[0]))
        # 两个文件头写着同一个时刻，move_to_follow把后一个平移过去：时差取自MF4文件头，与配置里写了时区的BLF相同。
        found, start = [], (BASE - hours * 3600) * 10 ** 9
        volumes = [rows, self.frames(0, 24, current=60)]
        for index, volume in enumerate(volumes):
            (self.h.root / f'm{index}.mf4').write_bytes(bus_file([(int(second * 10 ** 9), 1, identifier, 0, data) for second, identifier, data in volume], start=start, zone=60 * hours, flags=2))
        for paths, zone in (([self.write('blf', volume, f'm{index}')['path'] for index, volume in enumerate(volumes)], dict(timezone='+08:00')), ([str(self.h.root / f'm{index}.mf4') for index in range(2)], {})):
            raw = self.config(paths, merge='move_to_follow')
            raw['sources'][0]['time'] = dict(time_type='absolute', **zone)
            found.append(self.run_plan(raw))
        self.assertEqual(found[0][0][0].end_ns, start + 7_750_001_000)  # 4.875秒加1微秒接上，再加2.875秒。
        self.assertEqual(found[1], found[0])
        for name, start in (('n0', 0), ('n1', 10)):
            (self.h.root / f'{name}.mf4').write_bytes(bus_file([(int((second + start) * 10 ** 9), 1, identifier, 0, data) for second, identifier, data in rows], start=0))
        self.run_plan(self.config([str(self.h.root / 'n0.mf4'), str(self.h.root / 'n1.mf4')]))
        self.assertIn('some MF4 files have no date', self.notes[0])

    def test_where_in_the_files(self):
        """事件报告用的文件定位：每个文件的首末时刻、文件内时间与日期参照，与手算相同；几组混写、要读完才知道的也一样。参数: 无。返回: None。异常: 断言失败。"""
        names = []
        for k, options in enumerate(({}, dict(mixed=True), dict(unfinished=True))):
            names.append(str(self.h.root / f'w{k}.mf4'))
            (self.h.root / f'w{k}.mf4').write_bytes(bus_file([(index * 10 ** 9 + 7, 1 + index % 2, 256, 0, b'ab') for index in range(5)], start=(BASE + 10 * k) * 10 ** 9, **options))
        plan = resolve_plan_file_merge(AnalysisPlan.from_dict(self.config(names)))
        found, = plan_source_files(plan)
        self.assertTrue(found.located)
        self.assertEqual([(item.first_ns, item.last_ns, item.key_base, item.anchor_ns) for item in found.files],
                         [(start + 7, start + 4 * 10 ** 9 + 7, start, start) for start in ((BASE + 10 * k) * 10 ** 9 for k in range(3))])

    def test_configuration(self):
        """自动认出.mf4与.mdf；别的扩展名要写明来源种类；不适用的选项、fast引擎都报错。参数: 无。返回: None。异常: 断言失败。"""
        rows = self.frames(0, 20)
        item = self.write('mf4', rows, 'a')
        for suffix, source in (('.mdf', {}), ('.dat', dict(source_type='can_mdf'))):
            (self.h.root / f'a{suffix}').write_bytes((self.h.root / 'a.mf4').read_bytes())
            raw = self.config([dict(item, path=str(self.h.root / f'a{suffix}'))])
            raw['sources'][0].update(source)
            self.assertEqual(AnalysisPlan.from_dict(deepcopy(raw)).sources[0].source_type, 'can_mdf')
            self.assertEqual(self.run_plan(raw), self.run_plan(self.config([item])))
        raw['sources'][0].pop('source_type')
        with self.assertRaisesRegex(PlanValidationError, 'ASC, BLF or MF4'):
            AnalysisPlan.from_dict(raw)
        raw['sources'][0].update(source_type='can_mdf', reader=dict(encoding='utf-8'))
        with self.assertRaisesRegex(PlanValidationError, 'reader.*encoding'):
            AnalysisPlan.from_dict(raw)


if __name__ == '__main__':
    unittest.main()
