# `chronaxis.sources.text_can_decode`

按需解码新ASC/CSV原帧，并接到既有数值归一化核心。

CANTextDecodeRead消费显式CANTextSpec与本次需要的SignalDefinition，逐个交付
DecodedCANRecord；未知ID、未选中和非数据帧仍保原记录，仅所需帧调用cantools。
DBC沿用decode_choices=False/allow_truncated=True参数，但新入口先严格核已选帧长度；
已定义报文解码失败直接定位，不冒充未知ID。pack_text_records输出既有SignalSeries。
完整读取核对全部原帧时间；按需ASC仅核所需通道/ID的连续顺序，并同次统计来源范围。
文件不重读；DBC加载和临时对象先付预算。
解析文件逐个关闭，失败/取消保原错误及必要恢复owner；纯BLF串行复用显式解码政策。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCRead](chronaxis.sources.asc.md#api-ASCRead)、[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFRead](chronaxis.sources.blf.md#api-BLFRead)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANCSVRead](chronaxis.sources.raw_csv.md#api-CANCSVRead)、[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[CANTextSourceRef](chronaxis.sources.text_can_ref.md#api-CANTextSourceRef)、[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[MDFRead](chronaxis.sources.mdf.md#api-MDFRead)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)、[_UntimedBLFRecord](chronaxis.sources.blf.md#api-_UntimedBLFRecord)

## 对象导航

|对象|用途|
|---|---|
|[`DecodedCANRecord`](#api-DecodedCANRecord)|保留一条原帧及本次所需原信号值；非decoded记录的values必须为空。|
|[`DecodedCANRecord.__post_init__`](#api-DecodedCANRecord-__post_init__)|核记录冻结结构。|
|[`DecodedCANRecord._from_bound_values`](#api-DecodedCANRecord-_from_bound_values)|用本次绑定已经解析的字段名建立内部记录，其余检查与公开构造相同。|
|[`DecodedCANRecord._validate`](#api-DecodedCANRecord-_validate)|检查固定记录，内部已绑定键只核成员关系。|
|[`CANTextDecodeRead`](#api-CANTextDecodeRead)|拥有单次DBC和逐文件解析器；EOF后保有限元数据到显式close。|
|[`CANTextDecodeRead.__init__`](#api-CANTextDecodeRead-__init__)|只核声明并预约固定费用。|
|[`CANTextDecodeRead.closed`](#api-CANTextDecodeRead-closed)|查看本对象负责的资源是否已经全部关闭。|
|[`CANTextDecodeRead.exhausted`](#api-CANTextDecodeRead-exhausted)|区别真实全文件EOF与提前close。|
|[`CANTextDecodeRead.metadata`](#api-CANTextDecodeRead-metadata)|取得本次读取使用的DBC及其相关记录。|
|[`CANTextDecodeRead.prepare_metadata`](#api-CANTextDecodeRead-prepare_metadata)|只初始化一次DBC，供计算在首帧前取得周期。|
|[`CANTextDecodeRead._start`](#api-CANTextDecodeRead-_start)|一次加载并核所需定位/单位。|
|[`CANTextDecodeRead._start_without_dbc`](#api-CANTextDecodeRead-_start_without_dbc)|来源没有DBC时的首次准备：不加载DBC。没有信号时只交付原帧与时间（FRAME-CONVERT-01）；|
|[`CANTextDecodeRead._decode`](#api-CANTextDecodeRead-_decode)|给本条原帧分类并按需解码。|
|[`CANTextDecodeRead.__iter__`](#api-CANTextDecodeRead-__iter__)|迭代同次读取。|
|[`CANTextDecodeRead._time_selected`](#api-CANTextDecodeRead-_time_selected)|判断此帧是否属于所需通道与ID；不解码、不改时间。|
|[`CANTextDecodeRead._open_input`](#api-CANTextDecodeRead-_open_input)|打开当前这个输入文件，按它的格式选读取器。|
|[`CANTextDecodeRead._finish_input`](#api-CANTextDecodeRead-_finish_input)|当前输入文件读完：计入帧数、首末时间与先后的比较点，关闭它，换下一个。|
|[`CANTextDecodeRead._file_fact`](#api-CANTextDecodeRead-_file_fact)|取刚读完的文件的帧数与首末时间，只用读取时已经有的值，不多读也不多算。|
|[`CANTextDecodeRead.__next__`](#api-CANTextDecodeRead-__next__)|逐条返回原始报文和本次请求的解码信号值。|
|[`CANTextDecodeRead.block_columns`](#api-CANTextDecodeRead-block_columns)|把下一块BLF里挑中的帧（或原始报文CSV里下一段要交出的行，见_csv_columns）整批解码成一个列块|
|[`CANTextDecodeRead.block_boundary`](#api-CANTextDecodeRead-block_boundary)|当前BLF读取器是否正停在两块之间（上一块里挑中的帧已取完）。|
|[`CANTextDecodeRead._mdf_blocks`](#api-CANTextDecodeRead-_mdf_blocks)|MF4能否整段解码（只看读取设置）；条件与BLF的整块解码相同。|
|[`CANTextDecodeRead._csv_blocks`](#api-CANTextDecodeRead-_csv_blocks)|这个来源的原始报文CSV能否整段解码（只看读取设置，不看下一段的内容）。|
|[`CANTextDecodeRead._after_block`](#api-CANTextDecodeRead-_after_block)|整批计入一块之后，更新帧数、来源时间范围和日期参照，与逐条读取时每条记录后的更新相同。|
|[`CANTextDecodeRead._block_layouts`](#api-CANTextDecodeRead-_block_layouts)|把一块BLF里挑中的帧按帧身份分组并取出各字段的值。|
|[`CANTextDecodeRead._layouts`](#api-CANTextDecodeRead-_layouts)|把一批帧分组取值；做不成时让绑定解析器回到分组之前的样子。|
|[`CANTextDecodeRead._layout_groups`](#api-CANTextDecodeRead-_layout_groups)|把一批数据帧与远程帧按帧身份分组并取出各字段的值（BLF的一块、MF4与原始报文CSV的一段共用）。|
|[`CANTextDecodeRead._group_plan`](#api-CANTextDecodeRead-_group_plan)|取一种帧（通道、报文ID、帧型相同）的解码安排；每种帧只在第一次遇到时算一次。|
|[`CANTextDecodeRead._group_values`](#api-CANTextDecodeRead-_group_values)|逐帧调用cantools取一组帧的值（不能整批取值的信号、数据比报文短的帧）。|
|[`CANTextDecodeRead._mdf_columns`](#api-CANTextDecodeRead-_mdf_columns)|把MF4里下一段要交出的帧整段解码成一个列块，不为每一帧建记录。|
|[`CANTextDecodeRead._csv_columns`](#api-CANTextDecodeRead-_csv_columns)|把原始报文CSV里下一段要交出的行整段解码成一个列块（PERF-ROUND3-01/G4），不为每一行建记录。|
|[`CANTextDecodeRead._blf_observation`](#api-CANTextDecodeRead-_blf_observation)|接收BLF投影前已核的范围和顺序事实。|
|[`CANTextDecodeRead._asc_observation`](#api-CANTextDecodeRead-_asc_observation)|接收“只交出指定报文”的ASC读取器按全部帧统计的最早、最晚时间。|
|[`CANTextDecodeRead._mdf_observation`](#api-CANTextDecodeRead-_mdf_observation)|接收MF4读取器按全部帧统计的最早、最晚时间，以及没有限定ID时文件之间的先后。|
|[`CANTextDecodeRead._csv_observation`](#api-CANTextDecodeRead-_csv_observation)|接收“只交出指定ID”的CSV读取器按全部行统计的事实。|
|[`CANTextDecodeRead.close`](#api-CANTextDecodeRead-close)|关闭自有解析器及DBC状态，可重试。|
|[`CANTextDecodeRead.__enter__`](#api-CANTextDecodeRead-__enter__)|建立显式资源上下文。|
|[`CANTextDecodeRead.__exit__`](#api-CANTextDecodeRead-__exit__)|保原业务错误并收尾。|
|[`pack_text_records`](#api-pack_text_records)|把有限已解码原帧交给现有数值核心，不再次解码或重复DBC缩放。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path
from ..dbc_loading import load_dbc_file
from .bit_fields import is_bit_field
from ..core.binding import SignalDefinition
from ..core.validation import require_identifier
from ..execution.history import _metadata_bytes
from ..legacy.records import field_to_dict
from ..legacy.decode_policy import check_decode_length, decode_serial_frame
from ..legacy.worker import _field_metadata
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from .asc import ASCSpec, ASCRead
from .file_boundaries import boundary_message
from .frame_kinds import frame_kind
from .blf import BLFSpec, BLFRead, _UntimedBLFRecord
from .mdf import MDFRead, MDFSpec
from .raw_csv import CANCSVRead
from .raw_can import RawCANRecord, CANTextError
from .can_spec import can_field_from_key
from .models import freeze_metadata
from .packing import pack_decoded
from .text_can_ref import CANTextSourceRef
from .text_can_spec import CANTextSpec
```

</details>

<a id="api-DecodedCANRecord"></a>
## `DecodedCANRecord`

保留一条原帧及本次所需原信号值；非decoded记录的values必须为空。

```python
class DecodedCANRecord
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|当前来源名称。|
|`input_index`|int|是|无|原输入列表位置。|
|`sequence`|int|是|无|全部文件连续的原帧序号，不仅是参与计算的序号。|
|`raw`|[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord) &#124; [_UntimedBLFRecord](chronaxis.sources.blf.md#api-_UntimedBLFRecord)|是|无|保留原帧；无时间需求的BLF记录明确不提供时间。|
|`values`|tuple[tuple[str, int &#124; float &#124; bool &#124; None], ...]|是|无|规范CAN字段键到DBC物理值。|
|`status`|str|是|无|`decoded`：已用DBC解码；`unknown`：DBC中找不到该报文；`unselected`：本次未选择解码该报文；`non_data`：远程帧或错误帧，不按普通数据帧解码。解析错误会报错，不改记为unknown。|
|`frame_values`|tuple[tuple[str, int &#124; float &#124; bool &#124; None], ...]|否|()|显式重建所需原物理字段。|
|`frame_layout`|tuple[tuple[str, int], ...]|否|()|当次复用选择器的原始码值。|

源码：[`src/chronaxis/sources/text_can_decode.py:44`](../../../src/chronaxis/sources/text_can_decode.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DecodedCANRecord-__post_init__"></a>
### `DecodedCANRecord.__post_init__`

核记录冻结结构。

```python
DecodedCANRecord.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

来源、位置、状态或值结构非法。

本函数直接报告的具体错误：

- `ValueError`：`Invalid decoded CAN record structure or state` - `ValueError`：`A frame that was not decoded cannot carry signal values` - `ValueError`：`A frame that was not decoded cannot have rebuilt values` - `TypeError`：`Decoded values need standard field keys and number or None values` - `ValueError`：`Duplicate decoded CAN field` - `ValueError`：`Invalid rebuilt values or layout`

源码：[`src/chronaxis/sources/text_can_decode.py:56`](../../../src/chronaxis/sources/text_can_decode.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DecodedCANRecord-_from_bound_values"></a>
### `DecodedCANRecord._from_bound_values`

用本次绑定已经解析的字段名建立内部记录，其余检查与公开构造相同。

```python
DecodedCANRecord._from_bound_values(source, input_index, sequence, raw, values, status, frame_values, frame_layout, known_fields)
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|位置或关键字。当前记录所属的来源名称。|
|`input_index`|int|是|无|位置或关键字。原始输入文件的非负序号。|
|`sequence`|int|是|无|位置或关键字。当前来源跨文件的原始记录非负序号，用于保持记录顺序。|
|`raw`|[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord) &#124; [_UntimedBLFRecord](chronaxis.sources.blf.md#api-_UntimedBLFRecord)|是|无|位置或关键字。已读取的原始记录；无需时间的BLF逐消息任务可以传入内部无时间记录。|
|`values`|tuple[tuple[str, int &#124; float &#124; bool &#124; None], ...]|是|无|位置或关键字。本次所需信号的规范字段键与解码值；键必须属于known_fields且不重复，未解码状态必须为空。|
|`status`|str|是|无|位置或关键字。当前记录的处理状态：decoded、unknown、unselected或non_data；非decoded状态不得携带解码值。|
|`frame_values`|tuple[tuple[str, int &#124; float &#124; bool &#124; None], ...]|是|无|位置或关键字。仅在请求重建报文时保留的信号名称与物理值；不需要重建时为空。|
|`frame_layout`|tuple[tuple[str, int], ...]|是|无|位置或关键字。仅在请求重建报文时保留的多路复用信号名称与原始整数编码；不需要重建时为空。|
|`known_fields`|frozenset[str] &#124; set[str]|是|无|位置或关键字。当前绑定或有界批次已解析过的规范字段键集合；这里只复用键解析，仍检查成员、重复键、类型及记录结构。|

#### 返回说明

新的冻结DecodedCANRecord，不持有额外的绑定副本。

#### 异常说明

字段不在当前绑定中、值类型或记录结构不合法时拒绝。外部构造仍调用完整字段解析；此入口只供同次解码结果复用绑定检查。

源码：[`src/chronaxis/sources/text_can_decode.py:62`](../../../src/chronaxis/sources/text_can_decode.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DecodedCANRecord-_validate"></a>
### `DecodedCANRecord._validate`

检查固定记录，内部已绑定键只核成员关系。

```python
DecodedCANRecord._validate(known_fields)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`known_fields`|frozenset[str] &#124; set[str] &#124; None|是|无|位置或关键字。内部读取或有界块中已解析的规范字段键；非None时复用键解析并核成员及重复键，None使公开构造完整解析每个键。|

#### 返回说明

None。

#### 异常说明

非法结构、未知字段、重复键或无值状态携带数据。

源码：[`src/chronaxis/sources/text_can_decode.py:81`](../../../src/chronaxis/sources/text_can_decode.py#L81)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead"></a>
## `CANTextDecodeRead`

拥有单次DBC和逐文件解析器；EOF后保有限元数据到显式close。

```python
CANTextDecodeRead(spec, budget, signals, *, check_cancel=None, database_context=None, classify_unselected=True, cycle_fields=(), metadata_fields=(), integrity=True, trace=True, retain_source_time=True, selected_ids=None, time_frame_ids=None, emit_frame_ids=None, blf_time_scope='source', legacy_blf_decode=False, serial_blf_policy=None, post_decode_frame_ids=None)
```


源码：[`src/chronaxis/sources/text_can_decode.py:118`](../../../src/chronaxis/sources/text_can_decode.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-__init__"></a>
### `CANTextDecodeRead.__init__`

只核声明并预约固定费用。

```python
CANTextDecodeRead.__init__(spec, budget, signals, *, check_cancel=None, database_context=None, classify_unselected=True, cycle_fields=(), metadata_fields=(), integrity=True, trace=True, retain_source_time=True, selected_ids=None, time_frame_ids=None, emit_frame_ids=None, blf_time_scope='source', legacy_blf_decode=False, serial_blf_policy=None, post_decode_frame_ids=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)|是|无|位置或关键字。ASC或原始CSV文本CAN来源配置，包括输入格式与DBC设置。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。当前读取共用的资源额度管理器，解码和保留数据前先预约所需资源。|
|`signals`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|是|无|位置或关键字。实际需要的信号定义，根据明确字段定位选择解码后的信号。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消检查函数。需要终止时由它抛出异常；None表示不额外调用取消检查。|
|`database_context`|FrameDBCContext &#124; None|否|None|仅关键字。本次已加载的DBC上下文；提供时借用数据库，None按读取流程加载所需DBC。|
|`classify_unselected`|bool|否|True|仅关键字。是否检查未选报文的分类信息；关闭时在确认报文不相关后尽早跳过。|
|`cycle_fields`|tuple[LegacyCANField, ...]|否|()|仅关键字。需要读取DBC周期的字段定位集合；初始化时读取元数据，不逐帧读取DBC。|
|`metadata_fields`|tuple[LegacyCANField, ...]|否|()|仅关键字。仅请求驱动信号的DBC候选声明，默认空tuple；用于确认实际帧身份，不请求信号值，也不增加普通样本或值解码。|
|`integrity`|bool|否|True|仅关键字。是否执行本对象的额外内容摘要或认证核验；False仍保留结构、类型、预算及必要文件变化检查。|
|`trace`|bool|否|True|仅关键字。是否保存此功能的详细来源或输入追溯；False在生成处跳过，不能先构造再隐藏。|
|`retain_source_time`|bool|否|True|仅关键字。是否保留导出实际需要的源时间坐标；关闭时不额外保留源时间副本。|
|`selected_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。需要处理的报文ID；默认None读取全部记录。仅在不需要完整原帧和来源时间的消息分析路径使用：原始CSV先读ID，未匹配时跳过该行的时间、载荷和帧型解析；目标记录仍完整校验。ASC路径不使用此筛选。|
|`time_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。本次需要检查时间顺序的CAN报文ID；同时限定来源的内部通道。None检查完整序列；空元组不交付帧但仍同次统计来源范围。完整检查或原帧导出不得传选择集合。|
|`emit_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。限定实际交付的报文ID集合。None交付全部已解析帧；筛选不自动缩小任务要求的时间检查和观测范围。|
|`blf_time_scope`|str|否|'source'|仅关键字。纯BLF按需时间范围：source检查并观测全部记录；selected只采目标时间；none明确不采时间，仅用于无需时间的逐消息累计。时间归并不能使用none。|
|`legacy_blf_decode`|bool|否|False|仅关键字。默认False；规范化纯can_blf的legacy转接设True，串行与并行均保留其长度政策和DecodeError缺值行为；其他异常按各入口政策处理。|
|`serial_blf_policy`|str &#124; None|否|None|仅关键字。仅纯BLF串行使用requested或all，保留该入口的解码范围和异常政策；None采用文本/并行共用规则，不传给并行读取器。|
|`post_decode_frame_ids`|tuple[int, ...] &#124; None|否|None|仅关键字。仅串行all在每帧解码和完整值检查后筛选交付ID；None全部交付，不减少解码调用，也不下推并行。|

#### 返回说明

未开始读取的owner。

#### 异常说明

声明/预算错误；持续清理失败附text_can_cleanup_owner。

本函数直接报告的具体错误：

- `TypeError`：`Text CAN reading needs the static settings, a budget and the needed signal definitions` - `ValueError`：`Text CAN names must be unique` - `ValueError`：`The text CAN field channel does not match the source` - `ValueError`：`A shared DBC context must match the current file and shared budget`

源码：[`src/chronaxis/sources/text_can_decode.py:121`](../../../src/chronaxis/sources/text_can_decode.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-closed"></a>
### `CANTextDecodeRead.closed`

查看本对象负责的资源是否已经全部关闭。

```python
CANTextDecodeRead.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

True表示本对象的关闭已完成；False表示尚未关闭完毕。

#### 异常说明

无。

源码：[`src/chronaxis/sources/text_can_decode.py:226`](../../../src/chronaxis/sources/text_can_decode.py#L226)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-exhausted"></a>
### `CANTextDecodeRead.exhausted`

区别真实全文件EOF与提前close。

```python
CANTextDecodeRead.exhausted
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

True表示输入或结果已正常读完；False表示尚未正常读完。发生异常不等于正常读完。

#### 异常说明

无。

源码：[`src/chronaxis/sources/text_can_decode.py:232`](../../../src/chronaxis/sources/text_can_decode.py#L232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-metadata"></a>
### `CANTextDecodeRead.metadata`

取得本次读取使用的DBC及其相关记录。

```python
CANTextDecodeRead.metadata
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

冻结Mapping。

#### 异常说明

未启动或已关闭时ResultClosedError。

本函数直接报告的具体错误：

- `ResultClosedError`：`Text CAN has no DBC metadata from this run yet`

源码：[`src/chronaxis/sources/text_can_decode.py:238`](../../../src/chronaxis/sources/text_can_decode.py#L238)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-prepare_metadata"></a>
### `CANTextDecodeRead.prepare_metadata`

只初始化一次DBC，供计算在首帧前取得周期。

```python
CANTextDecodeRead.prepare_metadata()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

同次冻结元数据。

#### 异常说明

失败/关闭拒绝，启动错误交实际owner清理。不打开原始文件，不改变EOF状态。

源码：[`src/chronaxis/sources/text_can_decode.py:245`](../../../src/chronaxis/sources/text_can_decode.py#L245)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_start"></a>
### `CANTextDecodeRead._start`

一次加载并核所需定位/单位。

```python
CANTextDecodeRead._start()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原DBC/I/O/预算或单位不符。

本函数直接报告的具体错误：

- `ValueError`：`The DBC changed while it was being loaded`

源码：[`src/chronaxis/sources/text_can_decode.py:262`](../../../src/chronaxis/sources/text_can_decode.py#L262)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_start_without_dbc"></a>
### `CANTextDecodeRead._start_without_dbc`

来源没有DBC时的首次准备：不加载DBC。没有信号时只交付原帧与时间（FRAME-CONVERT-01）；
信号全是位段写法时（BIT-SIGNAL-01）照常建绑定，直接按字节和位取值。

```python
CANTextDecodeRead._start_without_dbc(cantools: 'ModuleType') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cantools`|ModuleType|是|无|位置或关键字。已导入的cantools，只用来记录版本。|

#### 返回说明

None。

#### 异常说明

ValueError为没有DBC却要解码DBC信号、要DBC周期或借用DBC上下文（规划阶段已拒绝，这里防止直接调用时出错）；预算错误。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:325`](../../../src/chronaxis/sources/text_can_decode.py#L325)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_decode"></a>
### `CANTextDecodeRead._decode`

给本条原帧分类并按需解码。

```python
CANTextDecodeRead._decode(raw)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)|是|无|位置或关键字。raw为本次实际RawCANRecord。|

#### 返回说明

(values,status)。

#### 异常说明

所选政策的长度检查或非DBC解码错误。文本legacy遇DecodeError停止；strict/partial及明确的纯BLF legacy转接将其记为本条无值，缺失信号不沿用前值。

源码：[`src/chronaxis/sources/text_can_decode.py:353`](../../../src/chronaxis/sources/text_can_decode.py#L353)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-__iter__"></a>
### `CANTextDecodeRead.__iter__`

迭代同次读取。

```python
CANTextDecodeRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/sources/text_can_decode.py:423`](../../../src/chronaxis/sources/text_can_decode.py#L423)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_time_selected"></a>
### `CANTextDecodeRead._time_selected`

判断此帧是否属于所需通道与ID；不解码、不改时间。

```python
CANTextDecodeRead._time_selected(frame)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。已经解析的当前原帧；只读取其内部通道和报文ID，判断是否属于本次所需时间序列。|

#### 返回说明

bool；None选择全部帧。

#### 异常说明

无。纯BLF串行按ID沿用旧时间范围，其他来源同时匹配通道；同ID帧型交绑定解析器核对。

源码：[`src/chronaxis/sources/text_can_decode.py:428`](../../../src/chronaxis/sources/text_can_decode.py#L428)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_open_input"></a>
### `CANTextDecodeRead._open_input`

打开当前这个输入文件，按它的格式选读取器。

```python
CANTextDecodeRead._open_input() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

打开、格式或预算错误；没有返回的读取器由本对象接管清理。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:437`](../../../src/chronaxis/sources/text_can_decode.py#L437)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_finish_input"></a>
### `CANTextDecodeRead._finish_input`

当前输入文件读完：计入帧数、首末时间与先后的比较点，关闭它，换下一个。

```python
CANTextDecodeRead._finish_input() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:470`](../../../src/chronaxis/sources/text_can_decode.py#L470)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_file_fact"></a>
### `CANTextDecodeRead._file_fact`

取刚读完的文件的帧数与首末时间，只用读取时已经有的值，不多读也不多算。

```python
CANTextDecodeRead._file_fact() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(帧数, 最早, 最晚分析时间的纳秒)；不知道整个文件的首末时间时后两项为None。

#### 异常说明

无。不知道的情形: BLF只看目标报文的时间或完全不看时间；原始报文CSV只解析目标行；一个来源有多个文件、读取器又逐条交出全部帧，这时只累计了整个来源的首末，分不到各文件。

返回类型：tuple。

源码：[`src/chronaxis/sources/text_can_decode.py:493`](../../../src/chronaxis/sources/text_can_decode.py#L493)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-__next__"></a>
### `CANTextDecodeRead.__next__`

逐条返回原始报文和本次请求的解码信号值。

```python
CANTextDecodeRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

DecodedCANRecord。

#### 异常说明

EOF/定位数据错/原I/O、预算、取消。

源码：[`src/chronaxis/sources/text_can_decode.py:508`](../../../src/chronaxis/sources/text_can_decode.py#L508)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-block_columns"></a>
### `CANTextDecodeRead.block_columns`

把下一块BLF里挑中的帧（或原始报文CSV里下一段要交出的行，见_csv_columns）整批解码成一个列块
（PERF-ROUND3-01/G6、G4），不为每一帧建记录。

```python
CANTextDecodeRead.block_columns(raw_sequence: bool)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw_sequence`|bool|是|无|位置或关键字。True时序号列取各帧在原文件内的帧序号（工作进程用），False时取全部文件连续的序号 （与逐条交付的记录相同）。|

#### 返回说明

CANColumnChunk（至少一行）；现在不能整批处理时为None——调用方照常逐条next，由逐条路径处理这一块或报错。

#### 异常说明

读取下一块时与逐帧读取相同的错误。只在最常见的读法上启用：纯BLF按ID挑帧、有DBC、没有位段信号、不保留原帧与记录时间、不带重采样用的DBC上下文；单个BLF文件的串行读法只在按需解码（requested）时启用，全部解码（all）仍逐帧。一块里只要有一处逐帧解码时可能报错或要特别处理的情况（数据长度与DBC不符、同一绑定对上多种帧型、时间早于上一文件的结尾等），这一块就整块留给逐条路径，报错与原来相同。各列与逐条解码后收成的列块相同：时间、序号、帧身份与字段键相同的行归一种布局，布局按首次出现的先后排列；规整的信号整批取值（dbc_columns），其余信号逐帧调用cantools。

源码：[`src/chronaxis/sources/text_can_decode.py:582`](../../../src/chronaxis/sources/text_can_decode.py#L582)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-block_boundary"></a>
### `CANTextDecodeRead.block_boundary`

当前BLF读取器是否正停在两块之间（上一块里挑中的帧已取完）。

```python
CANTextDecodeRead.block_boundary: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

逐条收集列块的循环在这里停一下，下一次先试block_columns，使整块解码尽快接上。

返回类型：bool。

源码：[`src/chronaxis/sources/text_can_decode.py:650`](../../../src/chronaxis/sources/text_can_decode.py#L650)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_mdf_blocks"></a>
### `CANTextDecodeRead._mdf_blocks`

MF4能否整段解码（只看读取设置）；条件与BLF的整块解码相同。

```python
CANTextDecodeRead._mdf_blocks() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/text_can_decode.py:659`](../../../src/chronaxis/sources/text_can_decode.py#L659)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_csv_blocks"></a>
### `CANTextDecodeRead._csv_blocks`

这个来源的原始报文CSV能否整段解码（只看读取设置，不看下一段的内容）。

```python
CANTextDecodeRead._csv_blocks(raw: 'CANCSVRead') -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|[CANCSVRead](chronaxis.sources.raw_csv.md#api-CANCSVRead)|是|无|位置或关键字。raw为当前的原始报文CSV读取器。|

#### 返回说明

bool。

#### 异常说明

无。

条件与BLF的整块解码相同（有DBC、没有位段信号、不保留原帧与记录时间等）；另要求读取器交出的行都参与时间先后的核对、都要交付——只核部分ID的先后、或交付前还要再筛ID时保持逐条读取。

返回类型：bool。

源码：[`src/chronaxis/sources/text_can_decode.py:666`](../../../src/chronaxis/sources/text_can_decode.py#L666)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_after_block"></a>
### `CANTextDecodeRead._after_block`

整批计入一块之后，更新帧数、来源时间范围和日期参照，与逐条读取时每条记录后的更新相同。

```python
CANTextDecodeRead._after_block(raw: 'BLFRead') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|[BLFRead](chronaxis.sources.blf.md#api-BLFRead)|是|无|位置或关键字。raw为当前BLF读取器。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:677`](../../../src/chronaxis/sources/text_can_decode.py#L677)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_block_layouts"></a>
### `CANTextDecodeRead._block_layouts`

把一块BLF里挑中的帧按帧身份分组并取出各字段的值。

```python
CANTextDecodeRead._block_layouts(block: object, chosen: object, np: object, typed: object)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|object|是|无|位置或关键字。当前块。|
|`chosen`|object|是|无|位置或关键字。挑中帧在块内的下标，升序。|
|`np`|object|是|无|位置或关键字。numpy模块。|
|`typed`|object|是|无|位置或关键字。把一列Python值收成数组的函数（列块用的同一个）。|

#### 返回说明

(布局tuple, 各布局的行号tuple, 各布局的值列tuple, 实际解码的帧数)；这一块不能整批处理时为None。

#### 异常说明

无（逐帧路径会报错的情形都返回None，由它报出）。

源码：[`src/chronaxis/sources/text_can_decode.py:687`](../../../src/chronaxis/sources/text_can_decode.py#L687)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_layouts"></a>
### `CANTextDecodeRead._layouts`

把一批帧分组取值；做不成时让绑定解析器回到分组之前的样子。

```python
CANTextDecodeRead._layouts(*batch: object)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|object|否|()|可变位置。batch为_layout_groups的各参数。|

#### 返回说明

同_layout_groups。

#### 异常说明

无。分组时每种帧都会在绑定解析器里登记见过的帧型。整批交付时登记的内容与先后无关；这批帧要改为逐条处理时必须退回，否则后面的帧型先登记了，逐条处理报出的就不是文件里最先出错的那一帧。

源码：[`src/chronaxis/sources/text_can_decode.py:719`](../../../src/chronaxis/sources/text_can_decode.py#L719)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_layout_groups"></a>
### `CANTextDecodeRead._layout_groups`

把一批数据帧与远程帧按帧身份分组并取出各字段的值（BLF的一块、MF4与原始报文CSV的一段共用）。

```python
CANTextDecodeRead._layout_groups(channel: object, identifier: object, extended: object, remote: object, sizes: object, payloads_of: object, frame_of: object, np: object, typed: object, fast: object=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|object|是|无|位置或关键字。各帧的通道（从0起，int64数组）。|
|`identifier`|object|是|无|位置或关键字。各帧的报文ID（不含扩展位）。|
|`extended`|object|是|无|位置或关键字。各帧是否扩展帧（bool数组）。|
|`remote`|object|是|无|位置或关键字。各帧是否远程帧（bool数组）。|
|`sizes`|object|是|无|位置或关键字。各帧的数据字节数（0到8，CAN FD帧到64）。|
|`payloads_of`|object|是|无|位置或关键字。callable(组内各帧的位置数组) -> uint8矩阵，形状(帧数, 至少8)，字节数以外的列不看。|
|`frame_of`|object|是|无|位置或关键字。callable(一帧的位置) -> 这一帧的原帧（LegacyRawFrame），用来确定这种报文怎样解码。|
|`np`|object|是|无|位置或关键字。numpy模块。|
|`typed`|object|是|无|位置或关键字。把一列Python值收成数组的函数（列块用的同一个）。|
|`fast`|object|否|None|位置或关键字。各帧是否CAN FD帧（bool数组）；None表示都不是。|

#### 返回说明

(布局tuple, 各布局的行号tuple, 各布局的值列tuple, 实际解码的帧数)；这批帧不能整批处理时为None。

#### 异常说明

无（逐帧路径会报错的情形都返回None，由它报出）。

源码：[`src/chronaxis/sources/text_can_decode.py:735`](../../../src/chronaxis/sources/text_can_decode.py#L735)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_group_plan"></a>
### `CANTextDecodeRead._group_plan`

取一种帧（通道、报文ID、帧型相同）的解码安排；每种帧只在第一次遇到时算一次。

```python
CANTextDecodeRead._group_plan(code: int, frame_of: object, member: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`code`|int|是|无|位置或关键字。code为分组键|
|`frame_of`|object|是|无|位置或关键字。frame_of为按位置建原帧的函数|
|`member`|int|是|无|位置或关键字。member为这种帧的一个位置（用来建一条有代表性的原帧）。|

#### 返回说明

(帧身份六元组, 字段键tuple, DBC报文或None, 整批取值对象或None, 信号名tuple)；逐帧路径在这种帧上会报错（绑定歧义等）时为None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/text_can_decode.py:792`](../../../src/chronaxis/sources/text_can_decode.py#L792)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_group_values"></a>
### `CANTextDecodeRead._group_values`

逐帧调用cantools取一组帧的值（不能整批取值的信号、数据比报文短的帧）。

```python
CANTextDecodeRead._group_values(payloads: object, lengths: list, message: object, names: tuple, typed: object)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|object|是|无|位置或关键字。payloads为这组帧的数据字节矩阵|
|`lengths`|list|是|无|位置或关键字。lengths为各帧的数据字节数|
|`message`|object|是|无|位置或关键字。message为DBC报文|
|`names`|tuple|是|无|位置或关键字。names为要取的信号名|
|`typed`|object|是|无|位置或关键字。带有明确类型的为把一列值收成数组的函数。|

#### 返回说明

各信号一列（数组或list）；逐帧路径在某一帧上会报错时为None。

#### 异常说明

无。与_decode的处理相同：解码失败且政策不是legacy时这一帧各信号记为None；政策为legacy时逐帧路径会报错，这里返回None交给它。

源码：[`src/chronaxis/sources/text_can_decode.py:829`](../../../src/chronaxis/sources/text_can_decode.py#L829)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_mdf_columns"></a>
### `CANTextDecodeRead._mdf_columns`

把MF4里下一段要交出的帧整段解码成一个列块，不为每一帧建记录。

```python
CANTextDecodeRead._mdf_columns(raw_sequence: bool)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw_sequence`|bool|是|无|位置或关键字。raw_sequence含义同block_columns。|

#### 返回说明

CANColumnChunk（至少一行）；现在不能整段处理时为None，调用方照常逐条next。

#### 异常说明

读取器的原错误。文件读完就地换下一个，所以每个文件的开头也能整段处理。一段里有错误帧、长度与DBC不符、早于上一条交出的帧这些情况时，这一段改为逐条交出，由逐条路径处理或报错。

源码：[`src/chronaxis/sources/text_can_decode.py:858`](../../../src/chronaxis/sources/text_can_decode.py#L858)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_csv_columns"></a>
### `CANTextDecodeRead._csv_columns`

把原始报文CSV里下一段要交出的行整段解码成一个列块（PERF-ROUND3-01/G4），不为每一行建记录。

```python
CANTextDecodeRead._csv_columns(raw: 'CANCSVRead', raw_sequence: bool)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|[CANCSVRead](chronaxis.sources.raw_csv.md#api-CANCSVRead)|是|无|位置或关键字。raw为当前的原始报文CSV读取器|
|`raw_sequence`|bool|是|无|位置或关键字。raw_sequence含义同block_columns。|

#### 返回说明

CANColumnChunk（至少一行）；现在不能整段处理时为None，调用方照常逐条next。

#### 异常说明

CANTextError为本文件第一行早于上一文件最后一行、或这一段第一行早于上一条交付的目标帧（文字与逐条读取相同）；读下一块时读取器的原错误。启用条件见_csv_blocks，且读取器是限定了ID的整批解析（只交出指定ID，或按ID跳行）。按ID跳行时别的通道上同ID的行照常交付、不带值，与逐条读取相同。一段里有逐条解码会报错或要特别处理的情况（数据长度与DBC不符、同一绑定对上多种帧型）时，这一段改为逐条交出。

源码：[`src/chronaxis/sources/text_can_decode.py:916`](../../../src/chronaxis/sources/text_can_decode.py#L916)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_blf_observation"></a>
### `CANTextDecodeRead._blf_observation`

接收BLF投影前已核的范围和顺序事实。

```python
CANTextDecodeRead._blf_observation()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

文件尾部只有无关帧时也更新来源结束；这些事实不能当成已消费水位。

源码：[`src/chronaxis/sources/text_can_decode.py:971`](../../../src/chronaxis/sources/text_can_decode.py#L971)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_asc_observation"></a>
### `CANTextDecodeRead._asc_observation`

接收“只交出指定报文”的ASC读取器按全部帧统计的最早、最晚时间。

```python
CANTextDecodeRead._asc_observation() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

这种读取器不为用不到的报文建记录（PERF-ROUND3-01），来源的时间范围要从它那里取；文件尾部只有无关帧时也更新来源结束。逐行读取的ASC读取器不提供这两个值，这里什么也不做。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:985`](../../../src/chronaxis/sources/text_can_decode.py#L985)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_mdf_observation"></a>
### `CANTextDecodeRead._mdf_observation`

接收MF4读取器按全部帧统计的最早、最晚时间，以及没有限定ID时文件之间的先后。

```python
CANTextDecodeRead._mdf_observation() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:995`](../../../src/chronaxis/sources/text_can_decode.py#L995)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-_csv_observation"></a>
### `CANTextDecodeRead._csv_observation`

接收“只交出指定ID”的CSV读取器按全部行统计的事实。

```python
CANTextDecodeRead._csv_observation(finished: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`finished`|bool|是|无|位置或关键字。finished为这个文件是否已读完。|

#### 返回说明

None。

#### 异常说明

CANTextError为本文件第一行早于上一文件最后一行（文字与逐条交付全部帧时相同）。

这种读取器不为无关报文建记录，所以来源的最早、最晚时间要从它那里取；分卷交界的时间先后也按它实际解析了的行核对（input_check为full时是全部行；为auto时是目标行与每块首末行，文件的第一行与最后一行总在其中）：每个文件第一次有统计时，拿它第一行的时间与上一文件最后一行比较；文件读完时，把比较点推进到它的最后一行。

返回类型：None。

源码：[`src/chronaxis/sources/text_can_decode.py:1009`](../../../src/chronaxis/sources/text_can_decode.py#L1009)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-close"></a>
### `CANTextDecodeRead.close`

关闭自有解析器及DBC状态，可重试。

```python
CANTextDecodeRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原关闭/预算错误。

源码：[`src/chronaxis/sources/text_can_decode.py:1035`](../../../src/chronaxis/sources/text_can_decode.py#L1035)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-__enter__"></a>
### `CANTextDecodeRead.__enter__`

建立显式资源上下文。

```python
CANTextDecodeRead.__enter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/sources/text_can_decode.py:1054`](../../../src/chronaxis/sources/text_can_decode.py#L1054)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANTextDecodeRead-__exit__"></a>
### `CANTextDecodeRead.__exit__`

保原业务错误并收尾。

```python
CANTextDecodeRead.__exit__(exception_type, error, traceback)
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

正常退出时的关闭错误。

源码：[`src/chronaxis/sources/text_can_decode.py:1059`](../../../src/chronaxis/sources/text_can_decode.py#L1059)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-pack_text_records"></a>
## `pack_text_records`

把有限已解码原帧交给现有数值核心，不再次解码或重复DBC缩放。

```python
pack_text_records(definition, records, session_id, backend)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)|是|无|位置或关键字。definition为SignalDefinition|
|`records`|tuple|是|无|位置或关键字。records为有限DecodedCANRecord tuple|
|`session_id`|str|是|无|位置或关键字。session_id会话|
|`backend`|str|是|无|位置或关键字。`"reference"`使用独立参考计算；`"numpy"`使用NumPy数组计算。须明确选择一种。|

### 返回说明

SignalSeries，保精确纳秒、同一时刻原序号和CANTextSourceRef；调用方负责批次数组的长期预算。

### 异常说明

来源/声明/记录类型不符，或既有pack_decoded类型、数值转换错误。

本函数直接报告的具体错误：

- `TypeError`：`Text CAN normalization needs definitions and a finite tuple of decoded records` - `ValueError`：`A text CAN record does not match the signal source`

源码：[`src/chronaxis/sources/text_can_decode.py:1069`](../../../src/chronaxis/sources/text_can_decode.py#L1069)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-700"></a>
### 第700行匿名函数

```python
lambda member: _frame(block.message(int(chosen[member])))
```

|参数|含义|返回/异常|
|---|---|---|
|`member`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-717"></a>
### 第717行匿名函数

```python
lambda members: block.payloads(chosen[members])
```

|参数|含义|返回/异常|
|---|---|---|
|`members`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-710"></a>
### 第710行匿名函数

```python
lambda members: columns.data[members]
```

|参数|含义|返回/异常|
|---|---|---|
|`members`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-788"></a>
### 第788行匿名函数

```python
lambda item: item[0]
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-937"></a>
### 第937行匿名函数

```python
lambda members: block.data[part[members]]
```

|参数|含义|返回/异常|
|---|---|---|
|`members`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-938"></a>
### 第938行匿名函数

```python
lambda member: raw.run_frame(piece, member)
```

|参数|含义|返回/异常|
|---|---|---|
|`member`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-890"></a>
### 第890行匿名函数

```python
lambda members: frames.data[members]
```

|参数|含义|返回/异常|
|---|---|---|
|`members`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-891"></a>
### 第891行匿名函数

```python
lambda member: raw.run_frame(piece, member)
```

|参数|含义|返回/异常|
|---|---|---|
|`member`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
