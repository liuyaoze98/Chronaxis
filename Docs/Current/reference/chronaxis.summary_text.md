# `chronaxis.summary_text`

命令结束时给人看的文本摘要（CAN-TOOLS-01/D3，BL-08）：chronaxis run、fast run、fast batch、batch run共用。

2026-12-15 | [school] liuyaoze。用户定的原则：面向用户的内容不用JSON，写成文本，每行一项、每行不要太多，
英文标签用直白的单词或短语；给程序读的仍是--format json（内容与原来的一行JSON相同）。
输入: 各命令原来打印的JSON摘要字典（同一份内容，不另外读取文件）；输出: 多行文本。
写法: 标签对齐到同一列（results.readable_text.label_lines）；结果表行数与帧数千位分隔；结果表的前几行预览只在JSON里有，
    文本里写明去哪里看；程序给出的说明（衔接方式、DBC无效码、结果状态等）原样列在note、outcome行。
约束: 只排版，不读写文件、不改变数值。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_rows`](#api-_rows)|行数写成“3 rows”。|
|[`_value_rows`](#api-_value_rows)|把结果行（name、value、unit、status、reason）排成对齐的几行文字。|
|[`_plain_value`](#api-_plain_value)|把总计里的一项写成文字：带value与unit的对象写“数值 单位”，其余原样转文字。|
|[`run_text`](#api-run_text)|chronaxis run结束时的文本。|
|[`fast_run_text`](#api-fast_run_text)|chronaxis fast run结束时的文本：结果数值直接列出。|
|[`_job_lines`](#api-_job_lines)|批量任务逐项的几行：任务号与状态一行，下面是输入、结果、清单或错误。|
|[`fast_batch_text`](#api-fast_batch_text)|chronaxis fast batch结束时的文本。|
|[`batch_text`](#api-batch_text)|chronaxis batch run结束时的文本。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .results.readable_text import count_text, display_width, label_lines, pad
```

</details>

<a id="api-_rows"></a>
## `_rows`

行数写成“3 rows”。

```python
_rows(count: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`count`|int|是|无|位置或关键字。结果表的行数。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:17`](../../../src/chronaxis/summary_text.py#L17)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_value_rows"></a>
## `_value_rows`

把结果行（name、value、unit、status、reason）排成对齐的几行文字。

```python
_value_rows(rows: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|list|是|无|位置或关键字。结果行字典列表。|

### 返回说明

文字列表，每行“名称  数值 单位  (状态: 原因)”；状态为complete时不写。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/summary_text.py:25`](../../../src/chronaxis/summary_text.py#L25)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_plain_value"></a>
## `_plain_value`

把总计里的一项写成文字：带value与unit的对象写“数值 单位”，其余原样转文字。

```python
_plain_value(value: object) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。总计里的一项（含value、unit的字典，或其他值）。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:42`](../../../src/chronaxis/summary_text.py#L42)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-run_text"></a>
## `run_text`

chronaxis run结束时的文本。

```python
run_text(summary: dict, messages: list) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`summary`|dict|是|无|位置或关键字。原来打印的JSON摘要（status、output、manifest、row_counts、files、可选exports、file_merge_notes、 dbc_invalid_messages、state_text_messages、time_condition_messages、可选frame_edits、preview_error等）；messages (list): 各规则与计算状态的说明 （readable_format.outcome_messages），没有时为空列表。|
|`messages`|list|是|无|位置或关键字。messages (list): 各规则与计算状态的说明         （readable_format.outcome_messages），没有时为空列表。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:52`](../../../src/chronaxis/summary_text.py#L52)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-fast_run_text"></a>
## `fast_run_text`

chronaxis fast run结束时的文本：结果数值直接列出。

```python
fast_run_text(response: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`response`|dict|是|无|位置或关键字。原来打印的JSON（manifest_path、files、results）。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:96`](../../../src/chronaxis/summary_text.py#L96)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_job_lines"></a>
## `_job_lines`

批量任务逐项的几行：任务号与状态一行，下面是输入、结果、清单或错误。

```python
_job_lines(jobs: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`jobs`|list|是|无|位置或关键字。任务摘要字典（job_id、status、plan_path、input_identity、manifest_path、error_message、可选results）。|

### 返回说明

文字列表。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/summary_text.py:107`](../../../src/chronaxis/summary_text.py#L107)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-fast_batch_text"></a>
## `fast_batch_text`

chronaxis fast batch结束时的文本。

```python
fast_batch_text(response: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`response`|dict|是|无|位置或关键字。原来打印的JSON（status、report_path，成功时另有jobs、jobs_more、可选totals； 中途失败时另有error）。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:123`](../../../src/chronaxis/summary_text.py#L123)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-batch_text"></a>
## `batch_text`

chronaxis batch run结束时的文本。

```python
batch_text(summary: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`summary`|dict|是|无|位置或关键字。原来打印的JSON（status、counts、output、report、cleanup_pending、device_label、jobs、jobs_more）。|

### 返回说明

多行文本。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/summary_text.py:141`](../../../src/chronaxis/summary_text.py#L141)（行号对应 Chronaxis 0.6.0 源码）。
