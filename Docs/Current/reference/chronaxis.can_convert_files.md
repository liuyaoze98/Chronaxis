# `chronaxis.can_convert_files`

报文文件转换的逐文件选项：通道改号与时间挪动，以及转换结束后按通道写的说明（CHANNEL-MERGE-01，BL-10）。

2026-12-16 | [school] liuyaoze。用户确认的方案（Docs/Plans/CHANNEL-MERGE-01.md）：同一事件的几个通道分别录成了不同的文件时，
合成一个文件前可以给其中一份改通道号、把它的时间整体挪动；交叠提示按两份文件的通道判断。

写法:
    命令行（可重复）: --channel-map B.blf=2、--channel-map B.blf:1=3；--time-shift B.blf=-0.35s。
    Python: channel_map={'B.blf': 2}或{'B.blf': {1: 3}}；time_shift={'B.blf': '-0.35s'}。
    文件写文件名；输入里有同名文件时写路径；可带*、?通配符（例如B_*.blf，一次给B的各个分卷）。
    转换配置文件: 写在paths的文件项里，与offset、start相同：{path: B.blf, channel_map: 2}、{path: B.blf, time_shift: -0.35s}；
        文件项写的是目录或通配符时，作用于其中每个文件。分析配置不接受这两项（读配置前从文件项取下，计划只看到path、offset、start）。
流程:
    1. file_options / item_options把写法对应到展开后的每个输入文件，得到与文件一一对应的改号（results.channel_map.ChannelMap）
       与平移纳秒；写法不对、对不上文件、同一文件写了互相矛盾的两项时报PlanValidationError（英文）。
    2. apply_time_shifts在定下文件接法之前改写读取声明（与move_to_follow的平移相同：有日期的文件改start，写出时间随之挪动；
       没日期的改offset），之后的接法与交叠判断都用挪过的时间。
    3. channel_states给要改号的文件，以及运行开始时与相邻文件交叠超过1秒、或被move_to_follow往后挪了超过1秒的文件，
       各建一个ChannelState交给直接导出：读入时改号并记下文件里的通道。
    4. channel_notes在转换结束后写说明与警告：写了却没用上的改号；交叠的两份通道完全不同时写“同时录制的不同通道”的说明，
       有相同通道时写警告并给出改号写法；move_to_follow挪了超过1秒而两份通道完全不同时，提示改用merge_by_time。
本模块只读文件头与首末帧（时间挪动需要日期参照），不写文件。新写的提示与输出为英文。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ChannelMap](chronaxis.results.channel_map.md#api-ChannelMap)、[ChannelState](chronaxis.results.channel_map.md#api-ChannelState)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`FileOptions`](#api-FileOptions)|与输入文件一一对应的逐文件选项。|
|[`FileOptions.empty`](#api-FileOptions-empty)|没有任何逐文件选项。|
|[`FileOptions.record`](#api-FileOptions-record)|写进转换记录的内容。|
|[`_matches`](#api-_matches)|找出一个文件写法对应的输入文件。|
|[`_maps`](#api-_maps)|把命令行或Python参数的改号对应到各文件。|
|[`_shifts`](#api-_shifts)|把命令行或Python参数的时间挪动对应到各文件。|
|[`file_options`](#api-file_options)|命令行或Python参数给的逐文件选项。|
|[`item_options`](#api-item_options)|从转换配置文件来源的paths文件项里取下channel_map与time_shift。|
|[`per_file_source`](#api-per_file_source)|让来源按逐文件的读取声明读（时间挪动要改写各文件的声明）。|
|[`apply_time_shifts`](#api-apply_time_shifts)|按各文件的时间挪动改写计划里的读取声明（在定下文件接法之前调用）。|
|[`channel_states`](#api-channel_states)|为要改号、要看通道的文件建ChannelState。|
|[`_channel_list`](#api-_channel_list)|通道集合写成文字。|
|[`channel_notes`](#api-channel_notes)|转换结束后按各文件的通道写说明与警告。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from fnmatch import fnmatch
from pathlib import Path
from .planning.checks import PlanValidationError, coordinate_at
from .results.channel_map import ChannelMap, ChannelState, channel_map_from_value, parse_channel_map_option
```

</details>

<a id="api-FileOptions"></a>
## `FileOptions`

与输入文件一一对应的逐文件选项。

maps为ChannelMap或None的tuple；shifts为平移纳秒（int）或None的tuple；两者长度都等于输入文件数。

```python
class FileOptions
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`maps`|tuple|是|无|各文件的通道改号；不改号为None。|
|`shifts`|tuple|是|无|各文件的时间挪动（纳秒）；不挪动为None。|

源码：[`src/chronaxis/can_convert_files.py:34`](../../../src/chronaxis/can_convert_files.py#L34)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FileOptions-empty"></a>
### `FileOptions.empty`

没有任何逐文件选项。

```python
FileOptions.empty(count: int) -> 'FileOptions'
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。输入文件数。|

#### 返回说明

FileOptions。

#### 异常说明

无。

返回类型：[FileOptions](chronaxis.can_convert_files.md#api-FileOptions)。

源码：[`src/chronaxis/can_convert_files.py:44`](../../../src/chronaxis/can_convert_files.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FileOptions-record"></a>
### `FileOptions.record`

写进转换记录的内容。

```python
FileOptions.record(files: tuple) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。输入文件路径（Path），与选项一一对应。|

#### 返回说明

dict，可含channel_map（[{file, map}]，map与配置写法相同）与time_shift（[{file, shift_ns}]）；都没有时为空dict。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/can_convert_files.py:48`](../../../src/chronaxis/can_convert_files.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_matches"></a>
## `_matches`

找出一个文件写法对应的输入文件。

```python
_matches(files: tuple, key: str, where: str) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。展开后的输入文件（Path，绝对路径）；key (str): 文件名、路径或带*、?的通配符；where (str): 报错位置。|
|`key`|str|是|无|位置或关键字。key (str): 文件名、路径或带*、?的通配符|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

对应文件的序号list（至少一个）。

### 异常说明

PlanValidationError为对不上任何文件，或不带通配符的文件名对上了好几个同名文件（英文）。规则: 写了路径分隔符时按完整路径比（相对路径从当前目录算起），否则只比文件名；Windows上不分大小写。

返回类型：list。

源码：[`src/chronaxis/can_convert_files.py:65`](../../../src/chronaxis/can_convert_files.py#L65)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_maps"></a>
## `_maps`

把命令行或Python参数的改号对应到各文件。

```python
_maps(files: tuple, channel_map: 'list | tuple | dict | None') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。输入文件；channel_map: 命令行的文字列表（'B.blf=2'、'B.blf:1=3'），或Python的 {文件: 新通道或{原通道: 新通道}}，或None。|
|`channel_map`|list &#124; tuple &#124; dict &#124; None|是|无|位置或关键字。channel_map: 命令行的文字列表（'B.blf=2'、'B.blf:1=3'），或Python的     {文件: 新通道或{原通道: 新通道}}，或None。|

### 返回说明

与files一一对应的ChannelMap或None的list。

### 异常说明

PlanValidationError为写法不对、对不上文件、同一文件既写整份改号又写逐通道改号、或同一原通道写了两次（英文）。

返回类型：list。

源码：[`src/chronaxis/can_convert_files.py:90`](../../../src/chronaxis/can_convert_files.py#L90)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_shifts"></a>
## `_shifts`

把命令行或Python参数的时间挪动对应到各文件。

```python
_shifts(files: tuple, time_shift: 'list | tuple | dict | None') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。输入文件；time_shift: 命令行的文字列表（'B.blf=-0.35s'），或Python的{文件: '-0.35s'}，或None。|
|`time_shift`|list &#124; tuple &#124; dict &#124; None|是|无|位置或关键字。time_shift: 命令行的文字列表（'B.blf=-0.35s'），或Python的{文件: '-0.35s'}，或None。|

### 返回说明

与files一一对应的平移纳秒或None的list。

### 异常说明

PlanValidationError为写法不对、对不上文件、同一文件写了两次（英文）。

返回类型：list。

源码：[`src/chronaxis/can_convert_files.py:148`](../../../src/chronaxis/can_convert_files.py#L148)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-file_options"></a>
## `file_options`

命令行或Python参数给的逐文件选项。

```python
file_options(files: tuple, channel_map: 'dict | list | None', time_shift: 'dict | list | None') -> FileOptions
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。展开后的输入文件（Path）。|
|`channel_map`|dict &#124; list &#124; None|是|无|位置或关键字。通道改号：命令行写法的文字列表（'B.blf=2'、'B.blf:1=3'），或Python的{文件: 新通道或{原通道: 新通道}}；None表示没写。|
|`time_shift`|dict &#124; list &#124; None|是|无|位置或关键字。时间挪动：命令行写法的文字列表（'B.blf=-0.35s'），或Python的{文件: '-0.35s'}；None表示没写。|

### 返回说明

FileOptions。

### 异常说明

PlanValidationError（英文）。

返回类型：[FileOptions](chronaxis.can_convert_files.md#api-FileOptions)。

源码：[`src/chronaxis/can_convert_files.py:181`](../../../src/chronaxis/can_convert_files.py#L181)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-item_options"></a>
## `item_options`

从转换配置文件来源的paths文件项里取下channel_map与time_shift。

```python
item_options(source: dict, base: Path, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|dict|是|无|位置或关键字。配置里的来源（不修改）。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对路径的基准目录，即配置文件所在目录。|
|`where`|str|是|无|位置或关键字。来源的位置，例如'$.sources[0]'，报错位置由它拼出。|

### 返回说明

(去掉这两项后的来源dict, FileOptions或None)；没有任何文件项写这两项时第二项为None（不再展开文件）。

### 异常说明

PlanValidationError为写法不对（位置为文件项里的字段，英文）。做法: 逐个文件项分别展开（与计划展开的先后相同），文件项的改号与挪动作用于它展开出的每个文件。

返回类型：tuple。

源码：[`src/chronaxis/can_convert_files.py:193`](../../../src/chronaxis/can_convert_files.py#L193)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-per_file_source"></a>
## `per_file_source`

让来源按逐文件的读取声明读（时间挪动要改写各文件的声明）。

```python
per_file_source(source: dict, count: int) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|dict|是|无|位置或关键字。配置里的来源（已取下channel_map、time_shift）。|
|`count`|int|是|无|位置或关键字。展开后的文件数，补的offsets有这么多项。|

### 返回说明

新的来源dict；已经会按逐文件声明读时原样返回。

### 异常说明

无。原因: 只读BLF、没写逐文件offset或start时，计划用旧profile的BLF来源（整个来源一个偏移），不能逐文件挪动；写了逐文件offsets时计划改用逐文件声明（source_type asc_or_blf）。这里补上全为0秒的offsets：它是已有的配置字段，0秒不改变任何时间，只让计划选逐文件声明。写了文件项offset、start或来源offsets时不用补。

返回类型：dict。

源码：[`src/chronaxis/can_convert_files.py:239`](../../../src/chronaxis/can_convert_files.py#L239)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-apply_time_shifts"></a>
## `apply_time_shifts`

按各文件的时间挪动改写计划里的读取声明（在定下文件接法之前调用）。

```python
apply_time_shifts(plan: 'AnalysisPlan', shifts: tuple) -> 'AnalysisPlan'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。只导出的转换计划（恰好一个来源）。|
|`shifts`|tuple|是|无|位置或关键字。与输入文件一一对应的平移纳秒或None。|

### 返回说明

新计划；都不挪动时原样返回。挪了多少记在转换记录的time_shift一项里，不另写说明。

### 异常说明

PlanValidationError为来源不是逐文件声明的ASC/BLF/MF4（旧profile的BLF来源、原始报文CSV），英文。

### 副作用说明

读要挪动的文件的开头与结尾（取日期参照）。

返回类型：AnalysisPlan。

源码：[`src/chronaxis/can_convert_files.py:258`](../../../src/chronaxis/can_convert_files.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-channel_states"></a>
## `channel_states`

为要改号、要看通道的文件建ChannelState。

```python
channel_states(files: tuple, maps: tuple, pairs: list) -> 'tuple | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。直接导出要读的文件声明。|
|`maps`|tuple|是|无|位置或关键字。与之对应的ChannelMap或None。|
|`pairs`|list|是|无|位置或关键字。运行开始时记下的('overlap'或'moved', 前, 后, 纳秒)。|

### 返回说明

与files一一对应的ChannelState或None的tuple；一个都不需要时为None（直接导出不必取帧字段）。

### 异常说明

无。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/can_convert_files.py:289`](../../../src/chronaxis/can_convert_files.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_channel_list"></a>
## `_channel_list`

通道集合写成文字。

```python
_channel_list(channels: set) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channels`|set|是|无|位置或关键字。通道号。|

### 返回说明

例如'1'或'1 and 2'或'1, 2 and 3'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert_files.py:305`](../../../src/chronaxis/can_convert_files.py#L305)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-channel_notes"></a>
## `channel_notes`

转换结束后按各文件的通道写说明与警告。

```python
channel_notes(files: tuple, states: 'tuple | None', pairs: list) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple|是|无|位置或关键字。直接导出读的文件声明。|
|`states`|tuple &#124; None|是|无|位置或关键字。channel_states的结果（导出已读完）；None表示没有要看通道的文件。|
|`pairs`|list|是|无|位置或关键字。运行开始时记下的('overlap'或'moved', 前, 后, 纳秒)。|

### 返回说明

英文说明与警告的tuple，先写没用上的改号，再按文件先后写各对的说明。

### 异常说明

无。规则: 交叠超过1秒的两份文件——两份读到的通道（改号以后）完全不同：说明是同时录制的不同通道；有相同通道：警告两份分不开，给出改号写法（新号取两份用到的最大通道号加1）；有一份没读到帧（例如被截取的时间段跳过）：写原来的交叠警告。move_to_follow往后挪了超过1秒的两份文件通道完全不同时，提示它们可能是同时录制的不同通道、应改用merge_by_time。

返回类型：tuple。

源码：[`src/chronaxis/can_convert_files.py:311`](../../../src/chronaxis/can_convert_files.py#L311)（行号对应 Chronaxis 0.7.0 源码）。
