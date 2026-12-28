# `chronaxis.sources.bit_fields`

位段信号（BIT-SIGNAL-01）：不查DBC，直接按字节和位从CAN报文取值。

2026-12-17 | [school] liuyaoze。用户确认的决定见Docs/Decisions/BIT-SIGNAL-01.md。

输入: 配置里信号定位的bits对象——位置用“按字节”（byte、byte_count）、“一个字节里的几位”（byte、bit，几位时加bit_count，
    CAN-TOOLS-04/B1）或“按位”（start_bit、bit_count）三选一，加字节序byte_order、符号signed、换算factor与offset，可选only_if（只有指定字节等于给定值的帧才带这个信号）。
输出: BitField——冻结的位段参数。它的name是一段规范文字，放在CAN定位模型的signal里随定位键传递；
    任何进程拿到这段文字都能用parse还原出同一个BitField，不需要DBC，也不改进程间的传输格式。
流程:
    1. from_config把几种位置写法统一成DBC文件的写法（起始位、位数、字节序），并做全部校验。
       字节和位都从0数；位号＝字节序号×8＋字节内的位号，字节内最低位是0。
       little_endian的起始位是最低位，big_endian的起始位是最高位（与DBC文件相同）。
    2. name按DBC的SG_记法写成“bits:起始位|位数@字节序 符号(factor,offset)”，字节序1为little_endian、0为big_endian，
       符号+为无符号、-为有符号；有only_if时再接“?字节=值&字节=值”。DBC信号名是C标识符，不含冒号，
       所以这个前缀不会与真实信号名相撞。
    3. decoder由这些参数造一条cantools单信号报文定义；解码时调用与DBC信号相同的message.decode，
       取位、符号扩展、“原始值×factor＋offset”的算法与结果类型都与DBC写法相同。
       每个位段各自一条定义：cantools不能解码同一条定义里相互重叠的信号，分开后位段之间可以重叠。
    4. 信号上声明了period时，周期（纳秒）随定义文字一起传，写在末尾的“~纳秒数”里。它相当于DBC报文定义里的
       GenMsgCycleTime：计算间隔选“按报文周期”时，读取器从这里取周期，与DBC信号从DBC取周期是同一个位置。
       周期不影响取位与换算。
    5. ByteField是连续几个整字节，按帧里的先后当作一串字节，不是一个数（CAN-TOOLS-04/B3）：2～64个字节，没有字节序与换算。
       只有改写报文与解码导出用它，分析里的信号必须是数，不收；它不进定位键，所以没有parse。
约束: BitField只做1～64位的整数位段；IEEE浮点位段、多帧拼包不在本模块。本模块不读文件；cantools在造定义时才导入。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`BitFieldError`](#api-BitFieldError)|bits的写法不合法。|
|[`BitFieldError.__init__`](#api-BitFieldError-__init__)|保存出错的键、说明与提示。|
|[`is_bit_field`](#api-is_bit_field)|判断定位模型里的signal文字是不是位段信号。|
|[`looks_like_bytes`](#api-looks_like_bytes)|判断一个值是不是想写成字节串：几个一两位的词，用空格、逗号、冒号或减号隔开。写得对不对由ByteField.read核对。|
|[`bytes_text`](#api-bytes_text)|把一串字节写成大写的十六进制文字。|
|[`too_long_for_number`](#api-too_long_for_number)|只能是一个数的地方（分析里的信号）写了超过8个字节的byte_count时的报错，说明哪里能用更长的（CAN-TOOLS-04/B3）。|
|[`_check_keys`](#api-_check_keys)|核对bits是对象、没有不认识的键。|
|[`_number_text`](#api-_number_text)|把factor或offset写成规范文字。|
|[`_parse_number`](#api-_parse_number)|从规范文字还原factor或offset。|
|[`_integer`](#api-_integer)|读bits里的一个整数键并核范围。|
|[`_number`](#api-_number)|读factor或offset。|
|[`_only_if`](#api-_only_if)|读only_if。|
|[`BitField`](#api-BitField)|一个位段的全部参数，写法与DBC文件一致；冻结、可比较、可作字典键。|
|[`BitField.__post_init__`](#api-BitField-__post_init__)|核对全部不变量。|
|[`BitField.from_config`](#api-BitField-from_config)|由配置里的bits对象得到位段参数，几种位置写法统一成起始位与位数。|
|[`BitField.parse`](#api-BitField-parse)|从定位模型里的signal文字还原位段参数。|
|[`BitField.name`](#api-BitField-name)|规范文字，放进定位模型的signal。|
|[`BitField.occupied`](#api-BitField-occupied)|列出位段占用的每个字节及其中的位。|
|[`BitField.needed_bytes`](#api-BitField-needed_bytes)|取到这个位段至少需要报文有几个字节。|
|[`BitField.matches`](#api-BitField-matches)|判断一帧的数据是否符合only_if。|
|[`BitField.signal`](#api-BitField-signal)|造一个与DBC信号同类型的cantools信号定义，名字就是规范文字。|
|[`BitField.decoder`](#api-BitField-decoder)|造一条只含这个位段的cantools报文定义，用来解码。|
|[`BitField.layout_text`](#api-BitField-layout_text)|写一行给人核对用的版式说明。|
|[`ByteField`](#api-ByteField)|连续几个整字节，按帧里的先后当作一串字节，不是一个数（CAN-TOOLS-04/B3）；只用于改写报文与解码导出。|
|[`ByteField.from_config`](#api-ByteField-from_config)|由配置里的bits对象得到一段字节。|
|[`ByteField.name`](#api-ByteField-name)|这一段字节的称呼，只用于区分，不进定位键。|
|[`ByteField.occupied`](#api-ByteField-occupied)|列出占用的每个字节及其中的位，见BitField.occupied。|
|[`ByteField.needed_bytes`](#api-ByteField-needed_bytes)|帧至少要有几个字节才放得下这一段。|
|[`ByteField.matches`](#api-ByteField-matches)|判断一帧的数据是否符合only_if，见BitField.matches。|
|[`ByteField.place_text`](#api-ByteField-place_text)|写出占哪些字节。|
|[`ByteField.layout_text`](#api-ByteField-layout_text)|写一行给人核对用的版式说明。|
|[`ByteField.read`](#api-ByteField-read)|把写成文字的字节串换成字节，核对写法与个数。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from math import isfinite
```

</details>

<a id="api-BitFieldError"></a>
## `BitFieldError`

bits的写法不合法。

key为bits对象里出错的键（空字符串表示整个对象），供调用方拼出配置位置；hint为可选的修改提示。

```python
BitFieldError(key: str, message: str, hint: str | None=None)
```

继承关系：ValueError。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/sources/bit_fields.py:45`](../../../src/chronaxis/sources/bit_fields.py#L45)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitFieldError-__init__"></a>
### `BitFieldError.__init__`

保存出错的键、说明与提示。

```python
BitFieldError.__init__(key: str, message: str, hint: str | None=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|str|是|无|位置或关键字。key为bits里的键或空字符串|
|`message`|str|是|无|位置或关键字。message为英文说明|
|`hint`|str &#124; None|否|None|位置或关键字。hint为英文修改提示或None。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/sources/bit_fields.py:51`](../../../src/chronaxis/sources/bit_fields.py#L51)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-is_bit_field"></a>
## `is_bit_field`

判断定位模型里的signal文字是不是位段信号。

```python
is_bit_field(name: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|object|是|无|位置或关键字。name为任意对象。|

### 返回说明

以位段前缀开头的str为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/bit_fields.py:58`](../../../src/chronaxis/sources/bit_fields.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-looks_like_bytes"></a>
## `looks_like_bytes`

判断一个值是不是想写成字节串：几个一两位的词，用空格、逗号、冒号或减号隔开。写得对不对由ByteField.read核对。

```python
looks_like_bytes(text: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|object|是|无|位置或关键字。配置里的值，或取值文件的一格。|

### 返回说明

bool，例如'AA BB CC'、'GG 11 22'、'11,22'为True，'Idle'、'0x0FA0'、'-125'为False。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/bit_fields.py:63`](../../../src/chronaxis/sources/bit_fields.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-bytes_text"></a>
## `bytes_text`

把一串字节写成大写的十六进制文字。

```python
bytes_text(data: bytes) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。字节。|

### 返回说明

例如'04 05 0A'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:71`](../../../src/chronaxis/sources/bit_fields.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-too_long_for_number"></a>
## `too_long_for_number`

只能是一个数的地方（分析里的信号）写了超过8个字节的byte_count时的报错，说明哪里能用更长的（CAN-TOOLS-04/B3）。

```python
too_long_for_number(count: object) -> 'BitFieldError | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|object|是|无|位置或关键字。配置里byte_count的值。|

### 返回说明

BitFieldError（由调用方抛出或取用文字）；不是9至64的整数时为None。

### 异常说明

无。

返回类型：[BitFieldError](chronaxis.sources.bit_fields.md#api-BitFieldError) &#124; None。

源码：[`src/chronaxis/sources/bit_fields.py:76`](../../../src/chronaxis/sources/bit_fields.py#L76)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_keys"></a>
## `_check_keys`

核对bits是对象、没有不认识的键。

```python
_check_keys(raw: object) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|object|是|无|位置或关键字。配置里bits的值。|

### 返回说明

None。

### 异常说明

BitFieldError为不是对象，或有不认识的键。

返回类型：None。

源码：[`src/chronaxis/sources/bit_fields.py:88`](../../../src/chronaxis/sources/bit_fields.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_number_text"></a>
## `_number_text`

把factor或offset写成规范文字。

```python
_number_text(value: int | float) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。value为int或float。|

### 返回说明

整数写十进制，小数写Python的最短往返写法。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:97`](../../../src/chronaxis/sources/bit_fields.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_parse_number"></a>
## `_parse_number`

从规范文字还原factor或offset。

```python
_parse_number(text: str) -> int | float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。text为_number_text写出的文字。|

### 返回说明

int或float。

### 异常说明

ValueError为不是数字、不是有限值或不是规范写法。

返回类型：int &#124; float。

源码：[`src/chronaxis/sources/bit_fields.py:103`](../../../src/chronaxis/sources/bit_fields.py#L103)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_integer"></a>
## `_integer`

读bits里的一个整数键并核范围。

```python
_integer(raw: dict, key: str, low: int, high: int, default: int | None=None) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。raw为bits对象|
|`key`|str|是|无|位置或关键字。key为键名|
|`low`|int|是|无|位置或关键字。low为允许的最小值|
|`high`|int|是|无|位置或关键字。high为允许的最大值（两端都含）|
|`default`|int &#124; None|否|None|位置或关键字。default为省略时的取值，None表示必填。|

### 返回说明

int。

### 异常说明

BitFieldError为缺少、类型不对或超出范围。布尔值不当作整数。

返回类型：int。

源码：[`src/chronaxis/sources/bit_fields.py:114`](../../../src/chronaxis/sources/bit_fields.py#L114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_number"></a>
## `_number`

读factor或offset。

```python
_number(raw: dict, key: str, default: int) -> int | float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。raw为bits对象|
|`key`|str|是|无|位置或关键字。key为键名|
|`default`|int|是|无|位置或关键字。default为省略时的取值。|

### 返回说明

int或float，保留配置里写的类型。

### 异常说明

BitFieldError为不是有限的数。

返回类型：int &#124; float。

源码：[`src/chronaxis/sources/bit_fields.py:130`](../../../src/chronaxis/sources/bit_fields.py#L130)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_only_if"></a>
## `_only_if`

读only_if。

```python
_only_if(value: object) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。value为配置里的对象，键是字节序号（整数或十进制文字），值是0～255的整数。|

### 返回说明

按字节序号排好的((字节, 值), ...)。

### 异常说明

BitFieldError为形状、序号或取值不合法，或同一字节写了两次。

返回类型：tuple。

源码：[`src/chronaxis/sources/bit_fields.py:139`](../../../src/chronaxis/sources/bit_fields.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField"></a>
## `BitField`

一个位段的全部参数，写法与DBC文件一致；冻结、可比较、可作字典键。

不变量: 位数1～64；位段落在64个字节之内；factor不为0；factor、offset是有限的int或float；
only_if按字节序号升序且不重复。构造时逐项核对，所以parse还原出的对象同样可信。
factor、offset写成整数值的小数（如2.0）时按整数（2）记：cantools对这两种写法的处理本来就相同
（都给出整数结果），统一后同一位段只有一种规范文字，推导出的数据类型也与实际解码结果一致。

```python
class BitField
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_bit`|int|是|无|起始位：little_endian为最低位，big_endian为最高位；位号＝字节序号×8＋字节内位号。|
|`bit_count`|int|是|无|位数，1～64。|
|`byte_order`|str|是|无|'little_endian'（低字节在前，Intel）或'big_endian'（高字节在前，Motorola）。|
|`signed`|bool|否|False|原始值是否按有符号数（补码）解释。|
|`factor`|int &#124; float|否|1|换算的倍率：物理值＝原始值×factor＋offset；与offset都是整数时结果为整数，否则为小数。|
|`offset`|int &#124; float|否|0|换算的加数，在乘以factor之后加上。|
|`only_if`|tuple|否|()|((字节序号, 值), ...)：这些字节都等于给定值的帧才带这个信号；空表示每帧都带。|
|`period_ns`|int &#124; None|否|None|信号声明的周期（纳秒）；None表示没有声明。只供“按报文周期”的间隔使用。|

源码：[`src/chronaxis/sources/bit_fields.py:159`](../../../src/chronaxis/sources/bit_fields.py#L159)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-__post_init__"></a>
### `BitField.__post_init__`

核对全部不变量。

```python
BitField.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

BitFieldError指出不合法的键。

源码：[`src/chronaxis/sources/bit_fields.py:177`](../../../src/chronaxis/sources/bit_fields.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-from_config"></a>
### `BitField.from_config`

由配置里的bits对象得到位段参数，几种位置写法统一成起始位与位数。

```python
BitField.from_config(raw: object) -> 'BitField'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|object|是|无|位置或关键字。raw为配置里bits的值。|

#### 返回说明

BitField。

#### 异常说明

BitFieldError为不是对象、有不认识的键、几种位置写法同时出现或都没写、缺少必填键、取值不合法、bit加bit_count超出这个字节。规则: 按字节写时byte_count省略为1；只占1个字节时不需要byte_order（写了也不影响结果）；多于1个字节或按位写时必须写byte_order，不设默认值，避免漏写时按错的顺序解。byte加bit是一个字节里从第bit位起向高位连续bit_count位（省略为1），最低位是0，与start_bit写byte×8＋bit、little_endian完全相同；只在一个字节里，不需要byte_order（写了也不影响结果）。

返回类型：[BitField](chronaxis.sources.bit_fields.md#api-BitField)。

源码：[`src/chronaxis/sources/bit_fields.py:207`](../../../src/chronaxis/sources/bit_fields.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-parse"></a>
### `BitField.parse`

从定位模型里的signal文字还原位段参数。

```python
BitField.parse(name: str) -> 'BitField'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为BitField.name写出的规范文字。|

#### 返回说明

与写出它的对象相等的BitField。

#### 异常说明

ValueError为不是位段文字、参数不合法，或不是规范写法（同一位段只接受一种文字，保证定位键唯一）。

返回类型：[BitField](chronaxis.sources.bit_fields.md#api-BitField)。

源码：[`src/chronaxis/sources/bit_fields.py:280`](../../../src/chronaxis/sources/bit_fields.py#L280)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-name"></a>
### `BitField.name`

规范文字，放进定位模型的signal。

```python
BitField.name: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

例如'bits:39|16@0+(0.1,-40)?1=98&2=241&3=144'；声明了周期时末尾另有'~纳秒数'，如'bits:8|8@1+(1,0)~100000000'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:299`](../../../src/chronaxis/sources/bit_fields.py#L299)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-occupied"></a>
### `BitField.occupied`

列出位段占用的每个字节及其中的位。

```python
BitField.occupied() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

((字节序号, 最低位, 最高位), ...)，按报文里的字节先后；位号是字节内的0～7。

#### 异常说明

无。

little_endian：位号连续，从起始位往高位数。big_endian：从起始位（最高位）往同一字节的低位数，用完后接下一个字节的第7位（DBC文件的锯齿编号）。

返回类型：tuple。

源码：[`src/chronaxis/sources/bit_fields.py:311`](../../../src/chronaxis/sources/bit_fields.py#L311)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-needed_bytes"></a>
### `BitField.needed_bytes`

取到这个位段至少需要报文有几个字节。

```python
BitField.needed_bytes: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

最后一个占用字节的序号加1。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/bit_fields.py:336`](../../../src/chronaxis/sources/bit_fields.py#L336)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-matches"></a>
### `BitField.matches`

判断一帧的数据是否符合only_if。

```python
BitField.matches(data: bytes) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。data为这一帧的数据字节。|

#### 返回说明

没有only_if时为True；有时要求每个指定字节都存在且等于给定值。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/bit_fields.py:340`](../../../src/chronaxis/sources/bit_fields.py#L340)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-signal"></a>
### `BitField.signal`

造一个与DBC信号同类型的cantools信号定义，名字就是规范文字。

```python
BitField.signal(unit: str | None=None) -> 'cantools.database.can.Signal'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`unit`|str &#124; None|否|None|位置或关键字。unit为可选的单位文字，只供需要读取单位的调用方使用，不影响解码。|

#### 返回说明

cantools的Signal。

#### 异常说明

缺少cantools时为CANDependencyError；cantools构造错误原样传出。

返回类型：cantools.database.can.Signal。

源码：[`src/chronaxis/sources/bit_fields.py:345`](../../../src/chronaxis/sources/bit_fields.py#L345)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-decoder"></a>
### `BitField.decoder`

造一条只含这个位段的cantools报文定义，用来解码。

```python
BitField.decoder() -> 'cantools.database.can.Message'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

cantools的Message，长度为needed_bytes；对它调用decode(data, decode_choices=False, allow_truncated=True)，结果字典里以规范文字为键。数据比needed_bytes长时只用前面的字节；短时结果里没有这个键。

#### 异常说明

缺少cantools时为CANDependencyError；cantools构造错误原样传出。报文ID固定写0：这条定义只用来取位，哪一帧该用它由定位模型的通道、报文ID和帧型决定，不看这里的ID。

返回类型：cantools.database.can.Message。

源码：[`src/chronaxis/sources/bit_fields.py:359`](../../../src/chronaxis/sources/bit_fields.py#L359)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BitField-layout_text"></a>
### `BitField.layout_text`

写一行给人核对用的版式说明。

```python
BitField.layout_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文文字，例如'bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62'。

#### 异常说明

无。整字节的位段只写字节；不满一个字节的部分写出字节内的位号。只在一个字节里的位段不写字节序。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:373`](../../../src/chronaxis/sources/bit_fields.py#L373)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField"></a>
## `ByteField`

连续几个整字节，按帧里的先后当作一串字节，不是一个数（CAN-TOOLS-04/B3）；只用于改写报文与解码导出。

不变量（由from_config核对）: 字节数2～64，全部落在64个字节之内；only_if与BitField相同。与BitField同名的属性、方法含义相同。

```python
class ByteField
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int|是|无|第一个字节的序号，从0数。|
|`byte_count`|int|是|无|几个字节，2～64。|
|`only_if`|tuple|否|()|((字节序号, 值), ...)：这些字节都等于给定值的帧才带这一段；空表示每帧都带。|

源码：[`src/chronaxis/sources/bit_fields.py:398`](../../../src/chronaxis/sources/bit_fields.py#L398)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-from_config"></a>
### `ByteField.from_config`

由配置里的bits对象得到一段字节。

```python
ByteField.from_config(raw: object) -> 'ByteField'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|object|是|无|位置或关键字。配置里bits的值，写byte与byte_count，可写only_if。|

#### 返回说明

ByteField。

#### 异常说明

BitFieldError为不是对象、有不认识的键、写了bit或start_bit这类按位的位置、byte或byte_count不合法或超出64个字节、只有1个字节，或写了只对数有意义的signed、factor、offset、byte_order（不超过8个字节时可以写byte_order，不起作用）。

返回类型：[ByteField](chronaxis.sources.bit_fields.md#api-ByteField)。

源码：[`src/chronaxis/sources/bit_fields.py:409`](../../../src/chronaxis/sources/bit_fields.py#L409)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-name"></a>
### `ByteField.name`

这一段字节的称呼，只用于区分，不进定位键。

```python
ByteField.name: str
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

例如'bytes:4+12?1=98'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:439`](../../../src/chronaxis/sources/bit_fields.py#L439)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-occupied"></a>
### `ByteField.occupied`

列出占用的每个字节及其中的位，见BitField.occupied。

```python
ByteField.occupied() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

((字节序号, 0, 7), ...)，按帧里的先后。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/bit_fields.py:443`](../../../src/chronaxis/sources/bit_fields.py#L443)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-needed_bytes"></a>
### `ByteField.needed_bytes`

帧至少要有几个字节才放得下这一段。

```python
ByteField.needed_bytes: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

最后一个字节的序号加1。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/bit_fields.py:448`](../../../src/chronaxis/sources/bit_fields.py#L448)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-matches"></a>
### `ByteField.matches`

判断一帧的数据是否符合only_if，见BitField.matches。

```python
ByteField.matches(data: bytes) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。这一帧的数据字节。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/sources/bit_fields.py:452`](../../../src/chronaxis/sources/bit_fields.py#L452)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-place_text"></a>
### `ByteField.place_text`

写出占哪些字节。

```python
ByteField.place_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如'bytes 4-15'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:456`](../../../src/chronaxis/sources/bit_fields.py#L456)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-layout_text"></a>
### `ByteField.layout_text`

写一行给人核对用的版式说明。

```python
ByteField.layout_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'bytes 4-15; only frames with byte 1 = 0x62'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/bit_fields.py:460`](../../../src/chronaxis/sources/bit_fields.py#L460)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ByteField-read"></a>
### `ByteField.read`

把写成文字的字节串换成字节，核对写法与个数。

```python
ByteField.read(text: object) -> bytes
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|object|是|无|位置或关键字。配置里的值，或取值文件的一格，例如'AA BB CC'；大小写都可以，首尾空格不计。|

#### 返回说明

bytes，恰好byte_count个。

#### 异常说明

BitFieldError（key为空字符串，由调用方写出位置）为不是用空格隔开的两位十六进制数，或字节数与byte_count不符。

返回类型：bytes。

源码：[`src/chronaxis/sources/bit_fields.py:464`](../../../src/chronaxis/sources/bit_fields.py#L464)（行号对应 Chronaxis 0.7.0 源码）。
