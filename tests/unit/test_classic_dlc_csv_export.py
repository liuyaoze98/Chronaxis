"""BUG-ASC-002：经典数据帧DLC 9–15（表示8字节）在原始CAN CSV读取和原始报文ASC导出中被接受。

修复前，原始CAN CSV的经典帧`dlc_code`只收0–8，原始报文导出ASC对DLC 9–15的经典帧报
“ASC经典帧长度不一致”，而ASC、BLF读取同一帧可以通过。修复后：CSV经典数据帧`dlc_code`
可为9–15，须正好8字节，记录原编码；导出ASC按原编码写出（如`d e`），读回与原帧相同。
DLC 0–8、远程帧（仍限0–8）、错误帧及长度不符的报错保持原样。只用数行合成CSV/ASC/BLF，
预算在完成和异常后必须归零。
"""
import csv
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import can

from published_paths import published_file
from chronaxis.core.models import Interval
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.frame_exports import FrameExportSpec, export_can_frames
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.raw_can import CANTextError
from chronaxis.sources.raw_csv import CANCSVRead, CANCSVSpec, CSVTimeSpec
from chronaxis.sources.raw_csv_layout import CANCSVLayout, ColumnMapping

PAYLOAD = bytes(range(1, 9))
FIELDS = ('arbitration_id', 'dlc', 'data', 'is_rx', 'is_fd', 'is_extended_id', 'is_remote_frame', 'channel')


class ClassicDLCCSVExportTests(unittest.TestCase):
    """CSV读取与ASC导出对经典帧DLC 9–15的接受范围、报错边界及与ASC/BLF读取的一致性。"""

    def setUp(self):
        """建立独立临时目录与预算。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='classic-dlc-csv-export-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.number = 0
        self.budget = ResourceBudget()

    def csv_records(self, rows, *, kind='data'):
        """读取一份合成原始CAN CSV（列：时间、ID、数据、DLC编码）的全部记录。

        参数:
            rows (list[list[str]]): 数据行，每行为时间秒、十六进制ID、空格分隔十六进制载荷、DLC编码文字。
            kind (str): 固定的frame_kind，data、remote或error。
        返回: list[RawCANRecord]。异常: 原读取错误（CANTextError）原样传播。
        """
        self.number += 1
        path = self.root / f'input-{self.number}.csv'
        layout = CANCSVLayout({'timestamp': ColumnMapping(column=1), 'frame_id': ColumnMapping(column=2),
                               'data': ColumnMapping(column=3), 'dlc_code': ColumnMapping(column=4),
                               'channel': ColumnMapping(fixed=0), 'is_rx': ColumnMapping(fixed=True),
                               'is_extended': ColumnMapping(fixed=False), 'is_fd': ColumnMapping(fixed=False),
                               'frame_kind': ColumnMapping(fixed=kind)})
        with path.open('w', encoding=layout.encoding, newline='') as stream:
            writer = csv.writer(stream, delimiter=layout.delimiter)
            writer.writerow(['time', 'id', 'data', 'dlc'])
            writer.writerows(rows)
        try:
            with CANCSVRead(CANCSVSpec(path, layout, CSVTimeSpec(), id_base=16, length_base=16), self.budget) as reader:
                return list(reader)
        finally:
            self.assertEqual(self.budget.ram_bytes, 0)

    def asc_records(self, body):
        """读取一份合成ASC的全部记录。参数: body (str) 头部之后的数据行。返回: list[RawCANRecord]。异常: 原读取错误传播。"""
        self.number += 1
        path = self.root / f'input-{self.number}.asc'
        path.write_text('base hex  timestamps absolute\n' + body, encoding='utf8')
        try:
            with ASCRead(ASCSpec(path), self.budget) as reader:
                return list(reader)
        finally:
            self.assertEqual(self.budget.ram_bytes, 0)

    def blf_records(self, path):
        """读取一份BLF的全部记录。参数: path (Path) BLF文件。返回: list[RawCANRecord]。异常: 原读取错误传播。"""
        reader = BLFRead(BLFSpec(path), self.budget)
        try:
            return list(reader)
        finally:
            reader.close()
            self.assertEqual(self.budget.ram_bytes, 0)

    def test_csv_classic_dlc_9_to_15_with_eight_bytes(self):
        """CSV经典数据帧DLC 9–F接受；DLC保留原编码，数据8字节；DLC 0–8时DLC仍等于字节数。"""
        for code in range(0, 16):
            with self.subTest(code=code):
                data = PAYLOAD[:min(code, 8)]
                record, = self.csv_records([['0.1', '123', data.hex(' '), f'{code:X}']])
                self.assertEqual((record.frame.dlc, record.frame.data, record.dlc_code, record.frame.is_fd),
                                 (code, data, code, False))

    def test_csv_errors_keep_original_messages(self):
        """DLC 9–15但不是8字节、DLC 16、远程帧DLC 9、错误帧DLC 9仍报错，类别与修复前相同。"""
        cases = (
            ([['0.1', '123', PAYLOAD[:7].hex(' '), 'E']], 'data', 'The CSV DLC code does not match the payload length'),
            ([['0.1', '123', (PAYLOAD + b'\x09').hex(' '), 'F']], 'data', 'The CSV DLC code does not match the payload length'),
            ([['0.1', '123', PAYLOAD.hex(' '), '10']], 'data', 'CSV DLC code'),
            ([['0.1', '123', '', '9']], 'remote', 'CSV DLC code'),
            ([['0.1', '0', '', '9']], 'error', 'CSV DLC code'),
        )
        for rows, kind, message in cases:
            with self.subTest(rows=rows, kind=kind), self.assertRaises(CANTextError) as caught:
                self.csv_records(rows, kind=kind)
            self.assertIn(message, str(caught.exception))

    def test_csv_asc_and_blf_read_the_same_frame_alike(self):
        """同一帧（ID 0x123、DLC 14、8字节）写成CSV、ASC、BLF，三者读出的原帧字段与DLC编码一致。"""
        path = self.root / 'same.blf'
        with can.BLFWriter(path) as writer:
            writer.on_message_received(can.Message(timestamp=1700000000.0, arbitration_id=0x123, is_extended_id=False,
                                                   channel=0, dlc=14, data=PAYLOAD, is_fd=False, is_rx=True))
        blf, = self.blf_records(path)
        csv_record, = self.csv_records([['0.1', '123', PAYLOAD.hex(' '), 'E']])
        asc, = self.asc_records(f'0.1 1 123 Rx d E {PAYLOAD.hex(" ")}\n')
        expected = tuple(getattr(blf.frame, name) for name in FIELDS)
        for record in (csv_record, asc):
            self.assertEqual(tuple(getattr(record.frame, name) for name in FIELDS), expected)
            self.assertEqual(record.dlc_code, 14)
        self.assertEqual(self.budget.ram_bytes, 0)

    def export_asc(self, records, name):
        """把记录导出为ASC并读回。

        参数: records原记录；name输出子目录名。导出范围取首末记录的分析时间，覆盖全部记录。
        返回: (读回的记录列表, 导出的ASC文本)。异常: 导出或读取错误传播。
        """
        interval = Interval(records[0].time_ns, records[-1].time_ns + 1)
        manifest = export_can_frames(records, FrameExportSpec(split=False, name='frames'), interval, self.root / name, self.budget,
                                     source='bus', device_label='lab-pc', compact=True)
        with ASCRead(ASCSpec(published_file(manifest, 'frames.asc')), self.budget) as reader:
            result = list(reader)
        self.assertEqual(self.budget.ram_bytes, 0)
        return result, published_file(manifest, 'frames.asc').read_text(encoding='ascii')

    def test_asc_export_writes_original_code_and_reads_back(self):
        """ASC中DLC 9–F与0–8的经典帧导出为ASC后按原编码写出，读回字段与DLC编码相同。"""
        lines = ''.join(f'0.{index + 1:06d} 1 123 Rx d {code:X} {PAYLOAD[:min(code, 8)].hex(" ")}\n'
                        for index, code in enumerate(range(16)))
        records = self.asc_records(lines)
        restored, text = self.export_asc(records, 'asc')
        self.assertIn(' d e 01 02 03 04 05 06 07 08', text)
        self.assertEqual([tuple(getattr(item.frame, name) for name in FIELDS) + (item.dlc_code,) for item in restored],
                         [tuple(getattr(item.frame, name) for name in FIELDS) + (item.dlc_code,) for item in records])

    def test_blf_frames_export_to_asc(self):
        """BLF中DLC 13/14/15的经典帧（读取BLF得到的原帧）导出ASC不再报错，读回DLC与数据不变。"""
        path = self.root / 'codes.blf'
        with can.BLFWriter(path) as writer:
            for index, code in enumerate((13, 14, 15, 8)):
                writer.on_message_received(can.Message(timestamp=1700000000.0 + index * 0.01, arbitration_id=0x2EA,
                                                       is_extended_id=False, channel=0, dlc=code, data=PAYLOAD,
                                                       is_fd=False, is_rx=True))
        records = self.blf_records(path)
        restored, _ = self.export_asc(records, 'blf')
        self.assertEqual([(item.frame.dlc, item.frame.data) for item in restored],
                         [(13, PAYLOAD), (14, PAYLOAD), (15, PAYLOAD), (8, PAYLOAD)])

    def test_asc_export_still_rejects_inconsistent_classic_frames(self):
        """经典帧DLC 9–15但载荷不是8字节、DLC 16，以及DLC与字节数不符，导出ASC仍报原错误且不发布。"""
        record, = self.asc_records(f'0.1 1 123 Rx d E {PAYLOAD.hex(" ")}\n')
        frames = (replace(record.frame, data=PAYLOAD[:7]), replace(record.frame, dlc=16), replace(record.frame, dlc=5))
        for index, frame in enumerate(frames):
            with self.subTest(dlc=frame.dlc, size=len(frame.data)):
                changed = replace(record, frame=frame)
                destination = self.root / f'bad-{index}'
                with self.assertRaisesRegex(ValueError, 'ASC classic frame length does not match'):
                    export_can_frames([changed], FrameExportSpec(split=False, name='frames'), Interval(0, 10**9), destination, self.budget,
                                      source='bus', device_label='lab-pc', compact=True)
                self.assertFalse(destination.exists())
                self.assertEqual(self.budget.ram_bytes, 0)


if __name__ == '__main__':
    unittest.main()
