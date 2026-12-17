# `chronaxis.core.numeric_numpy`

对同长度数值列执行算术和比较，并逐位置记录有效性与质量。

输入NumericArray保存一维values、bool类型的valid和uint16类型的quality。
算术先合并质量原因，再用布尔掩码选择能计算的位置，输出独立的只读列。
整数先检查符号、幅度和目标定宽范围，再执行NumPy逐元素函数；
需要float64时先检查整数的精确表示，失败位置不执行正常运算。

所有列的形状都是(N,)，N为行数；枚举存为int64编码并携带固定labels。
无效位置的零或False仅是存储占位，不能脱离valid当作业务值使用。
本模块依赖NumPy及核心类型规则，不读写文件或加载旧解码路径。
仅共享静态类型与模型检查，不调用标量参考数值函数，也不以object数组
或逐样本Python回调代替列运算；输出复制存储，不修改调用者数组。

数组有两条构造途径。公开构造NumericArray(...)逐值检查质量位、有效掩码、
浮点有限性和枚举编码，用于外部输入及扩展函数等不受本程序控制的数据。
本模块运算的结果由已检查的输入算出，质量原因和有效掩码由算法本身保证，
经_array_from_checked_parts只做开销固定的结构检查；环境变量
CHRONAXIS_INTERNAL_CHECKS=1时这些结果也走完整检查，测试据此发现内部运算错误。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[QualityFlag](chronaxis.core.types.md#api-QualityFlag)、[SignalDType](chronaxis.core.types.md#api-SignalDType)

## 对象导航

|对象|用途|
|---|---|
|[`_readonly`](#api-_readonly)|复制列并设置普通只读所有权约定。|
|[`NumericArray`](#api-NumericArray)|保存没有时间轴的一组数值，以及每个位置的有效性和质量原因。|
|[`NumericArray.take`](#api-NumericArray-take)|按活动行切出标签及所需原码，保持同一坐标系。|
|[`NumericArray.__post_init__`](#api-NumericArray-__post_init__)|验证布局、基础质量、有限性及enum域后冻结独立副本。|
|[`_array_from_checked_parts`](#api-_array_from_checked_parts)|把本程序由已检查数据算出的列组装为NumericArray，只做结构检查。|
|[`_output`](#api-_output)|用本模块及核心数组运算算出的值和质量建立统一有效性结果。|
|[`_magnitude`](#api-_magnitude)|在uint64中取得整数列的精确绝对幅度。|
|[`_from_magnitude`](#api-_from_magnitude)|将已检查范围的整数绝对值与符号组合成int64数组。|
|[`to_float_numpy`](#api-to_float_numpy)|用固定11个尾位掩码独立检查整数到float64是否精确。|
|[`_integer_compare`](#api-_integer_compare)|在整数域精确比较signed/unsigned两列。|
|[`_integer_arithmetic`](#api-_integer_arithmetic)|先检查整数结果是否超界，再计算安全位置的加减乘。|
|[`binary_numpy`](#api-binary_numpy)|对两列执行注册算术或比较，只计算质量允许的位置。|
|[`unary_numpy`](#api-unary_numpy)|独立数组abs/neg，signed min和unsigned负号先拒绝。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from os import environ
from types import MappingProxyType
from .numeric import COMPARISONS, result_dtype
from .types import QualityFlag, SignalDType
from .validation import require_text
```

</details>

<a id="api-_readonly"></a>
## `_readonly`

复制列并设置普通只读所有权约定。

```python
_readonly(array: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`array`|np.ndarray|是|无|位置或关键字。array为已校验ndarray。|

### 返回说明

拥有独立存储的只读列。

### 异常说明

内存分配错误传播；不声称防恶意篡改。

返回类型：np.ndarray。

源码：[`src/chronaxis/core/numeric_numpy.py:52`](../../../src/chronaxis/core/numeric_numpy.py#L52)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-NumericArray"></a>
## `NumericArray`

保存没有时间轴的一组数值，以及每个位置的有效性和质量原因。

values、valid和quality均为形状(N,)的普通ndarray，长度必须一致。
values的物理类型由dtype指定，valid为bool，quality为uint16；
valid严格等于quality == 0，无效位置只能作为存储占位使用。
枚举以int64编码表示，labels给出固定标签顺序，只检查有效位置的编码。
构造时复制三个数组并设置只读标志，保留独立存储；这是一项普通使用
约定，不声称能抵御主动解除写保护。实例不保存时间、单位或跨批次状态。

```python
class NumericArray
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dtype`|[SignalDType](chronaxis.core.types.md#api-SignalDType)|是|无|SignalDType枚举成员：INT64是有符号64位整数，UINT64是无符号64位整数，FLOAT64是双精度浮点，BOOL是真/假，ENUM是预先声明的状态标签。这里传枚举成员，不传字符串；当前运算支持哪些类型仍见本对象的约束。|
|`values`|np.ndarray|是|无|int64/uint64/float64/bool列；enum为int64 code。|
|`valid`|np.ndarray|是|无|bool有效位置，禁止maskless运算。|
|`quality`|np.ndarray|是|无|uint16足够容纳九种质量位。|
|`labels`|tuple[str, ...]|否|()|enum顺序域，其他dtype为空。|
|`code`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray) &#124; None|否|None|仅请求 enum_code 时附带独立整数列。|

源码：[`src/chronaxis/core/numeric_numpy.py:68`](../../../src/chronaxis/core/numeric_numpy.py#L68)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-NumericArray-take"></a>
### `NumericArray.take`

按活动行切出标签及所需原码，保持同一坐标系。

```python
NumericArray.take(indices)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`indices`|numpy.ndarray|是|无|位置或关键字。当前批中需要提取的行索引，按相同次序选取数值、质量及可选原码。|

#### 返回说明

对应行的独立 NumericArray。

#### 异常说明

索引或布局不合法时传播数组错误；切出结果维度不是一维时报TypeError。

#### 边界说明

已检查数组的任意行子集仍满足全部逐值不变量，因此只核结构，测试模式下仍完整检查。

源码：[`src/chronaxis/core/numeric_numpy.py:86`](../../../src/chronaxis/core/numeric_numpy.py#L86)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-NumericArray-__post_init__"></a>
### `NumericArray.__post_init__`

验证布局、基础质量、有限性及enum域后冻结独立副本。

```python
NumericArray.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无；读取数据类字段。

#### 返回说明

None；不隐式cast或清除质量。

#### 异常说明

TypeError为布局；ValueError为shape/质量/非法正常值。

本函数直接报告的具体错误：

- `TypeError`：`NumericArray needs a 带有明确类型的 dtype and tuple labels` - `ValueError`：`values, valid and quality have different lengths` - `ValueError`：`quality and valid disagree, or there is an unknown quality bit` - `ValueError`：`A normal float must be finite` - `TypeError`：`NumericArray needs a 1-D ndarray of the exact dtype` - `ValueError`：`enum needs non-empty unique values` - `ValueError`：`A normal enum code is outside its values` - `ValueError`：`Only enum can carry labels`

返回类型：None。

源码：[`src/chronaxis/core/numeric_numpy.py:98`](../../../src/chronaxis/core/numeric_numpy.py#L98)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_array_from_checked_parts"></a>
## `_array_from_checked_parts`

把本程序由已检查数据算出的列组装为NumericArray，只做结构检查。

调用方必须保证逐值不变量：质量只含已知原因位，valid等于quality == 0，有效位置的
浮点有限，枚举标签为合法文本且有效编码在域内。外部输入、扩展函数结果等不受
本程序控制的数据不能使用本函数，应调用公开构造。

```python
_array_from_checked_parts(dtype: SignalDType, values: np.ndarray, valid: np.ndarray, quality: np.ndarray, labels: tuple[str, ...]=(), code: 'NumericArray | None'=None) -> NumericArray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dtype`|[SignalDType](chronaxis.core.types.md#api-SignalDType)|是|无|位置或关键字。逻辑类型，决定values应有的物理dtype。|
|`values`|np.ndarray|是|无|位置或关键字。数值列；无效位置只是存储占位。|
|`valid`|np.ndarray|是|无|位置或关键字。可正常使用的位置，等于quality == 0。|
|`quality`|np.ndarray|是|无|位置或关键字。每个位置的质量原因位，0表示正常。|
|`labels`|tuple[str, ...]|否|()|位置或关键字。枚举的固定标签顺序；非枚举为空元组。|
|`code`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray) &#124; None|否|None|位置或关键字。枚举按需附带的等长整数原码列；不需要时为None。|

### 返回说明

字段与公开构造相同的冻结NumericArray，三列各自复制并设为只读。

### 异常说明

TypeError、ValueError为结构错误，文字与公开构造相同；分配错误传播。环境变量CHRONAXIS_INTERNAL_CHECKS=1时改走公开构造，违反逐值不变量同样报错。

### 边界说明

结构检查次数固定、与行数无关；跳过的是质量位范围、valid与quality一致、浮点有限、枚举标签文本和枚举编码范围这五项逐值扫描。

返回类型：[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)。

源码：[`src/chronaxis/core/numeric_numpy.py:154`](../../../src/chronaxis/core/numeric_numpy.py#L154)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_output"></a>
## `_output`

用本模块及核心数组运算算出的值和质量建立统一有效性结果。

```python
_output(dtype, values, quality, labels=()) -> NumericArray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dtype`|[SignalDType](chronaxis.core.types.md#api-SignalDType)|是|无|位置或关键字。本次运算已经确定的逻辑结果类型，用来构造NumericArray。|
|`values`|numpy.ndarray|是|无|位置或关键字。本次数值结果的一维数组，物理dtype须符合逻辑dtype。|
|`quality`|numpy.ndarray[uint16]|是|无|位置或关键字。与values等长的质量位数组；非零位置包含缺失、溢出等原因，不能把失败值当成有效结果。|
|`labels`|tuple[str, ...]|否|()|位置或关键字。枚举值对应的标签集合；非枚举输出使用空元组。|

### 返回说明

独立只读NumericArray，valid由quality == 0得到。

### 异常说明

结构错误报TypeError/ValueError，分配错误传播；逐值不变量只在CHRONAXIS_INTERNAL_CHECKS=1的测试模式检查，不改变数值政策。

返回类型：[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)。

源码：[`src/chronaxis/core/numeric_numpy.py:209`](../../../src/chronaxis/core/numeric_numpy.py#L209)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_magnitude"></a>
## `_magnitude`

在uint64中取得整数列的精确绝对幅度。

```python
_magnitude(values: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。形状(N,)的int64或uint64数组，由调用者保证布局。|

### 返回说明

新的uint64数组，形状保持(N,)；int64最小值得到2**63。

### 异常说明

内存分配或底层数组操作异常直接传播。

### 流程说明

先复制位表示，再对有符号负数按补码取反加一，不调用会溢出的abs(min)。

返回类型：np.ndarray。

源码：[`src/chronaxis/core/numeric_numpy.py:222`](../../../src/chronaxis/core/numeric_numpy.py#L222)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_from_magnitude"></a>
## `_from_magnitude`

将已检查范围的整数绝对值与符号组合成int64数组。

```python
_from_magnitude(magnitude: np.ndarray, negative: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`magnitude`|np.ndarray|是|无|位置或关键字。形状(N,)的uint64幅度。正数不超过2**63-1，负数不超过2**63。|
|`negative`|np.ndarray|是|无|位置或关键字。同形状bool掩码，True表示该位置应为负数。|

### 返回说明

独立存储的int64数组；零和最小负数均通过位表示恢复。

### 异常说明

调用者负责证明范围与布局；内存分配或数组操作异常直接传播。

### 边界说明

先复制幅度再构建负数补码，最后改变位视图，不先执行危险的有符号负号。

返回类型：np.ndarray。

源码：[`src/chronaxis/core/numeric_numpy.py:246`](../../../src/chronaxis/core/numeric_numpy.py#L246)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-to_float_numpy"></a>
## `to_float_numpy`

用固定11个尾位掩码独立检查整数到float64是否精确。

```python
to_float_numpy(value: NumericArray) -> NumericArray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)|是|无|位置或关键字。value为数值NumericArray|

### 返回说明

float64列及保留/新增PRECISION_LOSS质量；shape保持。

### 异常说明

TypeError为结构/逻辑类型；分配错误传播。

本函数直接报告的具体错误：

- `TypeError`：`float conversion needs a number column`

返回类型：[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)。

源码：[`src/chronaxis/core/numeric_numpy.py:269`](../../../src/chronaxis/core/numeric_numpy.py#L269)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_integer_compare"></a>
## `_integer_compare`

在整数域精确比较signed/unsigned两列。

```python
_integer_compare(operator, left, right, selected) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`operator`|str|是|无|位置或关键字。选择整数比较：`eq`等于、`ne`不等于、`lt`小于、`le`小于或等于、`gt`大于、`ge`大于或等于。|
|`left`|numpy.ndarray|是|无|位置或关键字。左侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。这里处理整数数组。|
|`right`|numpy.ndarray|是|无|位置或关键字。右侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。这里处理整数数组。|
|`selected`|numpy.ndarray[bool]|是|无|位置或关键字。两侧均有效的位置为True，只对这些位置进行整数比较；形状与输入列一致。|

### 返回说明

bool结果列，invalid占位False。

### 异常说明

调用者保证等长/类型，分配错误传播。

返回类型：np.ndarray。

源码：[`src/chronaxis/core/numeric_numpy.py:309`](../../../src/chronaxis/core/numeric_numpy.py#L309)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_integer_arithmetic"></a>
## `_integer_arithmetic`

先检查整数结果是否超界，再计算安全位置的加减乘。

```python
_integer_arithmetic(operator, left, right, selected)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`operator`|str|是|无|位置或关键字。选择整数运算：`add`相加、`sub`相减、`mul`相乘。此入口不处理除法。|
|`left`|numpy.ndarray|是|无|位置或关键字。左侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。这里处理整数数组。|
|`right`|numpy.ndarray|是|无|位置或关键字。右侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。这里处理整数数组。|
|`selected`|numpy.ndarray[bool]|是|无|位置或关键字。与输入列等长的布尔掩码；True的位置参加本次运算，False的位置跳过。|

### 返回说明

同类型结果数组和bool溢出掩码，均为形状(N,)。未选中或溢出位置保持零占位，调用者必须同时传递有效性与质量。

### 异常说明

调用者保证输入布局和注册运算；内存分配或数组操作异常直接传播。

### 流程说明

加减按符号检查安全门槛；乘法在uint64幅度域检查limit // b。检查后才调用逐元素函数，避免先发生整数回绕再判断溢出。

源码：[`src/chronaxis/core/numeric_numpy.py:342`](../../../src/chronaxis/core/numeric_numpy.py#L342)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-binary_numpy"></a>
## `binary_numpy`

对两列执行注册算术或比较，只计算质量允许的位置。

```python
binary_numpy(operator: str, left: NumericArray, right: NumericArray, *, allow_float_literal: bool=False) -> NumericArray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`operator`|str|是|无|位置或关键字。本入口支持`add`相加、`sub`相减、`mul`相乘、`div`相除，以及`eq`等于、`ne`不等于、`lt`小于、`le`小于或等于、`gt`大于、`ge`大于或等于。填写这些内部名称，不填写符号或任意函数名。|
|`left`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)|是|无|位置或关键字。左侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。传NumericArray，包含数值、有效标记和质量原因。|
|`right`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)|是|无|位置或关键字。右侧参与运算的一维数组；它的长度须与另一侧相同，各位置一一对应。传NumericArray，包含数值、有效标记和质量原因。|
|`allow_float_literal`|bool|否|False|仅关键字。编译器允许整数与float64混用时为True；整数一侧先检查能否被float64精确表示。|

### 返回说明

独立只读NumericArray，形状保持(N,)。质量按位合并，计算失败追加原因。比较返回BOOL，算术遵守静态结果类型；无效占位不表示正常零或False。

### 异常说明

TypeError、ValueError: 模型、类型、长度、注册运算或枚举域不合法。内存分配异常直接传播；除零、溢出或丢精度作为质量原因返回。

### 流程说明

先检查类型与等长布局，再合并有效掩码；整数路径保留精确比较和定宽检查，浮点路径先做精度转换。各路径独立于标量参考实现，不修改输入。

返回类型：[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)。

源码：[`src/chronaxis/core/numeric_numpy.py:406`](../../../src/chronaxis/core/numeric_numpy.py#L406)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-unary_numpy"></a>
## `unary_numpy`

独立数组abs/neg，signed min和unsigned负号先拒绝。

```python
unary_numpy(operator: str, value: NumericArray) -> NumericArray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`operator`|str|是|无|位置或关键字。选择一种单值运算：`abs`取绝对值；`neg`取相反数。逻辑取反由表达式模块处理，不传到这里。|
|`value`|[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)|是|无|位置或关键字。value为数值列。|

### 返回说明

同dtype列及保留/新增质量，shape保持。

### 异常说明

TypeError/ValueError为结构/未知运算，分配错误传播。

本函数直接报告的具体错误：

- `ValueError`：`unary only supports numeric abs and neg`

返回类型：[NumericArray](chronaxis.core.numeric_numpy.md#api-NumericArray)。

源码：[`src/chronaxis/core/numeric_numpy.py:495`](../../../src/chronaxis/core/numeric_numpy.py#L495)（行号对应 Chronaxis 0.5.0 源码）。
