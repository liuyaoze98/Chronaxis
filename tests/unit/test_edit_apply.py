"""CAN-TOOLS-04/C2：改写与帧里原来的值相加、相乘（results.frame_edit_apply），以及同一个信号的几条改写依次作用。

2026-12-22 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（见convert_edit_case）：PackVoltage（0x1E5，系数0.1）在0、1、2、3秒与3.5秒短帧里的码是4012至4015与4012，
    VehSpd（0x2AE，系数0.01）的7帧是3525起每帧加5，0x1E5的第5字节都是41；随机对照用test_frame_edit_points里的合成DBC。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第33小节的手算表P1至P11逐字节断言；P12与本文件里逐帧用分数计算的参考做法对照：
    读码、放位一位一位走，取值用取值表与波形各自的参考实现，合成照“换成物理值、加或乘、再换回码”写，不调用被测代码。
覆盖: 定值、取值表、取值文件、五种波形配相加与相乘，恰好半格、饱和与越界报错、原值无效、几条改写依次作用与“被覆盖”的计数，说明与摘要，
    浮点信号，配置写错时的位置与改法。
"""

import csv
import io
import math
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
import random
import unittest

import numpy as np

import edit_points_reference as reference
from convert_edit_case import BMS, MODE, PV, ConvertEditCase, original
from edit_run_case import EditReferenceCase, take
from test_frame_edit_points import LAYOUTS, SECOND

from chronaxis.cli import main
from chronaxis.results.frame_edit import read_edits
from chronaxis.results.frame_edit_apply import float_fractions

SPEED = {'frame_id': '0x2AE', 'signal': 'VehSpd'}  # 第0、1字节，Motorola无符号16位，系数0.01，范围0至655.35 km/h。


def fourth(**bytes_at) -> dict:
    """0x1E5只改一个字节的整帧预期。参数: bytes_at: 'index'为第几个字节，其余't'加秒数→这个字节。返回: {时间文字: 整帧数据}。异常: 无。"""
    index, result = bytes_at.pop('index', 4), {}
    for key, text in bytes_at.items():
        cells = original('1E5', f'{int(key[1:])}.000000').split()
        cells[index] = text
        result[f'{int(key[1:])}.000000'] = ' '.join(cells)
    return result


class ConvertApplyTests(ConvertEditCase):
    """整条转换：手算的用例、说明与摘要、配置检查。"""

    def test_p1_p2_fixed(self):
        """P1：每帧加5 V，码加50；P2：乘1.1，4416.5恰好半格取4416，最大取整误差0.5码。加0、乘1时原值已相同。参数: 无。返回: None。异常: 断言失败。"""
        record = self.check([dict(field=PV, value=5, apply='add')], '1E5', self.voltages(dict(zip(BMS, ('DE 0F', 'DF 0F', 'E0 0F', 'E1 0F', 'DE 0F')))), hit=5, changed=5)
        self.assertEqual((record['written']['text'], record['max_rounding']['code'], record['original_invalid']), ('406.2 V to 406.5 V', 0.0, 0))
        record = self.check([dict(field=PV, value=1.1, apply='multiply')], '1E5', self.voltages(dict(zip(BMS, ('3D 11', '3E 11', '3F 11', '40 11', '3D 11')))), hit=5, changed=5)
        self.assertEqual(record['max_rounding']['text'], '0.05 V (0.5 code)')
        for value, apply in ((0, 'add'), (1, 'multiply')):
            self.check([dict(field=PV, value=value, apply=apply)], '1E5', {}, hit=5, unchanged=5)
        self.check([dict(field=PV, value=-1.2, apply='add')], '1E5', self.voltages(dict(zip(BMS, ('A0 0F', 'A1 0F', 'A2 0F', 'A3 0F', 'A0 0F')))), hit=5, changed=5)

    def test_p3_p4_points(self):
        """P3：两秒漂高5 V——0秒加0原值已相同，1秒4038，2秒4064；P4：两秒降到0——1秒乘1原值已相同，2秒2007，3秒0。
        同样的表写成取值文件，结果与计数相同。参数: 无。返回: None。异常: 断言失败。"""
        cases = (([[0, 0], [2, 5]], 'add', {'1.000000': 'C6 0F', '2.000000': 'E0 0F'}), ([[1, 1], [3, 0]], 'multiply', {'2.000000': 'D7 07', '3.000000': '00 00'}))
        for points, apply, heads in cases:
            with self.subTest(apply=apply):
                expected, counts = self.voltages(heads), dict(hit=5, changed=2, unchanged=1, outside_table=2)
                record = self.check([dict(field=PV, points=points, connect='linear', apply=apply)], '1E5', expected, **counts)
                with (self.root / 'edit.csv').open('w', encoding='utf-8', newline='') as stream:
                    csv.writer(stream).writerows([('seconds', 'PackVoltage(1,BMS_Status,accept.dbc)'), *points])
                self.assertEqual(self.check([dict(table='edit.csv', connect='linear', apply=apply)], '1E5', expected, **counts), record)
        # 平滑曲线两个点时就是直线；曲线中间的值按分数算。
        self.check([dict(field=PV, points=[[0, 0], [2, 5]], connect='smooth', apply='add')], '1E5', self.voltages(cases[0][2]), hit=5, changed=2, unchanged=1, outside_table=2)

    def test_p5_p6_in_turn(self):
        """P5：先按表写，再在写好的值上加1 V，3.5秒由原值加；前一条不算被覆盖；P6：两条都是替换时后一条为准，前一条被覆盖5；
        替换、相加之后再替换，前两条都被覆盖；先加再乘按列出的先后。参数: 无。返回: None。异常: 断言失败。"""
        ramp, plus = dict(field=PV, points=[[0, 350], [3, 420]], connect='linear'), dict(field=PV, value=1, apply='add')
        expected = self.voltages(dict(zip(BMS, ('B6 0D', '9F 0E', '89 0F', '72 10', 'B6 0F'))))
        self.check([ramp, plus], '1E5', expected, hit=5, changed=4, outside_table=1)
        second = self.convert([ramp, plus]).details['edits'][1]['frames']
        self.assertEqual((second['hit'], second['changed'], second['overridden'], second['written']['text']), (5, 5, 0, '351 V to 421 V'))
        fixed = [dict(field=PV, value=400), dict(field=PV, value=410)]
        frames = [item['frames'] for item in self.convert(fixed).details['edits']]
        self.assertEqual([(item['changed'], item['overridden']) for item in frames], [(5, 5), (5, 0)])
        chain = self.convert([fixed[0], plus, fixed[1]])
        self.assertEqual(chain.files[0].read_bytes(), self.convert(fixed[1:]).files[0].read_bytes())
        self.assertEqual([item['frames']['overridden'] for item in chain.details['edits']], [5, 5, 0])
        # (400＋1)×2＝802，(400×2)＋1＝801。
        double = dict(field=PV, value=2, apply='multiply')
        for edits, head in (([fixed[0], plus, double], '54 1F'), ([fixed[0], double, plus], '4A 1F')):
            result = self.convert(edits)
            payloads, records = self.by_frames(edits)
            self.assertEqual([data for data in payloads if data.endswith(('41 50 91', '41 51 8E', '41 52 8B', '41 53 84'))][0][:5], head)
            self.assertEqual(records, [item['frames'] for item in result.details['edits']])
            self.assertEqual([item['overridden'] for item in records], [0, 0, 0])

    def test_p7_wave(self):
        """P7：方波叠加在车速上，7帧依次加1、减1交替。参数: 无。返回: None。异常: 断言失败。"""
        wave = {'type': 'pulse', 'low': -1, 'high': 1, 'period': '1s'}
        heads = ('0E 29', '0D 66', '0E 33', '0D 70', '0E 3D', '0D 7A', '0E 47')
        record = self.check([dict(field=SPEED, wave=wave, apply='add')], '2AE', self.speeds(heads), hit=7, changed=7)
        self.assertEqual(record['written']['text'], '34.3 km/h to 36.55 km/h')

    def test_p8_invalid_original(self):
        """P8：第一条把Mode写成Invalid（码15），第二条加1时遇到的原值都无效，一帧也不改，计入原值无效；全是无效时没有写入值。
        从来没有被用到的点仍算没用上。参数: 无。返回: None。异常: 断言失败。"""
        edits = [dict(field=MODE, value='Invalid'), dict(field=MODE, value=1, apply='add')]
        self.check(edits, '1E5', fourth(t0='AF', t1='AF', t2='AF', t3='AF'), hit=5, changed=4, too_short=1)
        second = self.convert(edits).details['edits'][1]['frames']
        self.assertEqual([second[key] for key in ('hit', 'changed', 'unchanged', 'original_invalid', 'too_short', 'written')], [5, 0, 0, 4, 1, None])
        points = self.convert([edits[0], dict(field=MODE, points=[[0, 1], [2, 2]], apply='add', outside='hold')]).details['edits'][1]['frames']
        self.assertEqual((points['original_invalid'], points['unused_points']), (4, 2))
        wave = self.convert([edits[0], dict(field=MODE, wave={'type': 'noise', 'min': 0, 'max': 1}, apply='add')]).details['edits'][1]['frames']
        self.assertEqual((wave['original_invalid'], wave['changed']), (4, 0))
        config = self.config(edits)
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        self.assertIn('5 frames hit, 0 changed, 4 with an invalid original value, 1 too short', printed.getvalue())
        record = next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8')
        self.assertRegex(record, r'original invalid +4\n')

    def test_p9_out_of_range(self):
        """P9：加7000 V时整次失败、不留文件，说明写出原值、加数、结果与允许的码；clamp时五帧都写最大码；结果落在无效码上也算越界。
        参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=PV, value=7000, apply='add')
        config = self.config([edit])
        output = self.root / f'out_{self.serial}'
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(output)]), 1)
        self.assertIn('edit 1: at 0 s the value in the frame (401.2 V) plus 7000 V gives 7401.2 V (code 74012), which is outside the DBC range of PackVoltage, 0 to 6553.5; '
                      'the codes that can be written are 0 to 65535. Correct the value, or write overflow: clamp to write the nearest one', printed.getvalue())
        self.assertFalse(output.exists() and any(output.iterdir()))
        self.check([dict(edit, overflow='clamp')], '1E5', self.voltages({time: 'FF FF' for time in BMS}), hit=5, changed=5, clamped=5)
        with self.assertRaises(ValueError) as caught:
            self.convert([dict(field=PV, points=[[1, 20]], outside='hold', apply='multiply')])
        self.assertIn('the value in the frame (401.2 V) times 20 gives 8024 V (code 80240)', str(caught.exception))
        self.assertIn('Correct the points', str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            self.convert([dict(field=MODE, wave={'type': 'pulse', 'low': 15, 'high': 15, 'period': '1s'}, apply='add')])
        self.assertIn('at 0 s the value in the frame (0) plus 15 gives 15 (code 15), which is a code the DBC marks as invalid for Mode', str(caught.exception))

    def test_original_out_of_range(self):
        """PackVoltage的范围改成0至401.35，2、3秒的原值401.4、401.5超出范围：加0、加-1、乘0.5时这两帧都不改，另计；取值表与波形也一样，clamp也不动它们；
        没写范围的按位定位照常改。算出的值越界时报错写DBC里的最小、最大值，能写的码另写。参数: 无。返回: None。异常: 断言失败。"""
        text = (self.root / 'accept.dbc').read_text(encoding='ascii')
        self.assertEqual(text.count('[0|6553.5]'), 1)
        (self.root / 'accept.dbc').write_text(text.replace('[0|6553.5]', '[0|401.35]'), encoding='ascii')
        cases = ((dict(value=0, apply='add'), {}), (dict(value=0, apply='add', overflow='clamp'), {}), (dict(points=[[0, 0]], outside='hold', apply='add'), {}),
                 (dict(value=-1, apply='add'), {0: 'A2 0F', 1: 'A3 0F', 4: 'A2 0F'}), (dict(value=0.5, apply='multiply'), {0: 'D6 07', 1: 'D6 07', 4: 'D6 07'}),
                 (dict(wave={'type': 'pulse', 'low': -1, 'high': -1, 'period': '1s'}, apply='add'), {0: 'A2 0F', 1: 'A3 0F', 4: 'A2 0F'}))
        for written, heads in cases:
            with self.subTest(written=written):
                self.check([dict(field=PV, **written)], '1E5', self.voltages({BMS[index]: head for index, head in heads.items()}), hit=5, changed=len(heads),
                           unchanged=3 - len(heads), original_out_of_range=2)
        config = self.config([dict(field=PV, value=0, apply='add')])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        self.assertIn('5 frames hit, 0 changed, 3 already had the value, 2 with an original value outside the DBC range', printed.getvalue())
        self.assertRegex(next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8'), r'original out of range +2\n')
        with self.assertRaises(ValueError) as caught:
            self.convert([dict(field=PV, value=5, apply='add')])
        self.assertIn('gives 406.2 V (code 4062), which is outside the DBC range of PackVoltage, 0 to 401.35; the codes that can be written are 0 to 4013', str(caught.exception))
        field = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 0, 'byte_count': 2, 'byte_order': 'little_endian', 'factor': 0.1}}
        self.check([dict(field=field, value=5, apply='add')], '1E5', self.voltages(dict(zip(BMS, ('DE 0F', 'DF 0F', 'E0 0F', 'E1 0F', 'DE 0F')))), hit=5, changed=5)

    def test_p10_bits(self):
        """P10：按位定位的第5字节加3，41变成44；短帧太短；有符号、带系数与偏移的位置照物理值算；choices写了文字也能按数加。参数: 无。返回: None。异常: 断言失败。"""
        field = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 5}}
        self.check([dict(field=field, value=3, apply='add')], '1E5', fourth(index=5, t0='44', t1='44', t2='44', t3='44'), hit=5, changed=4, too_short=1)
        # 0x41＝65，系数0.5、偏移-10时是22.5；加1得23.5，码67（43）；乘2得45，码110（6E）。
        scaled = dict(field, bits={'byte': 5, 'factor': 0.5, 'offset': -10, 'signed': True})
        for value, apply, byte in ((1, 'add', '43'), (2, 'multiply', '6E')):
            self.check([dict(field=scaled, value=value, apply=apply)], '1E5', fourth(index=5, t0=byte, t1=byte, t2=byte, t3=byte), hit=5, changed=4, too_short=1)
        state = dict(field, bits={'byte': 4, 'bit': 0, 'bit_count': 4})
        record = self.check([dict(field=state, value=1, apply='add', choices=[[1, 'On'], [2, 'High']])], '1E5', fourth(t0='A1', t1='A2', t2='A3', t3='A8'), hit=5, changed=4, too_short=1)
        self.assertEqual(record['written']['text'], 'On (code 1) to 8')

    def test_text_and_record(self):
        """说明写明作用方式：加多少、乘多少、加数或倍数从哪里来；倍数不带单位；命令行摘要写出写入值与最大取整误差。apply: set与不写相同。
        参数: 无。返回: None。异常: 断言失败。"""
        wave = {'type': 'sine', 'amplitude': 0.1, 'offset': 1, 'period': '2s'}
        cases = ((dict(value=5, apply='add'), 'add 5 V to the value in the frame, bytes 0-1'), (dict(value=1.1, apply='multiply', overflow='clamp'),
                  'multiply the value in the frame by 1.1, values out of range clamped, bytes 0-1'),
                 (dict(points=[[0, 0], [2, 5]], connect='linear', apply='add'), 'add to the value in the frame, from 2 points (0 s to 2 s, straight lines between points'),
                 (dict(points=[[0, 1]], apply='multiply'), 'multiply the value in the frame, factor from 1 point (at 0 s'),
                 (dict(wave=wave, apply='add'), 'add to the value in the frame, from wave sine (amplitude 0.1 V, period 2 s, offset 1 V, phase 0 deg)'),
                 (dict(wave=wave, apply='multiply'), 'multiply the value in the frame, factor from wave sine (amplitude 0.1, period 2 s, offset 1, phase 0 deg)'))
        for written, text in cases:
            with self.subTest(written=written):
                self.assertIn('on channel 1, ' + text, self.convert([dict(field=PV, **written)]).details['edits'][0]['text'])
        config = self.config([dict(field=PV, value=1.1, apply='multiply')])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        self.assertIn('values written 441.3 V to 441.6 V, max rounding error 0.05 V (0.5 code)', printed.getvalue())
        for written in (dict(value=400), dict(raw=4000), dict(points=[[1, 350]]), dict(wave=dict(wave, offset=400))):
            plain, named = (self.convert([dict(field=PV, **written, **extra)]) for extra in ({}, {'apply': 'set'}))
            self.assertEqual((plain.files[0].read_bytes(), plain.details['edits']), (named.files[0].read_bytes(), named.details['edits']))
            self.assertNotIn('original_invalid', plain.details['edits'][0]['frames'])

    def test_p11_errors(self):
        """P11：不认识的apply（subtract、divide给出换法）；raw、取值表文字、choices的文字、取值文件里的文字、字节串写了add或multiply；
        overflow在定值替换时仍不能写；值不是数或太大。参数: 无。返回: None。异常: 断言失败。"""
        state = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 4, 'bit': 0, 'bit_count': 4}}
        block = {'channel': 1, 'frame_id': '0x1E5', 'bits': {'byte': 2, 'byte_count': 3}}
        only = 'a text can only replace what is in the frame, so apply cannot be add'
        cases = ((dict(value=5, apply='subtract'), '.apply', ("'subtract' is not a way to apply a value; it must be set, add or multiply", 'to subtract, write apply: add and negative values')),
                 (dict(value=5, apply='divide'), '.apply', ('to divide, write apply: multiply and 1 divided by the value',)),
                 (dict(value=5, apply=True), '.apply', ('it must be set, add or multiply', 'set replaces the value in the frame, add adds to it, multiply multiplies it')),
                 (dict(raw=50, apply='add'), '.apply', ('raw is the code to write, so it can only replace the code in the frame, not add', 'write value (a physical value) instead of raw')),
                 (dict(field=MODE, value='Charging', apply='add'), '.apply', ("'Charging' is a text, and " + only, 'delete apply, or write the values as numbers')),
                 (dict(field=MODE, points=[[0, 1], [1, 'Charging']], apply='multiply'), '.apply', ("'Charging' is a text", 'so apply cannot be multiply')),
                 (dict(field=state, choices=[[1, 'On']], value='On', apply='add'), '.apply', ("'On' is a text",)),
                 (dict(field=block, points=[[1, '11 22 33']], apply='multiply'), '.apply', ('bytes can only replace what is in the frame, so apply cannot be multiply', 'delete apply')),
                 (dict(field=block, raw='11 22 33', apply='multiply'), '.apply', ('raw is the code to write',)),
                 (dict(value=5, overflow='clamp'), '.overflow', ('overflow is only used with points (values that change over time), table or wave, or with apply: add or multiply',)),
                 (dict(value=5, apply='add', overflow='wrap'), '.overflow', ('must be error or clamp',)),
                 (dict(value=5, apply='add', connect='linear'), '.connect', ('connect is only used with points',)),
                 (dict(value=True, apply='add'), '.value', ('value must be a number', 'for example value: 5, to add 5 to')),
                 (dict(value=10**101, apply='add'), '.value', ('value is too large',)), (dict(points=[[0, 1], [1, 10**101]], apply='add'), '.points[1]', ('the value is too large',)),
                 (dict(field={'frame_id': '0x3E8', 'signal': 'Page'}, value=1, apply='add'), '.field.signal', ('Page is the multiplexer of MuxMsg',)))
        for written, path, texts in cases:
            with self.subTest(written=written):
                self.rejected(dict(dict(field=PV), **written), path, *texts)
        header = 'Mode(1,BMS_Status,accept.dbc)'
        (self.root / 'mode.csv').write_text(f'seconds,"{header}"\n0,1\n1,Charging\n', encoding='utf-8')
        self.rejected(dict(table='mode.csv', apply='add'), '.apply', f"mode.csv, row 3, column {header}: 'Charging' is a text")
        self.rejected(dict(table='mode.csv', apply='plus'), '.apply', 'it must be set, add or multiply')


class ApplyReferenceTests(EditReferenceCase):
    """P12：随机的一条至三条改写与逐帧的参考做法对照。"""

    def test_p12_random_edits_match_the_reference(self):
        """P12：每个信号60组，每组一至三条改写（替换、相加、相乘混排，定值、取值表、波形都有）、30帧，与参考做法对照：数据与各项计数逐帧相同
        （来源是sine、exp、noise而码离半格不到10⁻⁶的帧除外），越界时两边都报错。每组另随机分批交错跑一遍、抽五分之一逐帧跑，结果与记录都相同。
        浮点信号按相对误差比较，因为两边的运算次序不同。参数: 无。返回: None。异常: 断言失败。"""
        seen = dict(errors=0, clamped=0, original_invalid=0, original_out_of_range=0, overridden=0, skipped=0, add=0, multiply=0, value=0, points=0, wave=0, wide=0)
        for frame_id, layout in LAYOUTS.items():
            source = random.Random(20261233 + frame_id)
            for number in range(60):
                applies = [source.choice(('add', 'multiply'))] if number % 2 else [source.choice(('set', 'add', 'multiply')) for _ in range(source.randint(2, 3))]
                chain = [self.random_edit(source, layout, apply) for apply in applies]
                frames = sorted((source.choice((source.randint(-4, 20) * SECOND // 4, source.randint(-SECOND, 5 * SECOND))), source.choice((1, 2)), self.random_payload(source, layout))
                                for _ in range(30))
                edits = [dict(field={'frame_id': frame_id, 'signal': 'S'}, **edit) for edit, _ in chain]
                with self.subTest(frame_id=frame_id, number=number, edits=edits):
                    requests, expected = read_edits(edits, '$', self.dbcs), self.expected(layout, chain, frames)
                    if expected is None:
                        for run in (self.run_split, self.run_frames):
                            with self.assertRaises(ValueError) as caught:
                                run(requests, frame_id, frames)
                            self.assertIn('Correct the ', str(caught.exception))
                        seen['errors'] += 1
                        continue
                    wanted, counts, loose = expected
                    payloads, records = self.run_split(requests, frame_id, frames)
                    for place, (found, right) in enumerate(zip(payloads, wanted)):
                        if layout.floating:
                            self.assertTrue(math.isclose(take(layout, found), take(layout, right), rel_tol=2e-6 if layout.length == 32 else 1e-10, abs_tol=1e-3 if layout.length == 32 else 1e-9), place)
                        elif place not in loose:
                            self.assertEqual(found, right, place)
                    for record, count, edit in zip(records, counts, edits):
                        self.assertEqual(record['hit'], 30)
                        self.assertEqual(sum(record.get(key, 0) for key in ('outside_table', 'empty_point', 'before_start')), count['skipped'])
                        if not loose and not layout.floating:
                            for key in ('changed', 'unchanged', 'original_invalid', 'original_out_of_range', 'clamped', 'overridden'):
                                self.assertEqual(record.get(key, 0), count[key], key)
                        seen[edit['apply']] = seen.get(edit['apply'], 0) + 1
                        for key in ('clamped', 'original_invalid', 'original_out_of_range', 'overridden', 'skipped'):
                            seen[key] += count[key]
                    for _, origin in chain:
                        seen[origin[0]] += 1
                    seen['wide'] += layout.length == 64
                    self.assertEqual(self.run_split(requests, frame_id, frames, source), (payloads, records))
                    if number % 5 == 0:
                        self.assertEqual(self.run_frames(requests, frame_id, frames), (payloads, records))
        for name, count in seen.items():
            self.assertGreater(count, 10, name)

    def test_large_codes_stay_exact(self):
        """64位信号的码大过双精度能写准的整数时，加0、乘1的波形不改变码，加1恰好差1（分数计算，不经过浮点数）。参数: 无。返回: None。异常: 断言失败。"""
        layout, codes = LAYOUTS[260], [(1 << 63) + 12345678901, (1 << 53) + 1, 7]
        frames = [(index * SECOND, 1, reference.put(layout, bytes(8), code)) for index, code in enumerate(codes)]
        flat = {'type': 'exp', 'tau': '1s'}
        for wave, apply, more in ((dict(flat, **{'from': 0, 'to': 0}), 'add', 0), (dict(flat, **{'from': 1, 'to': 1}), 'multiply', 0), (dict(flat, **{'from': 1, 'to': 1}), 'add', 1)):
            requests = read_edits([dict(field={'frame_id': 260, 'signal': 'S'}, wave=wave, apply=apply)], '$', self.dbcs)
            payloads, _ = self.run_split(requests, 260, frames)
            self.assertEqual([take(layout, item) for item in payloads], [code + more for code in codes])

    def test_floats_that_are_not_numbers(self):
        """浮点信号的原值是NaN、无穷大时没有可以相加的值，不改，计入原值无效；加0时连－0.0都保持原样；结果大过单精度的范围时算越界。
        参数: 无。返回: None。异常: 断言失败。"""
        layout = LAYOUTS[264]
        values = (math.nan, math.inf, -math.inf, -0.0, 1.5, 3e38)
        frames = [(index * SECOND, 1, reference.put(layout, bytes(8), value)) for index, value in enumerate(values)]
        edit = dict(field={'frame_id': 264, 'signal': 'S'}, apply='add')
        payloads, (record,) = self.run_split(read_edits([dict(edit, value=0)], '$', self.dbcs), 264, frames)
        self.assertEqual(payloads, [payload for _, _, payload in frames])
        self.assertEqual((record['original_invalid'], record['original_out_of_range'], record['unchanged'], record['changed']), (3, 0, 3, 0))
        requests = read_edits([dict(edit, value=3e38, overflow='clamp')], '$', self.dbcs)
        payloads, (record,) = self.run_split(requests, 264, frames)
        self.assertEqual((record['clamped'], take(layout, payloads[-1])), (1, float(np.finfo(np.float32).max)))
        with self.assertRaises(ValueError) as caught:
            self.run_split(read_edits([dict(edit, value=3e38)], '$', self.dbcs), 264, frames)
        self.assertIn('at 5 s the value in the frame', str(caught.exception))
        # 双精度信号上算出无穷大时同样按越界处理。
        double = LAYOUTS[266]
        big = [(0, 1, reference.put(double, bytes(8), 1e300))]
        requests = read_edits([dict(field={'frame_id': 266, 'signal': 'S'}, value=1e90, apply='multiply', overflow='clamp')], '$', self.dbcs)
        payloads, (record,) = self.run_split(requests, 266, big)
        self.assertEqual((record['clamped'], take(double, payloads[0])), (1, float(np.finfo(np.float64).max)))

    def test_float_fractions(self):
        """双精度数化成分数恰好相等：0、负数、很大很小的数、次正规数与随机数。参数: 无。返回: None。异常: 断言失败。"""
        source = random.Random(3)
        values = [0.0, 1.0, -1.5, 0.1, 1e300, -1e-300, 5e-324, 2.0**53 + 2] + [source.uniform(-1, 1) * 10.0**source.randint(-20, 20) for _ in range(200)]
        for group in (values, values[:1], values[4:5], values[8:]):
            numerators, denominator = float_fractions(np.array(group))
            self.assertEqual([Fraction(item, denominator) for item in numerators.tolist()], [Fraction(item) for item in group])


if __name__ == '__main__':
    unittest.main()
