# `chronaxis.results.run_preview`

运行结束时给命令行摘要的结果预览：本次文件的绝对路径、导出位置和结果表前若干行。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B1：评测中AI为找结果文件、读结果表平均每场多用约3次调用，
本模块让`chronaxis run`结束时直接给出这些信息。
输入为同一次运行已发布的OutputManifest和仍未关闭的AnalysisResult；输出为可直接json.dumps的字典。
只读取本次已算好的结果暂存和本次刚发布的导出索引，不重扫输入、不写文件；
每张表最多读取limit+1行判断是否还有更多，不为预览统计总行数。
时间沿用结果表的分析时间坐标，用readable_format.seconds精确转为秒文本，不重排、不推断日期。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`published_files`](#api-published_files)|列出本次发布的全部顶层文件，完成清单放在最后。|
|[`export_entries`](#api-export_entries)|读取本次导出索引的前limit项，给出每个导出目录中文件的绝对路径。|
|[`_plain`](#api-_plain)|把结果行字段转换为JSON原生值。|
|[`_row`](#api-_row)|把一条结果行转为预览字典，纳秒字段改为秒文本。|
|[`table_preview`](#api-table_preview)|按结果表读取前limit行，并标出是否还有更多行。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from contextlib import closing
from enum import Enum
from .readable_format import seconds
```

</details>

<a id="api-published_files"></a>
## `published_files`

列出本次发布的全部顶层文件，完成清单放在最后。

```python
published_files(manifest: 'OutputManifest') -> list[str]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`manifest`|'OutputManifest'|是|无|位置或关键字。manifest为write返回的OutputManifest。|

### 返回说明

绝对路径文本列表，顺序与清单记录一致。

### 异常说明

无；不访问文件系统。

返回类型：list[str]。

源码：[`src/chronaxis/results/run_preview.py:29`](../../../src/chronaxis/results/run_preview.py#L29)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-export_entries"></a>
## `export_entries`

读取本次导出索引的前limit项，给出每个导出目录中文件的绝对路径。

```python
export_entries(manifest: 'OutputManifest', limit: int=PREVIEW_LIMIT) -> dict | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`manifest`|'OutputManifest'|是|无|位置或关键字。manifest为OutputManifest|
|`limit`|int|否|PREVIEW_LIMIT|位置或关键字。limit为最多列出的导出项数，正整数。|

### 返回说明

无导出时None；否则{'items': [...], 'more': bool}。

### 异常说明

OSError为索引读取失败；json.JSONDecodeError/KeyError表示索引格式不符，由调用者按预览失败处理。

返回类型：dict &#124; None。

源码：[`src/chronaxis/results/run_preview.py:39`](../../../src/chronaxis/results/run_preview.py#L39)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-_plain"></a>
## `_plain`

把结果行字段转换为JSON原生值。

```python
_plain(value: object) -> str | int | float | bool | list | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。value为结果行中的标量、枚举或元组。|

### 返回说明

str/int/float/bool/None或其列表；非有限浮点转为文本以免JSON输出失败。

### 异常说明

无主动异常。

返回类型：str &#124; int &#124; float &#124; bool &#124; list &#124; None。

源码：[`src/chronaxis/results/run_preview.py:67`](../../../src/chronaxis/results/run_preview.py#L67)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-_row"></a>
## `_row`

把一条结果行转为预览字典，纳秒字段改为秒文本。

```python
_row(row: object) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|object|是|无|位置或关键字。row为Summary*Row数据类实例。|

### 返回说明

字段名到JSON值的字典。

### 异常说明

无主动异常。

返回类型：dict。

源码：[`src/chronaxis/results/run_preview.py:88`](../../../src/chronaxis/results/run_preview.py#L88)（行号对应 Chronaxis 0.3.0 源码）。

<a id="api-table_preview"></a>
## `table_preview`

按结果表读取前limit行，并标出是否还有更多行。

```python
table_preview(result: 'AnalysisResult', limit: int=PREVIEW_LIMIT) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|'AnalysisResult'|是|无|位置或关键字。result为未关闭的AnalysisResult|
|`limit`|int|否|PREVIEW_LIMIT|位置或关键字。limit为每表最多行数，正整数。|

### 返回说明

{表名: {'rows': [...], 'more': bool}}，只含本次结果实际保存的表。

### 异常说明

AnalysisError/OSError为结果暂存读取失败，由调用者记录而不影响已发布结果。

返回类型：dict。

源码：[`src/chronaxis/results/run_preview.py:106`](../../../src/chronaxis/results/run_preview.py#L106)（行号对应 Chronaxis 0.3.0 源码）。
