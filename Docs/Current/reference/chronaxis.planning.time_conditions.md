# `chronaxis.planning.time_conditions`

检查规则条件里的时间比较与它们的来源（TIME-COND-01/A1），不读取任何文件。

输入: 已编译的规则条件（含time_compare节点）、规则原配置、声明绑定与已解析的来源。
处理:
    1. 保留名：信号、派生量、时间序列变换不能叫time、elapsed、time_of_day（require_not_time_name）。
    2. 时间按哪个来源的记录时间换算（rule_time_source）：写了time_source用它；没写时，条件里的信号都来自
       同一个来源就用它，条件里只有时间而配置只有一个来源也用它；其余情况要求写time_source。
       规则没有时间比较却写了time_source时报错，避免写了不起作用。
    3. 常量与来源的关系（_check_constant）：与can convert --range相同的写法规则与报错——ASC、BLF写带日期的
       日期时间（不写时区）、“文件名@秒数”（文件须是这个来源的输入）或只有一个输入文件时的秒数；原始报文CSV
       按时间列的写法。信号表与内存来源按时间设置分（B4）：绝对时间（time.time_type: absolute）时time写带日期的
       日期时间（常量写时区，或按来源的time.timezone），time_of_day要来源写固定时区；相对时间没有日期，只能用elapsed。
输出: 规则实际采用的来源名（没有时间比较时为None），记进RulePlan.time_source。
约束: 只看配置声明与文件路径，不打开文件；ASC有没有日期行、各文件第一条报文的时刻在运行开始时核对（execution.time_cuts）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`conversion_moment`](#api-conversion_moment)|validate、explain与run说明里“什么时候换算成分析时间”的用词（TIME-COND-01/B4）。|
|[`require_not_time_name`](#api-require_not_time_name)|名字不能是三个时间名之一。|
|[`rule_time_source`](#api-rule_time_source)|确定一条规则的时间按哪个来源换算，并核对条件里每个时间常量与这个来源相符。|
|[`_inferred_source`](#api-_inferred_source)|没写time_source时，按条件里的信号所在来源确定。|
|[`_file_entries`](#api-_file_entries)|列出来源的输入文件（不打开文件）。|
|[`_check_constant`](#api-_check_constant)|核对一个时间常量与来源相符（与--range相同的规则与报错文字）。|
|[`_check_records_constant`](#api-_check_records_constant)|核对信号表、内存来源的time、time_of_day常量（TIME-COND-01/B4）。|
|[`_check_csv_constant`](#api-_check_csv_constant)|核对原始报文CSV来源的时间常量（与--range的_csv_bound相同的规则与报错文字）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.time_conditions import TIME_NAMES, time_comparisons
from .checks import PlanValidationError, text_at
```

</details>

<a id="api-conversion_moment"></a>
## `conversion_moment`

validate、explain与run说明里“什么时候换算成分析时间”的用词（TIME-COND-01/B4）。

```python
conversion_moment(sources: tuple, name: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sources`|tuple|是|无|位置或关键字。计划的SourcePlan序列；name (str): 规则的time_source。|
|`name`|str|是|无|位置或关键字。name (str): 规则的time_source。|

### 返回说明

CAN文件来源为'when the files are opened'（读各文件第一条报文才知道）；信号表与内存来源为'when the run starts'（按来源的时间设置或第一条记录换算，没有要打开的文件）。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/planning/time_conditions.py:26`](../../../src/chronaxis/planning/time_conditions.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-require_not_time_name"></a>
## `require_not_time_name`

名字不能是三个时间名之一。

```python
require_not_time_name(name: str, path: str, what: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。已检查过写法的名字；path (str): 报错位置；what (str): 名字属于什么，例如'signal'、'derived item'。|
|`path`|str|是|无|位置或关键字。path (str): 报错位置|
|`what`|str|是|无|位置或关键字。what (str): 名字属于什么，例如'signal'、'derived item'。|

### 返回说明

None。

### 异常说明

PlanValidationError为名字是time、elapsed或time_of_day。

返回类型：None。

源码：[`src/chronaxis/planning/time_conditions.py:37`](../../../src/chronaxis/planning/time_conditions.py#L37)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-rule_time_source"></a>
## `rule_time_source`

确定一条规则的时间按哪个来源换算，并核对条件里每个时间常量与这个来源相符。

```python
rule_time_source(raw: dict, path: str, fields: tuple, bindings: 'DeclarationBindings', sources: tuple) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。已检查键的规则原配置；path (str): 规则位置，例如$.rules[0]；|
|`path`|str|是|无|位置或关键字。path (str): 规则位置，例如$.rules[0]|
|`fields`|tuple|是|无|位置或关键字。规则的条件，((配置字段名, StaticExpression), ...)，例如(('condition', 条件),)；|
|`bindings`|DeclarationBindings|是|无|位置或关键字。当前计划的名称与来源声明；sources (tuple): 已解析的SourcePlan序列。|
|`sources`|tuple|是|无|位置或关键字。sources (tuple): 已解析的SourcePlan序列。|

### 返回说明

来源名；规则没有时间比较时为None。

### 异常说明

PlanValidationError为没有时间比较却写了time_source、time_source不是已定义的来源、需要写time_source却没写、或常量与来源不符（写法、文件名、来源种类）。

返回类型：str &#124; None。

源码：[`src/chronaxis/planning/time_conditions.py:49`](../../../src/chronaxis/planning/time_conditions.py#L49)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_inferred_source"></a>
## `_inferred_source`

没写time_source时，按条件里的信号所在来源确定。

```python
_inferred_source(dependencies: tuple, bindings: 'DeclarationBindings', names: tuple, path: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dependencies`|tuple|是|无|位置或关键字。规则全部条件展开后的信号名；bindings (DeclarationBindings): 名称与来源声明；|
|`bindings`|DeclarationBindings|是|无|位置或关键字。bindings (DeclarationBindings): 名称与来源声明|
|`names`|tuple|是|无|位置或关键字。全部来源名（声明顺序）；path (str): 规则位置。|
|`path`|str|是|无|位置或关键字。path (str): 规则位置。|

### 返回说明

来源名。

### 异常说明

PlanValidationError为条件里的信号来自几个来源，或条件里只有时间而配置有几个来源。

返回类型：str。

源码：[`src/chronaxis/planning/time_conditions.py:83`](../../../src/chronaxis/planning/time_conditions.py#L83)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_file_entries"></a>
## `_file_entries`

列出来源的输入文件（不打开文件）。

```python
_file_entries(source: 'SourcePlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。已解析的来源。|

### 返回说明

((路径, 种类'asc'、'blf'、'mdf'或'csv', CSV的时间声明或None), ...)；信号表与内存来源为空元组。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/planning/time_conditions.py:109`](../../../src/chronaxis/planning/time_conditions.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_constant"></a>
## `_check_constant`

核对一个时间常量与来源相符（与--range相同的规则与报错文字）。

```python
_check_constant(comparison: 'TimeComparison', source: 'SourcePlan', where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|TimeComparison|是|无|位置或关键字。时间比较；source (SourcePlan): 规则采用的来源；where (str): 条件字段位置（报错用）。|
|`source`|SourcePlan|是|无|位置或关键字。source (SourcePlan): 规则采用的来源|
|`where`|str|是|无|位置或关键字。where (str): 条件字段位置（报错用）。|

### 返回说明

None。

### 异常说明

PlanValidationError为写法与来源记录时间的方式不符（含相对时间的信号表、内存来源比较time、time_of_day）、文件不是这个来源的输入。

返回类型：None。

源码：[`src/chronaxis/planning/time_conditions.py:128`](../../../src/chronaxis/planning/time_conditions.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_records_constant"></a>
## `_check_records_constant`

核对信号表、内存来源的time、time_of_day常量（TIME-COND-01/B4）。

```python
_check_records_constant(comparison: 'TimeComparison', source: 'SourcePlan', where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|TimeComparison|是|无|位置或关键字。time或time_of_day的比较；source (SourcePlan): 信号表或内存来源；where (str): 报错位置。|
|`source`|SourcePlan|是|无|位置或关键字。source (SourcePlan): 信号表或内存来源|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为来源是相对时间（没有日期）；time只写时刻、写“文件名@秒数”或只写秒数；日期时间常量没有时区、来源也没写time.timezone；time_of_day遇到来源没写time.timezone，或写的是地区名（偏移随季节变化）。规则: 绝对时间时记录的时间就是UTC时刻；常量写了时区以常量为准，没写按来源的time.timezone；time_of_day按来源的time.timezone取当地时刻，须是固定时区。与--range相同，日期时间也可以写12小时制。

返回类型：None。

源码：[`src/chronaxis/planning/time_conditions.py:177`](../../../src/chronaxis/planning/time_conditions.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_csv_constant"></a>
## `_check_csv_constant`

核对原始报文CSV来源的时间常量（与--range的_csv_bound相同的规则与报错文字）。

```python
_check_csv_constant(comparison: 'TimeComparison', source: 'SourcePlan', clock: 'CSVTimeSpec', where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`comparison`|TimeComparison|是|无|位置或关键字。时间比较；source (SourcePlan): 来源；clock (CSVTimeSpec): 时间列的声明；where (str): 报错位置。|
|`source`|SourcePlan|是|无|位置或关键字。source (SourcePlan): 来源|
|`clock`|CSVTimeSpec|是|无|位置或关键字。clock (CSVTimeSpec): 时间列的声明|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为写法与时间列不符，或ISO时间列没有时区却要比较日期时间或时刻。

返回类型：None。

源码：[`src/chronaxis/planning/time_conditions.py:221`](../../../src/chronaxis/planning/time_conditions.py#L221)（行号对应 Chronaxis 0.7.0 源码）。
