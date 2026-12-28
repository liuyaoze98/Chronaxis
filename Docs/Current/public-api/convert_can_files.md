# chronaxis.convert_can_files

使用`from chronaxis import convert_can_files`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.can_convert.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`convert_can_files`](#api-convert_can_files)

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

返回类型：[ConvertResult](ConvertResult.md#api-ConvertResult)。

源码：[`src/chronaxis/can_convert.py:118`](../../../src/chronaxis/can_convert.py#L118)（行号对应 Chronaxis 0.7.0 源码）。
