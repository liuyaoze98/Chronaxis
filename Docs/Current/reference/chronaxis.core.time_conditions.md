# `chronaxis.core.time_conditions`

规则条件里引用时间（TIME-COND-01/A1）：编译time、elapsed、time_of_day与常量的比较。

写法: 只在规则的条件字段里，三个名字与常量用<、<=、>、>=比较，可以连写（a <= time < b展开成“且”），
    再与信号条件用and、or、not组合：
    - time与引号里的文字比较：带日期的日期时间（2026-07-03 15:59:20）、“文件名@秒数”（CS_3.blf@300）、
      只有一个输入文件时的秒数；原始报文CSV按它时间列的写法（数字时间戳、时刻、ISO日期时间）。写法与can convert --range相同。
    - elapsed与秒数比较（不加引号），别的单位写quantity(数, "单位")，例如quantity(10, "min")。
    - time_of_day与引号里的"时:分"或"时:分:秒"比较，可带小数，写了am/pm按12小时制。
编译: 每个比较编成operator为time_compare的布尔节点，value是TimeComparison（种类、比较符、常量）；节点单位1、
    始终已知、不依赖任何信号。时间名一律放在比较符左边：常量写在左边时把比较符反过来（"a" <= time即time >= "a"）。
检查: 本模块只核对常量自身的写法——类型、日期时间与时刻的格式和范围、秒数与纳秒位数。常量与来源的关系（文件名是否属于
    来源、来源有没有日期、原始报文CSV的时间列写法）由planning.time_conditions按规则的time_source核对；
    具体的分析时间打开文件时才换算（execution.time_cuts）。
约束: 不读文件，不用eval；不放宽表达式白名单——三个名字除了作比较的一侧，写在别处（运算、函数参数、与信号比较）一律报错。
    日期时间与时刻的解析复用can_convert_ranges，报错文字与--range一致；该模块在函数内延迟导入，避免与计划层循环导入。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ExprNode](chronaxis.core.expression.md#api-ExprNode)、[SignalDType](chronaxis.core.types.md#api-SignalDType)

## 对象导航

|对象|用途|
|---|---|
|[`TimeComparison`](#api-TimeComparison)|一个时间比较：时间名在左边，与一个常量比较。|
|[`TimeComparison.__post_init__`](#api-TimeComparison-__post_init__)|核对种类、比较符与写法相互一致。|
|[`TimeComparison.symbol`](#api-TimeComparison-symbol)|比较符的写法。|
|[`TimeComparison.describe`](#api-TimeComparison-describe)|写成一句英文，用于validate、explain与报错。|
|[`is_time_name`](#api-is_time_name)|判断AST节点是不是三个时间名之一。|
|[`misuse_message`](#api-misuse_message)|时间名写在不能写的地方时的报错文字。|
|[`compile_time_compare`](#api-compile_time_compare)|编译含时间名的比较（可连写）。|
|[`compile_time_compare.operand`](#api-compile_time_compare-operand)|按需编译第index个操作数。|
|[`_time_node`](#api-_time_node)|核对一个常量并生成time_compare节点。|
|[`_not_constant`](#api-_not_constant)|另一侧不是常量时报错。|
|[`_text_constant`](#api-_text_constant)|取time或time_of_day另一侧的引号文字。|
|[`_number_literal`](#api-_number_literal)|取数字字面量（可带正负号）；不是时为None。|
|[`_elapsed_constant`](#api-_elapsed_constant)|把elapsed另一侧的秒数或quantity(数, "时间单位")换成纳秒。|
|[`_clock_constant`](#api-_clock_constant)|把time_of_day的时刻文字换成当天零点起的纳秒（与--range的时刻写法相同）。|
|[`_time_form`](#api-_time_form)|判断time常量的写法，并核对写法自身（与--range相同的格式与报错）。|
|[`time_comparisons`](#api-time_comparisons)|按书写顺序列出表达式树里的全部时间比较。|
|[`misplaced_time_comparison`](#api-misplaced_time_comparison)|时间比较是否出现在and、or、not以外的位置（例如where的条件、与布尔值的==比较）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from math import isfinite
from .types import SignalDType
```

</details>

<a id="api-TimeComparison"></a>
## `TimeComparison`

一个时间比较：时间名在左边，与一个常量比较。

kind为'time'、'elapsed'或'time_of_day'；operator为'lt'、'le'、'gt'或'ge'；text为常量文字；
form为常量的写法；value_ns为能在检查配置时算出的纳秒数（time要打开文件后才换算，为None）。
不变量: 只由compile_time_compare构造；实例不可变，可作字典键，相同写法的比较相等。

```python
class TimeComparison
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|str|是|无|'time'、'elapsed'或'time_of_day'。|
|`operator`|str|是|无|'lt'、'le'、'gt'或'ge'；时间名在比较符左边。|
|`text`|str|是|无|常量：time与time_of_day为引号里的文字（去掉首尾空白）；elapsed为换算成秒的十进制文字。|
|`form`|str|是|无|time为'datetime'、'stamp'（文件名@秒数）、'seconds'（只写数字）或'clock'（只写时刻）；elapsed为'seconds'；time_of_day为'clock'。|
|`value_ns`|int &#124; None|否|None|elapsed为纳秒；time_of_day为当天零点起的纳秒；time为None。|

源码：[`src/chronaxis/core/time_conditions.py:37`](../../../src/chronaxis/core/time_conditions.py#L37)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TimeComparison-__post_init__"></a>
### `TimeComparison.__post_init__`

核对种类、比较符与写法相互一致。

```python
TimeComparison.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无（读取各字段）。

#### 返回说明

None。

#### 异常说明

ValueError为种类、比较符或写法不在允许的范围，或elapsed、time_of_day缺纳秒数。

返回类型：None。

源码：[`src/chronaxis/core/time_conditions.py:51`](../../../src/chronaxis/core/time_conditions.py#L51)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TimeComparison-symbol"></a>
### `TimeComparison.symbol`

比较符的写法。

```python
TimeComparison.symbol: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

'<'、'<='、'>'或'>='。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/core/time_conditions.py:65`](../../../src/chronaxis/core/time_conditions.py#L65)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-TimeComparison-describe"></a>
### `TimeComparison.describe`

写成一句英文，用于validate、explain与报错。

```python
TimeComparison.describe() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如'time >= 2026-07-03 15:59:20 (recorded local time)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/core/time_conditions.py:69`](../../../src/chronaxis/core/time_conditions.py#L69)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-is_time_name"></a>
## `is_time_name`

判断AST节点是不是三个时间名之一。

```python
is_time_name(node: ast.AST) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ast.AST|是|无|位置或关键字。表达式里的一个节点。|

### 返回说明

bool。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/core/time_conditions.py:93`](../../../src/chronaxis/core/time_conditions.py#L93)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-misuse_message"></a>
## `misuse_message`

时间名写在不能写的地方时的报错文字。

```python
misuse_message(name: str, allowed: bool) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。时间名；allowed (bool): 当前位置是不是规则条件（是时说明只能与常量比较，否时说明只能写在规则条件里）。|
|`allowed`|bool|是|无|位置或关键字。allowed (bool): 当前位置是不是规则条件（是时说明只能与常量比较，否时说明只能写在规则条件里）。|

### 返回说明

英文报错文字（含改法）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/core/time_conditions.py:98`](../../../src/chronaxis/core/time_conditions.py#L98)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-compile_time_compare"></a>
## `compile_time_compare`

编译含时间名的比较（可连写）。

```python
compile_time_compare(compiler: '_SyntaxCompiler', node: ast.Compare) -> 'ExprNode'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前表达式编译器（用它报错并编译不含时间名的比较对）；|
|`node`|ast.Compare|是|无|位置或关键字。至少一个操作数是时间名的比较。|

### 返回说明

一个time_compare节点；连写时为各对比较的“且”（含时间名的对是time_compare，其余对按普通比较编译）。

### 异常说明

ValueError（经compiler._error定位）为比较符不是< <= > >=、两个时间名互相比较、常量类型或写法不对。

返回类型：[ExprNode](chronaxis.core.expression.md#api-ExprNode)。

源码：[`src/chronaxis/core/time_conditions.py:111`](../../../src/chronaxis/core/time_conditions.py#L111)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-compile_time_compare-operand"></a>
### `compile_time_compare.operand`

按需编译第index个操作数。

```python
compile_time_compare.operand(index: int) -> 'ExprNode'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。操作数序号。|

#### 返回说明

ExprNode。

#### 异常说明

编译错误原样传出。

返回类型：[ExprNode](chronaxis.core.expression.md#api-ExprNode)。

源码：[`src/chronaxis/core/time_conditions.py:126`](../../../src/chronaxis/core/time_conditions.py#L126)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_time_node"></a>
## `_time_node`

核对一个常量并生成time_compare节点。

```python
_time_node(compiler: '_SyntaxCompiler', kind: str, operator: str, constant: ast.AST, node: ast.Compare) -> 'ExprNode'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器（报错用）；kind (str): 时间名；operator (str): 时间名在左时的比较符；|
|`kind`|str|是|无|位置或关键字。kind (str): 时间名|
|`operator`|str|是|无|位置或关键字。operator (str): 时间名在左时的比较符|
|`constant`|ast.AST|是|无|位置或关键字。比较另一侧的语法节点；node (ast.Compare): 所在比较（报错位置）。|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 所在比较（报错位置）。|

### 返回说明

ExprNode（operator='time_compare'，BOOL，单位1，没有信号依赖）。

### 异常说明

ValueError（经compiler._error定位）为另一侧不是常量、常量类型或写法不对。

返回类型：[ExprNode](chronaxis.core.expression.md#api-ExprNode)。

源码：[`src/chronaxis/core/time_conditions.py:155`](../../../src/chronaxis/core/time_conditions.py#L155)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_not_constant"></a>
## `_not_constant`

另一侧不是常量时报错。

```python
_not_constant(compiler: '_SyntaxCompiler', kind: str, constant: ast.AST, node: ast.Compare) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器；kind (str): 时间名；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。|
|`kind`|str|是|无|位置或关键字。kind (str): 时间名|
|`constant`|ast.AST|是|无|位置或关键字。constant (ast.AST): 另一侧|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 报错位置。|

### 返回说明

不返回。

### 异常说明

ValueError（经compiler._error定位）。

返回类型：None。

源码：[`src/chronaxis/core/time_conditions.py:177`](../../../src/chronaxis/core/time_conditions.py#L177)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_text_constant"></a>
## `_text_constant`

取time或time_of_day另一侧的引号文字。

```python
_text_constant(compiler: '_SyntaxCompiler', kind: str, constant: ast.AST, node: ast.Compare) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器；kind (str): 'time'或'time_of_day'；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。|
|`kind`|str|是|无|位置或关键字。kind (str): 'time'或'time_of_day'|
|`constant`|ast.AST|是|无|位置或关键字。constant (ast.AST): 另一侧|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 报错位置。|

### 返回说明

去掉首尾空白的文字。

### 异常说明

ValueError（经compiler._error定位）为不是文字（数字、布尔、名字或运算）或文字为空。

返回类型：str。

源码：[`src/chronaxis/core/time_conditions.py:189`](../../../src/chronaxis/core/time_conditions.py#L189)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_number_literal"></a>
## `_number_literal`

取数字字面量（可带正负号）；不是时为None。

```python
_number_literal(constant: ast.AST) -> 'int | float | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`constant`|ast.AST|是|无|位置或关键字。语法节点。|

### 返回说明

int、float或None。

### 异常说明

无。

返回类型：int &#124; float &#124; None。

源码：[`src/chronaxis/core/time_conditions.py:210`](../../../src/chronaxis/core/time_conditions.py#L210)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_elapsed_constant"></a>
## `_elapsed_constant`

把elapsed另一侧的秒数或quantity(数, "时间单位")换成纳秒。

```python
_elapsed_constant(compiler: '_SyntaxCompiler', constant: ast.AST, node: ast.Compare) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器；constant (ast.AST): 另一侧；node (ast.Compare): 报错位置。|
|`constant`|ast.AST|是|无|位置或关键字。constant (ast.AST): 另一侧|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 报错位置。|

### 返回说明

(秒数的十进制文字, 纳秒int)。

### 异常说明

ValueError（经compiler._error定位）为文字、名字或运算，quantity写法不对或单位不是时间，不是有限数，超过纳秒精度，或超出纳秒时间轴的范围。

返回类型：tuple。

源码：[`src/chronaxis/core/time_conditions.py:221`](../../../src/chronaxis/core/time_conditions.py#L221)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_clock_constant"></a>
## `_clock_constant`

把time_of_day的时刻文字换成当天零点起的纳秒（与--range的时刻写法相同）。

```python
_clock_constant(compiler: '_SyntaxCompiler', text: str, node: ast.Compare) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器；text (str): 时刻文字；node (ast.Compare): 报错位置。|
|`text`|str|是|无|位置或关键字。text (str): 时刻文字|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 报错位置。|

### 返回说明

纳秒int（0至一天之内）。

### 异常说明

ValueError（经compiler._error定位）为写了日期、不是时刻写法、或时分秒越界。

返回类型：int。

源码：[`src/chronaxis/core/time_conditions.py:271`](../../../src/chronaxis/core/time_conditions.py#L271)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_time_form"></a>
## `_time_form`

判断time常量的写法，并核对写法自身（与--range相同的格式与报错）。

```python
_time_form(compiler: '_SyntaxCompiler', text: str, node: ast.Compare) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`compiler`|_SyntaxCompiler|是|无|位置或关键字。当前编译器；text (str): 常量文字；node (ast.Compare): 报错位置。|
|`text`|str|是|无|位置或关键字。text (str): 常量文字|
|`node`|ast.Compare|是|无|位置或关键字。node (ast.Compare): 报错位置。|

### 返回说明

'stamp'（文件名@秒数）、'seconds'（只写数字）、'datetime'（日期时间）或'clock'（只有时刻）。

### 异常说明

ValueError（经compiler._error定位）为文件名为空、秒数不是数字或超过9位小数、日期不存在、时刻越界或看不懂。

返回类型：str。

源码：[`src/chronaxis/core/time_conditions.py:293`](../../../src/chronaxis/core/time_conditions.py#L293)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-time_comparisons"></a>
## `time_comparisons`

按书写顺序列出表达式树里的全部时间比较。

```python
time_comparisons(root: 'ExprNode') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|[ExprNode](chronaxis.core.expression.md#api-ExprNode)|是|无|位置或关键字。已编译的表达式根。|

### 返回说明

TimeComparison元组（同一写法出现几次就列几次）。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/core/time_conditions.py:321`](../../../src/chronaxis/core/time_conditions.py#L321)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-misplaced_time_comparison"></a>
## `misplaced_time_comparison`

时间比较是否出现在and、or、not以外的位置（例如where的条件、与布尔值的==比较）。

```python
misplaced_time_comparison(root: 'ExprNode') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|[ExprNode](chronaxis.core.expression.md#api-ExprNode)|是|无|位置或关键字。已编译的表达式根。|

### 返回说明

bool，True表示有位置不对的时间比较。

### 异常说明

无。做法: 从根往下走，只要经过一个不是and、or、not的节点，其下的时间比较就算位置不对；根本身可以就是时间比较。

返回类型：bool。

源码：[`src/chronaxis/core/time_conditions.py:337`](../../../src/chronaxis/core/time_conditions.py#L337)（行号对应 Chronaxis 0.6.0 源码）。
