"""独立标准验证器离线读取三规范，检查字段说明、引用及实际缺省行为的一致性。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator
from referencing import Registry,Resource
from chronaxis import AnalysisPlan,load_analysis_plan
from test_analysis_plan import config_fixture

ROOT=Path(__file__).resolve().parents[2]
SCHEMAS=ROOT/'Docs'/'Schema'


def nodes(value):
    """枚举规范对象，不读取任何引用。参数: 原生规范。返回: dict迭代器。异常: 无。"""
    if isinstance(value,dict):
        yield value
        for item in value.values():yield from nodes(item)
    elif isinstance(value,list):
        for item in value:yield from nodes(item)


class ConfigurationSchemaTests(unittest.TestCase):
    """只注册三个当前本地文件，未知引用即失败；不能靠网络或旧版本补齐。"""

    @classmethod
    def setUpClass(cls):
        """读三规范并建立离线注册表。参数: 无。返回: None。异常: 标准验证或文件错误。"""
        cls.documents={name:json.loads((SCHEMAS/name).read_text(encoding='utf-8')) for name in
            ('analysis.schema.json','batch-v1.schema.json','definitions.schema.json')}
        registry=Registry()
        for name,value in cls.documents.items():
            Draft202012Validator.check_schema(value)
            registry=registry.with_resource((SCHEMAS/name).as_uri(),Resource.from_contents(value))
        cls.validators={name:Draft202012Validator({'$ref':(SCHEMAS/name).as_uri()},registry=registry)
            for name in cls.documents}

    def test_all_property_enum_and_constant_declarations_are_explained(self):
        """每个实际属性与选择分支都有说明，避免只解释顶层或漏重复分支。参数: 无。返回: None。异常: 断言。"""
        count=0
        for name,document in self.documents.items():
            for node in nodes(document):
                for key,property_ in node.get('properties',{}).items():
                    self.assertGreaterEqual(len(property_.get('description','')),10,(name,key))
                    count+=1
                if 'enum' in node or 'const' in node:
                    self.assertTrue(node.get('description'),(name,node))
                if '$ref' in node:
                    self.assertFalse(node['$ref'].startswith(('urn:','http:','https:')),node['$ref'])
        # 754项含进程数及三个文件来源的归并声明；FIX-TIME-01增加ASC/混合来源文件项的start（8处）、
        # reader.trigger_block_time（2处）与纯BLF的absolute时区（1处）。每个引用节点仍单独检查说明。
        # FIX-INVALID-01在单个信号与信号组子信号各增加invalid_raw_codes与dbc_invalid（共4处），758项；
        # PRESET-CHARGE-02新增充电预设版本2分支：名称、版本、角色绑定及其三个角色、参数对象及其13个参数、预设类型，共21项，779项。
        # FIX-RIGID-01：故障上下文、请求响应、超阈值三种预设各新增版本2分支（复制版本1全部项并加新参数），file_merge增加auto，共814项。
        # PRESET-ONE-01：预设没有版本，每种只保留一个分支（去掉version与版本1分支）；充电预设mode_value可写单值或列表，共764项。
        # EXPORT-SPLIT-01：outputs.can_frames新增split（1处），765项。FRAME-CONVERT-01：新增name（1处），766项。
        # CAN-TOOLS-01：outputs.can_frames新增filter及其ids、exclude_ids、channels（4处），770项。
        # BIT-SIGNAL-01：信号定位对象（通用的与CAN来源专用的两份）和信号组子项各新增bits及其9个键（每处10项，共30项），800项。
        # TRANSITION-01：规则新增transition分支——名称、类型、两个条件、两个无报文信号、两个保持时长、interval共9项，
        # 加上interval三种写法里的6项（与其他规则分支相同），共15项，815项。
        # EVENT-REPORT-01：outputs新增event_report（1处），816项。
        # TIME-COND-01：有条件字段的8种规则（window_delta以外）各新增time_source（8处），824项。
        # CAN-TOOLS-03/C2：outputs.can_frames新增edits、fix_counter_checksum、protection；edits一项里field（含bits及其9个键，共17项）、
        # signal、value、raw、when及其rule、window共24项，protection一项里10个键，共37项，861项。
        # CAN-TOOLS-04/B1：四处bits各新增bit（共4处），865项。
        # CAN-TOOLS-04/D1：edits一项里新增choices、points、table、columns、signals、wave、apply、connect、outside、overflow、origin、repeat、period（13项）；
        # signals的一项8个键与它的bits里10个键（18项）；wave的六种写法（sine 5、pulse 6、saw 6、exp 4、noise两种各4，29项），925项。
        # CAN-TOOLS-04/D2：edits一项里新增from（1项），926项。
        # CAN-TOOLS-04/B4：edits一项里新增values（1项），927项。
        # MF4-01/A5：来源新增can_mdf一种（与can_asc相同，少读取器里version、encoding、trigger_block_time三项），32项，959项。
        # MF4-01/C：新增signal_mdf来源（自己的时间、文件与说明字段）、测量信号的field（group与channel，通用一份、只有测量来源时一份），
        # “单位与状态表必填”的条件移到顶层，共增加37项，1007项。
        # HTML-REPORT-01/C1：outputs新增html_report（1项），1008项。
        # HTML-REPORT-01/E5：html_report可以写成一段，新增curves、extra_signals、pre、post（4项），1012项。
        self.assertEqual(count,1012)

    def test_current_analysis_examples_and_all_three_local_references_validate(self):
        """有效分析、批量和共享定义都能离线标准校验；被引用的当前结构确实生效。参数: 无。返回: None。异常: 断言/引用错误。"""
        analysis=self.validators['analysis.schema.json']
        analysis.validate(config_fixture())
        names=('analysis_plan.json','command_response_plan.json','presets_plan.json','stability_plan.json',
            'start_end_plan.json','threshold_excursion_plan.json','window_delta_plan.json',
            'm3_text_input/asc-plan.json','m3_text_input/csv-plan.json')
        for name in names:
            with self.subTest(name=name):
                path=ROOT/'examples'/name
                analysis.validate(json.loads(path.read_text(encoding='utf-8')))
                load_analysis_plan(path)
        self.validators['batch-v1.schema.json'].validate(dict(batch_version=1,jobs=[dict(name='task',plan='analysis.yml')]))

    def test_annotations_do_not_write_defaults_and_match_actual_plan_defaults(self):
        """default是说明而非回填，核已实现的资源/输出/信号及规则缺省。参数: 无。返回: None。异常: 断言。"""
        config=config_fixture();before=deepcopy(config)
        self.validators['analysis.schema.json'].validate(config)
        self.assertEqual(config,before)
        plan=AnalysisPlan.from_dict(config)
        props=self.documents['analysis.schema.json']['properties']
        for key in ('backend','batch_rows','memory_budget_bytes','result_buffer_rows','partial_policy','spool_quota_bytes','on_budget_exceeded'):
            self.assertEqual(props['execution']['properties'][key]['default'],getattr(plan.execution,key))
        for key in ('tables','manifest','contributions','signal_csv','can_frames'):
            self.assertEqual(props['outputs']['properties'][key]['default'],getattr(plan.outputs,key))
        signal=plan.signals[0].definition
        for key in ('sample_policy','same_time_policy'):
            self.assertEqual((props['signals']['items']['oneOf'][0]['properties']['conversion']['properties'] if key in ('scale','offset') else props['signals']['items']['oneOf'][0]['properties'])[key]['default'],getattr(signal,key))
        by_rule={r['properties']['rule_type']['const']:r['properties'] for r in props['rules']['items']['oneOf']}
        self.assertTrue(by_rule['start_end']['emit_initial']['default'])
        self.assertFalse(by_rule['rising_edge']['emit_initial']['default'])
        self.assertNotIn('emit_initial',by_rule['condition_duration'])
        # 系数由源/目标单位推导，不能用schema默认值提前填成显式恒等转换。
        for key in ('scale','offset'):
            self.assertNotIn('default',props['signals']['items']['oneOf'][0]['properties']['conversion']['properties'][key])
        # 条件继承不能伪装成统一固定默认值；input_unit省略也不应填写null。
        self.assertNotIn('default',props['calculations']['items']['properties']['partial_policy'])
        self.assertNotIn('default',props['signals']['items']['oneOf'][0]['properties']['conversion']['properties']['input_unit'])
        for document in self.documents.values():
            for node in nodes(document):
                if 'default' in node:self.assertTrue(Draft202012Validator(node).is_valid(node['default']),node)
                for example in node.get('examples',[]):self.assertTrue(Draft202012Validator(node).is_valid(example),node)

    def test_contextual_fields_explain_different_meanings(self):
        """同名offset/window/start按所属对象说明，partial长度政策不冒充额外解码。参数: 无。返回: None。异常: 断言。"""
        props=self.documents['analysis.schema.json']['properties']
        self.assertIn('数值',props['signals']['items']['oneOf'][0]['properties']['conversion']['properties']['offset']['description'])
        clock=props['sources']['items']['oneOf'][0]['properties']['time']['oneOf'][0]
        self.assertIn('时间',clock['properties']['offset']['description'])
        rule=next(item for item in props['rules']['items']['oneOf'] if item['properties']['rule_type']['const']=='window_delta')
        self.assertIn('回看窗口长度',rule['properties']['window']['description'])
        self.assertIn('点规则',props['sequences']['items']['properties']['start']['description'])
        self.assertIn('DLC',props['sources']['items']['oneOf'][2]['properties']['reader']['properties']['decode_policy']['description'])


if __name__=='__main__':
    unittest.main()
