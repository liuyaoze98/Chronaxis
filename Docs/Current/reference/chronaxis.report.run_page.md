# `chronaxis.report.run_page`

`chronaxis run`的HTML报告（HTML-REPORT-01/C1）。

2026-12-28 | [school] liuyaoze。
输入: 运行信息RunMetadata、运行结束时取好的事实RunFacts，以及整理结果表的同一遍里逐行交来的内容：每个事件的起止、每项不完整的计算、各结果表的每一行。
输出: run_report_<时间后缀>.html；先写在本次的临时文件夹里，随结果文件一起移进结果文件夹。
内容: 共有的七块之外，有“信号”“定义”“规则”“事件时间线”“结果表”“数据质量”几块，写了导出时还有run_exports给出的“导出”“改写”“校正”，没有内容的不出现。
流程: 发布结果时先建RunReport；results.readable.ReadableWriter每读到一行就交给它：汇总与时间线只累计，结果表的行写成临时文件夹里的片段，
    都不留在内存里；各文件的最终名字定下来以后write_page拼出整页，片段随即删掉。
约束: 不读输入文件，只查文件大小；数值照结果行，只做求和与比较。多个会话时按会话分开，只有一个会话时页面上不出现这一层。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ChartRow](chronaxis.report.figures.md#api-ChartRow)、[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Figure](chronaxis.report.page.md#api-Figure)、[Link](chronaxis.report.page.md#api-Link)、[Notes](chronaxis.report.page.md#api-Notes)、[OutputFile](chronaxis.report.common.md#api-OutputFile)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RowShaper](chronaxis.report.figures.md#api-RowShaper)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[RunTime](chronaxis.report.common.md#api-RunTime)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[StoredTable](chronaxis.report.page.md#api-StoredTable)、[Table](chronaxis.report.page.md#api-Table)

## 对象导航

|对象|用途|
|---|---|
|[`_Rule`](#api-_Rule)|一条规则在一个会话里的次数、持续时间与时间线上的一行；时长的算法与文本事件报告相同：只有一个时刻的事件只计次数。|
|[`_Rule.__init__`](#api-_Rule-__init__)|还没有事件。|
|[`_Rule.add`](#api-_Rule-add)|计入一个事件。|
|[`_Rule.cells`](#api-_Rule-cells)|表里的四格。|
|[`RunReport`](#api-RunReport)|一次分析的报告：先逐行收下要用的内容，最后写成一页。只能写一次。|
|[`RunReport.__init__`](#api-RunReport-__init__)|记下事实，还没有任何结果。|
|[`RunReport._session`](#api-RunReport-_session)|一行结果属于哪个会话。|
|[`RunReport.add_event`](#api-RunReport-add_event)|收下一个事件。|
|[`RunReport.begin_table`](#api-RunReport-begin_table)|准备收下一张结果表的各行。|
|[`RunReport.begin_table.stored`](#api-RunReport-begin_table-stored)|建一个会话的表。|
|[`RunReport.begin_table.add`](#api-RunReport-begin_table-add)|按最前面几列的身份交给那个会话的表。|
|[`RunReport._linking`](#api-RunReport-_linking)|事件表的行在交给表之前，给有图的事件的编号加上链接；别的表、没有曲线时原样返回。|
|[`RunReport._linking.linked`](#api-RunReport-_linking-linked)|收一行；这一行的事件刚由add_event交来过。|
|[`RunReport.add_incomplete`](#api-RunReport-add_incomplete)|收下一项状态不是complete的计算结果；同样的计算、状态与原因只累计个数，所以占的内存与结果行数无关。|
|[`RunReport._title`](#api-RunReport-_title)|一个会话的小标题。|
|[`RunReport._signal_section`](#api-RunReport-_signal_section)|“信号”一块。|
|[`RunReport._definition_section`](#api-RunReport-_definition_section)|“定义”一块：派生量、计算、窗口、配对各一张表。|
|[`RunReport._rule_section`](#api-RunReport-_rule_section)|“规则”一块：说明、结果、次数与持续时间；多个会话时说明与结果写一张表，次数与时间每个会话一张。|
|[`RunReport._rule_section.row`](#api-RunReport-_rule_section-row)|说明与结果三格。|
|[`RunReport._input_times`](#api-RunReport-_input_times)|各输入文件的帧数与首末时间。请求了文本事件报告时，读取过程没有留下的首末时间取那时已经读好的。|
|[`RunReport._file_rows`](#api-RunReport-_file_rows)|时间线下面表示输入文件的行：每个来源一行，一个文件一段。|
|[`RunReport._timeline_section`](#api-RunReport-_timeline_section)|“事件时间线”一块：每个会话一张图，每条规则一行，最下面是输入文件；再下面是各信号的总览。|
|[`RunReport._result_section`](#api-RunReport-_result_section)|“结果表”一块：各表的行与结果CSV相同；多个会话时按会话分开。|
|[`RunReport._quality_section`](#api-RunReport-_quality_section)|“数据质量”一块：各种状态的计算各有几项、最低覆盖率、不完整的计算与原因、各规则的结果说明、帧格式、分卷衔接与时间条件的说明。|
|[`RunReport._chart_section`](#api-RunReport-_chart_section)|“事件曲线”一块。|
|[`RunReport._curve_notes`](#api-RunReport-_curve_notes)|没有曲线，或有的信号没有画时的原因，写在提示里。|
|[`RunReport.write`](#api-RunReport-write)|拼出整页，写进临时文件夹；结果表的片段用完就删掉。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import datetime
from pathlib import Path
from shutil import rmtree
from time import perf_counter_ns
from .common import CHART_ITEMS, ID_ROWS, RESULT_ROWS, OutputFile, ReportContent, RunInfo, RunTime, count_words, current_command, current_config, input_file, logical_name, write_report
from .figures import PLOT_WIDTH, ChartRow, RowShaper, block_chart
from .page import Column, Facts, Figure, Link, Notes, Section, State, StoredTable, Table
from .run_facts import moment_text
from ..results.readable_format import OUTCOMES, outcome_messages, percent_text, seconds
from ..results.readable_text import count_text, table_words
```

</details>

<a id="api-_Rule"></a>
## `_Rule`

一条规则在一个会话里的次数、持续时间与时间线上的一行；时长的算法与文本事件报告相同：只有一个时刻的事件只计次数。

```python
_Rule(span: 'tuple | None')
```


源码：[`src/chronaxis/report/run_page.py:31`](../../../src/chronaxis/report/run_page.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Rule-__init__"></a>
### `_Rule.__init__`

还没有事件。

```python
_Rule.__init__(span: 'tuple | None')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`span`|tuple &#124; None|是|无|位置或关键字。时间线的(起点, 终点)纳秒；不画时间线时为None。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/run_page.py:34`](../../../src/chronaxis/report/run_page.py#L34)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Rule-add"></a>
### `_Rule.add`

计入一个事件。

```python
_Rule.add(start: int, end: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|int|是|无|位置或关键字。开始时刻（纳秒）；end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|
|`end`|int &#124; None|是|无|位置或关键字。end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/run_page.py:40`](../../../src/chronaxis/report/run_page.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Rule-cells"></a>
### `_Rule.cells`

表里的四格。

```python
_Rule.cells() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(次数, 合计, 最短, 最长)，后三个是秒的文字；没有带结束时刻的事件时为空。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_page.py:57`](../../../src/chronaxis/report/run_page.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport"></a>
## `RunReport`

一次分析的报告：先逐行收下要用的内容，最后写成一页。只能写一次。

```python
RunReport(facts: 'RunFacts', metadata: 'RunMetadata', directory: Path)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|类属性|类成员，不作为构造参数填写|logical_name('run')|报告在临时文件夹里的名字；发布时加上时间后缀。|
|`scratch`|类属性|类成员，不作为构造参数填写|'.report'|临时文件夹里放结果表片段的文件夹；写完页面就删掉，不发布。|

源码：[`src/chronaxis/report/run_page.py:63`](../../../src/chronaxis/report/run_page.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-__init__"></a>
### `RunReport.__init__`

记下事实，还没有任何结果。

```python
RunReport.__init__(facts: 'RunFacts', metadata: 'RunMetadata', directory: Path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`facts`|RunFacts|是|无|位置或关键字。运行结束时取好的事实。|
|`metadata`|RunMetadata|是|无|位置或关键字。这次运行的信息，与运行清单里的相同。|
|`directory`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次发布的临时文件夹。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/run_page.py:69`](../../../src/chronaxis/report/run_page.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_session"></a>
### `RunReport._session`

一行结果属于哪个会话。

```python
RunReport._session(row: dict) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。结果行的平坦字段。|

#### 返回说明

有几种取值的那几个身份的值；只有一个会话时为空元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_page.py:88`](../../../src/chronaxis/report/run_page.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-add_event"></a>
### `RunReport.add_event`

收下一个事件。

```python
RunReport.add_event(row: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。事件的平坦字段。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/run_page.py:92`](../../../src/chronaxis/report/run_page.py#L92)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-begin_table"></a>
### `RunReport.begin_table`

准备收下一张结果表的各行。

```python
RunReport.begin_table(table: str, columns: 'Sequence') -> 'Callable'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。结果表名，例如'events'。|
|`columns`|Sequence|是|无|位置或关键字。表头，与结果CSV的完全相同；多个会话时最前面几列是身份。|

#### 返回说明

收一行的函数，参数是这一行各格的内容，与CSV的一行相同。

#### 异常说明

无。

返回类型：Callable。

源码：[`src/chronaxis/report/run_page.py:105`](../../../src/chronaxis/report/run_page.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-begin_table-stored"></a>
### `RunReport.begin_table.stored`

建一个会话的表。

```python
RunReport.begin_table.stored(session: tuple) -> StoredTable
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|tuple|是|无|位置或关键字。见_session。|

#### 返回说明

还没有行的StoredTable，已经登记。

#### 异常说明

无。

返回类型：[StoredTable](chronaxis.report.page.md#api-StoredTable)。

源码：[`src/chronaxis/report/run_page.py:115`](../../../src/chronaxis/report/run_page.py#L115)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-begin_table-add"></a>
### `RunReport.begin_table.add`

按最前面几列的身份交给那个会话的表。

```python
RunReport.begin_table.add(cells: list) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。一行各格的内容。|

#### 返回说明

None。

#### 异常说明

同StoredTable.add。

返回类型：None。

源码：[`src/chronaxis/report/run_page.py:122`](../../../src/chronaxis/report/run_page.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_linking"></a>
### `RunReport._linking`

事件表的行在交给表之前，给有图的事件的编号加上链接；别的表、没有曲线时原样返回。

```python
RunReport._linking(add: 'Callable', table: str, columns: 'Sequence') -> 'Callable'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`add`|Callable|是|无|位置或关键字。收一行的函数；table (str): 结果表名；columns (Sequence): 表头。|
|`table`|str|是|无|位置或关键字。table (str): 结果表名|
|`columns`|Sequence|是|无|位置或关键字。columns (Sequence): 表头。|

#### 返回说明

收一行的函数。

#### 异常说明

无。

返回类型：Callable。

源码：[`src/chronaxis/report/run_page.py:128`](../../../src/chronaxis/report/run_page.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_linking-linked"></a>
### `RunReport._linking.linked`

收一行；这一行的事件刚由add_event交来过。

```python
RunReport._linking.linked(cells: list) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。一行各格的内容。|

#### 返回说明

None。

#### 异常说明

同StoredTable.add。

返回类型：None。

源码：[`src/chronaxis/report/run_page.py:139`](../../../src/chronaxis/report/run_page.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-add_incomplete"></a>
### `RunReport.add_incomplete`

收下一项状态不是complete的计算结果；同样的计算、状态与原因只累计个数，所以占的内存与结果行数无关。

```python
RunReport.add_incomplete(row: dict, name: str, scope: str, state: str, reason: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。结果行的平坦字段，取会话与覆盖率。|
|`name`|str|是|无|位置或关键字。计算的名称。|
|`scope`|str|是|无|位置或关键字。算在什么范围上，例如'event'。|
|`state`|str|是|无|位置或关键字。状态，写法与结果表相同。|
|`reason`|str|是|无|位置或关键字。原因，写法与结果表相同，不带覆盖率的数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/run_page.py:144`](../../../src/chronaxis/report/run_page.py#L144)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_title"></a>
### `RunReport._title`

一个会话的小标题。

```python
RunReport._title(session: tuple) -> 'str | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|tuple|是|无|位置或关键字。见_session。|

#### 返回说明

例如'Session day_2'；只有一个会话时为None。

#### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/run_page.py:161`](../../../src/chronaxis/report/run_page.py#L161)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_signal_section"></a>
### `RunReport._signal_section`

“信号”一块。

```python
RunReport._signal_section() -> Section
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Section；没有信号时没有内容。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:165`](../../../src/chronaxis/report/run_page.py#L165)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_definition_section"></a>
### `RunReport._definition_section`

“定义”一块：派生量、计算、窗口、配对各一张表。

```python
RunReport._definition_section() -> Section
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Section；一种都没有时没有内容。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:174`](../../../src/chronaxis/report/run_page.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_rule_section"></a>
### `RunReport._rule_section`

“规则”一块：说明、结果、次数与持续时间；多个会话时说明与结果写一张表，次数与时间每个会话一张。

```python
RunReport._rule_section() -> Section
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Section；没有规则时没有内容。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:178`](../../../src/chronaxis/report/run_page.py#L178)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_rule_section-row"></a>
### `RunReport._rule_section.row`

说明与结果三格。

```python
RunReport._rule_section.row(name: str, parts: tuple) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。规则名；parts (tuple): 说明的各段文字。|
|`parts`|tuple|是|无|位置或关键字。parts (tuple): 说明的各段文字。|

#### 返回说明

三格。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_page.py:186`](../../../src/chronaxis/report/run_page.py#L186)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_input_times"></a>
### `RunReport._input_times`

各输入文件的帧数与首末时间。请求了文本事件报告时，读取过程没有留下的首末时间取那时已经读好的。

```python
RunReport._input_times() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

InputFact的列表，先后照配置。

#### 异常说明

无；不读输入文件。

返回类型：list。

源码：[`src/chronaxis/report/run_page.py:197`](../../../src/chronaxis/report/run_page.py#L197)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_file_rows"></a>
### `RunReport._file_rows`

时间线下面表示输入文件的行：每个来源一行，一个文件一段。

```python
RunReport._file_rows() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

ChartRow的列表；有的文件不知道首末时间的来源没有这一行，里面没有帧的文件不画。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/run_page.py:212`](../../../src/chronaxis/report/run_page.py#L212)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_timeline_section"></a>
### `RunReport._timeline_section`

“事件时间线”一块：每个会话一张图，每条规则一行，最下面是输入文件；再下面是各信号的总览。

```python
RunReport._timeline_section() -> Section
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Section；没有事件或没有可画的时间范围时没有内容。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:223`](../../../src/chronaxis/report/run_page.py#L223)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_result_section"></a>
### `RunReport._result_section`

“结果表”一块：各表的行与结果CSV相同；多个会话时按会话分开。

```python
RunReport._result_section(names: dict, files: dict) -> Section
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|dict|是|无|位置或关键字。临时文件夹里的名字到最终名字。|
|`files`|dict|是|无|位置或关键字。结果表名到(临时文件夹里的文件名, 是不是列与报告里相同的可读结果表)。|

#### 返回说明

Section；一行结果都没有时没有内容。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:243`](../../../src/chronaxis/report/run_page.py#L243)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_quality_section"></a>
### `RunReport._quality_section`

“数据质量”一块：各种状态的计算各有几项、最低覆盖率、不完整的计算与原因、各规则的结果说明、帧格式、分卷衔接与时间条件的说明。

```python
RunReport._quality_section() -> Section
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Section。

#### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/run_page.py:269`](../../../src/chronaxis/report/run_page.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_chart_section"></a>
### `RunReport._chart_section`

“事件曲线”一块。

```python
RunReport._chart_section() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

一个Section，或者没有曲线的数据、没有事件有图时为空。

#### 异常说明

无；图在写页面时才画。

返回类型：tuple。

源码：[`src/chronaxis/report/run_page.py:291`](../../../src/chronaxis/report/run_page.py#L291)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-_curve_notes"></a>
### `RunReport._curve_notes`

没有曲线，或有的信号没有画时的原因，写在提示里。

```python
RunReport._curve_notes() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

各条文字。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_page.py:298`](../../../src/chronaxis/report/run_page.py#L298)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunReport-write"></a>
### `RunReport.write`

拼出整页，写进临时文件夹；结果表的片段用完就删掉。

```python
RunReport.write(destination: Path, names: dict, outputs: 'Sequence', counts: dict, files: dict) -> Path
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`destination`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果文件夹的绝对路径。|
|`names`|dict|是|无|位置或关键字。临时文件夹里的名字到最终名字，由PublicationNames分配；运行清单也在里面。|
|`outputs`|Sequence|是|无|位置或关键字。各结果文件(临时文件夹里的名字, 字节数, 行数或None)，先后与运行清单相同。|
|`counts`|dict|是|无|位置或关键字。各结果表的行数，与运行清单相同。|
|`files`|dict|是|无|位置或关键字。见_result_section。|

#### 返回说明

临时文件夹里报告的路径。

#### 异常说明

见write_report；OSError另有读不了导出索引的情形。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/run_page.py:304`](../../../src/chronaxis/report/run_page.py#L304)（行号对应 Chronaxis 0.7.0 源码）。
