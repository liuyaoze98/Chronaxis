"""真实CLI默认说明与显式机器报告；验证叙述依据及无数据读取，不用快照自证正确。"""

from workspace_fixtures import test_directory
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ruamel.yaml import YAML
from chronaxis import load_analysis_plan,AnalysisRunner
from chronaxis.analysis_cli import run_static
from chronaxis.configuration.explanation import explanation_text,time_text
from test_analysis_plan import config_fixture
from test_cli_static import static_configuration
from test_plan_message_calculations import legacy_config

ROOT=Path(__file__).resolve().parents[2]


class ConfigurationTextTests(unittest.TestCase):
    """独立work内保存配置，公开模块命令从不同cwd执行。"""

    def setUp(self):
        """保存有单位/规则/计算的合成YAML。参数: 无。返回: None。异常: IO。"""
        self.root=Path(test_directory(self,prefix='configuration-text-',dir='work')).resolve()
        self.path=self.root/'plan.yaml'
        self.write(config_fixture())

    def write(self,data):
        """写独立YAML夹具。参数: 原生配置。返回: None。异常: 格式/IO。"""
        yaml=YAML(typ='safe',pure=True)
        with self.path.open('w',encoding='utf-8') as handle:
            yaml.dump(data,handle)

    def command(self,*arguments):
        """实际-m运行。参数: CLI参数。返回: CompletedProcess。异常: IO/超时。"""
        # 测试按UTF-8读取输出；显式要求子进程UTF-8输出，不依赖启动终端是否设置PYTHONIOENCODING（BUG-ENV-005）。
        return subprocess.run([sys.executable,'-B','-m','chronaxis',*map(str,arguments)],cwd=self.root,
            env=dict(os.environ,PYTHONIOENCODING='utf-8'),capture_output=True,text=True,encoding='utf-8',timeout=60)

    def test_default_cli_explains_inputs_semantics_defaults_and_override(self):
        """普通人读入口直接说明有效期/统计口径和未核实项。参数: 无。返回: None。异常: 断言。"""
        config=config_fixture()
        config['outputs']={'tables':'jsonl'}
        config['calculations'].append(dict(name='average',operation='sample_mean',scope='session',expr='current'))
        self.write(config)
        completed=self.command('explain',self.path,'--backend','reference')
        self.assertEqual(completed.returncode,0,completed.stderr)
        self.assertEqual(completed.stderr,'')
        for text in ('current ← table.raw.current','expire time valid_for=2s','held for at least 1s',
                     'each event active','each window activity_context','each valid sample has the same weight',
                     'weighted by valid duration','result table format=jsonl (set in config)',
                     'backend=reference (set on the command line)','detailed trace=off (default)',
                     'did not read any log','gaps are not filled with zero','A fixed gap or DBC period does not extend'):
            self.assertIn(text,completed.stdout)
        self.assertFalse(completed.stdout.startswith('{'))
        checked=self.command('validate',self.path)
        self.assertEqual(checked.returncode,0,checked.stderr)
        self.assertIn('Static check passed',checked.stdout)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()),['plan.yaml'])

    def test_json_success_and_error_have_explicit_machine_contract(self):
        """JSON成功报告沿公共字段，错误包含来源字段/行列/修正，退出仍2或1。参数: 无。返回: None。异常: 断言。"""
        valid=self.command('validate',self.path,'--format','json')
        self.assertEqual(valid.returncode,0,valid.stderr)
        self.assertTrue(json.loads(valid.stdout)['execution_ready'])
        config=config_fixture();config['signals'][0]['valid_for']='0ns';self.write(config)
        bad=self.command('validate',self.path,'--format','json')
        self.assertEqual(bad.returncode,2,bad.stderr)
        self.assertEqual(bad.stderr,'')
        diagnostic=json.loads(bad.stdout)
        self.assertFalse(diagnostic['valid'])
        error=diagnostic['errors'][0]
        self.assertEqual((error['code'],error['path'],error['object_name']),
            ('invalid_duration','$.signals[0].valid_for','signal current'))
        self.assertEqual(error['source'],str(self.path))
        self.assertGreater(error['line'],0);self.assertGreater(error['column'],0)
        self.assertIn('1s',error['hint'])
        human=self.command('validate',self.path)
        self.assertEqual(human.returncode,2)
        self.assertEqual(human.stdout,'');self.assertIn('signal current',human.stderr)
        missing=self.command('explain',self.root/'missing.yml','--format','json')
        self.assertEqual(missing.returncode,1)
        self.assertEqual(json.loads(missing.stdout)['errors'][0]['code'],'load_error')

    def test_text_static_path_never_opens_declared_csv_or_creates_output(self):
        """静态入口只读配置及随软件提供的规范，不读取日志。参数: 无。返回: None。异常: 断言。"""
        self.write(static_configuration())
        original=Path.open;opened=[]
        from chronaxis.planning import diagnostic_collection
        diagnostic_collection.schema_validator.cache_clear()
        package=Path(diagnostic_collection.__file__).resolve().parents[1]
        schemas={package/'schemas'/'analysis.schema.json',
                 package.parents[1]/'Docs/Schema/analysis.schema.json'}
        def only_configuration(path,*args,**kwargs):
            """允许冷启动只读规范。参数: 路径/参数。返回: FD。异常: 数据读取或写入断言。"""
            self.assertIn(args[0] if args else kwargs.get('mode','r'), ('r','rt','rb'))
            self.assertTrue(path==self.path or path in schemas, str(path))
            if path==self.path:
                opened.append(path)
            return original(path,*args,**kwargs)
        for command in ('validate','explain'):
            output=io.StringIO()
            args=SimpleNamespace(plan=self.path,command=command,backend=None,process_count=None,format='text')
            with patch.object(Path,'open',only_configuration),redirect_stdout(output),\
                 patch.object(AnalysisRunner,'run',side_effect=AssertionError('静态不得运行')):
                self.assertEqual(run_static(args),0)
            self.assertIn('did not read any log',output.getvalue())
        self.assertEqual(opened,[self.path,self.path])

    def test_current_scenarios_and_message_accumulation_explain_real_fields(self):
        """九个已存在场景和逐消息计划均可说明，开始结束初始开关从真实规格读取。参数: 无。返回: None。异常: 断言。"""
        names=('analysis_plan.json','command_response_plan.json','presets_plan.json','stability_plan.json',
            'start_end_plan.json','threshold_excursion_plan.json','window_delta_plan.json',
            'm3_text_input/asc-plan.json','m3_text_input/csv-plan.json')
        for name in names:
            with self.subTest(name=name):
                plan=load_analysis_plan(ROOT/'examples'/name)
                with patch.object(Path,'open',side_effect=AssertionError('说明不能读文件')):
                    text=explanation_text(plan,AnalysisRunner().explain(plan))
                self.assertIn(plan.dataset.dataset_id,text)
                self.assertIn('Static check passed',text)
                for source in plan.sources:self.assertIn(source.name,text)
                for rule in plan.rules:
                    if rule.start_end is not None:
                        line=next(line for line in text.splitlines() if line.startswith('  '+rule.rule_id+': '))
                        self.assertIn('trigger on the first known condition='+('on' if rule.start_end.emit_initial else 'off'),line)
        from chronaxis import AnalysisPlan
        plan=AnalysisPlan.from_dict(legacy_config())
        text=explanation_text(plan,AnalysisRunner().explain(plan))
        self.assertIn('Per-message totals',text)
        self.assertIn('not multiplied by a time interval',text)
        self.assertEqual(time_text(1000000001),'1000000001ns')
        self.assertEqual(time_text(-1500000),'-1500us')

    def test_every_built_in_operation_is_explained(self):
        """计数、方差、标准差、RMS和分位数都有说明，表里没有的运算写运算名而不中断（BUG-EXPLAIN-001）。参数: 无。返回: None。异常: 断言。"""
        from dataclasses import replace
        from chronaxis import AnalysisPlan
        from chronaxis.configuration.explanation import OPERATIONS
        from chronaxis.core.counts_v4 import COUNT_OPERATIONS
        from chronaxis.core.moments import MOMENTS
        from chronaxis.core.quantiles import SAMPLE_QUANTILES
        # 计划解析接受的内置运算都要在说明表里；以后新增运算而漏写说明时，这一项先失败。
        built_in=('select','sample_minimum','sample_maximum','sample_mean','min_time','max_time','time_weighted_mean',
            'duration','integral',*COUNT_OPERATIONS,*MOMENTS,*SAMPLE_QUANTILES)
        self.assertEqual(set(built_in)-set(OPERATIONS),set())
        config=config_fixture()
        # 原夹具只有五种运算；这里补上此前会让说明中断的十二种，对象计数分别指向点事件规则、活动规则和窗口。
        config['calculations'].extend([
            {'name':'n_current','operation':'sample_count','expr':'current'},
            {'name':'n_edges','operation':'point_event_count','rule':'alarm_edge'},
            {'name':'n_active','operation':'activity_count','rule':'active'},
            {'name':'n_segments','operation':'segment_count','window':'activity_context'},
            {'name':'var_s','operation':'sample_variance','expr':'current','ddof':1},
            {'name':'std_s','operation':'sample_stddev','expr':'current'},
            {'name':'rms_s','operation':'sample_rms','expr':'current'},
            {'name':'var_t','operation':'time_variance','expr':'current'},
            {'name':'std_t','operation':'time_stddev','expr':'current'},
            {'name':'rms_t','operation':'time_rms','expr':'current'},
            {'name':'p95','operation':'sample_quantile','expr':'current','q':0.95},
            {'name':'median','operation':'sample_median','expr':'current'}])
        plan=AnalysisPlan.from_dict(config)
        text=explanation_text(plan,AnalysisRunner().explain(plan))
        # 每行以“两个空格+计算名+冒号”开头；只比较运算说明这一段，其余设置由别的用例覆盖。
        for expected in ('  n_current: number of valid samples; ',
                '  n_edges: number of point events of rule alarm_edge; ',
                '  n_active: number of activities of rule active; ',
                '  n_segments: number of final segments of window activity_context; ',
                '  var_s: variance of valid samples, ddof=1 (set in config); ',
                '  std_s: standard deviation of valid samples, ddof=0 (default); ',
                '  rms_s: root mean square of valid samples; ',
                '  var_t: variance over valid time (weighted by valid duration), ddof=0 (default); ',
                '  std_t: standard deviation over valid time (weighted by valid duration), ddof=0 (default); ',
                '  rms_t: root mean square over valid time (weighted by valid duration); ',
                '  p95: quantile of valid samples (linear interpolation), q=0.95; ',
                '  median: median of valid samples; '):
            with self.subTest(line=expected):
                self.assertIn(expected,text)
        # 扩展登记的归约不在表里：说明沿用已有的静态报告，只把第一项的运算换成一个表外名称。
        extended=replace(plan,calculations=(replace(plan.calculations[0],operation='plugin_total'),)+plan.calculations[1:])
        self.assertIn('  energy: plugin_total; ',explanation_text(extended,AnalysisRunner().explain(plan)))


if __name__=='__main__':
    unittest.main()
