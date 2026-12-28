# `chronaxis.report.figures`

报告里的小图（HTML-REPORT-01/A2）：时间轴刻度与色块图，写成直接放进页面的SVG。

2026-12-27 | [school] liuyaoze。
输入: 画图的起止时间与若干行，每行有名称和若干个事件——[起, 止)的一段，或只有一个时刻的点。时间都是整数纳秒。
输出: SVG标签（page.Markup）与图下面的说明。事件时间线、文件覆盖图、差异位置图都用block_chart。
流程: 先算出位置——time_position换算横坐标、time_ticks选刻度、RowShaper逐个收下一行的事件，太多时按像素合并
    （row_shapes是一次给出全部事件的写法）；block_chart只负责把算好的位置写成标签。
坐标: 横坐标与宽度的内部单位是百分之一像素的整数，全程整数运算，不经过浮点数，所以同样的输入在任何电脑上结果相同；
    写进SVG时固定两位小数。画图区的左边界是横坐标0，名称列在它左边。
约束: 不取当前时间，不读写文件；名称一律转义。只用标准库。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Markup](chronaxis.report.page.md#api-Markup)、[Record](chronaxis.report.page.md#api-Record)

## 对象导航

|对象|用途|
|---|---|
|[`Tick`](#api-Tick)|时间轴上的一个刻度。|
|[`RowShapes`](#api-RowShapes)|一行要画的东西，单位都是百分之一像素。|
|[`ChartRow`](#api-ChartRow)|色块图的一行。|
|[`Chart`](#api-Chart)|画好的图。|
|[`drawn_range`](#api-drawn_range)|实际画出来的时间范围。|
|[`time_position`](#api-time_position)|把时间换算成横坐标。|
|[`_steps`](#api-_steps)|从小到大给出可选的刻度间隔。|
|[`_tick_text`](#api-_tick_text)|一个刻度的文字与它所在的日期。|
|[`time_ticks`](#api-time_ticks)|选时间轴的刻度。|
|[`RowShaper`](#api-RowShaper)|逐个收下一行的事件，收完给出要画的色块与竖线；占的内存至多是limit + 1个事件，或每个像素列一个字节，与事件个数无关。|
|[`RowShaper.__init__`](#api-RowShaper-__init__)|记下画图范围，还没有事件。|
|[`RowShaper.add`](#api-RowShaper-add)|收下一个事件，看不见的不留。|
|[`RowShaper.merge`](#api-RowShaper-merge)|改为只记哪些像素列有事件，留着的事件并进去。|
|[`RowShaper._mark`](#api-RowShaper-_mark)|把一个看得见的事件盖住的像素列记成有事件。|
|[`RowShaper.runs`](#api-RowShaper-runs)|合并后有事件的各段像素列。|
|[`RowShaper.shapes`](#api-RowShaper-shapes)|给出到现在为止要画的东西；之后还可以再收。|
|[`merged_columns`](#api-merged_columns)|按像素合并：找出有事件的像素列，相邻的连成一段。|
|[`row_shapes`](#api-row_shapes)|算出一行要画的色块与竖线。|
|[`coordinate`](#api-coordinate)|把坐标写成SVG里的数。|
|[`short_text`](#api-short_text)|名称列里的一段文字，放在<text>标签里面。|
|[`axis_markup`](#api-axis_markup)|画图区下面的时间轴：一条横线，下面是各刻度的文字与日期。|
|[`block_chart`](#api-block_chart)|画一张色块图：每行一个名称和若干色块、竖线，下面是时间轴。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Iterable, Iterator
from datetime import date
from typing import NamedTuple
from .page import Markup, Record, escape
from ..results.readable_text import display_width
```

</details>

<a id="api-Tick"></a>
## `Tick`

时间轴上的一个刻度。

```python
class Tick(NamedTuple)
```

继承关系：NamedTuple。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|类成员，不作为构造参数填写|无|刻度的时间（纳秒）。|
|`x`|int|类成员，不作为构造参数填写|无|横坐标，单位是百分之一像素。|
|`text`|str|类成员，不作为构造参数填写|无|刻度文字，例如'04:02:30'、'8.5 s'。|
|`date`|str|类成员，不作为构造参数填写|无|第二行的日期；与前一个刻度同一天、没有日期或文字本身就是日期时为空。|

源码：[`src/chronaxis/report/figures.py:38`](../../../src/chronaxis/report/figures.py#L38)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShapes"></a>
## `RowShapes`

一行要画的东西，单位都是百分之一像素。

```python
class RowShapes(NamedTuple)
```

继承关系：NamedTuple。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`blocks`|tuple|类成员，不作为构造参数填写|无|各色块的(横坐标, 宽度)。|
|`points`|tuple|类成员，不作为构造参数填写|无|各竖线的横坐标；合并后并入色块，为空。|
|`merged`|bool|类成员，不作为构造参数填写|无|是否因为超过上限而按像素合并过。|

源码：[`src/chronaxis/report/figures.py:47`](../../../src/chronaxis/report/figures.py#L47)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChartRow"></a>
## `ChartRow`

色块图的一行。

```python
class ChartRow(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|str|类成员，不作为构造参数填写|无|这一行的名称，例如规则名、文件名。|
|`items`|Iterable &#124; [RowShapes](chronaxis.report.figures.md#api-RowShapes)|类成员，不作为构造参数填写|无|各事件的(起, 止)纳秒，止为None是点事件，可以是只能走一遍的迭代器；或者已经由RowShaper算好的RowShapes。|
|`kind`|str|类成员，不作为构造参数填写|'event'|颜色，'event'或'file'；'file'的各段按时间先后轮流用两种深浅的灰。|

源码：[`src/chronaxis/report/figures.py:55`](../../../src/chronaxis/report/figures.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Chart"></a>
## `Chart`

画好的图。

```python
class Chart(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`markup`|[Markup](chronaxis.report.page.md#api-Markup)|类成员，不作为构造参数填写|无|SVG标签；一行都没有时为空。|
|`note`|str|类成员，不作为构造参数填写|无|图下面要写的说明（哪几行合并过）；没有要说明的时为空文字。|

源码：[`src/chronaxis/report/figures.py:63`](../../../src/chronaxis/report/figures.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-drawn_range"></a>
## `drawn_range`

实际画出来的时间范围。

```python
drawn_range(start_ns: int, end_ns: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。要画的开始时间（纳秒）。|
|`end_ns`|int|是|无|位置或关键字。要画的结束时间（纳秒）。|

### 返回说明

(开始, 结束)。两者不同时原样返回；相同时（例如文件里只有一帧）前后各加半秒，这个时刻正好在图的正中。已经处理过的范围再处理一遍不变。

### 异常说明

ValueError为结束早于开始。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:70`](../../../src/chronaxis/report/figures.py#L70)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_position"></a>
## `time_position`

把时间换算成横坐标。

```python
time_position(time_ns: int, start_ns: int, end_ns: int, width: int) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。要换算的时间（纳秒）。|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒），对应横坐标0。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒），对应横坐标width。|
|`width`|int|是|无|位置或关键字。画图区宽度（像素）。|

### 返回说明

横坐标，单位是百分之一像素的整数。

### 异常说明

ValueError为结束早于开始。公式: x = (time − start) × width × 100 ÷ (end − start)，四舍五入到整数（正好一半时进一）；整数算法是(2 × (time − start) × width × 100 + span) // (2 × span)，span = end − start。早于开始的按开始算，晚于结束的按结束算；起止相同时先按drawn_range加宽。

返回类型：int。

源码：[`src/chronaxis/report/figures.py:84`](../../../src/chronaxis/report/figures.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_steps"></a>
## `_steps`

从小到大给出可选的刻度间隔。

```python
_steps(dated: bool) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dated`|bool|是|无|位置或关键字。时间有没有日期。|

### 返回说明

间隔（纳秒）的无穷迭代器。没有日期时全是1、2、5乘以10的整数次方；有日期时不足一秒与超过半天的也是这样（后者以天为单位），一秒到半天之间用_CLOCK_STEPS。

### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/figures.py:103`](../../../src/chronaxis/report/figures.py#L103)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_tick_text"></a>
## `_tick_text`

一个刻度的文字与它所在的日期。

```python
_tick_text(time_ns: int, step: int, dated: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。刻度的时间（纳秒）；有日期时以1970-01-01零点为零。|
|`step`|int|是|无|位置或关键字。刻度间隔（纳秒），决定写到时分、秒还是几位小数。|
|`dated`|bool|是|无|位置或关键字。时间有没有日期。|

### 返回说明

(文字, 日期)。没有日期时例如('8.5 s', '')，单位始终是秒，与结果表里的秒数能直接对照；间隔不足一天时例如('04:02', '2026-07-03')，间隔不是整分钟时带秒；间隔为一天以上时例如('2026-07-03', '')。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:122`](../../../src/chronaxis/report/figures.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_ticks"></a>
## `time_ticks`

选时间轴的刻度。

```python
time_ticks(start_ns: int, end_ns: int, width: int, dated: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒）；有日期时以1970-01-01零点为零，是记录里写的当地时间。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒）。|
|`width`|int|是|无|位置或关键字。画图区宽度（像素）。|
|`dated`|bool|是|无|位置或关键字。时间有没有日期；没有时刻度写秒数。|

### 返回说明

各刻度Tick，按时间先后；画图区窄得放不下一个间隔时可能为空。

### 异常说明

ValueError为结束早于开始。规则: 间隔取_steps里第一个满足“间隔 × width ≥ 需要的像素 × (end − start)”的；需要的像素是7 × 刻度文字的字符数 + 14，字符数取两端文字里较长的，有日期时至少按日期的10个字符算。刻度是间隔的整数倍，从不早于开始的第一个到不晚于结束的最后一个，两端正好是整数倍时都算。有日期而间隔不足一天时，第一个刻度和每次换日的刻度另带日期。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:150`](../../../src/chronaxis/report/figures.py#L150)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper"></a>
## `RowShaper`

逐个收下一行的事件，收完给出要画的色块与竖线；占的内存至多是limit + 1个事件，或每个像素列一个字节，与事件个数无关。

看得见的事件不超过limit个时原样留着；多出一个就改为只记哪些像素列有事件，已经留着的也并进去。
与row_shapes一次收下全部事件的结果相同，交来的先后只影响没有合并时各色块写出的先后。

```python
RowShaper(start_ns: int, end_ns: int, width: int, limit: int)
```


源码：[`src/chronaxis/report/figures.py:182`](../../../src/chronaxis/report/figures.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-__init__"></a>
### `RowShaper.__init__`

记下画图范围，还没有事件。

```python
RowShaper.__init__(start_ns: int, end_ns: int, width: int, limit: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒）。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒）；与开始相同时前后各加半秒。|
|`width`|int|是|无|位置或关键字。画图区宽度（像素），也就是合并后像素列的个数。|
|`limit`|int|是|无|位置或关键字。最多单独画多少个（色块与竖线合计，画图范围外的不算）。|

#### 返回说明

None。

#### 异常说明

ValueError为结束早于开始。

源码：[`src/chronaxis/report/figures.py:189`](../../../src/chronaxis/report/figures.py#L189)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-add"></a>
### `RowShaper.add`

收下一个事件，看不见的不留。

```python
RowShaper.add(begin: int, end: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|int|是|无|位置或关键字。开始（纳秒）；end (int &#124; None): 结束（纳秒）；点事件为None。|
|`end`|int &#124; None|是|无|位置或关键字。end (int &#124; None): 结束（纳秒）|

#### 返回说明

None。

#### 异常说明

ValueError为结束早于开始。规则: [起, 止)与画图范围有重叠时可见——起 < 范围结束且止 > 范围开始，超出范围的部分裁掉；点事件在范围内（含两端）时可见。起止相同的一段没有长度，按点事件画，否则只有一帧的文件会看不见。

返回类型：None。

源码：[`src/chronaxis/report/figures.py:204`](../../../src/chronaxis/report/figures.py#L204)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-merge"></a>
### `RowShaper.merge`

改为只记哪些像素列有事件，留着的事件并进去。

```python
RowShaper.merge() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None；已经合并过的不变。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/figures.py:233`](../../../src/chronaxis/report/figures.py#L233)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-_mark"></a>
### `RowShaper._mark`

把一个看得见的事件盖住的像素列记成有事件。

```python
RowShaper._mark(begin: int, end: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|int|是|无|位置或关键字。裁到范围内的开始（纳秒）；end (int &#124; None): 裁到范围内的结束；点事件为None。|
|`end`|int &#124; None|是|无|位置或关键字。end (int &#124; None): 裁到范围内的结束|

#### 返回说明

None。

#### 异常说明

无。规则: 第k列代表时间[start + k × span ÷ width, start + (k+1) × span ÷ width)，span = end − start。一段[起, 止)盖住从floor((起 − start) × width ÷ span)到ceil((止 − start) × width ÷ span) − 1的各列，只碰到一点的列也算；点事件盖住floor((时刻 − start) × width ÷ span)这一列，正好在范围结束的算最后一列。

返回类型：None。

源码：[`src/chronaxis/report/figures.py:241`](../../../src/chronaxis/report/figures.py#L241)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-runs"></a>
### `RowShaper.runs`

合并后有事件的各段像素列。

```python
RowShaper.runs() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

各段的(第一列, 最后一列加一)，从左到右，相邻两段之间至少隔一个没有事件的列；还没有合并时为空。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:257`](../../../src/chronaxis/report/figures.py#L257)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RowShaper-shapes"></a>
### `RowShaper.shapes`

给出到现在为止要画的东西；之后还可以再收。

```python
RowShaper.shapes() -> RowShapes
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RowShapes。

#### 异常说明

无。规则: 没有合并时，色块的横坐标是time_position(起)，宽度是time_position(止) − time_position(起)；不足1像素的画成1像素宽，否则浏览器里看不见，这时超出右边界的往左移到贴着右边界。合并后每段是runs给出的整列。

返回类型：[RowShapes](chronaxis.report.figures.md#api-RowShapes)。

源码：[`src/chronaxis/report/figures.py:267`](../../../src/chronaxis/report/figures.py#L267)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-merged_columns"></a>
## `merged_columns`

按像素合并：找出有事件的像素列，相邻的连成一段。

```python
merged_columns(items: Iterable, start_ns: int, end_ns: int, width: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`items`|Iterable|是|无|位置或关键字。各事件的(起, 止)纳秒；止为None是点事件。可以是只能走一遍的迭代器，不保存在内存里。|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒）。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒）。|
|`width`|int|是|无|位置或关键字。画图区宽度（像素），也就是像素列的个数。|

### 返回说明

各段的(第一列, 最后一列加一)，见RowShaper.runs。

### 异常说明

ValueError为结束早于开始，或某个事件的止早于起。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:289`](../../../src/chronaxis/report/figures.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-row_shapes"></a>
## `row_shapes`

算出一行要画的色块与竖线。

```python
row_shapes(items: Iterable, start_ns: int, end_ns: int, width: int, limit: int) -> RowShapes
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`items`|Iterable|是|无|位置或关键字。各事件的(起, 止)纳秒；止为None是点事件。可以是只能走一遍的迭代器。|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒）。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒）。|
|`width`|int|是|无|位置或关键字。画图区宽度（像素）。|
|`limit`|int|是|无|位置或关键字。最多单独画多少个（色块与竖线合计，画图范围外的不算）；多一个就整行按像素合并。|

### 返回说明

RowShapes，见RowShaper.shapes。

### 异常说明

ValueError为结束早于开始，或某个事件的止早于起。

返回类型：[RowShapes](chronaxis.report.figures.md#api-RowShapes)。

源码：[`src/chronaxis/report/figures.py:306`](../../../src/chronaxis/report/figures.py#L306)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-coordinate"></a>
## `coordinate`

把坐标写成SVG里的数。

```python
coordinate(value: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int|是|无|位置或关键字。百分之一像素，不为负。|

### 返回说明

固定两位小数的像素数，例如'12.50'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/figures.py:323`](../../../src/chronaxis/report/figures.py#L323)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-short_text"></a>
## `short_text`

名称列里的一段文字，放在<text>标签里面。

```python
short_text(label: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|str|是|无|位置或关键字。名称；太长时截断并加省略号，鼠标停在上面能看到全名。|

### 返回说明

转义好的文字，截断时前面有<title>。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/figures.py:328`](../../../src/chronaxis/report/figures.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-axis_markup"></a>
## `axis_markup`

画图区下面的时间轴：一条横线，下面是各刻度的文字与日期。

```python
axis_markup(ticks: tuple, bottom: int, width: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ticks`|tuple|是|无|位置或关键字。time_ticks选好的刻度；bottom (int): 横线的纵坐标（像素）；width (int): 画图区宽度（像素）。|
|`bottom`|int|是|无|位置或关键字。bottom (int): 横线的纵坐标（像素）|
|`width`|int|是|无|位置或关键字。width (int): 画图区宽度（像素）。|

### 返回说明

(标签, 横线下面占多高)；标签放在画图区自己的<g>里，横坐标从画图区的左边算起。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/figures.py:344`](../../../src/chronaxis/report/figures.py#L344)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-block_chart"></a>
## `block_chart`

画一张色块图：每行一个名称和若干色块、竖线，下面是时间轴。

```python
block_chart(rows: Iterable, start_ns: int, end_ns: int, *, dated: bool, limit: int, label: str, width: int=PLOT_WIDTH) -> Chart
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|Iterable|是|无|位置或关键字。各行ChartRow，从上到下；已经算好的行（RowShapes）须是按同样的起止时间、宽度与limit算的。|
|`start_ns`|int|是|无|位置或关键字。画图范围的开始（纳秒）。|
|`end_ns`|int|是|无|位置或关键字。画图范围的结束（纳秒）；与开始相同时前后各加半秒。|
|`dated`|bool|是|无|仅关键字。时间有没有日期，决定刻度写日期时间还是秒数。|
|`limit`|int|是|无|仅关键字。一行最多单独画多少个，超过时整行按像素合并。|
|`label`|str|是|无|仅关键字。图的文字说明，给读屏软件用。|
|`width`|int|否|PLOT_WIDTH|仅关键字。画图区宽度（像素）。|

### 返回说明

Chart；一行都没有时图与说明都为空。

### 异常说明

ValueError为结束早于开始、某个事件的止早于起；KeyError为不认识的颜色；行里迭代器的异常原样传出。

返回类型：[Chart](chronaxis.report.figures.md#api-Chart)。

源码：[`src/chronaxis/report/figures.py:359`](../../../src/chronaxis/report/figures.py#L359)（行号对应 Chronaxis 0.7.0 源码）。
