# `chronaxis.results.direct_rebuild`

直接导出里的报文重采样：按列收集被点名报文的帧，用现有的重建计算算出生成帧（FIX-EXPORT-02）。

直接导出做重采样时读两趟文件。第一趟由本模块收集：RuleMatcher在一批帧的字段列里整批找出被重建规则点名的经典数据帧，
MatchedFrames把这些帧的时间、所属文件、先后与载荷按列存下（其余帧不建对象、不解码）。两趟之间DirectRebuild对每份导出范围
把范围内的这些帧逐个还原成FrameSample，交给FrameRebuildCore（与逐帧路径同一段计算代码）分组、插值、量化、改写位域，
得到GeneratedFrames：按时间排好的生成帧（字段列）、没有生成的网格点数与清单要写的重建事实。第二趟由直接导出把这些原帧丢掉、
把生成帧按时间插进去。

数据有问题时（FIX-EXPORT-03）直接报出与逐帧路径相同类型、相同文字的错误，不再退回逐帧路径重读。逐帧路径在两个时机核对：
- 读取时（与导出范围无关，读到就报）：解码器的绑定先核对一条规则是否先后匹配到经典帧与CAN FD帧（ValueError，
  “同一绑定匹配多种实际帧”），再核对被点名报文的帧长（CANTextError，带文件与行号）；DBC上下文observe认出
  一帧同时被两条有定义的规则点名、或一条规则先后匹配到两种帧型（ValueError）。直接导出在第一趟按归并先后做同样的核对，
  见RuleMatcher与直接导出的_collect。按范围读ASC时被跳过的字节不检查，与逐帧路径不同（FIX-EXPORT-02已有的已知不同）。
- 准备重建时（只对导出范围内的帧）：一帧匹配多条规则、DBC不认识这帧或帧长与所选定义不符、帧型与所选定义不符。
  直接导出在为每份范围算生成帧之前按同样的先后核对，见DirectRebuild._check；范围以外的这种帧不报错。
重建计算（FrameRebuildCore、DBCFramePatch）抛出的错误两条路径共用，原样传出。
未知报文取最近邻（unknown_policy: nearest，FIX-EXPORT-03/N4）：未知报文指没有规则点名、DBC又不认识的数据帧
（不在来源的DBC通道上，或DBC没有这个ID与帧格式；远程帧、错误帧不算），口径与逐帧路径交给重建的known相同。RuleMatcher同时找出它们，
MatchedFrames一并存下（规则序号为-1），DirectRebuild按身份（通道、ID、扩展、方向）分组还原成不解码的样本，交给同一个_group()
（改写器为None）：每个网格点取时间最近的一帧（一样近取较早的），超过max_distance或同一时刻内容不同的不生成；原帧不再写出。
DBC认识但没有列入messages的报文仍原样保留。
CAN FD帧（FIX-EXPORT-03/N5）：重建只在字段列里处理经典帧；被点名或要取最近邻的CAN FD帧先由RuleMatcher.originals还原成原帧对象，
放进FrameColumns.special（MF4-01/E1）。这些CAN FD帧
逐帧按原帧对象核对与分组，样本直接用原帧，生成的CAN FD帧也保存为帧对象，写出时走special的逐帧写法。
内存（FIX-EXPORT-03验收第1轮）：收集表每帧_ROW_COST字节，按归并先后存放、分析时间随之不减，取一段范围只要二分，不建排序下标；
核对与分组按段处理，分组不对全部帧排序，只建一张每帧4字节的行号表；生成帧按块存放。这些数组与它们的临时数组都先预约再建。
仍交回逐帧路径（抛DirectExportUnsupported）的情况：cantools解码报错；内存预算不够；
有帧被一条始终没有确定DBC定义的规则点名（两条路径在这种帧上的口径不同，不常见）。
本模块不读写文件；借用调用方已经打开的DBC上下文（FrameDBCContext），不关闭它。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)、[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec)、[FrameRebuildCore](chronaxis.results.frame_rebuild.md#api-FrameRebuildCore)、[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)、[Interval](chronaxis.core.models.md#api-Interval)、[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)、[SkippedCANFrame](chronaxis.results.frame_exports.md#api-SkippedCANFrame)

## 对象导航

|对象|用途|
|---|---|
|[`DirectResampling`](#api-DirectResampling)|直接导出做重采样需要的声明。|
|[`DirectResampling.__init__`](#api-DirectResampling-__init__)|核对并保存各项。|
|[`_data_frame`](#api-_data_frame)|按字段建立一帧经典数据帧。|
|[`_row_frame`](#api-_row_frame)|把字段列里的一行还原成原帧。|
|[`MatchResult`](#api-MatchResult)|一批帧里被重建规则点名的经典数据帧，以及逐帧路径要对它们做的核对所需的事实；各数组与hit逐个对应。|
|[`MatchResult.__init__`](#api-MatchResult-__init__)|保存各数组（长度相同，含义见类说明）。|
|[`_merged`](#api-_merged)|把两组不重叠的结果按批内位置合成一组。|
|[`RuleMatcher`](#api-RuleMatcher)|在一批帧的字段列里找出被重建规则点名的帧，给出逐帧路径在读取时与准备重建时要核对的事实。|
|[`RuleMatcher.__init__`](#api-RuleMatcher-__init__)|保存声明。|
|[`RuleMatcher._key_facts`](#api-RuleMatcher-_key_facts)|给出一种帧（ID连同扩展标志）的事实。|
|[`RuleMatcher.originals`](#api-RuleMatcher-originals)|把可能要重建的CAN FD帧还原成原帧对象，放进special；match、bind等只认这种写法。|
|[`RuleMatcher.match`](#api-RuleMatcher-match)|找出一批帧里被规则点名的经典数据帧并给出核对事实。|
|[`RuleMatcher._special`](#api-RuleMatcher-_special)|逐帧判断保留了原帧的CAN FD数据帧（FIX-EXPORT-03/N5）。|
|[`RuleMatcher._with_unknown`](#api-RuleMatcher-_with_unknown)|在被点名的帧之外加上未知的经典数据帧（未知报文取最近邻时）。|
|[`RuleMatcher._known_key`](#api-RuleMatcher-_known_key)|判断DBC认不认识来源通道上的一种经典数据帧。|
|[`RuleMatcher._named`](#api-RuleMatcher-_named)|从候选里找出被规则点名的帧并给出核对事实。|
|[`RuleMatcher.bind`](#api-RuleMatcher-bind)|按逐帧路径解码器的绑定（FrameBindingResolver.fields_for）核对一帧：同一条规则的字段先后见到经典帧与CAN FD帧时报错。|
|[`RuleMatcher.observe`](#api-RuleMatcher-observe)|让DBC上下文看一帧，与逐帧路径读到它时相同：确定或核对各规则的实际帧型。|
|[`RuleMatcher.length_error`](#api-RuleMatcher-length_error)|给出解码器对一帧帧长报的错误。|
|[`MatchedFrames`](#api-MatchedFrames)|第一趟收集到的被点名报文的帧，按列存放，行的先后就是归并先后。|
|[`MatchedFrames.__init__`](#api-MatchedFrames-__init__)|建立空表。|
|[`MatchedFrames.add`](#api-MatchedFrames-add)|追加一批帧。|
|[`MatchedFrames.seal`](#api-MatchedFrames-seal)|收集结束，把各批接成整列。|
|[`MatchedFrames._joined`](#api-MatchedFrames-_joined)|把几批的同一列首尾相接。|
|[`MatchedFrames.within`](#api-MatchedFrames-within)|给出分析时间在[start_ns, end_ns)内的那一段行。|
|[`MatchedFrames.at`](#api-MatchedFrames-at)|给出分析时间恰等于time_ns的那一段行。|
|[`MatchedFrames.identity_columns`](#api-MatchedFrames-identity_columns)|给出若干行的通道、ID（连同扩展标志）、是否接收与是否CAN FD；保留了原帧的行从原帧取（字段列里没有它们）。|
|[`MatchedFrames.rows_of`](#api-MatchedFrames-rows_of)|由归并先后号找回行号。|
|[`MatchedFrames.close`](#api-MatchedFrames-close)|放开各列并归还预约的内存。|
|[`GeneratedFrames`](#api-GeneratedFrames)|一份导出范围的重建结果。|
|[`GeneratedFrames.__init__`](#api-GeneratedFrames-__init__)|保存各项。|
|[`GeneratedFrames.__len__`](#api-GeneratedFrames-__len__)|返回生成帧数。|
|[`DirectRebuild`](#api-DirectRebuild)|对收集到的帧做重建计算；一个对象可以依次为多份导出范围各算一次。|
|[`DirectRebuild.__init__`](#api-DirectRebuild-__init__)|按DBC上下文已经确定的定义建立各规则的改写器。|
|[`DirectRebuild._reserve`](#api-DirectRebuild-_reserve)|预约一笔内存。|
|[`DirectRebuild._require_slots`](#api-DirectRebuild-_require_slots)|核对被点名的帧都只涉及已经确定DBC定义的规则。|
|[`DirectRebuild._output`](#api-DirectRebuild-_output)|收下一个结果。|
|[`DirectRebuild._check`](#api-DirectRebuild-_check)|准备重建前，按逐帧路径的先后与文字核对[low, high)这段行里被点名的帧（FIX-EXPORT-03）。|
|[`DirectRebuild._check_rows`](#api-DirectRebuild-_check_rows)|核对一段被点名的帧。|
|[`DirectRebuild._group_codes`](#api-DirectRebuild-_group_codes)|给[start, stop)这段行里的每一帧编上报文身份的组号。|
|[`DirectRebuild._rebuild`](#api-DirectRebuild-_rebuild)|对[low, high)这段行（一份导出范围内收集到的帧）分组并逐组重建。|
|[`DirectRebuild._rows`](#api-DirectRebuild-_rows)|逐个交出行号；每次只把一小段转成Python整数，不为整组建列表。|
|[`DirectRebuild._unknown_samples`](#api-DirectRebuild-_unknown_samples)|把收集表里一个未知报文身份的若干行依次还原成样本（未知报文取最近邻时）。|
|[`DirectRebuild._samples`](#api-DirectRebuild-_samples)|把收集表里一个报文身份的若干行依次还原成样本。|
|[`DirectRebuild._drained`](#api-DirectRebuild-_drained)|把生成帧的一列存放块接成恰好count项的数组，接好就放掉这些块。|
|[`DirectRebuild._finish`](#api-DirectRebuild-_finish)|把这份范围的生成帧整理成按写出先后排列的列。|
|[`DirectRebuild._drop_output`](#api-DirectRebuild-_drop_output)|放掉生成帧的存放块。|
|[`DirectRebuild.run`](#api-DirectRebuild-run)|为一份导出范围算出生成帧。|
|[`DirectRebuild.close`](#api-DirectRebuild-close)|关闭各规则的改写器并归还预约。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from array import array
from dataclasses import replace
from ..core.models import Interval
from ..legacy.decode_policy import check_decode_length, stated_payload_length
from ..legacy.records import LegacyRawFrame
from .budget import _release_owned_ram, _reserve_owned_ram
from .direct_frames import DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_TX, FrameColumns, KIND_DATA, KIND_FD, KIND_REMOTE
from .errors import BudgetExceededError
from .frame_exports import ExportCANFrame, SkippedCANFrame
from .frame_patch import DBCFramePatch
from .frame_rebuild import FrameGridSpec, FrameRebuildCore, FrameSample, MULTIPLE_RULES_TEXT, UNKNOWN_FRAME_TEXT
```

</details>

<a id="api-DirectResampling"></a>
## `DirectResampling`

直接导出做重采样需要的声明。

grid为网格与间隔上限（FrameGridSpec；unknown_policy为passthrough或nearest）；context为已经打开的DBC上下文（FrameDBCContext，
借用，含重建规则）；channel为来源声明的0基通道（DBC只对这个通道的帧有效）；backend为'numpy'或'reference'；
legacy为True表示来源是旧BLF链（can_blf），它的导出时钟与分析时间之差在各文件间相同；
length_policy为逐帧路径读取时解码器核对被点名报文帧长的政策：'strict'要求帧长等于DBC长度，'partial'只要求不长于它，
None表示不核对（旧BLF链的legacy政策）；wrap_read_errors为True表示逐帧路径的分析读取按文件分给工作进程
（多个文件且进程数大于1，或按时间归并）：解码器报的错由它包成SourceReadError（“路径: 类型: 原文字”），直接导出照样包。

```python
DirectResampling(grid: FrameGridSpec, context: 'FrameDBCContext', channel: int, backend: str, legacy: bool=False, decode_policy: str='legacy', wrap_read_errors: bool=False) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('grid', 'context', 'channel', 'backend', 'legacy', 'length_policy', 'wrap_read_errors')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_rebuild.py:64`](../../../src/chronaxis/results/direct_rebuild.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectResampling-__init__"></a>
### `DirectResampling.__init__`

核对并保存各项。

```python
DirectResampling.__init__(grid: FrameGridSpec, context: 'FrameDBCContext', channel: int, backend: str, legacy: bool=False, decode_policy: str='legacy', wrap_read_errors: bool=False) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`grid`|[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec)|是|无|位置或关键字。grid为网格与间隔上限|
|`context`|FrameDBCContext|是|无|位置或关键字。context为已经打开、含重建规则的DBC上下文，借用不关闭|
|`channel`|int|是|无|位置或关键字。channel为来源声明的0基通道|
|`backend`|str|是|无|位置或关键字。backend为'numpy'或'reference'|
|`legacy`|bool|否|False|位置或关键字。legacy为True表示来源是旧BLF链；decode_policy为来源配置的解码长度政策（'legacy'、'strict'或'partial'），据此确定length_policy：     与逐帧路径的解码器相同，文本来源的legacy按strict核对，旧BLF链的legacy不核对|
|`decode_policy`|str|否|'legacy'|位置或关键字。decode_policy为来源配置的解码长度政策（'legacy'、'strict'或'partial'），据此确定length_policy：     与逐帧路径的解码器相同，文本来源的legacy按strict核对，旧BLF链的legacy不核对|
|`wrap_read_errors`|bool|否|False|位置或关键字。wrap_read_errors为逐帧路径的分析读取是否分文件进行（见类说明）。|

#### 返回说明

None。

#### 异常说明

TypeError、ValueError为声明不合要求。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:77`](../../../src/chronaxis/results/direct_rebuild.py#L77)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_data_frame"></a>
## `_data_frame`

按字段建立一帧经典数据帧。

```python
_data_frame(channel: int, identifier: int, extended: bool, code: int, data: bytes, receive: bool, timestamp: float=0.0) -> LegacyRawFrame
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。channel为0基通道|
|`identifier`|int|是|无|位置或关键字。identifier为不含扩展标志的ID|
|`extended`|bool|是|无|位置或关键字。extended为是否扩展帧|
|`code`|int|是|无|位置或关键字。code为DLC|
|`data`|bytes|是|无|位置或关键字。data为数据字节|
|`receive`|bool|是|无|位置或关键字。receive为是否接收方向|
|`timestamp`|float|否|0.0|位置或关键字。timestamp为浮点秒（只在交给重建计算时有意义）。|

### 返回说明

LegacyRawFrame。

### 异常说明

ValueError、TypeError为字段不合法。

返回类型：[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)。

源码：[`src/chronaxis/results/direct_rebuild.py:98`](../../../src/chronaxis/results/direct_rebuild.py#L98)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_row_frame"></a>
## `_row_frame`

把字段列里的一行还原成原帧。

```python
_row_frame(columns: FrameColumns, row: int, timestamp: float=0.0) -> LegacyRawFrame
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为FrameColumns|
|`row`|int|是|无|位置或关键字。row为行号|
|`timestamp`|float|否|0.0|位置或关键字。timestamp为浮点秒。|

### 返回说明

LegacyRawFrame。

### 异常说明

同_data_frame。数据字节数为min(DLC, 8)，与原读取器相同；special里保留着原帧的（CAN FD帧）直接取那一帧，只换时间。

返回类型：[LegacyRawFrame](chronaxis.legacy.records.md#api-LegacyRawFrame)。

源码：[`src/chronaxis/results/direct_rebuild.py:109`](../../../src/chronaxis/results/direct_rebuild.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchResult"></a>
## `MatchResult`

一批帧里被重建规则点名的经典数据帧，以及逐帧路径要对它们做的核对所需的事实；各数组与hit逐个对应。

hit为这些帧在批里的位置（升序int64）；rule为匹配到的第一条规则在context.rules里的序号，未知报文取最近邻时一并收下的未知报文为-1；
hits为匹配到的规则条数（未知报文为0）；
known为DBC是否认识这种帧（与逐帧路径交给重建的known相同）；length_bad为读取时解码器会因帧长报错；
observe为该帧是这一批里同一种帧（ID连同帧格式）的第一帧，且有规则为它选中了DBC定义——逐帧路径读到它时observe会更新或核对规则的帧型。

```python
MatchResult(hit: np.ndarray, rule: np.ndarray, hits: np.ndarray, known: np.ndarray, length_bad: np.ndarray, observe: np.ndarray) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('hit', 'rule', 'hits', 'known', 'length_bad', 'observe')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_rebuild.py:121`](../../../src/chronaxis/results/direct_rebuild.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchResult-__init__"></a>
### `MatchResult.__init__`

保存各数组（长度相同，含义见类说明）。

```python
MatchResult.__init__(hit: np.ndarray, rule: np.ndarray, hits: np.ndarray, known: np.ndarray, length_bad: np.ndarray, observe: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`hit`|np.ndarray|是|无|位置或关键字。hit为被点名的帧在批里的位置|
|`rule`|np.ndarray|是|无|位置或关键字。rule为第一条匹配规则的序号|
|`hits`|np.ndarray|是|无|位置或关键字。hits为匹配的规则条数|
|`known`|np.ndarray|是|无|位置或关键字。known为DBC是否认识|
|`length_bad`|np.ndarray|是|无|位置或关键字。length_bad为读取时会因帧长报错|
|`observe`|np.ndarray|是|无|位置或关键字。observe为要交DBC上下文observe的帧。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:132`](../../../src/chronaxis/results/direct_rebuild.py#L132)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_merged"></a>
## `_merged`

把两组不重叠的结果按批内位置合成一组。

```python
_merged(first: MatchResult, second: MatchResult) -> MatchResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)|是|无|位置或关键字。first为一组结果|
|`second`|[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)|是|无|位置或关键字。second为另一组结果。|

### 返回说明

MatchResult。

### 异常说明

无。

返回类型：[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)。

源码：[`src/chronaxis/results/direct_rebuild.py:141`](../../../src/chronaxis/results/direct_rebuild.py#L141)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher"></a>
## `RuleMatcher`

在一批帧的字段列里找出被重建规则点名的帧，给出逐帧路径在读取时与准备重建时要核对的事实。

每种帧（ID连同帧格式）只向DBC上下文问一次：哪些规则点名它、各条规则为它选中的DBC定义、DBC认不认识它；之后按列整批判断。
未知报文取最近邻时，同时找出没有规则点名、DBC又不认识的经典数据帧（FIX-EXPORT-03/N4）。

```python
RuleMatcher(resampling: DirectResampling) -> None
```


源码：[`src/chronaxis/results/direct_rebuild.py:152`](../../../src/chronaxis/results/direct_rebuild.py#L152)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-__init__"></a>
### `RuleMatcher.__init__`

保存声明。

```python
RuleMatcher.__init__(resampling: DirectResampling) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`resampling`|[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling)|是|无|位置或关键字。resampling为DirectResampling。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:159`](../../../src/chronaxis/results/direct_rebuild.py#L159)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-_key_facts"></a>
### `RuleMatcher._key_facts`

给出一种帧（ID连同扩展标志）的事实。

```python
RuleMatcher._key_facts(key: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|int|是|无|位置或关键字。key为identifier列的值（最高位为扩展标志）。|

#### 返回说明

(第一条匹配规则的序号或-1, 匹配条数, DBC是否认识, 解码器所用定义的长度，没有规则选中定义时为-1)。

#### 异常说明

ValueError为DBC同ID同帧型仍有多个定义（与逐帧路径的读取相同）。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_rebuild.py:171`](../../../src/chronaxis/results/direct_rebuild.py#L171)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-originals"></a>
### `RuleMatcher.originals`

把可能要重建的CAN FD帧还原成原帧对象，放进special；match、bind等只认这种写法。

```python
RuleMatcher.originals(columns: FrameColumns, kind: np.ndarray) -> FrameColumns
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为一批帧的字段列|
|`kind`|np.ndarray|是|无|位置或关键字。kind为帧型数组。|

#### 返回说明

数据列只留8个字节的FrameColumns；没有CAN FD帧时就是原对象。

#### 异常说明

无。只还原来源DBC通道上、ID被规则写到的帧；未知报文取最近邻时全部还原。其余CAN FD帧不会被点名，special里仍是None，match跳过它们。

返回类型：[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)。

源码：[`src/chronaxis/results/direct_rebuild.py:186`](../../../src/chronaxis/results/direct_rebuild.py#L186)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-match"></a>
### `RuleMatcher.match`

找出一批帧里被规则点名的经典数据帧并给出核对事实。

```python
RuleMatcher.match(columns: FrameColumns, kind: np.ndarray) -> MatchResult
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为一批帧的字段列（originals的结果）|
|`kind`|np.ndarray|是|无|位置或关键字。kind为帧型数组（KIND_*）。|

#### 返回说明

MatchResult。远程帧、错误帧不重建，不在其中；未知报文取最近邻时另含未知的数据帧（规则序号-1）。CAN FD数据帧（原帧在special里）逐帧判断后一并给出（FIX-EXPORT-03/N5）。

#### 异常说明

ValueError为DBC同ID同帧型仍有多个定义。

返回类型：[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)。

源码：[`src/chronaxis/results/direct_rebuild.py:205`](../../../src/chronaxis/results/direct_rebuild.py#L205)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-_special"></a>
### `RuleMatcher._special`

逐帧判断保留了原帧的CAN FD数据帧（FIX-EXPORT-03/N5）。

```python
RuleMatcher._special(columns: FrameColumns, rows: np.ndarray) -> MatchResult
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为一批帧的字段列（special里有原帧）|
|`rows`|np.ndarray|是|无|位置或关键字。rows为这些帧在批里的位置（升序）。|

#### 返回说明

MatchResult：被点名的帧与经典帧给出同样的事实（帧长按解码器对CAN FD帧的核对）；未知报文取最近邻时另含DBC不认识的。

#### 异常说明

ValueError为DBC同ID同帧型仍有多个定义。每种(通道, ID连同扩展)只向DBC上下文问一次。

返回类型：[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)。

源码：[`src/chronaxis/results/direct_rebuild.py:226`](../../../src/chronaxis/results/direct_rebuild.py#L226)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-_with_unknown"></a>
### `RuleMatcher._with_unknown`

在被点名的帧之外加上未知的经典数据帧（未知报文取最近邻时）。

```python
RuleMatcher._with_unknown(columns: FrameColumns, data: np.ndarray, on_channel: np.ndarray, named: MatchResult) -> MatchResult
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为一批帧的字段列|
|`data`|np.ndarray|是|无|位置或关键字。data为各帧是否经典数据帧|
|`on_channel`|np.ndarray|是|无|位置或关键字。on_channel为各帧是否在来源的DBC通道上|
|`named`|[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)|是|无|位置或关键字。named为被点名的帧。|

#### 返回说明

MatchResult，按批内位置排好；未知报文的规则序号为-1、匹配条数为0、不认识、不核帧长、不交observe。

#### 异常说明

无。未知指不在来源的DBC通道上，或在通道上而DBC不认识这个ID与帧格式（FrameDBCContext.is_known_frame的口径）。

返回类型：[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)。

源码：[`src/chronaxis/results/direct_rebuild.py:269`](../../../src/chronaxis/results/direct_rebuild.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-_known_key"></a>
### `RuleMatcher._known_key`

判断DBC认不认识来源通道上的一种经典数据帧。

```python
RuleMatcher._known_key(key: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|int|是|无|位置或关键字。key为identifier列的值（最高位为扩展标志）。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/direct_rebuild.py:288`](../../../src/chronaxis/results/direct_rebuild.py#L288)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-_named"></a>
### `RuleMatcher._named`

从候选里找出被规则点名的帧并给出核对事实。

```python
RuleMatcher._named(columns: FrameColumns, candidate: np.ndarray) -> MatchResult
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为一批帧的字段列|
|`candidate`|np.ndarray|是|无|位置或关键字。candidate为按通道与ID筛出的候选在批里的位置（升序）。|

#### 返回说明

MatchResult。

#### 异常说明

ValueError为DBC同ID同帧型仍有多个定义。

返回类型：[MatchResult](chronaxis.results.direct_rebuild.md#api-MatchResult)。

源码：[`src/chronaxis/results/direct_rebuild.py:296`](../../../src/chronaxis/results/direct_rebuild.py#L296)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-bind"></a>
### `RuleMatcher.bind`

按逐帧路径解码器的绑定（FrameBindingResolver.fields_for）核对一帧：同一条规则的字段先后见到经典帧与CAN FD帧时报错。

```python
RuleMatcher.bind(columns: FrameColumns, row: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为字段列|
|`row`|int|是|无|位置或关键字。row为行号（每种帧在批里的第一帧）。|

#### 返回说明

None。

#### 异常说明

ValueError为“同一绑定匹配多种实际帧，请补充 is_fd: 信号名”，文字与逐帧路径相同。规则的字段按DBC定义写明了是否扩展帧，只有规则省略is_fd时才可能见到两种；报错的是第一条这样的规则的第一个连续量。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:327`](../../../src/chronaxis/results/direct_rebuild.py#L327)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-observe"></a>
### `RuleMatcher.observe`

让DBC上下文看一帧，与逐帧路径读到它时相同：确定或核对各规则的实际帧型。

```python
RuleMatcher.observe(columns: FrameColumns, row: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为字段列|
|`row`|int|是|无|位置或关键字。row为行号。|

#### 返回说明

None。

#### 异常说明

ValueError为一帧同时被两条有定义的规则点名，或一条规则先后匹配到两种帧型（文字与逐帧路径相同）。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:343`](../../../src/chronaxis/results/direct_rebuild.py#L343)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleMatcher-length_error"></a>
### `RuleMatcher.length_error`

给出解码器对一帧帧长报的错误。

```python
RuleMatcher.length_error(columns: FrameColumns, row: int) -> ValueError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为字段列|
|`row`|int|是|无|位置或关键字。row为行号（须是length_bad的帧）。|

#### 返回说明

ValueError（由check_decode_length给出，文字与逐帧路径相同）。

#### 异常说明

DirectExportUnsupported为核对结果与整批判断不一致。帧长按解码器所用的定义核对：点名这帧的规则里第一个为它选中的DBC定义。

返回类型：ValueError。

源码：[`src/chronaxis/results/direct_rebuild.py:349`](../../../src/chronaxis/results/direct_rebuild.py#L349)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames"></a>
## `MatchedFrames`

第一趟收集到的被点名报文的帧，按列存放，行的先后就是归并先后。

add()按归并先后追加（调用方保证）；seal()之后各数组可用：file为所属文件在配置里的先后（int32），sequence为全部文件按时间
归并后的先后（int64，逐行递增），time_ns为分析时间（int64，逐行不减），rule为匹配到的第一条规则的序号（int16，未知报文为-1），
hits为匹配到的规则条数，known为DBC是否认识这种帧，columns为帧字段（FrameColumns）。deltas为各文件“导出时钟减分析时间”的固定差。
hits、known供准备重建前的核对使用（FIX-EXPORT-03）。
行按归并先后存放、分析时间又随之不减，所以一段分析时间对应连续的一段行，查找只要二分，不另建排序下标（FIX-EXPORT-03验收第1轮）。
内存记账：每收下一行预约_ROW_COST字节（有逐帧处理的帧时另加special列与原帧对象），seal()把各批接成整列时另预约最宽一列的
临时字节，接好即还。

```python
MatchedFrames(budget: 'ResourceBudget') -> None
```


源码：[`src/chronaxis/results/direct_rebuild.py:364`](../../../src/chronaxis/results/direct_rebuild.py#L364)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-__init__"></a>
### `MatchedFrames.__init__`

建立空表。

```python
MatchedFrames.__init__(budget: 'ResourceBudget') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|ResourceBudget|是|无|位置或关键字。budget为共享资源用量记录。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:376`](../../../src/chronaxis/results/direct_rebuild.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-add"></a>
### `MatchedFrames.add`

追加一批帧。

```python
MatchedFrames.add(file: np.ndarray, sequence: np.ndarray, time_ns: np.ndarray, rule: np.ndarray, hits: np.ndarray, known: np.ndarray, columns: FrameColumns) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|np.ndarray|是|无|位置或关键字。file为各帧所属文件的先后|
|`sequence`|np.ndarray|是|无|位置或关键字。sequence为各帧的归并先后（批内递增，且大于之前各批）|
|`time_ns`|np.ndarray|是|无|位置或关键字。time_ns为分析时间|
|`rule`|np.ndarray|是|无|位置或关键字。rule为匹配到的第一条规则的序号|
|`hits`|np.ndarray|是|无|位置或关键字。hits为匹配到的规则条数|
|`known`|np.ndarray|是|无|位置或关键字。known为DBC是否认识|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列。各数组等长。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为内存预算不够。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:385`](../../../src/chronaxis/results/direct_rebuild.py#L385)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-seal"></a>
### `MatchedFrames.seal`

收集结束，把各批接成整列。

```python
MatchedFrames.seal() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为内存预算不够，或收到的帧不是按归并先后、分析时间不减（调用方的约定被打破，交逐帧路径）。一列一列地接，每接好一列就放掉各批里的这一列：接的过程中多出的只是最宽的一列（每帧8字节）。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:406`](../../../src/chronaxis/results/direct_rebuild.py#L406)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-_joined"></a>
### `MatchedFrames._joined`

把几批的同一列首尾相接。

```python
MatchedFrames._joined(arrays: list, dtype: 'type | None') -> np.ndarray
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arrays`|list|是|无|位置或关键字。arrays为各批的数组列表|
|`dtype`|type &#124; None|是|无|位置或关键字。dtype为没有批时空数组的类型（None表示不会没有批）。|

#### 返回说明

数组；只有一批时就是那一批，不复制。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_rebuild.py:453`](../../../src/chronaxis/results/direct_rebuild.py#L453)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-within"></a>
### `MatchedFrames.within`

给出分析时间在[start_ns, end_ns)内的那一段行。

```python
MatchedFrames.within(start_ns: int, end_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int|是|无|位置或关键字。start_ns为范围起点（含）|
|`end_ns`|int|是|无|位置或关键字。end_ns为范围终点（不含）。|

#### 返回说明

(起始行, 终止行)，终止行不含；这一段行按归并先后排列。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_rebuild.py:460`](../../../src/chronaxis/results/direct_rebuild.py#L460)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-at"></a>
### `MatchedFrames.at`

给出分析时间恰等于time_ns的那一段行。

```python
MatchedFrames.at(time_ns: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。time_ns为分析时间。|

#### 返回说明

(起始行, 终止行)，终止行不含。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_rebuild.py:466`](../../../src/chronaxis/results/direct_rebuild.py#L466)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-identity_columns"></a>
### `MatchedFrames.identity_columns`

给出若干行的通道、ID（连同扩展标志）、是否接收与是否CAN FD；保留了原帧的行从原帧取（字段列里没有它们）。

```python
MatchedFrames.identity_columns(rows: 'slice | np.ndarray') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|slice &#124; np.ndarray|是|无|位置或关键字。rows为一段行（slice）或行号数组。|

#### 返回说明

(通道uint64数组（从1开始）, ID uint64数组, 接收bool数组, CAN FD bool数组)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_rebuild.py:470`](../../../src/chronaxis/results/direct_rebuild.py#L470)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-rows_of"></a>
### `MatchedFrames.rows_of`

由归并先后号找回行号。

```python
MatchedFrames.rows_of(sequence: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sequence`|np.ndarray|是|无|位置或关键字。sequence为int64数组，每个值都须是收集到的某一帧的先后号。|

#### 返回说明

行号数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_rebuild.py:488`](../../../src/chronaxis/results/direct_rebuild.py#L488)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MatchedFrames-close"></a>
### `MatchedFrames.close`

放开各列并归还预约的内存。

```python
MatchedFrames.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

预算退款的原错误，可再次调用。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:492`](../../../src/chronaxis/results/direct_rebuild.py#L492)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-GeneratedFrames"></a>
## `GeneratedFrames`

一份导出范围的重建结果。

time_ns为各生成帧的网格时刻（分析时间，升序；同一时刻按所依据的原帧先后）；file为所依据原帧的文件先后
（int32；生成帧沿用那个文件的记录时钟与日期参照）；columns为帧字段（生成的CAN FD帧在columns.special里是帧对象）；
kind为各生成帧的帧型（KIND_DATA或KIND_FD）；skipped为没有生成的网格点数；
metadata为清单里reconstruction一项的内容（passthrough与input_frames由写出一侧在收尾时填入）。used为已经写出的个数。
cost为这份结果占的内存字节数，持有它等待写出的一方按这个数额预约。

```python
GeneratedFrames(time_ns: np.ndarray, file: np.ndarray, columns: FrameColumns, kind: np.ndarray, skipped: int, metadata: dict, cost: int) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('time_ns', 'file', 'columns', 'kind', 'skipped', 'metadata', 'used', 'cost')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_rebuild.py:500`](../../../src/chronaxis/results/direct_rebuild.py#L500)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-GeneratedFrames-__init__"></a>
### `GeneratedFrames.__init__`

保存各项。

```python
GeneratedFrames.__init__(time_ns: np.ndarray, file: np.ndarray, columns: FrameColumns, kind: np.ndarray, skipped: int, metadata: dict, cost: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|np.ndarray|是|无|位置或关键字。time_ns为各生成帧的网格时刻（升序）|
|`file`|np.ndarray|是|无|位置或关键字。file为各生成帧所依据原帧的文件先后|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为各生成帧的字段列|
|`kind`|np.ndarray|是|无|位置或关键字。kind为各生成帧的帧型|
|`skipped`|int|是|无|位置或关键字。skipped为没有生成的网格点数|
|`metadata`|dict|是|无|位置或关键字。metadata为清单里reconstruction一项的内容|
|`cost`|int|是|无|位置或关键字。cost为这份结果占的内存字节数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:512`](../../../src/chronaxis/results/direct_rebuild.py#L512)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-GeneratedFrames-__len__"></a>
### `GeneratedFrames.__len__`

返回生成帧数。

```python
GeneratedFrames.__len__() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_rebuild.py:523`](../../../src/chronaxis/results/direct_rebuild.py#L523)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild"></a>
## `DirectRebuild`

对收集到的帧做重建计算；一个对象可以依次为多份导出范围各算一次。

计算部分继承FrameRebuildCore，与逐帧路径完全相同；本类只负责准备前的核对、把收集表里的行还原成样本、把生成帧收进数组。
拥有各规则的位域改写器（DBCFramePatch）与工作数组、结果数组的内存预约；借用DBC上下文与收集表。
_slot_of把规则序号换成改写器的位置（没有确定定义的规则为-1）；_lengths、_extended、_fd为各改写器所用DBC定义的长度、
是否扩展帧与是否CAN FD。生成帧按块存放（_times、_sequences、_payload，每块_BLOCK帧），生成的CAN FD帧对象按生成先后
记在_frames里。
内存记账（FIX-EXPORT-03验收第1轮）：核对与分组按段处理，每段的临时数组与分组用的行号表先预约再建（_work_cost）；
生成帧每开一块预约一块（_result_cost）；整理生成帧前另预约排序与取回原帧字段的临时字节（_finish_cost）。三者在run()结束时归还，
交出去的结果由持有方按GeneratedFrames.cost另行预约。

```python
DirectRebuild(resampling: DirectResampling, matched: MatchedFrames, budget: 'ResourceBudget', *, check_cancel: 'Callable[[], None] | None'=None) -> None
```

继承关系：[FrameRebuildCore](chronaxis.results.frame_rebuild.md#api-FrameRebuildCore)。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/results/direct_rebuild.py:528`](../../../src/chronaxis/results/direct_rebuild.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-__init__"></a>
### `DirectRebuild.__init__`

按DBC上下文已经确定的定义建立各规则的改写器。

```python
DirectRebuild.__init__(resampling: DirectResampling, matched: MatchedFrames, budget: 'ResourceBudget', *, check_cancel: 'Callable[[], None] | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`resampling`|[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling)|是|无|位置或关键字。resampling为重采样声明|
|`matched`|[MatchedFrames](chronaxis.results.direct_rebuild.md#api-MatchedFrames)|是|无|位置或关键字。matched为已经seal()的收集表|
|`budget`|ResourceBudget|是|无|位置或关键字。budget为共享资源用量记录|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。check_cancel为可选的无参取消回调。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为改写器构造失败、DBC周期与规则不符（由逐帧路径报出原错误）、有帧被一条没有确定DBC定义的规则点名，或内存预算不够。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:541`](../../../src/chronaxis/results/direct_rebuild.py#L541)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_reserve"></a>
### `DirectRebuild._reserve`

预约一笔内存。

```python
DirectRebuild._reserve(amount: int, slot: str, purpose: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。amount为字节数|
|`slot`|str|是|无|位置或关键字。slot为记账的字段名|
|`purpose`|str|是|无|位置或关键字。purpose为用途（写进退回原因）。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为内存预算不够（交逐帧路径）；取消回调的异常原样传出。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:594`](../../../src/chronaxis/results/direct_rebuild.py#L594)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_require_slots"></a>
### `DirectRebuild._require_slots`

核对被点名的帧都只涉及已经确定DBC定义的规则。

```python
DirectRebuild._require_slots() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为有帧被没有确定定义的规则点名——逐帧路径的重建只认有定义的规则，这种帧在那里原样保留，直接导出不另写这种口径，交逐帧路径；或内存预算不够。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:602`](../../../src/chronaxis/results/direct_rebuild.py#L602)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_output"></a>
### `DirectRebuild._output`

收下一个结果。

```python
DirectRebuild._output(item: 'ExportCANFrame | SkippedCANFrame', identity: tuple=()) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame) &#124; [SkippedCANFrame](chronaxis.results.frame_exports.md#api-SkippedCANFrame)|是|无|位置或关键字。item为生成帧或未生成说明|
|`identity`|tuple|否|()|位置或关键字。identity为报文身份（不使用）。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为内存预算不够。生成帧只记网格时刻、所依据原帧的先后号与新载荷。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:627`](../../../src/chronaxis/results/direct_rebuild.py#L627)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_check"></a>
### `DirectRebuild._check`

准备重建前，按逐帧路径的先后与文字核对[low, high)这段行里被点名的帧（FIX-EXPORT-03）。

```python
DirectRebuild._check(low: int, high: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low`|int|是|无|位置或关键字。low为要核对的这段行在收集表里的起始行号（含，行按归并先后排列）|
|`high`|int|是|无|位置或关键字。high为这段行的终止行号（不含）。|

#### 返回说明

None。

#### 异常说明

同_check_rows；DirectExportUnsupported为帧型核对与整批判断不一致。逐段核对：段按归并先后排列，先出问题的段里先出问题的那一帧就是逐帧路径先报的那一帧。临时数组的内存由调用方预约。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:651`](../../../src/chronaxis/results/direct_rebuild.py#L651)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_check_rows"></a>
### `DirectRebuild._check_rows`

核对一段被点名的帧。

```python
DirectRebuild._check_rows(rows: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。rows为被点名的帧的行号（升序，即归并先后）。|

#### 返回说明

None。

#### 异常说明

ValueError为一帧匹配多条规则、DBC不认识这帧或帧长与所选定义不符（文字同逐帧路径）；改写器accept_frame的原错误（帧型与所选定义不符）；DirectExportUnsupported为帧型核对与整批判断不一致。逐帧路径按先后逐帧核对，对一帧依次查：匹配多条规则、DBC不认识或帧长不符、帧型与定义不符；第一处不符就报错。这里整批算出每帧哪一项不符，取先后最早的一帧报它的第一项。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:663`](../../../src/chronaxis/results/direct_rebuild.py#L663)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_group_codes"></a>
### `DirectRebuild._group_codes`

给[start, stop)这段行里的每一帧编上报文身份的组号。

```python
DirectRebuild._group_codes(start: int, stop: int, heads: dict, known: dict, identities: list) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|int|是|无|位置或关键字。start为要编组号的这段行在收集表里的起始行号（含）|
|`stop`|int|是|无|位置或关键字。stop为这段行的终止行号（不含）|
|`heads`|dict|是|无|位置或关键字。heads为已经编号的（通道、规则、CAN FD、方向）组合（合成数 → 位置），新组合追加进去|
|`known`|dict|是|无|位置或关键字。known为已经编号的身份（合成数 → 组号），新身份追加进去|
|`identities`|list|是|无|位置或关键字。identities为各组号的身份tuple（与逐帧路径的分组身份相同：规则位置或-1、通道的JSON文字、ID、扩展、FD、方向），     新身份追加进去。|

#### 返回说明

int64组号数组。

#### 异常说明

无。身份合成一个64位数：先把（通道、规则序号加1、是否CAN FD、是否接收）合成一个数，在本段里去重后换成它在heads里的位置（不同的这种组合极少），再左移32位并上ID（连同扩展标志）；本段再去重一次，新的合成数编新组号。通道左移18位、规则序号加1左移2位（规则序号为int16，加1后不超过16位），合起来不超过50位。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_rebuild.py:703`](../../../src/chronaxis/results/direct_rebuild.py#L703)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_rebuild"></a>
### `DirectRebuild._rebuild`

对[low, high)这段行（一份导出范围内收集到的帧）分组并逐组重建。

```python
DirectRebuild._rebuild(low: int, high: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low`|int|是|无|位置或关键字。low为这份导出范围内收集到的帧在收集表里的起始行号（含）|
|`high`|int|是|无|位置或关键字。high为它们的终止行号（不含）。|

#### 返回说明

None。

#### 异常说明

ValueError为重建计算报错；DirectExportUnsupported为解码报错或内存预算不够；取消回调的异常原样传出。先按报文身份（规则、通道、ID连同扩展标志、CAN FD、方向）分组，组内按归并先后（即分析时间、归并先后）；未知报文的规则为-1。分组不对全部行排序：第一遍逐段编组号并数出各组的帧数，按身份排好各组、定下各组在行号表里的起点；第二遍逐段把行号按组放进行号表（同组的行保持原来的先后）。行号表每行4字节（行数超过int32时8字节），先预约再建。各组按身份排先后，与逐帧路径相同，几组都报错时先报的是同一组。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:741`](../../../src/chronaxis/results/direct_rebuild.py#L741)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_rows"></a>
### `DirectRebuild._rows`

逐个交出行号；每次只把一小段转成Python整数，不为整组建列表。

```python
DirectRebuild._rows(rows: np.ndarray)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。rows为行号数组。|

#### 返回说明

生成器（int）。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_rebuild.py:784`](../../../src/chronaxis/results/direct_rebuild.py#L784)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_unknown_samples"></a>
### `DirectRebuild._unknown_samples`

把收集表里一个未知报文身份的若干行依次还原成样本（未知报文取最近邻时）。

```python
DirectRebuild._unknown_samples(rows: np.ndarray)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。rows为行号数组（已按分析时间、归并先后排好）。|

#### 返回说明

生成器，逐个交出FrameSample：原帧与导出时钟，不解码，没有物理值与复用布局，known为False——与逐帧路径交给重建的未知报文相同。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_rebuild.py:789`](../../../src/chronaxis/results/direct_rebuild.py#L789)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_samples"></a>
### `DirectRebuild._samples`

把收集表里一个报文身份的若干行依次还原成样本。

```python
DirectRebuild._samples(rows: np.ndarray, slot: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。rows为行号数组（已按分析时间、归并先后排好）|
|`slot`|int|是|无|位置或关键字。slot为规则在patchers里的位置。|

#### 返回说明

生成器，逐个交出FrameSample。

#### 异常说明

DirectExportUnsupported为cantools解码报错（交逐帧路径）；改写器核对帧型的原错误。每个样本的字段与逐帧读取交给重建的相同：原帧、连续量与复用选择器的物理值、选择器的原始码。

源码：[`src/chronaxis/results/direct_rebuild.py:803`](../../../src/chronaxis/results/direct_rebuild.py#L803)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_drained"></a>
### `DirectRebuild._drained`

把生成帧的一列存放块接成恰好count项的数组，接好就放掉这些块。

```python
DirectRebuild._drained(blocks: list, count: int, dtype: type) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`blocks`|list|是|无|位置或关键字。blocks为存放块列表（取完后清空）|
|`count`|int|是|无|位置或关键字。count为项数|
|`dtype`|type|是|无|位置或关键字。dtype为元素类型。|

#### 返回说明

新数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_rebuild.py:827`](../../../src/chronaxis/results/direct_rebuild.py#L827)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_finish"></a>
### `DirectRebuild._finish`

把这份范围的生成帧整理成按写出先后排列的列。

```python
DirectRebuild._finish() -> GeneratedFrames
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

GeneratedFrames。

#### 异常说明

DirectExportUnsupported为内存预算不够。写出的先后：按网格时刻；同一时刻按所依据原帧的归并先后（逐帧路径的排序键相同）。各组的生成帧交错，一般要排一次序。临时字节：存放块之外，接列、排序与取回原帧字段时同时存在的数组每帧最多再多_FINISH_COST字节；有CAN FD帧时另有special列。

返回类型：[GeneratedFrames](chronaxis.results.direct_rebuild.md#api-GeneratedFrames)。

源码：[`src/chronaxis/results/direct_rebuild.py:838`](../../../src/chronaxis/results/direct_rebuild.py#L838)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-_drop_output"></a>
### `DirectRebuild._drop_output`

放掉生成帧的存放块。

```python
DirectRebuild._drop_output() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:879`](../../../src/chronaxis/results/direct_rebuild.py#L879)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-run"></a>
### `DirectRebuild.run`

为一份导出范围算出生成帧。

```python
DirectRebuild.run(interval: Interval, include_end: bool) -> GeneratedFrames
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`interval`|[Interval](chronaxis.core.models.md#api-Interval)|是|无|位置或关键字。interval为导出范围（分析时间，含起点不含终点）|
|`include_end`|bool|是|无|位置或关键字。include_end为整会话导出写到最后一条记录时为True     （网格仍不含终点|

#### 返回说明

GeneratedFrames。

#### 异常说明

ValueError为范围内的帧不符合重建要求（见_check）或重建计算报错（与逐帧路径相同）；DirectExportUnsupported为解码报错或内存预算不够；取消回调的异常原样传出。

返回类型：[GeneratedFrames](chronaxis.results.direct_rebuild.md#api-GeneratedFrames)。

源码：[`src/chronaxis/results/direct_rebuild.py:883`](../../../src/chronaxis/results/direct_rebuild.py#L883)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DirectRebuild-close"></a>
### `DirectRebuild.close`

关闭各规则的改写器并归还预约。

```python
DirectRebuild.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭或退款的原错误，可再次调用。

返回类型：None。

源码：[`src/chronaxis/results/direct_rebuild.py:917`](../../../src/chronaxis/results/direct_rebuild.py#L917)（行号对应 Chronaxis 0.7.0 源码）。
