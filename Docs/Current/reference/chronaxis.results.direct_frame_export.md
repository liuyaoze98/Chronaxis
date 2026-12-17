# `chronaxis.results.direct_frame_export`

直接导出的流程：一个来源的多个文件按时间归并，一趟读取写出一份或多份原始报文导出（FIX-EXPORT-01）。

输入: 来源的文件声明（ASCSpec、BLFSpec或原始报文CSV的CANCSVSpec，按配置里的先后）、文件合并方式、写出规格FrameExportSpec、一组导出范围。
输出: 每个范围一个新目录，里面是帧文件与完成清单manifest.json；清单字段与原有导出相同。帧文件名由用户给（FRAME-CONVERT-01）：
    范围自带的名字（调用方已填好窗口名、片段号或段名）优先，否则用spec.name；不带扩展名，按导出格式加上。
    分开写出（spec.split为True，EXPORT-SPLIT-01）时目录里是每个有帧的源文件各一个输出文件（名字里的{source}换成源文件名）
    与清单：一份导出里的各文件共用同一个写出依据（日期行、BLF文件头开始时刻），所以时间接续；各文件内保持归并先后，
    文件之间的交叠照原样保留。清单另记split与source_files（各输出文件对应的源文件名与帧数）。
    写成CSV（FIX-CSV-01）只有这条路径：各帧一律由帧字段整批写成原始报文CSV行，时间戳为写出时刻的时分秒。
流程: 每个文件一个扫描器，按块交出一批一批的帧。file_merge为time_order时按（时间、文件先后、文件内先后）归并：
    文件到了该它出帧的时候才开始读，内存只与同时交叠的文件数有关；为concatenate时按文件先后逐个处理，只核对交界处时间不回退。
    归并出的每一组帧，按各个范围筛出属于它的那一段，算出写出时间；来源与目标同格式时只改时间
    （ASC改行首的时间文字、其余字节原样，BLF改对象里的时间、对象原样），不同格式时由帧字段整批生成；
    原始报文CSV来源（FIX-CSV-01）一律由帧字段生成，多个文件只按文件先后接续。整批处理不认写法的ASC文件按记录读
    （FIX-EXPORT-03，见direct_asc的“按记录读”），这些帧也由帧字段生成；是否只改时间按每一批有没有原行的字节决定。
    一趟读取同时服务所有范围（整会话一个，或每个窗口片段一个）；窗口范围在时间走过它的终点后立即收尾，不同时开着大量文件。
    全部范围两侧都有界时（按窗口导出，或显式分析范围的整会话导出），ASC文件只读这些范围附近的字节（FIX-EXPORT-02，
    见direct_asc的“按时间范围读”）：文件的首帧、末帧时间另由文件开头与末尾取得，清单的范围与多文件交界的核对不受影响；
    被跳过的字节不检查。RANGE_SEEK_ENABLED为False时一律从头读到尾，供同一输入对照。
    调用方允许的进程数大于1、ASC文件合计不小于PROCESS_MIN_BYTES时，另起一个进程池给ASC文件做整批切分（FIX-EXPORT-02，
    见direct_asc的“多进程切分”），此时ASC每块改用256 KiB；进程数不超过调用方给的数，也不超过DIRECT_WORKERS。
    结果与不起进程时逐字节相同。进程池由本对象拥有，close()时结束。
写出时间的规则（记录时钟、capture_date、经过秒数、日期行、时区与output_offset）与原有导出的_OutputClock相同，报错文字也相同。
报文重采样（FIX-EXPORT-02）：给了重采样声明时读两趟。第一趟只收集被重建规则点名的帧（results.direct_rebuild；未知报文取最近邻时
    连同未知报文，FIX-EXPORT-03），读完后对每个范围用现有的重建计算算出生成帧；第二趟照上面的流程写出，范围内收集过的原帧丢掉，
    生成帧按时间插在其间（同一时刻原帧在前），
    沿用所依据原帧所在文件的记录时钟与日期参照。清单照常记generated、passthrough、skipped_grid_points与reconstruction。
不在范围内的内容（扫描器认不出的写法、内存预算不够）抛DirectExportUnsupported，由调用方改走原有的逐帧路径；
重采样时被点名报文的数据有问题（帧长不符、规则与帧型的歧义、范围内的帧DBC不认识等）与重建计算的错误，直接报出与逐帧路径
相同类型、相同文字的错误，不再退回重读（FIX-EXPORT-03，各项的报错时机见results.direct_rebuild）。
抛出任何异常前都先删掉本次已经写出的目录与文件，不留半成品。
本模块只读输入文件，只写调用方给的新目录；不解码信号，不使用python-can读写普通报文。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCFileScanner](chronaxis.results.direct_asc.md#api-ASCFileScanner)、[ASCLayoutUnsupported](chronaxis.results.direct_asc.md#api-ASCLayoutUnsupported)、[ASCRecordScanner](chronaxis.results.direct_asc.md#api-ASCRecordScanner)、[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFContainerWriter](chronaxis.results.direct_blf.md#api-BLFContainerWriter)、[BLFFileScanner](chronaxis.results.direct_blf.md#api-BLFFileScanner)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[BudgetExceededError](chronaxis.results.errors.md#api-BudgetExceededError)、[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)、[CANTextError](chronaxis.sources.raw_can.md#api-CANTextError)、[CSVFileScanner](chronaxis.results.direct_csv.md#api-CSVFileScanner)、[ChannelState](chronaxis.results.channel_map.md#api-ChannelState)、[DirectExportUnsupported](chronaxis.results.direct_frames.md#api-DirectExportUnsupported)、[DirectRebuild](chronaxis.results.direct_rebuild.md#api-DirectRebuild)、[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling)、[ExportFiles](chronaxis.results.export_files.md#api-ExportFiles)、[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)、[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)、[Interval](chronaxis.core.models.md#api-Interval)、[MatchedFrames](chronaxis.results.direct_rebuild.md#api-MatchedFrames)、[RuleMatcher](chronaxis.results.direct_rebuild.md#api-RuleMatcher)、[SourceReadError](chronaxis.sources.protocol.md#api-SourceReadError)

## 对象导航

|对象|用途|
|---|---|
|[`DirectRange`](#api-DirectRange)|一份导出的范围与去处。|
|[`DirectRange.__init__`](#api-DirectRange-__init__)|保存各项。|
|[`DirectRange.window`](#api-DirectRange-window)|建立一个窗口片段的范围。|
|[`DirectRange.whole_session`](#api-DirectRange-whole_session)|建立整会话的范围。|
|[`DirectResult`](#api-DirectResult)|一份导出的结果。label为调用方给的标记；files为写出的各文件的名称与字节数（交给导出索引登记）；|
|[`DirectResult.__init__`](#api-DirectResult-__init__)|保存各项。|
|[`_Clock`](#api-_Clock)|按范围内首帧确定写出依据，把导出时钟整批换成写出时刻；规则与原有导出的_OutputClock相同。|
|[`_Clock.__init__`](#api-_Clock-__init__)|保存规格与固定平移。|
|[`_Clock.start`](#api-_Clock-start)|由范围内第一帧所属文件的日期参照确定写出依据。|
|[`_Clock.values`](#api-_Clock-values)|把同一个文件的若干帧的导出时钟换成写出时刻。|
|[`_Clock.date_line`](#api-_Clock-date_line)|由范围内第一帧确定ASC日期行（BLF也记入清单）。|
|[`_Source`](#api-_Source)|归并中的一个文件：扫描器、读取进度与当前这一批帧。|
|[`_Source.__init__`](#api-_Source-__init__)|保存各项。|
|[`_Source.load`](#api-_Source-load)|读入下一批不为空的帧。|
|[`_Source.close`](#api-_Source-close)|结束读取并归还扫描器预约的内存。|
|[`_Target`](#api-_Target)|一份导出的写出状态：范围、写出时钟、输出文件与计数。|
|[`_Target.__init__`](#api-_Target-__init__)|建立尚未写出任何内容的状态。|
|[`_Part`](#api-_Part)|分开写出时，一份导出里某个源文件对应的输出文件（EXPORT-SPLIT-01）。|
|[`_Part.__init__`](#api-_Part-__init__)|建立尚未打开文件的状态。|
|[`_target_order`](#api-_target_order)|给出范围的处理次序：两侧不限的整会话范围在前，其余按起点先后，起点相同按调用方给出的先后。|
|[`DirectFrameExport`](#api-DirectFrameExport)|一次直接导出：拥有扫描器、线程池、各份导出的输出文件，以及归并用的内存预约。|
|[`DirectFrameExport.__init__`](#api-DirectFrameExport-__init__)|核对参数；不打开任何文件。|
|[`DirectFrameExport.closed`](#api-DirectFrameExport-closed)|返回是否已关闭。|
|[`DirectFrameExport._seek_ranges`](#api-DirectFrameExport-_seek_ranges)|算出ASC文件要读的时间范围。|
|[`DirectFrameExport._observed`](#api-DirectFrameExport-_observed)|把按范围读的ASC文件的首帧、末帧时间并进观测范围。|
|[`DirectFrameExport.run`](#api-DirectFrameExport-run)|读全部文件并写出所有范围（原样导出读一趟，重采样读两趟）。|
|[`DirectFrameExport._start_processes`](#api-DirectFrameExport-_start_processes)|需要时起一个给ASC文本做整批切分的进程池。|
|[`DirectFrameExport._open_sources`](#api-DirectFrameExport-_open_sources)|为一趟读取建立各文件的扫描器。|
|[`DirectFrameExport._close_sources`](#api-DirectFrameExport-_close_sources)|结束当前这一趟的读取。|
|[`DirectFrameExport._session_range`](#api-DirectFrameExport-_session_range)|按观测到的首末时间确定整会话导出实际覆盖的范围。|
|[`DirectFrameExport._collect`](#api-DirectFrameExport-_collect)|重采样的第一趟：读全部文件，收集被重建规则点名的帧，再为每个范围算出生成帧。|
|[`DirectFrameExport._keep`](#api-DirectFrameExport-_keep)|把一组帧里被点名的帧交给收集表，并按文件记下它们的文件内序号。|
|[`DirectFrameExport._ordinals_of`](#api-DirectFrameExport-_ordinals_of)|把一个文件分批存下的文件内序号接成一列。|
|[`DirectFrameExport._ordered`](#api-DirectFrameExport-_ordered)|按（时间、文件先后、文件内先后）归并各文件，逐组交出可以确定先后的帧。|
|[`DirectFrameExport._sequential`](#api-DirectFrameExport-_sequential)|按文件先后逐个交出各批帧，核对后一个文件不早于前一个文件的结尾。|
|[`DirectFrameExport._retired`](#api-DirectFrameExport-_retired)|一个源文件读完后，给各份导出里它对应的输出文件收尾，使同时开着的输出文件只与同时交叠的源文件数有关。|
|[`DirectFrameExport._deliver`](#api-DirectFrameExport-_deliver)|把一组帧交给时间上够得着的各个范围，并给已经走过终点的范围收尾。|
|[`DirectFrameExport._write`](#api-DirectFrameExport-_write)|把一组帧里属于某个范围的那一段写进它的文件；重采样时同时丢掉被点名的原帧、插入已经确定先后的生成帧。|
|[`DirectFrameExport._write_split`](#api-DirectFrameExport-_write_split)|分开写出时，把一组里选中的各段帧写进各自源文件的输出文件（EXPORT-SPLIT-01）。|
|[`DirectFrameExport._part`](#api-DirectFrameExport-_part)|取得一份导出里某个源文件的输出文件；第一次用到时创建文件并写文件头。|
|[`DirectFrameExport._put`](#api-DirectFrameExport-_put)|把一段已生成的行或对象写进一个输出文件。|
|[`DirectFrameExport._append_part`](#api-DirectFrameExport-_append_part)|往一个输出文件追加字节。|
|[`DirectFrameExport._close_part`](#api-DirectFrameExport-_close_part)|给一个输出文件收尾：写文件尾、关闭文件并登记到这份导出。|
|[`DirectFrameExport._build_csv`](#api-DirectFrameExport-_build_csv)|把一批帧由字段写成CSV行；帧多且有线程池时切成几段同时做，结果按原先后接起来。|
|[`DirectFrameExport._build_lines`](#api-DirectFrameExport-_build_lines)|把一批帧由字段写成ASC文本行；帧多且有线程池时切成几段同时做，结果按原先后接起来。|
|[`DirectFrameExport._open`](#api-DirectFrameExport-_open)|为一份导出建立暂存目录并打开数据文件。|
|[`DirectFrameExport._append`](#api-DirectFrameExport-_append)|往一份导出的数据文件里追加字节。|
|[`DirectFrameExport._finish`](#api-DirectFrameExport-_finish)|给一份导出收尾：写文件尾、关闭文件、写完成清单并把暂存目录安置到位。|
|[`DirectFrameExport.close`](#api-DirectFrameExport-close)|关闭扫描器、线程池与未完成的输出文件，归还内存；不删除已完成的导出。|
|[`DirectFrameExport.abandon`](#api-DirectFrameExport-abandon)|失败或改走原有路径时调用：关闭全部资源，并删掉本次已经完成的导出目录。|
|[`export_frames_directly`](#api-export_frames_directly)|直接导出一个来源的原始报文：一趟读取写出全部范围；给了重采样声明时读两趟，写出重采样后的报文。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from decimal import Decimal
from operator import attrgetter
from ..core.models import Interval
from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.file_boundaries import boundary_message
from ..sources.protocol import SourceReadError
from ..sources.raw_can import CANTextError
from ..sources.raw_csv import CANCSVSpec
from ..sources.raw_csv_batch import CSV_BLOCK_BYTES
from ..timebase.conversion import checked_add_ns
from .budget import _release_owned_ram, _reserve_owned_ram, _close_file_handle
from .direct_asc import ASC_BLOCK_BYTES, ASC_PROCESS_BLOCK_BYTES, ASCFileScanner, ASCLayoutUnsupported, ASCRecordScanner, build_asc_lines, rewrite_asc_lines
from .direct_blf import BLF_CHUNK_BYTES, BLFContainerWriter, BLFFileScanner, build_blf_objects, rewrite_blf_objects
from .direct_csv import CSV_HEAD, CSVFileScanner, build_csv_lines
from .channel_map import row_channels
from .direct_frames import DirectExportUnsupported, FrameBatch, FrameColumns, gather_rows
from .direct_rebuild import DirectRebuild, DirectResampling, MatchedFrames, RuleMatcher
from .errors import BudgetExceededError
from .export_files import ExportFiles
from .frame_exports import FrameExportSpec, _asc_head, split_output_names
from .frame_names import fill_name, name_template
from .owned_directory import directory_identity, remove_owned_directory
```

</details>

<a id="api-DirectRange"></a>
## `DirectRange`

一份导出的范围与去处。

lower_ns、upper_ns为分析时间范围（含起点、不含终点），None表示那一侧不限；destination为这份导出的新目录；
label为调用方自己的标记，原样带回结果。session为True表示整会话导出：清单里的范围在读完后按观测到的首末时间确定，
此时domain_start_ns、domain_end_ns、domain_explicit为配置的分析范围及它是否由用户显式给出。
name为这份导出的文件名（不带扩展名，窗口名、片段号、段名已填好，分开写出时可含{source}），None表示用spec.name（FRAME-CONVERT-01）。

```python
DirectRange(lower_ns, upper_ns, destination, label, session, domain_start_ns, domain_end_ns, domain_explicit, name: 'str | None'=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('lower_ns', 'upper_ns', 'destination', 'label', 'session', 'domain_start_ns', 'domain_end_ns', 'domain_explicit', 'name')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:76`](../../../src/chronaxis/results/direct_frame_export.py#L76)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectRange-__init__"></a>
### `DirectRange.__init__`

保存各项。

```python
DirectRange.__init__(lower_ns, upper_ns, destination, label, session, domain_start_ns, domain_end_ns, domain_explicit, name: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`lower_ns`|int &#124; None|是|无|位置或关键字。范围起点的分析时间（含），纳秒；None表示这一侧不限。|
|`upper_ns`|int &#124; None|是|无|位置或关键字。范围终点的分析时间（不含），纳秒；None表示这一侧不限。|
|`destination`|str &#124; Path|是|无|位置或关键字。这份导出的新目录，须尚不存在。|
|`label`|object|是|无|位置或关键字。调用方自己的标记，原样带回结果，不参与导出。|
|`session`|bool|是|无|位置或关键字。True表示整会话导出：清单里的范围在读完后按观测到的首末时间确定。|
|`domain_start_ns`|int|是|无|位置或关键字。整会话导出为配置的分析范围起点，窗口片段为片段起点，纳秒；来源没有任何帧时用它填清单里的范围。|
|`domain_end_ns`|int|是|无|位置或关键字。整会话导出为配置的分析范围终点，窗口片段为片段终点，纳秒。|
|`domain_explicit`|bool|是|无|位置或关键字。整会话导出时表示配置的分析范围是否由用户显式给出；窗口片段恒为True。|
|`name`|str &#124; None|否|None|位置或关键字。name (str &#124; None)为这份导出的文件名。|

#### 返回说明

None。

#### 异常说明

无；请用window()或whole_session()建立。

源码：[`src/chronaxis/results/direct_frame_export.py:88`](../../../src/chronaxis/results/direct_frame_export.py#L88)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectRange-window"></a>
### `DirectRange.window`

建立一个窗口片段的范围。

```python
DirectRange.window(interval, destination, label=None, name: 'str | None'=None)
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`interval`|[Interval](chronaxis.core.models.md#api-Interval)|是|无|位置或关键字。窗口片段的分析时间范围，含起点、不含终点。|
|`destination`|str &#124; Path|是|无|位置或关键字。这个片段的导出目录，须尚不存在。|
|`label`|object|否|None|位置或关键字。调用方自己的标记，原样带回这个片段的结果；默认None。|
|`name`|str &#124; None|否|None|位置或关键字。name (str &#124; None)为这份导出的文件名（见类说明）。|

#### 返回说明

DirectRange。

#### 异常说明

TypeError为interval不是Interval。

源码：[`src/chronaxis/results/direct_frame_export.py:96`](../../../src/chronaxis/results/direct_frame_export.py#L96)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectRange-whole_session"></a>
### `DirectRange.whole_session`

建立整会话的范围。

```python
DirectRange.whole_session(domain, explicit, destination, label=None, name: 'str | None'=None)
```

装饰器：`classmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`domain`|[Interval](chronaxis.core.models.md#api-Interval)|是|无|位置或关键字。配置的分析范围；未显式给出时只在来源没有任何帧时用它的起点填清单。|
|`explicit`|bool|是|无|位置或关键字。domain是否由用户显式给出；False时导出全部帧。|
|`destination`|str &#124; Path|是|无|位置或关键字。整会话导出的目录，须尚不存在。|
|`label`|object|否|None|位置或关键字。调用方自己的标记，原样带回整会话导出的结果；默认None。|
|`name`|str &#124; None|否|None|位置或关键字。name (str &#124; None)为这份导出的文件名（见类说明）。|

#### 返回说明

DirectRange。

#### 异常说明

TypeError为参数类型不对。

源码：[`src/chronaxis/results/direct_frame_export.py:105`](../../../src/chronaxis/results/direct_frame_export.py#L105)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectResult"></a>
## `DirectResult`

一份导出的结果。label为调用方给的标记；files为写出的各文件的名称与字节数（交给导出索引登记）；
actual为这份导出实际覆盖的分析范围（整会话且没有可导出的范围时为None）；frames为写出的帧数；
spans为各帧文件写出的首末时刻（CAN-TOOLS-01，转换记录用）：((文件名, 首帧写出时刻纳秒, 末帧写出时刻纳秒), ...)，
只含写了帧的文件；写出时刻就是文件里写的时间（有日期时为当地日期时间，没有日期时为经过时间）。

```python
DirectResult(label, files, actual, frames, spans=())
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('label', 'files', 'actual', 'frames', 'spans')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:115`](../../../src/chronaxis/results/direct_frame_export.py#L115)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectResult-__init__"></a>
### `DirectResult.__init__`

保存各项。

```python
DirectResult.__init__(label, files, actual, frames, spans=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`label`|object|是|无|位置或关键字。调用方在DirectRange里给的标记。|
|`files`|list[dict]|是|无|位置或关键字。写出的各文件的名称与字节数，交给导出索引登记。|
|`actual`|[Interval](chronaxis.core.models.md#api-Interval) &#124; None|是|无|位置或关键字。这份导出实际覆盖的分析范围；整会话导出且没有可导出的范围时为None。|
|`frames`|int|是|无|位置或关键字。写出的帧数。|
|`spans`|tuple[tuple[str, int, int], ...]|否|()|位置或关键字。各帧文件写出的首末时刻：((文件名, 首帧写出时刻纳秒, 末帧写出时刻纳秒), ...)，只含写了帧的文件；供转换记录写成日期时间，导出清单不记。省略时为空元组。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frame_export.py:123`](../../../src/chronaxis/results/direct_frame_export.py#L123)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Clock"></a>
## `_Clock`

按范围内首帧确定写出依据，把导出时钟整批换成写出时刻；规则与原有导出的_OutputClock相同。

三种依据：recorded写回记录时钟（来源带日期，或显式epoch）；capture_date以采集日期零点加经过秒数；elapsed只写经过秒数（仅ASC）。

```python
_Clock(spec)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('spec', 'mode', 'first_anchor', 'date_line_ns', '_offset', '_zone', '_origin')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:128`](../../../src/chronaxis/results/direct_frame_export.py#L128)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Clock-__init__"></a>
### `_Clock.__init__`

保存规格与固定平移。

```python
_Clock.__init__(spec)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|位置或关键字。写出规格：格式、output_offset、写出时间依据、采集日期与时区。|

#### 返回说明

None。

#### 异常说明

日期越界。

源码：[`src/chronaxis/results/direct_frame_export.py:136`](../../../src/chronaxis/results/direct_frame_export.py#L136)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Clock-start"></a>
### `_Clock.start`

由范围内第一帧所属文件的日期参照确定写出依据。

```python
_Clock.start(anchor)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`anchor`|int &#124; None|是|无|位置或关键字。范围内第一帧所属文件的日期参照，纳秒；该文件没有日期时为None。|

#### 返回说明

None。

#### 异常说明

ValueError为带日期来源又填capture_date，或没有日期却要写BLF。

源码：[`src/chronaxis/results/direct_frame_export.py:142`](../../../src/chronaxis/results/direct_frame_export.py#L142)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Clock-values"></a>
### `_Clock.values`

把同一个文件的若干帧的导出时钟换成写出时刻。

```python
_Clock.values(out_ns, anchor)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`out_ns`|numpy.ndarray|是|无|位置或关键字。同一个文件的若干帧的导出时钟，int64纳秒数组，按先后排列，不为空。|
|`anchor`|int &#124; None|是|无|位置或关键字。这些帧所属文件的日期参照，纳秒；该文件没有日期时为None。|

#### 返回说明

int64数组，不带时区的当地时间纳秒或经过纳秒。

#### 异常说明

ValueError为非epoch模式下带日期与不带日期的文件混合；时间越界错误与原有导出相同。

源码：[`src/chronaxis/results/direct_frame_export.py:156`](../../../src/chronaxis/results/direct_frame_export.py#L156)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Clock-date_line"></a>
### `_Clock.date_line`

由范围内第一帧确定ASC日期行（BLF也记入清单）。

```python
_Clock.date_line(anchor, value)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`anchor`|int &#124; None|是|无|位置或关键字。第一帧所属文件的日期参照，纳秒；没有日期时为None。|
|`value`|int|是|无|位置或关键字。第一帧的写出时刻，纳秒。|

#### 返回说明

None。

#### 异常说明

时间越界。

源码：[`src/chronaxis/results/direct_frame_export.py:175`](../../../src/chronaxis/results/direct_frame_export.py#L175)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Source"></a>
## `_Source`

归并中的一个文件：扫描器、读取进度与当前这一批帧。

index为文件在配置里的先后；rows为True表示来源与目标同格式（只改时间），否则跨格式（由帧字段生成）。
lower为本文件所有帧的时间下界。batch为当前批，keys为其中各帧归并用的时间，used为已经交出去的帧数；
taken为当前批之前已经读过的帧数（当前批第k帧是本文件的第taken+k帧），文件读完后就是它读到的总帧数。
ranges不为None时只请扫描器读这些时间范围附近的帧（仅ASC）。
frame_filter不为None时每批读入后先按ID与通道去掉不要的帧（CAN-TOOLS-01），seen为顺带记下ID与通道的FilterSeen或None。
筛掉的帧不进归并、不计taken：重采样两趟按同一条件筛选，“文件内第几帧”在两趟里一致。
channel_state不为None时（CHANNEL-MERGE-01）每批读入后、筛选之前，先由它记下本批的通道并按本文件的改号换成新通道；
之后筛选、归并与写出都只看新通道号。

```python
_Source(index, spec, scanner, rows, ranges=None, frame_filter: 'FrameFilter | None'=None, seen: 'FilterSeen | None'=None, channel_state: 'ChannelState | None'=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('index', 'spec', 'scanner', 'rows', 'lower', 'generator', 'batch', 'keys', 'used', 'taken', 'ranges', 'frame_filter', 'seen', 'raw_first', 'raw_last', 'channel_state')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:187`](../../../src/chronaxis/results/direct_frame_export.py#L187)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Source-__init__"></a>
### `_Source.__init__`

保存各项。

```python
_Source.__init__(index, spec, scanner, rows, ranges=None, frame_filter: 'FrameFilter | None'=None, seen: 'FilterSeen | None'=None, channel_state: 'ChannelState | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。这个文件在配置里的先后，从0开始；时间相同时靠前的文件先写。|
|`spec`|[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec) &#124; [CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)|是|无|位置或关键字。这个文件的读取声明。|
|`scanner`|[ASCFileScanner](chronaxis.results.direct_asc.md#api-ASCFileScanner) &#124; [BLFFileScanner](chronaxis.results.direct_blf.md#api-BLFFileScanner) &#124; [CSVFileScanner](chronaxis.results.direct_csv.md#api-CSVFileScanner)|是|无|位置或关键字。这个文件的扫描器，由本对象负责关闭。|
|`rows`|bool|是|无|位置或关键字。True表示来源与目标同格式，只改时间；False表示跨格式，由帧字段生成。|
|`ranges`|list[tuple[int, int]] &#124; None|否|None|位置或关键字。只请扫描器读这些分析时间范围附近的帧，每项为(起点, 终点)；None表示从头读到尾。只对ASC文件给出。|
|`frame_filter`|FrameFilter &#124; None|否|None|位置或关键字。frame_filter为FrameFilter或None|
|`seen`|[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen) &#124; None|否|None|位置或关键字。seen为FilterSeen或None|
|`channel_state`|[ChannelState](chronaxis.results.channel_map.md#api-ChannelState) &#124; None|否|None|位置或关键字。channel_state为本文件的ChannelState或None。|

#### 返回说明

None。

#### 异常说明

无。raw_first、raw_last为筛选前读到的帧的最早、最晚分析时间（开了筛选时才记，没有帧时为None）：观测范围按全部帧算，与逐帧导出相同，筛选只决定写出哪些帧，不改变整会话导出的范围。

源码：[`src/chronaxis/results/direct_frame_export.py:203`](../../../src/chronaxis/results/direct_frame_export.py#L203)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Source-load"></a>
### `_Source.load`

读入下一批不为空的帧。

```python
_Source.load()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool，False表示文件已读完。

#### 异常说明

扫描器的异常；内存预算不够时改抛DirectExportUnsupported。

源码：[`src/chronaxis/results/direct_frame_export.py:218`](../../../src/chronaxis/results/direct_frame_export.py#L218)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Source-close"></a>
### `_Source.close`

结束读取并归还扫描器预约的内存。

```python
_Source.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

生成器收尾时的异常。

源码：[`src/chronaxis/results/direct_frame_export.py:250`](../../../src/chronaxis/results/direct_frame_export.py#L250)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Target"></a>
## `_Target`

一份导出的写出状态：范围、写出时钟、输出文件与计数。

重采样时generated为这份范围的重建结果（GeneratedFrames，其中used是已经写出的生成帧数），made为已写出的生成帧数，
seen为范围内读到的原帧数（被点名的也算）；不重采样时generated为None。count是已写出的总帧数（原样保留的加生成的）。
first_output、last_output为合成一个文件时首帧、末帧的写出时刻（没写帧时为None；first_output供转换记录，CAN-TOOLS-01）。

```python
_Target(spec, position, item)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('range', 'position', 'lower', 'upper', 'clock', 'owner', 'stream', 'writer', 'count', 'limited', 'first_output', 'last_output', 'start_ns', 'finished', 'identity', 'result', 'generated', 'made', 'seen', 'parts', 'file_name', 'names')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:258`](../../../src/chronaxis/results/direct_frame_export.py#L258)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Target-__init__"></a>
### `_Target.__init__`

建立尚未写出任何内容的状态。

```python
_Target.__init__(spec, position, item)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|位置或关键字。写出规格，用来建立这份导出自己的写出时钟。|
|`position`|int|是|无|位置或关键字。这份导出在调用方给出的范围列表里的位置，结果按它排回原来的次序。|
|`item`|[DirectRange](chronaxis.results.direct_frame_export.md#api-DirectRange)|是|无|位置或关键字。这份导出的范围与去处。|

#### 返回说明

None。

#### 异常说明

日期越界。

源码：[`src/chronaxis/results/direct_frame_export.py:270`](../../../src/chronaxis/results/direct_frame_export.py#L270)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Part"></a>
## `_Part`

分开写出时，一份导出里某个源文件对应的输出文件（EXPORT-SPLIT-01）。

name为输出文件名；stream为打开着的文件（收尾后为None）；writer为BLF容器写入器（ASC、CSV为None）；
count为已写出的帧数，CSV的行序号从它接着编；last_output为最后一帧的写出时刻（BLF文件头的结束时刻用它）；
first_output为第一帧的写出时刻（转换记录用，CAN-TOOLS-01）；
closed为True表示已收尾并登记，之后不能再写。不变量：只有写过至少一帧的源文件才有_Part，所以不会产生空文件。

```python
_Part(name: str) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('name', 'stream', 'writer', 'count', 'first_output', 'last_output', 'closed')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/results/direct_frame_export.py:286`](../../../src/chronaxis/results/direct_frame_export.py#L286)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_Part-__init__"></a>
### `_Part.__init__`

建立尚未打开文件的状态。

```python
_Part.__init__(name: str) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。name为输出文件名。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:297`](../../../src/chronaxis/results/direct_frame_export.py#L297)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-_target_order"></a>
## `_target_order`

给出范围的处理次序：两侧不限的整会话范围在前，其余按起点先后，起点相同按调用方给出的先后。

```python
_target_order(target)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。一份导出的写出状态；取它的范围起点与在调用方列表里的位置。|

### 返回说明

可比较的元组。

### 异常说明

无。

源码：[`src/chronaxis/results/direct_frame_export.py:305`](../../../src/chronaxis/results/direct_frame_export.py#L305)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport"></a>
## `DirectFrameExport`

一次直接导出：拥有扫描器、线程池、各份导出的输出文件，以及归并用的内存预约。

用法: 构造后调用一次run()；成功后close()。任何异常下调用abandon()，它关闭全部资源并删掉本次写出的目录。
通常经export_frames_directly()使用。

```python
DirectFrameExport(files, file_merge, spec, ranges, budget, *, source, device_label, check_cancel=None, workers=DIRECT_WORKERS, asc_block_bytes=ASC_BLOCK_BYTES, blf_chunk_bytes=BLF_CHUNK_BYTES, csv_block_bytes: int=CSV_BLOCK_BYTES, resampling: 'DirectResampling | None'=None, processes: int=1, asc_process_block_bytes: int=ASC_PROCESS_BLOCK_BYTES, integrity: bool=False, filter_seen: 'FilterSeen | None'=None, channels: 'Sequence[ChannelState | None] | None'=None)
```


源码：[`src/chronaxis/results/direct_frame_export.py:311`](../../../src/chronaxis/results/direct_frame_export.py#L311)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-__init__"></a>
### `DirectFrameExport.__init__`

核对参数；不打开任何文件。

```python
DirectFrameExport.__init__(files, file_merge, spec, ranges, budget, *, source, device_label, check_cancel=None, workers=DIRECT_WORKERS, asc_block_bytes=ASC_BLOCK_BYTES, blf_chunk_bytes=BLF_CHUNK_BYTES, csv_block_bytes: int=CSV_BLOCK_BYTES, resampling: 'DirectResampling | None'=None, processes: int=1, asc_process_block_bytes: int=ASC_PROCESS_BLOCK_BYTES, integrity: bool=False, filter_seen: 'FilterSeen | None'=None, channels: 'Sequence[ChannelState | None] | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|Sequence[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)]|是|无|位置或关键字。被导出来源各文件的读取声明，按配置里的先后。|
|`file_merge`|str|是|无|位置或关键字。多个文件的合并方式：'time_order'按时间归并，'concatenate'按文件先后接续并核对交界处时间不回退。|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|位置或关键字。写出规格：目标格式与写出时间的各项设置。|
|`ranges`|Sequence[[DirectRange](chronaxis.results.direct_frame_export.md#api-DirectRange)]|是|无|位置或关键字。要写出的各份导出的范围与去处；一趟读取全部写出。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的资源用量记录；归并与改写的工作数组按固定数额预约内存，写盘按字节登记磁盘用量。|
|`source`|str|是|无|仅关键字。被导出的来源名，记入各份导出的清单。|
|`device_label`|str|是|无|仅关键字。设备标签，记入各份导出的清单。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调，交给各文件的扫描器，每读一块调用一次。|
|`workers`|int|否|DIRECT_WORKERS|仅关键字。整批找帧、解压与压缩用的线程数；1表示不用线程池。|
|`asc_block_bytes`|int|否|ASC_BLOCK_BYTES|仅关键字。ASC每次读入的字节数；测试用小值核对结果不随块的切法变化。|
|`blf_chunk_bytes`|int|否|BLF_CHUNK_BYTES|仅关键字。BLF每次处理的解压后字节数；测试用小值核对结果不随块的切法变化。|
|`csv_block_bytes`|int|否|CSV_BLOCK_BYTES|仅关键字。asc_block_bytes、blf_chunk_bytes、     csv_block_bytes为每块字节数，测试用小值核对结果不随块的切法变化|
|`resampling`|[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling) &#124; None|否|None|仅关键字。resampling为报文重采样的声明（DirectResampling），None表示原样导出|
|`processes`|int|否|1|仅关键字。processes为允许用来切分ASC文本的进程数上限（配置的execution.process_count），1表示不起进程|
|`asc_process_block_bytes`|int|否|ASC_PROCESS_BLOCK_BYTES|仅关键字。asc_process_block_bytes为起了进程时ASC每块的字节数|
|`integrity`|bool|否|False|仅关键字。integrity为True时（配置开了diagnostics.integrity）各份导出写完后回读帧文件算SHA-256，记入清单与导出索引|
|`filter_seen`|[FilterSeen](chronaxis.results.frame_filter.md#api-FilterSeen) &#124; None|否|None|仅关键字。filter_seen为FilterSeen或None：spec写了筛选条件时，读到的帧的ID与通道（不论是否保留）记在这里，     调用方在筛选后一帧都没有时用它报错（CAN-TOOLS-01）|
|`channels`|Sequence[[ChannelState](chronaxis.results.channel_map.md#api-ChannelState) &#124; None] &#124; None|否|None|仅关键字。None，或与files一一对应的ChannelState或None（CHANNEL-MERGE-01）：给了的文件读入时记下通道、按它的改号换通道；调用方在导出结束后从这些对象读出各文件的通道。|

#### 返回说明

None。

#### 异常说明

TypeError、ValueError为参数不合要求。

源码：[`src/chronaxis/results/direct_frame_export.py:318`](../../../src/chronaxis/results/direct_frame_export.py#L318)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-closed"></a>
### `DirectFrameExport.closed`

返回是否已关闭。

```python
DirectFrameExport.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/results/direct_frame_export.py:399`](../../../src/chronaxis/results/direct_frame_export.py#L399)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_seek_ranges"></a>
### `DirectFrameExport._seek_ranges`

算出ASC文件要读的时间范围。

```python
DirectFrameExport._seek_ranges()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

按先后排好、互不重叠的(起点, 终点)列表；有范围一侧不限或总开关关闭时为None。

#### 异常说明

无。各份导出的范围两端各放宽一点余量后，把相接或重叠的并成一段。

源码：[`src/chronaxis/results/direct_frame_export.py:403`](../../../src/chronaxis/results/direct_frame_export.py#L403)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_observed"></a>
### `DirectFrameExport._observed`

把按范围读的ASC文件的首帧、末帧时间并进观测范围。

```python
DirectFrameExport._observed(first: 'int | None', last: 'int | None') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|int &#124; None|是|无|位置或关键字。first为读到的帧里最早的分析时间，没有帧时为None|
|`last`|int &#124; None|是|无|位置或关键字。last为读到的帧里最晚的分析时间，没有帧时为None。|

#### 返回说明

(最早, 最晚)。

#### 异常说明

扫描器取末帧时间时的异常。没有按范围读时原样返回。开了筛选时，first、last只来自写出的帧；这里再并进各文件筛选前的首末时间，观测范围与不筛选、与逐帧导出相同。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_frame_export.py:417`](../../../src/chronaxis/results/direct_frame_export.py#L417)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-run"></a>
### `DirectFrameExport.run`

读全部文件并写出所有范围（原样导出读一趟，重采样读两趟）。

```python
DirectFrameExport.run()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

DirectResult列表，次序与构造时的ranges相同。

#### 异常说明

DirectExportUnsupported为内容或预算不在直接导出范围内；ValueError为写出时间规则不满足（文字与原有导出相同），或重采样的两趟读取之间来源文件发生了变化；CANTextError为来源时间回退；I/O、磁盘配额与取消的异常原样传出。

源码：[`src/chronaxis/results/direct_frame_export.py:435`](../../../src/chronaxis/results/direct_frame_export.py#L435)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_start_processes"></a>
### `DirectFrameExport._start_processes`

需要时起一个给ASC文本做整批切分的进程池。

```python
DirectFrameExport._start_processes()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None，结果在_processes。

#### 异常说明

无。条件: 允许的进程数大于1；有ASC文件且合计不小于PROCESS_MIN_BYTES；当前进程可以再起子进程。起不来（系统不允许、文件大小取不到）时不起，照常用线程。

源码：[`src/chronaxis/results/direct_frame_export.py:469`](../../../src/chronaxis/results/direct_frame_export.py#L469)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_open_sources"></a>
### `DirectFrameExport._open_sources`

为一趟读取建立各文件的扫描器。

```python
DirectFrameExport._open_sources(collect: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`collect`|bool|是|无|位置或关键字。collect为True表示重采样的第一趟（每批都要带帧字段，不写出）。|

#### 返回说明

None，结果放在_sources。

#### 异常说明

DirectExportUnsupported为文件不在直接导出范围内或内存预算不够。ASC文件的写法整批处理不认（ASCLayoutUnsupported）时改用按记录读的扫描器，它不按范围读、一律由帧字段生成行。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:482`](../../../src/chronaxis/results/direct_frame_export.py#L482)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_close_sources"></a>
### `DirectFrameExport._close_sources`

结束当前这一趟的读取。

```python
DirectFrameExport._close_sources()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

扫描器收尾时的异常。

源码：[`src/chronaxis/results/direct_frame_export.py:520`](../../../src/chronaxis/results/direct_frame_export.py#L520)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_session_range"></a>
### `DirectFrameExport._session_range`

按观测到的首末时间确定整会话导出实际覆盖的范围。

```python
DirectFrameExport._session_range(item: DirectRange) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|[DirectRange](chronaxis.results.direct_frame_export.md#api-DirectRange)|是|无|位置或关键字。item为整会话的DirectRange。|

#### 返回说明

(Interval或None, 是否包含终点)；来源没有帧或与配置的分析范围不相交时为(None, False)。

#### 异常说明

无。范围为配置的分析范围与观测首末的交集；到最后观测时刻为止都写出时终点算在内。

返回类型：tuple。

源码：[`src/chronaxis/results/direct_frame_export.py:526`](../../../src/chronaxis/results/direct_frame_export.py#L526)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_collect"></a>
### `DirectFrameExport._collect`

重采样的第一趟：读全部文件，收集被重建规则点名的帧，再为每个范围算出生成帧。

```python
DirectFrameExport._collect()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None；结果记在各范围的generated、_dropped与_file_frames，并确定observed。

#### 异常说明

CANTextError为被点名报文帧长不符（带文件与行号）、ValueError为规则与帧型的歧义、范围内的帧不符合重建要求或重建计算报错——文字都与逐帧路径相同（FIX-EXPORT-03）；DirectExportUnsupported为解码报错、内存预算不够、有帧被没有确定DBC定义的规则点名；扫描器与取消的异常原样传出。归并的先后与第二趟相同：被点名的帧按“文件内第几帧”记下，第二趟据此把它们丢掉；按归并先后编的号给同一时刻的帧排先后，也决定读取时的核对先报哪一处（逐帧路径按同样的先后读到这些帧）。各份范围按调用方给出的先后计算，与逐帧路径逐份导出的先后相同。清单里的输入帧数是各份导出范围内的原帧数，在第二趟写出时数（_write），与读了多少范围以外的帧无关。

源码：[`src/chronaxis/results/direct_frame_export.py:539`](../../../src/chronaxis/results/direct_frame_export.py#L539)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_keep"></a>
### `DirectFrameExport._keep`

把一组帧里被点名的帧交给收集表，并按文件记下它们的文件内序号。

```python
DirectFrameExport._keep(matched: MatchedFrames, found: list, interleaved: bool) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`matched`|[MatchedFrames](chronaxis.results.direct_rebuild.md#api-MatchedFrames)|是|无|位置或关键字。matched为收集表|
|`found`|list|是|无|位置或关键字。found为这一组里各片段的(_Source, FrameBatch, 片段第一帧在文件内的序号, MatchResult, 归并先后号)，     按文件先后排列|
|`interleaved`|bool|是|无|位置或关键字。interleaved为True表示各片段的帧按归并先后交错（按时间归并的一组里有两个以上的文件）。|

#### 返回说明

None。

#### 异常说明

DirectExportUnsupported为内存预算不够。收集表要求按归并先后收下（FIX-EXPORT-03验收第1轮）：一组里各片段先接起来，交错时再按归并先后号排一次；这些都是一组之内的临时数组。文件内序号按文件分批存下，每帧预约_ORDINAL_COST字节。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:634`](../../../src/chronaxis/results/direct_frame_export.py#L634)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_ordinals_of"></a>
### `DirectFrameExport._ordinals_of`

把一个文件分批存下的文件内序号接成一列。

```python
DirectFrameExport._ordinals_of(index: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。index为文件先后。|

#### 返回说明

升序int64数组。

#### 异常说明

DirectExportUnsupported为内存预算不够。接的时候各批与整列并存，这一份临时字节先预约、接好即还。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frame_export.py:666`](../../../src/chronaxis/results/direct_frame_export.py#L666)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_ordered"></a>
### `DirectFrameExport._ordered`

按（时间、文件先后、文件内先后）归并各文件，逐组交出可以确定先后的帧。

```python
DirectFrameExport._ordered()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器，每项为(各文件的片段列表, 组内先后或None, 之后的帧不早于的时间)；片段为(_Source, FrameBatch, 归并时间数组, 片段第一帧在文件内的序号)，按文件先后排列；组内先后是把各片段首尾相接后的下标排列，None表示首尾相接就是正确的先后。

#### 异常说明

扫描器的异常。做法: 每个已开始读的文件拿着当前一批帧；尚未读到的帧不早于各文件当前批的最后一帧，也不早于还没开始读的文件的时间下界。取这些界限中最小的T：早于T的帧先后已定；恰等于T的帧，只有文件先后不晚于“界限等于T的最靠前的文件”的才已定。

源码：[`src/chronaxis/results/direct_frame_export.py:684`](../../../src/chronaxis/results/direct_frame_export.py#L684)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_sequential"></a>
### `DirectFrameExport._sequential`

按文件先后逐个交出各批帧，核对后一个文件不早于前一个文件的结尾。

```python
DirectFrameExport._sequential()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

生成器，项的形状与_ordered()相同（每组只有一个片段）。

#### 异常说明

CANTextError为交界处时间回退，说明文字与逐帧读取相同；扫描器的异常。

源码：[`src/chronaxis/results/direct_frame_export.py:734`](../../../src/chronaxis/results/direct_frame_export.py#L734)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_retired"></a>
### `DirectFrameExport._retired`

一个源文件读完后，给各份导出里它对应的输出文件收尾，使同时开着的输出文件只与同时交叠的源文件数有关。

```python
DirectFrameExport._retired(source: _Source) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|[_Source](chronaxis.results.direct_frame_export.md#api-_Source)|是|无|位置或关键字。source为刚读完并关闭的文件。|

#### 返回说明

None。

#### 异常说明

收尾时的写文件、配额与摘要错误。只在分开写出的写出那一趟、且不重采样时起作用（见_retire_files）；已收尾的导出不再动。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:767`](../../../src/chronaxis/results/direct_frame_export.py#L767)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_deliver"></a>
### `DirectFrameExport._deliver`

把一组帧交给时间上够得着的各个范围，并给已经走过终点的范围收尾。

```python
DirectFrameExport._deliver(pieces, order, low, high, horizon)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pieces`|list[tuple[[_Source](chronaxis.results.direct_frame_export.md#api-_Source), [FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch), numpy.ndarray]]|是|无|位置或关键字。一组帧的各个片段，按文件先后排列；每项为(所属文件, 帧批, 各帧归并用的时间)。|
|`order`|numpy.ndarray &#124; None|是|无|位置或关键字。把各片段首尾相接后的下标排列，给出组内写出的先后；None表示首尾相接就是正确的先后。|
|`low`|int|是|无|位置或关键字。这组帧最早的分析时间，纳秒。|
|`high`|int|是|无|位置或关键字。这组帧最晚的分析时间，纳秒。|
|`horizon`|int|是|无|位置或关键字。之后的帧不早于的归并时间，纳秒；终点不晚于它的范围可以收尾。|

#### 返回说明

None。

#### 异常说明

写出与收尾的异常。

源码：[`src/chronaxis/results/direct_frame_export.py:780`](../../../src/chronaxis/results/direct_frame_export.py#L780)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_write"></a>
### `DirectFrameExport._write`

把一组帧里属于某个范围的那一段写进它的文件；重采样时同时丢掉被点名的原帧、插入已经确定先后的生成帧。

```python
DirectFrameExport._write(target: _Target, pieces: 'Sequence[tuple]', order: 'np.ndarray | None', analysis: 'list | None', horizon: 'int | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。接收这组帧的那份导出的写出状态。|
|`pieces`|list[tuple[[_Source](chronaxis.results.direct_frame_export.md#api-_Source), [FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch), numpy.ndarray, int]]|是|无|位置或关键字。一组帧的各个片段，按文件先后排列；每项最后一个数是片段第一帧在文件内的序号。可以为空，此时只写生成帧。|
|`order`|numpy.ndarray &#124; None|是|无|位置或关键字。组内写出的先后，是各片段首尾相接后的下标排列；None表示按相接的先后。|
|`analysis`|list[numpy.ndarray] &#124; None|是|无|位置或关键字。各片段的分析时间数组，用来挑出落在范围内的帧；范围两侧都不限时可为None。|
|`horizon`|int &#124; None|否|None|位置或关键字。之后的帧不早于的归并时间；网格时刻早于它的生成帧在这次写出。None表示把剩下的生成帧全部写出。|

#### 返回说明

None。

#### 异常说明

ValueError为写出时间规则不满足；DirectExportUnsupported为有帧不能整批写出；I/O与配额错误。生成帧的位置：排在归并时间不晚于它的网格时刻的原帧之后；它的写出时刻是网格时刻换到所依据原帧所在文件的记录时钟。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:811`](../../../src/chronaxis/results/direct_frame_export.py#L811)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_write_split"></a>
### `DirectFrameExport._write_split`

分开写出时，把一组里选中的各段帧写进各自源文件的输出文件（EXPORT-SPLIT-01）。

```python
DirectFrameExport._write_split(target: _Target, chosen: list, values: list, merged: 'np.ndarray | None', base: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。target为范围的写出状态|
|`chosen`|list|是|无|位置或关键字。chosen为各段(所属文件, 一段帧, 是否只改时间)，与_write里的相同；values为各段的写出时刻（int64纳秒数组，与chosen一一对应）|
|`values`|list|是|无|位置或关键字。values为各段的写出时刻（int64纳秒数组，与chosen一一对应）|
|`merged`|np.ndarray &#124; None|是|无|位置或关键字。merged为“各段首尾相接”后的归并先后（None表示首尾相接就是先后）|
|`base`|int|是|无|位置或关键字。base为行时间或对象时间的起点（ASC为日期行，BLF为文件头开始时刻，CSV为0）。|

#### 返回说明

None。

#### 异常说明

生成行或对象的异常；写文件与磁盘配额错误。每个文件里的帧保持归并先后；行与对象的生成方式与合成一个文件时相同。CSV的行序号在每个文件里各自从头编。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:971`](../../../src/chronaxis/results/direct_frame_export.py#L971)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_part"></a>
### `DirectFrameExport._part`

取得一份导出里某个源文件的输出文件；第一次用到时创建文件并写文件头。

```python
DirectFrameExport._part(target: _Target, index: int) -> _Part
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。target为范围的写出状态（暂存目录已建立）|
|`index`|int|是|无|位置或关键字。index为源文件先后。|

#### 返回说明

_Part。

#### 异常说明

RuntimeError为这个文件的输出已经收尾（源文件读完后不应再有它的帧）；建文件、写文件与磁盘配额错误。ASC的文件头用这份导出共同的日期行；BLF的对象时间从这份导出共同的文件头开始时刻算起，在收尾时回填。

返回类型：[_Part](chronaxis.results.direct_frame_export.md#api-_Part)。

源码：[`src/chronaxis/results/direct_frame_export.py:1040`](../../../src/chronaxis/results/direct_frame_export.py#L1040)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_put"></a>
### `DirectFrameExport._put`

把一段已生成的行或对象写进一个输出文件。

```python
DirectFrameExport._put(part: _Part, rows: 'np.ndarray | bytes', count: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`part`|[_Part](chronaxis.results.direct_frame_export.md#api-_Part)|是|无|位置或关键字。part为输出文件|
|`rows`|np.ndarray &#124; bytes|是|无|位置或关键字。rows为字节（uint8数组或bytes）|
|`count`|int|是|无|位置或关键字。count为其中的帧数。|

#### 返回说明

None。

#### 异常说明

写文件与磁盘配额错误。BLF交给容器写入器，ASC、CSV直接追加。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:1062`](../../../src/chronaxis/results/direct_frame_export.py#L1062)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_append_part"></a>
### `DirectFrameExport._append_part`

往一个输出文件追加字节。

```python
DirectFrameExport._append_part(part: _Part, data: 'np.ndarray | bytes') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`part`|[_Part](chronaxis.results.direct_frame_export.md#api-_Part)|是|无|位置或关键字。part为输出文件|
|`data`|np.ndarray &#124; bytes|是|无|位置或关键字。data为bytes或uint8数组。|

#### 返回说明

None。

#### 异常说明

磁盘配额或写文件错误。先登记磁盘用量再写。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:1070`](../../../src/chronaxis/results/direct_frame_export.py#L1070)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_close_part"></a>
### `DirectFrameExport._close_part`

给一个输出文件收尾：写文件尾、关闭文件并登记到这份导出。

```python
DirectFrameExport._close_part(target: _Target, part: _Part) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。target为范围的写出状态|
|`part`|[_Part](chronaxis.results.direct_frame_export.md#api-_Part)|是|无|位置或关键字。part为它的一个输出文件（至少写过一帧）。|

#### 返回说明

None。

#### 异常说明

写文件、磁盘配额与回读摘要的错误。ASC以End TriggerBlock结束触发块（没有日期行时不写，与合成一个文件时相同）；

BLF回填文件头：开始时刻为这份导出共同的开始时刻，结束时刻为本文件最后一帧。

返回类型：None。

源码：[`src/chronaxis/results/direct_frame_export.py:1077`](../../../src/chronaxis/results/direct_frame_export.py#L1077)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_build_csv"></a>
### `DirectFrameExport._build_csv`

把一批帧由字段写成CSV行；帧多且有线程池时切成几段同时做，结果按原先后接起来。

```python
DirectFrameExport._build_csv(columns: FrameColumns, kinds: np.ndarray, values: np.ndarray, first: int) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|[FrameColumns](chronaxis.results.direct_frames.md#api-FrameColumns)|是|无|位置或关键字。columns为FrameColumns|
|`kinds`|np.ndarray|是|无|位置或关键字。kinds为帧型数组|
|`values`|np.ndarray|是|无|位置或关键字。values为各帧的写出时刻（int64纳秒）|
|`first`|int|是|无|位置或关键字。first为这批第一帧的序号。|

#### 返回说明

uint8数组，各行首尾相接。

#### 异常说明

build_csv_lines的异常。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/direct_frame_export.py:1094`](../../../src/chronaxis/results/direct_frame_export.py#L1094)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_build_lines"></a>
### `DirectFrameExport._build_lines`

把一批帧由字段写成ASC文本行；帧多且有线程池时切成几段同时做，结果按原先后接起来。

```python
DirectFrameExport._build_lines(batch, stamp)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。带帧字段的一批帧。|
|`stamp`|numpy.ndarray|是|无|位置或关键字。各行的时间，int64纳秒数组，从日期行算起。|

#### 返回说明

与build_asc_lines相同：(各行首尾相接的uint8数组, 各行字节数, 丢了字段的帧数)。

#### 异常说明

build_asc_lines的异常。

源码：[`src/chronaxis/results/direct_frame_export.py:1108`](../../../src/chronaxis/results/direct_frame_export.py#L1108)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_open"></a>
### `DirectFrameExport._open`

为一份导出建立暂存目录并打开数据文件。

```python
DirectFrameExport._open(target)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。要开始写出的那份导出的写出状态；本方法为它建立暂存目录并打开数据文件。|

#### 返回说明

None。

#### 异常说明

目录已存在、I/O或预算错误。分开写出时只建暂存目录：各源文件的输出文件在第一次写到它时才建立（_part），目录里最多放源文件数加一个清单。

源码：[`src/chronaxis/results/direct_frame_export.py:1123`](../../../src/chronaxis/results/direct_frame_export.py#L1123)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_append"></a>
### `DirectFrameExport._append`

往一份导出的数据文件里追加字节。

```python
DirectFrameExport._append(target, data)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。要追加数据的那份导出的写出状态。|
|`data`|bytes &#124; numpy.ndarray|是|无|位置或关键字。要追加到数据文件的字节。|

#### 返回说明

None。

#### 异常说明

磁盘配额或写文件错误。先登记磁盘用量再写。

源码：[`src/chronaxis/results/direct_frame_export.py:1133`](../../../src/chronaxis/results/direct_frame_export.py#L1133)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-_finish"></a>
### `DirectFrameExport._finish`

给一份导出收尾：写文件尾、关闭文件、写完成清单并把暂存目录安置到位。

```python
DirectFrameExport._finish(target)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|[_Target](chronaxis.results.direct_frame_export.md#api-_Target)|是|无|位置或关键字。要收尾的那份导出的写出状态；结果记在它的result里。|

#### 返回说明

None，结果记在target.result。

#### 异常说明

I/O、配额或清单错误。

源码：[`src/chronaxis/results/direct_frame_export.py:1140`](../../../src/chronaxis/results/direct_frame_export.py#L1140)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-close"></a>
### `DirectFrameExport.close`

关闭扫描器、线程池与未完成的输出文件，归还内存；不删除已完成的导出。

```python
DirectFrameExport.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭时的原异常，可再次调用。

源码：[`src/chronaxis/results/direct_frame_export.py:1217`](../../../src/chronaxis/results/direct_frame_export.py#L1217)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-DirectFrameExport-abandon"></a>
### `DirectFrameExport.abandon`

失败或改走原有路径时调用：关闭全部资源，并删掉本次已经完成的导出目录。

```python
DirectFrameExport.abandon()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

关闭或删除时的原异常。只删本次新建并登记了身份的目录。

源码：[`src/chronaxis/results/direct_frame_export.py:1260`](../../../src/chronaxis/results/direct_frame_export.py#L1260)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-export_frames_directly"></a>
## `export_frames_directly`

直接导出一个来源的原始报文：一趟读取写出全部范围；给了重采样声明时读两趟，写出重采样后的报文。

```python
export_frames_directly(files, file_merge, spec, ranges, budget, *, source, device_label, check_cancel=None, resampling: 'DirectResampling | None'=None, **tuning)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`files`|Sequence[[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec) &#124; [BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)]|是|无|位置或关键字。被导出来源各文件的读取声明，按配置里的先后。|
|`file_merge`|str|是|无|位置或关键字。多个文件的合并方式：'time_order'按时间归并，'concatenate'按文件先后接续。|
|`spec`|[FrameExportSpec](chronaxis.results.frame_exports.md#api-FrameExportSpec)|是|无|位置或关键字。写出规格：目标格式与写出时间的各项设置。|
|`ranges`|Sequence[[DirectRange](chronaxis.results.direct_frame_export.md#api-DirectRange)]|是|无|位置或关键字。要写出的各份导出的范围与去处；返回的结果与它同序。|
|`budget`|ResourceBudget|是|无|位置或关键字。本次运行共用的资源用量记录；内存不够直接导出时抛DirectExportUnsupported，由调用方改走原有导出。|
|`source`|str|是|无|仅关键字。被导出的来源名，记入清单。|
|`device_label`|str|是|无|仅关键字。设备标签，记入清单。|
|`check_cancel`|Callable[[], None] &#124; None|否|None|仅关键字。可选的无参取消回调；它抛出的异常原样传出，传出前本次写出的目录已删除。|
|`resampling`|[DirectResampling](chronaxis.results.direct_rebuild.md#api-DirectResampling) &#124; None|否|None|仅关键字。resampling为报文重采样的声明（DirectResampling），None表示原样导出|
|`tuning`|dict|否|{}|可变关键字。tuning为进程数上限processes、筛选时记下ID与通道的filter_seen、逐文件改通道号并记下通道的channels（CHANNEL-MERGE-01）         （见DirectFrameExport）以及线程数与块大小（测试用）。|

### 返回说明

(DirectResult列表，次序与ranges相同；(全部帧的最早分析时间, 最晚分析时间)，没有帧时为(None, None))。

### 异常说明

同DirectFrameExport.run()。任何异常传出前，本次写出的目录与文件都已删除；清理本身失败时附在原异常的说明里。

源码：[`src/chronaxis/results/direct_frame_export.py:1270`](../../../src/chronaxis/results/direct_frame_export.py#L1270)（行号对应 Chronaxis 0.5.0 源码）。
