# `chronaxis.execution.record_rule_timeline`

用最新必要信号在线推进一条规则，不保存输入历史或第二时间轴。

只暂留一个完整条件组，等下一组或真实EOF确定其是否为末点。实际模式调度
必要TTL和规则截止；记录周期模式只在选定驱动更新时增加等待量。输出直接
交调用方结果消费者，输入/共享状态和结果仓不归本对象所有。
调用方允许事件稍后交付时，单条件规则把已确定的条件点最多攒64个再一次推给
检测器；条件进入或离开TRUE、遇到终点或检测器有待确认截止时立即推送，
因此每组读到的确认截止与逐点推送相同，事件内容与次序不变。
按列驱动（PERF-COL-01阶段C）时，条件点由调用方整列算好后经push_columns交来：本对象只更新条件概况、
把列交给检测器并交付事件；条件点的内容与次序由调用方保证与逐组处理相同。
按列驱动逐点重放（阶段D）时，调用方照原次序调用before_group、after_group；条件点与上一个完全相同的
时间组它可以不调用（见quiet_capable、quiet_deadline），本对象不知道也不需要知道哪些组被略过。
条件里有时间比较（TIME-COND-01）时，本对象换算切点交给各条件；切点经条件返回的截止进入_next_expiry，
在切点上即使没有报文也补一个条件点，活动的起止因此落在切点上。按列驱动（column_session）在两组之间同样补这些点。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BudgetedTemporalDetector](chronaxis.execution.temporal_buffer.md#api-BudgetedTemporalDetector)、[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)、[DriverExpression](chronaxis.execution.driver_expression.md#api-DriverExpression)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[RecordAlarmDuration](chronaxis.execution.record_alarm_duration.md#api-RecordAlarmDuration)、[RecordDeltaCondition](chronaxis.execution.record_delta_condition.md#api-RecordDeltaCondition)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[RuleOutcome](chronaxis.results.analysis_outcome.md#api-RuleOutcome)、[T](chronaxis.core.types.md#api-Truth)、[TemporalRule](chronaxis.core.temporal.md#api-TemporalRule)

## 对象导航

|对象|用途|
|---|---|
|[`RecordRuleTimeline`](#api-RecordRuleTimeline)|拥有规则表达式、检测器和一个待定条件组；原始组由父会话原子提交。|
|[`RecordRuleTimeline.__init__`](#api-RecordRuleTimeline-__init__)|建立有限声明，不读来源，也不把请求域当作已观测范围。|
|[`RecordRuleTimeline.column_capable`](#api-RecordRuleTimeline-column_capable)|本规则能否由按列驱动推进。|
|[`RecordRuleTimeline.quiet_capable`](#api-RecordRuleTimeline-quiet_capable)|按列驱动逐点重放时，条件点与上一个完全相同的时间组能否不交给本规则。|
|[`RecordRuleTimeline.quiet_deadline`](#api-RecordRuleTimeline-quiet_deadline)|按列驱动逐点重放在略过时间组之前询问：上一个条件点是否已经交给检测器，以及本规则接下来要等的时刻。|
|[`RecordRuleTimeline.column_carry`](#api-RecordRuleTimeline-column_carry)|借出按列生成条件点所需的检测器跨批事实。|
|[`RecordRuleTimeline.seal_columns`](#api-RecordRuleTimeline-seal_columns)|按列驱动在交付最后一批条件点之前，把检测上界收为实际观测终点，与finish开头相同。|
|[`RecordRuleTimeline.push_columns`](#api-RecordRuleTimeline-push_columns)|接收一批按列算好的条件点：更新条件概况，交给检测器，并按原顺序交付事件。|
|[`RecordRuleTimeline.deliver`](#api-RecordRuleTimeline-deliver)|交付一个先前由push_columns收集起来的事件。|
|[`RecordRuleTimeline.finish_columns`](#api-RecordRuleTimeline-finish_columns)|按列驱动在终点条件点已经交付之后封闭检测器，与finish末尾相同。|
|[`RecordRuleTimeline.extend_observation`](#api-RecordRuleTimeline-extend_observation)|更新单遍读取已见的末端；最后条件组仍等待后继或EOF。|
|[`RecordRuleTimeline._open`](#api-RecordRuleTimeline-_open)|拒绝失效实例。|
|[`RecordRuleTimeline._attach_time_cuts`](#api-RecordRuleTimeline-_attach_time_cuts)|换算条件里时间比较的切点（TIME-COND-01），交给含时间比较的每个条件。|
|[`RecordRuleTimeline.waits_for_first_record`](#api-RecordRuleTimeline-waits_for_first_record)|规则的时间比较是否还要等time_source的第一条记录才能换算（信号表与内存来源：比较了elapsed，或时间是相对的）。|
|[`RecordRuleTimeline.begin`](#api-RecordRuleTimeline-begin)|用实际观察起点建立检测器，空来源由父跳过。|
|[`RecordRuleTimeline._snapshot`](#api-RecordRuleTimeline-_snapshot)|收齐进出条件的点/右侧值，保一个必要组。|
|[`RecordRuleTimeline._commit`](#api-RecordRuleTimeline-_commit)|交付一个完整条件组和增量事件，消费失败不返回前缀。|
|[`RecordRuleTimeline._must_flush`](#api-RecordRuleTimeline-_must_flush)|判断刚入队的条件点之后是否必须推送整批。|
|[`RecordRuleTimeline._flush_ticks`](#api-RecordRuleTimeline-_flush_ticks)|把暂存条件点按原顺序一次推给检测器，并交付期间产生的事件。|
|[`RecordRuleTimeline._note_ticks`](#api-RecordRuleTimeline-_note_ticks)|更新本规则的条件概况与计数质量，不推进检测器。|
|[`RecordRuleTimeline._drain_before`](#api-RecordRuleTimeline-_drain_before)|只推进已经由后续观测证明存在的区间。|
|[`RecordRuleTimeline.before_group`](#api-RecordRuleTimeline-before_group)|父提交新组前处理旧状态上的TTL和实际等待。|
|[`RecordRuleTimeline.after_group`](#api-RecordRuleTimeline-after_group)|父原子提交后保存新条件组；实际终点在同一时刻更新之后结算。|
|[`RecordRuleTimeline.clock_group`](#api-RecordRuleTimeline-clock_group)|待定旧条件已经交付后，接收报警累计所需的完整驱动对。|
|[`RecordRuleTimeline.finish`](#api-RecordRuleTimeline-finish)|所有必要来源EOF后按真实末端封口，不外推到请求结束。|
|[`RecordRuleTimeline.outcome`](#api-RecordRuleTimeline-outcome)|冻结规则结果原因，不读取输入。|
|[`RecordRuleTimeline.transition_times`](#api-RecordRuleTimeline-transition_times)|给出结果表为跳转规则补写时刻所需的两个时间差。|
|[`RecordRuleTimeline.time_condition_notes`](#api-RecordRuleTimeline-time_condition_notes)|写出条件里每个时间比较实际换算到的分析时间（TIME-COND-01），供run的摘要与运行清单使用。|
|[`RecordRuleTimeline.count_evidence`](#api-RecordRuleTimeline-count_evidence)|判定规则实际观测是否覆盖整个目标会话，保留发现是否完整的证据。|
|[`RecordRuleTimeline.duration_result`](#api-RecordRuleTimeline-duration_result)|借出明确请求的最终累计；空来源返回无观测。|
|[`RecordRuleTimeline.closed`](#api-RecordRuleTimeline-closed)|返回资源关闭状态。|
|[`RecordRuleTimeline.close`](#api-RecordRuleTimeline-close)|释放自有批、表达式和检测器，保留失败槽供重试。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from ..core.temporal import ConditionTick, TemporalRule
from ..core.types import Truth as T, QualityFlag as Q
from ..results.errors import ResultClosedError
from ..results.spool import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .driver_expression import DriverExpression
from .temporal_buffer import BudgetedTemporalDetector
from .history import _metadata_bytes
from .record_alarm_duration import RecordAlarmDuration
from .record_delta_condition import RecordDeltaCondition
```

</details>

<a id="api-RecordRuleTimeline"></a>
## `RecordRuleTimeline`

拥有规则表达式、检测器和一个待定条件组；原始组由父会话原子提交。

```python
RecordRuleTimeline(plan, request, state, budget, step_ns, driver, observation_ends, consumer, step_consumer=None, *, batch_ticks=False, time_clock: 'SourceClock | None'=None)
```


源码：[`src/chronaxis/execution/record_rule_timeline.py:36`](../../../src/chronaxis/execution/record_rule_timeline.py#L36)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-__init__"></a>
### `RecordRuleTimeline.__init__`

建立有限声明，不读来源，也不把请求域当作已观测范围。

```python
RecordRuleTimeline.__init__(plan, request, state, budget, step_ns, driver, observation_ends, consumer, step_consumer=None, *, batch_ticks=False, time_clock: 'SourceClock | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已完成静态解析的分析计划，包含来源、绑定、规则、指标、间隔选择和输出要求。|
|`request`|RulePlan|是|无|位置或关键字。当前规则声明及已经编译的依赖表达式；与plan属于同一任务。|
|`state`|LatestSignalState|是|无|位置或关键字。当前会话各依赖信号的最新有效状态；过期按实际时间判断，不能跨独立任务继承。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次分析共享的资源用量记录；新对象先预约所需内存和磁盘额度，关闭时归还自己的内存费用。|
|`step_ns`|int &#124; None|是|无|位置或关键字。所选固定或DBC周期，单位纳秒且大于0；None表示采用实际时间间隔，不生成第二套时间坐标。|
|`driver`|str &#124; None|是|无|位置或关键字。推进该计算的原信号别名；None按实际更新组求值，固定/DBC模式使用已解析的唯一别名。|
|`observation_ends`|Mapping[str, int]|是|无|位置或关键字。已知来源EOF实际纳秒时刻；尚未结束的来源没有条目。|
|`consumer`|Callable[[Event], None]|是|无|位置或关键字。接收该规则已确定的原始事件；窗口扩展和合并由后续消费者处理。|
|`step_consumer`|Callable[[str, [ConditionTick](chronaxis.core.temporal.md#api-ConditionTick), tuple[Event, ...]], None] &#124; None|否|None|位置或关键字。接收规则ID、完整条件点及同一时刻事件，供配对使用；None不保留这项中间交付。|
|`batch_ticks`|bool|否|False|仅关键字。plan/request同计划规则、state共享最新值、budget共享预算、step_ns     为None或周期，driver为所选别名，observation_ends借用EOF终点，consumer接事件。     batch_ticks为True表示调用方的事件消费者允许事件稍后交付（只写结果和事件指标），     此时单条件、按实际更新推进且没有防抖、报警、window_delta、序列的规则成批推送条件点。     time_clock (SourceClock &#124; None): 规则条件里有时间比较（TIME-COND-01）、time_source是CAN文件来源时，         调用方在读取前取得的记录时间|
|`time_clock`|SourceClock &#124; None|否|None|仅关键字。规则条件里有时间比较（TIME-COND-01）、time_source是CAN文件来源时， 调用方在读取前取得的记录时间；这时在构造里就换算切点。信号表与内存来源为None，切点在begin里按该来源的 第一条记录换算。规则没有时间比较时为None。|

#### 返回说明

新owner。

#### 异常说明

原构造错误附record_rule_cleanup_owner；切点换算错误（PlanValidationError，例如来源没有日期）同样附上。

源码：[`src/chronaxis/execution/record_rule_timeline.py:39`](../../../src/chronaxis/execution/record_rule_timeline.py#L39)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-column_capable"></a>
### `RecordRuleTimeline.column_capable`

本规则能否由按列驱动推进。

```python
RecordRuleTimeline.column_capable
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。须同时满足：用的是普通检测器（持续条件、上升沿、下降沿、带抑制窗口的起始规则，参考与NumPy后端均可）；按实际更新推进、单条件、没有防抖、报警、window_delta、开始结束和逐点消费者；条件表达式不含where；没有声明分析范围（以实际观测首末为范围）。

#### 异常说明

无。事件能否晚于逐点交付由会话按其他消费者判断，不在这里。

源码：[`src/chronaxis/execution/record_rule_timeline.py:130`](../../../src/chronaxis/execution/record_rule_timeline.py#L130)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-quiet_capable"></a>
### `RecordRuleTimeline.quiet_capable`

按列驱动逐点重放时，条件点与上一个完全相同的时间组能否不交给本规则。

```python
RecordRuleTimeline.quiet_capable
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。须同时满足：参考或NumPy后端；按实际时间推进（不按固定间隔或DBC周期，也没有选定驱动信号）；不是window_delta。

#### 异常说明

无。依据：一个时间组的条件点若各项都与上一个相同、当前点与右侧取值也相同，而且它的时刻还没到检测器正在等的截止，那么把它交给检测器只会改“上一个点的时间”——持续条件、边沿、起始规则、防抖与迟滞、开始结束这几种检测器都是在条件变化或到达截止时才改变状态、产生事件；报警时长按“上一个状态乘以经过的时间”累计，中间少一个相同状态的点，总和不变；交给序列的也只是一个没有事件、条件不变的点。按固定间隔或DBC周期推进的规则每个驱动点都要记一步，window_delta每个点都要进窗口，所以不在此列。

源码：[`src/chronaxis/execution/record_rule_timeline.py:145`](../../../src/chronaxis/execution/record_rule_timeline.py#L145)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-quiet_deadline"></a>
### `RecordRuleTimeline.quiet_deadline`

按列驱动逐点重放在略过时间组之前询问：上一个条件点是否已经交给检测器，以及本规则接下来要等的时刻。

```python
RecordRuleTimeline.quiet_deadline()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(能否略过, 检测器等待的截止int或None, 本规则的范围终点int)。第一项为False表示规则尚未开始、已经结束或失效，或还有条件点没有交给检测器，此时后两项为None。

#### 异常说明

检测器已关闭或失败时的原错误。调用方据此保证：略过的时间组都早于截止（截止时刻要补一个条件点，由下一次before_group照常处理），并且不越过范围终点（越过终点的第一组要由before_group照常收尾）。

源码：[`src/chronaxis/execution/record_rule_timeline.py:159`](../../../src/chronaxis/execution/record_rule_timeline.py#L159)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-column_carry"></a>
### `RecordRuleTimeline.column_carry`

借出按列生成条件点所需的检测器跨批事实。

```python
RecordRuleTimeline.column_carry()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(检测规则, 上一个条件点之后是否仍在TRUE区间内, 尚未确认的候选的确认截止或None,上一个条件点的连续状态码：0为TRUE、1为FALSE、2为UNKNOWN)。

#### 异常说明

检测器已关闭或失败。两种检测器都用candidate_start表示“当前在TRUE区间内”；上一个连续状态NumPy检测器存状态码，参考检测器存Truth。

源码：[`src/chronaxis/execution/record_rule_timeline.py:173`](../../../src/chronaxis/execution/record_rule_timeline.py#L173)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-seal_columns"></a>
### `RecordRuleTimeline.seal_columns`

按列驱动在交付最后一批条件点之前，把检测上界收为实际观测终点，与finish开头相同。

```python
RecordRuleTimeline.seal_columns(end_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`end_ns`|int|是|无|位置或关键字。必要来源的联合末端，纳秒；检测上界收到这里。|

#### 返回说明

None。

#### 异常说明

终点不在尚未交付的范围内时的原错误。

源码：[`src/chronaxis/execution/record_rule_timeline.py:185`](../../../src/chronaxis/execution/record_rule_timeline.py#L185)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-push_columns"></a>
### `RecordRuleTimeline.push_columns`

接收一批按列算好的条件点：更新条件概况，交给检测器，并按原顺序交付事件。

```python
RecordRuleTimeline.push_columns(columns, maximum_events, collector=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|TickColumns|是|无|位置或关键字。一批按列算好的条件点；内容与次序须与逐组处理生成的条件点相同。|
|`maximum_events`|int|是|无|位置或关键字。本批事件数的上界。|
|`collector`|list &#124; None|否|None|位置或关键字。None时事件立即交给本规则的事件消费者；为list时只按原顺序追加到其中，稍后由调用方调用deliver交付。|

#### 返回说明

None。

#### 异常说明

检测器或事件消费者原错；失败后只能关闭。

源码：[`src/chronaxis/execution/record_rule_timeline.py:199`](../../../src/chronaxis/execution/record_rule_timeline.py#L199)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-deliver"></a>
### `RecordRuleTimeline.deliver`

交付一个先前由push_columns收集起来的事件。

```python
RecordRuleTimeline.deliver(event)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`event`|Event|是|无|位置或关键字。先前由push_columns收集起来的、本规则检测出的事件。|

#### 返回说明

None。

#### 异常说明

消费者原错。

源码：[`src/chronaxis/execution/record_rule_timeline.py:247`](../../../src/chronaxis/execution/record_rule_timeline.py#L247)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-finish_columns"></a>
### `RecordRuleTimeline.finish_columns`

按列驱动在终点条件点已经交付之后封闭检测器，与finish末尾相同。

```python
RecordRuleTimeline.finish_columns()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

检测器未见终点等原错；失败后只能关闭。

源码：[`src/chronaxis/execution/record_rule_timeline.py:256`](../../../src/chronaxis/execution/record_rule_timeline.py#L256)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-extend_observation"></a>
### `RecordRuleTimeline.extend_observation`

更新单遍读取已见的末端；最后条件组仍等待后继或EOF。

```python
RecordRuleTimeline.extend_observation(end_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`end_ns`|int|是|无|位置或关键字。本次读到的实际观测末端，纳秒；只延长既有时间线，不重复读取输入。|

#### 返回说明

None。

#### 异常说明

回退。

源码：[`src/chronaxis/execution/record_rule_timeline.py:271`](../../../src/chronaxis/execution/record_rule_timeline.py#L271)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_open"></a>
### `RecordRuleTimeline._open`

拒绝失效实例。

```python
RecordRuleTimeline._open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/record_rule_timeline.py:283`](../../../src/chronaxis/execution/record_rule_timeline.py#L283)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_attach_time_cuts"></a>
### `RecordRuleTimeline._attach_time_cuts`

换算条件里时间比较的切点（TIME-COND-01），交给含时间比较的每个条件。

```python
RecordRuleTimeline._attach_time_cuts(clock: 'SourceClock') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`clock`|SourceClock|是|无|位置或关键字。规则time_source的记录时间。|

#### 返回说明

None。

#### 异常说明

PlanValidationError为时间常量与来源不符（例如来源没有日期、文件没有报文）；条件已有切点时的ValueError。

返回类型：None。

源码：[`src/chronaxis/execution/record_rule_timeline.py:288`](../../../src/chronaxis/execution/record_rule_timeline.py#L288)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-waits_for_first_record"></a>
### `RecordRuleTimeline.waits_for_first_record`

规则的时间比较是否还要等time_source的第一条记录才能换算（信号表与内存来源：比较了elapsed，或时间是相对的）。

```python
RecordRuleTimeline.waits_for_first_record: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/record_rule_timeline.py:302`](../../../src/chronaxis/execution/record_rule_timeline.py#L302)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-begin"></a>
### `RecordRuleTimeline.begin`

用实际观察起点建立检测器，空来源由父跳过。

```python
RecordRuleTimeline.begin(observed_start, source_starts: 'dict | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`observed_start`|int|是|无|位置或关键字。实际观察到的来源起点，单位纳秒；不能从请求范围虚构输入起点。|
|`source_starts`|dict &#124; None|否|None|位置或关键字。各来源实际首端（来源名到纳秒）；只在waits_for_first_record为True时需要， 用time_source的首端作信号表、内存来源elapsed的零点（TIME-COND-01）。|

#### 返回说明

None。

#### 异常说明

构造/范围错误附可清理owner；需要首端却没有时的PlanValidationError。

源码：[`src/chronaxis/execution/record_rule_timeline.py:309`](../../../src/chronaxis/execution/record_rule_timeline.py#L309)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_snapshot"></a>
### `RecordRuleTimeline._snapshot`

收齐进出条件的点/右侧值，保一个必要组。

```python
RecordRuleTimeline._snapshot(time_ns, actual, terminal=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|
|`actual`|bool|是|无|位置或关键字。是否由真实输入更新生成快照；False表示到期或终点边界，不能增加记录周期。|
|`terminal`|bool|否|False|位置或关键字。是否为真实观测终点的条件快照；终点不再建立新的持续活动或补时长。|

#### 返回说明

None。

#### 异常说明

求值原错。

源码：[`src/chronaxis/execution/record_rule_timeline.py:356`](../../../src/chronaxis/execution/record_rule_timeline.py#L356)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_commit"></a>
### `RecordRuleTimeline._commit`

交付一个完整条件组和增量事件，消费失败不返回前缀。

```python
RecordRuleTimeline._commit()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原错。

成批模式只记账并入队；_must_flush判定需要时再整批推送。

源码：[`src/chronaxis/execution/record_rule_timeline.py:405`](../../../src/chronaxis/execution/record_rule_timeline.py#L405)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_must_flush"></a>
### `RecordRuleTimeline._must_flush`

判断刚入队的条件点之后是否必须推送整批。

```python
RecordRuleTimeline._must_flush(tick: ConditionTick, previous: tuple) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tick`|[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)|是|无|位置或关键字。刚入队的条件点。|
|`previous`|tuple|是|无|位置或关键字。入队前最后一个点的(右侧状态, 点状态)。|

#### 返回说明

bool。

#### 异常说明

无。依据: 父对象每组都读取检测器的确认截止。检测器只在条件进入或离开TRUE、遇到观测终点、会话终点或真实未知时改变候选，因而改变截止；状态不变的点只会延续原候选。所以遇到这些点、或检测器已有待确认截止时立即推送，其余点可以暂存，暂存期间读到的截止与逐点推送时相同。

返回类型：bool。

源码：[`src/chronaxis/execution/record_rule_timeline.py:453`](../../../src/chronaxis/execution/record_rule_timeline.py#L453)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_flush_ticks"></a>
### `RecordRuleTimeline._flush_ticks`

把暂存条件点按原顺序一次推给检测器，并交付期间产生的事件。

```python
RecordRuleTimeline._flush_ticks() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

检测器或事件消费者原错；批清理失败附在原错上。

返回类型：None。

源码：[`src/chronaxis/execution/record_rule_timeline.py:468`](../../../src/chronaxis/execution/record_rule_timeline.py#L468)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_note_ticks"></a>
### `RecordRuleTimeline._note_ticks`

更新本规则的条件概况与计数质量，不推进检测器。

```python
RecordRuleTimeline._note_ticks(ticks: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ticks`|tuple|是|无|位置或关键字。本组的条件点，单条件规则只有一个。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/record_rule_timeline.py:497`](../../../src/chronaxis/execution/record_rule_timeline.py#L497)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-_drain_before"></a>
### `RecordRuleTimeline._drain_before`

只推进已经由后续观测证明存在的区间。

```python
RecordRuleTimeline._drain_before(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|

#### 返回说明

None。

#### 异常说明

原推进错。

源码：[`src/chronaxis/execution/record_rule_timeline.py:520`](../../../src/chronaxis/execution/record_rule_timeline.py#L520)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-before_group"></a>
### `RecordRuleTimeline.before_group`

父提交新组前处理旧状态上的TTL和实际等待。

```python
RecordRuleTimeline.before_group(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|

#### 返回说明

None。

#### 异常说明

原错。

源码：[`src/chronaxis/execution/record_rule_timeline.py:534`](../../../src/chronaxis/execution/record_rule_timeline.py#L534)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-after_group"></a>
### `RecordRuleTimeline.after_group`

父原子提交后保存新条件组；实际终点在同一时刻更新之后结算。

```python
RecordRuleTimeline.after_group(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|

#### 返回说明

None。

#### 异常说明

原求值/事件错误，失败只能关闭。

源码：[`src/chronaxis/execution/record_rule_timeline.py:549`](../../../src/chronaxis/execution/record_rule_timeline.py#L549)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-clock_group"></a>
### `RecordRuleTimeline.clock_group`

待定旧条件已经交付后，接收报警累计所需的完整驱动对。

```python
RecordRuleTimeline.clock_group(group)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|DecodedTimeGroup|是|无|位置或关键字。同一实际时刻收齐的所需信号更新；本组全部到齐后再求值，避免来源遍历顺序影响结果。|

#### 返回说明

None。

#### 异常说明

累计顺序/预算错误。不改变事件坐标，也不把请求域外样本算入报警；只借它们确定裁剪分母。

源码：[`src/chronaxis/execution/record_rule_timeline.py:570`](../../../src/chronaxis/execution/record_rule_timeline.py#L570)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-finish"></a>
### `RecordRuleTimeline.finish`

所有必要来源EOF后按真实末端封口，不外推到请求结束。

```python
RecordRuleTimeline.finish(observed_end)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`observed_end`|int|是|无|位置或关键字。实际来源EOF时刻，单位纳秒；终点只负责收尾，不补造一条真实更新。|

#### 返回说明

None。

#### 异常说明

原错，未完成不发布结果。

源码：[`src/chronaxis/execution/record_rule_timeline.py:579`](../../../src/chronaxis/execution/record_rule_timeline.py#L579)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-outcome"></a>
### `RecordRuleTimeline.outcome`

冻结规则结果原因，不读取输入。

```python
RecordRuleTimeline.outcome()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RuleOutcome。

#### 异常说明

未完成或已关闭。

有事件时始终保留计数；缺信号和UNKNOWN不被解释成条件为假。

源码：[`src/chronaxis/execution/record_rule_timeline.py:611`](../../../src/chronaxis/execution/record_rule_timeline.py#L611)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-transition_times"></a>
### `RecordRuleTimeline.transition_times`

给出结果表为跳转规则补写时刻所需的两个时间差。

```python
RecordRuleTimeline.transition_times
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

不是跳转规则时为None；否则为(规则名, 跳转时刻晚于事件开始的纳秒数, 结果是否为一段,是否检测掉线, 最后一次更新早于跳转时刻的纳秒数或None)。最后一项由检测器在第一次掉线时量出，就是该信号的有效期；没有发生过掉线时为None。

#### 异常说明

规则已关闭时的原错误。只读规则参数与检测器已有状态，不读取输入。

源码：[`src/chronaxis/execution/record_rule_timeline.py:643`](../../../src/chronaxis/execution/record_rule_timeline.py#L643)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-time_condition_notes"></a>
### `RecordRuleTimeline.time_condition_notes`

写出条件里每个时间比较实际换算到的分析时间（TIME-COND-01），供run的摘要与运行清单使用。

```python
RecordRuleTimeline.time_condition_notes() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文说明的tuple，每个比较一行；规则没有时间比较时为空tuple。

#### 异常说明

规则已关闭时的原错误。写法: time与elapsed写出切点，例如“base: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis”，切点在数据之前或之后时注明；time_of_day写出写下的时刻在数据范围内每天出现的分析时间（午夜的复位不算）：恰好一次写“(once within the data)”，两到四次写“(N times within the data)”，多于四次只写前四个并注明“(the first 4 times within the data)”；一次也没有写“does not occur within the data”；规则没有数据、比较恒真或恒假时另有说明。程序输出用平实英文，不用手册术语cut。秒数与结果表相同，是分析时间轴上的秒。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_rule_timeline.py:658`](../../../src/chronaxis/execution/record_rule_timeline.py#L658)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-count_evidence"></a>
### `RecordRuleTimeline.count_evidence`

判定规则实际观测是否覆盖整个目标会话，保留发现是否完整的证据。

```python
RecordRuleTimeline.count_evidence(domain)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`domain`|Interval &#124; None|是|无|位置或关键字。显式请求的分析范围；省略时按已观测范围评估对象发现的完整性。|

#### 返回说明

已观测、至少部分可判定、完整、质量位。

#### 异常说明

规则尚未结束或已关闭时沿outcome检查传播。没有声明分析范围时，以实际观测的首末时刻作为请求范围（FIX-RIGID-02/B1，用户批准）：观测到即覆盖请求；期间出现未知、有未观测信号或估计质量时仍不完整。原来此时恒判为不完整，汇总总量因此一律“总体不完整”。

源码：[`src/chronaxis/execution/record_rule_timeline.py:705`](../../../src/chronaxis/execution/record_rule_timeline.py#L705)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-duration_result"></a>
### `RecordRuleTimeline.duration_result`

借出明确请求的最终累计；空来源返回无观测。

```python
RecordRuleTimeline.duration_result
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

tuple或None。

#### 异常说明

未完成错误。

源码：[`src/chronaxis/execution/record_rule_timeline.py:726`](../../../src/chronaxis/execution/record_rule_timeline.py#L726)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-closed"></a>
### `RecordRuleTimeline.closed`

返回资源关闭状态。

```python
RecordRuleTimeline.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_rule_timeline.py:735`](../../../src/chronaxis/execution/record_rule_timeline.py#L735)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordRuleTimeline-close"></a>
### `RecordRuleTimeline.close`

释放自有批、表达式和检测器，保留失败槽供重试。

```python
RecordRuleTimeline.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原关闭错。

源码：[`src/chronaxis/execution/record_rule_timeline.py:739`](../../../src/chronaxis/execution/record_rule_timeline.py#L739)（行号对应 Chronaxis 0.6.0 源码）。
