# `chronaxis.sources.mdf_records`

MDF 4里未排序的记录与变长数据（MF4-01/A3）。

职责: 数据记录仪为了写得快，把几种记录按到达先后混写在一个数据组里，每条前面带编号；CAN的数据字节还常常另存成变长数据，定长记录里只留它的
    位置。这里把混写的记录按种类分开、把变长数据对回各条记录，整批交出。已排序的数据组也走同一个入口。
输入: MDF4File、数据组、要的通道组与其中的变长通道。输出: 每读完一段交出一个列表，各项是(通道组, RecordBlock, {通道名: (内容矩阵, 长度)})。
流程: 只看编号与变长记录的长度，整批找出各条的起点（见_Layout）；之后全部用numpy按起点整批取。
约束: 不逐条建对象。变长数据须按记录先后存放（记录仪与公开说明都是这样），否则报错。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)、[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)、[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)、[MDFError](chronaxis.sources.mdf_blocks.md#api-MDFError)、[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)、[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)

## 对象导航

|对象|用途|
|---|---|
|[`VariableBlock`](#api-VariableBlock)|一批变长数据：data为uint8数组，starts、lengths为各项内容的起点与长度，keys为各项的编号（在整串里的位置，或第几项），递增。|
|[`VariableBlock.__init__`](#api-VariableBlock-__init__)||
|[`VariableFeed`](#api-VariableFeed)|一个变长通道的内容：陆续收进VariableBlock，再按记录里写的位置整批取出。|
|[`VariableFeed.__init__`](#api-VariableFeed-__init__)||
|[`VariableFeed.add`](#api-VariableFeed-add)|收进一批。|
|[`VariableFeed.ready`](#api-VariableFeed-ready)|这些位置里，从头数有几个的内容已经收到。|
|[`VariableFeed.keys`](#api-VariableFeed-keys)|取一批记录里写的位置。|
|[`VariableFeed.take`](#api-VariableFeed-take)|取出这些位置的内容。|
|[`read_groups`](#api-read_groups)|读一个数据组里要的几个通道组，一趟读完。|
|[`_Pending`](#api-_Pending)|一个要读的通道组：已经分出来、变长内容还没到齐的记录。blocks为记录；feeds与channels一一对应；seen为交出过的条数。|
|[`_Pending.__init__`](#api-_Pending-__init__)||
|[`_Pending.gather`](#api-_Pending-gather)|按起点整批取出记录。|
|[`_Pending._keyed`](#api-_Pending-_keyed)|给新来的记录取出各变长通道的位置。|
|[`_Pending.satisfied`](#api-_Pending-satisfied)|一个变长通道的内容够不够现有的记录用。|
|[`_Pending.emit`](#api-_Pending-emit)|交出内容已经到齐的记录。|
|[`_Pending.finish`](#api-_Pending-finish)|数据读完后核对。|
|[`_stored_values`](#api-_stored_values)|已排序文件里单独存放的变长数据。|
|[`_split`](#api-_split)|把混写的记录按编号分开。|
|[`_walk_chunks`](#api-_walk_chunks)|顺着记录走一遍，一段一段交出各条的起点。|
|[`_Layout`](#api-_Layout)|一份数据里有哪几种记录，以及怎样整批找出每条的起点。|
|[`_Layout.__init__`](#api-_Layout-__init__)||
|[`_Layout.size_at`](#api-_Layout-size_at)|一条记录的字节数。|
|[`_Layout.starts`](#api-_Layout-starts)|从头起一条接一条地找。|
|[`_Layout._repeated`](#api-_Layout-_repeated)|看后面是不是一直重复刚才几条记录的排法。|
|[`_Layout._follow`](#api-_Layout-_follow)|在一个窗口里整批找。|
|[`_Layout._which`](#api-_Layout-_which)|这些位置上的编号是第几种（从1起，0为没有声明）。|
|[`_Layout.split`](#api-_Layout-split)|按编号分开。|
|[`_rows`](#api-_rows)|从若干起点各取同样多的字节。|
|[`_lengths`](#api-_lengths)|取若干位置上的4字节长度。|
|[`_unknown`](#api-_unknown)|遇到没有声明的记录编号。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from bisect import bisect_left
from collections import deque
from collections.abc import Iterator, Mapping
from struct import Struct
from ..results.budget import _release_owned_ram, _reserve_owned_ram
from .mdf_blocks import OFFSETS_OPEN, VLSD_GROUP, MDF4File, MDFChannel, MDFDataGroup, MDFError, MDFGroup, RecordBlock
```

</details>

<a id="api-VariableBlock"></a>
## `VariableBlock`

一批变长数据：data为uint8数组，starts、lengths为各项内容的起点与长度，keys为各项的编号（在整串里的位置，或第几项），递增。

```python
VariableBlock(data: np.ndarray, starts: np.ndarray, lengths: np.ndarray, keys: np.ndarray) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('data', 'starts', 'lengths', 'keys')|仅接受这些属性，含义见类说明。|

源码：[`src/chronaxis/sources/mdf_records.py:26`](../../../src/chronaxis/sources/mdf_records.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableBlock-__init__"></a>
### `VariableBlock.__init__`



```python
VariableBlock.__init__(data: np.ndarray, starts: np.ndarray, lengths: np.ndarray, keys: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。全部内容；starts (np.ndarray): 各项的起点；lengths (np.ndarray): 各项的长度；keys (np.ndarray): 各项的编号。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 各项的起点|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各项的长度|
|`keys`|np.ndarray|是|无|位置或关键字。keys (np.ndarray): 各项的编号。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:31`](../../../src/chronaxis/sources/mdf_records.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed"></a>
## `VariableFeed`

一个变长通道的内容：陆续收进VariableBlock，再按记录里写的位置整批取出。

状态: 只留还可能用到的那几批；count为收过的项数，position为下一项在整串里的位置。by_order为True时记录里的位置不可信（没有回填），
第几条记录就取第几项。

```python
VariableFeed(file: MDF4File, name: str, by_order: bool) -> None
```


源码：[`src/chronaxis/sources/mdf_records.py:36`](../../../src/chronaxis/sources/mdf_records.py#L36)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed-__init__"></a>
### `VariableFeed.__init__`



```python
VariableFeed.__init__(file: MDF4File, name: str, by_order: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件，报错用；name (str): 通道名；by_order (bool): 见类说明。|
|`name`|str|是|无|位置或关键字。name (str): 通道名|
|`by_order`|bool|是|无|位置或关键字。by_order (bool): 见类说明。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:43`](../../../src/chronaxis/sources/mdf_records.py#L43)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed-add"></a>
### `VariableFeed.add`

收进一批。

```python
VariableFeed.add(data: np.ndarray, starts: np.ndarray, lengths: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；starts (np.ndarray): 各项长度字段的位置；lengths (np.ndarray): 各项内容的长度。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 各项长度字段的位置|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各项内容的长度。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:49`](../../../src/chronaxis/sources/mdf_records.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed-ready"></a>
### `VariableFeed.ready`

这些位置里，从头数有几个的内容已经收到。

```python
VariableFeed.ready(keys: np.ndarray) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`keys`|np.ndarray|是|无|位置或关键字。各条记录里的位置，不减。|

#### 返回说明

int。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_records.py:59`](../../../src/chronaxis/sources/mdf_records.py#L59)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed-keys"></a>
### `VariableFeed.keys`

取一批记录里写的位置。

```python
VariableFeed.keys(block: RecordBlock, channel: MDFChannel, id_bytes: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)|是|无|位置或关键字。记录；channel (MDFChannel): 变长通道；id_bytes (int): 记录编号字节数。|
|`channel`|[MDFChannel](chronaxis.sources.mdf_blocks.md#api-MDFChannel)|是|无|位置或关键字。channel (MDFChannel): 变长通道|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 记录编号字节数。|

#### 返回说明

int64数组。

#### 异常说明

MDFError为位置倒退。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_records.py:63`](../../../src/chronaxis/sources/mdf_records.py#L63)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-VariableFeed-take"></a>
### `VariableFeed.take`

取出这些位置的内容。

```python
VariableFeed.take(keys: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`keys`|np.ndarray|是|无|位置或关键字。位置，都已收到。|

#### 返回说明

(uint8矩阵，短的右边补0；int64长度)。

#### 异常说明

MDFError为位置上没有内容。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_records.py:74`](../../../src/chronaxis/sources/mdf_records.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_groups"></a>
## `read_groups`

读一个数据组里要的几个通道组，一趟读完。

```python
read_groups(file: MDF4File, item: MDFDataGroup, wanted: Mapping) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；item (MDFDataGroup): 数据组；wanted (Mapping): MDFGroup→要取内容的变长通道（MDFChannel元组，可以为空）。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组|
|`wanted`|Mapping|是|无|位置或关键字。wanted (Mapping): MDFGroup→要取内容的变长通道（MDFChannel元组，可以为空）。|

### 返回说明

迭代器，每读完一段交出一个列表（可以为空），各项是(MDFGroup, RecordBlock, {通道名: (内容矩阵, 长度)})。同一组的严格按记录先后；一个列表里各组的记录来自文件的同一段，彼此的先后要靠时间判断。

### 异常说明

MDFError为结构不对、编号没有声明、记录数或内容对不上；其余见MDF4File.plain_parts。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_records.py:100`](../../../src/chronaxis/sources/mdf_records.py#L100)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending"></a>
## `_Pending`

一个要读的通道组：已经分出来、变长内容还没到齐的记录。blocks为记录；feeds与channels一一对应；seen为交出过的条数。

```python
_Pending(file: MDF4File, item: MDFDataGroup, group: MDFGroup, channels: tuple) -> None
```


源码：[`src/chronaxis/sources/mdf_records.py:141`](../../../src/chronaxis/sources/mdf_records.py#L141)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-__init__"></a>
### `_Pending.__init__`



```python
_Pending.__init__(file: MDF4File, item: MDFDataGroup, group: MDFGroup, channels: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。所在的文件；item (MDFDataGroup): 数据组；group (MDFGroup): 通道组；channels (tuple): 变长通道。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组|
|`group`|[MDFGroup](chronaxis.sources.mdf_blocks.md#api-MDFGroup)|是|无|位置或关键字。group (MDFGroup): 通道组|
|`channels`|tuple|是|无|位置或关键字。channels (tuple): 变长通道。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:144`](../../../src/chronaxis/sources/mdf_records.py#L144)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-gather"></a>
### `_Pending.gather`

按起点整批取出记录。

```python
_Pending.gather(data: np.ndarray, starts: np.ndarray) -> RecordBlock
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；starts (np.ndarray): 各条的起点。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 各条的起点。|

#### 返回说明

RecordBlock。

#### 异常说明

无。

返回类型：[RecordBlock](chronaxis.sources.mdf_blocks.md#api-RecordBlock)。

源码：[`src/chronaxis/sources/mdf_records.py:152`](../../../src/chronaxis/sources/mdf_records.py#L152)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-_keyed"></a>
### `_Pending._keyed`

给新来的记录取出各变长通道的位置。

```python
_Pending._keyed() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

见VariableFeed.keys。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:161`](../../../src/chronaxis/sources/mdf_records.py#L161)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-satisfied"></a>
### `_Pending.satisfied`

一个变长通道的内容够不够现有的记录用。

```python
_Pending.satisfied(feed: VariableFeed) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`feed`|[VariableFeed](chronaxis.sources.mdf_records.md#api-VariableFeed)|是|无|位置或关键字。通道。|

#### 返回说明

bool。

#### 异常说明

见VariableFeed.keys。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf_records.py:167`](../../../src/chronaxis/sources/mdf_records.py#L167)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-emit"></a>
### `_Pending.emit`

交出内容已经到齐的记录。

```python
_Pending.emit() -> Iterator
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

迭代器，各项见read_groups。

#### 异常说明

见VariableFeed.take。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_records.py:173`](../../../src/chronaxis/sources/mdf_records.py#L173)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pending-finish"></a>
### `_Pending.finish`

数据读完后核对。

```python
_Pending.finish(sorted_group: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sorted_group`|bool|是|无|位置或关键字。是否已排序（条数由record_blocks核对过）。|

#### 返回说明

None。

#### 异常说明

MDFError为正常结束的文件里内容缺失或条数与声明不符。没有正常结束的文件只记一条说明。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:192`](../../../src/chronaxis/sources/mdf_records.py#L192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_stored_values"></a>
## `_stored_values`

已排序文件里单独存放的变长数据。

```python
_stored_values(file: MDF4File, at: int) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；at (int): 数据的位置。|
|`at`|int|是|无|位置或关键字。at (int): 数据的位置。|

### 返回说明

迭代器，每项是VariableFeed.add的三个参数。

### 异常说明

MDFError。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_records.py:206`](../../../src/chronaxis/sources/mdf_records.py#L206)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_split"></a>
## `_split`

把混写的记录按编号分开。

```python
_split(file: MDF4File, item: MDFDataGroup) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；item (MDFDataGroup): 数据组。|
|`item`|[MDFDataGroup](chronaxis.sources.mdf_blocks.md#api-MDFDataGroup)|是|无|位置或关键字。item (MDFDataGroup): 数据组。|

### 返回说明

迭代器，每项(uint8数组, {编号: 起点数组})。

### 异常说明

MDFError。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_records.py:213`](../../../src/chronaxis/sources/mdf_records.py#L213)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_walk_chunks"></a>
## `_walk_chunks`

顺着记录走一遍，一段一段交出各条的起点。

```python
_walk_chunks(file: MDF4File, at: int, kind: bytes, id_bytes: int, sizes: dict) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；at (int): 数据的位置；kind (bytes): 数据块的种类；id_bytes (int): 编号字节数，0时只有一种（编号当作0）；|
|`at`|int|是|无|位置或关键字。at (int): 数据的位置|
|`kind`|bytes|是|无|位置或关键字。kind (bytes): 数据块的种类|
|`id_bytes`|int|是|无|位置或关键字。id_bytes (int): 编号字节数，0时只有一种（编号当作0）|
|`sizes`|dict|是|无|位置或关键字。编号→一条的字节数（含编号），0表示变长（编号后是4字节长度与内容）。|

### 返回说明

迭代器，每项(uint8数组, {编号: 起点数组})。

### 异常说明

MDFError为编号没有声明、数据在一条记录中间结束；没有正常结束的文件改为记一条说明。

返回类型：Iterator。

源码：[`src/chronaxis/sources/mdf_records.py:223`](../../../src/chronaxis/sources/mdf_records.py#L223)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout"></a>
## `_Layout`

一份数据里有哪几种记录，以及怎样整批找出每条的起点。

做法: 每条记录的起点要顺着前一条的长度才知道，逐条走很慢。这里先把所有“看起来像起点”的位置都找出来（编号是声明过的），算出各自的下一条
    在哪里；没有谁指向的位置不会是起点，去掉。剩下的位置里，只要从开头起每个位置的下一条恰好就是后面那个位置，这一串就一定是对的；
    接不上的地方跳到它真正指向的位置继续。所以结果与逐条走完全相同，与猜得准不准无关。
    报文大多一样长，这时后面一长段只是重复前几条的排法：核对每一遍的编号与长度都相同，就一次认完（见_repeated）。

```python
_Layout(id_bytes: int, sizes: dict) -> None
```


源码：[`src/chronaxis/sources/mdf_records.py:255`](../../../src/chronaxis/sources/mdf_records.py#L255)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-__init__"></a>
### `_Layout.__init__`



```python
_Layout.__init__(id_bytes: int, sizes: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`id_bytes`|int|是|无|位置或关键字。见_walk_chunks。|
|`sizes`|dict|是|无|位置或关键字。id_bytes (int)、sizes (dict): 见_walk_chunks。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/sources/mdf_records.py:264`](../../../src/chronaxis/sources/mdf_records.py#L264)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-size_at"></a>
### `_Layout.size_at`

一条记录的字节数。

```python
_Layout.size_at(data: np.ndarray, position: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；position (int): 起点。|
|`position`|int|是|无|位置或关键字。position (int): 起点。|

#### 返回说明

int；编号没有声明为-1，数据在编号或长度字段中间结束为0。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/sources/mdf_records.py:275`](../../../src/chronaxis/sources/mdf_records.py#L275)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-starts"></a>
### `_Layout.starts`

从头起一条接一条地找。

```python
_Layout.starts(data: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8，第一个字节是一条记录的起点。|

#### 返回说明

(各条完整记录的起点，停下的位置)；停在不完整的最后一条、没有声明的编号，或末尾。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_records.py:285`](../../../src/chronaxis/sources/mdf_records.py#L285)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-_repeated"></a>
### `_Layout._repeated`

看后面是不是一直重复刚才几条记录的排法。

```python
_Layout._repeated(data: np.ndarray, starts: np.ndarray, position: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；starts (np.ndarray): 刚找到的起点；position (int): 下一条的起点。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 刚找到的起点|
|`position`|int|是|无|位置或关键字。position (int): 下一条的起点。|

#### 返回说明

(各条起点，走过的字节数)；不重复或重复得太少时走过0个字节。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_records.py:310`](../../../src/chronaxis/sources/mdf_records.py#L310)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-_follow"></a>
### `_Layout._follow`

在一个窗口里整批找。

```python
_Layout._follow(data: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8，第一个字节是一条记录的起点。|

#### 返回说明

(各条完整记录的起点，停下的位置)；第一条就认不出时停下的位置是0。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/sources/mdf_records.py:338`](../../../src/chronaxis/sources/mdf_records.py#L338)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-_which"></a>
### `_Layout._which`

这些位置上的编号是第几种（从1起，0为没有声明）。

```python
_Layout._which(data: np.ndarray, places: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；places (np.ndarray): 位置，后面的编号是完整的。|
|`places`|np.ndarray|是|无|位置或关键字。places (np.ndarray): 位置，后面的编号是完整的。|

#### 返回说明

uint16数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_records.py:390`](../../../src/chronaxis/sources/mdf_records.py#L390)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Layout-split"></a>
### `_Layout.split`

按编号分开。

```python
_Layout.split(data: np.ndarray, starts: np.ndarray) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；starts (np.ndarray): 各条的起点。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 各条的起点。|

#### 返回说明

{编号: 起点数组}。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/sources/mdf_records.py:399`](../../../src/chronaxis/sources/mdf_records.py#L399)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rows"></a>
## `_rows`

从若干起点各取同样多的字节。

```python
_rows(data: np.ndarray, starts: np.ndarray, width: int) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；starts (np.ndarray): 起点，不减；width (int): 字节数。|
|`starts`|np.ndarray|是|无|位置或关键字。starts (np.ndarray): 起点，不减|
|`width`|int|是|无|位置或关键字。width (int): 字节数。|

### 返回说明

新的uint8矩阵；超出data末尾的部分是0。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_records.py:412`](../../../src/chronaxis/sources/mdf_records.py#L412)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_lengths"></a>
## `_lengths`

取若干位置上的4字节长度。

```python
_lengths(data: np.ndarray, at: np.ndarray) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|np.ndarray|是|无|位置或关键字。uint8；at (np.ndarray): 位置，都在范围内。|
|`at`|np.ndarray|是|无|位置或关键字。at (np.ndarray): 位置，都在范围内。|

### 返回说明

int64数组。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/sources/mdf_records.py:430`](../../../src/chronaxis/sources/mdf_records.py#L430)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unknown"></a>
## `_unknown`

遇到没有声明的记录编号。

```python
_unknown(file: MDF4File, key: int, left: int) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`file`|[MDF4File](chronaxis.sources.mdf_blocks.md#api-MDF4File)|是|无|位置或关键字。文件；key (int): 编号；left (int): 后面还有几个字节。|
|`key`|int|是|无|位置或关键字。key (int): 编号|
|`left`|int|是|无|位置或关键字。left (int): 后面还有几个字节。|

### 返回说明

True（没有正常结束的文件，记一条说明后停止读取）。

### 异常说明

MDFError为正常结束的文件。

返回类型：bool。

源码：[`src/chronaxis/sources/mdf_records.py:435`](../../../src/chronaxis/sources/mdf_records.py#L435)（行号对应 Chronaxis 0.7.0 源码）。
