# `chronaxis.sources.mdf_rules`

测量通道的换算规则：原始值变成物理数值，或变成状态文字（MF4-01/C2、C3）。

职责: 把换算块（MDF 4的CC、MDF 2与3的CC，都先读成MDFConversion）解释成ValueRule；整批换算；给出状态文字表。
输入: MDF4File（或MDF3File）与通道。输出: ValueRule。
约束: 线性、有理式、多项式、指数、对数、三种查表都换成float64；没有换算（或系数恰好是1、偏移是0）的整数保持整数。
    文字表的数值取原始值；表里另有给其余数值用的换算时取它换算后的值，与DBC里“系数加取值表”的信号相同。
    文字公式、文字到数、文字到文字的换算不支持，用到该通道时报错。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFConversion](chronaxis.sources.mdf_blocks.md#api-MDFConversion)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)

## 对象导航

|对象|用途|
|---|---|
|[`ValueRule`](#api-ValueRule)|一个通道怎样换算。|
|[`ValueRule.numbers`](#api-ValueRule-numbers)|整批换成物理数值。|
|[`ValueRule.coded`](#api-ValueRule-coded)|文字表是不是一个整数码对一段文字，且没有“其余的值”的文字。这时状态文字的码就是原始值。|
|[`ValueRule.choices`](#api-ValueRule-choices)|状态文字的取值表，与codes给出的码对应。|
|[`ValueRule.codes`](#api-ValueRule-codes)|整批换成choices里的码。|
|[`ValueRule.state_labels`](#api-ValueRule-state_labels)|数值通道的状态文字，供条件里写文字比较。|
|[`_first_range`](#api-_first_range)|各个值落在第几个范围里，落在几个里时取第一个，都不在时为范围数。|
|[`plain_dtype`](#api-plain_dtype)|通道的数值最合适的类型。|
|[`value_rule`](#api-value_rule)|解释一个通道的换算。|
|[`_unsupported`](#api-_unsupported)|不支持的换算的报错。|
|[`_rule`](#api-_rule)|解释一个换算块。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from .mdf_blocks import MDF4File, MDFChannel, MDFConversion, MDFError
```

</details>

<a id="api-ValueRule"></a>
## `ValueRule`

一个通道怎样换算。

kind为换算种类（本模块的常量）；values为参数；integer为True时换算后仍是整数；unit为单位，没有时为空；note为要告诉用户的事，没有时为空。
texts为状态文字表，元组，各项(下限, 上限, 文字)，按表里的先后；other为表以外的值的文字，没有时为None；fallback为表以外的值用的换算，没有时为None。
is_text为True时通道本身存的就是文字。

```python
class ValueRule
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|int|是|无|换算种类，本模块的常量。|
|`values`|tuple|是|无|换算的参数。|
|`integer`|bool|是|无|True表示换算后仍是整数。|
|`unit`|str|否|''|单位，没有时为空文字。|
|`note`|str|否|''|要告诉用户的事，没有时为空文字。|
|`texts`|tuple|否|()|状态文字表，各项(下限, 上限, 文字)，按表里的先后。|
|`other`|str &#124; None|否|None|表以外的值的文字；没有时为None。|
|`fallback`|[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule) &#124; None|否|None|表以外的值用的换算；没有时为None。|
|`is_text`|bool|否|False|True表示通道本身存的就是文字。|

源码：[`src/chronaxis/sources/mdf_rules.py:22`](../../../src/chronaxis/sources/mdf_rules.py#L22)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueRule-numbers"></a>
### `ValueRule.numbers`

整批换成物理数值。

```python
ValueRule.numbers(raw: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。uint64、int64或float64的原始值。|

#### 返回说明

float64数组；integer为True时原样返回。

#### 异常说明

无，除以0等得到非有限值。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_rules.py:39`](../../../src/chronaxis/sources/mdf_rules.py#L39)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueRule-coded"></a>
### `ValueRule.coded`

文字表是不是一个整数码对一段文字，且没有“其余的值”的文字。这时状态文字的码就是原始值。

```python
ValueRule.coded: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf_rules.py:74`](../../../src/chronaxis/sources/mdf_rules.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueRule-choices"></a>
### `ValueRule.choices`

状态文字的取值表，与codes给出的码对应。

```python
ValueRule.choices() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[[码, 文字], ...]。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/sources/mdf_rules.py:78`](../../../src/chronaxis/sources/mdf_rules.py#L78)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueRule-codes"></a>
### `ValueRule.codes`

整批换成choices里的码。

```python
ValueRule.codes(raw: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。原始值。|

#### 返回说明

数值数组；coded时就是原始值，否则是文字表里的第几项，都不符合的是项数。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_rules.py:85`](../../../src/chronaxis/sources/mdf_rules.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueRule-state_labels"></a>
### `ValueRule.state_labels`

数值通道的状态文字，供条件里写文字比较。

```python
ValueRule.state_labels() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

((换算后的值, 文字), ...)；不是一码一文字的表返回空。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_rules.py:91`](../../../src/chronaxis/sources/mdf_rules.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_first_range"></a>
## `_first_range`

各个值落在第几个范围里，落在几个里时取第一个，都不在时为范围数。

```python
_first_range(raw: np.ndarray, low: np.ndarray, high: np.ndarray, closed: bool=False) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。原始值；low (np.ndarray): 各范围的下限；high (np.ndarray): 各范围的上限；closed (bool): True时浮点数也包含上限。|
|`low`|np.ndarray|是|无|位置或关键字。low (np.ndarray): 各范围的下限|
|`high`|np.ndarray|是|无|位置或关键字。high (np.ndarray): 各范围的上限|
|`closed`|bool|否|False|位置或关键字。closed (bool): True时浮点数也包含上限。|

### 返回说明

intp数组。

### 异常说明

无。标准规定整数通道的范围两头都包含，浮点通道不包含上限。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_rules.py:101`](../../../src/chronaxis/sources/mdf_rules.py#L101)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-plain_dtype"></a>
## `plain_dtype`

通道的数值最合适的类型。

```python
plain_dtype(rule: ValueRule, channel: MDFChannel) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)|是|无|位置或关键字。换算；channel (MDFChannel): 通道。|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道。|

### 返回说明

'float64'、'int64'，或只有它装得下时的'uint64'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/mdf_rules.py:114`](../../../src/chronaxis/sources/mdf_rules.py#L114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-value_rule"></a>
## `value_rule`

解释一个通道的换算。

```python
value_rule(file: MDF4File, channel: MDFChannel) -> ValueRule
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。打开的文件；channel (MDFChannel): 通道。|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 通道。|

### 返回说明

ValueRule。

### 异常说明

MDFError为不支持的换算或参数不全。

返回类型：[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)。

源码：[`src/chronaxis/sources/mdf_rules.py:119`](../../../src/chronaxis/sources/mdf_rules.py#L119)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unsupported"></a>
## `_unsupported`

不支持的换算的报错。

```python
_unsupported(file: MDF4File, channel: MDFChannel, kind: int) -> MDFError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件与通道；kind (int): 换算种类。|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。file (MDF4File)、channel (MDFChannel): 文件与通道|
|`kind`|int|是|无|位置或关键字。kind (int): 换算种类。|

### 返回说明

MDFError。

### 异常说明

无。

返回类型：[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)。

源码：[`src/chronaxis/sources/mdf_rules.py:131`](../../../src/chronaxis/sources/mdf_rules.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rule"></a>
## `_rule`

解释一个换算块。

```python
_rule(file: MDF4File, channel: MDFChannel, rule: 'MDFConversion | None', integer: bool, unit: str, depth: int) -> ValueRule
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。所在文件与通道；rule (MDFConversion &#124; None): 换算块；integer (bool): 原始值是不是整数；|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。file (MDF4File)、channel (MDFChannel): 所在文件与通道|
|`rule`|[MDFConversion](chronaxis.sources.mdf_blocks.md#api-MDFConversion) &#124; None|是|无|位置或关键字。rule (MDFConversion &#124; None): 换算块|
|`integer`|bool|是|无|位置或关键字。integer (bool): 原始值是不是整数|
|`unit`|str|是|无|位置或关键字。通道自己写的单位；depth (int): 第几层，防止换算互相引用。|
|`depth`|int|是|无|位置或关键字。depth (int): 第几层，防止换算互相引用。|

### 返回说明

ValueRule。

### 异常说明

MDFError。

返回类型：[ValueRule](chronaxis.sources.mdf_rules.md#api-ValueRule)。

源码：[`src/chronaxis/sources/mdf_rules.py:136`](../../../src/chronaxis/sources/mdf_rules.py#L136)（行号对应 Chronaxis 0.7.0 源码）。
