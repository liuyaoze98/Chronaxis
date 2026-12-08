# `chronaxis.execution.raw_signal_groups`

把三格式共用的已解码更新交给实时完整同一时刻组消费者，不写历史文件。

只归一化当前声明需要的字段；同一时刻组跨读取批/连续文件保持，看到下一个相关
时间后才交付上一组，EOF显式finish交付末组。每条待交付样本预付有限预算，
大同一时刻组超预算明确失败。跨来源调用方必须先按实际时间合并；本组件不重排
原文件、不解码DBC、不查询完整性证明，不把单个来源EOF当整个会话EOF。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[DecodedTimeGroup](chronaxis.execution.groups.md#api-DecodedTimeGroup)、[LegacyDecodedUpdate](chronaxis.legacy.updates.md#api-LegacyDecodedUpdate)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)、[SourceRef](chronaxis.core.models.md#api-SourceRef)

## 对象导航

|对象|用途|
|---|---|
|[`_reference_scalar`](#api-_reference_scalar)|按参考核归一化一条报文中的一个数值或BOOL字段，直接得到标量。|
|[`RawSignalGroups`](#api-RawSignalGroups)|保存当前同一时刻的必要更新；组交付后立即释放，消费方另行承担最新值状态。|
|[`RawSignalGroups.__init__`](#api-RawSignalGroups-__init__)|建立所需帧/信号索引和固定来源引用，不打开原始文件。|
|[`RawSignalGroups._require_open`](#api-RawSignalGroups-_require_open)|拒绝失败/关闭后的输入。|
|[`RawSignalGroups.configure_metadata`](#api-RawSignalGroups-configure_metadata)|借用同次DBC候选识别纯时钟字段，不解码或读取额外记录。|
|[`RawSignalGroups.consume`](#api-RawSignalGroups-consume)|接收一条已投影更新，仅所需帧参与时间检查与同一时刻归组。|
|[`RawSignalGroups._flush`](#api-RawSignalGroups-_flush)|同步借出完整组后释放本组，不保输出副本。|
|[`RawSignalGroups.finish`](#api-RawSignalGroups-finish)|所有输入EOF并成功关闭后交付末组，不创建末尾周期。|
|[`RawSignalGroups.close`](#api-RawSignalGroups-close)|仅退自有费用，不替调用方完成剩余组。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.models import SourceRef
from ..legacy.updates import LegacyDecodedUpdate
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from ..sources.can_spec import can_field_from_key
from ..sources.packing import pack_message_values
from .groups import DecodedTimeGroup
from .history import _metadata_bytes
from .record_sample import _record_from_validated_fields
from .calculation_values import _scalar_from_validated_column
from ..core.numeric import ScalarValue, normalize_reference
from ..core.scalar import _scalar_from_validated_fields
from ..core.types import QualityFlag as Q, SignalDType as D
```

</details>

<a id="api-_reference_scalar"></a>
## `_reference_scalar`

按参考核归一化一条报文中的一个数值或BOOL字段，直接得到标量。

```python
_reference_scalar(definition: 'SignalDefinition', original: 'int | float | bool | str | None') -> ScalarValue
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|'SignalDefinition'|是|无|位置或关键字。本字段的声明；调用方已排除ENUM和要求原码的声明。|
|`original`|'int &#124; float &#124; bool &#124; str &#124; None'|是|无|位置或关键字。本条报文解码出的原值，缺字段为None。|

### 返回说明

ScalarValue: 有效时取值、类型与pack_message_values加_scalar_from_validated_column的
    往返结果相同；无效时不保留原值，只带无效原因，与该往返中数值数组不存原值一致。

### 异常说明

TypeError: 原值不是原生标量，沿用normalize_reference的检查。

返回类型：[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)。

源码：[`src/chronaxis/execution/raw_signal_groups.py:24`](../../../src/chronaxis/execution/raw_signal_groups.py#L24)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups"></a>
## `RawSignalGroups`

保存当前同一时刻的必要更新；组交付后立即释放，消费方另行承担最新值状态。

```python
RawSignalGroups(budget, definitions, session_id, consumer, *, backend='numpy', clock_only=())
```


源码：[`src/chronaxis/execution/raw_signal_groups.py:44`](../../../src/chronaxis/execution/raw_signal_groups.py#L44)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-__init__"></a>
### `RawSignalGroups.__init__`

建立所需帧/信号索引和固定来源引用，不打开原始文件。

```python
RawSignalGroups.__init__(budget, definitions, session_id, consumer, *, backend='numpy', clock_only=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。本次分析共享的资源用量记录；新对象先预约所需内存和磁盘额度，关闭时归还自己的内存费用。|
|`definitions`|Mapping[str, SignalDefinition]|是|无|位置或关键字。以信号别名为键的定义，提供来源、类型、单位和有效期；不会在这里重新加载DBC。|
|`session_id`|str|是|无|位置或关键字。本次连续分析会话的标识；跨连续文件保持同一会话，独立任务各自隔离。|
|`consumer`|Callable[[[DecodedTimeGroup](chronaxis.execution.groups.md#api-DecodedTimeGroup)], None]|是|无|位置或关键字。同步接收一个完整同一时刻信号组；消费者保留组时须自行承担其内存费用。|
|`backend`|str|否|'numpy'|仅关键字。计算实现：reference使用独立参考核，numpy使用数组核；两者遵守相同的业务和缺失数据规则。|
|`clock_only`|tuple[str, ...]|否|()|仅关键字。仅作为时间驱动的信号别名集合；保留真实更新时刻，不解析或构造该信号的数值样本。|

#### 返回说明

owner。

#### 异常说明

配置、预算或取消；构造恢复句柄raw_groups_cleanup_owner。

源码：[`src/chronaxis/execution/raw_signal_groups.py:47`](../../../src/chronaxis/execution/raw_signal_groups.py#L47)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-_require_open"></a>
### `RawSignalGroups._require_open`

拒绝失败/关闭后的输入。

```python
RawSignalGroups._require_open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/raw_signal_groups.py:93`](../../../src/chronaxis/execution/raw_signal_groups.py#L93)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-configure_metadata"></a>
### `RawSignalGroups.configure_metadata`

借用同次DBC候选识别纯时钟字段，不解码或读取额外记录。

```python
RawSignalGroups.configure_metadata(facts)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`facts`|Sequence[Mapping[str, object]]|是|无|位置或关键字。本次已加载DBC字段事实；每项含locator，存在dbc_frames时用于识别只推动时间的字段，不触发解码或额外读取。|

#### 返回说明

None。

#### 异常说明

定位结构错误。

#### 副作用说明

仅保存当前纯时钟字段的有限候选，费用包含在定义固定预算中。

源码：[`src/chronaxis/execution/raw_signal_groups.py:98`](../../../src/chronaxis/execution/raw_signal_groups.py#L98)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-consume"></a>
### `RawSignalGroups.consume`

接收一条已投影更新，仅所需帧参与时间检查与同一时刻归组。

```python
RawSignalGroups.consume(update)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`update`|[LegacyDecodedUpdate](chronaxis.legacy.updates.md#api-LegacyDecodedUpdate)|是|无|位置或关键字。当前一条所需报文更新，保留原输入序号、所需字段和有效状态；同一时刻不同报文仍分别处理。|

#### 返回说明

None。

#### 异常说明

身份/时间回退、预算、归一化或消费者错误；失败后禁止finish。

源码：[`src/chronaxis/execution/raw_signal_groups.py:113`](../../../src/chronaxis/execution/raw_signal_groups.py#L113)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-_flush"></a>
### `RawSignalGroups._flush`

同步借出完整组后释放本组，不保输出副本。

```python
RawSignalGroups._flush()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

消费/清理错误。

源码：[`src/chronaxis/execution/raw_signal_groups.py:183`](../../../src/chronaxis/execution/raw_signal_groups.py#L183)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-finish"></a>
### `RawSignalGroups.finish`

所有输入EOF并成功关闭后交付末组，不创建末尾周期。

```python
RawSignalGroups.finish()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

消费/清理错误。

源码：[`src/chronaxis/execution/raw_signal_groups.py:196`](../../../src/chronaxis/execution/raw_signal_groups.py#L196)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-RawSignalGroups-close"></a>
### `RawSignalGroups.close`

仅退自有费用，不替调用方完成剩余组。

```python
RawSignalGroups.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

释放失败可重试。

源码：[`src/chronaxis/execution/raw_signal_groups.py:208`](../../../src/chronaxis/execution/raw_signal_groups.py#L208)（行号对应 Chronaxis 0.3.0 源码）。
