# `chronaxis.sources.dbc_columns`

DBC信号的整批取值：对一批报文的数据字节用数组一次取出信号值，逐值与cantools逐帧解码相同（PERF-ROUND3-01/G6）。

要解决的问题: 读取时每条目标报文调用一次cantools解码（拆位、换算、建字典），信号多的计划里这是最大的一段耗时。
    同一种报文各帧的信号位置相同，可以把这些帧的数据字节排成一个(帧数, 字节数)的矩阵，按列一次算出。
输入: cantools加载好的报文定义（Message）与一批数据字节（uint8矩阵）。
输出: 每个信号一列——整数信号是int64数组，带小数系数或偏移的信号是float64数组，类型与cantools给出的Python值一致。
处理步骤:
    1. 按DBC里的起始位、长度、字节序算出信号占哪几个字节、要右移几位、掩码是多少；
    2. 把这几个字节拼成一个64位无符号整数，右移并取掩码得到原始值，有符号信号按补码还原；
    3. 按cantools的换算类别计算物理值：不换算、整数系数与偏移（整数运算）、小数系数或偏移（float64运算，
       运算次序与cantools的`raw * scale + offset`相同）。
不处理的情形（返回None，调用方对这些帧仍逐帧调用cantools）: 多路复用或容器报文、浮点编码的信号、长度超过64位或
    跨9个字节的信号、可能超出int64的值、换算类别不认识的信号。每个信号的计划建好后先用几个样本值与cantools的
    换算函数核对，结果或类型不一致的也按不处理对待。
依赖与副作用: 只依赖numpy与传入的cantools对象；不加载DBC、不读文件、不改传入的对象。
约束: 只在数据长度不小于报文长度的帧上使用（长度不够时cantools会去掉落在数据之外的信号，由调用方逐帧处理）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_SignalPlan`](#api-_SignalPlan)|一个信号的取值计划：占用的字节、移位、掩码、符号与换算。字段在构造后不变。|
|[`_SignalPlan.__init__`](#api-_SignalPlan-__init__)|记下各项。|
|[`_SignalPlan.raw`](#api-_SignalPlan-raw)|取原始值。|
|[`_SignalPlan.scaled`](#api-_SignalPlan-scaled)|把原始值换算成物理值，运算次序与cantools的`raw * scale + offset`相同。|
|[`MessageColumns`](#api-MessageColumns)|一种DBC报文的整批取值。|
|[`MessageColumns.__init__`](#api-MessageColumns-__init__)|读报文定义。|
|[`MessageColumns.take`](#api-MessageColumns-take)|取一个信号在一批帧上的物理值。|
|[`MessageColumns.codes`](#api-MessageColumns-codes)|取一个信号在一批帧上的原始码（不换算），供解码导出用（CAN-TOOLS-03/B2）。|
|[`MessageColumns._plan`](#api-MessageColumns-_plan)|为一个信号建取值计划；任何一项不在处理范围内时返回None。|
|[`MessageColumns._agrees`](#api-MessageColumns-_agrees)|用几个样本原始值核对换算与cantools相同（值与类型）。|

<a id="api-_SignalPlan"></a>
## `_SignalPlan`

一个信号的取值计划：占用的字节、移位、掩码、符号与换算。字段在构造后不变。

```python
_SignalPlan(first: int, count: int, big: bool, shift: int, length: int, signed: bool, kind: str, scale: 'int | float', offset: 'int | float') -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('first', 'count', 'big', 'shift', 'mask', 'length', 'signed', 'kind', 'scale', 'offset')|限定实例内部可保存的属性名（一个信号取值用的字节位置、移位、掩码、长度、符号与换算系数）；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/sources/dbc_columns.py:23`](../../../src/chronaxis/sources/dbc_columns.py#L23)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_SignalPlan-__init__"></a>
### `_SignalPlan.__init__`

记下各项。

```python
_SignalPlan.__init__(first: int, count: int, big: bool, shift: int, length: int, signed: bool, kind: str, scale: 'int | float', offset: 'int | float') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int|是|无|位置或关键字。信号占用的第一个字节在数据里的下标。|
|`count`|int|是|无|位置或关键字。占用的字节数，1到8。|
|`big`|bool|是|无|位置或关键字。True为大端（摩托罗拉）字节序，False为小端（英特尔）。|
|`shift`|int|是|无|位置或关键字。拼成的整数要右移的位数。|
|`length`|int|是|无|位置或关键字。信号长度（位），1到64。|
|`signed`|bool|是|无|位置或关键字。是否有符号。|
|`kind`|str|是|无|位置或关键字。换算类别——'identity'不换算，'integer'整数系数与偏移，'linear'含小数的系数或偏移。|
|`scale`|int &#124; float|是|无|位置或关键字。系数（int或float）。|
|`offset`|int &#124; float|是|无|位置或关键字。偏移（int或float）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/dbc_columns.py:28`](../../../src/chronaxis/sources/dbc_columns.py#L28)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_SignalPlan-raw"></a>
### `_SignalPlan.raw`

取原始值。

```python
_SignalPlan.raw(payloads: np.ndarray) -> np.ndarray | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。payloads为uint8矩阵，形状(N, 字节数)，字节数不小于first+count。|

#### 返回说明

int64数组，形状(N,)；无符号64位信号有值不小于2的63次方时为None（放不进int64）。

#### 异常说明

无。

返回类型：np.ndarray &#124; None。

源码：[`src/chronaxis/sources/dbc_columns.py:48`](../../../src/chronaxis/sources/dbc_columns.py#L48)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_SignalPlan-scaled"></a>
### `_SignalPlan.scaled`

把原始值换算成物理值，运算次序与cantools的`raw * scale + offset`相同。

```python
_SignalPlan.scaled(raw: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|np.ndarray|是|无|位置或关键字。raw为int64数组。|

#### 返回说明

'identity'与'integer'为int64数组，'linear'为float64数组。

#### 异常说明

无（整数换算不会溢出，已在建计划时按信号长度核对过）。Python里整数乘小数是先把整数换成float再乘，整数加小数是先把整数换成float再加；这里照同样的次序做。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/dbc_columns.py:69`](../../../src/chronaxis/sources/dbc_columns.py#L69)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns"></a>
## `MessageColumns`

一种DBC报文的整批取值。

状态: length为报文长度（字节）；regular为这种报文能否整批取值（不是多路复用、不是容器）；
    各信号的计划按名字缓存，None表示这个信号不能整批取值。

```python
MessageColumns(message: object) -> None
```


源码：[`src/chronaxis/sources/dbc_columns.py:85`](../../../src/chronaxis/sources/dbc_columns.py#L85)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns-__init__"></a>
### `MessageColumns.__init__`

读报文定义。

```python
MessageColumns.__init__(message: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`message`|object|是|无|位置或关键字。message为cantools的Message。|

#### 返回说明

None。

#### 异常说明

无（读不到预期属性时按不能整批取值处理）。

返回类型：None。

源码：[`src/chronaxis/sources/dbc_columns.py:92`](../../../src/chronaxis/sources/dbc_columns.py#L92)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns-take"></a>
### `MessageColumns.take`

取一个信号在一批帧上的物理值。

```python
MessageColumns.take(payloads: np.ndarray, name: str) -> np.ndarray | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。uint8矩阵，形状(N, 字节数)，字节数不小于报文长度；每行是一帧的数据字节。|
|`name`|str|是|无|位置或关键字。信号名。|

#### 返回说明

int64或float64数组，形状(N,)，逐值与cantools对每一帧调用`decode(数据, decode_choices=False)`取这个信号相同（含整数还是小数的类型）；这个信号不能整批取值时为None。

#### 异常说明

无。

返回类型：np.ndarray &#124; None。

源码：[`src/chronaxis/sources/dbc_columns.py:106`](../../../src/chronaxis/sources/dbc_columns.py#L106)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns-codes"></a>
### `MessageColumns.codes`

取一个信号在一批帧上的原始码（不换算），供解码导出用（CAN-TOOLS-03/B2）。

```python
MessageColumns.codes(payloads: np.ndarray, name: str) -> np.ndarray | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。uint8矩阵，形状(N, 字节数)，字节数不小于报文长度；每行是一帧的数据字节；|
|`name`|str|是|无|位置或关键字。信号名。|

#### 返回说明

int64数组，形状(N,)，逐值与cantools对每一帧取这个信号的原始码（scaling=False）相同；这个信号不能整批取值（浮点编码、跨9个字节、无符号64位而值放不进int64等，见模块说明）时为None。

#### 异常说明

无。与take不同: 多路复用报文也取——哪些帧属于这个信号的分支由调用方判断；容器报文仍不取。take的行为不变。

返回类型：np.ndarray &#124; None。

源码：[`src/chronaxis/sources/dbc_columns.py:126`](../../../src/chronaxis/sources/dbc_columns.py#L126)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns-_plan"></a>
### `MessageColumns._plan`

为一个信号建取值计划；任何一项不在处理范围内时返回None。

```python
MessageColumns._plan(signal: object) -> _SignalPlan | None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|object|是|无|位置或关键字。signal为cantools的Signal，或None（报文里没有这个名字）。|

#### 返回说明

_SignalPlan或None。

#### 异常说明

无。

返回类型：[_SignalPlan](chronaxis.sources.dbc_columns.md#api-_SignalPlan) &#124; None。

源码：[`src/chronaxis/sources/dbc_columns.py:144`](../../../src/chronaxis/sources/dbc_columns.py#L144)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-MessageColumns-_agrees"></a>
### `MessageColumns._agrees`

用几个样本原始值核对换算与cantools相同（值与类型）。

```python
MessageColumns._agrees(plan: _SignalPlan, conversion: object) -> bool
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[_SignalPlan](chronaxis.sources.dbc_columns.md#api-_SignalPlan)|是|无|位置或关键字。plan为刚建好的计划|
|`conversion`|object|是|无|位置或关键字。conversion为这个信号在cantools里的换算对象。|

#### 返回说明

bool。

#### 异常说明

无（cantools的换算报错时返回False）。cantools以后若改了换算类别的划分或运算次序，这里会发现并让这个信号退回逐帧解码。

返回类型：bool。

源码：[`src/chronaxis/sources/dbc_columns.py:190`](../../../src/chronaxis/sources/dbc_columns.py#L190)（行号对应 Chronaxis 0.6.0 源码）。
