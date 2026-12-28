# `chronaxis.report.batch_page`

`chronaxis batch run`的HTML报告（HTML-REPORT-01/C4）。

2026-12-28 | [school] liuyaoze。
输入: 批量结束时的BatchReport，与batch_report_<时间后缀>.json的来源是同一个对象；另有批量开始的时刻、命令行参数与批量配置文件路径。
输出: batch_report_<时间后缀>.html；先写在本次的临时文件夹里，随后与JSON一起移进输出文件夹，JSON仍然最后出现。
内容: 共有的几块里适用的（运行、设置、提示、运行记录），以及“任务”一块：完成、失败、取消各几个，总耗时，每个任务一行。
    批量自己不读输入文件，各任务读了什么写在各任务自己的报告里，任务表链接到它们。
约束: 不读任何文件；每个任务的状态、耗时、结果文件夹、报错都照BatchJobResult，与JSON里的相同。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Link](chronaxis.report.page.md#api-Link)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ReportContent](chronaxis.report.common.md#api-ReportContent)、[RunInfo](chronaxis.report.common.md#api-RunInfo)、[RunTime](chronaxis.report.common.md#api-RunTime)、[Section](chronaxis.report.page.md#api-Section)、[State](chronaxis.report.page.md#api-State)、[Table](chronaxis.report.page.md#api-Table)

## 对象导航

|对象|用途|
|---|---|
|[`result_words`](#api-result_words)|一句话结果。|
|[`_own_report`](#api-_own_report)|一个任务自己的报告。|
|[`_job_section`](#api-_job_section)|“任务”一块：合计与任务表。|
|[`write_batch_page`](#api-write_batch_page)|写出批量报告。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from .common import ReportContent, RunInfo, RunTime, count_words, current_command, current_config, elapsed_text, file_link, filled_columns, relative_link, write_report
from .page import Column, Facts, Link, Section, State, Table
from .._version import software_version
from ..results.readable_text import count_text
```

</details>

<a id="api-result_words"></a>
## `result_words`

一句话结果。

```python
result_words(report: 'BatchReport') -> State
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|BatchReport|是|无|位置或关键字。批量结果。|

### 返回说明

状态与个数，例如'completed: 3 jobs'、'failed: 1 of 3 jobs'；没有任务失败、批量本身没有做完时写'failed: the batch itself did not finish'。

### 异常说明

无。

返回类型：[State](chronaxis.report.page.md#api-State)。

源码：[`src/chronaxis/report/batch_page.py:23`](../../../src/chronaxis/report/batch_page.py#L23)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_own_report"></a>
## `_own_report`

一个任务自己的报告。

```python
_own_report(job: 'BatchJobResult', folder: Path) -> 'Link | str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`job`|BatchJobResult|是|无|位置或关键字。任务结果；folder (Path): 批量报告最终所在的文件夹。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。folder (Path): 批量报告最终所在的文件夹。|

### 返回说明

显示文件名的相对路径链接；这个任务没有报告时为None，这一格空着。

### 异常说明

无。

返回类型：[Link](chronaxis.report.page.md#api-Link) &#124; str &#124; None。

源码：[`src/chronaxis/report/batch_page.py:38`](../../../src/chronaxis/report/batch_page.py#L38)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_job_section"></a>
## `_job_section`

“任务”一块：合计与任务表。

```python
_job_section(report: 'BatchReport', elapsed_ns: int, folder: Path) -> Section
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`report`|BatchReport|是|无|位置或关键字。批量结果。|
|`elapsed_ns`|int|是|无|位置或关键字。整个批量的耗时（纳秒）；几个任务同时运行时小于各任务耗时之和。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。批量报告最终所在的文件夹，链接相对于它。|

### 返回说明

Section。

### 异常说明

无。

返回类型：[Section](chronaxis.report.page.md#api-Section)。

源码：[`src/chronaxis/report/batch_page.py:50`](../../../src/chronaxis/report/batch_page.py#L50)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_batch_page"></a>
## `write_batch_page`

写出批量报告。

```python
write_batch_page(path: Path, report: 'BatchReport', folder: Path, record: Path) -> Path
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。要新建的文件，在本次的临时文件夹里。|
|`report`|BatchReport|是|无|位置或关键字。批量结果，由BatchRunner.run得到（它记下了批量开始的时刻）。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。批量的输出文件夹，也就是报告最终所在的文件夹，绝对路径。|
|`record`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。batch_report_<时间后缀>.json最终的绝对路径。|

### 返回说明

path。

### 异常说明

见common.write_report。

返回类型：[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)。

源码：[`src/chronaxis/report/batch_page.py:70`](../../../src/chronaxis/report/batch_page.py#L70)（行号对应 Chronaxis 0.7.0 源码）。
