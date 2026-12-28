# `chronaxis.planning.mdf_defaults`

从测量文件的通道描述补全信号声明（MF4-01/C2），不读取测量数据。

职责: 解析signal_mdf信号的field写法；没写的类型、单位、状态文字表从第一个文件的通道描述里取；同一次编译里每个文件只打开一次。
输入: 信号配置与MDFSignalSpec。输出: 补全后的信号配置与信号定义用的field文字。
约束: 类型、单位、文字表都写明时不打开文件。取到的单位只作输入单位，换算仍由用户写的unit决定；不自动判定无效码。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ChannelIndex](chronaxis.sources.mdf_signal.md#api-ChannelIndex)、[FoundChannel](chronaxis.sources.mdf_signal.md#api-FoundChannel)、[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)、[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[SignalDType](chronaxis.core.types.md#api-SignalDType)、[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)

## 对象导航

|对象|用途|
|---|---|
|[`mdf_field`](#api-mdf_field)|解析field：通道名，或{group: 组名或组号, channel: 通道名}。|
|[`MDFDefaults`](#api-MDFDefaults)|一次计划编译里打开的测量文件。状态: _open为路径→ChannelIndex；_failed为路径→第一次报错的位置。用完要close。|
|[`MDFDefaults.__init__`](#api-MDFDefaults-__init__)||
|[`MDFDefaults.close`](#api-MDFDefaults-close)|关闭打开的文件；可以重复调用。|
|[`MDFDefaults._find`](#api-MDFDefaults-_find)|在来源的第一个文件里找通道。|
|[`MDFDefaults.fill`](#api-MDFDefaults-fill)|补全一个信号。|
|[`MDFDefaults._code`](#api-MDFDefaults-_code)|核对能不能取原始码，补上它的类型。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.types import SignalDType
from ..results.budget import ResourceBudget
from ..sources.mdf3_blocks import open_mdf
from ..sources.mdf_rules import ValueRule, plain_dtype
from ..sources.mdf_signal import ChannelIndex, FoundChannel
from ..sources.mdf_spec import MDFField, MDFSignalSpec
from .checks import PlanValidationError, object_at, text_at
```

</details>

<a id="api-mdf_field"></a>
## `mdf_field`

解析field：通道名，或{group: 组名或组号, channel: 通道名}。

```python
mdf_field(value: object, path: str) -> MDFField
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置原值；path (str): 报错位置。|
|`path`|str|是|无|位置或关键字。path (str): 报错位置。|

### 返回说明

MDFField。

### 异常说明

PlanValidationError。

返回类型：[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)。

源码：[`src/chronaxis/planning/mdf_defaults.py:18`](../../../src/chronaxis/planning/mdf_defaults.py#L18)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults"></a>
## `MDFDefaults`

一次计划编译里打开的测量文件。状态: _open为路径→ChannelIndex；_failed为路径→第一次报错的位置。用完要close。

```python
MDFDefaults() -> None
```


源码：[`src/chronaxis/planning/mdf_defaults.py:29`](../../../src/chronaxis/planning/mdf_defaults.py#L29)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults-__init__"></a>
### `MDFDefaults.__init__`



```python
MDFDefaults.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无；不打开文件。

返回类型：None。

源码：[`src/chronaxis/planning/mdf_defaults.py:32`](../../../src/chronaxis/planning/mdf_defaults.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults-close"></a>
### `MDFDefaults.close`

关闭打开的文件；可以重复调用。

```python
MDFDefaults.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/planning/mdf_defaults.py:36`](../../../src/chronaxis/planning/mdf_defaults.py#L36)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults-_find"></a>
### `MDFDefaults._find`

在来源的第一个文件里找通道。

```python
MDFDefaults._find(config: MDFSignalSpec, field: MDFField, path: str) -> FoundChannel
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)|是|无|位置或关键字。来源；field (MDFField): 通道；path (str): 信号的配置位置。|
|`field`|[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)|是|无|位置或关键字。field (MDFField): 通道|
|`path`|str|是|无|位置或关键字。path (str): 信号的配置位置。|

#### 返回说明

FoundChannel。

#### 异常说明

PlanValidationError。

返回类型：[FoundChannel](chronaxis.sources.mdf_signal.md#api-FoundChannel)。

源码：[`src/chronaxis/planning/mdf_defaults.py:41`](../../../src/chronaxis/planning/mdf_defaults.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults-fill"></a>
### `MDFDefaults.fill`

补全一个信号。

```python
MDFDefaults.fill(raw: dict, config: MDFSignalSpec, field: MDFField, path: str, *, need_code: bool=False, need_text: bool=False) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。信号配置；config (MDFSignalSpec): 来源；field (MDFField): 通道；path (str): 信号的配置位置；|
|`config`|[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)|是|无|位置或关键字。config (MDFSignalSpec): 来源|
|`field`|[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)|是|无|位置或关键字。field (MDFField): 通道|
|`path`|str|是|无|位置或关键字。path (str): 信号的配置位置|
|`need_code`|bool|否|False|仅关键字。表达式里用了它的原始码；need_text (bool): 条件里拿它与状态文字比较。|
|`need_text`|bool|否|False|仅关键字。need_text (bool): 条件里拿它与状态文字比较。|

#### 返回说明

(补全后的配置, 信号定义用的field文字, 状态文字((值, 文字), ...))。

#### 异常说明

PlanValidationError为文件打不开、找不到通道、不支持的换算，或通道存的内容与声明不符。

返回类型：tuple。

源码：[`src/chronaxis/planning/mdf_defaults.py:57`](../../../src/chronaxis/planning/mdf_defaults.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFDefaults-_code"></a>
### `MDFDefaults._code`

核对能不能取原始码，补上它的类型。

```python
MDFDefaults._code(result: dict, rule: ValueRule, field: MDFField, data_type: int, path: str) -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|dict|是|无|位置或关键字。正在补的配置；rule (ValueRule): 换算；field (MDFField): 通道；data_type (int): MDF的数据类型编号；path (str): 位置。|
|`rule`|[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)|是|无|位置或关键字。rule (ValueRule): 换算|
|`field`|[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)|是|无|位置或关键字。field (MDFField): 通道|
|`data_type`|int|是|无|位置或关键字。data_type (int): MDF的数据类型编号|
|`path`|str|是|无|位置或关键字。path (str): 位置。|

#### 返回说明

None。

#### 异常说明

PlanValidationError。

返回类型：None。

源码：[`src/chronaxis/planning/mdf_defaults.py:95`](../../../src/chronaxis/planning/mdf_defaults.py#L95)（行号对应 Chronaxis 0.7.0 源码）。
