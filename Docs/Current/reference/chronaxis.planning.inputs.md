# `chronaxis.planning.inputs`

检查来源和信号配置，建立静态定位与显式转换声明。

输入是当前配置的sources、signals数组和相对路径基准，输出SourcePlan
与SignalPlan元组。内存原行已在配置中，可核对原顺序和已出现字段；CSV
只保存有序路径和格式，不读取文件表头。时间使用明确单位、公共起点或时区，
原字段保持原文，整数值不先转浮点。valid_for声明有效值最多保持的时间，
省略时取本信号period或运行期DBC周期的三倍。
CAN支持既有单BLF profile与新ASC/原始CSV静态规格，完整原定位保存为规范字段键；
旧表格profile仍报告capability_unavailable。仅需补齐信号元数据时读取DBC，不读日志。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[CANTextSpec](chronaxis.sources.text_can_spec.md#api-CANTextSpec)、[DBCDefaults](chronaxis.planning.dbc_defaults.md#api-DBCDefaults)、[LegacyCANSpec](chronaxis.sources.can_spec.md#api-LegacyCANSpec)、[MDFDefaults](chronaxis.planning.mdf_defaults.md#api-MDFDefaults)、[MDFSignalSpec](chronaxis.sources.mdf_spec.md#api-MDFSignalSpec)、[MemoryRow](chronaxis.core.models.md#api-MemoryRow)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[SignalCSVSpec](chronaxis.sources.csv_spec.md#api-SignalCSVSpec)、[SignalDType](chronaxis.core.types.md#api-SignalDType)、[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)、[SignalPlan](chronaxis.planning.models.md#api-SignalPlan)、[SourcePlan](chronaxis.planning.models.md#api-SourcePlan)、[SourceSpec](chronaxis.core.models.md#api-SourceSpec)、[TimeType](chronaxis.core.types.md#api-TimeType)、[TimebaseSpec](chronaxis.core.models.md#api-TimebaseSpec)

## 对象导航

|对象|用途|
|---|---|
|[`decoded_dtype`](#api-decoded_dtype)|确定已解码来源（信号表CSV、内存行）省略dtype时使用的类型（FIX-DTYPE-01）。|
|[`parse_sources`](#api-parse_sources)|按声明顺序解析内存、已解码CSV或原始CAN规格，不读取分析文件。|
|[`_bit_channel`](#api-_bit_channel)|没有dbc_by_channel的文本CAN来源，从位段信号取得要解码的通道（BIT-SIGNAL-01）。|
|[`parse_signals`](#api-parse_signals)|检查原字段到简单别名的转换与有效期声明。|
|[`_parse_signals`](#api-_parse_signals)|parse_signals的正文。|
|[`require_dbc`](#api-require_dbc)|用到CAN来源的DBC前核对它写了dbc_by_channel（FRAME-CONVERT-01：只导出、转换原帧时DBC可以省略）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from hashlib import sha256
from pathlib import Path
from ..core.binding import SignalDefinition
from ..core.unit_conversion import affine_conversion, converted_dtype, require_config_version
from ..core.models import MemoryRow, SourceSpec, TimebaseSpec
from ..core.types import SignalDType, TimeType
from ..sources.csv_spec import SignalCSVSpec
from ..sources.can_spec import LegacyCANSpec
from ..sources.mdf_spec import MDFSignalSpec
from ..sources.text_can_spec import CANTextSpec
from ..legacy.records import PROFILE_ID, field_from_dict
from .diagnostic_collection import usable_node, collect_node_error
from .checks import PlanValidationError, absolute_path, array_at, canonical, choice_at, coordinate_at, file_merge_at, duration_at, fixed_zone_minutes, metadata_at, model_at, number_at, object_at, text_at, timezone_at
from .models import SignalPlan, SourcePlan
from .signal_validity import declared_valid_for
from .input_defaults import source_defaults, source_reference
from .input_paths import expand_source_files
from .dbc_defaults import DBCDefaults
from .mdf_defaults import MDFDefaults, mdf_field
from .bit_signals import bit_locator
from ..sources.frame_kinds import CAN_TEXT_SOURCES
```

</details>

<a id="api-decoded_dtype"></a>
## `decoded_dtype`

确定已解码来源（信号表CSV、内存行）省略dtype时使用的类型（FIX-DTYPE-01）。

```python
decoded_dtype(raw: dict, config: SourceSpec | SignalCSVSpec, field: str, path: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。当前信号配置，只读取choices。|
|`config`|[SourceSpec](chronaxis.core.models.md#api-SourceSpec) &#124; [SignalCSVSpec](chronaxis.sources.csv_spec.md#api-SignalCSVSpec)|是|无|位置或关键字。来源规格；SourceSpec为内存来源，其余按信号表CSV处理。|
|`field`|str|是|无|位置或关键字。信号对应的原字段名。|
|`path`|str|是|无|位置或关键字。当前信号的配置位置，用于报错。|

### 返回说明

str。SignalDType的取值文本，规则依次为：1. 填了choices：目标全部是文字为enum，全部是真假值为bool（与CAN信号相同）。2. 内存来源：按该字段各行的原生类型定。全部是真假值为bool；全部是整数为int64，有值超过int64上限且没有负数时为uint64；整数和小数都有、或只有小数为float64；没有任何非空值（含空来源、字段从未出现）为float64。3. 信号表CSV：float64。检查配置时不读文件，不按内容猜类型。

### 异常说明

PlanValidationError: 内存字段含文字，或真假值与数字混在同一字段，无法确定类型。

### 边界说明

只读取配置中已有的内存行，不读取CSV或日志，不加载DBC；不修改任何输入。内存行的None表示缺失，不参与定类型。超出64位的整数仍定为整数类型，逐点规范化时记为溢出。

返回类型：str。

源码：[`src/chronaxis/planning/inputs.py:43`](../../../src/chronaxis/planning/inputs.py#L43)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_sources"></a>
## `parse_sources`

按声明顺序解析内存、已解码CSV或原始CAN规格，不读取分析文件。

```python
parse_sources(value, base: Path, bit_users: 'dict | None'=None) -> tuple[SourcePlan, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。sources配置数组，每项含名称、来源种类和时间声明。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对CSV、BLF及DBC路径的词法解释基准。|
|`bit_users`|dict &#124; None|否|None|位置或关键字。bit_signals.bit_signal_users的结果，{来源名: [(通道原值或None, 配置位置), ...]}， 列出用了位段信号（field.bits，BIT-SIGNAL-01）的来源；None或空表示没有位段信号。|

### 返回说明

tuple[SourcePlan, ...]。至少含一个来源；路径转为绝对定位并保留原顺序。内存原行按声明顺序构造，CSV/CAN仅构造配置，文件、表头及DBC尚未核实。

### 异常说明

PlanValidationError: 字段、格式、名称、时序、时间基准或来源能力错误，保存对应配置位置；未接入来源使用capability_unavailable错误码。

### 副作用说明

不打开CSV或DBC；地区时区解析可能访问本机时区数据库。

返回类型：tuple[[SourcePlan](chronaxis.planning.models.md#api-SourcePlan), ...]。

源码：[`src/chronaxis/planning/inputs.py:93`](../../../src/chronaxis/planning/inputs.py#L93)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_bit_channel"></a>
## `_bit_channel`

没有dbc_by_channel的文本CAN来源，从位段信号取得要解码的通道（BIT-SIGNAL-01）。

```python
_bit_channel(users: 'list | tuple', raw: dict, path: str) -> 'int | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`users`|list &#124; tuple|是|无|位置或关键字。users为这个来源里位段信号的(通道原值或None, 通道的配置位置)|
|`raw`|dict|是|无|位置或关键字。raw为来源配置|
|`path`|str|是|无|位置或关键字。path为来源的配置位置。|

### 返回说明

0基通道；来源写了dbc_by_channel、没有位段信号，或位段信号都没写通道时为None（都没写通道的情况由parse_signals在信号位置报“要写channel”）。

### 异常说明

PlanValidationError为通道写法不合法，或同一来源的位段信号写了不同的通道。

返回类型：int &#124; None。

源码：[`src/chronaxis/planning/inputs.py:300`](../../../src/chronaxis/planning/inputs.py#L300)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-parse_signals"></a>
## `parse_signals`

检查原字段到简单别名的转换与有效期声明。

```python
parse_signals(value, sources: tuple[SourcePlan, ...], *, config_version: int=4, enum_codes=(), state_text=()) -> tuple[SignalPlan, ...]
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。signals配置数组，显式声明来源、原字段、类型、单位和valid_for。|
|`sources`|tuple[[SourcePlan](chronaxis.planning.models.md#api-SourcePlan), ...]|是|无|位置或关键字。当前计划已经解析的来源。|
|`config_version`|int|否|4|仅关键字。当前仅支持4；只在两个系数都缺省时自动推导。|
|`enum_codes`|tuple|否|()|仅关键字。被 enum_code 明确引用的枚举别名；普通标签比较不需要原码。|
|`state_text`|tuple|否|()|仅关键字。与状态文字比较的信号名（FIX-STATE-01）；只为这些数值CAN信号读取DBC取值表。|

### 返回说明

tuple[SignalPlan, ...]。保持信号顺序，choices原编码类型保留，valid_for转为正整数纳秒；缺省且等待DBC时保存None，转换和可选语义按核心模型检查。

### 异常说明

PlanValidationError: 结构、来源、字段、类型、单位、有效期或转换契约错误。

### 边界说明

非空内存可检查字段；CSV/CAN日志不读。缺省CAN元数据只读取DBC。本函数保存有效期声明，不保持信号值或执行过期判断。

返回类型：tuple[[SignalPlan](chronaxis.planning.models.md#api-SignalPlan), ...]。

源码：[`src/chronaxis/planning/inputs.py:319`](../../../src/chronaxis/planning/inputs.py#L319)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_parse_signals"></a>
## `_parse_signals`

parse_signals的正文。

```python
_parse_signals(value: list, sources: tuple, source_map: dict, defaults: DBCDefaults, measured: MDFDefaults, config_version: int, enum_codes: object, state_text: object) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|list|是|无|位置或关键字。signals的内容；sources (tuple): 全部来源；config_version (int): 配置版本；enum_codes (object): 被enum_code明确引用的状态信号名；|
|`sources`|tuple|是|无|位置或关键字。sources (tuple): 全部来源|
|`source_map`|dict|是|无|位置或关键字。来源名→来源；defaults (DBCDefaults): 本次编译共用的DBC；measured (MDFDefaults): 本次编译共用的测量文件；|
|`defaults`|[DBCDefaults](chronaxis.planning.dbc_defaults.md#api-DBCDefaults)|是|无|位置或关键字。defaults (DBCDefaults): 本次编译共用的DBC|
|`measured`|[MDFDefaults](chronaxis.planning.mdf_defaults.md#api-MDFDefaults)|是|无|位置或关键字。measured (MDFDefaults): 本次编译共用的测量文件|
|`config_version`|int|是|无|位置或关键字。config_version (int): 配置版本|
|`enum_codes`|object|是|无|位置或关键字。enum_codes (object): 被enum_code明确引用的状态信号名|
|`state_text`|object|是|无|位置或关键字。与状态文字比较的信号名；后五项的细节见parse_signals。|

### 返回说明

SignalPlan元组。

### 异常说明

PlanValidationError。

返回类型：tuple。

源码：[`src/chronaxis/planning/inputs.py:348`](../../../src/chronaxis/planning/inputs.py#L348)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-require_dbc"></a>
## `require_dbc`

用到CAN来源的DBC前核对它写了dbc_by_channel（FRAME-CONVERT-01：只导出、转换原帧时DBC可以省略）。

```python
require_dbc(sources: 'Iterable[SourcePlan]', name: str, user: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sources`|Iterable[[SourcePlan](chronaxis.planning.models.md#api-SourcePlan)]|是|无|位置或关键字。计划里按配置先后排列的来源。|
|`name`|str|是|无|位置或关键字。被用到的来源名。|
|`user`|str|是|无|位置或关键字。用到它的配置项说明，例如“信号pack_current”，写进报错。|

### 返回说明

None（来源不是CAN、不存在或写了DBC时都不报错，其余检查由调用方负责）。

### 异常说明

PlanValidationError，位置为$.sources[序号].dbc_by_channel，说明是哪个配置项要按DBC解码这个来源的报文。

返回类型：None。

源码：[`src/chronaxis/planning/inputs.py:540`](../../../src/chronaxis/planning/inputs.py#L540)（行号对应 Chronaxis 0.7.0 源码）。
