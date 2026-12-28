# `chronaxis.results.direct_mdf`

直接导出的MF4部分：整批读一个MF4文件的CAN帧，交给与ASC、BLF共用的归并、筛选、改写与写出（MF4-01/A6）。

输入: MDFSpec与内存额度。输出: FrameBatch（总带帧字段；MF4来源一律由帧字段生成目标格式）。
流程: 构造时打开文件头取时间常数，随即关闭；batches()再打开，按sources.mdf给出的整批CANFrames逐批交出。
约束: 时间全程整数纳秒，分析时间与记录时刻都只差一个固定值；错误帧与CAN FD帧放进special保留原帧，其余只有数组。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)、[MDFRead](chronaxis.sources.mdf.md#api-MDFRead)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)

## 对象导航

|对象|用途|
|---|---|
|[`MDFFileScanner`](#api-MDFFileScanner)|一个MF4文件的整批读取，对外的属性与方法同BLFFileScanner。|
|[`MDFFileScanner.__init__`](#api-MDFFileScanner-__init__)|打开文件头，确定时间常数。|
|[`MDFFileScanner.analysis_ns`](#api-MDFFileScanner-analysis_ns)|帧的时间换成分析时间。|
|[`MDFFileScanner.rebuild_delta`](#api-MDFFileScanner-rebuild_delta)|导出时钟减分析时间，供报文重建判断相邻两帧能否插值。|
|[`MDFFileScanner.frame_line`](#api-MDFFileScanner-frame_line)|MF4是二进制文件，没有行号。|
|[`MDFFileScanner.batches`](#api-MDFFileScanner-batches)|从头读文件，逐批交出全部帧。|
|[`frame_columns`](#api-frame_columns)|换成各格式共用的帧字段。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Iterator
from ..sources.mdf import MDFRead, MDFSpec
from ..sources.mdf_can import CANFrames
from .direct_frames import KIND_ERROR, FrameBatch, FrameColumns
```

</details>

<a id="api-MDFFileScanner"></a>
## `MDFFileScanner`

一个MF4文件的整批读取，对外的属性与方法同BLFFileScanner。

字段: key_base、out_base加上帧的时间就是分析时间、导出时钟；anchor_ns为日期参照，没有日期时为None；
zone为文件头开始时刻的时差：(分钟,)，()为只知道是UTC，None为当地时刻、没有日期或由start给出（写MF4时照抄，见MF4Output.finish）；frames为已交出的帧数；empty恒为False。

```python
MDFFileScanner(spec: MDFSpec, budget: object, *, check_cancel: object=None, pool: object=None) -> None
```


源码：[`src/chronaxis/results/direct_mdf.py:16`](../../../src/chronaxis/results/direct_mdf.py#L16)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFFileScanner-__init__"></a>
### `MDFFileScanner.__init__`

打开文件头，确定时间常数。

```python
MDFFileScanner.__init__(spec: MDFSpec, budget: object, *, check_cancel: object=None, pool: object=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)|是|无|位置或关键字。声明；budget (object): 内存额度；check_cancel (object): 可选的无参取消回调；|
|`budget`|object|是|无|位置或关键字。budget (object): 内存额度|
|`check_cancel`|object|否|None|仅关键字。check_cancel (object): 可选的无参取消回调|
|`pool`|object|否|None|仅关键字。可选线程池，用来解压。|

#### 返回说明

None。

#### 异常说明

见MDFRead；类型不对为TypeError。

返回类型：None。

源码：[`src/chronaxis/results/direct_mdf.py:23`](../../../src/chronaxis/results/direct_mdf.py#L23)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFFileScanner-analysis_ns"></a>
### `MDFFileScanner.analysis_ns`

帧的时间换成分析时间。

```python
MDFFileScanner.analysis_ns(stamp_ns: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。int64纳秒。|

#### 返回说明

int64数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_mdf.py:34`](../../../src/chronaxis/results/direct_mdf.py#L34)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFFileScanner-rebuild_delta"></a>
### `MDFFileScanner.rebuild_delta`

导出时钟减分析时间，供报文重建判断相邻两帧能否插值。

```python
MDFFileScanner.rebuild_delta(legacy: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`legacy`|bool|是|无|位置或关键字。不使用，只对旧BLF来源有区别。|

#### 返回说明

纳秒。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_mdf.py:38`](../../../src/chronaxis/results/direct_mdf.py#L38)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFFileScanner-frame_line"></a>
### `MDFFileScanner.frame_line`

MF4是二进制文件，没有行号。

```python
MDFFileScanner.frame_line(batch: FrameBatch, index: int, ordinal: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。不使用；index (int): 第几帧，不使用；ordinal (int): 文件里的帧序号，不使用。|
|`index`|int|是|无|位置或关键字。index (int): 第几帧，不使用|
|`ordinal`|int|是|无|位置或关键字。ordinal (int): 文件里的帧序号，不使用。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_mdf.py:42`](../../../src/chronaxis/results/direct_mdf.py#L42)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFFileScanner-batches"></a>
### `MDFFileScanner.batches`

从头读文件，逐批交出全部帧。

```python
MDFFileScanner.batches() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

FrameBatch的迭代器。

#### 异常说明

见MDFRead与CANGroups.frames。

返回类型：Iterator。

源码：[`src/chronaxis/results/direct_mdf.py:46`](../../../src/chronaxis/results/direct_mdf.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-frame_columns"></a>
## `frame_columns`

换成各格式共用的帧字段。

```python
frame_columns(frames: CANFrames) -> FrameColumns
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|[CANFrames](chronaxis.sources.mdf_can.md#api-CANFrames)|是|无|位置或关键字。一批。|

### 返回说明

FrameColumns。

### 异常说明

无。读取器已核对CAN FD帧的字节数与DLC相符，所以只有错误帧要放原帧。

返回类型：[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)。

源码：[`src/chronaxis/results/direct_mdf.py:55`](../../../src/chronaxis/results/direct_mdf.py#L55)（行号对应 Chronaxis 0.7.0 源码）。
