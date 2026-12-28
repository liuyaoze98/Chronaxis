# `chronaxis.execution.record_edit_values`

分析读取时记下改写报文要用的信号与派生量（outputs.can_frames.edits的from）各时刻的值，写出报文时按分析时间查。

2026-12-22 | [school] liuyaoze。CAN-TOOLS-04/D2，方案见Docs/Plans/CAN-TOOLS-04.md第十五节第38小节。

要解决的问题: 报文在分析读完以后才写出，那时最新值状态里只剩最后一次更新；每一帧要的是它那一刻的值，所以读取时把值随时间的变化记下来。
输入: 计划里的edit_values（from用到的名字编译成的表达式）、会话共享的最新值状态。
输出: 每个名字一个ValueTrack，look按一批帧的分析时间给出有没有有效值与值。
处理步骤:
    1. 每个完整的同一时刻组提交以后，用到的信号有更新的名字求一次值，连同“到什么时候失效”记进一份RecordValueHistory（事件指标用的同一种历史）；
    2. 按列驱动时（column_session）整批算好后按列写入同一份历史，内容与逐组处理相同；
    3. 写出报文时，先找不晚于这一帧的最后一次更新，它有效而且还没有失效就是这一帧的值。
与规则看到的值的关系: 完全相同。表达式、求值核、有效期与同一时刻规则都用规则、计算项的那一套，这一刻的更新算在内；一个来源的记录结束以后，它的信号没有值，
    不看有效期还剩多久（决定第76项）。来源的最后一条记录那一刻仍算在内，所以失效从它之后1纳秒开始。
约束: 只为from用到的名字保存，不重读报文文件；历史在本次工作目录的临时文件里，计入暂存额度，内存里每个名字最多留一段，计入内存额度。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[DriverExpression](chronaxis.execution.driver_expression.md#api-DriverExpression)、[PointProgram](chronaxis.core.expression_point.md#api-PointProgram)、[RecordValueHistory](chronaxis.execution.record_value_history.md#api-RecordValueHistory)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)

## 对象导航

|对象|用途|
|---|---|
|[`ConstantTrack`](#api-ConstantTrack)|不依赖任何信号的派生量（例如expr: 5）：任何时刻都是同一个值。|
|[`ConstantTrack.__init__`](#api-ConstantTrack-__init__)|算出这个值。|
|[`ConstantTrack.look`](#api-ConstantTrack-look)|给出各时刻的值。|
|[`ValueTrack`](#api-ValueTrack)|一个名字随时间的值：表达式、历史，与查值时读入的一段历史。|
|[`ValueTrack.__init__`](#api-ValueTrack-__init__)|登记表达式与历史。|
|[`ValueTrack.look`](#api-ValueTrack-look)|查各时刻的值：不晚于它的最后一次更新，有效而且还没有失效。|
|[`ValueTrack._inside`](#api-ValueTrack-_inside)|哪些时刻归手头这一段管。|
|[`ValueTrack._load`](#api-ValueTrack-_load)|读入含某一时刻的一段历史。|
|[`RecordEditValues`](#api-RecordEditValues)|拥有from用到的各个名字的表达式与历史；计划与最新值状态为借用。|
|[`RecordEditValues.__init__`](#api-RecordEditValues-__init__)|为计划里的每个名字建立求值表达式与历史。|
|[`RecordEditValues._new`](#api-RecordEditValues-_new)|建一个子资源并先记下来，后面的构造失败时也能关闭它。|
|[`RecordEditValues.tracks`](#api-RecordEditValues-tracks)|各个名字的取值对象，交给results.frame_edit.FrameEditSet。|
|[`RecordEditValues.live`](#api-RecordEditValues-live)|要随读取记录的各项（常量除外），按列驱动用。|
|[`RecordEditValues.observe_ends`](#api-RecordEditValues-observe_ends)|有来源读完时，把用到它的各个名字的最后一个值截到这个来源的记录结束为止。|
|[`RecordEditValues.observe_group`](#api-RecordEditValues-observe_group)|一个同一时刻组提交到最新值状态以后，记下用到的信号有更新的各个名字的值。|
|[`RecordEditValues.closed`](#api-RecordEditValues-closed)|是否已关闭。|
|[`RecordEditValues.close`](#api-RecordEditValues-close)|关闭各份历史与表达式并退回额度；失败时留下未关闭的，可以再关一次。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.expression_point import PointProgram
from ..core.lookup import pack_requested_lookups
from ..core.types import SignalDType as D
from ..results.budget import _release_owned_ram, _reserve_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from .driver_expression import DriverExpression
from .record_value_history import RecordValueHistory
```

</details>

<a id="api-ConstantTrack"></a>
## `ConstantTrack`

不依赖任何信号的派生量（例如expr: 5）：任何时刻都是同一个值。

```python
ConstantTrack(expression: 'StaticExpression') -> None
```


源码：[`src/chronaxis/execution/record_edit_values.py:32`](../../../src/chronaxis/execution/record_edit_values.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ConstantTrack-__init__"></a>
### `ConstantTrack.__init__`

算出这个值。

```python
ConstantTrack.__init__(expression: 'StaticExpression') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`expression`|StaticExpression|是|无|位置或关键字。没有依赖的表达式。|

#### 返回说明

None。

#### 异常说明

求值核的原错误。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:35`](../../../src/chronaxis/execution/record_edit_values.py#L35)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ConstantTrack-look"></a>
### `ConstantTrack.look`

给出各时刻的值。

```python
ConstantTrack.look(times: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。分析时间，int64纳秒。|

#### 返回说明

见ValueTrack.look。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_edit_values.py:40`](../../../src/chronaxis/execution/record_edit_values.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueTrack"></a>
## `ValueTrack`

一个名字随时间的值：表达式、历史，与查值时读入的一段历史。

```python
ValueTrack(expression: DriverExpression, history: RecordValueHistory, dtype: D) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('expression', 'history', '_type', '_block', '_begin', '_end')|到哪个时刻为止（不含）：下一段第一条记录的时间；最后一段为None。|

源码：[`src/chronaxis/execution/record_edit_values.py:46`](../../../src/chronaxis/execution/record_edit_values.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueTrack-__init__"></a>
### `ValueTrack.__init__`

登记表达式与历史。

```python
ValueTrack.__init__(expression: DriverExpression, history: RecordValueHistory, dtype: D) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`expression`|[DriverExpression](chronaxis.execution.driver_expression.md#api-DriverExpression)|是|无|位置或关键字。求值用的表达式；history (RecordValueHistory): 它的历史；dtype (D): 值的类型。|
|`history`|[RecordValueHistory](chronaxis.execution.record_value_history.md#api-RecordValueHistory)|是|无|位置或关键字。history (RecordValueHistory): 它的历史|
|`dtype`|[D](chronaxis.core.types.md#api-SignalDType)|是|无|位置或关键字。dtype (D): 值的类型。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:56`](../../../src/chronaxis/execution/record_edit_values.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueTrack-look"></a>
### `ValueTrack.look`

查各时刻的值：不晚于它的最后一次更新，有效而且还没有失效。

```python
ValueTrack.look(times: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。分析时间，int64纳秒，次序任意（一批报文多半从早到晚、离得很近）。|

#### 返回说明

(有没有有效值，bool; 值，float64、int64、uint64，枚举为文字的序号；没有有效值处无意义)，都与times等长。

#### 异常说明

历史已关闭或读取错误。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_edit_values.py:62`](../../../src/chronaxis/execution/record_edit_values.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueTrack-_inside"></a>
### `ValueTrack._inside`

哪些时刻归手头这一段管。

```python
ValueTrack._inside(times: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。分析时间，int64纳秒。|

#### 返回说明

bool数组，与times等长。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/record_edit_values.py:85`](../../../src/chronaxis/execution/record_edit_values.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueTrack-_load"></a>
### `ValueTrack._load`

读入含某一时刻的一段历史。

```python
ValueTrack._load(time_ns: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

None。

#### 异常说明

历史的读取错误。做法: 从不晚于它的最后一条记录起读一段；它早于第一条记录时从头读起。多读一条，用它的时间定下这一段管到什么时候。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:91`](../../../src/chronaxis/execution/record_edit_values.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues"></a>
## `RecordEditValues`

拥有from用到的各个名字的表达式与历史；计划与最新值状态为借用。

```python
RecordEditValues(plan: 'AnalysisPlan', state: 'LatestSignalState | None', budget: 'ResourceBudget', path: 'Path') -> None
```


源码：[`src/chronaxis/execution/record_edit_values.py:107`](../../../src/chronaxis/execution/record_edit_values.py#L107)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-__init__"></a>
### `RecordEditValues.__init__`

为计划里的每个名字建立求值表达式与历史。

```python
RecordEditValues.__init__(plan: 'AnalysisPlan', state: 'LatestSignalState | None', budget: 'ResourceBudget', path: 'Path') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。当前计划，用它的edit_values、derived与执行设置；state (LatestSignalState &#124; None): 会话共享的最新值状态， 全部名字都是常量时可以为None；budget (ResourceBudget): 本次运行的内存与暂存额度；path (Path): 本次工作目录。|
|`state`|LatestSignalState &#124; None|是|无|位置或关键字。state (LatestSignalState &#124; None): 会话共享的最新值状态，     全部名字都是常量时可以为None|
|`budget`|ResourceBudget|是|无|位置或关键字。budget (ResourceBudget): 本次运行的内存与暂存额度|
|`path`|Path|是|无|位置或关键字。path (Path): 本次工作目录。|

#### 返回说明

None。

#### 异常说明

表达式、历史或预算的原构造错误，附record_edit_values_cleanup_owner供会话接管。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:110`](../../../src/chronaxis/execution/record_edit_values.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-_new"></a>
### `RecordEditValues._new`

建一个子资源并先记下来，后面的构造失败时也能关闭它。

```python
RecordEditValues._new(factory: type, recovery: str, *args: object, **options: object) -> object
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`factory`|type|是|无|位置或关键字。要建的类；recovery (str): 它构造失败时在异常上留下未关闭资源的属性名；args (object): 位置参数；options (object): 关键字参数。|
|`recovery`|str|是|无|位置或关键字。recovery (str): 它构造失败时在异常上留下未关闭资源的属性名|
|`args`|object|否|()|可变位置。args (object): 位置参数|
|`options`|object|否|{}|可变关键字。options (object): 关键字参数。|

#### 返回说明

建好的对象。

#### 异常说明

原构造错误。

返回类型：object。

源码：[`src/chronaxis/execution/record_edit_values.py:141`](../../../src/chronaxis/execution/record_edit_values.py#L141)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-tracks"></a>
### `RecordEditValues.tracks`

各个名字的取值对象，交给results.frame_edit.FrameEditSet。

```python
RecordEditValues.tracks: dict
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

{名字: ValueTrack或ConstantTrack}。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/execution/record_edit_values.py:158`](../../../src/chronaxis/execution/record_edit_values.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-live"></a>
### `RecordEditValues.live`

要随读取记录的各项（常量除外），按列驱动用。

```python
RecordEditValues.live: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

ValueTrack元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_edit_values.py:163`](../../../src/chronaxis/execution/record_edit_values.py#L163)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-observe_ends"></a>
### `RecordEditValues.observe_ends`

有来源读完时，把用到它的各个名字的最后一个值截到这个来源的记录结束为止。

```python
RecordEditValues.observe_ends(ends: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ends`|dict|是|无|位置或关键字。来源名→最后一条记录的分析时间纳秒，只含已经读完的来源。|

#### 返回说明

None。

#### 异常说明

求值或预算的原错误。时机: 知道来源读完以后、下一个同一时刻组提交之前；这时已经提交的各组都不晚于各来源的末端，所以只有各份历史的最后一条可能要改。做法: 在当前状态上重新求“到什么时候失效”，结果里已经含新的末端；某个来源结束不一定让整个表达式失去值（where没有用到的一支）。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:167`](../../../src/chronaxis/execution/record_edit_values.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-observe_group"></a>
### `RecordEditValues.observe_group`

一个同一时刻组提交到最新值状态以后，记下用到的信号有更新的各个名字的值。

```python
RecordEditValues.observe_group(time_ns: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。这一组的分析时间纳秒。|

#### 返回说明

None。

#### 异常说明

已关闭时ResultClosedError；求值、写入或预算的原错误。没有更新的名字不记：值与失效时刻都与上一条相同。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:184`](../../../src/chronaxis/execution/record_edit_values.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-closed"></a>
### `RecordEditValues.closed`

是否已关闭。

```python
RecordEditValues.closed: bool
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

源码：[`src/chronaxis/execution/record_edit_values.py:199`](../../../src/chronaxis/execution/record_edit_values.py#L199)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordEditValues-close"></a>
### `RecordEditValues.close`

关闭各份历史与表达式并退回额度；失败时留下未关闭的，可以再关一次。

```python
RecordEditValues.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原关闭错误。

返回类型：None。

源码：[`src/chronaxis/execution/record_edit_values.py:203`](../../../src/chronaxis/execution/record_edit_values.py#L203)（行号对应 Chronaxis 0.7.0 源码）。
