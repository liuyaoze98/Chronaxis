# `chronaxis.planning.bit_signals`

计划编译里位段信号（BIT-SIGNAL-01）的配置处理，不读DBC、报文或任何文件。

2026-12-17 | [school] liuyaoze。

输入: 配置的signals数组（含“同一报文一组信号”的写法）与sources数组的原始对象。
输出:
    - bit_locator：把一个信号定位里的bits换成定位模型认得的signal文字（sources.bit_fields.BitField.name）。
    - bit_signal_users：在来源编译之前，先找出每个来源里位段信号写的通道。来源编译要靠它决定两件事：
      纯BLF来源改用通用的ASC/BLF读取入口；没有dbc_by_channel的来源从位段信号取得要解码的通道。
约束: 预扫描只看形状正确的条目；写错的条目留给后面的正式解析在各自位置报错，这里不重复报，也不猜。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BitField](chronaxis.sources.bit_fields.md#api-BitField)、[BitFieldError](chronaxis.sources.bit_fields.md#api-BitFieldError)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`bit_locator`](#api-bit_locator)|处理信号定位里的bits：校验后换成signal文字。|
|[`bit_signal_users`](#api-bit_signal_users)|找出每个来源里位段信号写的通道，在来源编译之前调用。|
|[`bit_signal_users.add`](#api-bit_signal_users-add)|登记一个位段信号。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from .checks import PlanValidationError
from ..sources.bit_fields import BitField, BitFieldError, PREFIX, is_bit_field
```

</details>

<a id="api-bit_locator"></a>
## `bit_locator`

处理信号定位里的bits：校验后换成signal文字。

```python
bit_locator(field_raw: dict, path: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field_raw`|dict|是|无|位置或关键字。field_raw为field对象（不修改，需要时返回新的dict）|
|`path`|str|是|无|位置或关键字。path为field的配置位置。|

### 返回说明

(定位dict, BitField或None)。没有bits时原样返回field_raw与None。

### 异常说明

PlanValidationError为bits与signal同时出现、signal用了位段的保留前缀，或bits的写法不合法（位置指到bits里出错的键）。

返回类型：tuple。

源码：[`src/chronaxis/planning/bit_signals.py:17`](../../../src/chronaxis/planning/bit_signals.py#L17)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-bit_signal_users"></a>
## `bit_signal_users`

找出每个来源里位段信号写的通道，在来源编译之前调用。

```python
bit_signal_users(signals: object, sources: object) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signals`|object|是|无|位置或关键字。signals为配置里signals的原始值|
|`sources`|object|是|无|位置或关键字。sources为配置里sources的原始值。两者形状不对时返回空结果。|

### 返回说明

{来源名: [(通道原值或None, 通道所在的配置位置), ...]}，只含至少有一个位段信号的来源；通道原值是用户写的从1开始的编号，没写时为None。

### 异常说明

无。来源的确定与正式解析相同：信号（或信号组）写了source就用它；没写且配置里只有一个来源时归这个来源；没写而有多个来源时不归任何来源（正式解析会在信号位置报“要写source”）。

返回类型：dict。

源码：[`src/chronaxis/planning/bit_signals.py:41`](../../../src/chronaxis/planning/bit_signals.py#L41)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-bit_signal_users-add"></a>
### `bit_signal_users.add`

登记一个位段信号。

```python
bit_signal_users.add(source: object, channel: object, where: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|object|是|无|位置或关键字。source为写出的来源名或None|
|`channel`|object|是|无|位置或关键字。channel为通道原值或None|
|`where`|str|是|无|位置或关键字。where为通道的配置位置。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/planning/bit_signals.py:58`](../../../src/chronaxis/planning/bit_signals.py#L58)（行号对应 Chronaxis 0.6.0 源码）。
