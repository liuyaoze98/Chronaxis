# `chronaxis.sources.file_merge_auto`

运行开始时定下连续分卷的实际接法（file_merge），并为ASC相对时间分卷补上逐文件偏移。

2026-12-15 | [school] liuyaoze（VOLUME-JOIN-01）：用户定file_merge的取值为strict_validation、merge_by_time、move_to_follow，
删去auto，不写时默认merge_by_time。原auto（FIX-RIGID-01/B，2026-12-10）的“按文件头判断交叠”保留为merge_by_time的内部优化。
取值在配置读入时换成读取声明里的内部值（见FILE_MERGE_SPEC_VALUES），在这里、正式读取之前换成执行用的接法：
- strict_validation（内部concatenate）：按给出的先后一个接一个读，时间不改，后一个文件开头比前一个结尾早就报错。
- merge_by_time（内部time_order；没写时内部为unset）：所有文件的报文按时间先后排，时间不改。显式写的与原time_order
  完全相同。没写时：纯BLF只读每个文件开头72字节的文件头判断交叠，都不交叠时结果与按先后接续完全相同，执行时改走按先后
  接续（更省内存，与原auto相同）。两种都只多写警告：交叠超过1秒（纯BLF按文件头，纯ASC读开头与结尾取首末帧，读不了就不
  判断）、显式写了而有ASC文件没有日期或BLF与ASC混用。没写file_merge而做不到按时间排时报错，提示写strict_validation或
  move_to_follow：一个分析里多个来源、批量任务、decode_scope: all（用户确认）。没写而时间不能相互比较时（有ASC文件没有
  日期、BLF与ASC混用）与原auto相同按给出的先后读，并写英文说明（手册写明这两种不写file_merge也能读）。
- move_to_follow：后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒（sources.file_follow），之后按先后接续。
  平移后各文件不再交叠，按时间排与按先后接续顺序完全相同：纯BLF且能按时间排时执行用time_order（只处理目标报文，十个
  真实文件43秒；通用读取器按先后接续要为每一帧建完整记录，235秒），其余执行用concatenate。输入已平移，用户的选择另记在
  来源声明的file_merge_choice里（显示用）。
ASC相对时间多文件（用户没有写逐文件offset/start时）读每个文件开头到第一条计时行，用与正式读取相同的日期参照规则：
各卷首条报文更贴近自己的日期时（各卷重新计时），按“本卷日期−首卷日期”补逐文件偏移，等于用户按报错建议手写offset；
更贴近首卷日期时（时间接着测量开始计），不补偏移，避免平移两次。该步骤不论file_merge取何值都执行。
只读文件开头（move_to_follow与ASC交叠检查另读文件结尾），不做整文件扫描；读取失败时由正式读取报告原错误。
新写的说明、警告与报错用英文（用户2026-12-15要求）；ASC对齐说明在EN-OUTPUT-01中改为英文。本模块不改RefProjects和旧读取链。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCRead](chronaxis.sources.asc.md#api-ASCRead)、[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`MergeDecision`](#api-MergeDecision)|一个来源的实际衔接结果。|
|[`_systemtime_ns`](#api-_systemtime_ns)|把BLF文件头的SYSTEMTIME换成不带时区的当地时间纳秒。|
|[`blf_header_span`](#api-blf_header_span)|读BLF文件头的开始、结束时刻。|
|[`_blf_shift`](#api-_blf_shift)|BLF文件头时刻到分析时间的平移。|
|[`asc_head`](#api-asc_head)|读ASC开头到第一条计时行，取正式读取所用的日期参照与该行时刻。|
|[`_seconds`](#api-_seconds)|纳秒写成秒文字。|
|[`align_asc_inputs`](#api-align_asc_inputs)|ASC相对时间多文件按首个文件日期对齐（各卷重新计时时补逐文件偏移）。|
|[`spec_file_merge`](#api-spec_file_merge)|把用户写的取值换成读取声明里的内部值。|
|[`file_merge_choice`](#api-file_merge_choice)|给出一个来源显示给用户的file_merge取值。|
|[`unset_message`](#api-unset_message)|没写file_merge、又不能按时间排时的报错文字（静态检查与运行开始共用）。|
|[`_unset_error`](#api-_unset_error)|没写file_merge、又不能按时间排时的报错。|
|[`overlap_warning`](#api-overlap_warning)|相邻文件交叠超过1秒时的警告文字。|
|[`_overlap_warnings`](#api-_overlap_warnings)|相邻文件交叠超过1秒时的警告。|
|[`_asc_spans`](#api-_asc_spans)|读各ASC文件首末帧的分析时间（只读开头与结尾，整批读不认的写法不读）。|
|[`_mdf_spans`](#api-_mdf_spans)|纯MF4时看各文件有没有日期、首末帧的分析时间。|
|[`_unfinished_notes`](#api-_unfinished_notes)|没有正常结束的MF4文件各写一条说明，不管结果有没有受影响。|
|[`_merge_warnings`](#api-_merge_warnings)|按时间排时值得核对的情况（照样执行，只写警告）。|
|[`_mixed_names`](#api-_mixed_names)|混放的几种格式的名字，用在说明里。|
|[`_blf_spans`](#api-_blf_spans)|纯BLF时读各文件头的起止时刻并换成分析时间。|
|[`decide_file_merge`](#api-decide_file_merge)|为一个来源定下执行用的接法（必要时先对齐ASC相对时间）。|
|[`time_order_block`](#api-time_order_block)|说明当前计划为什么不能按时间排。|
|[`resolve_plan_file_merge`](#api-resolve_plan_file_merge)|在正式读取前定下计划中各ASC/BLF/MF4来源的执行接法。|
|[`resolve_fast_file_merge`](#api-resolve_fast_file_merge)|fast会话的同一步骤：定下执行接法，为ASC相对时间分卷补逐文件偏移，按move_to_follow平移输入。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from decimal import Decimal
from .asc import ASCRead, ASCSpec, _calendar_ns
from .blf import BLFSpec
from .mdf_spec import MDFSpec
```

</details>

<a id="api-MergeDecision"></a>
## `MergeDecision`

一个来源的实际衔接结果。

file_merge为执行用的接法：concatenate或time_order（move_to_follow的输入已平移，执行用concatenate）；
inputs为（可能补了ASC逐文件偏移、或按move_to_follow平移过的）输入声明tuple；
notes为写入运行清单、转换记录与终端说明的说明和警告（警告以“Warning:”开头），没有时为空tuple；
choice为用户看到的取值（strict_validation、merge_by_time或move_to_follow；没写时为merge_by_time）。

```python
class MergeDecision
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file_merge`|str|是|无|实际采用的衔接方式：concatenate或time_order。|
|`inputs`|tuple|是|无|与原输入一一对应的读取声明；只有ASC相对时间对齐会改变其中的offset_ns与file_offset_ns。|
|`notes`|tuple[str, ...]|是|无|自动选择与对齐的说明（英文），写入运行清单；没有可说明的事项时为空元组。|
|`choice`|str|是|无|显示给用户的取值。|

源码：[`src/chronaxis/sources/file_merge_auto.py:49`](../../../src/chronaxis/sources/file_merge_auto.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_systemtime_ns"></a>
## `_systemtime_ns`

把BLF文件头的SYSTEMTIME换成不带时区的当地时间纳秒。

```python
_systemtime_ns(fields)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`fields`|tuple[int, ...]|是|无|位置或关键字。BLF文件头SYSTEMTIME的8个整数：年、月、星期、日、时、分、秒、毫秒。|

### 返回说明

int纳秒；年份为0或日期不存在时为None（读取库对无效文件头同样视为没有日期）。

### 异常说明

无。

源码：[`src/chronaxis/sources/file_merge_auto.py:64`](../../../src/chronaxis/sources/file_merge_auto.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-blf_header_span"></a>
## `blf_header_span`

读BLF文件头的开始、结束时刻。

```python
blf_header_span(path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。BLF文件路径；只读开头72字节。|

### 返回说明

(开始纳秒, 结束纳秒)，均为不带时区的当地时间；签名不符、读不到、日期无效或结束早于开始时为None。

### 异常说明

无；打开失败也返回None，由正式读取报告原错误。文件头布局（与python-can相同）：签名LOGG，偏移40处为开始、56处为结束的SYSTEMTIME（8个小端uint16）。

源码：[`src/chronaxis/sources/file_merge_auto.py:80`](../../../src/chronaxis/sources/file_merge_auto.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_blf_shift"></a>
## `_blf_shift`

BLF文件头时刻到分析时间的平移。

```python
_blf_shift(spec, start_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。该文件的读取声明，提供offset、start与时区。|
|`start_ns`|int|是|无|位置或关键字。文件头开始时刻，不带时区的当地时间纳秒。|

### 返回说明

int纳秒。

### 异常说明

无。与BLFRead一致：absolute时逐文件start替代文件头日期，relative时start不改变分析时间；两者都加offset_ns。时区平移对同一来源的全部文件相同，不影响先后比较，这里不计。

源码：[`src/chronaxis/sources/file_merge_auto.py:101`](../../../src/chronaxis/sources/file_merge_auto.py#L101)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-asc_head"></a>
## `asc_head`

读ASC开头到第一条计时行，取正式读取所用的日期参照与该行时刻。

```python
asc_head(spec)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。该ASC文件的读取声明；按其编码与trigger_block_time读开头到第一条计时行。|

### 返回说明

(日期参照纳秒或None, 首个计时行时刻纳秒或None)；读不懂或读取失败为(None, None)。

### 异常说明

无；格式或打开错误留给正式读取报告。最多读_HEAD_LINES行，读到第一条计时行即停止。规则与ASCRead首个计时行相同：只有date行或触发块日期之一时直接采用；两者不同时按trigger_block_time，auto取首条事件更贴近块开始的一种（ASCRead._measurement_closer）。不占用资源用量记录，不改变正式读取。

源码：[`src/chronaxis/sources/file_merge_auto.py:110`](../../../src/chronaxis/sources/file_merge_auto.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_seconds"></a>
## `_seconds`

纳秒写成秒文字。

```python
_seconds(value_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。要写成秒文字的整数纳秒。|

### 返回说明

如0.152或392。

### 异常说明

无。

源码：[`src/chronaxis/sources/file_merge_auto.py:147`](../../../src/chronaxis/sources/file_merge_auto.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-align_asc_inputs"></a>
## `align_asc_inputs`

ASC相对时间多文件按首个文件日期对齐（各卷重新计时时补逐文件偏移）。

```python
align_asc_inputs(inputs)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec), ...]|是|无|位置或关键字。同一来源的全部输入声明；只有全部为相对时间ASC且没有逐文件offset/start时才可能补偏移。|

### 返回说明

(新inputs, 说明tuple, 是否读到全部日期)。最后一项在不适用时为False，为True表示各卷时间都以日期为准、可以相互比较（不论是否补了偏移）。

### 异常说明

无。适用：全部为相对时间ASC、至少两个文件、没有任何逐文件offset或start。任一文件读不到日期或首条报文时不补偏移。判断：第k个文件日期Dk、首卷日期D0、首条报文按本卷日期计的时刻tk。“各卷重新计时”时报文真实时刻为Dk+tk，“接着测量开始计时”时为D0+tk；取首条报文更贴近本卷日期Dk的一种，相等时取后者（与原行为相同，不补偏移）。

源码：[`src/chronaxis/sources/file_merge_auto.py:153`](../../../src/chronaxis/sources/file_merge_auto.py#L153)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-spec_file_merge"></a>
## `spec_file_merge`

把用户写的取值换成读取声明里的内部值。

```python
spec_file_merge(choice: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`choice`|str|是|无|位置或关键字。配置或命令行里写的file_merge。|

### 返回说明

str：concatenate、time_order或move_to_follow。

### 异常说明

ValueError为取值不认识（旧取值另提示新名字，英文）。

返回类型：str。

源码：[`src/chronaxis/sources/file_merge_auto.py:183`](../../../src/chronaxis/sources/file_merge_auto.py#L183)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_merge_choice"></a>
## `file_merge_choice`

给出一个来源显示给用户的file_merge取值。

```python
file_merge_choice(config: object) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|object|是|无|位置或关键字。来源声明（CANTextSpec、LegacyCANSpec等，可能没有file_merge）。|

### 返回说明

str：运行开始后为实际选择；之前按读取声明里的值换算，没有file_merge的来源为strict_validation。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_merge_auto.py:200`](../../../src/chronaxis/sources/file_merge_auto.py#L200)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-unset_message"></a>
## `unset_message`

没写file_merge、又不能按时间排时的报错文字（静态检查与运行开始共用）。

```python
unset_message(reason: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reason`|str|是|无|位置或关键字。英文原因。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_merge_auto.py:210`](../../../src/chronaxis/sources/file_merge_auto.py#L210)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unset_error"></a>
## `_unset_error`

没写file_merge、又不能按时间排时的报错。

```python
_unset_error(reason: str) -> ValueError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reason`|str|是|无|位置或关键字。英文原因。|

### 返回说明

ValueError。

### 异常说明

无。

返回类型：ValueError。

源码：[`src/chronaxis/sources/file_merge_auto.py:220`](../../../src/chronaxis/sources/file_merge_auto.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-overlap_warning"></a>
## `overlap_warning`

相邻文件交叠超过1秒时的警告文字。

```python
overlap_warning(name: str, overlap_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。后一个文件名。|
|`overlap_ns`|int|是|无|位置或关键字。交叠的纳秒数。|

### 返回说明

英文警告。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_merge_auto.py:225`](../../../src/chronaxis/sources/file_merge_auto.py#L225)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_overlap_warnings"></a>
## `_overlap_warnings`

相邻文件交叠超过1秒时的警告。

```python
_overlap_warnings(inputs: tuple, spans: list, pairs: 'list | None'=None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。输入声明；spans (list): 与inputs一一对应的(开始, 结束)分析时间，未知时为None；|
|`spans`|list|是|无|位置或关键字。spans (list): 与inputs一一对应的(开始, 结束)分析时间，未知时为None|
|`pairs`|list &#124; None|否|None|位置或关键字。给了列表时（报文文件转换，CHANNEL-MERGE-01）不写警告，改为记下('overlap', 前一个序号, 后一个序号, 交叠纳秒)， 由转换结束后按两个文件的通道决定写说明还是警告。|

### 返回说明

警告tuple（给了pairs时为空）。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/file_merge_auto.py:237`](../../../src/chronaxis/sources/file_merge_auto.py#L237)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_asc_spans"></a>
## `_asc_spans`

读各ASC文件首末帧的分析时间（只读开头与结尾，整批读不认的写法不读）。

```python
_asc_spans(inputs: tuple) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。ASCSpec tuple。|

### 返回说明

与inputs一一对应的(开始, 结束)或None。

### 异常说明

无；读取错误留给正式读取。

返回类型：list。

源码：[`src/chronaxis/sources/file_merge_auto.py:258`](../../../src/chronaxis/sources/file_merge_auto.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_mdf_spans"></a>
## `_mdf_spans`

纯MF4时看各文件有没有日期、首末帧的分析时间。

```python
_mdf_spans(inputs: tuple) -> 'tuple | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。输入声明。|

### 返回说明

(是否都有日期, 与inputs一一对应的(开始, 结束)列表)，不是纯MF4时为None；几种记录混写、要读完才知道的文件是None，没有帧的文件也是None。

### 异常说明

无；读取错误留给正式读取。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/sources/file_merge_auto.py:274`](../../../src/chronaxis/sources/file_merge_auto.py#L274)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unfinished_notes"></a>
## `_unfinished_notes`

没有正常结束的MF4文件各写一条说明，不管结果有没有受影响。

```python
_unfinished_notes(inputs: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。输入声明。|

### 返回说明

英文说明tuple。

### 异常说明

无；打不开的留给正式读取报错。

返回类型：tuple。

源码：[`src/chronaxis/sources/file_merge_auto.py:297`](../../../src/chronaxis/sources/file_merge_auto.py#L297)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_merge_warnings"></a>
## `_merge_warnings`

按时间排时值得核对的情况（照样执行，只写警告）。

```python
_merge_warnings(inputs: tuple, dated: bool, spans: 'list | None', pairs: 'list | None'=None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。输入声明；dated (bool): ASC、MF4各文件日期是否都读到；|
|`dated`|bool|是|无|位置或关键字。dated (bool): ASC、MF4各文件日期是否都读到|
|`spans`|list &#124; None|是|无|位置或关键字。纯BLF时各文件头的、纯MF4时首末帧的(开始, 结束)分析时间，其他情况为None；|
|`pairs`|list &#124; None|否|None|位置或关键字。见_overlap_warnings（给了时交叠不写警告，记进这个列表）。|

### 返回说明

英文警告tuple。

### 异常说明

无；读不了的文件不判断，由正式读取报错。情况: 相邻文件交叠超过1秒；有ASC、MF4文件没有日期（各文件时间未必从同一时刻算起）；几种格式混在一起（相对时间零点可能不同）。

返回类型：tuple。

源码：[`src/chronaxis/sources/file_merge_auto.py:318`](../../../src/chronaxis/sources/file_merge_auto.py#L318)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_mixed_names"></a>
## `_mixed_names`

混放的几种格式的名字，用在说明里。

```python
_mixed_names(kinds: set) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kinds`|set|是|无|位置或关键字。读取声明的类型。|

### 返回说明

如'BLF and ASC'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_merge_auto.py:345`](../../../src/chronaxis/sources/file_merge_auto.py#L345)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_blf_spans"></a>
## `_blf_spans`

纯BLF时读各文件头的起止时刻并换成分析时间。

```python
_blf_spans(inputs: tuple) -> 'list | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。输入声明。|

### 返回说明

[(开始, 结束)]；不是纯BLF或有文件头读不到时为None。

### 异常说明

无。

返回类型：list &#124; None。

源码：[`src/chronaxis/sources/file_merge_auto.py:351`](../../../src/chronaxis/sources/file_merge_auto.py#L351)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decide_file_merge"></a>
## `decide_file_merge`

为一个来源定下执行用的接法（必要时先对齐ASC相对时间）。

```python
decide_file_merge(inputs, file_merge, *, time_order_allowed=True, blocked_reason='', pairs=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; [MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec), ...]|是|无|位置或关键字。同一来源的全部输入声明，按paths顺序。|
|`file_merge`|str|是|无|位置或关键字。读取声明里的值：unset（没写）、concatenate（strict_validation）、time_order（merge_by_time）或move_to_follow。|
|`time_order_allowed`|bool|否|True|仅关键字。当前计划能否按时间排；False时没写file_merge报错，显式merge_by_time也报错。|
|`blocked_reason`|str|否|''|仅关键字。不能按时间归并的原因，写进报错或说明。|
|`pairs`|list &#124; None|否|None|仅关键字。报文文件转换给的空列表（CHANNEL-MERGE-01）：相邻文件交叠超过1秒时不写警告，改为记下('overlap', 前一个序号, 后一个序号, 交叠纳秒)；move_to_follow把文件往后挪超过1秒时照常写警告，另记下('moved', 前, 后, 平移纳秒)。None时照常写警告。|

### 返回说明

MergeDecision。

### 异常说明

ValueError为没写file_merge而不能按时间排，或显式merge_by_time而不能按时间排（英文）。

### 副作用说明

读BLF文件头、ASC开头、MF4的文件头与首末帧；move_to_follow与ASC交叠检查另读文件结尾。规则: 显式merge_by_time与原time_order完全相同（单个文件也走按时间排的读取），只多写警告；没写时单个文件按先后读，纯BLF文件头、纯MF4首末帧都不交叠时执行改走按先后接续（结果相同），时间不能相互比较时按先后读并说明，其余按时间排；做不到按时间排时报错。

源码：[`src/chronaxis/sources/file_merge_auto.py:366`](../../../src/chronaxis/sources/file_merge_auto.py#L366)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_order_block"></a>
## `time_order_block`

说明当前计划为什么不能按时间排。

```python
time_order_block(plan, config)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。分析计划，看来源个数。|
|`config`|[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec) &#124; [CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)|是|无|位置或关键字。该来源声明，看decode_scope。|

### 返回说明

英文原因，可以按时间排时为空字符串。

### 异常说明

无。条件与静态校验process_execution_errors相同。

源码：[`src/chronaxis/sources/file_merge_auto.py:434`](../../../src/chronaxis/sources/file_merge_auto.py#L434)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-resolve_plan_file_merge"></a>
## `resolve_plan_file_merge`

在正式读取前定下计划中各ASC/BLF/MF4来源的执行接法。

```python
resolve_plan_file_merge(plan, pairs=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。正式读取前的分析计划；计划身份不变，只替换来源声明。|
|`pairs`|list &#124; None|否|None|位置或关键字。None，或报文文件转换给的空列表（只有一个来源）；含义同decide_file_merge的pairs。|

### 返回说明

同一plan（无需改变时）或只替换了来源声明的新计划；计划身份不变。

### 异常说明

ValueError同decide_file_merge，另有旧profile的BLF来源不能用move_to_follow。

### 副作用说明

读BLF文件头与多文件相对时间ASC的开头；move_to_follow与ASC交叠检查另读文件结尾。

源码：[`src/chronaxis/sources/file_merge_auto.py:447`](../../../src/chronaxis/sources/file_merge_auto.py#L447)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-resolve_fast_file_merge"></a>
## `resolve_fast_file_merge`

fast会话的同一步骤：定下执行接法，为ASC相对时间分卷补逐文件偏移，按move_to_follow平移输入。

```python
resolve_fast_file_merge(spec)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|dict|是|无|位置或关键字。fast编译声明；inputs为每文件dict，ASC带asc_options，BLF带blf_options。|

### 返回说明

(新spec, 说明tuple)；没有inputs时原样返回。

### 异常说明

ValueError同decide_file_merge。fast在一个会话内归并，不受普通分析的单来源、批量工作进程限制。顶层复制的首文件字段随首个文件更新（move_to_follow不动首个文件）。

源码：[`src/chronaxis/sources/file_merge_auto.py:482`](../../../src/chronaxis/sources/file_merge_auto.py#L482)（行号对应 Chronaxis 0.7.0 源码）。
