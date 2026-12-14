"""检查说明重写保留编辑器指令、显式null及不同上下文字段含义，并防止整本运行再次失效。

运行本文件执行unittest。多数测试只处理合成字符串；整本检查读取仓库里的手册、下载示例与默认模板，
不写这些文件；报错测试在临时目录里建一个最小的仓库布局再运行，不碰用户文件，也不运行分析。
"""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import unittest
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from ruamel.yaml import YAML
from annotate_manual_examples import ExampleCommentError, main, prepare, render
from manual_example_comments import comment, example_comment


class ExampleComments(unittest.TestCase):
    """用独立预期防止注释工具删除有行为含义的指令或串用字段。"""

    def test_editor_directive_and_null(self):
        """保留编辑器关联并显示null；失败时抛断言错误。"""
        result=render('# yaml-language-server: $schema=schemas/analysis.schema.json\noutputs:\n  signal_csv: null\n')
        self.assertIn('# yaml-language-server: $schema=schemas/analysis.schema.json',result)
        self.assertIn('signal_csv: null',result)

    def test_context_specific_names(self):
        """同名字段按完整上下文解释；未知字段必须报错。"""
        self.assertIn('activity',comment('windows[0].anchor'))
        self.assertNotEqual(comment('signals[0].source'),comment('outputs.can_frames.source'))
        with self.assertRaises(KeyError):comment('new_section.source')

    def test_current_structure(self):
        """当前分组与字段迁移不能退回旧公开写法。"""
        self.assertIn('数值',comment('calculations[0].expr'))
        self.assertIn('DBC信号名称',comment('signals[0].signals[1].signal'))
        self.assertIn('固定',comment('sources[0].reader.layout.fields.channel.fixed'))
        self.assertNotIn('event:',comment('calculations[0].scope'))

    def test_inline_mapping_keeps_teaching_syntax(self):
        """内联写法与多行值等价，但必须保留花括号；父行同时解释子字段。"""
        text='dataset:\n  name: energy\n  domain: {start: 2s, end: 5s}\n'
        result=render(text)
        self.assertIn('domain: {start: 2s, end: 5s}',result)
        self.assertIn('start：设置分析起点',result)
        self.assertIn('end：设置分析终点',result)
        self.assertEqual(render(result),result)

    def test_value_and_format_specific_explanations(self):
        """算法和日期说明依本例取值生成，不依赖下载物中不存在的相邻说明。"""
        self.assertIn('false变为true',example_comment('rules[0].rule_type','rising_edge',{}))
        self.assertIn('等权',example_comment('calculations[0].operation','sample_mean',{}))
        self.assertIn('持续时长加权',example_comment('calculations[0].operation','time_weighted_mean',{}))
        blf=example_comment('outputs.can_frames.capture_date','2026-10-23',{'format':'blf'})
        self.assertIn('日历时间',blf)
        self.assertNotIn('ASC',blf)
        with self.assertRaises(KeyError):example_comment('rules[0].rule_type','unknown',{})

    def test_local_parameters_precede_expression(self):
        """只重排真实引用的局部参数；值保持且第二次生成不继续改变输出。"""
        text='message_calculations:\n  - expr: power * period\n    parameters:\n      period:\n        value: 0.1\n        unit: s\n    name: energy\n'
        result=render(text)
        self.assertLess(result.index('parameters:'),result.index('expr:'))
        self.assertEqual(YAML(typ='safe').load(text),YAML(typ='safe').load(result))
        self.assertEqual(render(result),result)

    def test_r3_download_context_survives_regeneration(self):
        """单BLF说明可再生成且不套给ASC；未填等待与明确等待使用不同注释。"""
        root=Path(__file__).resolve().parents[1]/'Docs/Current/examples'
        text=(root/'message-energy.yaml').read_text(encoding='utf8')
        result=render(text,'message-energy.yaml')
        self.assertIn('../inputs.html#解码失败时各读取路径的处理',result)
        self.assertIn('不增加这项DBC长度预检查',result)
        self.assertNotIn('按路径表',result)
        self.assertEqual(render(result,'message-energy.yaml'),result)
        self.assertEqual(YAML(typ='safe').load(text),YAML(typ='safe').load(result))
        with self.assertRaises(AssertionError):render(text.replace('data/power.blf','data/power.asc'),'message-energy.yaml')
        self.assertIn('默认均为0s',example_comment('rules[0].rule_type','debounce',{}))
        self.assertNotIn('默认均为0s',example_comment('rules[0].rule_type','debounce',{'enter_delay':'1s'}))

    def test_all_downloads_and_default_templates_have_field_comments(self):
        """逐键检查实际交付文件，包括父容器和动态键；文件头不能抵充注释。"""
        root=Path(__file__).resolve().parents[1]
        paths=list((root/'Docs/Current/examples').rglob('*.yaml'))
        paths+=list((root/'src/chronaxis/configuration/templates').rglob('annotated.yaml'))
        def check(node,where,parent_comment=''):
            """递归验证注释与已审写字段职责，未知路径继续由render拒绝。"""
            if isinstance(node,dict):
                for key,value in node.items():
                    if node.fa.flow_style():
                        self.assertIn(str(key)+'：',parent_comment,f'{where}.{key}缺少行内用途说明')
                    else:
                        self.assertTrue(node.ca.items.get(key),f'{where}.{key}缺少用途注释')
                    check(value,f'{where}.{key}',str(node.ca.items.get(key)))
            elif isinstance(node,list):
                for index,value in enumerate(node):check(value,f'{where}[{index}]')
        for path in paths:
            text=path.read_text(encoding='utf-8');check(YAML().load(text),str(path))
            self.assertEqual(YAML(typ='safe').load(text),YAML(typ='safe').load(render(text)))
        # 同样检查页面中的业务配置，不把下载文件通过当成网页通过。
        for path in (root/'Docs/Current').glob('*.md'):
            for block in re.findall(r'^[~`]{3}ya?ml\s*\n(.*?)^[~`]{3}',path.read_text(encoding='utf-8'),re.M|re.S):
                check(YAML().load(block),str(path))


class WholeBookRun(unittest.TestCase):
    """整本运行与片段处理：BUG-DOC-006中工具遇到片段即中止、文档链又不调用整本模式，导致长期失效没人发现。"""

    def test_whole_book_check_passes(self):
        """检查模式对整本手册、全部下载示例与默认模板都能生成注释，块数与独立清点一致。

        参数: 无。返回: None。异常: 有任何问题、块数不符或统计行不对时AssertionError。
        """
        root=Path(__file__).resolve().parents[1]
        pending,count,problems=prepare(root)
        self.assertEqual(problems,[])
        # 独立清点：页面里标成yaml/yml的围栏块，加上下载示例与注释模板各一份。
        pages=sum(len(re.findall(r'^[~`]{3}ya?ml\s*\n.*?^[~`]{3}',path.read_text(encoding='utf-8'),re.M|re.S))
                  for path in (root/'Docs/Current').glob('*.md'))
        files=len(list((root/'Docs/Current/examples').rglob('*.yaml')))
        files+=len(list((root/'src/chronaxis/configuration/templates').rglob('annotated.yaml')))
        self.assertGreater(pages,0)
        self.assertEqual(count,pages+files)
        stdout=StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main([],root),0)
        self.assertEqual(stdout.getvalue().strip(),f'{count} YAML documents preserved; {len(pending)} files prepared; write=False')

    def test_unregistered_fields_listed_at_once(self):
        """缺说明的字段逐条报出文件、块序号、起始行与路径，跨块跨文件一次列完，且--write时一个文件也不写。

        参数: 无。返回: None。异常: 报错文字缺项、多报或写了文件时AssertionError。
        """
        with TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'Docs/Current/examples').mkdir(parents=True)
            (root/'src/chronaxis/configuration/templates/t').mkdir(parents=True)
            page='# 页\n\n```yaml\ndataset:\n  name: ok\n```\n\n正文\n\n```yaml\ndataset:\n  name: x\n  colour: red\n  flavour: sweet\n```\n'
            files={root/'Docs/Current/a.md':page,
                   root/'Docs/Current/b.md':'```yaml\nno_such_root: 1\n```\n',
                   root/'Docs/Current/examples/x.yaml':'outputs:\n  shape: round\n',
                   root/'src/chronaxis/configuration/templates/t/annotated.yaml':'dataset:\n  name: fine\n'}
            for path,text in files.items():path.write_text(text,encoding='utf-8')
            stderr=StringIO()
            with redirect_stderr(stderr):
                self.assertEqual(main(['--write'],root),1)
            report=stderr.getvalue()
            # 第二个代码块的开头围栏在a.md第10行；两个缺说明的字段各占一行。
            self.assertIn('Docs/Current/a.md 第2个YAML代码块（第10行起）：dataset.colour：词典没有这个字段的说明',report)
            self.assertIn('Docs/Current/a.md 第2个YAML代码块（第10行起）：dataset.flavour：词典没有这个字段的说明',report)
            self.assertNotIn('第1个YAML代码块（第3行起）',report)
            self.assertIn('Docs/Current/b.md 第1个YAML代码块（第1行起）：根级键no_such_root在词典里没有根级说明',report)
            self.assertIn('Docs/Current/examples/x.yaml（整份文件）：outputs.shape：词典没有这个字段的说明',report)
            self.assertIn('4处问题，未写入任何文件',report)
            for path,text in files.items():
                self.assertEqual(path.read_text(encoding='utf-8'),text)

    def test_fragment_parent_inferred_when_unique(self):
        """片段按唯一父路径注释：保留整体缩进，逐消息计算的参数照样挪到公式之前，再生成结果不变。

        参数: 无。返回: None。异常: 父路径、注释、缩进或再生成结果不符时AssertionError。
        """
        text='    parameters:\n      frame_duration: actual\n    expr: power * frame_duration\n'
        result=render(text)
        self.assertTrue(all(line.startswith('    ') for line in result.splitlines()))
        self.assertIn('# '+comment('message_calculations[].parameters'),result)
        self.assertIn('# '+comment('message_calculations[].parameters.frame_duration'),result)
        self.assertIn('# '+comment('message_calculations[].expr'),result)
        self.assertEqual(render(result),result)
        self.assertEqual(YAML(typ='safe').load(text),YAML(typ='safe').load(result))
        # 父路径是逐消息计算时，参数照完整配置的规则挪到公式之前。
        swapped=render('expr: power * frame_duration\nparameters:\n  frame_duration: actual\n')
        self.assertLess(swapped.index('parameters:'),swapped.index('expr:'))
        # time只登记在来源与内存记录下；clock只登记在来源的time下，所以唯一父路径是sources[]。
        clock=render('time:\n  clock: test_button\n')
        self.assertIn('# '+comment('sources[].time'),clock)
        self.assertIn('# '+comment('sources[].time.clock'),clock)
        semantic=render('semantic_id: battery.current\nsemantic_contract_version: "1"\n')
        self.assertIn('# '+comment('signals[].semantic_id'),semantic)

    def test_fragment_parent_rejected_when_ambiguous_or_missing(self):
        """片段可放在多个父路径下或找不到父路径时报错并列出候选，不猜测。

        参数: 无。返回: None。异常: 没有报错或报错文字缺少候选时AssertionError。
        """
        with self.assertRaises(ExampleCommentError) as caught:render('time: 1s\n')
        self.assertEqual(len(caught.exception.problems),1)
        self.assertIn('可以放在多个父路径下',caught.exception.problems[0])
        self.assertIn('候选：sources[]、sources[].rows[]',caught.exception.problems[0])
        with self.assertRaises(ExampleCommentError) as caught:render('no_such_root: 1\n')
        self.assertIn('根级键no_such_root在词典里没有根级说明',caught.exception.problems[0])
        # clock不再按后缀套用：内存记录的time是标量，不能有clock。
        self.assertEqual(comment('sources[0].time.clock'),comment('sources[0].time.origin'))
        with self.assertRaises(KeyError):comment('sources[0].rows[0].time.clock')


if __name__=='__main__':unittest.main()
