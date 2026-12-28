# 按信号改写报文

`edits`在写出报文文件时，把某个信号（或某几个字节、某几位）在报文里的值改成你给的值。例如造一份电压按曲线升降、车速叠加噪声、某个状态在第3秒翻转的测试数据，交给台架或下游工具。

写入的值可以是固定的一个数，也可以随时间变化：程序写出每一帧时，按这一帧的时刻算出该写的值，换成原始码，写进它所在的位。只改这个信号所占的位，帧数、先后、时间、通道、ID、DLC和其余的位都不变。改写只能写在配置文件里，命令行没有对应的参数。

先按有没有条件选一种配置，值的写法两种配置都相同：

|要做的事|写在哪里|用什么命令|见|
|---|---|---|---|
|改整个文件，或只改某几段时间|转换配置的`outputs.can_frames.edits`，每条可加`ranges`|`chronaxis can convert 配置.yaml --output 结果目录`|[改整个文件或某几段时间](#edit-file)|
|只在满足条件时改，例如只在充电时改|分析配置的`outputs.can_frames.edits`，每条可加`when`|`chronaxis run 配置.yaml --output 结果目录`|[满足条件时改写](#edit-when)|

<a id="edit-choose"></a>
再按要写什么值找到对应的键：

|想要的效果|写什么|见|
|---|---|---|
|一直写同一个值|`value: 400`；写状态文字`value: Charging`|[写成固定的值](#edit-fixed)|
|几个时刻各写不同的值，中间保持、连直线或连平滑曲线|`points`列出各时刻的值，`connect`选怎么连|[按取值表改写](#edit-points)|
|一段曲线一遍一遍重复|`points`再加`repeat`|[重复播放](#edit-repeat)|
|先导出现在的值，在Excel里改好，再写回报文|`table`写改好的CSV文件|[用取值文件改写](#edit-table)|
|正弦、方波、锯齿、指数、噪声|`wave`|[内置波形](#edit-wave)|
|在原来的值上加一个偏移、乘一个倍数，或叠加波形、噪声|上面任一种再加`apply: add`或`apply: multiply`|[与原值相加、相乘](#edit-apply)|
|某个字节写成十六进制，某几位写成二进制，或一次写一串字节|`field`里用`bits`定位，值写`'0xAA'`、`'0b101'`、`'AA BB CC'`|[直接写字节和位](#edit-bytes)|
|每次活动（例如每次充电）都把同一段曲线从头放一遍|分析配置里，`points`或`wave`再加`origin: activity`|[每次活动从头放一遍](#edit-activity)|
|写成别的信号的值，或按原值算出来的新值|分析配置里，`from: 名字`|[写入别的信号或派生量的值](#edit-from)|

很多报文带计数器和校验码，改写后要让它们仍然正确，见[改写后校正计数器与校验码](#edit-fix)。

改写与`resampling`不是一回事：`resampling`按等间隔网格重建帧（见[CAN报文导出](can-exports.md)），改写不增减帧，只把信号换成给定的值。两者不能同写。

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/signals`里。`vehicle.dbc`有四个报文：BMS_Status（`0x1E5`，电压、电流、模式、温度、计数器、校验码）、VCU1（`0x2AE`，车速、扭矩、计数器、校验码）、MuxMsg（`0x3E8`，多路复用）、FloatMsg（`0x3E9`，单精度浮点）。`vehicle.asc`记录了4秒、22帧，日期行是2026-07-03 15:59:06：BMS_Status每秒一帧，电压从401.2 V起每帧加0.1，3.5秒还有一帧只有4个字节的短帧；VCU1每0.5秒一帧，车速从35.25 km/h起每帧加0.05；另有DBC里没有的`0x700`、`0x7E8`，以及通道2上的一帧`0x1E5`。这些都是合成数据，只用于说明。例子输出里的`<结果目录>`、`<examples>`代表实际的绝对路径。

<a id="edit-file"></a>
## 改整个文件或某几段时间（转换配置）

转换配置里写`outputs.can_frames.edits`，用`chronaxis can convert`转换时改写。来源里用`dbc_by_channel`给出各通道的DBC（没写`edits`时写了它会报错；全部用`bits`定位时不用写，见[直接写字节和位](#edit-bytes)）。转换配置的其余写法（输入、格式、文件名、截取、筛选）见[用配置文件转换](frame-convert.md#convert-config)。

随册的`data/can/signals/edit.yaml`把BMS_Status的电压改成400 V，并打开了计数器与校验码的校正（见[改写后校正计数器与校验码](#edit-fix)）：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件、目录或通配符；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；改写按它找信号的位置
      '1': vehicle.dbc           # 通道1的报文按这份DBC找信号
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: vehicle_400V           # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - field:                   # 要改的信号
          frame_id: '0x1E5'      # BMS_Status报文
          signal: PackVoltage    # 里面的电压信号
        value: 400               # 写成400 V；不写ranges，改整个文件
    fix_counter_checksum: true   # 改写后校正计数器与校验码
    protection:                  # 带计数器、校验码的报文及算法
      - frame_id: '0x1E5'        # BMS_Status报文
        counter: BMS_Counter     # 计数器信号
        checksum: BMS_Checksum   # 校验码信号
        algorithm: sum_xor_ff    # 第0至6字节相加取低8位，再与0xFF异或
      - frame_id: '0x2AE'        # VCU1报文
        counter: VCU_Counter     # 计数器信号
        checksum: VCU_Checksum   # 校验码信号
        algorithm: sum_xor_ff    # 算法同上
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  vehicle_400V.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091233_411659.txt
html report    <结果目录>\conversion_report_20261228_091233_411659.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
                 5 frames hit, 5 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.500
protection     protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 4 frames, counter renumbered in 0 frames, 1 frame skipped (too short)
                 source file: 0 of 4 checksums do not match the algorithm, 0 counter gaps
               protection 2: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 0 frames, counter renumbered in 0 frames
                 source file: 0 of 7 checksums do not match the algorithm, 0 counter gaps
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
```

写出的文件：

<!-- convert-file: vehicle_400V.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  1E5             Rx   d 8 A0 0F 83 FF A0 41 50 9D
   0.100000 1  3E8             Rx   d 8 00 34 12 00 00 00 00 00
   0.200000 1  3E9             Rx   d 8 00 00 C0 3F 00 00 00 00
   0.250000 1  2AE             Rx   d 8 0D C5 9F 38 00 00 00 56
   0.300000 1  700             Rx   d 8 01 02 03 04 05 06 07 08
   0.400000 2  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.600000 1  7E8             Rx   d 8 00 00 00 00 04 E7 00 00
   0.750000 1  2AE             Rx   d 8 0D CA 9F 38 00 00 01 50
   1.000000 1  1E5             Rx   d 8 A0 0F 83 FF A1 41 51 9B
   1.100000 1  3E8             Rx   d 8 01 64 00 00 00 00 00 00
   1.250000 1  2AE             Rx   d 8 0D CF 9F 38 00 00 02 4A
   1.750000 1  2AE             Rx   d 8 0D D4 9F 38 00 00 03 44
   2.000000 1  1E5             Rx   d 8 A0 0F 83 FF A2 41 52 99
   2.100000 1  3E8             Rx   d 8 00 35 12 00 00 00 00 00
   2.200000 1  3E9             Rx   d 8 00 00 80 BE 00 00 00 00
   2.250000 1  2AE             Rx   d 8 0D D9 9F 38 00 00 04 3E
   2.600000 1  7E8             Rx   d 8 00 00 00 00 03 20 00 00
   2.750000 1  2AE             Rx   d 8 0D DE 9F 38 00 00 05 38
   3.000000 1  1E5             Rx   d 8 A0 0F 83 FF A7 41 53 93
   3.100000 1  3E8             Rx   d 8 02 00 00 00 00 00 00 00
   3.250000 1  2AE             Rx   d 8 0D E3 9F 38 00 00 06 32
   3.500000 1  1E5             Rx   d 4 A0 0F 83 FF
End TriggerBlock
```

通道1的0x1E5五帧，第0、1字节由`AC 0F`等变成`A0 0F`（400÷0.1＝4000＝0x0FA0，Intel字节序低字节在前），校验码也重算了；3.5秒那帧只有4个字节，同样改了电压。通道2的0x1E5不变：`dbc_by_channel`只给了通道1，`field`没写`channel`时指配了DBC、DBC里有这个报文的通道。其余行与原文件逐字相同。

<a id="edit-values"></a>
## 改写的写法

一条改写说清三件事：改哪里、写什么值、改哪些帧。

|要说清的事|用的键|
|---|---|
|改哪里|`field`（报文ID加DBC信号名`signal`，或加`bits`按字节和位定位）；分析配置里也可以写`signal`指一个定义过的信号；用取值文件`table`时由表头决定，不用写|
|写什么值|`value`、`raw`、`points`、`table`、`wave`、`from`，**只写其中一个**|
|改哪些帧|转换配置写`ranges`限定时间，分析配置写`when`限定条件；都不写时改全部写出的帧|

其余的键调整值怎样连接、怎样作用、写不下时怎么办，都可以省略，列在[全部字段](#edit-fields)里。本章有些例子只写出`edits:`这一段，它放在`outputs.can_frames`下面，与`name`对齐。

<a id="edit-position"></a>
### 改哪里

|要改的位置|写法|例子|
|---|---|---|
|DBC里的信号|`field`写`frame_id`与`signal`|`field: {frame_id: '0x1E5', signal: PackVoltage}`|
|一个字节|`field`写`frame_id`与`bits`，`bits`里写`byte`|`bits: {byte: 3}`是第3字节；第一个字节是第0字节|
|连续几个字节|`byte`加`byte_count`，最多64个字节|`bits: {byte: 2, byte_count: 3}`是第2、3、4字节|
|一个字节里的一位或连续几位|`byte`加`bit`；几位时再加`bit_count`，不能超出这个字节|`bits: {byte: 3, bit: 5}`是第3字节的第5位，最低位是第0位|
|跨字节的几位|`start_bit`加`bit_count`加`byte_order`，位号与DBC文件相同，最多64位|`bits: {start_bit: 12, bit_count: 10, byte_order: little_endian}`|
|不挨着的几处|每处写一条改写|—|

- 用`bits`时不查DBC，DBC里没有的报文也能改。`bits`里还可以写`signed`、`factor`、`offset`、`only_if`，含义与[定义位段信号](signals.md#signal-bits)相同：写了`factor`、`offset`就按物理值写入。
- `channel`写通道，从1起。DBC信号省略时，指配了DBC、DBC里有这个报文的全部通道；`bits`在只有一个通道配了DBC时可以省略，没有配DBC或几个通道配了DBC时要写。通道是`channel_map`改号以后的通道。
- 多路选择信号本身不能改：它决定这一帧带哪些信号。

<a id="edit-fixed"></a>
### 写成固定的值：value与raw

`value`写物理值或状态文字，`raw`直接写原始码，二选一。

- **`value`写物理值**（数）：要恰好落在一个原始码上。原始码＝(物理值－偏移)÷系数，按十进制精确计算，例如系数0.1的电压写400得到4000。写`400.05`时报错，并给出最近的两个能写的值`400`与`400.1`。超出DBC里的最小、最大值时也报错；确实要写越界的码（例如造故障数据）时用`raw`。DBC写`[0|0]`（没有范围）与`bits`位置不查范围。
- **`value`写状态文字**：DBC取值表里的文字，例如`Charging`，换成它的码；文字不在表里时报错并列出表里的文字。
- **`raw`写原始码**：整数，或带引号的文字`'0x0FA0'`、`'0b101'`、`'-125'`（JSON配置写不了十六进制数，用文字）。只检查位数放得下。
- IEEE浮点信号按单精度或双精度写入，写不出“恰好”的值时取最近的浮点数，摘要里写出实际写入的值。

<a id="edit-points"></a>
## 按取值表改写：points

`points`列出几个时刻和各时刻的值，程序按`connect`把中间补上。适合点不多、可以手写的曲线；点很多时用[取值文件](#edit-table)。

随册的`data/can/signals/edit-points.yaml`让车速在2秒里从0直线升到80 km/h，再保持1秒：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；改写按它找信号的位置
      '1': vehicle.dbc           # 通道1的报文按这份DBC找信号
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: speed_ramp             # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - field:                   # 要改的信号
          frame_id: '0x2AE'      # VCU1报文
          signal: VehSpd         # 里面的车速信号，单位km/h
        points:                  # 取值表：每个点是[时刻, 值]；时刻是从记录开始算的秒数
          - [0, 0]               # 第0秒0 km/h
          - [2, 80]              # 第2秒80 km/h
          - [3, 80]              # 第3秒仍是80 km/h；3秒以后不在表里，不改
        connect: linear          # 相邻两个点之间连直线；省略时保持上一个点的值
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-points.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  speed_ramp.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091235_176340.txt
html report    <结果目录>\conversion_report_20261228_091235_176340.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set from 3 points (0 s to 3 s, straight lines between points, frames outside the table unchanged), bytes 0-1, big_endian, unsigned
                 7 frames hit, 6 changed, 1 outside the table, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:08.750
                 values written 10 km/h to 80 km/h, max rounding error 0 km/h (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

VCU1每0.5秒一帧，每一帧按自己的时刻取值。原始码＝车速÷0.01，写在第0、1字节，高字节在前：

|秒|怎样算|车速（km/h）|第0、1字节|
|---|---|---|---|
|0.25|0＋80×0.25÷2|10|`03 E8`|
|0.75|0＋80×0.75÷2|30|`0B B8`|
|1.25|0＋80×1.25÷2|50|`13 88`|
|1.75|0＋80×1.75÷2|70|`1B 58`|
|2.25、2.75|2秒到3秒都是80|80|`1F 40`|
|3.25|已经过了最后一个点，不改|35.55（原值）|`0D E3`|

摘要里的`7 frames hit, 6 changed, 1 outside the table`就是这个意思：7帧VCU1都命中，6帧改了，3.25秒那帧在表的时间以外。

值可以写什么，与定值相同：物理值（数），或状态信号的文字，例如`[[0, Idle], [2, Charging]]`。写原始码、字节串见[值写成什么](#edit-kinds)。

<a id="edit-time"></a>
### 时刻怎么写

时刻可以写成三种，一张表里只能用一种方式（秒数或日期时间）：

|写法|例子|说明|
|---|---|---|
|数|`2`、`0.25`|秒数|
|带单位的时长|`'500ms'`、`2s`|换成秒数，与上一行可以混用|
|日期时间|`'2026-07-03 15:59:07'`|文件里记录的当地日期时间，要带日期、加引号，不写时区；文件没有日期时不能用|

秒数从哪一刻算起，由`origin`决定。省略时是`file`：**与写出的ASC文件每行开头的秒数相同，也与`chronaxis can decode`导出的表里`seconds`一列相同**。具体是：

|输入文件|0秒是哪一刻|
|---|---|
|有日期的ASC、BLF、MF4|写出文件的日期行；没有截取、筛选时就是第一个文件的日期行（BLF、MF4为文件头里的开始时刻）|
|没有日期的ASC|文件里的0秒|
|原始报文CSV，时间列只有钟表时刻|当天的0点。例如03:59:06要写成14346（3×3600＋59×60＋6），不是0|

> 拿不准时刻时，先用`chronaxis can decode`把要改的信号导出来，看`seconds`一列就知道了。原始报文CSV最容易弄错：把表从0秒写起，全部帧都会落在表的时间以后，一帧也不改。

时刻从早到晚写，不能倒退。

<a id="edit-connect"></a>
### 点之间怎么连：connect

|`connect`|两个点之间写什么|适合|
|---|---|---|
|`previous`（省略时）|保持前一个点的值，到下一个点再变|状态、开关、台阶|
|`linear`|相邻两个点之间连直线|斜坡、梯形|
|`smooth`|经过每个点的平滑曲线，转折处没有折角|实测形状的曲线、不想有突变的给定值|

同一张取值表`[[0, 350], [2, 420], [3, 420], [5, 370]]`用三种方式写出的值：

![同一张取值表用三种连接方式写出的电压。previous保持到下一个点，成台阶；linear连直线；smooth经过每个点、没有折角，2至3秒的平台保持平](examples/images/edit-connect.svg)

|秒|`previous`|`linear`|`smooth`|
|---|---|---|---|
|1|350|385|399.6|
|2.5|420|420|420|
|4|420|395|405.4|

- `smooth`的曲线不会超出相邻两个点之间的范围，所以不会造出比表里更高或更低的值；两个点的值相同时，中间保持平。算法是保形分段三次插值（PCHIP）。
- 状态文字和字节串只能用`previous`。

<a id="edit-outside"></a>
### 表的时间以外：outside

表的时间从第一个点到最后一个点，两端都算在内。

|`outside`|第一个点以前、最后一个点以后|
|---|---|
|`keep`（省略时）|不改，保持文件里原来的值|
|`hold`|以前写第一个点的值，以后写最后一个点的值|

用`previous`又省略`outside`时要留意：最后一个点只在它自己的时刻起作用。例如`[[0, 380], [2, 390]]`，2秒整的帧写390，2.1秒的帧就不改了。要让390一直写下去，写`outside: hold`；要写到5秒为止，再补一个点`[5, 390]`。

<a id="edit-empty"></a>
### 中间停一段不改，或在某一刻跳变

- **空点**：值写`null`，表示从这一刻起不改，直到下一个有值的点。例如`[[0, 380], [1, null], [3, 390]]`在0秒到1秒之间写380，1秒到3秒不改，3秒写390。空点把表分成前后两段，两段各自连接，不会跨过空点连线。
- **跳变**：同一时刻写两个点。例如`[[0, 380], [2, 400], [2, 350], [3, 370]]`配`connect: linear`，从380直线升到400，在2秒整跳到350（这一刻按后一个点算），再升到370。同一时刻最多两个点。

<a id="edit-repeat"></a>
### 重复播放：repeat与period

|字段|写什么|省略时|
|---|---|---|
|`repeat`|`forever`一直重复到文件结束，或正整数，表示放几遍|只放一遍|
|`period`|一遍多长，写秒数或带单位的时长；只与`repeat`一起写，不能短于首末两个点的间隔|第一个点到最后一个点的时长|

`period`比首末两点的间隔长时，多出来的那段保持最后一个点的值。例如车速每1.5秒重复一次“1秒里升到60 km/h，再保持0.5秒”：

```yaml
edits:                        # 按信号改写报文的原始值
  - field:                    # 要改的信号
      frame_id: '0x2AE'       # VCU1报文
      signal: VehSpd          # 里面的车速信号
    points:                   # 一遍的曲线
      - [0, 0]                # 每一遍开头0 km/h
      - [1, 60]               # 1秒后60 km/h
    connect: linear           # 两个点之间连直线
    repeat: forever           # 一直重复到文件结束
    period: 1.5s              # 一遍1.5秒；后0.5秒保持60 km/h
```

对`vehicle.asc`，0.25、0.75、1.25秒的帧写15、45、60 km/h，1.75秒起是第二遍，1.75、2.25、2.75秒又是15、45、60。每一遍各自连接，不会从60连线回到0。

`repeat: forever`不写`period`、又用`previous`时，最后一个点的那一刻已经是下一遍的开头，它的值写不出来，摘要会提示这个点没有用上。要让最后一个值也停留一段，写`period`。

<a id="edit-origin"></a>
### 从哪一刻算0：origin

|`origin`|0秒是哪一刻|用在|
|---|---|---|
|`file`（省略时）|见[时刻怎么写](#edit-time)|两种配置|
|`range`|这条改写的`ranges`里每一段的开始；每段都从头放一遍|转换配置，必须写`ranges`，每段都要写`start`，各段不能重叠|
|`activity`|每次活动或窗口片段的开始；每次都从头放一遍|分析配置，必须写`when`，见[每次活动从头放一遍](#edit-activity)|

写`range`、`activity`时，时刻只能写秒数或时长，不能写日期时间。下例在两段时间里各放一遍同样的斜坡：

```yaml
edits:                        # 按信号改写报文的原始值
  - field:                    # 要改的信号
      frame_id: '0x2AE'       # VCU1报文
      signal: VehSpd          # 里面的车速信号
    points:                   # 时刻从每段的开始算起
      - [0, 0]                # 这一段开始时0 km/h
      - [1, 50]               # 开始1秒后50 km/h
    connect: linear           # 两个点之间连直线
    origin: range             # 每段ranges的开始算0秒
    ranges:                   # 只改这两段时间里的帧
      - start: vehicle.asc@0  # 第一段从文件第0秒开始（包含）
        end: vehicle.asc@1.5  # 到第1.5秒（不含）
      - start: vehicle.asc@2  # 第二段从第2秒开始
        end: vehicle.asc@3.5  # 到第3.5秒
```

0.25、0.75秒写12.5、37.5 km/h，2.25、2.75秒又写12.5、37.5；1.25秒与3.25秒离各自的开始已经超过1秒，在表的时间以外，不改。

<a id="edit-table"></a>
## 用取值文件改写：table

要改的点很多，或者想在原来的数上改时，不用手写`points`：先把信号现在的值导出成CSV，在Excel里改好，再让`table`指向这个文件。三步：

**第一步，导出。** 随册的`data/can/signals/decode-voltage.yaml`只导出电压与模式两个信号：

```yaml
sources:                         # 要解码的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；键是通道编号的字符串
      '1': vehicle.dbc           # 通道1的报文按这份DBC解码
outputs:                         # 写出设置
  decoded_csv:                   # 把报文解出来写成CSV；由chronaxis can decode运行
    name: voltage_mode           # 输出文件名，不含扩展名
    signals:                     # 只导出准备改的两个信号
      - frame_id: '0x1E5'        # BMS_Status报文
        signal: PackVoltage      # 里面的电压信号
      - frame_id: '0x1E5'        # BMS_Status报文
        signal: Mode             # 里面的模式信号，有DBC取值表
    values: choices              # 有DBC取值表的信号写文字，其余写物理值
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-voltage.yaml --output 结果目录
```

得到`voltage_mode.csv`，每个信号占`seconds`与取值两列，每行是它的一次取值：

<!-- convert-file: voltage_mode.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)"
0.000000,401.2,0.000000,Idle
1.000000,401.3,1.000000,Charging
2.000000,401.4,2.000000,Discharging
3.000000,401.5,3.000000,7
3.500000,401.2,,
```

**第二步，改数。** 只改取值列里的数或文字，存成CSV UTF-8。随册的`voltage_mode_edit.csv`是改好的样子：

```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)"
0,401.2,0,Idle
1,350,1,Charging
2,360.5,2,Charging
3,,3,7
3.5,401.2,,
```

改了四处：1秒的电压改成350，2秒改成360.5，3秒的电压删空；2秒的模式由Discharging改成Charging。`0.000000`变成`0`是表格软件另存时的写法，不影响结果。

**第三步，写回。** `data/can/signals/edit-table.yaml`用同一个报文文件，加一条`table`：

```yaml
sources:                         # 要转换的一组报文文件；与解码导出时用同样的文件
  - paths: vehicle.asc           # 输入文件；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；文件名要与取值文件表头里的相同
      '1': vehicle.dbc           # 通道1的报文按这份DBC找信号
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: vehicle_table          # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - table: voltage_mode_edit.csv   # 取值文件：表里每个数值列各成一条改写，不用再写field
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-table.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  vehicle_table.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091238_697469.txt
html report    <结果目录>\conversion_report_20261228_091238_697469.html
file order     merge_by_time (frames sorted by recorded time)
edit table     voltage_mode_edit.csv (5 rows): 2 columns used as edits 1 to 2
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 5 points of table column PackVoltage(1,BMS_Status,vehicle.dbc) (0 s to 3.5 s, each value held until the next point, frames outside the table unchanged), bytes 0-1, little_endian, unsigned
                 5 frames hit, 2 changed, 2 already had the value, 1 after an empty point, first 2026-07-03 15:59:07.000, last 2026-07-03 15:59:08.000
                 values written 350 V to 401.2 V, max rounding error 0 V (0 code)
               edit 2: Mode in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 4 points of table column Mode(1,BMS_Status,vehicle.dbc) (0 s to 3 s, each value held until the next point, frames outside the table unchanged), byte 4 bits 0-3, unsigned
                 5 frames hit, 1 changed, 3 already had the value, 1 too short, first 2026-07-03 15:59:08.000, last 2026-07-03 15:59:08.000
                 values written Idle (code 0) to 7, max rounding error 0 (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

表里两个取值列各成一条改写，对照通道1的0x1E5各帧：

|秒|原文件|写出的|说明|
|---|---|---|---|
|0|`AC 0F 83 FF A0 …`|`AC 0F 83 FF A0 …`|表里仍是401.2与Idle，与原值相同|
|1|`AD 0F 83 FF A1 …`|`AC 0D 83 FF A1 …`|电压350 V＝码3500＝0x0DAC|
|2|`AE 0F 83 FF A2 …`|`15 0E 83 FF A1 …`|电压360.5 V＝码3605＝0x0E15；模式的码由2改成1，它占第4字节的低4位|
|3|`AF 0F 83 FF A7 …`|`AF 0F 83 FF A7 …`|电压是空格子，从这一刻起不改；模式仍是7|
|3.5|`AC 0F 83 FF`|`AC 0F 83 FF`|电压又有了值401.2，与原值相同；这一帧只有4个字节，没有模式|

`table`代替了`field`和值，所以这条改写里不再写`field`、`value`、`points`。`connect`、`outside`、`repeat`、`period`、`origin`、`apply`、`overflow`照样可写，对表里用到的全部列生效。表里是物理值还是原始码由表头说明，见[格子怎样读](#edit-table-cells)。

> 没有改动的表写回去，写出的数据应与原文件完全相同（每一帧都是`already had the value`）。第一次用取值文件时，可以先这样试一遍，确认时刻与信号都对得上。

<a id="edit-table-sources"></a>
### 取值文件怎么来

- **解码导出再改**，就是上面的例子。写回时`sources`要与导出时相同：同样的文件、同样的先后，否则时刻会整体错开。导出时可以用`ranges`只截一段。
- **手写几行**：表头照抄导出的表，只写几个关键时刻，中间用`connect: linear`或`smooth`补上。
- **用别的工具算**：Excel公式、Python、MATLAB写出同样版式的CSV即可。
- **只填要改的行**：把导出的表的取值列清空，只留时刻，再在要改的那几行填值。没有值的格子表示从这一刻起不改。整列都没填时这一列一帧也不改，摘要写`this table column has no values, so it changed no frame`。

表里写的是文件的真实时刻，表里有哪些时刻就改哪一段，配置里不用再写时间。再写`ranges`只是进一步缩小范围。表里写的是一段从0开始的曲线时，用`ranges`或`when`说明放在哪里，并写`origin: range`或`origin: activity`。

<a id="edit-table-layout"></a>
### 表的版式

- 每个信号占两列：`seconds`和取值。取值列的表头说明它是谁：`PackVoltage(1,BMS_Status,vehicle.dbc)`是通道1、报文BMS_Status、`vehicle.dbc`里的PackVoltage。DBC文件名要与配置里这个通道的DBC文件名相同，否则报错，避免拿错表。
- 表头末尾还有`raw`的列，例如`PackVoltage(1,BMS_Status,vehicle.dbc,raw)`，格子里是原始码；解码导出写`values: raw`时自动加上。没有`raw`的列是物理值。一张表里两种列可以都有。
- 各列的行数可以不同。`seconds`与取值都空，表示这一列到此为止，后面不能再有内容；只有取值空、`seconds`有值，表示从这一刻起不改。
- 按字节和位取值的列，表头是`名字(通道,报文ID,bits)`，格子里是原始码时是`名字(通道,报文ID,bits,raw)`。它在报文里的位置写在这条改写的`signals`里，按名字与表头对上，写法与解码导出配置的`signals`相同：

```yaml
edits:                              # 按信号改写报文的原始值
  - table: coolant_edit.csv         # 取值文件；其中一列的表头是coolant_temp(1,0x7E8,bits)
    connect: linear                 # 数值列连直线；文字列与字节串列总是保持
    signals:                        # 按字节和位取值的列各在什么位置
      - name: coolant_temp          # 与表头里的名字相同
        channel: 1                  # 通道
        frame_id: '0x7E8'           # 报文ID
        bits:                       # 位置与换算，与解码导出时写的相同
          byte: 4                   # 从第4字节开始；第一个字节是0
          byte_count: 2             # 占2个字节
          byte_order: big_endian    # 高字节在前（Motorola）
          factor: 0.1               # 物理值＝原始值×0.1－40
          offset: -40               # 物理值＝原始值×0.1－40
```

`signals`的每一项还可以写`choices`，见[状态写文字](#edit-kinds)。

<a id="edit-table-columns"></a>
### 只用其中几列，或几列用不同的连接方式

`columns`写要用的列，写表头全文（末尾有`raw`的也照抄）；省略时用全部列。表头里有逗号，每列单独写一行（写在方括号里时要加引号）。表里有多路选择信号（例如`Page`）时，它不能改，要用`columns`把它排除。几列要用不同的`connect`时，同一个文件写两条`table`，各写各的`columns`：

```yaml
edits:                              # 按信号改写报文的原始值
  - table: vehicle_edit.csv         # 取值文件
    columns:                        # 只取这一列，写表头全文
      - PackVoltage(1,BMS_Status,vehicle.dbc)
    connect: linear                 # 电压连直线
  - table: vehicle_edit.csv         # 同一个文件
    columns:                        # 只取这一列
      - Mode(1,BMS_Status,vehicle.dbc)
```

<a id="edit-table-files"></a>
### 几个文件与time列

- 解码导出超过Excel行数上限时会分成几个文件，`table`写成列表即可，按时间先后写：`table: [vehicle_p1.csv, vehicle_p2.csv]`。
- 导出时写了`datetime: true`，表里每个信号多一列日期时间`time`。写回时程序用每行的`time`减`seconds`得到导出时的0秒，再用它对时刻；各行算出的0秒必须相同，不同就报错。所以改表时**不要动`time`列**，也不要让表格软件改写它。表格软件把它另存成`2026/7/3 15:59`这样的写法时会报错，这时删掉全部`time`列，或重新导出一份再改。
- 什么时候需要`time`列：输入是几个分卷，导出时又只截了后面分卷里的一段。这时`seconds`从那个分卷的日期行算起，与写回整份记录时的0秒不同，要靠`time`对时刻。只有一个输入文件、或导出时没有截取，不需要它。
- 写`origin: range`或`origin: activity`时表里不能有`time`列。

<a id="edit-table-cells"></a>
### 格子怎样读

|格子里是|读成|
|---|---|
|数|表头末尾有`raw`的列是原始码，其余的列是物理值|
|文字|DBC取值表里的文字（按位定位的列用`signals`里的`choices`），换成它的码。首尾的空格不计|
|`AA BB CC`这样的字节串|按先后写进各字节，用于按字节取值的列|
|空|从这一时刻起不改|

- 有的DBC取值表文字本身就像一个数，例如码1的文字是`10`。这时格子里的`10`有两种读法：按数是10，按文字是码1。两种读法得到的码相同就照写，不同就报错，写出两种读法各是什么码，不会悄悄取一种。改法是用`values: raw`重新导出，格子里就只有码。
- `apply: add`、`multiply`时格子里是要加的数或倍数，一律按数读。
- 格子里是原始码而表头没有`raw`时，例如0.6.0按原始码导出的表，在这条改写里写`values: raw`，全部列就都按原始码读，见[用原始码写DBC信号](#edit-values-raw)。

### 在Excel里改表要注意

- 另存时选“CSV UTF-8（逗号分隔）”。存成普通CSV是GBK编码，表头里有中文时读不出来，报`is not UTF-8 text`。
- Excel会去掉数字末尾的0、把很长的数改成科学计数，数值不变就不影响结果；秒数要写到能分清各帧的位数。
- 只改取值列，不要改`seconds`、表头，也不要给整张表排序。
- 表很大时要占内存，每个点大约16字节，计入[`execution.memory_budget_bytes`](execution.md)。超出时报错并提示调大它，转换配置里也能写这个字段。

<a id="edit-wave"></a>
## 内置波形：wave

`wave`按公式给出每一刻的值，不用列点。`type`选波形，其余键是它的参数。公式里的t是这一帧的时刻，从`origin`算起，省略时与[取值表的秒数](#edit-time)口径相同。

|`type`|参数（没注明的必填）|每一帧写什么|
|---|---|---|
|`sine` 正弦|`amplitude`振幅，`period`周期，`offset`中心值（省略0），`phase`（省略0）|offset＋amplitude×sin(2π×t÷period＋phase)|
|`pulse` 方波、脉冲|`low`、`high`，`period`周期，`duty`高值占一个周期的多少，大于0小于1（省略0.5），`phase`|每个周期先在`high`停duty×period，其余时间在`low`|
|`saw` 锯齿、三角|`low`、`high`，`period`周期，`rise`上升占一个周期的多少，0至1（省略0.5），`phase`|每个周期先用rise×period从`low`直线升到`high`，其余时间直线降回`low`。省略`rise`是三角波，1是只升的锯齿，0是只降的锯齿|
|`exp` 指数趋近|`from`起始值，`to`最终值，`tau`时间常数|to＋(from－to)×e^(－t÷tau)，过一个`tau`走完约63%；t小于0的帧不改|
|`noise` 噪声|`mean`均值与`sigma`标准差（正态分布），或`min`与`max`（均匀分布），两组写一组；`seed`种子（省略时用这条改写的序号）|每一帧取一个随机数|

- `period`、`tau`写秒数或带单位的时长（`2s`、`500ms`），要大于0。`phase`的单位是度，把波形往前提phase÷360个周期。其余参数是物理值，单位与信号相同；写了`values: raw`时是原始码。
- 波形在每一刻都有值，所以在这条改写的全部帧上起作用；只想用在一段时间里时，写`ranges`或`when`。它不与`connect`、`outside`、`repeat`、顶层的`period`同写。
- 梯形、台阶没有单独的波形，用`points`写几个点，需要时加`repeat`。

把`vehicle.asc`的车速换成下面几种波形，各帧写出的值（km/h）：

|`wave`|0.25秒|0.75秒|1.25秒|1.75秒|2.25秒|
|---|---|---|---|---|---|
|`{type: sine, offset: 50, amplitude: 20, period: 2s, phase: 45}`|70|50|30|50|70|
|`{type: pulse, low: 20, high: 80, period: 2s, duty: 0.25}`|80|20|20|20|80|
|`{type: saw, low: 0, high: 60, period: 2s}`|15|45|45|15|15|
|`{type: exp, from: 100, to: 20, tau: 1s}`|82.3|57.79|42.92|33.9|28.43|

例如方波一行：一个周期2秒，前2×0.25＝0.5秒是80，所以0.25秒与2.25秒（下一个周期的0.25秒）是80，其余是20。

**噪声可以重复。** 输入文件、配置和`seed`都相同时，每次运行写出的数都相同；换一个`seed`得到另一组数。省略`seed`时，用这条改写在摘要里的序号当种子：`edit 1`用1，`edit 2`用2（取值文件展开的各条也算在序号里），所以几条省略`seed`的噪声互不相关，摘要里写出实际用的种子。增删、调换前面的改写会改变序号，噪声也跟着变；想让结果不随这些而变，就自己写`seed`。两条明写同一个`seed`时，用的是同一组随机数。

<a id="edit-apply"></a>
## 与原值相加、相乘：apply

|`apply`|写进报文的是|用来做|
|---|---|---|
|`set`（省略时）|取到的值，替换原值|按设计好的曲线替换|
|`add`|原值＋取到的值|整体偏移、随时间漂移、叠加纹波或噪声|
|`multiply`|原值×取到的值|增益误差、渐变到0；取到的值是倍数，没有单位|

`value`、`points`、`table`、`wave`、`from`都可以相加、相乘；`raw`、状态文字和字节串只能替换。几种常见写法：

- 整体偏高5 V：`value: 5`加`apply: add`。`vehicle.asc`的401.2 V变成406.2 V。
- 一分钟里慢慢漂高5 V：`points: [[0, 0], [60, 5]]`、`connect: linear`、`outside: hold`，加`apply: add`。
- 两秒内渐变到0：`points: [[0, 1], [2, 0]]`、`connect: linear`、`outside: hold`，加`apply: multiply`。
- 叠加噪声：`wave: {type: noise, mean: 0, sigma: 0.5}`加`apply: add`。

**同一个信号写几条改写时，按列出的先后依次作用**：`add`、`multiply`以前面几条改写之后的值为原值。`data/can/signals/edit-wave.yaml`先把电压换成400 V，再叠加振幅10 V的正弦；第三条把车速换成锯齿波：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；改写按它找信号的位置
      '1': vehicle.dbc           # 通道1的报文按这份DBC找信号
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: vehicle_wave           # 输出报文文件名，不含扩展名
    edits:                       # 几条改写按列出的先后依次作用
      - field:                   # 第1条：电压先换成400 V
          frame_id: '0x1E5'      # BMS_Status报文
          signal: PackVoltage    # 里面的电压信号
        value: 400               # 定值400 V
      - field:                   # 第2条：在第1条的结果上叠加正弦
          frame_id: '0x1E5'      # BMS_Status报文
          signal: PackVoltage    # 与第1条是同一个信号
        wave:                    # 内置波形
          type: sine             # 正弦：offset＋amplitude×sin(2π×t÷period)
          amplitude: 10          # 振幅10 V
          period: 4s             # 4秒一个周期
        apply: add               # 与这一帧当前的值相加；省略时是替换
      - field:                   # 第3条：车速换成锯齿波
          frame_id: '0x2AE'      # VCU1报文
          signal: VehSpd         # 里面的车速信号
        wave:                    # 内置波形
          type: saw              # 锯齿：从low直线升到high，再回到low
          low: 0                 # 最低0 km/h
          high: 60               # 最高60 km/h
          period: 2s             # 2秒一个周期
          rise: 1                # 整个周期都在上升，到头直接落回low；省略为0.5，是三角波
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-wave.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  vehicle_wave.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091240_477036.txt
html report    <结果目录>\conversion_report_20261228_091240_477036.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
                 5 frames hit, 5 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.500
               edit 2: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, add to the value in the frame, from wave sine (amplitude 10 V, period 4 s, offset 0 V, phase 0 deg), bytes 0-1, little_endian, unsigned
                 5 frames hit, 3 changed, 2 already had the value, first 2026-07-03 15:59:07.000, last 2026-07-03 15:59:09.500
                 values written 390 V to 410 V, max rounding error 0.0289322 V (0.289322 code)
               edit 3: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set from wave saw (low 0 km/h, high 60 km/h, period 2 s, rise 1, phase 0 deg), bytes 0-1, big_endian, unsigned
                 7 frames hit, 7 changed, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:09.250
                 values written 7.5 km/h to 52.5 km/h, max rounding error 0 km/h (0 code)
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

电压各帧（通道1的0x1E5）：

|秒|400＋10×sin(2π×t÷4)|写出的电压（V）|第0、1字节|
|---|---|---|---|
|0|400＋0|400|`A0 0F`|
|1|400＋10|410|`04 10`|
|2|400＋0|400|`A0 0F`|
|3|400－10|390|`3C 0F`|
|3.5|400－7.0711＝392.9289|392.9|`59 0F`|

系数是0.1，392.9289 V写不进去，取最近的392.9 V，差0.0289 V，就是摘要第2条里的`max rounding error 0.0289322 V (0.289322 code)`。第2条的`2 already had the value`是0秒与2秒：正弦正好是0，加上以后没有变。

车速每帧按锯齿算：0.25秒是60×0.25÷2＝7.5 km/h（码750＝`02 EE`），0.75秒22.5，1.25秒37.5，1.75秒52.5，2.25秒回到7.5。

相加、相乘时有两种帧不改，各自计数，因为原值没有意义，不能拿来计算：

- 原值是DBC取值表标为无效的码（例如Invalid），或浮点信号的NaN、无穷大；
- 原值本身超出DBC的最小、最大值，多半是没有登记的初始值或无效标记。

写了`values: raw`时按原始码计算，不做这两项检查。

<a id="edit-kinds"></a>
## 值写成什么

|要写的|怎样写|能用在哪里|
|---|---|---|
|物理值|数，例如`400`、`-12.5`|DBC信号；写了`factor`、`offset`的`bits`位置|
|状态文字|DBC取值表里的文字，例如`Charging`；`bits`位置先写`choices`给出码与文字的对应|`value`、`points`、取值文件的格子；只能替换，只能用`previous`连接|
|原始码|数，或带引号的文字`'0x0FA0'`、`'0b101'`|`raw`；没有写`factor`、`offset`的`bits`位置；取值文件里表头末尾有`raw`的列；其余地方要写`values: raw`|
|字节串|空格隔开的两位十六进制数，例如`'AA BB CC'`，按帧里的先后写进各字节|`bits`里按字节定位、2至64个字节的位置|

**`bits`位置写状态文字**，用`choices`列出码与文字（DBC信号的文字取自DBC，不写`choices`）：

```yaml
edits:                        # 按信号改写报文的原始值
  - field:                    # 要改的位置
      channel: 1              # 通道
      frame_id: '0x1E5'       # 报文ID
      bits:                   # 按字节和位定位
        byte: 4               # 第4字节
        bit: 0                # 从最低位开始
        bit_count: 4          # 占4位
    choices: [[0, Idle], [1, Charging], [2, Discharging]]   # 每项是[码, 文字]
    points:                   # 取值表；有了choices，值可以写文字
      - [0, Charging]         # 0秒起写Charging，即码1
      - [2, Idle]             # 2秒起写Idle，即码0
    outside: hold             # 2秒以后一直保持Idle
```

<a id="edit-values-raw"></a>
### 用原始码写DBC信号：values: raw

DBC信号的`points`、`wave`、`from`里，数默认是物理值。写`values: raw`后，这条改写里的数全是原始码：不乘系数，不查DBC的最小、最大值，DBC取值表里的文字也不能写。例如电压写码4000与4200（400 V与420 V）：

```yaml
edits:                        # 按信号改写报文的原始值
  - field:                    # 要改的信号
      frame_id: '0x1E5'       # BMS_Status报文
      signal: PackVoltage     # 里面的电压信号，系数0.1
    values: raw               # 下面的数是原始码；省略时是物理值
    points:                   # 取值表
      - [0, 4000]             # 码4000，即400 V
      - [2, '0x1068']         # 码也可以写十六进制文字；0x1068＝4200，即420 V
    outside: hold             # 2秒以后保持
```

取值文件一般不用写它：解码导出时写了`values: raw`的表，表头末尾有`raw`，程序直接按原始码读。用到了这样的列又写`values: physical`时会报错，删去`values`即可。

> **0.6.0按原始码导出的表，表头末尾没有`raw`，写回时必须在改写里写`values: raw`。** 这种表与物理值的表头相同，程序分不出来；漏写时不报错，表里的码会被当成物理值写进去。例如码4012（401.2 V）被当成4012 V，写成码40120（`B8 9C`）。写回后看一眼摘要的`values written`：写对时是`code 4012 to code 4015`，漏写时是`4012 V to 4015 V`。也可以重新导出一份，新导出的表头有`raw`。

十六进制、二进制文字按位的样子读：有符号的信号上，最高位是1的就是负数，例如16位有符号电流写`'0xFF38'`是码－200。要加引号：不加引号的`0xFF38`是数65336，16位有符号放不下，会报错，报错里提示加引号就是码−200。

<a id="edit-bytes"></a>
## 直接写字节和位

DBC里没有的报文，或者只想把某个字节写成某个十六进制数时，用`bits`定位，不需要DBC。`data/can/signals/edit-bytes.yaml`改经典报文`0x700`的三处，再改CAN FD报文`0x123`里连续的12个字节：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: bytes.asc             # 输入文件；几处都按字节和位定位，不用写DBC
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: bytes_edited           # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - field:                   # 第1条：一个字节，随时间变化
          channel: 1             # 没有DBC时要写通道
          frame_id: '0x700'      # 报文ID
          bits:                  # 按字节和位定位
            byte: 0              # 第0字节；第一个字节是0
        points:                  # 值是原始码，可以写十六进制文字（要加引号）
          - [0, '0x00']          # 0秒起写00
          - [1, '0xAA']          # 1秒起写AA
          - [3, '0x00']          # 3秒写回00
      - field:                   # 第2条：一个字节里的几位
          channel: 1             # 通道
          frame_id: '0x700'      # 报文ID
          bits:                  # 按字节和位定位
            byte: 1              # 第1字节
            bit: 2               # 从这个字节的第2位开始；最低位是第0位
            bit_count: 3         # 占3位，即第2、3、4位；只改一位时不用写
        raw: '0b101'             # 这三位写成101
      - field:                   # 第3条：连续几个字节，按先后写
          channel: 1             # 通道
          frame_id: '0x700'      # 报文ID
          bits:                  # 按字节和位定位
            byte: 2              # 从第2字节开始
            byte_count: 3        # 占3个字节
        raw: 'AA BB CC'          # 第2、3、4字节依次写成AA、BB、CC
      - field:                   # 第4条：CAN FD报文里超过8个字节的一段
          channel: 1             # 通道
          frame_id: '0x123'      # 16个字节的CAN FD报文
          bits:                  # 按字节和位定位
            byte: 4              # 从第4字节开始
            byte_count: 12       # 占12个字节；超过8个字节时值只能写成一串字节
        points:                  # 字节串也可以随时间变化，每个值保持到下一个点
          - [1, 'A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB']   # 1秒起写这12个字节
          - [3, null]            # 3秒起不再改，保持原来的字节
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-bytes.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  bytes_edited.asc  8 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091242_241875.txt
html report    <结果目录>\conversion_report_20261228_091242_241875.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: bits (byte 0, unsigned, value = raw) in frames 0x700 on channel 1, set from 3 points (0 s to 3 s, each value held until the next point, frames outside the table unchanged)
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
                 values written 0 to 170, max rounding error 0 (0 code)
               edit 2: bits (byte 1 bits 2-4, unsigned, value = raw) in frames 0x700 on channel 1, set to code 5 (0x5) = 5
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
               edit 3: bits (bytes 2-4) in frames 0x700 on channel 1, set to AA BB CC
                 4 frames hit, 4 changed, first 2026-07-03 15:59:06.000, last 2026-07-03 15:59:09.000
               edit 4: bits (bytes 4-15) in frames 0x123 on channel 1, set from 2 points (1 s to 3 s, each value held until the next point, frames outside the table unchanged)
                 4 frames hit, 2 changed, 2 outside the table, first 2026-07-03 15:59:07.500, last 2026-07-03 15:59:08.500
                 values written A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
note           counters and checksums of edited frames were kept as they were, so their checksums may no longer match
```

<!-- convert-file: bytes_edited.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  700             Rx   d 8 00 16 AA BB CC 06 07 08
   0.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F
   1.000000 1  700             Rx   d 8 AA 16 AA BB CC 06 07 08
   1.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
   2.000000 1  700             Rx   d 8 AA 16 AA BB CC 06 07 08
   2.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 A0 A1 A2 A3 A4 A5 A6 A7 A8 A9 AA AB
   3.000000 1  700             Rx   d 8 00 16 AA BB CC 06 07 08
   3.500000 CANFD 1 Rx 123 0 0 a 16 00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F
End TriggerBlock
```

原文件的`0x700`每帧都是`01 02 03 04 05 06 07 08`，`0x123`每帧都是`00 01 02 … 0F`。对照写出的文件：

- 第0字节：0秒写`00`，1、2秒写`AA`，3秒写回`00`。
- 第1字节原来是`02`，即二进制0000 0010。第2、3、4位写成101，其余位不动，得到0001 0110，即`16`。
- 第2至4字节：`AA BB CC`。
- `0x123`的第4至15字节：0.5秒在第一个点以前，不改；1.5、2.5秒写成给的12个字节；3秒的空点以后不改，所以3.5秒是原来的字节。

摘要里的码写成十进制，第1条的`0 to 170`就是`00`到`AA`。

按字节写值的规则：

- 不超过8个字节的位置，值可以写成一个数（多于1个字节时要写`byte_order`），也可以写成字节串（按先后写，不涉及字节序）。超过8个字节的位置只能写字节串。
- 字节串的个数要等于`byte_count`。定值写在`raw`里，随时间变化的写在`points`或取值文件里。一条改写里不能一部分写数、一部分写字节串。

<a id="edit-overflow"></a>
## 取整与越界：overflow

**取整。** 取值表连出来的值、波形的值、相加相乘的结果，多半不会恰好落在一个原始码上，程序取最近的原始码（正好在两个码中间时取偶数那个），摘要写出最大差多少（`max rounding error`）。IEEE浮点信号取最近的浮点数，不写这一项。定值`value`替换原值时不取整，必须恰好能写。

**越界。** 算出的值超出能写的范围时，按`overflow`处理：

|`overflow`|怎样处理|
|---|---|
|`error`（省略时）|报错，这次运行不留下任何输出文件。报错写出是哪条改写、哪个时刻、算出的值和允许的范围|
|`clamp`|写最近的能写的值，摘要里计数（`clamped`）|

“能写的范围”是：DBC信号为DBC的最小、最大值，并且不是DBC取值表标为无效的码；DBC没有写范围的信号、`bits`位置、写了`values: raw`的改写，只看位数放得下。取值表里写的点本身越界时，检查配置时就报错，不用等到运行；点上明写DBC取值表里标为无效的码是允许的，照写。

`overflow`用于`points`、`table`、`wave`、`from`，以及写了`apply: add`、`multiply`的`value`。

<a id="edit-fields"></a>
## 全部字段

下面是`edits`每一项能写的键。`field`、`signal`、`table`写其中一个；`value`、`raw`、`points`、`wave`、`from`也只写一个，写了`table`时都不写。

|字段|类型|必填|省略时|写什么|
|---|---|---|---|---|
|`field`|对象|与`signal`、`table`三选一|—|要改的位置：`frame_id`加`signal`或`bits`，可写`channel`，见[改哪里](#edit-position)|
|`signal`|字符串|同上；只在分析配置里|—|`signals`里定义的信号名，见[分析配置里的写法](#edit-when-fields)|
|`table`|字符串或列表|同上|—|取值文件的路径，或几个路径的列表；相对路径从本配置文件所在目录算，见[用取值文件改写](#edit-table)|
|`value`|数或字符串|取值来源写一个|—|固定的物理值，或状态文字|
|`raw`|整数、数或字符串|同上|—|固定的原始码，或字节串；浮点信号写浮点数|
|`points`|列表|同上|—|取值表`[[时刻, 值], …]`，至少一个点；值写`null`表示从这一刻起不改，见[按取值表改写](#edit-points)|
|`wave`|对象|同上|—|内置波形：`type`加它的参数，见[内置波形](#edit-wave)|
|`from`|字符串|同上；只在分析配置里|—|别的信号或派生量的名字，见[写入别的信号或派生量的值](#edit-from)|
|`apply`|字符串|否|`set`|`set`替换，`add`相加，`multiply`相乘，见[与原值相加、相乘](#edit-apply)|
|`values`|字符串|否|`physical`|`physical`：数是物理值；`raw`：数是原始码，见[用原始码写DBC信号](#edit-values-raw)。取值文件里表头末尾有`raw`的列总是原始码，不用写|
|`choices`|列表|否|没有文字|`[[码, 文字], …]`，只与`field`的`bits`一起写；码是整数，码与文字都不能重复|
|`connect`|字符串|否|`previous`|`previous`保持，`linear`连直线，`smooth`连平滑曲线；用于`points`、`table`|
|`outside`|字符串|否|`keep`|`keep`表的时间以外不改，`hold`保持两端的值；用于`points`、`table`|
|`repeat`|`forever`或正整数|否|放一遍|放几遍；用于`points`、`table`|
|`period`|数或字符串|否|首末两点的间隔|一遍的时长，秒数或带单位的时长；只与`repeat`一起写|
|`origin`|字符串|否|`file`|从哪一刻算0：`file`、`range`（转换配置）、`activity`（分析配置），见[从哪一刻算0](#edit-origin)；用于`points`、`table`、`wave`|
|`overflow`|字符串|否|`error`|越界时`error`报错、`clamp`取最近的能写的值，见[取整与越界](#edit-overflow)|
|`columns`|列表|否|全部取值列|只取这些列，写表头全文；只与`table`一起写|
|`signals`|列表|表里有按位取值的列时|—|这些列的位置：`name`、`frame_id`、`bits`必填，可写`channel`、`choices`、`unit`；只与`table`一起写|
|`ranges`|列表|否|改整个文件|只在转换配置里：只改这些时间段里的帧，每项`start`、`end`，写法与顶层[`ranges`](frame-convert.md#convert-range)相同，不写段名；包含起点、不含终点|
|`when`|对象|否|写出的全部帧都改|只在分析配置里：`{rule: 规则名}`或`{window: 窗口名}`，见[when的起止](#edit-when-span)|

<a id="edit-hit"></a>
## 哪些帧会被改

- 通道、报文ID（与DBC里的帧类型）相符，并且落在这条改写的`ranges`或`when`里（省略时整个文件）的帧，叫“命中”。`ranges`包含起点、不含终点，按文件里记录的精确时刻判断。
- 命中的帧里，下面几种不改：比这个信号所占的字节短的帧（不补长）；多路复用的信号，不在本分支的帧；`bits`写了`only_if`时，不满足条件的帧；取值表的时间以外（`outside: keep`）和空点之后的帧；`from`的来源在这一刻没有有效值的帧；相加、相乘时原值无效或超出DBC范围的帧。
- 原值已经等于要写的值，算命中、不算改了。
- 截取了时间段（顶层`ranges`）或筛选了报文（`filter`）时，只看写出的帧。

**改写不增加、不减少帧，值只在已有的帧上变。** 取值表里的点比报文来得密时，两帧之间的点落不到任何一帧上。例如电压每秒一帧，而表里写了0、0.2、0.4、1、1.5、2秒六个点（保持方式），0.2、0.4、1.5秒的值写不出来，摘要提示`unused points: 3 of 6 had no effect, …`。要让值变得更快，得先有更密的报文。

**几条改写**按列出的先后应用。同一帧上同一个信号被几条命中时，`apply: set`（省略时）的以后面的为准，前面那条的“被覆盖”计数加1；`add`、`multiply`在前面的结果上继续算。位置不同的两个信号所占的位有重叠时报错（多半是写错了信号）。

<a id="edit-counts"></a>
## 摘要与转换记录里的计数

每条改写一行说明（信号、所在报文与位、写入的值怎么来），下一行是计数：

|摘要的写法|记录里的标签|含义|
|---|---|---|
|`frames hit`|`frames hit`|命中的帧数|
|`changed`|`changed`|实际改了的帧数（与这条改写前一刻的内容相比）|
|`already had the value`|`already set`|原值已经等于要写的值的帧数|
|`outside the table`|`outside table`|在取值表的时间以外、没有改的帧数；表的最后一个点是空点时，它之后的帧也计在这里。全部帧都在这里时，多半是时刻的口径弄错了，见[时刻怎么写](#edit-time)|
|`after an empty point`|`empty point`|在空点之后、下一个有值的点以前，没有改的帧数；表的最后一个点是空点时，它之后的帧不计在这里，计在`outside the table`|
|`before the start of the wave`|`before the start`|指数波形开始以前、没有改的帧数|
|`without a value of the source`|`no source value`|`from`的来源在这一刻没有有效值、没有改的帧数|
|`with an invalid original value`|`original invalid`|相加、相乘时原值是无效码、没有改的帧数|
|`with an original value outside the DBC range`|`original out of range`|相加、相乘时原值超出DBC范围、没有改的帧数|
|`on another multiplexer page`|`other mux page`|多路复用不属于这个信号分支的帧数|
|`not matching only_if`|`not only_if`|`bits`的`only_if`不满足的帧数|
|`too short`|`too short`|比信号所占的字节短、跳过的帧数|
|`overridden by a later edit`|`overridden`|写好以后又被后面同一信号的改写覆盖的帧数|
|`clamped`|`clamped`|写了`overflow: clamp`，值被压到能写的范围里的帧数|
|`first`、`last`|`first change`、`last change`|第一帧、最后一帧改写的时间，写文件里记录的时间|

为0的项不写。命中的帧数等于从`changed`到`too short`各项之和；`overridden`、`clamped`另外计数，不参与相加。

值随时间变化，或写了`apply: add`、`multiply`时，下面还有几行：

|摘要的写法|记录里的标签|含义|
|---|---|---|
|`values written 350 V to 401.2 V`|`values`|实际写进报文的最小值与最大值；写了`values: raw`时写成`code 4012 to code 4015`|
|`max rounding error 0.0289322 V (0.289322 code)`|`max rounding`|取整最多差多少：先写物理值，括号里是差多少个原始码|
|`unused points`|`unused points`|取值表里有几个点没有起作用，以及原因|
|`note`|`note`|取值文件的这一列一个值也没有|

用了取值文件时，`edit table`一行写出文件名、行数，以及它的各列是第几条到第几条改写；这时屏幕摘要最多列20条改写，转换记录里列全。

转换记录里还有[校正](#edit-fix)的计数。再运行一次本章开头的`edit.yaml`，它的转换记录是：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit.yaml --output 结果目录
```

<!-- convert-record -->
```text
Chronaxis conversion record
created        2026-12-20 00:58:13 +08:00

input          data/can/signals/edit.yaml
source files   1
  1  <examples>\data\can\signals\vehicle.asc

output folder  <结果目录>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)

edits          1
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
  edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set to 400 V = code 4000 (0x0FA0), bytes 0-1, little_endian, unsigned
    frames hit    5
    changed       5
    already set   0
    first change  2026-07-03 15:59:06.000
    last change   2026-07-03 15:59:09.500

protection     2
  protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15), checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7
    checksum     recalculated in 4 frames
    counter      renumbered in 0 frames
    too short    1 frame skipped: shorter than the counter or checksum byte
    source file  0 of 4 checksums do not match the algorithm, 0 counter gaps
  protection 2: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
    checksum     recalculated in 0 frames
    counter      renumbered in 0 frames
    source file  0 of 7 checksums do not match the algorithm, 0 counter gaps

output files   1
  vehicle_400V.asc
    sources    vehicle.asc
    frames     22
    from       2026-07-03 15:59:06.000
    to         2026-07-03 15:59:09.500
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
```

改写后的文件可以这样核对：`chronaxis can compare 原文件 改后文件`应只报被改的那些帧“内容不同”，帧数与时间都相同（见[两份报文文件逐帧比对](frame-compare.md)）；`chronaxis can decode`把两份都解出来，目标信号在改写的时间里等于写入值，其余信号不变（见[报文解码导出CSV](frame-decode.md)）。

<a id="edit-fix"></a>
## 改写后校正计数器与校验码

> **不打开校正时，改过的帧校验码不对。** 很多报文带计数器（每帧加1）和校验码（由其余字节算出），接收方据此判断报文是否有效。改写只换信号所占的位，计数器、校验码保持原值，所以改过的帧在接收方看来校验码错了。要让改后的文件仍然有效，打开校正：写`fix_counter_checksum: true`，并在`protection`里写明哪些报文带计数器、校验码及算法。要故意写错的校验码做故障注入时，不打开校正。

校正在转换配置与分析配置里的写法相同，都写在`outputs.can_frames`下。

不打开校正时，摘要最后一行提醒这一点。下例与[前面`edit.yaml`的改写](#edit-file)相同，只是没有打开校正：

<!-- convert-run -->
```python
from chronaxis import convert_can_files

voltage = {'frame_id': '0x1E5', 'signal': 'PackVoltage'}
result = convert_can_files(['data/can/signals/vehicle.asc'], '结果目录', name='plain', edits=[{'field': voltage, 'value': 400}],
                           dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print(result.details['edit_note'])
print([line.split()[-1] for line in result.files[0].read_text().splitlines() if ' 1  1E5 ' in line and ' d 8 ' in line])
```

<!-- convert-output -->
```text
counters and checksums of edited frames were kept as they were, so their checksums may no longer match
['91', '8E', '8B', '84']
```

第二行是通道1上各个8字节的0x1E5帧的最后一个字节，即校验码：仍是原文件的91、8E、8B、84，按改后的字节算应是9D、9B、99、93（`edit.yaml`打开校正时写出的值）。

### protection的写法

DBC里没有写校验码怎样算，所以要逐个报文写明。`protection`每个报文一项：

|字段|必填|省略时|写什么|
|---|---|---|---|
|`frame_id`|是|—|报文ID|
|`channel`|否|配了DBC、DBC里有这个报文的全部通道|报文所在的通道|
|`counter`|是|—|计数器信号在DBC里的名字；可以是任意位数，到DBC写的最大值后回到最小值（如`[0|15]`就是0至15后回到0）。DBC没写范围时取位数能放下的全部码|
|`checksum`|是|—|校验码信号在DBC里的名字；这一版只支持单独占满一个字节的8位信号|
|`algorithm`|是|—|校验算法，见下表|
|`polynomial`、`init`、`xor_out`|`crc8`时是|—|crc8的生成多项式、初值、结果再异或的值，0至255的整数，也可写文字`'0x1D'`|
|`reflect`|否|`false`|`crc8`时是否按位反转输入字节与结果|
|`bytes`|否|校验码所在字节以外的全部字节|参与计算的字节`[起, 止]`，两端都含，例如`[0, 6]`；不能包含校验码所在的字节|

|`algorithm`|怎样算|例|
|---|---|---|
|`sum_xor_ff`|参与计算的字节相加取低8位，再与0xFF异或|DBC注释常写作“(Byte0+Byte1…+Byte6) XOR 0xFF”|
|`sum`|参与计算的字节相加取低8位|—|
|`xor`|参与计算的字节逐个异或|—|
|`crc8`|8位CRC，另写`polynomial`、`init`、`xor_out`，可写`reflect: true`|SAE J1850：0x1D、0xFF、0xFF；AUTOSAR CRC8H2F：0x2F、0xFF、0xFF|

以`edit.yaml`写出的第一帧为例：第0至6字节`A0 0F 83 FF A0 41 50`相加是0x362，取低8位0x62，再与0xFF异或得0x9D，就是写出的校验码。

### 校正做了什么

一帧里先套用改写，再定计数器，最后算校验码（校验码把计数器所在的字节也算进去）。

- **校验码**：只在内容有变化的帧上重算——被改写的帧，或计数器被改了的帧。内容没变的帧保持原样，原来就不对的也不改。
- **计数器**：在每个输出文件里，每个列出的报文从第一帧的原计数值开始逐帧加1循环。原来就连续的不会变；原文件丢了帧、计数器接不上时，接不上处以后的帧都改成接续的值，没被改写的帧也会被改，摘要写出改了几帧。
- 帧比计数器或校验码所在的字节（或`bytes`的末字节）短时，那一项跳过并计数：`edit.yaml`的例子里3.5秒那帧只有4个字节，只改了电压。
- 几个输出文件（每个源文件一个、切成几份）各自从自己的第一帧接续。

随册的`vehicle_gap.asc`是`vehicle.asc`丢了1.25秒那帧VCU1的版本，VCU1的计数器是0、1、3、4、5、6。`data/can/signals/edit-range.yaml`只把[0, 0.5)秒里的车速改成100 km/h：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: vehicle_gap.asc       # 1.25秒那帧VCU1丢了的文件
    dbc_by_channel:              # 各通道的DBC；改写按它找信号的位置
      '1': vehicle.dbc           # 通道1的报文按这份DBC找信号
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: speed_100              # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - field:                   # 要改的信号
          frame_id: '0x2AE'      # VCU1报文
          signal: VehSpd         # 里面的车速信号
        value: 100               # 写成100 km/h
        ranges:                  # 只改这段时间里的帧
          - start: vehicle_gap.asc@0    # 起点（包含）：文件里记录的第0秒
            end: vehicle_gap.asc@0.5    # 终点（不含）：第0.5秒
    fix_counter_checksum: true   # 改写后校正计数器与校验码
    protection:                  # 带计数器、校验码的报文及算法
      - frame_id: '0x2AE'        # VCU1报文
        counter: VCU_Counter     # 计数器信号
        checksum: VCU_Checksum   # 校验码信号
        algorithm: sum_xor_ff    # 第0至6字节相加取低8位，再与0xFF异或
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/signals/edit-range.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  speed_100.asc  21 frames  2026-07-03 15:59:06.000 ~ 15:59:09.500
record         <结果目录>\conversion_record_20261228_091247_499577.txt
html report    <结果目录>\conversion_report_20261228_091247_499577.html
file order     merge_by_time (frames sorted by recorded time)
edits          edit 1: VehSpd in VCU1 (0x2AE) of vehicle.dbc on channel 1, set to 100 km/h = code 10000 (0x2710), bytes 0-1, big_endian, unsigned, 1 time range
                 1 frame hit, 1 changed, first 2026-07-03 15:59:06.250, last 2026-07-03 15:59:06.250
protection     protection 1: VCU1 (0x2AE) on channel 1: counter VCU_Counter (byte 6 bits 0-3, 0 to 15), checksum VCU_Checksum (byte 7), sum_xor_ff over every byte except byte 7
                 checksum recalculated in 5 frames, counter renumbered in 4 frames
                 source file: 0 of 6 checksums do not match the algorithm, 1 counter gap
note           counters and checksums were corrected for the messages listed in protection: checksums were recalculated only in frames whose content changed
```

<!-- convert-file: speed_100.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
   0.000000 1  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.100000 1  3E8             Rx   d 8 00 34 12 00 00 00 00 00
   0.200000 1  3E9             Rx   d 8 00 00 C0 3F 00 00 00 00
   0.250000 1  2AE             Rx   d 8 27 10 9F 38 00 00 00 F1
   0.300000 1  700             Rx   d 8 01 02 03 04 05 06 07 08
   0.400000 2  1E5             Rx   d 8 AC 0F 83 FF A0 41 50 91
   0.600000 1  7E8             Rx   d 8 00 00 00 00 04 E7 00 00
   0.750000 1  2AE             Rx   d 8 0D CA 9F 38 00 00 01 50
   1.000000 1  1E5             Rx   d 8 AD 0F 83 FF A1 41 51 8E
   1.100000 1  3E8             Rx   d 8 01 64 00 00 00 00 00 00
   1.750000 1  2AE             Rx   d 8 0D D4 9F 38 00 00 02 45
   2.000000 1  1E5             Rx   d 8 AE 0F 83 FF A2 41 52 8B
   2.100000 1  3E8             Rx   d 8 00 35 12 00 00 00 00 00
   2.200000 1  3E9             Rx   d 8 00 00 80 BE 00 00 00 00
   2.250000 1  2AE             Rx   d 8 0D D9 9F 38 00 00 03 3F
   2.600000 1  7E8             Rx   d 8 00 00 00 00 03 20 00 00
   2.750000 1  2AE             Rx   d 8 0D DE 9F 38 00 00 04 39
   3.000000 1  1E5             Rx   d 8 AF 0F 83 FF A7 41 53 84
   3.100000 1  3E8             Rx   d 8 02 00 00 00 00 00 00 00
   3.250000 1  2AE             Rx   d 8 0D E3 9F 38 00 00 05 33
   3.500000 1  1E5             Rx   d 4 AC 0F 83 FF
End TriggerBlock
```

只有0.25秒那帧落在[0, 0.5)里，车速改成`27 10`（10000＝0x2710，Motorola字节序高字节在前）、校验码重算为F1。0.75秒那帧没被改写、计数器1也接得上，保持原样。1.75秒以后的四帧没被改写，但计数器原来是3、4、5、6，接不上前面的1，被改成2、3、4、5，校验码随之重算：摘要里`counter renumbered in 4 frames`，原文件核对`1 counter gap`。

### 先拿原文件核对算法

写出时，每个列出的报文的每一帧先用原来的字节按所写算法算一遍，与原校验码比；计数器也看原来是否逐帧加1。摘要和转换记录按报文写出“原文件里有几帧校验码与所写算法不符（`source file: N of M checksums do not match the algorithm`）、计数器有几处不连续（`counter gaps`）”。不符的帧多于一半时另起一行醒目的`WARNING`，提示算法、参与计算的字节或信号可能写错了；仍按所写算法校正。下例故意把BMS_Status的算法写成`sum`：

<!-- convert-run -->
```python
from chronaxis import convert_can_files

bms = {'frame_id': '0x1E5', 'counter': 'BMS_Counter', 'checksum': 'BMS_Checksum', 'algorithm': 'sum'}
result = convert_can_files(['data/can/signals/vehicle.asc'], '结果目录', name='wrong_sum', fix_counter_checksum=True, protection=[bms],
                           edits=[{'field': {'frame_id': '0x1E5', 'signal': 'PackVoltage'}, 'value': 400}],
                           dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print(result.details['protection'][0]['warning'])
```

<!-- convert-output -->
```text
in the original file 4 of 4 frames of BMS_Status (0x1E5) on channel 1 do not match checksum sum: the algorithm, the bytes or the counter and checksum signals in protection may be wrong
```

### 几个分卷按时间排时计数器会被重排

几个分卷默认按记录时间排在一起（[`merge_by_time`](frame-convert.md#convert-file-merge)）。相邻分卷记录的时间有重叠时，两份文件的帧在重叠的那段交错排列，同一报文的计数器看起来就不连续了；打开校正时，这些帧会被重排。这是文件的记录时间造成的，不是改写的问题。一次实测：十个连续记录的真实BLF，相邻文件有160至210毫秒的重叠，按时间排时VCU1的计数器有201处不连续，打开校正重排了262帧；来源写`file_merge: move_to_follow`（后一个文件整体挪到前一个文件之后）后是0处。改写分卷并打开校正时，建议来源写`file_merge: move_to_follow`，或按源文件分开写出（每个输出文件各自接续）。

### 校正的几条规则

- `fix_counter_checksum`与`protection`只用于改写：没写`edits`时写了报错（写`false`也一样）。
- 开关为`true`时必须写`protection`：DBC里没有算法，不能猜；写了`protection`而开关不是`true`也报错，避免以为它起了作用。
- 打开校正又改写了计数器或校验码本身（所占的位有重叠）时报错；要写自己的计数器或校验码时关掉校正。
- `protection`里的信号不在那个报文里、校验码不是单独占满一个字节的8位信号、计数器或校验码在多路复用的分支里、同一报文写了两项时报错。
- 被改写的报文没写在`protection`里时不报错，这些报文的计数器、校验码保持原值，摘要在那条改写下注明`not corrected (not in protection)`。
- 这一版不做：带数据ID的AUTOSAR E2E各类、16位与32位CRC、跨字节的校验码。

<a id="edit-when"></a>
## 满足条件时改写（分析配置）

分析配置的`outputs.can_frames`里写`edits`，写出报文时把某个信号的原始值改成指定的值；每条改写可加`when`，只在某条规则的活动或某个窗口的片段里改，例如“只在充电时把电压写成0”。改整个文件或某几段时间、不需要条件时，用[转换配置](#edit-file)更简单，不用写分析配置；写入值的规则、哪些帧会被改、计数器与校验码的校正都与前面相同。`outputs.can_frames`的其余写法（格式、文件名、导出范围）见[CAN报文导出](can-exports.md)。

随册的[can-edit-rule.yaml](examples/can-edit-rule.yaml)读[vehicle_run.asc](examples/data/can/signals/vehicle_run.asc)（合成数据：BMS_Status每秒一帧，模式在0、1、2、3秒依次是0、1、2、7，电压401.2、401.3、401.4、401.5 V；最后一帧是4秒的`0x700`，作会话终点），规则`working`在模式不是Idle（`mode >= 1`）时成立，只在它的活动里把电压写成0，并校正计数器与校验码。完整配置：

```yaml
config_version: 4                # 声明分析文件采用的字段结构版本；当前填写整数4
dataset:                         # 设置本次分析名称及可选的对象、会话和时间范围
  name: edit_while_working       # 命名本次分析数据集；名称写入结果身份字段
sources:                         # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: data/can/signals/vehicle_run.asc   # 输入文件；相对路径基于本配置；最后一帧（4秒）是会话终点
    dbc_by_channel:              # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': data/can/signals/vehicle.dbc       # 通道1按这份DBC解码；路径相对当前配置文件
signals:                         # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: mode                   # 模式信号；规则用它判断
    field:                       # 指定来源中的原始字段；CAN填写报文ID与DBC信号名
      frame_id: '0x1E5'          # BMS_Status报文
      signal: Mode               # 0为Idle，1、2为充电、放电
    valid_for: 1.5s              # 一次更新最多沿用1.5秒；报文每1秒一帧
  - name: pack_voltage           # 电压信号；改写写这个名字，就改它在报文里的位置
    field:                       # 指定来源中的原始字段；CAN填写报文ID与DBC信号名
      frame_id: '0x1E5'          # BMS_Status报文
      signal: PackVoltage        # 第0、1字节，系数0.1 V
    valid_for: 1.5s              # 一次更新最多沿用1.5秒；报文每1秒一帧
rules:                           # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: working                # 规则名；改写的when引用它
    rule_type: condition_duration          # 条件成立期间是一次活动
    condition: mode >= 1         # 模式不是Idle时
    minimum_duration: 0s         # 条件一成立就算活动开始，不等待
    duration_comparison: '>='    # 持续时间不小于minimum_duration就算
outputs:                         # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:                    # 写出原报文文件；不写scope时整段会话都写出
    format: asc                  # 输出ASC文本文件
    name: vehicle_edited         # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - signal: pack_voltage     # 改signals里的pack_voltage所在的位
        value: 0                 # 写成0 V
        when:                    # 只在规则的活动里改
          rule: working          # 每次活动[开始, 结束)里的帧；条件按原文件的值算
    fix_counter_checksum: true   # 改写后校正计数器与校验码
    protection:                  # 带计数器、校验码的报文及算法
      - frame_id: '0x1E5'        # BMS_Status报文
        counter: BMS_Counter     # 计数器信号
        checksum: BMS_Checksum   # 校验码信号
        algorithm: sum_xor_ff    # 第0至6字节相加取低8位，再与0xFF异或
```

运行`chronaxis run can-edit-rule.yaml --output 结果目录`。`working`的活动是[1, 4)秒：1秒模式变成1时开始，到会话终点4秒还在进行。写出的[vehicle_edited.asc](examples/results/can-edit-rule-yaml/exports/export-00000000/vehicle_edited.asc)里，通道1的0x1E5是：

|秒|原文件|写出的|说明|
|---|---|---|---|
|0|`AC 0F 83 FF A0 41 50 91`|`AC 0F 83 FF A0 41 50 91`|模式是Idle，不在活动里，不改|
|1|`AD 0F 83 FF A1 41 51 8E`|`00 00 83 FF A1 41 51 4A`|电压写成0（第0、1字节`00 00`），校验码重算|
|2|`AE 0F 83 FF A2 41 52 8B`|`00 00 83 FF A2 41 52 48`|同上|
|3|`AF 0F 83 FF A7 41 53 84`|`00 00 83 FF A7 41 53 42`|同上|

1秒那帧的校验码：第0至6字节`00 00 83 FF A1 41 51`相加是0x2B5，取低8位0xB5，再与0xFF异或得0x4A。通道2的0x1E5没有配DBC，不改；4秒那帧是会话终点，分析的会话是[第一帧, 最后一帧)，它不在活动里。运行摘要在`edits`下逐条写出改写与计数（`3 frames hit, 3 changed`），`protection`下写各报文的校正计数与原文件核对，含义见[摘要与转换记录里的计数](#edit-counts)；运行清单的`run.frame_edits`、`run.frame_protection`与`--format json`里是同样的内容。`chronaxis validate`、`chronaxis explain`逐条列出改写：信号、所在报文与位、写入的物理值与原始码、`when`。

<a id="edit-when-fields"></a>
### 分析配置里的写法

值的写法（`value`、`raw`、`points`、`table`、`wave`、`apply`、`values`等）与转换配置完全相同，[全部字段](#edit-fields)里列全。只有下面几处不同：

|字段|在分析配置里|
|---|---|
|`signal`|可以代替`field`：写`signals`里定义的信号名，它在报文里的位置就是要改的位置。信号要来自导出的这个CAN来源。写了`conversion`（单位换算、系数）的信号报错：写入值就不是报文里的值了，这时改写`field`。信号定义里写了`choices`时，值可以写其中的文字|
|`when`|`{rule: 规则名}`或`{window: 窗口名}`，只在规则的活动或窗口的片段里改；省略时写出的全部帧都改|
|`origin`|写`file`或`activity`；不能写`range`|
|`from`|只在分析配置里有|
|`ranges`|不能写。要限定时间，写带[时间条件](rules.md#rule-time-conditions)的规则，再用`when: {rule: 它的名字}`；或用`dataset.domain`限定整个分析|

<a id="edit-when-span"></a>
### when的起止

- `when: {rule: 名}`：改这条规则每次活动[开始, 结束)里的帧，起止与计算项`scope: {rule: 名}`的范围相同：开始按规则的[`selection_origin`](rules.md#duration-selection-origin)——`onset`从条件首次成立算，`confirmed`从持续时间得到确认算。规则设了门槛（`minimum_duration`大于0，或比较为`>`）时必须写`selection_origin`，省略会在校验时报错；不设门槛时两种起点相同，可以省略。例如把上面例子里的规则写成`minimum_duration: 1.5s`：`onset`仍改1、2、3秒三帧；`confirmed`要等条件连续成立1.5秒，在2.5秒确认，只改3秒那一帧。结束是活动的结束时刻；数据结束时还在进行的活动到会话终点。
- **时刻型事件只改同一时刻的帧**：`rising_edge`、`falling_edge`这类规则的事件只有一个时刻，只改恰在那一刻的帧。别的报文多半不在那一刻，一帧也改不到；这时摘要在那条改写下提醒，要改事件前后几秒的帧，用窗口：
- `when: {window: 名}`：改这个窗口每个片段里的帧。例如围绕上升沿取`pre: 0s`、`post: 1s`的窗口，就改事件之后1秒里的帧。
- **条件按原文件的值计算**：改写只影响写出的文件，不影响分析。例如条件是`pack_voltage > 401.25`、改写把电压写成0，活动仍是电压原来大于401.25 V的那段时间，不会因为改成0而提前结束。
- 规则一次活动也没有、窗口一个片段也没有时，这条改写一帧也不改，摘要里命中为0。

<a id="edit-activity"></a>
### 每次活动从头放一遍：origin: activity

`points`、`table`、`wave`的时刻默认从记录开始算。写了`when`以后再写`origin: activity`，时刻改从每次活动（或窗口片段）的开始算0，每次活动都把同一段曲线从头放一遍。例如每次充电开始时，电压都从380 V在1秒里升到420 V。

随册的[can-edit-activity.yaml](examples/can-edit-activity.yaml)读[vehicle_twice.asc](examples/data/can/signals/vehicle_twice.asc)（合成数据：BMS_Status每0.5秒一帧，电压一直是401 V，模式在1至3秒、5至7秒是Charging，其余是Idle；最后一帧是8秒的`0x700`，作会话终点）：

```yaml
# 合成教学配置；请连同配套输入使用，数值仅用于复现本例。
config_version: 4                # 声明分析文件采用的字段结构版本；当前填写整数4
dataset:                         # 设置本次分析名称及可选的对象、会话和时间范围
  name: edit_each_charge         # 命名本次分析数据集；名称写入结果身份字段
sources:                         # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: data/can/signals/vehicle_twice.asc # 输入文件；相对路径基于本配置；最后一帧（8秒）是会话终点
    dbc_by_channel:              # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': data/can/signals/vehicle.dbc       # 通道1按这份DBC解码；路径相对当前配置文件
signals:                         # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: mode                   # 模式信号；规则用它判断
    field:                       # 指定来源中的原始字段；CAN填写报文ID与DBC信号名
      frame_id: '0x1E5'          # BMS_Status报文
      signal: Mode               # 0为Idle，1为Charging
    valid_for: 1s                # 一次更新最多沿用1秒；报文每0.5秒一帧
  - name: pack_voltage           # 电压信号；改写写这个名字，就改它在报文里的位置
    field:                       # 指定来源中的原始字段；CAN填写报文ID与DBC信号名
      frame_id: '0x1E5'          # BMS_Status报文
      signal: PackVoltage        # 第0、1字节，系数0.1 V
    valid_for: 1s                # 一次更新最多沿用1秒；报文每0.5秒一帧
rules:                           # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: charging               # 规则名；改写的when引用它
    rule_type: condition_duration             # 条件成立期间是一次活动
    condition: mode == 1         # 模式是Charging时
    minimum_duration: 0s         # 条件一成立就算活动开始，不等待
    duration_comparison: '>='    # 持续时间不小于minimum_duration就算
outputs:                         # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:                    # 写出原报文文件；不写scope时整段会话都写出
    format: asc                  # 输出ASC文本文件
    name: vehicle_charge_curve   # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - signal: pack_voltage     # 改signals里的pack_voltage所在的位
        points:                  # 取值表：每个点是[时刻, 值]
          - [0, 380]             # 活动开始时380 V
          - [1, 420]             # 活动开始1秒后420 V
        connect: linear          # 两个点之间连直线
        outside: hold            # 1秒以后保持420 V，直到活动结束
        origin: activity         # 时刻从每次活动的开始算0；每次活动都从头放一遍
        when:                    # 只在规则的活动里改；写origin: activity时必填
          rule: charging         # 每次活动[开始, 结束)里的帧
    fix_counter_checksum: true   # 改写后校正计数器与校验码
    protection:                  # 带计数器、校验码的报文及算法
      - frame_id: '0x1E5'        # BMS_Status报文
        counter: BMS_Counter     # 计数器信号
        checksum: BMS_Checksum   # 校验码信号
        algorithm: sum_xor_ff    # 第0至6字节相加取低8位，再与0xFF异或
```

运行`chronaxis run can-edit-activity.yaml --output 结果目录`。规则`charging`有两次活动，[1, 3)秒与[5, 7)秒。写出的[vehicle_charge_curve.asc](examples/results/can-edit-activity-yaml/exports/export-00000000/vehicle_charge_curve.asc)里，改了的8帧是：

|离活动开始|第一次活动|第二次活动|写入的电压|第0、1字节|校验码|
|---|---|---|---|---|---|
|0秒|1秒|5秒|380 V|`D8 0E`|`63`、`5B`|
|0.5秒|1.5秒|5.5秒|380与420的正中间，400 V|`A0 0F`|`99`、`91`|
|1秒|2秒|6秒|420 V|`68 10`|`CF`、`C7`|
|1.5秒|2.5秒|6.5秒|已过最后一个点，`outside: hold`保持420 V|`68 10`|`CE`、`C6`|

其余8帧与原文件相同。摘要里这条改写写着：

```text
edit 1: PackVoltage in BMS_Status (0x1E5) of vehicle.dbc on channel 1, set from 2 points (0 s to 1 s from the start of each activity, straight lines between points, first and last value held outside the table), bytes 0-1, little_endian, unsigned; when rule charging
  8 frames hit, 8 changed
  values written 380 V to 420 V, max rounding error 0 V (0 code)
```

- 必须同时写`when`。活动的开始与[when的起止](#edit-when-span)相同，规则设了门槛时由`selection_origin`决定从哪一刻算。
- 写了`repeat`时，每次活动里各自从第一遍放起。活动比曲线短时，放到活动结束为止。
- 窗口的片段互相重叠时，一帧按包含它的、开始最晚的那个片段算。
- 时刻只能写秒数或时长；取值文件里不能有`time`列。

<a id="edit-from"></a>
### 写入别的信号或派生量的值：from

`from`写`signals`或`derived`里的一个名字，每一帧写入它在这一刻的值。用在两种场合：

- **把别处记录的曲线搬进报文**：例如台架记的一张车速表（CSV），或另一个报文里的信号。
- **按原值算出新值**：先在`derived`里写表达式，例如限幅`minimum(pack_voltage, quantity(401.3, "V"))`、按条件选值`where(…)`、查标定表`lookup(…)`，再写进报文，见[表达式](expressions.md)。

随册的[can-edit-from.yaml](examples/can-edit-from.yaml)两种都有：把台架表[bench_speed.csv](examples/data/can/signals/bench_speed.csv)（0、1、2、3秒的车速10、20、15、15 m/s）写进VCU1的车速；把电压限制在401.3 V以下：

```yaml
# 合成教学配置；请连同配套输入使用，数值仅用于复现本例。
config_version: 4                # 声明分析文件采用的字段结构版本；当前填写整数4
dataset:                         # 设置本次分析名称及可选的对象、会话和时间范围
  name: edit_from_values         # 命名本次分析数据集；名称写入结果身份字段
sources:                         # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - name: bus                    # 报文文件；下面导出并改写的就是它
    paths: data/can/signals/vehicle_run.asc   # 输入文件；相对路径基于本配置；最后一帧（4秒）是会话终点
    dbc_by_channel:              # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': data/can/signals/vehicle.dbc       # 通道1按这份DBC解码；路径相对当前配置文件
    time:                        # 说明输入时间数值的类型、单位、共同起点和校准偏移
      clock: bench               # 与下面的台架表用同一个起点：报文文件的0秒就是表里的0秒
  - name: bench                  # 台架记录的车速表，用来提供要写入的值
    source_type: signal_csv      # 信号表：每行一个时刻与各列的值
    path: data/can/signals/bench_speed.csv    # 0、1、2、3秒四行，车速10、20、15、15 m/s
    time_column: seconds         # 填写CSV时间列的实际表头，大小写和文件一致
    time:                        # 说明输入时间数值的类型、单位、共同起点和校准偏移
      unit: s                    # 时间列的单位是秒
      clock: bench               # 与报文文件用同一个起点
signals:                         # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: bench_speed            # 台架车速；第1条改写取它的值
    source: bench                # 来自台架表
    field: speed                 # 表里的列名
    unit: m/s                    # 单位是m/s；写进报文时换成DBC里的km/h
    valid_for: 1.5s              # 一次更新最多沿用1.5秒；表里每1秒一行
  - name: pack_voltage           # 报文里的电压；下面的派生量用它
    source: bus                  # 来自报文文件
    field:                       # 指定来源中的原始字段；CAN填写报文ID与DBC信号名
      frame_id: '0x1E5'          # BMS_Status报文
      signal: PackVoltage        # 第0、1字节，系数0.1 V
    valid_for: 1.5s              # 一次更新最多沿用1.5秒；报文每1秒一帧
derived:                         # 用已定义信号的表达式生成新信号
  limited_voltage:               # 限幅后的电压；第2条改写取它的值
    expr: minimum(pack_voltage, quantity(401.3, "V"))    # 原来的电压与401.3 V取较小的
    unit: V                      # 结果的单位
outputs:                         # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:                    # 写出原报文文件；不写scope时整段会话都写出
    source: bus                  # 有几个来源时写明导出哪一个
    format: asc                  # 输出ASC文本文件
    name: vehicle_from           # 输出报文文件名，不含扩展名
    edits:                       # 按信号改写报文的原始值
      - field:                   # 第1条：报文里的车速换成台架表的车速
          frame_id: '0x2AE'      # VCU1报文
          signal: VehSpd         # 里面的车速信号，单位km/h
        from: bench_speed        # 每一帧写入bench_speed在这一刻的值，单位自动换算
      - signal: pack_voltage     # 第2条：报文里的电压换成限幅后的值
        from: limited_voltage    # 每一帧写入limited_voltage在这一刻的值
```

运行`chronaxis run can-edit-from.yaml --output 结果目录`，写出[vehicle_from.asc](examples/results/can-edit-from-yaml/exports/export-00000000/vehicle_from.asc)。

|秒|写到哪里|这一刻的值|写入|字节|
|---|---|---|---|---|
|0.25、0.75|车速|10 m/s|36 km/h|`0E 10`|
|1.25、1.75|车速|20 m/s|72 km/h|`1C 20`|
|2.25、2.75|车速|15 m/s|54 km/h|`15 18`|
|3.25|车速|台架表3秒就结束了，没有值|不改|`0D E3`|
|0|电压|401.2 V，没有超过401.3|401.2 V，与原值相同|`AC 0F`|
|1|电压|401.3 V|401.3 V，与原值相同|`AD 0F`|
|2、3|电压|401.4、401.5 V，压到401.3|401.3 V|`AD 0F`|

摘要的计数：第1条`7 frames hit, 6 changed, 1 without a value of the source`，第2条`4 frames hit, 2 changed, 2 already had the value`。

**每一帧取哪一刻的值。** 与规则的条件在这一刻看到的值相同：取这一刻或之前最近一次更新的值，沿用时间不超过信号的`valid_for`；按原文件的值计算，改写不会反过来影响它。

**没有值的帧不改**，计入`without a value of the source`。没有值的情形是：第一次更新以前；超过了`valid_for`；值无效；**来源的记录已经结束**——一个来源的最后一条记录以后，它的信号就没有值了，不管`valid_for`还剩多久（最后一条记录那一刻仍算有值）。要让台架表的最后一个值一直用到报文结束，在表里补一行到报文结束时刻。

**单位。** 两边的单位都知道时自动换算，例如m/s换成km/h；不能换算（例如把车速写进电压）时检查配置就报错。有一边没有写单位时，按原数写，不换算。`apply: multiply`时来源当作倍数，不换算。

**状态与真假值。** 来源的值是文字时，在目标位置的文字里找同一个文字，写它的码；目标里没有这个文字时整次失败。真假值不能直接写，先用`where`写成数，例如`expr: where(pack_voltage > 401.3, 1, 0)`。

`from`可以与`when`、`apply`、`overflow`、`values`同写；不能与`connect`、`outside`、`repeat`、`period`、`origin`同写，也不能写进按字节写值的位置。转换配置没有信号定义，不能写`from`，用[取值文件](#edit-table)代替。

### 与导出范围、重采样、校正的关系

- `scope`仍决定写出哪些帧：例如`scope: {window: after}`只写出窗口片段里的帧，`when`再决定其中哪些被改。
- 不能与`resampling`同写：重建的帧没有“原值”可改，报错。
- 校正计数器与校验码的写法、规则与转换配置相同，见[改写后校正计数器与校验码](#edit-fix)；不打开校正时改过的帧校验码不对，摘要最后一行提醒。
- 写出仍走[直接导出](can-exports.md#export-path)；退回逐帧导出时改写与校正的结果和计数相同。

<a id="edit-python"></a>
## 在Python中改写

- **转换配置的改写**：`convert_can_files`的`edits`、`fix_counter_checksum`、`protection`、`dbc_by_channel`四个参数与配置里的同名项一一对应，写法相同；[改写后校正计数器与校验码](#edit-fix)里的两个Python例子就是这样调用的。返回值的`details['edits']`、`details['protection']`是各条改写与校正的说明和计数，与摘要相同；用了取值文件时另有`details['edit_tables']`。其余参数见[报文文件转换](frame-convert.md)一章的“在Python中转换”。取值表用Python的列表写，空点写`None`：

<!-- convert-run -->
```python
from chronaxis import convert_can_files

speed = {'frame_id': '0x2AE', 'signal': 'VehSpd'}
result = convert_can_files(['data/can/signals/vehicle.asc'], '结果目录', name='ramp', dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'},
                           edits=[{'field': speed, 'points': [[0, 0], [2, 80], [2.5, None]], 'connect': 'linear'}])
frames = result.details['edits'][0]['frames']
print(frames['hit'], frames['changed'], frames['empty_point'], frames['outside_table'])
print(frames['written']['text'])
```

<!-- convert-output -->
```text
7 5 0 2
10 km/h to 80 km/h
```

- **分析配置的改写**随分析一起运行，没有另外的调用；运行清单的`run.frame_edits`、`run.frame_protection`里是同样的内容。

<a id="edit-limits"></a>
## 使用限制

- 只改已有的帧：不增加、不删除帧，不改时间、通道、ID、DLC。没有某个报文的时间段里，写什么值都不会多出帧来。
- 不做位运算（与、或、异或），越界时不回绕。
- 平滑曲线只有保形分段三次一种。
- 取值文件只认解码导出的版式，不能把原始报文CSV当取值文件。
- 改写不能与`resampling`同写。
- 超过8个字节的位置不是一个数，只能写字节串，也不能当分析信号。

<a id="edit-errors"></a>
## 常见报错

报错会指出是第几条改写的哪个字段（例如`$.outputs.can_frames.edits[0].points[1]`是第1条改写的第2个点），取值文件会指出文件名、行号和列名。

**位置与写入的值**

|报错里的说法|原因|怎么改|
|---|---|---|
|`a DBC is only used to export decoded values … and to edit signals`|写了`dbc_by_channel`却没写`edits`|删去`dbc_by_channel`，或写`edits`；要看解码后的值用`chronaxis can decode`|
|`is not a value … can hold; the nearest are …`|物理值不能恰好表示成原始码|写报错里给出的值之一，或用`raw`写原始码|
|`is outside the DBC range of`|写入值或取值表里的点超出DBC的最小、最大值|改正写入值；确实要写越界的码时，定值用`raw`，取值表写`values: raw`；要压到范围里写`overflow: clamp`|
|`at 1 s the wave gives …, which is outside the DBC range of …`|运行时算出的值越界；这次运行不留下输出文件|改正波形、曲线或加数，或写`overflow: clamp`|
|`is not in the value table of`、`is not in the choices of`|DBC取值表或`choices`里没有这个文字|照报错里列出的文字写|
|`does not fit in the … bits`、`is unsigned, so its code cannot be negative`|原始码的位数放不下|改正原始码；有符号信号要写成十六进制的样子时加引号，例如`'0xFF38'`|
|`is outside the range … can hold`|取值表里的码超出这个位置的位数能放下的范围（写了`values: raw`，或按位定位而没配系数、偏移）|改正码；有符号的位置写了没加引号的十六进制数时，报错里提示加引号，例如`'0xFF38'`是码−200|
|`is a code, but the values of this edit are physical values of …`|在写物理值的地方写了`'0x0FA0'`这样的码|写`values: raw`，或改写物理值|
|`is a text, but with values: raw every value is a raw code`|写了`values: raw`，值却写了状态文字|写报错里给出的码，或删去`values: raw`|
|`is a byte string, which is only used with a position given by byte and byte_count`|字节串写到了不是按字节定位的位置|写成一个数，或用`byte`与`byte_count`定位|
|`has 2 bytes, but the position … has 3`|字节串的个数与`byte_count`不同|改字节串或`byte_count`|
|`… is a number, but … bytes are not a number`|超过8个字节的位置写了一个数|写成字节串|
|`3 bits from bit 6 up reach past bit 7`|`bit`加`bit_count`超出了这个字节|跨字节的几位用`start_bit`、`bit_count`、`byte_order`|
|`choices is only used with a position given by bits`|给DBC信号写了`choices`|删去；DBC信号的文字取自DBC的取值表|
|`is the multiplexer`|改写了多路选择信号本身|改它分支里的信号；取值文件里有这一列时用`columns`排除|
|`… and edit … change overlapping bits`|两条改写的信号所占的位有重叠、位置又不同|检查是否写错了信号|

**取值表、波形与作用方式**

|报错里的说法|原因|怎么改|
|---|---|---|
|`write one of value, raw and points`、`write one of value, raw, points and wave`|一条改写写了两种取值来源|只留一种；要先后作用时分成两条|
|`is earlier than point …; write the points in time order`|时刻倒退|按时间先后排|
|`all have the time …; one time can have at most two points`|同一时刻写了三个以上的点|最多留两个，表示从前一个值跳到后一个值|
|`has only a time of day; write the date too`|时刻只写了钟点|连日期一起写，或写秒数|
|`the points have dates and times, but the source has no date`|点写了日期时间，文件没有日期|改写秒数|
|`texts from the value table cannot be connected with straight lines`|状态文字写了`connect: linear`或`smooth`|删去`connect`，或把值写成数|
|`every point is empty (null)`|点全是`null`，什么也不会改|至少给一个点写值|
|`connect is only used with points … or table`等|`connect`、`outside`、`repeat`、`origin`、`overflow`写在用不到它的取值来源上|删去，或改用`points`|
|`period is only used with repeat`、`the period of a wave is written inside wave`|写了`period`没写`repeat`；波形的周期写在了外面|补上`repeat`；波形的周期写进`wave`|
|`is shorter than the time from the first to the last point`|`period`比首末两点的间隔还短|写长一些，或省略|
|`origin: range counts time from the start of each time range, but this edit has no ranges`|写了`origin: range`没写`ranges`|写`ranges`，或删去`origin`|
|`this time range overlaps range …`|`origin: range`时两段时间重叠，重叠处有两个0秒|改成不重叠，或分成两条改写|
|`is a text, and a text can only replace what is in the frame`、`raw is the code to write, so it can only replace …`|文字、`raw`写了`apply: add`或`multiply`|删去`apply`，或写成数|

**取值文件**

|报错里的说法|原因|怎么改|
|---|---|---|
|`the table file … does not exist`|路径不对|相对路径从配置文件所在目录算|
|`is not UTF-8 text`|存成了别的编码|在Excel里另存为“CSV UTF-8（逗号分隔）”|
|`is not a header such as PackVoltage(1,BMS_Status,vehicle.dbc) …`|表头被改过，或多了别的列|改回导出时的表头，或用`columns`只列要用的列|
|`was made with …, but channel 1 uses …`|表头里的DBC文件名与配置的不同|换成对应的表，或改`dbc_by_channel`|
|`is a bits column, but signals has no entry named …`|按位取值的列没有写位置|在这条改写里写`signals`，或用`columns`不取这一列|
|`there is content here, but the column ended in row …`|列中间有一行`seconds`与取值都空|删掉空行；只想停一段不改时，留`seconds`、只空取值|
|`is not a number and not in the value table of the signal`|格子里的文字不认识|照报错里列出的文字写|
|`the time … is earlier than the row before it`|行的先后乱了，例如按取值排过序|按`seconds`重新排序；几个文件按时间先后写|
|`cannot read the time …`、`the time … minus … is …, but the rows before give …`|`time`列被表格软件改写过|删掉全部`time`列，或重新导出再改|
|`can be read two ways`|格子既像数、又是DBC取值表里的文字，两种读法的码不同|用`values: raw`重新导出；或把这几个点改写在配置的`points`里|
|`is a text, but the header of this column ends in raw …`|表头末尾有`raw`的列里写了状态文字|写报错里给出的码；要写文字与物理值时，去掉`values: raw`重新导出|
|`values is physical, but column … was exported as raw codes`|写了`values: physical`，用到的列表头末尾却有`raw`|删去`values`|
|`has more points than the memory budget of … allows`|表太大，超出内存额度|写更大的`execution.memory_budget_bytes`，或少用几列、分几次改|

**分析配置**

|报错里的说法|原因|怎么改|
|---|---|---|
|`a conversion config has no rules, so an edit cannot depend on a condition here`|转换配置的改写写了`when`|按时间改写`ranges`；按条件改写写在分析配置里，用`chronaxis run`|
|`an analysis config limits edits with when, not ranges`|分析配置的改写写了`ranges`|写带时间条件的规则，再用`when`引用它|
|`origin: activity counts time from the start of each activity, but this edit has no when …`|写了`origin: activity`没写`when`|写`when`，或删去`origin`|
|`from takes the value of a signal or derived item of an analysis, and a conversion config defines none`|转换配置写了`from`|用取值文件，或改用分析配置|
|`is not a signal or derived item of this config`|`from`的名字不在`signals`、`derived`里|照报错里列出的名字写|
|`which cannot be converted to …, the unit of …`|`from`两边的单位不是同一种量|换一个信号，或在`derived`里算成目标的单位|
|`is true or false, and a frame position holds a number`|`from`取了真假值|用`where(名字, 1, 0)`写成数|
|`none of the texts of … is a text of …`、`gives the text …, but …`|来源的状态文字在目标里没有|两边用相同的文字，或在`derived`里换成码|
|edit 1 changes frames only while rule … is active (when: {rule: …}) …, so write selection_origin|改写的`when`引用的持续条件规则设了门槛（`minimum_duration`大于0，或比较为`>`），却没写`selection_origin`；两种起点改到的帧不同|在这条规则里写`selection_origin: onset`（从条件首次成立起改）或`selection_origin: confirmed`（从确认起改），见[when的起止](#edit-when-span)；规则同时被计算引用时，报错里还会点到计算项名|

**校正计数器与校验码**

|报错里的说法|原因|怎么改|
|---|---|---|
|`is only used when signals are edited`|写了`fix_counter_checksum`或`protection`却没写`edits`|删去，或写`edits`|
|`fix_counter_checksum: true needs protection`|打开校正却没写`protection`|写`protection`，或关掉校正|
|`protection is only used when fix_counter_checksum is true`|写了`protection`而开关不是`true`|写`fix_counter_checksum: true`，或删去`protection`|
|`this edit changes the bits of the counter …`、`… of the checksum …`|打开校正又改写了计数器或校验码本身|关掉校正，或不改这两个信号|
|`the checksum must be an 8-bit signal that fills one byte`|校验码不是单独占满一个字节的8位信号|这一版不支持这种校验码；关掉校正|
|`is already listed in`|同一报文写了两项|每个报文只写一项|
|`the checksum is in byte …, so bytes cannot include it`、`… has 8 bytes in the DBC`|`bytes`包含了校验码所在的字节，或超出报文长度|改正`bytes`|
|`algorithm crc8 needs …`、`… is only used with algorithm crc8`|`crc8`缺参数，或别的算法写了`crc8`的参数|补上或删去|
|`an edited ASC line does not have its data bytes where they were expected`|同格式写ASC时，原行的写法认不出数据字节在哪里|整次失败、不写文件；改写成BLF（`format: blf`），或把原文件先转换一遍再改写|
