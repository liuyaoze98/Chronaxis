# `chronaxis.results.file_spans`

事件报告用的文件定位（EVENT-REPORT-01）：各输入文件覆盖的时间范围，以及一个时刻落在哪个文件、文件里的时间是多少。

2026-12-18 | [school] liuyaoze。
输入: 运行开始时已经定下各文件最终时间偏移的分析计划（AnalysisRunner在读取前完成这一步）。
输出: 每个来源的SourceFiles——能定位的来源带每个文件的第一帧、最后一帧分析时间、文件内时间与分析时间的差、日期参照；
    不能定位的来源只列路径并写明原因。locate把一个分析时刻归到文件。
流程: ASC、BLF、MF4文件只读开头与结尾（复用分卷接续用的file_edges；整批读不认的写法、几种记录混写的MF4读完这一个文件）。
    “文件内时间”就是用户打开文件能看到的时间：ASC每行开头的秒数，BLF、MF4单独打开时时间轴上的秒数。
约束: 只在用户请求事件报告时调用；不改读取、解码与分析；不写文件。信号CSV、原始报文CSV、内存来源这一版不做文件定位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`FileSpan`](#api-FileSpan)|一个输入文件覆盖的时间范围。|
|[`SourceFiles`](#api-SourceFiles)|一个来源的全部输入文件。located为False时这个来源不做文件定位，files只带名字与路径，reason写明原因（英文）。|
|[`_span`](#api-_span)|读一个文件的时间范围。|
|[`plan_source_files`](#api-plan_source_files)|取计划里每个来源的输入文件及其时间范围。|
|[`locate`](#api-locate)|把一个分析时刻归到文件。|
|[`in_file_ns`](#api-in_file_ns)|把分析时刻换成文件内时间。|
|[`clock_text`](#api-clock_text)|文件带日期时，把分析时刻写成钟表时间文字（日期参照加文件内时间）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from pathlib import Path
from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.frame_kinds import frame_kind
from ..sources.mdf_spec import MDFSpec
```

</details>

<a id="api-FileSpan"></a>
## `FileSpan`

一个输入文件覆盖的时间范围。

first_ns、last_ns是第一帧、最后一帧的分析时间；文件里没有报文时都为None。
key_base是“分析时间减文件内时间”的固定差，取不到时为None（这时报告里不写文件内时间）。
anchor_ns是文件的日期参照（不带时区的当地时间纳秒），没有日期时为None。

```python
class FileSpan
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|报告里显示的名字：文件名；计划里有多个来源时前面带“来源名:”。|
|`path`|str|是|无|文件的完整路径。|
|`first_ns`|int &#124; None|是|无|第一帧的分析时间（纳秒）。|
|`last_ns`|int &#124; None|是|无|最后一帧的分析时间（纳秒）。|
|`key_base`|int &#124; None|是|无|文件内时间加它得到分析时间（纳秒）。|
|`anchor_ns`|int &#124; None|是|无|日期参照（纳秒）；没有日期时为None。|

源码：[`src/chronaxis/results/file_spans.py:25`](../../../src/chronaxis/results/file_spans.py#L25)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SourceFiles"></a>
## `SourceFiles`

一个来源的全部输入文件。located为False时这个来源不做文件定位，files只带名字与路径，reason写明原因（英文）。

```python
class SourceFiles
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|来源名称。|
|`located`|bool|是|无|能否把时刻归到文件。|
|`files`|tuple[[FileSpan](chronaxis.results.file_spans.md#api-FileSpan), ...]|是|无|按配置里的先后。|
|`reason`|str|否|''|不能定位时的英文说明。|

源码：[`src/chronaxis/results/file_spans.py:42`](../../../src/chronaxis/results/file_spans.py#L42)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_span"></a>
## `_span`

读一个文件的时间范围。

```python
_span(spec: 'ASCSpec | BLFSpec | MDFSpec', name: str) -> FileSpan
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; [MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)|是|无|位置或关键字。spec为这个文件最终的读取声明|
|`name`|str|是|无|位置或关键字。name为报告里显示的名字。|

### 返回说明

FileSpan。

### 异常说明

读取或格式错误原样传出（与正式读取时相同的报错）。只读开头与结尾；整批读不认的写法由file_edges退回逐条读，此时ASC再用逐条扫描器补上文件内时间的差。

返回类型：[FileSpan](chronaxis.results.file_spans.md#api-FileSpan)。

源码：[`src/chronaxis/results/file_spans.py:51`](../../../src/chronaxis/results/file_spans.py#L51)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-plan_source_files"></a>
## `plan_source_files`

取计划里每个来源的输入文件及其时间范围。

```python
plan_source_files(plan: 'AnalysisPlan') -> tuple[SourceFiles, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan为已定下各文件最终时间偏移的分析计划。|

### 返回说明

与plan.sources一一对应的SourceFiles。ASC／BLF／MF4来源带时间范围；其他来源只列路径并写明不做文件定位。

### 异常说明

读取或格式错误原样传出。

### 副作用说明

每个ASC／BLF／MF4文件读一次开头与结尾。

返回类型：tuple[[SourceFiles](chronaxis.results.file_spans.md#api-SourceFiles), ...]。

源码：[`src/chronaxis/results/file_spans.py:73`](../../../src/chronaxis/results/file_spans.py#L73)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-locate"></a>
## `locate`

把一个分析时刻归到文件。

```python
locate(files: tuple[FileSpan, ...], time_ns: int) -> tuple[tuple[FileSpan, ...], str]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|tuple[[FileSpan](chronaxis.results.file_spans.md#api-FileSpan), ...]|是|无|位置或关键字。files为同一个来源的文件|
|`time_ns`|int|是|无|位置或关键字。time_ns为分析时刻（纳秒）。|

### 返回说明

(所在文件, 备注)。时刻落在某个文件第一帧到最后一帧之间时返回这个文件，备注为空；落在两个文件时间范围的交叠里时两个都返回（程序不记录是哪个文件的哪一帧触发的，不猜）；晚于某些文件的最后一帧而不在任何文件范围内时，返回其中最后一帧最晚的那个文件，备注AFTER_LAST；早于所有文件的第一帧时返回第一帧最早的文件，备注BEFORE_FIRST；没有任何带报文的文件时返回空tuple。

### 异常说明

无。

返回类型：tuple[tuple[[FileSpan](chronaxis.results.file_spans.md#api-FileSpan), ...], str]。

源码：[`src/chronaxis/results/file_spans.py:110`](../../../src/chronaxis/results/file_spans.py#L110)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-in_file_ns"></a>
## `in_file_ns`

把分析时刻换成文件内时间。

```python
in_file_ns(span: FileSpan, time_ns: int) -> int | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`span`|[FileSpan](chronaxis.results.file_spans.md#api-FileSpan)|是|无|位置或关键字。span为所在文件|
|`time_ns`|int|是|无|位置或关键字。time_ns为分析时刻。|

### 返回说明

纳秒；换算的差取不到时为None。

### 异常说明

无。

返回类型：int &#124; None。

源码：[`src/chronaxis/results/file_spans.py:132`](../../../src/chronaxis/results/file_spans.py#L132)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-clock_text"></a>
## `clock_text`

文件带日期时，把分析时刻写成钟表时间文字（日期参照加文件内时间）。

```python
clock_text(span: FileSpan, time_ns: int) -> str | None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`span`|[FileSpan](chronaxis.results.file_spans.md#api-FileSpan)|是|无|位置或关键字。span为所在文件|
|`time_ns`|int|是|无|位置或关键字。time_ns为分析时刻。|

### 返回说明

例如'2026-07-03 04:02:22.152'；文件没有日期或取不到文件内时间时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/results/file_spans.py:137`](../../../src/chronaxis/results/file_spans.py#L137)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-126"></a>
### 第126行匿名函数

```python
lambda item: item.last_ns
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-128"></a>
### 第128行匿名函数

```python
lambda item: item.first_ns
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
