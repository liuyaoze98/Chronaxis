# `chronaxis.results.frame_rebuild`

用同次读取中已解码的连续物理量，在指定时间网格上生成报文。只改选中字段的位，其他位复制同一最近原帧；未选报文默认原样透传。见[导出限制](../exports.md)。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch)、[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame)、[FrameRebuildRule](chronaxis.results.frame_patch.md#api-FrameRebuildRule)、[FrameSort](chronaxis.results.frame_sort.md#api-FrameSort)、[Interval](chronaxis.core.models.md#api-Interval)、[InvalidCodeResult](chronaxis.results.frame_patch.md#api-InvalidCodeResult)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[SkippedCANFrame](chronaxis.results.frame_exports.md#api-SkippedCANFrame)

## 对象导航

|对象|用途|
|---|---|
|[`FrameSample`](#api-FrameSample)|一条用于重建的原帧及其已解码字段。layout记录DBC复用选择器的原始整数码，用来判断两端是否属于同一字段布局。|
|[`FrameSample.__post_init__`](#api-FrameSample-__post_init__)|核冻结值与定位结构。|
|[`FrameGridSpec`](#api-FrameGridSpec)|规定输出报文的等间隔时间点，以及两条原帧最多相隔多久还能插值；未选报文可按原时间保留或取最近整帧。|
|[`FrameGridSpec.__post_init__`](#api-FrameGridSpec-__post_init__)|核网格与未知报文策略。|
|[`_frame_packet`](#api-_frame_packet)|编码固定原帧及定位结构。|
|[`_restore_frame`](#api-_restore_frame)|恢复本次认证暂存的固定原帧。|
|[`_sample_packet`](#api-_sample_packet)|保存无效NaN等诊断而不输出非法JSON。|
|[`_restore_sample`](#api-_restore_sample)|恢复已认证样本，不加载DBC。|
|[`_facts`](#api-_facts)|把实际载荷、解码值、布局和有效性整理成可比较的内容，判断同一时刻样本是否冲突；忽略仅用于定位的序号。|
|[`FrameRebuildCore`](#api-FrameRebuildCore)|重建的计算部分：把一个报文身份的样本流变成生成帧与未生成说明；不关心样本从哪里来、结果存到哪里去。|
|[`FrameRebuildCore._cancel`](#api-FrameRebuildCore-_cancel)|检查已关闭及用户取消。|
|[`FrameRebuildCore._output`](#api-FrameRebuildCore-_output)|接收一个结果：原样保留的帧、生成帧或未生成说明。|
|[`FrameRebuildCore._group`](#api-FrameRebuildCore-_group)|保相邻两个同一时刻组并处理全部网格。|
|[`FrameRebuildCore._reason`](#api-FrameRebuildCore-_reason)|确定整个两点间隔是否可插值。|
|[`FrameRebuildCore._skip`](#api-FrameRebuildCore-_skip)|记录整个目标帧未生成，不补任一物理字段。|
|[`FrameRebuildCore._emit`](#api-FrameRebuildCore-_emit)|从同一基础帧生成目标并保完整两端引用。|
|[`FrameRebuildCore._nearest`](#api-FrameRebuildCore-_nearest)|未知报文整帧最近邻，等距选左且不越最大距离。|
|[`FrameRebuildCore._segment`](#api-FrameRebuildCore-_segment)|每块最多256网格点计算连续量，实点另外保原字节。|
|[`FrameRebuildCore._reconstruction_metadata`](#api-FrameRebuildCore-_reconstruction_metadata)|汇总本次重建写进导出清单的事实。|
|[`FrameRebuildRead`](#api-FrameRebuildRead)|逐条读取同次采集的帧，按报文种类分组并生成所需网格帧。先完成并排序，再允许调用者逐条取结果；关闭时释放输入与暂存句柄。|
|[`FrameRebuildRead.__init__`](#api-FrameRebuildRead-__init__)|静态核配置并预约资源。|
|[`FrameRebuildRead._output`](#api-FrameRebuildRead-_output)|保存真实/生成/未生成结果到时间排序。|
|[`FrameRebuildRead.prepare`](#api-FrameRebuildRead-prepare)|单次消费同次样本，按身份重建并封口时间序列。|
|[`FrameRebuildRead.__iter__`](#api-FrameRebuildRead-__iter__)|准备完成后开放一个时间游标。|
|[`FrameRebuildRead.export_metadata`](#api-FrameRebuildRead-export_metadata)|返回本次已完成重建的有限清单事实。|
|[`FrameRebuildRead.__next__`](#api-FrameRebuildRead-__next__)|恢复下一生成/透传帧或缺失说明。|
|[`FrameRebuildRead._close_input`](#api-FrameRebuildRead-_close_input)|真正关闭源样本游标。|
|[`FrameRebuildRead.close`](#api-FrameRebuildRead-close)|关闭输入流、排序文件和DBC字段编码对象，释放本对象登记的内存；保留诊断文件。关闭失败会抛出原异常，调用者可重试。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import groupby
from math import isfinite
from pathlib import Path
from ..core.export_interpolation import linear_reference, linear_numpy
from ..core.models import Interval
from ..execution.history import _metadata_bytes
from ..legacy.decode_policy import stated_payload_length
from ..legacy.records import frame_to_dict, frame_from_dict
from ..timebase.conversion import require_int64_ns, checked_add_ns
from .budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .codec import _pack, _unpack
from .errors import ResultClosedError
from .frame_exports import ExportCANFrame, SkippedCANFrame
from .frame_patch import FrameRebuildRule, DBCFramePatch, InvalidCodeResult
from .frame_sort import FrameSort
```

</details>

<a id="api-FrameSample"></a>
## `FrameSample`

一条用于重建的原帧及其已解码字段。layout记录DBC复用选择器的原始整数码，用来判断两端是否属于同一字段布局。

```python
class FrameSample
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame)|是|无|包含原报文及来源信息的ExportCANFrame。|
|`values`|tuple[tuple[str, int &#124; float &#124; bool &#124; None], ...]|否|()|(DBC字段名, 已解码物理值)元组；不在这里重新解码。|
|`layout`|tuple[tuple[str, int], ...]|否|()|(复用选择器字段名, 原始整数码)元组；例如某选择器为1表示一组字段布局，码变2时不能跨布局插值。|
|`known`|bool|否|False|本次读取是否在DBC中识别出该报文，默认False。|
|`valid`|bool|否|True|该帧是否可作为重建端点，默认True；False使相关区间不插值。|

源码：[`src/chronaxis/results/frame_rebuild.py:37`](../../../src/chronaxis/results/frame_rebuild.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSample-__post_init__"></a>
### `FrameSample.__post_init__`

核冻结值与定位结构。

```python
FrameSample.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

类型/重复字段/布局非法。

本函数直接报告的具体错误：

- `TypeError`：`A rebuild sample needs a real exported frame and explicit bool values` - `ValueError`：`A rebuild sample has too many fields` - `ValueError`：`Rebuild sample fields repeat or have an invalid type`

源码：[`src/chronaxis/results/frame_rebuild.py:46`](../../../src/chronaxis/results/frame_rebuild.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameGridSpec"></a>
## `FrameGridSpec`

规定输出报文的等间隔时间点，以及两条原帧最多相隔多久还能插值；未选报文可按原时间保留或取最近整帧。

```python
class FrameGridSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`period_ns`|int &#124; None|是|无|正整数纳秒网格间隔，例如100000000表示100ms。|
|`origin_ns`|int|是|无|整数纳秒网格起点；位置按origin_ns+k*period_ns计算。|
|`max_gap_ns`|int|是|无|正整数纳秒；两条实际端点相隔超过该值时不插值。|
|`unknown_policy`|str|否|'passthrough'|passthrough按原时间透传未选择报文；nearest按网格取最近完整原帧。|
|`max_distance_ns`|int &#124; None|否|None|nearest时必须给出的非负整数纳秒距离上限；超过时不生成，默认None。|

源码：[`src/chronaxis/results/frame_rebuild.py:62`](../../../src/chronaxis/results/frame_rebuild.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameGridSpec-__post_init__"></a>
### `FrameGridSpec.__post_init__`

核网格与未知报文策略。

```python
FrameGridSpec.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

非法时间/策略/距离。

本函数直接报告的具体错误：

- `ValueError`：`Needs a positive grid or interval and an explicit unknown policy` - `ValueError`：`Nearest neighbour for an unknown message needs a maximum distance` - `ValueError`：`The nearest-neighbour distance cannot be negative`

源码：[`src/chronaxis/results/frame_rebuild.py:71`](../../../src/chronaxis/results/frame_rebuild.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_packet"></a>
## `_frame_packet`

编码固定原帧及定位结构。

```python
_frame_packet(record)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame)|是|无|位置或关键字。ExportCANFrame，含原帧字节、两个时间坐标、序号、来源与生成类型。|

### 返回说明

JSON dict。

### 异常说明

原模型非法。

源码：[`src/chronaxis/results/frame_rebuild.py:89`](../../../src/chronaxis/results/frame_rebuild.py#L89)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_restore_frame"></a>
## `_restore_frame`

恢复本次认证暂存的固定原帧。

```python
_restore_frame(packet)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|[ExportCANFrame](chronaxis.results.frame_exports.md#api-ExportCANFrame)|是|无|位置或关键字。由_frame_packet生成并经暂存完整性检查的字典；恢复ExportCANFrame。|

### 返回说明

ExportCANFrame。

### 异常说明

非法模型。

源码：[`src/chronaxis/results/frame_rebuild.py:109`](../../../src/chronaxis/results/frame_rebuild.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_sample_packet"></a>
## `_sample_packet`

保存无效NaN等诊断而不输出非法JSON。

```python
_sample_packet(sample)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sample`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)|是|无|位置或关键字。FrameSample，含原导出帧、解码值、复用布局、是否识别及有效性。|

### 返回说明

固定dict。

### 异常说明

编码错。

源码：[`src/chronaxis/results/frame_rebuild.py:121`](../../../src/chronaxis/results/frame_rebuild.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_restore_sample"></a>
## `_restore_sample`

恢复已认证样本，不加载DBC。

```python
_restore_sample(packet)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`packet`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)|是|无|位置或关键字。由_sample_packet生成的字典；恢复FrameSample，不重读DBC或解码。|

### 返回说明

FrameSample。

### 异常说明

结构错。

源码：[`src/chronaxis/results/frame_rebuild.py:128`](../../../src/chronaxis/results/frame_rebuild.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_facts"></a>
## `_facts`

把实际载荷、解码值、布局和有效性整理成可比较的内容，判断同一时刻样本是否冲突；忽略仅用于定位的序号。

```python
_facts(sample)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sample`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)|是|无|位置或关键字。待比较的FrameSample；序号和来源不参与值相等判断，实际载荷、布局和值有效性参与。|

### 返回说明

有限JSON。

### 异常说明

编码错。

源码：[`src/chronaxis/results/frame_rebuild.py:135`](../../../src/chronaxis/results/frame_rebuild.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore"></a>
## `FrameRebuildCore`

重建的计算部分：把一个报文身份的样本流变成生成帧与未生成说明；不关心样本从哪里来、结果存到哪里去。

两个使用者共用同一段计算，生成帧因此相同：FrameRebuildRead从逐帧暂存取样本、把结果写进按时间排序的暂存；
results.direct_rebuild.DirectRebuild（直接导出，FIX-EXPORT-02）从按列收集的帧取样本、把生成帧收进数组。
子类须提供这些属性：spec（FrameGridSpec）、interval（Interval）、backend、check_cancel、trace、_include_end、
patchers（DBCFramePatch列表，下标即规则序号）、_periods（各规则的DBC周期，固定网格时为空）、_closed、
input_count、generated、passthrough、skipped四个计数，以及grid、_group_period两个分组内的工作变量；
并实现_output(item, identity)接收每一个结果。

```python
class FrameRebuildCore
```


源码：[`src/chronaxis/results/frame_rebuild.py:142`](../../../src/chronaxis/results/frame_rebuild.py#L142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_cancel"></a>
### `FrameRebuildCore._cancel`

检查已关闭及用户取消。

```python
FrameRebuildCore._cancel()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

关闭/取消。

本函数直接报告的具体错误：

- `ResultClosedError`：`The frame rebuild is closed`

源码：[`src/chronaxis/results/frame_rebuild.py:153`](../../../src/chronaxis/results/frame_rebuild.py#L153)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_output"></a>
### `FrameRebuildCore._output`

接收一个结果：原样保留的帧、生成帧或未生成说明。

```python
FrameRebuildCore._output(item, identity=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[SkippedCANFrame](chronaxis.results.frame_exports.md#api-SkippedCANFrame)|是|无|位置或关键字。item和有限身份。|
|`identity`|tuple|否|()|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

子类没有实现时NotImplementedError。

源码：[`src/chronaxis/results/frame_rebuild.py:161`](../../../src/chronaxis/results/frame_rebuild.py#L161)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_group"></a>
### `FrameRebuildCore._group`

保相邻两个同一时刻组并处理全部网格。

```python
FrameRebuildCore._group(samples, patcher, identity)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`samples`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)|是|无|位置或关键字。同一个报文身份的FrameSample流，按时间/原序号处理。|
|`patcher`|[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch) &#124; None|是|无|位置或关键字。按DBC位定义写入指定信号的对象；None表示整帧最近邻复制，不修改帧内信号字段。|
|`identity`|tuple|是|无|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原重建错。

源码：[`src/chronaxis/results/frame_rebuild.py:167`](../../../src/chronaxis/results/frame_rebuild.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_reason"></a>
### `FrameRebuildCore._reason`

确定整个两点间隔是否可插值。

```python
FrameRebuildCore._reason(left, right, left_bad, right_bad, patcher)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`left`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。左侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`right`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。右侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`left_bad`|bool|是|无|位置或关键字。左端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`right_bad`|bool|是|无|位置或关键字。右端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`patcher`|[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch) &#124; None|是|无|位置或关键字。按DBC位定义写入指定信号的对象；None表示整帧最近邻复制，不修改帧内信号字段。|

#### 返回说明

原因或None。

#### 异常说明

非法DBC布局。

源码：[`src/chronaxis/results/frame_rebuild.py:192`](../../../src/chronaxis/results/frame_rebuild.py#L192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_skip"></a>
### `FrameRebuildCore._skip`

记录整个目标帧未生成，不补任一物理字段。

```python
FrameRebuildCore._skip(time_ns, reason, identity)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。不能生成报文的目标网格时间，整数纳秒。|
|`reason`|str|是|无|位置或关键字。原因文字，例如缺少端点、间隔过大、同一时刻冲突。|
|`identity`|tuple|是|无|位置或关键字。报文身份元组，用于指出哪条通道/ID/帧类型不能生成。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

输出错。

源码：[`src/chronaxis/results/frame_rebuild.py:219`](../../../src/chronaxis/results/frame_rebuild.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_emit"></a>
### `FrameRebuildCore._emit`

从同一基础帧生成目标并保完整两端引用。

```python
FrameRebuildCore._emit(time_ns, base, left, right, patcher, values, identity, mode)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。当前目标网格位置，整数纳秒。|
|`base`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample)|是|无|位置或关键字。选定的最近实际FrameSample；不改写字段的位全部从这一帧复制。|
|`left`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。左侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`right`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。右侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`patcher`|[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch) &#124; None|是|无|位置或关键字。按DBC位定义写入指定信号的对象；None表示整帧最近邻复制，不修改帧内信号字段。|
|`values`|Mapping[str, int &#124; float] &#124; None|是|无|位置或关键字。要重建的连续信号物理值；None表示完整复制基础帧，不改信号位。|
|`identity`|tuple|是|无|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|
|`mode`|str|是|无|位置或关键字。本次生成方式的文字标记，例如nearest_frame或linear，写入追溯信息。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

量化/输出错。

源码：[`src/chronaxis/results/frame_rebuild.py:224`](../../../src/chronaxis/results/frame_rebuild.py#L224)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_nearest"></a>
### `FrameRebuildCore._nearest`

未知报文整帧最近邻，等距选左且不越最大距离。

```python
FrameRebuildCore._nearest(time_ns, left, right, left_bad, right_bad, identity)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。当前目标网格位置，整数纳秒。|
|`left`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。左侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`right`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。右侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`left_bad`|bool|是|无|位置或关键字。左端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`right_bad`|bool|是|无|位置或关键字。右端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`identity`|tuple|是|无|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

输出错。

源码：[`src/chronaxis/results/frame_rebuild.py:255`](../../../src/chronaxis/results/frame_rebuild.py#L255)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_segment"></a>
### `FrameRebuildCore._segment`

每块最多256网格点计算连续量，实点另外保原字节。

```python
FrameRebuildCore._segment(left, right, left_bad, right_bad, patcher, identity)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`left`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。左侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`right`|[FrameSample](chronaxis.results.frame_rebuild.md#api-FrameSample) &#124; None|是|无|位置或关键字。右侧的实际帧样本；缺少该端点时为None，不从观测范围之外补帧。|
|`left_bad`|bool|是|无|位置或关键字。左端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`right_bad`|bool|是|无|位置或关键字。右端同一时刻是否存在无法按配置解决的值冲突；True时不能把它当作有效插值端点。|
|`patcher`|[DBCFramePatch](chronaxis.results.frame_patch.md#api-DBCFramePatch) &#124; None|是|无|位置或关键字。按DBC位定义写入指定信号的对象；None表示整帧最近邻复制，不修改帧内信号字段。|
|`identity`|tuple|是|无|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原计算/输出错。

源码：[`src/chronaxis/results/frame_rebuild.py:266`](../../../src/chronaxis/results/frame_rebuild.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildCore-_reconstruction_metadata"></a>
### `FrameRebuildCore._reconstruction_metadata`

汇总本次重建写进导出清单的事实。

```python
FrameRebuildCore._reconstruction_metadata()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict（网格、范围、计数与各规则）。

#### 异常说明

无。

源码：[`src/chronaxis/results/frame_rebuild.py:303`](../../../src/chronaxis/results/frame_rebuild.py#L303)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead"></a>
## `FrameRebuildRead`

逐条读取同次采集的帧，按报文种类分组并生成所需网格帧。先完成并排序，再允许调用者逐条取结果；关闭时释放输入与暂存句柄。

```python
FrameRebuildRead(records, spec, interval, rules, budget, work_dir, *, backend='numpy', check_cancel=None, periods=None, integrity=True, trace=True, include_end=False)
```

继承关系：[FrameRebuildCore](chronaxis.results.frame_rebuild.md#api-FrameRebuildCore)。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/results/frame_rebuild.py:325`](../../../src/chronaxis/results/frame_rebuild.py#L325)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-__init__"></a>
### `FrameRebuildRead.__init__`

静态核配置并预约资源。

```python
FrameRebuildRead.__init__(records, spec, interval, rules, budget, work_dir, *, backend='numpy', check_cancel=None, periods=None, integrity=True, trace=True, include_end=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`records`|tuple|是|无|位置或关键字。records、网格/范围、(rule,已加载Message)tuple、预算/新目录、后端/取消。|
|`spec`|[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec)|是|无|位置或关键字。本次FrameGridSpec，包含网格及间隔限制。|
|`interval`|[Interval](chronaxis.core.models.md#api-Interval)|是|无|位置或关键字。允许输出的左闭右开Interval；不借用此范围之外的端点。|
|`rules`|tuple|是|无|位置或关键字。(FrameRebuildRule, 已加载cantools Message)二元组的元组。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的ResourceBudget对象，用于检查内存和临时磁盘用量。当前对象在分配前申请额度，用完后归还；同一次运行的组件应使用同一个对象。|
|`work_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次运行独占的工作目录，用来保存中间文件。自行指定时要求尚不存在；不会覆盖旧目录。|
|`backend`|str|否|'numpy'|仅关键字。reference或numpy，选择数值计算实现；不改变插值、缺失或时间边界的定义。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消检查函数。需要终止时由它抛出异常；None表示不额外调用取消检查。|
|`periods`|Mapping[tuple, int] &#124; None|否|None|仅关键字。原帧重建所需各报文的正纳秒周期；None沿用统一固定网格。|
|`integrity`|bool|否|True|仅关键字。是否执行本对象的额外内容摘要或认证核验；False仍保留结构、类型、预算及必要文件变化检查。|
|`trace`|bool|否|True|仅关键字。是否保存此功能的详细来源或输入追溯；False在生成处跳过，不能先构造再隐藏。|
|`include_end`|bool|否|False|仅关键字。include_end为True时（整会话导出写到最后一条记录为止），恰在范围终点的报文若是原样保留的就照常写出（BUG-RESAMPLE-003）， 若要重建则作最后一段的右端点（BUG-RESAMPLE-004）|

#### 返回说明

可关闭重建owner。

#### 异常说明

配置/预算/I/O错，清理失败附frame_rebuild_cleanup_owner。

本函数直接报告的具体错误：

- `ValueError`：`Frame rebuild needs a grid, a range and a backend` - `ValueError`：`Rebuild rules must be a finite tuple of (rule, Message)` - `ValueError`：`One message cannot have two rebuild rules`

源码：[`src/chronaxis/results/frame_rebuild.py:328`](../../../src/chronaxis/results/frame_rebuild.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-_output"></a>
### `FrameRebuildRead._output`

保存真实/生成/未生成结果到时间排序。

```python
FrameRebuildRead._output(item, identity=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[SkippedCANFrame](chronaxis.results.frame_exports.md#api-SkippedCANFrame)|是|无|位置或关键字。item和有限身份。|
|`identity`|tuple|否|()|位置或关键字。报文身份元组（通道、ID、扩展标志、FD标志），用于稳定排序和错误定位。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

排序/配额错。

源码：[`src/chronaxis/results/frame_rebuild.py:383`](../../../src/chronaxis/results/frame_rebuild.py#L383)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-prepare"></a>
### `FrameRebuildRead.prepare`

单次消费同次样本，按身份重建并封口时间序列。

```python
FrameRebuildRead.prepare()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

self。

#### 异常说明

输入/解码事实/排序/预算/取消。

本函数直接报告的具体错误：

- `TypeError`：`Frame rebuild needs the FrameSample stream of the same run` - `ValueError`：`Original frame time or order goes backwards; offline sorting is not used to hide input errors` - `ValueError`：`A chosen message has no DBC decode identity, or its length is wrong`

源码：[`src/chronaxis/results/frame_rebuild.py:398`](../../../src/chronaxis/results/frame_rebuild.py#L398)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-__iter__"></a>
### `FrameRebuildRead.__iter__`

准备完成后开放一个时间游标。

```python
FrameRebuildRead.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

准备或重复游标错。

源码：[`src/chronaxis/results/frame_rebuild.py:462`](../../../src/chronaxis/results/frame_rebuild.py#L462)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-export_metadata"></a>
### `FrameRebuildRead.export_metadata`

返回本次已完成重建的有限清单事实。

```python
FrameRebuildRead.export_metadata
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

dict或None。

#### 异常说明

无。

源码：[`src/chronaxis/results/frame_rebuild.py:471`](../../../src/chronaxis/results/frame_rebuild.py#L471)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-__next__"></a>
### `FrameRebuildRead.__next__`

恢复下一生成/透传帧或缺失说明。

```python
FrameRebuildRead.__next__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

ExportCANFrame/SkippedCANFrame。

#### 异常说明

EOF/校验错。

源码：[`src/chronaxis/results/frame_rebuild.py:476`](../../../src/chronaxis/results/frame_rebuild.py#L476)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-_close_input"></a>
### `FrameRebuildRead._close_input`

真正关闭源样本游标。

```python
FrameRebuildRead._close_input()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原关闭错保责任。

源码：[`src/chronaxis/results/frame_rebuild.py:486`](../../../src/chronaxis/results/frame_rebuild.py#L486)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameRebuildRead-close"></a>
### `FrameRebuildRead.close`

关闭输入流、排序文件和DBC字段编码对象，释放本对象登记的内存；保留诊断文件。关闭失败会抛出原异常，调用者可重试。

```python
FrameRebuildRead.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原关闭/释放错可重试。

源码：[`src/chronaxis/results/frame_rebuild.py:495`](../../../src/chronaxis/results/frame_rebuild.py#L495)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-261"></a>
### 第261行匿名函数

```python
lambda s: (abs(s.record.time_ns - time_ns), s.record.time_ns)
```

|参数|含义|返回/异常|
|---|---|---|
|`s`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-446"></a>
### 第446行匿名函数

```python
lambda row: row[0][:-2]
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
