# `chronaxis.sources.mdf_values`

从MDF的整批记录里取数值（MF4-01/A4）。

职责: 按通道的位置、位数与字节序，把一批记录里的一个字段变成numpy数组；把主通道的值换成整数纳秒。总线记录与测量信号共用。
约束: 整数不经过浮点；时间是整数加线性换算时全程用整数算，浮点秒取最近的纳秒。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)

## 对象导航

|对象|用途|
|---|---|
|[`raw_numbers`](#api-raw_numbers)|取一个数值通道的原始值。|
|[`raw_texts`](#api-raw_texts)|取一个定长文字通道的内容，参数同raw_numbers。|
|[`_word`](#api-_word)|一段定长文字，去掉结尾的零。|
|[`invalid_rows`](#api-invalid_rows)|哪些记录里这个通道标着无效。|
|[`MasterClock`](#api-MasterClock)|一个通道组的时间：把主通道换成距文件开始时刻的整数纳秒。状态: 只有虚拟主通道（时间按记录序号算）时用到_seen，为已经交出的条数。|
|[`MasterClock.__init__`](#api-MasterClock-__init__)|找到时间通道与它的换算。|
|[`MasterClock.stamps`](#api-MasterClock-stamps)|各条记录的时间。|
|[`MasterClock._slow`](#api-MasterClock-_slow)|64位整数装不下中间结果时逐个算。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from decimal import Decimal
from fractions import Fraction
from ..results.direct_frames import DirectExportUnsupported, float_seconds_ns
from .mdf_blocks import FIXED, MASTER, VIRTUAL_MASTER, MDF4File, MDFChannel, MDFError, MDFGroup, RecordBlock
```

</details>

<a id="api-raw_numbers"></a>
## `raw_numbers`

取一个数值通道的原始值。

```python
raw_numbers(file: MDF4File, block: RecordBlock, id_bytes: int, channel: MDFChannel) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件，报错用；block (RecordBlock): 一批记录；id_bytes (int): 记录编号字节数；channel (MDFChannel): 通道。|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。block (RecordBlock): 一批记录|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号字节数|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道。|

### 返回说明

uint64、int64或float64数组。

### 异常说明

MDFError为不是数值类型、位数不对，或通道在记录外面。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_values.py:18`](../../../src/chronaxis/sources/mdf_values.py#L18)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-raw_texts"></a>
## `raw_texts`

取一个定长文字通道的内容，参数同raw_numbers。

```python
raw_texts(file: MDF4File, block: RecordBlock, id_bytes: int, channel: MDFChannel) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。所在的文件；block (RecordBlock): 记录；id_bytes (int): 记录编号的字节数；channel (MDFChannel): 通道。|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。block (RecordBlock): 记录|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号的字节数|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道。|

### 返回说明

文字列表，去掉结尾的零。

### 异常说明

MDFError为不是定长文字。同样的字节只解码一次。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_values.py:50`](../../../src/chronaxis/sources/mdf_values.py#L50)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_word"></a>
## `_word`

一段定长文字，去掉结尾的零。

```python
_word(data: bytes, encoding: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。字节；encoding (str): 文件写明的编码。|
|`encoding`|str|是|无|位置或关键字。encoding (str): 文件写明的编码。|

### 返回说明

str。

### 异常说明

无，解不出的字符换成问号方块。写明是Latin-1的先按UTF-8试：不少工具写的其实是UTF-8。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_values.py:63`](../../../src/chronaxis/sources/mdf_values.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-invalid_rows"></a>
## `invalid_rows`

哪些记录里这个通道标着无效。

```python
invalid_rows(block: RecordBlock, id_bytes: int, group: MDFGroup, channel: MDFChannel) -> 'np.ndarray | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；id_bytes (int): 记录编号字节数；group (MDFGroup): 所在的组；channel (MDFChannel): 通道。|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号字节数|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。group (MDFGroup): 所在的组|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道。|

### 返回说明

布尔数组，没有失效位时为None。

### 异常说明

无。

返回类型：np.ndarray &#124; None。

源码：[`src/chronaxis/sources/mdf_values.py:74`](../../../src/chronaxis/sources/mdf_values.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MasterClock"></a>
## `MasterClock`

一个通道组的时间：把主通道换成距文件开始时刻的整数纳秒。状态: 只有虚拟主通道（时间按记录序号算）时用到_seen，为已经交出的条数。

```python
MasterClock(file: MDF4File, group: MDFGroup, id_bytes: int) -> None
```


源码：[`src/chronaxis/sources/mdf_values.py:85`](../../../src/chronaxis/sources/mdf_values.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MasterClock-__init__"></a>
### `MasterClock.__init__`

找到时间通道与它的换算。

```python
MasterClock.__init__(file: MDF4File, group: MDFGroup, id_bytes: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件与通道组；id_bytes (int): 记录编号字节数。|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。file (MDF4File)、group (MDFGroup): 文件与通道组|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号字节数。|

#### 返回说明

None。

#### 异常说明

MDFError为没有时间通道、主通道不是时间、单位不是秒、换算不是线性。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_values.py:88`](../../../src/chronaxis/sources/mdf_values.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MasterClock-stamps"></a>
### `MasterClock.stamps`

各条记录的时间。

```python
MasterClock.stamps(block: RecordBlock, first: 'int | None'=None) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。一批；first (int &#124; None): 这批的第一条是第几条，None为接着上一批。|
|`first`|int &#124; None|否|None|位置或关键字。first (int &#124; None): 这批的第一条是第几条，None为接着上一批。|

#### 返回说明

距开始时刻的int64纳秒。

#### 异常说明

MDFError为超出范围。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_values.py:111`](../../../src/chronaxis/sources/mdf_values.py#L111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MasterClock-_slow"></a>
### `MasterClock._slow`

64位整数装不下中间结果时逐个算。

```python
MasterClock._slow(raw: np.ndarray, step: Fraction, base: Fraction=Fraction(0)) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。原始值；step (Fraction): 每单位的纳秒数；base (Fraction): 起点的纳秒数。|
|`step`|Fraction|是|无|位置或关键字。step (Fraction): 每单位的纳秒数|
|`base`|Fraction|否|Fraction(0)|位置或关键字。base (Fraction): 起点的纳秒数。|

#### 返回说明

int64。

#### 异常说明

MDFError为超出范围。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_values.py:137`](../../../src/chronaxis/sources/mdf_values.py#L137)（行号对应 Chronaxis 0.7.0 源码）。
