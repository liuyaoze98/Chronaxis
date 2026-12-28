"""`chronaxis run`的HTML报告：输入文件的帧数、首末时间与时间线下面的文件行（HTML-REPORT-01/C3）。

2026-12-28 | [school] liuyaoze。
输入: 测试现写的两个ASC，文件首尾各有一种信号用不到的报文，中间还有错误帧、远程帧与没有数据的帧；其余格式由can convert转成。
输出: 对输入文件表、时间线下面那一行的断言。
预期依据: 帧数与首末时间与inspect对同一批文件给出的相同（inspect自己从头读文件），包括写成日期时间时的写法；inspect不认的原始报文CSV与信号表由写进文件的内容直接得出；
    横坐标按时间手算。读取时拿不到的一律留空，不允许写出猜的数。
"""

from decimal import Decimal
from importlib import import_module
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from chronaxis.report.run_facts import moment_text, recorded_kind
from mdf_signal_case import Item, Track, mdf4_file
from report_command_case import section_rows
from report_run_case import CONFIG, RunReportCase
from test_report_run_tables import rows_of, tables

LAYOUT = dict(fields=dict(timestamp='time', frame_id='id', data='data', payload_length='length', channel=dict(fixed=0),
                          is_extended=dict(fixed=False), is_fd=dict(fixed=False), is_rx=dict(fixed=True)))
COLUMNS = ['frames', 'first frame', 'last frame']  # 输入文件表里大小之后的三列。
SHIFT = Decimal('0.000001')  # move_to_follow把后一个文件的第一帧排在前一个文件最后一帧之后1微秒。


class InputFactTests(RunReportCase, unittest.TestCase):
    """输入文件表的帧数、首帧、末帧三列与时间线下面的文件行。"""

    def setUp(self) -> None:
        """在共用的例子之外写两个混合内容的ASC：甲12帧，乙9帧，乙的文件头晚20秒。参数: 无。返回: None。异常: OSError。"""
        super().setUp()
        # 小数部分都是二进制里写得准的数，BLF按浮点秒读出来也没有误差，才能逐位比。
        self.asc = []
        for name, clock, powers in (('甲.asc', '08:00:00.000', (50, 200, 200, 50, 300, 300, 300, 50)), ('乙.asc', '08:00:20.000', (200, 200, 50, 50, 200))):
            rows = ['0.250000 1 300 Rx d 1 00\n'] + [f'{second}.500000 1 200 Rx d 3 {power * 2 % 256:02X} {power * 2 // 256:02X} 01\n' for second, power in enumerate(powers)]
            rows += [f'{len(powers)}.625000 1 ErrorFrame\n', f'{len(powers)}.750000 1 301 Rx r 2\n', f'{len(powers)}.875000 1 302 Rx d 0\n']
            path = self.root / name
            path.write_text(f'date Mon Jan 01 {clock} 2024\nbase hex  timestamps absolute\n' + ''.join(rows), encoding='ascii')
            self.asc.append(path)

    def converted(self, form: str) -> list:
        """把两个ASC转成别的格式，同一个测试里只转一次。参数: form (str): 'asc'、'blf'或'mf4'。返回: 两个文件的路径，先后仍是甲、乙。异常: 断言失败。"""
        if form == 'asc':
            return self.asc
        if not (self.root / form).exists():
            code, out, err = self.cli('can', 'convert', *self.asc, '--format', form, '--name', 'as_{source}', '--output', self.root / form, '--no-report')
            self.assertEqual((code, err), (0, ''), out)
        return [self.root / form / f'as_{path.stem}.{form}' for path in self.asc]

    def inspected(self, paths: list) -> list:
        """inspect给出的各文件的帧数与首末时间。参数: paths (list): 文件。返回: 每个文件一个(帧数, 首, 末)，时间是Decimal秒；ASC是文件内的秒，乙的加上文件头晚的20秒。异常: 断言失败。"""
        code, out, err = self.cli('inspect', *paths, '--format', 'json')
        self.assertEqual((code, err), (0, ''), out)
        found = json.loads(out)['files']
        self.assertEqual([Path(item['path']) for item in found], paths)
        later = [Decimal(20 * (item['format'] == 'asc' and number == 1)) for number, item in enumerate(found)]
        return [(item['records'], Decimal(item['first_s']) + more, Decimal(item['last_s']) + more) for item, more in zip(found, later)]

    def dated(self, paths: list) -> list:
        """inspect给出的各文件的帧数与记录的日期时间。参数: paths (list): 有日期的文件。返回: 每个文件一行[帧数, 首, 末]，都是文字，与报告里的三格写法相同。异常: 断言失败。"""
        code, out, err = self.cli('inspect', *paths, '--format', 'json')
        self.assertEqual((code, err), (0, ''), out)
        found = json.loads(out)['files']
        self.assertTrue(all(item['recorded']['dated'] for item in found))
        return [[str(item['records']), item['recorded']['start'], item['recorded']['end']] for item in found]

    def plan(self, paths: list, source: 'dict | None' = None, **changes: object) -> Path:
        """换掉来源与若干设置，写一份配置；默认不要文本事件报告。

        参数: paths (list): 输入文件；source (dict | None): 来源里另加的字段；changes (object): 换掉的顶层字段，值为None时去掉这个字段，outputs里的也一样。
        返回: 配置路径。异常: OSError。
        """
        changes.setdefault('outputs', dict(event_report=False))
        path = self.write('inputs.json', sources=[dict(CONFIG['sources'][0], paths=[str(item) for item in paths], **(source or {}))], **changes)
        document = {key: value for key, value in json.loads(path.read_text(encoding='utf-8')).items() if value is not None}
        document['outputs'] = {key: value for key, value in document['outputs'].items() if value is not None}
        path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
        return path

    def listed(self, config: Path) -> tuple:
        """运行一份配置，读出输入文件表与文件行，再把结果文件夹删掉。

        参数: config (Path): 配置。返回: (表头里大小之后的各列, 各文件这几列的值, 是否画了文件行)。异常: 断言失败。
        """
        self.run_plan(config=config)
        text, parsed = self.report()
        head, *rows = section_rows(text, 'inputs')
        for item in sorted(self.output.rglob('*'), reverse=True):
            item.rmdir() if item.is_dir() else item.unlink()
        return head[4:], [row[4:] for row in rows], 'timeline' in parsed.ids and any(name.startswith('input files') for name, *_ in rows_of(text))

    def test_the_same_as_inspect(self) -> None:
        """ASC、BLF、MF4，一个与两个进程，各种接续方式，看全部帧与只看用得到的帧。预期：帧数与首末时间都和inspect相同；BLF、MF4写成日期时间，
        ASC与后一个文件平移过的写成秒，平移过的加上平移量；都画出文件行。参数: 无。返回: None。异常: 断言失败。"""
        for form in ('asc', 'blf', 'mf4'):
            paths = self.converted(form)
            (first, second), dates = self.inspected(paths), self.dated(paths)
            self.assertEqual([first[0], second[0]], [12, 9])
            moved = first[2] + SHIFT - second[1]
            for processes, merge, checks in ((1, {}, 'auto'), (1, {}, 'full'), (2, {}, 'auto'), (2, {}, 'full'), (1, dict(file_merge='strict_validation'), 'auto'),
                                             (2, dict(file_merge='strict_validation'), 'auto'), (1, dict(file_merge='move_to_follow'), 'auto'), (2, dict(file_merge='move_to_follow'), 'auto')):
                with self.subTest(form=form, processes=processes, merge=merge, checks=checks):
                    head, rows, drawn = self.listed(self.plan(paths, dict(merge, reader=dict(input_check=checks)), execution=dict(process_count=processes)))
                    more = moved if merge.get('file_merge') == 'move_to_follow' else 0
                    self.assertEqual((head, drawn), (COLUMNS, True))
                    if form != 'asc' and not more:
                        self.assertEqual(rows, dates)
                        continue
                    self.assertEqual([(int(row[0]), *(Decimal(value.removesuffix(' s')) for value in row[1:])) for row in rows], [first, (second[0], second[1] + more, second[2] + more)])

    def test_single_file_checked_in_full(self) -> None:
        """只有一个文件、核对全部帧。预期：首末时间照样写得出。参数: 无。返回: None。异常: 断言失败。"""
        for form in ('asc', 'blf'):
            with self.subTest(form=form):
                path = self.converted(form)[0]
                (count, first, last), = self.inspected([path])
                want = [[str(count), f'{first} s', f'{last} s']] if form == 'asc' else self.dated([path])
                self.assertEqual(self.listed(self.plan([path], dict(reader=dict(input_check='full')))), (COLUMNS, want, True))

    def test_integral_only_plans(self) -> None:
        """只有积分的计划在两个进程下走两条专用读取：按记录时间合并时一条，一个接一个读时另一条；默认改走按列读取，这里用环境变量保留它们。
        预期：走到的确实是这两条，帧数与首末时间和inspect相同。参数: 无。返回: None。异常: 断言失败。"""
        used = []
        for module, name in (('parallel_point_session', 'ParallelPointSession'), ('parallel_integral_session', 'ParallelIntegralSession')):
            kind = getattr(import_module('chronaxis.execution.' + module), name)
            start = kind.__init__
            self.enterContext(patch.object(kind, '__init__', lambda owner, *given, _start=start, _name=name, **options: (used.append(_name), _start(owner, *given, **options))[1]))
        self.enterContext(patch.dict(os.environ, CHRONAXIS_DIRECT_INTEGRALS='1'))
        changes = dict(signals=CONFIG['signals'][:1], rules=None, windows=None, calculations=[dict(name='energy', operation='integral', expr='power', scope='session')],
                       outputs=dict(event_report=False, signal_csv=None), execution=dict(process_count=2))
        for form in ('asc', 'blf'):
            paths = self.converted(form)
            want = [[str(count), f'{first} s', f'{last} s'] for count, first, last in self.inspected(paths)] if form == 'asc' else self.dated(paths)
            for merge, name in (('merge_by_time', 'ParallelPointSession'), ('strict_validation', 'ParallelIntegralSession')):
                with self.subTest(form=form, merge=merge):
                    used.clear()
                    # 没有规则也就没有事件，不画时间线。
                    self.assertEqual(self.listed(self.plan(paths, dict(file_merge=merge), **changes)), (COLUMNS, want, False))
                    self.assertEqual(used, [name])

    def test_times_that_the_reading_does_not_keep(self) -> None:
        """一个接一个读、又逐帧交出全部帧时，读取只留下整个来源的首末；BLF的整文件逐报文累计不看时间。预期：帧数照写，首末时间两列不出现，也不画文件行。
        参数: 无。返回: None。异常: 断言失败。"""
        strict = dict(file_merge='strict_validation', reader=dict(input_check='full'))
        for form in ('asc', 'blf'):
            with self.subTest(form=form, case='full'):
                self.assertEqual(self.listed(self.plan(self.converted(form), strict)), (['frames'], [['12'], ['9']], False))
        totals = dict(signals=[dict(name='power', field=dict(frame_id=512, signal='Power'), period='1s')], rules=None, windows=None, calculations=None, outputs=dict(event_report=False, signal_csv=None),
                      message_calculations=[dict(name='energy', expr='power * period', unit='J', parameters=dict(period=dict(unit='s', value=1)), update_message=dict(frame_id=512))])
        self.assertEqual(self.listed(self.plan(self.converted('blf'), **totals)), (['frames'], [['12'], ['9']], False))

    def test_event_report_supplies_the_missing_times(self) -> None:
        """与上一个测试相同的读法，但要了文本事件报告，它已经读过各文件的时间范围。预期：首末时间取它的，与inspect相同，并画出文件行。
        参数: 无。返回: None。异常: 断言失败。"""
        want = self.inspected(self.asc)
        config = self.plan(self.asc, dict(file_merge='strict_validation', reader=dict(input_check='full')), outputs=dict(event_report=True))
        self.assertEqual(self.listed(config), (COLUMNS, [[str(count), f'{first} s', f'{last} s'] for count, first, last in want], True))

    def test_dates_on_the_time_axis(self) -> None:
        """共用例子里的两个文件转成BLF。预期：刻度是钟表上的时刻，第一个刻度带日期，图下写明是记录的日期时间、结果表里写成秒；色块的位置与ASC时完全相同；
        结果表仍与CSV逐格相同，里面是秒。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan(config=self.plan(self.asc))
        want = rows_of(self.report()[0])
        self.set_aside('asc_out')
        self.run_plan(config=self.plan(self.converted('blf')))
        text = self.report()[0]
        timeline = text.split('<section id="timeline">')[1].split('</section>')[0]
        self.assertEqual(rows_of(text), want)
        self.assertIn('The recorded date and time; the result tables give the same times in seconds. A line is an event with a single time.', timeline)
        ticks = re.findall(r'<text x="[^"]+" y="\d+">([^<]+)</text>', timeline.split('text-anchor="middle"')[1])
        # 轴长超过25秒、宽1000像素，一格至少要84像素（日期10个字符）：2秒一格不到80像素，不够，所以5秒一格。
        self.assertEqual(ticks[:3], ['08:00:05', '2024-01-01', '08:00:10'])
        head, *rows = self.table('event_results')
        self.assertEqual(tables(text)['Events'], [head, *rows])
        self.assertEqual(rows[0][2], '1704096001.5')  # 2024-01-01 08:00:01.5，当地时刻当作1970年起的秒数。

    def test_when_seconds_are_kept(self) -> None:
        """BLF与MF4里每一种“分析时间不一定是记录的日期时间”的情形：来源写了偏移、一个文件写了偏移、写了开始时刻、按绝对时间读、与ASC混用、另有一个信号表来源、
        文件头没有日期。预期：都写秒，图下也是秒的说明；只写了时钟名称或写明can_blf的照样写日期时间。参数: 无。返回: None。异常: 断言失败。"""
        blf, mf4 = self.converted('blf'), self.converted('mf4')
        bare = bytearray(blf[0].read_bytes())
        bare[40:72] = bytes(32)  # BLF文件头里的开始与结束时刻，各8个双字节数；全为0就是没有日期。
        (self.root / 'bare.blf').write_bytes(bare)
        (self.root / 'table.csv').write_text('t,p\n0,50\n1,200\n', encoding='ascii')
        table = dict(name='table', source_type='signal_csv', path='table.csv', time_column='t', time=dict(unit='s', clock='bench'))
        first = dict(CONFIG['sources'][0], time=dict(clock='bench'), paths=[str(blf[0])])
        both = dict(sources=[first, table], signals=[*(dict(item, source='bus') for item in CONFIG['signals']), dict(name='extra', source='table', field='p', dtype='float64', unit='W', valid_for='2s')])
        twice = dict(sources=[first, dict(first, name='other', paths=[str(blf[1])])], signals=[dict(CONFIG['signals'][0], source='bus'), dict(CONFIG['signals'][1], source='other')])
        absolute = dict(time=dict(time_type='absolute', timezone='+08:00'))
        cases = {'source offset': (blf, dict(time=dict(offset='1s')), {}, False), 'file offset': ([blf[0], dict(path=str(blf[1]), offset='1s')], {}, {}, False),
                 'start': ([dict(path=str(blf[0]), start='2024-01-01 09:00:00')], {}, {}, False), 'blf absolute': (blf, absolute, {}, False), 'mf4 absolute': (mf4, absolute, {}, False),
                 'mf4 offset': (mf4, dict(time=dict(offset='1s')), {}, False), 'mixed': ([self.asc[0], blf[1]], {}, {}, False), 'asc absolute': (self.asc, absolute, {}, False),
                 'no date': ([self.root / 'bare.blf'], {}, {}, False),
                 'other table': (blf, {}, both, False), 'clock': (blf, dict(time=dict(clock='bench')), {}, True), 'can_blf': (blf, dict(source_type='can_blf'), {}, True), 'two sources': (blf, {}, twice, True)}
        for name, (paths, source, changes, dated) in cases.items():
            with self.subTest(case=name):
                listed = [dict(CONFIG['sources'][0], paths=[item if type(item) is dict else str(item) for item in paths], **source)]
                self.run_plan(config=self.write('case.json', **(dict(sources=listed, outputs=dict(event_report=False)) | changes)))
                text = self.report()[0]
                self.set_aside(name)
                cells = [cell for row in section_rows(text, 'inputs') for cell in row[5:7] if len(row) > 5 and cell and not cell.endswith('frame')]
                self.assertTrue(cells)
                self.assertEqual({'-' in cell for cell in cells}, {dated}, cells)
                self.assertEqual('The recorded date and time;' in text, dated)
                self.assertEqual('Seconds on the analysis time axis' in text, not dated)

    def test_measured_signals_have_dates(self) -> None:
        """测量文件，文件头是2023-11-14 22:13:20，规则在第2到第4秒成立。预期：时间线写日期时间。参数: 无。返回: None。异常: 断言失败。"""
        track = Track('fast', [index * 10**9 for index in range(6)], [Item('Speed', 'u2', [0, 0, 9, 9, 0, 0], 'V')])
        (self.root / 'm.mf4').write_bytes(mdf4_file([track], start=1_700_000_000 * 10**9))
        self.run_plan(config=self.write('measured.json', sources=[dict(name='m', source_type='signal_mdf', path='m.mf4')], signals=[dict(name='speed', field='Speed', valid_for='1500ms')],
                                        rules=[dict(name='fast', rule_type='condition_duration', condition='speed > 5', minimum_duration='0s', duration_comparison='>=', selection_origin='onset')],
                                        windows=[], calculations=[], outputs=dict(event_report=False, signal_csv=dict(signals=['speed'], scope='session'))))
        timeline = self.report()[0].split('<section id="timeline">')[1].split('</section>')[0]
        self.assertIn('The recorded date and time;', timeline)
        self.assertIn('>22:13:21.0</text>', timeline)
        self.assertIn('>2023-11-14</text>', timeline)

    def test_how_a_moment_is_written(self) -> None:
        """同一个时刻的几种写法。预期：BLF的浮点误差（例如少76纳秒）四舍五入到微秒后没有了，MF4的纳秒照转换报告截掉，不是日期时间的写成秒，空的还是空的；
        什么都没读到时不算日期时间。参数: 无。返回: None。异常: 断言失败。"""
        moment = (1_704_096_000 * 10**6 + 152_402) * 1000
        self.assertEqual([moment_text(moment - 76, 'blf'), moment_text(moment + 116, 'blf'), moment_text(moment + 999, 'mdf'), moment_text(moment, None), moment_text(None, 'blf'), moment_text(None, None)],
                         ['2024-01-01 08:00:00.152402', '2024-01-01 08:00:00.152402', '2024-01-01 08:00:00.152402', '1704096000.152402 s', None, None])
        self.assertIsNone(recorded_kind(None, None))

    def test_raw_frame_csv(self) -> None:
        """原始报文CSV两个文件，首尾各一帧别的报文。预期：帧数与首末时间就是写进文件的，用不到的行也算在内。参数: 无。返回: None。异常: 断言失败。"""
        paths = []
        for name, start, powers in (('one.csv', 0, (50, 200, 200, 50)), ('two.csv', 20, (200, 50))):
            lines = [f'{start}.25,300,1,00\n'] + [f'{start + second}.5,200,3,{power * 2 % 256:02X} {power * 2 // 256:02X} 01\n' for second, power in enumerate(powers)] + [f'{start + len(powers)}.75,302,0,\n']
            (self.root / name).write_text('time,id,length,data\n' + ''.join(lines), encoding='ascii')
            paths.append(self.root / name)
        for checks in ('auto', 'full'):
            with self.subTest(checks=checks):
                config = self.plan(paths, dict(source_type='raw_can_csv', time=dict(unit='s'), reader=dict(id_base=16, layout=LAYOUT, time_format='numeric', input_check=checks)))
                self.assertEqual(self.listed(config), (COLUMNS, [['6', '0.25 s', '4.75 s'], ['4', '20.25 s', '22.75 s']], True))

    def test_inputs_without_these_facts(self) -> None:
        """信号表没有帧；只导出原始报文时文件由另一条路径直接转写，不留各文件的事实。预期：三列都不出现，不画文件行，页面照常。
        参数: 无。返回: None。异常: 断言失败。"""
        (self.root / 'table.csv').write_text('t,p\n0,50\n1,200\n2,200\n3,200\n4,50\n', encoding='ascii')
        table = dict(name='table', source_type='signal_csv', path='table.csv', time_column='t', time=dict(unit='s'))
        config = self.write('table.json', sources=[table], signals=[dict(name='power', field='p', dtype='float64', unit='W', valid_for='2s')], rules=CONFIG['rules'][:1],
                            outputs=dict(event_report=False))
        self.run_plan(config=config)
        text = self.report()[0]
        self.assertEqual(section_rows(text, 'inputs')[0], ['no.', 'file', 'format', 'size'])
        self.assertEqual([name for name, *_ in rows_of(text)], ['high'])
        self.assertNotIn('Gray blocks', text)
        self.set_aside('table')
        config = self.root / 'frames.json'
        config.write_text(json.dumps(dict(config_version=4, dataset=dict(name='pack'), signals=[], sources=[dict(name='bus', paths=[str(path) for path in self.asc], dbc_by_channel={'1': 'x.dbc'})],
                                          outputs=dict(can_frames=dict(format='asc', name='all'))), ensure_ascii=False), encoding='utf-8')
        self.assertEqual(self.listed(config), ([], [[], []], False))

    def test_where_the_files_are_drawn(self) -> None:
        """共用的例子：第一个文件0到7秒，第二个20到24秒，时间轴0到24秒，画图区1000像素。预期：最下面一行“input files”有两块，深浅两种灰，位置手算；
        图下说明这一行是什么、为什么有两种灰；上面各规则的行不变。参数: 无。返回: None。异常: 断言失败。"""
        self.run_plan()
        text = self.report()[0]
        *rules, files = rows_of(text)
        self.assertEqual([name for name, *_ in rules], ['high', 'jump', 'never'])
        self.assertEqual(files, ('input files', [('0.00', f'{7 * 1000 / 24:.2f}'), (f'{20 * 1000 / 24:.2f}', f'{1000 - round(20 * 1000 / 24, 2):.2f}')], []))
        timeline = text.split('<section id="timeline">')[1].split('</section>')[0]
        self.assertEqual([timeline.count(f'<g fill="{color}" stroke="none">') for color in ('#257de0', '#8a94a3', '#565f6e')], [3, 1, 1])
        self.assertIn('Gray blocks show the time that each input file covers. Light and dark gray take turns, so you can see where one file ends and the next begins.', timeline)

    def test_two_sources(self) -> None:
        """两个来源各一个文件；两边声明同一个时钟，各自的0秒是自己第一个文件的文件头时刻。预期：输入文件表按来源分开，时间是各自的秒，文件行每个来源一行，名称带来源名。参数: 无。返回: None。异常: 断言失败。"""
        name = CONFIG['sources'][0]
        sources = [dict(name, name='left', time=dict(clock='bench'), paths=[str(self.asc[0])]), dict(name, name='right', time=dict(clock='bench'), paths=[str(self.asc[1])])]
        signals = [dict(CONFIG['signals'][0], source='left'), dict(CONFIG['signals'][1], source='right')]
        self.run_plan(config=self.write('two.json', sources=sources, signals=signals, outputs=dict(event_report=False)))
        text = self.report()[0]
        self.assertEqual([item[0] for item in rows_of(text)[3:]], ['input files of left', 'input files of right'])
        self.assertNotIn('take turns', text)  # 每行只有一个文件，用不着两种灰。
        self.assertEqual([row[-3:] for row in section_rows(text, 'inputs') if len(row) > 1 and row[-1].endswith(' s')], [['12', '0.25 s', '8.875 s'], ['9', '0.25 s', '5.875 s']])


if __name__ == '__main__':
    unittest.main()
