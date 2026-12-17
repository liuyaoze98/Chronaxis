"""BUG-ASC-001：ASC经典数据帧接受DLC 9–15（按CAN标准表示8字节），与BLF读取同一帧一致。

CANoe从把CAN FD帧存成经典帧的BLF导出ASC时，会原样写出`d E`后跟8字节这类行。修复后：
DLC 9–15须正好跟8个数据字节，记录的DLC保留原编码；DLC 0–8、远程帧（仍限0–8）、
载荷数量不符和越界的报错保持原样。只生成数行合成ASC/BLF，预算在完成和异常后必须归零。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import can

from chronaxis.results.budget import ResourceBudget
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.blf import BLFRead, BLFSpec
from chronaxis.sources.raw_can import CANTextError

PAYLOAD = '01 02 03 04 05 06 07 08'


class ASCClassicDLCTests(unittest.TestCase):
    """经典帧DLC 9–15的接受范围、报错边界及与BLF的一致性。"""

    def setUp(self):
        """建立独立临时目录与预算。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='asc-classic-dlc-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.number = 0
        self.budget = ResourceBudget()

    def records(self, body, *, base='hex'):
        """读取一份合成ASC的全部记录。

        参数:
            body (str): 头部之后的数据行。
            base (str): 文件头声明的进制，hex或dec。
        返回: list[RawCANRecord]。异常: 原读取错误（CANTextError）原样传播。
        """
        self.number += 1
        path = self.root / f'input-{self.number}.asc'
        path.write_text(f'base {base} timestamps absolute\n' + body, encoding='utf8')
        reader = ASCRead(ASCSpec(path), self.budget, retain_original=False, retain_source_time=False)
        try:
            return list(reader)
        finally:
            reader.close()
            self.assertEqual(self.budget.ram_bytes, 0)

    def test_classic_dlc_9_to_15_with_eight_bytes(self):
        """十六进制9–F及十进制9–15都接受；DLC保留原编码，数据为8字节，带统计尾同样接受。"""
        for code in range(9, 16):
            for line, base in ((f'0.1 1 123 Rx d {code:X} {PAYLOAD}\n', 'hex'),
                               (f'0.1 1 123 Rx d {code} 1 2 3 4 5 6 7 8\n', 'dec'),
                               (f'0.1 1 123 Rx d {code:X} {PAYLOAD}  Length = 1 BitCount = 2 ID = 291\n', 'hex')):
                with self.subTest(code=code, line=line):
                    record, = self.records(line, base=base)
                    frame = record.frame
                    self.assertEqual((frame.dlc, frame.data, record.dlc_code, frame.is_fd, frame.is_remote_frame),
                                     (code, bytes(range(1, 9)), code, False, False))

    def test_classic_dlc_0_to_8_unchanged(self):
        """DLC 0–8时记录的DLC等于字节数，与修复前相同。"""
        for code in range(0, 9):
            with self.subTest(code=code):
                payload = ' '.join(f'{i:02X}' for i in range(code))
                record, = self.records(f'0.1 1 123 Rx d {code} {payload}\n')
                self.assertEqual((record.frame.dlc, len(record.frame.data), record.dlc_code), (code, code, code))

    def test_errors_keep_original_messages(self):
        """DLC 9–15但不是8字节、DLC 16及以上、远程帧DLC超过8时，报错与修复前的类别相同。"""
        cases = (
            (f'0.1 1 123 Rx d E 01 02 03 04 05 06 07\n', 'payload does not match the stated length'),
            (f'0.1 1 123 Rx d F {PAYLOAD} 09\n', 'payload does not match the stated length'),
            (f'0.1 1 123 Rx d 10 {PAYLOAD}\n', 'classic CAN DLC is out of range'),
            ('0.1 1 123 Rx r 9\n', 'classic CAN DLC is out of range'),
        )
        for line, message in cases:
            with self.subTest(line=line), self.assertRaises(CANTextError) as caught:
                self.records(line)
            self.assertIn(message, str(caught.exception))

    def test_same_frame_matches_blf(self):
        """同一帧写成BLF和ASC，两边读出的ID、DLC、数据、方向和FD标志一致。"""
        path = self.root / 'same.blf'
        message = can.Message(timestamp=1700000000.0, arbitration_id=0x123, is_extended_id=False, channel=0,
                              dlc=14, data=bytes(range(1, 9)), is_fd=False)
        with can.BLFWriter(path) as writer:
            writer.on_message_received(message)
        reader = BLFRead(BLFSpec(path), self.budget)
        try:
            blf, = list(reader)
        finally:
            reader.close()
        asc, = self.records(f'0.1 1 123 Rx d E {PAYLOAD}\n')
        fields = ('arbitration_id', 'dlc', 'data', 'is_rx', 'is_fd', 'is_extended_id', 'is_remote_frame', 'channel')
        self.assertEqual(tuple(getattr(asc.frame, name) for name in fields),
                         tuple(getattr(blf.frame, name) for name in fields))
        self.assertEqual(self.budget.ram_bytes, 0)


if __name__ == '__main__':
    unittest.main()
