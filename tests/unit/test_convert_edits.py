"""CAN-TOOLS-03/C1：转换配置里按信号改写报文原始值（改整个文件、按时间段改）的测试。

2026-12-19 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（与主会话验收数据accept.dbc、a.asc相同），写在临时目录里；BLF由现有的can convert从a.asc写出；
    CAN FD的数据用python-can写一份带一帧32字节FD帧的BLF，另配一份把这个报文标成FD的DBC。
真值依据: 方案第十三节第7小节的手算表M1至M11（主会话先手算；这里逐字节断言，不从程序结果反推），以及方案六.4、六.5与决定第12至14项：
    只有目标信号所占的位变化，其余位、帧数、先后、时间、通道、ID、DLC都不变；没被改的帧与不带改写的转换逐字相同；
    同格式写出时ASC只换数据字节的字符、大小写照原样，BLF只换对象里的数据字节；跨格式与CSV由改后的帧字段生成。
    另覆盖：通道改号同用（改号以后的通道）、按源文件分开写出与切分同用、逐帧套用（apply_frame）与整批套用结果与计数相同、
    CAN FD帧（ASC的CANFD行、BLF的FD对象）、计数器与校验码校正开关的报错（C3起，校正本身见test_frame_protection）、Python参数。
"""

import csv
import io
from contextlib import redirect_stderr, redirect_stdout
import json
from pathlib import Path
import re
import tempfile
import unittest

import numpy as np

import frame_edit_data as data

from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

PV = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}  # M1等用的DBC信号。
BITS = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}  # M7的位段。
FD_DBC = data.DBC_TEXT.replace('VAL_ 485', '''BO_ 1536 FdMsg: 32 ECU
 SG_ FdValue : 200|16@1+ (1,0) [0|65535] "" Vector__XXX

BA_DEF_ BO_ "VFrameFormat" ENUM "StandardCAN","ExtendedCAN","reserved","reserved","reserved","reserved","reserved","reserved","reserved","reserved","reserved","reserved","reserved","reserved","StandardCAN_FD","ExtendedCAN_FD";
BA_DEF_DEF_ "VFrameFormat" "StandardCAN";
BA_ "VFrameFormat" BO_ 1536 14;

VAL_ 485''')  # 另有一个32字节CAN FD报文0x600：FdValue在第25、26字节（Intel 16位）。


def frame_lines(path: Path) -> list:
    """取出ASC文件里的报文行（去掉文件头与日期行）。参数: path (Path): ASC文件。返回: 文字行列表。异常: OSError。"""
    return [line for line in path.read_text(encoding='ascii').splitlines() if re.match(r'^\s*\d+\.\d+ ', line)]


class ConvertEditTests(unittest.TestCase):
    """改写接进转换的写出：逐帧核对改了哪些字节、其余不变。"""

    def setUp(self):
        """建临时目录，写入DBC与ASC，并由a.asc写出一份BLF。参数: 无。返回: None。异常: OSError。"""
        self._directory = tempfile.TemporaryDirectory()
        self.root = Path(self._directory.name)
        data.write_files(self.root)
        self.serial = 0
        convert_can_files([str(self.root / 'a.asc')], self.root / 'blf', name='a', format='blf')
        (self.root / 'a.blf').write_bytes((self.root / 'blf' / 'a.blf').read_bytes())

    def tearDown(self):
        """删除临时目录。参数: 无。返回: None。异常: 无。"""
        self._directory.cleanup()

    def convert(self, edits: 'list | None', *, paths: object = 'a.asc', dbc: 'dict | None' = None, frames: 'dict | None' = None,
                source: 'dict | None' = None, **extra) -> 'ConvertResult':
        """写一份转换配置并运行。

        参数: edits (list | None): outputs.can_frames.edits，None表示不改写；paths (object): 来源的paths；
            dbc (dict | None): dbc_by_channel，None时（有改写时）为{'1': 'accept.dbc'}，空dict表示不写；
            frames (dict | None): 并进outputs.can_frames的其余项；source (dict | None): 并进来源的其余项；extra: 配置顶层的其余项。
        返回: ConvertResult。异常: 运行错误原样传出。
        """
        item = dict(paths=paths, **(source or {}))
        dbc = ({'1': 'accept.dbc'} if edits is not None else {}) if dbc is None else dbc
        if dbc:
            item['dbc_by_channel'] = dbc
        can_frames = {'name': 'out', **(frames or {})}
        if edits is not None:
            can_frames['edits'] = edits
        config = dict(sources=[item], outputs=dict(can_frames=can_frames), **extra)
        self.serial += 1
        path = self.root / f'convert_{self.serial}.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        return convert_can_files(path, self.root / f'out_{self.serial}')

    def differences(self, edited: 'ConvertResult', plain: 'ConvertResult') -> dict:
        """逐行比较改写与不改写的ASC输出。参数: edited (ConvertResult): 改写后的转换；plain (ConvertResult): 不改写的转换。
        返回: {行时间文字: 改后的行}，只含不同的行；行数不同时断言失败。异常: 断言失败。"""
        after, before = frame_lines(edited.files[0]), frame_lines(plain.files[0])
        self.assertEqual(len(after), len(before))
        return {line.split()[0]: line for line, old in zip(after, before) if line != old}

    def data_of(self, line: str) -> str:
        """取一行报文的数据字节。参数: line (str): ASC报文行。返回: 例如'A0 0F 83 FF A0 41 50 91'。异常: 无。"""
        parts = line.split()
        return ' '.join(parts[6:6 + int(parts[5], 16)])

    def test_m1_whole_file(self):
        """M1：PackVoltage写400改整个文件——通道1的0x1E5五帧第0、1字节变成A0 0F（3.5秒短帧也是），通道2那一帧不变，其余行逐字相同；
        校验码保持原值。摘要：命中5帧、改了5帧；转换记录里有提醒。参数: 无。返回: None。异常: 断言失败。"""
        plain, edited = self.convert(None), self.convert([{'field': PV, 'value': 400}])
        changed = self.differences(edited, plain)
        self.assertEqual({key: self.data_of(line) for key, line in changed.items()},
                         {'0.000000': 'A0 0F 83 FF A0 41 50 91', '1.000000': 'A0 0F 83 FF A1 41 51 8E', '2.000000': 'A0 0F 83 FF A2 41 52 8B',
                          '3.000000': 'A0 0F 83 FF A7 41 53 84', '3.500000': 'A0 0F 83 FF'})
        frames = edited.details['edits'][0]['frames']
        self.assertEqual((frames['hit'], frames['changed'], frames['unchanged'], frames['too_short']), (5, 5, 0, 0))
        record = edited.record.read_text(encoding='utf-8')
        self.assertIn('checksums may no longer match', record)
        self.assertIn('edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0)', record)
        # 行的其余文字不动：只有那几个数据字节的字符不同。
        before = {line.split()[0]: line for line in frame_lines(plain.files[0])}
        self.assertEqual(changed['0.000000'], before['0.000000'].replace('AC 0F', 'A0 0F', 1))

    def test_m2_m3_ranges_and_override(self):
        """M2：配ranges [a.asc@1, a.asc@3)只改1秒、2秒两帧；M3：先整个文件写400、再从2秒到4秒写500——0、1秒是A0 0F，2、3、3.5秒是88 13，
        摘要写出第一条有3帧被后一条覆盖。参数: 无。返回: None。异常: 断言失败。"""
        plain = self.convert(None)
        edited = self.convert([{'field': PV, 'value': 400, 'ranges': [{'start': 'a.asc@1', 'end': 'a.asc@3'}]}])
        self.assertEqual(sorted(self.differences(edited, plain)), ['1.000000', '2.000000'])
        edited = self.convert([{'field': PV, 'value': 400}, {'field': PV, 'value': 500, 'ranges': [{'start': 'a.asc@2', 'end': 'a.asc@4'}]}])
        changed = {key: self.data_of(line)[:5] for key, line in self.differences(edited, plain).items()}
        self.assertEqual(changed, {'0.000000': 'A0 0F', '1.000000': 'A0 0F', '2.000000': '88 13', '3.000000': '88 13', '3.500000': '88 13'})
        self.assertEqual(edited.details['edits'][0]['frames']['overridden'], 3)
        self.assertEqual(edited.details['edits'][1]['frames']['overridden'], 0)

    def test_m4_value_table(self):
        """M4：Mode写Charging——0、2、3秒第4字节由A0、A2、A7变成A1；1秒原来就是A1不算改；3.5秒短帧不改。
        摘要：命中5帧，改了3帧，原值已相同1帧，帧太短1帧。参数: 无。返回: None。异常: 断言失败。"""
        plain, edited = self.convert(None), self.convert([{'field': {'frame_id': '0x1E5', 'signal': 'Mode'}, 'value': 'Charging'}])
        changed = {key: self.data_of(line) for key, line in self.differences(edited, plain).items()}
        self.assertEqual(changed, {'0.000000': 'AC 0F 83 FF A1 41 50 91', '2.000000': 'AE 0F 83 FF A1 41 52 8B',
                                   '3.000000': 'AF 0F 83 FF A1 41 53 84'})
        frames = edited.details['edits'][0]['frames']
        self.assertEqual((frames['hit'], frames['changed'], frames['unchanged'], frames['too_short']), (5, 3, 1, 1))

    def test_m5_two_signals_motorola(self):
        """M5：VehSpd写100与Torque写50——VCU1七帧都变成27 10 90 64 00 00 0j cc，j是原计数0至6，cc是原校验码。参数: 无。返回: None。异常: 断言失败。"""
        plain = self.convert(None)
        edited = self.convert([{'field': {'frame_id': '0x2AE', 'signal': 'VehSpd'}, 'value': 100},
                               {'field': {'frame_id': '0x2AE', 'signal': 'Torque'}, 'value': 50}])
        changed = [self.data_of(line) for line in self.differences(edited, plain).values()]
        self.assertEqual(changed, [f'27 10 90 64 00 00 0{n} {cc}' for n, cc in enumerate(('56', '50', '4A', '44', '3E', '38', '32'))])

    def test_m6_m7_multiplexed_and_bits(self):
        """M6：ValueA写4661——0.1秒那帧00 34 12…变成00 35 12…；2.1秒原来就是不算改；1.1秒（Page=1）、3.1秒（Page=2）不属于这个分支。
        摘要：改了1帧，原值已相同1帧，不属于这个分支2帧。M7：位段（不配DBC）写40——0.6秒那帧变成00 00 00 00 03 20 00 00，2.6秒原来就是。
        参数: 无。返回: None。异常: 断言失败。"""
        plain = self.convert(None)
        edited = self.convert([{'field': {'frame_id': '0x3E8', 'signal': 'ValueA'}, 'value': 4661}])
        self.assertEqual({key: self.data_of(line) for key, line in self.differences(edited, plain).items()},
                         {'0.100000': '00 35 12 00 00 00 00 00'})
        frames = edited.details['edits'][0]['frames']
        self.assertEqual((frames['changed'], frames['unchanged'], frames['other_branch']), (1, 1, 2))
        edited = self.convert([{'field': {'channel': 1, 'frame_id': '0x7E8', 'bits': BITS}, 'value': 40}], dbc={})
        self.assertEqual({key: self.data_of(line) for key, line in self.differences(edited, plain).items()},
                         {'0.600000': '00 00 00 00 03 20 00 00'})
        frames = edited.details['edits'][0]['frames']
        self.assertEqual((frames['changed'], frames['unchanged']), (1, 1))
        # 位段改写的说明里位置只写一遍。
        text = edited.details['edits'][0]['text']
        self.assertEqual(text.count('bytes 4-5'), 1)

    def test_m8_overlap(self):
        """M8：PackVoltage与一条位段（0x1E5第0字节）同时改，检查配置时报错：两条改写的位重叠；什么文件也不写。
        同一信号写两条、多路复用不同分支的两个信号（ValueA与ValueB位置重叠）不报错。参数: 无。返回: None。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            self.convert([{'field': PV, 'value': 400}, {'field': {'frame_id': '0x1E5', 'bits': {'byte': 0}}, 'raw': 1}])
        self.assertEqual(caught.exception.path, '$.outputs.can_frames.edits[1].field')
        self.assertIn('change overlapping bits of frames 0x1E5 on channel 1', caught.exception.message)
        self.assertFalse((self.root / f'out_{self.serial}').exists())
        self.convert([{'field': PV, 'value': 400}, {'field': PV, 'raw': 1}])
        self.convert([{'field': {'frame_id': '0x3E8', 'signal': 'ValueA'}, 'value': 1}, {'field': {'frame_id': '0x3E8', 'signal': 'ValueB'}, 'value': 2}])

    def test_m9_other_formats(self):
        """M9：M1的改写写成BLF、原始报文CSV，另用a.blf作输入写BLF：用can decode解回来，PackVoltage五次都是400，其余信号与原文件解出来的相同；
        原始报文CSV只有0x1E5那五行的数据列不同。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.can_decode import decode_can_files

        def decoded(path: Path) -> dict:
            """把一份报文文件解成“表头→取值列表”。参数: path (Path): 报文文件。返回: dict。异常: 运行错误。"""
            config = dict(sources=[dict(paths=str(path), dbc_by_channel={'1': str(self.root / 'accept.dbc')})], outputs=dict(decoded_csv=dict(name='d')))
            self.serial += 1
            target = self.root / f'decode_{self.serial}.json'
            target.write_text(json.dumps(config), encoding='utf-8')
            result = decode_can_files(target, self.root / f'dec_{self.serial}')
            with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
                table = list(csv.reader(stream))
            return {head: [row[index] for row in table[1:] if row[index]] for index, head in enumerate(table[0]) if head != 'seconds'}

        original = decoded(self.root / 'a.asc')
        expected = dict(original, **{'PackVoltage(1,BMS_Status,accept.dbc)': ['400'] * 5})
        for paths, form in (('a.asc', 'blf'), ('a.blf', 'blf'), ('a.blf', 'asc')):
            with self.subTest(paths=paths, form=form):
                edited = self.convert([{'field': PV, 'value': 400}], paths=paths, frames=dict(format=form))
                self.assertEqual(decoded(edited.files[0]), expected)
        plain = self.convert(None, frames=dict(format='csv'))
        edited = self.convert([{'field': PV, 'value': 400}], frames=dict(format='csv'))
        after = edited.files[0].read_text(encoding='gbk').splitlines()
        before = plain.files[0].read_text(encoding='gbk').splitlines()
        changed = [(old, new) for old, new in zip(before, after) if old != new]
        self.assertEqual(len(after), len(before))
        self.assertEqual(len(changed), 5)
        self.assertTrue(all(new.split(',')[8].startswith('A0 0F 83 FF') and old.split(',')[:8] == new.split(',')[:8] for old, new in changed))

    def test_m10_m11_cut_and_lowercase(self):
        """M10：M1的改写另写顶层ranges只写出[1, 3)秒：写出10帧，其中1秒、2秒的0x1E5是改过的。
        M11：输入的数据字节是小写时，被改的字节也写成小写a0 0f，行里其余文字不变。参数: 无。返回: None。异常: 断言失败。"""
        edited = self.convert([{'field': PV, 'value': 400}], ranges=[{'start': 'a.asc@1', 'end': 'a.asc@3'}])
        lines = frame_lines(edited.files[0])
        self.assertEqual(len(lines), 10)
        self.assertEqual([self.data_of(line)[:5] for line in lines if ' 1E5 ' in line], ['A0 0F', 'A0 0F'])
        text = '\n'.join(re.sub(r'(d \d )([0-9A-F ]+)$', lambda found: found[1] + found[2].lower(), line)
                         for line in data.ASC_TEXT.splitlines()) + '\n'
        (self.root / 'lower.asc').write_text(text, encoding='ascii')
        plain, edited = self.convert(None, paths='lower.asc'), self.convert([{'field': PV, 'value': 400}], paths='lower.asc')
        changed = self.differences(edited, plain)
        before = {line.split()[0]: line for line in frame_lines(plain.files[0])}
        self.assertEqual(changed['0.000000'], before['0.000000'].replace('ac 0f', 'a0 0f', 1))
        self.assertEqual(self.data_of(changed['3.500000']), 'a0 0f 83 ff')

    def test_channel_map_split_and_pieces(self):
        """与通道改号、按源文件分开写出、切分同用：b.asc改记为通道3、只给通道3配DBC，改写只作用于b.asc里的帧（改号以后的通道）；
        两个文件分开写出并按4帧一份切开时，所有输出里的0x1E5都改了、其余行与不改写时相同。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'b.asc').write_text(data.ASC_TEXT.replace('03:59:06.000 pm', '03:59:16.000 pm'), encoding='ascii')
        paths = ['a.asc', {'path': 'b.asc', 'channel_map': {'1': 3}}]
        merged = dict(split=False)
        plain = self.convert(None, paths=paths, frames=merged)
        edited = self.convert([{'field': PV, 'value': 400}], paths=paths, dbc={'3': 'accept.dbc'}, frames=merged)
        changed = self.differences(edited, plain)
        self.assertEqual(sorted(changed), ['10.000000', '11.000000', '12.000000', '13.000000', '13.500000'])
        self.assertTrue(all(line.split()[1] == '3' for line in changed.values()))
        # 分开写出并切分：把各输出文件的报文行接起来比较。
        pieces = dict(pieces=dict(frames=4), name='{source}_{piece}')
        plain = self.convert(None, paths=['a.asc', 'b.asc'], frames=pieces)
        edited = self.convert([{'field': PV, 'value': 400}], paths=['a.asc', 'b.asc'], frames=pieces)
        self.assertEqual([path.name for path in edited.files], [path.name for path in plain.files])
        after = [line for path in edited.files for line in frame_lines(path)]
        before = [line for path in plain.files for line in frame_lines(path)]
        self.assertEqual(len(after), len(before))
        different = [(old, new) for old, new in zip(before, after) if old != new]
        self.assertEqual(len(different), 10)
        self.assertTrue(all(' 1E5 ' in new and self.data_of(new).startswith('A0 0F') and new.split()[1] == '1' for _, new in different))

    def test_frame_and_batch_paths_agree(self):
        """逐帧路径（apply_frame，在原帧对象上改）与整批路径（apply_batch）给出相同的数据与相同的计数。参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.legacy.records import LegacyRawFrame
        from chronaxis.planning.frame_signals import load_dbc_channels
        from chronaxis.results.direct_frames import FrameBatch, FrameColumns, KIND_DATA
        from chronaxis.results.frame_edit import FrameEditSet, read_edits
        dbcs = load_dbc_channels({'1': 'accept.dbc'}, self.root, '$')
        requests = read_edits([{'field': PV, 'value': 400}, {'field': {'frame_id': '0x1E5', 'signal': 'Mode'}, 'value': 'Charging'},
                               {'field': {'frame_id': '0x3E8', 'signal': 'ValueA'}, 'value': 4661},
                               {'field': {'channel': 1, 'frame_id': '0x7E8', 'bits': BITS}, 'value': 40}], '$', dbcs)
        rows = []
        for line in data.ASC_TEXT.splitlines():
            found = re.match(r'\s+([\d.]+) (\d)\s+([0-9A-F]+)\s+Rx\s+d (\d) (.*)$', line)
            if found:
                rows.append((round(float(found[1]) * 1e9), int(found[2]), int(found[3], 16), bytes.fromhex(found[5])))
        frames = [LegacyRawFrame(stamp / 1e9, ident, False, False, False, channel - 1, len(payload), payload, False, True, False, False)
                  for stamp, channel, ident, payload in rows]
        by_frame = FrameEditSet(requests)
        edited = [by_frame.apply_frame(frame, channel, stamp, stamp) for frame, (stamp, channel, _, _) in zip(frames, rows)]
        data_matrix = np.zeros((len(rows), 8), dtype=np.uint8)
        for index, (_, _, _, payload) in enumerate(rows):
            data_matrix[index, :len(payload)] = np.frombuffer(payload, dtype=np.uint8)
        columns = FrameColumns(np.array([row[1] for row in rows], dtype=np.uint32), np.array([row[2] for row in rows], dtype=np.uint32),
                               np.zeros(len(rows), dtype=np.uint8), np.array([len(row[3]) for row in rows], dtype=np.uint8), data_matrix)
        stamps = np.array([row[0] for row in rows], dtype=np.int64)
        by_batch = FrameEditSet(requests)
        batch = by_batch.apply_batch(FrameBatch(stamps, np.full(len(rows), KIND_DATA, dtype=np.uint8), columns=columns), stamps, stamps, None)
        self.assertEqual([bytes(frame.data) for frame in edited],
                         [bytes(batch.columns.data[index, :len(rows[index][3])]) for index in range(len(rows))])
        self.assertEqual([item.record() for item in by_frame.stats], [item.record() for item in by_batch.stats])

    def test_can_fd(self):
        """CAN FD帧：32字节FD报文0x600的FdValue（第25、26字节）写0x1234——BLF写BLF（FD对象里换数据字节）、BLF写ASC（由帧字段生成CANFD行）、
        ASC写ASC（CANFD行里只换那两个数据字节的字符），解回来都是4660，其余字节不变。参数: 无。返回: None。异常: 断言失败。"""
        import can
        (self.root / 'fd.dbc').write_text(FD_DBC, encoding='ascii')
        payload = bytes(range(32))
        with can.BLFWriter(str(self.root / 'fd.blf')) as writer:
            writer.on_message_received(can.Message(timestamp=1783094346.0, arbitration_id=0x1E5, data=bytes.fromhex('AC0F83FFA0415091'), channel=0, is_extended_id=False))
            writer.on_message_received(can.Message(timestamp=1783094346.5, arbitration_id=0x600, data=payload, is_fd=True, bitrate_switch=True, channel=0,
                                                     is_extended_id=False))
        edits = [{'field': {'frame_id': '0x600', 'signal': 'FdValue'}, 'raw': 0x1234}]
        expected = payload[:25] + bytes([0x34, 0x12]) + payload[27:]
        source = dict(time=dict(time_type='absolute', unit='s', timezone='+08:00'))

        def fd_data(path: Path) -> bytes:
            """读出文件里0x600那一帧的数据。参数: path (Path): BLF或ASC文件。返回: bytes。异常: 读不到时断言失败。"""
            reader = can.BLFReader(str(path)) if path.suffix == '.blf' else can.ASCReader(str(path))
            with reader:
                found = [bytes(message.data) for message in reader if message.arbitration_id == 0x600]
            self.assertEqual(len(found), 1)
            return found[0]

        blf = self.convert(edits, paths='fd.blf', dbc={'1': 'fd.dbc'}, frames=dict(format='blf'), source=source)
        self.assertEqual(fd_data(blf.files[0]), expected)
        asc = self.convert(edits, paths='fd.blf', dbc={'1': 'fd.dbc'}, frames=dict(format='asc'), source=source)
        self.assertEqual(fd_data(asc.files[0]), expected)
        plain = self.convert(None, paths='fd.blf', frames=dict(format='asc'), source=source)
        (self.root / 'fd.asc').write_bytes(plain.files[0].read_bytes())
        again = self.convert(edits, paths='fd.asc', dbc={'1': 'fd.dbc'})
        self.assertEqual(fd_data(again.files[0]), expected)
        changed = [(old, new) for old, new in zip(frame_lines(plain.files[0]), frame_lines(again.files[0])) if old != new]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0][1], changed[0][0].replace(' 19 1a ', ' 34 12 ', 1).replace(' 19 1A ', ' 34 12 ', 1))

    def test_correction_switch_and_python_arguments(self):
        """校正的开关（C3起）：fix_counter_checksum: true却没写protection、写了protection而开关不是true时都报错，false照常写出；
        改写的ranges不写段名；convert_can_files的Python参数dbc_by_channel与edits和配置文件相同，报错位置写参数名。
        参数: 无。返回: None。异常: 断言失败。"""
        for extra, text in ((dict(fix_counter_checksum=True), 'fix_counter_checksum: true needs protection'),
                            (dict(protection=[]), 'protection is only used when fix_counter_checksum is true')):
            with self.subTest(extra=list(extra)):
                with self.assertRaises(PlanValidationError) as caught:
                    self.convert([{'field': PV, 'value': 400}], frames=extra)
                self.assertEqual(caught.exception.path, '$.outputs.can_frames.protection')
                self.assertIn(text, caught.exception.message)
        self.convert([{'field': PV, 'value': 400}], frames=dict(fix_counter_checksum=False))
        with self.assertRaises(PlanValidationError) as caught:
            self.convert([{'field': PV, 'value': 400, 'ranges': [{'name': 'x', 'start': 'a.asc@1', 'end': 'a.asc@2'}]}])
        self.assertEqual(caught.exception.path, '$.outputs.can_frames.edits[0].ranges[0].name')
        by_file = self.convert([{'field': PV, 'value': 400}])
        by_arguments = convert_can_files([str(self.root / 'a.asc')], self.root / 'python', name='out',
                                         dbc_by_channel={'1': str(self.root / 'accept.dbc')}, edits=[{'field': PV, 'value': 400}])
        self.assertEqual(by_arguments.files[0].read_bytes(), by_file.files[0].read_bytes())
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files([str(self.root / 'a.asc')], self.root / 'python2', name='out',
                              dbc_by_channel={'1': str(self.root / 'accept.dbc')}, edits=[{'field': PV, 'value': 400.05}])
        self.assertEqual(caught.exception.path, 'edits[0].value')

    def test_command_line_summary(self):
        """命令行：带改写的转换配置照常写出，摘要逐条列出改写与计数并提醒校验码没有重算；--json的details里有同样的字段。
        参数: 无。返回: None。异常: 断言失败。"""
        config = dict(sources=[dict(paths='a.asc', dbc_by_channel={'1': 'accept.dbc'})],
                      outputs=dict(can_frames=dict(name='out', edits=[{'field': {'frame_id': '0x1E5', 'signal': 'Mode'}, 'value': 'Charging'}])))
        (self.root / 'm4.json').write_text(json.dumps(config), encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['can', 'convert', str(self.root / 'm4.json'), '--output', str(self.root / 'cli')])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn('5 frames hit, 3 changed, 1 already had the value, 1 too short', out.getvalue())
        self.assertIn('checksums may no longer match', out.getvalue())
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(self.root / 'm4.json'), '--output', str(self.root / 'cli2'), '--json']), 0)
        frames = json.loads(printed.getvalue())['details']['edits'][0]['frames']
        self.assertEqual((frames['hit'], frames['changed'], frames['unchanged'], frames['too_short']), (5, 3, 1, 1))


if __name__ == '__main__':
    unittest.main()
