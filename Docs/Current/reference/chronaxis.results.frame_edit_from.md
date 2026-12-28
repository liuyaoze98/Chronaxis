# `chronaxis.results.frame_edit_from`

改写报文的值取自分析里别的信号或派生量（CAN-TOOLS-04/D2，BL-23）：核对from、换算单位、查文字、换成原始码写回去。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第38小节，决定见Docs/Decisions/CAN-TOOLS-04.md第74项。

要解决的问题: 要写进报文的值已经在分析里算得出来（例如“电压减100”，或另一份信号表里的设定值）时，不必先导出成取值文件再写回来。
输入: 分析配置里一条改写的from（信号或派生量的名字）与它的overflow、apply；写出时各帧那一刻这个名字的值（execution.record_edit_values按分析时间查出）。
输出: 数据字节里只有目标位置所占的位变成新值的码；并累计来源没有值的帧数、饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_from核对名字、类型、不能同写的键，编译成与规则、计算项相同的静态表达式（分析读取时据此记下它的值）；
    2. encode_from按目标的位版式定下单位怎样换、文字对应哪个码；
    3. FromEdit.apply_rows把各帧取到的值换成码：数当作目标位置的物理值，取最近的码（恰好半格取偶数），越界的按overflow处理；文字查目标的文字。
取值的口径: 一帧用这一刻（含这一刻的更新）名字的值，照常保持、受有效期约束；没有有效值的帧不改，单独计数。都按原文件的值计算，改写不会反过来影响它。
单位: 来源与目标都有已知单位时，按表达式自动换算用的同一张表（core.unit_registry）换成目标的单位，换不了的在检查配置时报错；有一边没有单位或单位未知时
    按原数写。apply为multiply时来源只是一个倍数，不换算。apply为add而目标是绝对温度（degC等）时，按表达式的规则只能加温差，或单位相同的数。写了values: raw时
    来源的数就是码，也不换算（CAN-TOOLS-04/B4）。
精度: 整数按整数算；浮点数按它的最短十进制写法化成分数（与value写数同一口径），全程用分数计算。分析里的浮点运算会带来极小的误差（例如4012×0.1得
    401.20000000000005），离整数码或半格不到百万分之一个码时按正好落在那里算，恰好半格的取舍与取整误差才不受它影响。
约束: 不读报文文件；不改不属于目标位置的任何一位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Change](chronaxis.results.frame_edit_apply.md#api-Change)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[SignalDType](chronaxis.core.types.md#api-SignalDType)、[Unit](chronaxis.core.unit_registry.md#api-Unit)、[WrittenValues](chronaxis.results.frame_edit_points.md#api-WrittenValues)、[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)

## 对象导航

|对象|用途|
|---|---|
|[`SignalValue`](#api-SignalValue)|一条改写的from：值取自分析里的哪个信号或派生量。|
|[`SignalValue.origin`](#api-SignalValue-origin)|时刻从哪里算起（与ValuePoints、Wave同名，供FrameEditSet共用）；按分析时间取值，这里只供报错写时刻。|
|[`SignalValue.dated`](#api-SignalValue-dated)|时刻是不是写成日期时间（与ValuePoints同名）；from不写时刻，总是False。|
|[`SignalValue.labels`](#api-SignalValue-labels)|值是文字时，可能给出的各段文字（取到的值是它们的序号）；值是数时为空元组。|
|[`SignalValue.words`](#api-SignalValue-words)|说明与报错里怎样称呼它。|
|[`SignalValue.moments`](#api-SignalValue-moments)|各帧离这次写出的日期行多久，报错时写它。|
|[`check_from_keys`](#api-check_from_keys)|核对写了from的一条改写没有写不能同写的键（先于别的核对，免得先报出不相干的原因）。|
|[`read_from`](#api-read_from)|核对from写的名字，编译成表达式。|
|[`_known`](#api-_known)|查单位表。|
|[`_factor`](#api-_factor)|一个单位的数怎样换成另一个单位的数：乘以第一项，再加上第二项。|
|[`_conversion`](#api-_conversion)|定下来源的数怎样换成目标的单位，并写出说明里两边的单位。|
|[`_settled`](#api-_settled)|收掉浮点运算的误差：离整数或半格极近的码按正好落在那里算。|
|[`_text_code`](#api-_text_code)|一段文字在目标位置里对应哪个码。|
|[`encode_from`](#api-encode_from)|把取自信号或派生量的值编到一种位版式上。|
|[`FromEdit`](#api-FromEdit)|一条取自信号或派生量的改写在一种位版式上的编码结果：写出时把各帧取到的值换成码、写进数据字节，不再查DBC。|
|[`FromEdit.__init__`](#api-FromEdit-__init__)|备好写出时要用的数。|
|[`FromEdit.text`](#api-FromEdit-text)|写一句值从哪里来、两边的单位与所占的位。|
|[`FromEdit.apply_rows`](#api-FromEdit-apply_rows)|给一组帧各写上取到的值（原位改block），累计计数。|
|[`FromEdit._numbers`](#api-FromEdit-_numbers)|把各帧取到的数换成码，越界的按overflow处理。|
|[`FromEdit._numbers.problem`](#api-FromEdit-_numbers-problem)|第row帧不能写时的说明。|
|[`FromEdit._texts`](#api-FromEdit-_texts)|把各帧取到的文字换成码。|
|[`FromStats`](#api-FromStats)|一条取自信号或派生量的改写在写出时的计数（EditStats之外的几项）。absent、invalid、beyond算在命中里；其余几项不参与求和。|
|[`FromStats.__init__`](#api-FromStats-__init__)|建立全为0的计数。|
|[`FromStats.record`](#api-FromStats-record)|写成记录里的字典（与EditStats的各项合在一起，供运行清单与摘要用）。|
|[`with_unit`](#api-with_unit)|目标用signal写、位置本身没有单位而signals里给它写了单位时，用那个单位。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from fractions import Fraction
from ..core.types import SignalDType
from ..core.unit_registry import Unit, conversion, resolve_unit
from ..planning.checks import PlanValidationError
from .frame_edit import _check_editable, _code_range, _shown_name
from .frame_edit_points import WrittenValues, _check_clamp, _Limits, _placement, _time_text, fit_codes, fit_floats, frame_moments, overflow_text, place_codes, read_options
```

</details>

<a id="api-SignalValue"></a>
## `SignalValue`

一条改写的from：值取自分析里的哪个信号或派生量。

不变量: expression的结果是数或枚举文字，不是真假值。

```python
class SignalValue
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|from在配置里的位置，例如'$.outputs.can_frames.edits[0].from'。|
|`name`|str|是|无|信号或派生量的名字。|
|`kind`|str|是|无|'signal'或'derived'。|
|`expression`|StaticExpression|是|无|编译好的表达式，正文就是name；分析读取时按它记下各时刻的值。|
|`overflow`|str|是|无|越界怎么办：'error'报错，'clamp'取最近的允许的码。|

源码：[`src/chronaxis/results/frame_edit_from.py:39`](../../../src/chronaxis/results/frame_edit_from.py#L39)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalValue-origin"></a>
### `SignalValue.origin`

时刻从哪里算起（与ValuePoints、Wave同名，供FrameEditSet共用）；按分析时间取值，这里只供报错写时刻。

```python
SignalValue.origin: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

'file'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_from.py:52`](../../../src/chronaxis/results/frame_edit_from.py#L52)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalValue-dated"></a>
### `SignalValue.dated`

时刻是不是写成日期时间（与ValuePoints同名）；from不写时刻，总是False。

```python
SignalValue.dated: bool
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

源码：[`src/chronaxis/results/frame_edit_from.py:57`](../../../src/chronaxis/results/frame_edit_from.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalValue-labels"></a>
### `SignalValue.labels`

值是文字时，可能给出的各段文字（取到的值是它们的序号）；值是数时为空元组。

```python
SignalValue.labels: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

str元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_from.py:62`](../../../src/chronaxis/results/frame_edit_from.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalValue-words"></a>
### `SignalValue.words`

说明与报错里怎样称呼它。

```python
SignalValue.words: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

例如'signal mode'、'derived item lowered'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_from.py:67`](../../../src/chronaxis/results/frame_edit_from.py#L67)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalValue-moments"></a>
### `SignalValue.moments`

各帧离这次写出的日期行多久，报错时写它。

```python
SignalValue.moments(analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；|
|`output_ns`|np.ndarray|是|无|位置或关键字。output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)|
|`origin_ns`|int|是|无|位置或关键字。秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray &#124; None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见frame_edit_points.ValuePoints.moments。|
|`begins`|np.ndarray &#124; None|是|无|位置或关键字。begins (np.ndarray &#124; None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None|

#### 返回说明

int64数组，与output_ns等长。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_from.py:71`](../../../src/chronaxis/results/frame_edit_from.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_from_keys"></a>
## `check_from_keys`

核对写了from的一条改写没有写不能同写的键（先于别的核对，免得先报出不相干的原因）。

```python
check_from_keys(item: dict, path: str, analysis: bool) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，写了from；path (str): 它在配置里的位置；analysis (bool): True为分析配置，False为转换配置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`analysis`|bool|是|无|位置或关键字。analysis (bool): True为分析配置，False为转换配置。|

### 返回说明

None。

### 异常说明

PlanValidationError为转换配置写了from（没有信号定义）、与别的取值来源同写，或写了只对时间表有意义的键。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_from.py:80`](../../../src/chronaxis/results/frame_edit_from.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_from"></a>
## `read_from`

核对from写的名字，编译成表达式。

```python
read_from(item: dict, path: str, context: 'EditContext', apply: str) -> SignalValue
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，写了from（不能同写的键已核对过）；path (str): 它在配置里的位置；context (EditContext): 计划内容；|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`context`|EditContext|是|无|位置或关键字。context (EditContext): 计划内容|
|`apply`|str|是|无|位置或关键字。'set'、'add'或'multiply'。|

### 返回说明

SignalValue。

### 异常说明

PlanValidationError为名字不是signals里的信号或derived里的派生量（规则、窗口另外指出）、与被导出的来源没有共同的时间基准、结果是真假值，或结果是文字却要相加、相乘；那个信号或派生量本身写错时只说依赖它，不另报名字不存在。

返回类型：[SignalValue](chronaxis.results.frame_edit_from.md#api-SignalValue)。

源码：[`src/chronaxis/results/frame_edit_from.py:99`](../../../src/chronaxis/results/frame_edit_from.py#L99)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_known"></a>
## `_known`

查单位表。

```python
_known(unit: 'str | None') -> 'Unit | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`unit`|str &#124; None|是|无|位置或关键字。单位文字。|

### 返回说明

Unit；没有单位、单位表里没有或写法不认识时为None。

### 异常说明

无。

返回类型：[Unit](chronaxis.core.unit_registry.md#api-Unit) &#124; None。

源码：[`src/chronaxis/results/frame_edit_from.py:129`](../../../src/chronaxis/results/frame_edit_from.py#L129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_factor"></a>
## `_factor`

一个单位的数怎样换成另一个单位的数：乘以第一项，再加上第二项。

```python
_factor(before: Unit, after: Unit, adding: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`before`|[Unit](chronaxis.core.unit_registry.md#api-Unit)|是|无|位置或关键字。来源的单位；after (Unit): 目标的单位；adding (bool): True为相加。|
|`after`|[Unit](chronaxis.core.unit_registry.md#api-Unit)|是|无|位置或关键字。after (Unit): 目标的单位|
|`adding`|bool|是|无|位置或关键字。adding (bool): True为相加。|

### 返回说明

(倍数Fraction, 偏移Fraction)。

### 异常说明

ValueError为不能换算，或两个绝对温度相加（单位相同时按原数加）。说明: 目标是绝对温度、来源是温差（delta_K等）时可以相加，倍数是两个单位刻度之比；与表达式里温度加温差的规则相同。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_from.py:137`](../../../src/chronaxis/results/frame_edit_from.py#L137)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_conversion"></a>
## `_conversion`

定下来源的数怎样换成目标的单位，并写出说明里两边的单位。

```python
_conversion(value: SignalValue, layout: 'SignalLayout', apply: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|[SignalValue](chronaxis.results.frame_edit_from.md#api-SignalValue)|是|无|位置或关键字。取值来源，值是数；layout (SignalLayout): 目标的位版式；apply (str): 'set'、'add'或'multiply'。|
|`layout`|SignalLayout|是|无|位置或关键字。layout (SignalLayout): 目标的位版式|
|`apply`|str|是|无|位置或关键字。apply (str): 'set'、'add'或'multiply'。|

### 返回说明

(倍数Fraction, 偏移Fraction, 说明里接在名字后面的单位，例如' (mV, converted to V)'；两边都没有单位时为'')。

### 异常说明

PlanValidationError为两边都有已知单位而不能换算。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_from.py:154`](../../../src/chronaxis/results/frame_edit_from.py#L154)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_settled"></a>
## `_settled`

收掉浮点运算的误差：离整数或半格极近的码按正好落在那里算。

```python
_settled(code: Fraction) -> Fraction
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`code`|Fraction|是|无|位置或关键字。没有取整的码。|

### 返回说明

Fraction。

### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_from.py:186`](../../../src/chronaxis/results/frame_edit_from.py#L186)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_text_code"></a>
## `_text_code`

一段文字在目标位置里对应哪个码。

```python
_text_code(layout: 'SignalLayout', text: str) -> 'int | str'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。目标的位版式；text (str): 来源给出的文字。|
|`text`|str|是|无|位置或关键字。text (str): 来源给出的文字。|

### 返回说明

原始码；没有对应的码时为说明原因的英文，写出时真遇到这段文字才报。

### 异常说明

无。

返回类型：int &#124; str。

源码：[`src/chronaxis/results/frame_edit_from.py:192`](../../../src/chronaxis/results/frame_edit_from.py#L192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_from"></a>
## `encode_from`

把取自信号或派生量的值编到一种位版式上。

```python
encode_from(layout: 'SignalLayout', value: SignalValue, where: str, message: 'str | None'=None, apply: str='set') -> 'FromEdit'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。目标的位版式；value (SignalValue): 取值来源；where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面；|
|`value`|[SignalValue](chronaxis.results.frame_edit_from.md#api-SignalValue)|是|无|位置或关键字。value (SignalValue): 取值来源|
|`where`|str|是|无|位置或关键字。where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面|
|`message`|str &#124; None|否|None|位置或关键字。目标信号所在的DBC报文名，只用于报错的说明；位段为None；apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。|
|`apply`|str|否|'set'|位置或关键字。apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。|

### 返回说明

FromEdit。

### 异常说明

PlanValidationError为目标是字节串（不是一个数）或多路选择信号、单位不能换算、来源给文字而目标没有文字或没有一段相同，或overflow为clamp时没有可写的码。

返回类型：[FromEdit](chronaxis.results.frame_edit_from.md#api-FromEdit)。

源码：[`src/chronaxis/results/frame_edit_from.py:207`](../../../src/chronaxis/results/frame_edit_from.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit"></a>
## `FromEdit`

一条取自信号或派生量的改写在一种位版式上的编码结果：写出时把各帧取到的值换成码、写进数据字节，不再查DBC。

与FrameEdit（定值）、PointsEdit（取值表）、WaveEdit（波形）并列：layout、needed_bytes、selectors、mask、text、source、apply_rows的含义相同。
构造后不变，计数记在调用方给的FromStats里。

```python
FromEdit(layout: 'SignalLayout', source: SignalValue, limits: _Limits, apply: str, converted: tuple, texts: 'tuple | None') -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'source', 'limits', 'parts', 'needed_bytes', 'mask', 'selectors', 'dtype', 'scale', 'shift', 'units', 'texts', 'change')|与原值相加、相乘的做法（frame_edit_apply.Change）；替换时为None。|

源码：[`src/chronaxis/results/frame_edit_from.py:238`](../../../src/chronaxis/results/frame_edit_from.py#L238)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-__init__"></a>
### `FromEdit.__init__`

备好写出时要用的数。

```python
FromEdit.__init__(layout: 'SignalLayout', source: SignalValue, limits: _Limits, apply: str, converted: tuple, texts: 'tuple | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。目标的位版式；source (SignalValue): 取值来源；limits (_Limits): 能写哪些码；|
|`source`|[SignalValue](chronaxis.results.frame_edit_from.md#api-SignalValue)|是|无|位置或关键字。source (SignalValue): 取值来源|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`apply`|str|是|无|位置或关键字。'set'替换，'add'、'multiply'与原值相加、相乘；converted (tuple): _conversion的结果；texts (tuple &#124; None): 各段文字的码。|
|`converted`|tuple|是|无|位置或关键字。converted (tuple): _conversion的结果|
|`texts`|tuple &#124; None|是|无|位置或关键字。texts (tuple &#124; None): 各段文字的码。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_from.py:259`](../../../src/chronaxis/results/frame_edit_from.py#L259)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-text"></a>
### `FromEdit.text`

写一句值从哪里来、两边的单位与所占的位。

```python
FromEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。False时不写位置（位段的位置已写在信号部分）。|

#### 返回说明

英文，例如'set from signal mode (no unit, taken as V), bytes 0-1, little_endian, unsigned'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_from.py:270`](../../../src/chronaxis/results/frame_edit_from.py#L270)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-apply_rows"></a>
### `FromEdit.apply_rows`

给一组帧各写上取到的值（原位改block），累计计数。

```python
FromEdit.apply_rows(block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'FromStats', found: tuple) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；只改要写的帧上目标所占的位。|
|`rows`|np.ndarray|是|无|位置或关键字。要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。|
|`moments`|np.ndarray|是|无|位置或关键字。各帧离日期行多久，int64纳秒，形状(N,)，只在报错时写。|
|`number`|int|是|无|位置或关键字。第几条改写（从1起），报错时用。|
|`stats`|[FromStats](chronaxis.results.frame_edit_from.md#api-FromStats)|是|无|位置或关键字。这一条改写的计数。|
|`found`|tuple|是|无|位置或关键字。rows里各帧取到的值：(有没有有效值，bool; 值，float64、int64、uint64或文字的序号)，与rows里的帧等长。|

#### 返回说明

写了值的帧，bool，形状(N,)；来源没有值的帧、相加相乘时原值无效或超出范围的帧不在里面。

#### 异常说明

ValueError为overflow是error而有帧的码不能写，或取到的文字在目标里没有对应的码（写出第几条、哪个时刻、取到的值）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_from.py:280`](../../../src/chronaxis/results/frame_edit_from.py#L280)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-_numbers"></a>
### `FromEdit._numbers`

把各帧取到的数换成码，越界的按overflow处理。

```python
FromEdit._numbers(values: np.ndarray, original: 'np.ndarray | None', shown: np.ndarray, number: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。各帧取到的数（来源的单位），至少一个；original (np.ndarray &#124; None): 相加、相乘时各帧的原码，替换时为None；|
|`original`|np.ndarray &#124; None|是|无|位置或关键字。original (np.ndarray &#124; None): 相加、相乘时各帧的原码，替换时为None|
|`shown`|np.ndarray|是|无|位置或关键字。各帧的时刻，int64纳秒，报错时写它；number (int): 第几条改写（从1起）。|
|`number`|int|是|无|位置或关键字。number (int): 第几条改写（从1起）。|

#### 返回说明

(码，dtype类型; 是不是被饱和过，bool; 没饱和的帧里最大的取整误差（码）)；前两项与values等长。

#### 异常说明

ValueError见apply_rows。做法: 来源常常在好几帧上保持同一个值，同一批里相同的值只换算一次，用分数精确计算。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_from.py:312`](../../../src/chronaxis/results/frame_edit_from.py#L312)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-_numbers-problem"></a>
### `FromEdit._numbers.problem`

第row帧不能写时的说明。

```python
FromEdit._numbers.problem(row: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|int|是|无|位置或关键字。第几帧。|

#### 返回说明

英文。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_from.py:333`](../../../src/chronaxis/results/frame_edit_from.py#L333)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromEdit-_texts"></a>
### `FromEdit._texts`

把各帧取到的文字换成码。

```python
FromEdit._texts(values: np.ndarray, shown: np.ndarray, number: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。各帧取到的文字在source.labels里的序号；shown (np.ndarray): 各帧的时刻，int64纳秒；number (int): 第几条改写（从1起）。|
|`shown`|np.ndarray|是|无|位置或关键字。shown (np.ndarray): 各帧的时刻，int64纳秒|
|`number`|int|是|无|位置或关键字。number (int): 第几条改写（从1起）。|

#### 返回说明

码，dtype类型，与values等长。

#### 异常说明

ValueError为有帧的文字没有对应的码（报时刻最早的一帧）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_from.py:346`](../../../src/chronaxis/results/frame_edit_from.py#L346)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromStats"></a>
## `FromStats`

一条取自信号或派生量的改写在写出时的计数（EditStats之外的几项）。absent、invalid、beyond算在命中里；其余几项不参与求和。

```python
FromStats(edit: FromEdit) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('absent', 'invalid', 'beyond', 'clamped', 'values')|写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。|

源码：[`src/chronaxis/results/frame_edit_from.py:363`](../../../src/chronaxis/results/frame_edit_from.py#L363)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromStats-__init__"></a>
### `FromStats.__init__`

建立全为0的计数。

```python
FromStats.__init__(edit: FromEdit) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`edit`|[FromEdit](chronaxis.results.frame_edit_from.md#api-FromEdit)|是|无|位置或关键字。这一条改写的编码（几种帧的作用方式相同，给其中一份）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_from.py:372`](../../../src/chronaxis/results/frame_edit_from.py#L372)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FromStats-record"></a>
### `FromStats.record`

写成记录里的字典（与EditStats的各项合在一起，供运行清单与摘要用）。

```python
FromStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict：no_source_value、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding、written见frame_edit_points.WrittenValues.record，写文字时max_rounding为None。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_from.py:378`](../../../src/chronaxis/results/frame_edit_from.py#L378)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-with_unit"></a>
## `with_unit`

目标用signal写、位置本身没有单位而signals里给它写了单位时，用那个单位。

```python
with_unit(field: 'SignalField', definition: 'SignalDefinition | None') -> 'SignalField'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|SignalField|是|无|位置或关键字。目标位置；definition (SignalDefinition &#124; None): signal指的信号定义，写field时为None。|
|`definition`|SignalDefinition &#124; None|是|无|位置或关键字。definition (SignalDefinition &#124; None): signal指的信号定义，写field时为None。|

### 返回说明

单位补好的SignalField；不需要补时就是原来的field。

### 异常说明

无。

返回类型：SignalField。

源码：[`src/chronaxis/results/frame_edit_from.py:388`](../../../src/chronaxis/results/frame_edit_from.py#L388)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-342"></a>
### 第342行匿名函数

```python
lambda row: exact[at[row]]
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
