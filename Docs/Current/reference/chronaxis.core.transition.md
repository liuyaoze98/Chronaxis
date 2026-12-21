# `chronaxis.core.transition`

检测从一个状态严格跳到另一个状态，并可要求跳转前后各保持一段时间。

输入是同一会话中按时间严格递增、同一时刻成对的两组ConditionTick：起始条件与目标条件。
“处于起始状态”指起始条件为真且目标条件为假；“跳转时刻”是目标条件由假变真的那一刻，
并且紧挨着的前一段时间处于起始状态。中间出现过别的情况（两个条件都不成立、
任一条件未知）就不算；因此信号过期后再恢复不算跳转。
两个保持时长都为0时输出点事件；否则输出一段[跳转时刻-前, 跳转时刻+后)的活动。
这是有界的有序状态转换，不读取来源、不保留全量历史，两套计算后端共用同一实现。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[T](chronaxis.core.types.md#api-Truth)、[TemporalRule](chronaxis.core.temporal.md#api-TemporalRule)

## 对象导航

|对象|用途|
|---|---|
|[`TransitionSpec`](#api-TransitionSpec)|保存跳转规则的两个最短保持时长，以及哪一侧的状态是“无报文”。|
|[`TransitionSpec.__post_init__`](#api-TransitionSpec-__post_init__)|检查时长非负、无报文至多一侧。|
|[`TransitionSpec.segment`](#api-TransitionSpec-segment)|结果是不是一段。|
|[`_side`](#api-_side)|把一侧的条件点读成“这一侧的状态是否成立”。|
|[`_side.missing`](#api-_side-missing)|单个状态的换算。|
|[`TransitionDetector`](#api-TransitionDetector)|为单条跳转规则保存“起始状态从何时起一直成立”和至多一次待确认的跳转；批次边界不重置。|
|[`TransitionDetector.__init__`](#api-TransitionDetector-__init__)|建立独立的跳转状态。|
|[`TransitionDetector.next_deadline_ns`](#api-TransitionDetector-next_deadline_ns)|待确认跳转的保持到期时刻，供时间线在没有新更新时也推进到这一刻。|
|[`TransitionDetector._emit`](#api-TransitionDetector-_emit)|写出一次已经满足全部条件的跳转。|
|[`TransitionDetector._advance`](#api-TransitionDetector-_advance)|推进一个完整时间组。|
|[`TransitionDetector.push`](#api-TransitionDetector-push)|消费同域、同一时刻、完整的起始/目标条件批。|
|[`TransitionDetector.drain_events`](#api-TransitionDetector-drain_events)|转交当前输出，不清跳转状态。|
|[`TransitionDetector.finish`](#api-TransitionDetector-finish)|仅在已收到真实末组后封闭。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from .temporal import ConditionTick, TemporalRule, make_event
from .temporal_reference import require_batch, require_detector
from .types import QualityFlag as Q, Truth as T
from ..timebase.conversion import require_int64_ns
```

</details>

<a id="api-TransitionSpec"></a>
## `TransitionSpec`

保存跳转规则的两个最短保持时长，以及哪一侧的状态是“无报文”。

两个时长都是非负纳秒，0表示不设门槛。from_no_data、to_no_data是信号名称或None：
填了名称的一侧，状态不是用户写的条件，而是“这个信号过了有效期还没有新的更新”。
两侧不能同时是无报文。对象不可变，只保存配置，不保存检测状态。

```python
class TransitionSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`from_minimum_ns`|int|否|0|跳转前起始状态至少连续保持的纳秒数。|
|`to_minimum_ns`|int|否|0|跳转后目标状态至少连续保持的纳秒数。|
|`from_no_data`|str &#124; None|否|None|起始状态为“无报文”时的信号名称。|
|`to_no_data`|str &#124; None|否|None|目标状态为“无报文”时的信号名称。|

源码：[`src/chronaxis/core/transition.py:20`](../../../src/chronaxis/core/transition.py#L20)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionSpec-__post_init__"></a>
### `TransitionSpec.__post_init__`

检查时长非负、无报文至多一侧。

```python
TransitionSpec.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

类型或取值错误。

源码：[`src/chronaxis/core/transition.py:33`](../../../src/chronaxis/core/transition.py#L33)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionSpec-segment"></a>
### `TransitionSpec.segment`

结果是不是一段。

```python
TransitionSpec.segment: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

任一保持时长大于0时为True，否则结果是一个时刻。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/core/transition.py:48`](../../../src/chronaxis/core/transition.py#L48)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_side"></a>
## `_side`

把一侧的条件点读成“这一侧的状态是否成立”。

```python
_side(tick: ConditionTick, no_data: bool) -> tuple[T, T]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tick`|[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)|是|无|位置或关键字。tick为这一侧的条件点；no_data为True时该侧是“无报文”，tick来自信号的有值条件（有值为真，没有值为未知）。|
|`no_data`|bool|是|无|位置或关键字。no_data为True时该侧是“无报文”，tick来自信号的有值条件（有值为真，没有值为未知）。|

### 返回说明

(这一刻的状态, 从这一刻到下一刻的状态)。普通一侧原样返回条件点的两个状态。无报文一侧：信号有值时为假；因为过了有效期而没有值时为真；其余没有值的情况（从未有过观测、观测已结束、这一刻来的更新本身无效）都是未知。

### 异常说明

无。

返回类型：tuple[[T](chronaxis.core.types.md#api-Truth), [T](chronaxis.core.types.md#api-Truth)]。

源码：[`src/chronaxis/core/transition.py:53`](../../../src/chronaxis/core/transition.py#L53)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_side-missing"></a>
### `_side.missing`

单个状态的换算。

```python
_side.missing(state: T, quality: Q, real_update: bool) -> T
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`state`|[T](chronaxis.core.types.md#api-Truth)|是|无|位置或关键字。state为有值条件的状态|
|`quality`|[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)|是|无|位置或关键字。quality为未知的原因|
|`real_update`|bool|是|无|位置或关键字。real_update为未知是否由这次实际更新造成。|

#### 返回说明

无报文是否成立。

#### 异常说明

无。

返回类型：[T](chronaxis.core.types.md#api-Truth)。

源码：[`src/chronaxis/core/transition.py:65`](../../../src/chronaxis/core/transition.py#L65)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector"></a>
## `TransitionDetector`

为单条跳转规则保存“起始状态从何时起一直成立”和至多一次待确认的跳转；批次边界不重置。

每个时间组同时收到起始、目标两路条件点。处理次序固定：先结算到期的待确认跳转，
再判断这一刻是否发生新的跳转，最后更新起始状态的保持起点。
结果在写出时全部时间都已确定：点事件或状态为closed的活动；不满足条件时不写任何事件。
unconfirmed记录“记录结束时还有一次跳转没等到保持够”，供运行摘要说明观测不足。
source_refs在构造时固定，输出可drain移交，未移交事件才留在实例中。

```python
TransitionDetector(rule: TemporalRule, start_ns: int, end_ns: int, spec: TransitionSpec, source_refs: tuple=(), *, backend: str='reference', record_clock: bool=False)
```


源码：[`src/chronaxis/core/transition.py:79`](../../../src/chronaxis/core/transition.py#L79)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-__init__"></a>
### `TransitionDetector.__init__`

建立独立的跳转状态。

```python
TransitionDetector.__init__(rule: TemporalRule, start_ns: int, end_ns: int, spec: TransitionSpec, source_refs: tuple=(), *, backend: str='reference', record_clock: bool=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|[TemporalRule](chronaxis.core.temporal.md#api-TemporalRule)|是|无|位置或关键字。rule为TemporalRule，结果是时刻时类型须为rising_edge，是一段时须为门槛0的condition_duration|
|`start_ns`|int|是|无|位置或关键字。start_ns为会话域的起点纳秒|
|`end_ns`|int|是|无|位置或关键字。end_ns为会话域的终点纳秒|
|`spec`|[TransitionSpec](chronaxis.core.transition.md#api-TransitionSpec)|是|无|位置或关键字。spec为TransitionSpec|
|`source_refs`|tuple|否|()|位置或关键字。source_refs为真实依赖引用|
|`backend`|str|否|'reference'|仅关键字。backend只接受reference/numpy（状态算法没有数值后端分叉）|
|`record_clock`|bool|否|False|仅关键字。record_clock必须为False。|

#### 返回说明

None；初始化实例状态。

#### 异常说明

规则、范围或参数错误。

源码：[`src/chronaxis/core/transition.py:89`](../../../src/chronaxis/core/transition.py#L89)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-next_deadline_ns"></a>
### `TransitionDetector.next_deadline_ns`

待确认跳转的保持到期时刻，供时间线在没有新更新时也推进到这一刻。

```python
TransitionDetector.next_deadline_ns: int | None
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

域内的到期纳秒；没有待确认跳转或到期在会话终点之后时为None。

#### 异常说明

无。

返回类型：int &#124; None。

源码：[`src/chronaxis/core/transition.py:122`](../../../src/chronaxis/core/transition.py#L122)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-_emit"></a>
### `TransitionDetector._emit`

写出一次已经满足全部条件的跳转。

```python
TransitionDetector._emit(jump_ns: int, start_ns: int, diagnostic: Q) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`jump_ns`|int|是|无|位置或关键字。jump_ns为跳转时刻|
|`start_ns`|int|是|无|位置或关键字。start_ns为结果起点（跳转时刻减前面的保持时长）|
|`diagnostic`|[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)|是|无|位置或关键字。diagnostic为依赖诊断。|

#### 返回说明

None。结果是时刻时写点事件；是一段时写[起点, 跳转时刻+后面的保持时长)，开始与确认同为起点。

#### 异常说明

事件结构错误原样传播。

返回类型：None。

源码：[`src/chronaxis/core/transition.py:132`](../../../src/chronaxis/core/transition.py#L132)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-_advance"></a>
### `TransitionDetector._advance`

推进一个完整时间组。

```python
TransitionDetector._advance(start: ConditionTick, target: ConditionTick) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)|是|无|位置或关键字。start为这一刻的起始条件点|
|`target`|[ConditionTick](chronaxis.core.temporal.md#api-ConditionTick)|是|无|位置或关键字。target为同一时刻的目标条件点。|

#### 返回说明

None。

#### 异常说明

输出构造错误。

#### 边界说明

保持时长都是“至少”，到期时刻恰好等于当前时刻时先确认、再看这一刻的状态；会话终点不能证明之后还保持，终点处未到期的待确认跳转作废并记为观测不足。

返回类型：None。

源码：[`src/chronaxis/core/transition.py:146`](../../../src/chronaxis/core/transition.py#L146)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-push"></a>
### `TransitionDetector.push`

消费同域、同一时刻、完整的起始/目标条件批。

```python
TransitionDetector.push(ticks: tuple, end_ticks: tuple, *, advances: tuple | None=None) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ticks`|tuple|是|无|位置或关键字。ticks为起始条件的ConditionTick tuple，可以为空；end_ticks为目标条件的ConditionTick tuple，须与ticks逐个同一时刻|
|`end_ticks`|tuple|是|无|位置或关键字。end_ticks为目标条件的ConditionTick tuple，须与ticks逐个同一时刻|
|`advances`|tuple &#124; None|否|None|仅关键字。advances是按周期计时的规则才用的增量，这条规则只按实际时间计，必须为None。|

#### 返回说明

本批新增Event tuple；同时保留到drain。

#### 异常说明

协议、排序或结束后推进错误；输入失败不排序或补齐。

返回类型：tuple。

源码：[`src/chronaxis/core/transition.py:195`](../../../src/chronaxis/core/transition.py#L195)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-drain_events"></a>
### `TransitionDetector.drain_events`

转交当前输出，不清跳转状态。

```python
TransitionDetector.drain_events() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

Event tuple。

#### 异常说明

分配错误。

返回类型：tuple。

源码：[`src/chronaxis/core/transition.py:216`](../../../src/chronaxis/core/transition.py#L216)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TransitionDetector-finish"></a>
### `TransitionDetector.finish`

仅在已收到真实末组后封闭。

```python
TransitionDetector.finish() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

未移交Event tuple。

#### 异常说明

协议错误。

返回类型：tuple。

源码：[`src/chronaxis/core/transition.py:222`](../../../src/chronaxis/core/transition.py#L222)（行号对应 Chronaxis 0.6.0 源码）。
