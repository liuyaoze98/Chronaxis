"""PERF-COL-01/D1：整数、枚举、布尔信号与整列子集之外的表达式按列驱动，结果与原逐组循环完全相同。

做法与test_column_rules相同：同一份配置在同一份代码上各跑一次（按列驱动与原逐组循环），比较完整事件行、
完整计算行、运行概况、交给检测器的条件点和写入事件历史的点。输入在两报文合成DBC之外增加一种状态报文：
Mode（3位，带取值表，代码4—7没有标签）、Ready与Fault（各1位）、Count（有符号8位）、Steps（无符号8位），
分别声明为enum、bool、bool、int64、uint64。另有两组直接检查：
1. “整列子集加原样求值子树”的表达式程序，对两种后端各自的逐点求值核，在随机输入上逐行相同
   （有效性、无效原因、取值及其类型；输入含各种无效原因与整数端点）；
2. 整数、枚举、布尔信号的整列归一化，对逐条归组所用的逐值归一化，逐值相同。
不做性能计时。
"""
import random
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from chronaxis import AnalysisPlan
from chronaxis.core import expression_reference
from chronaxis.core.expression_point import PointProgram
from chronaxis.core.scalar import _scalar_from_validated_fields as scalar
from chronaxis.core.types import QualityFlag as Q, SignalDType as D
from chronaxis.execution import column_session as module
from chronaxis.execution.calculation_values import _scalar_from_validated_column
from chronaxis.execution.raw_signal_groups import _reference_scalar
from chronaxis.sources.packing import pack_message_values

import test_column_rules as rules
import test_column_session as base
from test_column_rules import duration_rule
from test_column_session import aux, ordered, power

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: Node\n'
       'BO_ 256 PowerFrame: 2 Node\n'
       ' SG_ Voltage : 0|8@1+ (2,0) [0|510] "V" Node\n'
       ' SG_ Current : 8|8@1+ (1,0) [0|255] "A" Node\n'
       'BO_ 512 AuxFrame: 2 Node\n'
       ' SG_ Temp : 0|8@1+ (0.5,-40) [-40|87.5] "A" Node\n'
       ' SG_ Level : 8|8@1+ (1,0) [0|255] "mA" Node\n'
       'BO_ 1024 StateFrame: 3 Node\n'
       ' SG_ Mode : 0|3@1+ (1,0) [0|7] "" Node\n'
       ' SG_ Ready : 3|1@1+ (1,0) [0|1] "" Node\n'
       ' SG_ Fault : 4|1@1+ (1,0) [0|1] "" Node\n'
       ' SG_ Count : 8|8@1- (1,0) [-128|127] "" Node\n'
       ' SG_ Steps : 16|8@1+ (1,0) [0|255] "" Node\n'
       'BA_DEF_ BO_ "GenMsgCycleTime" INT 0 100000;\n'
       'BA_ "GenMsgCycleTime" BO_ 256 125;\n'
       'BA_ "GenMsgCycleTime" BO_ 512 250;\n'
       'BA_ "GenMsgCycleTime" BO_ 1024 200;\n'
       'VAL_ 1024 Mode 0 "idle" 1 "charging" 2 "driving" 3 "fault" ;\n')
# 状态报文里的五个信号：名称、DBC信号名、声明类型、其他声明字段。
# 布尔信号的原值是整数0、1，要靠取值映射转成假、真；枚举信号的标签取自DBC取值表。
BOOLEAN = dict(choices=[[0, False], [1, True]])
TYPED = (('mode', 'Mode', 'enum', {}), ('ready', 'Ready', 'bool', BOOLEAN), ('fault', 'Fault', 'bool', BOOLEAN),
         ('count', 'Count', 'int64', {}), ('steps', 'Steps', 'uint64', {}))
# 取值为整数的计算与以整数、枚举、布尔为条件的计算；浮点表达式与它们混用。
TYPED_CALCULATIONS = (
    dict(name='least_count', operation='sample_minimum', expr='count'),
    dict(name='most_steps', operation='sample_maximum', expr='steps', condition='ready'),
    dict(name='mean_count', operation='sample_mean', expr='count + 1'),
    dict(name='count_points', operation='sample_count', expr='steps', condition='mode == "charging"'),
    dict(name='count_area', operation='integral', expr='count'),
    dict(name='scaled_mean', operation='time_weighted_mean', expr='count * 1.5'),
    dict(name='low_steps_time', operation='min_time', expr='steps'),
    dict(name='high_count_time', operation='max_time', expr='abs(count)', condition='not fault'),
    dict(name='ready_seconds', operation='duration', condition='ready'),
    dict(name='charging_energy', operation='integral', expr='voltage * current', condition='mode == "charging"',
         unit='J'),
    dict(name='busy_seconds', operation='duration', condition='count > 1.5 and not (mode == "idle")'),
    dict(name='odd_seconds', operation='duration', condition='ready == fault or -count < 0'),
    dict(name='match_seconds', operation='duration', condition='count == steps or (ready and current > 5)'),
    dict(name='guarded_power', operation='time_weighted_mean', expr='voltage * current',
         condition='steps >= 7 and temp < 30'),
)
# 随机差分检查用的表达式：(运算, 值表达式或None, 条件或None)。
EXPRESSIONS = tuple(dict(name='c' + str(index), operation='duration', condition=text) for index, text in enumerate((
    'ready', 'not fault', 'mode == "charging"', 'mode != "idle"', 'count > 3', 'count >= 2 and steps < 10',
    'steps == 7', 'ready and current > 5', 'count > 1.5', 'mode == "charging" or ready', 'abs(count) > 2',
    '-count < 0', 'ready == True', 'ready == fault', 'count == steps',
    'not fault and (mode == "charging" or count >= 2) and temp < 30',
    '(ready or current > 5) and not (mode == "fault") and voltage * current > 400',
    'count + 1 > 5 or steps - 1 < 3', 'not (ready and fault) or current / voltage < 0.5'))) + tuple(
    dict(name='v' + str(index), operation='sample_maximum', expr=text) for index, text in enumerate((
        'count', 'steps', 'count + 1', 'count * 1.5', '-count', 'abs(count)', 'count - 3', 'steps + 1',
        'steps * 2', 'count * 2 + 1')))


def states(start, rows, *, step=0.2):
    """生成一串状态报文。

    参数: start首帧秒；rows为(mode代码, ready, fault, count, steps)序列；step为间隔秒。
    返回: tuple[(秒, ID, 字节)]。异常: 无。count按有符号8位编码。
    """
    return tuple((start + index * step, 1024, bytes((mode | ready << 3 | fault << 4, count & 0xFF, steps)))
                 for index, (mode, ready, fault, count, steps) in enumerate(rows))


# 一段覆盖多种取值的状态序列：各枚举标签、没有标签的代码5、布尔翻转、整数端点、相邻重复值。
PATTERN = ([(0, 0, 0, 0, 0)] * 3 + [(1, 1, 0, 5, 7)] * 6 + [(1, 1, 0, 6, 7)] * 2 + [(1, 0, 0, 2, 7)]
           + [(1, 1, 0, 9, 8)] * 4 + [(5, 1, 0, 3, 8)] * 2 + [(2, 1, 1, -3, 200)] * 5 + [(1, 1, 0, 127, 255)] * 3
           + [(3, 0, 1, -128, 0)] * 2 + [(1, 1, 0, 4, 4)] * 6)


class ColumnTypeTests(unittest.TestCase):
    """含整数、枚举、布尔信号的计划：按列驱动与逐组循环的结果相同。"""

    def setUp(self):
        """参数无；复用规则对照测试的运行与比较方法，DBC换成带状态报文的版本。"""
        self.rules = rules.ColumnRuleTests('test_duration_rule_matches_group_loop')
        self.rules.setUp()
        self.addCleanup(self.rules.doCleanups)
        self.h = self.rules.base.h
        self.h.dbc.write_text(DBC, encoding='utf-8')

    def source(self, frames, kind='asc'):
        """写一个输入文件。参数: frames为(秒, ID, 字节)序列；kind为asc或blf。返回: 路径项。异常: 写入错误。"""
        return self.h.source_file(kind, frames)

    def frames(self):
        """一份三种报文交错的序列。

        参数: 无。返回: tuple[(秒, ID, 字节)]。异常: 无。
        内容：状态报文与另两种报文部分同刻；中间有超过有效期的缺口；缺口后状态报文倒序重放一段；
        末尾有晚于最后目标帧的其他报文。
        """
        return ordered(
            power(0.0, 60, current=3, wave=5), aux(0.0, 30, temp=100, wave=3), states(0.0, PATTERN),
            power(9.0, 30, voltage=70, current=8, wave=4), aux(8.5, 20, temp=60, wave=2),
            states(9.1, PATTERN[::-1][:22], step=0.15), ((16.0, 768, bytes((1, 2))),))

    def config(self, files, *, rule=None, events=(), session=(), backend='reference', policy='error',
               extras=None, **options):
        """生成带五个状态信号的配置。

        参数: files为路径项；rule为None或规则声明（不含名称）；events为事件范围计算项（须有rule）；
            session为会话级计算项（名称前加all_，与事件范围的同名项区分）；backend为计算后端；policy为同信号同时间政策；
            extras为{信号名: 额外声明字段}；options传给会话级对照测试的config（ttl、mode、merge、
            processes、batch_rows等）。
        返回: dict公开配置。异常: 无。
        """
        raw = self.rules.base.config(files, calculations=(), policy=policy, extras=extras, backend=backend,
                                     **options)
        ttl = options.get('ttl', '1s')
        raw['signals'] += [dict(name=name, source='bus', dtype=dtype, valid_for=ttl, same_time_policy=policy,
                                field=dict(frame_id='0x400', signal=signal), **fields,
                                **(extras or {}).get(name, {}))
                           for name, signal, dtype, fields in TYPED]
        if rule is not None:
            raw['rules'] = [dict(rule, name='active')]
        raw['calculations'] = ([dict(item, scope=dict(rule='active')) for item in events]
                               + [dict(item, name='all_' + item['name'], scope='session') for item in session])
        return raw

    def compare(self, raw):
        """两条路径完全相同，且按列驱动确实被使用。

        参数: raw为公开配置。返回: 按列驱动一侧的结果（带规则时为dict，否则为计算行tuple）。异常: 断言失败。
        """
        if 'rules' in raw:
            return self.rules.compare(raw)
        return self.rules.base.compare(raw)

    def test_rule_conditions_on_typed_signals(self):
        """规则条件是布尔信号、枚举比较、整数比较及它们与浮点比较的组合：事件、指标、条件点、历史都相同。"""
        files = [self.source(self.frames())]
        cases = (
            (duration_rule('ready'), 'reference'),
            (duration_rule('mode == "charging"', minimum='0.3s'), 'numpy'),
            (dict(rule_type='rising_edge', condition='count > 3', emit_initial=True), 'reference'),
            (dict(rule_type='falling_edge', condition='ready and current > 5'), 'numpy'),
            (duration_rule('not fault and (mode == "charging" or count >= 2) and temp < 30', minimum='0.2s',
                           origin='confirmed'), 'reference'),
            (duration_rule('count == steps or abs(count) > 100'), 'numpy'),
            (dict(rule_type='start_only', condition='mode != "idle"', window_duration='1s', emit_initial=True),
             'reference'))
        for index, (rule, backend) in enumerate(cases):
            with self.subTest(rule=rule, backend=backend):
                # 事件范围计算项的预算估算随项数增长很快，每个用例取一半，轮流覆盖全部十四项。
                events = TYPED_CALCULATIONS[index % 2::2] + rules.EVENT_CALCULATIONS[:2]
                found = self.compare(self.config(
                    files, rule=rule, events=events, session=TYPED_CALCULATIONS[:6], backend=backend))
                self.assertTrue(found['events'])
                self.assertTrue(any(row.value not in (None, 0) for row in found['calculations']))

    def test_session_calculations_on_typed_values(self):
        """会话级计算的值是整数表达式、条件是布尔或枚举：两种后端、实际间隔与DBC间隔都相同。"""
        files = [self.source(self.frames())]
        for backend, mode in (('reference', 'actual'), ('numpy', 'actual'), ('reference', 'dbc')):
            with self.subTest(backend=backend, mode=mode):
                rows = self.compare(self.config(files, session=TYPED_CALCULATIONS, backend=backend, mode=mode))
                self.assertTrue(any(row.value not in (None, 0) for row in rows))

    def test_integer_and_float_signals_mix(self):
        """整数信号与浮点信号直接运算、比较（FIX-DTYPE-01）：按列驱动与逐组循环相同，两种后端各一次。

        count声明单位A（int64）、steps声明单位1（uint64），与浮点的temp、current（A）和voltage（V）直接混用。
        混算节点不在整列子集内，由原样求值子树计算；这里确认它与逐组循环逐项相同。
        """
        files = [self.source(self.frames())]
        extras = dict(count=dict(unit='A', conversion=dict(input_unit='A')),
                      steps=dict(unit='1', conversion=dict(input_unit='1')))
        mixed = (
            dict(name='count_power', operation='integral', expr='count * voltage'),
            dict(name='count_temp', operation='time_weighted_mean', expr='count + temp'),
            dict(name='below_seconds', operation='duration', condition='count < temp / 30'),
            dict(name='least', operation='sample_minimum', expr='minimum(count, temp)'),
            dict(name='per_step', operation='sample_maximum', expr='voltage / steps', condition='steps > 0'),
            dict(name='near_seconds', operation='duration', condition='isclose(count, current, atol=1, rtol=0)'),
        )
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                rows = self.compare(self.config(files, session=mixed, backend=backend, extras=extras))
                self.assertTrue(any(row.value not in (None, 0) for row in rows))
        found = self.compare(self.config(files, rule=duration_rule('count < temp and steps * current >= 21'),
                                         events=mixed[:3], session=mixed[3:], extras=extras))
        self.assertTrue(found['events'])

    def test_invalid_codes_ranges_and_expiry(self):
        """没有标签的枚举代码、声明的有效范围与无效值、短有效期造成的过期、小批量读取：两条路径相同。"""
        files = [self.source(self.frames())]
        extras = dict(count=dict(valid_range=[-5, 50]), steps=dict(invalid_values=[8]))
        for index, backend in enumerate(('reference', 'numpy')):
            with self.subTest(backend=backend):
                found = self.compare(self.config(
                    files, rule=duration_rule('mode == "charging"'), events=TYPED_CALCULATIONS[index::2],
                    session=TYPED_CALCULATIONS[:8], backend=backend, extras=extras, ttl='0.3s', batch_rows=5))
                self.assertTrue(found['events'])

    def test_files_and_formats(self):
        """BLF输入、多文件按时间归并与多进程：两条路径相同。"""
        frames = self.frames()
        blf = [self.source(frames, 'blf')]
        self.compare(self.config(blf, rule=duration_rule('ready and mode == "charging"'),
                                 events=TYPED_CALCULATIONS[:9], session=TYPED_CALCULATIONS[:4], backend='numpy'))
        middle = len(frames) // 2
        split = [self.source(frames[:middle]), self.source(frames[middle:])]
        self.compare(self.config(split, session=TYPED_CALCULATIONS, merge='concatenate', processes=2))

    def test_same_time_on_typed_signals(self):
        """同一时刻出现两次的状态信号：事实相同照常计算；不同时按政策取序号大者或报错，报错文字相同。"""
        same = states(0.0, PATTERN[:12])
        twin = [self.source(same), self.source(same)]
        self.compare(self.config(twin, session=TYPED_CALCULATIONS[:9], processes=2))
        other = [self.source(same), self.source(states(0.0, PATTERN[6:18]))]
        self.compare(self.config(other, session=TYPED_CALCULATIONS[:9], policy='last_by_sequence', processes=2))
        raw = self.config(other, session=TYPED_CALCULATIONS[:9], processes=2)
        message = self.h.failure(raw)
        with patch.object(module, 'COLUMN_SESSION', False):
            old = self.h.failure(raw)
        self.assertEqual(message, old)
        self.assertIn('Same signal, same time, different values', message)

    def test_where_keeps_group_loop(self):
        """含where的表达式仍走原逐组循环并照常得出结果。"""
        files = [self.source(self.frames())]
        raw = self.config(files, session=(
            dict(name='picked', operation='sample_maximum', expr='where(ready, count, count + 1)'),))
        rows, calls = self.rules.base.run_plan(raw, columns=True)
        self.assertEqual(calls, 0)
        self.assertTrue(rows)

    def test_hybrid_program_matches_point_kernels(self):
        """表达式程序（整列子集加原样求值子树）与两种后端的逐点求值核在随机输入上逐行相同。"""
        plan = AnalysisPlan.from_dict(self.config(['unused.asc'], session=EXPRESSIONS))
        roots = [expression.root for item in plan.calculations for expression in (item.signal, item.condition)
                 if expression is not None]
        generator = random.Random(20261212)
        pools = {
            D.FLOAT64: (0.0, -0.0, 1.0, -1.0, 12.0, 0.5, 5e-324, 1e200, 1.7e308, -1.7e308, 3.0, 255.0, 400.0),
            D.INT64: (0, 1, -1, 2, 3, 5, 7, -128, 127, 2 ** 63 - 1, -(2 ** 63), 2 ** 53 + 1, 100, -100),
            D.UINT64: (0, 1, 2, 7, 8, 255, 2 ** 63, 2 ** 64 - 1, 2 ** 53 + 1, 3),
            D.BOOL: (True, False)}
        reasons = (Q.MISSING, Q.STALE, Q.OUT_OF_RANGE, Q.MISSING | Q.STALE, Q.DOMAIN_ERROR)
        kinds = {D.FLOAT64: np.float64, D.INT64: np.int64, D.UINT64: np.uint64, D.BOOL: bool, D.ENUM: np.int64}
        count, checked, leaves, boxed = 300, 0, 0, 0

        def walk(node):
            """遍历表达式树的全部节点。参数: node为根。返回: 节点迭代器。异常: 无。"""
            yield node
            for child in node.args:
                yield from walk(child)
        for root in roots:
            self.assertTrue(module._column_compilable(root))
            named = {node.name: node for node in walk(root) if node.operator == 'name'}
            definitions = {name: SimpleNamespace(dtype=node.dtype, choices=tuple(enumerate(node.labels)))
                           for name, node in named.items()}
            # 每个信号每行：(取值, None)为有效，(None, 原因)为无效。
            cells = {}
            for name, node in named.items():
                pool = node.labels if node.dtype is D.ENUM else pools[node.dtype]
                cells[name] = [(generator.choice(pool), None) if generator.random() < 0.8
                               else (None, generator.choice(reasons)) for _ in range(count)]
            context = {}
            for name, node in named.items():
                column = cells[name]
                numbers = [(node.labels.index(value) if node.dtype is D.ENUM else value) if reason is None else 0
                           for value, reason in column]
                context[name] = (np.array([reason is None for _, reason in column]),
                                 np.array([0 if reason is None else int(reason) for _, reason in column],
                                          dtype=np.uint16),
                                 np.array(numbers, dtype=kinds[node.dtype]))
            for backend in ('reference', 'numpy'):
                made = []

                def leaf(node, backend=backend, definitions=definitions, made=made):
                    """建一片原样求值子树并记下。参数: 节点。返回: _Leaf。异常: 准备错误。"""
                    made.append(module._Leaf(node, backend, definitions))
                    return made[-1]
                run = module._compile_array_program(root, leaf)
                leaves += len(made)
                is_boxed = isinstance(run, module._Leaf) and run.boxed
                boxed += is_boxed
                program = PointProgram(root)
                valid, quality, values = run(context, count)
                for index in range(count):
                    point = {name: scalar(value, node.dtype, True, Q.NONE, node.labels) if reason is None
                             else scalar(None, node.dtype, False, reason, node.labels)
                             for (name, node), (value, reason) in ((item, cells[item[0]][index])
                                                                   for item in named.items())}
                    expected = (expression_reference._evaluate(root, point, {}).value if backend == 'reference'
                                else program.evaluate(point, {}).value)
                    note = (backend, root.operator, index)
                    self.assertEqual(bool(valid[index]), expected.valid, note)
                    self.assertEqual(int(quality[index]), int(expected.quality), note)
                    if is_boxed:
                        got = values[index]
                        self.assertEqual(got, expected, note)
                        self.assertIs(type(got.value), type(expected.value), note)
                    elif expected.valid:
                        got = values[index].item()
                        self.assertIs(type(got), type(expected.value), note)
                        if type(got) is float:
                            self.assertEqual(struct.pack('<d', got), struct.pack('<d', expected.value), note)
                        else:
                            self.assertEqual(got, expected.value, note)
                    checked += 1
        self.assertGreater(checked, 15000)
        self.assertGreater(leaves, 30)
        self.assertGreater(boxed, 10)

    def test_typed_normalizer_matches_point_normalization(self):
        """整数、枚举、布尔信号的整列归一化，与逐条归组对每个值所做的归一化逐值相同。"""
        plan = AnalysisPlan.from_dict(self.config(
            ['unused.asc'], session=EXPRESSIONS,
            extras=dict(count=dict(valid_range=[-5, 50], invalid_values=[7]), steps=dict(invalid_values=[8]))))
        definitions = {item.definition.name: item.definition for item in plan.signals}
        columns = (
            np.array([0.0, 1.0, 2.0, 5.0, 7.0, 8.0, 3.5, -3.0, 127.0, float('nan'), float('inf'), 1e30, 1.0, 0.0]),
            np.array([0, 1, 2, 3, 5, 7, 8, -3, 50, 51, -5, -6, 255, 2 ** 62, 1, 1, 0], dtype=np.int64),
            [None, True, False, 1, 1.0, 0, 3, 7, 8, 'charging', 'idle', 'x', 2 ** 64 - 1, 2 ** 64, -(2 ** 63) - 1,
             float('nan'), float('nan'), 5, True, None, 2 ** 63, 4, 1.5])
        checked = 0
        for name, _, _, _ in TYPED:
            definition = definitions[name]
            enum = definition.dtype is D.ENUM
            for backend in ('reference', 'numpy'):
                normalizer = module._Normalizer(definition, backend)
                for column in columns:
                    valid, quality, values = normalizer.columns('column' if backend == 'numpy' or enum
                                                                else 'reference', column, len(column))
                    originals = column.tolist() if hasattr(column, 'dtype') else column
                    for index, original in enumerate(originals):
                        packed = pack_message_values(definition, (original,), backend)
                        expected = _scalar_from_validated_column(packed, 0)
                        if backend == 'reference' and not enum:
                            # 参考后端的非枚举信号逐条归组时用这条更短的路；它与打包往返的结果应当相同。
                            self.assertEqual(_reference_scalar(definition, original), expected, (name, original))
                        note = (name, backend, original)
                        self.assertEqual(bool(valid[index]), expected.valid, note)
                        self.assertEqual(int(quality[index]), int(expected.quality), note)
                        if expected.valid:
                            got = values[index].item()
                            # 枚举的取值列存标签位置，也就是逐条归组随样本记录的那个代码。
                            self.assertEqual(definition_label(definition, got) if enum else got, expected.value, note)
                            if enum:
                                self.assertEqual(got, packed.values.tolist()[0], note)
                            else:
                                self.assertIs(type(got), type(expected.value), note)
                        checked += 1
                valid, quality, _ = normalizer.columns('column', None, 3)
                self.assertFalse(valid.any())
                self.assertEqual(set(quality.tolist()), {int(Q.MISSING)})
        self.assertGreater(checked, 400)


def definition_label(definition, position):
    """取枚举声明中第position个标签。参数: 枚举信号声明、标签位置。返回: 标签文本。异常: 越界。"""
    return tuple(dict.fromkeys(label for _, label in definition.choices))[position]


if __name__ == '__main__':
    unittest.main()
