# chronaxis.convert_can_files

使用`from chronaxis import convert_can_files`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.can_convert.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`convert_can_files`](#api-convert_can_files)

<a id="api-convert_can_files"></a>
## `convert_can_files`

把报文文件转换成ASC、BLF或报文CSV，可截取时间段、按报文ID或通道只写出一部分；不分析、不需要DBC。

```python
convert_can_files(inputs: 'str | Path | list[str | Path]', output: 'str | Path', *, name: 'str | None'=None, format: 'str | None'=None, merge: bool=False, file_merge: 'str | None'=None, ranges: 'list[str | dict] | None'=None, ids: 'list[str | int] | None'=None, exclude_ids: 'list[str | int] | None'=None, channels: 'list[int | str] | None'=None, channel_map: 'dict | list[str] | None'=None, time_shift: 'dict | list[str] | None'=None, process_count: 'int | None'=None, check_cancel: 'Callable[[], None] | None'=None) -> ConvertResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`inputs`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; list[str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)]|是|无|位置或关键字。输入文件、目录或通配符（可混写ASC与BLF，只给一个文件也可以）； 或一个转换配置文件路径（.yaml/.yml/.json），用配置文件时name、format、merge、file_merge、ranges、ids、exclude_ids、channels、 channel_map、time_shift都写在配置里，这里不能再给。|
|`output`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。结果目录，不存在时新建；报文文件直接写在里面，不覆盖已有文件。|
|`name`|str &#124; None|否|None|仅关键字。输出文件名（必填，不含扩展名，程序按格式加上）。多个源文件分开写出时必须含{source}（换成各源文件名）， 截多段时必须含{range}（换成段名）。|
|`format`|str &#124; None|否|None|仅关键字。'asc'、'blf'或'csv'；省略时输入全是ASC就写ASC、全是BLF就写BLF，混合时必须给。|
|`merge`|bool|否|False|仅关键字。False（默认）每个在范围内有报文的源文件写一个文件；True合成一个文件。|
|`file_merge`|str &#124; None|否|None|仅关键字。多个源文件在时间上怎么接（VOLUME-JOIN-01）：'merge_by_time'所有报文按时间先后排（省略时用它）； 'strict_validation'按给出的先后一个接一个读，时间不改，后一个文件开头比前一个结尾早就报错； 'move_to_follow'后一个文件整体平移，第一帧排在前一个文件最后一帧之后1微秒。|
|`ranges`|list[str &#124; dict] &#124; None|否|None|仅关键字。截取的时间段。每项是与命令行--range相同写法的文字“[段名=]起点~终点”， 或含name、start、end的字典；起点包含、终点不含，一端不限时省略或留空。时间写法跟文件里记录时间的方式一致： 文件有日期写日期时间（如2026-07-03 04:02:30.5），只有时刻写时刻，数字时间戳写时间戳；ASC与BLF另可写 报文自带的秒数“文件名@秒数”（只有一个输入文件时可省文件名）。没写am/pm按24小时制，写了按12小时制； 比较的是文件里记录的日期时间。|
|`ids`|list[str &#124; int] &#124; None|否|None|仅关键字。只写出这些报文ID；每项是一个ID（'0x1E5'十六进制、'485'或485十进制）或一个范围 '0x100-0x1FF'（两端都含）。标准帧与扩展帧数值相同时都算。错误帧没有ID，写了ids时不写出。省略表示不按ID选。|
|`exclude_ids`|list[str &#124; int] &#124; None|否|None|仅关键字。不写出这些报文ID，写法同ids；与ids同时给时先选后去。错误帧不受它影响。|
|`channels`|list[int &#124; str] &#124; None|否|None|仅关键字。只写出这些通道（从1起，按改号以后的通道）；省略表示不按通道选。|
|`channel_map`|dict &#124; list[str] &#124; None|否|None|仅关键字。给某个文件的报文改通道号（CHANNEL-MERGE-01）：{'B.blf': 2}把B.blf的报文全部改记为通道2 （文件里只能有一个通道）；{'B.blf': {1: 3, 2: 4}}逐个通道改，没写的通道不变。新通道号为1至255。文件写文件名， 同名时写路径，可带*、?通配符。也接受命令行写法的文字列表['B.blf=2', 'B.blf:1=3']。省略表示不改号。|
|`time_shift`|dict &#124; list[str] &#124; None|否|None|仅关键字。把某个文件的报文时间整体挪动（CHANNEL-MERGE-01）：{'B.blf': '-0.35s'}，单位s、ms、us或ns； 分析时间与写出时间一起挪，做法与move_to_follow的平移相同。也接受['B.blf=-0.35s']。省略表示不挪动。|
|`process_count`|int &#124; None|否|None|仅关键字。读ASC时最多用几个进程；省略沿用配置（没有配置时为1）。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，读写中途调用，抛出异常即中止（已写的暂存全部删除）。|

### 返回说明

ConvertResult（写出的文件、转换记录路径、实际文件衔接方式与说明）。

### 异常说明

PlanValidationError为参数或配置不对（名字、时间写法、范围、格式、ID或通道写法、文件不存在、结果目录已有同名文件等，写出前报出）；ValueError为某一段一帧都没有（列出文件记录的起止时刻）、筛选后一帧都没有（列出文件里实际有的ID与通道），或来源内容不在直接导出支持的范围内；OSError为读写失败。任何异常传出前，本次的暂存与已移入的文件都已删除。

返回类型：[ConvertResult](ConvertResult.md#api-ConvertResult)。

源码：[`src/chronaxis/can_convert.py:102`](../../../src/chronaxis/can_convert.py#L102)（行号对应 Chronaxis 0.5.0 源码）。
