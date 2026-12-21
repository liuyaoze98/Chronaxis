"""位段信号的实际运行（BIT-SIGNAL-01/A2）：同一段位用bits写与用DBC写，各种读法下的分析结果相同；only_if与帧太短的帧不更新信号。

2026-12-17 | [school] liuyaoze。
输入: 测试临时目录里现写的合成报文文件（ASC两卷、BLF一份）与一份三信号的小DBC，都不是车辆数据。
    报文0x100每秒一帧、8个字节，第n帧第i个字节为(n×37＋i×11) mod 256；另夹着无关的报文0x200。
输出: 用AnalysisRunner实际运行后，对计算结果、事件与导出样本的断言。
预期依据:
    - “两种写法结果相同”的对照以DBC写法的运行结果为准（DBC写法是已有功能）；位段参数照DBC里那三行SG_抄。
    - only_if与帧太短的例子用手算：诊断应答05 62 F1 90 12 34的第4、5字节为0x1234，×0.1－40＝426.0。
约束: 每个用例各用一个全新的工作目录；不依赖仓库里的数据文件。
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import can

from chronaxis import AnalysisPlan, AnalysisRunner

DBC_TEXT = '''VERSION ""
NS_ :
BS_:
BU_: N
BO_ 256 M: 8 N
 SG_ A : 0|16@1+ (0.1,-40) [0|0] "degC" N
 SG_ B : 23|12@0+ (1,0) [0|0] "" N
 SG_ C : 32|8@1- (2,1) [0|0] "" N
'''
# 与上面三行SG_逐项对应的位段写法：A按位写，B按位写（高字节在前，起始位是最高位），C按字节写。
BITS = {
    'a': dict(start_bit=0, bit_count=16, byte_order='little_endian', factor=0.1, offset=-40),
    'b': dict(start_bit=23, bit_count=12, byte_order='big_endian'),
    'c': dict(byte=4, signed=True, factor=2, offset=1),
}
DBC_NAMES = {'a': 'A', 'b': 'B', 'c': 'C'}
UNITS = {'a': 'degC'}


def payload(number: int) -> bytes:
    """第number帧的8个数据字节。参数: number为帧序号。返回: bytes。异常: 无。"""
    return bytes((number * 37 + index * 11) % 256 for index in range(8))


def asc_lines(first: int, count: int) -> str:
    """一卷ASC的文字：每秒一帧0x100，其后0.5秒一帧无关的0x200。参数: first为首帧序号（也是首帧的秒数）；count为帧数。
    返回: 文件内容。异常: 无。"""
    lines = ['base hex timestamps absolute']
    for number in range(first, first + count):
        lines.append(f'{number}.0 1 100 Rx d 8 ' + ' '.join(f'{value:02X}' for value in payload(number)))
        lines.append(f'{number}.5 1 200 Rx d 2 AA 55')
    return '\n'.join(lines) + '\n'


def signals(route: dict, *, channel: bool) -> list:
    """按route给每个信号选写法。参数: route为{信号名: 'dbc'或'bits'}；channel为True时位段信号写明通道（来源没有DBC时）。
    返回: 配置的signals数组。异常: 无。"""
    result = []
    for name, kind in route.items():
        field = dict(frame_id='0x100')
        if kind == 'dbc':
            field['signal'] = DBC_NAMES[name]
        else:
            field['bits'] = BITS[name]
            if channel:
                field['channel'] = 1
        item = dict(name=name, field=field, valid_for='3s')
        if kind == 'bits' and name in UNITS:
            item['unit'] = UNITS[name]
        result.append(item)
    return result


def plan(paths: list, route: dict, *, dbc: str | None, execution: dict | None = None, source: dict | None = None,
         outputs: dict | None = None) -> dict:
    """拼出对照用的分析配置。参数: paths为报文文件；route见signals；dbc为DBC路径或None；execution、source、outputs为要并入的设置。
    返回: 配置字典：三个信号各算样本数、最小、最大，a另算时间加权平均；一条持续条件规则、一条上升沿规则。异常: 无。"""
    item = dict(paths=paths, **(source or {}))
    if dbc is not None:
        item['dbc_by_channel'] = {'1': dbc}
    calculations = [dict(name=f'{name}_{short}', operation=operation, expr=name)
                    for name in route for short, operation in (('count', 'sample_count'), ('min', 'sample_minimum'), ('max', 'sample_maximum'))]
    calculations.append(dict(name='a_mean', operation='time_weighted_mean', expr='a'))
    config = dict(config_version=4, dataset=dict(name='bits_run'), sources=[item], signals=signals(route, channel=dbc is None),
                  rules=[dict(name='c_positive', rule_type='condition_duration', condition='c > 0', minimum_duration='2s',
                              duration_comparison='>=', selection_origin='onset'),
                         dict(name='b_high', rule_type='rising_edge', condition='b > 2000')],
                  calculations=calculations)
    if execution:
        config['execution'] = execution
    if outputs:
        config['outputs'] = outputs
    return config


class BitSignalRuns(unittest.TestCase):
    """实际运行的对照。"""

    def setUp(self):
        """建临时目录并写两卷ASC、一份BLF与DBC。参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        (self.root / 'part1.asc').write_text(asc_lines(0, 12), encoding='ascii')
        (self.root / 'part2.asc').write_text(asc_lines(12, 12), encoding='ascii')
        (self.root / 'signals.dbc').write_text(DBC_TEXT, encoding='ascii')
        with can.BLFWriter(str(self.root / 'log.blf')) as writer:
            for number in range(24):
                writer.on_message_received(can.Message(timestamp=1000.0 + number, arbitration_id=0x100, is_extended_id=False,
                                                       channel=0, dlc=8, data=payload(number)))
                writer.on_message_received(can.Message(timestamp=1000.5 + number, arbitration_id=0x200, is_extended_id=False,
                                                       channel=0, dlc=2, data=b'\xaa\x55'))
        self._runs = 0

    def run_config(self, config: dict) -> dict:
        """运行一份配置并取回要比较的内容。参数: config为配置字典。
        返回: {'calculations': {名称: (值, 单位, 状态)}, 'events': [(规则, 开始, 确认, 结束, 状态), ...]}。
        异常: 运行错误原样传出。"""
        self._runs += 1
        result = AnalysisRunner().run(AnalysisPlan.from_dict(config, base_dir=self.root), work_dir=self.root / f'work-{self._runs}')
        with result:
            calculations = {row.calculation_id: (row.value, row.unit, row.status) for row in result.iter_calculations()}
            events = sorted((row.rule_id, row.start_ns, row.confirmed_ns, row.end_ns, row.status) for row in result.iter_events())
        return dict(calculations=calculations, events=events)

    def assert_same(self, paths: list, *, bits_route: dict, execution: dict | None = None, source: dict | None = None,
                    bits_has_dbc: bool = False) -> dict:
        """同一批文件，全用DBC写法与按bits_route写的配置运行结果相同。

        参数: paths为报文文件；bits_route为{信号名: 'dbc'或'bits'}；execution、source为两边都用的设置；
            bits_has_dbc为True时位段那一份配置也带DBC（与DBC信号混用）。
        返回: 位段那一份的结果，供调用方再核对具体数值。异常: 断言失败。
        """
        dbc = 'signals.dbc'
        expected = self.run_config(plan(paths, dict.fromkeys('abc', 'dbc'), dbc=dbc, execution=execution, source=source))
        actual = self.run_config(plan(paths, bits_route, dbc=dbc if bits_has_dbc else None, execution=execution, source=source))
        self.assertEqual(actual, expected)
        # 对照本身要有内容：三个信号各24个样本，两条规则都有事件。
        self.assertEqual({name: expected['calculations'][f'{name}_count'][0] for name in 'abc'}, dict.fromkeys('abc', 24))
        self.assertEqual({event[0] for event in expected['events']}, {'c_positive', 'b_high'})
        return actual

    def test_same_as_dbc_with_both_backends(self):
        """没有DBC、三个信号全用位段：参考实现与数组实现下都与DBC写法相同。"""
        for backend in ('reference', 'numpy'):
            with self.subTest(backend=backend):
                self.assert_same(['part1.asc', 'part2.asc'], bits_route=dict.fromkeys('abc', 'bits'), execution=dict(backend=backend))

    def test_same_as_dbc_across_read_modes(self):
        """按先后读、按时间排、两个读取进程三种读法下都与DBC写法相同。"""
        modes = (dict(source=dict(file_merge='strict_validation')), dict(source=dict(file_merge='merge_by_time')),
                 dict(source=dict(file_merge='strict_validation'), execution=dict(process_count=2)),
                 dict(source=dict(file_merge='merge_by_time'), execution=dict(process_count=2)))
        for mode in modes:
            with self.subTest(mode=mode):
                self.assert_same(['part1.asc', 'part2.asc'], bits_route=dict.fromkeys('abc', 'bits'), **mode)

    def test_mixed_with_dbc_signals_on_the_same_frame(self):
        """同一个报文ID上DBC信号与位段信号混用：a用DBC，b、c用位段，结果与全用DBC相同。"""
        for execution in (None, dict(process_count=2)):
            with self.subTest(execution=execution):
                self.assert_same(['part1.asc', 'part2.asc'], bits_route=dict(a='dbc', b='bits', c='bits'), bits_has_dbc=True,
                                 execution=execution, source=dict(file_merge='strict_validation'))

    def test_blf_through_the_general_reader(self):
        """BLF：DBC写法走BLF专用入口，位段写法自动改走通用入口，两边结果相同。"""
        dbc_plan = AnalysisPlan.from_dict(plan(['log.blf'], dict.fromkeys('abc', 'dbc'), dbc='signals.dbc'), base_dir=self.root)
        bits_plan = AnalysisPlan.from_dict(plan(['log.blf'], dict.fromkeys('abc', 'bits'), dbc=None), base_dir=self.root)
        self.assertEqual((dbc_plan.sources[0].source_type, bits_plan.sources[0].source_type), ('can_blf', 'asc_or_blf'))
        self.assert_same(['log.blf'], bits_route=dict.fromkeys('abc', 'bits'))

    def test_exported_samples_are_the_same(self):
        """导出信号样本时（走逐条样本的路径）两种写法的每一个样本相同。"""
        outputs = dict(signal_csv=dict(signals=['a', 'b', 'c']))
        texts = []
        for index, (route, dbc) in enumerate(((dict.fromkeys('abc', 'dbc'), 'signals.dbc'), (dict.fromkeys('abc', 'bits'), None))):
            config = plan(['part1.asc', 'part2.asc'], route, dbc=dbc, outputs=outputs, source=dict(file_merge='strict_validation'))
            result = AnalysisRunner().run(AnalysisPlan.from_dict(config, base_dir=self.root), work_dir=self.root / f'export-work-{index}')
            with result:
                manifest = result.write(self.root / f'export-out-{index}')
            exported = sorted(Path(manifest.manifest_path).parent.glob('exports_*/export-*/original.csv'))
            self.assertEqual(len(exported), 1)
            texts.append(exported[0].read_text(encoding='utf-8-sig'))
        self.assertEqual(texts[1], texts[0])
        # 3个信号×24帧，另加表头。
        self.assertEqual(len(texts[0].strip().splitlines()), 1 + 3 * 24)

    def test_interval_by_frame_period(self):
        """计算间隔选dbc方式（按报文周期）：DBC写法从DBC读周期2000 ms，位段写法用信号声明的period: 2s，积分相同；
        报文实际每秒一帧，所以两者都与按实际时间差的积分不同（是它的两倍左右），说明确实用上了周期。"""
        (self.root / 'cycle.dbc').write_text(DBC_TEXT + 'BA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;\n'
                                             'BA_DEF_DEF_ "GenMsgCycleTime" 0;\nBA_ "GenMsgCycleTime" BO_ 256 2000;\n', encoding='ascii')

        def area(signal: dict, dbc: str | None, mode: str) -> float:
            """运行一次积分。参数: signal为名为c的信号配置；dbc为DBC路径或None；mode为间隔方式。返回: 积分值。异常: 运行错误传出。"""
            source = dict(paths=['part1.asc', 'part2.asc'], file_merge='strict_validation')
            if dbc is not None:
                source['dbc_by_channel'] = {'1': dbc}
            config = dict(config_version=4, dataset=dict(name='cycle'), sources=[source], signals=[signal],
                          calculations=[dict(name='area', operation='integral', expr='c')], intervals=dict(default=dict(mode=mode)))
            return self.run_config(config)['calculations']['area'][0]

        dbc_signal = dict(name='c', field=dict(frame_id='0x100', signal='C'), valid_for='3s')
        bit_signal = dict(name='c', field=dict(frame_id='0x100', channel=1, bits=BITS['c']), valid_for='3s', period='2s')
        by_dbc = area(dbc_signal, 'cycle.dbc', 'dbc')
        self.assertEqual(area(bit_signal, None, 'dbc'), by_dbc)
        self.assertNotEqual(area(bit_signal, None, 'actual'), by_dbc)

    def test_frame_calculation_without_dbc(self):
        """逐报文计算用在没有DBC的来源上：每帧的第4字节（有符号，乘2加1）乘0.5累加，等于手算的和。"""
        config = dict(config_version=4, dataset=dict(name='frames'), sources=[dict(paths=['part1.asc'])],
                      signals=[dict(name='c', field=dict(frame_id='0x100', channel=1, bits=BITS['c']), valid_for='3s', unit='W')],
                      message_calculations=[dict(name='energy', update_message=dict(frame_id='0x100'),
                                                 parameters=dict(frame_duration=dict(value=0.5, unit='s')), expr='c * frame_duration', unit='J')])
        expected = sum(((value - 256 if value > 127 else value) * 2 + 1) * 0.5 for value in (payload(n)[4] for n in range(12)))
        self.assertEqual(self.run_config(config)['calculations']['energy'][0], expected)

    def test_overlapping_bit_fields(self):
        """位段可以重叠：第4字节整个取一次（有符号），它的低4位再取一次，各得各的值。"""
        config = dict(config_version=4, dataset=dict(name='overlap'), sources=[dict(paths=['part1.asc'])],
                      signals=[dict(frame_id='0x100', channel=1, valid_for='3s', signals=[
                          dict(name='whole', bits=dict(byte=4)), dict(name='low', bits=dict(start_bit=32, bit_count=4, byte_order='little_endian'))])],
                      calculations=[dict(name='whole_max', operation='sample_maximum', expr='whole'),
                                    dict(name='low_max', operation='sample_maximum', expr='low')])
        values = self.run_config(config)['calculations']
        self.assertEqual(values['whole_max'][0], max(payload(n)[4] for n in range(12)))
        self.assertEqual(values['low_max'][0], max(payload(n)[4] & 0x0F for n in range(12)))


class OnlyIfAndShortFrames(unittest.TestCase):
    """only_if不符或帧太短的帧不更新信号，也不把信号变成无效。"""

    def setUp(self):
        """写一份诊断应答的ASC：同一个报文ID上有读F190的应答、读别的标识的应答、否定应答和一条3字节的短帧；最后跟一条无关报文。
        参数: 无。返回: None。异常: 文件系统错误。"""
        self._temporary = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self._temporary.cleanup)
        self.root = Path(self._temporary.name)
        (self.root / 'diag.asc').write_text('\n'.join((
            'base hex timestamps absolute',
            '0.0 1 7E8 Rx d 8 05 62 F1 90 12 34 00 00',   # 读F190的应答：0x1234 → 426.0
            '1.0 1 7E8 Rx d 8 05 62 F1 8C 00 2A 00 00',   # 读F18C的应答：同一位置是别的量
            '2.0 1 7E8 Rx d 8 03 7F 22 31 00 00 00 00',   # 否定应答
            '3.0 1 7E8 Rx d 8 05 62 F1 90 12 35 00 00',   # 读F190的应答：0x1235 → 426.1
            '4.0 1 7E8 Rx d 3 02 7E 00',                  # 只有3个字节，够不到第4、5字节
            '5.0 1 7E8 Rx d 8 05 62 F1 90 12 36 00 00',   # 读F190的应答：0x1236 → 426.2
            '6.0 1 7FF Rx d 1 00',                        # 无关报文：分析范围是左闭右开，末尾这一条让上面六帧都在范围内
        )) + '\n', encoding='ascii')

    def run_modes(self, config: dict) -> list:
        """用两套后端各运行一次。参数: config为配置字典。返回: [{计算名: (值, 状态)}, ...]。异常: 运行错误传出。"""
        results = []
        for index, backend in enumerate(('reference', 'numpy')):
            result = AnalysisRunner().run(AnalysisPlan.from_dict(dict(config, execution=dict(backend=backend)), base_dir=self.root),
                                          work_dir=self.root / f'work-{backend}-{index}')
            with result:
                results.append({row.calculation_id: (row.value, row.status) for row in result.iter_calculations()})
        return results

    def test_only_matching_frames_update_the_signal(self):
        """有only_if的信号只被三条读F190的应答更新；没有only_if的同一位置被每条够长的帧更新；3字节的短帧两者都不更新。
        两个信号都始终有效（complete）：不符合的帧没有把前值变成无效。"""
        position = dict(byte=4, byte_count=2, byte_order='big_endian', factor=0.1, offset=-40)
        config = dict(config_version=4, dataset=dict(name='diag'), sources=[dict(paths=['diag.asc'])],
                      signals=[dict(frame_id='0x7E8', channel=1, valid_for='10s', signals=[
                          dict(name='temp', unit='degC', bits=dict(position, only_if={'1': 0x62, '2': 0xF1, '3': 0x90})),
                          dict(name='any_reply', unit='degC', bits=position),
                          dict(name='service', bits=dict(byte=1))])],
                      calculations=[dict(name=f'{signal}_{short}', operation=operation, expr=signal, **({'unit': 'degC'} if short != 'count' and signal != 'service' else {}))
                                    for signal in ('temp', 'any_reply', 'service')
                                    for short, operation in (('count', 'sample_count'), ('min', 'sample_minimum'), ('max', 'sample_maximum'))])
        for values in self.run_modes(config):
            with self.subTest(values=values):
                # 手算：0x1234、0x1235、0x1236乘0.1减40；0x002A乘0.1减40为-35.8；否定应答该位置为0，得-40.0。
                self.assertEqual(values['temp_count'], (3, 'complete'))
                self.assertEqual((values['temp_min'][0], values['temp_max'][0]), (0x1234 * 0.1 - 40, 0x1236 * 0.1 - 40))
                self.assertEqual(values['any_reply_count'], (5, 'complete'))
                self.assertEqual((values['any_reply_min'][0], values['any_reply_max'][0]), (-40.0, 0x1236 * 0.1 - 40))
                # 第1字节每一帧都有（短帧也有）：0x62四次、0x7F一次、0x7E一次。
                self.assertEqual(values['service_count'], (6, 'complete'))
                self.assertEqual((values['service_min'][0], values['service_max'][0]), (0x62, 0x7F))

    def test_two_identifiers_share_one_frame_id(self):
        """两个数据标识共用报文0x7E8：各写各的only_if，各自只被自己的应答更新，互不覆盖。
        读F190的应答有三条（0x1234、0x1235、0x1236），读F18C的应答有一条（0x002A＝42）。"""
        def reply(identifier: int) -> dict:
            """取某个标识应答里第4、5字节的原始值。参数: identifier为两字节的数据标识。返回: bits对象。异常: 无。"""
            return dict(byte=4, byte_count=2, byte_order='big_endian',
                        only_if={'1': 0x62, '2': identifier >> 8, '3': identifier & 0xFF})
        config = dict(config_version=4, dataset=dict(name='diag'), sources=[dict(paths=['diag.asc'])],
                      signals=[dict(frame_id='0x7E8', channel=1, valid_for='10s', signals=[
                          dict(name='f190', bits=reply(0xF190)), dict(name='f18c', bits=reply(0xF18C))])],
                      calculations=[dict(name=f'{signal}_{short}', operation=operation, expr=signal) for signal in ('f190', 'f18c')
                                    for short, operation in (('count', 'sample_count'), ('min', 'sample_minimum'), ('max', 'sample_maximum'))])
        for values in self.run_modes(config):
            with self.subTest(values=values):
                self.assertEqual((values['f190_count'], values['f190_min'][0], values['f190_max'][0]), ((3, 'complete'), 0x1234, 0x1236))
                # 读F18C的应答第1秒才出现，第0～1秒这个信号还没有值，所以它的统计是partial（只算有值的部分）；数值本身不受影响。
                self.assertEqual((values['f18c_count'], values['f18c_min'][0], values['f18c_max'][0]), ((1, 'partial'), 0x2A, 0x2A))


if __name__ == '__main__':
    unittest.main()
