"""分析报告（chronaxis run）各测试模块共用的例子与读法（HTML-REPORT-01/C）。

2026-12-28 | [school] liuyaoze。
输入: 无。输出: 一份能运行的分析配置与它的文件、运行命令与读结果文件夹的方法、手写的多会话结果。
约束: 只在测试里用；数据是合成的，下面写明了各规则的事件，由数据手算。本模块自己没有测试。

例子里功率（帧里的数乘0.5）各时刻的值：0秒50，1、2秒200，3秒50，4、5、6秒300，7秒50；第二个文件接在20秒：20、21秒200，22秒50，23秒50，24秒200。
功率的有效期是DBC周期1秒的3倍，所以10秒到20秒之间没有有效的功率。
规则high（功率大于100至少1秒）的事件是[1, 3)、[4, 7)、[20, 22)；规则jump（功率由不大于100变成大于100）的时刻是1、4、24秒，20秒前没有有效值，不算。
"""

import csv
import io
import json
import re
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path

from chronaxis.cli import main
from chronaxis.report.run_facts import RunFacts
from report_command_case import STAMP
from report_page_check import ParsedPage, check_offline
from workspace_fixtures import test_directory

DBC = ('VERSION ""\nNS_ :\nBS_:\nBU_: X\nBO_ 512 Inv: 3 X\n SG_ Power : 0|16@1+ (0.5,0) [0|32767.5] "W" X\n SG_ State : 16|8@1+ (1,0) [0|255] "" X\n'
       'VAL_ 512 State 0 "off" 1 "<b>on&" ;\nBA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;\nBA_DEF_DEF_ "GenMsgCycleTime" 0;\nBA_ "GenMsgCycleTime" BO_ 512 1000;\n')
POWERS = {"电压&'.asc": ('08:00:00.000', (50, 200, 200, 50, 300, 300, 300, 50)), 'b.asc': ('08:00:20.000', (200, 200, 50, 50, 200))}
CONFIG = dict(
    config_version=4, dataset=dict(name='pack'),
    sources=[dict(name='bus', paths=list(POWERS), dbc_by_channel={'1': 'x.dbc'})],
    signals=[dict(name='power', field=dict(channel=1, frame_id='0x200', signal='Power')), dict(name='state', field=dict(channel=1, frame_id='0x200', signal='State'), valid_for='1500ms')],
    rules=[dict(name='high', rule_type='condition_duration', condition='power > 100', minimum_duration='1s', duration_comparison='>=', selection_origin='onset'),
           dict(name='jump', rule_type='rising_edge', condition='power > 100'),
           dict(name='never', rule_type='rising_edge', condition='power < 10 and state == "<b>on&"')],
    windows=[dict(name='around', rule='high', pre='500ms', post='500ms')],
    calculations=[dict(name='mean', operation='time_weighted_mean', expr='power', scope='session'), dict(name='energy', operation='integral', expr='power', scope=dict(rule='high')),
                  dict(name='largest', operation='sample_maximum', expr='power', scope=dict(window='around'))],
    outputs=dict(event_report=True, signal_csv=dict(signals=['power'], scope='session')),
    execution=dict(process_count=1))


def without_times(manifest: str) -> dict:
    """去掉运行清单里每次运行都不同的内容。参数: manifest (str): 清单文字。返回: 清单内容，时间后缀换成STAMP，运行编号与起止时刻置空。异常: 无。"""
    document = json.loads(STAMP.sub('STAMP', manifest))
    document['ended_at'] = document['run']['started_at'] = document['run']['run_id'] = None
    return document


class RunReportCase:
    """在临时文件夹里写好例子、运行命令、读出报告。子类同时继承unittest.TestCase。"""

    def setUp(self) -> None:
        """建临时文件夹并写好例子。参数: 无。返回: None。异常: OSError。"""
        self.root = Path(test_directory(self, prefix='report-')).resolve()
        self.output = self.root / 'out 结果'
        (self.root / 'x.dbc').write_text(DBC, encoding='ascii')
        for name, (clock, powers) in POWERS.items():
            lines = [f'{second}.000000 1 200 Rx d 3 {power * 2 % 256:02X} {power * 2 // 256:02X} 01\n' for second, power in enumerate(powers)]
            (self.root / name).write_text(f'date Mon Jan 01 {clock} 2024\nbase hex  timestamps absolute\n' + ''.join(lines), encoding='ascii')
        self.config = self.write('plan 配置.json')

    def write(self, name: str, **changes: object) -> Path:
        """写一份配置。参数: name (str): 文件名；changes (object): 换掉的顶层字段；outputs只换给出的几项。返回: 路径。异常: OSError。"""
        config = deepcopy(CONFIG)
        config['outputs'].update(changes.pop('outputs', {}))
        config.update(changes)
        path = self.root / name
        path.write_text(json.dumps(config, indent=1, ensure_ascii=False), encoding='utf-8')
        return path

    def cli(self, *arguments: object) -> tuple:
        """在本进程里运行命令行。参数: arguments (object): chronaxis后面的参数。返回: (退出码, 标准输出, 错误输出)。异常: 无。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(item) for item in arguments])
        return code, out.getvalue(), err.getvalue()

    def run_plan(self, *extra: object, config: 'Path | None' = None) -> str:
        """运行一份配置，写进self.output。参数: extra (object): 另加的命令行参数；config (Path | None): 配置，省略时用例子。返回: 标准输出。异常: 断言失败，包括命令没有成功。"""
        code, out, err = self.cli('run', config or self.config, '--output', self.output, *extra)
        self.assertEqual((code, err), (0, ''), out)
        return out

    def only(self, pattern: str) -> Path:
        """结果文件夹里符合写法的唯一一个文件。参数: pattern (str): 通配符。返回: Path。异常: 断言失败。"""
        found = list(self.output.glob(pattern))
        self.assertEqual(len(found), 1, f'{pattern}: {[item.name for item in found]}')
        return found[0]

    def set_aside(self, name: str) -> Path:
        """把结果文件夹改名，好让下一次写到同一个位置。参数: name (str): 新名字。返回: 新位置。异常: OSError。"""
        return self.output.rename(self.root / name)

    def report(self) -> tuple:
        """读结果文件夹里的报告。参数: 无。返回: (页面文字, ParsedPage)。异常: 断言失败，包括页面不能离线打开。"""
        text = self.only('run_report_*.html').read_text(encoding='utf-8')
        return text, check_offline(self, text)

    def table(self, name: str, folder: 'Path | None' = None) -> list:
        """读一张可读结果表。参数: name (str): 文件名里时间后缀之前的部分；folder (Path | None): 结果文件夹，省略时为self.output。返回: 各行的格子列表，第一行是表头。异常: OSError。"""
        path, = (folder or self.output).glob(name + '_*.csv')
        with path.open(encoding='utf-8-sig', newline='') as handle:
            return list(csv.reader(handle))


def facts_table(text: str, key: str) -> dict:
    """取页面里一块的“标签 值”各行。参数: text (str): 页面；key (str): 块的锚点。返回: {标签: 值}，值分几行时以' | '相连。异常: KeyError以外无；没有这一块时为空。"""
    found = re.search(rf'<section id="{key}">.*?</section>', text, re.S)
    rows = re.findall(r'<th scope="row">(.*?)</th><td[^>]*>(.*?)</td>', found[0], re.S) if found else []
    return {ParsedPage(name).texts[0][1]: ' | '.join(''.join(word for _, word in ParsedPage(part).texts) for part in value.split('<br>')) for name, value in rows}


def bare_facts(**changes: object) -> RunFacts:
    """一份什么都没有的事实，给直接构造的结果用。参数: changes (object): 换掉的字段。返回: RunFacts。异常: TypeError为没有的字段。"""
    return RunFacts((), (), (), (), (), (), (), (), None, 0).replace(**changes)
