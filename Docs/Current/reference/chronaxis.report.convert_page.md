# `chronaxis.report.convert_page`

`chronaxis can convert`的HTML报告（HTML-REPORT-01/B1）。

2026-12-28 | [school] liuyaoze。
输入: 转换记录用的同一份字典（can_convert.ConvertResult.details），另加字典里没有的几样——运行时间、输入文件的格式、配置文件与DBC路径、
    进程数，以及写了筛选条件时各时间段筛选前后的帧数。
输出: 结果文件夹里的conversion_report_<时间后缀>.html。
内容: 共有的七块之外，有“时间段”“筛选”“改写”“校正”四块，没有写的不出现；输出文件表多出自哪些源文件、哪个时间段、时间按什么写，
    ASC另有日期行。转换记录里有的每一项这里都有，文字由can_convert与frame_protection里排转换记录的同一批函数给出。
约束: 不读输入文件，只查输入与输出文件的大小；不改变任何数值。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Notes](chronaxis.report.page.md#api-Notes)、[OutputFile](chronaxis.report.common.md#api-OutputFile)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`_plural`](#api-_plural)|个数加单位，写法与命令结束时屏幕上的相同（没有千位分隔）。|
|[`converted_words`](#api-converted_words)|一句话结果，与命令结束时屏幕第一行说的相同。|
|[`_dated`](#api-_dated)|一个输出文件的时间有没有日期。|
|[`_settings`](#api-_settings)|“设置”一块。|
|[`_range_section`](#api-_range_section)|“时间段”一块：每段的名字、起点与终点（照用户的写法）、写出了多少帧。|
|[`_filter_section`](#api-_filter_section)|“筛选”一块：条件，以及筛选前后的帧数；截了几段时每段一行。|
|[`_edit_cells`](#api-_edit_cells)|改写表的一行。|
|[`edit_section`](#api-edit_section)|“改写”一块：用到的取值文件、关于计数器与校验码的说明，以及每条改写一行；转换与分析的报告共用。|
|[`protection_section`](#api-protection_section)|“校正”一块：每个报文一行，计数器、校验码各处理了多少帧，原文件里有多少对不上；多半写错了算法时用醒目的颜色提醒。转换与分析的报告共用。|
|[`_outputs`](#api-_outputs)|“输出文件”表的各行与另加的列。|
|[`_outputs.source`](#api-_outputs-source)|出自哪些源文件，写法与转换记录相同。|
|[`write_conversion_report`](#api-write_conversion_report)|写出转换报告。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from .common import OutputFile, ReportContent, RunInfo, TaskClock, current_command, file_format, input_file, report_name, write_report
from .page import Column, Facts, Notes, Section, State, Table
from .._version import software_version
from ..can_convert import edit_rows, filter_words, option_lines, piece_words, table_lines
from ..results.readable_text import BASIS_WORDS, MERGE_WORDS, count_text, time_text
```

</details>

<a id="api-_plural"></a>
## `_plural`

个数加单位，写法与命令结束时屏幕上的相同（没有千位分隔）。

```python
_plural(count: int, words: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。个数；words (str): 单数形式的单位。|
|`words`|str|是|无|位置或关键字。words (str): 单数形式的单位。|

### 返回说明

例如'3 BLF files'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/convert_page.py:27`](../../../src/chronaxis/report/convert_page.py#L27)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-converted_words"></a>
## `converted_words`

一句话结果，与命令结束时屏幕第一行说的相同。

```python
converted_words(document: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|

### 返回说明

例如'converted: 10 source files -> 1 BLF file'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/convert_page.py:32`](../../../src/chronaxis/report/convert_page.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_dated"></a>
## `_dated`

一个输出文件的时间有没有日期。

```python
_dated(item: dict) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。转换记录里outputs的一项。|

### 返回说明

bool。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/convert_page.py:41`](../../../src/chronaxis/report/convert_page.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_settings"></a>
## `_settings`

“设置”一块。

```python
_settings(document: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|

### 返回说明

[(标签, 值), ...]，标签与转换记录里的相同；没有写的项值为None。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/convert_page.py:46`](../../../src/chronaxis/report/convert_page.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_range_section"></a>
## `_range_section`

“时间段”一块：每段的名字、起点与终点（照用户的写法）、写出了多少帧。

```python
_range_section(document: dict) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|

### 返回说明

Section；没有截取时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/convert_page.py:62`](../../../src/chronaxis/report/convert_page.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_filter_section"></a>
## `_filter_section`

“筛选”一块：条件，以及筛选前后的帧数；截了几段时每段一行。

```python
_filter_section(document: dict, filtered: 'Sequence | None') -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|
|`filtered`|Sequence &#124; None|是|无|位置或关键字。各时间段(筛选前的帧数, 筛选后的帧数)，与截取的段一一对应，没有截取时只有一项；没有写筛选条件时为None。|

### 返回说明

Section；没有写筛选条件时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/convert_page.py:76`](../../../src/chronaxis/report/convert_page.py#L76)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_edit_cells"></a>
## `_edit_cells`

改写表的一行。

```python
_edit_cells(item: dict, dated: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。转换记录里edits的一项，或分析清单里frame_edits的一项。|
|`dated`|bool|是|无|位置或关键字。写出的时间有没有日期。|

### 返回说明

各格，先后与edit_section的列相同；转换记录里这条改写下面的每一行都在其中一格里。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/convert_page.py:97`](../../../src/chronaxis/report/convert_page.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-edit_section"></a>
## `edit_section`

“改写”一块：用到的取值文件、关于计数器与校验码的说明，以及每条改写一行；转换与分析的报告共用。

```python
edit_section(document: dict, dated: bool) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容；分析时是同样写法的edits、edit_tables与edit_note三项。|
|`dated`|bool|是|无|位置或关键字。写出的时间有没有日期。|

### 返回说明

Section；没有改写时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/convert_page.py:122`](../../../src/chronaxis/report/convert_page.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-protection_section"></a>
## `protection_section`

“校正”一块：每个报文一行，计数器、校验码各处理了多少帧，原文件里有多少对不上；多半写错了算法时用醒目的颜色提醒。转换与分析的报告共用。

```python
protection_section(document: dict) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容；分析时是同样写法的protection一项。|

### 返回说明

Section；没有打开校正时没有内容。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/convert_page.py:139`](../../../src/chronaxis/report/convert_page.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_outputs"></a>
## `_outputs`

“输出文件”表的各行与另加的列。

```python
_outputs(document: dict, folder: Path) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，输出文件已经在里面。|

### 返回说明

(OutputFile元组, 另加各列的表头元组)。没有起名的时间段、不是ASC时的日期行整列不出现。

### 异常说明

OSError为查不到输出文件的大小。

返回类型：tuple。

源码：[`src/chronaxis/report/convert_page.py:158`](../../../src/chronaxis/report/convert_page.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_outputs-source"></a>
### `_outputs.source`

出自哪些源文件，写法与转换记录相同。

```python
_outputs.source(item: dict) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。一个输出文件。|

#### 返回说明

文件名；不止一个时写个数与首尾两个。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/convert_page.py:168`](../../../src/chronaxis/report/convert_page.py#L168)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_conversion_report"></a>
## `write_conversion_report`

写出转换报告。

```python
write_conversion_report(folder: Path, suffix: str, document: dict, *, record: Path, clock: TaskClock, formats: Sequence, config: 'str | None', dbc_files: Sequence, processes: int, filtered: 'Sequence | None') -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径，输出文件已经在里面。|
|`suffix`|str|是|无|位置或关键字。本次运行的时间后缀，与转换记录相同。|
|`document`|dict|是|无|位置或关键字。转换记录的内容，见can_convert.ConvertResult.details。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。转换记录的绝对路径，这时还没有写出。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从转换开始时计时的时钟。|
|`formats`|Sequence|是|无|仅关键字。各输入文件的种类（sources.frame_kinds.frame_kind的结果），与document['files']一一对应。|
|`config`|str &#124; None|是|无|仅关键字。转换配置文件的绝对路径；没有用配置文件时为None。|
|`dbc_files`|Sequence|是|无|仅关键字。用到的DBC，每个通道一条文字，例如'channel 1: C:/data/car.dbc'。|
|`processes`|int|是|无|仅关键字。最多用几个进程。|
|`filtered`|Sequence &#124; None|是|无|仅关键字。各时间段(筛选前的帧数, 筛选后的帧数)；没有写筛选条件时为None。|

### 返回说明

报告的绝对路径。

### 异常说明

FileExistsError为已有同名文件；OSError为写不出或查不到输出文件的大小。传出前写了一半的报告已删除。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/convert_page.py:185`](../../../src/chronaxis/report/convert_page.py#L185)（行号对应 Chronaxis 0.7.0 源码）。
