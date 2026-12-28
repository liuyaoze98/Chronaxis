# `chronaxis.can_convert_ranges`

报文文件转换的截取时间段（FRAME-CONVERT-01/D3）：读用户写的时间段，换算成分析时间范围。

写法: 一段写成“[段名=]起点~终点”（命令行--range、Python函数的文字），或转换配置里的{name, start, end}。包含起点、不含终点；
    一端不限时空着（或省略）。时间怎么写，跟文件里记录时间的方式一致：
    - 文件有日期（ASC日期行、BLF文件头、ISO 8601时间列的原始报文CSV）：写日期时间，例如2026-07-03 04:02:30.5；
    - 文件只有时刻（日内时刻时间列的原始报文CSV）：只写时刻，例如04:02:30.5；
    - 文件是数字时间戳（数值时间列的原始报文CSV）：只写时间戳，与文件里的数一样；
    - ASC与BLF另可写报文自带的秒数：ASC每行开头的秒数、BLF距本文件文件头开始时刻的秒数（不是自1970年起的秒数）。
      多个文件时写“文件名@秒数”；终点不写文件名时沿用起点的文件；只有一个输入文件时可以只写秒数。
    时刻没写am/pm按24小时制，写了按12小时制（12:00:00 am是零点，12:00:00 pm是中午）。
换算: 每个文件先只读第一条报文，得到“文件里记录的时间”与分析时间之差（直接导出写出时用同样的换算）。
    这里的分析时间是精确的：BLF取文件头开始时刻加对象里的整数时间戳，不经过读取库的浮点秒（BUG-RANGE-001），调用方也用同样的精确时间判断
    一帧在不在段里（results.direct_frame_export的exact_ranges）。BLF在分析里用的时间另带不到1微秒的浮点尾数，规则里的时间条件
    （execution.time_cuts）仍按那个时间换算，所以_clock与_exact_clock分开。
    日期时间与时刻按记录时间比较：取记录开始不晚于这个时刻的最后一个文件的换算；“文件名@秒数”用所写文件的换算。
输出: Segment列表，每段为分析时间的[lower_ns, upper_ns)，一端不限时为None；另带两端在文件记录的时间里是多少。
约束: 只读每个文件的第一条报文；不改输入；不按电脑所在时区或日期猜值。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`RangeRequest`](#api-RangeRequest)|用户写的一段（尚未换算）。name为段名（没写为None）；start、end为起点、终点文字（不限为None）；|
|[`FileClock`](#api-FileClock)|一个输入文件的时间换算（只读第一条报文得到）。|
|[`Segment`](#api-Segment)|换算后的一段。name为段名；lower_ns、upper_ns为分析时间范围（不限为None）；text、start、end为用户原样写法|
|[`Segment.to_record`](#api-Segment-to_record)|写进转换记录的内容。|
|[`check_segment_name`](#api-check_segment_name)|核对段名：会进文件名，也不能与写法里的=、~混淆。|
|[`parse_range`](#api-parse_range)|读一段的写法。|
|[`resolve_ranges`](#api-resolve_ranges)|把各段换算成分析时间范围。|
|[`_exact_clock`](#api-_exact_clock)|一个文件的时间换算，全部是精确的整数纳秒（报文文件工具用，BUG-RANGE-001）。|
|[`_clock`](#api-_clock)|只读一个文件的第一条报文，得到它的时间换算。|
|[`_bound`](#api-_bound)|换算一个端点。|
|[`_csv_bound`](#api-_csv_bound)|换算原始报文CSV的一个端点（数值时间戳、时刻或ISO日期时间，与时间列一致）。|
|[`_named`](#api-_named)|按“文件名@秒数”里的文件名找输入文件（先比完整路径，再比文件名，不分大小写）。|
|[`_decimal`](#api-_decimal)|秒数文字换成纳秒（精确到纳秒，更细的位数报错）。|
|[`_time_of_day`](#api-_time_of_day)|时刻文字换成当日零点起的纳秒；没写am/pm按24小时制，写了按12小时制。|
|[`_date_time`](#api-_date_time)|日期时间文字换成不带时区的当地时间纳秒（自1970-01-01零点）。|
|[`format_record`](#api-format_record)|把记录时间写成与用户写法相同的文字，用于报错。|
|[`empty_segments_message`](#api-empty_segments_message)|组织“某些段一帧都没有”的报错，列出文件记录的起止时刻。|
|[`crosses_midnight`](#api-crosses_midnight)|只写时刻的段，文件记录是否跨过午夜（这时只写时刻无法确定是哪一天）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from .planning.checks import PlanValidationError
```

</details>

<a id="api-RangeRequest"></a>
## `RangeRequest`

用户写的一段（尚未换算）。name为段名（没写为None）；start、end为起点、终点文字（不限为None）；
text为原样写法（写进转换记录）；where为报错位置。

```python
class RangeRequest
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str &#124; None|是|无|段名；没写时为None（只截一段时可以不写）。|
|`start`|str &#124; None|是|无|起点文字（包含）；不限时为None。|
|`end`|str &#124; None|是|无|终点文字（不含）；不限时为None。|
|`text`|str|是|无|用户原样写法，写进转换记录。|
|`where`|str|是|无|报错位置，例如“--range（第1个）”或“$.ranges[0]”。|

源码：[`src/chronaxis/can_convert_ranges.py:37`](../../../src/chronaxis/can_convert_ranges.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FileClock"></a>
## `FileClock`

一个输入文件的时间换算（只读第一条报文得到）。

path为文件路径；kind为'asc'、'blf'或'csv'；form为这个文件该怎么写时间（'datetime'、'time'、'timestamp'）；
shift_ns为分析时间减记录时间（同一文件内固定）；first_ns为第一条报文的记录时间（文件没有报文时为None）；
stamp_origin_ns为“报文自带秒数”为0时的记录时间（ASC与BLF；有日期时为日期参照，没有日期时为逐文件偏移）；
unit_ns为数值时间列一单位的纳秒数（其他为None）；zone为ISO时间列没有时区时补的时区分钟数（其他为None）。

```python
class FileClock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|文件路径。|
|`kind`|str|是|无|文件种类：'asc'、'blf'或'csv'。|
|`form`|str|是|无|这个文件该怎样写时间：'datetime'日期时间、'time'只写时刻、'timestamp'数字时间戳、'stamp'只能写报文自带秒数。|
|`shift_ns`|int &#124; None|是|无|分析时间减记录时间（纳秒，同一文件内固定）；文件没有报文时为None。|
|`first_ns`|int &#124; None|是|无|第一条报文的记录时间（纳秒）；文件没有报文时为None。|
|`stamp_origin_ns`|int &#124; None|是|无|报文自带秒数为0时的记录时间（纳秒）：有日期时为日期参照，没有日期时为逐文件偏移；CSV为None。|
|`unit_ns`|int &#124; None|否|None|数值时间列一单位的纳秒数；其他写法为None。|
|`zone`|int &#124; None|否|None|ISO时间列没有时区时补的时区分钟数（来源声明）；其他为None。|

源码：[`src/chronaxis/can_convert_ranges.py:49`](../../../src/chronaxis/can_convert_ranges.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Segment"></a>
## `Segment`

换算后的一段。name为段名；lower_ns、upper_ns为分析时间范围（不限为None）；text、start、end为用户原样写法
（不截取时都为None）；form为起点或终点所用写法；clocks为各文件的时间换算（报错时列出文件记录的起止，不参与比较）。

```python
class Segment
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str &#124; None|是|无|段名；没写或不截取时为None。|
|`lower_ns`|int &#124; None|是|无|分析时间范围起点（纳秒，包含）；不限时为None。|
|`upper_ns`|int &#124; None|是|无|分析时间范围终点（纳秒，不含）；不限时为None。|
|`text`|str &#124; None|否|None|用户原样写法；不截取时为None。|
|`start`|str &#124; None|否|None|起点原样文字；不限或不截取时为None。|
|`end`|str &#124; None|否|None|终点原样文字；不限或不截取时为None。|
|`form`|str &#124; None|否|None|起点或终点所用写法（datetime、time、timestamp、stamp），报错时按它写记录起止。|
|`clocks`|tuple|否|()|各文件的FileClock，报错时列出文件记录的起止，不参与比较。|
|`start_ns`|int &#124; None|否|None|起点在文件记录的时间里是多少（纳秒，按用户写的文字精确换算）；不限时为None。|
|`stop_ns`|int &#124; None|否|None|终点在文件记录的时间里是多少，写法同start_ns；不限时为None。|
|`dated`|bool &#124; None|否|None|start_ns、stop_ns是带日期的当地时间（True）还是没有日期的经过时间（False）；两端不同，或来源是原始报文CSV时为None。|

源码：[`src/chronaxis/can_convert_ranges.py:69`](../../../src/chronaxis/can_convert_ranges.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Segment-to_record"></a>
### `Segment.to_record`

写进转换记录的内容。

```python
Segment.to_record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict（段名、原样写法、分析时间范围）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/can_convert_ranges.py:85`](../../../src/chronaxis/can_convert_ranges.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_segment_name"></a>
## `check_segment_name`

核对段名：会进文件名，也不能与写法里的=、~混淆。

```python
check_segment_name(name: object, where: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|object|是|无|位置或关键字。段名；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

段名（去掉首尾空白）。

### 异常说明

PlanValidationError为不是非空文字，含\ / : * ? " < > | = ~ { }或控制字符，是“.”“..”，或以句点结尾。

返回类型：str。

源码：[`src/chronaxis/can_convert_ranges.py:91`](../../../src/chronaxis/can_convert_ranges.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_range"></a>
## `parse_range`

读一段的写法。

```python
parse_range(value: 'str | dict', where: str) -> RangeRequest
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str &#124; dict|是|无|位置或关键字。文字“[段名=]起点~终点”，或含name、start、end（都可省，但起点终点至少一个）的字典； 字典里的start、end可以是文字或数字（数字按原样转成文字；时间戳位数多时请写成文字以免精度损失）。|
|`where`|str|是|无|位置或关键字。报错位置，例如“--range（第1个）”或“$.ranges[0]”。|

### 返回说明

RangeRequest。

### 异常说明

PlanValidationError为不是文字或字典、没有“~”或有多个“~”、起点终点都空、段名不合规则、字典有其他键。

返回类型：[RangeRequest](chronaxis.can_convert_ranges.md#api-RangeRequest)。

源码：[`src/chronaxis/can_convert_ranges.py:105`](../../../src/chronaxis/can_convert_ranges.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-resolve_ranges"></a>
## `resolve_ranges`

把各段换算成分析时间范围。

```python
resolve_ranges(requests: tuple, files: tuple, source: 'SourcePlan', where: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|tuple|是|无|位置或关键字。RangeRequest序列；为空时返回一个不限范围的段（转换全部报文）。|
|`files`|tuple|是|无|位置或关键字。直接导出要读的各文件声明（ASCSpec、BLFSpec、MDFSpec或CANCSVSpec，已按运行开始规则补好偏移）。|
|`source`|SourcePlan|是|无|位置或关键字。计划里的来源（用来取时区声明）。|
|`where`|str|是|无|位置或关键字。段的报错位置总称（'--range'或'$.ranges'）。|

### 返回说明

Segment列表，次序与requests相同。

### 异常说明

PlanValidationError为段名重复、时间写法看不懂、写法与文件记录时间的方式不符、文件名@里的文件不在输入里、起点不早于终点、ISO时间列没有时区又没写时区；读第一条报文出错时原样传出（OSError、ValueError）。

返回类型：list。

源码：[`src/chronaxis/can_convert_ranges.py:147`](../../../src/chronaxis/can_convert_ranges.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_exact_clock"></a>
## `_exact_clock`

一个文件的时间换算，全部是精确的整数纳秒（报文文件工具用，BUG-RANGE-001）。

```python
_exact_clock(spec: 'ASCSpec | BLFSpec | MDFSpec | CANCSVSpec', source: 'SourcePlan') -> FileClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|ASCSpec &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; MDFSpec &#124; CANCSVSpec|是|无|位置或关键字。一个输入文件的读取声明；source (SourcePlan): 来源（取时区声明）。|
|`source`|SourcePlan|是|无|位置或关键字。source (SourcePlan): 来源（取时区声明）。|

### 返回说明

FileClock；ASC与原始报文CSV的时间是十进制文字精确换算的，MF4的时间本来就是整数，都与_clock相同。

### 异常说明

见_clock。

BLF: 读取库把对象时间换成浮点秒，分析时间因此带不到1微秒的尾数，恰在边界上的帧会被判到另一边。这里取直接读取器给出的整数时间常数（BLFFileScanner的key_base、out_base）与第一帧的整数对象时间；直接读取器打不开的文件退回_clock（这种文件写出时本来就会报错）。

返回类型：[FileClock](chronaxis.can_convert_ranges.md#api-FileClock)。

源码：[`src/chronaxis/can_convert_ranges.py:182`](../../../src/chronaxis/can_convert_ranges.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_clock"></a>
## `_clock`

只读一个文件的第一条报文，得到它的时间换算。

```python
_clock(spec: 'ASCSpec | BLFSpec | MDFSpec | CANCSVSpec', source: 'SourcePlan') -> FileClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|ASCSpec &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; MDFSpec &#124; CANCSVSpec|是|无|位置或关键字。一个输入文件的读取声明；source (SourcePlan): 来源（取时区声明）。|
|`source`|SourcePlan|是|无|位置或关键字。source (SourcePlan): 来源（取时区声明）。|

### 返回说明

FileClock。

### 异常说明

读取或格式错误原样传出（与转换正式读取时相同的报错）。

返回类型：[FileClock](chronaxis.can_convert_ranges.md#api-FileClock)。

源码：[`src/chronaxis/can_convert_ranges.py:209`](../../../src/chronaxis/can_convert_ranges.py#L209)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_bound"></a>
## `_bound`

换算一个端点。

```python
_bound(text: str, clocks: tuple, anchor: 'FileClock | None', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。用户写的时间；clocks (tuple): 各文件的FileClock；anchor (FileClock &#124; None): 起点用“文件名@秒数”时的文件， 终点只写秒数时沿用；where (str): 报错位置。|
|`clocks`|tuple|是|无|位置或关键字。clocks (tuple): 各文件的FileClock|
|`anchor`|[FileClock](chronaxis.can_convert_ranges.md#api-FileClock) &#124; None|是|无|位置或关键字。anchor (FileClock &#124; None): 起点用“文件名@秒数”时的文件，     终点只写秒数时沿用|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

(分析时间纳秒, 写法, 用到“文件名@秒数”时的FileClock否则None, 文件记录的时间纳秒)。

### 异常说明

PlanValidationError为看不懂、与文件记录方式不符、文件不在输入里、文件没有报文或没有日期。

返回类型：tuple。

源码：[`src/chronaxis/can_convert_ranges.py:262`](../../../src/chronaxis/can_convert_ranges.py#L262)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_csv_bound"></a>
## `_csv_bound`

换算原始报文CSV的一个端点（数值时间戳、时刻或ISO日期时间，与时间列一致）。

```python
_csv_bound(text: str, clocks: tuple, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。用户写的时间；clocks (tuple): 各文件的FileClock（同一来源，写法相同）；where (str): 报错位置。|
|`clocks`|tuple|是|无|位置或关键字。clocks (tuple): 各文件的FileClock（同一来源，写法相同）|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

(分析时间纳秒, 写法, None, 文件记录的时间纳秒)。

### 异常说明

PlanValidationError为写法与时间列不符、看不懂、ISO时间列没有时区又没写时区、文件都没有报文。

返回类型：tuple。

源码：[`src/chronaxis/can_convert_ranges.py:310`](../../../src/chronaxis/can_convert_ranges.py#L310)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_named"></a>
## `_named`

按“文件名@秒数”里的文件名找输入文件（先比完整路径，再比文件名，不分大小写）。

```python
_named(name: str, clocks: tuple, where: str)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。用户写的文件名或路径；clocks (tuple): 各文件的FileClock；where (str): 报错位置。|
|`clocks`|tuple|是|无|位置或关键字。clocks (tuple): 各文件的FileClock|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

FileClock。

### 异常说明

PlanValidationError为不在输入里，或同名文件不止一个。同一个文件出现几次（比对时两边是同一个文件）、时间换算又相同时不算重名：写哪一次都是同一个时刻。

源码：[`src/chronaxis/can_convert_ranges.py:346`](../../../src/chronaxis/can_convert_ranges.py#L346)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_decimal"></a>
## `_decimal`

秒数文字换成纳秒（精确到纳秒，更细的位数报错）。

```python
_decimal(text: str, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。秒数文字，例如8.5；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

int纳秒。

### 异常说明

PlanValidationError为不是数字或小数超过9位。

返回类型：int。

源码：[`src/chronaxis/can_convert_ranges.py:365`](../../../src/chronaxis/can_convert_ranges.py#L365)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_time_of_day"></a>
## `_time_of_day`

时刻文字换成当日零点起的纳秒；没写am/pm按24小时制，写了按12小时制。

```python
_time_of_day(text: str, where: str)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。例如04:02:30.5、4:02:30 pm；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

int纳秒；不是时刻写法时为None。

### 异常说明

PlanValidationError为时、分、秒越界（例如24小时制写25点、12小时制写13点）。

源码：[`src/chronaxis/can_convert_ranges.py:380`](../../../src/chronaxis/can_convert_ranges.py#L380)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_date_time"></a>
## `_date_time`

日期时间文字换成不带时区的当地时间纳秒（自1970-01-01零点）。

```python
_date_time(text: str, where: str)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。例如2026-07-03 04:02:30.5、2026-07-03 4:02:30 pm、2026-07-03T04:02:30+08:00；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

(纳秒, 时区分钟数或None)；不是日期时间写法时为None。

### 异常说明

PlanValidationError为日期不存在或时刻越界。

源码：[`src/chronaxis/can_convert_ranges.py:405`](../../../src/chronaxis/can_convert_ranges.py#L405)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-format_record"></a>
## `format_record`

把记录时间写成与用户写法相同的文字，用于报错。

```python
format_record(value_ns: int, form: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。记录时间（纳秒）；form (str): 写法，'datetime'、'time'或其他（写秒数）。|
|`form`|str|是|无|位置或关键字。form (str): 写法，'datetime'、'time'或其他（写秒数）。|

### 返回说明

文字（日期时间、时刻或秒数）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert_ranges.py:428`](../../../src/chronaxis/can_convert_ranges.py#L428)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-empty_segments_message"></a>
## `empty_segments_message`

组织“某些段一帧都没有”的报错，列出文件记录的起止时刻。

```python
empty_segments_message(segments: list, observed: tuple) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segments`|list|是|无|位置或关键字。没有报文的Segment；observed (tuple): 直接导出给出的(全部帧最早分析时间, 最晚分析时间)，没有帧时为(None, None)。|
|`observed`|tuple|是|无|位置或关键字。observed (tuple): 直接导出给出的(全部帧最早分析时间, 最晚分析时间)，没有帧时为(None, None)。|

### 返回说明

文字。

### 异常说明

无。做法: 起止按段用的写法给出——日期时间或时刻写成记录时间；“文件名@秒数”写成首个与最后一个文件的秒数。

返回类型：str。

源码：[`src/chronaxis/can_convert_ranges.py:441`](../../../src/chronaxis/can_convert_ranges.py#L441)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-crosses_midnight"></a>
## `crosses_midnight`

只写时刻的段，文件记录是否跨过午夜（这时只写时刻无法确定是哪一天）。

```python
crosses_midnight(segments: list, observed: tuple) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segments`|list|是|无|位置或关键字。全部Segment；observed (tuple): 全部帧最早、最晚分析时间。|
|`observed`|tuple|是|无|位置或关键字。observed (tuple): 全部帧最早、最晚分析时间。|

### 返回说明

bool。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/can_convert_ranges.py:467`](../../../src/chronaxis/can_convert_ranges.py#L467)（行号对应 Chronaxis 0.7.0 源码）。
