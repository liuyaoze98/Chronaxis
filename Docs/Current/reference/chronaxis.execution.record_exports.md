# `chronaxis.execution.record_exports`

只为显式导出接同次读取的帧或样本；复用既有writer和结果发布。

会话范围在真实EOF后确定；片段由窗口消费者直接交付，不复制片段表。
不再次读原日志或解码，默认精简导出不产生逐帧旁表。

原帧导出有两条路径（FIX-EXPORT-01）：
    直接导出: 来源是ASC、BLF或原始报文CSV文件（FIX-CSV-01）时采用；重采样也走这条路径
        （未知报文原样保留自FIX-EXPORT-02起，未知报文取最近邻自FIX-EXPORT-03起），开了完整性核对或追溯也走（FIX-EXPORT-03/A2）。
        分析读取不保留原帧，与没有请求导出时相同（开了追溯或完整性核对时，输入追溯表与运行清单里的输入诊断也与只分析时相同）；
        各份导出的范围先记下并预留序号，读取结束后由results.direct_frame_export直接读写文件字节，一趟写出全部范围（重采样读两趟）；
        开了完整性核对时各帧文件写完后回读算SHA-256，记入导出清单与导出索引。
        重采样要用的DBC在建立导出对象时就加载并核对规则，规则或DBC有错在读取来源之前报出。
    原有导出: 其余情况，以及直接导出遇到它不处理的内容（DirectExportUnsupported）时采用。来源游标保留原帧，逐帧交export_can_frames。
        从直接导出退回时，已写的内容全部丢弃，另建一个保留原帧的游标把来源重读一遍。重采样的数据有问题时直接导出
        自己报出与原有导出相同的错误，不退回（FIX-EXPORT-03）。
direct_frame_source()判断一份计划能否走直接导出；DIRECT_EXPORT_ENABLED为False时一律走原有导出，供同一输入对照两条路径。
按信号改写（CAN-TOOLS-03/C2）: 原帧导出写了edits时，分析读取期间记下when用到的规则的每次活动（event，起止与计算项scope: {rule}相同，
    时刻型事件只取那一刻）与窗口的各个片段（segment），写出时换成每条改写的时间范围，交给直接导出（FrameEditSet.apply_batch）
    或原有导出（FrameEditSet.apply_frame）。条件按原文件的值计算，改写只作用于写出的帧。原有导出这时把各份导出留到seal()再写，
    保证写出时全部活动与片段都已知道；直接导出本来就在seal()写。
    改写写from时（CAN-TOOLS-04/D2），会话把读取时记下的各个名字的值（execution.record_edit_values）放进edit_values，写出时按分析时间查。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[ArtifactExportStore](chronaxis.results.artifact_exports.md#api-ArtifactExportStore)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[DirectRange](chronaxis.results.direct_frame_export.md#api-DirectRange)、[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling)、[FrameDBCContext](chronaxis.execution.frame_capture.md#api-FrameDBCContext)、[FrameEditSet](chronaxis.results.frame_edit.md#api-FrameEditSet)、[FrameRebuildRead](chronaxis.results.frame_rebuild.md#api-FrameRebuildRead)、[Interval](chronaxis.core.models.md#api-Interval)、[LegacyFrameSamples](chronaxis.execution.legacy_frame_samples.md#api-LegacyFrameSamples)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[RecordSignalExport](chronaxis.execution.record_signal_export.md#api-RecordSignalExport)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)

## 对象导航

|对象|用途|
|---|---|
|[`DirectFrameSource`](#api-DirectFrameSource)|直接导出要用的声明：option为计划里的原帧导出项（CANFramesOutput）；files为该来源各文件的读取声明（ASCSpec或BLFSpec，|
|[`DirectFrameSource.__init__`](#api-DirectFrameSource-__init__)|保存各项。|
|[`direct_frame_source`](#api-direct_frame_source)|判断计划里的原帧导出能否走直接导出，并取出它要读的文件。|
|[`split_frame_export`](#api-split_frame_export)|原帧导出能走直接导出、且分出去不改变分析所见的观测范围时，给出去掉原帧导出的分析计划。|
|[`RecordExports`](#api-RecordExports)|拥有导出索引、在线信号写出与当前帧游标；原帧仓由来源游标所有。|
|[`RecordExports.__init__`](#api-RecordExports-__init__)|建立仅显式请求的索引。|
|[`RecordExports._require_clock`](#api-RecordExports-_require_clock)|多来源片段须有可比时钟；单来源不强求映射。|
|[`RecordExports.event`](#api-RecordExports-event)|记下改写的when用到的规则的一次活动（CAN-TOOLS-03/C2）。|
|[`RecordExports._edits`](#api-RecordExports-_edits)|写出用的改写集合（第一次用到时建立；之后各份导出共用，计数累加）。|
|[`RecordExports.protection_records`](#api-RecordExports-protection_records)|打开校正时各报文的计数器、校验码计数与原文件核对结果（运行清单与摘要用，CAN-TOOLS-03/C3）。|
|[`RecordExports.edit_records`](#api-RecordExports-edit_records)|各条改写的计数（运行清单与摘要用，CAN-TOOLS-03/C2）。|
|[`RecordExports._export`](#api-RecordExports-_export)|借同次封口原帧写一份所需输出。|
|[`RecordExports._defer`](#api-RecordExports-_defer)|直接导出：记下一份导出的范围并预留它的序号，留到seal()一趟写出。|
|[`RecordExports._write_pending`](#api-RecordExports-_write_pending)|直接导出：把记下的全部范围一趟写出并按预留的序号登记；遇到直接导出不处理的内容时退回原有导出。|
|[`RecordExports._fall_back`](#api-RecordExports-_fall_back)|直接导出不处理这批内容：另建保留原帧的来源游标把来源重读一遍，再逐份走原有导出。|
|[`RecordExports._session_range`](#api-RecordExports-_session_range)|退回原有导出时确定整会话导出的实际范围。|
|[`RecordExports.session`](#api-RecordExports-session)|EOF后裁实际会话范围，空输入保持空输出。|
|[`RecordExports.segment`](#api-RecordExports-segment)|直接接最终片段，不保存第二份片段历史。|
|[`RecordExports.seal`](#api-RecordExports-seal)|全部请求完成后封索引；直接导出在这里一趟写出记下的全部范围。|
|[`RecordExports.take_exports`](#api-RecordExports-take_exports)|唯一移交已完成结果；失败前责任仍可达。|
|[`RecordExports.closed`](#api-RecordExports-closed)|返回实际关闭状态。|
|[`RecordExports.close`](#api-RecordExports-close)|先关当前输出及索引，再释放自有状态；不关闭借用原帧。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.models import Interval
from ..planning.export_options import signal_outputs
from ..results.direct_frame_export import DirectRange, export_frames_directly
from ..results.direct_frames import DirectExportUnsupported
from ..results.direct_rebuild import DirectResampling
from .frame_capture import FrameDBCContext
from .record_signal_export import RecordSignalExport
from .legacy_frame_samples import LegacyFrameSamples
from ..results.frame_rebuild import FrameRebuildRead
from ..results.artifact_exports import ArtifactExportStore
from ..results.frame_exports import export_can_frames
from ..results.errors import ResultClosedError
from ..results.budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
```

</details>

<a id="api-DirectFrameSource"></a>
## `DirectFrameSource`

直接导出要用的声明：option为计划里的原帧导出项（CANFramesOutput）；files为该来源各文件的读取声明（ASCSpec或BLFSpec，
与分析读取所用的相同）；file_merge为'concatenate'或'time_order'；fallback为无参数的可调用对象，
调用后建立一个保留原帧、尚未读取的来源游标（RecordSourceCursor），供退回原有导出时重读来源。

```python
DirectFrameSource(option, files, file_merge, fallback=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('option', 'files', 'file_merge', 'fallback')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/record_exports.py:42`](../../../src/chronaxis/execution/record_exports.py#L42)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectFrameSource-__init__"></a>
### `DirectFrameSource.__init__`

保存各项。

```python
DirectFrameSource.__init__(option, files, file_merge, fallback=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`option`|CANFramesOutput|是|无|位置或关键字。计划里的原帧导出项（outputs.can_frames）：给出来源名、写出规格与导出范围。|
|`files`|tuple[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; [MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec), ...]|是|无|位置或关键字。被导出来源各文件的读取声明，按配置里的先后；与分析读取所用的声明相同。|
|`file_merge`|str|是|无|位置或关键字。多个文件的合并方式：'concatenate'按文件先后接续，'time_order'按时间归并。|
|`fallback`|Callable[[], RecordSourceCursor] &#124; None|否|None|位置或关键字。无参数的可调用对象，调用后建立一个保留原帧、尚未读取的来源游标，供退回原有导出时重读来源；None表示尚未填写。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_exports.py:49`](../../../src/chronaxis/execution/record_exports.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-direct_frame_source"></a>
## `direct_frame_source`

判断计划里的原帧导出能否走直接导出，并取出它要读的文件。

```python
direct_frame_source(plan: 'AnalysisPlan') -> 'DirectFrameSource | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已经确定文件合并方式的分析计划；只读取其中的原帧导出项、诊断开关与来源配置，不读任何文件。|

### 返回说明

DirectFrameSource（fallback尚未填写），不适用时为None。

### 异常说明

无；不读任何文件。适用条件: 有原帧导出；来源是ASC、BLF或MF4文件，或全部是原始报文CSV文件；文件合并方式已确定为concatenate或time_order。开了完整性核对或追溯也适用（FIX-EXPORT-03/A2）。DIRECT_EXPORT_ENABLED为False时一律不适用。

返回类型：[DirectFrameSource](chronaxis.execution.record_exports.md#api-DirectFrameSource) &#124; None。

源码：[`src/chronaxis/execution/record_exports.py:54`](../../../src/chronaxis/execution/record_exports.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-split_frame_export"></a>
## `split_frame_export`

原帧导出能走直接导出、且分出去不改变分析所见的观测范围时，给出去掉原帧导出的分析计划。

```python
split_frame_export(plan, requirements=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已经确定文件合并方式的分析计划；本函数只看计划本身，不读任何文件。|
|`requirements`|InputRequirements &#124; None|否|None|位置或关键字。plan的读取需求；None时由本函数按plan收集。|

### 返回说明

None表示原帧导出保持原有路径（或计划没有原帧导出）；否则为(DirectFrameSource, 去掉原帧导出的分析计划, 分析计划的读取需求, 被导出来源在原计划里的读取需求)。

### 异常说明

原计划校验或需求收集错误；不读任何文件。运行时由RecordSessionCalculations按它把分析与导出分开；explain的静态来源执行声明也按它判断分析部分走哪条读取路径，两处因此看到同一份分析计划。只在分出去不改变分析所见的观测范围时返回分析计划：计划只有一个来源；或去掉导出后没有任何来源需要读取；或被导出的来源去掉导出后仍按整个来源观测时间；或用户显式写了dataset.domain（分析范围不随来源的首末时间变，FIX-EXPORT-03）。其余情况（多个来源、被导出的来源不参与任何计算、又没有写分析范围）保持原有路径：原有路径把被导出来源的首末时间计入了分析范围，分出去会改变其他来源的计算所见的范围。

源码：[`src/chronaxis/execution/record_exports.py:88`](../../../src/chronaxis/execution/record_exports.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports"></a>
## `RecordExports`

拥有导出索引、在线信号写出与当前帧游标；原帧仓由来源游标所有。

direct不为None时原帧导出走直接导出：session()与segment()只记下范围并预留序号（_pending），seal()时一趟写出；
_fallback为退回原有导出时自建的来源游标，由本对象关闭。直接导出做重采样时，_context是本对象加载并拥有的DBC上下文。

```python
RecordExports(plan, budget, path, cursors, *, direct=None)
```


源码：[`src/chronaxis/execution/record_exports.py:119`](../../../src/chronaxis/execution/record_exports.py#L119)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-__init__"></a>
### `RecordExports.__init__`

建立仅显式请求的索引。

```python
RecordExports.__init__(plan, budget, path, cursors, *, direct=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已完成静态解析的分析计划，包含来源、绑定、规则、指标、间隔选择和输出要求。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次分析共享的资源用量记录；新对象先预约所需内存和磁盘额度，关闭时归还自己的内存费用。|
|`path`|str &#124; Path|是|无|位置或关键字。本次任务专用路径；只操作本次登记的资源，不能指向原始输入或历史项目目录。|
|`cursors`|Sequence[RecordSourceCursor]|是|无|位置或关键字。本次实际打开的来源游标，借用其真实首末时刻和EOF状态；调用方保留关闭责任。|
|`direct`|[DirectFrameSource](chronaxis.execution.record_exports.md#api-DirectFrameSource) &#124; None|否|None|仅关键字。给出时原帧导出走直接导出，原帧导出项取其中的option（此时传入的plan可以已经去掉原帧导出）；None表示原帧导出走原有路径。|

#### 返回说明

owner。

#### 异常说明

原构造错。

源码：[`src/chronaxis/execution/record_exports.py:125`](../../../src/chronaxis/execution/record_exports.py#L125)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_require_clock"></a>
### `RecordExports._require_clock`

多来源片段须有可比时钟；单来源不强求映射。

```python
RecordExports._require_clock()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

缺同步依据。

源码：[`src/chronaxis/execution/record_exports.py:187`](../../../src/chronaxis/execution/record_exports.py#L187)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-event"></a>
### `RecordExports.event`

记下改写的when用到的规则的一次活动（CAN-TOOLS-03/C2）。

```python
RecordExports.event(event: 'Event') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`event`|Event|是|无|位置或关键字。分析得到的一次活动（核心事件）。|

#### 返回说明

None。

#### 异常说明

无。起止与计算项scope: {rule: 名}相同：起点随规则的selection_origin（onset取开始、confirmed取确认），终点取结束；没有结束时刻或终点不晚于起点的是时刻型事件，只改恰在那一刻的帧，记为(时刻, 时刻+1纳秒)。

返回类型：None。

源码：[`src/chronaxis/execution/record_exports.py:216`](../../../src/chronaxis/execution/record_exports.py#L216)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_edits"></a>
### `RecordExports._edits`

写出用的改写集合（第一次用到时建立；之后各份导出共用，计数累加）。

```python
RecordExports._edits()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

FrameEditSet；没有改写时为None。

#### 异常说明

无。时间范围: 不写when的改写不限；when指规则的取它的全部活动，指窗口的取它的全部片段；一次也没有时一帧也不改。

源码：[`src/chronaxis/execution/record_exports.py:234`](../../../src/chronaxis/execution/record_exports.py#L234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-protection_records"></a>
### `RecordExports.protection_records`

打开校正时各报文的计数器、校验码计数与原文件核对结果（运行清单与摘要用，CAN-TOOLS-03/C3）。

```python
RecordExports.protection_records() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

每个报文一个dict（见results.frame_protection.ProtectionSet.records）的tuple；没打开校正或还没写出时为空tuple。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_exports.py:257`](../../../src/chronaxis/execution/record_exports.py#L257)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-edit_records"></a>
### `RecordExports.edit_records`

各条改写的计数（运行清单与摘要用，CAN-TOOLS-03/C2）。

```python
RecordExports.edit_records() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

每条改写一个dict（edit、where、text、when、frames，及可选table、note）的tuple；没有改写或还没写出时为空tuple。

#### 异常说明

无。值取自取值文件的改写有table：{'where': 配置位置, 'files': [{'name', 'rows'}, ...]}，与转换记录的edit_tables同样的写法。时刻型事件只改恰在那一刻的帧：when指的规则全是时刻型事件、一帧也没改到时，note里提醒用窗口。

返回类型：tuple。

源码：[`src/chronaxis/execution/record_exports.py:266`](../../../src/chronaxis/execution/record_exports.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_export"></a>
### `RecordExports._export`

借同次封口原帧写一份所需输出。

```python
RecordExports._export(actual, segment_id=None, include_end: bool=False, *, cursor=None, index=None, name: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`actual`|[Interval](chronaxis.core.models.md#api-Interval) &#124; None|是|无|位置或关键字。裁剪后实际可用的半开范围；None表示没有可导出的交集。|
|`segment_id`|str &#124; None|否|None|位置或关键字。所处理的片段id；会话导出没有父片段，使用None。|
|`include_end`|bool|否|False|位置或关键字。include_end为是否包含范围终点的原帧|
|`cursor`|RecordSourceCursor &#124; None|否|None|仅关键字。保留了原帧并已读完的来源游标；None时取本次分析的来源游标中被导出的那一个。|
|`index`|int &#124; None|否|None|仅关键字。导出索引里已经预留的序号，写出的目录用这个序号；None时取下一个序号。|
|`name`|str &#124; None|否|None|仅关键字。name (str &#124; None)为这份导出的文件名（已填好{window}与{n}），None时用写出规格里的名字。|

#### 返回说明

None。

#### 异常说明

原消费/发布错。

源码：[`src/chronaxis/execution/record_exports.py:289`](../../../src/chronaxis/execution/record_exports.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_defer"></a>
### `RecordExports._defer`

直接导出：记下一份导出的范围并预留它的序号，留到seal()一趟写出。

```python
RecordExports._defer(actual, segment_id, name: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`actual`|[Interval](chronaxis.core.models.md#api-Interval) &#124; None|是|无|位置或关键字。片段的实际范围；整会话导出为None，它的范围要等读完才确定。|
|`segment_id`|str &#124; None|是|无|位置或关键字。这份导出所属的父片段ID；整会话导出为None。|
|`name`|str &#124; None|否|None|位置或关键字。name (str &#124; None)为这份导出的文件名（已填好{window}与{n}），None时用写出规格里的名字。|

#### 返回说明

None。

#### 异常说明

预算错误或导出索引已不能新增。

源码：[`src/chronaxis/execution/record_exports.py:342`](../../../src/chronaxis/execution/record_exports.py#L342)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_write_pending"></a>
### `RecordExports._write_pending`

直接导出：把记下的全部范围一趟写出并按预留的序号登记；遇到直接导出不处理的内容时退回原有导出。

```python
RecordExports._write_pending()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

读写、时间规则、预算错误原样传播；失败时直接导出已删除它写出的目录。

源码：[`src/chronaxis/execution/record_exports.py:356`](../../../src/chronaxis/execution/record_exports.py#L356)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_fall_back"></a>
### `RecordExports._fall_back`

直接导出不处理这批内容：另建保留原帧的来源游标把来源重读一遍，再逐份走原有导出。

```python
RecordExports._fall_back()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原读取、导出错误；游标留在_fallback，由close()关闭。重读只为取得原帧：不解码信号，不影响已经完成的分析结果。

源码：[`src/chronaxis/execution/record_exports.py:409`](../../../src/chronaxis/execution/record_exports.py#L409)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-_session_range"></a>
### `RecordExports._session_range`

退回原有导出时确定整会话导出的实际范围。

```python
RecordExports._session_range(cursor)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cursor`|RecordSourceCursor|是|无|位置或关键字。已经读完的来源游标；取它观测到的首末时间。|

#### 返回说明

(实际范围或None, 是否包含终点)。

#### 异常说明

无。

与session()的规则相同。未限定分析范围时，原有路径的分析范围是各来源观测首末的并集，必然包住本来源的首末，实际范围就是本来源的首末；这里的计划可能没有把本来源计入（分析读取不再为导出观测它），所以直接取首末。

源码：[`src/chronaxis/execution/record_exports.py:429`](../../../src/chronaxis/execution/record_exports.py#L429)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-session"></a>
### `RecordExports.session`

EOF后裁实际会话范围，空输入保持空输出。

```python
RecordExports.session()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原导出错。

源码：[`src/chronaxis/execution/record_exports.py:446`](../../../src/chronaxis/execution/record_exports.py#L446)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-segment"></a>
### `RecordExports.segment`

直接接最终片段，不保存第二份片段历史。

```python
RecordExports.segment(segment)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segment`|CompactSegment|是|无|位置或关键字。已确定的实际窗口片段，包含业务范围及父事件关联，供计算或导出使用。|

#### 返回说明

None。

#### 异常说明

原导出错。

源码：[`src/chronaxis/execution/record_exports.py:467`](../../../src/chronaxis/execution/record_exports.py#L467)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-seal"></a>
### `RecordExports.seal`

全部请求完成后封索引；直接导出在这里一趟写出记下的全部范围。

```python
RecordExports.seal()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原导出/封口错。

源码：[`src/chronaxis/execution/record_exports.py:485`](../../../src/chronaxis/execution/record_exports.py#L485)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-take_exports"></a>
### `RecordExports.take_exports`

唯一移交已完成结果；失败前责任仍可达。

```python
RecordExports.take_exports(receiver)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`receiver`|[ArtifactExportStore](chronaxis.results.artifact_exports.md#api-ArtifactExportStore)|是|无|位置或关键字。接收已经完成导出文件所有权的结果仓；移交后由接收者负责发布及关闭。|

#### 返回说明

None。

#### 异常说明

状态错。

源码：[`src/chronaxis/execution/record_exports.py:495`](../../../src/chronaxis/execution/record_exports.py#L495)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-closed"></a>
### `RecordExports.closed`

返回实际关闭状态。

```python
RecordExports.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/record_exports.py:506`](../../../src/chronaxis/execution/record_exports.py#L506)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordExports-close"></a>
### `RecordExports.close`

先关当前输出及索引，再释放自有状态；不关闭借用原帧。

```python
RecordExports.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

原关闭错。

源码：[`src/chronaxis/execution/record_exports.py:510`](../../../src/chronaxis/execution/record_exports.py#L510)（行号对应 Chronaxis 0.7.0 源码）。
