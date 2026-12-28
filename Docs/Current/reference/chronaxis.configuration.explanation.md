# `chronaxis.configuration.explanation`

把已验证的分析声明讲成人可阅读的步骤；不加载来源、不展开运行时数据。

文本与JSON报告使用同一计划和能力报告。这里仅翻译已知术语、格式化精确时间，
并从原始声明区分显式设置与默认设置，不建立另一套配置默认值或执行规则。
说明先排成一条条Item（名称加几段话），屏幕文字与HTML报告（HTML-REPORT-01/D2）都从它写出，所以内容相同。
各来源、信号、规则、计算的条目由explanation_items给出，分析的HTML报告也用那一份；这里按explain、validate的先后组成整篇。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Item](chronaxis.configuration.explanation_items.md#api-Item)

## 对象导航

|对象|用途|
|---|---|
|[`check_words`](#api-check_words)|能不能运行的一句话。|
|[`check_scope`](#api-check_scope)|这次检查读过什么、没有核对什么。|
|[`_validation_lines`](#api-_validation_lines)|保留报告中全部错误与限制。|
|[`size_item`](#api-size_item)|分析的名称与它有几个来源、信号、规则、计算。|
|[`validation_text`](#api-validation_text)|生成简短校验说明。|
|[`explanation_text`](#api-explanation_text)|按输入→信号→事件→计算→输出说明同一有效计划，排成屏幕文字。|
|[`explanation_groups`](#api-explanation_groups)|检查结果之外的全部说明，屏幕文字与HTML报告共用。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..sources.frame_kinds import CAN_SOURCES
from .explanation_items import OPERATIONS, SOURCES, Item, calculation_items, channel_text, derived_items, export_items, range_item, rule_items, sentence, sequence_items, setting_item, setting_text, signal_place, source_files, time_text, window_items
```

</details>

<a id="api-check_words"></a>
## `check_words`

能不能运行的一句话。

```python
check_words(validation: 'ValidationReport') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`validation`|ValidationReport|是|无|位置或关键字。检查结果。|

### 返回说明

英文句子。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation.py:13`](../../../src/chronaxis/configuration/explanation.py#L13)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_scope"></a>
## `check_scope`

这次检查读过什么、没有核对什么。

```python
check_scope(plan: 'AnalysisPlan') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

英文句子。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation.py:19`](../../../src/chronaxis/configuration/explanation.py#L19)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_validation_lines"></a>
## `_validation_lines`

保留报告中全部错误与限制。

```python
_validation_lines(plan: 'AnalysisPlan', validation: 'ValidationReport')
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan为已加载的计划|
|`validation`|ValidationReport|是|无|位置或关键字。当前计划的静态检查报告，包括错误、警告及执行能力；不代表已读入真实数据。|

### 返回说明

文本行。

### 异常说明

无。

源码：[`src/chronaxis/configuration/explanation.py:27`](../../../src/chronaxis/configuration/explanation.py#L27)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-size_item"></a>
## `size_item`

分析的名称与它有几个来源、信号、规则、计算。

```python
size_item(plan: 'AnalysisPlan') -> Item
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item。

### 异常说明

无。

返回类型：[Item](chronaxis.configuration.explanation_items.md#api-Item)。

源码：[`src/chronaxis/configuration/explanation.py:33`](../../../src/chronaxis/configuration/explanation.py#L33)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-validation_text"></a>
## `validation_text`

生成简短校验说明。

```python
validation_text(plan: 'AnalysisPlan', validation: 'ValidationReport') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已经静态校验的分析计划；用于提取实际声明、规则和默认值，不执行分析。|
|`validation`|ValidationReport|是|无|位置或关键字。当前计划的静态检查报告，包括错误、警告及执行能力；不代表已读入真实数据。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation.py:39`](../../../src/chronaxis/configuration/explanation.py#L39)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-explanation_text"></a>
## `explanation_text`

按输入→信号→事件→计算→输出说明同一有效计划，排成屏幕文字。

```python
explanation_text(plan: 'AnalysisPlan', report: 'ExplainReport', *, backend_override: 'str | None'=None) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已经静态校验的分析计划；用于提取实际声明、规则和默认值，不执行分析。|
|`report`|ExplainReport|是|无|位置或关键字。计划依赖、有效间隔、后端及静态检查结果，用于生成说明文字。|
|`backend_override`|str 或 None|否|None|仅关键字。本次显示采用的后端覆盖；reference或numpy，None沿用计划中的设置，不修改文件。|

### 返回说明

多行文本。

### 异常说明

内部接口不符传播，不用默认文案掩盖未实现类型；无输入I/O。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation.py:44`](../../../src/chronaxis/configuration/explanation.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-explanation_groups"></a>
## `explanation_groups`

检查结果之外的全部说明，屏幕文字与HTML报告共用。

```python
explanation_groups(plan: 'AnalysisPlan', report: 'ExplainReport', *, backend_override: 'str | None'=None) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|
|`report`|ExplainReport|是|无|位置或关键字。同一计划的说明。|
|`backend_override`|str &#124; None|否|None|仅关键字。命令行上指定的计算后端；没有指定时为None。|

### 返回说明

[(组名, Item列表), ...]，先后固定；第一组没有组名，为None。没有派生量时没有Derived signals一组。

### 异常说明

内部接口不符传播，不用默认文案掩盖未实现类型；无输入I/O。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation.py:67`](../../../src/chronaxis/configuration/explanation.py#L67)（行号对应 Chronaxis 0.7.0 源码）。
