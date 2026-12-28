# `chronaxis.results.signal_mf4`

分析里选定的信号写成MF4（MF4-01/D2），与signal_csv平级，选信号、范围与重采样的规则相同。

输入: 执行过程交来的样本（逐个的push，或一整段的push_columns），与信号CSV用同一个网格。
输出: 导出目录里的signals.mf4与完成清单。每个信号各成一组，有自己的时间轴，组名就是信号的别名；没有数据的信号不写。
取值: 存物理值——浮点、64位整数照原类型，bool存0和1，enum存编码并带对照表；无效的样本标为无效，重采样缺值的点也标为无效。
时间: 整数纳秒。时间通道的0就是分析时间的0，与signal_csv、事件表里的时间一致；分析时间从1970年算起时（绝对时间的计划，以及没有写offset的BLF、
    MF4来源），从导出范围的起点算起——否则文件头的日期会是1970年。
    文件头的开始时刻是这个0对应的日期时间，取自第一个记有日期的来源；都没有日期时不写。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 继承字段

- `SignalMF4Writer`同时继承[SignalCSVWriter](chronaxis.results.signal_exports.md#api-SignalCSVWriter)字段：`export_type`。构造时须一并提供基类的必填字段；类型、默认值及约束按基类表。

## 相关类型

[D](chronaxis.core.types.md#api-SignalDType)、[MF4Field](chronaxis.results.mf4_writer.md#api-MF4Field)、[MF4Output](chronaxis.results.mf4_writer.md#api-MF4Output)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[SignalCSVWriter](chronaxis.results.signal_exports.md#api-SignalCSVWriter)、[TimeType](chronaxis.core.types.md#api-TimeType)

## 对象导航

|对象|用途|
|---|---|
|[`SignalClock`](#api-SignalClock)|分析时间与日期的关系。date_ns为分析时间0对应的日期时间（纳秒），None表示没有日期；zone见MF4Output.finish；|
|[`signal_clock`](#api-signal_clock)|从计划与输入文件得到分析时间对应的日期。|
|[`_local_zone`](#api-_local_zone)|文件里记的当地时刻与UTC的差。|
|[`_from_utc`](#api-_from_utc)||
|[`signal_field`](#api-signal_field)|一个信号写成什么样的通道。|
|[`SignalMF4Writer`](#api-SignalMF4Writer)|写一份信号MF4。用法与SignalCSVWriter相同，另可用push_columns一次交一整段。|
|[`SignalMF4Writer.__init__`](#api-SignalMF4Writer-__init__)|准备写一份信号MF4，参数的细节见SignalCSVWriter。|
|[`SignalMF4Writer._open`](#api-SignalMF4Writer-_open)|建立文件，每个信号一组。|
|[`SignalMF4Writer.push_columns`](#api-SignalMF4Writer-push_columns)|写一个信号的一段原始采样，按时间排好；重采样的信号要用push。|
|[`SignalMF4Writer._add`](#api-SignalMF4Writer-_add)|把一段取值放进这个信号的组。|
|[`SignalMF4Writer._wait`](#api-SignalMF4Writer-_wait)|攒一个点，够一批再写。|
|[`SignalMF4Writer._release`](#api-SignalMF4Writer-_release)|写出一个信号攒着的点。|
|[`SignalMF4Writer._write_sample`](#api-SignalMF4Writer-_write_sample)|写一个原始采样。|
|[`SignalMF4Writer._write_rows`](#api-SignalMF4Writer-_write_rows)|写重采样得到的若干行。|
|[`SignalMF4Writer._facts`](#api-SignalMF4Writer-_facts)|写完MF4文件，给出清单里这种格式自己的内容。|
|[`SignalMF4Writer.close`](#api-SignalMF4Writer-close)|退还内存、关闭文件，可以重复调用。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from ..core.types import SignalDType as D, TimeType
from ..sources.frame_kinds import frame_kind
from ..sources.mdf import file_clock
from ..sources.mdf3_blocks import open_mdf
from .budget import ResourceBudget, _close_file_handle, _release_owned_ram, _reserve_owned_ram
from .mf4_writer import FLOAT, SIGNED, UNSIGNED, MF4Field, MF4Output
from .signal_exports import SignalCSVWriter
```

</details>

<a id="api-SignalClock"></a>
## `SignalClock`

分析时间与日期的关系。date_ns为分析时间0对应的日期时间（纳秒），None表示没有日期；zone见MF4Output.finish；
absolute为True表示分析时间从1970年算起，时间通道改从导出范围的起点算起。

```python
class SignalClock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`date_ns`|int &#124; None|否|None|分析时间0对应的日期时间（纳秒）；None表示没有日期。|
|`zone`|tuple &#124; None|否|None|时区，见MF4Output.finish；None表示不知道。|
|`absolute`|bool|否|False|True表示分析时间从1970年算起。|

源码：[`src/chronaxis/results/signal_mf4.py:32`](../../../src/chronaxis/results/signal_mf4.py#L32)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-signal_clock"></a>
## `signal_clock`

从计划与输入文件得到分析时间对应的日期。

```python
signal_clock(plan: 'AnalysisPlan', names: tuple) -> SignalClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。已定下各文件时间偏移的计划；names (tuple): 要导出的信号所在的来源名。|
|`names`|tuple|是|无|位置或关键字。names (tuple): 要导出的信号所在的来源名。|

### 返回说明

SignalClock；取第一个记有日期的来源。

### 异常说明

读取或格式错误原样传出。

### 副作用说明

CAN与MDF来源的每个文件只读到第一条记录为止，找到日期就停。

返回类型：[SignalClock](chronaxis.results.signal_mf4.md#api-SignalClock)。

源码：[`src/chronaxis/results/signal_mf4.py:40`](../../../src/chronaxis/results/signal_mf4.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_local_zone"></a>
## `_local_zone`

文件里记的当地时刻与UTC的差。

```python
_local_zone(spec: object) -> 'tuple | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|object|是|无|位置或关键字。输入文件的读取声明。|

### 返回说明

见MF4Output.finish的zone；ASC、BLF只有配置写了时区才知道，MDF文件头可能自己写着。

### 异常说明

读取错误。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/results/signal_mf4.py:69`](../../../src/chronaxis/results/signal_mf4.py#L69)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_from_utc"></a>
## `_from_utc`



```python
_from_utc(date_ns: int, minutes: 'int | None', absolute: bool) -> SignalClock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`date_ns`|int|是|无|位置或关键字。分析时间0对应的UTC时刻；minutes (int &#124; None): 时区分钟数，None表示不知道；absolute (bool): 见SignalClock。|
|`minutes`|int &#124; None|是|无|位置或关键字。minutes (int &#124; None): 时区分钟数，None表示不知道|
|`absolute`|bool|是|无|位置或关键字。absolute (bool): 见SignalClock。|

### 返回说明

SignalClock。

### 异常说明

无。

返回类型：[SignalClock](chronaxis.results.signal_mf4.md#api-SignalClock)。

源码：[`src/chronaxis/results/signal_mf4.py:80`](../../../src/chronaxis/results/signal_mf4.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-signal_field"></a>
## `signal_field`

一个信号写成什么样的通道。

```python
signal_field(definition: 'SignalDefinition') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。信号的绑定。|

### 返回说明

(MF4Field, 各标签的编码或None)；enum在程序里存标签的序号，写出时换成编码。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/signal_mf4.py:85`](../../../src/chronaxis/results/signal_mf4.py#L85)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer"></a>
## `SignalMF4Writer`

写一份信号MF4。用法与SignalCSVWriter相同，另可用push_columns一次交一整段。

```python
SignalMF4Writer(spec: 'SignalCSVExportSpec', interval: 'Interval', destination: Path, budget: 'ResourceBudget', *, clock: SignalClock, **options) -> None
```

继承关系：[SignalCSVWriter](chronaxis.results.signal_exports.md#api-SignalCSVWriter)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`export_type`|类属性|类成员，不作为构造参数填写|'signal_mf4'|写进清单的导出种类。|

源码：[`src/chronaxis/results/signal_mf4.py:109`](../../../src/chronaxis/results/signal_mf4.py#L109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-__init__"></a>
### `SignalMF4Writer.__init__`

准备写一份信号MF4，参数的细节见SignalCSVWriter。

```python
SignalMF4Writer.__init__(spec: 'SignalCSVExportSpec', interval: 'Interval', destination: Path, budget: 'ResourceBudget', *, clock: SignalClock, **options) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|SignalCSVExportSpec|是|无|位置或关键字。要写的信号与重采样；interval (Interval): 导出范围；destination (Path): 结果目录；|
|`interval`|Interval|是|无|位置或关键字。interval (Interval): 导出范围|
|`destination`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。destination (Path): 结果目录|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)|是|无|位置或关键字。资源预算；clock (SignalClock): 分析时间对应的日期；options (dict): SignalCSVWriter的其余选项。|
|`clock`|[SignalClock](chronaxis.results.signal_mf4.md#api-SignalClock)|是|无|仅关键字。clock (SignalClock): 分析时间对应的日期|
|`options`|dict|否|{}|可变关键字。options (dict): SignalCSVWriter的其余选项。|

#### 返回说明

None。

#### 异常说明

见SignalCSVWriter；ValueError为开始时刻早于1970年。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:114`](../../../src/chronaxis/results/signal_mf4.py#L114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_open"></a>
### `SignalMF4Writer._open`

建立文件，每个信号一组。

```python
SignalMF4Writer._open() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:127`](../../../src/chronaxis/results/signal_mf4.py#L127)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-push_columns"></a>
### `SignalMF4Writer.push_columns`

写一个信号的一段原始采样，按时间排好；重采样的信号要用push。

```python
SignalMF4Writer.push_columns(name: str, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号；times (np.ndarray): 分析时间；valid (np.ndarray): 是否有效；values (np.ndarray): 取值，enum为标签的序号。|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 分析时间|
|`valid`|np.ndarray|是|无|位置或关键字。valid (np.ndarray): 是否有效|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 取值，enum为标签的序号。|

#### 返回说明

None。

#### 异常说明

取消、预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:142`](../../../src/chronaxis/results/signal_mf4.py#L142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_add"></a>
### `SignalMF4Writer._add`

把一段取值放进这个信号的组。

```python
SignalMF4Writer._add(name: str, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名；times (np.ndarray): 各样本的分析时间（int64纳秒），都在导出范围内；valid (np.ndarray): 哪些有效；|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 各样本的分析时间（int64纳秒），都在导出范围内|
|`valid`|np.ndarray|是|无|位置或关键字。valid (np.ndarray): 哪些有效|
|`values`|np.ndarray|是|无|位置或关键字。取值，无效处的内容不使用。|

#### 返回说明

None。

#### 异常说明

预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:156`](../../../src/chronaxis/results/signal_mf4.py#L156)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_wait"></a>
### `SignalMF4Writer._wait`

攒一个点，够一批再写。

```python
SignalMF4Writer._wait(name: str, time_ns: int, value: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号；time_ns (int): 分析时间；value (object): 取值，None为没有值。|
|`time_ns`|int|是|无|位置或关键字。time_ns (int): 分析时间|
|`value`|object|是|无|位置或关键字。value (object): 取值，None为没有值。|

#### 返回说明

None。

#### 异常说明

预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:174`](../../../src/chronaxis/results/signal_mf4.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_release"></a>
### `SignalMF4Writer._release`

写出一个信号攒着的点。

```python
SignalMF4Writer._release(name: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号。|

#### 返回说明

None。

#### 异常说明

预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:184`](../../../src/chronaxis/results/signal_mf4.py#L184)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_write_sample"></a>
### `SignalMF4Writer._write_sample`

写一个原始采样。

```python
SignalMF4Writer._write_sample(sample: 'RecordSample') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sample`|RecordSample|是|无|位置或关键字。样本。|

#### 返回说明

None。

#### 异常说明

预算与写文件错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:193`](../../../src/chronaxis/results/signal_mf4.py#L193)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_write_rows"></a>
### `SignalMF4Writer._write_rows`

写重采样得到的若干行。

```python
SignalMF4Writer._write_rows(rows: 'Iterable') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|Iterable|是|无|位置或关键字。GridRow。|

#### 返回说明

None。

#### 异常说明

预算、写文件与取消错误。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:198`](../../../src/chronaxis/results/signal_mf4.py#L198)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-_facts"></a>
### `SignalMF4Writer._facts`

写完MF4文件，给出清单里这种格式自己的内容。

```python
SignalMF4Writer._facts() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict。

#### 异常说明

预算与写文件错误。

返回类型：dict。

源码：[`src/chronaxis/results/signal_mf4.py:204`](../../../src/chronaxis/results/signal_mf4.py#L204)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-SignalMF4Writer-close"></a>
### `SignalMF4Writer.close`

退还内存、关闭文件，可以重复调用。

```python
SignalMF4Writer.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭错误，句柄留着可再试。

返回类型：None。

源码：[`src/chronaxis/results/signal_mf4.py:217`](../../../src/chronaxis/results/signal_mf4.py#L217)（行号对应 Chronaxis 0.7.0 源码）。
