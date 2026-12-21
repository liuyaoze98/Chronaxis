"""验证逐消息计算按列处理（PERF-ROUND3-01）与逐条交付的结果逐行相同。

要核对的情况: 两份文件的连续记录（ASC与BLF），按先后读与按时间排，读取进程上限1与2，reference与numpy两个后端；
    计算项包括：全部报文累计、按电流正负分桶的两项、带时间范围的累计、用where取舍输入的累计、另一种报文上的累计。
    数据里有正负电流、电流为零、只带一个字节的短帧（解码不出电流）、无关报文和远程帧。
真值来源: 逐条交付路径（CHRONAXIS_MESSAGE_COLUMNS=0）的结果由test_run_message_calculations、
    test_current_message_calculation按手算值核对；这里核对两条路径的完整结果行相同，其中一项另按手算值核对，
    并用调用次数确认按列路径确实被使用、关闭开关时确实没有使用。
另核对: 要逐条贡献明细或开诊断时仍走逐条交付；累计器的按行入口与逐条入口对顺序错误报同样的文字。
"""
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.execution import record_source_cursor
from chronaxis.execution.current_message_calculation import CurrentMessageCalculation
from chronaxis.legacy.updates import LegacyUpdateOrder

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 Pack: 3 Node\n SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node\n SG_ Current : 8|16@1- (0.5,0) [-16384|16383.5] "A" Node\n'
       'BO_ 512 Other: 1 Node\n SG_ Level : 0|8@1+ (1,0) [0|255] "1" Node\n')


def pack(voltage: int, current: int) -> bytes:
    """一帧Pack报文的载荷。参数: voltage为电压原始值；current为电流原始值（有符号16位）。返回: 3字节。异常: 无。"""
    return bytes((voltage,)) + current.to_bytes(2, 'little', signed=True)


class MessageColumnsTests(unittest.TestCase):
    """按列处理与逐条交付逐行相同，且各自确实被使用。"""

    def setUp(self):
        """建立临时目录和DBC。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='message-columns-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = self.root / 'pack.dbc'
        self.dbc.write_text(DBC, encoding='utf-8')
        self.count = 0

    def source_file(self, kind: str, rows: tuple):
        """写一份输入文件。

        参数:
            kind: asc或blf。
            rows: (秒, 报文ID, 载荷字节, 是否远程帧)的元组。
        返回: 公开paths项。
        异常: 写文件失败。
        """
        self.count += 1
        path = self.root / f'part-{self.count}.{kind}'
        if kind == 'asc':
            lines = []
            for second, identifier, data, remote in rows:
                body = 'r' if remote else f'd {len(data)} ' + ' '.join(f'{byte:02X}' for byte in data)
                lines.append(f'{second:.6f} 1 {identifier:X} Rx {body}\n')
            path.write_text('base hex timestamps absolute\n' + ''.join(lines), encoding='utf-8')
            return str(path)
        import can
        writer = can.BLFWriter(path)
        try:
            for second, identifier, data, remote in rows:
                writer.on_message_received(can.Message(timestamp=1700000000. + second, arbitration_id=identifier,
                                                       is_extended_id=False, channel=0, data=data, is_remote_frame=remote,
                                                       dlc=len(data)))
        finally:
            writer.stop()
        return dict(path=str(path), offset='-1700000000s')

    def files(self, kind: str) -> list:
        """两份首尾相接的文件：正负电流、零电流、短帧、无关报文和远程帧都有。参数: kind为asc或blf。返回: paths项列表。异常: 写文件失败。"""
        first = ((0.0, 256, pack(100, 20), False), (0.1, 256, pack(100, -30), False), (0.2, 512, b'\x07', False),
                 (0.3, 256, pack(110, 0), False), (0.4, 256, b'\x64', False), (0.5, 256, pack(120, 8), False),
                 (0.6, 256, b'', True), (0.7, 512, b'\x09', False))
        second = ((1.0, 256, pack(90, -4), False), (1.1, 256, pack(90, 60), False), (1.2, 512, b'\x01', False),
                  (1.3, 256, pack(95, -2), False))
        return [self.source_file(kind, first), self.source_file(kind, second)]

    def config(self, paths: list, *, merge: str, processes: int, backend: str, extra: dict | None = None) -> dict:
        """公开配置：六项逐消息计算。

        参数:
            paths: 输入文件。
            merge: file_merge取值。
            processes: 读取进程上限。
            backend: 计算后端。
            extra: 合并进配置顶层的其他内容。
        返回: 配置字典。
        异常: 无。
        """
        period = dict(period=dict(value=0.1, unit='s'))
        pack_message = dict(frame_id='0x100')
        calculations = [
            dict(name='energy', update_message=pack_message, parameters=period, expr='current * voltage * period', unit='J'),
            dict(name='charge', update_message=pack_message, parameters=period, expr='current * voltage * period', unit='J',
                 split_by_sign=dict(bucket='negative', signal='current', value_policy='raw_decoded-v1')),
            dict(name='discharge', update_message=pack_message, parameters=period, expr='current * voltage * period', unit='J',
                 split_by_sign=dict(bucket='positive', signal='current', value_policy='raw_decoded-v1')),
            dict(name='guarded', update_message=pack_message, parameters=period,
                 expr='where(voltage > 190, current * period, 0 * current * period)', unit='A*s'),
            dict(name='level', update_message=dict(frame_id='0x200'), expr='level', unit='1'),
        ]
        # DBC里没有写报文周期，有效期要自己给；逐消息计算只用本帧的值，有效期不影响结果。
        signals = [dict(name='voltage', source='bus', valid_for='1s', field=dict(frame_id='0x100', signal='Voltage')),
                   dict(name='current', source='bus', valid_for='1s', field=dict(frame_id='0x100', signal='Current')),
                   dict(name='level', source='bus', valid_for='1s', field=dict(frame_id='0x200', signal='Level'), unit='1',
                        conversion=dict(input_unit='1'))]
        raw = dict(config_version=4, dataset=dict(name='message_columns'),
                   sources=[dict(name='bus', paths=deepcopy(paths), file_merge=merge, dbc_by_channel={'1': str(self.dbc)},
                                 reader=dict(decode_policy='partial'))],
                   signals=signals, message_calculations=calculations,
                   execution=dict(backend=backend, process_count=processes), outputs=dict(tables='jsonl'))
        raw.update(extra or {})
        return raw

    def run_rows(self, raw: dict, *, columns: bool) -> tuple:
        """运行一次，数两种入口的调用次数。

        参数:
            raw: 公开配置。
            columns: True为默认（按列处理），False关闭开关走逐条交付。
        返回: (结果行tuple, 按列入口调用次数, 逐条入口调用次数)。
        异常: 原执行错误。
        """
        calls = dict(columns=0, records=0)
        by_columns, by_records = CurrentMessageCalculation.consume_columns, CurrentMessageCalculation.consume

        def count_columns(owner, *args, **kwargs):
            """计数后调用按列入口。参数: 同原方法。返回: None。异常: 原错误。"""
            calls['columns'] += 1
            return by_columns(owner, *args, **kwargs)

        def count_records(owner, *args, **kwargs):
            """计数后调用逐条入口。参数: 同原方法。返回: None。异常: 原错误。"""
            calls['records'] += 1
            return by_records(owner, *args, **kwargs)

        self.count += 1
        with patch.object(record_source_cursor, 'MESSAGE_COLUMNS', columns), \
                patch.object(CurrentMessageCalculation, 'consume_columns', count_columns), \
                patch.object(CurrentMessageCalculation, 'consume', count_records):
            result = AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw), base_dir=self.root),
                                          work_dir=self.root / f'work-{self.count}')
            try:
                rows = tuple(result.iter_calculations())
                budget = result.spool.budget
            finally:
                result.close()
        self.assertEqual(budget.ram_bytes, 0)
        return rows, calls['columns'], calls['records']

    def test_columns_match_record_delivery(self):
        """各种格式、接续方式、进程数与后端下，两条路径的结果行相同。"""
        for kind in ('asc', 'blf'):
            files = self.files(kind)
            for merge in ('strict_validation', 'merge_by_time'):
                for processes in (1, 2):
                    for backend in ('reference', 'numpy'):
                        with self.subTest(kind=kind, merge=merge, processes=processes, backend=backend):
                            raw = self.config(files, merge=merge, processes=processes, backend=backend)
                            rows, by_columns, by_records = self.run_rows(raw, columns=True)
                            kept, kept_columns, kept_records = self.run_rows(raw, columns=False)
                            self.assertEqual(rows, kept)
                            self.assertEqual(len(rows), 5)
                            self.assertGreater(by_columns, 0)
                            self.assertEqual((by_records, kept_columns), (0, 0))
                            self.assertGreater(kept_records, 0)
                            values = {row.calculation_id: row.value for row in rows}
                            # 手算：电压为原始值乘2，电流为原始值乘0.5，每帧贡献 电流×电压×0.1秒。
                            # 七帧完整的Pack报文：(200,10)、(200,-15)、(220,0)、(240,4)、(180,-2)、(180,30)、(190,-1)。
                            self.assertAlmostEqual(values['energy'], 0.1 * (2000 - 3000 + 0 + 960 - 360 + 5400 - 190), places=9)
                            self.assertAlmostEqual(values['discharge'], 0.1 * (2000 + 960 + 5400), places=9)
                            self.assertAlmostEqual(values['charge'], 0.1 * (-3000 - 360 - 190), places=9)
                            self.assertAlmostEqual(values['level'], 7 + 9 + 1, places=9)

    def test_time_range(self):
        """带时间范围时只累计范围内的报文，两条路径相同。"""
        files = self.files('blf')
        for merge in ('strict_validation', 'merge_by_time'):
            with self.subTest(merge=merge):
                raw = self.config(files, merge=merge, processes=1, backend='numpy',
                                  extra=dict(dataset=dict(name='ranged', domain=dict(start='0.05s', end='1.05s'))))
                rows, by_columns, _ = self.run_rows(raw, columns=True)
                kept, _, _ = self.run_rows(raw, columns=False)
                self.assertEqual(rows, kept)
                self.assertGreater(by_columns, 0)
                values = {row.calculation_id: row.value for row in rows}
                # 范围边界放在两帧之间（BLF的绝对时间换成相对秒有浮点舍入，边界不能正好压在帧上）。
                # [0.05秒, 1.05秒)内完整的Pack报文：(200,-15)、(220,0)、(240,4)、(180,-2)。
                self.assertAlmostEqual(values['energy'], 0.1 * (-3000 + 0 + 960 - 360), places=9)

    def test_small_budget_splits_batches(self):
        """批上限写得比预算能容纳的大时，按列处理提前分批计算，不因一批放不下而失败；结果与逐条交付相同。"""
        rows = tuple((index / 1000, 256, pack(100, 4), False) for index in range(3000))
        raw = self.config([self.source_file('asc', rows)], merge='strict_validation', processes=1, backend='numpy',
                          extra=dict(execution=dict(backend='numpy', batch_rows=4096, memory_budget_bytes=32 * 1024 * 1024)))
        sizes = []
        original = CurrentMessageCalculation._outcomes

        def measured(owner, columns, count, directions):
            """记下每批行数后照常求值。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            sizes.append(count)
            return original(owner, columns, count, directions)

        with patch.object(CurrentMessageCalculation, '_outcomes', measured):
            result, by_columns, _ = self.run_rows(raw, columns=True)
        # 这份配置在32MiB预算、批上限4096时逐条交付路径放不下自己的批，所以这里不与它比较，按手算值核对。
        self.assertGreater(by_columns, 0)
        values = {row.calculation_id: row.value for row in result}
        # 每帧 2安×200伏×0.1秒=40焦，共3000帧。
        self.assertAlmostEqual(values['energy'], 3000 * 40.0, places=6)
        # 四项用到Pack报文的计算各处理3000行；32MiB的预算放不下一批3000行，所以每批都更小。
        self.assertEqual(sum(sizes), 4 * 3000)
        self.assertLess(max(sizes), 3000)

    def test_detail_and_diagnostics_keep_record_delivery(self):
        """要逐条贡献明细或开诊断时仍逐条交付，按列入口不被调用。"""
        files = self.files('blf')
        for extra in (dict(outputs=dict(tables='jsonl', contributions='full')), dict(diagnostics=dict(trace=True))):
            with self.subTest(extra=sorted(extra)):
                raw = self.config(files, merge='merge_by_time', processes=1, backend='numpy', extra=extra)
                rows, by_columns, by_records = self.run_rows(raw, columns=True)
                self.assertEqual(by_columns, 0)
                self.assertGreater(by_records, 0)
                self.assertEqual(len(rows), 5)

    def test_row_order_checks_match_update_checks(self):
        """累计器按行核对顺序时，对各种顺序错误报的文字与逐个核对更新对象时相同。"""
        identity = (0, 256, False, False, False, False)
        cases = {
            'time_ns cannot go backwards': ([10, 5], [1, 2]),
            'sequence cannot go backwards': ([10, 10], [3, 2]),
            'evaluation_index must be strictly increasing': ([10, 10], [2, 2]),
            'One sequencer cannot mix timed and untimed updates': ([10, None], [1, 2]),
        }
        for text, (times, sequences) in cases.items():
            with self.subTest(text=text):
                order = LegacyUpdateOrder('session', 'bus')
                with self.assertRaises(ValueError) as caught:
                    order.accept_rows(times, sequences, identity)
                self.assertEqual(str(caught.exception), text)
                # 失败不改变原状态：计数仍为0。
                self.assertEqual(order.count, 0)
        order = LegacyUpdateOrder('session', 'bus')
        order.accept_rows([10, 10, 12], [1, 2, 5], identity)
        self.assertEqual((order.count, order.last_time_ns, order.last_sequence, order.last_evaluation_index), (3, 12, 5, 5))
        order.accept_rows(None, [], identity)
        self.assertEqual(order.count, 3)


if __name__ == '__main__':
    unittest.main()
