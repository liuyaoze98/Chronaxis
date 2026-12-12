# `chronaxis.sources.file_merge_auto`

运行开始时决定连续分卷的实际衔接方式，并为ASC相对时间分卷补上逐文件偏移（FIX-RIGID-01/B）。

用户2026-12-10批准：`file_merge`新增`auto`并设为默认。validate/explain不读日志，`auto`在这里、在正式读取之前决定：
- 纯BLF：只读每个文件开头72字节的文件头，取开始、结束时刻（SYSTEMTIME，到毫秒）。前一文件结束晚于后一文件开始
  即交叠（判断时留1毫秒余量：文件头结束时刻截到毫秒，可能比最后一帧早不到1毫秒）。不交叠按文件顺序接续；交叠不超过
  1秒按时间归并（CANoe分卷的文件头开始时刻只到整秒，每卷开头常比上一卷结尾早0.1—0.3秒）；超过1秒报错，避免把
  顺序写错或不属于同一次记录的文件悄悄混在一起。文件头不可用时按文件顺序接续，由原读取链报告实际问题。
- 纯ASC：没有文件结束时刻，各文件时间可以比较（有日期或用户写了逐文件offset/start）时按时间归并，结果与无交叠时的
  文件顺序接续相同；有文件没有日期时按文件顺序接续。
- BLF与ASC混合：相对时间下两种格式的时间零点不同，保持按文件顺序接续。
ASC相对时间多文件（用户没有写逐文件offset/start时）读每个文件开头到第一条计时行，用与正式读取相同的日期参照规则：
各卷首条报文更贴近自己的日期时（各卷重新计时），按“本卷日期−首卷日期”补逐文件偏移，等于用户按报错建议手写offset；
更贴近首卷日期时（时间接着测量开始计），不补偏移，避免平移两次。该步骤不论file_merge取何值都执行。
只读文件开头，不做整文件扫描；读取失败时不补偏移、不改选择，由正式读取报告原错误。本模块不改RefProjects和旧读取链。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCRead](chronaxis.sources.asc.md#api-ASCRead)、[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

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
|[`decide_file_merge`](#api-decide_file_merge)|为一个来源决定实际衔接方式（必要时先对齐ASC相对时间）。|
|[`time_order_block`](#api-time_order_block)|说明当前计划为什么不能按时间归并。|
|[`resolve_plan_file_merge`](#api-resolve_plan_file_merge)|在正式读取前决定计划中各ASC/BLF来源的实际衔接方式。|
|[`resolve_fast_file_merge`](#api-resolve_fast_file_merge)|fast会话的同一步骤：决定实际衔接方式，并为ASC相对时间分卷补逐文件偏移。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from decimal import Decimal
from .asc import ASCRead, ASCSpec, _calendar_ns
from .blf import BLFSpec
```

</details>

<a id="api-MergeDecision"></a>
## `MergeDecision`

一个来源的实际衔接结果。

file_merge为concatenate或time_order；inputs为（可能补了ASC逐文件偏移的）输入声明tuple；
notes为写入运行清单的中文说明，没有可说明的事项时为空tuple。

```python
class MergeDecision
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file_merge`|str|是|无|实际采用的衔接方式：concatenate或time_order。|
|`inputs`|tuple|是|无|与原输入一一对应的读取声明；只有ASC相对时间对齐会改变其中的offset_ns与file_offset_ns。|
|`notes`|tuple[str, ...]|是|无|自动选择与对齐的中文说明，写入运行清单；没有可说明的事项时为空元组。|

源码：[`src/chronaxis/sources/file_merge_auto.py:34`](../../../src/chronaxis/sources/file_merge_auto.py#L34)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:46`](../../../src/chronaxis/sources/file_merge_auto.py#L46)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:62`](../../../src/chronaxis/sources/file_merge_auto.py#L62)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:83`](../../../src/chronaxis/sources/file_merge_auto.py#L83)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:92`](../../../src/chronaxis/sources/file_merge_auto.py#L92)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:129`](../../../src/chronaxis/sources/file_merge_auto.py#L129)（行号对应 Chronaxis 0.4.0 源码）。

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

源码：[`src/chronaxis/sources/file_merge_auto.py:135`](../../../src/chronaxis/sources/file_merge_auto.py#L135)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-decide_file_merge"></a>
## `decide_file_merge`

为一个来源决定实际衔接方式（必要时先对齐ASC相对时间）。

```python
decide_file_merge(inputs, file_merge, *, time_order_allowed=True, blocked_reason='')
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec), ...]|是|无|位置或关键字。同一来源的全部输入声明，按paths顺序。|
|`file_merge`|str|是|无|位置或关键字。声明值auto、concatenate或time_order；显式值保持不变。|
|`time_order_allowed`|bool|否|True|仅关键字。当前计划能否按时间归并；False时BLF交叠报错、ASC改按顺序接续。|
|`blocked_reason`|str|否|''|仅关键字。不能按时间归并的原因，写进报错或说明。|

### 返回说明

MergeDecision。显式concatenate/time_order保持不变，只可能补ASC对齐。

### 异常说明

ValueError为auto发现BLF交叠超过1秒，或交叠需要按时间归并而当前计划不能使用。

源码：[`src/chronaxis/sources/file_merge_auto.py:165`](../../../src/chronaxis/sources/file_merge_auto.py#L165)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-time_order_block"></a>
## `time_order_block`

说明当前计划为什么不能按时间归并。

```python
time_order_block(plan, config)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。分析计划，看来源个数。|
|`config`|[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec) &#124; [CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)|是|无|位置或关键字。该来源声明，看decode_scope。|

### 返回说明

原因文字，可以归并时为空字符串。

### 异常说明

无。条件与静态校验process_execution_errors相同。

源码：[`src/chronaxis/sources/file_merge_auto.py:212`](../../../src/chronaxis/sources/file_merge_auto.py#L212)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-resolve_plan_file_merge"></a>
## `resolve_plan_file_merge`

在正式读取前决定计划中各ASC/BLF来源的实际衔接方式。

```python
resolve_plan_file_merge(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。正式读取前的分析计划；计划身份不变，只替换来源声明。|

### 返回说明

同一plan（无需改变时）或只替换了来源声明的新计划；计划身份不变。

### 异常说明

ValueError同decide_file_merge。

### 副作用说明

读BLF文件头与多文件相对时间ASC的开头，不读其余内容。

源码：[`src/chronaxis/sources/file_merge_auto.py:225`](../../../src/chronaxis/sources/file_merge_auto.py#L225)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-resolve_fast_file_merge"></a>
## `resolve_fast_file_merge`

fast会话的同一步骤：决定实际衔接方式，并为ASC相对时间分卷补逐文件偏移。

```python
resolve_fast_file_merge(spec)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|dict|是|无|位置或关键字。fast编译声明；inputs为每文件dict，ASC带asc_options，BLF带blf_options。|

### 返回说明

(新spec, 说明tuple)；单文件或没有inputs时原样返回。

### 异常说明

ValueError同decide_file_merge。fast在一个会话内归并，不受普通分析的单来源、批量工作进程限制。首个文件的声明不变，顶层复制的首文件字段无需更新。

源码：[`src/chronaxis/sources/file_merge_auto.py:257`](../../../src/chronaxis/sources/file_merge_auto.py#L257)（行号对应 Chronaxis 0.4.0 源码）。

## 内部匿名回调


<a id="lambda-201"></a>
### 第201行匿名函数

```python
lambda pair: pair[1]
```

|参数|含义|返回/异常|
|---|---|---|
|`pair`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
