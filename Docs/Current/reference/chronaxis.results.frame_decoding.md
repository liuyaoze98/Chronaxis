# `chronaxis.results.frame_decoding`

解码导出的取值（CAN-TOOLS-03/B2）：把一批帧按DBC或位段解成每个信号的原始码，并给出各种帧的计数。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节第2、3、5小节，决定见Docs/Decisions/CAN-TOOLS-03.md第4、6、17、25项。

做什么: 输入一组按时间排好的帧（通道、ID、帧型、DLC、数据字节、写出时刻），按（通道、报文ID、帧类型）分组：
    - 选出这种帧用DBC里的哪个报文定义（与分析解码相同的规则，legacy.binding.select_message），以及要导出的信号（DecodedColumn）；
    - 对一组帧整批取各信号的原始码：DBC信号与位段都借PERF-ROUND3-01的整批取值（sources.dbc_columns.MessageColumns.codes），
      取不了的（IEEE浮点、跨9个字节等）逐帧交cantools（只解这一个信号，scaling=False）；
    - 一个信号只在“帧长放得下它、满足位段only_if、属于它的多路复用分支”的帧上取值，其余帧不算它的一次取值（一列里不留空）；
    - 计数：读到的帧、解码的帧、DBC里没有的报文（按通道、ID）、不在配了DBC的通道上、没选中的报文、错误帧、远程帧、
      比DBC短的帧与比DBC长的帧（按报文）、多路页不在DBC里的帧（按报文）。
输出: 通过sink回调交出（DecodedColumn, 写出时刻数组, 原始码数组），每次是一组帧里这个信号取到值的那些帧，时间不减。
写法（物理值、取值表文字、原始码）在写表时才定（results.decoded_csv），这里只存原始码，所以三种写法用的是同一份取值。
多路页不在DBC里（决定第25项）: 多路选择信号照常取值；各分支信号在这一帧没有取值；不中止，按报文计数。
    分析解码（decode_policy为strict或partial）在这种帧上cantools报错后整帧都记为没有值（选择信号也没有）；这里与它不同。
约束: 不读文件；cantools只在需要逐帧取值时用到（在本模块的函数里导入）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MessageColumns](chronaxis.sources.dbc_columns.md#api-MessageColumns)

## 对象导航

|对象|用途|
|---|---|
|[`DecodedColumn`](#api-DecodedColumn)|要导出的一个信号：表头、位版式、取值的办法，以及读的过程中累计的取值次数。|
|[`DecodedColumn.__init__`](#api-DecodedColumn-__init__)|记下信号的身份并备好取值的办法。|
|[`DecodedColumn.codes`](#api-DecodedColumn-codes)|取这些帧上这个信号的原始码（调用方已只留下取得到它的帧）。|
|[`_Kind`](#api-_Kind)|一种帧（通道、报文ID、扩展帧、CAN FD相同）的解码安排，每种帧第一次遇到时定下。|
|[`_Kind.__init__`](#api-_Kind-__init__)|记下各项。|
|[`FrameDecoder`](#api-FrameDecoder)|一次解码导出的取值与计数。|
|[`FrameDecoder.__init__`](#api-FrameDecoder-__init__)|按要导出的报文与信号建好列（导出全部报文时列在读到报文时才建）。|
|[`FrameDecoder._dbc_column`](#api-FrameDecoder-_dbc_column)|取（或建立）一个DBC信号的列；同一信号只有一列。|
|[`FrameDecoder._kind`](#api-FrameDecoder-_kind)|定下一种帧的解码安排（每种帧只算一次）。|
|[`FrameDecoder.decode`](#api-FrameDecoder-decode)|解一组按时间排好的帧，把各信号取到的原始码交给sink。|
|[`FrameDecoder._decode_kind`](#api-FrameDecoder-_decode_kind)|解同一种帧的一组帧。|
|[`FrameDecoder._branch_open`](#api-FrameDecoder-_branch_open)|一个多路选择信号自己的上级分支是否成立（多层多路复用时用）。|
|[`FrameDecoder._selector`](#api-FrameDecoder-_selector)|一个多路选择信号在这组帧上的值（换算后取整），一组帧里只算一次。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from types import SimpleNamespace
from .direct_frames import EXTENDED_BIT, KIND_ERROR, KIND_FD, KIND_REMOTE
```

</details>

<a id="api-DecodedColumn"></a>
## `DecodedColumn`

要导出的一个信号：表头、位版式、取值的办法，以及读的过程中累计的取值次数。

不变量: 同一个DecodedColumn的取值按写出时刻不减地交出（调用方保证帧按时间排好）。

```python
DecodedColumn(key: tuple, layout: 'SignalLayout', channel: int, frame_id: int, is_extended: 'bool | None', message: 'cantools.database.can.Message | None', dbc: 'str | None', name: str, unit: 'str | None', order: tuple, target: 'FrameTarget | None'=None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('key', 'layout', 'channel', 'frame_id', 'is_extended', 'message', 'dbc', 'name', 'unit', 'header', 'order', 'target', 'needed', 'table', 'formats', 'selectors', 'dtype', 'count', 'first_ns', 'last_ns', 'files')|写表时填：所在的文件名。|

源码：[`src/chronaxis/results/frame_decoding.py:32`](../../../src/chronaxis/results/frame_decoding.py#L32)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DecodedColumn-__init__"></a>
### `DecodedColumn.__init__`

记下信号的身份并备好取值的办法。

```python
DecodedColumn.__init__(key: tuple, layout: 'SignalLayout', channel: int, frame_id: int, is_extended: 'bool | None', message: 'cantools.database.can.Message | None', dbc: 'str | None', name: str, unit: 'str | None', order: tuple, target: 'FrameTarget | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|tuple|是|无|位置或关键字。区分信号的键（DBC信号为(通道, 报文定义的id, 信号名)，位段为(通道, 'bits', 名字)）；|
|`layout`|SignalLayout|是|无|位置或关键字。位版式（planning.frame_signals）；|
|`channel`|int|是|无|位置或关键字。写出时的通道（从1起）；|
|`frame_id`|int|是|无|位置或关键字。报文ID；|
|`is_extended`|bool &#124; None|是|无|位置或关键字。报文是否扩展帧；位段没写时为None；|
|`message`|cantools.database.can.Message &#124; None|是|无|位置或关键字。DBC报文定义；位段为None；|
|`dbc`|str &#124; None|是|无|位置或关键字。DBC文件名（不含目录）；位段为None；|
|`name`|str|是|无|位置或关键字。表头里的名字（DBC信号名或位段信号的name）；|
|`unit`|str &#124; None|是|无|位置或关键字。单位；没有时为None；|
|`order`|tuple|是|无|位置或关键字。列的先后（通道、报文ID、DBC信号在前位段在后、在报文或signals里的先后）；|
|`target`|FrameTarget &#124; None|否|None|位置或关键字。signals里查到的那一项，用来核对帧类型（写了is_fd等时）；messages与全部报文时为None。|

#### 返回说明

None。

#### 异常说明

cantools构造位格式的错误原样传出。

返回类型：None。

源码：[`src/chronaxis/results/frame_decoding.py:60`](../../../src/chronaxis/results/frame_decoding.py#L60)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DecodedColumn-codes"></a>
### `DecodedColumn.codes`

取这些帧上这个信号的原始码（调用方已只留下取得到它的帧）。

```python
DecodedColumn.codes(payloads: np.ndarray, lengths: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。uint8矩阵(N, 宽)，宽不小于needed与报文长度，帧长以外的字节为0；|
|`lengths`|np.ndarray|是|无|位置或关键字。各帧的数据字节数（int64，都不小于needed）。|

#### 返回说明

self.dtype的数组，形状(N,)。

#### 异常说明

cantools逐帧取值的错误原样传出。做法: 先整批取（与cantools逐帧取原始码相同）；整批取不了时逐帧交cantools，只解这一个信号。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_decoding.py:99`](../../../src/chronaxis/results/frame_decoding.py#L99)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Kind"></a>
## `_Kind`

一种帧（通道、报文ID、扩展帧、CAN FD相同）的解码安排，每种帧第一次遇到时定下。

```python
_Kind(category: str, message: object, columns: tuple, table: object, pages: tuple) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('category', 'message', 'columns', 'table', 'pages')|各多路选择信号与DBC定义了的页。|

源码：[`src/chronaxis/results/frame_decoding.py:121`](../../../src/chronaxis/results/frame_decoding.py#L121)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Kind-__init__"></a>
### `_Kind.__init__`

记下各项。

```python
_Kind.__init__(category: str, message: object, columns: tuple, table: object, pages: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`category`|str|是|无|位置或关键字。DECODED、NOT_IN_DBC、NO_DBC或NOT_CHOSEN；message (object): 选中的DBC报文定义或None；|
|`message`|object|是|无|位置或关键字。message (object): 选中的DBC报文定义或None|
|`columns`|tuple|是|无|位置或关键字。要导出的DecodedColumn；table (object): 报文的整批取值对象（MessageColumns）或None；|
|`table`|object|是|无|位置或关键字。table (object): 报文的整批取值对象（MessageColumns）或None|
|`pages`|tuple|是|无|位置或关键字。报文里各多路选择信号：(cantools定义, 至少几个字节, DBC里定义了的取值数组)，用来数多路页不在DBC里的帧。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_decoding.py:130`](../../../src/chronaxis/results/frame_decoding.py#L130)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder"></a>
## `FrameDecoder`

一次解码导出的取值与计数。

状态: columns为全部要导出的信号（按建立的先后；导出全部报文时随报文出现逐个建立）；counts与按报文、按ID的计数在读的过程中累加。

```python
FrameDecoder(dbcs: 'DbcChannels', choice: 'DecodeChoice') -> None
```


源码：[`src/chronaxis/results/frame_decoding.py:141`](../../../src/chronaxis/results/frame_decoding.py#L141)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-__init__"></a>
### `FrameDecoder.__init__`

按要导出的报文与信号建好列（导出全部报文时列在读到报文时才建）。

```python
FrameDecoder.__init__(dbcs: 'DbcChannels', choice: 'DecodeChoice') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dbcs`|DbcChannels|是|无|位置或关键字。各通道的DBC；choice (DecodeChoice): 要导出哪些信号（can_decode.read_choice的结果）。|
|`choice`|DecodeChoice|是|无|位置或关键字。choice (DecodeChoice): 要导出哪些信号（can_decode.read_choice的结果）。|

#### 返回说明

None。

#### 异常说明

cantools构造位格式的错误原样传出。

返回类型：None。

源码：[`src/chronaxis/results/frame_decoding.py:147`](../../../src/chronaxis/results/frame_decoding.py#L147)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-_dbc_column"></a>
### `FrameDecoder._dbc_column`

取（或建立）一个DBC信号的列；同一信号只有一列。

```python
FrameDecoder._dbc_column(channel: int, dbc: 'DbcFile', message: object, signal: object, target: 'FrameTarget | None') -> DecodedColumn
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。通道；dbc (DbcFile): 这个通道的DBC；message (object): cantools报文定义；signal (object): cantools信号；|
|`dbc`|DbcFile|是|无|位置或关键字。dbc (DbcFile): 这个通道的DBC|
|`message`|object|是|无|位置或关键字。message (object): cantools报文定义|
|`signal`|object|是|无|位置或关键字。signal (object): cantools信号|
|`target`|FrameTarget &#124; None|是|无|位置或关键字。signals里查到的那一项（核对帧类型用）；messages与全部报文时为None。|

#### 返回说明

DecodedColumn。

#### 异常说明

cantools构造位格式的错误原样传出。

返回类型：[DecodedColumn](chronaxis.results.frame_decoding.md#api-DecodedColumn)。

源码：[`src/chronaxis/results/frame_decoding.py:183`](../../../src/chronaxis/results/frame_decoding.py#L183)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-_kind"></a>
### `FrameDecoder._kind`

定下一种帧的解码安排（每种帧只算一次）。

```python
FrameDecoder._kind(channel: int, frame_id: int, extended: bool, fd: bool) -> _Kind
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。写出时的通道；frame_id (int): 报文ID（不含扩展帧标志）；extended (bool): 是否扩展帧；fd (bool): 是否CAN FD帧。|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID（不含扩展帧标志）|
|`extended`|bool|是|无|位置或关键字。extended (bool): 是否扩展帧|
|`fd`|bool|是|无|位置或关键字。fd (bool): 是否CAN FD帧。|

#### 返回说明

_Kind。

#### 异常说明

ValueError为DBC里同一ID同一帧类型有几份定义、实际帧也分不清用哪一份。

返回类型：[_Kind](chronaxis.results.frame_decoding.md#api-_Kind)。

源码：[`src/chronaxis/results/frame_decoding.py:199`](../../../src/chronaxis/results/frame_decoding.py#L199)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-decode"></a>
### `FrameDecoder.decode`

解一组按时间排好的帧，把各信号取到的原始码交给sink。

```python
FrameDecoder.decode(kind: np.ndarray, channel: np.ndarray, identifier: np.ndarray, dlc: np.ndarray, data: np.ndarray, special: 'np.ndarray | None', times: np.ndarray, sink: 'Callable') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。帧型（direct_frames.KIND_*，uint8）；|
|`channel`|np.ndarray|是|无|位置或关键字。写出时的通道（从1起，改号以后）；|
|`identifier`|np.ndarray|是|无|位置或关键字。报文ID，最高位为扩展帧标志（经典帧；错误帧与CAN FD帧的ID从special里取）；|
|`dlc`|np.ndarray|是|无|位置或关键字。DLC编码（经典帧）；|
|`data`|np.ndarray|是|无|位置或关键字。数据字节(N, 8)（经典帧，DLC以外为0）；|
|`special`|np.ndarray &#124; None|是|无|位置或关键字。与帧数等长的对象数组，错误帧与CAN FD帧放原帧（LegacyRawFrame），其余为None；没有时为None；|
|`times`|np.ndarray|是|无|位置或关键字。各帧的写出时刻（int64纳秒，不减）；|
|`sink`|Callable|是|无|位置或关键字。sink(DecodedColumn, 写出时刻数组, 原始码数组)，每次交出一个信号在一组帧上的取值。|

#### 返回说明

None（计数累加在self上）。

#### 异常说明

ValueError为DBC里同一ID的定义分不清；cantools逐帧取值的错误原样传出。

返回类型：None。

源码：[`src/chronaxis/results/frame_decoding.py:244`](../../../src/chronaxis/results/frame_decoding.py#L244)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-_decode_kind"></a>
### `FrameDecoder._decode_kind`

解同一种帧的一组帧。

```python
FrameDecoder._decode_kind(plan: _Kind, members: np.ndarray, data: np.ndarray, wide: 'dict | None', lengths: np.ndarray, times: np.ndarray, sink: 'Callable') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[_Kind](chronaxis.results.frame_decoding.md#api-_Kind)|是|无|位置或关键字。这种帧的解码安排；members (np.ndarray): 这组帧在本批里的下标（时间先后）；data (np.ndarray): 本批的数据字节(N, 8)；|
|`members`|np.ndarray|是|无|位置或关键字。members (np.ndarray): 这组帧在本批里的下标（时间先后）|
|`data`|np.ndarray|是|无|位置或关键字。data (np.ndarray): 本批的数据字节(N, 8)|
|`wide`|dict &#124; None|是|无|位置或关键字。多于8个字节的FD帧数据（下标→bytes）；lengths (np.ndarray): 各帧的数据字节数；|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各帧的数据字节数|
|`times`|np.ndarray|是|无|位置或关键字。各帧的写出时刻；sink (Callable): 见decode。|
|`sink`|Callable|是|无|位置或关键字。sink (Callable): 见decode。|

#### 返回说明

None。

#### 异常说明

同decode。

返回类型：None。

源码：[`src/chronaxis/results/frame_decoding.py:305`](../../../src/chronaxis/results/frame_decoding.py#L305)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-_branch_open"></a>
### `FrameDecoder._branch_open`

一个多路选择信号自己的上级分支是否成立（多层多路复用时用）。

```python
FrameDecoder._branch_open(plan: _Kind, signal: object, payloads: np.ndarray, size: np.ndarray, selected: dict) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[_Kind](chronaxis.results.frame_decoding.md#api-_Kind)|是|无|位置或关键字。解码安排；signal (object): 选择信号的cantools定义；payloads (np.ndarray): 数据字节；|
|`signal`|object|是|无|位置或关键字。signal (object): 选择信号的cantools定义|
|`payloads`|np.ndarray|是|无|位置或关键字。payloads (np.ndarray): 数据字节|
|`size`|np.ndarray|是|无|位置或关键字。帧长；selected (dict): 已算出的选择信号值。|
|`selected`|dict|是|无|位置或关键字。selected (dict): 已算出的选择信号值。|

#### 返回说明

bool数组；没有上级时全为True。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_decoding.py:353`](../../../src/chronaxis/results/frame_decoding.py#L353)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-FrameDecoder-_selector"></a>
### `FrameDecoder._selector`

一个多路选择信号在这组帧上的值（换算后取整），一组帧里只算一次。

```python
FrameDecoder._selector(plan: _Kind, signal: object, payloads: np.ndarray, selected: dict) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[_Kind](chronaxis.results.frame_decoding.md#api-_Kind)|是|无|位置或关键字。解码安排；signal (object): 选择信号的cantools定义；payloads (np.ndarray): 数据字节；|
|`signal`|object|是|无|位置或关键字。signal (object): 选择信号的cantools定义|
|`payloads`|np.ndarray|是|无|位置或关键字。payloads (np.ndarray): 数据字节|
|`selected`|dict|是|无|位置或关键字。这组帧已算出的选择信号值（会补进去）。|

#### 返回说明

int64数组（帧长不够的帧上是无意义的值，由调用方按帧长去掉）。

#### 异常说明

cantools逐帧取值的错误原样传出。做法: 与cantools相同，用换算后的值比多路编号（Message._get_mux_number取int）；系数为1、偏移为0时就是原始码。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_decoding.py:371`](../../../src/chronaxis/results/frame_decoding.py#L371)（行号对应 Chronaxis 0.6.0 源码）。
