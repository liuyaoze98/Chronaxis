"""验证`inspect`对BLF文件的按块统计、对ASC文件的整段解析（PERF-ROUND3-01/G5）与逐帧统计给出相同的概览。

ASC部分（同一份文件分别整段解析和逐行解析，比较整个概览字典；报错时比较错误文字）:
    经典数据帧带与不带统计尾、CRLF与LF、两个通道、扩展帧、DLC写成9到F、ID小写与前导0；
    夹着注释、状态行、远程帧、错误帧、CAN FD行；多个触发块；带DBC解码；
    数据字节个数与DLC不符、统计尾的ID与报文ID不符、通道写0、时间回退——两种读法报同样的错误。
BLF部分:

要核对的情况（同一份文件分别按块统计和逐帧统计，比较整个概览字典）:
    经典帧：两个通道、标准帧与扩展帧、同一ID在两个通道上、DLC 0到8、远程帧、间隔不等、时间很小与带日期的时间；
    带DBC：能解码的报文累计各信号的次数与最小最大值，数据比DBC短的帧计入解码失败；
    含CAN FD帧或错误帧的文件：按块统计中途放弃，重新逐帧统计，结果仍相同；
    多个文件：分卷一节相同。
真值来源: 逐帧统计是原有做法（读取器逐帧交出记录），由test_input_overview等模块按手写预期核对；
    这里核对两种做法的概览逐项相同，并手算一个小文件的帧数、间隔与DLC。
另核对: 秒换成纳秒的整列换算与逐个调用convert_time相同（随机值与边界值）；默认确实走了按块统计。
"""
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import can
import numpy as np

from chronaxis import input_overview
from chronaxis.input_overview import _Scan, overview, overview_can
from chronaxis.sources import asc as asc_module
from chronaxis.sources.blf_blocks import seconds_to_ns
from chronaxis.timebase.conversion import convert_time

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 PowerFrame: 2 Node\n'
       ' SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node\n'
       ' SG_ Current : 8|8@1+ (1,-100) [-100|155] "A" Node\n'
       'BO_ 2147484160 WideFrame: 8 Node\n'
       ' SG_ Counter : 0|16@1+ (1,0) [0|65535] "" Node\n'
       ' SG_ Level : 16|12@1- (0.25,0) [-512|511.75] "m" Node\n')


class InspectBlockTests(unittest.TestCase):
    """BLF概览：按块统计与逐帧统计逐项相同。"""

    def setUp(self):
        """建立临时目录与DBC。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = tempfile.TemporaryDirectory(prefix='inspect-blocks-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = self.root / 'signals.dbc'
        self.dbc.write_text(DBC, encoding='utf-8')
        self.count = 0

    def write(self, messages: list, *, name: str | None = None) -> Path:
        """用python-can写一个BLF文件。参数: messages为can.Message列表；name为文件名（不含扩展名）。返回: 路径。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'{name or "file-" + str(self.count)}.blf'
        writer = can.BLFWriter(path)
        try:
            for message in messages:
                writer.on_message_received(message)
        finally:
            writer.stop()
        return path

    def classic(self, count: int, *, start: float = 1_700_000_000.0, seed: int = 3) -> list:
        """一批经典帧：两个通道、几种ID（含扩展帧、同一ID在两个通道上）、DLC不等、少量远程帧、间隔不等。

        参数: count为帧数；start为首帧的秒；seed为随机种子。
        返回: can.Message列表，时间不降。
        异常: 无。
        """
        generator = random.Random(seed)
        messages, second = [], start
        for index in range(count):
            second += generator.choice((0.0, 0.0001, 0.001, 0.0100003, 0.25))
            kind = index % 9
            if kind == 0:
                messages.append(can.Message(timestamp=second, arbitration_id=256, is_extended_id=False, channel=0,
                                            data=bytes((generator.randrange(256), generator.randrange(256)))))
            elif kind == 1:
                messages.append(can.Message(timestamp=second, arbitration_id=256, is_extended_id=False, channel=1,
                                            data=bytes((generator.randrange(256), generator.randrange(256)))))
            elif kind == 2:
                messages.append(can.Message(timestamp=second, arbitration_id=0x200, is_extended_id=True, channel=0,
                                            data=bytes(generator.randrange(256) for _ in range(8))))
            elif kind == 3:
                # 同一个扩展ID、数据只有1个字节：比DBC要的短，解码失败只计数。
                messages.append(can.Message(timestamp=second, arbitration_id=0x200, is_extended_id=True, channel=0, data=b'\x01'))
            elif kind == 4:
                messages.append(can.Message(timestamp=second, arbitration_id=0x123, is_extended_id=False, channel=0, is_remote_frame=True, dlc=4))
            elif kind == 5:
                messages.append(can.Message(timestamp=second, arbitration_id=0x7FF, is_extended_id=False, channel=1, data=b''))
            else:
                messages.append(can.Message(timestamp=second, arbitration_id=0x300 + kind, is_extended_id=False, channel=index % 2,
                                            data=bytes(range(kind))))
        return messages

    def both(self, path: Path, *, dbc: dict | None = None, used: bool = True) -> dict:
        """两种做法各统计一次并比较。

        参数: path为BLF文件；dbc为{通道或None: DBC路径}或None；used为按块统计是否应当走完。
        返回: 逐帧统计的概览。
        异常: 断言失败。
        """
        outcomes = []
        original = _Scan.blocks

        def counted(scan, reader):
            """记下按块统计的结论。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            outcome = original(scan, reader)
            outcomes.append(outcome)
            return outcome

        with patch.object(_Scan, 'blocks', counted):
            seen = overview_can(path, dbc)
        with patch.dict('os.environ', {'CHRONAXIS_BLF_BLOCKS': '0'}):
            expected = overview_can(path, dbc)
        self.assertEqual(seen, expected)
        self.assertEqual(outcomes, [True] if used else [False])
        return expected

    def test_hand_computed(self):
        """手算：通道1上0x100四帧，时间相隔10、30、20毫秒，DLC都是2；另有一帧远程帧只计数。"""
        start = 1_700_000_000.0
        messages = [can.Message(timestamp=start + offset, arbitration_id=256, is_extended_id=False, channel=0, data=b'\x10\x20')
                    for offset in (0.0, 0.010, 0.040, 0.060)]
        messages.insert(2, can.Message(timestamp=start + 0.020, arbitration_id=0x55, is_extended_id=False, channel=0, is_remote_frame=True, dlc=1))
        result = self.both(self.write(messages))
        self.assertEqual((result['records'], result['data_frames'], result['remote_frames']), (5, 4, 1))
        (entry,) = result['messages']
        self.assertEqual((entry['frame_id'], entry['count'], entry['dlc']), ('0x100', 4, [2]))
        self.assertAlmostEqual(entry['min_interval_ms'], 10.0, places=3)
        self.assertAlmostEqual(entry['max_interval_ms'], 30.0, places=3)

    def test_classic_frames(self):
        """多通道、多种ID与DLC、远程帧：带与不带DBC（对全部通道、只对一个通道）概览相同。"""
        for start in (1_700_000_000.0, 0.5):
            path = self.write(self.classic(6000, start=start))
            for dbc in (None, {None: self.dbc}, {1: self.dbc}):
                with self.subTest(start=start, dbc=None if dbc is None else list(dbc)):
                    result = self.both(path, dbc=dbc)
                    self.assertEqual(result['records'], 6000)
                    self.assertGreater(result['remote_frames'], 0)
                    self.assertGreater(result['extended_frames'], 0)
                    if dbc is not None:
                        decoded = [item for item in result['messages'] if item.get('dbc_message')]
                        self.assertTrue(decoded)
                        if None in dbc:
                            wide = next(item for item in decoded if item['dbc_message'] == 'WideFrame')
                            self.assertGreater(wide['decode_errors'], 0)
                            self.assertGreater(wide['signals'][0]['decoded'], 0)

    def test_other_frame_kinds_fall_back(self):
        """含CAN FD帧或错误帧的文件：按块统计放弃后重新逐帧统计，概览与逐帧统计相同（开头已按块读过的部分不丢）。"""
        base = self.classic(3000)
        fd = can.Message(timestamp=base[-1].timestamp + 0.001, arbitration_id=0x321, is_extended_id=False, channel=0, is_fd=True,
                         bitrate_switch=True, data=bytes(range(12)))
        error = can.Message(timestamp=base[-1].timestamp + 0.002, is_error_frame=True, channel=1)
        for name, extra in (('fd', [fd]), ('error', [error]), ('fd-first', None)):
            with self.subTest(case=name):
                messages = [fd] + base if extra is None else base[:2000] + extra + [
                    can.Message(timestamp=extra[0].timestamp + 0.01 + 0.001 * index, arbitration_id=256, is_extended_id=False, channel=0,
                                data=b'\x01\x02') for index in range(500)]
                if extra is None:
                    fd.timestamp = base[0].timestamp
                result = self.both(self.write(messages), dbc={None: self.dbc}, used=False)
                self.assertEqual(result['records'], len(messages))
                self.assertEqual(result['fd_frames'] + result['error_frames'], 1)

    def test_volumes(self):
        """三个文件（后两个与前一个时间相接）：整个概览（含分卷一节）相同。"""
        first = self.classic(1500)
        second = self.classic(1500, start=first[-1].timestamp + 0.5, seed=5)
        third = self.classic(1500, start=second[-1].timestamp - 0.2, seed=8)
        paths = [self.write(first, name='vol_1'), self.write(second, name='vol_2'), self.write(third, name='vol_3')]
        seen = overview(paths, dbc={None: self.dbc})
        with patch.dict('os.environ', {'CHRONAXIS_BLF_BLOCKS': '0'}):
            expected = overview(paths, dbc={None: self.dbc})
        self.assertEqual(seen, expected)
        self.assertIn('volumes', seen)
        self.assertEqual(input_overview.overview_text(seen), input_overview.overview_text(expected))

    def test_seconds_to_ns(self):
        """秒换成纳秒的整列换算与逐个调用convert_time相同：带日期的秒、很小的秒、恰在两纳秒正中的值、范围边界。"""
        generator = random.Random(11)
        values = [1.7e9 + generator.random() * 1e6 for _ in range(20000)]
        values += [generator.random() * 10 ** generator.randint(-6, 9) for _ in range(20000)]
        values += [0.0, 524288.0, 524287.99, 8.9999e9, 9.1e9, 1.5, 2.5e-9, 1.0000000005, 1_700_000_000.0000005]
        # 分母是2的幂的小数：换成纳秒时常恰好落在两个整数正中，考验最近偶数舍入。
        values += [1.7e9 + index / 2.0 ** 22 for index in range(3000)] + [float(index) + 0.5e-9 for index in range(1, 500)]
        got = seconds_to_ns(np.array(values, dtype=np.float64)).tolist()
        self.assertEqual(got, [convert_time(value, 's').time_ns for value in values])



class InspectASCTests(unittest.TestCase):
    """ASC概览：整段解析与逐行解析逐项相同。"""

    def setUp(self):
        """建立临时目录与DBC。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = tempfile.TemporaryDirectory(prefix='inspect-asc-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = self.root / 'signals.dbc'
        self.dbc.write_text(DBC, encoding='utf-8')
        self.count = 0

    def write(self, lines: list, *, newline: str = '\r\n') -> Path:
        """写一份ASC。参数: lines为各行；newline为行尾。返回: 路径。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'log-{self.count}.asc'
        path.write_bytes((newline.join(lines) + newline).encode('utf-8'))
        return path

    def frames(self, count: int, *, tail: bool = True, start: float = 0.0) -> list:
        """一批经典数据帧行：两个通道、几种ID（含扩展帧、小写、前导0）、DLC不等（含写成F的）。

        参数: count为行数；tail为是否带统计尾；start为首行的秒。
        返回: 行文本列表，时间不降。
        异常: 无。
        """
        generator = random.Random(count)
        lines, second = [], start
        for index in range(count):
            second += generator.choice((0.0, 0.0001, 0.001, 0.010003, 0.25))
            kind = index % 7
            if kind == 0:
                identifier, channel, code, size = '100', 1, '2', 2
            elif kind == 1:
                identifier, channel, code, size = '0100', 2, '2', 2
            elif kind == 2:
                identifier, channel, code, size = '200x', 1, '8', 8
            elif kind == 3:
                identifier, channel, code, size = '200X', 1, '1', 1
            elif kind == 4:
                identifier, channel, code, size = '7ff', 2, '0', 0
            elif kind == 5:
                identifier, channel, code, size = '3A5', 1, 'F', 8
            else:
                identifier, channel, code, size = '18FF50E5x', 2, '4', 4
            payload = ' '.join(f'{generator.randrange(256):02X}' for _ in range(size))
            line = f'{second:11.6f} {channel}  {identifier:<15} {("Rx", "Tx", "rx")[index % 3]}   d {code}' + (' ' + payload if size else '')
            if tail:
                line += f'  Length = {200000 + index} BitCount = {100 + size * 8} ID = {int(identifier.rstrip("xX"), 16)}'
            lines.append(line)
        return lines

    def both(self, path: Path, *, dbc: dict | None = None, bulk: bool = True, block_bytes: int | None = None) -> object:
        """两种读法各统计一次并比较；报错时比较错误类型与文字。

        参数: path为ASC文件；dbc为{通道或None: DBC路径}或None；bulk为是否应当发生过整段解析；
            block_bytes为每块读入的字节数（None用默认值；取小值时一个文件分成很多块）。
        返回: 逐行解析的概览，或(错误类型, 文字)。
        异常: 断言失败。
        """
        calls = [0]
        original = input_overview._Scan.columns

        def counted(scan, columns):
            """计数后照常计入。参数: 同原方法。返回: 原返回值。异常: 原错误。"""
            calls[0] += 1
            return original(scan, columns)

        def run():
            """统计一次，错误作为结果返回。参数: 无。返回: 概览或(错误类型, 文字)。异常: 无。"""
            try:
                return overview_can(path, dbc)
            except Exception as error:  # noqa: BLE001 - 两种读法的错误要逐字比较
                return type(error), str(error)

        size = asc_module._ASC_BLOCK_BYTES if block_bytes is None else block_bytes
        with patch.object(input_overview._Scan, 'columns', counted), patch.object(asc_module, '_ASC_BLOCK_BYTES', size):
            seen = run()
        used = calls[0]
        with patch.object(asc_module, 'ASC_BLOCKS', False), patch.object(input_overview._Scan, 'columns', counted):
            expected = run()
        self.assertEqual(calls[0], used)
        self.assertEqual(seen, expected)
        self.assertEqual(used > 0, bulk)
        return expected

    def test_plain_frames(self):
        """带与不带统计尾、两种行尾、带与不带DBC：概览相同，且确实发生过整段解析。"""
        header = ['date Fri Jul 3 03:59:06.000 am 2026', 'base hex  timestamps absolute', 'internal events logged']
        for tail in (True, False):
            for newline in ('\r\n', '\n'):
                path = self.write(header + self.frames(5000, tail=tail), newline=newline)
                for dbc in (None, {None: self.dbc}):
                    for block_bytes in (None, 3000):
                        with self.subTest(tail=tail, newline=repr(newline), dbc=dbc is not None, block_bytes=block_bytes):
                            result = self.both(path, dbc=dbc, block_bytes=block_bytes)
                            self.assertEqual(result['records'], 5000)
                            self.assertGreater(result['extended_frames'], 0)

    def test_mixed_lines_and_trigger_blocks(self):
        """夹着注释、状态行、远程帧、错误帧、CAN FD行，又有多个触发块：概览相同。"""
        lines = ['date Fri Jul 3 03:59:06.000 am 2026', 'base hex  timestamps absolute', 'internal events logged']
        second = 0.0
        for block in range(3):
            lines.append(f'Begin Triggerblock Fri Jul 3 {("03:59:06", "04:00:11", "04:01:16")[block]}.000 am 2026')
            lines.append(f'{second:11.6f} Start of measurement')
            chunk = self.frames(900, start=second)
            for index, line in enumerate(chunk):
                lines.append(line)
                stamp = line.split()[0]
                if index % 97 == 50:
                    lines.append('// a comment between frames')
                if index % 211 == 100:
                    lines.append(f'{float(stamp):11.6f} CAN 1 Status:chip status error active - TxErr: 0 RxErr: 0')
                if index % 173 == 80:
                    lines.append(f'{float(stamp):11.6f} 1  123             Rx   r')
                if index % 301 == 150:
                    lines.append(f'{float(stamp):11.6f} 1  ErrorFrame')
                if index % 257 == 120:
                    lines.append(f'{float(stamp):11.6f} CANFD 1 Rx 1AC 0 0 8 8 01 02 03 04 05 06 07 08')
            second = float(chunk[-1].split()[0]) + 0.5
            lines.append('End TriggerBlock')
        result = self.both(self.write(lines), dbc={None: self.dbc})
        self.assertGreater(result['remote_frames'], 0)
        self.assertGreater(result['error_frames'], 0)
        self.assertGreater(result['fd_frames'], 0)

    def test_errors(self):
        """数据字节个数与DLC不符、统计尾的ID与报文ID不符、通道写0、时间回退：两种读法报同样的错误（含行号）。"""
        header = ['date Fri Jul 3 03:59:06.000 am 2026', 'base hex  timestamps absolute', 'internal events logged']
        base = self.frames(3000)
        cases = {}
        bad = list(base)
        bad[1500] = bad[1500].replace(' d 2 ', ' d 3 ') if ' d 2 ' in bad[1500] else bad[1500].replace(' d 8 ', ' d 7 ')
        cases['payload-count'] = bad
        bad = list(base)
        bad[2000] = bad[2000].rsplit('ID = ', 1)[0] + 'ID = 9'
        cases['tail-id'] = bad
        bad = list(base)
        fields = bad[1200].split(None, 2)
        bad[1200] = f'{float(fields[0]):11.6f} 0  ' + fields[2]
        cases['channel-zero'] = bad
        bad = list(base)
        fields = bad[2500].split(None, 1)
        bad[2500] = f'{0.000001:11.6f} ' + fields[1]
        cases['time-backwards'] = bad
        for name, lines in cases.items():
            with self.subTest(case=name):
                # 块取小一些：出错的行之前已有好几块按整段解析过，错误出在后面的块里。
                outcome = self.both(self.write(header + lines), bulk=True, block_bytes=4096)
                self.assertIsInstance(outcome, tuple)
                self.assertIn('.asc:', outcome[1])


if __name__ == '__main__':
    unittest.main()
