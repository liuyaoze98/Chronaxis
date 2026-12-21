# `chronaxis.sources.bit_fields`

位段信号（BIT-SIGNAL-01）：不查DBC，直接按字节和位从CAN报文取值。

2026-12-17 | [school] liuyaoze。用户确认的决定见Docs/Decisions/BIT-SIGNAL-01.md。

输入: 配置里信号定位的bits对象——位置用“按字节”（byte、byte_count）或“按位”（start_bit、bit_count）二选一，
    加字节序byte_order、符号signed、换算factor与offset，可选only_if（只有指定字节等于给定值的帧才带这个信号）。
输出: BitField——冻结的位段参数。它的name是一段规范文字，放在CAN定位模型的signal里随定位键传递；
    任何进程拿到这段文字都能用parse还原出同一个BitField，不需要DBC，也不改进程间的传输格式。
流程:
    1. from_config把两种位置写法统一成DBC文件的写法（起始位、位数、字节序），并做全部校验。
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
约束: 只做1～64位的整数位段；IEEE浮点位段、多帧拼包不在本模块。本模块不读文件；cantools在造定义时才导入。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`BitFieldError`](#api-BitFieldError)|bits的写法不合法。|
|[`BitFieldError.__init__`](#api-BitFieldError-__init__)|保存出错的键、说明与提示。|
|[`is_bit_field`](#api-is_bit_field)|判断定位模型里的signal文字是不是位段信号。|
|[`_number_text`](#api-_number_text)|把factor或offset写成规范文字。|
|[`_parse_number`](#api-_parse_number)|从规范文字还原factor或offset。|
|[`_integer`](#api-_integer)|读bits里的一个整数键并核范围。|
|[`_number`](#api-_number)|读factor或offset。|
|[`_only_if`](#api-_only_if)|读only_if。|
|[`BitField`](#api-BitField)|一个位段的全部参数，写法与DBC文件一致；冻结、可比较、可作字典键。|
|[`BitField.__post_init__`](#api-BitField-__post_init__)|核对全部不变量。|
|[`BitField.from_config`](#api-BitField-from_config)|由配置里的bits对象得到位段参数，两种位置写法统一成起始位与位数。|
|[`BitField.parse`](#api-BitField-parse)|从定位模型里的signal文字还原位段参数。|
|[`BitField.name`](#api-BitField-name)|规范文字，放进定位模型的signal。|
|[`BitField.occupied`](#api-BitField-occupied)|列出位段占用的每个字节及其中的位。|
|[`BitField.needed_bytes`](#api-BitField-needed_bytes)|取到这个位段至少需要报文有几个字节。|
|[`BitField.matches`](#api-BitField-matches)|判断一帧的数据是否符合only_if。|
|[`BitField.signal`](#api-BitField-signal)|造一个与DBC信号同类型的cantools信号定义，名字就是规范文字。|
|[`BitField.decoder`](#api-BitField-decoder)|造一条只含这个位段的cantools报文定义，用来解码。|
|[`BitField.layout_text`](#api-BitField-layout_text)|写一行给人核对用的版式说明。|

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


源码：[`src/chronaxis/sources/bit_fields.py:40`](../../../src/chronaxis/sources/bit_fields.py#L40)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:46`](../../../src/chronaxis/sources/bit_fields.py#L46)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:53`](../../../src/chronaxis/sources/bit_fields.py#L53)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:58`](../../../src/chronaxis/sources/bit_fields.py#L58)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:64`](../../../src/chronaxis/sources/bit_fields.py#L64)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:75`](../../../src/chronaxis/sources/bit_fields.py#L75)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:91`](../../../src/chronaxis/sources/bit_fields.py#L91)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:100`](../../../src/chronaxis/sources/bit_fields.py#L100)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:120`](../../../src/chronaxis/sources/bit_fields.py#L120)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:138`](../../../src/chronaxis/sources/bit_fields.py#L138)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-BitField-from_config"></a>
### `BitField.from_config`

由配置里的bits对象得到位段参数，两种位置写法统一成起始位与位数。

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

BitFieldError为不是对象、有不认识的键、两种位置写法同时出现或都没写、缺少必填键、取值不合法。规则: 按字节写时byte_count省略为1；只占1个字节时不需要byte_order（写了也不影响结果）；多于1个字节或按位写时必须写byte_order，不设默认值，避免漏写时按错的顺序解。

返回类型：[BitField](chronaxis.sources.bit_fields.md#api-BitField)。

源码：[`src/chronaxis/sources/bit_fields.py:168`](../../../src/chronaxis/sources/bit_fields.py#L168)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:219`](../../../src/chronaxis/sources/bit_fields.py#L219)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:238`](../../../src/chronaxis/sources/bit_fields.py#L238)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:250`](../../../src/chronaxis/sources/bit_fields.py#L250)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:275`](../../../src/chronaxis/sources/bit_fields.py#L275)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:279`](../../../src/chronaxis/sources/bit_fields.py#L279)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:284`](../../../src/chronaxis/sources/bit_fields.py#L284)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:298`](../../../src/chronaxis/sources/bit_fields.py#L298)（行号对应 Chronaxis 0.6.0 源码）。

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

源码：[`src/chronaxis/sources/bit_fields.py:312`](../../../src/chronaxis/sources/bit_fields.py#L312)（行号对应 Chronaxis 0.6.0 源码）。
