"""CAN-TOOLS-04/D1：分析配置里的改写用取值表、取值文件、波形、相加相乘与字节串，以及从每次活动、片段的开始算起（origin: activity）。

2026-12-22 | [school] liuyaoze。
输入: 见analysis_edit_case：c.asc里0x1E5在0、1、2、3秒（Mode依次0、1、2、7，PackVoltage的码4012至4015，第4字节A0、A1、A2、A7），0x2AE在0.25至3.25秒、
    每0.5秒一帧，4秒有一帧0x700。规则twice活动两次（0至1秒、2至3秒），on从1秒到会话终点，mid是1至3秒，edge是2秒的一刻，second是1秒与3秒的两刻；
    窗口around的片段是1至3秒，near的片段是1至3.5秒与3秒至结束（有重叠）。这些活动与片段由分析算出，实跑核对过与手算相同。
真值依据: 方案Docs/Plans/CAN-TOOLS-04.md第十五节第36小节的手算表N1至N13逐字节断言；N14与edit_run_case里逐帧的参考做法对照，
    活动与片段用上面手算的时刻，不从程序取。
覆盖: 两条导出路径（直接导出与逐帧导出）、ASC与BLF输入，信号定义里的choices，配置检查（validate与run的退出码与改法，不需要报文文件在场），
    配置规范，运行清单与摘要，重叠的时间段的定位。
"""

import csv
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import random
import unittest
from unittest import mock

from jsonschema import Draft202012Validator
import numpy as np

from analysis_edit_case import RULES, SIGNALS, AnalysisEditCase, data_of, frame_lines
from edit_run_case import EditReferenceCase
from edit_points_reference import Layout
from test_frame_edit_points import LAYOUTS, SECOND

import chronaxis.execution.record_exports as exports
from chronaxis import AnalysisPlan
from chronaxis.can_convert import convert_can_files
from chronaxis.can_decode import decode_can_files
from chronaxis.cli import main
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.errors import AnalysisError
from chronaxis.results.frame_edit import NEVER, EditContext, _Spans, read_edits

ROOT = Path(__file__).resolve().parents[2]
SPEED = dict(frame_id='0x2AE', signal='VehSpd')  # 第0、1字节，Motorola无符号16位，系数0.01。
VOLTAGE = dict(frame_id='0x1E5', signal='PackVoltage')  # 第0、1字节，Intel无符号16位，系数0.1。
MORE_RULES = {'twice': dict(name='twice', rule_type='condition_duration', condition='mode < 1 or (mode > 1 and mode < 3)', minimum_duration='0s', duration_comparison='>='),
              'second': dict(name='second', rule_type='rising_edge', condition='mode > 0 and mode < 2 or mode > 2')}
AROUND = dict(name='around', rule='edge', anchor='point', pre='1s', post='1s', merge='none')
NEAR = dict(name='near', rule='second', anchor='point', pre='0s', post='2.5s', merge='none')
SPANS = {('rule', 'twice'): ((0, 1), (2, 3)), ('rule', 'on'): ((1, 4),), ('rule', 'mid'): ((1, 3),), ('window', 'around'): ((1, 3),),
         ('window', 'near'): ((1, 3.5), (3, 4))}  # 手算的活动与片段（秒，起点含、终点不含）。
EXP = {'type': 'exp', 'from': 400, 'to': 300, 'tau': '1s'}
SAW = {'type': 'saw', 'low': 0, 'high': 40, 'period': '2s', 'rise': 1}


class AnalysisValueCase(AnalysisEditCase):
    """加上这里用到的规则、窗口，并把每次运行都对照逐帧导出。"""

    def plan(self, edits: 'list | None', signals: tuple = (), derived: 'dict | None' = None, rules: tuple = (), **frames) -> dict:
        """组一份分析配置：全部规则与窗口都在，改写用哪个都行。参数: edits (list | None): 改写；signals (tuple): 另加的信号；derived (dict | None): 派生量名→表达式；
        rules (tuple): 另加的规则；frames: outputs.can_frames的其余项，path为输入文件。返回: 配置dict。异常: 无。"""
        source = frames.pop('path', 'c.asc')
        config = self.config(edits, (), (), **frames)
        config.update(rules=[RULES[name] for name in ('on', 'mid', 'edge')] + [*MORE_RULES.values(), *rules], windows=[AROUND, NEAR], signals=[*SIGNALS, *signals])
        if derived:
            config['derived'] = {name: dict(expr=text) if type(text) is str else text for name, text in derived.items()}
        config['sources'][0]['paths'] = [source]
        return config

    def compare(self, edits: list, **options) -> tuple:
        """运行带改写与不带改写的配置，逐行比较；再走逐帧导出，结果与计数要相同。

        参数: edits (list): 改写；options: 见plan。返回: ({(ID, 时间文字): 改后的数据字节}, 各条改写的记录)。异常: 断言失败。
        """
        content = lambda path: [(parts[2].upper(), f'{float(parts[0]):.6f}', data_of(line).upper()) for line in frame_lines(path) for parts in [line.split()]]
        plain, _ = self.run_plan(self.plan(None, **options))
        edited, manifest = self.run_plan(self.plan(edits, **options))
        with mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', False):
            by_frame, frame_manifest = self.run_plan(self.plan(edits, **options))
        before, after = content(plain[0]), content(edited[0])
        self.assertEqual(content(by_frame[0]), after)
        records = manifest['run']['frame_edits']
        self.assertEqual([item['frames'] for item in frame_manifest['run']['frame_edits']], [item['frames'] for item in records])
        self.assertEqual([item[:2] for item in before], [item[:2] for item in after])
        return {item[:2]: item[2] for item, old in zip(after, before) if item != old}, records

    def heads(self, frame_id: str, heads: dict) -> dict:
        """由前两个字节写出整帧的预期。参数: frame_id (str): 报文ID；heads (dict): {秒: 前两个字节}。返回: {(ID, 时间文字): 整帧数据}。异常: 无。"""
        rows = {line.split()[0]: data_of(line) for line in frame_lines(self.root / 'c.asc') if line.split()[1:3] == ['1', frame_id]}
        return {(frame_id, f'{time:.6f}'): head + rows[f'{time:.6f}'][5:] for time, head in heads.items()}

    def counts(self, record: dict, **expected) -> None:
        """核对一条改写的计数，没写的应为0。参数: record (dict): 运行清单里的一项；expected: 预期。返回: None。异常: 断言失败。"""
        for key in ('hit', 'changed', 'unchanged', 'outside_table', 'empty_point', 'original_invalid', 'original_out_of_range', 'clamped', 'overridden', 'too_short', 'no_source_value'):
            self.assertEqual(record['frames'].get(key, 0), expected.get(key, 0), key)


class AnalysisEditValueTests(AnalysisValueCase):
    """手算的用例N1至N13，运行清单、摘要与配置规范。"""

    def test_n1_n2_points_per_activity(self):
        """N1：两次活动各放一遍同一张表；N2：去掉origin时从日期行算起，第二次活动里的帧在表以外。参数: 无。返回: None。异常: 断言失败。"""
        edit = dict(field=SPEED, points=[[0, 10], [1, 30]], connect='linear', when=dict(rule='twice'))
        changed, records = self.compare([dict(edit, origin='activity')])
        self.assertEqual(changed, self.heads('2AE', {0.25: '05 DC', 0.75: '09 C4', 2.25: '05 DC', 2.75: '09 C4'}))
        self.counts(records[0], hit=4, changed=4)
        self.assertIn('set from 2 points (0 s to 1 s from the start of each activity, straight lines between points', records[0]['text'])
        changed, records = self.compare([edit])
        self.assertEqual(changed, self.heads('2AE', {0.25: '05 DC', 0.75: '09 C4'}))
        self.counts(records[0], hit=4, changed=2, outside_table=2)
        # 每次活动里各自重复：一遍0.5秒，0.25、0.75秒都在一遍的正中。
        changed, _ = self.compare([dict(field=SPEED, points=[[0, 10], [0.5, 30]], connect='linear', repeat='forever', origin='activity', when=dict(rule='twice'))])
        self.assertEqual(changed, self.heads('2AE', {time: '07 D0' for time in (0.25, 0.75, 2.25, 2.75)}))

    def test_n3_n4_n5_waves_and_windows(self):
        """N3：指数从活动的开始衰减，写signal；N4：取值表从窗口片段的开始算起；N5：锯齿从活动的开始与从日期行算起不同。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([dict(signal='pack_voltage', wave=EXP, origin='activity', when=dict(rule='on'))])
        self.assertEqual(changed, self.heads('1E5', {1: 'A0 0F', 2: '28 0D', 3: '3F 0C'}))
        self.counts(records[0], hit=3, changed=3)
        self.assertIn('time from the start of each activity)', records[0]['text'])
        changed, _ = self.compare([dict(field=SPEED, points=[[0, 0], [2, 40]], connect='linear', origin='activity', when=dict(window='around'))])
        self.assertEqual(changed, self.heads('2AE', {1.25: '01 F4', 1.75: '05 DC', 2.25: '09 C4', 2.75: '0D AC'}))
        times, codes = (1.25, 1.75, 2.25, 2.75, 3.25), ('01 F4', '05 DC', '09 C4', '0D AC')
        changed, _ = self.compare([dict(field=SPEED, wave=SAW, origin='activity', when=dict(rule='on'))])
        self.assertEqual(changed, self.heads('2AE', dict(zip(times, (*codes, codes[0])))))
        changed, _ = self.compare([dict(field=SPEED, wave=SAW, when=dict(rule='on'))])
        self.assertEqual(changed, self.heads('2AE', dict(zip(times, (codes[2], codes[3], *codes[:3])))))

    def test_n6_n7_apply_and_noise(self):
        """N6：活动里加5 V；N7：噪声按活动里命中的帧编号，1、2、3秒用第0、1、2个随机数；写成几份导出时每份各自从头取数。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([dict(field=VOLTAGE, value=5, apply='add', when=dict(rule='mid'))])
        self.assertEqual(changed, self.heads('1E5', {1: 'DF 0F', 2: 'E0 0F'}))
        self.counts(records[0], hit=2, changed=2)
        noise = dict(field=VOLTAGE, wave={'type': 'noise', 'min': 350, 'max': 420, 'seed': 7})
        changed, _ = self.compare([dict(noise, when=dict(rule='on'))])
        self.assertEqual(changed, self.heads('1E5', {1: '62 0F', 2: '20 10', 3: 'CB 0F'}))
        # 按窗口的片段分别导出：near的两个片段各写一份，3秒的一帧在两份里，第一份里是第2个随机数，第二份里是第0个。
        files, _ = self.run_plan(self.plan([noise], scope=dict(window='near'), name='out_{n}'))
        codes = [[data_of(line)[:5].upper() for line in frame_lines(path) if line.split()[1:3] == ['1', '1E5']] for path in files]
        self.assertEqual(codes, [['62 0F', '20 10', 'CB 0F'], ['62 0F']])

    def test_n8_choices_of_a_signal(self):
        """N8：signal指的信号定义里有choices，取值表写其中的文字；结果是true、false的不能用来写，写数可以；有系数的位置里choices的码是解码后的值；
        DBC信号定义里另写了choices时照它，没有时照DBC的取值表。参数: 无。返回: None。异常: 断言失败。"""
        state = dict(name='state', field=dict(channel=1, frame_id='0x1E5', bits=dict(byte=4, bit=0, bit_count=4)), valid_for='1.5s', choices=[[0, 'Idle'], [1, 'Charging'], [2, 'Discharging']])
        # 方案的N8没写outside，却预期3秒（在最后一个点以后）也写Idle；按表以外省略为不改的规则，3秒不变，加outside: hold时才与预期的字节、计数相同。
        edit = dict(signal='state', points=[[0, 'Charging'], [2, 'Idle']])
        kept, kept_records = self.compare([edit], signals=(state,))
        changed, records = self.compare([dict(edit, outside='hold')], signals=(state,))
        rows = {line.split()[0]: data_of(line).split() for line in frame_lines(self.root / 'c.asc') if line.split()[1:3] == ['1', '1E5']}
        fourth = lambda times: {('1E5', f'{time}.000000'): ' '.join([*rows[f'{time}.000000'][:4], byte, *rows[f'{time}.000000'][5:]]) for time, byte in times.items()}
        self.assertEqual(changed, fourth({0: 'A1', 2: 'A0', 3: 'A0'}))
        self.counts(records[0], hit=4, changed=3, unchanged=1)
        self.assertEqual(kept, fourth({0: 'A1', 2: 'A0'}))
        self.counts(kept_records[0], hit=4, changed=2, unchanged=1, outside_table=1)
        self.assertEqual(records[0]['frames']['written']['text'], 'Idle (code 0) to Charging (code 1)')
        doubled = dict(state, name='doubled', field=dict(state['field'], bits=dict(byte=4, bit=0, bit_count=4, factor=2)), choices=[[0, 'Low'], [2, 'High'], [5, 'Never']])
        changed, _ = self.compare([dict(signal='doubled', value='High')], signals=(doubled,))
        self.assertEqual(changed, fourth({0: 'A1', 2: 'A1', 3: 'A1'}))
        flag = dict(state, name='flag', choices=[[0, False], [1, True]], dtype='bool')
        named = dict(name='named', field=dict(frame_id='0x1E5', signal='Mode'), valid_for='1.5s', dtype='enum', choices=[[0, 'Off'], [1, 'On'], [2, 'High'], [7, 'Other']])
        self.assertEqual(self.compare([dict(signal='flag', value=1)], signals=(flag,))[0], fourth({0: 'A1', 2: 'A1', 3: 'A1'}))
        self.assertEqual(self.compare([dict(signal='named', value='On')], signals=(named,))[0], fourth({0: 'A1', 2: 'A1', 3: 'A1'}))
        self.assertEqual(self.compare([dict(signal='mode', value='Charging')])[0], fourth({0: 'A1', 2: 'A1', 3: 'A1'}))
        cases = ((dict(signal='state', value='Sleeping'), 'value', 'Sleeping is not in the choices of', 'choices has Idle, Charging, Discharging'),
                 (dict(signal='doubled', value='Never'), 'value', 'Never is not in the choices of', 'choices has Low, High'),
                 (dict(signal='flag', value='on'), 'value', "'on' is a text, but signal flag has no choices that say which code it stands for", 'add choices to signal flag in signals'),
                 (dict(signal='named', value='Charging'), 'value', 'Charging is not in the choices of Mode', 'choices has Off, On, High, Other'),
                 (dict(signal='state', raw='AA BB'), 'raw', "'AA BB' is a byte string", 'or write field with bits instead of signal'))
        for edit, path, message, hint in cases:
            with self.subTest(edit=edit), self.assertRaises(PlanValidationError) as caught:
                AnalysisPlan.from_dict(self.plan([edit], signals=(state, doubled, flag, named)), base_dir=self.root)
            issue = caught.exception.diagnostics[0]
            self.assertEqual(issue.path, '$.outputs.can_frames.edits[0].' + path)
            self.assertIn(message, issue.message)
            self.assertIn(hint, issue.hint)

    def test_n9_blf_starts_at_zero(self):
        """N9：活动开始的那一帧t恰好是0，只有它被改；输入用ASC与由它转成的BLF，结果相同。参数: 无。返回: None。异常: 断言失败。"""
        blf = convert_can_files([str(self.root / 'c.asc')], self.root / 'blf', name='c', format='blf').files[0]
        edit = dict(field=VOLTAGE, points=[[0, 400]], origin='activity', when=dict(rule='on'))
        for path in ('c.asc', str(blf)):
            with self.subTest(path=Path(path).suffix):
                changed, records = self.compare([edit], path=path)
                self.assertEqual(changed, self.heads('1E5', {1: 'A0 0F'}))
                self.counts(records[0], hit=3, changed=1, outside_table=2)
        # 时刻型事件只改恰在那一刻的帧，t是0。
        changed, records = self.compare([dict(edit, when=dict(rule='edge'))])
        self.assertEqual(changed, self.heads('1E5', {2: 'A0 0F'}))
        self.counts(records[0], hit=1, changed=1)

    def test_n10_n11_bytes_and_table(self):
        """N10：字节串只在活动里写；N11：can decode导出的表不改写回，导出逐字节相同；PackVoltage一列全改成350并加when后，只有活动里的两帧变；
        运行清单里写出取值文件，摘要列出它。参数: 无。返回: None。异常: 断言失败。"""
        block = dict(channel=1, frame_id='0x1E5', bits=dict(byte=5, byte_count=3))
        changed, records = self.compare([dict(field=block, raw='11 22 33', when=dict(rule='mid'))])
        self.assertEqual(changed, {('1E5', '1.000000'): 'AD 0F 83 FF A1 11 22 33', ('1E5', '2.000000'): 'AE 0F 83 FF A2 11 22 33'})
        self.assertIn('bits (bytes 5-7) in frames 0x1E5 on channel 1, set to 11 22 33', records[0]['text'])
        config = dict(sources=[dict(paths='c.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(decoded_csv=dict(name='t', signals=[VOLTAGE, SPEED])))
        (self.root / 'decode.json').write_text(json.dumps(config), encoding='utf-8')
        table = decode_can_files(self.root / 'decode.json', self.root / 'decoded').tables[0]
        plain, _ = self.run_plan(self.plan(None))
        back, manifest = self.run_plan(self.plan([dict(table=str(table.relative_to(self.root)))]))
        self.assertEqual(back[0].read_bytes(), plain[0].read_bytes())
        records = manifest['run']['frame_edits']
        self.assertEqual([(item['frames']['hit'], item['frames']['changed']) for item in records], [(4, 0), (7, 0)])
        self.assertEqual(records[0]['table'], {'where': '$.outputs.can_frames.edits[0].table', 'files': [{'name': 't.csv', 'rows': 7}]})
        with table.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        place = rows[0].index('PackVoltage(1,BMS_Status,accept.dbc)')
        with (self.root / 'edited.csv').open('w', encoding='utf-8', newline='') as stream:
            csv.writer(stream).writerows([rows[0]] + [[('350' if index == place and cell else cell) for index, cell in enumerate(row)] for row in rows[1:]])
        edit = dict(table='edited.csv', when=dict(rule='mid'))
        self.assertEqual(self.compare([edit])[0], self.heads('1E5', {1: 'AC 0D', 2: 'AC 0D'}))
        path = self.root / 'run.json'
        path.write_text(json.dumps(self.plan([edit])), encoding='utf-8')
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['run', str(path), '--output', str(self.root / 'cli')]), 0)
        self.assertIn('edited.csv (7 rows): 2 columns used as edits 1 to 2', printed.getvalue())
        self.assertIn('values written 350 V, max rounding error 0 V (0 code)', printed.getvalue())

    def test_n12_overlapping_segments(self):
        """N12：两个片段重叠时一帧按包含它的、开始最晚的那个片段算，3.25秒从3秒算起。参数: 无。返回: None。异常: 断言失败。"""
        changed, records = self.compare([dict(field=SPEED, points=[[0, 10], [4, 50]], connect='linear', origin='activity', when=dict(window='near'))])
        self.assertEqual(changed, self.heads('2AE', {1.25: '04 E2', 1.75: '06 D6', 2.25: '08 CA', 2.75: '0A BE', 3.25: '04 E2'}))
        self.counts(records[0], hit=5, changed=5)

    def test_n13_config_errors(self):
        """N13：validate与run都在检查配置时报错、退出码2、给出改法，不需要报文文件在场：origin: activity没写when、写origin: range、点越界、状态文字连直线、
        文字相加、日期时间的点配activity、signal同时写choices；转换配置写origin: activity。写得对的配置在报文文件不在时validate仍通过。参数: 无。返回: None。异常: 断言失败。"""
        points, mode, when = [[0, 10], [1, 30]], dict(frame_id='0x1E5', signal='Mode'), dict(rule='on')
        cases = ((dict(field=SPEED, points=points, origin='activity'), '.origin', 'this edit has no when that says which activities', 'write when: {rule: its name}'),
                 (dict(field=SPEED, points=points, origin='range', when=when), '.origin', 'an analysis config has no ranges', 'write origin: activity and when: {rule: its name}'),
                 (dict(field=SPEED, points=points, origin='start', when=when), '.origin', 'must be file or activity', ''),
                 (dict(field=VOLTAGE, points=[[0, 400], [1, 7000]]), '.points[1]', '7000 is outside the DBC range of PackVoltage, 0 to 6553.5', 'overflow: clamp'),
                 (dict(field=mode, points=[[0, 'Idle'], [1, 'Charging']], connect='linear'), '.connect', 'texts from the value table cannot be connected with straight lines', 'connect: previous'),
                 (dict(field=mode, value='Charging', apply='add'), '.apply', "'Charging' is a text", 'write the values as numbers'),
                 (dict(field=SPEED, points=[['2026-07-03 15:59:07', 1]], origin='activity', when=when), '.points[0]', 'origin: activity counts from the start of each activity',
                  'write the times in seconds after the start of the activity'),
                 (dict(signal='mode', choices=[[0, 'Idle']], value='Idle'), '.choices', 'with signal, the texts come from the choices of signal mode in signals', 'delete choices here'),
                 (dict(signal='mode', table='x.csv'), '.signal', 'write table without signal', 'delete signal'),
                 (dict(table='missing.csv'), '.table', 'missing.csv does not exist', 'a relative path starts at the folder of the config file'),
                 (dict(field=SPEED, wave=dict(type='sine', amplitude=1, period='0s')), '.wave.period', 'period must be longer than 0', ''),
                 (dict(field=SPEED), '', 'or wave (a built-in waveform)', ''),
                 (dict(field=SPEED, value=1, unknown=1), '.unknown', "unknown fields ['unknown']", ''))
        source = self.root / 'c.asc'
        source.rename(self.root / 'away.asc')
        path = self.root / 'plan.json'
        for edit, place, message, hint in cases:
            with self.subTest(edit=edit):
                path.write_text(json.dumps(self.plan([edit])), encoding='utf-8')
                for command in (['validate', str(path)], ['run', str(path), '--output', str(self.root / 'none')]):
                    with redirect_stdout(io.StringIO()) as printed, redirect_stderr(printed):
                        self.assertEqual(main(command), 2, printed.getvalue())
                    for text in ('edits[0]' + place, message, hint):
                        self.assertIn(text, printed.getvalue())
                self.assertFalse((self.root / 'none').exists() and any((self.root / 'none').iterdir()))
        good = dict(field=SPEED, points=points, connect='linear', origin='activity', when=when)
        path.write_text(json.dumps(self.plan([good])), encoding='utf-8')
        with redirect_stdout(io.StringIO()) as printed:
            self.assertEqual(main(['validate', str(path)]), 0)
        self.assertIn('set from 2 points (0 s to 1 s from the start of each activity', printed.getvalue())
        source.with_name('away.asc').rename(source)
        convert = dict(field=SPEED, points=points, origin='activity')
        path.write_text(json.dumps(dict(sources=[dict(paths='c.asc', dbc_by_channel={'1': 'accept.dbc'})], outputs=dict(can_frames=dict(name='o', edits=[convert])))), encoding='utf-8')
        with redirect_stderr(io.StringIO()) as printed, redirect_stdout(printed):
            self.assertEqual(main(['can', 'convert', str(path), '--output', str(self.root / 'none')]), 2)
        self.assertIn('a conversion config has no rules', printed.getvalue())
        self.assertIn('write origin: range and ranges', printed.getvalue())

    def test_overflow_at_run_time(self):
        """写出时才知道的越界使整次运行失败，说明写出离活动开始多久。参数: 无。返回: None。异常: 断言失败。"""
        for enabled in (True, False):
            with self.subTest(direct=enabled), mock.patch.object(exports, 'DIRECT_EXPORT_ENABLED', enabled), self.assertRaises(AnalysisError) as caught:
                self.run_plan(self.plan([dict(field=SPEED, wave=dict(type='sine', offset=650, amplitude=10, period='1s'), origin='activity', when=dict(rule='on'))]))
            self.assertIn('edit 1: at 0.25 s after the start of its activity the wave gives 660 km/h', str(caught.exception))

    def test_schema_accepts_the_new_keys(self):
        """配置规范与实现一致：上面用到的写法都通过规范，写错的值与参数不通过；规范查出而读取改写时没有查出的仍会报出。参数: 无。返回: None。异常: 断言失败。"""
        validator = Draft202012Validator(json.loads((ROOT / 'Docs' / 'Schema' / 'analysis.schema.json').read_text(encoding='utf-8')))
        state = dict(channel=1, frame_id='0x1E5', bits=dict(byte=4, bit=0, bit_count=4))
        good = [dict(field=SPEED, points=[[0, 10], ['1s', None], ['2026-07-03 15:59:08', 'Idle']], connect='smooth', outside='hold', overflow='clamp', repeat='forever', period='2s'),
                dict(field=SPEED, points=[[0, 1]], origin='activity', when=dict(rule='on'), apply='multiply', repeat=3, period=1.5),
                dict(field=state, choices=[[0, 'Idle']], value='Idle'), dict(field=dict(state, bits=dict(byte=0, byte_count=64)), raw='AA BB'),
                dict(table=['a.csv', 'b.csv'], columns=['x'], signals=[dict(state, name='state', choices=[[0, 'Idle']])], when=dict(window='near')),
                *(dict(field=SPEED, wave=wave) for wave in (EXP, SAW, dict(type='sine', amplitude=1, period=2, phase=90), dict(type='pulse', low=0, high=1, period='1s', duty=0.2),
                                                            dict(type='noise', mean=1, sigma=2), dict(type='noise', min=1, max=2, seed=3)))]
        bad = [dict(field=SPEED, points=[[0, 10, 1]]), dict(field=SPEED, points=[]), dict(field=SPEED, value=1, origin='range'), dict(field=SPEED, value=1, apply='plus'),
               dict(field=SPEED, wave=dict(type='square')), dict(field=SPEED, wave=dict(type='sine', period='1s')), dict(field=SPEED, wave=dict(EXP, phase=1)),
               dict(field=SPEED, wave=dict(type='pulse', low=0, high=1, period='1s', duty=1)), dict(field=SPEED, wave=dict(type='noise', mean=1, sigma=2, min=0)),
               dict(field=dict(state, bits=dict(byte=0, byte_count=65)), raw='AA BB'), dict(field=state, choices=[[0, 'Idle', 1]], value='Idle'), dict(table=[]), dict(field=SPEED, value=1, repeat=0)]
        for edits, expected in ((good, True), (bad, False)):
            for edit in edits:
                with self.subTest(edit=edit):
                    self.assertEqual(validator.is_valid(self.plan([edit])), expected)
        # 规范不通过而read_edits没有查出时（这里换掉read_edits来造出这种情形），仍报出规范查出的问题。
        with mock.patch('chronaxis.results.frame_edit.read_edits', return_value=()), self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.plan([dict(field=SPEED, value=1, apply='plus')]), base_dir=self.root)
        self.assertEqual(caught.exception.diagnostics[0].path, '$.outputs.can_frames.edits[0].apply')


class AnalysisEditReferenceTests(EditReferenceCase, AnalysisValueCase):
    """N14：随机的改写与逐帧的参考做法对照。"""

    def place(self, edit: dict, source: random.Random, names: list) -> dict:
        """给一条改写随机加上when与origin。参数: edit (dict): 改写；source (random.Random): 随机数；names (list): 可选的(rule或window, 名字)。
        返回: 新的改写。异常: 无。"""
        if source.random() < 0.15:
            return edit
        kind, name = source.choice(names)
        edit = dict(edit, when={kind: name})
        return dict(edit, origin='activity') if ('points' in edit or 'wave' in edit) and source.random() < 0.7 else edit

    @staticmethod
    def times(edits: list, spans: dict, analysis: list, output: list) -> 'Callable':
        """参考做法用的t：逐段看包含不包含，取开始最晚的一段。参数: edits (list): 改写；spans (dict): (rule或window, 名字)→各段(起点, 终点)，分析时间，纳秒；
        analysis (list): 各帧的分析时间；output (list): 各帧离日期行的纳秒数。返回: 见EditReferenceCase.expected的times。异常: 无。"""
        def find(index: int, place: int) -> 'int | None':
            """第index条改写在第place帧上的t。参数: index (int): 第几条；place (int): 第几帧。返回: 纳秒；没有命中时为None。异常: 无。"""
            if 'when' not in edits[index]:
                return output[place]
            inside = [begin for begin, end in spans[next(iter(edits[index]['when'].items()))] if begin <= analysis[place] < end]
            if not inside:
                return None
            return analysis[place] - max(inside) if edits[index].get('origin') == 'activity' else output[place]
        return find

    def check(self, layout: Layout, records: list, counts: list, frames: int, loose: set) -> None:
        """核对各条改写的计数。参数: layout (Layout): 信号；records (list): 程序的计数；counts (list): 参考做法的计数；frames (int): 帧数；loose (set): 可以差1的帧。
        返回: None。异常: 断言失败。"""
        for record, count in zip(records, counts):
            self.assertEqual(record['hit'], frames - count['missed'])
            self.assertEqual(sum(record.get(key, 0) for key in ('outside_table', 'empty_point', 'before_start')), count['skipped'])
            if not loose and not layout.floating:
                for key in ('changed', 'unchanged', 'original_invalid', 'original_out_of_range', 'clamped', 'overridden'):
                    self.assertEqual(record.get(key, 0), count[key], key)

    def test_n14_random_spans(self):
        """N14：几次活动、重叠与嵌套的片段随机给出（含时刻型的1纳秒、一次也没有的），每个信号40组、一至三条改写，与参考做法逐帧对照；
        分析时间与写出时刻差一个常数再带几十纳秒的零头。另随机分批交错、逐帧各跑一遍。参数: 无。返回: None。异常: 断言失败。"""
        seen = dict(errors=0, overlap=0, activity=0, missed=0, nested=0)
        context = EditContext('can', {}, ('r', 's', 'none'), ('w',))
        for frame_id, layout in LAYOUTS.items():
            if layout.floating:
                continue
            source = random.Random(20261234 + frame_id)
            for number in range(40):
                spans = {('rule', 'none'): ()}
                for key in (('rule', 'r'), ('rule', 's'), ('window', 'w')):
                    begins = [source.randint(-4, 20) * SECOND // 4 for _ in range(source.randint(1, 7))]
                    spans[key] = tuple((begin, begin + source.choice((1, source.randint(1, 12) * SECOND // 4))) for begin in begins)
                chain = [self.random_edit(source, layout, source.choice(('set', 'add', 'multiply'))) for _ in range(source.randint(1, 3))]
                edits = [self.place(dict(field={'frame_id': frame_id, 'signal': 'S'}, **edit), source, list(spans)) for edit, _ in chain]
                frames = sorted((source.choice((source.randint(-4, 20) * SECOND // 4, source.randint(-SECOND, 5 * SECOND))), source.choice((1, 2)), self.random_payload(source, layout))
                                for _ in range(30))
                shift = 7 * SECOND
                analysis = [moment + shift + source.choice((0, 0, 37, -51)) for moment, _, _ in frames]
                moved = {key: tuple((begin + shift, end + shift) for begin, end in value) for key, value in spans.items()}
                with self.subTest(frame_id=frame_id, number=number, edits=edits, spans=spans):
                    requests = read_edits(edits, '$', self.dbcs, context)
                    intervals = tuple(() if item.when is None else moved[item.when] or NEVER for item in requests)
                    expected = self.expected(layout, chain, frames, self.times(edits, moved, analysis, [moment for moment, _, _ in frames]))
                    if expected is None:
                        for run in (self.run_split, self.run_frames):
                            with self.assertRaises(ValueError):
                                run(requests, frame_id, frames, spans=intervals, analysis=analysis)
                        seen['errors'] += 1
                        continue
                    wanted, counts, loose = expected
                    payloads, records = self.run_split(requests, frame_id, frames, spans=intervals, analysis=analysis)
                    self.assertEqual([item for place, item in enumerate(payloads) if place not in loose], [item for place, item in enumerate(wanted) if place not in loose])
                    self.check(layout, records, counts, len(frames), loose)
                    self.assertEqual(self.run_split(requests, frame_id, frames, source, intervals, analysis), (payloads, records))
                    if number % 5 == 0:
                        self.assertEqual(self.run_frames(requests, frame_id, frames, intervals, analysis), (payloads, records))
                    seen['activity'] += sum(edit.get('origin') == 'activity' for edit in edits)
                    seen['missed'] += sum(count['missed'] for count in counts)
                    for edit in edits:
                        part = moved[next(iter(edit['when'].items()))] if 'when' in edit else ()
                        inside = [[span for span in part if span[0] <= time < span[1]] for time in analysis]
                        seen['overlap'] += any(len(item) > 1 for item in inside)
                        # 开始更晚的一段已经结束、较早的一段还没结束。
                        seen['nested'] += any(item and any(max(item)[0] < span[0] <= time and span[1] <= time for span in part) for item, time in zip(inside, analysis))
        for name, count in seen.items():
            self.assertGreater(count, 10, name)

    def test_n14_random_runs(self):
        """N14：真的跑分析——VehSpd、PackVoltage上随机的一至两条改写，when取各规则与窗口，与参考做法（活动与片段用手算的时刻）对照；直接导出与逐帧导出相同。
        参数: 无。返回: None。异常: 断言失败。"""
        layouts = {'2AE': (SPEED, Layout(7, 16, False, False, '0.01', '0', (0, 65535))), '1E5': (VOLTAGE, Layout(0, 16, True, False, '0.1', '0', (0, 65535)))}
        spans = {key: tuple((int(begin * SECOND), int(end * SECOND)) for begin, end in value) for key, value in SPANS.items()}
        source, runs = random.Random(20261235), 0
        for number in range(24):
            name = source.choice(list(layouts))
            field, layout = layouts[name]
            rows = [line.split() for line in frame_lines(self.root / 'c.asc') if line.split()[1:3] == ['1', name]]
            frames = [(round(float(row[0]) * SECOND), 1, bytes.fromhex(''.join(row[6:14]))) for row in rows]
            chain = [self.random_edit(source, layout, source.choice(('set', 'add', 'multiply'))) for _ in range(source.randint(1, 2))]
            edits = [self.place(dict(field=field, **edit), source, list(spans)) for edit, _ in chain]
            moments = [moment for moment, _, _ in frames]
            with self.subTest(number=number, edits=edits):
                expected = self.expected(layout, chain, frames, self.times(edits, spans, moments, moments))
                if expected is None:
                    with self.assertRaises(AnalysisError):
                        self.run_plan(self.plan(edits))
                    continue
                wanted, counts, loose = expected
                changed, records = self.compare(edits)
                right = {(name, f'{moment / SECOND:.6f}'): new.hex(' ').upper() for (moment, _, old), new in zip(frames, wanted) if old != new}
                if not loose:
                    self.assertEqual(changed, right)
                self.check(layout, [item['frames'] for item in records], counts, len(frames), loose)
                runs += 1
        self.assertGreater(runs, 15)

    def test_spans(self):
        """时间段的定位：首尾相接、重叠、嵌套、没有上下限、一次也没有的各段，与逐段看的结果相同。参数: 无。返回: None。异常: 断言失败。"""
        source, times = random.Random(4), np.arange(-5, 60)
        for _ in range(300):
            intervals = [(source.choice((None, *range(0, 50))), source.choice((None, *range(0, 55)))) for _ in range(source.randint(1, 8))]
            intervals = [(begin, end) for begin, end in intervals if begin is None or end is None or begin < end] or [NEVER[0]]
            spans = _Spans(tuple(intervals), tuple(range(len(intervals))))
            at = spans.locate(times)
            low = lambda span: -10**9 if span[0] is None else span[0]
            for time, found in zip(times.tolist(), at.tolist()):
                inside = [span for span in intervals if low(span) <= time and (span[1] is None or time < span[1])]
                self.assertEqual(found >= 0, bool(inside), (intervals, time))
                if inside:
                    self.assertEqual(max(int(spans.lower[found]), -10**9), max(map(low, inside)), (intervals, time))


if __name__ == '__main__':
    unittest.main()
