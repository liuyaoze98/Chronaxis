# `chronaxis.results.decoded_mf4`

解码后的值写成MF4（MF4-01/D1）：边读边写，存原始码加换算。

输入: 与写CSV相同的请求与只读计划；按列解码由results.frame_decoding给出，每批按信号组交来。
输出: 暂存文件夹里的一个<name>.mf4与记录的内容；移进结果目录、写记录、失败时清理由results.decoded_csv.write_decoded做。
分组: 同一报文、同一多路分支的信号放在一组，共用一条时间轴。组名为“CAN通道.报文名”，多路分支再加上选择信号的取值，例如
    CAN1.BMS_Status、CAN1.MuxMsg.Page=1；按位定位的信号用报文ID，例如CAN1.0x7E8。
取值: 存能装下原始码的最小整数，系数、偏移、单位与取值表写成通道的换算；IEEE浮点信号存浮点数；超过8个字节的位段存原字节。
    帧比DBC短、放不下某个信号时，这条记录里该信号标为无效。
时间: 整数纳秒，从文件头的开始时刻算起；开始时刻与写CSV时秒数的零点相同，所以两种格式里的秒数一样。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[MF4Field](chronaxis.results.mf4_writer.md#api-MF4Field)、[MF4Output](chronaxis.results.mf4_writer.md#api-MF4Output)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)

## 对象导航

|对象|用途|
|---|---|
|[`signal_field`](#api-signal_field)|一个信号写成什么样的通道。|
|[`group_name`](#api-group_name)|信号所在的组名。|
|[`SignalGroups`](#api-SignalGroups)|把解出的取值写进一个MF4文件。用法: begin一次，take若干次（FrameDecoder.decode的sink），finish；出错时close。|
|[`SignalGroups.__init__`](#api-SignalGroups-__init__)||
|[`SignalGroups.begin`](#api-SignalGroups-begin)|定下时间的零点。|
|[`SignalGroups.take`](#api-SignalGroups-take)|写一组信号的一段取值。|
|[`SignalGroups.finish`](#api-SignalGroups-finish)|写完剩余的记录与说明，各组按通道、报文ID排。|
|[`SignalGroups.close`](#api-SignalGroups-close)|退还内存与线程；可以重复调用。|
|[`write_groups`](#api-write_groups)|在暂存文件夹里写出<name>.mf4。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .budget import ResourceBudget
from .mf4_writer import BYTES, FLOAT, SIGNED, UNSIGNED, MF4Field, MF4Output
```

</details>

<a id="api-signal_field"></a>
## `signal_field`

一个信号写成什么样的通道。

```python
signal_field(column: 'DecodedColumn') -> MF4Field
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn|是|无|位置或关键字。信号。|

### 返回说明

MF4Field。

### 异常说明

无。

返回类型：[MF4Field](chronaxis.results.mf4_writer.md#api-MF4Field)。

源码：[`src/chronaxis/results/decoded_mf4.py:24`](../../../src/chronaxis/results/decoded_mf4.py#L24)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-group_name"></a>
## `group_name`

信号所在的组名。

```python
group_name(column: 'DecodedColumn') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|DecodedColumn|是|无|位置或关键字。组里任一个信号。|

### 返回说明

例如'CAN1.MuxMsg.Page=1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/decoded_mf4.py:34`](../../../src/chronaxis/results/decoded_mf4.py#L34)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups"></a>
## `SignalGroups`

把解出的取值写进一个MF4文件。用法: begin一次，take若干次（FrameDecoder.decode的sink），finish；出错时close。

状态: first、last为写过的最早、最晚时刻；_groups为SignalSet到（MF4的组, 各列在记录里的类型）。

```python
SignalGroups(stream: object, budget: ResourceBudget) -> None
```


源码：[`src/chronaxis/results/decoded_mf4.py:41`](../../../src/chronaxis/results/decoded_mf4.py#L41)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups-__init__"></a>
### `SignalGroups.__init__`



```python
SignalGroups.__init__(stream: object, budget: ResourceBudget) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|object|是|无|位置或关键字。可定位的二进制输出流；budget (ResourceBudget): 内存与磁盘额度。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。budget (ResourceBudget): 内存与磁盘额度。|

#### 返回说明

None。

#### 异常说明

写文件与额度错误。

返回类型：None。

源码：[`src/chronaxis/results/decoded_mf4.py:47`](../../../src/chronaxis/results/decoded_mf4.py#L47)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups-begin"></a>
### `SignalGroups.begin`

定下时间的零点。

```python
SignalGroups.begin(start_ns: 'int | None', zone: 'tuple | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start_ns`|int &#124; None|是|无|位置或关键字。日期行（当地时刻，纳秒），来源没有日期时为None；zone (tuple &#124; None): 见MF4Output.finish。|
|`zone`|tuple &#124; None|是|无|位置或关键字。zone (tuple &#124; None): 见MF4Output.finish。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/decoded_mf4.py:54`](../../../src/chronaxis/results/decoded_mf4.py#L54)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups-take"></a>
### `SignalGroups.take`

写一组信号的一段取值。

```python
SignalGroups.take(group: 'SignalSet', times: np.ndarray, values: list) -> None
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

写文件与额度错误。

返回类型：None。

源码：[`src/chronaxis/results/decoded_mf4.py:58`](../../../src/chronaxis/results/decoded_mf4.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups-finish"></a>
### `SignalGroups.finish`

写完剩余的记录与说明，各组按通道、报文ID排。

```python
SignalGroups.finish() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

见MF4Output.finish。

返回类型：None。

源码：[`src/chronaxis/results/decoded_mf4.py:80`](../../../src/chronaxis/results/decoded_mf4.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalGroups-close"></a>
### `SignalGroups.close`

退还内存与线程；可以重复调用。

```python
SignalGroups.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/decoded_mf4.py:85`](../../../src/chronaxis/results/decoded_mf4.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_groups"></a>
## `write_groups`

在暂存文件夹里写出<name>.mf4。

```python
write_groups(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str, pairs: list, check_cancel: 'Callable[[], None] | None', folder: Path, created: 'datetime') -> tuple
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
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。取消检查；细节都见decoded_csv.write_decoded；folder (Path): 本次的暂存文件夹；created (datetime): 开始时间。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。folder (Path): 本次的暂存文件夹|
|`created`|datetime|是|无|位置或关键字。created (datetime): 开始时间。|

### 返回说明

([文件名], 记录的内容, 全部信号的DecodedColumn，按列的先后)。

### 异常说明

见decoded_csv.write_decoded；ValueError为开始时刻早于1970年。

返回类型：tuple。

源码：[`src/chronaxis/results/decoded_mf4.py:91`](../../../src/chronaxis/results/decoded_mf4.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-82"></a>
### 第82行匿名函数

```python
lambda item: item[0].columns[0].order
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
