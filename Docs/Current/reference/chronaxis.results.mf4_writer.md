# `chronaxis.results.mf4_writer`

写MF4文件（MDF 4.10）：块、压缩的定长记录组，以及CAN总线记录（MF4-01/B1）。

职责: MF4Output管文件结构：各组记录一边写一边压缩落盘，结束时写组与通道的说明并回填文件头；MF4FrameWriter在它上面写CAN帧，
    方法与BLFContainerWriter相同。写测量信号（decoded_mf4、signal_mf4）也用MF4Output。
输入: 可定位的二进制输出流、内存额度、可选线程池。输出: 已完成、每组单独存放、转置加deflate压缩的文件。
压缩: 记录按字节位置转置后压缩：同一字段的字节挨在一起，时间、报文ID这类变化慢的字节压得很小。各列直接按转置后的样子存放，不先拼成记录再转置。
约束: 时间是整数纳秒加1e-9的线性换算，读回来逐纳秒相同；结束之前文件不完整，由调用方放在暂存目录里，写完才移到正式位置。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)

## 对象导航

|对象|用途|
|---|---|
|[`MF4Field`](#api-MF4Field)|一个通道。name为名字；width为占几个字节；kind为数据类型（UNSIGNED等）；unit为单位；master为True表示时间通道（整数纳秒）；|
|[`_Group`](#api-_Group)|一组定长记录：按列收，攒满一块就交去压缩。|
|[`_Group.__init__`](#api-_Group-__init__)||
|[`_Group.add`](#api-_Group-add)|追加若干条记录。|
|[`_Group.flush`](#api-_Group-flush)|把攒着的记录交去压缩。|
|[`_Group.release`](#api-_Group-release)|退还缓冲的额度。|
|[`MF4Output`](#api-MF4Output)|一个正在写的MF4文件。用法: 构造；group()建组并往组里add；finish()收尾。|
|[`MF4Output.__init__`](#api-MF4Output-__init__)|写入占位的文件头。|
|[`MF4Output._write`](#api-MF4Output-_write)|在文件末尾写一段，补齐到8的倍数。|
|[`MF4Output.block`](#api-MF4Output-block)|写一个块。|
|[`MF4Output.text`](#api-MF4Output-text)|写一段文字，相同的只写一次。|
|[`MF4Output.group`](#api-MF4Output-group)|新建一组记录，参数的细节见_Group。|
|[`MF4Output.pack`](#api-MF4Output-pack)|压缩一块已转置的记录，排队写盘。|
|[`MF4Output._store`](#api-MF4Output-_store)|写出排在最前面的一块。|
|[`MF4Output.close`](#api-MF4Output-close)|放弃或写完后退还全部内存额度；可以重复调用。|
|[`MF4Output.finish`](#api-MF4Output-finish)|写完剩余的记录与各组说明，回填文件头。没有记录的组不写。|
|[`MF4Output._describe`](#api-MF4Output-_describe)|写一组的说明：数据块清单、通道、通道组、数据组。|
|[`MF4Output._channel`](#api-MF4Output-_channel)|写一个通道与它的下级字段。|
|[`MF4Output._linear`](#api-MF4Output-_linear)|线性换算块，同样的换算只写一次。|
|[`_block`](#api-_block)|拼一个块。|
|[`_frame_fields`](#api-_frame_fields)|一种帧的通道。|
|[`MF4FrameWriter`](#api-MF4FrameWriter)|把CAN帧写成MF4总线记录；方法与BLFContainerWriter相同，只是write收的是帧字段。|
|[`MF4FrameWriter.__init__`](#api-MF4FrameWriter-__init__)||
|[`MF4FrameWriter.write`](#api-MF4FrameWriter-write)|追加一批帧。|
|[`MF4FrameWriter._plain`](#api-MF4FrameWriter-_plain)|追加经典数据帧或远程帧。|
|[`MF4FrameWriter._special`](#api-MF4FrameWriter-_special)|追加CAN FD帧或错误帧。规整的CAN FD帧整批取字段；放了原帧的逐帧取自原帧。|
|[`MF4FrameWriter.finish`](#api-MF4FrameWriter-finish)|收尾。|
|[`MF4FrameWriter.close`](#api-MF4FrameWriter-close)|放弃时退还内存额度。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from .._version import software_version
from .direct_frames import EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE, DirectExportUnsupported, FrameColumns
```

</details>

<a id="api-MF4Field"></a>
## `MF4Field`

一个通道。name为名字；width为占几个字节；kind为数据类型（UNSIGNED等）；unit为单位；master为True表示时间通道（整数纳秒）；
comment为说明；factor、offset为换算，物理值＝存的数×factor＋offset；labels为码到文字的对照（{整数: 文字}）或None，不在表里的数照样换算；
parts为组成它的下级字段，各占其中一段，合起来等于width。

```python
class MF4Field
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|通道名。|
|`width`|int|是|无|占几个字节。|
|`kind`|int|否|UNSIGNED|数据类型，取本模块的UNSIGNED、SIGNED、FLOAT等。|
|`unit`|str|否|''|单位，空文字表示不写。|
|`master`|bool|否|False|True表示时间通道（整数纳秒）。|
|`comment`|str|否|''|写进文件的说明。|
|`labels`|dict &#124; None|否|None|码到文字的对照{整数: 文字}；None表示没有。|
|`parts`|tuple|否|()|组成它的下级字段，各占其中一段，合起来等于width。|
|`factor`|float|否|1|换算的系数，物理值＝存的数×factor＋offset。|
|`offset`|float|否|0|换算的偏移。|

源码：[`src/chronaxis/results/mf4_writer.py:31`](../../../src/chronaxis/results/mf4_writer.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Group"></a>
## `_Group`

一组定长记录：按列收，攒满一块就交去压缩。

```python
_Group(output: 'MF4Output', name: str, fields: Sequence, *, bus: bool, comment: str, gaps: bool) -> None
```


源码：[`src/chronaxis/results/mf4_writer.py:47`](../../../src/chronaxis/results/mf4_writer.py#L47)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Group-__init__"></a>
### `_Group.__init__`



```python
_Group.__init__(output: 'MF4Output', name: str, fields: Sequence, *, bus: bool, comment: str, gaps: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`output`|[MF4Output](chronaxis.results.mf4_writer.md#api-MF4Output)|是|无|位置或关键字。所属文件；name (str): 组名；fields (Sequence): MF4Field，第一个是时间；bus (bool): 是不是CAN总线记录；comment (str): 说明；|
|`name`|str|是|无|位置或关键字。name (str): 组名|
|`fields`|Sequence|是|无|位置或关键字。fields (Sequence): MF4Field，第一个是时间|
|`bus`|bool|是|无|仅关键字。bus (bool): 是不是CAN总线记录|
|`comment`|str|是|无|仅关键字。comment (str): 说明|
|`gaps`|bool|是|无|仅关键字。会不会有字段在某些记录里没有值，True时每条记录末尾带失效位。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:50`](../../../src/chronaxis/results/mf4_writer.py#L50)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Group-add"></a>
### `_Group.add`

追加若干条记录。

```python
_Group.add(columns: Sequence, count: int, gaps: Sequence=()) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|Sequence|是|无|位置或关键字。按记录里的先后，各列（可以把相邻几列合成一列）；第一维为条数，字节数合起来等于一条记录（不算失效位）；count (int): 条数；|
|`count`|int|是|无|位置或关键字。count (int): 条数|
|`gaps`|Sequence|否|()|位置或关键字。(第几个字段, 布尔数组)，布尔数组里为True的记录没有这个字段的值；时间是第0个，不能没有。|

#### 返回说明

None。

#### 异常说明

额度与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:61`](../../../src/chronaxis/results/mf4_writer.py#L61)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Group-flush"></a>
### `_Group.flush`

把攒着的记录交去压缩。

```python
_Group.flush() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

额度与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:90`](../../../src/chronaxis/results/mf4_writer.py#L90)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Group-release"></a>
### `_Group.release`

退还缓冲的额度。

```python
_Group.release() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:96`](../../../src/chronaxis/results/mf4_writer.py#L96)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output"></a>
## `MF4Output`

一个正在写的MF4文件。用法: 构造；group()建组并往组里add；finish()收尾。

```python
MF4Output(stream: object, budget: object, *, pool: object=None, block_bytes: int=BLOCK_BYTES) -> None
```


### 异常说明

各方法都可能抛出磁盘额度与写文件错误。

状态: end为已写到的位置（8的倍数）；waiting为交去压缩、还没有写盘的块，先交先写。

源码：[`src/chronaxis/results/mf4_writer.py:103`](../../../src/chronaxis/results/mf4_writer.py#L103)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-__init__"></a>
### `MF4Output.__init__`

写入占位的文件头。

```python
MF4Output.__init__(stream: object, budget: object, *, pool: object=None, block_bytes: int=BLOCK_BYTES) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|object|是|无|位置或关键字。可定位的二进制输出流；budget (object): 内存与磁盘额度；pool (object): 可选线程池，用来同时压缩几块；|
|`budget`|object|是|无|位置或关键字。budget (object): 内存与磁盘额度|
|`pool`|object|否|None|仅关键字。pool (object): 可选线程池，用来同时压缩几块|
|`block_bytes`|int|否|BLOCK_BYTES|仅关键字。一个压缩块解开后最多几个字节，也是每组缓冲的大小；组很多时要小一些。|

#### 返回说明

None。

#### 异常说明

见类说明。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:109`](../../../src/chronaxis/results/mf4_writer.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-_write"></a>
### `MF4Output._write`

在文件末尾写一段，补齐到8的倍数。

```python
MF4Output._write(data: bytes) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。内容。|

#### 返回说明

这一段的位置。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:119`](../../../src/chronaxis/results/mf4_writer.py#L119)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-block"></a>
### `MF4Output.block`

写一个块。

```python
MF4Output.block(tag: bytes, links: Sequence=(), data: bytes=b'') -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tag`|bytes|是|无|位置或关键字。两个字母；links (Sequence): 指向别的块的位置，0为没有；data (bytes): 数据部分。|
|`links`|Sequence|否|()|位置或关键字。links (Sequence): 指向别的块的位置，0为没有|
|`data`|bytes|否|b''|位置或关键字。data (bytes): 数据部分。|

#### 返回说明

块的位置。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:128`](../../../src/chronaxis/results/mf4_writer.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-text"></a>
### `MF4Output.text`

写一段文字，相同的只写一次。

```python
MF4Output.text(value: str) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str|是|无|位置或关键字。文字，可以为空。|

#### 返回说明

位置；空文字为0。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:132`](../../../src/chronaxis/results/mf4_writer.py#L132)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-group"></a>
### `MF4Output.group`

新建一组记录，参数的细节见_Group。

```python
MF4Output.group(name: str, fields: Sequence, *, bus: bool=False, comment: str='', gaps: bool=False) -> _Group
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。组名；fields (Sequence): 各通道（MF4Field），第一个是时间；bus (bool): True表示按总线记录写；comment (str): 组的说明；|
|`fields`|Sequence|是|无|位置或关键字。fields (Sequence): 各通道（MF4Field），第一个是时间|
|`bus`|bool|否|False|仅关键字。bus (bool): True表示按总线记录写|
|`comment`|str|否|''|仅关键字。comment (str): 组的说明|
|`gaps`|bool|否|False|仅关键字。True表示有的记录里有些通道没有值，每条记录另带失效位。|

#### 返回说明

_Group。

#### 异常说明

无；第一次add时才占内存。

返回类型：[_Group](chronaxis.results.mf4_writer.md#api-_Group)。

源码：[`src/chronaxis/results/mf4_writer.py:140`](../../../src/chronaxis/results/mf4_writer.py#L140)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-pack"></a>
### `MF4Output.pack`

压缩一块已转置的记录，排队写盘。

```python
MF4Output.pack(group: _Group, raw: bytes) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|[_Group](chronaxis.results.mf4_writer.md#api-_Group)|是|无|位置或关键字。所属的组；raw (bytes): 内容。|
|`raw`|bytes|是|无|位置或关键字。raw (bytes): 内容。|

#### 返回说明

None。

#### 异常说明

见类说明。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:149`](../../../src/chronaxis/results/mf4_writer.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-_store"></a>
### `MF4Output._store`

写出排在最前面的一块。

```python
MF4Output._store() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

见类说明。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:157`](../../../src/chronaxis/results/mf4_writer.py#L157)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-close"></a>
### `MF4Output.close`

放弃或写完后退还全部内存额度；可以重复调用。

```python
MF4Output.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:164`](../../../src/chronaxis/results/mf4_writer.py#L164)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-finish"></a>
### `MF4Output.finish`

写完剩余的记录与各组说明，回填文件头。没有记录的组不写。

```python
MF4Output.finish(start_ns: 'int | None', zone: 'tuple | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int &#124; None|是|无|位置或关键字。记录开始的当地时刻，纳秒，按UTC数值解释；None表示没有日期；zone (tuple &#124; None): None表示只知道是当地时刻；(分钟,)为当地时刻的时差； ()表示start_ns本来就是UTC，时差不知道。|
|`zone`|tuple &#124; None|否|None|位置或关键字。zone (tuple &#124; None): None表示只知道是当地时刻|

#### 返回说明

None。

#### 异常说明

见类说明；ValueError为开始时刻不能表示。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:174`](../../../src/chronaxis/results/mf4_writer.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-_describe"></a>
### `MF4Output._describe`

写一组的说明：数据块清单、通道、通道组、数据组。

```python
MF4Output._describe(group: _Group, after: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|[_Group](chronaxis.results.mf4_writer.md#api-_Group)|是|无|位置或关键字。一组，至少有一条记录；after (int): 下一个数据组的位置。|
|`after`|int|是|无|位置或关键字。after (int): 下一个数据组的位置。|

#### 返回说明

数据组的位置。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:201`](../../../src/chronaxis/results/mf4_writer.py#L201)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-_channel"></a>
### `MF4Output._channel`

写一个通道与它的下级字段。

```python
MF4Output._channel(field: MF4Field, at: int, after: int, bus: bool, gap: 'int | None'=None) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|[MF4Field](chronaxis.results.mf4_writer.md#api-MF4Field)|是|无|位置或关键字。声明；at (int): 在记录里的位置；after (int): 下一个通道的位置；bus (bool): 是不是总线记录；gap (int &#124; None): 用第几个失效位，None为每条记录都有值。|
|`at`|int|是|无|位置或关键字。at (int): 在记录里的位置|
|`after`|int|是|无|位置或关键字。after (int): 下一个通道的位置|
|`bus`|bool|是|无|位置或关键字。bus (bool): 是不是总线记录|
|`gap`|int &#124; None|否|None|位置或关键字。gap (int &#124; None): 用第几个失效位，None为每条记录都有值。|

#### 返回说明

通道的位置。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:217`](../../../src/chronaxis/results/mf4_writer.py#L217)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4Output-_linear"></a>
### `MF4Output._linear`

线性换算块，同样的换算只写一次。

```python
MF4Output._linear(offset: float, factor: float) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`offset`|float|是|无|位置或关键字。偏移；factor (float): 系数。|
|`factor`|float|是|无|位置或关键字。factor (float): 系数。|

#### 返回说明

位置。

#### 异常说明

见类说明。

返回类型：int。

源码：[`src/chronaxis/results/mf4_writer.py:239`](../../../src/chronaxis/results/mf4_writer.py#L239)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_block"></a>
## `_block`

拼一个块。

```python
_block(tag: bytes, links: Sequence, data: bytes) -> bytes
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tag`|bytes|是|无|位置或关键字。两个字母；links (Sequence): 各链接；data (bytes): 数据部分。|
|`links`|Sequence|是|无|位置或关键字。links (Sequence): 各链接|
|`data`|bytes|是|无|位置或关键字。data (bytes): 数据部分。|

### 返回说明

字节。

### 异常说明

无。

返回类型：bytes。

源码：[`src/chronaxis/results/mf4_writer.py:246`](../../../src/chronaxis/results/mf4_writer.py#L246)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_fields"></a>
## `_frame_fields`

一种帧的通道。

```python
_frame_fields(name: str, size: int, fast: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。如CAN_DataFrame；size (int): 数据字节数，0为不带数据；fast (bool): 是否带CAN FD的三个标志。|
|`size`|int|是|无|位置或关键字。size (int): 数据字节数，0为不带数据|
|`fast`|bool|是|无|位置或关键字。fast (bool): 是否带CAN FD的三个标志。|

### 返回说明

MF4Field的元组。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/mf4_writer.py:251`](../../../src/chronaxis/results/mf4_writer.py#L251)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter"></a>
## `MF4FrameWriter`

把CAN帧写成MF4总线记录；方法与BLFContainerWriter相同，只是write收的是帧字段。

经典数据帧、CAN FD帧、远程帧、错误帧各成一组：经典帧每条不必留64个字节。各组内的先后不变；不同组里同一时刻的帧，读回来按这里的次序。

```python
MF4FrameWriter(stream: object, budget: object, *, pool: object=None, zone: 'tuple | None'=None) -> None
```


源码：[`src/chronaxis/results/mf4_writer.py:259`](../../../src/chronaxis/results/mf4_writer.py#L259)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-__init__"></a>
### `MF4FrameWriter.__init__`



```python
MF4FrameWriter.__init__(stream: object, budget: object, *, pool: object=None, zone: 'tuple | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|object|是|无|位置或关键字。可写、可定位的文件；budget (object): 资源预算；pool (object): 压缩用的线程池；三项细节见MF4Output；|
|`budget`|object|是|无|位置或关键字。budget (object): 资源预算|
|`pool`|object|否|None|仅关键字。pool (object): 压缩用的线程池|
|`zone`|tuple &#124; None|否|None|仅关键字。见MF4Output.finish。|

#### 返回说明

None。

#### 异常说明

见MF4Output。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:265`](../../../src/chronaxis/results/mf4_writer.py#L265)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-write"></a>
### `MF4FrameWriter.write`

追加一批帧。

```python
MF4FrameWriter.write(rows: tuple, count: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|tuple|是|无|位置或关键字。(FrameColumns, 帧型数组, 距开始时刻的int64纳秒数组)；count (int): 帧数，不使用。|
|`count`|int|是|无|位置或关键字。count (int): 帧数，不使用。|

#### 返回说明

None。

#### 异常说明

ValueError为远程帧没有DLC或通道超出范围；DirectExportUnsupported为特殊帧没有原帧或收发方向未知；其余见MF4Output。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:272`](../../../src/chronaxis/results/mf4_writer.py#L272)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-_plain"></a>
### `MF4FrameWriter._plain`

追加经典数据帧或远程帧。

```python
MF4FrameWriter._plain(kind: int, columns: FrameColumns, stamps: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|int|是|无|位置或关键字。帧型；columns (FrameColumns): 帧字段；stamps (np.ndarray): 时间。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns (FrameColumns): 帧字段|
|`stamps`|np.ndarray|是|无|位置或关键字。stamps (np.ndarray): 时间。|

#### 返回说明

None。

#### 异常说明

见MF4Output。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:294`](../../../src/chronaxis/results/mf4_writer.py#L294)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-_special"></a>
### `MF4FrameWriter._special`

追加CAN FD帧或错误帧。规整的CAN FD帧整批取字段；放了原帧的逐帧取自原帧。

```python
MF4FrameWriter._special(kind: int, columns: FrameColumns, stamps: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|int|是|无|位置或关键字。帧型，KIND_FD或KIND_ERROR；columns (FrameColumns): 这些帧的字段列；stamps (np.ndarray): 各帧距开始时刻的纳秒。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns (FrameColumns): 这些帧的字段列|
|`stamps`|np.ndarray|是|无|位置或关键字。stamps (np.ndarray): 各帧距开始时刻的纳秒。|

#### 返回说明

None。

#### 异常说明

见write。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:307`](../../../src/chronaxis/results/mf4_writer.py#L307)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-finish"></a>
### `MF4FrameWriter.finish`

收尾。

```python
MF4FrameWriter.finish(start_ns: 'int | None', stop_ns: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int &#124; None|是|无|位置或关键字。文件头的开始时刻（当地时刻，纳秒）；一帧都没有时为None；stop_ns (int &#124; None): MF4不记，不使用。|
|`stop_ns`|int &#124; None|是|无|位置或关键字。stop_ns (int &#124; None): MF4不记，不使用。|

#### 返回说明

None。

#### 异常说明

见MF4Output.finish。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:342`](../../../src/chronaxis/results/mf4_writer.py#L342)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MF4FrameWriter-close"></a>
### `MF4FrameWriter.close`

放弃时退还内存额度。

```python
MF4FrameWriter.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/mf4_writer.py:346`](../../../src/chronaxis/results/mf4_writer.py#L346)（行号对应 Chronaxis 0.7.0 源码）。
