# `chronaxis.sources.asc`

按明确指定的ASC版本逐行读取原始CAN报文，保留文件位置与原时间；格式错误立即报告，不自动切换解析器。公共can_asc入口使用本读取器。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`ASCSpec`](#api-ASCSpec)|固定一次ASC读取的格式、编码、时间参考；不猜测本地时区。|
|[`ASCSpec.__post_init__`](#api-ASCSpec-__post_init__)|检查配置字段的类型、取值及相互关系，不读取数据文件。|
|[`_layout_in`](#api-_layout_in)|在文件的一段内容里，按第一条能认出的CAN FD行判断写法。|
|[`detect_asc_layout`](#api-detect_asc_layout)|没有指明写法时，看文件里的CAN FD行是哪一种写法（BUG-ASC-008，2026-12-28用户确认“自动认出”）。|
|[`resolved_asc_spec`](#api-resolved_asc_spec)|把parser_version为auto的读取规格换成认出写法后的规格；其余规格原样返回。|
|[`_calendar_ns`](#api-_calendar_ns)|解析date行或Begin Triggerblock行的日期时间，得到不带时区的当地时间纳秒。|
|[`_seconds_from_ns`](#api-_seconds_from_ns)|从整数纳秒得到精确Decimal秒，不受调用方Decimal精度或舍入模式影响。|
|[`_unsigned`](#api-_unsigned)|严格解析无符号字段。|
|[`_status_event`](#api-_status_event)|识别已知CAN控制器状态事件，验证格式后告知调用方不产生数据帧。|
|[`_fd_error_diagnostics`](#api-_fd_error_diagnostics)|检查Vector CAN FD错误帧的结构，返回描述实际帧类型的扩展标志。|
|[`_error_diagnostics`](#api-_error_diagnostics)|验证错误帧的已知诊断尾，不将可能受损的诊断ID或DLC当成正常帧字段。|
|[`_frame`](#api-_frame)|解析标准数据部分，精确检查长度。|
|[`_repository_frame`](#api-_repository_frame)|同次解析标准统计尾或显式Sclicer布局，再复用标准字段检查。|
|[`ASCRead`](#api-ASCRead)|拥有单个文件及固定行缓冲预算；完成、错误和取消均关闭，禁止中途重读。|
|[`ASCRead.__init__`](#api-ASCRead-__init__)|预约后打开一次。|
|[`ASCRead.closed`](#api-ASCRead-closed)|提供真实关闭状态。|
|[`ASCRead.last_exact_time`](#api-ASCRead-last_exact_time)|取得最近参与时间顺序检查的精确秒值，供下一连续文件接续比较。|
|[`ASCRead._materialize_order`](#api-ASCRead-_materialize_order)|把快速路径的整数纳秒比较状态转成原Decimal秒视图。|
|[`ASCRead.__iter__`](#api-ASCRead-__iter__)|返回本次读取。|
|[`ASCRead._measurement_closer`](#api-ASCRead-_measurement_closer)|比较两种解释下首条事件离触发块开始时刻的远近。|
|[`ASCRead._resolve`](#api-ASCRead-_resolve)|在首个计时行或新触发块的首条事件处确定行时间所加的参照日期。|
|[`ASCRead._line`](#api-ASCRead-_line)|解释一行。|
|[`ASCRead._fast_data_line`](#api-ASCRead-_fast_data_line)|解析hex/absolute头下的标准经典数据帧与CAN FD数据帧；结果与原_repository_frame/_frame路径逐字段相同。|
|[`ASCRead._check_order`](#api-ASCRead-_check_order)|拒绝所需时间序列回退，包括舍入后相同的亚纳秒回退。|
|[`ASCRead._boundary_message`](#api-ASCRead-_boundary_message)|组织分卷交界回退说明。|
|[`ASCRead._physical`](#api-ASCRead-_physical)|处理一个物理行：计行号、查长度、解码、解释。|
|[`ASCRead._blocks_ready`](#api-ASCRead-_blocks_ready)|当前能否按块扫描：十六进制、absolute时间、参照日期已确定。|
|[`ASCRead._note_ns`](#api-ASCRead-_note_ns)|把一帧的分析纳秒计入全部帧的最早、最晚时间。|
|[`ASCRead._note_line`](#api-ASCRead-_note_line)|取一条跳过的普通数据行的时间计入最早、最晚时间，换算结果与逐行读取相同。|
|[`ASCRead._skip`](#api-ASCRead-_skip)|计入一段跳过的普通数据行：每行算一帧，时间按这一段的首尾两行计入。|
|[`ASCRead._bulk`](#api-ASCRead-_bulk)|把一段整批核对通过的数据帧行按列交给plain_sink（PERF-ROUND3-01/G5、MF4-01/E1）。|
|[`ASCRead._block_events`](#api-ASCRead-_block_events)|找出当前块里从游标起要逐行解析的行，给出它们之前那个换行的位置（升序），最后一项是块末尾的换行。|
|[`ASCRead._load_block`](#api-ASCRead-_load_block)|读入下一块文本（到行尾为止）。|
|[`ASCRead._next_in_block`](#api-ASCRead-_next_in_block)|在当前块里前进到下一条要交出的记录。|
|[`ASCRead.__next__`](#api-ASCRead-__next__)|读取到下一帧或EOF。|
|[`ASCRead.close`](#api-ASCRead-close)|关闭自有文件再归还预算，可重试。|
|[`ASCRead.__enter__`](#api-ASCRead-__enter__)|支持显式读取上下文。|
|[`ASCRead.__exit__`](#api-ASCRead-__exit__)|保留原错并收尾。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, getcontext, localcontext
from pathlib import Path
from ..legacy.records import LegacyRawFrame, _raw_frame_from_validated_fields
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from ..timebase.conversion import INT64_MAX, INT64_MIN, checked_add_ns, convert_time, require_int64_ns
from .file_boundaries import boundary_message
from .raw_can import CANTextError, RawCANRecord, _raw_record_from_validated_fields
```

</details>

<a id="api-ASCSpec"></a>
## `ASCSpec`

固定一次ASC读取的格式、编码、时间参考；不猜测本地时区。

```python
class ASCSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|单文件，连续多文件的时序合并由外层负责。|
|`parser_version`|str|否|'vector-asc-v1'|标准布局含统计尾；statistics保留显式入口；sclicer为另一种CAN FD行写法；auto由ASCRead在读之前按文件内容在标准与sclicer之间认定。|
|`encoding`|str|否|'utf-8-sig'|严格解码，兼容UTF-8 BOM，不自动换编码。|
|`time_reference`|str|否|'relative'|relative为首个参照日期原点，epoch为记录时钟减显式时区。|
|`timezone_offset_minutes`|int &#124; None|否|None|epoch必填，避免依赖宿主时区。 None适用于不需要绝对epoch换算的相对时间；time_reference=epoch时必须填写。|
|`offset_ns`|int|否|0|一次明确的int64分析平移（来源与逐文件偏移之和），不更改原始时间文本。|
|`file_offset_ns`|int|否|0|offset_ns中逐文件的部分；无日期文件导出时用它把分卷接起来。|
|`start_ns`|int &#124; None|否|None|显式给出的记录开始时刻（不带时区的当地时间纳秒），替代文件日期。|
|`trigger_block_time`|str|否|'auto'|多触发块行时间的解释：auto按块开始核对，measurement或block强制。|

源码：[`src/chronaxis/sources/asc.py:80`](../../../src/chronaxis/sources/asc.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCSpec-__post_init__"></a>
### `ASCSpec.__post_init__`

检查配置字段的类型、取值及相互关系，不读取数据文件。

```python
ASCSpec.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

类型或不支持的选项。

本函数直接报告的具体错误：

- `TypeError`：`ASC needs a Path and an explicit encoding` - `ValueError`：`ASC only supports the line encodings UTF-8, ASCII, GBK, CP1252 and Latin-1` - `ValueError`：`Unsupported ASC parser version or time reference` - `ValueError`：`The ASC time zone offset must be whole minutes from -1439 to 1439` - `ValueError`：`ASC calendar time needs an explicit time zone offset`

源码：[`src/chronaxis/sources/asc.py:93`](../../../src/chronaxis/sources/asc.py#L93)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_layout_in"></a>
## `_layout_in`

在文件的一段内容里，按第一条能认出的CAN FD行判断写法。

```python
_layout_in(window: bytes) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`window`|bytes|是|无|位置或关键字。window为文件里的一段字节，可以从一行中间开始、在一行中间结束。|

### 返回说明

'vector-asc-v1'、'sclicer-asc-v1'，或None（这一段里没有能认出写法的CAN FD行）。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/sources/asc.py:129`](../../../src/chronaxis/sources/asc.py#L129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-detect_asc_layout"></a>
## `detect_asc_layout`

没有指明写法时，看文件里的CAN FD行是哪一种写法（BUG-ASC-008，2026-12-28用户确认“自动认出”）。

```python
detect_asc_layout(path: Path) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path为ASC文件。|

### 返回说明

'vector-asc-v1'或'sclicer-asc-v1'。

### 异常说明

无；文件打不开时返回'vector-asc-v1'，由随后正式打开文件的地方照常报错。副作用与

### 边界说明

只读打开并关闭文件，最多读约2 MiB，同一时刻只持有256 KiB，这段临时内存不记入资源用量记录；一段的首尾可能切在一行中间，被切开的那一行认不出时看后面的行。同一个文件里混用两种写法不在支持范围，仍在读到另一种行时报错。

### 流程说明

先读文件开头1 MiB（分4次、每次256 KiB），遇到第一条能认出的CAN FD行就定；开头没有、文件又比1 MiB大时，再在文件1/4、1/2、3/4处与末尾各读256 KiB找。都没有CAN FD行（例如只有经典帧）时按标准写法。

返回类型：str。

源码：[`src/chronaxis/sources/asc.py:147`](../../../src/chronaxis/sources/asc.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-resolved_asc_spec"></a>
## `resolved_asc_spec`

把parser_version为auto的读取规格换成认出写法后的规格；其余规格原样返回。

```python
resolved_asc_spec(spec: 'ASCSpec') -> 'ASCSpec'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。spec为ASCSpec。|

### 返回说明

parser_version不是auto的ASCSpec（auto时是换了这一项的新对象，其余各项不变）。

### 异常说明

无。

### 副作用说明

auto时按detect_asc_layout读文件的几小段。

返回类型：[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)。

源码：[`src/chronaxis/sources/asc.py:182`](../../../src/chronaxis/sources/asc.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_calendar_ns"></a>
## `_calendar_ns`

解析date行或Begin Triggerblock行的日期时间，得到不带时区的当地时间纳秒。

```python
_calendar_ns(text: str) -> tuple[int, bool]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。text为关键字之后的文字，官方顺序为<星期> <月> <日> <时刻> [am&#124;pm] <年>。|

### 返回说明

(以1970-01-01 00:00为零的整数纳秒, 时刻是否有不为0的小数秒)；不换算任何时区。`04:02:22.000`这样写出了毫秒但小数部分全为0的时刻算整秒（BUG-ASC-004），与BLF文件头按数值判断一致。

### 异常说明

ValueError为月份/星期无法识别、字段数量不符、时刻或日期不存在、闰秒60。兼容: 英文及德文版名称、大小写不规范、缺少星期、日期不补零、微秒或纳秒小数、python-can写的24小时制。星期只说明日期，与日期不符时以日期为准。

返回类型：tuple[int, bool]。

源码：[`src/chronaxis/sources/asc.py:193`](../../../src/chronaxis/sources/asc.py#L193)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_seconds_from_ns"></a>
## `_seconds_from_ns`

从整数纳秒得到精确Decimal秒，不受调用方Decimal精度或舍入模式影响。

```python
_seconds_from_ns(value)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int|是|无|位置或关键字。已经验证的int64整数纳秒；构造精确Decimal秒，避免受调用方Decimal精度和舍入模式影响。|

### 返回说明

精确Decimal秒。

### 异常说明

仅分配失败。字符串构造不做上下文舍入，避免首末时刻被截短后漏报跨文件或回退行的乱序。

源码：[`src/chronaxis/sources/asc.py:238`](../../../src/chronaxis/sources/asc.py#L238)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unsigned"></a>
## `_unsigned`

严格解析无符号字段。

```python
_unsigned(text, base, maximum, label)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。原文件中的无符号整数文本，按base解释并检查maximum上限。|
|`base`|int|是|无|位置或关键字。10按十进制解析，16按十六进制解析，由ASC文件头决定。|
|`maximum`|int|是|无|位置或关键字。可接受的最大数值，包含该上限；编码函数中表示最大字节数。|
|`label`|str|是|无|位置或关键字。错误信息中使用的字段名，例如channel或frame_id，用于指出哪一项填写有误。|

### 返回说明

int。

### 异常说明

ValueError为符号、非法字符、空值或越界；拒绝下划线和隐式前缀。

源码：[`src/chronaxis/sources/asc.py:247`](../../../src/chronaxis/sources/asc.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_status_event"></a>
## `_status_event`

识别已知CAN控制器状态事件，验证格式后告知调用方不产生数据帧。

```python
_status_event(tokens: list[str]) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tokens`|list[str]|是|无|位置或关键字。tokens为去掉时间的有界字段列表|

### 返回说明

bool；普通帧为False，完整的chip status事件为True，无文件或状态副作用。

### 异常说明

ValueError为CAN事件的未知状态、通道、计数或残缺布局；不跳过未知事件。

返回类型：bool。

源码：[`src/chronaxis/sources/asc.py:261`](../../../src/chronaxis/sources/asc.py#L261)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_error_diagnostics"></a>
## `_fd_error_diagnostics`

检查Vector CAN FD错误帧的结构，返回描述实际帧类型的扩展标志。

```python
_fd_error_diagnostics(tokens: list[str]) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tokens`|list[str]|是|无|位置或关键字。tokens为ErrorFrame后的错误文字、诊断字段、部分载荷和完整计时尾。|

### 返回说明

extFlags整数；不保留错误文字、部分载荷或诊断ID供正常信号解码。

### 异常说明

ValueError为未知阶段、缺字段、无效数值、载荷数量不符或保留位非零。已损坏帧的DLC与已取得的DataLength可能不一致，不套用正常帧的长度关系。

返回类型：int。

源码：[`src/chronaxis/sources/asc.py:287`](../../../src/chronaxis/sources/asc.py#L287)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_error_diagnostics"></a>
## `_error_diagnostics`

验证错误帧的已知诊断尾，不将可能受损的诊断ID或DLC当成正常帧字段。

```python
_error_diagnostics(tokens: list[str], *, fd: bool) -> int | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tokens`|list[str]|是|无|位置或关键字。tokens为ErrorFrame之后的字段|
|`fd`|bool|是|无|仅关键字。fd表明是否为CAN FD布局。|

### 返回说明

完整FD诊断的extFlags，其他已知形式返回None；无副作用。

### 异常说明

ValueError为未知/残缺诊断或无效数值。

返回类型：int &#124; None。

源码：[`src/chronaxis/sources/asc.py:326`](../../../src/chronaxis/sources/asc.py#L326)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame"></a>
## `_frame`

解析标准数据部分，精确检查长度。

```python
_frame(tokens, base, seconds)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tokens`|list[str]|是|无|位置或关键字。本行去掉时间字段后的帧字段，按ASC标准格式解释通道、ID、方向和数据。|
|`base`|int|是|无|位置或关键字。文件头声明的数字进制：10为十进制，16为十六进制。|
|`seconds`|float|是|无|位置或关键字。原始秒时间戳的兼容表示；精确纳秒坐标另行保存，不从此值反推已保存纳秒。|

### 返回说明

(LegacyRawFrame, DLC编码或None)。

### 异常说明

ValueError为未知布局、身份或载荷错误；附加诊断由_error_diagnostics校验，拒绝未知或残缺的经典诊断以及附诊断的FD错误帧。

本函数直接报告的具体错误：

- `ValueError`：`The ASC line has no frame or event` - `ValueError`：`A classic CAN line is missing the ID, direction or d/r type` - `ValueError`：`A classic CAN data frame has no DLC` - `ValueError`：`ASC channels start at 1` - `ValueError`：`The ASC direction must be Rx or Tx` - `ValueError`：`The ASC payload does not match the stated length` - `ValueError`：`CAN FD BRS/ESI must be 0 or 1` - `ValueError`：`The CAN FD DLC code does not match the real length` - `ValueError`：`Wrong number of CAN FD payload bytes or standard extra fields` - `ValueError`：`The classic CAN type must be d or r`

源码：[`src/chronaxis/sources/asc.py:351`](../../../src/chronaxis/sources/asc.py#L351)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_repository_frame"></a>
## `_repository_frame`

同次解析标准统计尾或显式Sclicer布局，再复用标准字段检查。

```python
_repository_frame(tokens, base, seconds, version)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tokens`|list[str]|是|无|位置或关键字。去掉时间后的标准ASC帧字段或显式Sclicer字段；默认也识别标准统计尾。|
|`base`|int|是|无|位置或关键字。文件头声明的进制，10或16，用于解析ID和数据字段。|
|`seconds`|float|是|无|位置或关键字。原行秒时间戳的兼容表示，保留给旧帧接口。|
|`version`|str|是|无|位置或关键字。所选ASC格式版本，支持的完整名称及差别见[ASC版本](../text-inputs.md)。|

### 返回说明

(原帧快照, DLC编码)。

### 异常说明

ValueError/IndexError为布局、统计身份或载荷错误。不探测后重新读取；同文件可含该版本规定的经典及FD行，未声明变体拒绝。

本函数直接报告的具体错误：

- `ValueError`：`The ASC statistics tail must be Length = n BitCount = n ID = n` - `ValueError`：`The ASC statistics ID does not match the frame ID` - `ValueError`：`sclicer-asc-v1 only accepts explicit CAN FD data lines` - `ValueError`：`The Sclicer payload does not match the stated length`

源码：[`src/chronaxis/sources/asc.py:446`](../../../src/chronaxis/sources/asc.py#L446)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead"></a>
## `ASCRead`

拥有单个文件及固定行缓冲预算；完成、错误和取消均关闭，禁止中途重读。

```python
ASCRead(spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, time_selector=None, previous_exact_time=None, first_anchor_ns: int | None=None, project_ids: frozenset | None=None, project_channel: int | None=None, plain_sink: 'Callable | None'=None)
```


源码：[`src/chronaxis/sources/asc.py:487`](../../../src/chronaxis/sources/asc.py#L487)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-__init__"></a>
### `ASCRead.__init__`

预约后打开一次。

```python
ASCRead.__init__(spec, budget, *, check_cancel=None, retain_original=True, retain_source_time=True, time_selector=None, previous_exact_time=None, first_anchor_ns: int | None=None, project_ids: frozenset | None=None, project_channel: int | None=None, plain_sink: 'Callable | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。spec为ASCSpec|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget为共用的资源用量记录|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消检查函数。需要终止时由它抛出异常；None表示不额外调用取消检查。|
|`retain_original`|bool|否|True|仅关键字。是否保留解析前原始文本；关闭时仍解析并检查输入，只是不保存原文副本。|
|`retain_source_time`|bool|否|True|仅关键字。是否保留导出实际需要的源时间坐标；关闭时不额外保留源时间副本。|
|`time_selector`|Callable[[[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)], bool] &#124; None|否|None|仅关键字。接收已解析原帧并返回是否参与顺序检查。None保持全量检查；选择模式仍准确累加relative时间，不改原帧时刻。默认/选择两种模式都保留输入结构检查和逐行取消。|
|`previous_exact_time`|Decimal &#124; None|否|None|仅关键字。上一连续文件最近参与顺序检查的精确秒值，已含日期参考和文件偏移；None表示没有前序比较点。只用于当前比较状态，不加入逐帧记录或结果。|
|`first_anchor_ns`|int &#124; None|否|None|仅关键字。只作比较状态。 first_anchor_ns为同一来源首个文件的日期参照，只在交界回退时用来给出逐文件offset建议|
|`project_ids`|frozenset &#124; None|否|None|仅关键字。project_ids（PERF-ROUND3-01）为只需要交出的报文ID集合：给出后，其他普通数据行不再逐行解析，只计帧数并按每段 首尾两行更新first_ns、last_ns，这些行里的格式错误不再报出（2026-12-18用户确认），须同时给time_selector， 且它只对这些报文为真|
|`project_channel`|int &#124; None|否|None|仅关键字。project_channel为要交出的报文所在的通道（从0起，None不限）|
|`plain_sink`|Callable &#124; None|否|None|仅关键字。plain_sink（PERF-ROUND3-01/G5，供`inspect`按列统计全部帧）为callable(行时间, 分析平移, 记录时间差, 日期参照, 帧型, 字段列)： 给出后，连续的经典数据帧行与CAN FD数据帧行整段核对、解析成列，一段调用一次，不为这些行建记录|

#### 返回说明

可迭代reader。

#### 异常说明

类型、预算、打开失败；清理失败附asc_read_cleanup_owner。

本函数直接报告的具体错误：

- `TypeError`：`ASCRead needs an ASCSpec and a ResourceBudget` - `TypeError`：`The cancel check must be callable`

源码：[`src/chronaxis/sources/asc.py:490`](../../../src/chronaxis/sources/asc.py#L490)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-closed"></a>
### `ASCRead.closed`

提供真实关闭状态。

```python
ASCRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

True表示本对象的关闭已完成；False表示尚未关闭完毕。

#### 异常说明

无。

源码：[`src/chronaxis/sources/asc.py:589`](../../../src/chronaxis/sources/asc.py#L589)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-last_exact_time"></a>
### `ASCRead.last_exact_time`

取得最近参与时间顺序检查的精确秒值，供下一连续文件接续比较。

```python
ASCRead.last_exact_time
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

Decimal或None。含日期参考和文件offset；空文件保持前序比较点。只保留当前状态，不额外保存每帧时间。

#### 异常说明

无。不向逐帧记录或输出增加另一套时间，关闭后仍可取得该比较状态。

源码：[`src/chronaxis/sources/asc.py:595`](../../../src/chronaxis/sources/asc.py#L595)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_materialize_order"></a>
### `ASCRead._materialize_order`

把快速路径的整数纳秒比较状态转成原Decimal秒视图。

```python
ASCRead._materialize_order()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/asc.py:604`](../../../src/chronaxis/sources/asc.py#L604)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-__iter__"></a>
### `ASCRead.__iter__`

返回本次读取。

```python
ASCRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无；不启动第二次扫描。

源码：[`src/chronaxis/sources/asc.py:610`](../../../src/chronaxis/sources/asc.py#L610)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_measurement_closer"></a>
### `ASCRead._measurement_closer`

比较两种解释下首条事件离触发块开始时刻的远近。

```python
ASCRead._measurement_closer(reference: int, block: int, measured: Decimal, restarted: Decimal) -> bool
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reference`|int|是|无|位置或关键字。reference为“距测量开始”解释的参照日期|
|`block`|int|是|无|位置或关键字。block为触发块日期（均为当地时间纳秒）|
|`measured`|Decimal|是|无|位置或关键字。measured为该解释下首条事件的行时间秒|
|`restarted`|Decimal|是|无|位置或关键字。restarted为“本块重新计时”时的行时间秒。|

#### 返回说明

bool，官方解释至少一样近时为True（相等取官方）。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/asc.py:616`](../../../src/chronaxis/sources/asc.py#L616)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_resolve"></a>
### `ASCRead._resolve`

在首个计时行或新触发块的首条事件处确定行时间所加的参照日期。

```python
ASCRead._resolve(value: Decimal) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|Decimal|是|无|位置或关键字。value为本行时间文字的精确秒（relative模式为与上一事件之差）。|

#### 返回说明

None；更新分析基准、记录时钟参照及导出差值。

#### 异常说明

ValueError为epoch缺日期、无日期记录后才出现触发块日期或int64越界。规则: 没有触发块时参照date行；首块同时有date行与块日期且两者不同，按首条事件更贴近块开始的一种取date行（距测量开始）或块日期（python-can等工具的写法）；后续触发块同样在“距测量开始”和“本块重新计时”中选择，可由spec强制。

返回类型：None。

源码：[`src/chronaxis/sources/asc.py:628`](../../../src/chronaxis/sources/asc.py#L628)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_line"></a>
### `ASCRead._line`

解释一行。

```python
ASCRead._line(line)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`line`|str|是|无|位置或关键字。line有界去空白文本。|

#### 返回说明

RawCANRecord或元数据None。

#### 异常说明

格式错误。

本函数直接报告的具体错误：

- `ValueError`：`The ASC data has no base/timestamps header before it` - `ValueError`：`An ASC with calendar time has no date header` - `ValueError`：`ASC times must be non-negative decimal seconds` - `ValueError`：`Time goes backwards in the ASC source` - `ValueError`：`The ASC date cannot be defined again in the middle of the data` - `ValueError`：`The ASC number base can only be set once in the header` - `ValueError`：`The ASC header needs base hex/dec timestamps absolute/relative`

源码：[`src/chronaxis/sources/asc.py:680`](../../../src/chronaxis/sources/asc.py#L680)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_fast_data_line"></a>
### `ASCRead._fast_data_line`

解析hex/absolute头下的标准经典数据帧与CAN FD数据帧；结果与原_repository_frame/_frame路径逐字段相同。

调用前参照日期已确定（首个计时行和新触发块首条事件由慢路径处理）。
接受经典DLC 0–F（9–F表示8字节，记录原编码）及行尾完整的标准统计尾
`Length = n BitCount = n ID = n`（PERF-ASC-01）。

```python
ASCRead._fast_data_line(line)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`line`|str|是|无|位置或关键字。已去首尾空白、以数字开头的ASC数据行；不完全满足快速解析条件时返回None，由原解析器处理并保留原错误。|

#### 返回说明

RawCANRecord，或None表示本行不完全符合快速条件（错误/远程帧、不完整或不一致的统计尾、多余字段、超过9位小数秒、非两位十六进制载荷等），由原解析器处理并报告原错误。

#### 异常说明

ValueError仅为时间回退（与原路径相同的消息和检查时机）。条件: 时间≤9位小数时纳秒换算无舍入，量化标志为False；所有范围与原_unsigned一致。

源码：[`src/chronaxis/sources/asc.py:755`](../../../src/chronaxis/sources/asc.py#L755)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_check_order"></a>
### `ASCRead._check_order`

拒绝所需时间序列回退，包括舍入后相同的亚纳秒回退。

```python
ASCRead._check_order(exact)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exact`|Decimal|是|无|位置或关键字。本行按ASC日期/relative语义得到、尚未加文件offset的精确秒值；统一偏移后与最近所需时刻比较，回退立即报错。|

#### 返回说明

None。

#### 异常说明

ValueError为回退。只保存最近参与检查的时刻；不排序、不钳平，也不改写返回报文。

源码：[`src/chronaxis/sources/asc.py:863`](../../../src/chronaxis/sources/asc.py#L863)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_boundary_message"></a>
### `ASCRead._boundary_message`

组织分卷交界回退说明。

```python
ASCRead._boundary_message(current: Decimal) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`current`|Decimal|是|无|位置或关键字。current为本文件首个检查时刻（含偏移，早于前序）。|

#### 返回说明

英文说明。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/asc.py:885`](../../../src/chronaxis/sources/asc.py#L885)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_physical"></a>
### `ASCRead._physical`

处理一个物理行：计行号、查长度、解码、解释。

```python
ASCRead._physical(raw: bytes)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|bytes|是|无|位置或关键字。raw为一行的原始字节（可带行尾换行）。|

#### 返回说明

RawCANRecord，或这一行不是报文时为None。

#### 异常说明

CANTextError为行过长、编码错误或格式错误，带物理行号。

源码：[`src/chronaxis/sources/asc.py:894`](../../../src/chronaxis/sources/asc.py#L894)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_blocks_ready"></a>
### `ASCRead._blocks_ready`

当前能否按块扫描：十六进制、absolute时间、参照日期已确定。

```python
ASCRead._blocks_ready() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/asc.py:917`](../../../src/chronaxis/sources/asc.py#L917)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_note_ns"></a>
### `ASCRead._note_ns`

把一帧的分析纳秒计入全部帧的最早、最晚时间。

```python
ASCRead._note_ns(ns: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ns`|int|是|无|位置或关键字。ns为分析纳秒。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/asc.py:921`](../../../src/chronaxis/sources/asc.py#L921)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_note_line"></a>
### `ASCRead._note_line`

取一条跳过的普通数据行的时间计入最早、最晚时间，换算结果与逐行读取相同。

```python
ASCRead._note_line(buf: bytes, start: int, stop: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buf`|bytes|是|无|位置或关键字。当前块。|
|`start`|int|是|无|位置或关键字。这一行第一个字节的位置。|
|`stop`|int|是|无|位置或关键字。这一行行尾换行的位置。|

#### 返回说明

None。

#### 异常说明

无。时间超出可表示范围的行不计入（逐行读取会在这一行报错；用不到的行不再报出）。做法: 不超过9位小数时纳秒换算没有舍入，直接用整数算；超过9位小数（或整数部分很长）时与逐行读取一样用十进制精确相加再按同一个函数舍入，所以两种读法得到的首末时间逐纳秒相同。

返回类型：None。

源码：[`src/chronaxis/sources/asc.py:928`](../../../src/chronaxis/sources/asc.py#L928)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_skip"></a>
### `ASCRead._skip`

计入一段跳过的普通数据行：每行算一帧，时间按这一段的首尾两行计入。

```python
ASCRead._skip(buf: bytes, cursor: int, position: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buf`|bytes|是|无|位置或关键字。当前块。|
|`cursor`|int|是|无|位置或关键字。这一段第一行之前那个换行的位置。|
|`position`|int|是|无|位置或关键字。这一段最后一行行尾换行的位置，大于cursor。|

#### 返回说明

None。

#### 异常说明

无。这些行不逐行解析，其中的格式错误与时间乱序不再报出。

返回类型：None。

源码：[`src/chronaxis/sources/asc.py:957`](../../../src/chronaxis/sources/asc.py#L957)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_bulk"></a>
### `ASCRead._bulk`

把一段整批核对通过的数据帧行按列交给plain_sink（PERF-ROUND3-01/G5、MF4-01/E1）。

```python
ASCRead._bulk(buf: bytes, cursor: int, position: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buf`|bytes|是|无|位置或关键字。当前块。|
|`cursor`|int|是|无|位置或关键字。这一段第一行之前那个换行的位置。|
|`position`|int|是|无|位置或关键字。这一段最后一行行尾换行的位置，大于cursor。|

#### 返回说明

0表示整段已交出；正数表示要逐行解析到这个位置为止（调用方按行处理，由逐行解析交出记录或报错）。

#### 异常说明

plain_sink的原错误。这一段里除了空行都是scan_asc_block核对通过的行（_block_events按它没有通过的行分段），这里只再查时间在int64范围内且不回退。本文件还没有“上一条参与检查的时间”（文件开头、触发块之后）时，先把第一行交给逐行解析建立比较点。

返回类型：int。

源码：[`src/chronaxis/sources/asc.py:974`](../../../src/chronaxis/sources/asc.py#L974)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_block_events"></a>
### `ASCRead._block_events`

找出当前块里从游标起要逐行解析的行，给出它们之前那个换行的位置（升序），最后一项是块末尾的换行。

```python
ASCRead._block_events() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int列表，至少一项。

#### 异常说明

无。只交出指定报文时用正则找；按列统计全部帧时整批核对这一块（每块一次），没有通过的行就是要逐行解析的。

返回类型：list。

源码：[`src/chronaxis/sources/asc.py:1005`](../../../src/chronaxis/sources/asc.py#L1005)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_load_block"></a>
### `ASCRead._load_block`

读入下一块文本（到行尾为止）。

```python
ASCRead._load_block() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

读到内容为True，文件结束为False。

#### 异常说明

CANTextError为行过长；预算错误。

返回类型：bool。

源码：[`src/chronaxis/sources/asc.py:1018`](../../../src/chronaxis/sources/asc.py#L1018)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-_next_in_block"></a>
### `ASCRead._next_in_block`

在当前块里前进到下一条要交出的记录。

```python
ASCRead._next_in_block()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord；或_BLOCK_DONE表示这一块处理完了。

#### 异常说明

与逐行读取同样的CANTextError（只对实际解析的行）。做法: 先找出要逐行解析的行（_block_events）——只交出指定报文时是“不是普通数据行的行”和“通道与ID是目标的行”，两个这样的行之间全是用不到的数据行，整段计数后跳过；按列统计时是整批核对没有通过的行，其余整段交给接收者。找到的行照原样逐行解析。遇到使参照日期待定的行（新的触发块）后，逐行处理到重新确定为止。

源码：[`src/chronaxis/sources/asc.py:1033`](../../../src/chronaxis/sources/asc.py#L1033)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-__next__"></a>
### `ASCRead.__next__`

读取到下一帧或EOF。

```python
ASCRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RawCANRecord。

#### 异常说明

定位格式错、I/O或取消原错。

完成/失败后释放自有资源；已返回前缀不会重复。取消回调在每个物理行前检查（整块扫描时在每条实际解析的行前）。

源码：[`src/chronaxis/sources/asc.py:1081`](../../../src/chronaxis/sources/asc.py#L1081)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-close"></a>
### `ASCRead.close`

关闭自有文件再归还预算，可重试。

```python
ASCRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

关闭或预算原错。

源码：[`src/chronaxis/sources/asc.py:1126`](../../../src/chronaxis/sources/asc.py#L1126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-__enter__"></a>
### `ASCRead.__enter__`

支持显式读取上下文。

```python
ASCRead.__enter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/sources/asc.py:1142`](../../../src/chronaxis/sources/asc.py#L1142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRead-__exit__"></a>
### `ASCRead.__exit__`

保留原错并收尾。

```python
ASCRead.__exit__(exception_type, error, traceback)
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

无原错时的关闭失败。

源码：[`src/chronaxis/sources/asc.py:1147`](../../../src/chronaxis/sources/asc.py#L1147)（行号对应 Chronaxis 0.7.0 源码）。
