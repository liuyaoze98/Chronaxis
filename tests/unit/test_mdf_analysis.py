"""测量信号来源的完整分析：配置、单位与状态表的自动读取、与信号表的对照（MF4-01/C）。

2026-12-22 | [school] liuyaoze。
输入: mdf_signal_case拼出的MDF 4与MDF 3文件，以及内容相同的信号CSV，写在临时目录。
做法: 同一份测量分别放在测量文件与信号CSV里（CSV每个时间轴一个文件），事件与计算结果必须相同；CSV的读取与测量文件没有共用代码。
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.configuration.explanation import validation_text
from chronaxis.input_overview import overview, overview_text
from chronaxis.planning.checks import PlanValidationError
from mdf_signal_case import Item, Track, mdf3_file, mdf4_file, rule_block
from test_mdf4_read import bus_file

BASE = 1_700_000_000  # 2023-11-14 22:13:20，两种文件头都写它。
MS = 10 ** 6


def measurement(old: bool) -> list:
    """两个时间轴的测量：10毫秒一组转速与状态，70毫秒一组温度。参数: old (bool): 换算按MDF 3的编号写。返回: Track列表。异常: 无。"""
    line, table = (0, 11) if old else (1, 7)
    return [Track('fast', [index * 10 * MS for index in range(600)], [
                Item('EngineSpeed', 'u2', [4 * ((index * 7) % 400) for index in range(600)], '1/min', (line, [0.0, 0.25])),
                Item('State', 'u1', [index // 60 % 4 for index in range(600)], '', (table, [0, 1, 2, 3], ['off', 'ready', 'run', 'stop']))]),
            Track('slow', [3 * MS + index * 70 * MS for index in range(84)], [Item('CoolantTemp', 'i2', [index * 3 - 40 for index in range(84)], '°C', (line, [20.0, 0.5]))])]


class MDFAnalysisTests(unittest.TestCase):
    """状态: root为临时目录；runs为已经运行的次数，工作目录用它命名。"""

    def setUp(self):
        """参数: 无。返回: None。异常: 无。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.runs = Path(folder.name), 0

    def write(self, name: str, content: 'bytes | str') -> str:
        """写一个文件。参数: name (str): 文件名；content (bytes | str): 内容。返回: 路径。异常: 写入错误。"""
        path = self.root / name
        path.write_bytes(content if type(content) is bytes else content.encode('utf-8'))
        return str(path)

    def config(self, source: dict, signals: list, **more: object) -> dict:
        """一个来源的配置。参数: source (dict): 来源；signals (list): 信号；more (object): 其余字段。返回: dict。异常: 无。"""
        return dict(config_version=4, dataset=dict(name='d'), sources=[dict(dict(name='m', source_type='signal_mdf'), **source)], signals=signals, **more)

    def run_plan(self, raw: dict) -> tuple:
        """运行一次。参数: raw (dict): 配置。返回: (事件, 计算结果)。异常: 执行错误；内存额度没有全部退还时断言失败。"""
        self.runs += 1
        with AnalysisRunner().run(AnalysisPlan.from_dict(deepcopy(raw)), work_dir=self.root / f'work{self.runs}') as result:
            events, rows, budget = tuple(result.iter_events()), tuple(result.iter_calculations()), result.spool.budget
        self.assertEqual(budget.ram_bytes, 0)
        return [(item.rule_id, item.start_ns, item.end_ns) for item in events], [(item.calculation_id, item.value, item.unit, item.status) for item in rows]

    def fails(self, raw: dict, *parts: str) -> None:
        """配置应当报错，文字里有这几段。参数: raw (dict): 配置；parts (str): 文字。返回: None。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(deepcopy(raw))
        for part in parts:
            self.assertIn(part, str(caught.exception))

    def test_same_as_signal_tables(self):
        """规则、片段内计算、积分、窗口、合并求值：与各时间轴一个CSV的结果逐项相同；转速、温度、状态文字都没有写类型与单位表。参数: 无。返回: None。异常: 断言失败。"""
        tables = []
        for track in measurement(False):
            columns = [[item.rule[1][0] + item.rule[1][1] * value if item.rule[0] == 1 else value for value in item.values] for item in track.items]
            rows = ['t,' + ','.join(item.name for item in track.items)] + [','.join((repr(time / 10 ** 9), *map(repr, row))) for time, *row in zip(track.times, *columns)]
            tables.append(dict(name=track.name, source_type='signal_csv', path=self.write(track.name + '.csv', '\n'.join(rows) + '\n'), time_column='t', time=dict(unit='s', clock='bench')))
        rest = dict(
            rules=[dict(name='hot', rule_type='condition_duration', condition='speed > 200 and temp > 25', minimum_duration='20ms', duration_comparison='>=', selection_origin='onset'),
                   dict(name='running', rule_type='condition_duration', condition='mode == "run"', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')],
            windows=[dict(name='around', rule='running', pre='50ms', post='30ms')],
            calculations=[dict(name='mean_speed', operation='sample_mean', expr='speed'), dict(name='warmest', operation='sample_maximum', expr='temp', scope=dict(rule='running')),
                          dict(name='turns', operation='integral', expr='speed', unit='1', scope=dict(window='around')), dict(name='samples', operation='sample_count', expr='temp', scope=dict(rule='hot'))])
        speed, temp, mode = dict(name='speed', field='EngineSpeed', valid_for='25ms'), dict(name='temp', field='CoolantTemp', period='70ms'), dict(name='mode', field='State', dtype='enum', valid_for='1s')
        table_signals = [dict(speed, source='fast', unit='1/min', dtype='float64'), dict(temp, source='slow', unit='degC', dtype='float64'),
                         dict(mode, source='fast', unit='1', choices=[[0, 'off'], [1, 'ready'], [2, 'run'], [3, 'stop']])]
        expected = self.run_plan(dict(config_version=4, dataset=dict(name='d'), sources=tables, signals=table_signals, **rest))
        self.assertTrue(len(expected[0]) > 5 and all(row[1] is not None for row in expected[1]), expected)
        for name, content in (('a.mf4', mdf4_file(measurement(False), start=BASE * 10 ** 9)), ('b.mf4', mdf4_file(measurement(False), start=BASE * 10 ** 9, mixed=True, zipped=True)),
                              ('c.dat', mdf3_file(measurement(True))), ('d.mdf', mdf3_file(measurement(True), order='>', version=210, mixed=1))):
            with self.subTest(name=name):
                source = dict(path=self.write(name, content), time=dict(offset=f'-{BASE}s'))
                self.assertEqual(self.run_plan(self.config(source, [speed, temp, mode], **rest)), expected)

    def test_defaults_from_the_file(self):
        """类型、单位、状态文字从文件里取；写明的以配置为准；没有单位的写unknown，要换算时报错并说明。参数: 无。返回: None。异常: 断言失败。"""
        items = [Item('speed', 'u2', [1], '1/min'), Item('gain', 'u2', [1], '-', (1, [0.0, 0.5])), Item('big', 'u8', [1]), Item('flag', 'u1', [1], '', (7, [0, 1], ['no', 'yes'])),
                 Item('name', 's4', ['ON']), Item('odd', 'u1', [1], '', (3, [], ['X'])), Item('zone', 'u1', [1], '', (8, [0, 1, 2, 9], ['low', 'high', '']))]
        path = self.write('x.mf4', mdf4_file([Track('one', [0], items), Track('two', [0], [Item('speed', 'f4', [1.0], 'km/h')])]))
        made = lambda *signals: self.config(dict(path=path), [dict(dict(name=f's{index}', valid_for='1s'), **signal) for index, signal in enumerate(signals)])
        plan = AnalysisPlan.from_dict(made(dict(field=dict(group=1, channel='speed')), dict(field=dict(group='two', channel='speed')), dict(field='gain'), dict(field='big'), dict(field='flag'),
                                           dict(field='flag', dtype='enum'), dict(field='flag', choices=[[1, 'set']]), dict(field='name', choices=[['ON', 'on']]),
                                           dict(field=dict(group='two', channel='speed'), unit='m/s'), dict(field='zone', dtype='enum'), dict(field='big', dtype='float64', unit='1', conversion=dict(input_unit='1'))))
        found = [(item.definition.dtype.value, item.definition.unit, item.definition.choices) for item in plan.signals]
        self.assertEqual(found, [('int64', '1/min', ()), ('float64', 'km/h', ()), ('float64', '1', ()), ('uint64', 'unknown', ()), ('int64', 'unknown', ()), ('enum', '1', ((0, 'no'), (1, 'yes'))),
                                 ('enum', '1', ((1, 'set'),)), ('enum', '1', (('ON', 'on'),)), ('float64', 'm/s', ()), ('enum', '1', ((0, 'low'), (1, 'high'))), ('float64', '1', ())])
        self.fails(made(dict(field='speed')), 'is in several groups (1 one, 2 two)', 'field: {group: 1, channel: speed}')
        self.fails(made(dict(field='gian')), 'no channel gian; similar names: gain')
        self.fails(made(dict(field='name')), 'channel name holds text', 'choices')
        self.fails(made(dict(field='odd')), 'text formula')
        self.fails(made(dict(field='big', dtype='enum')), 'has no value table in the file')
        self.fails(made(dict(field='big', unit='V')), 'the file gives channel big no unit')
        self.fails(made(dict(field='gain', invalid_raw_codes=[255])), 'invalid_raw_codes only applies to CAN signals')
        self.fails(made(dict(field=dict(frame_id=256, signal='x'))), 'missing required field: channel')
        raw = made(dict(field='big'))
        raw['signals'][0].pop('valid_for')
        self.fails(raw, 'valid_for')
        # 同一个码写了两次时取第一段文字；范围表里“其余”的文字接在最后；通道自己没有写单位时用换算里的，再没有时用“其余”换算里的。
        volts = rule_block(1, [10.0, 2.0], unit='V')
        items = [Item('twice', 'u1', [1], '', (7, [0, 1, 1], ['a', 'b', 'c'])), Item('level', 'u1', [1], '', (8, [0, 1, 2, 3], ['low', 'high', 'else'])), Item('mixed', 'u1', [1], '', (7, [255], ['bad', volts])),
                 Item('own', 'u1', [1], 'kV', (7, [255], ['bad', volts]))]
        path = self.write('y.mf4', mdf4_file([Track('one', [0], items)]))
        plan = AnalysisPlan.from_dict(made(*(dict(field=name, dtype='enum') for name in ('twice', 'level')), dict(field='mixed'), dict(field='own')))
        self.assertEqual([(item.definition.unit, item.definition.choices) for item in plan.signals], [('1', ((0, 'a'), (1, 'b'))), ('1', ((0, 'low'), (1, 'high'), (2, 'else'))), ('V', ()), ('kV', ())])
        path = self.write('z.mf4', mdf4_file([Track('one', [0], [Item('curve', 'u1', [1], '', (4, [0.0, 0.0, 5.0, 1.0, 5.0, 2.0]))])]))
        self.fails(made(dict(field='curve')), 'conversion table of channel curve is not in ascending order')

    def test_check_tells_what_was_read(self):
        """validate写明只读了测量文件的通道说明；没有这种来源时仍写什么都没有读。参数: 无。返回: None。异常: 断言失败。"""
        measured = self.config(dict(path=self.write('x.mf4', mdf4_file([Track('one', [0], [Item('speed', 'u2', [1], '1/min')])]))), [dict(name='a', field='speed', valid_for='1s')])
        table = self.config(dict(source_type='signal_csv', path=self.write('t.csv', 't,v\n0,1\n'), time_column='t', time=dict(unit='s')), [dict(name='a', field='v', valid_for='1s', unit='1', dtype='float64')])
        for raw, words in ((measured, 'read the channel descriptions of the MDF files, but no data'), (table, 'did not read any log, signal table or DBC')):
            plan = AnalysisPlan.from_dict(raw)
            self.assertIn(words, validation_text(plan, AnalysisRunner().validate(plan)))

    def test_tables_still_need_a_unit(self):
        """同一份配置里有测量文件也有信号表：信号表的信号仍要写单位与状态表。参数: 无。返回: None。异常: 断言失败。"""
        path = self.write('x.mf4', mdf4_file([Track('one', [0], [Item('speed', 'u2', [1], '1/min')])]))
        raw = self.config(dict(path=path), [dict(name='a', source='m', field='speed', valid_for='1s'), dict(name='b', source='t', field='v', valid_for='1s'),
                                            dict(name='c', source='t', field='v', valid_for='1s', dtype='enum', unit='1')])
        raw['sources'].append(dict(name='t', source_type='signal_csv', path=self.write('t.csv', 't,v\n0,1\n'), time_column='t', time=dict(unit='s')))
        self.fails(raw, '$.signals[1].unit', 'give unit', '$.signals[2]', 'choices')
        raw['sources'].reverse()
        raw['sources'].pop()
        self.fails(raw, '$.signals[1].unit [missing_field] missing required field: unit')

    def test_with_frames_of_the_same_time(self):
        """测量信号与MF4里的报文一起分析：两边都按文件头的时刻，写同一个clock就对得上。参数: 无。返回: None。异常: 断言失败。"""
        frames = bus_file([(index * 100 * MS, 1, 256, 0, bytes((100, index % 20))) for index in range(60)], start=BASE * 10 ** 9)
        raw = self.config(dict(path=self.write('m.mf4', mdf4_file(measurement(False), start=(BASE + 1) * 10 ** 9)), time=dict(clock='bench', offset=f'-{BASE}s')),
                          [dict(name='temp', source='m', field='CoolantTemp', period='70ms'),
                           dict(name='current', source='can', field=dict(channel=1, frame_id=256, bits=dict(byte=1)), dtype='int64', unit='A', valid_for='300ms')],
                          rules=[dict(name='both', rule_type='condition_duration', condition='temp > 20 and current > 10', minimum_duration='0s', duration_comparison='>=')])
        raw['sources'].append(dict(name='can', source_type='can_mdf', path=self.write('c.mf4', frames), time=dict(clock='bench', offset=f'-{BASE}s')))
        # 温度高于20从第14个样本起（1 + 0.003 + 14*0.07 = 1.983秒）；电流高于10是每2秒里的后0.9秒。
        events, _ = self.run_plan(raw)
        self.assertEqual([item[1] for item in events], [1_983 * MS, 3_100 * MS, 5_100 * MS])

    def test_time_conditions(self):
        """条件里写日期时间、经过的秒数、每天的时刻：MDF 4按UTC或文件头的时区，MDF 3按配置的时区；相对时间也能写日期。参数: 无。返回: None。异常: 断言失败。"""
        track = [Track('g', [index * 100 * MS for index in range(100)], [Item('x', 'u1', [1] * 100, 'V')])]
        old = [Track('g', track[0].times, [Item('x', 'u1', [1] * 100, 'V')])]
        zoned = dict(zone=480, flags=2)
        cases = [(mdf4_file(track, start=BASE * 10 ** 9), {}, '2023-11-14 22:13:23'), (mdf4_file(track, start=BASE * 10 ** 9, **zoned), {}, '2023-11-15 06:13:23'),
                 (mdf3_file(old), dict(timezone='+08:00'), '2023-11-14 22:13:23')]
        for index, (content, time, moment) in enumerate(cases):
            source = dict(path=self.write(f't{index}.dat', content), time=dict(time_type='absolute', **time))
            for condition in (f'time >= "{moment}" and x > 0', 'elapsed >= 3 and x > 0', f'time_of_day >= "{moment[11:19]}" and x > 0'):
                with self.subTest(index=index, condition=condition):
                    raw = self.config(source, [dict(name='x', field='x', valid_for='1s')], rules=[dict(name='late', rule_type='condition_duration', condition=condition, minimum_duration='0s', duration_comparison='>=')])
                    events, _ = self.run_plan(raw)
                    shift = 8 * 3600 if index == 2 else 0
                    self.assertEqual([item[1] for item in events], [(BASE - shift + 3) * 10 ** 9])
        raw = self.config(dict(path=self.write('t3.dat', mdf3_file(old)), time=dict(time_type='absolute')), [dict(name='x', field='x', valid_for='1s')], calculations=[dict(name='mean', operation='sample_mean', expr='x')])
        self.runs += 1
        with self.assertRaisesRegex((ValueError, RuntimeError), 'timezone'):
            AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=self.root / 'none')

    def test_no_signals_used(self):
        """只用时间的规则也能算，观测范围取自文件。参数: 无。返回: None。异常: 断言失败。"""
        raw = self.config(dict(path=self.write('m.mf4', mdf4_file(measurement(False), start=BASE * 10 ** 9)), time=dict(offset=f'-{BASE}s')), [],
                          rules=[dict(name='late', rule_type='condition_duration', condition='elapsed >= 2', minimum_duration='0s', duration_comparison='>=')])
        self.assertEqual([item[1:] for item in self.run_plan(raw)[0]], [(2 * 10 ** 9, 5_990 * MS)])

    def test_enum_code(self):
        """表达式里取原始码：有取值表的整数通道可以，换算成小数的不行。参数: 无。返回: None。异常: 断言失败。"""
        path = self.write('m.mf4', mdf4_file(measurement(False), start=BASE * 10 ** 9))
        rules = lambda name: [dict(name='r', rule_type='condition_duration', condition=f'enum_code({name}) >= 2', minimum_duration='0s', duration_comparison='>=')]
        events, _ = self.run_plan(self.config(dict(path=path, time=dict(offset=f'-{BASE}s')), [dict(name='mode', field='State', dtype='enum', valid_for='1s')], rules=rules('mode')))
        self.assertEqual([item[1] for item in events], [1200 * MS, 3600 * MS])
        # 原始码的类型随通道有没有符号；自己写的与文件不符时报错。
        for kind, dtype, other in (('u1', 'uint64', 'int64'), ('i2', 'int64', 'uint64')):
            whole = self.write('w.mf4', mdf4_file([Track('g', [0], [Item('x', kind, [1], '', (7, [0, 1], ['off', 'on']))])]))
            signal = dict(name='x', field='x', dtype='enum', valid_for='1s')
            self.assertEqual(AnalysisPlan.from_dict(self.config(dict(path=whole), [signal], rules=rules('x'))).signals[0].definition.code_dtype.value, dtype)
            self.fails(self.config(dict(path=whole), [dict(signal, code_dtype=other)], rules=rules('x')), 'signedness')
        block = rule_block(1, [0.0, 0.5])
        odd = self.write('o.mf4', mdf4_file([Track('g', [0], [Item('x', 'u1', [1], '', (7, [0], ['off', block]))])]))
        self.fails(self.config(dict(path=odd), [dict(name='x', field='x', dtype='enum', choices=[[0, 'off']], valid_for='1s')], rules=rules('x')), 'enum_code needs the raw integer')


    def test_inspect(self):
        """inspect列出组与通道：组号、记录数、时间、多久一个样本、单位、类型、有没有状态表、不能用的原因；报文与测量信号在同一个文件里时两样都列；坏文件写原因。参数: 无。返回: None。异常: 断言失败。"""
        odd = [Track('odd', [0, 5 * MS], [Item('formula', 'u1', [1, 2], rule=(3, [], ['X'])), Item('word', 's4', ['a', 'b'])]), Track('', [], [Item('none', 'u8', []), Item('bits', 'u1', [], rule=(11, [1], [rule_block(7, [1.0], ['on'])]))])]
        self.write('a.mf4', mdf4_file(measurement(False) + odd, start=BASE * 10 ** 9, zone=480, flags=2))
        self.write('b.mdf', mdf4_file(measurement(False), mixed=True))
        self.write('c.dat', mdf3_file(measurement(True)))
        self.write('d.dat', b'text')
        report = overview([str(self.root), str(self.root / '*.dat')])
        a, b, c, d = report['files']
        self.assertEqual([item['version'] for item in (a, b, c)], ['4.10', '4.10', '3.30'])
        self.assertEqual([(item['group'], item['name'], item['records'], item['interval_ms']) for item in a['groups']], [(1, 'fast', 600, 10.0), (2, 'slow', 84, 70.0), (3, 'odd', 2, 5.0), (4, '', 0, None)])
        self.assertEqual([(item['name'], item['unit'], item['type'], item['choices']) for group in a['groups'] for item in group['channels'] if not item['problem']],
                         [('EngineSpeed', '1/min', 'float64', False), ('State', None, 'int64', True), ('CoolantTemp', '°C', 'float64', False), ('word', None, 'text', False), ('none', None, 'uint64', False), ('bits', None, 'int64', False)])
        self.assertIn('text formula', a['groups'][2]['channels'][0]['problem'])
        local = BASE + 8 * 3600
        self.assertEqual((a['time_zone'], a['first_s'], a['last_s'], a['recorded']['start'], a['recorded']['end']), ('UTC+08:00', str(local), f'{local + 5}.99', '2023-11-15 06:13:20.000', '2023-11-15 06:13:25.990'))
        self.assertEqual((b['time_zone'], b['date'], b['first_s'], b['last_s'], b['groups'][1]['first_s'], b['groups'][1]['last_s'], b['groups'][1]['interval_ms']), (None, None, '0', None, '0.003', None, 70.0))
        self.assertEqual((c['time_zone'], c['recorded']['start'], c['groups'][1]['last_s']), (None, '2023-11-14 22:13:20.000', f'{BASE + 5}.813'))
        self.assertIn('not an MDF file', d['error'])
        text = overview_text(report)
        for part in ('MDF 4.10 measurement file: 4 groups, 7 channels', '- bits: no unit, int64; the texts for single bits are not applied; the number is read', 'Group 1 fast: 600 records', 'usually every 10.0 ms', '- State: no unit, int64, has a value table', '- formula: cannot be used: channel formula',
                     'MDF header start time, UTC+08:00', 'the file has no date', 'MDF header start time, local time without a zone'):
            self.assertIn(part, text)

    def test_frames_need_the_other_type(self):
        """按报文读一个没有报文的文件、按报文读MDF 3：报错写明改用signal_mdf。参数: 无。返回: None。异常: 断言失败。"""
        for name, content in (('a.mf4', mdf4_file(measurement(False))), ('b.mdf', mdf3_file(measurement(True)))):
            raw = self.config(dict(path=self.write(name, content), source_type='can_mdf'), [dict(name='x', field=dict(channel=1, frame_id=256, bits=dict(byte=1)), unit='A', valid_for='300ms')],
                              calculations=[dict(name='mean', operation='sample_mean', expr='x')])
            with self.subTest(name=name), self.assertRaisesRegex((ValueError, RuntimeError), 'source_type: signal_mdf'):
                AnalysisRunner().run(AnalysisPlan.from_dict(raw), work_dir=self.root / ('w' + name[0]))


if __name__ == '__main__':
    unittest.main()
