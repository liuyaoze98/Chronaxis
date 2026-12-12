# `chronaxis.presets`

把四种预设展开为普通规则、窗口、指标或请求响应配对。检查角色对应的信号类型、单位和必要语义，不读取输入；全部参数见[预设](../presets.md)。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[DerivedDefinition](chronaxis.core.expression.md#api-DerivedDefinition)、[PlanFragment](chronaxis.planning.preset_models.md#api-PlanFragment)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[PresetAggregation](chronaxis.planning.preset_models.md#api-PresetAggregation)、[PresetCalculation](chronaxis.planning.preset_models.md#api-PresetCalculation)、[PresetRule](chronaxis.planning.preset_models.md#api-PresetRule)、[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)、[RoleBinding](chronaxis.planning.preset_models.md#api-RoleBinding)、[RoleContract](chronaxis.planning.preset_models.md#api-RoleContract)、[SequencePlan](chronaxis.planning.sequences.md#api-SequencePlan)、[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)、[WindowSpec](chronaxis.core.windows.md#api-WindowSpec)

## 对象导航

|对象|用途|
|---|---|
|[`_parameters`](#api-_parameters)|按kind检查工程参数，保持原数值并将时长转换为整数ns。|
|[`_condition_parameter`](#api-_condition_parameter)|读取代替一个布尔角色的条件表达式（FIX-RIGID-01/D1）。|
|[`_charge_parameters`](#api-_charge_parameters)|检查充电预设的参数（PRESET-CHARGE-02，PRESET-ONE-01合并为唯一一套）。|
|[`_mismatches`](#api-_mismatches)|列出转换后声明未满足的角色字段，不能用自由metadata放宽质量。|
|[`resolve_preset_roles`](#api-resolve_preset_roles)|显式优先解析本次实际角色，否则按语义契约（semantic_id与semantic_contract_version）寻找唯一合格候选。|
|[`_mode_literals`](#api-_mode_literals)|把充电预设的mode_value换成条件里直接比较的字面量（FIX-STATE-01）。|
|[`_charge_session`](#api-_charge_session)|展开充电预设（PRESET-CHARGE-02，PRESET-ONE-01起只有这一套）。|
|[`build_preset`](#api-build_preset)|校验预设并展开公共声明，不执行I/O或数值分析。|
|[`expand_presets`](#api-expand_presets)|在独立配置副本中合入预设片段，保留用户节点并拒绝全部生成ID冲突。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .core.binding import SignalDefinition
from .core.expression import DerivedDefinition
from .core.types import SignalDType as D
from .core.windows import WindowSpec
from .planning.checks import PlanValidationError, choice_at, duration_at, json_value, array_at, number_at, object_at, text_at
from .planning.preset_models import RoleContract, RoleBinding, PresetSpec, PresetRule, PresetCalculation, PlanFragment, CHARGE_ROLES, FAULT_ROLES, COMMAND_ROLES, CHARGE_SIGNS, PresetAggregation
from .planning.sequences import SequencePlan
from .timebase.conversion import INT64_MIN, INT64_MAX
```

</details>

<a id="api-_parameters"></a>
## `_parameters`

按kind检查工程参数，保持原数值并将时长转换为整数ns。

```python
_parameters(spec, signals=())
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。spec为PresetSpec|
|`signals`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|否|()|位置或关键字。当前信号定义，供阈值预设省略unit时从已绑定signal角色取得单位；空元组不虚构候选。|

### 返回说明

新dict，仅内部使用已校验参数，不作为公开无类型片段。

### 异常说明

PlanValidationError为缺项、未知参数、bool伪数值、非有限或错误范围。

源码：[`src/chronaxis/presets.py:26`](../../../src/chronaxis/presets.py#L26)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_condition_parameter"></a>
## `_condition_parameter`

读取代替一个布尔角色的条件表达式（FIX-RIGID-01/D1）。

```python
_condition_parameter(spec, raw, key, role, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。版本2预设；用其role_bindings核对条件与角色只写一个。|
|`raw`|dict|是|无|位置或关键字。已检查键的参数对象。|
|`key`|str|是|无|位置或关键字。参数名：alarm_condition、request_condition或response_condition。|
|`role`|str|是|无|位置或关键字。该条件代替的布尔角色名。|
|`path`|str|是|无|位置或关键字。参数对象的诊断位置。|

### 返回说明

表达式文字，没有写时为None。

### 异常说明

PlanValidationError为同时写了条件和该角色、不是文字或不是合法表达式。名称、类型由计划编译按普通规则检查。

源码：[`src/chronaxis/presets.py:84`](../../../src/chronaxis/presets.py#L84)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_charge_parameters"></a>
## `_charge_parameters`

检查充电预设的参数（PRESET-CHARGE-02，PRESET-ONE-01合并为唯一一套）。

```python
_charge_parameters(spec, path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。charge_session预设；读取其参数与已写的角色绑定。|
|`path`|str|是|无|位置或关键字。参数对象的诊断位置，各项报错写成其下的字段路径。|

### 返回说明

内部参数dict：mode_value为tuple（单值也化成一项）或None，current_min为数或None，extra_condition为文本或None，时长为整数ns，比较符、起点、能量单位为已检查的文本，compute_energy/compute_charge/session_total为bool。

### 异常说明

PlanValidationError为未知键、类型或取值错误、没有任何判定条件、mode_value与mode角色不对应，或附加条件不是合法表达式（名称与类型由计划编译继续检查）。省略值：minimum_duration为0s、current_comparison为>、duration_comparison为>=、selection_origin为onset、energy_unit为kWh、compute_energy为“绑定了voltage角色”、compute_charge为true、session_total为false。

源码：[`src/chronaxis/presets.py:106`](../../../src/chronaxis/presets.py#L106)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_mismatches"></a>
## `_mismatches`

列出转换后声明未满足的角色字段，不能用自由metadata放宽质量。

```python
_mismatches(definition, contract, *, generic_unit=False)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)|是|无|位置或关键字。definition为SignalDefinition|
|`contract`|[RoleContract](chronaxis.planning.preset_models.md#api-RoleContract)|是|无|位置或关键字。当前预设某个角色的要求，包含量纲、方向、测量位置等；与候选信号逐项比较并列出不匹配项。|
|`generic_unit`|bool|否|False|仅关键字。generic_unit允许明确同名无转换的自定义单位。|

### 返回说明

tuple[str, ...]，空表示字段契约通过，不证明真实数据正确。

### 异常说明

无主动异常；输入类型由公共解析入口证明。

源码：[`src/chronaxis/presets.py:168`](../../../src/chronaxis/presets.py#L168)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-resolve_preset_roles"></a>
## `resolve_preset_roles`

显式优先解析本次实际角色，否则按语义契约（semantic_id与semantic_contract_version）寻找唯一合格候选。

```python
resolve_preset_roles(spec: PresetSpec, signals: tuple[SignalDefinition, ...]) -> tuple[RoleBinding, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。提供PresetSpec预设声明，可用PresetSpec.from_dict({...})从必填name、preset_type、parameters，以及可选version、role_bindings的Python字典建立；完整可运行调用见预设API示例。|
|`signals`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|是|无|位置或关键字。提供本计划的SignalDefinition元组，例如tuple(item.definition for item in plan.signals)，其中plan由load_analysis_plan取得；角色引用这些定义的name，不直接填CSV列名。|

### 返回说明

各角色实际绑定到的信号（RoleBinding）组成的元组。每项记下原信号定义和找到它的方式：explicit表示由role_bindings显式指定，semantic_unique表示按语义标识找到了唯一合格的信号。

### 异常说明

PlanValidationError为类型、重复别名、未知角色、缺项、候选歧义或契约冲突。

- PlanValidationError：需要PresetSpec与SignalDefinition tuple。- PlanValidationError：signal别名重复。- PlanValidationError：threshold_excursion必须显式指定signal角色。

### 边界说明

显式别名无需semantic_id，仍检查类型/单位/方向/位置/质量；不选第一个候选。

返回类型：tuple[[RoleBinding](chronaxis.planning.preset_models.md#api-RoleBinding), ...]。

源码：[`src/chronaxis/presets.py:199`](../../../src/chronaxis/presets.py#L199)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_mode_literals"></a>
## `_mode_literals`

把充电预设的mode_value换成条件里直接比较的字面量（FIX-STATE-01）。

```python
_mode_literals(mode, values)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`mode`|[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)|是|无|位置或关键字。担任mode角色的状态信号；按其类型、valid_range与取值表核对每个状态。|
|`values`|tuple[int &#124; str, ...]|是|无|位置或关键字。mode_value中的状态，整数状态码或取值表文字。|

### 返回说明

字面量tuple，按“满足其一”使用。枚举信号为文字；数值信号为数值，一段文字对应多个码时全部列出。

### 异常说明

PlanValidationError为文字不在取值表中（含近似写法提示）、码不在枚举取值表中、对应的码全部按无效处理、枚举码与其他码共用文字，或整数码超出mode信号的整数类型与valid_range。

源码：[`src/chronaxis/presets.py:259`](../../../src/chronaxis/presets.py#L259)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-_charge_session"></a>
## `_charge_session`

展开充电预设（PRESET-CHARGE-02，PRESET-ONE-01起只有这一套）。

```python
_charge_session(spec, roles, parameters)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。充电预设；名称作为生成规则、派生、计算与汇总名称的前缀。|
|`roles`|dict[str, [SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)]|是|无|位置或关键字。已通过契约检查的角色到信号定义；mode只在写了mode_value时存在。|
|`parameters`|dict|是|无|位置或关键字。_charge_parameters检查后的参数。|

### 返回说明

PlanFragment：按需的充电电流取反与功率派生、一条持续规则、逐段能量/电量计算，以及可选的总量汇总。

### 异常说明

PlanValidationError为状态码与mode信号不符。条件按“状态码之一 且 充电电流比较门槛 且 (附加条件)”拼接，只用已校验别名、原生有限字面量与语法已检查的附加条件，交计划编译按普通表达式规则检查；充电电流为负的约定用派生“-current”统一成充电为正，再与门槛比较和积分。

源码：[`src/chronaxis/presets.py:292`](../../../src/chronaxis/presets.py#L292)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-build_preset"></a>
## `build_preset`

校验预设并展开公共声明，不执行I/O或数值分析。

```python
build_preset(spec: PresetSpec, signals: tuple[SignalDefinition, ...]) -> PlanFragment
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[PresetSpec](chronaxis.planning.preset_models.md#api-PresetSpec)|是|无|位置或关键字。提供PresetSpec预设声明，可用PresetSpec.from_dict({...})从必填name、preset_type、parameters，以及可选version、role_bindings的Python字典建立；完整可运行调用见预设API示例。|
|`signals`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|是|无|位置或关键字。提供本计划的SignalDefinition元组，例如tuple(item.definition for item in plan.signals)，其中plan由load_analysis_plan取得；角色引用这些定义的name，不直接填CSV列名。|

### 返回说明

预设展开后的配置片段（PlanFragment）：按请求生成的功率、能量、安时计算，报警规则，阈值迟滞与逐段时长，或请求响应配对。用它的to_dict()得到对应的配置字典。

### 异常说明

PlanValidationError为参数/角色契约、模式编码范围及生成ID与信号冲突。

- PlanValidationError：模式编码超出已声明dtype/valid_range。

### 流程说明

检查角色→生成简单别名DSL→构造类型化节点→拒绝当前可见ID冲突。用户其他节点/多个预设的冲突由AnalysisPlan合入时继续检查。

返回类型：[PlanFragment](chronaxis.planning.preset_models.md#api-PlanFragment)。

源码：[`src/chronaxis/presets.py:330`](../../../src/chronaxis/presets.py#L330)（行号对应 Chronaxis 0.4.0 源码）。

<a id="api-expand_presets"></a>
## `expand_presets`

在独立配置副本中合入预设片段，保留用户节点并拒绝全部生成ID冲突。

```python
expand_presets(config, signals)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|dict[str, object]|是|无|位置或关键字。调用方已复制的配置映射；本函数原地合入derived、rules、windows、calculations和sequences中的预设节点。|
|`signals`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|是|无|位置或关键字。signals为当前SignalDefinition tuple。|

### 返回说明

(PresetSpec tuple, 各预设RoleBinding tuple)，供计划保留原声明及角色追溯。

### 异常说明

PlanValidationError为预设/用户结构或生成ID与用户/其他预设重名。

- PlanValidationError：derived必须为别名对象。- PlanValidationError：节点必须包含id。

### 副作用说明

仅修改传入的局部derived/rules/windows/calculations/sequences；不修改raw_config快照或来源。

源码：[`src/chronaxis/presets.py:382`](../../../src/chronaxis/presets.py#L382)（行号对应 Chronaxis 0.4.0 源码）。
