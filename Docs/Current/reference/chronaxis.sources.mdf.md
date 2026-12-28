# `chronaxis.sources.mdf`

把MDF 4总线记录接入分析：与ASC、BLF、原始报文CSV相同的逐帧接口，另能整段给出（MF4-01/A5）。

职责: 按文件头与配置定出时间参照；只交出要的报文，其余只计帧数与首末时间；能整段处理的一段一次给出，不为每一帧建记录。
输入: MDFSpec。输出: RawCANRecord，或peek_run给出的一段（MDFRun）。
时间: 文件头是UTC时，absolute直接用它，不需要时区；当地时刻＝UTC＋文件写的时差（没写时用配置的timezone，都没有时按UTC写）。
    文件头注明是当地时间时，absolute需要配置写timezone。文件写了时差、配置又写了不同的timezone时报错。文件头时刻为0当作没有日期。
    relative的坐标与BLF相同：有日期时是当地时刻的纳秒数，没有日期时是距开始的纳秒数。
约束: 时间全程是整数纳秒；帧已按时间排好，同一文件内不会倒退。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)、[CANGroups](chronaxis.sources.mdf_can.md#api-CANGroups)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)、[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`MDFClock`](#api-MDFClock)|一个文件的时间参照。anchor_ns为记录开始的当地时刻（没有日期时为None）；analysis_ns、record_ns加上帧的时间就是分析时间与导出用的记录时刻；|
|[`file_clock`](#api-file_clock)|按模块说明里的规则定出时间参照。|
|[`file_clock.fail`](#api-file_clock-fail)||
|[`first_times`](#api-first_times)|各文件第一帧的分析时间。|
|[`clock_notes`](#api-clock_notes)|只记了UTC、没有时差的文件：日期照UTC写，提醒怎样改成当地时间。|
|[`zone_text`](#api-zone_text)|时差的写法，如+08:00。|
|[`MDFRun`](#api-MDFRun)|连续交出的一段帧。frames只有要交出的帧；rows为它们在文件里是第几帧（从0起）；times为它们的分析时间；|
|[`MDFRead`](#api-MDFRead)|一个MDF 4总线记录的读取器：可以逐帧迭代，也可以整段取（peek_run、commit_run、leave_run，用法与原始报文CSV的相同）。|
|[`MDFRead.__init__`](#api-MDFRead-__init__)|打开文件，定出时间参照与CAN记录组。|
|[`MDFRead.closed`](#api-MDFRead-closed)|是否已关闭。|
|[`MDFRead.notes`](#api-MDFRead-notes)|读的过程中要告诉用户的事。|
|[`MDFRead.__enter__`](#api-MDFRead-__enter__)||
|[`MDFRead.__exit__`](#api-MDFRead-__exit__)|关闭文件。|
|[`MDFRead.close`](#api-MDFRead-close)|关闭文件并退还额度；可以重复调用。|
|[`MDFRead.edges`](#api-MDFRead-edges)|不读中间的数据，得到第一帧与最后一帧的分析时间。|
|[`MDFRead.frame_parts`](#api-MDFRead-frame_parts)|整批给出全部帧，供转换、统计使用；与逐帧迭代二选一。|
|[`MDFRead._passed`](#api-MDFRead-_passed)|走过了若干帧。|
|[`MDFRead._load`](#api-MDFRead-_load)|装入下一段要交出的帧；中间没有要交出的只计数。|
|[`MDFRead._wanted`](#api-MDFRead-_wanted)|要交出哪些帧，见CANGroups.parts。|
|[`MDFRead.__iter__`](#api-MDFRead-__iter__)||
|[`MDFRead.__next__`](#api-MDFRead-__next__)|取下一帧。|
|[`MDFRead.frame`](#api-MDFRead-frame)|建一条原帧，字段含义与python-can读BLF得到的相同：CAN FD帧的dlc为字节数。|
|[`MDFRead.run_done`](#api-MDFRead-run_done)|是否正停在两段之间。|
|[`MDFRead.peek_run`](#api-MDFRead-peek_run)|看下一段要交出的帧；随后用commit_run整段计入，或用leave_run改为逐帧取。|
|[`MDFRead.commit_run`](#api-MDFRead-commit_run)|整段计入，效果与逐帧取完这一段相同。|
|[`MDFRead.leave_run`](#api-MDFRead-leave_run)|这一段改为逐帧取。|
|[`MDFRead.run_frame`](#api-MDFRead-run_frame)|为一段里的某一帧建原帧，供调用方确定这种报文怎样解码。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from ..legacy.records import LegacyRawFrame
from ..results.budget import ResourceBudget, _cleanup_owner
from ..results.direct_frames import EXTENDED_BIT, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_ERROR, KIND_FD, KIND_REMOTE
from ..timebase.conversion import checked_add_ns
from .mdf_blocks import MDF4File, MDFError
from .mdf_can import CANFrames, CANGroups
from .mdf_spec import MDFSpec
from .raw_can import CANTextError, RawCANRecord
```

</details>

<a id="api-MDFClock"></a>
## `MDFClock`

一个文件的时间参照。anchor_ns为记录开始的当地时刻（没有日期时为None）；analysis_ns、record_ns加上帧的时间就是分析时间与导出用的记录时刻；
zone_minutes为当地时刻所用的时差，不知道时为None。

```python
class MDFClock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`anchor_ns`|int &#124; None|是|无|记录开始的当地时刻（纳秒）；没有日期时为None。|
|`analysis_ns`|int|是|无|加上帧的时间就是分析时间。|
|`record_ns`|int|是|无|加上帧的时间就是导出用的记录时刻。|
|`zone_minutes`|int &#124; None|是|无|当地时刻所用的时差（分钟）；不知道时为None。|

源码：[`src/chronaxis/sources/mdf.py:32`](../../../src/chronaxis/sources/mdf.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_clock"></a>
## `file_clock`

按模块说明里的规则定出时间参照。

```python
file_clock(file: MDF4File, spec: MDFSpec) -> MDFClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。打开的文件；spec (MDFSpec): 声明。|
|`spec`|[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)|是|无|位置或关键字。spec (MDFSpec): 声明。|

### 返回说明

MDFClock。

### 异常说明

CANTextError为缺日期、缺时区、时区与文件不符，或时差不合理。

返回类型：[MDFClock](chronaxis.sources.mdf.md#api-MDFClock)。

源码：[`src/chronaxis/sources/mdf.py:41`](../../../src/chronaxis/sources/mdf.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_clock-fail"></a>
### `file_clock.fail`



```python
file_clock.fail(message: str) -> CANTextError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`message`|str|是|无|位置或关键字。说明。|

#### 返回说明

带文件名的错误。

#### 异常说明

无。

返回类型：[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)。

源码：[`src/chronaxis/sources/mdf.py:44`](../../../src/chronaxis/sources/mdf.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-first_times"></a>
## `first_times`

各文件第一帧的分析时间。

```python
first_times(specs: tuple) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`specs`|tuple|是|无|位置或关键字。MDFSpec。|

### 返回说明

纳秒列表；没有帧的文件是0，读它时马上就会读完。

### 异常说明

见MDFRead。只读每个文件的开头。

返回类型：list。

源码：[`src/chronaxis/sources/mdf.py:73`](../../../src/chronaxis/sources/mdf.py#L73)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-clock_notes"></a>
## `clock_notes`

只记了UTC、没有时差的文件：日期照UTC写，提醒怎样改成当地时间。

```python
clock_notes(specs: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`specs`|tuple|是|无|位置或关键字。各文件的声明，只看MDFSpec。|

### 返回说明

英文说明，最多一条。

### 异常说明

见MDFRead。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf.py:83`](../../../src/chronaxis/sources/mdf.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-zone_text"></a>
## `zone_text`

时差的写法，如+08:00。

```python
zone_text(minutes: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`minutes`|int|是|无|位置或关键字。分钟。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf.py:98`](../../../src/chronaxis/sources/mdf.py#L98)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRun"></a>
## `MDFRun`

连续交出的一段帧。frames只有要交出的帧；rows为它们在文件里是第几帧（从0起）；times为它们的分析时间；
end、end_stamp为走完这一段时走过的帧数与最后一帧的时刻，含不交出的。

```python
class MDFRun
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)|是|无|要交出的帧。|
|`rows`|np.ndarray|是|无|它们在文件里是第几帧，从0起。|
|`times`|np.ndarray|是|无|它们的分析时间（int64纳秒）。|
|`end`|int|是|无|走完这一段时一共走过多少帧，含不交出的。|
|`end_stamp`|int|是|无|走过的最后一帧的时刻，含不交出的。|

源码：[`src/chronaxis/sources/mdf.py:104`](../../../src/chronaxis/sources/mdf.py#L104)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead"></a>
## `MDFRead`

一个MDF 4总线记录的读取器：可以逐帧迭代，也可以整段取（peek_run、commit_run、leave_run，用法与原始报文CSV的相同）。

状态: local_time为文件头注明是当地时间；count为已经走过的帧数（含没有交出的），first_ns、last_ns为走过的帧的最早、最晚分析时间；exhausted为已经没有帧可交出。读完、出错都会关闭文件。

```python
MDFRead(spec: MDFSpec, budget: ResourceBudget, *, check_cancel: object=None, retain_original: bool=False, retain_source_time: bool=False, emit_frame_ids: 'Iterable | None'=None, channel: 'int | None'=None, pool: object=None) -> None
```


源码：[`src/chronaxis/sources/mdf.py:114`](../../../src/chronaxis/sources/mdf.py#L114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-__init__"></a>
### `MDFRead.__init__`

打开文件，定出时间参照与CAN记录组。

```python
MDFRead.__init__(spec: MDFSpec, budget: ResourceBudget, *, check_cancel: object=None, retain_original: bool=False, retain_source_time: bool=False, emit_frame_ids: 'Iterable | None'=None, channel: 'int | None'=None, pool: object=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)|是|无|位置或关键字。声明；budget (ResourceBudget): 内存额度；check_cancel (object): 可选的无参取消回调；retain_original (bool): 二进制文件 没有原文，与BLF一样不起作用；retain_source_time (bool): 记录里带上导出用的记录时刻；emit_frame_ids (Iterable &#124; None): 只交出这些报文ID；|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget (ResourceBudget): 内存额度|
|`check_cancel`|object|否|None|仅关键字。check_cancel (object): 可选的无参取消回调|
|`retain_original`|bool|否|False|仅关键字。retain_original (bool): 二进制文件     没有原文，与BLF一样不起作用|
|`retain_source_time`|bool|否|False|仅关键字。retain_source_time (bool): 记录里带上导出用的记录时刻|
|`emit_frame_ids`|Iterable &#124; None|否|None|仅关键字。emit_frame_ids (Iterable &#124; None): 只交出这些报文ID；channel (int &#124; None): 与emit_frame_ids一起给时只交出这个通道（从0起）|
|`channel`|int &#124; None|否|None|仅关键字。与emit_frame_ids一起给时只交出这个通道（从0起）；pool (object): 可选线程池，用来解压。|
|`pool`|object|否|None|仅关键字。pool (object): 可选线程池，用来解压。|

#### 返回说明

None。

#### 异常说明

MDFError、CANTextError、OSError、额度与取消；失败时已关闭文件。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:120`](../../../src/chronaxis/sources/mdf.py#L120)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-closed"></a>
### `MDFRead.closed`

是否已关闭。

```python
MDFRead.closed: bool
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

源码：[`src/chronaxis/sources/mdf.py:149`](../../../src/chronaxis/sources/mdf.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-notes"></a>
### `MDFRead.notes`

读的过程中要告诉用户的事。

```python
MDFRead.notes: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

英文句子的元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf.py:154`](../../../src/chronaxis/sources/mdf.py#L154)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-__enter__"></a>
### `MDFRead.__enter__`



```python
MDFRead.__enter__() -> 'MDFRead'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[MDFRead](chronaxis.sources.mdf.md#api-MDFRead)。

源码：[`src/chronaxis/sources/mdf.py:158`](../../../src/chronaxis/sources/mdf.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-__exit__"></a>
### `MDFRead.__exit__`

关闭文件。

```python
MDFRead.__exit__(*_: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`_`|object|否|()|可变位置。异常信息，不使用。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:162`](../../../src/chronaxis/sources/mdf.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-close"></a>
### `MDFRead.close`

关闭文件并退还额度；可以重复调用。

```python
MDFRead.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:166`](../../../src/chronaxis/sources/mdf.py#L166)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-edges"></a>
### `MDFRead.edges`

不读中间的数据，得到第一帧与最后一帧的分析时间。

```python
MDFRead.edges() -> 'tuple | None'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

两个纳秒数，没有帧时都是None；要读完才知道的文件返回None。

#### 异常说明

见CANGroups.edges。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/sources/mdf.py:175`](../../../src/chronaxis/sources/mdf.py#L175)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-frame_parts"></a>
### `MDFRead.frame_parts`

整批给出全部帧，供转换、统计使用；与逐帧迭代二选一。

```python
MDFRead.frame_parts() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANFrames的迭代器。

#### 异常说明

见CANGroups.parts。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf.py:180`](../../../src/chronaxis/sources/mdf.py#L180)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-_passed"></a>
### `MDFRead._passed`

走过了若干帧。

```python
MDFRead._passed(count: int, stamp: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。本文件内走过的总数；stamp (int): 最后走过的一帧的时间。|
|`stamp`|int|是|无|位置或关键字。stamp (int): 最后走过的一帧的时间。|

#### 返回说明

None。

#### 异常说明

时间超出范围时的换算错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:184`](../../../src/chronaxis/sources/mdf.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-_load"></a>
### `MDFRead._load`

装入下一段要交出的帧；中间没有要交出的只计数。

```python
MDFRead._load() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool，False为读完。

#### 异常说明

见CANGroups.parts。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf.py:188`](../../../src/chronaxis/sources/mdf.py#L188)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-_wanted"></a>
### `MDFRead._wanted`

要交出哪些帧，见CANGroups.parts。

```python
MDFRead._wanted(identifier: np.ndarray, channel: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`identifier`|np.ndarray|是|无|位置或关键字。含扩展标志的ID；channel (np.ndarray): 从1起的通道号。|
|`channel`|np.ndarray|是|无|位置或关键字。channel (np.ndarray): 从1起的通道号。|

#### 返回说明

布尔数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf.py:215`](../../../src/chronaxis/sources/mdf.py#L215)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-__iter__"></a>
### `MDFRead.__iter__`



```python
MDFRead.__iter__() -> 'MDFRead'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[MDFRead](chronaxis.sources.mdf.md#api-MDFRead)。

源码：[`src/chronaxis/sources/mdf.py:221`](../../../src/chronaxis/sources/mdf.py#L221)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-__next__"></a>
### `MDFRead.__next__`

取下一帧。

```python
MDFRead.__next__() -> RawCANRecord
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord。

#### 异常说明

StopIteration为读完；其余见_load。读完与出错都已关闭文件。

返回类型：[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)。

源码：[`src/chronaxis/sources/mdf.py:225`](../../../src/chronaxis/sources/mdf.py#L225)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-frame"></a>
### `MDFRead.frame`

建一条原帧，字段含义与python-can读BLF得到的相同：CAN FD帧的dlc为字节数。

```python
MDFRead.frame(frames: CANFrames, row: int, moment: int) -> LegacyRawFrame
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)|是|无|位置或关键字。一段；row (int): 第几帧；moment (int): 时间。|
|`row`|int|是|无|位置或关键字。row (int): 第几帧|
|`moment`|int|是|无|位置或关键字。moment (int): 时间。|

#### 返回说明

LegacyRawFrame。

#### 异常说明

无。

返回类型：[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)。

源码：[`src/chronaxis/sources/mdf.py:249`](../../../src/chronaxis/sources/mdf.py#L249)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-run_done"></a>
### `MDFRead.run_done`

是否正停在两段之间。

```python
MDFRead.run_done: bool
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

源码：[`src/chronaxis/sources/mdf.py:260`](../../../src/chronaxis/sources/mdf.py#L260)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-peek_run"></a>
### `MDFRead.peek_run`

看下一段要交出的帧；随后用commit_run整段计入，或用leave_run改为逐帧取。

```python
MDFRead.peek_run() -> 'MDFRun | None'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

MDFRun；这一段有错误帧、已经逐帧取过一部分、或文件读完时为None。

#### 异常说明

见_load。

返回类型：[MDFRun](chronaxis.sources.mdf.md#api-MDFRun) &#124; None。

源码：[`src/chronaxis/sources/mdf.py:264`](../../../src/chronaxis/sources/mdf.py#L264)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-commit_run"></a>
### `MDFRead.commit_run`

整段计入，效果与逐帧取完这一段相同。

```python
MDFRead.commit_run() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:277`](../../../src/chronaxis/sources/mdf.py#L277)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-leave_run"></a>
### `MDFRead.leave_run`

这一段改为逐帧取。

```python
MDFRead.leave_run() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf.py:283`](../../../src/chronaxis/sources/mdf.py#L283)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFRead-run_frame"></a>
### `MDFRead.run_frame`

为一段里的某一帧建原帧，供调用方确定这种报文怎样解码。

```python
MDFRead.run_frame(piece: MDFRun, index: int) -> LegacyRawFrame
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`piece`|[MDFRun](chronaxis.sources.mdf.md#api-MDFRun)|是|无|位置或关键字。peek_run的返回值；index (int): 第几个要交出的。|
|`index`|int|是|无|位置或关键字。index (int): 第几个要交出的。|

#### 返回说明

LegacyRawFrame。

#### 异常说明

无。

返回类型：[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)。

源码：[`src/chronaxis/sources/mdf.py:287`](../../../src/chronaxis/sources/mdf.py#L287)（行号对应 Chronaxis 0.7.0 源码）。
