# `chronaxis.runner`

这是大多数应用只需要调用的执行入口。先用load_analysis_plan读取配置，再用AnalysisRunner.validate检查声明、AnalysisRunner.explain查看将用哪些信号，最后AnalysisRunner.run实际读取数据并计算。run返回的AnalysisResult可逐行读取，也可write到可复用的结果目录；用with语句保证文件和游标及时关闭。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisError](chronaxis.results.errors.md#api-AnalysisError)、[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[ExecutionPlan](chronaxis.planning.models.md#api-ExecutionPlan)、[ExtensionRegistry](chronaxis.extensions.md#api-ExtensionRegistry)

## 对象导航

|对象|用途|
|---|---|
|[`AnalysisRunner`](#api-AnalysisRunner)|配置单次分析的执行器。backend可覆盖计划设置；run创建独立资源，返回需关闭的AnalysisResult。通常复用执行器，分别管理每次结果。|
|[`AnalysisRunner.__init__`](#api-AnalysisRunner-__init__)|选择是否覆盖计划后端，不读取任何来源或配置文件。|
|[`AnalysisRunner.backend`](#api-AnalysisRunner-backend)|读取构造时的覆盖选择，不表示某个尚未运行计划的实际后端。|
|[`AnalysisRunner._effective_plan`](#api-AnalysisRunner-_effective_plan)|保留原声明身份，只为明确覆盖创建内部执行视图。|
|[`AnalysisRunner.validate`](#api-AnalysisRunner-validate)|报告声明是否合法及执行路径是否已接入，不提前读取数据。|
|[`AnalysisRunner.explain`](#api-AnalysisRunner-explain)|列出真实依赖、各节点后端、历史需求及声明预算，不启动分析。|
|[`AnalysisRunner.run`](#api-AnalysisRunner-run)|验证后执行一次真实分析，输入全关才返回独立AnalysisResult。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from .planning.plan import AnalysisPlan
from .planning.models import ExecutionPlan
from .planning.reports import validate_analysis_plan, explain_analysis_plan
from .results.errors import AnalysisError
from .results.spool import _cleanup_owner
```

</details>

<a id="api-AnalysisRunner"></a>
## `AnalysisRunner`

配置单次分析的执行器。backend可覆盖计划设置；run创建独立资源，返回需关闭的AnalysisResult。通常复用执行器，分别管理每次结果。

```python
AnalysisRunner(backend=None, *, extensions=None)
```


源码：[`src/chronaxis/runner.py:23`](../../../src/chronaxis/runner.py#L23)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-__init__"></a>
### `AnalysisRunner.__init__`

选择是否覆盖计划后端，不读取任何来源或配置文件。

```python
AnalysisRunner.__init__(backend=None, *, extensions=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`backend`|str &#124; None|否|None|位置或关键字。`auto`按整份计划选择reference或numpy，不预读或试跑；`reference`和`numpy`固定使用对应数值实现。None沿用计划设置。详见[运行参数](../execution.md)。|
|`extensions`|[ExtensionRegistry](chronaxis.extensions.md#api-ExtensionRegistry) &#124; None|否|None|仅关键字。实际执行或检查计划时传入的宿主注册，必须与创建计划时使用的对象相同。|

#### 返回说明

不返回值。创建运行器时只记下后端和扩展注册的选择，不读取任何配置或数据。

#### 异常说明

TypeError：backend非文本且不是None，或extensions不是ExtensionRegistry且不是None。ValueError：backend文本不在auto、reference、numpy中。构造器还未接收计划；注册对象是否与计划相同，在validate/explain/run调用时检查。

本函数直接报告的具体错误：

- `TypeError`：`AnalysisRunner backend must be auto, reference, numpy or None` - `ValueError`：`AnalysisRunner only supports the auto, reference and numpy backends` - `TypeError`：`extensions must be an ExtensionRegistry made by the host`

源码：[`src/chronaxis/runner.py:30`](../../../src/chronaxis/runner.py#L30)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-backend"></a>
### `AnalysisRunner.backend`

读取构造时的覆盖选择，不表示某个尚未运行计划的实际后端。

```python
AnalysisRunner.backend
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

创建运行器时指定的后端：`None`表示不覆盖，各计划按自己的execution.backend；否则是`auto`、`reference`或`numpy`之一。这只是覆盖选项，不代表某次运行实际用了哪个后端。

#### 异常说明

无。

源码：[`src/chronaxis/runner.py:52`](../../../src/chronaxis/runner.py#L52)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-_effective_plan"></a>
### `AnalysisRunner._effective_plan`

保留原声明身份，只为明确覆盖创建内部执行视图。

```python
AnalysisRunner._effective_plan(plan, process_count=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。plan为已构建AnalysisPlan。|
|`process_count`|int &#124; None|否|None|位置或关键字。本次文件工作进程上限的可选覆盖；None沿用原计划，正原生整数构建新的执行视图，不修改原计划；布尔值、非正数及其他类型抛ValueError。|

#### 返回说明

原plan或仅执行选项不同的新view。

#### 异常说明

TypeError为非计划/执行声明；不重新解析配置或复制原输入行。

本函数直接报告的具体错误：

- `TypeError`：`AnalysisRunner needs a plan made by load_analysis_plan or AnalysisPlan.from_dict`

源码：[`src/chronaxis/runner.py:59`](../../../src/chronaxis/runner.py#L59)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-validate"></a>
### `AnalysisRunner.validate`

报告声明是否合法及执行路径是否已接入，不提前读取数据。

```python
AnalysisRunner.validate(plan, *, process_count=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已构建的AnalysisPlan：用load_analysis_plan("analysis.yaml")读取配置，或用AnalysisPlan.from_dict(config)解析Python字典；这里不接收文件名字符串。|
|`process_count`|int &#124; None|否|None|仅关键字。本次静态检查使用的文件工作进程上限，不包含主进程。None沿用execution.process_count，正整数覆盖本次调用，不修改原计划；不能填bool、0或负数。只检查或解释计划，不启动工作进程；具体工作范围见[连续文件指南](../continuous-files.md#parallel-integrals)。|

#### 返回说明

检查报告（ValidationReport），与按本运行器的后端和process_count调整后的计划调用validate_analysis_plan的结果相同。配置问题写在报告的errors里；warnings列出只能在运行时才能核实的事项，例如实际字段是否存在、观测范围和单位。

#### 异常说明

TypeError：plan不是AnalysisPlan或其execution不是合法执行模型。正常计划的静态问题通过ValidationReport.errors返回，执行能力看execution_ready；不读取输入，不能把空errors当作实际日志已验证。

ValueError：process_count显式覆盖不是正原生int（含bool），或Runner与计划没有共享同一个ExtensionRegistry实例。注册对象按身份比较，即使声明内容相同也不能换成另一个对象；这些错误在返回报告之前直接抛出。本方法不接收extensions参数，需在创建Runner时传入计划所用的注册对象。支持范围错误在validate/explain的校验报告中返回，run拒绝执行并抛AnalysisError。

#### 副作用说明

不读取输入文件，也不创建目录。

#### 调用示例

```python
"""共享注册实例的最小示例；仅校验并解释，不运行分析。"""
# 从手册根目录（包含 examples 子目录）运行。
# 此教学配置只使用内置算子；空注册对象用于演示同一实例的传递。
from chronaxis import AnalysisRunner, load_analysis_plan
from chronaxis.extensions import ExtensionRegistry

registry = ExtensionRegistry()
plan = load_analysis_plan("examples/calculation-minimal.yaml", extensions=registry)
runner = AnalysisRunner(extensions=registry)
validation = runner.validate(plan)
explanation = runner.explain(plan)
print(validation.valid, validation.execution_ready)
print(type(explanation).__name__)
# 预期输出：True True，随后为 ExplainReport。

```

源码：[`src/chronaxis/runner.py:80`](../../../src/chronaxis/runner.py#L80)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-explain"></a>
### `AnalysisRunner.explain`

列出真实依赖、各节点后端、历史需求及声明预算，不启动分析。

```python
AnalysisRunner.explain(plan, *, process_count=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已构建的AnalysisPlan：用load_analysis_plan("analysis.yaml")读取配置，或用AnalysisPlan.from_dict(config)解析Python字典；这里不接收文件名字符串。|
|`process_count`|int &#124; None|否|None|仅关键字。本次静态检查使用的文件工作进程上限，不包含主进程。None沿用execution.process_count，正整数覆盖本次调用，不修改原计划；不能填bool、0或负数。只检查或解释计划，不启动工作进程；具体工作范围见[连续文件指南](../continuous-files.md#parallel-integrals)。|

#### 返回说明

说明报告（ExplainReport）：各计算依赖哪些信号和节点、各节点用哪种后端、需要保留多长的历史数据、内存预算等。报告里的plan_identity是原计划的身份，不随这里的后端或process_count覆盖改变。

#### 异常说明

TypeError：plan不是AnalysisPlan或其execution类型不符。手工破坏带有明确类型的引用可能引发AttributeError/KeyError；重新使用from_dict/load_analysis_plan构造合法计划。函数不打开CSV/DBC，不测量实际耗时或内存。

ValueError：process_count显式覆盖不是正原生int（含bool），或Runner与计划没有共享同一个ExtensionRegistry实例。注册对象按身份比较，即使声明内容相同也不能换成另一个对象；这些错误在返回报告之前直接抛出。本方法不接收extensions参数，需在创建Runner时传入计划所用的注册对象。支持范围错误在validate/explain的校验报告中返回，run拒绝执行并抛AnalysisError。

#### 副作用说明

不读取CSV、DBC或日志，也不实际运行或测量耗时。

源码：[`src/chronaxis/runner.py:91`](../../../src/chronaxis/runner.py#L91)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-AnalysisRunner-run"></a>
### `AnalysisRunner.run`

验证后执行一次真实分析，输入全关才返回独立AnalysisResult。

```python
AnalysisRunner.run(plan, work_dir=None, *, process_count=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已构建的AnalysisPlan：用load_analysis_plan("analysis.yaml")读取配置，或用AnalysisPlan.from_dict(config)解析Python字典；这里不接收文件名字符串。|
|`work_dir`|str &#124; Path &#124; None|否|None|位置或关键字。本次运行独占的工作目录，用来保存中间文件。自行指定时要求尚不存在；不会覆盖旧目录。None让入口自动创建唯一目录。|
|`process_count`|int &#124; None|否|None|仅关键字。控制本次运行的文件工作进程上限，不包含主进程。None沿用execution.process_count，正整数覆盖本次调用，不修改原计划；不能填bool、0或负数。工作进程负责读取和DBC解码，满足[连续积分条件](../continuous-files.md#parallel-integrals)时还计算文件内积分面积。|

#### 返回说明

分析完成的结果对象（AnalysisResult）。用iter_events、iter_calculations等方法读取结果，用write写出结果文件；用完调用close()或用with语句管理，以释放临时文件。run本身不写出结果文件。

#### 异常说明

TypeError：plan不是AnalysisPlan，或其执行声明类型错误。ValueError：显式process_count不是正整数（含bool），或AnalysisRunner与计划未共享同一个扩展注册。

AnalysisError：计划校验未通过、无法执行，或分析运行失败。运行失败被包装时可通过异常的__cause__读取原错误；原AnalysisError及直接校验错误的__cause__可能为空。附加清理信息在__notes__中（若有）。加载配置时的PlanValidationError另有diagnostics，不能假定所有AnalysisError都有此属性。

KeyboardInterrupt和SystemExit原样传播。清理持续失败时，从捕获的异常读取getattr(exc, "runner_cleanup_owner", None)；如果存在恢复对象，排除资源故障后调用该对象.close()重试。未附此属性不表示分析成功；仍须处理原异常。

#### 副作用说明

在工作目录（work_dir；未指定时自动建一个专用目录）里写本次的临时文件。每个输入文件只读取一次，之后的步骤只回读本次写下的临时数据。不自动删除临时文件，也不写出结果文件；这两件事分别在调用close()和write()时进行。

#### 调用示例

```python
"""从YAML配置执行分析并逐行读取结果；输入为配置路径，可选结果输出目录。"""
import argparse
from pathlib import Path

from chronaxis import AnalysisRunner, load_analysis_plan, validate_analysis_plan


def main():
    """检查配置后执行，显式关闭游标和结果。返回None；配置/执行错误保留异常链。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', nargs='?', type=Path, default=Path(__file__).parent / 'analysis.yaml')
    parser.add_argument('--output', type=Path, help='可复用的正式输出目录；省略则只打印结果')
    args = parser.parse_args()
    plan = load_analysis_plan(args.plan)
    report = validate_analysis_plan(plan)
    if not report.valid or not report.execution_ready:
        raise RuntimeError(report)
    with AnalysisRunner().run(plan) as result:
        rows = result.iter_calculations()
        try:
            for row in rows:
                print(row.calculation_id, row.value, row.unit, row.status, row.reason)
        finally:
            rows.close()
        if args.output is not None:
            manifest = result.write(args.output)
            print(manifest)


if __name__ == '__main__':
    main()

```

源码：[`src/chronaxis/runner.py:103`](../../../src/chronaxis/runner.py#L103)（行号对应 Chronaxis 0.6.0 源码）。
