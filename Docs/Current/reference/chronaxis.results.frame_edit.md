# `chronaxis.results.frame_edit`

按信号改写报文原始值（CAN-TOOLS-03，BL-19）：改写的配置检查、写入值换成原始码、编成掩码与字节、对一帧套用。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第六节，决定见Docs/Decisions/CAN-TOOLS-03.md第10至14项。

做什么:
    1. read_edits读配置里outputs.can_frames.edits的每一条改写：要改的信号（field，写法与信号的field相同，由planning.frame_signals查出位置）、
       写入的值（value写物理值或取值表文字，raw写原始码，二选一），以及只改哪些时间段（ranges，写法与转换配置的ranges相同）。
    2. encode_edit把一个信号的位版式与写入值编成FrameEdit：先把值换成原始码并检查，再按帧长（1至64字节）各编一份
       “掩码＋要写入的位”；读文件时不再查DBC。
    3. FrameEdit.apply对一帧的数据字节套用：只有这个信号所占的位变化，其余位（包括DBC没定义的位）保持原值；
       帧比信号所占的字节短时不改、不补长；多路复用不属于这个信号分支的帧、不满足位段only_if的帧不改；
       原值已经等于目标值时说明“命中但没有变化”。每种情形各有一个结果名，调用方据此计数。
值换成原始码的规则（决定第11项，方案六.3）:
    - value写数：物理值须恰好落在一个原始码上，按有理数计算（与results.frame_patch相同：系数、偏移、写入值都按十进制文字换成分数，
      不受0.1这类小数在二进制里不精确的影响）；不是整数码时报错并给出最近的两个值及其码。超出DBC最小、最大值时报错，
      提示确要写越界的码用raw。DBC写[0|0]（cantools读作没有范围）与位段都不查范围。
    - value写文字：须是取值表里的文字，换成它的码；文字不在表里时报错并列出表里的文字。取值表的码不再按DBC范围检查（码是DBC自己给的）。
    - IEEE浮点信号：按单精度或双精度写入（不要求“恰好”），FrameEdit.written给出实际写入的值。
    - raw：只检查位数放得下（有符号按补码范围，无符号不能为负）；可写整数，或文字'0x0FA0'、'0b101'、'-125'。
    - 多路选择信号本身不能改。
位置的换算: 全部借cantools（DBC信号即DBC里的定义，位段由sources.bit_fields造同类定义）：create_encode_decode_formats给出
    这个信号在某个帧长下的位格式，padding_mask取反就是它所占的位，encode_data给出放好位的值；多路复用的选择信号也用decode_data读，
    与分析解码同一口径（按换算后的值比多路复用编号）。帧按big-endian整数表示（与frame_patch相同），套用即
    “原值与掩码取反相与，再或上写入的位”。
    4. FrameEditSet把一组改写接进写出（C1）：每一批要写出的帧先按（通道、报文ID、帧类型）找出适用的改写，按列出的先后整批套用，
       只改落在各条ranges里的帧；同格式写出时在原ASC行、原BLF对象的副本里替换数据字节（ASC只换那几个数据字节的字符，大小写照原样；
       BLF只换对象里的数据字节），跨格式与CSV由帧字段生成时用改后的数据；逐帧路径在帧对象上改（apply_frame），两条路径结果相同。
       每条改写累计命中、改了、原值已相同、不属于这个分支、不满足only_if、帧太短、被后面的改写覆盖的帧数与首末改写的时间。
    5. check_overlaps：同一种帧上两条改写所占的位有交集、而不是同一个信号（位置不同）时，检查配置时报错；同一信号写了几条时后面的为准。
    6. 分析配置里的改写（C2）：每条写signal（signals里定义的信号名，它的定位就是要改的位置）或field，可写when: {rule: 名}或{window: 名}；
       when的起止在分析运行时取得（execution.record_exports），换成FrameEditSet的时间范围；不收ranges。
    7. 计数器与校验码的校正（C3）：FrameEditSet带ProtectionSet（results.frame_protection）时，apply_group先套用改写，
       再把各段的候选帧按写出先后排成一串交它校正（计数器按输出文件接续），最后放回各段；逐帧路径apply_frame同样先改写再校正。
现状（C3）: 转换配置与分析配置里的改写都已接上；打开fix_counter_checksum时按protection校正计数器与校验码，没打开时保持原值。
约束: 只读DBC定义，不读报文文件；不改不属于目标信号的任何一位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[MessageColumns](chronaxis.sources.dbc_columns.md#api-MessageColumns)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`FrameEdit`](#api-FrameEdit)|一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。|
|[`FrameEdit.apply`](#api-FrameEdit-apply)|对一帧的数据字节套用这条改写。|
|[`FrameEdit.code_text`](#api-FrameEdit-code_text)|写出原始码，整数码另附按位数补齐的十六进制（负数写补码）。|
|[`FrameEdit.text`](#api-FrameEdit-text)|写一句写进什么、放在哪些位（validate、explain与摘要用）。|
|[`FrameEdit.byte_patch`](#api-FrameEdit-byte_patch)|给出某个帧长下的掩码与写入的字节（整批套用时用）。|
|[`EditRequest`](#api-EditRequest)|配置里的一条改写，检查过写法、查出了信号位置并编好了码。|
|[`EditRequest.text`](#api-EditRequest-text)|写一句这条改写的说明（检查结果的摘要用）。|
|[`EditContext`](#api-EditContext)|分析配置里核对改写要用的计划内容（C2）。|
|[`read_edits`](#api-read_edits)|核对outputs.can_frames.edits，并把每条编成FrameEdit。|
|[`_signal_field`](#api-_signal_field)|分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。|
|[`_when`](#api-_when)|核对when：{rule: 名}或{window: 名}之一，名字要在计划里。|
|[`_same_frames`](#api-_same_frames)|两种帧目标会不会是同一种帧。|
|[`_exclusive`](#api-_exclusive)|两个信号会不会从不出现在同一帧里。|
|[`_exclusive.key`](#api-_exclusive-key)|选择信号的身份。|
|[`check_overlaps`](#api-check_overlaps)|检查不同信号的改写有没有占用同一帧的同一位（决定第13项）。|
|[`_where_text`](#api-_where_text)|报重叠时怎样写一个信号的位置。|
|[`encode_edit`](#api-encode_edit)|把一个信号的写入值换成原始码，按帧长编成掩码与写入的位。|
|[`_shown_name`](#api-_shown_name)|报错里怎样称呼这个信号。|
|[`_number_text`](#api-_number_text)|把DBC里写的数写成文字。|
|[`_physical_text`](#api-_physical_text)|把一个原始码换成物理值的文字，写法与cantools解码给出的值相同。|
|[`_code_range`](#api-_code_range)|信号的位数能放下的原始码范围。|
|[`_check_fits`](#api-_check_fits)|核对一个整数码放得进这个信号的位数。|
|[`_raw_code`](#api-_raw_code)|核对raw：只查位数放得下（决定第11项）。|
|[`_label_code`](#api-_label_code)|value写文字：换成取值表里它的码。|
|[`_value_code`](#api-_value_code)|value写数：检查范围，按有理数换成原始码，要求恰好是整数码。|
|[`_float_code`](#api-_float_code)|IEEE浮点信号：要写入的原始浮点数（按单精度或双精度舍入在编码时由cantools完成）。|
|[`_formats`](#api-_formats)|按帧长给出一个信号的cantools位格式。|
|[`_needed_bytes`](#api-_needed_bytes)|一个信号至少要帧有几个字节：按64字节帧的位格式找它占的最后一个字节。|
|[`_compile`](#api-_compile)|按帧长编出掩码与写入的位，并把写好的位解回来得到实际写入的物理值。|
|[`EditStats`](#api-EditStats)|一条改写在写出时的计数（摘要、转换记录与--json用）。|
|[`EditStats.__init__`](#api-EditStats-__init__)|建立全为0的计数。|
|[`EditStats.record`](#api-EditStats-record)|写成记录里的字典。|
|[`_Entry`](#api-_Entry)|FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。|
|[`_Entry.__init__`](#api-_Entry-__init__)|记下各项。|
|[`FrameEditSet`](#api-FrameEditSet)|一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。|
|[`FrameEditSet.__init__`](#api-FrameEditSet-__init__)|按改写建立各项。|
|[`FrameEditSet._applicable`](#api-FrameEditSet-_applicable)|一种帧适用的项。|
|[`FrameEditSet.protecting`](#api-FrameEditSet-protecting)|是否打开了计数器与校验码的校正。|
|[`FrameEditSet.apply_batch`](#api-FrameEditSet-apply_batch)|对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。|
|[`FrameEditSet.apply_group`](#api-FrameEditSet-apply_group)|对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。|
|[`FrameEditSet._protect`](#api-FrameEditSet-_protect)|把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。|
|[`FrameEditSet._candidates`](#api-FrameEditSet-_candidates)|挑出一批帧里改写或校正用得上的帧，并把它们的数据排成(帧数, 64)的矩阵。|
|[`FrameEditSet._rebuild`](#api-FrameEditSet-_rebuild)|按原来与改后的数据重建一批帧。|
|[`FrameEditSet.apply_frame`](#api-FrameEditSet-apply_frame)|逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。|
|[`FrameEditSet._apply_rows`](#api-FrameEditSet-_apply_rows)|对一组候选帧按种类分组、按列出的先后套用改写，累计计数。|
|[`FrameEditSet._selector`](#api-FrameEditSet-_selector)|一组帧上多路选择信号的值（换算后取整，与cantools比多路编号的口径相同）。|
|[`FrameEditSet.records`](#api-FrameEditSet-records)|各条改写的记录（转换记录与--json用）。|
|[`_target_words`](#api-_target_words)|一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。|
|[`_inside`](#api-_inside)|哪些帧落在改写的时间段里（起点包含、终点不含；几段之间取并）。|
|[`_patch_asc_line`](#api-_patch_asc_line)|在ASC行的字节里只替换变了的数据字节的两个十六进制字符，大小写照原行（原位修改buffer）。|
|[`_patch_blf_objects`](#api-_patch_blf_objects)|在BLF报文对象的字节里换数据字节（原位修改buffer），对象类型、标志、其余字节不动。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, field as dataclass_field
from fractions import Fraction
from math import floor, isfinite
from ..planning.checks import PlanValidationError, object_at
```

</details>

<a id="api-FrameEdit"></a>
## `FrameEdit`

一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。

不变量: patches有65项，下标是帧长（数据字节数）；帧长小于needed_bytes的项为None，其余为(掩码, 写入的位)两个整数，
以big-endian整数表示整帧（第0字节在最高位），写入的位都在掩码之内。

```python
class FrameEdit
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|信号的位版式（planning.frame_signals.SignalLayout）。|
|`code`|int &#124; float|是|无|写进帧里的原始码；IEEE浮点信号为写入的浮点数（换算前）。|
|`written`|int &#124; float|是|无|帧里实际的物理值，按cantools把写好的位解回来得到（浮点信号即单精度或双精度舍入后的值）。|
|`given`|int &#124; float &#124; str &#124; None|是|无|配置里value写的物理值或取值表文字；写raw时为None。|
|`needed_bytes`|int|是|无|帧至少要有几个字节才放得下这个信号。|
|`patches`|tuple|是|无|下标为帧长的65项：None（太短）或(掩码, 写入的位)。|
|`selectors`|tuple|否|dataclass_field(default=(), compare=False, repr=False)|多路复用各层：(选择信号的cantools定义, 至少几个字节, 按帧长的位格式元组, 允许的取值)。|

源码：[`src/chronaxis/results/frame_edit.py:60`](../../../src/chronaxis/results/frame_edit.py#L60)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEdit-apply"></a>
### `FrameEdit.apply`

对一帧的数据字节套用这条改写。

```python
FrameEdit.apply(data: bytes) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。这一帧的数据字节（0至64个）。|

#### 返回说明

(新的数据字节, 结果名)。结果名是CHANGED、UNCHANGED、TOO_SHORT、OTHER_BRANCH、NOT_ONLY_IF之一；除CHANGED外返回的就是原来的data对象。新数据与原数据等长，只有这个信号所占的位可能不同。

#### 异常说明

ValueError为数据多于64个字节（CAN帧不可能如此）。先后: 先看帧长够不够放这个信号，再看位段的only_if，最后看多路复用的分支；都通过才改。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:75`](../../../src/chronaxis/results/frame_edit.py#L75)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEdit-code_text"></a>
### `FrameEdit.code_text`

写出原始码，整数码另附按位数补齐的十六进制（负数写补码）。

```python
FrameEdit.code_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'code 4000 (0x0FA0)'、'code -125 (0xFF83)'；浮点信号为'float32 0.1'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:110`](../../../src/chronaxis/results/frame_edit.py#L110)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEdit-text"></a>
### `FrameEdit.text`

写一句写进什么、放在哪些位（validate、explain与摘要用）。

```python
FrameEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。True时在末尾写出所占的位；位段改写的说明里位置已在信号部分写过时传False（只写一遍）。|

#### 返回说明

英文，例如value写数时'set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned'；写取值表文字时'set to Charging = code 1 (0x1), byte 4 bits 0-3, unsigned'；写raw时'set to code 65535 (0xFFFF) = 6553.5 V, bytes 0-1, little_endian, unsigned'；浮点信号另写实际写入的值，例如'set to 0.1 = float32 0.1 (written as 0.10000000149011612), bytes 0-3, little_endian, float32'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:120`](../../../src/chronaxis/results/frame_edit.py#L120)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEdit-byte_patch"></a>
### `FrameEdit.byte_patch`

给出某个帧长下的掩码与写入的字节（整批套用时用）。

```python
FrameEdit.byte_patch(length: int) -> 'tuple | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`length`|int|是|无|位置或关键字。帧长（数据字节数，0至64）。|

#### 返回说明

(掩码, 写入的位)两个uint8数组，长length；帧太短时为None。

#### 异常说明

无。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:139`](../../../src/chronaxis/results/frame_edit.py#L139)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditRequest"></a>
## `EditRequest`

配置里的一条改写，检查过写法、查出了信号位置并编好了码。

value与raw恰有一个不是None；encoded与field.targets一一对应；ranges为空表示改整个文件。

```python
class EditRequest
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|这一条在配置里的位置，例如'$.outputs.can_frames.edits[0]'。|
|`field`|SignalField|是|无|要改的信号查到的结果（planning.frame_signals.SignalField）。|
|`value`|int &#124; float &#124; str &#124; None|是|无|写入的物理值或取值表文字；写raw时为None。|
|`raw`|int &#124; float &#124; str &#124; None|是|无|写入的原始码；写value时为None。|
|`ranges`|tuple|是|无|只改这些时间段里的帧：can_convert_ranges.RangeRequest元组；空元组表示不限。|
|`encoded`|tuple|否|()|FrameEdit元组，与field.targets一一对应（各通道的DBC可以不同，码也可能不同）。|
|`when`|tuple &#124; None|否|None|分析配置里的条件：('rule', 规则名)或('window', 窗口名)；None表示改整个文件。|

源码：[`src/chronaxis/results/frame_edit.py:154`](../../../src/chronaxis/results/frame_edit.py#L154)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditRequest-text"></a>
### `EditRequest.text`

写一句这条改写的说明（检查结果的摘要用）。

```python
EditRequest.text(number: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几条改写（从1起）。|

#### 返回说明

英文，例如'edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned'；几种帧的码不同时逐种写出。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:168`](../../../src/chronaxis/results/frame_edit.py#L168)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditContext"></a>
## `EditContext`

分析配置里核对改写要用的计划内容（C2）。

```python
class EditContext
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|导出报文的来源名；signal引用的信号须来自它。|
|`signals`|dict|是|无|信号名→SignalDefinition（signals里定义的信号）。|
|`rules`|tuple|是|无|规则名，按配置里的先后。|
|`windows`|tuple|是|无|窗口名，按配置里的先后。|

源码：[`src/chronaxis/results/frame_edit.py:188`](../../../src/chronaxis/results/frame_edit.py#L188)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-read_edits"></a>
## `read_edits`

核对outputs.can_frames.edits，并把每条编成FrameEdit。

```python
read_edits(value: object, where: str, dbcs: 'DbcChannels', context: 'EditContext | None'=None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里edits的值，应是至少一项的列表。|
|`where`|str|是|无|位置或关键字。edits在配置里的位置，例如'$.outputs.can_frames.edits'。|
|`dbcs`|DbcChannels|是|无|位置或关键字。来源里各通道的DBC；没写dbc_by_channel时为空（这时只能用位段）。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext) &#124; None|否|None|位置或关键字。分析配置时给出（可写signal与when，不收ranges）；转换配置为None（可写ranges，不收when）。|

### 返回说明

EditRequest元组，按列出的先后。

### 异常说明

PlanValidationError为edits不是非空列表、某条不是对象、有不认识的键、转换配置写了when或分析配置写了ranges、value与raw都写或都没写、field与signal都写或都没写、signal不是这个来源里定义的信号或写有conversion、when引用的规则或窗口不存在、field查不到（见planning.frame_signals.resolve_signal_field）、ranges写法不对，写入值换不成原始码（见encode_edit），或不同信号的位重叠（见check_overlaps）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:197`](../../../src/chronaxis/results/frame_edit.py#L197)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_signal_field"></a>
## `_signal_field`

分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。

```python
_signal_field(name: object, context: EditContext, dbcs: 'DbcChannels', where: str) -> 'SignalField'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|object|是|无|位置或关键字。配置里signal的值；context (EditContext): 计划内容；dbcs (DbcChannels): 来源的DBC；where (str): signal的位置。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext)|是|无|位置或关键字。context (EditContext): 计划内容|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 来源的DBC|
|`where`|str|是|无|位置或关键字。where (str): signal的位置。|

### 返回说明

SignalField。

### 异常说明

PlanValidationError为不是signals里定义的名字、不是导出来源的CAN信号，或信号写有conversion（物理值换算与定位不同）。做法: value按定位本身的换算（DBC或位段的系数、偏移）解释，不经过信号上的conversion，所以写了conversion的信号不能直接引用。

返回类型：SignalField。

源码：[`src/chronaxis/results/frame_edit.py:268`](../../../src/chronaxis/results/frame_edit.py#L268)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_when"></a>
## `_when`

核对when：{rule: 名}或{window: 名}之一，名字要在计划里。

```python
_when(value: object, context: EditContext, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里when的值；context (EditContext): 计划内容；where (str): when的位置。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext)|是|无|位置或关键字。context (EditContext): 计划内容|
|`where`|str|是|无|位置或关键字。where (str): when的位置。|

### 返回说明

('rule', 名)或('window', 名)。

### 异常说明

PlanValidationError为写法不对或规则、窗口不存在（列出可选的名字）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:296`](../../../src/chronaxis/results/frame_edit.py#L296)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_same_frames"></a>
## `_same_frames`

两种帧目标会不会是同一种帧。

```python
_same_frames(first: 'FrameTarget', second: 'FrameTarget') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|FrameTarget|是|无|位置或关键字。一条改写的目标；second (FrameTarget): 另一条的目标。|
|`second`|FrameTarget|是|无|位置或关键字。second (FrameTarget): 另一条的目标。|

### 返回说明

通道、报文ID相同，帧类型（扩展帧、CAN FD）没有互相排斥时为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit.py:314`](../../../src/chronaxis/results/frame_edit.py#L314)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_exclusive"></a>
## `_exclusive`

两个信号会不会从不出现在同一帧里。

```python
_exclusive(first: 'SignalLayout', second: 'SignalLayout') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|SignalLayout|是|无|位置或关键字。一个信号的位版式；second (SignalLayout): 另一个信号的位版式。|
|`second`|SignalLayout|是|无|位置或关键字。second (SignalLayout): 另一个信号的位版式。|

### 返回说明

同一个多路选择信号上要求的取值没有交集，或位段的only_if对同一个字节要求不同的值时为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit.py:322`](../../../src/chronaxis/results/frame_edit.py#L322)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_exclusive-key"></a>
### `_exclusive.key`

选择信号的身份。

```python
_exclusive.key(layout: 'SignalLayout') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。选择信号的位版式。|

#### 返回说明

(名字, 起始位, 位数, 字节序)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:328`](../../../src/chronaxis/results/frame_edit.py#L328)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-check_overlaps"></a>
## `check_overlaps`

检查不同信号的改写有没有占用同一帧的同一位（决定第13项）。

```python
check_overlaps(requests: list) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|list|是|无|位置或关键字。EditRequest列表，按列出的先后。|

### 返回说明

None。

### 异常说明

PlanValidationError（报在后一条的field）为两条改写能作用于同一种帧、所占的位有交集、而位置又不完全相同。位置完全相同的算同一个信号，按列出的先后后面的为准（写出时计数）；多路复用不同分支、only_if互斥的不算重叠。做法: 比较两条改写在64字节帧长下的掩码（各帧长下信号的位置相同，64字节时都放得下）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:338`](../../../src/chronaxis/results/frame_edit.py#L338)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_where_text"></a>
## `_where_text`

报重叠时怎样写一个信号的位置。

```python
_where_text(layout: 'SignalLayout') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

例如'PackVoltage, bytes 0-1, little_endian, unsigned'、'bits at byte 0, unsigned'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:361`](../../../src/chronaxis/results/frame_edit.py#L361)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-encode_edit"></a>
## `encode_edit`

把一个信号的写入值换成原始码，按帧长编成掩码与写入的位。

```python
encode_edit(layout: 'SignalLayout', *, value: 'int | float | str | None'=None, raw: 'int | float | str | None'=None, where: str='$', message: 'str | None'=None) -> FrameEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。信号的位版式（planning.frame_signals查出的）。|
|`value`|int &#124; float &#124; str &#124; None|否|None|仅关键字。写入的物理值，或取值表里的文字；与raw恰写一个。|
|`raw`|int &#124; float &#124; str &#124; None|否|None|仅关键字。写入的原始码：整数或整数文字（十进制、0x、0b）；IEEE浮点信号写浮点数。与value恰写一个。|
|`where`|str|否|'$'|仅关键字。这一条改写在配置里的位置，报错写在它的value、raw或field.signal下面。|
|`message`|str &#124; None|否|None|仅关键字。信号所在的DBC报文名，只用于报错的说明；位段为None。|

### 返回说明

FrameEdit。

### 异常说明

PlanValidationError为多路选择信号、value与raw不是恰写一个或类型不对、物理值不在DBC范围内、物理值不是能表示的值（给出最近的两个值及其码）、文字不在取值表里（列出表里的文字）、原始码放不下（给出码的范围）、浮点值超出浮点数能表示的范围。

返回类型：[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)。

源码：[`src/chronaxis/results/frame_edit.py:367`](../../../src/chronaxis/results/frame_edit.py#L367)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_shown_name"></a>
## `_shown_name`

报错里怎样称呼这个信号。

```python
_shown_name(layout: 'SignalLayout') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

DBC信号为信号名；位段为'the bits (...)'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:400`](../../../src/chronaxis/results/frame_edit.py#L400)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_number_text"></a>
## `_number_text`

把DBC里写的数写成文字。

```python
_number_text(value: 'int | float') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。数。|

### 返回说明

整数写十进制，小数写最短往返写法。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:406`](../../../src/chronaxis/results/frame_edit.py#L406)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_physical_text"></a>
## `_physical_text`

把一个原始码换成物理值的文字，写法与cantools解码给出的值相同。

```python
_physical_text(layout: 'SignalLayout', code: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int): 原始码。|
|`code`|int|是|无|位置或关键字。code (int): 原始码。|

### 返回说明

系数、偏移都是整数时写整数（如'6'），否则写小数（如'400.0'、'400.1'）。

### 异常说明

无。做法: 按有理数算出物理值，再换成浮点数写最短往返写法，与cantools“原始码×系数＋偏移”的浮点结果一致。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:411`](../../../src/chronaxis/results/frame_edit.py#L411)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_code_range"></a>
## `_code_range`

信号的位数能放下的原始码范围。

```python
_code_range(layout: 'SignalLayout') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

(最小码, 最大码)：有符号按补码，无符号从0起。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:424`](../../../src/chronaxis/results/frame_edit.py#L424)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_check_fits"></a>
## `_check_fits`

核对一个整数码放得进这个信号的位数。

```python
_check_fits(layout: 'SignalLayout', code: int, name: str, where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int): 原始码；name (str): 报错里的信号称呼；where (str): 报错位置。|
|`code`|int|是|无|位置或关键字。code (int): 原始码|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为无符号信号写了负的码，或码超出位数能放下的范围（写出范围）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:432`](../../../src/chronaxis/results/frame_edit.py#L432)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_raw_code"></a>
## `_raw_code`

核对raw：只查位数放得下（决定第11项）。

```python
_raw_code(layout: 'SignalLayout', raw: object, name: str, where: str) -> 'int | float'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；raw (object): 配置里raw的值；name (str): 报错里的信号称呼；where (str): raw的位置。|
|`raw`|object|是|无|位置或关键字。raw (object): 配置里raw的值；where (str): raw的位置。|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): raw的位置。|

### 返回说明

整数码；IEEE浮点信号为浮点数。

### 异常说明

PlanValidationError为类型不对、不是整数、放不下，或浮点信号的值超出浮点数能表示的范围。

返回类型：int &#124; float。

源码：[`src/chronaxis/results/frame_edit.py:447`](../../../src/chronaxis/results/frame_edit.py#L447)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_label_code"></a>
## `_label_code`

value写文字：换成取值表里它的码。

```python
_label_code(layout: 'SignalLayout', text: str, name: str, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；text (str): 配置里写的文字；name (str): 报错里的信号称呼；where (str): value的位置。|
|`text`|str|是|无|位置或关键字。text (str): 配置里写的文字|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): value的位置。|

### 返回说明

整数码；IEEE浮点信号为浮点数。

### 异常说明

PlanValidationError为信号没有取值表、文字不在表里（列出表里的文字）、表里几个码用同一段文字，或码放不下。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:468`](../../../src/chronaxis/results/frame_edit.py#L468)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_value_code"></a>
## `_value_code`

value写数：检查范围，按有理数换成原始码，要求恰好是整数码。

```python
_value_code(layout: 'SignalLayout', value: object, name: str, where: str) -> 'int | float'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；value (object): 配置里value的值；name (str): 报错里的信号称呼；where (str): value的位置。|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值；where (str): value的位置。|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): value的位置。|

### 返回说明

整数码；IEEE浮点信号为浮点数（换算后写入的值）。

### 异常说明

PlanValidationError为不是有限的数、超出DBC范围、不是能表示的值、码放不下。

返回类型：int &#124; float。

源码：[`src/chronaxis/results/frame_edit.py:492`](../../../src/chronaxis/results/frame_edit.py#L492)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_float_code"></a>
## `_float_code`

IEEE浮点信号：要写入的原始浮点数（按单精度或双精度舍入在编码时由cantools完成）。

```python
_float_code(layout: 'SignalLayout', exact: Fraction, name: str, where: str) -> float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式（is_float为True）；exact (Fraction): 换算后要写入的值；name (str): 报错里的信号称呼；|
|`exact`|Fraction|是|无|位置或关键字。exact (Fraction): 换算后要写入的值|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。报错位置。|

### 返回说明

float。

### 异常说明

PlanValidationError为超出这种浮点数能表示的范围。

返回类型：float。

源码：[`src/chronaxis/results/frame_edit.py:525`](../../../src/chronaxis/results/frame_edit.py#L525)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_formats"></a>
## `_formats`

按帧长给出一个信号的cantools位格式。

```python
_formats(signal: 'cantools.database.can.Signal', first: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。cantools信号定义；first (int): 最短的帧长（字节）。|
|`first`|int|是|无|位置或关键字。first (int): 最短的帧长（字节）。|

### 返回说明

65项元组，下标是帧长；短于first的项为None。

### 异常说明

cantools构造错误原样传出。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:542`](../../../src/chronaxis/results/frame_edit.py#L542)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_needed_bytes"></a>
## `_needed_bytes`

一个信号至少要帧有几个字节：按64字节帧的位格式找它占的最后一个字节。

```python
_needed_bytes(signal: 'cantools.database.can.Signal') -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。cantools信号定义。|

### 返回说明

1至64。

### 异常说明

cantools构造错误原样传出。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit.py:552`](../../../src/chronaxis/results/frame_edit.py#L552)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_compile"></a>
## `_compile`

按帧长编出掩码与写入的位，并把写好的位解回来得到实际写入的物理值。

```python
_compile(layout: 'SignalLayout', code: 'int | float', given: 'int | float | str | None', where: str) -> FrameEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int &#124; float): 原始码；given (int &#124; float &#124; str &#124; None): 配置里value写的值，写raw时为None；|
|`code`|int &#124; float|是|无|位置或关键字。code (int &#124; float): 原始码|
|`given`|int &#124; float &#124; str &#124; None|是|无|位置或关键字。given (int &#124; float &#124; str &#124; None): 配置里value写的值，写raw时为None|
|`where`|str|是|无|位置或关键字。报错位置。|

### 返回说明

FrameEdit。

### 异常说明

PlanValidationError为cantools编不了这个码（不应发生：码已核对过）。做法: 每个帧长各算一次位格式；掩码是“不是空位”的位（padding_mask取反），写入的位是encode_data的结果与掩码相与。

返回类型：[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)。

源码：[`src/chronaxis/results/frame_edit.py:562`](../../../src/chronaxis/results/frame_edit.py#L562)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditStats"></a>
## `EditStats`

一条改写在写出时的计数（摘要、转换记录与--json用）。

不变量: hit＝changed＋unchanged＋other_branch＋not_only_if＋too_short；overridden是changed＋unchanged里又被后面的改写
（同一信号）命中的帧数。first_ns、last_ns是第一帧、最后一帧实际改了的写出时刻。

```python
EditStats() -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('hit', 'changed', 'unchanged', 'other_branch', 'not_only_if', 'too_short', 'overridden', 'first_ns', 'last_ns')|最后一帧实际改了的写出时刻；一帧都没改时为None。|

源码：[`src/chronaxis/results/frame_edit.py:593`](../../../src/chronaxis/results/frame_edit.py#L593)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditStats-__init__"></a>
### `EditStats.__init__`

建立全为0的计数。

```python
EditStats.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:610`](../../../src/chronaxis/results/frame_edit.py#L610)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-EditStats-record"></a>
### `EditStats.record`

写成记录里的字典。

```python
EditStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict（各计数与first_ns、last_ns）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit.py:615`](../../../src/chronaxis/results/frame_edit.py#L615)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Entry"></a>
## `_Entry`

FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。

```python
_Entry(number: int, target: 'FrameTarget', edit: FrameEdit, intervals: tuple) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('number', 'target', 'edit', 'intervals', 'signal')|信号的身份（64字节帧长下的掩码）：位置相同的算同一个信号，后面的覆盖前面的。|

源码：[`src/chronaxis/results/frame_edit.py:620`](../../../src/chronaxis/results/frame_edit.py#L620)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Entry-__init__"></a>
### `_Entry.__init__`

记下各项。

```python
_Entry.__init__(number: int, target: 'FrameTarget', edit: FrameEdit, intervals: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几条改写；target (FrameTarget): 帧目标；edit (FrameEdit): 编码；|
|`target`|FrameTarget|是|无|位置或关键字。target (FrameTarget): 帧目标|
|`edit`|[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)|是|无|位置或关键字。edit (FrameEdit): 编码|
|`intervals`|tuple|是|无|位置或关键字。分析时间范围。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:629`](../../../src/chronaxis/results/frame_edit.py#L629)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet"></a>
## `FrameEditSet`

一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。

状态: stats与requests一一对应，随写出累加；_kinds缓存每种帧（通道、报文ID、扩展帧、CAN FD）适用的项。

```python
FrameEditSet(requests: tuple, intervals: 'tuple | None'=None, protection: 'ProtectionSet | None'=None) -> None
```


源码：[`src/chronaxis/results/frame_edit.py:636`](../../../src/chronaxis/results/frame_edit.py#L636)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-__init__"></a>
### `FrameEditSet.__init__`

按改写建立各项。

```python
FrameEditSet.__init__(requests: tuple, intervals: 'tuple | None'=None, protection: 'ProtectionSet | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|tuple|是|无|位置或关键字。EditRequest元组（已核对、已编码，按列出的先后）；|
|`intervals`|tuple &#124; None|否|None|位置或关键字。与requests一一对应，每条改写的分析时间范围((起点或None, 终点或None), ...)，空元组表示不限； None表示每条都不限（这时各条不能写ranges，由调用方保证）；|
|`protection`|ProtectionSet &#124; None|否|None|位置或关键字。打开计数器与校验码校正时的各报文（results.frame_protection，C3）；None表示不校正。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:642`](../../../src/chronaxis/results/frame_edit.py#L642)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_applicable"></a>
### `FrameEditSet._applicable`

一种帧适用的项。

```python
FrameEditSet._applicable(channel: int, frame_id: int, extended: bool, fd: bool) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。通道；frame_id (int): 报文ID；extended (bool): 扩展帧；fd (bool): CAN FD帧。|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID|
|`extended`|bool|是|无|位置或关键字。extended (bool): 扩展帧|
|`fd`|bool|是|无|位置或关键字。fd (bool): CAN FD帧。|

#### 返回说明

_Entry列表，按列出的先后。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:665`](../../../src/chronaxis/results/frame_edit.py#L665)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-protecting"></a>
### `FrameEditSet.protecting`

是否打开了计数器与校验码的校正。

```python
FrameEditSet.protecting: bool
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

源码：[`src/chronaxis/results/frame_edit.py:675`](../../../src/chronaxis/results/frame_edit.py#L675)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-apply_batch"></a>
### `FrameEditSet.apply_batch`

对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。

```python
FrameEditSet.apply_batch(batch: 'FrameBatch', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', layout: 'str | None') -> 'FrameBatch'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。一批帧（须带帧字段columns；同格式写出时还带原行或原对象的字节）；|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。各帧的分析时间（int64纳秒），用来判断落没落在改写的时间范围里；|
|`output_ns`|np.ndarray|是|无|位置或关键字。各帧的写出时刻（int64纳秒），记首末改写的时间；|
|`layout`|str &#124; None|是|无|位置或关键字。'asc'表示照抄原ASC行写出、'blf'表示照抄原BLF对象写出（这时也在原字节的副本里改）， None表示由帧字段生成（跨格式、CSV）。|

#### 返回说明

新的FrameBatch（没有帧被改时就是原batch）：帧字段换成改后的数据；同格式时字节缓冲换成改过的副本，其余不变。

#### 异常说明

DirectExportUnsupported为没有帧字段，或同格式写出时在原行、原对象里找不到这些数据字节。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/frame_edit.py:679`](../../../src/chronaxis/results/frame_edit.py#L679)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-apply_group"></a>
### `FrameEditSet.apply_group`

对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。

```python
FrameEditSet.apply_group(batches: list, analysis_ns: list, output_ns: list, layouts: list, order: 'np.ndarray | None'=None, files: 'np.ndarray | None'=None, state: 'dict | None'=None) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batches`|list|是|无|位置或关键字。FrameBatch列表（各段，与写出时的先后一一对应）；|
|`analysis_ns`|list|是|无|位置或关键字。与batches一一对应的分析时间（int64纳秒数组）；|
|`output_ns`|list|是|无|位置或关键字。与batches一一对应的写出时刻（int64纳秒数组）；|
|`layouts`|list|是|无|位置或关键字。与batches一一对应的'asc'、'blf'或None（见apply_batch）；|
|`order`|np.ndarray &#124; None|否|None|位置或关键字。各段首尾相接后的写出先后（几个源文件的帧交错时由调用方给出）；None表示首尾相接就是先后；|
|`files`|np.ndarray &#124; None|否|None|位置或关键字。首尾相接后每帧所属的输出文件编号（int64；分开写出、切成几份时各文件不同）；None表示都写进同一个文件；|
|`state`|dict &#124; None|否|None|位置或关键字。这份导出的计数器接续状态（results.frame_protection.ProtectionSet.apply），调用方随导出保存、跨批传入； 打开校正时必须给出。|

#### 返回说明

新的FrameBatch列表，与batches一一对应（某段没有帧被改时就是原来那一段）。

#### 异常说明

DirectExportUnsupported见apply_batch；ValueError为打开校正却没给state。先后: 每一段先套用改写（_apply_rows，与不校正时相同）；校正时把各段的候选帧按写出先后排成一串，交ProtectionSet.apply，再放回各段；最后按原来与改后的数据重建各段（同格式时只换变了的数据字节）。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:693`](../../../src/chronaxis/results/frame_edit.py#L693)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_protect"></a>
### `FrameEditSet._protect`

把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。

```python
FrameEditSet._protect(batches: list, parts: list, order: 'np.ndarray | None', files: 'np.ndarray | None', state: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batches`|list|是|无|位置或关键字。各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，已套用改写；None为这一段没有候选帧）；|
|`parts`|list|是|无|位置或关键字。parts (list): 各段的候选帧（_candidates的结果，已套用改写|
|`order`|np.ndarray &#124; None|是|无|位置或关键字。各段首尾相接后的写出先后，None表示首尾相接就是先后；|
|`files`|np.ndarray &#124; None|是|无|位置或关键字。首尾相接后每帧所属的输出文件编号，None表示都写进同一个文件；|
|`state`|dict|是|无|位置或关键字。这份导出的计数器接续状态，在ProtectionSet.apply里更新。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:724`](../../../src/chronaxis/results/frame_edit.py#L724)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_candidates"></a>
### `FrameEditSet._candidates`

挑出一批帧里改写或校正用得上的帧，并把它们的数据排成(帧数, 64)的矩阵。

```python
FrameEditSet._candidates(batch: 'FrameBatch') -> 'dict | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。一批帧。|

#### 返回说明

None为没有帧可能被改；否则为dict：rows（候选帧在这一批里的行号）、channel、frame_id、extended、fd、lengths（各候选帧的数据字节数）、original（原数据(N, 64)，uint8）。

#### 异常说明

DirectExportUnsupported为没有帧字段。

返回类型：dict &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:762`](../../../src/chronaxis/results/frame_edit.py#L762)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_rebuild"></a>
### `FrameEditSet._rebuild`

按原来与改后的数据重建一批帧。

```python
FrameEditSet._rebuild(batch: 'FrameBatch', part: dict, layout: 'str | None') -> 'FrameBatch'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。原来的一批帧；part (dict): 这一批的候选帧（_candidates的结果，final为改后的数据）；|
|`part`|dict|是|无|位置或关键字。part (dict): 这一批的候选帧（_candidates的结果，final为改后的数据）|
|`layout`|str &#124; None|是|无|位置或关键字。见apply_batch。|

#### 返回说明

新的FrameBatch；没有帧的数据变了时就是原batch。

#### 异常说明

DirectExportUnsupported为同格式写出时在原行、原对象里找不到这些数据字节。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/frame_edit.py:806`](../../../src/chronaxis/results/frame_edit.py#L806)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-apply_frame"></a>
### `FrameEditSet.apply_frame`

逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。

```python
FrameEditSet.apply_frame(frame: 'LegacyRawFrame', channel: int, analysis_ns: int, output_ns: int, state: 'dict | None'=None, file: int=0) -> 'LegacyRawFrame'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。原帧；channel (int): 写出时的通道（从1起，改号以后）；analysis_ns (int): 分析时间；|
|`channel`|int|是|无|位置或关键字。channel (int): 写出时的通道（从1起，改号以后）|
|`analysis_ns`|int|是|无|位置或关键字。analysis_ns (int): 分析时间|
|`output_ns`|int|是|无|位置或关键字。写出时刻；state (dict &#124; None): 这份导出的计数器接续状态（打开校正时必须给出，见apply_group）；|
|`state`|dict &#124; None|否|None|位置或关键字。state (dict &#124; None): 这份导出的计数器接续状态（打开校正时必须给出，见apply_group）|
|`file`|int|否|0|位置或关键字。这一帧所属的输出文件编号（逐帧导出一次只写一个文件，省略为0）。|

#### 返回说明

改后的原帧（数据换了的新对象）；没有改写适用或数据没变时就是原对象。

#### 异常说明

ValueError为打开校正却没给state。

返回类型：LegacyRawFrame。

源码：[`src/chronaxis/results/frame_edit.py:849`](../../../src/chronaxis/results/frame_edit.py#L849)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_apply_rows"></a>
### `FrameEditSet._apply_rows`

对一组候选帧按种类分组、按列出的先后套用改写，累计计数。

```python
FrameEditSet._apply_rows(channel: 'np.ndarray', frame_id: 'np.ndarray', extended: 'np.ndarray', fd: 'np.ndarray', payloads: 'np.ndarray', lengths: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|np.ndarray|是|无|位置或关键字。通道；frame_id (np.ndarray): 报文ID；extended (np.ndarray): 扩展帧标志；fd (np.ndarray): CAN FD标志；|
|`frame_id`|np.ndarray|是|无|位置或关键字。frame_id (np.ndarray): 报文ID|
|`extended`|np.ndarray|是|无|位置或关键字。extended (np.ndarray): 扩展帧标志|
|`fd`|np.ndarray|是|无|位置或关键字。fd (np.ndarray): CAN FD标志|
|`payloads`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，帧长以外为原样或0（不会被改）；lengths (np.ndarray): 各帧的数据字节数；|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各帧的数据字节数|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。分析时间；output_ns (np.ndarray): 写出时刻。|
|`output_ns`|np.ndarray|是|无|位置或关键字。output_ns (np.ndarray): 写出时刻。|

#### 返回说明

改后的数据字节(N, 64)（新数组）。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:880`](../../../src/chronaxis/results/frame_edit.py#L880)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-_selector"></a>
### `FrameEditSet._selector`

一组帧上多路选择信号的值（换算后取整，与cantools比多路编号的口径相同）。

```python
FrameEditSet._selector(signal: 'cantools.database.can.Signal', block: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。选择信号；block (np.ndarray): 数据字节(N, 64)。|
|`block`|np.ndarray|是|无|位置或关键字。block (np.ndarray): 数据字节(N, 64)。|

#### 返回说明

int64数组（帧长不够的帧上是无意义的值，调用方已按帧长去掉）。

#### 异常说明

cantools逐帧取值的错误原样传出。做法: 由选择信号单独造一条64字节的报文定义，借整批取值（sources.dbc_columns.MessageColumns.codes）取原始码；取不了时逐帧交cantools。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:949`](../../../src/chronaxis/results/frame_edit.py#L949)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameEditSet-records"></a>
### `FrameEditSet.records`

各条改写的记录（转换记录与--json用）。

```python
FrameEditSet.records() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[{'edit': 第几条（从1起）, 'where': 配置位置, 'text': 说明, 'frames': EditStats.record()}, ...]；打开校正而这条改写的报文没写在protection里时另有'not_corrected'（这些报文的说明列表）。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:971`](../../../src/chronaxis/results/frame_edit.py#L971)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_target_words"></a>
## `_target_words`

一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。

```python
_target_words(target: 'FrameTarget') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|FrameTarget|是|无|位置或关键字。帧目标。|

### 返回说明

英文，例如'VCU1 (0x2AE) on channel 1'、'frames 0x7E8 on channel 1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:990`](../../../src/chronaxis/results/frame_edit.py#L990)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_inside"></a>
## `_inside`

哪些帧落在改写的时间段里（起点包含、终点不含；几段之间取并）。

```python
_inside(times: 'np.ndarray', intervals: tuple) -> 'np.ndarray'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。分析时间；intervals (tuple): ((起点或None, 终点或None), ...)，空元组表示不限。|
|`intervals`|tuple|是|无|位置或关键字。intervals (tuple): ((起点或None, 终点或None), ...)，空元组表示不限。|

### 返回说明

bool数组。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1000`](../../../src/chronaxis/results/frame_edit.py#L1000)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_patch_asc_line"></a>
## `_patch_asc_line`

在ASC行的字节里只替换变了的数据字节的两个十六进制字符，大小写照原行（原位修改buffer）。

```python
_patch_asc_line(buffer: 'np.ndarray', start: int, length: int, fd: bool, old: bytes, new: bytes) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。可写的uint8字节缓冲；start (int): 这一行在buffer里的起点；length (int): 这一行的字节数；|
|`start`|int|是|无|位置或关键字。start (int): 这一行在buffer里的起点|
|`length`|int|是|无|位置或关键字。length (int): 这一行的字节数|
|`fd`|bool|是|无|位置或关键字。是不是CAN FD行；old (bytes): 原来的数据字节；new (bytes): 改后的数据字节（与old等长）。|
|`old`|bytes|是|无|位置或关键字。old (bytes): 原来的数据字节；new (bytes): 改后的数据字节（与old等长）。|
|`new`|bytes|是|无|位置或关键字。new (bytes): 改后的数据字节（与old等长）。|

### 返回说明

None。

### 异常说明

DirectExportUnsupported为在行里找不到这些数据字节（行的写法与预期不同）。数据字节的位置: 经典帧行是“时间 通道 ID 方向 d DLC 数据…”，数据从第7个字段起；CAN FD行是“时间 CANFD 通道 方向 ID [名字] BRS ESI DLC 数据长度 数据…”，数据接在数据长度之后。找到后核对这些字段就是原来的数据，才替换。大小写: 行里数据字节含小写字母时写小写，含大写字母时写大写；数据里没有字母时照ID的大小写，ID也没有字母时写大写（ASC的常见写法）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1024`](../../../src/chronaxis/results/frame_edit.py#L1024)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_patch_blf_objects"></a>
## `_patch_blf_objects`

在BLF报文对象的字节里换数据字节（原位修改buffer），对象类型、标志、其余字节不动。

```python
_patch_blf_objects(buffer: 'np.ndarray', start: 'np.ndarray', lengths: 'np.ndarray', data: 'np.ndarray') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。可写的uint8字节缓冲；start (np.ndarray): 各对象在buffer里的起点（int64）；|
|`start`|np.ndarray|是|无|位置或关键字。start (np.ndarray): 各对象在buffer里的起点（int64）|
|`lengths`|np.ndarray|是|无|位置或关键字。各帧的数据字节数；data (np.ndarray): 改后的数据字节(N, 64)。|
|`data`|np.ndarray|是|无|位置或关键字。data (np.ndarray): 改后的数据字节(N, 64)。|

### 返回说明

None。

### 异常说明

DirectExportUnsupported为对象类型或对象头版本不认识。数据的位置: 对象头之后，经典帧对象（类型1、86）第8字节起，CAN FD对象类型100第20字节起、类型101第40字节起；只写帧长以内的字节。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1070`](../../../src/chronaxis/results/frame_edit.py#L1070)（行号对应 Chronaxis 0.6.0 源码）。

## 内部匿名回调


<a id="lambda-1037"></a>
### 第1037行匿名函数

```python
lambda index: line[tokens[index][0]:tokens[index][1]]
```

|参数|含义|返回/异常|
|---|---|---|
|`index`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
