# `chronaxis.planning.export_options`

把JSON中的signal_csv/can_frames选项转换成输出规格，检查信号、来源和窗口引用；只检查配置，不读日志或DBC。全部填写方式见[导出](../exports.md)。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)、[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec)、[FrameRebuildRule](chronaxis.results.frame_patch.md#api-FrameRebuildRule)、[HTMLReportOptions](chronaxis.planning.models.md#api-HTMLReportOptions)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[SignalCSVExportSpec](chronaxis.results.signal_exports.md#api-SignalCSVExportSpec)、[SignalDType](chronaxis.core.types.md#api-SignalDType)、[SignalGridSpec](chronaxis.results.signal_grid.md#api-SignalGridSpec)

## 对象导航

|对象|用途|
|---|---|
|[`SignalCSVOutput`](#api-SignalCSVOutput)|保存信号导出（signal_csv或signal_mf4）的规格及范围，不拥有运行时历史或文件。|
|[`SignalCSVOutput.__post_init__`](#api-SignalCSVOutput-__post_init__)|校验冻结声明，带有明确类型的构造同样受约束。|
|[`CANFramesOutput`](#api-CANFramesOutput)|保存一个来源的原始/重建帧输出规格，与信号表的网格和开关独立。|
|[`CANFramesOutput.__post_init__`](#api-CANFramesOutput-__post_init__)|校验来源、独立规格和重建规则。|
|[`_typed_scope`](#api-_typed_scope)|核带有明确类型的范围与窗口配对。|
|[`signal_outputs`](#api-signal_outputs)|本次要写的信号导出。|
|[`require_export_options`](#api-require_export_options)|核带有明确类型的选项引用当前来源/信号/窗口，不读DBC。|
|[`check_frame_names`](#api-check_frame_names)|在计划阶段核对报文导出的文件名（FRAME-CONVERT-01），不等读完文件才失败。|
|[`source_file_paths`](#api-source_file_paths)|取出一个CAN来源按配置先后展开后的各个文件路径，供分开写出时命名。|
|[`_scope`](#api-_scope)|核会话或单个显式窗口引用。|
|[`_grid`](#api-_grid)|解析显式单位的全局网格。|
|[`_signal_grid_driver`](#api-_signal_grid_driver)|同一信号网格使用一个明确DBC周期；多报文不能擅自选最快周期。|
|[`parse_signal_output`](#api-parse_signal_output)|核显式信号选择及连续量分类。|
|[`parse_report_output`](#api-parse_report_output)|核outputs.html_report：true、false，或写成一段说明报告里的曲线怎样画（HTML-REPORT-01/E5）。|
|[`_require_frame_direction`](#api-_require_frame_direction)|只有原帧导出/重建需要收发方向；分析可保留未知方向。|
|[`_blf_only`](#api-_blf_only)|判断来源是否只含BLF文件。|
|[`parse_frame_output`](#api-parse_frame_output)|核帧来源、日期、可选重建规则与按信号改写。|
|[`_frame_edits`](#api-_frame_edits)|核对分析配置里的按信号改写（CAN-TOOLS-03/C2）。|
|[`_frame_edits.value`](#api-_frame_edits-value)|把from写的名字编译成与规则、计算项相同的表达式，并核对它的来源与导出报文的来源有共同的时间基准。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from ..core.types import SignalDType
from ..results.signal_exports import SignalCSVExportSpec
from ..results.signal_grid import SignalGridSpec
from ..results.frame_exports import FrameExportSpec, split_output_names
from ..results.frame_names import FORMATS, HINT, fill_name, name_template
from ..results.frame_rebuild import FrameGridSpec
from ..results.frame_patch import FrameRebuildRule
from .checks import PlanValidationError, array_at, choice_at, coordinate_at, duration_at, fixed_zone_minutes, model_at, object_at, text_at
from ..core.validation import require_identifier
from ..sources.frame_kinds import CAN_SOURCES
```

</details>

<a id="api-SignalCSVOutput"></a>
## `SignalCSVOutput`

保存信号导出（signal_csv或signal_mf4）的规格及范围，不拥有运行时历史或文件。

```python
class SignalCSVOutput
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[SignalCSVExportSpec](chronaxis.results.signal_exports.md#api-SignalCSVExportSpec)|是|无|SignalCSVExportSpec，包含导出的原信号别名及可选SignalGridSpec。|
|`scope`|str|否|'session'|`"session"`导出本次分析范围；`"segments"`按某个窗口生成的每个片段分别导出。|
|`window`|str &#124; None|否|None|已有窗口的id，例如 `"context"`。scope为session时省略或填null，不填写窗口名。|
|`period_driver`|str &#124; None|否|None|仅DBC信号网格，已解析的原始报文别名。|

源码：[`src/chronaxis/planning/export_options.py:23`](../../../src/chronaxis/planning/export_options.py#L23)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalCSVOutput-__post_init__"></a>
### `SignalCSVOutput.__post_init__`

校验冻结声明，带有明确类型的构造同样受约束。

```python
SignalCSVOutput.__post_init__()
```

参数：无显式参数。


#### 参数说明

字段。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

类型/范围错。

本函数直接报告的具体错误：

- `TypeError`：`signal_csv needs a SignalCSVExportSpec`

源码：[`src/chronaxis/planning/export_options.py:31`](../../../src/chronaxis/planning/export_options.py#L31)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFramesOutput"></a>
## `CANFramesOutput`

保存一个来源的原始/重建帧输出规格，与信号表的网格和开关独立。

```python
class CANFramesOutput
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|本计划CAN来源名，如bus；不能填写信号CSV来源。|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|FrameExportSpec，描述写出的格式（ASC、BLF、MF4或CSV）、原时间解释和日期。|
|`scope`|str|否|'session'|`"session"`导出本次分析范围；`"segments"`按某个窗口生成的每个片段分别导出。|
|`window`|str &#124; None|否|None|已有窗口的id，例如 `"context"`。scope为session时省略或填null，不填写窗口名。|
|`resampling`|[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec) &#124; None|否|None|可选FrameGridSpec；None保留原始采样，不创建网格帧。|
|`rules`|tuple[[FrameRebuildRule](chronaxis.results.frame_patch.md#api-FrameRebuildRule), ...]|否|()|FrameRebuildRule元组；每项声明报文身份、连续字段和禁止修改的字段。|
|`edits`|tuple|否|()|按信号改写（CAN-TOOLS-03/C2）：results.frame_edit.EditRequest元组，按列出的先后；没写时为空元组。|
|`fix_counter_checksum`|bool &#124; None|否|None|计数器与校验码校正的开关（C3）；没写时为None。|
|`protection`|object|否|None|打开校正时为results.frame_protection.ProtectionSet（各报文的计数器、校验码与算法）；没打开时为None。|

源码：[`src/chronaxis/planning/export_options.py:44`](../../../src/chronaxis/planning/export_options.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CANFramesOutput-__post_init__"></a>
### `CANFramesOutput.__post_init__`

校验来源、独立规格和重建规则。

```python
CANFramesOutput.__post_init__()
```

参数：无显式参数。


#### 参数说明

字段。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

类型/范围错。

本函数直接报告的具体错误：

- `TypeError`：`can_frames needs a frozen frame spec and an optional grid` - `TypeError`：`rebuild rules must be a finite tuple of FrameRebuildRule` - `ValueError`：`rebuild rules need resampling to be on` - `ValueError`：`duplicate rebuild rules, or no rule that can run`

源码：[`src/chronaxis/planning/export_options.py:57`](../../../src/chronaxis/planning/export_options.py#L57)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_typed_scope"></a>
## `_typed_scope`

核带有明确类型的范围与窗口配对。

```python
_typed_scope(scope, window, *, allow_all=False)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`scope`|str|是|无|位置或关键字。"session"导出会话范围，"segments"逐个导出指定窗口产生的片段。|
|`window`|str|是|无|位置或关键字。segments时必须是有效窗口ID；session时必须为None。|
|`allow_all`|bool|否|False|仅关键字。是否允许segments省略具体窗口以导出全部窗口片段；不是新增scope=all选项，session含义不变。|

### 返回说明

返回None，不返回额外的计算值。

### 异常说明

不支持或组合错误。

本函数直接报告的具体错误：

- `ValueError`：`Invalid export range`

源码：[`src/chronaxis/planning/export_options.py:75`](../../../src/chronaxis/planning/export_options.py#L75)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-signal_outputs"></a>
## `signal_outputs`

本次要写的信号导出。

```python
signal_outputs(outputs: 'OutputPlan') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`outputs`|OutputPlan|是|无|位置或关键字。输出声明。|

### 返回说明

(名字, SignalCSVOutput)的元组，名字为signal_csv或signal_mf4；没有时为空。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/planning/export_options.py:84`](../../../src/chronaxis/planning/export_options.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-require_export_options"></a>
## `require_export_options`

核带有明确类型的选项引用当前来源/信号/窗口，不读DBC。

```python
require_export_options(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已构造的AnalysisPlan；核对其中导出的来源、信号、窗口及数值类型，不读输入文件。|

### 返回说明

返回None，不返回额外的计算值。

### 异常说明

声明或引用错误。

本函数直接报告的具体错误：

- `ValueError`：`the export window is not defined in this plan` - `ValueError`：`the exported signal is not defined in this plan` - `ValueError`：`state and enum signals cannot be linearly interpolated` - `ValueError`：`frame export needs a CAN source of this plan` - `ValueError`：`the rebuilt frame channel differs from the source`

源码：[`src/chronaxis/planning/export_options.py:89`](../../../src/chronaxis/planning/export_options.py#L89)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_frame_names"></a>
## `check_frame_names`

在计划阶段核对报文导出的文件名（FRAME-CONVERT-01），不等读完文件才失败。

```python
check_frame_names(spec: FrameExportSpec, source: 'SourcePlan', scope: str, windows: 'Iterable') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|位置或关键字。写出规格，name为用户给的名字。|
|`source`|SourcePlan|是|无|位置或关键字。被导出的CAN来源。|
|`scope`|str|是|无|位置或关键字。'session'整会话或'segments'按窗口片段。|
|`windows`|Iterable|是|无|位置或关键字。计划里的窗口（WindowPlan或窗口名文字），按窗口导出时用来试填{window}。|

### 返回说明

None。

### 异常说明

ValueError为没有名字；名字不合frame_names.name_template的规则（整会话不能用{window}、{n}，合成一个文件不能用{source}，多个源文件分开写出必须有{source}）；填入后过长、含不允许的字符或各源文件的名字重名。做法: 窗口名与片段号要到运行时才确定，这里用计划里最长的窗口名与“9999”试填，核对长度与字符；{range}只属于转换命令，这里不可用。

返回类型：None。

源码：[`src/chronaxis/planning/export_options.py:121`](../../../src/chronaxis/planning/export_options.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-source_file_paths"></a>
## `source_file_paths`

取出一个CAN来源按配置先后展开后的各个文件路径，供分开写出时命名。

```python
source_file_paths(source: 'SourcePlan') -> 'tuple[Path, ...]'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。source为CAN来源的SourcePlan（配置为CANTextSpec或LegacyCANSpec）。|

### 返回说明

Path元组。

### 异常说明

无；不读取文件。CANTextSpec的inputs是逐文件声明；显式can_blf的LegacyCANSpec用input_paths（只有一个文件时为它的path）。

返回类型：tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), ...]。

源码：[`src/chronaxis/planning/export_options.py:149`](../../../src/chronaxis/planning/export_options.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_scope"></a>
## `_scope`

核会话或单个显式窗口引用。

```python
_scope(raw, path, windows, *, allow_all=False)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict[str, object]|是|无|位置或关键字。导出配置对象，读取scope和window字段；完整填写方式见[导出](../exports.md)。|
|`path`|str|是|无|位置或关键字。该对象在JSON中的路径，例如$.outputs.signal_csv，用于准确定位错误。|
|`windows`|WindowPlan|是|无|位置或关键字。本计划的WindowPlan序列；只能引用其中已经定义的窗口。|
|`allow_all`|bool|否|False|仅关键字。是否允许segments省略具体窗口以导出全部窗口片段；不是新增scope=all选项，session含义不变。|

### 返回说明

(scope,window)。

### 异常说明

配置错。

源码：[`src/chronaxis/planning/export_options.py:163`](../../../src/chronaxis/planning/export_options.py#L163)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_grid"></a>
## `_grid`

解析显式单位的全局网格。

```python
_grid(raw, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict[str, object]|是|无|位置或关键字。重采样网格配置，含period、max_gap和可选origin；时长使用带单位字符串。|
|`path`|str|是|无|位置或关键字。网格配置在JSON中的路径，用于指出哪项时长或起点错误。|

### 返回说明

period/origin/max_gap整数ns。

### 异常说明

时间错。

源码：[`src/chronaxis/planning/export_options.py:177`](../../../src/chronaxis/planning/export_options.py#L177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_grid_driver"></a>
## `_signal_grid_driver`

同一信号网格使用一个明确DBC周期；多报文不能擅自选最快周期。

```python
_signal_grid_driver(definitions, sources, continuous, driver, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definitions`|Mapping[str, SignalDefinition]|是|无|位置或关键字。以信号别名为键的定义，提供来源、类型、单位和有效期；不会在这里重新加载DBC。|
|`sources`|Sequence[SourcePlan]|是|无|位置或关键字。当前计划的来源定义，用于检查绑定来源类型及原始报文定位；不在此函数打开输入。|
|`continuous`|bool|是|无|位置或关键字。是否按连续持有状态求值；False用于真实记录更新，不额外把边界当作新样本。|
|`driver`|str &#124; None|是|无|位置或关键字。推进该计算的原信号别名；None按实际更新组求值，固定/DBC模式使用已解析的唯一别名。|
|`path`|str|是|无|位置或关键字。配置中的字段路径，用于在错误中指出具体位置，例如intervals.default。|

### 返回说明

唯一原始别名。

### 异常说明

类型/格式/歧义。

源码：[`src/chronaxis/planning/export_options.py:184`](../../../src/chronaxis/planning/export_options.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_signal_output"></a>
## `parse_signal_output`

核显式信号选择及连续量分类。

```python
parse_signal_output(value, signals, windows, *, sources=(), name: str='signal_csv')
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|dict[str, object] &#124; None|是|无|位置或关键字。outputs.signal_csv配置；None表示不导出信号表，字段见[导出](../exports.md)。|
|`signals`|SignalPlan|是|无|位置或关键字。当前计划的SignalPlan序列，用于核对导出别名及数值类型。|
|`windows`|WindowPlan|是|无|位置或关键字。当前计划WindowPlan序列；segments范围只能引用其中的window_id。|
|`sources`|Sequence[SourcePlan]|否|()|仅关键字。当前计划的来源定义，用于检查绑定来源类型及原始报文定位；不在此函数打开输入。|
|`name`|str|否|'signal_csv'|仅关键字。name (str): signal_csv或signal_mf4。|

### 返回说明

SignalCSVOutput或None。

### 异常说明

定位配置错。

源码：[`src/chronaxis/planning/export_options.py:211`](../../../src/chronaxis/planning/export_options.py#L211)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_report_output"></a>
## `parse_report_output`

核outputs.html_report：true、false，或写成一段说明报告里的曲线怎样画（HTML-REPORT-01/E5）。

```python
parse_report_output(value: object, signals: tuple, derived: tuple, transforms: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里的原值；没有写时由调用方给True。|
|`signals`|tuple|是|无|位置或关键字。已编译的信号（SignalPlan）。|
|`derived`|tuple|是|无|位置或关键字。派生量定义（DerivedDefinition），只用来说明为什么不能画。|
|`transforms`|tuple|是|无|位置或关键字。信号处理（TemporalTransformPlan），同上。|

### 返回说明

(要不要写报告, HTMLReportOptions)；写成一段就是要写。

### 异常说明

PlanValidationError为写法不对，或extra_signals里的名字不是signals里定义的信号。

返回类型：tuple。

源码：[`src/chronaxis/planning/export_options.py:246`](../../../src/chronaxis/planning/export_options.py#L246)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_require_frame_direction"></a>
## `_require_frame_direction`

只有原帧导出/重建需要收发方向；分析可保留未知方向。

```python
_require_frame_direction(source)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。选定原帧导出来源，检查原始CSV是否提供报文方向所需声明。|

源码：[`src/chronaxis/planning/export_options.py:272`](../../../src/chronaxis/planning/export_options.py#L272)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_blf_only"></a>
## `_blf_only`

判断来源是否只含BLF文件。

```python
_blf_only(source: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|object|是|无|位置或关键字。source为SourcePlan。|

### 返回说明

bool。

### 异常说明

无；不读取文件。

返回类型：bool。

源码：[`src/chronaxis/planning/export_options.py:280`](../../../src/chronaxis/planning/export_options.py#L280)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_frame_output"></a>
## `parse_frame_output`

核帧来源、日期、可选重建规则与按信号改写。

```python
parse_frame_output(value, sources, windows, *, signals: tuple=(), rules: tuple=(), base: 'Path | None'=None, memory_budget_bytes: 'int | None'=None, bindings: 'DeclarationBindings | None'=None, derived: tuple=())
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|dict[str, object] &#124; None|是|无|位置或关键字。outputs.can_frames配置；None表示不导出CAN报文，字段见[导出](../exports.md)。|
|`sources`|SourcePlan|是|无|位置或关键字。当前计划SourcePlan序列，用于核对CAN来源名和通道。|
|`windows`|WindowPlan|是|无|位置或关键字。当前计划WindowPlan序列；segments范围只能引用其中的window_id。|
|`signals`|tuple|否|()|仅关键字。已编译的信号（SignalPlan），改写里写signal时用；rules (tuple): 已编译的规则，改写里写when时用；|
|`rules`|tuple|否|()|仅关键字。rules (tuple): 已编译的规则，改写里写when时用|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|仅关键字。取值文件（edits的table）相对路径的基准目录，None为当前目录；|
|`memory_budget_bytes`|int &#124; None|否|None|仅关键字。取值文件的点计入的内存额度，None为省略execution.memory_budget_bytes时的额度（CAN-TOOLS-04/D1）；|
|`bindings`|DeclarationBindings &#124; None|否|None|仅关键字。名称与来源的声明，改写里写from时用（CAN-TOOLS-04/D2）；derived (tuple): 派生量定义（DerivedDefinition），同上。|
|`derived`|tuple|否|()|仅关键字。derived (tuple): 派生量定义（DerivedDefinition），同上。|

### 返回说明

CANFramesOutput或None。

### 异常说明

定位配置错。

源码：[`src/chronaxis/planning/export_options.py:288`](../../../src/chronaxis/planning/export_options.py#L288)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_edits"></a>
## `_frame_edits`

核对分析配置里的按信号改写（CAN-TOOLS-03/C2）。

```python
_frame_edits(raw: dict, path: str, declared: 'SourcePlan', sources: tuple, signals: tuple, rules: tuple, windows: tuple, grid: 'FrameGridSpec | None', base: 'Path | None', memory_budget_bytes: 'int | None', bindings: 'DeclarationBindings | None'=None, derived: tuple=()) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。outputs.can_frames的原对象；path (str): 它的位置；declared (SourcePlan): 导出报文的来源；|
|`path`|str|是|无|位置或关键字。path (str): 它的位置|
|`declared`|SourcePlan|是|无|位置或关键字。declared (SourcePlan): 导出报文的来源|
|`sources`|tuple|是|无|位置或关键字。全部来源；signals (tuple): 已编译的信号；rules (tuple): 已编译的规则；windows (tuple): 窗口；|
|`signals`|tuple|是|无|位置或关键字。signals (tuple): 已编译的信号|
|`rules`|tuple|是|无|位置或关键字。rules (tuple): 已编译的规则|
|`windows`|tuple|是|无|位置或关键字。windows (tuple): 窗口|
|`grid`|[FrameGridSpec](chronaxis.results.frame_rebuild.md#api-FrameGridSpec) &#124; None|是|无|位置或关键字。报文重采样的设置；base (Path &#124; None): 取值文件相对路径的基准目录；|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|是|无|位置或关键字。base (Path &#124; None): 取值文件相对路径的基准目录|
|`memory_budget_bytes`|int &#124; None|是|无|位置或关键字。取值文件的点计入的内存额度，None为省略时的额度；|
|`bindings`|DeclarationBindings &#124; None|否|None|位置或关键字。名称与来源的声明；derived (tuple): 派生量定义（DerivedDefinition）。两者供from编译名字（CAN-TOOLS-04/D2）。|
|`derived`|tuple|否|()|位置或关键字。derived (tuple): 派生量定义（DerivedDefinition）。两者供from编译名字（CAN-TOOLS-04/D2）。|

### 返回说明

(EditRequest元组, fix_counter_checksum或None, results.frame_protection.ProtectionSet或None)；没写edits时为((), None, None)；没打开校正时第三项为None。

### 异常说明

PlanValidationError为没写edits却写了fix_counter_checksum或protection、与resampling同写、DBC读不了、改写的写法不对（见results.frame_edit.read_edits）、校正的写法不对（见results.frame_protection.read_protection）。做法: 来源的DBC按计划编译的同一次加载取得（AnalysisPlan.from_dict期间同一份DBC只加载一次，AGENTS 8.4.2）。取值文件（table）是配置的一部分，在这里读；不读报文文件。

返回类型：tuple。

源码：[`src/chronaxis/planning/export_options.py:400`](../../../src/chronaxis/planning/export_options.py#L400)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_frame_edits-value"></a>
### `_frame_edits.value`

把from写的名字编译成与规则、计算项相同的表达式，并核对它的来源与导出报文的来源有共同的时间基准。

```python
_frame_edits.value(name: str, place: str) -> 'StaticExpression'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号或派生量的名字；place (str): from在配置里的位置。|
|`place`|str|是|无|位置或关键字。place (str): from在配置里的位置。|

#### 返回说明

StaticExpression。

#### 异常说明

PlanValidationError为表达式不合法，或两个来源的时间对不上（没有共同起点，也不都是绝对时间）。信号按它自己的单位取值：不写单位时表达式会先换成规范单位（km/h换成m/s），再换回来平白多出舍入误差。派生量照它自己的声明。

返回类型：StaticExpression。

源码：[`src/chronaxis/planning/export_options.py:443`](../../../src/chronaxis/planning/export_options.py#L443)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-392"></a>
### 第392行匿名函数

```python
lambda ranges: any((low <= rule.frame_id <= high for low, high in ranges))
```

|参数|含义|返回/异常|
|---|---|---|
|`ranges`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
