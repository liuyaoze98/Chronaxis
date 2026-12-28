# `chronaxis.can_convert_signals`

转换配置里只给按信号改写用的项（CAN-TOOLS-03/A1、B1）：DBC、改写与校正开关；以及“一份配置只写一种输出”。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第四节，决定见Docs/Decisions/CAN-TOOLS-03.md第1、2、15、23项。

做什么:
    - 转换配置原来不接受dbc_by_channel（转换不解码）。现在写了改写（outputs.can_frames.edits）时接受它；没写改写却写了dbc_by_channel时报错，
      说明DBC只用于解码导出（chronaxis can decode）与改写，避免以为它起了作用。
    - outputs.can_frames.fix_counter_checksum（计数器与校验码校正的开关）与protection只用于改写，没写edits时写了报错；
      打开校正时protection的检查与编码在results.frame_protection.read_protection（与分析配置共用，C3）。
    - one_output：一份配置只写一种输出（决定第23项）——can_frames写报文文件，由chronaxis can convert运行；decoded_csv、decoded_mf4写解码后的值，
      由chronaxis can decode运行；同写几样报错，写错了命令时提示该用哪个命令。转换与解码导出两个命令共用这一条检查。
输入: 来源里dbc_by_channel的原值（由调用方从来源里取下）、outputs的原对象、配置文件所在的目录。
输出: 去掉了改写各项的can_frames（交给原来的转换流程，转换计划不认得这些项），以及SignalOptions。
现状: 改写（C1）与计数器、校验码的校正（C3）都已接上：校正由FrameEditSet在套用改写之后按写出先后做（results.frame_protection）。
约束: 只读DBC定义与改写的取值文件，不读报文文件；没写这些项的转换配置，读法与结果与原来完全相同。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)、[FrameEditSet](chronaxis.results.frame_edit.md#api-FrameEditSet)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`SignalOptions`](#api-SignalOptions)|转换配置里改写用的项，检查过写法。|
|[`SignalOptions.active`](#api-SignalOptions-active)|是否写了改写。|
|[`SignalOptions.edit_set`](#api-SignalOptions-edit_set)|建立写出用的改写集合。|
|[`one_output`](#api-one_output)|核对outputs只写了一种输出，而且这种输出由当前命令运行（决定第23项）。|
|[`read_signal_options`](#api-read_signal_options)|核对转换配置里改写用的项，并把它们从can_frames里取下。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from pathlib import Path
from .planning.checks import PlanValidationError
```

</details>

<a id="api-SignalOptions"></a>
## `SignalOptions`

转换配置里改写用的项，检查过写法。

都没写时dbcs为空、edits为空元组、其余为None。

```python
class SignalOptions
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dbcs`|[DbcChannels](chronaxis.planning.frame_signals.md#api-DbcChannels)|是|无|各通道的DBC（planning.frame_signals.DbcChannels）；没写dbc_by_channel时为空。|
|`edits`|tuple|是|无|results.frame_edit.EditRequest元组，按列出的先后；没写edits时为空元组。|
|`fix_counter_checksum`|bool &#124; None|是|无|计数器与校验码校正的开关；没写时为None（等于false）。|
|`protection`|object|是|无|打开校正时为results.frame_protection.ProtectionSet；没打开时为None。|

源码：[`src/chronaxis/can_convert_signals.py:28`](../../../src/chronaxis/can_convert_signals.py#L28)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalOptions-active"></a>
### `SignalOptions.active`

是否写了改写。

```python
SignalOptions.active: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/can_convert_signals.py:40`](../../../src/chronaxis/can_convert_signals.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalOptions-edit_set"></a>
### `SignalOptions.edit_set`

建立写出用的改写集合。

```python
SignalOptions.edit_set(intervals: tuple, starts: 'tuple | None'=None) -> 'FrameEditSet'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`intervals`|tuple|是|无|位置或关键字。与edits一一对应的分析时间范围；starts (tuple &#124; None): 与edits一一对应，各时间段的起点在文件记录的时间里是多少， 有取值表从时间段的开始算起时必须给出（两项都见results.frame_edit.FrameEditSet）。|
|`starts`|tuple &#124; None|否|None|位置或关键字。starts (tuple &#124; None): 与edits一一对应，各时间段的起点在文件记录的时间里是多少，     有取值表从时间段的开始算起时必须给出（两项都见results.frame_edit.FrameEditSet）。|

#### 返回说明

FrameEditSet。

#### 异常说明

ValueError为该给starts却没给。

返回类型：[FrameEditSet](chronaxis.results.frame_edit.md#api-FrameEditSet)。

源码：[`src/chronaxis/can_convert_signals.py:44`](../../../src/chronaxis/can_convert_signals.py#L44)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-one_output"></a>
## `one_output`

核对outputs只写了一种输出，而且这种输出由当前命令运行（决定第23项）。

```python
one_output(outputs: object, command: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`outputs`|object|是|无|位置或关键字。配置里outputs的原值。|
|`command`|str|是|无|位置或关键字。当前命令，'convert'或'decode'。|

### 返回说明

None（outputs不是对象时不查，由调用方的结构检查报错）。

### 异常说明

PlanValidationError为写了几种；convert遇到decoded_csv或decoded_mf4；decode遇到只有can_frames。两样都没写时不在这里报（由调用方按各自必填的项报缺项）。

返回类型：None。

源码：[`src/chronaxis/can_convert_signals.py:55`](../../../src/chronaxis/can_convert_signals.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_signal_options"></a>
## `read_signal_options`

核对转换配置里改写用的项，并把它们从can_frames里取下。

```python
read_signal_options(dbc: object, outputs: dict, base: Path, budget: 'ResourceBudget | None'=None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`dbc`|object|是|无|位置或关键字。来源里dbc_by_channel的原值（调用方已从来源里取下）；没写时为None。|
|`outputs`|dict|是|无|位置或关键字。转换配置outputs的原对象（已核对只含can_frames；不修改）。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。相对路径的基准目录（配置文件所在的目录），DBC与取值文件都相对它。|
|`budget`|ResourceBudget &#124; None|否|None|位置或关键字。改写的取值文件里的点计入它的内存额度；None时按省略execution.memory_budget_bytes的额度。|

### 返回说明

(can_frames, SignalOptions)：can_frames去掉了edits、fix_counter_checksum、protection（新dict；不是对象时原样返回，由调用方报错）。

### 异常说明

PlanValidationError为没写edits却写了fix_counter_checksum或protection；fix_counter_checksum不是true或false；没写edits却写了dbc_by_channel；DBC读不了；改写的写法或信号位置不对；校正的写法不对（见results.frame_protection.read_protection）。检查的先后: 先查这些项是否放对了地方（不加载DBC），再加载DBC，最后逐条查改写。

返回类型：tuple。

源码：[`src/chronaxis/can_convert_signals.py:81`](../../../src/chronaxis/can_convert_signals.py#L81)（行号对应 Chronaxis 0.7.0 源码）。
