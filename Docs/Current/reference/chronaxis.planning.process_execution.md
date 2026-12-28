# `chronaxis.planning.process_execution`

静态检查单会话文件读取并行的支持范围，不打开日志或DBC。

进程数与文件归并分别检查，明确拒绝未接入的来源及嵌套并行。
只声明执行上限，不能凭校验成功证明文件内部有序或实际使用了多个进程。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`process_execution_errors`](#api-process_execution_errors)|核有效计划的进程与归并声明。|
|[`_file_count`](#api-_file_count)|一个来源的文件数。|
|[`_point_workers`](#api-_point_workers)|判断计划是否会先走time_order组点并行（该路径单进程也用文件工作进程和暂存）。|
|[`source_execution_facts`](#api-source_execution_facts)|解释文件组织与读取进程上限。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..sources.frame_kinds import CAN_LOG_SOURCES
```

</details>

<a id="api-process_execution_errors"></a>
## `process_execution_errors`

核有效计划的进程与归并声明。

```python
process_execution_errors(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次已应用API/CLI覆盖的有效执行视图；只查声明，不读取业务输入或启动工作进程。|

### 返回说明

错误tuple。

### 异常说明

无输入IO。

源码：[`src/chronaxis/planning/process_execution.py:12`](../../../src/chronaxis/planning/process_execution.py#L12)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_count"></a>
## `_file_count`

一个来源的文件数。

```python
_file_count(config: object) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|object|是|无|位置或关键字。来源声明。|

### 返回说明

int；没有文件列表的来源为1。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/planning/process_execution.py:49`](../../../src/chronaxis/planning/process_execution.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_point_workers"></a>
## `_point_workers`

判断计划是否会先走time_order组点并行（该路径单进程也用文件工作进程和暂存）。

```python
_point_workers(plan: 'AnalysisPlan') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan为有效计划。|

### 返回说明

bool；原后端为auto且组点并行的静态条件成立时为True。

### 异常说明

无；后端不可用时按False处理，由原计划校验报错。运行时若组点并行的准备阶段不适用，会退回普通路径；这里只给静态声明。原帧导出走直接导出时，运行按去掉原帧导出的计划做分析（导出在读取结束后另读文件写出），这里也按那份计划判断；否则带原帧导出的纯BLF时间归并计划会被声明成“不建读取进程、不写归并暂存”，与实际运行不符。

返回类型：bool。

源码：[`src/chronaxis/planning/process_execution.py:57`](../../../src/chronaxis/planning/process_execution.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-source_execution_facts"></a>
## `source_execution_facts`

解释文件组织与读取进程上限。

```python
source_execution_facts(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次已应用API/CLI覆盖的有效执行视图；只查声明，不读取业务输入或启动工作进程。|

### 返回说明

有限dict元组。

### 异常说明

无；不读输入。

源码：[`src/chronaxis/planning/process_execution.py:87`](../../../src/chronaxis/planning/process_execution.py#L87)（行号对应 Chronaxis 0.7.0 源码）。
