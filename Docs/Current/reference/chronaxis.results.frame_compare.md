# `chronaxis.results.frame_compare`

两路报文逐帧比对的核心（CAN-TOOLS-02/B2，BL-05）：每帧的内容、配对规则与差异的汇总。

做什么: chronaxis can compare把A、B两边各自按时间归并成一路，逐组交给这里的比对器；比对器把两边的帧配成对，
    找出“内容不同”“时间不同”“只有A有”“只有B有”四类差异，交给DifferenceSink计数、留下明细与写差异表。
一帧的内容: 通道号、报文ID（标准帧与扩展帧不同）、帧型（数据帧、远程帧、错误帧、CAN FD帧）、DLC、数据字节、收发方向，
    CAN FD另有BRS、ESI两个标志；错误帧只比通道、时间与方向。CompareRule.ignore可去掉通道或方向（以及时间，见下）。
按时间比（默认）: 两边各自按时间排好，依次做三步，每一步在相同的key里按时间先后配对（两边从最早的帧开始，
    时间差不超过界限就配上，否则较早的一帧这一步落单），一帧只配一次：
    1. 内容相同、时间差不超过容差tolerance_ns → 相同；
    2. 剩下的帧里，通道、ID、帧型相同（数据、DLC或方向不同）、时间差不超过容差 → 内容不同；
    3. 再剩下的帧里，内容相同、时间差不超过时间窗window_ns，并且两帧之间没有别的同样内容的帧（不论哪一边、配没配上）→ 时间不同；
       这样周期报文缺一帧时不会把后面的帧挨个错开去配（见adjacent_pairs）；
    其余为只有A有、只有B有。
    为了不把整份文件放进内存，时间轴按固定长度分段（_SLAB_NS与时间窗取大者，段界是这个长度的整数倍，不随读取分批变化）：
    两边都读到“段尾＋时间窗＋容差”之后才处理这一段；配对时可看这段之后一个时间窗内的帧，但只确定较早一帧在本段的那些对，
    本段剩下的帧记为只有一边有。所以结果只由数据决定，与读取怎样分批无关；内存只与一段加一个时间窗内的帧数有关。
只比内容（ignore含'time'）: 每个报文（通道＋ID＋帧型）把两边的帧按先后排成两列，像比较两段文字那样对齐（见sequence_operations：
    逐个比到第一处不同，再试A多几帧、B多几帧或几帧不同，哪种能让后面重新对上就按哪种），相同的算相同；对不上的地方两边各有几帧时，
    前几帧一一记为内容不同，多出的记为只有一边有。内容完全相同的帧多了或少了一帧时分不出是哪一帧，记在对齐到的最后。
    按报文分批对齐，每批最多_BLOCK帧，还没读完时留_MARGIN帧到下一批再对，避免把批尾的错位当成差异。
输入输出: numpy数组；不读写文件（差异表由调用方给的写入函数写）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`CompareRule`](#api-CompareRule)|比较口径。|
|[`CompareRule.__post_init__`](#api-CompareRule-__post_init__)|核对口径。|
|[`CompareRule.by_time`](#api-CompareRule-by_time)|是否按时间比。|
|[`_mix`](#api-_mix)|把一列64位整数打散成摘要（splitmix64的收尾步骤）。|
|[`FrameSet`](#api-FrameSet)|一边的一批帧（列式）：比对需要的字段、出处与两种摘要。|
|[`FrameSet.__init__`](#api-FrameSet-__init__)|保存各列。|
|[`FrameSet.__len__`](#api-FrameSet-__len__)|帧数。|
|[`FrameSet.empty`](#api-FrameSet-empty)|没有帧的FrameSet。|
|[`FrameSet.from_batch`](#api-FrameSet-from_batch)|由直接导出交出的一段帧建立FrameSet。|
|[`FrameSet._digest`](#api-FrameSet-_digest)|按比较口径算两种摘要。|
|[`FrameSet.take`](#api-FrameSet-take)|取其中若干帧。|
|[`FrameSet.concatenate`](#api-FrameSet-concatenate)|把几批接起来。|
|[`FrameSet.payload`](#api-FrameSet-payload)|第row帧的数据字节（经典帧按DLC、最多8个；远程帧与错误帧没有）。|
|[`pair_by_key`](#api-pair_by_key)|在相同key里按时间先后配对：两边从最早的帧开始，时间差不超过limit就配上，否则较早的一帧落单、看它的下一帧。|
|[`sequence_operations`](#api-sequence_operations)|把两列摘要对齐，给出与difflib的get_opcodes相同形式的操作（'equal'、'delete'、'insert'、'replace'）。|
|[`adjacent_pairs`](#api-adjacent_pairs)|“时间不同”的配对：内容相同、按时间排在相邻位置（中间没有别的同样内容的帧）、分属两边、都还没配上、时间差不超过window。|
|[`DifferenceTimes`](#api-DifferenceTimes)|一类差异的时刻，给HTML报告的差异位置图用（HTML-REPORT-01/B3）。内存固定：最多留16384个时刻（128 KiB）。|
|[`DifferenceTimes.__init__`](#api-DifferenceTimes-__init__)|建立空的记录。|
|[`DifferenceTimes.add`](#api-DifferenceTimes-add)|收下若干时刻，先后不限。|
|[`DifferenceTimes._thin`](#api-DifferenceTimes-_thin)|分格，每格只留最早与最晚两个时刻。|
|[`DifferenceTimes.items`](#api-DifferenceTimes-items)|按色块图的写法逐个给出时刻，从早到晚。|
|[`DifferenceSink`](#api-DifferenceSink)|收下比对结果：计数、按报文的统计、前DETAIL_LIMIT处差异的明细，以及（要求时）逐处写进差异表。|
|[`DifferenceSink.__init__`](#api-DifferenceSink-__init__)|建立空的汇总。|
|[`DifferenceSink._message`](#api-DifferenceSink-_message)|一帧所属的报文。|
|[`DifferenceSink.count_frames`](#api-DifferenceSink-count_frames)|记下一边参与比较的帧，并按报文累计帧数。|
|[`DifferenceSink.same`](#api-DifferenceSink-same)|记下相同的帧对数。|
|[`DifferenceSink.add`](#api-DifferenceSink-add)|收下一批差异（同一批里按时间先后排好后再记）。|
|[`DifferenceSink._detail`](#api-DifferenceSink-_detail)|一处差异的明细。|
|[`DifferenceSink._detail.frame`](#api-DifferenceSink-_detail-frame)|一边的帧。|
|[`DifferenceSink.identical`](#api-DifferenceSink-identical)|两边是否一帧不差。|
|[`FrameComparer`](#api-FrameComparer)|比对器：接收两边按时间排好的帧，按CompareRule配对，把结果交给DifferenceSink。|
|[`FrameComparer.__init__`](#api-FrameComparer-__init__)|建立空的比对器。|
|[`FrameComparer.add`](#api-FrameComparer-add)|收下一边的一批帧。|
|[`FrameComparer.close_side`](#api-FrameComparer-close_side)|一边读完了。|
|[`FrameComparer.finish`](#api-FrameComparer-finish)|两边都读完后处理剩下的全部帧。|
|[`FrameComparer._process`](#api-FrameComparer-_process)|处理已经可以定案的帧。|
|[`FrameComparer._process_by_time`](#api-FrameComparer-_process_by_time)|按段处理：两边都读到“段尾＋时间窗＋容差”以后，处理最早一帧所在的那一段。|
|[`FrameComparer._slab`](#api-FrameComparer-_slab)|处理早于end的帧：三步配对，只确定较早一帧早于end的对；早于end而没配上的帧记为只有一边有。|
|[`FrameComparer._process_by_order`](#api-FrameComparer-_process_by_order)|只比内容：按报文把两边的帧按先后对齐。|
|[`FrameComparer._groups`](#api-FrameComparer-_groups)|按报文把行号分组（组内保持先后）。|
|[`FrameComparer._align`](#api-FrameComparer-_align)|对齐一个报文在两边的帧。|
|[`time_offset_hint`](#api-time_offset_hint)|“时间不同”大多相差差不多时，给出B相对A的典型时间差（纳秒），用于提示两边时钟不同。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, field
from .channel_map import row_channels
from .direct_frames import FLAG_BRS, FLAG_ESI, FLAG_TX, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE, stacked_data
```

</details>

<a id="api-CompareRule"></a>
## `CompareRule`

比较口径。

tolerance_ns为“同一时刻”的容差（纳秒，默认1微秒）；window_ns为“时间不同”的最大时间差（默认1秒），不小于容差；
ignore为不比的项（'time'、'channel'、'direction'的集合）；lower_ns、upper_ns为只比这段时间（分析时间，含起点不含终点），
None表示那一侧不限。

```python
class CompareRule
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tolerance_ns`|int|否|1000|两帧时间差不超过它就算同一时刻（纳秒）。|
|`window_ns`|int|否|10 ** 9|内容相同、时间差超过容差但不超过它时记为时间不同（纳秒）。|
|`ignore`|frozenset|否|调用 frozenset() 生成|不比的项：'time'、'channel'、'direction'。|
|`lower_ns`|int &#124; None|否|None|只比这个时刻及以后的帧（分析时间纳秒）；None表示不限。|
|`upper_ns`|int &#124; None|否|None|只比这个时刻以前的帧（不含）；None表示不限。|

源码：[`src/chronaxis/results/frame_compare.py:48`](../../../src/chronaxis/results/frame_compare.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CompareRule-__post_init__"></a>
### `CompareRule.__post_init__`

核对口径。

```python
CompareRule.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ValueError为容差、时间窗不是非负整数、时间窗小于容差、ignore有不认识的项。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:62`](../../../src/chronaxis/results/frame_compare.py#L62)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CompareRule-by_time"></a>
### `CompareRule.by_time`

是否按时间比。

```python
CompareRule.by_time: bool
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

源码：[`src/chronaxis/results/frame_compare.py:74`](../../../src/chronaxis/results/frame_compare.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_mix"></a>
## `_mix`

把一列64位整数打散成摘要（splitmix64的收尾步骤）。

```python
_mix(values: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。values为uint64数组。|

### 返回说明

新的uint64数组。

### 异常说明

无。整数乘法按2的64次方取模（numpy无符号整数自然回绕），只用来分组比较，不作加密用途。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_compare.py:79`](../../../src/chronaxis/results/frame_compare.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet"></a>
## `FrameSet`

一边的一批帧（列式）：比对需要的字段、出处与两种摘要。

各数组长度相同：time为分析时间（int64纳秒）；file为来自第几个文件（int32，按这一边文件的先后，从0起）；
ordinal为文件里第几帧（int64，从1起）；channel为通道号（int64，从1起，原帧没有整数通道时为-1）；
ident为报文ID，扩展帧加上EXTENDED_BIT（int64；错误帧为-1）；kind为帧型（uint8，KIND_*）；tx为是否发送方向（bool）；
dlc为DLC编码（uint8，CAN FD帧为数据字节数）；data为数据字节（(n, 宽度) uint8，没有的字节为0；宽度是8的倍数，有CAN FD帧时按最长的一帧取）；
size为数据字节数（int64）；fd为CAN FD标志（uint8，BRS为1、ESI为2）；message为“通道＋ID＋帧型”的摘要，content为整帧内容的摘要（uint64），
两者都按比较口径去掉不比的项后算出。

```python
FrameSet(**arrays: np.ndarray) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('time', 'file', 'ordinal', 'channel', 'ident', 'kind', 'tx', 'dlc', 'data', 'size', 'fd', 'message', 'content')|各列的名字，含义见类说明。|
|`_FIELDS`|类属性|类成员，不作为构造参数填写|__slots__|取子集、接起来时逐列处理的列名，与__slots__相同。|

源码：[`src/chronaxis/results/frame_compare.py:91`](../../../src/chronaxis/results/frame_compare.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-__init__"></a>
### `FrameSet.__init__`

保存各列。

```python
FrameSet.__init__(**arrays: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arrays`|np.ndarray|否|{}|可变关键字。arrays为全部字段（见类说明）。|

#### 返回说明

None。

#### 异常说明

无（调用方保证长度一致）。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:105`](../../../src/chronaxis/results/frame_compare.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-__len__"></a>
### `FrameSet.__len__`

帧数。

```python
FrameSet.__len__() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_compare.py:110`](../../../src/chronaxis/results/frame_compare.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-empty"></a>
### `FrameSet.empty`

没有帧的FrameSet。

```python
FrameSet.empty() -> 'FrameSet'
```

装饰器：`classmethod`。

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

FrameSet。

#### 异常说明

无。

返回类型：[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)。

源码：[`src/chronaxis/results/frame_compare.py:115`](../../../src/chronaxis/results/frame_compare.py#L115)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-from_batch"></a>
### `FrameSet.from_batch`

由直接导出交出的一段帧建立FrameSet。

```python
FrameSet.from_batch(batch: 'FrameBatch', keys: np.ndarray, file: int, first: int, rule: CompareRule) -> 'FrameSet'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|FrameBatch|是|无|位置或关键字。一段帧（带帧字段columns）。|
|`keys`|np.ndarray|是|无|位置或关键字。这段帧的分析时间（int64）。|
|`file`|int|是|无|位置或关键字。这段帧来自这一边的第几个文件（从0起）。|
|`first`|int|是|无|位置或关键字。这段第一帧在文件里的序号（从0起；FrameSet里存为从1起）。|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。比较口径（决定摘要里去掉哪些项）。|

#### 返回说明

FrameSet。

#### 异常说明

ValueError为没有帧字段。整批取列；错误帧与不规整的CAN FD帧逐帧从原帧取（它们在帧字段里只放原帧）。BLF的经典帧固定存8个字节，DLC以外的几个可能是记录设备留下的残值，不是这一帧的数据：清成0再比（BUG-COMPARE-001）。

返回类型：[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)。

源码：[`src/chronaxis/results/frame_compare.py:123`](../../../src/chronaxis/results/frame_compare.py#L123)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-_digest"></a>
### `FrameSet._digest`

按比较口径算两种摘要。

```python
FrameSet._digest(rule: CompareRule) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。比较口径（ignore决定去掉通道或方向）。|

#### 返回说明

None（写入message、content）。

#### 异常说明

无。message＝通道（不比通道时为0）、ID、帧型；content＝message再加DLC、方向（不比方向时不加）、CAN FD标志与数据字节；CAN FD帧再并入数据字节数与第8字节以后的内容：每8个字节算一个数，打散后乘上各自的奇数再相加；全0的不起作用，所以与数据列有多宽无关。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:174`](../../../src/chronaxis/results/frame_compare.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-take"></a>
### `FrameSet.take`

取其中若干帧。

```python
FrameSet.take(selection: 'np.ndarray | slice') -> 'FrameSet'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selection`|np.ndarray &#124; slice|是|无|位置或关键字。selection为下标数组、布尔数组或切片。|

#### 返回说明

新的FrameSet。

#### 异常说明

无。

返回类型：[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)。

源码：[`src/chronaxis/results/frame_compare.py:192`](../../../src/chronaxis/results/frame_compare.py#L192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-concatenate"></a>
### `FrameSet.concatenate`

把几批接起来。

```python
FrameSet.concatenate(parts: 'list[FrameSet]') -> 'FrameSet'
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list[[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)]|是|无|位置或关键字。parts为FrameSet列表（可为空）。|

#### 返回说明

新的FrameSet。

#### 异常说明

无。数据列的宽度取最宽的。

返回类型：[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)。

源码：[`src/chronaxis/results/frame_compare.py:197`](../../../src/chronaxis/results/frame_compare.py#L197)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameSet-payload"></a>
### `FrameSet.payload`

第row帧的数据字节（经典帧按DLC、最多8个；远程帧与错误帧没有）。

```python
FrameSet.payload(row: int) -> bytes
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|int|是|无|位置或关键字。第几帧（从0数）。|

#### 返回说明

bytes。

#### 异常说明

无。

返回类型：bytes。

源码：[`src/chronaxis/results/frame_compare.py:207`](../../../src/chronaxis/results/frame_compare.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-pair_by_key"></a>
## `pair_by_key`

在相同key里按时间先后配对：两边从最早的帧开始，时间差不超过limit就配上，否则较早的一帧落单、看它的下一帧。

```python
pair_by_key(key_a: np.ndarray, time_a: np.ndarray, key_b: np.ndarray, time_b: np.ndarray, limit: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key_a`|np.ndarray|是|无|位置或关键字。A边各帧的key（uint64）。|
|`time_a`|np.ndarray|是|无|位置或关键字。A边各帧的时间（int64），与key_a一一对应。|
|`key_b`|np.ndarray|是|无|位置或关键字。B边各帧的key（uint64）。|
|`time_b`|np.ndarray|是|无|位置或关键字。B边各帧的时间（int64），与key_b一一对应。|
|`limit`|int|是|无|位置或关键字。允许的最大时间差（纳秒）。|

### 返回说明

(A边下标数组, B边下标数组)，一一对应的配对，按A边的key与时间排好。

### 异常说明

无。做法: 两边各按(key, 时间)排好；某个key两边帧数相同、按先后逐个时间差都不超过limit时整组配上（数组运算，大部分帧走这条路）；其余的key逐帧用两个指针走一遍。两条路给出的配对相同。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_compare.py:212`](../../../src/chronaxis/results/frame_compare.py#L212)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-sequence_operations"></a>
## `sequence_operations`

把两列摘要对齐，给出与difflib的get_opcodes相同形式的操作（'equal'、'delete'、'insert'、'replace'）。

```python
sequence_operations(first: np.ndarray, second: np.ndarray) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|np.ndarray|是|无|位置或关键字。A边一列内容摘要（uint64），按先后；second (np.ndarray): B边一列内容摘要（uint64），按先后。|
|`second`|np.ndarray|是|无|位置或关键字。second (np.ndarray): B边一列内容摘要（uint64），按先后。|

### 返回说明

[(操作, i1, i2, j1, j2)]，依次覆盖两列的全部位置。

### 异常说明

无。做法: 先用数组比出连着相同的一段；遇到不同时，试错位1至_RESYNC_SHIFT帧的“A多几帧”“B多几帧”“几帧不同”，取之后连着相同最长的一种（最多看_RESYNC_CHECK帧，至少要4帧或到头；一样长时错位小的优先，同一错位按几帧不同、A多、B多）；都对不上时记1帧不同，接着往下比。不用difflib：周期报文内容常常不变，difflib在大量重复的摘要上会慢到不可用；这里大部分帧走数组比较，与帧数成正比。

返回类型：list。

源码：[`src/chronaxis/results/frame_compare.py:281`](../../../src/chronaxis/results/frame_compare.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-adjacent_pairs"></a>
## `adjacent_pairs`

“时间不同”的配对：内容相同、按时间排在相邻位置（中间没有别的同样内容的帧）、分属两边、都还没配上、时间差不超过window。

```python
adjacent_pairs(content_a: np.ndarray, time_a: np.ndarray, free_a: np.ndarray, content_b: np.ndarray, time_b: np.ndarray, free_b: np.ndarray, window: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`content_a`|np.ndarray|是|无|位置或关键字。A边各帧的内容摘要（uint64），含已经配上的帧（它们挡在中间时两帧就不相邻）。|
|`time_a`|np.ndarray|是|无|位置或关键字。A边各帧的时间（int64）。|
|`free_a`|np.ndarray|是|无|位置或关键字。A边各帧是否还没配上（bool）。|
|`content_b`|np.ndarray|是|无|位置或关键字。B边各帧的内容摘要（uint64），含已经配上的帧。|
|`time_b`|np.ndarray|是|无|位置或关键字。B边各帧的时间（int64）。|
|`free_b`|np.ndarray|是|无|位置或关键字。B边各帧是否还没配上（bool）。|
|`window`|int|是|无|位置或关键字。时间窗（纳秒）。|

### 返回说明

(A边下标数组, B边下标数组)，一一对应。

### 异常说明

无。做法: 两边的帧按(内容, 时间, 边)排成一列；相邻两项满足条件就是一条候选边。连着的几条候选边（A、B、A……交替）从早到晚两两取一条（第1、3、5……条），每帧只配一次。整批数组运算，与读取怎样分批无关。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_compare.py:335`](../../../src/chronaxis/results/frame_compare.py#L335)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceTimes"></a>
## `DifferenceTimes`

一类差异的时刻，给HTML报告的差异位置图用（HTML-REPORT-01/B3）。内存固定：最多留16384个时刻（128 KiB）。

放得下时全部留着。放不下时按时间分格，每格只留最早与最晚两个；格宽是2的整数次方纳秒，从1纳秒起加倍，
直到有时刻的格子不超过4096个。这时格宽不到全部时刻跨度的1/2000（窄一半时有时刻的格子已超过4096个），而图最宽1000个像素列、画的范围不小于这个跨度，
所以一格最多碰到相邻两个像素列，这两列有没有差异由最早与最晚两个时刻就能定：按像素合并的结果与留着全部时刻时相同。
count为一共收下多少个。

```python
DifferenceTimes() -> None
```


源码：[`src/chronaxis/results/frame_compare.py:376`](../../../src/chronaxis/results/frame_compare.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceTimes-__init__"></a>
### `DifferenceTimes.__init__`

建立空的记录。

```python
DifferenceTimes.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:385`](../../../src/chronaxis/results/frame_compare.py#L385)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceTimes-add"></a>
### `DifferenceTimes.add`

收下若干时刻，先后不限。

```python
DifferenceTimes.add(times: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。时刻（int64纳秒）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:392`](../../../src/chronaxis/results/frame_compare.py#L392)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceTimes-_thin"></a>
### `DifferenceTimes._thin`

分格，每格只留最早与最晚两个时刻。

```python
DifferenceTimes._thin() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:402`](../../../src/chronaxis/results/frame_compare.py#L402)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceTimes-items"></a>
### `DifferenceTimes.items`

按色块图的写法逐个给出时刻，从早到晚。

```python
DifferenceTimes.items(limit: int) -> 'Iterator'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`limit`|int|是|无|位置或关键字。图上一行最多单独画几个。|

#### 返回说明

迭代器，每项(时刻, None)。

#### 异常说明

无。很多差异在同一时刻时，留下的可能不到limit个；这时重复最后一个，让总数仍然超过limit，图按“太多”处理。

返回类型：Iterator。

源码：[`src/chronaxis/results/frame_compare.py:414`](../../../src/chronaxis/results/frame_compare.py#L414)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink"></a>
## `DifferenceSink`

收下比对结果：计数、按报文的统计、前DETAIL_LIMIT处差异的明细，以及（要求时）逐处写进差异表。

counts为各类差异与“相同”的帧对数；frames为两边参与比较的帧数；messages为{(通道, ID, 帧型): [A帧数, B帧数, 只有A, 只有B,
内容不同, 时间不同]}；details为明细（dict列表，按时间先后，最多DETAIL_LIMIT项）；time_offsets为“时间不同”各对的B减A时间差的样本
（最多10000个，用来提示两边时钟差）；write_row为None或逐处写差异表的函数（参数为一处差异的dict）；
times为None，或每类差异各一个DifferenceTimes（写HTML报告时才有）。

```python
DifferenceSink(write_row: 'callable | None'=None, *, keep_times: bool=False) -> None
```


源码：[`src/chronaxis/results/frame_compare.py:427`](../../../src/chronaxis/results/frame_compare.py#L427)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-__init__"></a>
### `DifferenceSink.__init__`

建立空的汇总。

```python
DifferenceSink.__init__(write_row: 'callable | None'=None, *, keep_times: bool=False) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`write_row`|callable &#124; None|否|None|位置或关键字。逐处写差异表的函数，None表示不写；keep_times (bool): 是否记下各类差异的时刻。|
|`keep_times`|bool|否|False|仅关键字。keep_times (bool): 是否记下各类差异的时刻。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:436`](../../../src/chronaxis/results/frame_compare.py#L436)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-_message"></a>
### `DifferenceSink._message`

一帧所属的报文。

```python
DifferenceSink._message(frames: FrameSet, row: int) -> tuple
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。一边的帧；row (int): 第几帧（从0数）。|
|`row`|int|是|无|位置或关键字。row (int): 第几帧（从0数）。|

#### 返回说明

(通道, ID, 帧型)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_compare.py:448`](../../../src/chronaxis/results/frame_compare.py#L448)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-count_frames"></a>
### `DifferenceSink.count_frames`

记下一边参与比较的帧，并按报文累计帧数。

```python
DifferenceSink.count_frames(side: int, frames: FrameSet) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side`|int|是|无|位置或关键字。0为A、1为B；frames (FrameSet): 这一边刚收下的帧。|
|`frames`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。frames (FrameSet): 这一边刚收下的帧。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:452`](../../../src/chronaxis/results/frame_compare.py#L452)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-same"></a>
### `DifferenceSink.same`

记下相同的帧对数。

```python
DifferenceSink.same(count: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。这一批里相同的帧对数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:464`](../../../src/chronaxis/results/frame_compare.py#L464)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-add"></a>
### `DifferenceSink.add`

收下一批差异（同一批里按时间先后排好后再记）。

```python
DifferenceSink.add(kinds: list, side_a: FrameSet, rows_a: np.ndarray, side_b: FrameSet, rows_b: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kinds`|list|是|无|位置或关键字。每处差异的类别（DIFFERENCE_KINDS之一）；side_a (FrameSet): A边的帧；rows_a (np.ndarray): 每处差异在A边的行号 （int64，A边没有这一帧时为-1）；side_b (FrameSet): B边的帧；rows_b (np.ndarray): 每处差异在B边的行号（B边没有时为-1）。|
|`side_a`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。side_a (FrameSet): A边的帧|
|`rows_a`|np.ndarray|是|无|位置或关键字。rows_a (np.ndarray): 每处差异在A边的行号     （int64，A边没有这一帧时为-1）|
|`side_b`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。side_b (FrameSet): B边的帧|
|`rows_b`|np.ndarray|是|无|位置或关键字。rows_b (np.ndarray): 每处差异在B边的行号（B边没有时为-1）。|

#### 返回说明

None。

#### 异常说明

write_row的异常。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:468`](../../../src/chronaxis/results/frame_compare.py#L468)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-_detail"></a>
### `DifferenceSink._detail`

一处差异的明细。

```python
DifferenceSink._detail(kind: str, side_a: FrameSet, row_a: int, side_b: FrameSet, row_b: int) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|str|是|无|位置或关键字。差异的类别；side_a (FrameSet): A边的帧；row_a (int): A边的行号（没有时为-1）；|
|`side_a`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。side_a (FrameSet): A边的帧|
|`row_a`|int|是|无|位置或关键字。row_a (int): A边的行号（没有时为-1）|
|`side_b`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。B边的帧；row_b (int): B边的行号（没有时为-1）。|
|`row_b`|int|是|无|位置或关键字。row_b (int): B边的行号（没有时为-1）。|

#### 返回说明

dict（kind、message、a、b，a、b为该边帧的time_ns、file、ordinal、data、dlc、tx或None）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_compare.py:499`](../../../src/chronaxis/results/frame_compare.py#L499)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-_detail-frame"></a>
### `DifferenceSink._detail.frame`

一边的帧。

```python
DifferenceSink._detail.frame(side: FrameSet, row: int) -> 'dict | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。这一边的帧；row (int): 行号，-1表示这一边没有这一帧。|
|`row`|int|是|无|位置或关键字。row (int): 行号，-1表示这一边没有这一帧。|

#### 返回说明

dict或None。

#### 异常说明

无。

返回类型：dict &#124; None。

源码：[`src/chronaxis/results/frame_compare.py:503`](../../../src/chronaxis/results/frame_compare.py#L503)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DifferenceSink-identical"></a>
### `DifferenceSink.identical`

两边是否一帧不差。

```python
DifferenceSink.identical: bool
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

源码：[`src/chronaxis/results/frame_compare.py:514`](../../../src/chronaxis/results/frame_compare.py#L514)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer"></a>
## `FrameComparer`

比对器：接收两边按时间排好的帧，按CompareRule配对，把结果交给DifferenceSink。

用法: 反复调用add(边, FrameSet, 已读到的时间)，一边读完后调用close_side(边)，最后调用finish()。
不变量: pending为两边还没处理的帧（各自按时间不减）；settled为与pending一一对应的“已经配上”标记（下一段的帧可能已在
上一段与较早的帧配上，留在pending里只为挡住“相邻”的判断，不再报告）；horizon为两边“这个时间以前的帧都已交来”的时间；
按时间比时，早于下一段起点的帧都已处理并定案。

```python
FrameComparer(rule: CompareRule, sink: DifferenceSink) -> None
```


源码：[`src/chronaxis/results/frame_compare.py:519`](../../../src/chronaxis/results/frame_compare.py#L519)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-__init__"></a>
### `FrameComparer.__init__`

建立空的比对器。

```python
FrameComparer.__init__(rule: CompareRule, sink: DifferenceSink) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rule`|[CompareRule](chronaxis.results.frame_compare.md#api-CompareRule)|是|无|位置或关键字。比较口径；sink (DifferenceSink): 收下结果的汇总。|
|`sink`|[DifferenceSink](chronaxis.results.frame_compare.md#api-DifferenceSink)|是|无|位置或关键字。sink (DifferenceSink): 收下结果的汇总。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:528`](../../../src/chronaxis/results/frame_compare.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-add"></a>
### `FrameComparer.add`

收下一边的一批帧。

```python
FrameComparer.add(side: int, frames: FrameSet, horizon: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side`|int|是|无|位置或关键字。0为A、1为B；frames (FrameSet)：这一边接下来的帧（按时间不减）；|
|`frames`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。frames (FrameSet)：这一边接下来的帧（按时间不减）|
|`horizon`|int|是|无|位置或关键字。这一边以后交来的帧不早于这个时间。|

#### 返回说明

None。

#### 异常说明

无。口径里给了时间范围时，范围外的帧在这里丢掉，不计数（命令按分析时间筛，不经过这里）。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:537`](../../../src/chronaxis/results/frame_compare.py#L537)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-close_side"></a>
### `FrameComparer.close_side`

一边读完了。

```python
FrameComparer.close_side(side: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side`|int|是|无|位置或关键字。0为A、1为B。|

#### 返回说明

None。

#### 异常说明

同add。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:566`](../../../src/chronaxis/results/frame_compare.py#L566)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-finish"></a>
### `FrameComparer.finish`

两边都读完后处理剩下的全部帧。

```python
FrameComparer.finish() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:571`](../../../src/chronaxis/results/frame_compare.py#L571)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_process"></a>
### `FrameComparer._process`

处理已经可以定案的帧。

```python
FrameComparer._process(final: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`final`|bool|是|无|位置或关键字。两边都读完时为True。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:576`](../../../src/chronaxis/results/frame_compare.py#L576)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_process_by_time"></a>
### `FrameComparer._process_by_time`

按段处理：两边都读到“段尾＋时间窗＋容差”以后，处理最早一帧所在的那一段。

```python
FrameComparer._process_by_time() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:585`](../../../src/chronaxis/results/frame_compare.py#L585)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_slab"></a>
### `FrameComparer._slab`

处理早于end的帧：三步配对，只确定较早一帧早于end的对；早于end而没配上的帧记为只有一边有。

```python
FrameComparer._slab(end: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`end`|int|是|无|位置或关键字。这一段的终点（分析时间，不含）。|

#### 返回说明

None。

#### 异常说明

无。候选为早于end＋时间窗＋容差的帧；晚于end而没定案的帧留在pending里。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:599`](../../../src/chronaxis/results/frame_compare.py#L599)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_process_by_order"></a>
### `FrameComparer._process_by_order`

只比内容：按报文把两边的帧按先后对齐。

```python
FrameComparer._process_by_order(final: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`final`|bool|是|无|位置或关键字。两边都读完时为True。|

#### 返回说明

None。

#### 异常说明

无。还没读完时只在两边待处理的帧都较多时才对齐，减少零碎的小批。每轮先把两边的帧各按报文稳定排序、一次分好组，再逐个报文对齐；相同的帧只计数，不逐帧记明细。

返回类型：None。

源码：[`src/chronaxis/results/frame_compare.py:649`](../../../src/chronaxis/results/frame_compare.py#L649)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_groups"></a>
### `FrameComparer._groups`

按报文把行号分组（组内保持先后）。

```python
FrameComparer._groups(message: np.ndarray) -> dict
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`message`|np.ndarray|是|无|位置或关键字。各帧的报文摘要（uint64）。|

#### 返回说明

{报文摘要(int): 行号数组(int64，按先后)}。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_compare.py:678`](../../../src/chronaxis/results/frame_compare.py#L678)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameComparer-_align"></a>
### `FrameComparer._align`

对齐一个报文在两边的帧。

```python
FrameComparer._align(side_a: FrameSet, in_a: np.ndarray, side_b: FrameSet, in_b: np.ndarray, final: bool, done: list) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`side_a`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。A边待处理的帧；in_a (np.ndarray): 这个报文在A边的行号（按先后）；side_b (FrameSet): B边待处理的帧；|
|`in_a`|np.ndarray|是|无|位置或关键字。in_a (np.ndarray): 这个报文在A边的行号（按先后）|
|`side_b`|[FrameSet](chronaxis.results.frame_compare.md#api-FrameSet)|是|无|位置或关键字。side_b (FrameSet): B边待处理的帧|
|`in_b`|np.ndarray|是|无|位置或关键字。这个报文在B边的行号；final (bool): 两边都读完；done (list): 两边各自是否读完。|
|`final`|bool|是|无|位置或关键字。final (bool): 两边都读完|
|`done`|list|是|无|位置或关键字。done (list): 两边各自是否读完。|

#### 返回说明

(A边用掉的帧数, B边用掉的帧数, 相同的帧对数, [(类别, A行号或-1, B行号或-1)]（只含差异）)。

#### 异常说明

无。还没读完时每批最多对齐_BLOCK帧、留_MARGIN帧到下一批；一边这个报文一帧都没有而另一边已读完时，这一边的帧都定为只有它有。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_compare.py:688`](../../../src/chronaxis/results/frame_compare.py#L688)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_offset_hint"></a>
## `time_offset_hint`

“时间不同”大多相差差不多时，给出B相对A的典型时间差（纳秒），用于提示两边时钟不同。

```python
time_offset_hint(sink: DifferenceSink) -> 'int | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sink`|[DifferenceSink](chronaxis.results.frame_compare.md#api-DifferenceSink)|是|无|位置或关键字。比对结束后的汇总（取time_offsets与各类计数）。|

### 返回说明

时间差的中位数（纳秒）；“时间不同”不到差异的一半，或时间差分散（中间一半的跨度超过中位数的10%且超过1毫秒）时为None。

### 异常说明

无。

返回类型：int &#124; None。

源码：[`src/chronaxis/results/frame_compare.py:755`](../../../src/chronaxis/results/frame_compare.py#L755)（行号对应 Chronaxis 0.7.0 源码）。
