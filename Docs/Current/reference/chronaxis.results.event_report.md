# `chronaxis.results.event_report`

事件报告（EVENT-REPORT-01）：把本次运行的事件汇成一份文本——各规则出现的次数、时间、持续时间、出自哪个文件、文件里的时间。

2026-12-18 | [school] liuyaoze。
输入: 本次运行已经算好的事件（编号与事件表的Event no.相同）、各规则的结果原因、输入文件的时间范围（file_spans）、
    规则的说明文字，以及跳转规则补写时刻所需的时间差。
输出: 一份英文文本（程序输出一律英文，规则名与文件名照原样）。依次是：抬头；输入文件表；规则表与规则说明；
    按文件计数表；明细表（每个事件一行）；配置里有跳转规则时另有Transitions一块。
流程: 事件读两遍（有跳转规则时三遍）。第一遍累计规则表与按文件计数表，并量出明细各列的宽度；第二遍逐行写明细；
    第三遍写Transitions。
    内存只随“规则数×文件数”增长，不随事件数增长。
约束: 只在用户请求时生成；不重读输入日志，不改事件；持续时间是“结束减开始”，不替代duration计算。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[SourceFiles](chronaxis.results.file_spans.md#api-SourceFiles)

## 对象导航

|对象|用途|
|---|---|
|[`EventReportFacts`](#api-EventReportFacts)|写事件报告所需、来自分析计划的事实；运行结束时取一次，随结果保存到发布。|
|[`plan_event_report_facts`](#api-plan_event_report_facts)|从已定下文件时间偏移的计划取事件报告所需的事实。|
|[`_width`](#api-_width)|按显示宽度算文字长度：中日韩全角字符占两格。|
|[`_pad`](#api-_pad)|右侧补空格到指定显示宽度。|
|[`_table`](#api-_table)|把若干行文字排成左对齐的列，列间两个空格。|
|[`_line`](#api-_line)|按给定列宽排一行，行尾不留空格。|
|[`_Locator`](#api-_Locator)|把一条规则的某个时刻写成“所在文件、文件内时间、钟表时间”三段文字。|
|[`_Locator.__init__`](#api-_Locator-__init__)|按来源名建索引。|
|[`_Locator.located_sources`](#api-_Locator-located_sources)|这条规则用到、且能做文件定位的来源。|
|[`_Locator.first_file`](#api-_Locator-first_file)|按文件计数用：这个时刻算在哪个文件。|
|[`_Locator.position`](#api-_Locator-position)|一个时刻的三段文字。|
|[`write_event_report`](#api-write_event_report)|写出事件报告。|
|[`write_event_report.detail`](#api-write_event_report-detail)|一个事件在明细表里的一行。|
|[`write_event_report.jump`](#api-write_event_report-jump)|跳转规则的事件在Transitions里的一行；不是跳转规则时为None。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import TextIO
from unicodedata import east_asian_width
from .file_spans import AFTER_LAST, BEFORE_FIRST, SourceFiles, clock_text, in_file_ns, locate
from .readable_format import OUTCOMES, STATES, seconds
```

</details>

<a id="api-EventReportFacts"></a>
## `EventReportFacts`

写事件报告所需、来自分析计划的事实；运行结束时取一次，随结果保存到发布。

dataset是数据集名称；sources是各来源的输入文件及时间范围；rules每项为(规则名, 说明文字, 规则用到的来源名)，顺序与配置相同。

```python
class EventReportFacts
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dataset`|str|是|无|数据集名称，写在报告抬头。|
|`sources`|tuple[[SourceFiles](chronaxis.results.file_spans.md#api-SourceFiles), ...]|是|无|与计划的来源一一对应。|
|`rules`|tuple[tuple[str, str, tuple[str, ...]], ...]|是|无|(规则名, explain里的说明行, 来源名tuple)。|

源码：[`src/chronaxis/results/event_report.py:26`](../../../src/chronaxis/results/event_report.py#L26)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-plan_event_report_facts"></a>
## `plan_event_report_facts`

从已定下文件时间偏移的计划取事件报告所需的事实。

```python
plan_event_report_facts(plan: 'AnalysisPlan') -> EventReportFacts
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan为本次运行实际使用的分析计划。|

### 返回说明

EventReportFacts。

### 异常说明

读取或格式错误原样传出。

### 副作用说明

每个ASC／BLF输入文件读一次开头与结尾。

返回类型：[EventReportFacts](chronaxis.results.event_report.md#api-EventReportFacts)。

源码：[`src/chronaxis/results/event_report.py:37`](../../../src/chronaxis/results/event_report.py#L37)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_width"></a>
## `_width`

按显示宽度算文字长度：中日韩全角字符占两格。

```python
_width(text: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。text为要量的文字。|

### 返回说明

格数。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/event_report.py:57`](../../../src/chronaxis/results/event_report.py#L57)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_pad"></a>
## `_pad`

右侧补空格到指定显示宽度。

```python
_pad(text: str, width: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。text为原文字|
|`width`|int|是|无|位置或关键字。width为目标显示宽度。|

### 返回说明

补齐后的文字。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/event_report.py:62`](../../../src/chronaxis/results/event_report.py#L62)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_table"></a>
## `_table`

把若干行文字排成左对齐的列，列间两个空格。

```python
_table(rows: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|list|是|无|位置或关键字。rows为等长的文字列表（第一行是表头）。|

### 返回说明

文本行列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/event_report.py:67`](../../../src/chronaxis/results/event_report.py#L67)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_line"></a>
## `_line`

按给定列宽排一行，行尾不留空格。

```python
_line(row: list, widths: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|list|是|无|位置或关键字。row为各列文字|
|`widths`|list|是|无|位置或关键字。widths为各列显示宽度。|

### 返回说明

一行文字。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/event_report.py:73`](../../../src/chronaxis/results/event_report.py#L73)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Locator"></a>
## `_Locator`

把一条规则的某个时刻写成“所在文件、文件内时间、钟表时间”三段文字。

```python
_Locator(facts: EventReportFacts)
```


源码：[`src/chronaxis/results/event_report.py:78`](../../../src/chronaxis/results/event_report.py#L78)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Locator-__init__"></a>
### `_Locator.__init__`

按来源名建索引。

```python
_Locator.__init__(facts: EventReportFacts)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`facts`|[EventReportFacts](chronaxis.results.event_report.md#api-EventReportFacts)|是|无|位置或关键字。facts为事件报告所需的事实。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/event_report.py:81`](../../../src/chronaxis/results/event_report.py#L81)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Locator-located_sources"></a>
### `_Locator.located_sources`

这条规则用到、且能做文件定位的来源。

```python
_Locator.located_sources(rule: str) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|str|是|无|位置或关键字。rule为规则名。|

#### 返回说明

SourceFiles列表。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/event_report.py:88`](../../../src/chronaxis/results/event_report.py#L88)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Locator-first_file"></a>
### `_Locator.first_file`

按文件计数用：这个时刻算在哪个文件。

```python
_Locator.first_file(rule: str, time_ns: int) -> str | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|str|是|无|位置或关键字。rule为规则名|
|`time_ns`|int|是|无|位置或关键字。time_ns为分析时刻。|

#### 返回说明

文件名；不能定位时为None。

#### 异常说明

无。落在两个文件的交叠里时算在排在前面的那个；落在空档或末尾之后时算在前一个文件。

返回类型：str &#124; None。

源码：[`src/chronaxis/results/event_report.py:92`](../../../src/chronaxis/results/event_report.py#L92)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Locator-position"></a>
### `_Locator.position`

一个时刻的三段文字。

```python
_Locator.position(rule: str, time_ns: int | None) -> tuple[str, str, str]
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|str|是|无|位置或关键字。rule为规则名|
|`time_ns`|int &#124; None|是|无|位置或关键字。time_ns为分析时刻，None表示没有这个时刻（如点事件的结束）。|

#### 返回说明

(所在文件, 文件内时间, 钟表时间)。两个文件交叠时用+连接；不在任何文件范围内时在文件内时间后标明；规则用到的来源都不能定位时，所在文件写UNAVAILABLE，其余为空。

#### 异常说明

无。

返回类型：tuple[str, str, str]。

源码：[`src/chronaxis/results/event_report.py:101`](../../../src/chronaxis/results/event_report.py#L101)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-write_event_report"></a>
## `write_event_report`

写出事件报告。

```python
write_event_report(handle: TextIO, *, software: str, facts: EventReportFacts, outcomes: dict, jumps: dict, events: Callable[[], Iterator[tuple[int, dict]]]) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。已打开、可写文字的句柄；本函数只调用它的write。|
|`software`|str|是|无|仅关键字。软件版本。|
|`facts`|[EventReportFacts](chronaxis.results.event_report.md#api-EventReportFacts)|是|无|仅关键字。数据集名称、输入文件与规则说明。|
|`outcomes`|dict|是|无|仅关键字。规则名到(结果状态码, 事件数)，来自本次运行的结果概况。|
|`jumps`|dict|是|无|仅关键字。跳转规则名到(跳转时刻晚于事件开始的纳秒数, 最后一次更新早于跳转时刻的纳秒数或None)。|
|`events`|Callable[[], Iterator[tuple[int, dict]]]|是|无|仅关键字。无参可调用对象，每次调用返回一个新的迭代器，逐个给出(编号, 事件字段dict)； 字段含rule_id、start_ns、end_ns、status。本函数调用它两次，有跳转规则时三次。|

### 返回说明

写出的明细行数。

### 异常说明

句柄写入错误原样传出。

返回类型：int。

源码：[`src/chronaxis/results/event_report.py:125`](../../../src/chronaxis/results/event_report.py#L125)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-write_event_report-detail"></a>
### `write_event_report.detail`

一个事件在明细表里的一行。

```python
write_event_report.detail(number: int, row: dict) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。number为事件编号|
|`row`|dict|是|无|位置或关键字。row为事件字段。|

#### 返回说明

文字列表。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/event_report.py:148`](../../../src/chronaxis/results/event_report.py#L148)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-write_event_report-jump"></a>
### `write_event_report.jump`

跳转规则的事件在Transitions里的一行；不是跳转规则时为None。

```python
write_event_report.jump(number: int, row: dict) -> list | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。number为事件编号|
|`row`|dict|是|无|位置或关键字。row为事件字段。|

#### 返回说明

文字列表或None。

#### 异常说明

无。

返回类型：list &#124; None。

源码：[`src/chronaxis/results/event_report.py:157`](../../../src/chronaxis/results/event_report.py#L157)（行号对应 Chronaxis 0.6.0 源码）。
