# `chronaxis.results.decoded_csv`

解码后的值写成CSV（CAN-TOOLS-03/B2）：读帧、暂存、按行块写表、说明表<name>_signals.csv与记录；写成MF4时读帧、收尾与记录也在这里。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节，决定见Docs/Decisions/CAN-TOOLS-03.md第4至8、24至26项。

做什么: 一张表里每个信号固定占“seconds、数值”两列（datetime时另有time列，放在数值前面），第几行就是这个信号的第几次取值。
    读完之前不知道每列有多长，所以分两步写：
    1. 读：由直接导出的只读入口（DirectFrameExport.read_groups）按时间顺序成批取帧，截取时间段、筛选、分卷接续、改号与挪时间
       都与转换命令相同；frame_decoding把每组帧解成各信号的原始码，连同写出时刻追加进本次的暂存（每个信号一个时间文件、
       一个原始码文件，二进制，攒满一小块才写）。内存只与块的大小和信号个数有关。
    2. 写：先定出要不要分文件（行数超过Excel上限按时间段切，列数超过上限按信号分组），再按行块写每个文件：每次从各信号
       取出同一段取值，整批格式化后拼成行。
时间: seconds与转换写出ASC时行首的秒数相同——写出时刻减ASC日期行（日期行取范围内第一帧所属文件的日期，与转换相同；
    来源没有日期时日期行为0）；整微秒写6位小数，否则写9位。time是写出时刻本身（当地日期时间），写法同ASC日期行。
取值（决定第24项）: physical按十进制精确计算：系数、偏移按DBC里的十进制写法化成“整数÷10的若干次方”，用整数整批算出
    “原始码×系数＋偏移”再写成最短的小数（401.2，不是401.20000000000005；整数值不带小数点，如-100）。IEEE浮点信号写它
    本身的值（cantools“原始值×系数＋偏移”的浮点结果）的最短往返写法，整数值同样不带“.0”。choices写取值表文字（码不在表里时写
    物理值）；raw写原始码。字节串位置（超过8个字节，CAN-TOOLS-04/B3）三种都写成大写的十六进制字节，如04 05 06。
自动分文件（决定第8、26项）: 按时间段分时，任何一个信号在当前文件里写满上限，就在它下一次取值的时刻切开，这个时刻及以后的取值都进
    下一个文件；各时间段文件的表头相同，某一段里没有取值的信号留空列。按信号分组时按列的先后装，一个报文的信号在当前组剩下的位置
    放不下、而一个空组放得下时另起一组；比一整组还多时才拆开，接着往下装。两种都分时，各组共用同一组时间段。
    上限是内部参数（模块常量EXCEL_ROWS、EXCEL_COLUMNS，write_decoded的rows、columns参数），只给测试调小用，不是用户选项。
MF4（MF4-01/D1）: 不用暂存，边读边写（results.decoded_mf4）；读帧、截取、写出时刻、结果目录的收尾与CSV完全相同。
约束: 暂存与写到一半的文件都在结果目录里本次独占的暂存文件夹里，全部写完后逐个移进结果目录（不覆盖已有文件）；
    正常结束与失败时都删除暂存文件夹，失败时也删除已移入的本次文件。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[DecodeResult](chronaxis.can_decode.md#api-DecodeResult)、[DirectFrameExport](chronaxis.results.direct_frame_export.md#api-DirectFrameExport)、[FrameDecoder](chronaxis.results.frame_decoding.md#api-FrameDecoder)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[_Clock](chronaxis.results.direct_frame_export.md#api-_Clock)

## 对象导航

|对象|用途|
|---|---|
|[`SignalSpool`](#api-SignalSpool)|本次解码导出的暂存：每个信号一个时间文件（int64写出时刻）与一个原始码文件，按取值先后追加。|
|[`SignalSpool.__init__`](#api-SignalSpool-__init__)|建立空的暂存。|
|[`SignalSpool.take`](#api-SignalSpool-take)|收下一组信号的一段取值。|
|[`SignalSpool.add`](#api-SignalSpool-add)|追加一个信号的一段取值。|
|[`SignalSpool.flush`](#api-SignalSpool-flush)|把攒着的取值写进暂存文件。|
|[`SignalSpool.read`](#api-SignalSpool-read)|读一个信号第start至stop-1次取值（从0数）。|
|[`SignalSpool.times`](#api-SignalSpool-times)|读一个信号的全部取值时刻（定分文件的切点时用）。|
|[`_ratio`](#api-_ratio)|把DBC里的系数或偏移写成“整数÷10的k次方”。|
|[`ValueText`](#api-ValueText)|一个信号的原始码写成文字的办法（physical、choices、raw三种）。|
|[`ValueText.__init__`](#api-ValueText-__init__)|按位版式备好系数与偏移的整数形式和取值表文字。|
|[`ValueText.texts`](#api-ValueText-texts)|把一段原始码写成文字。|
|[`ValueText._decimal`](#api-ValueText-_decimal)|按十进制精确算出物理值并写成最短的小数（决定第24项）。|
|[`_float_texts`](#api-_float_texts)|把浮点数写成最短往返写法，整数值不带“.0”。|
|[`_cell`](#api-_cell)|按CSV规矩给一格文字加引号：含逗号、引号或换行时整格加双引号，引号写两遍。|
|[`seconds_texts`](#api-seconds_texts)|把秒数（纳秒整数）写成文字：整微秒写6位小数，否则写9位。|
|[`datetime_texts`](#api-datetime_texts)|把当地日期时间（纳秒整数，以1970-01-01零点为零）写成'2026-07-03 15:59:06.000000'，整微秒写6位小数，否则写9位。|
|[`column_groups`](#api-column_groups)|按信号分组（列数超过上限时）：一个信号的几列不拆开，同一报文的信号尽量同组（决定第26项）。|
|[`time_pieces`](#api-time_pieces)|按时间段分（行数超过上限时），定出各段的起点（决定第26项）。|
|[`_numbered`](#api-_numbered)|分了文件时的文件名：按时间段分的加_p序号，按信号分组的加_g序号，份数到10及以上时补零到同样位数（与{piece}相同）。|
|[`write_decoded`](#api-write_decoded)|读帧、解码、写出结果、HTML报告与记录（解码导出的执行部分）。CSV为数值表与<name>_signals.csv，MF4为一个<name>.mf4。|
|[`_write_csv`](#api-_write_csv)|在暂存文件夹里写出数值表与说明表。|
|[`chosen_columns`](#api-chosen_columns)|全部信号与其中取到过值的信号，按列的先后。|
|[`_own_directory`](#api-_own_directory)|在结果目录里建本次独占的暂存文件夹。|
|[`read_values`](#api-read_values)|按时间顺序读帧、解码，把各组信号的取值交给sink（CSV与MF4共用）。|
|[`_write_tables`](#api-_write_tables)|第二步：定出分文件的办法，按行块写各个数值表。|
|[`_padded`](#api-_padded)|把一列文字补成count行（短列下面留空）。|
|[`_lines`](#api-_lines)|把各列拼成CSV行。|
|[`_number`](#api-_number)|说明表里写DBC的数（系数、偏移、范围）：没有时为空，整数值的小数不带“.0”。|
|[`_write_signals`](#api-_write_signals)|写说明表<name>_signals.csv：每个信号一行（包括一次也没取到值的信号）。|
|[`common_details`](#api-common_details)|记录里CSV与MF4都有的内容（DecodeResult.details）。|
|[`_split_details`](#api-_split_details)|记录里各数值表与分文件的原因。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import datetime
from decimal import Decimal
from pathlib import Path
```

</details>

<a id="api-SignalSpool"></a>
## `SignalSpool`

本次解码导出的暂存：每个信号一个时间文件（int64写出时刻）与一个原始码文件，按取值先后追加。

状态: buffers为各信号尚未写进文件的取值（几段数组）；bytes为已写进暂存的字节数。用完由调用方删除整个文件夹。
take是FrameDecoder.decode的sink。

```python
SignalSpool(folder: Path) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('folder', 'buffers', 'numbers', 'bytes')|已写进暂存文件的字节数。|

源码：[`src/chronaxis/results/decoded_csv.py:42`](../../../src/chronaxis/results/decoded_csv.py#L42)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-__init__"></a>
### `SignalSpool.__init__`

建立空的暂存。

```python
SignalSpool.__init__(folder: Path) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次独占的空文件夹。|

#### 返回说明

None。

#### 异常说明

无（文件在第一次写时才建）。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:54`](../../../src/chronaxis/results/decoded_csv.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-take"></a>
### `SignalSpool.take`

收下一组信号的一段取值。

```python
SignalSpool.take(group: 'SignalSet', times: np.ndarray, values: list) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`group`|SignalSet|是|无|位置或关键字。同一种报文的一组信号；times (np.ndarray): 各帧的写出时刻（int64纳秒）；|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 各帧的写出时刻（int64纳秒）|
|`values`|list|是|无|位置或关键字。每个信号一项(原始码, 哪些帧取得到)，都取得到时后一项为None。|

#### 返回说明

None。

#### 异常说明

OSError为写暂存文件失败。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:61`](../../../src/chronaxis/results/decoded_csv.py#L61)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-add"></a>
### `SignalSpool.add`

追加一个信号的一段取值。

```python
SignalSpool.add(column: 'DecodedColumn', times: np.ndarray, codes: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn|是|无|位置或关键字。信号；times (np.ndarray): 写出时刻（int64，不减，且不早于这个信号已有的取值）；|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 写出时刻（int64，不减，且不早于这个信号已有的取值）|
|`codes`|np.ndarray|是|无|位置或关键字。原始码（column.dtype）。|

#### 返回说明

None。

#### 异常说明

OSError为写暂存文件失败。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:68`](../../../src/chronaxis/results/decoded_csv.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-flush"></a>
### `SignalSpool.flush`

把攒着的取值写进暂存文件。

```python
SignalSpool.flush(column: 'DecodedColumn | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn &#124; None|否|None|位置或关键字。只写这个信号；None表示全部。|

#### 返回说明

None。

#### 异常说明

OSError。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:83`](../../../src/chronaxis/results/decoded_csv.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-read"></a>
### `SignalSpool.read`

读一个信号第start至stop-1次取值（从0数）。

```python
SignalSpool.read(column: 'DecodedColumn', start: int, stop: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn|是|无|位置或关键字。信号；start (int): 起点（含）；stop (int): 终点（不含），不超过取值次数。|
|`start`|int|是|无|位置或关键字。start (int): 起点（含）|
|`stop`|int|是|无|位置或关键字。stop (int): 终点（不含），不超过取值次数。|

#### 返回说明

(写出时刻数组, 原始码数组)。

#### 异常说明

OSError为读暂存文件失败。调用前须已flush()。

返回类型：tuple。

源码：[`src/chronaxis/results/decoded_csv.py:97`](../../../src/chronaxis/results/decoded_csv.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalSpool-times"></a>
### `SignalSpool.times`

读一个信号的全部取值时刻（定分文件的切点时用）。

```python
SignalSpool.times(column: 'DecodedColumn') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn|是|无|位置或关键字。信号。|

#### 返回说明

int64数组。

#### 异常说明

OSError。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:108`](../../../src/chronaxis/results/decoded_csv.py#L108)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ratio"></a>
## `_ratio`

把DBC里的系数或偏移写成“整数÷10的k次方”。

```python
_ratio(value: 'int | float') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。cantools读出的系数或偏移（小数按最短往返写法，即DBC里的十进制写法）。|

### 返回说明

(整数, k)，k不小于0。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/decoded_csv.py:113`](../../../src/chronaxis/results/decoded_csv.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueText"></a>
## `ValueText`

一个信号的原始码写成文字的办法（physical、choices、raw三种）。

不变量: 物理值＝(原始码×scale_number＋offset_number)÷10的digits次方，按整数精确计算。

```python
ValueText(layout: 'SignalLayout', mode: str) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'mode', 'scale_number', 'offset_number', 'digits', 'labels')|码→加好引号的取值表文字；只在choices时有。|

源码：[`src/chronaxis/results/decoded_csv.py:126`](../../../src/chronaxis/results/decoded_csv.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueText-__init__"></a>
### `ValueText.__init__`

按位版式备好系数与偏移的整数形式和取值表文字。

```python
ValueText.__init__(layout: 'SignalLayout', mode: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；mode (str): 'physical'、'choices'或'raw'。|
|`mode`|str|是|无|位置或关键字。mode (str): 'physical'、'choices'或'raw'。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:139`](../../../src/chronaxis/results/decoded_csv.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueText-texts"></a>
### `ValueText.texts`

把一段原始码写成文字。

```python
ValueText.texts(codes: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`codes`|np.ndarray|是|无|位置或关键字。原始码（int64、uint64或float64；字节串为void类型）。|

#### 返回说明

文字数组（与codes等长）。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:158`](../../../src/chronaxis/results/decoded_csv.py#L158)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValueText-_decimal"></a>
### `ValueText._decimal`

按十进制精确算出物理值并写成最短的小数（决定第24项）。

```python
ValueText._decimal(codes: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`codes`|np.ndarray|是|无|位置或关键字。整数原始码。|

#### 返回说明

文字数组。

#### 异常说明

无。做法: 分子＝原始码×scale_number＋offset_number；放得进int64时整批用int64算，否则逐个用Python整数算（不会溢出）。再按digits位小数拆成整数部分与小数部分，去掉小数末尾的0；小数部分全为0时不写小数点。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:185`](../../../src/chronaxis/results/decoded_csv.py#L185)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_float_texts"></a>
## `_float_texts`

把浮点数写成最短往返写法，整数值不带“.0”。

```python
_float_texts(values: np.ndarray, single: bool=False) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。float64数组；single (bool): True时按单精度写（能按单精度原样读回的最短数字，如0.1）， False时按双精度写（如0.10000000149011612）。|
|`single`|bool|否|False|位置或关键字。single (bool): True时按单精度写（能按单精度原样读回的最短数字，如0.1），     False时按双精度写（如0.10000000149011612）。|

### 返回说明

文字数组。

### 异常说明

无。做法: 单精度用numpy的float32文字（与Python的repr同一规则：最短往返、太大太小时写指数）；双精度用repr。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:207`](../../../src/chronaxis/results/decoded_csv.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_cell"></a>
## `_cell`

按CSV规矩给一格文字加引号：含逗号、引号或换行时整格加双引号，引号写两遍。

```python
_cell(text: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。文字。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/decoded_csv.py:219`](../../../src/chronaxis/results/decoded_csv.py#L219)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-seconds_texts"></a>
## `seconds_texts`

把秒数（纳秒整数）写成文字：整微秒写6位小数，否则写9位。

```python
seconds_texts(values: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。int64纳秒。|

### 返回说明

文字数组，例如'0.250000'、'1.000000001'。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:226`](../../../src/chronaxis/results/decoded_csv.py#L226)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-datetime_texts"></a>
## `datetime_texts`

把当地日期时间（纳秒整数，以1970-01-01零点为零）写成'2026-07-03 15:59:06.000000'，整微秒写6位小数，否则写9位。

```python
datetime_texts(values: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。int64纳秒。|

### 返回说明

文字数组。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/decoded_csv.py:240`](../../../src/chronaxis/results/decoded_csv.py#L240)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-column_groups"></a>
## `column_groups`

按信号分组（列数超过上限时）：一个信号的几列不拆开，同一报文的信号尽量同组（决定第26项）。

```python
column_groups(columns: list, width: int, limit: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|list|是|无|位置或关键字。有取值的信号，已按列的先后排好；width (int): 每个信号占几列（2或3）；limit (int): 一个文件最多几列。|
|`width`|int|是|无|位置或关键字。width (int): 每个信号占几列（2或3）|
|`limit`|int|是|无|位置或关键字。limit (int): 一个文件最多几列。|

### 返回说明

组的列表，每组是信号的列表；没超过上限时只有一组。

### 异常说明

ValueError为一个信号的几列都放不进一个文件（上限小于width）。做法: 按列的先后装；一个报文的信号在当前组剩下的位置放不下、而一个空组放得下时另起一组；比一整组还多时才拆开，接着往下装。

返回类型：list。

源码：[`src/chronaxis/results/decoded_csv.py:251`](../../../src/chronaxis/results/decoded_csv.py#L251)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_pieces"></a>
## `time_pieces`

按时间段分（行数超过上限时），定出各段的起点（决定第26项）。

```python
time_pieces(columns: list, spool: SignalSpool, limit: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|list|是|无|位置或关键字。有取值的信号；spool (SignalSpool): 暂存（读各信号的取值时刻）；limit (int): 一个文件最多几行数据。|
|`spool`|[SignalSpool](chronaxis.results.decoded_csv.md#api-SignalSpool)|是|无|位置或关键字。spool (SignalSpool): 暂存（读各信号的取值时刻）|
|`limit`|int|是|无|位置或关键字。limit (int): 一个文件最多几行数据。|

### 返回说明

各段的起点（写出时刻纳秒）列表，第一段的起点为None（从头开始）；没超过上限时为[None]。

### 异常说明

OSError为读暂存失败。做法: 从当前段的起点往后，任何一个信号在这一段里的取值多于limit次时，就在它第limit+1次取值的时刻切开（取所有信号里最早的这个时刻）；这个时刻及以后的取值都进下一段，同一时刻的取值总在同一段。一个信号在同一时刻的取值多于limit次时无法切开，这些取值留在同一段。

返回类型：list。

源码：[`src/chronaxis/results/decoded_csv.py:286`](../../../src/chronaxis/results/decoded_csv.py#L286)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_numbered"></a>
## `_numbered`

分了文件时的文件名：按时间段分的加_p序号，按信号分组的加_g序号，份数到10及以上时补零到同样位数（与{piece}相同）。

```python
_numbered(name: str, pieces: int, piece: int, groups: int, group: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。用户的名字；pieces (int): 时间段数；piece (int): 第几段（从1起）；groups (int): 组数；group (int): 第几组（从1起）。|
|`pieces`|int|是|无|位置或关键字。pieces (int): 时间段数|
|`piece`|int|是|无|位置或关键字。piece (int): 第几段（从1起）|
|`groups`|int|是|无|位置或关键字。groups (int): 组数|
|`group`|int|是|无|位置或关键字。group (int): 第几组（从1起）。|

### 返回说明

文件名（带.csv）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/decoded_csv.py:317`](../../../src/chronaxis/results/decoded_csv.py#L317)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_decoded"></a>
## `write_decoded`

读帧、解码、写出结果、HTML报告与记录（解码导出的执行部分）。CSV为数值表与<name>_signals.csv，MF4为一个<name>.mf4。

```python
write_decoded(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str, pairs: list, check_cancel: 'Callable[[], None] | None', *, rows: 'int | None'=None, columns: 'int | None'=None, clock: 'TaskClock | None'=None) -> 'DecodeResult'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|can_decode._Request|是|无|位置或关键字。整理后的请求（结果目录、DBC、要导出的信号与写法、原样输入）；|
|`plan`|AnalysisPlan|是|无|位置或关键字。已定下文件接法的只读计划；|
|`direct`|DirectFrameSource|是|无|位置或关键字。要读的各文件声明与接法；|
|`segment`|Segment|是|无|位置或关键字。截取的时间段（can_convert_ranges.Segment；不截取时两端为None）；|
|`name`|str|是|无|位置或关键字。输出文件名（不带扩展名）；|
|`pairs`|list|是|无|位置或关键字。交叠或挪动超过1秒的相邻文件（运行开始规则记下的）；|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。取消回调；|
|`rows`|int &#124; None|否|None|仅关键字。一个文件最多几行数据，None时为EXCEL_ROWS（只给测试调小用）；|
|`columns`|int &#124; None|否|None|仅关键字。一个文件最多几列，None时为EXCEL_COLUMNS（只给测试调小用）；|
|`clock`|TaskClock &#124; None|否|None|仅关键字。从解码开始时计时的report.common.TaskClock；None表示不写HTML报告（HTML-REPORT-01）。|

### 返回说明

can_decode.DecodeResult。

### 异常说明

PlanValidationError为要写日期时间而来源没有日期；ValueError为截取的时间段或筛选后一帧都没有、选中的信号一次都没取到值、写出时间倒退、来源内容不在直接读取支持的范围内；OSError为读写失败；取消回调的异常原样传出。任何异常传出前，暂存文件夹与已移入结果目录的本次文件都已删除。

返回类型：[DecodeResult](chronaxis.can_decode.md#api-DecodeResult)。

源码：[`src/chronaxis/results/decoded_csv.py:331`](../../../src/chronaxis/results/decoded_csv.py#L331)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_write_csv"></a>
## `_write_csv`

在暂存文件夹里写出数值表与说明表。

```python
_write_csv(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str, pairs: list, check_cancel: 'Callable[[], None] | None', folder: Path, created: datetime, rows: int, columns: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|can_decode._Request|是|无|位置或关键字。核对过的解码请求；plan (AnalysisPlan): 只含这个来源的计划；direct (DirectFrameSource): 报文来源；|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan (AnalysisPlan): 只含这个来源的计划|
|`direct`|DirectFrameSource|是|无|位置或关键字。direct (DirectFrameSource): 报文来源|
|`segment`|Segment|是|无|位置或关键字。要写的时间段；name (str): 输出文件名，不含扩展名；pairs (list): 交叠或挪动超过1秒的相邻文件；|
|`name`|str|是|无|位置或关键字。name (str): 输出文件名，不含扩展名|
|`pairs`|list|是|无|位置或关键字。pairs (list): 交叠或挪动超过1秒的相邻文件|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。取消检查；细节都见write_decoded；folder (Path): 本次的暂存文件夹；|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。folder (Path): 本次的暂存文件夹|
|`created`|datetime|是|无|位置或关键字。开始时间；rows (int): 一个文件最多几行数据；columns (int): 一个文件最多几列。|
|`rows`|int|是|无|位置或关键字。rows (int): 一个文件最多几行数据|
|`columns`|int|是|无|位置或关键字。columns (int): 一个文件最多几列。|

### 返回说明

(各数值表的文件名, 说明表的文件名, 记录的内容, 全部信号的DecodedColumn，按列的先后)。

### 异常说明

见write_decoded。

返回类型：tuple。

源码：[`src/chronaxis/results/decoded_csv.py:401`](../../../src/chronaxis/results/decoded_csv.py#L401)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-chosen_columns"></a>
## `chosen_columns`

全部信号与其中取到过值的信号，按列的先后。

```python
chosen_columns(decoder: 'FrameDecoder') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`decoder`|[FrameDecoder](chronaxis.results.frame_decoding.md#api-FrameDecoder)|是|无|位置或关键字。已读完的解码器。|

### 返回说明

(全部DecodedColumn, 取到过值的DecodedColumn)。

### 异常说明

ValueError为一个信号都没取到值。

返回类型：tuple。

源码：[`src/chronaxis/results/decoded_csv.py:425`](../../../src/chronaxis/results/decoded_csv.py#L425)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_own_directory"></a>
## `_own_directory`

在结果目录里建本次独占的暂存文件夹。

```python
_own_directory(output: Path, suffix: str) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录；suffix (str): 本次时间后缀。|
|`suffix`|str|是|无|位置或关键字。suffix (str): 本次时间后缀。|

### 返回说明

新建的文件夹。

### 异常说明

OSError为建不了。同名已存在时加序号再试，不复用别人的文件夹。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/results/decoded_csv.py:437`](../../../src/chronaxis/results/decoded_csv.py#L437)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_values"></a>
## `read_values`

按时间顺序读帧、解码，把各组信号的取值交给sink（CSV与MF4共用）。

```python
read_values(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', pairs: list, sink: 'Callable', check_cancel: 'Callable[[], None] | None', *, budget: 'ResourceBudget | None'=None, begin: 'Callable | None'=None) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|can_decode._Request|是|无|位置或关键字。请求；plan (AnalysisPlan): 只读计划；direct (DirectFrameSource): 要读的文件；|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan (AnalysisPlan): 只读计划|
|`direct`|DirectFrameSource|是|无|位置或关键字。direct (DirectFrameSource): 要读的文件|
|`segment`|Segment|是|无|位置或关键字。截取的时间段；pairs (list): 交叠或挪动超过1秒的相邻文件；sink (Callable): 见FrameDecoder.decode；|
|`pairs`|list|是|无|位置或关键字。pairs (list): 交叠或挪动超过1秒的相邻文件|
|`sink`|Callable|是|无|位置或关键字。sink (Callable): 见FrameDecoder.decode；begin (Callable &#124; None): begin(日期行或None, 时差)，段内第一帧读到之后、第一次交给sink之前调用一次（时差见MF4Output.finish的zone）。|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。取消回调；budget (ResourceBudget &#124; None): 内存与磁盘额度，None时按计划新建；|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget) &#124; None|否|None|仅关键字。budget (ResourceBudget &#124; None): 内存与磁盘额度，None时按计划新建|
|`begin`|Callable &#124; None|否|None|仅关键字。begin(日期行或None, 时差)，段内第一帧读到之后、第一次交给sink之前调用一次（时差见MF4Output.finish的zone）。|

### 返回说明

{'decoder': FrameDecoder, 'base': 秒数的零点（ASC日期行，纳秒；没有日期时为0）, 'dated': 是否有日期, 'date_line_ns': 日期行或None, 'observed': (最早, 最晚)分析时间, 'notes': 文件接法与通道的说明, 'states': 各文件的通道记录}。

### 异常说明

见write_decoded。做法: 与比对命令读帧的办法相同（direct_frame_export.read_groups）；每组帧先按组内先后排好、按截取段去掉段外的帧，再用与转换写ASC相同的写出时钟（_Clock）算出写出时刻。

返回类型：dict。

源码：[`src/chronaxis/results/decoded_csv.py:450`](../../../src/chronaxis/results/decoded_csv.py#L450)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_write_tables"></a>
## `_write_tables`

第二步：定出分文件的办法，按行块写各个数值表。

```python
_write_tables(request: 'can_decode._Request', name: str, present: list, spool: SignalSpool, base: int, folder: Path, rows: int, columns: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|can_decode._Request|是|无|位置或关键字。请求（values、datetime）；name (str): 输出文件名；present (list): 有取值的信号（按列的先后）；|
|`name`|str|是|无|位置或关键字。name (str): 输出文件名|
|`present`|list|是|无|位置或关键字。present (list): 有取值的信号（按列的先后）|
|`spool`|[SignalSpool](chronaxis.results.decoded_csv.md#api-SignalSpool)|是|无|位置或关键字。暂存；base (int): 秒数的零点（纳秒）；folder (Path): 写到这个暂存文件夹；rows (int): 每个文件最多几行数据；|
|`base`|int|是|无|位置或关键字。base (int): 秒数的零点（纳秒）|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。folder (Path): 写到这个暂存文件夹|
|`rows`|int|是|无|位置或关键字。rows (int): 每个文件最多几行数据|
|`columns`|int|是|无|位置或关键字。每个文件最多几列。|

### 返回说明

各文件的记录：[{'file', 'rows', 'columns', 'bytes', 'first_ns', 'last_ns', 'piece', 'group'}, ...]，按文件名排序。

### 异常说明

OSError为读写失败；ValueError为上限小于一个信号的列数。

### 副作用说明

给每个信号填上所在的文件（DecodedColumn.files）。

返回类型：list。

源码：[`src/chronaxis/results/decoded_csv.py:555`](../../../src/chronaxis/results/decoded_csv.py#L555)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_padded"></a>
## `_padded`

把一列文字补成count行（短列下面留空）。

```python
_padded(part: np.ndarray, count: int) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`part`|np.ndarray|是|无|位置或关键字。这一段的文字；count (int): 这个行块的行数。|
|`count`|int|是|无|位置或关键字。count (int): 这个行块的行数。|

### 返回说明

长count的文字列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/decoded_csv.py:612`](../../../src/chronaxis/results/decoded_csv.py#L612)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_lines"></a>
## `_lines`

把各列拼成CSV行。

```python
_lines(cells: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。各列的文字列表，等长。|

### 返回说明

以换行结尾的多行文字。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/decoded_csv.py:619`](../../../src/chronaxis/results/decoded_csv.py#L619)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_number"></a>
## `_number`

说明表里写DBC的数（系数、偏移、范围）：没有时为空，整数值的小数不带“.0”。

```python
_number(value: 'int | float | None') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float &#124; None|是|无|位置或关键字。DBC里的系数、偏移、最小值或最大值；None表示DBC没写。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/decoded_csv.py:624`](../../../src/chronaxis/results/decoded_csv.py#L624)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_write_signals"></a>
## `_write_signals`

写说明表<name>_signals.csv：每个信号一行（包括一次也没取到值的信号）。

```python
_write_signals(path: Path, columns: list) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件路径（暂存文件夹里）；columns (list): 全部信号，按列的先后。|
|`columns`|list|是|无|位置或关键字。columns (list): 全部信号，按列的先后。|

### 返回说明

None。

### 异常说明

OSError。列: column（表头里的名字）、channel、message、frame_id、signal、dbc（位段写bits）、unit、factor、offset、minimum、maximum、value_table（按码从小到大，如0=Idle;1=Charging）、value_count、file（所在的文件，几个时用分号隔开；没有取值时为空）。字节串位置的factor、offset、minimum、maximum、value_table留空。

返回类型：None。

源码：[`src/chronaxis/results/decoded_csv.py:635`](../../../src/chronaxis/results/decoded_csv.py#L635)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-common_details"></a>
## `common_details`

记录里CSV与MF4都有的内容（DecodeResult.details）。

```python
common_details(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', reading: dict, listed: list, created: datetime) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|can_decode._Request|是|无|位置或关键字。请求；plan (AnalysisPlan): 只读计划；direct (DirectFrameSource): 要读的文件；|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan (AnalysisPlan): 只读计划|
|`direct`|DirectFrameSource|是|无|位置或关键字。direct (DirectFrameSource): 要读的文件|
|`segment`|Segment|是|无|位置或关键字。截取的时间段；reading (dict): read_values的结果；listed (list): 全部信号；created (datetime): 开始时间。|
|`reading`|dict|是|无|位置或关键字。reading (dict): read_values的结果|
|`listed`|list|是|无|位置或关键字。listed (list): 全部信号|
|`created`|datetime|是|无|位置或关键字。created (datetime): 开始时间。|

### 返回说明

dict（字段见can_decode.DecodeResult.details）。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/decoded_csv.py:659`](../../../src/chronaxis/results/decoded_csv.py#L659)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_split_details"></a>
## `_split_details`

记录里各数值表与分文件的原因。

```python
_split_details(tables: list, rows: int, columns: int) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tables`|list|是|无|位置或关键字。各数值表的记录；rows (int): 每个文件最多几行；columns (int): 每个文件最多几列。|
|`rows`|int|是|无|位置或关键字。rows (int): 每个文件最多几行|
|`columns`|int|是|无|位置或关键字。columns (int): 每个文件最多几列。|

### 返回说明

{'tables': ..., 'split': 没分文件时为None}。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/decoded_csv.py:692`](../../../src/chronaxis/results/decoded_csv.py#L692)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-430"></a>
### 第430行匿名函数

```python
lambda item: item.order
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-609"></a>
### 第609行匿名函数

```python
lambda item: item['file']
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
