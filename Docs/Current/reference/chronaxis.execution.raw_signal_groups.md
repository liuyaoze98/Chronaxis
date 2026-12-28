# `chronaxis.execution.raw_signal_groups`

把三格式共用的已解码更新交给实时完整同一时刻组消费者，不写历史文件。

只归一化当前声明需要的字段；同一时刻组跨读取批/连续文件保持，看到下一个相关
时间后才交付上一组，EOF显式finish交付末组。每条待交付样本预付有限预算，
大同一时刻组超预算明确失败。跨来源调用方必须先按实际时间合并；本组件不重排
原文件、不解码DBC、不查询完整性证明，不把单个来源EOF当整个会话EOF。

按块入口consume_columns（PERF-COL-01）：读取器把一批报文按列交来时，同一种报文的字段
匹配只做一次，归一化按列进行，然后仍然逐条按时间归组、交付同样的DecodedTimeGroup。
匹配规则、缺字段处理、时间检查、报错文字和交付顺序与逐条入口consume相同。
按列整理入口column_updates（PERF-COL-01阶段B）：做同样的匹配与时间检查，但不生成样本和时间组，
只交出每个信号在哪些行更新及其原值列，由会话级按列驱动（column_session）继续处理。
同一个实例只使用其中一种入口。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[DecodedTimeGroup](chronaxis.execution.groups.md#api-DecodedTimeGroup)、[LegacyDecodedUpdate](chronaxis.legacy.updates.md#api-LegacyDecodedUpdate)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)、[SourceRef](chronaxis.core.models.md#api-SourceRef)

## 对象导航

|对象|用途|
|---|---|
|[`_reference_scalar`](#api-_reference_scalar)|按参考核归一化一条报文中的一个数值或BOOL字段，直接得到标量。|
|[`_merged_update`](#api-_merged_update)|把同一个信号在另一种报文布局里的更新并进已有的一项（column_updates用）。|
|[`_FrameIdentity`](#api-_FrameIdentity)|列块中一种报文的帧身份，供报文投影按原规则匹配字段；属性名与原始帧对象相同。|
|[`_FrameIdentity.__init__`](#api-_FrameIdentity-__init__)|保存六项帧身份。|
|[`RawSignalGroups`](#api-RawSignalGroups)|保存当前同一时刻的必要更新；组交付后立即释放，消费方另行承担最新值状态。|
|[`RawSignalGroups.__init__`](#api-RawSignalGroups-__init__)|建立所需帧/信号索引和固定来源引用，不打开原始文件。|
|[`RawSignalGroups._require_open`](#api-RawSignalGroups-_require_open)|拒绝失败/关闭后的输入。|
|[`RawSignalGroups.configure_metadata`](#api-RawSignalGroups-configure_metadata)|借用同次DBC候选识别纯时钟字段，不解码或读取额外记录。|
|[`RawSignalGroups.consume`](#api-RawSignalGroups-consume)|接收一条已投影更新，仅所需帧参与时间检查与同一时刻归组。|
|[`RawSignalGroups._layout_plan`](#api-RawSignalGroups-_layout_plan)|确定一种报文布局要生成哪些样本，结果与逐条入口对该报文的处理相同。|
|[`RawSignalGroups.consume_columns`](#api-RawSignalGroups-consume_columns)|接收一批按列存放的报文，逐条按时间归组并交付，结果与逐条调用consume相同。|
|[`RawSignalGroups.column_updates`](#api-RawSignalGroups-column_updates)|把一批按列存放的报文整理成“每个信号在哪些行更新、原值是什么”，不生成样本和时间组。|
|[`RawSignalGroups._layout_scalars`](#api-RawSignalGroups-_layout_scalars)|把一种报文在本批内的各字段值整列归一化成标量。|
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
from ..sources.bit_fields import is_bit_field
from ..sources.packing import pack_message_values
from .groups import DecodedTimeGroup
from .can_columns import _typed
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
|`definition`|SignalDefinition|是|无|位置或关键字。本字段的声明；调用方已排除ENUM和要求原码的声明。|
|`original`|int &#124; float &#124; bool &#124; str &#124; None|是|无|位置或关键字。本条报文解码出的原值，缺字段为None。|

### 返回说明

ScalarValue: 有效时取值、类型与pack_message_values加_scalar_from_validated_column的往返结果相同；无效时不保留原值，只带无效原因，与该往返中数值数组不存原值一致。

### 异常说明

TypeError: 原值不是原生标量，沿用normalize_reference的检查。

返回类型：[ScalarValue](chronaxis.core.scalar.md#api-ScalarValue)。

源码：[`src/chronaxis/execution/raw_signal_groups.py:35`](../../../src/chronaxis/execution/raw_signal_groups.py#L35)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_merged_update"></a>
## `_merged_update`

把同一个信号在另一种报文布局里的更新并进已有的一项（column_updates用）。

```python
_merged_update(entry: tuple, positions: 'np.ndarray', column: object) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`entry`|tuple|是|无|位置或关键字。entry为已有的(定义, 来源引用, 取值方式, 行位置数组, 原值列)|
|`positions`|np.ndarray|是|无|位置或关键字。positions为另一种布局里该信号更新所在的     保留行下标（升序int64数组）；column为与positions等长的原值列（float64数组、int64数组、list），或None表示全部缺值。|
|`column`|object|是|无|位置或关键字。column为与positions等长的原值列（float64数组、int64数组、list），或None表示全部缺值。|

### 返回说明

同样形状的一项：行位置为两部分合并后升序，原值列按相同顺序排列。

### 异常说明

无。一行报文只属于一种布局，所以两部分的行位置不会重复。原值逐个保留，不改类型：先各自还原成Python值的list再合并，最后由列块同一个_带有明确类型的决定能否收成数组。

返回类型：tuple。

源码：[`src/chronaxis/execution/raw_signal_groups.py:55`](../../../src/chronaxis/execution/raw_signal_groups.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_FrameIdentity"></a>
## `_FrameIdentity`

列块中一种报文的帧身份，供报文投影按原规则匹配字段；属性名与原始帧对象相同。

```python
_FrameIdentity(identity)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('channel', 'arbitration_id', 'is_extended_id', 'is_fd', 'is_remote_frame', 'is_error_frame')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/raw_signal_groups.py:73`](../../../src/chronaxis/execution/raw_signal_groups.py#L73)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_FrameIdentity-__init__"></a>
### `_FrameIdentity.__init__`

保存六项帧身份。

```python
_FrameIdentity.__init__(identity)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`identity`|tuple|是|无|位置或关键字。(通道, ID, 扩展帧, FD, 远程帧, 错误帧)六项帧身份。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/raw_signal_groups.py:78`](../../../src/chronaxis/execution/raw_signal_groups.py#L78)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups"></a>
## `RawSignalGroups`

保存当前同一时刻的必要更新；组交付后立即释放，消费方另行承担最新值状态。

```python
RawSignalGroups(budget, definitions, session_id, consumer, *, backend='numpy', clock_only=(), counted: 'tuple | None'=None)
```


源码：[`src/chronaxis/execution/raw_signal_groups.py:84`](../../../src/chronaxis/execution/raw_signal_groups.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups-__init__"></a>
### `RawSignalGroups.__init__`

建立所需帧/信号索引和固定来源引用，不打开原始文件。

```python
RawSignalGroups.__init__(budget, definitions, session_id, consumer, *, backend='numpy', clock_only=(), counted: 'tuple | None'=None)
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
|`counted`|tuple &#124; None|否|None|仅关键字。计入分析预算的定义，None为全部（见RecordSourceCursor._counted）。|

#### 返回说明

owner。

#### 异常说明

配置、预算或取消；构造恢复句柄raw_groups_cleanup_owner。

源码：[`src/chronaxis/execution/raw_signal_groups.py:87`](../../../src/chronaxis/execution/raw_signal_groups.py#L87)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:141`](../../../src/chronaxis/execution/raw_signal_groups.py#L141)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:146`](../../../src/chronaxis/execution/raw_signal_groups.py#L146)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:161`](../../../src/chronaxis/execution/raw_signal_groups.py#L161)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups-_layout_plan"></a>
### `RawSignalGroups._layout_plan`

确定一种报文布局要生成哪些样本，结果与逐条入口对该报文的处理相同。

```python
RawSignalGroups._layout_plan(projection, identity, keys, values, sequence, time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`projection`|CANUpdateProjection|是|无|位置或关键字。本次读取的报文投影。|
|`identity`|tuple|是|无|位置或关键字。帧身份六元组。|
|`keys`|tuple|是|无|位置或关键字。该布局的字段键元组。|
|`values`|dict|是|无|位置或关键字。该布局首条报文的解码值字典；只用于构造一条更新，执行与逐条入口相同的身份校验。|
|`sequence`|int|是|无|位置或关键字。该布局首条报文的序号。|
|`time_ns`|int|是|无|位置或关键字。该布局首条报文的时间，纳秒。|

#### 返回说明

None表示这种报文不产生样本；否则为tuple，每项是(定义, 来源引用, 值列位置或None, 取值方式)。值列位置为None表示本帧没有该字段，按缺值处理；取值方式为'clock'、'reference'或'column'。

#### 异常说明

投影的歧义报错、更新模型的身份校验错误和会话不符错误，文字与逐条入口相同。

源码：[`src/chronaxis/execution/raw_signal_groups.py:231`](../../../src/chronaxis/execution/raw_signal_groups.py#L231)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups-consume_columns"></a>
### `RawSignalGroups.consume_columns`

接收一批按列存放的报文，逐条按时间归组并交付，结果与逐条调用consume相同。

```python
RawSignalGroups.consume_columns(chunk, projection)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|CANColumnChunk|是|无|位置或关键字。一批按列存放的报文，行按交付顺序排列。|
|`projection`|CANUpdateProjection|是|无|位置或关键字。本次读取的报文投影。|

#### 返回说明

None。

#### 异常说明

身份、时间缺失（'驱动表达式需要相关报文的实际时间'）、时间回退、预算、归一化或消费者错误；失败后禁止finish。做法：同一种报文的字段匹配只在首次出现时做一次；每个字段在本批内的值整列归一化成标量；随后按行生成样本，时间变化时交付上一组。归一化是逐值独立的，所以整列与逐条的取值、有效性和原因相同。

源码：[`src/chronaxis/execution/raw_signal_groups.py:278`](../../../src/chronaxis/execution/raw_signal_groups.py#L278)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups-column_updates"></a>
### `RawSignalGroups.column_updates`

把一批按列存放的报文整理成“每个信号在哪些行更新、原值是什么”，不生成样本和时间组。

供会话级按列驱动使用（PERF-COL-01阶段B）。报文匹配、时间缺失和时间回退的检查及报错文字
与consume_columns相同，检查顺序也相同：按行号从小到大，先看该行所属报文能否匹配，再看时间。

```python
RawSignalGroups.column_updates(chunk, projection)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|CANColumnChunk|是|无|位置或关键字。一批按列存放的报文，行按交付顺序排列。|
|`projection`|CANUpdateProjection|是|无|位置或关键字。本次读取的报文投影。|

#### 返回说明

(times, sequences, updates)。times、sequences为产生样本的那些行的时间与序号（int64数组，顺序不变，下称“保留行”）；updates为list，每项是(定义, 来源引用, 取值方式, 行位置数组, 原值列)：行位置是该信号更新所在的保留行下标（升序int64数组）；原值列与行位置等长，是float64数组、int64数组或list，本帧没有该字段时为None（全部按缺值处理）；取值方式为'clock'或'reference'等，含义同_layout_plan。

#### 异常说明

与consume_columns相同的身份、时间缺失、时间回退、预算错误；失败后禁止继续使用。

源码：[`src/chronaxis/execution/raw_signal_groups.py:358`](../../../src/chronaxis/execution/raw_signal_groups.py#L358)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RawSignalGroups-_layout_scalars"></a>
### `RawSignalGroups._layout_scalars`

把一种报文在本批内的各字段值整列归一化成标量。

```python
RawSignalGroups._layout_scalars(plan, columns, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|tuple|是|无|位置或关键字。_layout_plan的结果，每项是(定义, 来源引用, 值列位置或None, 取值方式)。|
|`columns`|tuple|是|无|位置或关键字。该布局的值列元组。|
|`count`|int|是|无|位置或关键字。该布局在本批的行数。|

#### 返回说明

(标量列list, 枚举码列list)，与plan逐项对应；每个标量列长度为count。非ENUM字段的枚举码列为None。

#### 异常说明

归一化的类型、数值或内存错误原样传播。纯时钟字段共用初始化时建立的无效占位；参考后端逐值调用参考归一化；其余走数组归一化。

源码：[`src/chronaxis/execution/raw_signal_groups.py:469`](../../../src/chronaxis/execution/raw_signal_groups.py#L469)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:499`](../../../src/chronaxis/execution/raw_signal_groups.py#L499)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:512`](../../../src/chronaxis/execution/raw_signal_groups.py#L512)（行号对应 Chronaxis 0.7.0 源码）。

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

源码：[`src/chronaxis/execution/raw_signal_groups.py:524`](../../../src/chronaxis/execution/raw_signal_groups.py#L524)（行号对应 Chronaxis 0.7.0 源码）。
