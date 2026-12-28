"""can compare的HTML报告（HTML-REPORT-01/B3）。

2026-12-28 | [school] liuyaoze。
输入: 测试现写的小ASC：同一段周期报文写成A、B两份，B里删几帧、多几帧、改数据、挪时间；另用随机时刻核对差异位置图的压缩。
输出: 对结果文件夹、屏幕文字与页面内容的断言；各命令共同的规则由report_command_case给出。
预期依据: 差异按写文件时改了哪几帧手数；位置图的横坐标按“时刻在两边首末帧之间的比例乘1000像素”手算；
    压缩后的图与不压缩时逐字节相同。
"""

import csv
from datetime import datetime
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import numpy as np
from report_command_case import STAMP, CommandReportTests, report_without_times, section_rows

from chronaxis.can_compare import compare_can_files
from chronaxis.report.figures import ChartRow, block_chart
from chronaxis.results.frame_compare import DIFFERENCE_KINDS, DifferenceTimes

HEAD = 'date Fri Jul 3 03:59:06.000 pm 2026\nbase hex  timestamps absolute\ninternal events logged\nBegin TriggerBlock Fri Jul 3 03:59:06.000 pm 2026\n'
PLAIN_HEAD = 'base hex  timestamps absolute\ninternal events logged\n'  # 没有日期的文件头。
IDS = ('1E5', '2AE', '18FF0001x')  # 轮流出现的三个报文，最后一个是扩展帧。


def asc_rows(count: int, *, drop: 'set | None' = None, data: 'set | None' = None, late: 'set | None' = None, start: int = 0) -> str:
    """每10毫秒一帧、三个报文轮流的ASC正文，数据的前两个字节是帧的序号，所以各帧内容都不同。

    参数: count (int): 写到第几帧为止；drop (set | None): 不写的帧；data (set | None): 第3个数据字节改成AA的帧；
        late (set | None): 时间晚2毫秒的帧；start (int): 从第几帧开始写。帧的序号都从0数。
    返回: 正文。异常: 无。
    """
    out = []
    for k in range(start, count):
        if k not in (drop or ()):
            text = f'{k % 256:02X} {k // 256:02X} ' + ('AA' if k in (data or ()) else '00') + ' 01 02 03 04 05'
            out.append(f'   {k / 100 + (0.002 if k in (late or ()) else 0):.6f} 1  {IDS[k % 3]:<15} Rx   d 8 {text}\n')
    return ''.join(out)


class CompareReportTests(CommandReportTests, unittest.TestCase):
    """两份A边分卷与一份B边的比对（四类差异都有），加上只在屏幕给结论、差异太多、位置图、特别的名称。"""

    task = 'can compare'  # 任务类型。
    record_prefix = 'comparison_'  # 文本报告的文件名开头。
    report_prefix = 'comparison_'  # HTML报告的文件名开头，与文本报告相同，照方案第四节的表。
    page_module = 'chronaxis.report.compare_page'  # 写页面的模块。
    record_function = 'chronaxis.can_compare.report_text'  # 排文本报告的函数。
    success = 3  # 有差异时的退出码。

    def prepare(self) -> None:
        """A边两个文件共100帧（0至0.99秒）；B边删第5、50帧，第10、11帧改数据，第30帧晚2毫秒，末尾多一帧（1.00秒）。参数: 无。返回: None。异常: OSError。"""
        self.write('a1.asc', asc_rows(40))
        self.write('a2.asc', asc_rows(100, start=40))
        self.write('b.asc', asc_rows(101, drop={5, 50}, data={10, 11}, late={30}))

    def write(self, name: str, rows: str, head: str = HEAD) -> Path:
        """写一份ASC。参数: name (str): 文件名；rows (str): 正文；head (str): 文件头。返回: 路径。异常: OSError。"""
        path = self.root / name
        path.write_text(head + rows + ('End TriggerBlock\n' if head == HEAD else ''), encoding='ascii')
        return path

    def arguments(self) -> list:
        """见基类：两份分卷用通配符。参数: 无。返回: 参数列表。异常: 无。"""
        return ['can', 'compare', self.root / 'a?.asc', self.root / 'b.asc']

    def failing(self) -> list:
        """见基类：B边最后一行时间倒退，读到那里才知道。参数: 无。返回: 参数列表。异常: OSError。"""
        return ['can', 'compare', self.root / 'a1.asc', self.write('bad.asc', asc_rows(40) + asc_rows(1))]

    def call(self, **options: object) -> 'CompareResult':
        """见基类。参数: options (object): 另给的参数。返回: CompareResult。异常: 运行错误。"""
        return compare_can_files(str(self.root / 'a?.asc'), self.root / 'b.asc', self.output, **options)

    def compare(self, *arguments: object, code: int = 3) -> tuple:
        """运行一次比对并读报告。参数: arguments (object): can compare之后的参数，不含--output；code (int): 预期的退出码。返回: (页面文字, ParsedPage)。异常: 断言失败。"""
        done, _, err = self.cli('can', 'compare', *arguments, '--output', self.output)
        self.assertEqual((done, err), (code, ''))
        return self.report()

    def test_counts_tables_and_times(self) -> None:
        """四类差异都有的例子，另写差异表。预期：结论是红色的different；两边各一张文件表；计数与按报文的表按改动手数；
        明细里每一处的时间与差异表的时间相同；差异表列在输出文件里并有链接。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.compare(self.root / 'a?.asc', self.root / 'b.asc', '--differences-csv')
        self.assertEqual(page.text_in('h2'), ['Run', 'Input files', 'Settings', 'Counts', 'Differences', 'Output files', 'Run record'])
        self.assertIn('<span class="state bad">different: 2 only in A, 1 only in B, 2 different content, 1 different time</span>', text)
        self.assertEqual(page.text_in('h3'), ['A: 2 files, 100 frames', 'B: 1 file, 99 frames', 'By message (only messages with differences)',
                                             'When the differences are', 'The differences one by one'])
        files = section_rows(text, 'inputs')
        self.assertEqual(files[0], ['no.', 'file', 'format', 'size', 'frames', 'first frame', 'last frame'])
        self.assertEqual([(row[1], *row[4:]) for row in files if row[0] != 'no.'], [
            (str(self.root / 'a1.asc'), '40', '2026-07-03 15:59:06.000', '2026-07-03 15:59:06.390'),
            (str(self.root / 'a2.asc'), '60', '2026-07-03 15:59:06.400', '2026-07-03 15:59:06.990'),
            (str(self.root / 'b.asc'), '99', '2026-07-03 15:59:06.000', '2026-07-03 15:59:07.000')])
        values = page.text_in('td')
        # A边100帧，删掉的2帧、改数据的2帧、挪时间的1帧以外都相同。
        self.assertIn('95 frame pairs', values)
        self.assertIn('A: merge_by_time (frames sorted by recorded time)', values)
        # 第5、11、50帧是0x18FF0001（序号除以3余2），第10、100帧是0x2AE（余1），第30帧是0x1E5（余0）。
        self.assertEqual(section_rows(text, 'counts'), [['channel', 'ID', 'type', 'A frames', 'B frames', 'only in A', 'only in B', 'content', 'time'],
            ['1', '0x1E5', 'data', '34', '34', '0', '0', '0', '1'], ['1', '0x2AE', 'data', '33', '34', '0', '1', '1', '0'],
            ['1', '0x18FF0001 ext', 'data', '33', '31', '2', '0', '1', '0']])
        rows = section_rows(text, 'differences')
        self.assertEqual(rows[1], ['1', 'only in A', '2026-07-03 15:59:06.050', 'a1.asc #6', '-', '1', '0x18FF0001 ext', '05 00 00 01 02 03 04 05'])
        self.assertEqual(rows[2][1:], ['different content', '2026-07-03 15:59:06.100', 'a1.asc #11', 'b.asc #10', '1', '0x2AE',
                                       '0A 00 00 01 02 03 04 05 -> 0A 00 AA 01 02 03 04 05 (byte 3)'])
        table = self.only('differences_*.csv')
        with table.open(encoding='utf-8-sig', newline='') as stream:
            listed = [(row['number'], row['difference'], row['time A'] or row['time B']) for row in csv.DictReader(stream)]
        self.assertEqual([tuple(row[:3]) for row in rows[1:]], listed)
        self.assertEqual([row[0] for row in section_rows(text, 'outputs')], ['file', table.name])
        self.assertIn('6 rows', values)

    def test_positions_in_the_chart(self) -> None:
        """两边首末帧为0与1.00秒，图宽1000像素，所以第k帧的横坐标是10k。预期：只在A两条线在50、500，只在B一条在1000，
        内容不同两条在100、110，时间不同一条在300（取A边的时间）；四行名称从上到下。参数: 无。返回: None。异常: 断言失败。"""
        text, _ = self.compare(self.root / 'a?.asc', self.root / 'b.asc')
        chart = re.search(r'<svg.*?</svg>', text, re.S)[0]
        lines = re.findall(r'<g stroke="#257de0" stroke-width="1.5">\n(.*?)</g>', chart, re.S)
        self.assertEqual([re.findall(r'x1="([\d.]+)"', group) for group in lines], [['50.00', '500.00'], ['1000.00'], ['100.00', '110.00'], ['300.00']])
        self.assertEqual([chart.index(f'>{kind}<') for kind in DIFFERENCE_KINDS], sorted(chart.index(f'>{kind}<') for kind in DIFFERENCE_KINDS))

    def test_without_output_nothing_changes(self) -> None:
        """不带--output。预期：不写文件；屏幕与--json的输出和加了--no-report时逐字节相同，没有报告一行；不加载报告的代码；
        Python函数的html_report为None。参数: 无。返回: None。异常: 断言失败。"""
        before = sorted(self.root.iterdir())
        for extra in ((), ('--json',)):
            code, out, err = self.cli(*self.arguments(), *extra)
            with patch.dict('sys.modules', {'chronaxis.report': None, 'chronaxis.report.common': None, 'chronaxis.report.compare_page': None}):
                again = self.cli(*self.arguments(), *extra)
                off = self.cli(*self.arguments(), *extra, '--no-report')
            self.assertEqual((code, err, again[0], off[0], off[2]), (3, '', 3, 3, ''))
            self.assertNotIn('html', out)
            # 生成时间精确到秒，几次运行可能跨过整秒，不参与比较。
            strip = lambda text: re.sub(r'"created": "[^"]*"', '', text)
            self.assertEqual([strip(again[1]), strip(off[1])], [strip(out)] * 2)
        self.assertIsNone(compare_can_files(self.root / 'a1.asc', self.root / 'b.asc').html_report)
        self.assertEqual(sorted(self.root.iterdir()), before)

    def test_identical(self) -> None:
        """同一个文件与自己比。预期：绿色的identical，退出码0；没有“差异”一块，也没有按报文的表。参数: 无。返回: None。异常: 断言失败。"""
        text, page = self.compare(self.root / 'a1.asc', self.root / 'a1.asc', code=0)
        self.assertIn('<span class="state good">identical</span>', text)
        self.assertEqual(page.text_in('h2'), ['Run', 'Input files', 'Settings', 'Counts', 'Run record'])
        self.assertEqual(section_rows(text, 'counts'), [])
        self.assertIn('40 frame pairs', page.text_in('td'))

    def test_more_differences_than_the_limit(self) -> None:
        """1500帧的数据都不同，超过文本报告留的1000处。预期：只列前200处并写明一共1,500处；要了差异表时指向它；没要时说明文本报告里有前1,000处、怎样得到全部。
        参数: 无。返回: None。异常: 断言失败。"""
        self.write('long_a.asc', asc_rows(1500))
        self.write('long_b.asc', asc_rows(1500, data=set(range(1500))))
        for extra in ((), ('--differences-csv',)):
            text, _ = self.compare(self.root / 'long_a.asc', self.root / 'long_b.asc', *extra)
            rows = section_rows(text, 'differences')
            self.assertEqual((len(rows), rows[-1][0]), (201, '200'))
            table = self.only('differences_*.csv').name if extra else None
            record = self.only('comparison_*.txt').name
            where = (f'All rows: <a href="{table}">{table}</a>' if extra else
                     f'<a href="{record}">{record}</a> lists the first 1,000; add --differences-csv to write all of them to a CSV file.')
            self.assertIn(f'<p class="more">Only the first 200 of 1,500 rows are listed. {where}</p>', text)
            self.set_aside('out' + str(len(extra)))

    def test_text_report_lists_the_rest_of_the_differences(self) -> None:
        """300处差异，文本报告全部列得下；一次在命令行写两个文件，一次用配置文件。预期：都写明文本报告里有全部300处；
        要差异表的办法按用法各写各的，因为用配置文件时命令行上不能给--differences-csv。参数: 无。返回: None。异常: 断言失败。"""
        self.write('long_a.asc', asc_rows(300))
        self.write('long_b.asc', asc_rows(300, data=set(range(300))))
        config = self.write('c.json', json.dumps({'sources': [{'name': 'one', 'paths': 'long_a.asc'}, {'name': 'two', 'paths': 'long_b.asc'}]}), '')
        for index, (given, switch) in enumerate((((self.root / 'long_a.asc', self.root / 'long_b.asc'), 'add --differences-csv'),
                                                 ((config,), 'set differences_csv: true under compare in the config file'))):
            text, _ = self.compare(*given)
            record = self.only('comparison_*.txt').name
            self.assertIn(f'<p class="more">Only the first 200 of 300 rows are listed. <a href="{record}">{record}</a> lists all of them; '
                          f'{switch} to write all of them to a CSV file.</p>', text)
            self.set_aside('out' + str(index))

    def test_config_file_with_shift_map_and_hint(self) -> None:
        """配置文件：两边起了名字，B边是同样的内容，改通道号、把时间挪了3毫秒，只比一段、只比两个报文，不比通道与方向；差异都是时间不同。
        预期：配置路径、两边的名字、改号、挪动、时间段、筛选与时钟提示都在页面里。参数: 无。返回: None。异常: 断言失败。"""
        self.write('c.asc', asc_rows(40))
        moved = {'path': 'c.asc', 'channel_map': {'1': 2}, 'time_shift': '3ms'}
        config = dict(sources=[dict(name='logger_1', paths=['a1.asc']), dict(name='logger_2', paths=[moved])],
                      compare=dict(ignore=['channel', 'direction'], filter=dict(ids=['0x1E5', '0x2AE'])), ranges=[dict(end='a1.asc@0.3')])
        path = self.root / 'compare.json'
        path.write_text(json.dumps(config), encoding='utf-8')
        text, page = self.compare(path)
        values = page.text_in('td')
        for value in (str(path), 'logger_2: c.asc: channel 1 -> 2', 'logger_2: c.asc: +0.003000 s', '~ a1.asc@0.3', 'IDs 0x1E5, 0x2AE'):
            self.assertIn(value, values)
        self.assertTrue(any(title.startswith('A: logger_1 (1 file, ') for title in page.text_in('h3')))
        self.assertIn('if the two loggers\' clocks differ, compare again with --time-shift FILE=-0.003s for the files of logger_2', ' '.join(page.text_in('li')))

    def test_dates_on_one_side_only(self) -> None:
        """A边有日期、B边没有，只比内容。预期：照样写报告与明细，不画位置图，提示里说明原因。参数: 无。返回: None。异常: 断言失败。"""
        self.write('plain.asc', asc_rows(40, data={7}), PLAIN_HEAD)
        text, page = self.compare(self.root / 'a1.asc', self.root / 'plain.asc', '--ignore', 'time')
        self.assertNotIn('<svg', text)
        self.assertEqual(page.text_in('li'), ['No chart shows when the differences are: some files have dates and others do not, '
                                              'so their times cannot be put on one axis.'])
        self.assertEqual(len(section_rows(text, 'differences')), 2)

    def test_nasty_names(self) -> None:
        """文件名带&、单引号、中文与#。预期：页面正常，路径与明细里的文件名照原样显示。参数: 无。返回: None。异常: 断言失败。"""
        left, right = self.write("a & 'b' 电流#1.asc", asc_rows(40)), self.write('b;c 100%.asc', asc_rows(39))
        text, page = self.compare(left, right)
        self.assertEqual([row[1] for row in section_rows(text, 'inputs') if row[0] == '1'], [str(left), str(right)])
        self.assertEqual(section_rows(text, 'differences')[1][3], "a & 'b' 电流#1.asc #40")

    def test_process_count_does_not_change_the_page(self) -> None:
        """同一份比对用1个与2个进程。预期：除进程数、命令行与时刻外页面逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        pages = []
        for count in ('1', '2'):
            text, _ = self.compare(self.root / 'a?.asc', self.root / 'b.asc', '--process-count', count)
            pages.append(re.sub(r'(<th scope="row">(?:processes|command)</th><td>)[^<]*', r'\1', report_without_times(text)))
            self.set_aside('out' + count)
        self.assertEqual(*pages)


class DifferenceTimesTests(unittest.TestCase):
    """差异位置图用的时刻：内存固定，压缩不改变画出来的图。"""

    def drawn(self, times: list, start: int, end: int, limit: int) -> tuple:
        """用留着的时刻与全部时刻各画一张图。参数: times (list): 分批交进来的时刻数组；start (int): 图的开始；end (int): 图的结束；
            limit (int): 一行最多单独画几个。返回: (DifferenceTimes, 用留着的画的图, 用全部画的图)。异常: 无。"""
        kept = DifferenceTimes()
        for part in times:
            kept.add(part)
        every = np.sort(np.concatenate(times)).tolist()
        draw = lambda items: block_chart([ChartRow('x', items)], start, end, dated=True, limit=limit, label='x')
        return kept, draw(kept.items(limit)), draw((time, None) for time in every)

    def test_thinned_times_draw_the_same_chart(self) -> None:
        """20万个时刻，几种分布：均匀、集中在几小段、大多在开头而有一个在末尾、每隔固定时间一个；画的范围有刚好的，也有长得多的。
        预期：留下的不超过16384个，画出的图与留着全部时刻时逐字节相同。参数: 无。返回: None。异常: 断言失败。"""
        base, rng = int(datetime(2026, 7, 3).timestamp()) * 10**9, np.random.default_rng(20261228)
        hour = 3600 * 10**9
        cases = {'uniform': rng.integers(0, hour, 200_000), 'bursts': rng.choice([1, 20, 21, 55], 200_000) * 60 * 10**9 + rng.integers(0, 10**9, 200_000),
                 'tail': np.r_[rng.integers(0, 10**7, 199_999), hour - 1], 'periodic': np.arange(200_000) * 10**7}
        for name, times in cases.items():
            for wider in (0, 5 * hour):
                with self.subTest(name, wider=wider):
                    whole = (times + base).astype(np.int64)
                    kept, short, full = self.drawn(np.array_split(whole, 700), int(whole.min()), int(whole.max()) + wider, 2000)
                    self.assertLessEqual(kept._size, 16384)
                    self.assertEqual(kept.count, 200_000)
                    self.assertEqual(short, full)
                    self.assertIn('drawn by pixel', short.note)

    def test_few_times_are_all_kept(self) -> None:
        """2000个时刻，正好到上限。预期：全部单独画，与直接画相同，没有合并的说明；一个时刻都没有时没有内容。参数: 无。返回: None。异常: 断言失败。"""
        times = np.arange(2000, dtype=np.int64) * 10**6
        kept, short, full = self.drawn([times], 0, 2 * 10**9, 2000)
        self.assertEqual((short, short.note, kept.count), (full, '', 2000))
        self.assertEqual(list(DifferenceTimes().items(2000)), [])

    def test_many_differences_at_one_moment(self) -> None:
        """3万处差异都在同两个时刻。预期：留下的只有两个，但图仍按“太多”合并，与留着全部时刻时相同。参数: 无。返回: None。异常: 断言失败。"""
        times = np.repeat(np.array([10**9, 3 * 10**9], np.int64), 15_000)
        _, short, full = self.drawn([times], 0, 4 * 10**9, 2000)
        self.assertEqual(short, full)
        self.assertIn('drawn by pixel', short.note)


if __name__ == '__main__':
    unittest.main()
