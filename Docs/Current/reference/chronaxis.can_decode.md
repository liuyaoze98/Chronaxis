# `chronaxis.can_decode`

解码后的值导出为CSV或MF4（CAN-TOOLS-03，BL-18；MF4-01/D1）：`chronaxis can decode`命令与`decode_can_files`函数。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节，决定见Docs/Decisions/CAN-TOOLS-03.md第1至9、16、17、23至26项。

做什么: 读一组ASC、BLF、MF4或原始报文CSV文件，按DBC（或位段）把报文解出来，全部报文写进一个CSV：每个信号固定占“时间（秒）、数值”两列，
    第几行就是这个信号的第几次取值；另写说明表<name>_signals.csv与给人看的记录decode_record_<时间>.txt。不分析、不改报文。
    outputs里改写decoded_mf4时写成一个MF4文件：同一报文的信号共用一条时间轴，存原始码与换算，单位与取值表都在文件里，所以没有说明表。
输入: 一个解码导出配置文件（.yaml/.yml/.json），写法是转换配置的写法，outputs里写decoded_csv：
    - sources：恰好一个来源；paths、文件项里的offset、start、channel_map、time_shift，file_merge，原始报文CSV的列映射，与转换配置相同；
      dbc_by_channel给各通道的DBC（可写几个通道，键是改号以后的通道；只用位段信号时可以不写）。
    - outputs.decoded_csv：name（输出文件名，省略时用第一个输入文件的名字）、messages（这些报文的全部信号）、signals（另外只导出某几个
      信号：DBC信号写frame_id与signal，位段信号写name、frame_id、bits，可写channel、unit；bits的byte_count超过8（最多64）时，
      取值写成帧里先后的一串字节，如04 05 06）、values（physical、choices、raw）、
      datetime（true时每个信号另加一列日期时间）、filter（按ID与通道筛选，写法与转换配置outputs.can_frames.filter相同）。
      messages与signals都省略时导出DBC里定义、文件里出现过的全部报文的全部信号。
    - ranges：最多一段（start、end，写法与转换配置相同，不写段名）；execution.process_count；metadata。
    也可以在Python里直接给参数（与配置文件一一对应，见decode_can_files）。
    - outputs.decoded_mf4：与decoded_csv相同，只是没有values与datetime（MF4里物理值、文字、原始码、开始时刻都有）。
输出: 结果目录里的<name>.csv（超过Excel上限时自动分成几个文件）、<name>_signals.csv，或<name>.mf4；以及decode_record_<时间>.txt；
    默认另写一份HTML报告decode_report_<时间>.html（HTML-REPORT-01，见report.decode_page）。已有同名文件时报错，不覆盖。
流程:
    1. 读配置并检查（一份配置只写一种输出：写了can_frames时提示改用chronaxis can convert），加载DBC，查出要导出的信号；
    2. 与转换命令相同地建立只读计划、定下文件接法、换算截取的时间段；
    3. 由results.decoded_csv读帧、解码、写出：CSV分两步（先暂存，再按行块写表），MF4边读边写（results.decoded_mf4）。
依赖: 读帧复用比对用的只读入口（results.direct_frame_export.DirectFrameExport.read_groups）；信号位置由planning.frame_signals查出。
约束: 不读写RefProjects；不覆盖、不删除用户已有文件；暂存是本次自有的，正常结束与失败时都清理。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`DecodeResult`](#api-DecodeResult)|一次解码导出的结果。|
|[`SignalChoice`](#api-SignalChoice)|signals里的一项：一个DBC信号或位段信号，查出了位置。|
|[`DecodeChoice`](#api-DecodeChoice)|要导出哪些信号、怎样写。|
|[`_Request`](#api-_Request)|整理后的解码导出请求。|
|[`decode_can_files`](#api-decode_can_files)|把报文文件按DBC或位段解码，全部报文的信号写进一个CSV（每个信号一对“时间、数值”列），另写说明表与记录；也可以写成一个MF4文件。|
|[`_request`](#api-_request)|把参数或配置文件整理成_Request。|
|[`_from_arguments`](#api-_from_arguments)|Python参数输入：拼成与配置文件同样的内容再核对，报错位置换成参数名。|
|[`_renamed`](#api-_renamed)|Python参数输入时，把报错里的配置字段位置换成参数名（例如$.outputs.decoded_csv.values→values）。|
|[`_from_file`](#api-_from_file)|读解码导出配置文件。|
|[`_document`](#api-_document)|核对解码导出配置的内容（配置文件与Python参数共用）。|
|[`_name_at`](#api-_name_at)|核对输出文件名。|
|[`signals_file`](#api-signals_file)|说明表的文件名。|
|[`read_choice`](#api-read_choice)|核对messages、signals、values、datetime，查出要导出的报文与信号。|
|[`_messages`](#api-_messages)|核对messages：每个报文ID在哪些通道的DBC里有定义。|
|[`bit_signal`](#api-bit_signal)|核对signals里按位定位的一项（解码导出，与改写的取值文件共用，CAN-TOOLS-04/A4）。|
|[`_signals`](#api-_signals)|核对signals：每项是DBC信号或位段信号。|
|[`_prepare`](#api-_prepare)|建立只读计划，定下文件接法，换算截取的时间段。|
|[`_output_name`](#api-_output_name)|定下输出文件名，并核对结果目录里没有将要写出的同名文件。|
|[`_plural`](#api-_plural)|写“数量 名词”，数量不是1时名词加s。|
|[`_skipped_lines`](#api-_skipped_lines)|把没解码的帧写成几行说明（摘要与记录共用）。|
|[`_more`](#api-_more)|清单截断时补的一句。|
|[`_span`](#api-_span)|一个数值表的起止时间。|
|[`decode_summary_text`](#api-decode_summary_text)|解码导出结束时打印的文本。|
|[`record_text`](#api-record_text)|把记录的内容排成给人看的文本（decode_record_<时间>.txt）。|
|[`json_summary`](#api-json_summary)|--json时打印的一行JSON。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from .planning.checks import PlanValidationError
from .sources.frame_kinds import LOG_SUFFIXES
```

</details>

<a id="api-DecodeResult"></a>
## `DecodeResult`

一次解码导出的结果。

tables为写出的数值表（绝对路径，按文件名排序；没分文件时只有一个<name>.csv），写MF4时为<name>.mf4；signals为说明表<name>_signals.csv，
写MF4时没有，为None；record为记录文件；
details为记录的内容（字典，供程序读；时间为纳秒整数），文本记录由它排版而成；html_report为HTML报告，没有写时为None。

```python
DecodeResult(tables: tuple, signals: 'Path | None', record: pathlib.Path, details: dict, html_report: 'Path | None' = None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tables`|tuple|是|无|写出的数值文件（Path），按文件名排序；CSV没有超过Excel上限时只有<name>.csv一个，MF4总是<name>.mf4一个。|
|`signals`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|说明表<name>_signals.csv的绝对路径：每个信号一行，含单位、系数、偏移、范围、取值表、取值次数与所在文件；写MF4时为None。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|记录“decode_record_<时间后缀>.txt”（给人看的文本）的绝对路径。|
|`details`|dict|是|无|记录的内容：输入、输出文件（各自的行数、列数、字节数、起止时间；MF4为组数与记录数）、各项帧数（读到、解码、DBC里没有、通道没有DBC、比DBC短、多路页不在DBC里等）、暂存用量；时间为纳秒整数。|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|HTML报告“decode_report_<时间后缀>.html”的绝对路径，时间后缀与记录相同；没有写报告时为None。|

源码：[`src/chronaxis/can_decode.py:57`](../../../src/chronaxis/can_decode.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalChoice"></a>
## `SignalChoice`

signals里的一项：一个DBC信号或位段信号，查出了位置。

```python
class SignalChoice
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|这一项在配置里的位置，例如'$.outputs.decoded_csv.signals[1]'。|
|`field`|SignalField|是|无|查到的信号位置（planning.frame_signals.SignalField）。|
|`name`|str &#124; None|是|无|位段信号的名字（表头用）；DBC信号为None（表头用DBC里的信号名）。|
|`unit`|str &#124; None|是|无|位段信号写的单位；DBC信号与没写时为None（DBC信号的单位取DBC）。|

源码：[`src/chronaxis/can_decode.py:73`](../../../src/chronaxis/can_decode.py#L73)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-DecodeChoice"></a>
## `DecodeChoice`

要导出哪些信号、怎样写。

messages与signals都为空时every为True：导出DBC里定义、文件里出现过的全部报文的全部信号。

```python
class DecodeChoice
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`messages`|tuple|是|无|messages里每个报文ID在各通道DBC里的定义：((通道, DbcFile, cantools报文), ...)，按写的先后。|
|`signals`|tuple|是|无|SignalChoice元组，按写的先后。|
|`every`|bool|是|无|True表示messages与signals都省略，导出全部报文。|
|`values`|str|是|无|'physical'、'choices'或'raw'。|
|`datetime`|bool|是|无|True时每个信号另加一列日期时间。|

源码：[`src/chronaxis/can_decode.py:83`](../../../src/chronaxis/can_decode.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Request"></a>
## `_Request`

整理后的解码导出请求。

```python
class _Request
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|dict|是|无|交给AnalysisPlan.from_dict的只读配置（写成CSV只是为了让每帧都带帧字段，实际不写报文文件；没有DBC）。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|相对路径的基准目录：Python参数时为当前目录，配置文件时为它所在的目录。|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|结果目录的绝对路径。|
|`name`|str &#124; None|是|无|用户写的输出文件名（不含扩展名）；None表示用第一个输入文件的名字。|
|`range`|RangeRequest &#124; None|是|无|截取的时间段（can_convert_ranges.RangeRequest）；不截取时为None。|
|`from_file`|bool|是|无|True表示请求来自配置文件，报错位置写配置字段；False写参数名。|
|`inputs`|tuple|是|无|用户原样给的输入文字，写进记录。|
|`options`|FileOptions &#124; None|是|无|逐文件的通道改号与时间挪动；都没写时为None。|
|`dbcs`|DbcChannels|是|无|各通道的DBC。|
|`choice`|[DecodeChoice](chronaxis.can_decode.md#api-DecodeChoice)|是|无|要导出的信号与写法。|
|`format`|str|否|'csv'|写成什么：'csv'或'mf4'。|

源码：[`src/chronaxis/can_decode.py:97`](../../../src/chronaxis/can_decode.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decode_can_files"></a>
## `decode_can_files`

把报文文件按DBC或位段解码，全部报文的信号写进一个CSV（每个信号一对“时间、数值”列），另写说明表与记录；也可以写成一个MF4文件。

```python
decode_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, dbc_by_channel: 'dict | None'=None, name: 'str | None'=None, messages: 'list[str | int] | None'=None, signals: 'list[dict] | None'=None, values: 'str | None'=None, datetime: 'bool | None'=None, ranges: 'list[str | dict] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, file_merge: 'str | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None, format: 'str | None'=None, report: bool=True) -> DecodeResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。一个解码导出配置文件（.yaml/.yml/.json），这时其余内容都写在配置里，这里不能再给； 或输入的ASC、BLF、MF4文件、目录、通配符（原始报文CSV要写列映射，只能用配置文件）。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录，不存在时新建；已有同名文件时报错，不覆盖。|
|`dbc_by_channel`|dict &#124; None|否|None|仅关键字。各通道的DBC，例如{'1': 'car.dbc'}；通道是改号以后的通道，可写几个通道；只用位段信号时可省略。|
|`name`|str &#124; None|否|None|仅关键字。输出文件名，不含扩展名；None时用第一个输入文件的名字。说明表写成<name>_signals.csv。|
|`messages`|list[str &#124; int] &#124; None|否|None|仅关键字。导出这些报文的全部信号，每项是一个报文ID（'0x1E5'或485）；None表示不按报文选。|
|`signals`|list[dict] &#124; None|否|None|仅关键字。另外只导出某几个信号。DBC信号写{'frame_id': ..., 'signal': ...}；位段信号写 {'name': ..., 'frame_id': ..., 'bits': {...}}，可写channel、unit；channel的省略规则与改写的field相同。bits的byte_count超过8 （最多64）时取值写成一串字节，如'04 05 06'。 messages与signals都为None时导出DBC里定义、文件里出现过的全部报文的全部信号。|
|`values`|str &#124; None|否|None|仅关键字。'physical'物理值（None时用它）、'choices'有取值表的写取值表文字、'raw'原始码 （数值列的表头末尾加raw，写回报文时由它认出原始码）。只用于CSV：MF4里几样都有。|
|`datetime`|bool &#124; None|否|None|仅关键字。True时每个信号另加一列日期时间（来源要有日期）；None或False只写秒数。只用于CSV：MF4文件里记着开始时刻。|
|`ranges`|list[str &#124; dict] &#124; None|否|None|仅关键字。截取的时间段，最多一段，写法与转换命令的ranges相同（文字“起点~终点”或含start、end的字典），不写段名。|
|`ids`|list[str &#124; int] &#124; None|否|None|仅关键字。只读这些报文ID，写法与转换命令的ids相同；None表示不按ID筛选。|
|`exclude_ids`|list[str &#124; int] &#124; None|否|None|仅关键字。不读这些报文ID；None表示不排除。|
|`channels`|list[int &#124; str] &#124; None|否|None|仅关键字。只读这些通道（从1起，按改号以后的通道）；None表示不按通道筛选。|
|`file_merge`|str &#124; None|否|None|仅关键字。多个文件在时间上怎么接：'merge_by_time'（None时用它）、'strict_validation'或'move_to_follow'，与转换命令相同。|
|`channel_map`|dict &#124; list[str] &#124; None|否|None|仅关键字。给某个文件的报文改通道号，写法与转换命令的channel_map相同；None表示不改号。|
|`time_shift`|dict &#124; list[str] &#124; None|否|None|仅关键字。把某个文件的报文时间整体挪动，写法与转换命令的time_shift相同；None表示不挪动。|
|`process_count`|int &#124; None|否|None|仅关键字。读ASC时最多用几个进程；None沿用配置（没有配置时为1）。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，读写中途调用，抛出异常即中止（暂存与已写的文件全部删除）。|
|`format`|str &#124; None|否|None|仅关键字。写成什么：'csv'（None时用它）或'mf4'。MF4里同一报文的信号共用一条时间轴，存原始码与换算，单位与取值表也在文件里，没有说明表。|
|`report`|bool|否|True|仅关键字。True（默认）时另写一份HTML报告decode_report_<时间后缀>.html，给人在浏览器里看；False时不写。解码失败时不写报告。|

### 返回说明

DecodeResult（数值表、说明表、记录与记录内容、HTML报告）。

### 异常说明

PlanValidationError为参数或配置不对（一份配置写了两种输出、报文或信号不在DBC里、values不认识、位段信号没写名字或重名、来源没有日期却要datetime、结果目录已有同名文件等，写出前报出）；ValueError为截取的时间段里一帧都没有、选中的信号一次都没取到值，或来源内容不在直接读取支持的范围内；OSError为读写失败（写HTML报告失败时也一样）。任何异常传出前，本次的暂存与已写的文件都已删除。

返回类型：[DecodeResult](chronaxis.can_decode.md#api-DecodeResult)。

源码：[`src/chronaxis/can_decode.py:113`](../../../src/chronaxis/can_decode.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_request"></a>
## `_request`

把参数或配置文件整理成_Request。

```python
_request(inputs: object, output: object, given: dict, process_count: 'int | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|object|是|无|位置或关键字。输入文字或配置文件；output (object): 结果目录；given (dict): 其余Python参数（没给的为None）；|
|`output`|object|是|无|位置或关键字。output (object): 结果目录|
|`given`|dict|是|无|位置或关键字。given (dict): 其余Python参数（没给的为None）|
|`process_count`|int &#124; None|是|无|位置或关键字。进程数上限。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为参数类型或写法不对、用配置文件时又给了别的参数、配置文件的内容不对。

返回类型：[_Request](chronaxis.can_decode.md#api-_Request)。

源码：[`src/chronaxis/can_decode.py:169`](../../../src/chronaxis/can_decode.py#L169)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_from_arguments"></a>
## `_from_arguments`

Python参数输入：拼成与配置文件同样的内容再核对，报错位置换成参数名。

```python
_from_arguments(items: list, output: Path, texts: tuple, given: dict, process_count: 'int | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`items`|list|是|无|位置或关键字。输入的文件、目录或通配符；output (Path): 结果目录；texts (tuple): 原样输入文字；|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。output (Path): 结果目录|
|`texts`|tuple|是|无|位置或关键字。texts (tuple): 原样输入文字|
|`given`|dict|是|无|位置或关键字。其余参数；process_count (int &#124; None): 进程数上限。|
|`process_count`|int &#124; None|是|无|位置或关键字。process_count (int &#124; None): 进程数上限。|

### 返回说明

_Request。

### 异常说明

PlanValidationError（位置为参数名）。

返回类型：[_Request](chronaxis.can_decode.md#api-_Request)。

源码：[`src/chronaxis/can_decode.py:196`](../../../src/chronaxis/can_decode.py#L196)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_renamed"></a>
## `_renamed`

Python参数输入时，把报错里的配置字段位置换成参数名（例如$.outputs.decoded_csv.values→values）。

```python
_renamed(error: PlanValidationError) -> PlanValidationError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`error`|[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)|是|无|位置或关键字。核对报出的错误。|

### 返回说明

新的PlanValidationError（单项）。

### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/can_decode.py:233`](../../../src/chronaxis/can_decode.py#L233)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_from_file"></a>
## `_from_file`

读解码导出配置文件。

```python
_from_file(path: Path, output: Path, texts: tuple, process_count: 'int | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。配置文件绝对路径；output (Path): 结果目录；texts (tuple): 原样输入文字；|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。output (Path): 结果目录|
|`texts`|tuple|是|无|位置或关键字。texts (tuple): 原样输入文字|
|`process_count`|int &#124; None|是|无|位置或关键字。命令行给的进程数，优先于配置里的execution.process_count。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为语法、结构或内容不对（位置为配置字段）；读文件失败时原因链里带OSError。

返回类型：[_Request](chronaxis.can_decode.md#api-_Request)。

源码：[`src/chronaxis/can_decode.py:248`](../../../src/chronaxis/can_decode.py#L248)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_document"></a>
## `_document`

核对解码导出配置的内容（配置文件与Python参数共用）。

```python
_document(raw: object, base: Path, output: Path, texts: tuple, process_count: 'int | None', *, from_file: bool, options: 'FileOptions | None') -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|object|是|无|位置或关键字。配置内容。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对路径的基准目录。|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录。|
|`texts`|tuple|是|无|位置或关键字。原样输入文字。|
|`process_count`|int &#124; None|是|无|位置或关键字。进程数上限，优先于配置里的execution.process_count。|
|`from_file`|bool|是|无|仅关键字。True表示来自配置文件（逐文件的channel_map、time_shift写在paths的文件项里）。|
|`options`|FileOptions &#124; None|是|无|仅关键字。Python参数给的逐文件选项（配置文件时为None，由文件项取得）。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为结构或内容不对：有分析内容、来源不是恰好一个、一份配置写了两种输出、没写decoded_csv或decoded_mf4、其中的项不对、ranges超过一段或写了段名、DBC读不了、报文或信号查不到。检查的先后: 先查结构与各项放对了地方，再加载DBC，最后查要导出的报文与信号。

返回类型：[_Request](chronaxis.can_decode.md#api-_Request)。

源码：[`src/chronaxis/can_decode.py:265`](../../../src/chronaxis/can_decode.py#L265)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_name_at"></a>
## `_name_at`

核对输出文件名。

```python
_name_at(value: object, where: str, format: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里的name；where (str): 报错位置；format (str): 'csv'或'mf4'。|
|`where`|str|是|无|位置或关键字。where (str): 报错位置|
|`format`|str|是|无|位置或关键字。format (str): 'csv'或'mf4'。|

### 返回说明

不带扩展名的名字。

### 异常说明

PlanValidationError为不合文件名规则（字符、占位符、扩展名与格式不符）。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:345`](../../../src/chronaxis/can_decode.py#L345)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-signals_file"></a>
## `signals_file`

说明表的文件名。

```python
signals_file(name: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。输出文件名（不带扩展名）。|

### 返回说明

例如'all_signals.csv'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:360`](../../../src/chronaxis/can_decode.py#L360)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_choice"></a>
## `read_choice`

核对messages、signals、values、datetime，查出要导出的报文与信号。

```python
read_choice(decoded: dict, dbcs: 'DbcChannels', where: str) -> DecodeChoice
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`decoded`|dict|是|无|位置或关键字。decoded_csv或decoded_mf4的原对象（键已核对）；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

DecodeChoice。

### 异常说明

PlanValidationError为messages、signals不是非空列表；报文ID不在任何通道的DBC里（列出可选的报文）；DBC信号或位段写法不对、查不到（见planning.frame_signals.resolve_signal_field）；位段信号没写name、名字不合规则或重名；values不是physical、choices、raw之一；datetime不是true或false；要导出全部报文或写了messages却没有DBC。

返回类型：[DecodeChoice](chronaxis.can_decode.md#api-DecodeChoice)。

源码：[`src/chronaxis/can_decode.py:365`](../../../src/chronaxis/can_decode.py#L365)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_messages"></a>
## `_messages`

核对messages：每个报文ID在哪些通道的DBC里有定义。

```python
_messages(value: object, dbcs: 'DbcChannels', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里messages的值；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

((通道, DbcFile, cantools报文), ...)，按写的先后，同一ID在各通道、各份定义各一项；重复写的ID只算一次。

### 异常说明

PlanValidationError为不是非空列表、ID写法不对、来源没有DBC、ID不在任何通道的DBC里（提示里列出DBC里的报文）。

返回类型：tuple。

源码：[`src/chronaxis/can_decode.py:390`](../../../src/chronaxis/can_decode.py#L390)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-bit_signal"></a>
## `bit_signal`

核对signals里按位定位的一项（解码导出，与改写的取值文件共用，CAN-TOOLS-04/A4）。

```python
bit_signal(item: dict, place: str, names: dict, dbcs: 'DbcChannels', extra: tuple=(), as_bytes: 'bool | None'=None) -> SignalChoice
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一项，含bits；place (str): 它在配置里的位置；names (dict): 已用的名字（不分大小写）→位置，核对后加入这一项；|
|`place`|str|是|无|位置或关键字。place (str): 它在配置里的位置|
|`names`|dict|是|无|位置或关键字。names (dict): 已用的名字（不分大小写）→位置，核对后加入这一项|
|`dbcs`|DbcChannels|是|无|位置或关键字。各通道的DBC，只用来确定省略的通道；extra (tuple): 另外允许写的键，由调用方自己核对（改写的取值文件为choices，解码导出没有）；|
|`extra`|tuple|否|()|位置或关键字。extra (tuple): 另外允许写的键，由调用方自己核对（改写的取值文件为choices，解码导出没有）|
|`as_bytes`|bool &#124; None|否|None|位置或关键字。bits指的一段当作数还是字节串，见planning.frame_signals.resolve_signal_field；省略时超过8个字节的是字节串。|

### 返回说明

SignalChoice。

### 异常说明

PlanValidationError为没写name、名字不合规则或已用过、键不对，或位置写法不对。写法与分析配置里定义位段信号相同：name必填（表头用），unit可写；valid_for、period这类分析用的项不收。

返回类型：[SignalChoice](chronaxis.can_decode.md#api-SignalChoice)。

源码：[`src/chronaxis/can_decode.py:423`](../../../src/chronaxis/can_decode.py#L423)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signals"></a>
## `_signals`

核对signals：每项是DBC信号或位段信号。

```python
_signals(value: object, dbcs: 'DbcChannels', where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里signals的值；dbcs (DbcChannels): 各通道的DBC；where (str): 它在配置里的位置。|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 各通道的DBC|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置。|

### 返回说明

SignalChoice元组，按写的先后。

### 异常说明

PlanValidationError为不是非空列表、某项不是对象、键不对、位段信号没写name或名字不合规则、位段信号重名、查不到信号。

返回类型：tuple。

源码：[`src/chronaxis/can_decode.py:446`](../../../src/chronaxis/can_decode.py#L446)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_prepare"></a>
## `_prepare`

建立只读计划，定下文件接法，换算截取的时间段。

```python
_prepare(request: _Request) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_decode.md#api-_Request)|是|无|位置或关键字。整理后的请求。|

### 返回说明

(AnalysisPlan, DirectFrameSource, can_convert_ranges.Segment, 交叠或挪动超过1秒的相邻文件列表)。

### 异常说明

PlanValidationError为来源配置不对、不是报文文件、文件接法用不了、截取的时间写法不对（Python参数时位置换成参数名）。做法: 与转换命令相同（can_convert._plan之后的几步），只是不写报文文件。

返回类型：tuple。

源码：[`src/chronaxis/can_decode.py:470`](../../../src/chronaxis/can_decode.py#L470)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_output_name"></a>
## `_output_name`

定下输出文件名，并核对结果目录里没有将要写出的同名文件。

```python
_output_name(request: _Request, direct: 'DirectFrameSource') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_decode.md#api-_Request)|是|无|位置或关键字。请求；direct (DirectFrameSource): 要读的各文件声明。|
|`direct`|DirectFrameSource|是|无|位置或关键字。direct (DirectFrameSource): 要读的各文件声明。|

### 返回说明

不带扩展名的名字（没写name时为第一个输入文件的名字）。

### 异常说明

PlanValidationError为第一个输入文件的名字不能作文件名（这时要写name），或结果目录里已有<name>.csv、分文件时可能用到的<name>_p序号、<name>_g序号的CSV或<name>_signals.csv，写MF4时只看<name>.mf4（列出这些文件，一个也不写）。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:505`](../../../src/chronaxis/can_decode.py#L505)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_plural"></a>
## `_plural`

写“数量 名词”，数量不是1时名词加s。

```python
_plural(count: int, word: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。数量；word (str): 单数名词。|
|`word`|str|是|无|位置或关键字。word (str): 单数名词。|

### 返回说明

例如'3 frames'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:531`](../../../src/chronaxis/can_decode.py#L531)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_skipped_lines"></a>
## `_skipped_lines`

把没解码的帧写成几行说明（摘要与记录共用）。

```python
_skipped_lines(frames: dict, shown: 'int | None'=SHOWN) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。记录里的frames一项；shown (int &#124; None): 按报文列出的清单最多写几项（屏幕摘要用SHOWN），None表示全部列出（记录用）。|
|`shown`|int &#124; None|否|SHOWN|位置或关键字。shown (int &#124; None): 按报文列出的清单最多写几项（屏幕摘要用SHOWN），None表示全部列出（记录用）。|

### 返回说明

[(标签, 文字或文字列表), ...]；没有这类帧的项不写。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_decode.py:537`](../../../src/chronaxis/can_decode.py#L537)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_more"></a>
## `_more`

清单截断时补的一句。

```python
_more(count: int, shown: 'int | None') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。清单的总项数；shown (int &#124; None): 写出了几项，None表示全部写出。|
|`shown`|int &#124; None|是|无|位置或关键字。shown (int &#124; None): 写出了几项，None表示全部写出。|

### 返回说明

例如' and 39 more; the record lists them all'；没有截断时为空。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:570`](../../../src/chronaxis/can_decode.py#L570)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_span"></a>
## `_span`

一个数值表的起止时间。

```python
_span(item: dict, dated: bool) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。数值表的记录；dated (bool): 来源有没有日期。|
|`dated`|bool|是|无|位置或关键字。dated (bool): 来源有没有日期。|

### 返回说明

例如'2026-07-03 15:59:06.000 ~ 15:59:09.500'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:578`](../../../src/chronaxis/can_decode.py#L578)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-decode_summary_text"></a>
## `decode_summary_text`

解码导出结束时打印的文本。

```python
decode_summary_text(details: dict, record: Path, report: 'Path | None'=None) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。DecodeResult.details；record (Path): 记录文件；report (Path &#124; None): HTML报告，没有写时为None，不显示这一行。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。record (Path): 记录文件|
|`report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。report (Path &#124; None): HTML报告，没有写时为None，不显示这一行。|

### 返回说明

多行文本，例如: decoded        22 frames read, 18 decoded -> 14 signals in 1 CSV file output folder  C:/out all.csv  7 rows, 28 columns, 1,021 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500 signal list    C:/out/all_signals.csv record         C:/out/decode_record_20261219_231000_000000.txt html report    C:/out/decode_report_20261219_231000_000000.html写MF4时每个文件一行组数与记录数，没有signal list、split、temporary几行，没取到值的信号个数另起一行。

### 异常说明

无。每个数值表一行；没解码的帧、分了文件的原因、暂存用量各一行。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:589`](../../../src/chronaxis/can_decode.py#L589)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-record_text"></a>
## `record_text`

把记录的内容排成给人看的文本（decode_record_<时间>.txt）。

```python
record_text(details: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。DecodeResult.details。|

### 返回说明

多行文本，以换行结尾。

### 异常说明

无。写法: 每行一项，标签为直白的英文、按段对齐；依次为生成时间与设备、输入与DBC、输出与写法、各种帧数、各数值表。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:630`](../../../src/chronaxis/can_decode.py#L630)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-json_summary"></a>
## `json_summary`

--json时打印的一行JSON。

```python
json_summary(result: DecodeResult) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|[DecodeResult](chronaxis.can_decode.md#api-DecodeResult)|是|无|位置或关键字。结果。|

### 返回说明

JSON文字：status、output、tables、signals、record、写了报告时的html_report与details（记录的全部内容）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_decode.py:683`](../../../src/chronaxis/can_decode.py#L683)（行号对应 Chronaxis 0.7.0 源码）。
