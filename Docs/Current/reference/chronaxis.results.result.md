# `chronaxis.results.result`

管理一次已完成的分析结果。游标逐行读取平坦摘要，write向新目录发布；close关闭读取资源，默认清理本次程序为本次运行创建的临时数据，原输入与已发布结果保留。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisError](chronaxis.results.errors.md#api-AnalysisError)、[ArtifactExportStore](chronaxis.results.artifact_exports.md#api-ArtifactExportStore)、[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[ContributionsUnavailableError](chronaxis.results.errors.md#api-ContributionsUnavailableError)、[OutputManifest](chronaxis.results.manifest.md#api-OutputManifest)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ResultFormatError](chronaxis.results.errors.md#api-ResultFormatError)、[ResultSpool](chronaxis.results.spool.md#api-ResultSpool)、[RunMetadata](chronaxis.results.manifest.md#api-RunMetadata)、[RunReport](chronaxis.report.run_page.md#api-RunReport)、[SummaryAggregationRow](chronaxis.results.aggregation_row.md#api-SummaryAggregationRow)、[SummaryCalculationRow](chronaxis.results.summary.md#api-SummaryCalculationRow)、[SummaryContributionRow](chronaxis.results.summary.md#api-SummaryContributionRow)、[SummaryEventRow](chronaxis.results.summary.md#api-SummaryEventRow)、[SummaryInputRow](chronaxis.results.summary.md#api-SummaryInputRow)、[SummarySegmentRow](chronaxis.results.summary.md#api-SummarySegmentRow)、[SummarySelectionRow](chronaxis.results.summary.md#api-SummarySelectionRow)、[SummarySequenceRow](chronaxis.results.summary.md#api-SummarySequenceRow)

## 对象导航

|对象|用途|
|---|---|
|[`_json`](#api-_json)|生成标准紧凑JSON文本，拒绝非有限普通数字。|
|[`_row_fields`](#api-_row_fields)|将当前平坦摘要转换为CSV列；不添加旧row_json或嵌套包装。|
|[`_DigestOutput`](#api-_DigestOutput)|借用本次已打开的输出流，同一次写入计算请求的摘要，不拥有关闭责任。|
|[`_DigestOutput.__init__`](#api-_DigestOutput-__init__)|建立固定状态。|
|[`_DigestOutput.write`](#api-_DigestOutput-write)|完整写出有限payload后更新摘要，不关闭借用流。|
|[`_DigestOutput.info`](#api-_DigestOutput-info)|返回已关闭文件的有限事实。|
|[`_RowIterator`](#api-_RowIterator)|独立文件位置的有限行迭代器，实际读槽与文件关闭完成后才closed。|
|[`_RowIterator.__init__`](#api-_RowIterator-__init__)|先预留解码槽位，再打开只读暂存并登记活跃资源。|
|[`_RowIterator.__iter__`](#api-_RowIterator-__iter__)|保持当前读取位置，不重读输入。|
|[`_RowIterator.__next__`](#api-_RowIterator-__next__)|读取一条有限行，EOF或异常关闭资源。|
|[`_RowIterator.close`](#api-_RowIterator-close)|抵销槽位、取消登记并关闭句柄；重复调用安全。|
|[`AnalysisResult`](#api-AnalysisResult)|一次成功分析的结果对象。通常由AnalysisRunner.run返回；通过iter_*逐行读取，通过write发布，通过close或with释放资源。内部构造参数用于接管暂存，不建议业务调用者手工构造。|
|[`AnalysisResult.__init__`](#api-AnalysisResult-__init__)|接管已经结束写入的结果暂存，并记录analysis_complete，表示计算完成、结果可供读取。正式输出目录仍由write生成。|
|[`AnalysisResult._require_open`](#api-AnalysisResult-_require_open)|拒绝关闭后迭代/发布，不自动重新打开已关闭对象。|
|[`AnalysisResult._manifest`](#api-AnalysisResult-_manifest)|构造有界清单副本，分开分析状态与发布状态。|
|[`AnalysisResult.run_manifest`](#api-AnalysisResult-run_manifest)|返回当前状态快照，发布失败诊断路径另见manifest_path。|
|[`AnalysisResult._write_state`](#api-AnalysisResult-_write_state)|追加状态清单到暂存，每份保留且计入累计配额。|
|[`AnalysisResult.iter_events`](#api-AnalysisResult-iter_events)|创建独立事件流，不装入全量列表。|
|[`AnalysisResult.iter_sequences`](#api-AnalysisResult-iter_sequences)|逐行读取请求配对结果；未配置配对时返回可关闭空游标。|
|[`AnalysisResult.iter_segments`](#api-AnalysisResult-iter_segments)|创建独立片段流，保留全部父事件关联。|
|[`AnalysisResult.iter_calculations`](#api-AnalysisResult-iter_calculations)|逐行读取计算摘要。检查scope区分会话、事件或片段，同时读取value、unit、status、reason及quality；select样本通过iter_selections读取。|
|[`AnalysisResult.iter_contributions`](#api-AnalysisResult-iter_contributions)|逐行回查真实贡献与skip，原序号和新求值序号分别保留。|
|[`AnalysisResult.iter_aggregations`](#api-AnalysisResult-iter_aggregations)|在结果打开期间，逐组读取本次请求的统计值、群组身份及候选参与和排除计数。|
|[`AnalysisResult.iter_selections`](#api-AnalysisResult-iter_selections)|读取明确请求的真实样本选择行。|
|[`AnalysisResult.iter_input_trace`](#api-AnalysisResult-iter_input_trace)|读取显式请求的所需输入追溯。|
|[`AnalysisResult.contributions_available`](#api-AnalysisResult-contributions_available)|说明本结果是否允许查询逐消息贡献，不将未生成和零行混为一谈。|
|[`AnalysisResult._write_table`](#api-AnalysisResult-_write_table)|逐行生成单表和质量记录，异常或EOF关闭读取句柄。|
|[`AnalysisResult._file_info`](#api-AnalysisResult-_file_info)|以固定读取块计算新输出哈希，不保留全文件内容。|
|[`AnalysisResult._write_report`](#api-AnalysisResult-_write_report)|各文件的最终名字已经定下、运行清单还没有写时，把HTML报告写进临时文件夹。|
|[`AnalysisResult._install_directory`](#api-AnalysisResult-_install_directory)|同文件系统不覆盖安装；Windows短暂共享冲突保留原有限等待。|
|[`AnalysisResult.write`](#api-AnalysisResult-write)|把暂存结果写入可复用目录，本次表和清单使用统一时间后缀。关闭文件后发布，完成清单最后出现；已有文件不覆盖。|
|[`AnalysisResult.close`](#api-AnalysisResult-close)|关闭游标并释放资源；默认清理本次程序为本次运行创建的临时数据，retain_work为true时保留现场。原始输入及正式输出保留。|
|[`AnalysisResult.__enter__`](#api-AnalysisResult-__enter__)|进入结果上下文，不再次执行输入读取。|
|[`AnalysisResult.__exit__`](#api-AnalysisResult-__exit__)|退出上下文时释放资源，保留业务原异常。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from contextlib import nullcontext
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from .codec import decode_row
from .errors import AnalysisError, BudgetExceededError, ResultClosedError, ResultFormatError, ContributionsUnavailableError
from .manifest import RunMetadata, OutputManifest
from .artifact_exports import ArtifactExportStore
from .rows import ResultRow, row_table
from .summary import SummaryCalculationRow, SummaryEventRow, SummarySequenceRow, SummarySegmentRow, SummaryContributionRow, SummarySelectionRow, SummaryInputRow, SummaryAggregationRow, summary_fields, SUMMARY_MODELS, SUMMARY_COLUMNS
from .owned_directory import directory_identity, remove_owned_directory
from .spool import ResultSpool, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from .budget import _close_file_handle
```

</details>

<a id="api-_json"></a>
## `_json`

生成标准紧凑JSON文本，拒绝非有限普通数字。

```python
_json(value) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|JSON值 &#124; 冻结JSON值|是|无|位置或关键字。结果中的元数据结构，转换成可由标准JSON编码器输出的dict、list及原生标量。|

### 返回说明

str。

### 异常说明

ValueError为非法数值。

返回类型：str。

源码：[`src/chronaxis/results/result.py:39`](../../../src/chronaxis/results/result.py#L39)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_row_fields"></a>
## `_row_fields`

将当前平坦摘要转换为CSV列；不添加旧row_json或嵌套包装。

```python
_row_fields(row) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|当前Summary摘要行|是|无|位置或关键字。已校验的平坦事件、片段、配对、计算或明细行；其真实字段直接对应CSV列。|

### 返回说明

独立字段字典。

### 异常说明

未支持模型或非有限值错误。

返回类型：dict。

源码：[`src/chronaxis/results/result.py:51`](../../../src/chronaxis/results/result.py#L51)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_DigestOutput"></a>
## `_DigestOutput`

借用本次已打开的输出流，同一次写入计算请求的摘要，不拥有关闭责任。

```python
_DigestOutput(stream)
```


源码：[`src/chronaxis/results/result.py:66`](../../../src/chronaxis/results/result.py#L66)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_DigestOutput-__init__"></a>
### `_DigestOutput.__init__`

建立固定状态。

```python
_DigestOutput.__init__(stream)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|文本或二进制输出流|是|无|位置或关键字。借用本次已打开的输出流，支持write；关闭责任仍由外层with持有。|

#### 返回说明

owner。

#### 异常说明

哈希构造错。

源码：[`src/chronaxis/results/result.py:68`](../../../src/chronaxis/results/result.py#L68)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_DigestOutput-write"></a>
### `_DigestOutput.write`

完整写出有限payload后更新摘要，不关闭借用流。

```python
_DigestOutput.write(payload)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`payload`|str &#124; bytes|是|无|位置或关键字。待写出的有限文本或字节块；只有完整写入后才更新字节数和摘要。|

#### 返回说明

原长度。

#### 异常说明

短写/IO；回溯不保留本层载荷引用。

源码：[`src/chronaxis/results/result.py:72`](../../../src/chronaxis/results/result.py#L72)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_DigestOutput-info"></a>
### `_DigestOutput.info`

返回已关闭文件的有限事实。

```python
_DigestOutput.info(name)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号在当前计划中的简单别名，用于查定义和表达式依赖。|

#### 返回说明

dict。

#### 异常说明

无。

源码：[`src/chronaxis/results/result.py:88`](../../../src/chronaxis/results/result.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RowIterator"></a>
## `_RowIterator`

独立文件位置的有限行迭代器，实际读槽与文件关闭完成后才closed。

_reader_cost为实际已付槽位，_held_cost仅含本迭代器费用。关闭中的迭代器仍在
owner登记中，成功关handle后再抵销费用、解除登记；失败可由本对象或父close重试。
handle及内部发布模式的_index_handle保留真实文件，所有实际FD关闭后才抵销读槽。

```python
_RowIterator(owner, table: str)
```


源码：[`src/chronaxis/results/result.py:93`](../../../src/chronaxis/results/result.py#L93)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RowIterator-__init__"></a>
### `_RowIterator.__init__`

先预留解码槽位，再打开只读暂存并登记活跃资源。

```python
_RowIterator.__init__(owner, table: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[AnalysisResult](chronaxis.results.result.md#api-AnalysisResult)|是|无|位置或关键字。当前分析结果对象，提供指定表的暂存文件和读取资源。|
|`table`|str|是|无|位置或关键字。要读取的结果表名称：events为事件，segments为窗口片段，calculations为指标；启用对应结果时还包括message_calculations（逐消息汇总）、legacy_contributions（逐次贡献）和sequences（请求响应配对）。只能读取本结果实际建立的表，不能传任意文件路径。|

#### 返回说明

公共带有明确类型的行迭代器，内部发布模式返回已核完整原行对应的有限质量字段。

#### 异常说明

预算/IO/取消原样传播；持续清理失败附row_iterator_cleanup_owner，父登记仍可达。

本函数直接报告的具体错误：

- `ValueError`：`Internal certified publishing only accepts the two legacy tables` - `ValueError`：`Unknown result table`

源码：[`src/chronaxis/results/result.py:101`](../../../src/chronaxis/results/result.py#L101)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RowIterator-__iter__"></a>
### `_RowIterator.__iter__`

保持当前读取位置，不重读输入。

```python
_RowIterator.__iter__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回当前对象本身。后续迭代或with语句使用的仍是同一个对象。

#### 异常说明

无。

源码：[`src/chronaxis/results/result.py:131`](../../../src/chronaxis/results/result.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RowIterator-__next__"></a>
### `_RowIterator.__next__`

读取一条有限行，EOF或异常关闭资源。

```python
_RowIterator.__next__() -> ResultRow | dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

公共带有明确类型的行或内部认证发布的质量字段。

#### 异常说明

StopIteration/关闭/格式/IO错误。

本函数直接报告的具体错误：

- `ResultClosedError`：`The result reader is being cleaned up` - `ResultFormatError`：`A result row is too long or not complete` - `ResultFormatError`：`The temporary result table does not match the row type` - `ResultFormatError`：`Internal certified publishing sort keys go back or repeat`

返回类型：ResultRow &#124; dict。

源码：[`src/chronaxis/results/result.py:138`](../../../src/chronaxis/results/result.py#L138)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RowIterator-close"></a>
### `_RowIterator.close`

抵销槽位、取消登记并关闭句柄；重复调用安全。

```python
_RowIterator.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原文件关闭/预算取消传播；失败句柄与未付清费用留待重试。

返回类型：None。

源码：[`src/chronaxis/results/result.py:178`](../../../src/chronaxis/results/result.py#L178)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult"></a>
## `AnalysisResult`

一次成功分析的结果对象。通常由AnalysisRunner.run返回；通过iter_*逐行读取，通过write发布，通过close或with释放资源。内部构造参数用于接管暂存，不建议业务调用者手工构造。

```python
AnalysisResult(spool: chronaxis.results.spool.ResultSpool, metadata: chronaxis.results.manifest.RunMetadata, table_format: str = 'csv', *, artifact_exports=None, owned_work=None, report_facts: 'RunFacts | None' = None)
```


源码：[`src/chronaxis/results/result.py:203`](../../../src/chronaxis/results/result.py#L203)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-__init__"></a>
### `AnalysisResult.__init__`

接管已经结束写入的结果暂存，并记录analysis_complete，表示计算完成、结果可供读取。正式输出目录仍由write生成。

```python
AnalysisResult.__init__(spool: ResultSpool, metadata: RunMetadata, table_format: str='csv', *, artifact_exports=None, owned_work=None, report_facts: 'RunFacts | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spool`|[ResultSpool](chronaxis.results.spool.md#api-ResultSpool)|是|无|位置或关键字。接管内部执行流程已经写完并排序的ResultSpool。普通调用使用AnalysisRunner.run(...)取得AnalysisResult，不需要手工创建spool；接管后由结果对象负责释放。|
|`metadata`|[RunMetadata](chronaxis.results.manifest.md#api-RunMetadata)|是|无|位置或关键字。此次运行的配置、实际输入、计算方式及观测信息；发布时写入运行清单。|
|`table_format`|str|否|'csv'|位置或关键字。"csv"保留机器字段的CSV交换表，"jsonl"每行写一个完整JSON对象，"readable_csv"生成可读表格（英文列名与状态文字）。低层构造器默认csv；普通配置与AnalysisRunner默认readable_csv。|
|`artifact_exports`|[ArtifactExportStore](chronaxis.results.artifact_exports.md#api-ArtifactExportStore) &#124; None|否|None|仅关键字。可选的信号表和报文导出文件仓，成功接管后由本结果负责关闭。|
|`owned_work`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), tuple] &#124; None|否|None|仅关键字。本次私有根路径和创建时目录身份；须是spool直接父目录，None仅接管spool目录。|
|`report_facts`|RunFacts &#124; None|否|None|仅关键字。写HTML报告要用的、来自计划与读取过程的事实；None表示write时不写报告。|

#### 返回说明

不返回值。结果对象由AnalysisRunner.run创建并返回，使用时一般不需要自己构造。

#### 异常说明

传入模型/表格式错误时拒绝构造；预算、暂存或内部清单写入失败可抛AnalysisError并保留cause。构造失败且仍有资源待关时，异常analysis_result_cleanup_owner提供close重试入口。一般调用者应取得AnalysisRunner.run返回的对象，避免自行接管spool。

源码：[`src/chronaxis/results/result.py:213`](../../../src/chronaxis/results/result.py#L213)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_require_open"></a>
### `AnalysisResult._require_open`

拒绝关闭后迭代/发布，不自动重新打开已关闭对象。

```python
AnalysisResult._require_open() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

ResultClosedError。

本函数直接报告的具体错误：

- `ResultClosedError`：`AnalysisResult is closed or being cleaned up`

返回类型：None。

源码：[`src/chronaxis/results/result.py:281`](../../../src/chronaxis/results/result.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_manifest"></a>
### `AnalysisResult._manifest`

构造有界清单副本，分开分析状态与发布状态。

```python
AnalysisResult._manifest(status: str, outputs=(), coverage=None) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`status`|str|是|无|位置或关键字。本次清单要记录的状态。当前调用流程使用analysis_complete（分析完成，结果可读）、completed（正式输出完成）、output_failed（写出失败）、cancelled（写出被取消）。本辅助函数原样保存传入状态，不会因为填写completed就执行发布。|
|`outputs`|tuple &#124; list|否|()|位置或关键字。已经发布的各输出文件记录，包含文件名、行数、字节数和摘要，写入manifest清单。|
|`coverage`|dict[str, int] &#124; None|否|None|位置或关键字。按覆盖状态累计的结果数量，用于清单中展示完整、部分或无结果等数量。 None表示本次尚未提供逐状态计数。|

#### 返回说明

dict；元数据转换成本已申请。

#### 异常说明

无预期异常。

返回类型：dict。

源码：[`src/chronaxis/results/result.py:289`](../../../src/chronaxis/results/result.py#L289)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-run_manifest"></a>
### `AnalysisResult.run_manifest`

返回当前状态快照，发布失败诊断路径另见manifest_path。

```python
AnalysisResult.run_manifest: dict
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

当前运行状态的字典副本：分析状态、运行信息、各结果表的行数和资源占用等；不含write写出的文件列表。每次调用得到新的副本，修改它不影响结果对象；结果关闭后仍可调用。

#### 异常说明

关闭后仍可查看诊断，不读文件。

返回类型：dict。

源码：[`src/chronaxis/results/result.py:337`](../../../src/chronaxis/results/result.py#L337)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_write_state"></a>
### `AnalysisResult._write_state`

追加状态清单到暂存，每份保留且计入累计配额。

```python
AnalysisResult._write_state(path: Path, status: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次发布的新清单路径，不覆盖其他任务的清单。|
|`status`|str|是|无|位置或关键字。实际发布状态，写入清单以表示仍在写入、完成或失败；不能提前写成成功。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

配额/IO失败；不能生成虚假completed。

本函数直接报告的具体错误：

- `BudgetExceededError`：`The run manifest is larger than the metadata size limit`

返回类型：None。

源码：[`src/chronaxis/results/result.py:344`](../../../src/chronaxis/results/result.py#L344)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_events"></a>
### `AnalysisResult.iter_events`

创建独立事件流，不装入全量列表。

```python
AnalysisResult.iter_events() -> Iterator[SummaryEventRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出事件（SummaryEventRow）的迭代器，不会一次把全部行读进内存。没读完就停止时，调用迭代器的close()释放它，可以写在try/finally里；迭代器本身不能用于with语句，with管理的是外层的AnalysisResult。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭，不能创建或继续读取游标。BudgetExceededError：无法为游标保留预算。OSError：创建或迭代期间读取暂存文件失败。ResultFormatError：迭代时发现行格式、类型或长度不合法。先关闭游标；不要将读取失败当成空结果。

返回类型：Iterator[[SummaryEventRow](chronaxis.results.summary.md#api-SummaryEventRow)]。

源码：[`src/chronaxis/results/result.py:362`](../../../src/chronaxis/results/result.py#L362)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_sequences"></a>
### `AnalysisResult.iter_sequences`

逐行读取请求配对结果；未配置配对时返回可关闭空游标。

```python
AnalysisResult.iter_sequences() -> Iterator[SummarySequenceRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出请求与响应配对结果（SummarySequenceRow）的迭代器；没有配置sequences时为空。没读完就停止时，调用迭代器的close()释放它，可以写在try/finally里；迭代器本身不能用于with语句，with管理的是外层的AnalysisResult。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭，不能创建或继续读取游标。BudgetExceededError：无法为游标保留预算。OSError：创建或迭代期间读取暂存文件失败。ResultFormatError：迭代时发现行格式、类型或长度不合法。先关闭游标；不要将读取失败当成空结果。

返回类型：Iterator[[SummarySequenceRow](chronaxis.results.summary.md#api-SummarySequenceRow)]。

源码：[`src/chronaxis/results/result.py:370`](../../../src/chronaxis/results/result.py#L370)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_segments"></a>
### `AnalysisResult.iter_segments`

创建独立片段流，保留全部父事件关联。

```python
AnalysisResult.iter_segments() -> Iterator[SummarySegmentRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出窗口片段（SummarySegmentRow）的迭代器，每行带它所属的全部事件编号。没读完就停止时，调用迭代器的close()释放它，可以写在try/finally里；迭代器本身不能用于with语句，with管理的是外层的AnalysisResult。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭，不能创建或继续读取游标。BudgetExceededError：无法为游标保留预算。OSError：创建或迭代期间读取暂存文件失败。ResultFormatError：迭代时发现行格式、类型或长度不合法。先关闭游标；不要将读取失败当成空结果。

返回类型：Iterator[[SummarySegmentRow](chronaxis.results.summary.md#api-SummarySegmentRow)]。

源码：[`src/chronaxis/results/result.py:378`](../../../src/chronaxis/results/result.py#L378)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_calculations"></a>
### `AnalysisResult.iter_calculations`

逐行读取计算摘要。检查scope区分会话、事件或片段，同时读取value、unit、status、reason及quality；select样本通过iter_selections读取。

```python
AnalysisResult.iter_calculations() -> Iterator[SummaryCalculationRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出计算结果（SummaryCalculationRow）的迭代器。某项时间计算设置了大于0的minimum_coverage时，这一项的行是多了coverage_status的SummaryCoverageCalculationRow。没读完就停止时，调用迭代器的close()释放它；迭代器本身不能用于with语句。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭，不能创建或继续读取游标。BudgetExceededError：无法为游标保留预算。OSError：创建或迭代期间读取暂存文件失败。ResultFormatError：迭代时发现行格式、类型或长度不合法。先关闭游标；不要将读取失败当成空结果。

返回类型：Iterator[[SummaryCalculationRow](chronaxis.results.summary.md#api-SummaryCalculationRow)]。

源码：[`src/chronaxis/results/result.py:386`](../../../src/chronaxis/results/result.py#L386)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_contributions"></a>
### `AnalysisResult.iter_contributions`

逐行回查真实贡献与skip，原序号和新求值序号分别保留。

```python
AnalysisResult.iter_contributions() -> Iterator[SummaryContributionRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出逐报文计算贡献（SummaryContributionRow）的迭代器，被跳过的报文也有一行并写明原因。只有outputs.contributions设为full且配置了message_calculations时才生成这些行；否则调用时报ContributionsUnavailableError。

#### 异常说明

ContributionsUnavailableError：outputs.contributions没有请求full，需要修改计划重新运行才有明细。ResultClosedError：结果已关。读取暂存时发生预算、格式或I/O错误会保留异常链；不是输入解码器重新执行。

返回类型：Iterator[[SummaryContributionRow](chronaxis.results.summary.md#api-SummaryContributionRow)]。

源码：[`src/chronaxis/results/result.py:395`](../../../src/chronaxis/results/result.py#L395)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_aggregations"></a>
### `AnalysisResult.iter_aggregations`

在结果打开期间，逐组读取本次请求的统计值、群组身份及候选参与和排除计数。

```python
AnalysisResult.iter_aggregations() -> Iterator['SummaryAggregationRow']
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出结果汇总（SummaryAggregationRow）的迭代器，每组一行；没有配置aggregations时为空。没读完就停止时，关闭迭代器或所属的结果对象。

#### 异常说明

ResultClosedError 表示所属结果已关闭或正在清理。预算不足、暂存读取失败及行格式损坏可分别引发 BudgetExceededError、OSError 和 ResultFormatError。

返回类型：Iterator[[SummaryAggregationRow](chronaxis.results.aggregation_row.md#api-SummaryAggregationRow)]。

源码：[`src/chronaxis/results/result.py:407`](../../../src/chronaxis/results/result.py#L407)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_selections"></a>
### `AnalysisResult.iter_selections`

读取明确请求的真实样本选择行。

```python
AnalysisResult.iter_selections() -> Iterator[SummarySelectionRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出select计算选中的样本（SummarySelectionRow）的迭代器；没有配置select计算时为空。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭，不能创建或继续读取游标。BudgetExceededError：无法为游标保留预算。OSError：创建或迭代期间读取暂存文件失败。ResultFormatError：迭代时发现行格式、类型或长度不合法。先关闭游标；不要将读取失败当成空结果。

返回类型：Iterator[[SummarySelectionRow](chronaxis.results.summary.md#api-SummarySelectionRow)]。

源码：[`src/chronaxis/results/result.py:411`](../../../src/chronaxis/results/result.py#L411)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-iter_input_trace"></a>
### `AnalysisResult.iter_input_trace`

读取显式请求的所需输入追溯。

```python
AnalysisResult.iter_input_trace() -> Iterator[SummaryInputRow]
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

逐行给出输入追溯记录（SummaryInputRow）的迭代器，每行是本次分析用到的一条输入记录。只有设置了diagnostics.trace时才生成；否则调用时报AnalysisError。没读完就停止时，调用迭代器的close()释放它。

#### 异常说明

ResultClosedError：结果已关闭。AnalysisError：本次未生成输入追溯，需配置diagnostics.trace后重新运行。迭代期间可能传播ResultFormatError、BudgetExceededError和OSError。

返回类型：Iterator[[SummaryInputRow](chronaxis.results.summary.md#api-SummaryInputRow)]。

源码：[`src/chronaxis/results/result.py:416`](../../../src/chronaxis/results/result.py#L416)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-contributions_available"></a>
### `AnalysisResult.contributions_available`

说明本结果是否允许查询逐消息贡献，不将未生成和零行混为一谈。

```python
AnalysisResult.contributions_available: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

True表示可以用iter_contributions读取逐报文贡献，即本次配置了message_calculations且outputs.contributions为full。False表示本次没有生成这些明细，iter_contributions会报错。结果关闭后仍可读取这个属性。

#### 异常说明

无；关闭后可查看这项固定运行事实，但不能重新创建游标。

返回类型：bool。

源码：[`src/chronaxis/results/result.py:426`](../../../src/chronaxis/results/result.py#L426)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_write_table"></a>
### `AnalysisResult._write_table`

逐行生成单表和质量记录，异常或EOF关闭读取句柄。

```python
AnalysisResult._write_table(table: str, destination: Path, quality_handle, coverage: dict)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|str|是|无|位置或关键字。本次要发布的已启用结果表，完整表名见[结果文件](../results.md)。|
|`destination`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。该结果表的新文件路径，按JSONL逐行写入。|
|`quality_handle`|TextIO|是|无|位置或关键字。已打开的质量JSONL输出文件，写入当前结果行关联的质量记录。|
|`coverage`|dict|是|无|位置或关键字。按表名和状态累计行数的发布字典，函数原地更新；不是可被补齐的信号覆盖。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

预算/编码/写入错误传播，输出with保证关闭。

本函数直接报告的具体错误：

- `ResultFormatError`：`The output table row count does not match the temporary analysis files`

源码：[`src/chronaxis/results/result.py:434`](../../../src/chronaxis/results/result.py#L434)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_file_info"></a>
### `AnalysisResult._file_info`

以固定读取块计算新输出哈希，不保留全文件内容。

```python
AnalysisResult._file_info(path: Path) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。path为已关闭输出文件。|

#### 返回说明

名称/bytes/SHA256。

#### 异常说明

IO错误；调用侧已预留发布临时槽位。

返回类型：dict。

源码：[`src/chronaxis/results/result.py:502`](../../../src/chronaxis/results/result.py#L502)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_write_report"></a>
### `AnalysisResult._write_report`

各文件的最终名字已经定下、运行清单还没有写时，把HTML报告写进临时文件夹。

```python
AnalysisResult._write_report(report: 'RunReport', destination: Path, names: dict, infos: tuple) -> dict
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|[RunReport](chronaxis.report.run_page.md#api-RunReport)|是|无|位置或关键字。已经收齐内容的报告；destination (Path): 结果文件夹；names (dict): 临时文件夹里的名字到最终名字；|
|`destination`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。destination (Path): 结果文件夹|
|`names`|dict|是|无|位置或关键字。names (dict): 临时文件夹里的名字到最终名字|
|`infos`|tuple|是|无|位置或关键字。各结果文件的记录，名字还是临时文件夹里的。|

#### 返回说明

报告自己的文件记录，写法与其他文件相同；开了完整性核对或详细诊断时也有摘要。

#### 异常说明

写不出时原样传出，由write按发布失败处理。

返回类型：dict。

源码：[`src/chronaxis/results/result.py:521`](../../../src/chronaxis/results/result.py#L521)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-_install_directory"></a>
### `AnalysisResult._install_directory`

同文件系统不覆盖安装；Windows短暂共享冲突保留原有限等待。

```python
AnalysisResult._install_directory(temporary: Path, destination: Path) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`temporary`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。已完成写入和检查的临时目录，与目标位于同一父目录。|
|`destination`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。尚不存在的最终发布目录，安装成功后成为用户可读取的结果目录。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

未支持的平台或缺少不覆盖移动能力时抛 NotImplementedError；已有目标抛 FileExistsError，其余 I/O 错误保留原异常。Windows 仅对 winerror 为 5 或 32 的 PermissionError 最多尝试六次，五次等待合计 0.77 秒；Linux 不重试为可覆盖移动。移动未完成时源目录保留；移动成功后的检查或关闭错误仍向外报告，不能仅凭异常认定源目录仍在。调用方按实际路径处理恢复。

#### 副作用说明

只重试当前路径安装，不重新读取、分析或生成任何输出文件。

#### 边界说明

仅原rename的Win5/32最多尝试六次，五次等待合计0.77秒；系统调用本身不受该等待时长约束。移动未完成时保留源目录；移动后的检查或关闭也可能报错，不能仅凭异常断定源目录仍在。

返回类型：None。

源码：[`src/chronaxis/results/result.py:546`](../../../src/chronaxis/results/result.py#L546)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-write"></a>
### `AnalysisResult.write`

把暂存结果写入可复用目录，本次表和清单使用统一时间后缀。关闭文件后发布，完成清单最后出现；已有文件不覆盖。

```python
AnalysisResult.write(output_dir: str | Path) -> OutputManifest
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`output_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。可重复使用的结果目录，传str或Path，例如Path("results")。本次文件统一增加时间后缀，不覆盖已有文件。返回OutputManifest包含实际manifest_path；结果仍需关闭。|

#### 返回说明

写出完成后的输出清单（OutputManifest），包括运行编号、输出目录、运行清单文件路径、本次写出的结果文件和各表行数。

#### 异常说明

ResultClosedError：结果已关闭或正在关闭。AnalysisError：输出不是可用目录、位于将清理的自有工作目录内、平台不支持安全发布、预算/格式/文件写入失败；原错误通过__cause__保留。修正环境后，可向同一或其他目录重试，不会重读输入。

#### 副作用说明

在output_dir里写出本次的结果表和运行清单，文件名带同一个时间后缀，运行清单最后写出；目录里已有的文件不会被覆盖。写出失败时只删除本次写了一半的文件；设置了diagnostics.retain_work时保留临时文件供排查。写出过程中断电或进程被强制结束时，目录里可能留下没有对应运行清单的结果文件，它们不代表写出完成。

返回类型：[OutputManifest](chronaxis.results.manifest.md#api-OutputManifest)。

源码：[`src/chronaxis/results/result.py:577`](../../../src/chronaxis/results/result.py#L577)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-close"></a>
### `AnalysisResult.close`

关闭游标并释放资源；默认清理本次程序为本次运行创建的临时数据，retain_work为true时保留现场。原始输入及正式输出保留。

```python
AnalysisResult.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

不返回值。可以重复调用；清理没有完成时（例如文件仍被占用），稍后再调用close会继续清理。

#### 异常说明

先尝试关闭全部活动结果游标；任一失败则保留后续资源供重试。游标全部关闭后，再依次关闭本结果拥有的写入器、暂存及目录。失败异常上的analysis_result_cleanup_owner保留同一结果对象；排除占用等原因后重试close，不重新计算，也不删除已发布结果。

返回类型：None。

源码：[`src/chronaxis/results/result.py:756`](../../../src/chronaxis/results/result.py#L756)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-__enter__"></a>
### `AnalysisResult.__enter__`

进入结果上下文，不再次执行输入读取。

```python
AnalysisResult.__enter__() -> 'AnalysisResult'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

结果对象本身；with语句里as后面的变量就是这个对象。

#### 异常说明

ResultClosedError为已关闭。

返回类型：[AnalysisResult](chronaxis.results.result.md#api-AnalysisResult)。

源码：[`src/chronaxis/results/result.py:810`](../../../src/chronaxis/results/result.py#L810)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisResult-__exit__"></a>
### `AnalysisResult.__exit__`

退出上下文时释放资源，保留业务原异常。

```python
AnalysisResult.__exit__(exc_type, exc_value, traceback)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exc_type`|type[BaseException] &#124; None|是|无|位置或关键字。with代码块抛出的异常类型；正常离开时为None，由Python传入。|
|`exc_value`|BaseException &#124; None|是|无|位置或关键字。with代码块抛出的异常对象；正常离开时为None，由Python传入。|
|`traceback`|TracebackType &#124; None|是|无|位置或关键字。异常发生时的调用栈；正常离开时为None，由Python传入，供异常继续传播。|

#### 返回说明

False：with块里发生的异常照常抛给调用者，不会被吞掉。退出with时会关闭结果对象。

#### 异常说明

正常离开with时close失败会传播关闭错误；with内已有业务异常时保留该异常，并将清理问题附到__notes__。清理仍未完成时，原异常上的analysis_result_cleanup_owner保留本结果供close重试；不能假定每个异常都有该属性。

源码：[`src/chronaxis/results/result.py:818`](../../../src/chronaxis/results/result.py#L818)（行号对应 Chronaxis 0.7.0 源码）。
