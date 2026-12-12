# `chronaxis.core.state_labels`

状态文字与状态码的相互换算（FIX-STATE-01）。

职责：条件里把信号与一个状态码或一段取值表文字比较时，按信号自己的取值表找出应比较的值。
- 数值信号（int64、uint64、float64）：写文字时换成该文字对应的解码值。取值表来自DBC，在
  SignalDefinition.state_labels中。
- 枚举信号（enum）：写整数码时换成该码对应的文字。取值表在choices中。
输入：信号定义与用户写的字面量。输出：应比较的值，或带修正提示的ValueError。
约束：
- 文字必须与取值表逐字相同，大小写、空格、全角/半角与标点都算，不做模糊匹配。
  只差这些时，错误里指出取值表的准确写法。
- 对应的码全部按无效处理时报错，因为这样的条件永远不会成立。
- 带引号的文字一律按取值表文字比较，不加引号的数字按状态码比较。文字看起来像数字时：
  取值表里没有这段文字则在报错中提示“去掉引号按状态码比较”；有这段文字、但对应的码不是这个数字时，
  由numeric_text_notice给出提醒（检查配置与运行输出列出，不报错）。
本模块不读文件、不改信号定义，表达式编译器、预设与检查报告共用。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[SignalDType](chronaxis.core.types.md#api-SignalDType)

## 对象导航

|对象|用途|
|---|---|
|[`_loose`](#api-_loose)|把文字化成只用于近似提示的比较形式。|
|[`as_number`](#api-as_number)|判断一段文字是否写成了数字（FIX-STATE-01）。|
|[`state_pairs`](#api-state_pairs)|取信号的取值表。|
|[`_same`](#api-_same)|按类型与数值比较两个码，bool不当作0/1。|
|[`_invalid`](#api-_invalid)|判断一个码是否按无效处理。|
|[`_choices_text`](#api-_choices_text)|列出可选文字，供错误提示。|
|[`match_text`](#api-match_text)|把一段状态文字换成应比较的值。|
|[`match_code`](#api-match_code)|把枚举信号的整数码换成应比较的文字。|
|[`numeric_text_notice`](#api-numeric_text_notice)|文字看起来像数字、取值表也有这段文字，但对应的码不是这个数字时，给出提醒（FIX-STATE-01）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .types import SignalDType
```

</details>

<a id="api-_loose"></a>
## `_loose`

把文字化成只用于近似提示的比较形式。

```python
_loose(text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。要做近似比较的文字；只用于报错时提示取值表的准确写法，不用于匹配。|

### 返回说明

NFKC全半角统一、忽略大小写并去掉全部空白后的文字。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:26`](../../../src/chronaxis/core/state_labels.py#L26)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-as_number"></a>
## `as_number`

判断一段文字是否写成了数字（FIX-STATE-01）。

```python
as_number(text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。带引号写的状态文字；判断它去掉首尾空白后是否写成了数字。|

### 返回说明

去掉首尾空白后能读成整数（含0x、0b等前缀）或有限小数时返回该数，否则None。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:31`](../../../src/chronaxis/core/state_labels.py#L31)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-state_pairs"></a>
## `state_pairs`

取信号的取值表。

```python
state_pairs(definition)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。信号定义；枚举信号读choices，数值信号读state_labels。|

### 返回说明

((比较用的值, 文字), ...)。枚举信号为(原编码, 文字)，数值信号为(解码值, 文字)；没有取值表时为空元组。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:52`](../../../src/chronaxis/core/state_labels.py#L52)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_same"></a>
## `_same`

按类型与数值比较两个码，bool不当作0/1。

```python
_same(a, b)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`a`|int &#124; float &#124; bool &#124; str|是|无|位置或关键字。取值表或配置中的一个码。|
|`b`|int &#124; float &#124; bool &#124; str|是|无|位置或关键字。另一个码；bool只与bool相等，不当作0/1。|

### 返回说明

是否相同。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:66`](../../../src/chronaxis/core/state_labels.py#L66)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_invalid"></a>
## `_invalid`

判断一个码是否按无效处理。

```python
_invalid(definition, value)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。信号定义；读取invalid_ranges与invalid_values。|
|`value`|int &#124; float &#124; bool &#124; str|是|无|位置或关键字。取值表中的码：枚举信号为原编码，数值信号为解码值。|

### 返回说明

落在DBC自动无效区间（invalid_ranges）或invalid_values中时为True。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:73`](../../../src/chronaxis/core/state_labels.py#L73)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_choices_text"></a>
## `_choices_text`

列出可选文字，供错误提示。

```python
_choices_text(pairs)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pairs`|tuple[tuple[int &#124; float &#124; bool &#124; str, str], ...]|是|无|位置或关键字。信号的取值表（码, 文字）；用于在报错中列出可选文字。|

### 返回说明

去重后最多30项的文字说明。

### 异常说明

无。

源码：[`src/chronaxis/core/state_labels.py:85`](../../../src/chronaxis/core/state_labels.py#L85)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-match_text"></a>
## `match_text`

把一段状态文字换成应比较的值。

```python
match_text(definition, text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。要比较的信号定义，须有取值表。|
|`text`|str|是|无|位置或关键字。条件或mode_value中写的状态文字；须与取值表逐字相同。|

### 返回说明

数值信号为该文字对应的全部有效解码值（tuple，按取值表顺序去重）；枚举信号为(text,)。

### 异常说明

ValueError为信号没有取值表、文字不在取值表中（列可选文字，近似时指出准确写法），或该文字对应的码全部按无效处理。

源码：[`src/chronaxis/core/state_labels.py:91`](../../../src/chronaxis/core/state_labels.py#L91)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-match_code"></a>
## `match_code`

把枚举信号的整数码换成应比较的文字。

```python
match_code(definition, value)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。要比较的枚举信号定义。|
|`value`|int|是|无|位置或关键字。条件或mode_value中写的整数状态码（不含bool）。|

### 返回说明

该码对应的文字。

### 异常说明

ValueError为码不在取值表中、该码按无效处理，或这段文字同时用于其他码（按文字比较无法区分，提示改写enum_code）。

源码：[`src/chronaxis/core/state_labels.py:125`](../../../src/chronaxis/core/state_labels.py#L125)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-numeric_text_notice"></a>
## `numeric_text_notice`

文字看起来像数字、取值表也有这段文字，但对应的码不是这个数字时，给出提醒（FIX-STATE-01）。

```python
numeric_text_notice(definition, text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。要比较的信号定义，读取其取值表。|
|`text`|str|是|无|位置或关键字。带引号写的状态文字；只有像数字且对应的码不是这个数字时才给提醒。|

### 返回说明

提醒文字（不含位置）；文字不像数字、取值表没有这段文字、对应码正好就是这个数字，或信号没有取值表时为None。

### 异常说明

无；取值表里没有这段文字等错误由match_text在检查配置时报告。例: 取值表0 "1"、1 "0"时，state == "1"选的是码0，提醒“文字'1'对应状态码0，不是状态码1”。

源码：[`src/chronaxis/core/state_labels.py:148`](../../../src/chronaxis/core/state_labels.py#L148)（行号对应 Chronaxis 0.4.0 源码）。
