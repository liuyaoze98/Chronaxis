"""验证BLF文件头作为不带时区的记录时钟：absolute须声明时区，文件头无效时拒绝，start可替代日期。

BLF没有公开规范；python-can按UTC数值换算文件头，得到的秒数就是记录时钟。合成文件由python-can
写出（文件头为首帧时刻），同一当地时刻再写一份ASC日期行，核对两者在相同时区声明下得到同一UTC。
另核对配置层：时区必填、逐文件start与offset拆分、reader.trigger_block_time传递。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis.planning.checks import PlanValidationError
from chronaxis.planning.plan import AnalysisPlan
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.raw_can import CANTextError
from configuration_fixtures import current_fixture

# 2026-10-23 14:05:40.123作为不带时区的当地时间，按UTC数值换算的秒数。
WALL = 1792764340.123
WALL_NS = 1792764340123000000
HOUR = 3600 * 10**9


class BLFCalendarTimeTests(unittest.TestCase):
    """读取层：日期参照、时区、无效文件头与start。"""

    def setUp(self):
        """建立临时目录与预算。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='blf-calendar-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.budget = ResourceBudget()

    def blf(self, name: str, seconds) -> Path:
        """用python-can写BLF。参数: 文件名与各帧时间秒（记录时钟数值）。返回: Path。异常: 写库错误。"""
        import can
        path = self.root / name
        writer = can.BLFWriter(path)
        try:
            for value in seconds:
                writer.on_message_received(can.Message(timestamp=value, arbitration_id=256, is_extended_id=False,
                                                       channel=0, data=bytes((1, 5))))
        finally:
            writer.stop()
        return path

    def read(self, spec: BLFSpec) -> list:
        """完整读取并保留导出时钟。参数: BLFSpec。返回: RawCANRecord列表。异常: 读取错误原样抛出。"""
        reader = BLFRead(spec, self.budget, retain_source_time=True)
        try:
            rows = list(reader)
        finally:
            reader.close()
        self.assertEqual(self.budget.ram_bytes, 0)
        return rows

    def test_header_is_recorded_clock_and_timezone_gives_utc(self):
        """文件头为毫秒精确的日期参照；声明+08:00后分析时间早8小时。参数: 无。返回: None。异常: 断言失败。"""
        path = self.blf('dated.blf', (WALL + 0.5, WALL + 1.25))
        relative = self.read(BLFSpec(path))
        absolute = self.read(BLFSpec(path, timezone_offset_minutes=480))
        anchor = WALL_NS + 500_000_000
        self.assertEqual({row.clock_anchor_ns for row in relative}, {anchor})
        self.assertEqual([row.source_time_ns - anchor for row in relative], [0, 750_000_000])
        self.assertEqual([a.time_ns for a in absolute], [r.time_ns - 8 * HOUR for r in relative])
        self.assertEqual([a.source_time_ns for a in absolute], [r.source_time_ns for r in relative])

    def test_same_wall_clock_in_asc_and_blf_gives_same_utc(self):
        """同一当地时刻写成ASC日期行与BLF文件头，在同一时区声明下UTC一致。参数: 无。返回: None。异常: 断言失败。"""
        blf = self.read(BLFSpec(self.blf('same.blf', (WALL,)), timezone_offset_minutes=480))
        asc = self.root / 'same.asc'
        asc.write_text('date Fri Oct 23 02:05:40.123 pm 2026\nbase hex timestamps absolute\n0.000000 1 100 Rx d 2 01 05\n',
                       encoding='utf-8')
        with ASCRead(ASCSpec(asc, time_reference='epoch', timezone_offset_minutes=480), self.budget,
                     retain_source_time=True) as reader:
            row, = reader
        self.assertEqual(row.time_ns, WALL_NS - 8 * HOUR)
        self.assertLess(abs(blf[0].time_ns - row.time_ns), 1000)
        self.assertEqual((blf[0].source_time_ns, blf[0].clock_anchor_ns), (row.source_time_ns, row.clock_anchor_ns))

    def test_invalid_header_and_start_override(self):
        """1990年前的时间使文件头无效：relative可读，absolute报错，写start后按start定日期。参数: 无。返回: None。异常: 断言失败。"""
        # python-can写无效文件头时以首帧为对象零点，读回的时间从0开始。
        path = self.blf('undated.blf', (0.5, 1.25))
        rows = self.read(BLFSpec(path, offset_ns=100 * 10**9, file_offset_ns=100 * 10**9))
        self.assertEqual([(r.time_ns, r.source_time_ns, r.clock_anchor_ns) for r in rows],
                         [(100_000_000_000, 100_000_000_000, None), (100_750_000_000, 100_750_000_000, None)])
        with self.assertRaisesRegex(CANTextError, 'start'):
            self.read(BLFSpec(path, timezone_offset_minutes=480))
        rows = self.read(BLFSpec(path, timezone_offset_minutes=480, start_ns=WALL_NS))
        self.assertEqual([r.source_time_ns for r in rows], [WALL_NS, WALL_NS + 750_000_000])
        self.assertEqual(rows[0].time_ns, WALL_NS - 8 * HOUR)
        self.assertEqual(rows[0].clock_anchor_ns, WALL_NS)

    def test_start_replaces_wrong_header_without_changing_relative_time(self):
        """文件头写错时start只改记录时钟与absolute时间。参数: 无。返回: None。异常: 断言失败。"""
        path = self.blf('wrong.blf', (WALL - 12 * 3600, WALL - 12 * 3600 + 1))
        before = self.read(BLFSpec(path))
        after = self.read(BLFSpec(path, start_ns=WALL_NS))
        self.assertEqual([r.time_ns for r in after], [r.time_ns for r in before])
        self.assertEqual([r.source_time_ns for r in after], [WALL_NS, WALL_NS + 10**9])

    def test_spec_validation(self):
        """新增字段的静态检查。参数: 无。返回: None。异常: 断言失败。"""
        path = self.root / 'x.blf'
        for options in ({'timezone_offset_minutes': 1440}, {'start_ns': 1.0}, {'file_offset_ns': True}):
            with self.subTest(options=options), self.assertRaises((TypeError, ValueError)):
                BLFSpec(path, **options)


class BLFCalendarPlanningTests(unittest.TestCase):
    """配置层：时区必填、start与逐文件偏移、触发块选项。"""

    def setUp(self):
        """建立含DBC的临时目录。参数: 无。返回: None。异常: 写入失败。"""
        self.temporary = TemporaryDirectory(prefix='blf-calendar-plan-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'net.dbc').write_text('VERSION ""\nNS_ :\nBS_:\nBU_: Node\nBO_ 256 Frame: 2 Node\n'
                                           ' SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n', encoding='utf-8')

    def config(self, paths, time=None, **extra) -> dict:
        """组装单来源配置。参数: paths值、可选time对象及来源附加字段。返回: dict。异常: 无。"""
        source = dict(paths=paths, dbc_by_channel={'1': str(self.root / 'net.dbc')}, **extra)
        if time is not None:
            source['time'] = time
        return {'config_version': 4, 'dataset': {'name': 'blf'}, 'sources': [source],
                'signals': [{'name': 'v', 'field': {'frame_id': 256, 'signal': 'Voltage'}, 'dtype': 'float64', 'valid_for': '10s'}],
                'calculations': [{'name': 'area', 'operation': 'integral', 'expr': 'v'}]}

    def plan(self, raw: dict) -> AnalysisPlan:
        """静态建计划。参数: 原配置。返回: AnalysisPlan。异常: PlanValidationError。"""
        return AnalysisPlan.from_dict(current_fixture(raw), base_dir=self.root)

    def test_absolute_blf_requires_timezone(self):
        """纯BLF与混合来源在absolute时都必须写时区。参数: 无。返回: None。异常: 断言失败。"""
        for paths in ('a.blf', ['a.asc', 'b.blf']):
            with self.subTest(paths=paths), self.assertRaises(PlanValidationError) as caught:
                self.plan(self.config(paths, {'time_type': 'absolute'}))
            self.assertEqual((caught.exception.path, caught.exception.code), ('$.sources[0].time.timezone', 'missing_field'))
        plan = self.plan(self.config('a.blf', {'time_type': 'absolute', 'timezone': '+08:00'}))
        self.assertEqual(plan.sources[0].config.timezone_offset_minutes, 480)
        mixed = self.plan(self.config(['a.asc', 'b.blf'], {'time_type': 'absolute', 'timezone': '+08:00'}))
        self.assertEqual([item.timezone_offset_minutes for item in mixed.sources[0].config.inputs], [480, 480])

    def test_per_file_start_and_offsets(self):
        """文件项start与offset分别进入读取规格；来源偏移不计入逐文件偏移。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.config(['a.asc', {'path': 'b.blf', 'offset': '100s', 'start': '2026-10-23 14:05:40.123'}],
                          {'offset': '5s'}, reader={'trigger_block_time': 'block'})
        first, second = self.plan(raw).sources[0].config.inputs
        self.assertEqual((first.offset_ns, first.file_offset_ns, first.start_ns, first.trigger_block_time),
                         (5 * 10**9, 0, None, 'block'))
        self.assertEqual((second.offset_ns, second.file_offset_ns, second.start_ns), (105 * 10**9, 100 * 10**9, WALL_NS))
        # 只有BLF也会因start改走连续来源路径，而不是固定profile的can_blf。
        only = self.plan(self.config([{'path': 'b.blf', 'start': '2026-10-23T14:05:40.123'}]))
        self.assertEqual(only.sources[0].source_type, 'asc_or_blf')

    def test_invalid_start_declarations(self):
        """start格式、适用来源与直接书写starts都在配置阶段报错。参数: 无。返回: None。异常: 断言失败。"""
        bad = (self.config([{'path': 'b.blf', 'start': '2026-10-23 14:05:40+08:00'}]),
               self.config([{'path': 'b.blf', 'start': '2026-02-30 00:00:00'}]),
               self.config(['b.blf'], starts=['2026-10-23 14:05:40']),
               self.config([{'path': 'b.blf', 'start': '2026-10-23 14:05:40'}], source_type='can_blf'))
        for raw in bad:
            with self.subTest(raw=raw['sources'][0]), self.assertRaises(PlanValidationError):
                self.plan(raw)


if __name__ == '__main__':
    unittest.main()
