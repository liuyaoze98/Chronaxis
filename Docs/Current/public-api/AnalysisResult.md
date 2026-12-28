# chronaxis.AnalysisResult

使用`from chronaxis import AnalysisResult`导入。本页只列直接公开成员与必要的构造/上下文协议；内部实现见[模块参考](../reference/chronaxis.results.result.md)。

返回[公开API索引](../api.md)。参数表中的类型可跳转到定义；先核对必填、默认值与返回/异常说明。

## 成员导航

- [`AnalysisResult`](#api-AnalysisResult)
- [`AnalysisResult.__init__`](#api-AnalysisResult-__init__)
- [`AnalysisResult.run_manifest`](#api-AnalysisResult-run_manifest)
- [`AnalysisResult.iter_events`](#api-AnalysisResult-iter_events)
- [`AnalysisResult.iter_sequences`](#api-AnalysisResult-iter_sequences)
- [`AnalysisResult.iter_segments`](#api-AnalysisResult-iter_segments)
- [`AnalysisResult.iter_calculations`](#api-AnalysisResult-iter_calculations)
- [`AnalysisResult.iter_contributions`](#api-AnalysisResult-iter_contributions)
- [`AnalysisResult.iter_aggregations`](#api-AnalysisResult-iter_aggregations)
- [`AnalysisResult.iter_selections`](#api-AnalysisResult-iter_selections)
- [`AnalysisResult.iter_input_trace`](#api-AnalysisResult-iter_input_trace)
- [`AnalysisResult.contributions_available`](#api-AnalysisResult-contributions_available)
- [`AnalysisResult.write`](#api-AnalysisResult-write)
- [`AnalysisResult.close`](#api-AnalysisResult-close)
- [`AnalysisResult.__enter__`](#api-AnalysisResult-__enter__)
- [`AnalysisResult.__exit__`](#api-AnalysisResult-__exit__)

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
|`spool`|[ResultSpool](../reference/chronaxis.results.spool.md#api-ResultSpool)|是|无|位置或关键字。接管内部执行流程已经写完并排序的ResultSpool。普通调用使用AnalysisRunner.run(...)取得AnalysisResult，不需要手工创建spool；接管后由结果对象负责释放。|
|`metadata`|[RunMetadata](RunMetadata.md#api-RunMetadata)|是|无|位置或关键字。此次运行的配置、实际输入、计算方式及观测信息；发布时写入运行清单。|
|`table_format`|str|否|'csv'|位置或关键字。"csv"保留机器字段的CSV交换表，"jsonl"每行写一个完整JSON对象，"readable_csv"生成可读表格（英文列名与状态文字）。低层构造器默认csv；普通配置与AnalysisRunner默认readable_csv。|
|`artifact_exports`|[ArtifactExportStore](../reference/chronaxis.results.artifact_exports.md#api-ArtifactExportStore) &#124; None|否|None|仅关键字。可选的信号表和报文导出文件仓，成功接管后由本结果负责关闭。|
|`owned_work`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), tuple] &#124; None|否|None|仅关键字。本次私有根路径和创建时目录身份；须是spool直接父目录，None仅接管spool目录。|
|`report_facts`|RunFacts &#124; None|否|None|仅关键字。写HTML报告要用的、来自计划与读取过程的事实；None表示write时不写报告。|

#### 返回说明

不返回值。结果对象由AnalysisRunner.run创建并返回，使用时一般不需要自己构造。

#### 异常说明

传入模型/表格式错误时拒绝构造；预算、暂存或内部清单写入失败可抛AnalysisError并保留cause。构造失败且仍有资源待关时，异常analysis_result_cleanup_owner提供close重试入口。一般调用者应取得AnalysisRunner.run返回的对象，避免自行接管spool。

源码：[`src/chronaxis/results/result.py:213`](../../../src/chronaxis/results/result.py#L213)（行号对应 Chronaxis 0.7.0 源码）。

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

返回类型：Iterator[[SummaryEventRow](../reference/chronaxis.results.summary.md#api-SummaryEventRow)]。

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

返回类型：Iterator[[SummarySequenceRow](../reference/chronaxis.results.summary.md#api-SummarySequenceRow)]。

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

返回类型：Iterator[[SummarySegmentRow](../reference/chronaxis.results.summary.md#api-SummarySegmentRow)]。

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

返回类型：Iterator[[SummaryCalculationRow](../reference/chronaxis.results.summary.md#api-SummaryCalculationRow)]。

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

返回类型：Iterator[[SummaryContributionRow](../reference/chronaxis.results.summary.md#api-SummaryContributionRow)]。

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

返回类型：Iterator[[SummaryAggregationRow](../reference/chronaxis.results.aggregation_row.md#api-SummaryAggregationRow)]。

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

返回类型：Iterator[[SummarySelectionRow](../reference/chronaxis.results.summary.md#api-SummarySelectionRow)]。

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

返回类型：Iterator[[SummaryInputRow](../reference/chronaxis.results.summary.md#api-SummaryInputRow)]。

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

返回类型：[OutputManifest](OutputManifest.md#api-OutputManifest)。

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

返回类型：[AnalysisResult](AnalysisResult.md#api-AnalysisResult)。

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
