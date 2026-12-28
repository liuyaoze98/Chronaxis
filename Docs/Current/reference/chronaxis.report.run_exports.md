# `chronaxis.report.run_exports`

分析报告里只有写了导出时才有的几块：导出、改写、校正（HTML-REPORT-01/C1）。

2026-12-28 | [school] liuyaoze。
输入: 本次的临时文件夹里已经写好的导出索引exports.jsonl与各份导出自己的清单，以及运行信息里的改写与校正计数。输出: 若干块Section。
约束: 只读导出的索引与清单，不读导出的内容，也不读输入文件。多数任务没有导出，所以单独放一个模块，用到时才加载。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Column](chronaxis.report.page.md#api-Column)、[Facts](chronaxis.report.page.md#api-Facts)、[Link](chronaxis.report.page.md#api-Link)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[Section](chronaxis.report.page.md#api-Section)、[Table](chronaxis.report.page.md#api-Table)

## 对象导航

|对象|用途|
|---|---|
|[`_export_rows`](#api-_export_rows)|各份导出，从临时文件夹里的导出索引逐行读。|
|[`_dated`](#api-_dated)|写出的报文时间有没有日期。|
|[`export_sections`](#api-export_sections)|“导出”“改写”“校正”三块。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Iterator, Sequence
from pathlib import Path
from .common import ID_ROWS
from .page import Column, Facts, Link, Section, Table
from ..results.readable_format import seconds
```

</details>

<a id="api-_export_rows"></a>
## `_export_rows`

各份导出，从临时文件夹里的导出索引逐行读。

```python
_export_rows(directory: Path, exports: Path) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`directory`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次的临时文件夹；exports (Path): 导出文件夹最终的绝对路径。|
|`exports`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。exports (Path): 导出文件夹最终的绝对路径。|

### 返回说明

迭代器，每项与“导出”表的列一一对应。

### 异常说明

OSError为读不了索引。

返回类型：Iterator。

源码：[`src/chronaxis/report/run_exports.py:20`](../../../src/chronaxis/report/run_exports.py#L20)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_dated"></a>
## `_dated`

写出的报文时间有没有日期。

```python
_dated(directory: Path) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`directory`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次的临时文件夹。|

### 返回说明

bool，取自这次报文导出自己的清单，同一次的各份导出相同。

### 异常说明

OSError为读不了索引或清单。

返回类型：bool。

源码：[`src/chronaxis/report/run_exports.py:35`](../../../src/chronaxis/report/run_exports.py#L35)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-export_sections"></a>
## `export_sections`

“导出”“改写”“校正”三块。

```python
export_sections(directory: Path, settings: Sequence, metadata: 'RunMetadata', exports: Path) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`directory`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次的临时文件夹，导出已经写在里面。|
|`settings`|Sequence|是|无|位置或关键字。写了的各种导出的设置，若干个(标签, 值)。|
|`metadata`|RunMetadata|是|无|位置或关键字。这次运行的信息，取改写与校正的计数。|
|`exports`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。导出文件夹最终的绝对路径。|

### 返回说明

Section元组。

### 异常说明

OSError为读不了导出的索引或清单。

返回类型：tuple。

源码：[`src/chronaxis/report/run_exports.py:46`](../../../src/chronaxis/report/run_exports.py#L46)（行号对应 Chronaxis 0.7.0 源码）。
