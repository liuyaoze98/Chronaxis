# `chronaxis.results.frame_edit_codes`

改写的值写成原始码（CAN-TOOLS-04/B4，BL-23）：values: raw，十六进制与二进制文字，以及取值表文字本身像数时的两种读法。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第41小节，决定见Docs/Decisions/CAN-TOOLS-04.md第61、76至78项。

要解决的问题: 值本来就是原始码时（解码导出values: raw的表，或照协议里的十六进制写），不必先按系数、偏移换成物理值再写；DBC没登记的码、超出DBC范围的码也能照写。
输入: 一条改写的values（physical或raw），value、points或取值文件格子里的文字，目标位置的位版式。
输出: 换成原始码以后的位版式、取值表与定值，后面的编码、取值与计数照旧。
处理步骤:
    1. read_values核对values；为raw时as_codes把位版式换成系数1、偏移0、没有单位、没有取值表、没有DBC范围的样子，于是“物理值”就是码；
    2. code_value、code_points把'0x…'、'0b…'按位的样子读成码（有符号的位置上最高位是1的就是负数码），放在数该在的地方；不能写码的地方报错并说明改法；
    3. 文字既是取值表里的、又能读成码或数时，两种读法得到的码相同才写，不同就报错（决定第61项），不悄悄取其中一种。
约束: 只看配置与DBC定义，不读报文文件；IEEE浮点信号的“原始码”就是浮点数本身，不能写成十六进制文字；字节串位置不经过这里。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`read_values`](#api-read_values)|核对一条改写的values。|
|[`as_codes`](#api-as_codes)|把位版式换成“值就是原始码”的样子。|
|[`codes_field`](#api-codes_field)|把一个位置的各种帧都换成“值就是原始码”。|
|[`is_code_text`](#api-is_code_text)|是不是十六进制或二进制文字。|
|[`takes_codes`](#api-takes_codes)|这个位置写的数是不是原始码，因而能写十六进制、二进制文字。|
|[`code_of`](#api-code_of)|按位的样子读一段十六进制、二进制文字。|
|[`no_code`](#api-no_code)|一段十六进制、二进制文字不能写在这个位置的原因。|
|[`raw_text`](#api-raw_text)|写了values: raw而值是文字时的说明；表头带raw标记的列里写了文字时也由这里说明。|
|[`equal_texts`](#api-equal_texts)|取值表里与一段文字是同一个数的文字，例如'1'与取值表里的'1.0'（表格软件存一遍就会这样）。|
|[`_read`](#api-_read)|配置里的一段文字怎样写：换成码，或照取值表的文字写。|
|[`code_value`](#api-code_value)|定值里的十六进制、二进制文字换成码；数与取值表文字原样返回。|
|[`code_points`](#api-code_points)|取值表里的十六进制、二进制文字换成码，放在数该在的地方；其余文字留着。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import replace
from fractions import Fraction
from ..planning.checks import PlanValidationError
from .frame_edit import _shown_name
```

</details>

<a id="api-read_values"></a>
## `read_values`

核对一条改写的values。

```python
read_values(item: dict, path: str) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写（键已核对过）；path (str): 它在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置。|

### 返回说明

写了raw时为True。

### 异常说明

PlanValidationError为不认识的值；choices是解码导出才有的写法，单独说明。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit_codes.py:28`](../../../src/chronaxis/results/frame_edit_codes.py#L28)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-as_codes"></a>
## `as_codes`

把位版式换成“值就是原始码”的样子。

```python
as_codes(layout: 'SignalLayout') -> 'SignalLayout'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

新的位版式，physical为原来的；字节串位置没有码，原样返回。

### 异常说明

无。

返回类型：SignalLayout。

源码：[`src/chronaxis/results/frame_edit_codes.py:44`](../../../src/chronaxis/results/frame_edit_codes.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-codes_field"></a>
## `codes_field`

把一个位置的各种帧都换成“值就是原始码”。

```python
codes_field(field: 'SignalField') -> 'SignalField'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|SignalField|是|无|位置或关键字。要改的位置。|

### 返回说明

新的SignalField。

### 异常说明

无。

返回类型：SignalField。

源码：[`src/chronaxis/results/frame_edit_codes.py:54`](../../../src/chronaxis/results/frame_edit_codes.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-is_code_text"></a>
## `is_code_text`

是不是十六进制或二进制文字。

```python
is_code_text(value: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里的值，或取值文件的一格。|

### 返回说明

bool，例如'0x1068'、'0B101'为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit_codes.py:59`](../../../src/chronaxis/results/frame_edit_codes.py#L59)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-takes_codes"></a>
## `takes_codes`

这个位置写的数是不是原始码，因而能写十六进制、二进制文字。

```python
takes_codes(layout: 'SignalLayout') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

写了values: raw，或按位定位而没配系数、偏移的位置为True；浮点信号、字节串为False。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit_codes.py:64`](../../../src/chronaxis/results/frame_edit_codes.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-code_of"></a>
## `code_of`

按位的样子读一段十六进制、二进制文字。

```python
code_of(layout: 'SignalLayout', text: str, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。整数位置的位版式；text (str): 文字（is_code_text为True）；where (str): 它在配置里的位置。|
|`text`|str|是|无|位置或关键字。text (str): 文字（is_code_text为True）|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

原始码；有符号的位置上最高位是1时为负数，例如16位有符号的'0xFF38'是-200。

### 异常说明

PlanValidationError为位数不够放。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_codes.py:74`](../../../src/chronaxis/results/frame_edit_codes.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-no_code"></a>
## `no_code`

一段十六进制、二进制文字不能写在这个位置的原因。

```python
no_code(layout: 'SignalLayout', text: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；text (str): 文字。|
|`text`|str|是|无|位置或关键字。text (str): 文字。|

### 返回说明

(说明, 改法)，英文。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_codes.py:88`](../../../src/chronaxis/results/frame_edit_codes.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-raw_text"></a>
## `raw_text`

写了values: raw而值是文字时的说明；表头带raw标记的列里写了文字时也由这里说明。

```python
raw_text(layout: 'SignalLayout', text: str, marked: bool=False) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。as_codes的结果；text (str): 配置里的值，或取值文件的一格；marked (bool): True为由表头的raw标记知道是原始码（CAN-TOOLS-04/F1）， 这时改写里没有values可删，改法不同。|
|`text`|str|是|无|位置或关键字。text (str): 配置里的值，或取值文件的一格|
|`marked`|bool|否|False|位置或关键字。marked (bool): True为由表头的raw标记知道是原始码（CAN-TOOLS-04/F1），     这时改写里没有values可删，改法不同。|

### 返回说明

(说明, 改法)，英文；文字在原来的取值表里时，改法写出它的码。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_codes.py:97`](../../../src/chronaxis/results/frame_edit_codes.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-equal_texts"></a>
## `equal_texts`

取值表里与一段文字是同一个数的文字，例如'1'与取值表里的'1.0'（表格软件存一遍就会这样）。

```python
equal_texts(layout: 'SignalLayout', text: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；text (str): 文字。|
|`text`|str|是|无|位置或关键字。text (str): 文字。|

### 返回说明

[(码, 取值表里的文字), ...]；text不能读成数时为空列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_codes.py:112`](../../../src/chronaxis/results/frame_edit_codes.py#L112)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_read"></a>
## `_read`

配置里的一段文字怎样写：换成码，或照取值表的文字写。

```python
_read(layout: 'SignalLayout', text: str, apply: str, where: str) -> 'int | str'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式（不是字节串）；text (str): value或一个点的文字；apply (str): 'set'、'add'或'multiply'；where (str): 它在配置里的位置。|
|`text`|str|是|无|位置或关键字。text (str): value或一个点的文字|
|`apply`|str|是|无|位置或关键字。apply (str): 'set'、'add'或'multiply'|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

原始码（整数），或文字——是取值表里的，或认不出、留给后面报错的。

### 异常说明

PlanValidationError为不能写码的位置写了码、位数不够放、乘数写成码、写了values: raw却写文字，或两种读法的码不同。

返回类型：int &#124; str。

源码：[`src/chronaxis/results/frame_edit_codes.py:123`](../../../src/chronaxis/results/frame_edit_codes.py#L123)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-code_value"></a>
## `code_value`

定值里的十六进制、二进制文字换成码；数与取值表文字原样返回。

```python
code_value(layout: 'SignalLayout', value: object, apply: str, path: str) -> object
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；value (object): 配置里value的值，没写时为None；apply (str): 'set'、'add'或'multiply'；path (str): 这一条改写在配置里的位置。|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值，没写时为None|
|`apply`|str|是|无|位置或关键字。apply (str): 'set'、'add'或'multiply'|
|`path`|str|是|无|位置或关键字。path (str): 这一条改写在配置里的位置。|

### 返回说明

整数码，或原来的值。

### 异常说明

PlanValidationError见_read，报在value。

返回类型：object。

源码：[`src/chronaxis/results/frame_edit_codes.py:158`](../../../src/chronaxis/results/frame_edit_codes.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-code_points"></a>
## `code_points`

取值表里的十六进制、二进制文字换成码，放在数该在的地方；其余文字留着。

```python
code_points(layout: 'SignalLayout', points: 'ValuePoints | None', apply: str) -> 'ValuePoints | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；points (ValuePoints &#124; None): 配置里的points；apply (str): 'set'、'add'或'multiply'。|
|`points`|ValuePoints &#124; None|是|无|位置或关键字。points (ValuePoints &#124; None): 配置里的points|
|`apply`|str|是|无|位置或关键字。apply (str): 'set'、'add'或'multiply'。|

### 返回说明

新的ValuePoints；没有文字、是字节串或没写points时原样返回。

### 异常说明

PlanValidationError见_read，报在这段文字第一次出现的点；换完以后仍有文字而写了linear、smooth时，报在connect。

返回类型：ValuePoints &#124; None。

源码：[`src/chronaxis/results/frame_edit_codes.py:167`](../../../src/chronaxis/results/frame_edit_codes.py#L167)（行号对应 Chronaxis 0.7.0 源码）。
