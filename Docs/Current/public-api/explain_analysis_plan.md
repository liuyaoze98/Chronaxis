# chronaxis.explain_analysis_plan

使用`from chronaxis import explain_analysis_plan`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.planning.reports.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`explain_analysis_plan`](#api-explain_analysis_plan)

<a id="api-explain_analysis_plan"></a>
## `explain_analysis_plan`

列出计划依赖、各节点计算方式、历史需求和预算声明。

```python
explain_analysis_plan(plan: AnalysisPlan) -> ExplainReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](AnalysisPlan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已校验的AnalysisPlan，通过load_analysis_plan("analysis.yaml")取得，或用AnalysisPlan.from_dict(config)从Python字典建立；这里不接收YAML文件名字符串。|

### 返回说明

说明报告（ExplainReport）：包括与validate_analysis_plan相同的检查限制、各计算依赖的信号和节点、各信号要保留的历史时长（history_ns）和内存预算（budget）。报告分别标出已有数组实现的节点和尚未接入数组实现的节点，不能把整份计划都当作按数组执行。

### 异常说明

TypeError: 输入不是AnalysisPlan。

### 处理流程说明

展开派生、规则、窗口和指标依赖；事件或片段范围的条件也参与依赖收集。原信号有效期与所需窗口pre取较大时长，只报告需求，不修改输入读取范围。

### 副作用说明

不运行分析，不读取数据，也不测量内存。

返回类型：[ExplainReport](../reference/chronaxis.planning.reports.md#api-ExplainReport)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan, explain_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
print(explain_analysis_plan(plan))
```

源码：[`src/chronaxis/planning/reports.py:543`](../../../src/chronaxis/planning/reports.py#L543)（行号对应 Chronaxis 0.4.0 源码）。
