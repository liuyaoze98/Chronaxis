# `chronaxis.results.direct_blf`

直接导出的BLF部分：解压容器并找出每个报文对象、原位改写对象时间、整批生成报文对象、压缩写出（FIX-EXPORT-01）。

BLF文件的结构（与python-can的读写一致）：144字节文件头，之后是一个个容器对象；每个容器里是一段压缩过的字节，
全部容器解压后首尾相接成一条“对象流”，流里是一个个对象（报文、错误帧、说明文字等），对象可以跨两个容器。
每个对象以16字节的基本头开始（标记LOBJ、头长、头版本、对象长度、对象类型），接着是含时间的对象头，再接内容。
读（BLFFileScanner）：逐个容器解压，顺着对象头往下走；连续的同类型同长度对象整批认出，用数组运算读出时间与字段；长短交错时
改为一次找出整块里的全部对象，按类型分组取字段。规整的CAN FD对象同样整批处理（MF4-01/E1），错误帧与不规整的CAN FD对象逐帧处理。
只认python-can会交出的五种报文对象（类型1、86为经典帧，73为错误帧，100、101为CAN FD帧），其余对象跳过，与它相同。
遇到认不出的结构抛DirectExportUnsupported，由调用方改走原有路径；文件内时间回退按原读取器的文字报错。
写：rewrite_blf_objects把选中的对象复制出来，只改时间单位标志和8字节时间；build_blf_objects把帧字段整批拼成报文对象，
字段取值与python-can写出的相同；BLFContainerWriter把对象流按128 KiB切成容器压缩写出，最后回填文件头。
时间常数的规则不在这里重写：构造时用原读取器BLFRead打开文件头，取它算出的平移与日期参照。
本模块读输入文件、往调用方给的输出流里写；不使用python-can读写报文。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BLFRead](chronaxis.sources.blf.md#api-BLFRead)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)

## 对象导航

|对象|用途|
|---|---|
|[`_strided`](#api-_strided)|把字节串里等间隔的定长字段看成一个数组（不复制）。|
|[`BLFFileScanner`](#api-BLFFileScanner)|按块读一个BLF文件，交出一批一批的帧；并给出本文件的时间常数。|
|[`BLFFileScanner.__init__`](#api-BLFFileScanner-__init__)|打开文件头并确定时间常数。|
|[`BLFFileScanner.analysis_ns`](#api-BLFFileScanner-analysis_ns)|把对象时间换成分析时间，与逐帧读取逐位相同。|
|[`BLFFileScanner.rebuild_delta`](#api-BLFFileScanner-rebuild_delta)|给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差逐位相同。|
|[`BLFFileScanner.frame_line`](#api-BLFFileScanner-frame_line)|给出一帧的物理行号；BLF是二进制记录，没有行号（原读取器报错时也写“二进制记录”）。|
|[`BLFFileScanner.batches`](#api-BLFFileScanner-batches)|从头读文件，逐块交出FrameBatch（可能为空批）。|
|[`BLFFileScanner._inflate`](#api-BLFFileScanner-_inflate)|解压一组容器。|
|[`BLFFileScanner._walk`](#api-BLFFileScanner-_walk)|解压一组容器，接在上一块剩下的字节后面，找出其中完整的报文对象。|
|[`BLFFileScanner._locate`](#api-BLFFileScanner-_locate)|找出一块里的全部报文对象，分成若干组，每组的对象类型与头版本相同。|
|[`BLFFileScanner._scattered`](#api-BLFFileScanner-_scattered)|对象长短交错时的找法：一次找出整块里的全部对象，按类型与头版本分组。|
|[`BLFFileScanner._fields`](#api-BLFFileScanner-_fields)|取出一组对象的时间、帧型与各字段。|
|[`_run_field`](#api-_run_field)|等间隔排列的一段对象里取一个字段。|
|[`_library_frames`](#api-_library_frames)|让读取库解释若干个不常见的报文对象（错误帧、CAN FD），得到与逐帧读取相同的原帧。|
|[`rewrite_blf_objects`](#api-rewrite_blf_objects)|把选中的报文对象复制出来，只改时间（给了channel时另改通道）。|
|[`_special_object`](#api-_special_object)|把一帧错误帧或CAN FD帧写成报文对象，字段取值与python-can写出的相同。|
|[`build_blf_objects`](#api-build_blf_objects)|把一批帧整批拼成报文对象，字段取值与python-can写出的相同。|
|[`_object_heads`](#api-_object_heads)|建立一批报文对象并填好共同的字段。|
|[`_classic_objects`](#api-_classic_objects)|把一批经典数据帧与远程帧拼成类型1的对象。|
|[`_fd_objects`](#api-_fd_objects)|把一批规整的CAN FD帧拼成类型100的对象。|
|[`_build_mixed`](#api-_build_mixed)|build_blf_objects遇到不只是经典数据帧的一批时的做法：各种帧分别生成，再放到各自的位置。|
|[`_system_time`](#api-_system_time)|把不带时区的时间换成文件头里的八个字段。|
|[`BLFContainerWriter`](#api-BLFContainerWriter)|把对象流切成容器压缩写出，结束时回填文件头。|
|[`BLFContainerWriter.__init__`](#api-BLFContainerWriter-__init__)|写入占位文件头。|
|[`BLFContainerWriter.write`](#api-BLFContainerWriter-write)|追加一段对象字节。|
|[`BLFContainerWriter._flush`](#api-BLFContainerWriter-_flush)|压缩并写出已攒够的容器。|
|[`BLFContainerWriter.finish`](#api-BLFContainerWriter-finish)|写完剩余的容器并回填文件头。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import date
from functools import partial
from ..sources.blf import BLFRead, BLFSpec
from ..sources.blf_blocks import frame_fields, object_marks, place_field
from ..sources.raw_can import CANTextError
from ..timebase.conversion import convert_time
from .budget import _release_owned_ram, _reserve_owned_ram
from .direct_frames import DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE, FLAG_REMOTE_NO_DLC, FLAG_TX, FrameBatch, FrameColumns, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE, float_seconds_ns, gather_rows, record_view
```

</details>

<a id="api-_strided"></a>
## `_strided`

把字节串里等间隔的定长字段看成一个数组（不复制）。

```python
_strided(data, offset, stride, count, dtype)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。存放这些字段的字节串。|
|`offset`|int|是|无|位置或关键字。第一个字段在data里的位置。|
|`stride`|int|是|无|位置或关键字。相邻两个字段起点之间的字节数。|
|`count`|int|是|无|位置或关键字。字段个数。|
|`dtype`|numpy.dtype|是|无|位置或关键字。每个字段的类型，可以带形状。|

### 返回说明

只读数组，长度count。

### 异常说明

无；调用方保证最后一个字段不越界。

源码：[`src/chronaxis/results/direct_blf.py:59`](../../../src/chronaxis/results/direct_blf.py#L59)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner"></a>
## `BLFFileScanner`

按块读一个BLF文件，交出一批一批的帧；并给出本文件的时间常数。

key_base为归并用的分析时间基准（对象时间加它），out_base为导出时钟基准（对象时间加它），
anchor_ns为日期参照（没有日期时为None）。analysis_ns()给出与逐帧读取逐位相同的分析时间，用来按范围筛选；
它带读取库浮点秒的舍入（1微秒以内），key_base则不带，这样跨文件归并的先后与写出时间的先后一致。

```python
BLFFileScanner(spec, budget, *, want_columns=False, chunk_bytes=BLF_CHUNK_BYTES, check_cancel=None, pool=None)
```


源码：[`src/chronaxis/results/direct_blf.py:68`](../../../src/chronaxis/results/direct_blf.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-__init__"></a>
### `BLFFileScanner.__init__`

打开文件头并确定时间常数。

```python
BLFFileScanner.__init__(spec, budget, *, want_columns=False, chunk_bytes=BLF_CHUNK_BYTES, check_cancel=None, pool=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。这个BLF文件的读取声明：路径、整体偏移与时区。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的资源用量记录；处理各块前按块大小的若干倍预约内存。|
|`want_columns`|bool|否|False|仅关键字。want_columns为True时每批带帧字段（跨格式导出用）|
|`chunk_bytes`|int|否|BLF_CHUNK_BYTES|仅关键字。每次处理的解压后字节数，默认8 MiB；测试用小值核对结果不随块的切法变化。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，每处理一块调用一次；它抛出的异常原样传出。|
|`pool`|concurrent.futures.ThreadPoolExecutor &#124; None|否|None|仅关键字。可选线程池，用来同时解压多个容器。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为原读取器不能打开或确定时间（含absolute读取缺日期）；TypeError为spec类型不对。

源码：[`src/chronaxis/results/direct_blf.py:76`](../../../src/chronaxis/results/direct_blf.py#L76)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-analysis_ns"></a>
### `BLFFileScanner.analysis_ns`

把对象时间换成分析时间，与逐帧读取逐位相同。

```python
BLFFileScanner.analysis_ns(stamp_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各帧的对象时间，int64纳秒数组。|

#### 返回说明

int64数组。

#### 异常说明

DirectExportUnsupported为时间超出换算范围。读取库的算法是“对象时间换成浮点秒，加上文件头开始时刻的浮点秒”，原读取器再把这个浮点秒精确换回纳秒并加平移。

源码：[`src/chronaxis/results/direct_blf.py:110`](../../../src/chronaxis/results/direct_blf.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-rebuild_delta"></a>
### `BLFFileScanner.rebuild_delta`

给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差逐位相同。

```python
BLFFileScanner.rebuild_delta(legacy: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`legacy`|bool|是|无|位置或关键字。legacy为True表示来源走旧BLF链（can_blf）：它的导出时钟是读取库的浮点秒直接换成纳秒，差值就是分析平移取反|

#### 返回说明

int纳秒。

#### 异常说明

无。报文重建用这个差判断相邻两帧能否插值（两帧的差不同即不插值），所以这里照逐帧读取的算法取值，不用去掉尾数的时间常数。

返回类型：int。

源码：[`src/chronaxis/results/direct_blf.py:118`](../../../src/chronaxis/results/direct_blf.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-frame_line"></a>
### `BLFFileScanner.frame_line`

给出一帧的物理行号；BLF是二进制记录，没有行号（原读取器报错时也写“二进制记录”）。

```python
BLFFileScanner.frame_line(batch: FrameBatch, index: int, ordinal: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。batch不使用|
|`index`|int|是|无|位置或关键字。index不使用|
|`ordinal`|int|是|无|位置或关键字。ordinal不使用。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_blf.py:128`](../../../src/chronaxis/results/direct_blf.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-batches"></a>
### `BLFFileScanner.batches`

从头读文件，逐块交出FrameBatch（可能为空批）。

```python
BLFFileScanner.batches()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器。

#### 异常说明

DirectExportUnsupported为文件结构不在直接导出范围内；CANTextError为文件内时间回退；OSError为读文件失败；取消回调的异常原样传出。

源码：[`src/chronaxis/results/direct_blf.py:133`](../../../src/chronaxis/results/direct_blf.py#L133)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-_inflate"></a>
### `BLFFileScanner._inflate`

解压一组容器。

```python
BLFFileScanner._inflate(blobs)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`blobs`|list[tuple[int, bytes]]|是|无|位置或关键字。一组容器，每项为(压缩方式, 容器内容的字节)。|

#### 返回说明

bytes列表。

#### 异常说明

DirectExportUnsupported为压缩数据损坏。

源码：[`src/chronaxis/results/direct_blf.py:177`](../../../src/chronaxis/results/direct_blf.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-_walk"></a>
### `BLFFileScanner._walk`

解压一组容器，接在上一块剩下的字节后面，找出其中完整的报文对象。

```python
BLFFileScanner._walk(tail, blobs, state, final)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tail`|bytes|是|无|位置或关键字。上一块末尾不完整的对象字节，接在本块解压结果的前面。|
|`blobs`|list[tuple[int, bytes]]|是|无|位置或关键字。本块的容器，每项为(压缩方式, 容器内容的字节)。|
|`state`|dict|是|无|位置或关键字。跨块状态：'last'为上一帧的对象时间，用来核对文件内时间不回退。|
|`final`|bool|是|无|位置或关键字。文件是否已经读完；True时末尾剩下的不完整对象按文件损坏处理。|

#### 返回说明

(FrameBatch, 本块末尾不完整的对象字节)。

#### 异常说明

同batches()。

源码：[`src/chronaxis/results/direct_blf.py:187`](../../../src/chronaxis/results/direct_blf.py#L187)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-_locate"></a>
### `BLFFileScanner._locate`

找出一块里的全部报文对象，分成若干组，每组的对象类型与头版本相同。

```python
BLFFileScanner._locate(data: bytes)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为一块解压后的字节。|

#### 返回说明

(各组, 最后一个完整对象的结束位置, 各组首尾相接后是否就是文件里的先后)；一组为(取字段的函数, 对象类型, 头长, 各对象的起点, 各对象的长度)，取字段的函数为read(位置, numpy类型)，给出各对象里从该位置起的一条记录，位置从对象开头算起。

#### 异常说明

DirectExportUnsupported为找不到下一个对象或对象长度不对。

源码：[`src/chronaxis/results/direct_blf.py:219`](../../../src/chronaxis/results/direct_blf.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-_scattered"></a>
### `BLFFileScanner._scattered`

对象长短交错时的找法：一次找出整块里的全部对象，按类型与头版本分组。

```python
BLFFileScanner._scattered(data: bytes)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为一块解压后的字节，同_locate。|

#### 返回说明

(各组, 最后一个完整对象的结束位置)，组的内容同_locate；对象不是首尾相接时为None，由_locate接着逐段往下走。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_blf.py:269`](../../../src/chronaxis/results/direct_blf.py#L269)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFFileScanner-_fields"></a>
### `BLFFileScanner._fields`

取出一组对象的时间、帧型与各字段。

```python
BLFFileScanner._fields(data: bytes, read: object, kind: int, header: int, starts: np.ndarray, sizes: np.ndarray)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为一块解压后的字节|
|`read`|object|是|无|位置或关键字。read为取字段的函数，见_locate|
|`kind`|int|是|无|位置或关键字。kind为对象类型|
|`header`|int|是|无|位置或关键字。header为对象头的字节数|
|`starts`|np.ndarray|是|无|位置或关键字。starts为各对象的起点|
|`sizes`|np.ndarray|是|无|位置或关键字。sizes为各对象的长度|

#### 返回说明

(对象时间int64纳秒, 帧型uint8, FrameColumns或None)。

#### 异常说明

DirectExportUnsupported为对象比它的类型需要的短、时间太大，或读取库不认其中的特殊帧。

源码：[`src/chronaxis/results/direct_blf.py:289`](../../../src/chronaxis/results/direct_blf.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run_field"></a>
## `_run_field`

等间隔排列的一段对象里取一个字段。

```python
_run_field(data: bytes, found: int, stride: int, count: int, offset: int, dtype: object)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为bytes|
|`found`|int|是|无|位置或关键字。found为第一个对象的起点|
|`stride`|int|是|无|位置或关键字。stride为间隔|
|`count`|int|是|无|位置或关键字。count为个数|
|`offset`|int|是|无|位置或关键字。offset为字段在对象里的位置|
|`dtype`|object|是|无|位置或关键字。dtype为字段类型。|

### 返回说明

只读数组（不复制）。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_blf.py:316`](../../../src/chronaxis/results/direct_blf.py#L316)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_library_frames"></a>
## `_library_frames`

让读取库解释若干个不常见的报文对象（错误帧、CAN FD），得到与逐帧读取相同的原帧。

```python
_library_frames(objects)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`objects`|list[bytes]|是|无|位置或关键字。若干个报文对象的字节，每个含完整对象头、不含对齐字节。|

### 返回说明

LegacyRawFrame列表，与objects逐个对应。

### 异常说明

DirectExportUnsupported为读取库不认这些对象，或解释出来的帧数不符。做法: 把这些对象放进一个不压缩的容器、配上文件头，在内存里交给python-can的BLFReader读；只用它的公开接口。

源码：[`src/chronaxis/results/direct_blf.py:322`](../../../src/chronaxis/results/direct_blf.py#L322)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-rewrite_blf_objects"></a>
## `rewrite_blf_objects`

把选中的报文对象复制出来，只改时间（给了channel时另改通道）。

```python
rewrite_blf_objects(buffer, start, length, stamp_ns, channel=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。来源对象流的字节，uint8数组，不修改。|
|`start`|numpy.ndarray|是|无|位置或关键字。选中各对象在buffer里的起点，int64数组。|
|`length`|numpy.ndarray|是|无|位置或关键字。选中各对象的字节数，int64数组。|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各对象要写的时间，非负int64纳秒数组，从输出文件头的开始时刻算起。|
|`channel`|numpy.ndarray &#124; None|否|None|位置或关键字。None，或各对象要写的通道号（int64数组，从1起；CHANNEL-MERGE-01给文件改通道号时传入）；给了时只改对象内容开头的通道字段。|

### 返回说明

(uint8数组，各对象首尾相接，长度不是4的倍数的对象后面按格式补对齐字节；各对象连同对齐字节的长度)。

### 异常说明

无。每个对象开头起第16字节的时间单位标志改为2（纳秒），第24字节起的8字节时间改为新值；对象类型与其余字节原样保留。给了channel时，对象内容开头的通道字段（紧接在对象头之后，头长见基本头第4、5字节）改为新值：64字节CAN FD对象（类型101）占1个字节，其余四种报文对象（类型1、86、73、100）占2个字节（小端）。调用方已保证新通道号不超过255（ChannelMap的上限）。

源码：[`src/chronaxis/results/direct_blf.py:347`](../../../src/chronaxis/results/direct_blf.py#L347)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_special_object"></a>
## `_special_object`

把一帧错误帧或CAN FD帧写成报文对象，字段取值与python-can写出的相同。

```python
_special_object(frame, stamp_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。要写成对象的一帧错误帧或CAN FD帧。|
|`stamp_ns`|int|是|无|位置或关键字。这个对象的时间，非负纳秒，从输出文件头的开始时刻算起。|

### 返回说明

bytes（长度是4的倍数）。

### 异常说明

ValueError为通道不能写成BLF，文字与原有导出相同；DirectExportUnsupported为既不是错误帧也不是CAN FD帧，或收发方向未知（由原有路径报错）。错误帧写成类型73（只保留通道、DLC、ID与前8个数据字节），CAN FD帧写成类型100。

源码：[`src/chronaxis/results/direct_blf.py:379`](../../../src/chronaxis/results/direct_blf.py#L379)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-build_blf_objects"></a>
## `build_blf_objects`

把一批帧整批拼成报文对象，字段取值与python-can写出的相同。

```python
build_blf_objects(columns, kind, stamp_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。这批帧的字段列。|
|`kind`|numpy.ndarray|是|无|位置或关键字。各帧的帧型，uint8数组，取KIND_*常量。|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各对象的时间，非负int64纳秒数组，从输出文件头的开始时刻算起。|

### 返回说明

(uint8数组，各对象首尾相接；各对象字节数的int64数组；写成BLF时丢了字段的帧数，即错误帧的个数)。

### 异常说明

ValueError为远程帧没有DLC或通道超出范围，文字与原有导出相同；DirectExportUnsupported为特殊帧没有原帧可用。经典数据帧与远程帧写成类型1的对象（48字节），CAN FD帧写成类型100的对象（116字节），两种都整批生成；放了原帧的帧逐帧生成。

源码：[`src/chronaxis/results/direct_blf.py:405`](../../../src/chronaxis/results/direct_blf.py#L405)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_object_heads"></a>
## `_object_heads`

建立一批报文对象并填好共同的字段。

```python
_object_heads(dtype: np.dtype, object_type: int, columns: 'FrameColumns', stamp_ns: np.ndarray)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dtype`|np.dtype|是|无|位置或关键字。dtype为对象的记录类型|
|`object_type`|int|是|无|位置或关键字。object_type为对象类型|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。stamp_ns为各帧距文件开始时刻的纳秒（int64）|

### 返回说明

记录数组，数据字节与CAN FD专有字段为0。

### 异常说明

ValueError为通道超出范围。

源码：[`src/chronaxis/results/direct_blf.py:420`](../../../src/chronaxis/results/direct_blf.py#L420)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_classic_objects"></a>
## `_classic_objects`

把一批经典数据帧与远程帧拼成类型1的对象。

```python
_classic_objects(columns: 'FrameColumns', kind: np.ndarray, stamp_ns: np.ndarray)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列|
|`kind`|np.ndarray|是|无|位置或关键字。kind为各帧的帧型，只有数据帧与远程帧|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。stamp_ns为各帧距文件开始时刻的纳秒（int64）。|

### 返回说明

记录数组。

### 异常说明

ValueError为通道超出范围。

源码：[`src/chronaxis/results/direct_blf.py:435`](../../../src/chronaxis/results/direct_blf.py#L435)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_objects"></a>
## `_fd_objects`

把一批规整的CAN FD帧拼成类型100的对象。

```python
_fd_objects(columns: 'FrameColumns', stamp_ns: np.ndarray)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列，都是规整的CAN FD帧|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。stamp_ns为各帧距文件开始时刻的纳秒（int64）。|

### 返回说明

记录数组。

### 异常说明

ValueError为通道超出范围。

源码：[`src/chronaxis/results/direct_blf.py:447`](../../../src/chronaxis/results/direct_blf.py#L447)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_build_mixed"></a>
## `_build_mixed`

build_blf_objects遇到不只是经典数据帧的一批时的做法：各种帧分别生成，再放到各自的位置。

```python
_build_mixed(columns: 'FrameColumns', kind: np.ndarray, stamp_ns: np.ndarray)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这批帧的字段列|
|`kind`|np.ndarray|是|无|位置或关键字。kind为各帧的帧型|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。stamp_ns为各帧距文件开始时刻的纳秒（int64）。返回、|

### 异常说明

同build_blf_objects。

源码：[`src/chronaxis/results/direct_blf.py:459`](../../../src/chronaxis/results/direct_blf.py#L459)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_system_time"></a>
## `_system_time`

把不带时区的时间换成文件头里的八个字段。

```python
_system_time(value_ns, round_up)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int &#124; None|是|无|位置或关键字。不带时区的时间，纳秒，按UTC数值解释；None或早于1990年时八个字段全部为0。|
|`round_up`|bool|是|无|位置或关键字。True时四舍五入到毫秒（用于结束时刻），False时截到毫秒（用于开始时刻）。|

### 返回说明

(年, 月, 星期, 日, 时, 分, 秒, 毫秒)，星期日为0。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_blf.py:486`](../../../src/chronaxis/results/direct_blf.py#L486)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFContainerWriter"></a>
## `BLFContainerWriter`

把对象流切成容器压缩写出，结束时回填文件头。

用法: 构造后多次write()追加对象字节，最后finish()给出开始、结束时刻。写出的结构与python-can相同：
每个容器装128 KiB对象流（最后一个可以不满），zlib默认压缩级别；文件头的应用标识、版本号、各计数的算法也相同。

```python
BLFContainerWriter(stream, budget, *, pool=None)
```


源码：[`src/chronaxis/results/direct_blf.py:504`](../../../src/chronaxis/results/direct_blf.py#L504)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFContainerWriter-__init__"></a>
### `BLFContainerWriter.__init__`

写入占位文件头。

```python
BLFContainerWriter.__init__(stream, budget, *, pool=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。可定位的二进制输出流；先写占位文件头，结束时回到开头填写。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的资源用量记录；每次写盘前按写出的字节数登记磁盘用量。|
|`pool`|concurrent.futures.ThreadPoolExecutor &#124; None|否|None|仅关键字。可选线程池，用来同时压缩多个容器。|

#### 返回说明

None。

#### 异常说明

写文件或磁盘额度错误。

源码：[`src/chronaxis/results/direct_blf.py:511`](../../../src/chronaxis/results/direct_blf.py#L511)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFContainerWriter-write"></a>
### `BLFContainerWriter.write`

追加一段对象字节。

```python
BLFContainerWriter.write(data, objects)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes &#124; numpy.ndarray|是|无|位置或关键字。要追加的对象字节，须由完整对象（含对齐字节）组成。|
|`objects`|int|是|无|位置或关键字。data里的对象个数，计入文件头的对象总数。|

#### 返回说明

None。

#### 异常说明

写文件或磁盘额度错误。攒够一批容器才压缩写盘。

源码：[`src/chronaxis/results/direct_blf.py:520`](../../../src/chronaxis/results/direct_blf.py#L520)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFContainerWriter-_flush"></a>
### `BLFContainerWriter._flush`

压缩并写出已攒够的容器。

```python
BLFContainerWriter._flush(final)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`final`|bool|是|无|位置或关键字。True时连同不满一个容器的尾部一起写出；False时只写已经攒够的整容器。|

#### 返回说明

None。

#### 异常说明

写文件或磁盘额度错误。

源码：[`src/chronaxis/results/direct_blf.py:528`](../../../src/chronaxis/results/direct_blf.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BLFContainerWriter-finish"></a>
### `BLFContainerWriter.finish`

写完剩余的容器并回填文件头。

```python
BLFContainerWriter.finish(start_ns, stop_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int &#124; None|是|无|位置或关键字。文件头的开始时刻，不带时区的纳秒，须已截到毫秒；没有任何帧时为None。|
|`stop_ns`|int &#124; None|是|无|位置或关键字。最后一帧的写出时刻，纳秒；没有任何帧时为None。|

#### 返回说明

None。

#### 异常说明

写文件或磁盘额度错误。本方法不关闭输出流。

源码：[`src/chronaxis/results/direct_blf.py:543`](../../../src/chronaxis/results/direct_blf.py#L543)（行号对应 Chronaxis 0.7.0 源码）。
