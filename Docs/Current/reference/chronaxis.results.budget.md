# `chronaxis.results.budget`

记录新分析部分已申请多少内存额度，以及还允许申请多少。超过配置上限时抛BudgetExceededError。这里的预算是字节数，不是金额，也不是操作系统对整个Python进程施加的硬限制。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)

## 对象导航

|对象|用途|
|---|---|
|[`_reserve_owned_ram`](#api-_reserve_owned_ram)|预约一笔RAM并按实际账本登记owner及指定槽位，覆盖成功后取消。|
|[`_release_owned_ram`](#api-_release_owned_ram)|抵销一笔实际自有RAM，释放前取消保留金额，释放后取消立即清账。|
|[`_cleanup_owner`](#api-_cleanup_owner)|尝试关闭构造未返回的真实owner，持续失败将恢复句柄附在原异常。|
|[`_close_file_handle`](#api-_close_file_handle)|关闭一个文件对象；带缓冲的文件关完后底层文件仍开着时，直接关闭底层文件。|
|[`ResourceBudget`](#api-ResourceBudget)|保存限额与单线程共享计数；每次申请失败都保持原计数不变。|
|[`ResourceBudget.__init__`](#api-ResourceBudget-__init__)|校验并初始化资源计数，不分配数组或创建文件。|
|[`ResourceBudget.attach_spare`](#api-ResourceBudget-attach_spare)|登记可让出数据的所有者；额度不够分析用时调用它的give_up。|
|[`ResourceBudget.hold_spare`](#api-ResourceBudget-hold_spare)|按行读信号表时，读一行之前先把剩下的内存全占上、读完马上退回多余的；这样的申请前后各调用一次，中间不让出数据。|
|[`ResourceBudget.try_spare`](#api-ResourceBudget-try_spare)|为可让出的数据申请额度；不够时不报错，也不动账本。|
|[`ResourceBudget.return_spare`](#api-ResourceBudget-return_spare)|交还可让出数据占的额度；文件已经删掉的暂存也交还。|
|[`ResourceBudget.reserve_ram`](#api-ResourceBudget-reserve_ram)|在分配前保守申请新层RAM，失败不修改账本。可让出的数据挡着时先让它让出。|
|[`ResourceBudget.release_ram`](#api-ResourceBudget-release_ram)|释放已有申请，不能凭负数或重复释放隐藏状态开销。|
|[`ResourceBudget.reserve_spool`](#api-ResourceBudget-reserve_spool)|写入前累计申请磁盘量，失败或部分写入也保守保留申请。可让出的数据挡着时先让它让出。|
|[`ResourceBudget._amount`](#api-ResourceBudget-_amount)|检查金额，防止布尔和负数影响预算。|
|[`ResourceBudget.snapshot`](#api-ResourceBudget-snapshot)|返回独立的小型资源快照，不修改计数。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from typing import IO
from .errors import BudgetExceededError
```

</details>

<a id="api-_reserve_owned_ram"></a>
## `_reserve_owned_ram`

预约一笔RAM并按实际账本登记owner及指定槽位，覆盖成功后取消。

```python
_reserve_owned_ram(owner, amount: int, slot: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|资源持有对象|是|无|位置或关键字。已初始化_budget、_held_cost及指定计数属性的对象；预约成功后把字节数记入这些属性。|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|
|`slot`|str|是|无|位置或关键字。当前对象中用于保存资源或其费用的属性名，例如"_row_cost"；只能指向本对象实际管理的项。释放成功后才清空对应项。|

### 返回说明

返回None，不返回额外的计算值。

### 异常说明

原预算/取消传播，未实际入账不增加自有费用。

### 边界说明

仅围绕一次单线程直接预算调用判断，不用子操作后的总额猜测借用费用。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:26`](../../../src/chronaxis/results/budget.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_release_owned_ram"></a>
## `_release_owned_ram`

抵销一笔实际自有RAM，释放前取消保留金额，释放后取消立即清账。

```python
_release_owned_ram(owner, amount: int, slot: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|资源持有对象|是|无|位置或关键字。实际持有预算预约的对象；从其计数中扣除已释放字节，避免重复归还额度。|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|
|`slot`|str|是|无|位置或关键字。owner持有实际_budget/_held_cost/slot；slot为对应实际费用。|

### 返回说明

返回None，不返回额外的计算值。

### 异常说明

原预算/取消传播，恢复后不得重复抵销已释放资源额度。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:43`](../../../src/chronaxis/results/budget.py#L43)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_cleanup_owner"></a>
## `_cleanup_owner`

尝试关闭构造未返回的真实owner，持续失败将恢复句柄附在原异常。

```python
_cleanup_owner(owner, exc: BaseException, attribute: str, label: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|可关闭资源对象|是|无|位置或关键字。构造只完成一部分的对象；调用其清理路径，释放已经取得的资源。|
|`exc`|BaseException|是|无|位置或关键字。本次操作的原异常，供附加关闭失败信息并保留原因链。不要用错误字符串代替异常对象。|
|`attribute`|str|是|无|位置或关键字。attribute为恢复属性名|
|`label`|str|是|无|位置或关键字。label为说明。|

### 返回说明

None，不覆盖原异常。

### 异常说明

关闭错误记录在原异常notes中，不向外替换它。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:61`](../../../src/chronaxis/results/budget.py#L61)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_close_file_handle"></a>
## `_close_file_handle`

关闭一个文件对象；带缓冲的文件关完后底层文件仍开着时，直接关闭底层文件。

```python
_close_file_handle(handle: IO) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|IO|是|无|位置或关键字。handle为调用方持有的文件对象，可以是带缓冲的二进制文件、文本读取文件、临时文件包装或无缓冲FileIO。|

### 返回说明

None。

### 异常说明

原close错误或取消（如KeyboardInterrupt）原样传播；句柄仍由调用方持有，可再次调用本函数重试。

### 边界说明

Python 3.14起，带缓冲的文件在底层文件关闭失败后，再调用close直接返回、不报错，也不再关闭底层文件（3.12、3.13会重新关闭）；临时文件包装在各版本第二次close都不再关闭文件。所以先按对象自己的方式关闭，关完再看底层文件，仍开着就直接关闭它，失败同样抛出，下次调用还会再关。第一次关闭失败时不在同一次调用里补关底层文件，每次调用至多让底层文件关闭一次。已经关好的文件再调用不做任何事。文本写入文件在3.14起重试时，文本层先刷新已释放的缓冲而报ValueError，本函数不处理；产品里没有需要重试关闭的文本写入文件。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:79`](../../../src/chronaxis/results/budget.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget"></a>
## `ResourceBudget`

保存限额与单线程共享计数；每次申请失败都保持原计数不变。

```python
ResourceBudget(memory_budget_bytes: int=1073741824, spool_quota_bytes: int | None=None)
```


源码：[`src/chronaxis/results/budget.py:102`](../../../src/chronaxis/results/budget.py#L102)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-__init__"></a>
### `ResourceBudget.__init__`

校验并初始化资源计数，不分配数组或创建文件。

```python
ResourceBudget.__init__(memory_budget_bytes: int=1073741824, spool_quota_bytes: int | None=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`memory_budget_bytes`|int|否|1073741824|位置或关键字。memory_budget_bytes为RAM估算bytes，省略时1073741824（1GiB），与配置省略时的默认值相同|
|`spool_quota_bytes`|int &#124; None|否|None|位置或关键字。spool_quota_bytes为可选累计限额。|

#### 返回说明

新账本。

#### 异常说明

ValueError为bool、非正数或非原生int。

本函数直接报告的具体错误：

- `ValueError`：`The RAM limit cannot be left out` - `ValueError`：`Resource limits must be positive int values`

源码：[`src/chronaxis/results/budget.py:106`](../../../src/chronaxis/results/budget.py#L106)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-attach_spare"></a>
### `ResourceBudget.attach_spare`

登记可让出数据的所有者；额度不够分析用时调用它的give_up。

```python
ResourceBudget.attach_spare(owner: 'CurveCapture') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|CurveCapture|是|无|位置或关键字。所有者；give_up(原因)要立即交还它占的全部额度，而且不能报错。|

#### 返回说明

None。

#### 异常说明

ValueError为已经登记过一个。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:126`](../../../src/chronaxis/results/budget.py#L126)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-hold_spare"></a>
### `ResourceBudget.hold_spare`

按行读信号表时，读一行之前先把剩下的内存全占上、读完马上退回多余的；这样的申请前后各调用一次，中间不让出数据。

```python
ResourceBudget.hold_spare(held: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`held`|bool|是|无|位置或关键字。占之前写True，退回以后写False；退回以后仍放不下的，这时才让出。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:136`](../../../src/chronaxis/results/budget.py#L136)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-try_spare"></a>
### `ResourceBudget.try_spare`

为可让出的数据申请额度；不够时不报错，也不动账本。

```python
ResourceBudget.try_spare(ram: int=0, spool: int=0) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ram`|int|否|0|位置或关键字。要占的内存字节数；spool (int): 要写进暂存的字节数。|
|`spool`|int|否|0|位置或关键字。spool (int): 要写进暂存的字节数。|

#### 返回说明

bool，False为额度不够。

#### 异常说明

ValueError为非法金额。

返回类型：bool。

源码：[`src/chronaxis/results/budget.py:146`](../../../src/chronaxis/results/budget.py#L146)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-return_spare"></a>
### `ResourceBudget.return_spare`

交还可让出数据占的额度；文件已经删掉的暂存也交还。

```python
ResourceBudget.return_spare(ram: int=0, spool: int=0) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ram`|int|否|0|位置或关键字。交还的内存字节数；spool (int): 交还的暂存字节数。|
|`spool`|int|否|0|位置或关键字。spool (int): 交还的暂存字节数。|

#### 返回说明

None。

#### 异常说明

ValueError为非法金额，或比占着的多。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:162`](../../../src/chronaxis/results/budget.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-reserve_ram"></a>
### `ResourceBudget.reserve_ram`

在分配前保守申请新层RAM，失败不修改账本。可让出的数据挡着时先让它让出。

```python
ResourceBudget.reserve_ram(amount: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

ValueError为金额错误；BudgetExceededError为超限。

返回类型：None。

源码：[`src/chronaxis/results/budget.py:175`](../../../src/chronaxis/results/budget.py#L175)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-release_ram"></a>
### `ResourceBudget.release_ram`

释放已有申请，不能凭负数或重复释放隐藏状态开销。

```python
ResourceBudget.release_ram(amount: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

ValueError为金额错误或超出当前申请。

本函数直接报告的具体错误：

- `ValueError`：`Freed more RAM than was reserved`

返回类型：None。

源码：[`src/chronaxis/results/budget.py:194`](../../../src/chronaxis/results/budget.py#L194)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-reserve_spool"></a>
### `ResourceBudget.reserve_spool`

写入前累计申请磁盘量，失败或部分写入也保守保留申请。可让出的数据挡着时先让它让出。

```python
ResourceBudget.reserve_spool(amount: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

ValueError为金额错误；BudgetExceededError为累计超配额。

本函数直接报告的具体错误：

- `BudgetExceededError`：`Temporary files on disk exceed spool_quota_bytes`

返回类型：None。

源码：[`src/chronaxis/results/budget.py:205`](../../../src/chronaxis/results/budget.py#L205)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-_amount"></a>
### `ResourceBudget._amount`

检查金额，防止布尔和负数影响预算。

```python
ResourceBudget._amount(amount: int) -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`amount`|int|是|无|位置或关键字。本次要申请或归还的内存字节数，填写非负整数。申请后计入本对象的占用；归还的数量不能超过本对象此前申请且尚未归还的数量。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

ValueError为非法金额。

本函数直接报告的具体错误：

- `ValueError`：`Resource amounts must be non-negative int values`

返回类型：None。

源码：[`src/chronaxis/results/budget.py:220`](../../../src/chronaxis/results/budget.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ResourceBudget-snapshot"></a>
### `ResourceBudget.snapshot`

返回独立的小型资源快照，不修改计数。

```python
ResourceBudget.snapshot() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

限额、当前/峰值RAM估算和累计spool预留。

#### 异常说明

无；整进程RSS不在此模型内。

返回类型：dict。

源码：[`src/chronaxis/results/budget.py:228`](../../../src/chronaxis/results/budget.py#L228)（行号对应 Chronaxis 0.7.0 源码）。
