# `chronaxis.sources.file_follow`

分卷首尾接续（VOLUME-JOIN-01，BL-07）：file_merge: move_to_follow 的首末帧读取与平移量计算。

2026-12-15 | [school] liuyaoze。用户确认：后一个文件整体平移，让它的第一帧排在前一个文件最后一帧之后FOLLOW_GAP_NS（1微秒）；
平移量逐个文件累计；用户选了就照做，不加“整秒、1秒以内”等限制，超出建议条件时写英文警告（写进运行清单、转换记录与终端说明）。

输入: 同一来源的各文件读取声明（ASCSpec、BLFSpec，按配置里的先后；已按运行开始规则补好ASC相对时间的逐文件偏移）。
输出: MoveToFollow——平移后的各文件声明、每个文件的平移量（纳秒）与英文说明、警告。
流程:
    1. 每个文件只读开头与结尾，取第一帧、最后一帧的分析时间（运行里比较先后、检查时间回退用的时间；与写出时间只差一个
       同一来源相同的常数）。ASC用直接导出的扫描器（读开头到第一条记录、读文件末尾一段）；BLF读文件头与第一个数据块取第一帧，
       再按对象头跳过各个数据块、只解压最后一个数据块取最后一帧。整批读不认的ASC写法与BLF结构退回逐条读全文件。
       分析时间按文件里的整数值精确计算，不带读取库浮点秒的舍入。
    2. 第1个文件不动；第k个文件的平移量＝前一个文件平移后的最后一帧时间＋1微秒－第k个文件第一帧时间（可正可负）。
       用户确认的方案是间隔取0；实测BLF逐帧读取的时间带读取库浮点秒的舍入（十个真实文件最大116纳秒），间隔为0时后一个文件
       第一帧可能比前一个文件最后一帧早几纳秒，被顺序检查当成时间回退，所以留1微秒（远小于约0.2毫秒的帧间隔）。
    3. 平移换成读取声明：有日期的文件把记录开始时刻（start）设为原日期参照加平移量——写出时间随之平移；按absolute读取时分析时间
       也随start平移，按relative读取时另把平移量加到offset。没有日期的文件把平移量加到offset与逐文件偏移（两者一起决定分析时间
       与写出时间）。这与用户手写逐文件start、offset的效果相同。
约束: 只读输入文件的开头与结尾（退回时读全文件），不写任何文件；不改旧读取链。新写的说明与警告用英文（用户2026-12-15要求）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFFileScanner](chronaxis.results.direct_blf.md#api-BLFFileScanner)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`FileEdges`](#api-FileEdges)|一个文件的首末帧分析时间与日期参照。|
|[`MoveToFollow`](#api-MoveToFollow)|move_to_follow的结果。|
|[`seconds_text`](#api-seconds_text)|把纳秒写成带符号、到微秒的秒数文字。|
|[`file_edges`](#api-file_edges)|读一个文件的首末帧分析时间与日期参照，只读文件开头与结尾。|
|[`read_edges`](#api-read_edges)|逐条读全文件取首末帧分析时间（整批读不认时的退回办法，也供测试独立核对；BLF带读取库浮点秒的舍入）。|
|[`_blf_first_stamp`](#api-_blf_first_stamp)|取BLF第一帧的对象时间（相对文件头开始时刻，纳秒）。|
|[`blf_last_stamp`](#api-blf_last_stamp)|取BLF最后一帧的对象时间（相对文件头开始时刻，纳秒），只解压文件末尾的数据块。|
|[`_last_frame_stamp`](#api-_last_frame_stamp)|在一段对象流里找最后一个报文对象的时间。|
|[`_chain_last`](#api-_chain_last)|从一个起点按对象长度一路往后接，接到末尾时给出其中最后一个报文对象的时间。|
|[`move_to_follow`](#api-move_to_follow)|算出每个文件的平移量并改写读取声明。|
|[`_moved`](#api-_moved)|按平移量改写一个文件的读取声明。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from pathlib import Path
from .asc import ASCSpec
from .blf import BLFSpec
from .frame_kinds import frame_kind, unhandled_kind
```

</details>

<a id="api-FileEdges"></a>
## `FileEdges`

一个文件的首末帧分析时间与日期参照。

first_ns、last_ns为第一帧、最后一帧的分析时间（纳秒），文件没有报文时都为None；
anchor_ns为日期参照（没有日期时为None）；anchor_has_fraction为日期参照是否写到秒以下；
key_base为“分析时间减文件内时间”的固定差，事件报告用它把分析时间换回文件里看到的时间（EVENT-REPORT-01）。

```python
class FileEdges
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|文件路径。|
|`first_ns`|int &#124; None|是|无|第一帧的分析时间（纳秒）；没有报文时为None。|
|`last_ns`|int &#124; None|是|无|最后一帧的分析时间（纳秒）；没有报文时为None。|
|`anchor_ns`|int &#124; None|是|无|日期参照（不带时区的当地时间纳秒）；没有日期时为None。|
|`anchor_has_fraction`|bool|是|无|日期参照是否带小数秒；带小数时“舍到整秒”的前提不成立，平移时写警告。|
|`key_base`|int &#124; None|否|None|文件内时间加它得到分析时间（纳秒）；逐条读全文件的退回办法取不到时为None。|
|`zone_minutes`|int &#124; None|否|None|日期参照所用的时差（分钟）；只有MF4知道，其余为None。|

源码：[`src/chronaxis/sources/file_follow.py:37`](../../../src/chronaxis/sources/file_follow.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-MoveToFollow"></a>
## `MoveToFollow`

move_to_follow的结果。

inputs为平移后的读取声明（与原输入一一对应）；shifts为每个文件的平移量（纳秒，第1个为0）；
notes为写进运行清单与转换记录的英文说明（每个被平移的文件一条，例如“move_to_follow: can_2.blf moved by +0.152402 s”）；warnings为英文警告（超出建议条件时）。

```python
class MoveToFollow
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|平移后的ASCSpec、BLFSpec，与原输入一一对应。|
|`shifts`|tuple[int, ...]|是|无|每个文件的平移量（纳秒），第1个文件为0；正数为往后挪，负数为往前挪。|
|`notes`|tuple[str, ...]|是|无|每个被平移的文件一条英文说明。|
|`warnings`|tuple[str, ...]|是|无|超出建议条件时的英文警告，以“Warning:”开头。|

源码：[`src/chronaxis/sources/file_follow.py:55`](../../../src/chronaxis/sources/file_follow.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-seconds_text"></a>
## `seconds_text`

把纳秒写成带符号、到微秒的秒数文字。

```python
seconds_text(value_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。纳秒。|

### 返回说明

例如'+0.152402 s'、'-0.789000 s'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_follow.py:68`](../../../src/chronaxis/sources/file_follow.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_edges"></a>
## `file_edges`

读一个文件的首末帧分析时间与日期参照，只读文件开头与结尾。

```python
file_edges(spec: 'ASCSpec | BLFSpec', *, full_read: bool=True) -> 'FileEdges | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。一个输入文件的读取声明；|
|`full_read`|bool|否|True|仅关键字。整批读不认的写法是否退回逐条读全文件；为False时这种情况返回None（只用于写警告时不值得读全文件）。|

### 返回说明

FileEdges；full_read为False且只读首尾做不到时为None。

### 异常说明

读取或格式错误原样传出（与正式读取时相同的报错）。

返回类型：[FileEdges](chronaxis.sources.file_follow.md#api-FileEdges) &#124; None。

源码：[`src/chronaxis/sources/file_follow.py:75`](../../../src/chronaxis/sources/file_follow.py#L75)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_edges"></a>
## `read_edges`

逐条读全文件取首末帧分析时间（整批读不认时的退回办法，也供测试独立核对；BLF带读取库浮点秒的舍入）。

```python
read_edges(spec: 'ASCSpec | BLFSpec') -> FileEdges
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。一个输入文件的读取声明。|

### 返回说明

FileEdges。

### 异常说明

读取或格式错误原样传出。

返回类型：[FileEdges](chronaxis.sources.file_follow.md#api-FileEdges)。

源码：[`src/chronaxis/sources/file_follow.py:126`](../../../src/chronaxis/sources/file_follow.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_blf_first_stamp"></a>
## `_blf_first_stamp`

取BLF第一帧的对象时间（相对文件头开始时刻，纳秒）。

```python
_blf_first_stamp(scanner: 'BLFFileScanner') -> 'int | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scanner`|[BLFFileScanner](chronaxis.results.direct_blf.md#api-BLFFileScanner)|是|无|位置或关键字。已打开文件头的扫描器。|

### 返回说明

int；文件里没有报文时为None。

### 异常说明

同扫描器。只读到第一个含报文的数据块为止，读完即关闭生成器。

返回类型：int &#124; None。

源码：[`src/chronaxis/sources/file_follow.py:164`](../../../src/chronaxis/sources/file_follow.py#L164)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-blf_last_stamp"></a>
## `blf_last_stamp`

取BLF最后一帧的对象时间（相对文件头开始时刻，纳秒），只解压文件末尾的数据块。

```python
blf_last_stamp(path: Path) -> 'int | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。BLF文件。|

### 返回说明

int；解析不出时为None（调用方退回逐条读）。

### 异常说明

OSError为读文件失败。做法: 按16字节对象头跳过各个数据块（不解压），记下最后几个数据块的位置；先只解压最后一块，在解压后的对象流里找一个能一路接到末尾的对象起点（数据块之间可能切断一个对象，开头的半个对象要跳过），取其中最后一个报文对象的时间；最后一块里没有报文时把前一块接在前面再找，最多_TAIL_CONTAINERS块。

返回类型：int &#124; None。

源码：[`src/chronaxis/sources/file_follow.py:180`](../../../src/chronaxis/sources/file_follow.py#L180)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_last_frame_stamp"></a>
## `_last_frame_stamp`

在一段对象流里找最后一个报文对象的时间。

```python
_last_frame_stamp(data: bytes) -> object
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。解压后的对象流（开头可能是半个对象）。|

### 返回说明

int纳秒；这段里接得上但没有报文时为None；找不到能接到末尾的起点时为_BROKEN。

### 异常说明

无。

返回类型：object。

源码：[`src/chronaxis/sources/file_follow.py:232`](../../../src/chronaxis/sources/file_follow.py#L232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_chain_last"></a>
## `_chain_last`

从一个起点按对象长度一路往后接，接到末尾时给出其中最后一个报文对象的时间。

```python
_chain_last(data: bytes, start: int) -> object
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。对象流；start (int): 起点（一个“LOBJ”的位置）。|
|`start`|int|是|无|位置或关键字。start (int): 起点（一个“LOBJ”的位置）。|

### 返回说明

int纳秒、None（接到末尾但没有报文）或_BROKEN（接不上，或末尾是不完整的对象）。

### 异常说明

无。规则与直接导出的_walk相同：下一个对象头在上一个对象结束处起8个字节以内；时间单位标志为1时是10微秒，否则是纳秒。

返回类型：object。

源码：[`src/chronaxis/sources/file_follow.py:247`](../../../src/chronaxis/sources/file_follow.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-move_to_follow"></a>
## `move_to_follow`

算出每个文件的平移量并改写读取声明。

```python
move_to_follow(inputs: tuple) -> MoveToFollow
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|tuple|是|无|位置或关键字。同一来源的ASCSpec、BLFSpec（按配置里的先后）。|

### 返回说明

MoveToFollow。

### 异常说明

读取或格式错误原样传出（在读报文之前报出）。警告（照样平移）: 被平移的文件没有日期；日期参照带小数秒；平移量为负（与前一个文件之间原有空档被合拢）；平移量超过1秒；文件里没有报文（不平移，后面的文件接在再前一个文件之后）。

返回类型：[MoveToFollow](chronaxis.sources.file_follow.md#api-MoveToFollow)。

源码：[`src/chronaxis/sources/file_follow.py:275`](../../../src/chronaxis/sources/file_follow.py#L275)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_moved"></a>
## `_moved`

按平移量改写一个文件的读取声明。

```python
_moved(spec: 'ASCSpec | BLFSpec', edge: FileEdges, delta: int) -> 'ASCSpec | BLFSpec'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)|是|无|位置或关键字。原声明；edge (FileEdges): 它的首末帧与日期参照；delta (int): 平移量（纳秒）。|
|`edge`|[FileEdges](chronaxis.sources.file_follow.md#api-FileEdges)|是|无|位置或关键字。edge (FileEdges): 它的首末帧与日期参照|
|`delta`|int|是|无|位置或关键字。delta (int): 平移量（纳秒）。|

### 返回说明

新声明；平移量为0时原样返回。

### 异常说明

平移后超出int64纳秒时由声明的核对报出。规则: 有日期——start设为原日期参照加平移量（写出时间随之平移）；按absolute读取（ASC的epoch、BLF有时区）时分析时间也随start平移，按relative读取时分析时间不看start，另把平移量加到offset。没有日期——平移量加到offset与逐文件偏移。

返回类型：[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)。

源码：[`src/chronaxis/sources/file_follow.py:322`](../../../src/chronaxis/sources/file_follow.py#L322)（行号对应 Chronaxis 0.7.0 源码）。
