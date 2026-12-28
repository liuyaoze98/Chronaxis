# `chronaxis.execution.can_columns`

目标报文的列块：一批报文的时间、序号、帧身份和解码值各存一列（PERF-COL-01）。

要解决的问题：原读取链把每条目标报文做成完整记录对象，逐条估算内存费用、逐条编码传输、
逐条还原、逐条交付。十个真实BLF上，这些逐条步骤占主进程耗时的大半。列块把同一批报文的
同一种数据放进一个数组，按块传输、按块归并、按块归组，结果与逐条处理相同。

输入：读取器交出的DecodedCANRecord（与原读取链是同一个读取器、同一次解码）。
输出：CANColumnChunk；以及它在进程间传输用的CNC1字节包。
处理步骤：
1. ChunkBuilder逐条取出记录中分析要用的五样东西：时间、序号、帧身份、字段键、解码值。
   帧身份与字段键相同的报文归为一种“布局”，每种布局每个字段一列值。
2. encode_chunk/decode_chunk在工作进程与主进程之间传输列块；文件事实沿用原CND1编码。
3. merge_time_order把多个文件各自按时间排好的列块流，按“时间、文件位置、文件内序号”归并。

约束：
- 不读文件、不解码DBC、不做归一化；解码值原样保存，int与float不互相转换。
- 值列全为float时存float64数组，全为int64范围内的int时存int64数组；其余情况（含None、bool、
  超出int64的整数、int与float混合）保持Python list并按原CND1标量编码传输，保证逐值无损。
- 列块不带原始帧载荷、文件路径和原时间文本，所以只用于不导出原始报文的分析。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANBlockError](chronaxis.execution.can_block_codec.md#api-CANBlockError)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)、[_Reader](chronaxis.execution.can_block_codec.md#api-_Reader)、[_Writer](chronaxis.execution.can_block_codec.md#api-_Writer)

## 对象导航

|对象|用途|
|---|---|
|[`CANColumnChunk`](#api-CANColumnChunk)|一批报文的列表示；行按交付顺序排列，同一布局的各列与该布局的行一一对应。|
|[`CANColumnChunk.__init__`](#api-CANColumnChunk-__init__)|装入已经核对过长度关系的各列，不复制。|
|[`CANColumnChunk.__len__`](#api-CANColumnChunk-__len__)|返回行数。|
|[`CANColumnChunk.nbytes`](#api-CANColumnChunk-nbytes)|估算本块占用的内存字节，用于预算记账。|
|[`CANColumnChunk.row_index`](#api-CANColumnChunk-row_index)|给出每一行属于哪种布局、是该布局的第几行，供按行遍历时取值。|
|[`_typed`](#api-_typed)|把一列解码值收成数组；不能无损收成数组时保持list。|
|[`ChunkBuilder`](#api-ChunkBuilder)|逐条接收解码记录，攒成一个列块；记录本身不保留。|
|[`ChunkBuilder.__init__`](#api-ChunkBuilder-__init__)|建立空的收集器。|
|[`ChunkBuilder.__len__`](#api-ChunkBuilder-__len__)|返回已收集的行数。|
|[`ChunkBuilder.full`](#api-ChunkBuilder-full)|是否应当收块：达到行数上限或估算字节目标。|
|[`ChunkBuilder.add`](#api-ChunkBuilder-add)|取出一条记录中分析要用的内容。|
|[`ChunkBuilder.finish`](#api-ChunkBuilder-finish)|把已收集的内容做成列块，并清空收集器以便继续使用。|
|[`_column_kind`](#api-_column_kind)|返回值列的传输种类。|
|[`_encode_mixed`](#api-_encode_mixed)|把不能收成数组的一列按原CND1标量规则逐值编码，None、bool、大整数和非有限浮点都无损。|
|[`_decode_mixed`](#api-_decode_mixed)|还原逐值编码的一列。|
|[`encode_chunk`](#api-encode_chunk)|把一个文件的一块列数据编码成CNC1字节包。|
|[`_open_packet`](#api-_open_packet)|核对包头并取出文件事实段。|
|[`decode_chunk_prefix`](#api-decode_chunk_prefix)|收包时只读块号、结束标志和文件事实，不展开各列。|
|[`decode_chunk`](#api-decode_chunk)|还原一个CNC1字节包，并核对来源与文件身份。|
|[`decode_chunk.take`](#api-decode_chunk-take)|取包内下一段字节。|
|[`_slice_column`](#api-_slice_column)|取值列的一段。|
|[`slice_rows`](#api-slice_rows)|取列块中连续的一段行，行号从0重新开始。|
|[`split_rows`](#api-split_rows)|把一个列块切成若干块，每块不超过MAX_ROWS行、估算字节不超过WIRE_TARGET，供进程间传输。|
|[`_join_columns`](#api-_join_columns)|把同一字段的几段值列接成一列；种类不一致时退回list，逐值不变。|
|[`concat_chunks`](#api-concat_chunks)|把若干列块首尾相接成一块，相同布局合并。|
|[`take_rows`](#api-take_rows)|按给定次序重排列块的行。|
|[`merge_time_order`](#api-merge_time_order)|把多个文件各自按时间排好的列块流归并成一条，排序键为“时间、文件位置、文件内先后”。|
|[`merge_time_order.fetch`](#api-merge_time_order-fetch)|向一个文件再取一块，接在已取出部分之后。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..sources.protocol import SourceReadError
from .can_block_codec import CANBlockError, _Reader, _Writer, decode_block_prefix, encode_block
```

</details>

<a id="api-CANColumnChunk"></a>
## `CANColumnChunk`

一批报文的列表示；行按交付顺序排列，同一布局的各列与该布局的行一一对应。

不变量：times、sequences长度相同（记作N）；missing为None或长度N的bool数组，True表示该行
没有时间（times中为0占位）；layouts[k]为(帧身份六元组, 字段键元组)；rows[k]为该布局所占行号
的升序数组；columns[k][j]为该布局第j个字段的值列，长度等于len(rows[k])，是float64数组、
int64数组或Python list之一。全部布局的行号合起来恰好是0到N-1各一次。

```python
CANColumnChunk(times, missing, sequences, layouts, rows, columns)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('times', 'missing', 'sequences', 'layouts', 'rows', 'columns', '_slots', '_ordinals')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/can_columns.py:41`](../../../src/chronaxis/execution/can_columns.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANColumnChunk-__init__"></a>
### `CANColumnChunk.__init__`

装入已经核对过长度关系的各列，不复制。

```python
CANColumnChunk.__init__(times, missing, sequences, layouts, rows, columns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|numpy.ndarray|是|无|位置或关键字。各行报文的时间，int64纳秒；没有时间的行放0占位。|
|`missing`|numpy.ndarray &#124; None|是|无|位置或关键字。各行是否没有时间的bool数组；全部有时间时为None。|
|`sequences`|numpy.ndarray|是|无|位置或关键字。各行的序号，int64。|
|`layouts`|tuple[tuple, ...]|是|无|位置或关键字。各报文布局，每项为(帧身份六元组, 字段键元组)。|
|`rows`|tuple[numpy.ndarray, ...]|是|无|位置或关键字。各布局所占行号的升序数组，与layouts逐项对应。|
|`columns`|tuple[tuple, ...]|是|无|位置或关键字。各布局各字段的值列：columns[k][j]长度等于len(rows[k])，是float64数组、int64数组或list。|

#### 返回说明

None。

#### 异常说明

无；调用方（ChunkBuilder、decode_chunk及本模块的切片与归并函数）保证结构正确。

源码：[`src/chronaxis/execution/can_columns.py:52`](../../../src/chronaxis/execution/can_columns.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANColumnChunk-__len__"></a>
### `CANColumnChunk.__len__`

返回行数。

```python
CANColumnChunk.__len__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:63`](../../../src/chronaxis/execution/can_columns.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANColumnChunk-nbytes"></a>
### `CANColumnChunk.nbytes`

估算本块占用的内存字节，用于预算记账。

```python
CANColumnChunk.nbytes
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int；数组按实际字节，list按每个值64字节估算，另加每种布局的固定开销。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:68`](../../../src/chronaxis/execution/can_columns.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANColumnChunk-row_index"></a>
### `CANColumnChunk.row_index`

给出每一行属于哪种布局、是该布局的第几行，供按行遍历时取值。

```python
CANColumnChunk.row_index()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(布局序号list, 布局内序号list)，长度均为N；结果缓存在本块上。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:81`](../../../src/chronaxis/execution/can_columns.py#L81)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_typed"></a>
## `_typed`

把一列解码值收成数组；不能无损收成数组时保持list。

```python
_typed(values)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list|是|无|位置或关键字。同一字段的解码值，元素是int、float、bool或None。|

### 返回说明

全为float时float64数组；全为int且都在int64范围内时int64数组；否则原list。

### 异常说明

无。bool是int的子类，按精确类型判断，不会被当成整数收进数组。

源码：[`src/chronaxis/execution/can_columns.py:97`](../../../src/chronaxis/execution/can_columns.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder"></a>
## `ChunkBuilder`

逐条接收解码记录，攒成一个列块；记录本身不保留。

```python
ChunkBuilder(*, raw_sequence)
```


源码：[`src/chronaxis/execution/can_columns.py:112`](../../../src/chronaxis/execution/can_columns.py#L112)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder-__init__"></a>
### `ChunkBuilder.__init__`

建立空的收集器。

```python
ChunkBuilder.__init__(*, raw_sequence)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw_sequence`|bool|是|无|仅关键字。True时序号取记录在原文件内的帧序号（工作进程用，归并后由主进程重编号）；False时取记录上已经编好的最终序号。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:115`](../../../src/chronaxis/execution/can_columns.py#L115)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder-__len__"></a>
### `ChunkBuilder.__len__`

返回已收集的行数。

```python
ChunkBuilder.__len__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:128`](../../../src/chronaxis/execution/can_columns.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder-full"></a>
### `ChunkBuilder.full`

是否应当收块：达到行数上限或估算字节目标。

```python
ChunkBuilder.full
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:133`](../../../src/chronaxis/execution/can_columns.py#L133)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder-add"></a>
### `ChunkBuilder.add`

取出一条记录中分析要用的内容。

```python
ChunkBuilder.add(record)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|DecodedCANRecord|是|无|位置或关键字。读取器刚交出的一条解码记录；只取分析要用的内容，记录对象不保留。|

#### 返回说明

None。

#### 异常说明

无；记录结构已由读取器检查。没有时间的记录（不需要时间的BLF读取）在时间列放0并打上缺失标记，由消费方按原规则处理。

源码：[`src/chronaxis/execution/can_columns.py:137`](../../../src/chronaxis/execution/can_columns.py#L137)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChunkBuilder-finish"></a>
### `ChunkBuilder.finish`

把已收集的内容做成列块，并清空收集器以便继续使用。

```python
ChunkBuilder.finish()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANColumnChunk；没有行时返回空块。

#### 异常说明

内存分配错误。

源码：[`src/chronaxis/execution/can_columns.py:167`](../../../src/chronaxis/execution/can_columns.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_column_kind"></a>
## `_column_kind`

返回值列的传输种类。

```python
_column_kind(column)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|numpy.ndarray &#124; list|是|无|位置或关键字。一个字段的值列。|

### 返回说明

'f'、'i'或'x'（逐值编码）。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:190`](../../../src/chronaxis/execution/can_columns.py#L190)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_encode_mixed"></a>
## `_encode_mixed`

把不能收成数组的一列按原CND1标量规则逐值编码，None、bool、大整数和非有限浮点都无损。

```python
_encode_mixed(values)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list|是|无|位置或关键字。不能收成数组的一列值，可含None、bool、大整数和非有限浮点。|

### 返回说明

bytes。

### 异常说明

CANBlockError为超过512KiB。

源码：[`src/chronaxis/execution/can_columns.py:197`](../../../src/chronaxis/execution/can_columns.py#L197)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_decode_mixed"></a>
## `_decode_mixed`

还原逐值编码的一列。

```python
_decode_mixed(data, count)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。_encode_mixed的输出。|
|`count`|int|是|无|位置或关键字。这一列里值的个数。|

### 返回说明

list。

### 异常说明

CANBlockError。

源码：[`src/chronaxis/execution/can_columns.py:208`](../../../src/chronaxis/execution/can_columns.py#L208)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_chunk"></a>
## `encode_chunk`

把一个文件的一块列数据编码成CNC1字节包。

```python
encode_chunk(number, chunk, eof, facts, *, source, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。本文件内的块号。|
|`chunk`|[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)|是|无|位置或关键字。ChunkBuilder.finish交出的列块。|
|`eof`|bool|是|无|位置或关键字。是否已读到文件结尾。|
|`facts`|dict|是|无|位置或关键字。八项文件事实，与原CND1块相同。|
|`source`|str|是|无|仅关键字。来源名称，收方据此核对来源身份。|
|`path`|str|是|无|仅关键字。文件路径文字，收方据此核对是哪个文件。|

### 返回说明

bytes。包内依次是：文件事实段（原CND1空块）、JSON表头、时间列、可选的缺失标记、序号列、可选的逐行布局号、各布局各字段的值列。

### 异常说明

CANBlockError为事实段或混合列超过512KiB；TypeError为帧身份不是JSON可表达的原生值。

源码：[`src/chronaxis/execution/can_columns.py:220`](../../../src/chronaxis/execution/can_columns.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_open_packet"></a>
## `_open_packet`

核对包头并取出文件事实段。

```python
_open_packet(packet)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|bytes|是|无|位置或关键字。完整的CNC1字节包；核对包头并取出文件事实段。|

### 返回说明

(事实段bytes, 事实段之后的偏移)。

### 异常说明

CANBlockError为版本或长度错误。

源码：[`src/chronaxis/execution/can_columns.py:256`](../../../src/chronaxis/execution/can_columns.py#L256)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decode_chunk_prefix"></a>
## `decode_chunk_prefix`

收包时只读块号、结束标志和文件事实，不展开各列。

```python
decode_chunk_prefix(packet)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|bytes|是|无|位置或关键字。完整的CNC1字节包；只读块号、结束标志和文件事实，不展开各列。|

### 返回说明

(块号, eof, facts字典)。

### 异常说明

CANBlockError为版本、长度或事实非法。

源码：[`src/chronaxis/execution/can_columns.py:269`](../../../src/chronaxis/execution/can_columns.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decode_chunk"></a>
## `decode_chunk`

还原一个CNC1字节包，并核对来源与文件身份。

```python
decode_chunk(packet, *, source, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|bytes|是|无|位置或关键字。完整的CNC1字节包。|
|`source`|str|是|无|仅关键字。收方期望的来源名称；与包内不符时报错。|
|`path`|str|是|无|仅关键字。收方期望的文件路径文字；与包内不符时报错。|

### 返回说明

(块号, CANColumnChunk, eof, facts字典)。

### 异常说明

CANBlockError为版本、长度、表头结构、行数、布局计数、列种类或身份不符，以及包内有多余字节。

源码：[`src/chronaxis/execution/can_columns.py:278`](../../../src/chronaxis/execution/can_columns.py#L278)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decode_chunk-take"></a>
### `decode_chunk.take`

取包内下一段字节。

```python
decode_chunk.take(length)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`length`|int|是|无|位置或关键字。要取的字节数。|

#### 返回说明

memoryview。

#### 异常说明

CANBlockError为截断。

源码：[`src/chronaxis/execution/can_columns.py:306`](../../../src/chronaxis/execution/can_columns.py#L306)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_slice_column"></a>
## `_slice_column`

取值列的一段。

```python
_slice_column(column, low, high)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|numpy.ndarray &#124; list|是|无|位置或关键字。一个字段的值列。|
|`low`|int|是|无|位置或关键字。该布局内的起始位置（含）。|
|`high`|int|是|无|位置或关键字。该布局内的结束位置（不含）。|

### 返回说明

同类值列。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:362`](../../../src/chronaxis/execution/can_columns.py#L362)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-slice_rows"></a>
## `slice_rows`

取列块中连续的一段行，行号从0重新开始。

```python
slice_rows(chunk, start, stop)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)|是|无|位置或关键字。要切的列块。|
|`start`|int|是|无|位置或关键字。起始行号（含）。|
|`stop`|int|是|无|位置或关键字。结束行号（不含）。|

### 返回说明

新CANColumnChunk，数组为原数组的视图。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:367`](../../../src/chronaxis/execution/can_columns.py#L367)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-split_rows"></a>
## `split_rows`

把一个列块切成若干块，每块不超过MAX_ROWS行、估算字节不超过WIRE_TARGET，供进程间传输。

```python
split_rows(chunk: 'CANColumnChunk')
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)|是|无|位置或关键字。chunk为列块（至少一行）。|

### 返回说明

list，按行的先后；本来就不超限时只有chunk自己。

### 异常说明

无。整块解码一次给出一整块BLF里的目标帧，行数可能超过逐条收集时的上限；切开后每块与逐条收集的块同样受限。

源码：[`src/chronaxis/execution/can_columns.py:386`](../../../src/chronaxis/execution/can_columns.py#L386)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_join_columns"></a>
## `_join_columns`

把同一字段的几段值列接成一列；种类不一致时退回list，逐值不变。

```python
_join_columns(pieces)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pieces`|list|是|无|位置或关键字。同一字段的几段值列，按要相接的先后排列。|

### 返回说明

一条值列。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:400`](../../../src/chronaxis/execution/can_columns.py#L400)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-concat_chunks"></a>
## `concat_chunks`

把若干列块首尾相接成一块，相同布局合并。

```python
concat_chunks(chunks)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunks`|Sequence[[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)]|是|无|位置或关键字。非空的列块序列，按要相接的先后排列。|

### 返回说明

CANColumnChunk；行的先后与输入顺序相同。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:413`](../../../src/chronaxis/execution/can_columns.py#L413)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-take_rows"></a>
## `take_rows`

按给定次序重排列块的行。

```python
take_rows(chunk, order)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)|是|无|位置或关键字。要重排的列块。|
|`order`|numpy.ndarray|是|无|位置或关键字。长度N的行号排列：order[i]是新第i行在原块中的行号。|

### 返回说明

新CANColumnChunk。

### 异常说明

无。

源码：[`src/chronaxis/execution/can_columns.py:443`](../../../src/chronaxis/execution/can_columns.py#L443)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-merge_time_order"></a>
## `merge_time_order`

把多个文件各自按时间排好的列块流归并成一条，排序键为“时间、文件位置、文件内先后”。

```python
merge_time_order(streams, hold=None, floors: 'list | None'=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`streams`|list[Iterator[[CANColumnChunk](chronaxis.execution.can_columns.md#api-CANColumnChunk)]]|是|无|位置或关键字。各文件的列块迭代器，下标即文件位置；每个迭代器按文件内顺序交出列块。|
|`hold`|Callable[[int], None] &#124; None|否|None|位置或关键字。可选回调：每次取块后收到“已取出、尚未交出的行所占字节数”，供调用方记入内存预算；它抛出的预算错误原样传播。|
|`floors`|list &#124; None|否|None|位置或关键字。回调抛出的预算错误原样传播。     floors为可选的各文件最早可能的时间（纳秒，不晚于它的任何一行）|

### 返回说明

生成器，逐块交出归并后的CANColumnChunk；序号列仍是各文件内的原序号，由调用方重编号。

### 异常说明

SourceReadError为某个文件内时间回退或报文没有时间；流自身的读取错误原样传播。做法：每个文件只保留已取出但尚未交出的行。设H为“还可能有后续数据的文件中，已取出部分最后时刻”的最小值，那么时间早于H的行不会再被任何文件的后续数据插队，可以交出；时间等于H的行留到下一轮。一轮交不出任何行时，再向卡住的文件多取一块。这样与逐条堆归并的输出顺序相同，内存里每个文件通常只有一两块。

源码：[`src/chronaxis/execution/can_columns.py:465`](../../../src/chronaxis/execution/can_columns.py#L465)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-merge_time_order-fetch"></a>
### `merge_time_order.fetch`

向一个文件再取一块，接在已取出部分之后。

```python
merge_time_order.fetch(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。文件位置。|

#### 返回说明

None。

#### 异常说明

见外层。

源码：[`src/chronaxis/execution/can_columns.py:485`](../../../src/chronaxis/execution/can_columns.py#L485)（行号对应 Chronaxis 0.7.0 源码）。
