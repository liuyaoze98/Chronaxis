# `chronaxis.mdf_overview`

只读概览MDF文件里的测量信号：有哪些组、哪些通道、单位、类型、多久一个样本（MF4-01/C1）。

职责: 给chronaxis inspect列出写signal_mdf配置要知道的东西；同一个文件里的CAN报文由input_overview另外统计。
输入: MDF 2、3、4文件。输出: 可直接json.dumps的字典，与对应的英文文字行。
约束: 不读完全部数据：排序过的组只取第一条、最后一条与开头一段，几组混写的只取开头一段，所以混写的组不知道结束时间。
    一个组的时间通道或一个通道的换算不能用时写明原因，不影响其余的。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFClock](chronaxis.sources.mdf.md#api-MDFClock)、[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[MasterClock](chronaxis.sources.mdf_values.md#api-MasterClock)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`clock_zone`](#api-clock_zone)|日期时间是哪个时区的。|
|[`measurement`](#api-measurement)|列出一个文件里的测量信号。|
|[`_times`](#api-_times)|各组的第一个、最后一个样本的时间与通常的间隔。|
|[`_channels`](#api-_channels)|一个组的通道，不含时间通道。|
|[`measurement_lines`](#api-measurement_lines)|只有测量信号的文件：文件的概要与各组。|
|[`_range`](#api-_range)|分析时间的起止。|
|[`group_lines`](#api-group_lines)|各组与通道，一个通道一行。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from pathlib import Path
from .input_overview import _local_text, _milliseconds, _span_text, date_reference, recorded_text, undated_words
from .results.budget import ResourceBudget
from .results.readable_format import seconds
from .sources.mdf import MDFClock, file_clock, zone_text
from .sources.mdf3_blocks import open_mdf
from .sources.mdf_blocks import BUS_EVENT, MASTER, VIRTUAL_MASTER, MDF4File, MDFDataGroup, MDFError, MDFGroup, VLSD_GROUP
from .sources.mdf_can import can_kind
from .sources.mdf_records import read_groups
from .sources.mdf_rules import plain_dtype, value_rule
from .sources.mdf_signal import flat_channels
from .sources.mdf_spec import MDFSpec
from .sources.mdf_values import MasterClock
```

</details>

<a id="api-clock_zone"></a>
## `clock_zone`

日期时间是哪个时区的。

```python
clock_zone(clock: MDFClock, local_time: bool) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|[MDFClock](chronaxis.sources.mdf.md#api-MDFClock)|是|无|位置或关键字。时间参照；local_time (bool): 文件头写明是当地时间。|
|`local_time`|bool|是|无|位置或关键字。local_time (bool): 文件头写明是当地时间。|

### 返回说明

'UTC'、'UTC+08:00'这类文字；没有日期、只说是当地时间时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/mdf_overview.py:28`](../../../src/chronaxis/mdf_overview.py#L28)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-measurement"></a>
## `measurement`

列出一个文件里的测量信号。

```python
measurement(path: Path) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。MDF文件。|

### 返回说明

(有没有CAN报文, 概览)。概览的字段: path、format（固定为'mdf'）、version、time_reference、time_zone、date、first_s、last_s（分析时间）、recorded（文件里记录的时间）、groups与notes；groups每项为{group: 组号, name, records, first_s, last_s, interval_ms, channels, problem}，records、last_s、interval_ms不知道时为None；channels每项为{name, unit, type, choices, note, problem}，choices为有没有状态文字表，note为换算里没有照用的部分。

### 异常说明

MDFError、OSError。

返回类型：tuple。

源码：[`src/chronaxis/mdf_overview.py:35`](../../../src/chronaxis/mdf_overview.py#L35)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_times"></a>
## `_times`

各组的第一个、最后一个样本的时间与通常的间隔。

```python
_times(file: MDF4File, item: MDFDataGroup, wanted: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；item (MDFDataGroup): 数据组；wanted (list): 其中要看的通道组。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组|
|`wanted`|list|是|无|位置或关键字。wanted (list): 其中要看的通道组。|

### 返回说明

每组一项(第一个, 最后一个, 间隔, 不能用的原因)，时间为距文件开始时刻的纳秒，不知道的为None。

### 异常说明

MDFError为文件损坏。

返回类型：list。

源码：[`src/chronaxis/mdf_overview.py:65`](../../../src/chronaxis/mdf_overview.py#L65)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_channels"></a>
## `_channels`

一个组的通道，不含时间通道。

```python
_channels(file: MDF4File, group: MDFGroup) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件与组。|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。file (MDF4File)、group (MDFGroup): 文件与组。|

### 返回说明

见measurement。

### 异常说明

MDFError为文件损坏。

返回类型：list。

源码：[`src/chronaxis/mdf_overview.py:99`](../../../src/chronaxis/mdf_overview.py#L99)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-measurement_lines"></a>
## `measurement_lines`

只有测量信号的文件：文件的概要与各组。

```python
measurement_lines(item: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。measurement给出的概览。|

### 返回说明

英文文字行。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/mdf_overview.py:117`](../../../src/chronaxis/mdf_overview.py#L117)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_range"></a>
## `_range`

分析时间的起止。

```python
_range(item: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。文件或组。|

### 返回说明

英文文字；不知道结束时间时只写开始。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/mdf_overview.py:135`](../../../src/chronaxis/mdf_overview.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-group_lines"></a>
## `group_lines`

各组与通道，一个通道一行。

```python
group_lines(item: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。带groups的概览。|

### 返回说明

英文文字行。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/mdf_overview.py:140`](../../../src/chronaxis/mdf_overview.py#L140)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-59"></a>
### 第59行匿名函数

```python
lambda stamp: recorded_text(None if stamp is None else stamp + clock.record_ns, dated)
```

|参数|含义|返回/异常|
|---|---|---|
|`stamp`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-54"></a>
### 第54行匿名函数

```python
lambda stamp: None if stamp is None else seconds(stamp + clock.analysis_ns)
```

|参数|含义|返回/异常|
|---|---|---|
|`stamp`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
