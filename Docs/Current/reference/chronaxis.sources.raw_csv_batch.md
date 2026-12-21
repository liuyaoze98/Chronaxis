# `chronaxis.sources.raw_csv_batch`

原始报文CSV的整批解析：把一块文本按数组运算切成行和列，一次读出常见写法的整批报文（FIX-CSV-01）。

要解决的问题：原读取逐行用标准库解析、逐字段用正则核对，每帧约58微秒；十个真实文件（935万帧）只分析要545秒。
这里把同样的核对改成对整块字节做数组运算，常见写法的行不再逐行处理。

输入：CSVBatchPlan（由来源声明与已绑定表头的列位置得到，说明每个字段在第几列、按什么规则读）和一块以换行结尾的字节。
输出：CSVBlock——每一行的起止位置；哪些行“整批读通”（fast）；整批读通的行的时间、通道、ID、帧格式、方向、DLC与数据。

整批读通的含义：这一行的每个用到的字段都符合一种规范写法，按本模块读出的值与原逐行解析（BoundCANCSVLayout.map_row、
CSVClock.parse、_csv_frame）读出的值相同。只要有一处拿不准——多余的空白、引号、控制字符、没有登记的文字、
远程帧/错误帧/CAN FD帧、长度与数据对不上、时间比纳秒更细——这一行就不算读通，由调用方交给原逐行解析，
由它交出记录或报出原来的错误。所以“哪些行算一帧、报什么错”不由本模块决定。

整个文件不适合整批解析时（时间是ISO文本、时间/ID/数据来自固定值、分隔符是字母数字等），CSVBatchPlan.build返回None，
调用方整文件走原逐行解析。一块里出现双引号时（字段可能跨行），CSVBlock.has_quote为True，调用方从这一块起改回逐行。

规范写法（strip为True时先去掉两端的空格；strip为False时两端不能有空格）:
- 时间：numeric为“整数[.小数]”，小数位不超过单位到纳秒的位数（不发生舍入）；clock为“时:分:秒[.1至9位小数]”；
  clock-ms-us-v1为“时:分:秒.毫秒.微秒”，毫秒、微秒各1至3位。
- ID：十六进制（可带0x）或十进制，按来源声明的进制；自动进制时0x开头为十六进制、纯数字为十进制（0b开头交原解析）。
- 通道：十进制。长度与DLC：按声明的进制，十六进制可带0x。
- 数据：spaced为两位十六进制的字节、之间一个空格；contiguous为连续的两位十六进制；最多8个字节。
- 方向、帧格式、帧类型等文字字段：与value_map的某个键逐字节相同；没有value_map时与原解析认得的常用文字相同
  （rx/tx/true/false/接收/发送、data/remote/error/数据帧/远程帧/错误帧，英文只认全小写、全大写、首字母大写三种写法）。
- 只认经典数据帧：帧类型为data，不是CAN FD，BRS/ESI为False，标准帧ID不超过0x7ff，DLC与数据字节数相符（DLC 9至15对应8字节）。
- 非ASCII字节只能出现在上面逐字节比对过的文字字段里；别处出现的（可能是编码错误）交原解析。

只解析用得到的行（PERF-ROUND3-01/G4）：scan_csv_block给了selected（调用方只用得到的报文ID）时，先对全部行只读ID，
ID读得出又不在selected里的行不再解析其余字段，也不再核对写法；其余的行照上面的规则完整解析。真实文件里用得到的报文
通常只占百分之几，这样一块的解析时间约减到三分之一。

本模块不读文件、不保存状态，scan_csv_block可以在线程里对不同的块同时调用。时间先后、跨午夜、行号与计数由调用方处理。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_variants`](#api-_variants)|列出一个常用文字的几种大小写写法。|
|[`_table`](#api-_table)|为一个文字字段建立“字节→值”的对照表。|
|[`_fixed_value`](#api-_fixed_value)|取一个固定值字段经映射后的值。|
|[`CSVBatchUnavailable`](#api-CSVBatchUnavailable)|这个来源或这一块不能整批解析（来源不适合、内存预算不够、出现双引号、一行过长）；要全部帧字段的调用方据此改走逐条读取。|
|[`CSVBatchPlan`](#api-CSVBatchPlan)|一个CSV来源整批解析的做法：每个字段在第几列、按什么规则读。由build()建立，建立后不变。|
|[`CSVBatchPlan.build`](#api-CSVBatchPlan-build)|由来源声明与已绑定的列位置建立整批解析的做法。|
|[`CSVBlock`](#api-CSVBlock)|一块CSV文本整批处理后的结果。各数组与行一一对应（count行）。|
|[`scan_csv_block`](#api-scan_csv_block)|整批处理一块CSV文本。|
|[`scan_csv_block.quality`](#api-scan_csv_block-quality)|按行统计控制字符（行尾的回车、换行、作分隔符的制表符除外）与非ASCII字节。|
|[`scan_csv_block.fields`](#api-scan_csv_block-fields)|解析一批行的各个字段。|
|[`scan_csv_block.fields.cell`](#api-scan_csv_block-fields-cell)|取每行第position列的单元格。|
|[`scan_csv_block.fields.at`](#api-scan_csv_block-fields-at)|取每个单元格第offset个字节。|
|[`scan_csv_block.fields.decimal`](#api-scan_csv_block-fields-decimal)|读一批十进制数。|
|[`scan_csv_block.fields.hexadecimal`](#api-scan_csv_block-fields-hexadecimal)|读一批十六进制数。|
|[`scan_csv_block.fields.number`](#api-scan_csv_block-fields-number)|按声明的进制读一批非负整数（规则同原读取器的_uint）。|
|[`scan_csv_block.fields.word`](#api-scan_csv_block-fields-word)|把一批文字单元格与对照表逐字节比对。|
|[`scan_csv_block.fields.flag`](#api-scan_csv_block-fields-flag)|读一个布尔字段。|
|[`scan_csv_block.spread`](#api-scan_csv_block-spread)|把只在rows上算出的一列放回全部行的位置，其余行填fill。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .raw_csv_layout import BOOL_FIELDS
```

</details>

<a id="api-_variants"></a>
## `_variants`

列出一个常用文字的几种大小写写法。

```python
_variants(word: str) -> set
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`word`|str|是|无|位置或关键字。word为全小写的文字。|

### 返回说明

写法的集合。

### 异常说明

无。两个字母的词列全四种大小写组合（Rx、rX都常见）；更长的英文词只列全小写、全大写、首字母大写。

返回类型：set。

源码：[`src/chronaxis/sources/raw_csv_batch.py:57`](../../../src/chronaxis/sources/raw_csv_batch.py#L57)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_table"></a>
## `_table`

为一个文字字段建立“字节→值”的对照表。

```python
_table(name: str, mapping: 'ColumnMapping', codec: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为规范字段名|
|`mapping`|ColumnMapping|是|无|位置或关键字。mapping为ColumnMapping（取自某一列）|
|`codec`|str|是|无|位置或关键字。codec为文件编码的规范名。|

### 返回说明

[(键的字节, 值, 其中非ASCII字节数)]，键不重复。

### 异常说明

无；不能用该编码写出的键不会出现在文件里，直接略去。有value_map时只认它的键（原解析也是逐字符严格相等）；没有时认原解析认得的常用文字。

返回类型：list。

源码：[`src/chronaxis/sources/raw_csv_batch.py:67`](../../../src/chronaxis/sources/raw_csv_batch.py#L67)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_fixed_value"></a>
## `_fixed_value`

取一个固定值字段经映射后的值。

```python
_fixed_value(name: str, mapping: 'ColumnMapping')
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为规范字段名|
|`mapping`|ColumnMapping|是|无|位置或关键字。mapping为ColumnMapping（fixed）。|

### 返回说明

映射后的值。

### 异常说明

无。布局构造时已经核对过固定值能映射成合法的值，这里按同样的规则再取一次。

源码：[`src/chronaxis/sources/raw_csv_batch.py:89`](../../../src/chronaxis/sources/raw_csv_batch.py#L89)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVBatchUnavailable"></a>
## `CSVBatchUnavailable`

这个来源或这一块不能整批解析（来源不适合、内存预算不够、出现双引号、一行过长）；要全部帧字段的调用方据此改走逐条读取。

```python
class CSVBatchUnavailable(Exception)
```

继承关系：Exception。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/sources/raw_csv_batch.py:97`](../../../src/chronaxis/sources/raw_csv_batch.py#L97)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVBatchPlan"></a>
## `CSVBatchPlan`

一个CSV来源整批解析的做法：每个字段在第几列、按什么规则读。由build()建立，建立后不变。

位置都是从0开始的列号。time、identifier、data为(列号, 是否去空格)。
channel为('fixed', 0基通道)或('column', 列号, 是否去空格)。
flags按字段名给出：('absent',)表示布局没有这个字段；('fixed', 值)；('column', 列号, 是否去空格, 对照表)。
kind为('fixed', 'data')或('column', 列号, 是否去空格, 对照表)。
code、length为('absent',)、('fixed', 整数)或('column', 列号, 是否去空格)。
needs_flags为True表示帧格式或CAN FD标志缺列，要由调用方按（通道，ID）向绑定查询。

```python
class CSVBatchPlan
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('delimiter', 'width', 'time', 'time_format', 'unit_digits', 'identifier', 'id_base', 'data', 'contiguous', 'channel', 'channel_origin', 'flags', 'kind', 'code', 'length', 'length_base', 'needs_flags')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/sources/raw_csv_batch.py:101`](../../../src/chronaxis/sources/raw_csv_batch.py#L101)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVBatchPlan-build"></a>
### `CSVBatchPlan.build`

由来源声明与已绑定的列位置建立整批解析的做法。

```python
CSVBatchPlan.build(spec: 'CANCSVSpec', bound: 'BoundCANCSVLayout', uint: 'Callable[..., int]') -> 'CSVBatchPlan | None'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|CANCSVSpec|是|无|位置或关键字。spec为CANCSVSpec|
|`bound`|BoundCANCSVLayout|是|无|位置或关键字。bound为BoundCANCSVLayout|
|`uint`|Callable[..., int]|是|无|位置或关键字。uint为原读取器解析非负整数的函数（raw_csv._uint），     用来按完全相同的规则换算固定值。|

#### 返回说明

CSVBatchPlan；这个来源不适合整批解析时返回None（调用方整文件走原逐行解析）。

#### 异常说明

无。

返回类型：[CSVBatchPlan](chronaxis.sources.raw_csv_batch.md#api-CSVBatchPlan) &#124; None。

源码：[`src/chronaxis/sources/raw_csv_batch.py:116`](../../../src/chronaxis/sources/raw_csv_batch.py#L116)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-CSVBlock"></a>
## `CSVBlock`

一块CSV文本整批处理后的结果。各数组与行一一对应（count行）。

raw为这一块的字节；start为每行第一个字节的位置，newline为每行换行符的位置。has_quote为True时块里有双引号，
其余数组都没有计算。fast为这一行是否整批读通；下面各数组只在fast为True的行上有意义：
stamp为时间（numeric为换成纳秒后的值，日内格式为当天的纳秒；都还没有加跨日与配置的偏移）；
identifier为报文ID；channel为0基通道；extended为帧格式（1扩展、0标准、-1表示缺列要查绑定）；
rx为方向（1接收、0发送、-1表示布局没有方向）；dlc为记录里的DLC（有DLC列时是它的编码，否则是数据字节数）；
size为数据字节数；data形状为(count, 8)，没有用到的字节为0。
time_begin、time_length为时间单元格（未去空格）在raw里的位置，取时间原文用。
skip_ok为这一行是否可以只凭ID就跳过（按ID跳行的入口用）：整批读通，或者整行是干净的ASCII且ID读得出。
id_ok为ID是否读得出（skip_ok为True而fast为False的行，identifier也有意义）。
rows为None，或“只解析用得到的行”时实际完整解析了的块内行号（升序）；其余的行除identifier、id_ok、skip_ok外没有意义。

```python
class CSVBlock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('raw', 'count', 'start', 'newline', 'has_quote', 'fast', 'skip_ok', 'id_ok', 'stamp', 'identifier', 'channel', 'extended', 'rx', 'dlc', 'size', 'data', 'time_begin', 'time_length', 'rows')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/sources/raw_csv_batch.py:190`](../../../src/chronaxis/sources/raw_csv_batch.py#L190)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block"></a>
## `scan_csv_block`

整批处理一块CSV文本。

```python
scan_csv_block(plan: CSVBatchPlan, raw: bytes, selected: 'np.ndarray | None'=None, edges: bool=False) -> CSVBlock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[CSVBatchPlan](chronaxis.sources.raw_csv_batch.md#api-CSVBatchPlan)|是|无|位置或关键字。plan为CSVBatchPlan|
|`raw`|bytes|是|无|位置或关键字。raw为bytes，须以换行符结尾（调用方按行切块），其中不含表头与要跳过的行|
|`selected`|np.ndarray &#124; None|否|None|位置或关键字。selected为None，或调用方只用得到的报文ID（升序int64数组，PERF-ROUND3-01/G4）；edges为True时这一块的第一行与最后一行也完整解析（调用方靠它们统计来源的首末时间），只在给了selected时有意义。|
|`edges`|bool|否|False|位置或关键字。edges为True时这一块的第一行与最后一行也完整解析（调用方靠它们统计来源的首末时间），只在给了selected时有意义。|

### 返回说明

CSVBlock。

### 异常说明

无；任何不完全符合规范写法的行只是fast为False，由调用方交原逐行解析。给了selected时分两步：先对全部行只读报文ID；ID读得出、又不在selected里的行就此跳过，不再解析也不再核对它的时间、通道、数据、长度和其余单元格（其中的写法错误不再发现）；其余的行——ID在selected里的、ID读不出的、以及edges要的首末行——照常解析并核对全部字段，行号记在rows里。被跳过的行在返回的各数组里除identifier、id_ok、skip_ok外没有意义。分隔符可能是多字节字符的后一个字节时（如竖线）不这样做，全部行完整解析，rows为None。

返回类型：[CSVBlock](chronaxis.sources.raw_csv_batch.md#api-CSVBlock)。

源码：[`src/chronaxis/sources/raw_csv_batch.py:209`](../../../src/chronaxis/sources/raw_csv_batch.py#L209)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-quality"></a>
### `scan_csv_block.quality`

按行统计控制字符（行尾的回车、换行、作分隔符的制表符除外）与非ASCII字节。

```python
scan_csv_block.quality(rows: 'np.ndarray | None') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray &#124; None|是|无|位置或关键字。rows为None（全部行），或块内行号数组（只看这些行，其余行的字节不读）。|

#### 返回说明

(这一行是否干净的bool数组, 各行非ASCII字节数的int32数组)，与rows等长；rows为None时与全部行等长。

#### 异常说明

无。干净指没有控制字符、长度不到一条记录的上限、单元格不超过4096个。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:247`](../../../src/chronaxis/sources/raw_csv_batch.py#L247)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields"></a>
### `scan_csv_block.fields`

解析一批行的各个字段。

```python
scan_csv_block.fields(start: np.ndarray, stop: np.ndarray, first: np.ndarray, cells: np.ndarray, clean: 'np.ndarray | None', only_id: bool) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|np.ndarray|是|无|位置或关键字。start为这批行各自的行首位置（可以是全部行，也可以是其中一部分）|
|`stop`|np.ndarray|是|无|位置或关键字。stop为各行的行尾位置|
|`first`|np.ndarray|是|无|位置或关键字。first为各行第一个分隔符的序号|
|`cells`|np.ndarray|是|无|位置或关键字。cells为各行的单元格数|
|`clean`|np.ndarray &#124; None|是|无|位置或关键字。clean为这批行是否干净（只读报文ID时不用，可为None）|
|`only_id`|bool|是|无|位置或关键字。only_id为True时只读报文ID。这几个数组等长。|

#### 返回说明

dict——id_ok、identifier；only_id为False时另有fast、matched_high、stamp、time_begin、time_length、channel、extended、rx、dlc、size、data。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/sources/raw_csv_batch.py:280`](../../../src/chronaxis/sources/raw_csv_batch.py#L280)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-cell"></a>
### `scan_csv_block.fields.cell`

取每行第position列的单元格。

```python
scan_csv_block.fields.cell(position: int, strip: bool) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`position`|int|是|无|位置或关键字。position为列号|
|`strip`|bool|是|无|位置或关键字。strip为是否去掉两端空格。|

#### 返回说明

(起点, 长度, 是否可用)；没有这一列、或两端空格多到整批去不完的行，可用为False。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:295`](../../../src/chronaxis/sources/raw_csv_batch.py#L295)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-at"></a>
### `scan_csv_block.fields.at`

取每个单元格第offset个字节。

```python
scan_csv_block.fields.at(begin: np.ndarray, offset: 'int | np.ndarray') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。begin为起点数组|
|`offset`|int &#124; np.ndarray|是|无|位置或关键字。offset为整数或数组。|

#### 返回说明

int64数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/raw_csv_batch.py:318`](../../../src/chronaxis/sources/raw_csv_batch.py#L318)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-decimal"></a>
### `scan_csv_block.fields.decimal`

读一批十进制数。

```python
scan_csv_block.fields.decimal(begin: np.ndarray, length: np.ndarray, digits: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各单元格的起点|
|`length`|np.ndarray|是|无|位置或关键字。length为各单元格的字节数|
|`digits`|int|是|无|位置或关键字。digits为允许的最多位数。|

#### 返回说明

(值, 是否合格)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:322`](../../../src/chronaxis/sources/raw_csv_batch.py#L322)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-hexadecimal"></a>
### `scan_csv_block.fields.hexadecimal`

读一批十六进制数。

```python
scan_csv_block.fields.hexadecimal(begin: np.ndarray, length: np.ndarray, digits: int, prefix: str) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各单元格的起点|
|`length`|np.ndarray|是|无|位置或关键字。length为各单元格的字节数|
|`digits`|int|是|无|位置或关键字。digits为允许的最多位数|
|`prefix`|str|是|无|位置或关键字。prefix为'optional'（可带0x）、'required'（必须带0x）或'none'（不带）。|

#### 返回说明

(值, 是否合格)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:333`](../../../src/chronaxis/sources/raw_csv_batch.py#L333)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-number"></a>
### `scan_csv_block.fields.number`

按声明的进制读一批非负整数（规则同原读取器的_uint）。

```python
scan_csv_block.fields.number(begin: np.ndarray, length: np.ndarray, base: 'int | str', digits: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各单元格的起点|
|`length`|np.ndarray|是|无|位置或关键字。length为各单元格的字节数|
|`base`|int &#124; str|是|无|位置或关键字。base为10、16或'auto'|
|`digits`|int|是|无|位置或关键字。digits为十六进制时允许的最多位数。|

#### 返回说明

(值, 是否合格)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:352`](../../../src/chronaxis/sources/raw_csv_batch.py#L352)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-word"></a>
### `scan_csv_block.fields.word`

把一批文字单元格与对照表逐字节比对。

```python
scan_csv_block.fields.word(begin: np.ndarray, length: np.ndarray, table: list) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各单元格的起点|
|`length`|np.ndarray|是|无|位置或关键字。length为各单元格的字节数|
|`table`|list|是|无|位置或关键字。table为_table()的结果。|

#### 返回说明

(命中的表项序号，没有命中为-1; 命中项的非ASCII字节数)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/raw_csv_batch.py:364`](../../../src/chronaxis/sources/raw_csv_batch.py#L364)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-fields-flag"></a>
### `scan_csv_block.fields.flag`

读一个布尔字段。

```python
scan_csv_block.fields.flag(name: str) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为规范字段名。|

#### 返回说明

int8数组，1为True、0为False、-1为布局没有这个字段；读不出的行已从fast里去掉。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/raw_csv_batch.py:379`](../../../src/chronaxis/sources/raw_csv_batch.py#L379)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-scan_csv_block-spread"></a>
### `scan_csv_block.spread`

把只在rows上算出的一列放回全部行的位置，其余行填fill。

```python
scan_csv_block.spread(values: np.ndarray, fill: int=0) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。values为rows上的数组|
|`fill`|int|否|0|位置或关键字。fill为填充值。|

#### 返回说明

全长数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/raw_csv_batch.py:531`](../../../src/chronaxis/sources/raw_csv_batch.py#L531)（行号对应 Chronaxis 0.6.0 源码）。
