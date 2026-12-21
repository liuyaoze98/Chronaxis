# `chronaxis.results.frame_protection`

计数器与校验码的校正（CAN-TOOLS-03/C3，BL-19）：protection的配置检查、四种校验算法、原文件核对与写出时的校正。

2026-12-20 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第六节第6、8小节，手算用例见第十三节第10小节Q1至Q11。

做什么:
    1. read_protection读outputs.can_frames.protection的每一项（一个报文一项）：报文ID、可选的通道、计数器与校验码在DBC里的信号名、
       校验算法（sum_xor_ff、sum、xor、crc8；crc8另写polynomial、init、xor_out，可选reflect），以及可选的参与计算的字节bytes。
       两个信号的位置由planning.frame_signals查出（与改写的field同一套规则），编成ProtectionTarget：计数器每一位所在的字节与位、
       循环的范围；校验码所在的字节。读文件时不再查DBC。
    2. 检查配置时报错的情形（方案六.6，用例Q8）：没写edits、开关不是true却写了protection、开关为true却没写protection；
       信号不在那个报文里；校验码不是8位或不单独占满一个字节；计数器或校验码在多路复用的分支里（这一版不支持）、计数器是浮点信号、
       两个信号的位有交集；bytes写法不对或含校验码所在的字节、超出DBC里报文的长度；同一报文写了两项；
       打开校正又改写了计数器或校验码本身（要故意写错的校验码做故障注入时关掉校正）。
       打开校正而被改写的报文没写在protection里时不报错（Q10），uncovered列出这些报文，摘要注明“未校正”。
    3. ProtectionSet.apply在写出时对一组帧（已按写出先后排好，FrameEditSet已套用改写）校正，一帧里的先后是
       “改写→计数器→校验码”（校验码把计数器所在的字节也算进去）：
       - 原文件核对：每个列出的报文的每一帧先用原来的字节按所写算法算一遍，与原校验码比；计数器看原来是否逐帧加1。
       - 计数器：每个输出文件里、每个列出的报文从第一帧的原计数值开始逐帧加1、到上限后回到下限；原来就连续的不变，
         接不上处以后的帧都改成接续的值（没被改写的帧也会被改，Q3、Q4）。状态按（输出文件、报文目标）记住下一帧该是几、
         上一帧原来是几，跨批接续；保存在调用方给的state字典里（一份导出一个）。
       - 校验码：只在内容有变化的帧（被改写的，或计数器被改的）上按所写算法重算；内容没变的帧保持原样（原来就不对的也不改）。
       - 帧比计数器或校验码（或bytes的末字节）所在的字节短时，这一部分跳过并计数：没有计数器字节的帧不进计数器的接续，
         没有校验码字节的帧不核对、不重算。
四种算法（方案六.6的表；参与计算的字节默认是这一帧里校验码所在字节以外的全部字节，写bytes时为[起, 止]两端都含）:
    sum_xor_ff：字节相加取低8位，再与0xFF异或；sum：字节相加取低8位；xor：字节逐个异或；
    crc8：8位CRC，按通行的参数模型（多项式polynomial、初值init、结果异或xor_out；reflect为true时每个输入字节按位反转，
        结果在异或xor_out之前也按位反转），用256项的查表逐字节算。四个公开校验值（对文字“123456789”）：SAE J1850（0x1D、0xFF、0xFF）
        得0x4B，AUTOSAR CRC8H2F（0x2F、0xFF、0xFF）得0xDF，CRC-8/MAXIM（0x31、0、0，reflect）得0xA1，CRC-8/DARC（0x39、0、0，reflect）得0x15。
    四种都对一批帧整批算（numpy数组，按字节列循环，最多64列）。
计数器的范围: 由DBC的最小、最大值换成原始码（按系数与偏移，须是整数）；DBC没给范围（或写[0|0]）时取位数能放下的全部码。
    DBC给的范围超出位数能放下的码时，以位数能放下的为准（帧里放不下更大的码）。到上限后回到下限（[0|15]就是0至15后回到0）。
约束: 只读DBC定义，不读报文文件；不改protection没列出的报文，也不改计数器、校验码以外的位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`_reverse_table`](#api-_reverse_table)|一个字节按位反转的对照表（crc8的reflect用）。|
|[`_crc_table`](#api-_crc_table)|按多项式造crc8的256项查表（不反转的左移算法）。|
|[`Checksum`](#api-Checksum)|一项里写的校验算法及参与计算的字节。|
|[`Checksum.compute`](#api-Checksum-compute)|对一批帧按这个算法算校验码。|
|[`Checksum.text`](#api-Checksum-text)|写出算法与参与计算的字节。|
|[`ProtectionTarget`](#api-ProtectionTarget)|一项在一种帧（通道、DBC里的一份报文定义）上的位置：计数器每一位、循环范围，校验码所在的字节。|
|[`ProtectionTarget.counter_mask`](#api-ProtectionTarget-counter_mask)|计数器所占的位，按64字节的big-endian整数表示（与FrameEdit的掩码同一写法）。|
|[`ProtectionTarget.checksum_mask`](#api-ProtectionTarget-checksum_mask)|校验码所占的位（一个整字节），写法同counter_mask。|
|[`ProtectionTarget.read`](#api-ProtectionTarget-read)|从一批帧里取出计数器的原始码。|
|[`ProtectionTarget.write`](#api-ProtectionTarget-write)|把计数器的原始码写进一批帧的指定行（原位修改payloads，计数器以外的位不变）。|
|[`ProtectionTarget.wrap`](#api-ProtectionTarget-wrap)|把码换进循环范围[low, high]（low + (码 - low) mod 范围大小）。|
|[`ProtectionTarget.text`](#api-ProtectionTarget-text)|写一句这种帧的说明。|
|[`ProtectionItem`](#api-ProtectionItem)|protection里的一项，检查过写法、查出了位置。targets至少一项（省略channel而几个通道的DBC都有这个报文时各一项）。|
|[`ProtectionItem.message`](#api-ProtectionItem-message)|写出报文与通道。|
|[`ProtectionItem.text`](#api-ProtectionItem-text)|写一句这一项的说明（validate、explain与摘要用）。|
|[`ProtectionStats`](#api-ProtectionStats)|一项在写出中累计的计数（按写出的帧计）。|
|[`ProtectionStats.__init__`](#api-ProtectionStats-__init__)|建立全为0的计数。|
|[`ProtectionStats.record`](#api-ProtectionStats-record)|写成记录里的字典。|
|[`ProtectionSet`](#api-ProtectionSet)|一次写出里要校正的全部报文：按写出先后校正一组帧，累计每项的计数。|
|[`ProtectionSet.__init__`](#api-ProtectionSet-__init__)|记下各项。|
|[`ProtectionSet.fresh`](#api-ProtectionSet-fresh)|同样的各项、计数从0起的一份（每次写出各用一份：计划里的这一份不累计计数，计划可以反复运行）。|
|[`ProtectionSet.apply`](#api-ProtectionSet-apply)|按写出先后对一组帧核对原文件、定计数器、重算校验码（原位修改final）。|
|[`ProtectionSet._counter`](#api-ProtectionSet-_counter)|一种帧的计数器：核对原来是否逐帧加1，并把接不上的改成接续的值。|
|[`ProtectionSet._checksum`](#api-ProtectionSet-_checksum)|一种帧的校验码：按原来的字节核对，再在内容有变化的帧上重算。|
|[`ProtectionSet.records`](#api-ProtectionSet-records)|各项的记录（转换记录、运行清单与--json用）。|
|[`_plural`](#api-_plural)|数量加名词（1时单数）。|
|[`protection_words`](#api-protection_words)|一项的计数写成两句英文（运行摘要与转换命令的屏幕摘要用）。|
|[`protection_rows`](#api-protection_rows)|一项的计数写成带标签的几行（转换记录用，与改写计数的写法相同）。|
|[`not_corrected_text`](#api-not_corrected_text)|改写记录里“未校正”的一句（Q10）。|
|[`summary_lines`](#api-summary_lines)|各项写成摘要里的几行与醒目提示（运行摘要与转换命令的屏幕摘要共用）。|
|[`read_protection`](#api-read_protection)|核对outputs.can_frames里的fix_counter_checksum与protection，并编成ProtectionSet。|
|[`read_protection_items`](#api-read_protection_items)|逐项核对protection，查出计数器、校验码的位置。|
|[`_moved`](#api-_moved)|把resolve_signal_field的报错位置换成protection这一项里的键。|
|[`_checksum`](#api-_checksum)|核对algorithm、crc8的参数与bytes。|
|[`_byte_value`](#api-_byte_value)|读crc8的一个|
|[`_target`](#api-_target)|由两个信号在一种帧上的位版式编出ProtectionTarget，并核对它们能否用于校正。|
|[`_counter_range`](#api-_counter_range)|计数器循环的下限与上限（原始码）。|
|[`_message_length`](#api-_message_length)|DBC里这份报文定义的字节数。|
|[`_edits_touch`](#api-_edits_touch)|打开校正时，改写不能改到计数器或校验码本身（Q8）。|
|[`_overlap`](#api-_overlap)|两个帧目标的帧类型是否可能是同一种帧。|
|[`_uncovered`](#api-_uncovered)|被改写、但没写在protection里的报文（Q10：不报错，摘要注明未校正）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from fractions import Fraction
from ..planning.checks import PlanValidationError, object_at
```

</details>

<a id="api-_reverse_table"></a>
## `_reverse_table`

一个字节按位反转的对照表（crc8的reflect用）。

```python
_reverse_table() -> tuple
```

参数：无显式参数。


### 参数说明

无。

### 返回说明

256项的元组，下标为原字节。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:48`](../../../src/chronaxis/results/frame_protection.py#L48)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_crc_table"></a>
## `_crc_table`

按多项式造crc8的256项查表（不反转的左移算法）。

```python
_crc_table(polynomial: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`polynomial`|int|是|无|位置或关键字。生成多项式（0至255，不含最高的x^8项）。|

### 返回说明

256项的元组：table[字节]为寄存器为0时送入这个字节、移完8位后的寄存器值。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:56`](../../../src/chronaxis/results/frame_protection.py#L56)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-Checksum"></a>
## `Checksum`

一项里写的校验算法及参与计算的字节。

不变量: algorithm是ALGORITHMS之一；crc8时polynomial、init、xor_out都是0至255的整数，其余算法时为None且reflect为False；
span为None（这一帧里校验码所在字节以外的全部字节）或(起, 止)两端都含的字节序号。

```python
class Checksum
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`algorithm`|str|是|无|'sum_xor_ff'、'sum'、'xor'或'crc8'。|
|`polynomial`|int &#124; None|否|None|crc8的生成多项式；其余算法为None。|
|`init`|int &#124; None|否|None|crc8的初值；其余算法为None。|
|`xor_out`|int &#124; None|否|None|crc8的结果再异或的值；其余算法为None。|
|`reflect`|bool|否|False|crc8的输入字节与结果是否按位反转。|
|`span`|tuple &#124; None|否|None|bytes写的(起, 止)；None表示校验码所在字节以外的全部字节。|

源码：[`src/chronaxis/results/frame_protection.py:73`](../../../src/chronaxis/results/frame_protection.py#L73)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-Checksum-compute"></a>
### `Checksum.compute`

对一批帧按这个算法算校验码。

```python
Checksum.compute(payloads: 'np.ndarray', lengths: 'np.ndarray', byte: int) -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；lengths (np.ndarray): 各帧的数据字节数（int64）；|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各帧的数据字节数（int64）|
|`byte`|int|是|无|位置或关键字。校验码所在的字节（不写bytes时它不参与计算）。|

#### 返回说明

uint8数组(N,)。调用方保证每帧都有校验码字节与bytes的末字节。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_protection.py:87`](../../../src/chronaxis/results/frame_protection.py#L87)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-Checksum-text"></a>
### `Checksum.text`

写出算法与参与计算的字节。

```python
Checksum.text(byte: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`byte`|int|是|无|位置或关键字。校验码所在的字节（不写bytes时用来说明“除它以外”）。|

#### 返回说明

英文，例如'sum_xor_ff over every byte except byte 7'、'crc8 (polynomial 0x1D, init 0xFF, xor_out 0xFF, reflected) over bytes 0-6'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_protection.py:122`](../../../src/chronaxis/results/frame_protection.py#L122)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget"></a>
## `ProtectionTarget`

一项在一种帧（通道、DBC里的一份报文定义）上的位置：计数器每一位、循环范围，校验码所在的字节。

不变量: counter_bits按从低位到高位排列，每项(字节, 字节内位号)；low <= high且都在位数能放下的码里；
checksum_byte不在计数器所占的字节位里；needed为计数器所占的最后一个字节加1。

```python
class ProtectionTarget
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|FrameTarget|是|无|计数器信号查到的帧目标（通道、报文ID、帧类型、报文名、DBC），帧类型的判断用它。|
|`counter_bits`|tuple|是|无|计数器的各位((字节, 位), ...)，从最低位起。|
|`signed`|bool|是|无|计数器的原始码是否按有符号数（补码）解释。|
|`low`|int|是|无|计数器循环的下限（原始码）。|
|`high`|int|是|无|计数器循环的上限（原始码）；到上限后回到下限。|
|`needed`|int|是|无|帧至少要有几个字节才有计数器。|
|`checksum_byte`|int|是|无|校验码所在的字节。|
|`length`|int|是|无|DBC里报文的字节数（bytes的范围不能超出它）。|

源码：[`src/chronaxis/results/frame_protection.py:140`](../../../src/chronaxis/results/frame_protection.py#L140)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-counter_mask"></a>
### `ProtectionTarget.counter_mask`

计数器所占的位，按64字节的big-endian整数表示（与FrameEdit的掩码同一写法）。

```python
ProtectionTarget.counter_mask: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_protection.py:157`](../../../src/chronaxis/results/frame_protection.py#L157)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-checksum_mask"></a>
### `ProtectionTarget.checksum_mask`

校验码所占的位（一个整字节），写法同counter_mask。

```python
ProtectionTarget.checksum_mask: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_protection.py:162`](../../../src/chronaxis/results/frame_protection.py#L162)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-read"></a>
### `ProtectionTarget.read`

从一批帧里取出计数器的原始码。

```python
ProtectionTarget.read(payloads: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；调用方保证每帧都有计数器所在的字节。|

#### 返回说明

原始码数组(N,)：位数不超过62时为int64，否则为Python整数的object数组（不溢出）。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_protection.py:166`](../../../src/chronaxis/results/frame_protection.py#L166)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-write"></a>
### `ProtectionTarget.write`

把计数器的原始码写进一批帧的指定行（原位修改payloads，计数器以外的位不变）。

```python
ProtectionTarget.write(payloads: 'np.ndarray', rows: 'np.ndarray', codes: 'np.ndarray') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payloads`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；rows (np.ndarray): 要写的行号；codes (np.ndarray): 与rows一一对应的原始码。|
|`rows`|np.ndarray|是|无|位置或关键字。rows (np.ndarray): 要写的行号；codes (np.ndarray): 与rows一一对应的原始码。|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 与rows一一对应的原始码。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:183`](../../../src/chronaxis/results/frame_protection.py#L183)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-wrap"></a>
### `ProtectionTarget.wrap`

把码换进循环范围[low, high]（low + (码 - low) mod 范围大小）。

```python
ProtectionTarget.wrap(codes: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`codes`|np.ndarray|是|无|位置或关键字。原始码。|

#### 返回说明

同形数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_protection.py:200`](../../../src/chronaxis/results/frame_protection.py#L200)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionTarget-text"></a>
### `ProtectionTarget.text`

写一句这种帧的说明。

```python
ProtectionTarget.text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'BMS_Status (0x1E5) of accept.dbc on channel 1'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_protection.py:204`](../../../src/chronaxis/results/frame_protection.py#L204)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionItem"></a>
## `ProtectionItem`

protection里的一项，检查过写法、查出了位置。targets至少一项（省略channel而几个通道的DBC都有这个报文时各一项）。

```python
class ProtectionItem
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|这一项在配置里的位置，例如'$.outputs.can_frames.protection[0]'。|
|`counter`|str|是|无|计数器信号名。|
|`checksum`|str|是|无|校验码信号名。|
|`check`|[Checksum](chronaxis.results.frame_protection.md#api-Checksum)|是|无|校验算法与参与计算的字节。|
|`targets`|tuple|是|无|ProtectionTarget元组，按通道、DBC里报文定义的先后。|
|`counter_layout`|SignalLayout|是|无|计数器的位版式（说明用；各通道相同时取第一项的）。|

源码：[`src/chronaxis/results/frame_protection.py:211`](../../../src/chronaxis/results/frame_protection.py#L211)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionItem-message"></a>
### `ProtectionItem.message`

写出报文与通道。

```python
ProtectionItem.message() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'BMS_Status (0x1E5) on channel 1'、'... on channels 1 and 2'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_protection.py:221`](../../../src/chronaxis/results/frame_protection.py#L221)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionItem-text"></a>
### `ProtectionItem.text`

写一句这一项的说明（validate、explain与摘要用）。

```python
ProtectionItem.text(number: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几项（从1起）。|

#### 返回说明

英文，例如'protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_protection.py:229`](../../../src/chronaxis/results/frame_protection.py#L229)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionStats"></a>
## `ProtectionStats`

一项在写出中累计的计数（按写出的帧计）。

```python
ProtectionStats() -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('frames', 'renumbered', 'recalculated', 'short', 'checked', 'mismatched', 'counted', 'gaps')|原计数器没有逐帧加1的处数（每个输出文件里相邻两帧之间）。|

源码：[`src/chronaxis/results/frame_protection.py:243`](../../../src/chronaxis/results/frame_protection.py#L243)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionStats-__init__"></a>
### `ProtectionStats.__init__`

建立全为0的计数。

```python
ProtectionStats.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:255`](../../../src/chronaxis/results/frame_protection.py#L255)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionStats-record"></a>
### `ProtectionStats.record`

写成记录里的字典。

```python
ProtectionStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict（各计数）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_protection.py:260`](../../../src/chronaxis/results/frame_protection.py#L260)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet"></a>
## `ProtectionSet`

一次写出里要校正的全部报文：按写出先后校正一组帧，累计每项的计数。

状态: stats与items一一对应；计数器的接续状态不放在这里，由调用方按一份导出给一个state字典（键为(输出文件编号, 目标序号)）。

```python
ProtectionSet(items: tuple, uncovered: tuple=()) -> None
```


源码：[`src/chronaxis/results/frame_protection.py:265`](../../../src/chronaxis/results/frame_protection.py#L265)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-__init__"></a>
### `ProtectionSet.__init__`

记下各项。

```python
ProtectionSet.__init__(items: tuple, uncovered: tuple=()) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`items`|tuple|是|无|位置或关键字。ProtectionItem元组，按列出的先后；|
|`uncovered`|tuple|否|()|位置或关键字。被改写、但没写在protection里的报文说明（英文），摘要注明“未校正”。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:271`](../../../src/chronaxis/results/frame_protection.py#L271)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-fresh"></a>
### `ProtectionSet.fresh`

同样的各项、计数从0起的一份（每次写出各用一份：计划里的这一份不累计计数，计划可以反复运行）。

```python
ProtectionSet.fresh() -> 'ProtectionSet'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

ProtectionSet。

#### 异常说明

无。

返回类型：[ProtectionSet](chronaxis.results.frame_protection.md#api-ProtectionSet)。

源码：[`src/chronaxis/results/frame_protection.py:280`](../../../src/chronaxis/results/frame_protection.py#L280)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-apply"></a>
### `ProtectionSet.apply`

按写出先后对一组帧核对原文件、定计数器、重算校验码（原位修改final）。

```python
ProtectionSet.apply(original: 'np.ndarray', final: 'np.ndarray', lengths: 'np.ndarray', channel: 'np.ndarray', frame_id: 'np.ndarray', extended: 'np.ndarray', fd: 'np.ndarray', files: 'np.ndarray', state: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`original`|np.ndarray|是|无|位置或关键字。原来的数据字节(N, 64)，uint8，按写出先后；|
|`final`|np.ndarray|是|无|位置或关键字。套用了改写的数据字节（同形），在这里改计数器与校验码；|
|`lengths`|np.ndarray|是|无|位置或关键字。各帧的数据字节数；channel (np.ndarray): 写出时的通道（从1起）；frame_id (np.ndarray): 报文ID；|
|`channel`|np.ndarray|是|无|位置或关键字。channel (np.ndarray): 写出时的通道（从1起）|
|`frame_id`|np.ndarray|是|无|位置或关键字。frame_id (np.ndarray): 报文ID|
|`extended`|np.ndarray|是|无|位置或关键字。扩展帧标志；fd (np.ndarray): CAN FD标志；|
|`fd`|np.ndarray|是|无|位置或关键字。fd (np.ndarray): CAN FD标志|
|`files`|np.ndarray|是|无|位置或关键字。每帧所属的输出文件编号（int64；同一份导出里不同的文件编号不同）；|
|`state`|dict|是|无|位置或关键字。这份导出的计数器接续状态，键为(输出文件编号, 目标序号)，值为(下一帧该是的码, 上一帧原来的码)；在这里更新。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:285`](../../../src/chronaxis/results/frame_protection.py#L285)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-_counter"></a>
### `ProtectionSet._counter`

一种帧的计数器：核对原来是否逐帧加1，并把接不上的改成接续的值。

```python
ProtectionSet._counter(index: int, target: ProtectionTarget, stats: ProtectionStats, rows: 'np.ndarray', original: 'np.ndarray', final: 'np.ndarray', files: 'np.ndarray', state: dict) -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。目标序号（state的键用）；target (ProtectionTarget): 这种帧的位置；stats (ProtectionStats): 计数；|
|`target`|[ProtectionTarget](chronaxis.results.frame_protection.md#api-ProtectionTarget)|是|无|位置或关键字。target (ProtectionTarget): 这种帧的位置|
|`stats`|[ProtectionStats](chronaxis.results.frame_protection.md#api-ProtectionStats)|是|无|位置或关键字。stats (ProtectionStats): 计数|
|`rows`|np.ndarray|是|无|位置或关键字。有计数器字节的帧，按写出先后；original (np.ndarray): 原来的数据字节，从它读原计数值；|
|`original`|np.ndarray|是|无|位置或关键字。original (np.ndarray): 原来的数据字节，从它读原计数值|
|`final`|np.ndarray|是|无|位置或关键字。改后的数据字节，接不上的计数器写在这里；|
|`files`|np.ndarray|是|无|位置或关键字。每帧所属的输出文件编号；state (dict): 接续状态（见apply）。|
|`state`|dict|是|无|位置或关键字。index (int): 目标序号（state的键用）；state (dict): 接续状态（见apply）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:320`](../../../src/chronaxis/results/frame_protection.py#L320)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-_checksum"></a>
### `ProtectionSet._checksum`

一种帧的校验码：按原来的字节核对，再在内容有变化的帧上重算。

```python
ProtectionSet._checksum(target: ProtectionTarget, check: Checksum, stats: ProtectionStats, rows: 'np.ndarray', original: 'np.ndarray', final: 'np.ndarray', lengths: 'np.ndarray') -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[ProtectionTarget](chronaxis.results.frame_protection.md#api-ProtectionTarget)|是|无|位置或关键字。这种帧的位置；check (Checksum): 算法；stats (ProtectionStats): 计数；|
|`check`|[Checksum](chronaxis.results.frame_protection.md#api-Checksum)|是|无|位置或关键字。check (Checksum): 算法|
|`stats`|[ProtectionStats](chronaxis.results.frame_protection.md#api-ProtectionStats)|是|无|位置或关键字。stats (ProtectionStats): 计数|
|`rows`|np.ndarray|是|无|位置或关键字。有校验码字节（与bytes的末字节）的帧；original (np.ndarray): 原来的数据字节，用来核对原文件；|
|`original`|np.ndarray|是|无|位置或关键字。original (np.ndarray): 原来的数据字节，用来核对原文件|
|`final`|np.ndarray|是|无|位置或关键字。改后（已定计数器）的数据字节，重算的校验码写在这里；|
|`lengths`|np.ndarray|是|无|位置或关键字。各帧的数据字节数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:357`](../../../src/chronaxis/results/frame_protection.py#L357)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-ProtectionSet-records"></a>
### `ProtectionSet.records`

各项的记录（转换记录、运行清单与--json用）。

```python
ProtectionSet.records() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[{'protection': 第几项（从1起）, 'where', 'text', 'message', 'algorithm', 'frames': ProtectionStats.record(), 'warning': 醒目提示或None}, ...]。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_protection.py:380`](../../../src/chronaxis/results/frame_protection.py#L380)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_plural"></a>
## `_plural`

数量加名词（1时单数）。

```python
_plural(count: int, word: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。数量；word (str): 单数名词。|
|`word`|str|是|无|位置或关键字。word (str): 单数名词。|

### 返回说明

例如'1 frame'、'4 frames'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_protection.py:399`](../../../src/chronaxis/results/frame_protection.py#L399)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-protection_words"></a>
## `protection_words`

一项的计数写成两句英文（运行摘要与转换命令的屏幕摘要用）。

```python
protection_words(frames: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。ProtectionStats.record()的结果。|

### 返回说明

[写出时做了什么, 原文件的核对结果]，例如['checksum recalculated in 4 frames, counter renumbered in 0 frames, 1 frame skipped (too short)', 'source file: 0 of 4 checksums do not match the algorithm, 0 counter gaps']。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_protection.py:405`](../../../src/chronaxis/results/frame_protection.py#L405)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-protection_rows"></a>
## `protection_rows`

一项的计数写成带标签的几行（转换记录用，与改写计数的写法相同）。

```python
protection_rows(frames: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。ProtectionStats.record()的结果。|

### 返回说明

[(标签, 文字), ...]：checksum、counter、too short（有跳过的帧时）、source file。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_protection.py:421`](../../../src/chronaxis/results/frame_protection.py#L421)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-not_corrected_text"></a>
## `not_corrected_text`

改写记录里“未校正”的一句（Q10）。

```python
not_corrected_text(record: dict) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|dict|是|无|位置或关键字。FrameEditSet.records()的一项。|

### 返回说明

英文，例如'not corrected (not in protection): VCU1 (0x2AE) on channel 1'；这条改写的报文都校正了时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/results/frame_protection.py:436`](../../../src/chronaxis/results/frame_protection.py#L436)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-summary_lines"></a>
## `summary_lines`

各项写成摘要里的几行与醒目提示（运行摘要与转换命令的屏幕摘要共用）。

```python
summary_lines(records: list) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`records`|list|是|无|位置或关键字。ProtectionSet.records()的结果。|

### 返回说明

(行列表, 提示列表)：每项一行说明、两行计数；提示为原文件里不符的帧超过一半的那些项。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:443`](../../../src/chronaxis/results/frame_protection.py#L443)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-read_protection"></a>
## `read_protection`

核对outputs.can_frames里的fix_counter_checksum与protection，并编成ProtectionSet。

```python
read_protection(value: object, where: str, dbcs: 'DbcChannels', fix: 'bool | None', edits: tuple, written: bool) -> 'ProtectionSet | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里protection的值；没写时为None。|
|`where`|str|是|无|位置或关键字。can_frames在配置里的位置，例如'$.outputs.can_frames'。|
|`dbcs`|DbcChannels|是|无|位置或关键字。来源里各通道的DBC（planning.frame_signals.load_dbc_channels的结果）。|
|`fix`|bool &#124; None|是|无|位置或关键字。fix_counter_checksum的值（调用方已核对是true或false）；没写时为None。|
|`edits`|tuple|是|无|位置或关键字。已核对的改写（EditRequest元组）；用来查是否改写了计数器、校验码本身，以及哪些改写的报文没写在protection里。|
|`written`|bool|是|无|位置或关键字。配置里写没写protection这个键（写了null也算写了）。|

### 返回说明

打开校正时为ProtectionSet；没打开时为None。

### 异常说明

PlanValidationError为开关为true却没写protection、开关不是true却写了protection，以及read_protection_items、_edits_touch列出的情形。调用方已查过“没写edits却写了这两项”。

返回类型：[ProtectionSet](chronaxis.results.frame_protection.md#api-ProtectionSet) &#124; None。

源码：[`src/chronaxis/results/frame_protection.py:458`](../../../src/chronaxis/results/frame_protection.py#L458)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-read_protection_items"></a>
## `read_protection_items`

逐项核对protection，查出计数器、校验码的位置。

```python
read_protection_items(value: object, where: str, dbcs: 'DbcChannels') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里protection的值，应是至少一项的列表；where (str): protection在配置里的位置；dbcs (DbcChannels): 各通道的DBC。|
|`where`|str|是|无|位置或关键字。where (str): protection在配置里的位置|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC。|

### 返回说明

ProtectionItem元组，按列出的先后。

### 异常说明

PlanValidationError为不是非空列表、某项不是对象、缺键或有不认识的键、algorithm不认识、crc8缺参数或别的算法写了crc8的参数、参数写法不对、信号查不到（报文不在DBC里、信号不在报文里等，见planning.frame_signals.resolve_signal_field）、校验码不是单独占满一个字节的8位信号、计数器是浮点信号或位数、范围不对、两个信号在多路复用的分支里或位有交集、bytes写法不对、同一报文写了两项。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:487`](../../../src/chronaxis/results/frame_protection.py#L487)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_moved"></a>
## `_moved`

把resolve_signal_field的报错位置换成protection这一项里的键。

```python
_moved(error: PlanValidationError, path: str, key: str) -> PlanValidationError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`error`|[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)|是|无|位置或关键字。查信号时的报错（位置是path加.signal、.frame_id或.channel）；path (str): 这一项的位置；|
|`path`|str|是|无|位置或关键字。error (PlanValidationError): 查信号时的报错（位置是path加.signal、.frame_id或.channel）；path (str): 这一项的位置|
|`key`|str|是|无|位置或关键字。查的是哪个信号，'counter'或'checksum'。|

### 返回说明

新的PlanValidationError：.signal换成.counter或.checksum，其余位置不变；文字、代码与提示不变。

### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/results/frame_protection.py:529`](../../../src/chronaxis/results/frame_protection.py#L529)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_checksum"></a>
## `_checksum`

核对algorithm、crc8的参数与bytes。

```python
_checksum(raw: dict, path: str) -> Checksum
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。这一项的原值（键已核对）；path (str): 这一项的位置。|
|`path`|str|是|无|位置或关键字。path (str): 这一项的位置。|

### 返回说明

Checksum。

### 异常说明

PlanValidationError为algorithm不认识；crc8缺polynomial、init、xor_out之一；别的算法写了crc8的参数或reflect；参数不是0至255的整数（可写0x1D这样的文字）；reflect不是true或false；bytes不是[起, 止]两个0至63的整数或起大于止。

返回类型：[Checksum](chronaxis.results.frame_protection.md#api-Checksum)。

源码：[`src/chronaxis/results/frame_protection.py:541`](../../../src/chronaxis/results/frame_protection.py#L541)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_byte_value"></a>
## `_byte_value`

读crc8的一个

```python
_byte_value(value: object, where: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。原值；where (str): 位置。|
|`where`|str|是|无|位置或关键字。where (str): 位置。|

### 返回说明

int。

### 异常说明

PlanValidationError为写法不对或超出0至255。

返回类型：int。

源码：[`src/chronaxis/results/frame_protection.py:581`](../../../src/chronaxis/results/frame_protection.py#L581)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_target"></a>
## `_target`

由两个信号在一种帧上的位版式编出ProtectionTarget，并核对它们能否用于校正。

```python
_target(counter: 'FrameTarget', checksum: 'FrameTarget', check: Checksum, dbcs: 'DbcChannels', where: str) -> ProtectionTarget
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`counter`|FrameTarget|是|无|位置或关键字。计数器查到的帧目标；checksum (FrameTarget): 校验码在同一份报文定义里查到的帧目标；|
|`checksum`|FrameTarget|是|无|位置或关键字。checksum (FrameTarget): 校验码在同一份报文定义里查到的帧目标|
|`check`|[Checksum](chronaxis.results.frame_protection.md#api-Checksum)|是|无|位置或关键字。算法与bytes；dbcs (DbcChannels): 各通道的DBC（取报文长度）；where (str): 这一项的位置。|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC（取报文长度）|
|`where`|str|是|无|位置或关键字。where (str): 这一项的位置。|

### 返回说明

ProtectionTarget。

### 异常说明

PlanValidationError为校验码不是单独占满一个字节的8位整数信号；计数器是浮点信号；两个信号在多路复用的分支里或本身是多路选择；两个信号的位有交集；计数器的DBC范围换不成整数码或下限大于上限；bytes含校验码所在的字节或超出报文长度。

返回类型：[ProtectionTarget](chronaxis.results.frame_protection.md#api-ProtectionTarget)。

源码：[`src/chronaxis/results/frame_protection.py:594`](../../../src/chronaxis/results/frame_protection.py#L594)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_counter_range"></a>
## `_counter_range`

计数器循环的下限与上限（原始码）。

```python
_counter_range(layout: 'SignalLayout', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。计数器的位版式；where (str): counter的位置。|
|`where`|str|是|无|位置或关键字。where (str): counter的位置。|

### 返回说明

(下限, 上限)。

### 异常说明

PlanValidationError为DBC的最小、最大值按系数与偏移换不成整数码，或换出的下限大于上限。取法: DBC给了范围时换成原始码；没给（或写[0|0]）时取位数能放下的全部码；超出位数能放下的码时以位数为准。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:639`](../../../src/chronaxis/results/frame_protection.py#L639)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_message_length"></a>
## `_message_length`

DBC里这份报文定义的字节数。

```python
_message_length(dbcs: 'DbcChannels', target: 'FrameTarget') -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dbcs`|DbcChannels|是|无|位置或关键字。各通道的DBC；target (FrameTarget): 帧目标。|
|`target`|FrameTarget|是|无|位置或关键字。target (FrameTarget): 帧目标。|

### 返回说明

int。

### 异常说明

无（报文一定在那份DBC里，查信号时已核对）。

返回类型：int。

源码：[`src/chronaxis/results/frame_protection.py:663`](../../../src/chronaxis/results/frame_protection.py#L663)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_edits_touch"></a>
## `_edits_touch`

打开校正时，改写不能改到计数器或校验码本身（Q8）。

```python
_edits_touch(edits: tuple, items: tuple) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`edits`|tuple|是|无|位置或关键字。EditRequest元组；items (tuple): ProtectionItem元组。|
|`items`|tuple|是|无|位置或关键字。items (tuple): ProtectionItem元组。|

### 返回说明

None。

### 异常说明

PlanValidationError为某条改写在同一种帧上与计数器或校验码的位有交集（位置指向那条改写）。

返回类型：None。

源码：[`src/chronaxis/results/frame_protection.py:671`](../../../src/chronaxis/results/frame_protection.py#L671)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_overlap"></a>
## `_overlap`

两个帧目标的帧类型是否可能是同一种帧。

```python
_overlap(first: 'FrameTarget', second: 'FrameTarget') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|FrameTarget|是|无|位置或关键字。一个帧目标；second (FrameTarget): 另一个帧目标（通道与ID已与first相同）。|
|`second`|FrameTarget|是|无|位置或关键字。second (FrameTarget): 另一个帧目标（通道与ID已与first相同）。|

### 返回说明

bool。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_protection.py:692`](../../../src/chronaxis/results/frame_protection.py#L692)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_uncovered"></a>
## `_uncovered`

被改写、但没写在protection里的报文（Q10：不报错，摘要注明未校正）。

```python
_uncovered(edits: tuple, items: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`edits`|tuple|是|无|位置或关键字。EditRequest元组；items (tuple): ProtectionItem元组。|
|`items`|tuple|是|无|位置或关键字。items (tuple): ProtectionItem元组。|

### 返回说明

英文说明的元组，按改写的先后、不重复，例如('VCU1 (0x2AE) on channel 1',)；位段改写的报文写'frames 0x7E8 on channel 1'。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_protection.py:700`](../../../src/chronaxis/results/frame_protection.py#L700)（行号对应 Chronaxis 0.6.0 源码）。
