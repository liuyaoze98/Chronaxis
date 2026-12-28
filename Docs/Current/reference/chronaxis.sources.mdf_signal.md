# `chronaxis.sources.mdf_signal`

从MDF 2、3、4文件里取测量信号，按时间归并成信号批次（MF4-01/C）。

职责: 按组名与通道名找到通道；一次打开按先后读几个文件；只取用到的组与通道；换算成物理数值或状态文字；把不同时间轴的组按时间归并，
    交出现有的SignalBatch，后面的规则、计算与窗口全部照用。
输入: MDFSignalSpec、信号定义。输出: SignalBatch的迭代器；list_groups给inspect列出组与通道。
流程: 打开→找通道→各数据组逐块读→换算与归一化→时间都已到齐的部分按时间先后切成批次交出。
时间: 坐标与报文来源can_mdf相同（见mdf模块），所以同一次测量的报文与信号可以放在一起分析；几个文件按开始时刻排先后，时间不能重叠。
约束: 不逐个样本建对象；内存按在手的数据预约。不带时间通道的组不能用。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BatchValidator](chronaxis.sources.protocol.md#api-BatchValidator)、[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)、[MasterClock](chronaxis.sources.mdf_values.md#api-MasterClock)、[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[QualityFlag](chronaxis.core.types.md#api-QualityFlag)、[ReadRequest](chronaxis.sources.models.md#api-ReadRequest)、[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[SignalBatch](chronaxis.sources.models.md#api-SignalBatch)、[SignalDType](chronaxis.core.types.md#api-SignalDType)、[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)、[SignalSeries](chronaxis.sources.models.md#api-SignalSeries)、[SourceCapabilities](chronaxis.sources.models.md#api-SourceCapabilities)、[SourceClosedError](chronaxis.sources.protocol.md#api-SourceClosedError)、[SourceDescription](chronaxis.sources.models.md#api-SourceDescription)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)、[SourceRef](chronaxis.core.models.md#api-SourceRef)、[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)

## 对象导航

|对象|用途|
|---|---|
|[`FoundChannel`](#api-FoundChannel)|找到的通道。item、group为所在的数据组与通道组；channel为通道；rule为换算。|
|[`flat_channels`](#api-flat_channels)|一个组的全部通道，结构通道的下级也列出。|
|[`ChannelIndex`](#api-ChannelIndex)|按名字找通道；一个打开的文件用一个，各组的通道只列一遍。状态: _by_name为通道名→[(数据组, 组, 通道)]，第一次不写组名地找时建立。|
|[`ChannelIndex.__init__`](#api-ChannelIndex-__init__)||
|[`ChannelIndex._pairs`](#api-ChannelIndex-_pairs)|有记录的各组。|
|[`ChannelIndex._names`](#api-ChannelIndex-_names)|列出这些组的通道。|
|[`ChannelIndex.find`](#api-ChannelIndex-find)|找一个通道。|
|[`_label`](#api-_label)|组的叫法。|
|[`_few`](#api-_few)|最多列十个名字。|
|[`_Column`](#api-_Column)|一个信号在一个文件里怎样取。definition为信号定义；found为通道；normalizer为整列归一化器；plain为True时整数原样就是结果。|
|[`_Column.__init__`](#api-_Column-__init__)||
|[`_Column._fits`](#api-_Column-_fits)|一批原始值能不能原样放进声明的整数类型。|
|[`_Column.take`](#api-_Column-take)|取一批记录的值。|
|[`_Lane`](#api-_Lane)|一个通道组里要取的信号，与已经读到、还没有交出的部分。|
|[`_Lane.__init__`](#api-_Lane-__init__)||
|[`_Lane.add`](#api-_Lane-add)|收下一批记录。|
|[`_Lane.release`](#api-_Lane-release)|取出时间早于某个时刻的样本。|
|[`_cut`](#api-_cut)|取一段样本。|
|[`MDFSignalAdapter`](#api-MDFSignalAdapter)|测量信号来源的读取器，用法与信号表的相同：iter_batches给出一次读取，用完close。状态: closed为已关闭；reads为还开着的读取。|
|[`MDFSignalAdapter.__init__`](#api-MDFSignalAdapter-__init__)||
|[`MDFSignalAdapter.describe`](#api-MDFSignalAdapter-describe)|来源说明。|
|[`MDFSignalAdapter.iter_batches`](#api-MDFSignalAdapter-iter_batches)|开始一次读取。|
|[`MDFSignalAdapter._ensure_open`](#api-MDFSignalAdapter-_ensure_open)||
|[`MDFSignalAdapter.close`](#api-MDFSignalAdapter-close)|关闭还开着的读取；可以重复调用。|
|[`MDFSignalRead`](#api-MDFSignalRead)|一次读取，逐个交出SignalBatch。状态: closed为已关闭；observed_start为第一个样本的时刻；notes为要告诉用户的事（英文句子）。|
|[`MDFSignalRead.__init__`](#api-MDFSignalRead-__init__)||
|[`MDFSignalRead.__iter__`](#api-MDFSignalRead-__iter__)||
|[`MDFSignalRead.__next__`](#api-MDFSignalRead-__next__)|下一批。|
|[`MDFSignalRead.close`](#api-MDFSignalRead-close)|关闭文件，退还额度；可以重复调用。|
|[`MDFSignalRead._close_file`](#api-MDFSignalRead-_close_file)||
|[`MDFSignalRead._open`](#api-MDFSignalRead-_open)|打开一个文件。|
|[`MDFSignalRead._ordered`](#api-MDFSignalRead-_ordered)|各文件与它的开始时刻的分析坐标，按先后。|
|[`MDFSignalRead._iterate`](#api-MDFSignalRead-_iterate)|依次读各个文件。|
|[`MDFSignalRead._lanes`](#api-MDFSignalRead-_lanes)|在当前文件里找到各个信号，按通道组归到一起；没有信号时取全部有时间通道的组。|
|[`MDFSignalRead._released`](#api-MDFSignalRead-_released)|读当前文件，时间到齐的部分就交出。|
|[`MDFSignalRead._cut`](#api-MDFSignalRead-_cut)|把一段到齐的样本切成批次。|
|[`MDFSignalRead._batch`](#api-MDFSignalRead-_batch)|做成一批并校验。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from ..core.binding import SignalDefinition
from ..core.models import SourceRef
from ..core.numeric_numpy import DTYPES, NumericArray
from ..core.types import QualityFlag, SignalDType
from ..core.validation import require_identifier
from ..results.budget import ResourceBudget, _release_owned_ram, _reserve_owned_ram
from ..timebase.conversion import checked_add_ns
from .descriptions import describe_fields, source_timebase_identity
from .mdf import file_clock
from .mdf3_blocks import open_mdf
from .mdf_blocks import MASTER, VIRTUAL_MASTER, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock, VLSD_GROUP
from .mdf_records import read_groups
from .mdf_rules import ValueRule, value_rule
from .mdf_spec import MDFField, MDFSignalSpec
from .mdf_values import MasterClock, invalid_rows, raw_numbers, raw_texts
from .models import ReadRequest, SignalBatch, SignalSeries, SourceCapabilities, SourceDescription
from .protocol import BatchValidator, SourceClosedError, SourceReadError
```

</details>

<a id="api-FoundChannel"></a>
## `FoundChannel`

找到的通道。item、group为所在的数据组与通道组；channel为通道；rule为换算。

```python
class FoundChannel
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|所在的数据组。|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|所在的通道组。|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|通道。|
|`rule`|[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)|是|无|怎样换算。|

源码：[`src/chronaxis/sources/mdf_signal.py:41`](../../../src/chronaxis/sources/mdf_signal.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-flat_channels"></a>
## `flat_channels`

一个组的全部通道，结构通道的下级也列出。

```python
flat_channels(file: MDF4File, group: MDFGroup) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件与组。|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。file (MDF4File)、group (MDFGroup): 文件与组。|

### 返回说明

MDFChannel的迭代器。

### 异常说明

MDFError。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_signal.py:49`](../../../src/chronaxis/sources/mdf_signal.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChannelIndex"></a>
## `ChannelIndex`

按名字找通道；一个打开的文件用一个，各组的通道只列一遍。状态: _by_name为通道名→[(数据组, 组, 通道)]，第一次不写组名地找时建立。

```python
ChannelIndex(file: MDF4File) -> None
```


源码：[`src/chronaxis/sources/mdf_signal.py:58`](../../../src/chronaxis/sources/mdf_signal.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChannelIndex-__init__"></a>
### `ChannelIndex.__init__`



```python
ChannelIndex.__init__(file: MDF4File) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。打开的文件。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:61`](../../../src/chronaxis/sources/mdf_signal.py#L61)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChannelIndex-_pairs"></a>
### `ChannelIndex._pairs`

有记录的各组。

```python
ChannelIndex._pairs() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[(数据组, 组)]。

#### 异常说明

MDFError。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_signal.py:65`](../../../src/chronaxis/sources/mdf_signal.py#L65)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChannelIndex-_names"></a>
### `ChannelIndex._names`

列出这些组的通道。

```python
ChannelIndex._names(pairs: list) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|list|是|无|位置或关键字。见_pairs。|

#### 返回说明

通道名→[(数据组, 组, 通道)]。

#### 异常说明

MDFError。

返回类型：dict。

源码：[`src/chronaxis/sources/mdf_signal.py:69`](../../../src/chronaxis/sources/mdf_signal.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChannelIndex-find"></a>
### `ChannelIndex.find`

找一个通道。

```python
ChannelIndex.find(field: MDFField) -> FoundChannel
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)|是|无|位置或关键字。要找的。|

#### 返回说明

FoundChannel。

#### 异常说明

MDFError为没有这个组或通道（列出相近的名字）、几个组里都有却没写是哪一组、换算不支持。

返回类型：[FoundChannel](chronaxis.sources.mdf_signal.md#api-FoundChannel)。

源码：[`src/chronaxis/sources/mdf_signal.py:78`](../../../src/chronaxis/sources/mdf_signal.py#L78)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_label"></a>
## `_label`

组的叫法。

```python
_label(group: MDFGroup) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。组。|

### 返回说明

组号，有名字时加名字。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_signal.py:103`](../../../src/chronaxis/sources/mdf_signal.py#L103)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_few"></a>
## `_few`

最多列十个名字。

```python
_few(names: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|list|是|无|位置或关键字。文字。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_signal.py:108`](../../../src/chronaxis/sources/mdf_signal.py#L108)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column"></a>
## `_Column`

一个信号在一个文件里怎样取。definition为信号定义；found为通道；normalizer为整列归一化器；plain为True时整数原样就是结果。

```python
_Column(definition: SignalDefinition, found: FoundChannel, backend: str) -> None
```


源码：[`src/chronaxis/sources/mdf_signal.py:113`](../../../src/chronaxis/sources/mdf_signal.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-__init__"></a>
### `_Column.__init__`



```python
_Column.__init__(definition: SignalDefinition, found: FoundChannel, backend: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)|是|无|位置或关键字。见类说明；backend (str): 'reference'或'numpy'。|
|`found`|[FoundChannel](chronaxis.sources.mdf_signal.md#api-FoundChannel)|是|无|位置或关键字。definition (SignalDefinition)、found (FoundChannel): 见类说明|
|`backend`|str|是|无|位置或关键字。backend (str): 'reference'或'numpy'。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:116`](../../../src/chronaxis/sources/mdf_signal.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-_fits"></a>
### `_Column._fits`

一批原始值能不能原样放进声明的整数类型。

```python
_Column._fits(raw: object) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|object|是|无|位置或关键字。数组或文字列表。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf_signal.py:126`](../../../src/chronaxis/sources/mdf_signal.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-take"></a>
### `_Column.take`

取一批记录的值。

```python
_Column.take(file: MDF4File, block: RecordBlock) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；block (RecordBlock): 记录。|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。block (RecordBlock): 记录。|

#### 返回说明

(有效, 原因, 取值, 原码列或None)。

#### 异常说明

MDFError、归一化的错误。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_signal.py:134`](../../../src/chronaxis/sources/mdf_signal.py#L134)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lane"></a>
## `_Lane`

一个通道组里要取的信号，与已经读到、还没有交出的部分。

columns为_Column，空的表示只看时间；parts为(时间, {信号: 取值})；last为读到的最后时刻；done为读完；row为已经编过的样本序号。

```python
_Lane(file: MDF4File, item: MDFDataGroup, group: MDFGroup, columns: list, row: int) -> None
```


源码：[`src/chronaxis/sources/mdf_signal.py:163`](../../../src/chronaxis/sources/mdf_signal.py#L163)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lane-__init__"></a>
### `_Lane.__init__`



```python
_Lane.__init__(file: MDF4File, item: MDFDataGroup, group: MDFGroup, columns: list, row: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；item (MDFDataGroup): 所在的数据组；group (MDFGroup): 所在的通道组；columns (list): 要取的信号；row (int): 第一个样本的序号。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 所在的数据组|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。group (MDFGroup): 所在的通道组|
|`columns`|list|是|无|位置或关键字。columns (list): 要取的信号|
|`row`|int|是|无|位置或关键字。row (int): 第一个样本的序号。|

#### 返回说明

None。

#### 异常说明

MDFError为没有时间通道。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:169`](../../../src/chronaxis/sources/mdf_signal.py#L169)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lane-add"></a>
### `_Lane.add`

收下一批记录。

```python
_Lane.add(block: RecordBlock, base: int, values: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；base (int): 文件开始时刻的分析坐标；values (bool): False时只要时间。|
|`base`|int|是|无|位置或关键字。base (int): 文件开始时刻的分析坐标|
|`values`|bool|是|无|位置或关键字。values (bool): False时只要时间。|

#### 返回说明

占用的字节数。

#### 异常说明

MDFError为时间倒退。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_signal.py:175`](../../../src/chronaxis/sources/mdf_signal.py#L175)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lane-release"></a>
### `_Lane.release`

取出时间早于某个时刻的样本。

```python
_Lane.release(before: 'int | None') -> 'tuple | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`before`|int &#124; None|是|无|位置或关键字。时刻（不含），None为全部。|

#### 返回说明

(时间, {信号: 取值}, 第一个样本的序号)；没有时为None。

#### 异常说明

无。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/sources/mdf_signal.py:190`](../../../src/chronaxis/sources/mdf_signal.py#L190)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_cut"></a>
## `_cut`

取一段样本。

```python
_cut(item: tuple, where: slice) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|tuple|是|无|位置或关键字。_Column.take的结果；where (slice): 哪一段。|
|`where`|slice|是|无|位置或关键字。where (slice): 哪一段。|

### 返回说明

同样的四项。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_signal.py:214`](../../../src/chronaxis/sources/mdf_signal.py#L214)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter"></a>
## `MDFSignalAdapter`

测量信号来源的读取器，用法与信号表的相同：iter_batches给出一次读取，用完close。状态: closed为已关闭；reads为还开着的读取。

```python
MDFSignalAdapter(budget: ResourceBudget, spec: MDFSignalSpec, session_id: str, signals: tuple, *, backend: str='numpy', clock_only: tuple=(), retain_original: bool=False, threads: int=1) -> None
```


源码：[`src/chronaxis/sources/mdf_signal.py:219`](../../../src/chronaxis/sources/mdf_signal.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter-__init__"></a>
### `MDFSignalAdapter.__init__`



```python
MDFSignalAdapter.__init__(budget: ResourceBudget, spec: MDFSignalSpec, session_id: str, signals: tuple, *, backend: str='numpy', clock_only: tuple=(), retain_original: bool=False, threads: int=1) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。内存额度；spec (MDFSignalSpec): 声明；session_id (str): 会话；signals (tuple): 信号定义，要属于这个来源；backend (str): 归一化用的后端；|
|`spec`|[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)|是|无|位置或关键字。spec (MDFSignalSpec): 声明|
|`session_id`|str|是|无|位置或关键字。session_id (str): 会话|
|`signals`|tuple|是|无|位置或关键字。signals (tuple): 信号定义，要属于这个来源|
|`backend`|str|否|'numpy'|仅关键字。backend (str): 归一化用的后端|
|`clock_only`|tuple|否|()|仅关键字。只要更新时间的信号名；retain_original (bool): 要不要保留换算前的值，这个来源不提供；threads (int): 用几个线程解压。|
|`retain_original`|bool|否|False|仅关键字。retain_original (bool): 要不要保留换算前的值，这个来源不提供|
|`threads`|int|否|1|仅关键字。threads (int): 用几个线程解压。|

#### 返回说明

None。

#### 异常说明

TypeError、ValueError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:222`](../../../src/chronaxis/sources/mdf_signal.py#L222)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter-describe"></a>
### `MDFSignalAdapter.describe`

来源说明。

```python
MDFSignalAdapter.describe() -> SourceDescription
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

SourceDescription，数据范围要读了才知道。

#### 异常说明

SourceClosedError。

返回类型：[SourceDescription](chronaxis.sources.models.md#api-SourceDescription)。

源码：[`src/chronaxis/sources/mdf_signal.py:236`](../../../src/chronaxis/sources/mdf_signal.py#L236)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter-iter_batches"></a>
### `MDFSignalAdapter.iter_batches`

开始一次读取。

```python
MDFSignalAdapter.iter_batches(request: ReadRequest, *, observe_bounds: bool=False) -> 'MDFSignalRead'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[ReadRequest](chronaxis.sources.models.md#api-ReadRequest)|是|无|位置或关键字。要哪些信号、一批最多多少样本；observe_bounds (bool): 与信号表的写法一致，本来源总是记首末时刻。|
|`observe_bounds`|bool|否|False|仅关键字。observe_bounds (bool): 与信号表的写法一致，本来源总是记首末时刻。|

#### 返回说明

MDFSignalRead。

#### 异常说明

见MDFSignalRead。

返回类型：[MDFSignalRead](chronaxis.sources.mdf_signal.md#api-MDFSignalRead)。

源码：[`src/chronaxis/sources/mdf_signal.py:244`](../../../src/chronaxis/sources/mdf_signal.py#L244)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter-_ensure_open"></a>
### `MDFSignalAdapter._ensure_open`



```python
MDFSignalAdapter._ensure_open() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

SourceClosedError为已关闭。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:253`](../../../src/chronaxis/sources/mdf_signal.py#L253)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalAdapter-close"></a>
### `MDFSignalAdapter.close`

关闭还开着的读取；可以重复调用。

```python
MDFSignalAdapter.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:258`](../../../src/chronaxis/sources/mdf_signal.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead"></a>
## `MDFSignalRead`

一次读取，逐个交出SignalBatch。状态: closed为已关闭；observed_start为第一个样本的时刻；notes为要告诉用户的事（英文句子）。

```python
MDFSignalRead(owner: MDFSignalAdapter, request: ReadRequest) -> None
```


源码：[`src/chronaxis/sources/mdf_signal.py:265`](../../../src/chronaxis/sources/mdf_signal.py#L265)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-__init__"></a>
### `MDFSignalRead.__init__`



```python
MDFSignalRead.__init__(owner: MDFSignalAdapter, request: ReadRequest) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[MDFSignalAdapter](chronaxis.sources.mdf_signal.md#api-MDFSignalAdapter)|是|无|位置或关键字。来源；request (ReadRequest): 请求。|
|`request`|[ReadRequest](chronaxis.sources.models.md#api-ReadRequest)|是|无|位置或关键字。request (ReadRequest): 请求。|

#### 返回说明

None。

#### 异常说明

ValueError为请求了没有的信号。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:268`](../../../src/chronaxis/sources/mdf_signal.py#L268)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-__iter__"></a>
### `MDFSignalRead.__iter__`



```python
MDFSignalRead.__iter__() -> 'MDFSignalRead'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[MDFSignalRead](chronaxis.sources.mdf_signal.md#api-MDFSignalRead)。

源码：[`src/chronaxis/sources/mdf_signal.py:281`](../../../src/chronaxis/sources/mdf_signal.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-__next__"></a>
### `MDFSignalRead.__next__`

下一批。

```python
MDFSignalRead.__next__() -> SignalBatch
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

SignalBatch，最后一批的source_eof为True。

#### 异常说明

StopIteration；SourceReadError、MDFError、额度错误。出错后自动关闭。

返回类型：[SignalBatch](chronaxis.sources.models.md#api-SignalBatch)。

源码：[`src/chronaxis/sources/mdf_signal.py:285`](../../../src/chronaxis/sources/mdf_signal.py#L285)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-close"></a>
### `MDFSignalRead.close`

关闭文件，退还额度；可以重复调用。

```python
MDFSignalRead.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:294`](../../../src/chronaxis/sources/mdf_signal.py#L294)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_close_file"></a>
### `MDFSignalRead._close_file`



```python
MDFSignalRead._close_file() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_signal.py:305`](../../../src/chronaxis/sources/mdf_signal.py#L305)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_open"></a>
### `MDFSignalRead._open`

打开一个文件。

```python
MDFSignalRead._open(path: Path) -> MDF4File
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。路径。|

#### 返回说明

打开的文件。

#### 异常说明

MDFError、OSError。

返回类型：[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)。

源码：[`src/chronaxis/sources/mdf_signal.py:311`](../../../src/chronaxis/sources/mdf_signal.py#L311)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_ordered"></a>
### `MDFSignalRead._ordered`

各文件与它的开始时刻的分析坐标，按先后。

```python
MDFSignalRead._ordered() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[(路径, 坐标)]。

#### 异常说明

MDFError为几个文件里有的没有日期；见file_clock。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_signal.py:317`](../../../src/chronaxis/sources/mdf_signal.py#L317)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_iterate"></a>
### `MDFSignalRead._iterate`

依次读各个文件。

```python
MDFSignalRead._iterate() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

SignalBatch的迭代器。

#### 异常说明

见__next__。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_signal.py:328`](../../../src/chronaxis/sources/mdf_signal.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_lanes"></a>
### `MDFSignalRead._lanes`

在当前文件里找到各个信号，按通道组归到一起；没有信号时取全部有时间通道的组。

```python
MDFSignalRead._lanes(rows: int) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|int|是|无|位置或关键字。前面的文件用到的样本序号。|

#### 返回说明

_Lane列表。

#### 异常说明

MDFError。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_signal.py:350`](../../../src/chronaxis/sources/mdf_signal.py#L350)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_released"></a>
### `MDFSignalRead._released`

读当前文件，时间到齐的部分就交出。

```python
MDFSignalRead._released(lanes: list, base: int) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`lanes`|list|是|无|位置或关键字。各组；base (int): 文件开始时刻的分析坐标。|
|`base`|int|是|无|位置或关键字。base (int): 文件开始时刻的分析坐标。|

#### 返回说明

迭代器，每项([(组, 时间, {信号: 取值}, 起始序号)], 已经到齐的时刻)。

#### 异常说明

MDFError、额度。做法: 每次读最落后的那个数据组；所有没读完的组都读到了的时刻之前，不会再有新样本。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_signal.py:364`](../../../src/chronaxis/sources/mdf_signal.py#L364)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_cut"></a>
### `MDFSignalRead._cut`

把一段到齐的样本切成批次。

```python
MDFSignalRead._cut(released: list, mark: int) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`released`|list|是|无|位置或关键字。见_released。|
|`mark`|int|是|无|位置或关键字。released (list)、mark (int): 见_released。|

#### 返回说明

SignalBatch的迭代器。

#### 异常说明

批次校验错误。各批的样本总数不超过请求的上限；切口按时间先后定，同一时刻的样本可以分在两批，那时进度不越过这个时刻。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_signal.py:398`](../../../src/chronaxis/sources/mdf_signal.py#L398)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalRead-_batch"></a>
### `MDFSignalRead._batch`

做成一批并校验。

```python
MDFSignalRead._batch(pieces: list, mark: int) -> SignalBatch
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pieces`|list|是|无|位置或关键字。[((时间, 信号名, 取值, 起始序号), 哪一段)]；mark (int): 进度。|
|`mark`|int|是|无|位置或关键字。mark (int): 进度。|

#### 返回说明

SignalBatch。

#### 异常说明

SourceReadError为批次不符合约定。

返回类型：[SignalBatch](chronaxis.sources.models.md#api-SignalBatch)。

源码：[`src/chronaxis/sources/mdf_signal.py:429`](../../../src/chronaxis/sources/mdf_signal.py#L429)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-326"></a>
### 第326行匿名函数

```python
lambda item: item[1]
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-377"></a>
### 第377行匿名函数

```python
lambda index: min((-1 << 63 if lane.last is None else lane.last for lane in active[index][1].values()))
```

|参数|含义|返回/异常|
|---|---|---|
|`index`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
