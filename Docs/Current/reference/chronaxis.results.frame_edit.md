# `chronaxis.results.frame_edit`

按信号改写报文原始值（CAN-TOOLS-03，BL-19）：改写的配置检查、写入值换成原始码、编成掩码与字节、对一帧套用。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第六节，决定见Docs/Decisions/CAN-TOOLS-03.md第10至14项。

做什么:
    1. read_edits读配置里outputs.can_frames.edits的每一条改写：要改的信号（field，写法与信号的field相同，由planning.frame_signals查出位置）、
       写入的值（value写物理值或取值表文字，raw写原始码，二选一），以及只改哪些时间段（ranges，写法与转换配置的ranges相同）。
    2. encode_edit把一个信号的位版式与写入值编成FrameEdit：先把值换成原始码并检查，再按帧长（1至64字节）各编一份
       “掩码＋要写入的位”；读文件时不再查DBC。
    3. FrameEdit.apply对一帧的数据字节套用：只有这个信号所占的位变化，其余位（包括DBC没定义的位）保持原值；
       帧比信号所占的字节短时不改、不补长；多路复用不属于这个信号分支的帧、不满足位段only_if的帧不改；
       原值已经等于目标值时说明“命中但没有变化”。每种情形各有一个结果名，调用方据此计数。
值换成原始码的规则（决定第11项，方案六.3）:
    - value写数：物理值须恰好落在一个原始码上，按有理数计算（与results.frame_patch相同：系数、偏移、写入值都按十进制文字换成分数，
      不受0.1这类小数在二进制里不精确的影响）；不是整数码时报错并给出最近的两个值及其码。超出DBC最小、最大值时报错，
      提示确要写越界的码用raw。DBC写[0|0]（cantools读作没有范围）与位段都不查范围。
    - value写文字：须是取值表里的文字，换成它的码；文字不在表里时报错并列出表里的文字。取值表的码不再按DBC范围检查（码是DBC自己给的）。
    - IEEE浮点信号：按单精度或双精度写入（不要求“恰好”），FrameEdit.written给出实际写入的值。
    - raw：只检查位数放得下（有符号按补码范围，无符号不能为负）；可写整数，或文字'0x0FA0'、'0b101'、'-125'。
    - 多路选择信号本身不能改。
位置的换算: 全部借cantools（DBC信号即DBC里的定义，位段由sources.bit_fields造同类定义）：create_encode_decode_formats给出
    这个信号在某个帧长下的位格式，padding_mask取反就是它所占的位，encode_data给出放好位的值；多路复用的选择信号也用decode_data读，
    与分析解码同一口径（按换算后的值比多路复用编号）。帧按big-endian整数表示（与frame_patch相同），套用即
    “原值与掩码取反相与，再或上写入的位”。
    4. FrameEditSet把一组改写接进写出（C1）：每一批要写出的帧先按（通道、报文ID、帧类型）找出适用的改写，按列出的先后整批套用，
       只改落在各条ranges里的帧；同格式写出时在原ASC行、原BLF对象的副本里替换数据字节（ASC只换那几个数据字节的字符，大小写照原样；
       BLF只换对象里的数据字节），跨格式与CSV由帧字段生成时用改后的数据；逐帧路径在帧对象上改（apply_frame），两条路径结果相同。
       每条改写累计命中、改了、原值已相同、不属于这个分支、不满足only_if、帧太短、被后面的改写覆盖的帧数与首末改写的时间。
    5. check_overlaps：同一种帧上两条改写所占的位有交集、而不是同一个信号（位置不同）时，检查配置时报错；同一信号写了几条时后面的为准。
    6. 分析配置里的改写（C2）：每条写signal（signals里定义的信号名，它的定位就是要改的位置）或field，可写when: {rule: 名}或{window: 名}；
       when的起止在分析运行时取得（execution.record_exports），换成FrameEditSet的时间范围；不收ranges。取值来源与转换配置相同（CAN-TOOLS-04/D1）：
       值、取值表、取值文件、波形、相加相乘都能写；写signal时文字取自信号定义里的choices；origin: activity从包含这一帧的那次活动或片段的开始算起。
    7. 计数器与校验码的校正（C3）：FrameEditSet带ProtectionSet（results.frame_protection）时，apply_group先套用改写，
       再把各段的候选帧按写出先后排成一串交它校正（计数器按输出文件接续），最后放回各段；逐帧路径apply_frame同样先改写再校正。
    8. 按取值表改写（CAN-TOOLS-04/A1至A3）：一条改写写points代替value或raw时，由results.frame_edit_points按每帧的写出时刻
       （origin为range时减去所在时间段起点的写出时刻）取值；这里只负责读配置时分派、给出秒数的起点（这次写出的日期行）与时间段、合并计数。
       定值改写的路径不变。写table代替field时（A4），取值文件里取用的每一列由results.frame_edit_table读成一条改写。
    9. 按位定位的状态（CAN-TOOLS-04/B2）：field写bits的改写可以写choices（[[码, 文字], ...]），with_choices核对后放进位版式的取值表，
       之后value与points里的文字、说明里“文字 (code 码)”的写法都与DBC取值表的信号相同。
    10. 字节串（CAN-TOOLS-04/B3）：field写bits的byte与byte_count时，raw、points的值与取值文件的格子可以写成一串字节（'AA BB CC'），
       按帧里的先后原样放进去，不涉及字节序；超过8个字节（最多64）的位置只能这样写。_writes_bytes看值的写法定下这一段当作数还是字节串，
       之后位版式的is_bytes为True，掩码与写入的位直接由字节得到，不经过cantools。
    11. 内置波形（CAN-TOOLS-04/C1）：一条改写写wave代替value、raw、points时，由results.frame_edit_wave按每帧的写出时刻算值，时刻的
       起点与取值表相同。噪声（type: noise）每帧用掉随机数，要按这份导出的写出先后取：FrameEditSet先把各段的候选帧按写出先后排成一串再套用，
       随机数发生器放在这份导出的接续状态（state）里，所以与一次读多少帧、逐帧还是整批无关。
    12. 相加、相乘（CAN-TOOLS-04/C2）：apply写add或multiply时，由results.frame_edit_apply读出帧里当前的值，与取到的值合成后写回。
       同一个位置的几条改写按列出的先后逐条作用，后一条看到的是前一条改完的内容；后一条是替换（set）时才把前一条记为被覆盖。
    13. 取自信号或派生量（CAN-TOOLS-04/D2，只在分析配置里）：一条改写写from代替value、raw、points、wave时，由results.frame_edit_from换单位、
       查文字、换成码；各帧那一刻的值由FrameEditSet的values按分析时间查出（execution.record_edit_values在分析的同一次读取里记下）。
    14. 值写成原始码（CAN-TOOLS-04/B4）：一条改写写values: raw时，由results.frame_edit_codes把位版式换成系数1、偏移0、没有单位、范围与取值表的样子，
       其余照旧；值就是码的地方还可以写'0x…'、'0b…'，按位的样子读成码。
现状（C3）: 转换配置与分析配置里的改写都已接上；打开fix_counter_checksum时按protection校正计数器与校验码，没打开时保持原值。
约束: 只读DBC定义，不读报文文件；不改不属于目标信号的任何一位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ChangeStats](chronaxis.results.frame_edit_apply.md#api-ChangeStats)、[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)、[FromStats](chronaxis.results.frame_edit_from.md#api-FromStats)、[MessageColumns](chronaxis.sources.dbc_columns.md#api-MessageColumns)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)、[PointsStats](chronaxis.results.frame_edit_points.md#api-PointsStats)、[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget)、[WaveStats](chronaxis.results.frame_edit_wave.md#api-WaveStats)

## 对象导航

|对象|用途|
|---|---|
|[`FrameEdit`](#api-FrameEdit)|一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。|
|[`FrameEdit.apply`](#api-FrameEdit-apply)|对一帧的数据字节套用这条改写。|
|[`FrameEdit.mask`](#api-FrameEdit-mask)|信号在64字节帧里所占的位（各帧长下位置相同）。|
|[`FrameEdit.code_text`](#api-FrameEdit-code_text)|写出原始码，整数码另附按位数补齐的十六进制（负数写补码）。|
|[`FrameEdit.text`](#api-FrameEdit-text)|写一句写进什么、放在哪些位（validate、explain与摘要用）。|
|[`FrameEdit.byte_patch`](#api-FrameEdit-byte_patch)|给出某个帧长下的掩码与写入的字节（整批套用时用）。|
|[`EditRequest`](#api-EditRequest)|配置里的一条改写，检查过写法、查出了信号位置并编好了码。|
|[`EditRequest.varying`](#api-EditRequest-varying)|随时间变化的取值来源：取值表、波形或信号，都有origin、dated、moments。|
|[`EditRequest.text`](#api-EditRequest-text)|写一句这条改写的说明（检查结果的摘要用）。|
|[`EditContext`](#api-EditContext)|分析配置里核对改写要用的计划内容（C2）。|
|[`read_edits`](#api-read_edits)|核对outputs.can_frames.edits，并把每条编成FrameEdit。|
|[`_writes_bytes`](#api-_writes_bytes)|一条写field的改写是不是把值写成字节串（CAN-TOOLS-04/B3），据此定下bits指的一段当作数还是字节串。|
|[`with_choices`](#api-with_choices)|核对choices（按位定位的状态各码的文字，CAN-TOOLS-04/B2），放进这个位置的位版式。|
|[`_check_origin`](#api-_check_origin)|核对origin在这种配置里能不能写，以及它要的另一项写了没有（CAN-TOOLS-04/D1）。|
|[`_check_texts`](#api-_check_texts)|没写choices时，核对按位定位的改写没有写文字（CAN-TOOLS-04/B2）。|
|[`_ranges`](#api-_ranges)|读一条改写的时间段。|
|[`_table_item`](#api-_table_item)|核对写了取值文件（table）的一条改写有哪些键（CAN-TOOLS-04/A4）。|
|[`_points`](#api-_points)|取出一条改写里的取值表（CAN-TOOLS-04/A1），核对它没有与定值同写、它的选项没有单独出现。|
|[`_wave`](#api-_wave)|取出一条改写里的波形（CAN-TOOLS-04/C1），核对它没有与别的取值来源、只属于取值表的选项同写。|
|[`_check_range_starts`](#api-_check_range_starts)|取值表或波形从每个时间段的开始算起（origin: range）时，核对这条改写写了时间段、每段都有起点（CAN-TOOLS-04/A3、C1）。|
|[`check_ranges_apart`](#api-check_ranges_apart)|取值表或波形从每个时间段的开始算起（origin: range）时，核对各时间段互不重叠，否则一帧分不清从哪一段的开始算起（CAN-TOOLS-04/A3）。|
|[`_signal_field`](#api-_signal_field)|分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。|
|[`_raw_choices`](#api-_raw_choices)|把信号定义里的choices换成原始码到文字：那里的码是解码后的值（原始码×系数＋偏移）。|
|[`_when`](#api-_when)|核对when：{rule: 名}或{window: 名}之一，名字要在计划里。|
|[`_same_frames`](#api-_same_frames)|两种帧目标会不会是同一种帧。|
|[`_exclusive`](#api-_exclusive)|两个信号会不会从不出现在同一帧里。|
|[`_exclusive.key`](#api-_exclusive-key)|选择信号的身份。|
|[`check_overlaps`](#api-check_overlaps)|检查不同信号的改写有没有占用同一帧的同一位（决定第13项）。|
|[`_where_text`](#api-_where_text)|报重叠时怎样写一个信号的位置。|
|[`encode_edit`](#api-encode_edit)|把一个信号的写入值换成原始码，按帧长编成掩码与写入的位。|
|[`_check_editable`](#api-_check_editable)|核对这个信号能不能改：多路选择信号决定一帧里带哪些信号，不能改。|
|[`_shown_name`](#api-_shown_name)|报错里怎样称呼这个信号。|
|[`_number_text`](#api-_number_text)|把DBC里写的数写成文字。|
|[`_physical_text`](#api-_physical_text)|把一个原始码换成物理值的文字，写法与cantools解码给出的值相同。|
|[`_code_range`](#api-_code_range)|信号的位数能放下的原始码范围。|
|[`_check_fits`](#api-_check_fits)|核对一个整数码放得进这个信号的位数。|
|[`_raw_code`](#api-_raw_code)|核对raw：只查位数放得下（决定第11项）；十六进制、二进制文字按位的样子读（决定第78项）。|
|[`_label_code`](#api-_label_code)|value或取值表的点写文字：换成取值表里它的码。|
|[`_value_code`](#api-_value_code)|value写数：检查范围，按有理数换成原始码，要求恰好是整数码。|
|[`_float_code`](#api-_float_code)|IEEE浮点信号：要写入的原始浮点数（按单精度或双精度舍入在编码时由cantools完成）。|
|[`_formats`](#api-_formats)|按帧长给出一个信号的cantools位格式。|
|[`_needed_bytes`](#api-_needed_bytes)|一个信号至少要帧有几个字节：按64字节帧的位格式找它占的最后一个字节。|
|[`_compile`](#api-_compile)|按帧长编出掩码与写入的位，并把写好的位解回来得到实际写入的物理值。|
|[`_compile_bytes`](#api-_compile_bytes)|字节串位置的定值改写：按帧长编出掩码与写入的位，字节按帧里的先后原样放（CAN-TOOLS-04/B3）。|
|[`_selectors`](#api-_selectors)|多路复用各层的选择信号：位格式按帧长备好，套用时读出它的值比对编号。|
|[`EditStats`](#api-EditStats)|一条改写在写出时的计数（摘要、转换记录与--json用）。|
|[`EditStats.__init__`](#api-EditStats-__init__)|建立全为0的计数。|
|[`EditStats.record`](#api-EditStats-record)|写成记录里的字典。|
|[`_Spans`](#api-_Spans)|一条改写的各时间段（转换配置的ranges、分析里规则的各次活动或窗口的各个片段），查一批帧各在哪一段里。|
|[`_Spans.__init__`](#api-_Spans-__init__)|把各段按起点排好。|
|[`_Spans.locate`](#api-_Spans-locate)|各个时刻在第几段里（起点含、终点不含）。|
|[`_Entry`](#api-_Entry)|FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。|
|[`_Entry.__init__`](#api-_Entry-__init__)|记下各项。|
|[`_Kind`](#api-_Kind)|套用改写时同一种帧（通道、报文ID、扩展帧、CAN FD相同）的一组候选帧。|
|[`_Kind.__init__`](#api-_Kind-__init__)|记下各项。|
|[`FrameEditSet`](#api-FrameEditSet)|一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。|
|[`FrameEditSet.__init__`](#api-FrameEditSet-__init__)|按改写建立各项。|
|[`FrameEditSet._applicable`](#api-FrameEditSet-_applicable)|一种帧适用的项。|
|[`FrameEditSet.protecting`](#api-FrameEditSet-protecting)|是否打开了计数器与校验码的校正。|
|[`FrameEditSet.apply_batch`](#api-FrameEditSet-apply_batch)|对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。|
|[`FrameEditSet.apply_group`](#api-FrameEditSet-apply_group)|对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。|
|[`FrameEditSet._check_date`](#api-FrameEditSet-_check_date)|核对取值表的时刻能用：写成日期时间时，来源要有日期。|
|[`FrameEditSet._check_state`](#api-FrameEditSet-_check_state)|核对该给的接续状态给了。|
|[`FrameEditSet._write_order`](#api-FrameEditSet-_write_order)|各段的候选帧首尾相接以后，按写出先后排列的下标。|
|[`FrameEditSet._put_back`](#api-FrameEditSet-_put_back)|把按写出先后排好的改后数据放回各段（写进各段的final）。|
|[`FrameEditSet._protect`](#api-FrameEditSet-_protect)|把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。|
|[`FrameEditSet._candidates`](#api-FrameEditSet-_candidates)|挑出一批帧里改写或校正用得上的帧，并把它们的数据排成(帧数, 64)的矩阵。|
|[`FrameEditSet._rebuild`](#api-FrameEditSet-_rebuild)|按原来与改后的数据重建一批帧。|
|[`FrameEditSet.apply_frame`](#api-FrameEditSet-apply_frame)|逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。|
|[`FrameEditSet._apply_rows`](#api-FrameEditSet-_apply_rows)|对一组候选帧按种类分组、按列出的先后套用改写，累计计数。|
|[`FrameEditSet._matching`](#api-FrameEditSet-_matching)|一条改写在一种帧上改哪些帧，并累计命中与各种跳过的帧数。|
|[`FrameEditSet._draw`](#api-FrameEditSet-_draw)|给一条噪声改写要改的帧各取随机数，次序是写出的先后。|
|[`FrameEditSet._write`](#api-FrameEditSet-_write)|把一条改写的值写进一种帧里（原位改kind.block），累计改了与原值已相同的帧数。|
|[`FrameEditSet._selector`](#api-FrameEditSet-_selector)|一组帧上多路选择信号的值（换算后取整，与cantools比多路编号的口径相同）。|
|[`FrameEditSet.records`](#api-FrameEditSet-records)|各条改写的记录（转换记录与--json用）。|
|[`_new_stats`](#api-_new_stats)|一条改写从0起的计数。|
|[`_target_words`](#api-_target_words)|一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。|
|[`_patch_asc_line`](#api-_patch_asc_line)|在ASC行的字节里只替换变了的数据字节的两个十六进制字符，大小写照原行（原位修改buffer）。|
|[`_patch_blf_objects`](#api-_patch_blf_objects)|在BLF报文对象的字节里换数据字节（原位修改buffer），对象类型、标志、其余字节不动。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, field as dataclass_field, replace
from fractions import Fraction
from math import floor, isfinite
from pathlib import Path
from ..planning.checks import PlanValidationError, object_at
```

</details>

<a id="api-FrameEdit"></a>
## `FrameEdit`

一条改写在一种信号版式上的编码结果：读文件时只用这些整数，不再查DBC。

不变量: patches有65项，下标是帧长（数据字节数）；帧长小于needed_bytes的项为None，其余为(掩码, 写入的位)两个整数，
以big-endian整数表示整帧（第0字节在最高位），写入的位都在掩码之内。

```python
class FrameEdit
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|信号的位版式（planning.frame_signals.SignalLayout）。|
|`code`|int &#124; float &#124; bytes|是|无|写进帧里的原始码；IEEE浮点信号为写入的浮点数（换算前）；字节串为那几个字节。|
|`written`|int &#124; float &#124; bytes|是|无|帧里实际的物理值，按cantools把写好的位解回来得到（浮点信号即单精度或双精度舍入后的值）；字节串与code相同。|
|`given`|int &#124; float &#124; str &#124; None|是|无|配置里value写的物理值或取值表文字；写raw时为None。|
|`needed_bytes`|int|是|无|帧至少要有几个字节才放得下这个信号。|
|`patches`|tuple|是|无|下标为帧长的65项：None（太短）或(掩码, 写入的位)。|
|`selectors`|tuple|否|dataclass_field(default=(), compare=False, repr=False)|多路复用各层：(选择信号的cantools定义, 至少几个字节, 按帧长的位格式元组, 允许的取值)。|

源码：[`src/chronaxis/results/frame_edit.py:84`](../../../src/chronaxis/results/frame_edit.py#L84)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEdit-apply"></a>
### `FrameEdit.apply`

对一帧的数据字节套用这条改写。

```python
FrameEdit.apply(data: bytes) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`data`|bytes|是|无|位置或关键字。这一帧的数据字节（0至64个）。|

#### 返回说明

(新的数据字节, 结果名)。结果名是CHANGED、UNCHANGED、TOO_SHORT、OTHER_BRANCH、NOT_ONLY_IF之一；除CHANGED外返回的就是原来的data对象。新数据与原数据等长，只有这个信号所占的位可能不同。

#### 异常说明

ValueError为数据多于64个字节（CAN帧不可能如此）。先后: 先看帧长够不够放这个信号，再看位段的only_if，最后看多路复用的分支；都通过才改。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:99`](../../../src/chronaxis/results/frame_edit.py#L99)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEdit-mask"></a>
### `FrameEdit.mask`

信号在64字节帧里所占的位（各帧长下位置相同）。

```python
FrameEdit.mask: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

big-endian整数，第0字节在最高位。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit.py:135`](../../../src/chronaxis/results/frame_edit.py#L135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEdit-code_text"></a>
### `FrameEdit.code_text`

写出原始码，整数码另附按位数补齐的十六进制（负数写补码）。

```python
FrameEdit.code_text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'code 4000 (0x0FA0)'、'code -125 (0xFF83)'；浮点信号为'float32 0.1'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:139`](../../../src/chronaxis/results/frame_edit.py#L139)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEdit-text"></a>
### `FrameEdit.text`

写一句写进什么、放在哪些位（validate、explain与摘要用）。

```python
FrameEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。True时在末尾写出所占的位；位段改写的说明里位置已在信号部分写过时传False（只写一遍）。|

#### 返回说明

英文，例如value写数时'set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned'；写取值表文字时'set to Charging = code 1 (0x1), byte 4 bits 0-3, unsigned'；写raw时'set to code 65535 (0xFFFF) = 6553.5 V, bytes 0-1, little_endian, unsigned'；浮点信号另写实际写入的值，例如'set to 0.1 = float32 0.1 (written as 0.10000000149011612), bytes 0-3, little_endian, float32'；字节串写出那几个字节，例如'set to 11 22 33'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:149`](../../../src/chronaxis/results/frame_edit.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEdit-byte_patch"></a>
### `FrameEdit.byte_patch`

给出某个帧长下的掩码与写入的字节（整批套用时用）。

```python
FrameEdit.byte_patch(length: int) -> 'tuple | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`length`|int|是|无|位置或关键字。帧长（数据字节数，0至64）。|

#### 返回说明

(掩码, 写入的位)两个uint8数组，长length；帧太短时为None。

#### 异常说明

无。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:172`](../../../src/chronaxis/results/frame_edit.py#L172)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditRequest"></a>
## `EditRequest`

配置里的一条改写，检查过写法、查出了信号位置并编好了码。

value、raw、points、wave、taken恰有一个不是None；encoded与field.targets一一对应；ranges为空表示改整个文件。

```python
class EditRequest
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|这一条在配置里的位置，例如'$.outputs.can_frames.edits[0]'。|
|`field`|SignalField|是|无|要改的信号查到的结果（planning.frame_signals.SignalField）。|
|`value`|int &#124; float &#124; str &#124; None|是|无|写入的物理值或取值表文字；写raw或points时为None。|
|`raw`|int &#124; float &#124; str &#124; None|是|无|写入的原始码；写value或points时为None。|
|`ranges`|tuple|是|无|只改这些时间段里的帧：can_convert_ranges.RangeRequest元组；空元组表示不限。|
|`encoded`|tuple|否|()|FrameEdit元组（写points时为results.frame_edit_points.PointsEdit，写wave时为results.frame_edit_wave.WaveEdit，写from时为results.frame_edit_from.FromEdit，定值相加、相乘时为results.frame_edit_apply.ValueEdit），与field.targets一一对应（各通道的DBC可以不同，码也可能不同）。|
|`when`|tuple &#124; None|否|None|分析配置里的条件：('rule', 规则名)或('window', 窗口名)；None表示改整个文件。|
|`points`|ValuePoints &#124; None|否|None|取值表（results.frame_edit_points.ValuePoints）；写value或raw时为None。|
|`table`|EditTable &#124; None|否|None|取值文件（results.frame_edit_table.EditTable）；同一条配置里各列的改写共用一个，不是写table的为None。|
|`wave`|Wave &#124; None|否|None|内置波形（results.frame_edit_wave.Wave）；不是写wave的为None。|
|`apply`|str|否|'set'|怎样作用在帧里的值上：'set'替换，'add'相加，'multiply'相乘（results.frame_edit_apply）。|
|`taken`|SignalValue &#124; None|否|None|取自哪个信号或派生量（results.frame_edit_from.SignalValue）；不是写from的为None。|

源码：[`src/chronaxis/results/frame_edit.py:187`](../../../src/chronaxis/results/frame_edit.py#L187)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditRequest-varying"></a>
### `EditRequest.varying`

随时间变化的取值来源：取值表、波形或信号，都有origin、dated、moments。

```python
EditRequest.varying: 'ValuePoints | Wave | SignalValue | None'
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

定值改写为None。

#### 异常说明

无。

返回类型：ValuePoints &#124; Wave &#124; SignalValue &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:207`](../../../src/chronaxis/results/frame_edit.py#L207)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditRequest-text"></a>
### `EditRequest.text`

写一句这条改写的说明（检查结果的摘要用）。

```python
EditRequest.text(number: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几条改写（从1起）。|

#### 返回说明

英文，例如'edit 1: PackVoltage in BMS_Status (0x1E5) of accept.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned'；几种帧的码不同时逐种写出。写points、wave时说明取值来源（见ValuePoints.text、Wave.text）。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:211`](../../../src/chronaxis/results/frame_edit.py#L211)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditContext"></a>
## `EditContext`

分析配置里核对改写要用的计划内容（C2）。

```python
class EditContext
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`source`|str|是|无|导出报文的来源名；signal引用的信号须来自它。|
|`signals`|dict|是|无|信号名→SignalDefinition（signals里定义的信号）。|
|`rules`|tuple|是|无|规则名，按配置里的先后。|
|`windows`|tuple|是|无|窗口名，按配置里的先后。|
|`derived`|tuple|否|()|派生量名，按配置里的先后。|
|`value`|Callable[[str, str], StaticExpression] &#124; None|否|None|把一个信号或派生量的名字编译成表达式（名字, 配置里的位置），from用（CAN-TOOLS-04/D2）。|

源码：[`src/chronaxis/results/frame_edit.py:234`](../../../src/chronaxis/results/frame_edit.py#L234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_edits"></a>
## `read_edits`

核对outputs.can_frames.edits，并把每条编成FrameEdit。

```python
read_edits(value: object, where: str, dbcs: 'DbcChannels', context: 'EditContext | None'=None, base: 'Path | None'=None, budget: 'ResourceBudget | None'=None) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里edits的值，应是至少一项的列表。|
|`where`|str|是|无|位置或关键字。edits在配置里的位置，例如'$.outputs.can_frames.edits'。|
|`dbcs`|DbcChannels|是|无|位置或关键字。来源里各通道的DBC；没写dbc_by_channel时为空（这时只能用位段）。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext) &#124; None|否|None|位置或关键字。分析配置时给出（可写signal与when，不收ranges）；转换配置为None（可写ranges，不收when）。|
|`base`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path) &#124; None|否|None|位置或关键字。取值文件（table）相对路径的基准目录（配置文件所在的目录）；None为当前目录。|
|`budget`|[ResourceBudget](chronaxis.results.budget.md#api-ResourceBudget) &#124; None|否|None|位置或关键字。取值文件的点计入它的内存额度；None时按省略execution.memory_budget_bytes的额度。|

### 返回说明

EditRequest元组，按列出的先后；写table的一条按取用的列成为几条，接在原来的位置。

### 异常说明

PlanValidationError为edits不是非空列表、某条不是对象、有不认识的键、转换配置写了when或分析配置写了ranges、value、raw、points、wave、from不是恰写一个、from的名字或写法不对（见results.frame_edit_from）、origin在这种配置里不能写或缺少它要的when、ranges（见_check_origin）、没写points却写了它的选项、波形写法不对（见results.frame_edit_wave）、apply写法不对或与文字、字节串、raw同写（见results.frame_edit_apply）、values写法不对或值该写码时写了文字、该写物理值时写了码（见results.frame_edit_codes）、choices写法不对或field不是按位定位（见with_choices）、按位定位的位置没写choices却写了文字、field与signal都写或都没写、signal不是这个来源里定义的信号或写有conversion、when引用的规则或窗口不存在、field查不到（见planning.frame_signals.resolve_signal_field）、ranges写法不对，写入值换不成原始码（见encode_edit、results.frame_edit_points），取值文件写法不对（见results.frame_edit_table），或不同信号的位重叠（见check_overlaps）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:245`](../../../src/chronaxis/results/frame_edit.py#L245)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_writes_bytes"></a>
## `_writes_bytes`

一条写field的改写是不是把值写成字节串（CAN-TOOLS-04/B3），据此定下bits指的一段当作数还是字节串。

```python
_writes_bytes(item: dict, points: 'ValuePoints | None', path: str) -> 'bool | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写（键已核对过）；points (ValuePoints &#124; None): 它的取值表，没写时为None；path (str): 它在配置里的位置。|
|`points`|ValuePoints &#124; None|是|无|位置或关键字。points (ValuePoints &#124; None): 它的取值表，没写时为None|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置。|

### 返回说明

True为写成字节串；None为没有（这时超过8个字节的位置仍是字节串），见planning.frame_signals.resolve_signal_field的as_bytes。

### 异常说明

PlanValidationError为按位定位的位置把字节串写在value里（该写在raw里），或写成字节串又写了choices（字节串不经过码，choices没有意义）。写得对不对在编码时核对。

返回类型：bool &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:377`](../../../src/chronaxis/results/frame_edit.py#L377)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-with_choices"></a>
## `with_choices`

核对choices（按位定位的状态各码的文字，CAN-TOOLS-04/B2），放进这个位置的位版式。

```python
with_choices(field: 'SignalField', value: object, where: str) -> 'SignalField'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|SignalField|是|无|位置或关键字。按位定位的位置；value (object): 配置里choices的值，写法与分析配置里信号的choices相同：[[码, 文字], ...]；|
|`value`|object|是|无|位置或关键字。value (object): 配置里choices的值，写法与分析配置里信号的choices相同：[[码, 文字], ...]|
|`where`|str|是|无|位置或关键字。choices在配置里的位置，例如'$.outputs.can_frames.edits[0].choices'。|

### 返回说明

新的SignalField，位版式的choices就是这里写的各项，先后不变。

### 异常说明

PlanValidationError为field写的是DBC信号（它的文字来自DBC的取值表）或超过8个字节的字节串位置（没有码）、不是非空列表、某一项不是两个元素、码不是整数或这个位置放不下、文字为空或不是文字、码重复、文字重复。说明: 码是原始码，不按factor、offset换算，与DBC取值表相同。这里写的文字只用来换成码，不像DBC取值表那样从“Invalid”这类文字认出无效码。

返回类型：SignalField。

源码：[`src/chronaxis/results/frame_edit.py:400`](../../../src/chronaxis/results/frame_edit.py#L400)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_origin"></a>
## `_check_origin`

核对origin在这种配置里能不能写，以及它要的另一项写了没有（CAN-TOOLS-04/D1）。

```python
_check_origin(item: dict, path: str, analysis: bool) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写；path (str): 它在配置里的位置；analysis (bool): True为分析配置，False为转换配置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`analysis`|bool|是|无|位置或关键字。analysis (bool): True为分析配置，False为转换配置。|

### 返回说明

None。

### 异常说明

PlanValidationError为不认识的值；转换配置写了activity（没有规则）；分析配置写了range（没有ranges），或写了activity却没写when。转换配置的range要有ranges，由_check_range_starts核对。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:446`](../../../src/chronaxis/results/frame_edit.py#L446)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_texts"></a>
## `_check_texts`

没写choices时，核对按位定位的改写没有写文字（CAN-TOOLS-04/B2）。

```python
_check_texts(field: 'SignalField', value: object, points: 'ValuePoints | None', path: str, named: 'str | None'=None) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`field`|SignalField|是|无|位置或关键字。要改的信号；value (object): 配置里value的值，没写时为None；points (ValuePoints &#124; None): 取值表，没写时为None；|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值，没写时为None|
|`points`|ValuePoints &#124; None|是|无|位置或关键字。points (ValuePoints &#124; None): 取值表，没写时为None|
|`path`|str|是|无|位置或关键字。这一条改写在配置里的位置；named (str &#124; None): 分析配置里signal写的信号名，写field时为None。|
|`named`|str &#124; None|否|None|位置或关键字。named (str &#124; None): 分析配置里signal写的信号名，写field时为None。|

### 返回说明

None。DBC信号不在这里查，文字由_label_code按DBC的取值表核对；字节串在编码时核对。

### 异常说明

PlanValidationError为按位定位的位置写了文字（报在value，或文字第一次出现的那个点），提示写choices或写数。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:468`](../../../src/chronaxis/results/frame_edit.py#L468)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ranges"></a>
## `_ranges`

读一条改写的时间段。

```python
_ranges(item: dict, path: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写；path (str): 它在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置。|

### 返回说明

can_convert_ranges.RangeRequest元组；没写ranges时为空元组。

### 异常说明

PlanValidationError为不是非空列表、写了段名，或某一段写法不对。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:489`](../../../src/chronaxis/results/frame_edit.py#L489)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_table_item"></a>
## `_table_item`

核对写了取值文件（table）的一条改写有哪些键（CAN-TOOLS-04/A4）。

```python
_table_item(item: dict, path: str, analysis: bool) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，写了table、columns、signals中的至少一个；path (str): 它在配置里的位置；analysis (bool): True为分析配置 （可写when，没有ranges）。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`analysis`|bool|是|无|位置或关键字。analysis (bool): True为分析配置     （可写when，没有ranges）。|

### 返回说明

原来的item。

### 异常说明

PlanValidationError为没写table却写了columns或signals、与field、signal、value、raw、points、wave同写、choices没写在signals的那一项里，或有不认识的键。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit.py:508`](../../../src/chronaxis/results/frame_edit.py#L508)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_points"></a>
## `_points`

取出一条改写里的取值表（CAN-TOOLS-04/A1），核对它没有与定值同写、它的选项没有单独出现。

```python
_points(item: dict, path: str) -> 'ValuePoints | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写（键已核对过）；path (str): 这一条改写在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 这一条改写在配置里的位置。|

### 返回说明

ValuePoints；没写points时为None。

### 异常说明

PlanValidationError为points与value或raw同写、没写points却写了它的选项（_POINT_OPTIONS），或取值表写法不对（见read_points）。

返回类型：ValuePoints &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:528`](../../../src/chronaxis/results/frame_edit.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_wave"></a>
## `_wave`

取出一条改写里的波形（CAN-TOOLS-04/C1），核对它没有与别的取值来源、只属于取值表的选项同写。

```python
_wave(item: dict, path: str, number: int) -> 'Wave'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，写了wave（键已核对过）；path (str): 这一条改写在配置里的位置；|
|`path`|str|是|无|位置或关键字。path (str): 这一条改写在配置里的位置|
|`number`|int|是|无|位置或关键字。这条改写在摘要里的序号（从1起），噪声省略seed时当种子。|

### 返回说明

Wave。

### 异常说明

PlanValidationError为与value、raw或points同写，写了connect、outside、repeat、period，或波形写法不对（见frame_edit_wave.read_wave）。

返回类型：Wave。

源码：[`src/chronaxis/results/frame_edit.py:552`](../../../src/chronaxis/results/frame_edit.py#L552)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_range_starts"></a>
## `_check_range_starts`

取值表或波形从每个时间段的开始算起（origin: range）时，核对这条改写写了时间段、每段都有起点（CAN-TOOLS-04/A3、C1）。

```python
_check_range_starts(ranges: tuple, path: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`ranges`|tuple|是|无|位置或关键字。这条改写的时间段（can_convert_ranges.RangeRequest），没写时为空元组；path (str): 这一条改写在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 这一条改写在配置里的位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为没写ranges，或某一段没有起点。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:573`](../../../src/chronaxis/results/frame_edit.py#L573)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_ranges_apart"></a>
## `check_ranges_apart`

取值表或波形从每个时间段的开始算起（origin: range）时，核对各时间段互不重叠，否则一帧分不清从哪一段的开始算起（CAN-TOOLS-04/A3）。

```python
check_ranges_apart(request: EditRequest, intervals: tuple) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[EditRequest](chronaxis.results.frame_edit.md#api-EditRequest)|是|无|位置或关键字。一条改写；intervals (tuple): 它的各时间段换成的分析时间范围((起点, 终点或None), ...)，与request.ranges一一对应。|
|`intervals`|tuple|是|无|位置或关键字。intervals (tuple): 它的各时间段换成的分析时间范围((起点, 终点或None), ...)，与request.ranges一一对应。|

### 返回说明

None。

### 异常说明

PlanValidationError为有两段重叠（报在后开始的那一段）；一段的终点恰好是另一段的起点不算重叠。其他改写的时间段照旧可以重叠（取并）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:588`](../../../src/chronaxis/results/frame_edit.py#L588)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_field"></a>
## `_signal_field`

分析配置里写signal：取这个信号的定位，查出它指的帧与位版式。

```python
_signal_field(name: object, context: EditContext, dbcs: 'DbcChannels', where: str) -> 'SignalField'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|object|是|无|位置或关键字。配置里signal的值；context (EditContext): 计划内容；dbcs (DbcChannels): 来源的DBC；where (str): signal的位置。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext)|是|无|位置或关键字。context (EditContext): 计划内容|
|`dbcs`|DbcChannels|是|无|位置或关键字。dbcs (DbcChannels): 来源的DBC|
|`where`|str|是|无|位置或关键字。where (str): signal的位置。|

### 返回说明

SignalField。

### 异常说明

PlanValidationError为不是signals里定义的名字、不是导出来源的CAN信号，或信号写有conversion（物理值换算与定位不同）。做法: value按定位本身的换算（DBC或位段的系数、偏移）解释，不经过信号上的conversion，所以写了conversion的信号不能直接引用。信号定义里有choices而且有结果是文字的项时，改写里写的文字照它（CAN-TOOLS-04/D1）；结果是true、false的不能用来写。没有时照DBC的取值表。

返回类型：SignalField。

源码：[`src/chronaxis/results/frame_edit.py:604`](../../../src/chronaxis/results/frame_edit.py#L604)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_raw_choices"></a>
## `_raw_choices`

把信号定义里的choices换成原始码到文字：那里的码是解码后的值（原始码×系数＋偏移）。

```python
_raw_choices(layout: 'SignalLayout', texts: tuple) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；texts (tuple): ((解码后的值, 文字), ...)。|
|`texts`|tuple|是|无|位置或关键字。texts (tuple): ((解码后的值, 文字), ...)。|

### 返回说明

((原始码, 文字), ...)，先后不变；解码后的值不对应这个位置里的一个码的项不要（这种值帧里不会出现）。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:637`](../../../src/chronaxis/results/frame_edit.py#L637)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_when"></a>
## `_when`

核对when：{rule: 名}或{window: 名}之一，名字要在计划里。

```python
_when(value: object, context: EditContext, where: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里when的值；context (EditContext): 计划内容；where (str): when的位置。|
|`context`|[EditContext](chronaxis.results.frame_edit.md#api-EditContext)|是|无|位置或关键字。context (EditContext): 计划内容|
|`where`|str|是|无|位置或关键字。where (str): when的位置。|

### 返回说明

('rule', 名)或('window', 名)。

### 异常说明

PlanValidationError为写法不对或规则、窗口不存在（列出可选的名字）。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:651`](../../../src/chronaxis/results/frame_edit.py#L651)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_same_frames"></a>
## `_same_frames`

两种帧目标会不会是同一种帧。

```python
_same_frames(first: 'FrameTarget', second: 'FrameTarget') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|FrameTarget|是|无|位置或关键字。一条改写的目标；second (FrameTarget): 另一条的目标。|
|`second`|FrameTarget|是|无|位置或关键字。second (FrameTarget): 另一条的目标。|

### 返回说明

通道、报文ID相同，帧类型（扩展帧、CAN FD）没有互相排斥时为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit.py:669`](../../../src/chronaxis/results/frame_edit.py#L669)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_exclusive"></a>
## `_exclusive`

两个信号会不会从不出现在同一帧里。

```python
_exclusive(first: 'SignalLayout', second: 'SignalLayout') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`first`|SignalLayout|是|无|位置或关键字。一个信号的位版式；second (SignalLayout): 另一个信号的位版式。|
|`second`|SignalLayout|是|无|位置或关键字。second (SignalLayout): 另一个信号的位版式。|

### 返回说明

同一个多路选择信号上要求的取值没有交集，或位段的only_if对同一个字节要求不同的值时为True。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit.py:677`](../../../src/chronaxis/results/frame_edit.py#L677)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_exclusive-key"></a>
### `_exclusive.key`

选择信号的身份。

```python
_exclusive.key(layout: 'SignalLayout') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。选择信号的位版式。|

#### 返回说明

(名字, 起始位, 位数, 字节序)。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:683`](../../../src/chronaxis/results/frame_edit.py#L683)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-check_overlaps"></a>
## `check_overlaps`

检查不同信号的改写有没有占用同一帧的同一位（决定第13项）。

```python
check_overlaps(requests: list) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|list|是|无|位置或关键字。EditRequest列表，按列出的先后。|

### 返回说明

None。

### 异常说明

PlanValidationError（报在后一条的field）为两条改写能作用于同一种帧、所占的位有交集、而位置又不完全相同。位置完全相同的算同一个信号，按列出的先后后面的为准（写出时计数）；多路复用不同分支、only_if互斥的不算重叠。做法: 比较两条改写在64字节帧长下的掩码（各帧长下信号的位置相同，64字节时都放得下）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:693`](../../../src/chronaxis/results/frame_edit.py#L693)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_where_text"></a>
## `_where_text`

报重叠时怎样写一个信号的位置。

```python
_where_text(layout: 'SignalLayout') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

例如'PackVoltage, bytes 0-1, little_endian, unsigned'、'bits at byte 0, unsigned'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:720`](../../../src/chronaxis/results/frame_edit.py#L720)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_edit"></a>
## `encode_edit`

把一个信号的写入值换成原始码，按帧长编成掩码与写入的位。

```python
encode_edit(layout: 'SignalLayout', *, value: 'int | float | str | None'=None, raw: 'int | float | str | None'=None, where: str='$', message: 'str | None'=None) -> FrameEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。信号的位版式（planning.frame_signals查出的）。|
|`value`|int &#124; float &#124; str &#124; None|否|None|仅关键字。写入的物理值，或取值表里的文字；与raw恰写一个。|
|`raw`|int &#124; float &#124; str &#124; None|否|None|仅关键字。写入的原始码：整数或整数文字（十进制、0x、0b，后两种按位的样子读）；IEEE浮点信号写浮点数。与value恰写一个。|
|`where`|str|否|'$'|仅关键字。这一条改写在配置里的位置，报错写在它的value、raw或field.signal下面。|
|`message`|str &#124; None|否|None|仅关键字。信号所在的DBC报文名，只用于报错的说明；位段为None。|

### 返回说明

FrameEdit。

### 异常说明

PlanValidationError为多路选择信号、value与raw不是恰写一个或类型不对、物理值不在DBC范围内、物理值不是能表示的值（给出最近的两个值及其码）、文字不在取值表里（列出表里的文字）、原始码放不下（给出码的范围）、浮点值超出浮点数能表示的范围；字节串位置没有写raw，或raw不是个数相符的字节串。

返回类型：[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)。

源码：[`src/chronaxis/results/frame_edit.py:726`](../../../src/chronaxis/results/frame_edit.py#L726)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_editable"></a>
## `_check_editable`

核对这个信号能不能改：多路选择信号决定一帧里带哪些信号，不能改。

```python
_check_editable(layout: 'SignalLayout', name: str, where: str, message: 'str | None') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；name (str): 报错里的信号称呼；where (str): 这一条改写在配置里的位置；|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): 这一条改写在配置里的位置|
|`message`|str &#124; None|是|无|位置或关键字。信号所在的DBC报文名，只用于报错的说明。|

### 返回说明

None。

### 异常说明

PlanValidationError为多路选择信号（报在field.signal）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:765`](../../../src/chronaxis/results/frame_edit.py#L765)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_shown_name"></a>
## `_shown_name`

报错里怎样称呼这个信号。

```python
_shown_name(layout: 'SignalLayout') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

DBC信号为信号名；位段为'the bits (...)'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:778`](../../../src/chronaxis/results/frame_edit.py#L778)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_number_text"></a>
## `_number_text`

把DBC里写的数写成文字。

```python
_number_text(value: 'int | float') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。数。|

### 返回说明

整数写十进制，小数写最短往返写法。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:784`](../../../src/chronaxis/results/frame_edit.py#L784)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_physical_text"></a>
## `_physical_text`

把一个原始码换成物理值的文字，写法与cantools解码给出的值相同。

```python
_physical_text(layout: 'SignalLayout', code: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int): 原始码。|
|`code`|int|是|无|位置或关键字。code (int): 原始码。|

### 返回说明

系数、偏移都是整数时写整数（如'6'），否则写小数（如'400.0'、'400.1'）。

### 异常说明

无。做法: 按有理数算出物理值，再换成浮点数写最短往返写法，与cantools“原始码×系数＋偏移”的浮点结果一致。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:789`](../../../src/chronaxis/results/frame_edit.py#L789)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_code_range"></a>
## `_code_range`

信号的位数能放下的原始码范围。

```python
_code_range(layout: 'SignalLayout') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

(最小码, 最大码)：有符号按补码，无符号从0起。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:802`](../../../src/chronaxis/results/frame_edit.py#L802)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_fits"></a>
## `_check_fits`

核对一个整数码放得进这个信号的位数。

```python
_check_fits(layout: 'SignalLayout', code: int, name: str, where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int): 原始码；name (str): 报错里的信号称呼；where (str): 报错位置。|
|`code`|int|是|无|位置或关键字。code (int): 原始码|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): 报错位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为无符号信号写了负的码，或码超出位数能放下的范围（写出范围）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:810`](../../../src/chronaxis/results/frame_edit.py#L810)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_raw_code"></a>
## `_raw_code`

核对raw：只查位数放得下（决定第11项）；十六进制、二进制文字按位的样子读（决定第78项）。

```python
_raw_code(layout: 'SignalLayout', raw: object, name: str, where: str, key: str='raw') -> 'int | float'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；raw (object): 配置里raw的值；name (str): 报错里的信号称呼；where (str): raw的位置；|
|`raw`|object|是|无|位置或关键字。raw (object): 配置里raw的值；where (str): raw的位置；key (str): 报错里的键名，写了values: raw而值写在value里时为'value'。|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): raw的位置|
|`key`|str|否|'raw'|位置或关键字。报错里的键名，写了values: raw而值写在value里时为'value'。|

### 返回说明

整数码；IEEE浮点信号为浮点数。

### 异常说明

PlanValidationError为类型不对、不是整数、放不下，或浮点信号的值超出浮点数能表示的范围。

返回类型：int &#124; float。

源码：[`src/chronaxis/results/frame_edit.py:828`](../../../src/chronaxis/results/frame_edit.py#L828)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_label_code"></a>
## `_label_code`

value或取值表的点写文字：换成取值表里它的码。

```python
_label_code(layout: 'SignalLayout', text: str, name: str, where: str, in_points: bool=False) -> 'int | float'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；text (str): 配置里写的文字；name (str): 报错里的信号称呼；where (str): value或这个点的位置；|
|`text`|str|是|无|位置或关键字。text (str): 配置里写的文字|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): value或这个点的位置|
|`in_points`|bool|否|False|位置或关键字。True为取值表的点，它不能写raw，报错里的改法只写数。|

### 返回说明

整数码；IEEE浮点信号为浮点数。

### 异常说明

PlanValidationError为信号没有取值表、文字不在表里（列出表里的文字）、表里几个码用同一段文字，或码放不下。取值表文字写在配置里时（按位定位的位置，或信号定义里的choices），报错里称它为choices。

返回类型：int &#124; float。

源码：[`src/chronaxis/results/frame_edit.py:853`](../../../src/chronaxis/results/frame_edit.py#L853)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_value_code"></a>
## `_value_code`

value写数：检查范围，按有理数换成原始码，要求恰好是整数码。

```python
_value_code(layout: 'SignalLayout', value: object, name: str, where: str) -> 'int | float'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；value (object): 配置里value的值；name (str): 报错里的信号称呼；where (str): value的位置。|
|`value`|object|是|无|位置或关键字。value (object): 配置里value的值；where (str): value的位置。|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。where (str): value的位置。|

### 返回说明

整数码；IEEE浮点信号为浮点数（换算后写入的值）。

### 异常说明

PlanValidationError为不是有限的数、超出DBC范围、不是能表示的值、码放不下。

返回类型：int &#124; float。

源码：[`src/chronaxis/results/frame_edit.py:881`](../../../src/chronaxis/results/frame_edit.py#L881)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_float_code"></a>
## `_float_code`

IEEE浮点信号：要写入的原始浮点数（按单精度或双精度舍入在编码时由cantools完成）。

```python
_float_code(layout: 'SignalLayout', exact: Fraction, name: str, where: str) -> float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式（is_float为True）；exact (Fraction): 换算后要写入的值；name (str): 报错里的信号称呼；|
|`exact`|Fraction|是|无|位置或关键字。exact (Fraction): 换算后要写入的值|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`where`|str|是|无|位置或关键字。报错位置。|

### 返回说明

float。

### 异常说明

PlanValidationError为超出这种浮点数能表示的范围。

返回类型：float。

源码：[`src/chronaxis/results/frame_edit.py:914`](../../../src/chronaxis/results/frame_edit.py#L914)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_formats"></a>
## `_formats`

按帧长给出一个信号的cantools位格式。

```python
_formats(signal: 'cantools.database.can.Signal', first: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。cantools信号定义；first (int): 最短的帧长（字节）。|
|`first`|int|是|无|位置或关键字。first (int): 最短的帧长（字节）。|

### 返回说明

65项元组，下标是帧长；短于first的项为None。

### 异常说明

cantools构造错误原样传出。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:931`](../../../src/chronaxis/results/frame_edit.py#L931)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_needed_bytes"></a>
## `_needed_bytes`

一个信号至少要帧有几个字节：按64字节帧的位格式找它占的最后一个字节。

```python
_needed_bytes(signal: 'cantools.database.can.Signal') -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。cantools信号定义。|

### 返回说明

1至64。

### 异常说明

cantools构造错误原样传出。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit.py:941`](../../../src/chronaxis/results/frame_edit.py#L941)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile"></a>
## `_compile`

按帧长编出掩码与写入的位，并把写好的位解回来得到实际写入的物理值。

```python
_compile(layout: 'SignalLayout', code: 'int | float', given: 'int | float | str | None', where: str) -> FrameEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int &#124; float): 原始码；given (int &#124; float &#124; str &#124; None): 配置里value写的值，写raw时为None；|
|`code`|int &#124; float|是|无|位置或关键字。code (int &#124; float): 原始码|
|`given`|int &#124; float &#124; str &#124; None|是|无|位置或关键字。given (int &#124; float &#124; str &#124; None): 配置里value写的值，写raw时为None|
|`where`|str|是|无|位置或关键字。报错位置。|

### 返回说明

FrameEdit。

### 异常说明

PlanValidationError为cantools编不了这个码（不应发生：码已核对过）。做法: 每个帧长各算一次位格式；掩码是“不是空位”的位（padding_mask取反），写入的位是encode_data的结果与掩码相与。

返回类型：[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)。

源码：[`src/chronaxis/results/frame_edit.py:951`](../../../src/chronaxis/results/frame_edit.py#L951)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_bytes"></a>
## `_compile_bytes`

字节串位置的定值改写：按帧长编出掩码与写入的位，字节按帧里的先后原样放（CAN-TOOLS-04/B3）。

```python
_compile_bytes(layout: 'SignalLayout', raw: object, where: str) -> FrameEdit
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式，is_bytes为True；raw (object): 配置里raw的值，例如'AA BB CC'；where (str): raw在配置里的位置。|
|`raw`|object|是|无|位置或关键字。raw (object): 配置里raw的值，例如'AA BB CC'；where (str): raw在配置里的位置。|
|`where`|str|是|无|位置或关键字。where (str): raw在配置里的位置。|

### 返回说明

FrameEdit。

### 异常说明

PlanValidationError为不是字节串，或字节数与byte_count不符。

返回类型：[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit)。

源码：[`src/chronaxis/results/frame_edit.py:976`](../../../src/chronaxis/results/frame_edit.py#L976)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_selectors"></a>
## `_selectors`

多路复用各层的选择信号：位格式按帧长备好，套用时读出它的值比对编号。

```python
_selectors(layout: 'SignalLayout') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

各层的(选择信号的cantools定义, 至少几个字节, 按帧长的位格式元组, 允许的取值)，由近到远；不受多路复用影响的信号为空元组。

### 异常说明

cantools构造错误原样传出。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:996`](../../../src/chronaxis/results/frame_edit.py#L996)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditStats"></a>
## `EditStats`

一条改写在写出时的计数（摘要、转换记录与--json用）。

不变量: hit＝changed＋unchanged＋other_branch＋not_only_if＋too_short，写points时再加points里的outside与empty，写wave时再加before，写from时再加absent，相加、相乘时再加invalid与beyond；overridden是
changed＋unchanged里又被后面的替换（同一信号）写过的帧数。first_ns、last_ns是第一帧、最后一帧实际改了的写出时刻。

```python
EditStats(points: 'PointsStats | WaveStats | FromStats | ChangeStats | None'=None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('hit', 'changed', 'unchanged', 'other_branch', 'not_only_if', 'too_short', 'overridden', 'first_ns', 'last_ns', 'points')|按取值表、波形、信号改写与定值相加、相乘时另有的几项（results里frame_edit_points.PointsStats、frame_edit_wave.WaveStats、frame_edit_from.FromStats、frame_edit_apply.ChangeStats）；定值替换为None。|

源码：[`src/chronaxis/results/frame_edit.py:1011`](../../../src/chronaxis/results/frame_edit.py#L1011)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditStats-__init__"></a>
### `EditStats.__init__`

建立全为0的计数。

```python
EditStats.__init__(points: 'PointsStats | WaveStats | FromStats | ChangeStats | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`points`|[PointsStats](chronaxis.results.frame_edit_points.md#api-PointsStats) &#124; [WaveStats](chronaxis.results.frame_edit_wave.md#api-WaveStats) &#124; [FromStats](chronaxis.results.frame_edit_from.md#api-FromStats) &#124; [ChangeStats](chronaxis.results.frame_edit_apply.md#api-ChangeStats) &#124; None|否|None|位置或关键字。另几项计数；定值替换为None。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1029`](../../../src/chronaxis/results/frame_edit.py#L1029)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EditStats-record"></a>
### `EditStats.record`

写成记录里的字典。

```python
EditStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict（各计数与first_ns、last_ns；另有points的record()的各项）。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit.py:1035`](../../../src/chronaxis/results/frame_edit.py#L1035)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Spans"></a>
## `_Spans`

一条改写的各时间段（转换配置的ranges、分析里规则的各次活动或窗口的各个片段），查一批帧各在哪一段里。

不变量: lower不减；各数组等长。几段可以重叠，这时一帧算在包含它的、开始最晚的那一段里。

```python
_Spans(intervals: tuple, starts: tuple) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('lower', 'upper', 'latest', 'starts')|各段的起点在文件记录的时间里是多少，int64纳秒；没有给出时为None。|

源码：[`src/chronaxis/results/frame_edit.py:1041`](../../../src/chronaxis/results/frame_edit.py#L1041)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Spans-__init__"></a>
### `_Spans.__init__`

把各段按起点排好。

```python
_Spans.__init__(intervals: tuple, starts: tuple) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`intervals`|tuple|是|无|位置或关键字。((起点或None, 终点或None), ...)，至少一段，None表示不限；starts (tuple): 各段的起点在文件记录的 时间里是多少，没有给出时为空元组，没有起点的段为None（BUG-RANGE-002）。|
|`starts`|tuple|是|无|位置或关键字。starts (tuple): 各段的起点在文件记录的 时间里是多少，没有给出时为空元组，没有起点的段为None（BUG-RANGE-002）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1052`](../../../src/chronaxis/results/frame_edit.py#L1052)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Spans-locate"></a>
### `_Spans.locate`

各个时刻在第几段里（起点含、终点不含）。

```python
_Spans.locate(times: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。分析时间，int64纳秒。|

#### 返回说明

int64数组，与times等长：段的序号（按起点从早到晚），包含它的几段里取开始最晚的；不在任何一段里为-1。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1065`](../../../src/chronaxis/results/frame_edit.py#L1065)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Entry"></a>
## `_Entry`

FrameEditSet里的一项：一条改写在一种帧目标上的编码，连同它的时间段。

```python
_Entry(number: int, target: 'FrameTarget', edit: 'FrameEdit | PointsEdit | WaveEdit | FromEdit | ValueEdit', intervals: tuple, starts: tuple=(), replaces: bool=True) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('number', 'target', 'edit', 'spans', 'replaces', 'signal')|信号的身份（64字节帧长下的掩码）：位置相同的算同一个信号，后面的覆盖前面的。|

源码：[`src/chronaxis/results/frame_edit.py:1081`](../../../src/chronaxis/results/frame_edit.py#L1081)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Entry-__init__"></a>
### `_Entry.__init__`

记下各项。

```python
_Entry.__init__(number: int, target: 'FrameTarget', edit: 'FrameEdit | PointsEdit | WaveEdit | FromEdit | ValueEdit', intervals: tuple, starts: tuple=(), replaces: bool=True) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几条改写；target (FrameTarget): 帧目标；edit (FrameEdit &#124; PointsEdit &#124; WaveEdit &#124; FromEdit &#124; ValueEdit): 编码；|
|`target`|FrameTarget|是|无|位置或关键字。target (FrameTarget): 帧目标|
|`edit`|[FrameEdit](chronaxis.results.frame_edit.md#api-FrameEdit) &#124; PointsEdit &#124; WaveEdit &#124; FromEdit &#124; ValueEdit|是|无|位置或关键字。edit (FrameEdit &#124; PointsEdit &#124; WaveEdit &#124; FromEdit &#124; ValueEdit): 编码|
|`intervals`|tuple|是|无|位置或关键字。分析时间范围；starts (tuple): 各时间段的起点在文件记录的时间里是多少；replaces (bool): 是不是替换。|
|`starts`|tuple|否|()|位置或关键字。starts (tuple): 各时间段的起点在文件记录的时间里是多少|
|`replaces`|bool|否|True|位置或关键字。replaces (bool): 是不是替换。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1091`](../../../src/chronaxis/results/frame_edit.py#L1091)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Kind"></a>
## `_Kind`

套用改写时同一种帧（通道、报文ID、扩展帧、CAN FD相同）的一组候选帧。

```python
_Kind(members: 'np.ndarray', entries: list, block: 'np.ndarray', size: 'np.ndarray') -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('members', 'entries', 'block', 'size', 'applied')|已套用的各条：(_Entry, 写了值的帧bool)，按列出的先后。|

源码：[`src/chronaxis/results/frame_edit.py:1100`](../../../src/chronaxis/results/frame_edit.py#L1100)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Kind-__init__"></a>
### `_Kind.__init__`

记下各项。

```python
_Kind.__init__(members: 'np.ndarray', entries: list, block: 'np.ndarray', size: 'np.ndarray') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`members`|np.ndarray|是|无|位置或关键字。行号；entries (list): 适用的改写；block (np.ndarray): 数据字节；size (np.ndarray): 帧长。|
|`entries`|list|是|无|位置或关键字。entries (list): 适用的改写|
|`block`|np.ndarray|是|无|位置或关键字。block (np.ndarray): 数据字节|
|`size`|np.ndarray|是|无|位置或关键字。size (np.ndarray): 帧长。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1109`](../../../src/chronaxis/results/frame_edit.py#L1109)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet"></a>
## `FrameEditSet`

一次写出里的全部改写：整批（apply_batch）或逐帧（apply_frame）套用，并累计每条改写的计数。

状态: stats与requests一一对应，随写出累加；_kinds缓存每种帧（通道、报文ID、扩展帧、CAN FD）适用的项。

```python
FrameEditSet(requests: tuple, intervals: 'tuple | None'=None, protection: 'ProtectionSet | None'=None, starts: 'tuple | None'=None, values: 'dict | None'=None) -> None
```


源码：[`src/chronaxis/results/frame_edit.py:1114`](../../../src/chronaxis/results/frame_edit.py#L1114)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-__init__"></a>
### `FrameEditSet.__init__`

按改写建立各项。

```python
FrameEditSet.__init__(requests: tuple, intervals: 'tuple | None'=None, protection: 'ProtectionSet | None'=None, starts: 'tuple | None'=None, values: 'dict | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`requests`|tuple|是|无|位置或关键字。EditRequest元组（已核对、已编码，按列出的先后）；|
|`intervals`|tuple &#124; None|否|None|位置或关键字。与requests一一对应，每条改写的分析时间范围((起点或None, 终点或None), ...)，空元组表示不限； None表示每条都不限（这时各条不能写ranges，由调用方保证）；|
|`protection`|ProtectionSet &#124; None|否|None|位置或关键字。打开计数器与校验码校正时的各报文（results.frame_protection，C3）；None表示不校正；|
|`starts`|tuple &#124; None|否|None|位置或关键字。与requests一一对应，每条改写各时间段的起点在文件记录的时间里是多少（纳秒），与intervals里的各段一一对应； 只有取值表、波形从时间段的开始算起（origin: range）时用，没有这种改写时可以为None；|
|`values`|dict &#124; None|否|None|位置或关键字。from写的名字→按分析时间查值的对象（execution.record_edit_values.ValueTrack，或同样有look的对象）； 没有改写写from时可以为None。|

#### 返回说明

None。

#### 异常说明

ValueError为有取值表、波形从时间段（或活动）的开始算起，却没给出它的时间段或各时间段的起点；或有改写写from，却没给出那个名字的值。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1120`](../../../src/chronaxis/results/frame_edit.py#L1120)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_applicable"></a>
### `FrameEditSet._applicable`

一种帧适用的项。

```python
FrameEditSet._applicable(channel: int, frame_id: int, extended: bool, fd: bool) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|int|是|无|位置或关键字。通道；frame_id (int): 报文ID；extended (bool): 扩展帧；fd (bool): CAN FD帧。|
|`frame_id`|int|是|无|位置或关键字。frame_id (int): 报文ID|
|`extended`|bool|是|无|位置或关键字。extended (bool): 扩展帧|
|`fd`|bool|是|无|位置或关键字。fd (bool): CAN FD帧。|

#### 返回说明

_Entry列表，按列出的先后。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:1162`](../../../src/chronaxis/results/frame_edit.py#L1162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-protecting"></a>
### `FrameEditSet.protecting`

是否打开了计数器与校验码的校正。

```python
FrameEditSet.protecting: bool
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

源码：[`src/chronaxis/results/frame_edit.py:1172`](../../../src/chronaxis/results/frame_edit.py#L1172)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-apply_batch"></a>
### `FrameEditSet.apply_batch`

对一批要写出的帧套用改写（不校正计数器与校验码时用；校正时须用apply_group给出写出先后与输出文件）。

```python
FrameEditSet.apply_batch(batch: 'FrameBatch', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', layout: 'str | None', date_line_ns: 'int | None'=None, clock_shift_ns: int=0) -> 'FrameBatch'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。一批帧（须带帧字段columns；同格式写出时还带原行或原对象的字节）；|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。各帧的分析时间（int64纳秒），用来判断落没落在改写的时间范围里；|
|`output_ns`|np.ndarray|是|无|位置或关键字。各帧的写出时刻（int64纳秒），记首末改写的时间，取值表也按它取值；|
|`layout`|str &#124; None|是|无|位置或关键字。'asc'表示照抄原ASC行写出、'blf'表示照抄原BLF对象写出（这时也在原字节的副本里改）， None表示由帧字段生成（跨格式、CSV）；|
|`date_line_ns`|int &#124; None|否|None|位置或关键字。见apply_group；clock_shift_ns (int): 见apply_group。|
|`clock_shift_ns`|int|否|0|位置或关键字。clock_shift_ns (int): 见apply_group。|

#### 返回说明

新的FrameBatch（没有帧被改时就是原batch）：帧字段换成改后的数据；同格式时字节缓冲换成改过的副本，其余不变。

#### 异常说明

DirectExportUnsupported为没有帧字段，或同格式写出时在原行、原对象里找不到这些数据字节；取值表的异常见apply_group。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/frame_edit.py:1176`](../../../src/chronaxis/results/frame_edit.py#L1176)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-apply_group"></a>
### `FrameEditSet.apply_group`

对一组要写进同一份导出的各段帧套用改写；打开校正时再按写出先后定计数器、算校验码（C3）。

```python
FrameEditSet.apply_group(batches: list, analysis_ns: list, output_ns: list, layouts: list, order: 'np.ndarray | None'=None, files: 'np.ndarray | None'=None, state: 'dict | None'=None, date_line_ns: 'int | None'=None, clock_shift_ns: int=0) -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batches`|list|是|无|位置或关键字。FrameBatch列表（各段，与写出时的先后一一对应）；|
|`analysis_ns`|list|是|无|位置或关键字。与batches一一对应的分析时间（int64纳秒数组）；|
|`output_ns`|list|是|无|位置或关键字。与batches一一对应的写出时刻（int64纳秒数组）；|
|`layouts`|list|是|无|位置或关键字。与batches一一对应的'asc'、'blf'或None（见apply_batch）；|
|`order`|np.ndarray &#124; None|否|None|位置或关键字。各段首尾相接后的写出先后（几个源文件的帧交错时由调用方给出）；None表示首尾相接就是先后；|
|`files`|np.ndarray &#124; None|否|None|位置或关键字。首尾相接后每帧所属的输出文件编号（int64；分开写出、切成几份时各文件不同）；None表示都写进同一个文件；|
|`state`|dict &#124; None|否|None|位置或关键字。这份导出的接续状态：计数器（results.frame_protection.ProtectionSet.apply）与噪声的随机数发生器，开始时是空dict， 调用方随导出保存、跨批传入；打开校正或有噪声时必须给出；|
|`date_line_ns`|int &#124; None|否|None|位置或关键字。这份导出的日期行（写出时刻的口径，纳秒），取值表里的秒数从它算起；None表示来源没有日期，秒数从0算起；|
|`clock_shift_ns`|int|否|0|位置或关键字。这份导出里写出时刻减文件记录的时间（纳秒，固定不变），取值表从时间段的开始算起时，用它把时间段的起点换成写出时刻。|

#### 返回说明

新的FrameBatch列表，与batches一一对应（某段没有帧被改时就是原来那一段）。

#### 异常说明

DirectExportUnsupported见apply_batch；ValueError为打开校正或有噪声却没给state，或取值表、波形算出的值越界（overflow为error时）；PlanValidationError为取值表的时刻写成日期时间，而来源没有日期。先后: 每一段先套用改写（_apply_rows，与不校正时相同；有噪声时先按写出先后排成一串再套用）；校正时把各段的候选帧按写出先后排成一串，交ProtectionSet.apply，再放回各段；最后按原来与改后的数据重建各段（同格式时只换变了的数据字节）。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:1192`](../../../src/chronaxis/results/frame_edit.py#L1192)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_check_date"></a>
### `FrameEditSet._check_date`

核对取值表的时刻能用：写成日期时间时，来源要有日期。

```python
FrameEditSet._check_date(date_line_ns: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`date_line_ns`|int &#124; None|是|无|位置或关键字。这份导出的日期行；None表示来源没有日期。|

#### 返回说明

None。

#### 异常说明

PlanValidationError为来源没有日期而取值表写了日期时间（位置为那条改写的points）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1234`](../../../src/chronaxis/results/frame_edit.py#L1234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_check_state"></a>
### `FrameEditSet._check_state`

核对该给的接续状态给了。

```python
FrameEditSet._check_state(state: 'dict | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`state`|dict &#124; None|是|无|位置或关键字。见apply_group。|

#### 返回说明

None。

#### 异常说明

ValueError为打开校正或有噪声却没给。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1244`](../../../src/chronaxis/results/frame_edit.py#L1244)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_write_order"></a>
### `FrameEditSet._write_order`

各段的候选帧首尾相接以后，按写出先后排列的下标。

```python
FrameEditSet._write_order(batches: list, parts: list, order: 'np.ndarray | None') -> tuple
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batches`|list|是|无|位置或关键字。各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，None为这一段没有候选帧），至少一段不是None；|
|`parts`|list|是|无|位置或关键字。parts (list): 各段的候选帧（_candidates的结果，None为这一段没有候选帧），至少一段不是None|
|`order`|np.ndarray &#124; None|是|无|位置或关键字。见apply_group。|

#### 返回说明

(各候选帧在“各段首尾相接”里的位置, 按写出先后取用的下标)，都与候选帧总数等长。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit.py:1252`](../../../src/chronaxis/results/frame_edit.py#L1252)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_put_back"></a>
### `FrameEditSet._put_back`

把按写出先后排好的改后数据放回各段（写进各段的final）。

```python
FrameEditSet._put_back(parts: list, sort: 'np.ndarray', final: 'np.ndarray') -> None
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list|是|无|位置或关键字。各段的候选帧；sort (np.ndarray): _write_order给出的下标；final (np.ndarray): 改后的数据(候选帧总数, 64)，按写出先后。|
|`sort`|np.ndarray|是|无|位置或关键字。sort (np.ndarray): _write_order给出的下标|
|`final`|np.ndarray|是|无|位置或关键字。final (np.ndarray): 改后的数据(候选帧总数, 64)，按写出先后。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1273`](../../../src/chronaxis/results/frame_edit.py#L1273)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_protect"></a>
### `FrameEditSet._protect`

把各段的候选帧按写出先后排成一串，交ProtectionSet校正，再把结果放回各段（原位改各段的final）。

```python
FrameEditSet._protect(batches: list, parts: list, order: 'np.ndarray | None', files: 'np.ndarray | None', state: dict) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batches`|list|是|无|位置或关键字。各段FrameBatch；parts (list): 各段的候选帧（_candidates的结果，已套用改写；None为这一段没有候选帧）；|
|`parts`|list|是|无|位置或关键字。parts (list): 各段的候选帧（_candidates的结果，已套用改写|
|`order`|np.ndarray &#124; None|是|无|位置或关键字。各段首尾相接后的写出先后，None表示首尾相接就是先后；|
|`files`|np.ndarray &#124; None|是|无|位置或关键字。首尾相接后每帧所属的输出文件编号，None表示都写进同一个文件；|
|`state`|dict|是|无|位置或关键字。这份导出的计数器接续状态，在ProtectionSet.apply里更新。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1290`](../../../src/chronaxis/results/frame_edit.py#L1290)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_candidates"></a>
### `FrameEditSet._candidates`

挑出一批帧里改写或校正用得上的帧，并把它们的数据排成(帧数, 64)的矩阵。

```python
FrameEditSet._candidates(batch: 'FrameBatch') -> 'dict | None'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。一批帧。|

#### 返回说明

None为没有帧可能被改；否则为dict：rows（候选帧在这一批里的行号）、channel、frame_id、extended、fd、lengths（各候选帧的数据字节数）、original（原数据(N, 64)，uint8）。

#### 异常说明

DirectExportUnsupported为没有帧字段。

返回类型：dict &#124; None。

源码：[`src/chronaxis/results/frame_edit.py:1309`](../../../src/chronaxis/results/frame_edit.py#L1309)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_rebuild"></a>
### `FrameEditSet._rebuild`

按原来与改后的数据重建一批帧。

```python
FrameEditSet._rebuild(batch: 'FrameBatch', part: dict, layout: 'str | None') -> 'FrameBatch'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)|是|无|位置或关键字。原来的一批帧；part (dict): 这一批的候选帧（_candidates的结果，final为改后的数据）；|
|`part`|dict|是|无|位置或关键字。part (dict): 这一批的候选帧（_candidates的结果，final为改后的数据）|
|`layout`|str &#124; None|是|无|位置或关键字。见apply_batch。|

#### 返回说明

新的FrameBatch；没有帧的数据变了时就是原batch。

#### 异常说明

DirectExportUnsupported为同格式写出时在原行、原对象里找不到这些数据字节。

返回类型：[FrameBatch](chronaxis.results.direct_frames.md#api-FrameBatch)。

源码：[`src/chronaxis/results/frame_edit.py:1347`](../../../src/chronaxis/results/frame_edit.py#L1347)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-apply_frame"></a>
### `FrameEditSet.apply_frame`

逐帧路径：对一帧原帧套用改写，打开校正时再定计数器、算校验码（与apply_group用同一套判断与计数）。

```python
FrameEditSet.apply_frame(frame: 'LegacyRawFrame', channel: int, analysis_ns: int, output_ns: int, state: 'dict | None'=None, file: int=0, date_line_ns: 'int | None'=None, clock_shift_ns: int=0) -> 'LegacyRawFrame'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`frame`|LegacyRawFrame|是|无|位置或关键字。原帧；channel (int): 写出时的通道（从1起，改号以后）；analysis_ns (int): 分析时间；|
|`channel`|int|是|无|位置或关键字。channel (int): 写出时的通道（从1起，改号以后）|
|`analysis_ns`|int|是|无|位置或关键字。analysis_ns (int): 分析时间|
|`output_ns`|int|是|无|位置或关键字。写出时刻；state (dict &#124; None): 这份导出的接续状态（打开校正或有噪声时必须给出，见apply_group）；|
|`state`|dict &#124; None|否|None|位置或关键字。state (dict &#124; None): 这份导出的接续状态（打开校正或有噪声时必须给出，见apply_group）|
|`file`|int|否|0|位置或关键字。这一帧所属的输出文件编号（逐帧导出一次只写一个文件，省略为0）；|
|`date_line_ns`|int &#124; None|否|None|位置或关键字。这份导出的日期行，见apply_group；clock_shift_ns (int): 写出时刻减文件记录的时间，见apply_group。|
|`clock_shift_ns`|int|否|0|位置或关键字。clock_shift_ns (int): 写出时刻减文件记录的时间，见apply_group。|

#### 返回说明

改后的原帧（数据换了的新对象）；没有改写适用或数据没变时就是原对象。

#### 异常说明

ValueError为打开校正或有噪声却没给state；取值表、波形的异常见apply_group。

返回类型：LegacyRawFrame。

源码：[`src/chronaxis/results/frame_edit.py:1390`](../../../src/chronaxis/results/frame_edit.py#L1390)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_apply_rows"></a>
### `FrameEditSet._apply_rows`

对一组候选帧按种类分组、按列出的先后套用改写，累计计数。

```python
FrameEditSet._apply_rows(channel: 'np.ndarray', frame_id: 'np.ndarray', extended: 'np.ndarray', fd: 'np.ndarray', payloads: 'np.ndarray', lengths: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', origin_ns: int, clock_shift_ns: int, state: 'dict | None'=None) -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`channel`|np.ndarray|是|无|位置或关键字。通道；frame_id (np.ndarray): 报文ID；extended (np.ndarray): 扩展帧标志；fd (np.ndarray): CAN FD标志；|
|`frame_id`|np.ndarray|是|无|位置或关键字。frame_id (np.ndarray): 报文ID|
|`extended`|np.ndarray|是|无|位置或关键字。extended (np.ndarray): 扩展帧标志|
|`fd`|np.ndarray|是|无|位置或关键字。fd (np.ndarray): CAN FD标志|
|`payloads`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，帧长以外为原样或0（不会被改）；lengths (np.ndarray): 各帧的数据字节数；|
|`lengths`|np.ndarray|是|无|位置或关键字。lengths (np.ndarray): 各帧的数据字节数|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。分析时间；output_ns (np.ndarray): 写出时刻；origin_ns (int): 取值表里秒数的起点（写出时刻的口径，纳秒）；|
|`output_ns`|np.ndarray|是|无|位置或关键字。output_ns (np.ndarray): 写出时刻|
|`origin_ns`|int|是|无|位置或关键字。origin_ns (int): 取值表里秒数的起点（写出时刻的口径，纳秒）|
|`clock_shift_ns`|int|是|无|位置或关键字。写出时刻减文件记录的时间（纳秒）；state (dict &#124; None): 这份导出的接续状态，有噪声时用（这时各帧要按写出先后给进来）。|
|`state`|dict &#124; None|否|None|位置或关键字。state (dict &#124; None): 这份导出的接续状态，有噪声时用（这时各帧要按写出先后给进来）。|

#### 返回说明

改后的数据字节(N, 64)（新数组）。

#### 异常说明

ValueError为取值表、波形、信号给出的值越界（见PointsEdit.apply_rows、WaveEdit.apply_rows、FromEdit.apply_rows）。先后: 一条改写在各种帧上都套用完，再套用下一条；同一种帧上仍是列出的先后。这样一条噪声改写在各种帧上命中的帧可以合起来按写出先后取随机数。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1423`](../../../src/chronaxis/results/frame_edit.py#L1423)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_matching"></a>
### `FrameEditSet._matching`

一条改写在一种帧上改哪些帧，并累计命中与各种跳过的帧数。

```python
FrameEditSet._matching(kind: _Kind, entry: _Entry, analysis_ns: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|[_Kind](chronaxis.results.frame_edit.md#api-_Kind)|是|无|位置或关键字。同一种帧的候选帧；entry (_Entry): 改写；analysis_ns (np.ndarray): 全部候选帧的分析时间。|
|`entry`|[_Entry](chronaxis.results.frame_edit.md#api-_Entry)|是|无|位置或关键字。entry (_Entry): 改写|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。analysis_ns (np.ndarray): 全部候选帧的分析时间。|

#### 返回说明

bool数组，与kind.members等长。

#### 异常说明

cantools逐帧取值的错误原样传出。判断的先后与FrameEdit.apply相同（决定第22项）：时间段→帧长→only_if→多路复用分支；都通过的才改。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1463`](../../../src/chronaxis/results/frame_edit.py#L1463)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_draw"></a>
### `FrameEditSet._draw`

给一条噪声改写要改的帧各取随机数，次序是写出的先后。

```python
FrameEditSet._draw(number: int, members: list, state: 'dict | None') -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`number`|int|是|无|位置或关键字。第几条改写（从0起）；members (list): 各种帧上要改的帧的行号（数组，行号小的先写出）；state (dict &#124; None): 这份导出的接续状态， 随机数发生器放在里面，第一次用到时按seed建立。|
|`members`|list|是|无|位置或关键字。members (list): 各种帧上要改的帧的行号（数组，行号小的先写出）|
|`state`|dict &#124; None|是|无|位置或关键字。state (dict &#124; None): 这份导出的接续状态，     随机数发生器放在里面，第一次用到时按seed建立。|

#### 返回说明

与members一一对应：uint64数组，形状(帧数, 每帧几个)；不是噪声的改写都是None。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:1493`](../../../src/chronaxis/results/frame_edit.py#L1493)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_write"></a>
### `FrameEditSet._write`

把一条改写的值写进一种帧里（原位改kind.block），累计改了与原值已相同的帧数。

```python
FrameEditSet._write(kind: _Kind, entry: _Entry, rest: 'np.ndarray', analysis_ns: 'np.ndarray', output_ns: 'np.ndarray', origin_ns: int, clock_shift_ns: int, raws: 'np.ndarray | None') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|[_Kind](chronaxis.results.frame_edit.md#api-_Kind)|是|无|位置或关键字。同一种帧的候选帧；entry (_Entry): 改写；rest (np.ndarray): 要改的帧，bool，至少一帧；|
|`entry`|[_Entry](chronaxis.results.frame_edit.md#api-_Entry)|是|无|位置或关键字。entry (_Entry): 改写|
|`rest`|np.ndarray|是|无|位置或关键字。rest (np.ndarray): 要改的帧，bool，至少一帧|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。这些帧的分析时间；output_ns (np.ndarray): 这些帧的写出时刻；origin_ns (int): 取值表里秒数的起点（纳秒）；|
|`output_ns`|np.ndarray|是|无|位置或关键字。output_ns (np.ndarray): 这些帧的写出时刻|
|`origin_ns`|int|是|无|位置或关键字。origin_ns (int): 取值表里秒数的起点（纳秒）|
|`clock_shift_ns`|int|是|无|位置或关键字。写出时刻减文件记录的时间（纳秒）；四项的细则见_apply_rows；raws (np.ndarray &#124; None): 噪声的随机数，见_draw。|
|`raws`|np.ndarray &#124; None|是|无|位置或关键字。raws (np.ndarray &#124; None): 噪声的随机数，见_draw。|

#### 返回说明

实际写了值的帧，bool，与rest等长。

#### 异常说明

见_apply_rows。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1512`](../../../src/chronaxis/results/frame_edit.py#L1512)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-_selector"></a>
### `FrameEditSet._selector`

一组帧上多路选择信号的值（换算后取整，与cantools比多路编号的口径相同）。

```python
FrameEditSet._selector(signal: 'cantools.database.can.Signal', block: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|cantools.database.can.Signal|是|无|位置或关键字。选择信号；block (np.ndarray): 数据字节(N, 64)。|
|`block`|np.ndarray|是|无|位置或关键字。block (np.ndarray): 数据字节(N, 64)。|

#### 返回说明

int64数组（帧长不够的帧上是无意义的值，调用方已按帧长去掉）。

#### 异常说明

cantools逐帧取值的错误原样传出。做法: 由选择信号单独造一条64字节的报文定义，借整批取值（sources.dbc_columns.MessageColumns.codes）取原始码；取不了时逐帧交cantools。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit.py:1553`](../../../src/chronaxis/results/frame_edit.py#L1553)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-FrameEditSet-records"></a>
### `FrameEditSet.records`

各条改写的记录（转换记录与--json用）。

```python
FrameEditSet.records() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

[{'edit': 第几条（从1起）, 'where': 配置位置, 'text': 说明, 'frames': EditStats.record()}, ...]；打开校正而这条改写的报文没写在protection里时另有'not_corrected'（这些报文的说明列表）。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit.py:1575`](../../../src/chronaxis/results/frame_edit.py#L1575)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_new_stats"></a>
## `_new_stats`

一条改写从0起的计数。

```python
_new_stats(request: EditRequest) -> EditStats
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`request`|[EditRequest](chronaxis.results.frame_edit.md#api-EditRequest)|是|无|位置或关键字。一条改写。|

### 返回说明

EditStats；按取值表改写时带PointsStats，按波形改写时带WaveStats，写from时带FromStats，定值相加、相乘时带ChangeStats。

### 异常说明

无。

返回类型：[EditStats](chronaxis.results.frame_edit.md#api-EditStats)。

源码：[`src/chronaxis/results/frame_edit.py:1594`](../../../src/chronaxis/results/frame_edit.py#L1594)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_target_words"></a>
## `_target_words`

一种帧的简短说明，与results.frame_protection里“未校正”的写法相同。

```python
_target_words(target: 'FrameTarget') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`target`|FrameTarget|是|无|位置或关键字。帧目标。|

### 返回说明

英文，例如'VCU1 (0x2AE) on channel 1'、'frames 0x7E8 on channel 1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit.py:1611`](../../../src/chronaxis/results/frame_edit.py#L1611)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_patch_asc_line"></a>
## `_patch_asc_line`

在ASC行的字节里只替换变了的数据字节的两个十六进制字符，大小写照原行（原位修改buffer）。

```python
_patch_asc_line(buffer: 'np.ndarray', start: int, length: int, fd: bool, old: bytes, new: bytes) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。可写的uint8字节缓冲；start (int): 这一行在buffer里的起点；length (int): 这一行的字节数；|
|`start`|int|是|无|位置或关键字。start (int): 这一行在buffer里的起点|
|`length`|int|是|无|位置或关键字。length (int): 这一行的字节数|
|`fd`|bool|是|无|位置或关键字。是不是CAN FD行；old (bytes): 原来的数据字节；new (bytes): 改后的数据字节（与old等长）。|
|`old`|bytes|是|无|位置或关键字。old (bytes): 原来的数据字节；new (bytes): 改后的数据字节（与old等长）。|
|`new`|bytes|是|无|位置或关键字。new (bytes): 改后的数据字节（与old等长）。|

### 返回说明

None。

### 异常说明

DirectExportUnsupported为在行里找不到这些数据字节（行的写法与预期不同）。数据字节的位置: 经典帧行是“时间 通道 ID 方向 d DLC 数据…”，数据从第7个字段起；CAN FD行是“时间 CANFD 通道 方向 ID [名字] BRS ESI DLC 数据长度 数据…”，数据接在数据长度之后。找到后核对这些字段就是原来的数据，才替换。大小写: 行里数据字节含小写字母时写小写，含大写字母时写大写；数据里没有字母时照ID的大小写，ID也没有字母时写大写（ASC的常见写法）。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1625`](../../../src/chronaxis/results/frame_edit.py#L1625)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_patch_blf_objects"></a>
## `_patch_blf_objects`

在BLF报文对象的字节里换数据字节（原位修改buffer），对象类型、标志、其余字节不动。

```python
_patch_blf_objects(buffer: 'np.ndarray', start: 'np.ndarray', lengths: 'np.ndarray', data: 'np.ndarray') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`buffer`|np.ndarray|是|无|位置或关键字。可写的uint8字节缓冲；start (np.ndarray): 各对象在buffer里的起点（int64）；|
|`start`|np.ndarray|是|无|位置或关键字。start (np.ndarray): 各对象在buffer里的起点（int64）|
|`lengths`|np.ndarray|是|无|位置或关键字。各帧的数据字节数；data (np.ndarray): 改后的数据字节(N, 64)。|
|`data`|np.ndarray|是|无|位置或关键字。data (np.ndarray): 改后的数据字节(N, 64)。|

### 返回说明

None。

### 异常说明

DirectExportUnsupported为对象类型或对象头版本不认识。数据的位置: 对象头之后，经典帧对象（类型1、86）第8字节起，CAN FD对象类型100第20字节起、类型101第40字节起；只写帧长以内的字节。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit.py:1671`](../../../src/chronaxis/results/frame_edit.py#L1671)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-1638"></a>
### 第1638行匿名函数

```python
lambda index: line[tokens[index][0]:tokens[index][1]]
```

|参数|含义|返回/异常|
|---|---|---|
|`index`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-597"></a>
### 第597行匿名函数

```python
lambda index: intervals[index][0]
```

|参数|含义|返回/异常|
|---|---|---|
|`index`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
