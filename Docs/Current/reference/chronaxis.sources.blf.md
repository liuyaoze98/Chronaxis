# `chronaxis.sources.blf`

为普通分析与高性能积分器读取BLF文件。

读法有两种，读出的帧、帧序号与各帧时间相同（由test_blf_blocks逐项核对：各类对象、不规整与损坏的内容、任意位置截断）：
- 逐帧读取：沿用python-can的BLFReader，每帧建一个消息对象。要全部帧的读法（导出原帧、高性能积分器、旧式来源、
  input_check为full的检查）用它。
- 整块扫描（PERF-ROUND3-01，见blf_blocks）：只挑目标帧的读法由本模块解压容器、遍历对象头，按通道和报文ID挑帧，
  只给挑中的帧建消息对象；其余帧只计帧数、首末时间与时间先后。文件头仍由python-can读取。预算余量不足
  （少于BLOCK_HEADROOM）或环境变量CHRONAXIS_BLF_BLOCKS=0时保持逐帧读取。`inspect`统计全部帧时也按块取列统计。
python-can以后若改变BLF解析的行为，整块扫描不会自动跟着变，由专项测试在所支持的python-can版本上发现差异。

只保留当前报文，DBC由混合来源共用一次。账本计入本层对象；第三方解压器内部
分配与原BLF路径一样不代表硬RSS上限。不扫描文件、不补日期、不改原帧字段。
BLF没有公开规范：文件头起点是不带时区的日期时间（Windows SYSTEMTIME，到毫秒），对象时间为
相对它的偏移。python-can按UTC数值换算文件头，得到的秒数即“记录时钟”；声明时区后，absolute
分析时间为记录时钟减时区。文件头无效时读取库返回0，视为没有日期。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)

## 对象导航

|对象|用途|
|---|---|
|[`BLFSpec`](#api-BLFSpec)|单文件BLF声明；offset_ns仅平移分析坐标，原timestamp不改。|
|[`BLFSpec.__post_init__`](#api-BLFSpec-__post_init__)|核对静态路径、偏移、时区与开始时刻，不打开输入。失败抛类型或范围错误。|
|[`BLFRead`](#api-BLFRead)|持有一个真实BLFReader与当前迭代器，EOF、失败、取消均关闭本次文件。|
|[`BLFRead.__init__`](#api-BLFRead-__init__)|接管真实文件并打开BLF库读取器，构造失败附恢复owner。|
|[`BLFRead._start_blocks`](#api-BLFRead-_start_blocks)|只挑目标帧的读法在条件满足时改用整块扫描（PERF-ROUND3-01）。|
|[`BLFRead._next_selected`](#api-BLFRead-_next_selected)|整块扫描：取下一个挑中的帧，并把它之前跳过的帧按逐帧读取的规则计入首末时间与顺序检查。|
|[`BLFRead._skip`](#api-BLFRead-_skip)|把一块里第lo到hi-1帧（都没被挑中）计入首末时间与顺序检查，结果与逐帧处理相同。|
|[`BLFRead._span`](#api-BLFRead-_span)|把一段原始秒不降、都在安全范围内的帧成批计入。|
|[`BLFRead._skipped_frame`](#api-BLFRead-_skipped_frame)|按逐帧读取的规则计入一个没被挑中的帧；各分支与__next__里非目标帧的处理逐句对应。|
|[`BLFRead.selected_block`](#api-BLFRead-selected_block)|整块扫描时把下一块里挑中的帧一次给出（PERF-ROUND3-01/G6）；随后用take_block整批计入，或照常逐帧迭代。|
|[`BLFRead.block_done`](#api-BLFRead-block_done)|整块扫描时当前块里挑中的帧是否已取完（或还没有装入块）。|
|[`BLFRead.leave_block`](#api-BLFRead-leave_block)|调用方看过selected_block给出的块后决定不整批处理：这一块留给逐帧迭代。|
|[`BLFRead.take_block`](#api-BLFRead-take_block)|把selected_block给出的那一块整批计入：效果与把这一块逐帧取完相同（首末时间、顺序比较点、帧数）。|
|[`BLFRead.frame_blocks`](#api-BLFRead-frame_blocks)|按块给出本文件的全部帧（PERF-ROUND3-01，供`inspect`按列统计），不为每一帧建消息对象。|
|[`BLFRead.export_delta`](#api-BLFRead-export_delta)|记录时间相对读取库秒数换算值的固定差（纳秒）。|
|[`BLFRead._configure_clock`](#api-BLFRead-_configure_clock)|按文件头确定记录时钟、日期参照及分析平移。|
|[`BLFRead._boundary_error`](#api-BLFRead-_boundary_error)|组织投影路径上的时间回退错误。|
|[`BLFRead.closed`](#api-BLFRead-closed)|返回本层所有文件和费用是否已释放。|
|[`BLFRead._mapped`](#api-BLFRead-_mapped)|把安全范围内的原始秒精确换算成分析纳秒。|
|[`BLFRead.first_ns`](#api-BLFRead-first_ns)|返回已读帧的最早分析纳秒，读取时才精确换算。|
|[`BLFRead.last_ns`](#api-BLFRead-last_ns)|返回已读帧的最晚分析纳秒，读取时才精确换算。|
|[`BLFRead.last_order_ns`](#api-BLFRead-last_order_ns)|返回最近一次顺序检查帧的分析纳秒（含前文件延续值）。|
|[`BLFRead.__iter__`](#api-BLFRead-__iter__)|返回同次迭代器，不重复打开文件。|
|[`BLFRead.__next__`](#api-BLFRead-__next__)|读取下一实际帧，先按ID选择再转换；失败保原异常并清理。|
|[`BLFRead.close`](#api-BLFRead-close)|关闭本次库迭代器和文件再释放费用；失败保留owner以便重试。|
|[`_UntimedBLFRecord`](#api-_UntimedBLFRecord)|内部按需消息：保存真实输入身份与载荷，明确没有采集分析时间，禁止原帧导出。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from ..legacy.worker import _frame
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..timebase.conversion import convert_time, checked_add_ns, require_int64_ns, INT64_MAX
from .file_boundaries import boundary_message
from .raw_can import RawCANRecord, CANTextError
```

</details>

<a id="api-BLFSpec"></a>
## `BLFSpec`

单文件BLF声明；offset_ns仅平移分析坐标，原timestamp不改。

```python
class BLFSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|输入.blf文件的Path，初始化只检查声明，不打开文件。|
|`offset_ns`|int|否|0|分析坐标偏移，默认0纳秒；保留原始报文时间。|
|`timezone_offset_minutes`|int &#124; None|否|None|absolute时文件头所用时区；relative为None。|
|`file_offset_ns`|int|否|0|offset_ns中逐文件的部分；没有日期的文件导出时用它接续。|
|`start_ns`|int &#124; None|否|None|显式记录开始时刻（不带时区的当地时间纳秒），替代文件头日期。|

源码：[`src/chronaxis/sources/blf.py:38`](../../../src/chronaxis/sources/blf.py#L38)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFSpec-__post_init__"></a>
### `BLFSpec.__post_init__`

核对静态路径、偏移、时区与开始时刻，不打开输入。失败抛类型或范围错误。

```python
BLFSpec.__post_init__()
```

参数：无显式参数。


源码：[`src/chronaxis/sources/blf.py:46`](../../../src/chronaxis/sources/blf.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead"></a>
## `BLFRead`

持有一个真实BLFReader与当前迭代器，EOF、失败、取消均关闭本次文件。

```python
BLFRead(spec, budget, *, check_cancel=None, retain_original=False, retain_source_time=False, selected_ids=None, emit_frame_ids=None, channel=None, projection_only=False, time_check_all=False, time_scope='source', frame_only=False, binary_time=False, previous_order_ns=None)
```


源码：[`src/chronaxis/sources/blf.py:59`](../../../src/chronaxis/sources/blf.py#L59)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-__init__"></a>
### `BLFRead.__init__`

接管真实文件并打开BLF库读取器，构造失败附恢复owner。

```python
BLFRead.__init__(spec, budget, *, check_cancel=None, retain_original=False, retain_source_time=False, selected_ids=None, emit_frame_ids=None, channel=None, projection_only=False, time_check_all=False, time_scope='source', frame_only=False, binary_time=False, previous_order_ns=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。单文件路径与分析时间偏移；原帧时间不被改写。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共享的受管理资源用量记录。|
|`check_cancel`|Callable &#124; None|否|None|仅关键字。取消检查回调；为None时无外部检查，回调异常原样退出并清理。|
|`retain_original`|bool|否|False|仅关键字。沿用原帧读取接口选项，当前实现按实际帧返回，不额外复制全文件。|
|`retain_source_time`|bool|否|False|仅关键字。True在记录中保留原时间；False不构造额外时间字段。|
|`selected_ids`|set[int] &#124; None|否|None|仅关键字。仅处理这些CAN ID；None不过滤，在转换时间和记录对象前先筛ID。|
|`emit_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。限定实际交付的报文ID集合。None交付全部已解析帧；筛选不自动缩小任务要求的时间检查和观测范围。|
|`channel`|int &#124; None|否|None|仅关键字。投影需要的内部零基通道，来自已解析来源声明；不用文件名推断。|
|`projection_only`|bool|否|False|仅关键字。True允许在auto路径只为目标帧建立完整模型；必须同时提供emit_frame_ids，其他情况下保留普通解析。|
|`time_check_all`|bool|否|False|仅关键字。True要求投影前检查全来源记录顺序；False由目标记录检查决定，不能掩盖上层明确要求的完整检查。|
|`time_scope`|str|否|'source'|仅关键字。纯BLF按需时间范围：source检查并观测全部记录；selected只采目标时间；none明确不采时间，仅用于无需时间的逐消息累计。时间归并不能使用none。|
|`frame_only`|bool|否|False|仅关键字。选择/时间选项来自已有消费者。 frame_only只供fast借用同次原消息，其时间和长度仍由fast检查|
|`binary_time`|bool|否|False|仅关键字。True沿纯BLF串行政策从二进制float秒转换时间；不增加另一份永久时间记录。|
|`previous_order_ns`|int &#124; None|否|None|仅关键字。前一文件的最后参与顺序检查时刻，整数纳秒；None表示尚无前值，用于连续文件边界检查。|

#### 返回说明

未读首帧的owner。

#### 异常说明

配置、文件头、预算或取消原错；失败不泄漏自有文件。

源码：[`src/chronaxis/sources/blf.py:62`](../../../src/chronaxis/sources/blf.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_start_blocks"></a>
### `BLFRead._start_blocks`

只挑目标帧的读法在条件满足时改用整块扫描（PERF-ROUND3-01）。

```python
BLFRead._start_blocks() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

条件: 读取器是python-can自己的BLFReader（测试替身保持逐帧读）；通道与报文ID都是整数；预算余量不少于BLOCK_HEADROOM（余量小的计划保持逐帧读，不因换读法而超预算）。环境变量CHRONAXIS_BLF_BLOCKS=0关闭整块扫描，用于对照测量。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:139`](../../../src/chronaxis/sources/blf.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_next_selected"></a>
### `BLFRead._next_selected`

整块扫描：取下一个挑中的帧，并把它之前跳过的帧按逐帧读取的规则计入首末时间与顺序检查。

```python
BLFRead._next_selected()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(消息, 本文件内的帧序号)。

#### 异常说明

StopIteration为文件读完；其余与逐帧读取同一文件时相同。

源码：[`src/chronaxis/sources/blf.py:167`](../../../src/chronaxis/sources/blf.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_skip"></a>
### `BLFRead._skip`

把一块里第lo到hi-1帧（都没被挑中）计入首末时间与顺序检查，结果与逐帧处理相同。

```python
BLFRead._skip(block: 'BLFBlock', lo: int, hi: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|BLFBlock|是|无|位置或关键字。当前块（BLFBlock）。|
|`lo`|int|是|无|位置或关键字。这一段第一帧在块内的下标。|
|`hi`|int|是|无|位置或关键字。这一段最后一帧之后的下标，大于lo。|

#### 返回说明

None。

#### 异常说明

CANTextError为时间回退；换算越界等错误与逐帧读取相同。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:204`](../../../src/chronaxis/sources/blf.py#L204)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_span"></a>
### `BLFRead._span`

把一段原始秒不降、都在安全范围内的帧成批计入。

```python
BLFRead._span(seconds: 'np.ndarray') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|np.ndarray|是|无|位置或关键字。seconds为非空float64数组。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:266`](../../../src/chronaxis/sources/blf.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_skipped_frame"></a>
### `BLFRead._skipped_frame`

按逐帧读取的规则计入一个没被挑中的帧；各分支与__next__里非目标帧的处理逐句对应。

```python
BLFRead._skipped_frame(seconds: float, sequence: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|float|是|无|位置或关键字。这一帧的原始秒。|
|`sequence`|int|是|无|位置或关键字。这一帧在本文件内的序号，报错时使用。|

#### 返回说明

None。

#### 异常说明

CANTextError为时间回退；换算越界与非有限时间按原样报出。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:276`](../../../src/chronaxis/sources/blf.py#L276)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-selected_block"></a>
### `BLFRead.selected_block`

整块扫描时把下一块里挑中的帧一次给出（PERF-ROUND3-01/G6）；随后用take_block整批计入，或照常逐帧迭代。

```python
BLFRead.selected_block()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(块, 挑中帧的下标数组)；现在不能整批处理时为None，调用方照常逐帧next。

#### 异常说明

读下一块时与逐帧读取相同的错误。不能整批处理的情形: 不是整块扫描的读法；当前块已经逐帧取过一部分；块里的对象长短交错得不规整、只能逐对象往下走；本文件还没有顺序比较点（每个文件的第一块）；这一块的时间不是全程不降、或早于上一块的结尾、或可能换算越界；读法不看时间、或要保留记录时间。这些情形逐帧处理会有额外的判断或报错，保持原样。单个BLF文件的串行读法（binary_time）在整块扫描时与其他读法用同一套时间换算，同样可以整批处理。文件读完时也返回None：调用方接着next会得到文件结束。

源码：[`src/chronaxis/sources/blf.py:318`](../../../src/chronaxis/sources/blf.py#L318)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-block_done"></a>
### `BLFRead.block_done`

整块扫描时当前块里挑中的帧是否已取完（或还没有装入块）。

```python
BLFRead.block_done: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool；不是整块扫描时为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/blf.py:381`](../../../src/chronaxis/sources/blf.py#L381)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-leave_block"></a>
### `BLFRead.leave_block`

调用方看过selected_block给出的块后决定不整批处理：这一块留给逐帧迭代。

```python
BLFRead.leave_block() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:385`](../../../src/chronaxis/sources/blf.py#L385)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-take_block"></a>
### `BLFRead.take_block`

把selected_block给出的那一块整批计入：效果与把这一块逐帧取完相同（首末时间、顺序比较点、帧数）。

```python
BLFRead.take_block(block: 'BLFBlock', chosen: 'np.ndarray') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|BLFBlock|是|无|位置或关键字。block为紧接着的上一次selected_block返回的块|
|`chosen`|np.ndarray|是|无|位置或关键字。chosen为那一次返回的挑中帧下标。|

#### 返回说明

(挑中帧在本文件内的序号, 挑中帧的分析时刻)，两个int64数组。

#### 异常说明

ValueError为没有先调用selected_block，或中间已逐帧取过。分析时刻的算式与逐帧读取相同：读取库的秒按精确二进制值、最近偶数舍入成纳秒，再加分析平移；selected_block已确认这些秒在安全范围内，换算与相加不会越界。

返回类型：tuple。

源码：[`src/chronaxis/sources/blf.py:389`](../../../src/chronaxis/sources/blf.py#L389)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-frame_blocks"></a>
### `BLFRead.frame_blocks`

按块给出本文件的全部帧（PERF-ROUND3-01，供`inspect`按列统计），不为每一帧建消息对象。

```python
BLFRead.frame_blocks(block_bytes: int=_BLOCK_BYTES)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block_bytes`|int|否|_BLOCK_BYTES|位置或关键字。block_bytes为每块解压后内容的目标字节数。|

#### 返回说明

BLFBlock的迭代器；不能按块读时为None（读取器不是python-can自己的BLFReader、已经开始逐帧读取、开关CHRONAXIS_BLF_BLOCKS=0或预算余量不足），调用方改用逐帧迭代。

#### 异常说明

预算错误。各块的帧合起来就是逐帧读取会交出的全部帧，先后相同；调用本方法后不要再逐帧迭代本对象。分析时间与记录时间由调用方用time_shift_ns、export_delta、anchor_ns按同样的算式得到。

源码：[`src/chronaxis/sources/blf.py:428`](../../../src/chronaxis/sources/blf.py#L428)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-export_delta"></a>
### `BLFRead.export_delta`

记录时间相对读取库秒数换算值的固定差（纳秒）。

```python
BLFRead.export_delta: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/blf.py:454`](../../../src/chronaxis/sources/blf.py#L454)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_configure_clock"></a>
### `BLFRead._configure_clock`

按文件头确定记录时钟、日期参照及分析平移。

```python
BLFRead._configure_clock() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

CANTextError为absolute读取但文件头没有有效日期且未写start；int64越界。记录时钟=读取库秒数+文件内固定差值（写start时把文件头换成start）；absolute分析再减时区，relative分析保持原读取库秒数加offset，不因start改变。

返回类型：None。

源码：[`src/chronaxis/sources/blf.py:458`](../../../src/chronaxis/sources/blf.py#L458)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_boundary_error"></a>
### `BLFRead._boundary_error`

组织投影路径上的时间回退错误。

```python
BLFRead._boundary_error(sequence: int, mapped: int) -> CANTextError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sequence`|int|是|无|位置或关键字。sequence为本文件内的原序号|
|`mapped`|int|是|无|位置或关键字。mapped为当前记录的分析纳秒。|

#### 返回说明

CANTextError。

#### 异常说明

无。

本文件首个检查时刻早于上一文件结尾时按分卷交界说明，否则沿用原记录回退文字。

返回类型：[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)。

源码：[`src/chronaxis/sources/blf.py:494`](../../../src/chronaxis/sources/blf.py#L494)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-closed"></a>
### `BLFRead.closed`

返回本层所有文件和费用是否已释放。

```python
BLFRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


源码：[`src/chronaxis/sources/blf.py:506`](../../../src/chronaxis/sources/blf.py#L506)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-_mapped"></a>
### `BLFRead._mapped`

把安全范围内的原始秒精确换算成分析纳秒。

```python
BLFRead._mapped(seconds: float) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|float|是|无|位置或关键字。已确认在安全开区间内的有限原始秒。|

#### 返回说明

int，精确舍入后加分析平移的纳秒，必在int64范围内。

#### 异常说明

无；越界或非有限的帧不进入本函数。

返回类型：int。

源码：[`src/chronaxis/sources/blf.py:510`](../../../src/chronaxis/sources/blf.py#L510)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-first_ns"></a>
### `BLFRead.first_ns`

返回已读帧的最早分析纳秒，读取时才精确换算。

```python
BLFRead.first_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/blf.py:521`](../../../src/chronaxis/sources/blf.py#L521)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-last_ns"></a>
### `BLFRead.last_ns`

返回已读帧的最晚分析纳秒，读取时才精确换算。

```python
BLFRead.last_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/blf.py:530`](../../../src/chronaxis/sources/blf.py#L530)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-last_order_ns"></a>
### `BLFRead.last_order_ns`

返回最近一次顺序检查帧的分析纳秒（含前文件延续值）。

```python
BLFRead.last_order_ns
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int或None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/blf.py:539`](../../../src/chronaxis/sources/blf.py#L539)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-__iter__"></a>
### `BLFRead.__iter__`

返回同次迭代器，不重复打开文件。

```python
BLFRead.__iter__()
```

参数：无显式参数。


源码：[`src/chronaxis/sources/blf.py:546`](../../../src/chronaxis/sources/blf.py#L546)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-__next__"></a>
### `BLFRead.__next__`

读取下一实际帧，先按ID选择再转换；失败保原异常并清理。

```python
BLFRead.__next__()
```

参数：无显式参数。


源码：[`src/chronaxis/sources/blf.py:550`](../../../src/chronaxis/sources/blf.py#L550)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFRead-close"></a>
### `BLFRead.close`

关闭本次库迭代器和文件再释放费用；失败保留owner以便重试。

```python
BLFRead.close()
```

参数：无显式参数。


源码：[`src/chronaxis/sources/blf.py:658`](../../../src/chronaxis/sources/blf.py#L658)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_UntimedBLFRecord"></a>
## `_UntimedBLFRecord`

内部按需消息：保存真实输入身份与载荷，明确没有采集分析时间，禁止原帧导出。

```python
class _UntimedBLFRecord
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|can.Message|是|无|由本次BLFReader实际提供的消息，保留原身份和载荷供同帧解码；未读取其时间。|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|产生此消息的输入BLF路径，用于错误定位。|
|`sequence`|int|是|无|当前文件内从0开始的原记录序号，包括此前跳过的非目标消息。|
|`time_ns`|None|否|None|明确未采集分析时间，不能用作零纳秒或归并键。|
|`raw_time`|None|否|None|二进制消息没有文本时间原文，本内部记录不伪造文字。|
|`line_number`|None|否|None|BLF没有文本行号，定位使用sequence。|

### 返回说明

有限内部记录。

### 异常说明

工厂以真实解析输入构造。生命周期仅覆盖同次解码和有界传输；不作为公开RawCANRecord或时间线样本。

源码：[`src/chronaxis/sources/blf.py:675`](../../../src/chronaxis/sources/blf.py#L675)（行号对应 Chronaxis 0.7.0 源码）。
