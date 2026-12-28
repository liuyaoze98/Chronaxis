# 读写MDF、MF4文件

MDF是汽车测量软件常用的记录格式。第4版的扩展名一般是`.mf4`，更早的第2、3版一般是`.mdf`或`.dat`。Chronaxis自己就能读写，不用另装别的软件或Python包：

|想做的事|用什么|
|---|---|
|看一个文件里装的是什么|[`chronaxis inspect`](#mdf-inspect)|
|拿MF4里的CAN报文做分析、转换、解码、比对|和BLF、ASC一样写路径，见[MF4里的CAN报文](#mdf-frames)|
|拿测量软件记录好的物理量（车速、电压等）做分析|来源写`source_type: signal_mdf`，见[文件里的测量信号](#mdf-signals)|
|把ASC、BLF写成MF4，或把MF4写成ASC、BLF|[`chronaxis can convert`](#mdf-convert)|
|把报文按DBC解出来的值写成MF4|[`chronaxis can decode`](#mdf-decode)的`decoded_mf4`|
|把分析里的信号写成MF4|分析配置的[`outputs.signal_mf4`](#mdf-export)|

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/signals`里，都是合成数据。输出里的`<examples>`代表这个目录的实际路径，`<mf4-result>`这样写的代表实际写出的目录。

> **还没有核对过的**：读写按公开的格式说明实现，用自己写的文件和另写的一份逐字节读法核对过；还没有用其他测量软件或记录仪产生的文件核对。第一次读别处来的文件时，先用`inspect`看通道、时间和单位对不对，再挑几个值与原软件对照。遇到不认识的写法会报错并写明在哪里，不会猜。

<a id="mdf-inspect"></a>
## 先看文件里装的是什么

MDF文件里可能是两种完全不同的内容，写配置之前要先分清：

- **CAN报文**：每条记录是一帧，有通道、ID和数据字节，要用DBC才能得到物理量。和BLF、ASC是同一种东西。
- **测量信号**：每个通道已经是物理量，例如`VehSpd`、单位`km/h`。和[信号表CSV](inputs.md)是同一种东西，不需要DBC。

`chronaxis inspect`会写明是哪一种。随册的`vehicle_signals.mf4`装的是测量信号：

<!-- convert-run -->
```powershell
chronaxis inspect data/can/signals/vehicle_signals.mf4
```

<!-- convert-output -->
```text
File: <examples>\data\can\signals\vehicle_signals.mf4
  MDF 4.10 measurement file: 6 groups, 14 channels
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:09.500
  Date reference: 2026-07-03 15:59:06 (MDF header start time, local time without a zone)
  Analysis time (relative): 1783094346 ~ 1783094349.5 s; write domain and offset in the config with this time
  Group 1 CAN1.BMS_Status: 5 records, 1783094346 ~ 1783094349.5 s, usually every 1000.0 ms
  - PackVoltage: V, float64
  - PackCurrent: A, float64
  - Mode: no unit, int64, has a value table
  - Temp: degC, float64
  - BMS_Counter: no unit, int64
  - BMS_Checksum: no unit, int64
  Group 2 CAN1.VCU1: 7 records, 1783094346.25 ~ 1783094349.25 s, usually every 500.0 ms
  - VehSpd: km/h, float64
  - Torque: Nm, float64
  - VCU_Counter: no unit, int64
  - VCU_Checksum: no unit, int64
  Group 3 CAN1.MuxMsg: 4 records, 1783094346.1 ~ 1783094349.1 s, usually every 1000.0 ms
  - Page: no unit, int64
  Group 4 CAN1.MuxMsg.Page=0: 2 records, 1783094346.1 ~ 1783094348.1 s, usually every 2000.0 ms
  - ValueA: no unit, int64
  Group 5 CAN1.MuxMsg.Page=1: 1 record, 1783094347.1 ~ 1783094347.1 s
  - ValueB: no unit, float64
  Group 6 CAN1.FloatMsg: 2 records, 1783094346.2 ~ 1783094348.2 s, usually every 2000.0 ms
  - F32: no unit, float64
```

怎么读：

- 通道按**组**列出，同一组的通道在同样的时刻采样。`Group 2 CAN1.VCU1`里，2是组号，`CAN1.VCU1`是组名，写配置时用哪一个都行。
- 组名后面是记录条数、起止时间和采样间隔（`usually every 500.0 ms`）。
- 每个通道后面是单位和类型；`no unit`表示文件里没有写单位，`has a value table`表示文件里存了状态文字（例如1是Charging），可以直接当[状态信号](#mdf-state)用。
- 通道后面写着`cannot be used`的，后面跟着原因，例如换算是一段文字公式。

装CAN报文的文件，输出和BLF、ASC的一样，第一行写`MF4, 22 records: data frames 22, ...`，后面列出通道、报文ID和周期；加上`--dbc 1=vehicle.dbc`还会列出各信号。两种内容都有时，两部分都列。

<a id="mdf-frames"></a>
## MF4里的CAN报文

能写BLF、ASC的地方都可以写`.mf4`，不用写`source_type`：

```yaml
sources:                        # 列出输入来源
  - paths: vehicle.mf4          # 装CAN报文的MF4；也可以和BLF、ASC写在同一个列表里
    dbc_by_channel:             # 各通道的DBC；键是通道编号的字符串
      '1': vehicle.dbc          # 通道1的报文按这份DBC解码
signals:                        # 定义要用的信号，写法与BLF、ASC完全相同
  - name: speed                 # 信号名称，后面的表达式用它
    field:                      # 选报文和信号
      frame_id: '0x2AE'         # 报文ID
      signal: VehSpd            # DBC里的信号名
    valid_for: 1s               # 一次取值最多沿用多久
```

这两段放进分析配置，替换原来的`sources`和`signals`；`vehicle.mf4`可以用[下面的转换命令](#mdf-convert)从随册的`vehicle.asc`得到。其余章节里写“BLF、ASC”的规则，例如[分卷怎样接](continuous-files.md#file-merge)、多进程读取、时间条件，对MF4同样适用。

路径写成目录时，会找到其中的`.mf4`和`.mdf`文件。扩展名是`.dat`的，要在来源里写明`source_type: can_mdf`才读，因为别的软件也用这个扩展名。只有第4版能按标准记录CAN报文；第2、3版里没有CAN报文，读到时会提示改用`signal_mdf`。

[高性能积分器](fast-energy.md)（`chronaxis fast`）只读ASC、BLF，不读MF4；普通的`chronaxis run`没有这个限制。

读MF4与读BLF有几处不同：

- **时间到纳秒**。MF4里的时刻是整数纳秒，读进来不变；BLF的时间在分析里经过小数秒换算，会差不到1微秒。所以同一份记录分别存成BLF和MF4，积分结果的最后几位可能不同。
- **文件头只有世界时间、没有写时区的文件**：记录仪常这样写。这时日期和时刻都按世界时间显示和换算，比北京时间早8小时；`inspect`的日期参照后面写着`UTC`，转换时也有一条说明。要按当地时间，在来源里写`time: {time_type: absolute, timezone: "+08:00"}`（转换要用[配置文件](frame-convert.md#convert-config)），规则里的`time`、`time_of_day`和写出的日期就都是当地时间。
- **没有写通道号的文件**：只有一路CAN时当作通道1；有几路时报错并列出各路的名字，不猜哪一路是几。
- **没有写收发方向的**，都算接收。
- **没有排过序的文件**：记录仪为了写得快，常把几种记录混在一起写。这种文件可以直接读；一条记录最多可以比它该在的位置晚写10秒，再晚就报错，请先用录制软件排序。
- **没有正常结束的文件**（例如记录时断电）：能读多少读多少，并给一条说明，写出丢掉了多少。

LIN、FlexRay等其他总线的记录不读，`inspect`里会在`Not read`一行列出名字和条数。

<a id="mdf-signals"></a>
## 文件里的测量信号

测量软件记录的物理量不需要DBC：来源写`source_type: signal_mdf`，信号的`field`写通道名。下面用随册的`vehicle_signals.mf4`计算行驶距离，并找出充电的时间段，完整配置是[input-mdf-minimal.yaml](examples/input-mdf-minimal.yaml)：

```yaml
config_version: 4                               # 配置写法的版本，填4
dataset:                                        # 这次分析的名称
  name: mdf_example                             # 写进结果，便于区分
sources:                                        # 列出输入来源
  - source_type: signal_mdf                     # 文件里是测量信号，不是CAN报文；MDF 2、3、4都这样写
    paths: data/can/signals/vehicle_signals.mf4 # 输入文件；相对路径从本配置文件所在目录计算
signals:                                        # 定义要用的信号
  - name: speed                                 # 信号名称，后面的表达式用它
    field: VehSpd                               # 文件里的通道名，大小写一致；单位和类型从文件里取
    valid_for: 1s                               # 一次采样最多沿用多久；这一组每0.5秒采样一次
  - name: mode                                  # 第二个信号
    field:                                      # 几个组里有同名通道时，把组也写明
      group: CAN1.BMS_Status                    # 组名，也可以写inspect列出的组号
      channel: Mode                             # 通道名
    dtype: enum                                 # 按状态信号用；状态文字从文件里取
    valid_for: 1500ms                           # 这一组每1秒采样一次
rules:                                          # 要找的事件
  - name: charging                              # 事件名称
    rule_type: condition_duration               # 条件成立并持续一段时间
    condition: 'mode == "Charging"'             # 状态文字等于Charging
    minimum_duration: 0s                        # 不限最短时长
    duration_comparison: '>='                   # 时长大于等于上面的值就算
    selection_origin: onset                     # 从条件开始成立时算起
calculations:                                   # 要算的结果
  - name: distance                              # 结果名称
    operation: integral                         # 对时间积分
    expr: speed                                 # 车速积分得到行驶距离
    unit: m                                     # 结果换算成米
```

```powershell
chronaxis run input-mdf-minimal.yaml --output mdf-result
```

写出两张表。会话结果表`session_results_<运行时间>.csv`：

|distance (m)|distance status|distance note|
|---|---|---|
|31.947916666666668|partial|only the valid part counted (valid coverage 92.85%); missing|

事件结果表`event_results_<运行时间>.csv`：

|Event no.|Rule|Start (s)|Confirmed (s)|End (s)|Status|Note|
|---|---|---|---|---|---|---|
|1|charging|1783094347|1783094347|1783094348|ended| |

- **距离**：车速从第0.25秒起每0.5秒采样一次，依次是35.25、35.30……35.55 km/h，每个值用到下一次采样；最后一个用到文件的结尾第3.5秒。累计 0.5×(35.25＋35.30＋35.35＋35.40＋35.45＋35.50)＋0.25×35.55＝115.0125 km/h·s，除以3.6得到31.95 m。
- **`partial`**：前0.25秒还没有车速，所以结果只算了有值的部分（覆盖率92.85%）。这不是出错；想从有值的地方开始算，用[dataset.domain](dataset.md)写起点。
- **充电**：`mode`在第1秒变成Charging（1），第2秒变成Ready（2），所以活动是第1到第2秒。表里的时间是从1970-01-01算起的秒数，1783094346就是文件头的2026-07-03 15:59:06。

### 单位、类型和状态文字从哪里来

`unit`、`dtype`、`choices`都可以不写，程序读文件里的通道说明补上：

|文件里的情况|程序怎样取|
|---|---|
|写了单位|照用；常见写法（`km/h`、`°C`、`1/min`等）可以参与单位换算|
|单位写成`-`|当作没有量纲，等同于`1`|
|没有写单位|记为`unknown`；要换算单位时会报错，这时自己写`unit`|
|整数，没有换算|`int64`；64位无符号数是`uint64`|
|小数，或者带系数、公式换算|`float64`，值是换算以后的物理量|
|有状态文字表|默认当数字用；写`dtype: enum`时用文件里的状态文字，见下一节|
|存的是文字|要写`dtype: enum`和`choices`，列出要用的文字，例如`choices: [["ON", "on"], ["OFF", "off"]]`|

自己写了`unit`、`dtype`或`choices`时，以配置为准。读几个文件时，同一个通道在各文件里的单位和状态文字必须相同，不同就报错。

检查配置（`chronaxis validate`）时也会打开第一个文件读通道说明，所以通道名写错在检查时就能发现；不读数据。

`valid_for`（或`period`）必须写：文件里没有规定“一个值能用多久”。一般取采样间隔的1.5到3倍，采样间隔看`inspect`里的`usually every`。

<a id="mdf-state"></a>
### 状态通道

通道有状态文字表时，有两种用法：

- 写`dtype: enum`：值就是状态文字，条件里写`mode == "Charging"`。
- 不写`dtype`：值是数字，条件里写`mode == 1`；也可以写`mode == "Charging"`，程序按文件里的表换成数字。

文件里标了“无效”的采样当作没有值，不沿用前一个值。DBC信号的[自动排除无效码](signals.md#signal-dbc-invalid)不用于测量信号：文件里没有标无效、但数值本身表示无效的（例如255），用[`invalid_values`或`valid_range`](signals.md#signal-invalid-values)排除。

<a id="mdf-files-time"></a>
### 几个文件与时间

- 几个文件按文件头的开始时刻先后接着读，写的顺序不影响结果；时间交叠时报错。没有开始时刻的文件只能单独读，或者在`paths`里用[`start`](inputs.md#file-start)给出开始时刻。
- 相对时间（默认）是从1970-01-01当地零点算起的秒数，也就是`inspect`里`Analysis time`一行的数。要从别的零点算，写`time.offset`。
- 按绝对时间分析（`time_type: absolute`）时，MDF 4一般在文件头里写了世界时间，可以不写`time.timezone`；文件头写了时区而配置里写的不一样时报错。MDF 2、3，以及文件头只写了当地时间的（`inspect`里写`local time without a zone`），要写`time.timezone`，填记录设备所在的时区。
- 通道的时间必须是秒；没有时间通道的组不能用。

<a id="mdf-convert"></a>
## 转换成MF4，或从MF4转换

[`chronaxis can convert`](frame-convert.md)加`--format mf4`就写成MF4；输入写`.mf4`就从它读。截取、筛选、合并、改写都照常。

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/vehicle.asc --format mf4 --name vehicle --output mf4-result
```

<!-- convert-output -->
```text
converted      1 source file -> 1 MF4 file
output folder  <mf4-result>
  vehicle.mf4  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <mf4-result>\conversion_record_20261228_091313_399389.txt
html report    <mf4-result>\conversion_report_20261228_091313_399389.html
file order     merge_by_time (frames sorted by recorded time)
```

- 写成MDF 4.1、按时间排好序、压缩的文件，时刻精确到纳秒。数据帧、CAN FD帧、远程帧、错误帧各成一组。
- 不写`--format`时，输入全是MF4就写MF4；几种格式混着时必须写。
- MF4要有日期。没有日期行的ASC转成MF4时，在转换配置里给文件写[`start`](inputs.md#file-start)，否则报`The source has no date, so MF4 export needs capture_date`。
- 文件头的开始时刻取到毫秒。时区依次取配置的`timezone`、输入MF4里的时区；都没有时，输入是MF4的写世界时间，输入是ASC、BLF的标明是当地时间。
- MF4里同一时刻的几帧，如果种类不同（例如一帧数据帧、一帧错误帧），读回来时按种类排，不保证是原来的先后；同一种帧的先后不变。
- 文件里会写入转换的时间，所以同一份输入转换两次，文件的字节不完全相同，报文内容相同。要核对内容，用[`chronaxis can compare`](frame-compare.md)，两边各写一个文件，格式不同也能比。

分析配置里的[报文导出](can-exports.md)同样可以写`format: mf4`。

<a id="mdf-decode"></a>
## 把报文解出来的值写成MF4

[`chronaxis can decode`](frame-decode.md)的配置里，把`decoded_csv`换成`decoded_mf4`，就写成一个MF4文件，可以用测量软件直接看曲线。随册的`data/can/signals/decode-mf4.yaml`：

```yaml
sources:                         # 要解码的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件；ASC、BLF、MF4都可以，相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；键是通道编号的字符串
      '1': vehicle.dbc           # 通道1的报文按这份DBC解码
outputs:                         # 写出设置
  decoded_mf4:                   # 把报文解出来写成MF4；与decoded_csv只能写一个
    name: vehicle_signals        # 输出文件名，不含扩展名
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-mf4.yaml --output decode-mf4-result
```

<!-- convert-output -->
```text
decoded         22 frames read, 18 decoded -> 14 signals in 1 MF4 file
output folder   <decode-mf4-result>
  vehicle_signals.mf4  6 groups, 21 records, 7,832 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500
record          <decode-mf4-result>\decode_record_20261228_091315_109388.txt
html report     <decode-mf4-result>\decode_report_20261228_091315_109388.html
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)
```

- 一种报文一组，组名是`CAN<通道>.<报文名>`；多路复用报文的每个分支另成一组，例如`CAN1.MuxMsg.Page=0`。
- 存的是原始码，另存DBC里的系数、偏移和取值表，测量软件会显示换算后的值和状态文字。因此没有`values`选项；日期写在文件头里，也没有`datetime`选项。
- 短帧里取不到的信号标为无效，不写成0。
- 不写说明表：单位、换算和状态文字都在文件里。信号再多也只写一个文件。
- `messages`、`signals`、`filter`、`ranges`等其余写法与[`decoded_csv`](frame-decode.md#decode-fields)相同。
- 文件大小与Python自带的压缩库有关：上面的输出取自Python 3.12；Python 3.14、3.15写出的同一份文件是7,840字节，内容相同。

写出的文件可以再用`signal_mdf`读回来分析，[前面的例子](#mdf-signals)读的就是它。

<a id="mdf-export"></a>
## 把分析里的信号写成MF4

分析配置的`outputs`里写`signal_mf4`，列出信号名。写法与[`signal_csv`](signal-exports.md)相同，两个可以同时写。把下面这段加到上面的`input-mdf-minimal.yaml`末尾：

```yaml
outputs:                      # 选择额外导出的数据
  signal_mf4:                 # 把信号写成一个MF4文件
    signals: [speed, mode]    # 要导出的信号名，来自signals里的定义
```

运行后，结果目录的`exports_<运行时间>/export-00000000/`里有一个`signals.mf4`，每个信号一组。用`inspect`看：

```text
  MDF 4.10 measurement file: 2 groups, 2 channels
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:09.500
  Group 1 speed: 7 records, 1783094346.25 ~ 1783094349.25 s, usually every 500.0 ms
  - speed: km/h, float64
  Group 2 mode: 5 records, 1783094346 ~ 1783094349.5 s, usually every 1000.0 ms
  - mode: no unit, int64, has a value table
```

|signal_mf4字段|类型|必填|默认值|含义|
|---|---|---|---|---|
|signals|字符串列表|是|无|要导出的信号，写`signals`里定义的名称|
|scope|字符串或映射|否|`session`|导出的时间范围：`session`是整段；`{window: 窗口名}`是[事件窗口](windows.md)，见[共同范围](exports.md#export-scope)|
|resampling|映射|否|不重采样|按等间隔插值，写法与[signal_csv.resampling](signal-exports.md)相同|

- 存的是分析里用的值：单位和方向已经换算过，无效值标为无效。写了`resampling`的信号，没有值的时间点标为无效。
- 整段导出到最后一条记录为止，这一刻的采样也写出，与`signal_csv`相同：`mode`在第3.5秒的最后一次采样也在里面，所以是5条（这一次取不到状态，标为无效）。`dataset.domain`写的终点不晚于最后一条记录时，不含终点。
- 一次也没有取到值的信号不写进文件，名字列在同一目录`manifest.json`的`without_values`里。
- [高性能积分器](fast-energy.md)（`chronaxis fast`）不写这个文件，也不读MF4。

<a id="mdf-errors"></a>
## 常见报错

|报错|原因|怎么改|
|---|---|---|
|`this file holds no CAN frames; if it holds measured signals, write source_type: signal_mdf`|按CAN报文读了一个装测量信号的文件|来源加`source_type: signal_mdf`，信号的`field`写通道名|
|`channel ... is in several groups (...)`|几个组里都有这个通道|按提示写`field: {group: 组名或组号, channel: 通道名}`|
|`there is no channel ...; similar names: ...`|通道名写错，或大小写不同|照`inspect`列出的名字写|
|`the CAN channel numbers are not recorded, and there are several CAN buses`|文件里有几路CAN，但没有记录通道号|在录制软件里重新导出，带上通道号|
|`the records of group ... were written more than 10 s late`|混写的记录错开太多|用录制软件排序后再读|
|`time goes backwards in group ...`|同一组的时间倒退|用测量软件检查，重新保存文件|
|`the file has no start date, so it cannot be put in order with the other files`|几个文件里有的没有开始时刻|在`paths`里给它写`start`，或者单独分析|
|`this MDF 3 file was not closed properly, which is only supported for MDF 4`|第3版的记录没有正常结束|用录制软件打开一次再保存|
|`the data is compressed with ... (MDF 4.3), which is not supported`|用了4.3新增的压缩方法|另存时选deflate压缩或不压缩|

## 还不支持的

- MDF 4.3新增的压缩方法；一个通道存一整个数组的（例如雷达点云）、按列另存的数据。
- 换算写成文字公式的通道。
- 每一位各有一个名字的状态表（例如故障字）：读出整个数，不拆成文字，`inspect`在这个通道后面会说明。
- 长度不固定的文字通道；固定长度的文字可以用。
- 把LIN、FlexRay报文写成MF4。

读到不支持的写法时报错并写明是哪一种，不会给出没有核对的值。
