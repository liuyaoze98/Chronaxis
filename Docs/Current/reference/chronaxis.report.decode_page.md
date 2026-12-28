# `chronaxis.report.decode_page`

`chronaxis can decode`的HTML报告（HTML-REPORT-01/B2）。

2026-12-28 | [school] liuyaoze。
输入: 解码记录用的同一份字典（can_decode.DecodeResult.details）；各信号的说明取自写说明表<名称>_signals.csv的同一批
    results.frame_decoding.DecodedColumn（写MF4时没有说明表，这些内容也在）；另加运行时间、输入文件的格式、配置文件路径与进程数。
输出: 结果文件夹里的decode_report_<时间后缀>.html。
内容: 共有的七块之外，有“帧数”（读到、解出、按原因跳过，按报文列出跳过的帧）与“信号”两块；输出文件表多列数与精确的字节数。
约束: 不读输入文件，也不回头读写出的表；不改变任何数值。信号表与跳过的报文表有行数上限，完整内容分别在说明表与解码记录里。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[OutputFile](chronaxis.report.common.md#api-OutputFile)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`decoded_words`](#api-decoded_words)|一句话结果，与命令结束时屏幕第一行说的相同。|
|[`_settings`](#api-_settings)|“设置”一块。|
|[`_frame_section`](#api-_frame_section)|“帧数”一块：读到、解出、按原因跳过的帧数；按报文列出的几种各占一行。|
|[`_frame_section.rows`](#api-_frame_section-rows)|逐个给出有帧被跳过（或只解出一部分）的报文。|
|[`_signal_section`](#api-_signal_section)|“信号”一块：每个信号一行，先后与说明表相同。|
|[`_signal_section.rows`](#api-_signal_section-rows)|逐个信号给出一行。|
|[`_outputs`](#api-_outputs)|“输出文件”表的各行与另加的列。|
|[`write_decode_report`](#api-write_decode_report)|写出解码报告。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from .common import ID_ROWS, OutputFile, ReportContent, RunInfo, TaskClock, count_words, current_command, file_format, file_link, input_file, report_name, write_report
from .page import Column, Facts, Section, State, Table
from .._version import software_version
from ..can_convert import filter_words, option_lines
from ..planning.frame_signals import frame_id_text
from ..results.readable_text import MERGE_WORDS, count_text, time_text
```

</details>

<a id="api-decoded_words"></a>
## `decoded_words`

一句话结果，与命令结束时屏幕第一行说的相同。

```python
decoded_words(details: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。解码记录的内容。|

### 返回说明

例如'decoded: 22 frames read, 18 decoded -> 14 signals in 1 CSV file'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/decode_page.py:40`](../../../src/chronaxis/report/decode_page.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_settings"></a>
## `_settings`

“设置”一块。

```python
_settings(details: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。解码记录的内容。|

### 返回说明

[(标签, 值), ...]，标签与解码记录里的相同；没有写的项值为None。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/decode_page.py:51`](../../../src/chronaxis/report/decode_page.py#L51)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_section"></a>
## `_frame_section`

“帧数”一块：读到、解出、按原因跳过的帧数；按报文列出的几种各占一行。

```python
_frame_section(details: dict, record: Path, folder: Path) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。解码记录的内容。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。解码记录的绝对路径，报文太多列不下时指向它。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，链接相对于它。|

### 返回说明

Section。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/decode_page.py:69`](../../../src/chronaxis/report/decode_page.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_section-rows"></a>
### `_frame_section.rows`

逐个给出有帧被跳过（或只解出一部分）的报文。

```python
_frame_section.rows()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项(原因, 报文, 帧数)。

#### 异常说明

无。

源码：[`src/chronaxis/report/decode_page.py:84`](../../../src/chronaxis/report/decode_page.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_section"></a>
## `_signal_section`

“信号”一块：每个信号一行，先后与说明表相同。

```python
_signal_section(details: dict, columns: Sequence, folder: Path) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。解码记录的内容。|
|`columns`|Sequence|是|无|位置或关键字。全部信号的DecodedColumn，按列的先后，包括一次也没取到值的。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，链接相对于它。|

### 返回说明

Section；分成几个文件时另有一列写信号在哪个文件里。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/decode_page.py:96`](../../../src/chronaxis/report/decode_page.py#L96)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_section-rows"></a>
### `_signal_section.rows`

逐个信号给出一行。

```python
_signal_section.rows()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，每项与下面的列一一对应。

#### 异常说明

无。

源码：[`src/chronaxis/report/decode_page.py:112`](../../../src/chronaxis/report/decode_page.py#L112)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_outputs"></a>
## `_outputs`

“输出文件”表的各行与另加的列。

```python
_outputs(details: dict, folder: Path) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。解码记录的内容。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹，输出文件已经在里面。|

### 返回说明

(OutputFile元组, 另加各列的表头元组)；MF4写组数与记录数，CSV写列数与行数，说明表排在最后。

### 异常说明

OSError为查不到说明表的大小。

返回类型：tuple。

源码：[`src/chronaxis/report/decode_page.py:124`](../../../src/chronaxis/report/decode_page.py#L124)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_decode_report"></a>
## `write_decode_report`

写出解码报告。

```python
write_decode_report(folder: Path, suffix: str, details: dict, columns: Sequence, *, record: Path, clock: TaskClock, formats: Sequence, config: 'str | None', processes: int) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径，输出文件已经在里面。|
|`suffix`|str|是|无|位置或关键字。本次运行的时间后缀，与解码记录相同。|
|`details`|dict|是|无|位置或关键字。解码记录的内容，见can_decode.DecodeResult.details。|
|`columns`|Sequence|是|无|位置或关键字。全部信号的results.frame_decoding.DecodedColumn，按列的先后。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。解码记录的绝对路径，这时还没有写出。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock)|是|无|仅关键字。从解码开始时计时的时钟。|
|`formats`|Sequence|是|无|仅关键字。各输入文件的种类（sources.frame_kinds.frame_kind的结果），与details['files']一一对应。|
|`config`|str &#124; None|是|无|仅关键字。解码配置文件的绝对路径；没有用配置文件时为None。|
|`processes`|int|是|无|仅关键字。最多用几个进程。|

### 返回说明

报告的绝对路径。

### 异常说明

FileExistsError为已有同名文件；OSError为写不出或查不到输出文件的大小。传出前写了一半的报告已删除。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/decode_page.py:143`](../../../src/chronaxis/report/decode_page.py#L143)（行号对应 Chronaxis 0.7.0 源码）。
