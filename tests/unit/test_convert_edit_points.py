"""CAN-TOOLS-04/A1至A3：转换配置里按取值表改写报文（outputs.can_frames.edits的points）的整条转换与配置检查。

2026-12-21 | [school] liuyaoze。
输入: frame_edit_data的合成DBC与ASC（与主会话验收数据accept.dbc、a.asc相同），写在临时目录里；几个分卷的测试另把日期行晚10秒的同一份内容
    当第二卷。a.asc里通道1的0x1E5在0、1、2、3秒各一帧，3.5秒有一帧只有4个字节；0x2AE在0.25秒起每0.5秒一帧共7帧。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第5小节的手算表V1至V18、K1至K10，第8小节（平滑曲线）的S1至S7、
    第11小节（重复与从时间段算起）的R1至R8：逐字节断言，不从程序结果反推（S8、R9的随机对照在test_frame_edit_points）。每个V、S、R用例除了整条转换（直接导出），还用逐帧导出写一遍，核对数据字节与计数相同。
另覆盖: 秒数起点——几个分卷从第一卷的日期算起，截取的范围从后面的分卷开始时从那一卷的日期算起；解码导出的表不改直接当点写回，写出的文件
    与不改写时逐字节相同；来源没有日期时秒数从0算起、日期时间报错；运行中越界不留文件；几条改写写同一个信号时表以外不算覆盖；
    还没有的写法与分析配置里的points报错，不会悄悄忽略；摘要与记录的写法。
"""

import csv
import io
import json
from contextlib import redirect_stderr, redirect_stdout
import unittest

import frame_edit_data as data
from convert_edit_case import BMS, MODE, PV, V1, V1_BYTES, VCU, ConvertEditCase, data_of, frame_lines, original

from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError

class ConvertEditPointsTests(ConvertEditCase):
    """按取值表改写接进转换：逐帧核对改了哪些字节、其余不变，以及配置检查。"""

    def test_v1_v2_v3_connect_and_outside(self):
        """V1（直线）：1、2、3秒写350、385、420 V，0秒与3.5秒在表以外；V2（保持）：1、2秒350，3秒420；V3（直线、表以外保持）：0、1秒350，
        2、3、3.5秒420，短帧的第0、1字节也写。参数: 无。返回: None。异常: 断言失败。"""
        record = self.check([dict(field=PV, points=V1, connect='linear')], '1E5', self.voltages(V1_BYTES), hit=5, changed=3, outside_table=2)
        self.assertEqual((record['written']['text'], record['max_rounding']['text'], record['unused_points']), ('350 V to 420 V', '0 V (0 code)', 0))
        self.check([dict(field=PV, points=V1)], '1E5', self.voltages(dict(V1_BYTES, **{'2.000000': 'AC 0D'})), hit=5, changed=3, outside_table=2)
        self.check([dict(field=PV, points=[[1, 350], [2, 420]], connect='linear', outside='hold')], '1E5',
                   self.voltages(dict(zip(BMS, ('AC 0D', 'AC 0D', '68 10', '68 10', '68 10')))), hit=5, changed=5)

    def test_v4_v5_rounding(self):
        """V4：1秒算出400.05 V即码4000.5，恰好半格取偶数得4000，最大取整误差0.05 V（0.5码）；V5：码4001.5取偶数得4002。
        参数: 无。返回: None。异常: 断言失败。"""
        record = self.check([dict(field=PV, points=[[0, 400.0], [2, 400.1]], connect='linear')], '1E5',
                            self.voltages({'0.000000': 'A0 0F', '1.000000': 'A0 0F', '2.000000': 'A1 0F'}), hit=5, changed=3, outside_table=2)
        self.assertEqual(record['max_rounding'], {'value': 0.05, 'code': 0.5, 'text': '0.05 V (0.5 code)'})
        self.check([dict(field=PV, points=[[0, 400.1], [2, 400.2]], connect='linear')], '1E5',
                   self.voltages({'0.000000': 'A1 0F', '1.000000': 'A2 0F', '2.000000': 'A2 0F'}), hit=5, changed=3, outside_table=2)

    def test_v6_v7_v8_empty_points_and_jumps(self):
        """V6：1秒在空点之后不改；V7：2秒有两个点，取后一个420，1秒在350到350之间；V8：直线遇到空点，1秒是420自己的值、2秒不改、3秒380；
        把空点写在与420同一时刻时，1秒也不改。参数: 无。返回: None。异常: 断言失败。"""
        self.check([dict(field=PV, points=[[0, 350], [1, None], [2, 420]])], '1E5', self.voltages({'0.000000': 'AC 0D', '2.000000': '68 10'}),
                   hit=5, changed=2, empty_point=1, outside_table=2)
        record = self.check([dict(field=PV, points=[[0, 350], [2, 350], [2, 420], [3, 420]], connect='linear')], '1E5',
                            self.voltages(dict(zip(BMS, ('AC 0D', 'AC 0D', '68 10', '68 10')))), hit=5, changed=4, outside_table=1)
        self.assertEqual(record['unused_points'], 0)
        self.check([dict(field=PV, points=[[0, 350], [1, 420], [2, None], [3, 380]], connect='linear')], '1E5',
                   self.voltages({'0.000000': 'AC 0D', '1.000000': '68 10', '3.000000': 'D8 0E'}), hit=5, changed=3, empty_point=1, outside_table=1)
        record = self.check([dict(field=PV, points=[[0, 350], [1, 420], [1, None], [3, 380]], connect='linear')], '1E5',
                            self.voltages({'0.000000': 'AC 0D', '3.000000': 'D8 0E'}), hit=5, changed=2, empty_point=2, outside_table=1)
        # 420只作0至1秒那段直线的终点，那一段中间没有帧，所以没用上。
        self.assertEqual(record['unused_points'], 1)

    def test_v9_value_table(self):
        """V9：Mode的点写取值表文字——1、2秒写2、3秒写0：第4字节A1→A2、A2→A2（原值已相同）、A7→A0，高4位A不变；0秒在表以外；
        3.5秒的短帧先于取值判断，计为太短。参数: 无。返回: None。异常: 断言失败。"""
        record = self.check([dict(field=MODE, points=[[1, 'Discharging'], [3, 'Idle']])], '1E5',
                            {'1.000000': 'AD 0F 83 FF A2 41 51 8E', '3.000000': 'AF 0F 83 FF A0 41 53 84'},
                            hit=5, changed=2, unchanged=1, outside_table=1, too_short=1)
        self.assertEqual((record['written']['text'], record['max_rounding']), ('Idle (code 0) to Discharging (code 2)', None))

    def test_v10_v11_motorola(self):
        """V10：车速10至40 km/h连直线，7帧的码1000至4000每帧加500，第0、1字节高字节在前；V11：扭矩-100至50 Nm，码-200至100每帧加50，
        第2字节高4位9不变，第一帧原值已相同。参数: 无。返回: None。异常: 断言失败。"""
        speeds = dict(zip(VCU, ('03 E8', '05 DC', '07 D0', '09 C4', '0B B8', '0D AC', '0F A0')))
        self.check([dict(field={'frame_id': '0x2AE', 'signal': 'VehSpd'}, points=[[0.25, 10], [3.25, 40]], connect='linear')], '2AE',
                   {time: head + original('2AE', time)[5:] for time, head in speeds.items()}, hit=7, changed=7)
        torques = dict(zip(VCU[1:], ('9F 6A', '9F 9C', '9F CE', '90 00', '90 32', '90 64')))
        self.check([dict(field={'frame_id': '0x2AE', 'signal': 'Torque'}, points=[[0.25, -100], [3.25, 50]], connect='linear')], '2AE',
                   {time: original('2AE', time)[:6] + body + original('2AE', time)[11:] for time, body in torques.items()}, hit=7, changed=6, unchanged=1)

    def test_s1_to_s4_smooth(self):
        """S1：车速两头各有一段平的，中间只有1.75秒那一帧在升，码2000；S2：电压-2至0秒与4至6秒是平的，1、3、3.5秒算出的码3609.375、4090.625、4169.921875
        取3609、4091、4170，最大取整误差0.375码，-2秒与6秒的点决定了两端的斜率，算用上；S3：码312.5与2187.5恰好半格，取偶数312与2188；S4：扭矩第一个点的斜率受3倍限制，1.75秒的码-4.125取-4。
        参数: 无。返回: None。异常: 断言失败。"""
        speed, torque = {'frame_id': '0x2AE', 'signal': 'VehSpd'}, {'frame_id': '0x2AE', 'signal': 'Torque'}
        speeds = lambda heads: {time: head + original('2AE', time)[5:] for time, head in zip(VCU, heads)}
        self.check([dict(field=speed, points=[[0.25, 10], [1.25, 10], [2.25, 30], [3.25, 30]], connect='smooth')], '2AE',
                   speeds(('03 E8', '03 E8', '03 E8', '07 D0', '0B B8', '0B B8', '0B B8')), hit=7, changed=7)
        record = self.check([dict(field=PV, points=[[-2, 350], [0, 350], [4, 420], [6, 420]], connect='smooth')], '1E5',
                            self.voltages(dict(zip(BMS, ('AC 0D', '19 0E', '0A 0F', 'FB 0F', '4A 10')))), hit=5, changed=5)
        self.assertEqual((record['max_rounding']['text'], record['unused_points']), ('0.0375 V (0.375 code)', 0))
        record = self.check([dict(field=speed, points=[[0.25, 0], [1.25, 10], [2.25, 40]], connect='smooth')], '2AE',
                            speeds(('00 00', '01 38', '03 E8', '08 8C', '0F A0')), hit=7, changed=5, outside_table=2)
        self.assertEqual((record['max_rounding']['code'], record['unused_points']), (0.5, 0))
        torques = dict(zip(VCU, ('90 00', '90 02', '90 02', '9F FC', '9F EE')))
        self.check([dict(field=torque, points=[[0.25, 0], [1.25, 1], [2.25, -9]], connect='smooth')], '2AE',
                   {time: original('2AE', time)[:6] + body + original('2AE', time)[11:] for time, body in torques.items()}, hit=7, changed=5, outside_table=2)

    def test_s5_s6_smooth_between_two_points(self):
        """S5：同一时刻的两个点把表分成两段，每段两个点，就是直线：0、1、2、3秒350、385、380、380；S6：空点把表分开，与V8相同。
        参数: 无。返回: None。异常: 断言失败。"""
        self.check([dict(field=PV, points=[[0, 350], [2, 420], [2, 380], [3, 380]], connect='smooth')], '1E5',
                   self.voltages(dict(zip(BMS, ('AC 0D', '0A 0F', 'D8 0E', 'D8 0E')))), hit=5, changed=4, outside_table=1)
        self.check([dict(field=PV, points=[[0, 350], [1, 420], [2, None], [3, 380]], connect='smooth')], '1E5',
                   self.voltages({'0.000000': 'AC 0D', '1.000000': '68 10', '3.000000': 'D8 0E'}), hit=5, changed=3, empty_point=1, outside_table=1)

    def test_s7_smooth_needs_numbers(self):
        """S7：Mode的点写取值表文字时，smooth报错并说明改法；说明行写明用的是平滑曲线。参数: 无。返回: None。异常: 断言失败。"""
        self.rejected(dict(field=MODE, points=[[1, 'Discharging'], [3, 'Idle']], connect='smooth'), '.connect',
                      'texts from the value table cannot be connected with a smooth curve', 'write connect: previous')
        result = self.convert([dict(field=PV, points=V1, connect='smooth')])
        self.assertIn('set from 2 points (1 s to 3 s, smooth curve through the points, frames outside the table unchanged)', result.details['edits'][0]['text'])

    def test_r1_to_r4_repeat(self):
        """R1：一遍1秒，后半秒保持20，码1000、2000交替；R2：一遍恰好到最后一个点，1.25秒是第二遍的开头，取0不是20；R3：放2遍，2.25秒恰好在末端，
        取最后一个点的20，更晚的是表后，hold时写20；R4：一遍1.5秒，0.75至1.75秒之间保持20。参数: 无。返回: None。异常: 断言失败。"""
        field = {'frame_id': '0x2AE', 'signal': 'VehSpd'}
        low, high = '03 E8', '07 D0'
        self.check([dict(field=field, points=[[0.25, 10], [0.75, 20]], repeat='forever', period='1s')], '2AE',
                   self.speeds((low, high, low, high, low, high, low)), hit=7, changed=7)
        ramp = dict(field=field, points=[[0.25, 0], [1.25, 20]], connect='linear')
        self.check([dict(ramp, repeat='forever')], '2AE', self.speeds(('00 00', low, '00 00', low, '00 00', low, '00 00')), hit=7, changed=7)
        self.check([dict(ramp, repeat=2)], '2AE', self.speeds(('00 00', low, '00 00', low, high)), hit=7, changed=5, outside_table=2)
        self.check([dict(ramp, repeat=2, outside='hold')], '2AE', self.speeds(('00 00', low, '00 00', low, high, high, high)), hit=7, changed=7)
        self.check([dict(field=field, points=[[0.25, 10], [0.75, 20]], connect='linear', repeat='forever', period='1.5s')], '2AE',
                   self.speeds((low, high, high, low, high, high, low)), hit=7, changed=7)

    def test_r5_to_r7_ranges_and_empty_points(self):
        """R5：两个时间段各从自己的开始算0——1、2秒350、420，3秒350，3.5秒的短帧385；R6：从时间段开始每2秒放一遍，3.5秒保持420；
        R7：空点在每一遍里都起作用，一遍的尾段最后一个点是空点，不改。另核对repeat写1、不写period时与不重复相同，说明里的写法。
        参数: 无。返回: None。异常: 断言失败。"""
        ramp = [[0, 350], [1, 420]]
        self.check([dict(field=PV, points=ramp, connect='linear', origin='range')], '1E5',
                   self.voltages(dict(zip(BMS[1:], ('AC 0D', '68 10', 'AC 0D', '0A 0F')))), spans=((1, 2.5), (3, 4)), hit=4, changed=4)
        # 时间段写的先后不影响结果。
        self.check([dict(field=PV, points=ramp, connect='linear', origin='range')], '1E5',
                   self.voltages(dict(zip(BMS[1:], ('AC 0D', '68 10', 'AC 0D', '0A 0F')))), spans=((3, 4), (1, 2.5)), hit=4, changed=4)
        self.check([dict(field=PV, points=ramp, repeat='forever', period='2s', origin='range')], '1E5',
                   self.voltages(dict(zip(BMS, ('AC 0D', '68 10', 'AC 0D', '68 10', '68 10')))), spans=((0, 4),), hit=5, changed=5)
        self.check([dict(field=PV, points=[[0, 350], [1, None]], repeat='forever', period=2)], '1E5',
                   self.voltages({'0.000000': 'AC 0D', '2.000000': 'AC 0D'}), hit=5, changed=2, empty_point=3)
        self.check([dict(field=PV, points=V1, connect='linear', repeat=1)], '1E5', self.voltages(V1_BYTES), hit=5, changed=3, outside_table=2)
        cases = ((dict(repeat='forever', period='2s', origin='range', ranges=[{'start': 'a.asc@0'}]),
                  '0 s to 1 s from the start of each time range, each value held until the next point, repeated forever, 2 s per pass, frames outside the table unchanged'),
                 (dict(repeat=3), '0 s to 1 s, each value held until the next point, played 3 times, 1 s per pass, frames outside the table unchanged'),
                 (dict(repeat=1, period=1.5), '0 s to 1 s, each value held until the next point, played once, 1.5 s per pass, frames outside the table unchanged'))
        for options, text in cases:
            with self.subTest(options=options):
                result = self.convert([dict(field=PV, points=ramp, **options)])
                self.assertIn(f'set from 2 points ({text}), bytes 0-1', result.details['edits'][0]['text'])

    def test_r8_repeat_and_origin_errors(self):
        """R8：repeat、period、origin写法不对时在检查配置时报错；时间段重叠时要读出文件的时间才能发现，同样在写出之前报错，一段的终点恰好是另一段的起点不算。
        参数: 无。返回: None。异常: 断言失败。"""
        ranges = [{'start': 'a.asc@1', 'end': 'a.asc@3'}]
        whole = 'must be forever or a whole number of times of at least 1'
        cases = ((dict(origin='range'), '.origin', 'origin: range counts time from the start of each time range, but this edit has no ranges'),
                 (dict(origin='range', ranges=ranges, points=[['2026-07-03 15:59:07', 1]]), '.points[0]', 'is a date and time, but origin: range counts from'),
                 (dict(origin='range', ranges=ranges + [{'end': 'a.asc@4'}]), '.ranges[1]', 'this time range has no start'),
                 (dict(origin='activity'), '.origin', 'a conversion config has no rules'),
                 (dict(origin='start'), '.origin', 'must be file or range'),
                 (dict(repeat=0), '.repeat', whole), (dict(repeat=-1), '.repeat', whole), (dict(repeat=2.5), '.repeat', whole),
                 (dict(repeat='twice'), '.repeat', whole), (dict(repeat=True), '.repeat', whole), (dict(repeat=None), '.repeat', whole),
                 (dict(repeat='forever', period='1s'), '.period', 'period (1 s) is shorter than the time from the first to the last point (2 s)'),
                 (dict(period='3s'), '.period', 'period is only used with repeat'),
                 (dict(repeat='forever', points=[[1, 350]]), '.repeat', 'all points have the same time, so the length of one pass is not known'),
                 (dict(repeat='forever', points=[[1, 350]], period=0), '.period', 'period must be longer than 0'),
                 (dict(repeat='forever', period='0.1ns'), '.period', 'period must be a whole number of nanoseconds'),
                 (dict(repeat='forever', period='soon'), '.period', 'cannot read period, "soon"'),
                 (dict(origin='range', ranges=ranges + [{'start': 'a.asc@2', 'end': 'a.asc@4'}]), '.ranges[1]', 'this time range overlaps range 1 of the same edit'),
                 (dict(origin='range', ranges=[{'start': 'a.asc@2'}, {'start': 'a.asc@0', 'end': 'a.asc@2.5'}]), '.ranges[0]', 'this time range overlaps range 2'))
        for options, path, text in cases:
            with self.subTest(options=options):
                self.rejected(dict(dict(field=PV, points=V1), **options), path, text)
        self.convert([dict(field=PV, points=V1, origin='range', ranges=ranges + [{'start': 'a.asc@3', 'end': 'a.asc@4'}])])
        # 不从时间段算起时，时间段照旧可以重叠。
        self.convert([dict(field=PV, points=V1, ranges=ranges + [{'start': 'a.asc@2', 'end': 'a.asc@4'}])])
        for options, path in ((dict(value=400, repeat=2), '.repeat'), (dict(value=400, origin='file'), '.origin')):
            self.rejected(dict(field=PV, **options), path, 'is only used with points')

    def test_range_origin_on_blf(self):
        """BLF输入：每1毫秒一帧，时间段恰好从某一帧开始，表每10毫秒重复一遍（每毫秒加1 V，一遍里最后1毫秒保持9 V）。每遍开头的帧恰好落在重复的边界上，
        都要取0 V，不能取上一遍末尾的9 V：相对时刻用写出时刻算，不受BLF分析时间的浮点尾数影响。时间段的起点写秒数与写日期时间都试。
        时间段的第一帧也要改到（C6）：一帧在不在时间段里按文件里记录的精确时刻判断（BUG-RANGE-001，其余情形见test_range_boundaries）。
        参数: 无。返回: None。异常: 断言失败。"""
        count = 300
        head, tail = data.ASC_TEXT.split('   0.000000', 1)[0], 'End TriggerBlock\n'
        lines = ''.join(f'   {index / 1000:.6f} 1  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91\n' for index in range(count))
        (self.root / 'x.asc').write_text(head + lines + tail, encoding='ascii')
        (self.root / 'x.blf').write_bytes(self.convert(None, paths='x.asc', frames=dict(format='blf')).files[0].read_bytes())
        edit = dict(field=PV, points=[[0, 0], [0.009, 9]], connect='linear', repeat='forever', period='10ms', origin='range')
        for name in ('x.asc', 'x.blf'):
            for first, start in ((10, f'{name}@0.01'), (123, f'{name}@0.123'), (57, '2026-07-03 15:59:06.057')):
                with self.subTest(name=name, start=start):
                    result = self.convert([dict(edit, ranges=[{'start': start}])], paths=name, frames=dict(format='asc'))
                    codes = [int(text[:2], 16) + 256 * int(text[3:5], 16) for text in map(data_of, frame_lines(result.files[0]))]
                    self.assertEqual(codes[:first], [4012] * first)
                    self.assertEqual(codes[first:], [(index - first) % 10 * 10 for index in range(first, count)])

    def test_range_origin_with_other_clocks(self):
        """相对时刻是两个写出时刻之差，所以写出时刻整体平移、没有日期、改用采集日期、挪动文件时间、时间段在第二个分卷里时，结果都与R5相同：
        1、2秒350、420，3秒350，3.5秒的短帧385。参数: 无。返回: None。异常: 断言失败。"""
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith(('date', 'Begin', 'End'))]
        (self.root / 'plain.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        volumes = self.two_volumes()
        cases = (('a.asc', 'a.asc', dict(output_offset='90s')), ('plain.asc', 'plain.asc', {}), ('plain.asc', 'plain.asc', dict(capture_date='2026-07-03')),
                 ([{'path': 'a.asc', 'time_shift': '5s'}], 'a.asc', {}), (volumes, 'b.asc', dict(split=False)), (volumes, 'b.asc', dict(name='{source}')),
                 ('plain.asc', 'plain.asc', dict(format='blf', capture_date='2026-07-03')))
        for paths, name, frames in cases:
            with self.subTest(paths=paths, frames=frames):
                edit = dict(field=PV, points=[[0, 350], [1, 420]], connect='linear', origin='range',
                            ranges=[{'start': f'{name}@1', 'end': f'{name}@2.5'}, {'start': f'{name}@3', 'end': f'{name}@4'}])
                result = self.convert([edit], paths=paths, frames=frames)
                if frames.get('format') == 'blf':
                    result = convert_can_files([str(result.files[0])], self.root / f'back_{self.serial}', name='back', format='asc')
                rows = [line for path in result.files for line in frame_lines(path)]
                heads = [data_of(line)[:5] for line in rows if line.upper().split()[1:3] == ['1', '1E5']]
                before = ['AC 0F', 'AD 0F', 'AE 0F', 'AF 0F', 'AC 0F'] if name == 'b.asc' else []
                self.assertEqual(heads, before + ['AC 0F', 'AC 0D', '68 10', 'AC 0D', '0A 0F'])

    def test_running_error_with_repeat_and_range(self):
        """重复而且从时间段算起时，运行中越界的报错写这一帧离时间段开始多久，不写换到第一遍里的时刻。参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=MODE, points=[[0, 14], [0.55, 14], [0.65, 15], [0.9, 15]], connect='linear', repeat='forever', origin='range',
                    ranges=[{'start': 'a.asc@0.5'}])
        with self.assertRaises(ValueError) as caught:
            self.convert([edit])
        # 一遍0.9秒。1、2、3秒的帧离时间段开始0.5、1.5、2.5秒，换到第一遍里是0.5（14）、0.6（14.5取偶数得14）、0.7（算出无效的15）。
        self.assertIn('edit 1: at 2.5 s after the start of its time range the points give 15 (code 15), which is a code the DBC marks as invalid', str(caught.exception))

    def test_v12_v13_bits_and_multiplexed(self):
        """V12：位段（0x7E8第4、5字节高字节在前，系数0.1、偏移-40）0.6秒50→码900、2.6秒60→码1000；V13：ValueA（Page 0）0.1秒110、2.1秒310，
        1.1秒与3.1秒是其他分支，不改并计数。参数: 无。返回: None。异常: 断言失败。"""
        bits = {'byte': 4, 'byte_count': 2, 'byte_order': 'big_endian', 'factor': 0.1, 'offset': -40}
        self.check([dict(field={'channel': 1, 'frame_id': '0x7E8', 'bits': bits}, points=[[0.6, 50], [2.6, 60]], connect='linear')], '7E8',
                   {'0.600000': '00 00 00 00 03 84 00 00', '2.600000': '00 00 00 00 03 E8 00 00'}, hit=2, changed=2)
        self.check([dict(field={'frame_id': '0x3E8', 'signal': 'ValueA'}, points=[[0, 100], [4, 500]], connect='linear')], '3E8',
                   {'0.100000': '00 6E 00 00 00 00 00 00', '2.100000': '00 36 01 00 00 00 00 00'}, hit=4, changed=2, other_branch=2)

    def test_v14_clamp(self):
        """V14：3秒写7000 V超出范围，clamp写最大码65535并计数1；1、2秒350。取整误差不算饱和的帧。参数: 无。返回: None。异常: 断言失败。"""
        record = self.check([dict(field=PV, points=[[1, 350], [3, 7000]], overflow='clamp')], '1E5',
                            self.voltages({'1.000000': 'AC 0D', '2.000000': 'AC 0D', '3.000000': 'FF FF'}), hit=5, changed=3, outside_table=2, clamped=1)
        self.assertEqual((record['written']['text'], record['max_rounding']['code']), ('350 V to 6553.5 V', 0))

    def test_v15_v16_protection_and_ranges(self):
        """V15：V1再校正校验码——三帧的第7字节等于第0至6字节相加取低8位再与0xFF异或，计数器本来就连续；V16：V1再加ranges只含1.5至2.5秒，
        只有2秒那一帧命中并写385。参数: 无。返回: None。异常: 断言失败。"""
        fix = dict(fix_counter_checksum=True, protection=[{'frame_id': '0x1E5', 'counter': 'BMS_Counter', 'checksum': 'BMS_Checksum', 'algorithm': 'sum_xor_ff'}])
        edits = [dict(field=PV, points=V1, connect='linear')]
        self.check(edits, '1E5', {'1.000000': 'AC 0D 83 FF A1 41 51 91', '2.000000': '0A 0F 83 FF A2 41 52 2F', '3.000000': '68 10 83 FF A7 41 53 CA'},
                   frames=fix, hit=5, changed=3, outside_table=2)
        self.check(edits, '1E5', self.voltages({'2.000000': '0A 0F'}), spans=((1.5, 2.5),), hit=1, changed=1)

    def test_v17_ways_to_write_times(self):
        """V17：时刻写成时长文字（与数字可以混写），或写成日期时间（日期行是2026-07-03 15:59:06），结果都与V1相同。参数: 无。返回: None。异常: 断言失败。"""
        for points in ([['1s', 350], ['3000ms', 420]], [[1, 350], ['3s', 420]], [['2026-07-03 15:59:07', 350], ['2026-07-03 15:59:09', 420]]):
            with self.subTest(points=points):
                self.check([dict(field=PV, points=points, connect='linear')], '1E5', self.voltages(V1_BYTES), hit=5, changed=3, outside_table=2)

    def test_v18_formats(self):
        """V18：V1分别写成ASC与BLF，两份输出用chronaxis can compare逐帧相同；ASC输出与原文件相比只有那三行的数据字节不同（check已逐字核对）。
        BLF作输入写BLF、写ASC，原始报文CSV作输出时，结果也相同。参数: 无。返回: None。异常: 断言失败。"""
        edits = [dict(field=PV, points=V1, connect='linear')]
        asc = self.convert(edits).files[0]
        blf = self.convert(edits, frames=dict(format='blf')).files[0]
        plain = self.convert(None, frames=dict(format='blf')).files[0]
        (self.root / 'a.blf').write_bytes(plain.read_bytes())
        again = [self.convert(edits, paths='a.blf', frames=dict(format=form)).files[0] for form in ('blf', 'asc')]
        for other in (blf, *again):
            with self.subTest(other=other.parent.name + '/' + other.name), redirect_stdout(io.StringIO()) as printed:
                self.serial += 1
                self.assertEqual(main(['can', 'compare', str(asc), str(other), '--output', str(self.root / f'cmp_{self.serial}')]), 0, printed.getvalue())
        rows = [line.split(',') for line in self.convert(edits, frames=dict(format='csv')).files[0].read_text(encoding='gbk').splitlines()[1:]]
        self.assertEqual([row[8].strip() for row in rows], [data_of(line) for line in frame_lines(asc)])

    def test_k1_to_k5_points(self):
        """K1：points与value、raw同写；K2：空列表、某一项不是两个元素；K3：时刻倒退，指出第几个点；K4：同一时刻三个点；K5：时刻不是整数纳秒。
        另有：没写points却写了它的选项；三种都没写；全是空点；值的类型不对。参数: 无。返回: None。异常: 断言失败。"""
        cases = ((dict(points=V1, value=400), '.points', 'write one of value, raw and points, not both value and points'),
                 (dict(points=V1, raw=4000), '.points', 'not both raw and points'),
                 (dict(points=[]), '.points', 'must be a list with at least one point [time, value]'),
                 (dict(points={'1': 350}), '.points', 'must be a list with at least one point'),
                 (dict(points=[[1, 350], [2]]), '.points[1]', 'point 2 must be a list of two items [time, value]'),
                 (dict(points=[1, 350]), '.points[0]', 'point 1 must be a list of two items'),
                 (dict(points=[[2, 1], [1, 2]]), '.points[1]', 'point 2 (1 s) is earlier than point 1 (2 s); write the points in time order'),
                 (dict(points=[[1, 1], [1, 2], [1, 3]]), '.points[2]', 'points 1 to 3 all have the time 1 s; one time can have at most two points'),
                 (dict(points=[[0.0000000001, 1]]), '.points[0]', 'the time of point 1 must be a whole number of nanoseconds, and 1e-10 is not'),
                 (dict(points=[['0.1ns', 1]]), '.points[0]', 'must be a whole number of nanoseconds'),
                 (dict(value=400, connect='linear'), '.connect', 'connect is only used with points'),
                 (dict(raw=4000, overflow='clamp'), '.overflow', 'overflow is only used with points'),
                 (dict(), '', 'write value (a physical value or a value-table text) or raw (the code), or points (values that change over time)'),
                 (dict(points=[[0, None], [1, None]]), '.points', 'every point is empty (null)'),
                 (dict(points=[[0, True]]), '.points[0]', 'the value of point 1 must be a number (the physical value), a text from the value table, or null'))
        for written, path, text in cases:
            with self.subTest(written=written):
                self.rejected(dict(field=PV, **written), path, text)

    def test_k6_to_k10_values_and_options(self):
        """K6：文字的点写linear；K7：取值表里没有的文字，列出表里的文字；没有取值表的信号写文字；K8：7000超出DBC范围，提示clamp或改值；
        K9：connect、outside、overflow写了不认识的值，列出可写的；K10：数字时刻与日期时间混写。另有几种看不懂的时刻。参数: 无。返回: None。异常: 断言失败。"""
        cases = ((dict(field=MODE, points=[[1, 'Discharging'], [3, 'Idle']], connect='linear'), '.connect',
                  ('texts from the value table cannot be connected with straight lines', 'write connect: previous')),
                 (dict(field=MODE, points=[[1, 'Idle'], [3, 'Sleeping']]), '.points[1]',
                  ('Sleeping is not in the value table of Mode', 'the value table has Idle, Charging, Discharging, Invalid')),
                 (dict(field=PV, points=[[1, '0x0FA0']]), '.points[0]', ("'0x0FA0' is a code, but the values of this edit are physical values of PackVoltage", 'write values: raw in this edit')),
                 (dict(field=PV, points=[[1, 350], [3, 7000]]), '.points[1]',
                  ('7000 is outside the DBC range of PackVoltage, 0 to 6553.5', 'correct the value, or write overflow: clamp')),
                 (dict(field=PV, points=V1, connect='cubic'), '.connect', ('must be previous, linear or smooth',)),
                 (dict(field=PV, points=V1, outside='zero'), '.outside', ('must be keep or hold',)),
                 (dict(field=PV, points=V1, overflow='wrap'), '.overflow', ('must be error or clamp',)),
                 (dict(field=PV, points=[[1, 350], ['2026-07-03 15:59:09', 420]]), '.points[1]',
                  ('the time of point 2 is a date and time, but the points before it have a number of seconds or a duration',)),
                 (dict(field=PV, points=[['15:59:07', 350]]), '.points[0]', ('has only a time of day; write the date too',)),
                 (dict(field=PV, points=[['2026-07-03 15:59:07+08:00', 350]]), '.points[0]', ('do not write a time zone',)),
                 (dict(field=PV, points=[['-1s', 350]]), '.points[0]', ('A duration cannot be negative', 'write seconds as a number')),
                 (dict(field=PV, points=[['soon', 350]]), '.points[0]', ('cannot read the time of point 1, "soon"',)),
                 (dict(field=PV, points=[[None, 350]]), '.points[0]', ('the time of point 1 must be a number or text',)),
                 (dict(field=PV, points=[[1e12, 350]]), '.points[0]', ('is too large',)),
                 (dict(field={'frame_id': '0x3E8', 'signal': 'Page'}, points=[[0, 1]]), '.field.signal', ('Page is the multiplexer of MuxMsg',)))
        for edit, path, texts in cases:
            with self.subTest(edit=edit):
                self.rejected(edit, path, *texts)

    def test_overflow_while_running(self):
        """运行中算出的码越界（Mode的12至15之间连直线到无效码15、1秒算出的不是点本身）：整次失败，退出码1，说明写出第几条、时刻、值与允许的码，
        结果目录里什么也不留；clamp时写最近的有效码14并计数。参数: 无。返回: None。异常: 断言失败。"""
        points = dict(field=MODE, points=[[0, 15], [2, 15]], connect='linear')
        config = self.config([points])
        output = self.root / f'out_{self.serial}'
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(output)]), 1)
        self.assertIn('edit 1: at 1 s the points give 15 (code 15), which is a code the DBC marks as invalid for Mode; the codes that can be written are 0 to 14',
                      printed.getvalue())
        self.assertEqual(list(output.iterdir()), [])
        # 算出的值写成短写法：0秒的15到3秒的14连直线，1秒是14.666667（取整为无效的15）。
        with self.assertRaises(ValueError) as caught:
            self.convert([dict(points, points=[[0, 15], [3, 14]])])
        self.assertIn('at 1 s the points give 14.666667 (code 15), which is a code the DBC marks as invalid for Mode', str(caught.exception))
        # 0、2秒是点本身，照写15；1秒是算出来的，饱和到14。
        self.check([dict(points, overflow='clamp')], '1E5',
                   {'0.000000': 'AC 0F 83 FF AF 41 50 91', '1.000000': 'AD 0F 83 FF AE 41 51 8E', '2.000000': 'AE 0F 83 FF AF 41 52 8B'},
                   hit=5, changed=3, clamped=1, outside_table=1, too_short=1)

    def test_later_edit_only_covers_written_frames(self):
        """同一信号先写定值400、再按表改1至3秒：表以外的0秒与3.5秒保持前一条写的400，前一条被覆盖的只算后一条真正写了的3帧。
        参数: 无。返回: None。异常: 断言失败。"""
        edits = [dict(field=PV, value=400), dict(field=PV, points=V1, connect='linear')]
        result = self.convert(edits)
        found = {line.split()[0]: data_of(line)[:5] for line in frame_lines(result.files[0]) if line.split()[1:3] == ['1', '1E5']}
        self.assertEqual(found, dict(V1_BYTES, **{'0.000000': 'A0 0F', '3.500000': 'A0 0F'}))
        self.assertEqual([item['frames']['overridden'] for item in result.details['edits']], [3, 0])
        # 定值改写的记录与原来相同，不带取值表的几项。
        self.assertNotIn('outside_table', result.details['edits'][0]['frames'])
        self.assertEqual(self.by_frames(edits)[1], [item['frames'] for item in result.details['edits']])

    def test_seconds_start_at_the_date_line(self):
        """秒数的起点：两个分卷一起写时从第一卷的日期算起，11至13秒落在第二卷的1至3秒；只写出第二卷那一段时，从第二卷的日期算起，同样三帧要写成1至3秒。
        合成一个文件与分开写出相同。写日期时间时两种情形写法一样。参数: 无。返回: None。异常: 断言失败。"""
        paths = self.two_volumes()
        late = [[11, 350], [13, 420]]
        dated = [['2026-07-03 15:59:17', 350], ['2026-07-03 15:59:19', 420]]
        cut = dict(ranges=[{'start': 'b.asc@0', 'end': 'b.asc@4'}])
        cases = ((late, dict(split=False), {}, '11'), (late, dict(name='{source}'), {}, '11'), (dated, dict(split=False), {}, '11'),
                 (V1, dict(split=False), cut, '1'), (dated, dict(split=False), cut, '1'))
        for points, frames, extra, first in cases:
            with self.subTest(points=points, frames=frames, extra=extra):
                edited = self.convert([dict(field=PV, points=points, connect='linear')], paths=paths, frames=frames, **extra)
                plain = self.convert(None, paths=paths, frames=frames, **extra)
                pairs = [(old, new) for before, after in zip(plain.files, edited.files) for old, new in zip(frame_lines(before), frame_lines(after)) if old != new]
                times = [f'{int(first) + step}.000000' for step in range(3)]
                self.assertEqual([(new.split()[0], data_of(new)[:5]) for _, new in pairs], list(zip(times, V1_BYTES.values())))

    def test_decoded_table_written_back_changes_nothing(self):
        """解码导出的seconds与值直接当点写回：每个信号的每一帧都是“命中、原值已相同”，写出的文件与不改写时逐字节相同；一个文件、两个分卷都成立。
        参数: 无。返回: None。异常: 断言失败。"""
        for paths in ('a.asc', self.two_volumes()):
            with self.subTest(paths=paths):
                source = dict(paths=paths, dbc_by_channel={'1': 'accept.dbc'})
                self.serial += 1
                config = self.root / f'decode_{self.serial}.json'
                config.write_text(json.dumps(dict(sources=[source], outputs=dict(decoded_csv=dict(name='d')))), encoding='utf-8')
                result = decode_can_files(config, self.root / f'dec_{self.serial}')
                with result.tables[0].open(encoding='utf-8-sig', newline='') as stream:
                    table = list(csv.reader(stream))
                messages = {'BMS_Status': '0x1E5', 'VCU1': '0x2AE', 'MuxMsg': '0x3E8', 'FloatMsg': '0x3E9'}
                edits = []
                for index in range(1, len(table[0]), 2):
                    name, inside = table[0][index].split('(', 1)
                    if name == 'Page':
                        continue  # 多路选择信号不能改。
                    points = [[float(row[index - 1]), float(row[index])] for row in table[1:] if row[index]]
                    edits.append(dict(field={'frame_id': messages[inside.split(',')[1]], 'signal': name}, points=points))
                self.assertGreaterEqual(len(edits), 13)
                frames = dict(split=False)
                edited, plain = self.convert(edits, paths=paths, frames=frames), self.convert(None, paths=paths, frames=frames)
                self.assertEqual(edited.files[0].read_bytes(), plain.files[0].read_bytes())
                for item, edit in zip(edited.details['edits'], edits):
                    frames_record = item['frames']
                    self.assertEqual((frames_record['changed'], frames_record['unchanged'], frames_record['unused_points']), (0, len(edit['points']), 0), item['text'])

    def test_source_without_a_date(self):
        """ASC没有日期行时秒数从0算起，V1照样改1至3秒；点写日期时间时报错并说明改法，退出码2，什么也不写；Python参数时报错位置写参数名。
        参数: 无。返回: None。异常: 断言失败。"""
        lines = [line for line in data.ASC_TEXT.splitlines() if not line.startswith(('date', 'Begin', 'End'))]
        (self.root / 'plain.asc').write_text('\n'.join(lines) + '\n', encoding='ascii')
        edited = self.convert([dict(field=PV, points=V1, connect='linear')], paths='plain.asc')
        found = {line.split()[0]: data_of(line)[:5] for line in frame_lines(edited.files[0]) if line.split()[1:3] == ['1', '1E5']}
        self.assertEqual(found, dict(V1_BYTES, **{'0.000000': 'AC 0F', '3.500000': 'AC 0F'}))
        points = [['2026-07-03 15:59:07', 350]]
        self.rejected(dict(field=PV, points=points), '.points', 'the points have dates and times, but the source has no date', 'write the times of the points in seconds',
                      paths='plain.asc')
        with self.assertRaises(PlanValidationError) as caught:
            convert_can_files([str(self.root / 'plain.asc')], self.root / 'python', name='out', dbc_by_channel={'1': str(self.root / 'accept.dbc')},
                              edits=[dict(field=PV, points=points)])
        self.assertEqual(caught.exception.path, 'edits[0].points')

    def test_summary_and_record(self):
        """命令行摘要与转换记录：说明行写出点数、时间范围、连接与表以外怎么办；计数、写入值的范围、最大取整误差；没用上的点有一行提醒（0.2至0.4秒之间没有帧，
        0.2秒那个点没用上）；--json的details里有同样的内容。Python参数给出的改写与配置文件相同。参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=PV, points=[[0, 350], [0.2, 360], [0.4, 370], [3, 420]], overflow='clamp')
        config = self.config([edit])
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'cli')]), 0)
        text = ('edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set from 4 points (0 s to 3 s, each value held until the next point, '
                'frames outside the table unchanged, values out of range clamped), bytes 0-1, little_endian, unsigned')
        self.assertIn(text, printed.getvalue())
        self.assertIn('5 frames hit, 4 changed, 1 outside the table, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000', printed.getvalue())
        self.assertIn('values written 350 V to 420 V, max rounding error 0 V (0 code)', printed.getvalue())
        unused = '1 of 4 had no effect, because no edited frame falls in their part of the table (values are only written into frames that exist)'
        self.assertIn('unused points: ' + unused, printed.getvalue())
        record = next((self.root / 'cli').glob('conversion_record_*.txt')).read_text(encoding='utf-8')
        rows = {line[:18].strip(): line[18:].strip() for line in record.splitlines() if line.startswith('    ')}
        self.assertIn('  ' + text, record.splitlines())
        self.assertEqual({key: rows[key] for key in ('frames hit', 'changed', 'already set', 'outside table', 'max rounding', 'values', 'unused points')},
                         {'frames hit': '5', 'changed': '4', 'already set': '0', 'outside table': '1', 'max rounding': '0 V (0 code)', 'values': '350 V to 420 V',
                          'unused points': unused})
        self.assertNotIn('clamped', rows)
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['can', 'convert', str(config), '--output', str(self.root / 'json'), '--json']), 0)
        frames = json.loads(printed.getvalue())['details']['edits'][0]['frames']
        self.assertEqual((frames['outside_table'], frames['points'], frames['unused_points'], frames['written']['maximum']), (1, 4, 1, 420.0))
        by_arguments = convert_can_files([str(self.root / 'a.asc')], self.root / 'python', name='out', dbc_by_channel={'1': str(self.root / 'accept.dbc')}, edits=[edit])
        self.assertEqual(by_arguments.files[0].read_bytes(), (self.root / 'cli' / 'out.asc').read_bytes())


if __name__ == '__main__':
    unittest.main()
