"""计划编译里的位段信号（BIT-SIGNAL-01/A1）：field.bits的解析、来源的读取入口与通道、默认值、报错位置与说明文字。

2026-12-17 | [school] liuyaoze。
输入: 测试里直接写的配置字典（合成，不是车辆数据）；文件路径都不存在——计划编译不读日志，
    位段信号也不读DBC（DBC路径指向不存在的文件仍能编译，就是证明）。只有“DBC信号的定位键不变”一项用随册的教学DBC。
输出: 对AnalysisPlan里来源类型、解码通道、信号定位键、类型、单位、有效期的断言，以及各种写错时报错位置的断言。
预期依据: Docs/Decisions/BIT-SIGNAL-01.md的十三项决定。
约束: 不读日志、不运行分析、不写文件。
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from chronaxis import AnalysisPlan, PlanValidationError, explain_analysis_plan
from chronaxis.configuration.explanation import explanation_text
from chronaxis.core.types import SignalDType
from chronaxis.fast.config import compile_config
from chronaxis.sources.bit_fields import BitField
from chronaxis.sources.can_spec import can_field_from_key

ROOT = Path(__file__).absolute().parents[2]
TEACHING_DBC = 'Docs/Current/examples/data/can/teaching.dbc'
VALID = dict(valid_for='2s')
TEMP_BITS = dict(byte=4, byte_count=2, byte_order='big_endian', factor=0.1, offset=-40)


def config(signals: list, sources: list | None = None) -> dict:
    """拼一份最小的分析配置。参数: signals为信号数组（其中须有名为temp的信号）；sources为来源数组，省略时为一个不带DBC的ASC来源。
    返回: 配置字典。异常: 无。"""
    return dict(config_version=4, dataset=dict(name='bits'), sources=sources or [dict(paths=['diag.asc'])], signals=signals,
                calculations=[dict(name='peak', operation='sample_maximum', expr='temp')])


def compiled(signals: list, sources: list | None = None) -> AnalysisPlan:
    """编译配置。参数: 同config。返回: AnalysisPlan。异常: PlanValidationError原样传出。"""
    return AnalysisPlan.from_dict(config(signals, sources), base_dir=ROOT)


def temp(**field: object) -> dict:
    """一个名为temp的位段信号。参数: field为要并入field对象的键（如channel、bits）。返回: 信号配置。异常: 无。"""
    return dict(name='temp', field=dict(frame_id='0x7E8', **field), **VALID)


class Accepted(unittest.TestCase):
    """合法写法编译出的计划。"""

    def test_source_without_dbc(self):
        """没有DBC的ASC来源：信号全是位段写法就能编译；解码通道取信号写的通道，定位键里是位段的规范文字。"""
        plan = compiled([dict(temp(channel=1, bits=dict(TEMP_BITS, only_if={'1': 0x62})), unit='degC')])
        source, signal = plan.sources[0], plan.signals[0].definition
        self.assertEqual((source.source_type, source.config.dbc_path, source.config.channel), ('can_asc', None, 0))
        field = can_field_from_key(signal.field)
        self.assertEqual((field.channel, field.frame_id, field.signal), (0, 0x7E8, 'bits:39|16@0+(0.1,-40)?1=98'))
        self.assertEqual(BitField.parse(field.signal).layout_text(),
                         'bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62')
        self.assertEqual((signal.dtype, signal.unit, signal.input_unit, signal.valid_for_ns),
                         (SignalDType.FLOAT64, 'degC', 'degC', 2_000_000_000))
        self.assertIsNone(signal.dbc_invalid_status)

    def test_integer_dtype_and_unknown_unit(self):
        """factor、offset都是整数时类型为整数；不写单位时与DBC里没有单位的信号一样记为unknown。"""
        signal = compiled([temp(channel=1, bits=dict(byte=1))]).signals[0].definition
        self.assertEqual((signal.dtype, signal.unit), (SignalDType.INT64, 'unknown'))
        wide = compiled([temp(channel=1, bits=dict(start_bit=0, bit_count=64, byte_order='little_endian'))]).signals[0].definition
        self.assertEqual(wide.dtype, SignalDType.UINT64)

    def test_period_gives_the_expire_time(self):
        """不写valid_for而写period时，有效期取周期的3倍；周期随位段定义一起传（末尾的“~纳秒数”），供按报文周期的间隔使用。"""
        signal = dict(name='temp', field=dict(frame_id=256, channel=1, bits=dict(byte=0)), period='100ms')
        definition = compiled([signal]).signals[0].definition
        self.assertEqual(definition.valid_for_ns, 300_000_000)
        self.assertEqual(can_field_from_key(definition.field).signal, 'bits:0|8@1+(1,0)~100000000')
        self.assertEqual(BitField.parse('bits:0|8@1+(1,0)~100000000').period_ns, 100_000_000)

    def test_interval_by_frame_period_uses_the_declared_period(self):
        """计算间隔选dbc方式（按报文周期）：位段信号声明了period就能用；没有声明时报错并给出写法。"""
        def with_interval(signal: dict) -> dict:
            """给配置加上按报文周期的积分。参数: signal为名为temp的信号配置。返回: 配置字典。异常: 无。"""
            return dict(config(signals=[signal]), calculations=[dict(name='area', operation='integral', expr='temp')],
                        intervals=dict(default=dict(mode='dbc')))
        field = dict(frame_id=256, channel=1, bits=dict(byte=0))
        plan = AnalysisPlan.from_dict(with_interval(dict(name='temp', field=field, unit='W', period='100ms')), base_dir=ROOT)
        self.assertEqual([(name, choice.mode, choice.driver) for name, choice in plan.intervals.resolved], [('area', 'dbc', 'temp')])
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(with_interval(dict(name='temp', field=field, unit='W', valid_for='1s')), base_dir=ROOT)
        self.assertIn('signal temp takes bits straight from the frame and has no DBC period', str(caught.exception))
        self.assertIn('write period for signal temp', str(caught.exception))

    def test_invalid_raw_codes_use_the_same_conversion(self):
        """invalid_raw_codes按位段自己的换算变成解码值：16位的65535乘0.1减40；超出位长的原始码报错。valid_range照常保存。"""
        bits = dict(byte=0, byte_count=2, byte_order='little_endian', factor=0.1, offset=-40)
        signal = dict(name='temp', field=dict(frame_id=256, channel=1, bits=bits), unit='degC', invalid_raw_codes=[65535],
                      valid_range=[-40, 1000], **VALID)
        definition = compiled([signal]).signals[0].definition
        self.assertEqual(definition.invalid_values, (65535 * 0.1 - 40,))
        self.assertEqual(definition.valid_range, (-40, 1000))
        with self.assertRaises(PlanValidationError) as caught:
            compiled([dict(signal, invalid_raw_codes=[65536])])
        self.assertEqual(caught.exception.path, '$.signals[0].invalid_raw_codes[0]')

    def test_frame_calculation_on_a_source_without_dbc(self):
        """逐报文计算可以用在只有位段信号的来源上（来源没有DBC，但位段信号给出了解码通道）。"""
        raw = dict(config_version=4, dataset=dict(name='bits'), sources=[dict(paths=['diag.asc'])],
                   signals=[dict(name='power', field=dict(frame_id=256, channel=1, bits=dict(byte=0)), unit='W', **VALID)],
                   message_calculations=[dict(name='energy', update_message=dict(frame_id=256),
                                              parameters=dict(frame_duration=dict(value=0.1, unit='s')), expr='power * frame_duration', unit='J')])
        plan = AnalysisPlan.from_dict(raw, base_dir=ROOT)
        self.assertEqual(plan.sources[0].config.channel, 0)

    def test_frame_group(self):
        """“同一报文一组信号”里子项用bits代替signal；通道、有效期写在组上。"""
        group = dict(frame_id='0x7E8', channel=1, valid_for='2s', signals=[
            dict(name='temp', bits=dict(byte=4, byte_count=2, byte_order='big_endian'), unit='degC'), dict(name='service', bits=dict(byte=1))])
        plan = compiled([group])
        self.assertEqual([can_field_from_key(item.definition.field).signal for item in plan.signals],
                         ['bits:39|16@0+(1,0)', 'bits:8|8@1+(1,0)'])
        self.assertEqual([item.definition.valid_for_ns for item in plan.signals], [2_000_000_000] * 2)
        self.assertEqual(plan.sources[0].config.channel, 0)

    def test_dbc_is_not_read_for_bit_fields(self):
        """来源写了DBC而信号全是位段时，编译不打开DBC：DBC路径指向不存在的文件也能编译。通道省略时继承来源的通道。"""
        plan = compiled([temp(bits=dict(byte=0))], [dict(paths=['a.asc'], dbc_by_channel={'3': 'no-such-file.dbc'})])
        self.assertEqual(can_field_from_key(plan.signals[0].definition.field).channel, 2)

    def test_pure_blf_source_uses_the_general_reader(self):
        """输入全是BLF：有位段信号时来源取通用入口asc_or_blf；没有位段信号时仍是BLF专用入口can_blf，DBC信号的定位键不变。"""
        with_bits = compiled([temp(channel=2, bits=dict(byte=0))], [dict(paths=['a.blf', 'b.blf'])])
        self.assertEqual((with_bits.sources[0].source_type, with_bits.sources[0].config.channel), ('asc_or_blf', 1))
        dbc_source = [dict(paths=['a.blf'], dbc_by_channel={'1': TEACHING_DBC})]
        dbc_only = compiled([dict(name='temp', field=dict(frame_id=256, signal='Power'), **VALID)], dbc_source)
        self.assertEqual(dbc_only.sources[0].source_type, 'can_blf')
        self.assertEqual(dbc_only.signals[0].definition.field, '{"channel":0,"frame_id":256,"signal":"Power"}')
        mixed = compiled([dict(name='temp', field=dict(frame_id=256, signal='Power'), **VALID),
                          dict(name='first_byte', field=dict(frame_id=256, bits=dict(byte=0)), **VALID)], dbc_source)
        self.assertEqual(mixed.sources[0].source_type, 'asc_or_blf')
        self.assertEqual(mixed.signals[0].definition.field, '{"channel":0,"frame_id":256,"signal":"Power"}')
        self.assertEqual(mixed.signals[1].definition.field, '{"channel":0,"frame_id":256,"signal":"bits:0|8@1+(1,0)"}')

    def test_explain_shows_the_layout(self):
        """explain为位段信号写出占用的字节、字节序、符号和换算；没有DBC的来源写明信号直接从报文取位。"""
        plan = compiled([dict(temp(channel=1, bits=TEMP_BITS), unit='degC')])
        text = explanation_text(plan, explain_analysis_plan(plan))
        self.assertIn('channel 1, no DBC (the signals take bits straight from the frames)', text)
        self.assertIn('temp ← source_1 channel 1, frame 0x7E8 (2024), bits: bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40;', text)


class Rejected(unittest.TestCase):
    """写错时报错指到出错的位置。"""

    def assert_error(self, path: str, text: str, signals: list, sources: list | None = None) -> None:
        """编译应当失败。参数: path为期望的首个报错位置；text为报错里应有的一段文字；signals、sources同config。
        返回: None。异常: 断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            compiled(signals, sources)
        self.assertEqual(caught.exception.path, path)
        self.assertIn(text, str(caught.exception))

    def test_bits_and_signal(self):
        """bits与signal只能写一个；signal不能占用位段的保留前缀；两者都没写时仍按原来的话报缺少signal。"""
        self.assert_error('$.signals[0].field.bits', 'not both', [temp(channel=1, bits=dict(byte=0), signal='X')])
        self.assert_error('$.signals[0].field.signal', "cannot start with 'bits:'", [temp(channel=1, signal='bits:8|8@1+(1,0)')],
                          [dict(paths=['a.asc'], dbc_by_channel={'1': TEACHING_DBC})])
        self.assert_error('$.signals[0].field.signal', 'missing required field: signal', [temp(channel=1)])
        group = dict(frame_id=256, channel=1, valid_for='1s', signals=[dict(name='temp', bits=dict(byte=0), signal='x')])
        self.assert_error('$.signals[0].signals[0].bits', 'not both', [group])

    def test_position(self):
        """位置的两种写法不能同时出现；多于一个字节要写字节序；取值超界、键名写错都指到那个键。"""
        self.assert_error('$.signals[0].field.bits.start_bit', 'one way only', [temp(channel=1, bits=dict(byte=0, start_bit=1))])
        self.assert_error('$.signals[0].field.bits.byte_order', 'needs byte_order', [temp(channel=1, bits=dict(byte=0, byte_count=2))])
        self.assert_error('$.signals[0].field.bits.byte_order', 'needs byte_order', [temp(channel=1, bits=dict(start_bit=0, bit_count=8))])
        self.assert_error('$.signals[0].field.bits.byte', '63', [temp(channel=1, bits=dict(byte=99))])
        self.assert_error('$.signals[0].field.bits.factor', 'factor cannot be 0', [temp(channel=1, bits=dict(byte=0, factor=0))])
        self.assert_error('$.signals[0].field.bits.lenght', 'unknown field', [temp(channel=1, bits=dict(byte=0, lenght=2))])
        self.assert_error('$.signals[0].field.bits', 'position', [temp(channel=1, bits=dict(signed=True))])

    def test_channel(self):
        """没有DBC的来源：位段信号必须写通道，且同一来源只能是一个通道；有DBC的来源：通道须与DBC的通道相同。"""
        self.assert_error('$.signals[0].field.channel', 'has no dbc_by_channel', [temp(bits=dict(byte=0))])
        both = [temp(channel=1, bits=dict(byte=0)), dict(name='other', field=dict(frame_id=256, channel=2, bits=dict(byte=1)), **VALID)]
        self.assert_error('$.sources[0]', 'several channels: 1, 2', both)
        self.assert_error('$.signals[0].field.channel', 'must match the one DBC channel', [temp(channel=2, bits=dict(byte=0))],
                          [dict(paths=['a.asc'], dbc_by_channel={'1': 'no-such-file.dbc'})])

    def test_expire_time_is_required(self):
        """位段信号没有DBC周期：valid_for与period都不写时报错。"""
        signal = dict(name='temp', field=dict(frame_id=256, channel=1, bits=dict(byte=0)))
        self.assert_error('$.signals[0].valid_for', 'write period or valid_for', [signal])

    def test_fast_integrator_does_not_take_bit_fields(self):
        """高性能积分器（chronaxis fast）这一版不取位段信号：来源没有DBC、或有DBC而信号是位段写法，都给出明确说明。"""
        raw = dict(config_version=4, dataset=dict(name='bits'), sources=[dict(paths=['diag.asc'])],
                   signals=[dict(name='power', field=dict(frame_id=256, channel=1, bits=dict(byte=0)), unit='W', **VALID)],
                   message_calculations=[dict(name='energy', update_message=dict(frame_id=256),
                                              parameters=dict(frame_duration=dict(value=0.1, unit='s')), expr='power * frame_duration', unit='J')],
                   execution=dict(process_count=1))
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            for sources, path in (([dict(paths=['diag.asc'], reader=dict(decode_policy='strict'))], '$.sources[0].dbc_by_channel'),
                                  ([dict(paths=['diag.asc'], reader=dict(decode_policy='strict'),
                                         dbc_by_channel={'1': str(ROOT / TEACHING_DBC)})], '$.message_calculations[0]')):
                with self.subTest(path=path):
                    file = Path(folder) / 'fast.json'
                    file.write_text(json.dumps(dict(raw, sources=sources)), encoding='utf-8')
                    with self.assertRaises(PlanValidationError) as caught:
                        compile_config(file)
                    error = caught.exception.diagnostics[0]
                    self.assertEqual((error.code, error.path), ('unsupported_fast', path))
                    self.assertIn('does not read signals that take bits straight from the frame', error.message)

    def test_dbc_only_settings(self):
        """dbc_invalid靠DBC取值表，位段信号不能写；显式的source_type: can_blf不取位段。"""
        self.assert_error('$.signals[0].dbc_invalid', 'no value table', [dict(temp(channel=1, bits=dict(byte=0)), dbc_invalid='ignore')])
        self.assert_error('$.sources[0].source_type', 'delete source_type', [temp(channel=1, bits=dict(byte=0))],
                          [dict(paths=['a.blf'], source_type='can_blf')])


if __name__ == '__main__':
    unittest.main()
