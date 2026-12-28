"""CAN-TOOLS-04/C1：按内置波形改写（results.frame_edit_wave）——正弦、方波、锯齿、指数、噪声的取值、取整、计数与配置检查。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）：VehSpd（0x2AE，系数0.01）的7帧在0.25至3.25秒、每0.5秒一帧，PackVoltage（0x1E5，系数0.1）
    在0、1、2、3秒与3.5秒的短帧里；随机对照另用test_frame_edit_points里的合成DBC（Intel与Motorola、有符号与无符号、64位、浮点、带无效码）。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第30小节的手算表W1至W8逐字节断言；W9与本文件里逐帧的参考做法对照——pulse、saw用分数、
    sine、exp用Python的math、noise用numpy的PCG64(seed).random_raw与math，都照第29小节的式子写，不调用被测代码。
覆盖: 五种波形，phase、duty、rise，origin的两种起点，越界报错与饱和，噪声的次序（几个通道、几段交错、分几批、逐帧）与种子，说明与摘要，配置写错时的位置与改法。
"""

import io
import json
import math
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
import random
import unittest


import edit_points_reference as reference
from convert_edit_case import BMS, MODE, PV, ConvertEditCase, frame_lines, original
from edit_run_case import EditRunCase, exact_value, float_value, noise_values
from test_frame_edit_points import LAYOUTS, ORIGIN, SECOND

from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.frame_edit import FrameEditSet, read_edits
from chronaxis.results.frame_edit_points import _INT64
from chronaxis.results.frame_edit_wave import KINDS

SPEED = {'frame_id': '0x2AE', 'signal': 'VehSpd'}  # 第0、1字节，Motorola无符号16位，系数0.01，范围0至655.35 km/h。
SINE = {'type': 'sine', 'offset': 20, 'amplitude': 10, 'period': '2s'}  # W1。
PULSE = {'type': 'pulse', 'low': 10, 'high': 30, 'period': '1s'}  # W2。
SAW = {'type': 'saw', 'low': 0, 'high': 40, 'period': '2s'}  # W3。
DECAY = {'type': 'exp', 'from': 400, 'to': 300, 'tau': '1s'}  # W4。
UNIFORM = {'type': 'noise', 'min': 350, 'max': 420, 'seed': 7}  # W5均匀。
NORMAL = {'type': 'noise', 'mean': 400, 'sigma': 2, 'seed': 7}  # W5正态。


class ConvertWaveTests(ConvertEditCase):
    """整条转换：手算的用例、说明与摘要、配置检查。"""

    def wave(self, field: dict, wave: dict, **options) -> dict:
        """一条波形改写。参数: field (dict): 要改的信号；wave (dict): 波形；options: overflow、origin等。返回: 改写。异常: 无。"""
        return dict(field=field, wave=wave, **options)

    def test_w1_sine(self):
        """W1：正弦的7个码2707、2707、1293、1293、2707、2707、1293；phase: 90时变成余弦。参数: 无。返回: None。异常: 断言失败。"""
        high, low = '0A 93', '05 0D'
        record = self.check([self.wave(SPEED, SINE)], '2AE', self.speeds((high, high, low, low, high, high, low)), hit=7, changed=7)
        # 20＋7.0710678 km/h是码2707.10678，取2707，差0.10678；另一边1292.89322取1293，差同样大。
        self.assertEqual(record['written'], {'minimum': 12.93, 'maximum': 27.07, 'text': '12.93 km/h to 27.07 km/h'})
        self.assertAlmostEqual(record['max_rounding']['code'], 10 * math.sqrt(2) * 50 - 707, places=9)
        self.check([self.wave(SPEED, dict(SINE, phase=90))], '2AE', self.speeds((high, low, low, high, high, low, low)), hit=7, changed=7)
        # 正弦恰好落在整码上时，浮点计算的尾数（约1e-13个码）不写出来，最大取整误差按0写（CAN-TOOLS-04/E3）。
        exact = dict(type='sine', offset=50, amplitude=20, period='2s', phase=45)  # 0.25、0.75、1.25、1.75秒是70、50、30、50 km/h。
        record = self.check([self.wave(SPEED, exact)], '2AE', self.speeds(('1B 58', '13 88', '0B B8', '13 88', '1B 58', '13 88', '0B B8')), hit=7, changed=7)
        self.assertEqual(record['max_rounding'], {'value': 0.0, 'code': 0.0, 'text': '0 km/h (0 code)'})

    def test_w2_pulse(self):
        """W2：方波从3000开始与1000交替；phase: 90时x恰好是0.5的帧不小于duty，取low，从1000开始；时长也可以写成秒数。参数: 无。返回: None。异常: 断言失败。"""
        high, low = '0B B8', '03 E8'
        record = self.check([self.wave(SPEED, PULSE)], '2AE', self.speeds((high, low) * 3 + (high,)), hit=7, changed=7)
        self.assertEqual((record['max_rounding']['code'], record['written']['text']), (0.0, '10 km/h to 30 km/h'))
        self.check([self.wave(SPEED, dict(PULSE, period=1, phase=90))], '2AE', self.speeds((low, high) * 3 + (low,)), hit=7, changed=7)
        # 占空比0.25：x为0.25与0.75，都不小于0.25，全取low。
        self.check([self.wave(SPEED, dict(PULSE, duty=0.25))], '2AE', self.speeds((low,) * 7), hit=7, changed=7)

    def test_w3_saw(self):
        """W3：三角波的码1000、3000、3000、1000、1000、3000、3000；rise: 1时为500、1500、2500、3500、500、1500、2500；rise: 0时反过来纯下降。
        参数: 无。返回: None。异常: 断言失败。"""
        low, high = '03 E8', '0B B8'
        self.check([self.wave(SPEED, SAW)], '2AE', self.speeds((low, high, high, low, low, high, high)), hit=7, changed=7)
        rising = ('01 F4', '05 DC', '09 C4', '0D AC')
        self.check([self.wave(SPEED, dict(SAW, rise=1))], '2AE', self.speeds(rising + rising[:3]), hit=7, changed=7)
        self.check([self.wave(SPEED, dict(SAW, rise=0))], '2AE', self.speeds(rising[::-1] + rising[:0:-1]), hit=7, changed=7)

    def test_w4_w6_exponential(self):
        """W4：从400趋近300的码4000、3368、3135、3050，3.5秒的短帧3030；W6：origin: range从1秒起，1秒4000、2秒3368、3秒3135、3.5秒3082，0秒不命中。
        参数: 无。返回: None。异常: 断言失败。"""
        heads = ('A0 0F', '28 0D', '3F 0C', 'EA 0B', 'D6 0B')
        record = self.check([self.wave(PV, DECAY)], '1E5', self.voltages(dict(zip(BMS, heads))), hit=5, changed=5)
        self.assertEqual(record['written']['text'], '303 V to 400 V')
        self.check([self.wave(PV, DECAY, origin='range')], '1E5', self.voltages(dict(zip(BMS[1:], ('A0 0F', '28 0D', '3F 0C', '0A 0C')))), spans=((1, 10),), hit=4, changed=4)
        # 两个时间段各自从头开始：3.5秒的t是0.5秒，300＋100×0.60653＝360.653，码3607。
        self.check([self.wave(PV, DECAY, origin='range')], '1E5', self.voltages({BMS[0]: 'A0 0F', BMS[1]: '28 0D', BMS[3]: 'A0 0F', BMS[4]: '17 0E'}),
                   spans=((0, 1.5), (3, 10)), hit=4, changed=4)

    def test_w5_noise(self):
        """W5：均匀与正态噪声各帧的码与照PCG64(7)另算的相同；同一配置跑两次输出相同，换种子不同；不写取整误差。省略seed见test_noise_default_seed。
        参数: 无。返回: None。异常: 断言失败。"""
        for wave in (UNIFORM, NORMAL):
            with self.subTest(wave=wave):
                codes = [round((Fraction(value)) / Fraction('0.1')) for value in noise_values(wave, 5)]
                heads = {time: code.to_bytes(2, 'little').hex(' ').upper() for time, code in zip(BMS, codes)}
                record = self.check([self.wave(PV, wave)], '1E5', self.voltages(heads), hit=5, changed=5)
                self.assertIsNone(record['max_rounding'])
                self.assertEqual((record['written']['minimum'], record['written']['maximum']), (min(codes) / 10, max(codes) / 10))
                first, second, other = (self.convert([self.wave(PV, dict(wave, seed=seed))]).files[0].read_bytes() for seed in (7, 7, 8))
                self.assertEqual(first, second)
                self.assertNotEqual(first, other)

    def test_noise_default_seed(self):
        """省略seed时用这条改写在摘要里的序号当种子（CAN-TOOLS-04/E3）：给电压、电流各加一条省略seed的噪声，两条写出的数不同，
        分别等于照PCG64(1)、PCG64(2)另算的值，摘要写出seed 1、seed 2；前面有一条取值文件展开成两条时序号顺延；明写同一个seed的两条用同一组数。
        参数: 无。返回: None。异常: 断言失败。"""
        plain = {key: value for key, value in UNIFORM.items() if key != 'seed'}
        other = {'type': 'noise', 'min': -50, 'max': 50}  # 电流（系数0.1，有符号）的噪声，同样省略seed。
        current = {'frame_id': '0x1E5', 'signal': 'PackCurrent'}
        result = self.convert([self.wave(PV, plain), dict(field=current, wave=other)])
        rows = [line.split() for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']]
        voltages = [int(row[7] + row[6], 16) for row in rows]
        currents = [int.from_bytes(bytes.fromhex(row[8] + row[9]), 'little', signed=True) for row in rows]
        self.assertEqual(voltages, [round(Fraction(value) / Fraction('0.1')) for value in noise_values(plain, len(rows), 1)])
        self.assertEqual(currents, [round(Fraction(value) / Fraction('0.1')) for value in noise_values(other, len(rows), 2)])
        self.assertNotEqual(noise_values(plain, 3, 1), noise_values(plain, 3, 2))
        texts = [item['text'] for item in result.details['edits']]
        self.assertIn('seed 1)', texts[0])
        self.assertIn('seed 2)', texts[1])
        # 明写的seed不按序号：两条都写seed: 7时，第二条与只写一条时的第一条相同。
        twice = self.convert([self.wave(PV, UNIFORM), dict(field=current, wave=dict(other, seed=7))])
        rows = [line.split() for line in frame_lines(twice.files[0]) if line.split()[1:3] == ['1', '1E5']]
        self.assertEqual([int.from_bytes(bytes.fromhex(row[8] + row[9]), 'little', signed=True) for row in rows],
                         [round(Fraction(value) / Fraction('0.1')) for value in noise_values(dict(other, seed=7), len(rows))])
        # 取值文件展开的各条算在序号里：表有两列时，后面那条噪声是edit 3，用PCG64(3)。
        table = self.root / 'two.csv'
        table.write_text('seconds,"Mode(1,BMS_Status,accept.dbc)",seconds,"Temp(1,BMS_Status,accept.dbc)"\n0,1,0,25\n', encoding='utf-8')
        later = self.convert([{'table': str(table)}, self.wave(PV, plain)])
        self.assertEqual(len(later.details['edits']), 3)
        self.assertIn('seed 3)', later.details['edits'][2]['text'])
        rows = [line.split() for line in frame_lines(later.files[0]) if line.split()[1:3] == ['1', '1E5']]
        self.assertEqual([int(row[7] + row[6], 16) for row in rows], [round(Fraction(value) / Fraction('0.1')) for value in noise_values(plain, len(rows), 3)])

    def test_noise_order(self):
        """噪声按写出的先后给命中的帧编号：两个通道的同一个信号合在一起编；不在时间段里的帧不占号；写成BLF时值相同；
        顶层ranges截出的每一段各自从第0个数开始（分批与交错见WaveReferenceTests）。参数: 无。返回: None。异常: 断言失败。"""
        dbc = {str(channel): str(self.root / 'accept.dbc') for channel in (1, 2)}

        def run(folder: str, edit: dict, name: str = 'o', **options) -> 'ConvertResult':
            """转换一次。参数: folder (str): 结果目录名；edit (dict): 改写；name (str): 输出文件名；options: convert_can_files的其余参数。返回: ConvertResult。异常: 运行错误。"""
            return convert_can_files([str(self.root / 'a.asc')], self.root / folder, name=name, dbc_by_channel=dbc, edits=[edit], **options)

        def codes(result: 'ConvertResult', index: int = 0) -> list:
            """读出0x1E5各帧第0、1字节的码。参数: result (ConvertResult): 转换结果；index (int): 第几个文件。返回: [(通道, 码), ...]，按写出先后。异常: 无。"""
            rows = [line.split() for line in frame_lines(result.files[index]) if line.split()[2].upper() == '1E5']
            return [(int(row[1]), int(row[7] + row[6], 16)) for row in rows]
        expected = [round(Fraction(value) / Fraction('0.1')) for value in noise_values(UNIFORM, 6)]
        both = run('both', self.wave(PV, UNIFORM))
        # 通道1的0秒、通道2的0.4秒、通道1的1、2、3、3.5秒。
        self.assertEqual(codes(both), list(zip((1, 2, 1, 1, 1, 1), expected)))
        self.assertEqual(both.details['edits'][0]['frames']['changed'], 6)
        ranged = run('ranged', dict(self.wave(PV, UNIFORM), ranges=[{'start': 'a.asc@0.3', 'end': 'a.asc@1.5'}, {'start': 'a.asc@3'}]))
        self.assertEqual([code for _, code in codes(ranged)][1:3] + [code for _, code in codes(ranged)][4:], expected[:4])
        pieces = run('pieces', self.wave(PV, UNIFORM), name='{range}', ranges=[{'name': 'p', 'start': 'a.asc@0', 'end': 'a.asc@1.5'}, {'name': 'q', 'start': 'a.asc@2'}])
        self.assertEqual([[code for _, code in codes(pieces, index)] for index in (0, 1)], [expected[:3], expected[:3]])
        back = run('blf', self.wave(PV, UNIFORM), format='blf')
        again = convert_can_files([str(back.files[0])], self.root / 'back', name='o', format='asc')
        self.assertEqual(codes(again), codes(both))

    def test_w7_out_of_range(self):
        """W7：正弦超过DBC最大值655.35：overflow省略时整次失败、什么也不留，说明写出第几条、时刻、值与允许的码；clamp时超出的帧写最大码65535并计数。
        落在取值表标为无效的码上也算越界。参数: 无。返回: None。异常: 断言失败。"""
        wave = dict(SINE, offset=650)
        config = self.config([self.wave(SPEED, wave)])
        output = self.root / f'out_{self.serial}'
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(output)]), 1)
        self.assertIn('edit 1: at 0.25 s the wave gives 657.071068 km/h (code 65707), which is outside the DBC range of VehSpd, 0 to 655.35; '
                      'the codes that can be written are 0 to 65535. Correct the wave, or write overflow: clamp to write the nearest one', printed.getvalue())
        self.assertFalse(output.exists() and any(output.iterdir()))
        high, low = 'FF FF', 'FB 25'  # 650－7.0710678＝642.9289，码64293。
        record = self.check([self.wave(SPEED, wave, overflow='clamp')], '2AE', self.speeds((high, high, low, low, high, high, low)), hit=7, changed=7, clamped=4)
        self.assertEqual(record['written']['text'], '642.93 km/h to 655.35 km/h')
        # Mode的码15标为无效：方波的high写15，0秒取到它；clamp时写14。
        invalid = {'type': 'pulse', 'low': 1, 'high': 15, 'period': '2s'}
        with self.assertRaises(ValueError) as caught:
            self.convert([self.wave(MODE, invalid)])
        self.assertIn('at 0 s the wave gives 15 (code 15), which is a code the DBC marks as invalid for Mode', str(caught.exception))
        changed = {time: ' '.join([*original('1E5', time).split()[:4], byte, *original('1E5', time).split()[5:]]) for time, byte in (('0.000000', 'AE'), ('2.000000', 'AE'), ('3.000000', 'A1'))}
        self.check([self.wave(MODE, invalid, overflow='clamp')], '1E5', changed, hit=5, changed=3, unchanged=1, too_short=1, clamped=2)

    def test_text_and_record(self):
        """说明写出波形的类型与全部参数（含省略的），信号的单位、origin与overflow；命令行摘要与转换记录写出写入值的范围与最大取整误差；
        按位定位的位置也能用，带choices时说明写文字。参数: 无。返回: None。异常: 断言失败。"""
        config = self.config([self.wave(SPEED, SINE, overflow='clamp')])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        text = ('edit 1: VehSpd in VCU1 (0x2AE) of accept.dbc on channel 1, set from wave sine (amplitude 10 km/h, period 2 s, offset 20 km/h, phase 0 deg, '
                'values out of range clamped), bytes 0-1, big_endian, unsigned')
        self.assertIn(text, printed.getvalue())
        self.assertIn('7 frames hit, 7 changed, first', printed.getvalue())
        self.assertIn('values written 12.93 km/h to 27.07 km/h, max rounding error 0.00106781 km/h (0.106781 code)', printed.getvalue())
        record = next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8')
        self.assertIn('  ' + text, record.splitlines())
        rows = {line[:18].strip(): line[18:].strip() for line in record.splitlines() if line.startswith('    ')}
        self.assertEqual((rows['values'], rows['max rounding']), ('12.93 km/h to 27.07 km/h', '0.00106781 km/h (0.106781 code)'))
        self.assertNotIn('unused points', rows)
        texts = {'pulse': 'set from wave pulse (low 10 km/h, high 30 km/h, period 1 s, duty 0.5, phase 0 deg)', 'saw': 'set from wave saw (low 0 km/h, high 40 km/h, period 2 s, rise 0.5, phase 0 deg)',
                 'exp': 'set from wave exp (from 400 km/h, to 300 km/h, tau 1 s)', 'noise': 'set from wave noise (mean 400 km/h, sigma 2 km/h, seed 7)'}
        for wave in (PULSE, SAW, DECAY, NORMAL):
            self.assertIn(texts[wave['type']], self.convert([self.wave(SPEED, wave)]).details['edits'][0]['text'])
        self.assertIn('min 350 km/h, max 420 km/h, seed 7, time from the start of each time range)',
                      self.convert([dict(self.wave(SPEED, UNIFORM, origin='range'), ranges=[{'start': 'a.asc@1'}])]).details['edits'][0]['text'])
        field = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 4, 'bit': 0, 'bit_count': 4}}
        state = self.convert([dict(self.wave(field, {'type': 'pulse', 'low': 0, 'high': 1, 'period': '2s'}), choices=[[0, 'Idle'], [1, 'Charging']])])
        self.assertEqual(state.details['edits'][0]['frames']['written']['text'], 'Idle (code 0) to Charging (code 1)')

    def test_w8_errors(self):
        """W8：不认识的type、缺参数、参数不在允许的范围里、noise的两组参数混写、与别的取值来源或只属于取值表的选项同写、字节串位置、
        这种波形不认识的参数，都在检查配置时报错，指到出错的那一项并给出改法。参数: 无。返回: None。异常: 断言失败。"""
        without = lambda wave, name: {key: value for key, value in wave.items() if key != name}
        cases = ((dict(SINE, type='square'), '.type', ("'square' is not a wave; type must be sine, pulse, saw, exp or noise", 'for example wave: {type: sine')),
                 (without(SINE, 'type'), '.type', ('write type: sine, pulse, saw, exp or noise',)),
                 ('sine', '', ('must be an object with type and the parameters of that wave',)),
                 (without(SINE, 'amplitude'), '.amplitude', ("missing required fields ['amplitude']", 'add amplitude')),
                 (without(SINE, 'period'), '.period', ("missing required fields ['period']",)),
                 (without(PULSE, 'high'), '.high', ("missing required fields ['high']",)),
                 (without(DECAY, 'tau'), '.tau', ("missing required fields ['tau']",)),
                 (without(NORMAL, 'sigma'), '.sigma', ("missing required fields ['sigma']",)),
                 ({'type': 'noise'}, '', ('noise needs mean and sigma, or min and max', 'write mean and sigma for a normal distribution')),
                 (dict(SINE, duty=0.5), '.duty', ("unknown fields ['duty']", 'remove this field; allowed fields: type, amplitude, period, offset, phase')),
                 (dict(DECAY, phase=90), '.phase', ("unknown fields ['phase']",)),
                 (dict(UNIFORM, period='1s'), '.period', ("unknown fields ['period']",)),
                 (dict(SINE, period='0s'), '.period', ('period must be longer than 0', 'for example period: 2s')),
                 (dict(SINE, period=-1), '.period', ('period must be longer than 0',)),
                 (dict(SINE, period='soon'), '.period', ('cannot read period, "soon"', 'write seconds as a number (2 or 0.25) or a duration (2s, 500ms)')),
                 (dict(DECAY, tau=0), '.tau', ('tau must be longer than 0',)),
                 (dict(PULSE, duty=0), '.duty', ('must be more than 0 and less than 1', 'for example duty: 0.25; for a constant, write value instead of wave')),
                 (dict(PULSE, duty=1), '.duty', ('must be more than 0 and less than 1',)),
                 (dict(PULSE, duty=50), '.duty', ('must be more than 0 and less than 1',)),
                 (dict(SAW, rise=1.5), '.rise', ('must be from 0 to 1', 'rise: 1 only goes up, rise: 0 only goes down')),
                 (dict(NORMAL, min=1), '.min', ('mean and min do not go together: noise is either normal (mean and sigma) or uniform (min and max)', 'or min and max for a uniform one')),
                 (dict(NORMAL, sigma=-2), '.sigma', ('sigma is a standard deviation and cannot be negative', 'for example sigma: 2')),
                 (dict(UNIFORM, min=500), '.min', ('min (500) is larger than max (420)', 'swap them')),
                 (dict(UNIFORM, seed=-1), '.seed', ('seed must be a whole number of at least 0', 'for example seed: 7')),
                 (dict(UNIFORM, seed=1.5), '.seed', ('seed must be a whole number',)),
                 (dict(UNIFORM, seed=True), '.seed', ('seed must be a whole number',)),
                 (dict(SINE, amplitude='10'), '.amplitude', ('amplitude must be a number', 'for example amplitude: 10')),
                 (dict(SINE, offset=1e200), '.offset', ('offset is too large',)))
        for wave, path, texts in cases:
            with self.subTest(wave=wave):
                self.rejected(self.wave(SPEED, wave), '.wave' + path, *texts)
        options = ((dict(points=[[1, 2]]), '.wave', ('write one of value, raw, points and wave, not both points and wave', 'delete points or wave')),
                   (dict(value=20), '.wave', ('not both value and wave',)), (dict(raw=20), '.wave', ('not both raw and wave',)),
                   (dict(connect='linear'), '.connect', ('connect is only used with points or table', 'delete connect; to use the wave only in some time ranges, write ranges')),
                   (dict(outside='hold'), '.outside', ('outside is only used with points or table',)), (dict(repeat='forever'), '.repeat', ('repeat is only used with points or table',)),
                   (dict(period='2s'), '.period', ('the period of a wave is written inside wave', 'for example wave: {type: sine, amplitude: 10, period: 2s}')),
                   (dict(overflow='wrap'), '.overflow', ('must be error or clamp',)), (dict(origin='range'), '.origin', ('but this edit has no ranges', 'write ranges')),
                   (dict(origin='activity'), '.origin', ('a conversion config has no rules', 'write origin: range')))
        for written, path, texts in options:
            with self.subTest(written=written):
                self.rejected(self.wave(SPEED, SINE, **written), path, *texts)
        self.rejected(dict(field=SPEED, value=1, origin='range'), '.origin', 'origin is only used with points (values that change over time), table or wave')
        self.rejected(dict(field=SPEED), '', 'or points (values that change over time), or wave (a built-in waveform)')
        self.rejected(dict(table='x.csv', wave=SINE), '.wave', 'write table without wave')
        long = {'channel': 1, 'frame_id': '0x300', 'bits': {'byte': 4, 'byte_count': 12}}
        self.rejected(self.wave(long, SINE), '.wave', 'a wave gives numbers, but 12 bytes are not a number', 'use a position of at most 8 bytes')
        self.rejected(self.wave(dict(long, bits={'byte': 4, 'byte_count': 2}), SINE), '.field.bits.byte_order', 'needs byte_order')
        self.rejected(self.wave({'frame_id': '0x3E8', 'signal': 'Page'}, SINE), '.field.signal', 'Page is the multiplexer of MuxMsg')
        overlapping = [{'start': 'a.asc@0', 'end': 'a.asc@2'}, {'start': 'a.asc@1'}]
        with self.assertRaises(PlanValidationError) as caught:
            self.convert([self.wave(SPEED, SINE, origin='range', ranges=overlapping)])
        self.assertIn('overlaps range 1 of the same edit', caught.exception.message)


class WaveReferenceTests(EditRunCase):
    """W9：随机参数与逐帧的参考做法对照；噪声的次序与分批无关。"""

    def edits(self, frame_id: int, wave: dict, **options) -> tuple:
        """读一条波形改写，两个通道都改。参数: frame_id (int): 报文ID；wave (dict): 波形；options: overflow。返回: EditRequest元组。异常: PlanValidationError。"""
        return read_edits([dict(field={'frame_id': frame_id, 'signal': 'S'}, wave=wave, **options)], '$', self.dbcs)

    def test_w9_random_waves_match_the_reference(self):
        """W9：每个信号60个随机波形、每个40帧，与逐帧的参考做法对照：pulse、saw、noise逐帧相同，sine、exp的码离半格不到10⁻⁶时允许差1；计数、写入值的范围相同，
        越界时两边都报错或都饱和。每个波形另随机分成几组、交错成两段跑一遍，再逐帧跑一遍，数据与计数都与整批相同。参数: 无。返回: None。异常: 断言失败。"""
        seen = dict({kind: 0 for kind in KINDS}, errors=0, clamped=0, before=0, loose=0, wide=0)
        for frame_id, layout in LAYOUTS.items():
            source = random.Random(20261222 + frame_id)
            for number in range(60):
                wave = self.random_wave(source, layout)
                frames = sorted((source.choice((source.randint(-4, 40) * SECOND // 4, source.randint(-SECOND, 10 * SECOND))), source.choice((1, 2)), source.randbytes(8)) for _ in range(40))
                overflow = source.choice(('error', 'clamp'))
                times = {key: f'{value}ns' for key, value in wave.items() if key in ('period', 'tau')}
                numbers = {key: json.loads(value) for key, value in wave.items() if key not in ('type', 'period', 'tau', 'seed')}
                requests = self.edits(frame_id, dict(wave, **times, **numbers), overflow=overflow)
                with self.subTest(frame_id=frame_id, number=number, wave=wave, overflow=overflow):
                    expected = self.expected(layout, wave, overflow, frames)
                    if expected is None:
                        for run in (self.run_split, self.run_frames):
                            with self.assertRaises(ValueError) as caught:
                                run(requests, frame_id, frames)
                            self.assertIn('the wave gives', str(caught.exception))
                        seen['errors'] += 1
                        continue
                    options, clamped, before = expected
                    payloads, (record,) = self.run_split(requests, frame_id, frames)
                    for found, (_, _, payload), allowed in zip(payloads, frames, options):
                        self.assertTrue(self.matches(layout, found, payload, allowed), (found.hex(), payload.hex(), allowed))
                    self.assertEqual((record['hit'], record['clamped'], record['before_start']), (40, clamped, before))
                    self.assertEqual(record['changed'] + record['unchanged'], 40 - before)
                    self.assertEqual(record['changed'], sum(found != payload for found, (_, _, payload) in zip(payloads, frames)))
                    self.assertEqual(self.run_split(requests, frame_id, frames, source), (payloads, [record]))
                    if number % 5 == 0:
                        self.assertEqual(self.run_frames(requests, frame_id, frames), (payloads, [record]))
                    seen[wave['type']] += 1
                    seen['clamped'] += clamped
                    seen['before'] += before
                    seen['loose'] += sum(len(allowed) > 1 for allowed in options)
                    cycle = requests[0].encoded[0].cycle
                    seen['wide'] += cycle is not None and any(piece is not None and 4 * (abs(piece[0]) + abs(piece[1]) * cycle.whole + piece[2]) >= _INT64 for piece in cycle.pieces)
        for name, count in seen.items():
            if name != 'loose':
                self.assertGreater(count, 10, name)

    def expected(self, layout: reference.Layout, wave: dict, overflow: str, frames: list) -> 'tuple | None':
        """参考做法：逐帧算出可以接受的码。

        参数: layout (Layout): 信号；wave (dict): 参数写全的波形；overflow (str): 'error'或'clamp'；frames (list): 帧，按写出先后。
        返回: (各帧可以接受的码的列表，不改的帧为空列表; 饱和的帧数; exp在t小于0的帧数)；有帧越界而overflow是error时为None。异常: 无。
        """
        noise = iter(noise_values(wave, len(frames))) if wave['type'] == 'noise' else None
        result, clamped, before = [], 0, 0
        for moment, _, _ in frames:
            if wave['type'] in ('pulse', 'saw'):
                value = exact_value(wave, moment)
            else:
                value = next(noise) if noise is not None else float_value(wave, moment)
            if value is None:
                before += 1
                result.append([])
                continue
            exact = (Fraction(value) - Fraction(layout.offset)) / Fraction(layout.factor)
            try:
                code, cut = reference.settle(layout, exact, False, overflow)
            except ArithmeticError:
                return None
            clamped += cut
            allowed = [code]
            if wave['type'] in ('sine', 'exp') and not layout.floating and abs(abs(exact - math.floor(exact)) - Fraction(1, 2)) < Fraction(1, 10**6):
                allowed += [reference.settle(layout, exact + step, False, 'clamp')[0] for step in (Fraction(-1, 10**5), Fraction(1, 10**5))]
            result.append(sorted(set(allowed)))
        return result, clamped, before

    @staticmethod
    def matches(layout: reference.Layout, found: bytes, payload: bytes, allowed: list) -> bool:
        """改后的数据是不是可以接受的一种。参数: layout (Layout): 信号；found (bytes): 改后的数据；payload (bytes): 原数据；allowed (list): 可以接受的码，空列表为不改。
        返回: bool。异常: 无。浮点信号按相对误差10⁻⁶（单精度）或10⁻¹²（双精度）比较，因为两边换成码的运算次序不同。"""
        if not allowed:
            return found == payload
        if any(found == reference.put(layout, payload, code) for code in allowed):
            return True
        if not layout.floating:
            return False
        import struct
        # 三个浮点信号都占整字节，从start所在的字节开始。
        begin = layout.start // 8
        value = struct.unpack(('<' if layout.intel else '>') + ('f' if layout.length == 32 else 'd'), found[begin:begin + layout.length // 8])[0]
        return math.isclose(value, allowed[0], rel_tol=1e-6 if layout.length == 32 else 1e-12, abs_tol=1e-4 if layout.length == 32 else 1e-9)

    def test_noise_needs_the_state(self):
        """噪声没给这份导出的接续状态时报错，不悄悄从头取数；两份导出各用一份状态，互不影响。参数: 无。返回: None。异常: 断言失败。"""
        requests = self.edits(256, {'type': 'noise', 'min': 1, 'max': 100})
        frames = [(index * SECOND, 1, bytes(8)) for index in range(6)]
        batch, stamps = self.batch(256, frames)
        with self.assertRaises(ValueError) as caught:
            FrameEditSet(requests).apply_batch(batch, stamps, stamps, None, date_line_ns=ORIGIN)
        self.assertIn('noise needs the state of the export', str(caught.exception))
        edit_set, results = FrameEditSet(requests), []
        for state in ({}, {}):
            results.append(edit_set.apply_group([batch], [stamps], [stamps], [None], state=state, date_line_ns=ORIGIN)[0].columns.data.tolist())
        self.assertEqual(results[0], results[1])


if __name__ == '__main__':
    unittest.main()
