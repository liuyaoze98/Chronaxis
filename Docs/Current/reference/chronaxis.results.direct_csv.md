# `chronaxis.results.direct_csv`

直接导出的CSV部分：按块读原始报文CSV，交出带帧字段的一批批帧；另把帧字段整批写成CSV行（FIX-CSV-01）。

写（build_csv_lines）：把帧字段整批写成“序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,”这种原始报文CSV行，
供outputs.can_frames.format为csv时使用；写法照旧设备的导出文件，本项目的原始报文CSV读取器配上相应的列映射即可读回。

读（CSVFileScanner）：解析由原始报文CSV读取器CANCSVRead完成——常见写法的行按块整批读出，个别读不通的行由它逐行解释
（远程帧、错误帧、CAN FD帧等也在其中）。本模块只把它交出的各段拼成直接导出用的FrameBatch：
经典数据帧与远程帧拆成字段列，错误帧、CAN FD帧保留原帧，由写出一侧逐帧处理。哪些行算一帧、时间怎样解释、
出错时报什么，都与读取器相同。来源不适合整批解析（时间为ISO文本、出现双引号、有固定值的字段等，FIX-EXPORT-03）时，
改用读取器逐条读出记录、每几千条拼成一批，仍由直接导出整批写出；读到中途才发现不能整批解析时，从头逐条读并跳过已经交出的帧。
布局缺帧格式（要靠DBC识别）或缺收发方向时抛DirectExportUnsupported，由调用方改走原有的逐帧路径；
数据错误与时间回退按读取器的文字报出。
CSV没有日期参照：anchor_ns为None，时间按“来源时间”交出（分析时间减去配置的固定偏移），与逐帧路径的导出时钟相同。
本模块只读输入文件，不写文件。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[CANCSVRead](chronaxis.sources.raw_csv.md#api-CANCSVRead)、[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)、[CSVBatchUnavailable](chronaxis.sources.raw_csv_batch.md#api-CSVBatchUnavailable)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)、[RawCANRecord](chronaxis.sources.raw_can.md#api-RawCANRecord)

## 对象导航

|对象|用途|
|---|---|
|[`CSVFileScanner`](#api-CSVFileScanner)|按块读一个原始报文CSV文件，交出一批一批的帧；对外的属性与方法同ASCFileScanner。|
|[`CSVFileScanner.__init__`](#api-CSVFileScanner-__init__)|核对声明并读到第一帧。|
|[`CSVFileScanner._reader`](#api-CSVFileScanner-_reader)|建立一个原始报文CSV读取器。|
|[`CSVFileScanner.analysis_ns`](#api-CSVFileScanner-analysis_ns)|把来源时间换成分析时间。|
|[`CSVFileScanner.rebuild_delta`](#api-CSVFileScanner-rebuild_delta)|给出本文件里“导出时钟减分析时间”的固定差，供报文重建判断相邻两帧的时间换算是否一致。|
|[`CSVFileScanner.batches`](#api-CSVFileScanner-batches)|从头读文件，逐批交出FrameBatch（可能为空批）。|
|[`CSVFileScanner._record_batches`](#api-CSVFileScanner-_record_batches)|用读取器从头逐条读，每RECORD_BATCH条拼成一批交出。|
|[`CSVFileScanner._records_batch`](#api-CSVFileScanner-_records_batch)|把逐条读出的一组记录拼成一批帧。|
|[`CSVFileScanner.frame_line`](#api-CSVFileScanner-frame_line)|给出本文件第ordinal帧的物理行号，供报出与读取器相同的带行号的错误（FIX-EXPORT-03）。|
|[`CSVFileScanner._batch`](#api-CSVFileScanner-_batch)|把一块的各段拼成一批帧。|
|[`build_csv_lines`](#api-build_csv_lines)|把一批帧整批写成原始报文CSV行。|
|[`build_csv_lines.digits`](#api-build_csv_lines-digits)|把一列非负整数按十进制写进表里并去掉前导零。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from ..sources.raw_can import RawCANRecord
from ..sources.raw_csv import CANCSVRead, CANCSVSpec
from ..sources.raw_csv_batch import CSV_BLOCK_BYTES, SCAN_COST_FACTOR, CSVBatchUnavailable
from .budget import _release_owned_ram, _reserve_owned_ram
from .errors import BudgetExceededError
from .direct_frames import DirectExportUnsupported, EXTENDED_BIT, FLAG_REMOTE, FLAG_TX, FrameBatch, FrameColumns, KIND_DATA, KIND_ERROR, KIND_FD, KIND_REMOTE
```

</details>

<a id="api-CSVFileScanner"></a>
## `CSVFileScanner`

按块读一个原始报文CSV文件，交出一批一批的帧；对外的属性与方法同ASCFileScanner。

key_base为行的来源时间加上它得到分析时间（即配置的固定偏移）；out_base为0（来源时间就是导出时钟）；
anchor_ns恒为None（CSV没有日期参照）。first_key为第一帧的分析时间，first_line为它的行号；
没有任何帧的文件empty为True，这两个值没有意义。batches()才真正读全文件。

```python
CSVFileScanner(spec: CANCSVSpec, budget: 'ResourceBudget', *, want_columns: bool=True, block_bytes: int=CSV_BLOCK_BYTES, check_cancel: 'Callable[[], None] | None'=None, pool: 'ThreadPoolExecutor | None'=None) -> None
```


源码：[`src/chronaxis/results/direct_csv.py:32`](../../../src/chronaxis/results/direct_csv.py#L32)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-__init__"></a>
### `CSVFileScanner.__init__`

核对声明并读到第一帧。

```python
CSVFileScanner.__init__(spec: CANCSVSpec, budget: 'ResourceBudget', *, want_columns: bool=True, block_bytes: int=CSV_BLOCK_BYTES, check_cancel: 'Callable[[], None] | None'=None, pool: 'ThreadPoolExecutor | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)|是|无|位置或关键字。spec为CANCSVSpec|
|`budget`|ResourceBudget|是|无|位置或关键字。budget为共享资源用量记录|
|`want_columns`|bool|否|True|仅关键字。want_columns不使用（CSV一律交出帧字段，写出时由字段生成）|
|`block_bytes`|int|否|CSV_BLOCK_BYTES|仅关键字。block_bytes为每次读入的字节数|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。check_cancel为可选的无参取消回调|
|`pool`|ThreadPoolExecutor &#124; None|否|None|仅关键字。pool为可选线程池，给了就提前整批解析几块。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为第一帧读不出（含布局缺帧格式、CAN FD标志）或没有收发方向；TypeError为spec类型不对；OSError为打不开文件。

返回类型：None。

源码：[`src/chronaxis/results/direct_csv.py:40`](../../../src/chronaxis/results/direct_csv.py#L40)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-_reader"></a>
### `CSVFileScanner._reader`

建立一个原始报文CSV读取器。

```python
CSVFileScanner._reader()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

CANCSVRead。

#### 异常说明

原构造错误。不保留时间原文与来源时间。

源码：[`src/chronaxis/results/direct_csv.py:71`](../../../src/chronaxis/results/direct_csv.py#L71)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-analysis_ns"></a>
### `CSVFileScanner.analysis_ns`

把来源时间换成分析时间。

```python
CSVFileScanner.analysis_ns(stamp_ns: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|np.ndarray|是|无|位置或关键字。stamp_ns为int64数组。|

#### 返回说明

int64数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_csv.py:76`](../../../src/chronaxis/results/direct_csv.py#L76)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-rebuild_delta"></a>
### `CSVFileScanner.rebuild_delta`

给出本文件里“导出时钟减分析时间”的固定差，供报文重建判断相邻两帧的时间换算是否一致。

```python
CSVFileScanner.rebuild_delta(legacy: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`legacy`|bool|是|无|位置或关键字。legacy不使用（只对BLF有区别）。|

#### 返回说明

int纳秒；同一来源的各CSV文件相同。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_csv.py:80`](../../../src/chronaxis/results/direct_csv.py#L80)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-batches"></a>
### `CSVFileScanner.batches`

从头读文件，逐批交出FrameBatch（可能为空批）。

```python
CSVFileScanner.batches()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器。

#### 异常说明

DirectExportUnsupported为有帧没有收发方向；CANTextError为某一行的数据问题或文件内时间回退（文字同读取器）；OSError为读文件失败；取消回调的异常原样传出。先按块整批解析：有线程池时提前读入几块并同时解析，按这几块的工作数组预约内存，生成器结束或被关闭时归还。来源或读到的某一块不能整批解析时（CSVBatchUnavailable），改由_record_batches逐条读，跳过已经交出的帧，结果与整批解析相同。

源码：[`src/chronaxis/results/direct_csv.py:85`](../../../src/chronaxis/results/direct_csv.py#L85)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-_record_batches"></a>
### `CSVFileScanner._record_batches`

用读取器从头逐条读，每RECORD_BATCH条拼成一批交出。

```python
CSVFileScanner._record_batches(skip: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`skip`|int|是|无|位置或关键字。skip为开头要跳过的帧数（整批解析已经交出的部分）。|

#### 返回说明

生成器，逐批交出FrameBatch。

#### 异常说明

同batches()；DirectExportUnsupported为内存预算不够或有帧没有收发方向。读取器本身在能整批解析的部分仍整批解析，遇到双引号等再改回逐行，结果与逐条迭代相同；这里只多建每条记录的对象。

源码：[`src/chronaxis/results/direct_csv.py:112`](../../../src/chronaxis/results/direct_csv.py#L112)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-_records_batch"></a>
### `CSVFileScanner._records_batch`

把逐条读出的一组记录拼成一批帧。

```python
CSVFileScanner._records_batch(records: list) -> FrameBatch
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`records`|list|是|无|位置或关键字。records为RawCANRecord列表（按文件先后，不为空）。|

#### 返回说明

FrameBatch（带帧字段）。

#### 异常说明

DirectExportUnsupported为有经典数据帧或远程帧没有收发方向。经典数据帧与远程帧拆成字段列（与_batch对逐行解释出的帧做法相同）；错误帧与CAN FD帧放进special保留原帧。各列先收进列表，最后一次换成数组。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/direct_csv.py:140`](../../../src/chronaxis/results/direct_csv.py#L140)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-frame_line"></a>
### `CSVFileScanner.frame_line`

给出本文件第ordinal帧的物理行号，供报出与读取器相同的带行号的错误（FIX-EXPORT-03）。

```python
CSVFileScanner.frame_line(batch: FrameBatch, index: int, ordinal: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。batch不使用|
|`index`|int|是|无|位置或关键字。index不使用|
|`ordinal`|int|是|无|位置或关键字。ordinal为这一帧是本文件的第几帧（从0数）。|

#### 返回说明

int（从1开始）。

#### 异常说明

读取器的异常；ValueError为文件里没有这么多帧（读取期间被改短）。整批读出的帧不带行号（单元格可以跨行），这里用读取器从头逐条数到这一帧，取它记下的行号。只在报错时调用。

返回类型：int。

源码：[`src/chronaxis/results/direct_csv.py:181`](../../../src/chronaxis/results/direct_csv.py#L181)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-CSVFileScanner-_batch"></a>
### `CSVFileScanner._batch`

把一块的各段拼成一批帧。

```python
CSVFileScanner._batch(block: 'CSVBlock', pieces: list) -> FrameBatch
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|CSVBlock|是|无|位置或关键字。block为CSVBlock|
|`pieces`|list|是|无|位置或关键字。pieces为CANCSVRead.column_pieces交出的段列表。|

#### 返回说明

FrameBatch（带帧字段）。

#### 异常说明

DirectExportUnsupported为有帧没有收发方向。整批读通的段直接取数组；逐行解释出的帧里，经典数据帧与远程帧拆成字段，错误帧与CAN FD帧放进special保留原帧。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/direct_csv.py:197`](../../../src/chronaxis/results/direct_csv.py#L197)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-build_csv_lines"></a>
## `build_csv_lines`

把一批帧整批写成原始报文CSV行。

```python
build_csv_lines(columns: FrameColumns, kind: np.ndarray, value_ns: np.ndarray, first_sequence: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为FrameColumns|
|`kind`|np.ndarray|是|无|位置或关键字。kind为帧型数组|
|`value_ns`|np.ndarray|是|无|位置或关键字。value_ns为各帧的写出时刻（int64纳秒：当地日期时间或经过时间）|
|`first_sequence`|int|是|无|位置或关键字。first_sequence为这批第一帧的序号（之后逐帧加1）。|

### 返回说明

(uint8数组，各行首尾相接、行尾LF；各行字节数的int64数组)。

### 异常说明

ValueError为出现错误帧或CAN FD帧（这种写法只表示经典数据帧与远程帧），或序号超过12位。行格式（GBK）: “序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,”，例如“0,1,接收,03:59:06.000.0,0x000001ac,标准帧,数据帧,0x08,66 03 E9 57 7C 7D 18 26 ,”。时间戳为写出时刻的时:分:秒.毫秒.微秒（毫秒三位，微秒不补零，不足1微秒的部分舍去；超过一天从00:00:00重新计）；ID为0x加8位小写十六进制；长度为0x加两位小写十六进制的DLC；数据每个字节两位大写十六进制加一个空格，字节数为min(DLC, 8)，远程帧没有数据。做法: 先按最宽的写法把每一行放进固定宽度的表，再把用不到的列（序号、通道、微秒的前导位，没有的数据字节）去掉。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_csv.py:271`](../../../src/chronaxis/results/direct_csv.py#L271)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-build_csv_lines-digits"></a>
### `build_csv_lines.digits`

把一列非负整数按十进制写进表里并去掉前导零。

```python
build_csv_lines.digits(name: str, values: np.ndarray, width: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为字段名|
|`values`|np.ndarray|是|无|位置或关键字。values为int64数组|
|`width`|int|是|无|位置或关键字。width为位数。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_csv.py:293`](../../../src/chronaxis/results/direct_csv.py#L293)（行号对应 Chronaxis 0.5.0 源码）。
