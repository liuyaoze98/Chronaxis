"""报告里曲线的取数（execution/curve_capture.py）：留下的取值对不对，开着它会不会影响结果。

2026-12-28 | [school] liuyaoze。HTML-REPORT-01/E2，方案见Docs/Plans/HTML-REPORT-01.md第七节。
真值依据: 同一份计划另写整个会话的信号CSV（signal_csv，不重采样）是已经验收过的输出，逐条核对时刻、是否有效与取值；
    手算的一小段报文另核对同一时刻的重复报文、无效取值与文件里的字节；从文件里取一段时，与在内存里的整列上二分查找的结果对照。
要核对的情况: 整批处理与逐组处理（一个与两个读取进程、几种文件接法、取值是小数、整数、布尔与文字的信号）；信号表、测量信号文件、写在配置里的数据；
    只为曲线多读的信号不改变结果，也不改变走哪条路；内存与暂存额度不够、写文件出错时分析照常完成；不需要曲线时不加载这个模块；出错时临时文件夹也清理。
"""
from copy import deepcopy
import csv
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import test_p5_session_integrals as session_integrals
from mdf_signal_case import Item, Track, mdf4_file
from published_paths import export_root

from chronaxis import AnalysisPlan, AnalysisRunner
from chronaxis.core.binding import SignalDefinition
from chronaxis.core.models import SignalDType
from chronaxis.execution import column_session, curve_capture, record_source_cursor
from chronaxis.execution.curve_capture import CURVE_RECORD, CurveCapture
from chronaxis.results.budget import ResourceBudget
from chronaxis.results.errors import AnalysisError, BudgetExceededError, ResultClosedError

SECOND = 10 ** 9
STATES = [[0, 'off'], [1, 'ready'], [2, 'drive']]
DBC = '''VERSION ""
NS_ :
BS_:
BU_: Node
BO_ 256 PowerFrame: 2 Node
 SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node
 SG_ Current : 8|8@1+ (1,0) [0|255] "A" Node
BO_ 512 StatusFrame: 3 Node
 SG_ Mode : 0|8@1+ (1,0) [0|255] "" Node
 SG_ Count : 8|8@1+ (1,0) [0|255] "" Node
 SG_ Flag : 16|8@1+ (1,0) [0|1] "" Node
'''
NAMES = ('voltage', 'current', 'mode', 'count', 'flag')


def frames(count: int, *, start: float = 0.0) -> tuple:
    """一段报文：每10毫秒一帧电压电流，隔几帧一帧状态；夹着同一时刻的重复报文、超出有效范围的电流和取值表里没有的状态。

    参数: count (int): 电压电流的帧数；start (float): 第一帧的秒数。返回: (秒, 报文ID, 数据)的tuple，时间不降。异常: 无。
    """
    rows = []
    for index in range(count):
        second = round(start + 0.01 * index, 6)
        current = index * 13 % 200
        rows.append((second, 256, bytes((40 + index % 50, current))))
        if index % 37 == 5:
            rows.append((second, 256, bytes((40 + index % 50, (current + 9) % 256))))
        if index % 7 == 3:
            rows.append((round(second + 0.004, 6), 512, bytes((index // 60 % 4, index % 251, index // 90 % 2))))
    return tuple(rows)


def signal(name: str, dtype: SignalDType = SignalDType.FLOAT64, choices: tuple = ()) -> SignalDefinition:
    """一个信号定义，只有取数用得到的几项有意义。

    参数: name (str): 名称；dtype (SignalDType): 类型；choices (tuple): 取值表。返回: SignalDefinition。异常: 无。
    """
    return SignalDefinition(name=name, source='s', field=name, dtype=dtype, unit='1', valid_for_ns=SECOND, choices=choices)


class CurveCaptureTests(unittest.TestCase):
    """留下数据的对象本身：文件内容、分多次写出、按时间取一段、额度不够与写不出。"""

    def setUp(self) -> None:
        """借用连续积分测试的临时文件夹。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def make(self, folder: str, *names: str, budget: 'ResourceBudget | None' = None, **options: object) -> CurveCapture:
        """新建一个取数对象。

        参数: folder (str): 文件夹名；names (str): 信号名，都是小数；budget (ResourceBudget | None): 额度，默认1 GiB；options (object): 其余参数。
        返回: CurveCapture。异常: 原错误。
        """
        return CurveCapture(budget or ResourceBudget(), self.h.root / folder, tuple(signal(name) for name in names or ('a', 'b')), **options)

    def test_file_bytes(self) -> None:
        """手算的字节：每次取值17个字节，依次是时刻、取值、是否有效；整数、布尔与状态码转成小数。关闭后额度里只剩暂存，删掉后都还清。

        参数: 无。返回: None。异常: 断言失败。
        """
        capture = self.make('one', 'a', 'b', 'c')
        capture.observe_columns([('a', np.array([1, 2]), np.array([True, False]), np.array([3, 4])), ('b', np.array([5]), np.array([1], np.uint8), np.array([True]))])
        capture.close()
        capture.close()
        self.assertEqual((self.h.root / 'one' / '00000.bin').read_bytes(), struct.pack('<qdB', 1, 3.0, 1) + struct.pack('<qdB', 2, 4.0, 0))
        self.assertEqual((self.h.root / 'one' / '00001.bin').read_bytes(), struct.pack('<qdB', 5, 1.0, 1))
        self.assertFalse((self.h.root / 'one' / '00002.bin').exists())
        self.assertEqual([capture.count(name) for name in capture.names], [2, 1, 0])
        budget = capture._budget
        self.assertEqual((budget.spare_ram_bytes, budget.spare_spool_bytes, budget.ram_bytes, budget.spool_bytes, budget.peak_ram_bytes), (0, 51, 0, 0, 0))
        with capture.reader() as reader:
            self.assertEqual(reader.between('c', 0, 9).tolist(), [])
            self.assertEqual(reader.between('a', 2, 9).tolist(), [(2, 4.0, 0)])
        capture.discard()
        self.assertEqual((budget.spare_spool_bytes, list((self.h.root / 'one').iterdir()), capture.usable, capture.problem), (0, [], False, None))
        for call in (capture.reader, lambda: capture.observe_columns([])):
            with self.assertRaises(ResultClosedError):
                call()

    def test_pieces_and_lookup(self) -> None:
        """缓冲小、分多次写出时，文件与一次写出的相同；按时间取一段，与在整列上二分查找的结果相同，端点上的取值与开始之前的最后一次都在内。

        参数: 无。返回: None。异常: 断言失败。
        """
        random = np.random.default_rng(3)
        times = np.sort(random.integers(0, 9000, 5000))
        rows = np.empty(5000, CURVE_RECORD)
        rows['time_ns'], rows['value'], rows['valid'] = times, random.random(5000), random.integers(0, 2, 5000)
        cuts = np.sort(random.integers(0, 5000, 40))
        for name, options in (('big', {}), ('small', dict(buffer_bytes=17 * 100)), ('tiny', dict(buffer_bytes=17 * 7)), ('odd', dict(buffer_bytes=17 * 1500))):
            with self.subTest(name):
                capture = self.make(name, 'a', **options)
                for start, stop in zip([0, *cuts], [*cuts, 5000]):
                    part = rows[start:stop]
                    capture.observe_columns([('a', part['time_ns'], part['valid'], part['value'])])
                capture.close()
                self.assertEqual((self.h.root / name / '00000.bin').read_bytes(), rows.tobytes())
                with capture.reader() as reader:
                    self.assertEqual(np.concatenate(list(reader.chunks('a', 999))).tobytes(), rows.tobytes())
                    for start, end in [(-5, -1), (-5, 0), (0, 0), (8999, 9999), (-5, 9999), *np.sort(random.integers(-10, 9010, (60, 2)), axis=1).tolist()]:
                        low = max(int(np.searchsorted(times, start, 'right')) - 1, 0)
                        self.assertEqual(reader.between('a', start, end).tobytes(), rows[low:np.searchsorted(times, end, 'right')].tobytes(), (start, end))

    def test_groups(self) -> None:
        """逐组交来的与整列交来的写成同样的文件；状态文字变成序号，无效的一次取值写0；不要画的信号略过。

        参数: 无。返回: None。异常: 断言失败。
        """
        definitions = (signal('a'), signal('m', SignalDType.ENUM, ((4, 'off'), (5, 'on'), (6, 'off'))), signal('f', SignalDType.BOOL))
        capture = CurveCapture(ResourceBudget(), self.h.root / 'groups', definitions)
        self.assertEqual(capture.labels, dict(a=(), m=('off', 'on'), f=('false', 'true')))
        sample = lambda name, valid, value: SimpleNamespace(name=name, value=SimpleNamespace(valid=valid, value=value))
        for index in range(3000):
            capture.observe_group(index, [sample('a', index % 3 != 0, None if index % 3 == 0 else index), sample('m', True, ('off', 'on')[index % 2]), sample('x', True, 1), sample('f', True, index % 5 == 0)])
        capture.close()
        with capture.reader() as reader:
            found = {name: np.concatenate(list(reader.chunks(name))) for name in capture.names}
        self.assertEqual(found['a'].tolist(), [(index, 0.0 if index % 3 == 0 else float(index), int(index % 3 != 0)) for index in range(3000)])
        self.assertEqual(found['m']['value'].tolist(), [index % 2 for index in range(3000)])
        self.assertEqual(found['f']['value'].tolist(), [float(index % 5 == 0) for index in range(3000)])

    def test_limits(self) -> None:
        """额度不够时不报错：曲线放弃、记下原因、删掉文件、交还额度；分析要用额度时，曲线自动让出，分析拿到的与没有曲线时一样多。

        参数: 无。返回: None。异常: 断言失败。
        """
        block = [('a', np.arange(200), np.ones(200, bool), np.zeros(200))]
        with self.assertRaises(ValueError):
            self.make('none', buffer_bytes=16)
        # 内存：连登记都放不下；放得下登记、放不下缓冲。
        for limit in (10_000, 30_000):
            capture = self.make(f'ram{limit}', budget=ResourceBudget(limit))
            capture.observe_columns(block)
            self.assertIn('memory budget (execution.memory_budget_bytes)', capture.problem)
            capture.close()
            self.assertEqual((capture._budget.spare_ram_bytes, capture.usable), (0, False))
        # 暂存额度：第一块写得下，第二块写不下，写好的也删掉。
        budget = ResourceBudget(spool_quota_bytes=3000)
        capture = self.make('disk', budget=budget, buffer_bytes=1700)
        capture.observe_columns(block)
        self.assertIn('disk budget (execution.spool_quota_bytes)', capture.problem)
        self.assertEqual((budget.spare_ram_bytes, budget.spare_spool_bytes, list((self.h.root / 'disk').iterdir())), (0, 0, []))
        # 分析要用：内存、暂存各一次。让出以后分析能用满限额，再多才报错。
        for kind, limit, used in (('ram', 100_000, 99_000), ('spool', 5000, 4900)):
            budget = ResourceBudget(100_000, 5000)
            capture = self.make('yield_' + kind, budget=budget, buffer_bytes=1700)
            capture.observe_columns(block)
            self.assertTrue(capture.usable and budget.spare_ram_bytes and budget.spare_spool_bytes)
            getattr(budget, 'reserve_' + kind)(used)
            self.assertFalse(capture.usable)
            self.assertEqual((getattr(budget, kind + '_bytes'), budget.spare_ram_bytes, budget.spare_spool_bytes, list((self.h.root / ('yield_' + kind)).iterdir())), (used, 0, 0, []))
            with self.assertRaises(BudgetExceededError):
                getattr(budget, 'reserve_' + kind)(limit - used + 1)
        with self.assertRaises(ValueError):
            budget.return_spare(ram=1)
        with self.assertRaises(ValueError):
            budget.attach_spare(capture)

    def test_write_errors(self) -> None:
        """文件夹建不成、文件写不进、没写全：都记下原因、放弃曲线，不报错。

        参数: 无。返回: None。异常: 断言失败。
        """
        block = [('a', np.arange(200), np.ones(200, bool), np.zeros(200))]
        (self.h.root / 'taken').mkdir()
        self.assertIn('could not be written to the temporary folder: ', self.make('taken').problem)

        class Short:
            """写不全的文件。"""

            closed, raw = False, None

            def write(self, data: object) -> int:
                """少写一个字节。参数: data (object): 数据。返回: 写进的字节数。异常: 无。"""
                return len(data) - 1

            def close(self) -> None:
                """关闭。参数: 无。返回: None。异常: 无。"""
                self.closed = True
        for name, opened, text in (('full', OSError(28, 'No space left on device'), 'No space left on device'), ('short', [Short()], 'did not take all of it')):
            capture = self.make(name, buffer_bytes=1700)
            with patch.object(Path, 'open', side_effect=opened):
                capture.observe_columns(block)
            self.assertIn(text, capture.problem)
            capture.close()
            self.assertEqual((capture._budget.spare_ram_bytes, capture._budget.spare_spool_bytes), (0, 0))


class CurveRunTests(unittest.TestCase):
    """经过真实的分析运行：留下的取值与信号CSV相同，结果文件不变。"""

    def setUp(self) -> None:
        """借用连续积分测试的临时文件夹与写文件的函数，换成本测试的DBC。参数: 无。返回: None。异常: 夹具建立失败。"""
        self.h = session_integrals.P5SessionIntegralTests('test_actual_zoh_asc_blf_and_mixed_files')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        self.h.dbc.write_text(DBC, encoding='utf-8')
        self.serial, self.reasons, self.events, self.facts, self.identity = 0, [], {}, None, None

    def config(self, files: list, *, processes: int = 1, merge: str = 'merge_by_time', **changes: object) -> dict:
        """一份走整批处理的配置：两条规则用到四个信号，第五个信号只有一个计算项用到。

        参数: files (list): 输入文件；processes (int): 读取进程上限；merge (str): 文件接法；changes (object): 换掉的顶层字段。
        返回: 配置dict。异常: 无。
        """
        extra = dict(voltage=dict(dtype='float64'), current=dict(dtype='float64', valid_range=[0, 180]), mode=dict(dtype='enum', choices=STATES), count=dict(dtype='int64'),
                     flag=dict(dtype='bool', choices=[[0, False], [1, True]]))
        rule = dict(rule_type='condition_duration', minimum_duration='0s')
        return dict(config_version=4, dataset=dict(name='set'),
            sources=[dict(name='bus', paths=deepcopy(files), file_merge=merge, dbc_by_channel={'1': str(self.h.dbc)})],
            signals=[dict(name=name, source='bus', valid_for='1s', same_time_policy='last_by_sequence',
                          field=dict(frame_id='0x100' if name in ('voltage', 'current') else '0x200', signal=name.title()), **extra[name]) for name in NAMES],
            rules=[dict(rule, name='high', condition='current > 100 and voltage > 90'), dict(rule, name='driving', condition="mode == 'drive' and flag")],
            calculations=[dict(name='mean_current', operation='sample_mean', expr='current'), dict(name='most', operation='sample_maximum', expr='count', unit='unknown')],
            execution=dict(process_count=processes)) | changes

    def run_plan(self, raw: dict, curves: bool = True, extra: tuple = ()) -> tuple:
        """运行并发布一次，在结果关闭之前读回留下的取值。

        参数: raw (dict): 配置；curves (bool): 画不画曲线；extra (tuple): 规则没用到、另外要画的信号名。
        返回: (发布的结果OutputManifest, 信号名到CURVE_RECORD数组的dict)；没有留下的信号不在里面。异常: 断言失败，或原错误。
        """
        self.serial += 1
        work = self.h.root / f'work_{self.serial}'
        original = column_session.column_session_reason

        def noted(session: object) -> str | None:
            """记下走哪条路径。参数: session (object): 会话。返回: 原返回值。异常: 无。"""
            self.reasons.append((session._curves is not None, original(session)))
            return self.reasons[-1][1]
        plan = AnalysisPlan.from_dict(deepcopy(raw) | dict(outputs=deepcopy(raw.get('outputs', {})) | dict(html_report=dict(curves=curves, extra_signals=list(extra)))))
        with patch.object(column_session, 'column_session_reason', noted), AnalysisRunner().run(plan, work_dir=work) as result:
            made = result.write(self.h.root / f'out_{self.serial}')
            self.facts, kept, budget, self.identity = result._report_facts, {}, result.spool.budget, result.metadata.plan_hash
            capture = None if self.facts.curves is None else self.facts.curves.capture
            if capture is not None and capture.usable:
                with capture.reader() as reader:
                    kept = {name: np.concatenate(list(reader.chunks(name))) for name in capture.names if capture.count(name)}
            self.events = {row.rule_id: row for row in result.iter_events()} if raw.get('rules') else {}
        self.assertEqual((budget.ram_bytes, budget.spare_ram_bytes, budget.spare_spool_bytes), (0, 0, 0))
        self.assertFalse(work.exists())
        self.assertEqual(list(made.output_dir.rglob('*.bin')), [])
        return made, kept

    def exported(self, raw: dict) -> dict:
        """同一份计划另写整个会话的信号CSV，读回每个信号的各次取值。

        参数: raw (dict): 配置。返回: 信号名到[(时刻纳秒, 是否有效, 取值的文字), ...]的dict。异常: 断言失败，或原错误。
        """
        names = [item['name'] for item in raw['signals']]
        made, _ = self.run_plan(raw | dict(outputs=dict(tables='jsonl', signal_csv=dict(signals=names))), False)
        path, = export_root(made).rglob('original.csv')
        rows = {name: [] for name in names}
        with path.open(encoding='utf-8-sig', newline='') as file:
            for row in csv.DictReader(file):
                rows[row['signal']].append((int(row['time_ns']), row['value'] != '', row['value']))
        return rows

    def assert_same_values(self, kept: dict, rows: dict, names: tuple = NAMES) -> None:
        """留下的每个信号与信号CSV逐条相同。

        参数: kept (dict): run_plan读回的各信号；rows (dict): exported的结果；names (tuple): 应当留下的信号。返回: None。异常: 断言失败。
        """
        labels = [label for _, label in STATES]
        self.assertEqual(set(kept), set(names))
        for name, records in kept.items():
            # 状态留的是文字在取值表里的序号；整数、布尔在CSV里各有自己的写法。
            write = {'mode': lambda value: labels[int(value)], 'count': lambda value: str(int(value)),
                     'flag': lambda value: str(bool(value)).lower()}.get(name, lambda value: repr(float(value)))
            found = [(int(time), bool(valid), write(value) if valid else '') for time, value, valid in records.tolist()]
            wanted = [(time, valid, value.lower() if name == 'flag' else value) for time, valid, value in rows[name]]
            self.assertGreater(len(found), 0, name)
            # 几千条的列表不直接比：对不上时逐行算差异要很久，这里只报第一处不同。
            self.assertEqual(len(found), len(wanted), name)
            self.assertIsNone(next(((name, one, other) for one, other in zip(found, wanted) if one != other), None))
            self.assertTrue((np.diff(records['time_ns']) >= 0).all(), name)

    def published(self, made: object) -> dict:
        """HTML报告以外发布的各文件的字节，去掉每次运行本来就不同的编号与时刻；运行清单里去掉报告那一项。

        参数: made (object): 发布结果。返回: 去掉时间后缀的文件名到内容的dict。异常: 读取错误。
        """
        files = {}
        for path in made.output_files + (made.manifest_path,):
            text = path.read_bytes().decode('utf-8-sig')
            if path == made.manifest_path:
                record = json.loads(text)
                record['outputs'] = [item for item in record['outputs'] if not item['name'].startswith('run_report')]
                text = json.dumps(record)
            text = re.sub(r'_\d{8}_\d{6}_\d{6}', '', text.replace(made.run_id, 'RUN'))
            files[re.sub(r'_\d{8}_\d{6}_\d{6}', '', path.name)] = re.sub(r'\d{4}-\d\d-\d\dT[\d:.]+\+00:00', 'TIME', text)
        return files

    def compare(self, raw: dict, extra: tuple = ()) -> dict:
        """画曲线与不画曲线各跑一次：走的路、计划身份、报告以外的全部文件都相同。

        参数: raw (dict): 配置；extra (tuple): 规则没用到、另外要画的信号名。返回: 画曲线那次留下的取值。异常: 断言失败，或原错误。
        """
        self.reasons.clear()
        plain, none = self.run_plan(raw, False)
        identity = self.identity
        made, kept = self.run_plan(raw, True, extra)
        self.assertEqual((none, self.identity), ({}, identity))
        self.assertEqual([item[1] for item in self.reasons[:1]], [item[1] for item in self.reasons[1:]])
        self.assertEqual(self.published(made), self.published(plain))
        return kept

    def test_values_and_results(self) -> None:
        """一个与两个读取进程、几种文件接法、BLF与ASC：留下的取值与信号CSV逐条相同，结果表与运行清单不变；换成逐组处理也一样。

        参数: 无。返回: None。异常: 断言失败。
        """
        first, second = frames(900), frames(700, start=8.5)
        # merge_by_time用两份时间交错的文件，strict_validation与move_to_follow用一前一后的两份；最后一种把后一个文件整体后移。
        overlap = [self.h.source_file('blf', first, name='a'), self.h.source_file('blf', second, name='b')]
        follow = [overlap[0], self.h.source_file('blf', frames(700, start=9.0), name='c')]
        text = [self.h.source_file('asc', first, name='d')]
        cases = [(overlap[:1], 'merge_by_time', 1), (overlap, 'merge_by_time', 1), (overlap, 'merge_by_time', 2), (follow, 'strict_validation', 1),
                 (follow, 'strict_validation', 2), (text, 'merge_by_time', 1), (overlap, 'move_to_follow', 1), (overlap, 'move_to_follow', 2)]
        for files, merge, processes in cases:
            with self.subTest(files=len(files), merge=merge, processes=processes):
                raw = self.config(files, processes=processes, merge=merge)
                rows = self.exported(raw)
                self.assert_same_values(self.compare(raw, ('count',)), rows)
                self.assertEqual(self.reasons, [(False, None), (True, None)])
                with patch.object(column_session, 'COLUMN_SESSION', False), patch.object(record_source_cursor, 'COLUMN_BLOCKS', False):
                    self.assert_same_values(self.compare(raw, ('count',)), rows)
                self.assertEqual(self.reasons, [(False, 'switch_off'), (True, 'switch_off')])

    def test_added_signals(self) -> None:
        """只为曲线多读的信号：分析完全不知道它，结果、事件的先后、走的路都不变，取值与信号CSV相同；它有同刻冲突、要按DBC周期补有效期时也一样。

        参数: 无。返回: None。异常: 断言失败。
        """
        files = [self.h.source_file('blf', frames(900), name='a'), self.h.source_file('blf', frames(700, start=9.0), name='b')]
        for processes in (1, 2):
            raw = self.config(files, processes=processes, merge='strict_validation')
            rows = self.exported(raw)
            # 只剩一条用状态报文的规则；电压电流所在的整个报文、计数都没有别的用处。同一时刻的两帧电流不同，默认的同刻规则会报错。
            raw['rules'], raw['calculations'] = raw['rules'][1:], []
            del raw['signals'][1]['same_time_policy']
            for forced in (False, True):
                with self.subTest(processes=processes, forced=forced), patch.object(column_session, 'COLUMN_SESSION', not forced):
                    kept = self.compare(raw, ('current', 'count'))
                    self.assert_same_values(kept, rows, ('mode', 'flag', 'current', 'count'))
                    self.assertEqual((self.facts.curves.capture.names, self.facts.curves.capture.added), (('current', 'mode', 'count', 'flag'), {'current', 'count'}))
                    self.assertEqual(self.reasons[1], (True, 'switch_off' if forced else None))

    def test_hand_computed(self) -> None:
        """手算：同一时刻的两帧都留下，后一帧在后，与last_by_sequence取用的一帧相同；超出有效范围的一次记为无效；事件的起止就在同一条时间轴上。

        参数: 无。返回: None。异常: 断言失败。
        """
        rows = ((0.0, 256, bytes((50, 10))), (0.5, 256, bytes((50, 20))), (0.5, 256, bytes((50, 150))), (1.0, 256, bytes((50, 200))), (1.5, 256, bytes((50, 30))),
                (1.5, 512, bytes((2, 7, 1))), (2.0, 512, bytes((3, 8, 0))))
        _, kept = self.run_plan(self.config([self.h.source_file('blf', rows)]), True, ('count',))
        self.assertEqual([(time, valid) for time, _, valid in kept['current'].tolist()], [(0, 1), (SECOND // 2, 1), (SECOND // 2, 1), (SECOND, 0), (3 * SECOND // 2, 1)])
        self.assertEqual(kept['current']['value'][[0, 1, 2, 4]].tolist(), [10.0, 20.0, 150.0, 30.0])
        # 状态：2是drive，在取值表里的序号也是2；3不在取值表里，是无效的一次。
        self.assertEqual([(time, valid) for time, _, valid in kept['mode'].tolist()], [(3 * SECOND // 2, 1), (2 * SECOND, 0)])
        self.assertEqual((kept['mode']['value'][0], kept['flag']['value'].tolist(), kept['count']['value'].tolist()), (2.0, [1.0, 0.0], [7.0, 8.0]))
        # 电流从0.5秒的后一帧起大于100，到1秒那一次无效为止；事件的起止直接拿来在时刻列里二分查找。
        high = self.events['high']
        self.assertEqual((high.start_ns, high.end_ns), (SECOND // 2, SECOND))
        self.assertEqual(np.searchsorted(kept['current']['time_ns'], [high.start_ns, high.end_ns]).tolist(), [1, 3])

    def test_with_exports(self) -> None:
        """计划本身另写信号CSV或MF4时，两边各得各的：导出的文件不变，留下的取值也对。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(500))])
        rows = self.exported(raw)
        for outputs in (dict(signal_csv=dict(signals=['current', 'mode'])), dict(signal_mf4=dict(signals=['voltage'])),
                        dict(signal_csv=dict(signals=['count']), signal_mf4=dict(signals=['count', 'flag']))):
            with self.subTest(outputs=sorted(outputs)):
                self.reasons.clear()
                # MF4文件里记着写出时刻：两次都固定成同一个，其余字节才能直接比。
                with patch('chronaxis.results.mf4_writer.time.time_ns', return_value=1_800_000_000 * SECOND):
                    made, kept = self.run_plan(raw | dict(outputs=outputs), True, ('count',))
                    plain, _ = self.run_plan(raw | dict(outputs=outputs), False)
                self.assertEqual(self.reasons, [(True, None), (False, None)])
                self.assert_same_values(kept, rows)
                ours, theirs = ([path for path in item.output_dir.rglob('*') if path.suffix in ('.csv', '.mf4') and 'results' not in path.name] for item in (made, plain))
                self.assertEqual(len(ours), len(outputs))
                self.assertEqual([path.read_bytes() for path in sorted(ours)], [path.read_bytes() for path in sorted(theirs)])

    def test_other_sources(self) -> None:
        """信号表、测量信号文件、写在配置里的数据：两条路都能留下取值，只为曲线多读的信号不改变数据的时间范围（测量文件里它的时间轴更长、写在配置里的它来得更早）。

        参数: 无。返回: None。异常: 断言失败。
        """
        table = self.h.root / 'table.csv'
        table.write_text('time,current,other\n' + ''.join(f'{index / 10},{index % 200},{index}\n' for index in range(300)), encoding='utf-8')
        measured = self.h.root / 'm.mf4'
        measured.write_bytes(mdf4_file([Track('fast', [index * SECOND // 10 for index in range(300)], [Item('current', 'u2', [index % 200 for index in range(300)], 'A')]),
                                        Track('slow', [index * SECOND // 10 for index in range(400)], [Item('other', 'u2', list(range(400)), 'V')])]))
        rows = [dict(time='-1s', values=dict(other=5.0)), *(dict(time=f'{index * 100}ms', values=dict(current=float(index % 200)) | (dict(other=float(index)) if index % 2 else {})) for index in range(300))]
        sources = dict(table=dict(source_type='signal_csv', path=str(table), time_column='time', time=dict(unit='s')), measured=dict(source_type='signal_mdf', path=str(measured)),
                       memory=dict(source_type='memory', rows=rows))
        for label, source in sources.items():
            raw = dict(config_version=4, dataset=dict(name='s'), sources=[dict(source, name='t')],
                       signals=[dict(name=name, source='t', field=name, dtype='float64', unit=unit, valid_for='1s') for name, unit in (('current', 'A'), ('other', 'V'))],
                       rules=[dict(name='high', rule_type='condition_duration', condition='current >= 150', minimum_duration='0s')],
                       calculations=[dict(name='mean', operation='time_weighted_mean', expr='current')])
            exported = self.exported(raw)
            for forced in (False, True):
                with self.subTest(label, forced=forced), patch.object(column_session, 'COLUMN_SESSION', not forced):
                    kept = self.compare(raw, ('other',))
                    self.assertEqual(self.reasons, [(False, 'switch_off' if forced else None), (True, 'switch_off' if forced else None)])
                    self.assertIsNone(self.facts.curves.capture.problem)
                    self.assertEqual({name: [(int(time), bool(valid), repr(float(value))) for time, value, valid in rows.tolist()] for name, rows in kept.items()}, exported)
                    self.assertEqual(self.facts.span, (0, 299 * SECOND // 10))

    def test_group_only_plans(self) -> None:
        """本来就逐组处理的计划（两个来源、写在处理后的信号上的条件）：照样留下取值；处理后的信号换成它处理的原始信号。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(400))])
        rows = self.exported(raw)
        two = deepcopy(raw)
        two['sources'][0]['file_merge'] = 'strict_validation'
        two['sources'].append(dict(two['sources'][0], name='other'))
        for item in two['signals'][2:]:
            item['source'] = 'other'
        two['calculations'] = two['calculations'][:1]
        smooth = raw | dict(transforms=[dict(name='smooth', operation='rolling_time_mean', expr='current', window='100ms', step='50ms')],
                            rules=[dict(name='high', rule_type='condition_duration', condition='smooth > 100', minimum_duration='0s')], calculations=[])
        for label, plan, reason, extra, names in (('sources', two, 'sources', ('count',), NAMES), ('transforms', smooth, 'transforms', ('voltage', 'mode'), ('current', 'voltage', 'mode'))):
            with self.subTest(label):
                kept = self.compare(plan, extra)
                self.assertEqual(self.reasons, [(False, reason), (True, reason)])
                self.assert_same_values(kept, rows, names)

    def test_not_drawn(self) -> None:
        """画不了的额外信号各说明一句：所在来源没有信号要读、只当时钟用、开着逐条追溯；没有规则时整个不留。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(200))])
        raw['rules'], raw['calculations'] = raw['rules'][:1], []
        two = deepcopy(raw)
        two['sources'][0]['file_merge'] = 'strict_validation'
        two['sources'].append(dict(two['sources'][0], name='idle'))
        two['signals'][3]['source'] = 'idle'
        clock = deepcopy(raw)
        clock['calculations'] = [dict(name='area', operation='integral', expr='current', unit='A*s', interval=dict(mode='fixed', value='10ms', driver='count'))]
        traced = raw | dict(diagnostics=dict(trace=True), outputs=dict(tables='jsonl'))
        for label, plan, text in (('idle', two, 'the analysis reads no signals from its source idle'), ('clock', clock, 'the analysis uses only its update times'), ('traced', traced, 'while detailed trace')):
            with self.subTest(label):
                kept = self.compare(plan, ('count',))
                self.assertEqual(set(kept), {'current', 'voltage'})
                note, = self.facts.curve_notes
                self.assertTrue(note.startswith('count is not drawn: ') and text in note, note)
        self.assertEqual(self.compare(raw | dict(rules=[], calculations=[dict(name='mean', operation='sample_mean', expr='current')]), ('count',)), {})
        self.assertEqual((self.facts.curves, self.facts.curve_notes), (None, ()))

    def test_tight_budgets(self) -> None:
        """内存或暂存额度不够留曲线：分析照常完成，结果与不画曲线时相同，原因写明；不画曲线也不够用时，仍按原来的错误结束。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(900))])
        for execution, word in ((dict(spool_quota_bytes=140_000), 'disk'), (dict(memory_budget_bytes=70_000_000), 'memory')):
            with self.subTest(word), patch.object(curve_capture, 'BUFFER_BYTES', 1 << 26), patch.object(curve_capture, 'TOTAL_BYTES', 1 << 28 if word == 'memory' else 1 << 25):
                self.assertEqual(self.compare(raw | dict(execution=dict(execution, process_count=1))), {})
                self.assertIn(word + ' budget', self.facts.curves.capture.problem)
        with self.assertRaisesRegex(AnalysisError, 'memory_budget_bytes'):
            self.run_plan(raw | dict(execution=dict(memory_budget_bytes=1_000_000)))

    def test_plan_identity(self) -> None:
        """写不写报告、报告怎样写都不改变计划身份；别的输出选项照旧改变它。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(20))])
        identity = lambda **outputs: AnalysisPlan.from_dict(deepcopy(raw) | (dict(outputs=outputs) if outputs else {})).identity
        self.assertEqual({identity(), identity(html_report=True), identity(html_report=False)}, {identity()})
        self.assertEqual(identity(tables='jsonl', html_report=False), identity(tables='jsonl'))
        self.assertNotEqual(identity(tables='jsonl'), identity())

    def test_failed_run_is_cleaned(self) -> None:
        """读到一半出错：按原来的报错结束，本次的临时文件夹连同留下的取值一起删除。

        参数: 无。返回: None。异常: 断言失败。
        """
        raw = self.config([self.h.source_file('blf', frames(900)), self.h.source_file('blf', frames(300, start=2.0), name='b')], merge='strict_validation')
        with self.assertRaises(AnalysisError):
            self.run_plan(raw)
        self.assertFalse((self.h.root / f'work_{self.serial}').exists())

    def test_command(self) -> None:
        """真实的chronaxis run命令：默认就留曲线的数据；--no-report时不加载这个模块，结果表相同。

        参数: 无。返回: None。异常: 断言失败。
        """
        plan = self.h.root / 'plan.json'
        plan.write_text(json.dumps(self.config([self.h.source_file('blf', frames(300))])), encoding='utf-8')
        # 命令入口在同一个进程里运行，结束后把有没有导入这个模块写到标准输出的最后一行。
        script = ('import sys; from chronaxis.cli import main; code = main(sys.argv[1:]); '
                  'print("chronaxis.execution.curve_capture" in sys.modules); sys.exit(code)')
        seen = {}
        for name, options in (('off', ['--no-report']), ('on', [])):
            done = subprocess.run([sys.executable, '-c', script, 'run', str(plan), '--output', str(self.h.root / name), *options], env=os.environ | dict(PYTHONUTF8='1'), capture_output=True,
                                  text=True, encoding='utf-8', timeout=120)
            self.assertEqual((done.returncode, done.stderr), (0, ''), done.stderr)
            seen[name] = (done.stdout.splitlines()[-1], {re.sub(r'_\d{8}_\d{6}_\d{6}', '', path.name): path.read_bytes() for path in (self.h.root / name).iterdir() if path.suffix == '.csv'})
        self.assertEqual((seen['off'][0], seen['on'][0]), ('False', 'True'))
        self.assertEqual(seen['on'][1], seen['off'][1])
        self.assertEqual(sorted(seen['on'][1]), ['event_results.csv', 'session_results.csv'])


if __name__ == '__main__':
    unittest.main()
