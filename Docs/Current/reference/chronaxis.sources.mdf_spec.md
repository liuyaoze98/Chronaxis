# `chronaxis.sources.mdf_spec`

MDF文件来源的声明（MF4-01）。

职责: 只放配置检查与工作进程都要用的声明类，不读文件。
约束: 不导入numpy：快速通道的工作进程会经text_can_spec导入本模块，不能因此多加载一个库。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[TimeType](chronaxis.core.types.md#api-TimeType)、[TimebaseSpec](chronaxis.core.models.md#api-TimebaseSpec)

## 对象导航

|对象|用途|
|---|---|
|[`MDFSpec`](#api-MDFSpec)|单个MDF 4总线记录的声明；构造时不读文件。|
|[`MDFSpec.__post_init__`](#api-MDFSpec-__post_init__)|核对类型与范围。|
|[`MDFField`](#api-MDFField)|要取哪个通道。channel为通道名；group为组名，或inspect列出的组号（从1起），没写为None；state为True时取状态文字的码（见ValueRule.codes），否则取数值。|
|[`MDFField.key`](#api-MDFField-key)|信号定义里field的写法。|
|[`MDFField.from_key`](#api-MDFField-from_key)|由key还原。|
|[`MDFField.__str__`](#api-MDFField-__str__)|报错里的叫法。|
|[`MDFSignalSpec`](#api-MDFSignalSpec)|测量信号来源的声明；构造时不读文件。name为来源名；inputs为各文件的MDFSpec，时间规则与报文来源相同；timebase为时间基准。|
|[`MDFSignalSpec.__post_init__`](#api-MDFSignalSpec-__post_init__)|核对类型。|
|[`MDFSignalSpec.paths`](#api-MDFSignalSpec-paths)|各文件的路径。|
|[`MDFSignalSpec.offset_ns`](#api-MDFSignalSpec-offset_ns)|来源整体的平移，不含逐文件的部分。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from pathlib import Path
from ..core.models import TimebaseSpec
from ..core.types import TimeType
from ..core.validation import require_identifier
from ..timebase.conversion import require_int64_ns
```

</details>

<a id="api-MDFSpec"></a>
## `MDFSpec`

单个MDF 4总线记录的声明；构造时不读文件。

```python
class MDFSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|文件。|
|`offset_ns`|int|否|0|分析平移（来源与逐文件偏移之和）。|
|`absolute`|bool|否|False|True为按绝对时间读。|
|`timezone_offset_minutes`|int &#124; None|否|None|配置写的时区；没写为None。|
|`file_offset_ns`|int|否|0|offset_ns中逐文件的部分；没有日期的文件导出时用它接续。|
|`start_ns`|int &#124; None|否|None|显式记录开始时刻（不带时区的当地时间纳秒），替代文件头日期。|

源码：[`src/chronaxis/sources/mdf_spec.py:19`](../../../src/chronaxis/sources/mdf_spec.py#L19)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSpec-__post_init__"></a>
### `MDFSpec.__post_init__`

核对类型与范围。

```python
MDFSpec.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

TypeError、ValueError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_spec.py:28`](../../../src/chronaxis/sources/mdf_spec.py#L28)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFField"></a>
## `MDFField`

要取哪个通道。channel为通道名；group为组名，或inspect列出的组号（从1起），没写为None；state为True时取状态文字的码（见ValueRule.codes），否则取数值。

```python
class MDFField
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|str|是|无|通道名，区分大小写。|
|`group`|str &#124; int &#124; None|否|None|组名，或inspect列出的组号（从1起）；没写为None。|
|`state`|bool|否|False|True时取状态文字的码（见ValueRule.codes），否则取数值。|

源码：[`src/chronaxis/sources/mdf_spec.py:42`](../../../src/chronaxis/sources/mdf_spec.py#L42)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFField-key"></a>
### `MDFField.key`

信号定义里field的写法。

```python
MDFField.key: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

str。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_spec.py:49`](../../../src/chronaxis/sources/mdf_spec.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFField-from_key"></a>
### `MDFField.from_key`

由key还原。

```python
MDFField.from_key(key: str) -> 'MDFField'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|str|是|无|位置或关键字。见key。|

#### 返回说明

MDFField。

#### 异常说明

无。

返回类型：[MDFField](chronaxis.sources.mdf_spec.md#api-MDFField)。

源码：[`src/chronaxis/sources/mdf_spec.py:56`](../../../src/chronaxis/sources/mdf_spec.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFField-__str__"></a>
### `MDFField.__str__`

报错里的叫法。

```python
MDFField.__str__() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

str。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_spec.py:60`](../../../src/chronaxis/sources/mdf_spec.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalSpec"></a>
## `MDFSignalSpec`

测量信号来源的声明；构造时不读文件。name为来源名；inputs为各文件的MDFSpec，时间规则与报文来源相同；timebase为时间基准。

```python
class MDFSignalSpec
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|来源名。|
|`inputs`|tuple|是|无|各文件的MDFSpec，时间规则与报文来源相同。|
|`timebase`|[TimebaseSpec](chronaxis.core.models.md#api-TimebaseSpec)|是|无|时间基准。|

源码：[`src/chronaxis/sources/mdf_spec.py:66`](../../../src/chronaxis/sources/mdf_spec.py#L66)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalSpec-__post_init__"></a>
### `MDFSignalSpec.__post_init__`

核对类型。

```python
MDFSignalSpec.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

TypeError、ValueError。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_spec.py:72`](../../../src/chronaxis/sources/mdf_spec.py#L72)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalSpec-paths"></a>
### `MDFSignalSpec.paths`

各文件的路径。

```python
MDFSignalSpec.paths: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

Path元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_spec.py:83`](../../../src/chronaxis/sources/mdf_spec.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MDFSignalSpec-offset_ns"></a>
### `MDFSignalSpec.offset_ns`

来源整体的平移，不含逐文件的部分。

```python
MDFSignalSpec.offset_ns: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_spec.py:88`](../../../src/chronaxis/sources/mdf_spec.py#L88)（行号对应 Chronaxis 0.7.0 源码）。
