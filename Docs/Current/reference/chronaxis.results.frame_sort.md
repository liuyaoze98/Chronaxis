# `chronaxis.results.frame_sort`

为离线报文导出进行有界磁盘排序，不把整段报文留在内存。

输入为有限标量排序键和新导出自己的JSON记录，输出按键稳定排列的记录流。
写入（FIX-EXPORT-02）：缓冲最多64行，排好后只要最小的一行不早于当前文件的最后一行，就接着写进同一个文件，否则另起一个文件。
    读到的原帧、按时间算出的输出本来就基本按顺序到达，因此通常只写成一个或几个文件，不再每64行一个小文件。
封口：文件多于16个时才两两归并（每次只开两路输入，旧文件留作诊断且累计计入spool），降到16个以内为止。
回读：把剩下的文件按（键、追加先后）合并着读，不再重写一遍；等键仍按追加先后，结果与全部归并成一个文件相同。
旧调用默认用摘要绑定每行与结束标记；新版仅显式完整性诊断时启用。
不启用摘要时仍校验行结构、行长和结束计数，拒绝截断，不提供防篡改证明。
所有句柄在owner上登记，持续关闭失败仍可重试；本模块不读原日志或加载DBC。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[ResultFormatError](chronaxis.results.errors.md#api-ResultFormatError)

## 对象导航

|对象|用途|
|---|---|
|[`_row_order`](#api-_row_order)|取一行的排序依据。|
|[`FrameSort`](#api-FrameSort)|拥有一个新目录、最多64行缓冲和若干按键有序的文件；封口后仅接受顺序回读。|
|[`FrameSort.__init__`](#api-FrameSort-__init__)|预约并创建暂存。|
|[`FrameSort._check`](#api-FrameSort-_check)|在有界I/O间检查取消。|
|[`FrameSort._open`](#api-FrameSort-_open)|登记真实句柄后交付。|
|[`FrameSort._close_file`](#api-FrameSort-_close_file)|关闭成功才撤销登记。|
|[`FrameSort._mac`](#api-FrameSort-_mac)|把完整行绑定当前run及顺序。|
|[`FrameSort._write`](#api-FrameSort-_write)|有界编码并实写一行。|
|[`FrameSort._read`](#api-FrameSort-_read)|逐行核完整性，必须读到合法结束记录。|
|[`FrameSort.append`](#api-FrameSort-append)|预约后缓冲一条。|
|[`FrameSort._finish_run`](#api-FrameSort-_finish_run)|给正在写的文件写结束标记并关闭。|
|[`FrameSort._flush`](#api-FrameSort-_flush)|稳定排序有限缓冲并写盘：能接在当前文件后面就接着写，否则另起一个文件。|
|[`FrameSort._merge`](#api-FrameSort-_merge)|只保两路当前行进行稳定归并。|
|[`FrameSort.seal`](#api-FrameSort-seal)|结束写入；文件多于MERGE_FAN个时两两归并到不超过它，空输入也有完整结束记录。|
|[`FrameSort.replay`](#api-FrameSort-replay)|打开一个按（键、追加序号）有序的完整回读；可多次调用，每次从头读。|
|[`FrameSort._replay`](#api-FrameSort-_replay)|replay()的生成器本体。|
|[`FrameSort.rows`](#api-FrameSort-rows)|交付单一可关闭回读游标。|
|[`FrameSort.close`](#api-FrameSort-close)|关闭全部实际文件后释放自有预算；保暂存供诊断。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from hashlib import blake2b
from heapq import merge
from hmac import compare_digest
from pathlib import Path
from secrets import token_bytes
from .budget import _reserve_owned_ram, _release_owned_ram, _cleanup_owner, _close_file_handle
from .errors import ResultClosedError, ResultFormatError
```

</details>

<a id="api-_row_order"></a>
## `_row_order`

取一行的排序依据。

```python
_row_order(row: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|tuple|是|无|位置或关键字。row为(键, 追加序号, 记录)。|

### 返回说明

(键, 追加序号)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_sort.py:31`](../../../src/chronaxis/results/frame_sort.py#L31)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort"></a>
## `FrameSort`

拥有一个新目录、最多64行缓冲和若干按键有序的文件；封口后仅接受顺序回读。

building时_run_stream是正在写的文件（没有时为None），_run_rows是它已有的行数，_run_last是它最后一行的排序依据；
sealed后文件为“{level}-0.jsonl”至“{level}-{runs-1}.jsonl”，每个文件内按（键、追加序号）有序，不超过MERGE_FAN个。

```python
FrameSort(path, budget, *, check_cancel=None, buffer_rows=64, integrity=True, row_bytes: int=ROW_BYTES)
```


源码：[`src/chronaxis/results/frame_sort.py:36`](../../../src/chronaxis/results/frame_sort.py#L36)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-__init__"></a>
### `FrameSort.__init__`

预约并创建暂存。

```python
FrameSort.__init__(path, budget, *, check_cancel=None, buffer_rows=64, integrity=True, row_bytes: int=ROW_BYTES)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次排序使用的文件或新工作目录路径。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的ResourceBudget对象，用于检查内存和临时磁盘用量。当前对象在分配前申请额度，用完后归还；同一次运行的组件应使用同一个对象。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消检查函数。需要终止时由它抛出异常；None表示不额外调用取消检查。|
|`buffer_rows`|int|否|64|仅关键字。内存中积累多少条排序记录后写入暂存文件，正整数；不是总输出数量限制。|
|`integrity`|bool|否|True|仅关键字。是否执行本对象的额外内容摘要或认证核验；False仍保留结构、类型、预算及必要文件变化检查。|
|`row_bytes`|int|否|ROW_BYTES|仅关键字。row_bytes为每行JSON的字节上限，默认64 KiB， 导出索引在一份导出文件很多时放大（EXPORT-SPLIT-01），回读时每个打开的文件按它预约内存。|

#### 返回说明

__init__返回None；使用类名构造时得到已经初始化的对象。后续由该对象管理并关闭自己创建的资源。

#### 异常说明

配置/预算/I/O错。

本函数直接报告的具体错误：

- `ValueError`：`The frame sort buffer needs 1 to 64 rows`

源码：[`src/chronaxis/results/frame_sort.py:43`](../../../src/chronaxis/results/frame_sort.py#L43)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_check"></a>
### `FrameSort._check`

在有界I/O间检查取消。

```python
FrameSort._check()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

关闭或取消。

本函数直接报告的具体错误：

- `ResultClosedError`：`The frame sort is closed`

源码：[`src/chronaxis/results/frame_sort.py:68`](../../../src/chronaxis/results/frame_sort.py#L68)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_open"></a>
### `FrameSort._open`

登记真实句柄后交付。

```python
FrameSort._open(path, mode)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次排序使用的文件或新工作目录路径。|
|`mode`|str|是|无|位置或关键字。文件打开模式字符串，例如rb/wb；按当前读写用途传入。|

#### 返回说明

文件。

#### 异常说明

打开或登记失败。

源码：[`src/chronaxis/results/frame_sort.py:76`](../../../src/chronaxis/results/frame_sort.py#L76)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_close_file"></a>
### `FrameSort._close_file`

关闭成功才撤销登记。

```python
FrameSort._close_file(stream)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。当前已打开的二进制暂存流，函数在此读写或关闭；不是文件路径。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

关闭错保责任。

源码：[`src/chronaxis/results/frame_sort.py:84`](../../../src/chronaxis/results/frame_sort.py#L84)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_mac"></a>
### `FrameSort._mac`

把完整行绑定当前run及顺序。

```python
FrameSort._mac(path, index, body)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次排序使用的文件或新工作目录路径。|
|`index`|int|是|无|位置或关键字。该文件中的整数记录序号，纳入校验以发现调换顺序。|
|`body`|bytes|是|无|位置或关键字。一行UTF-8 JSON正文，不含前面的认证码和末尾换行。|

#### 返回说明

64字节摘要。

#### 异常说明

原类型错。

源码：[`src/chronaxis/results/frame_sort.py:89`](../../../src/chronaxis/results/frame_sort.py#L89)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_write"></a>
### `FrameSort._write`

有界编码并实写一行。

```python
FrameSort._write(stream, index, packet)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。当前已打开的二进制暂存流，函数在此读写或关闭；不是文件路径。|
|`index`|int|是|无|位置或关键字。将写入记录在本文件中的整数序号。|
|`packet`|dict[str, object]|是|无|位置或关键字。提供待写入排序暂存的一行JSON结构：数据行为排序键、序号和内容组成的三项结构，结束行为带end计数的对象；编码后不超过64KiB。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

配额/超行/写入错。

本函数直接报告的具体错误：

- `ResultFormatError`：`A frame sort line is longer than 64 KiB` - `OSError`：`Writing the frame sort made no progress`

源码：[`src/chronaxis/results/frame_sort.py:97`](../../../src/chronaxis/results/frame_sort.py#L97)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_read"></a>
### `FrameSort._read`

逐行核完整性，必须读到合法结束记录。

```python
FrameSort._read(path)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。本次排序使用的文件或新工作目录路径。|

#### 返回说明

记录生成器。

#### 异常说明

改写/截断/关闭错。

本函数直接报告的具体错误：

- `ResultFormatError`：`A frame sort row is cut off or too long` - `ResultFormatError`：`Frame sort row content or order was changed` - `ResultFormatError`：`Invalid frame sort row structure` - `ResultFormatError`：`The frame sort end record does not match`

源码：[`src/chronaxis/results/frame_sort.py:113`](../../../src/chronaxis/results/frame_sort.py#L113)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-append"></a>
### `FrameSort.append`

预约后缓冲一条。

```python
FrameSort.append(key, packet)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|tuple|是|无|位置或关键字。key有限同类型标量tuple、packet有限JSON对象。|
|`packet`|dict[str, object]|是|无|位置或关键字。提供一条待排序的有限JSON记录；和独立的key一起保存，编码后不能超过65000字节。这是导出数据，不是进程通信命令。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

结构/预算/I/O错。

本函数直接报告的具体错误：

- `ValueError`：`The frame sort needs the building state and finite scalar keys` - `ResultFormatError`：`A frame record is too large for a sort row`

源码：[`src/chronaxis/results/frame_sort.py:148`](../../../src/chronaxis/results/frame_sort.py#L148)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_finish_run"></a>
### `FrameSort._finish_run`

给正在写的文件写结束标记并关闭。

```python
FrameSort._finish_run()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

写入/配额/关闭错。

源码：[`src/chronaxis/results/frame_sort.py:163`](../../../src/chronaxis/results/frame_sort.py#L163)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_flush"></a>
### `FrameSort._flush`

稳定排序有限缓冲并写盘：能接在当前文件后面就接着写，否则另起一个文件。

```python
FrameSort._flush()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

排序/I/O/配额错。

源码：[`src/chronaxis/results/frame_sort.py:171`](../../../src/chronaxis/results/frame_sort.py#L171)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_merge"></a>
### `FrameSort._merge`

只保两路当前行进行稳定归并。

```python
FrameSort._merge(left, right, target)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`left`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。已排序的左侧临时文件。|
|`right`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。已排序的右侧临时文件。|
|`target`|[pathlib.Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。归并输出的新文件，逐行写入，不一次读完两个输入。|

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

输入校验/写入/关闭错。

源码：[`src/chronaxis/results/frame_sort.py:188`](../../../src/chronaxis/results/frame_sort.py#L188)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-seal"></a>
### `FrameSort.seal`

结束写入；文件多于MERGE_FAN个时两两归并到不超过它，空输入也有完整结束记录。

```python
FrameSort.seal()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

输入/预算/取消/I/O错。

本函数直接报告的具体错误：

- `ResultClosedError`：`The frame sort cannot be sealed twice`

源码：[`src/chronaxis/results/frame_sort.py:221`](../../../src/chronaxis/results/frame_sort.py#L221)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-replay"></a>
### `FrameSort.replay`

打开一个按（键、追加序号）有序的完整回读；可多次调用，每次从头读。

```python
FrameSort.replay()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(key,序号,记录)生成器，调用方负责close()。

#### 异常说明

未封口或已关闭时ResultClosedError；读取中的校验、预算、I/O错在迭代时抛出。只有一个文件时直接顺序读；有多个文件时各开一个读取游标按序合并，期间按文件数预约内存，生成器结束或被关闭时归还。

源码：[`src/chronaxis/results/frame_sort.py:239`](../../../src/chronaxis/results/frame_sort.py#L239)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-_replay"></a>
### `FrameSort._replay`

replay()的生成器本体。

```python
FrameSort._replay()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器。

#### 异常说明

同replay()。

源码：[`src/chronaxis/results/frame_sort.py:251`](../../../src/chronaxis/results/frame_sort.py#L251)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-rows"></a>
### `FrameSort.rows`

交付单一可关闭回读游标。

```python
FrameSort.rows()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

(key,序号,记录)生成器。

#### 异常说明

非sealed或已有游标。

本函数直接报告的具体错误：

- `ResultClosedError`：`The frame sort is not sealed, or its cursor was already handed out`

源码：[`src/chronaxis/results/frame_sort.py:285`](../../../src/chronaxis/results/frame_sort.py#L285)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-FrameSort-close"></a>
### `FrameSort.close`

关闭全部实际文件后释放自有预算；保暂存供诊断。

```python
FrameSort.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

返回None，不返回额外的计算值。

#### 异常说明

原关闭/释放错可重试。

源码：[`src/chronaxis/results/frame_sort.py:294`](../../../src/chronaxis/results/frame_sort.py#L294)（行号对应 Chronaxis 0.5.0 源码）。
