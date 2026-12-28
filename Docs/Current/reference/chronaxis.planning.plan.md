# `chronaxis.planning.plan`

把分析配置转换成经过静态检查的分析计划。

使用入口：
    AnalysisPlan.from_dict(config, base_dir=...)接收一个配置字典。
    load_analysis_plan(path)读取一个JSON/YAML配置文件，再调用from_dict检查内容。
输出都是AnalysisPlan，其中保存来源、信号、表达式、规则、窗口和指标，
以及计划采用的计算方式、资源预算和输出格式。

处理顺序是：检查字段与版本 → 复制配置 → 检查来源和信号声明
→ 检查表达式及相互引用 → 保存计划。静态检查是根据配置声明判断
是否合法，不读取待分析的日志或CSV；省略CAN信号元数据时按需读DBC，不执行计算。

from_dict的相对路径以base_dir为基准，省略时使用当前工作目录；
load_analysis_plan以各定义的声明文件所在目录为基准，一层imports先展开。路径只转换为绝对定位，不读取目标。
配置字典和列表会复制并冻结，调用者之后修改原配置不会改变计划快照。

当前计划支持的来源由parse_sources检查；预设先校验角色并合入公共节点；尚未接入的旧profile、
旧完整积分兼容和未接入原始输出格式会被拒绝。message_calculations仅显式
current_message-v1逐消息计算；原帧和重建帧统一由can_frames声明。
execution中的预算与outputs中的格式
只是经过检查的声明；实际执行由AnalysisRunner落实，文件发布由AnalysisResult.write负责。
配置通过不表示本次来源已读取、实际结果或输出已经验证。
identity用于区分配置和来源定位声明，不证明磁盘上的输入内容已经核实。

本模块依赖核心声明模型和planning中的字段检查、来源解析及节点解析。
from_dict不读分析数据，按需读取DBC元数据；load_analysis_plan还读取配置及一层公共定义并及时关闭句柄。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AggregationPlan](chronaxis.planning.aggregations.md#api-AggregationPlan)、[CalculationPlan](chronaxis.planning.models.md#api-CalculationPlan)、[ConfigurationError](chronaxis.configuration.models.md#api-ConfigurationError)、[DatasetPlan](chronaxis.planning.models.md#api-DatasetPlan)、[DeclarationBindings](chronaxis.core.declarations.md#api-DeclarationBindings)、[DeclaredSource](chronaxis.core.declarations.md#api-DeclaredSource)、[DerivedDefinition](chronaxis.core.expression.md#api-DerivedDefinition)、[DerivedPlan](chronaxis.planning.models.md#api-DerivedPlan)、[DiagnosticPlan](chronaxis.planning.intervals.md#api-DiagnosticPlan)、[ExecutionPlan](chronaxis.planning.models.md#api-ExecutionPlan)、[Interval](chronaxis.core.models.md#api-Interval)、[IntervalPlan](chronaxis.planning.intervals.md#api-IntervalPlan)、[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec)、[MessageCalculationPlan](chronaxis.planning.models.md#api-MessageCalculationPlan)、[OutputPlan](chronaxis.planning.models.md#api-OutputPlan)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)、[RoleBinding](chronaxis.planning.preset_models.md#api-RoleBinding)、[RulePlan](chronaxis.planning.models.md#api-RulePlan)、[SequencePlan](chronaxis.planning.sequences.md#api-SequencePlan)、[SignalPlan](chronaxis.planning.models.md#api-SignalPlan)、[SourcePlan](chronaxis.planning.models.md#api-SourcePlan)、[StaticExpression](chronaxis.core.expression.md#api-StaticExpression)、[TemporalTransformPlan](chronaxis.planning.transforms.md#api-TemporalTransformPlan)、[TimeType](chronaxis.core.types.md#api-TimeType)、[WindowPlan](chronaxis.planning.models.md#api-WindowPlan)

## 对象导航

|对象|用途|
|---|---|
|[`_shared_dbc`](#api-_shared_dbc)|让一次计划编译里同一份DBC只加载一次（AGENTS 8.4.2：每份DBC每次编译最多加载一次）。|
|[`_shared_dbc.wrapped`](#api-_shared_dbc-wrapped)|在共用DBC缓存的范围里编译。|
|[`AnalysisPlan`](#api-AnalysisPlan)|保存一个会话的分析配置，以及静态检查得到的对象。|
|[`AnalysisPlan.__post_init__`](#api-AnalysisPlan-__post_init__)|拒绝直接构造或replace得到的旧版本计划，不只检查字典入口。|
|[`AnalysisPlan.extensions`](#api-AnalysisPlan-extensions)|读取计划使用的宿主注册。|
|[`AnalysisPlan.lookups`](#api-AnalysisPlan-lookups)|读取本配置声明的标定表。|
|[`AnalysisPlan.from_dict`](#api-AnalysisPlan-from_dict)|复制配置字典，按唯一支持的版本4检查静态要求；执行能力由所选后端决定。|
|[`_identity_config`](#api-_identity_config)|算计划身份时用的配置：去掉outputs.html_report，写不写报告、报告怎样画都不改变计算，也就不改变计划身份（HTML-REPORT-01/E2）。|
|[`load_analysis_plan`](#api-load_analysis_plan)|加载JSON/YAML及显式公共定义，应用受限覆盖并编译分析计划。目录输入会展开文件名；信号缺省类型、单位或枚举映射时按需读取DBC，不扫描业务报文。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from collections.abc import Mapping
from ..core.declarations import DeclarationBindings, DeclaredSource
from ..core.expression import DerivedDefinition, StaticExpression
from .config_groups import public_errors
from .diagnostic_collection import diagnose_plan, current_collection, usable_node, collect_node_error
from ..core.models import Interval
from ..core.types import TimeType
from ..results.budget import DEFAULT_MEMORY_BUDGET_BYTES
from ..sources.can_spec import LegacyCANSpec
from ..legacy.records import PROFILE_ID
from ..configuration import load_configuration, ConfigurationError
from ..configuration.diagnostics import locate_error
from .checks import PlanValidationError, configuration_error, array_at, canonical, choice_at, coordinate_at, json_value, metadata_at, model_at, number_at, object_at, require_json_value, text_at, timezone_at
from .inputs import parse_sources, parse_signals
from .aggregations import AggregationPlan, parse_aggregations
from .transforms import TemporalTransformPlan, build_transforms
from .lookups import parse_lookups
from .models import DatasetPlan, DerivedPlan, ExecutionPlan, MessageCalculationPlan, CalculationPlan, OutputPlan, RulePlan, SignalPlan, SourcePlan, WindowPlan
from .message_calculations import parse_message_calculations
from .legacy_execution import require_can_decode_scope
from .nodes import expression_at, parse_calculations, parse_rules, parse_windows, require_selection_origin
from .preset_models import PresetSpec, RoleBinding
from .sequences import SequencePlan, parse_sequences
from .intervals import IntervalPlan, DiagnosticPlan
```

</details>

<a id="api-_shared_dbc"></a>
## `_shared_dbc`

让一次计划编译里同一份DBC只加载一次（AGENTS 8.4.2：每份DBC每次编译最多加载一次）。

```python
_shared_dbc(function: 'Callable') -> 'Callable'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`function`|Callable|是|无|位置或关键字。AnalysisPlan.from_dict的实现。|

### 返回说明

包装后的函数。

### 异常说明

无（被包装函数的异常原样传出）。做法: 编译期间打开planning.dbc_defaults.scoped_dbc_cache，信号元数据补全与按信号改写（CAN-TOOLS-03/C2）共用同一次加载；编译结束即释放，不跨计划保留；已在fast准备的缓存范围里时沿用外层缓存。

返回类型：Callable。

源码：[`src/chronaxis/planning/plan.py:64`](../../../src/chronaxis/planning/plan.py#L64)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_shared_dbc-wrapped"></a>
### `_shared_dbc.wrapped`

在共用DBC缓存的范围里编译。

```python
_shared_dbc.wrapped(cls: type, *args: object, **kwargs: object) -> 'AnalysisPlan'
```

装饰器：`wraps(function)`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cls`|type|是|无|位置或关键字。AnalysisPlan类；args (object): from_dict的位置参数；kwargs (object): from_dict的关键字参数。|
|`args`|object|否|()|可变位置。args (object): from_dict的位置参数|
|`kwargs`|object|否|{}|可变关键字。kwargs (object): from_dict的关键字参数。|

#### 返回说明

AnalysisPlan。

#### 异常说明

原样传出。

返回类型：[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)。

源码：[`src/chronaxis/planning/plan.py:74`](../../../src/chronaxis/planning/plan.py#L74)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisPlan"></a>
## `AnalysisPlan`

保存一个会话的分析配置，以及静态检查得到的对象。

通过from_dict或load_analysis_plan构建，依次保存输入来源、信号、派生计算、
条件规则、窗口与指标。实例字段不能重新赋值；原配置及自由元数据
保存为独立的只读快照，不保留调用者可变字典或列表的引用。

bindings只描述“哪个信号来自哪里”，derived_expressions是已检查的
表达式结构；二者不表示真实数据已经读取或能够直接运行。
execution与outputs保存执行及输出声明，创建本类不会启动计算或发布文件。

identity由配置和来源定位声明计算，用于区分计划；不能据此断言CSV内容、
实际列、内存使用或分析结果已核实。各次构建的绑定和声明相互独立。

```python
AnalysisPlan(config_version: int, dataset: chronaxis.planning.models.DatasetPlan, sources: tuple[chronaxis.planning.models.SourcePlan, ...], signals: tuple[chronaxis.planning.models.SignalPlan, ...], derived: tuple[chronaxis.planning.models.DerivedPlan, ...], rules: tuple[chronaxis.planning.models.RulePlan, ...], windows: tuple[chronaxis.planning.models.WindowPlan, ...], calculations: tuple[chronaxis.planning.models.CalculationPlan, ...], presets: tuple[chronaxis.planning.preset_models.PresetSpec, ...], preset_bindings: tuple[tuple[chronaxis.planning.preset_models.RoleBinding, ...], ...], execution: chronaxis.planning.models.ExecutionPlan, outputs: chronaxis.planning.models.OutputPlan, bindings: chronaxis.core.declarations.DeclarationBindings, derived_expressions: tuple[chronaxis.core.expression.StaticExpression, ...], metadata: collections.abc.Mapping, raw_config: collections.abc.Mapping, base_dir: pathlib.Path, identity: str, message_calculations: tuple[chronaxis.planning.models.MessageCalculationPlan, ...] = (), sequences: tuple[chronaxis.planning.sequences.SequencePlan, ...] = (), intervals: 'IntervalPlan | None' = None, diagnostics: 'DiagnosticPlan | None' = None, aggregations: tuple[chronaxis.planning.aggregations.AggregationPlan, ...] = (), transforms: tuple[chronaxis.planning.transforms.TemporalTransformPlan, ...] = (), edit_values: tuple[chronaxis.core.expression.StaticExpression, ...] = ()) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config_version`|int|是|无|保存本计划采用的分析配置结构版本。当前唯一合法值为整数4；字符串"4"、浮点数4.0、布尔值和其他版本均不接受。通常调用load_analysis_plan(path)或AnalysisPlan.from_dict(config)建立整个计划，不逐字段手工拼接。|
|`dataset`|[DatasetPlan](chronaxis.planning.models.md#api-DatasetPlan)|是|无|分析对象、会话和请求时间范围。|
|`sources`|tuple[[SourcePlan](chronaxis.planning.models.md#api-SourcePlan), ...]|是|无|已解析的来源配置，保持用户声明顺序。|
|`signals`|tuple[[SignalPlan](chronaxis.planning.models.md#api-SignalPlan), ...]|是|无|原字段与信号名称、类型、单位及有效期声明。|
|`derived`|tuple[[DerivedPlan](chronaxis.planning.models.md#api-DerivedPlan), ...]|是|无|由已有信号计算的新信号，例如功率及其元数据。|
|`rules`|tuple[[RulePlan](chronaxis.planning.models.md#api-RulePlan), ...]|是|无|已经检查的布尔条件和时序规则。|
|`windows`|tuple[[WindowPlan](chronaxis.planning.models.md#api-WindowPlan), ...]|是|无|已检查的活动或时间点窗口，以及所引用的规则。|
|`calculations`|tuple[[CalculationPlan](chronaxis.planning.models.md#api-CalculationPlan), ...]|是|无|统计指标及其范围、计算口径、单位和缺失数据策略。|
|`presets`|tuple[[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec), ...]|是|无|原预设v1声明，冻结并保留生成参数。|
|`preset_bindings`|tuple[tuple[[RoleBinding](chronaxis.planning.preset_models.md#api-RoleBinding), ...], ...]|是|无|保存预设角色与实际信号的对应关系。加载计划时产生，外层元组与plan.presets顺序一致；内层每个RoleBinding保存contract（角色要求）、definition（选中的原信号定义）、resolution（explicit显式指定或semantic_unique唯一语义匹配）。没有预设时外层为()。使用zip(plan.presets, plan.preset_bindings)配对，再读取binding.definition.name等；见下方调用示例。|
|`execution`|[ExecutionPlan](chronaxis.planning.models.md#api-ExecutionPlan)|是|无|计算方式、分批大小和资源预算声明，尚未实际执行。|
|`outputs`|[OutputPlan](chronaxis.planning.models.md#api-OutputPlan)|是|无|结果表及清单的格式声明，尚未写出文件。|
|`bindings`|[DeclarationBindings](chronaxis.core.declarations.md#api-DeclarationBindings)|是|无|名称与来源之间的声明关系，不含实际读取的信号值。|
|`derived_expressions`|tuple[[StaticExpression](chronaxis.core.expression.md#api-StaticExpression), ...]|是|无|全部派生表达式的检查结果，已拒绝循环依赖。|
|`metadata`|Mapping|是|无|调用者附加的只读元数据，不改变计算规则。|
|`raw_config`|Mapping|是|无|解析时保存的内部只读配置快照，不是用户原文，省略字段也未必全部写回。字段可能为内部解析形式；需要可编辑的当前公共配置时使用config resolve。|
|`base_dir`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|相对来源路径的解释基准，保存为绝对路径。|
|`identity`|str|是|无|配置及来源定位声明的SHA-256哈希，不是文件内容哈希。|
|`message_calculations`|tuple[[MessageCalculationPlan](chronaxis.planning.models.md#api-MessageCalculationPlan), ...]|否|()|保存message_calculations配置解析后的逐消息计算项元组；空元组表示没有此类计算。与普通calculations分别执行。|
|`sequences`|tuple[[SequencePlan](chronaxis.planning.sequences.md#api-SequencePlan), ...]|否|()|保存sequences配置解析后的请求/响应配对元组；空元组表示不进行配对。|
|`intervals`|[IntervalPlan](chronaxis.planning.intervals.md#api-IntervalPlan) &#124; None|否|None|当前记录流的有限间隔声明。|
|`diagnostics`|[DiagnosticPlan](chronaxis.planning.intervals.md#api-DiagnosticPlan) &#124; None|否|None|分别声明追溯、完整性检查与现场留存。|
|`aggregations`|tuple[[AggregationPlan](chronaxis.planning.aggregations.md#api-AggregationPlan), ...]|否|()|本计划中已通过检查的结果聚合定义，按声明顺序保存。默认空元组表示无需订阅任何结果总体。|
|`transforms`|tuple[[TemporalTransformPlan](chronaxis.planning.transforms.md#api-TemporalTransformPlan), ...]|否|()|编译后的时序变换元组，所依赖的变换先于使用它的变换。|
|`edit_values`|tuple[[StaticExpression](chronaxis.core.expression.md#api-StaticExpression), ...]|否|()|改写报文时from用到的信号与派生量，不重复，按第一次用到的先后；分析读取时记下它们的值（CAN-TOOLS-04/D2）。|

### 调用示例

```python
from chronaxis import load_analysis_plan

# 在手册首页所在的目录运行；此文件已定义所需来源、信号和预设。
plan = load_analysis_plan("examples/preset-charge-minimal.yaml")
for preset, bindings in zip(plan.presets, plan.preset_bindings):
    for binding in bindings:
        print(preset.id, binding.contract.role,
              binding.definition.name, binding.resolution)
# demo_preset mode mode explicit
# demo_preset current current explicit
```

源码：[`src/chronaxis/planning/plan.py:87`](../../../src/chronaxis/planning/plan.py#L87)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisPlan-__post_init__"></a>
### `AnalysisPlan.__post_init__`

拒绝直接构造或replace得到的旧版本计划，不只检查字典入口。

```python
AnalysisPlan.__post_init__()
```

参数：无显式参数。


源码：[`src/chronaxis/planning/plan.py:128`](../../../src/chronaxis/planning/plan.py#L128)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisPlan-extensions"></a>
### `AnalysisPlan.extensions`

读取计划使用的宿主注册。

```python
AnalysisPlan.extensions
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

创建计划时传入的宿主扩展注册（ExtensionRegistry）；创建时没有传入则为None。

#### 异常说明

无。

源码：[`src/chronaxis/planning/plan.py:134`](../../../src/chronaxis/planning/plan.py#L134)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisPlan-lookups"></a>
### `AnalysisPlan.lookups`

读取本配置声明的标定表。

```python
AnalysisPlan.lookups
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

配置里lookups声明的全部标定表，每个是一个LookupTablePlan，按声明顺序放在元组里；没有声明时为空元组。

#### 异常说明

无。

源码：[`src/chronaxis/planning/plan.py:139`](../../../src/chronaxis/planning/plan.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-AnalysisPlan-from_dict"></a>
### `AnalysisPlan.from_dict`

复制配置字典，按唯一支持的版本4检查静态要求；执行能力由所选后端决定。

```python
AnalysisPlan.from_dict(config: dict, *, base_dir: Path | str | None=None, extensions=None) -> 'AnalysisPlan'
```

装饰器：`classmethod`, `public_errors`, `diagnose_plan`, `_shared_dbc`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|dict[str, object]|是|无|位置或关键字。当前公开分析配置字典，含config_version（4）、dataset、sources和signals；不接受未展开imports。目录声明会枚举文件名，缺省CAN元数据时读取DBC；不读取业务记录。见[配置字段参考](../configuration-reference.md)。|
|`base_dir`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; str &#124; None|否|None|仅关键字。相对来源路径的解释基准；默认None， 使用当前工作目录。传入Path或文本时转换为绝对路径。|
|`extensions`|ExtensionRegistry &#124; None|否|None|仅关键字。宿主为版本4分析显式创建的注册表；省略时没有可额外调用的宿主操作。|

#### 返回说明

检查通过的分析计划（AnalysisPlan），里面是解析好的来源、信号和各项计算。计划另存一份原始配置（raw_config）和metadata的只读副本，之后修改传入的字典不会影响计划。创建计划时不读取日志或CSV数据。

#### 异常说明

PlanValidationError: 字段或版本不合法，名称冲突、表达式或引用错误，输入模型不合规，或配置请求尚未接入的能力；错误保留配置位置。

OSError: 获取当前工作目录或转换路径时发生系统错误，可原样传播。

#### 处理流程说明

检查当前公开配置并展开节点，解析来源和信号；目录声明枚举文件名，缺省CAN元数据从DBC补全。随后检查引用、类型与单位，构造独立计划；不读取业务记录或执行分析。

返回类型：[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)。

源码：[`src/chronaxis/planning/plan.py:147`](../../../src/chronaxis/planning/plan.py#L147)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_identity_config"></a>
## `_identity_config`

算计划身份时用的配置：去掉outputs.html_report，写不写报告、报告怎样画都不改变计算，也就不改变计划身份（HTML-REPORT-01/E2）。

```python
_identity_config(config: 'Mapping') -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|Mapping|是|无|位置或关键字。规范化以后的完整配置，不修改。|

### 返回说明

dict；outputs里只写了html_report时整段outputs也去掉，与没写时相同。

### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/planning/plan.py:425`](../../../src/chronaxis/planning/plan.py#L425)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-load_analysis_plan"></a>
## `load_analysis_plan`

加载JSON/YAML及显式公共定义，应用受限覆盖并编译分析计划。目录输入会展开文件名；信号缺省类型、单位或枚举映射时按需读取DBC，不扫描业务报文。

```python
load_analysis_plan(path: Path | str, *, extensions=None) -> AnalysisPlan
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; str|是|无|位置或关键字。配置文件路径；不接受目录扫描或任意路径对象。 配置按UTF-8读取，允许文件开头带BOM。|
|`extensions`|ExtensionRegistry &#124; None|否|None|仅关键字。宿主为版本4分析显式创建的注册表；省略时没有可额外调用的宿主操作。|

### 返回说明

检查通过的分析计划（AnalysisPlan）。读取的是配置文件本身和它imports的公共定义文件；目录形式的输入会展开成文件清单；信号省略类型、单位或取值表时会读取DBC里的定义。不读取日志报文或CSV记录。

### 异常说明

PlanValidationError: 路径类型错误、文件读取或编码错误、JSON/YAML语法错误、重复键、非有限常量或配置声明错误。加载错误带配置文件定位，通过原异常链保留更详细的原因。

### 副作用说明

打开配置文件和它引用的公共定义文件；需要时读取DBC或列出输入目录里的文件名。所有文件在函数返回（包括出错返回）前关闭，不创建任何文件。

返回类型：[AnalysisPlan](chronaxis.planning.plan.md#api-AnalysisPlan)。

### 调用示例

```python
# 在手册首页所在的目录运行；该目录直接包含examples。
from chronaxis import load_analysis_plan
plan = load_analysis_plan("examples/analysis.yaml")
```

源码：[`src/chronaxis/planning/plan.py:437`](../../../src/chronaxis/planning/plan.py#L437)（行号对应 Chronaxis 0.7.0 源码）。
