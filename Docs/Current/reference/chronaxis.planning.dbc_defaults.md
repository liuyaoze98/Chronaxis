# `chronaxis.planning.dbc_defaults`

读取DBC元数据补全信号声明、换算无效原始码并识别取值表中的无效码，不读取报文。

每次计划编译按DBC路径共用一次加载；结果冻结为已有SignalDefinition字段。
数值信号不会因存在VAL表而变成文字枚举。重新加载配置才重新推导默认值。
无效值（BUG-AI-009）：invalid_raw_codes按DBC换算成与运行时解码完全相同的值并入invalid_values；
invalid_values中的数值若永远不可能由解码得到，在计划编译时报错并给出正确写法。原比对规则不变。
DBC无效码自动判定（FIX-INVALID-01/E1，用户2026-12-09批准）：取值表文字表示无效（Invalid、Reserved等）的
原始码默认按无效处理，换算成解码值闭区间写入SignalDefinition.invalid_ranges；信号写dbc_invalid: ignore时不判定。
因此CAN信号在计划编译时都会读取一次所属DBC（AGENTS 8.4.2例外），只读定义，不读日志。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BitField](chronaxis.sources.bit_fields.md#api-BitField)、[CANDependencyError](chronaxis.can_dependencies.md#api-CANDependencyError)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`scoped_dbc_cache`](#api-scoped_dbc_cache)|在一次 fast 准备期间共享 DBC，嵌套子计划沿用外层缓存，退出即释放。|
|[`load_dbc_entry`](#api-load_dbc_entry)|返回当前准备范围的数据库及取值表原始文字；普通单任务每次调用加载一次。|
|[`load_dbc`](#api-load_dbc)|返回当前准备范围的数据库；解析结果与运行时load_dbc_file相同。|
|[`_decode_label`](#api-_decode_label)|按一种编码严格解码取值表文字字节。|
|[`_ideographs`](#api-_ideographs)|统计常用汉字个数。|
|[`label_encoding`](#api-label_encoding)|按一份DBC全部非ASCII取值表文字判断中文编码（FIX-RIGID-01/A1）。|
|[`readable_label`](#api-readable_label)|把一条取值表文字还原成可读写法（FIX-RIGID-01/A1）。|
|[`_signal_labels`](#api-_signal_labels)|取一个信号全部取值表文字的可读写法。|
|[`requested_enum_codes`](#api-requested_enum_codes)|在加载 DBC 前定位 enum_code 使用的信号，只解析表达式位置和简单派生别名。|
|[`_derived_targets`](#api-_derived_targets)|把只是别名的派生名称（expr恰为一个名称）追到原信号名。|
|[`requested_state_text`](#api-requested_state_text)|在加载DBC前找出与状态文字比较的信号，只为它们读取DBC取值表（FIX-STATE-01，按需读取）。|
|[`_signal_items`](#api-_signal_items)|展开信号列表（含报文分组中的子信号）。|
|[`_numeric_dtype`](#api-_numeric_dtype)|按解码后的数值范围选类型；有浮点缩放就使用float64，不丢弃小数。|
|[`_enum_choices`](#api-_enum_choices)|把DBC原码表转换到既有解码值域，不对实际记录再施加一次DBC缩放。|
|[`_raw_limits`](#api-_raw_limits)|信号位长可表示的原始整数范围。|
|[`_scaled`](#api-_scaled)|按信号自身换算求原始码的解码值。|
|[`_nearest`](#api-_nearest)|求最接近value的可解码值。|
|[`_unreachable`](#api-_unreachable)|判断一个invalid_values数值是否永远不会由解码得到，并给出修法。|
|[`_label_variants`](#api-_label_variants)|取值表文字的可读写法。|
|[`_label_kind`](#api-_label_kind)|判断一条取值表文字。|
|[`_numeric_label`](#api-_numeric_label)|判断一条取值表文字是不是数字或以“~”结尾的数字范围说明。|
|[`numeric_table_facts`](#api-numeric_table_facts)|判断一个带取值表的信号是不是“数值信号加说明”，并给出它的无效码（FIX-EXPORT-02，BUG-RESAMPLE-001）。|
|[`_invalid_raw_ranges`](#api-_invalid_raw_ranges)|从一个信号的取值表求无效原始码区间。|
|[`_decoded_interval`](#api-_decoded_interval)|把原始码区间换算成解码值闭区间。|
|[`_raw_text`](#api-_raw_text)|诊断中一段原始码的写法。|
|[`DBCDefaults`](#api-DBCDefaults)|一次计划编译内的临时数据库缓存；CAN信号在补全、无效值换算与无效码识别时共用同一次加载。|
|[`DBCDefaults.__init__`](#api-DBCDefaults-__init__)|创建空缓存，不访问磁盘。|
|[`DBCDefaults.fill`](#api-DBCDefaults-fill)|补全DBC可证明的声明，不重复应用原解码缩放。|
|[`DBCDefaults._signals`](#api-DBCDefaults-_signals)|读取当前DBC中该定位的全部候选信号定义（同ID的经典/FD等多份定义），同一路径只加载一次。|
|[`DBCDefaults._checked_signals`](#api-DBCDefaults-_checked_signals)|为无效值核对与无效码识别读取候选信号定义，并把读取错误转成配置诊断。|
|[`DBCDefaults.dbc_invalid`](#api-DBCDefaults-dbc_invalid)|识别DBC取值表中表示无效的码（FIX-INVALID-01/E1，默认开启）。|
|[`DBCDefaults.state_labels`](#api-DBCDefaults-state_labels)|取数值CAN信号的DBC取值表，供条件中按状态文字比较（FIX-STATE-01）。|
|[`DBCDefaults.invalid_values`](#api-DBCDefaults-invalid_values)|把invalid_raw_codes按DBC换算并入invalid_values，并核对invalid_values中的数值能否由解码得到（BUG-AI-009）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from .checks import PlanValidationError
from ..legacy.binding import dbc_candidates
from ..can_dependencies import CANDependencyError, import_can_dependency
from ..dbc_loading import load_dbc_with_labels
from ..sources.bit_fields import BitField, is_bit_field
```

</details>

<a id="api-scoped_dbc_cache"></a>
## `scoped_dbc_cache`

在一次 fast 准备期间共享 DBC，嵌套子计划沿用外层缓存，退出即释放。

```python
scoped_dbc_cache()
```

装饰器：`contextmanager`。

参数：无显式参数。


源码：[`src/chronaxis/planning/dbc_defaults.py:27`](../../../src/chronaxis/planning/dbc_defaults.py#L27)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-load_dbc_entry"></a>
## `load_dbc_entry`

返回当前准备范围的数据库及取值表原始文字；普通单任务每次调用加载一次。

```python
load_dbc_entry(path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。要读取的DBC路径；fast准备期间同一路径只加载一次。|

### 返回说明

(cantools数据库, {(报文原始ID, 信号名): {码: 原始字节}})。

### 异常说明

依赖缺失、文件或解析错误原样传播。fast准备期间同一路径只加载一次。

源码：[`src/chronaxis/planning/dbc_defaults.py:39`](../../../src/chronaxis/planning/dbc_defaults.py#L39)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-load_dbc"></a>
## `load_dbc`

返回当前准备范围的数据库；解析结果与运行时load_dbc_file相同。

```python
load_dbc(path)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str &#124; [Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。要读取的文件路径。|

### 返回说明

cantools数据库。

### 异常说明

同load_dbc_entry。

源码：[`src/chronaxis/planning/dbc_defaults.py:55`](../../../src/chronaxis/planning/dbc_defaults.py#L55)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_decode_label"></a>
## `_decode_label`

按一种编码严格解码取值表文字字节。

```python
_decode_label(data, encoding)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。取值表文字的原始字节。|
|`encoding`|str|是|无|位置或关键字。utf-8或gbk；gbk只接受全部属于GB2312的结果。|

### 返回说明

解码文字，失败为None；GBK只接受全部字符属于GB2312常用字符集的结果。

### 异常说明

无。GB2312的两个字节都在0xA1以上，西文cp1252文字（如“°C”“Über”）的高位字节后面通常跟ASCII字母，不会被当成中文。

源码：[`src/chronaxis/planning/dbc_defaults.py:61`](../../../src/chronaxis/planning/dbc_defaults.py#L61)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_ideographs"></a>
## `_ideographs`

统计常用汉字个数。

```python
_ideographs(text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。要统计常用汉字个数的文字。|

### 返回说明

int。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:74`](../../../src/chronaxis/planning/dbc_defaults.py#L74)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-label_encoding"></a>
## `label_encoding`

按一份DBC全部非ASCII取值表文字判断中文编码（FIX-RIGID-01/A1）。

```python
label_encoding(datas)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`datas`|Iterable[bytes]|是|无|位置或关键字。一份DBC全部取值表文字的原始字节；只看非ASCII的。|

### 返回说明

'utf-8'、'gbk'或None（都不成立或没有非ASCII文字）。

### 异常说明

无。整份文件用同一种编码，逐条判断会把短的GBK文字误判成UTF-8（如“停止”的GBK字节CD A3 D6 B9恰是两个合法UTF-8字符）。两种都能解开全部文字时，取解出常用汉字更多的一种；相等时取UTF-8。

源码：[`src/chronaxis/planning/dbc_defaults.py:79`](../../../src/chronaxis/planning/dbc_defaults.py#L79)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-readable_label"></a>
## `readable_label`

把一条取值表文字还原成可读写法（FIX-RIGID-01/A1）。

```python
readable_label(data, text, encoding=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes &#124; None|是|无|位置或关键字。一条取值表文字的原始字节；没有时按原文cp1252还原字节。|
|`text`|str|是|无|位置或关键字。cantools按cp1252读出的文字；无法还原时原样返回。|
|`encoding`|str &#124; None|否|None|位置或关键字。label_encoding对整份DBC判断的编码；None时只按这一条判断。|

### 返回说明

可读文字：纯ASCII、编码无法判断或按该编码解不开时保留原文。

### 异常说明

无。没有原始字节时用原文按cp1252还原字节再判断；含“�”的原文无法还原，保留原样。

源码：[`src/chronaxis/planning/dbc_defaults.py:99`](../../../src/chronaxis/planning/dbc_defaults.py#L99)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_signal_labels"></a>
## `_signal_labels`

取一个信号全部取值表文字的可读写法。

```python
_signal_labels(labels, message, signal)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`labels`|dict[tuple[int, str], dict[int, bytes]]|是|无|位置或关键字。load_dbc_entry给出的原始文字表，键为(报文原始ID, 信号名)。|
|`message`|cantools.database.can.Message|是|无|位置或关键字。信号所在报文，用其ID与帧型求VAL_的报文原始ID。|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。要取可读文字的信号定义。|

### 返回说明

{整数码: 可读文字}；信号没有取值表时为空dict。

### 异常说明

无。原始字节按cp1252读出后须与cantools的文字相同才采用，防止VAL_定位与cantools不一致时张冠李戴；编码按整份DBC的全部取值表文字判断。

源码：[`src/chronaxis/planning/dbc_defaults.py:120`](../../../src/chronaxis/planning/dbc_defaults.py#L120)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-requested_enum_codes"></a>
## `requested_enum_codes`

在加载 DBC 前定位 enum_code 使用的信号，只解析表达式位置和简单派生别名。

```python
requested_enum_codes(config)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|Mapping|是|无|位置或关键字。尚未读取业务记录的分析声明，用来定位表达式显式要求的枚举原始代码。|

### 返回说明

原码别名集合。

### 异常说明

完整语法诊断由稍后的统一编译器报告。

源码：[`src/chronaxis/planning/dbc_defaults.py:138`](../../../src/chronaxis/planning/dbc_defaults.py#L138)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_derived_targets"></a>
## `_derived_targets`

把只是别名的派生名称（expr恰为一个名称）追到原信号名。

```python
_derived_targets(derived, names)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`derived`|Mapping|是|无|位置或关键字。配置的derived对象；只看expr恰为一个名称的别名。|
|`names`|set[str]|是|无|位置或关键字。已找到的信号或派生名称。|

### 返回说明

加入别名指向的信号名后的新集合。

### 异常说明

无，语法错误留给统一编译器。

源码：[`src/chronaxis/planning/dbc_defaults.py:184`](../../../src/chronaxis/planning/dbc_defaults.py#L184)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-requested_state_text"></a>
## `requested_state_text`

在加载DBC前找出与状态文字比较的信号，只为它们读取DBC取值表（FIX-STATE-01，按需读取）。

```python
requested_state_text(config)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|Mapping|是|无|位置或关键字。尚未读取业务记录的分析声明，用来找出与状态文字比较的信号。|

### 返回说明

信号或别名名称集合：表达式中与字符串字面量作比较的名称，以及充电预设mode_value写了文字时的mode角色信号。

### 异常说明

无；语法错误由稍后的统一编译器报告。只看字面量形状，不判断类型；多读一个取值表不改变结果，漏读只会让文字比较报“没有取值表”。

源码：[`src/chronaxis/planning/dbc_defaults.py:212`](../../../src/chronaxis/planning/dbc_defaults.py#L212)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_signal_items"></a>
## `_signal_items`

展开信号列表（含报文分组中的子信号）。

```python
_signal_items(signals)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signals`|list|是|无|位置或关键字。配置的signals数组；报文分组中的子信号一并展开。|

### 返回说明

信号对象列表。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:262`](../../../src/chronaxis/planning/dbc_defaults.py#L262)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_numeric_dtype"></a>
## `_numeric_dtype`

按解码后的数值范围选类型；有浮点缩放就使用float64，不丢弃小数。

```python
_numeric_dtype(signal)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。DBC信号定义，按解码值范围、符号及缩放推导数值类型，不自动选择enum。|

### 返回说明

float64、int64或uint64文本。

### 异常说明

ValueError为缩放后整数不能用64位类型表示。

源码：[`src/chronaxis/planning/dbc_defaults.py:273`](../../../src/chronaxis/planning/dbc_defaults.py#L273)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_enum_choices"></a>
## `_enum_choices`

把DBC原码表转换到既有解码值域，不对实际记录再施加一次DBC缩放。

```python
_enum_choices(signal, readable=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。含choices和conversion的DBC信号；返回解码值到文字映射，浮点编码不截断。|
|`readable`|dict[int, str] &#124; None|否|None|位置或关键字。_signal_labels给出的{原始码: 可读文字}；None时用cantools按cp1252读出的原文。|

### 返回说明

[已解码整数码, 标签]列表；标签用可读文字（GBK/UTF-8中文不再是乱码，FIX-RIGID-01/A1）。

### 异常说明

ValueError为缺少枚举、解码码值含小数或标签为空。

源码：[`src/chronaxis/planning/dbc_defaults.py:292`](../../../src/chronaxis/planning/dbc_defaults.py#L292)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_raw_limits"></a>
## `_raw_limits`

信号位长可表示的原始整数范围。

```python
_raw_limits(signal)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。DBC信号定义；按位长与有无符号求原始整数码可取的上下限。|

### 返回说明

(最小, 最大)。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:314`](../../../src/chronaxis/planning/dbc_defaults.py#L314)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_scaled"></a>
## `_scaled`

按信号自身换算求原始码的解码值。

```python
_scaled(signal, raw)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。DBC信号定义；用它自身的倍率、偏移和数值类型换算原始码。|
|`raw`|int|是|无|位置或关键字。取值表或配置中的原始整数码。|

### 返回说明

与decode_choices=False、scaling=True的运行时解码相同类型与数值的结果。

### 异常说明

cantools换算错误传播。

源码：[`src/chronaxis/planning/dbc_defaults.py:321`](../../../src/chronaxis/planning/dbc_defaults.py#L321)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_nearest"></a>
## `_nearest`

求最接近value的可解码值。

```python
_nearest(value, signal)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。invalid_values中的一个数值项；按信号换算反推最接近的原始码。|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。非IEEE浮点的DBC信号定义；倍率为0时无法反推，返回(None, None)。|

### 返回说明

(原始码, 解码值)；按换算反推的原始码超出位长范围时为(None, None)。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:327`](../../../src/chronaxis/planning/dbc_defaults.py#L327)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_unreachable"></a>
## `_unreachable`

判断一个invalid_values数值是否永远不会由解码得到，并给出修法。

```python
_unreachable(value, signals)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。invalid_values中的一个数值项（不含布尔值）；检查它能否由解码得到。|
|`signals`|list[cantools.database.can.Signal]|是|无|位置或关键字。同一定位的全部候选DBC信号定义（经典/FD等）；任一定义能解码得到即视为可命中。|

### 返回说明

None表示至少一份定义能解码得到完全相同的类型与数值，或含IEEE浮点信号（任意浮点都可能出现，不检查）；否则返回(说明, 修法)。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:339`](../../../src/chronaxis/planning/dbc_defaults.py#L339)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_label_variants"></a>
## `_label_variants`

取值表文字的可读写法。

```python
_label_variants(label)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|str &#124; cantools.database.namedsignalvalue.NamedSignalValue|是|无|位置或关键字。一条取值表文字；按cp1252解析得到，GBK中文可能是乱码，函数尝试还原。|

### 返回说明

去重后的字符串列表：原文，以及按cp1252还原字节后用UTF-8、GBK严格解码的结果。

### 异常说明

无。

分析运行按cp1252解析DBC，GBK中文会显示为乱码（例如“Reserved£»”即“Reserved；”）；这里只为判断文字含义还原，不改变解析结果。还原失败的写法直接跳过。

源码：[`src/chronaxis/planning/dbc_defaults.py:383`](../../../src/chronaxis/planning/dbc_defaults.py#L383)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_label_kind"></a>
## `_label_kind`

判断一条取值表文字。

```python
_label_kind(label, readable=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|str &#124; cantools.database.namedsignalvalue.NamedSignalValue|是|无|位置或关键字。一条取值表文字；判断它是否表示无效、是否以“~”结尾覆盖一段码。|
|`readable`|str &#124; None|否|None|位置或关键字。按原始字节还原的可读文字；有时优先参与判断与显示。|

### 返回说明

(是否表示无效, 是否以“~”结尾表示一段区间, 用于诊断显示的文字)。

### 异常说明

无。

显示文字优先取按原始字节还原的写法，其次取原文按cp1252还原出的写法（UTF-8在前，再GBK），都没有时用原文；以“~”结尾的文字（如“Reserved~”“-600~”）覆盖到下一个码之前。

源码：[`src/chronaxis/planning/dbc_defaults.py:406`](../../../src/chronaxis/planning/dbc_defaults.py#L406)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_numeric_label"></a>
## `_numeric_label`

判断一条取值表文字是不是数字或以“~”结尾的数字范围说明。

```python
_numeric_label(label: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|object|是|无|位置或关键字。label同_label_variants。|

### 返回说明

bool。

### 异常说明

无。

“0~”“800”“-600~”算；“10%”“12 hour”“3400Ω”带了别的字符，不算（它们是档位名，按状态处理）。

返回类型：bool。

源码：[`src/chronaxis/planning/dbc_defaults.py:428`](../../../src/chronaxis/planning/dbc_defaults.py#L428)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-numeric_table_facts"></a>
## `numeric_table_facts`

判断一个带取值表的信号是不是“数值信号加说明”，并给出它的无效码（FIX-EXPORT-02，BUG-RESAMPLE-001）。

```python
numeric_table_facts(signal: 'cantools.database.Signal') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.Signal|是|无|位置或关键字。signal为带取值表、非IEEE浮点的cantools信号。|

### 返回说明

(状态名列表, 无效原始码区间列表[(起始码, 结束码)], 无效解码值闭区间列表[(下界, 上界)])。状态名是取值表里既不表示无效、也不是数字或数字范围说明的文字（用于诊断显示的写法，按原始码升序）；列表为空表示取值表只是给数值加的说明，信号可以当连续量。两个区间列表逐项对应，口径与分析侧的无效码判定相同。

### 异常说明

cantools换算错误传播。

返回类型：tuple。

源码：[`src/chronaxis/planning/dbc_defaults.py:442`](../../../src/chronaxis/planning/dbc_defaults.py#L442)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_invalid_raw_ranges"></a>
## `_invalid_raw_ranges`

从一个信号的取值表求无效原始码区间。

```python
_invalid_raw_ranges(signal, readable=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。非IEEE浮点的DBC信号定义；读取它的取值表与位长求无效原始码区间。|
|`readable`|dict[int, str] &#124; None|否|None|位置或关键字。_signal_labels给出的{原始码: 可读文字}；None时用cantools按cp1252读出的原文。|

### 返回说明

[(起始码, 结束码, 文字), ...]，按码升序、含两端；相邻且文字相同的段合并。没有无效文字时为空。

### 异常说明

无。

规则：文字表示无效的码自身无效；文字以“~”结尾时覆盖到下一个已列出的码之前，最后一项覆盖到位长上限。超出位长的码忽略；没有列出的码不判定。

源码：[`src/chronaxis/planning/dbc_defaults.py:460`](../../../src/chronaxis/planning/dbc_defaults.py#L460)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_decoded_interval"></a>
## `_decoded_interval`

把原始码区间换算成解码值闭区间。

```python
_decoded_interval(signal, first, last)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。DBC信号定义；用它自身的换算把原始码区间两端变成解码值。|
|`first`|int|是|无|位置或关键字。无效原始码区间的起始码（含）。|
|`last`|int|是|无|位置或关键字。无效原始码区间的结束码（含），不小于起始码。|

### 返回说明

(下界, 上界)，类型与运行时解码一致；倍率为负时两端对调。

### 异常说明

cantools换算错误传播。

换算raw*scale+offset对原始码单调，解码值只取这些端点之间的值，所以闭区间判断与逐码比较等价。

源码：[`src/chronaxis/planning/dbc_defaults.py:482`](../../../src/chronaxis/planning/dbc_defaults.py#L482)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-_raw_text"></a>
## `_raw_text`

诊断中一段原始码的写法。

```python
_raw_text(first, last, label)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int|是|无|位置或关键字。诊断中这一段原始码的起始码。|
|`last`|int|是|无|位置或关键字。诊断中这一段原始码的结束码；与起始码相同时只显示一个码。|
|`label`|str|是|无|位置或关键字。这一段在取值表中的文字（已还原），显示在括号中。|

### 返回说明

如“12001～16381（Reserved~）”。

### 异常说明

无。

源码：[`src/chronaxis/planning/dbc_defaults.py:492`](../../../src/chronaxis/planning/dbc_defaults.py#L492)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults"></a>
## `DBCDefaults`

一次计划编译内的临时数据库缓存；CAN信号在补全、无效值换算与无效码识别时共用同一次加载。

```python
DBCDefaults()
```


源码：[`src/chronaxis/planning/dbc_defaults.py:497`](../../../src/chronaxis/planning/dbc_defaults.py#L497)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-__init__"></a>
### `DBCDefaults.__init__`

创建空缓存，不访问磁盘。

```python
DBCDefaults.__init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

内存分配错误传播。

源码：[`src/chronaxis/planning/dbc_defaults.py:499`](../../../src/chronaxis/planning/dbc_defaults.py#L499)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-fill"></a>
### `DBCDefaults.fill`

补全DBC可证明的声明，不重复应用原解码缩放。

```python
DBCDefaults.fill(raw, config, field, path, *, config_version=4, need_code=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。一条信号声明；仅补缺省dtype、unit或enum的choices。|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供DBC路径。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位，含报文ID、DBC信号名与可选帧型限制。|
|`path`|str|是|无|位置或关键字。原声明字段路径，失败用它定位配置。|
|`config_version`|int|否|4|仅关键字。config_version选择规则。|
|`need_code`|bool|否|False|仅关键字。为真时读取枚举原始整数字段的有无符号信息。|

#### 返回说明

独立dict，v4保留DBC原单位作为input_unit。

#### 异常说明

PlanValidationError为缺项、歧义、读取或依赖错误。

源码：[`src/chronaxis/planning/dbc_defaults.py:510`](../../../src/chronaxis/planning/dbc_defaults.py#L510)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-_signals"></a>
### `DBCDefaults._signals`

读取当前DBC中该定位的全部候选信号定义（同ID的经典/FD等多份定义），同一路径只加载一次。

```python
DBCDefaults._signals(config, field, path, *, readable=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供DBC路径；同一路径在本次编译只加载一次。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位，含报文ID、DBC信号名与可选帧型限制；用于从候选报文中取出信号定义。|
|`path`|str|是|无|位置或关键字。信号声明的字段路径；该DBC此前加载失败时用它报告阻塞位置。|
|`readable`|bool|否|False|仅关键字。True时同时返回各候选信号的取值表可读文字。|

#### 返回说明

cantools信号列表，顺序同候选报文；readable为True时为(信号列表, 对应的{原始码: 可读文字}列表)。

#### 异常说明

PlanValidationError为该DBC此前已加载失败；加载、解析或依赖错误原样传播，由调用方转成配置诊断。

源码：[`src/chronaxis/planning/dbc_defaults.py:569`](../../../src/chronaxis/planning/dbc_defaults.py#L569)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-_checked_signals"></a>
### `DBCDefaults._checked_signals`

为无效值核对与无效码识别读取候选信号定义，并把读取错误转成配置诊断。

```python
DBCDefaults._checked_signals(config, field, path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供核对无效值所用的DBC路径。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位；按它取出同ID的全部候选信号定义。|
|`path`|str|是|无|位置或关键字。信号声明的字段路径；DBC无法读取时报错指向这里。|

#### 返回说明

cantools信号列表，顺序同候选报文。

#### 异常说明

PlanValidationError：该DBC此前已加载失败（原样）、依赖缺失（归到来源）或DBC无法读取/解析。

源码：[`src/chronaxis/planning/dbc_defaults.py:601`](../../../src/chronaxis/planning/dbc_defaults.py#L601)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-dbc_invalid"></a>
### `DBCDefaults.dbc_invalid`

识别DBC取值表中表示无效的码（FIX-INVALID-01/E1，默认开启）。

```python
DBCDefaults.dbc_invalid(raw, config, field, path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。已补全的一条信号声明；读取可选的dbc_invalid（auto或ignore）。|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供取值表所在的DBC路径。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位；同ID有多份定义时逐份识别并要求结果一致。|
|`path`|str|是|无|位置或关键字。信号声明的字段路径；dbc_invalid取值错误或多份定义不一致时报错指向这里。|

#### 返回说明

(解码值闭区间元组, 状态, 说明)。状态为'ignored'（用户写了ignore，不读DBC）、'unavailable'（DBC读不到或定位不到该信号，说明给出原因）、'float'（IEEE浮点信号，不判定）、'none'（取值表没有表示无效的文字）或'found'（说明列出原始码段、文字与解码值）。

#### 异常说明

PlanValidationError为dbc_invalid取值错误，或同ID多份定义标出的无效码换算后不同。区间端点用与运行时解码相同的换算求得，判断“解码值落在区间内”与逐个原始码比较等价。

源码：[`src/chronaxis/planning/dbc_defaults.py:619`](../../../src/chronaxis/planning/dbc_defaults.py#L619)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-state_labels"></a>
### `DBCDefaults.state_labels`

取数值CAN信号的DBC取值表，供条件中按状态文字比较（FIX-STATE-01）。

```python
DBCDefaults.state_labels(config, field, path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供取值表所在的DBC路径。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位；同ID有多份定义时取值表须一致。|
|`path`|str|是|无|位置或关键字。信号声明的字段路径；只用于读取，读不到时不报错。|

#### 返回说明

((解码值, 可读文字), ...)，按原始码升序。DBC读不到、定位不到、IEEE浮点信号、没有取值表，或同ID的多份定义取值表不同，都返回空元组：此时条件里写文字会在表达式检查中报“没有取值表”。

#### 异常说明

无；读取失败不改变其他信号位置报告原错误的方式（同dbc_invalid）。解码值用与运行时解码相同的换算（_scaled），文字用FIX-RIGID-01还原后的可读写法。

源码：[`src/chronaxis/planning/dbc_defaults.py:665`](../../../src/chronaxis/planning/dbc_defaults.py#L665)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-DBCDefaults-invalid_values"></a>
### `DBCDefaults.invalid_values`

把invalid_raw_codes按DBC换算并入invalid_values，并核对invalid_values中的数值能否由解码得到（BUG-AI-009）。

```python
DBCDefaults.invalid_values(raw, config, field, path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|dict|是|无|位置或关键字。已补全的一条信号声明；读取其中的invalid_values与invalid_raw_codes列表。|
|`config`|LegacyCANSpec &#124; CANTextSpec|是|无|位置或关键字。当前原始报文来源规格，提供换算与核对所用的DBC路径。|
|`field`|CANReferenceTemplate|是|无|位置或关键字。信号定位；按它找到同ID的全部候选信号定义后逐一换算。|
|`path`|str|是|无|位置或关键字。信号声明的字段路径；报错位置写成其下的invalid_values[i]或invalid_raw_codes[i]。|

#### 返回说明

合并后的无效值元组：原invalid_values在前，原始码换算值在后，相同类型与数值只保留一个。

#### 异常说明

PlanValidationError为原始码不是整数、超出位长、DBC为IEEE浮点信号、候选定义换算不一致，invalid_values中的数值永远不会命中，或DBC无法读取。两项都省略时不打开DBC。换算用cantools的raw_to_scaled，与运行时解码同一计算，类型与数值都与解码结果一致；原有invalid_values按类型与值精确比较的规则不变，字符串、布尔与null项不做可命中检查。

源码：[`src/chronaxis/planning/dbc_defaults.py:697`](../../../src/chronaxis/planning/dbc_defaults.py#L697)（行号对应 Chronaxis 0.6.0 源码）。

## 内部匿名回调


<a id="lambda-96"></a>
### 第96行匿名函数

```python
lambda encoding: (found[encoding], encoding == 'utf-8')
```

|参数|含义|返回/异常|
|---|---|---|
|`encoding`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
