# `chronaxis.results.frame_edit_table`

改写报文的取值文件（CAN-TOOLS-04/A4，BL-23）：一条改写写table时，把文件里取用的每一列读成一张取值表，各成一条改写。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第14小节，决定见Docs/Decisions/CAN-TOOLS-04.md第3、16、22、43至46项。

要解决的问题: 物理量随时间变化的值常常在表格软件里改，或由别的程序算出来，点很多，写不进配置。
输入: 一个或几个CSV文件，版式与chronaxis can decode写出的表相同（results.decoded_csv）：每个信号占一组列——seconds，可选的time，然后是数值列；
    数值列的表头是“信号名(通道,报文名,DBC文件名)”或“名字(通道,报文ID,bits)”，按原始码导出的末尾还有raw标记，例如“信号名(通道,报文名,DBC文件名,raw)”；
    按位定位的列的位置写在配置的signals里；它的格子要写状态文字时，
    signals的那一项里另写choices（各码的文字，CAN-TOOLS-04/B2）。
输出: 每一列一条EditRequest，取值表是frame_edit_points.ValuePoints；之后的换码、取值、计数与配置里直接写points完全相同。
处理步骤:
    1. 先只读各文件的表头，定下取用哪些列、各是哪个信号，写法有错时不必读完大文件；
    2. 再逐块读各文件，按列换成整数：时刻换成纳秒，数按十进制文字精确换成“整数＋小数位数”，取值表文字记成序号；
    3. 几个文件里同一表头的行首尾相接，核对时刻的先后，与这条改写的选项合成取值表。
每一列的行: seconds与取值都空表示这一列到此为止；seconds有、取值空是空点；其余组合报错。
格子的读法（决定第61、62、65项）: 格子与取值表（或choices）里的文字都去掉首尾空格再比；两者都能读成数时比数值，因为表格软件会把1.0存成1。
    格子既能读成数、又是取值表里的文字时，两种读法得到同一个码就照写，得到不同的码就报错，不悄悄取其中一种。
原始码（CAN-TOOLS-04/B4、F1）: 表头带raw标记的列，格子里的数是原始码，不能写取值表文字；没有标记的列由这一条改写的values决定，写values: raw时才是原始码
    （0.6.0按原始码导出的表没有标记）。一张表里两种列可以都有，各按各的。解码导出values: raw的表不改就写回时逐字节相同。
    值就是码的列（上面两种，或按位定位而没配系数、偏移）的格子还可以写成0x1A、0b11010，按位的样子读。
字节串（CAN-TOOLS-04/B3）: 按位定位、写byte与byte_count的列，格子可以写成一串字节（如AA BB CC），按帧里的先后原样写；一列里要么全是数或文字，
    要么全是字节串，由第一个有值的格定下。超过8个字节的列只能是字节串。
time列（决定第43项）: 每一行的time减seconds要是同一个时刻，程序把“这个时刻＋seconds”当作日期时间来对。time只用来定出导出时的起点，
    逐行的精度靠seconds，所以表格软件把time改写成只到分钟时能查出来。
内存: 文件按块读，一块最多_CELLS格；读出的点按ValuePoints.ram_bytes的口径计入内存额度，超出时报错。
约束: 只读取值文件与DBC定义，不读报文文件，不改任何文件；报错写出文件、行、列。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BitFieldError](chronaxis.sources.bit_fields.md#api-BitFieldError)、[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[SignalField](chronaxis.planning.frame_signals.md#api-SignalField)、[TableColumn](chronaxis.results.frame_edit_points.md#api-TableColumn)、[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)、[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)

## 对象导航

|对象|用途|
|---|---|
|[`EditTable`](#api-EditTable)|一条改写用到的取值文件（摘要与转换记录用）；同一条改写里各列共用一个。|
|[`_Declared`](#api-_Declared)|signals里的一项：一个按位定位的列的位置，当作数与当作字节串各查一次；用哪一种由这一列的格子定下。至少有一种不是None。|
|[`_Declared.field`](#api-_Declared-field)|这一项的位置，数的优先。|
|[`_Column`](#api-_Column)|正在读的一列：累计各文件里的行，读完换成取值表。|
|[`_Column.__init__`](#api-_Column-__init__)|建立空的一列。|
|[`_Column.listed`](#api-_Column-listed)|一个能读成数的格子可能指的取值表文字：数值相等就算，因为表格软件会把1.0存成1。|
|[`_Column.reading`](#api-_Column-reading)|一个既能读成数、又是取值表文字的格子怎样读。|
|[`is_marked`](#api-is_marked)|数值列的表头有没有raw标记（解码导出values: raw时加上，CAN-TOOLS-04/F1）。|
|[`_Reader`](#api-_Reader)|读一条改写的取值文件。|
|[`_Reader.__init__`](#api-_Reader-__init__)|记下位置与选项。|
|[`_Reader.fail`](#api-_Reader-fail)|报在table上的错误。|
|[`_Reader.open_rows`](#api-_Reader-open_rows)|逐行读一个CSV文件。|
|[`_Reader.header`](#api-_Reader-header)|读一个文件的表头。|
|[`_Reader.groups`](#api-_Reader-groups)|一个文件里取用的各组列。|
|[`_Reader.read`](#api-_Reader-read)|读一个文件里取用的各列，接到各列已有的行后面。|
|[`_Reader.take`](#api-_Reader-take)|收下一列在一块里的行。|
|[`_Reader.nanoseconds`](#api-_Reader-nanoseconds)|把seconds各格换成整数纳秒。|
|[`_Reader.start_of`](#api-_Reader-start_of)|由time与seconds得到起点，并核对各行的起点相同。|
|[`_Reader.numbers`](#api-_Reader-numbers)|把数值列各格换成数、空点与取值表文字。|
|[`_Reader.code_cells`](#api-_Reader-code_cells)|把写成十六进制、二进制文字的格换成十进制的码（CAN-TOOLS-04/B4）。|
|[`_Reader.settle`](#api-_Reader-settle)|定下一列是数还是字节串（由第一个有值的格决定），并核对后面的格没有改变写法。|
|[`_Reader.byte_strings`](#api-_Reader-byte_strings)|把字节串列的各格换成序号，核对写法与字节数。|
|[`_Reader.label`](#api-_Reader-label)|格子对上的取值表文字，写成取值表里原来的样子（可以带首尾空格）。|
|[`_Reader.either`](#api-_Reader-either)|既能读成数、又是取值表文字的一格：两种读法的码相同才能写。|
|[`_Reader.points`](#api-_Reader-points)|一列读完以后合成取值表。|
|[`_Reader.check_order`](#api-_Reader-check_order)|核对一列的时刻不倒退、同一时刻最多两行。|
|[`_Reader.empty`](#api-_Reader-empty)|一张没有点的取值表，带着这条改写的选项。|
|[`_decimals`](#api-_decimals)|把一组十进制文字精确换成整数与统一的小数位数。|
|[`_paths`](#api-_paths)|核对table：一个路径或路径的列表。|
|[`_wanted`](#api-_wanted)|核对columns：要取的数值列表头都在表里。|
|[`_declared`](#api-_declared)|核对signals：按位定位的列的位置，写法与解码导出配置的signals相同，另可写choices（各码的文字，CAN-TOOLS-04/B2）。|
|[`_field_of`](#api-_field_of)|由数值列的表头查出它改哪个信号。|
|[`read_table_edits`](#api-read_table_edits)|把一条写了table的改写读成几条改写，取用的每一列一条。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from itertools import islice
from pathlib import Path
from ..planning.checks import PlanValidationError, absolute_path, text_at
from ..planning.frame_signals import SignalField, _listed, frame_id_text, resolve_signal_field
from ..sources.bit_fields import BitFieldError, looks_like_bytes
from .errors import BudgetExceededError
from .frame_edit_codes import KEEP_CODES, code_of, codes_field, is_code_text, no_code, raw_text, read_values, takes_codes
from .frame_edit_points import TableColumn, ValuePoints, _exact_code, _largest, _Limits, _time_text, encode_points, label_bytes, point_bytes, read_options, read_repeat
```

</details>

<a id="api-EditTable"></a>
## `EditTable`

一条改写用到的取值文件（摘要与转换记录用）；同一条改写里各列共用一个。

```python
class EditTable
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|table在配置里的位置，例如'$.outputs.can_frames.edits[0].table'。|
|`files`|tuple|是|无|各文件：((文件名, 取用的列里最多有几行), ...)，按写的先后。|

源码：[`src/chronaxis/results/frame_edit_table.py:56`](../../../src/chronaxis/results/frame_edit_table.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Declared"></a>
## `_Declared`

signals里的一项：一个按位定位的列的位置，当作数与当作字节串各查一次；用哪一种由这一列的格子定下。至少有一种不是None。

```python
class _Declared
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|这一项在配置里的位置，例如'$.outputs.can_frames.edits[0].signals[0]'。|
|`name`|str|是|无|名字（表头用）。|
|`number`|[SignalField](chronaxis.planning.frame_signals.md#api-SignalField) &#124; None|是|无|当作数时的位置（含choices）；只能是字节串，或写法不够（多于1个字节没写byte_order）时为None。|
|`strings`|[SignalField](chronaxis.planning.frame_signals.md#api-SignalField) &#124; None|是|无|当作字节串时的位置；不是2至64个整字节，或写了对字节串没有意义的项时为None。|
|`problem`|[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError) &#124; None|否|None|number为None而格子写成数时报出的错误。|

源码：[`src/chronaxis/results/frame_edit_table.py:64`](../../../src/chronaxis/results/frame_edit_table.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Declared-field"></a>
### `_Declared.field`

这一项的位置，数的优先。

```python
_Declared.field: SignalField
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

SignalField。

#### 异常说明

无。

返回类型：[SignalField](chronaxis.planning.frame_signals.md#api-SignalField)。

源码：[`src/chronaxis/results/frame_edit_table.py:74`](../../../src/chronaxis/results/frame_edit_table.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column"></a>
## `_Column`

正在读的一列：累计各文件里的行，读完换成取值表。

```python
_Column(header: str, found: 'SignalField | _Declared', apply: str='set', codes: bool=False) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('header', 'marked', 'field', 'declared', 'first', 'strings', 'labels', 'known', 'numeric', 'readings', 'apply', 'bits', 'parts', 'files', 'ended')|当前文件里这一列在第几行结束；还没结束时为None。|

源码：[`src/chronaxis/results/frame_edit_table.py:79`](../../../src/chronaxis/results/frame_edit_table.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-__init__"></a>
### `_Column.__init__`

建立空的一列。

```python
_Column.__init__(header: str, found: 'SignalField | _Declared', apply: str='set', codes: bool=False) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`header`|str|是|无|位置或关键字。表头；found (SignalField &#124; _Declared): 改哪个信号，按位定位的列为signals里的那一项；|
|`found`|[SignalField](chronaxis.planning.frame_signals.md#api-SignalField) &#124; [_Declared](chronaxis.results.frame_edit_table.md#api-_Declared)|是|无|位置或关键字。found (SignalField &#124; _Declared): 改哪个信号，按位定位的列为signals里的那一项|
|`apply`|str|否|'set'|位置或关键字。'set'替换；'add'、'multiply'时格子里的数是加数或倍数，不与取值表文字比；codes (bool): True为这一条改写写了values: raw； 表头带raw标记的列不看它，总是原始码。|
|`codes`|bool|否|False|位置或关键字。codes (bool): True为这一条改写写了values: raw|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_table.py:98`](../../../src/chronaxis/results/frame_edit_table.py#L98)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-listed"></a>
### `_Column.listed`

一个能读成数的格子可能指的取值表文字：数值相等就算，因为表格软件会把1.0存成1。

```python
_Column.listed(cell: str) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cell`|str|是|无|位置或关键字。格子的文字。|

#### 返回说明

[(码, 原来的文字), ...]；没有这种文字，或格子不是数时为空列表。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_table.py:117`](../../../src/chronaxis/results/frame_edit_table.py#L117)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Column-reading"></a>
### `_Column.reading`

一个既能读成数、又是取值表文字的格子怎样读。

```python
_Column.reading(text: str, code: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。格子的文字；code (int): 按文字读的码。|
|`code`|int|是|无|位置或关键字。code (int): 按文字读的码。|

#### 返回说明

(读法, 按数读的码)：读法是'number'（两种读法的码相同，按数读）、'text'（码相同，但这个数不在能写的范围里，按文字写）或'differ'（码不同，不能写）；按数读的码是没有取整的Fraction。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:123`](../../../src/chronaxis/results/frame_edit_table.py#L123)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-is_marked"></a>
## `is_marked`

数值列的表头有没有raw标记（解码导出values: raw时加上，CAN-TOOLS-04/F1）。

```python
is_marked(header: str) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`header`|str|是|无|位置或关键字。表头，例如'PackVoltage(1,BMS_Status,vehicle.dbc,raw)'。|

### 返回说明

有标记时为True；认不出的表头为False。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit_table.py:142`](../../../src/chronaxis/results/frame_edit_table.py#L142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader"></a>
## `_Reader`

读一条改写的取值文件。

状态: columns为取用的列（表头→_Column，按在表里第一次出现的先后），读各文件时逐块往里接。

```python
_Reader(where: str, options: dict, budget: 'ResourceBudget') -> None
```


源码：[`src/chronaxis/results/frame_edit_table.py:150`](../../../src/chronaxis/results/frame_edit_table.py#L150)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-__init__"></a>
### `_Reader.__init__`

记下位置与选项。

```python
_Reader.__init__(where: str, options: dict, budget: 'ResourceBudget') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|位置或关键字。table在配置里的位置；options (dict): read_options的结果；budget (ResourceBudget): 读出的点计入它。|
|`options`|dict|是|无|位置或关键字。options (dict): read_options的结果|
|`budget`|ResourceBudget|是|无|位置或关键字。budget (ResourceBudget): 读出的点计入它。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_table.py:156`](../../../src/chronaxis/results/frame_edit_table.py#L156)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-fail"></a>
### `_Reader.fail`

报在table上的错误。

```python
_Reader.fail(message: str, hint: 'str | None'=None) -> PlanValidationError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`message`|str|是|无|位置或关键字。说明；hint (str &#124; None): 改法。|
|`hint`|str &#124; None|否|None|位置或关键字。hint (str &#124; None): 改法。|

#### 返回说明

PlanValidationError（由调用方抛出）。

#### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/results/frame_edit_table.py:162`](../../../src/chronaxis/results/frame_edit_table.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-open_rows"></a>
### `_Reader.open_rows`

逐行读一个CSV文件。

```python
_Reader.open_rows(path: Path) -> 'Iterator[list]'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件。|

#### 返回说明

生成器，每项是一行的各格文字（没有去掉首尾空白）。

#### 异常说明

PlanValidationError为文件不存在、读不了、不是UTF-8，或CSV写法不对。

返回类型：Iterator[list]。

源码：[`src/chronaxis/results/frame_edit_table.py:166`](../../../src/chronaxis/results/frame_edit_table.py#L166)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-header"></a>
### `_Reader.header`

读一个文件的表头。

```python
_Reader.header(path: Path) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件。|

#### 返回说明

各格文字（去掉首尾空白，去掉末尾的空格子）。

#### 异常说明

PlanValidationError见open_rows，或文件是空的。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_table.py:184`](../../../src/chronaxis/results/frame_edit_table.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-groups"></a>
### `_Reader.groups`

一个文件里取用的各组列。

```python
_Reader.groups(name: str, cells: list, wanted: 'set | None') -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。文件名；cells (list): 表头；wanted (set &#124; None): 要取的数值列表头，None表示全部。|
|`cells`|list|是|无|位置或关键字。cells (list): 表头|
|`wanted`|set &#124; None|是|无|位置或关键字。wanted (set &#124; None): 要取的数值列表头，None表示全部。|

#### 返回说明

[(数值列的表头, seconds在第几格, time在第几格或None, 数值在第几格), ...]，格从0数。

#### 异常说明

PlanValidationError为数值列前面没有紧跟着的seconds、seconds后面没有数值列、同一表头出现两次，或同一个文件里有的列有time、有的没有。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_table.py:193`](../../../src/chronaxis/results/frame_edit_table.py#L193)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-read"></a>
### `_Reader.read`

读一个文件里取用的各列，接到各列已有的行后面。

```python
_Reader.read(path: Path, groups: list, width: int) -> 'int | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件；groups (list): groups的结果；width (int): 表头有几格。|
|`groups`|list|是|无|位置或关键字。groups (list): groups的结果|
|`width`|int|是|无|位置或关键字。width (int): 表头有几格。|

#### 返回说明

“time减seconds”得到的起点（纳秒，自1970-01-01零点的当地日期时间）；没有time列或一行也没有时为None。

#### 异常说明

PlanValidationError为某一格写法不对、一列结束以后又有内容、点太多超出内存额度等，说明里写出文件、行与列。

返回类型：int &#124; None。

源码：[`src/chronaxis/results/frame_edit_table.py:226`](../../../src/chronaxis/results/frame_edit_table.py#L226)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-take"></a>
### `_Reader.take`

收下一列在一块里的行。

```python
_Reader.take(name: str, column: _Column, start: int, seconds: list, stamps: 'list | None', values: list, base: 'int | None') -> 'int | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。文件名；column (_Column): 这一列；start (int): 这一块的第一行是第几行；seconds (list): seconds各格的文字；|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。column (_Column): 这一列|
|`start`|int|是|无|位置或关键字。start (int): 这一块的第一行是第几行|
|`seconds`|list|是|无|位置或关键字。seconds (list): seconds各格的文字|
|`stamps`|list &#124; None|是|无|位置或关键字。time各格的文字，没有time列时为None；values (list): 数值列各格的文字；base (int &#124; None): 这个文件里已定下的起点。|
|`values`|list|是|无|位置或关键字。values (list): 数值列各格的文字|
|`base`|int &#124; None|是|无|位置或关键字。base (int &#124; None): 这个文件里已定下的起点。|

#### 返回说明

起点（第一次遇到time时由第一行定下）。

#### 异常说明

PlanValidationError见read。

返回类型：int &#124; None。

源码：[`src/chronaxis/results/frame_edit_table.py:252`](../../../src/chronaxis/results/frame_edit_table.py#L252)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-nanoseconds"></a>
### `_Reader.nanoseconds`

把seconds各格换成整数纳秒。

```python
_Reader.nanoseconds(cells: list, place: 'Callable[[int], str]') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。各格的文字，都不空；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

int64数组，与cells等长。

#### 异常说明

PlanValidationError为不是数、不是整数纳秒，或太大。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_table.py:290`](../../../src/chronaxis/results/frame_edit_table.py#L290)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-start_of"></a>
### `_Reader.start_of`

由time与seconds得到起点，并核对各行的起点相同。

```python
_Reader.start_of(cells: list, times: np.ndarray, base: 'int | None', place: 'Callable[[int], str]') -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。time各格的文字；times (np.ndarray): 同一行的seconds，int64纳秒；base (int &#124; None): 前面的行定下的起点；|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 同一行的seconds，int64纳秒|
|`base`|int &#124; None|是|无|位置或关键字。base (int &#124; None): 前面的行定下的起点|
|`place`|Callable[[int], str]|是|无|位置或关键字。给出第几格在文件里的位置，报错用。|

#### 返回说明

起点（纳秒，自1970-01-01零点的当地日期时间）。

#### 异常说明

PlanValidationError为time写法不对，或有一行与前面的行得到的起点不同。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_table.py:311`](../../../src/chronaxis/results/frame_edit_table.py#L311)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-numbers"></a>
### `_Reader.numbers`

把数值列各格换成数、空点与取值表文字。

```python
_Reader.numbers(column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`cells`|list|是|无|位置或关键字。cells (list): 各格的文字|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

(数乘以10的若干次方，int64或Python整数; 小数位数; 空点bool; 文字或字节串的序号int64，都不是的为-1)，数组都与cells等长。

#### 异常说明

PlanValidationError为既不是数、也不是这个信号的取值表文字，既是数又是文字而两种读法的码不同，文字对应几个码，数太大；或字节串写得不对、与数混写（见settle、byte_strings）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:338`](../../../src/chronaxis/results/frame_edit_table.py#L338)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-code_cells"></a>
### `_Reader.code_cells`

把写成十六进制、二进制文字的格换成十进制的码（CAN-TOOLS-04/B4）。

```python
_Reader.code_cells(column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`cells`|list|是|无|位置或关键字。cells (list): 各格的文字|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

(各格的文字, 换过的格的下标集合)；没有这种格时第一项就是原来的cells。

#### 异常说明

PlanValidationError为这一列的数不是原始码、乘数写成码、位数不够放，或这段文字又在choices里而两种读法的码不同。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:386`](../../../src/chronaxis/results/frame_edit_table.py#L386)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-settle"></a>
### `_Reader.settle`

定下一列是数还是字节串（由第一个有值的格决定），并核对后面的格没有改变写法。

```python
_Reader.settle(column: _Column, cells: list, place: 'Callable[[int], str]') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列；cells (list): 这一块各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`cells`|list|是|无|位置或关键字。cells (list): 这一块各格的文字|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

None（改column的first、strings、field）。

#### 异常说明

PlanValidationError为数与字节串混写，或这一列是数而signals里的位置缺少当作数要有的项（多于1个字节没写byte_order）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_table.py:419`](../../../src/chronaxis/results/frame_edit_table.py#L419)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-byte_strings"></a>
### `_Reader.byte_strings`

把字节串列的各格换成序号，核对写法与字节数。

```python
_Reader.byte_strings(column: _Column, cells: list, place: 'Callable[[int], str]') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列，strings为True；cells (list): 各格的文字；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`cells`|list|是|无|位置或关键字。cells (list): 各格的文字|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

与numbers相同，数都为0。

#### 异常说明

PlanValidationError为不是字节串、字节数与byte_count不符，或前面是字节串而这一格是数。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:445`](../../../src/chronaxis/results/frame_edit_table.py#L445)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-label"></a>
### `_Reader.label`

格子对上的取值表文字，写成取值表里原来的样子（可以带首尾空格）。

```python
_Reader.label(column: _Column, cell: str, found: list, index: int, place: 'Callable[[int], str]') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列；cell (str): 格子的文字；found (list): 对上的各项[(码, 原来的文字), ...]，至少一项；index (int): 第几格；|
|`cell`|str|是|无|位置或关键字。cell (str): 格子的文字|
|`found`|list|是|无|位置或关键字。found (list): 对上的各项[(码, 原来的文字), ...]，至少一项|
|`index`|int|是|无|位置或关键字。index (int): 第几格|
|`place`|Callable[[int], str]|是|无|位置或关键字。给出第几格在文件里的位置，报错用。|

#### 返回说明

(码, 原来的文字)。

#### 异常说明

PlanValidationError为去掉首尾空格（或按数值比）后几个码是同一段文字，不知道写哪一个。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:468`](../../../src/chronaxis/results/frame_edit_table.py#L468)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-either"></a>
### `_Reader.either`

既能读成数、又是取值表文字的一格：两种读法的码相同才能写。

```python
_Reader.either(column: _Column, cell: str, code: int, label: str, index: int, place: 'Callable[[int], str]') -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。这一列；cell (str): 格子的文字；code (int): 按文字读的码；label (str): 取值表里的文字，写法可以与格子不同（1.0与1）；|
|`cell`|str|是|无|位置或关键字。cell (str): 格子的文字|
|`code`|int|是|无|位置或关键字。code (int): 按文字读的码|
|`label`|str|是|无|位置或关键字。label (str): 取值表里的文字，写法可以与格子不同（1.0与1）|
|`index`|int|是|无|位置或关键字。第几格；place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|
|`place`|Callable[[int], str]|是|无|位置或关键字。place (Callable[[int], str]): 给出第几格在文件里的位置，报错用。|

#### 返回说明

'number'或'text'（见_Column.reading）。

#### 异常说明

PlanValidationError为两种读法的码不同，说明里写出各是什么码。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_table.py:481`](../../../src/chronaxis/results/frame_edit_table.py#L481)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-points"></a>
### `_Reader.points`

一列读完以后合成取值表。

```python
_Reader.points(column: _Column, item: dict, path: str, dated: bool, bases: dict) -> ValuePoints
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|[_Column](chronaxis.results.frame_edit_table.md#api-_Column)|是|无|位置或关键字。读完的一列；item (dict): 这一条改写；path (str): 它在配置里的位置；dated (bool): 有没有time列；|
|`item`|dict|是|无|位置或关键字。item (dict): 这一条改写|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`dated`|bool|是|无|位置或关键字。dated (bool): 有没有time列|
|`bases`|dict|是|无|位置或关键字。第几个文件（从0起）→read得到的起点，有time列时用。|

#### 返回说明

ValuePoints。

#### 异常说明

PlanValidationError为时刻倒退、同一时刻多于两行，或repeat、period与这一列的时间跨度不合。

返回类型：[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)。

源码：[`src/chronaxis/results/frame_edit_table.py:500`](../../../src/chronaxis/results/frame_edit_table.py#L500)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-check_order"></a>
### `_Reader.check_order`

核对一列的时刻不倒退、同一时刻最多两行。

```python
_Reader.check_order(points: ValuePoints) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。这一列。|

#### 返回说明

None。

#### 异常说明

PlanValidationError为不符合（写出文件、行、列）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_table.py:535`](../../../src/chronaxis/results/frame_edit_table.py#L535)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Reader-empty"></a>
### `_Reader.empty`

一张没有点的取值表，带着这条改写的选项。

```python
_Reader.empty(connect: str) -> ValuePoints
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`connect`|str|是|无|位置或关键字。点之间怎么连。|

#### 返回说明

ValuePoints。

#### 异常说明

无。

返回类型：[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)。

源码：[`src/chronaxis/results/frame_edit_table.py:549`](../../../src/chronaxis/results/frame_edit_table.py#L549)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_decimals"></a>
## `_decimals`

把一组十进制文字精确换成整数与统一的小数位数。

```python
_decimals(cells: list) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。各格的文字，都不空。|

### 返回说明

(数乘以10的digits次方，int64，放不进时为Python整数; digits; 第一个看不懂的格的下标，都看得懂时为None——这时前两项没有意义)。

### 异常说明

无。做法: 只含数字、小数点、负号的一批先换成双精度，再乘10的digits次方取整：结果小于2的51次方时，两步舍入合起来不到半个单位，取整一定得到写的那个数。带指数的、位数太多的逐个按十进制文字换算。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_table.py:556`](../../../src/chronaxis/results/frame_edit_table.py#L556)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_paths"></a>
## `_paths`

核对table：一个路径或路径的列表。

```python
_paths(value: object, base: Path, where: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里table的值；base (Path): 相对路径的基准目录；where (str): table在配置里的位置。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。base (Path): 相对路径的基准目录|
|`where`|str|是|无|位置或关键字。where (str): table在配置里的位置。|

### 返回说明

Path列表。

### 异常说明

PlanValidationError为不是文字或非空列表、同一个文件写了两次。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_table.py:587`](../../../src/chronaxis/results/frame_edit_table.py#L587)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_wanted"></a>
## `_wanted`

核对columns：要取的数值列表头都在表里。

```python
_wanted(value: object, available: list, where: str) -> 'set | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里columns的值，没写时为None；available (list): 各文件里的全部数值列表头；where (str): columns在配置里的位置。|
|`available`|list|是|无|位置或关键字。available (list): 各文件里的全部数值列表头|
|`where`|str|是|无|位置或关键字。where (str): columns在配置里的位置。|

### 返回说明

表头的集合；没写时为None（取全部）。

### 异常说明

PlanValidationError为不是非空的文字列表、写了两次，或表里没有（列出表里有的）。

返回类型：set &#124; None。

源码：[`src/chronaxis/results/frame_edit_table.py:604`](../../../src/chronaxis/results/frame_edit_table.py#L604)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_declared"></a>
## `_declared`

核对signals：按位定位的列的位置，写法与解码导出配置的signals相同，另可写choices（各码的文字，CAN-TOOLS-04/B2）。

```python
_declared(value: object, dbcs: 'DbcChannels', where: str) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里signals的值，没写时为None；dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道；where (str): signals在配置里的位置。|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道|
|`where`|str|是|无|位置或关键字。where (str): signals在配置里的位置。|

### 返回说明

名字→_Declared，按写的先后；没写时为空。

### 异常说明

PlanValidationError为不是非空列表、某项没有bits，或写法不对（见can_decode.bit_signal、frame_edit.with_choices）。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_table.py:625`](../../../src/chronaxis/results/frame_edit_table.py#L625)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_field_of"></a>
## `_field_of`

由数值列的表头查出它改哪个信号。

```python
_field_of(reader: _Reader, name: str, number: int, header: str, declared: dict, dbcs: 'DbcChannels', all_columns: bool) -> 'SignalField | _Declared'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|[_Reader](chronaxis.results.frame_edit_table.md#api-_Reader)|是|无|位置或关键字。用它报错；name (str): 文件名；number (int): 第几列（从1起）；header (str): 表头；declared (dict): 按位定位的列的声明；|
|`name`|str|是|无|位置或关键字。name (str): 文件名|
|`number`|int|是|无|位置或关键字。number (int): 第几列（从1起）|
|`header`|str|是|无|位置或关键字。header (str): 表头|
|`declared`|dict|是|无|位置或关键字。declared (dict): 按位定位的列的声明|
|`dbcs`|DbcChannels|是|无|位置或关键字。各通道的DBC；all_columns (bool): 是不是没写columns、取全部列（认不出表头时的改法不同）。|
|`all_columns`|bool|是|无|位置或关键字。all_columns (bool): 是不是没写columns、取全部列（认不出表头时的改法不同）。|

### 返回说明

DBC信号为SignalField，只有一种帧；按位定位的列为signals里的那一项。

### 异常说明

PlanValidationError为认不出表头、按位定位的列没有声明或与声明不符、通道没配DBC、DBC文件名不符、报文或信号不在DBC里、是多路选择信号。

返回类型：[SignalField](chronaxis.planning.frame_signals.md#api-SignalField) &#124; [_Declared](chronaxis.results.frame_edit_table.md#api-_Declared)。

源码：[`src/chronaxis/results/frame_edit_table.py:665`](../../../src/chronaxis/results/frame_edit_table.py#L665)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_table_edits"></a>
## `read_table_edits`

把一条写了table的改写读成几条改写，取用的每一列一条。

```python
read_table_edits(item: dict, path: str, ranges: tuple, dbcs: 'DbcChannels', base: Path, budget: 'ResourceBudget', when: 'tuple | None'=None) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写（键已核对过，没有field、value、raw、points）。|
|`path`|str|是|无|位置或关键字。它在配置里的位置，例如'$.outputs.can_frames.edits[0]'。|
|`ranges`|tuple|是|无|位置或关键字。它的时间段（can_convert_ranges.RangeRequest），对各列都生效。|
|`dbcs`|DbcChannels|是|无|位置或关键字。各通道的DBC。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对路径的基准目录（配置文件所在的目录）。|
|`budget`|ResourceBudget|是|无|位置或关键字。读出的点计入它的内存额度。|
|`when`|tuple &#124; None|否|None|位置或关键字。分析配置里的条件（见EditRequest.when），对各列都生效；没写时为None。|

### 返回说明

EditRequest列表，按列在表里第一次出现的先后。

### 异常说明

PlanValidationError为选项、文件、表头、某一格写法不对，写了values: physical而用到的列带raw标记，或点的值越界（见frame_edit_points.encode_points），说明里写出文件、行、列与改法。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_table.py:715`](../../../src/chronaxis/results/frame_edit_table.py#L715)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-271"></a>
### 第271行匿名函数

```python
lambda index: f'{name}, row {start + index}, column {column.header}'
```

|参数|含义|返回/异常|
|---|---|---|
|`index`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-522"></a>
### 第522行匿名函数

```python
lambda arrays, kind: np.concatenate(arrays) if arrays else np.zeros(0, dtype=kind)
```

|参数|含义|返回/异常|
|---|---|---|
|`arrays`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`kind`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
