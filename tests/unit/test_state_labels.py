"""FIX-STATE-01：条件里写状态码或取值表文字都能识别（用户2026-12-10批准）。

数据用手册分组示例的pack.asc：0x120报文的ChargeState在0s为0、0.1s为1、0.2s为0，DBC周期100ms（默认有效300ms）。
每个用例在临时目录写一份DBC（只改取值表），配置用绝对路径引用它与原ASC。
- 数值信号（省略dtype）写文字：按取值表换成解码值，与写数字的结果相同；同一文字对应多个码时满足其一即可。
- 枚举信号写码：换成对应文字，与写文字的结果相同。
- 文字须与取值表完全相同；只差大小写、空格或全角时报错并指出准确写法。
- 文字对应的码全部无效、文字比大小、码不在枚举取值表、没有取值表、枚举码共用文字时报错。
- 引号决定按文字还是按码比较：取值表0 "1"、1 "0"时state == "1"选码0、state == 1选码1；
  带引号的数字文字对应的码不是这个数字时，检查配置给出提醒；取值表没有这段文字时报错并提示去掉引号。
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from chronaxis import AnalysisPlan, AnalysisRunner, validate_analysis_plan
from chronaxis.planning.checks import PlanValidationError

ROOT = Path(__file__).resolve().parents[2]
GROUPED = ROOT / 'Docs' / 'Current' / 'examples' / 'grouped'
DBC = '''VERSION "synthetic teaching"
NS_ :
BS_:
BU_: Teaching
BO_ 288 Pack: 3 Teaching
 SG_ PackVoltage : 0|16@1+ (0.1,0) [0|6553.5] "V" Teaching
 SG_ ChargeState : 16|8@1+ (1,0) [0|255] "1" Teaching
VAL_ 288 ChargeState {values};
BA_DEF_ BO_ "GenMsgCycleTime" INT 0 2147483647;
BA_ "GenMsgCycleTime" BO_ 288 100;
'''


class StateLabelTests(unittest.TestCase):
    """每个用例只改取值表、信号类型或条件，结果与写数字的写法比较。"""

    def setUp(self):
        """建临时目录并复制ASC。参数: 无。返回: None。异常: 文件错误传播。"""
        self.folder = Path(tempfile.mkdtemp(prefix='state-labels-'))
        shutil.copyfile(GROUPED / 'pack.asc', self.folder / 'pack.asc')

    def tearDown(self):
        """删除本用例自己的临时目录。参数: 无。返回: None。异常: 无（删除失败忽略）。"""
        shutil.rmtree(self.folder, ignore_errors=True)

    def config(self, condition, *, values='0 "idle" 1 "charging"', dtype=None):
        """组成配置。参数: condition为规则条件；values为VAL_取值表；dtype为state的类型（None省略）。
        返回: 配置字典。异常: 无。"""
        (self.folder / 'pack.dbc').write_text(DBC.format(values=values), encoding='utf-8')
        state = dict(name='state', field=dict(frame_id='0x120', signal='ChargeState'))
        if dtype is not None:
            state['dtype'] = dtype
        return dict(config_version=4, dataset=dict(name='state_labels'),
                    sources=[dict(paths=str(self.folder / 'pack.asc'), dbc_by_channel={'1': str(self.folder / 'pack.dbc')})],
                    signals=[state], rules=[dict(name='charging', rule_type='condition_duration', condition=condition)])

    def events(self, condition, **options):
        """运行并取事件区间。参数: condition与options同config。返回: [(起秒, 止秒或None)]。异常: 计划或运行错误传播。"""
        with AnalysisRunner().run(AnalysisPlan.from_dict(self.config(condition, **options))) as result:
            return [(row.start_ns / 1e9, None if row.end_ns is None else row.end_ns / 1e9) for row in result.iter_events()]

    def error(self, condition, **options):
        """取检查配置的报错文字。参数: 同config。返回: 报错与提示合并的文字。异常: 没有报错时断言失败。"""
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(self.config(condition, **options))
        return str(caught.exception) + str(caught.exception.hint or '')

    def test_numeric_signal_accepts_text(self):
        """数值信号：state == "charging"与state == 1相同（0.1s—0.2s）；!= "idle"与!= 0相同。"""
        self.assertEqual(self.events('state == "charging"'), self.events('state == 1'))
        self.assertEqual(self.events('state == "charging"'), [(0.1, 0.2)])
        self.assertEqual(self.events('state != "idle"'), self.events('state != 0'))

    def test_text_shared_by_several_codes(self):
        """同一文字对应码1与2：== 满足其一，与state == 1 or state == 2相同；!= 两个都不等于。"""
        values = '0 "idle" 1 "charging" 2 "charging"'
        self.assertEqual(self.events('state == "charging"', values=values), self.events('state == 1 or state == 2', values=values))
        self.assertEqual(self.events('state != "charging"', values=values), self.events('state != 1 and state != 2', values=values))

    def test_enum_signal_accepts_codes(self):
        """枚举信号：state == 1与state == "charging"相同；码不在取值表、码共用文字时报错。"""
        self.assertEqual(self.events('state == 1', dtype='enum'), self.events('state == "charging"', dtype='enum'))
        self.assertIn('state code 5 is not in the value table of state', self.error('state == 5', dtype='enum'))
        text = self.error('state == 1', dtype='enum', values='0 "idle" 1 "charging" 2 "charging"')
        self.assertIn('shares the text', text)
        self.assertIn('enum_code(state) == 1', text)

    def test_text_must_match_exactly(self):
        """大小写、末尾空格、全角字母都不算相同：报错并指出取值表写法；完全不同的文字列出可选项。"""
        for condition in ('state == "Charging"', 'state == "charging "', 'state == "ｃｈａｒｇｉｎｇ"'):
            for dtype in (None, 'enum'):
                with self.subTest(condition=condition, dtype=dtype):
                    self.assertIn("the value table writes it as 'charging'", self.error(condition, dtype=dtype))
        text = self.error('state == "running"')
        self.assertIn("the value table has no text 'running'", text)
        self.assertIn("'idle'", text)

    def test_invalid_text_and_ordering(self):
        """取值表标为Invalid的码默认按无效处理：写这段文字报错；文字比大小报错。"""
        self.assertIn('treated as invalid', self.error('state == "Invalid"', values='0 "idle" 1 "charging" 255 "Invalid"'))
        self.assertIn('state text can only be compared with == or !=', self.error('state > "idle"'))

    def test_quotes_choose_text_or_code(self):
        """取值表0 "1"、1 "0"（码与文字交叉）：带引号按文字选码0，不带引号按码1；带引号的写法在检查报告中提醒；
        取值表没有文字"1"时报错并提示去掉引号。数值信号与枚举信号相同。"""
        values = '0 "1" 1 "0"'
        for dtype in (None, 'enum'):
            with self.subTest(dtype=dtype):
                self.assertEqual(self.events('state == "1"', values=values, dtype=dtype), [(0.0, 0.1), (0.2, 0.4)])
                self.assertEqual(self.events('state == 1', values=values, dtype=dtype), [(0.1, 0.2)])
                warnings = validate_analysis_plan(AnalysisPlan.from_dict(self.config('state == "1"', values=values, dtype=dtype))).warnings
                self.assertTrue(any('rules[0].condition' in item and "text '1' is state code 0, not state code 1" in item for item in warnings), warnings)
                warnings = validate_analysis_plan(AnalysisPlan.from_dict(self.config('state == 1', values=values, dtype=dtype))).warnings
                self.assertFalse(any('对应状态码' in item for item in warnings), warnings)
        # 码与文字一致（0 "0"、1 "1"）时两种写法相同，不提醒。
        same = '0 "0" 1 "1"'
        self.assertEqual(self.events('state == "1"', values=same), self.events('state == 1', values=same))
        warnings = validate_analysis_plan(AnalysisPlan.from_dict(self.config('state == "1"', values=same))).warnings
        self.assertFalse(any('对应状态码' in item for item in warnings), warnings)
        self.assertIn('remove the quotes and write the number 1', self.error('state == "1"'))

    def test_signal_without_value_table(self):
        """内存来源的数值信号没有取值表：写文字报错并提示写数字。"""
        config = dict(config_version=4, dataset=dict(name='state_labels'),
                      sources=[dict(name='mem', source_type='memory', rows=[dict(time='0s', values=dict(x=1))])],
                      signals=[dict(name='x', source='mem', field='x', dtype='int64', unit='1', valid_for='1s')],
                      rules=[dict(name='r', rule_type='condition_duration', condition='x == "on"')])
        with self.assertRaises(PlanValidationError) as caught:
            AnalysisPlan.from_dict(config)
        self.assertIn('x has no value table', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
