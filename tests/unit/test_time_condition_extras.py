"""规则条件里引用时间的配套收尾（TIME-COND-01/B3）：时间来源不会被读取时的报错、各文件平移不一致时与--range的对照、
run摘要里写出的实际换算结果。

2026-12-19 | [school] liuyaoze。
输入: 随册的三个合成ASC分卷Docs/Current/examples/data/can/convert/vol1.asc至vol3.asc（日期行15:59:06、16、26），以及测试里写的
    内存来源；都是合成数据。
输出: 对validate与run报错原文、两条路径的结果、切点与can convert --range换算结果相同、运行清单与run摘要说明原文的断言。
预期依据:
    - 报错与说明的原文是本任务定下的英文文字。
    - move_to_follow：can convert对同一写法给出的分析时间就是预期（两者应当用同一套换算）。
    - 换算结果：relative时分析时间0是15:59:06，"2026-07-03 15:59:13"为7秒，elapsed 15秒为15秒，time_of_day "15:59:08"为2秒，
      "vol3.asc@20"在vol3（接在20秒）之后20秒、>又往后1纳秒，为40.000000001秒，晚于数据末尾34秒（第28秒）。
    - time_of_day的次数（D1）：写下的时刻在数据范围内每天出现一次，午夜的复位不算；多天的数据用临时目录里写的几行合成ASC
      （日期行同为15:59:06，第k天15:59:06各一帧，最后一天再加120秒的一帧），16:00在第k天是54＋86400k秒。
约束: 每次运行用全新的临时目录；随册数据只读。
"""

import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.results.errors import AnalysisError
from test_time_condition_columns import both_paths
from test_time_condition_runs import ABSOLUTE, VOLUMES, config

LOCAL = '2026-07-03 15:59:'  # 记录日期与分钟，后接秒。
NOTE_CONDITION = (f'x >= 18 and time >= "{LOCAL}13" and elapsed < quantity(0.25, "min") and "15:59:08" <= time_of_day '
                  'and time > "vol3.asc@20"')  # 四种比较各一个，用来核对换算结果的说明。


def days_asc(folder: Path, days: int) -> Path:
    """写一份跨几天的合成ASC：日期行2026-07-03 15:59:06，第k天（k从0数）的15:59:06各一帧，最后一天再加120秒的一帧。

    参数: folder (Path): 临时目录；days (int): 天数。返回: 文件路径。异常: 写文件错误。
    报文与随册分卷相同：通道1的0x100，第0字节16。数据从0秒到(days-1)×86400＋120秒。
    """
    seconds = [day * 86400 for day in range(days)] + [(days - 1) * 86400 + 120]
    lines = ['date Fri Jul 03 03:59:06.000 pm 2026', 'base hex  timestamps absolute', 'internal events logged',
             'Begin TriggerBlock Fri Jul 03 03:59:06.000 pm 2026']
    lines += [f'   {second}.000000 1  100             Rx   d 8 10 00 00 00 00 00 00 00' for second in seconds]
    lines.append('End TriggerBlock')
    path = folder / f'days{days}.asc'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def memory_config(time_source: str) -> dict:
    """两个内存来源：used的信号mode用在条件里，spare的信号other没有任何结果用到。

    参数: time_source (str): 规则的time_source。返回: 配置字典。异常: 无。
    """
    rows = [dict(time=f'{second}s', values=dict(mode=second, other=second)) for second in range(5)]
    sources = [dict(name=name, source_type='memory', time=dict(time_type='relative', unit='s', clock='same'), rows=rows)
               for name in ('used', 'spare')]
    return dict(config_version=4, dataset=dict(name='memory'), sources=sources,
                signals=[dict(name='mode', source='used', field='mode', dtype='int64', unit='1', valid_for='3s'),
                         dict(name='other', source='spare', field='other', dtype='int64', unit='1', valid_for='3s')],
                rules=[dict(name='r', rule_type='condition_duration', condition='mode >= 1 and elapsed >= 2.5', time_source=time_source)])


class TimeConditionExtraTests(unittest.TestCase):
    """B3第5—7项。"""

    def test_unread_time_source_is_reported_before_reading(self):
        """time_source是没有任何结果用到的内存来源：validate报出原因与改法，run在读取前就停下；改成被读取的来源后照常运行。

        依据: B3第5项（不报“没有记录”，说明这个来源没有被读取、怎样改）。参数: 无。返回: None。异常: 断言。
        """
        message = ('r: elapsed is counted from the first record of time_source spare, which is a memory source, but no result of this '
                   'config uses a signal of spare, so it is not read and its first record is not known; use a signal of spare in a '
                   'condition or calculation, or set time_source to a source that is read')
        plan = AnalysisPlan.from_dict(memory_config('spare'))
        report = AnalysisRunner().validate(plan)
        self.assertFalse(report.valid)
        self.assertEqual(report.errors, (message,))
        with TemporaryDirectory() as folder, self.assertRaises(AnalysisError) as caught:
            AnalysisRunner().run(plan, work_dir=Path(folder) / 'work')
        self.assertEqual(str(caught.exception), 'The plan cannot run yet: ' + message)
        self.assertTrue(AnalysisRunner().validate(AnalysisPlan.from_dict(memory_config('used'))).valid)

    def test_move_to_follow_cuts_match_can_convert_ranges(self):
        """file_merge: move_to_follow（后两个分卷各自前移）：切点等于can convert --range对同一写法给出的分析时间，两条路径相同。

        依据: B3第6项。time_of_day "15:59:17"与日期时间"2026-07-03 15:59:17"在这三卷里是同一刻。参数: 无。返回: None。异常: 断言。
        """
        from chronaxis import convert_can_files
        from chronaxis.execution.time_cuts import read_source_clock, rule_time_cuts
        from chronaxis.sources.file_merge_auto import resolve_plan_file_merge
        files = [str(VOLUMES / f'vol{index}.asc') for index in (1, 2, 3)]
        writings = {'a': f'{LOCAL}13', 'b': f'{LOCAL}17', 'c': f'{LOCAL}27.5', 'd': 'vol2.asc@3'}
        with TemporaryDirectory() as folder:
            converted = convert_can_files(files, Path(folder) / 'out', name='cut_{range}_{source}', format='asc',
                                          file_merge='move_to_follow', ranges=[f'{name}={text}~' for name, text in writings.items()])
        expected = {item['name']: item['range_ns'][0] for item in converted.details['ranges']}
        # 确实是各文件平移不一致的情形：后两卷各被前移。
        self.assertTrue(any('move_to_follow: vol2.asc moved by' in note for note in converted.notes))
        condition = ' and '.join(f'time >= "{text}"' for text in writings.values()) + ' and time_of_day >= "15:59:17"'
        content = config(dict(condition='x >= 18 and ' + condition))
        content['sources'][0]['file_merge'] = 'move_to_follow'
        plan = resolve_plan_file_merge(AnalysisPlan.from_dict(content))
        cuts = rule_time_cuts(plan.rules[0].time_comparisons, read_source_clock(plan.sources[0]), '$.rules[0]')
        found = {item.comparison.text: item.next_cut(-1)[0] for item in cuts.by_comparison.values()}
        self.assertEqual({name: found[text] for name, text in writings.items()}, expected)
        self.assertEqual(found['15:59:17'], expected['b'])
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                content['execution'] = dict(backend=backend)
                columns, rows, reasons = both_paths(content)
                self.assertEqual((columns, reasons), (rows, [None]))
                # 活动从最晚的那个切点（"2026-07-03 15:59:27.5"）开始。
                start = columns['event_results'].splitlines()[1].split(',')[2]
                self.assertEqual(int(float(start) * 10**9), expected['c'])

    def test_run_states_the_converted_analysis_times(self):
        """运行清单time_condition_notes与run摘要（文字与--format json）写出每个时间比较换算到的分析时间；absolute时为UTC秒。

        依据: B3第7项；数值见文件说明。参数: 无。返回: None。异常: 断言。
        """
        relative = ['base: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis',
                    'base: elapsed < 15 s -> 15 s on the analysis time axis',
                    'base: time_of_day >= 15:59:08 -> 2 s on the analysis time axis (once within the data)',
                    'base: time > vol3.asc@20 -> 40.000000001 s on the analysis time axis (after the data ends)']
        # absolute、+08:00：15:59:06当地时间是1783065546秒（UTC）。
        absolute = [line.replace('-> 7 s', '-> 1783065553 s').replace('-> 15 s', '-> 1783065561 s').replace('-> 2 s', '-> 1783065548 s')
                    .replace('-> 40.000000001 s', '-> 1783065586.000000001 s') for line in relative]
        for options, expected in ((dict(), relative), (dict(time=ABSOLUTE), absolute)):
            with self.subTest(time='absolute' if options else 'relative'), TemporaryDirectory() as folder:
                with AnalysisRunner().run(AnalysisPlan.from_dict(config(dict(condition=NOTE_CONDITION), **options)),
                                          work_dir=Path(folder) / 'work') as result:
                    self.assertEqual(result.metadata.time_condition_notes, tuple(expected))
                    manifest = result.write(Path(folder) / 'out')
                    self.assertEqual(json.loads(manifest.manifest_path.read_text(encoding='utf-8'))['run']['time_condition_notes'], expected)
        # 命令行摘要：先写实际换算结果，再写“在切点上补查”的说明；文字摘要把它们列在note里。
        from chronaxis.cli import main
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'plan.json'
            path.write_text(json.dumps(config(dict(condition=NOTE_CONDITION))), encoding='utf-8')
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(['run', str(path), '--output', str(Path(folder) / 'json'), '--format', 'json']), 0)
            summary = json.loads(output.getvalue())
            self.assertEqual(summary['time_condition_messages'][:-1], relative)
            self.assertTrue(summary['time_condition_messages'][-1].startswith('Rules with time conditions are checked again'))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(['run', str(path), '--output', str(Path(folder) / 'text')]), 0)
            self.assertTrue(all(line in output.getvalue() for line in relative))


    def test_time_of_day_notes_count_the_times_within_the_data(self):
        """time_of_day的说明：一次、几次、多于四次只写前四个、一次也没有、恒真、恒假，各有固定写法，不出现cut。

        依据: D1验收意见的写法；数值见文件说明。参数: 无。返回: None。异常: 断言。
        """
        def notes(condition: str, files: tuple | None = None) -> tuple:
            """跑一次，返回运行清单里的time_condition_notes。参数: condition (str)：规则条件；files (tuple | None)：输入文件。返回: tuple。异常: 运行错误。"""
            with TemporaryDirectory() as folder, AnalysisRunner().run(AnalysisPlan.from_dict(config(dict(condition=condition), files=files)),
                                                                     work_dir=Path(folder) / 'work') as result:
                return result.metadata.time_condition_notes
        # 随册三卷（15:59:06至15:59:34）：15:59:08出现一次；15:58不在数据里；00:00起恒真；00:00以前恒假。
        self.assertEqual(notes('x >= 18 and "15:59:08" <= time_of_day and time_of_day >= "15:58" '
                               'and (time_of_day >= "00:00" or time_of_day < "00:00")'),
                         ('base: time_of_day >= 15:59:08 -> 2 s on the analysis time axis (once within the data)',
                          'base: time_of_day >= 15:58 -> does not occur within the data',
                          'base: time_of_day >= 00:00 -> true all day, so it limits nothing',
                          'base: time_of_day < 00:00 -> never true'))
        with TemporaryDirectory() as folder:
            three, six = days_asc(Path(folder), 3), days_asc(Path(folder), 6)
            # 三天：16:00出现三次；< 16:00写的也是每天16:00那一刻（午夜的复位不算）。
            self.assertEqual(notes('x >= 16 and time_of_day >= "16:00" and time_of_day < "16:00"', (three,)),
                             ('base: time_of_day >= 16:00 -> 54 s, 86454 s, 172854 s on the analysis time axis (3 times within the data)',
                              'base: time_of_day < 16:00 -> 54 s, 86454 s, 172854 s on the analysis time axis (3 times within the data)'))
            # 六天：出现六次，只写前四个。
            self.assertEqual(notes('x >= 16 and time_of_day >= "16:00"', (six,)),
                             ('base: time_of_day >= 16:00 -> 54 s, 86454 s, 172854 s, 259254 s on the analysis time axis '
                              '(the first 4 times within the data)',))

if __name__ == '__main__':
    unittest.main()
