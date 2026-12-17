# chronaxis.validate_analysis_plan

使用`from chronaxis import validate_analysis_plan`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.planning.reports.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`validate_analysis_plan`](#api-validate_analysis_plan)

<a id="api-validate_analysis_plan"></a>
## `validate_analysis_plan`

报告静态配置有效性及当前读取、执行和发布能力限制。

```python
validate_analysis_plan(plan: AnalysisPlan) -> ValidationReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](AnalysisPlan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已校验的AnalysisPlan，通过load_analysis_plan("analysis.yaml")取得，或用AnalysisPlan.from_dict(config)从Python字典建立；这里不接收YAML文件名字符串。|

### 返回说明

检查报告（ValidationReport）。配置合法且用到的功能都已支持时，valid为True、errors为空。warnings列出只能在运行时核实的事项，例如实际字段是否存在、观测范围和单位；capability_status记录各项功能的支持情况。execution_ready表示按静态检查能否执行，不代表已经读过输入，也不保证运行时内存够用。

### 异常说明

TypeError: 输入不是AnalysisPlan；配置构建错误应由构建入口先报告。

本函数直接报告的具体错误：

- `TypeError`：`validate_analysis_plan needs an AnalysisPlan`

### 副作用说明

不读取输入。CSV、BLF、DBC的实际内容、实际字段和测量的物理含义都不在这里核实。

返回类型：[ValidationReport](../reference/chronaxis.planning.reports.md#api-ValidationReport)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan, validate_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
report = validate_analysis_plan(plan)
print(report.valid, report.execution_ready)
```

源码：[`src/chronaxis/planning/reports.py:383`](../../../src/chronaxis/planning/reports.py#L383)（行号对应 Chronaxis 0.5.0 源码）。
