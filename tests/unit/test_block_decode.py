"""验证BLF目标帧的整块解码（PERF-ROUND3-01/G6）与逐帧解码给出相同的结果，报错文字相同。

要核对的情况（经公共入口运行，同一份配置分别整块解码和逐帧解码）:
    多种报文上的信号：整数信号与小数信号、大端与小端、有符号、扩展帧上的信号；
    多路复用报文里的信号（不能整批取值，块内逐帧调用cantools）；
    目标ID的远程帧、同一ID出现在另一个通道上、数据比DBC短的帧（partial政策）；
    CAN FD报文上的信号（MF4-01/E1）：长短不一的CAN FD帧与经典帧交错，BLF与由它转成的MF4，一起或分开读；
    一个文件与两个文件；按时间排、按先后读（move_to_follow）；1个与2个读取进程；
    出错的输入：数据长度与DBC不符（strict政策）、目标帧时间回退——两种读法报出的文字相同。
真值来源: 逐帧解码是原有做法（每帧调用cantools，逐条建记录），由test_text_can_decode等模块按手写预期核对；
    这里核对两种读法的全部结果行与事件行相同；信号取值本身与cantools的逐值对照在test_dbc_columns。
另核对: 进程内读取时确实发生过整块解码（多于一块的文件，第一块之后的块）；关掉开关后一次也不发生。
"""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import can

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.can_convert import convert_can_files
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
FAST_DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
            'BO_ 256 PowerFrame: 2 Node\n'
            ' SG_ Current : 8|8@1+ (1,-100) [-100|155] "A" Node\n'
            'BO_ 1024 FastFrame: 24 Node\n'
            ' SG_ Near : 8|16@1+ (0.5,0) [0|0] "V" Node\n'
            ' SG_ Far : 167|24@0- (1,0) [0|0] "" Node\n'
            'BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","reserved","reserved","reserved","reserved","reserved",'
            '"reserved","reserved","reserved","reserved","reserved","reserved","StandardCAN_FD","ExtendedCAN_FD";\n'
            'BA_DEF_DEF_ "VFrameFormat" "StandardCAN";\nBA_ "VFrameFormat" BO_ 1024 14;\n')
START = 1_700_000_000.0


class BlockDecodeTests(unittest.TestCase):
    """整块解码与逐帧解码：结果行、事件行、报错文字相同。"""

    def setUp(self):
        """建立临时目录与DBC。参数: 无。返回: None。异常: 临时目录创建失败。"""
        self.temporary = tempfile.TemporaryDirectory(prefix='block-decode-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dbc = self.root / 'signals.dbc'
        self.dbc.write_text(DBC, encoding='utf-8')
        self.count = 0

    def write(self, messages: list) -> str:
        """用python-can写一个BLF文件。参数: messages为can.Message列表。返回: 路径文本。异常: 写文件失败。"""
        self.count += 1
        path = self.root / f'log-{self.count}.blf'
        writer = can.BLFWriter(path)
        try:
            for message in messages:
                writer.on_message_received(message)
        finally:
            writer.stop()
        return str(path)

    def frames(self, count: int, *, start: float = START, step: float = 0.001) -> list:
        """一批帧，足够占好几块：四种目标报文，夹着远程帧、另一个通道上的同ID帧和无关报文。

        参数: count为帧数；start为首帧的秒；step为相邻两帧的间隔秒。
        返回: can.Message列表，时间不降。
        异常: 无。
        """
        messages = []
        for index in range(count):
            second = start + step * index
            kind = index % 10
            if kind in (0, 5):
                data = bytes(((index * 7) % 256, (index * 13) % 256))
                messages.append(can.Message(timestamp=second, arbitration_id=256, is_extended_id=False, channel=0, data=data))
            elif kind == 1:
                data = bytes(((index * 3) % 256, (index * 5) % 256, (index >> 8) % 256, index % 256, 0, 0, 0, 0))
                messages.append(can.Message(timestamp=second, arbitration_id=512, is_extended_id=False, channel=0, data=data))
            elif kind == 2:
                selector = (index // 10) % 2
                messages.append(can.Message(timestamp=second, arbitration_id=768, is_extended_id=False, channel=0,
                                            data=bytes((selector, index % 256, (index * 3) % 256, 0, 0, 0, 0, 0))))
            elif kind == 3:
                messages.append(can.Message(timestamp=second, arbitration_id=0x200, is_extended_id=True, channel=0,
                                            data=bytes(((index * 11) % 256, (index * 17) % 256, 0, 0, 0, 0, 0, 0))))
            elif kind == 4 and index % 200 == 4:
                messages.append(can.Message(timestamp=second, arbitration_id=256, is_extended_id=False, channel=0, is_remote_frame=True, dlc=2))
            elif kind == 6:
                # 同一个ID在另一个通道上：不属于这个来源的通道，不参与。
                messages.append(can.Message(timestamp=second, arbitration_id=256, is_extended_id=False, channel=1, data=b'\xFF\xFF'))
            else:
                messages.append(can.Message(timestamp=second, arbitration_id=0x700 + kind, is_extended_id=False, channel=0, data=bytes(8)))
        return messages

    def config(self, files: list, *, processes: int = 1, merge: str | None = None, policy: str | None = None) -> dict:
        """拼一份配置：七个信号、积分与样本统计、一条规则。

        参数: files为BLF路径；processes为读取进程上限；merge为file_merge取值或None；policy为reader.decode_policy或None。
        返回: 配置字典。
        异常: 无。
        """
        source = dict(name='bus', paths=files, dbc_by_channel={'1': str(self.dbc)})
        if merge is not None:
            source['file_merge'] = merge
        if policy is not None:
            source['reader'] = dict(decode_policy=policy)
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
        return dict(config_version=4, dataset=dict(name='block_decode'), sources=[source], signals=signals, calculations=calculations,
                    rules=rules, execution=dict(process_count=processes))

    def run_plan(self, raw: dict, *, blocks: bool) -> tuple:
        """运行一次。

        参数: raw为配置；blocks为是否整块解码。
        返回: (事件行tuple, 结果行tuple, 报错文字或None, 进程内整块解码得到的列块数)。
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
        # 工作进程是另起的进程，开关要经环境变量带过去；主进程里同时改模块常量。
        with patch.dict('os.environ', {'CHRONAXIS_BLOCK_DECODE': '1' if blocks else '0'}), \
                patch.object(text_can_decode, 'BLOCK_DECODE', blocks), patch.object(CANTextDecodeRead, 'block_columns', counted):
            try:
                self.count += 1
                with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=self.root / f'work-{self.count}') as result:
                    events, rows = tuple(result.iter_events()), tuple(result.iter_calculations())
            except Exception as caught:  # noqa: BLE001 - 两种读法的错误要逐字比较
                error = str(caught)
        return events, rows, error, made[0]

    def compare(self, raw: dict, *, in_process: bool = True) -> tuple:
        """两种读法相同。参数: raw为配置；in_process为是否进程内读取（才能数到整块解码的次数）。返回: 逐帧解码的结果。异常: 断言失败。"""
        seen = self.run_plan(raw, blocks=True)
        kept = self.run_plan(raw, blocks=False)
        self.assertEqual(kept[3], 0)
        self.assertEqual(seen[:3], kept[:3])
        if in_process and kept[2] is None:
            self.assertGreater(seen[3], 0)
        return kept

    def test_matches_frame_decode(self):
        """一个与两个文件、三种接续方式、1与2个读取进程：结果行与事件行相同，进程内读取确实发生过整块解码。"""
        first = self.frames(40000)
        second = self.frames(30000, start=START + 39.9995)
        files = [self.write(first), self.write(second)]
        for paths in (files[:1], files):
            for merge in (None, 'move_to_follow'):
                for processes in (1, 2):
                    with self.subTest(files=len(paths), merge=merge, processes=processes):
                        kept = self.compare(self.config(paths, processes=processes, merge=merge), in_process=processes == 1 or len(paths) == 1)
                        self.assertIsNone(kept[2])
                        self.assertGreater(len(kept[0]), 0)
                        self.assertEqual(len(kept[1]), 6)
                        self.assertTrue(all(row.value is not None for row in kept[1]))

    def test_partial_policy_short_frames(self):
        """partial政策下数据比DBC短的帧：落在数据之外的信号这一帧没有值；块内逐帧调用cantools，结果相同。"""
        messages = self.frames(30000)
        for index in range(20001, 30000, 500):
            # 把一些0x200标准帧截成1个字节：Level只有低8位在数据里，Mode、Counter都在数据之外。
            messages[index] = can.Message(timestamp=messages[index].timestamp, arbitration_id=512, is_extended_id=False, channel=0, data=b'\x10')
        kept = self.compare(self.config([self.write(messages)], policy='partial'))
        self.assertIsNone(kept[2])

    def fast_frames(self, count: int, *, start: float = START) -> list:
        """CAN FD帧与经典帧交错：目标报文0x400（24字节CAN FD）、0x100（经典），夹着别的长度的CAN FD帧、不规整的CAN FD帧（10个字节）与目标ID的错误帧。


        参数: count为帧数；start为首帧的秒。返回: can.Message列表，时间不降。异常: 无。"""
        messages = []
        for index in range(count):
            common = dict(timestamp=start + 0.001 * index, is_extended_id=False, channel=0)
            data = bytes((index * (place + 3) + place) % 256 for place in range(64))
            if index % 5 in (0, 3):
                messages.append(can.Message(arbitration_id=0x400, data=data[:24], is_fd=True, bitrate_switch=index % 2 == 0, **common))
            elif index % 5 == 1:
                messages.append(can.Message(arbitration_id=0x100, data=data[:2], **common))
            elif index in (2, 11002):
                messages.append(can.Message(arbitration_id=0x400, is_error_frame=True, **common))
            else:
                messages.append(can.Message(arbitration_id=0x500 + index % 7, data=data[:(64, 8, 0, 12, 48, 10, 1)[index % 7]], is_fd=True, **common))
        return messages

    def test_can_fd_frames(self):
        """目标信号在CAN FD报文上：BLF、由它转成的MF4，单个文件与两个文件，结果与逐帧解码相同，且确实整块解码过。

        真值直接由写进去的数据字节算：Near为第1、2字节（小端，系数0.5），Far为第20至22字节（大端、有符号）。"""
        self.dbc.write_text(FAST_DBC, encoding='utf-8')
        sent = [self.fast_frames(13000), self.fast_frames(12000, start=START + 13.5)]
        first, second = (self.write(messages) for messages in sent)
        copies = [str(convert_can_files([path], self.root / 'mf4', format='mf4', name=Path(path).stem).files[0]) for path in (first, second)]
        for paths, counts in (([first], (1,)), (copies[:1], (1,)), ([first, second], (1, 2)), (copies, (1,)), ([first, copies[1]], (2,))):
            for processes in counts:
                with self.subTest(paths=[Path(path).name for path in paths], processes=processes):
                    raw = self.config(paths, processes=processes)
                    raw['signals'] = [dict(name=name, same_time_policy='last_by_sequence', valid_for='1s', field=dict(frame_id=frame, signal=signal, is_fd=fast))
                                      for name, frame, signal, fast in (('near', '0x400', 'Near', True), ('far', '0x400', 'Far', True), ('current', '0x100', 'Current', False))]
                    raw['calculations'] = [dict(name='area', operation='integral', expr='near * current'), dict(name='far_min', operation='sample_minimum', expr='far'),
                                           dict(name='near_count', operation='sample_count', expr='near'), dict(name='near_max', operation='sample_maximum', expr='near')]
                    kept = self.compare(raw, in_process=processes == 1)
                    self.assertIsNone(kept[2])
                    self.assertGreater(len(kept[0]), 0)
                    values = {row.calculation_id: row.value for row in kept[1]}
                    data = [message.data for messages in sent[:len(paths)] for message in messages if message.arbitration_id == 0x400 and not message.is_error_frame]
                    self.assertEqual((values['near_count'], values['near_max'], values['far_min']),
                                     (len(data), max(int.from_bytes(item[1:3], 'little') for item in data) / 2, min(int.from_bytes(item[20:23], 'big', signed=True) for item in data)))

    def test_can_fd_errors_match(self):
        """目标CAN FD报文的长度与DBC不符、同一个ID先后有CAN FD帧与经典帧：两种读法报出的文字或结果相同。"""
        self.dbc.write_text(FAST_DBC, encoding='utf-8')
        for name, changed in (('short', dict(data=bytes(8), is_fd=True)), ('irregular', dict(data=bytes(10), is_fd=True)), ('classic', dict(data=bytes(8), is_fd=False))):
            with self.subTest(case=name):
                messages = self.fast_frames(13000)
                messages[12000] = can.Message(timestamp=messages[12000].timestamp, arbitration_id=0x400, is_extended_id=False, channel=0, **changed)
                raw = self.config([self.write(messages)])
                raw['signals'] = [dict(name='near', valid_for='1s', field=dict(frame_id='0x400', signal='Near', is_fd=True))]
                raw['calculations'], raw['rules'] = [dict(name='near_max', operation='sample_maximum', expr='near')], []
                kept = self.compare(raw)
                self.assertEqual(kept[2] is None, name == 'classic', kept[2])

    def test_error_frame_before_first_data_frame(self):
        """一个目标ID在文件中段才出现、先来的是错误帧：同一种帧怎样解码由先出现的那一帧确定，错误帧不能参与，否则后面的数据帧都取不到值。"""
        self.dbc.write_text(FAST_DBC, encoding='utf-8')
        for first in (3001, 6001, 9001):
            with self.subTest(first=first):
                messages = self.fast_frames(13000)
                # 样例自带的两条错误帧（第2、11002帧）也换掉：有错误帧的那一块会改为逐帧处理，留着就没有整块解码的块了。
                for index in (2, 11002, *range(1, first, 5)):
                    messages[index] = can.Message(timestamp=messages[index].timestamp, arbitration_id=0x500, is_extended_id=False, channel=0, is_fd=True, data=bytes(8))
                messages[first] = can.Message(timestamp=messages[first].timestamp, arbitration_id=0x100, is_extended_id=False, channel=0, is_error_frame=True)
                raw = self.config([self.write(messages)])
                raw['signals'] = [dict(name=name, valid_for='1s', field=dict(frame_id=frame, signal=signal, is_fd=fast))
                                  for name, frame, signal, fast in (('near', '0x400', 'Near', True), ('current', '0x100', 'Current', False))]
                raw['calculations'], raw['rules'] = [dict(name=name + '_count', operation='sample_count', expr=name) for name in ('near', 'current')], []
                kept = self.compare(raw)
                self.assertIsNone(kept[2])
                counts = {row.calculation_id: row.value for row in kept[1]}
                self.assertEqual(counts, {name + '_count': sum(message.arbitration_id == frame and not message.is_error_frame for message in messages)
                                          for name, frame in (('near', 0x400), ('current', 0x100))})

    def test_first_error_reported(self):
        """绑定没写is_fd（DBC里的CAN FD报文也接受经典帧），同一ID先有长度不符的CAN FD帧、后有经典帧：两处都会报错，报出的是文件里先出现的那一处。

        整块分组时各种帧一起登记帧型；这一块改为逐帧处理时登记要退回，否则会先报后一处。"""
        self.dbc.write_text(FAST_DBC, encoding='utf-8')
        # 前面的0x400换成别的ID：要核对的这一段里，这个绑定是第一次遇到帧（先是写法正确的CAN FD帧）。
        messages = self.fast_frames(13000)
        for message in messages[:11100]:
            message.arbitration_id += message.arbitration_id == 0x400
        for index, fast in ((12000, True), (12100, False)):
            messages[index] = can.Message(timestamp=messages[index].timestamp, arbitration_id=0x400, is_extended_id=False, channel=0, data=bytes(8), is_fd=fast)
        path = self.write(messages)
        for source in (path, str(convert_can_files([path], self.root / 'mf4', format='mf4', name='mixed').files[0])):
            with self.subTest(source=Path(source).suffix):
                raw = self.config([source])
                raw['signals'] = [dict(name='near', valid_for='1s', field=dict(frame_id='0x400', signal='Near'))]
                raw['calculations'], raw['rules'] = [dict(name='near_max', operation='sample_maximum', expr='near')], []
                self.assertIn('length', str(self.compare(raw)[2]))

    def test_errors_match(self):
        """数据长度与DBC不符（strict政策）、目标帧时间回退：出在后面的块里，两种读法报出的文字相同。"""
        cases = {}
        messages = self.frames(30000)
        messages[25000] = can.Message(timestamp=messages[25000].timestamp, arbitration_id=256, is_extended_id=False, channel=0, data=b'\x01')
        cases['length'] = messages
        messages = self.frames(30000)
        messages[26000] = can.Message(timestamp=START + 1.0, arbitration_id=256, is_extended_id=False, channel=0, data=b'\x01\x02')
        cases['time-backwards'] = messages
        for name, content in cases.items():
            with self.subTest(case=name):
                kept = self.compare(self.config([self.write(content)]))
                self.assertIsNotNone(kept[2])

    def test_overlapping_files_error(self):
        """两个文件按先后读、后一个开头早于前一个结尾（strict_validation）：报出的文字相同。"""
        files = [self.write(self.frames(25000)), self.write(self.frames(25000, start=START + 20.0))]
        kept = self.compare(self.config(files, merge='strict_validation'))
        self.assertIsNotNone(kept[2])


if __name__ == '__main__':
    unittest.main()
