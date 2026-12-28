# `chronaxis.can_convert`

报文文件转换（FRAME-CONVERT-01）：`chronaxis can convert`命令与`convert_can_files`函数。

做什么: 读一组ASC、BLF或原始报文CSV文件，不分析、不解码，按需要截取时间段，写成ASC、BLF或报文CSV文件。
    默认每个源文件写一个输出文件（各文件共用一个日期行，时间接着往下走，在CANoe里一起加载不会叠在一起）；
    merge为True时合成一个文件。不需要DBC。
    转换配置里写了按信号改写（outputs.can_frames.edits，CAN-TOOLS-03，检查在can_convert_signals）时可以写dbc_by_channel；
    这一版还不能执行改写，写了时检查完就报错停下，什么文件也不写。解码后的值导出为CSV由chronaxis can decode（can_decode）运行，
    转换配置写了outputs.decoded_csv时报错并提示改用它。
    可按报文ID或通道只写出一部分（CAN-TOOLS-01：ids、exclude_ids、channels，规则见results.frame_filter）；
    筛选后一帧都没有时报错，并列出文件里实际有的ID与通道。
    可按时长或帧数把输出切成几份（CAN-TOOLS-02：piece_duration、piece_frames，规则见results.frame_pieces），
    文件名里的{piece}换成份的序号；各份共用这次输出的日期行或BLF文件头开始时刻，时间接着往下走。
    可给某个文件的报文改通道号、把某个文件的时间整体挪动（CHANNEL-MERGE-01：channel_map、time_shift，规则见can_convert_files），
    用于把同一事件分通道录制的几个文件合成一个文件；交叠的文件按通道写说明或警告。
输入: 文件、目录或通配符（展开规则与配置里的paths相同），或一个转换配置文件（.yaml/.yml/.json）。
输出: 报文文件直接写进output目录（不另建子文件夹），文件名由用户的name给出（必填，见results.frame_names）；
    另写一份给人看的文本转换记录`conversion_record_<时间后缀>.txt`（CAN-TOOLS-01改为文本），记下输入、各段、筛选条件、各输出文件对应的源文件、帧数与首末帧的日期时间；同样内容以字典放在ConvertResult.details。
    默认再写一份同一时间后缀的HTML报告（HTML-REPORT-01，report.convert_page），内容取自同一份字典；report为False时不写，也不加载报告的代码。
流程:
    1. 把命令行参数或转换配置文件整理成一份“只导出、不分析、没有DBC”的分析配置，交AnalysisPlan.from_dict核对
       （来源的时间、逐文件start与offset、导出的时间依据与日期等规则与分析配置完全相同）。
    2. 运行开始规则（file_merge的接法与move_to_follow的平移、ASC相对时间分卷按日期补偏移）与分析运行相同（sources.file_merge_auto）。
    3. 截取时间段换算成分析时间范围（can_convert_ranges），每段一个直接导出范围；全部段一趟读取写出。
    4. 先写进output里本次独占的暂存文件夹，全部写完后逐个移进output；移入时不覆盖已有文件，开始前也按全部可能的
       文件名检查过一遍，有同名文件时一个也不写。失败时只删除本次自己的暂存与已移入的文件。
依赖: 直接导出引擎（results.direct_frame_export），不退回逐帧导出：走不了直接导出时报错并说明原因。
约束: 不读写RefProjects；不覆盖、不删除用户已有文件；不保存原帧副本或逐帧旁表。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[FileOptions](chronaxis.can_convert_files.md#api-FileOptions)、[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PieceRule](chronaxis.results.frame_pieces.md#api-PieceRule)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[TaskClock](chronaxis.report.common.md#api-TaskClock)

## 对象导航

|对象|用途|
|---|---|
|[`ConvertResult`](#api-ConvertResult)|一次转换的结果。|
|[`_Request`](#api-_Request)|整理后的转换请求。|
|[`_Request.where`](#api-_Request-where)|给出报错位置的写法：命令行时写参数名，配置文件时写字段位置。|
|[`convert_can_files`](#api-convert_can_files)|把报文文件转换成ASC、BLF、MF4或报文CSV，可截取时间段、按报文ID或通道只写出一部分、按信号改写报文；不分析，只有改写时才要DBC。|
|[`_request`](#api-_request)|把参数或转换配置文件整理成_Request。|
|[`_selection`](#api-_selection)|核对命令行或Python参数给的筛选条件，整理成配置filter的写法。|
|[`_from_file`](#api-_from_file)|读转换配置文件。|
|[`_same_format`](#api-_same_format)|没写输出格式时用哪一种：输入全是ASC写ASC，全是BLF写BLF，全是MF4写MF4。|
|[`piece_rule`](#api-piece_rule)|核对切成几份的写法（CAN-TOOLS-02），整理成PieceRule。|
|[`_analysis_config`](#api-_analysis_config)|补上分析配置要求的项，得到一份只导出、不分析的配置。|
|[`_renamed`](#api-_renamed)|命令行输入时，把报错里的配置字段位置换成参数名（例如$.outputs.can_frames.name→--name）。|
|[`_plan`](#api-_plan)|建立只导出的计划，并核对来源是能转换的报文文件。|
|[`_names`](#api-_names)|核对用户的名字并算出各段的文件名写法；检查重名与结果目录里已有的同名文件。|
|[`_write`](#api-_write)|一趟读取写出全部段，移进结果目录，写HTML报告与转换记录。|
|[`filter_words`](#api-filter_words)|把筛选条件写成一句英文短语（转换记录与命令行摘要用）。|
|[`piece_words`](#api-piece_words)|把切法写成一句英文（转换记录与命令行摘要用，CAN-TOOLS-02）。|
|[`option_lines`](#api-option_lines)|把逐文件的通道改号或时间挪动写成每个文件一行（转换记录与命令行摘要用，CHANNEL-MERGE-01）。|
|[`record_text`](#api-record_text)|把转换记录的内容排成给人看的文本（CAN-TOOLS-01/D1）。|
|[`edit_rows`](#api-edit_rows)|一条改写的计数写成几行（转换记录用；摘要用edit_words）。|
|[`_table_text`](#api-_table_text)|取出按取值表改写的一项说明文字（最大取整误差或写入值的范围）。|
|[`_unused_text`](#api-_unused_text)|取值表里有几个点没用上（值变化比报文快，或那段时间没有这个报文）。|
|[`edit_details`](#api-edit_details)|按取值表改写时，命令行摘要在计数下面另写的几行：写入值的范围与最大取整误差、没用上的点（CAN-TOOLS-04/A1）。|
|[`_no_values_text`](#api-_no_values_text)|取值文件的一列一个值也没有（只有时刻的模板，或空列）时的提醒。|
|[`edit_tables`](#api-edit_tables)|改写用了哪些取值文件（转换记录与--json用，CAN-TOOLS-04/A4）。|
|[`tables_of`](#api-tables_of)|由运行清单里各条改写的记录整理出用了哪些取值文件，写法同edit_tables（CAN-TOOLS-04/D1）。|
|[`table_lines`](#api-table_lines)|把用到的取值文件写成每条配置一行（转换记录与命令行摘要用）。|
|[`edit_words`](#api-edit_words)|一条改写的计数写成一句（命令行摘要用）。|
|[`_filtered_message`](#api-_filtered_message)|组织“筛选后一帧都没有”的报错。|
|[`_own_directory`](#api-_own_directory)|在结果目录里建本次独占的暂存文件夹。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from .planning.checks import PlanValidationError
from .results.frame_names import FORMATS
from .sources.frame_kinds import CAN_SOURCES, LOG_SUFFIXES, frame_kind, path_kind
```

</details>

<a id="api-ConvertResult"></a>
## `ConvertResult`

一次转换的结果。

files为写进output的报文文件（绝对路径，按段、源文件先后）；record为转换记录文件的绝对路径；
file_merge为文件在时间上的接法（strict_validation、merge_by_time或move_to_follow）；
notes为说明与警告：ASC分卷对齐、move_to_follow平移（与run的file_merge_notes相同），以及交叠文件按通道的说明与没用上的改号（CHANNEL-MERGE-01）；
details为转换记录的内容（字典，供程序读；时间为纳秒整数），文本转换记录由它排版而成；
html_report为HTML报告的绝对路径，没有写报告时为None。

```python
ConvertResult(files: tuple[pathlib.Path, ...], record: pathlib.Path, file_merge: str, notes: tuple[str, ...], details: dict, html_report: 'Path | None' = None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), ...]|是|无|写进结果目录的报文文件（绝对路径），按段、源文件先后；不含转换记录。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|转换记录“conversion_record_<时间后缀>.txt”（给人看的文本）的绝对路径。|
|`file_merge`|str|是|无|文件在时间上的接法：strict_validation、merge_by_time或move_to_follow（没写时为merge_by_time）。|
|`notes`|tuple[str, ...]|是|无|说明与警告：ASC分卷对齐、没写file_merge时按先后读的原因、move_to_follow每个文件挪了多少、交叠文件按通道的说明、没用上的通道改号；没有可说明的事项时为空元组。|
|`details`|dict|是|无|转换记录的内容（字典）：kind、created、device_label、inputs、files（源文件）、output、format、split、file_merge、file_merge_notes、ranges、可选filter、可选pieces（切法：duration_ns与duration，或frames）、可选channel_map（每项file与map）与time_shift（每项file与shift_ns），以及outputs（每个输出文件的file、range、sources、frames、first_ns、last_ns、date_line_ns、time_basis）；时间为纳秒整数，与文本记录里的日期时间是同一时刻。|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|HTML报告“conversion_report_<时间后缀>.html”的绝对路径，时间后缀与转换记录相同；没有写报告时为None。|

源码：[`src/chronaxis/can_convert.py:67`](../../../src/chronaxis/can_convert.py#L67)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Request"></a>
## `_Request`

整理后的转换请求。

config为交给AnalysisPlan的配置dict；base为相对路径的基准目录；output为结果目录（绝对路径）；
name为用户的名字（未填占位符）；ranges为can_convert_ranges.RangeRequest元组（没有截取时为空）；
from_file为是否来自转换配置文件；inputs为用户原样给的输入文字（写进转换记录）。

```python
class _Request
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|dict|是|无|交给AnalysisPlan.from_dict的只导出配置（没有信号、计算与DBC）。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|配置里相对路径的基准目录：命令行时为当前目录，配置文件时为它所在的目录。|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|结果目录的绝对路径。|
|`name`|str|是|无|用户给的输出文件名，占位符尚未填写。|
|`ranges`|tuple|是|无|can_convert_ranges.RangeRequest元组；没有截取时为空元组。|
|`from_file`|bool|是|无|True表示请求来自转换配置文件，报错位置写配置字段；False写命令行参数名。|
|`inputs`|tuple[str, ...]|是|无|用户原样给的输入文字，写进转换记录。|
|`options`|[FileOptions](chronaxis.can_convert_files.md#api-FileOptions) &#124; None|否|None|逐文件的通道改号与时间挪动（CHANNEL-MERGE-01）；都没写时为None。|
|`pieces`|[PieceRule](chronaxis.results.frame_pieces.md#api-PieceRule) &#124; None|否|None|按时长或帧数切成几份的规则（CAN-TOOLS-02）；不切时为None。|
|`signals`|SignalOptions &#124; None|否|None|解码导出与改写用的项（CAN-TOOLS-03，can_convert_signals）；命令行输入时为None。|

源码：[`src/chronaxis/can_convert.py:86`](../../../src/chronaxis/can_convert.py#L86)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Request-where"></a>
### `_Request.where`

给出报错位置的写法：命令行时写参数名，配置文件时写字段位置。

```python
_Request.where(item: str) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|str|是|无|位置或关键字。'name'、'ranges'、'inputs'或'output'。|

#### 返回说明

文字，例如'--name'或'$.outputs.can_frames.name'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert.py:105`](../../../src/chronaxis/can_convert.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-convert_can_files"></a>
## `convert_can_files`

把报文文件转换成ASC、BLF、MF4或报文CSV，可截取时间段、按报文ID或通道只写出一部分、按信号改写报文；不分析，只有改写时才要DBC。

```python
convert_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None'=None, format: 'str | None'=None, merge: bool=False, file_merge: 'str | None'=None, ranges: 'list[str | dict] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, piece_duration: 'str | None'=None, piece_frames: 'int | str | None'=None, dbc_by_channel: 'dict | None'=None, edits: 'list[dict] | None'=None, fix_counter_checksum: 'bool | None'=None, protection: 'list[dict] | None'=None, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None, report: bool=True) -> ConvertResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。输入文件、目录或通配符（可混写ASC、BLF与MF4，只给一个文件也可以）； 或一个转换配置文件路径（.yaml/.yml/.json），用配置文件时name、format、merge、file_merge、ranges、ids、exclude_ids、channels、 channel_map、time_shift、dbc_by_channel、edits、fix_counter_checksum、protection都写在配置里，这里不能再给。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录，不存在时新建；报文文件直接写在里面，不覆盖已有文件。|
|`name`|str &#124; None|否|None|仅关键字。输出文件名（必填，不含扩展名，程序按格式加上）。多个源文件分开写出时必须含{source}（换成各源文件名）， 截多段时必须含{range}（换成段名）。|
|`format`|str &#124; None|否|None|仅关键字。'asc'、'blf'、'mf4'或'csv'；省略时输入全是ASC就写ASC、全是BLF就写BLF、全是MF4就写MF4，混合时必须给。|
|`merge`|bool|否|False|仅关键字。False（默认）每个在范围内有报文的源文件写一个文件；True合成一个文件。|
|`file_merge`|str &#124; None|否|None|仅关键字。多个源文件在时间上怎么接（VOLUME-JOIN-01）：'merge_by_time'所有报文按时间先后排（省略时用它）； 'strict_validation'按给出的先后一个接一个读，时间不改，后一个文件开头比前一个结尾早就报错； 'move_to_follow'后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒。|
|`ranges`|list[str &#124; dict] &#124; None|否|None|仅关键字。截取的时间段。每项是与命令行--range相同写法的文字“[段名=]起点~终点”， 或含name、start、end的字典；起点包含、终点不含，一端不限时省略或留空。时间写法跟文件里记录时间的方式一致： 文件有日期写日期时间（如2026-07-03 04:02:30.5），只有时刻写时刻，数字时间戳写时间戳；ASC、BLF与MF4另可写 报文自带的秒数“文件名@秒数”（只有一个输入文件时可省文件名）。没写am/pm按24小时制，写了按12小时制； 比较的是文件里记录的日期时间。|
|`ids`|list[str &#124; int] &#124; None|否|None|仅关键字。只写出这些报文ID；每项是一个ID（'0x1E5'十六进制、'485'或485十进制）或一个范围 '0x100-0x1FF'（两端都含）。标准帧与扩展帧数值相同时都算。错误帧没有ID，写了ids时不写出。省略表示不按ID选。|
|`exclude_ids`|list[str &#124; int] &#124; None|否|None|仅关键字。不写出这些报文ID，写法同ids；与ids同时给时先选后去。错误帧不受它影响。|
|`channels`|list[int &#124; str] &#124; None|否|None|仅关键字。只写出这些通道（从1起，按改号以后的通道）；省略表示不按通道选。|
|`channel_map`|dict &#124; list[str] &#124; None|否|None|仅关键字。给某个文件的报文改通道号（CHANNEL-MERGE-01）：{'B.blf': 2}把B.blf的报文全部改记为通道2 （文件里只能有一个通道）；{'B.blf': {1: 3, 2: 4}}逐个通道改，没写的通道不变。新通道号为1至255。文件写文件名， 同名时写路径，可带*、?通配符。也接受命令行写法的文字列表['B.blf=2', 'B.blf:1=3']。省略表示不改号。|
|`time_shift`|dict &#124; list[str] &#124; None|否|None|仅关键字。把某个文件的报文时间整体挪动（CHANNEL-MERGE-01）：{'B.blf': '-0.35s'}，单位s、ms、us或ns； 分析时间与写出时间一起挪，做法与move_to_follow的平移相同。也接受['B.blf=-0.35s']。省略表示不挪动。|
|`piece_duration`|str &#124; None|否|None|仅关键字。按时长切成几份（CAN-TOOLS-02）：每份最多这么长时间，写法如'600s'（单位s、ms、us或ns）。 第一份从截取段的起点开始（没截取或起点不限时从这一路的第一帧开始），每份含起点、不含终点； 某个时长里一帧都没有时不写空文件，序号不跳号。与piece_frames二选一；文件名必须含{piece}。省略表示不切。|
|`piece_frames`|int &#124; str &#124; None|否|None|仅关键字。按帧数切成几份：每份最多这么多帧（正整数），最后一份可以不满。与piece_duration二选一。 merge为False（每个源文件一份）时每个源文件的输出各自切，截多段时每段各自切。省略表示不切。|
|`dbc_by_channel`|dict &#124; None|否|None|仅关键字。各通道的DBC，例如{'1': 'car.dbc'}，只用于按信号改写（edits）；通道是改号以后的通道。省略表示没有DBC。|
|`edits`|list[dict] &#124; None|否|None|仅关键字。按信号改写报文（CAN-TOOLS-03），写法与转换配置的outputs.can_frames.edits相同：每项写field （{'frame_id': ..., 'signal': ...}或{'channel': ..., 'frame_id': ..., 'bits': {...}}）与value、raw、points、wave之一，可写ranges只改这些时间段。 field写bits时可另写choices（各码的文字，例如[[0, 'Idle'], [1, 'Charging']]，CAN-TOOLS-04），value与points里就能写这些文字。 bits写byte与byte_count（2至64个字节）时，raw与points的值可以写成一串字节，例如'AA BB CC'，按帧里的先后原样写；超过8个字节的位置只能这样写。 points是取值表（CAN-TOOLS-04），例如[[2, 350], [6, 420]]：每帧按写出时刻取值；另可写connect（'previous'、'linear'或'smooth'）、 outside（'keep'或'hold'）、overflow（'error'或'clamp'）、origin（'file'或'range'，从每个ranges段的开始算起）、 repeat（'forever'或遍数）与period（一遍的时长）。写table代替field时，值取自一个或几个CSV文件（版式与can decode写出的表相同）， 每个数值列各成一条改写；另可写columns（只取这些表头）与signals（按位定位的列的位置，也可写choices）。 写wave代替points时，值由内置波形算出，例如{'type': 'sine', 'offset': 20, 'amplitude': 10, 'period': '2s'}，type还有'pulse'、'saw'、'exp'、'noise'。 apply为'add'或'multiply'时，与帧里原来的值相加或相乘（省略为'set'，替换）；raw、文字与字节串只能替换。 values为'raw'时，这条改写里的数都是原始码（省略为'physical'，物理值）；取值文件里表头末尾有raw的列 （解码导出values='raw'时加上）总是原始码，不用写它；没有这个标记的原始码表（0.6.0导出的）写回时必须写。 按列出的先后应用，同一个信号的后一条作用在前一条改完的值上；不打开fix_counter_checksum时计数器与校验码保持原值。省略表示不改写。|
|`fix_counter_checksum`|bool &#124; None|否|None|仅关键字。改写后是否校正计数器与校验码（CAN-TOOLS-03/C3），与转换配置的outputs.can_frames.fix_counter_checksum 相同：True时按protection校正，必须同时给edits与protection；False或省略时保持原值。只给它而没给edits时报错。|
|`protection`|list[dict] &#124; None|否|None|仅关键字。带计数器、校验码的报文及算法，写法与转换配置的outputs.can_frames.protection相同：每项写frame_id、 counter、checksum（DBC里的信号名）与algorithm（'sum_xor_ff'、'sum'、'xor'或'crc8'；crc8另写polynomial、init、xor_out，可写reflect）， 可写channel与bytes（[起, 止]，两端都含）。只在fix_counter_checksum为True时给；省略表示不校正。|
|`process_count`|int &#124; None|否|None|仅关键字。读ASC时最多用几个进程；省略沿用配置（没有配置时为1）。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，读写中途调用，抛出异常即中止（已写的暂存全部删除）。|
|`report`|bool|否|True|仅关键字。True（默认）时另写一份HTML报告conversion_report_<时间后缀>.html，给人在浏览器里看；False时不写。转换失败时不写报告。|

### 返回说明

ConvertResult（写出的文件、转换记录与HTML报告的路径、实际文件衔接方式与说明；改写时details里有各条改写的计数，校正时另有各报文的校正计数）。

### 异常说明

PlanValidationError为参数或配置不对（名字、时间写法、范围、格式、ID或通道写法、文件不存在、结果目录已有同名文件等，写出前报出）；ValueError为某一段一帧都没有（列出文件记录的起止时刻）、筛选后一帧都没有（列出文件里实际有的ID与通道），来源内容不在直接导出支持的范围内，或改写在某一帧算出的值越界（overflow为error）；OSError为读写失败（写HTML报告失败时也一样）。任何异常传出前，本次的暂存与已移入的文件都已删除。

返回类型：[ConvertResult](chronaxis.can_convert.md#api-ConvertResult)。

源码：[`src/chronaxis/can_convert.py:118`](../../../src/chronaxis/can_convert.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_request"></a>
## `_request`

把参数或转换配置文件整理成_Request。

```python
_request(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None', format: 'str | None', merge: bool, file_merge: 'str | None', ranges: 'list[str | dict] | None', selection: dict, process_count: 'int | None', channel_map: 'dict | list | None'=None, time_shift: 'dict | list | None'=None, pieces: 'dict | None'=None, dbc_by_channel: 'dict | None'=None, edits: 'list | None'=None, correction: 'dict | None'=None) -> _Request
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。输入文件、目录、通配符，或一个转换配置文件路径。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录。|
|`name`|str &#124; None|是|无|仅关键字。输出文件名（命令行输入时必填；用配置文件时须为None）。|
|`format`|str &#124; None|是|无|仅关键字。输出格式asc、blf、csv或mf4；None按输入决定。|
|`merge`|bool|是|无|仅关键字。True合成一个文件。|
|`file_merge`|str &#124; None|是|无|仅关键字。strict_validation、merge_by_time或move_to_follow；None表示没写（按merge_by_time）。|
|`ranges`|list[str &#124; dict] &#124; None|是|无|仅关键字。截取的各段（文字或字典）；None表示不截取。|
|`selection`|dict|是|无|仅关键字。筛选条件{'ids': 列表或None, 'exclude_ids': 列表或None, 'channels': 列表或None}；全为None表示不筛选。|
|`process_count`|int &#124; None|是|无|仅关键字。读ASC的进程数上限；None沿用配置或默认。|
|`channel_map`|dict &#124; list &#124; None|否|None|仅关键字。逐文件的通道改号；time_shift (dict &#124; list &#124; None): 逐文件的时间挪动（写法见convert_can_files）。|
|`time_shift`|dict &#124; list &#124; None|否|None|仅关键字。time_shift (dict &#124; list &#124; None): 逐文件的时间挪动（写法见convert_can_files）。     pieces (dict &#124; None): 切成几份的写法{'duration': 文字或None, 'frames': 整数、文字或None}（CAN-TOOLS-02）|
|`pieces`|dict &#124; None|否|None|仅关键字。切成几份的写法{'duration': 文字或None, 'frames': 整数、文字或None}（CAN-TOOLS-02）；None表示不切。|
|`dbc_by_channel`|dict &#124; None|否|None|仅关键字。Python参数给的各通道DBC（只用于改写）；None表示没给。|
|`edits`|list &#124; None|否|None|仅关键字。Python参数给的改写（写法同转换配置的edits）；None表示没给。|
|`correction`|dict &#124; None|否|None|仅关键字。Python参数给的校正{'fix_counter_checksum': 值或None, 'protection': 值或None}（CAN-TOOLS-03/C3）； None或两项都是None表示没给。|

### 返回说明

_Request。

### 异常说明

PlanValidationError为参数类型或写法不对、配置文件里有不认识或分析才用的内容、与命令行重复给出、输入文件展开失败。

返回类型：[_Request](chronaxis.can_convert.md#api-_Request)。

源码：[`src/chronaxis/can_convert.py:246`](../../../src/chronaxis/can_convert.py#L246)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_selection"></a>
## `_selection`

核对命令行或Python参数给的筛选条件，整理成配置filter的写法。

```python
_selection(selection: dict) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`selection`|dict|是|无|位置或关键字。{'ids', 'exclude_ids', 'channels'}，各为列表或None。|

### 返回说明

只含给了的项的dict（原样的值，交给计划核对时再读一遍）；都没给时为空dict。

### 异常说明

PlanValidationError为某项不是列表、或写法看不懂（位置写参数名与第几项，例如--id[1]）。做法: 先按参数名核对一遍，报错写参数名而不是配置字段位置；读法与配置filter相同（results.frame_filter）。

返回类型：dict。

源码：[`src/chronaxis/can_convert.py:350`](../../../src/chronaxis/can_convert.py#L350)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_from_file"></a>
## `_from_file`

读转换配置文件。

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

返回类型：[_Request](chronaxis.can_convert.md#api-_Request)。

源码：[`src/chronaxis/can_convert.py:376`](../../../src/chronaxis/can_convert.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_same_format"></a>
## `_same_format`

没写输出格式时用哪一种：输入全是ASC写ASC，全是BLF写BLF，全是MF4写MF4。

```python
_same_format(files: list) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|list|是|无|位置或关键字。展开后的输入文件。|

### 返回说明

'asc'、'blf'、'mf4'；混合输入为None，由调用方要求写明。

### 异常说明

ValueError为扩展名认不出来。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_convert.py:457`](../../../src/chronaxis/can_convert.py#L457)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-piece_rule"></a>
## `piece_rule`

核对切成几份的写法（CAN-TOOLS-02），整理成PieceRule。

```python
piece_rule(duration: object, frames: object, where: 'list[str]', group: 'str | None'=None) -> 'PieceRule | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`duration`|object|是|无|位置或关键字。每份的时长文字，例如'600s'；None表示没写。|
|`frames`|object|是|无|位置或关键字。每份的帧数，正整数或只含数字的文字（命令行给的是文字）；None表示没写。|
|`where`|list[str]|是|无|位置或关键字。两项报错位置，依次对应duration与frames（命令行写参数名，配置写字段位置）。|
|`group`|str &#124; None|否|None|位置或关键字。配置里pieces对象的位置；两项都没写时报在这里。命令行为None（两项都没写表示不切）。|

### 返回说明

PieceRule；命令行两项都没写时为None。

### 异常说明

PlanValidationError为两项都写了、配置里两项都没写、时长不是带单位的正数、帧数不是正整数。

返回类型：[PieceRule](chronaxis.results.frame_pieces.md#api-PieceRule) &#124; None。

源码：[`src/chronaxis/can_convert.py:469`](../../../src/chronaxis/can_convert.py#L469)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_analysis_config"></a>
## `_analysis_config`

补上分析配置要求的项，得到一份只导出、不分析的配置。

```python
_analysis_config(config: dict, process_count: 'int | None', memory: 'int | None'=None) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|dict|是|无|位置或关键字。含sources、outputs（及可选metadata）的转换内容；process_count (int &#124; None): 进程数；|
|`process_count`|int &#124; None|是|无|位置或关键字。process_count (int &#124; None): 进程数|
|`memory`|int &#124; None|否|None|位置或关键字。内存额度（字节），None为没写，按省略时的额度。|

### 返回说明

新dict（不改参数）。

### 异常说明

无。做法: 不写信号与计算；名字里的{range}先换成“range”，让分析配置的名字检查照常核对其余部分（{range}由本模块另行核对与填写）。

返回类型：dict。

源码：[`src/chronaxis/can_convert.py:504`](../../../src/chronaxis/can_convert.py#L504)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_renamed"></a>
## `_renamed`

命令行输入时，把报错里的配置字段位置换成参数名（例如$.outputs.can_frames.name→--name）。

```python
_renamed(error: PlanValidationError) -> PlanValidationError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`error`|[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)|是|无|位置或关键字。计划核对报出的错误（可含多项）。|

### 返回说明

新的PlanValidationError（单项）。

### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/can_convert.py:524`](../../../src/chronaxis/can_convert.py#L524)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_plan"></a>
## `_plan`

建立只导出的计划，并核对来源是能转换的报文文件。

```python
_plan(request: _Request)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_convert.md#api-_Request)|是|无|位置或关键字。整理后的转换请求。|

### 返回说明

AnalysisPlan。

### 异常说明

PlanValidationError为配置不对；命令行输入时位置换成参数名。

源码：[`src/chronaxis/can_convert.py:540`](../../../src/chronaxis/can_convert.py#L540)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_names"></a>
## `_names`

核对用户的名字并算出各段的文件名写法；检查重名与结果目录里已有的同名文件。

```python
_names(request: _Request, files: tuple, segments: list, spec: 'FrameExportSpec') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_convert.md#api-_Request)|是|无|位置或关键字。转换请求。files: 直接导出要读的各文件声明（有path属性）。|
|`files`|tuple|是|无|位置或关键字。request (_Request): 转换请求。files: 直接导出要读的各文件声明（有path属性）。     segments (list): can_convert_ranges.Segment列表（没有截取时为一个不限范围的段）。     spec (FrameExportSpec): 写出规格（split、format）。|
|`segments`|list|是|无|位置或关键字。can_convert_ranges.Segment列表（没有截取时为一个不限范围的段）。|
|`spec`|FrameExportSpec|是|无|位置或关键字。写出规格（split、format）。|

### 返回说明

与segments一一对应的名字列表：{range}已换成段名，分开写出时仍含{source}（由直接导出按源文件填）。

### 异常说明

PlanValidationError为名字不合规则（占位符、字符、长度）、截多段时有段没起名、文件名重名，或结果目录里已有将要写出的同名文件（列出这些文件，一个也不写）。做法: 分开写出时哪些源文件在段内有报文要读完才知道，这里按每段×每个源文件的全部可能名字检查，宁严勿漏。

返回类型：list。

源码：[`src/chronaxis/can_convert.py:558`](../../../src/chronaxis/can_convert.py#L558)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_write"></a>
## `_write`

一趟读取写出全部段，移进结果目录，写HTML报告与转换记录。

```python
_write(request: _Request, plan: 'AnalysisPlan', direct: 'DirectFrameSource', segments: list, names: list, check_cancel: 'Callable[[], None] | None', pairs: 'list | None'=None, edits: 'FrameEditSet | None'=None, clock: 'TaskClock | None'=None) -> ConvertResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[_Request](chronaxis.can_convert.md#api-_Request)|是|无|位置或关键字。整理后的转换请求（结果目录、用户原样输入）。|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已按运行开始规则确定文件衔接方式的只导出计划。|
|`direct`|DirectFrameSource|是|无|位置或关键字。直接导出要读的各文件声明与衔接方式。|
|`segments`|list|是|无|位置或关键字。can_convert_ranges.Segment列表，每段一个直接导出范围。|
|`names`|list|是|无|位置或关键字。_names的返回，与segments一一对应的文件名写法。|
|`check_cancel`|Callable[[], None] &#124; None|是|无|位置或关键字。可选取消回调，交给直接导出在读写中途调用。|
|`pairs`|list &#124; None|否|None|位置或关键字。运行开始时记下的交叠或挪动超过1秒的相邻文件（见sources.file_merge_auto.decide_file_merge）。|
|`edits`|FrameEditSet &#124; None|否|None|位置或关键字。按信号改写（CAN-TOOLS-03/C1）；None表示不改写。|
|`clock`|[TaskClock](chronaxis.report.common.md#api-TaskClock) &#124; None|否|None|位置或关键字。从转换开始时计时的report.common.TaskClock；None表示不写HTML报告。|

### 返回说明

ConvertResult。

### 异常说明

ValueError为某一段一帧都没有，或来源内容不在直接导出支持的范围内；OSError为读写失败；取消回调抛出的异常原样传出。任何异常传出前本次的暂存与已移入的文件都已删除。

返回类型：[ConvertResult](chronaxis.can_convert.md#api-ConvertResult)。

源码：[`src/chronaxis/can_convert.py:609`](../../../src/chronaxis/can_convert.py#L609)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-filter_words"></a>
## `filter_words`

把筛选条件写成一句英文短语（转换记录与命令行摘要用）。

```python
filter_words(record: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`record`|dict|是|无|位置或关键字。FrameFilter.to_record()的结果（ids、exclude_ids、channels，只含写了的项）。|

### 返回说明

例如'IDs 0x1AC, 0x100-0x1FF; channels 1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert.py:769`](../../../src/chronaxis/can_convert.py#L769)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-piece_words"></a>
## `piece_words`

把切法写成一句英文（转换记录与命令行摘要用，CAN-TOOLS-02）。

```python
piece_words(document: dict) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|

### 返回说明

例如'every 600 s'、'every 1,000,000 frames'；没切时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_convert.py:779`](../../../src/chronaxis/can_convert.py#L779)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-option_lines"></a>
## `option_lines`

把逐文件的通道改号或时间挪动写成每个文件一行（转换记录与命令行摘要用，CHANNEL-MERGE-01）。

```python
option_lines(document: dict, key: str) -> 'list | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|
|`key`|str|是|无|位置或关键字。'channel_map'或'time_shift'。|

### 返回说明

例如['B.blf: all frames -> channel 2']、['B.blf: -0.350000 s']；没写这一项时为None。

### 异常说明

无。

返回类型：list &#124; None。

源码：[`src/chronaxis/can_convert.py:792`](../../../src/chronaxis/can_convert.py#L792)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-record_text"></a>
## `record_text`

把转换记录的内容排成给人看的文本（CAN-TOOLS-01/D1）。

```python
record_text(document: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容（字段见ConvertResult.details）。|

### 返回说明

多行文本，以换行结尾。

### 异常说明

无。写法: 每行一项，标签为直白的英文、按段对齐；时间写成文件里写的日期时间（没有日期的写秒数并注明），计数千位分隔；依次为生成时间与设备、输入与源文件、输出目录与格式、衔接方式与说明、筛选条件、截取的时间段、各输出文件。

返回类型：str。

源码：[`src/chronaxis/can_convert.py:809`](../../../src/chronaxis/can_convert.py#L809)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-edit_rows"></a>
## `edit_rows`

一条改写的计数写成几行（转换记录用；摘要用edit_words）。

```python
edit_rows(frames: dict, dated: bool) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果；dated (bool): 写出时刻有没有日期。|
|`dated`|bool|是|无|位置或关键字。dated (bool): 写出时刻有没有日期。|

### 返回说明

[(标签, 文字), ...]；为0的跳过项不写。按取值表、波形改写时另有饱和的帧数（为0不写）、最大取整误差、写入值的范围，取值表还有没用上的点。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_convert.py:882`](../../../src/chronaxis/can_convert.py#L882)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_text"></a>
## `_table_text`

取出按取值表改写的一项说明文字（最大取整误差或写入值的范围）。

```python
_table_text(frames: dict, key: str) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果；key (str): 'max_rounding'或'written'。|
|`key`|str|是|无|位置或关键字。key (str): 'max_rounding'或'written'。|

### 返回说明

例如'0.05 V (0.5 code)'、'350 V to 420 V'；定值改写或没有这一项时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_convert.py:902`](../../../src/chronaxis/can_convert.py#L902)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_unused_text"></a>
## `_unused_text`

取值表里有几个点没用上（值变化比报文快，或那段时间没有这个报文）。

```python
_unused_text(frames: dict) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果。|

### 返回说明

英文；定值改写或都用上了时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_convert.py:911`](../../../src/chronaxis/can_convert.py#L911)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-edit_details"></a>
## `edit_details`

按取值表改写时，命令行摘要在计数下面另写的几行：写入值的范围与最大取整误差、没用上的点（CAN-TOOLS-04/A1）。

```python
edit_details(frames: dict) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果。|

### 返回说明

文字列表，例如['values written 350 V to 420 V, max rounding error 0.05 V (0.5 code)']；定值改写为空列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_convert.py:923`](../../../src/chronaxis/can_convert.py#L923)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_no_values_text"></a>
## `_no_values_text`

取值文件的一列一个值也没有（只有时刻的模板，或空列）时的提醒。

```python
_no_values_text(frames: dict) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果。|

### 返回说明

英文；定值改写或这一列有值时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/can_convert.py:935`](../../../src/chronaxis/can_convert.py#L935)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-edit_tables"></a>
## `edit_tables`

改写用了哪些取值文件（转换记录与--json用，CAN-TOOLS-04/A4）。

```python
edit_tables(requests: tuple) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|tuple|是|无|位置或关键字。EditRequest元组，按列出的先后。|

### 返回说明

每条写table的配置一个dict：where、files（[{'name', 'rows'}, ...]，rows为取用的列里最多有几行）、columns（取用几列）、edits（[第一条, 最后一条]改写的编号，从1起）；没用取值文件时为空列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_convert.py:943`](../../../src/chronaxis/can_convert.py#L943)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-tables_of"></a>
## `tables_of`

由运行清单里各条改写的记录整理出用了哪些取值文件，写法同edit_tables（CAN-TOOLS-04/D1）。

```python
tables_of(records: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`records`|list|是|无|位置或关键字。运行清单的frame_edits，值取自取值文件的各项有table。|

### 返回说明

见edit_tables。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/can_convert.py:963`](../../../src/chronaxis/can_convert.py#L963)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-table_lines"></a>
## `table_lines`

把用到的取值文件写成每条配置一行（转换记录与命令行摘要用）。

```python
table_lines(document: dict) -> 'list | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`document`|dict|是|无|位置或关键字。转换记录的内容。|

### 返回说明

例如['vehicle_edit.csv (7 rows): 14 columns used as edits 1 to 14']；没用取值文件时为None。

### 异常说明

无。

返回类型：list &#124; None。

源码：[`src/chronaxis/can_convert.py:982`](../../../src/chronaxis/can_convert.py#L982)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-edit_words"></a>
## `edit_words`

一条改写的计数写成一句（命令行摘要用）。

```python
edit_words(frames: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frames`|dict|是|无|位置或关键字。EditStats.record()的结果。|

### 返回说明

例如'5 frames hit, 3 changed, 1 already had the value, 1 too short'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert.py:998`](../../../src/chronaxis/can_convert.py#L998)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_filtered_message"></a>
## `_filtered_message`

组织“筛选后一帧都没有”的报错。

```python
_filtered_message(segments: list, frame_filter: 'FrameFilter', seen: 'FilterSeen') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`segments`|list|是|无|位置或关键字。一帧都没有的Segment；frame_filter (FrameFilter): 筛选条件；seen (FilterSeen): 读到的ID与通道。|
|`frame_filter`|FrameFilter|是|无|位置或关键字。frame_filter (FrameFilter): 筛选条件|
|`seen`|[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen)|是|无|位置或关键字。seen (FilterSeen): 读到的ID与通道。|

### 返回说明

文字，例如“按筛选条件（ID 0x7FF；通道 3）整个输入一帧都没有。文件里的报文ID：0x100、0x1E5（共2个）；通道：1、2”。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/can_convert.py:1015`](../../../src/chronaxis/can_convert.py#L1015)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_own_directory"></a>
## `_own_directory`

在结果目录里建本次独占的暂存文件夹。

```python
_own_directory(output: Path, suffix: str) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`output`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录；suffix (str): 本次时间后缀。|
|`suffix`|str|是|无|位置或关键字。suffix (str): 本次时间后缀。|

### 返回说明

新建的文件夹路径。

### 异常说明

OSError为建不了文件夹。做法: 同名已存在（同一微秒的另一次转换）时加序号再试，不复用别人的文件夹。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/can_convert.py:1033`](../../../src/chronaxis/can_convert.py#L1033)（行号对应 Chronaxis 0.7.0 源码）。
