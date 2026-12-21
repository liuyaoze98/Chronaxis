# `chronaxis.execution.time_cuts`

把规则条件里的时间比较换算成分析时间上的切点（TIME-COND-01/A2）。

输入: 规则的时间比较（core.time_conditions.TimeComparison）与它所用来源的记录时间（SourceClock）。
    CAN文件来源的SourceClock由read_source_clock得到：每个输入文件只读第一条报文，得到“文件里记录的时间”与分析时间之差
    （与can convert --range的换算完全相同，复用can_convert_ranges._clock）。信号表与内存来源由records_source_clock给出
    （TIME-COND-01/B4）：时间是绝对时间（time.time_type: absolute）时，记录的时间就是UTC时刻，分析时间＝UTC＋time.offset，
    再带上来源的time.timezone；时间是相对时间时没有日期。elapsed要用的第一条记录由调用方在读到后给出。
处理:
    - time：复用--range的端点换算（can_convert_ranges._bound）。日期时间按“记录开始不晚于这个时刻的最后一个文件”换算，
      “文件名@秒数”按所写文件换算，原始报文CSV按时间列的写法；比较的是文件里记录的当地日期时间，不按电脑时区。
      绝对时间的信号表与内存来源：常量写了时区按常量，没写按来源的time.timezone，切点＝常量对应的UTC时刻＋time.offset。
    - elapsed：零点是第一个文件记下的开始时刻（ASC日期行、BLF文件头，即报文自带秒数为0的时刻）；原始报文CSV、信号表、
      内存来源没有这个时刻，取第一条记录的时刻。几个文件时取各文件里最早的。
    - time_of_day：每天在记录时刻[a, b)为真（由比较符与常量定出），按time的换算逐天换成分析时间；
      切点按需逐天生成（next_cut只看相邻几天），不一次展开整个会话。绝对时间的信号表与内存来源按time.timezone
      （须是固定时区）取当地时刻。
输出: 每个比较一个切点对象（ThresholdCuts或DailyCuts），提供value_at（某一时刻的真假）、next_cut（下一个切点及从它起的值）
    与cuts（一段时间里排好序的切点）；RuleTimeCuts把一条规则的全部比较合在一起。时间都是分析时间的整数纳秒。
    按列路径（TIME-COND-01/B2）另用整列版本：values_at（一列时刻上的值，逐行等于value_at）、changes_at（一列时刻上是否有比较
    恰在此刻变值）与cut_times（一段时间及其后若干个切点的时刻），结果与逐个调用相同。
边界: 时间轴是整数纳秒，所以“>”“<=”的切点在常量之后1纳秒：time > T从T+1ns起为真，time <= T从T+1ns起为假。
约束: 只读每个文件的第一条报文，不改输入；来源没有日期（没有日期行的ASC、相对时间的信号表与内存来源）却要比较日期时间
    或时刻时报错，提示改写“文件名@秒数”或elapsed。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)

## 对象导航

|对象|用途|
|---|---|
|[`SourceClock`](#api-SourceClock)|一个来源的记录时间：CAN文件的逐文件换算，或信号表、内存来源的绝对时间设置与第一条记录时刻。|
|[`SourceClock.__post_init__`](#api-SourceClock-__post_init__)|核对文件换算与记录来源的写法。|
|[`source_file_specs`](#api-source_file_specs)|列出CAN来源各输入文件的读取声明，与直接导出、can convert读取的文件相同。|
|[`records_source_clock`](#api-records_source_clock)|信号表或内存来源的记录时间（TIME-COND-01/B4）。|
|[`read_source_clock`](#api-read_source_clock)|读CAN来源每个输入文件的第一条报文，得到各文件记录时间与分析时间之差。|
|[`ThresholdCuts`](#api-ThresholdCuts)|time或elapsed的一个比较：只有一个切点，切点前后的值相反。|
|[`ThresholdCuts.__init__`](#api-ThresholdCuts-__init__)|按比较符定出切点。|
|[`ThresholdCuts.value_at`](#api-ThresholdCuts-value_at)|某一分析时刻的值。|
|[`ThresholdCuts.next_cut`](#api-ThresholdCuts-next_cut)|晚于某一时刻的下一个切点。|
|[`ThresholdCuts.cuts`](#api-ThresholdCuts-cuts)|[start_ns, end_ns)里的切点。|
|[`ThresholdCuts.values_at`](#api-ThresholdCuts-values_at)|一列分析时刻上的值，逐行等于value_at（按列路径用）。|
|[`ThresholdCuts.cut_times`](#api-ThresholdCuts-cut_times)|晚于low_ns的切点时刻（按列路径找候选用）：只有一个切点，晚于low_ns时就是它。|
|[`_RecordMap`](#api-_RecordMap)|记录的当地时间与分析时间的换算（time_of_day用）；多个文件时按“记录开始不晚于这个时刻的最后一个文件”。|
|[`_RecordMap.__init__`](#api-_RecordMap-__init__)|保存换算表。|
|[`_RecordMap.to_analysis`](#api-_RecordMap-to_analysis)|当地记录时间换成分析时间，与--range的日期时间端点相同（记录开始不晚于它的最后一个文件）。|
|[`_RecordMap.to_record`](#api-_RecordMap-to_record)|分析时间换回当地记录时间（取分析开始不晚于它的最后一个文件），只用来估计在哪一天。|
|[`_RecordMap.to_record_array`](#api-_RecordMap-to_record_array)|to_record的整列版本，逐行相同。|
|[`DailyCuts`](#api-DailyCuts)|time_of_day的一个比较：每天在当地记录时刻[a, b)为真，按需逐天生成切点。|
|[`DailyCuts.__init__`](#api-DailyCuts-__init__)|按比较符定出每天为真的一段。|
|[`DailyCuts._window`](#api-DailyCuts-_window)|values_at用的某一天附近的切点：该天前两天到后一天，按时间排好序，整理成数组并缓存。|
|[`DailyCuts._day`](#api-DailyCuts-_day)|第day天（当地记录日期，自1970-01-01数起）的两个切点。|
|[`DailyCuts._around`](#api-DailyCuts-_around)|某一时刻所在天前后几天的切点。|
|[`DailyCuts.value_at`](#api-DailyCuts-value_at)|某一分析时刻的值：不晚于它的最后一个切点给出的值。|
|[`DailyCuts.next_cut`](#api-DailyCuts-next_cut)|晚于某一时刻的下一个切点，只看它前后几天。|
|[`DailyCuts.cuts`](#api-DailyCuts-cuts)|[start_ns, end_ns)里的切点，只生成这段时间涉及的几天。|
|[`DailyCuts.values_at`](#api-DailyCuts-values_at)|一列分析时刻上的值，逐行等于value_at（按列路径用）。|
|[`DailyCuts.cut_times`](#api-DailyCuts-cut_times)|晚于low_ns的切点时刻：到high_ns所在的那天为止的全部，再加high_ns之后至少extra个（按列路径找候选用）。|
|[`TimeCut`](#api-TimeCut)|一个切点：分析时刻、哪个比较、从这一刻起的值（True为由假变真，False为由真变假）。|
|[`RuleTimeCuts`](#api-RuleTimeCuts)|一条规则全部时间比较的切点；相同写法的比较共用一个切点对象。|
|[`RuleTimeCuts.__init__`](#api-RuleTimeCuts-__init__)|保存各比较的切点。|
|[`RuleTimeCuts.value_at`](#api-RuleTimeCuts-value_at)|某个比较在某一时刻的值。|
|[`RuleTimeCuts.next_cut`](#api-RuleTimeCuts-next_cut)|晚于某一时刻、规则里任一比较的下一个切点。|
|[`RuleTimeCuts.values_at`](#api-RuleTimeCuts-values_at)|某个比较在一列分析时刻上的值（按列路径用），逐行等于value_at。|
|[`RuleTimeCuts.changes_at`](#api-RuleTimeCuts-changes_at)|一列分析时刻上，是否有比较恰在该时刻变值（time_change_at的整列版本）。|
|[`RuleTimeCuts.cut_times`](#api-RuleTimeCuts-cut_times)|全部比较晚于low_ns的切点时刻，去重排好：到high_ns为止的全部，再加之后至少extra个。|
|[`RuleTimeCuts.cuts`](#api-RuleTimeCuts-cuts)|[start_ns, end_ns)里全部比较的切点，按时间排好序（同一时刻按比较第一次出现的次序）。|
|[`rule_time_cuts`](#api-rule_time_cuts)|换算一条规则的全部时间比较。|
|[`comparison_cuts`](#api-comparison_cuts)|换算一个时间比较。|
|[`elapsed_zero`](#api-elapsed_zero)|elapsed的零点（分析时间纳秒）。|
|[`_require_dates`](#api-_require_dates)|ASC、BLF来源要比较日期时间或时刻时，每个有报文的文件都须记有日期（ASC日期行、BLF文件头）。|
|[`_record_map`](#api-_record_map)|建立time_of_day用的当地记录时间换算。|
|[`_utc_time`](#api-_utc_time)|绝对时间的信号表、内存来源：带日期的日期时间常量换成UTC纳秒（还没加time.offset）。|
|[`_utc_day_map`](#api-_utc_day_map)|绝对时间的信号表、内存来源：time_of_day用的当地时间换算（当地时间＝UTC＋时区，分析时间＝UTC＋offset）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from ..can_convert_ranges import DAY_NS, _bound
from ..core.time_conditions import TimeComparison
from ..planning.checks import PlanValidationError
```

</details>

<a id="api-SourceClock"></a>
## `SourceClock`

一个来源的记录时间：CAN文件的逐文件换算，或信号表、内存来源的绝对时间设置与第一条记录时刻。

不变量: 文件来源clocks非空，first_record_ns为None、utc为False；信号表与内存来源clocks为空：
相对时间时（utc为False）first_record_ns必须是整数（只能换算elapsed），绝对时间时（utc为True，B4）
first_record_ns可以为None（只比较time、time_of_day的规则不用第一条记录）。

```python
class SourceClock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|来源名。|
|`clocks`|tuple|否|()|各输入文件的FileClock（ASC、BLF或原始报文CSV），按来源声明的次序；信号表与内存来源为空元组。|
|`first_record_ns`|int &#124; None|否|None|信号表与内存来源第一条记录的分析时间（纳秒），作elapsed的零点；文件来源或还不知道时为None。|
|`utc`|bool|否|False|信号表与内存来源的时间是绝对时间（记录的时间就是UTC时刻）时为True；文件来源与相对时间为False。|
|`offset_ns`|int|否|0|绝对时间的信号表与内存来源的time.offset（纳秒）：分析时间＝UTC＋offset。|
|`zone`|tzinfo &#124; None|否|None|绝对时间的信号表与内存来源的time.timezone；没写为None（常量须自带时区，time_of_day不能用）。|
|`zone_text`|str &#124; None|否|None|time.timezone的原文，报错时照写；没写为None。|

源码：[`src/chronaxis/execution/time_cuts.py:39`](../../../src/chronaxis/execution/time_cuts.py#L39)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-SourceClock-__post_init__"></a>
### `SourceClock.__post_init__`

核对文件换算与记录来源的写法。

```python
SourceClock.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ValueError为文件来源带了记录来源的设置、记录来源缺第一条记录又不是绝对时间，或first_record_ns不是整数。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:55`](../../../src/chronaxis/execution/time_cuts.py#L55)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-source_file_specs"></a>
## `source_file_specs`

列出CAN来源各输入文件的读取声明，与直接导出、can convert读取的文件相同。

```python
source_file_specs(source: 'SourcePlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。已在运行开始定下文件接法与逐文件偏移的来源（resolve_plan_file_merge之后）。|

### 返回说明

ASCSpec、BLFSpec或CANCSVSpec的元组；信号表与内存来源为空元组。

### 异常说明

无；不读文件。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:68`](../../../src/chronaxis/execution/time_cuts.py#L68)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-records_source_clock"></a>
## `records_source_clock`

信号表或内存来源的记录时间（TIME-COND-01/B4）。

```python
records_source_clock(source: 'SourcePlan', first_record_ns: 'int | None'=None) -> SourceClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。信号表或内存来源；first_record_ns (int &#124; None): 第一条记录的分析时间（纳秒）， 规则比较了elapsed时由调用方在读到后给出；只比较time、time_of_day时可以为None。|
|`first_record_ns`|int &#124; None|否|None|位置或关键字。first_record_ns (int &#124; None): 第一条记录的分析时间（纳秒），     规则比较了elapsed时由调用方在读到后给出|

### 返回说明

SourceClock（clocks为空）。绝对时间时utc为True，带上time.offset与time.timezone；相对时间时只有第一条记录。

### 异常说明

ValueError为相对时间却没有给出第一条记录；time.timezone无法解析时的PlanValidationError（配置检查时已核对过）。

返回类型：[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)。

源码：[`src/chronaxis/execution/time_cuts.py:86`](../../../src/chronaxis/execution/time_cuts.py#L86)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-read_source_clock"></a>
## `read_source_clock`

读CAN来源每个输入文件的第一条报文，得到各文件记录时间与分析时间之差。

```python
read_source_clock(source: 'SourcePlan') -> SourceClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。ASC、BLF或原始报文CSV来源，已在运行开始定下文件接法与逐文件偏移（resolve_plan_file_merge之后）。|

### 返回说明

SourceClock（clocks为各文件的FileClock）。

### 异常说明

ValueError为信号表或内存来源（它们没有输入文件可读，用records_source_clock）；读取或格式错误原样传出（与正式读取相同的报错）。

### 副作用说明

每个文件只读第一条报文并随即关闭。

返回类型：[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)。

源码：[`src/chronaxis/execution/time_cuts.py:104`](../../../src/chronaxis/execution/time_cuts.py#L104)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts"></a>
## `ThresholdCuts`

time或elapsed的一个比较：只有一个切点，切点前后的值相反。

不变量: cut_ns为分析时间纳秒；after为从切点起（含切点）的值，切点之前是not after。

```python
ThresholdCuts(comparison: TimeComparison, threshold_ns: int) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('comparison', 'cut_ns', 'after')|限定实例内部可保存的属性名（对应的时间比较、切点的分析时间、从切点起的值）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/time_cuts.py:120`](../../../src/chronaxis/execution/time_cuts.py#L120)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-__init__"></a>
### `ThresholdCuts.__init__`

按比较符定出切点。

```python
ThresholdCuts.__init__(comparison: TimeComparison, threshold_ns: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|位置或关键字。时间比较（time或elapsed）；threshold_ns (int): 常量换算成的分析时间纳秒。|
|`threshold_ns`|int|是|无|位置或关键字。threshold_ns (int): 常量换算成的分析时间纳秒。|

#### 返回说明

None。

#### 异常说明

无。做法: >=与<的切点就是常量；>与<=在整数纳秒上从常量之后1纳秒起变化。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:132`](../../../src/chronaxis/execution/time_cuts.py#L132)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-value_at"></a>
### `ThresholdCuts.value_at`

某一分析时刻的值。

```python
ThresholdCuts.value_at(time_ns: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/time_cuts.py:143`](../../../src/chronaxis/execution/time_cuts.py#L143)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-next_cut"></a>
### `ThresholdCuts.next_cut`

晚于某一时刻的下一个切点。

```python
ThresholdCuts.next_cut(after_ns: int) -> 'tuple[int, bool] | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`after_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）。|

#### 返回说明

(切点纳秒, 从它起的值)，没有时为None。

#### 异常说明

无。

返回类型：tuple[int, bool] &#124; None。

源码：[`src/chronaxis/execution/time_cuts.py:147`](../../../src/chronaxis/execution/time_cuts.py#L147)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-cuts"></a>
### `ThresholdCuts.cuts`

[start_ns, end_ns)里的切点。

```python
ThresholdCuts.cuts(start_ns: int, end_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。起点（含）；end_ns (int): 终点（不含）。|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 终点（不含）。|

#### 返回说明

((纳秒, 值), ...)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:151`](../../../src/chronaxis/execution/time_cuts.py#L151)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-values_at"></a>
### `ThresholdCuts.values_at`

一列分析时刻上的值，逐行等于value_at（按列路径用）。

```python
ThresholdCuts.values_at(times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。int64分析时间纳秒数组。|

#### 返回说明

同长的bool数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:155`](../../../src/chronaxis/execution/time_cuts.py#L155)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ThresholdCuts-cut_times"></a>
### `ThresholdCuts.cut_times`

晚于low_ns的切点时刻（按列路径找候选用）：只有一个切点，晚于low_ns时就是它。

```python
ThresholdCuts.cut_times(low_ns: int, high_ns: int, extra: int) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）；high_ns (int): 区间终点（含），这里不用；extra (int): 终点之后还要的切点数，这里不用。|
|`high_ns`|int|是|无|位置或关键字。high_ns (int): 区间终点（含），这里不用|
|`extra`|int|是|无|位置或关键字。extra (int): 终点之后还要的切点数，这里不用。|

#### 返回说明

[纳秒]或[]。

#### 异常说明

无。超出int64的切点永远到不了，不列出。

返回类型：list。

源码：[`src/chronaxis/execution/time_cuts.py:163`](../../../src/chronaxis/execution/time_cuts.py#L163)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_RecordMap"></a>
## `_RecordMap`

记录的当地时间与分析时间的换算（time_of_day用）；多个文件时按“记录开始不晚于这个时刻的最后一个文件”。

不变量: entries按来源声明的次序，每项为(该文件第一条报文的当地记录时间, 分析时间减当地记录时间)。

```python
_RecordMap(entries: tuple) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('entries',)|限定实例内部可保存的属性名（每个文件第一条报文的当地记录时间与分析时间之差的换算表）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/time_cuts.py:172`](../../../src/chronaxis/execution/time_cuts.py#L172)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_RecordMap-__init__"></a>
### `_RecordMap.__init__`

保存换算表。

```python
_RecordMap.__init__(entries: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`entries`|tuple|是|无|位置或关键字。见类说明。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:182`](../../../src/chronaxis/execution/time_cuts.py#L182)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_RecordMap-to_analysis"></a>
### `_RecordMap.to_analysis`

当地记录时间换成分析时间，与--range的日期时间端点相同（记录开始不晚于它的最后一个文件）。

```python
_RecordMap.to_analysis(record_ns: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record_ns`|int|是|无|位置或关键字。当地记录时间纳秒。|

#### 返回说明

分析时间纳秒。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/execution/time_cuts.py:186`](../../../src/chronaxis/execution/time_cuts.py#L186)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_RecordMap-to_record"></a>
### `_RecordMap.to_record`

分析时间换回当地记录时间（取分析开始不晚于它的最后一个文件），只用来估计在哪一天。

```python
_RecordMap.to_record(analysis_ns: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`analysis_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

当地记录时间纳秒。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/execution/time_cuts.py:197`](../../../src/chronaxis/execution/time_cuts.py#L197)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_RecordMap-to_record_array"></a>
### `_RecordMap.to_record_array`

to_record的整列版本，逐行相同。

```python
_RecordMap.to_record_array(times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。int64分析时间纳秒数组。|

#### 返回说明

int64当地记录时间数组。

#### 异常说明

无。

做法（TIME-COND-01/D1）: 与to_record一样按声明次序逐个文件覆盖；一批时刻通常只落在一两个文件里，文件的分析开始不晚于这批最早时刻时整批都取它（换成标量），晚于这批最晚时刻时整批都不取（跳过），只有落在这批中间的文件才逐行选，结果与逐行调用to_record相同。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:208`](../../../src/chronaxis/execution/time_cuts.py#L208)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts"></a>
## `DailyCuts`

time_of_day的一个比较：每天在当地记录时刻[a, b)为真，按需逐天生成切点。

不变量: 0 <= a <= b <= 一天；a == b时永远为假，a == 0且b == 一天时永远为真，这两种情况没有切点（constant记下值）。
每一天d有两个切点：d天零点起a处由假变真，b处由真变假（b为一天时就是次日零点）。

```python
DailyCuts(comparison: TimeComparison, mapping: _RecordMap) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('comparison', 'mapping', 'start', 'end', 'constant', 'day_cuts', 'windows')|限定实例内部可保存的属性名（对应的时间比较、记录时间的换算、每天为真的起点与终点、永远为真或为假时的值，以及按天缓存的切点）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/time_cuts.py:229`](../../../src/chronaxis/execution/time_cuts.py#L229)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-__init__"></a>
### `DailyCuts.__init__`

按比较符定出每天为真的一段。

```python
DailyCuts.__init__(comparison: TimeComparison, mapping: _RecordMap) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|位置或关键字。time_of_day的比较；mapping (_RecordMap): 记录时间与分析时间的换算。|
|`mapping`|[_RecordMap](chronaxis.execution.time_cuts.md#api-_RecordMap)|是|无|位置或关键字。mapping (_RecordMap): 记录时间与分析时间的换算。|

#### 返回说明

None。

#### 异常说明

无。做法: >= C为[C, 一天)，> C为[C+1ns, 一天)，< C为[0, C)，<= C为[0, C+1ns)。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:246`](../../../src/chronaxis/execution/time_cuts.py#L246)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-_window"></a>
### `DailyCuts._window`

values_at用的某一天附近的切点：该天前两天到后一天，按时间排好序，整理成数组并缓存。

```python
DailyCuts._window(day: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`day`|int|是|无|位置或关键字。当地记录日期的天序号。|

#### 返回说明

(切点时刻int64数组, 从各切点起的值bool数组)。

#### 异常说明

无。说明: 每批时刻只涉及少数几天，同一天在会话里会被反复查；切点只由天序号与换算表决定，算一次即可（TIME-COND-01/D1）。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:260`](../../../src/chronaxis/execution/time_cuts.py#L260)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-_day"></a>
### `DailyCuts._day`

第day天（当地记录日期，自1970-01-01数起）的两个切点。

```python
DailyCuts._day(day: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`day`|int|是|无|位置或关键字。天序号。|

#### 返回说明

((纳秒, True), (纳秒, False))。

#### 异常说明

无。

说明: 同一天会被各批反复问到，结果只由天序号与换算表决定，算过的按天缓存（TIME-COND-01/D1）。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:274`](../../../src/chronaxis/execution/time_cuts.py#L274)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-_around"></a>
### `DailyCuts._around`

某一时刻所在天前后几天的切点。

```python
DailyCuts._around(time_ns: int, before: int, after: int) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒；before (int): 往前看几天；after (int): 往后看几天。|
|`before`|int|是|无|位置或关键字。before (int): 往前看几天|
|`after`|int|是|无|位置或关键字。after (int): 往后看几天。|

#### 返回说明

[(纳秒, 值), ...]，按时间排好序。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/execution/time_cuts.py:285`](../../../src/chronaxis/execution/time_cuts.py#L285)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-value_at"></a>
### `DailyCuts.value_at`

某一分析时刻的值：不晚于它的最后一个切点给出的值。

```python
DailyCuts.value_at(time_ns: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/time_cuts.py:294`](../../../src/chronaxis/execution/time_cuts.py#L294)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-next_cut"></a>
### `DailyCuts.next_cut`

晚于某一时刻的下一个切点，只看它前后几天。

```python
DailyCuts.next_cut(after_ns: int) -> 'tuple[int, bool] | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`after_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）。|

#### 返回说明

(切点纳秒, 从它起的值)；永远为真或为假时为None。

#### 异常说明

无。

返回类型：tuple[int, bool] &#124; None。

源码：[`src/chronaxis/execution/time_cuts.py:301`](../../../src/chronaxis/execution/time_cuts.py#L301)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-cuts"></a>
### `DailyCuts.cuts`

[start_ns, end_ns)里的切点，只生成这段时间涉及的几天。

```python
DailyCuts.cuts(start_ns: int, end_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。起点（含）；end_ns (int): 终点（不含）。|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 终点（不含）。|

#### 返回说明

((纳秒, 值), ...)，按时间排好序。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:310`](../../../src/chronaxis/execution/time_cuts.py#L310)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-values_at"></a>
### `DailyCuts.values_at`

一列分析时刻上的值，逐行等于value_at（按列路径用）。

```python
DailyCuts.values_at(times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。int64分析时间纳秒数组。|

#### 返回说明

同长的bool数组。

#### 异常说明

无。做法: 与value_at相同——每行先估出所在的当地记录日期，取那天前两天到后一天的切点，看不晚于该时刻的最后一个；一批时刻只跨少数几天，按天分组整列查找。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:321`](../../../src/chronaxis/execution/time_cuts.py#L321)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DailyCuts-cut_times"></a>
### `DailyCuts.cut_times`

晚于low_ns的切点时刻：到high_ns所在的那天为止的全部，再加high_ns之后至少extra个（按列路径找候选用）。

```python
DailyCuts.cut_times(low_ns: int, high_ns: int, extra: int) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）；high_ns (int): 区间终点（含）；extra (int): 终点之后至少还要的切点数。|
|`high_ns`|int|是|无|位置或关键字。high_ns (int): 区间终点（含）|
|`extra`|int|是|无|位置或关键字。extra (int): 终点之后至少还要的切点数。|

#### 返回说明

升序的纳秒list；永远为真或为假时为空list。

#### 异常说明

无。只生成这几天，不展开整个会话。

返回类型：list。

源码：[`src/chronaxis/execution/time_cuts.py:346`](../../../src/chronaxis/execution/time_cuts.py#L346)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TimeCut"></a>
## `TimeCut`

一个切点：分析时刻、哪个比较、从这一刻起的值（True为由假变真，False为由真变假）。

```python
class TimeCut
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|切点的分析时间（纳秒）。|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|在这一刻变化的时间比较。|
|`value`|bool|是|无|从这一刻起该比较的值。|

源码：[`src/chronaxis/execution/time_cuts.py:361`](../../../src/chronaxis/execution/time_cuts.py#L361)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts"></a>
## `RuleTimeCuts`

一条规则全部时间比较的切点；相同写法的比较共用一个切点对象。

不变量: by_comparison的键是规则里出现过的每个TimeComparison，次序为第一次出现的次序。

```python
RuleTimeCuts(by_comparison: dict) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('by_comparison',)|限定实例内部可保存的属性名（一条规则里每个时间比较对应的切点对象）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/time_cuts.py:369`](../../../src/chronaxis/execution/time_cuts.py#L369)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-__init__"></a>
### `RuleTimeCuts.__init__`

保存各比较的切点。

```python
RuleTimeCuts.__init__(by_comparison: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`by_comparison`|dict|是|无|位置或关键字。见类说明。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:379`](../../../src/chronaxis/execution/time_cuts.py#L379)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-value_at"></a>
### `RuleTimeCuts.value_at`

某个比较在某一时刻的值。

```python
RuleTimeCuts.value_at(comparison: TimeComparison, time_ns: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|位置或关键字。规则里的比较；time_ns (int): 分析时间纳秒。|
|`time_ns`|int|是|无|位置或关键字。time_ns (int): 分析时间纳秒。|

#### 返回说明

bool。

#### 异常说明

KeyError为比较不属于这条规则。

返回类型：bool。

源码：[`src/chronaxis/execution/time_cuts.py:383`](../../../src/chronaxis/execution/time_cuts.py#L383)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-next_cut"></a>
### `RuleTimeCuts.next_cut`

晚于某一时刻、规则里任一比较的下一个切点。

```python
RuleTimeCuts.next_cut(after_ns: int) -> 'int | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`after_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）。|

#### 返回说明

纳秒，没有时为None。

#### 异常说明

无。

返回类型：int &#124; None。

源码：[`src/chronaxis/execution/time_cuts.py:388`](../../../src/chronaxis/execution/time_cuts.py#L388)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-values_at"></a>
### `RuleTimeCuts.values_at`

某个比较在一列分析时刻上的值（按列路径用），逐行等于value_at。

```python
RuleTimeCuts.values_at(comparison: TimeComparison, times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|位置或关键字。规则里的比较；times (np.ndarray): int64分析时间纳秒数组。|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): int64分析时间纳秒数组。|

#### 返回说明

bool数组。

#### 异常说明

KeyError为比较不属于这条规则。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:393`](../../../src/chronaxis/execution/time_cuts.py#L393)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-changes_at"></a>
### `RuleTimeCuts.changes_at`

一列分析时刻上，是否有比较恰在该时刻变值（time_change_at的整列版本）。

```python
RuleTimeCuts.changes_at(times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。int64分析时间纳秒数组。|

#### 返回说明

bool数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:401`](../../../src/chronaxis/execution/time_cuts.py#L401)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-cut_times"></a>
### `RuleTimeCuts.cut_times`

全部比较晚于low_ns的切点时刻，去重排好：到high_ns为止的全部，再加之后至少extra个。

```python
RuleTimeCuts.cut_times(low_ns: int, high_ns: int, extra: int) -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low_ns`|int|是|无|位置或关键字。分析时间纳秒（不含）；high_ns (int): 区间终点（含）；extra (int): 终点之后至少还要的切点数。|
|`high_ns`|int|是|无|位置或关键字。high_ns (int): 区间终点（含）|
|`extra`|int|是|无|位置或关键字。extra (int): 终点之后至少还要的切点数。|

#### 返回说明

升序、去重的int64数组。

#### 异常说明

无。用途: 按列路径给每一行找“它之后的前extra个切点”，与逐组路径一个个调用next_cut得到的相同。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/time_cuts.py:411`](../../../src/chronaxis/execution/time_cuts.py#L411)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RuleTimeCuts-cuts"></a>
### `RuleTimeCuts.cuts`

[start_ns, end_ns)里全部比较的切点，按时间排好序（同一时刻按比较第一次出现的次序）。

```python
RuleTimeCuts.cuts(start_ns: int, end_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。起点（含）；end_ns (int): 终点（不含）。|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 终点（不含）。|

#### 返回说明

TimeCut元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/time_cuts.py:423`](../../../src/chronaxis/execution/time_cuts.py#L423)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-rule_time_cuts"></a>
## `rule_time_cuts`

换算一条规则的全部时间比较。

```python
rule_time_cuts(comparisons: tuple, clock: SourceClock, where: str) -> RuleTimeCuts
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparisons`|tuple|是|无|位置或关键字。规则的TimeComparison（RulePlan.time_comparisons）；clock (SourceClock): 规则time_source的记录时间；|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。clock (SourceClock): 规则time_source的记录时间|
|`where`|str|是|无|位置或关键字。报错位置，例如'$.rules[0]'。|

### 返回说明

RuleTimeCuts。

### 异常说明

PlanValidationError为常量与文件不符（来源没有日期、文件没有报文、文件不在输入里等，与--range相同的报错），或相对时间的信号表、内存来源比较time、time_of_day；绝对时间的这种来源常量没有时区、来源也没写time.timezone，或time_of_day遇到没写或不是固定偏移的time.timezone（这几种配置检查时已报错）。

返回类型：[RuleTimeCuts](chronaxis.execution.time_cuts.md#api-RuleTimeCuts)。

源码：[`src/chronaxis/execution/time_cuts.py:434`](../../../src/chronaxis/execution/time_cuts.py#L434)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-comparison_cuts"></a>
## `comparison_cuts`

换算一个时间比较。

```python
comparison_cuts(comparison: TimeComparison, clock: SourceClock, where: str) -> 'ThresholdCuts | DailyCuts'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|[TimeComparison](chronaxis.core.time_conditions.md#api-TimeComparison)|是|无|位置或关键字。时间比较；clock (SourceClock): 来源的记录时间；where (str): 报错位置。|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。clock (SourceClock): 来源的记录时间|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

time与elapsed为ThresholdCuts，time_of_day为DailyCuts。

### 异常说明

PlanValidationError同rule_time_cuts。

返回类型：[ThresholdCuts](chronaxis.execution.time_cuts.md#api-ThresholdCuts) &#124; [DailyCuts](chronaxis.execution.time_cuts.md#api-DailyCuts)。

源码：[`src/chronaxis/execution/time_cuts.py:451`](../../../src/chronaxis/execution/time_cuts.py#L451)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-elapsed_zero"></a>
## `elapsed_zero`

elapsed的零点（分析时间纳秒）。

```python
elapsed_zero(clock: SourceClock, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。来源的记录时间；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

ASC、BLF为各文件“报文自带秒数为0”的时刻（日期行、文件头；没有日期行的ASC为文件开头）里最早的；原始报文CSV为各文件第一条报文里最早的；信号表与内存来源为第一条记录。

### 异常说明

PlanValidationError为来源的文件都没有报文。

返回类型：int。

源码：[`src/chronaxis/execution/time_cuts.py:475`](../../../src/chronaxis/execution/time_cuts.py#L475)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_require_dates"></a>
## `_require_dates`

ASC、BLF来源要比较日期时间或时刻时，每个有报文的文件都须记有日期（ASC日期行、BLF文件头）。

```python
_require_dates(clock: SourceClock, kind: str, where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。来源的记录时间；kind (str): 'time'或'time_of_day'（报错用）；where (str): 报错位置。|
|`kind`|str|是|无|位置或关键字。kind (str): 'time'或'time_of_day'（报错用）|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为没有文件有报文，或有的文件没有日期。原始报文CSV不在这里核对。

返回类型：None。

源码：[`src/chronaxis/execution/time_cuts.py:496`](../../../src/chronaxis/execution/time_cuts.py#L496)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_record_map"></a>
## `_record_map`

建立time_of_day用的当地记录时间换算。

```python
_record_map(clock: SourceClock, where: str) -> _RecordMap
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。来源的记录时间（有文件）；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

_RecordMap。

### 异常说明

PlanValidationError为来源没有日期（ASC没有日期行）、文件都没有报文、原始报文CSV是数字时间戳或ISO时间列没有时区。

返回类型：[_RecordMap](chronaxis.execution.time_cuts.md#api-_RecordMap)。

源码：[`src/chronaxis/execution/time_cuts.py:514`](../../../src/chronaxis/execution/time_cuts.py#L514)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_utc_time"></a>
## `_utc_time`

绝对时间的信号表、内存来源：带日期的日期时间常量换成UTC纳秒（还没加time.offset）。

```python
_utc_time(text: str, clock: SourceClock, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。常量，例如2026-07-03 15:59:13+08:00或2026-07-03 3:59:13 pm；clock (SourceClock): 来源的记录时间（utc为True）；|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。clock (SourceClock): 来源的记录时间（utc为True）|
|`where`|str|是|无|位置或关键字。报错位置。|

### 返回说明

UTC纳秒。

### 异常说明

PlanValidationError为不是带日期的日期时间，或常量没有时区而来源也没写time.timezone（配置检查时已核对过）。做法: 常量写了时区以常量为准；没写按来源的time.timezone——固定时区直接减偏移，地区名按该地当天的偏移（与读取不带时区的ISO时间相同，用datetime与tzinfo计算）。

返回类型：int。

源码：[`src/chronaxis/execution/time_cuts.py:540`](../../../src/chronaxis/execution/time_cuts.py#L540)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_utc_day_map"></a>
## `_utc_day_map`

绝对时间的信号表、内存来源：time_of_day用的当地时间换算（当地时间＝UTC＋时区，分析时间＝UTC＋offset）。

```python
_utc_day_map(clock: SourceClock, where: str) -> _RecordMap
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|[SourceClock](chronaxis.execution.time_cuts.md#api-SourceClock)|是|无|位置或关键字。来源的记录时间（utc为True）；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

只有一项的_RecordMap（全程同一个差值）。

### 异常说明

PlanValidationError为来源没写time.timezone，或写的是地区名（偏移随季节变化，配置检查时已核对过）。

返回类型：[_RecordMap](chronaxis.execution.time_cuts.md#api-_RecordMap)。

源码：[`src/chronaxis/execution/time_cuts.py:569`](../../../src/chronaxis/execution/time_cuts.py#L569)（行号对应 Chronaxis 0.6.0 源码）。

## 内部匿名回调


<a id="lambda-431"></a>
### 第431行匿名函数

```python
lambda cut: (cut.time_ns, order[cut.comparison])
```

|参数|含义|返回/异常|
|---|---|---|
|`cut`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
