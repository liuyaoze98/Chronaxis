# `chronaxis.sources.mdf3_blocks`

MDF 2与MDF 3文件的块结构（MF4-01/C3）。

职责: 把旧版的文件头、数据组、通道组、通道与换算读成与MDF 4相同的描述对象，后面按块取记录、取字段、换算、归并都与MDF 4共用一套。
输入: 一个MDF 2.x或3.x文件（只读）。输出: MDF3File，用法与MDF4File相同。
与MDF 4的差别: 位置是32位；整个文件用同一种字节序，写在文件标识里；数据连续存放、不压缩，长度由记录数算出；没有变长数据与失效位；
    开始时刻是文字的当地日期时间，3.2起另有纳秒值。
依据: 公开的MDF 3资料，字段次序与asammdf、mdfreader的说明互相核对过；没有标准原文，也没有别的工具写的文件核对过。
约束: 没有正常结束的旧版文件不读，报错说明；不支持的写法与损坏的文件报MDFError。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFConversion](chronaxis.sources.mdf_blocks.md#api-MDFConversion)、[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[MDFSegment](chronaxis.sources.mdf_blocks.md#api-MDFSegment)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`MDF3File`](#api-MDF3File)|一个打开的MDF 2或MDF 3文件。字段与MDF4File相同：local_time总是True，start_ns为当地时刻（日期写错时为0，等于没有日期）；|
|[`MDF3File.__init__`](#api-MDF3File-__init__)|打开文件，细节见MDF4File。|
|[`MDF3File._old_block`](#api-MDF3File-_old_block)|读一个旧版的块。|
|[`MDF3File._old_text`](#api-MDF3File-_old_text)|读一个TX块的文字。|
|[`MDF3File._old_chain`](#api-MDF3File-_old_chain)|顺着第一个字段（下一个）走一串同种的块。|
|[`MDF3File._read_identification`](#api-MDF3File-_read_identification)|读文件标识，定下字节序。|
|[`MDF3File._read_header`](#api-MDF3File-_read_header)|读文件头与开始时刻。|
|[`MDF3File._read_data_groups`](#api-MDF3File-_read_data_groups)|依次读数据组与其中的通道组。|
|[`MDF3File._read_channels`](#api-MDF3File-_read_channels)|读一串通道。|
|[`MDF3File._unit`](#api-MDF3File-_unit)|换算块里的单位。|
|[`MDF3File.conversion`](#api-MDF3File-conversion)|读换算块，换成与MDF 4相同的写法；文字表的文字直接放在refs里。|
|[`MDF3File.reference`](#api-MDF3File-reference)|文字表的一项。|
|[`MDF3File.segments`](#api-MDF3File-segments)|数据连续存放，只有一段。|
|[`_words`](#api-_words)|定长文字字段。|
|[`_local_start`](#api-_local_start)|文字的开始日期与时间。|
|[`open_mdf`](#api-open_mdf)|打开任一版本的MDF文件，版本看文件标识，不看扩展名。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import datetime, timezone
from pathlib import Path
from struct import Struct
from ..results.budget import ResourceBudget
from .mdf_blocks import FIXED, MASTER, MDF4File, MDFChannel, MDFConversion, MDFDataGroup, MDFError, MDFGroup, MDFSegment, VIRTUAL_MASTER
from .mdf_rules import EXPONENTIAL, FORMULA, IDENTITY, INTERPOLATED, LINEAR, LOGARITHMIC, NEAREST, POLYNOMIAL, RATIONAL, TEXT_RANGES, TEXTS
```

</details>

<a id="api-MDF3File"></a>
## `MDF3File`

一个打开的MDF 2或MDF 3文件。字段与MDF4File相同：local_time总是True，start_ns为当地时刻（日期写错时为0，等于没有日期）；
data_size为各数据组的数据字节数，按数据的位置查。

```python
MDF3File(path: Path, budget: ResourceBudget, *, pool: object=None, check_cancel: object=None) -> None
```

继承关系：[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/sources/mdf3_blocks.py:25`](../../../src/chronaxis/sources/mdf3_blocks.py#L25)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-__init__"></a>
### `MDF3File.__init__`

打开文件，细节见MDF4File。

```python
MDF3File.__init__(path: Path, budget: ResourceBudget, *, pool: object=None, check_cancel: object=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件；budget (ResourceBudget): 资源预算；pool (object): 用不到，旧版不压缩；check_cancel (object): 取消检查。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget (ResourceBudget): 资源预算|
|`pool`|object|否|None|仅关键字。pool (object): 用不到，旧版不压缩|
|`check_cancel`|object|否|None|仅关键字。check_cancel (object): 取消检查。|

#### 返回说明

None。

#### 异常说明

MDFError、OSError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf3_blocks.py:29`](../../../src/chronaxis/sources/mdf3_blocks.py#L29)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_old_block"></a>
### `MDF3File._old_block`

读一个旧版的块。

```python
MDF3File._old_block(at: int, kind: bytes, layout: str) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置；kind (bytes): 两个字母的标识；layout (str): 标识与长度之后的字段布局。|
|`kind`|bytes|是|无|位置或关键字。kind (bytes): 两个字母的标识|
|`layout`|str|是|无|位置或关键字。layout (str): 标识与长度之后的字段布局。|

#### 返回说明

(各字段, 块的字节数)。

#### 异常说明

MDFError。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf3_blocks.py:37`](../../../src/chronaxis/sources/mdf3_blocks.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_old_text"></a>
### `MDF3File._old_text`

读一个TX块的文字。

```python
MDF3File._old_text(at: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。位置，0为没有。|

#### 返回说明

str。

#### 异常说明

MDFError。

返回类型：str。

源码：[`src/chronaxis/sources/mdf3_blocks.py:48`](../../../src/chronaxis/sources/mdf3_blocks.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_old_chain"></a>
### `MDF3File._old_chain`

顺着第一个字段（下一个）走一串同种的块。

```python
MDF3File._old_chain(at: int, kind: bytes, layout: str) -> 'object'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。第一个的位置；kind (bytes): 块的标识；|
|`kind`|bytes|是|无|位置或关键字。kind (bytes): 块的标识|
|`layout`|str|是|无|位置或关键字。标识与长度之后的字段布局；后两项见_old_block。|

#### 返回说明

迭代器，每项(位置, 各字段, 块的字节数)。

#### 异常说明

MDFError为绕成了圈或块不对。

返回类型：object。

源码：[`src/chronaxis/sources/mdf3_blocks.py:55`](../../../src/chronaxis/sources/mdf3_blocks.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_read_identification"></a>
### `MDF3File._read_identification`

读文件标识，定下字节序。

```python
MDF3File._read_identification() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

MDFError为不是MDF 2或3、没有正常结束。

返回类型：None。

源码：[`src/chronaxis/sources/mdf3_blocks.py:68`](../../../src/chronaxis/sources/mdf3_blocks.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_read_header"></a>
### `MDF3File._read_header`

读文件头与开始时刻。

```python
MDF3File._read_header() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

MDFError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf3_blocks.py:81`](../../../src/chronaxis/sources/mdf3_blocks.py#L81)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_read_data_groups"></a>
### `MDF3File._read_data_groups`

依次读数据组与其中的通道组。

```python
MDF3File._read_data_groups() -> 'object'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

MDFDataGroup的迭代器。

#### 异常说明

MDFError。

返回类型：object。

源码：[`src/chronaxis/sources/mdf3_blocks.py:93`](../../../src/chronaxis/sources/mdf3_blocks.py#L93)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_read_channels"></a>
### `MDF3File._read_channels`

读一串通道。

```python
MDF3File._read_channels(at: int, depth: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。第一个通道的位置；depth (int): 旧版没有下级通道，不用。|
|`depth`|int|是|无|位置或关键字。depth (int): 旧版没有下级通道，不用。|

#### 返回说明

MDFChannel元组。

#### 异常说明

MDFError。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf3_blocks.py:111`](../../../src/chronaxis/sources/mdf3_blocks.py#L111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-_unit"></a>
### `MDF3File._unit`

换算块里的单位。

```python
MDF3File._unit(at: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。换算块的位置，0为没有。|

#### 返回说明

str。

#### 异常说明

MDFError。

返回类型：str。

源码：[`src/chronaxis/sources/mdf3_blocks.py:131`](../../../src/chronaxis/sources/mdf3_blocks.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-conversion"></a>
### `MDF3File.conversion`

读换算块，换成与MDF 4相同的写法；文字表的文字直接放在refs里。

```python
MDF3File.conversion(at: int) -> 'MDFConversion | None'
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

源码：[`src/chronaxis/sources/mdf3_blocks.py:135`](../../../src/chronaxis/sources/mdf3_blocks.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-reference"></a>
### `MDF3File.reference`

文字表的一项。

```python
MDF3File.reference(ref: object) -> 'str | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ref`|object|是|无|位置或关键字。conversion给出的refs中的一项，已经是文字。|

#### 返回说明

文字，空的为None。

#### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/sources/mdf3_blocks.py:161`](../../../src/chronaxis/sources/mdf3_blocks.py#L161)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDF3File-segments"></a>
### `MDF3File.segments`

数据连续存放，只有一段。

```python
MDF3File.segments(at: int, kind: bytes=b'DT') -> 'object'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|int|是|无|位置或关键字。数据的位置，0为没有；kind (bytes): 旧版只有记录，不用。|
|`kind`|bytes|否|b'DT'|位置或关键字。kind (bytes): 旧版只有记录，不用。|

#### 返回说明

MDFSegment的迭代器。

#### 异常说明

无。

返回类型：object。

源码：[`src/chronaxis/sources/mdf3_blocks.py:165`](../../../src/chronaxis/sources/mdf3_blocks.py#L165)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_words"></a>
## `_words`

定长文字字段。

```python
_words(data: bytes) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。字节，以零结尾。|

### 返回说明

去掉首尾空白的文字；先按UTF-8读，不合时按Latin-1（标准规定的编码）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf3_blocks.py:172`](../../../src/chronaxis/sources/mdf3_blocks.py#L172)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_local_start"></a>
## `_local_start`

文字的开始日期与时间。

```python
_local_start(day: bytes, clock: bytes) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`day`|bytes|是|无|位置或关键字。“日:月:年”；clock (bytes): “时:分:秒”。|
|`clock`|bytes|是|无|位置或关键字。clock (bytes): “时:分:秒”。|

### 返回说明

从1970-01-01当地零点起的纳秒；写得不对时为0。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf3_blocks.py:181`](../../../src/chronaxis/sources/mdf3_blocks.py#L181)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-open_mdf"></a>
## `open_mdf`

打开任一版本的MDF文件，版本看文件标识，不看扩展名。

```python
open_mdf(path: Path, budget: ResourceBudget, *, pool: object=None, check_cancel: object=None) -> MDF4File
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件；budget (ResourceBudget): 资源预算；pool (object): 解压用的线程池；check_cancel (object): 取消检查；细节见MDF4File。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget (ResourceBudget): 资源预算|
|`pool`|object|否|None|仅关键字。pool (object): 解压用的线程池|
|`check_cancel`|object|否|None|仅关键字。check_cancel (object): 取消检查|

### 返回说明

MDF4File或MDF3File。

### 异常说明

MDFError、OSError。

返回类型：[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)。

源码：[`src/chronaxis/sources/mdf3_blocks.py:192`](../../../src/chronaxis/sources/mdf3_blocks.py#L192)（行号对应 Chronaxis 0.7.0 源码）。
