# `chronaxis.results.channel_map`

报文文件转换时给某个文件的报文改通道号（CHANNEL-MERGE-01，BL-10）。

2026-12-16 | [school] liuyaoze。用户要求：同一事件的几个通道分别录成了不同的文件（例如两台记录仪各录一路，都记成通道1），
合成一个文件时要能把其中一份改记成别的通道，否则合并后两路分不开。

写法:
    整份改号——这个文件的报文全部改记为一个通道：命令行`--channel-map B.blf=2`，转换配置文件项`{path: B.blf, channel_map: 2}`，
        Python `channel_map={'B.blf': 2}`。文件里出现第二个通道时报错（不把两路并成一路）。
    逐通道改号——文件有几个通道时逐个写：`--channel-map B.blf:1=3`，配置`channel_map: {"1": 3, "2": 4}`，
        Python `{'B.blf': {1: 3, 2: 4}}`；没写的通道不变。
    通道号从1起，与inspect的“通道1”、按通道筛选的--channel一致。新通道号为1至255（BLF的64字节CAN FD对象只用1个字节记通道）。
做法:
    直接导出（results.direct_frame_export）读每个文件的每一批帧时，先用ChannelState.apply按本文件的改号换掉帧字段里的通道，
    之后的筛选、归并与写出都只看新通道号；同格式照抄原行或原对象时，写出前由rewrite_asc_lines、rewrite_blf_objects
    把行里的通道数字或对象里的通道字段换成新值（row_channels给出每帧的新通道）。
    ChannelState同时记下本文件读到的原通道与改号后的通道：转换结束时据此判断写了没用上的改号、交叠文件是否同时录制的不同通道。
本模块不读写文件。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)

## 对象导航

|对象|用途|
|---|---|
|[`ChannelMap`](#api-ChannelMap)|一个文件的通道改号。|
|[`ChannelMap.words`](#api-ChannelMap-words)|写成转换记录里的英文说明。|
|[`ChannelMap.to_record`](#api-ChannelMap-to_record)|写成转换记录（JSON）里的值，与配置写法相同。|
|[`_number`](#api-_number)|读一个通道号。|
|[`channel_map_from_value`](#api-channel_map_from_value)|读配置文件项或Python参数里的一个改号。|
|[`parse_channel_map_option`](#api-parse_channel_map_option)|读命令行的一个--channel-map。|
|[`row_channels`](#api-row_channels)|给出一批帧每帧的通道号（从1起）。|
|[`ChannelState`](#api-ChannelState)|一个文件在一次导出里的通道情况。|
|[`ChannelState.__init__`](#api-ChannelState-__init__)|保存改号与文件名。|
|[`ChannelState.apply`](#api-ChannelState-apply)|记下一批帧的通道，有改号时换成新通道。|
|[`ChannelState.unused`](#api-ChannelState-unused)|写了却没用上的逐通道改号（文件里没有那个原通道）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from .direct_frames import FrameColumns, KIND_REMOTE
```

</details>

<a id="api-ChannelMap"></a>
## `ChannelMap`

一个文件的通道改号。

whole为整份改记的通道号（int），逐通道改号时为None；pairs为((原通道, 新通道), ...)，按原通道从小到大，整份改号时为空；
label为用户的写法（报错与记录里引用，例如'--channel-map B.blf=2'或'$.sources[0].paths[1].channel_map'）。
不变量: whole与pairs恰有一个有内容；通道号都是正整数，新通道号不超过NEW_CHANNEL_MAX。

```python
class ChannelMap
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`whole`|int &#124; None|是|无|整份改记的通道号；逐通道改号时为None。|
|`pairs`|tuple|是|无|((原通道, 新通道), ...)；整份改号时为空元组。|
|`label`|str|是|无|用户的写法，报错与转换记录引用。|

源码：[`src/chronaxis/results/channel_map.py:33`](../../../src/chronaxis/results/channel_map.py#L33)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelMap-words"></a>
### `ChannelMap.words`

写成转换记录里的英文说明。

```python
ChannelMap.words() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如'all frames -> channel 2'或'channel 1 -> 3, channel 2 -> 4'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/channel_map.py:45`](../../../src/chronaxis/results/channel_map.py#L45)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelMap-to_record"></a>
### `ChannelMap.to_record`

写成转换记录（JSON）里的值，与配置写法相同。

```python
ChannelMap.to_record() -> 'int | dict'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int（整份改号）或{'原通道': 新通道}。

#### 异常说明

无。

返回类型：int &#124; dict。

源码：[`src/chronaxis/results/channel_map.py:51`](../../../src/chronaxis/results/channel_map.py#L51)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_number"></a>
## `_number`

读一个通道号。

```python
_number(value: 'int | str', where: str, upper: int, what: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; str|是|无|位置或关键字。整数；原通道（what为'old'）另可写只含数字的文字（配置里映射的键都是文字）；|
|`where`|str|是|无|位置或关键字。报错位置；upper (int): 上限（含）；what (str): 'new'或'old'。|
|`upper`|int|是|无|位置或关键字。upper (int): 上限（含）|
|`what`|str|是|无|位置或关键字。原通道（what为'old'）另可写只含数字的文字（配置里映射的键都是文字）；what (str): 'new'或'old'。|

### 返回说明

int。

### 异常说明

ValueError为不是正整数或超出1至upper（报错文字以where开头，英文）。

返回类型：int。

源码：[`src/chronaxis/results/channel_map.py:56`](../../../src/chronaxis/results/channel_map.py#L56)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-channel_map_from_value"></a>
## `channel_map_from_value`

读配置文件项或Python参数里的一个改号。

```python
channel_map_from_value(value: 'int | dict', where: str, label: str) -> ChannelMap
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; dict|是|无|位置或关键字。整数为整份改号；dict为逐通道改号{原通道: 新通道}（键可以是整数或数字文字）。|
|`where`|str|是|无|位置或关键字。报错位置，例如'$.sources[0].paths[1].channel_map'。|
|`label`|str|是|无|位置或关键字。记在ChannelMap里的写法，报错与记录里引用。|

### 返回说明

ChannelMap。

### 异常说明

ValueError为写法不对（英文，以where开头）。

返回类型：[ChannelMap](chronaxis.results.channel_map.md#api-ChannelMap)。

源码：[`src/chronaxis/results/channel_map.py:71`](../../../src/chronaxis/results/channel_map.py#L71)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-parse_channel_map_option"></a>
## `parse_channel_map_option`

读命令行的一个--channel-map。

```python
parse_channel_map_option(text: str, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。“文件=新号”或“文件:原号=新号”，文件可以是文件名、路径或带*、?的通配符。|
|`where`|str|是|无|位置或关键字。报错位置，例如'--channel-map'。|

### 返回说明

(文件写法str, 原通道int或None, 新通道int)。

### 异常说明

ValueError为写法不对（英文，以where开头）。

返回类型：tuple。

源码：[`src/chronaxis/results/channel_map.py:91`](../../../src/chronaxis/results/channel_map.py#L91)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-row_channels"></a>
## `row_channels`

给出一批帧每帧的通道号（从1起）。

```python
row_channels(kind: np.ndarray, columns: FrameColumns) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。一批帧的帧型（KIND_*，uint8）。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。这批帧的字段，错误帧、CAN FD帧在special里放原帧。|

### 返回说明

int64数组，长度与kind相同；原帧没有整数通道时为-1。

### 异常说明

无。做法: 经典数据帧与远程帧直接取channel列；逐帧处理的帧（帧型大于远程帧）从原帧取通道（原帧通道从0起，加1）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/channel_map.py:108`](../../../src/chronaxis/results/channel_map.py#L108)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelState"></a>
## `ChannelState`

一个文件在一次导出里的通道情况。

mapping为本文件的改号（ChannelMap）或None（只记通道、不改号）；name为文件名（报错用）。
original为读到的原通道号集合，mapped为改号后的通道号集合（没有改号时与original相同）；都只增不减。

```python
ChannelState(mapping: 'ChannelMap | None', name: str) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('mapping', 'name', 'original', 'mapped')|限定实例内部可保存的属性名（mapping、name、original、mapped）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/channel_map.py:126`](../../../src/chronaxis/results/channel_map.py#L126)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelState-__init__"></a>
### `ChannelState.__init__`

保存改号与文件名。

```python
ChannelState.__init__(mapping: 'ChannelMap | None', name: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`mapping`|[ChannelMap](chronaxis.results.channel_map.md#api-ChannelMap) &#124; None|是|无|位置或关键字。本文件的改号；None表示只记下通道、不改号。|
|`name`|str|是|无|位置或关键字。文件名，报错时引用。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/channel_map.py:135`](../../../src/chronaxis/results/channel_map.py#L135)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelState-apply"></a>
### `ChannelState.apply`

记下一批帧的通道，有改号时换成新通道。

```python
ChannelState.apply(kind: np.ndarray, columns: FrameColumns) -> FrameColumns
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。这一批帧的帧型（KIND_*）。|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。这一批的帧字段（不修改）。|

#### 返回说明

新的FrameColumns（没有改号或通道都没变时返回原对象）。

#### 异常说明

ValueError为整份改号的文件里读到第二个通道（英文，说明怎么逐通道写）。

返回类型：[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)。

源码：[`src/chronaxis/results/channel_map.py:146`](../../../src/chronaxis/results/channel_map.py#L146)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ChannelState-unused"></a>
### `ChannelState.unused`

写了却没用上的逐通道改号（文件里没有那个原通道）。

```python
ChannelState.unused() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[(原通道, 新通道)]。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/channel_map.py:189`](../../../src/chronaxis/results/channel_map.py#L189)（行号对应 Chronaxis 0.6.0 源码）。
