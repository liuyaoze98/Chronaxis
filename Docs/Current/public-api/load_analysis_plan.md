# chronaxis.load_analysis_plan

使用`from chronaxis import load_analysis_plan`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.planning.plan.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`load_analysis_plan`](#api-load_analysis_plan)

<a id="api-load_analysis_plan"></a>
## `load_analysis_plan`

加载JSON/YAML及显式公共定义，应用受限覆盖并编译分析计划。目录输入会展开文件名；信号缺省类型、单位或枚举映射时按需读取DBC，不扫描业务报文。

```python
load_analysis_plan(path: Path | str, *, extensions=None) -> AnalysisPlan
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; str|是|无|位置或关键字。配置文件路径；不接受目录扫描或任意路径对象。 配置按UTF-8读取，允许文件开头带BOM。|
|`extensions`|ExtensionRegistry &#124; None|否|None|仅关键字。宿主为版本4分析显式创建的注册表；省略时没有可额外调用的宿主操作。|

### 返回说明

检查通过的分析计划（AnalysisPlan）。读取的是配置文件本身和它imports的公共定义文件；目录形式的输入会展开成文件清单；信号省略类型、单位或取值表时会读取DBC里的定义。不读取日志报文或CSV记录。

### 异常说明

PlanValidationError: 路径类型错误、文件读取或编码错误、JSON/YAML语法错误、重复键、非有限常量或配置声明错误。加载错误带配置文件定位，通过原异常链保留更详细的原因。

### 副作用说明

打开配置文件和它引用的公共定义文件；需要时读取DBC或列出输入目录里的文件名。所有文件在函数返回（包括出错返回）前关闭，不创建任何文件。

返回类型：[AnalysisPlan](AnalysisPlan.md#api-AnalysisPlan)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
```

源码：[`src/chronaxis/planning/plan.py:382`](../../../src/chronaxis/planning/plan.py#L382)（行号对应 Chronaxis 0.4.0 源码）。
