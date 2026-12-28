# `chronaxis.report.check_page`

`chronaxis validate --output`与`chronaxis explain --output`的HTML报告（HTML-REPORT-01/D2）。

2026-12-28 | [school] liuyaoze。
输入: 已加载的计划与检查结果（ValidationReport、ExplainReport），与屏幕文字、JSON输出是同一份；配置有错、没有计划时是那一个配置错误。
输出: 结果文件夹里的validate_report_<时间后缀>.html或explain_report_<时间后缀>.html；这两个命令没有运行记录，文件夹里只多这一个文件。
内容: 抬头写能不能运行；不能时“要改的地方”列出每条报错、位置与改法。explain另有各来源、信号、规则、计算、间隔与设置的说明，
    文字由configuration.explanation排屏幕文字的同一批条目给出；再加各步骤用到的信号与计算后端、要读什么、样本保留多久。
约束: 不读输入文件与DBC，只查文件大小；加载计划时读过什么由planning决定，这里不再读。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[InputFile](chronaxis.report.common.md#api-InputFile)、[Notes](chronaxis.report.page.md#api-Notes)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`_inputs`](#api-_inputs)|“输入文件”一块。|
|[`_inputs.row`](#api-_inputs-row)|一个文件。|
|[`_error_section`](#api-_error_section)|计划已经建好、但按现在的写法不能运行时，“要改的地方”一块。|
|[`_group_section`](#api-_group_section)|explain里的一组说明。|
|[`_step_section`](#api-_step_section)|各步骤用到哪些原始信号、由什么计算。|
|[`_step_section.kind`](#api-_step_section-kind)|步骤的种类。|
|[`_reading_section`](#api-_reading_section)|运行时要从各来源读什么，样本至少保留多久。|
|[`_explanation_sections`](#api-_explanation_sections)|explain自己的各块。|
|[`write_check_report`](#api-write_check_report)|配置能加载时，写出validate或explain的报告。|
|[`write_problem_report`](#api-write_problem_report)|配置有错、加载不了时，写出validate或explain的报告：每条报错、位置与改法，以及因此还没有检查的部分。|
|[`write_problem_report.place`](#api-write_problem_report-place)|出错的位置。|
|[`_write`](#api-_write)|两种情形共用的部分：运行时间、命令行、设置与写出。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Mapping, Sequence
from pathlib import Path
from .common import InputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, filled_columns, input_file, report_name, time_suffix, write_report
from .page import Column, Facts, Notes, Section, State, Table
from .._version import software_version
from ..configuration.explanation import check_scope, check_words, explanation_groups, size_item
from ..configuration.explanation_items import dbc_files, source_files, time_text
```

</details>

<a id="api-_inputs"></a>
## `_inputs`

“输入文件”一块。

```python
_inputs(plan: 'AnalysisPlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

InputFile元组；不止一个来源时按来源分组。只查文件大小，文件不在时表里写明。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/check_page.py:25`](../../../src/chronaxis/report/check_page.py#L25)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_inputs-row"></a>
### `_inputs.row`

一个文件。

```python
_inputs.row(source: 'SourcePlan', path: Path) -> InputFile
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。所属的来源；path (Path): 路径。|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path (Path): 路径。|

#### 返回说明

InputFile。

#### 异常说明

无。

返回类型：[InputFile](chronaxis.report.common.md#api-InputFile)。

源码：[`src/chronaxis/report/check_page.py:29`](../../../src/chronaxis/report/check_page.py#L29)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_error_section"></a>
## `_error_section`

计划已经建好、但按现在的写法不能运行时，“要改的地方”一块。

```python
_error_section(errors: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`errors`|Sequence|是|无|位置或关键字。检查结果里的各条英文说明。|

### 返回说明

Section；没有错误时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/check_page.py:35`](../../../src/chronaxis/report/check_page.py#L35)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_group_section"></a>
## `_group_section`

explain里的一组说明。

```python
_group_section(title: str, items: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`title`|str|是|无|位置或关键字。组名，例如'Input signals'。|
|`items`|Sequence|是|无|位置或关键字。configuration.explanation给出的各条Item。|

### 返回说明

Section：有名称的各条排成表，第一段说明是“是什么”，其余各段是细节；不属于哪个名称的话写在表下面。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/check_page.py:40`](../../../src/chronaxis/report/check_page.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_step_section"></a>
## `_step_section`

各步骤用到哪些原始信号、由什么计算。

```python
_step_section(report: 'ExplainReport') -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|ExplainReport|是|无|位置或关键字。计划的说明。|

### 返回说明

Section；一步都没有时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/check_page.py:56`](../../../src/chronaxis/report/check_page.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_step_section-kind"></a>
### `_step_section.kind`

步骤的种类。

```python
_step_section.kind(text: str) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。ExplainNode.node_type，例如'rule:condition_duration'。|

#### 返回说明

例如'rule (condition_duration)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/check_page.py:58`](../../../src/chronaxis/report/check_page.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_reading_section"></a>
## `_reading_section`

运行时要从各来源读什么，样本至少保留多久。

```python
_reading_section(report: 'ExplainReport') -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|ExplainReport|是|无|位置或关键字。计划的说明。|

### 返回说明

Section；计划不能运行时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/check_page.py:68`](../../../src/chronaxis/report/check_page.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_explanation_sections"></a>
## `_explanation_sections`

explain自己的各块。

```python
_explanation_sections(plan: 'AnalysisPlan', report: 'ExplainReport', backend: 'str | None') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|
|`report`|ExplainReport|是|无|位置或关键字。同一计划的说明。|
|`backend`|str &#124; None|是|无|位置或关键字。命令行上指定的计算后端；没有指定时为None。|

### 返回说明

Section元组，先后与屏幕上的相同，步骤与读取两块排在设置之前。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/check_page.py:79`](../../../src/chronaxis/report/check_page.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_check_report"></a>
## `write_check_report`

配置能加载时，写出validate或explain的报告。

```python
write_check_report(folder: Path, task: str, plan: 'AnalysisPlan', validation: 'ValidationReport', report: 'ExplainReport | None', *, clock: TaskClock, config: 'str | Path', overrides: Mapping) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径，已经存在。|
|`task`|str|是|无|位置或关键字。'validate'或'explain'。|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|
|`validation`|ValidationReport|是|无|位置或关键字。检查结果。|
|`report`|ExplainReport &#124; None|是|无|位置或关键字。计划的说明；validate没有，为None。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从命令开始时计时的时钟；停下的时刻也用作报告的生成时间与文件名里的时间后缀。|
|`config`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。配置文件，照用户的写法。|
|`overrides`|Mapping|是|无|仅关键字。命令行上另给的设置，键为backend与process_count；没有给的值为None。|

### 返回说明

报告的绝对路径。

### 异常说明

FileExistsError为已有同名文件；OSError为写不出。传出前写了一半的报告已删除。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/check_page.py:94`](../../../src/chronaxis/report/check_page.py#L94)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_problem_report"></a>
## `write_problem_report`

配置有错、加载不了时，写出validate或explain的报告：每条报错、位置与改法，以及因此还没有检查的部分。

```python
write_problem_report(folder: Path, task: str, error: 'PlanValidationError', *, clock: TaskClock, config: 'str | Path', overrides: Mapping) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径，已经存在。|
|`task`|str|是|无|位置或关键字。'validate'或'explain'。|
|`error`|PlanValidationError|是|无|位置或关键字。加载时的错误，里面可以有好几条。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从命令开始时计时的时钟，见write_check_report。|
|`config`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。配置文件，照用户的写法。|
|`overrides`|Mapping|是|无|仅关键字。命令行上另给的设置，见write_check_report。|

### 返回说明

报告的绝对路径。

### 异常说明

同write_check_report。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/check_page.py:121`](../../../src/chronaxis/report/check_page.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_problem_report-place"></a>
### `write_problem_report.place`

出错的位置。

```python
write_problem_report.place(item: 'PlanValidationError') -> 'list | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|PlanValidationError|是|无|位置或关键字。一条错误。|

#### 返回说明

行列；不在主配置文件里（例如在它导入的文件里）时先写那个文件；都不知道时为None。

#### 异常说明

无。

返回类型：list &#124; None。

源码：[`src/chronaxis/report/check_page.py:136`](../../../src/chronaxis/report/check_page.py#L136)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_write"></a>
## `_write`

两种情形共用的部分：运行时间、命令行、设置与写出。

```python
_write(folder: Path, task: str, clock: TaskClock, config: 'str | Path', overrides: Mapping, *, facts: tuple=(), **content: object) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹。|
|`task`|str|是|无|位置或关键字。'validate'或'explain'。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|位置或关键字。计时的时钟。|
|`config`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。配置文件，照用户的写法。|
|`overrides`|Mapping|是|无|位置或关键字。命令行上另给的设置。|
|`facts`|tuple|否|()|仅关键字。设置一块开头另加的(标签, 值)。|
|`content`|object|否|{}|可变关键字。ReportContent的其余各项。|

### 返回说明

报告的绝对路径。

### 异常说明

同write_report。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/check_page.py:154`](../../../src/chronaxis/report/check_page.py#L154)（行号对应 Chronaxis 0.7.0 源码）。
