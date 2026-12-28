# `chronaxis.results.frame_edit_apply`

改写报文的相加、相乘（CAN-TOOLS-04/C2，BL-23）：读出帧里原来的值，与取到的值相加或相乘，换成原始码写回去。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第32小节，决定见Docs/Decisions/CAN-TOOLS-04.md第69项。

要解决的问题: 只想把一个量抬高一点、按比例缩小、叠加一段波动时，不必先导出原值再逐点算好写回来。
输入: 一条改写的apply（set、add、multiply）与取到的值——定值（value）、取值表（points、table）或波形（wave），以及各帧的数据字节。
输出: 数据字节里只有这个信号所占的位变成新值的码；并累计原值无效的帧数、饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_apply核对apply的写法；check_numbers核对取到的值是数（文字、字节串只能替换）；
    2. 写出时，Change.read读出各帧这个位置当前的码（前面的改写已经改过的就是改过以后的），原值无效的帧不改；
    3. Change.codes把原码与取到的值合成新的码，取最近的整数（恰好半格取偶数），越界的按overflow处理，再由调用方放回数据字节。
算式: 记原码为c，系数为f，偏移为o，取到的物理值为v。相加的新码＝c＋v÷f；相乘的新码＝c×v＋(o÷f)×(v－1)。两式与“先换成物理值、加或乘、
    再换回码”相同，只是v为0（相加）或1（相乘）时一眼看得出码不变。
精度: 整数信号上全程按分数计算（v写成分子、分母；sine、exp、noise的v是双精度浮点数，照它的二进制值化成分数，恰好相等），所以来源精确时结果与
    逐帧用分数计算的相同。IEEE浮点信号按双精度浮点计算，再取最近的单精度或双精度数。
原值无效: 原码是DBC取值表标为无效的码，或浮点信号里不是有限的数（NaN、无穷大）时，没有可以相加相乘的值，这一帧不改。
原值超出范围（决定第70项）: 原码不是无效码、但在DBC的最小、最大值以外时，多半是DBC没登记的初始值或无效标记，加减乘没有意义，也不改，另计。
    没写范围的DBC信号与按位定位的位置没有这种帧。
约束: 不读报文文件；不改不属于目标信号的任何一位；越界只有写出时才知道，不在检查配置时报。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[WrittenValues](chronaxis.results.frame_edit_points.md#api-WrittenValues)、[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)

## 对象导航

|对象|用途|
|---|---|
|[`read_apply`](#api-read_apply)|核对一条改写的apply。|
|[`check_numbers`](#api-check_numbers)|相加、相乘时核对取到的值是数：取值表文字与字节串只能替换。|
|[`read_codes`](#api-read_codes)|按位读出各帧里这个信号当前的码，与frame_edit_points.place_codes相反。|
|[`float_fractions`](#api-float_fractions)|把双精度浮点数照它的二进制值化成分数，恰好相等。|
|[`Change`](#api-Change)|一条相加或相乘的改写在一种位版式上的做法：读原码、与取到的值合成新码。构造后不变。|
|[`Change.__init__`](#api-Change-__init__)|备好换算用的数。|
|[`Change.lead`](#api-Change-lead)|把取值来源的说明改成相加、相乘的说法。|
|[`Change.read`](#api-Change-read)|读出各帧当前的码，指出哪些帧可以改，并累计原值无效与原值超出范围的帧数。|
|[`Change.codes`](#api-Change-codes)|把原码与取到的物理值合成新的码，越界的按overflow处理。|
|[`Change.codes.problem`](#api-Change-codes-problem)|第row帧不能写时的说明。|
|[`Change._fractions`](#api-Change-_fractions)|按模块说明里的算式算出没有取整的新码，写成分数。|
|[`Change._floats`](#api-Change-_floats)|IEEE浮点信号：按双精度浮点算出新的原始数，取最近的单精度或双精度数。|
|[`ValueEdit`](#api-ValueEdit)|一条定值相加、相乘的改写（value加apply: add或multiply）在一种位版式上的编码结果。|
|[`ValueEdit.__init__`](#api-ValueEdit-__init__)|备好写出时要用的数。|
|[`ValueEdit.source`](#api-ValueEdit-source)|给出时刻的对象（定值只在报错时写时刻），与PointsEdit.source同名。|
|[`ValueEdit.moments`](#api-ValueEdit-moments)|各帧离这次写出的日期行多久，报错时写它。|
|[`ValueEdit.text`](#api-ValueEdit-text)|写一句加多少或乘多少与所占的位。|
|[`ValueEdit.apply_rows`](#api-ValueEdit-apply_rows)|给一组帧的原值加上或乘上定值，写进它们的数据字节（原位改block），累计计数。|
|[`encode_value`](#api-encode_value)|把定值相加、相乘编到一种位版式上。结果不要求恰好落在一个码上，也不在这里查范围（要看原值，写出时才知道）。|
|[`ChangeStats`](#api-ChangeStats)|一条定值相加、相乘的改写在写出时的计数（EditStats之外的几项）。invalid、beyond算在命中里；其余几项不参与求和。|
|[`ChangeStats.__init__`](#api-ChangeStats-__init__)|建立全为0的计数。|
|[`ChangeStats.record`](#api-ChangeStats-record)|写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from fractions import Fraction
from math import copysign, isfinite
from ..planning.checks import PlanValidationError
from .frame_edit import _check_editable, _shown_name
from .frame_edit_points import _FLOATS, _INT64, _Limits, _check_clamp, _is_number, _largest, _nearest_whole, _physical, _placement, _plain, _short, _within, WrittenValues, fit_codes, fit_floats, frame_moments, overflow_text, place_codes
```

</details>

<a id="api-read_apply"></a>
## `read_apply`

核对一条改写的apply。

```python
read_apply(item: dict, path: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写（键已核对过）；path (str): 它在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置。|

### 返回说明

'set'、'add'或'multiply'，没写时为'set'。

### 异常说明

PlanValidationError为不认识的值，或raw（原始码）写了add、multiply。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_apply.py:37`](../../../src/chronaxis/results/frame_edit_apply.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_numbers"></a>
## `check_numbers`

相加、相乘时核对取到的值是数：取值表文字与字节串只能替换。

```python
check_numbers(apply: str, layout: 'SignalLayout', value: object, points: 'ValuePoints | None', path: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`apply`|str|是|无|位置或关键字。'set'、'add'或'multiply'；layout (SignalLayout): 位版式；value (object): 配置里value的值，没写时为None；|
|`layout`|SignalLayout|是|无|位置或关键字。layout (SignalLayout): 位版式|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值，没写时为None|
|`points`|ValuePoints &#124; None|是|无|位置或关键字。取值表，没写时为None；path (str): 这一条改写在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 这一条改写在配置里的位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为add、multiply时值是文字，或位置是一串字节（报在apply，说明里写出是哪一个值）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_apply.py:55`](../../../src/chronaxis/results/frame_edit_apply.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_codes"></a>
## `read_codes`

按位读出各帧里这个信号当前的码，与frame_edit_points.place_codes相反。

```python
read_codes(layout: 'SignalLayout', parts: tuple, block: np.ndarray, places: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；parts (tuple): frame_edit_points._parts的结果；block (np.ndarray): 数据字节(N, 64)，uint8；|
|`parts`|tuple|是|无|位置或关键字。parts (tuple): frame_edit_points._parts的结果|
|`block`|np.ndarray|是|无|位置或关键字。block (np.ndarray): 数据字节(N, 64)，uint8|
|`places`|np.ndarray|是|无|位置或关键字。要读的行号，这些帧都放得下这个信号。|

### 返回说明

与places等长：int64；无符号64位信号为Python整数；浮点信号为float64。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_apply.py:74`](../../../src/chronaxis/results/frame_edit_apply.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-float_fractions"></a>
## `float_fractions`

把双精度浮点数照它的二进制值化成分数，恰好相等。

```python
float_fractions(values: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。float64数组，都是有限的数。|

### 返回说明

(分子，Python整数，与values等长; 公分母，正的int)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_apply.py:94`](../../../src/chronaxis/results/frame_edit_apply.py#L94)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change"></a>
## `Change`

一条相加或相乘的改写在一种位版式上的做法：读原码、与取到的值合成新码。构造后不变。

```python
Change(layout: 'SignalLayout', limits: _Limits, parts: tuple, apply: str, overflow: str) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'limits', 'parts', 'apply', 'overflow', 'step', 'shift', 'dtype')|码的数组类型：int64；无符号64位信号为Python整数；浮点信号为float64。|

源码：[`src/chronaxis/results/frame_edit_apply.py:106`](../../../src/chronaxis/results/frame_edit_apply.py#L106)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-__init__"></a>
### `Change.__init__`

备好换算用的数。

```python
Change.__init__(layout: 'SignalLayout', limits: _Limits, parts: tuple, apply: str, overflow: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；limits (_Limits): 能写哪些码；parts (tuple): 信号占的各个字节；apply (str): 'add'或'multiply'；|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`parts`|tuple|是|无|位置或关键字。parts (tuple): 信号占的各个字节|
|`apply`|str|是|无|位置或关键字。apply (str): 'add'或'multiply'|
|`overflow`|str|是|无|位置或关键字。'error'或'clamp'。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_apply.py:118`](../../../src/chronaxis/results/frame_edit_apply.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-lead"></a>
### `Change.lead`

把取值来源的说明改成相加、相乘的说法。

```python
Change.lead(text: str) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。替换时的说明，以'set from '开头。|

#### 返回说明

例如'add to the value in the frame, from 2 points (0 s to 2 s, ...)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_apply.py:126`](../../../src/chronaxis/results/frame_edit_apply.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-read"></a>
### `Change.read`

读出各帧当前的码，指出哪些帧可以改，并累计原值无效与原值超出范围的帧数。

```python
Change.read(block: np.ndarray, places: np.ndarray, stats: 'PointsStats | WaveStats | ChangeStats') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；places (np.ndarray): 行号；stats (PointsStats &#124; WaveStats &#124; ChangeStats): 这一条改写的计数， invalid、beyond加在它上面。|
|`places`|np.ndarray|是|无|位置或关键字。places (np.ndarray): 行号|
|`stats`|PointsStats &#124; WaveStats &#124; [ChangeStats](chronaxis.results.frame_edit_apply.md#api-ChangeStats)|是|无|位置或关键字。stats (PointsStats &#124; WaveStats &#124; ChangeStats): 这一条改写的计数，     invalid、beyond加在它上面。|

#### 返回说明

(码，见read_codes; 原值是不是能写的值，bool)，都与places等长。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_apply.py:131`](../../../src/chronaxis/results/frame_edit_apply.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-codes"></a>
### `Change.codes`

把原码与取到的物理值合成新的码，越界的按overflow处理。

```python
Change.codes(original: np.ndarray, numerators: np.ndarray, denominators: 'np.ndarray | int', shown: np.ndarray, dated: bool, origin: str, number: int, key: str) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`original`|np.ndarray|是|无|位置或关键字。各帧的原码（read的结果，都是能写的码），至少一个。|
|`numerators`|np.ndarray|是|无|位置或关键字。各帧取到的物理值的分子，int64或Python整数，与original等长。|
|`denominators`|np.ndarray &#124; int|是|无|位置或关键字。分母，正整数，一个数或与original等长。|
|`shown`|np.ndarray|是|无|位置或关键字。各帧的时刻，int64纳秒，报错时写它；dated (bool): 时刻是不是日期时间；origin (str): 时刻从哪里算起；|
|`dated`|bool|是|无|位置或关键字。dated (bool): 时刻是不是日期时间|
|`origin`|str|是|无|位置或关键字。origin (str): 时刻从哪里算起|
|`number`|int|是|无|位置或关键字。第几条改写（从1起）；key (str): 越界时该改配置里的哪一项，例如'points'。|
|`key`|str|是|无|位置或关键字。key (str): 越界时该改配置里的哪一项，例如'points'。|

#### 返回说明

(码，dtype类型; 是不是被饱和过，bool; 没饱和的帧里最大的取整误差（码）)；前两项与original等长。

#### 异常说明

ValueError为overflow是error而有帧的新码不能写（写出第几条、哪个时刻、原值、取到的值、算出的值与允许的范围）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_apply.py:147`](../../../src/chronaxis/results/frame_edit_apply.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-codes-problem"></a>
### `Change.codes.problem`

第row帧不能写时的说明。

```python
Change.codes.problem(row: int, exact: Fraction) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|int|是|无|位置或关键字。第几帧；exact (Fraction): 算出的码（没有取整）。|
|`exact`|Fraction|是|无|位置或关键字。exact (Fraction): 算出的码（没有取整）。|

#### 返回说明

英文。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_apply.py:162`](../../../src/chronaxis/results/frame_edit_apply.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-_fractions"></a>
### `Change._fractions`

按模块说明里的算式算出没有取整的新码，写成分数。

```python
Change._fractions(original: np.ndarray, numerators: np.ndarray, denominators: 'np.ndarray | int') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`original`|np.ndarray|是|无|位置或关键字。各帧的原码，至少一个；numerators (np.ndarray): 各帧取到的物理值的分子，int64或Python整数，与original等长；|
|`numerators`|np.ndarray|是|无|位置或关键字。numerators (np.ndarray): 各帧取到的物理值的分子，int64或Python整数，与original等长|
|`denominators`|np.ndarray &#124; int|是|无|位置或关键字。分母，正整数，一个数或与original等长；三项的细则见codes。|

#### 返回说明

(分子，与original等长; 分母，正整数，一个数或与original等长)；各步放得进时为int64，否则为Python整数。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_apply.py:177`](../../../src/chronaxis/results/frame_edit_apply.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Change-_floats"></a>
### `Change._floats`

IEEE浮点信号：按双精度浮点算出新的原始数，取最近的单精度或双精度数。

```python
Change._floats(original: np.ndarray, values: np.ndarray, shown: np.ndarray, problem: 'Callable[[int, Fraction], str]') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`original`|np.ndarray|是|无|位置或关键字。原来的原始数，float64；values (np.ndarray): 取到的物理值，float64；shown (np.ndarray): 各帧的时刻，int64纳秒；|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 取到的物理值，float64|
|`shown`|np.ndarray|是|无|位置或关键字。shown (np.ndarray): 各帧的时刻，int64纳秒|
|`problem`|Callable[[int, Fraction], str]|是|无|位置或关键字。第几帧不能写时的说明。|

#### 返回说明

见codes，取整误差总是0.0。

#### 异常说明

ValueError见codes。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_apply.py:198`](../../../src/chronaxis/results/frame_edit_apply.py#L198)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit"></a>
## `ValueEdit`

一条定值相加、相乘的改写（value加apply: add或multiply）在一种位版式上的编码结果。

与PointsEdit、WaveEdit并列：layout、needed_bytes、selectors、mask、text、source、apply_rows的含义相同。构造后不变，计数记在调用方给的ChangeStats里。

```python
ValueEdit(layout: 'SignalLayout', value: Fraction, limits: _Limits, apply: str, overflow: str) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'value', 'change', 'parts', 'needed_bytes', 'mask', 'selectors')|多路复用各层，与FrameEdit.selectors相同。|
|`origin`|类属性|类成员，不作为构造参数填写|'file'|定值与时刻无关，只在报错时写离日期行多久。|

源码：[`src/chronaxis/results/frame_edit_apply.py:214`](../../../src/chronaxis/results/frame_edit_apply.py#L214)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit-__init__"></a>
### `ValueEdit.__init__`

备好写出时要用的数。

```python
ValueEdit.__init__(layout: 'SignalLayout', value: Fraction, limits: _Limits, apply: str, overflow: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；value (Fraction): 物理值；limits (_Limits): 能写哪些码；apply (str): 'add'或'multiply'；|
|`value`|Fraction|是|无|位置或关键字。value (Fraction): 物理值|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`apply`|str|是|无|位置或关键字。apply (str): 'add'或'multiply'|
|`overflow`|str|是|无|位置或关键字。'error'或'clamp'。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_apply.py:230`](../../../src/chronaxis/results/frame_edit_apply.py#L230)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit-source"></a>
### `ValueEdit.source`

给出时刻的对象（定值只在报错时写时刻），与PointsEdit.source同名。

```python
ValueEdit.source: 'ValueEdit'
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[ValueEdit](chronaxis.results.frame_edit_apply.md#api-ValueEdit)。

源码：[`src/chronaxis/results/frame_edit_apply.py:238`](../../../src/chronaxis/results/frame_edit_apply.py#L238)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit-moments"></a>
### `ValueEdit.moments`

各帧离这次写出的日期行多久，报错时写它。

```python
ValueEdit.moments(analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray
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

源码：[`src/chronaxis/results/frame_edit_apply.py:242`](../../../src/chronaxis/results/frame_edit_apply.py#L242)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit-text"></a>
### `ValueEdit.text`

写一句加多少或乘多少与所占的位。

```python
ValueEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。False时不写位置（位段的位置已写在信号部分）。|

#### 返回说明

英文，例如'add 5 V to the value in the frame, bytes 0-1, little_endian, unsigned'、'multiply the value in the frame by 1.1'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_apply.py:250`](../../../src/chronaxis/results/frame_edit_apply.py#L250)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueEdit-apply_rows"></a>
### `ValueEdit.apply_rows`

给一组帧的原值加上或乘上定值，写进它们的数据字节（原位改block），累计计数。

```python
ValueEdit.apply_rows(block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'ChangeStats') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；rows (np.ndarray): 要改的帧，bool，形状(N,)；moments (np.ndarray): 各帧的时刻，int64纳秒；|
|`rows`|np.ndarray|是|无|位置或关键字。rows (np.ndarray): 要改的帧，bool，形状(N,)|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各帧的时刻，int64纳秒|
|`number`|int|是|无|位置或关键字。第几条改写（从1起），报错时用；stats (ChangeStats): 这一条改写的计数。|
|`stats`|[ChangeStats](chronaxis.results.frame_edit_apply.md#api-ChangeStats)|是|无|位置或关键字。stats (ChangeStats): 这一条改写的计数。|

#### 返回说明

写了值的帧，bool，形状(N,)；原值无效、超出范围的帧不在里面。

#### 异常说明

ValueError见Change.codes。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_apply.py:257`](../../../src/chronaxis/results/frame_edit_apply.py#L257)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_value"></a>
## `encode_value`

把定值相加、相乘编到一种位版式上。结果不要求恰好落在一个码上，也不在这里查范围（要看原值，写出时才知道）。

```python
encode_value(layout: 'SignalLayout', value: object, apply: str, overflow: str, where: str, message: 'str | None'=None) -> ValueEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。信号的位版式（不是字节串，见check_numbers）；value (object): 配置里value的值；apply (str): 'add'或'multiply'；|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值|
|`apply`|str|是|无|位置或关键字。apply (str): 'add'或'multiply'|
|`overflow`|str|是|无|位置或关键字。'error'或'clamp'；where (str): 这一条改写在配置里的位置；message (str &#124; None): 信号所在的DBC报文名，只用于报错的说明。|
|`where`|str|是|无|位置或关键字。where (str): 这一条改写在配置里的位置|
|`message`|str &#124; None|否|None|位置或关键字。message (str &#124; None): 信号所在的DBC报文名，只用于报错的说明。|

### 返回说明

ValueEdit。

### 异常说明

PlanValidationError为value不是有限的数或太大、是多路选择信号，或overflow为clamp时没有可写的码。

返回类型：[ValueEdit](chronaxis.results.frame_edit_apply.md#api-ValueEdit)。

源码：[`src/chronaxis/results/frame_edit_apply.py:278`](../../../src/chronaxis/results/frame_edit_apply.py#L278)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChangeStats"></a>
## `ChangeStats`

一条定值相加、相乘的改写在写出时的计数（EditStats之外的几项）。invalid、beyond算在命中里；其余几项不参与求和。

```python
ChangeStats() -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('invalid', 'beyond', 'clamped', 'values')|写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。|

源码：[`src/chronaxis/results/frame_edit_apply.py:297`](../../../src/chronaxis/results/frame_edit_apply.py#L297)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChangeStats-__init__"></a>
### `ChangeStats.__init__`

建立全为0的计数。

```python
ChangeStats.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_apply.py:305`](../../../src/chronaxis/results/frame_edit_apply.py#L305)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ChangeStats-record"></a>
### `ChangeStats.record`

写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

```python
ChangeStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict：original_invalid、original_out_of_range、clamped为帧数；max_rounding、written见frame_edit_points.WrittenValues.record。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_apply.py:310`](../../../src/chronaxis/results/frame_edit_apply.py#L310)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-160"></a>
### 第160行匿名函数

```python
lambda row: Fraction(int(numerators[row]), int(denominators if type(denominators) is int else denominators[row]))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-171"></a>
### 第171行匿名函数

```python
lambda row: Fraction(int(above[row]), int(below if type(below) is int else below[row]))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-173"></a>
### 第173行匿名函数

```python
lambda row: problem(row, exact(row))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-209"></a>
### 第209行匿名函数

```python
lambda row: problem(row, exact[row])
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
