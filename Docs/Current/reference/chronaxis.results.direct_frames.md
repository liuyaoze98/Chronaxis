# `chronaxis.results.direct_frames`

原始报文直接导出的公共部分：帧批、退回信号、时间换算与按行搬运（FIX-EXPORT-01）。

“直接导出”指不为每一帧建立对象：把ASC或BLF文件按块读进数组，用数组运算找出每一帧的时间和字节范围，
同格式时只改时间那几个字节，跨格式时整批换成另一种格式的字节，再按时间先后写出。本模块放两种格式共用的东西：
- DirectExportUnsupported：文件内容不在直接导出认得的范围内。调用方收到后整次导出改走原有的逐帧路径，由原路径处理或报出原错误。
- FrameColumns、FrameBatch：一批帧的字段与字节位置。同一批的帧来自同一个文件、按文件内先后排列。
- float_seconds_ns：把一列浮点秒换成纳秒，结果与逐帧读取BLF时用的换算逐位相同（窗口边界上的帧因此与分析一致）。
- gather_rows、write_asc_times：按给定先后搬运若干行字节；在行首的时间字段里写入新的时间文字。
输入输出都是numpy数组，不读写文件，不依赖python-can。数组形状在各函数说明里给出；除特别说明外不修改传入的数组。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`DirectExportUnsupported`](#api-DirectExportUnsupported)|文件内容不在直接导出认得的范围内；调用方应让整次导出改走原有的逐帧路径。|
|[`FrameColumns`](#api-FrameColumns)|一批帧的字段，跨格式转换时使用。|
|[`FrameColumns.__init__`](#api-FrameColumns-__init__)|保存各列。|
|[`FrameColumns.empty`](#api-FrameColumns-empty)|建立count行全零的列。|
|[`FrameColumns.kept`](#api-FrameColumns-kept)|哪些行在special里放着原帧、要逐帧处理。|
|[`FrameColumns.sizes`](#api-FrameColumns-sizes)|各帧的数据字节数。|
|[`FrameColumns.filled`](#api-FrameColumns-filled)|给出报文ID、数据字节与字节数三列，放了原帧的CAN FD帧也填上（解码、改写、比对用）。|
|[`FrameColumns.take`](#api-FrameColumns-take)|取其中若干行。|
|[`FrameColumns.concatenate`](#api-FrameColumns-concatenate)|把几批列首尾相接，数据宽度取最宽的。|
|[`frame_rows`](#api-frame_rows)|把逐帧读出的一组原帧排成字段列。|
|[`stacked_data`](#api-stacked_data)|把几批数据字节首尾相接，窄的在右边补0。|
|[`woven_bytes`](#api-woven_bytes)|把分几组生成的字节按帧的先后编成一串。|
|[`FrameBatch`](#api-FrameBatch)|来自同一个文件的一批帧，按文件内先后排列。|
|[`FrameBatch.__init__`](#api-FrameBatch-__init__)|保存各数组。|
|[`FrameBatch.__len__`](#api-FrameBatch-__len__)|返回帧数。|
|[`FrameBatch.take`](#api-FrameBatch-take)|取其中若干帧，字节缓冲仍共用。|
|[`float_seconds_ns`](#api-float_seconds_ns)|把一列浮点秒换成整数纳秒，最近偶数舍入，与逐帧读取用的_float_seconds_ns逐位相同。|
|[`decimal_digits`](#api-decimal_digits)|返回每个非负整数写成十进制的位数。|
|[`record_view`](#api-record_view)|把一串字节看成“从每个字节起各有一条记录”的数组，用来按任意位置整条地取或放（不复制）。|
|[`gather_padded`](#api-gather_padded)|按各帧的位置与字节数取出数据字节，排成一个矩阵，不足的部分补0。|
|[`gather_rows`](#api-gather_rows)|按给定先后把若干行字节搬进一块新的连续数组。|
|[`write_asc_times`](#api-write_asc_times)|在每行的时间字段里右对齐写入新的时间文字，字段里其余位置写空格。|
|[`asc_time_width`](#api-asc_time_width)|返回每个时间写成文字需要的字节数。|

<a id="api-DirectExportUnsupported"></a>
## `DirectExportUnsupported`

文件内容不在直接导出认得的范围内；调用方应让整次导出改走原有的逐帧路径。

```python
class DirectExportUnsupported(Exception)
```

继承关系：Exception。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/results/direct_frames.py:29`](../../../src/chronaxis/results/direct_frames.py#L29)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns"></a>
## `FrameColumns`

一批帧的字段，跨格式转换时使用。

各数组长度相同：channel为文件里写的通道号（从1开始，uint32）；identifier为报文ID，最高位为扩展帧标志（uint32）；
flags为FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC、FLAG_BRS、FLAG_ESI的组合（uint8）；dlc为原DLC编码（uint8，CAN FD帧为0到15）；
data形状为(帧数, 宽度)（uint8），宽度至少8，有CAN FD帧时按最长的一帧取（MF4-01/E1）。经典数据帧与远程帧只用前8列。
CAN FD帧放进这几列的条件: 数据字节数等于FD_SIZES[dlc]、不是远程帧、收发方向已知；数据字节以外的列为0。
special为None，或与帧数等长的对象数组：错误帧，以及不满足上面条件的CAN FD帧，在这里放原帧（LegacyRawFrame），逐帧处理；
其余位置为None。放了原帧的那些行前五列没有意义，帧型一定大于KIND_REMOTE。

```python
FrameColumns(channel, identifier, flags, dlc, data, special=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('channel', 'identifier', 'flags', 'dlc', 'data', 'special')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|
|`_ARRAYS`|tuple[str, ...]|类成员，不作为构造参数填写|('channel', 'identifier', 'flags', 'dlc', 'data')|五个按帧排列的数组列的属性名；首尾相接几批列时按这个次序逐列处理，special另行处理。|

源码：[`src/chronaxis/results/direct_frames.py:33`](../../../src/chronaxis/results/direct_frames.py#L33)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-__init__"></a>
### `FrameColumns.__init__`

保存各列。

```python
FrameColumns.__init__(channel, identifier, flags, dlc, data, special=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|numpy.ndarray|是|无|位置或关键字。各帧在文件里写的通道号，从1开始，uint32数组。|
|`identifier`|numpy.ndarray|是|无|位置或关键字。各帧的报文ID，uint32数组；最高位为1表示扩展帧。|
|`flags`|numpy.ndarray|是|无|位置或关键字。各帧的标志，uint8数组，是FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC的组合。|
|`dlc`|numpy.ndarray|是|无|位置或关键字。各帧的原DLC编码，uint8数组。|
|`data`|numpy.ndarray|是|无|位置或关键字。各帧的数据字节，形状为(帧数, 8)的uint8数组，没有用到的字节为0。|
|`special`|numpy.ndarray &#124; None|否|None|位置或关键字。与帧数等长的对象数组：错误帧、CAN FD帧的位置放原帧（LegacyRawFrame），其余位置为None；这批帧里没有这类帧时整个为None。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:47`](../../../src/chronaxis/results/direct_frames.py#L47)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-empty"></a>
### `FrameColumns.empty`

建立count行全零的列。

```python
FrameColumns.empty(count: int, width: int=8) -> 'FrameColumns'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。要建立的帧数，各列全部填0。|
|`width`|int|否|8|位置或关键字。width (int): 数据列的宽度。|

#### 返回说明

FrameColumns。

#### 异常说明

无。

返回类型：[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)。

源码：[`src/chronaxis/results/direct_frames.py:53`](../../../src/chronaxis/results/direct_frames.py#L53)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-kept"></a>
### `FrameColumns.kept`

哪些行在special里放着原帧、要逐帧处理。

```python
FrameColumns.kept() -> np.ndarray
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool数组，长度为帧数。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frames.py:58`](../../../src/chronaxis/results/direct_frames.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-sizes"></a>
### `FrameColumns.sizes`

各帧的数据字节数。

```python
FrameColumns.sizes(kind: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。帧型。|

#### 返回说明

int64数组；远程帧为0，经典数据帧为min(DLC, 8)，CAN FD帧按FD_SIZES；放了原帧的行没有意义。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frames.py:65`](../../../src/chronaxis/results/direct_frames.py#L65)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-filled"></a>
### `FrameColumns.filled`

给出报文ID、数据字节与字节数三列，放了原帧的CAN FD帧也填上（解码、改写、比对用）。

```python
FrameColumns.filled(kind: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。帧型。|

#### 返回说明

(identifier, data, sizes)；没有放了原帧的CAN FD帧时前两项就是本对象的列，否则是填好的副本。错误帧的行没有意义。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_frames.py:71`](../../../src/chronaxis/results/direct_frames.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-take"></a>
### `FrameColumns.take`

取其中若干行。

```python
FrameColumns.take(selection)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selection`|slice &#124; numpy.ndarray|是|无|位置或关键字。要取的行：切片、与帧数等长的布尔数组或下标数组。|

#### 返回说明

新的FrameColumns。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:92`](../../../src/chronaxis/results/direct_frames.py#L92)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameColumns-concatenate"></a>
### `FrameColumns.concatenate`

把几批列首尾相接，数据宽度取最宽的。

```python
FrameColumns.concatenate(parts)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list[[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)]|是|无|位置或关键字。要首尾相接的几批列，至少一个，按给出的先后相接。|

#### 返回说明

FrameColumns。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:99`](../../../src/chronaxis/results/direct_frames.py#L99)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-frame_rows"></a>
## `frame_rows`

把逐帧读出的一组原帧排成字段列。

```python
frame_rows(frames: list, codes: list) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|list|是|无|位置或关键字。LegacyRawFrame列表，不为空；codes (list): 各帧的DLC编码，没写DLC的远程帧为None（只有远程帧看这一项）。|
|`codes`|list|是|无|位置或关键字。codes (list): 各帧的DLC编码，没写DLC的远程帧为None（只有远程帧看这一项）。|

### 返回说明

(帧型uint8数组, FrameColumns)。写法规整的数据帧、远程帧、CAN FD帧拆成字段列；错误帧、方向不明的帧、字节数不是CAN FD规定档位的CAN FD帧在special里保留原帧，字段列为0，没有这类帧时special为None。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_frames.py:112`](../../../src/chronaxis/results/direct_frames.py#L112)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-stacked_data"></a>
## `stacked_data`

把几批数据字节首尾相接，窄的在右边补0。

```python
stacked_data(parts: list) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list|是|无|位置或关键字。(帧数, 宽度)的uint8数组，至少一个。|

### 返回说明

宽度取最宽的数组。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frames.py:148`](../../../src/chronaxis/results/direct_frames.py#L148)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-woven_bytes"></a>
## `woven_bytes`

把分几组生成的字节按帧的先后编成一串。

```python
woven_bytes(length: np.ndarray, groups: list) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`length`|np.ndarray|是|无|位置或关键字。各帧的字节数（int64）；groups (list): [(这一组的帧下标（升序）, 这一组各帧首尾相接的字节uint8数组), ...]， 各组不重叠、合起来是全部帧，至少一组。|
|`groups`|list|是|无|位置或关键字。groups (list): [(这一组的帧下标（升序）, 这一组各帧首尾相接的字节uint8数组), ...]，     各组不重叠、合起来是全部帧，至少一组。|

### 返回说明

uint8数组，长度为length之和。

### 异常说明

无。做法: 先给每个输出字节标上它属于哪一组，再逐组按先后填进去；组数很少（最多三组），每组一次数组赋值。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frames.py:160`](../../../src/chronaxis/results/direct_frames.py#L160)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameBatch"></a>
## `FrameBatch`

来自同一个文件的一批帧，按文件内先后排列。

stamp_ns为文件内的时间（ASC为行时间，BLF为对象时间，int64纳秒，尚未加任何平移）；kind为帧型（KIND_*，uint8）。
同格式导出用“行”：buffer是这一块的字节（uint8，只读），start、length为每帧在buffer里的起点与字节数（int64），
ASC另有field，为行首到时间文字末尾的字节数（int64）。跨格式导出用columns（FrameColumns）。不需要的一组为None。
origin为buffer第一个字节在文件里的位置（ASC按块读时给出，报错时由它算出物理行号，FIX-EXPORT-03），其余为None。
line为各帧的物理行号（int64，按记录读ASC时给出，FIX-EXPORT-03），其余为None。

```python
FrameBatch(stamp_ns: np.ndarray, kind: np.ndarray, *, buffer: 'np.ndarray | None'=None, start: 'np.ndarray | None'=None, length: 'np.ndarray | None'=None, field: 'np.ndarray | None'=None, columns: 'FrameColumns | None'=None, origin: 'int | None'=None, line: 'np.ndarray | None'=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('stamp_ns', 'kind', 'buffer', 'start', 'length', 'field', 'columns', 'origin', 'line')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frames.py:179`](../../../src/chronaxis/results/direct_frames.py#L179)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameBatch-__init__"></a>
### `FrameBatch.__init__`

保存各数组。

```python
FrameBatch.__init__(stamp_ns: np.ndarray, kind: np.ndarray, *, buffer: 'np.ndarray | None'=None, start: 'np.ndarray | None'=None, length: 'np.ndarray | None'=None, field: 'np.ndarray | None'=None, columns: 'FrameColumns | None'=None, origin: 'int | None'=None, line: 'np.ndarray | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各帧在文件内的时间，int64纳秒数组：ASC为行时间，BLF为对象时间，MF4为时间通道的值，尚未加任何平移。|
|`kind`|numpy.ndarray|是|无|位置或关键字。各帧的帧型，uint8数组，取KIND_*常量。|
|`buffer`|numpy.ndarray &#124; None|否|None|仅关键字。这一块的原始字节，只读uint8数组；同格式导出时给出，跨格式导出时为None。|
|`start`|numpy.ndarray &#124; None|否|None|仅关键字。每帧在buffer里的起点，int64数组；与buffer一起给出。|
|`length`|numpy.ndarray &#124; None|否|None|仅关键字。每帧在buffer里占的字节数，int64数组；与buffer一起给出。|
|`field`|numpy.ndarray &#124; None|否|None|仅关键字。仅ASC：每行行首到时间文字末尾的字节数，int64数组；改写时间时用它找到时间字段。BLF与MF4为None。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns) &#124; None|否|None|仅关键字。各帧的字段列；跨格式导出时给出，同格式导出时为None。|
|`origin`|int &#124; None|否|None|仅关键字。origin为buffer在文件里的起点|
|`line`|np.ndarray &#124; None|否|None|仅关键字。line为各帧的物理行号     （不需要的为None，含义见类说明）。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:191`](../../../src/chronaxis/results/direct_frames.py#L191)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameBatch-__len__"></a>
### `FrameBatch.__len__`

返回帧数。

```python
FrameBatch.__len__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:203`](../../../src/chronaxis/results/direct_frames.py#L203)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameBatch-take"></a>
### `FrameBatch.take`

取其中若干帧，字节缓冲仍共用。

```python
FrameBatch.take(selection: 'slice | np.ndarray') -> 'FrameBatch'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selection`|slice &#124; numpy.ndarray|是|无|位置或关键字。要取的帧：切片、与帧数等长的布尔数组或下标数组；取出的批仍与原批共用字节缓冲。|

#### 返回说明

新的FrameBatch。

#### 异常说明

无。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/direct_frames.py:207`](../../../src/chronaxis/results/direct_frames.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-float_seconds_ns"></a>
## `float_seconds_ns`

把一列浮点秒换成整数纳秒，最近偶数舍入，与逐帧读取用的_float_seconds_ns逐位相同。

```python
float_seconds_ns(seconds)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|numpy.ndarray|是|无|位置或关键字。要换算的浮点秒，float64数组；每个值须有限且在0到2^33秒（约2242年）之间。|

### 返回说明

同长度的int64数组。

### 异常说明

DirectExportUnsupported为出现范围以外的值。算法: 浮点数写成m×2^e（m为53位整数），秒×10^9 = m×5^9÷2^s，其中s=44−（浮点指数）。把m拆成高低两段分别乘，64位整数里不会溢出；余数与一半比较决定进位，恰好一半时向偶数靠。小于2秒的值s过大，逐个用Python整数计算，数量很少。

源码：[`src/chronaxis/results/direct_frames.py:217`](../../../src/chronaxis/results/direct_frames.py#L217)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decimal_digits"></a>
## `decimal_digits`

返回每个非负整数写成十进制的位数。

```python
decimal_digits(values)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|numpy.ndarray|是|无|位置或关键字。要数位数的非负整数，int64数组。|

### 返回说明

int64数组，0算1位。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:256`](../../../src/chronaxis/results/direct_frames.py#L256)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-record_view"></a>
## `record_view`

把一串字节看成“从每个字节起各有一条记录”的数组，用来按任意位置整条地取或放（不复制）。

```python
record_view(data: 'bytes | bytearray | np.ndarray', dtype: object)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes &#124; bytearray &#124; np.ndarray|是|无|位置或关键字。data为bytes、bytearray或连续的uint8数组|
|`dtype`|object|是|无|位置或关键字。dtype为一条记录的numpy类型。|

### 返回说明

数组，第k项是从第k个字节起的一条记录，长度为字节数减记录长度再加1（不够一条时为0）；data可写时返回的数组也可写。

### 异常说明

无。取: record_view(data, 类型)[各条的起点]；放: record_view(data, 类型)[各条的起点] = 各条内容。依据: 按下标数组取定长记录时numpy整条搬运，比逐字节算下标快一个量级；起点不需要对齐。

源码：[`src/chronaxis/results/direct_frames.py:261`](../../../src/chronaxis/results/direct_frames.py#L261)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-gather_padded"></a>
## `gather_padded`

按各帧的位置与字节数取出数据字节，排成一个矩阵，不足的部分补0。

```python
gather_padded(data: 'bytes | np.ndarray', start: np.ndarray, length: np.ndarray)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes &#124; np.ndarray|是|无|位置或关键字。data为bytes或连续的uint8数组|
|`start`|np.ndarray|是|无|位置或关键字。start为各帧数据的起点（int64，调用方保证不越界）|
|`length`|np.ndarray|是|无|位置或关键字。length为各帧的数据字节数（int64，不超过64）。|

### 返回说明

uint8数组，形状(帧数, 宽度)，宽度取最长的一帧、至少8。

### 异常说明

无。做法: 长度只有有限的几档，每一档整条取一次。

源码：[`src/chronaxis/results/direct_frames.py:274`](../../../src/chronaxis/results/direct_frames.py#L274)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-gather_rows"></a>
## `gather_rows`

按给定先后把若干行字节搬进一块新的连续数组。

```python
gather_rows(buffer, start, length)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。来源字节，uint8数组，不修改。|
|`start`|numpy.ndarray|是|无|位置或关键字。各行在buffer里的起点，int64数组；行的先后就是输出的先后，可以不按起点排序，也可以重复。|
|`length`|numpy.ndarray|是|无|位置或关键字。各行的字节数，int64数组，与start等长，每个须大于0。|

### 返回说明

新的uint8数组，长度为length之和。

### 异常说明

无。做法: 相邻两行在buffer里首尾相接时合成一段；段数少时逐段复制，段数多（帧来自两个文件、交替出现）时一次算出全部字节的下标再取，避免逐段循环。

源码：[`src/chronaxis/results/direct_frames.py:291`](../../../src/chronaxis/results/direct_frames.py#L291)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_asc_times"></a>
## `write_asc_times`

在每行的时间字段里右对齐写入新的时间文字，字段里其余位置写空格。

```python
write_asc_times(buffer, end, width, line_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。要写入的字节，可写uint8数组，原位修改。|
|`end`|numpy.ndarray|是|无|位置或关键字。每行时间字段末尾（不含）在buffer里的位置，int64数组。|
|`width`|numpy.ndarray|是|无|位置或关键字。每行时间字段的字节数，int64数组；须不小于asc_time_width给出的宽度。|
|`line_ns`|numpy.ndarray|是|无|位置或关键字。每行要写的时间，非负int64纳秒数组。|

### 返回说明

None。

### 异常说明

无；宽度不够属于调用方错误，调用方须先用asc_time_width核对并加宽。时间文字与原有写出规则相同：能精确到微秒时写6位小数，否则写9位。

源码：[`src/chronaxis/results/direct_frames.py:320`](../../../src/chronaxis/results/direct_frames.py#L320)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-asc_time_width"></a>
## `asc_time_width`

返回每个时间写成文字需要的字节数。

```python
asc_time_width(line_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`line_ns`|numpy.ndarray|是|无|位置或关键字。要写成文字的时间，非负int64纳秒数组。|

### 返回说明

int64数组。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:354`](../../../src/chronaxis/results/direct_frames.py#L354)（行号对应 Chronaxis 0.7.0 源码）。
