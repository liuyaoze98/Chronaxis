# `chronaxis.configuration.explanation_items`

分析声明的一条条说明：来源、信号、规则、窗口、计算、导出与设置各写成Item（HTML-REPORT-01/C）。

2026-12-28 | [school] liuyaoze。
输入: 已加载的分析计划。输出: Item与几段文字；explain的整篇说明（explanation.py）、文本事件报告与分析的HTML报告共用，所以内容相同。
约束: 只看计划，不打开、也不查任何文件；只翻译已知术语、格式化时间，不建立另一套默认值。
    分析报告默认就写，每次都要加载本模块，所以只有explain与validate才用到的内容留在explanation.py。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)

## 对象导航

|对象|用途|
|---|---|
|[`Item`](#api-Item)|说明里的一条：一个来源、信号、规则、计算或设置，或者一句不属于哪个名称的话。|
|[`Item.line`](#api-Item-line)|屏幕上的一行，不含缩进与details。|
|[`sentence`](#api-sentence)|一句话。|
|[`time_text`](#api-time_text)|无损显示纳秒时长。|
|[`_declared`](#api-_declared)|检查原声明是否包含字段。|
|[`setting_item`](#api-setting_item)|一项设置的实际生效值及其来源。|
|[`setting_text`](#api-setting_text)|把一项设置写成一段文字，用在别的说明中间。|
|[`_scope`](#api-_scope)|解释计算的范围。|
|[`range_item`](#api-range_item)|要分析的时间范围，起止照配置里的写法。|
|[`source_files`](#api-source_files)|一个来源的输入文件。|
|[`dbc_files`](#api-dbc_files)|各来源用到的DBC。|
|[`rule_items`](#api-rule_items)|说明各条规则的有效声明。|
|[`window_items`](#api-window_items)|说明各个窗口。|
|[`sequence_items`](#api-sequence_items)|说明各组请求与响应。|
|[`_time_condition_parts`](#api-_time_condition_parts)|规则条件里的时间比较（TIME-COND-01）。|
|[`signal_place`](#api-signal_place)|一个信号在来源里的位置，explain与运行报告共用。|
|[`channel_text`](#api-channel_text)|一个CAN来源从哪个通道、按哪个DBC取信号，explain与运行报告共用。|
|[`export_items`](#api-export_items)|三种导出各自的声明，explain与运行报告共用。|
|[`derived_items`](#api-derived_items)|说明各个派生量怎样算。|
|[`calculation_items`](#api-calculation_items)|说明各项计算，含逐报文累计。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Mapping
from typing import NamedTuple
from ..planning.time_conditions import conversion_moment
from ..sources.frame_kinds import CAN_SOURCES
from ..sources.mdf_spec import MDFField
```

</details>

<a id="api-Item"></a>
## `Item`

说明里的一条：一个来源、信号、规则、计算或设置，或者一句不属于哪个名称的话。

```python
class Item(NamedTuple)
```

继承关系：NamedTuple。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str &#124; None|类成员，不作为构造参数填写|无|名称；None表示整条就是一句话。|
|`parts`|tuple|类成员，不作为构造参数填写|无|各段说明，每段一个意思。|
|`mark`|str|类成员，不作为构造参数填写|': '|屏幕上名称与说明之间的符号。|
|`joint`|str|类成员，不作为构造参数填写|'; '|屏幕上各段之间的符号。|
|`details`|tuple|类成员，不作为构造参数填写|()|屏幕上写在下面、多缩进一层的几行。|

源码：[`src/chronaxis/configuration/explanation_items.py:43`](../../../src/chronaxis/configuration/explanation_items.py#L43)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Item-line"></a>
### `Item.line`

屏幕上的一行，不含缩进与details。

```python
Item.line() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

str。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:52`](../../../src/chronaxis/configuration/explanation_items.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-sentence"></a>
## `sentence`

一句话。

```python
sentence(text: str) -> Item
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。英文句子。|

### 返回说明

没有名称的Item。

### 异常说明

无。

返回类型：[Item](chronaxis.configuration.explanation_items.md#api-Item)。

源码：[`src/chronaxis/configuration/explanation_items.py:57`](../../../src/chronaxis/configuration/explanation_items.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_text"></a>
## `time_text`

无损显示纳秒时长。

```python
time_text(nanoseconds: 'int | None') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`nanoseconds`|int &#124; None|是|无|位置或关键字。时长；没有设置时为None。|

### 返回说明

带单位的文字，例如'500ms'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:62`](../../../src/chronaxis/configuration/explanation_items.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_declared"></a>
## `_declared`

检查原声明是否包含字段。

```python
_declared(plan: 'AnalysisPlan', *parts: 'str | int | None') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划；parts (str &#124; int &#124; None): 字段在配置里的位置，逐层的键与序号。|
|`parts`|str &#124; int &#124; None|否|()|可变位置。parts (str &#124; int &#124; None): 字段在配置里的位置，逐层的键与序号。|

### 返回说明

bool。

### 异常说明

无；不取文件默认值。

返回类型：bool。

源码：[`src/chronaxis/configuration/explanation_items.py:72`](../../../src/chronaxis/configuration/explanation_items.py#L72)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-setting_item"></a>
## `setting_item`

一项设置的实际生效值及其来源。

```python
setting_item(plan: 'AnalysisPlan', label: str, value: object, *path: 'str | int | None') -> Item
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。计划；label (str): 显示的名称；value (object): 生效的值，布尔值写on、off；path (str &#124; int &#124; None): 它在配置里的位置，逐层的键与序号。|
|`label`|str|是|无|位置或关键字。label (str): 显示的名称|
|`value`|object|是|无|位置或关键字。value (object): 生效的值，布尔值写on、off|
|`path`|str &#124; int &#124; None|否|()|可变位置。path (str &#124; int &#124; None): 它在配置里的位置，逐层的键与序号。|

### 返回说明

Item。

### 异常说明

无。

返回类型：[Item](chronaxis.configuration.explanation_items.md#api-Item)。

源码：[`src/chronaxis/configuration/explanation_items.py:85`](../../../src/chronaxis/configuration/explanation_items.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-setting_text"></a>
## `setting_text`

把一项设置写成一段文字，用在别的说明中间。

```python
setting_text(plan: 'AnalysisPlan', label: str, value: object, *parts: 'str | int | None') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划；label (str): 设置的名称；value (object): 生效的值；parts (str &#124; int &#124; None): 见setting_item的path。|
|`label`|str|是|无|位置或关键字。label (str): 设置的名称|
|`value`|object|是|无|位置或关键字。value (object): 生效的值|
|`parts`|str &#124; int &#124; None|否|()|可变位置。parts (str &#124; int &#124; None): 见setting_item的path。|

### 返回说明

例如'ddof=0 (default)'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:96`](../../../src/chronaxis/configuration/explanation_items.py#L96)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_scope"></a>
## `_scope`

解释计算的范围。

```python
_scope(value: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str|是|无|位置或关键字。已校验的范围，例如'session'、'event:名称'。|

### 返回说明

英文说明及具体名称。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:105`](../../../src/chronaxis/configuration/explanation_items.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-range_item"></a>
## `range_item`

要分析的时间范围，起止照配置里的写法。

```python
range_item(plan: 'AnalysisPlan') -> Item
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item。

### 异常说明

无。

返回类型：[Item](chronaxis.configuration.explanation_items.md#api-Item)。

源码：[`src/chronaxis/configuration/explanation_items.py:113`](../../../src/chronaxis/configuration/explanation_items.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-source_files"></a>
## `source_files`

一个来源的输入文件。

```python
source_files(source: 'SourcePlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。计划里的一个来源。|

### 返回说明

路径列表，先后照配置；数据写在配置里的来源没有文件，为空列表。

### 异常说明

无；不打开也不查文件。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:122`](../../../src/chronaxis/configuration/explanation_items.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-dbc_files"></a>
## `dbc_files`

各来源用到的DBC。

```python
dbc_files(plan: 'AnalysisPlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

路径文字的元组，同一个文件只写一次。

### 异常说明

无；不打开文件。

返回类型：tuple。

源码：[`src/chronaxis/configuration/explanation_items.py:132`](../../../src/chronaxis/configuration/explanation_items.py#L132)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-rule_items"></a>
## `rule_items`

说明各条规则的有效声明。

```python
rule_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，个数与先后都与plan.rules相同。

### 异常说明

内部模型不符。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:137`](../../../src/chronaxis/configuration/explanation_items.py#L137)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-window_items"></a>
## `window_items`

说明各个窗口。

```python
window_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，先后照配置。

### 异常说明

内部模型不符。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:180`](../../../src/chronaxis/configuration/explanation_items.py#L180)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-sequence_items"></a>
## `sequence_items`

说明各组请求与响应。

```python
sequence_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，先后照配置。

### 异常说明

内部模型不符。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:191`](../../../src/chronaxis/configuration/explanation_items.py#L191)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_time_condition_parts"></a>
## `_time_condition_parts`

规则条件里的时间比较（TIME-COND-01）。

```python
_time_condition_parts(plan: 'AnalysisPlan', rule: 'RulePlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划；rule (RulePlan): 其中一条规则。|
|`rule`|RulePlan|是|无|位置或关键字。rule (RulePlan): 其中一条规则。|

### 返回说明

一段说明的元组；条件里没有时间比较时为空。explain不读日志，具体的分析时间打开文件时（信号表与内存来源是运行开始时）才换算。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/configuration/explanation_items.py:201`](../../../src/chronaxis/configuration/explanation_items.py#L201)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-signal_place"></a>
## `signal_place`

一个信号在来源里的位置，explain与运行报告共用。

```python
signal_place(signal: 'SignalDefinition', source_type: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|SignalDefinition|是|无|位置或关键字。信号定义；source_type (str): 它所属来源的种类。|
|`source_type`|str|是|无|位置或关键字。source_type (str): 它所属来源的种类。|

### 返回说明

CAN信号写通道、报文ID与信号名（位段信号写占用的字节与位、字节序、符号和换算，供对照报文核对）；测量文件写通道；其余写列名。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:213`](../../../src/chronaxis/configuration/explanation_items.py#L213)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-channel_text"></a>
## `channel_text`

一个CAN来源从哪个通道、按哪个DBC取信号，explain与运行报告共用。

```python
channel_text(config: 'LegacyCANSpec | CANTextSpec') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。来源的读取声明。|

### 返回说明

英文说明。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/configuration/explanation_items.py:231`](../../../src/chronaxis/configuration/explanation_items.py#L231)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-export_items"></a>
## `export_items`

三种导出各自的声明，explain与运行报告共用。

```python
export_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，固定三条：信号CSV、信号MF4、原始报文；没有写的那条parts为空。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:242`](../../../src/chronaxis/configuration/explanation_items.py#L242)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-derived_items"></a>
## `derived_items`

说明各个派生量怎样算。

```python
derived_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，先后照配置。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:268`](../../../src/chronaxis/configuration/explanation_items.py#L268)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-calculation_items"></a>
## `calculation_items`

说明各项计算，含逐报文累计。

```python
calculation_items(plan: 'AnalysisPlan') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已加载的计划。|

### 返回说明

Item列表，先后照配置，逐报文累计排在最后。

### 异常说明

内部模型不符。

返回类型：list。

源码：[`src/chronaxis/configuration/explanation_items.py:274`](../../../src/chronaxis/configuration/explanation_items.py#L274)（行号对应 Chronaxis 0.7.0 源码）。
