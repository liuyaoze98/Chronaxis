# `chronaxis.results.frame_edit_wave`

改写报文的内置波形（CAN-TOOLS-04/C1，BL-23）：读配置里的wave，按每一帧的时刻算出值，换成原始码写进数据字节。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第29小节，决定见Docs/Decisions/CAN-TOOLS-04.md第67项。

要解决的问题: 正弦、方波、锯齿、指数趋近、随机噪声这些常用的变化，不必先算成一张取值表再写进配置。
输入: 一条改写的wave（type与这种波形的参数）及origin、overflow，信号的位版式（planning.frame_signals.SignalLayout），以及各帧的写出时刻。
输出: 数据字节里只有这个信号所占的位变成当时的码；并累计饱和的帧数、最大取整误差、写入值的范围。
处理步骤:
    1. read_wave核对写法，得到Wave（参数按十进制写法存成分数，时长存成整数纳秒），不看DBC；
    2. encode_wave对每种帧的位版式各编一份WaveEdit，备好能写哪些码、信号占哪些位；
    3. WaveEdit.apply_rows在写出时整批算出各帧的值，取最近的原始码（恰好半格取偶数），按overflow处理越界，按位写进数据字节。
时刻的口径: t是这一帧的写出时刻减起点（origin为activity时是分析时间减活动或片段的开始）。origin为file（省略）时起点是这次写出的日期行（来源没有日期时为0），为range时是这条改写里它所在的
    时间段的开始；与取值表相同（frame_edit_points.frame_moments）。
五种波形（phase的单位是度；x是(t÷period＋phase÷360)的小数部分）:
    sine：offset＋amplitude×sin(2π×t÷period＋phase×π÷180)。
    pulse：x小于duty时取high，否则取low。
    saw：x小于rise时取low＋(high－low)×x÷rise，否则取high－(high－low)×(x－rise)÷(1－rise)。
    exp：to＋(from－to)×e^(－t÷tau)；t小于0的帧不改。
    noise：每一帧取一个随机数，均匀（min、max）或正态（mean、sigma）。
精度: pulse、saw只有加减乘除，全程用整数计算（_Cycle），与逐帧用分数计算的结果逐帧相同。sine、exp、noise按双精度浮点计算，不同数学库的
    结果可能差到最后一位。
随机数: 来自numpy的PCG64(seed)位流（random_raw，各版本的numpy都给出同样的数），换算由这里自己做，不用numpy的分布函数。这条改写命中、
    位置也核对通过的帧按写出的先后各取一个（均匀）或两个（正态）64位数，次序由调用方（frame_edit.FrameEditSet）按写出先后排好再给进来，
    所以一次读多少帧、逐帧还是整批，结果都相同。
相加相乘（CAN-TOOLS-04/C2）: 写了apply: add或multiply时，算出的物理值不直接换成码，交给results.frame_edit_apply的Change与帧里的原值合成。
约束: 只用于取值是数的位置；不读报文文件；不改不属于目标信号的任何一位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Change](chronaxis.results.frame_edit_apply.md#api-Change)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[WrittenValues](chronaxis.results.frame_edit_points.md#api-WrittenValues)、[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)

## 对象导航

|对象|用途|
|---|---|
|[`Wave`](#api-Wave)|一条改写的波形，检查过写法，还没有换成原始码。|
|[`Wave.dated`](#api-Wave-dated)|时刻是不是写成日期时间；波形没有写时刻，总是False（与ValuePoints同名，供FrameEditSet共用）。|
|[`Wave.draws`](#api-Wave-draws)|每一帧用几个随机数。|
|[`Wave.moments`](#api-Wave-moments)|把各帧的时间换成t（纳秒）。|
|[`Wave.text`](#api-Wave-text)|写一句波形的类型与参数（摘要与转换记录用），省略的参数也写出来。|
|[`read_wave`](#api-read_wave)|核对一条改写里的wave与它的origin、overflow（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。|
|[`_noise`](#api-_noise)|noise写了哪一组|
|[`_parameter`](#api-_parameter)|核对一个参数，换成精确的数。|
|[`encode_wave`](#api-encode_wave)|把波形编到一种位版式上。|
|[`_Cycle`](#api-_Cycle)|方波与锯齿：一个周期分成两段，每段里码是走过的路程的一次式，全程用整数精确计算。|
|[`_Cycle.__init__`](#api-_Cycle-__init__)|由参数备好各个整数。|
|[`_Cycle.steps`](#api-_Cycle-steps)|各时刻在一个周期里走过几份。|
|[`_Cycle.codes`](#api-_Cycle-codes)|整批算出各帧取整后的码。|
|[`_Cycle.fractions`](#api-_Cycle-fractions)|整批算出各帧没有取整的码，写成分数。|
|[`_Cycle.exact`](#api-_Cycle-exact)|某一时刻没有取整的码。|
|[`_whole_line`](#api-_whole_line)|把一次式的两个分数通分。|
|[`wave_values`](#api-wave_values)|按双精度浮点算出sine、exp、noise各帧的物理值，照方案第29小节的式子从左到右算。|
|[`WaveEdit`](#api-WaveEdit)|一条按波形取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批算值、写进数据字节，不再查DBC。|
|[`WaveEdit.__init__`](#api-WaveEdit-__init__)|备好写出时要用的数。|
|[`WaveEdit.text`](#api-WaveEdit-text)|写一句波形与所占的位。|
|[`WaveEdit.apply_rows`](#api-WaveEdit-apply_rows)|给一组帧各算一个值，写进它们的数据字节（原位改block），累计计数。|
|[`WaveEdit._codes`](#api-WaveEdit-_codes)|算出各帧写入的码，越界的按overflow处理。|
|[`WaveStats`](#api-WaveStats)|一条按波形取值的改写在写出时的计数（EditStats之外的几项）。before、invalid、beyond算在命中里；其余几项不参与求和。|
|[`WaveStats.__init__`](#api-WaveStats-__init__)|建立全为0的计数。|
|[`WaveStats.record`](#api-WaveStats-record)|写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil, lcm, pi
from ..planning.checks import PlanValidationError, object_at
from .frame_edit import _check_editable, _shown_name
from .frame_edit_points import _BEGIN_WORDS, _INT64, _Limits, _check_clamp, _is_number, _length, _nearest_whole, _placement, _plain, _time_text, WrittenValues, fit_codes, fit_floats, frame_moments, overflow_text, place_codes, read_options
```

</details>

<a id="api-Wave"></a>
## `Wave`

一条改写的波形，检查过写法，还没有换成原始码。

不变量: numbers含这种波形的全部参数（省略的已补上），时长为纳秒，seed为整数（省略时是这条改写的序号），其余为分数，都恰好等于写的十进制数。

```python
class Wave
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|wave在配置里的位置，例如'$.outputs.can_frames.edits[0].wave'。|
|`kind`|str|是|无|'sine'、'pulse'、'saw'、'exp'或'noise'。|
|`numbers`|tuple|是|无|((参数名, 值), ...)，按KINDS里的先后。|
|`overflow`|str|是|无|越界怎么办：'error'报错，'clamp'取最近的允许的码。|
|`origin`|str|否|'file'|t从哪里算起：'file'这次写出的日期行，'range'这条改写的每个时间段的开始，'activity'每次活动或片段的开始。|

源码：[`src/chronaxis/results/frame_edit_wave.py:55`](../../../src/chronaxis/results/frame_edit_wave.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Wave-dated"></a>
### `Wave.dated`

时刻是不是写成日期时间；波形没有写时刻，总是False（与ValuePoints同名，供FrameEditSet共用）。

```python
Wave.dated: bool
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

源码：[`src/chronaxis/results/frame_edit_wave.py:68`](../../../src/chronaxis/results/frame_edit_wave.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Wave-draws"></a>
### `Wave.draws`

每一帧用几个随机数。

```python
Wave.draws: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

noise的均匀分布为1、正态分布为2，其余波形为0。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_wave.py:73`](../../../src/chronaxis/results/frame_edit_wave.py#L73)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Wave-moments"></a>
### `Wave.moments`

把各帧的时间换成t（纳秒）。

```python
Wave.moments(analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray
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

源码：[`src/chronaxis/results/frame_edit_wave.py:77`](../../../src/chronaxis/results/frame_edit_wave.py#L77)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Wave-text"></a>
### `Wave.text`

写一句波形的类型与参数（摘要与转换记录用），省略的参数也写出来。

```python
Wave.text(unit: 'str | None') -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`unit`|str &#124; None|是|无|位置或关键字。信号的单位；没有时为None。|

#### 返回说明

英文，例如'set from wave sine (amplitude 10 km/h, period 2 s, offset 20 km/h, phase 0 deg)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_wave.py:85`](../../../src/chronaxis/results/frame_edit_wave.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_wave"></a>
## `read_wave`

核对一条改写里的wave与它的origin、overflow（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。

```python
read_wave(item: dict, path: str, number: int=1) -> Wave
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，含wave；path (str): 它在配置里的位置，例如'$.outputs.can_frames.edits[0]'；|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置，例如'$.outputs.can_frames.edits[0]'|
|`number`|int|否|1|位置或关键字。这条改写在摘要里的序号（从1起，取值文件展开的各条也算在内）；噪声省略seed时用它当种子，几条省略seed的噪声因此互不相关。|

### 返回说明

Wave。

### 异常说明

PlanValidationError为wave不是对象、没写type或type不认识、缺参数、有这种波形不认识的参数、参数不是数或不在允许的范围里（period、tau要大于0；duty大于0小于1；rise为0至1；sigma不小于0；min不大于max；seed为不小于0的整数）、noise的两组参数混写，或origin、overflow的值不认识。

返回类型：[Wave](chronaxis.results.frame_edit_wave.md#api-Wave)。

源码：[`src/chronaxis/results/frame_edit_wave.py:102`](../../../src/chronaxis/results/frame_edit_wave.py#L102)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_noise"></a>
## `_noise`

noise写了哪一组

```python
_noise(value: dict, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|dict|是|无|位置或关键字。wave的值；where (str): wave在配置里的位置。|
|`where`|str|是|无|位置或关键字。where (str): wave在配置里的位置。|

### 返回说明

这一组的两个参数名。

### 异常说明

PlanValidationError为两组都写了或都没写（只写了一组里的一个时，由object_at报出缺哪一个）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_wave.py:135`](../../../src/chronaxis/results/frame_edit_wave.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_parameter"></a>
## `_parameter`

核对一个参数，换成精确的数。

```python
_parameter(name: str, value: object, where: str) -> 'Fraction | int'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。参数名；value (object): 配置里写的值，或省略时的值；where (str): 它在配置里的位置。|
|`value`|object|是|无|位置或关键字。value (object): 配置里写的值，或省略时的值|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

period、tau为纳秒（int），seed为int，其余为Fraction。

### 异常说明

PlanValidationError为类型不对、看不懂，或不在这个参数允许的范围里。

返回类型：Fraction &#124; int。

源码：[`src/chronaxis/results/frame_edit_wave.py:151`](../../../src/chronaxis/results/frame_edit_wave.py#L151)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_wave"></a>
## `encode_wave`

把波形编到一种位版式上。

```python
encode_wave(layout: 'SignalLayout', wave: Wave, where: str, message: 'str | None'=None, apply: str='set') -> 'WaveEdit'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。信号的位版式；wave (Wave): 波形；where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面；|
|`wave`|[Wave](chronaxis.results.frame_edit_wave.md#api-Wave)|是|无|位置或关键字。wave (Wave): 波形|
|`where`|str|是|无|位置或关键字。where (str): 这一条改写在配置里的位置，信号不能改时报在它的field.signal下面|
|`message`|str &#124; None|否|None|位置或关键字。信号所在的DBC报文名，只用于报错的说明；位段为None；apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。|
|`apply`|str|否|'set'|位置或关键字。apply (str): 'set'替换，'add'、'multiply'与原值相加、相乘。|

### 返回说明

WaveEdit。

### 异常说明

PlanValidationError为字节串位置（不是一个数）、多路选择信号，或overflow为clamp时没有可写的码。

返回类型：[WaveEdit](chronaxis.results.frame_edit_wave.md#api-WaveEdit)。

源码：[`src/chronaxis/results/frame_edit_wave.py:183`](../../../src/chronaxis/results/frame_edit_wave.py#L183)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle"></a>
## `_Cycle`

方波与锯齿：一个周期分成两段，每段里码是走过的路程的一次式，全程用整数精确计算。

记phase÷360的小数部分为p÷q，一个周期分成D＝period×q份，则t时刻走过的份数n＝(t×q＋period×p) mod D，x＝n÷D。x小于分界时用第一段，
否则用第二段；每段的码＝(常数＋斜率×n)÷公分母，三个数都是整数。

```python
_Cycle(layout: 'SignalLayout', wave: Wave) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('period', 'scale', 'shift', 'whole', 'split', 'pieces', 'kind')|算n用的数组类型：各步放得进时为int64，否则为Python整数。|

源码：[`src/chronaxis/results/frame_edit_wave.py:201`](../../../src/chronaxis/results/frame_edit_wave.py#L201)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle-__init__"></a>
### `_Cycle.__init__`

由参数备好各个整数。

```python
_Cycle.__init__(layout: 'SignalLayout', wave: Wave) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；wave (Wave): pulse或saw。|
|`wave`|[Wave](chronaxis.results.frame_edit_wave.md#api-Wave)|是|无|位置或关键字。wave (Wave): pulse或saw。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_wave.py:216`](../../../src/chronaxis/results/frame_edit_wave.py#L216)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle-steps"></a>
### `_Cycle.steps`

各时刻在一个周期里走过几份。

```python
_Cycle.steps(moments: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moments`|np.ndarray|是|无|位置或关键字。t，int64纳秒，可以是负的。|

#### 返回说明

整数数组，与moments等长，0至D－1。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_wave.py:235`](../../../src/chronaxis/results/frame_edit_wave.py#L235)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle-codes"></a>
### `_Cycle.codes`

整批算出各帧取整后的码。

```python
_Cycle.codes(moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moments`|np.ndarray|是|无|位置或关键字。t，int64纳秒。|

#### 返回说明

(码，int64或Python整数，还没有核对范围; 取整误差，float64)，都与moments等长。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_wave.py:239`](../../../src/chronaxis/results/frame_edit_wave.py#L239)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle-fractions"></a>
### `_Cycle.fractions`

整批算出各帧没有取整的码，写成分数。

```python
_Cycle.fractions(moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moments`|np.ndarray|是|无|位置或关键字。t，int64纳秒。|

#### 返回说明

(分子, 分母)，都与moments等长，int64或Python整数；int64时放得进_nearest_whole的各步。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_wave.py:247`](../../../src/chronaxis/results/frame_edit_wave.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Cycle-exact"></a>
### `_Cycle.exact`

某一时刻没有取整的码。

```python
_Cycle.exact(moment_ns: int) -> Fraction
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moment_ns`|int|是|无|位置或关键字。t（纳秒）。|

#### 返回说明

Fraction。

#### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_wave.py:263`](../../../src/chronaxis/results/frame_edit_wave.py#L263)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_whole_line"></a>
## `_whole_line`

把一次式的两个分数通分。

```python
_whole_line(constant: Fraction, slope: Fraction) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`constant`|Fraction|是|无|位置或关键字。常数；slope (Fraction): 斜率。|
|`slope`|Fraction|是|无|位置或关键字。slope (Fraction): 斜率。|

### 返回说明

(常数, 斜率, 公分母)，都是整数，公分母为正。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_wave.py:270`](../../../src/chronaxis/results/frame_edit_wave.py#L270)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-wave_values"></a>
## `wave_values`

按双精度浮点算出sine、exp、noise各帧的物理值，照方案第29小节的式子从左到右算。

```python
wave_values(wave: Wave, moments: np.ndarray, raws: 'np.ndarray | None') -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`wave`|[Wave](chronaxis.results.frame_edit_wave.md#api-Wave)|是|无|位置或关键字。波形；moments (np.ndarray): t，int64纳秒；raws (np.ndarray &#124; None): noise各帧的随机数，uint64，形状(N, wave.draws)；其余波形为None。|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): t，int64纳秒|
|`raws`|np.ndarray &#124; None|是|无|位置或关键字。raws (np.ndarray &#124; None): noise各帧的随机数，uint64，形状(N, wave.draws)|

### 返回说明

float64数组，与moments等长。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_wave.py:276`](../../../src/chronaxis/results/frame_edit_wave.py#L276)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveEdit"></a>
## `WaveEdit`

一条按波形取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批算值、写进数据字节，不再查DBC。

与FrameEdit（定值）、PointsEdit（取值表）并列：layout、needed_bytes、selectors、mask、text的含义相同，供重叠检查、校正检查与套用共用。
构造后不变，计数记在调用方给的WaveStats里。

```python
WaveEdit(layout: 'SignalLayout', wave: Wave, limits: _Limits, apply: str='set') -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'source', 'limits', 'parts', 'needed_bytes', 'mask', 'selectors', 'dtype', 'cycle', 'change')|与原值相加、相乘的做法（frame_edit_apply.Change）；替换时为None。|

源码：[`src/chronaxis/results/frame_edit_wave.py:297`](../../../src/chronaxis/results/frame_edit_wave.py#L297)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveEdit-__init__"></a>
### `WaveEdit.__init__`

备好写出时要用的数。

```python
WaveEdit.__init__(layout: 'SignalLayout', wave: Wave, limits: _Limits, apply: str='set') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；wave (Wave): 波形；limits (_Limits): 能写哪些码；|
|`wave`|[Wave](chronaxis.results.frame_edit_wave.md#api-Wave)|是|无|位置或关键字。wave (Wave): 波形|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`apply`|str|否|'set'|位置或关键字。'set'替换，'add'、'multiply'与原值相加、相乘。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_wave.py:315`](../../../src/chronaxis/results/frame_edit_wave.py#L315)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveEdit-text"></a>
### `WaveEdit.text`

写一句波形与所占的位。

```python
WaveEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。False时不写位置（位段的位置已写在信号部分）。|

#### 返回说明

英文，见Wave.text。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_wave.py:326`](../../../src/chronaxis/results/frame_edit_wave.py#L326)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveEdit-apply_rows"></a>
### `WaveEdit.apply_rows`

给一组帧各算一个值，写进它们的数据字节（原位改block），累计计数。

```python
WaveEdit.apply_rows(block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'WaveStats', raws: 'np.ndarray | None'=None) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；只改rows里要写的帧上这个信号所占的位。|
|`rows`|np.ndarray|是|无|位置或关键字。要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。|
|`moments`|np.ndarray|是|无|位置或关键字。各帧的t，int64纳秒，形状(N,)。|
|`number`|int|是|无|位置或关键字。第几条改写（从1起），报错时用。|
|`stats`|[WaveStats](chronaxis.results.frame_edit_wave.md#api-WaveStats)|是|无|位置或关键字。这一条改写按波形取值的计数。|
|`raws`|np.ndarray &#124; None|否|None|位置或关键字。noise给rows里各帧的随机数，uint64，形状(rows里的帧数, wave.draws)；其余波形为None。|

#### 返回说明

写了值的帧，bool，形状(N,)；exp在t小于0时不改的帧、相加相乘时原值无效、超出范围的帧不在里面。

#### 异常说明

ValueError为overflow是error而算出的码不能写（写出第几条、哪个时刻、算出的值与允许的范围）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_wave.py:335`](../../../src/chronaxis/results/frame_edit_wave.py#L335)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveEdit-_codes"></a>
### `WaveEdit._codes`

算出各帧写入的码，越界的按overflow处理。

```python
WaveEdit._codes(moments: np.ndarray, number: int, raws: 'np.ndarray | None') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moments`|np.ndarray|是|无|位置或关键字。各帧的t，int64纳秒；number (int): 第几条改写（从1起），报错时用；raws (np.ndarray &#124; None): 见apply_rows。|
|`number`|int|是|无|位置或关键字。number (int): 第几条改写（从1起），报错时用|
|`raws`|np.ndarray &#124; None|是|无|位置或关键字。raws (np.ndarray &#124; None): 见apply_rows。|

#### 返回说明

(码, 是不是被饱和过, 没饱和的帧里最大的取整误差（码）)；前两项与moments等长。

#### 异常说明

ValueError见apply_rows。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_wave.py:373`](../../../src/chronaxis/results/frame_edit_wave.py#L373)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveStats"></a>
## `WaveStats`

一条按波形取值的改写在写出时的计数（EditStats之外的几项）。before、invalid、beyond算在命中里；其余几项不参与求和。

```python
WaveStats(edit: WaveEdit) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('before', 'invalid', 'beyond', 'clamped', 'values')|写入过的值的范围与最大取整误差（frame_edit_points.WrittenValues）。|

源码：[`src/chronaxis/results/frame_edit_wave.py:399`](../../../src/chronaxis/results/frame_edit_wave.py#L399)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveStats-__init__"></a>
### `WaveStats.__init__`

建立全为0的计数。

```python
WaveStats.__init__(edit: WaveEdit) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`edit`|[WaveEdit](chronaxis.results.frame_edit_wave.md#api-WaveEdit)|是|无|位置或关键字。这一条改写的编码（几种帧的作用方式相同，给其中一份）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_wave.py:408`](../../../src/chronaxis/results/frame_edit_wave.py#L408)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WaveStats-record"></a>
### `WaveStats.record`

写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

```python
WaveStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict：before_start、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding、written见frame_edit_points.WrittenValues.record，noise的max_rounding为None。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_wave.py:414`](../../../src/chronaxis/results/frame_edit_wave.py#L414)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-385"></a>
### 第385行匿名函数

```python
lambda row: overflow_text(self.layout, self.limits, exact(row), int(moments[row]), False, self.source.origin, number, 'wave gives', 'wave')
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-382"></a>
### 第382行匿名函数

```python
lambda row: Fraction(float(scaled[row]))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-384"></a>
### 第384行匿名函数

```python
lambda row: self.cycle.exact(int(moments[row]))
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
