# `chronaxis.results.readable`

将结果流关联成可直接阅读的CSV，不重新读取或计算输入。

事件、窗口及计算的既有排序不同，先用临时SQLite索引关联，再逐行发布。
索引只有本次结果，固定缓存、禁止mmap、写前预付页面；关闭后删除，不发布
原表副本。CSV、JSONL旧路径不调用本模块。所有权保存在AnalysisResult供失败恢复。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ResultFormatError](chronaxis.results.errors.md#api-ResultFormatError)

## 对象导航

|对象|用途|
|---|---|
|[`_json`](#api-_json)|编码临时索引值。|
|[`ReadableWriter`](#api-ReadableWriter)|拥有单次发布的关联索引及有限列定义；close可重试，不拥有输入或正式结果。|
|[`ReadableWriter.__init__`](#api-ReadableWriter-__init__)|仅安装可恢复字段，资源在prepare取得。|
|[`ReadableWriter._execute`](#api-ReadableWriter-_execute)|写前预留SQLite页面，上限由数据库本身强制执行。|
|[`ReadableWriter._reader`](#api-ReadableWriter-_reader)|拥有一次结果流或索引游标，关闭失败留给writer重试。|
|[`ReadableWriter._output`](#api-ReadableWriter-_output)|持有唯一输出句柄，写入与关闭同时失败时保留原写入错误。|
|[`ReadableWriter._rows`](#api-ReadableWriter-_rows)|按原游标逐条读已计算结果，保持严格解析和真实关闭。|
|[`ReadableWriter.prepare`](#api-ReadableWriter-prepare)|建立必要关联和列定义，不读取原始日志。|
|[`ReadableWriter._number`](#api-ReadableWriter-_number)|将完整父ID映射为本次表编号，缺失关系直接报错。|
|[`ReadableWriter._metric_columns`](#api-ReadableWriter-_metric_columns)|创建已付预算的有限指标列。|
|[`ReadableWriter._statistics_start`](#api-ReadableWriter-_statistics_start)|返回本事件指标实际统计的起点。|
|[`ReadableWriter._metric_values`](#api-ReadableWriter-_metric_values)|按同一完整身份取指标，未产生的指标不伪装为完整或零。|
|[`ReadableWriter._jump_values`](#api-ReadableWriter-_jump_values)|给出事件表追加列的取值。|
|[`ReadableWriter._base`](#api-ReadableWriter-_base)|形成业务列，保留事件/窗口/配对不同含义。|
|[`ReadableWriter._write`](#api-ReadableWriter-_write)|借用行流写最终CSV，并随写计算显式请求的摘要。|
|[`ReadableWriter._write_owned_rows`](#api-ReadableWriter-_write_owned_rows)|写入本对象刚创建的行流，成功、失败或取消后结束该流。|
|[`ReadableWriter.write`](#api-ReadableWriter-write)|发布全部关联主表；明细由后续专门分支逐条处理。只为报告整理时照样逐行走一遍，但不写任何文件。|
|[`ReadableWriter._report_events`](#api-ReadableWriter-_report_events)|按事件表的编号次序逐个给出(编号, 事件字段)；每次调用从头读一遍索引，不把事件留在内存里。|
|[`ReadableWriter._write_event_report`](#api-ReadableWriter-_write_event_report)|写出事件报告文本（EVENT-REPORT-01），内容全部取自本次已算好的事件与随结果保存的事实，不读输入日志。|
|[`ReadableWriter._write_event_report._Text`](#api-ReadableWriter-_write_event_report-_Text)|把文字编码后写进二进制句柄并累计字节数。|
|[`ReadableWriter._write_event_report._Text.write`](#api-ReadableWriter-_write_event_report-_Text-write)|写一段文字。|
|[`ReadableWriter._detail_rows`](#api-ReadableWriter-_detail_rows)|直接输出请求的明细，保留未知、值类型及必要定位。|
|[`ReadableWriter._main_rows`](#api-ReadableWriter-_main_rows)|按索引顺序产生一行，查询不在RAM排序全表。|
|[`ReadableWriter.presentation`](#api-ReadableWriter-presentation)|仅返回共同身份和必要使用说明，不增加ID映射副本。|
|[`ReadableWriter.close`](#api-ReadableWriter-close)|关闭并删除本次索引，失败保留真实owner供重试。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from contextlib import contextmanager
from itertools import chain
from math import ceil
from .budget import _reserve_owned_ram, _release_owned_ram, _close_file_handle
from .errors import ResultFormatError
from .summary import summary_fields
from .readable_format import STATES, REASONS, seconds, explanation, quality_text
```

</details>

<a id="api-_json"></a>
## `_json`

编码临时索引值。

```python
_json(value)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|dict|是|无|位置或关键字。已校验的平坦字段，用于有限JSON编码。|

### 返回说明

JSON文本。

### 异常说明

非有限值拒绝。

源码：[`src/chronaxis/results/readable.py:31`](../../../src/chronaxis/results/readable.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter"></a>
## `ReadableWriter`

拥有单次发布的关联索引及有限列定义；close可重试，不拥有输入或正式结果。

```python
ReadableWriter(owner, directory, iterator_factory, report: 'RunReport | None'=None, publish: bool=True)
```


源码：[`src/chronaxis/results/readable.py:36`](../../../src/chronaxis/results/readable.py#L36)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-__init__"></a>
### `ReadableWriter.__init__`

仅安装可恢复字段，资源在prepare取得。

```python
ReadableWriter.__init__(owner, directory, iterator_factory, report: 'RunReport | None'=None, publish: bool=True)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|AnalysisResult|是|无|位置或关键字。本次已封口结果；提供预算、请求的表和真实关闭责任。|
|`directory`|Path|是|无|位置或关键字。本次发布临时目录，不是输入或最终已有目录。|
|`iterator_factory`|Callable|是|无|位置或关键字。构造已校验结果行游标的内部工厂，游标必须关闭。|
|`report`|RunReport &#124; None|否|None|位置或关键字。要写HTML报告时的收集对象，整理结果的同一遍里把每个事件与不完整的计算交给它；不写报告时为None；|
|`publish`|bool|否|True|位置或关键字。是否写出可读结果表；选了平坦表、只为报告整理一遍时为False，这时一个文件也不写。|

#### 返回说明

未准备的writer。

#### 异常说明

无文件副作用。

源码：[`src/chronaxis/results/readable.py:39`](../../../src/chronaxis/results/readable.py#L39)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_execute"></a>
### `ReadableWriter._execute`

写前预留SQLite页面，上限由数据库本身强制执行。

```python
ReadableWriter._execute(sql, values=(), size=0)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sql`|str|是|无|位置或关键字。内部固定SQL语句，不拼接用户业务值。|
|`values`|tuple|否|()|位置或关键字。绑定到SQL占位符的标量参数。|
|`size`|int|否|0|位置或关键字。当前索引JSON的字符数，用于写前估算磁盘页上限。|

#### 返回说明

cursor。

#### 异常说明

配额、SQL、IO或取消传播。预留包含B树分裂余量，不按总行数预占RAM。

源码：[`src/chronaxis/results/readable.py:71`](../../../src/chronaxis/results/readable.py#L71)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_reader"></a>
### `ReadableWriter._reader`

拥有一次结果流或索引游标，关闭失败留给writer重试。

```python
ReadableWriter._reader(table, *, indexed=False)
```

装饰器：`contextmanager`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。当前启用的结果表名称，按名称取得原结果流或 SQLite 索引。|
|`indexed`|bool|否|False|仅关键字。False 读取原结果流；True 读取本 writer 自有 SQLite 索引。离开上下文时关闭实际读者，失败留待重试。|

#### 返回说明

上下文中的可迭代读者。

#### 异常说明

读错优先，关闭错附记；恢复owner保留。

源码：[`src/chronaxis/results/readable.py:87`](../../../src/chronaxis/results/readable.py#L87)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_output"></a>
### `ReadableWriter._output`

持有唯一输出句柄，写入与关闭同时失败时保留原写入错误。

```python
ReadableWriter._output(path)
```

装饰器：`contextmanager`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|Path|是|无|位置或关键字。本次新的 CSV 文件路径，使用 xb 独占创建；写入与关闭同时失败时保留原写入异常。|

#### 返回说明

独占创建的二进制句柄。

#### 异常说明

原写入错误优先；未关闭句柄归writer，关闭可以重试。

源码：[`src/chronaxis/results/readable.py:124`](../../../src/chronaxis/results/readable.py#L124)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_rows"></a>
### `ReadableWriter._rows`

按原游标逐条读已计算结果，保持严格解析和真实关闭。

```python
ReadableWriter._rows(table)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次已启用的结果表名称。|

#### 返回说明

平坦字段生成器。

#### 异常说明

读取/校验/关闭错误传播。

源码：[`src/chronaxis/results/readable.py:155`](../../../src/chronaxis/results/readable.py#L155)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-prepare"></a>
### `ReadableWriter.prepare`

建立必要关联和列定义，不读取原始日志。

```python
ReadableWriter.prepare()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

重复身份、重复指标、配额/IO传播。

源码：[`src/chronaxis/results/readable.py:183`](../../../src/chronaxis/results/readable.py#L183)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_number"></a>
### `ReadableWriter._number`

将完整父ID映射为本次表编号，缺失关系直接报错。

```python
ReadableWriter._number(kind, row, identifier)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|str|是|无|位置或关键字。父对象表：events或segments。|
|`row`|dict|是|无|位置或关键字。已校验的单条平坦结果，包含完整关联身份。|
|`identifier`|str &#124; None|是|无|位置或关键字。完整父ID；None表示该关系没有响应或不适用。|

#### 返回说明

编号或空字符串。

#### 异常说明

ResultFormatError为悬空父关联。

源码：[`src/chronaxis/results/readable.py:250`](../../../src/chronaxis/results/readable.py#L250)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_metric_columns"></a>
### `ReadableWriter._metric_columns`

创建已付预算的有限指标列。

```python
ReadableWriter._metric_columns(scope)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scope`|str|是|无|位置或关键字。指标范围：session、event或segment。|

#### 返回说明

列名列表。

#### 异常说明

无。

源码：[`src/chronaxis/results/readable.py:266`](../../../src/chronaxis/results/readable.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_statistics_start"></a>
### `ReadableWriter._statistics_start`

返回本事件指标实际统计的起点。

```python
ReadableWriter._statistics_start(row: dict) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。row为事件行。|

#### 返回说明

纳秒整数。

#### 异常说明

无。

起点由规则的selection_origin决定，结束时间与事件相同；规则不在清单登记内时与事件开始一致。

返回类型：int。

源码：[`src/chronaxis/results/readable.py:274`](../../../src/chronaxis/results/readable.py#L274)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_metric_values"></a>
### `ReadableWriter._metric_values`

按同一完整身份取指标，未产生的指标不伪装为完整或零。

```python
ReadableWriter._metric_values(scope, row, parent)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scope`|str|是|无|位置或关键字。指标范围：session、event或segment。|
|`row`|dict|是|无|位置或关键字。已校验的单条平坦结果，包含完整关联身份。|
|`parent`|str &#124; None|是|无|位置或关键字。该范围完整父ID；会话使用空值。|

#### 返回说明

有限单行列表。

#### 异常说明

关联/JSON错误传播。

源码：[`src/chronaxis/results/readable.py:281`](../../../src/chronaxis/results/readable.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_jump_values"></a>
### `ReadableWriter._jump_values`

给出事件表追加列的取值。

```python
ReadableWriter._jump_values(row: dict) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。row为事件的平坦字段。|

#### 返回说明

先是与jump_columns等长的取值：跳转时刻＝开始时刻加上规则的前保持时长；最后一次更新＝跳转时刻减去检测器量出的有效期。不是跳转规则的行，或该项不适用时为空文本。请求了事件报告时再接三项：持续时间、开始时刻所在的文件、文件内时间。

#### 异常说明

无。只用事件已有的开始时刻和规则参数计算，不读取输入。

返回类型：list。

源码：[`src/chronaxis/results/readable.py:298`](../../../src/chronaxis/results/readable.py#L298)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_base"></a>
### `ReadableWriter._base`

形成业务列，保留事件/窗口/配对不同含义。

```python
ReadableWriter._base(table, row, number)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次已启用的结果表名称。|
|`row`|dict|是|无|位置或关键字。已校验的单条平坦结果，包含完整关联身份。|
|`number`|int|是|无|位置或关键字。本次可读表内从1开始的稳定编号。|

#### 返回说明

单行列表。

#### 异常说明

悬空关联传播。

源码：[`src/chronaxis/results/readable.py:319`](../../../src/chronaxis/results/readable.py#L319)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_write"></a>
### `ReadableWriter._write`

借用行流写最终CSV，并随写计算显式请求的摘要。

```python
ReadableWriter._write(table, columns, rows, also: 'Callable | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次已启用的结果表名称。|
|`columns`|list[str]|是|无|位置或关键字。本次CSV的有限表头列名。|
|`rows`|Iterable[list]|是|无|位置或关键字。调用方借入的逐行 CSV 单元格流，不收集整表；本方法不关闭它，创建该流的调用方负责结束和关闭。|
|`also`|Callable &#124; None|否|None|位置或关键字。每写完一行，把这一行的各格再交给它（HTML报告的结果表）；None时不交。|

#### 返回说明

路径。

#### 异常说明

编码、IO或取消原样传播；仅清理本层编码缓冲。

源码：[`src/chronaxis/results/readable.py:345`](../../../src/chronaxis/results/readable.py#L345)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_write_owned_rows"></a>
### `ReadableWriter._write_owned_rows`

写入本对象刚创建的行流，成功、失败或取消后结束该流。

```python
ReadableWriter._write_owned_rows(table, columns, *, detail=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次要写的已启用结果表名称。|
|`columns`|Sequence[str]|是|无|位置或关键字。本次 CSV 的有限表头，顺序与行中的单元格一致。|
|`detail`|bool|否|False|仅关键字。False 使用关联后的主表行，True 使用明细行；本方法关闭自己新建的行流。|

#### 返回说明

已写路径的tuple；只为报告整理时一个文件也不写，为空。

#### 异常说明

原写入异常优先；关闭失败由原游标/父结果继续承担。

源码：[`src/chronaxis/results/readable.py:403`](../../../src/chronaxis/results/readable.py#L403)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-write"></a>
### `ReadableWriter.write`

发布全部关联主表；明细由后续专门分支逐条处理。只为报告整理时照样逐行走一遍，但不写任何文件。

```python
ReadableWriter.write(quality_handle=None, coverage=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`quality_handle`|TextIO &#124; None|否|None|位置或关键字。仅显式详细诊断时提供的质量记录流，默认None不生成。|
|`coverage`|dict &#124; None|否|None|位置或关键字。显式诊断使用的有限状态计数；默认None。|

#### 返回说明

路径tuple。

#### 异常说明

关联/预算/IO错误传播。

源码：[`src/chronaxis/results/readable.py:433`](../../../src/chronaxis/results/readable.py#L433)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_report_events"></a>
### `ReadableWriter._report_events`

按事件表的编号次序逐个给出(编号, 事件字段)；每次调用从头读一遍索引，不把事件留在内存里。

```python
ReadableWriter._report_events()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器；本次没有任何事件时不产生内容。

#### 异常说明

索引读取或JSON错误原样传出。

源码：[`src/chronaxis/results/readable.py:488`](../../../src/chronaxis/results/readable.py#L488)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_write_event_report"></a>
### `ReadableWriter._write_event_report`

写出事件报告文本（EVENT-REPORT-01），内容全部取自本次已算好的事件与随结果保存的事实，不读输入日志。

```python
ReadableWriter._write_event_report()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

报告路径。

#### 异常说明

编码、IO或取消原样传播。文件按UTF-8带BOM写，与CSV相同；文件信息登记到infos，随清单发布；请求了完整性摘要时随写计算。

源码：[`src/chronaxis/results/readable.py:503`](../../../src/chronaxis/results/readable.py#L503)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_write_event_report-_Text"></a>
### `ReadableWriter._write_event_report._Text`

把文字编码后写进二进制句柄并累计字节数。

```python
class ReadableWriter._write_event_report._Text
```


源码：[`src/chronaxis/results/readable.py:517`](../../../src/chronaxis/results/readable.py#L517)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_write_event_report-_Text-write"></a>
### `ReadableWriter._write_event_report._Text.write`

写一段文字。

```python
ReadableWriter._write_event_report._Text.write(text: str) -> int
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。text为要写的文字。|

#### 返回说明

字符数。

#### 异常说明

没写全时OSError。

返回类型：int。

源码：[`src/chronaxis/results/readable.py:521`](../../../src/chronaxis/results/readable.py#L521)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_detail_rows"></a>
### `ReadableWriter._detail_rows`

直接输出请求的明细，保留未知、值类型及必要定位。

```python
ReadableWriter._detail_rows(table)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次已启用的结果表名称。|

#### 返回说明

有界CSV行。

#### 异常说明

缺失父对象或原读取错误。

源码：[`src/chronaxis/results/readable.py:540`](../../../src/chronaxis/results/readable.py#L540)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-_main_rows"></a>
### `ReadableWriter._main_rows`

按索引顺序产生一行，查询不在RAM排序全表。

```python
ReadableWriter._main_rows(table)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次已启用的结果表名称。|

#### 返回说明

CSV行生成器。

#### 异常说明

JSON/关联错误。

源码：[`src/chronaxis/results/readable.py:591`](../../../src/chronaxis/results/readable.py#L591)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-presentation"></a>
### `ReadableWriter.presentation`

仅返回共同身份和必要使用说明，不增加ID映射副本。

```python
ReadableWriter.presentation()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

清单字典。

#### 异常说明

无。

源码：[`src/chronaxis/results/readable.py:610`](../../../src/chronaxis/results/readable.py#L610)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ReadableWriter-close"></a>
### `ReadableWriter.close`

关闭并删除本次索引，失败保留真实owner供重试。

```python
ReadableWriter.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

IO/释放错误传播，不删除输入或其他文件。

源码：[`src/chronaxis/results/readable.py:620`](../../../src/chronaxis/results/readable.py#L620)（行号对应 Chronaxis 0.7.0 源码）。
