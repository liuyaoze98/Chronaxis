# `chronaxis.results.manifest`

定义运行清单和输出清单。运行清单记录配置、实际输入、时间解释、使用的实现及资源统计；输出清单记录发布后的文件和状态。未取得的信息保留为空，不把空值解释为检查通过。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AggregationPlan](chronaxis.planning.aggregations.md#api-AggregationPlan)、[AnalysisOutcome](chronaxis.results.analysis_outcome.md#api-AnalysisOutcome)、[CANFrameFormatNotice](chronaxis.results.can_metadata.md#api-CANFrameFormatNotice)、[CANSourceMetadata](chronaxis.results.can_metadata.md#api-CANSourceMetadata)、[CANUnitCheck](chronaxis.results.can_metadata.md#api-CANUnitCheck)、[InputDiagnostic](chronaxis.results.input_diagnostics.md#api-InputDiagnostic)、[Interval](chronaxis.core.models.md#api-Interval)、[LegacyCANField](chronaxis.legacy.records.md#api-LegacyCANField)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PresetBindingMetadata](chronaxis.results.binding_metadata.md#api-PresetBindingMetadata)、[PresetRoleMetadata](chronaxis.results.binding_metadata.md#api-PresetRoleMetadata)、[QualityFlag](chronaxis.core.types.md#api-QualityFlag)、[RuleOutcome](chronaxis.results.analysis_outcome.md#api-RuleOutcome)、[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition)、[SummaryThresholdDuration](chronaxis.results.threshold_metadata.md#api-SummaryThresholdDuration)、[TextCANSourceMetadata](chronaxis.results.text_can_metadata.md#api-TextCANSourceMetadata)、[ThresholdDurationMetadata](chronaxis.results.threshold_metadata.md#api-ThresholdDurationMetadata)

## 对象导航

|对象|用途|
|---|---|
|[`RunMetadata`](#api-RunMetadata)|保存一次运行的身份、实际计算后端、时间解释及诊断摘要。通常从仍打开的AnalysisResult.metadata读取，不需要自行构造。来源明细字段是可选模型：只有调用方提供真实读取明细时才有内容。当前AnalysisRunner没有填充can_sources和text_can_sources，两者保持空元组；这不表示没有读取CAN文件，也不表示DBC已经校验。to_dict的摘要与详细模式见下方方法说明。|
|[`RunMetadata.__post_init__`](#api-RunMetadata-__post_init__)|验证清单文本与明确会话范围，不访问外部输入。|
|[`RunMetadata.estimated_bytes`](#api-RunMetadata-estimated_bytes)|在asdict/JSON复制前估算元数据与其临时对象开销。|
|[`RunMetadata._transition_times`](#api-RunMetadata-_transition_times)|把跳转规则的时间差写成按规则名索引的JSON对象。|
|[`RunMetadata.to_dict`](#api-RunMetadata-to_dict)|返回独立JSON兼容元数据，调用侧必须先预留estimated_bytes。|
|[`_metadata_size`](#api-_metadata_size)|统计已校验元数据树的基础对象大小，不产生转换树。|
|[`OutputManifest`](#api-OutputManifest)|保存成功发布目录、清单和固定白名单表行数；legacy只在启用时出现。|
|[`OutputManifest.__post_init__`](#api-OutputManifest-__post_init__)|校验返回清单身份，不凭构造调用证明目录已发布。|
|[`ExportManifest`](#api-ExportManifest)|独立信号或原帧导出的实际输出路径；调用者无需猜测时间文件名。|
|[`ExportManifest.__post_init__`](#api-ExportManifest-__post_init__)|核对实际路径类型和所属目录。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, asdict, field, fields
from datetime import datetime
from math import isfinite, isnan
from pathlib import Path
from sys import getsizeof
from .._version import software_version
from ..core.validation import require_text, require_identifier
from ..core.models import Interval
from ..core.binding import SignalDefinition
from ..core.types import QualityFlag
from .binding_metadata import PresetBindingMetadata, PresetRoleMetadata
from .can_metadata import CANSourceMetadata, CANUnitCheck, CANFrameFormatNotice
from .text_can_metadata import TextCANSourceMetadata
from .threshold_metadata import ThresholdDurationMetadata, SummaryThresholdDuration
from .input_diagnostics import InputDiagnostic
from .analysis_outcome import AnalysisOutcome, RuleOutcome
from ..legacy.records import LegacyCANField
```

</details>

<a id="api-RunMetadata"></a>
## `RunMetadata`

保存一次运行的身份、实际计算后端、时间解释及诊断摘要。通常从仍打开的AnalysisResult.metadata读取，不需要自行构造。来源明细字段是可选模型：只有调用方提供真实读取明细时才有内容。当前AnalysisRunner没有填充can_sources和text_can_sources，两者保持空元组；这不表示没有读取CAN文件，也不表示DBC已经校验。to_dict的摘要与详细模式见下方方法说明。

```python
RunMetadata(run_id: str, input_identity: str | None, plan_hash: str, backend: str, config_version: int, source_time_interpretation: str, session_boundaries: tuple[tuple[str, int, int], ...], started_at: str, mapping_hashes: tuple[str, ...] = (), dbc_hashes: tuple[str, ...] = (), parsing_policy: str = 'decoded-results', dependency_versions: tuple[tuple[str, str], ...] = (), limitations: tuple[str, ...] = (), software_version: str = <factory>, device_label: str = 'pending', signal_bindings: tuple[chronaxis.core.binding.SignalDefinition, ...] = (), preset_bindings: tuple[chronaxis.results.binding_metadata.PresetBindingMetadata, ...] = (), can_sources: tuple[chronaxis.results.can_metadata.CANSourceMetadata, ...] = (), session_ids: tuple[str, ...] = (), text_can_sources: tuple[chronaxis.results.text_can_metadata.TextCANSourceMetadata, ...] = (), threshold_durations: tuple[chronaxis.results.threshold_metadata.SummaryThresholdDuration, ...] = (), detailed_diagnostics: bool = False, retain_work: bool = False, input_diagnostics: tuple[chronaxis.results.input_diagnostics.InputDiagnostic, ...] = (), trace_requested: bool = False, integrity_diagnostics: bool = False, frame_format_notices: tuple[tuple[str, chronaxis.results.can_metadata.CANFrameFormatNotice], ...] = (), analysis_outcome: chronaxis.results.analysis_outcome.AnalysisOutcome | None = None, aggregation_definitions: tuple = (), process_count: int = 1, worker_process_count: int = 0, selection_origins: tuple[tuple[str, str], ...] = (), file_merge_notes: tuple[str, ...] = (), transition_times: tuple[tuple[str, int, bool, bool, int | None], ...] = (), time_condition_notes: tuple[str, ...] = (), frame_edits: tuple[dict, ...] = (), frame_protection: tuple[dict, ...] = (), event_report: object = None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`run_id`|str|是|无|本次运行唯一标识，与发布清单及资源事实关联。|
|`input_identity`|str &#124; None|是|无|读取实际输入的追溯摘要；None表示本运行没有提供该摘要，不能据此判断输入内容已核验。|
|`plan_hash`|str|是|无|计划声明的SHA-256身份，实际后端覆盖另行记录。|
|`backend`|str|是|无|本次实际采用的数值实现reference或numpy；auto计划也记录选择后的值，不改变历史结果。|
|`config_version`|int|是|无|本次实际分析配置的结构版本，仅接受原生整数4；不是预设version，也不是软件版本。版本1及布尔值均被拒绝。|
|`source_time_interpretation`|str|是|无|来源时间解释文本，说明坐标、单位及转换约定。|
|`session_boundaries`|tuple[tuple[str, int, int], ...]|是|无|记录实际会话边界，每项为(session_id,start_ns,end_ns)，时间为整数纳秒、范围左闭右开。由执行器取得，空元组表示未建立这些边界，不能当作已观测零时长。|
|`started_at`|str|是|无|记录本次运行开始时间，由执行器生成带时区的ISO8601文本，例如2026-10-27T19:00:00+08:00；不是数据中第一条采样时间。|
|`mapping_hashes`|tuple[str, ...]|否|()|实际映射身份摘要元组；不涉及时为空，空值不等于已验。|
|`dbc_hashes`|tuple[str, ...]|否|()|实际DBC摘要元组；不涉及时为空。|
|`parsing_policy`|str|否|'decoded-results'|本次采用的解析/接入政策名称。|
|`dependency_versions`|tuple[tuple[str, str], ...]|否|()|实际记录的依赖(name,version)元组。|
|`limitations`|tuple[str, ...]|否|()|本次已知限制文本元组，发布时保持可见。|
|`software_version`|str|否|调用 software_version() 生成|软件发行版本文本；省略时在每次构造RunMetadata时读取当前这份源码或安装包的版本，已构造对象不改写。与设计版本、配置版本分开；显式传入的历史版本保持原值。|
|`device_label`|str|否|'pending'|实际内容来源设备标签，使用用户提供的非空文本；不根据文件所在路径猜测。|
|`signal_bindings`|tuple[[SignalDefinition](chronaxis.core.binding.md#api-SignalDefinition), ...]|否|()|本次实际完整定义，不含样本或输入行。|
|`preset_bindings`|tuple[[PresetBindingMetadata](chronaxis.results.binding_metadata.md#api-PresetBindingMetadata), ...]|否|()|原预设种类及最终角色。|
|`can_sources`|tuple[[CANSourceMetadata](chronaxis.results.can_metadata.md#api-CANSourceMetadata), ...]|否|()|保存CANSourceMetadata对象元组，每项描述sclicer-functions-v1单BLF读取的来源名、原文件与DBC路径、通道、帧数、首末时间和单位检查等。由构造RunMetadata的调用方显式传入，当前公开AnalysisRunner不填充，默认()表示未提供此类明细，不表示没有CAN输入。确有元素时可用metadata.can_sources[0].source和.frame_count读取；先检查元组非空。|
|`session_ids`|tuple[str, ...]|否|()|无时间请求仍明确会话身份，绝不伪造边界。|
|`text_can_sources`|tuple[[TextCANSourceMetadata](chronaxis.results.text_can_metadata.md#api-TextCANSourceMetadata), ...]|否|()|保存TextCANSourceMetadata对象元组，每项描述can-text-v1读取的来源、inputs中的(path, parser, offset_ns)、DBC摘要、记录数和观测时间。由调用方显式提供，当前公开AnalysisRunner不填充；默认()表示未提供此类明细。确有元素时可用metadata.text_can_sources[0].inputs和.record_count读取；不能把空元组理解为输入为空。|
|`threshold_durations`|tuple[[SummaryThresholdDuration](chronaxis.results.threshold_metadata.md#api-SummaryThresholdDuration), ...]|否|()|读取阈值预设的累计时长摘要元组；每项SummaryThresholdDuration包含preset_id、rule_id、value、unit和status。partial的value是已知部分秒数，不能当作完整总时长；无此预设时为空元组。|
|`detailed_diagnostics`|bool|否|False|记录是否在清单中序列化额外详细诊断。True包含相应明细，False使用摘要；这是结果模型字段，公开Runner返回的设置不能靠修改此字段补做分析。|
|`retain_work`|bool|否|False|显式现场留存请求，不默认保留工作文件。|
|`input_diagnostics`|tuple[[InputDiagnostic](chronaxis.results.input_diagnostics.md#api-InputDiagnostic), ...]|否|()|仅按请求记录同次所需输入范围。|
|`trace_requested`|bool|否|False|记录本次是否请求输入逐条追溯：True对应diagnostics.trace开启，False不请求；实际记录通过结果追溯迭代器读取。|
|`integrity_diagnostics`|bool|否|False|记录本次是否请求输入完整性摘要：True对应diagnostics.integrity开启，False不请求；它与逐条追溯开关独立。|
|`frame_format_notices`|tuple[tuple[str, [CANFrameFormatNotice](chronaxis.results.can_metadata.md#api-CANFrameFormatNotice)], ...]|否|()|同次已核差异始终提示，独立于可选诊断。|
|`analysis_outcome`|[AnalysisOutcome](chronaxis.results.analysis_outcome.md#api-AnalysisOutcome) &#124; None|否|None|同次执行累计的AnalysisOutcome或None：逐规则说明有事件、条件未成立、未达到时长、无观测或数据不足，并分别统计complete/partial/indeterminate指标行。None表示该路径未提供概况，不能当作无事件；completed只说明执行结束。无二次输入扫描或逐条追溯。|
|`aggregation_definitions`|tuple[[AggregationPlan](chronaxis.planning.aggregations.md#api-AggregationPlan), ...]|否|()|本次运行使用的聚合定义及总体政策。非空时随清单序列化，省略时不增加该字段。|
|`process_count`|int|否|1|本次生效的文件工作进程上限，正整数；已计入命令行或Python调用对该值的覆盖，不等于实际启动数。|
|`worker_process_count`|int|否|0|实际启动并完成读取或计算的文件工作进程数，取值在0与process_count之间；0表示全部在主进程内完成。|
|`selection_origins`|tuple[tuple[str, str], ...]|否|()|被事件计算引用的持续条件规则及实际统计起点，每项为(规则名, onset或confirmed)元组；没有这类规则时为空元组。写入清单时成为规则名到起点的对象。|
|`file_merge_notes`|tuple[str, ...]|否|()|本次运行文件在时间上怎么接的说明与警告：没写file_merge而按先后读的原因、move_to_follow每个文件挪了多少、ASC相对时间分卷自动补的偏移等，每项一句文字；没有可说明的事项时为空元组。|
|`transition_times`|tuple[tuple[str, int, bool, bool, int &#124; None], ...]|否|()|每条跳转规则（transition）一项：(规则名, 跳转时刻晚于事件开始的纳秒数, 结果是否为一段, 是否检测掉线, 最后一次更新早于跳转时刻的纳秒数或None)；没有跳转规则时为空元组。写入清单时成为规则名到这些时间差的对象。|
|`time_condition_notes`|tuple[str, ...]|否|()|规则条件里每个时间比较实际换算到的分析时间（TIME-COND-01），英文，每个比较一行；没有时间比较时为空元组，有内容时始终输出。|
|`frame_edits`|tuple[dict, ...]|否|()|原帧导出里每条改写一项（CAN-TOOLS-03）：edit（第几条）、where、text、when、frames（hit、changed、unchanged、other_branch、not_only_if、too_short、overridden、first_ns、last_ns；按取值表、波形取值或相加相乘时另有与转换记录相同的几项，如outside_table、clamped、max_rounding、written）及可选table（取值文件）、note；没有改写时为空元组，有内容时始终输出。|
|`frame_protection`|tuple[dict, ...]|否|()|打开计数器与校验码校正时每个报文一项（CAN-TOOLS-03/C3）：protection（第几项）、where、text、message、algorithm、frames（frames、renumbered、recalculated、short、checked、mismatched、counted、gaps）与warning（原文件里不符的帧超过一半时的提醒，否则为None）；没打开校正时为空元组，有内容时始终输出。|
|`event_report`|object|否|None|请求了事件报告时写报告所需的事实（输入文件的时间范围与规则说明）；没有请求时为None。只供写报告用，不写进清单JSON。|

源码：[`src/chronaxis/results/manifest.py:29`](../../../src/chronaxis/results/manifest.py#L29)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunMetadata-__post_init__"></a>
### `RunMetadata.__post_init__`

验证清单文本与明确会话范围，不访问外部输入。

```python
RunMetadata.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

TypeError/ValueError为结构或事实格式错误。

本函数直接报告的具体错误：

- `ValueError`：`The result manifest needs a real reference/numpy backend and config version 1` - `ValueError`：`started_at must have a time zone` - `TypeError`：`session_boundaries must be a tuple` - `TypeError`：`Dependency versions must be (name, version) tuples` - `TypeError`：`The contribution output manifest needs ContributionOutputMetadata or None` - `TypeError`：`Run bindings must be tuples of SignalDefinition and PresetBindingMetadata` - `ValueError`：`Run bindings cannot repeat an alias` - `ValueError`：`Run bindings cannot repeat a preset ID` - `ValueError`：`Final preset roles must refer to signal aliases in this manifest` - `TypeError`：`Threshold summaries must be a tuple of ThresholdDurationMetadata` - `ValueError`：`Threshold summaries must match the presets and generated rules of this run, without duplicates` - `TypeError`：`Independent session identities must be a tuple without duplicates` - `TypeError`：`The text CAN manifest needs a tuple of TextCANSourceMetadata` - `ValueError`：`Duplicate source in the text CAN manifest` - `TypeError`：`The CAN run manifest needs a tuple of CANSourceMetadata` - `ValueError`：`Duplicate source in the CAN run manifest` - `TypeError`：`A session boundary must be (session_id, start, end)` - `TypeError`：`Manifest session boundaries must be int nanoseconds` - `TypeError`：`Manifest mappings and limits must be tuples of non-empty text` - `ValueError`：`Wrong session in the text CAN manifest` - `ValueError`：`The text CAN unit list must cover the real bindings` - `ValueError`：`A CAN run manifest session is not in this run's session_boundaries` - `ValueError`：`The CAN unit list must cover exactly the aliases bound from this source in this run` - `ValueError`：`CAN unit check alias, source or input_unit differs from this run's declaration` - `ValueError`：`A CAN frame format note must match the full location of a signal in this run` - `ValueError`：`The requested fixed decode set must cover the fields bound in this run and their source channels`

返回类型：None。

源码：[`src/chronaxis/results/manifest.py:84`](../../../src/chronaxis/results/manifest.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunMetadata-estimated_bytes"></a>
### `RunMetadata.estimated_bytes`

在asdict/JSON复制前估算元数据与其临时对象开销。

```python
RunMetadata.estimated_bytes() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

转换成字典时预计占用的字节数，宁大勿小，用于事先申请内存预算。

#### 异常说明

无，类型已经校验。

返回类型：int。

源码：[`src/chronaxis/results/manifest.py:246`](../../../src/chronaxis/results/manifest.py#L246)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunMetadata-_transition_times"></a>
### `RunMetadata._transition_times`

把跳转规则的时间差写成按规则名索引的JSON对象。

```python
RunMetadata._transition_times() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

{规则名: {jump_after_start_ns: 跳转时刻晚于事件开始的纳秒数}}；检测掉线的规则另有last_update_before_jump_ns（最后一次更新早于跳转时刻的纳秒数，本次没有发生掉线时为null）。

#### 异常说明

无，字段已在构造时校验。

返回类型：dict。

源码：[`src/chronaxis/results/manifest.py:258`](../../../src/chronaxis/results/manifest.py#L258)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RunMetadata-to_dict"></a>
### `RunMetadata.to_dict`

返回独立JSON兼容元数据，调用侧必须先预留estimated_bytes。

```python
RunMetadata.to_dict() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

可以直接写成JSON的字典。默认（detailed_diagnostics为false）只含运行摘要和适用的可选摘要；即使有信号绑定、预设绑定或CAN来源的详情，也不输出这些键。设为true时展开详细内容，空的可选明细仍然省略。两种情况的键见[运行清单](../results.md#metadata-output)。

#### 异常说明

无预期异常；调用方须在复制前承担estimated_bytes预算。

返回类型：dict。

源码：[`src/chronaxis/results/manifest.py:268`](../../../src/chronaxis/results/manifest.py#L268)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_metadata_size"></a>
## `_metadata_size`

统计已校验元数据树的基础对象大小，不产生转换树。

```python
_metadata_size(value) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。结果清单中的元数据字段或嵌套结构，用于估算其占用内存。|

### 返回说明

基础bytes估算。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/manifest.py:397`](../../../src/chronaxis/results/manifest.py#L397)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-OutputManifest"></a>
## `OutputManifest`

保存成功发布目录、清单和固定白名单表行数；legacy只在启用时出现。

html_report是给人看的HTML报告（HTML-REPORT-01）；没有写时为None。它不在output_files里，读结果的程序不必跳过它。

```python
OutputManifest(run_id: str, output_dir: pathlib.Path, manifest_path: pathlib.Path, output_files: tuple[pathlib.Path, ...], row_counts: tuple[tuple[str, int], ...], status: str = 'completed', html_report: 'Path | None' = None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`run_id`|str|是|无|本次运行唯一标识，与发布清单及资源事实关联。|
|`output_dir`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|已经成功发布的结果目录绝对Path。|
|`manifest_path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|本次实际运行清单的绝对Path，文件名含时间后缀；读取它而不是拼固定文件名。|
|`output_files`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), ...]|是|无|本次实际发布的文件路径元组。|
|`row_counts`|tuple[tuple[str, int], ...]|是|无|各固定结果表的实际行数记录。|
|`status`|str|否|'completed'|本次发布结果状态，成功为completed。|
|`html_report`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|给人看的HTML报告“run_report_<时间后缀>.html”的路径，时间后缀与清单相同；没有写报告时为None。它不在output_files里。|

源码：[`src/chronaxis/results/manifest.py:424`](../../../src/chronaxis/results/manifest.py#L424)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-OutputManifest-__post_init__"></a>
### `OutputManifest.__post_init__`

校验返回清单身份，不凭构造调用证明目录已发布。

```python
OutputManifest.__post_init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

TypeError/ValueError为字段错误。

本函数直接报告的具体错误：

- `ValueError`：`OutputManifest needs completed and a Path` - `TypeError`：`Output paths must be a tuple of Path` - `ValueError`：`Output row counts need known tables and non-negative int values`

返回类型：None。

源码：[`src/chronaxis/results/manifest.py:438`](../../../src/chronaxis/results/manifest.py#L438)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ExportManifest"></a>
## `ExportManifest`

独立信号或原帧导出的实际输出路径；调用者无需猜测时间文件名。

```python
ExportManifest(output_dir: pathlib.Path, manifest_path: pathlib.Path, output_files: tuple[pathlib.Path, ...]) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`output_dir`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|本次导出所在目录，可以含有旧结果。|
|`manifest_path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|本次带时间后缀的完成清单Path，直接使用实际返回路径。|
|`output_files`|tuple[[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path), ...]|是|无|本次导出的数据文件Path元组，不含由manifest_path单独提供的完成清单。|

源码：[`src/chronaxis/results/manifest.py:457`](../../../src/chronaxis/results/manifest.py#L457)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ExportManifest-__post_init__"></a>
### `ExportManifest.__post_init__`

核对实际路径类型和所属目录。

```python
ExportManifest.__post_init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

类型或路径错，不访问文件。

源码：[`src/chronaxis/results/manifest.py:464`](../../../src/chronaxis/results/manifest.py#L464)（行号对应 Chronaxis 0.7.0 源码）。
