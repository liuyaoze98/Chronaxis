"""validate与explain的报告测试共用的配置（HTML-REPORT-01/D2）。

2026-12-28 | [school] liuyaoze。
输入: 无。输出: 一份能运行的配置与它用到的文件，或改错几处之后的配置，写在测试的临时文件夹里。
约束: 只在测试里用；内容是合成的，各测试的预期由配置里写的数手算或直接对照。
"""

from copy import deepcopy
import json
from pathlib import Path

from report_static_case import StaticReportTests

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: X\nBO_ 512 Inv: 3 X\n SG_ Power : 0|16@1+ (0.5,0) [0|32767.5] "W" X\n SG_ State : 16|8@1+ (1,0) [0|255] "" X\n'
       'VAL_ 512 State 0 "off" 1 "on" ;\nBA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;\nBA_DEF_DEF_ "GenMsgCycleTime" 0;\nBA_ "GenMsgCycleTime" BO_ 512 1000;\n')
LOG = 'date Mon Jan 01 {} 2024\nbase hex  timestamps absolute\n0.000000 1 200 Rx d 3 E8 03 01\n1.000000 1 200 Rx d 3 F4 01 00\n'
CONFIG = dict(
    config_version=4, dataset=dict(name='pack', entity='bench_7'),
    sources=[dict(name='bus', paths=['a.asc', 'b.asc'], dbc_by_channel={'1': 'x.dbc'})],
    signals=[dict(name='power', field=dict(channel=1, frame_id='0x200', signal='Power'), valid_for='2500ms'), dict(name='state', field=dict(channel=1, frame_id='0x200', signal='State'))],
    derived=dict(twice=dict(expr='power * 2')),
    rules=[dict(name='high', rule_type='condition_duration', condition='power > 100 and elapsed >= 3', minimum_duration='1250ms', duration_comparison='>=', selection_origin='onset'), dict(name='start', rule_type='rising_edge', condition='twice > 321')],
    windows=[dict(name='around', rule='high', pre='6s', post='7s')],
    calculations=[dict(name='mean', operation='sample_mean', expr='twice', scope='session'), dict(name='longest', operation='time_weighted_mean', expr='power', scope=dict(rule='high'))],
    execution=dict(process_count=2, batch_rows=4321))


class PlanReportTests(StaticReportTests):
    """在共同规则之外，提供写配置与文件的方法。"""

    page_module = 'chronaxis.report.check_page'

    def prepare(self) -> None:
        """写好配置、两个ASC与DBC。参数: 无。返回: None。异常: OSError。"""
        (self.root / 'x.dbc').write_text(DBC, encoding='ascii')
        for name, clock in (('a.asc', '08:00:00.000'), ('b.asc', '08:00:10.000')):
            (self.root / name).write_text(LOG.format(clock), encoding='ascii')
        self.config = self.write('plan 配置.json', CONFIG)

    def write(self, name: str, config: 'dict | str') -> Path:
        """写一份配置。参数: name (str): 文件名；config (dict | str): 配置，或者现成的文字。返回: 路径。异常: OSError。"""
        path = self.root / name
        path.write_text(config if type(config) is str else json.dumps(config, indent=1, ensure_ascii=False), encoding='utf-8')
        return path

    def odd(self, **more: object) -> Path:
        """文件名、DBC取值表与条件里的状态文字带<、&、引号与中文的配置；各种名称与单位不许用这些字符，不用试。

        参数: more (object): 换掉的顶层字段。返回: 路径。异常: OSError。
        """
        (self.root / 'x.dbc').write_text(DBC.replace('"on"', '"<b>on&"'), encoding='ascii')
        (self.root / 'a.asc').rename(self.root / "电压&'.asc")
        config = deepcopy(CONFIG)
        config['sources'][0]['paths'][0] = "电压&'.asc"
        config['rules'][0]['condition'] = 'power < 100 and state == "<b>on&"'
        return self.write('odd.json', dict(config, **more))

    def broken(self) -> Path:
        """改错三处的配置：不认识的字段、给错的有效期、不认识的运算；它们有错时，规则、窗口等依赖它们的部分还查不了。参数: 无。返回: 路径。异常: OSError。"""
        config = deepcopy(CONFIG)
        config['dataset']['nmae<&'] = 'x'
        config['signals'][0]['valid_for'] = -5
        config['calculations'][0]['operation'] = 'avg'
        return self.write('bad.json', config)
