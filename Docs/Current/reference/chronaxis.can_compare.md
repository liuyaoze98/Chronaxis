# `chronaxis.can_compare`

两份报文文件逐帧比对（CAN-TOOLS-02/B1—B3，BL-05）：`chronaxis can compare`命令与`compare_can_files`函数。

做什么: 比较两份（或两组）ASC、BLF报文文件是否一帧不差（用配置文件时还可比原始报文CSV），报告缺帧、多帧、内容不同、
    时间不同的位置与数量。例如核对转换、导出前后，或两台设备记录的同一段数据。不分析、不解码、不需要DBC。
输入: A边与B边各是一个文件、目录或通配符（命令行），或一个比对配置文件（.yaml/.yml/.json，sources写两个来源）。
    一边有多个文件时按file_merge接成一路（默认按时间排，与转换命令相同；ASC分卷按日期对齐、move_to_follow都照旧）。
比较口径: 见results.frame_compare。默认全部内容都比、时间容差1微秒、时间窗1秒；可不比时间、通道或方向；
    可给某个文件挪时间、改通道号后再比；可只比一部分报文（ID、通道）或一段时间。
输出: 不写--output时只在屏幕上给结论与前20处差异，不写文件；写了时在结果目录写比对报告`comparison_<时间后缀>.txt`
    （纯文本、英文：结论、两边的文件、比较口径、按报文的统计、前1000处差异），默认另写给人在浏览器里看的`comparison_<时间后缀>.html`
    （HTML-REPORT-01，见report.compare_page），要求时另写全部差异表`differences_<时间后缀>.csv`。
    文件不覆盖已有文件；失败时只删本次自己写的文件。
退出码（命令行）: 两边相同0；有差异3；读写失败1；参数或配置错误2。
依赖: 读取复用直接导出的扫描器与按时间归并（results.direct_frame_export的read_groups），配对见results.frame_compare。
约束: 不读写RefProjects；不修改输入文件；内存只与一个时间窗内的帧数有关（只比内容时与每个报文的一批帧有关）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)、[DifferenceSink](chronaxis.results.frame_compare.md#api-DifferenceSink)、[FileOptions](chronaxis.can_convert_files.md#api-FileOptions)、[FrameComparer](chronaxis.results.frame_compare.md#api-FrameComparer)、[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`CompareResult`](#api-CompareResult)|一次比对的结果。|
|[`_Side`](#api-_Side)|一边的读取准备与读到的情况。|
|[`compare_can_files`](#api-compare_can_files)|逐帧比较两份（或两组）报文文件，找出缺帧、多帧、内容不同与时间不同。|
|[`_Request`](#api-_Request)|整理后的比对请求。|
|[`_duration`](#api-_duration)|核对一个时长写法。|
|[`_rule`](#api-_rule)|整理比较口径。|
|[`_request`](#api-_request)|把参数或比对配置文件整理成_Request。|
|[`_split_options`](#api-_split_options)|把命令行的逐文件选项按两边分开。|
|[`_from_file`](#api-_from_file)|读比对配置文件。|
|[`_side`](#api-_side)|建立一边的只读计划并定下文件接法。|
|[`_run`](#api-_run)|读两边、比对、写报告。|
|[`_run.write_row`](#api-_run-write_row)|把一处差异写进差异表。|
|[`_read`](#api-_read)|读两边的帧交给比对器：每次从“读得落后”的一边取下一组，两边一起往前走，内存只与比对器待处理的帧有关。|
|[`_record_files`](#api-_record_files)|累计一边各文件参与比较的帧数与首末帧的记录时间（只比一段时间时frames已只含段内的帧）。|
|[`_check_dates`](#api-_check_dates)|按时间比时，一边有日期、另一边没有，时间就没法比：报错并说明怎么办。|
|[`_details`](#api-_details)|整理比对的全部内容（供报告、屏幕与程序读）。|
|[`_filter_text`](#api-_filter_text)|把筛选条件写成一句英文。|
|[`id_text`](#api-id_text)|报文ID的写法。|
|[`_side_time`](#api-_side_time)|一边一帧的显示时间：换回文件里记录的时钟；有日期写日期时间，没有写秒数。|
|[`_file_name`](#api-_file_name)|一边一帧所在的文件名。|
|[`_frame_words`](#api-_frame_words)|一帧的内容写法：数据字节、远程帧或错误帧，发送方向时加Tx。|
|[`_difference_words`](#api-_difference_words)|一处差异的说明。|
|[`difference_rows`](#api-difference_rows)|逐处给出留下的差异明细，文本报告、屏幕与HTML报告共用。|
|[`_difference_lines`](#api-_difference_lines)|差异明细的各行（对齐成列）。|
|[`_result_words`](#api-_result_words)|结论的一句话。|
|[`delta_text`](#api-delta_text)|把时间差写成好读的写法：不到1毫秒写us、不到1秒写ms（3位小数），否则写s（6位小数）。|
|[`shift_text`](#api-shift_text)|把时间差写成--time-shift能直接用的写法（数字紧跟单位s，去掉多余的0）。|
|[`duration_text`](#api-duration_text)|把时长写成最顺手的单位：整秒写s、整毫秒写ms、整微秒写us，否则写ns。|
|[`_rule_lines`](#api-_rule_lines)|比较口径的几行。|
|[`_hint`](#api-_hint)|时钟不同的提示。|
|[`_side_lines`](#api-_side_lines)|两边的文件：每边一行总数，每个文件一行帧数与首末帧时间。|
|[`message_rows`](#api-message_rows)|按报文的统计，只列有差异的报文，文本报告与HTML报告共用。|
|[`_message_lines`](#api-_message_lines)|按报文的统计，对齐成列。|
|[`report_text`](#api-report_text)|比对报告的全文（纯文本、英文）。|
|[`summary_text`](#api-summary_text)|命令行结束时打印的文本。|
|[`_table_row`](#api-_table_row)|全部差异表的一行。|
|[`json_summary`](#api-json_summary)|命令行--json时打印的一行JSON。|
|[`json_summary.plain`](#api-json_summary-plain)|把bytes、Path换成文字。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from .planning.checks import PlanValidationError
from .sources.frame_kinds import LOG_SUFFIXES
```

</details>

<a id="api-CompareResult"></a>
## `CompareResult`

一次比对的结果。

identical为两边是否一帧不差；counts为各类帧对数（same、only in A、only in B、different content、different time）；
report为比对报告文件（没写--output时为None）；differences为全部差异表文件（没要求时为None）；html_report为HTML报告（没写时为None）；
details为比对的全部内容（字典，供程序读与屏幕摘要用；时间为纳秒整数）。

```python
class CompareResult
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`identical`|bool|是|无|两边一帧不差时为True。|
|`counts`|dict|是|无|相同的帧对数与四类差异各多少处，键为same、only in A、only in B、different content、different time。|
|`report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|比对报告“comparison_<时间后缀>.txt”的绝对路径；没写output时为None。|
|`differences`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|全部差异表“differences_<时间后缀>.csv”的绝对路径；没要求时为None。|
|`details`|dict|是|无|比对的全部内容：created、device_label、sides（两边的名字、文件、帧数与首末帧）、rule（口径）、counts、messages、differences（前1000处）、可选hint与range、filter。|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|HTML报告“comparison_<时间后缀>.html”的绝对路径，时间后缀与report相同；没写output或没有写报告时为None。|

源码：[`src/chronaxis/can_compare.py:37`](../../../src/chronaxis/can_compare.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Side"></a>
## `_Side`

一边的读取准备与读到的情况。

name为名字（命令行为A、B，配置文件为来源的name）；direct为直接导出要读的文件与接法；plan为这一边的只读计划；
states为逐文件的ChannelState或None；options为逐文件选项（FileOptions）；files为各文件的统计
[{'path', 'frames', 'first_ns', 'last_ns', 'shift_ns', 'dated'}]，读的时候填。

```python
class _Side
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|报告里这一边的名字。|
|`plan`|object|是|无|这一边的只读计划（AnalysisPlan）。|
|`direct`|object|是|无|直接导出要读的文件与接法（DirectFrameSource）。|
|`options`|object|是|无|逐文件的通道改号与时间挪动（FileOptions）。|
|`states`|tuple &#124; None|是|无|逐文件的ChannelState；不改号、不需要记通道时为None。|
|`notes`|tuple|是|无|文件接法的说明与警告（ASC对齐、move_to_follow平移等）。|
|`files`|list|是|无|各文件的统计，读的时候填。|

源码：[`src/chronaxis/can_compare.py:54`](../../../src/chronaxis/can_compare.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-compare_can_files"></a>
## `compare_can_files`

逐帧比较两份（或两组）报文文件，找出缺帧、多帧、内容不同与时间不同。

```python
compare_can_files(a: 'str | Path | list[str | Path]', b: 'str | Path | list[str | Path] | None'=None, output: 'str | Path | None'=None, *, time_tolerance: 'str | None'=None, time_window: 'str | None'=None, ignore: 'list[str] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, range: 'str | dict | None'=None, file_merge: 'str | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, differences_csv: bool=False, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None, report: bool=True) -> CompareResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`a`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。A边的文件、目录或通配符（可写多个，按file_merge接成一路）；或一个比对配置文件（.yaml/.yml/.json）， 此时b、file_merge、time_tolerance、time_window、ignore、ids、exclude_ids、channels、range、channel_map、time_shift、 differences_csv都写在配置里，这里不能再给。|
|`b`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|否|None|位置或关键字。B边的文件、目录或通配符；用配置文件时为None。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。结果目录，不存在时新建；None表示不写文件，只返回结果（命令行只在屏幕上给结论）。|
|`time_tolerance`|str &#124; None|否|None|仅关键字。两帧时间相差不超过它就算同一时刻，写法如'1us'（单位s、ms、us或ns）；省略为1us。|
|`time_window`|str &#124; None|否|None|仅关键字。内容相同、时间差超过容差但不超过它时记为时间不同；省略为1s；不能小于容差。|
|`ignore`|list[str] &#124; None|否|None|仅关键字。不比的项，可含'time'（只比内容，按每个报文的先后对齐）、'channel'（不比通道号）、 'direction'（不比收发方向）；省略表示都比。|
|`ids`|list[str &#124; int] &#124; None|否|None|仅关键字。只比这些报文ID，写法与转换命令的--id相同（如'0x1E5'、485、'0x100-0x1FF'）；省略表示不按ID选。|
|`exclude_ids`|list[str &#124; int] &#124; None|否|None|仅关键字。不比这些报文ID，写法同ids；与ids同时给时先选后去。|
|`channels`|list[int &#124; str] &#124; None|否|None|仅关键字。只比这些通道（从1起，按改号以后的通道）；省略表示不按通道选。|
|`range`|str &#124; dict &#124; None|否|None|仅关键字。只比这段时间，写法与转换命令的--range相同（一段，不起名），如'2026-07-03 04:02:30~2026-07-03 04:03:00'； “文件名@秒数”可写任一边的文件；省略表示全部。|
|`file_merge`|str &#124; None|否|None|仅关键字。一边有多个文件时怎样接：'merge_by_time'（省略时用它）、'strict_validation'或'move_to_follow'，两边相同。|
|`channel_map`|dict &#124; list[str] &#124; None|否|None|仅关键字。给某个文件的报文改通道号后再比，写法与转换命令相同（如['B.blf=2']）；文件可在任一边。|
|`time_shift`|dict &#124; list[str] &#124; None|否|None|仅关键字。把某个文件的报文时间整体挪动后再比，写法与转换命令相同（如['B.blf=-0.35s']）； 用于两台设备的时钟不同。|
|`differences_csv`|bool|否|False|仅关键字。True时另写全部差异表（要给output）；默认False。|
|`process_count`|int &#124; None|否|None|仅关键字。读ASC时最多用几个进程；省略为1（或配置里的值）。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，读的中途调用，抛出异常即中止（本次写的文件全部删除）。|
|`report`|bool|否|True|仅关键字。True（默认）时另写一份HTML报告comparison_<时间后缀>.html，给人在浏览器里看；False时不写。没有output时总是不写。|

### 返回说明

CompareResult。

### 异常说明

PlanValidationError为参数或配置不对（写法、文件不存在、一边有日期另一边没有而又要比时间等，读文件前报出）；ValueError为读到的内容不在支持的范围内；OSError为读写失败。任何异常传出前，本次写的文件都已删除。

返回类型：[CompareResult](chronaxis.can_compare.md#api-CompareResult)。

源码：[`src/chronaxis/can_compare.py:71`](../../../src/chronaxis/can_compare.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Request"></a>
## `_Request`

整理后的比对请求。

sides为两边的来源dict（交给计划核对）；base为相对路径的基准目录；output为结果目录或None；rule为CompareRule（尚未填时间范围）；
range为RangeRequest或None；filter为筛选条件dict（配置filter的写法）或None；options为两边的FileOptions；
differences_csv为是否写全部差异表；process_count为进程数；from_file为是否来自配置文件；inputs为用户原样给的输入文字。

```python
class _Request
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sides`|tuple|是|无|两边的来源dict（name、paths、可选file_merge等），交给计划核对。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|相对路径的基准目录：命令行时为当前目录，配置文件时为它所在的目录。|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|结果目录的绝对路径；不写文件时为None。|
|`rule`|object|是|无|比较口径CompareRule（时间范围在读文件前另行填入）。|
|`range`|object|是|无|要比的那段时间（RangeRequest）；不限时为None。|
|`filter`|dict &#124; None|是|无|按ID与通道筛选（配置filter的写法）；不筛选时为None。|
|`options`|tuple|是|无|两边的逐文件选项（FileOptions或None）。|
|`differences_csv`|bool|是|无|是否另写全部差异表。|
|`process_count`|int &#124; None|是|无|读ASC的进程数上限；None沿用默认。|
|`from_file`|bool|是|无|True表示请求来自比对配置文件，报错位置写配置字段。|
|`inputs`|tuple|是|无|用户原样给的输入文字，写进报告。|

源码：[`src/chronaxis/can_compare.py:121`](../../../src/chronaxis/can_compare.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_duration"></a>
## `_duration`

核对一个时长写法。

```python
_duration(value: object, default: str, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。用户写的时长或None；default (str)：省略时的写法；where (str)：报错位置。|
|`default`|str|是|无|位置或关键字。default (str)：省略时的写法|
|`where`|str|是|无|位置或关键字。where (str)：报错位置。|

### 返回说明

纳秒（int，可以为0）。

### 异常说明

PlanValidationError为不是带单位的非负时长。

返回类型：int。

源码：[`src/chronaxis/can_compare.py:142`](../../../src/chronaxis/can_compare.py#L142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rule"></a>
## `_rule`

整理比较口径。

```python
_rule(tolerance: object, window: object, ignore: object, where: tuple) -> 'CompareRule'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tolerance`|object|是|无|位置或关键字。容差的写法或None；window (object): 时间窗的写法或None；ignore (object): 不比的项列表或None；|
|`window`|object|是|无|位置或关键字。window (object): 时间窗的写法或None|
|`ignore`|object|是|无|位置或关键字。ignore (object): 不比的项列表或None|
|`where`|tuple|是|无|位置或关键字。三项的报错位置。|

### 返回说明

CompareRule。

### 异常说明

PlanValidationError为写法不对、时间窗小于容差、ignore有不认识的项。

返回类型：[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)。

源码：[`src/chronaxis/can_compare.py:155`](../../../src/chronaxis/can_compare.py#L155)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_request"></a>
## `_request`

把参数或比对配置文件整理成_Request。

```python
_request(a: 'str | Path | list[str | Path]', b: 'str | Path | list[str | Path] | None', output: 'str | Path | None', *, time_tolerance: 'str | None', time_window: 'str | None', ignore: 'list[str] | None', selection: dict, range: 'str | dict | None', file_merge: 'str | None', channel_map: 'dict | list[str] | None', time_shift: 'dict | list[str] | None', differences_csv: bool, process_count: 'int | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`a`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。A边的文件、目录或通配符，或一个比对配置文件。|
|`b`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|是|无|位置或关键字。B边的文件、目录或通配符；用配置文件时为None。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|位置或关键字。结果目录；None表示不写文件。|
|`time_tolerance`|str &#124; None|是|无|仅关键字。同一时刻的容差写法，None为1us。|
|`time_window`|str &#124; None|是|无|仅关键字。时间不同的最大时间差写法，None为1s。|
|`ignore`|list[str] &#124; None|是|无|仅关键字。不比的项（time、channel、direction）；None表示都比。|
|`selection`|dict|是|无|仅关键字。筛选条件{'ids', 'exclude_ids', 'channels'}，各为列表或None。|
|`range`|str &#124; dict &#124; None|是|无|仅关键字。只比的那段时间（与--range相同的写法），None表示全部。|
|`file_merge`|str &#124; None|是|无|仅关键字。一边多个文件时的接法；None表示没写（按merge_by_time）。|
|`channel_map`|dict &#124; list[str] &#124; None|是|无|仅关键字。逐文件的通道改号，写法同转换命令；None表示不改。|
|`time_shift`|dict &#124; list[str] &#124; None|是|无|仅关键字。逐文件的时间挪动，写法同转换命令；None表示不挪。|
|`differences_csv`|bool|是|无|仅关键字。是否另写全部差异表。|
|`process_count`|int &#124; None|是|无|仅关键字。读ASC的进程数上限；None沿用默认。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为参数写法不对、配置文件内容不对、命令行与配置文件重复给出。

返回类型：[_Request](chronaxis.can_compare.md#api-_Request)。

源码：[`src/chronaxis/can_compare.py:170`](../../../src/chronaxis/can_compare.py#L170)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_split_options"></a>
## `_split_options`

把命令行的逐文件选项按两边分开。

```python
_split_options(files: list, channel_map: object, time_shift: object) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|list|是|无|位置或关键字。两边展开后的文件（各为Path的tuple）；channel_map (object): 通道改号的命令行或Python写法（见转换命令）；|
|`channel_map`|object|是|无|位置或关键字。channel_map (object): 通道改号的命令行或Python写法（见转换命令）|
|`time_shift`|object|是|无|位置或关键字。时间挪动的命令行或Python写法。|

### 返回说明

(A边FileOptions或None, B边FileOptions或None)。

### 异常说明

PlanValidationError为写法不对或文件对不上。做法: 两边的文件接在一起交给转换命令的同一个解析函数（文件名在两边都有时要写路径区分），再按先后切回两边。

返回类型：tuple。

源码：[`src/chronaxis/can_compare.py:250`](../../../src/chronaxis/can_compare.py#L250)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_from_file"></a>
## `_from_file`

读比对配置文件。

```python
_from_file(path: Path, output: 'Path | None', process_count: 'int | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。配置文件绝对路径；output (Path &#124; None)：结果目录；process_count (int &#124; None)：命令行给的进程数。|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|位置或关键字。output (Path &#124; None)：结果目录|
|`process_count`|int &#124; None|是|无|位置或关键字。process_count (int &#124; None)：命令行给的进程数。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为语法、结构或内容不对（位置为配置字段）。配置写法: sources写两个来源（name、paths、file_merge、文件项里的offset、start、channel_map、time_shift等与转换配置文件相同；原始报文CSV写source_type与列的对应）；compare写time_tolerance、time_window、ignore、filter、differences_csv；ranges最多写一段（start、end）；execution.process_count可选。

返回类型：[_Request](chronaxis.can_compare.md#api-_Request)。

源码：[`src/chronaxis/can_compare.py:268`](../../../src/chronaxis/can_compare.py#L268)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_side"></a>
## `_side`

建立一边的只读计划并定下文件接法。

```python
_side(request: _Request, index: int) -> _Side
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_compare.md#api-_Request)|是|无|位置或关键字。整理后的比对请求；index (int): 0为A、1为B。|
|`index`|int|是|无|位置或关键字。index (int): 0为A、1为B。|

### 返回说明

_Side（files尚为空）。

### 异常说明

PlanValidationError为来源配置不对（命令行时报错位置写“A input”或“B input”）。做法: 与转换命令相同，拼一份“只导出、不分析、没有DBC”的配置交计划核对；导出写成CSV只是为了让每帧都带帧字段，实际不写文件。

返回类型：[_Side](chronaxis.can_compare.md#api-_Side)。

源码：[`src/chronaxis/can_compare.py:328`](../../../src/chronaxis/can_compare.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run"></a>
## `_run`

读两边、比对、写报告。

```python
_run(request: _Request, check_cancel: 'Callable[[], None] | None', clock: 'TaskClock | None'=None) -> CompareResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_compare.md#api-_Request)|是|无|位置或关键字。整理后的比对请求；check_cancel (callable &#124; None): 取消回调；|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。check_cancel (callable &#124; None): 取消回调|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock) &#124; None|否|None|位置或关键字。从比对开始时计时的report.common.TaskClock；None表示不写HTML报告。|

### 返回说明

CompareResult。

### 异常说明

见compare_can_files。写了一半的文件在异常传出前删除。

返回类型：[CompareResult](chronaxis.can_compare.md#api-CompareResult)。

源码：[`src/chronaxis/can_compare.py:376`](../../../src/chronaxis/can_compare.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run-write_row"></a>
### `_run.write_row`

把一处差异写进差异表。

```python
_run.write_row(item: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。DifferenceSink的明细。|

#### 返回说明

None。

#### 异常说明

写文件错误。

返回类型：None。

源码：[`src/chronaxis/can_compare.py:411`](../../../src/chronaxis/can_compare.py#L411)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_read"></a>
## `_read`

读两边的帧交给比对器：每次从“读得落后”的一边取下一组，两边一起往前走，内存只与比对器待处理的帧有关。

```python
_read(sides: tuple, rule: 'CompareRule', comparer: 'FrameComparer', process_count: 'int | None', check_cancel: 'Callable[[], None] | None', segment: 'Segment | None'=None) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sides`|tuple|是|无|位置或关键字。sides为两边的_Side|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。rule为口径|
|`comparer`|[FrameComparer](chronaxis.results.frame_compare.md#api-FrameComparer)|是|无|位置或关键字。comparer为比对器|
|`process_count`|int &#124; None|是|无|位置或关键字。process_count为进程数|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。check_cancel为取消回调|
|`segment`|Segment &#124; None|否|None|位置或关键字。segment (Segment &#124; None)为只比的那段时间（can_convert_ranges.Segment）|

### 返回说明

None（各边的文件统计写进_Side.files）。

### 异常说明

读取与比对的异常；一边有日期另一边没有而又要比时间时ValueError。按时间比时“落后”指已读到的时间较早；只比内容时指已读的帧数较少。

返回类型：None。

源码：[`src/chronaxis/can_compare.py:451`](../../../src/chronaxis/can_compare.py#L451)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_record_files"></a>
## `_record_files`

累计一边各文件参与比较的帧数与首末帧的记录时间（只比一段时间时frames已只含段内的帧）。

```python
_record_files(side: _Side, frames: 'FrameSet') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side`|[_Side](chronaxis.can_compare.md#api-_Side)|是|无|位置或关键字。这一边；frames (FrameSet): 刚读到的一组帧。|
|`frames`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。frames (FrameSet): 刚读到的一组帧。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/can_compare.py:526`](../../../src/chronaxis/can_compare.py#L526)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_dates"></a>
## `_check_dates`

按时间比时，一边有日期、另一边没有，时间就没法比：报错并说明怎么办。

```python
_check_dates(sides: tuple, rule: 'CompareRule') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sides`|tuple|是|无|位置或关键字。两边的_Side（各文件的日期参照已填好）；rule (CompareRule): 比较口径，只比内容时不检查。|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。rule (CompareRule): 比较口径，只比内容时不检查。|

### 返回说明

None。

### 异常说明

PlanValidationError（英文，属于设置问题，命令行退出码2）。看各文件的日期参照（打开文件时已读到），在读报文之前判断。

返回类型：None。

源码：[`src/chronaxis/can_compare.py:540`](../../../src/chronaxis/can_compare.py#L540)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_details"></a>
## `_details`

整理比对的全部内容（供报告、屏幕与程序读）。

```python
_details(request: _Request, sides: tuple, rule: 'CompareRule', sink: 'DifferenceSink', created: datetime, bounds: tuple=(None, None)) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_compare.md#api-_Request)|是|无|位置或关键字。比对请求；sides (tuple): 两边的_Side；rule (CompareRule): 比较口径；sink (DifferenceSink): 比对结果的汇总；|
|`sides`|tuple|是|无|位置或关键字。sides (tuple): 两边的_Side|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。rule (CompareRule): 比较口径|
|`sink`|[DifferenceSink](chronaxis.results.frame_compare.md#api-DifferenceSink)|是|无|位置或关键字。sink (DifferenceSink): 比对结果的汇总|
|`created`|datetime|是|无|位置或关键字。本次开始的时刻；bounds (tuple): 只比的那段时间（分析时间纳秒，起点或None、终点或None）。|
|`bounds`|tuple|否|(None, None)|位置或关键字。bounds (tuple): 只比的那段时间（分析时间纳秒，起点或None、终点或None）。|

### 返回说明

dict。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/can_compare.py:557`](../../../src/chronaxis/can_compare.py#L557)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_filter_text"></a>
## `_filter_text`

把筛选条件写成一句英文。

```python
_filter_text(record: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|dict|是|无|位置或关键字。ids、exclude_ids、channels（写了的项）。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:591`](../../../src/chronaxis/can_compare.py#L591)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-id_text"></a>
## `id_text`

报文ID的写法。

```python
id_text(ident: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ident`|int|是|无|位置或关键字。ID，扩展帧带EXTENDED_BIT，错误帧为-1。|

### 返回说明

例如'0x1E5'、'0x18FF0001 ext'、'-'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:604`](../../../src/chronaxis/can_compare.py#L604)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_side_time"></a>
## `_side_time`

一边一帧的显示时间：换回文件里记录的时钟；有日期写日期时间，没有写秒数。

```python
_side_time(sides: tuple, side: int, frame: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sides`|tuple|是|无|位置或关键字。两边的_Side或报告里两边的字典；side (int): 0为A、1为B；frame (dict): 明细里那一边的帧。|
|`side`|int|是|无|位置或关键字。side (int): 0为A、1为B|
|`frame`|dict|是|无|位置或关键字。frame (dict): 明细里那一边的帧。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:614`](../../../src/chronaxis/can_compare.py#L614)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_name"></a>
## `_file_name`

一边一帧所在的文件名。

```python
_file_name(sides: tuple, side: int, frame: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sides`|tuple|是|无|位置或关键字。两边的_Side或报告里两边的字典；side (int): 0为A、1为B；frame (dict): 明细里那一边的帧。|
|`side`|int|是|无|位置或关键字。side (int): 0为A、1为B|
|`frame`|dict|是|无|位置或关键字。frame (dict): 明细里那一边的帧。|

### 返回说明

文件名（不含目录）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:622`](../../../src/chronaxis/can_compare.py#L622)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_words"></a>
## `_frame_words`

一帧的内容写法：数据字节、远程帧或错误帧，发送方向时加Tx。

```python
_frame_words(frame: dict, kind: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|dict|是|无|位置或关键字。明细里一边的帧；kind (int): 帧型。|
|`kind`|int|是|无|位置或关键字。kind (int): 帧型。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:628`](../../../src/chronaxis/can_compare.py#L628)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_difference_words"></a>
## `_difference_words`

一处差异的说明。

```python
_difference_words(item: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。DifferenceSink的明细。|

### 返回说明

str。

### 异常说明

无。内容不同时写出两边不同的地方（第几个字节、DLC、方向）；时间不同时写B比A早或晚多少。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:640`](../../../src/chronaxis/can_compare.py#L640)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-difference_rows"></a>
## `difference_rows`

逐处给出留下的差异明细，文本报告、屏幕与HTML报告共用。

```python
difference_rows(document: dict) -> 'Iterator'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取differences与sides）。|

### 返回说明

迭代器，每项为文字元组：序号、差异的类别、时间、A边与B边的“文件名 #第几帧”、通道、报文ID（不是数据帧时带帧型）、说明。

### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/can_compare.py:667`](../../../src/chronaxis/can_compare.py#L667)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_difference_lines"></a>
## `_difference_lines`

差异明细的各行（对齐成列）。

```python
_difference_lines(document: dict, limit: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取differences与sides）；limit (int): 最多几处。|
|`limit`|int|是|无|位置或关键字。limit (int): 最多几处。|

### 返回说明

行列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:686`](../../../src/chronaxis/can_compare.py#L686)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_result_words"></a>
## `_result_words`

结论的一句话。

```python
_result_words(document: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（_details的结果）。|

### 返回说明

例如'identical'或'different: 1 only in A, 2 different content'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:700`](../../../src/chronaxis/can_compare.py#L700)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-delta_text"></a>
## `delta_text`

把时间差写成好读的写法：不到1毫秒写us、不到1秒写ms（3位小数），否则写s（6位小数）。

```python
delta_text(value_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。非负纳秒。|

### 返回说明

例如'0.500 us'、'5.000 ms'、'1.250000 s'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:709`](../../../src/chronaxis/can_compare.py#L709)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-shift_text"></a>
## `shift_text`

把时间差写成--time-shift能直接用的写法（数字紧跟单位s，去掉多余的0）。

```python
shift_text(value_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。时间差（纳秒，可为负）。|

### 返回说明

例如'-0.35s'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:719`](../../../src/chronaxis/can_compare.py#L719)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-duration_text"></a>
## `duration_text`

把时长写成最顺手的单位：整秒写s、整毫秒写ms、整微秒写us，否则写ns。

```python
duration_text(value_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。非负时长（纳秒）。|

### 返回说明

例如'1 us'、'50 ms'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:725`](../../../src/chronaxis/can_compare.py#L725)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rule_lines"></a>
## `_rule_lines`

比较口径的几行。

```python
_rule_lines(document: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取rule、range、filter）。|

### 返回说明

[(标签, 值)]。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:733`](../../../src/chronaxis/can_compare.py#L733)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_hint"></a>
## `_hint`

时钟不同的提示。

```python
_hint(document: dict) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取hint_offset_ns或first_frame_gap_ns与两边的名字）。|

### 返回说明

一句英文或None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_compare.py:754`](../../../src/chronaxis/can_compare.py#L754)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_side_lines"></a>
## `_side_lines`

两边的文件：每边一行总数，每个文件一行帧数与首末帧时间。

```python
_side_lines(document: dict, width: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取sides）；width (int): 标签列宽。|
|`width`|int|是|无|位置或关键字。width (int): 标签列宽。|

### 返回说明

行列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:771`](../../../src/chronaxis/can_compare.py#L771)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-message_rows"></a>
## `message_rows`

按报文的统计，只列有差异的报文，文本报告与HTML报告共用。

```python
message_rows(document: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取messages）。|

### 返回说明

各行的文字元组：通道、报文ID、帧型、A与B的帧数、只有A有、只有B有、内容不同、时间不同。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:795`](../../../src/chronaxis/can_compare.py#L795)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_message_lines"></a>
## `_message_lines`

按报文的统计，对齐成列。

```python
_message_lines(document: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容（取messages）。|

### 返回说明

行列表；没有差异时为空。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:808`](../../../src/chronaxis/can_compare.py#L808)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-report_text"></a>
## `report_text`

比对报告的全文（纯文本、英文）。

```python
report_text(document: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。_details的结果。|

### 返回说明

多行文本，以换行结尾。

### 异常说明

无。写法: 每行一项，标签对齐；时间写文件里记录的日期时间（没有日期写秒数）；计数千位分隔。依次为生成时间与设备、结论、比较口径、提示、两边的文件、各类计数、按报文的统计、差异明细（前1000处）。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:819`](../../../src/chronaxis/can_compare.py#L819)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-summary_text"></a>
## `summary_text`

命令行结束时打印的文本。

```python
summary_text(document: dict, report: 'Path | None', table: 'Path | None', page: 'Path | None'=None) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。比对的全部内容；report (Path &#124; None): 比对报告；table (Path &#124; None): 全部差异表；|
|`report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|位置或关键字。report (Path &#124; None): 比对报告|
|`table`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|位置或关键字。table (Path &#124; None): 全部差异表|
|`page`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。HTML报告，没有写时为None，不显示这一行。|

### 返回说明

多行文本：结论、口径、提示、两边的文件、各类计数、前20处差异与写出的文件。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:853`](../../../src/chronaxis/can_compare.py#L853)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_row"></a>
## `_table_row`

全部差异表的一行。

```python
_table_row(number: int, item: dict, sides: tuple) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。序号；item (dict)：明细；sides (tuple)：两边的_Side。|
|`item`|dict|是|无|位置或关键字。item (dict)：明细|
|`sides`|tuple|是|无|位置或关键字。sides (tuple)：两边的_Side。|

### 返回说明

与TABLE_COLUMNS对应的列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_compare.py:875`](../../../src/chronaxis/can_compare.py#L875)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-json_summary"></a>
## `json_summary`

命令行--json时打印的一行JSON。

```python
json_summary(result: CompareResult) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|[CompareResult](chronaxis.can_compare.md#api-CompareResult)|是|无|位置或关键字。比对的结果。|

### 返回说明

str。

### 异常说明

无。数据字节写成十六进制文字，文件写成路径文字，其余与details相同；写了HTML报告时另有html_report。

返回类型：str。

源码：[`src/chronaxis/can_compare.py:890`](../../../src/chronaxis/can_compare.py#L890)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-json_summary-plain"></a>
### `json_summary.plain`

把bytes、Path换成文字。

```python
json_summary.plain(value: object) -> object
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。明细里的任意值（可嵌套dict、list）。|

#### 返回说明

可写成JSON的值。

#### 异常说明

无。

返回类型：object。

源码：[`src/chronaxis/can_compare.py:893`](../../../src/chronaxis/can_compare.py#L893)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-815"></a>
### 第815行匿名函数

```python
lambda row: '  ' + '  '.join((row[k].ljust(widths[k]) if k < 3 else row[k].rjust(widths[k]) for k in range(len(row))))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-486"></a>
### 第486行匿名函数

```python
lambda k: (reach[k] is not None, reach[k] or 0)
```

|参数|含义|返回/异常|
|---|---|---|
|`k`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-488"></a>
### 第488行匿名函数

```python
lambda k: taken[k]
```

|参数|含义|返回/异常|
|---|---|---|
|`k`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
