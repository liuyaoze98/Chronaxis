# `chronaxis.execution.curve_capture`

留下报告里要画曲线的信号的整段取值（HTML-REPORT-01/E2）。

2026-12-28 | [school] liuyaoze。HTML-REPORT-01/E，方案见Docs/Plans/HTML-REPORT-01.md第七节“数据怎么来”。

要解决的问题: 事件要等分析结束才知道起止，画事件前后那一段曲线时输入已经读完；重读输入太慢，所以读取时顺手把被画信号的取值留在本次的临时文件夹里。
输入: 计划（curve_choice据它定下留哪些信号），以及读取过程交来的取值——整批处理时是整列（observe_columns），逐组处理时是一个个时间组（observe_group）。
输出: 每个信号一个二进制文件，每次取值占17个字节，依次为时刻（int64，分析时间的纳秒）、取值（float64）、是否有效（1个字节，0或1），没有文件头；
    写报告时用read按时间取出一段，或用chunks从头到尾分块读。
处理步骤:
    1. 计划定下以后，curve_choice列出要留的信号；其中只有曲线用到、分析用不到的，由读取会话一并读进来；
    2. 一个信号第一次有数据时占一块缓冲，交来的取值照先后填进去，满了就整块追加到文件；
    3. 读取结束后close写完余下的部分，关闭文件、交还内存；文件留着，写报告时用；
    4. 结果关闭时discard删掉文件，随后本次的临时文件夹整个删除。
约束:
- 曲线不能让原本能完成的分析失败：缓冲与文件按“可让出的数据”占额度（results/budget.py），额度不够、分析要用额度、或写文件出错时，
  give_up立即停下、交还额度、删掉已留的文件，并把原因记在problem里；报告里不画曲线、写明原因，分析照常。
- 取值只用来画图：整数、布尔、状态码都转成float64，绝对值超过2的53次方的整数会丢掉末几位；状态类信号存的是文字在它的取值表里的序号（labels）。
- 无效的一次取值也留一条（曲线在那里断开），它的取值没有意义，不能使用。同一时刻的几次取值照到达的先后都留着，画的时候用最后一条。
- 只在写报告、画曲线、又有规则时才建立，不需要时这个模块也不加载。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[SignalDType](chronaxis.core.types.md#api-SignalDType)

## 对象导航

|对象|用途|
|---|---|
|[`CurveChoice`](#api-CurveChoice)|一次运行要留哪些信号。|
|[`curve_choice`](#api-curve_choice)|按计划定下要留哪些信号：各规则的全部条件用到的原始信号，加上配置里extra_signals列的。|
|[`_Track`](#api-_Track)|一个信号的缓冲、文件与计数。|
|[`_Track.__init__`](#api-_Track-__init__)|登记文件位置与状态文字，不建文件、不分配缓冲。|
|[`CurveCapture`](#api-CurveCapture)|拥有被画信号的缓冲与文件；文件所在的文件夹属于本次运行的临时文件夹。|
|[`CurveCapture.__init__`](#api-CurveCapture-__init__)|登记要留下的信号，建好放文件的文件夹。|
|[`CurveCapture.closed`](#api-CurveCapture-closed)|缓冲与写文件的句柄是否都已交还。|
|[`CurveCapture.usable`](#api-CurveCapture-usable)|数据还在不在。|
|[`CurveCapture.count`](#api-CurveCapture-count)|一个信号留下了几次取值，含无效的。|
|[`CurveCapture._take`](#api-CurveCapture-_take)|占额度，不够时放弃曲线。|
|[`CurveCapture.observe_columns`](#api-CurveCapture-observe_columns)|接收一批整列更新，照交来的先后追加。|
|[`CurveCapture.observe_group`](#api-CurveCapture-observe_group)|逐组处理时接收一个时间组，留下其中要画的信号；攒够一批才写进缓冲。|
|[`CurveCapture._settle`](#api-CurveCapture-_settle)|把逐组处理攒着的取值写进缓冲。|
|[`CurveCapture._append`](#api-CurveCapture-_append)|把一段取值填进缓冲，满了就写进文件。|
|[`CurveCapture._flush`](#api-CurveCapture-_flush)|把一个信号缓冲里的取值追加到它的文件，第一次写时建立文件。|
|[`CurveCapture.close`](#api-CurveCapture-close)|读取结束：写完余下的取值，关闭文件，交还缓冲占的内存；文件留着给报告用。可以重复调用。|
|[`CurveCapture._release`](#api-CurveCapture-_release)|关闭一个信号正在写的文件，放开缓冲。|
|[`CurveCapture.give_up`](#api-CurveCapture-give_up)|放弃曲线：记下原因，交还全部额度，删掉已留的文件；此后收到的数据都不留。|
|[`CurveCapture.discard`](#api-CurveCapture-discard)|删掉留下的文件，交还额度；可以重复调用。|
|[`CurveCapture.reader`](#api-CurveCapture-reader)|打开已经写完的文件供画图。|
|[`CurveReader`](#api-CurveReader)|读留下的取值；同一个信号只打开一次文件，用完一起关。|
|[`CurveReader.__init__`](#api-CurveReader-__init__)||
|[`CurveReader.__enter__`](#api-CurveReader-__enter__)||
|[`CurveReader.__exit__`](#api-CurveReader-__exit__)|关闭打开过的文件。|
|[`CurveReader._load`](#api-CurveReader-_load)|读出第start到stop条。|
|[`CurveReader.between`](#api-CurveReader-between)|一段时间里的取值，连同开始之前（含开始那一刻）的最后一次。|
|[`CurveReader.chunks`](#api-CurveReader-chunks)|从头到尾分块读一个信号。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from array import array
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import NamedTuple
from ..core.models import SignalDType
from ..results.budget import _close_file_handle
from ..results.errors import ResultClosedError
from .history import _metadata_bytes
```

</details>

<a id="api-CurveChoice"></a>
## `CurveChoice`

一次运行要留哪些信号。

```python
class CurveChoice(NamedTuple)
```

继承关系：NamedTuple。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|tuple|类成员，不作为构造参数填写|无|要留的信号名，先后照配置；一个都没有时不建取数对象。|
|`added`|frozenset|类成员，不作为构造参数填写|无|其中分析本身用不到、只为曲线多读的。|
|`notes`|tuple|类成员，不作为构造参数填写|无|extra_signals里有的信号这次画不了时，各说明一句（英文）。|

源码：[`src/chronaxis/execution/curve_capture.py:47`](../../../src/chronaxis/execution/curve_capture.py#L47)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-curve_choice"></a>
## `curve_choice`

按计划定下要留哪些信号：各规则的全部条件用到的原始信号，加上配置里extra_signals列的。

```python
curve_choice(plan: 'AnalysisPlan', requirements: 'InputRequirements') -> CurveChoice
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划；requirements (InputRequirements): 它的读取需求。|
|`requirements`|InputRequirements|是|无|位置或关键字。requirements (InputRequirements): 它的读取需求。|

### 返回说明

CurveChoice；没有规则，或规则与extra_signals都没有用到信号时names为空。

### 异常说明

无。条件写在派生量上时，它的依赖已经是用到的原始信号；写在处理后的信号上时，换成它处理的那个原始信号。分析用不到的信号要多读进来，但不能改变分析走哪条路、看到多长的数据、算出什么，所以下面几种情况不读、写明原因：1. 它所在的来源本来就没有信号要读（例如只作逐报文累计，或整个来源没有用到）；2. 它只当时钟用：分析只要它的更新时刻，改成读取值会多出同一时刻取值的核对；3. 打开了逐条追溯或完整性核对：多读的信号会多出追溯记录。

返回类型：[CurveChoice](chronaxis.execution.curve_capture.md#api-CurveChoice)。

源码：[`src/chronaxis/execution/curve_capture.py:55`](../../../src/chronaxis/execution/curve_capture.py#L55)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Track"></a>
## `_Track`

一个信号的缓冲、文件与计数。

```python
_Track(path: Path, labels: tuple) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('path', 'file', 'buffer', 'used', 'written', 'marks', 'codes', 'times', 'values', 'flags')|逐组处理时攒着还没进缓冲的时刻、取值、是否有效。|

源码：[`src/chronaxis/execution/curve_capture.py:93`](../../../src/chronaxis/execution/curve_capture.py#L93)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Track-__init__"></a>
### `_Track.__init__`

登记文件位置与状态文字，不建文件、不分配缓冲。

```python
_Track.__init__(path: Path, labels: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。这个信号的文件；labels (tuple): 取值表里的文字，先后即序号；不是取值表信号时为空。|
|`labels`|tuple|是|无|位置或关键字。labels (tuple): 取值表里的文字，先后即序号|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:105`](../../../src/chronaxis/execution/curve_capture.py#L105)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture"></a>
## `CurveCapture`

拥有被画信号的缓冲与文件；文件所在的文件夹属于本次运行的临时文件夹。

状态: 建立后收数据；close以后只读；problem不为None时已经放弃、文件已删，此后收到的数据都不留。

```python
CurveCapture(budget: 'ResourceBudget', folder: Path, definitions: tuple, added: frozenset=frozenset(), *, buffer_bytes: 'int | None'=None) -> None
```


源码：[`src/chronaxis/execution/curve_capture.py:116`](../../../src/chronaxis/execution/curve_capture.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-__init__"></a>
### `CurveCapture.__init__`

登记要留下的信号，建好放文件的文件夹。

```python
CurveCapture.__init__(budget: 'ResourceBudget', folder: Path, definitions: tuple, added: frozenset=frozenset(), *, buffer_bytes: 'int | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行的资源预算。|
|`folder`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。放这些文件的新文件夹，上一级已经存在。|
|`definitions`|tuple|是|无|位置或关键字。要留的信号的定义（SignalDefinition），名称不重复，先后即画图的先后。|
|`added`|frozenset|否|frozenset()|位置或关键字。其中分析本身用不到、只为曲线多读的信号名。|
|`buffer_bytes`|int &#124; None|否|None|仅关键字。每个信号的缓冲字节数；None为按信号个数定，测试用小的值核对分多次写出。|

#### 返回说明

None。

#### 异常说明

ValueError为缓冲放不下一条取值，或预算里已经登记过一个。额度不够、文件夹建不成时不报错，记在problem里。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:122`](../../../src/chronaxis/execution/curve_capture.py#L122)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-closed"></a>
### `CurveCapture.closed`

缓冲与写文件的句柄是否都已交还。

```python
CurveCapture.closed: bool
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

源码：[`src/chronaxis/execution/curve_capture.py:160`](../../../src/chronaxis/execution/curve_capture.py#L160)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-usable"></a>
### `CurveCapture.usable`

数据还在不在。

```python
CurveCapture.usable: bool
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool，放弃了、或已经删掉时为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/curve_capture.py:165`](../../../src/chronaxis/execution/curve_capture.py#L165)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-count"></a>
### `CurveCapture.count`

一个信号留下了几次取值，含无效的。

```python
CurveCapture.count(name: str) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名。|

#### 返回说明

int。

#### 异常说明

KeyError为没有登记的信号。

返回类型：int。

源码：[`src/chronaxis/execution/curve_capture.py:169`](../../../src/chronaxis/execution/curve_capture.py#L169)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-_take"></a>
### `CurveCapture._take`

占额度，不够时放弃曲线。

```python
CurveCapture._take(ram: int=0, spool: int=0) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ram`|int|否|0|位置或关键字。内存字节数；spool (int): 暂存字节数。|
|`spool`|int|否|0|位置或关键字。spool (int): 暂存字节数。|

#### 返回说明

bool，占到了为True。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/curve_capture.py:174`](../../../src/chronaxis/execution/curve_capture.py#L174)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-observe_columns"></a>
### `CurveCapture.observe_columns`

接收一批整列更新，照交来的先后追加。

```python
CurveCapture.observe_columns(columns: list) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|list|是|无|位置或关键字。(信号名, 时刻, 是否有效, 取值)，后三项是等长的数组，时刻不降；同一个信号可以出现多次，先后即到达的先后。|

#### 返回说明

None。

#### 异常说明

ResultClosedError为已关闭；KeyError为没有登记的信号。额度不够、写文件出错时不报错，见give_up。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:182`](../../../src/chronaxis/execution/curve_capture.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-observe_group"></a>
### `CurveCapture.observe_group`

逐组处理时接收一个时间组，留下其中要画的信号；攒够一批才写进缓冲。

```python
CurveCapture.observe_group(time_ns: int, samples: 'Collection') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。这一组的分析时间；samples (Collection): 组里的全部样本（DecodedSignalRecord），照到达的先后。|
|`samples`|Collection|是|无|位置或关键字。samples (Collection): 组里的全部样本（DecodedSignalRecord），照到达的先后。|

#### 返回说明

None。

#### 异常说明

ResultClosedError为已关闭。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:195`](../../../src/chronaxis/execution/curve_capture.py#L195)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-_settle"></a>
### `CurveCapture._settle`

把逐组处理攒着的取值写进缓冲。

```python
CurveCapture._settle(track: _Track) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`track`|[_Track](chronaxis.execution.curve_capture.md#api-_Track)|是|无|位置或关键字。哪个信号。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:214`](../../../src/chronaxis/execution/curve_capture.py#L214)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-_append"></a>
### `CurveCapture._append`

把一段取值填进缓冲，满了就写进文件。

```python
CurveCapture._append(track: _Track, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`track`|[_Track](chronaxis.execution.curve_capture.md#api-_Track)|是|无|位置或关键字。哪个信号；times (np.ndarray): 时刻；valid (np.ndarray): 是否有效；values (np.ndarray): 取值，不是浮点数时在这里转成float64。|
|`times`|np.ndarray|是|无|位置或关键字。times (np.ndarray): 时刻|
|`valid`|np.ndarray|是|无|位置或关键字。valid (np.ndarray): 是否有效|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 取值，不是浮点数时在这里转成float64。|

#### 返回说明

None。

#### 异常说明

无；占不到缓冲或写不出时放弃曲线。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:220`](../../../src/chronaxis/execution/curve_capture.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-_flush"></a>
### `CurveCapture._flush`

把一个信号缓冲里的取值追加到它的文件，第一次写时建立文件。

```python
CurveCapture._flush(track: _Track) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`track`|[_Track](chronaxis.execution.curve_capture.md#api-_Track)|是|无|位置或关键字。要写的信号，缓冲里至少有一条。|

#### 返回说明

bool，写成了为True；额度不够或写不出时放弃曲线，为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/execution/curve_capture.py:240`](../../../src/chronaxis/execution/curve_capture.py#L240)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-close"></a>
### `CurveCapture.close`

读取结束：写完余下的取值，关闭文件，交还缓冲占的内存；文件留着给报告用。可以重复调用。

```python
CurveCapture.close() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭句柄的原错误，可以再次调用；写不出时不报错，放弃曲线。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:263`](../../../src/chronaxis/execution/curve_capture.py#L263)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-_release"></a>
### `CurveCapture._release`

关闭一个信号正在写的文件，放开缓冲。

```python
CurveCapture._release(track: _Track) -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`track`|[_Track](chronaxis.execution.curve_capture.md#api-_Track)|是|无|位置或关键字。哪个信号。|

#### 返回说明

None。

#### 异常说明

关闭句柄的原错误，句柄留着以便再关。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:282`](../../../src/chronaxis/execution/curve_capture.py#L282)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-give_up"></a>
### `CurveCapture.give_up`

放弃曲线：记下原因，交还全部额度，删掉已留的文件；此后收到的数据都不留。

```python
CurveCapture.give_up(reason: str, error: 'BaseException | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reason`|str|是|无|位置或关键字。memory为内存不够，disk为暂存额度不够，file为写文件出错；error (BaseException &#124; None): 写文件出错时的原错误。|
|`error`|BaseException &#124; None|否|None|位置或关键字。error (BaseException &#124; None): 写文件出错时的原错误。|

#### 返回说明

None。

#### 异常说明

无：分析可能正等着用这里交还的额度，删不掉的文件随本次的临时文件夹删除。已经放弃过时只交还额度。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:290`](../../../src/chronaxis/execution/curve_capture.py#L290)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-discard"></a>
### `CurveCapture.discard`

删掉留下的文件，交还额度；可以重复调用。

```python
CurveCapture.discard() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无，删不掉的文件随本次的临时文件夹删除。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:300`](../../../src/chronaxis/execution/curve_capture.py#L300)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveCapture-reader"></a>
### `CurveCapture.reader`

打开已经写完的文件供画图。

```python
CurveCapture.reader() -> 'CurveReader'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CurveReader，用with关闭。

#### 异常说明

ResultClosedError为还没有close，或数据已经不在了。

返回类型：[CurveReader](chronaxis.execution.curve_capture.md#api-CurveReader)。

源码：[`src/chronaxis/execution/curve_capture.py:313`](../../../src/chronaxis/execution/curve_capture.py#L313)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader"></a>
## `CurveReader`

读留下的取值；同一个信号只打开一次文件，用完一起关。

```python
CurveReader(tracks: dict, step: int) -> None
```


源码：[`src/chronaxis/execution/curve_capture.py:320`](../../../src/chronaxis/execution/curve_capture.py#L320)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-__init__"></a>
### `CurveReader.__init__`



```python
CurveReader.__init__(tracks: dict, step: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tracks`|dict|是|无|位置或关键字。信号名到_Track，都已写完；step (int): marks里相邻两个时刻隔多少条。|
|`step`|int|是|无|位置或关键字。step (int): marks里相邻两个时刻隔多少条。|

#### 返回说明

None。

#### 异常说明

无，文件用到时才打开。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:323`](../../../src/chronaxis/execution/curve_capture.py#L323)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-__enter__"></a>
### `CurveReader.__enter__`



```python
CurveReader.__enter__() -> 'CurveReader'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

自己。

#### 异常说明

无。

返回类型：[CurveReader](chronaxis.execution.curve_capture.md#api-CurveReader)。

源码：[`src/chronaxis/execution/curve_capture.py:327`](../../../src/chronaxis/execution/curve_capture.py#L327)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-__exit__"></a>
### `CurveReader.__exit__`

关闭打开过的文件。

```python
CurveReader.__exit__(kind: object, error: object, trace: object) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|object|是|无|位置或关键字。异常类型；error (object): 异常；trace (object): 回溯。|
|`error`|object|是|无|位置或关键字。error (object): 异常|
|`trace`|object|是|无|位置或关键字。trace (object): 回溯。|

#### 返回说明

None，异常会继续传给调用者。

#### 异常说明

关闭错误。

返回类型：None。

源码：[`src/chronaxis/execution/curve_capture.py:331`](../../../src/chronaxis/execution/curve_capture.py#L331)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-_load"></a>
### `CurveReader._load`

读出第start到stop条。

```python
CurveReader._load(name: str, start: int, stop: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名；start (int): 第一条；stop (int): 末尾，不含。|
|`start`|int|是|无|位置或关键字。start (int): 第一条|
|`stop`|int|是|无|位置或关键字。stop (int): 末尾，不含。|

#### 返回说明

CURVE_RECORD数组。

#### 异常说明

OSError为读不出。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/curve_capture.py:336`](../../../src/chronaxis/execution/curve_capture.py#L336)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-between"></a>
### `CurveReader.between`

一段时间里的取值，连同开始之前（含开始那一刻）的最后一次。

```python
CurveReader.between(name: str, start_ns: int, end_ns: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名；start_ns (int): 开始；end_ns (int): 结束，正好在这一刻的取值也要。|
|`start_ns`|int|是|无|位置或关键字。start_ns (int): 开始|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 结束，正好在这一刻的取值也要。|

#### 返回说明

CURVE_RECORD数组，时刻不降；开始之前没有取值时从第一条起，都没有时为空。

#### 异常说明

KeyError、OSError。

返回类型：np.ndarray。

源码：[`src/chronaxis/execution/curve_capture.py:348`](../../../src/chronaxis/execution/curve_capture.py#L348)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveReader-chunks"></a>
### `CurveReader.chunks`

从头到尾分块读一个信号。

```python
CurveReader.chunks(name: str, rows: int=1 << 16) -> 'Iterator[np.ndarray]'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名；rows (int): 一块多少条。|
|`rows`|int|否|1 << 16|位置或关键字。rows (int): 一块多少条。|

#### 返回说明

CURVE_RECORD数组的迭代器。

#### 异常说明

KeyError、OSError。

返回类型：Iterator[np.ndarray]。

源码：[`src/chronaxis/execution/curve_capture.py:364`](../../../src/chronaxis/execution/curve_capture.py#L364)（行号对应 Chronaxis 0.7.0 源码）。
