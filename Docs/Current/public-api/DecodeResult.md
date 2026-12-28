# chronaxis.DecodeResult

使用`from chronaxis import DecodeResult`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.can_decode.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`DecodeResult`](#api-DecodeResult)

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
