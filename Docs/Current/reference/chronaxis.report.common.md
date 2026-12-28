# `chronaxis.report.common`

所有报告都有的七块内容、报告的文件名与写出（HTML-REPORT-01/A3）。

2026-12-28 | [school] liuyaoze。
输入: 一份与任务类型无关的内容ReportContent，由各任务用已经算好的结果填写；这类任务自己的块放在它的sections里。
输出: 结果文件夹里的一个HTML文件。
流程: content_sections把内容排成固定先后的块（抬头、运行、输入文件、设置、任务自己的块、输出文件、提示、运行记录），
    没有内容的块由page跳过；write_report独占新建文件并写出，中途出错时删掉写了一半的文件，异常原样传出。
文件名: 与运行记录用同一个时间后缀，后缀不在这里产生。can convert、can decode、can compare在开始写之前自己取一次后缀，
    用report_name拼出报告名；inspect、validate、explain没有运行记录，也只写这一个文件，后缀用报告生成的时刻，写法相同；
    run与batch run的名字由results.publication.PublicationNames统一分配（它同时检查重名），把logical_name加进它的名单即可，
    拼出来的名字与report_name相同。
约束: 不读输入文件的内容，只查文件大小；除TaskClock计时外不取当前时间；不改变任何数值。只用标准库。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Header](chronaxis.report.page.md#api-Header)、[Link](chronaxis.report.page.md#api-Link)、[Notes](chronaxis.report.page.md#api-Notes)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[Record](chronaxis.report.page.md#api-Record)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)

## 对象导航

|对象|用途|
|---|---|
|[`logical_name`](#api-logical_name)|没有时间后缀的报告名，交给PublicationNames分配带后缀的正式名字。|
|[`report_name`](#api-report_name)|带时间后缀的报告名。|
|[`time_suffix`](#api-time_suffix)|没有运行记录的命令（inspect、validate、explain）的报告用的时间后缀，写法与别的结果文件相同。|
|[`show_and_write`](#api-show_and_write)|inspect、validate、explain写了--output时用：先把结果给到屏幕上，再写报告，最后多写一行报告的路径。|
|[`command_text`](#api-command_text)|把命令行参数写回一行。|
|[`command_line`](#api-command_line)|命令行入口用它包住一次任务，写报告的代码由current_command、current_config取得参数与配置文件；公开的Python函数因此不必多参数。|
|[`current_command`](#api-current_command)|当前这次命令的参数文字。|
|[`current_config`](#api-current_config)|当前这次命令用的配置文件。|
|[`file_format`](#api-file_format)|输入文件表里写的格式名称。|
|[`RunTime`](#api-RunTime)|一次任务的起止时刻与耗时。|
|[`TaskClock`](#api-TaskClock)|给一次任务计时：任务开始时创建，写报告之前调用stop。|
|[`TaskClock.__init__`](#api-TaskClock-__init__)|记下开始时刻。|
|[`TaskClock.stop`](#api-TaskClock-stop)|量到此刻为止的耗时；可以调用多次，每次都从创建时算起。|
|[`moment_text`](#api-moment_text)|把时刻写成与运行记录相同的样子。|
|[`elapsed_text`](#api-elapsed_text)|把耗时写成给人看的样子。|
|[`size_text`](#api-size_text)|把文件大小写成给人看的样子。|
|[`count_words`](#api-count_words)|把个数写成带单位的文字。|
|[`relative_link`](#api-relative_link)|算出从报告所在文件夹到一个文件的相对路径，文件夹整体搬走后仍然有效。|
|[`InputFile`](#api-InputFile)|输入文件表的一行。用input_file构造，大小会自动查好。|
|[`input_file`](#api-input_file)|查文件大小，拼出输入文件表的一行；不打开文件。|
|[`OutputFile`](#api-OutputFile)|输出文件表的一行。|
|[`RunInfo`](#api-RunInfo)|“运行”一块的内容。|
|[`ReportContent`](#api-ReportContent)|一份报告的全部内容，与任务类型无关；各类任务只往里填。没有内容的项留默认值，对应的块不会出现。|
|[`filled_columns`](#api-filled_columns)|去掉一个值都没有的列，不在报告里留整列空白。|
|[`_input_table`](#api-_input_table)|一组输入文件的表。|
|[`_input_parts`](#api-_input_parts)|“输入文件”一块。|
|[`file_link`](#api-file_link)|指向一个结果文件的链接，各处都用它写结果文件的名字。|
|[`_output_table`](#api-_output_table)|“输出文件”一块的表。|
|[`content_sections`](#api-content_sections)|把报告内容排成抬头与各块。|
|[`write_report`](#api-write_report)|写出报告文件。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from typing import TextIO
from .page import Column, Facts, Header, Link, Notes, Record, Section, State, Table, write_page
from ..results.readable_text import count_text
```

</details>

<a id="api-logical_name"></a>
## `logical_name`

没有时间后缀的报告名，交给PublicationNames分配带后缀的正式名字。

```python
logical_name(task: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`task`|str|是|无|位置或关键字。任务类型，REPORTS的键。|

### 返回说明

例如'run_report.html'。

### 异常说明

KeyError为没有这类任务。

返回类型：str。

源码：[`src/chronaxis/report/common.py:52`](../../../src/chronaxis/report/common.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-report_name"></a>
## `report_name`

带时间后缀的报告名。

```python
report_name(task: str, suffix: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`task`|str|是|无|位置或关键字。任务类型，REPORTS的键。|
|`suffix`|str|是|无|位置或关键字。本次运行的时间后缀，与运行记录用的是同一个，例如'20261228_101530_123456'。|

### 返回说明

例如'conversion_report_20261228_101530_123456.html'。

### 异常说明

KeyError为没有这类任务。

返回类型：str。

源码：[`src/chronaxis/report/common.py:60`](../../../src/chronaxis/report/common.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_suffix"></a>
## `time_suffix`

没有运行记录的命令（inspect、validate、explain）的报告用的时间后缀，写法与别的结果文件相同。

```python
time_suffix(moment: datetime) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moment`|datetime|是|无|位置或关键字。报告生成的时刻。|

### 返回说明

例如'20261228_101530_123456'，精确到微秒。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:71`](../../../src/chronaxis/report/common.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-show_and_write"></a>
## `show_and_write`

inspect、validate、explain写了--output时用：先把结果给到屏幕上，再写报告，最后多写一行报告的路径。

```python
show_and_write(document: dict, text: 'str | None', write: Callable, stream: 'TextIO | None'=None) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。命令的JSON内容；写出报告后加上html_report一项。|
|`text`|str &#124; None|是|无|位置或关键字。屏幕上的文字；None表示要的是JSON。|
|`write`|Callable|是|无|位置或关键字。不带参数，写出报告并返回它的绝对路径。|
|`stream`|TextIO &#124; None|否|None|位置或关键字。text写到哪里；None为标准输出，配置有错时是错误输出。报告的路径总写到标准输出。|

### 返回说明

None。

### 异常说明

write的异常原样传出；这时结果已经在屏幕上（JSON里没有html_report），读了很久的输入不会白读。

返回类型：None。

源码：[`src/chronaxis/report/common.py:79`](../../../src/chronaxis/report/common.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-command_text"></a>
## `command_text`

把命令行参数写回一行。

```python
command_text(arguments: Sequence) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|Sequence|是|无|位置或关键字。chronaxis后面的各个参数，已经由系统分好、去掉了引号。|

### 返回说明

例如'chronaxis can convert C:/data/a.blf --name "{source}_cut"'；含空格、花括号等的参数加双引号，里面的双引号写成\"。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:100`](../../../src/chronaxis/report/common.py#L100)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-command_line"></a>
## `command_line`

命令行入口用它包住一次任务，写报告的代码由current_command、current_config取得参数与配置文件；公开的Python函数因此不必多参数。

```python
command_line(arguments: 'Sequence | None', config: 'str | Path | None'=None) -> Iterator
```

装饰器：`contextmanager`。

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|Sequence &#124; None|是|无|位置或关键字。chronaxis后面的各个参数；None表示不知道，报告里就不写。|
|`config`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。这次用的配置文件，照用户的写法；写报告的代码自己知道配置文件时不用给。|

### 返回说明

上下文管理器，离开时恢复原来的内容。

### 异常说明

里面的异常原样传出。

返回类型：Iterator。

源码：[`src/chronaxis/report/common.py:111`](../../../src/chronaxis/report/common.py#L111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-current_command"></a>
## `current_command`

当前这次命令的参数文字。

```python
current_command() -> 'str | None'
```

参数：无显式参数。


### 参数说明

无。

### 返回说明

command_text的结果；不是从命令行运行时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/common.py:126`](../../../src/chronaxis/report/common.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-current_config"></a>
## `current_config`

当前这次命令用的配置文件。

```python
current_config() -> 'str | None'
```

参数：无显式参数。


### 参数说明

无。

### 返回说明

绝对路径；命令行入口没有给，或不是从命令行运行时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/common.py:131`](../../../src/chronaxis/report/common.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_format"></a>
## `file_format`

输入文件表里写的格式名称。

```python
file_format(kind: str, path: 'str | Path') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|str|是|无|位置或关键字。报文文件的种类，sources.frame_kinds.frame_kind给出的'asc'、'blf'、'mdf'或'csv'。|
|`path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件路径；MDF文件按扩展名写MF4或MDF。|

### 返回说明

例如'BLF'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:136`](../../../src/chronaxis/report/common.py#L136)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunTime"></a>
## `RunTime`

一次任务的起止时刻与耗时。

```python
class RunTime(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`started`|datetime|类成员，不作为构造参数填写|无|开始时刻，带时区。|
|`finished`|datetime|类成员，不作为构造参数填写|无|结束时刻，带时区。|
|`elapsed_ns`|int|类成员，不作为构造参数填写|无|耗时（纳秒）；用单调时钟量的，不受中途校准系统时间影响，所以不一定正好等于两个时刻的差。|

源码：[`src/chronaxis/report/common.py:147`](../../../src/chronaxis/report/common.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TaskClock"></a>
## `TaskClock`

给一次任务计时：任务开始时创建，写报告之前调用stop。

```python
TaskClock()
```


源码：[`src/chronaxis/report/common.py:155`](../../../src/chronaxis/report/common.py#L155)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TaskClock-__init__"></a>
### `TaskClock.__init__`

记下开始时刻。

```python
TaskClock.__init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/common.py:158`](../../../src/chronaxis/report/common.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TaskClock-stop"></a>
### `TaskClock.stop`

量到此刻为止的耗时；可以调用多次，每次都从创建时算起。

```python
TaskClock.stop() -> RunTime
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RunTime。

#### 异常说明

无。

返回类型：[RunTime](chronaxis.report.common.md#api-RunTime)。

源码：[`src/chronaxis/report/common.py:163`](../../../src/chronaxis/report/common.py#L163)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-moment_text"></a>
## `moment_text`

把时刻写成与运行记录相同的样子。

```python
moment_text(moment: datetime) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moment`|datetime|是|无|位置或关键字。时刻；带时区时写出与UTC的差。|

### 返回说明

例如'2026-12-28 10:15:30 +08:00'，到秒为止，不四舍五入。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:169`](../../../src/chronaxis/report/common.py#L169)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-elapsed_text"></a>
## `elapsed_text`

把耗时写成给人看的样子。

```python
elapsed_text(elapsed_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`elapsed_ns`|int|是|无|位置或关键字。耗时（纳秒），不为负。|

### 返回说明

不到1分钟写两位小数的秒，例如'3.47 s'；更长的四舍五入到整秒，写'2 min 05 s'或'1 h 02 min 05 s'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:178`](../../../src/chronaxis/report/common.py#L178)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-size_text"></a>
## `size_text`

把文件大小写成给人看的样子。

```python
size_text(size: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`size`|int|是|无|位置或关键字。字节数，不为负。|

### 返回说明

不到1000字节写'532 bytes'；更大的按1000进位，四舍五入到一位小数，例如'1.9 MB'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:192`](../../../src/chronaxis/report/common.py#L192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-count_words"></a>
## `count_words`

把个数写成带单位的文字。

```python
count_words(count: int, unit: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。个数，不为负。|
|`unit`|str|是|无|位置或关键字。单数形式的英文单位，例如'row'、'frame'。|

### 返回说明

例如'1 row'、'12,345 frames'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/common.py:208`](../../../src/chronaxis/report/common.py#L208)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-relative_link"></a>
## `relative_link`

算出从报告所在文件夹到一个文件的相对路径，文件夹整体搬走后仍然有效。

```python
relative_link(target: Path, folder: Path) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件的绝对路径；不要求已经存在。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。报告最终所在的文件夹，绝对路径。|

### 返回说明

用/分隔的相对路径；第一段里有冒号时前面加./，免得被当成网址协议。Windows上两者在不同盘时没有相对路径，返回None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/common.py:219`](../../../src/chronaxis/report/common.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-InputFile"></a>
## `InputFile`

输入文件表的一行。用input_file构造，大小会自动查好。

```python
class InputFile(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str|类成员，不作为构造参数填写|无|文件路径，照运行记录里的写法。|
|`format`|str|类成员，不作为构造参数填写|无|格式，例如'BLF'、'ASC'。|
|`size`|int &#124; None|类成员，不作为构造参数填写|无|字节数；写报告时文件已经不在了为None。|
|`frames`|int &#124; None|类成员，不作为构造参数填写|None|帧数；任务没有统计时为None。|
|`first`|str &#124; None|类成员，不作为构造参数填写|None|第一帧的时间，照运行记录里的写法；不知道时为None。|
|`last`|str &#124; None|类成员，不作为构造参数填写|None|最后一帧的时间，照运行记录里的写法；不知道时为None。|
|`group`|str &#124; None|类成员，不作为构造参数填写|None|属于哪一组，例如比对的A边；同一组的文件放在一张表里，组名是表的小标题。None表示不分组。|

源码：[`src/chronaxis/report/common.py:235`](../../../src/chronaxis/report/common.py#L235)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-input_file"></a>
## `input_file`

查文件大小，拼出输入文件表的一行；不打开文件。

```python
input_file(path: 'str | Path', format: str, *, frames: 'int | None'=None, first: 'str | None'=None, last: 'str | None'=None, group: 'str | None'=None) -> InputFile
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件路径。|
|`format`|str|是|无|位置或关键字。格式名称。|
|`frames`|int &#124; None|否|None|仅关键字。帧数；任务本来就统计了时才给。|
|`first`|str &#124; None|否|None|仅关键字。第一帧的时间文字；任务本来就知道时才给。|
|`last`|str &#124; None|否|None|仅关键字。最后一帧的时间文字；任务本来就知道时才给。|
|`group`|str &#124; None|否|None|仅关键字。属于哪一组，见InputFile；不分组时为None。|

### 返回说明

InputFile。

### 异常说明

无；查不到大小时（例如文件在任务结束前被移走）大小为None，不让已经完成的任务因此失败。

返回类型：[InputFile](chronaxis.report.common.md#api-InputFile)。

源码：[`src/chronaxis/report/common.py:247`](../../../src/chronaxis/report/common.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-OutputFile"></a>
## `OutputFile`

输出文件表的一行。

```python
class OutputFile(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|类成员，不作为构造参数填写|无|文件最终的绝对路径；报告里写成相对链接。|
|`size`|int|类成员，不作为构造参数填写|无|字节数。文件还在临时文件夹里时由调用方在那里查。|
|`count`|int &#124; None|类成员，不作为构造参数填写|None|行数或帧数；没有时为None。|
|`unit`|str|类成员，不作为构造参数填写|'row'|count的单位，单数形式，例如'row'、'frame'。|
|`first`|str &#124; None|类成员，不作为构造参数填写|None|内容开始的时间，照运行记录里的写法；没有时为None。|
|`last`|str &#124; None|类成员，不作为构造参数填写|None|内容结束的时间，照运行记录里的写法；没有时为None。|
|`extra`|tuple|类成员，不作为构造参数填写|()|这类任务另加的列的内容，个数与ReportContent.output_columns相同。|

源码：[`src/chronaxis/report/common.py:267`](../../../src/chronaxis/report/common.py#L267)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunInfo"></a>
## `RunInfo`

“运行”一块的内容。

```python
class RunInfo(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time`|[RunTime](chronaxis.report.common.md#api-RunTime)|类成员，不作为构造参数填写|无|起止时刻与耗时。|
|`config`|str &#124; None|类成员，不作为构造参数填写|None|配置文件路径；没有用配置文件时为None。|
|`command`|str &#124; None|类成员，不作为构造参数填写|None|命令行参数，见current_command；从Python调用时为None。|
|`processes`|int &#124; None|类成员，不作为构造参数填写|None|进程数；不适用时为None。|
|`backend`|str &#124; None|类成员，不作为构造参数填写|None|计算后端；只有分析有。|

源码：[`src/chronaxis/report/common.py:279`](../../../src/chronaxis/report/common.py#L279)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReportContent"></a>
## `ReportContent`

一份报告的全部内容，与任务类型无关；各类任务只往里填。没有内容的项留默认值，对应的块不会出现。

```python
class ReportContent(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`task`|str|类成员，不作为构造参数填写|无|任务类型，REPORTS的键，决定标题与文件名。|
|`result`|[State](chronaxis.report.page.md#api-State)|类成员，不作为构造参数填写|无|一句话结果，文字与命令结束时屏幕上那句相同；颜色由调用方定。|
|`created`|datetime|类成员，不作为构造参数填写|无|报告生成的时刻，由调用方给出，与运行记录里的相同。|
|`version`|str|类成员，不作为构造参数填写|无|程序版本，由调用方给出。|
|`run`|[RunInfo](chronaxis.report.common.md#api-RunInfo)|类成员，不作为构造参数填写|无|配置、起止时刻、耗时、进程数、后端。|
|`inputs`|tuple|类成员，不作为构造参数填写|()|各输入文件InputFile，按任务读取的先后。|
|`dbc_files`|tuple|类成员，不作为构造参数填写|()|用到的DBC路径。|
|`settings`|tuple|类成员，不作为构造参数填写|()|实际生效的设置，若干个(标签, 值)；值为None的不显示。|
|`outputs`|tuple|类成员，不作为构造参数填写|()|各输出文件OutputFile。|
|`output_columns`|tuple|类成员，不作为构造参数填写|()|输出文件表另加的列的表头文字。|
|`notes`|tuple|类成员，不作为构造参数填写|()|提示，每条一段文字。|
|`records`|tuple|类成员，不作为构造参数填写|()|运行记录文件最终的绝对路径Path；写报告时可以还没写出。|
|`sections`|tuple|类成员，不作为构造参数填写|()|这类任务自己的块Section，排在“设置”与“输出文件”之间。|

源码：[`src/chronaxis/report/common.py:289`](../../../src/chronaxis/report/common.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-filled_columns"></a>
## `filled_columns`

去掉一个值都没有的列，不在报告里留整列空白。

```python
filled_columns(columns: Sequence) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|Sequence|是|无|位置或关键字。若干个(Column, 各行的值)；没有值的格子是None。|

### 返回说明

至少有一个值的那些，先后不变。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/common.py:307`](../../../src/chronaxis/report/common.py#L307)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_input_table"></a>
## `_input_table`

一组输入文件的表。

```python
_input_table(files: Sequence, title: 'str | None') -> Table
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|Sequence|是|无|位置或关键字。这一组的InputFile。|
|`title`|str &#124; None|是|无|位置或关键字。表的小标题；None表示不写。|

### 返回说明

Table；帧数与首末时间三列各自只在至少有一个文件给了值时才出现。

### 异常说明

无。

返回类型：[Table](chronaxis.report.page.md#api-Table)。

源码：[`src/chronaxis/report/common.py:315`](../../../src/chronaxis/report/common.py#L315)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_input_parts"></a>
## `_input_parts`

“输入文件”一块。

```python
_input_parts(content: ReportContent) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`content`|[ReportContent](chronaxis.report.common.md#api-ReportContent)|是|无|位置或关键字。报告内容。|

### 返回说明

各组的文件表（先后为各组第一个文件的先后）与DBC几个部件。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/common.py:332`](../../../src/chronaxis/report/common.py#L332)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_link"></a>
## `file_link`

指向一个结果文件的链接，各处都用它写结果文件的名字。

```python
file_link(path: Path, folder: Path) -> 'Link | str'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件最终的绝对路径。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。报告最终所在的文件夹。|

### 返回说明

显示相对路径的链接；没有相对路径（不在同一个盘）时只写绝对路径，不加链接。

### 异常说明

无。

返回类型：[Link](chronaxis.report.page.md#api-Link) &#124; str。

源码：[`src/chronaxis/report/common.py:340`](../../../src/chronaxis/report/common.py#L340)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_output_table"></a>
## `_output_table`

“输出文件”一块的表。

```python
_output_table(content: ReportContent, folder: Path) -> Table
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`content`|[ReportContent](chronaxis.report.common.md#api-ReportContent)|是|无|位置或关键字。报告内容。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。报告最终所在的文件夹，链接相对于它。|

### 返回说明

Table；行数或帧数、起止时间各列只在至少有一个文件给了值时才出现。

### 异常说明

无；另加的列个数不对时写出时ValueError。

返回类型：[Table](chronaxis.report.page.md#api-Table)。

源码：[`src/chronaxis/report/common.py:352`](../../../src/chronaxis/report/common.py#L352)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-content_sections"></a>
## `content_sections`

把报告内容排成抬头与各块。

```python
content_sections(content: ReportContent, folder: Path) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`content`|[ReportContent](chronaxis.report.common.md#api-ReportContent)|是|无|位置或关键字。报告内容。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。报告最终所在的文件夹，绝对路径；输出文件与运行记录的链接相对于它。|

### 返回说明

(Header, Section列表)。七块的先后固定，任务自己的块在“设置”与“输出文件”之间；没有内容的块也在列表里，由write_page跳过。

### 异常说明

KeyError为没有这类任务。

返回类型：tuple。

源码：[`src/chronaxis/report/common.py:370`](../../../src/chronaxis/report/common.py#L370)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_report"></a>
## `write_report`

写出报告文件。

```python
write_report(path: Path, content: ReportContent, folder: 'Path | None'=None) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。要新建的文件；所在文件夹必须已经存在。|
|`content`|[ReportContent](chronaxis.report.common.md#api-ReportContent)|是|无|位置或关键字。报告内容；其中的迭代器在这里走完，所以同一份内容只能写一次。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。报告最终所在的文件夹，绝对路径；先写在临时文件夹里、随后移走时要给出，None表示就是path所在的文件夹。|

### 返回说明

path。

### 异常说明

FileExistsError为已有同名文件，原文件不动；其余异常（磁盘满、内容里的迭代器出错、取消）原样传出，传出前删掉本次写了一半的文件，删不掉时在异常里附一句说明。换行固定写\n，不随系统变化，同样的内容在各系统上写出相同的字节。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/common.py:392`](../../../src/chronaxis/report/common.py#L392)（行号对应 Chronaxis 0.7.0 源码）。
