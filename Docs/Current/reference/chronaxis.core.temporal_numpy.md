# `chronaxis.core.temporal_numpy`

按列查找连续TRUE区间和真实边沿，再将匹配结果构造成事件。

输入为完整条件时间组；每批构造成int64时间、内部状态码和uint16诊断列。
布尔掩码找出TRUE区间起止和边沿，整数数组计算持续时长与确认时间。
Python循环负责输入装箱及按活动或匹配点生成Event，不逐点调用参考状态机。
持续候选及边沿前态跨批保留，空批不重置，只在真实会话终点收尾。
默认累计全部事件；主动drain_events仅转交当前输出，finish随后返回剩余未取走事件。
本模块依赖NumPy和核心模型，与参考检测共享协议检查及事件身份，检测算法
独立；不读取来源、不修改输入、不持有全局规则状态。
调用方已经按列算出条件点时，可用TickColumns经push_columns直接交来（PERF-COL-01阶段C）；
push先把ConditionTick装成同样的列，两个入口之后走同一段检测代码，结果相同。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)、[ConditionTimeline](chronaxis.core.temporal.md#api-ConditionTimeline)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[Truth](chronaxis.core.types.md#api-Truth)

## 对象导航

|对象|用途|
|---|---|
|[`TickColumns`](#api-TickColumns)|一批条件点的按列表示：各数组等长，第i行对应一个ConditionTick的同名字段。|
|[`TickColumns.__init__`](#api-TickColumns-__init__)|记下十个等长数组并算出合并诊断。|
|[`TickColumns.from_ticks`](#api-TickColumns-from_ticks)|把已校验的ConditionTick逐项装成列。|
|[`TickColumns.__len__`](#api-TickColumns-__len__)|条件点个数。|
|[`TickColumns.to_ticks`](#api-TickColumns-to_ticks)|把[start, stop)行还原成ConditionTick，供逐点推进的参考检测器使用。|
|[`TickColumns.require`](#api-TickColumns-require)|检查各列的类型、长度和ConditionTick、require_batch对逐点输入的同一套约定。|
|[`NumpyTemporalDetector`](#api-NumpyTemporalDetector)|保存一个规则在一个会话内的开放TRUE区间和边沿前态。|
|[`NumpyTemporalDetector.__init__`](#api-NumpyTemporalDetector-__init__)|校验规则范围并创建全新run/边沿生命周期。|
|[`NumpyTemporalDetector.next_deadline_ns`](#api-NumpyTemporalDetector-next_deadline_ns)|提供当前开放run的精确未确认deadline。|
|[`NumpyTemporalDetector._duration`](#api-NumpyTemporalDetector-_duration)|按布尔掩码寻找TRUE区间并计算门槛，只在活动边界构造事件。|
|[`NumpyTemporalDetector._edges`](#api-NumpyTemporalDetector-_edges)|比较前一连续状态与当前真实点状态，输出已知上升沿或下降沿。|
|[`NumpyTemporalDetector.push`](#api-NumpyTemporalDetector-push)|验证组序后批量检测，空批不改任何跨批状态。|
|[`NumpyTemporalDetector.push_columns`](#api-NumpyTemporalDetector-push_columns)|接收调用方已按列算好的条件点，检测结果与把同样的点装成ConditionTick交给push相同。|
|[`NumpyTemporalDetector._advance`](#api-NumpyTemporalDetector-_advance)|对一批已校验的条件点列执行检测并更新跨批状态；push与push_columns共用。|
|[`NumpyTemporalDetector.drain_events`](#api-NumpyTemporalDetector-drain_events)|转交当前未取走的最终事件，保留所有批量run和边沿业务状态。|
|[`NumpyTemporalDetector.finish`](#api-NumpyTemporalDetector-finish)|处理过观测结束标记后结束检测，返回此前尚未取走的事件。|
|[`detect_numpy`](#api-detect_numpy)|真实逐批NumPy检测完整条件轴，跨batch保存run/边沿。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .temporal import ConditionTick, ConditionTimeline, make_event
from .temporal_reference import require_batch, require_detector
from .types import QualityFlag as Q, Truth, _QUALITY_BY_MASK
```

</details>

<a id="api-TickColumns"></a>
## `TickColumns`

一批条件点的按列表示：各数组等长，第i行对应一个ConditionTick的同名字段。

状态码0、1、2分别表示TRUE、FALSE、UNKNOWN；原因位是QualityFlag的整数值。对象只持有数组引用，
不复制、不修改；内容是否自洽由require在交给检测器之前检查。

```python
TickColumns(times, states, quality, points, point_quality, diagnostic, actual, observation_end, terminal, actual_unknown)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('times', 'states', 'quality', 'points', 'point_quality', 'diagnostic', 'actual', 'observation_end', 'terminal', 'actual_unknown', 'combined')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/core/temporal_numpy.py:28`](../../../src/chronaxis/core/temporal_numpy.py#L28)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TickColumns-__init__"></a>
### `TickColumns.__init__`

记下十个等长数组并算出合并诊断。

```python
TickColumns.__init__(times, states, quality, points, point_quality, diagnostic, actual, observation_end, terminal, actual_unknown)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|numpy.ndarray|是|无|位置或关键字。各条件点的时间，int64纳秒；全部数组等长，记作N行。|
|`states`|numpy.ndarray|是|无|位置或关键字。各点右侧的连续状态码，int8：0为TRUE、1为FALSE、2为UNKNOWN。|
|`quality`|numpy.ndarray|是|无|位置或关键字。连续状态为未知时的原因位，uint16，是QualityFlag的整数值。|
|`points`|numpy.ndarray|是|无|位置或关键字。各点当前时刻的点状态码，int8，取值含义与states相同。|
|`point_quality`|numpy.ndarray|是|无|位置或关键字。点状态为未知时的原因位，uint16。|
|`diagnostic`|numpy.ndarray|是|无|位置或关键字。全部依赖与边界的原因位，uint16，写进事件诊断。|
|`actual`|numpy.ndarray|是|无|位置或关键字。该时刻是否确有依赖更新，bool。|
|`observation_end`|numpy.ndarray|是|无|位置或关键字。该时刻是否为依赖来源的观测结束，bool。|
|`terminal`|numpy.ndarray|是|无|位置或关键字。该点是否为会话终点，bool。|
|`actual_unknown`|numpy.ndarray|是|无|位置或关键字。点状态未知是否由真实更新造成，bool。|

#### 返回说明

None。

#### 异常说明

无；结构检查在require中进行。

源码：[`src/chronaxis/core/temporal_numpy.py:38`](../../../src/chronaxis/core/temporal_numpy.py#L38)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TickColumns-from_ticks"></a>
### `TickColumns.from_ticks`

把已校验的ConditionTick逐项装成列。

```python
TickColumns.from_ticks(ticks)
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ticks`|tuple[[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick), ...]|是|无|位置或关键字。已校验的非空条件点元组，逐项装成列。|

#### 返回说明

TickColumns。

#### 异常说明

分配错误。

源码：[`src/chronaxis/core/temporal_numpy.py:55`](../../../src/chronaxis/core/temporal_numpy.py#L55)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TickColumns-__len__"></a>
### `TickColumns.__len__`

条件点个数。

```python
TickColumns.__len__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/core/temporal_numpy.py:68`](../../../src/chronaxis/core/temporal_numpy.py#L68)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TickColumns-to_ticks"></a>
### `TickColumns.to_ticks`

把[start, stop)行还原成ConditionTick，供逐点推进的参考检测器使用。

```python
TickColumns.to_ticks(start=0, stop=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|int|否|0|位置或关键字。起始行下标（含）。|
|`stop`|int &#124; None|否|None|位置或关键字。结束行下标（不含）；None表示到末尾。|

#### 返回说明

tuple[ConditionTick, ...]；每个对象照常经过ConditionTick自身的构造检查。

#### 异常说明

列内容不合ConditionTick约定时的TypeError或ValueError；原因位超出已知组合时IndexError。

源码：[`src/chronaxis/core/temporal_numpy.py:72`](../../../src/chronaxis/core/temporal_numpy.py#L72)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TickColumns-require"></a>
### `TickColumns.require`

检查各列的类型、长度和ConditionTick、require_batch对逐点输入的同一套约定。

```python
TickColumns.require(start_ns, end_ns, previous_time_ns, ended)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。检测域的起点，纳秒。|
|`end_ns`|int|是|无|位置或关键字。检测域的终点，纳秒。|
|`previous_time_ns`|int &#124; None|是|无|位置或关键字。已消费的上一个条件点的时间；还没有时为None。|
|`ended`|bool|是|无|位置或关键字。此前是否已经见到会话终点；已见终点后不能再输入。|

#### 返回说明

None。

#### 异常说明

TypeError为列的类型或形状不符；ValueError为状态与原因矛盾、时间重复回退、超出检测域、终点标志与域终点不符或终点之后继续输入。

源码：[`src/chronaxis/core/temporal_numpy.py:89`](../../../src/chronaxis/core/temporal_numpy.py#L89)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector"></a>
## `NumpyTemporalDetector`

保存一个规则在一个会话内的开放TRUE区间和边沿前态。

开放区间的起点、确认时间和诊断跨批保存；内部状态码0、1、2分别表示TRUE、
FALSE和UNKNOWN，只用于数组存储。会话跨度先经过检查，数组时间减法据此
保证范围安全。事件及生命周期属于当前实例，finish后不能继续输入。
start_only边沿候选由数组掩码定位，仅候选索引上的固定窗口抑制保留状态循环；
blocked_until_ns跨批保存，到期不制造边沿，被抑制候选不排队。
drain_events只清空输出，不重置run/前态/抑制或EOF状态；未使用时finish行为不变。

```python
NumpyTemporalDetector(rule, start_ns, end_ns, source_refs=(), *, record_clock=False)
```


源码：[`src/chronaxis/core/temporal_numpy.py:124`](../../../src/chronaxis/core/temporal_numpy.py#L124)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-__init__"></a>
### `NumpyTemporalDetector.__init__`

校验规则范围并创建全新run/边沿生命周期。

```python
NumpyTemporalDetector.__init__(rule, start_ns, end_ns, source_refs=(), *, record_clock=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|TemporalRule|是|无|位置或关键字。rule、ns域和当前source_refs。|
|`start_ns`|int|是|无|位置或关键字。本次检测请求区间的开始，整数纳秒。|
|`end_ns`|int|是|无|位置或关键字。本次检测请求区间的结束，整数纳秒；连续时间不包含此端点。|
|`source_refs`|tuple[SourceRef, ...]|否|()|位置或关键字。本次事件依赖的原始数据位置。空元组表示没有附加来源定位，不影响事件的开始和结束时间。|
|`record_clock`|bool|否|False|仅关键字。True按实际记录带来的累计步进处理时限；False沿日志真实时间推进，不另存完整计算时间轴。|

#### 返回说明

None，没有共享参考实例或全局缓存。

#### 异常说明

规则/范围/来源结构错误传播。

源码：[`src/chronaxis/core/temporal_numpy.py:135`](../../../src/chronaxis/core/temporal_numpy.py#L135)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-next_deadline_ns"></a>
### `NumpyTemporalDetector.next_deadline_ns`

提供当前开放run的精确未确认deadline。

```python
NumpyTemporalDetector.next_deadline_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无；读取当前候选/规则及域。

#### 返回说明

合法ns或None，域外deadline不wrap。

#### 异常说明

无主动异常。

源码：[`src/chronaxis/core/temporal_numpy.py:161`](../../../src/chronaxis/core/temporal_numpy.py#L161)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-_duration"></a>
### `NumpyTemporalDetector._duration`

按布尔掩码寻找TRUE区间并计算门槛，只在活动边界构造事件。

```python
NumpyTemporalDetector._duration(columns, advances=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[TickColumns](chronaxis.core.temporal_numpy.md#api-TickColumns)|是|无|位置或关键字。已校验的完整时间组，N行；用到times、states、combined，以及活动结束那一行的更新、终点与原因各列。|
|`advances`|tuple[int, ...] &#124; None|否|None|位置或关键字。与本批完整时间组等长的非负计时增量；固定/DBC模式首组为0，实际时间模式必须为None。|

#### 返回说明

None: 更新本实例未结束区间、确认时间和最终事件，保留跨批状态。

#### 异常说明

TypeError、ValueError或OverflowError: 事件模型检查失败。

MemoryError: 数组分配失败；不会丢弃输入继续计算。

#### 边界说明

会话终点不创建新区间；达到门槛的已结束区间输出事件，未结束区间只保存状态。输入会话跨度已证明可表示，数组时长及域内确认时间安全。

源码：[`src/chronaxis/core/temporal_numpy.py:177`](../../../src/chronaxis/core/temporal_numpy.py#L177)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-_edges"></a>
### `NumpyTemporalDetector._edges`

比较前一连续状态与当前真实点状态，输出已知上升沿或下降沿。

```python
NumpyTemporalDetector._edges(columns, advances=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[TickColumns](chronaxis.core.temporal_numpy.md#api-TickColumns)|是|无|位置或关键字。完整时间组，N行；用到times、states、points、actual和匹配行的diagnostic。|
|`advances`|tuple[int, ...] &#124; None|否|None|位置或关键字。与本批完整时间组等长的非负计时增量；固定/DBC模式首组为0，实际时间模式必须为None。|

#### 返回说明

None: 只遍历匹配索引构造点事件；start_only候选执行依赖前次接受触发的抑制状态循环，实际边沿定位已数组化，不逐样本推进参考状态机。

#### 异常说明

TypeError、ValueError或OverflowError: 事件模型检查失败。

MemoryError: 数组分配失败。

#### 边界说明

纯计时器及观测结束不产生边沿；UNKNOWN不能当作FALSE。emit_initial仅允许首次已知TRUE的实际更新产生初始化点。

源码：[`src/chronaxis/core/temporal_numpy.py:298`](../../../src/chronaxis/core/temporal_numpy.py#L298)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-push"></a>
### `NumpyTemporalDetector.push`

验证组序后批量检测，空批不改任何跨批状态。

```python
NumpyTemporalDetector.push(ticks, *, advances=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ticks`|tuple[[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick), ...]|是|无|位置或关键字。ticks完整ConditionTick tuple。|
|`advances`|tuple[int, ...] &#124; None|否|None|仅关键字。与本批完整时间组等长的非负计时增量；固定/DBC模式首组为0，实际时间模式必须为None。|

#### 返回说明

本批新最终Event tuple；开放run保留实例状态。

#### 异常说明

ValueError为finish后/回退/边界；布局模型错误传播。

本函数直接报告的具体错误：

- `ValueError`：`The detector has finished`

源码：[`src/chronaxis/core/temporal_numpy.py:357`](../../../src/chronaxis/core/temporal_numpy.py#L357)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-push_columns"></a>
### `NumpyTemporalDetector.push_columns`

接收调用方已按列算好的条件点，检测结果与把同样的点装成ConditionTick交给push相同。

```python
NumpyTemporalDetector.push_columns(columns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[TickColumns](chronaxis.core.temporal_numpy.md#api-TickColumns)|是|无|位置或关键字。调用方已按列算好的一批条件点；空批不改任何跨批状态。|

#### 返回说明

本批新最终Event tuple；开放run保留实例状态。

#### 异常说明

TypeError为列的类型不符或检测器按记录周期推进；ValueError为finish后、时间回退、边界或状态与原因矛盾；事件模型错误传播。

源码：[`src/chronaxis/core/temporal_numpy.py:379`](../../../src/chronaxis/core/temporal_numpy.py#L379)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-_advance"></a>
### `NumpyTemporalDetector._advance`

对一批已校验的条件点列执行检测并更新跨批状态；push与push_columns共用。

```python
NumpyTemporalDetector._advance(columns, advances)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[TickColumns](chronaxis.core.temporal_numpy.md#api-TickColumns)|是|无|位置或关键字。非空的已校验条件点列。|
|`advances`|tuple[int, ...] &#124; None|是|无|位置或关键字。各组的记录周期增量；按实际时间推进时为None。|

#### 返回说明

本批新最终Event tuple。

#### 异常说明

事件模型或分配错误。

源码：[`src/chronaxis/core/temporal_numpy.py:396`](../../../src/chronaxis/core/temporal_numpy.py#L396)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-drain_events"></a>
### `NumpyTemporalDetector.drain_events`

转交当前未取走的最终事件，保留所有批量run和边沿业务状态。

```python
NumpyTemporalDetector.drain_events()
```

参数：无显式参数。


#### 参数说明

无，读取本实例已经产生的events。

#### 返回说明

Event tuple，连续排空允许返回空tuple。

#### 异常说明

MemoryError为tuple构造失败；失败时输出列表保持原内容。

#### 副作用说明

成功只清空events，候选/确认/诊断/前态/抑制及生命周期均不变。

源码：[`src/chronaxis/core/temporal_numpy.py:420`](../../../src/chronaxis/core/temporal_numpy.py#L420)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-NumpyTemporalDetector-finish"></a>
### `NumpyTemporalDetector.finish`

处理过观测结束标记后结束检测，返回此前尚未取走的事件。

```python
NumpyTemporalDetector.finish()
```

参数：无显式参数。


#### 参数说明

无，不能补造EOF或触发额外扫描。

#### 返回说明

尚未drain的Event tuple；未使用drain时仍是全部事件，ID/边界/质量不变。

#### 异常说明

ValueError为缺terminal或重复finish。

本函数直接报告的具体错误：

- `ValueError`：`finish needs a real terminal and cannot be repeated`

源码：[`src/chronaxis/core/temporal_numpy.py:433`](../../../src/chronaxis/core/temporal_numpy.py#L433)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-detect_numpy"></a>
## `detect_numpy`

真实逐批NumPy检测完整条件轴，跨batch保存run/边沿。

```python
detect_numpy(rule, timeline: ConditionTimeline, *, batch_rows=65536)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|TemporalRule|是|无|位置或关键字。当前时序规则，指定持续条件、边沿或start_only的检测要求。|
|`timeline`|[ConditionTimeline](chronaxis.core.temporal.md#api-ConditionTimeline)|是|无|位置或关键字。完整条件时间轴，保留同一时刻原子更新、连续状态和终点证据。|
|`batch_rows`|int|否|65536|仅关键字。一次处理的完整时间组数量，必须是正整数；同一时间的更新不能拆到两个批次。|

### 返回说明

稳定Event tuple；不是把reference包在NumPy入口。

### 异常说明

TypeError/ValueError为配置/批大小/模型，检测错误传播。

本函数直接报告的具体错误：

- `TypeError`：`detect needs a timeline and a positive int batch_rows`

源码：[`src/chronaxis/core/temporal_numpy.py:450`](../../../src/chronaxis/core/temporal_numpy.py#L450)（行号对应 Chronaxis 0.6.0 源码）。
