# `chronaxis.planning.text_inputs`

把ASC或原始报文CSV来源配置转换成读取规格，明确文件顺序、时间格式、偏移和DBC通道；不会自动猜日期或格式。见[文本输入](../text-inputs.md)。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANCSVLayout](chronaxis.sources.raw_csv_layout.md#api-CANCSVLayout)、[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)、[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[CSVTimeSpec](chronaxis.sources.raw_csv.md#api-CSVTimeSpec)、[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[SourcePlan](chronaxis.planning.models.md#api-SourcePlan)、[TimeType](chronaxis.core.types.md#api-TimeType)、[TimebaseSpec](chronaxis.core.models.md#api-TimebaseSpec)

## 对象导航

|对象|用途|
|---|---|
|[`_declared_files`](#api-_declared_files)|各种文件来源共有的部分：来源名、时间设置、文件与逐文件的偏移、开始时刻。|
|[`parse_mdf_source`](#api-parse_mdf_source)|测量信号来源（signal_mdf）。|
|[`parse_text_source`](#api-parse_text_source)|建立一个明确的新文本CAN来源。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from hashlib import sha256
from pathlib import Path
from ..core.models import TimebaseSpec
from ..core.types import TimeType
from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.frame_kinds import LOG_SUFFIXES, path_kind
from ..sources.mdf_spec import MDFSignalSpec, MDFSpec
from ..sources.raw_csv import CANCSVSpec, CSVTimeSpec
from ..sources.raw_csv_layout import CANCSVLayout
from ..sources.text_can_spec import CANTextSpec
from ..timebase.conversion import checked_add_ns
from .checks import PlanValidationError, absolute_path, array_at, canonical, choice_at, coordinate_at, file_merge_at, duration_at, fixed_zone_minutes, metadata_at, model_at, object_at, text_at, timezone_at
from .models import SourcePlan
```

</details>

<a id="api-_declared_files"></a>
## `_declared_files`

各种文件来源共有的部分：来源名、时间设置、文件与逐文件的偏移、开始时刻。

```python
_declared_files(raw: dict, base: 'Path', path: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。已核对键的来源配置；base (Path): 配置文件目录；path (str): 报错位置。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。base (Path): 配置文件目录|
|`path`|str|是|无|位置或关键字。path (str): 报错位置。|

### 返回说明

(来源名, time原文, 时间种类, 单位, TimebaseSpec, 时区分钟数或None, 路径, 逐文件偏移, 加上来源偏移后的逐文件平移, 逐文件开始时刻)。

### 异常说明

PlanValidationError；不读文件。

返回类型：tuple。

源码：[`src/chronaxis/planning/text_inputs.py:26`](../../../src/chronaxis/planning/text_inputs.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_mdf_source"></a>
## `parse_mdf_source`

测量信号来源（signal_mdf）。

```python
parse_mdf_source(raw: dict, base: 'Path', path: str) -> 'SourcePlan'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。来源配置；base (Path): 配置文件目录；path (str): 报错位置。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。base (Path): 配置文件目录|
|`path`|str|是|无|位置或关键字。path (str): 报错位置。|

### 返回说明

SourcePlan。

### 异常说明

PlanValidationError；不读文件。

返回类型：[SourcePlan](chronaxis.planning.models.md#api-SourcePlan)。

源码：[`src/chronaxis/planning/text_inputs.py:67`](../../../src/chronaxis/planning/text_inputs.py#L67)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_text_source"></a>
## `parse_text_source`

建立一个明确的新文本CAN来源。

```python
parse_text_source(raw, base, path, *, bit_channel: 'int | None'=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict[str, object]|是|无|位置或关键字。原始can_asc或raw_can_csv来源配置，字段说明见[文本CAN输入](../text-inputs.md)。|
|`base`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。当前配置文件所在目录，来源中的相对路径以此为基准。|
|`path`|str|是|无|位置或关键字。来源对象在JSON中的位置，用于错误提示，例如$.sources[0]。|
|`bit_channel`|int &#124; None|否|None|仅关键字。来源没有dbc_by_channel时，由它的位段信号（BIT-SIGNAL-01）给出的0基解码通道；没有时为None。|

### 返回说明

SourcePlan。

### 异常说明

PlanValidationError定位配置问题；不发生原始输入I/O。

源码：[`src/chronaxis/planning/text_inputs.py:79`](../../../src/chronaxis/planning/text_inputs.py#L79)（行号对应 Chronaxis 0.7.0 源码）。
