# `chronaxis.sources.blf_blocks`

BLF文件的整块扫描：一次解出一批对象的头部字段，只为需要的帧建立消息对象。

职责: 顺序读取一个BLF文件的日志容器，解压后把连续几个容器的内容拼成一块，用数组运算一次找出这一块里
    全部对象的位置、类型、时间、通道和报文ID；调用方按通道和ID挑出需要的帧，只对这些帧建立`can.Message`。
    得到的帧序列（哪些对象算一帧、先后顺序、每帧的时间和各字段）与python-can的`BLFReader`逐帧读取相同。
输入: 已由`can.BLFReader`读完文件头的二进制文件句柄（位置在文件头之后）与该读取器给出的起始时间。
输出: `BLFBlock`序列；每块给出帧数、各帧的秒、通道、报文ID三列，以及按下标建立原消息的方法。
流程: 读容器并解压 -> 拼块 -> 按四种字节对齐找全部"LOBJ"标记 -> 核对标记首尾相接（规整）-> 取字段。
    任何一处不规整（标记落在别的对象内部、对象头版本未知、对象长度不够放下其类型的字段等）时，这一块改由
    `_walk`逐对象处理；`_walk`与python-can的`_parse_data`逐句对应，报错和告警也相同。
依赖与副作用: 依赖numpy、zlib与python-can的`Message`、`BLFParseError`；只读文件，不关闭文件；不写日志以外的东西。
约束: 不改变python-can读出的任何帧内容；对象跨容器时与python-can一样留到下一块；文件在对象中间结束时
    与python-can一样丢掉不完整的对象。读容器时出错（文件头截断、标记不对、解压失败）先把已读到的内容交出，
    再把原错误抛出，使出错之前的帧与逐帧读取时一样先到达调用方。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_head_dtype`](#api-_head_dtype)|字段与`_HEAD`相同、每条记录占stride字节的类型：对象等距排列时可以不复制，直接把内容看成记录数组。|
|[`_dlc_to_length`](#api-_dlc_to_length)|CAN FD的DLC换成数据字节数，与python-can的dlc2len相同。|
|[`_all_equal`](#api-_all_equal)|数组各项是否都等于给定整数。|
|[`_seconds`](#api-_seconds)|按python-can的写法把对象时间换成秒。|
|[`seconds_to_ns`](#api-seconds_to_ns)|把一批float秒换成整数纳秒，逐个与`convert_time(秒, 's')`相同（按这个float的精确二进制值、最近偶数舍入）。|
|[`_message_at`](#api-_message_at)|在给定位置按python-can的规则解出一个对象；是一帧时返回消息，否则返回None。|
|[`BLFBlock`](#api-BLFBlock)|一块内容里的全部CAN帧。|
|[`BLFBlock.__init__`](#api-BLFBlock-__init__)|记下一块的三列与建立消息所需的内容。|
|[`BLFBlock.payloads`](#api-BLFBlock-payloads)|取若干经典CAN帧的8个数据字节（只在classic不为None的块上可用）。|
|[`BLFBlock.message`](#api-BLFBlock-message)|建立第index帧的`can.Message`。|
|[`BLFBlockScanner`](#api-BLFBlockScanner)|按块读一个BLF文件。|
|[`BLFBlockScanner.__init__`](#api-BLFBlockScanner-__init__)|接管已读完文件头的文件句柄。|
|[`BLFBlockScanner.__iter__`](#api-BLFBlockScanner-__iter__)|依次给出各块；没有帧的块不给出。|
|[`BLFBlockScanner._fill`](#api-BLFBlockScanner-_fill)|读若干容器并解压，接在上一块的剩余字节之后。|
|[`BLFBlockScanner._scan`](#api-BLFBlockScanner-_scan)|取出一块里的全部帧，并记下没有凑成完整对象的剩余字节。|
|[`BLFBlockScanner._scan_regular`](#api-BLFBlockScanner-_scan_regular)|用数组一次取出一块里的全部帧；内容不规整时返回None，不改任何状态。|
|[`BLFBlockScanner._runs`](#api-BLFBlockScanner-_runs)|沿对象逐段前进：一段里各对象长度相同、间隔相同，整段直接看成记录数组（不复制、不逐个解包）。|
|[`BLFBlockScanner._marks`](#api-BLFBlockScanner-_marks)|一般办法：在整块里找出全部"LOBJ"标记，核对它们首尾相接，再按位置取各对象的字段。|
|[`BLFBlockScanner._frame_seconds`](#api-BLFBlockScanner-_frame_seconds)|把一批对象头里的时间换成秒，结果与python-can逐个用十进制换算的逐位相同。|
|[`BLFBlockScanner._word`](#api-BLFBlockScanner-_word)|在任意位置读小端32位无符号整数。|
|[`BLFBlockScanner._empty`](#api-BLFBlockScanner-_empty)|没有帧的块。|
|[`BLFBlockScanner._walk`](#api-BLFBlockScanner-_walk)|逐对象处理一块，步骤与python-can的`_parse_data`、`_parse_container`逐句对应。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from decimal import Decimal
from typing import BinaryIO, Iterator
```

</details>

<a id="api-_head_dtype"></a>
## `_head_dtype`

字段与`_HEAD`相同、每条记录占stride字节的类型：对象等距排列时可以不复制，直接把内容看成记录数组。

```python
_head_dtype(stride: int) -> np.dtype
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stride`|int|是|无|位置或关键字。stride为相邻对象标记的间隔（字节），不小于40。|

### 返回说明

numpy结构化类型。

### 异常说明

无。

返回类型：np.dtype。

源码：[`src/chronaxis/sources/blf_blocks.py:52`](../../../src/chronaxis/sources/blf_blocks.py#L52)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_dlc_to_length"></a>
## `_dlc_to_length`

CAN FD的DLC换成数据字节数，与python-can的dlc2len相同。

```python
_dlc_to_length(dlc: int) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dlc`|int|是|无|位置或关键字。dlc为0到15的整数。|

### 返回说明

字节数。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/blf_blocks.py:75`](../../../src/chronaxis/sources/blf_blocks.py#L75)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_all_equal"></a>
## `_all_equal`

数组各项是否都等于给定整数。

```python
_all_equal(values: np.ndarray, expected: int) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。values为整数数组|
|`expected`|int|是|无|位置或关键字。expected为期望值。|

### 返回说明

是否全部相等。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/blf_blocks.py:81`](../../../src/chronaxis/sources/blf_blocks.py#L81)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_seconds"></a>
## `_seconds`

按python-can的写法把对象时间换成秒。

```python
_seconds(raw: int, flags: int, start: float) -> float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|int|是|无|位置或关键字。对象头里的时间整数。|
|`flags`|int|是|无|位置或关键字。对象头里的标志；等于1时单位是10微秒，否则是纳秒。|
|`start`|float|是|无|位置或关键字。文件头给出的起始时间（秒）。|

### 返回说明

秒（float）。

### 异常说明

无。

返回类型：float。

源码：[`src/chronaxis/sources/blf_blocks.py:86`](../../../src/chronaxis/sources/blf_blocks.py#L86)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-seconds_to_ns"></a>
## `seconds_to_ns`

把一批float秒换成整数纳秒，逐个与`convert_time(秒, 's')`相同（按这个float的精确二进制值、最近偶数舍入）。

```python
seconds_to_ns(seconds: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|np.ndarray|是|无|位置或关键字。seconds为float64数组，形状(N,)|

### 返回说明

int64数组，形状(N,)。

### 异常说明

convert_time的原错误（换算后超出int64范围）。做法: float的值是“53位整数除以2的若干次方”。把它拆成整数秒和不足一秒的分子，分子乘十的九次方再除以同一个2的幂，商是纳秒、余数决定舍入；全程是64位整数运算，没有浮点舍入。不在常见范围内的值（不为正、小于约52万秒、不小于90亿秒）逐个交给convert_time。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/blf_blocks.py:99`](../../../src/chronaxis/sources/blf_blocks.py#L99)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_message_at"></a>
## `_message_at`

在给定位置按python-can的规则解出一个对象；是一帧时返回消息，否则返回None。

```python
_message_at(data: bytes, position: int, start: float, message_type: type)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。解压后的一块内容。|
|`position`|int|是|无|位置或关键字。对象标记"LOBJ"在data里的位置。|
|`start`|float|是|无|位置或关键字。文件头给出的起始时间（秒）。|
|`message_type`|type|是|无|位置或关键字。python-can的Message类。|

### 返回说明

`can.Message`，或对象不是CAN帧时为None。

### 异常说明

struct.error表示data里剩下的字节不够这个对象的字段（调用方按"数据不足"处理）。

源码：[`src/chronaxis/sources/blf_blocks.py:127`](../../../src/chronaxis/sources/blf_blocks.py#L127)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlock"></a>
## `BLFBlock`

一块内容里的全部CAN帧。

字段:
    count: 这一块的帧数（python-can逐帧读取时会给出的消息个数）。
    seconds: 各帧的时间（秒，float64，长度count），与python-can给出的`timestamp`逐位相同。
    channel: 各帧的通道（int64，长度count），已按python-can的规则减1。
    arbitration_id: 各帧的报文ID（int64，长度count），已去掉扩展帧标记位。
    classic: 这一块的帧全是头版本1的经典CAN帧时为(标志, DLC, 带扩展位的原报文ID)三个长度count的数组，否则为None；
        供“按列统计全部帧”的读法（`inspect`）使用——标志的0x80位是远程帧、0x01位是发送，原报文ID的最高位是扩展帧。
不变量: 三列与`message(index)`建立的消息一一对应；对象创建后不再修改。

```python
BLFBlock(seconds: np.ndarray, channel: np.ndarray, arbitration_id: np.ndarray, *, data: bytes | None=None, positions: np.ndarray | None=None, messages: list | None=None, start: float=0.0, message_type: type | None=None, classic: tuple | None=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('count', 'seconds', 'channel', 'arbitration_id', 'classic', '_data', '_positions', '_messages', '_start', '_message_type')|限定实例内部可保存的属性名（帧数、各帧的原始秒、通道、报文ID、经典帧的标志与DLC，以及取数据字节用的内部缓冲）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/sources/blf_blocks.py:179`](../../../src/chronaxis/sources/blf_blocks.py#L179)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlock-__init__"></a>
### `BLFBlock.__init__`

记下一块的三列与建立消息所需的内容。

```python
BLFBlock.__init__(seconds: np.ndarray, channel: np.ndarray, arbitration_id: np.ndarray, *, data: bytes | None=None, positions: np.ndarray | None=None, messages: list | None=None, start: float=0.0, message_type: type | None=None, classic: tuple | None=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`seconds`|np.ndarray|是|无|位置或关键字。各帧的秒。|
|`channel`|np.ndarray|是|无|位置或关键字。各帧的通道。|
|`arbitration_id`|np.ndarray|是|无|位置或关键字。各帧的报文ID。|
|`data`|bytes &#124; None|否|None|仅关键字。这一块解压后的内容；整块扫描得到的块才有。|
|`positions`|np.ndarray &#124; None|否|None|仅关键字。各帧对象标记在data里的位置；与data同时给出。|
|`messages`|list &#124; None|否|None|仅关键字。逐对象处理时已经建好的全部消息；与data二选一。|
|`start`|float|否|0.0|仅关键字。文件头给出的起始时间（秒）。|
|`message_type`|type &#124; None|否|None|仅关键字。python-can的Message类。|
|`classic`|tuple &#124; None|否|None|仅关键字。全是头版本1的经典CAN帧时的(标志, DLC, 原报文ID)，否则None。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/blf_blocks.py:194`](../../../src/chronaxis/sources/blf_blocks.py#L194)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlock-payloads"></a>
### `BLFBlock.payloads`

取若干经典CAN帧的8个数据字节（只在classic不为None的块上可用）。

```python
BLFBlock.payloads(indexes: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`indexes`|np.ndarray|是|无|位置或关键字。indexes为帧下标数组（0到count-1）。|

#### 返回说明

uint8数组，形状(len(indexes), 8)；每帧实际有效的字节数是它的DLC（不超过8）。

#### 异常说明

TypeError为这一块不是全经典帧（没有按位置取数据的依据）。头版本1的经典帧：对象头32字节，其后通道2、标志1、DLC 1、报文ID 4，再后面是8个数据字节。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/blf_blocks.py:218`](../../../src/chronaxis/sources/blf_blocks.py#L218)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlock-message"></a>
### `BLFBlock.message`

建立第index帧的`can.Message`。

```python
BLFBlock.message(index: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。index为0到count-1的下标。|

#### 返回说明

消息。

#### 异常说明

IndexError为下标越界。

源码：[`src/chronaxis/sources/blf_blocks.py:231`](../../../src/chronaxis/sources/blf_blocks.py#L231)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner"></a>
## `BLFBlockScanner`

按块读一个BLF文件。

状态: `_tail`是上一块末尾没有凑成完整对象的字节；`_finished`表示文件已读完；`_pending`是读容器时遇到、
    要等已读内容交出后再抛的错误。
不变量: 各块的帧按文件顺序首尾相接，合起来就是python-can逐帧读取的全部帧。

```python
BLFBlockScanner(file: BinaryIO, start_timestamp: float, message_type: type, parse_error: type, *, block_bytes: int=4 << 20)
```


源码：[`src/chronaxis/sources/blf_blocks.py:238`](../../../src/chronaxis/sources/blf_blocks.py#L238)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-__init__"></a>
### `BLFBlockScanner.__init__`

接管已读完文件头的文件句柄。

```python
BLFBlockScanner.__init__(file: BinaryIO, start_timestamp: float, message_type: type, parse_error: type, *, block_bytes: int=4 << 20)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|BinaryIO|是|无|位置或关键字。位置在BLF文件头之后的二进制文件。|
|`start_timestamp`|float|是|无|位置或关键字。`can.BLFReader`从文件头得到的起始时间（秒）。|
|`message_type`|type|是|无|位置或关键字。python-can的Message类。|
|`parse_error`|type|是|无|位置或关键字。python-can的BLFParseError类。|
|`block_bytes`|int|否|4 << 20|仅关键字。每块解压后内容的目标字节数；至少读一个容器，所以实际可能更大。|

#### 返回说明

None。

#### 异常说明

ValueError为block_bytes不是正整数。

源码：[`src/chronaxis/sources/blf_blocks.py:246`](../../../src/chronaxis/sources/blf_blocks.py#L246)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-__iter__"></a>
### `BLFBlockScanner.__iter__`

依次给出各块；没有帧的块不给出。

```python
BLFBlockScanner.__iter__() -> Iterator[BLFBlock]
```

参数：无显式参数。


#### 返回说明

迭代器。

#### 异常说明

与python-can读同一文件时相同的错误。

返回类型：Iterator[[BLFBlock](chronaxis.sources.blf_blocks.md#api-BLFBlock)]。

源码：[`src/chronaxis/sources/blf_blocks.py:266`](../../../src/chronaxis/sources/blf_blocks.py#L266)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_fill"></a>
### `BLFBlockScanner._fill`

读若干容器并解压，接在上一块的剩余字节之后。

```python
BLFBlockScanner._fill() -> bytes
```

参数：无显式参数。


#### 返回说明

这一块要扫描的全部字节。

#### 异常说明

不直接抛出；读容器时的错误记在`_pending`，由`__iter__`在交出本块之后抛出。

返回类型：bytes。

源码：[`src/chronaxis/sources/blf_blocks.py:277`](../../../src/chronaxis/sources/blf_blocks.py#L277)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_scan"></a>
### `BLFBlockScanner._scan`

取出一块里的全部帧，并记下没有凑成完整对象的剩余字节。

```python
BLFBlockScanner._scan(data: bytes) -> BLFBlock | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为这一块的全部字节。|

#### 返回说明

这一块的帧；规整时用数组一次取出，否则逐对象处理。

#### 异常说明

与python-can处理同样内容时相同的BLFParseError。

返回类型：[BLFBlock](chronaxis.sources.blf_blocks.md#api-BLFBlock) &#124; None。

源码：[`src/chronaxis/sources/blf_blocks.py:313`](../../../src/chronaxis/sources/blf_blocks.py#L313)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_scan_regular"></a>
### `BLFBlockScanner._scan_regular`

用数组一次取出一块里的全部帧；内容不规整时返回None，不改任何状态。

```python
BLFBlockScanner._scan_regular(data: bytes) -> BLFBlock | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为这一块的全部字节。|

#### 返回说明

帧块；不规整时为None。

#### 异常说明

无。

返回类型：[BLFBlock](chronaxis.sources.blf_blocks.md#api-BLFBlock) &#124; None。

源码：[`src/chronaxis/sources/blf_blocks.py:325`](../../../src/chronaxis/sources/blf_blocks.py#L325)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_runs"></a>
### `BLFBlockScanner._runs`

沿对象逐段前进：一段里各对象长度相同、间隔相同，整段直接看成记录数组（不复制、不逐个解包）。

```python
BLFBlockScanner._runs(data: bytes, size: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。这一块的全部字节。|
|`size`|int|是|无|位置或关键字。data的长度，不小于8。|

#### 返回说明

(各完整对象的标记位置, 各对象长度, 各字段的数组, 最后一个完整对象的结束位置)；遇到这里不处理的情形（对象不足40字节、段太碎、找不到下一个标记）时为None，由`_marks`按一般办法处理。

#### 异常说明

无。依据: python-can每处理完一个对象，就从它的结束位置起在8字节内找下一个"LOBJ"。标记是4个各不相同的字节，两个标记不可能相距不到4字节，所以只要下一个标记在结束位置后4字节以内，找到的就是它，与别处有没有同样的字节无关。

源码：[`src/chronaxis/sources/blf_blocks.py:387`](../../../src/chronaxis/sources/blf_blocks.py#L387)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_marks"></a>
### `BLFBlockScanner._marks`

一般办法：在整块里找出全部"LOBJ"标记，核对它们首尾相接，再按位置取各对象的字段。

```python
BLFBlockScanner._marks(data: bytes, size: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。这一块的全部字节。|
|`size`|int|是|无|位置或关键字。data的长度，不小于8。|

#### 返回说明

与`_runs`相同的四项；内容不规整（标记落在别的对象内部、对象间隔超过4字节等）时为None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/blf_blocks.py:452`](../../../src/chronaxis/sources/blf_blocks.py#L452)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_frame_seconds"></a>
### `BLFBlockScanner._frame_seconds`

把一批对象头里的时间换成秒，结果与python-can逐个用十进制换算的逐位相同。

```python
BLFBlockScanner._frame_seconds(raw: np.ndarray, flags: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。各帧对象头里的时间整数（uint64数组）。|
|`flags`|np.ndarray|是|无|位置或关键字。各帧对象头里的标志（等于1时单位是10微秒，否则是纳秒）。|

#### 返回说明

各帧的秒（float64数组，已加上文件起始时间）。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/blf_blocks.py:500`](../../../src/chronaxis/sources/blf_blocks.py#L500)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_word"></a>
### `BLFBlockScanner._word`

在任意位置读小端32位无符号整数。

```python
BLFBlockScanner._word(octets: np.ndarray, positions: np.ndarray) -> np.ndarray
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`octets`|np.ndarray|是|无|位置或关键字。octets为字节数组|
|`positions`|np.ndarray|是|无|位置或关键字。positions为起始位置。|

#### 返回说明

int64数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/blf_blocks.py:519`](../../../src/chronaxis/sources/blf_blocks.py#L519)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_empty"></a>
### `BLFBlockScanner._empty`

没有帧的块。

```python
BLFBlockScanner._empty() -> BLFBlock
```

参数：无显式参数。


#### 返回说明

帧数为0的块。

#### 异常说明

无。

返回类型：[BLFBlock](chronaxis.sources.blf_blocks.md#api-BLFBlock)。

源码：[`src/chronaxis/sources/blf_blocks.py:524`](../../../src/chronaxis/sources/blf_blocks.py#L524)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BLFBlockScanner-_walk"></a>
### `BLFBlockScanner._walk`

逐对象处理一块，步骤与python-can的`_parse_data`、`_parse_container`逐句对应。

```python
BLFBlockScanner._walk(data: bytes) -> BLFBlock
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为这一块的全部字节。|

#### 返回说明

这一块的帧（消息已全部建好）。

#### 异常说明

BLFParseError为找不到下一个对象或标记不对。

返回类型：[BLFBlock](chronaxis.sources.blf_blocks.md#api-BLFBlock)。

源码：[`src/chronaxis/sources/blf_blocks.py:528`](../../../src/chronaxis/sources/blf_blocks.py#L528)（行号对应 Chronaxis 0.6.0 源码）。
