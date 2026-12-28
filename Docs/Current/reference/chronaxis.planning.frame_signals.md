# `chronaxis.planning.frame_signals`

报文里的一个信号在哪里（CAN-TOOLS-03/A1）：解码导出与按信号改写共用的DBC加载与信号定位。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第四节，决定见Docs/Decisions/CAN-TOOLS-03.md第1、2项。

做什么: 配置文件里用信号的field写法指定一个CAN信号（DBC信号写{channel, frame_id, signal}，位段写{channel, frame_id, bits}），
    这里查出它指哪些（通道、报文ID），以及这个信号在帧里的位版式：起始位、位数、字节序、符号、系数、偏移、最小最大值、
    取值表、是否IEEE浮点、多路复用分支、位段的only_if。改写（results.frame_edit）据此把写入值编成掩码与字节；
    解码导出（B节点）据此写表头与说明表。
输入:
    - load_dbc_channels：来源里的dbc_by_channel，如{"1": car.dbc, "2": car.dbc}。键是通道（从1起），可写几个通道；
      同一份DBC文件只加载一次。通道是改号（channel_map）以后、写出时的通道。
    - resolve_signal_field：一条field与上面加载好的DBC。
输出: SignalField——每个（通道、DBC里的报文定义）一个FrameTarget，各带自己的位版式（不同通道的DBC可以不同）。
通道的规则:
    - 写了channel：DBC信号只看这个通道的DBC，通道没配DBC时报错；位段不看DBC。
    - 字节串位置（bits写byte与byte_count，2至64个字节，CAN-TOOLS-04/B3）：与位段一样不查DBC，但不是一个数，见resolve_signal_field的as_bytes。
    - 没写channel：只有一个通道配了DBC时就是这个通道；几个通道配了DBC时，DBC信号指所有配了DBC、DBC里有这个报文的通道；
      位段这时要写channel（位段不查DBC，没有“DBC里有这个报文”可依）；一个DBC都没有时位段也要写channel。
约束: 只读DBC定义，不读报文文件。位置换算全部借cantools的信号定义（位段由sources.bit_fields造同类的定义），不另写位号算法。
    取值表文字按计划编译的同一办法还原成可读文字（GBK、UTF-8中文不成乱码，planning.dbc_defaults）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BitField](chronaxis.sources.bit_fields.md#api-BitField)、[ByteField](chronaxis.sources.bit_fields.md#api-ByteField)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`DbcFile`](#api-DbcFile)|一个通道用的DBC：路径与加载好的数据库。|
|[`DbcChannels`](#api-DbcChannels)|一个来源里各通道的DBC（dbc_by_channel加载后的样子）。|
|[`DbcChannels.channels`](#api-DbcChannels-channels)|配了DBC的通道。|
|[`DbcChannels.get`](#api-DbcChannels-get)|取一个通道的DBC。|
|[`MuxBranch`](#api-MuxBranch)|多路复用的一层条件：选择信号取ids里的某个值时，帧里才有这个信号。|
|[`SignalLayout`](#api-SignalLayout)|一个信号在帧里的位版式与换算，DBC信号与位段同一个样子。|
|[`SignalLayout.texts_from_config`](#api-SignalLayout-texts_from_config)|choices里的文字是不是写在配置里的（不是DBC的取值表），报错时称呼不同。|
|[`SignalLayout.only_if`](#api-SignalLayout-only_if)|位段的only_if。|
|[`SignalLayout.is_bytes`](#api-SignalLayout-is_bytes)|是不是字节串位置（按帧里的先后取用的一串字节，不是一个数）。|
|[`SignalLayout.occupied`](#api-SignalLayout-occupied)|列出占用的每个字节及其中的位，借sources.bit_fields（与位段同一套位号）。|
|[`SignalLayout.place_text`](#api-SignalLayout-place_text)|写一句给人核对的位置说明。|
|[`FrameTarget`](#api-FrameTarget)|field指到的一种帧：通道、报文ID、帧类型，及这种帧里这个信号的位版式。|
|[`FrameTarget.accepts`](#api-FrameTarget-accepts)|判断一帧的帧类型是否属于这一项（通道与报文ID由调用方先比）。|
|[`FrameTarget.text`](#api-FrameTarget-text)|写一句这一项的说明。|
|[`SignalField`](#api-SignalField)|一条field查到的结果。|
|[`SignalField.text`](#api-SignalField-text)|写一句说明，几个通道合成一句。|
|[`frame_id_text`](#api-frame_id_text)|把报文ID写成十六进制。|
|[`_and`](#api-_and)|把几个值连成“1, 2 and 3”。|
|[`_listed`](#api-_listed)|列出可选的名字，过多时截断。|
|[`load_dbc_channels`](#api-load_dbc_channels)|核对并加载来源里的dbc_by_channel，可写几个通道（CAN-TOOLS-03决定第1项）。|
|[`resolve_signal_field`](#api-resolve_signal_field)|查出一条field指到的帧与这个信号的位版式（CAN-TOOLS-03决定第2项）。|
|[`_taken_as_bytes`](#api-_taken_as_bytes)|bits指的一段是不是当作字节串看待。|
|[`_bit_target`](#api-_bit_target)|位段信号与字节串位置：不查DBC，得到一项FrameTarget。|
|[`_dbc_targets`](#api-_dbc_targets)|DBC信号：按通道规则选出DBC，在每份DBC里找报文与信号。|
|[`_fd_rule`](#api-_fd_rule)|DBC报文定义对应哪种帧（经典帧或CAN FD帧），与分析解码选报文定义的规则相同（legacy.binding.select_message）。|
|[`_messages`](#api-_messages)|一份DBC里这个ID的报文定义。|
|[`_message_hint`](#api-_message_hint)|列出一份DBC里的报文，作改法提示。|
|[`_layout`](#api-_layout)|由DBC里的信号定义得到位版式，连同多路复用的各层条件。|
|[`field_from_locator`](#api-field_from_locator)|由分析配置里信号的定位（signals[].field编译后的定位模型）查出它指的帧与位版式（CAN-TOOLS-03/C2）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
from .checks import PlanValidationError, absolute_path, object_at, text_at
```

</details>

<a id="api-DbcFile"></a>
## `DbcFile`

一个通道用的DBC：路径与加载好的数据库。

database与labels是加载结果，不参与比较；两个通道写同一份文件时共用同一个数据库对象。

```python
class DbcFile
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|写出时的通道（从1起），即dbc_by_channel里的键。|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|DBC文件的绝对路径。|
|`database`|object|否|dataclass_field(compare=False, repr=False)|cantools数据库。|
|`labels`|dict|否|dataclass_field(compare=False, repr=False)|取值表文字的原始字节：{(报文原始ID, 信号名): {码: 字节}}，供还原可读文字。|

源码：[`src/chronaxis/planning/frame_signals.py:33`](../../../src/chronaxis/planning/frame_signals.py#L33)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DbcChannels"></a>
## `DbcChannels`

一个来源里各通道的DBC（dbc_by_channel加载后的样子）。

files按通道从小到大；没写dbc_by_channel时为空。where是dbc_by_channel在配置里的位置，报错时告诉用户在哪里补DBC。

```python
class DbcChannels
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|DbcFile元组，按通道从小到大，每个通道一项。|
|`where`|str|是|无|dbc_by_channel在配置里的位置，例如'$.sources[0].dbc_by_channel'。|

源码：[`src/chronaxis/planning/frame_signals.py:46`](../../../src/chronaxis/planning/frame_signals.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DbcChannels-channels"></a>
### `DbcChannels.channels`

配了DBC的通道。

```python
DbcChannels.channels: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

从1起的通道号元组，从小到大。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/planning/frame_signals.py:56`](../../../src/chronaxis/planning/frame_signals.py#L56)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DbcChannels-get"></a>
### `DbcChannels.get`

取一个通道的DBC。

```python
DbcChannels.get(channel: int) -> 'DbcFile | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。写出时的通道（从1起）。|

#### 返回说明

DbcFile；这个通道没配DBC时为None。

#### 异常说明

无。

返回类型：[DbcFile](chronaxis.planning.frame_signals.md#api-DbcFile) &#124; None。

源码：[`src/chronaxis/planning/frame_signals.py:60`](../../../src/chronaxis/planning/frame_signals.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MuxBranch"></a>
## `MuxBranch`

多路复用的一层条件：选择信号取ids里的某个值时，帧里才有这个信号。

多层多路复用时由近到远排成元组（先是直接上级的选择信号）。

```python
class MuxBranch
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selector`|[SignalLayout](chronaxis.planning.frame_signals.md#api-SignalLayout)|是|无|选择信号的位版式。|
|`ids`|tuple|是|无|选择信号允许的取值（整数），帧里的选择信号取其中之一时这一帧才带这个信号。|

源码：[`src/chronaxis/planning/frame_signals.py:66`](../../../src/chronaxis/planning/frame_signals.py#L66)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout"></a>
## `SignalLayout`

一个信号在帧里的位版式与换算，DBC信号与位段同一个样子。

物理值＝原始码×factor＋offset；位号的写法与DBC文件相同（little_endian的起始位是最低位，big_endian的起始位是最高位）。
signal是由这些参数得到的cantools信号定义（DBC信号即DBC里的那个定义；位段由BitField造），改写与解码都用它取位、放位，
不参与比较。
字节串位置（is_bytes为True，CAN-TOOLS-04/B3）不是一个数：没有系数、偏移与cantools定义，这几项为None，字节按帧里的先后取用。

```python
class SignalLayout
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|DBC里的信号名；位段为定位文字，例如'bits:39&#124;16@0+(0.1,-40)'。|
|`start_bit`|int|是|无|起始位，写法与DBC文件相同。|
|`length`|int|是|无|位数；字节串为字节数×8，最多512。|
|`byte_order`|str|是|无|'little_endian'（Intel）或'big_endian'（Motorola）。|
|`signed`|bool|是|无|原始码是否按有符号数（补码）解释。|
|`factor`|int &#124; float &#124; None|是|无|系数；字节串为None。|
|`offset`|int &#124; float &#124; None|是|无|偏移；字节串为None。|
|`minimum`|int &#124; float &#124; None|是|无|DBC给的最小物理值；没给（或写[0&#124;0]）时为None。位段为None。|
|`maximum`|int &#124; float &#124; None|是|无|DBC给的最大物理值；没给时为None。位段为None。|
|`choices`|tuple|是|无|取值表((码, 可读文字), ...)，按DBC里的先后；没有取值表时为空。改写时可以换成配置里写的文字（choices）。|
|`is_float`|bool|是|无|True为IEEE浮点信号（32位单精度或64位双精度）。|
|`is_multiplexer`|bool|是|无|True为多路选择信号本身（决定一帧里带哪些信号）。|
|`branch`|tuple|是|无|MuxBranch元组，由近到远；不受多路复用影响的信号为空。|
|`unit`|str &#124; None|是|无|DBC里的单位；没有时为None。|
|`bits`|object|否|None|位段信号的sources.bit_fields.BitField，字节串位置的ByteField；DBC信号为None。only_if由它判断。|
|`signal`|object|否|dataclass_field(default=None, compare=False, repr=False)|cantools信号定义；字节串位置没有。|
|`table`|tuple|否|()|DBC自己的取值表，写法同choices；choices换成配置里写的文字时保留在这里，供认无效码。位段为空。|
|`physical`|[SignalLayout](chronaxis.planning.frame_signals.md#api-SignalLayout) &#124; None|否|None|值按原始码写（改写的values: raw，CAN-TOOLS-04/B4）时为原来的位版式，这时系数1、偏移0，没有单位、范围与取值表；否则为None。|

源码：[`src/chronaxis/planning/frame_signals.py:77`](../../../src/chronaxis/planning/frame_signals.py#L77)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout-texts_from_config"></a>
### `SignalLayout.texts_from_config`

choices里的文字是不是写在配置里的（不是DBC的取值表），报错时称呼不同。

```python
SignalLayout.texts_from_config: bool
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

源码：[`src/chronaxis/planning/frame_signals.py:106`](../../../src/chronaxis/planning/frame_signals.py#L106)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout-only_if"></a>
### `SignalLayout.only_if`

位段的only_if。

```python
SignalLayout.only_if: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

((字节序号, 值), ...)；DBC信号与没写only_if的位段为空元组。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/planning/frame_signals.py:111`](../../../src/chronaxis/planning/frame_signals.py#L111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout-is_bytes"></a>
### `SignalLayout.is_bytes`

是不是字节串位置（按帧里的先后取用的一串字节，不是一个数）。

```python
SignalLayout.is_bytes: bool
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

源码：[`src/chronaxis/planning/frame_signals.py:116`](../../../src/chronaxis/planning/frame_signals.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout-occupied"></a>
### `SignalLayout.occupied`

列出占用的每个字节及其中的位，借sources.bit_fields（与位段同一套位号）。

```python
SignalLayout.occupied() -> tuple
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

((字节序号, 最低位, 最高位), ...)，按帧里的字节先后。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/planning/frame_signals.py:121`](../../../src/chronaxis/planning/frame_signals.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalLayout-place_text"></a>
### `SignalLayout.place_text`

写一句给人核对的位置说明。

```python
SignalLayout.place_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'bytes 0-1, little_endian, unsigned'、'byte 4 bits 0-3, unsigned'、'bytes 0-3, float32'；字节串为'bytes 4-15'。

#### 异常说明

无。只在一个字节里时不写字节序。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:128`](../../../src/chronaxis/planning/frame_signals.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameTarget"></a>
## `FrameTarget`

field指到的一种帧：通道、报文ID、帧类型，及这种帧里这个信号的位版式。

DBC信号每个（通道、DBC里的报文定义）一项；同一个ID在DBC里有标准帧与扩展帧两份定义时各一项。位段每个通道一项。

```python
class FrameTarget
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|写出时的通道（从1起）。|
|`frame_id`|int|是|无|报文ID（整数，不含扩展帧标志位）。|
|`is_extended`|bool &#124; None|是|无|帧须是扩展帧（True）或标准帧（False）；None为两种都算。DBC信号取DBC报文的帧类型。|
|`is_fd`|bool &#124; None|是|无|帧须是CAN FD帧（True）或经典帧（False）；None为两种都算。DBC信号的取法见_fd_rule。|
|`message`|str &#124; None|是|无|DBC里的报文名；位段为None。|
|`dbc`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|DBC文件；位段为None。|
|`layout`|[SignalLayout](chronaxis.planning.frame_signals.md#api-SignalLayout)|是|无|这种帧里这个信号的位版式。|

源码：[`src/chronaxis/planning/frame_signals.py:148`](../../../src/chronaxis/planning/frame_signals.py#L148)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameTarget-accepts"></a>
### `FrameTarget.accepts`

判断一帧的帧类型是否属于这一项（通道与报文ID由调用方先比）。

```python
FrameTarget.accepts(is_extended_id: bool, is_fd: bool) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`is_extended_id`|bool|是|无|位置或关键字。这一帧是否扩展帧；is_fd (bool): 这一帧是否CAN FD帧。|
|`is_fd`|bool|是|无|位置或关键字。is_fd (bool): 这一帧是否CAN FD帧。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/planning/frame_signals.py:162`](../../../src/chronaxis/planning/frame_signals.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameTarget-text"></a>
### `FrameTarget.text`

写一句这一项的说明。

```python
FrameTarget.text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1'、'bits (bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40) in frames 0x7E8 on channel 1'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:171`](../../../src/chronaxis/planning/frame_signals.py#L171)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalField"></a>
## `SignalField`

一条field查到的结果。

targets至少一项，按通道、DBC里报文定义的先后排列。

```python
class SignalField
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|field在配置里的位置，例如'$.outputs.can_frames.edits[0].field'。|
|`targets`|tuple|是|无|FrameTarget元组。|

源码：[`src/chronaxis/planning/frame_signals.py:182`](../../../src/chronaxis/planning/frame_signals.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalField-text"></a>
### `SignalField.text`

写一句说明，几个通道合成一句。

```python
SignalField.text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'PackVoltage in BMS_Status (0x1E5) of accept.dbc on channels 1 and 2'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:191`](../../../src/chronaxis/planning/frame_signals.py#L191)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-frame_id_text"></a>
## `frame_id_text`

把报文ID写成十六进制。

```python
frame_id_text(frame_id: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame_id`|int|是|无|位置或关键字。报文ID。|

### 返回说明

例如'0x1E5'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:203`](../../../src/chronaxis/planning/frame_signals.py#L203)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_and"></a>
## `_and`

把几个值连成“1, 2 and 3”。

```python
_and(values: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list|是|无|位置或关键字。要连的值。|

### 返回说明

英文。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:208`](../../../src/chronaxis/planning/frame_signals.py#L208)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_listed"></a>
## `_listed`

列出可选的名字，过多时截断。

```python
_listed(names: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|list|是|无|位置或关键字。名字。|

### 返回说明

英文，例如'A, B and 3 more'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:214`](../../../src/chronaxis/planning/frame_signals.py#L214)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-load_dbc_channels"></a>
## `load_dbc_channels`

核对并加载来源里的dbc_by_channel，可写几个通道（CAN-TOOLS-03决定第1项）。

```python
load_dbc_channels(value: object, base: Path, where: str) -> DbcChannels
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里dbc_by_channel的值，例如{"1": "car.dbc"}；None表示没写。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对路径的基准目录（配置文件所在的目录）。|
|`where`|str|是|无|位置或关键字。dbc_by_channel在配置里的位置，例如'$.sources[0].dbc_by_channel'。|

### 返回说明

DbcChannels；没写时files为空。

### 异常说明

PlanValidationError为不是对象、是空对象、通道键不是从1起的整数文字、文件路径不是文字、缺少cantools，或DBC文件读不了、解析不了（位置写到出错的通道键）。做法: 通道键的写法与分析配置相同（planning.channels.channel_index）；同一份文件（按绝对路径）只加载一次，加载与取值表文字的读法与计划编译相同（planning.dbc_defaults.load_dbc_entry），不读报文文件。

返回类型：[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)。

源码：[`src/chronaxis/planning/frame_signals.py:220`](../../../src/chronaxis/planning/frame_signals.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-resolve_signal_field"></a>
## `resolve_signal_field`

查出一条field指到的帧与这个信号的位版式（CAN-TOOLS-03决定第2项）。

```python
resolve_signal_field(value: object, dbcs: DbcChannels, where: str, as_bytes: 'bool | None'=False) -> SignalField
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里field的值：{channel, frame_id, signal}或{channel, frame_id, bits: {...}}，可加is_extended、is_fd。|
|`dbcs`|[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)|是|无|位置或关键字。来源里各通道的DBC（load_dbc_channels的结果）；没写dbc_by_channel时为空。|
|`where`|str|是|无|位置或关键字。field在配置里的位置，报错时用。|
|`as_bytes`|bool &#124; None|否|False|位置或关键字。bits指的一段怎样看待（CAN-TOOLS-04/B3）：False为只能是一个数（超过8个字节时报错）；None为不超过8个字节时是数， 超过时是字节串（解码导出，与值写成数的改写）；True为字节串，2至64个字节（值写成字节串的改写）。DBC信号不受影响。|

### 返回说明

SignalField。

### 异常说明

PlanValidationError为写法不对（不是对象、不认识的键、缺frame_id、signal与bits都写或都没写、bits写法不对、通道或报文ID写法不对）、DBC信号所在的通道没配DBC、没写channel而无法确定通道、报文不在DBC里（列出DBC里的报文）、信号不在这个报文里（列出报文里的信号）、DBC里同一ID同一帧类型有两份定义。

返回类型：[SignalField](chronaxis.planning.frame_signals.md#api-SignalField)。

源码：[`src/chronaxis/planning/frame_signals.py:262`](../../../src/chronaxis/planning/frame_signals.py#L262)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_taken_as_bytes"></a>
## `_taken_as_bytes`

bits指的一段是不是当作字节串看待。

```python
_taken_as_bytes(bits: object, as_bytes: 'bool | None') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`bits`|object|是|无|位置或关键字。配置里bits的值（还没核对）；as_bytes (bool &#124; None): 见resolve_signal_field。|
|`as_bytes`|bool &#124; None|是|无|位置或关键字。as_bytes (bool &#124; None): 见resolve_signal_field。|

### 返回说明

bool；as_bytes为None时看byte_count是不是超过8。

### 异常说明

无（写法不对的留给后面核对）。

返回类型：bool。

源码：[`src/chronaxis/planning/frame_signals.py:315`](../../../src/chronaxis/planning/frame_signals.py#L315)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_bit_target"></a>
## `_bit_target`

位段信号与字节串位置：不查DBC，得到一项FrameTarget。

```python
_bit_target(bit_field: 'BitField | ByteField', frame_id: int, flags: dict, channel: 'int | None', dbcs: DbcChannels, where: str) -> FrameTarget
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`bit_field`|[BitField](chronaxis.sources.bit_fields.md#api-BitField) &#124; [ByteField](chronaxis.sources.bit_fields.md#api-ByteField)|是|无|位置或关键字。核对过的位段参数或一段字节；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd；|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID|
|`flags`|dict|是|无|位置或关键字。flags (dict): 写了的is_extended、is_fd|
|`channel`|int &#124; None|是|无|位置或关键字。field里的通道（从1起），没写时为None；dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道；|
|`dbcs`|[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC，只用来确定省略的通道|
|`where`|str|是|无|位置或关键字。field的位置。|

### 返回说明

FrameTarget。

### 异常说明

PlanValidationError为没写channel，而配了DBC的通道不是恰好一个。

返回类型：[FrameTarget](chronaxis.planning.frame_signals.md#api-FrameTarget)。

源码：[`src/chronaxis/planning/frame_signals.py:327`](../../../src/chronaxis/planning/frame_signals.py#L327)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_dbc_targets"></a>
## `_dbc_targets`

DBC信号：按通道规则选出DBC，在每份DBC里找报文与信号。

```python
_dbc_targets(name: str, frame_id: int, flags: dict, channel: 'int | None', dbcs: DbcChannels, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd；|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID|
|`flags`|dict|是|无|位置或关键字。flags (dict): 写了的is_extended、is_fd|
|`channel`|int &#124; None|是|无|位置或关键字。field里的通道（从1起），没写时为None；dbcs (DbcChannels): 各通道的DBC；where (str): field的位置。|
|`dbcs`|[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC|
|`where`|str|是|无|位置或关键字。where (str): field的位置。|

### 返回说明

FrameTarget元组，按通道、DBC里报文定义的先后。

### 异常说明

PlanValidationError见resolve_signal_field。

返回类型：tuple。

源码：[`src/chronaxis/planning/frame_signals.py:354`](../../../src/chronaxis/planning/frame_signals.py#L354)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_rule"></a>
## `_fd_rule`

DBC报文定义对应哪种帧（经典帧或CAN FD帧），与分析解码选报文定义的规则相同（legacy.binding.select_message）。

```python
_fd_rule(message: 'cantools.database.can.Message', messages: list, flags: dict) -> 'bool | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`message`|cantools.database.can.Message|是|无|位置或关键字。这一份cantools报文定义；messages (list): 同一份DBC里这个ID、这种写法下的全部定义；|
|`messages`|list|是|无|位置或关键字。messages (list): 同一份DBC里这个ID、这种写法下的全部定义|
|`flags`|dict|是|无|位置或关键字。field里写了的is_extended、is_fd。|

### 返回说明

True只对应FD帧，False只对应经典帧，None两种都对应。

### 异常说明

无。规则: field写了is_fd时按写的；DBC标为经典帧的只对应经典帧；DBC标为FD的也对应经典帧（已批准的单向兼容），但同一ID、同一扩展帧标志另有经典帧定义时，经典帧归那一份（同型定义优先），这一份只对应FD帧。

返回类型：bool &#124; None。

源码：[`src/chronaxis/planning/frame_signals.py:413`](../../../src/chronaxis/planning/frame_signals.py#L413)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_messages"></a>
## `_messages`

一份DBC里这个ID的报文定义。

```python
_messages(item: DbcFile, frame_id: int, flags: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[DbcFile](chronaxis.planning.frame_signals.md#api-DbcFile)|是|无|位置或关键字。一个通道的DBC；frame_id (int): 报文ID；flags (dict): 写了的is_extended、is_fd。|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID|
|`flags`|dict|是|无|位置或关键字。flags (dict): 写了的is_extended、is_fd。|

### 返回说明

cantools报文列表，按DBC里的先后；帧类型与写了的标志不符的不算（DBC标为FD而写is_fd: false仍算，与分析相同）。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/planning/frame_signals.py:432`](../../../src/chronaxis/planning/frame_signals.py#L432)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_message_hint"></a>
## `_message_hint`

列出一份DBC里的报文，作改法提示。

```python
_message_hint(item: DbcFile) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[DbcFile](chronaxis.planning.frame_signals.md#api-DbcFile)|是|无|位置或关键字。一个通道的DBC。|

### 返回说明

英文，例如'its messages are 0x1E5 BMS_Status, 0x2AE VCU1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/frame_signals.py:444`](../../../src/chronaxis/planning/frame_signals.py#L444)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_layout"></a>
## `_layout`

由DBC里的信号定义得到位版式，连同多路复用的各层条件。

```python
_layout(signal: 'cantools.database.can.Signal', message: 'cantools.database.can.Message', labels: dict, *, chain: bool=True) -> SignalLayout
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。cantools信号；message: 它所在的cantools报文；labels (dict): 这份DBC取值表文字的原始字节；|
|`message`|cantools.database.can.Message|是|无|位置或关键字。message: 它所在的cantools报文|
|`labels`|dict|是|无|位置或关键字。labels (dict): 这份DBC取值表文字的原始字节|
|`chain`|bool|否|True|仅关键字。True时沿多路复用往上记下各层条件；选择信号自己的位版式用False（各层已在下级信号的branch里）。|

### 返回说明

SignalLayout。

### 异常说明

ValueError为DBC里多路复用的上级信号缺失或成环（cantools加载时通常已拒绝这种DBC）。做法: 取值表文字按计划编译的办法还原成可读文字（planning.dbc_defaults._signal_labels）；多路复用沿multiplexer_signal一层层往上，每层记下上级选择信号与允许的取值。

返回类型：[SignalLayout](chronaxis.planning.frame_signals.md#api-SignalLayout)。

源码：[`src/chronaxis/planning/frame_signals.py:451`](../../../src/chronaxis/planning/frame_signals.py#L451)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-field_from_locator"></a>
## `field_from_locator`

由分析配置里信号的定位（signals[].field编译后的定位模型）查出它指的帧与位版式（CAN-TOOLS-03/C2）。

```python
field_from_locator(locator: 'LegacyCANField', dbcs: DbcChannels, where: str) -> SignalField
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`locator`|LegacyCANField|是|无|位置或关键字。信号的定位（通道从0起；signal为DBC信号名，位段为BitField的定位文字）；|
|`dbcs`|[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)|是|无|位置或关键字。这个来源的DBC；where (str): 引用这个信号的配置位置，报错时用。|
|`where`|str|是|无|位置或关键字。where (str): 引用这个信号的配置位置，报错时用。|

### 返回说明

SignalField，与在field里直接写同样的定位时相同。

### 异常说明

PlanValidationError为DBC里找不到（定位已由信号编译核对过，一般不会发生）。做法: 位段由定位文字还原BitField（周期等只影响分析的项不影响位置），DBC信号按通道、报文ID、信号名与帧类型查。

返回类型：[SignalField](chronaxis.planning.frame_signals.md#api-SignalField)。

源码：[`src/chronaxis/planning/frame_signals.py:481`](../../../src/chronaxis/planning/frame_signals.py#L481)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-259"></a>
### 第259行匿名函数

```python
lambda item: item.channel
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-447"></a>
### 第447行匿名函数

```python
lambda entry: entry.frame_id
```

|参数|含义|返回/异常|
|---|---|---|
|`entry`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
