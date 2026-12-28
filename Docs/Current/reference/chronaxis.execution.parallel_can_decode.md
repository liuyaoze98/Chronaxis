# `chronaxis.execution.parallel_can_decode`

按文件并行解码并恢复一个来源的连续记录流。

concatenate只预读每个工作进程的一块，按文件顺序消费；time_order先把已校验
的有序文件流写入本次受配额约束的暂存，再稳定归并。父层继续使用原同一时刻组及
状态机。所有工作进程、管道、暂存和费用归本owner，关闭不会删除输入或他人文件。

列块模式（PERF-COL-01，构造时column_blocks=True）：工作进程把同一次读取和解码的结果收成
列块发送，本类用next_columns按块交出，不再逐条还原记录对象。按文件顺序接续时，序号、文件
边界检查和文件事实与逐条模式相同；按时间归并时，各文件的包先留在内存（不超过内存预算的
八分之一），超出部分才写暂存，然后按“时间、文件位置、文件内先后”归并，输出顺序与逐条堆
归并相同。列块不含原始帧，只能用于不导出原始报文、未开启完整性核对的分析。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[ControlChannel](chronaxis._control_wire.md#api-ControlChannel)、[DecodedCANRecord](chronaxis.sources.text_can_decode.md#api-DecodedCANRecord)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)

## 对象导航

|对象|用途|
|---|---|
|[`_with_position`](#api-_with_position)|给本入口刚从固定块核验完成的记录重编号，不再解析其不可变字段键。|
|[`read_headroom`](#api-read_headroom)|每个读取进程在基本额度之外要多留多少内存。|
|[`optional_room`](#api-optional_room)|一笔可以不留的预留（工作进程整块扫描的余量）是否留得起。|
|[`file_times`](#api-file_times)|把工作进程送回的各文件事实整理成报告用的帧数与首末时间。|
|[`ParallelCANDecodeRead`](#api-ParallelCANDecodeRead)|拥有有限文件工作槽及唯一有序输出；文件EOF不结束来源。|
|[`ParallelCANDecodeRead.__init__`](#api-ParallelCANDecodeRead-__init__)|保存冻结文件任务，不读输入。|
|[`ParallelCANDecodeRead.closed`](#api-ParallelCANDecodeRead-closed)|返回实际关闭事实。|
|[`ParallelCANDecodeRead.exhausted`](#api-ParallelCANDecodeRead-exhausted)|返回完整来源结束事实。|
|[`ParallelCANDecodeRead.metadata`](#api-ParallelCANDecodeRead-metadata)|返回同次DBC元数据。|
|[`ParallelCANDecodeRead._receive`](#api-ParallelCANDecodeRead-_receive)|接收独立控制消息并监测退出。|
|[`ParallelCANDecodeRead._bytes`](#api-ParallelCANDecodeRead-_bytes)|接收已预付且限定长度的数据。|
|[`ParallelCANDecodeRead._assign`](#api-ParallelCANDecodeRead-_assign)|给空闲进程一个冻结文件并核元数据。|
|[`ParallelCANDecodeRead._send_file`](#api-ParallelCANDecodeRead-_send_file)|把一个冻结文件发给空闲进程，不等它就绪。|
|[`ParallelCANDecodeRead._accept_ready`](#api-ParallelCANDecodeRead-_accept_ready)|等进程报告就绪并核对它的元数据。|
|[`ParallelCANDecodeRead._accept_metadata`](#api-ParallelCANDecodeRead-_accept_metadata)|在原费用份额内接收READY，仅为实际超出的固定图预付差额。|
|[`ParallelCANDecodeRead._accept_metadata.reserve_model`](#api-ParallelCANDecodeRead-_accept_metadata-reserve_model)|先给新图及冻结副本付费。|
|[`ParallelCANDecodeRead.worker_process_count`](#api-ParallelCANDecodeRead-worker_process_count)|返回本次实际启动的文件工作进程数，关闭后仍可查看。|
|[`ParallelCANDecodeRead.prepare_metadata`](#api-ParallelCANDecodeRead-prepare_metadata)|启动有限工作槽，只初始化DBC再授予首块。|
|[`ParallelCANDecodeRead._block`](#api-ParallelCANDecodeRead-_block)|收一块并记录已见事实，原始计数不以传输记录数替代。|
|[`ParallelCANDecodeRead.file_facts`](#api-ParallelCANDecodeRead-file_facts)|各文件的帧数与首末时间，取自工作进程随数据送回的事实；全部读完之后才完整。|
|[`ParallelCANDecodeRead._record_identity`](#api-ParallelCANDecodeRead-_record_identity)|核当前包的来源和文件身份，不将包内路径用作新文件打开目标。|
|[`ParallelCANDecodeRead._next_task`](#api-ParallelCANDecodeRead-_next_task)|完成文件后复用同一工作槽；没有下一文件时保留槽待统一关闭。|
|[`ParallelCANDecodeRead._stop_workers`](#api-ParallelCANDecodeRead-_stop_workers)|关闭全部本次进程和管道，不等待满管道自行排空。|
|[`ParallelCANDecodeRead._prepare_sorted`](#api-ParallelCANDecodeRead-_prepare_sorted)|先流式暂存已校验文件，再释放进程额度开始归并。|
|[`ParallelCANDecodeRead._push`](#api-ParallelCANDecodeRead-_push)|为一个有序文件取下一记录，堆键固定时间/文件位置/局部序号。|
|[`ParallelCANDecodeRead._collect_columns`](#api-ParallelCANDecodeRead-_collect_columns)|按时间归并前收齐各文件的列块包：先留内存，超出份额后写暂存。|
|[`ParallelCANDecodeRead._read_ahead`](#api-ParallelCANDecodeRead-_read_ahead)|按先后读时让排在后面的文件先读：已经分到工作进程的文件，读好的块先收进各自的队列。|
|[`ParallelCANDecodeRead._take_block`](#api-ParallelCANDecodeRead-_take_block)|取当前文件的下一块：预读队列里有就先用，没有再等工作进程交来。|
|[`ParallelCANDecodeRead._time_floors`](#api-ParallelCANDecodeRead-_time_floors)|各文件的行最早可能的时间（纳秒）：边收边归并要靠它判断“还没开始读的文件不会再有更早的行”。|
|[`ParallelCANDecodeRead._asc_floor`](#api-ParallelCANDecodeRead-_asc_floor)|读一个ASC文件到第一条要核对顺序的帧为止，返回它的分析时间。|
|[`ParallelCANDecodeRead._asc_floor.selected`](#api-ParallelCANDecodeRead-_asc_floor-selected)|是否是要核对顺序的帧。|
|[`ParallelCANDecodeRead._stream_columns`](#api-ParallelCANDecodeRead-_stream_columns)|按时间归并时边收边归并：工作进程还在读后面的文件时，已经确定不会被插队的行先交出去计算。|
|[`ParallelCANDecodeRead._hold`](#api-ParallelCANDecodeRead-_hold)|归并中已取出、尚未交出的行超过已预约空间时补足预约。|
|[`ParallelCANDecodeRead._column_stream`](#api-ParallelCANDecodeRead-_column_stream)|按文件内顺序交出一个文件已收齐的列块，供归并使用。|
|[`ParallelCANDecodeRead.next_columns`](#api-ParallelCANDecodeRead-next_columns)|列块模式下返回按归并政策排好的下一个列块。|
|[`ParallelCANDecodeRead._check_column_times`](#api-ParallelCANDecodeRead-_check_column_times)|核对输出时间不回退，规则与逐条模式逐条比较相同。|
|[`ParallelCANDecodeRead.__iter__`](#api-ParallelCANDecodeRead-__iter__)|返回本次游标。|
|[`ParallelCANDecodeRead._boundary`](#api-ParallelCANDecodeRead-_boundary)|说明文件边界回退及按日期的处理办法。|
|[`ParallelCANDecodeRead.__next__`](#api-ParallelCANDecodeRead-__next__)|返回按明确归并政策排序的下一记录。|
|[`ParallelCANDecodeRead.close`](#api-ParallelCANDecodeRead-close)|释放本次进程、块和登记暂存。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from collections import deque
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4
from .._control_wire import ControlChannel
from .can_block_codec import decode_block, decode_block_prefix, decode_metadata
from .can_columns import decode_chunk, decode_chunk_prefix, merge_time_order
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..sources.models import freeze_metadata
from ..sources.protocol import SourceReadError
from .history import _metadata_bytes
from .parallel_can_worker import BLOCK_RAM, WIRE_LIMIT, worker_main
```

</details>

<a id="api-_with_position"></a>
## `_with_position`

给本入口刚从固定块核验完成的记录重编号，不再解析其不可变字段键。

```python
_with_position(record, input_index, sequence)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|[DecodedCANRecord](chronaxis.sources.text_can_decode.md#api-DecodedCANRecord)|是|无|位置或关键字。本次已核过的解码记录；复用其原帧、值与状态，不重新解析字段键。|
|`input_index`|int|是|无|位置或关键字。归并后对应原输入列表的非负位置，用来替换工作文件内的局部输入编号。|
|`sequence`|int|是|无|位置或关键字。归并后的非负来源序号，用来替换记录的局部交付序号；raw位置仍保原样。|

### 返回说明

新冻结记录；原始帧、字段值、状态和重建事实继续共享已核不可变内容。

### 异常说明

新编号、类型、状态或字段对结构非法时沿用内部工厂检查。仅供本模块已核记录使用；外部记录构造和新块解码仍完整解析规范字段。临时键集合至多4096项，按512+192*4096字节小于1MiB；它在已有8MiB接收/归并空间中、6MiB模型上界以外的2MiB余量内，用完即释放，不跨记录缓存。

源码：[`src/chronaxis/execution/parallel_can_decode.py:46`](../../../src/chronaxis/execution/parallel_can_decode.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_headroom"></a>
## `read_headroom`

每个读取进程在基本额度之外要多留多少内存。

```python
read_headroom(inputs: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。各文件的读取声明。|

### 返回说明

(字节数, 是否非留不可)。BLF、ASC的整块扫描可留可不留，留不下就逐帧读；MF4一段解开后有几兆字节，没有更省内存的读法，必须留。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/parallel_can_decode.py:70`](../../../src/chronaxis/execution/parallel_can_decode.py#L70)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-optional_room"></a>
## `optional_room`

一笔可以不留的预留（工作进程整块扫描的余量）是否留得起。

```python
optional_room(budget: 'ResourceBudget', amount: int)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|ResourceBudget|是|无|位置或关键字。父进程的预算账本。|
|`amount`|int|是|无|位置或关键字。连同这笔可选部分在内，这一次要预留的总字节数。|

### 返回说明

bool；留下之后账本至少还空着四分之一时为True。

### 异常说明

无。理由: 这笔余量只换来更快的读法，不留也能算；后面的计算、规则和结果缓冲要从同一个账本里预留，启动读取进程时还不知道它们要多少。小预算的计划（例如64MiB）原来放得下，不能因为这笔余量变成放不下。

源码：[`src/chronaxis/execution/parallel_can_decode.py:83`](../../../src/chronaxis/execution/parallel_can_decode.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_times"></a>
## `file_times`

把工作进程送回的各文件事实整理成报告用的帧数与首末时间。

```python
file_times(facts: 'Iterable', time_scope: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`facts`|Iterable|是|无|位置或关键字。各文件的事实dict，用其中的count、first_ns、last_ns；每个工作读取器只读一个文件，所以就是这个文件的。|
|`time_scope`|str|是|无|位置或关键字。BLF看哪些帧的时间；不是'source'时首末只是目标报文的，不能当作文件的首末。|

### 返回说明

每个文件一个(帧数, 最早, 最晚)，含义同CANTextDecodeRead._file_fact。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/execution/parallel_can_decode.py:98`](../../../src/chronaxis/execution/parallel_can_decode.py#L98)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead"></a>
## `ParallelCANDecodeRead`

拥有有限文件工作槽及唯一有序输出；文件EOF不结束来源。

各槽最多一个在途块。父预付子账本上限及接收展开空间，记录的长期消费者
自行计费；归并时工作进程已退出，再为每个打开的暂存块预付空间。

```python
ParallelCANDecodeRead(spec, budget, signals, *, process_count, work_dir, emit_frame_ids=None, **options)
```


源码：[`src/chronaxis/execution/parallel_can_decode.py:110`](../../../src/chronaxis/execution/parallel_can_decode.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-__init__"></a>
### `ParallelCANDecodeRead.__init__`

保存冻结文件任务，不读输入。

```python
ParallelCANDecodeRead.__init__(spec, budget, signals, *, process_count, work_dir, emit_frame_ids=None, **options)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|CANTextSpec|是|无|位置或关键字。冻结的同一来源文件、DBC、通道、时间及file_merge声明。文件按inputs位置标识，不把文件当独立会话。|
|`budget`|ResourceBudget|是|无|位置或关键字。整个分析任务共享的预算，预付工作进程空间、传输缓冲和归并输入；不是每进程一份额度。|
|`signals`|tuple[SignalDefinition, ...]|是|无|位置或关键字。本次消费者需要解码的同来源信号定义；只按这些字段及额外重建字段投影DBC物理值。|
|`process_count`|int|是|无|仅关键字。正整数读取/解码进程上限，实际不超过文件数，不包含主进程。|
|`work_dir`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|仅关键字。本次运行已分配的专用工作目录；time_order在其中创建唯一归并子目录，不使用输入目录。|
|`emit_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。限定实际交付的报文ID集合。None交付全部已解析帧；筛选不自动缩小任务要求的时间检查和观测范围。|
|`options`|dict|否|{}|可变关键字。传给同次CANTextDecodeRead的已核内部选项，包括trace、integrity、时间检查集合、周期字段及可重建的DBC上下文声明。不是任意用户回调。|

#### 返回说明

owner。

#### 异常说明

类型/预算。

源码：[`src/chronaxis/execution/parallel_can_decode.py:117`](../../../src/chronaxis/execution/parallel_can_decode.py#L117)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-closed"></a>
### `ParallelCANDecodeRead.closed`

返回实际关闭事实。

```python
ParallelCANDecodeRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/parallel_can_decode.py:167`](../../../src/chronaxis/execution/parallel_can_decode.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-exhausted"></a>
### `ParallelCANDecodeRead.exhausted`

返回完整来源结束事实。

```python
ParallelCANDecodeRead.exhausted
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/parallel_can_decode.py:172`](../../../src/chronaxis/execution/parallel_can_decode.py#L172)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-metadata"></a>
### `ParallelCANDecodeRead.metadata`

返回同次DBC元数据。

```python
ParallelCANDecodeRead.metadata
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

冻结映射。

#### 异常说明

未开始时拒绝。

源码：[`src/chronaxis/execution/parallel_can_decode.py:177`](../../../src/chronaxis/execution/parallel_can_decode.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_receive"></a>
### `ParallelCANDecodeRead._receive`

接收独立控制消息并监测退出。

```python
ParallelCANDecodeRead._receive(slot, *, others: bool=True)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|dict|是|无|位置或关键字。本owner拥有的一个工作槽，保存process/control/data/tree及当前file/block/reply；不能传其他任务的进程槽。|
|`others`|bool|否|True|仅关键字。others为False时只看这个槽自己的通知，其他槽的留在各自通道里不取。|

#### 返回说明

tuple。

#### 异常说明

子错误/崩溃/取消。启动阶段用others=False：各进程同时启动后，就绪与错误仍按文件顺序逐个接收，几个文件都出错时报出来的总是排在最前面的那个，与逐个启动时相同。

源码：[`src/chronaxis/execution/parallel_can_decode.py:183`](../../../src/chronaxis/execution/parallel_can_decode.py#L183)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_bytes"></a>
### `ParallelCANDecodeRead._bytes`

接收已预付且限定长度的数据。

```python
ParallelCANDecodeRead._bytes(slot, size)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|dict|是|无|位置或关键字。本owner拥有的一个工作槽，保存process/control/data/tree及当前file/block/reply；不能传其他任务的进程槽。|
|`size`|int|是|无|位置或关键字。控制消息声明的数据块字节数，须在1至WIRE_LIMIT之间；实收长度必须相等。|

#### 返回说明

bytes。

#### 异常说明

断连/协议错。

源码：[`src/chronaxis/execution/parallel_can_decode.py:219`](../../../src/chronaxis/execution/parallel_can_decode.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_assign"></a>
### `ParallelCANDecodeRead._assign`

给空闲进程一个冻结文件并核元数据。

```python
ParallelCANDecodeRead._assign(slot, index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|dict|是|无|位置或关键字。本owner拥有的一个工作槽，保存process/control/data/tree及当前file/block/reply；不能传其他任务的进程槽。|
|`index`|int|是|无|位置或关键字。来源inputs中的零基文件位置，限定在本次已登记文件范围；不是工作进程编号。|

#### 返回说明

None。

#### 异常说明

读取或声明不符。

源码：[`src/chronaxis/execution/parallel_can_decode.py:233`](../../../src/chronaxis/execution/parallel_can_decode.py#L233)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_send_file"></a>
### `ParallelCANDecodeRead._send_file`

把一个冻结文件发给空闲进程，不等它就绪。

```python
ParallelCANDecodeRead._send_file(slot: dict, index: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|dict|是|无|位置或关键字。slot为工作槽|
|`index`|int|是|无|位置或关键字。index为文件位置。|

#### 返回说明

None。

#### 异常说明

发送失败原样传出。

源码：[`src/chronaxis/execution/parallel_can_decode.py:239`](../../../src/chronaxis/execution/parallel_can_decode.py#L239)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_accept_ready"></a>
### `ParallelCANDecodeRead._accept_ready`

等进程报告就绪并核对它的元数据。

```python
ParallelCANDecodeRead._accept_ready(slot: dict, index: int, *, started: bool=True)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|dict|是|无|位置或关键字。slot为已发过文件的工作槽|
|`index`|int|是|无|位置或关键字。index为文件位置|
|`started`|bool|否|True|仅关键字。started为False表示还在启动阶段，只收这个槽自己的通知。|

#### 返回说明

None。

#### 异常说明

读取或声明不符。

源码：[`src/chronaxis/execution/parallel_can_decode.py:247`](../../../src/chronaxis/execution/parallel_can_decode.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_accept_metadata"></a>
### `ParallelCANDecodeRead._accept_metadata`

在原费用份额内接收READY，仅为实际超出的固定图预付差额。

```python
ParallelCANDecodeRead._accept_metadata(packet)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|bytes|是|无|位置或关键字。从工作进程收到的完整CMT1 READY包；恢复前按实际展开预留RAM，接受后由本owner持有冻结事实。|

#### 返回说明

None，首份冻结事实保留到close，后续只比较后释放。

#### 异常说明

包错误、事实不同、预算或取消；退款失败附注保原错及可重试拥有者。

源码：[`src/chronaxis/execution/parallel_can_decode.py:261`](../../../src/chronaxis/execution/parallel_can_decode.py#L261)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_accept_metadata-reserve_model"></a>
### `ParallelCANDecodeRead._accept_metadata.reserve_model`

先给新图及冻结副本付费。

```python
ParallelCANDecodeRead._accept_metadata.reserve_model(amount)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。解码器报告的累计原生图展开估算；父端据此预付当前峰值所需RAM，不是额外收费次数。|

#### 返回说明

None。

#### 异常说明

原预算错误。

源码：[`src/chronaxis/execution/parallel_can_decode.py:271`](../../../src/chronaxis/execution/parallel_can_decode.py#L271)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-worker_process_count"></a>
### `ParallelCANDecodeRead.worker_process_count`

返回本次实际启动的文件工作进程数，关闭后仍可查看。

```python
ParallelCANDecodeRead.worker_process_count
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

非负int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/parallel_can_decode.py:310`](../../../src/chronaxis/execution/parallel_can_decode.py#L310)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-prepare_metadata"></a>
### `ParallelCANDecodeRead.prepare_metadata`

启动有限工作槽，只初始化DBC再授予首块。

```python
ParallelCANDecodeRead.prepare_metadata()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

元数据。

#### 异常说明

启动/预算/元数据错。

源码：[`src/chronaxis/execution/parallel_can_decode.py:314`](../../../src/chronaxis/execution/parallel_can_decode.py#L314)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_block"></a>
### `ParallelCANDecodeRead._block`

收一块并记录已见事实，原始计数不以传输记录数替代。

```python
ParallelCANDecodeRead._block(index, *, records=True)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。来源inputs中的零基文件位置，限定在本次已登记文件范围；不是工作进程编号。|
|`records`|bool|否|True|仅关键字。records为False时只解码包头和文件事实（time_order暂存用，BUG-P5-004），     记录留到归并读回时由_push完整解码并核身份。|

#### 返回说明

(记录list或None, eof, facts, 原包bytes)。

#### 异常说明

协议/读取错误。

源码：[`src/chronaxis/execution/parallel_can_decode.py:392`](../../../src/chronaxis/execution/parallel_can_decode.py#L392)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-file_facts"></a>
### `ParallelCANDecodeRead.file_facts`

各文件的帧数与首末时间，取自工作进程随数据送回的事实；全部读完之后才完整。

```python
ParallelCANDecodeRead.file_facts: list
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

每个文件一个(帧数, 最早, 最晚分析时间的纳秒)，先后与输入相同；BLF不看整个文件的时间时后两项为None。

#### 异常说明

KeyError为还有文件没有读到。

返回类型：list。

源码：[`src/chronaxis/execution/parallel_can_decode.py:438`](../../../src/chronaxis/execution/parallel_can_decode.py#L438)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_record_identity"></a>
### `ParallelCANDecodeRead._record_identity`

核当前包的来源和文件身份，不将包内路径用作新文件打开目标。

```python
ParallelCANDecodeRead._record_identity(index, records)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。当前输入文件在原始列表中的位置，用于选取必须匹配的来源路径；本方法只校验，不改变序号。|
|`records`|list[[DecodedCANRecord](chronaxis.sources.text_can_decode.md#api-DecodedCANRecord)]|是|无|位置或关键字。本包已恢复的记录列表；来源名、局部输入编号0、原路径及记录/raw序号必须相符，不打开包内路径或重编号。|

#### 返回说明

None。

#### 异常说明

来源、原文件或序号不同步时SourceReadError。

源码：[`src/chronaxis/execution/parallel_can_decode.py:445`](../../../src/chronaxis/execution/parallel_can_decode.py#L445)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_next_task"></a>
### `ParallelCANDecodeRead._next_task`

完成文件后复用同一工作槽；没有下一文件时保留槽待统一关闭。

```python
ParallelCANDecodeRead._next_task(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。来源inputs中的零基文件位置，限定在本次已登记文件范围；不是工作进程编号。|

#### 返回说明

None。

#### 异常说明

初始化错。

源码：[`src/chronaxis/execution/parallel_can_decode.py:457`](../../../src/chronaxis/execution/parallel_can_decode.py#L457)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_stop_workers"></a>
### `ParallelCANDecodeRead._stop_workers`

关闭全部本次进程和管道，不等待满管道自行排空。

```python
ParallelCANDecodeRead._stop_workers(*, completed=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`completed`|bool|否|False|仅关键字。True要求所有工作进程在完整EOF后正常退出；False用于失败或取消，可终止本次仍在途进程。|

#### 返回说明

None。

#### 异常说明

真实关闭失败保留槽。

源码：[`src/chronaxis/execution/parallel_can_decode.py:465`](../../../src/chronaxis/execution/parallel_can_decode.py#L465)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_prepare_sorted"></a>
### `ParallelCANDecodeRead._prepare_sorted`

先流式暂存已校验文件，再释放进程额度开始归并。

```python
ParallelCANDecodeRead._prepare_sorted()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

配额/IO/原输入错误。

源码：[`src/chronaxis/execution/parallel_can_decode.py:509`](../../../src/chronaxis/execution/parallel_can_decode.py#L509)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_push"></a>
### `ParallelCANDecodeRead._push`

为一个有序文件取下一记录，堆键固定时间/文件位置/局部序号。

```python
ParallelCANDecodeRead._push(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。来源inputs中的零基文件位置，限定在本次已登记文件范围；不是工作进程编号。|

#### 返回说明

None。

#### 异常说明

暂存截断。

源码：[`src/chronaxis/execution/parallel_can_decode.py:557`](../../../src/chronaxis/execution/parallel_can_decode.py#L557)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_collect_columns"></a>
### `ParallelCANDecodeRead._collect_columns`

按时间归并前收齐各文件的列块包：先留内存，超出份额后写暂存。

```python
ParallelCANDecodeRead._collect_columns()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None；返回时工作进程已正常结束。

#### 异常说明

读取、预算、配额或IO错误。内存份额为内存预算的八分之一；一旦开始写暂存，之后的包都写暂存，保证每个文件内“内存中的包在前、暂存中的包在后”，读回时顺序不变。

源码：[`src/chronaxis/execution/parallel_can_decode.py:595`](../../../src/chronaxis/execution/parallel_can_decode.py#L595)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_read_ahead"></a>
### `ParallelCANDecodeRead._read_ahead`

按先后读时让排在后面的文件先读：已经分到工作进程的文件，读好的块先收进各自的队列。

```python
ParallelCANDecodeRead._read_ahead()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

读取、预算错误；还没收过块的文件出错时立即报出（与没有预读时相同）。做法: 只收已经就绪的块，不等待；每收一块就许可那个进程读下一块。队列里的字节超过内存份额时不再收（那个进程停在发送上）；当前文件不受这个限制，所以读取不会卡住。文件提前读完时把工作进程交给下一个还没开始的文件。报错位置: 已经收过块的文件后来出的错不在这里报，留到轮到它、且队列里的块都用完时再报，与逐个文件读取时相同。

源码：[`src/chronaxis/execution/parallel_can_decode.py:649`](../../../src/chronaxis/execution/parallel_can_decode.py#L649)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_take_block"></a>
### `ParallelCANDecodeRead._take_block`

取当前文件的下一块：预读队列里有就先用，没有再等工作进程交来。

```python
ParallelCANDecodeRead._take_block(index: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。index为当前文件位置。|

#### 返回说明

(是否文件结束, 这一块到达时的文件事实, 原包bytes, 是否刚从工作进程收到)。最后一项为真时调用方解开包之后要许可那个进程读下一块；为假时许可已在预读收下它时发过。

#### 异常说明

读取、协议错误；这个文件预读时留下的错误在这里报出。

源码：[`src/chronaxis/execution/parallel_can_decode.py:692`](../../../src/chronaxis/execution/parallel_can_decode.py#L692)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_time_floors"></a>
### `ParallelCANDecodeRead._time_floors`

各文件的行最早可能的时间（纳秒）：边收边归并要靠它判断“还没开始读的文件不会再有更早的行”。

```python
ParallelCANDecodeRead._time_floors()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

list，下标为文件位置；有文件给不出这个时间时返回None，调用方仍先收齐再归并。

#### 异常说明

打开文件头失败的原错误。依据: BLF里每个对象的时间是相对文件头起始时刻的非负偏移，所以文件头起始时刻换算成的分析时间不晚于这个文件的任何一行；换算与读取器逐帧使用的是同一个函数和同一个平移。只读文件头，不读报文。

ASC没有这样的文件头：改为读到这个文件第一条要核对顺序的帧为止，取它的时间——文件里要核对顺序的帧时间不降（读取器会检查），交出的行都在其中，所以不早于它。文件里没有这样的帧时返回None。MF4取第一帧的时间；原始报文CSV返回None。

源码：[`src/chronaxis/execution/parallel_can_decode.py:709`](../../../src/chronaxis/execution/parallel_can_decode.py#L709)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_asc_floor"></a>
### `ParallelCANDecodeRead._asc_floor`

读一个ASC文件到第一条要核对顺序的帧为止，返回它的分析时间。

```python
ParallelCANDecodeRead._asc_floor(item: 'ASCSpec')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。item为这个文件的ASCSpec。|

#### 返回说明

int纳秒；文件里没有这样的帧时为None。

#### 异常说明

文件头或这之前的行的格式错误（工作进程读到同样的行时也会报出）。用与工作进程相同的读取设置：只核所需帧顺序时只交出这些帧，其余行不逐行解析，所以很快读到第一条。

源码：[`src/chronaxis/execution/parallel_can_decode.py:745`](../../../src/chronaxis/execution/parallel_can_decode.py#L745)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_asc_floor-selected"></a>
### `ParallelCANDecodeRead._asc_floor.selected`

是否是要核对顺序的帧。

```python
ParallelCANDecodeRead._asc_floor.selected(frame: 'LegacyRawFrame')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。frame为原帧。|

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/parallel_can_decode.py:758`](../../../src/chronaxis/execution/parallel_can_decode.py#L758)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_stream_columns"></a>
### `ParallelCANDecodeRead._stream_columns`

按时间归并时边收边归并：工作进程还在读后面的文件时，已经确定不会被插队的行先交出去计算。

```python
ParallelCANDecodeRead._stream_columns(floors: list)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`floors`|list|是|无|位置或关键字。floors为各文件的行最早可能的时间（_time_floors的结果）。|

#### 返回说明

生成器，逐块交出归并后的CANColumnChunk，顺序与先收齐再归并（merge_time_order）相同。

#### 异常说明

读取、预算、块号不连续、文件内时间回退或报文没有时间。做法: 每个文件记一个“以后收到的行不会早于它”的时刻——还没开始读的文件用floors，读到一半的文件用已收到的最后一行的时刻，读完的文件不再限制。全部文件这个时刻的最小值记作H：时间早于H的行不会再被插队，按“时间、文件位置、文件内先后”归并后交出；等于H的行留到下一轮。一次交出不超过STREAM_ROWS行。内存: 已收未交的行超过内存份额时，改回先收齐（超出份额的写暂存）再归并，行为与关闭本开关时相同。

源码：[`src/chronaxis/execution/parallel_can_decode.py:772`](../../../src/chronaxis/execution/parallel_can_decode.py#L772)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_hold"></a>
### `ParallelCANDecodeRead._hold`

归并中已取出、尚未交出的行超过已预约空间时补足预约。

```python
ParallelCANDecodeRead._hold(loaded)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`loaded`|int|是|无|位置或关键字。归并中已取出、尚未交出的行当前所占字节数。|

#### 返回说明

None。

#### 异常说明

预算不足时原预算错误。取出的块、切出的前后两段和归并输出会短暂并存，所以按两倍加每文件1MiB计。

源码：[`src/chronaxis/execution/parallel_can_decode.py:884`](../../../src/chronaxis/execution/parallel_can_decode.py#L884)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_column_stream"></a>
### `ParallelCANDecodeRead._column_stream`

按文件内顺序交出一个文件已收齐的列块，供归并使用。

```python
ParallelCANDecodeRead._column_stream(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。文件位置。|

#### 返回说明

生成器，逐个交出CANColumnChunk。

#### 异常说明

SourceReadError为块号不连续、暂存截断或缺少文件结束标志；列块身份不符时CANBlockError。内存中的包解开后立即退还其预约；暂存中的包按写入顺序读回。

源码：[`src/chronaxis/execution/parallel_can_decode.py:894`](../../../src/chronaxis/execution/parallel_can_decode.py#L894)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-next_columns"></a>
### `ParallelCANDecodeRead.next_columns`

列块模式下返回按归并政策排好的下一个列块。

```python
ParallelCANDecodeRead.next_columns()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANColumnChunk（至少一行），序号列已是来源内的最终序号；来源结束返回None。

#### 异常说明

读取、预算、文件边界回退（文字与逐条模式相同）或“CAN归并输出时间回退”。按文件顺序接续：序号＝此前各文件的报文总数＋文件内序号，与逐条模式相同。按时间归并：序号为输出计数，与逐条模式相同。

源码：[`src/chronaxis/execution/parallel_can_decode.py:942`](../../../src/chronaxis/execution/parallel_can_decode.py#L942)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_check_column_times"></a>
### `ParallelCANDecodeRead._check_column_times`

核对输出时间不回退，规则与逐条模式逐条比较相同。

```python
ParallelCANDecodeRead._check_column_times(chunk)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|CANColumnChunk|是|无|位置或关键字。即将交出的列块。|

#### 返回说明

None。

#### 异常说明

SourceReadError('CAN归并输出时间回退')。没有时间的行不参与比较，并使下一行不与更早的行比较（逐条模式的原有行为）。

源码：[`src/chronaxis/execution/parallel_can_decode.py:1009`](../../../src/chronaxis/execution/parallel_can_decode.py#L1009)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-__iter__"></a>
### `ParallelCANDecodeRead.__iter__`

返回本次游标。

```python
ParallelCANDecodeRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

self。

#### 异常说明

无。

源码：[`src/chronaxis/execution/parallel_can_decode.py:1027`](../../../src/chronaxis/execution/parallel_can_decode.py#L1027)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-_boundary"></a>
### `ParallelCANDecodeRead._boundary`

说明文件边界回退及按日期的处理办法。

```python
ParallelCANDecodeRead._boundary(fact: dict) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`fact`|dict|是|无|位置或关键字。fact为当前文件的已接收事实。|

#### 返回说明

str。

#### 异常说明

无。

首个日期参照取已接收文件中最靠前且有日期的一份；只组织文字，不改变报错或时间。

返回类型：str。

源码：[`src/chronaxis/execution/parallel_can_decode.py:1031`](../../../src/chronaxis/execution/parallel_can_decode.py#L1031)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-__next__"></a>
### `ParallelCANDecodeRead.__next__`

返回按明确归并政策排序的下一记录。

```python
ParallelCANDecodeRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

DecodedCANRecord。

#### 异常说明

EOF或读取/预算错。

源码：[`src/chronaxis/execution/parallel_can_decode.py:1046`](../../../src/chronaxis/execution/parallel_can_decode.py#L1046)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ParallelCANDecodeRead-close"></a>
### `ParallelCANDecodeRead.close`

释放本次进程、块和登记暂存。

```python
ParallelCANDecodeRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

清理失败可重试。

源码：[`src/chronaxis/execution/parallel_can_decode.py:1098`](../../../src/chronaxis/execution/parallel_can_decode.py#L1098)（行号对应 Chronaxis 0.7.0 源码）。
