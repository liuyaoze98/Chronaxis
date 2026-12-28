# `chronaxis.report.inspect_page`

`chronaxis inspect --output`的HTML报告（HTML-REPORT-01/D1）。

2026-12-28 | [school] liuyaoze。
输入: input_overview.overview返回的字典，与屏幕文字、JSON输出是同一份；另加运行时间、输入的写法、DBC与CSV的读法。
输出: 结果文件夹里的inspect_report_<时间后缀>.html；这个命令没有运行记录，文件夹里只多这一个文件。
内容: 共有的几块之外，有“各文件”“各文件覆盖的时间”（两个及以上文件时才有）“报文ID”“DBC信号”“测量信号”“CSV的列”几块，
    输入里没有那种内容时不出现。屏幕上有的每一项这里都有，说明文字由input_overview里排屏幕文字的同一批函数给出。
约束: 不读输入文件，只查文件大小；不改变任何数值。覆盖图与交界处的说明只用字典里已有的首末时间。
    报文ID、信号、通道与列各最多列ID_ROWS行，完整内容在--format json的输出里。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Figure](chronaxis.report.page.md#api-Figure)、[InputFile](chronaxis.report.common.md#api-InputFile)、[Notes](chronaxis.report.page.md#api-Notes)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`overview_words`](#api-overview_words)|一句话结果：读了几个文件，有没有读不出来的。|
|[`_names`](#api-_names)|各文件在表与图里的叫法。|
|[`_moment`](#api-_moment)|一个文件里记录的首末时间。|
|[`_inputs`](#api-_inputs)|“输入文件”一块。|
|[`_inputs.row`](#api-_inputs-row)|一个文件。|
|[`_file_section`](#api-_file_section)|“各文件”一块：读不出来的文件与原因；报文文件各类帧的个数与通道；记录时间、日期参照与分析时间；信号CSV与测量文件的大概。|
|[`_file_section.time_rows`](#api-_file_section-time_rows)|各文件的时间。|
|[`_joins`](#api-_joins)|两个及以上文件时，各文件与前一个文件的时间关系。|
|[`_coverage_section`](#api-_coverage_section)|“各文件覆盖的时间”一块：图上每个文件占时间轴的哪一段，表里写交界处的重叠或空档，以及分析与转换时怎样衔接。|
|[`_file_columns`](#api-_file_columns)|几个文件的内容放在一张表里时，表的第一列写是哪个文件；只有一个文件时不要这一列。|
|[`_id_section`](#api-_id_section)|“报文ID”一块：每个文件里每个通道上的每个ID一行。|
|[`_id_section.rows`](#api-_id_section-rows)|逐个ID给出一行。|
|[`_signal_section`](#api-_signal_section)|“DBC信号”一块：每个信号的单位、换算与取值范围；DBC里有而文件里没有的报文。|
|[`_signal_section.rows`](#api-_signal_section-rows)|逐个信号给出一行。|
|[`_channel_section`](#api-_channel_section)|“测量信号”一块：MDF文件里的各组与各通道。|
|[`_channel_section.rows`](#api-_channel_section-rows)|逐个通道给出一行。|
|[`_column_section`](#api-_column_section)|“CSV的列”一块。|
|[`write_inspect_report`](#api-write_inspect_report)|写出输入概况的报告。|
|[`write_inspect_report.of`](#api-write_inspect_report-of)|有某种内容的文件。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import Counter
from collections.abc import Iterator, Sequence
from pathlib import Path
from .common import CHART_ITEMS, ID_ROWS, InputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, input_file, report_name, time_suffix, write_report
from .page import Column, Facts, Figure, Notes, Section, State, Table
from .._version import software_version
from ..input_overview import FOLLOW_SKIPPED, _short, date_reference, recorded_ns, relation_words, relative_words, same_time_lines, undated_words
from ..results.readable_format import seconds
from ..results.readable_text import MERGE_WORDS, count_text
```

</details>

<a id="api-overview_words"></a>
## `overview_words`

一句话结果：读了几个文件，有没有读不出来的。

```python
overview_words(document: dict) -> State
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。overview的返回值。|

### 返回说明

State；有文件读不出来时用醒目的颜色，这时命令的退出码是1。

### 异常说明

无。

返回类型：[State](chronaxis.report.page.md#api-State)。

源码：[`src/chronaxis/report/inspect_page.py:27`](../../../src/chronaxis/report/inspect_page.py#L27)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_names"></a>
## `_names`

各文件在表与图里的叫法。

```python
_names(files: Sequence) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|Sequence|是|无|位置或关键字。overview给出的各文件。|

### 返回说明

文件名；有别的文件同名时写完整路径，免得分不清。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/inspect_page.py:38`](../../../src/chronaxis/report/inspect_page.py#L38)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_moment"></a>
## `_moment`

一个文件里记录的首末时间。

```python
_moment(item: dict, key: str) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。一个文件的概览；key (str): 'start'或'end'。|
|`key`|str|是|无|位置或关键字。key (str): 'start'或'end'。|

### 返回说明

文字，没有日期时带单位s；没有这个时间时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/inspect_page.py:44`](../../../src/chronaxis/report/inspect_page.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_inputs"></a>
## `_inputs`

“输入文件”一块。

```python
_inputs(document: dict) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。overview的返回值。|

### 返回说明

InputFile元组；读不出来的文件也在里面，格式按扩展名写。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/inspect_page.py:52`](../../../src/chronaxis/report/inspect_page.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_inputs-row"></a>
### `_inputs.row`

一个文件。

```python
_inputs.row(item: dict) -> InputFile
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。概览。|

#### 返回说明

InputFile。

#### 异常说明

无。

返回类型：[InputFile](chronaxis.report.common.md#api-InputFile)。

源码：[`src/chronaxis/report/inspect_page.py:54`](../../../src/chronaxis/report/inspect_page.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_section"></a>
## `_file_section`

“各文件”一块：读不出来的文件与原因；报文文件各类帧的个数与通道；记录时间、日期参照与分析时间；信号CSV与测量文件的大概。

```python
_file_section(files: Sequence, names: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|Sequence|是|无|位置或关键字。overview给出的各文件。|
|`names`|Sequence|是|无|位置或关键字。各文件的叫法，与files一一对应。|

### 返回说明

Section。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:64`](../../../src/chronaxis/report/inspect_page.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_section-time_rows"></a>
### `_file_section.time_rows`

各文件的时间。

```python
_file_section.time_rows() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项与下面的列一一对应。

#### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/inspect_page.py:84`](../../../src/chronaxis/report/inspect_page.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_joins"></a>
## `_joins`

两个及以上文件时，各文件与前一个文件的时间关系。

```python
_joins(document: dict, names: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。overview的返回值；names (dict): 路径到叫法。|
|`names`|dict|是|无|位置或关键字。names (dict): 路径到叫法。|

### 返回说明

[(文件的概览, 叫法, 与前一个文件的关系或None, move_to_follow要挪多少秒或None), ...]。

### 异常说明

无。两个及以上报文文件时，它们的关系字典里已经算好，与屏幕上的相同；其余文件（测量信号文件，或只有一个报文文件时的全部文件）字典里没有，按给的先后用同样的算法从首末时间算，接在后面。

返回类型：list。

源码：[`src/chronaxis/report/inspect_page.py:107`](../../../src/chronaxis/report/inspect_page.py#L107)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_coverage_section"></a>
## `_coverage_section`

“各文件覆盖的时间”一块：图上每个文件占时间轴的哪一段，表里写交界处的重叠或空档，以及分析与转换时怎样衔接。

```python
_coverage_section(document: dict, names: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。overview的返回值。|
|`names`|Sequence|是|无|位置或关键字。各文件的叫法，与document['files']一一对应。|

### 返回说明

Section；只有一个文件时没有内容。

### 异常说明

无。没有日期的文件，时间是从它自己开头数的秒数，与别的文件不在一把尺子上，不画进图里并说明。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:133`](../../../src/chronaxis/report/inspect_page.py#L133)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_columns"></a>
## `_file_columns`

几个文件的内容放在一张表里时，表的第一列写是哪个文件；只有一个文件时不要这一列。

```python
_file_columns(pairs: Sequence) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|Sequence|是|无|位置或关键字。(叫法, 概览)，只含有这种内容的文件。|

### 返回说明

(第一列的Column元组, {叫法: 第一格的元组})；只有一个文件时两样都是空元组。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/inspect_page.py:176`](../../../src/chronaxis/report/inspect_page.py#L176)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_id_section"></a>
## `_id_section`

“报文ID”一块：每个文件里每个通道上的每个ID一行。

```python
_id_section(pairs: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|Sequence|是|无|位置或关键字。(叫法, 概览)，只含报文文件。|

### 返回说明

Section；一帧数据帧都没有时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:185`](../../../src/chronaxis/report/inspect_page.py#L185)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_id_section-rows"></a>
### `_id_section.rows`

逐个ID给出一行。

```python
_id_section.rows() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项与下面的列一一对应。

#### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/inspect_page.py:194`](../../../src/chronaxis/report/inspect_page.py#L194)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_section"></a>
## `_signal_section`

“DBC信号”一块：每个信号的单位、换算与取值范围；DBC里有而文件里没有的报文。

```python
_signal_section(pairs: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|Sequence|是|无|位置或关键字。(叫法, 概览)，只含报文文件。|

### 返回说明

Section；没有给DBC时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:210`](../../../src/chronaxis/report/inspect_page.py#L210)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_section-rows"></a>
### `_signal_section.rows`

逐个信号给出一行。

```python
_signal_section.rows() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项与下面的列一一对应。

#### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/inspect_page.py:217`](../../../src/chronaxis/report/inspect_page.py#L217)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_channel_section"></a>
## `_channel_section`

“测量信号”一块：MDF文件里的各组与各通道。

```python
_channel_section(pairs: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|Sequence|是|无|位置或关键字。(叫法, 概览)，只含有测量信号的文件。|

### 返回说明

Section；没有这样的文件时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:232`](../../../src/chronaxis/report/inspect_page.py#L232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_channel_section-rows"></a>
### `_channel_section.rows`

逐个通道给出一行。

```python
_channel_section.rows() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项与下面的列一一对应。

#### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/inspect_page.py:244`](../../../src/chronaxis/report/inspect_page.py#L244)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_column_section"></a>
## `_column_section`

“CSV的列”一块。

```python
_column_section(pairs: Sequence) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|Sequence|是|无|位置或关键字。(叫法, 概览)，只含已解码信号CSV。|

### 返回说明

Section；没有这样的文件时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/inspect_page.py:258`](../../../src/chronaxis/report/inspect_page.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_inspect_report"></a>
## `write_inspect_report`

写出输入概况的报告。

```python
write_inspect_report(folder: Path, document: dict, *, clock: TaskClock, inputs: Sequence, dbc: 'dict | None', encoding: str, delimiter: str) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径，已经存在。|
|`document`|dict|是|无|位置或关键字。input_overview.overview的返回值。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从命令开始时计时的时钟；停下的时刻也用作报告的生成时间与文件名里的时间后缀。|
|`inputs`|Sequence|是|无|仅关键字。用户在命令行上写的各个输入，原样。|
|`dbc`|dict &#124; None|是|无|仅关键字。parse_dbc_options的结果，{通道号或None: Path}；没有给DBC时为空。|
|`encoding`|str|是|无|仅关键字。读CSV用的编码；有CSV时才写。|
|`delimiter`|str|是|无|仅关键字。CSV的分隔符；有CSV时才写。|

### 返回说明

报告的绝对路径。

### 异常说明

FileExistsError为已有同名文件；OSError为写不出。传出前写了一半的报告已删除。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/inspect_page.py:266`](../../../src/chronaxis/report/inspect_page.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_inspect_report-of"></a>
### `write_inspect_report.of`

有某种内容的文件。

```python
write_inspect_report.of(key: str) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|str|是|无|位置或关键字。概览里的键，例如'messages'。|

#### 返回说明

[(叫法, 概览), ...]，没有时为空。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/inspect_page.py:283`](../../../src/chronaxis/report/inspect_page.py#L283)（行号对应 Chronaxis 0.7.0 源码）。
