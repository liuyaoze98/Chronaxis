# `chronaxis.sources.raw_csv`

按明确列映射和时间格式直接读取原始CAN报文CSV，得到原始报文和行位置；不先转换为ASC。DBC解码由上层继续处理。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[CANCSVLayout](chronaxis.sources.raw_csv_layout.md#api-CANCSVLayout)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[CSVBatchPlan](chronaxis.sources.raw_csv_batch.md#api-CSVBatchPlan)、[CSVBatchUnavailable](chronaxis.sources.raw_csv_batch.md#api-CSVBatchUnavailable)、[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)、[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`CSVTimeSpec`](#api-CSVTimeSpec)|声明时间文字含义，固定偏移只施加一次，不用电脑日期或时区补值。|
|[`CSVTimeSpec.__post_init__`](#api-CSVTimeSpec-__post_init__)|校验时间政策。|
|[`CANCSVSpec`](#api-CANCSVSpec)|冻结单文件原始报文来源；布局/时间声明不打开输入或加载DBC。|
|[`CANCSVSpec.__post_init__`](#api-CANCSVSpec-__post_init__)|检查来源配置的字段类型、取值及相互关系，不读取数据文件。|
|[`_uint`](#api-_uint)|解析明确进制的非负整数。|
|[`_payload`](#api-_payload)|严格读取十六进制载荷，不补零/截短。|
|[`CSVClock`](#api-CSVClock)|保存一次来源的时间进度，默认拒绝回退，显式阈值才把大幅日内回退解释为次日。|
|[`CSVClock.__init__`](#api-CSVClock-__init__)|只建立状态。|
|[`CSVClock.parse`](#api-CSVClock-parse)|按声明转换并推进。|
|[`_csv_frame`](#api-_csv_frame)|把已明确映射的列转换成原帧，不按载荷/ID大小猜帧型。|
|[`_CSVLines`](#api-_CSVLines)|把一次有界表记录的物理行交给标准CSV解析器，位置/字节累计由父reader持有。|
|[`_CSVLines.__init__`](#api-_CSVLines-__init__)|借用父对象。|
|[`_CSVLines.__iter__`](#api-_CSVLines-__iter__)|不重新打开文件。|
|[`_CSVLines.__next__`](#api-_CSVLines-__next__)|提供一个实际物理行。|
|[`CANCSVRead`](#api-CANCSVRead)|拥有一个文件、CSV语法迭代器和时钟，正常/失败/取消均关闭自有资源。|
|[`CANCSVRead.__init__`](#api-CANCSVRead-__init__)|预约并只读打开一次。|
|[`CANCSVRead.closed`](#api-CANCSVRead-closed)|查看本对象负责的资源是否已经全部关闭。|
|[`CANCSVRead.__iter__`](#api-CANCSVRead-__iter__)|迭代同次扫描。|
|[`CANCSVRead._next_row`](#api-CANCSVRead-_next_row)|取得一条有界CSV表记录。|
|[`CANCSVRead._initialize`](#api-CANCSVRead-_initialize)|按声明跳过记录/绑定表头一次。|
|[`CANCSVRead._prepare_batch`](#api-CANCSVRead-_prepare_batch)|表头绑定之后决定是否整批解析。|
|[`CANCSVRead._observe`](#api-CANCSVRead-_observe)|把一段已读行的时间并入first_ns、last_ns。|
|[`CANCSVRead._row_record`](#api-CANCSVRead-_row_record)|把一条已分列的表记录变成原始CAN记录；逐行解析的全部规则都在这里，整批解析读不通的行也走这里。|
|[`CANCSVRead._next_plain`](#api-CANCSVRead-_next_plain)|逐行解析，取下一条要交出的记录。|
|[`CANCSVRead._switch_plain`](#api-CANCSVRead-_switch_plain)|从文件的某个位置起改回逐行解析。|
|[`CANCSVRead._read_block`](#api-CANCSVRead-_read_block)|读入下一块以换行符结尾的字节。|
|[`CANCSVRead._resolve_flags`](#api-CANCSVRead-_resolve_flags)|为缺帧格式或CAN FD标志列的来源，按（通道，ID）向调用方的查询函数取帧格式。|
|[`CANCSVRead._slow_record`](#api-CANCSVRead-_slow_record)|把块里的一行交给逐行解析。|
|[`CANCSVRead._fast_records`](#api-CANCSVRead-_fast_records)|为整批读通的若干行逐条建立记录。|
|[`CANCSVRead._block_pieces`](#api-CANCSVRead-_block_pieces)|按行的先后处理一块：整批读通的行整段核对时间并建记录，其余的行交逐行解析。|
|[`CANCSVRead.column_pieces`](#api-CANCSVRead-column_pieces)|供直接导出按块取全部行的帧字段，不逐条建记录。|
|[`CANCSVRead._column_block`](#api-CANCSVRead-_column_block)|取一块的解析结果并按行的先后切成各段。|
|[`CANCSVRead._next_piece`](#api-CANCSVRead-_next_piece)|整批解析时取下一项：一段整批读通且要交出的行，或逐行解析出的一条记录。|
|[`CANCSVRead._next_batch`](#api-CANCSVRead-_next_batch)|整批解析，取下一条要交出的记录。|
|[`CANCSVRead.run_done`](#api-CANCSVRead-run_done)|能整段给出的读法里（见peek_run），是否正停在两段之间（没有哪一段在逐条交出）。|
|[`CANCSVRead._runs_offered`](#api-CANCSVRead-_runs_offered)|这个读取器现在是否按段给出要交出的行。|
|[`CANCSVRead.peek_run`](#api-CANCSVRead-peek_run)|限定了ID的整批解析里（只交出指定ID，或按ID跳行），看下一段要交出的行（PERF-ROUND3-01/G4），供调用方整段解码；|
|[`CANCSVRead.commit_run`](#api-CANCSVRead-commit_run)|peek_run给出的那一段已由调用方整段处理：行号与计数推进到这一段的最后一行，与逐条交出完这一段时相同。|
|[`CANCSVRead.leave_run`](#api-CANCSVRead-leave_run)|调用方看过peek_run给出的那一段后决定不整段处理：这一段改为逐条交出。|
|[`CANCSVRead.run_frame`](#api-CANCSVRead-run_frame)|为一段里的某一行建一条原帧（内容与逐条交出时相同），供调用方确定这种报文怎样解码。|
|[`CANCSVRead.__next__`](#api-CANCSVRead-__next__)|返回下一原始CAN记录。|
|[`CANCSVRead.close`](#api-CANCSVRead-close)|关闭文件和解析状态再归还自有预算，可重试。|
|[`CANCSVRead.__enter__`](#api-CANCSVRead-__enter__)|提供受控读取上下文。|
|[`CANCSVRead.__exit__`](#api-CANCSVRead-__exit__)|保留原错并收尾。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from dataclasses import dataclass, field
from datetime import timezone, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
from ..legacy.records import LegacyRawFrame
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..results.errors import BudgetExceededError
from ..timebase.conversion import convert_time, checked_add_ns, parse_datetime_ns, require_int64_ns
from .raw_can import RawCANRecord, CANTextError
from .raw_csv_batch import CSVBatchPlan, CSVBatchUnavailable, CSVBlock, CSV_BLOCK_BYTES, SCAN_COST_FACTOR, scan_csv_block
from .raw_csv_layout import CANCSVLayout, MAX_COLUMNS
```

</details>

<a id="api-CSVTimeSpec"></a>
## `CSVTimeSpec`

声明时间文字含义，固定偏移只施加一次，不用电脑日期或时区补值。

```python
class CSVTimeSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`format`|str|否|'numeric'|numeric、clock、clock-ms-us-v1或iso8601，必须显式选择。|
|`unit`|str|否|'s'|numeric的s/ms/us/ns，其他格式只接受默认s，避免无效配置。|
|`offset_ns`|int|否|0|数值固定平移；日内时间可据明确原点映射到会话。|
|`timezone_offset_minutes`|int &#124; None|否|None|仅ISO无时区文本的显式补充。 None表示不为ISO文本补时区；无时区ISO值需显式提供偏移。|
|`rollover_min_drop_ns`|int &#124; None|否|None|两种日内格式可选：回退至少此纳秒数才按次日解释。|

源码：[`src/chronaxis/sources/raw_csv.py:51`](../../../src/chronaxis/sources/raw_csv.py#L51)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVTimeSpec-__post_init__"></a>
### `CSVTimeSpec.__post_init__`

校验时间政策。

```python
CSVTimeSpec.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

类型、格式、单位、时区或午夜规则非法。

本函数直接报告的具体错误：

- `ValueError`：`Unsupported CSV time format or unit` - `ValueError`：`Non-numeric times cannot have a numeric unit` - `ValueError`：`Only ISO times can have a time zone offset in whole minutes` - `ValueError`：`The midnight threshold needs a time-of-day format and integer nanoseconds between 0 and one day`

源码：[`src/chronaxis/sources/raw_csv.py:60`](../../../src/chronaxis/sources/raw_csv.py#L60)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVSpec"></a>
## `CANCSVSpec`

冻结单文件原始报文来源；布局/时间声明不打开输入或加载DBC。

```python
class CANCSVSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|CSV/TXT只是文件名，不用于推断格式。|
|`layout`|[CANCSVLayout](chronaxis.sources.raw_csv_layout.md#api-CANCSVLayout)|是|无|编码、分隔符、列/中文映射及明确固定值。|
|`time`|[CSVTimeSpec](chronaxis.sources.raw_csv.md#api-CSVTimeSpec)|否|调用 CSVTimeSpec() 生成|时间解释单独声明。|
|`id_base`|int &#124; str|否|'auto'|0x十六进制、0b二进制、无前缀十进制；裸十六进制表可显式选16。|
|`length_base`|int|否|10|DLC/字节数列的明确进制，原始CSV的0x08应设16。|
|`channel_origin`|int|否|0|原列从0或1开始，统一转换为0基通道。|
|`payload_style`|str|否|'spaced'|spaced逐字节，或contiguous连续偶数位十六进制。|

源码：[`src/chronaxis/sources/raw_csv.py:81`](../../../src/chronaxis/sources/raw_csv.py#L81)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVSpec-__post_init__"></a>
### `CANCSVSpec.__post_init__`

检查来源配置的字段类型、取值及相互关系，不读取数据文件。

```python
CANCSVSpec.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

声明类型或不支持选项。

本函数直接报告的具体错误：

- `TypeError`：`CANCSVSpec needs a Path, a CANCSVLayout and a CSVTimeSpec` - `ValueError`：`Raw CAN CSV does not support this line encoding` - `ValueError`：`The CSV ID/length number base must be 10 or 16` - `ValueError`：`Wrong CSV channel origin or payload layout`

源码：[`src/chronaxis/sources/raw_csv.py:92`](../../../src/chronaxis/sources/raw_csv.py#L92)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_uint"></a>
## `_uint`

解析明确进制的非负整数。

```python
_uint(value, base, maximum, label)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str &#124; int|是|无|位置或关键字。CSV字段取出的文本或显式常量整数，按base转成无符号整数并检查上限。|
|`base`|int|是|无|位置或关键字。字段的解析进制，10为十进制，16为十六进制。|
|`maximum`|int|是|无|位置或关键字。可接受的最大数值，包含该上限；编码函数中表示最大字节数。|
|`label`|str|是|无|位置或关键字。错误信息中使用的字段名，例如channel或frame_id，用于指出哪一项填写有误。|

### 返回说明

int。

### 异常说明

ValueError为符号/字符/隐式转换或越界，不允许bool/下划线。

源码：[`src/chronaxis/sources/raw_csv.py:110`](../../../src/chronaxis/sources/raw_csv.py#L110)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_payload"></a>
## `_payload`

严格读取十六进制载荷，不补零/截短。

```python
_payload(text, style)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。CSV数据字段中的原始文字，按style解释为十六进制字节。|
|`style`|str|是|无|位置或关键字。数据字节排列格式，支持值及填写例子见[原始CSV布局](../text-inputs.md)。|

### 返回说明

bytes。

### 异常说明

格式/长度错误。

本函数直接报告的具体错误：

- `ValueError`：`A separated payload must be at most 64 hex bytes` - `ValueError`：`A joined payload must be an even number of hex digits, at most 64 bytes`

源码：[`src/chronaxis/sources/raw_csv.py:137`](../../../src/chronaxis/sources/raw_csv.py#L137)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVClock"></a>
## `CSVClock`

保存一次来源的时间进度，默认拒绝回退，显式阈值才把大幅日内回退解释为次日。

```python
CSVClock(spec)
```


源码：[`src/chronaxis/sources/raw_csv.py:152`](../../../src/chronaxis/sources/raw_csv.py#L152)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVClock-__init__"></a>
### `CSVClock.__init__`

只建立状态。

```python
CSVClock.__init__(spec)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[CSVTimeSpec](chronaxis.sources.raw_csv.md#api-CSVTimeSpec)|是|无|位置或关键字。spec为CSVTimeSpec。|

#### 返回说明

时钟。

#### 异常说明

类型错误。

本函数直接报告的具体错误：

- `TypeError`：`CSVClock needs a CSVTimeSpec`

源码：[`src/chronaxis/sources/raw_csv.py:155`](../../../src/chronaxis/sources/raw_csv.py#L155)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVClock-parse"></a>
### `CSVClock.parse`

按声明转换并推进。

```python
CSVClock.parse(value)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str &#124; int|是|无|位置或关键字。经列映射取得的时间字段；按来源配置的timestamp_unit、时间格式和时区解析。|

#### 返回说明

(int64纳秒,量化bool)。

#### 异常说明

格式/时区/回退/越界。

本函数直接报告的具体错误：

- `ValueError`：`A CSV time must be finite text or an integer` - `ValueError`：`Time goes backwards in the CSV source` - `ValueError`：`A time of day must be text with hours, minutes and seconds` - `ValueError`：`Hours, minutes or seconds of the time of day are out of range` - `ValueError`：`The CSV time of day goes backwards without meeting the midnight rule`

源码：[`src/chronaxis/sources/raw_csv.py:162`](../../../src/chronaxis/sources/raw_csv.py#L162)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_csv_frame"></a>
## `_csv_frame`

把已明确映射的列转换成原帧，不按载荷/ID大小猜帧型。

```python
_csv_frame(values, spec, time_ns, flag_resolver=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|dict[str, object]|是|无|位置或关键字。完成列映射后的标准帧字段，如id、channel、data等，见[原始CSV布局](../text-inputs.md)。|
|`spec`|[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)|是|无|位置或关键字。该来源的CSV布局、时间及帧格式声明，用于解释映射后字段。|
|`time_ns`|int|是|无|位置或关键字。当前计算时刻，单位为纳秒；推进检测器时不能早于上一次已处理的时刻。|
|`flag_resolver`|Callable &#124; None|否|None|位置或关键字。可选回调(channel, frame_id, extended, fd)→(bool, bool)，只补CSV缺失的帧型；默认None表示不能自动补齐。已有列值不会被覆盖，实际分析入口传入本次DBC解析器。|

### 返回说明

(LegacyRawFrame, DLC编码或None)。

### 异常说明

ID/通道/载荷/标志/DLC不一致。

本函数直接报告的具体错误：

- `ValueError`：`The CSV channel is below the channel origin` - `ValueError`：`The CSV payload length does not match the real number of bytes` - `ValueError`：`Classic CAN cannot have the FD BRS/ESI flags` - `ValueError`：`A remote frame must be classic CAN with no payload and a DLC code` - `ValueError`：`A CSV error frame must have no payload and length 0` - `ValueError`：`The CSV DLC code does not match the payload length` - `ValueError`：`The CAN FD byte count has no valid DLC code`

源码：[`src/chronaxis/sources/raw_csv.py:219`](../../../src/chronaxis/sources/raw_csv.py#L219)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_CSVLines"></a>
## `_CSVLines`

把一次有界表记录的物理行交给标准CSV解析器，位置/字节累计由父reader持有。

```python
_CSVLines(owner)
```


源码：[`src/chronaxis/sources/raw_csv.py:278`](../../../src/chronaxis/sources/raw_csv.py#L278)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_CSVLines-__init__"></a>
### `_CSVLines.__init__`

借用父对象。

```python
_CSVLines.__init__(owner)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[CANCSVRead](chronaxis.sources.raw_csv.md#api-CANCSVRead)|是|无|位置或关键字。当前CSV读取对象，提供行号、文件和取消检查。|

#### 返回说明

行迭代器。

#### 异常说明

无。

源码：[`src/chronaxis/sources/raw_csv.py:281`](../../../src/chronaxis/sources/raw_csv.py#L281)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_CSVLines-__iter__"></a>
### `_CSVLines.__iter__`

不重新打开文件。

```python
_CSVLines.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/sources/raw_csv.py:286`](../../../src/chronaxis/sources/raw_csv.py#L286)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_CSVLines-__next__"></a>
### `_CSVLines.__next__`

提供一个实际物理行。

```python
_CSVLines.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

含换行str。

#### 异常说明

EOF、定位编码错、超限或取消。

源码：[`src/chronaxis/sources/raw_csv.py:291`](../../../src/chronaxis/sources/raw_csv.py#L291)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead"></a>
## `CANCSVRead`

拥有一个文件、CSV语法迭代器和时钟，正常/失败/取消均关闭自有资源。

读法有两种，交出的记录相同：常见写法的来源按块整批解析（raw_csv_batch），个别读不通的行、不适合整批解析的来源
与出现双引号之后的部分用标准库逐行解析。
emit_frame_ids给出时只交出这些ID（channel给出时还要在这个0基通道上）的记录；其余行照常核对写法与时间先后，
计入count与first_ns、last_ns，但不建记录——除非skip_unused_rows为True，那时其余行只读ID（见文件说明），都计入count，
first_ns、last_ns取自实际解析了的行（目标行、每块首末行）。first_ns、last_ns为已读各行的最早、最晚时间
（按ID跳过的行不计），first_line为其中第一行的物理行号。

```python
CANCSVRead(spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, flag_resolver=None, selected_ids=None, emit_frame_ids: 'tuple[int, ...] | None'=None, channel: 'int | None'=None, block_bytes: int=CSV_BLOCK_BYTES, skip_unused_rows: bool=False)
```


源码：[`src/chronaxis/sources/raw_csv.py:317`](../../../src/chronaxis/sources/raw_csv.py#L317)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-__init__"></a>
### `CANCSVRead.__init__`

预约并只读打开一次。

```python
CANCSVRead.__init__(spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, flag_resolver=None, selected_ids=None, emit_frame_ids: 'tuple[int, ...] | None'=None, channel: 'int | None'=None, block_bytes: int=CSV_BLOCK_BYTES, skip_unused_rows: bool=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)|是|无|位置或关键字。原始CAN CSV来源声明，包含布局、时间和解析设置。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。本次读取共用的资源额度管理器，记录内存、文件及磁盘使用量。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选无参取消检查函数；需要停止时抛出异常，None不额外检查。|
|`retain_original`|bool|否|True|仅关键字。是否保留解析前原始文本；关闭时仍解析并检查输入，只是不保存原文副本。|
|`retain_source_time`|bool|否|True|仅关键字。是否保留导出实际需要的源时间坐标；关闭时不额外保留源时间副本。|
|`flag_resolver`|Callable &#124; None|否|None|仅关键字。可选回调(channel, frame_id, extended, fd)→(bool, bool)，只补CSV缺失的帧型；默认None表示不能自动补齐。已有列值不会被覆盖，实际分析入口传入本次DBC解析器。|
|`selected_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。需要处理的报文ID；默认None读取全部记录。仅在不需要完整原帧和来源时间的消息分析路径使用：原始CSV先读ID，未匹配时跳过该行的时间、载荷和帧型解析；目标记录仍完整校验。ASC路径不使用此筛选。|
|`emit_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。emit_frame_ids为只交出的报文ID（全部行仍然核对）；channel为配合emit_frame_ids的0基通道（None表示不限通道）；skip_unused_rows配合emit_frame_ids（PERF-ROUND3-01/G4）：为True时，整批解析里ID不在emit_frame_ids内的行只读ID， 不再解析和核对其余字段、也不参与时间先后的核对|
|`channel`|int &#124; None|否|None|仅关键字。channel为配合emit_frame_ids的0基通道（None表示不限通道）|
|`block_bytes`|int|否|CSV_BLOCK_BYTES|仅关键字。block_bytes为整批解析每块的字节数（测试用小值）|
|`skip_unused_rows`|bool|否|False|仅关键字。skip_unused_rows配合emit_frame_ids（PERF-ROUND3-01/G4）：为True时，整批解析里ID不在emit_frame_ids内的行只读ID， 不再解析和核对其余字段、也不参与时间先后的核对|

#### 返回说明

reader，不预读数据。

#### 异常说明

类型/预算/I/O原错；清理失败保raw_csv_cleanup_owner。

本函数直接报告的具体错误：

- `TypeError`：`CANCSVRead needs a CANCSVSpec and a ResourceBudget` - `TypeError`：`The CSV cancel check must be callable`

源码：[`src/chronaxis/sources/raw_csv.py:328`](../../../src/chronaxis/sources/raw_csv.py#L328)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-closed"></a>
### `CANCSVRead.closed`

查看本对象负责的资源是否已经全部关闭。

```python
CANCSVRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

True表示本对象的关闭已完成；False表示尚未关闭完毕。

#### 异常说明

无。

源码：[`src/chronaxis/sources/raw_csv.py:400`](../../../src/chronaxis/sources/raw_csv.py#L400)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-__iter__"></a>
### `CANCSVRead.__iter__`

迭代同次扫描。

```python
CANCSVRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无，不另开文件。

源码：[`src/chronaxis/sources/raw_csv.py:405`](../../../src/chronaxis/sources/raw_csv.py#L405)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_next_row"></a>
### `CANCSVRead._next_row`

取得一条有界CSV表记录。

```python
CANCSVRead._next_row()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

str列表。

#### 异常说明

EOF/定位语法错/取消。

源码：[`src/chronaxis/sources/raw_csv.py:410`](../../../src/chronaxis/sources/raw_csv.py#L410)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_initialize"></a>
### `CANCSVRead._initialize`

按声明跳过记录/绑定表头一次。

```python
CANCSVRead._initialize()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

缺表头/缺列或EOF。

源码：[`src/chronaxis/sources/raw_csv.py:425`](../../../src/chronaxis/sources/raw_csv.py#L425)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_prepare_batch"></a>
### `CANCSVRead._prepare_batch`

表头绑定之后决定是否整批解析。

```python
CANCSVRead._prepare_batch()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

预算回调的非额度错误（如取消）原样传出。

不整批解析的情形：开关关闭；来源不适合（CSVBatchPlan.build返回None）；帧格式或CAN FD标志缺列而调用方没有给查询函数（逐行解析会在第一行报缺列）；按ID跳行又要识别跨午夜（被跳过的行也要推进时钟）；内存预算放不下一块的工作数组。这些情形下整文件逐行解析，结果相同。

源码：[`src/chronaxis/sources/raw_csv.py:450`](../../../src/chronaxis/sources/raw_csv.py#L450)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_observe"></a>
### `CANCSVRead._observe`

把一段已读行的时间并入first_ns、last_ns。

```python
CANCSVRead._observe(low: int, high: int, line: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low`|int|是|无|位置或关键字。low为这段里最早的分析纳秒|
|`high`|int|是|无|位置或关键字。high为这段里最晚的分析纳秒|
|`line`|int|是|无|位置或关键字。line为这段第一行的物理行号。|

#### 返回说明

None。

#### 异常说明

无。first_line只在第一次调用时记下，即本文件第一条已读行的行号。

返回类型：None。

源码：[`src/chronaxis/sources/raw_csv.py:470`](../../../src/chronaxis/sources/raw_csv.py#L470)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_row_record"></a>
### `CANCSVRead._row_record`

把一条已分列的表记录变成原始CAN记录；逐行解析的全部规则都在这里，整批解析读不通的行也走这里。

```python
CANCSVRead._row_record(row: list) -> 'RawCANRecord | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|list|是|无|位置或关键字。row为标准库CSV解析出的单元格列表|

#### 返回说明

RawCANRecord；按ID跳过、或不在只交出的ID与通道之内时为None。两种情况count都加1。

#### 异常说明

CANTextError为数据问题（带行号）；预算、取消等其他错误原样传出。

返回类型：[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord) &#124; None。

源码：[`src/chronaxis/sources/raw_csv.py:478`](../../../src/chronaxis/sources/raw_csv.py#L478)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_next_plain"></a>
### `CANCSVRead._next_plain`

逐行解析，取下一条要交出的记录。

```python
CANCSVRead._next_plain()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord，文件读完时为None。

#### 异常说明

同_row_record与_next_row。

源码：[`src/chronaxis/sources/raw_csv.py:520`](../../../src/chronaxis/sources/raw_csv.py#L520)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_switch_plain"></a>
### `CANCSVRead._switch_plain`

从文件的某个位置起改回逐行解析。

```python
CANCSVRead._switch_plain(position: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`position`|int|是|无|位置或关键字。position为一块的起点（行首）在文件里的字节位置。|

#### 返回说明

None。

#### 异常说明

定位或预算归还错误。之前各块都没有双引号，所以没有哪条记录跨到这一块；行号与计数已经推进到这一块之前。

返回类型：None。

源码：[`src/chronaxis/sources/raw_csv.py:531`](../../../src/chronaxis/sources/raw_csv.py#L531)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_read_block"></a>
### `CANCSVRead._read_block`

读入下一块以换行符结尾的字节。

```python
CANCSVRead._read_block()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(这一块的bytes, 它在文件里的起点)；文件读完时bytes为None。一行超过单条记录的字节上限时改回逐行解析（由它按原来的文字报错），此时返回(None, None)且self._plan已为None。

#### 异常说明

读文件错误。

源码：[`src/chronaxis/sources/raw_csv.py:540`](../../../src/chronaxis/sources/raw_csv.py#L540)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_resolve_flags"></a>
### `CANCSVRead._resolve_flags`

为缺帧格式或CAN FD标志列的来源，按（通道，ID）向调用方的查询函数取帧格式。

```python
CANCSVRead._resolve_flags(block: CSVBlock) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)|是|无|位置或关键字。block为scan_csv_block的结果。|

#### 返回说明

(整批读通的行的bool数组, 帧格式的int8数组)，都是新数组。

#### 异常说明

无；查询函数报错、或答复是CAN FD、或标准帧ID超出11位的行改为不算读通，交逐行解析按原来的次序处理或报错。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv.py:564`](../../../src/chronaxis/sources/raw_csv.py#L564)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_slow_record"></a>
### `CANCSVRead._slow_record`

把块里的一行交给逐行解析。

```python
CANCSVRead._slow_record(block: CSVBlock, row: int, base_line: int, base_count: int) -> 'RawCANRecord | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)|是|无|位置或关键字。block为当前块|
|`row`|int|是|无|位置或关键字。row为块内行号|
|`base_line`|int|是|无|位置或关键字。base_line为这一块之前已读的物理行数|
|`base_count`|int|是|无|位置或关键字。base_count为这一块之前已读的记录数。|

#### 返回说明

RawCANRecord或None（同_row_record）。

#### 异常说明

CANTextError为这一行的编码、语法或数据问题，文字与整文件逐行解析时相同。

返回类型：[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord) &#124; None。

源码：[`src/chronaxis/sources/raw_csv.py:595`](../../../src/chronaxis/sources/raw_csv.py#L595)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_fast_records"></a>
### `CANCSVRead._fast_records`

为整批读通的若干行逐条建立记录。

```python
CANCSVRead._fast_records(block: CSVBlock, rows: np.ndarray, times: np.ndarray, extended: np.ndarray, base_line: int, base_count: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)|是|无|位置或关键字。block为当前块|
|`rows`|np.ndarray|是|无|位置或关键字。rows为块内行号数组（升序）|
|`times`|np.ndarray|是|无|位置或关键字。times为这些行的分析纳秒|
|`extended`|np.ndarray|是|无|位置或关键字。extended为帧格式数组|
|`base_line`|int|是|无|位置或关键字。base_line为这一块之前已读的物理行数（含义同_slow_record）|
|`base_count`|int|是|无|位置或关键字。base_count为这一块之前已读的记录数（含义同_slow_record）。|

#### 返回说明

生成器，逐条产出RawCANRecord。

#### 异常说明

记录模型的校验错误。每交出一条之前把count、line_number推进到这一行，与逐行解析交出同一条记录时的值相同。

源码：[`src/chronaxis/sources/raw_csv.py:618`](../../../src/chronaxis/sources/raw_csv.py#L618)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_block_pieces"></a>
### `CANCSVRead._block_pieces`

按行的先后处理一块：整批读通的行整段核对时间并建记录，其余的行交逐行解析。

```python
CANCSVRead._block_pieces(block: CSVBlock)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)|是|无|位置或关键字。block为scan_csv_block的结果（没有双引号）。|

#### 返回说明

生成器，按行的先后产出两种东西：整批读通的一段行——(块内行号数组, 这些行的分析纳秒数组, 帧格式数组, 这一块之前的行数, 之前的记录数)；或逐行解析出的一条RawCANRecord（按ID跳过、不在交出范围内的不产出）。

#### 异常说明

CANTextError为某一行的数据问题或时间回退——它在轮到这一行时才抛出，之前的记录已经交出，次序与逐行解析相同。时间先后：一段连续读通的行里，时间（日内格式为当天时刻）不早于前一行的直接算出分析时间；第一条早于前一行的行交逐行解析，由CSVClock按跨午夜规则处理或报错，然后从它的下一行接着整段处理。按ID跳行时，只有选中的行和不能整批跳过的行参与；只交出指定ID时全部行都参与（由_next_piece再筛），除非调用方允许不看用不到的行（skip_unused_rows）——那时参与的是要交出的ID的行、不能只凭ID跳过的行和每块首末两行。

源码：[`src/chronaxis/sources/raw_csv.py:646`](../../../src/chronaxis/sources/raw_csv.py#L646)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-column_pieces"></a>
### `CANCSVRead.column_pieces`

供直接导出按块取全部行的帧字段，不逐条建记录。

```python
CANCSVRead.column_pieces(pool: 'ThreadPoolExecutor | None'=None, ahead: int=1)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pool`|ThreadPoolExecutor &#124; None|否|None|位置或关键字。pool为可选线程池，给了就提前整批解析几块（结果仍按文件先后交出）|
|`ahead`|int|否|1|位置或关键字。ahead为同时在途的块数。|

#### 返回说明

生成器，逐块产出(CSVBlock, 这一块的各段列表)，段的形状同_block_pieces。读完后自行关闭。

#### 异常说明

CSVBatchUnavailable为这个来源不适合整批解析、内存预算不够、出现双引号或一行过长（调用方改走逐条读取）；CANTextError为某一行的数据问题或时间回退；预算、取消等其他错误原样传出。只用于不限定ID的读取器；不与逐条迭代混用。

源码：[`src/chronaxis/sources/raw_csv.py:709`](../../../src/chronaxis/sources/raw_csv.py#L709)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_column_block"></a>
### `CANCSVRead._column_block`

取一块的解析结果并按行的先后切成各段。

```python
CANCSVRead._column_block(item: 'CSVBlock | Future') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock) &#124; Future|是|无|位置或关键字。item为CSVBlock或线程池里的Future。|

#### 返回说明

(CSVBlock, 段列表)。

#### 异常说明

CSVBatchUnavailable为块里有双引号；其余同_block_pieces。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv.py:751`](../../../src/chronaxis/sources/raw_csv.py#L751)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_next_piece"></a>
### `CANCSVRead._next_piece`

整批解析时取下一项：一段整批读通且要交出的行，或逐行解析出的一条记录。

```python
CANCSVRead._next_piece()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(块, 块内行号数组, 这些行的分析纳秒, 帧格式数组, 这一块之前的行数, 之前的记录数)，或RawCANRecord；返回None时，若self._plan仍在表示文件读完，若已为None表示从当前位置起改回逐行解析。

#### 异常说明

同_block_pieces。只交出指定ID时，各段在这里按通道与ID筛选；筛完没有行的段跳过。

源码：[`src/chronaxis/sources/raw_csv.py:759`](../../../src/chronaxis/sources/raw_csv.py#L759)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_next_batch"></a>
### `CANCSVRead._next_batch`

整批解析，取下一条要交出的记录。

```python
CANCSVRead._next_batch()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord；返回None时，若self._plan仍在表示文件读完，若已为None表示从当前位置起改回逐行解析。

#### 异常说明

同_block_pieces；取消回调的异常原样传出。每取一条记录、每读一块都先检查取消。

源码：[`src/chronaxis/sources/raw_csv.py:805`](../../../src/chronaxis/sources/raw_csv.py#L805)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-run_done"></a>
### `CANCSVRead.run_done`

能整段给出的读法里（见peek_run），是否正停在两段之间（没有哪一段在逐条交出）。

```python
CANCSVRead.run_done: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool；不是整批解析、没有限定ID或要保留原文与记录时间时为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/raw_csv.py:825`](../../../src/chronaxis/sources/raw_csv.py#L825)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-_runs_offered"></a>
### `CANCSVRead._runs_offered`

这个读取器现在是否按段给出要交出的行。

```python
CANCSVRead._runs_offered: bool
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

源码：[`src/chronaxis/sources/raw_csv.py:831`](../../../src/chronaxis/sources/raw_csv.py#L831)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-peek_run"></a>
### `CANCSVRead.peek_run`

限定了ID的整批解析里（只交出指定ID，或按ID跳行），看下一段要交出的行（PERF-ROUND3-01/G4），供调用方整段解码；
随后用commit_run或leave_run。按ID跳行时这一段里可以有别的通道上同ID的行，由调用方照逐条读取的规则处理。

```python
CANCSVRead.peek_run()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(块, 块内行号数组, 这些行的分析纳秒, 帧格式数组, 这一块之前的行数, 之前的记录数)；现在不能整段给出时为None——还没读表头、不是整批解析或没有限定ID、某一段正在逐条交出、下一项是逐行解析出的一条记录、文件读完或已改回逐行解析。调用方照常逐条next。

#### 异常说明

同_block_pieces（读下一块、轮到的行有问题时）。这一段的时间先后、首末时间已在取出时按逐条交出的同一套规则核对并计入。

源码：[`src/chronaxis/sources/raw_csv.py:836`](../../../src/chronaxis/sources/raw_csv.py#L836)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-commit_run"></a>
### `CANCSVRead.commit_run`

peek_run给出的那一段已由调用方整段处理：行号与计数推进到这一段的最后一行，与逐条交出完这一段时相同。

```python
CANCSVRead.commit_run() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/raw_csv.py:860`](../../../src/chronaxis/sources/raw_csv.py#L860)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-leave_run"></a>
### `CANCSVRead.leave_run`

调用方看过peek_run给出的那一段后决定不整段处理：这一段改为逐条交出。

```python
CANCSVRead.leave_run() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/raw_csv.py:871`](../../../src/chronaxis/sources/raw_csv.py#L871)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-run_frame"></a>
### `CANCSVRead.run_frame`

为一段里的某一行建一条原帧（内容与逐条交出时相同），供调用方确定这种报文怎样解码。

```python
CANCSVRead.run_frame(piece: tuple, index: int) -> LegacyRawFrame
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`piece`|tuple|是|无|位置或关键字。piece为peek_run的返回值|
|`index`|int|是|无|位置或关键字。index为段内下标。|

#### 返回说明

LegacyRawFrame。

#### 异常说明

无。

返回类型：[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)。

源码：[`src/chronaxis/sources/raw_csv.py:876`](../../../src/chronaxis/sources/raw_csv.py#L876)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-__next__"></a>
### `CANCSVRead.__next__`

返回下一原始CAN记录。

```python
CANCSVRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord。

#### 异常说明

EOF/定位坏行/预算/取消原错。

源码：[`src/chronaxis/sources/raw_csv.py:890`](../../../src/chronaxis/sources/raw_csv.py#L890)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-close"></a>
### `CANCSVRead.close`

关闭文件和解析状态再归还自有预算，可重试。

```python
CANCSVRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

关闭/预算原错。

源码：[`src/chronaxis/sources/raw_csv.py:918`](../../../src/chronaxis/sources/raw_csv.py#L918)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-__enter__"></a>
### `CANCSVRead.__enter__`

提供受控读取上下文。

```python
CANCSVRead.__enter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/sources/raw_csv.py:942`](../../../src/chronaxis/sources/raw_csv.py#L942)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CANCSVRead-__exit__"></a>
### `CANCSVRead.__exit__`

保留原错并收尾。

```python
CANCSVRead.__exit__(exception_type, error, traceback)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exception_type`|type[BaseException] &#124; None|是|无|位置或关键字。with代码块抛出的异常类型；正常离开时为None，由Python传入。|
|`error`|BaseException &#124; None|是|无|位置或关键字。with代码块抛出的异常对象；正常离开时为None，由Python传入。|
|`traceback`|TracebackType &#124; None|是|无|位置或关键字。异常发生时的调用栈；正常离开时为None，由Python传入，供异常继续传播。|

#### 返回说明

False。

#### 异常说明

无原错时关闭失败。

源码：[`src/chronaxis/sources/raw_csv.py:947`](../../../src/chronaxis/sources/raw_csv.py#L947)（行号对应 Chronaxis 0.6.0 源码）。
