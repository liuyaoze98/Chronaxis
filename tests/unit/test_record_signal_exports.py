"""信号导出在同次读取在线写出，只有最后一组临时保留。"""

from configuration_fixtures import current_fixture
import csv,json
from pathlib import Path
from published_paths import published_file, export_root
from uuid import uuid4
import unittest
from unittest.mock import patch
from chronaxis import AnalysisRunner,AnalysisPlan,validate_analysis_plan
import test_record_runner as raw_cases
from test_window_delta_runner import delta_config

class RecordSignalExportTests(unittest.TestCase):
    """三格式、两后端及解析信号输出保原值/质量，末端不补假采样。"""
    setUp=raw_cases.RecordRunnerTests.setUp
    asc=raw_cases.RecordRunnerTests.asc
    csv=raw_cases.RecordRunnerTests.csv
    blf=raw_cases.RecordRunnerTests.blf
    fixtures=raw_cases.RecordRunnerTests.fixtures
    plan=raw_cases.RecordRunnerTests.plan

    def rows(self,result):
        """发布一次并读有限信号表。参数: 完成结果。返回: 文件行字典。异常: 原I/O错。"""
        path=self.root/uuid4().hex;published=result.write(path)
        records=[json.loads(line) for line in (published_file(published,'exports.jsonl')).read_text(encoding='utf-8').splitlines()]
        output=next(r for r in records if r['export_type']=='signal_csv')
        root=export_root(published)/output['directory']
        data={}
        for name in ('original.csv','resampled.csv'):
            if (root/name).exists():
                with (root/name).open(encoding='utf-8',newline='') as f:data[name]=list(csv.DictReader(f))
        return data,records

    def test_three_formats_mixed_frames_and_calculations(self):
        """一遍输入同时算能量、写原帧和信号；信号只含所选电流。参数: 无。返回: None。异常: 断言失败。
        分析范围写到0.3秒：ASC与CSV的0.3秒帧恰在终点，不写；BLF的经浮点换算为0.29999995秒，在范围内，是最后一条记录，也写出（SIGNAL-END-01）。"""
        for kind,path in self.fixtures().items():
            def edit(raw):
                raw['outputs']['signal_csv']={'signals':['current']}
                raw['outputs']['can_frames']={'source':raw['sources'][0]['name'],'format':'asc', 'name': 'frames'}
            plan=self.plan(kind,path,'fixed',edit)
            self.assertTrue(validate_analysis_plan(plan).execution_ready)
            with AnalysisRunner().run(plan,self.root/uuid4().hex) as result:
                data,records=self.rows(result)
                self.assertEqual([r['export_type'] for r in records],['signal_csv','can_frames'])
                self.assertEqual([r['value'] for r in data['original.csv']],['10.0','12.0']+['20.0']*(kind=='can_blf'))
                self.assertTrue(all(r['signal']=='current' for r in data['original.csv']))
                self.assertEqual(len(list(result.iter_calculations())),2)

    def test_session_export_includes_the_last_update(self):
        """整会话导出到最后一条记录为止，这一刻的更新也写出；分析范围写的终点不晚于它时仍不含终点（SIGNAL-END-01）。
        参数: 无。返回: None。异常: 断言失败。
        依据: 三帧在0、0.12、0.3秒，电流10、12、20 A。不写分析范围、或写到0.5秒时三次更新都写出；恰好写到0.3秒时不含0.3秒那一次。
        BLF的0.3秒经读取库浮点换算为0.29999995秒，落在范围内，是最后一条记录，也写出。两个后端相同。
        """
        for kind,path in self.fixtures().items():
            for domain,last in ((None,True),('0.5s',True),('0.3s',kind=='can_blf')):
                def edit(raw):
                    raw['outputs']['signal_csv']={'signals':['current']}
                    if domain is None:raw['dataset'].pop('domain')
                    else:raw['dataset']['domain']['end']=domain
                plan=self.plan(kind,path,'fixed',edit)
                for backend in ('reference','numpy'):
                    with self.subTest(kind=kind,domain=domain,backend=backend):
                        with AnalysisRunner(backend).run(plan,self.root/uuid4().hex) as result:
                            data,_=self.rows(result)
                        rows=data['original.csv']
                        self.assertEqual([r['value'] for r in rows],['10.0','12.0']+['20.0']*last)
                        self.assertEqual([round(int(r['time_ns'])/1e9,3) for r in rows],[0,.12]+[.3]*last)

    def test_export_only_linear_online_and_ttl(self):
        """所选信号不进入计算最新值仓；既有离线插值使用端点/间隔政策，保缺失标记。"""
        from chronaxis.execution.record_signal_export import RecordSignalExport
        original=RecordSignalExport.observe;max_pending=[]
        def inspect(owner,group):
            result=original(owner,group);max_pending.append(len(owner._pending));return result
        for backend in ('reference','numpy'):
            raw=delta_config();raw.update(config_version=4)
            raw['rules']=[];raw['outputs']['signal_csv']={'signals':['voltage'],'resampling':{'continuous':['voltage'],'period':'1ns','max_gap':'3ns'}}
            with patch.object(RecordSignalExport,'observe',inspect),patch('chronaxis.execution.record_session_calculations.LatestSignalState',side_effect=AssertionError('纯导出不需要最新值仓')):
                with AnalysisRunner(backend).run(AnalysisPlan.from_dict(current_fixture(raw)),self.root/uuid4().hex) as result:
                    data,records=self.rows(result)
                    self.assertNotIn('original.csv',data)
                    values={int(row['time_ns']):row for row in data['resampled.csv']}
                    self.assertEqual(values[3]['value'],'2.5')
                    self.assertEqual(values[3]['status'],'estimated')
                    self.assertEqual(values[13]['reason'],'missing_right')
                    self.assertNotIn(14,values)
            self.assertLessEqual(max(max_pending),1)

    def test_empty_single_and_cancel(self):
        """空输入写空表；只有一条记录时它就是最后一条记录，照常写出（SIGNAL-END-01）；实际写出后取消必须回收费用。
        参数: 无。返回: None。异常: 断言失败。"""
        from chronaxis.results.signal_exports import SignalCSVWriter
        for rows,written in (([],[]),([{'time':'0ns','values':{'voltage':3}}],[('0','3')])):
            raw=delta_config();raw.update(config_version=4);raw['rules']=[]
            raw['sources'][0]['rows']=rows;raw['outputs']['signal_csv']={'signals':['voltage']}
            with AnalysisRunner().run(AnalysisPlan.from_dict(current_fixture(raw)),self.root/uuid4().hex) as result:
                data,_=self.rows(result);self.assertEqual([(r['time_ns'],r['value']) for r in data['original.csv']],written)
        raw=delta_config();raw.update(config_version=4);raw['outputs']['signal_csv']={'signals':['voltage']}
        original=SignalCSVWriter.push;budgets=[]
        def cancel(owner,sample):
            budgets.append(owner._budget);original(owner,sample);raise KeyboardInterrupt('synthetic signal write cancel')
        with patch.object(SignalCSVWriter,'push',cancel):
            with self.assertRaises(KeyboardInterrupt):AnalysisRunner().run(AnalysisPlan.from_dict(current_fixture(raw)),self.root/uuid4().hex)
        self.assertTrue(budgets);self.assertTrue(all(b.ram_bytes==0 for b in budgets))

    def test_segment_export_only_requested_samples(self):
        """按周期窗口回读电流两行；必要样本仓不保存未请求电压或另一个时间轴。"""
        from chronaxis.execution.record_export_samples import RecordExportSamples
        original=RecordExportSamples.append;names=[]
        def observe(owner,sample):
            names.append(sample.name);return original(owner,sample)
        for kind,path in self.fixtures().items():
            def edit(raw):
                raw['rules']=[dict(name='edge',rule_type='rising_edge',condition='current>=12')]
                raw['windows']=[dict(name='around',rule='edge',anchor='point',pre='0.1s',post='0.1s')]
                raw['outputs']['signal_csv']={'signals':['current'],'scope':'segments','window':'around'}
            with patch.object(RecordExportSamples,'append',observe):
                with AnalysisRunner().run(self.plan(kind,path,'fixed',edit),self.root/uuid4().hex) as result:
                    data,records=self.rows(result)
                    self.assertEqual([r['value'] for r in data['original.csv']],['10.0','12.0'])
                    segment,=result.iter_segments();self.assertEqual(records[0]['segment_id'],segment.segment_id)
        self.assertEqual(set(names),{'current'})

    def test_sample_history_enum_uint64_and_truncation(self):
        """枚举仅存编码、uint64不经float；短读明确失败，不输出前缀成功。"""
        from chronaxis.execution.record_export_samples import RecordExportSamples
        from chronaxis.core.binding import SignalDefinition
        from chronaxis.core.models import SourceRef,Interval
        from chronaxis.core.numeric import ScalarValue
        from chronaxis.core.types import SignalDType as D,QualityFlag as Q
        from chronaxis.execution.history_records import HistorySample
        from chronaxis.results.budget import ResourceBudget
        definitions=(SignalDefinition('state','bus','state',D.ENUM,'1',10,choices=((0,'off'),(1,'scope'))),
                     SignalDefinition('counter','bus','counter',D.UINT64,'1',10))
        budget=ResourceBudget();owner=RecordExportSamples(budget,self.root,definitions,'session')
        self.addCleanup(owner.close)
        for t,index,physical,value in ((0,0,1,ScalarValue('scope',D.ENUM,labels=('off','scope'))),
              (1,1,2**64-1,ScalarValue(2**64-1,D.UINT64)),(2,0,0,ScalarValue(None,D.ENUM,False,Q.MISSING,('off','scope')))):
            d=definitions[index]
            owner.append(HistorySample(0,d.name,t,t,physical,value,d.unit,SourceRef('session','bus',d.field),False,None))
        actual=list(owner.rows(Interval(0,3)))
        self.assertEqual([s.value.value for s in actual],['scope',2**64-1,None])
        self.assertFalse(actual[-1].value.valid)
        owner._file.truncate(1)
        with self.assertRaisesRegex(ValueError,'not fully read'):list(owner.rows(Interval(0,3)))
        owner.close();self.assertEqual(budget.ram_bytes,0)

    def test_dbc_period_same_three_formats_and_schema(self):
        """DBC100ms在三格式生成同一0/0.1/0.2网格，静态声明不读文件。"""
        from jsonschema import Draft202012Validator
        docs=Path(__file__).resolve().parents[2]/'Docs/Schema'
        doc=json.loads((docs/'analysis.schema.json').read_text(encoding='utf-8'))
        for kind,path in self.fixtures().items():
            raw_seen=[]
            def edit(raw):
                raw['outputs']['signal_csv']={'signals':['current'],'resampling':{'continuous':['current'],'period':{'mode':'dbc'},'max_gap':'1s'}}
                raw_seen.append(raw)
            plan=self.plan(kind,path,'fixed',edit)
            Draft202012Validator(doc).validate(raw_seen[0])
            self.assertEqual(plan.outputs.signal_csv.period_driver,'current')
            self.assertIsNone(plan.outputs.signal_csv.spec.resampling.period_ns)
            for backend in ('reference','numpy'):
                with AnalysisRunner(backend).run(plan,self.root/uuid4().hex) as result:
                    data,_=self.rows(result)
                    rows=data['resampled.csv']
                    self.assertEqual([int(r['time_ns']) for r in rows],[0,100000000,200000000])
                    self.assertAlmostEqual(float(rows[1]['value']),10+2*.1/.12,places=4)
                    # 分析范围写到0.3秒：ASC与CSV的0.3秒帧恰在终点，不用；BLF的落在范围内，是最后一条记录，作右端（BUG-RESAMPLE-004）。
                    self.assertEqual(rows[-1]['reason'],'' if kind=='can_blf' else 'missing_right')

    def test_session_end_update_is_a_right_endpoint(self):
        """整个记录的最后一条就是被重采样信号的更新时，它作最后一段的右端点，自己不写出（BUG-RESAMPLE-004）。
        参数: 无。返回: None。异常: 断言失败。
        依据: 三帧在0、0.12、0.3秒，电流10、12、20 A，DBC周期100毫秒。不写分析范围、或写到0.5秒时，导出范围到最后一条记录0.3秒为止：
        0.1秒由前两帧得10+2×0.1/0.12=11.667，0.2秒由后两帧得12+8×0.08/0.18=15.556，0.3秒是终点、不在网格内。
        分析范围恰好写到0.3秒时仍不含终点，0.2秒缺右端；BLF的0.3秒经读取库浮点换算为0.29999995秒，落在范围内，仍得15.556。
        没有重采样的电压：用到最后一条记录时三次更新都写出（SIGNAL-END-01），否则只写0、0.12秒两次。
        """
        for kind,path in self.fixtures().items():
            for domain,used in ((None,True),('0.5s',True),('0.3s',kind=='can_blf')):
                def edit(raw):
                    raw['outputs']['signal_csv']={'signals':['current','voltage'],'resampling':{'continuous':['current'],'period':{'mode':'dbc'},'max_gap':'1s'}}
                    if domain is None:raw['dataset'].pop('domain')
                    else:raw['dataset']['domain']['end']=domain
                plan=self.plan(kind,path,'fixed',edit)
                for backend in ('reference','numpy'):
                    with self.subTest(kind=kind,domain=domain,backend=backend):
                        with AnalysisRunner(backend).run(plan,self.root/uuid4().hex) as result:
                            data,_=self.rows(result)
                        rows=data['resampled.csv']
                        self.assertEqual([int(r['time_ns']) for r in rows],[0,100000000,200000000])
                        self.assertEqual((rows[0]['status'],rows[1]['status']),('observed','estimated'))
                        self.assertAlmostEqual(float(rows[1]['value']),10+2*.1/.12,places=4)
                        if used:
                            self.assertEqual((rows[2]['status'],rows[2]['reason']),('estimated',''))
                            self.assertAlmostEqual(float(rows[2]['value']),12+8*.08/.18,places=4)
                        else:
                            self.assertEqual((rows[2]['value'],rows[2]['status'],rows[2]['reason']),('','missing','missing_right'))
                        self.assertEqual([(r['signal'],r['value']) for r in data['original.csv']],[('voltage','400.0')]*(3 if used else 2))

    def test_parsed_dbc_and_explicit_null_driver_rejected(self):
        """已解析数据不借其他DBC装成原帧；显式null不是自动选择。"""
        from chronaxis import PlanValidationError
        raw=delta_config();raw.update(config_version=4)
        raw['outputs']['signal_csv']={'signals':['voltage'],'resampling':{'continuous':['voltage'],'period':{'mode':'dbc'},'max_gap':'10ns'}}
        with self.assertRaises(PlanValidationError):AnalysisPlan.from_dict(current_fixture(raw))
        path=self.fixtures()['can_asc']
        def edit(raw):
            raw['outputs']['signal_csv']={'signals':['current'],'resampling':{'continuous':['current'],'period':{'mode':'dbc','driver':None},'max_gap':'1s'}}
        with self.assertRaises(PlanValidationError):self.plan('can_asc',path,'fixed',edit)

    def test_dbc_multi_message_requires_driver_and_bad_cycle_fails_before_read(self):
        """两个不同报文不能自动取某个周期；缺/零周期在首条记录前报错。"""
        from chronaxis import PlanValidationError,AnalysisError
        from chronaxis.execution.record_source_cursor import RecordSourceCursor
        fixtures=self.fixtures()
        def ambiguous(raw):
            raw['signals'][0]['field'].update(frame_id=257)
            raw['outputs']['signal_csv']={'signals':['current','voltage'],'resampling':{'continuous':['current','voltage'],'period':{'mode':'dbc'},'max_gap':'1s'}}
        with self.assertRaisesRegex(PlanValidationError,'several frame periods'):self.plan('can_asc',fixtures['can_asc'],'fixed',ambiguous)
        def explicit(raw):
            ambiguous(raw);raw['outputs']['signal_csv']['resampling']['period']['driver']='current'
        self.assertEqual(self.plan('can_asc',fixtures['can_asc'],'fixed',explicit).outputs.signal_csv.period_driver,'current')
        original=self.dbc.read_text(encoding='utf-8')
        for invalid in ('','BA_ "GenMsgCycleTime" BO_ 256 0;'):
            self.dbc.write_text(original.replace('BA_ "GenMsgCycleTime" BO_ 256 100;',invalid),encoding='utf-8')
            def edit(raw):
                raw['outputs']['signal_csv']={'signals':['current'],'resampling':{'continuous':['current'],'period':{'mode':'dbc'},'max_gap':'1s'}}
            with patch.object(RecordSourceCursor,'peek',side_effect=AssertionError('不应读取首帧')):
                with self.assertRaises(AnalysisError):AnalysisRunner().run(self.plan('can_asc',fixtures['can_asc'],'actual',edit),self.root/uuid4().hex)
