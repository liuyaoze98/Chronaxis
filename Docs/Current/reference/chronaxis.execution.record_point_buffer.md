# `chronaxis.execution.record_point_buffer`

共享有限驱动点的接收与失效处理，不执行数值统计或创建历史。

积分和时间统计沿用同一同一时刻/递增/条件门槛，具体owner负责预付缓冲费用并实现_flush。
该内部基类不能独立构造使用；没有独立预算或第二份输入缓冲。
按列入口consume_columns（PERF-COL-01阶段B）一次接收一批驱动点的数组：通用的检查和“接上留下的左端点”
在这里做，各区间怎样累计由具体owner的_accept_columns实现；owner用accepts_columns声明自己是否支持。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)

## 对象导航

|对象|用途|
|---|---|
|[`RecordPointBuffer`](#api-RecordPointBuffer)|复用一份有限点缓冲，子类初始化字段并拥有数值状态及关闭过程。|
|[`RecordPointBuffer._require_open`](#api-RecordPointBuffer-_require_open)|失败/清理/关闭后拒绝读取与推进。|
|[`RecordPointBuffer.consume`](#api-RecordPointBuffer-consume)|接收已按所选驱动求值的有限点，不先截掉窗口两侧记录。|
|[`RecordPointBuffer._append_validated`](#api-RecordPointBuffer-_append_validated)|内部可信入口：追加一个无条件驱动点，等价于consume(((time, value, deadline),))。|
|[`RecordPointBuffer._row_columns`](#api-RecordPointBuffer-_row_columns)|把缓冲区里的一个标量和它的截止拆成按列入口使用的五项。|
|[`RecordPointBuffer.consume_columns`](#api-RecordPointBuffer-consume_columns)|按列接收一批驱动点；累计结果与把同样的点依次交给consume相同（PERF-COL-01阶段B）。|
|[`RecordPointBuffer.expire_at`](#api-RecordPointBuffer-expire_at)|依赖中途失效时截断最后待结算驱动点，不新增驱动点或补计周期。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.numeric import ScalarValue
from ..core.types import SignalDType as D
from ..results.budget import _reserve_owned_ram, _release_owned_ram
from ..results.errors import ResultClosedError
from ..timebase.conversion import require_int64_ns
```

</details>

<a id="api-RecordPointBuffer"></a>
## `RecordPointBuffer`

复用一份有限点缓冲，子类初始化字段并拥有数值状态及关闭过程。

```python
class RecordPointBuffer
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`accepts_columns`|类属性|类成员，不作为构造参数填写|False|子类支持按列入口时用同名属性覆盖；默认不支持，调用方须走consume。|

源码：[`src/chronaxis/execution/record_point_buffer.py:18`](../../../src/chronaxis/execution/record_point_buffer.py#L18)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-_require_open"></a>
### `RecordPointBuffer._require_open`

失败/清理/关闭后拒绝读取与推进。

```python
RecordPointBuffer._require_open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/record_point_buffer.py:24`](../../../src/chronaxis/execution/record_point_buffer.py#L24)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-consume"></a>
### `RecordPointBuffer.consume`

接收已按所选驱动求值的有限点，不先截掉窗口两侧记录。

```python
RecordPointBuffer.consume(rows, *, conditions=None, condition_valid_until_ns=None, actual_value_updates=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|Sequence[tuple]|是|无|位置或关键字。有限计算点序列：实际时刻、ScalarValue、数值实际截止、条件ScalarValue及其实际截止；样本统计另附真实更新标志。|
|`conditions`|Sequence[tuple[int, [ScalarValue](chronaxis.core.scalar.md#api-ScalarValue), int &#124; None]] &#124; None|否|None|仅关键字。与值点对应的条件记录，分别含实际时间、布尔值及实际截止；None表示无外部条件。|
|`condition_valid_until_ns`|Sequence[int &#124; None] &#124; None|否|None|仅关键字。各筛选条件的真实有效截止，单位纳秒；条件未知不能当作False或补零。|
|`actual_value_updates`|tuple[bool, ...] &#124; None|否|None|仅关键字。逐点真实值更新标志；用于样本统计排除条件变化和有效期边界。None不额外附加样本标志。|

#### 返回说明

None。

#### 异常说明

类型、时间倒退/同一时刻、预算/取消；任何错误后不交付前缀结果。

#### 约束说明

上游处理同一时刻、条件及TTL；无效值必须传入，不能跳过后连接有效值。

源码：[`src/chronaxis/execution/record_point_buffer.py:29`](../../../src/chronaxis/execution/record_point_buffer.py#L29)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-_append_validated"></a>
### `RecordPointBuffer._append_validated`

内部可信入口：追加一个无条件驱动点，等价于consume(((time, value, deadline),))。

```python
RecordPointBuffer._append_validated(time, value, deadline)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time`|int|是|无|位置或关键字。已经由读取协议核验的原生int、int64范围纳秒；必须比上次驱动点严格递增，同一时刻记录应先按既有规则归组。|
|`value`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。本统计dtype对应的ScalarValue，数值、有效性与质量已在上游构造；仅供无条件驱动点入口使用。|
|`deadline`|int &#124; None|是|无|位置或关键字。可选的int64纳秒有效截止；None表示没有单独的截止时刻。与(time, value)一同进入现有缓冲，不额外生成驱动点。|

#### 返回说明

None。

#### 异常说明

时间非递增、预算/取消；任何错误后与consume相同地标记失败。

源码：[`src/chronaxis/execution/record_point_buffer.py:87`](../../../src/chronaxis/execution/record_point_buffer.py#L87)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-_row_columns"></a>
### `RecordPointBuffer._row_columns`

把缓冲区里的一个标量和它的截止拆成按列入口使用的五项。

```python
RecordPointBuffer._row_columns(scalar, deadline)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scalar`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。缓冲区里的一个数值或BOOL标量。|
|`deadline`|int &#124; None|是|无|位置或关键字。它的截止；没有时为None。|

#### 返回说明

(是否有效, 无效原因位, 取值, 是否有截止, 截止)；无效时取值为0。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_point_buffer.py:112`](../../../src/chronaxis/execution/record_point_buffer.py#L112)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-consume_columns"></a>
### `RecordPointBuffer.consume_columns`

按列接收一批驱动点；累计结果与把同样的点依次交给consume相同（PERF-COL-01阶段B）。

```python
RecordPointBuffer.consume_columns(times, value, last, *, condition=None, updates: 'np.ndarray | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|numpy.ndarray|是|无|位置或关键字。本批各点的时间，int64数组，严格递增且晚于已接收的末点。|
|`value`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]|是|无|位置或关键字。数值的五个等长数组(valid, quality, values, has_deadline, deadlines)；截止已并入本批内其后的失效通知。|
|`last`|tuple|是|无|位置或关键字。本批最后一个点的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止)；它留在缓冲区作下一批的左端点，其截止不含之后的失效通知。|
|`condition`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray] &#124; None|否|None|仅关键字。条件的同形五个数组，values为bool数组；没有条件时为None。|
|`updates`|np.ndarray &#124; None|否|None|仅关键字。须与构造时是否带条件一致。     updates为None，或与times等长的bool数组：各驱动点是否有依赖的真实更新（样本类统计用，     与consume的actual_value_updates同义）|

#### 返回说明

None。

#### 异常说明

ResultClosedError为已关闭或已结束；ValueError为本owner不支持按列入口、条件与构造不一致、时间不递增或跨度过大；预算与累计的原错误；任何错误后与consume相同地标记失败。做法：把缓冲区里留下的左端点接在本批之前，交给owner的_accept_columns对相邻两点之间的每个区间按参考核的同一套规则累计；然后只把本批最后一个点留在缓冲区。各项时长是整数相加、数值项按原顺序进入同一个累计状态，所以与逐点分批结算的结果相同。

源码：[`src/chronaxis/execution/record_point_buffer.py:121`](../../../src/chronaxis/execution/record_point_buffer.py#L121)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-RecordPointBuffer-expire_at"></a>
### `RecordPointBuffer.expire_at`

依赖中途失效时截断最后待结算驱动点，不新增驱动点或补计周期。

```python
RecordPointBuffer.expire_at(time_ns, *, condition=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int &#124; None|是|无|位置或关键字。指定依赖失效的实际时刻，传已按时间顺序处理的整数纳秒；必须在下一驱动点前通知，不接受None。|
|`condition`|bool|否|False|仅关键字。是否操作条件列的有效截止；False操作数值列，True操作条件列。|

#### 返回说明

None。

#### 异常说明

非法/回退时间或对象关闭失败；调用方必须在下一驱动点进入前通知。

源码：[`src/chronaxis/execution/record_point_buffer.py:208`](../../../src/chronaxis/execution/record_point_buffer.py#L208)（行号对应 Chronaxis 0.6.0 源码）。
