# `chronaxis.report.run_facts`

分析报告要用、而结果与运行信息里没有的事实（HTML-REPORT-01/C1）：信号、派生量、计算、窗口、配对与规则的说明，输入文件、设置、分析的时间范围。

2026-12-28 | [school] liuyaoze。
输入: 本次运行实际使用的计划，以及读取过程留下的几样：各信号实际用的有效期、实际读到的时间范围、各报文文件的帧数与首末时间。
输出: RunFacts，运行结束、输入还没有关闭时取一次，随结果保存到写出时用。
约束: 不读输入文件与DBC，也不查文件大小；计划里没有写的，照实写成没有。只在要写HTML报告时加载和调用。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Record](chronaxis.report.page.md#api-Record)

## 对象导航

|对象|用途|
|---|---|
|[`SignalFact`](#api-SignalFact)|信号表的一行。|
|[`InputFact`](#api-InputFact)|一个输入文件。|
|[`RunFacts`](#api-RunFacts)|一次分析里来自计划与读取过程的事实。|
|[`recorded_kind`](#api-recorded_kind)|判断分析时间是不是就是文件里记录的日期时间。报告里凡是要写时刻的地方都用这一个判断，免得一页里两种写法。|
|[`moment_text`](#api-moment_text)|把一个分析时间写成给人看的时刻。|
|[`_validity`](#api-_validity)|一个信号的有效期。|
|[`_source_setting`](#api-_source_setting)|一个来源的设置。|
|[`_settings`](#api-_settings)|“设置”一块。|
|[`_definitions`](#api-_definitions)|配置里定义的派生量、计算、窗口与配对各是什么。说明就是explain对同一项写的那句话，不另写一套；聚合与处理后的信号在explain里没有这样的说明，这里也不列。|
|[`_input_facts`](#api-_input_facts)|一个来源的各输入文件。|
|[`collect_facts`](#api-collect_facts)|从计划与读取过程取报告要用的事实。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .page import Record
from ..configuration.explanation_items import SOURCES, calculation_items, channel_text, dbc_files, derived_items, export_items, range_item, rule_items, sequence_items, signal_place, source_files, time_text, window_items
from ..planning.reports import dbc_invalid_messages, state_text_messages, time_condition_messages
from ..results.readable_format import seconds
from ..results.readable_text import MERGE_WORDS, time_text as clock_text
from ..sources.file_merge_auto import file_merge_choice
from ..sources.frame_kinds import CAN_LOG_SOURCES, CAN_SOURCES, frame_kind
```

</details>

<a id="api-SignalFact"></a>
## `SignalFact`

信号表的一行。

```python
class SignalFact(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|类成员，不作为构造参数填写|无|信号名称。|
|`source`|str|类成员，不作为构造参数填写|无|来源名称。|
|`place`|str|类成员，不作为构造参数填写|无|在来源里的位置，写法与explain相同。|
|`unit`|str|类成员，不作为构造参数填写|无|单位，照计划。|
|`valid_for`|str|类成员，不作为构造参数填写|无|有效期。|

源码：[`src/chronaxis/report/run_facts.py:21`](../../../src/chronaxis/report/run_facts.py#L21)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-InputFact"></a>
## `InputFact`

一个输入文件。

```python
class InputFact(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|类成员，不作为构造参数填写|无|来源名称。|
|`path`|str|类成员，不作为构造参数填写|无|文件路径。|
|`frames`|int &#124; None|类成员，不作为构造参数填写|None|帧数；不是报文文件，或只导出原始报文、没有别的读取时为None。|
|`first_ns`|int &#124; None|类成员，不作为构造参数填写|None|第一帧的分析时间（纳秒）；读取时不知道、文件里没有帧时为None。|
|`last_ns`|int &#124; None|类成员，不作为构造参数填写|None|最后一帧的分析时间（纳秒），同上。|

源码：[`src/chronaxis/report/run_facts.py:31`](../../../src/chronaxis/report/run_facts.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunFacts"></a>
## `RunFacts`

一次分析里来自计划与读取过程的事实。

```python
class RunFacts(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rules`|tuple|类成员，不作为构造参数填写|无|各规则(名称, 说明的各段文字)，先后照配置。|
|`signals`|tuple|类成员，不作为构造参数填写|无|各信号SignalFact，先后照配置。|
|`files`|tuple|类成员，不作为构造参数填写|无|各输入文件InputFact，先后照配置；数据写在配置里的来源没有文件。|
|`dbc_files`|tuple|类成员，不作为构造参数填写|无|用到的DBC路径。|
|`settings`|tuple|类成员，不作为构造参数填写|无|实际生效的设置，若干个(标签, 值)。|
|`exports`|tuple|类成员，不作为构造参数填写|无|写了的各种导出的设置，若干个(标签, 值)。|
|`notes`|tuple|类成员，不作为构造参数填写|无|计划层面的提示：DBC取值表里的无效码、按文字比较的状态。|
|`time_notes`|tuple|类成员，不作为构造参数填写|无|有规则写了时间比较时，说明这些规则怎样执行的一句话。|
|`span`|tuple &#124; None|类成员，不作为构造参数填写|无|分析的时间范围(起点, 终点)，分析时间的纳秒；一条数据也没读到时为None。|
|`began_ns`|int|类成员，不作为构造参数填写|无|运行开始时单调时钟的读数，用来算耗时。|
|`recorded`|str &#124; None|类成员，不作为构造参数填写|None|分析时间就是文件里记录的日期时间时，是哪一种文件（'blf'或'mdf'），见recorded_kind；否则为None，页面上的时刻写成秒。|
|`curves`|CurveFacts &#124; None|类成员，不作为构造参数填写|None|画曲线要用的事实与读取时留下的取值（curves.py）；不画曲线、没有规则，或规则没有用到信号时为None。|
|`curve_notes`|tuple|类成员，不作为构造参数填写|()|要画而这次画不了的信号，各说明一句（英文）。|
|`definitions`|tuple|类成员，不作为构造参数填写|()|派生量、计算、窗口与配对的说明，((小标题, ((名称, 说明), ...)), ...)，见_definitions。|

源码：[`src/chronaxis/report/run_facts.py:41`](../../../src/chronaxis/report/run_facts.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-recorded_kind"></a>
## `recorded_kind`

判断分析时间是不是就是文件里记录的日期时间。报告里凡是要写时刻的地方都用这一个判断，免得一页里两种写法。

```python
recorded_kind(plan: 'AnalysisPlan', earliest: 'int | None') -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划，各文件的时间偏移已经定下。|
|`earliest`|int &#124; None|是|无|位置或关键字。读到的最早的分析时间（纳秒）；什么都没读到时为None。|

### 返回说明

是的话为文件种类'blf'或'mdf'，否则为None。

### 异常说明

无；不读任何文件。规则: 下面几条全部满足才算，缺一条就写成秒，不猜。1. 每个来源都是报文文件或测量信号文件，全部输入文件是同一种，而且是BLF或MF4。ASC的零点是文件里的首个日期、表格的零点由配置定，都不是日期时间。2. 每个文件都没有平移、没有另写开始时刻，也没有按绝对时间（带时区）读：前两种改了时间，后一种换算成了UTC。move_to_follow平移过的文件在计划里就是写了偏移的，不必另外判断。3. 读到的最早时间在1971年以后：文件头没有日期时分析时间从0附近开始。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/run_facts.py:60`](../../../src/chronaxis/report/run_facts.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-moment_text"></a>
## `moment_text`

把一个分析时间写成给人看的时刻。

```python
moment_text(value_ns: 'int | None', recorded: 'str | None') -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int &#124; None|是|无|位置或关键字。分析时间（纳秒）；recorded (str &#124; None): recorded_kind的判断结果，即RunFacts.recorded。|
|`recorded`|str &#124; None|是|无|位置或关键字。recorded (str &#124; None): recorded_kind的判断结果，即RunFacts.recorded。|

### 返回说明

分析时间就是记录的日期时间时，写法与转换报告相同，例如'2026-07-03 04:02:30.500079'；否则是秒数，与结果表相同，例如'8.5 s'；value_ns为None时为None。

### 异常说明

无。规则: BLF的分析时间由读取库给出的浮点秒换算而来，与文件里记录的时刻最多差0.12微秒，所以先四舍五入到微秒，否则截到微秒时会少1微秒；MF4的分析时间是准确的整数，照转换报告截到微秒。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/run_facts.py:90`](../../../src/chronaxis/report/run_facts.py#L90)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_validity"></a>
## `_validity`

一个信号的有效期。

```python
_validity(signal: 'SignalDefinition', resolved: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|SignalDefinition|是|无|位置或关键字。计划里的信号定义。|
|`resolved`|dict|是|无|位置或关键字。信号名到本次实际用的有效期（纳秒）；没有读到的信号不在里面。|

### 返回说明

配置里写了的照写；没写、按DBC周期补出来的写出实际的值；连周期也没读到（例如没有用到的信号）时只说明规则。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/run_facts.py:104`](../../../src/chronaxis/report/run_facts.py#L104)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_source_setting"></a>
## `_source_setting`

一个来源的设置。

```python
_source_setting(source: 'SourcePlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。计划里的一个来源。|

### 返回说明

文字列表：种类、通道与DBC、时间单位与偏移、多个文件时的衔接方式；没有特别之处的不写。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/run_facts.py:118`](../../../src/chronaxis/report/run_facts.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_settings"></a>
## `_settings`

“设置”一块。

```python
_settings(plan: 'AnalysisPlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划。|

### 返回说明

((标签, 值), ...)；诊断类的开关只在打开时写，值为None的不显示。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_facts.py:133`](../../../src/chronaxis/report/run_facts.py#L133)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_definitions"></a>
## `_definitions`

配置里定义的派生量、计算、窗口与配对各是什么。说明就是explain对同一项写的那句话，不另写一套；聚合与处理后的信号在explain里没有这样的说明，这里也不列。

```python
_definitions(plan: 'AnalysisPlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划。|

### 返回说明

((小标题, ((名称, 说明), ...)), ...)，小标题与结果表的一致，每种里的先后照配置；一项都没有的种类不在里面。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/run_facts.py:145`](../../../src/chronaxis/report/run_facts.py#L145)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_input_facts"></a>
## `_input_facts`

一个来源的各输入文件。

```python
_input_facts(source: 'SourcePlan', read: tuple) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。计划里的一个来源。|
|`read`|tuple|是|无|位置或关键字。读取时留下的各文件(帧数, 最早, 最晚)，先后照配置；没有时为空。|

### 返回说明

InputFact的列表。

### 异常说明

ValueError为文件数对不上。

返回类型：list。

源码：[`src/chronaxis/report/run_facts.py:156`](../../../src/chronaxis/report/run_facts.py#L156)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-collect_facts"></a>
## `collect_facts`

从计划与读取过程取报告要用的事实。

```python
collect_facts(plan: 'AnalysisPlan', began_ns: int, valid_for: dict, observed: 'tuple | None', read: dict, curves: 'CurveCapture | None'=None, curve_notes: tuple=()) -> RunFacts
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划，各文件的时间偏移已经定下。|
|`began_ns`|int|是|无|位置或关键字。运行开始时time.perf_counter_ns的读数。|
|`valid_for`|dict|是|无|位置或关键字。信号名到本次实际用的有效期（纳秒）。|
|`observed`|tuple &#124; None|是|无|位置或关键字。实际读到的最早与最晚时间（分析时间的纳秒）；什么都没读到时为None。|
|`read`|dict|是|无|位置或关键字。来源名到读取时留下的各文件(帧数, 最早, 最晚)；拿不到的来源没有或为空。|
|`curves`|CurveCapture &#124; None|否|None|位置或关键字。读取时留下的曲线数据；不画曲线时为None。|
|`curve_notes`|tuple|否|()|位置或关键字。要画而这次画不了的信号，各说明一句。|

### 返回说明

RunFacts。

### 异常说明

无；不读任何文件。

返回类型：[RunFacts](chronaxis.report.run_facts.md#api-RunFacts)。

源码：[`src/chronaxis/report/run_facts.py:168`](../../../src/chronaxis/report/run_facts.py#L168)（行号对应 Chronaxis 0.7.0 源码）。
