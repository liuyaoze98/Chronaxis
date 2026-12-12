"""按源码导入作用域生成类型链接；不以同名类猜测绑定。

输入为冻结源码和已知定义位置，输出Markdown类型单元。仅静态分析，不导入产品。
"""
import ast
import re

STANDARD={'threading.Event':'https://docs.python.org/3.12/library/threading.html#event-objects',
          'pathlib.Path':'https://docs.python.org/3.12/library/pathlib.html#pathlib.Path'}


def imports(source, module, *, package=False):
    """参数: 源码、限定模块、是否包入口。返回: 无歧义名称映射。异常: 语法错误传播。"""
    candidates={}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,ast.ImportFrom):
            parts=module.split('.') if package else module.split('.')[:-1]
            prefix='.'.join(parts[:len(parts)-node.level+1]) if node.level else ''
            origin='.'.join(x for x in (prefix,node.module) if x)
            for item in node.names:
                if item.name!='*':candidates.setdefault(item.asname or item.name,set()).add(origin+'.'+item.name)
        elif isinstance(node,ast.Import):
            for item in node.names:candidates.setdefault(item.asname or item.name.split('.')[0],set()).add(item.name if item.asname else item.name.split('.')[0])
    return {name:next(iter(values)) for name,values in candidates.items() if len(values)==1}


def resolve(name,module,aliases,locations,all_imports):
    """参数: 类型名及导入/定义索引。返回: (完整名称,链接)或None。异常: 无。"""
    first,_,tail=name.partition('.')
    qualified=aliases.get(first,first)+('.'+tail if tail else '')
    if first not in aliases and module+'.'+name in locations:qualified=module+'.'+name
    # 静态重导出最多追十六层；循环或不明确时保留原文本。
    seen=set()
    for _ in range(16):
        if qualified in locations:return qualified,locations[qualified]
        if qualified in STANDARD:return qualified,STANDARD[qualified]
        if qualified in seen:break
        seen.add(qualified)
        owner,_,local=qualified.rpartition('.')
        target=all_imports.get(owner,{}).get(local)
        if not target:break
        qualified=target
    return None


def unquote_annotation(text):
    """把注解里的字符串前向引用换成它写的类型，例如 'IntervalPlan | None' 显示为 IntervalPlan | None。

    参数: text为注解源码文本（ast.unparse的结果或人工核对的类型说明）。
    返回: 去掉前向引用引号后的文本；不含前向引用、无法按Python表达式解析时原样返回。异常: 无。
    源码在类定义完成前引用自身或后定义的类时，只能把类型写成字符串；这些引号不是类型的一部分，
    显示在“数据类型”列和“返回类型”里会让读者误以为要传字符串（BUG-DOC-003）。Literal[...]里的
    字符串是真正的取值，保持带引号。只在确有前向引用时才重新生成文本，其余类型的原写法不变。
    """
    try:
        tree=ast.parse(text,mode='eval')
    except SyntaxError:
        # 人工说明（如“源码未注解；见说明”）不是表达式，原样显示。
        return text
    found=[]

    class Unquote(ast.NodeTransformer):
        """把非Literal位置的字符串常量换成其内容解析出的表达式，并记下是否换过。"""

        def visit_Subscript(self,node):
            """参数: 下标节点。返回: Literal原样，其余递归处理。异常: 无。"""
            # Literal['a','b']的字符串是允许的取值，不是前向引用。
            if ast.unparse(node.value).split('.')[-1]=='Literal':
                return node
            return self.generic_visit(node)

        def visit_Constant(self,node):
            """参数: 常量节点。返回: 前向引用对应的表达式节点，其余常量原样。异常: 无。"""
            if not isinstance(node.value,str):
                return node
            try:
                body=ast.parse(node.value,mode='eval').body
            except SyntaxError:
                # 不是合法类型表达式的字符串保留原样，不猜它的含义。
                return node
            found.append(node.value)
            # 字符串里可能还套着前向引用，递归处理一次。
            return self.visit(body)

    rebuilt=Unquote().visit(tree)
    return ast.unparse(rebuilt) if found else text


def type_cell(text,module,aliases,locations,all_imports):
    """参数: 类型文本及静态上下文。返回: 保留组合类型的Markdown。异常: 无。

    先去掉字符串前向引用的引号（见unquote_annotation），再给能确认定义位置的类型词加链接。
    """
    text=unquote_annotation(text)
    def link(match):
        """参数: 单个类型词。返回: 已确认链接或原词。异常: 无。"""
        token=match[0];found=resolve(token,module,aliases,locations,all_imports)
        if not found:return token
        full,target=found;label=token
        if token=='Q' and full.endswith('.QualityFlag'):label='QualityFlag（源码别名Q）'
        elif full=='threading.Event':label='threading.Event'
        return f'[{label}]({target})'
    return re.sub(r'[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*',link,text)
