# `chronaxis.results.frame_filter`

按报文ID与通道筛选要写出的报文（CAN-TOOLS-01/C1，BL-03）。

2026-12-15 | [school] liuyaoze。用户要求报文文件转换与分析配置的报文导出都能按ID或通道只写出一部分报文。

写法: ids只保留这些ID，exclude_ids去掉这些ID，channels只保留这些通道；三项都可省，至少写一项。
    ID写一个数（十六进制写0x开头，例如0x1E5；否则按十进制，例如485）或一个范围“0x100-0x1FF”（两端都含）；
    配置里也可以直接写整数。通道从1起，与配置的dbc_by_channel、inspect的“通道1”一致。
规则: ID按数值比较，标准帧与扩展帧数值相同时都算（用户2026-12-15确认）；写了ids又写exclude_ids时先选后去。
    错误帧没有ID：写了ids时不保留；只写exclude_ids或channels时按通道决定。远程帧与CAN FD帧按ID与通道筛选。
做法: 直接导出（results.direct_frame_export）每读一批帧，用FrameFilter.mask按帧字段算出数组掩码，去掉不要的帧后再归并、
    截取与写出；逐帧导出（results.frame_exports）用FrameFilter.accepts逐帧判断。两条路径的结果相同。
    不要的帧不写出、不计帧数；同格式照抄原行、原对象的写法不变。
FilterSeen在筛选的同时记下文件里出现过的ID与通道，只在筛选后一帧都没有时用来报错，提示文件里实际有哪些。
本模块不读写文件。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_id_text`](#api-_id_text)|把ID写成十六进制文字。|
|[`_single_id`](#api-_single_id)|读一个ID的文字。|
|[`parse_id_ranges`](#api-parse_id_ranges)|读一组ID或ID范围。|
|[`parse_channels`](#api-parse_channels)|读一组通道号。|
|[`_within`](#api-_within)|判断各ID是否落在任一范围内。|
|[`FilterSeen`](#api-FilterSeen)|筛选时顺带记下文件里出现过的报文ID与通道（不论是否保留），供“筛选后一帧都没有”的报错使用。|
|[`FilterSeen.__init__`](#api-FilterSeen-__init__)|建立空记录。|
|[`FilterSeen.count`](#api-FilterSeen-count)|把一批帧（筛选之前的）计入各时间段的帧数。|
|[`FilterSeen.note`](#api-FilterSeen-note)|记下一批帧的ID与通道。|
|[`FilterSeen.describe`](#api-FilterSeen-describe)|写成一句说明。|
|[`FrameFilter`](#api-FrameFilter)|一组筛选条件（不可变）。|
|[`FrameFilter.__post_init__`](#api-FrameFilter-__post_init__)|核对各项。|
|[`FrameFilter.to_record`](#api-FrameFilter-to_record)|写进清单与转换记录的内容。|
|[`FrameFilter.mask`](#api-FrameFilter-mask)|算出一批帧里要保留的帧。|
|[`FrameFilter.accepts`](#api-FrameFilter-accepts)|逐帧判断是否保留（逐帧导出用），规则与mask相同。|
|[`parse_frame_filter`](#api-parse_frame_filter)|读配置里的filter（分析配置与转换配置的outputs.can_frames.filter共用）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from .direct_frames import EXTENDED_BIT
```

</details>

<a id="api-_id_text"></a>
## `_id_text`

把ID写成十六进制文字。

```python
_id_text(value: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int|是|无|位置或关键字。报文ID。|

### 返回说明

例如'0x1E5'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_filter.py:28`](../../../src/chronaxis/results/frame_filter.py#L28)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_single_id"></a>
## `_single_id`

读一个ID的文字。

```python
_single_id(text: str, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。去掉首尾空白的文字，例如'0x1E5'或'485'；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

int。

### 异常说明

ValueError为写法看不懂或超出0到0x1FFFFFFF（报错文字以where开头）。

返回类型：int。

源码：[`src/chronaxis/results/frame_filter.py:33`](../../../src/chronaxis/results/frame_filter.py#L33)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_id_ranges"></a>
## `parse_id_ranges`

读一组ID或ID范围。

```python
parse_id_ranges(values: 'list | tuple', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list &#124; tuple|是|无|位置或关键字。每项是整数、ID文字（'0x1E5'、'485'）或范围文字（'0x100-0x1FF'）。|
|`where`|str|是|无|位置或关键字。报错位置，例如'--id'或'$.outputs.can_frames.filter.ids'。|

### 返回说明

((下限, 上限), ...)的元组，两端都含；单个ID的上下限相同。次序与写法相同。

### 异常说明

ValueError为某项不是整数或文字、写法看不懂、超出范围，或范围下限大于上限（报错文字以位置开头）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_filter.py:54`](../../../src/chronaxis/results/frame_filter.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_channels"></a>
## `parse_channels`

读一组通道号。

```python
parse_channels(values: 'list | tuple', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list &#124; tuple|是|无|位置或关键字。每项是正整数，或只有数字的文字（命令行）；where (str): 报错位置。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

去重后按写法先后排列的通道号元组。

### 异常说明

ValueError为不是正整数（报错文字以位置开头）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_filter.py:89`](../../../src/chronaxis/results/frame_filter.py#L89)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_within"></a>
## `_within`

判断各ID是否落在任一范围内。

```python
_within(identifier: np.ndarray, ranges: tuple) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`identifier`|np.ndarray|是|无|位置或关键字。int64的ID数组（已去掉扩展帧标志）；ranges (tuple): ((下限, 上限), ...)。|
|`ranges`|tuple|是|无|位置或关键字。ranges (tuple): ((下限, 上限), ...)。|

### 返回说明

与identifier等长的bool数组。

### 异常说明

无。做法: 单个ID合在一起用一次isin；真正的范围逐个比较上下限（范围通常只有几个）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_filter.py:106`](../../../src/chronaxis/results/frame_filter.py#L106)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FilterSeen"></a>
## `FilterSeen`

筛选时顺带记下文件里出现过的报文ID与通道（不论是否保留），供“筛选后一帧都没有”的报错使用。

状态: standard为长2048的bool数组，标准帧ID出现过的位置为True；extended为出现过的扩展帧ID集合；
channels为出现过的通道集合。只增不减；内存与不同ID的个数成正比，与帧数无关。
before为各时间段里筛选前的帧数（HTML-REPORT-01），与ranges一一对应；没给ranges时为空列表，不数。

```python
FilterSeen(ranges: tuple=()) -> None
```


源码：[`src/chronaxis/results/frame_filter.py:121`](../../../src/chronaxis/results/frame_filter.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FilterSeen-__init__"></a>
### `FilterSeen.__init__`

建立空记录。

```python
FilterSeen.__init__(ranges: tuple=()) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ranges`|tuple|否|()|位置或关键字。要数筛选前帧数的各段((起点或None, 终点或None), ...)，纳秒，含起点、不含终点，None表示那一端不限； 空元组表示不数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_filter.py:129`](../../../src/chronaxis/results/frame_filter.py#L129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FilterSeen-count"></a>
### `FilterSeen.count`

把一批帧（筛选之前的）计入各时间段的帧数。

```python
FilterSeen.count(times: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。各帧判断范围用的时间，int64纳秒，不减。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_filter.py:138`](../../../src/chronaxis/results/frame_filter.py#L138)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FilterSeen-note"></a>
### `FilterSeen.note`

记下一批帧的ID与通道。

```python
FilterSeen.note(identifier: np.ndarray, extended: np.ndarray, channel: np.ndarray, error: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`identifier`|np.ndarray|是|无|位置或关键字。int64的ID（已去掉扩展帧标志）；extended (np.ndarray): bool，是否扩展帧；|
|`extended`|np.ndarray|是|无|位置或关键字。extended (np.ndarray): bool，是否扩展帧|
|`channel`|np.ndarray|是|无|位置或关键字。int64的通道（从1起，未知为-1）；error (np.ndarray): bool，是否错误帧（没有ID，不记ID）。|
|`error`|np.ndarray|是|无|位置或关键字。error (np.ndarray): bool，是否错误帧（没有ID，不记ID）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_filter.py:148`](../../../src/chronaxis/results/frame_filter.py#L148)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FilterSeen-describe"></a>
### `FilterSeen.describe`

写成一句说明。

```python
FilterSeen.describe() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如“文件里的报文ID：0x100、0x1E5（共2个）；通道：1、2”。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_filter.py:164`](../../../src/chronaxis/results/frame_filter.py#L164)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameFilter"></a>
## `FrameFilter`

一组筛选条件（不可变）。

ids为只保留的ID范围，exclude_ids为去掉的ID范围，均为((下限, 上限), ...)且两端都含，空元组表示不按这一项筛选；
channels为只保留的通道（从1起），空元组表示不按通道筛选。三项不能都空。

```python
class FrameFilter
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ids`|tuple|否|()|只保留的ID范围((下限, 上限), ...)，两端都含；空表示不按ID选。|
|`exclude_ids`|tuple|否|()|去掉的ID范围，写法同ids；空表示不去掉。|
|`channels`|tuple|否|()|只保留的通道（从1起）；空表示不按通道选。|

源码：[`src/chronaxis/results/frame_filter.py:176`](../../../src/chronaxis/results/frame_filter.py#L176)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameFilter-__post_init__"></a>
### `FrameFilter.__post_init__`

核对各项。

```python
FrameFilter.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

TypeError、ValueError为形状不对、超出范围或三项都空。

返回类型：None。

源码：[`src/chronaxis/results/frame_filter.py:187`](../../../src/chronaxis/results/frame_filter.py#L187)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameFilter-to_record"></a>
### `FrameFilter.to_record`

写进清单与转换记录的内容。

```python
FrameFilter.to_record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict，只含写了的项；ID写成十六进制文字，范围写成“下限-上限”；各项为元组（清单元数据的内存估算只认元组，写成JSON后仍是数组）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_filter.py:199`](../../../src/chronaxis/results/frame_filter.py#L199)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameFilter-mask"></a>
### `FrameFilter.mask`

算出一批帧里要保留的帧。

```python
FrameFilter.mask(kind: np.ndarray, columns: 'FrameColumns', seen: 'FilterSeen | None'=None) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|np.ndarray|是|无|位置或关键字。帧型（KIND_*，uint8）。|
|`columns`|FrameColumns|是|无|位置或关键字。帧字段；错误帧与不规整的CAN FD帧在columns.special里放原帧。|
|`seen`|[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen) &#124; None|否|None|位置或关键字。给出时顺带记下这批帧的ID与通道。|

#### 返回说明

与kind等长的bool数组，True为保留。

#### 异常说明

无。做法: 直接取字段列（通道从1起；ID最高位是扩展帧标志，去掉后比较）；放了原帧的帧从原帧取通道（原帧通道从0起，加1）、ID与是否错误帧。整批数组运算，放了原帧的才逐个看。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_filter.py:211`](../../../src/chronaxis/results/frame_filter.py#L211)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameFilter-accepts"></a>
### `FrameFilter.accepts`

逐帧判断是否保留（逐帧导出用），规则与mask相同。

```python
FrameFilter.accepts(frame: 'LegacyRawFrame') -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。原帧，通道从0起（加1后与筛选条件比较）。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_filter.py:243`](../../../src/chronaxis/results/frame_filter.py#L243)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_frame_filter"></a>
## `parse_frame_filter`

读配置里的filter（分析配置与转换配置的outputs.can_frames.filter共用）。

```python
parse_frame_filter(value: object, where: str) -> 'FrameFilter | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里的值，None表示没写；where (str): 字段位置，例如'$.outputs.can_frames.filter'。|
|`where`|str|是|无|位置或关键字。where (str): 字段位置，例如'$.outputs.can_frames.filter'。|

### 返回说明

FrameFilter；没写时为None。

### 异常说明

PlanValidationError为不是对象、有不认识的键、某项不是列表、写法看不懂或三项都空（位置精确到列表项）。

返回类型：[FrameFilter](chronaxis.results.frame_filter.md#api-FrameFilter) &#124; None。

源码：[`src/chronaxis/results/frame_filter.py:259`](../../../src/chronaxis/results/frame_filter.py#L259)（行号对应 Chronaxis 0.7.0 源码）。
