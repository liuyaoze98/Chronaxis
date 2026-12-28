# `chronaxis.sources.mdf_can`

从MDF 4的总线记录里整批读CAN帧（MF4-01/A4）。

职责: 认出哪些通道组是CAN的数据帧、远程帧、错误帧；把各组整批变成统一的列；几组按时间合成一路；说明文件里还有哪些没有读的总线记录。
输入: MDF4File。输出: CANPart（走过的帧的时刻与要的那些帧，见CANFrames），时间是距文件开始时刻的整数纳秒，按时间不减；同一时刻按组在文件里的先后、组内的先后。
流程: CANGroups找组→每个数据组一条流→各流按“已经读到的时刻”推进，早于所有流进度的帧才交出→合并。
约束: 字段名按ASAM总线记录的规定（CAN_DataFrame.ID等）。没有写的字段：方向当作接收，FD标志当作经典CAN；通道号见CANGroups。
    经典帧的数据长度须等于min(DLC, 8)，CAN FD帧须等于DLC对应的长度，不符就报错。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[MasterClock](chronaxis.sources.mdf_values.md#api-MasterClock)、[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)

## 对象导航

|对象|用途|
|---|---|
|[`CANFrames`](#api-CANFrames)|一批CAN帧，按先后排列，各数组长度相同。|
|[`CANFrames.__init__`](#api-CANFrames-__init__)|收下各列，不复制；含义与类型见类说明。|
|[`CANFrames.__len__`](#api-CANFrames-__len__)|帧数。|
|[`CANFrames.nbytes`](#api-CANFrames-nbytes)|各列占的内存。|
|[`CANFrames.take`](#api-CANFrames-take)|取其中若干帧。|
|[`CANFrames.concatenate`](#api-CANFrames-concatenate)|首尾相接，数据宽度取最宽的。|
|[`CANPart`](#api-CANPart)|走过的一段帧与其中要的那些。|
|[`CANPart.__init__`](#api-CANPart-__init__)||
|[`CANPart.__len__`](#api-CANPart-__len__)|走过的帧数，含不要的。|
|[`CANPart.nbytes`](#api-CANPart-nbytes)|占的内存。|
|[`CANPart.split`](#api-CANPart-split)|分成前后两段。|
|[`CANPart.merge`](#api-CANPart-merge)|几段合成按时间先后的一段；同一时刻的按给出的先后。|
|[`can_kind`](#api-can_kind)|一个通道组里是哪种CAN帧。|
|[`CANGroups`](#api-CANGroups)|文件里的CAN记录。|
|[`CANGroups.__init__`](#api-CANGroups-__init__)|找出各组。|
|[`CANGroups.frames`](#api-CANGroups-frames)|按时间先后交出全部CAN帧。|
|[`CANGroups.parts`](#api-CANGroups-parts)|按时间先后走过全部CAN帧，只取要的那些的内容。|
|[`CANGroups.edges`](#api-CANGroups-edges)|只读各组的第一条与最后一条，得到全部CAN帧的最早与最晚时刻。|
|[`CANGroups.missing_channel`](#api-CANGroups-missing_channel)|文件没有写通道号时用几号。|
|[`_Stream`](#api-_Stream)|一个数据组里的CAN帧，一趟读完。|
|[`_Stream.__init__`](#api-_Stream-__init__)||
|[`_Stream.pull`](#api-_Stream-pull)|再读一段。|
|[`_Stream.held`](#api-_Stream-held)|还没交出的帧占的内存。|
|[`_Stream.take`](#api-_Stream-take)|取走早于某时刻的帧。|
|[`_GroupFields`](#api-_GroupFields)|一个CAN通道组的各字段在记录里的位置。variable为要另外取内容的变长通道（数据字节存成变长时才有）。|
|[`_GroupFields.__init__`](#api-_GroupFields-__init__)||
|[`_GroupFields._number`](#api-_GroupFields-_number)|取一个整数字段。|
|[`_GroupFields.part`](#api-_GroupFields-part)|把一批记录变成CAN帧。|
|[`_GroupFields._content`](#api-_GroupFields-_content)|取数据字节。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from collections.abc import Callable, Iterator
from ..results.budget import _release_owned_ram, _reserve_owned_ram
from ..results.direct_frames import EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE, stacked_data
from .mdf_blocks import BUS_CAN, BUS_EVENT, MLSD, VLSD, VLSD_GROUP, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock
from .mdf_records import read_groups
from .mdf_values import MasterClock, invalid_rows, raw_numbers
```

</details>

<a id="api-CANFrames"></a>
## `CANFrames`

一批CAN帧，按先后排列，各数组长度相同。

stamp_ns为距文件开始时刻的纳秒（int64）；kind为帧型（KIND_*，uint8）；channel为通道号（从1起，uint32）；identifier为报文ID，最高位为
扩展帧标志（uint32）；flags为FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC、FLAG_BRS、FLAG_ESI的组合（uint8）；dlc为DLC编码、
length为数据字节数（uint8）；data形状为(帧数, 宽度)，宽度至少8、按最长的一帧取，用不到的字节为0。

```python
CANFrames(stamp_ns: np.ndarray, kind: np.ndarray, channel: np.ndarray, identifier: np.ndarray, flags: np.ndarray, dlc: np.ndarray, length: np.ndarray, data: np.ndarray) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('stamp_ns', 'kind', 'channel', 'identifier', 'flags', 'dlc', 'length', 'data')|仅接受这些属性，含义见类说明。|

源码：[`src/chronaxis/sources/mdf_can.py:26`](../../../src/chronaxis/sources/mdf_can.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFrames-__init__"></a>
### `CANFrames.__init__`

收下各列，不复制；含义与类型见类说明。

```python
CANFrames.__init__(stamp_ns: np.ndarray, kind: np.ndarray, channel: np.ndarray, identifier: np.ndarray, flags: np.ndarray, dlc: np.ndarray, length: np.ndarray, data: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。时刻；kind (np.ndarray): 帧型；channel (np.ndarray): 通道号；identifier (np.ndarray): 报文ID；|
|`kind`|np.ndarray|是|无|位置或关键字。kind (np.ndarray): 帧型|
|`channel`|np.ndarray|是|无|位置或关键字。channel (np.ndarray): 通道号|
|`identifier`|np.ndarray|是|无|位置或关键字。identifier (np.ndarray): 报文ID|
|`flags`|np.ndarray|是|无|位置或关键字。标志；dlc (np.ndarray): DLC编码；length (np.ndarray): 数据字节数；data (np.ndarray): 数据字节矩阵。|
|`dlc`|np.ndarray|是|无|位置或关键字。dlc (np.ndarray): DLC编码|
|`length`|np.ndarray|是|无|位置或关键字。length (np.ndarray): 数据字节数|
|`data`|np.ndarray|是|无|位置或关键字。data (np.ndarray): 数据字节矩阵。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:36`](../../../src/chronaxis/sources/mdf_can.py#L36)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFrames-__len__"></a>
### `CANFrames.__len__`

帧数。

```python
CANFrames.__len__() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:46`](../../../src/chronaxis/sources/mdf_can.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFrames-nbytes"></a>
### `CANFrames.nbytes`

各列占的内存。

```python
CANFrames.nbytes: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

字节数。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:51`](../../../src/chronaxis/sources/mdf_can.py#L51)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFrames-take"></a>
### `CANFrames.take`

取其中若干帧。

```python
CANFrames.take(selection: 'slice | np.ndarray') -> 'CANFrames'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selection`|slice &#124; np.ndarray|是|无|位置或关键字。切片、布尔或下标数组。|

#### 返回说明

CANFrames。

#### 异常说明

无。

返回类型：[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)。

源码：[`src/chronaxis/sources/mdf_can.py:55`](../../../src/chronaxis/sources/mdf_can.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFrames-concatenate"></a>
### `CANFrames.concatenate`

首尾相接，数据宽度取最宽的。

```python
CANFrames.concatenate(parts: list) -> 'CANFrames'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list|是|无|位置或关键字。CANFrames列表，至少一个。|

#### 返回说明

CANFrames。

#### 异常说明

无。

返回类型：[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)。

源码：[`src/chronaxis/sources/mdf_can.py:60`](../../../src/chronaxis/sources/mdf_can.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart"></a>
## `CANPart`

走过的一段帧与其中要的那些。

stamp_ns为这一段全部帧的时刻，按先后；rows为要的帧在这一段里是第几条（从0起，升序）；frames为要的帧（CANFrames，与rows一一对应）。

```python
CANPart(stamp_ns: np.ndarray, rows: np.ndarray, frames: CANFrames) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('stamp_ns', 'rows', 'frames')|仅接受这些属性，含义见类说明。|

源码：[`src/chronaxis/sources/mdf_can.py:67`](../../../src/chronaxis/sources/mdf_can.py#L67)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart-__init__"></a>
### `CANPart.__init__`



```python
CANPart.__init__(stamp_ns: np.ndarray, rows: np.ndarray, frames: CANFrames) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。全部帧的时刻；rows (np.ndarray): 要的帧是第几条；frames (CANFrames): 要的帧。|
|`rows`|np.ndarray|是|无|位置或关键字。rows (np.ndarray): 要的帧是第几条|
|`frames`|[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)|是|无|位置或关键字。frames (CANFrames): 要的帧。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:75`](../../../src/chronaxis/sources/mdf_can.py#L75)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart-__len__"></a>
### `CANPart.__len__`

走过的帧数，含不要的。

```python
CANPart.__len__() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:79`](../../../src/chronaxis/sources/mdf_can.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart-nbytes"></a>
### `CANPart.nbytes`

占的内存。

```python
CANPart.nbytes: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

字节数。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:84`](../../../src/chronaxis/sources/mdf_can.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart-split"></a>
### `CANPart.split`

分成前后两段。

```python
CANPart.split(count: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。前一段走过几帧。|

#### 返回说明

(前一段, 后一段)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_can.py:88`](../../../src/chronaxis/sources/mdf_can.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANPart-merge"></a>
### `CANPart.merge`

几段合成按时间先后的一段；同一时刻的按给出的先后。

```python
CANPart.merge(parts: list) -> 'CANPart'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list|是|无|位置或关键字。CANPart列表，至少一个，各自已按时间排好。|

#### 返回说明

CANPart。

#### 异常说明

无。

返回类型：[CANPart](chronaxis.sources.mdf_can.md#api-CANPart)。

源码：[`src/chronaxis/sources/mdf_can.py:95`](../../../src/chronaxis/sources/mdf_can.py#L95)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-can_kind"></a>
## `can_kind`

一个通道组里是哪种CAN帧。

```python
can_kind(file: MDF4File, group: MDFGroup) -> 'int | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件与通道组。|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。file (MDF4File)、group (MDFGroup): 文件与通道组。|

### 返回说明

帧型KIND_*；不是CAN帧时为None。

### 异常说明

MDFError为文件损坏。

返回类型：int &#124; None。

源码：[`src/chronaxis/sources/mdf_can.py:113`](../../../src/chronaxis/sources/mdf_can.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups"></a>
## `CANGroups`

文件里的CAN记录。

字段: groups为[(MDFDataGroup, MDFGroup, 帧型)]，按文件先后；others为没有读的总线记录，{名字: 记录数}（LIN、FlexRay、CAN过载帧等）。
通道号: 取文件里的BusChannel。没有写（没有这个字段或全是0）时，只有一路CAN就算通道1；有几路就报错并列出各组名。

```python
CANGroups(file: MDF4File) -> None
```


源码：[`src/chronaxis/sources/mdf_can.py:118`](../../../src/chronaxis/sources/mdf_can.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups-__init__"></a>
### `CANGroups.__init__`

找出各组。

```python
CANGroups.__init__(file: MDF4File) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。打开的文件。|

#### 返回说明

None。

#### 异常说明

MDFError为没有CAN记录，或分不清通道。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:125`](../../../src/chronaxis/sources/mdf_can.py#L125)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups-frames"></a>
### `CANGroups.frames`

按时间先后交出全部CAN帧。

```python
CANGroups.frames() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANFrames的迭代器。

#### 异常说明

见parts。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_can.py:147`](../../../src/chronaxis/sources/mdf_can.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups-parts"></a>
### `CANGroups.parts`

按时间先后走过全部CAN帧，只取要的那些的内容。

```python
CANGroups.parts(pick: 'Callable | None'=None) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pick`|Callable &#124; None|否|None|位置或关键字。输入含扩展标志的ID与通道两个数组，返回要哪些帧的布尔数组；None为全要。不要的帧只计数与核对时间先后，不看长度、DLC与数据。|

#### 返回说明

CANPart的迭代器。

#### 异常说明

MDFError为字段或时间不对；其余见read_groups。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_can.py:152`](../../../src/chronaxis/sources/mdf_can.py#L152)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups-edges"></a>
### `CANGroups.edges`

只读各组的第一条与最后一条，得到全部CAN帧的最早与最晚时刻。

```python
CANGroups.edges() -> 'tuple | None'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(最早, 最晚)，距开始时刻的纳秒；没有帧时是(None, None)。几种记录混写、记录数没有写的文件要读完才知道，返回None。

#### 异常说明

MDFError为时间通道不对或记录缺失。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/sources/mdf_can.py:184`](../../../src/chronaxis/sources/mdf_can.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANGroups-missing_channel"></a>
### `CANGroups.missing_channel`

文件没有写通道号时用几号。

```python
CANGroups.missing_channel() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

1。

#### 异常说明

MDFError为有几路CAN，分不清。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:199`](../../../src/chronaxis/sources/mdf_can.py#L199)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Stream"></a>
## `_Stream`

一个数据组里的CAN帧，一趟读完。

状态: horizon为以后来的帧不会早于的时刻；done为读完；_parts为读到、还没交出的(组序号, CANPart)。只有一组时horizon就是读到的最后一帧；
几组混写时，少见的那组（例如错误帧）下一条在哪里不知道，按“混写的记录大致按时间先后”取已见的最晚时刻减去_SLACK_NS，来得更晚就报错。

```python
_Stream(owner: CANGroups, item: MDFDataGroup, wanted: list, pick: 'Callable | None') -> None
```


源码：[`src/chronaxis/sources/mdf_can.py:207`](../../../src/chronaxis/sources/mdf_can.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Stream-__init__"></a>
### `_Stream.__init__`



```python
_Stream.__init__(owner: CANGroups, item: MDFDataGroup, wanted: list, pick: 'Callable | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[CANGroups](chronaxis.sources.mdf_can.md#api-CANGroups)|是|无|位置或关键字。所属；item (MDFDataGroup): 数据组；wanted (list): [(MDFGroup, 帧型)]；pick (Callable &#124; None): 见CANGroups.parts。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组|
|`wanted`|list|是|无|位置或关键字。wanted (list): [(MDFGroup, 帧型)]|
|`pick`|Callable &#124; None|是|无|位置或关键字。pick (Callable &#124; None): 见CANGroups.parts。|

#### 返回说明

None。

#### 异常说明

见_GroupFields。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:214`](../../../src/chronaxis/sources/mdf_can.py#L214)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Stream-pull"></a>
### `_Stream.pull`

再读一段。

```python
_Stream.pull(handed: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handed`|int|是|无|位置或关键字。早于这个时刻的帧已经交出。|

#### 返回说明

None。

#### 异常说明

MDFError为时间倒退。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:222`](../../../src/chronaxis/sources/mdf_can.py#L222)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Stream-held"></a>
### `_Stream.held`

还没交出的帧占的内存。

```python
_Stream.held: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

字节数。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_can.py:248`](../../../src/chronaxis/sources/mdf_can.py#L248)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Stream-take"></a>
### `_Stream.take`

取走早于某时刻的帧。

```python
_Stream.take(frontier: 'int | None') -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frontier`|int &#124; None|是|无|位置或关键字。时刻，None为全部。|

#### 返回说明

[(组序号, CANPart)]，同一组的按先后。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_can.py:252`](../../../src/chronaxis/sources/mdf_can.py#L252)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupFields"></a>
## `_GroupFields`

一个CAN通道组的各字段在记录里的位置。variable为要另外取内容的变长通道（数据字节存成变长时才有）。

```python
_GroupFields(owner: CANGroups, item: MDFDataGroup, group: MDFGroup, kind: int) -> None
```


源码：[`src/chronaxis/sources/mdf_can.py:269`](../../../src/chronaxis/sources/mdf_can.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupFields-__init__"></a>
### `_GroupFields.__init__`



```python
_GroupFields.__init__(owner: CANGroups, item: MDFDataGroup, group: MDFGroup, kind: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[CANGroups](chronaxis.sources.mdf_can.md#api-CANGroups)|是|无|位置或关键字。所属；item (MDFDataGroup): 数据组；group (MDFGroup): 通道组；kind (int): 帧型。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。group (MDFGroup): 通道组|
|`kind`|int|是|无|位置或关键字。kind (int): 帧型。|

#### 返回说明

None。

#### 异常说明

MDFError为缺时间、ID或数据，数据字节的写法不认识。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_can.py:272`](../../../src/chronaxis/sources/mdf_can.py#L272)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupFields-_number"></a>
### `_GroupFields._number`

取一个整数字段。

```python
_GroupFields._number(block: RecordBlock, name: str, dtype: type, default: 'int | None'=0) -> 'np.ndarray | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；name (str): 字段名；dtype (type): 结果类型；default (int &#124; None): 没有这个字段时的值。|
|`name`|str|是|无|位置或关键字。name (str): 字段名|
|`dtype`|type|是|无|位置或关键字。dtype (type): 结果类型|
|`default`|int &#124; None|否|0|位置或关键字。default (int &#124; None): 没有这个字段时的值。|

#### 返回说明

数组；没有字段且default为None时为None。

#### 异常说明

MDFError为不是整数、必需的字段标着无效。

返回类型：np.ndarray &#124; None。

源码：[`src/chronaxis/sources/mdf_can.py:293`](../../../src/chronaxis/sources/mdf_can.py#L293)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupFields-part"></a>
### `_GroupFields.part`

把一批记录变成CAN帧。

```python
_GroupFields.part(block: RecordBlock, values: dict, seen: int, pick: 'Callable | None') -> CANPart
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；values (dict): 变长数据，见read_groups；seen (int): 这组前面已有几条，报错用；|
|`values`|dict|是|无|位置或关键字。values (dict): 变长数据，见read_groups|
|`seen`|int|是|无|位置或关键字。seen (int): 这组前面已有几条，报错用|
|`pick`|Callable &#124; None|是|无|位置或关键字。见CANGroups.parts。|

#### 返回说明

CANPart。

#### 异常说明

MDFError为ID超出范围、长度不对、分不清通道。

返回类型：[CANPart](chronaxis.sources.mdf_can.md#api-CANPart)。

源码：[`src/chronaxis/sources/mdf_can.py:309`](../../../src/chronaxis/sources/mdf_can.py#L309)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupFields-_content"></a>
### `_GroupFields._content`

取数据字节。

```python
_GroupFields._content(block: RecordBlock, values: dict, dlc: 'np.ndarray | None') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；values (dict): 变长数据；dlc (np.ndarray &#124; None): 各帧的DLC编码，文件里没有时为None。|
|`values`|dict|是|无|位置或关键字。values (dict): 变长数据|
|`dlc`|np.ndarray &#124; None|是|无|位置或关键字。dlc (np.ndarray &#124; None): 各帧的DLC编码，文件里没有时为None。|

#### 返回说明

(uint8矩阵，宽度至少8；int64长度)。

#### 异常说明

MDFError为长度超过存放的宽度。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_can.py:359`](../../../src/chronaxis/sources/mdf_can.py#L359)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-171"></a>
### 第171行匿名函数

```python
lambda item: item[0]
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-175"></a>
### 第175行匿名函数

```python
lambda stream: stream.horizon
```

|参数|含义|返回/异常|
|---|---|---|
|`stream`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
