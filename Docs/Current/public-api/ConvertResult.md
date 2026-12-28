# chronaxis.ConvertResult

使用`from chronaxis import ConvertResult`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.can_convert.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`ConvertResult`](#api-ConvertResult)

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
