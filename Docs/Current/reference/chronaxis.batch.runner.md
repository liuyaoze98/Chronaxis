# `chronaxis.batch.runner`

同时运行多份彼此独立的分析计划，最多启动process_count个任务。每个任务各用自己的状态、资源限额和目录。取消或fail_fast触发后不再启动新任务；已经启动的任务完成清理后退出。process_count限制任务数，并不限制整个Python进程的总内存。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[AnalysisRunner](chronaxis.runner.md#api-AnalysisRunner)、[BatchJob](chronaxis.batch.models.md#api-BatchJob)、[BatchJobResult](chronaxis.batch.models.md#api-BatchJobResult)、[BatchReport](chronaxis.batch.models.md#api-BatchReport)、[CleanupHandle](chronaxis.batch.models.md#api-CleanupHandle)、[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`_new_root`](#api-_new_root)|检查可复用批量目录。|
|[`_facts`](#api-_facts)|分别提取计划标识和实际输入标识，写入任务结果。|
|[`_cancelled`](#api-_cancelled)|记录未启动取消。|
|[`_report`](#api-_report)|补齐未启动项。|
|[`_run_job`](#api-_run_job)|执行一个独立任务并关闭所有资源。|
|[`_pause`](#api-_pause)|让出调度CPU等待下一次结果。|
|[`BatchRunner`](#api-BatchRunner)|通过有限spawn工作进程执行独立任务；同一任务的连续文件保持原顺序。|
|[`BatchRunner.__init__`](#api-BatchRunner-__init__)|配置调度。|
|[`BatchRunner.run`](#api-BatchRunner-run)|运行独立任务，原声明顺序返回报告。|
|[`BatchRunner._run`](#api-BatchRunner-_run)|共享派发/清理循环；fast_specs 仅由 fast 校验入口构造，可选 fast_rows 接收各文件结果小行。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from contextlib import nullcontext
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Event
from time import perf_counter, perf_counter_ns
from ..planning import load_analysis_plan
from ..planning.plan import AnalysisPlan
from ..runner import AnalysisRunner
from ..results.spool import _cleanup_owner
from .._batch_worker import _diagnostics
from .models import BatchJob, BatchJobResult, BatchReport, CleanupHandle
```

</details>

<a id="api-_new_root"></a>
## `_new_root`

检查可复用批量目录。

```python
_new_root(value) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|str &#124; [pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本批任务的根输出目录，可以已有；任务在其中使用带本批时间后缀的独立子目录。|

### 返回说明

绝对Path。

### 异常说明

类型、不可用目录或受保护路径错误。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/batch/runner.py:26`](../../../src/chronaxis/batch/runner.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_facts"></a>
## `_facts`

分别提取计划标识和实际输入标识，写入任务结果。

```python
_facts(job, plan=None) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`job`|[BatchJob](chronaxis.batch.models.md#api-BatchJob)|是|无|位置或关键字。当前批量任务声明，包含job_id、plan路径及所用实现。|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan) &#124; None|否|None|位置或关键字。已成功加载的分析计划；加载失败或任务尚未启动时为None。|

### 返回说明

字段dict。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/batch/runner.py:32`](../../../src/chronaxis/batch/runner.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_cancelled"></a>
## `_cancelled`

记录未启动取消。

```python
_cancelled(job, reason) -> BatchJobResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`job`|[BatchJob](chronaxis.batch.models.md#api-BatchJob)|是|无|位置或关键字。需要标记为取消的任务声明，保留其原job_id与计划路径。|
|`reason`|str|是|无|位置或关键字。取消原因，写入该任务结果，便于区分主动取消和前序失败后停止。|

### 返回说明

取消结果。

### 异常说明

无，不读取计划。

返回类型：[BatchJobResult](chronaxis.batch.models.md#api-BatchJobResult)。

源码：[`src/chronaxis/batch/runner.py:43`](../../../src/chronaxis/batch/runner.py#L43)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_report"></a>
## `_report`

补齐未启动项。

```python
_report(root, jobs, results, process_count, fail_fast, cancelled, label, reason) -> BatchReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本批已经建立的根输出目录；批次清单在此发布。|
|`jobs`|[BatchJob](chronaxis.batch.models.md#api-BatchJob)|是|无|位置或关键字。按声明顺序排列的BatchJob序列。|
|`results`|list[[BatchJobResult](chronaxis.batch.models.md#api-BatchJobResult) &#124; None]|是|无|位置或关键字。与jobs按位置一一对应的结果列表；尚未启动的任务为None，汇总时补成取消结果。|
|`process_count`|int|是|无|位置或关键字。实际允许的最大并发任务数，正整数。|
|`fail_fast`|bool|是|无|位置或关键字。发生失败后是否停止启动新任务的布尔开关。|
|`cancelled`|bool|是|无|位置或关键字。本次调度是否已收到取消请求，决定批次汇总的取消状态。|
|`label`|str|是|无|位置或关键字。实际产出设备标签字符串，传入报告。|
|`reason`|str|是|无|位置或关键字。未启动任务的取消原因文字。|

### 返回说明

完整报告。

### 异常说明

模型错误。

返回类型：[BatchReport](chronaxis.batch.models.md#api-BatchReport)。

源码：[`src/chronaxis/batch/runner.py:48`](../../../src/chronaxis/batch/runner.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run_job"></a>
## `_run_job`

执行一个独立任务并关闭所有资源。

```python
_run_job(job, directory, backend, stop, cancel, html_report: bool=True) -> BatchJobResult
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`job`|[BatchJob](chronaxis.batch.models.md#api-BatchJob)|是|无|位置或关键字。一个独立任务，含任务id和计划对象或计划文件路径。|
|`directory`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本任务独占的新子目录；内部work存暂存，output存正式结果。|
|`backend`|str|是|无|位置或关键字。`"reference"`使用独立参考计算；`"numpy"`使用NumPy数组计算。须明确选择一种。|
|`stop`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects)|是|无|位置或关键字。批量调度器的停止标记；发现失败且启用fail_fast后设置，用于阻止启动后续任务。|
|`cancel`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects) &#124; None|是|无|位置或关键字。调用者提供的取消标记；为None表示未提供。它不强行终止已经运行的分析。|
|`html_report`|bool|否|True|位置或关键字。False时不写这个任务的HTML报告；True时照它自己的配置，写了outputs.html_report: false的仍不写。|

### 返回说明

含实际发布和身份的最终结果；恢复失败保最高owner，不把异常栈留在结果中。

### 异常说明

普通分析/发布/取消转换成该任务结果；无法构造结果的内部错误交由调度器收尾。

返回类型：[BatchJobResult](chronaxis.batch.models.md#api-BatchJobResult)。

源码：[`src/chronaxis/batch/runner.py:57`](../../../src/chronaxis/batch/runner.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_pause"></a>
## `_pause`

让出调度CPU等待下一次结果。

```python
_pause()
```

参数：无显式参数。


### 参数说明

无。

### 返回说明

None。

### 异常说明

主进程取消。

源码：[`src/chronaxis/batch/runner.py:114`](../../../src/chronaxis/batch/runner.py#L114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner"></a>
## `BatchRunner`

通过有限spawn工作进程执行独立任务；同一任务的连续文件保持原顺序。

```python
BatchRunner(process_count=1, *, fail_fast=False, backend=None)
```


源码：[`src/chronaxis/batch/runner.py:119`](../../../src/chronaxis/batch/runner.py#L119)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner-__init__"></a>
### `BatchRunner.__init__`

配置调度。

```python
BatchRunner.__init__(process_count=1, *, fail_fast=False, backend=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`process_count`|int|否|1|位置或关键字。控制最多启动几个分析工作进程。填正整数，例如4；默认1。任务少于该值时按任务数启动，空批次不启动。此数量不包含调度主进程和CAN读取子进程。|
|`fail_fast`|bool|否|False|仅关键字。False时某任务失败仍继续尝试后续任务；True时发现失败后停止启动新任务，但等待已启动任务收尾。|
|`backend`|str &#124; None|否|None|仅关键字。`auto`按整份计划选择reference或numpy，不预读或试跑；`reference`和`numpy`固定使用对应数值实现。None沿用计划设置。详见[运行参数](../execution.md)。|

#### 返回说明

不返回值。只记下同时运行的进程数、遇错是否停止和后端选择；创建时不启动工作进程，也不读取输入。

#### 异常说明

类型、范围或计算后端无效。构造时不读取业务数据，也不启动工作进程。

本函数直接报告的具体错误：

- `ValueError`：`process_count must be a positive int` - `TypeError`：`fail_fast must be bool`

源码：[`src/chronaxis/batch/runner.py:122`](../../../src/chronaxis/batch/runner.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner-run"></a>
### `BatchRunner.run`

运行独立任务，原声明顺序返回报告。

```python
BatchRunner.run(jobs, output_dir, *, cancel_event=None, device_label='pending', report: bool=True) -> BatchReport
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`jobs`|tuple|是|无|位置或关键字。提供BatchJob元组，例如load_batch_plan("batch.yaml").jobs；每项含独立分析的ID与计划，顺序决定报告排列。|
|`output_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。可重复使用的批量结果目录；任务子目录带本批时间后缀，已有结果保持。实际路径从报告读取。|
|`cancel_event`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects) &#124; None|否|None|仅关键字。可选取消标记；None表示没有。其他线程调用set()后停止派发新任务，正在执行的任务继续收尾。|
|`device_label`|str|否|'pending'|仅关键字。产出记录的设备标签，接受任意非空文本，如lab-pc或试验台一号；省略时使用pending。标签不参与计算，也不根据文件路径猜测。|
|`report`|bool|否|True|仅关键字。report (bool): False时各任务不写HTML报告，随后写汇总文件时也不写批量的HTML报告。|

#### 返回说明

批量报告（BatchReport），任务顺序与传入的jobs相同；每个任务的manifest_path是它实际写出的运行清单。本方法不写批量报告文件，所以report_path为None。有任务清理没有完成时，可以调用报告的close()重试。

#### 异常说明

声明/路径错误在创建工作进程前拒绝；工作进程调度器等基础设施错误收尾后传播，产生报告时附batch_report。若Ctrl+C发生于worker构造且清理仍未完成，原KeyboardInterrupt附batch_worker_cleanup_owner传播；这个未构造完的worker可能不在报告任务中，需要保留恢复对象并重试close。已清理Ctrl+C仍按正常取消流程返回报告。

本函数直接报告的具体错误：

- `TypeError`：`Batch jobs must be a tuple of BatchJob` - `ValueError`：`Batch job_id values must be unique, also ignoring case` - `TypeError`：`cancel_event must be a threading.Event` - `ValueError`：`device_label must be non-empty text`

#### 副作用说明

最多同时启动process_count个工作进程，每个任务各自写出结果。设置cancel_event后，还没派发的任务不再启动，已在运行的任务照常完成。

返回类型：[BatchReport](chronaxis.batch.models.md#api-BatchReport)。

源码：[`src/chronaxis/batch/runner.py:135`](../../../src/chronaxis/batch/runner.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-BatchRunner-_run"></a>
### `BatchRunner._run`

共享派发/清理循环；fast_specs 仅由 fast 校验入口构造，可选 fast_rows 接收各文件结果小行。

fast_total表示本批求总量；省略时沿用原规则（请求小行即求总量）。命令行摘要只取小行时传False。

```python
BatchRunner._run(jobs, output_dir, *, cancel_event, device_label, fast_specs=None, fast_rows=None, fast_total=None, html_report: bool=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`jobs`|tuple[[BatchJob](chronaxis.batch.models.md#api-BatchJob), ...]|是|无|位置或关键字。按配置顺序派发的独立任务。|
|`output_dir`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本批次报告和各文件发布目录的父路径。|
|`cancel_event`|[threading.Event](https://docs.python.org/3.12/library/threading.html#event-objects) &#124; None|是|无|仅关键字。已设置时取消本次操作，省略时按调用方的正常生命周期运行。|
|`device_label`|str|是|无|仅关键字。报告标记所用设备的来源名称。|
|`fast_specs`|dict &#124; None|否|None|仅关键字。任务名到文件级计算参数的映射，启用 fast 时传入。|
|`fast_rows`|dict &#124; None|否|None|仅关键字。请求总量或命令行摘要需要各文件数值时，收集各任务未舍入行，按任务名存放；None时工作进程不回传结果行。|
|`fast_total`|bool &#124; None|否|None|仅关键字。本批是否求总量；True时工作进程核对模板DBC未变。None沿用原规则，即请求结果行就视为求总量；命令行摘要只取结果行时传False。|
|`html_report`|bool|否|False|仅关键字。要不要写HTML报告，批量与各任务都看它；fast不写报告，省略就是不写。|

源码：[`src/chronaxis/batch/runner.py:148`](../../../src/chronaxis/batch/runner.py#L148)（行号对应 Chronaxis 0.7.0 源码）。
