# `chronaxis.report.compare_page`

`chronaxis can compare`的HTML报告（HTML-REPORT-01/B3）。

2026-12-28 | [school] liuyaoze。
输入: 比对报告（文本）用的同一份字典（can_compare.CompareResult.details）；各类差异的时刻（results.frame_compare.DifferenceTimes，
    比对时顺带记下）；另加运行时间、两边文件的格式与接法、逐文件的通道改号与时间挪动、全部差异表的位置。
输出: 结果文件夹里的comparison_<时间后缀>.html，与文本报告comparison_<时间后缀>.txt同名、只是扩展名不同。
内容: 共有的七块之外，有“计数”（五种计数与按报文的差异表）与“差异”（差异位置图与前200处差异）两块；输入文件按A、B两边各一张表。
约束: 不读输入文件；不改变任何数值。位置图的横轴是两边全部文件首末帧之间的时间，用文件里记录的时间，与差异表的时间相同；
    有的文件有日期、有的没有时（只比内容时才会这样）两种时间不在一把尺子上，不画图并说明。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Figure](chronaxis.report.page.md#api-Figure)、[OutputFile](chronaxis.report.common.md#api-OutputFile)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`_inputs`](#api-_inputs)|两边的输入文件，A边在前。|
|[`_settings`](#api-_settings)|“设置”一块：比较口径，以及两边各自的接法、通道改号与时间挪动。|
|[`_count_section`](#api-_count_section)|“计数”一块：相同的帧对与四类差异各多少，有差异的报文各一行。|
|[`_chart`](#api-_chart)|差异位置图：横轴是时间，四种差异各一行。|
|[`_rest_words`](#api-_rest_words)|没有要全部差异表、差异又列不下时，明细表下面接着写的一句话：文本报告里还有多少，怎样得到全部。|
|[`write_comparison_report`](#api-write_comparison_report)|写出比对报告的HTML文件。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Sequence
from datetime import datetime
from itertools import islice
from pathlib import Path
from .common import CHART_ITEMS, DIFFERENCE_ROWS, ID_ROWS, OutputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, file_format, file_link, input_file, report_name, write_report
from .page import Column, Facts, Figure, Section, State, Table
from .._version import software_version
from ..can_compare import _hint, _result_words, _rule_lines, difference_rows, message_rows
from ..can_convert import option_lines
from ..results.frame_compare import DIFFERENCE_KINDS
from ..results.readable_text import MERGE_WORDS, count_text, time_text
from ..sources.file_merge_auto import file_merge_choice
```

</details>

<a id="api-_inputs"></a>
## `_inputs`

两边的输入文件，A边在前。

```python
_inputs(details: dict, formats: Sequence) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。比对的全部内容。|
|`formats`|Sequence|是|无|位置或关键字。两边各文件的种类，各为一个列表，与details['sides'][k]['files']一一对应。|

### 返回说明

InputFile元组；每边一组，组名写明有几个文件、比了多少帧。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/compare_page.py:30`](../../../src/chronaxis/report/compare_page.py#L30)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_settings"></a>
## `_settings`

“设置”一块：比较口径，以及两边各自的接法、通道改号与时间挪动。

```python
_settings(details: dict, sides: Sequence, folder: Path) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。比对的全部内容。|
|`sides`|Sequence|是|无|位置或关键字。两边的can_compare._Side。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹。|

### 返回说明

[(标签, 值), ...]，标签与文本报告里的相同；没有写的项值为None。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/compare_page.py:49`](../../../src/chronaxis/report/compare_page.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_count_section"></a>
## `_count_section`

“计数”一块：相同的帧对与四类差异各多少，有差异的报文各一行。

```python
_count_section(details: dict, text_report: Path, folder: Path) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。比对的全部内容。|
|`text_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文本报告的绝对路径，报文太多列不下时指向它。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，链接相对于它。|

### 返回说明

Section。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/compare_page.py:69`](../../../src/chronaxis/report/compare_page.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_chart"></a>
## `_chart`

差异位置图：横轴是时间，四种差异各一行。

```python
_chart(details: dict, times: dict) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。比对的全部内容。|
|`times`|dict|是|无|位置或关键字。每类差异的时刻，{差异的写法: DifferenceTimes}。|

### 返回说明

(部件列表, 提示列表)；没有差异时都为空，画不成图时只有提示。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/compare_page.py:86`](../../../src/chronaxis/report/compare_page.py#L86)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rest_words"></a>
## `_rest_words`

没有要全部差异表、差异又列不下时，明细表下面接着写的一句话：文本报告里还有多少，怎样得到全部。

```python
_rest_words(details: dict, text_report: Path, folder: Path, config: 'str | None') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。比对的全部内容；其中的differences就是文本报告列出的那些（最多1000处）。|
|`text_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文本报告的绝对路径。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，链接相对于它。|
|`config`|str &#124; None|是|无|位置或关键字。比对配置文件的路径；用配置文件时差异表要在配置里打开，命令行上不能给。|

### 返回说明

几段文字与链接，直接相连，见page.TableWriter.close。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/compare_page.py:109`](../../../src/chronaxis/report/compare_page.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_comparison_report"></a>
## `write_comparison_report`

写出比对报告的HTML文件。

```python
write_comparison_report(folder: Path, suffix: str, details: dict, *, sides: Sequence, times: dict, text_report: Path, table: 'Path | None', clock: TaskClock, formats: Sequence, config: 'str | None') -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径；要求了全部差异表时它已经在里面、写完并关闭。|
|`suffix`|str|是|无|位置或关键字。本次运行的时间后缀，与文本报告相同。|
|`details`|dict|是|无|位置或关键字。比对的全部内容，见can_compare.CompareResult.details。|
|`sides`|Sequence|是|无|仅关键字。两边的can_compare._Side，取文件的接法、通道改号与时间挪动。|
|`times`|dict|是|无|仅关键字。每类差异的时刻，{差异的写法: results.frame_compare.DifferenceTimes}。|
|`text_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。文本报告的绝对路径，这时还没有写出。|
|`table`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|仅关键字。全部差异表的绝对路径；没有要求时为None。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从比对开始时计时的时钟。|
|`formats`|Sequence|是|无|仅关键字。两边各文件的种类（sources.frame_kinds.frame_kind的结果），各为一个列表。|
|`config`|str &#124; None|是|无|仅关键字。比对配置文件的绝对路径；没有用配置文件时为None。|

### 返回说明

HTML文件的绝对路径。

### 异常说明

FileExistsError为已有同名文件；OSError为写不出或查不到差异表的大小。传出前写了一半的文件已删除。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/compare_page.py:125`](../../../src/chronaxis/report/compare_page.py#L125)（行号对应 Chronaxis 0.7.0 源码）。
