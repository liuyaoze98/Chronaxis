"""核对原始报文CSV“只交付目标报文”的接线：交付的记录、来源时间范围、帧数与分卷交界的报错同逐条交付全部帧时相同（FIX-CSV-01）。

做法：同一组合成CSV经分析读取器CANTextDecodeRead读两遍——一遍不限定ID（每一帧都交付），一遍给emit_frame_ids
（只交付要用到的报文）——比较目标报文的解码结果、来源最早最晚时间、总帧数；再让第二个文件的开头早于第一个文件的结尾，
比较两种读法报出的错误文字与行号。合成DBC的电压为raw*2+1，预期数值手算。
另核对用不到的坏行：input_check为full时照样报错；auto时不再核对（PERF-ROUND3-01/G4），目标报文照常交付。
"""

from pathlib import Path
import tempfile
import unittest

from chronaxis.core.binding import SignalDefinition
from chronaxis.core.models import TimebaseSpec
from chronaxis.core.types import SignalDType, TimeType
from chronaxis.legacy.records import LegacyCANField
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.raw_can import CANTextError
from chronaxis.sources.raw_csv import CANCSVSpec, CSVTimeSpec
from chronaxis.sources.raw_csv_layout import CANCSVLayout, ColumnMapping
from chronaxis.sources.text_can_decode import CANTextDecodeRead
from chronaxis.sources.text_can_spec import CANTextSpec


class CSVEmitDecodeTests(unittest.TestCase):
    """每例独立的临时目录、DBC与预算。"""

    def setUp(self):
        """建立合成DBC与信号声明。参数: 无。返回: None。异常: 临时目录I/O失败。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        self.dbc = self.root / 'fixture.dbc'
        self.dbc.write_text('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
                            'BO_ 256 Frame: 2 Node\n SG_ Voltage : 0|8@1+ (2,1) [0|511] "V" Node\n'
                            'BO_ 257 Other: 1 Node\n SG_ Other : 0|8@1+ (1,0) [0|255] "" Node\n', encoding='utf-8')
        field = LegacyCANField(0, 'Voltage', 256, False, False)
        self.signal = SignalDefinition('voltage', 'bus', field.key, SignalDType.FLOAT64, 'V', 10**10,
                                       input_unit='V', same_time_policy='last_by_sequence')
        self.count = 0

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def csv(self, body):
        """写一个五列原始CSV（时间、通道、ID、数据、长度）。参数: body为不含表头的文本。返回: CANCSVSpec。异常: I/O或映射错误。"""
        self.count += 1
        path = self.root / f'part{self.count}.csv'
        path.write_text('time,channel,id,data,length\n' + body, encoding='utf-8')
        fields = {name: ColumnMapping(column=index) for index, name in enumerate(
            ('timestamp', 'channel', 'frame_id', 'data', 'payload_length'), 1)}
        fields.update({name: ColumnMapping(fixed=value) for name, value in (
            ('is_rx', True), ('is_extended', False), ('is_fd', False), ('frame_kind', 'data'))})
        return CANCSVSpec(path, CANCSVLayout(fields), CSVTimeSpec(), id_base=16)

    def read(self, inputs, input_check='auto', **options):
        """读完一个来源。参数: inputs为CANCSVSpec的序列；input_check为来源的input_check；options原样交给CANTextDecodeRead。
        返回: (交付的(时间, 序号, 报文ID, 通道, 解码值)列表, 错误文字或None, (最早, 最晚, 帧数, 交付数))。异常: 无。"""
        spec = CANTextSpec('bus', tuple(inputs), self.dbc, 0, TimebaseSpec('clock', TimeType.RELATIVE, 'synthetic'),
                           input_check=input_check)
        reader = CANTextDecodeRead(spec, ResourceBudget(), (self.signal,), integrity=False, trace=False, **options)
        delivered, error = [], None
        try:
            for record in reader:
                delivered.append((record.raw.time_ns, record.sequence, record.raw.frame.arbitration_id, record.raw.frame.channel,
                                  tuple(record.values)))
        except CANTextError as failure:
            error = str(failure)
        facts = (reader.first_ns, reader.last_ns, reader.count, reader.retained_count)
        reader.close()
        return delivered, error, facts

    def test_emit_delivers_only_targets_with_full_source_facts(self):
        """只交付目标报文：交付内容等于全部交付里筛出的目标报文，来源时间范围与帧数按全部行。参数: 无。返回: None。异常: 断言失败。"""
        first = self.csv('0.5,0,101,07,1\n1,0,100,05 00,2\n1.5,1,100,09 00,2\n2,0,101,01,1\n')
        second = self.csv('2,0,101,02,1\n3,0,100,0a 00,2\n4.25,0,101,03,1\n')
        everything, error, facts = self.read([first, second])
        self.assertIsNone(error)
        self.assertEqual(facts, (500_000_000, 4_250_000_000, 7, 7))
        targets, error, narrowed = self.read([first, second], emit_frame_ids=(256,))
        self.assertIsNone(error)
        self.assertEqual(targets, [item for item in everything if item[2] == 256 and item[3] == 0])
        self.assertEqual([(item[0], item[1]) for item in targets], [(1_000_000_000, 1), (3_000_000_000, 5)])
        self.assertEqual(narrowed, (500_000_000, 4_250_000_000, 7, 2))
        self.assertEqual(dict(targets[0][4])[self.signal.field], 11.0)

    def test_boundary_regression_reports_same_error(self):
        """第二个文件的开头早于第一个文件的结尾（都是无关报文）：两种读法报同样的错误与行号。参数: 无。返回: None。异常: 断言失败。"""
        first = self.csv('1,0,100,05 00,2\n5,0,101,01,1\n')
        second = self.csv('4.5,0,101,02,1\n6,0,100,0a 00,2\n')
        everything, expected, _ = self.read([first, second])
        targets, actual, _ = self.read([first, second], emit_frame_ids=(256,))
        self.assertIsNotNone(expected)
        self.assertEqual(actual, expected)
        self.assertIn('part2.csv:2:', actual)
        self.assertEqual([item[0] for item in targets], [1_000_000_000])
        self.assertEqual(len(everything), 2)

    def test_bad_unrelated_row(self):
        """无关报文的坏行：input_check为full时照样报错，文字与交付全部帧时相同；auto（默认）时不再核对用不到的行，
        目标报文照常交付（PERF-ROUND3-01/G4）。参数: 无。返回: None。异常: 断言失败。"""
        source = self.csv('1,0,100,05 00,2\n1.5,0,101,01,1\n2,0,101,zz,1\n3,0,100,06 00,2\n3.5,0,101,01,1\n')
        _, expected, _ = self.read([source])
        targets, actual, _ = self.read([source], emit_frame_ids=(256,), input_check='full')
        self.assertEqual(actual, expected)
        self.assertIn(':4:', actual)
        self.assertEqual(len(targets), 1)
        targets, actual, facts = self.read([source], emit_frame_ids=(256,))
        self.assertIsNone(actual)
        self.assertEqual([(item[0], item[1]) for item in targets], [(1_000_000_000, 0), (3_000_000_000, 3)])
        self.assertEqual(facts, (1_000_000_000, 3_500_000_000, 5, 2))


if __name__ == '__main__':
    unittest.main()
