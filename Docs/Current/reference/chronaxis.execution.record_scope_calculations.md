# `chronaxis.execution.record_scope_calculations`

只对明确的事件指标保存必要计算值，并按事件真实范围回读。

同表达式、条件和驱动共享一份紧凑历史；每次查询复用已验证的记录积分/统计核。
窗口尚未确定前只接事件，默认会话统计不创建这个所有者。
按列驱动（PERF-COL-01阶段C）时历史由调用方按列写入；事件范围回读时，声明支持按列入口的统计器
按块接收数组，其余统计器仍逐点接收，结果相同。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CalculationDefinition](chronaxis.core.calculations.md#api-CalculationDefinition)、[DriverExpression](chronaxis.execution.driver_expression.md#api-DriverExpression)、[Interval](chronaxis.core.models.md#api-Interval)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[RecordIntegral](chronaxis.execution.record_integral.md#api-RecordIntegral)、[RecordSelection](chronaxis.execution.record_selection.md#api-RecordSelection)、[RecordTimeCalculation](chronaxis.execution.record_time_calculation.md#api-RecordTimeCalculation)、[RecordValueHistory](chronaxis.execution.record_value_history.md#api-RecordValueHistory)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)

## 对象导航

|对象|用途|
|---|---|
|[`RecordScopeCalculations`](#api-RecordScopeCalculations)|拥有必要表达式历史、等待右端的查询及当前统计器；计划/状态为借用。|
|[`RecordScopeCalculations.__init__`](#api-RecordScopeCalculations-__init__)|建立已请求的有限表达式分组。|
|[`RecordScopeCalculations._new`](#api-RecordScopeCalculations-_new)|接住未返回的实际子owner。|
|[`RecordScopeCalculations._open`](#api-RecordScopeCalculations-_open)|拒绝已失败/关闭的执行。|
|[`RecordScopeCalculations.observe_group`](#api-RecordScopeCalculations-observe_group)|完整组已原子提交，更新各必要表达式一次。|
|[`RecordScopeCalculations.set_horizons`](#api-RecordScopeCalculations-set_horizons)|按列驱动重放逐组处理的写出次序时，设定各流此刻“已经到达”的最后驱动时刻。|
|[`RecordScopeCalculations._reach`](#api-RecordScopeCalculations-_reach)|一个流当前已到达的最后驱动时刻。|
|[`RecordScopeCalculations.flush_ready`](#api-RecordScopeCalculations-flush_ready)|按列驱动在一批历史写入之后调用：结算右端已有实际驱动点的等待事件，与observe_group末尾相同。|
|[`RecordScopeCalculations.observe_event`](#api-RecordScopeCalculations-observe_event)|仅保等待计算需要的父ID和真实端点，不复制事件全文。|
|[`RecordScopeCalculations.observe_segment`](#api-RecordScopeCalculations-observe_segment)|EOF后按实际片段范围计算，缺失扩展不伪装完整。|
|[`RecordScopeCalculations._calculate`](#api-RecordScopeCalculations-_calculate)|同范围、同表达式的相邻指标共读一次；预算余量不足时缩为单项。|
|[`RecordScopeCalculations._calculate_chunk`](#api-RecordScopeCalculations-_calculate_chunk)|建立有限计算器组并共享一次回读。|
|[`RecordScopeCalculations._estimated_selection`](#api-RecordScopeCalculations-_estimated_selection)|给部分父区间中的选中行标明估算。|
|[`RecordScopeCalculations._finish_observation_tail`](#api-RecordScopeCalculations-_finish_observation_tail)|用真实来源终点补查询尾段，既不补固定周期也不增加真实样本。|
|[`RecordScopeCalculations._flush`](#api-RecordScopeCalculations-_flush)|右侧实际驱动到达才结算；EOF直接按已有点计算，不补周期。|
|[`RecordScopeCalculations.finish`](#api-RecordScopeCalculations-finish)|来源全部完成后处理常量和剩余事件。|
|[`RecordScopeCalculations.closed`](#api-RecordScopeCalculations-closed)|返回关闭事实。|
|[`RecordScopeCalculations.close`](#api-RecordScopeCalculations-close)|按责任关闭子资源，失败时保槽供重试。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.moments import SAMPLE_MOMENTS
from ..core.quantiles import SAMPLE_QUANTILES
from functools import partial as bind_consumer
from ..core.types import QualityFlag as Q
from dataclasses import replace
from ..core.models import Interval
from ..core.calculations import CalculationDefinition
from ..results.errors import ResultClosedError
from ..results.spool import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .history import _metadata_bytes
from .driver_expression import DriverExpression
from .record_value_history import RecordValueHistory
from .record_integral import RecordIntegral
from .record_time_calculation import RecordTimeCalculation
from .record_selection import RecordSelection
```

</details>

<a id="api-RecordScopeCalculations"></a>
## `RecordScopeCalculations`

拥有必要表达式历史、等待右端的查询及当前统计器；计划/状态为借用。

```python
RecordScopeCalculations(plan, state, budget, path, steps, requests, ends, consumer, *, selection_consumer=None)
```


源码：[`src/chronaxis/execution/record_scope_calculations.py:26`](../../../src/chronaxis/execution/record_scope_calculations.py#L26)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-__init__"></a>
### `RecordScopeCalculations.__init__`

建立已请求的有限表达式分组。

```python
RecordScopeCalculations.__init__(plan, state, budget, path, steps, requests, ends, consumer, *, selection_consumer=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已完成静态解析的分析计划，包含来源、绑定、规则、指标、间隔选择和输出要求。|
|`state`|LatestSignalState|是|无|位置或关键字。当前会话各依赖信号的最新有效状态；过期按实际时间判断，不能跨独立任务继承。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次分析共享的资源用量记录；新对象先预约所需内存和磁盘额度，关闭时归还自己的内存费用。|
|`path`|str &#124; Path|是|无|位置或关键字。本次任务专用路径；只操作本次登记的资源，不能指向原始输入或历史项目目录。|
|`steps`|Mapping[str, int &#124; None]|是|无|位置或关键字。节点id到已解析周期的映射；None为实际间隔，正整数为固定或DBC纳秒周期。|
|`requests`|Sequence[CalculationPlan]|是|无|位置或关键字。本次范围内需要计算的指标请求，保持声明顺序并共享必要回读。|
|`ends`|Mapping[str, int]|是|无|位置或关键字。来源名到已知实际EOF纳秒时刻的映射，用于收尾和裁剪。|
|`consumer`|Callable[[CalculationPlan, str, RecordTimeResult], None]|是|无|位置或关键字。接收指标请求、父事件/片段ID和计算结果；同一范围多指标保持声明次序。|
|`selection_consumer`|Callable[[CalculationPlan, str &#124; None, SelectionRow], None] &#124; None|否|None|仅关键字。接收指标请求、父事件/片段ID及一条选择结果；没有select需求时为None。|

#### 返回说明

owner。

#### 异常说明

原构造错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:29`](../../../src/chronaxis/execution/record_scope_calculations.py#L29)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_new"></a>
### `RecordScopeCalculations._new`

接住未返回的实际子owner。

```python
RecordScopeCalculations._new(factory, recovery, *args, **kwargs)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`factory`|Callable|是|无|位置或关键字。要调用的资源构造器；失败时按recovery取回真实拥有者，不吞掉原始异常。|
|`recovery`|str|是|无|位置或关键字。构造异常上用于取回未返回资源拥有者的属性名，确保失败后仍能关闭和退款。|
|`args`|tuple|否|()|可变位置。传给factory的位置参数，保持原有参数顺序。|
|`kwargs`|dict|否|{}|可变关键字。传给factory的关键字参数，保持原有名称与值。|

#### 返回说明

owner。

#### 异常说明

原错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:74`](../../../src/chronaxis/execution/record_scope_calculations.py#L74)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_open"></a>
### `RecordScopeCalculations._open`

拒绝已失败/关闭的执行。

```python
RecordScopeCalculations._open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/record_scope_calculations.py:82`](../../../src/chronaxis/execution/record_scope_calculations.py#L82)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-observe_group"></a>
### `RecordScopeCalculations.observe_group`

完整组已原子提交，更新各必要表达式一次。

```python
RecordScopeCalculations.observe_group()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

求值/写入/预算原错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:87`](../../../src/chronaxis/execution/record_scope_calculations.py#L87)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-set_horizons"></a>
### `RecordScopeCalculations.set_horizons`

按列驱动重放逐组处理的写出次序时，设定各流此刻“已经到达”的最后驱动时刻。

```python
RecordScopeCalculations.set_horizons(horizons)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`horizons`|dict &#124; None|是|无|位置或关键字。{流键: 时间或None}，是各流此刻“已经到达”的最后驱动时刻，不在其中的流仍看历史实际内容；None表示恢复以历史实际内容为准。|

#### 返回说明

None。

#### 异常说明

设定（非None）时若已关闭或失败，ResultClosedError；恢复（None）不检查、不报错。按列驱动把一整批驱动点先写进历史，再按原次序交付事件。“右端已有驱动点才结算”这个条件，要按逐组处理到该事件交付那一刻历史里有哪些点来判断，而不是按整批写完之后的内容；计算本身只读到不早于事件结束的第一个驱动点，历史里多出来的后续点不影响结果。恢复发生在按列驱动一批的收尾里，那时可能正有事件指标自己的错误在向外传（它已把本对象标成失败）；恢复若再报“已关闭或失败”，就会盖住真正的原因，所以恢复只改回默认、不做检查。

源码：[`src/chronaxis/execution/record_scope_calculations.py:106`](../../../src/chronaxis/execution/record_scope_calculations.py#L106)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_reach"></a>
### `RecordScopeCalculations._reach`

一个流当前已到达的最后驱动时刻。

```python
RecordScopeCalculations._reach(key)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|Hashable|是|无|位置或关键字。流键。|

#### 返回说明

int或None（还没有驱动点）。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_scope_calculations.py:121`](../../../src/chronaxis/execution/record_scope_calculations.py#L121)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-flush_ready"></a>
### `RecordScopeCalculations.flush_ready`

按列驱动在一批历史写入之后调用：结算右端已有实际驱动点的等待事件，与observe_group末尾相同。

```python
RecordScopeCalculations.flush_ready()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原查询错误；失败后只能关闭。

源码：[`src/chronaxis/execution/record_scope_calculations.py:127`](../../../src/chronaxis/execution/record_scope_calculations.py#L127)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-observe_event"></a>
### `RecordScopeCalculations.observe_event`

仅保等待计算需要的父ID和真实端点，不复制事件全文。

```python
RecordScopeCalculations.observe_event(event)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`event`|Event|是|无|位置或关键字。本次规则产生的活动或点事件；保留实际开始、确认、结束和状态。|

#### 返回说明

None。

#### 异常说明

预算/计算原错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:135`](../../../src/chronaxis/execution/record_scope_calculations.py#L135)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-observe_segment"></a>
### `RecordScopeCalculations.observe_segment`

EOF后按实际片段范围计算，缺失扩展不伪装完整。

```python
RecordScopeCalculations.observe_segment(segment)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segment`|CompactSegment|是|无|位置或关键字。已确定的实际窗口片段，包含业务范围及父事件关联，供计算或导出使用。|

#### 返回说明

None。

#### 异常说明

原查询错；空片段只返回无观测值。

源码：[`src/chronaxis/execution/record_scope_calculations.py:151`](../../../src/chronaxis/execution/record_scope_calculations.py#L151)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_calculate"></a>
### `RecordScopeCalculations._calculate`

同范围、同表达式的相邻指标共读一次；预算余量不足时缩为单项。

```python
RecordScopeCalculations._calculate(requests, parent, start_ns, end_ns, *, partial=False, parent_coverage=None, estimated=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|Sequence[CalculationPlan]|是|无|位置或关键字。本次范围内需要计算的指标请求，保持声明顺序并共享必要回读。|
|`parent`|str &#124; None|是|无|位置或关键字。当前结果关联的事件或片段ID；会话级结果使用None。|
|`start_ns`|int|是|无|位置或关键字。本次查询或计算的实际开始时刻，单位纳秒。|
|`end_ns`|int|是|无|位置或关键字。本次查询或计算的实际结束时刻，单位纳秒；按具体函数保留必要右端点供半开范围计算。|
|`partial`|bool|否|False|仅关键字。父事件或窗口是否已经只有部分观测；该状态必须传到子指标，不能重新冒充完整。|
|`parent_coverage`|float &#124; None|否|None|仅关键字。父范围的有效覆盖信息；None表示没有单独给出，具体判定沿该指标的覆盖政策。|
|`estimated`|bool|否|False|仅关键字。父事件或片段是否已经依赖部分估值；只给实际归属该父范围的结果传递估算质量。|

#### 返回说明

None。

#### 异常说明

原查询、预算或输出错误。不缓存整个范围；每次借一行同时交给有限计算器，仍按声明顺序发布。

源码：[`src/chronaxis/execution/record_scope_calculations.py:166`](../../../src/chronaxis/execution/record_scope_calculations.py#L166)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_calculate_chunk"></a>
### `RecordScopeCalculations._calculate_chunk`

建立有限计算器组并共享一次回读。

```python
RecordScopeCalculations._calculate_chunk(key, requests, parent, start_ns, end_ns, partial, parent_coverage, estimated)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|tuple|是|无|位置或关键字。由表达式、条件及驱动组成的内部共享键；只有计算输入相同的指标才能共用一份历史。|
|`requests`|Sequence[CalculationPlan]|是|无|位置或关键字。本次范围内需要计算的指标请求，保持声明顺序并共享必要回读。|
|`parent`|str &#124; None|是|无|位置或关键字。当前结果关联的事件或片段ID；会话级结果使用None。|
|`start_ns`|int|是|无|位置或关键字。本次查询或计算的实际开始时刻，单位纳秒。|
|`end_ns`|int|是|无|位置或关键字。本次查询或计算的实际结束时刻，单位纳秒；按具体函数保留必要右端点供半开范围计算。|
|`partial`|bool|是|无|位置或关键字。父事件或窗口是否已经只有部分观测；该状态必须传到子指标，不能重新冒充完整。|
|`parent_coverage`|float &#124; None|是|无|位置或关键字。父范围的有效覆盖信息；None表示没有单独给出，具体判定沿该指标的覆盖政策。|
|`estimated`|bool|是|无|位置或关键字。父事件或片段是否已经依赖部分估值；只给实际归属该父范围的结果传递估算质量。|

#### 返回说明

None。

#### 异常说明

原错误保留owner。

源码：[`src/chronaxis/execution/record_scope_calculations.py:182`](../../../src/chronaxis/execution/record_scope_calculations.py#L182)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_estimated_selection"></a>
### `RecordScopeCalculations._estimated_selection`

给部分父区间中的选中行标明估算。

```python
RecordScopeCalculations._estimated_selection(request, parent, row)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|CalculationPlan|是|无|位置或关键字。要发布的select请求，决定该父范围内部分值的处理政策。|
|`parent`|str|是|无|位置或关键字。实际事件或片段的稳定ID，用于选择行归属。|
|`row`|SelectionRow|是|无|位置或关键字。等待交付的核心选择行，保留真实时刻、值和质量。|

#### 返回说明

None。

#### 异常说明

发布错误。

源码：[`src/chronaxis/execution/record_scope_calculations.py:247`](../../../src/chronaxis/execution/record_scope_calculations.py#L247)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_finish_observation_tail"></a>
### `RecordScopeCalculations._finish_observation_tail`

用真实来源终点补查询尾段，既不补固定周期也不增加真实样本。

```python
RecordScopeCalculations._finish_observation_tail(key, calculation, end_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|tuple|是|无|位置或关键字。当前表达式、条件和驱动对应的共享流键；只用于定位已经保存的必要历史。|
|`calculation`|[RecordIntegral](chronaxis.execution.record_integral.md#api-RecordIntegral) &#124; [RecordTimeCalculation](chronaxis.execution.record_time_calculation.md#api-RecordTimeCalculation) &#124; [RecordSelection](chronaxis.execution.record_selection.md#api-RecordSelection)|是|无|位置或关键字。正在结算本次事件或窗口的统计器，只有实际间隔或样本操作需要观测尾边界。|
|`end_ns`|int|是|无|位置或关键字。查询的右端时刻，单位纳秒；还要裁到依赖来源的实际观测结束，不能延长数据有效期。|

#### 返回说明

None。

#### 异常说明

表达式、预算或累计错误沿查询清理路径传播。只处理整个历史的最后一点；旧范围已有右邻点时绝不借用当前状态重新求值。

源码：[`src/chronaxis/execution/record_scope_calculations.py:253`](../../../src/chronaxis/execution/record_scope_calculations.py#L253)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-_flush"></a>
### `RecordScopeCalculations._flush`

右侧实际驱动到达才结算；EOF直接按已有点计算，不补周期。

```python
RecordScopeCalculations._flush(final=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`final`|bool|否|False|位置或关键字。是否已到真实EOF后的最终处理；True允许收紧观测末端和结束未完成状态。|

#### 返回说明

None。

#### 异常说明

原查询错，未退费用由close清理。

源码：[`src/chronaxis/execution/record_scope_calculations.py:291`](../../../src/chronaxis/execution/record_scope_calculations.py#L291)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-finish"></a>
### `RecordScopeCalculations.finish`

来源全部完成后处理常量和剩余事件。

```python
RecordScopeCalculations.finish(cursors)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cursors`|Sequence[RecordSourceCursor]|是|无|位置或关键字。本次实际打开的来源游标，借用其真实首末时刻和EOF状态；调用方保留关闭责任。|

#### 返回说明

None。

#### 异常说明

原求值/计算错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:318`](../../../src/chronaxis/execution/record_scope_calculations.py#L318)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-closed"></a>
### `RecordScopeCalculations.closed`

返回关闭事实。

```python
RecordScopeCalculations.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_scope_calculations.py:334`](../../../src/chronaxis/execution/record_scope_calculations.py#L334)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-RecordScopeCalculations-close"></a>
### `RecordScopeCalculations.close`

按责任关闭子资源，失败时保槽供重试。

```python
RecordScopeCalculations.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原关闭错。

源码：[`src/chronaxis/execution/record_scope_calculations.py:338`](../../../src/chronaxis/execution/record_scope_calculations.py#L338)（行号对应 Chronaxis 0.4.0 源码）。

## 内部匿名回调


<a id="lambda-173"></a>
### 第173行匿名函数

```python
lambda request: self._request_stream[request.calculation_id]
```

|参数|含义|返回/异常|
|---|---|---|
|`request`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
