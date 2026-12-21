# `chronaxis.input_overview`

只读概览输入文件：写分析配置前看清报文、时间范围、DBC信号单位与取值范围。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B2：评测中AI为看懂输入，常直接读原始日志/DBC或自写脚本逐行解析ASC；
本模块提供`python -m chronaxis inspect`的实现。
输入：ASC/BLF文件（可选DBC，按通道或对全部通道解码）或已解码信号CSV；输出：可直接json.dumps的概览字典。
流程：ASC/BLF用既有ASCRead/BLFRead按默认relative时间参照逐条读取（不改读取或解码实现），
按通道与报文ID累计帧数、首末时刻、最小/最大间隔与DLC；给了DBC时用同一cantools解码（decode_choices=False，
scaling=True，与fast一致）累计各信号最小/最大值。CSV只统计表头、行数及各列非空数与数值最小/最大，
不猜时间列含义；原始报文CSV不解析帧。
副作用：只读打开所给文件，每次调用扫描一遍；不写文件、不缓存。所有内存与报文ID/信号数成正比，与帧数无关。

CAN-TOOLS-01/B1（2026-12-15 | [school] liuyaoze，BL-06）补充：
- 输入可写目录与通配符，展开规则与配置的paths、转换命令相同（目录按自然序）。
- 每个ASC/BLF文件另给文件里记录的起止时间（有日期写日期时间，没有日期写每行开头或距文件头的秒数，
  正是转换命令--range要写的时间）、数据帧/CAN FD帧/扩展帧计数与各通道帧数。
- 给了两个及以上ASC/BLF文件时另给“分卷”：每卷记录起止、与上一卷交叠或相隔多少，以及chronaxis run与
  chronaxis can convert的文件衔接方式（调用运行开始时的同一段判断代码，只读文件开头）。
VOLUME-JOIN-01/C4（2026-12-15 | [school] liuyaoze，BL-07）：auto已删去。分卷一节改为给出没写file_merge时（默认merge_by_time）
运行与转换会怎样（或会报的错），以及选move_to_follow时每卷的平移量与警告；都调用运行开始时的同一段代码。新写的文字用英文。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`_clock_text`](#api-_clock_text)|把一天内的纳秒写成时刻文字。|
|[`recorded_text`](#api-recorded_text)|把文件里记录的时间写成文字。|
|[`_short`](#api-_short)|文本显示用：小数超过6位（微秒以下）时截到6位，免得纳秒位数让各行长短不一。|
|[`_span_text`](#api-_span_text)|把记录起止写成一段文字（文本显示用，最细到微秒）；同一天时终点只写时刻。|
|[`_local_text`](#api-_local_text)|把不带时区的当地时间纳秒写成ISO文本。|
|[`_milliseconds`](#api-_milliseconds)|把整数纳秒间隔写成毫秒数值。|
|[`parse_dbc_options`](#api-parse_dbc_options)|解析--dbc参数。|
|[`_MessageStats`](#api-_MessageStats)|一个(通道, ID, 扩展帧, FD)组合的累计量。|
|[`_MessageStats.__init__`](#api-_MessageStats-__init__)|建立空累计量。|
|[`_MessageStats.add`](#api-_MessageStats-add)|计入一帧的时间与DLC。|
|[`_MessageStats.add_many`](#api-_MessageStats-add_many)|计入同一报文按文件顺序排好的一批帧，结果与逐帧调用add相同。|
|[`_MessageStats.decoded`](#api-_MessageStats-decoded)|计入一帧解码后的信号值。|
|[`_Scan`](#api-_Scan)|一个ASC/BLF文件的概览累计量：逐帧计入（record）或按块计入（blocks），两种方式得到的各项相同。|
|[`_Scan.__init__`](#api-_Scan-__init__)|建立空累计量。|
|[`_Scan.record`](#api-_Scan-record)|计入一条记录。|
|[`_Scan.columns`](#api-_Scan-columns)|计入ASC读取器整段解析出的一批经典数据帧（PERF-ROUND3-01/G5）。|
|[`_Scan._frames`](#api-_Scan-_frames)|按报文分组计入一批经典帧，结果与逐帧调用record相同。|
|[`_Scan.blocks`](#api-_Scan-blocks)|按块统计一个BLF文件的全部帧（PERF-ROUND3-01/G5），不为每一帧建记录对象。|
|[`_decoder_index`](#api-_decoder_index)|按(ID, 扩展帧)建立DBC报文索引。|
|[`overview_can`](#api-overview_can)|逐条读取一个ASC/BLF文件并累计概览。|
|[`_scan_can`](#api-_scan_can)|逐条读取一个ASC/BLF文件并累计概览，另给记录时间首末纳秒供分卷比较。|
|[`_csv_cell`](#api-_csv_cell)|把一个单元格计入它所在列的统计。|
|[`_csv_column`](#api-_csv_column)|把一批单元格整列计入统计；这一批不能整列处理时什么都不改并返回False，由调用方逐个单元格处理。|
|[`overview_csv`](#api-overview_csv)|统计已解码信号CSV的表头、行数及各列非空数与数值范围。|
|[`overview`](#api-overview)|依次概览多个输入文件；某个文件失败时记录原因并继续其余文件。|
|[`_expand_inputs`](#api-_expand_inputs)|展开inspect的输入：目录与通配符按配置paths的同一规则展开，明确的文件原样保留。|
|[`_volumes`](#api-_volumes)|把读到的各ASC/BLF文件当作同一次记录的分卷，给出相邻两卷的关系与运行时的衔接方式。|
|[`_same_time`](#api-_same_time)|找出同时录制的文件对（CHANNEL-MERGE-01）。|
|[`_same_time_lines`](#api-_same_time_lines)|同时录制的一对文件的说明（英文，CHANNEL-MERGE-01）。|
|[`overview_text`](#api-overview_text)|把概览写成英文文本：每个文件一组，每行一项；有分卷时最后列分卷。|
|[`_can_lines`](#api-_can_lines)|一个ASC/BLF文件的概要几行（报文明细之前）。|
|[`_volume_lines`](#api-_volume_lines)|分卷一节：每卷两行（序号与文件名及与上一卷的关系；记录起止），最后是衔接方式与说明。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import date, datetime, timedelta
from pathlib import Path
from decimal import Decimal
from .results.readable_format import seconds
from .sources.file_follow import seconds_text
```

</details>

<a id="api-_clock_text"></a>
## `_clock_text`

把一天内的纳秒写成时刻文字。

```python
_clock_text(value_ns: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。记录时间纳秒（以1970-01-01零点为零）。|

### 返回说明

(天序号int, 时刻文字str)；时刻至少到毫秒，有更细的小数时到实际位数，例如'04:02:22.152431'。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/input_overview.py:37`](../../../src/chronaxis/input_overview.py#L37)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-recorded_text"></a>
## `recorded_text`

把文件里记录的时间写成文字。

```python
recorded_text(value_ns: int | None, dated: bool) -> str | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int &#124; None|是|无|位置或关键字。记录时间纳秒；None表示没有报文。|
|`dated`|bool|是|无|位置或关键字。文件有日期（ASC日期行或BLF文件头）为True，此时写日期时间；否则写秒数。|

### 返回说明

文字，例如'2026-07-03 04:02:22.152'或'0.450'；value_ns为None时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/input_overview.py:51`](../../../src/chronaxis/input_overview.py#L51)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_short"></a>
## `_short`

文本显示用：小数超过6位（微秒以下）时截到6位，免得纳秒位数让各行长短不一。

```python
_short(text: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。recorded_text的结果。|

### 返回说明

文字。

### 异常说明

无。JSON里仍是完整的记录时间。

返回类型：str。

源码：[`src/chronaxis/input_overview.py:69`](../../../src/chronaxis/input_overview.py#L69)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_span_text"></a>
## `_span_text`

把记录起止写成一段文字（文本显示用，最细到微秒）；同一天时终点只写时刻。

```python
_span_text(start: str, end: str, dated: bool) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|str|是|无|位置或关键字。起点文字（recorded_text的结果）；end (str): 终点文字；dated (bool): 是否为日期时间写法。|
|`end`|str|是|无|位置或关键字。end (str): 终点文字|
|`dated`|bool|是|无|位置或关键字。dated (bool): 是否为日期时间写法。|

### 返回说明

例如'2026-07-03 03:59:06.000 ~ 04:02:22.152401'，或'0.000 ~ 0.450 s'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/input_overview.py:78`](../../../src/chronaxis/input_overview.py#L78)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_local_text"></a>
## `_local_text`

把不带时区的当地时间纳秒写成ISO文本。

```python
_local_text(value: int | None) -> str | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; None|是|无|位置或关键字。value为整数纳秒或None。|

### 返回说明

文本或None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/input_overview.py:93`](../../../src/chronaxis/input_overview.py#L93)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_milliseconds"></a>
## `_milliseconds`

把整数纳秒间隔写成毫秒数值。

```python
_milliseconds(value: int | None) -> float | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; None|是|无|位置或关键字。value为整数纳秒或None。|

### 返回说明

float或None。

### 异常说明

无。

返回类型：float &#124; None。

源码：[`src/chronaxis/input_overview.py:103`](../../../src/chronaxis/input_overview.py#L103)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-parse_dbc_options"></a>
## `parse_dbc_options`

解析--dbc参数。

```python
parse_dbc_options(values: list[str] | None) -> dict[int | None, Path]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list[str] &#124; None|是|无|位置或关键字。values为文本列表，每项为“DBC路径”（用于全部通道）或“通道=DBC路径”（通道从1开始）。|

### 返回说明

{通道号或None: Path}，None表示全部通道。

### 异常说明

ValueError为通道不是正整数或同一通道重复指定。

返回类型：dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]。

源码：[`src/chronaxis/input_overview.py:108`](../../../src/chronaxis/input_overview.py#L108)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_MessageStats"></a>
## `_MessageStats`

一个(通道, ID, 扩展帧, FD)组合的累计量。

状态: count帧数；first/last首末分析时刻（整数纳秒）；最小/最大相邻间隔；DLC集合；
signals为信号名到[解码次数, 最小值, 最大值]；decode_errors为解码失败帧数。不保存逐帧数据。

```python
_MessageStats()
```


源码：[`src/chronaxis/input_overview.py:131`](../../../src/chronaxis/input_overview.py#L131)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_MessageStats-__init__"></a>
### `_MessageStats.__init__`

建立空累计量。

```python
_MessageStats.__init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/input_overview.py:138`](../../../src/chronaxis/input_overview.py#L138)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_MessageStats-add"></a>
### `_MessageStats.add`

计入一帧的时间与DLC。

```python
_MessageStats.add(time_ns: int, dlc: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。time_ns为该帧的分析时刻（整数纳秒）|
|`dlc`|int|是|无|位置或关键字。dlc为该帧的DLC整数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:146`](../../../src/chronaxis/input_overview.py#L146)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_MessageStats-add_many"></a>
### `_MessageStats.add_many`

计入同一报文按文件顺序排好的一批帧，结果与逐帧调用add相同。

```python
_MessageStats.add_many(times: 'np.ndarray', dlcs: 'np.ndarray') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。times为各帧的分析时刻（int64纳秒数组，至少一项）|
|`dlcs`|np.ndarray|是|无|位置或关键字。dlcs为各帧的DLC（等长整数数组）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:159`](../../../src/chronaxis/input_overview.py#L159)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_MessageStats-decoded"></a>
### `_MessageStats.decoded`

计入一帧解码后的信号值。

```python
_MessageStats.decoded(values: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|dict|是|无|位置或关键字。values为信号名到数值的dict。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:184`](../../../src/chronaxis/input_overview.py#L184)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan"></a>
## `_Scan`

一个ASC/BLF文件的概览累计量：逐帧计入（record）或按块计入（blocks），两种方式得到的各项相同。

状态: stats为(通道, ID, 扩展帧, FD)到_MessageStats；records、errors、remotes、fds、extended_count为各类帧的计数；
    channels为通道到帧数；first/last为第一条与最后一条记录的分析时刻；recorded_first/recorded_last为它们的记录时间；
    clock_anchor为第一条记录的日期参照。不保存逐帧数据。

```python
_Scan(indexes: dict) -> None
```


源码：[`src/chronaxis/input_overview.py:195`](../../../src/chronaxis/input_overview.py#L195)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan-__init__"></a>
### `_Scan.__init__`

建立空累计量。

```python
_Scan.__init__(indexes: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`indexes`|dict|是|无|位置或关键字。indexes为{通道或None: {(ID, 扩展帧): DBC报文}}。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:203`](../../../src/chronaxis/input_overview.py#L203)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan-record"></a>
### `_Scan.record`

计入一条记录。

```python
_Scan.record(record: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|object|是|无|位置或关键字。record为读取器交出的RawCANRecord。|

#### 返回说明

None。

#### 异常说明

无（解码失败只计数）。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:210`](../../../src/chronaxis/input_overview.py#L210)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan-columns"></a>
### `_Scan.columns`

计入ASC读取器整段解析出的一批经典数据帧（PERF-ROUND3-01/G5）。

```python
_Scan.columns(columns: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|dict|是|无|位置或关键字。columns为ASCRead的plain_sink给出的dict（各帧的分析时刻、记录时间、通道、ID、是否扩展帧、DLC、数据字节原文与日期参照）。|

#### 返回说明

None。

#### 异常说明

无（解码失败只计数）。这些行都是经典数据帧，没有远程帧、错误帧与CAN FD帧；其余的行由读取器照常作为记录交出，走record。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:244`](../../../src/chronaxis/input_overview.py#L244)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan-_frames"></a>
### `_Scan._frames`

按报文分组计入一批经典帧，结果与逐帧调用record相同。

```python
_Scan._frames(times: 'np.ndarray', channel: 'np.ndarray', identifier: 'np.ndarray', extended: 'np.ndarray', dlc: 'np.ndarray', keep: 'np.ndarray', data: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。各帧的分析时刻，int64纳秒，按文件先后。|
|`channel`|np.ndarray|是|无|位置或关键字。各帧的通道（对外从1开始）。|
|`identifier`|np.ndarray|是|无|位置或关键字。各帧的报文ID（不含扩展位）。|
|`extended`|np.ndarray|是|无|位置或关键字。各帧是否扩展帧（bool数组）。|
|`dlc`|np.ndarray|是|无|位置或关键字。各帧的DLC。|
|`keep`|np.ndarray|是|无|位置或关键字。要计入各报文统计的帧下标（数据帧；远程帧不在内），升序。|
|`data`|object|是|无|位置或关键字。callable(下标数组, 这些帧的DLC数组)，按顺序给出这些帧的数据字节（bytes），只在有DBC时调用。|

#### 返回说明

None。

#### 异常说明

无（解码失败只计数）。通道帧数与扩展帧数按全部帧计（远程帧也有通道、也可能是扩展帧）；各报文的帧数、首末时刻、相邻间隔、DLC只计数据帧。分组键是通道、是否扩展帧、报文ID拼成的整数；稳定排序保持组内的文件先后。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:260`](../../../src/chronaxis/input_overview.py#L260)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_Scan-blocks"></a>
### `_Scan.blocks`

按块统计一个BLF文件的全部帧（PERF-ROUND3-01/G5），不为每一帧建记录对象。

```python
_Scan.blocks(reader: object) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|object|是|无|位置或关键字。reader为刚打开、还没读过帧的BLFRead。|

#### 返回说明

True表示整个文件已按块统计完；None表示读取器不支持按块读（文件还没读过，调用方直接逐帧统计）；False表示中途遇到不是经典CAN帧的内容——文件已经读过一段，调用方要丢掉本对象、重新打开文件逐帧统计。

#### 异常说明

与逐帧读取同一文件时相同的读取错误。各帧的分析时刻、记录时间与逐帧读取用同一个算式：读取库的秒按最近偶数舍入成纳秒，再加分析平移或记录时间差。每块按(通道, ID, 扩展帧)分组，组内保持文件里的先后，所以各报文的帧数、首末时刻、相邻间隔和DLC与逐帧统计相同。

返回类型：bool。

源码：[`src/chronaxis/input_overview.py:303`](../../../src/chronaxis/input_overview.py#L303)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_decoder_index"></a>
## `_decoder_index`

按(ID, 扩展帧)建立DBC报文索引。

```python
_decoder_index(database: 'cantools.database.can.Database') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`database`|cantools.database.can.Database|是|无|位置或关键字。database为cantools数据库。|

### 返回说明

dict。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:342`](../../../src/chronaxis/input_overview.py#L342)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-overview_can"></a>
## `overview_can`

逐条读取一个ASC/BLF文件并累计概览。

```python
overview_can(path: Path, dbc: dict[int | None, Path] | None=None) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。ASC或BLF文件；dbc (dict[int &#124; None, Path] &#124; None): {通道或None: DBC Path}，可省略。|
|`dbc`|dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|否|None|位置或关键字。dbc (dict[int &#124; None, Path] &#124; None): {通道或None: DBC Path}，可省略。|

### 返回说明

概览dict，见_scan_can。

### 异常说明

同_scan_can。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:347`](../../../src/chronaxis/input_overview.py#L347)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_scan_can"></a>
## `_scan_can`

逐条读取一个ASC/BLF文件并累计概览，另给记录时间首末纳秒供分卷比较。

```python
_scan_can(path: Path, dbc: dict[int | None, Path] | None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。ASC或BLF文件；dbc (dict[int &#124; None, Path] &#124; None): {通道或None: DBC Path}，可省略。|
|`dbc`|dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|是|无|位置或关键字。dbc (dict[int &#124; None, Path] &#124; None): {通道或None: DBC Path}，可省略。|

### 返回说明

概览dict：文件、日期参照、分析时间与记录时间的首末、记录数与各帧型计数、各通道帧数、各报文统计及DBC说明。

### 异常说明

CANTextError/OSError为读取失败；cantools错误为DBC无法加载；均由调用者按文件记录。

返回类型：tuple。

源码：[`src/chronaxis/input_overview.py:356`](../../../src/chronaxis/input_overview.py#L356)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_csv_cell"></a>
## `_csv_cell`

把一个单元格计入它所在列的统计。

```python
_csv_cell(column: dict, value: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|dict|是|无|位置或关键字。column为这一列的累计dict|
|`value`|str|是|无|位置或关键字。value为单元格原文。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/input_overview.py:442`](../../../src/chronaxis/input_overview.py#L442)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_csv_column"></a>
## `_csv_column`

把一批单元格整列计入统计；这一批不能整列处理时什么都不改并返回False，由调用方逐个单元格处理。

```python
_csv_column(column: dict, texts: tuple) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|dict|是|无|位置或关键字。column为这一列的累计dict|
|`texts`|tuple|是|无|位置或关键字。texts为这一批各行在这一列的原文（至少一项）。|

### 返回说明

bool。

### 异常说明

无。能整列处理的情形: 这一列到目前为止是数值列，这一批每个单元格都能转成有限的数（没有空单元格、没有文字）。结果与逐个处理相同：非空数加上行数；首个非空值取第一格去掉两端空白的原文；最小、最大值相等时保留先出现的那个（正零与负零相等），与逐个比较相同。

返回类型：bool。

源码：[`src/chronaxis/input_overview.py:464`](../../../src/chronaxis/input_overview.py#L464)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-overview_csv"></a>
## `overview_csv`

统计已解码信号CSV的表头、行数及各列非空数与数值范围。

```python
overview_csv(path: Path, *, encoding: str='utf-8-sig', delimiter: str=',') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path为CSV Path|
|`encoding`|str|否|'utf-8-sig'|仅关键字。encoding为CSV编码，与分析配置reader的encoding同义|
|`delimiter`|str|否|','|仅关键字。delimiter为字段分隔符，与reader的delimiter同义。|

### 返回说明

概览dict；不猜时间列，不解析原始报文。

### 异常说明

OSError/UnicodeDecodeError/csv.Error由调用者按文件记录。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:492`](../../../src/chronaxis/input_overview.py#L492)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-overview"></a>
## `overview`

依次概览多个输入文件；某个文件失败时记录原因并继续其余文件。

```python
overview(paths: list[str | Path], *, dbc: dict[int | None, Path] | None=None, encoding: str='utf-8-sig', delimiter: str=',') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`paths`|list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。文件、目录或通配符；目录只取ASC与BLF文件，通配符按所写扩展名取（展开规则见_expand_inputs）。|
|`dbc`|dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|否|None|仅关键字。parse_dbc_options的结果；None表示不解码。|
|`encoding`|str|否|'utf-8-sig'|仅关键字。CSV编码，只用于CSV。|
|`delimiter`|str|否|','|仅关键字。CSV字段分隔符，只用于CSV。|

### 返回说明

{'files': [每个文件的概览或{'path','error'}]}；读到两个及以上ASC/BLF文件时另有'volumes'（见_volumes）。

### 异常说明

无（逐文件记录）。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:531`](../../../src/chronaxis/input_overview.py#L531)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_expand_inputs"></a>
## `_expand_inputs`

展开inspect的输入：目录与通配符按配置paths的同一规则展开，明确的文件原样保留。

```python
_expand_inputs(values: list[str | Path]) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。命令行给出的文件、目录或通配符，次序即输出次序。|

### 返回说明

[(绝对Path, 错误文字或None)]；目录或通配符展不出文件时该项带错误文字，其余项照常。

### 异常说明

无。规则: 不含*、?且不是目录的写法当作文件，不检查是否存在（读取时按文件记录错误）；目录只取ASC与BLF（与配置paths相同），通配符以.csv或.txt结尾时取已解码信号CSV，否则取ASC与BLF；同一项展开的文件按自然序（file2在file10前）。

返回类型：list。

源码：[`src/chronaxis/input_overview.py:566`](../../../src/chronaxis/input_overview.py#L566)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_volumes"></a>
## `_volumes`

把读到的各ASC/BLF文件当作同一次记录的分卷，给出相邻两卷的关系与运行时的衔接方式。

```python
_volumes(scanned: list) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scanned`|list|是|无|位置或关键字。[(Path, 概览dict, (记录时间首纳秒, 末纳秒))]，按输入先后，至少两项。|

### 返回说明

dict：files为[{path, after_previous_s, move_to_follow_s}]（after_previous_s为与上一卷的记录时间之差：本卷首条减上一卷末条，负数为交叠，正数为相隔；两卷任一没有日期或没有报文时为None。move_to_follow_s为选move_to_follow时本卷的平移量，第1卷为'0'，算不出时为None）；file_merge为没写file_merge时chronaxis run与can convert采用的取值（通常为merge_by_time，时间不能相互比较时为strict_validation；会报错时为None）；notes为同一段代码给出的说明与警告；error为没写时会报的错误或None；move_to_follow为{notes: 平移说明与警告, error: 会报的错误或None, skipped: 有同时录制的文件时为True}；same_time为同时录制的文件对（CHANNEL-MERGE-01，见_same_time）。

### 异常说明

无；判断代码报错时写进error。有同时录制的文件时不当分卷看：它们之间的交叠不写“检查文件顺序”的警告，也不给move_to_follow的平移量（照着挪会把同时发生的报文错开）。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:600`](../../../src/chronaxis/input_overview.py#L600)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_same_time"></a>
## `_same_time`

找出同时录制的文件对（CHANNEL-MERGE-01）。

```python
_same_time(scanned: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scanned`|list|是|无|位置或关键字。[(Path, 概览dict, (记录时间首纳秒, 末纳秒))]，按输入先后。|

### 返回说明

list，每项为{index: [前, 后]（scanned里的序号）, files: [文件名, 文件名], overlap_s, channels: [[通道…], [通道…]],

shared_channels: [通道…], shared_ids: ['0x73', …], free_channel: 建议改成的通道号（有相同通道时，否则None）}。

### 异常说明

无。判定: 两份都有日期、都有报文，交叠超过较短那份时长的一半（用户2026-12-16确认）。同一次录制的分卷只在交界处交叠零点几秒，不会被当成同时录制。任意两份都比较，不只相邻的两份。

返回类型：list。

源码：[`src/chronaxis/input_overview.py:659`](../../../src/chronaxis/input_overview.py#L659)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_same_time_lines"></a>
## `_same_time_lines`

同时录制的一对文件的说明（英文，CHANNEL-MERGE-01）。

```python
_same_time_lines(item: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。_same_time的一项。|

### 返回说明

文字行list。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/input_overview.py:689`](../../../src/chronaxis/input_overview.py#L689)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-overview_text"></a>
## `overview_text`

把概览写成英文文本：每个文件一组，每行一项；有分卷时最后列分卷。

```python
overview_text(report: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|dict|是|无|位置或关键字。overview的返回值。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/input_overview.py:708`](../../../src/chronaxis/input_overview.py#L708)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_can_lines"></a>
## `_can_lines`

一个ASC/BLF文件的概要几行（报文明细之前）。

```python
_can_lines(item: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。_scan_can给出的概览。|

### 返回说明

文字行list，每行一项。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/input_overview.py:750`](../../../src/chronaxis/input_overview.py#L750)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_volume_lines"></a>
## `_volume_lines`

分卷一节：每卷两行（序号与文件名及与上一卷的关系；记录起止），最后是衔接方式与说明。

```python
_volume_lines(report: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|dict|是|无|位置或关键字。overview的返回值，含volumes。|

### 返回说明

文字行list。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/input_overview.py:778`](../../../src/chronaxis/input_overview.py#L778)（行号对应 Chronaxis 0.6.0 源码）。

## 内部匿名回调


<a id="lambda-399"></a>
### 第399行匿名函数

```python
lambda pair: ((0, pair[0][0], '') if isinstance(pair[0][0], int) else (1, 0, str(pair[0][0])),) + pair[0][1:]
```

|参数|含义|返回/异常|
|---|---|---|
|`pair`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-258"></a>
### 第258行匿名函数

```python
lambda chosen, sizes: (bytes.fromhex(payloads[index].decode('ascii')) for index in chosen.tolist())
```

|参数|含义|返回/异常|
|---|---|---|
|`chosen`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`sizes`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-423"></a>
### 第423行匿名函数

```python
lambda key: (0, key, '') if isinstance(key, int) else (1, 0, str(key))
```

|参数|含义|返回/异常|
|---|---|---|
|`key`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-338"></a>
### 第338行匿名函数

```python
lambda chosen, sizes: (row[:size].tobytes() for row, size in zip(block.payloads(chosen), np.minimum(sizes, 8).tolist()))
```

|参数|含义|返回/异常|
|---|---|---|
|`chosen`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`sizes`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-684"></a>
### 第684行匿名函数

```python
lambda text: int(text, 16)
```

|参数|含义|返回/异常|
|---|---|---|
|`text`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
