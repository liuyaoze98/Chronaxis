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
|[`FrameColumns.take`](#api-FrameColumns-take)|取其中若干行。|
|[`FrameColumns.concatenate`](#api-FrameColumns-concatenate)|把几批列首尾相接。|
|[`FrameBatch`](#api-FrameBatch)|来自同一个文件的一批帧，按文件内先后排列。|
|[`FrameBatch.__init__`](#api-FrameBatch-__init__)|保存各数组。|
|[`FrameBatch.__len__`](#api-FrameBatch-__len__)|返回帧数。|
|[`FrameBatch.take`](#api-FrameBatch-take)|取其中若干帧，字节缓冲仍共用。|
|[`float_seconds_ns`](#api-float_seconds_ns)|把一列浮点秒换成整数纳秒，最近偶数舍入，与逐帧读取用的_float_seconds_ns逐位相同。|
|[`decimal_digits`](#api-decimal_digits)|返回每个非负整数写成十进制的位数。|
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


源码：[`src/chronaxis/results/direct_frames.py:26`](../../../src/chronaxis/results/direct_frames.py#L26)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameColumns"></a>
## `FrameColumns`

一批帧的字段，跨格式转换时使用。

各数组长度相同：channel为文件里写的通道号（从1开始，uint32）；identifier为报文ID，最高位为扩展帧标志（uint32）；
flags为FLAG_TX、FLAG_REMOTE、FLAG_REMOTE_NO_DLC的组合（uint8）；dlc为原DLC编码（uint8）；
data形状为(帧数, 8)，没有用到的字节为0（uint8）。这五列只描述经典数据帧和远程帧。
special为None，或与帧数等长的对象数组：错误帧、CAN FD帧等需要逐帧处理的帧在这里放原帧（LegacyRawFrame），
其余位置为None；这些帧的前五列没有意义。

```python
FrameColumns(channel, identifier, flags, dlc, data, special=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('channel', 'identifier', 'flags', 'dlc', 'data', 'special')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|
|`_ARRAYS`|tuple[str, ...]|类成员，不作为构造参数填写|('channel', 'identifier', 'flags', 'dlc', 'data')|五个按帧排列的数组列的属性名；首尾相接几批列时按这个次序逐列处理，special另行处理。|

源码：[`src/chronaxis/results/direct_frames.py:30`](../../../src/chronaxis/results/direct_frames.py#L30)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:43`](../../../src/chronaxis/results/direct_frames.py#L43)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameColumns-empty"></a>
### `FrameColumns.empty`

建立count行全零的列。

```python
FrameColumns.empty(count)
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。要建立的帧数，各列全部填0。|

#### 返回说明

FrameColumns。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:49`](../../../src/chronaxis/results/direct_frames.py#L49)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:54`](../../../src/chronaxis/results/direct_frames.py#L54)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameColumns-concatenate"></a>
### `FrameColumns.concatenate`

把几批列首尾相接。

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

源码：[`src/chronaxis/results/direct_frames.py:61`](../../../src/chronaxis/results/direct_frames.py#L61)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:73`](../../../src/chronaxis/results/direct_frames.py#L73)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameBatch-__init__"></a>
### `FrameBatch.__init__`

保存各数组。

```python
FrameBatch.__init__(stamp_ns: np.ndarray, kind: np.ndarray, *, buffer: 'np.ndarray | None'=None, start: 'np.ndarray | None'=None, length: 'np.ndarray | None'=None, field: 'np.ndarray | None'=None, columns: 'FrameColumns | None'=None, origin: 'int | None'=None, line: 'np.ndarray | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各帧在文件内的时间，int64纳秒数组：ASC为行时间，BLF为对象时间，尚未加任何平移。|
|`kind`|numpy.ndarray|是|无|位置或关键字。各帧的帧型，uint8数组，取KIND_*常量。|
|`buffer`|numpy.ndarray &#124; None|否|None|仅关键字。这一块的原始字节，只读uint8数组；同格式导出时给出，跨格式导出时为None。|
|`start`|numpy.ndarray &#124; None|否|None|仅关键字。每帧在buffer里的起点，int64数组；与buffer一起给出。|
|`length`|numpy.ndarray &#124; None|否|None|仅关键字。每帧在buffer里占的字节数，int64数组；与buffer一起给出。|
|`field`|numpy.ndarray &#124; None|否|None|仅关键字。仅ASC：每行行首到时间文字末尾的字节数，int64数组；改写时间时用它找到时间字段。BLF为None。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns) &#124; None|否|None|仅关键字。各帧的字段列；跨格式导出时给出，同格式导出时为None。|
|`origin`|int &#124; None|否|None|仅关键字。origin为buffer在文件里的起点|
|`line`|np.ndarray &#124; None|否|None|仅关键字。line为各帧的物理行号     （不需要的为None，含义见类说明）。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frames.py:85`](../../../src/chronaxis/results/direct_frames.py#L85)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:97`](../../../src/chronaxis/results/direct_frames.py#L97)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:101`](../../../src/chronaxis/results/direct_frames.py#L101)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:111`](../../../src/chronaxis/results/direct_frames.py#L111)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:150`](../../../src/chronaxis/results/direct_frames.py#L150)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:155`](../../../src/chronaxis/results/direct_frames.py#L155)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:184`](../../../src/chronaxis/results/direct_frames.py#L184)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/results/direct_frames.py:218`](../../../src/chronaxis/results/direct_frames.py#L218)（行号对应 Chronaxis 0.6.0 源码）。
