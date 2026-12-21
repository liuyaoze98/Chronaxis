# `chronaxis.results.frame_pieces`

把一路报文输出按时长或帧数切成几份（CAN-TOOLS-02，BL-04）：切分规则与“每帧属于第几份”的数组计算。

做什么: 转换命令的--piece-duration、--piece-frames（配置outputs.can_frames.pieces，Python参数piece_duration、piece_frames）
    给出一个PieceRule；直接导出写出时，对每一路输出（合成一个文件时整路一份，按源文件分开写出时每个源文件一路）
    用PieceStream逐批算出每帧属于第几份，同一份的帧写进同一个文件。
怎样切:
    按时长：第k份为[起点+k×时长, 起点+(k+1)×时长)，左闭右开，正好落在分界的帧归下一份；起点由调用方给（截取段的起点），
        没有时取这一路的第一帧。时间用分析时间（归并用的时间），与截取段的起止是同一种时间。
    按帧数：按写出的先后每满N帧换下一份，最后一份可以不满。
    序号：只给真正有帧的份编号，从1起连续，不跳号（某个时长里一帧都没有时不占序号）。
输入输出: numpy数组（int64分析时间）；不读写文件。
约束: 同一路里传入的时间必须不减（直接导出按归并先后写出，本来就不减）；违反时抛ValueError，不在这里重排。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`PieceRule`](#api-PieceRule)|切分规则：duration_ns与frames恰好给一个。|
|[`PieceRule.__post_init__`](#api-PieceRule-__post_init__)|核对恰好给了一种切法且为正整数。|
|[`PieceRule.words`](#api-PieceRule-words)|写成转换记录与屏幕摘要里的一句英文。|
|[`PieceRule.to_record`](#api-PieceRule-to_record)|转换记录里的写法。|
|[`PieceStream`](#api-PieceStream)|一路输出的切分状态：起点、已写帧数、当前份的原始编号与连续序号。|
|[`PieceStream.__init__`](#api-PieceStream-__init__)|建立还没有帧的状态。|
|[`PieceStream.assign`](#api-PieceStream-assign)|给这一路接下来的一批帧算出各自的连续序号（从1起），并推进状态。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
```

</details>

<a id="api-PieceRule"></a>
## `PieceRule`

切分规则：duration_ns与frames恰好给一个。

duration_ns为每份的时长（纳秒，正整数）；frames为每份的帧数（正整数）；text为用户原样写的时长文字（例如'600s'），
按帧数切时为None，转换记录照它写。

```python
class PieceRule
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`duration_ns`|int &#124; None|否|None|每份最多多长时间（纳秒）；按帧数切时为None。|
|`frames`|int &#124; None|否|None|每份最多多少帧；按时长切时为None。|
|`text`|str &#124; None|否|None|用户写的时长原文，例如'600s'；按帧数切时为None。|

源码：[`src/chronaxis/results/frame_pieces.py:21`](../../../src/chronaxis/results/frame_pieces.py#L21)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceRule-__post_init__"></a>
### `PieceRule.__post_init__`

核对恰好给了一种切法且为正整数。

```python
PieceRule.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ValueError为两种都给、都没给或不是正整数。

返回类型：None。

源码：[`src/chronaxis/results/frame_pieces.py:32`](../../../src/chronaxis/results/frame_pieces.py#L32)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceRule-words"></a>
### `PieceRule.words`

写成转换记录与屏幕摘要里的一句英文。

```python
PieceRule.words() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如'every 600 s'、'every 1,000,000 frames'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_pieces.py:42`](../../../src/chronaxis/results/frame_pieces.py#L42)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceRule-to_record"></a>
### `PieceRule.to_record`

转换记录里的写法。

```python
PieceRule.to_record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

{'duration_ns': 整数, 'duration': 原文}或{'frames': 整数}。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_pieces.py:51`](../../../src/chronaxis/results/frame_pieces.py#L51)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceStream"></a>
## `PieceStream`

一路输出的切分状态：起点、已写帧数、当前份的原始编号与连续序号。

不变量: number为最近一份的连续序号（还没有帧时为0）；raw为它按规则算出的原始编号（按时长时是第几个时长，
按帧数时是第几个N帧），同一路里raw只增不减；count为这一路已经分好的帧数；origin为按时长切时的起点（还没定时为None）。

```python
PieceStream(rule: PieceRule, origin: 'int | None'=None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('rule', 'origin', 'count', 'raw', 'number', 'last')|状态各项，含义见类说明；last为上一批最后一帧的时间。|

源码：[`src/chronaxis/results/frame_pieces.py:58`](../../../src/chronaxis/results/frame_pieces.py#L58)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceStream-__init__"></a>
### `PieceStream.__init__`

建立还没有帧的状态。

```python
PieceStream.__init__(rule: PieceRule, origin: 'int | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|[PieceRule](chronaxis.results.frame_pieces.md#api-PieceRule)|是|无|位置或关键字。切分规则；origin (int &#124; None): 按时长切时的起点（分析时间纳秒），None表示取这一路的第一帧。|
|`origin`|int &#124; None|否|None|位置或关键字。origin (int &#124; None): 按时长切时的起点（分析时间纳秒），None表示取这一路的第一帧。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_pieces.py:67`](../../../src/chronaxis/results/frame_pieces.py#L67)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-PieceStream-assign"></a>
### `PieceStream.assign`

给这一路接下来的一批帧算出各自的连续序号（从1起），并推进状态。

```python
PieceStream.assign(times: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。这批帧的分析时间，int64一维，按写出先后排列、不减；按帧数切时只用它的长度。|

#### 返回说明

与times等长的int64数组，每帧所属份的连续序号。

#### 异常说明

ValueError为按时长切时时间倒退，或有帧早于起点。做法: 先按规则算原始编号（数组整除），再把原始编号换成连续序号：与上一批最后一份相同的原始编号沿用原序号，每出现一个新的原始编号序号加一。原始编号在一批里不减，所以只要数“变了几次”。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_pieces.py:76`](../../../src/chronaxis/results/frame_pieces.py#L76)（行号对应 Chronaxis 0.6.0 源码）。
