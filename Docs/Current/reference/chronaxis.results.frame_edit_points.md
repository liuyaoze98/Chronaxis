# `chronaxis.results.frame_edit_points`

改写报文的取值表（CAN-TOOLS-04/A1至A4，BL-23）：读配置里的points，按每一帧的时刻取值，换成原始码写进数据字节。

2026-12-21 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节，决定见Docs/Decisions/CAN-TOOLS-04.md第18至46项。

要解决的问题: 原来一条改写只能把信号写成一个定值；物理量随时间变化时，要按一张“时刻、值”的表给每一帧各算一个值。
输入: 一条改写的points及其选项（connect、outside、overflow、origin、repeat、period），信号的位版式（planning.frame_signals.SignalLayout），以及各帧的写出时刻、分析时间。
输出: 数据字节里只有这个信号所占的位变成当时的码；并累计表以外、空点之后、饱和的帧数，最大取整误差，实际写入值的范围，没用上的点数。
处理步骤:
    1. read_points核对写法，得到ValuePoints（时刻换成整数纳秒，值按十进制写法精确存成整数，见ValuePoints），不看DBC；
       取值文件（table）的每一列由results.frame_edit_table读成同样的ValuePoints，之后两者走同一条路；
    2. encode_points对每种帧的位版式各编一份PointsEdit：每个点换成原始码并核对范围，直线（_Lines）与平滑曲线（_Curves）要用的数也在这里备好；
    3. PointsEdit.apply_rows在写出时整批取值：二分查找每帧落在哪个点之后，保持的直接取那个点的码，两点之间的由_Lines或_Curves算出
       再取整，最后按位写进数据字节。
时刻的口径（方案第十五节第2小节）: 帧的时刻是写出时刻。表里写秒数或时长时，从这次写出的日期行算起（与解码导出的seconds相同，来源没有
    日期时从0算起）；写日期时间时直接与写出的日期时间比。origin为activity时（分析配置，第35小节）改为从包含这一帧的那次活动或片段的开始
    算起，两者都用分析里的时间。origin为range时（第10小节）改为从这条改写的每个时间段的开始算起：帧的写出时刻
    减它所在时间段的起点对应的写出时刻，两者都是精确的纳秒数。一帧在不在时间段里由调用方给的时间判断（与别的改写相同），报文文件工具给的是
    文件里记录的精确时刻，恰在起点的帧因此算在段里（BUG-RANGE-001）。
取值的规则（第4小节）: 表的范围是从第一个点到最后一个点，两端都含。范围以外outside为keep时不改，为hold时表前用第一个有值的点、
    表后用最后一个点。范围以内看时刻不晚于这一帧的最后一个点（同一时刻有两个点时取后一个）：是空点就不改；否则connect为previous时
    取它的值，为linear时与后面紧邻的有值的点连直线，为smooth时与后面紧邻的有值的点连平滑曲线。
重复（第10小节）: 写了repeat时，从第一个点的时刻起每period放一遍；一遍里过了最后一个点以后保持它的值，每一遍各自连接、不跨遍连。
    重复N遍时表的范围到第一个点＋N×period为止，恰好在末端的帧取最后一个点的值；forever没有表后。做法是把帧的时刻先换到第一遍里再查表。
平滑曲线（第7小节）: 空点与同一时刻的两个点把表分成几段，每段里三个点以上时用保形分段三次（Fritsch–Carlson，与SciPy的PchipInterpolator同一组
    公式），两个点时就是直线。曲线经过每个点，相邻两点之间的值不超出这两个点的值，所以越界的处理与直线相同。
取整（第3小节）: 时刻、值、系数、偏移都按十进制写法化成有理数，两点之间的值先精确算出原始码再取最近的整数，恰好半格取偶数。直线整批
    用整数计算（放得进int64时用int64，否则用Python整数）；平滑曲线先用浮点数整批算，离半格近得分不清的帧再按有理数重算。两种都与
    逐点用分数计算的结果逐帧相同，不受二进制小数误差影响。
越界: 码要落在DBC最小、最大值对应的码之间（DBC没写范围和位段只看位数），两点之间算出来的码也不能落在DBC取值表标为无效的码上；点本身
    写在无效的码上是允许的。overflow为error时，点越界在检查配置时报错，运行中算出的越界使整次写出失败；为clamp时取离算出的值
    最近的允许的码（一样近取较小的），计入clamped。
字节串（CAN-TOOLS-04/B3）: 位版式的is_bytes为True时，每个点是一串字节（ValuePoints.strings为True，文字放在labels里），原样放进帧里，只能保持；
    没有取整、范围与饱和，摘要里列出写入过的几个值。
IEEE浮点信号: 不取整，写最近的单精度或双精度浮点数；范围按DBC的最小、最大值与浮点数能表示的范围。
相加相乘（CAN-TOOLS-04/C2）: 写了apply: add或multiply时，表里的值先不换成码，取到以后以分数的形式（fractions）交给results.frame_edit_apply的
    Change，与帧里的原值合成新的码；找点、表以外、空点、重复的规则不变。
共用: 时刻换算（frame_moments）、越界处理（fit_codes、fit_floats、overflow_text）、放位（place_codes）、写入值的范围（WrittenValues）也供内置波形
    （results.frame_edit_wave）与相加相乘使用。
约束: origin的range只在转换配置里有，activity只在分析配置里有（由frame_edit.read_edits核对）；不读报文文件；不改不属于目标信号的任何一位。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[BitFieldError](chronaxis.sources.bit_fields.md#api-BitFieldError)、[Change](chronaxis.results.frame_edit_apply.md#api-Change)、[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)

## 对象导航

|对象|用途|
|---|---|
|[`TableColumn`](#api-TableColumn)|取值文件里取用的一列（CAN-TOOLS-04/A4），报错与说明里写它在哪里。|
|[`TableColumn.place`](#api-TableColumn-place)|第index个点在哪个文件的第几行。|
|[`ValuePoints`](#api-ValuePoints)|一条改写的取值表，检查过写法，还没有换成原始码；来自配置里的points，或取值文件的一列。|
|[`ValuePoints.numeric`](#api-ValuePoints-numeric)|有没有写成数的点。|
|[`ValuePoints.ram_bytes`](#api-ValuePoints-ram_bytes)|换成码以后约占多少内存，计入内存额度用。|
|[`ValuePoints.value_text`](#api-ValuePoints-value_text)|第index个点写的数。|
|[`ValuePoints.error`](#api-ValuePoints-error)|第index个点有问题时的报错：来自points时位置写到这个点，来自取值文件时在说明前面写出文件、行与列。|
|[`ValuePoints.text`](#api-ValuePoints-text)|写一句取值来源的说明（摘要与转换记录用）。|
|[`ValuePoints.moments`](#api-ValuePoints-moments)|把各帧的时间换成表里的口径。|
|[`ValuePoints.fold`](#api-ValuePoints-fold)|重复时把各帧的时刻换到第一遍里，之后照只有一遍的表取值；没写repeat时原样返回。|
|[`frame_moments`](#api-frame_moments)|把各帧的时间换成取值用的时刻，取值表与波形共用。|
|[`point_bytes`](#api-point_bytes)|取值表的一个点按多少字节计入内存额度。|
|[`label_bytes`](#api-label_bytes)|取值表用到的文字约占多少内存，计入内存额度用；字节串的点可以各不相同，要算进去。|
|[`_time_text`](#api-_time_text)|把表里口径的一个时刻写成文字。|
|[`_is_number`](#api-_is_number)|判断一个配置值是不是有限的数（True、False不算）。|
|[`read_points`](#api-read_points)|核对一条改写里的points与它的选项（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。|
|[`texts_not_joined`](#api-texts_not_joined)|值里有文字却写了直线或平滑曲线时的报错。|
|[`whole_numbers`](#api-whole_numbers)|把Python整数排成数组：都放得进int64时用int64，否则保持Python整数。|
|[`read_options`](#api-read_options)|核对取值表的connect、outside、overflow、origin（points与table共用；wave只用后两项）。|
|[`read_repeat`](#api-read_repeat)|核对repeat与period（points与table共用）。|
|[`_length`](#api-_length)|把写成秒数或带单位时长的一项换成整数纳秒。|
|[`_moment`](#api-_moment)|把一个点的时刻换成整数纳秒。|
|[`_check_order`](#api-_check_order)|核对一个点的时刻不早于前一个点，而且同一时刻最多两个点。|
|[`_Limits`](#api-_Limits)|一个信号能写哪些码：范围、取值表标为无效的码，以及越界时最近的允许的码。|
|[`_Limits.__init__`](#api-_Limits-__init__)|由位数、DBC范围与取值表算出允许的码。|
|[`_Limits.writable`](#api-_Limits-writable)|判断取值表的点取整后的码能不能照写（不用饱和、不报错）。|
|[`_Limits.nearest`](#api-_Limits-nearest)|离一个算出的码最近的允许的码（一样近时取较小的）。|
|[`_Limits.problem`](#api-_Limits-problem)|说明一个算出的码为什么不能写。|
|[`_within`](#api-_within)|各个码在不在给定的几段里。|
|[`_largest`](#api-_largest)|数组里绝对值最大的数的绝对值。|
|[`_nearest_whole`](#api-_nearest_whole)|把一组分数取成最近的整数，恰好半格取偶数。|
|[`_exact_code`](#api-_exact_code)|把物理值换成没有取整的原始码。|
|[`_physical`](#api-_physical)|把原始码换成精确的物理值。|
|[`_plain`](#api-_plain)|把一个数写成最短的小数，整数值不带小数点。|
|[`_short`](#api-_short)|把一个算出来的数写成给人看的短写法：最多6位小数，去掉末尾的0；绝对值不到0.001时写6位有效数字。|
|[`_value_text`](#api-_value_text)|写出一个写入的值：取值表里有的码写文字与码，其余写物理值与单位。|
|[`_nearest_float`](#api-_nearest_float)|离一个有理数最近的单精度或双精度浮点数（一样近时取尾数为偶数的）。|
|[`_quote_hint`](#api-_quote_hint)|点的值是码（values: raw，或没配系数、偏移的位段）、位置有符号，而这个数比最大码大、又放得进这些位时，多半是没加引号的十六进制数：|
|[`_check_clamp`](#api-_check_clamp)|overflow为clamp时，核对至少有一个可写的码。|
|[`encode_points`](#api-encode_points)|把取值表的每个点换成一种位版式上的原始码，并核对范围。|
|[`_encode_change`](#api-_encode_change)|取值表的值与原值相加或相乘（CAN-TOOLS-04/C2）：各点保持物理值，写成同一个分母的分数。|
|[`_encode_bytes`](#api-_encode_bytes)|把取值表的每个点换成一串字节（CAN-TOOLS-04/B3）。|
|[`_code_fractions`](#api-_code_fractions)|把取值表的每个点换成没有取整的码，写成同一个分母的分数。|
|[`_Lines`](#api-_Lines)|相邻两点连直线：某一时刻的码＝(p0×S＋(p1－p0)×dt)÷(q×S)，p为分子，q为公分母，S为两点相隔的纳秒数，dt为离前一个点的纳秒数。|
|[`_Lines.__init__`](#api-_Lines-__init__)|算出各段的时长，并定下用int64还是Python整数计算。|
|[`_Lines.exact`](#api-_Lines-exact)|某一时刻没有取整的码。|
|[`_Lines.codes`](#api-_Lines-codes)|整批算出各帧取整后的码。|
|[`_Lines.fractions`](#api-_Lines-fractions)|整批算出各帧没有取整的码，写成分数。|
|[`_Curves`](#api-_Curves)|相邻两点之间连保形分段三次曲线（CAN-TOOLS-04/A2）。|
|[`_Curves.__init__`](#api-_Curves-__init__)|把表按连着的点分成几段，算出各点的斜率，备好每两点之间的系数。|
|[`_Curves.exact`](#api-_Curves-exact)|某一时刻没有取整的码。|
|[`_Curves.codes`](#api-_Curves-codes)|整批算出各帧取整后的码：先用浮点数，离半格近得分不清的帧再按有理数重算。|
|[`_Curves.fractions`](#api-_Curves-fractions)|整批算出各帧没有取整的码，写成分数；全程用Python整数，算式与exact相同。|
|[`_slopes`](#api-_slopes)|一段里各点的斜率（保形分段三次，Fritsch–Carlson）。|
|[`_end_slope`](#api-_end_slope)|一段里第一个点或最后一个点的斜率。|
|[`PointsEdit`](#api-PointsEdit)|一条按表取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批取值、写进数据字节，不再查DBC。|
|[`PointsEdit.__init__`](#api-PointsEdit-__init__)|备好写出时要用的数组。|
|[`PointsEdit.source`](#api-PointsEdit-source)|取值来源，与WaveEdit.source同名，供FrameEditSet共用。|
|[`PointsEdit.text`](#api-PointsEdit-text)|写一句取值来源与所占的位。|
|[`PointsEdit.apply_rows`](#api-PointsEdit-apply_rows)|给一组帧各取一个值，写进它们的数据字节（原位改block），累计计数。|
|[`PointsEdit._fractions`](#api-PointsEdit-_fractions)|相加、相乘时各帧取到的物理值，写成分数。|
|[`PointsEdit._middle`](#api-PointsEdit-_middle)|算出落在连着的两点中间的各帧写入的码，越界的按overflow处理。|
|[`PointsEdit._middle.exact`](#api-PointsEdit-_middle-exact)|第row帧没有取整的码。|
|[`PointsEdit._place`](#api-PointsEdit-_place)|把各帧的码按位写进数据字节（原位改block）；字节串按序号取出那一串，整段换掉。|
|[`fit_codes`](#api-fit_codes)|核对算出来的码能不能写，不能写的按overflow处理；取值表与波形共用。|
|[`fit_floats`](#api-fit_floats)|IEEE浮点信号写入的值：取最近的单精度或双精度浮点数，不取整；越界的按overflow处理。取值表、波形与相加相乘共用。|
|[`overflow_text`](#api-overflow_text)|运行中算出的值不能写时的报错。|
|[`place_codes`](#api-place_codes)|把各帧的码按位写进数据字节（原位改block）。|
|[`_placement`](#api-_placement)|一条改写在一种位版式上写在哪里，取值表、波形与相加相乘共用。|
|[`_parts`](#api-_parts)|信号占的各个字节，以及每个字节里的几位是码的哪几位。|
|[`WrittenValues`](#api-WrittenValues)|一条改写写入过的值：最小、最大与最大取整误差；取值表与波形共用。|
|[`WrittenValues.__init__`](#api-WrittenValues-__init__)|还没写过任何值。|
|[`WrittenValues.note`](#api-WrittenValues-note)|记下一批写入的码。|
|[`WrittenValues.record`](#api-WrittenValues-record)|写成记录里的两项。|
|[`PointsStats`](#api-PointsStats)|一条按表取值的改写在写出时的计数（EditStats之外的几项）。|
|[`PointsStats.__init__`](#api-PointsStats-__init__)|建立全为0的计数。|
|[`PointsStats.note`](#api-PointsStats-note)|记下一批写入的码的最小、最大值与最大取整误差；字节串只记写入过哪几串。|
|[`PointsStats.record`](#api-PointsStats-record)|写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
from math import ceil, floor, gcd, isfinite, lcm
from ..planning.checks import PlanValidationError
from ..sources.bit_fields import BitFieldError, bytes_text, looks_like_bytes
from .frame_edit import MAX_BYTES, _check_editable, _code_range, _label_code, _selectors, _shown_name
from .frame_edit_codes import is_code_text
```

</details>

<a id="api-TableColumn"></a>
## `TableColumn`

取值文件里取用的一列（CAN-TOOLS-04/A4），报错与说明里写它在哪里。

```python
class TableColumn
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`header`|str|是|无|数值列的表头全文。|
|`files`|tuple|是|无|这一列的行依次来自哪些文件：((文件名, 行数), ...)；数据从每个文件的第2行开始，第1行是表头。|

源码：[`src/chronaxis/results/frame_edit_points.py:72`](../../../src/chronaxis/results/frame_edit_points.py#L72)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TableColumn-place"></a>
### `TableColumn.place`

第index个点在哪个文件的第几行。

```python
TableColumn.place(index: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。点的下标（几个文件首尾相接，从0起）。|

#### 返回说明

英文，例如'vehicle_edit.csv, row 5, column PackVoltage(1,BMS_Status,accept.dbc)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:78`](../../../src/chronaxis/results/frame_edit_points.py#L78)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints"></a>
## `ValuePoints`

一条改写的取值表，检查过写法，还没有换成原始码；来自配置里的points，或取值文件的一列。

不变量: times不减，同一时刻最多两个点；各数组等长（n个点）；值里有文字时connect为previous。来自points时至少有一个点有值；
来自取值文件时可以一个点也没有，或全是空点（这一列一帧也不改）。
第i个点的值: blank[i]为True时是空点；marks[i]不小于0时是文字labels[marks[i]]；否则是物理值numbers[i]÷10的digits次方，恰好等于写的十进制数。

```python
class ValuePoints
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`where`|str|是|无|points或table在配置里的位置，例如'$.outputs.can_frames.edits[0].points'。|
|`times`|np.ndarray|是|无|各点的时刻，int64纳秒：dated为False时从秒数的起点算起，为True时是不带时区的当地日期时间（自1970-01-01零点）。|
|`numbers`|np.ndarray|是|无|各点的数乘以10的digits次方，int64；放不进int64时为Python整数。空点与文字为0。|
|`digits`|int|是|无|numbers里的数有几位小数，全部点相同。|
|`blank`|np.ndarray|是|无|是不是空点，bool。|
|`marks`|np.ndarray|是|无|各点的文字是labels里的第几个，int64；不是文字的为-1。|
|`labels`|tuple|是|无|用到的取值表文字（strings为True时是写成文字的字节串），各写一次。|
|`connect`|str|是|无|点之间怎么连：'previous'保持到下一个点，'linear'相邻两点连直线，'smooth'平滑曲线（保形分段三次）。|
|`outside`|str|是|无|表以外怎么办：'keep'不改，'hold'保持两端的值。|
|`overflow`|str|是|无|越界怎么办：'error'报错，'clamp'取最近的允许的码。|
|`dated`|bool|是|无|True表示时刻写的是日期时间，False表示写的是秒数或时长。|
|`origin`|str|否|'file'|时刻从哪里算起：'file'这次写出的日期行，'range'这条改写的每个时间段的开始，'activity'每次活动或片段的开始。|
|`repeat`|int &#124; str &#124; None|否|None|放几遍：正整数，或'forever'一直重复；None为没写（只有一遍，到最后一个点为止）。|
|`period_ns`|int &#124; None|否|None|一遍的时长（纳秒），不小于首末两点的跨度；没写repeat时为None。|
|`column`|[TableColumn](chronaxis.results.frame_edit_points.md#api-TableColumn) &#124; None|否|None|来自取值文件的哪一列；来自配置里的points时为None。|
|`held`|bool|否|False|True表示配置写了linear或smooth，但这一列里有文字，所以改按保持（只有取值文件的列会这样）。|
|`strings`|bool|否|False|True表示写进一段字节（位版式的is_bytes），labels里是字节串，不是取值表文字（CAN-TOOLS-04/B3）。|

源码：[`src/chronaxis/results/frame_edit_points.py:89`](../../../src/chronaxis/results/frame_edit_points.py#L89)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-numeric"></a>
### `ValuePoints.numeric`

有没有写成数的点。

```python
ValuePoints.numeric: bool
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

源码：[`src/chronaxis/results/frame_edit_points.py:116`](../../../src/chronaxis/results/frame_edit_points.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-ram_bytes"></a>
### `ValuePoints.ram_bytes`

换成码以后约占多少内存，计入内存额度用。

```python
ValuePoints.ram_bytes: int
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

字节数。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_points.py:121`](../../../src/chronaxis/results/frame_edit_points.py#L121)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-value_text"></a>
### `ValuePoints.value_text`

第index个点写的数。

```python
ValuePoints.value_text(index: int) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。点的下标，这个点要是数。|

#### 返回说明

例如'7000'、'400.05'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:125`](../../../src/chronaxis/results/frame_edit_points.py#L125)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-error"></a>
### `ValuePoints.error`

第index个点有问题时的报错：来自points时位置写到这个点，来自取值文件时在说明前面写出文件、行与列。

```python
ValuePoints.error(index: int, message: str, hint: 'str | None'=None) -> PlanValidationError
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。点的下标；message (str): 说明；hint (str &#124; None): 改法。|
|`message`|str|是|无|位置或关键字。message (str): 说明|
|`hint`|str &#124; None|否|None|位置或关键字。hint (str &#124; None): 改法。|

#### 返回说明

PlanValidationError（由调用方抛出）。

#### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/results/frame_edit_points.py:129`](../../../src/chronaxis/results/frame_edit_points.py#L129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-text"></a>
### `ValuePoints.text`

写一句取值来源的说明（摘要与转换记录用）。

```python
ValuePoints.text() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

英文，例如'set from 2 points (1 s to 3 s, straight lines between points, frames outside the table unchanged)'；来自取值文件时为'set from 2 points of table column PackVoltage(1,BMS_Status,accept.dbc) (1 s to 3 s, ...)'。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:138`](../../../src/chronaxis/results/frame_edit_points.py#L138)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-moments"></a>
### `ValuePoints.moments`

把各帧的时间换成表里的口径。

```python
ValuePoints.moments(analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。各帧判断时间段用的时间（报文文件工具里是精确的），int64纳秒，形状(N,)；只用来判断在哪个时间段里。|
|`output_ns`|np.ndarray|是|无|位置或关键字。各帧的写出时刻，int64纳秒，形状(N,)。|
|`origin_ns`|int|是|无|位置或关键字。秒数的起点（这次写出的日期行，来源没有日期时为0）。|
|`begins`|np.ndarray &#124; None|是|无|位置或关键字。各帧所在的那一段从哪里开始，int64纳秒，形状(N,)：origin为range时是写出时刻，为activity时是分析时间， 不在任何一段里的帧没有意义（这种帧不会被改）；origin为file时为None。|

#### 返回说明

int64数组，形状(N,)。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:162`](../../../src/chronaxis/results/frame_edit_points.py#L162)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ValuePoints-fold"></a>
### `ValuePoints.fold`

重复时把各帧的时刻换到第一遍里，之后照只有一遍的表取值；没写repeat时原样返回。

```python
ValuePoints.fold(moments: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`moments`|np.ndarray|是|无|位置或关键字。各帧的时刻（表里的口径），int64纳秒。|

#### 返回说明

int64数组，与moments等长：早于第一个点的、晚于全部各遍的不变（仍在表以外）；一遍里过了最后一个点的，与恰好在全部各遍末端的，换成最后一个点的时刻（取它的值）。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:175`](../../../src/chronaxis/results/frame_edit_points.py#L175)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-frame_moments"></a>
## `frame_moments`

把各帧的时间换成取值用的时刻，取值表与波形共用。

```python
frame_moments(origin: str, dated: bool, analysis_ns: np.ndarray, output_ns: np.ndarray, origin_ns: int, begins: 'np.ndarray | None') -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`origin`|str|是|无|位置或关键字。'file'从这次写出的日期行算起，'range'从这条改写的每个时间段的开始算起，'activity'从每次活动或片段的开始算起；|
|`dated`|bool|是|无|位置或关键字。时刻是不是日期时间；|
|`analysis_ns`|np.ndarray|是|无|位置或关键字。各帧判断时间段用的时间，int64纳秒，形状(N,)；output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)；|
|`output_ns`|np.ndarray|是|无|位置或关键字。output_ns (np.ndarray): 各帧的写出时刻，int64纳秒，形状(N,)|
|`origin_ns`|int|是|无|位置或关键字。秒数的起点（这次写出的日期行，来源没有日期时为0）；begins (np.ndarray &#124; None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None；四项的细则见ValuePoints.moments。|
|`begins`|np.ndarray &#124; None|是|无|位置或关键字。begins (np.ndarray &#124; None): 各帧所在那一段的开始，int64纳秒，形状(N,)，origin为file时为None|

### 返回说明

见ValuePoints.moments。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:194`](../../../src/chronaxis/results/frame_edit_points.py#L194)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-point_bytes"></a>
## `point_bytes`

取值表的一个点按多少字节计入内存额度。

```python
point_bytes(connect: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`connect`|str|是|无|位置或关键字。点之间怎么连，平滑曲线另存每两点之间的系数。|

### 返回说明

int。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_points.py:211`](../../../src/chronaxis/results/frame_edit_points.py#L211)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-label_bytes"></a>
## `label_bytes`

取值表用到的文字约占多少内存，计入内存额度用；字节串的点可以各不相同，要算进去。

```python
label_bytes(labels: 'Iterable[str]') -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`labels`|Iterable[str]|是|无|位置或关键字。文字，各写一次。|

### 返回说明

字节数：每段文字的字符（连同换成的字节）与对象、字典项的开销。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_points.py:216`](../../../src/chronaxis/results/frame_edit_points.py#L216)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_time_text"></a>
## `_time_text`

把表里口径的一个时刻写成文字。

```python
_time_text(value_ns: int, dated: bool) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int|是|无|位置或关键字。时刻（纳秒，口径见ValuePoints.times）；dated (bool): 是不是日期时间。|
|`dated`|bool|是|无|位置或关键字。dated (bool): 是不是日期时间。|

### 返回说明

英文，例如'0.25 s'、'2026-07-03 15:59:07'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:224`](../../../src/chronaxis/results/frame_edit_points.py#L224)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_is_number"></a>
## `_is_number`

判断一个配置值是不是有限的数（True、False不算）。

```python
_is_number(value: object) -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里的值。|

### 返回说明

bool。

### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/results/frame_edit_points.py:234`](../../../src/chronaxis/results/frame_edit_points.py#L234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_points"></a>
## `read_points`

核对一条改写里的points与它的选项（不看DBC，也不读报文文件；origin为range时要有ranges由调用方核对）。

```python
read_points(item: dict, path: str) -> ValuePoints
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写，含points。|
|`path`|str|是|无|位置或关键字。这一条改写在配置里的位置，例如'$.outputs.can_frames.edits[0]'。|

### 返回说明

ValuePoints。

### 异常说明

PlanValidationError为points不是非空列表、某一项不是[时刻, 值]、时刻看不懂或不是整数纳秒、秒数与日期时间混写、时刻倒退、同一时刻多于两个点、值的类型不对、全是空点、选项的值不认识、有文字的值却写了linear或smooth、origin为range却写了日期时间，或repeat、period写法不对（见read_repeat）。

返回类型：[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)。

源码：[`src/chronaxis/results/frame_edit_points.py:239`](../../../src/chronaxis/results/frame_edit_points.py#L239)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-texts_not_joined"></a>
## `texts_not_joined`

值里有文字却写了直线或平滑曲线时的报错。

```python
texts_not_joined(path: str, connect: str, texts: tuple) -> PlanValidationError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|str|是|无|位置或关键字。这一条改写在配置里的位置；connect (str): 'linear'或'smooth'；texts (tuple): 值里的文字。|
|`connect`|str|是|无|位置或关键字。connect (str): 'linear'或'smooth'|
|`texts`|tuple|是|无|位置或关键字。texts (tuple): 值里的文字。|

### 返回说明

PlanValidationError（由调用方抛出）。

### 异常说明

无。

返回类型：[PlanValidationError](chronaxis.planning.checks.md#api-PlanValidationError)。

源码：[`src/chronaxis/results/frame_edit_points.py:297`](../../../src/chronaxis/results/frame_edit_points.py#L297)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-whole_numbers"></a>
## `whole_numbers`

把Python整数排成数组：都放得进int64时用int64，否则保持Python整数。

```python
whole_numbers(values: list) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|list|是|无|位置或关键字。整数。|

### 返回说明

数组，与values等长。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:308`](../../../src/chronaxis/results/frame_edit_points.py#L308)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_options"></a>
## `read_options`

核对取值表的connect、outside、overflow、origin（points与table共用；wave只用后两项）。

```python
read_options(item: dict, path: str) -> dict
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写；path (str): 它在配置里的位置。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置。|

### 返回说明

{'connect', 'outside', 'overflow', 'origin'}各自的值，没写的为省略时的值。

### 异常说明

PlanValidationError为写了不认识的值（origin在哪种配置里能写哪个，已由frame_edit.read_edits核对）。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_points.py:313`](../../../src/chronaxis/results/frame_edit_points.py#L313)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-read_repeat"></a>
## `read_repeat`

核对repeat与period（points与table共用）。

```python
read_repeat(item: dict, path: str, span: 'int | None') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。这一条改写；path (str): 它在配置里的位置；span (int &#124; None): 首末两点相隔的纳秒数；取值文件的一列一行也没有时为None， 这时只核对写法，按没写repeat处理。|
|`path`|str|是|无|位置或关键字。path (str): 它在配置里的位置|
|`span`|int &#124; None|是|无|位置或关键字。span (int &#124; None): 首末两点相隔的纳秒数|

### 返回说明

(遍数、'forever'或None, 一遍的纳秒数或None)；没写repeat时两项都是None。

### 异常说明

PlanValidationError为没写repeat却写了period、repeat不是'forever'或正整数、period看不懂或不是正的整数纳秒、period比首末两点的跨度短，或表只有一个时刻而没写period。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:328`](../../../src/chronaxis/results/frame_edit_points.py#L328)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_length"></a>
## `_length`

把写成秒数或带单位时长的一项换成整数纳秒。

```python
_length(value: object, where: str, what: str, hint: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里写的值；where (str): 它在配置里的位置；what (str): 报错里怎样称呼它，例如'the time of point 2'、'period'；hint (str): 看不懂时的改法。|
|`where`|str|是|无|位置或关键字。where (str): 它在配置里的位置|
|`what`|str|是|无|位置或关键字。what (str): 报错里怎样称呼它，例如'the time of point 2'、'period'|
|`hint`|str|是|无|位置或关键字。hint (str): 看不懂时的改法。|

### 返回说明

纳秒；数可以是负的，时长文字不可以。

### 异常说明

PlanValidationError为类型不对、看不懂、不是整数纳秒，或超出int64纳秒能表示的范围。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_points.py:363`](../../../src/chronaxis/results/frame_edit_points.py#L363)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_moment"></a>
## `_moment`

把一个点的时刻换成整数纳秒。

```python
_moment(value: object, where: str, number: int) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。配置里写的时刻：数（秒）、带单位的时长文字，或日期时间文字；where (str): 这个点在配置里的位置；number (int): 第几个点（从1起）。|
|`where`|str|是|无|位置或关键字。where (str): 这个点在配置里的位置|
|`number`|int|是|无|位置或关键字。number (int): 第几个点（从1起）。|

### 返回说明

(纳秒, 是不是日期时间)。日期时间为不带时区的当地时间（自1970-01-01零点），其余从秒数的起点算起；数可以是负的，时长不可以。

### 异常说明

PlanValidationError为类型不对、看不懂、只写了时刻没写日期、写了时区、不是整数纳秒，或超出int64纳秒能表示的范围。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:393`](../../../src/chronaxis/results/frame_edit_points.py#L393)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_order"></a>
## `_check_order`

核对一个点的时刻不早于前一个点，而且同一时刻最多两个点。

```python
_check_order(times: list, time_ns: int, where: str, dated: bool) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|list|是|无|位置或关键字。前面各点的时刻（纳秒）；time_ns (int): 这个点的时刻；where (str): 这个点在配置里的位置；dated (bool): 时刻是不是日期时间。|
|`time_ns`|int|是|无|位置或关键字。time_ns (int): 这个点的时刻|
|`where`|str|是|无|位置或关键字。where (str): 这个点在配置里的位置|
|`dated`|bool|是|无|位置或关键字。dated (bool): 时刻是不是日期时间。|

### 返回说明

None。

### 异常说明

PlanValidationError为时刻倒退，或同一时刻写了第三个点。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:415`](../../../src/chronaxis/results/frame_edit_points.py#L415)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Limits"></a>
## `_Limits`

一个信号能写哪些码：范围、取值表标为无效的码，以及越界时最近的允许的码。

不变量: 整数信号的low、high是整数，spans为[low, high]去掉无效码以后的各段（含两端，从小到大）；IEEE浮点信号的low、high是
Fraction，spans只有这一段，没有无效码。

```python
_Limits(layout: 'SignalLayout') -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'low', 'high', 'invalid', 'spans')|允许的码的各段((起, 止), ...)，含两端，从小到大。|

源码：[`src/chronaxis/results/frame_edit_points.py:432`](../../../src/chronaxis/results/frame_edit_points.py#L432)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Limits-__init__"></a>
### `_Limits.__init__`

由位数、DBC范围与取值表算出允许的码。

```python
_Limits.__init__(layout: 'SignalLayout') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

#### 返回说明

None。

#### 异常说明

无。做法: DBC的最小、最大值换到码（可以不是整数，整数信号往里取整），再与位数能放下的范围取交集；系数为负时两端对调。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:445`](../../../src/chronaxis/results/frame_edit_points.py#L445)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Limits-writable"></a>
### `_Limits.writable`

判断取值表的点取整后的码能不能照写（不用饱和、不报错）。

```python
_Limits.writable(codes: np.ndarray) -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`codes`|np.ndarray|是|无|位置或关键字。整数码，int64或Python整数。|

#### 返回说明

bool数组，与codes等长。

#### 异常说明

无。规则: 在DBC范围里就能写；取值表标为无效的码也能写（用户明确写的），DBC范围不含这个码时同样照写。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:476`](../../../src/chronaxis/results/frame_edit_points.py#L476)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Limits-nearest"></a>
### `_Limits.nearest`

离一个算出的码最近的允许的码（一样近时取较小的）。

```python
_Limits.nearest(exact: Fraction) -> 'int | Fraction'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exact`|Fraction|是|无|位置或关键字。算出的码（没有取整），取整以后不在允许的码里（浮点信号为超出范围的值）。|

#### 返回说明

允许的码；浮点信号为范围的一端（Fraction）。

#### 异常说明

无（调用方已核对spans不为空）。

返回类型：int &#124; Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:484`](../../../src/chronaxis/results/frame_edit_points.py#L484)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Limits-problem"></a>
### `_Limits.problem`

说明一个算出的码为什么不能写。

```python
_Limits.problem(exact: Fraction) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exact`|Fraction|是|无|位置或关键字。算出的码（没有取整）。|

#### 返回说明

英文，接在值的后面，例如'is outside the DBC range of PackVoltage, 0 to 6553.5'。

#### 异常说明

无。说哪个范围: 超出的那一端由DBC的最小或最大值定下时写DBC里的最小、最大值（没写的那一端写这个信号放得下的值），由位数定下时写这个信号放得下的范围。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:493`](../../../src/chronaxis/results/frame_edit_points.py#L493)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_within"></a>
## `_within`

各个码在不在给定的几段里。

```python
_within(codes: np.ndarray, spans: tuple) -> np.ndarray
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`codes`|np.ndarray|是|无|位置或关键字。整数码，int64或Python整数；spans (tuple): ((起, 止), ...)，含两端。|
|`spans`|tuple|是|无|位置或关键字。spans (tuple): ((起, 止), ...)，含两端。|

### 返回说明

bool数组，与codes等长。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:516`](../../../src/chronaxis/results/frame_edit_points.py#L516)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_largest"></a>
## `_largest`

数组里绝对值最大的数的绝对值。

```python
_largest(values: np.ndarray) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。整数数组。|

### 返回说明

int；空数组为0。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/frame_edit_points.py:528`](../../../src/chronaxis/results/frame_edit_points.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_nearest_whole"></a>
## `_nearest_whole`

把一组分数取成最近的整数，恰好半格取偶数。

```python
_nearest_whole(numerators: np.ndarray, denominators: 'np.ndarray | int') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`numerators`|np.ndarray|是|无|位置或关键字。分子，int64或Python整数；denominators (np.ndarray &#124; int): 分母，正整数（一个数，或与numerators等长）。用int64时 由调用方保证各步放得进：分子、分母的绝对值之和的4倍小于2的63次方。|
|`denominators`|np.ndarray &#124; int|是|无|位置或关键字。denominators (np.ndarray &#124; int): 分母，正整数（一个数，或与numerators等长）。用int64时     由调用方保证各步放得进：分子、分母的绝对值之和的4倍小于2的63次方。|

### 返回说明

(整数，类型同numerators；取整误差，float64)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:533`](../../../src/chronaxis/results/frame_edit_points.py#L533)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_exact_code"></a>
## `_exact_code`

把物理值换成没有取整的原始码。

```python
_exact_code(layout: 'SignalLayout', value: 'int | float') -> Fraction
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；value (int &#124; float): 物理值，按十进制写法化成分数。|
|`value`|int &#124; float|是|无|位置或关键字。value (int &#124; float): 物理值，按十进制写法化成分数。|

### 返回说明

Fraction。

### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:547`](../../../src/chronaxis/results/frame_edit_points.py#L547)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_physical"></a>
## `_physical`

把原始码换成精确的物理值。

```python
_physical(layout: 'SignalLayout', code: 'int | float | Fraction') -> Fraction
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int &#124; float &#124; Fraction): 原始码。|
|`code`|int &#124; float &#124; Fraction|是|无|位置或关键字。code (int &#124; float &#124; Fraction): 原始码。|

### 返回说明

Fraction。

### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:553`](../../../src/chronaxis/results/frame_edit_points.py#L553)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_plain"></a>
## `_plain`

把一个数写成最短的小数，整数值不带小数点。

```python
_plain(value: Fraction) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|Fraction|是|无|位置或关键字。数。|

### 返回说明

例如'350'、'400.1'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:558`](../../../src/chronaxis/results/frame_edit_points.py#L558)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_short"></a>
## `_short`

把一个算出来的数写成给人看的短写法：最多6位小数，去掉末尾的0；绝对值不到0.001时写6位有效数字。

```python
_short(value: Fraction) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|Fraction|是|无|位置或关键字。数。|

### 返回说明

例如'14.666667'、'3609.375'、'350'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:563`](../../../src/chronaxis/results/frame_edit_points.py#L563)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_value_text"></a>
## `_value_text`

写出一个写入的值：取值表里有的码写文字与码，其余写物理值与单位。

```python
_value_text(layout: 'SignalLayout', code: 'int | float') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；code (int &#124; float): 原始码。|
|`code`|int &#124; float|是|无|位置或关键字。code (int &#124; float): 原始码。|

### 返回说明

英文，例如'Charging (code 1)'、'350 V'；写了values: raw的整数位置为'code 4000'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:573`](../../../src/chronaxis/results/frame_edit_points.py#L573)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_nearest_float"></a>
## `_nearest_float`

离一个有理数最近的单精度或双精度浮点数（一样近时取尾数为偶数的）。

```python
_nearest_float(exact: Fraction, length: int) -> float
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`exact`|Fraction|是|无|位置或关键字。要写入的值，绝对值不超过这种浮点数的最大有限值；length (int): 32为单精度，64为双精度。|
|`length`|int|是|无|位置或关键字。length (int): 32为单精度，64为双精度。|

### 返回说明

float；length为32时恰好是一个单精度数。

### 异常说明

无。做法: 先舍入到双精度（Python的分数换浮点本身就是正确舍入）。再舍入到单精度时，如果双精度值恰在两个单精度数的正中、而精确值不在，直接舍入会选错一边，这时与精确值比较后改正。

返回类型：float。

源码：[`src/chronaxis/results/frame_edit_points.py:587`](../../../src/chronaxis/results/frame_edit_points.py#L587)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_quote_hint"></a>
## `_quote_hint`

点的值是码（values: raw，或没配系数、偏移的位段）、位置有符号，而这个数比最大码大、又放得进这些位时，多半是没加引号的十六进制数：
YAML把0xFF38读成了65336。这时给出与定值raw相同的提示（CAN-TOOLS-04/E3）。

```python
_quote_hint(layout: 'SignalLayout', exact: Fraction) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；exact (Fraction): 这个点算出的码（没有取整）。|
|`exact`|Fraction|是|无|位置或关键字。exact (Fraction): 这个点算出的码（没有取整）。|

### 返回说明

英文提示，例如"to write the bits as they look, put the code in quotes: '0xFF38' is code -200"；不是这种情形时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/results/frame_edit_points.py:606`](../../../src/chronaxis/results/frame_edit_points.py#L606)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_check_clamp"></a>
## `_check_clamp`

overflow为clamp时，核对至少有一个可写的码。

```python
_check_clamp(limits: _Limits, name: str, overflow: str, where: str) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。能写哪些码；name (str): 报错里的信号称呼；overflow (str): 'error'或'clamp'；where (str): 这一条改写在配置里的位置。|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼|
|`overflow`|str|是|无|位置或关键字。overflow (str): 'error'或'clamp'|
|`where`|str|是|无|位置或关键字。where (str): 这一条改写在配置里的位置。|

### 返回说明

None。

### 异常说明

PlanValidationError为没有可写的码。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:621`](../../../src/chronaxis/results/frame_edit_points.py#L621)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-encode_points"></a>
## `encode_points`

把取值表的每个点换成一种位版式上的原始码，并核对范围。

```python
encode_points(layout: 'SignalLayout', points: ValuePoints, where: str, message: 'str | None'=None, apply: str='set') -> 'PointsEdit'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。信号的位版式。|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。取值表。|
|`where`|str|是|无|位置或关键字。这一条改写在配置里的位置，信号不能改时报在它的field.signal下面。|
|`message`|str &#124; None|否|None|位置或关键字。信号所在的DBC报文名，只用于报错的说明；位段为None。|
|`apply`|str|否|'set'|位置或关键字。'set'替换；'add'、'multiply'与原值相加、相乘，这时点的值是加数或倍数，不换成码，也不查范围（要看原值，写出时才知道）。|

### 返回说明

PointsEdit。

### 异常说明

PlanValidationError为多路选择信号、文字不在取值表里（列出表里的文字）、位段或没有取值表的信号写了文字，overflow为error时点的值越界，或overflow为clamp时没有可写的码；字节串位置的点见_encode_bytes。点本身的规则: 数按最近的码取整（不要求恰好）；文字换成取值表里它的码，不按DBC范围检查（与value写文字相同）。

返回类型：[PointsEdit](chronaxis.results.frame_edit_points.md#api-PointsEdit)。

源码：[`src/chronaxis/results/frame_edit_points.py:631`](../../../src/chronaxis/results/frame_edit_points.py#L631)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_encode_change"></a>
## `_encode_change`

取值表的值与原值相加或相乘（CAN-TOOLS-04/C2）：各点保持物理值，写成同一个分母的分数。

```python
_encode_change(layout: 'SignalLayout', points: ValuePoints, limits: _Limits, name: str, apply: str) -> 'PointsEdit'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；points (ValuePoints): 取值表，都是数（文字已由frame_edit_apply.check_numbers拒绝）；limits (_Limits): 能写哪些码；|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。points (ValuePoints): 取值表，都是数（文字已由frame_edit_apply.check_numbers拒绝）|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`name`|str|是|无|位置或关键字。报错里的信号称呼；apply (str): 'add'或'multiply'。|
|`apply`|str|是|无|位置或关键字。apply (str): 'add'或'multiply'。|

### 返回说明

PointsEdit，change为合成的做法。

### 异常说明

PlanValidationError为有点的值太大（报在这个点）。

返回类型：[PointsEdit](chronaxis.results.frame_edit_points.md#api-PointsEdit)。

源码：[`src/chronaxis/results/frame_edit_points.py:681`](../../../src/chronaxis/results/frame_edit_points.py#L681)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_encode_bytes"></a>
## `_encode_bytes`

把取值表的每个点换成一串字节（CAN-TOOLS-04/B3）。

```python
_encode_bytes(layout: 'SignalLayout', points: ValuePoints) -> 'PointsEdit'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式，is_bytes为True；points (ValuePoints): 取值表。|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。points (ValuePoints): 取值表。|

### 返回说明

PointsEdit，strings为用到的各串字节，各点的码是它在strings里的序号。

### 异常说明

PlanValidationError为有点写成数、不是字节串，或字节数与byte_count不符（报在第一个出错的点）。

返回类型：[PointsEdit](chronaxis.results.frame_edit_points.md#api-PointsEdit)。

源码：[`src/chronaxis/results/frame_edit_points.py:699`](../../../src/chronaxis/results/frame_edit_points.py#L699)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_code_fractions"></a>
## `_code_fractions`

把取值表的每个点换成没有取整的码，写成同一个分母的分数。

```python
_code_fractions(layout: 'SignalLayout', points: ValuePoints, name: str) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；points (ValuePoints): 取值表；name (str): 报错里的信号称呼。|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。points (ValuePoints): 取值表|
|`name`|str|是|无|位置或关键字。name (str): 报错里的信号称呼。|

### 返回说明

(分子, 分母)：分子为数组，int64；放不进时为Python整数，形状(n,)，空点为0；分母为正的Python整数。

### 异常说明

PlanValidationError为文字不在取值表里、信号没有取值表、一段文字对应几个码，或码放不下（报在这段文字第一次出现的点）。算式: 码＝(numbers÷10的digits次方－偏移)÷系数，系数与偏移按十进制写法化成分数，通分后分子是numbers的一次式，可以整批算。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:728`](../../../src/chronaxis/results/frame_edit_points.py#L728)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lines"></a>
## `_Lines`

相邻两点连直线：某一时刻的码＝(p0×S＋(p1－p0)×dt)÷(q×S)，p为分子，q为公分母，S为两点相隔的纳秒数，dt为离前一个点的纳秒数。

```python
_Lines(times: np.ndarray, numerators: np.ndarray, denominator: int) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('times', 'numerators', 'denominator', 'spans')|这个点到下一个点的纳秒数，形状(n,)，类型与numerators相同；最后一个点为0。|

源码：[`src/chronaxis/results/frame_edit_points.py:760`](../../../src/chronaxis/results/frame_edit_points.py#L760)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lines-__init__"></a>
### `_Lines.__init__`

算出各段的时长，并定下用int64还是Python整数计算。

```python
_Lines.__init__(times: np.ndarray, numerators: np.ndarray, denominator: int) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。各点的时刻，int64纳秒；numerators (np.ndarray): 各点没有取整的码乘以denominator；denominator (int): 公分母。|
|`numerators`|np.ndarray|是|无|位置或关键字。numerators (np.ndarray): 各点没有取整的码乘以denominator|
|`denominator`|int|是|无|位置或关键字。numerators (np.ndarray): 各点没有取整的码乘以denominator；denominator (int): 公分母。|

#### 返回说明

None。

#### 异常说明

无。放得进int64的条件: 算式各步与取整时用到的数，绝对值都不超过4×(最大的|p|＋q)×最大的S。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:768`](../../../src/chronaxis/results/frame_edit_points.py#L768)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lines-exact"></a>
### `_Lines.exact`

某一时刻没有取整的码。

```python
_Lines.exact(index: int, moment_ns: int) -> Fraction
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。前面那个点的下标；moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。|
|`moment_ns`|int|是|无|位置或关键字。moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。|

#### 返回说明

Fraction。

#### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:781`](../../../src/chronaxis/results/frame_edit_points.py#L781)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lines-codes"></a>
### `_Lines.codes`

整批算出各帧取整后的码。

```python
_Lines.codes(at: np.ndarray, moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。|

#### 返回说明

(码, 取整误差（码，float64）, 误差本身可能差多少（float64，直线是精确计算，都为0）)，与at等长；码为int64或Python整数，还没有核对范围。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:789`](../../../src/chronaxis/results/frame_edit_points.py#L789)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Lines-fractions"></a>
### `_Lines.fractions`

整批算出各帧没有取整的码，写成分数。

```python
_Lines.fractions(at: np.ndarray, moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。见codes。|
|`moments`|np.ndarray|是|无|位置或关键字。at (np.ndarray)、moments (np.ndarray): 见codes。|

#### 返回说明

(分子, 分母)，与at等长，int64或Python整数。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:798`](../../../src/chronaxis/results/frame_edit_points.py#L798)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Curves"></a>
## `_Curves`

相邻两点之间连保形分段三次曲线（CAN-TOOLS-04/A2）。

记S为两点相隔的纳秒数，s＝dt÷S，rise＝y1－y0，left＝S×前一个点的斜率，right＝S×后一个点的斜率，则某一时刻的码＝
y0＋rise×s²(3－2s)＋left×s(1－s)²－right×s²(1－s)，与方案第7小节的三次多项式相同，只是换了合并的办法。
整批先用浮点数算：它与精确值的差不超过约110×2的－53次方×M（M为两点的码里绝对值较大的，至少为1；推导时各步舍入按最坏相加，
并用到|left|、|right|不超过3|rise|），这里按_DOUBT×M当作分不清，留了八十倍的余量；离半格这么近的帧用整数重算，所以结果与精确计算相同。
M大到约2的39次方以上时每一帧都分不清，自然都走整数；到2的52次方以上时不再换成浮点数。

```python
_Curves(times: tuple, exact: list, joined: list) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('times', 'spans', 'whole', 'floats', 'doubt')|每一段里离半格多近就分不清（码），float64，形状(n,)；码太大、全部用整数算的为无穷大，平的而且浮点数写得准的为-1（不会分不清）。|

源码：[`src/chronaxis/results/frame_edit_points.py:806`](../../../src/chronaxis/results/frame_edit_points.py#L806)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Curves-__init__"></a>
### `_Curves.__init__`

把表按连着的点分成几段，算出各点的斜率，备好每两点之间的系数。

```python
_Curves.__init__(times: tuple, exact: list, joined: list) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|tuple|是|无|位置或关键字。各点的时刻（纳秒）；exact (list): 各点没有取整的码（Fraction，空点为None）；|
|`exact`|list|是|无|位置或关键字。exact (list): 各点没有取整的码（Fraction，空点为None）|
|`joined`|list|是|无|位置或关键字。各点到下一个点之间连不连，bool，长n。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:822`](../../../src/chronaxis/results/frame_edit_points.py#L822)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Curves-exact"></a>
### `_Curves.exact`

某一时刻没有取整的码。

```python
_Curves.exact(index: int, moment_ns: int) -> Fraction
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`index`|int|是|无|位置或关键字。前面那个点的下标；moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。|
|`moment_ns`|int|是|无|位置或关键字。moment_ns (int): 时刻（纳秒），在这个点与下一个点之间。|

#### 返回说明

Fraction。

#### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:855`](../../../src/chronaxis/results/frame_edit_points.py#L855)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Curves-codes"></a>
### `_Curves.codes`

整批算出各帧取整后的码：先用浮点数，离半格近得分不清的帧再按有理数重算。

```python
_Curves.codes(at: np.ndarray, moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各帧的时刻，int64纳秒，与at等长。|

#### 返回说明

(码, 取整误差（码，float64）, 误差本身可能差多少（float64，按有理数重算过的帧与平的一段为0）)，与at等长；码为int64，有放不进int64的码时为Python整数，还没有核对范围。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:867`](../../../src/chronaxis/results/frame_edit_points.py#L867)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Curves-fractions"></a>
### `_Curves.fractions`

整批算出各帧没有取整的码，写成分数；全程用Python整数，算式与exact相同。

```python
_Curves.fractions(at: np.ndarray, moments: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。见codes。|
|`moments`|np.ndarray|是|无|位置或关键字。at (np.ndarray)、moments (np.ndarray): 见codes。|

#### 返回说明

(分子, 分母)，与at等长，都是Python整数。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:892`](../../../src/chronaxis/results/frame_edit_points.py#L892)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_slopes"></a>
## `_slopes`

一段里各点的斜率（保形分段三次，Fritsch–Carlson）。

```python
_slopes(times: tuple, codes: list) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|tuple|是|无|位置或关键字。这一段各点的时刻（纳秒，严格递增），至少两个；codes (list): 各点没有取整的码（Fraction），与times等长。|
|`codes`|list|是|无|位置或关键字。codes (list): 各点没有取整的码（Fraction），与times等长。|

### 返回说明

各点的斜率（码每纳秒，Fraction）的列表，与times等长。

### 异常说明

无。公式（方案第十五节第7小节）: 只有两个点时都等于这两点连线的斜率，曲线就是直线。中间的点：两边连线一升一降或有一边是平的时取0，否则取两边连线斜率的加权调和平均，权为2×后一段长＋前一段长、后一段长＋2×前一段长。两端的点见_end_slope。

返回类型：list。

源码：[`src/chronaxis/results/frame_edit_points.py:902`](../../../src/chronaxis/results/frame_edit_points.py#L902)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_end_slope"></a>
## `_end_slope`

一段里第一个点或最后一个点的斜率。

```python
_end_slope(near: int, far: int, rate: Fraction, next_rate: Fraction) -> Fraction
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`near`|int|是|无|位置或关键字。挨着这个点的那一小段的纳秒数；far (int): 再往里一小段的纳秒数；rate (Fraction): 挨着这个点的连线斜率；|
|`far`|int|是|无|位置或关键字。far (int): 再往里一小段的纳秒数|
|`rate`|Fraction|是|无|位置或关键字。rate (Fraction): 挨着这个点的连线斜率|
|`next_rate`|Fraction|是|无|位置或关键字。再往里一小段的连线斜率。|

### 返回说明

Fraction。

### 异常说明

无。公式: 先按三个点的抛物线估出斜率；与挨着的连线方向不同时取0；两小段一升一降而估出的斜率超过挨着的连线的3倍时取3倍，这样曲线不会超出这两个点的值。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:924`](../../../src/chronaxis/results/frame_edit_points.py#L924)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit"></a>
## `PointsEdit`

一条按表取值的改写在一种位版式上的编码结果：写出时按帧的时刻整批取值、写进数据字节，不再查DBC。

与FrameEdit（定值）并列：layout、needed_bytes、selectors、mask、text的含义相同，供重叠检查、校正检查与套用共用。
不变量: 各数组与points.times等长（n个点，取值文件的列可以是0个）；构造后不变，计数记在调用方给的PointsStats里。

```python
PointsEdit(layout: 'SignalLayout', points: ValuePoints, limits: '_Limits | None', codes: np.ndarray, errors: np.ndarray, clamped: np.ndarray, numerators: np.ndarray, denominator: int, strings: tuple=(), change: 'Change | None'=None) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('layout', 'points', 'limits', 'strings', 'change', 'exact', 'needed_bytes', 'selectors', 'parts', 'mask', 'times', 'blank', 'codes', 'clamped', 'errors', 'joined', 'between', 'first', 'counted')|数“没用上的点”时算不算这个点，bool，形状(n,)。|

源码：[`src/chronaxis/results/frame_edit_points.py:941`](../../../src/chronaxis/results/frame_edit_points.py#L941)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-__init__"></a>
### `PointsEdit.__init__`

备好写出时要用的数组。

```python
PointsEdit.__init__(layout: 'SignalLayout', points: ValuePoints, limits: '_Limits | None', codes: np.ndarray, errors: np.ndarray, clamped: np.ndarray, numerators: np.ndarray, denominator: int, strings: tuple=(), change: 'Change | None'=None) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；points (ValuePoints): 取值表；limits (_Limits &#124; None): 能写哪些码，字节串位置为None；codes (np.ndarray): 各点写入的码；|
|`points`|[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)|是|无|位置或关键字。points (ValuePoints): 取值表|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits) &#124; None|是|无|位置或关键字。limits (_Limits &#124; None): 能写哪些码，字节串位置为None|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 各点写入的码；change (Change &#124; None): 与原值相加、相乘的做法，     给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。|
|`errors`|np.ndarray|是|无|位置或关键字。各点的取整误差；clamped (np.ndarray): 各点是不是被饱和过；numerators (np.ndarray): 各点没有取整的码乘以denominator；|
|`clamped`|np.ndarray|是|无|位置或关键字。clamped (np.ndarray): 各点是不是被饱和过；change (Change &#124; None): 与原值相加、相乘的做法，     给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。|
|`numerators`|np.ndarray|是|无|位置或关键字。numerators (np.ndarray): 各点没有取整的码乘以denominator；change (Change &#124; None): 与原值相加、相乘的做法，     给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。|
|`denominator`|int|是|无|位置或关键字。公分母；strings (tuple): 字节串位置用到的各串字节（bytes），长度都是byte_count；change (Change &#124; None): 与原值相加、相乘的做法， 给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。|
|`strings`|tuple|否|()|位置或关键字。strings (tuple): 字节串位置用到的各串字节（bytes），长度都是byte_count|
|`change`|[Change](chronaxis.results.frame_edit_apply.md#api-Change) &#124; None|否|None|位置或关键字。change (Change &#124; None): 与原值相加、相乘的做法，     给出时numerators是各点的物理值乘以denominator，codes、errors、clamped不用。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:968`](../../../src/chronaxis/results/frame_edit_points.py#L968)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-source"></a>
### `PointsEdit.source`

取值来源，与WaveEdit.source同名，供FrameEditSet共用。

```python
PointsEdit.source: ValuePoints
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

ValuePoints。

#### 异常说明

无。

返回类型：[ValuePoints](chronaxis.results.frame_edit_points.md#api-ValuePoints)。

源码：[`src/chronaxis/results/frame_edit_points.py:999`](../../../src/chronaxis/results/frame_edit_points.py#L999)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-text"></a>
### `PointsEdit.text`

写一句取值来源与所占的位。

```python
PointsEdit.text(place: bool=True) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`place`|bool|否|True|位置或关键字。False时不写位置（位段的位置已写在信号部分）。|

#### 返回说明

英文，见ValuePoints.text。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:1003`](../../../src/chronaxis/results/frame_edit_points.py#L1003)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-apply_rows"></a>
### `PointsEdit.apply_rows`

给一组帧各取一个值，写进它们的数据字节（原位改block），累计计数。

```python
PointsEdit.apply_rows(block: np.ndarray, rows: np.ndarray, moments: np.ndarray, number: int, stats: 'PointsStats') -> np.ndarray
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；只改rows里要写的帧上这个信号所占的位。|
|`rows`|np.ndarray|是|无|位置或关键字。要取值的帧，bool，形状(N,)；帧长、only_if、多路复用分支都已核对过。|
|`moments`|np.ndarray|是|无|位置或关键字。各帧的时刻，已换成表里的口径（ValuePoints.moments），int64纳秒，形状(N,)。|
|`number`|int|是|无|位置或关键字。第几条改写（从1起），报错时用。|
|`stats`|[PointsStats](chronaxis.results.frame_edit_points.md#api-PointsStats)|是|无|位置或关键字。这一条改写按表取值的计数。|

#### 返回说明

写了值的帧，bool，形状(N,)；表以外与空点之后的帧、相加相乘时原值无效、超出范围的帧不在里面。

#### 异常说明

ValueError为overflow是error而两点之间算出的码、相加相乘的新码不能写（写出第几条、哪个时刻、算出的值与允许的范围）。

返回类型：np.ndarray。

源码：[`src/chronaxis/results/frame_edit_points.py:1008`](../../../src/chronaxis/results/frame_edit_points.py#L1008)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-_fractions"></a>
### `PointsEdit._fractions`

相加、相乘时各帧取到的物理值，写成分数。

```python
PointsEdit._fractions(at: np.ndarray, moments: np.ndarray, middle: np.ndarray) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻，int64纳秒（重复时已换到第一遍里）；|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各帧的时刻，int64纳秒（重复时已换到第一遍里）|
|`middle`|np.ndarray|是|无|位置或关键字。是不是落在连着的两点中间，bool。|

#### 返回说明

(分子, 分母)，与at等长，int64或Python整数。

#### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1068`](../../../src/chronaxis/results/frame_edit_points.py#L1068)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-_middle"></a>
### `PointsEdit._middle`

算出落在连着的两点中间的各帧写入的码，越界的按overflow处理。

```python
PointsEdit._middle(at: np.ndarray, moments: np.ndarray, shown: np.ndarray, number: int) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`at`|np.ndarray|是|无|位置或关键字。各帧前面那个点的下标；moments (np.ndarray): 各帧的时刻（纳秒，口径与times相同，重复时已换到第一遍里）， 在这个点与下一个点之间，不含两端；shown (np.ndarray): 各帧没有换到第一遍里的时刻，报错时写它；number (int): 第几条改写（从1起），报错时用。|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各帧的时刻（纳秒，口径与times相同，重复时已换到第一遍里），     在这个点与下一个点之间，不含两端|
|`shown`|np.ndarray|是|无|位置或关键字。shown (np.ndarray): 各帧没有换到第一遍里的时刻，报错时写它|
|`number`|int|是|无|位置或关键字。number (int): 第几条改写（从1起），报错时用。|

#### 返回说明

(码, 是不是被饱和过, 没饱和的帧里最大的取整误差（码）)；前两项与at等长。

#### 异常说明

ValueError见apply_rows。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1084`](../../../src/chronaxis/results/frame_edit_points.py#L1084)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-_middle-exact"></a>
### `PointsEdit._middle.exact`

第row帧没有取整的码。

```python
PointsEdit._middle.exact(row: int) -> Fraction
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|int|是|无|位置或关键字。在at、moments里的下标。|

#### 返回说明

Fraction。

#### 异常说明

无。

返回类型：Fraction。

源码：[`src/chronaxis/results/frame_edit_points.py:1092`](../../../src/chronaxis/results/frame_edit_points.py#L1092)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsEdit-_place"></a>
### `PointsEdit._place`

把各帧的码按位写进数据字节（原位改block）；字节串按序号取出那一串，整段换掉。

```python
PointsEdit._place(block: np.ndarray, places: np.ndarray, codes: np.ndarray) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`block`|np.ndarray|是|无|位置或关键字。数据字节(N, 64)，uint8；places (np.ndarray): 要写的行号；codes (np.ndarray): 与places等长的码。|
|`places`|np.ndarray|是|无|位置或关键字。places (np.ndarray): 要写的行号；codes (np.ndarray): 与places等长的码。|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 与places等长的码。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1108`](../../../src/chronaxis/results/frame_edit_points.py#L1108)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-fit_codes"></a>
## `fit_codes`

核对算出来的码能不能写，不能写的按overflow处理；取值表与波形共用。

```python
fit_codes(limits: _Limits, codes: np.ndarray, exact: 'Callable[[int], Fraction]', shown: np.ndarray, overflow: str, dtype: object, problem: 'Callable[[int], str]') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。能写哪些码；codes (np.ndarray): 取整后的码，int64或Python整数；exact (Callable[[int], Fraction]): 给出第几帧没有取整的码；|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 取整后的码，int64或Python整数|
|`exact`|Callable[[int], Fraction]|是|无|位置或关键字。exact (Callable[[int], Fraction]): 给出第几帧没有取整的码|
|`shown`|np.ndarray|是|无|位置或关键字。各帧的时刻，int64纳秒，定先报哪一帧用；overflow (str): 'error'或'clamp'；dtype (object): 码最后的数组类型；|
|`overflow`|str|是|无|位置或关键字。overflow (str): 'error'或'clamp'|
|`dtype`|object|是|无|位置或关键字。dtype (object): 码最后的数组类型|
|`problem`|Callable[[int], str]|是|无|位置或关键字。给出第几帧不能写时的说明。|

### 返回说明

(码，dtype类型; 是不是被饱和过，bool)，都与codes等长。

### 异常说明

ValueError为overflow是error而有码不能写。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1120`](../../../src/chronaxis/results/frame_edit_points.py#L1120)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-fit_floats"></a>
## `fit_floats`

IEEE浮点信号写入的值：取最近的单精度或双精度浮点数，不取整；越界的按overflow处理。取值表、波形与相加相乘共用。

```python
fit_floats(layout: 'SignalLayout', limits: _Limits, values: list, shown: np.ndarray, overflow: str, problem: 'Callable[[int], str] | None') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；limits (_Limits): 能写的范围；values (list): 各帧算出的值（Fraction）；shown (np.ndarray): 各帧的时刻，int64纳秒， 定先报哪一帧用；overflow (str): 'error'或'clamp'；problem (Callable[[int], str] &#124; None): 给出第几帧不能写时的说明，clamp时不用。|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写的范围|
|`values`|list|是|无|位置或关键字。values (list): 各帧算出的值（Fraction）|
|`shown`|np.ndarray|是|无|位置或关键字。shown (np.ndarray): 各帧的时刻，int64纳秒，     定先报哪一帧用|
|`overflow`|str|是|无|位置或关键字。overflow (str): 'error'或'clamp'|
|`problem`|Callable[[int], str] &#124; None|是|无|位置或关键字。problem (Callable[[int], str] &#124; None): 给出第几帧不能写时的说明，clamp时不用。|

### 返回说明

(值，float64; 是不是被饱和过，bool)，都与values等长。

### 异常说明

ValueError为overflow是error而有值超出范围。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1142`](../../../src/chronaxis/results/frame_edit_points.py#L1142)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-overflow_text"></a>
## `overflow_text`

运行中算出的值不能写时的报错。

```python
overflow_text(layout: 'SignalLayout', limits: _Limits, exact: Fraction, moment_ns: int, dated: bool, origin: str, number: int, what: str, key: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；limits (_Limits): 能写哪些码；exact (Fraction): 算出的码（没有取整）；moment_ns (int): 这一帧的时刻 （纳秒，表里的口径，重复时没有换到第一遍里）；dated (bool): 时刻是不是日期时间；origin (str): 时刻从哪里算起；number (int): 第几条改写（从1起）；|
|`limits`|[_Limits](chronaxis.results.frame_edit_points.md#api-_Limits)|是|无|位置或关键字。limits (_Limits): 能写哪些码|
|`exact`|Fraction|是|无|位置或关键字。exact (Fraction): 算出的码（没有取整）|
|`moment_ns`|int|是|无|位置或关键字。moment_ns (int): 这一帧的时刻     （纳秒，表里的口径，重复时没有换到第一遍里）|
|`dated`|bool|是|无|位置或关键字。dated (bool): 时刻是不是日期时间|
|`origin`|str|是|无|位置或关键字。origin (str): 时刻从哪里算起|
|`number`|int|是|无|位置或关键字。number (int): 第几条改写（从1起）|
|`what`|str|是|无|位置或关键字。谁算出的，例如'points give'；key (str): 该改配置里的哪一项，例如'points'。|
|`key`|str|是|无|位置或关键字。key (str): 该改配置里的哪一项，例如'points'。|

### 返回说明

英文，写出第几条改写、哪个时刻、算出的值与允许的范围。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/frame_edit_points.py:1157`](../../../src/chronaxis/results/frame_edit_points.py#L1157)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-place_codes"></a>
## `place_codes`

把各帧的码按位写进数据字节（原位改block）。

```python
place_codes(layout: 'SignalLayout', parts: tuple, block: np.ndarray, places: np.ndarray, codes: np.ndarray) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；parts (tuple): _parts的结果；block (np.ndarray): 数据字节(N, 64)，uint8；places (np.ndarray): 要写的行号；|
|`parts`|tuple|是|无|位置或关键字。parts (tuple): _parts的结果|
|`block`|np.ndarray|是|无|位置或关键字。block (np.ndarray): 数据字节(N, 64)，uint8|
|`places`|np.ndarray|是|无|位置或关键字。places (np.ndarray): 要写的行号；codes (np.ndarray): 与places等长的码。|
|`codes`|np.ndarray|是|无|位置或关键字。与places等长的码。|

### 返回说明

None。

### 异常说明

无。做法: 码先换成同样位数的无符号位样（负数写补码，浮点数取它的二进制表示），再逐个字节取出属于它的几位，只换掩码里的位。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1173`](../../../src/chronaxis/results/frame_edit_points.py#L1173)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_placement"></a>
## `_placement`

一条改写在一种位版式上写在哪里，取值表、波形与相加相乘共用。

```python
_placement(layout: 'SignalLayout') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

(占的各个字节，见_parts; 帧至少要有几个字节; 在64字节帧里所占的位，big-endian整数; 多路复用各层，见frame_edit._selectors)。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1194`](../../../src/chronaxis/results/frame_edit_points.py#L1194)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_parts"></a>
## `_parts`

信号占的各个字节，以及每个字节里的几位是码的哪几位。

```python
_parts(layout: 'SignalLayout') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式。|

### 返回说明

((字节序号, 字节内最低位, 位数, 这几位在码里从第几位起), ...)，从码的最低位排起。

### 异常说明

无。做法: 占用的字节由layout.occupied给出（与位置说明同一套位号）。它按字节先后列出：little_endian时最前面的字节是码的最低几位，big_endian时最后面的字节是码的最低几位。字节串只用到字节序号与位数。

返回类型：tuple。

源码：[`src/chronaxis/results/frame_edit_points.py:1205`](../../../src/chronaxis/results/frame_edit_points.py#L1205)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WrittenValues"></a>
## `WrittenValues`

一条改写写入过的值：最小、最大与最大取整误差；取值表与波形共用。

```python
WrittenValues() -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('rounding', 'lowest', 'highest')|写入过的最大的值，写法同lowest。|

源码：[`src/chronaxis/results/frame_edit_points.py:1221`](../../../src/chronaxis/results/frame_edit_points.py#L1221)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WrittenValues-__init__"></a>
### `WrittenValues.__init__`

还没写过任何值。

```python
WrittenValues.__init__() -> None
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1228`](../../../src/chronaxis/results/frame_edit_points.py#L1228)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WrittenValues-note"></a>
### `WrittenValues.note`

记下一批写入的码。

```python
WrittenValues.note(layout: 'SignalLayout', codes: np.ndarray, error: 'float | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；codes (np.ndarray): 写入的码（至少一个）；error (float &#124; None): 这一批里最大的取整误差（码），None为不记。|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 写入的码（至少一个）|
|`error`|float &#124; None|是|无|位置或关键字。error (float &#124; None): 这一批里最大的取整误差（码），None为不记。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1232`](../../../src/chronaxis/results/frame_edit_points.py#L1232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-WrittenValues-record"></a>
### `WrittenValues.record`

写成记录里的两项。

```python
WrittenValues.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

{'max_rounding': {'value': 物理值, 'code': 码, 'text': 文字}或None, 'written': {'minimum': 物理值, 'maximum': 物理值, 'text': 文字}或None}。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_points.py:1250`](../../../src/chronaxis/results/frame_edit_points.py#L1250)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsStats"></a>
## `PointsStats`

一条按表取值的改写在写出时的计数（EditStats之外的几项）。

outside与empty都算在命中里；clamped、取整误差、写入值的范围与没用上的点不参与求和。一条改写指几种帧时合在一起计。

```python
PointsStats(edit: PointsEdit) -> None
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('outside', 'empty', 'clamped', 'invalid', 'beyond', 'values', 'used', 'counted', 'numeric', 'strings', 'seen', 'valued')|有值的点数；取值文件的一列没有值时为0，摘要里提醒。|

源码：[`src/chronaxis/results/frame_edit_points.py:1272`](../../../src/chronaxis/results/frame_edit_points.py#L1272)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsStats-__init__"></a>
### `PointsStats.__init__`

建立全为0的计数。

```python
PointsStats.__init__(edit: PointsEdit) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`edit`|[PointsEdit](chronaxis.results.frame_edit_points.md#api-PointsEdit)|是|无|位置或关键字。这一条改写的编码（几种帧的取值表相同，给其中一份）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1291`](../../../src/chronaxis/results/frame_edit_points.py#L1291)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsStats-note"></a>
### `PointsStats.note`

记下一批写入的码的最小、最大值与最大取整误差；字节串只记写入过哪几串。

```python
PointsStats.note(layout: 'SignalLayout', codes: np.ndarray, error: float) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`layout`|SignalLayout|是|无|位置或关键字。位版式；codes (np.ndarray): 写入的码（至少一个）；error (float): 这一批里最大的取整误差（码）。|
|`codes`|np.ndarray|是|无|位置或关键字。codes (np.ndarray): 写入的码（至少一个）|
|`error`|float|是|无|位置或关键字。error (float): 这一批里最大的取整误差（码）。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/results/frame_edit_points.py:1303`](../../../src/chronaxis/results/frame_edit_points.py#L1303)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PointsStats-record"></a>
### `PointsStats.record`

写成记录里的字典（与EditStats的各项合在一起，供转换记录、摘要与--json用）。

```python
PointsStats.record() -> dict
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

dict：outside_table、empty_point、clamped为帧数，相加、相乘时另有original_invalid、original_out_of_range；max_rounding为{'value': 物理值, 'code': 码, 'text': 文字}，没有时为None；written为{'minimum': 物理值, 'maximum': 物理值, 'text': 文字}，字节串为{'values': 写入过几个不同的值, 'text': 文字}，一帧都没写时为None；points为点数，valued_points为有值的点数，unused_points为没用上的点数。

#### 异常说明

无。

返回类型：dict。

源码：[`src/chronaxis/results/frame_edit_points.py:1314`](../../../src/chronaxis/results/frame_edit_points.py#L1314)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-1100"></a>
### 第1100行匿名函数

```python
lambda row: overflow_text(self.layout, self.limits, exact(row), int(shown[row]), self.points.dated, self.points.origin, number, 'points give', 'points')
```

|参数|含义|返回/异常|
|---|---|---|
|`row`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-491"></a>
### 第491行匿名函数

```python
lambda end: (abs(end - exact), end)
```

|参数|含义|返回/异常|
|---|---|---|
|`end`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
