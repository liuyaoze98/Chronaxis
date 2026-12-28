# `chronaxis.execution.serial_time_order`

单进程按时间归并纯BLF分卷：在当前进程逐文件读取，在内存中归并，不起工作进程、不写暂存。

适用于`file_merge: time_order`、实际读取进程为1、全部输入为BLF的来源。每个文件各开一个
按需解码读取器（与工作进程中使用的读取器相同），堆中每个文件只留一条已读记录，
按“时间、文件列表位置、文件内序号”出堆，与ParallelCANDecodeRead的暂存归并排序键相同。
交出的记录与暂存归并经数据块编码再还原后的记录逐字段相同；元数据同样经过一次编码与还原。

与暂存归并的差别：
- 帧数、解码次数和首末时间按已读部分汇总，全部文件读完后与暂存归并相同。纯BLF每个文件内
  参与首末统计的帧都已检查顺序，所以各文件读到首条记录后，最早时间即为全来源最早时间。
- 单个文件读取出错时，按工作进程原有格式“路径: 类型: 原因”报出；多个文件同时有错时，
  按时间交错读取，先报出的可能不是文件列表中最靠前的那一个。
- 读取器直接使用共享预算，不再预付工作进程子账本和每文件8MiB的归并块空间。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)

## 对象导航

|对象|用途|
|---|---|
|[`serial_time_order`](#api-serial_time_order)|判断一个来源是否改用单进程内存归并。|
|[`SerialTimeOrderDecodeRead`](#api-SerialTimeOrderDecodeRead)|拥有逐文件读取器、一个最多每文件一条记录的堆和冻结元数据；文件EOF不结束来源。|
|[`SerialTimeOrderDecodeRead.__init__`](#api-SerialTimeOrderDecodeRead-__init__)|保存冻结文件任务，不读输入。|
|[`SerialTimeOrderDecodeRead.closed`](#api-SerialTimeOrderDecodeRead-closed)|返回实际关闭事实。|
|[`SerialTimeOrderDecodeRead.exhausted`](#api-SerialTimeOrderDecodeRead-exhausted)|返回全部文件读完的事实。|
|[`SerialTimeOrderDecodeRead.worker_process_count`](#api-SerialTimeOrderDecodeRead-worker_process_count)|返回实际启动的读取工作进程数；本类在当前进程读取，恒为0。|
|[`SerialTimeOrderDecodeRead.metadata`](#api-SerialTimeOrderDecodeRead-metadata)|返回同次DBC元数据。|
|[`SerialTimeOrderDecodeRead._file_facts`](#api-SerialTimeOrderDecodeRead-_file_facts)|列出每个文件当前的(帧数, 解码次数, 最早, 最晚)。|
|[`SerialTimeOrderDecodeRead.count`](#api-SerialTimeOrderDecodeRead-count)|返回已读原始帧总数。|
|[`SerialTimeOrderDecodeRead.decode_calls`](#api-SerialTimeOrderDecodeRead-decode_calls)|返回已发生的DBC解码次数。|
|[`SerialTimeOrderDecodeRead.first_ns`](#api-SerialTimeOrderDecodeRead-first_ns)|返回已读帧的最早分析纳秒。|
|[`SerialTimeOrderDecodeRead.last_ns`](#api-SerialTimeOrderDecodeRead-last_ns)|返回已读帧的最晚分析纳秒。|
|[`SerialTimeOrderDecodeRead._wrapped`](#api-SerialTimeOrderDecodeRead-_wrapped)|按工作进程原有格式包装单个文件的读取错误。|
|[`SerialTimeOrderDecodeRead.prepare_metadata`](#api-SerialTimeOrderDecodeRead-prepare_metadata)|按文件顺序打开全部读取器并取得同次DBC元数据，不读取报文。|
|[`SerialTimeOrderDecodeRead._push`](#api-SerialTimeOrderDecodeRead-_push)|为一个文件取下一条记录放入堆；文件EOF时保留其事实并关闭读取器。|
|[`SerialTimeOrderDecodeRead._file_chunks`](#api-SerialTimeOrderDecodeRead-_file_chunks)|一个文件的列块流：能整块解码时直接取列块，否则逐条收成列块；文件读完时保留其事实并关闭读取器。|
|[`SerialTimeOrderDecodeRead._hold`](#api-SerialTimeOrderDecodeRead-_hold)|归并中暂存的行所占字节超过已预留的部分时补预留。|
|[`SerialTimeOrderDecodeRead.next_columns`](#api-SerialTimeOrderDecodeRead-next_columns)|按块读取：交出按“时间、文件位置、文件内序号”归并好的下一个列块（PERF-ROUND3-01/G6）。|
|[`SerialTimeOrderDecodeRead.__iter__`](#api-SerialTimeOrderDecodeRead-__iter__)|返回本次游标。|
|[`SerialTimeOrderDecodeRead.__next__`](#api-SerialTimeOrderDecodeRead-__next__)|返回按时间、文件位置、文件内序号归并的下一条记录。|
|[`SerialTimeOrderDecodeRead.close`](#api-SerialTimeOrderDecodeRead-close)|关闭全部读取器并释放自有费用；关闭失败保留读取器供重试。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import BudgetExceededError
from ..sources.blf import BLFSpec
from ..sources.mdf import MDFSpec, first_times
from ..sources.models import freeze_metadata
from ..sources.protocol import SourceReadError
from .can_block_codec import decode_metadata, encode_metadata
from .history import _metadata_bytes
from .parallel_can_decode import _with_position
from .parallel_can_worker import RECORD_RAM_LIMIT, plain
```

</details>

<a id="api-serial_time_order"></a>
## `serial_time_order`

判断一个来源是否改用单进程内存归并。

```python
serial_time_order(inputs: tuple, file_merge: str, process_count: int) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。来源展开后的逐文件声明或路径；BLFSpec、MDFSpec或以.blf结尾的路径才适用。|
|`file_merge`|str|是|无|位置或关键字。来源的文件归并方式。|
|`process_count`|int|是|无|位置或关键字。配置的读取进程上限。|

### 返回说明

bool；按时间归并、实际读取进程为1且全部输入为BLF、MF4时为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/serial_time_order.py:30`](../../../src/chronaxis/execution/serial_time_order.py#L30)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead"></a>
## `SerialTimeOrderDecodeRead`

拥有逐文件读取器、一个最多每文件一条记录的堆和冻结元数据；文件EOF不结束来源。

```python
SerialTimeOrderDecodeRead(spec: 'CANTextSpec', budget: 'ResourceBudget', signals: tuple, *, process_count: int, work_dir: 'Path', emit_frame_ids: 'Iterable[int] | None'=None, **options) -> None
```


源码：[`src/chronaxis/execution/serial_time_order.py:45`](../../../src/chronaxis/execution/serial_time_order.py#L45)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-__init__"></a>
### `SerialTimeOrderDecodeRead.__init__`

保存冻结文件任务，不读输入。

```python
SerialTimeOrderDecodeRead.__init__(spec: 'CANTextSpec', budget: 'ResourceBudget', signals: tuple, *, process_count: int, work_dir: 'Path', emit_frame_ids: 'Iterable[int] | None'=None, **options) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|CANTextSpec|是|无|位置或关键字。来源声明，inputs全部是BLF或MF4文件。|
|`budget`|ResourceBudget|是|无|位置或关键字。共用的资源用量记录。|
|`signals`|tuple|是|无|位置或关键字。读取器需要的信号声明。|
|`process_count`|int|是|无|仅关键字。配置的读取进程上限；本类只在实际为1时使用，此处仅核对。|
|`work_dir`|Path|是|无|仅关键字。运行目录；本类不写暂存，保留参数以与并行入口一致。|
|`emit_frame_ids`|Iterable[int] &#124; None|否|None|仅关键字。交付的目标报文ID。|
|`options`|dict|否|{}|可变关键字。其余按需解码选项，原样交给每个文件的读取器。|

#### 返回说明

None。

#### 异常说明

不适用的来源ValueError；预算错误附text_can_cleanup_owner。

返回类型：None。

源码：[`src/chronaxis/execution/serial_time_order.py:48`](../../../src/chronaxis/execution/serial_time_order.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-closed"></a>
### `SerialTimeOrderDecodeRead.closed`

返回实际关闭事实。

```python
SerialTimeOrderDecodeRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:90`](../../../src/chronaxis/execution/serial_time_order.py#L90)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-exhausted"></a>
### `SerialTimeOrderDecodeRead.exhausted`

返回全部文件读完的事实。

```python
SerialTimeOrderDecodeRead.exhausted
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:95`](../../../src/chronaxis/execution/serial_time_order.py#L95)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-worker_process_count"></a>
### `SerialTimeOrderDecodeRead.worker_process_count`

返回实际启动的读取工作进程数；本类在当前进程读取，恒为0。

```python
SerialTimeOrderDecodeRead.worker_process_count
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:100`](../../../src/chronaxis/execution/serial_time_order.py#L100)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-metadata"></a>
### `SerialTimeOrderDecodeRead.metadata`

返回同次DBC元数据。

```python
SerialTimeOrderDecodeRead.metadata
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

冻结映射。

#### 异常说明

未开始时SourceReadError。

源码：[`src/chronaxis/execution/serial_time_order.py:105`](../../../src/chronaxis/execution/serial_time_order.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-_file_facts"></a>
### `SerialTimeOrderDecodeRead._file_facts`

列出每个文件当前的(帧数, 解码次数, 最早, 最晚)。

```python
SerialTimeOrderDecodeRead._file_facts()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

list。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:111`](../../../src/chronaxis/execution/serial_time_order.py#L111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-count"></a>
### `SerialTimeOrderDecodeRead.count`

返回已读原始帧总数。

```python
SerialTimeOrderDecodeRead.count
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:117`](../../../src/chronaxis/execution/serial_time_order.py#L117)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-decode_calls"></a>
### `SerialTimeOrderDecodeRead.decode_calls`

返回已发生的DBC解码次数。

```python
SerialTimeOrderDecodeRead.decode_calls
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:122`](../../../src/chronaxis/execution/serial_time_order.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-first_ns"></a>
### `SerialTimeOrderDecodeRead.first_ns`

返回已读帧的最早分析纳秒。

```python
SerialTimeOrderDecodeRead.first_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:127`](../../../src/chronaxis/execution/serial_time_order.py#L127)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-last_ns"></a>
### `SerialTimeOrderDecodeRead.last_ns`

返回已读帧的最晚分析纳秒。

```python
SerialTimeOrderDecodeRead.last_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:133`](../../../src/chronaxis/execution/serial_time_order.py#L133)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-_wrapped"></a>
### `SerialTimeOrderDecodeRead._wrapped`

按工作进程原有格式包装单个文件的读取错误。

```python
SerialTimeOrderDecodeRead._wrapped(index: int, error: Exception) -> SourceReadError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。出错文件在列表中的位置。|
|`error`|Exception|是|无|位置或关键字。读取器抛出的原错误。|

#### 返回说明

SourceReadError。与工作进程路径相同，只带“路径: 类型: 原因”一层文字，不再挂原错误作为原因，报错链与原暂存归并逐字相同。

#### 异常说明

无。

返回类型：[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)。

源码：[`src/chronaxis/execution/serial_time_order.py:138`](../../../src/chronaxis/execution/serial_time_order.py#L138)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-prepare_metadata"></a>
### `SerialTimeOrderDecodeRead.prepare_metadata`

按文件顺序打开全部读取器并取得同次DBC元数据，不读取报文。

```python
SerialTimeOrderDecodeRead.prepare_metadata()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

冻结元数据。

#### 异常说明

打开、DBC或元数据不一致SourceReadError；预算错误原样；清理由本对象负责。

源码：[`src/chronaxis/execution/serial_time_order.py:149`](../../../src/chronaxis/execution/serial_time_order.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-_push"></a>
### `SerialTimeOrderDecodeRead._push`

为一个文件取下一条记录放入堆；文件EOF时保留其事实并关闭读取器。

```python
SerialTimeOrderDecodeRead._push(index: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。文件在列表中的位置。|

#### 返回说明

None。

#### 异常说明

读取错误按工作进程格式包装；预算错误原样。

返回类型：None。

源码：[`src/chronaxis/execution/serial_time_order.py:196`](../../../src/chronaxis/execution/serial_time_order.py#L196)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-_file_chunks"></a>
### `SerialTimeOrderDecodeRead._file_chunks`

一个文件的列块流：能整块解码时直接取列块，否则逐条收成列块；文件读完时保留其事实并关闭读取器。

```python
SerialTimeOrderDecodeRead._file_chunks(index: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。文件在列表中的位置。|

#### 返回说明

生成器，按文件内顺序交出CANColumnChunk（序号列为文件内的帧序号）。

#### 异常说明

读取错误按工作进程格式包装；预算错误原样。

源码：[`src/chronaxis/execution/serial_time_order.py:225`](../../../src/chronaxis/execution/serial_time_order.py#L225)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-_hold"></a>
### `SerialTimeOrderDecodeRead._hold`

归并中暂存的行所占字节超过已预留的部分时补预留。

```python
SerialTimeOrderDecodeRead._hold(held: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`held`|int|是|无|位置或关键字。held为当前暂存字节数。|

#### 返回说明

None。

#### 异常说明

预算错误。

返回类型：None。

源码：[`src/chronaxis/execution/serial_time_order.py:264`](../../../src/chronaxis/execution/serial_time_order.py#L264)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-next_columns"></a>
### `SerialTimeOrderDecodeRead.next_columns`

按块读取：交出按“时间、文件位置、文件内序号”归并好的下一个列块（PERF-ROUND3-01/G6）。

```python
SerialTimeOrderDecodeRead.next_columns()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANColumnChunk（至少一行），序号列为全来源归并后的连续序号；全部文件读完返回None。

#### 异常说明

读取、预算错误由本对象登记清理后抛出。各文件各出一条列块流（能整块解码就整块，否则逐条收集），由merge_time_order归并；输出的行及其先后与__next__逐条出堆相同。同一个对象上按块读取与逐条读取不混用。

源码：[`src/chronaxis/execution/serial_time_order.py:270`](../../../src/chronaxis/execution/serial_time_order.py#L270)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-__iter__"></a>
### `SerialTimeOrderDecodeRead.__iter__`

返回本次游标。

```python
SerialTimeOrderDecodeRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

self。

#### 异常说明

无。

源码：[`src/chronaxis/execution/serial_time_order.py:307`](../../../src/chronaxis/execution/serial_time_order.py#L307)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-__next__"></a>
### `SerialTimeOrderDecodeRead.__next__`

返回按时间、文件位置、文件内序号归并的下一条记录。

```python
SerialTimeOrderDecodeRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

DecodedCANRecord，带全来源归并后的文件位置和序号。

#### 异常说明

StopIteration为全部文件读完；读取、预算错误由本对象登记清理后抛出。

源码：[`src/chronaxis/execution/serial_time_order.py:311`](../../../src/chronaxis/execution/serial_time_order.py#L311)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SerialTimeOrderDecodeRead-close"></a>
### `SerialTimeOrderDecodeRead.close`

关闭全部读取器并释放自有费用；关闭失败保留读取器供重试。

```python
SerialTimeOrderDecodeRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

读取器关闭或预算退款的原错误。

源码：[`src/chronaxis/execution/serial_time_order.py:344`](../../../src/chronaxis/execution/serial_time_order.py#L344)（行号对应 Chronaxis 0.7.0 源码）。
