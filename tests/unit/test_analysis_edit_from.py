"""CAN-TOOLS-04/D2：改写报文的值取自分析里别的信号或派生量（from）。

2026-12-22 | [school] liuyaoze。
输入: 见analysis_edit_case：c.asc里0x1E5在0、1、2、3秒（Mode依次0、1、2、7，PackVoltage的码4012至4015，第4字节A0、A1、A2、A7），0x2AE在0.25至3.25秒、
    每0.5秒一帧（第6字节的VCU_Counter依次0至6），4秒有一帧0x700。随机对照用本文件随机造的ASC，DBC是同一份。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第39小节的手算表F1至F11逐字节断言；F12与本文件里逐帧的参考做法对照：取值照“这一刻或之前最近的一个样本、
    没过有效期、没有超过来源的记录结束”从头到尾找，读码、放位、取整用edit_run_case、edit_points_reference里的参考做法，不调用被测代码。
覆盖: 两条导出路径（直接导出与逐帧导出）、分析的两条读取路径（按列与逐组）、ASC与BLF输入，保持与失效，单位换算，文字，相加相乘，越界，另一个来源（信号表），
    校正计数器与校验码，配置检查（validate与run的退出码与改法，不需要报文文件在场），配置规范，运行清单与摘要，值历史的分段查找。
"""

from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest import mock

from jsonschema import Draft202012Validator
import numpy as np

from analysis_edit_case import RULES, data_of, frame_lines
from edit_points_reference import Layout
from edit_run_case import EditReferenceCase, take
from test_analysis_edit_values import ROOT, SPEED, VOLTAGE, AnalysisValueCase
from test_frame_edit_points import SECOND

import chronaxis.execution.column_session as column_session
import chronaxis.execution.record_edit_values as edit_values
import chronaxis.execution.record_exports as exports
from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.cli import main
from chronaxis.core.numeric import ScalarValue
from chronaxis.core.types import QualityFlag, SignalDType
from chronaxis.execution.record_value_history import RecordValueHistory
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import AnalysisError

COUNTER = dict(frame_id='0x2AE', signal='VCU_Counter')  # 第6字节低4位。
MODE = dict(frame_id='0x1E5', signal='Mode')  # 第4字节低4位，取值表0=Idle、1=Charging、2=Discharging、15=Invalid。
TEMP = dict(frame_id='0x1E5', signal='Temp')  # 第5字节，偏移-40 degC，c.asc里都是41（25 degC）。
STATE = dict(name='state', field=dict(channel=1, frame_id='0x1E5', bits=dict(byte=4, bit=0, bit_count=4)), valid_for='1.5s', choices=[[0, 'Idle'], [1, 'Charging'], [2, 'Discharging']])
LOW = dict(channel=1, frame_id='0x2AE', bits=dict(byte=6, bit=0, bit_count=4))  # F6要改的位置：0x2AE第6字节低4位。
EARLY = dict(RULES['on'], name='early', condition='mode <= 2')  # 0至3秒。
MILLI = dict(name='pack_mv', field=VOLTAGE, unit='mV', conversion=dict(scale=1000, offset=0), valid_for='1.5s')
FRAMES = (0.25, 0.75, 1.25, 1.75, 2.25, 2.75, 3.25)  # 0x2AE各帧的时刻（秒）。


def taken(name: str, field: 'dict | str' = None, **options) -> dict:
    """写一条from改写。参数: name (str): from的名字；field (dict | str): 要改的位置（文字为signal），省略为PackVoltage；options: 其余的键。返回: 配置dict。异常: 无。"""
    place = {'signal': field} if type(field) is str else {'field': field or VOLTAGE}
    return {**place, 'from': name, **options}


class AnalysisFromCase(AnalysisValueCase):
    """每次对照再加一遍分析的逐组读取路径；没有测试方法，由各测试类继承。"""

    def compare(self, edits: list, **options) -> tuple:
        """两条导出路径的对照见AnalysisValueCase.compare；另用逐组读取再跑一遍，写出的文件与计数要相同。

        参数: edits (list): 改写；options: 见plan。返回: ({(ID, 时间文字): 改后的数据字节}, 各条改写的记录)。异常: 断言失败。
        """
        changed, records = super().compare(edits, **options)
        edited, _ = self.run_plan(self.plan(edits, **options))
        with mock.patch.object(column_session, 'COLUMN_SESSION', False):
            grouped, manifest = self.run_plan(self.plan(edits, **options))
        self.assertEqual(grouped[0].read_bytes(), edited[0].read_bytes())
        self.assertEqual(manifest['run']['frame_edits'], records)
        return changed, records

    def bytes_at(self, frame_id: str, index: int, values: dict) -> dict:
        """只改一个字节的整帧预期。参数: frame_id (str): 报文ID；index (int): 第几个字节；values (dict): {秒: 这个字节}。返回: {(ID, 时间文字): 整帧数据}。异常: 无。"""
        rows = {line.split()[0]: data_of(line).split() for line in frame_lines(self.root / 'c.asc') if line.split()[1:3] == ['1', frame_id]}
        result = {}
        for time, text in values.items():
            cells = rows[f'{time:.6f}']
            result[frame_id, f'{time:.6f}'] = ' '.join([*cells[:index], text, *cells[index + 1:]])
        return result

    def fails(self, edits: list, **options) -> str:
        """两条导出路径都整次失败、不留文件，报错相同。参数: edits (list): 改写；options: 见plan。返回: 报错文字。异常: 断言失败。"""
        messages = set()
        for enabled in (True, False):
            with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', enabled), self.assertRaises(AnalysisError) as caught:
                self.run_plan(self.plan(edits, **options))
            messages.add(str(caught.exception))
            self.assertFalse((self.root / f'out_{self.serial}').exists())
        self.assertEqual(len(messages), 1)
        return messages.pop()

    def problem(self, edit: dict, **options) -> object:
        """检查配置时报错。参数: edit (dict): 改写；options: 见plan。返回: 第一条诊断。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.plan([edit], **options), base_dir=self.root)
        return caught.exception.diagnostics[0]


class AnalysisEditFromTests(AnalysisFromCase):
    """手算的用例F1至F11，运行清单、摘要与配置规范。"""

    def test_f1_f9_derived(self):
        """F1：派生量按这一帧自己的值算；F9：再加when。整列能算的派生量走按列读取。参数: 无。返回: None。异常: 断言失败。"""
        reasons, reason = [], column_session.column_session_reason
        with mock.patch.object(column_session, 'column_session_reason', side_effect=lambda session: reasons.append(reason(session)) or reasons[-1]):
            changed, records = self.compare([taken('lowered')], derived=dict(lowered='pack_voltage - 100'))
        self.assertIn(None, reasons)
        self.assertEqual(changed, self.heads('1E5', {0: 'C4 0B', 1: 'C5 0B', 2: 'C6 0B', 3: 'C7 0B'}))
        self.counts(records[0], hit=4, changed=4)
        self.assertIn('set from derived item lowered (V), bytes 0-1', records[0]['text'])
        self.assertEqual((records[0]['frames']['written']['text'], records[0]['frames']['max_rounding']['text']), ('301.2 V to 301.5 V', '0 V (0 code)'))
        changed, records = self.compare([taken('lowered', when=dict(rule='mid'))], derived=dict(lowered='pack_voltage - 100'))
        self.assertEqual(changed, self.heads('1E5', {1: 'C5 0B', 2: 'C6 0B'}))
        self.counts(records[0], hit=2, changed=2)

    def test_f2_f3_f4_held_values(self):
        """F2：写这一刻保持着的值；F3：过了有效期的帧不改；F4：第一个样本以前的帧不改。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([taken('mode', COUNTER)])
        self.assertEqual(changed, self.bytes_at('2AE', 6, dict(zip(FRAMES[1:], ('00', '01', '01', '02', '02', '07')))))
        self.counts(records[0], hit=7, changed=6, unchanged=1)
        self.assertIn('set from signal mode, byte 6 bits 0-3', records[0]['text'])
        short = dict(name='mode_short', field=MODE, valid_for='500ms')
        changed, records = self.compare([taken('mode_short', COUNTER)], signals=(short,))
        self.assertEqual(changed, self.bytes_at('2AE', 6, {1.25: '01', 2.25: '02', 3.25: '07'}))
        self.counts(records[0], hit=7, changed=3, unchanged=1, no_source_value=3)
        counter = dict(name='vcu_counter', field=COUNTER, valid_for='600ms')
        for field in (MODE, 'mode'):
            changed, records = self.compare([taken('vcu_counter', field)], signals=(counter,))
            self.assertEqual(changed, self.bytes_at('1E5', 4, {2: 'A3', 3: 'A5'}))
            self.counts(records[0], hit=4, changed=2, unchanged=1, no_source_value=1)

    def test_f5_units(self):
        """F5：派生量由mV算出；另写明单位是mV的派生量、mV的信号都换成V；绝对温度带偏移地换；温差可以加到绝对温度上；没有单位的数、常量照原数写。
        参数: 无。返回: None。异常: 断言失败。"""
        raised = {0: 'DE 0F', 1: 'DF 0F', 2: 'E0 0F', 3: 'E1 0F'}
        for derived, words in (('pack_mv + 5000', '(V)'), (dict(expr='pack_mv + 5000', unit='mV'), '(mV, converted to V)')):
            changed, records = self.compare([taken('raised')], signals=(MILLI,), derived=dict(raised=derived))
            self.assertEqual(changed, self.heads('1E5', raised))
            self.assertIn(f'set from derived item raised {words}, bytes 0-1', records[0]['text'])
        changed, records = self.compare([taken('pack_mv', apply='add')], signals=(MILLI,))
        self.assertEqual(changed, self.heads('1E5', {0: '58 1F', 1: '5A 1F', 2: '5C 1F', 3: '5E 1F'}))  # 码加倍：8024、8026、8028、8030。
        self.assertIn('add to the value in the frame, from signal pack_mv (mV, converted to V)', records[0]['text'])
        temp = dict(name='temp', field=TEMP, valid_for='1.5s')
        changed, records = self.compare([taken('warm', TEMP)], signals=(temp,), derived=dict(warm='temp + quantity(3, "delta_K")'))
        self.assertEqual(changed, self.bytes_at('1E5', 5, dict.fromkeys(range(4), '44')))  # 28 degC，码68。
        self.assertIn('(K, converted to degC)', records[0]['text'])
        self.assertEqual(records[0]['frames']['max_rounding']['code'], 0.0)
        changed, records = self.compare([taken('gap', TEMP, apply='add')], signals=(temp,), derived=dict(gap='temp - quantity(20, "degC")'))
        self.assertEqual(changed, self.bytes_at('1E5', 5, dict.fromkeys(range(4), '46')))  # 25加5 degC，码70。
        self.assertIn('(delta_K, converted to degC)', records[0]['text'])
        changed, records = self.compare([taken('fixed')], derived=dict(fixed='350'))
        self.assertEqual(changed, self.heads('1E5', dict.fromkeys(range(4), 'AC 0D')))
        self.assertIn('(no unit, taken as V)', records[0]['text'])
        # 位置本身没有单位：写signal时用signals里写的单位换算，写field时照原数写。
        place = dict(channel=1, frame_id='0x7E8', bits=dict(byte=4, byte_count=2, byte_order='big_endian', factor=0.1))
        target = dict(name='target', field=place, unit='V', valid_for='1.5s')
        rows = {('7E8', '0.600000'): '00 00 00 00 0F AC 00 00', ('7E8', '2.600000'): '00 00 00 00 0F AE 00 00'}
        for name, field, words in (('pack_mv', 'target', '(mV, converted to V)'), ('pack_voltage', place, '(V; the edited position has no unit, so the number is written as it is)')):
            changed, records = self.compare([taken(name, field)], signals=(MILLI, target))
            self.assertEqual(changed, rows)
            self.assertIn(words, records[0]['text'])

    def test_f6_texts(self):
        """F6：文字按目标的文字换成码；目标没有的文字真出现时整次失败、不留文件，没出现时不影响；目标也可以是DBC取值表里的文字。参数: 无。返回: None。异常: 断言失败。"""
        texts, when = [[5, 'Idle'], [6, 'Charging'], [7, 'Discharging']], dict(rule='early')
        options = dict(signals=(STATE,), rules=(EARLY,))
        changed, records = self.compare([taken('state', LOW, choices=texts, when=when)], **options)
        self.assertEqual(changed, self.bytes_at('2AE', 6, dict(zip(FRAMES[:6], ('05', '05', '06', '06', '07', '07')))))
        self.counts(records[0], hit=6, changed=6)
        self.assertEqual((records[0]['frames']['written']['text'], records[0]['frames']['max_rounding']), ('Idle (code 5) to Discharging (code 7)', None))
        message = self.fails([taken('state', LOW, choices=texts[:2], when=when)], **options)
        self.assertIn("edit 1: at 2.25 s the signal state gives the text 'Discharging', but no code of the bits (byte 6 bits 0-3, unsigned, value = raw) has this text "
                      '(its texts are Idle, Charging)', message)
        self.assertIn('or use when to leave these frames unchanged', message)
        until = dict(EARLY, name='until', condition='mode <= 1')
        changed, _ = self.compare([taken('state', LOW, choices=texts[:2], when=dict(rule='until'))], signals=(STATE,), rules=(until,))
        self.assertEqual(changed, self.bytes_at('2AE', 6, dict(zip(FRAMES[:4], ('05', '05', '06', '06')))))
        # Mode的7不在state的choices里：3秒没有有效值；其余三帧原值已相同。
        changed, records = self.compare([taken('state', MODE)], **options)
        self.assertEqual(changed, {})
        self.counts(records[0], hit=4, unchanged=3, no_source_value=1)

    def test_f7_f8_apply_and_overflow(self):
        """F7：加上来源的数；乘上来源的数；F8：越界省略overflow时整次失败、不留文件，clamp时饱和。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([taken('mode', apply='add')])
        self.assertEqual(changed, self.heads('1E5', {1: 'B7 0F', 2: 'C2 0F', 3: 'F5 0F'}))
        self.counts(records[0], hit=4, changed=3, unchanged=1)
        self.assertIn('add to the value in the frame, from signal mode (no unit, taken as V), bytes 0-1', records[0]['text'])
        changed, records = self.compare([taken('mode', apply='multiply')])
        self.assertEqual(changed, self.heads('1E5', {0: '00 00', 2: '5C 1F', 3: 'C9 6D'}))  # 码乘0、1、2、7：0、4013、8028、28105。
        self.assertIn('multiply the value in the frame, factor from signal mode, bytes 0-1', records[0]['text'])
        big = dict(big='pack_voltage + 7000')
        self.assertIn('edit 1: at 0 s the derived item big gives 7401.2 V (code 74012), which is outside the DBC range of PackVoltage, 0 to 6553.5', self.fails([taken('big')], derived=big))
        changed, records = self.compare([taken('big', overflow='clamp')], derived=big)
        self.assertEqual(changed, self.heads('1E5', dict.fromkeys(range(4), 'FF FF')))
        self.counts(records[0], hit=4, changed=4, clamped=4)
        self.assertIn('(V), values out of range clamped, bytes 0-1', records[0]['text'])

    def test_halves_and_float_noise(self):
        """恰好半格取偶数，不受浮点误差影响：0.1的倍数除以2，码2006、2006.5、2007、2007.5，两个半格分别取2006与2008。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([taken('half')], derived=dict(half='pack_voltage * 0.5'))
        self.assertEqual(changed, self.heads('1E5', {0: 'D6 07', 1: 'D6 07', 2: 'D7 07', 3: 'D8 07'}))
        self.assertEqual(records[0]['frames']['max_rounding']['text'], '0.05 V (0.5 code)')

    def test_values_the_rules_see(self):
        """取值与规则看到的一致：同一时刻的更新算在内；无效码（Mode的15）那一刻起没有值，不退回到更早的样本；where的结果随条件失效而失效；BLF输入结果相同。
        参数: 无。返回: None。异常: 断言失败。"""
        text = (self.root / 'c.asc').read_text(encoding='ascii').replace('   2.000000 1  1E5             Rx   d 8 AE 0F 83 FF A2', '   2.000000 1  1E5             Rx   d 8 AE 0F 83 FF AF')
        (self.root / 'invalid.asc').write_text(text, encoding='ascii')
        blf = convert_can_files([str(self.root / 'invalid.asc')], self.root / 'blf', name='i', format='blf').files[0]
        for path in ('invalid.asc', str(blf)):
            with self.subTest(path=Path(path).suffix):
                changed, records = self.compare([taken('mode', COUNTER), taken('gate', SPEED)], derived=dict(gate='where(mode >= 1, 20, 10)'), path=path)
                self.assertEqual({key: value.split()[6] for key, value in changed.items() if key[0] == '2AE'},
                                 {('2AE', f'{time:.6f}'): byte for time, byte in zip((*FRAMES[:4], 3.25), ('00', '00', '01', '01', '07'))})
                self.counts(records[0], hit=7, changed=4, unchanged=1, no_source_value=2)
                self.assertEqual({key[1]: value[:5] for key, value in changed.items()},
                                 {f'{time:.6f}': head for time, head in zip((*FRAMES[:4], 3.25), ('03 E8', '03 E8', '07 D0', '07 D0', '07 D0'))})
                self.counts(records[1], hit=7, changed=5, no_source_value=2)

    def test_f10_other_source(self):
        """F10：值取自另一个来源（信号表）；被导出的来源也参与分析时走直接导出，结果相同；两边的时间对不上时报错。
        信号表在2.5秒结束，3秒那一帧虽在有效期内，也与规则一样没有值、不改；信号表再加一行盖住整段记录时，3秒写420 V；最后一行恰在3秒时，那一刻仍算在内。
        参数: 无。返回: None。异常: 断言失败。"""
        text = 'time,setpoint\n2026-07-03 15:59:06.0,350\n2026-07-03 15:59:07.5,380\n2026-07-03 15:59:08.5,420\n'
        for name, more in (('set', ''), ('long', '2026-07-03 15:59:10.0,420\n'), ('exact', '2026-07-03 15:59:09.0,420\n')):
            (self.root / f'{name}.csv').write_text(text + more, encoding='utf-8')
        clock = dict(time_type='absolute', timezone='+08:00')

        def config(valid_for: str, rules: list, time: 'dict | None' = clock, domain: bool = False, table: str = 'set') -> dict:
            """两个来源的配置。参数: valid_for (str): 设定值的有效期；rules (list): 规则；time (dict | None): CAN来源的时间设置；domain (bool): 写明分析范围
            （这时报文另走直接导出，分析只按列读信号表）；table (str): 用哪份信号表。返回: 配置dict。异常: 无。"""
            result = self.config([taken('setpoint')], source='can')
            result['sources'][0].update(name='can', **({} if time is None else {'time': time}))
            result['sources'].append(dict(name='table', source_type='signal_csv', path=f'{table}.csv', time_column='time', time=dict(clock, unit='ISO8601')))
            result['signals'] = [dict(name='mode', source='can', field=MODE, valid_for='1.5s'), dict(name='setpoint', source='table', field='setpoint', unit='V', valid_for=valid_for)]
            if domain:
                result['dataset']['domain'] = dict(start='2026-07-03 15:59:06', end='2026-07-03 15:59:10')
            return dict(result, rules=rules)
        heads = {0: 'AC 0D', 1: 'AC 0D', 2: 'D8 0E', 3: '68 10'}
        for rules, domain in (([], False), ([RULES['mid']], False), ([], True)):
            for table, valid_for, kept in (('set', '10s', (0, 1, 2)), ('long', '10s', (0, 1, 2, 3)), ('exact', '10s', (0, 1, 2, 3)), ('set', '400ms', (0,))):
                with self.subTest(rules=len(rules), domain=domain, table=table, valid_for=valid_for):
                    files, manifest = self.run_plan(config(valid_for, rules, domain=domain, table=table))
                    rows = {(line.split()[2].upper(), f'{float(line.split()[0]):.6f}'): data_of(line).upper() for line in frame_lines(files[0]) if line.split()[1] == '1'}
                    expected = self.heads('1E5', {time: heads[time] for time in kept})
                    original = {f'{line.split()[0]}': data_of(line) for line in frame_lines(self.root / 'c.asc') if line.split()[1:3] == ['1', '1E5']}
                    for time in range(4):
                        self.assertEqual(rows['1E5', f'{time}.000000'], expected['1E5', f'{time}.000000'] if time in kept else original[f'{time}.000000'])
                    self.counts(manifest['run']['frame_edits'][0], hit=4, changed=len(kept), no_source_value=4 - len(kept))
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config('10s', [], None), base_dir=self.root)
        issue = caught.exception.diagnostics[0]
        self.assertEqual(issue.path, '$.outputs.can_frames.edits[0].from')
        self.assertIn('no synchronization basis', issue.message)

    def test_f11_config_errors(self):
        """F11：validate与run都在检查配置时报错、退出码2、给出改法，不需要报文文件在场；写得对的配置在报文文件不在时validate仍通过；转换配置写from报错。
        参数: 无。返回: None。异常: 断言失败。"""
        speed = dict(name='speed', field=SPEED, valid_for='1.5s')
        options = dict(signals=(speed, STATE), derived=dict(flag='mode >= 1', kelvin='temp + quantity(1, "delta_K")'))
        options['signals'] += (dict(name='temp', field=TEMP, valid_for='1.5s'),)
        block = dict(channel=1, frame_id='0x1E5', bits=dict(byte=5, byte_count=9))
        cases = ((taken('nope'), '.from', "'nope' is not a signal or derived item of this config", 'from takes one of these names: mode, pack_voltage, speed, state, temp, flag, kelvin'),
                 (taken('mid'), '.from', "'mid' is a rule, which has no value to write", 'write when: {rule: mid}'),
                 (taken('mode', value=1), '.from', 'not both value and from', 'delete value or from'),
                 (taken('mode', raw=1), '.from', 'not both raw and from', 'delete raw or from'),
                 (taken('mode', points=[[0, 1]]), '.from', 'not both points and from', 'delete points or from'),
                 (dict(table='x.csv', **{'from': 'mode'}), '.from', 'not both table and from', 'delete table or from'),
                 (taken('mode', connect='linear'), '.connect', 'connect is only used with values that change over a time table', 'delete connect'),
                 (taken('mode', origin='activity', when=dict(rule='mid')), '.origin', 'from takes the value of a signal at the time of each frame', 'delete origin'),
                 (taken('mode', repeat='forever'), '.repeat', 'repeat is only used with values that change over a time table', 'delete repeat'),
                 (taken('speed'), '.from', 'signal speed is in km/h, which cannot be converted to V, the unit of PackVoltage', 'works the value out in V'),
                 (taken('kelvin', TEMP, apply='add'), '.from', 'derived item kelvin is in K, which cannot be added to degC, the unit of Temp', 'take a signal of the same quantity'),
                 (taken('flag'), '.from', 'derived item flag is true or false, and a frame position holds a number', 'where(flag, 1, 0)'),
                 (taken('mode', block), '.from', '9 bytes are not a number', 'write the bytes with raw or points'),
                 (taken('state', COUNTER), '.from', 'signal state gives texts (Idle, Charging, Discharging), but VCU_Counter has no texts', 'take a signal that gives numbers'),
                 (taken('state', LOW, choices=[[0, 'Off']]), '.from', 'none of the texts of signal state (Idle, Charging, Discharging) is a text of the bits', 'use the same texts on both sides'),
                 (taken('state', 'state', apply='add'), '.apply', 'signal state gives texts, and a text can only replace what is in the frame', 'delete apply'),
                 (taken('state', 'state', choices=[[0, 'Idle']]), '.choices', 'with signal, the texts come from the choices of signal state in signals', 'delete choices here'),
                 (taken('mode', dict(frame_id='0x3E8', signal='Page')), '.field.signal', 'Page is the multiplexer of MuxMsg', 'edit the signals that depend on it instead'),
                 (dict(field=VOLTAGE), '', 'or from (the value of a signal or derived item)', ''))
        source = self.root / 'c.asc'
        source.rename(self.root / 'away.asc')
        path = self.root / 'plan.json'
        for edit, place, message, hint in cases:
            with self.subTest(edit=edit):
                path.write_text(json.dumps(self.plan([edit], **options)), encoding='utf-8')
                for command in (['validate', str(path)], ['run', str(path), '--output', str(self.root / 'none')]):
                    with redirect_stdout(io.StringIO()) as printed, redirect_stderr(printed):
                        self.assertEqual(main(command), 2, printed.getvalue())
                    for text in ('edits[0]' + place, message, hint):
                        self.assertIn(text, printed.getvalue())
                self.assertFalse((self.root / 'none').exists() and any((self.root / 'none').iterdir()))
        # 派生量本身写错时，只报它自己，不另说名字不存在。
        broken = self.plan([taken('wrong')], derived=dict(wrong='pack_voltage + mode_x'))
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(broken, base_dir=self.root)
        self.assertEqual([issue.path for issue in caught.exception.diagnostics], ['$.derived.wrong.expr'])
        path.write_text(json.dumps(self.plan([taken('mode'), taken('kelvin', TEMP)], **options)), encoding='utf-8')
        for command in ('validate', 'explain'):
            with redirect_stdout(io.StringIO()) as printed:
                self.assertEqual(main([command, str(path)]), 0)
            self.assertIn('set from signal mode (no unit, taken as V)', printed.getvalue())
            self.assertIn('set from derived item kelvin (K, converted to degC)', printed.getvalue())
            self.assertIn('conditions (when) and values taken with from are worked out from the original values', printed.getvalue())
        source.with_name('away.asc').rename(source)
        convert = dict(sources=[dict(paths='c.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(can_frames=dict(name='o', edits=[taken('mode')])))
        path.write_text(json.dumps(convert), encoding='utf-8')
        with redirect_stderr(io.StringIO()) as printed, redirect_stdout(printed):
            self.assertEqual(main(['can', 'convert', str(path), '--output', str(self.root / 'none')]), 2)
        for text in ('edits[0].from', 'a conversion config defines none', 'write the values in a file and use table'):
            self.assertIn(text, printed.getvalue())

    def test_schema_summary_and_protection(self):
        """配置规范收from；摘要写出来源、没有值的帧数与写入值的范围；打开校正时改完再算计数器与校验码。参数: 无。返回: None。异常: 断言失败。"""
        validator = Draft202012Validator(json.loads((ROOT / 'Docs' / 'Schema' / 'analysis.schema.json').read_text(encoding='utf-8')))
        self.assertTrue(validator.is_valid(self.plan([taken('mode', when=dict(rule='mid'), overflow='clamp', apply='add')])))
        for wrong in (5, '', ['mode']):
            self.assertFalse(validator.is_valid(self.plan([taken(wrong)])))
        short = dict(name='mode_short', field=MODE, valid_for='500ms')
        path = self.root / 'run.json'
        path.write_text(json.dumps(self.plan([taken('mode_short', COUNTER)], signals=(short,))), encoding='utf-8')
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['run', str(path), '--output', str(self.root / 'cli')]), 0)
        for text in ('set from signal mode_short', '7 frames hit, 3 changed, 1 already had the value, 3 without a value of the source', 'values written 0 to 7'):
            self.assertIn(text, printed.getvalue())
        guard = dict(fix_counter_checksum=True, protection=[dict(frame_id='0x1E5', counter='BMS_Counter', checksum='BMS_Checksum', algorithm='sum_xor_ff')])
        rows = []
        for enabled in (True, False):
            with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', enabled):
                files, _ = self.run_plan(self.plan([taken('lowered')], derived=dict(lowered='pack_voltage - 100'), **guard))
            rows.append({line.split()[0]: bytes.fromhex(data_of(line)) for line in frame_lines(files[0]) if [cell.upper() for cell in line.split()[1:3]] == ['1', '1E5']})
        self.assertEqual(rows[0], rows[1])
        rows = rows[0]
        self.assertEqual(sorted(rows), [f'{time}.000000' for time in range(4)])
        for data in rows.values():
            self.assertEqual(data[7], sum(data[:7]) & 0xFF ^ 0xFF)
        self.assertEqual([data[:2].hex(' ') for _, data in sorted(rows.items())], ['c4 0b', 'c5 0b', 'c6 0b', 'c7 0b'])


class ValueTrackTests(unittest.TestCase):
    """值历史按下标读出一段（read_columns）与分段查找（ValueTrack.look）。"""

    def test_look_in_small_blocks(self):
        """随机的历史（有无效的点、有没有失效时刻、末点留在内存）：一段只读2至4条，随机次序的时刻查出来与从头到尾找的相同；各种值类型都可以。参数: 无。返回: None。异常: 断言失败。"""
        source, labels = random.Random(9), ('Idle', 'Charging', 'Off')
        kinds = {SignalDType.FLOAT64: lambda: source.uniform(-5, 5), SignalDType.INT64: lambda: source.randint(-2**62, 2**62), SignalDType.UINT64: lambda: source.randint(0, 2**64 - 1),
                 SignalDType.ENUM: lambda: source.choice(labels)}
        with tempfile.TemporaryDirectory() as folder:
            for round_number in range(60):
                dtype = list(kinds)[round_number % 4]
                domain = labels if dtype is SignalDType.ENUM else ()
                budget, rows, time = ResourceBudget(1 << 24, 1 << 24), [], source.randint(-20, 20)
                history = RecordValueHistory(budget, Path(folder), dtype, labels=domain)
                try:
                    for _ in range(source.choice((0, 1, 2, 3, 9, 20))):
                        valid, end = source.random() < 0.8, source.choice((None, time + source.randint(1, 12)))
                        value = kinds[dtype]() if valid else None
                        rows.append((time, value, end))
                        history.append((time, ScalarValue(value, dtype, valid, QualityFlag.NONE if valid else QualityFlag.MISSING, domain), end))
                        time += source.randint(1, 9)
                    track = edit_values.ValueTrack(None, history, dtype)
                    with mock.patch.object(edit_values, '_BLOCK_ROWS', source.randint(2, 4)):
                        for _ in range(5):
                            times = np.array([source.randint(-30, time + 20) for _ in range(source.randint(1, 25))], dtype=np.int64)
                            good, values = track.look(times)
                            for moment, found, value in zip(times.tolist(), good.tolist(), values.tolist()):
                                last = next((row for row in reversed(rows) if row[0] <= moment), (0, None, None))
                                expected = last[1] if last[1] is not None and (last[2] is None or moment < last[2]) else None
                                self.assertEqual(found, expected is not None, (rows, moment))
                                if found:
                                    self.assertEqual(labels[value] if domain else value, expected, (rows, moment))
                    if rows:
                        with self.assertRaises(IndexError):
                            history.read_columns(0, len(rows) + 1)
                finally:
                    history.close()


# 0x1E5与0x2AE里各信号的位置，照DBC手写：(报文ID, 位版式)；gear就是DBC里的Mode。
LAYOUTS = {'volt': ('1E5', Layout(0, 16, True, False, '0.1', '0', (0, 65535))), 'gear': ('1E5', Layout(32, 4, True, False, '1', '0', (0, 15), (15,))),
           'temp': ('1E5', Layout(40, 8, True, False, '1', '-40', (0, 255))), 'speed': ('2AE', Layout(7, 16, False, False, '0.01', '0', (0, 65535))),
           'torque': ('2AE', Layout(19, 12, False, True, '0.5', '0', (-2048, 2047))), 'counter': ('2AE', Layout(48, 4, True, False, '1', '0', (0, 15)))}
FIELDS = {'volt': VOLTAGE, 'gear': MODE, 'temp': TEMP, 'speed': SPEED, 'torque': dict(frame_id='0x2AE', signal='Torque'), 'counter': COUNTER}
# 派生量：(表达式, 用到的信号, 照表达式用分数算，用到的信号有一个没有值就没有值；pick只看选中的一支)。goal来自另一个来源（信号表）。
DERIVED = {'low': ('volt - 100', ('volt',), lambda volt: volt - 100), 'half': ('volt * 0.5', ('volt',), lambda volt: volt / 2), 'slow': ('speed * 0.25', ('speed',), lambda speed: speed / 4),
           'back': ('torque * -1', ('torque',), lambda torque: -torque), 'warm': ('temp + quantity(3, "delta_K")', ('temp',), lambda temp: temp + 3),
           'gate': ('where(gear >= 3, 2, 1)', ('gear',), lambda gear: Fraction(2 if gear >= 3 else 1)), 'gap': ('volt - goal', ('volt', 'goal'), lambda volt, goal: volt - goal),
           'pick': ('where(gear >= 8, goal, volt)', ('gear', 'goal', 'volt'), None)}
# 各个位置能取哪些名字：替换时单位相同或来源没有单位，相加时另外去掉绝对温度之和。
SOURCES = {'volt': ('low', 'half', 'volt', 'gear', 'counter', 'gate'), 'speed': ('slow', 'speed', 'gear', 'gate'), 'torque': ('back', 'torque', 'gear', 'counter'),
           'temp': ('warm', 'temp', 'gear'), 'gear': ('counter', 'gear', 'gate'), 'counter': ('gear', 'counter', 'gate')}
CLOCK = dict(time_type='absolute', timezone='+08:00')  # 两个来源时都按日期时间对齐。


class AnalysisFromReferenceTests(EditReferenceCase, AnalysisFromCase):
    """F12：随机的报文、信号、派生量与改写，与逐帧的参考做法对照。"""

    table = None  # 信号表的文件名；None为只有报文一个来源。

    def plan(self, edits: 'list | None', **options) -> dict:
        """组一份配置；有信号表时加上这个来源，两边按日期时间对齐。参数: edits (list | None): 改写；options: 见AnalysisValueCase.plan。返回: 配置dict。异常: 无。"""
        config = super().plan(edits, **options)
        if self.table is not None:
            config['sources'][0].update(name='can', time=CLOCK)
            config['sources'].append(dict(name='table', source_type='signal_csv', path=self.table, time_column='time', time=dict(CLOCK, unit='ISO8601')))
            config['signals'] = [dict(item, source='table' if item['name'] == 'goal' else 'can') for item in config['signals']]
            config['outputs']['can_frames']['source'] = 'can'
        return config

    @staticmethod
    def value(source: tuple, moment: int, noise: 'Iterator | None') -> tuple:
        """一条改写在一帧上取到的物理值（EditReferenceCase.expected用）。参数: source (tuple): ('from', 按时刻取值的函数)；moment (int): 时刻（纳秒）；
        noise (Iterator | None): 不用。返回: (物理值Fraction，没有值时为None; False; False)。异常: 无。"""
        return source[1](moment), False, False

    @staticmethod
    def lookup(samples: list, valid_for: int, end: int) -> 'Callable':
        """一个信号在各时刻的值：从头到尾找这一刻或之前最近的一个样本，没过有效期、不是无效码、这一刻没有超过来源的记录结束才算数。

        参数: samples (list): [(时刻纳秒, 物理值Fraction或None), ...]，从早到晚，None为无效码；valid_for (int): 有效期（纳秒）；end (int): 来源最后一条记录的时刻。
        返回: 时刻→物理值Fraction或None。异常: 无。"""
        def find(moment: int) -> 'Fraction | None':
            """某一时刻的值。参数: moment (int): 时刻（纳秒）。返回: Fraction或None。异常: 无。"""
            last = None
            for time, value in samples:
                if time <= moment:
                    last = time, value
            return None if last is None or moment - last[0] >= valid_for or moment > end else last[1]
        return find

    def test_f12_random(self):
        """随机的两种报文（时刻是64分之一秒的整数倍，不同报文可以同时刻），6个信号各有随机的有效期，几个位置各有一至三条from改写，带when、overflow与相加相乘：
        一半的轮次另有一份信号表作第二个来源，它的开始与结束都是随机的；有的轮次最后一帧要改的报文就是记录的结束。
        直接导出、逐帧导出、逐组读取、ASC与BLF输入，写出的每一帧与计数都与参考做法相同；参考做法里有帧越界而没写clamp时，整次运行失败。参数: 无。返回: None。异常: 断言失败。"""
        source, runs, failed = random.Random(20261222), 0, 0
        for round_number in range(30):
            with self.subTest(round=round_number), mock.patch.object(edit_values, '_BLOCK_ROWS', source.choice((2, 5, 16384))):
                times = {frame_id: sorted(source.sample(range(0, 256, source.choice((1, 4))), source.randint(6, 28))) for frame_id in ('1E5', '2AE')}
                frames = []
                for time, frame_id in sorted((time, frame_id) for frame_id, own in times.items() for time in own):
                    payload = source.randbytes(8)
                    for name, (own, layout) in LAYOUTS.items():
                        if own == frame_id and source.random() < 0.5:
                            payload = self.random_payload(source, layout) if name == 'volt' else payload
                    frames.append((time * SECOND // 64, frame_id, payload))
                # 0秒先有一帧0x700：转成BLF时文件头的开始时刻取第一帧，这样两种输入的秒数相同。
                lines = [f'   {time / 1e9:.6f} 1  {frame_id}             Rx   d 8 {payload.hex(" ").upper()}' for time, frame_id, payload in frames]
                tail = [] if source.random() < 0.4 else ['   5.000000 1  700             Rx   d 8 00 00 00 00 00 00 00 00']
                stop = 5 * SECOND if tail else frames[-1][0]
                head = (self.root / 'c.asc').read_text(encoding='ascii').splitlines()[:4]
                (self.root / 'r.asc').write_text('\n'.join([*head, '   0.000000 1  700             Rx   d 8 00 00 00 00 00 00 00 00', *lines, *tail, 'End TriggerBlock']) + '\n', encoding='ascii')
                # 有效期错开半毫秒：BLF的时刻有不到1微秒的误差，恰在失效那一刻的帧归哪边不作比较。
                valid = {name: source.choice((2, 10, 45, 200)) * SECOND // 64 + 500000 for name in LAYOUTS}
                signals = tuple(dict(name=name, field=FIELDS[name], valid_for=f'{valid[name]}ns') for name in LAYOUTS)
                look = {}
                for name, (own, layout) in LAYOUTS.items():
                    codes = [(time, take(layout, payload)) for time, frame_id, payload in frames if frame_id == own]
                    look[name] = self.lookup([(time, None if code in layout.invalid else code * Fraction(layout.factor) + Fraction(layout.offset)) for time, code in codes], valid[name], stop)
                self.table = f'goal_{round_number}.csv' if round_number % 2 else None
                if self.table is not None:
                    # 信号表的时刻错开0.3毫秒，免得与BLF里有微小误差的时刻恰好相等。
                    goals = [(time * SECOND // 64 + 300000, Fraction(source.randint(0, 9000), 20)) for time in sorted(source.sample(range(0, 280), source.randint(1, 12)))]
                    (self.root / self.table).write_text('time,goal\n' + ''.join(f'2026-07-03 15:59:{6 + time / 1e9:012.9f},{float(value)}\n' for time, value in goals), encoding='utf-8')
                    holding = source.choice((10, 45, 200)) * SECOND // 64 + 500000
                    signals += (dict(name='goal', field='goal', unit='V', valid_for=f'{holding}ns'),)
                    look['goal'] = self.lookup(goals, holding, goals[-1][0])
                for name, (_, needs, work) in DERIVED.items():
                    if set(needs) <= set(look) and name != 'pick':
                        look[name] = lambda moment, needs=needs, work=work: None if None in (found := [look[need](moment) for need in needs]) else work(*found)
                look['pick'] = lambda moment: None if (gear := look['gear'](moment)) is None else look['goal' if gear >= 8 else 'volt'](moment)
                rules = (dict(RULES['on'], name='busy', condition='gear >= 4'), dict(RULES['on'], name='fast', condition='speed > 300 or counter < 8'))
                # 活动不含终点：记录的最后一刻不在活动里。
                inside = {'busy': lambda moment: moment < stop and (look['gear'](moment) or 0) >= 4,
                          'fast': lambda moment: moment < stop and ((look['speed'](moment) or 0) > 300 or look['counter'](moment) is not None and look['counter'](moment) < 8)}
                edits, chains = [], {}
                for target in source.sample(list(LAYOUTS), source.randint(1, 4)):
                    for _ in range(source.randint(1, 3)):
                        apply = source.choice(('set', 'set', 'add', 'multiply'))
                        names = [name for name in SOURCES[target] if name not in ('warm', 'temp')] if apply == 'add' else ('gear', 'gate') if apply == 'multiply' else SOURCES[target]
                        if target == 'volt' and self.table is not None and apply != 'multiply' and source.random() < 0.7:
                            names = ('goal', 'gap', 'pick')
                        name, rule = source.choice(names), source.choice((None, None, 'busy', 'fast'))
                        edit = taken(name, FIELDS[target], apply=apply, overflow=source.choice(('clamp', 'clamp', 'clamp', 'clamp', 'error')), **({} if rule is None else {'when': dict(rule=rule)}))
                        chains.setdefault(target, []).append((len(edits), edit, look[name], None if rule is None else inside[rule]))
                        edits.append(edit)
                derived = {name: DERIVED[name][0] for name in DERIVED if any(edit['from'] == name for edit in edits)}
                payloads, counts, broken = {index: frame[2] for index, frame in enumerate(frames)}, {}, False
                for target, chain in chains.items():
                    frame_id, layout = LAYOUTS[target]
                    members = [index for index, frame in enumerate(frames) if frame[1] == frame_id]
                    found = self.expected(layout, [(edit, ('from', find)) for _, edit, find, _ in chain], [(frames[index][0], 1, payloads[index]) for index in members],
                                          lambda number, place, chain=chain, members=members: frames[members[place]][0] if chain[number][3] is None or chain[number][3](frames[members[place]][0]) else None)
                    if found is None:
                        broken = True
                        continue
                    payloads.update(zip(members, found[0]))
                    counts.update({chain[number][0]: (len(members), count) for number, count in enumerate(found[1])})
                options = dict(signals=signals, derived=derived, rules=rules)
                if broken:
                    # 几条改写都越界时，整批套用先报列在前面的一条，逐帧套用先报时刻早的一条，所以只核对都失败。
                    for enabled in (True, False):
                        with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', enabled), self.assertRaisesRegex(AnalysisError, 'Correct the '):
                            self.run_plan(self.plan(edits, path='r.asc', **options))
                    failed += 1
                    continue
                expected = {(frame[1], f'{frame[0] / 1e9:.6f}'): payloads[index].hex(' ').upper() for index, frame in enumerate(frames) if payloads[index] != frame[2]}
                blf = convert_can_files([str(self.root / 'r.asc')], self.root / f'blf_{round_number}', name='r', format='blf').files[0]
                results = [self.compare(edits, path='r.asc', **options)]
                for enabled in (True, False):
                    # BLF输入：两条导出路径的首末时刻有不到1微秒的差别（浮点秒），所以不经compare逐项比较，各自与参考做法对照。
                    with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', enabled):
                        files, manifest = self.run_plan(self.plan(edits, path=str(blf), **options))
                    rows = [(line.split()[2].upper(), f'{float(line.split()[0]):.6f}', data_of(line).upper()) for line in frame_lines(files[0]) if line.split()[2] != '700']
                    self.assertEqual([row[:2] for row in rows], [(frame[1], f'{frame[0] / 1e9:.6f}') for frame in frames])
                    results.append(({row[:2]: row[2] for row, frame in zip(rows, frames) if row[2] != frame[2].hex(' ').upper()}, manifest['run']['frame_edits']))
                for changed, records in results:
                    self.assertEqual(changed, expected)
                    for number, record in enumerate(records):
                        size, count = counts[number]
                        self.counts(record, hit=size - count['missed'], no_source_value=count['skipped'],
                                    **{key: count[key] for key in ('changed', 'unchanged', 'original_invalid', 'original_out_of_range', 'clamped', 'overridden')})
                runs += 1
        self.assertGreater(runs, 15)
        self.assertGreater(failed, 0)


if __name__ == '__main__':
    unittest.main()
