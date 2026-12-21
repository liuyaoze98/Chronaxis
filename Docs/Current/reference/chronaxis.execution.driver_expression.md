# `chronaxis.execution.driver_expression`

从已提交的同一时刻信号状态取得所选驱动的数值或BOOL表达式，不保存输入历史。

输入是经过来源校验、归一化和同一时刻政策处理的LatestSignalState，以及静态
表达式声明；每个驱动更新最多返回一个(time, value, valid_until)计算点。
按实际更新时间判断valid_for，参考及生产逐点数值核独立；真正批量数组入口不变。固定周期
不进入此组件。最新值归state持有，临时求值空间在共享预算中预付。
参考后端对浮点四则、浮点比较和三值逻辑子集使用逐项复刻参考核的闭包；同一完整组内，
同一状态上身份与驱动相同的多个实例共用一次evaluate结果。
这是新按需执行的内部接点，不生成CompiledExpression或伪造EOF/绑定证据，
不改变公开表达式入口拒绝StaticExpression的契约。来源读取/同一时刻归组由调用方负责。
规则条件里的时间比较（TIME-COND-01）：每个时间比较在某一时刻的真假由切点（execution.time_cuts）给出，
以比较本身为键放进求值上下文，始终已知；切点与有效期到期一样作为“下一次可能变化的时刻”的候选，
由逐个候选重算决定整体条件是否真的变化。条件里没有时间比较时，这些步骤一概不做。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[DeclarationBindings](chronaxis.core.declarations.md#api-DeclarationBindings)、[LatestSignalState](chronaxis.execution.state.md#api-LatestSignalState)、[PointProgram](chronaxis.core.expression_point.md#api-PointProgram)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[RuleTimeCuts](chronaxis.execution.time_cuts.md#api-RuleTimeCuts)、[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)、[StaticExpression](chronaxis.core.expression.md#api-StaticExpression)

## 对象导航

|对象|用途|
|---|---|
|[`DriverExpression`](#api-DriverExpression)|借用最新状态，持有已核实的表达式树与依赖；不跨组缓存计算值。|
|[`DriverExpression.__init__`](#api-DriverExpression-__init__)|核对声明与实际状态映射，预付树和依赖引用费用。|
|[`DriverExpression._require_open`](#api-DriverExpression-_require_open)|拒绝失败或关闭后的求值。|
|[`DriverExpression.attach_time_cuts`](#api-DriverExpression-attach_time_cuts)|补上条件里时间比较的切点（TIME-COND-01），须在第一次求值之前。|
|[`DriverExpression._add_times`](#api-DriverExpression-_add_times)|把每个时间比较在time_ns的真假放进求值上下文（键是比较本身），始终已知。|
|[`DriverExpression.time_change_at`](#api-DriverExpression-time_change_at)|条件里是否有时间比较恰在time_ns变值（time_ns是它的切点）。|
|[`DriverExpression._before`](#api-DriverExpression-_before)|构造同一时刻排除最近组的上下文（where_state.before_context），有时间比较时补上时间的真假。|
|[`DriverExpression._time_deadline`](#api-DriverExpression-_time_deadline)|含时间比较时，找出晚于after_ns、整体条件第一次可能改变的时刻。|
|[`DriverExpression._context_at`](#api-DriverExpression-_context_at)|读取当前持有值在实际时刻的有效性。|
|[`DriverExpression._evaluate_values`](#api-DriverExpression-_evaluate_values)|使用独立逐点实现。|
|[`DriverExpression.actual_update_at`](#api-DriverExpression-actual_update_at)|检查真实数值更新。|
|[`DriverExpression.active_end_at`](#api-DriverExpression-active_end_at)|检查活动来源末端。|
|[`DriverExpression.actual_unknown_at`](#api-DriverExpression-actual_unknown_at)|区分真实中断与并列 TTL。|
|[`DriverExpression._point_evidence`](#api-DriverExpression-_point_evidence)|检查点上的活动更新、未知原因或活动来源末端，不推进驱动。|
|[`DriverExpression._output_deadline`](#api-DriverExpression-_output_deadline)|选取首次可见失效。|
|[`DriverExpression.evaluate`](#api-DriverExpression-evaluate)|仅在最新完整组包含驱动更新时求值一次；其他组仅由state保存最新值。|
|[`DriverExpression._evaluate_group`](#api-DriverExpression-_evaluate_group)|evaluate的实际求值，不查共用结果。|
|[`DriverExpression.invalidated_at`](#api-DriverExpression-invalidated_at)|当前已消费组使数值依赖失效的实际时刻。|
|[`DriverExpression.evaluate_at`](#api-DriverExpression-evaluate_at)|在当前最新状态上查询实际边界，供规则的TTL和等待调度使用。|
|[`DriverExpression.evaluate_point_right`](#api-DriverExpression-evaluate_point_right)|一次取得规则需要的点值、右侧保持值及右侧截止。|
|[`DriverExpression.close`](#api-DriverExpression-close)|释放自有树/费用，借用state保持原所有者负责。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from ..core import expression_reference
from ..core.expression import StaticExpression, validate_expression
from ..core.expression_point import PointProgram
from ..core.lookup import pack_requested_lookups
from ..core.where_updates import contains_where
from ..core.enum_codes import expire_value
from ..core.declarations import DeclarationBindings
from ..core.numeric import ScalarValue
from ..core.scalar import _scalar_from_validated_fields
from ..core.types import SignalDType as D, QualityFlag as Q
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from ..timebase.conversion import require_int64_ns
from .history import _metadata_bytes
from .static_metadata import static_metadata_bytes
from .state import LatestSignalState
from .where_state import before_context, group_updates, group_active
```

</details>

<a id="api-DriverExpression"></a>
## `DriverExpression`

借用最新状态，持有已核实的表达式树与依赖；不跨组缓存计算值。

```python
DriverExpression(static, state, driver, *, backend='numpy', derived=(), observation_ends=None, time_cuts: 'RuleTimeCuts | None'=None)
```


源码：[`src/chronaxis/execution/driver_expression.py:40`](../../../src/chronaxis/execution/driver_expression.py#L40)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-__init__"></a>
### `DriverExpression.__init__`

核对声明与实际状态映射，预付树和依赖引用费用。

```python
DriverExpression.__init__(static, state, driver, *, backend='numpy', derived=(), observation_ends=None, time_cuts: 'RuleTimeCuts | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`static`|[StaticExpression](chronaxis.core.expression.md#api-StaticExpression)|是|无|位置或关键字。已经完成类型、单位和依赖检查的静态表达式声明；在当前信号状态上求值，不是完整输入历史编译对象。|
|`state`|[LatestSignalState](chronaxis.execution.state.md#api-LatestSignalState)|是|无|位置或关键字。当前会话各依赖信号的最新有效状态；过期按实际时间判断，不能跨独立任务继承。|
|`driver`|str &#124; None|是|无|位置或关键字。推进该计算的原信号别名；None按实际更新组求值，固定/DBC模式使用已解析的唯一别名。|
|`backend`|str|否|'numpy'|仅关键字。计算实现：reference使用独立参考核，numpy使用数组核；两者遵守相同的业务和缺失数据规则。|
|`derived`|tuple[DerivedDefinition, ...]|否|()|仅关键字。按依赖顺序排列的派生信号定义，用于在当前组求值，不缓存上次任务的值。|
|`observation_ends`|Mapping[str, int]|否|None|仅关键字。已知来源EOF实际纳秒时刻；尚未结束的来源没有条目。|
|`time_cuts`|[RuleTimeCuts](chronaxis.execution.time_cuts.md#api-RuleTimeCuts) &#124; None|否|None|仅关键字。规则条件里时间比较的切点（TIME-COND-01）；条件里有时间比较时可以先省略， 在第一次求值之前用attach_time_cuts补上（信号表与内存来源要等读到第一条记录才能换算）。|

#### 返回说明

新owner。

#### 异常说明

声明不一致、非数值/BOOL表达式、预算或取消错误；构造清理失败提供driver_expression_cleanup_owner重试句柄。

源码：[`src/chronaxis/execution/driver_expression.py:43`](../../../src/chronaxis/execution/driver_expression.py#L43)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_require_open"></a>
### `DriverExpression._require_open`

拒绝失败或关闭后的求值。

```python
DriverExpression._require_open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/driver_expression.py:129`](../../../src/chronaxis/execution/driver_expression.py#L129)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-attach_time_cuts"></a>
### `DriverExpression.attach_time_cuts`

补上条件里时间比较的切点（TIME-COND-01），须在第一次求值之前。

```python
DriverExpression.attach_time_cuts(time_cuts: 'RuleTimeCuts') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_cuts`|[RuleTimeCuts](chronaxis.execution.time_cuts.md#api-RuleTimeCuts)|是|无|位置或关键字。至少含本表达式每个时间比较的切点（可以多含同一规则其他条件的比较）。|

#### 返回说明

None。

#### 异常说明

ValueError为本表达式没有时间比较、已经补过，或缺某个比较的切点。

返回类型：None。

源码：[`src/chronaxis/execution/driver_expression.py:134`](../../../src/chronaxis/execution/driver_expression.py#L134)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_add_times"></a>
### `DriverExpression._add_times`

把每个时间比较在time_ns的真假放进求值上下文（键是比较本身），始终已知。

```python
DriverExpression._add_times(context: dict, time_ns: int) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict|是|无|位置或关键字。信号名到ScalarValue的上下文，原地补充；time_ns (int): 分析时间纳秒。|
|`time_ns`|int|是|无|位置或关键字。time_ns (int): 分析时间纳秒。|

#### 返回说明

同一context。

#### 异常说明

ValueError为条件里有时间比较却还没有补上切点。

返回类型：dict。

源码：[`src/chronaxis/execution/driver_expression.py:149`](../../../src/chronaxis/execution/driver_expression.py#L149)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-time_change_at"></a>
### `DriverExpression.time_change_at`

条件里是否有时间比较恰在time_ns变值（time_ns是它的切点）。

```python
DriverExpression.time_change_at(time_ns: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

bool；没有时间比较时为False。

#### 异常说明

切点尚未补上时的ValueError。用途: 切点是条件确实改变的明确证据，规则时间线把这一刻的条件点当作更新，边沿因此可以落在切点上（TIME-COND-01）。

返回类型：bool。

源码：[`src/chronaxis/execution/driver_expression.py:161`](../../../src/chronaxis/execution/driver_expression.py#L161)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_before"></a>
### `DriverExpression._before`

构造同一时刻排除最近组的上下文（where_state.before_context），有时间比较时补上时间的真假。

```python
DriverExpression._before(names: tuple, time_ns: int, **options: object) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|tuple|是|无|位置或关键字。依赖信号名；time_ns (int): 分析时间纳秒；options (object): 交给before_context的视图选项 （ends、continuous、left_limit等关键字）。|
|`time_ns`|int|是|无|位置或关键字。time_ns (int): 分析时间纳秒|
|`options`|object|否|{}|可变关键字。options (object): 交给before_context的视图选项     （ends、continuous、left_limit等关键字）。|

#### 返回说明

上下文dict。

#### 异常说明

同before_context与_add_times。做法: 左侧保持（left_limit）看的是time_ns之前一刻，时间比较取time_ns − 1纳秒的值；其余视图取time_ns的值。

返回类型：dict。

源码：[`src/chronaxis/execution/driver_expression.py:173`](../../../src/chronaxis/execution/driver_expression.py#L173)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_time_deadline"></a>
### `DriverExpression._time_deadline`

含时间比较时，找出晚于after_ns、整体条件第一次可能改变的时刻。

```python
DriverExpression._time_deadline(after_ns: int, output: 'ScalarValue', deadlines: list) -> 'int | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`after_ns`|int|是|无|位置或关键字。分析时间纳秒（候选须晚于它）；output (ScalarValue): 当前值；|
|`output`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。output (ScalarValue): 当前值|
|`deadlines`|list|是|无|位置或关键字。有效期到期与来源末端的候选。|

#### 返回说明

截止纳秒；看不到变化时为None。

#### 异常说明

候选上的求值错误。做法: 把有效期候选与切点按时间合在一起逐个重算，取第一个使有效性或取值改变的候选。时间比较可以让未知变成已知（未知且假 = 假），所以当前值未知时也要看切点；切点按需一个个往后取，连看_CUT_SCAN个切点仍没变化时，把最后一个看过的切点作为截止，到时再重查（多一个状态相同的条件点不改变检测结果）。

返回类型：int &#124; None。

源码：[`src/chronaxis/execution/driver_expression.py:186`](../../../src/chronaxis/execution/driver_expression.py#L186)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_context_at"></a>
### `DriverExpression._context_at`

读取当前持有值在实际时刻的有效性。

```python
DriverExpression._context_at(time_ns, *, continuous=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|
|`continuous`|bool|否|False|仅关键字。是否按连续持有状态求值；False用于真实记录更新，不额外把边界当作新样本。|

#### 返回说明

context及未来到期点。

#### 异常说明

模型/分配错误。

条件里有时间比较时，上下文另含每个比较在time_ns的真假（TIME-COND-01）；未来到期点仍只有有效期与来源末端。

源码：[`src/chronaxis/execution/driver_expression.py:217`](../../../src/chronaxis/execution/driver_expression.py#L217)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_evaluate_values"></a>
### `DriverExpression._evaluate_values`

使用独立逐点实现。

```python
DriverExpression._evaluate_values(context, unobserved=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|Mapping[str, [ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)]|是|无|位置或关键字。当前时刻各依赖别名的值与有效状态；缺失和过期必须保持无效。|
|`unobserved`|set[str] &#124; None|否|None|位置或关键字。可选的可写别名集合，仅记录此刻求值实际访问而尚未有观测的输入。|

#### 返回说明

ScalarValue。

#### 异常说明

原计算/分配错误。

源码：[`src/chronaxis/execution/driver_expression.py:249`](../../../src/chronaxis/execution/driver_expression.py#L249)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-actual_update_at"></a>
### `DriverExpression.actual_update_at`

检查真实数值更新。

```python
DriverExpression.actual_update_at(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。按原记录时间轴给出的纳秒查询时刻，用于核对该刻原子组或来源终点。|

#### 返回说明

bool。

#### 异常说明

状态/预算/后端错误。

源码：[`src/chronaxis/execution/driver_expression.py:278`](../../../src/chronaxis/execution/driver_expression.py#L278)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-active_end_at"></a>
### `DriverExpression.active_end_at`

检查活动来源末端。

```python
DriverExpression.active_end_at(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。按原记录时间轴给出的纳秒查询时刻，用于核对该刻原子组或来源终点。|

#### 返回说明

bool。

#### 异常说明

状态/预算/后端错误。

源码：[`src/chronaxis/execution/driver_expression.py:282`](../../../src/chronaxis/execution/driver_expression.py#L282)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-actual_unknown_at"></a>
### `DriverExpression.actual_unknown_at`

区分真实中断与并列 TTL。

```python
DriverExpression.actual_unknown_at(time_ns, point)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。按原记录时间轴给出的纳秒查询时刻，用于核对该刻原子组或来源终点。|
|`point`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。调用方在当前时刻已求出的无效点值，用于区分真实无效更新与恰好发生的过期。|

#### 返回说明

bool。

#### 异常说明

状态/求值错误。

源码：[`src/chronaxis/execution/driver_expression.py:286`](../../../src/chronaxis/execution/driver_expression.py#L286)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_point_evidence"></a>
### `DriverExpression._point_evidence`

检查点上的活动更新、未知原因或活动来源末端，不推进驱动。

```python
DriverExpression._point_evidence(time_ns, kind, point=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。按原记录时间轴给出的纳秒查询时刻，用于核对该刻原子组或来源终点。|
|`kind`|str|是|无|位置或关键字。请求哪一种证据，updated 询问真实更新、invalid 询问真实中断、source_end 询问活动来源结束。|
|`point`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue) &#124; None|否|None|位置或关键字。检查 invalid 时提供当前点的实际数值及质量，其他证据种类可省略。|

#### 返回说明

bool。

#### 异常说明

状态、预算及后端求值错误；失败后需要关闭资源。

源码：[`src/chronaxis/execution/driver_expression.py:290`](../../../src/chronaxis/execution/driver_expression.py#L290)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_output_deadline"></a>
### `DriverExpression._output_deadline`

选取首次可见失效。

```python
DriverExpression._output_deadline(time, output, deadlines)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time`|int|是|无|位置或关键字。当前观察时刻的纳秒坐标，只评估此刻及之后的候选截止点。|
|`output`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。本次表达式求值结果，按当前类型、有效性与数值比较后续可见变化。|
|`deadlines`|Iterable[int]|是|无|位置或关键字。依赖输入的有效期及来源观测终点候选，依时间递增寻找第一个会影响输出的时刻。|

#### 返回说明

整数截止或 None。

#### 异常说明

候选边界上的求值错误。

源码：[`src/chronaxis/execution/driver_expression.py:339`](../../../src/chronaxis/execution/driver_expression.py#L339)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-evaluate"></a>
### `DriverExpression.evaluate`

仅在最新完整组包含驱动更新时求值一次；其他组仅由state保存最新值。

```python
DriverExpression.evaluate()
```

参数：无显式参数。


#### 参数说明

无，读取借用state的当前完整组。

#### 返回说明

None或(time_ns, ScalarValue,实际有效截止)；None截止表示所有依赖在int64时间域内没有未来过期点。

#### 异常说明

跳过未消费组、预算、计算结构或取消错误；失败后不再交付结果。

#### 约束说明

必须在每次完整组提交后调用，不能用最新状态补算丢掉的历史组。复用: 同一状态上、同一表达式身份和驱动的另一实例已为本组求值时，直接沿用它的结果及失效时刻。两者从同一状态起点逐组调用、输入完全相同，所以各自的上次值和上次组时间也相同，沿用不改变结果。

源码：[`src/chronaxis/execution/driver_expression.py:357`](../../../src/chronaxis/execution/driver_expression.py#L357)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-_evaluate_group"></a>
### `DriverExpression._evaluate_group`

evaluate的实际求值，不查共用结果。

```python
DriverExpression._evaluate_group()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

与evaluate相同。

#### 异常说明

与evaluate相同；失败后不再交付结果。

源码：[`src/chronaxis/execution/driver_expression.py:389`](../../../src/chronaxis/execution/driver_expression.py#L389)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-invalidated_at"></a>
### `DriverExpression.invalidated_at`

当前已消费组使数值依赖失效的实际时刻。

```python
DriverExpression.invalidated_at
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

关闭/失败。

源码：[`src/chronaxis/execution/driver_expression.py:475`](../../../src/chronaxis/execution/driver_expression.py#L475)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-evaluate_at"></a>
### `DriverExpression.evaluate_at`

在当前最新状态上查询实际边界，供规则的TTL和等待调度使用。

```python
DriverExpression.evaluate_at(time_ns, *, continuous=True, unobserved=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int &#124; None|是|无|位置或关键字。指定查询信号表达式的实际时刻，传整数纳秒且不得早于已提交时间组；不接受None，不产生新驱动点。|
|`continuous`|bool|否|True|仅关键字。是否按连续持有状态求值；False用于真实记录更新，不额外把边界当作新样本。|
|`unobserved`|set[str] &#124; None|否|None|仅关键字。可选的可写别名集合，仅记录此刻求值实际访问而尚未有观测的输入。|

#### 返回说明

(ScalarValue, 下一次可能改变已知结果的实际截止或None)。不提交组、不改变驱动游标，不制造报文，也不保存查询轨迹。

#### 异常说明

时间/状态/预算/数值错误；失败后仅可关闭，费用释放失败仍保原责任。

源码：[`src/chronaxis/execution/driver_expression.py:480`](../../../src/chronaxis/execution/driver_expression.py#L480)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-evaluate_point_right"></a>
### `DriverExpression.evaluate_point_right`

一次取得规则需要的点值、右侧保持值及右侧截止。

```python
DriverExpression.evaluate_point_right(time_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。查询时刻纳秒，不得早于已提交组。仅供无where表达式使用。|

#### 返回说明

(点值ScalarValue, 右侧值ScalarValue, 截止int或None)，依次等于evaluate_at(time_ns, continuous=False)[0]和evaluate_at(time_ns)。

#### 异常说明

where表达式ValueError；其余与evaluate_at相同，失败后仅可关闭。做法: 点视图和右侧视图只在某依赖来源恰好在time_ns结束时不同；其余时刻两者的上下文完全相同，只求值一次。

返回类型：tuple。

源码：[`src/chronaxis/execution/driver_expression.py:527`](../../../src/chronaxis/execution/driver_expression.py#L527)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DriverExpression-close"></a>
### `DriverExpression.close`

释放自有树/费用，借用state保持原所有者负责。

```python
DriverExpression.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

释放失败可重试。

源码：[`src/chronaxis/execution/driver_expression.py:549`](../../../src/chronaxis/execution/driver_expression.py#L549)（行号对应 Chronaxis 0.6.0 源码）。
