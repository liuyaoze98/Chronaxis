"""验证ASC“只交出指定报文”时的整块扫描（PERF-ROUND3-01）与逐行读取交出相同的目标帧、帧数、行号与首末时间。

要核对的情况（读取器一层，同一份文件分别用整块扫描和逐行读取）:
    普通数据行混着多种ID与通道，带统计尾与不带；CRLF与LF行尾；文件最后一行没有换行；
    ID写成小写、带前导0、带扩展帧后缀；目标ID出现在别的通道上；
    注释、状态与统计行、错误帧、远程帧、CAN FD行夹在中间；多个触发块（参照日期中途待定）；
    块很小（一行被切在两块之间）；relative时间（整块扫描不启用）。
真值来源: 逐行读取（关闭CHRONAXIS_ASC_BLOCKS）是原有做法，由test_asc_*各模块按手写预期核对；
    这里核对两种读法对目标帧交出的记录逐字段相同，结束时的帧数、行号、全部帧的最早最晚时间相同。
报错: 目标行与特殊行的格式错误、目标帧的时间回退，两种读法报同样的文字和行号。
    用不到的普通数据行里的格式错误，整块扫描不再报出——这是2026-12-18用户确认接受的变化，这里按变化后的行为断言。
另核对: 经公共入口运行的计划，整块扫描开与关的事件行和结果行相同。
"""
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.results.budget import ResourceBudget
from chronaxis.sources import asc as asc_module
from chronaxis.sources.asc import ASCRead, ASCSpec
from chronaxis.sources.raw_can import CANTextError

import test_p5_session_integrals as session_integrals

TARGETS = frozenset({0x1AC, 0x3E0})
HEADER = 'date Fri Jul 3 03:59:06.000 am 2026\nbase hex  timestamps absolute\ninternal events logged\n// version 10.0.1\n'


def data_line(second: float, channel: int, identifier: str, payload: str, *, tail: bool = False, direction: str = 'Rx') -> str:
    """一条经典数据行。参数: second为秒；channel为文本里的通道号；identifier为ID文本；payload为空格分隔的字节；tail为是否带统计尾；direction为方向。返回: 不含换行的一行。异常: 无。"""
    count = len(payload.split())
    line = f'{second:11.6f} {channel}  {identifier:<15} {direction}   d {count} {payload}'
    if tail:
        line += f'  Length = 56132 BitCount = 124 ID = {int(identifier.rstrip("xX"), 16)}'
    return line


class ASCBlockReadTests(unittest.TestCase):
    """读取器一层：整块扫描与逐行读取对目标帧逐字段相同。"""

    def setUp(self):
        """建立临时目录。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = TemporaryDirectory(prefix='asc-blocks-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.count = 0

    def write(self, text: str, *, newline: str = '\r\n', final_newline: bool = True) -> Path:
        """写一份ASC文件。参数: text为以\\n分行的内容；newline为行尾；final_newline为最后一行是否带换行。返回: 路径。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'file-{self.count}.asc'
        body = text.rstrip('\n').replace('\n', newline) + (newline if final_newline else '')
        path.write_bytes(body.encode('utf-8'))
        return path

    def read(self, path: Path, *, blocks: bool, block_bytes: int | None = None, budget: ResourceBudget | None = None) -> tuple:
        """读一份文件，取目标帧与结束事实。

        参数:
            path: ASC文件。
            blocks: 是否用整块扫描。
            block_bytes: 每块字节数；None用默认值。
            budget: 预算；None用默认值。
        返回: (目标帧的字段元组列表, 结束事实, (报错类型, 文字)或None, 是否进入过整块扫描)。
        异常: 无（读取的错误作为结果返回）。
        """
        def selected(frame) -> bool:
            """目标帧：通道1（内部为0）上的两个ID。参数: frame为原帧。返回: bool。异常: 无。"""
            return frame.channel == 0 and frame.arbitration_id in TARGETS

        patches = [patch.object(asc_module, 'ASC_BLOCKS', blocks)]
        if block_bytes is not None:
            patches.append(patch.object(asc_module, '_ASC_BLOCK_BYTES', block_bytes))
        for item in patches:
            item.start()
        try:
            reader = ASCRead(ASCSpec(path), budget or ResourceBudget(), retain_original=False, retain_source_time=False,
                             time_selector=selected, project_ids=TARGETS, project_channel=0)
            rows, error, times, used = [], None, [], False
            self.addCleanup(reader.close)
            try:
                for record in reader:
                    used = used or reader._block_cost > 0
                    times.append(record.time_ns)
                    frame = record.frame
                    if selected(frame):
                        rows.append((record.line_number, record.sequence, record.time_ns, frame.arbitration_id, frame.is_extended_id,
                                     frame.is_remote_frame, frame.channel, frame.dlc, bytes(frame.data), frame.is_rx, record.dlc_code,
                                     record.time_quantized))
            except CANTextError as caught:
                error = (type(caught), str(caught))
            # 逐行读取交出全部帧，首末时间按交出的帧算；整块扫描由读取器自己按全部帧统计。
            first = reader.first_ns if reader.first_ns is not None else (min(times) if times else None)
            last = reader.last_ns if reader.last_ns is not None else (max(times) if times else None)
            facts = (reader.count, reader.line_number, first, last, reader.first_exact_time, reader.last_exact_time)
            reader.close()
        finally:
            for item in reversed(patches):
                item.stop()
        return rows, facts, error, used

    def compare(self, path: Path, *, block_bytes: int | None = None, minimum: int = 1) -> tuple:
        """两种读法相同。参数: path为文件；block_bytes为块大小；minimum为目标帧至少有几条。返回: 逐行读取的结果。异常: 断言失败。"""
        expected = self.read(path, blocks=False)
        seen = self.read(path, blocks=True, block_bytes=block_bytes)
        self.assertFalse(expected[3])
        self.assertEqual(seen[0], expected[0])
        self.assertEqual(seen[1], expected[1])
        self.assertEqual(seen[2], expected[2])
        self.assertGreaterEqual(len(expected[0]), minimum)
        return expected, seen

    def mixed(self, count: int) -> str:
        """一份混合内容：多种ID与通道、各种ID写法、统计尾有无、注释与状态行、错误帧、远程帧、CAN FD行。参数: count为数据行数。返回: 文本。异常: 无。"""
        identifiers = ('1AC', '1ac', '01AC', '3E0', '384', '1E5', 'B7', '1AC', '18FF50E5x', '3e0')
        lines = [HEADER.rstrip('\n'), '   0.000000 Start of measurement']
        for index in range(count):
            second = 0.001 + index * 0.0005
            identifier = identifiers[index % len(identifiers)]
            channel = 2 if index % 7 == 3 else 1
            lines.append(data_line(second, channel, identifier, '0D C0 00 00 00 00 00 00'[:3 * (1 + index % 8) - 1], tail=index % 3 == 0,
                                   direction=('Rx', 'Tx', 'rx')[index % 3]))
            if index % 97 == 50:
                lines.append('// a comment between frames')
            if index % 211 == 100:
                lines.append(f'{second:11.6f} CAN 1 Status:chip status error active - TxErr: 0 RxErr: 0')
            if index % 301 == 150:
                lines.append(f'{second:11.6f} 1  ErrorFrame')
            if index % 173 == 80:
                lines.append(f'{second:11.6f} 1  1AC             Rx   r')
            if index % 257 == 120:
                lines.append(f'{second:11.6f} CANFD 1 Rx 1AC 0 0 8 8 01 02 03 04 05 06 07 08')
        return '\n'.join(lines) + '\n'

    def test_mixed_content(self):
        """混合内容、三种行尾写法、多种块大小：目标帧、帧数、行号与首末时间都相同，且确实进入过整块扫描。"""
        text = self.mixed(4000)
        for newline, final in (('\r\n', True), ('\n', True), ('\n', False)):
            path = self.write(text, newline=newline, final_newline=final)
            for block_bytes in (257, 4096, None):
                with self.subTest(newline=repr(newline), final=final, block_bytes=block_bytes):
                    expected, seen = self.compare(path, block_bytes=block_bytes, minimum=1500)
                    self.assertIsNone(expected[2])
                    self.assertTrue(seen[3])

    def test_long_fractions(self):
        """时间写到12位小数（超过纳秒）时，跳过的行的首末时间也按逐行读取的舍入规则换算：文件首尾都是无关报文。"""
        lines = [HEADER.rstrip('\n'), '0.000000000400 1  200             Rx   d 1 00']
        for index in range(1, 400):
            identifier = ('1AC', '200', '201')[index % 3]
            lines.append(f'{index * 0.001:.9f}{(index * 7) % 1000:03d} 1  {identifier:<15} Rx   d 2 01 02')
        # 最后两行都是无关报文，最后一行的小数第10位起是500：舍入到纳秒后的值由同一个换算函数决定。
        lines += ['0.900000000499 1  200             Rx   d 1 00', '0.950000001500 1  201             Rx   d 1 00']
        path = self.write('\n'.join(lines) + '\n')
        for block_bytes in (300, None):
            with self.subTest(block_bytes=block_bytes):
                expected, seen = self.compare(path, block_bytes=block_bytes, minimum=100)
                self.assertIsNone(expected[2])
                self.assertTrue(seen[3])
                # 首末时间来自无关报文：第一行0.4纳秒舍入为0，最后一行在0.95秒附近。
                self.assertEqual(expected[1][2], 0)
                self.assertIn(expected[1][3], (950_000_001, 950_000_002))

    def test_trigger_blocks(self):
        """多个触发块：每块第一条事件之前参照日期待定，那几行逐行处理，之后恢复整块扫描；结果相同。"""
        lines = [HEADER.rstrip('\n')]
        second = 0.0
        for block in range(3):
            lines.append(f'Begin Triggerblock Fri Jul 3 {("03:59:06", "04:00:11", "04:01:16")[block]}.000 am 2026')
            lines.append(f'{second:11.6f} Start of measurement')
            for index in range(600):
                second += 0.001
                lines.append(data_line(second, 1, ('1AC', '200', '3E0', '7FF')[index % 4], 'AA BB CC DD'))
            lines.append('End TriggerBlock')
        path = self.write('\n'.join(lines) + '\n')
        for block_bytes in (300, None):
            with self.subTest(block_bytes=block_bytes):
                expected, seen = self.compare(path, block_bytes=block_bytes, minimum=800)
                self.assertIsNone(expected[2])
                self.assertTrue(seen[3])

    def test_relative_timestamps_keep_line_reading(self):
        """timestamps relative时每行时间是增量，必须逐行累加：整块扫描不启用，结果当然相同。"""
        lines = ['date Fri Jul 3 03:59:06.000 am 2026', 'base hex  timestamps relative', 'internal events logged']
        lines += [data_line(0.001, 1, ('1AC', '200')[index % 2], '01 02') for index in range(500)]
        expected, seen = self.compare(self.write('\n'.join(lines) + '\n'), minimum=250)
        self.assertFalse(seen[3])

    def test_errors_in_needed_lines(self):
        """目标行、特殊行的格式错误与目标帧的时间回退：两种读法报同样的文字和行号。"""
        base = [HEADER.rstrip('\n')] + [data_line(0.001 * index, 1, ('1AC', '200', '201')[index % 3], '01 02 03 04') for index in range(1, 900)]
        cases = {}
        bad = list(base)
        bad[500] = data_line(0.5, 1, '1AC', 'ZZ 02 03 04')
        cases['target-payload'] = bad
        bad = list(base)
        bad[600] = 'this line is not ASC'
        cases['unknown-line'] = bad
        bad = list(base)
        bad[700] = data_line(0.0005, 1, '1AC', '01 02 03 04')
        cases['target-time-backwards'] = bad
        bad = list(base)
        bad[400] = data_line(0.4, 1, '1AC', '01 02 03 04').replace(' d 4 ', ' d 9 ')
        cases['target-length'] = bad
        for name, lines in cases.items():
            path = self.write('\n'.join(lines) + '\n')
            for block_bytes in (500, None):
                with self.subTest(case=name, block_bytes=block_bytes):
                    expected, seen = self.compare(path, block_bytes=block_bytes, minimum=100)
                    self.assertIsNotNone(expected[2])
                    # 报错文字里带出错的物理行号（“路径:行号: 说明”），两种读法停在同一行。
                    self.assertIn(f':{expected[1][1]}: ', expected[2][1])

    def test_unneeded_lines_are_not_checked(self):
        """用不到的普通数据行里的错误不再报出（已确认接受的变化）：逐行读取报错，整块扫描读完，且目标帧不受影响。"""
        lines = [HEADER.rstrip('\n')] + [data_line(0.001 * index, 1, ('1AC', '200', '201')[index % 3], '01 02 03 04') for index in range(1, 900)]
        good = self.read(self.write('\n'.join(lines) + '\n'), blocks=False)
        cases = {}
        bad = list(lines)
        bad[500] = data_line(0.5, 1, '200', 'ZZ 02 03 04')
        cases['payload'] = bad
        bad = list(lines)
        bad[500] = data_line(0.0001, 1, '200', '01 02 03 04')
        cases['time-backwards'] = bad
        for name, content in cases.items():
            with self.subTest(case=name):
                path = self.write('\n'.join(content) + '\n')
                kept = self.read(path, blocks=False)
                seen = self.read(path, blocks=True)
                self.assertIsNone(seen[2])
                self.assertTrue(seen[3])
                # 目标帧与帧数、行号都与没有这处错误的文件相同。
                self.assertEqual(seen[0], good[0])
                self.assertEqual(seen[1][:2], good[1][:2])
                if name == 'payload':
                    # 逐行读取在这一行报格式错误。时间乱序的无关行，逐行读取本来就不报（只核目标帧的顺序）。
                    self.assertIsNotNone(kept[2])

    def test_small_budget_keeps_line_reading(self):
        """预算余量不足时保持逐行读取，不因换读法而超预算；余量够时用整块扫描，用完全部退还。"""
        lines = [HEADER.rstrip('\n')] + [data_line(0.001 * index, 1, ('1AC', '200')[index % 2], '01 02') for index in range(1, 400)]
        path = self.write('\n'.join(lines) + '\n')
        tight = ResourceBudget(asc_module.ASC_BLOCK_HEADROOM)
        roomy = ResourceBudget(asc_module.ASC_BLOCK_HEADROOM * 3)
        small = self.read(path, blocks=True, budget=tight)
        large = self.read(path, blocks=True, budget=roomy)
        self.assertEqual((small[3], large[3]), (False, True))
        self.assertEqual(small[0], large[0])
        self.assertEqual(small[1], large[1])
        self.assertEqual((tight.ram_bytes, roomy.ram_bytes), (0, 0))


class ASCBlockRunTests(unittest.TestCase):
    """经公共入口运行：整块扫描开与关的事件行和结果行相同。"""

    def setUp(self):
        """借用连续积分测试的DBC与文件生成辅助。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def test_runner_results_match(self):
        """两份ASC文件、按先后读与按时间排、读取进程上限1与2：整块扫描开与关结果相同。"""
        groups = [tuple(item for index in range(3000) for item in ((0.01 * index, 256, bytes((200, index % 20))), (0.01 * index + 0.004, 512, b'\x00'))),
                  tuple((40.0 + 0.01 * index, 256, bytes((200, (index + 3) % 20))) for index in range(3000))]
        files = [self.h.source_file('asc', rows) for rows in groups]
        for merge in ('concatenate', 'time_order'):
            for processes in (1, 2):
                with self.subTest(merge=merge, processes=processes):
                    raw = self.h.config(files, processes=processes, merge=merge, policy='last_by_sequence')
                    raw['rules'] = [dict(name='high', rule_type='condition_duration', condition='current > 5', minimum_duration='0s',
                                         duration_comparison='>=', selection_origin='onset')]
                    results = []
                    for blocks in (True, False):
                        # 工作进程是另起的进程，开关要经环境变量带过去；主进程里同时改模块常量。
                        with patch.dict('os.environ', {'CHRONAXIS_ASC_BLOCKS': '1' if blocks else '0'}), \
                                patch.object(asc_module, 'ASC_BLOCKS', blocks):
                            work = self.h.root / f'work-{merge}-{processes}-{int(blocks)}'
                            with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=work) as result:
                                results.append((tuple(result.iter_events()), tuple(result.iter_calculations())))
                    self.assertEqual(results[0], results[1])
                    self.assertGreater(len(results[0][0]), 0)


if __name__ == '__main__':
    unittest.main()
