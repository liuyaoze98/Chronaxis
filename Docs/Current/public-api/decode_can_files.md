# chronaxis.decode_can_files

使用`from chronaxis import decode_can_files`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.can_decode.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`decode_can_files`](#api-decode_can_files)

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

返回类型：[DecodeResult](DecodeResult.md#api-DecodeResult)。

源码：[`src/chronaxis/can_decode.py:113`](../../../src/chronaxis/can_decode.py#L113)（行号对应 Chronaxis 0.7.0 源码）。
