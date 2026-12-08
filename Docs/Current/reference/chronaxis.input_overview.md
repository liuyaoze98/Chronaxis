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

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`_local_text`](#api-_local_text)|把不带时区的当地时间纳秒写成ISO文本。|
|[`_milliseconds`](#api-_milliseconds)|把整数纳秒间隔写成毫秒数值。|
|[`parse_dbc_options`](#api-parse_dbc_options)|解析--dbc参数。|
|[`_MessageStats`](#api-_MessageStats)|一个(通道, ID, 扩展帧, FD)组合的累计量。|
|[`_MessageStats.__init__`](#api-_MessageStats-__init__)|建立空累计量。|
|[`_MessageStats.add`](#api-_MessageStats-add)|计入一帧的时间与DLC。|
|[`_MessageStats.decoded`](#api-_MessageStats-decoded)|计入一帧解码后的信号值。|
|[`_decoder_index`](#api-_decoder_index)|按(ID, 扩展帧)建立DBC报文索引。|
|[`overview_can`](#api-overview_can)|逐条读取一个ASC/BLF文件并累计概览。|
|[`overview_csv`](#api-overview_csv)|统计已解码信号CSV的表头、行数及各列非空数与数值范围。|
|[`overview`](#api-overview)|依次概览多个输入文件；某个文件失败时记录原因并继续其余文件。|
|[`overview_text`](#api-overview_text)|把概览写成中文文本。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import datetime, timedelta
from pathlib import Path
from .results.readable_format import seconds
```

</details>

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

源码：[`src/chronaxis/input_overview.py:23`](../../../src/chronaxis/input_overview.py#L23)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:33`](../../../src/chronaxis/input_overview.py#L33)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:38`](../../../src/chronaxis/input_overview.py#L38)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-_MessageStats"></a>
## `_MessageStats`

一个(通道, ID, 扩展帧, FD)组合的累计量。

状态: count帧数；first/last首末分析时刻（整数纳秒）；最小/最大相邻间隔；DLC集合；
signals为信号名到[解码次数, 最小值, 最大值]；decode_errors为解码失败帧数。不保存逐帧数据。

```python
_MessageStats()
```


源码：[`src/chronaxis/input_overview.py:61`](../../../src/chronaxis/input_overview.py#L61)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:68`](../../../src/chronaxis/input_overview.py#L68)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:76`](../../../src/chronaxis/input_overview.py#L76)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:89`](../../../src/chronaxis/input_overview.py#L89)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-_decoder_index"></a>
## `_decoder_index`

按(ID, 扩展帧)建立DBC报文索引。

```python
_decoder_index(database: 'cantools.database.can.Database') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`database`|'cantools.database.can.Database'|是|无|位置或关键字。database为cantools数据库。|

### 返回说明

dict。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:100`](../../../src/chronaxis/input_overview.py#L100)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-overview_can"></a>
## `overview_can`

逐条读取一个ASC/BLF文件并累计概览。

```python
overview_can(path: Path, dbc: dict[int | None, Path] | None=None) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path为文件Path|
|`dbc`|dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|否|None|位置或关键字。dbc为{通道或None: DBC Path}，可省略。|

### 返回说明

概览dict：文件、日期参照、首末时刻、记录与错误/远程帧数、各报文统计及DBC说明。

### 异常说明

CANTextError/OSError为读取失败；cantools错误为DBC无法加载；均由调用者按文件记录。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:105`](../../../src/chronaxis/input_overview.py#L105)（行号对应 Chronaxis 0.3.0 源码）。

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

源码：[`src/chronaxis/input_overview.py:192`](../../../src/chronaxis/input_overview.py#L192)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-overview"></a>
## `overview`

依次概览多个输入文件；某个文件失败时记录原因并继续其余文件。

```python
overview(paths: list[str | Path], *, dbc: dict[int | None, Path] | None=None, encoding: str='utf-8-sig', delimiter: str=',') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`paths`|list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。paths为文件路径序列|
|`dbc`|dict[int &#124; None, [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)] &#124; None|否|None|仅关键字。dbc为parse_dbc_options结果|
|`encoding`|str|否|'utf-8-sig'|仅关键字。encoding为CSV编码，只用于CSV|
|`delimiter`|str|否|','|仅关键字。delimiter为CSV字段分隔符，只用于CSV。|

### 返回说明

{'files': [每个文件的概览或{'path','error'}]}。

### 异常说明

无（逐文件记录）。

返回类型：dict。

源码：[`src/chronaxis/input_overview.py:235`](../../../src/chronaxis/input_overview.py#L235)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-overview_text"></a>
## `overview_text`

把概览写成中文文本。

```python
overview_text(report: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|dict|是|无|位置或关键字。report为overview返回值。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/input_overview.py:258`](../../../src/chronaxis/input_overview.py#L258)（行号对应 Chronaxis 0.3.0 源码）。

## 内部匿名回调


<a id="lambda-157"></a>
### 第157行匿名函数

```python
lambda pair: ((0, pair[0][0], '') if isinstance(pair[0][0], int) else (1, 0, str(pair[0][0])),) + pair[0][1:]
```

|参数|含义|返回/异常|
|---|---|---|
|`pair`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
