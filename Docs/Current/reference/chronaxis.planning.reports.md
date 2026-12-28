# `chronaxis.planning.reports`

解释已构建计划的声明检查结果、计算依赖和当前能力限制。

输入为AnalysisPlan，validate_analysis_plan生成ValidationReport，explain_analysis_plan
生成ExplainReport，列出依赖节点、需要保留的历史时长和预算声明。
报告不重新读取CSV或DBC，不运行旧reader或数值内核。
valid与execution_ready表示当前声明使用已接入的公共执行路径；带有明确类型的计划被
替换为不支持的来源、算子或后端时会报告明确errors。静态可执行不证明来源
已读、真实字段已核实或峰值RAM一定满足预算。预算与历史需求不是实测结果。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)、[CANFramesOutput](chronaxis.planning.export_options.md#api-CANFramesOutput)、[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[DiagnosticPlan](chronaxis.planning.intervals.md#api-DiagnosticPlan)、[InputRequirements](chronaxis.planning.input_requirements.md#api-InputRequirements)、[IntervalPlan](chronaxis.planning.intervals.md#api-IntervalPlan)、[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec)、[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)、[MessageCalculationPlan](chronaxis.planning.models.md#api-MessageCalculationPlan)、[SignalCSVOutput](chronaxis.planning.export_options.md#api-SignalCSVOutput)、[SignalCSVSpec](chronaxis.sources.csv_spec.md#api-SignalCSVSpec)、[SourceSpec](chronaxis.core.models.md#api-SourceSpec)

## 对象导航

|对象|用途|
|---|---|
|[`ValidationReport`](#api-ValidationReport)|一次配置检查的报告。valid说明配置是否通过检查；execution_ready说明当前版本是否具备所需执行能力。文件、字段和DBC尚未读取时，会在报告中注明；这两个标志不代表实际数据已经验证或分析完成。|
|[`ExplainNode`](#api-ExplainNode)|保存单声明节点的实际依赖和预计执行层。|
|[`ExplainReport`](#api-ExplainReport)|保存计划依赖、历史需求和未执行的预算声明。|
|[`_window_available`](#api-_window_available)|核窗口是否引用当前支持的真实规则、锚点与合并路径。|
|[`_can_source_available`](#api-_can_source_available)|核一个带有明确类型的来源是否具有当前单BLF固定profile的声明能力。|
|[`_static_errors`](#api-_static_errors)|依据已构建带有明确类型的声明检查公共执行路径，不重新解析配置或输入。|
|[`_extension_backend_errors`](#api-_extension_backend_errors)|检查此次输出实际用到的宿主操作。|
|[`dbc_invalid_messages`](#api-dbc_invalid_messages)|列出DBC取值表无效码的自动判定结果，并提醒没有标出无效码的信号（FIX-INVALID-01/E1）。|
|[`state_text_messages`](#api-state_text_messages)|提醒“带引号的数字文字”实际选中的状态码（FIX-STATE-01）。|
|[`time_condition_messages`](#api-time_condition_messages)|说明规则条件里的时间比较与它们的执行方式（TIME-COND-01），validate、explain与run的摘要共用。|
|[`frame_edit_messages`](#api-frame_edit_messages)|列出原帧导出里的每条改写（CAN-TOOLS-03/C2），validate、explain与run的摘要共用。|
|[`time_source_errors`](#api-time_source_errors)|规则比较了elapsed、它的time_source是信号表或内存来源、这个来源却不会被读取时的错误（TIME-COND-01）。|
|[`validate_analysis_plan`](#api-validate_analysis_plan)|报告静态配置有效性及当前读取、执行和发布能力限制。|
|[`explain_analysis_plan`](#api-explain_analysis_plan)|列出计划依赖、各节点计算方式、历史需求和预算声明。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.moments import MOMENTS
from ..core.quantiles import SAMPLE_QUANTILES
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping
from .plan import AnalysisPlan
from .models import MessageCalculationPlan
from ..core.counts_v4 import COUNT_OPERATIONS, OBJECT_COUNTS
from .message_calculations import require_message_calculation
from .legacy_execution import require_can_decode_scope
from .input_requirements import InputRequirements, collect_input_requirements
from .sequences import sequence_dependencies
from .backend_selection import BACKENDS, select_backend
from .intervals import IntervalPlan, DiagnosticPlan, require_interval_declarations
from .export_options import require_export_options, SignalCSVOutput, CANFramesOutput
from ..core.models import SourceSpec
from ..sources.csv_spec import SignalCSVSpec
from ..sources.can_spec import LegacyCANSpec, can_field_from_key
from ..sources.mdf_spec import MDFSignalSpec
from ..sources.text_can_spec import CANTextSpec
from ..legacy.records import PROFILE_ID
from ..sources.frame_kinds import CAN_TEXT_SOURCES
```

</details>

<a id="api-ValidationReport"></a>
## `ValidationReport`

一次配置检查的报告。valid说明配置是否通过检查；execution_ready说明当前版本是否具备所需执行能力。文件、字段和DBC尚未读取时，会在报告中注明；这两个标志不代表实际数据已经验证或分析完成。

```python
class ValidationReport
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`valid`|bool|是|无|读取静态声明是否通过：True表示无静态错误，False时查看errors；不证明输入文件已读取。|
|`errors`|tuple[str, ...]|是|无|读取导致静态校验失败的原因元组；无错误为空元组。|
|`warnings`|tuple[str, ...]|是|无|读取未核实的来源信息或能力限制；空元组不代替真实数据验收。|
|`capability_status`|Mapping[str, str]|是|无|读取各能力名称到状态的映射：implemented已实现，partial部分支持，unavailable不可用，declared仅有声明。结合warnings判断当前计划限制。|
|`execution_ready`|bool|是|无|读取当前计划是否使用已接入公共执行路径：True可尝试运行，False应先解决errors；不保证文件存在或实际内存足够。|

源码：[`src/chronaxis/planning/reports.py:46`](../../../src/chronaxis/planning/reports.py#L46)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ExplainNode"></a>
## `ExplainNode`

保存单声明节点的实际依赖和预计执行层。

backend说明数值实现、状态驱动或尚未接入可运行流程；numpy路径包含内建逐点与批量数组，
不表示每个步骤都使用数组。

```python
class ExplainNode
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node_id`|str|是|无|读取被解释的派生量、规则、窗口、配对或计算ID，来自本计划声明。|
|`node_type`|str|是|无|读取节点类别，如derived、rule、window、sequence、calculation或message_calculation，用于定位相应配置章节。|
|`dependencies`|tuple[str, ...]|是|无|读取该节点展开后依赖的原始分析信号名称元组；不是CSV列名。|
|`unit`|str &#124; None|是|无|读取该节点适用的结果单位；没有单位时为None。|
|`backend`|str|是|无|读取该节点预计采用的计算方式：reference独立参考实现、numpy生产数值实现、state_driver状态计算或unavailable不可执行；numpy路径可使用逐点或数组计算，尚未运行。|

源码：[`src/chronaxis/planning/reports.py:60`](../../../src/chronaxis/planning/reports.py#L60)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ExplainReport"></a>
## `ExplainReport`

保存计划依赖、历史需求和未执行的预算声明。

validation沿用静态能力报告，plan_identity只识别配置和来源定位声明。
source_names保持来源顺序，nodes保存计算节点和展开的原信号依赖。
history_ns仅对实际普通样本依赖，按valid_for_ns和窗口pre取需要保留的时长；
显式all额外产生的诊断样本不计作结果需求，warnings单独说明其读取与核验范围。
budget原样报告资源限额。实例不保存运行状态，也不估算实测峰值内存。
input_requirements保存各来源实际选择的检查策略和时间范围；它是计划声明，
不能代替运行结果记录的实际检查计数和来源观测证明。

```python
class ExplainReport
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`validation`|[ValidationReport](chronaxis.planning.reports.md#api-ValidationReport)|是|无|读取同一计划的ValidationReport；先检查它的errors和warnings再判断是否可运行。|
|`plan_identity`|str|是|无|读取配置声明的身份摘要；不等于输入文件内容哈希。|
|`source_names`|tuple[str, ...]|是|无|读取sources中来源名称的元组，保持声明顺序。|
|`nodes`|tuple[[ExplainNode](chronaxis.planning.reports.md#api-ExplainNode), ...]|是|无|读取各依赖节点的ExplainNode元组；按node_id定位配置，再查看dependencies和backend。|
|`history_ns`|Mapping[str, int &#124; None]|是|无|读取每个信号预计需要保留的历史时长，单位纳秒；None表示仍需读取DBC周期确定，不能按0处理。|
|`budget`|Mapping[str, int &#124; None]|是|无|读取配置声明的资源预算映射；数值是计划限制，None表示该项没有数值预算，不是实际测得峰值。|
|`input_requirements`|[InputRequirements](chronaxis.planning.input_requirements.md#api-InputRequirements) &#124; None|否|None|读取计划要求的输入检查范围和策略；不合法的类型化计划可能为None。这是静态说明，实际检查结果在运行元数据中。|
|`intervals`|[IntervalPlan](chronaxis.planning.intervals.md#api-IntervalPlan) &#124; None|否|None|读取记录间隔声明IntervalPlan；包含配置选择，不包含运行时才取得的DBC周期。|
|`diagnostics`|[DiagnosticPlan](chronaxis.planning.intervals.md#api-DiagnosticPlan) &#124; None|否|None|读取诊断开关DiagnosticPlan；表示请求哪些诊断，不能证明这些诊断已执行。|
|`source_execution`|tuple[Mapping, ...]|否|()|每个CAN来源的静态文件执行说明：source是来源名；file_count是展开后的文件数；file_merge选择接续或按时间归并；read_process_limit为读取工作进程上限；continuous_session为True；temporary_merge_files表示是否可能写归并暂存文件。没有扫描日志，也不是实测进程数。|
|`requested_backend`|str &#124; None|否|None|原配置或本次API/CLI覆盖后的后端请求；auto、reference或numpy。非法带有明确类型的计划保留原值供诊断。 直接构造旧式报告未提供此字段时为None，不表示已完成选择。|
|`selected_backend`|str &#124; None|否|None|计划运行将采用的reference或numpy；非法带有明确类型的选择为unavailable。静态选择不读取日志，不是性能测量。 直接构造旧式报告未提供此字段时为None，不表示已完成选择。|
|`backend_reason`|str &#124; None|否|None|用文字说明显式选择或auto类别选择的依据。不是运行失败时的回退记录。 直接构造旧式报告未提供此字段时为None，不表示已完成选择。|

源码：[`src/chronaxis/planning/reports.py:75`](../../../src/chronaxis/planning/reports.py#L75)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_window_available"></a>
## `_window_available`

核窗口是否引用当前支持的真实规则、锚点与合并路径。

```python
_window_available(window, rules) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`window`|WindowPlan|是|无|位置或关键字。window为原WindowPlan|
|`rules`|RulePlan|是|无|位置或关键字。rules为本计划rule_id到原RulePlan的映射。|

### 返回说明

bool，同一判断供validation和explain节点使用。

### 异常说明

非法带有明确类型的属性错误原样传播。

### 副作用说明

无，不构造窗口、事件或遍历输入样本。

返回类型：bool。

源码：[`src/chronaxis/planning/reports.py:102`](../../../src/chronaxis/planning/reports.py#L102)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_can_source_available"></a>
## `_can_source_available`

核一个带有明确类型的来源是否具有当前单BLF固定profile的声明能力。

```python
_can_source_available(source) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|SourcePlan|是|无|位置或关键字。source为当前SourcePlan，允许调用方以带有明确类型的 replace制造不匹配声明。|

### 返回说明

bool，供来源、raw输出和能力表共享。

### 异常说明

非法外部对象属性错误原样传播。

### 副作用说明

只查有限模型字段，不打开输入、DBC、writer或重建原始配置。

返回类型：bool。

源码：[`src/chronaxis/planning/reports.py:118`](../../../src/chronaxis/planning/reports.py#L118)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_static_errors"></a>
## `_static_errors`

依据已构建带有明确类型的声明检查公共执行路径，不重新解析配置或输入。

```python
_static_errors(plan: AnalysisPlan) -> tuple[str, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。plan为已确认类型的AnalysisPlan，可含测试明确替换的不支持声明。|

### 返回说明

错误tuple；已支持的构建计划为空。

### 异常说明

非法模型属性错误原样传播。

### 边界说明

这不是第二套配置解析器，不重算AST、原rows、绑定或计划identity。

返回类型：tuple[str, ...]。

源码：[`src/chronaxis/planning/reports.py:132`](../../../src/chronaxis/planning/reports.py#L132)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_extension_backend_errors"></a>
## `_extension_backend_errors`

检查此次输出实际用到的宿主操作。

```python
_extension_backend_errors(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。待检查的已编译计划；遍历请求、表达式及注册描述以核对所选运行后端。|

### 返回说明

后端诊断。

### 异常说明

非法计划。

在打开日志前检查，只查看编译好的表达式与变换。未引用的函数不要求提供当前后端。

源码：[`src/chronaxis/planning/reports.py:256`](../../../src/chronaxis/planning/reports.py#L256)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-dbc_invalid_messages"></a>
## `dbc_invalid_messages`

列出DBC取值表无效码的自动判定结果，并提醒没有标出无效码的信号（FIX-INVALID-01/E1）。

```python
dbc_invalid_messages(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已编译的分析计划；只读其中冻结的无效码识别结果，不重新读取DBC或日志。|

### 返回说明

说明文字列表：每个已识别信号一条；取值表没有标出无效码、用户也没有写invalid_values或valid_range的信号合并一条；读不到DBC取值表的信号与IEEE浮点信号各合并一条。没有DBC信号时为空列表。

### 异常说明

无；只读计划中已冻结的识别结果，不重新读取DBC或日志。

源码：[`src/chronaxis/planning/reports.py:295`](../../../src/chronaxis/planning/reports.py#L295)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-state_text_messages"></a>
## `state_text_messages`

提醒“带引号的数字文字”实际选中的状态码（FIX-STATE-01）。

```python
state_text_messages(plan)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已构建的分析计划；读取其配置副本、信号定义与预设绑定，不读取DBC或日志。|

### 返回说明

提醒文字列表，每处一条，写明配置位置；没有这种写法时为空列表。

### 异常说明

无；只读计划中已冻结的配置副本、信号定义与预设绑定，不读取DBC或日志。

### 流程说明

在表达式字段中找“信号 与 带引号文字”的比较，以及充电预设mode_value中的文字；文字像数字、取值表里有这段文字、但对应的码不是这个数字时（例如取值表0 "1"、1 "0"时写state == "1"），提醒按文字比较选中的是哪个码。不改变比较结果，也不报错：码和文字交叉的取值表是合法写法。

源码：[`src/chronaxis/planning/reports.py:328`](../../../src/chronaxis/planning/reports.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_condition_messages"></a>
## `time_condition_messages`

说明规则条件里的时间比较与它们的执行方式（TIME-COND-01），validate、explain与run的摘要共用。

```python
time_condition_messages(plan: AnalysisPlan) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已构建的计划。|

### 返回说明

英文说明列表：每条有时间比较的规则一行（按哪个来源换算、各比较的含义），最后一行说明在切点上补查；没有时间比较时为空列表。按列路径与逐组循环都支持时间条件（TIME-COND-01/B2），这里不再说明退回。

### 异常说明

无；不读取文件。

返回类型：list。

源码：[`src/chronaxis/planning/reports.py:386`](../../../src/chronaxis/planning/reports.py#L386)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-frame_edit_messages"></a>
## `frame_edit_messages`

列出原帧导出里的每条改写（CAN-TOOLS-03/C2），validate、explain与run的摘要共用。

```python
frame_edit_messages(plan: AnalysisPlan) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已构建的计划。|

### 返回说明

英文说明列表：每条改写一行（信号、所在报文与位、写入的物理值与原始码或取值来源、when），用了取值文件时最多列20条；打开校正时再每个报文一行（计数器、校验码与算法）及未校正的报文；最后一行说明计数器与校验码；没有改写时为空列表。

### 异常说明

无；不读取文件。

返回类型：list。

源码：[`src/chronaxis/planning/reports.py:407`](../../../src/chronaxis/planning/reports.py#L407)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_source_errors"></a>
## `time_source_errors`

规则比较了elapsed、它的time_source是信号表或内存来源、这个来源却不会被读取时的错误（TIME-COND-01）。

```python
time_source_errors(plan: AnalysisPlan, requirements: 'InputRequirements') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。已构建的计划；requirements (InputRequirements): 同一计划的读取需求。|
|`requirements`|[InputRequirements](chronaxis.planning.input_requirements.md#api-InputRequirements)|是|无|位置或关键字。requirements (InputRequirements): 同一计划的读取需求。|

### 返回说明

英文错误文字的tuple；没有这种情况时为空tuple。

### 异常说明

无。原因: 这两种来源的elapsed从第一条记录算起；没有任何结果用到它的信号时它不会被读取，第一条记录无从得知。只比较time、time_of_day的规则不用第一条记录（绝对时间的来源按时间设置换算，B4），不报错；

CAN文件来源不受影响：运行开始时直接读各文件的第一条报文。

返回类型：tuple。

源码：[`src/chronaxis/planning/reports.py:439`](../../../src/chronaxis/planning/reports.py#L439)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-validate_analysis_plan"></a>
## `validate_analysis_plan`

报告静态配置有效性及当前读取、执行和发布能力限制。

```python
validate_analysis_plan(plan: AnalysisPlan) -> ValidationReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已校验的AnalysisPlan，通过load_analysis_plan("analysis.yaml")取得，或用AnalysisPlan.from_dict(config)从Python字典建立；这里不接收YAML文件名字符串。|

### 返回说明

检查报告（ValidationReport）。配置合法且用到的功能都已支持时，valid为True、errors为空。warnings列出只能在运行时核实的事项，例如实际字段是否存在、观测范围和单位；capability_status记录各项功能的支持情况。execution_ready表示按静态检查能否执行，不代表已经读过输入，也不保证运行时内存够用。

### 异常说明

TypeError: 输入不是AnalysisPlan；配置构建错误应由构建入口先报告。

本函数直接报告的具体错误：

- `TypeError`：`validate_analysis_plan needs an AnalysisPlan`

### 副作用说明

不读取输入。CSV、BLF、DBC的实际内容、实际字段和测量的物理含义都不在这里核实。

返回类型：[ValidationReport](chronaxis.planning.reports.md#api-ValidationReport)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan, validate_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
report = validate_analysis_plan(plan)
print(report.valid, report.execution_ready)
```

源码：[`src/chronaxis/planning/reports.py:464`](../../../src/chronaxis/planning/reports.py#L464)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-explain_analysis_plan"></a>
## `explain_analysis_plan`

列出计划依赖、各节点计算方式、历史需求和预算声明。

```python
explain_analysis_plan(plan: AnalysisPlan) -> ExplainReport
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)|是|无|位置或关键字。提供已校验的AnalysisPlan，通过load_analysis_plan("analysis.yaml")取得，或用AnalysisPlan.from_dict(config)从Python字典建立；这里不接收YAML文件名字符串。|

### 返回说明

说明报告（ExplainReport）：包括与validate_analysis_plan相同的检查限制、各计算依赖的信号和节点、各信号要保留的历史时长（history_ns）和内存预算（budget）。报告分别标出已有数组实现的节点和尚未接入数组实现的节点，不能把整份计划都当作按数组执行。

### 异常说明

TypeError: 输入不是AnalysisPlan。

### 处理流程说明

展开派生、规则、窗口和指标依赖；事件或片段范围的条件也参与依赖收集。原信号有效期与所需窗口pre取较大时长，只报告需求，不修改输入读取范围。

### 副作用说明

不运行分析，不读取数据，也不测量内存。

返回类型：[ExplainReport](chronaxis.planning.reports.md#api-ExplainReport)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan, explain_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
print(explain_analysis_plan(plan))
```

源码：[`src/chronaxis/planning/reports.py:634`](../../../src/chronaxis/planning/reports.py#L634)（行号对应 Chronaxis 0.7.0 源码）。
