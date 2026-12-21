"""验证原始报文CSV的整段解码（PERF-ROUND3-01/G4）与逐条解码给出相同的结果，报错文字相同。

要核对的情况（经公共入口运行，同一份配置分别整段解码和逐条解码）:
    多种报文上的信号：整数信号与小数信号、大端与小端、有符号、扩展帧上的信号；
    多路复用报文里的信号（不能整批取值，段内逐帧调用cantools）；
    目标ID的远程帧（整批读不通，逐条交出，夹在两段之间）、同一ID出现在另一个通道上、数据比DBC短的帧（partial政策）；
    一个文件与两个文件；不写时间范围（读取器只交出目标报文，来源的首末时间按整个文件）与写了dataset.domain（读取器按ID跳行）；
    出错的输入：数据长度与DBC不符（strict政策）、目标帧时间回退、后一个文件开头早于前一个文件结尾（写与不写时间范围）
    ——两种读法报出的文字相同。
真值来源: 逐条解码是原有做法（每帧调用cantools，逐条建记录），由test_text_can_decode、test_csv_emit_decode等模块按手写预期核对；
    这里核对两种读法的全部结果行与事件行相同；信号取值本身与cantools的逐值对照在test_dbc_columns。
另核对: 确实发生过整段解码；关掉开关后一次也不发生。
    用不到的报文的坏行：input_check为auto（默认）时不再核对，结果与没有坏行时相同；为full时照旧报错。
"""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.sources import text_can_decode
from chronaxis.sources.text_can_decode import CANTextDecodeRead

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 PowerFrame: 2 Node\n'
       ' SG_ Voltage : 0|8@1+ (0.5,0) [0|127.5] "V" Node\n'
       ' SG_ Current : 8|8@1+ (1,-100) [-100|155] "A" Node\n'
       'BO_ 512 StateFrame: 8 Node\n'
       ' SG_ Level : 0|12@1- (0.25,0) [-512|511.75] "m" Node\n'
       ' SG_ Mode : 12|4@1+ (1,0) [0|15] "" Node\n'
       ' SG_ Counter : 23|16@0+ (1,0) [0|65535] "" Node\n'
       'BO_ 768 MuxFrame: 8 Node\n'
       ' SG_ Selector M : 0|8@1+ (1,0) [0|0] "" Node\n'
       ' SG_ First m0 : 8|8@1+ (1,0) [0|0] "" Node\n'
       ' SG_ Second m1 : 8|16@1+ (0.1,0) [0|0] "" Node\n'
       'BO_ 2147484160 WideFrame: 8 Node\n'
       ' SG_ Heat : 0|16@1- (0.1,-40) [0|0] "degC" Node\n')
HEAD = 'time,channel,id,ext,kind,length,data'


def row(moment_ms: int, identifier: int, data: bytes, *, channel: int = 1, extended: bool = False, kind: str = 'data',
        length: 'int | None' = None) -> str:
    """拼一行报文。

    参数: moment_ms为毫秒时间；identifier为报文ID；data为数据字节；channel为从1起的通道；extended为是否扩展帧；
        kind为data或remote；length为长度列的值，即DLC（None时取数据的字节数）。
    返回: 不带换行的一行文字。
    异常: 无。
    """
    return (f'{moment_ms // 1000}.{moment_ms % 1000:03d},{channel},0x{identifier:x},{"ext" if extended else "std"},{kind},'
            f'{len(data) if length is None else length},{" ".join(f"{value:02X}" for value in data)}')


class CSVBlockDecodeTests(unittest.TestCase):
    """整段解码与逐条解码：结果行、事件行、报错文字相同。"""

    def setUp(self):
        """建立临时目录与DBC。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = tempfile.TemporaryDirectory(prefix='csv-block-decode-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = self.root / 'signals.dbc'
        self.dbc.write_text(DBC, encoding='utf-8')
        self.count = 0

    def write(self, rows: list) -> str:
        """写一个CSV文件。参数: rows为不含表头的行。返回: 路径文本。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'log-{self.count}.csv'
        path.write_text('\n'.join([HEAD, *rows]) + '\n', encoding='utf-8')
        return str(path)

    def rows(self, count: int, *, start_ms: int = 1000) -> list:
        """一批行，每毫秒一行：四种目标报文，夹着远程帧、另一个通道上的同ID帧和无关报文。

        参数: count为行数；start_ms为第一行的毫秒时间。
        返回: 行的列表，时间逐行加1毫秒。
        异常: 无。
        """
        lines = []
        for index in range(count):
            moment, kind = start_ms + index, index % 10
            if kind in (0, 5):
                lines.append(row(moment, 256, bytes(((index * 7) % 256, (index * 13) % 256))))
            elif kind == 1:
                lines.append(row(moment, 512, bytes(((index * 3) % 256, (index * 5) % 256, (index >> 8) % 256, index % 256, 0, 0, 0, 0))))
            elif kind == 2:
                lines.append(row(moment, 768, bytes(((index // 10) % 2, index % 256, (index * 3) % 256, 0, 0, 0, 0, 0))))
            elif kind == 3:
                lines.append(row(moment, 0x200, bytes(((index * 11) % 256, (index * 17) % 256, 0, 0, 0, 0, 0, 0)), extended=True))
            elif kind == 4 and index % 200 == 4:
                lines.append(row(moment, 256, b'', kind='remote', length=2))
            elif kind == 6:
                # 同一个ID在另一个通道上：不属于这个来源的通道，不参与。
                lines.append(row(moment, 256, b'\xFF\xFF', channel=2))
            else:
                lines.append(row(moment, 0x700 + kind, bytes(8)))
        return lines

    def config(self, files: list, *, policy: 'str | None' = None, domain: 'dict | None' = None, check: 'str | None' = None) -> dict:
        """拼一份配置：七个信号、积分与样本统计、一条规则。

        参数: files为CSV路径；policy为reader.decode_policy或None；domain为dataset.domain或None；
            check为reader.input_check或None。
        返回: 配置字典。
        异常: 无。
        """
        reader = dict(time_format='numeric', channel_origin=1, layout=dict(fields=dict(
            timestamp='time', frame_id='id', channel='channel', is_rx=dict(fixed=True),
            is_extended=dict(column='ext', value_map={'std': False, 'ext': True}), is_fd=dict(fixed=False),
            frame_kind=dict(column='kind', value_map={'data': 'data', 'remote': 'remote'}), dlc_code='length', data='data')))
        if policy is not None:
            reader['decode_policy'] = policy
        if check is not None:
            reader['input_check'] = check
        source = dict(name='bus', paths=files, dbc_by_channel={'1': str(self.dbc)}, source_type='raw_can_csv',
                      time=dict(time_type='relative', unit='s'), reader=reader)
        names = (('voltage', '0x100', 'Voltage', False), ('current', '0x100', 'Current', False), ('level', '0x200', 'Level', False),
                 ('mode', '0x200', 'Mode', False), ('counter', '0x200', 'Counter', False), ('second', '0x300', 'Second', False),
                 ('heat', '0x200', 'Heat', True))
        signals = [dict(name=name, same_time_policy='last_by_sequence', valid_for='1s',
                        field=dict(frame_id=frame, signal=signal, is_extended=extended)) for name, frame, signal, extended in names]
        calculations = [dict(name='energy', operation='integral', expr='voltage * current'),
                        dict(name='level_min', operation='sample_minimum', expr='level'),
                        dict(name='heat_max', operation='sample_maximum', expr='heat'),
                        dict(name='counter_count', operation='sample_count', expr='counter'),
                        dict(name='second_max', operation='sample_maximum', expr='second'),
                        dict(name='mode_time', operation='duration', expr='mode == 3')]
        rules = [dict(name='high', rule_type='condition_duration', condition='current > 20', duration_comparison='>=', minimum_duration='0s')]
        dataset = dict(name='csv_block_decode')
        if domain is not None:
            dataset['domain'] = domain
        return dict(config_version=4, dataset=dataset, sources=[source], signals=signals, calculations=calculations, rules=rules)

    def run_plan(self, raw: dict, *, blocks: bool) -> tuple:
        """运行一次。

        参数: raw为配置；blocks为是否整段解码。
        返回: (事件行tuple, 结果行tuple, 报错文字或None, 整段解码得到的列块数)。
        异常: 无（运行错误作为结果返回）。
        """
        made = [0]
        original = CANTextDecodeRead.block_columns

        def counted(reader, raw_sequence):
            """计数后照常解码。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            chunk = original(reader, raw_sequence)
            made[0] += chunk is not None
            return chunk

        events = rows = error = None
        with patch.object(text_can_decode, 'BLOCK_DECODE', blocks), patch.object(CANTextDecodeRead, 'block_columns', counted):
            try:
                self.count += 1
                with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=self.root / f'work-{self.count}') as result:
                    events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
            except Exception as caught:  # noqa: BLE001 - 两种读法的错误要逐字比较
                error = str(caught)
        return events, rows, error, made[0]

    def compare(self, raw: dict) -> tuple:
        """两种读法相同。参数: raw为配置。返回: 逐条解码的结果。异常: 断言失败。"""
        seen = self.run_plan(raw, blocks=True)
        kept = self.run_plan(raw, blocks=False)
        self.assertEqual(kept[3], 0)
        self.assertEqual(seen[:3], kept[:3])
        if kept[2] is None:
            self.assertGreater(seen[3], 0)
        return kept

    def test_matches_record_decode(self):
        """一个与两个文件、写与不写时间范围：结果行与事件行相同，确实发生过整段解码。"""
        files = [self.write(self.rows(12000)), self.write(self.rows(9000, start_ms=13000))]
        for paths in (files[:1], files):
            for domain in (None, dict(start='3s', end='11s')):
                with self.subTest(files=len(paths), domain=domain):
                    kept = self.compare(self.config(paths, domain=domain))
                    self.assertIsNone(kept[2])
                    self.assertGreater(len(kept[0]), 0)
                    self.assertEqual(len(kept[1]), 6)
                    self.assertTrue(all(item.value is not None for item in kept[1]))

    def test_partial_policy_short_frames(self):
        """partial政策下数据比DBC短的帧：落在数据之外的信号这一帧没有值；段内逐帧调用cantools，结果相同。"""
        lines = self.rows(12000)
        for index in range(6001, 12000, 500):
            # 把一些0x200标准帧截成1个字节：Level只有低8位在数据里，Mode、Counter都在数据之外。
            lines[index] = row(1000 + index, 512, b'\x10')
        kept = self.compare(self.config([self.write(lines)], policy='partial'))
        self.assertIsNone(kept[2])

    def test_errors_match(self):
        """数据长度与DBC不符（strict政策）、目标帧时间回退：两种读法报出的文字相同。"""
        cases = {}
        lines = self.rows(12000)
        lines[9000] = row(10000, 256, b'\x01')
        cases['length'] = lines
        lines = self.rows(12000)
        lines[9000] = row(2000, 256, b'\x01\x02')
        cases['time-backwards'] = lines
        for name, content in cases.items():
            with self.subTest(case=name):
                kept = self.compare(self.config([self.write(content)], policy='strict'))
                self.assertIsNotNone(kept[2])
                self.assertIn(':9002:', kept[2])

    def test_overlapping_files_error(self):
        """两个文件按先后读（原始报文CSV只有这一种接法）、后一个开头早于前一个结尾：报出的文字相同。"""
        files = [self.write(self.rows(8000)), self.write(self.rows(8000, start_ms=5000))]
        # 不写时间范围时由读取器按整个文件的首末时间核对交界；写了时间范围时按交出的目标帧核对。
        for domain in (None, dict(start='3s', end='11s')):
            with self.subTest(domain=domain):
                kept = self.compare(self.config(files, domain=domain))
                self.assertIsNotNone(kept[2])
                self.assertIn('log-2.csv:2:', kept[2])

    def test_bad_unused_rows(self):
        """用不到的报文的坏行：input_check为auto时不再核对，结果与没有坏行时相同；为full时照旧报错（带行号）。"""
        clean = self.rows(12000)
        spoiled = list(clean)
        # 第7008行（下标7007）是无关报文0x707：数据写坏；第7018行的时间写坏。
        self.assertIn('0x707', spoiled[7007])
        spoiled[7007] = spoiled[7007].replace('00 00 00', 'GG 00 00', 1)
        spoiled[7017] = spoiled[7017].replace('8.017', '8.0x7', 1)
        self.assertNotEqual(spoiled[7017], clean[7017])
        expected = self.run_plan(self.config([self.write(clean)]), blocks=True)
        self.assertIsNone(expected[2])
        path = self.write(spoiled)
        actual = self.run_plan(self.config([path]), blocks=True)
        self.assertEqual(actual[:3], expected[:3])
        for blocks in (True, False):
            checked = self.run_plan(self.config([path], check='full'), blocks=blocks)
            self.assertIsNotNone(checked[2])
            self.assertIn(':7009:', checked[2])


if __name__ == '__main__':
    unittest.main()
