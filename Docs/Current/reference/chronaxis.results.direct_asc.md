# `chronaxis.results.direct_asc`

直接导出的ASC部分：按块找出每一帧、原位改写行首时间、把帧字段整批写成文本行（FIX-EXPORT-01）。

读（ASCFileScanner）：文件按块读入，一块里用数组运算找出每一行、每个字段的位置。符合“时间 通道 ID 方向 d DLC 数据…”
的经典数据行与符合“时间 CANFD 通道 方向 ID [名称] BRS ESI DLC 字节数 数据… [8个附加字段]”的CAN FD数据行（MF4-01/E1）整批核对并读出时间；
其余的行（文件头、注释、状态事件、远程帧、错误帧、含制表符或非ASCII字符的行）逐行交给原有读取器ASCRead的逐行解释函数，由它决定是文件头、不产生帧的计时行、还是一帧，或者报错。
因此哪些行算一帧、日期参照怎样确定，都与原读取器相同；整批核对只接受原读取器快速路径同样会接受的写法，
拿不准的一律交给它。原读取器报错、文件不是“base hex timestamps absolute”、中途出现新的触发块时，
抛DirectExportUnsupported，由调用方改走原有路径。文件内时间回退直接按原读取器的文字报错。
按时间范围读（FIX-EXPORT-02）：batches()给了范围时，先读文件开头一小段（文件头与第一条计时行，确定日期参照），
再按字节二分找到范围起点附近的行首，从那里读到范围终点为止；范围之间相隔较远时再次定位跳过去。文件内时间不减是二分的前提，
被跳过的字节不再逐行检查（其中的坏行、时间回退不会被发现）；读到的部分仍照常核对。tail_key()读文件末尾一段给出最后一帧的时间。
多进程切分（FIX-EXPORT-02）：给了进程池时，本进程照常按块读文件（要留着字节做逐行解释与原行复制），同时把每块的文件位置交给
工作进程，由它自己读出同一段字节做整批处理（scan_asc_span），只把各行、各字段的位置与数值传回来；块的先后、逐行解释、
时间先后的核对仍在本进程按文件先后做，所以结果与单进程相同。整批处理的速度受内存带宽限制，块小（256 KiB）时中间数组留在
处理器缓存里，分给几个进程才有明显收益；线程受全局锁限制，没有这个效果。
按记录读（FIX-EXPORT-03）：整批处理只认“base hex timestamps absolute”、默认解析版本、单个触发块、不超过9位小数的时间；
其余写法（base dec、相对时间、其他解析版本或编码）构造ASCFileScanner时抛ASCLayoutUnsupported，调用方改用ASCRecordScanner：
用原读取器ASCRead逐条读出记录，每几千条拼成一批（写法规整的帧拆成字段，错误帧等保留原帧），仍由直接导出整批写出。
读到中途才遇到的这类写法（另有Begin Triggerblock、超过9位小数的时间等），ASCFileScanner从出问题那一块的第一行起改为按记录读，
之前交出的帧不重复。按记录读的帧一律由字段生成行，不保留原行；读取器报的数据错误原样传出。直接导出假定一个文件内
“分析时间减文件内时间”“导出时钟减文件内时间”是常数、日期参照不变，按记录读时逐条核对，不满足就抛DirectExportUnsupported退回逐帧路径
（例如中途的触发块按“本块重新计时”解释，日期参照随之改变）。
写：rewrite_asc_lines把选中的行复制出来、只改行首的时间文字；build_asc_lines把帧字段整批写成与原有导出逐字节相同的文本行。
本模块只读输入文件，不写文件；每块的数组在该块处理完后即可释放。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCRead](chronaxis.sources.asc.md#api-ASCRead)、[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)

## 对象导航

|对象|用途|
|---|---|
|[`ASCLayoutUnsupported`](#api-ASCLayoutUnsupported)|ASC的写法不在整批处理的范围内，但原读取器逐条读得通（FIX-EXPORT-03）。|
|[`_records_batch`](#api-_records_batch)|把原读取器逐条读出的一组记录拼成一批帧。|
|[`_record_batches`](#api-_record_batches)|用原读取器从头逐条读一个ASC文件，从first_line行起每RECORD_BATCH条拼成一批交出。|
|[`_ASCBlock`](#api-_ASCBlock)|一块ASC文本整批处理后的结果。|
|[`_number`](#api-_number)|读出一批十进制数字段。|
|[`_word`](#api-_word)|判断一批字段是否恰好是给定文字。|
|[`_stamps`](#api-_stamps)|读出一批行首的时间：整数位、可选的小数点与小数位。|
|[`_identifiers`](#api-_identifiers)|读出一批十六进制报文ID，末尾的x或X表示扩展帧。|
|[`_directions`](#api-_directions)|读出一批方向字段：Rx、Tx、rx、tx、RX、TX。|
|[`_fd_lines`](#api-_fd_lines)|核对一批“时间 CANFD 通道 方向 ID [名称] BRS ESI DLC 字节数 数据… [8个附加字段]”的行并读出各字段（MF4-01/E1）。|
|[`_fd_lines.token`](#api-_fd_lines-token)|取每一行的第offset个字段。|
|[`scan_asc_block`](#api-scan_asc_block)|整批处理一块ASC文本：分行、分字段，核对经典数据行与CAN FD数据行并读出时间。|
|[`_classic_lines`](#api-_classic_lines)|核对一批“时间 通道 ID 方向 d DLC 数据…”的行，给出通过的那些行（条件见scan_asc_block）。|
|[`_classic_lines.token`](#api-_classic_lines-token)|取每个候选行的第offset个字段。|
|[`scan_asc_span`](#api-scan_asc_span)|在工作进程里读出文件的一段并整批处理；供进程池调用。|
|[`ASCFileScanner`](#api-ASCFileScanner)|按块读一个ASC文件，交出一批一批的帧；并给出本文件的时间常数。|
|[`ASCFileScanner.__init__`](#api-ASCFileScanner-__init__)|核对声明并读到第一帧。|
|[`ASCFileScanner._reader`](#api-ASCFileScanner-_reader)|建立一个原读取器。|
|[`ASCFileScanner._adopt`](#api-ASCFileScanner-_adopt)|从已确定日期参照的原读取器取本文件的时间常数。|
|[`ASCFileScanner.analysis_ns`](#api-ASCFileScanner-analysis_ns)|把行时间换成分析时间。|
|[`ASCFileScanner.rebuild_delta`](#api-ASCFileScanner-rebuild_delta)|给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差相同。|
|[`ASCFileScanner._blocks`](#api-ASCFileScanner-_blocks)|把文件切成以换行结尾的块。|
|[`ASCFileScanner._probe`](#api-ASCFileScanner-_probe)|找middle之后第一条完整的计时行。|
|[`ASCFileScanner._locate`](#api-ASCFileScanner-_locate)|按字节二分，找一个尽量靠后的行首：它之前的计时行都早于key，从它读起不会漏掉不早于key的行。|
|[`ASCFileScanner._range_blocks`](#api-ASCFileScanner-_range_blocks)|只读给定时间范围附近的字节，切成以换行结尾的块。|
|[`ASCFileScanner.tail_key`](#api-ASCFileScanner-tail_key)|给出文件最后一帧的分析时间，只读文件开头与末尾各一小段。|
|[`ASCFileScanner.batches`](#api-ASCFileScanner-batches)|按块读文件，逐块交出FrameBatch（可能为空批）。|
|[`ASCFileScanner._scan`](#api-ASCFileScanner-_scan)|batches()与tail_key()共用的读取过程。|
|[`ASCFileScanner._block_batches`](#api-ASCFileScanner-_block_batches)|把切好的各块整批处理后按文件先后交出。|
|[`ASCFileScanner._resume_line`](#api-ASCFileScanner-_resume_line)|给出正在处理、因写法不认而中止的那一块的第一行行号。|
|[`ASCFileScanner._take`](#api-ASCFileScanner-_take)|取一块整批处理的结果。|
|[`ASCFileScanner.frame_line`](#api-ASCFileScanner-frame_line)|给出一批里某一帧在文件里的物理行号（从1开始），供报出与原读取器相同的带行号的错误（FIX-EXPORT-03）。|
|[`ASCFileScanner._explain`](#api-ASCFileScanner-_explain)|把一行交给原读取器解释。|
|[`ASCFileScanner._finish`](#api-ASCFileScanner-_finish)|处理一块里需要逐行解释的行，核对时间先后，组成一批帧。|
|[`ASCFileScanner._finish.decode`](#api-ASCFileScanner-_finish-decode)|取出一行的文字。|
|[`ASCFileScanner._finish.resolve_with_fast`](#api-ASCFileScanner-_finish-resolve_with_fast)|日期参照尚未确定而第一条计时行已整批通过时，仍让原读取器看一遍这一行来确定参照。|
|[`ASCRecordScanner`](#api-ASCRecordScanner)|按记录读一个ASC文件，交出一批一批的帧（FIX-EXPORT-03）。|
|[`ASCRecordScanner.__init__`](#api-ASCRecordScanner-__init__)|核对声明并读到第一帧。|
|[`ASCRecordScanner.analysis_ns`](#api-ASCRecordScanner-analysis_ns)|把文件内时间换成分析时间。|
|[`ASCRecordScanner.rebuild_delta`](#api-ASCRecordScanner-rebuild_delta)|给出本文件里“导出时钟减分析时间”的固定差。|
|[`ASCRecordScanner.batches`](#api-ASCRecordScanner-batches)|从头逐条读文件，逐批交出FrameBatch。|
|[`ASCRecordScanner.frame_line`](#api-ASCRecordScanner-frame_line)|给出一批里某一帧的物理行号。|
|[`rewrite_asc_lines`](#api-rewrite_asc_lines)|把选中的行复制出来，只把行首的时间改成新的值（给了channel时另改通道号）。|
|[`_skip_blank`](#api-_skip_blank)|把各行的位置移过空格与制表符。|
|[`_rewrite_asc_channels`](#api-_rewrite_asc_channels)|把各行里的通道数字改成新值，其余字节不动（CHANNEL-MERGE-01）。|
|[`_SpecialRecord`](#api-_SpecialRecord)|把一帧原帧包成原有行写法需要的样子。frame为LegacyRawFrame；remote_dlc_known恒为True（特殊帧不是缺DLC的远程帧）。|
|[`_SpecialRecord.__init__`](#api-_SpecialRecord-__init__)|保存原帧。|
|[`_table_time`](#api-_table_time)|把各行的时间写进表的第0—21列（第21列是空格）。|
|[`_table_channel`](#api-_table_channel)|把各行的通道（最多5位）写进表的第at列起的5列，后面一列是空格。|
|[`_table_identifier`](#api-_table_identifier)|把各行的ID（最多8位小写十六进制）写进表的第at列起的8列，再后一列写扩展帧的x，然后一列是空格。|
|[`_table_payload`](#api-_table_payload)|把各行的数据字节写进表的第at列起：每个字节三列（空格与两位小写十六进制），只保留前size个字节；最后两列写回车换行。|
|[`_classic_text`](#api-_classic_text)|把一批经典数据帧写成文本行。|
|[`_fd_text`](#api-_fd_text)|把一批CAN FD数据帧写成文本行（MF4-01/E1）。|
|[`build_asc_lines`](#api-build_asc_lines)|把一批帧整批写成ASC文本行，写法与原有导出逐字节相同。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections import deque
from concurrent.futures import BrokenExecutor
from ..sources.asc import ASCRead, ASCSpec, MAX_ASC_LINE_CHARS, resolved_asc_spec
from ..sources.raw_can import CANTextError
from .budget import _release_owned_ram, _reserve_owned_ram
from .frame_exports import _asc_line
from .direct_frames import DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX, FrameBatch, FrameColumns, KIND_DATA, KIND_FD, KIND_REMOTE, POW10, asc_time_width, decimal_digits, frame_rows, gather_padded, gather_rows, record_view, woven_bytes, write_asc_times
```

</details>

<a id="api-ASCLayoutUnsupported"></a>
## `ASCLayoutUnsupported`

ASC的写法不在整批处理的范围内，但原读取器逐条读得通（FIX-EXPORT-03）。

构造ASCFileScanner时抛出（base dec、相对时间、其他解析版本或编码）表示调用方应改用ASCRecordScanner；
整批处理到中途抛出（另有触发块、时间文字超出9位小数等）时由ASCFileScanner自己接着按记录读，不传到外面。

```python
class ASCLayoutUnsupported(DirectExportUnsupported)
```

继承关系：[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/results/direct_asc.py:80`](../../../src/chronaxis/results/direct_asc.py#L80)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_records_batch"></a>
## `_records_batch`

把原读取器逐条读出的一组记录拼成一批帧。

```python
_records_batch(owner: 'ASCFileScanner | ASCRecordScanner', records: list) -> FrameBatch
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[ASCFileScanner](chronaxis.results.direct_asc.md#api-ASCFileScanner) &#124; [ASCRecordScanner](chronaxis.results.direct_asc.md#api-ASCRecordScanner)|是|无|位置或关键字。owner为扫描器（取key_base，并累加它的frames）|
|`records`|list|是|无|位置或关键字。records为RawCANRecord列表（按文件先后，不为空）。|

### 返回说明

FrameBatch，带帧字段与各帧的物理行号，不带原行的字节。

### 异常说明

无。做法与ASCFileScanner._finish对逐行解释出的帧相同（frame_rows）。文件内时间取分析时间减key_base。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/direct_asc.py:88`](../../../src/chronaxis/results/direct_asc.py#L88)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_record_batches"></a>
## `_record_batches`

用原读取器从头逐条读一个ASC文件，从first_line行起每RECORD_BATCH条拼成一批交出。

```python
_record_batches(owner: 'ASCFileScanner | ASCRecordScanner', first_line: int)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[ASCFileScanner](chronaxis.results.direct_asc.md#api-ASCFileScanner) &#124; [ASCRecordScanner](chronaxis.results.direct_asc.md#api-ASCRecordScanner)|是|无|位置或关键字。owner为扫描器（取spec、预算、取消回调与本文件的时间常数，预约记在它的_record_cost上）|
|`first_line`|int|是|无|位置或关键字。first_line为从这一物理行起交出（之前的记录照常解释与核对，但不交出）。|

### 返回说明

生成器，逐批交出FrameBatch。

### 异常说明

读取器的异常（数据错误、时间回退，文字同原读取器）；DirectExportUnsupported为某条记录的“导出时钟减分析时间”或日期参照与本文件的常数不同（直接导出不处理，交逐帧路径）；预算错误。

源码：[`src/chronaxis/results/direct_asc.py:101`](../../../src/chronaxis/results/direct_asc.py#L101)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ASCBlock"></a>
## `_ASCBlock`

一块ASC文本整批处理后的结果。

buffer为这一块的字节（只读uint8）；line_start、line_end为每行第一个字节与换行符的位置；
fast_index为整批核对通过的数据行的行号（块内，从0开始，升序），fast_kind（帧型）、fast_stamp、fast_field、columns与它逐个对应；
slow_index为需要逐行解释的行号（非空白且没有通过整批核对的行）。

```python
class _ASCBlock
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('buffer', 'line_start', 'line_end', 'fast_index', 'fast_kind', 'fast_stamp', 'fast_field', 'columns', 'slow_index')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_asc.py:131`](../../../src/chronaxis/results/direct_asc.py#L131)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_number"></a>
## `_number`

读出一批十进制数字段。

```python
_number(buffer, start, length, limit_digits)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。这一块文本的字节，uint8数组。|
|`start`|numpy.ndarray|是|无|位置或关键字。各数字字段在buffer里的起点，int64数组。|
|`length`|numpy.ndarray|是|无|位置或关键字。各数字字段的字节数，int64数组，与start等长。|
|`limit_digits`|int|是|无|位置或关键字。允许的最多位数；位数超出的字段在返回的第二项里标为False。|

### 返回说明

(值int64数组, 是否全为数字且位数在1到limit_digits之间的bool数组)。

### 异常说明

无。位数超限的值没有意义，只看第二项。

源码：[`src/chronaxis/results/direct_asc.py:142`](../../../src/chronaxis/results/direct_asc.py#L142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_word"></a>
## `_word`

判断一批字段是否恰好是给定文字。

```python
_word(buffer, start, length, text)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。这一块文本的字节，uint8数组。|
|`start`|numpy.ndarray|是|无|位置或关键字。各字段在buffer里的起点，int64数组。|
|`length`|numpy.ndarray|是|无|位置或关键字。各字段的字节数，int64数组，与start等长。|
|`text`|bytes|是|无|位置或关键字。要比较的文字；字段的字节与它完全相同才算相符。|

### 返回说明

bool数组。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_asc.py:156`](../../../src/chronaxis/results/direct_asc.py#L156)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_stamps"></a>
## `_stamps`

读出一批行首的时间：整数位、可选的小数点与小数位。

```python
_stamps(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。buffer为块字节|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各时间字段的起点（int64，不为空）|
|`length`|np.ndarray|是|无|位置或关键字。length为各时间字段的长度（int64）。|

### 返回说明

(int64纳秒数组, 写法是否可以整批处理的bool数组)。

### 异常说明

无。可以整批处理指不超过10位整数（不超过9223372035秒）、不超过9位小数的十进制数；不满足的那些行，值没有意义。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:165`](../../../src/chronaxis/results/direct_asc.py#L165)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_identifiers"></a>
## `_identifiers`

读出一批十六进制报文ID，末尾的x或X表示扩展帧。

```python
_identifiers(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。buffer为块字节|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各字段的起点（int64）|
|`length`|np.ndarray|是|无|位置或关键字。length为各字段的长度（int64）。|

### 返回说明

(ID int64数组, 是否扩展帧bool数组, 是否写法正确且不超出11位或29位的bool数组)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:194`](../../../src/chronaxis/results/direct_asc.py#L194)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_directions"></a>
## `_directions`

读出一批方向字段：Rx、Tx、rx、tx、RX、TX。

```python
_directions(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。buffer为块字节|
|`begin`|np.ndarray|是|无|位置或关键字。begin为各字段的起点（int64）|
|`length`|np.ndarray|是|无|位置或关键字。length为各字段的长度（int64）。|

### 返回说明

(是否发送bool数组, 是否写法正确bool数组)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:211`](../../../src/chronaxis/results/direct_asc.py#L211)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_lines"></a>
## `_fd_lines`

核对一批“时间 CANFD 通道 方向 ID [名称] BRS ESI DLC 字节数 数据… [8个附加字段]”的行并读出各字段（MF4-01/E1）。

```python
_fd_lines(buffer: np.ndarray, token_start: np.ndarray, token_end: np.ndarray, base: np.ndarray, fields: np.ndarray, want_columns: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。buffer为块字节|
|`token_start`|np.ndarray|是|无|位置或关键字。token_start为全块各字段的起点|
|`token_end`|np.ndarray|是|无|位置或关键字。token_end为全块各字段的终点|
|`base`|np.ndarray|是|无|位置或关键字。base为这些行第一个字段的序号|
|`fields`|np.ndarray|是|无|位置或关键字。fields为各行的字段数（不少于6）|
|`want_columns`|bool|是|无|位置或关键字。want_columns为True时同时给出字段列。|

### 返回说明

(int64纳秒时间, 时间字段末尾的位置, 是否整批核对通过的bool数组, FrameColumns或None)；前两项与字段列里没有通过的行没有意义。

### 异常说明

无。接受的写法与原读取器相同或更严：通道1至65536；ID后面可以有一个名称（不是0也不是1的任何文字）；BRS、ESI为0或1；DLC为一位十六进制，字节数与它对应；每个数据字节两位十六进制，字节之间恰好一个空格；行尾没有别的字段，或恰好8个数，前两个十进制、其余十六进制，都不超过64位。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:220`](../../../src/chronaxis/results/direct_asc.py#L220)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_lines-token"></a>
### `_fd_lines.token`

取每一行的第offset个字段。

```python
_fd_lines.token(offset: 'int | np.ndarray')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`offset`|int &#124; np.ndarray|是|无|位置或关键字。offset为字段序号，可为数组。|

#### 返回说明

(起点, 长度)，没有该字段时长度为0。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_asc.py:232`](../../../src/chronaxis/results/direct_asc.py#L232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-scan_asc_block"></a>
## `scan_asc_block`

整批处理一块ASC文本：分行、分字段，核对经典数据行与CAN FD数据行并读出时间。

```python
scan_asc_block(raw, want_columns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`raw`|bytes|是|无|位置或关键字。一块ASC文本，须以换行符结尾（调用方按行切块）。|
|`want_columns`|bool|是|无|位置或关键字。True时同时读出各行的通道、ID、方向、DLC与数据（跨格式导出用）；False时只读时间与行位置。|

### 返回说明

_ASCBlock。

### 异常说明

无；任何不完全符合的行都只是归入slow_index，由调用方逐行解释。CAN FD行的条件见_fd_lines；经典数据行整批核对通过的条件与原读取器的快速路径相同或更严：整行只有可见ASCII字符与空格；时间为不超过10位整数（不超过9223372035秒）、不超过9位小数的十进制数；通道1至65536；ID为不超过8位十六进制，可带x表示扩展帧，且不超出11位或29位；方向为Rx/Tx/rx/tx/RX/TX；类型为d；DLC为一位十六进制，数据字节数为min(DLC, 8)，每个两位十六进制；行尾没有别的字段，或是完整的统计尾“Length = n BitCount = n ID = n”（n为十进制，最后一个等于报文ID）。本函数不依赖任何共享状态，可以在线程里对不同的块同时调用。

源码：[`src/chronaxis/results/direct_asc.py:298`](../../../src/chronaxis/results/direct_asc.py#L298)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_classic_lines"></a>
## `_classic_lines`

核对一批“时间 通道 ID 方向 d DLC 数据…”的行，给出通过的那些行（条件见scan_asc_block）。

```python
_classic_lines(buffer: np.ndarray, token_start: np.ndarray, token_end: np.ndarray, line_start: np.ndarray, rows: np.ndarray, base: np.ndarray, fields: np.ndarray, want_columns: bool) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。buffer为块字节|
|`token_start`|np.ndarray|是|无|位置或关键字。token_start为全块各字段的起点|
|`token_end`|np.ndarray|是|无|位置或关键字。token_end为全块各字段的终点|
|`line_start`|np.ndarray|是|无|位置或关键字。line_start为全块各行的起点|
|`rows`|np.ndarray|是|无|位置或关键字。rows为候选行的行号|
|`base`|np.ndarray|是|无|位置或关键字。base为这些行第一个字段的序号|
|`fields`|np.ndarray|是|无|位置或关键字。fields为各行的字段数（不少于6）|
|`want_columns`|bool|是|无|位置或关键字。want_columns为True时同时给出字段列。|

### 返回说明

(通过的行号, 帧型uint8数组, int64纳秒时间, 行首到时间文字末尾的字节数, FrameColumns或None)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:364`](../../../src/chronaxis/results/direct_asc.py#L364)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_classic_lines-token"></a>
### `_classic_lines.token`

取每个候选行的第offset个字段。

```python
_classic_lines.token(offset: 'int | np.ndarray')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`offset`|int &#124; np.ndarray|是|无|位置或关键字。offset为字段序号，可为数组。|

#### 返回说明

(起点, 长度)，没有该字段时长度为0。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_asc.py:374`](../../../src/chronaxis/results/direct_asc.py#L374)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-scan_asc_span"></a>
## `scan_asc_span`

在工作进程里读出文件的一段并整批处理；供进程池调用。

```python
scan_asc_span(path: str, offset: int, length: int, padded: bool, want_columns: bool) -> _ASCBlock
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str|是|无|位置或关键字。path为文件路径|
|`offset`|int|是|无|位置或关键字。offset为这一块在文件里的起点（字节位置）|
|`length`|int|是|无|位置或关键字。length为这一块的字节数，主进程已按行切好、以换行结尾|
|`padded`|bool|是|无|位置或关键字。padded为True表示这是文件最后一行、没有换行符，读出后补上CR+LF（与主进程拿着的字节相同）|
|`want_columns`|bool|是|无|位置或关键字。want_columns为True时同时读出通道、ID、方向、DLC与数据。|

### 返回说明

_ASCBlock，其中buffer为None——主进程自己留着这一块的字节，不必传回。

### 异常说明

OSError为读不到这么多字节（文件在读取期间变短）。每个工作进程把打开过的文件留着，同一个文件的后续各块不再重新打开；换到别的文件时关掉旧的。

返回类型：[_ASCBlock](chronaxis.results.direct_asc.md#api-_ASCBlock)。

源码：[`src/chronaxis/results/direct_asc.py:430`](../../../src/chronaxis/results/direct_asc.py#L430)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner"></a>
## `ASCFileScanner`

按块读一个ASC文件，交出一批一批的帧；并给出本文件的时间常数。

构造时用原读取器读到第一帧，取得它确定的日期参照，换成三个常数：
key_base（行时间加它得到分析时间）、out_base（行时间加它得到导出时钟）、anchor_ns（日期参照，没有日期时为None）。
first_key为第一帧的分析时间，first_line为它的行号。没有任何帧的文件empty为True，这些值没有意义。
batches()才真正读全文件。

```python
ASCFileScanner(spec, budget, *, want_columns=False, block_bytes=ASC_BLOCK_BYTES, check_cancel=None, pool=None, processes: 'ProcessPoolExecutor | None'=None, process_workers: int=0)
```


源码：[`src/chronaxis/results/direct_asc.py:454`](../../../src/chronaxis/results/direct_asc.py#L454)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-__init__"></a>
### `ASCFileScanner.__init__`

核对声明并读到第一帧。

```python
ASCFileScanner.__init__(spec, budget, *, want_columns=False, block_bytes=ASC_BLOCK_BYTES, check_cancel=None, pool=None, processes: 'ProcessPoolExecutor | None'=None, process_workers: int=0)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。这个ASC文件的读取声明：路径、编码、时间参考、偏移与显式给出的开始时刻。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的资源用量记录；读入与整批处理各块前按块大小的若干倍预约内存。|
|`want_columns`|bool|否|False|仅关键字。want_columns为True时每批带帧字段（跨格式导出用）|
|`block_bytes`|int|否|ASC_BLOCK_BYTES|仅关键字。每次读入的字节数，默认4 MiB；测试用小值核对结果不随块的切法变化。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，每读一块调用一次；它抛出的异常原样传出。|
|`pool`|concurrent.futures.ThreadPoolExecutor &#124; None|否|None|仅关键字。可选线程池；给了就同时整批处理几块，结果仍按文件先后交出。|
|`processes`|ProcessPoolExecutor &#124; None|否|None|仅关键字。processes为可选进程池，给了就把各块交给工作进程整批处理（优先于线程池）|
|`process_workers`|int|否|0|仅关键字。process_workers为进程池的进程数，给了进程池时须不小于1。|

#### 返回说明

None。

#### 异常说明

ASCLayoutUnsupported为编码、解析版本或头部写法不在整批处理范围内（调用方改用ASCRecordScanner）；DirectExportUnsupported为首帧不在直接导出范围内（含原读取器报错）；TypeError为spec类型不对；ValueError为给了进程池却没有给进程数；OSError为打不开文件。

源码：[`src/chronaxis/results/direct_asc.py:463`](../../../src/chronaxis/results/direct_asc.py#L463)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_reader"></a>
### `ASCFileScanner._reader`

建立一个原读取器。

```python
ASCFileScanner._reader()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

ASCRead。

#### 异常说明

原构造错误。只借用它的逐行解释与日期参照规则。

源码：[`src/chronaxis/results/direct_asc.py:508`](../../../src/chronaxis/results/direct_asc.py#L508)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_adopt"></a>
### `ASCFileScanner._adopt`

从已确定日期参照的原读取器取本文件的时间常数。

```python
ASCFileScanner._adopt(reader)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|[ASCRead](chronaxis.sources.asc.md#api-ASCRead)|是|无|位置或关键字。已经读到第一帧、确定了日期参照的原读取器。|

#### 返回说明

None。

#### 异常说明

ASCLayoutUnsupported为文件不是十六进制、绝对时间的写法。

源码：[`src/chronaxis/results/direct_asc.py:512`](../../../src/chronaxis/results/direct_asc.py#L512)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-analysis_ns"></a>
### `ASCFileScanner.analysis_ns`

把行时间换成分析时间。

```python
ASCFileScanner.analysis_ns(stamp_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stamp_ns`|numpy.ndarray|是|无|位置或关键字。各帧的行时间，int64纳秒数组。|

#### 返回说明

int64数组。

#### 异常说明

无。ASC的分析时间是精确整数。

源码：[`src/chronaxis/results/direct_asc.py:521`](../../../src/chronaxis/results/direct_asc.py#L521)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-rebuild_delta"></a>
### `ASCFileScanner.rebuild_delta`

给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差相同。

```python
ASCFileScanner.rebuild_delta(legacy: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`legacy`|bool|是|无|位置或关键字。legacy不使用（只对BLF有区别）。|

#### 返回说明

int纳秒。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:525`](../../../src/chronaxis/results/direct_asc.py#L525)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_blocks"></a>
### `ASCFileScanner._blocks`

把文件切成以换行结尾的块。

```python
ASCFileScanner._blocks(stream)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。已打开的二进制输入流，从文件开头读起。|

#### 返回说明

生成器，逐块交出(这一块在文件里的起点, bytes, 是否补了行尾)。

#### 异常说明

DirectExportUnsupported为一行超过长度上限；取消回调的异常原样传出。

源码：[`src/chronaxis/results/direct_asc.py:530`](../../../src/chronaxis/results/direct_asc.py#L530)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_probe"></a>
### `ASCFileScanner._probe`

找middle之后第一条完整的计时行。

```python
ASCFileScanner._probe(stream: 'BinaryIO', middle: int, high: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。stream为已打开的二进制输入流|
|`middle`|int|是|无|位置或关键字。middle为起找位置（它所在的那一行不完整，跳过）|
|`high`|int|是|无|位置或关键字。high为不必再往后找的位置。|

#### 返回说明

(该行行首的字节位置, 行时间纳秒)；到high或文件末尾都没有计时行时为None。

#### 异常说明

OSError为读文件失败。计时行指行首是十进制时间的行（帧与带时间的事件都算）；文件头、注释等不带时间的行跳过。

源码：[`src/chronaxis/results/direct_asc.py:556`](../../../src/chronaxis/results/direct_asc.py#L556)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_locate"></a>
### `ASCFileScanner._locate`

按字节二分，找一个尽量靠后的行首：它之前的计时行都早于key，从它读起不会漏掉不早于key的行。

```python
ASCFileScanner._locate(stream: 'BinaryIO', key: int, low: int, size: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。stream为已打开的二进制输入流|
|`key`|int|是|无|位置或关键字。key为分析时间；low为已知满足条件的行首（此前读到的行都早于key）|
|`low`|int|是|无|位置或关键字。low为已知满足条件的行首（此前读到的行都早于key）|
|`size`|int|是|无|位置或关键字。size为文件字节数。|

#### 返回说明

行首的字节位置，不小于low。

#### 异常说明

OSError为读文件失败。前提是文件内时间不减。收窄到SEEK_WINDOW以内就停，所以返回位置与真正的起点之间最多相差这么多字节。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:584`](../../../src/chronaxis/results/direct_asc.py#L584)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_range_blocks"></a>
### `ASCFileScanner._range_blocks`

只读给定时间范围附近的字节，切成以换行结尾的块。

```python
ASCFileScanner._range_blocks(stream: 'BinaryIO', ranges: 'Sequence[tuple[int, int]]', state: dict, tail_from: 'int | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`stream`|BinaryIO|是|无|位置或关键字。stream为已打开的二进制输入流|
|`ranges`|Sequence[tuple[int, int]]|是|无|位置或关键字。ranges为按先后排好、互不重叠的(起点, 终点)分析时间范围列表；tail_from不为None时忽略ranges：确定日期参照后直接跳到这个字节位置之后的第一个行首，读到文件末尾（取末帧时间用）。|
|`state`|dict|是|无|位置或关键字。state为batches()的跨块状态（日期参照是否已确定、已处理到的行时间、跳过的字节段）|
|`tail_from`|int &#124; None|否|None|位置或关键字。tail_from不为None时忽略ranges：确定日期参照后直接跳到这个字节位置之后的第一个行首，读到文件末尾（取末帧时间用）。|

#### 返回说明

生成器，逐块交出(这一块在文件里的起点, bytes, 是否补了行尾)。

#### 异常说明

DirectExportUnsupported为一行超过长度上限；OSError为读文件失败；取消回调的异常原样传出。做法: 日期参照确定之前按HEAD_BYTES顺序读；之后每读一块前看已处理到的时间——已过当前范围的终点就换下一个范围（没有了就结束），还没到当前范围的起点且值得跳就二分定位过去。已处理到的时间由_finish更新，提前读入几块时它滞后几块，只会多读，不会少读。

源码：[`src/chronaxis/results/direct_asc.py:601`](../../../src/chronaxis/results/direct_asc.py#L601)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-tail_key"></a>
### `ASCFileScanner.tail_key`

给出文件最后一帧的分析时间，只读文件开头与末尾各一小段。

```python
ASCFileScanner.tail_key()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

int纳秒；没有任何帧的文件为None。

#### 异常说明

同batches()。结果只算一次。末尾这一段里没有帧（例如文件以大段注释结束）时把这一段放大再读，直到读到帧为止。

源码：[`src/chronaxis/results/direct_asc.py:656`](../../../src/chronaxis/results/direct_asc.py#L656)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-batches"></a>
### `ASCFileScanner.batches`

按块读文件，逐块交出FrameBatch（可能为空批）。

```python
ASCFileScanner.batches(ranges: 'Sequence[tuple[int, int]] | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ranges`|Sequence[tuple[int, int]] &#124; None|否|None|位置或关键字。ranges为None时从头读全文件|

#### 返回说明

生成器。

#### 异常说明

DirectExportUnsupported为出现直接导出不处理的内容；CANTextError为文件内时间回退；OSError为读文件失败；取消回调的异常原样传出。有线程池时提前读入几块并同时做整批处理；需要逐行解释的行与时间先后的核对仍在本线程按文件先后做。处理期间按块大小的若干倍预约内存，生成器结束或被关闭时归还。按范围读时被跳过的字节不检查，见模块说明。

源码：[`src/chronaxis/results/direct_asc.py:682`](../../../src/chronaxis/results/direct_asc.py#L682)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_scan"></a>
### `ASCFileScanner._scan`

batches()与tail_key()共用的读取过程。

```python
ASCFileScanner._scan(ranges: 'Sequence[tuple[int, int]] | None', tail_from: 'int | None')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ranges`|Sequence[tuple[int, int]] &#124; None|是|无|位置或关键字。ranges为要读的时间范围列表，含义同batches()|
|`tail_from`|int &#124; None|是|无|位置或关键字。tail_from为字节位置，不为None时只读文件开头与这个位置之后的部分。|

#### 返回说明

生成器，逐块交出FrameBatch。

#### 异常说明

同batches()。

源码：[`src/chronaxis/results/direct_asc.py:694`](../../../src/chronaxis/results/direct_asc.py#L694)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_block_batches"></a>
### `ASCFileScanner._block_batches`

把切好的各块整批处理后按文件先后交出。

```python
ASCFileScanner._block_batches(blocks: 'Iterator[tuple[int, bytes, bool]]', reader: ASCRead, state: dict, waiting: deque, ahead: int, path: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`blocks`|Iterator[tuple[int, bytes, bool]]|是|无|位置或关键字。blocks为_blocks或_range_blocks的生成器|
|`reader`|[ASCRead](chronaxis.sources.asc.md#api-ASCRead)|是|无|位置或关键字。reader为逐行解释用的原读取器|
|`state`|dict|是|无|位置或关键字。state为跨块状态|
|`waiting`|deque|是|无|位置或关键字。waiting为在途块的队列（由_scan在结束时取消）|
|`ahead`|int|是|无|位置或关键字。ahead为同时在途的块数|
|`path`|str|是|无|位置或关键字。path为文件路径文字（交给工作进程）。|

#### 返回说明

生成器，逐块交出FrameBatch。

#### 异常说明

同batches()；ASCLayoutUnsupported为某一块里有整批处理不认的写法。

源码：[`src/chronaxis/results/direct_asc.py:724`](../../../src/chronaxis/results/direct_asc.py#L724)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_resume_line"></a>
### `ASCFileScanner._resume_line`

给出正在处理、因写法不认而中止的那一块的第一行行号。

```python
ASCFileScanner._resume_line(state: dict) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`state`|dict|是|无|位置或关键字。state为跨块状态（lines为此前各块的行数，skipped为按范围读时跳过的字节段）。|

#### 返回说明

int，从1开始。

#### 异常说明

OSError为读文件失败。跳过的字节段里的行要另外数上（只在这时读一遍那些字节）。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:747`](../../../src/chronaxis/results/direct_asc.py#L747)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_take"></a>
### `ASCFileScanner._take`

取一块整批处理的结果。

```python
ASCFileScanner._take(item: tuple) -> tuple
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|tuple|是|无|位置或关键字。item为(本进程留着的字节或None, Future, 这一块在文件里的起点)。|

#### 返回说明

(_ASCBlock, 这一块在文件里的起点)。

#### 异常说明

DirectExportUnsupported为工作进程异常结束或读到的字节与本进程不一致；整批处理的其他异常原样传出。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:760`](../../../src/chronaxis/results/direct_asc.py#L760)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-frame_line"></a>
### `ASCFileScanner.frame_line`

给出一批里某一帧在文件里的物理行号（从1开始），供报出与原读取器相同的带行号的错误（FIX-EXPORT-03）。

```python
ASCFileScanner.frame_line(batch: FrameBatch, index: int, ordinal: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。batch为本扫描器交出的FrameBatch（带origin与start）|
|`index`|int|是|无|位置或关键字。index为这一帧在批里的位置|
|`ordinal`|int|是|无|位置或关键字。ordinal不使用（行号由字节位置算出）。|

#### 返回说明

int。

#### 异常说明

OSError为读文件失败。做法: 这一行行首在文件里的字节位置等于batch.origin加start，数出它之前的换行符个数再加1；按范围读时跳过的字节也照数，所以行号与从头逐行读的原读取器相同。只在报错时调用，读一遍该位置之前的字节。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:777`](../../../src/chronaxis/results/direct_asc.py#L777)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_explain"></a>
### `ASCFileScanner._explain`

把一行交给原读取器解释。

```python
ASCFileScanner._explain(reader, state, text, number)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|[ASCRead](chronaxis.sources.asc.md#api-ASCRead)|是|无|位置或关键字。借来逐行解释的原读取器。|
|`state`|dict|是|无|位置或关键字。跨块的扫描状态：'resolved'为是否已确定日期参照，'last'为上一条计时行的时间，'lines'为已读行数。|
|`text`|str|是|无|位置或关键字。去掉首尾空白的一行文字。|
|`number`|int|是|无|位置或关键字。这一行在文件内的行号，从1开始，报错时用。|

#### 返回说明

原读取器的结果（一帧的记录或None）。

#### 异常说明

DirectExportUnsupported为原读取器报错、文件写法不在范围内或日期参照与构造时不同。

源码：[`src/chronaxis/results/direct_asc.py:798`](../../../src/chronaxis/results/direct_asc.py#L798)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_finish"></a>
### `ASCFileScanner._finish`

处理一块里需要逐行解释的行，核对时间先后，组成一批帧。

```python
ASCFileScanner._finish(reader: ASCRead, state: dict, block: _ASCBlock, origin: int) -> FrameBatch
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|[ASCRead](chronaxis.sources.asc.md#api-ASCRead)|是|无|位置或关键字。用来解释没有通过整批核对的行的原读取器。|
|`state`|dict|是|无|位置或关键字。跨块的扫描状态，本方法处理完一块后更新其中的上一条计时行时间与已读行数。|
|`block`|[_ASCBlock](chronaxis.results.direct_asc.md#api-_ASCBlock)|是|无|位置或关键字。scan_asc_block对这一块的整批处理结果。|
|`origin`|int|是|无|位置或关键字。origin为这一块在文件里的起点（字节位置），记进FrameBatch供报错时算行号。|

#### 返回说明

FrameBatch。

#### 异常说明

同batches()。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/direct_asc.py:820`](../../../src/chronaxis/results/direct_asc.py#L820)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_finish-decode"></a>
### `ASCFileScanner._finish.decode`

取出一行的文字。

```python
ASCFileScanner._finish.decode(index)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。行在这一块里的行号，从0开始。|

#### 返回说明

(解码后的整行, 行首字节序标记的字节数)。

#### 异常说明

DirectExportUnsupported为编码错误。

源码：[`src/chronaxis/results/direct_asc.py:837`](../../../src/chronaxis/results/direct_asc.py#L837)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCFileScanner-_finish-resolve_with_fast"></a>
### `ASCFileScanner._finish.resolve_with_fast`

日期参照尚未确定而第一条计时行已整批通过时，仍让原读取器看一遍这一行来确定参照。

```python
ASCFileScanner._finish.resolve_with_fast()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为原读取器报错或看过之后仍没有确定参照。

源码：[`src/chronaxis/results/direct_asc.py:848`](../../../src/chronaxis/results/direct_asc.py#L848)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner"></a>
## `ASCRecordScanner`

按记录读一个ASC文件，交出一批一批的帧（FIX-EXPORT-03）。

用于整批处理不认的写法（base dec、相对时间、其他解析版本或编码；构造ASCFileScanner时抛ASCLayoutUnsupported）。
对外的属性与方法同ASCFileScanner：empty、key_base、out_base、anchor_ns、anchor_has_fraction、first_key、first_line、frames、
analysis_ns()、rebuild_delta()、batches()、frame_line()；不支持按时间范围读与tail_key()，调用方不能给它传范围。
构造时用原读取器读到第一帧，按它确定的日期参照取得三个时间常数（含义同ASCFileScanner）；batches()用原读取器从头逐条读，
每RECORD_BATCH条拼成一批（只带帧字段与行号，写出时一律由字段生成行），并逐条核对时间常数与日期参照不变。

```python
ASCRecordScanner(spec: ASCSpec, budget: 'ResourceBudget', *, check_cancel: 'Callable[[], None] | None'=None) -> None
```


源码：[`src/chronaxis/results/direct_asc.py:927`](../../../src/chronaxis/results/direct_asc.py#L927)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner-__init__"></a>
### `ASCRecordScanner.__init__`

核对声明并读到第一帧。

```python
ASCRecordScanner.__init__(spec: ASCSpec, budget: 'ResourceBudget', *, check_cancel: 'Callable[[], None] | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)|是|无|位置或关键字。spec为ASCSpec|
|`budget`|ResourceBudget|是|无|位置或关键字。budget为共享资源用量记录|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。check_cancel为可选的无参取消回调（原读取器每行调用一次）。|

#### 返回说明

None。

#### 异常说明

TypeError为spec类型不对；DirectExportUnsupported为第一帧读不出（含原读取器报错，交逐帧路径按它的方式报出），或第一帧的时间换算与读取器的参照不一致；OSError为打不开文件。

返回类型：None。

源码：[`src/chronaxis/results/direct_asc.py:937`](../../../src/chronaxis/results/direct_asc.py#L937)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner-analysis_ns"></a>
### `ASCRecordScanner.analysis_ns`

把文件内时间换成分析时间。

```python
ASCRecordScanner.analysis_ns(stamp_ns: np.ndarray) -> np.ndarray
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

源码：[`src/chronaxis/results/direct_asc.py:969`](../../../src/chronaxis/results/direct_asc.py#L969)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner-rebuild_delta"></a>
### `ASCRecordScanner.rebuild_delta`

给出本文件里“导出时钟减分析时间”的固定差。

```python
ASCRecordScanner.rebuild_delta(legacy: bool) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`legacy`|bool|是|无|位置或关键字。legacy不使用。|

#### 返回说明

int纳秒。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:973`](../../../src/chronaxis/results/direct_asc.py#L973)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner-batches"></a>
### `ASCRecordScanner.batches`

从头逐条读文件，逐批交出FrameBatch。

```python
ASCRecordScanner.batches()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器。

#### 异常说明

原读取器的异常（数据错误、时间回退，文字同原读取器）；DirectExportUnsupported为某条记录的时间换算或日期参照与本文件的常数不同；预算错误。

源码：[`src/chronaxis/results/direct_asc.py:977`](../../../src/chronaxis/results/direct_asc.py#L977)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ASCRecordScanner-frame_line"></a>
### `ASCRecordScanner.frame_line`

给出一批里某一帧的物理行号。

```python
ASCRecordScanner.frame_line(batch: FrameBatch, index: int, ordinal: int) -> int
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。batch为本扫描器交出的FrameBatch（带line）|
|`index`|int|是|无|位置或关键字。index为这一帧在批里的位置|
|`ordinal`|int|是|无|位置或关键字。ordinal不使用。|

#### 返回说明

int（从1开始）。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/direct_asc.py:985`](../../../src/chronaxis/results/direct_asc.py#L985)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-rewrite_asc_lines"></a>
## `rewrite_asc_lines`

把选中的行复制出来，只把行首的时间改成新的值（给了channel时另改通道号）。

```python
rewrite_asc_lines(buffer, start, length, field, line_ns, channel=None)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|numpy.ndarray|是|无|位置或关键字。来源块的字节，uint8数组，不修改。|
|`start`|numpy.ndarray|是|无|位置或关键字。选中各行在buffer里的起点，int64数组。|
|`length`|numpy.ndarray|是|无|位置或关键字。选中各行的字节数（含行尾换行），int64数组。|
|`field`|numpy.ndarray|是|无|位置或关键字。各行行首到原时间文字末尾的字节数，int64数组；新时间写在这一段里。|
|`line_ns`|numpy.ndarray|是|无|位置或关键字。各行要写的时间，非负int64纳秒数组。|
|`channel`|numpy.ndarray &#124; None|否|None|位置或关键字。None，或各行要写的通道号（int64数组，从1起；CHANNEL-MERGE-01给文件改通道号时传入）；给了时只改行里通道那个数字，位数变多时在前面加宽。|

### 返回说明

(新的uint8数组, 各行在其中的起点, 各行字节数)，行与行首尾相接。

### 异常说明

DirectExportUnsupported为给了channel、却在某行时间后面找不到通道数字。新时间右对齐写在原时间字段里（行首的空格也算字段）；写不下时在行首加宽。行尾不是CR+LF的行补上CR，使输出行尾统一。给了channel时再改通道数字（见_rewrite_asc_channels）。行的其余字节原样保留。

源码：[`src/chronaxis/results/direct_asc.py:991`](../../../src/chronaxis/results/direct_asc.py#L991)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_skip_blank"></a>
## `_skip_blank`

把各行的位置移过空格与制表符。

```python
_skip_blank(rows: 'np.ndarray', at: 'np.ndarray', end: 'np.ndarray') -> 'np.ndarray'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。各行首尾相接的uint8数组。|
|`at`|np.ndarray|是|无|位置或关键字。各行当前位置（int64）。|
|`end`|np.ndarray|是|无|位置或关键字。各行末尾的位置（不含，int64）。|

### 返回说明

新的位置数组（不越过行尾）。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_asc.py:1027`](../../../src/chronaxis/results/direct_asc.py#L1027)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_rewrite_asc_channels"></a>
## `_rewrite_asc_channels`

把各行里的通道数字改成新值，其余字节不动（CHANNEL-MERGE-01）。

```python
_rewrite_asc_channels(rows: 'np.ndarray', position: 'np.ndarray', length: 'np.ndarray', after: 'np.ndarray', channel: 'np.ndarray') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。各行首尾相接的uint8数组（可原位修改）。|
|`position`|np.ndarray|是|无|位置或关键字。各行在rows里的起点（int64）。|
|`length`|np.ndarray|是|无|位置或关键字。各行的字节数（int64）。|
|`after`|np.ndarray|是|无|位置或关键字。各行时间文字末尾的位置（int64）。|
|`channel`|np.ndarray|是|无|位置或关键字。各行要写的通道号（int64，从1起）。|

### 返回说明

(uint8数组, 各行起点, 各行字节数)；新号位数多时在通道前插入空格，数组变长。

### 异常说明

DirectExportUnsupported为某行时间后面找不到通道数字。通道的位置: 经典帧、远程帧、错误帧的行是“时间 通道 …”；CAN FD帧的行是“时间 CANFD 通道 …”。写法: 新号右对齐写在原通道数字的位置，位数少时前面补空格，位数多时先在前面插入空格加宽（与改时间的做法相同）。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:1046`](../../../src/chronaxis/results/direct_asc.py#L1046)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_SpecialRecord"></a>
## `_SpecialRecord`

把一帧原帧包成原有行写法需要的样子。frame为LegacyRawFrame；remote_dlc_known恒为True（特殊帧不是缺DLC的远程帧）。

```python
_SpecialRecord(frame)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('frame', 'remote_dlc_known')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_asc.py:1097`](../../../src/chronaxis/results/direct_asc.py#L1097)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_SpecialRecord-__init__"></a>
### `_SpecialRecord.__init__`

保存原帧。

```python
_SpecialRecord.__init__(frame)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。要按原有行写法写出的一帧原帧（错误帧或CAN FD帧）。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_asc.py:1102`](../../../src/chronaxis/results/direct_asc.py#L1102)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_time"></a>
## `_table_time`

把各行的时间写进表的第0—21列（第21列是空格）。

```python
_table_time(table: np.ndarray, keep: np.ndarray, seconds: np.ndarray, nanos: np.ndarray) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|np.ndarray|是|无|位置或关键字。table为字符表|
|`keep`|np.ndarray|是|无|位置或关键字。keep为要保留的格子|
|`seconds`|np.ndarray|是|无|位置或关键字。seconds为时间的整数秒部分（int64，非负）|
|`nanos`|np.ndarray|是|无|位置或关键字。nanos为纳秒部分（int64，非负）。|

### 返回说明

None。

### 异常说明

无。十进制数字三位一组查表写入，比逐位做除法快；每组先取商和余数，再查出三个字符。

返回类型：None。

源码：[`src/chronaxis/results/direct_asc.py:1107`](../../../src/chronaxis/results/direct_asc.py#L1107)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_channel"></a>
## `_table_channel`

把各行的通道（最多5位）写进表的第at列起的5列，后面一列是空格。

```python
_table_channel(table: np.ndarray, keep: np.ndarray, at: int, channel: np.ndarray) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|np.ndarray|是|无|位置或关键字。table为字符表|
|`keep`|np.ndarray|是|无|位置或关键字。keep为要保留的格子|
|`at`|int|是|无|位置或关键字。at为起始列|
|`channel`|np.ndarray|是|无|位置或关键字。channel为通道（uint32，1至65536）。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_asc.py:1129`](../../../src/chronaxis/results/direct_asc.py#L1129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_identifier"></a>
## `_table_identifier`

把各行的ID（最多8位小写十六进制）写进表的第at列起的8列，再后一列写扩展帧的x，然后一列是空格。

```python
_table_identifier(table: np.ndarray, keep: np.ndarray, at: int, value: np.ndarray) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|np.ndarray|是|无|位置或关键字。table为字符表|
|`keep`|np.ndarray|是|无|位置或关键字。keep为要保留的格子|
|`at`|int|是|无|位置或关键字。at为起始列|
|`value`|np.ndarray|是|无|位置或关键字。value为identifier列（最高位为扩展标志，uint32）。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_asc.py:1139`](../../../src/chronaxis/results/direct_asc.py#L1139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_payload"></a>
## `_table_payload`

把各行的数据字节写进表的第at列起：每个字节三列（空格与两位小写十六进制），只保留前size个字节；最后两列写回车换行。

```python
_table_payload(table: np.ndarray, keep: np.ndarray, at: int, data: np.ndarray, size: np.ndarray) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`table`|np.ndarray|是|无|位置或关键字。table为字符表，宽度为at加3倍data宽度再加2|
|`keep`|np.ndarray|是|无|位置或关键字。keep为要保留的格子|
|`at`|int|是|无|位置或关键字。table为字符表，宽度为at加3倍data宽度再加2；at为起始列|
|`data`|np.ndarray|是|无|位置或关键字。table为字符表，宽度为at加3倍data宽度再加2；data为数据字节矩阵|
|`size`|np.ndarray|是|无|位置或关键字。size为各行字节数。|

### 返回说明

None。

### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_asc.py:1153`](../../../src/chronaxis/results/direct_asc.py#L1153)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_classic_text"></a>
## `_classic_text`

把一批经典数据帧写成文本行。

```python
_classic_text(columns: FrameColumns, seconds: np.ndarray, nanos: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列（已核对范围）|
|`seconds`|np.ndarray|是|无|位置或关键字。seconds为各行时间的整数秒部分|
|`nanos`|np.ndarray|是|无|位置或关键字。nanos为纳秒部分。|

### 返回说明

(uint8数组，各行首尾相接；各行字节数int64数组)。

### 异常说明

无。先按最宽的排法放进固定70列的表，再把用不到的格子去掉。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:1166`](../../../src/chronaxis/results/direct_asc.py#L1166)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_fd_text"></a>
## `_fd_text`

把一批CAN FD数据帧写成文本行（MF4-01/E1）。

```python
_fd_text(columns: FrameColumns, seconds: np.ndarray, nanos: np.ndarray) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为这些帧的字段列（写法规整、已核对范围）|
|`seconds`|np.ndarray|是|无|位置或关键字。seconds为各行时间的整数秒部分|
|`nanos`|np.ndarray|是|无|位置或关键字。nanos为纳秒部分。|

### 返回说明

(uint8数组，各行首尾相接；各行字节数int64数组)。

### 异常说明

无。做法与_classic_text相同，表的宽度按最长的一帧。行的写法（BUG-ASC-005）: CANoe按固定列宽读CANFD行，所以这里几个字段要右对齐、前面补空格——时间11列、通道3列、ID（连同扩展帧的x）8列、字节数2列；方向后面3个空格，ID后面是两个空格加名称一栏32个空格；数据字节后面是8个附加字段（见_FD_TAIL），其中Flags为0x1000（CAN FD帧）加0x2000（BRS）、0x4000（ESI），其余的量程序不知道，按规范写0。写出的行与frame_exports._asc_line逐字节相同。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_asc.py:1185`](../../../src/chronaxis/results/direct_asc.py#L1185)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-build_asc_lines"></a>
## `build_asc_lines`

把一批帧整批写成ASC文本行，写法与原有导出逐字节相同。

```python
build_asc_lines(columns, kind, line_ns)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。这批帧的字段列。|
|`kind`|numpy.ndarray|是|无|位置或关键字。各帧的帧型，uint8数组，取KIND_*常量。|
|`line_ns`|numpy.ndarray|是|无|位置或关键字。各行的时间，非负int64纳秒数组，从日期行算起。|

### 返回说明

(uint8数组，各行首尾相接、行尾CR+LF；各行字节数的int64数组；写成文本时丢了字段的帧数)。

### 异常说明

DirectExportUnsupported为出现原有导出会拒绝的帧（标准帧ID超出11位、DLC或通道超出范围、没有原帧可用的特殊帧等），由原有路径处理或报出原错误。行格式: “时间 通道 ID[x] Rx|Tx d DLC 数据…”，十六进制小写、字段间一个空格；远程帧为“时间 通道 ID[x] Rx|Tx r [DLC]”；CAN FD帧按CANoe的列宽写，并带8个附加字段（BUG-ASC-005，见_fd_text）：“时间 CANFD 通道 Rx|Tx ID BRS ESI DLC 字节数 数据… 0 0 Flags 0 0 0 0 0”，其中时间右对齐11列、通道3列、ID连同扩展帧的x共8列、字节数2列，方向后面3个空格，ID后面两个空格加名称一栏32个空格。做法: 经典数据帧、写法规整的CAN FD帧各自整批生成（_classic_text、_fd_text）；远程帧、错误帧与写法不规整的CAN FD帧很少，逐行生成（后两种用原有导出的行写法），最后按帧的先后编成一串。

源码：[`src/chronaxis/results/direct_asc.py:1238`](../../../src/chronaxis/results/direct_asc.py#L1238)（行号对应 Chronaxis 0.7.0 源码）。
