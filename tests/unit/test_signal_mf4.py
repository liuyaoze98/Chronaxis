"""分析里的signal_mf4（MF4-01/D2）。

2026-12-22 | [school] liuyaoze。
真值依据: 报文与DBC是frame_edit_data里可以手算的那一份，取值按DBC的系数手算；其余输入与写法对照同一次运行写出的signal_csv。
    文件用mdf4_walk按标准的块结构逐字节读，不用被测的读取代码。
"""
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator

import frame_edit_data as data
from mdf4_walk import Walk, missing, raw_value, stamp_ns
from published_paths import export_root, published_file
from test_mdf4_files import BASE, blf_log, mf4_log, traffic

from chronaxis import AnalysisPlan, AnalysisRunner, explain_analysis_plan
from chronaxis.configuration.explanation import explanation_text
from chronaxis.execution.record_signal_export import RecordSignalExport
from chronaxis.execution.state import LatestSignalState
from chronaxis.planning.checks import PlanValidationError
from chronaxis.results.budget import ResourceBudget

ROOT = Path(__file__).resolve().parents[2]
START = 1783094346 * 10 ** 9  # ASC日期行2026-07-03 15:59:06，按UTC数值。
STATES = [[0, 'Off'], [1, 'On'], [2, 'High'], [7, 'Other']]
SECOND = 10 ** 9


def signal(name: str, message: str, item: str, dtype: str, **more) -> dict:
    """一个CAN信号的声明。参数: name (str): 别名；message (str): 报文ID；item (str): DBC信号；dtype (str): 类型；more: 其余字段。返回: dict。异常: 无。"""
    return dict(name=name, field=dict(frame_id=message, signal=item), dtype=dtype, valid_for='1.5s', **more)


class SignalMF4Tests(unittest.TestCase):
    """分析里把信号写成MF4。状态: root为临时目录，里面有DBC与ASC；serial为结果目录的编号。"""

    def setUp(self) -> None:
        """准备数据。参数: 无。返回: None。异常: 无。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.serial = Path(folder.name), 0
        data.write_files(self.root)

    def config(self, outputs: dict, *, calculations: bool = True, **changes) -> dict:
        """一份ASC分析配置：电压、状态、计数器与一个只有相对时刻的扭矩。参数: outputs (dict): 输出；calculations (bool): 要不要计算项；changes: 换掉的顶层字段。返回: dict。异常: 无。"""
        raw = dict(config_version=4, dataset=dict(name='set'),
                   sources=[dict(name='bus', paths='a.asc', dbc_by_channel={'1': 'accept.dbc'}, reader=dict(decode_policy='partial'))],
                   signals=[signal('volt', '0x1E5', 'PackVoltage', 'float64'), signal('mode', '0x1E5', 'Mode', 'enum', choices=STATES),
                            signal('count', '0x1E5', 'BMS_Counter', 'int64'), signal('flag', '0x1E5', 'Mode', 'bool', choices=[[0, False], [1, True]])], outputs=outputs)
        if calculations:
            raw['calculations'] = [dict(name='mean_' + name, operation='sample_mean', expr=name, unit=unit) for name, unit in (('volt', 'V'), ('count', 'unknown'))]
            raw['calculations'].append(dict(name='chosen', operation='sample_mean', expr='volt', unit='V', condition="flag or mode == 'High'"))
        return raw | changes

    def run_plan(self, raw: dict, backend: 'str | None' = None) -> list:
        """运行并发布一次。参数: raw (dict): 配置；backend (str | None): 数值后端。返回: [(导出记录, 导出目录), ...]。异常: 原样传出。"""
        self.serial += 1
        plan = AnalysisPlan.from_dict(raw, base_dir=self.root)
        with (AnalysisRunner(backend) if backend else AnalysisRunner()).run(plan, work_dir=self.root / f'work_{self.serial}') as result:
            made = result.write(self.root / f'out_{self.serial}')
            self.budget = result.spool.budget
        self.assertEqual(self.budget.ram_bytes, 0)
        records = [json.loads(line) for line in published_file(made, 'exports.jsonl').read_text('utf-8').splitlines()]
        return [(record, export_root(made) / record['directory']) for record in records]

    def pair(self, raw: dict, backend: 'str | None' = None) -> tuple:
        """同时写signal_csv与signal_mf4。参数: 见run_plan；raw的outputs里只写signal_mf4。返回: (MF4的Walk, CSV各文件的行)。异常: 断言失败。"""
        raw['outputs']['signal_csv'] = raw['outputs']['signal_mf4']
        found = {record['export_type']: folder for record, folder in self.run_plan(raw, backend)}
        self.assertEqual(sorted(item.name for item in found['signal_mf4'].iterdir()), ['manifest.json', 'signals.mf4'])
        rows = []
        for name in ('original.csv', 'resampled.csv'):
            if (found['signal_csv'] / name).exists():
                with (found['signal_csv'] / name).open(encoding='utf-8', newline='') as stream:
                    rows += list(csv.DictReader(stream))
        return Walk((found['signal_mf4'] / 'signals.mf4').read_bytes()), rows

    def points(self, walk: Walk, zero: int = 0) -> dict:
        """文件里各信号的点。参数: walk (Walk): 读好的文件；zero (int): 时间通道的0对应的分析时间。返回: {信号: [(分析时间, 值或None), ...]}，enum换成文字。异常: 断言失败。"""
        result = {}
        for group in walk.groups:
            time, name = group['channels']
            self.assertEqual((time, name, group['flags'], group['source']), ('time', group['name'], 0, None))
            rule = group['channels'][name]['rule']
            items = result[name] = []
            for row in range(group['count']):
                value = raw_value(group, name, row)
                items.append((int(stamp_ns(group, 'time', row)) + zero, None if missing(group, name, row) else rule[1][value] if rule else value))
        return result

    def same(self, walk: Walk, rows: list, zero: int = 0) -> None:
        """MF4里的点与CSV的行逐个相同。参数: walk (Walk): MF4；rows (list): CSV的行；zero (int): 见points。返回: None。异常: 断言失败。"""
        expected = {}
        for row in rows:
            expected.setdefault(row['signal'], []).append((int(row['time_ns']), row['value']))
        found = {name: [(time, '' if value is None else value if type(value) is str else value) for time, value in items] for name, items in self.points(walk, zero).items()}
        self.assertEqual(found.keys(), expected.keys())
        for name, items in expected.items():
            texts = [text for _, text in items if text]
            convert = {'True': 1, 'False': 0}.get if set(texts) <= {'True', 'False'} else str if type(next((v for _, v in found[name] if v != ''), 0.0)) is str else float
            self.assertEqual(found[name], [(time, text and convert(text)) for time, text in items], name)

    def test_hand_values(self) -> None:
        """电压、状态、计数器、布尔：时间、取值、单位、类型与对照表和手算相同；日期取自ASC日期行。参数: 无。返回: None。异常: 断言失败。

        最后一条记录在3.5秒，也写出（SIGNAL-END-01）：它是只有4个字节的短帧，电压在前两个字节（0x0FAC×0.1=401.2 V），其余三个信号的位置在帧外，记为没有值。"""
        for calculations in (True, False):
            with self.subTest(calculations=calculations):
                (record, folder), = self.run_plan(self.config(dict(signal_mf4=dict(signals=['volt', 'mode', 'count', 'flag'])), calculations=calculations))
                self.assertEqual((record['export_type'], record['scope']), ('signal_mf4', 'session'))
                walk = Walk((folder / 'signals.mf4').read_bytes())
                self.assertEqual((walk.start, walk.zone), (START, (0, 0, 1)))
                found = self.points(walk)
                self.assertEqual({name: [(time / SECOND, value if value is None or type(value) is str else round(value, 9)) for time, value in items] for name, items in found.items()},
                                 {'volt': [(0, 401.2), (1, 401.3), (2, 401.4), (3, 401.5), (3.5, 401.2)], 'mode': [(0, 'Off'), (1, 'On'), (2, 'High'), (3, 'Other'), (3.5, None)],
                                  'count': [(0, 0), (1, 1), (2, 2), (3, 3), (3.5, None)], 'flag': [(0, 0), (1, 1), (2, None), (3, None), (3.5, None)]})
                shapes = {group['name']: next((channel['type'], channel['size'], channel['unit'], channel['rule']) for name, channel in group['channels'].items() if name != 'time') for group in walk.groups}
                self.assertEqual(shapes, {'volt': (4, 8, 'V', None), 'mode': (0, 1, '', ('text', {float(code): label for code, label in STATES})), 'count': (2, 8, '', None), 'flag': (0, 1, '', None)})
                self.assertEqual([group['comment'] for group in walk.groups], ['bus'] * 4)
                facts = json.loads((folder / 'manifest.json').read_text('utf-8'))
                self.assertEqual((facts['export_type'], facts['rows'], facts['invalid'], facts['time_zero_ns'], facts['without_values'], facts['resampling']), ('signal_mf4', 20, 5, 0, [], False))

    def test_same_as_csv(self) -> None:
        """两种后端、按列交与逐组交、多个文件、重采样、窗口范围：与同一次运行的signal_csv逐点相同。参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'b.asc').write_text(data.ASC_TEXT.replace('03:59:06', '03:59:16'), 'ascii')
        chosen = dict(signals=['volt', 'mode', 'count', 'flag'])
        grid = dict(continuous=['volt', 'count'], period='250ms', max_gap='1s', start='100ms')
        both = [dict(self.config({})['sources'][0], paths=['a.asc', 'b.asc'], file_merge='strict_validation')]
        rule = dict(name='on', rule_type='condition_duration', condition='volt > 401.25 and volt < 401.45', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')
        window = dict(name='around', rule='on', anchor='activity', pre='1s', post='1s', merge='none')
        for name, outputs, changes, columns in (('columns', chosen, {}, True), ('export only', chosen, dict(calculations=False), True), ('groups', chosen, {}, False), ('two files', chosen, dict(sources=both), True),
                                                ('grid', dict(chosen, resampling=grid), {}, False), ('grid only', dict(signals=['volt', 'count'], resampling=grid), {}, False),
                                                ('window', dict(chosen, scope=dict(window='around')), dict(rules=[rule], windows=[window]), False)):
            for backend in ('reference', 'numpy'):
                with self.subTest(name, backend=backend):
                    raw = self.config(dict(signal_mf4=dict(outputs)), **changes)
                    original, calls = RecordSignalExport.observe_columns, []
                    with (patch('chronaxis.execution.column_session.COLUMN_SESSION', name != 'groups'),
                          patch.object(RecordSignalExport, 'observe_columns', lambda owner, items: (calls.append(len(items)), original(owner, items)))):
                        walk, rows = self.pair(raw, backend)
                    self.assertEqual(bool(calls), columns)
                    self.assertGreater(len(rows), 8)
                    self.same(walk, rows)

    def test_other_signals_change_nothing(self) -> None:
        """多导出几个计算用不到的信号，或只导出、不计算，都整列处理；计算、事件与没有导出时相同，导出内容与逐组处理时相同。参数: 无。返回: None。异常: 断言失败。"""
        rule = dict(name='on', rule_type='condition_duration', condition='volt > 301', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')
        window = dict(name='around', rule='on', anchor='activity', pre='500ms', post='500ms', merge='none')
        used = [dict(name='area', operation='integral', expr='volt', unit='V*s'), dict(name='mean', operation='sample_mean', expr='volt', unit='V'),
                dict(name='local', operation='sample_mean', expr='volt', unit='V', scope=dict(window='around'))]
        both = {kind: dict(signals=['volt', 'mode', 'count', 'flag']) for kind in ('signal_csv', 'signal_mf4')}
        cases = dict(plain=(used, {}), exported=(used, both), other=(used, {kind: dict(signals=['mode', 'count']) for kind in both}), only=([], both))
        found = {}
        for whole in (True, False):
            for name, (calculations, outputs) in cases.items():
                raw = self.config(outputs, calculations=False) | (dict(calculations=calculations, rules=[rule], windows=[window]) if calculations else {})
                self.serial += 1
                with patch('chronaxis.execution.column_session.COLUMN_SESSION', whole), patch.object(LatestSignalState, 'apply', autospec=True, side_effect=LatestSignalState.apply) as groups:
                    with AnalysisRunner().run(AnalysisPlan.from_dict(raw, base_dir=self.root), work_dir=self.root / f'work_{self.serial}') as result:
                        made = result.write(self.root / f'out_{self.serial}')
                        found[whole, name] = tuple(result.iter_events()), tuple(result.iter_calculations()), self.contents(made) if outputs else None
                self.assertEqual(groups.call_count == 0, whole, name)
        for name in cases:
            self.assertEqual(found[True, name], found[False, name])
        for name in ('exported', 'other'):
            self.assertEqual(found[True, name][:2], found[True, 'plain'][:2])
        self.assertTrue(found[True, 'plain'][0] and found[True, 'plain'][1])
        self.assertEqual(found[True, 'only'][2], found[True, 'exported'][2])

    def contents(self, made: object) -> dict:
        """发布的信号文件。参数: made (object): 发布清单。返回: {文件名: CSV的字节，或MF4的开始时刻与各信号的点}。异常: 读取错误。"""
        found = {}
        for path in sorted(export_root(made).rglob('*')):
            if path.name == 'original.csv':
                found[path.name] = path.read_bytes()
            elif path.suffix == '.mf4':
                walk = Walk(path.read_bytes())
                found[path.name] = walk.start, self.points(walk)
        return found

    def test_grid_values(self) -> None:
        """重采样的点：落在真实采样上取原值，两点之间按直线，间隔太大、缺一侧的点标为没有值。参数: 无。返回: None。异常: 断言失败。

        依据: 采样在1、2、4、5秒，值10、20、0、5。分析范围写到6秒或不写时，导出到最后一次采样5秒为止：5秒不写，但作4.5秒的右端，得2.5
        （BUG-RESAMPLE-004）。分析范围恰好写到5秒时不含终点，4.5秒缺右侧。2.5、3、3.5秒两侧相隔2秒，超过间隔上限1秒。"""
        for end, last in (('6s', True), (None, True), ('5s', False)):
            with self.subTest(end=end):
                self.grid_values(end, last)

    def grid_values(self, end: 'str | None', last: bool) -> None:
        """跑一次并核对各点。参数: end (str | None): 分析范围的终点，None为不写分析范围；last (bool): 最后一次采样是否作右端。返回: None。异常: 断言失败。"""
        rows = [dict(time=f'{time}s', values={'speed': value}) for time, value in ((1, 10), (2, 20), (4, 0), (5, 5))]
        raw = dict(config_version=4, dataset=dict(name='set', domain=dict(start='0s', end=end)) if end else dict(name='set'), sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='ns', clock='clock'), rows=rows)],
                   signals=[dict(name='speed', source='mem', field='speed', dtype='int64', unit='km/h', valid_for='2s')],
                   outputs=dict(signal_mf4=dict(signals=['speed'], resampling=dict(continuous=['speed'], period='500ms', max_gap='1s'))))
        (_, folder), = self.run_plan(raw)
        walk = Walk((folder / 'signals.mf4').read_bytes())
        self.assertEqual((walk.start, walk.groups[0]['comment'], walk.groups[0]['channels']['speed']['type'], walk.groups[0]['channels']['speed']['unit']), (0, 'mem, resampled', 4, 'km/h'))
        points = self.points(walk)['speed']
        self.assertEqual([(time / SECOND, value) for time, value in points if value is not None], [(1, 10), (1.5, 15), (2, 20), (4, 0)] + [(4.5, 2.5)] * last)
        self.assertEqual([time / SECOND for time, value in points if value is None], [2.5, 3, 3.5] + [4.5] * (not last))

    def test_types(self) -> None:
        """64位整数的两端、浮点、布尔、文字状态、负的编码、几个编码同一个文字、没有数据的信号；与CSV相同，并能用signal_mdf读回来。参数: 无。返回: None。异常: 断言失败。

        分析范围写到3秒，不含终点：z只在3秒有值，所以它一个值也没有。读回时不写范围，导出到最后一条记录2秒为止，三次采样都写出（SIGNAL-END-01）。"""
        rows = [(0, dict(i=-2 ** 63, u=2 ** 64 - 1, f=1e-300, b=True, s='b', n=-300)), (1, dict(i=2 ** 63 - 1, u=0, f=-2.5, b=False, s='a', n=5)), (2, dict(i=7, u=9, f=0.1, b=True, s='c', n=6)), (3, dict(i=0, z=1.0))]
        kinds = dict(i='int64', u='uint64', f='float64', b='bool', s='enum', n='enum', z='float64')
        choices = dict(s=[['a', 'first'], ['b', 'second'], ['c', 'third']], n=[[-300, 'low'], [5, 'ok'], [6, 'ok']])
        raw = dict(config_version=4, dataset=dict(name='set', domain=dict(start='0s', end='3s')), sources=[dict(name='mem', source_type='memory', time=dict(time_type='relative', unit='ns', clock='clock'), rows=[dict(time=f'{time}s', values=values) for time, values in rows])],
                   signals=[dict(name=name, source='mem', field=name, dtype=dtype, unit='1', valid_for='2s', **(dict(choices=choices[name]) if name in choices else {})) for name, dtype in kinds.items()],
                   outputs=dict(signal_mf4=dict(signals=list(kinds))))
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                walk, table = self.pair(raw, backend)
                groups = {group['name']: group for group in walk.groups}
                self.assertEqual({name: [raw_value(group, name, row) for row in range(group['count'])] for name, group in groups.items()},
                                 dict(i=[-2 ** 63, 2 ** 63 - 1, 7], u=[2 ** 64 - 1, 0, 9], f=[1e-300, -2.5, 0.1], b=[1, 0, 1], s=[1, 0, 2], n=[-300, 5, 5]))
                self.assertEqual({name: (groups[name]['channels'][name]['type'], groups[name]['channels'][name]['size'], groups[name]['channels'][name]['rule'][1]) for name in 'sn'},
                                 dict(s=(0, 1, {0.0: 'first', 1.0: 'second', 2.0: 'third'}), n=(2, 2, {-300.0: 'low', 5.0: 'ok'})))
                self.assertEqual([row['value'] for row in table if row['signal'] == 'n'], ['low', 'ok', 'ok'])
        (_, folder), = [item for item in self.run_plan(raw) if item[0]['export_type'] == 'signal_mf4']
        self.assertEqual(json.loads((folder / 'manifest.json').read_text('utf-8'))['without_values'], ['z'])
        (self.root / 'back.mf4').write_bytes((folder / 'signals.mf4').read_bytes())
        back = dict(config_version=4, dataset=dict(name='back'), sources=[dict(name='file', source_type='signal_mdf', paths='back.mf4')],
                    signals=[dict(name=name, field=name, valid_for='2s', dtype=kinds[name], unit='1', **({} if name != 'b' else dict(choices=[[0, False], [1, True]]))) for name in 'iufbn'], outputs=dict(signal_csv=dict(signals=list('iufbn'))))
        (_, folder), = self.run_plan(back)
        with (folder / 'original.csv').open(encoding='utf-8', newline='') as stream:
            found = {}
            for row in csv.DictReader(stream):
                found.setdefault(row['signal'], []).append(row['value'])
        self.assertEqual(found, dict(i=[str(-2 ** 63), str(2 ** 63 - 1), '7'], u=[str(2 ** 64 - 1), '0', '9'], f=['1e-300', '-2.5', '0.1'], b=['True', 'False', 'True'], n=['low', 'ok', 'ok']))

    def test_dates(self) -> None:
        """日期与时间的零点：绝对时间的来源从范围起点算起，时差照配置写；分析时间有负数时零点提前；没有日期的来源不写日期。参数: 无。返回: None。异常: 断言失败。"""
        def table(times: list, **time) -> 'tuple[Walk, list]':
            """一个信号表来源运行一次。参数: times (list): 时间列的文字；time: 来源的time。返回: 见pair。异常: 断言失败。"""
            (self.root / 'table.csv').write_text('t,x\n' + ''.join(f'{text},{n}\n' for n, text in enumerate(times)), 'utf-8')
            raw = dict(config_version=4, dataset=dict(name='set'), sources=[dict(name='tab', source_type='signal_csv', paths='table.csv', time_column='t', time=time)],
                       signals=[dict(name='x', source='tab', field='x', dtype='int64', unit='1', valid_for='2s')], outputs=dict(signal_mf4=dict(signals=['x'])))
            return self.pair(raw)
        moment = START - 8 * 3600 * SECOND
        clock = [f'2026-07-03T15:59:0{n}.5+08:00' for n in (6, 7, 8)]
        walk, rows = table(clock, time_type='absolute', unit='ISO8601', timezone='+08:00')
        self.assertEqual((walk.start, walk.zone), (moment + SECOND // 2, (480, 0, 2)))
        self.same(walk, rows, moment + SECOND // 2)
        walk, rows = table(clock, time_type='absolute', unit='ISO8601')
        self.assertEqual((walk.start, walk.zone), (moment + SECOND // 2, (0, 0, 0)))
        self.same(walk, rows, moment + SECOND // 2)
        walk, rows = table(['-2', '-1', '3'], time_type='relative', unit='s', clock='clock')
        self.assertEqual((walk.start, walk.zone), (0, (0, 0, 1)))
        self.same(walk, rows, -2 * SECOND)
        # 相对时间的CAN来源整体平移：日期按同一平移走，时刻仍是文件里记的时刻。
        raw = self.config(dict(signal_mf4=dict(signals=['volt'])))
        raw['sources'][0]['time'] = dict(offset='-1.5s')
        walk, rows = self.pair(raw)
        self.assertEqual(walk.start, START)
        self.same(walk, rows, -SECOND * 3 // 2)
        # BLF与MF4来源的分析时间本来就从1970年算起：零点改为范围起点，文件头写真正的日期；MF4文件头有时差的照写，只有UTC的写UTC。
        content = traffic(40, special=False)
        for name, options, zone, shift in (('b.blf', None, (0, 0, 1), 0), ('m.mf4', dict(zone=480), (480, 0, 2), 480), ('u.mf4', dict(flags=0), (0, 0, 0), 0)):
            with self.subTest(name):
                if options is None:
                    blf_log(self.root / name, content)
                else:
                    (self.root / name).write_bytes(mf4_log(content, **options))
                raw = self.config(dict(signal_mf4=dict(signals=['volt', 'count'])))
                raw['sources'][0]['paths'] = name
                walk, rows = self.pair(raw)
                self.assertEqual((walk.start, walk.zone), (BASE * SECOND, zone))
                self.same(walk, rows, (BASE + shift * 60) * SECOND)

    def test_errors(self) -> None:
        """写错信号名、窗口名、把状态放进连续量、开始时刻早于1970年：报错指到signal_mf4；说明与规范都认识它。参数: 无。返回: None。异常: 断言失败。"""
        for outputs, message in ((dict(signals=['nope']), r'\$\.outputs\.signal_mf4\.signals'), (dict(signals=['volt'], scope=dict(window='w')), r'\$\.outputs\.signal_mf4\.scope'),
                                 (dict(signals=['mode'], resampling=dict(continuous=['mode'], period='1s', max_gap='1s')), r'\$\.outputs\.signal_mf4\.resampling\.continuous'), (dict(signals=['volt'], name='x'), r'\$\.outputs\.signal_mf4')):
            with self.subTest(outputs=outputs), self.assertRaisesRegex(PlanValidationError, message):
                AnalysisPlan.from_dict(self.config(dict(signal_mf4=outputs)), base_dir=self.root)
        raw = self.config(dict(signal_mf4=dict(signals=['volt', 'mode'])))
        Draft202012Validator(json.loads((ROOT / 'Docs/Schema/analysis.schema.json').read_text('utf-8'))).validate(raw)
        plan = AnalysisPlan.from_dict(raw, base_dir=self.root)
        text = explanation_text(plan, explain_analysis_plan(plan))
        self.assertIn('signal CSV export: off (default)', text)
        self.assertIn('signal MF4 export: on, scope session; signals volt, mode; original samples kept, no resampling', text)
        (self.root / 'a.asc').write_text(data.ASC_TEXT.replace('Fri Jul 03 03:59:06.000 pm 2026', 'Fri Jul 03 03:59:06.000 pm 1969'), 'ascii')
        with self.assertRaisesRegex(Exception, 'MF4 cannot store a start time before 1970'):
            self.run_plan(raw)
        self.assertEqual(list(self.root.glob('work_*/exports/*')), [])


if __name__ == '__main__':
    unittest.main()
