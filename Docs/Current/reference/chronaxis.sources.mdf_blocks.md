# `chronaxis.sources.mdf_blocks`

MDF 4文件的块结构与已排序记录的整批读取（MF4-01/A2）。

职责: 读文件标识与文件头；列出数据组、通道组、通道、来源与单位；把一个数据组的数据段（可以分成多段、可以压缩）拼成整块记录，
    按“第几个字节起、几个字节”整批取一个字段。总线记录与测量信号两类来源共用，这里不解释字段的含义，也不做单位换算。
输入: 一个MDF 4文件（只读）、内存额度、可选线程池。输出: 结构描述对象与RecordBlock。
流程: 打开→标识与文件头→data_groups→channels（用到才读）→record_blocks逐块交出记录。
依据: ASAM公开的MDF概念说明，字段次序另与asammdf的块文档、python-can的读写互相核对过；没有标准原文，也没有别的工具写的文件核对过。
约束: 不支持的写法（4.3的zstd与LZ4压缩、4.2的按列存放）与损坏的文件都报MDFError，写明是哪个块、在第几个字节；不返回半截数据。
    没有正常结束的文件（记录仪断电时常见）按标志能读多少读多少，丢掉的尾巴记在notes里。未排序的数据组与变长数据见mdf_records。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)

## 对象导航

|对象|用途|
|---|---|
|[`MDFError`](#api-MDFError)|MDF文件读不了：不是MDF 4、用了不支持的写法，或内容损坏。文字含文件名，能定位时含第几个字节。|
|[`MDFError.__init__`](#api-MDFError-__init__)|拼出报错文字。|
|[`MDFSource`](#api-MDFSource)|数据从哪里来。name、path为文字；kind为来源种类（2是总线）；bus为总线种类（2是CAN，3是LIN）。|
|[`MDFChannel`](#api-MDFChannel)|一个通道，也就是记录里的一个字段。|
|[`MDFConversion`](#api-MDFConversion)|原始数值怎样换算成物理值。kind为换算种类（0照原值，1线性）；values为各参数（线性时依次为偏移与系数）；unit为换算后的单位；|
|[`MDFGroup`](#api-MDFGroup)|一个通道组：同一种布局的记录。|
|[`MDFGroup.number`](#api-MDFGroup-number)|给用户看的组号，从1起，inspect、报错与配置里的组号都是它。|
|[`MDFDataGroup`](#api-MDFDataGroup)|一个数据组：id_bytes为每条记录前的记录编号占几个字节（0为没有）；data_at为数据的位置，0为没有数据；groups为其中的通道组。|
|[`MDFSegment`](#api-MDFSegment)|一段存放的数据：at、stored为文件里的位置与字节数，plain为解开后的字节数；row为0时按原样存放，大于0时是转置过的，一行row个字节；|
|[`RecordBlock`](#api-RecordBlock)|一块完整的记录。data为uint8矩阵；by_column为False时形状是(记录数, 记录长)，为True时是(记录长, 记录数)——压缩前转置过的段不必还原。|
|[`RecordBlock.__init__`](#api-RecordBlock-__init__)||
|[`RecordBlock.__len__`](#api-RecordBlock-__len__)|记录数。|
|[`RecordBlock.field`](#api-RecordBlock-field)|取一个字段的全部字节。|
|[`RecordBlock.rows`](#api-RecordBlock-rows)|只留其中几条。|
|[`RecordBlock.head`](#api-RecordBlock-head)|只留前几条。|
|[`MDF4File`](#api-MDF4File)|一个打开的MDF 4文件。|
|[`MDF4File.__init__`](#api-MDF4File-__init__)|打开文件，读标识、文件头与全部数据组、通道组（通道用到才读）。|
|[`MDF4File.__enter__`](#api-MDF4File-__enter__)||
|[`MDF4File.__exit__`](#api-MDF4File-__exit__)|关闭文件。|
|[`MDF4File.close`](#api-MDF4File-close)|关闭文件并退还内存额度；可以重复调用。|
|[`MDF4File.groups`](#api-MDF4File-groups)|全部通道组，按全文件的先后。|
|[`MDF4File._bytes`](#api-MDF4File-_bytes)|读文件里的一小段（经过读窗）。|
|[`MDF4File._block`](#api-MDF4File-_block)|读一个块的开头与链接。|
|[`MDF4File._unpack`](#api-MDF4File-_unpack)|按固定布局取块里的数据。|
|[`MDF4File._text`](#api-MDF4File-_text)|读一段文字。|
|[`MDF4File._chain`](#api-MDF4File-_chain)|顺着“下一个”链接走一串同种的块。|
|[`MDF4File._link`](#api-MDF4File-_link)|取第几个链接，块里没有这么多时为0。|
|[`MDF4File._read_identification`](#api-MDF4File-_read_identification)|读文件标识。|
|[`MDF4File._read_header`](#api-MDF4File-_read_header)|读文件头。|
|[`MDF4File._read_data_groups`](#api-MDF4File-_read_data_groups)|依次读数据组与其中的通道组。|
|[`MDF4File._source`](#api-MDF4File-_source)|读来源说明。|
|[`MDF4File.channels`](#api-MDF4File-channels)|一个通道组的通道（第一次用到时读，之后记住）。|
|[`MDF4File._read_channels`](#api-MDF4File-_read_channels)|读一串通道与各自的下级通道。|
|[`MDF4File.conversion`](#api-MDF4File-conversion)|读换算块。|
|[`MDF4File.reference`](#api-MDF4File-reference)|换算块引用的一项。|
|[`MDF4File.segments`](#api-MDF4File-segments)|列出一份数据的各段，不读内容。|
|[`MDF4File._segment`](#api-MDF4File-_segment)|认出一个数据块是怎样存的。|
|[`MDF4File._read`](#api-MDF4File-_read)|直接读一段数据（不经过读窗）。|
|[`MDF4File._expand`](#api-MDF4File-_expand)|解压一段。|
|[`MDF4File.plain_parts`](#api-MDF4File-plain_parts)|依次交出一份数据的各段内容。|
|[`MDF4File.plain_parts.pieces`](#api-MDF4File-plain_parts-pieces)|把没压缩的大段切成几块。|
|[`MDF4File.restored`](#api-MDF4File-restored)|把转置过的一段还原成一条条记录的次序；没转置的原样返回。|
|[`MDF4File.counted`](#api-MDF4File-counted)|文件里写的记录数能不能信。|
|[`MDF4File.dropped`](#api-MDF4File-dropped)|记下没有正常结束的文件末尾丢掉的字节。|
|[`MDF4File.record_at`](#api-MDF4File-record_at)|只读一条记录，不读其余的数据；用来看第一条与最后一条。|
|[`MDF4File.field`](#api-MDF4File-field)|取一个通道的全部字节。|
|[`MDF4File.record_blocks`](#api-MDF4File-record_blocks)|整块交出一个已排序数据组的全部记录。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from html import unescape
from itertools import chain
from pathlib import Path
from struct import Struct, error as StructError
from ..results.budget import ResourceBudget, _release_owned_ram, _reserve_owned_ram
from .protocol import SourceReadError
```

</details>

<a id="api-MDFError"></a>
## `MDFError`

MDF文件读不了：不是MDF 4、用了不支持的写法，或内容损坏。文字含文件名，能定位时含第几个字节。

```python
MDFError(path: Path, message: str, position: 'int | None'=None) -> None
```

继承关系：[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/sources/mdf_blocks.py:49`](../../../src/chronaxis/sources/mdf_blocks.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFError-__init__"></a>
### `MDFError.__init__`

拼出报错文字。

```python
MDFError.__init__(path: Path, message: str, position: 'int | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件；message (str): 英文说明；position (int &#124; None): 文件内的字节位置。|
|`message`|str|是|无|位置或关键字。message (str): 英文说明|
|`position`|int &#124; None|否|None|位置或关键字。position (int &#124; None): 文件内的字节位置。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:52`](../../../src/chronaxis/sources/mdf_blocks.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSource"></a>
## `MDFSource`

数据从哪里来。name、path为文字；kind为来源种类（2是总线）；bus为总线种类（2是CAN，3是LIN）。

```python
class MDFSource
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|来源的名字，文字。|
|`path`|str|是|无|来源的路径，文字。|
|`kind`|int|是|无|来源种类的编号，2是总线。|
|`bus`|int|是|无|总线种类的编号，2是CAN，3是LIN。|

源码：[`src/chronaxis/sources/mdf_blocks.py:59`](../../../src/chronaxis/sources/mdf_blocks.py#L59)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFChannel"></a>
## `MDFChannel`

一个通道，也就是记录里的一个字段。

name、unit为文字；kind为通道种类（本模块的FIXED至VIRTUAL）；data_type为MDF的数据类型编号；byte_offset、bit_offset、bit_count说明它
在记录里的位置（字节偏移不含记录编号）；invalid_bit为它的失效位在失效位区里的序号，没有时为None；conversion_at、signal_data_at为换算块、
变长数据的位置，0为没有；children为结构通道的下级通道；is_array为True时是数组通道（下级不展开）。

```python
class MDFChannel
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|通道名。|
|`unit`|str|是|无|单位，没有写时为空文字。|
|`kind`|int|是|无|通道种类，本模块的FIXED至VIRTUAL。|
|`sync`|int|是|无|主通道的种类，1为时间，0为不是主通道。|
|`data_type`|int|是|无|MDF的数据类型编号。|
|`byte_offset`|int|是|无|在记录里从第几个字节起，不含记录编号。|
|`bit_offset`|int|是|无|从那个字节的第几位起。|
|`bit_count`|int|是|无|占多少位。|
|`flags`|int|是|无|文件里的标志位。|
|`invalid_bit`|int &#124; None|是|无|失效位在失效位区里的序号；没有时为None。|
|`conversion_at`|int|是|无|换算块的位置，0为没有。|
|`signal_data_at`|int|是|无|变长数据的位置，0为没有。|
|`children`|tuple|否|()|结构通道的下级通道。|
|`is_array`|bool|否|False|True表示数组通道，下级不展开。|

源码：[`src/chronaxis/sources/mdf_blocks.py:68`](../../../src/chronaxis/sources/mdf_blocks.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFConversion"></a>
## `MDFConversion`

原始数值怎样换算成物理值。kind为换算种类（0照原值，1线性）；values为各参数（线性时依次为偏移与系数）；unit为换算后的单位；
refs为引用的文字块或下一级换算块的位置。

```python
class MDFConversion
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|int|是|无|换算种类，0照原值，1线性，其余见mdf_rules。|
|`values`|tuple|是|无|各参数；线性时依次为偏移与系数。|
|`unit`|str|是|无|换算后的单位。|
|`refs`|tuple|是|无|引用的文字块或下一级换算块的位置。|

源码：[`src/chronaxis/sources/mdf_blocks.py:92`](../../../src/chronaxis/sources/mdf_blocks.py#L92)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFGroup"></a>
## `MDFGroup`

一个通道组：同一种布局的记录。

index为全文件里的序号（从0起，按数据组再按组的先后）；cycles为记录数；data_bytes、invalid_bytes为一条记录里数据与失效位的字节数；
name为采集名；source为来源或None；channels_at为第一个通道的位置，通道用MDF4File.channels取。

```python
class MDFGroup
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|全文件里的序号，从0起，按数据组再按组的先后。|
|`address`|int|是|无|组这一块在文件里的位置。|
|`name`|str|是|无|采集名。|
|`source`|[MDFSource](chronaxis.sources.mdf_blocks.md#api-MDFSource) &#124; None|是|无|数据从哪里来；没有写时为None。|
|`record_id`|int|是|无|记录编号，几种记录混写时用它分辨。|
|`cycles`|int|是|无|记录数。|
|`flags`|int|是|无|文件里的标志位。|
|`data_bytes`|int|是|无|一条记录里数据的字节数。|
|`invalid_bytes`|int|是|无|一条记录里失效位的字节数。|
|`channels_at`|int|是|无|第一个通道的位置，通道用MDF4File.channels取。|

源码：[`src/chronaxis/sources/mdf_blocks.py:102`](../../../src/chronaxis/sources/mdf_blocks.py#L102)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFGroup-number"></a>
### `MDFGroup.number`

给用户看的组号，从1起，inspect、报错与配置里的组号都是它。

```python
MDFGroup.number: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_blocks.py:120`](../../../src/chronaxis/sources/mdf_blocks.py#L120)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDataGroup"></a>
## `MDFDataGroup`

一个数据组：id_bytes为每条记录前的记录编号占几个字节（0为没有）；data_at为数据的位置，0为没有数据；groups为其中的通道组。

```python
class MDFDataGroup
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`address`|int|是|无|数据组这一块在文件里的位置。|
|`id_bytes`|int|是|无|每条记录前的记录编号占几个字节，0为没有编号。|
|`data_at`|int|是|无|数据的位置，0为没有数据。|
|`groups`|tuple|是|无|其中的通道组（MDFGroup）。|

源码：[`src/chronaxis/sources/mdf_blocks.py:126`](../../../src/chronaxis/sources/mdf_blocks.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSegment"></a>
## `MDFSegment`

一段存放的数据：at、stored为文件里的位置与字节数，plain为解开后的字节数；row为0时按原样存放，大于0时是转置过的，一行row个字节；
packed为是否压缩。

```python
class MDFSegment
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|在文件里的位置。|
|`stored`|int|是|无|在文件里占多少字节。|
|`plain`|int|是|无|解开后的字节数。|
|`row`|int|否|0|0为按原样存放；大于0时是转置过的，一行这么多字节。|
|`packed`|bool|否|False|True表示压缩过。|

源码：[`src/chronaxis/sources/mdf_blocks.py:135`](../../../src/chronaxis/sources/mdf_blocks.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock"></a>
## `RecordBlock`

一块完整的记录。data为uint8矩阵；by_column为False时形状是(记录数, 记录长)，为True时是(记录长, 记录数)——压缩前转置过的段不必还原。

```python
RecordBlock(data: np.ndarray, by_column: bool=False) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('data', 'by_column')|仅接受这些属性，含义见类说明。|

源码：[`src/chronaxis/sources/mdf_blocks.py:145`](../../../src/chronaxis/sources/mdf_blocks.py#L145)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock-__init__"></a>
### `RecordBlock.__init__`



```python
RecordBlock.__init__(data: np.ndarray, by_column: bool=False) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8矩阵；by_column (bool): 见类说明。|
|`by_column`|bool|否|False|位置或关键字。by_column (bool): 见类说明。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:150`](../../../src/chronaxis/sources/mdf_blocks.py#L150)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock-__len__"></a>
### `RecordBlock.__len__`

记录数。

```python
RecordBlock.__len__() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_blocks.py:154`](../../../src/chronaxis/sources/mdf_blocks.py#L154)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock-field"></a>
### `RecordBlock.field`

取一个字段的全部字节。

```python
RecordBlock.field(offset: int, width: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`offset`|int|是|无|位置或关键字。从记录的第几个字节起（含记录编号）；width (int): 几个字节。|
|`width`|int|是|无|位置或关键字。width (int): 几个字节。|

#### 返回说明

新的uint8矩阵，形状(记录数, width)，按行连续，可以直接用view换成数值；超出记录的部分取不到，所以取通道要用MDF4File.field。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_blocks.py:158`](../../../src/chronaxis/sources/mdf_blocks.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock-rows"></a>
### `RecordBlock.rows`

只留其中几条。

```python
RecordBlock.rows(chosen: np.ndarray) -> 'RecordBlock'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chosen`|np.ndarray|是|无|位置或关键字。下标，升序。|

#### 返回说明

新的RecordBlock。

#### 异常说明

无。

返回类型：[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)。

源码：[`src/chronaxis/sources/mdf_blocks.py:165`](../../../src/chronaxis/sources/mdf_blocks.py#L165)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RecordBlock-head"></a>
### `RecordBlock.head`

只留前几条。

```python
RecordBlock.head(count: int) -> 'RecordBlock'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。条数。|

#### 返回说明

RecordBlock，与原来共用内存。

#### 异常说明

无。

返回类型：[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)。

源码：[`src/chronaxis/sources/mdf_blocks.py:169`](../../../src/chronaxis/sources/mdf_blocks.py#L169)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File"></a>
## `MDF4File`

一个打开的MDF 4文件。

字段: path；version为版本号（410表示4.10）；program为写文件的程序名；unfinished为True时文件没有正常结束，
open_steps为其中还没有做完的步骤（本模块的COUNTERS_OPEN等）；start_ns为开始时刻
（从1970-01-01起的纳秒）；local_time为True时它是当地时间、否则是UTC；offsets_known为True时zone_minutes、daylight_minutes有效；
data_groups为数据组；notes为读的过程中要告诉用户的事（英文句子）。
状态: 用完要close，也可以用with。不是线程安全的；线程池只用来解压。

```python
MDF4File(path: Path, budget: ResourceBudget, *, pool: object=None, check_cancel: object=None) -> None
```


源码：[`src/chronaxis/sources/mdf_blocks.py:174`](../../../src/chronaxis/sources/mdf_blocks.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-__init__"></a>
### `MDF4File.__init__`

打开文件，读标识、文件头与全部数据组、通道组（通道用到才读）。

```python
MDF4File.__init__(path: Path, budget: ResourceBudget, *, pool: object=None, check_cancel: object=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件；budget (ResourceBudget): 内存额度；pool (object): 可选线程池，用来同时解压几段；|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget (ResourceBudget): 内存额度|
|`pool`|object|否|None|仅关键字。pool (object): 可选线程池，用来同时解压几段|
|`check_cancel`|object|否|None|仅关键字。可选的无参取消回调。|

#### 返回说明

None。

#### 异常说明

MDFError、OSError，取消回调的异常。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:184`](../../../src/chronaxis/sources/mdf_blocks.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-__enter__"></a>
### `MDF4File.__enter__`



```python
MDF4File.__enter__() -> 'MDF4File'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)。

源码：[`src/chronaxis/sources/mdf_blocks.py:204`](../../../src/chronaxis/sources/mdf_blocks.py#L204)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-__exit__"></a>
### `MDF4File.__exit__`

关闭文件。

```python
MDF4File.__exit__(*_: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`_`|object|否|()|可变位置。异常信息，不使用。|

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:208`](../../../src/chronaxis/sources/mdf_blocks.py#L208)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-close"></a>
### `MDF4File.close`

关闭文件并退还内存额度；可以重复调用。

```python
MDF4File.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:212`](../../../src/chronaxis/sources/mdf_blocks.py#L212)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-groups"></a>
### `MDF4File.groups`

全部通道组，按全文件的先后。

```python
MDF4File.groups() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

MDFGroup元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_blocks.py:218`](../../../src/chronaxis/sources/mdf_blocks.py#L218)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_bytes"></a>
### `MDF4File._bytes`

读文件里的一小段（经过读窗）。

```python
MDF4File._bytes(at: int, count: int) -> bytes
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置；count (int): 字节数。|
|`count`|int|是|无|位置或关键字。count (int): 字节数。|

#### 返回说明

bytes。

#### 异常说明

MDFError为超出文件。

返回类型：bytes。

源码：[`src/chronaxis/sources/mdf_blocks.py:224`](../../../src/chronaxis/sources/mdf_blocks.py#L224)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_block"></a>
### `MDF4File._block`

读一个块的开头与链接。

```python
MDF4File._block(at: int, *kinds: bytes) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置；kinds (bytes): 允许的标识，如b'##CG'。|
|`kinds`|bytes|否|()|可变位置。kinds (bytes): 允许的标识，如b'##CG'。|

#### 返回说明

(标识, 链接元组, 数据的位置, 数据的字节数)。

#### 异常说明

MDFError为标识不对或长度不合理。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_blocks.py:234`](../../../src/chronaxis/sources/mdf_blocks.py#L234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_unpack"></a>
### `MDF4File._unpack`

按固定布局取块里的数据。

```python
MDF4File._unpack(layout: Struct, at: int, count: int, block: str) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|Struct|是|无|位置或关键字。布局；at (int): 位置；count (int): 块里有几个数据字节；block (str): 块名，报错用。|
|`at`|int|是|无|位置或关键字。at (int): 位置|
|`count`|int|是|无|位置或关键字。count (int): 块里有几个数据字节|
|`block`|str|是|无|位置或关键字。block (str): 块名，报错用。|

#### 返回说明

各字段。

#### 异常说明

MDFError为块太短。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_blocks.py:249`](../../../src/chronaxis/sources/mdf_blocks.py#L249)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_text"></a>
### `MDF4File._text`

读一段文字。

```python
MDF4File._text(at: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。文字块的位置，0为没有。|

#### 返回说明

文字；带XML的块取其中TX元素的文字。

#### 异常说明

MDFError。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_blocks.py:256`](../../../src/chronaxis/sources/mdf_blocks.py#L256)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_chain"></a>
### `MDF4File._chain`

顺着“下一个”链接走一串同种的块。

```python
MDF4File._chain(at: int, kind: bytes) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。第一个的位置，0为没有；kind (bytes): 标识。|
|`kind`|bytes|是|无|位置或关键字。kind (bytes): 标识。|

#### 返回说明

迭代器，每项(位置, 链接, 数据位置, 数据字节数)。

#### 异常说明

MDFError为链接绕成了圈或块不对。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_blocks.py:269`](../../../src/chronaxis/sources/mdf_blocks.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_link"></a>
### `MDF4File._link`

取第几个链接，块里没有这么多时为0。

```python
MDF4File._link(links: tuple, index: int) -> int
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`links`|tuple|是|无|位置或关键字。链接；index (int): 序号。|
|`index`|int|是|无|位置或关键字。index (int): 序号。|

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_blocks.py:282`](../../../src/chronaxis/sources/mdf_blocks.py#L282)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_read_identification"></a>
### `MDF4File._read_identification`

读文件标识。

```python
MDF4File._read_identification() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

MDFError为不是MDF、是MDF 2或3。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:286`](../../../src/chronaxis/sources/mdf_blocks.py#L286)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_read_header"></a>
### `MDF4File._read_header`

读文件头。

```python
MDF4File._read_header() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

MDFError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:298`](../../../src/chronaxis/sources/mdf_blocks.py#L298)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_read_data_groups"></a>
### `MDF4File._read_data_groups`

依次读数据组与其中的通道组。

```python
MDF4File._read_data_groups() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

MDFDataGroup的迭代器。

#### 异常说明

MDFError。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_blocks.py:305`](../../../src/chronaxis/sources/mdf_blocks.py#L305)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_source"></a>
### `MDF4File._source`

读来源说明。

```python
MDF4File._source(at: int) -> 'MDFSource | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置，0为没有。|

#### 返回说明

MDFSource或None。

#### 异常说明

MDFError。

返回类型：[MDFSource](chronaxis.sources.mdf_blocks.md#api-MDFSource) &#124; None。

源码：[`src/chronaxis/sources/mdf_blocks.py:320`](../../../src/chronaxis/sources/mdf_blocks.py#L320)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-channels"></a>
### `MDF4File.channels`

一个通道组的通道（第一次用到时读，之后记住）。

```python
MDF4File.channels(group: MDFGroup) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。通道组。|

#### 返回说明

MDFChannel元组。

#### 异常说明

MDFError。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_blocks.py:328`](../../../src/chronaxis/sources/mdf_blocks.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_read_channels"></a>
### `MDF4File._read_channels`

读一串通道与各自的下级通道。

```python
MDF4File._read_channels(at: int, depth: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。第一个通道的位置；depth (int): 第几层，防止结构绕圈。|
|`depth`|int|是|无|位置或关键字。depth (int): 第几层，防止结构绕圈。|

#### 返回说明

MDFChannel元组。

#### 异常说明

MDFError。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_blocks.py:334`](../../../src/chronaxis/sources/mdf_blocks.py#L334)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-conversion"></a>
### `MDF4File.conversion`

读换算块。

```python
MDF4File.conversion(at: int) -> 'MDFConversion | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置，0为没有。|

#### 返回说明

MDFConversion或None。

#### 异常说明

MDFError。

返回类型：[MDFConversion](chronaxis.sources.mdf_blocks.md#api-MDFConversion) &#124; None。

源码：[`src/chronaxis/sources/mdf_blocks.py:351`](../../../src/chronaxis/sources/mdf_blocks.py#L351)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-reference"></a>
### `MDF4File.reference`

换算块引用的一项。

```python
MDF4File.reference(ref: object) -> 'str | MDFConversion | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ref`|object|是|无|位置或关键字。MDFConversion.refs中的一项，这里是块的位置。|

#### 返回说明

文字；引用的是另一个换算时为MDFConversion；没有或文字为空时为None。

#### 异常说明

MDFError。

返回类型：str &#124; [MDFConversion](chronaxis.sources.mdf_blocks.md#api-MDFConversion) &#124; None。

源码：[`src/chronaxis/sources/mdf_blocks.py:362`](../../../src/chronaxis/sources/mdf_blocks.py#L362)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-segments"></a>
### `MDF4File.segments`

列出一份数据的各段，不读内容。

```python
MDF4File.segments(at: int, kind: bytes=b'DT') -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。数据的位置（DT、DZ、DL或HL块），0为没有数据；kind (bytes): b'DT'为记录，b'SD'为变长数据。|
|`kind`|bytes|否|b'DT'|位置或关键字。kind (bytes): b'DT'为记录，b'SD'为变长数据。|

#### 返回说明

MDFSegment的迭代器，按先后。

#### 异常说明

MDFError为块不对、链接绕圈、压缩办法不支持。没有正常结束的文件：写到一半的最后一段算到文件末尾；写到一半的压缩段解不开，不交出，记进notes。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_blocks.py:370`](../../../src/chronaxis/sources/mdf_blocks.py#L370)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_segment"></a>
### `MDF4File._segment`

认出一个数据块是怎样存的。

```python
MDF4File._segment(at: int, whole: bytes) -> 'MDFSegment | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置；whole (bytes): 不压缩时的标识。|
|`whole`|bytes|是|无|位置或关键字。whole (bytes): 不压缩时的标识。|

#### 返回说明

MDFSegment，读不了的最后一段为None。

#### 异常说明

MDFError。

返回类型：[MDFSegment](chronaxis.sources.mdf_blocks.md#api-MDFSegment) &#124; None。

源码：[`src/chronaxis/sources/mdf_blocks.py:393`](../../../src/chronaxis/sources/mdf_blocks.py#L393)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_read"></a>
### `MDF4File._read`

直接读一段数据（不经过读窗）。

```python
MDF4File._read(at: int, count: int) -> bytes
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置；count (int): 字节数。|
|`count`|int|是|无|位置或关键字。count (int): 字节数。|

#### 返回说明

bytes。

#### 异常说明

MDFError为文件提前结束。

返回类型：bytes。

源码：[`src/chronaxis/sources/mdf_blocks.py:414`](../../../src/chronaxis/sources/mdf_blocks.py#L414)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-_expand"></a>
### `MDF4File._expand`

解压一段。

```python
MDF4File._expand(segment: MDFSegment, data: bytes) -> bytes
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segment`|[MDFSegment](chronaxis.sources.mdf_blocks.md#api-MDFSegment)|是|无|位置或关键字。段；data (bytes): 压缩后的字节。|
|`data`|bytes|是|无|位置或关键字。data (bytes): 压缩后的字节。|

#### 返回说明

解开的字节（转置过的不还原）。

#### 异常说明

MDFError为压缩数据损坏或长度与声明不符。可以在线程里调用。

返回类型：bytes。

源码：[`src/chronaxis/sources/mdf_blocks.py:422`](../../../src/chronaxis/sources/mdf_blocks.py#L422)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-plain_parts"></a>
### `MDF4File.plain_parts`

依次交出一份数据的各段内容。

```python
MDF4File.plain_parts(at: int, kind: bytes=b'DT', row: int=1) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。见segments；row (int): 一条记录的字节数，没压缩的大段按它的整数倍分批读。|
|`kind`|bytes|否|b'DT'|位置或关键字。at (int)、kind (bytes): 见segments|
|`row`|int|否|1|位置或关键字。row (int): 一条记录的字节数，没压缩的大段按它的整数倍分批读。|

#### 返回说明

迭代器，每项(MDFSegment, bytes)；压缩段是解开后的字节，转置过的仍是转置后的次序。

#### 异常说明

MDFError、OSError、内存额度与取消。做法: 压缩过又有线程池时，先把后面几段读进来同时解压，按先后交出；同时在手里的段数固定，内存按它预约。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_blocks.py:434`](../../../src/chronaxis/sources/mdf_blocks.py#L434)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-plain_parts-pieces"></a>
### `MDF4File.plain_parts.pieces`

把没压缩的大段切成几块。

```python
MDF4File.plain_parts.pieces()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

MDFSegment的迭代器。

#### 异常说明

见segments。

源码：[`src/chronaxis/sources/mdf_blocks.py:444`](../../../src/chronaxis/sources/mdf_blocks.py#L444)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-restored"></a>
### `MDF4File.restored`

把转置过的一段还原成一条条记录的次序；没转置的原样返回。

```python
MDF4File.restored(segment: MDFSegment, data: bytes) -> bytes
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segment`|[MDFSegment](chronaxis.sources.mdf_blocks.md#api-MDFSegment)|是|无|位置或关键字。段；data (bytes): plain_parts交出的字节。|
|`data`|bytes|是|无|位置或关键字。data (bytes): plain_parts交出的字节。|

#### 返回说明

bytes。

#### 异常说明

无。

返回类型：bytes。

源码：[`src/chronaxis/sources/mdf_blocks.py:483`](../../../src/chronaxis/sources/mdf_blocks.py#L483)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-counted"></a>
### `MDF4File.counted`

文件里写的记录数能不能信。

```python
MDF4File.counted(group: MDFGroup) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。通道组。|

#### 返回说明

bool；没有正常结束、记录数还没回填时为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf_blocks.py:492`](../../../src/chronaxis/sources/mdf_blocks.py#L492)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-dropped"></a>
### `MDF4File.dropped`

记下没有正常结束的文件末尾丢掉的字节。

```python
MDF4File.dropped(count: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。字节数，0时不记。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_blocks.py:496`](../../../src/chronaxis/sources/mdf_blocks.py#L496)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-record_at"></a>
### `MDF4File.record_at`

只读一条记录，不读其余的数据；用来看第一条与最后一条。

```python
MDF4File.record_at(item: MDFDataGroup, index: int) -> RecordBlock
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。只有一个通道组的数据组；index (int): 第几条，从0起，要小于记录数。|
|`index`|int|是|无|位置或关键字。index (int): 第几条，从0起，要小于记录数。|

#### 返回说明

一条记录的RecordBlock。

#### 异常说明

MDFError为数据比声明的记录数少；其余见plain_parts。

返回类型：[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)。

源码：[`src/chronaxis/sources/mdf_blocks.py:501`](../../../src/chronaxis/sources/mdf_blocks.py#L501)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-field"></a>
### `MDF4File.field`

取一个通道的全部字节。

```python
MDF4File.field(block: RecordBlock, id_bytes: int, channel: MDFChannel, width: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；id_bytes (int): 记录编号字节数；channel (MDFChannel): 通道；width (int): 几个字节。|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号字节数|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道|
|`width`|int|是|无|位置或关键字。width (int): 几个字节。|

#### 返回说明

见RecordBlock.field。

#### 异常说明

MDFError为通道写在记录外面（文件损坏）。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_blocks.py:531`](../../../src/chronaxis/sources/mdf_blocks.py#L531)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF4File-record_blocks"></a>
### `MDF4File.record_blocks`

整块交出一个已排序数据组的全部记录。

```python
MDF4File.record_blocks(item: MDFDataGroup) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。只有一个通道组的数据组。|

#### 返回说明

RecordBlock的迭代器，按先后；一条记录从记录编号（有的话）的第一个字节起。

#### 异常说明

MDFError为未排序、数据比声明的记录数少；其余见plain_parts。做法: 记录可以跨段，上一段剩下的字节接到下一段前面。转置过的段恰好从一条记录的开头开始、一行就是一条记录时，不还原，直接按列交出，取字段时只碰用到的那几行。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_blocks.py:539`](../../../src/chronaxis/sources/mdf_blocks.py#L539)（行号对应 Chronaxis 0.7.0 源码）。
