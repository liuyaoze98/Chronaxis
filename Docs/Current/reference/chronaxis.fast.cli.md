# `chronaxis.fast.cli`

fast单会话及独立批量命令的JSON响应；静态命令不读取报文文件。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B1：run与batch在原字段之外直接给出本次文件路径、各计算项数值
和各任务结果，数值取自刚写入结果表的同一批行，不回读输入或另算。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`execute`](#api-execute)|参数为 CLI 已解析的配置路径和动作。成功返回 0，配置或执行失败返回非零。|
|[`_published`](#api-_published)|列出fast单会话本次发布的结果表和清单绝对路径。|
|[`_plain_row`](#api-_plain_row)|把fast结果行限定为结果表的五个字段，供摘要输出。|
|[`_job_summaries`](#api-_job_summaries)|按报告顺序列出前limit个任务的状态、结果位置和（如有）结果行。|
|[`_batch`](#api-_batch)|执行一份独立文件清单。CLI 保留实际报告位置，失败和取消返回非零。|
|[`_print_batch`](#api-_print_batch)|打印fast batch的结束摘要（CAN-TOOLS-01/D3）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from pathlib import Path
from .can_io import _prepare
from .config import compile_config
from .run import run_prepared
from ..planning.checks import PlanValidationError
```

</details>

<a id="api-execute"></a>
## `execute`

参数为 CLI 已解析的配置路径和动作。成功返回 0，配置或执行失败返回非零。

```python
execute(args)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`args`|argparse.Namespace|是|无|位置或关键字。命令行解析出的 fast 操作、配置路径、输出和总量选项。|

源码：[`src/chronaxis/fast/cli.py:20`](../../../src/chronaxis/fast/cli.py#L20)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_published"></a>
## `_published`

列出fast单会话本次发布的结果表和清单绝对路径。

```python
_published(manifest_path: str | Path) -> list[str]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`manifest_path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。manifest_path为run_prepared返回的清单Path。|

### 返回说明

[结果表路径..., 清单路径]文本列表；清单不可读时只列清单路径。

### 异常说明

无主动异常；结果已发布，读取失败不改变本次运行的成功状态。

返回类型：list[str]。

源码：[`src/chronaxis/fast/cli.py:69`](../../../src/chronaxis/fast/cli.py#L69)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_plain_row"></a>
## `_plain_row`

把fast结果行限定为结果表的五个字段，供摘要输出。

```python
_plain_row(row: dict) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|dict|是|无|位置或关键字。row为结果行dict。|

### 返回说明

新dict。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/fast/cli.py:86`](../../../src/chronaxis/fast/cli.py#L86)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_job_summaries"></a>
## `_job_summaries`

按报告顺序列出前limit个任务的状态、结果位置和（如有）结果行。

```python
_job_summaries(data: dict, rows: dict, limit: int=JOB_LIMIT) -> tuple[list[dict], bool]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|dict|是|无|位置或关键字。data为批量报告JSON|
|`rows`|dict|是|无|位置或关键字。rows为job_id到结果行的映射，未完成任务为None|
|`limit`|int|否|JOB_LIMIT|位置或关键字。limit为正整数。|

### 返回说明

(任务摘要列表, 是否还有更多任务)。

### 异常说明

无主动异常。

返回类型：tuple[list[dict], bool]。

源码：[`src/chronaxis/fast/cli.py:91`](../../../src/chronaxis/fast/cli.py#L91)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_batch"></a>
## `_batch`

执行一份独立文件清单。CLI 保留实际报告位置，失败和取消返回非零。

```python
_batch(args)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`args`|argparse.Namespace|是|无|位置或关键字。命令行解析出的 fast 操作、配置路径、输出和总量选项。|

源码：[`src/chronaxis/fast/cli.py:108`](../../../src/chronaxis/fast/cli.py#L108)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_print_batch"></a>
## `_print_batch`

打印fast batch的结束摘要（CAN-TOOLS-01/D3）。

```python
_print_batch(response: dict, args: 'argparse.Namespace') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`response`|dict|是|无|位置或关键字。原来的一行JSON内容；args (argparse.Namespace): 命令行参数，format为text时打印文本。|
|`args`|argparse.Namespace|是|无|位置或关键字。args (argparse.Namespace): 命令行参数，format为text时打印文本。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/fast/cli.py:135`](../../../src/chronaxis/fast/cli.py#L135)（行号对应 Chronaxis 0.6.0 源码）。
