"""事件报告的文件定位（EVENT-REPORT-01/A1）：各输入文件的时间范围、一个时刻落在哪个文件、文件内时间与钟表时间。

2026-12-18 | [school] liuyaoze。
输入: 测试临时目录里现写的合成报文文件（无日期ASC两卷、带日期ASC三卷、BLF两卷）与一份单信号的小DBC，都不是车辆数据。
    每个文件里报文0x100每秒一帧，行时间是x.5秒；BLF的两卷第一帧分别在1783051200.25、1783051210.25秒（记录时钟）。
输出: 对plan_source_files、locate、in_file_ns、clock_text的断言，以及“实际运行得到的事件时刻换回文件内时间后正是那一帧”的核对。
预期依据: 逐例手算，写在各用例的注释里。
约束: 每个用例各用一个全新的工作目录；不依赖仓库里的数据文件。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import can

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.results.file_spans import AFTER_LAST, BEFORE_FIRST, clock_text, in_file_ns, locate, plan_source_files
from chronaxis.sources.file_merge_auto import resolve_plan_file_merge

SECOND = 1_000_000_000
HALF = SECOND // 2
BLF_FIRST = (1783051200.25, 1783051210.25)
DBC_TEXT = '''VERSION ""
NS_ :
BS_:
BU_: N
BO_ 256 M: 8 N
 SG_ A : 0|8@1+ (1,0) [0|0] "" N
'''


def asc_text(seconds: range, date: str | None = None) -> str:
    """一卷ASC：seconds里每个整数t在t.5秒有一帧0x100，第0字节是t的奇偶。参数: seconds为行时间的整数部分；date为日期行或None。
    返回: 文件内容。异常: 无。"""
    head = ([] if date is None else [f'date {date}']) + ['base hex timestamps absolute']
    return '\n'.join(head + [f'{t}.5 1 100 Rx d 8 0{t % 2} 00 00 00 00 00 00 00' for t in seconds]) + '\n'


def bits_signal() -> list:
    """按字节取第0字节的信号，不带DBC。参数: 无。返回: signals数组。异常: 无。"""
    return [dict(name='a', valid_for='3s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0)))]


class FileSpanTests(unittest.TestCase):
    """文件范围与时刻归属。"""

    def setUp(self):
        """建临时目录并写各份输入。参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        # 无日期两卷：第二卷的行时间接着第一卷（10.5～14.5秒）。
        (self.root / 'u1.asc').write_text(asc_text(range(0, 10)), encoding='ascii')
        (self.root / 'u2.asc').write_text(asc_text(range(10, 15)), encoding='ascii')
        # 带日期三卷：各卷行时间都从0.5秒起。d2比d1晚10秒；d3比d1晚9秒，与d1交叠（分析时间9.5秒处两卷都有帧）。
        (self.root / 'd1.asc').write_text(asc_text(range(0, 10), 'Fri Jul 3 03:59:16.000 pm 2026'), encoding='ascii')
        (self.root / 'd2.asc').write_text(asc_text(range(0, 5), 'Fri Jul 3 03:59:26.000 pm 2026'), encoding='ascii')
        (self.root / 'd3.asc').write_text(asc_text(range(0, 5), 'Fri Jul 3 03:59:25.000 pm 2026'), encoding='ascii')
        for name, first in zip(('a.blf', 'b.blf'), BLF_FIRST):
            with can.BLFWriter(str(self.root / name)) as writer:
                for index in range(10):
                    writer.on_message_received(can.Message(timestamp=first + index, arbitration_id=0x100, is_extended_id=False,
                                                           channel=0, dlc=8, data=bytes((index % 2, 0, 0, 0, 0, 0, 0, 0))))
        (self.root / 's.dbc').write_text(DBC_TEXT, encoding='ascii')
        (self.root / 'table.csv').write_text('time,a\n0,0\n1,1\n', encoding='ascii')
        self._runs = 0

    def plan(self, sources: list, signals: list | None = None) -> AnalysisPlan:
        """编译配置并像运行开始时那样定下各文件的时间偏移。参数: sources、signals。返回: AnalysisPlan。异常: 配置错误。"""
        content = dict(config_version=4, dataset=dict(name='files'), sources=sources, signals=signals or bits_signal(),
                       rules=[dict(name='on', rule_type='rising_edge', condition='a == 1')])
        return resolve_plan_file_merge(AnalysisPlan.from_dict(content, base_dir=self.root))

    def spans(self, paths: list, **source) -> tuple:
        """取一个ASC／BLF来源的文件范围。参数: paths为文件名；source为来源的其他设置。返回: FileSpan tuple。异常: 断言。"""
        found = plan_source_files(self.plan([dict(paths=paths, **source)]))
        self.assertEqual((len(found), found[0].located, found[0].reason), (1, True, ''))
        return found[0].files

    def test_ranges_of_undated_dated_and_blf_files(self):
        """三种文件各自的时间范围、文件内时间的差与日期参照。"""
        first, second = self.spans(['u1.asc', 'u2.asc'])
        # 无日期：分析时间就是行时间，差为0，没有日期参照。
        self.assertEqual((first.name, first.first_ns, first.last_ns, first.key_base, first.anchor_ns),
                         ('u1.asc', HALF, 9 * SECOND + HALF, 0, None))
        self.assertEqual((second.first_ns, second.last_ns, second.key_base), (10 * SECOND + HALF, 14 * SECOND + HALF, 0))
        first, second = self.spans(['d1.asc', 'd2.asc'])
        # 带日期：第二卷比第一卷晚10秒，它的行时间加10秒才是分析时间。
        self.assertEqual((first.first_ns, first.last_ns, first.key_base), (HALF, 9 * SECOND + HALF, 0))
        self.assertEqual((second.first_ns, second.last_ns, second.key_base), (10 * SECOND + HALF, 14 * SECOND + HALF, 10 * SECOND))
        self.assertEqual(second.anchor_ns - first.anchor_ns, 10 * SECOND)
        first, second = self.spans(['a.blf', 'b.blf'])
        # BLF：分析时间是记录时钟；文件内时间从文件头的开始时刻（这里就是第一帧）算起。
        base = round(BLF_FIRST[0] * 1000) * 1_000_000
        self.assertEqual((first.first_ns, first.last_ns, first.key_base), (base, base + 9 * SECOND, base))
        self.assertEqual((second.first_ns, second.key_base), (base + 10 * SECOND, base + 10 * SECOND))
        self.assertEqual(Path(first.path), self.root / 'a.blf')

    def test_a_moment_inside_in_a_gap_before_and_after(self):
        """时刻在文件范围内、落在两卷之间的空档、早于第一帧、晚于最后一帧。"""
        files = self.spans(['u1.asc', 'u2.asc'])
        self.assertEqual(locate(files, 3 * SECOND), ((files[0],), ''))
        # 边界：正好是第一帧、最后一帧的时刻也算在文件里。
        self.assertEqual(locate(files, 10 * SECOND + HALF), ((files[1],), ''))
        self.assertEqual(locate(files, 9 * SECOND + HALF), ((files[0],), ''))
        # 9.5秒到10.5秒之间没有帧：归到前一卷并标明。
        self.assertEqual(locate(files, 10 * SECOND), ((files[0],), AFTER_LAST))
        self.assertEqual(locate(files, 20 * SECOND), ((files[1],), AFTER_LAST))
        self.assertEqual(locate(files, 0), ((files[0],), BEFORE_FIRST))
        self.assertEqual(locate((), 0), ((), ''))
        # 文件内时间：无日期ASC就是分析时间本身；没有日期，不写钟表时间。
        self.assertEqual((in_file_ns(files[1], 12 * SECOND), clock_text(files[1], 12 * SECOND)), (12 * SECOND, None))

    def test_a_moment_in_the_overlap_of_two_files_lists_both(self):
        """两卷时间交叠：落在交叠里的时刻两卷都列出，各有各的文件内时间与钟表时间。"""
        files = self.spans(['d1.asc', 'd3.asc'], file_merge='merge_by_time')
        # d3的分析时间是9.5～13.5秒；9.5秒处d1的最后一帧与d3的第一帧重合。
        self.assertEqual((files[1].first_ns, files[1].key_base), (9 * SECOND + HALF, 9 * SECOND))
        where, note = locate(files, 9 * SECOND + HALF)
        self.assertEqual((where, note), (files, ''))
        self.assertEqual([in_file_ns(item, 9 * SECOND + HALF) for item in where], [9 * SECOND + HALF, HALF])
        # 两卷的日期参照加各自的文件内时间，是同一个钟表时刻：15:59:16加9.5秒。
        self.assertEqual({clock_text(item, 9 * SECOND + HALF) for item in where}, {'2026-07-03 15:59:25.500'})

    def test_move_to_follow_keeps_the_time_shown_in_the_file(self):
        """move_to_follow把后一卷往后挪：所在文件按挪动后的时间判断，文件内时间仍是文件自己的时间。"""
        files = self.spans(['d1.asc', 'd3.asc'], file_merge='move_to_follow')
        # d3第一帧原在9.5秒，挪到d1最后一帧（9.5秒）之后1微秒。
        self.assertEqual(files[1].first_ns, 9 * SECOND + HALF + 1000)
        moment = files[1].first_ns + 2 * SECOND
        where, note = locate(files, moment)
        self.assertEqual((where, note), ((files[1],), ''))
        # 这一帧在d3里的行时间是2.5秒。
        self.assertEqual(in_file_ns(files[1], moment), 2 * SECOND + HALF)

    def test_several_sources_and_sources_without_file_location(self):
        """多个来源时文件名带来源名；信号CSV与内存来源不做文件定位，只列路径并写明原因。"""
        rows = [dict(time='0s', values=dict(m=0)), dict(time='1s', values=dict(m=1))]
        plan = self.plan(
            [dict(name='bus', paths=['u1.asc'], file_merge='strict_validation'),
             dict(name='table', source_type='signal_csv', path='table.csv', time_column='time', time=dict(unit='s')),
             dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='s'), rows=rows)],
            [dict(name='a', source='bus', valid_for='3s', field=dict(channel=1, frame_id='0x100', bits=dict(byte=0))),
             dict(name='b', source='table', field='a', unit='1', valid_for='3s'),
             dict(name='m', source='mem', field='m', dtype='int64', unit='1', valid_for='3s')])
        bus, table, memory = plan_source_files(plan)
        self.assertEqual((bus.source, bus.located, [item.name for item in bus.files]), ('bus', True, ['bus:u1.asc']))
        self.assertEqual((table.located, table.reason, [item.name for item in table.files]),
                         (False, 'not available for this source type', ['table.csv']))
        self.assertEqual((table.files[0].first_ns, table.files[0].key_base), (None, None))
        self.assertEqual((memory.located, memory.files), (False, ()))

    def run_events(self, plan: AnalysisPlan) -> list:
        """实际运行并取事件时刻。参数: plan。返回: 排序后的开始时刻列表。异常: 运行错误。"""
        self._runs += 1
        result = AnalysisRunner().run(plan, work_dir=self.root / f'work-{self._runs}')
        with result:
            return sorted(row.start_ns for row in result.iter_events())

    def test_event_times_map_back_to_the_frames_in_the_files(self):
        """实际运行的事件时刻换回文件内时间，正是文件里那一帧的时间（ASC、BLF通用入口、旧式BLF入口、带偏移）。"""
        # 规则a == 1在第0字节由0变1时触发：每卷里行时间整数部分为奇数的帧，即1.5、3.5…秒的那几帧。
        plan = self.plan([dict(paths=['d1.asc', 'd2.asc'])])
        files = plan_source_files(plan)[0].files
        found = [(locate(files, moment)[0][0].name, in_file_ns(locate(files, moment)[0][0], moment)) for moment in self.run_events(plan)]
        self.assertEqual(found, [('d1.asc', t * SECOND + HALF) for t in (1, 3, 5, 7, 9)] + [('d2.asc', t * SECOND + HALF) for t in (1, 3)])
        # BLF里第index帧在文件开始后index秒，第0字节是index的奇偶：触发在每卷的第1、3、5、7、9秒。
        expected = [(name, index * SECOND) for name in ('a.blf', 'b.blf') for index in (1, 3, 5, 7, 9)]
        dbc_signal = [dict(name='a', field=dict(frame_id=256, signal='A'), valid_for='3s')]
        for label, source, signals in (
                ('bits through the general reader', dict(paths=['a.blf', 'b.blf']), None),
                ('DBC through the BLF-only reader', dict(paths=['a.blf', 'b.blf'], dbc_by_channel={'1': 's.dbc'}), dbc_signal),
                ('BLF-only reader with a source offset', dict(paths=['a.blf', 'b.blf'], dbc_by_channel={'1': 's.dbc'},
                                                              time=dict(offset='5s')), dbc_signal)):
            with self.subTest(label=label):
                plan = self.plan([source], signals)
                files = plan_source_files(plan)[0].files
                moments = self.run_events(plan)
                found = [(locate(files, moment)[0][0].name, in_file_ns(locate(files, moment)[0][0], moment)) for moment in moments]
                self.assertEqual(found, expected)
                self.assertTrue(all(locate(files, moment)[1] == '' for moment in moments))
        self.assertEqual(self.plan([dict(paths=['a.blf', 'b.blf'], dbc_by_channel={'1': 's.dbc'})], dbc_signal).sources[0].source_type,
                         'can_blf')


if __name__ == '__main__':
    unittest.main()
