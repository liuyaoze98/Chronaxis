# `chronaxis.execution.record_value_history`

只为需要回看范围的消费者保存计算值，一份实际时间和必要有效截止。

同一表达式/条件/驱动可共享此文件。最后一点留在内存，便于非驱动失效更新
它的截止；其余记录定长保存，可二分定位而无需全量核验或JSON重建。
按列驱动（PERF-COL-01阶段C）用append_columns一次写入一批点、用column_blocks按块读出一段范围；
文件里的记录格式与逐点入口相同，两种入口可以混用。
改写报文时（CAN-TOOLS-04/D2）用read_columns按下标读出一段，各种值类型都可以。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)

## 对象导航

|对象|用途|
|---|---|
|[`RecordValueHistory`](#api-RecordValueHistory)|拥有单个必要临时文件和最后一个计算点；没有原帧、原文或第二时间轴。|
|[`RecordValueHistory.__init__`](#api-RecordValueHistory-__init__)|预付有限读写状态，不立即建文件。|
|[`RecordValueHistory.count`](#api-RecordValueHistory-count)|含内存末点的记录数。|
|[`RecordValueHistory.last_time`](#api-RecordValueHistory-last_time)|最后真实驱动时刻。|
|[`RecordValueHistory._open`](#api-RecordValueHistory-_open)|拒绝失败/关闭后使用。|
|[`RecordValueHistory.append`](#api-RecordValueHistory-append)|写前一点并留下新点；输入是本执行器已验证的求值结果。|
|[`RecordValueHistory._store_last`](#api-RecordValueHistory-_store_last)|把留在内存的最后一点写入文件；没有时不做事。|
|[`RecordValueHistory.append_columns`](#api-RecordValueHistory-append_columns)|按列追加一批点；文件内容和留在内存的末点与把这些点依次交给append、其间穿插expire_at相同。|
|[`RecordValueHistory.column_blocks`](#api-RecordValueHistory-column_blocks)|按rows的同一范围规则，把范围两侧及其中的记录分块读成数组。|
|[`RecordValueHistory._blocks`](#api-RecordValueHistory-_blocks)|column_blocks的实际读取。|
|[`RecordValueHistory._blocks.single`](#api-RecordValueHistory-_blocks-single)|把一个标量和截止做成长度为1的五个数组。|
|[`RecordValueHistory.read_columns`](#api-RecordValueHistory-read_columns)|按下标读出一段记录的时间、值与失效时刻，各种值类型都可以；不读条件与样本更新标志。|
|[`RecordValueHistory.expire_at`](#api-RecordValueHistory-expire_at)|非驱动失效只裁最后点，不添加假记录。|
|[`RecordValueHistory.at`](#api-RecordValueHistory-at)|读取一个实际记录，不全量扫描。|
|[`RecordValueHistory.lower`](#api-RecordValueHistory-lower)|二分首个不早于time_ns的索引。|
|[`RecordValueHistory.rows`](#api-RecordValueHistory-rows)|只借出范围两侧及其中的记录，保留裁剪分母。|
|[`RecordValueHistory.closed`](#api-RecordValueHistory-closed)|返回自有资源关闭状态。|
|[`RecordValueHistory.close`](#api-RecordValueHistory-close)|关闭必要文件并退款，不碰原输入。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from struct import Struct
from tempfile import TemporaryFile
from ..core.numeric import ScalarValue
from ..core.types import SignalDType as D, QualityFlag as Q
from ..results.errors import ResultClosedError
from ..results.spool import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.budget import _close_file_handle
```

</details>

<a id="api-RecordValueHistory"></a>
## `RecordValueHistory`

拥有单个必要临时文件和最后一个计算点；没有原帧、原文或第二时间轴。

```python
RecordValueHistory(budget, path, dtype, conditioned=False, *, sample_updates=False, labels=())
```


源码：[`src/chronaxis/execution/record_value_history.py:19`](../../../src/chronaxis/execution/record_value_history.py#L19)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-__init__"></a>
### `RecordValueHistory.__init__`

预付有限读写状态，不立即建文件。

```python
RecordValueHistory.__init__(budget, path, dtype, conditioned=False, *, sample_updates=False, labels=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|ResourceBudget|是|无|位置或关键字。本次分析共享的资源用量记录；新对象先预约所需内存和磁盘额度，关闭时归还自己的内存费用。|
|`path`|str &#124; Path|是|无|位置或关键字。本次任务专用路径；只操作本次登记的资源，不能指向原始输入或历史项目目录。|
|`dtype`|SignalDType|是|无|位置或关键字。计算值的数据类型；决定整数范围、浮点计算或枚举处理，不得隐式转float丢失整数精度。|
|`conditioned`|bool|否|False|位置或关键字。是否同时保存和处理筛选条件；False时不创建无用条件列或条件历史。|
|`sample_updates`|bool|否|False|仅关键字。是否额外保存真实样本更新标志；仅样本统计或select回读需要时开启。|
|`labels`|tuple[str, ...]|否|()|仅关键字。ENUM类型共享的合法标签表；历史中只保存索引，不逐行复制标签表。|

#### 返回说明

owner。

#### 异常说明

原构造错。

源码：[`src/chronaxis/execution/record_value_history.py:22`](../../../src/chronaxis/execution/record_value_history.py#L22)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-count"></a>
### `RecordValueHistory.count`

含内存末点的记录数。

```python
RecordValueHistory.count
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_value_history.py:55`](../../../src/chronaxis/execution/record_value_history.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-last_time"></a>
### `RecordValueHistory.last_time`

最后真实驱动时刻。

```python
RecordValueHistory.last_time
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_value_history.py:60`](../../../src/chronaxis/execution/record_value_history.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-_open"></a>
### `RecordValueHistory._open`

拒绝失败/关闭后使用。

```python
RecordValueHistory._open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/record_value_history.py:64`](../../../src/chronaxis/execution/record_value_history.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-append"></a>
### `RecordValueHistory.append`

写前一点并留下新点；输入是本执行器已验证的求值结果。

```python
RecordValueHistory.append(row, condition=None, *, actual_update=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|tuple[int, [ScalarValue](chronaxis.core.scalar.md#api-ScalarValue), int &#124; None]|是|无|位置或关键字。当前计算点的实际纳秒时刻、值以及实际有效截止；必须按递增时刻提交。|
|`condition`|tuple[int, [ScalarValue](chronaxis.core.scalar.md#api-ScalarValue), int &#124; None] &#124; None|否|None|位置或关键字。对应条件点的实际时刻、布尔值及有效截止；None表示没有外部条件。|
|`actual_update`|bool|否|False|仅关键字。该点是否由真实值记录更新产生；False的条件/失效边界不计作新样本。|

#### 返回说明

None。

#### 异常说明

顺序/短写/预算错误，失败后只能清理。

源码：[`src/chronaxis/execution/record_value_history.py:69`](../../../src/chronaxis/execution/record_value_history.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-_store_last"></a>
### `RecordValueHistory._store_last`

把留在内存的最后一点写入文件；没有时不做事。

```python
RecordValueHistory._store_last()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

短写或预算错误。

源码：[`src/chronaxis/execution/record_value_history.py:88`](../../../src/chronaxis/execution/record_value_history.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-append_columns"></a>
### `RecordValueHistory.append_columns`

按列追加一批点；文件内容和留在内存的末点与把这些点依次交给append、其间穿插expire_at相同。

```python
RecordValueHistory.append_columns(times, value, last, *, condition=None, updates=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|numpy.ndarray|是|无|位置或关键字。本批各点的时间，严格递增的int64数组，且晚于已有末点。|
|`value`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray]|是|无|位置或关键字。数值的五个等长数组(valid, quality, values, has_deadline, deadlines)；quality在有效处为0，截止已并入各点之后、下一点之前的失效通知。|
|`last`|tuple|是|无|位置或关键字。本批最后一点的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止[, 真实更新])；留在内存，之后的expire_at照常作用于它。|
|`condition`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray] &#124; None|否|None|仅关键字。条件的同形五个数组，values为bool；须与构造时的条件开关一致，没有条件时为None。|
|`updates`|numpy.ndarray &#124; None|否|None|仅关键字。各点“是否真实更新”的bool数组；须与构造时的样本更新开关一致，不记时为None。|

#### 返回说明

None。

#### 异常说明

ValueError为值类型不支持按列、开关不一致或时间不递增；短写、预算错误；失败后只能清理。

源码：[`src/chronaxis/execution/record_value_history.py:108`](../../../src/chronaxis/execution/record_value_history.py#L108)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-column_blocks"></a>
### `RecordValueHistory.column_blocks`

按rows的同一范围规则，把范围两侧及其中的记录分块读成数组。

```python
RecordValueHistory.column_blocks(start_ns, end_ns, limit=65536)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。范围的实际起点，纳秒。|
|`end_ns`|int|是|无|位置或关键字。范围的实际终点，纳秒。|
|`limit`|int|否|65536|位置或关键字。limit为每块最多的记录数（正int）。|

#### 返回说明

迭代器，每项为(times, value, condition, last)：times为int64数组；value、condition为(valid, quality, values, has_deadline, deadlines)五个数组，无条件时condition为None；last为本块最后一条记录的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止)。值类型不支持按列、或范围内有带部分标记的记录时返回None，调用方改用rows。

#### 异常说明

原读取错误；limit不合法时ValueError。不读样本更新标志：需要它的统计走逐点入口。

源码：[`src/chronaxis/execution/record_value_history.py:159`](../../../src/chronaxis/execution/record_value_history.py#L159)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-_blocks"></a>
### `RecordValueHistory._blocks`

column_blocks的实际读取。

```python
RecordValueHistory._blocks(first, last, limit)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int|是|无|位置或关键字。首条记录的下标（含）。|
|`last`|int|是|无|位置或关键字。末条记录的下标（含）。|
|`limit`|int|是|无|位置或关键字。每块最多的记录数。|

#### 返回说明

生成器。

#### 异常说明

短读或带部分标记的记录。

源码：[`src/chronaxis/execution/record_value_history.py:186`](../../../src/chronaxis/execution/record_value_history.py#L186)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-_blocks-single"></a>
### `RecordValueHistory._blocks.single`

把一个标量和截止做成长度为1的五个数组。

```python
RecordValueHistory._blocks.single(scalar, deadline)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scalar`|[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)|是|无|位置或关键字。留在内存的末点的一个标量：数值或条件各调用一次。|
|`deadline`|int &#124; None|是|无|位置或关键字。这个标量的截止；没有时为None。|

#### 返回说明

tuple。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_value_history.py:210`](../../../src/chronaxis/execution/record_value_history.py#L210)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-read_columns"></a>
### `RecordValueHistory.read_columns`

按下标读出一段记录的时间、值与失效时刻，各种值类型都可以；不读条件与样本更新标志。

```python
RecordValueHistory.read_columns(first: int, stop: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int|是|无|位置或关键字。第一条记录的下标；stop (int): 最后一条之后的下标，first小于stop，都在记录数以内。|
|`stop`|int|是|无|位置或关键字。stop (int): 最后一条之后的下标，first小于stop，都在记录数以内。|

#### 返回说明

(时间int64; 值，float64、int64、uint64或bool，枚举为文字在labels里的序号int64，无效处为0; 有效bool;失效时刻int64，没有时为int64最大值)四个等长数组。

#### 异常说明

IndexError为下标越界；ValueError为文件短读；已关闭或失败时ResultClosedError。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_value_history.py:225`](../../../src/chronaxis/execution/record_value_history.py#L225)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-expire_at"></a>
### `RecordValueHistory.expire_at`

非驱动失效只裁最后点，不添加假记录。

```python
RecordValueHistory.expire_at(time_ns, *, condition=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|
|`condition`|bool|否|False|仅关键字。是否操作条件列的有效截止；False操作数值列，True操作条件列。|

#### 返回说明

None。

#### 异常说明

时间回退。

源码：[`src/chronaxis/execution/record_value_history.py:258`](../../../src/chronaxis/execution/record_value_history.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-at"></a>
### `RecordValueHistory.at`

读取一个实际记录，不全量扫描。

```python
RecordValueHistory.at(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。当前内部序列的记录索引；读取时检查范围，不把越界当作空输入。|

#### 返回说明

点及条件五元组。

#### 异常说明

越界/短读。

源码：[`src/chronaxis/execution/record_value_history.py:269`](../../../src/chronaxis/execution/record_value_history.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-lower"></a>
### `RecordValueHistory.lower`

二分首个不早于time_ns的索引。

```python
RecordValueHistory.lower(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。本次操作对应的实际时刻，单位纳秒；必须按输入的单调顺序推进，不是累计的固定周期数。|

#### 返回说明

int。

#### 异常说明

原读取错。

源码：[`src/chronaxis/execution/record_value_history.py:292`](../../../src/chronaxis/execution/record_value_history.py#L292)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-rows"></a>
### `RecordValueHistory.rows`

只借出范围两侧及其中的记录，保留裁剪分母。

```python
RecordValueHistory.rows(start_ns, end_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。本次查询或计算的实际开始时刻，单位纳秒。|
|`end_ns`|int|是|无|位置或关键字。本次查询或计算的实际结束时刻，单位纳秒；按具体函数保留必要右端点供半开范围计算。|

#### 返回说明

迭代器。

#### 异常说明

原读取错。

源码：[`src/chronaxis/execution/record_value_history.py:303`](../../../src/chronaxis/execution/record_value_history.py#L303)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-closed"></a>
### `RecordValueHistory.closed`

返回自有资源关闭状态。

```python
RecordValueHistory.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_value_history.py:316`](../../../src/chronaxis/execution/record_value_history.py#L316)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordValueHistory-close"></a>
### `RecordValueHistory.close`

关闭必要文件并退款，不碰原输入。

```python
RecordValueHistory.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原关闭错，可重试。

源码：[`src/chronaxis/execution/record_value_history.py:320`](../../../src/chronaxis/execution/record_value_history.py#L320)（行号对应 Chronaxis 0.7.0 源码）。
