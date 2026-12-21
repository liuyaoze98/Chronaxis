# `chronaxis.planning.nodes`

检查计算条件、窗口和指标配置，保存静态依赖与边界声明。

输入是节点配置及当前信号绑定，输出RulePlan、WindowPlan和CalculationPlan。
表达式仅接受受控语法，条件结果必须为布尔类型；窗口区分持续活动与时间点，
指标区分全会话、原事件和合并片段范围。检查引用、类型、单位及同步声明后，
节点按用户顺序保存。本模块不读来源或DBC，不运行时序规则或积分；
可配置的节点不等于运行接入完成，实际能力由计划报告说明。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CalculationDefinition](chronaxis.core.calculations.md#api-CalculationDefinition)、[CalculationPlan](chronaxis.planning.models.md#api-CalculationPlan)、[D](chronaxis.core.types.md#api-SignalDType)、[Interval](chronaxis.core.models.md#api-Interval)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[RulePlan](chronaxis.planning.models.md#api-RulePlan)、[StabilitySpec](chronaxis.core.stability.md#api-StabilitySpec)、[StartEndSpec](chronaxis.core.start_end.md#api-StartEndSpec)、[TransitionSpec](chronaxis.core.transition.md#api-TransitionSpec)、[WindowDeltaSpec](chronaxis.core.window_delta.md#api-WindowDeltaSpec)、[WindowPlan](chronaxis.planning.models.md#api-WindowPlan)

## 对象导航

|对象|用途|
|---|---|
|[`expression_at`](#api-expression_at)|检查表达式声明，并将语法、类型或时钟错误关联到配置位置。|
|[`register_id`](#api-register_id)|将一个合法节点ID登记到本计划的名称集合。|
|[`_transition_side`](#api-_transition_side)|解析跳转规则的一侧状态：一条真假条件，或“某个信号没有报文”。|
|[`_transition_rule`](#api-_transition_rule)|解析一条跳转规则。|
|[`parse_rules`](#api-parse_rules)|检查普通布尔规则或数值窗口规则，保存参数与静态依赖。|
|[`require_selection_origin`](#api-require_selection_origin)|持续条件规则被计算按事件统计、或被改写的when引用时，必须明确写出起点。|
|[`parse_windows`](#api-parse_windows)|检查事件窗口锚点、前后扩展和合并参数，不改变原事件声明。|
|[`parse_calculations`](#api-parse_calculations)|检查指标统计范围、信号、条件、单位和覆盖政策。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..core.expression import validate_expression
from ..core.calculations import CalculationDefinition, calculation_conversion
from ..core.models import Interval
from ..core.types import SignalDType as D
from ..core.unit_registry import resolve_unit
from ..core.window_delta import WindowDeltaSpec
from ..core.counts_v4 import COUNT_OPERATIONS, OBJECT_COUNTS
from ..core.moments import MOMENTS, WITH_DDOF, moment_ddof
from ..core.quantiles import SAMPLE_QUANTILES, quantile_probability
from ..core.stability import StabilitySpec
from ..core.start_end import StartEndSpec
from ..core.transition import TransitionSpec
from .diagnostic_collection import usable_node, collect_node_error
from .checks import PlanValidationError, array_at, choice_at, duration_at, model_at, number_at, object_at, text_at
from .models import CalculationPlan, RulePlan, WindowPlan
from .time_conditions import rule_time_source
```

</details>

<a id="api-expression_at"></a>
## `expression_at`

检查表达式声明，并将语法、类型或时钟错误关联到配置位置。

```python
expression_at(text, path, bindings, derived, *, boolean=False, unit=None, time_conditions: bool=False)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。使用已绑定简单别名的表达式文本。|
|`path`|str|是|无|位置或关键字。表达式对应的配置位置。|
|`bindings`|DeclarationBindings|是|无|位置或关键字。当前会话的名称、来源和时间声明关系。|
|`derived`|tuple|是|无|位置或关键字。全部派生定义，供依赖展开和循环检查。|
|`boolean`|bool|否|False|仅关键字。默认False；True时要求结果为布尔类型。|
|`unit`|str &#124; None|否|None|仅关键字。可选输出单位，默认None，按表达式推导。|
|`time_conditions`|bool|否|False|仅关键字。仅关键字，默认False；True表示这是规则的条件字段，可与常量比较time、elapsed、time_of_day（TIME-COND-01）。|

### 返回说明

StaticExpression。保留类型、单位和依赖，尚未读取数据或执行计算。

### 异常说明

PlanValidationError: 受控语法、名称、依赖、类型、单位或同步声明不合法。

源码：[`src/chronaxis/planning/nodes.py:30`](../../../src/chronaxis/planning/nodes.py#L30)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-register_id"></a>
## `register_id`

将一个合法节点ID登记到本计划的名称集合。

```python
register_id(raw, path, ids) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|str|是|无|位置或关键字。用户声明的节点ID。|
|`path`|str|是|无|位置或关键字。ID对应的配置位置。|
|`ids`|set[str]|是|无|位置或关键字。本计划已经使用的节点名字集合；解析成功后把新名字加入，遇到重复名字报错。它是本次解析的可变工作集合，不是原始信号值。|

### 返回说明

str。原ID保持不变，并加入ids。

### 异常说明

PlanValidationError: ID非法或已经存在，不自动改名或覆盖。

### 副作用说明

只修改传入的局部集合，不注册全局名称。

返回类型：str。

源码：[`src/chronaxis/planning/nodes.py:59`](../../../src/chronaxis/planning/nodes.py#L59)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_transition_side"></a>
## `_transition_side`

解析跳转规则的一侧状态：一条真假条件，或“某个信号没有报文”。

```python
_transition_side(raw: dict, side: str, path: str, bindings: 'DeclarationBindings', derived: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。raw为已检查键的规则对象|
|`side`|str|是|无|位置或关键字。side为'from'或'to'|
|`path`|str|是|无|位置或关键字。path为规则位置|
|`bindings`|DeclarationBindings|是|无|位置或关键字。bindings为当前的来源与名称声明|
|`derived`|tuple|是|无|位置或关键字。derived为全部派生定义。|

### 返回说明

(条件表达式, 无报文的信号名或None)。无报文一侧的条件是该信号的有值条件：信号有值时为真，没有值时未知；检测器再按未知的原因分出“过期”。

### 异常说明

PlanValidationError为两种写法都写或都没写、信号不存在、不是signals里定义的信号、或该类型不支持。

返回类型：tuple。

源码：[`src/chronaxis/planning/nodes.py:85`](../../../src/chronaxis/planning/nodes.py#L85)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_transition_rule"></a>
## `_transition_rule`

解析一条跳转规则。

```python
_transition_rule(raw: dict, path: str, bindings: 'DeclarationBindings', derived: tuple, ids: set, sources: tuple=()) -> RulePlan
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。raw为规则对象|
|`path`|str|是|无|位置或关键字。path为规则位置|
|`bindings`|DeclarationBindings|是|无|位置或关键字。bindings为当前的来源与名称声明|
|`derived`|tuple|是|无|位置或关键字。derived为全部派生定义|
|`ids`|set|是|无|位置或关键字。ids为计划节点ID集合|
|`sources`|tuple|否|()|位置或关键字。已解析的SourcePlan序列，用来确定条件里时间比较的来源（TIME-COND-01）。|

### 返回说明

RulePlan，condition是起始条件，exit_condition是目标条件，transition保存两个保持时长与无报文一侧。

### 异常说明

PlanValidationError为字段、ID、条件类型、时长、两侧写法或时间比较的来源错误。

返回类型：[RulePlan](chronaxis.planning.models.md#api-RulePlan)。

源码：[`src/chronaxis/planning/nodes.py:110`](../../../src/chronaxis/planning/nodes.py#L110)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-parse_rules"></a>
## `parse_rules`

检查普通布尔规则或数值窗口规则，保存参数与静态依赖。

```python
parse_rules(value, bindings, derived, ids, *, sources: tuple=()) -> tuple[RulePlan, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。规则配置数组。|
|`bindings`|DeclarationBindings|是|无|位置或关键字。当前来源和名称声明关系。|
|`derived`|tuple|是|无|位置或关键字。完整派生定义。|
|`ids`|set[str]|是|无|位置或关键字。本计划已经使用的节点名字集合；解析成功后把新名字加入，遇到重复名字报错。它是本次解析的可变工作集合，不是原始信号值。|
|`sources`|tuple|否|()|仅关键字。仅关键字，已解析的SourcePlan序列；用来确定条件里time、elapsed、time_of_day按哪个来源换算， 并核对时间常量与来源相符（TIME-COND-01）。默认空元组，这时条件里写了时间的规则报“来源不在已解析的来源里”。|

### 返回说明

tuple[RulePlan, ...]。保持规则顺序，参数按kind互斥；不产生事件或活动状态。

### 异常说明

PlanValidationError: 字段、ID、kind、条件类型、初始触发、持续参数或时间比较（写法、来源、time_source）错误。

返回类型：tuple[[RulePlan](chronaxis.planning.models.md#api-RulePlan), ...]。

源码：[`src/chronaxis/planning/nodes.py:140`](../../../src/chronaxis/planning/nodes.py#L140)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-require_selection_origin"></a>
## `require_selection_origin`

持续条件规则被计算按事件统计、或被改写的when引用时，必须明确写出起点。

onset从条件首次成立算起，confirmed从持续确认算起：计算会得到相差很大的积分和时长，改写会改到不同的帧，
因此不提供静默默认值。只检查真正受影响的组合：被calculations的scope.rule引用、或被outputs.can_frames.edits的
when: {rule: 名}引用的condition_duration规则（CAN-TOOLS-03/D3，决定第36项）；不设时长门槛（0秒）且比较为>=时
确认时刻等于开始时刻，两种起点结果相同，可以省略（FIX-RIGID-03，用户批准方案B）；
窗口（改写经when: {window: 名}引用时也是）、配对、导出和单纯列出事件的规则不受影响，仍可省略；
预设生成的规则自带显式值。一条规则只报一条：只被计算引用时沿用原来的文字，被改写引用时文字里点到各条改写。

```python
require_selection_origin(rules: tuple[RulePlan, ...], calculations: tuple[CalculationPlan, ...], raw_rules: tuple | list, edits: tuple=()) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rules`|tuple[[RulePlan](chronaxis.planning.models.md#api-RulePlan), ...]|是|无|位置或关键字。已解析的规则；calculations (tuple[CalculationPlan, ...]): 已解析的计算项；|
|`calculations`|tuple[[CalculationPlan](chronaxis.planning.models.md#api-CalculationPlan), ...]|是|无|位置或关键字。calculations (tuple[CalculationPlan, ...]): 已解析的计算项|
|`raw_rules`|tuple &#124; list|是|无|位置或关键字。合入预设后的原规则节点，用来判断原配置里写没写selection_origin、定位报错；|
|`edits`|tuple|否|()|位置或关键字。分析配置里的改写（results.frame_edit.EditRequest元组，按配置先后，第1条称edit 1）； 没写改写、或outputs那一段解析失败时为空元组，此时按没有改写引用处理。|

### 返回说明

None。

### 异常说明

PlanValidationError逐条收集，非汇总模式抛第一条。

返回类型：None。

源码：[`src/chronaxis/planning/nodes.py:262`](../../../src/chronaxis/planning/nodes.py#L262)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-parse_windows"></a>
## `parse_windows`

检查事件窗口锚点、前后扩展和合并参数，不改变原事件声明。

```python
parse_windows(value, rules, ids) -> tuple[WindowPlan, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。窗口配置数组。|
|`rules`|tuple[[RulePlan](chronaxis.planning.models.md#api-RulePlan), ...]|是|无|位置或关键字。可引用的已检查规则。|
|`ids`|set[str]|是|无|位置或关键字。本计划已经使用的节点名字集合；解析成功后把新名字加入，遇到重复名字报错。它是本次解析的可变工作集合，不是原始信号值。|

### 返回说明

tuple[WindowPlan, ...]。持续规则只能使用activity锚点，其余使用point。exit_delay要求activity且post为0，start_only的post须等于固定窗口时长。

### 异常说明

PlanValidationError: 引用、ID、锚点、扩展时间或合并参数冲突。

### 副作用说明

登记窗口ID，但不运行合并或生成片段。

返回类型：tuple[[WindowPlan](chronaxis.planning.models.md#api-WindowPlan), ...]。

源码：[`src/chronaxis/planning/nodes.py:325`](../../../src/chronaxis/planning/nodes.py#L325)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-parse_calculations"></a>
## `parse_calculations`

检查指标统计范围、信号、条件、单位和覆盖政策。

```python
parse_calculations(value, bindings, derived, rules, windows, execution, ids) -> tuple[CalculationPlan, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。指标配置数组。|
|`bindings`|DeclarationBindings|是|无|位置或关键字。当前名称及来源同步声明。|
|`derived`|tuple|是|无|位置或关键字。完整派生定义，用于静态依赖展开。|
|`rules`|tuple[[RulePlan](chronaxis.planning.models.md#api-RulePlan), ...]|是|无|位置或关键字。原事件范围可引用的规则。|
|`windows`|tuple[[WindowPlan](chronaxis.planning.models.md#api-WindowPlan), ...]|是|无|位置或关键字。片段范围可引用的窗口。|
|`execution`|ExecutionPlan|是|无|位置或关键字。提供默认partial_policy。|
|`ids`|set[str]|是|无|位置或关键字。本计划已经使用的节点名字集合；解析成功后把新名字加入，遇到重复名字报错。它是本次解析的可变工作集合，不是原始信号值。|

### 返回说明

tuple[CalculationPlan, ...]。保存全会话、原事件或片段范围，明确样本统计、时间统计和选择行等口径；只检查声明，不生成数值或结果行。

### 异常说明

PlanValidationError: 算子、ID、引用、信号类型、条件、单位或覆盖政策错误。

### 处理流程说明

范围条件、数值信号和选择条件的原始依赖一起检查同步声明。select保留原单位；积分仅接受左侧保持'zoh'；其他算子拒绝method字段。

返回类型：tuple[[CalculationPlan](chronaxis.planning.models.md#api-CalculationPlan), ...]。

源码：[`src/chronaxis/planning/nodes.py:402`](../../../src/chronaxis/planning/nodes.py#L402)（行号对应 Chronaxis 0.6.0 源码）。
