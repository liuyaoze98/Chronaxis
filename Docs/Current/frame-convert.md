# 报文文件转换

`chronaxis can convert`把ASC、BLF或原始报文CSV文件转换成ASC、BLF或报文CSV文件，可以只截取其中一段时间。它不做分析、不解码信号，所以**不需要DBC**。常见用途：

- 记录仪把一次记录切成多个文件，每个文件的行时间都从0开始；直接一起放进CANoe回放时各段叠在同一段时间轴上。转换后各文件共用一个日期行，时间接着往下走，一起加载就能按真实先后排开。
- 把BLF转成ASC（或反过来）给别的工具读。
- 从很长的记录里取出故障前后的一段，单独交给别人。
- 只要某几个报文或某个通道的报文，另存一份小文件。
- 同一事件的几个通道分别录成了不同的文件，合成一个文件，并给其中一份换个通道号，见[分通道录制的文件合成一个](#convert-channels)。

转换的写出规则与分析配置里的[原帧导出](can-exports.md)相同（日期行、时间格式、ASC原行保留、BLF文件头），只是不用写分析配置。

## 最常用的写法

```powershell
chronaxis can convert C:/data/can_*.asc --name "{source}_接续" --output 结果目录
```

- `C:/data/can_*.asc`：输入文件。可以写文件、目录或通配符，可以写多个，ASC与BLF可以混在一起；只给一个文件也可以。
- `--name "{source}_接续"`：输出文件名，必须写，不写扩展名（程序按输出格式加上）。`{source}`换成各自的源文件名，见下文[输出文件名](#convert-name)。
- `--output 结果目录`：结果目录，不存在时新建。转换后的文件直接写在里面。

假设`C:/data`里有三个分卷，命令写出三个文件：

|输入|输出|
|---|---|
|can_1.asc（日期行03:59:06，行时间0—196秒）|can_1_接续.asc（日期行03:59:06，行时间0—196秒）|
|can_2.asc（日期行04:02:22，行时间0—196秒）|can_2_接续.asc（日期行03:59:06，行时间196—392秒）|
|can_3.asc（日期行04:05:38，行时间0—196秒）|can_3_接续.asc（日期行03:59:06，行时间392—588秒）|

三个输出文件用同一个日期行（第一帧所在文件的日期），后面的文件时间接着往下走，每条报文的日期时间与原文件相同。结果目录里另有一份文本转换记录`conversion_record_<时间后缀>.txt`，见[结果目录与转换记录](#convert-output)。命令结束时在终端打印写出的各文件、帧数与首末帧的日期时间。

输入全是ASC时写ASC，全是BLF时写BLF；要换格式写`--format`：

```powershell
chronaxis can convert C:/data/can_*.blf --format asc --merge --name 充电全程 --output 结果目录
```

`--merge`把全部源文件合成一个文件，这里写出`充电全程.asc`。

<a id="convert-name"></a>
## 输出文件名（--name）

`--name`必须写，程序不会自己起名。值是不带扩展名的文件名，程序按输出格式加`.asc`、`.blf`或`.csv`；写了扩展名时必须与输出格式一致，例如输出ASC时写`充电全程.asc`也可以，写`充电全程.blf`会报错。

一次写出多个文件时，用占位符让各文件名字不同：

|占位符|换成|什么时候必须写|
|---|---|---|
|`{source}`|源文件名（不含扩展名）|按源文件分开写出（默认）且有多个源文件|
|`{range}`|截取段的名字|截取多段|

除占位符外不能写花括号。名字里不能有`\ / : * ? " < > |`，不能是`.`或`..`，加上扩展名后不超过128个字符。PowerShell把不带引号的花括号当作代码块，含占位符的名字要加引号，例如`--name "{source}_接续"`。

运行前程序按全部可能的输出文件名检查一遍：同一次转换里不能有两个文件同名（不分大小写），结果目录里已有同名文件时报错并列出这些文件，一个也不写；已有文件不会被覆盖。

<a id="convert-range"></a>
## 截取时间段（--range）

`--range`截取一段，可以重复写，每个`--range`截一段：

```powershell
chronaxis can convert C:/data/can_*.asc --range "2026-07-03 04:02:30~2026-07-03 04:03:00" --merge --name 故障前后 --output 结果目录
```

一段写成`起点~终点`：包含起点、不含终点。一端不限时空着，例如`"2026-07-03 04:02:30~"`截到末尾。

### 时间怎么写

时间的写法跟文件里记录时间的方式一致：

|文件里记录的时间|写法|例子|
|---|---|---|
|ASC日期行、BLF文件头（有日期）|日期时间，必须带日期|`2026-07-03 04:02:30.5`|
|ASC、BLF报文自带的秒数|`文件名@秒数`|`can_2.asc@8.5`|
|原始报文CSV时间列是日期时间|日期时间|`2026-07-03 04:02:30.5+08:00`|
|原始报文CSV时间列只有时刻|只写时刻|`04:02:30.5`|
|原始报文CSV时间列是数字时间戳|与文件里的数一样|`1783051350.5`|

**报文自带的秒数**指ASC每行开头的秒数，或BLF报文距本文件文件头开始时刻的秒数，不是自1970年起的秒数。每个分卷都从0计，所以有多个输入文件时写成`文件名@秒数`：

- 终点不写文件名时沿用起点的文件：`can_2.asc@8.5~38.5`是第二卷的8.5到38.5秒。
- 跨卷时两端都写文件名：`can_2.asc@190~can_3.asc@10`。
- 只有一个输入文件时可以只写秒数：`8.5~38.5`。

原始报文CSV要写列映射，只能用[转换配置文件](#convert-config)转换；它的日期时间按UTC记录，截取时要在时间后写时区（或在来源的`time.timezone`里声明）。

### 12小时制与24小时制

时刻里**没写am/pm时按24小时制**：`15:59:10`是下午3点59分。**写了am/pm时按12小时制**：`3:59:10 pm`与`15:59:10`相同，`12:00:00 am`是零点，`12:00:00 pm`是中午。

比较的是**文件里记录的日期时间**，不是实际发生的时刻。有的记录仪把下午的记录写成了“03:59:06 am”，截这样的文件要按文件里的写法写`2026-07-03 03:59:10`或`2026-07-03 3:59:10 am`；写`2026-07-03 15:59:10`会报`No frames in these ranges`（一帧都没有），并列出文件里记录的起止时刻，照着改就可以。

### 一个文件截好几段

截多段时每段都要起名（写在`=`前面），并在`--name`里用`{range}`：

```powershell
chronaxis can convert C:/data/can_*.asc --range 第一段=can_2.asc@8.5~38.5 --range 第二段=can_2.asc@100~150 --name "{source}_{range}" --output 结果目录
```

两段都在第二卷，写出`can_2_第一段.asc`与`can_2_第二段.asc`。默认按源文件分开写出，一段跨卷时这一段涉及的每个源文件各写一个文件；各段可以重叠，重叠部分在各段里各写一次。全部段一次读取写出。段名不能含`\ / : * ? " < > | = ~ { }`，不能重复。

### 截出来的时间

日期行取这一段第一帧所在文件的日期。所以在一个文件里截一段时，截出的各行时间与原文件完全相同；一段跨卷时，后面的文件时间接着往下走。

<a id="convert-filter"></a>
## 只要部分报文（--id、--exclude-id、--channel）

只要某几个报文或某个通道时，用下面三个参数，都可以重复写：

|参数|作用|例子|
|---|---|---|
|`--id`|只写出这些报文ID|`--id 0x1E5 --id 0x100-0x1FF`|
|`--exclude-id`|不写出这些报文ID|`--exclude-id 0x7DF`|
|`--channel`|只写出这些通道的报文，通道从1起|`--channel 2`|

```powershell
chronaxis can convert C:/data/can_*.blf --id 0x1E5 --channel 1 --merge --name 通道1的0x1E5 --output 结果目录
```

ID的写法：`0x`开头按十六进制（`0x1E5`），只有数字按十进制（`485`，与`0x1E5`相同）；范围写成`0x100-0x1FF`，两端都含。不带`0x`的十六进制（如`1E5`）看不懂，会报错并指出是第几个`--id`。

规则：

- 只比较ID的数值：标准帧与扩展帧数值相同时都算。
- `--id`与`--exclude-id`同时写时先选后去：`--id 0x100-0x1FF --exclude-id 0x1FF`只留`0x100`—`0x1FE`。
- 几个参数同时写时都要满足，例如`--id 0x1E5 --channel 1`只留通道1上的`0x1E5`。
- 错误帧没有ID：写了`--id`时不写出；只写`--exclude-id`或`--channel`时按通道决定。远程帧与CAN FD帧按ID与通道筛选。
- 筛掉的报文不写出、不计帧数；留下的报文按原样写出，与不筛选时同一条报文的内容和时间相同。
- 筛选后一帧都没有（截了时间段时，任一段一帧都没有）时报错，并列出文件里实际有的报文ID（最多20个）与通道，一个文件也不写，例如：

```text
Conversion failed (this run's files in the result folder were deleted; existing files are unchanged): No frames match the filter (ID 0x7FF) in the whole input. Frame IDs in the files: 0x100 (1 in all); channels: 1; check the filter
```

不知道文件里有哪些ID、通道时，先用[`chronaxis inspect`](cli.md#查看输入概览)看一遍。筛选条件写在转换记录里。转换配置文件写在`outputs.can_frames.filter`里，见[用配置文件转换](#convert-config)；分析配置的报文导出也能写同样的`filter`，见[CAN报文导出](can-exports.md)。

<a id="convert-file-merge"></a>
## 几个文件在时间上怎么接（--file-merge）

有多个输入文件时，`--file-merge`决定它们在时间上怎么接，取值与分析配置的`file_merge`相同：

|取值|做法|
|---|---|
|`merge_by_time`（默认）|所有报文按记录时间排在一起，文件时间不改|
|`strict_validation`|按给出的先后一个接一个读；后一个文件开头比前一个结尾早就报错|
|`move_to_follow`|后一个文件整体挪到前一个后面，第一帧在前一个文件最后一帧之后1微秒|

各取值的时间轴示意图和选法见[文件的时间如何接续](continuous-files.md#file-merge)。分卷的日期只记到整秒、交界处交叠时，默认的`merge_by_time`会让交界处两卷的报文交替出现，在CANoe里看到数值来回跳。这时写`--file-merge move_to_follow`：

```powershell
chronaxis can convert C:/data/can_*.blf --file-merge move_to_follow --merge --name 接续 --output 结果目录
```

每个文件挪了多少写在终端摘要和转换记录的`note`里，例如`move_to_follow: can_2.blf moved by +0.152403 s`。`--file-merge`与`--merge`是两件事：`--merge`把结果写成一个文件，`--file-merge`决定各源文件在时间上怎么接，两个可以同时写。转换配置文件里写来源的`file_merge`。

<a id="convert-channels"></a>
## 分通道录制的文件合成一个（--channel-map、--time-shift）

同一事件的几个CAN通道有时分别录成不同的文件，例如两台记录仪各录一路总线。两份文件的时间几乎完全重叠，合成一个文件就能在CANoe里一起看：

```text
文件里记下的时间（从左到右变晚）
A.blf  |11111111111111111111111111|   记录仪A录动力总线，记成通道1
B.blf  |11111111111111111111111111|   记录仪B录底盘总线，也记成通道1

合并，并把B.blf改记为通道2
out    |12121212121212121212121212|   按时间排；A的报文在通道1，B的报文在通道2
```

两台记录仪通常都把自己录的那一路记成通道1。直接合并时报文能按时间排好，但两路都在通道1上分不开；两路都有的ID（例如网关转发的报文）还会在两路的值之间来回跳。所以合并时给其中一份改通道号：

```powershell
chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --name 两路 --output 结果目录
```

- 文件之间按默认的`merge_by_time`排。不要用`move_to_follow`，它会把B.blf整个接到A.blf后面。
- `--channel-map B.blf=2`：B.blf的报文全部改记为通道2；没写的文件通道号不变。
- 文件里有几个通道时逐个写：`--channel-map B.blf:1=3 --channel-map B.blf:2=4`把通道1改成3、通道2改成4，没写的通道不变。对有几个通道的文件写整份改号会报错，不会把几路并成一路。
- 文件写文件名；输入里有同名文件（在不同文件夹）时写路径；可以带`*`、`?`通配符，例如`--channel-map "B_*.blf=2"`把B的各个分卷都改成通道2。
- 新通道号为1至255。
- 改号只改通道：BLF照抄成BLF时只改每个报文对象里的通道，ASC照抄成ASC时只改每行的通道数字（位数变多时在前面加宽一格），报文ID、数据和时间不变；换格式写出或写报文CSV时直接用新号。
- 按通道筛选（`--channel`）看改号以后的通道。
- 不合并（每个源文件写一个文件）时同样改号。

### 先用inspect看两份文件

[`chronaxis inspect`](cli.md#查看分卷交界)把交叠超过较短一份一半的两份文件当作同时录制，列出两边的通道、两边都有的ID，并给出改号写法。下面是一次真实记录的例子（文件不随手册提供）：把一次记录里BMS1报文（ID 0x1AC）以外的报文另存为`A_others.blf`（通道1、2），BMS1报文另存为`B_BMS1.blf`（记成通道1），模拟两台记录仪：

```text
python -m chronaxis inspect A_others.blf B_BMS1.blf
```

两个文件的概况里，`A_others.blf`是“各通道：通道1 5,312,190帧，通道2 3,859,115帧”，`B_BMS1.blf`是“各通道：通道1 183,999帧”。最后一节是：

```text
Volumes: 2 ASC/BLF files, in the given order
  1  A_others.blf
     2026-07-03 03:59:06.000109 ~ 04:29:46.029798
  2  B_BMS1.blf (overlaps the previous volume by 1840.030 s)
     2026-07-03 03:59:06.000 ~ 04:29:46.024552
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  A_others.blf and B_BMS1.blf were recorded at the same time (overlap 1840.024 s).
  Both use channel 1, and no ID is on both.
  To keep them apart in one file, give one of them another channel: --channel-map B_BMS1.blf=3
  Merge them with merge_by_time (the default). If they are parts of one recording, check the file order.
  move_to_follow is not suggested: some files were recorded at the same time, and moving them would put frames that happened together at different times.
```

`A_others.blf`已经用了通道1和2，所以建议把`B_BMS1.blf`改成3（用到的最大通道号加1）。照着写：

```text
python -m chronaxis can convert A_others.blf B_BMS1.blf --merge --channel-map B_BMS1.blf=3 --name merged --output 结果目录
```

终端打印：

```text
converted      2 source files -> 1 BLF file
output folder  <结果目录>
  merged.blf  9,355,304 frames  2026-07-03 03:59:06.000 ~ 04:29:46.029798
record         <结果目录>\conversion_record_20261216_114015_474161.txt
file order     merge_by_time (frames sorted by recorded time)
note           A_others.blf and B_BMS1.blf were recorded at the same time on different channels (A_others.blf: 1 and 2; B_BMS1.blf: 3), so their frames were sorted by time.
channel map    B_BMS1.blf: all frames -> channel 3
```

合成的文件里，BMS1全部在通道3，其余报文仍在通道1、2；与原记录逐帧对照，只有BMS1的通道变了，内容和时间都不变。如果写成`--channel-map B_BMS1.blf=2`，通道2上就有两份的报文，转换照常完成，但写一条警告：

```text
Warning: A_others.blf and B_BMS1.blf overlap by 1840.03 s and both have frames on channel 2. If they come from different buses, give one of them another channel (for example --channel-map B_BMS1.blf=3, or channel_map: 3 on its file item in a conversion file). If they are parts of one recording, check the file order.
```

### 交叠的文件写什么说明

两份相邻的文件交叠超过1秒时，转换结束时程序看两份各有哪些通道（改号以后的）：

|两份的通道|写什么|
|---|---|
|完全不同|一条说明：两份是同时录制的不同通道，已按时间排|
|有相同的通道|一条警告：两份都有这个通道的报文，合并后分不开；给出改号写法，新号取两份用到的最大通道号加1|
|选了`move_to_follow`、挪了超过1秒且通道完全不同|“挪了超过1秒”的警告之外，再提示它们可能是同时录制的不同通道，应改用`merge_by_time`|

写了改号、但文件里没有那个通道时（例如B.blf没有通道3却写了`B.blf:3=5`），照常转换，结束时写一条警告。

### 两台记录仪的时钟不一样时（--time-shift）

合并按各文件记下的日期时间排；两台记录仪的时钟差多少，文件里没有记，程序算不出来。从采集记录知道差值时，用`--time-shift`把其中一个文件整体挪动：

```powershell
chronaxis can convert A.blf B.blf --merge --channel-map B.blf=2 --time-shift B.blf=-0.35s --name 两路 --output 结果目录
```

`B.blf=-0.35s`把B.blf的报文时间整体提前0.35秒，写`+0.35s`往后挪；单位可写`s`、`ms`、`us`、`ns`。写出的时间一起挪，做法与`move_to_follow`的平移相同；挪了多少写在终端摘要和转换记录的`time shift`一行。文件的写法与`--channel-map`相同，可以重复写，每个文件只能写一次。

<a id="convert-output"></a>
## 结果目录与转换记录

- 转换后的文件直接写在`--output`目录里，不另建子文件夹。目录可以重复使用。
- 程序先写进结果目录里本次专用的暂存文件夹，全部写完后才逐个移进结果目录，移入时也不覆盖已有文件。失败或取消时只删除本次自己的暂存和已移入的文件。
- 结果目录里另写一份文本转换记录`conversion_record_<时间后缀>.txt`，记下这次怎么转换的，方便以后查看。

在[手册的 examples 目录](installation.md#find-examples)运行：

```powershell
chronaxis can convert "fast/data/run*.asc" --id 0x100 --channel 1 --name "{source}_0x100" --output 结果目录
```

终端打印（`<结果目录>`代表结果目录的绝对路径）：

```text
converted      2 source files -> 2 ASC files
output folder  <结果目录>
  run2_0x100.asc   2 frames  2024-01-01 00:00:00.000 ~ 00:00:00.000
  run10_0x100.asc  1 frame   2024-01-01 00:00:00.000 ~ 00:00:00.000
record         <结果目录>\conversion_record_20261216_173504_312180.txt
file order     merge_by_time (frames sorted by recorded time)
filter         IDs 0x100; channels 1
```

转换记录的内容（`<examples>`代表examples目录的绝对路径）：

```text
Chronaxis conversion record
created        2026-12-16 17:35:04 +08:00

input          fast/data/run*.asc
source files   2
  1  <examples>\fast\data\run2.asc
  2  <examples>\fast\data\run10.asc

output folder  <结果目录>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)
filter         IDs 0x100; channels 1

output files   2
  run2_0x100.asc
    sources    run2.asc
    frames     2
    from       2024-01-01 00:00:00.000
    to         2024-01-01 00:00:00.000
    date line  2024-01-01 00:00:00.000
    times      recorded date and time
  run10_0x100.asc
    ...
```

各行的含义：

|行|含义|
|---|---|
|`created`|转换的时间，带时区|
|`device`|设备标签；用Python函数或配置的`metadata.device_label`给了才有|
|`input`、`source files`|命令里写的输入，以及展开后按先后读的各源文件|
|`output format`|输出格式；`one file per source file`为每个源文件写一个文件，`merged into one file`为合成一个文件（`--merge`）|
|`file order`|文件在时间上怎么接：`merge_by_time`、`strict_validation`或`move_to_follow`，括号里是一句解释；见[几个文件在时间上怎么接](#convert-file-merge)|
|`note`|说明与警告，原样照抄：ASC分卷对齐、没写`--file-merge`而按先后读的原因、`move_to_follow`每个文件挪了多少、交叠文件的通道说明（见[交叠的文件写什么说明](#convert-channels)）等；没有可说明的事项时没有这一行|
|`filter`|筛选条件：`IDs`为`--id`，`excluded IDs`为`--exclude-id`，`channels`为`--channel`；没筛选时没有这一行|
|`channel map`|各文件的通道改号，每个文件一行，例如`B.blf: all frames -> channel 2`（整份改号）或`B.blf: channel 1 -> 3, channel 2 -> 4`；没写`--channel-map`时没有这一行|
|`time shift`|各文件的时间挪动，每个文件一行，例如`B.blf: -0.350000 s`；没写`--time-shift`时没有这一行|
|`ranges`|截取的各段，每段一行：段名与原样写的起点`~`终点；没截取时没有这一节|
|`output files`下每个文件|`range`所属段；`sources`对应的源文件；`frames`帧数；`from`、`to`是文件里第一帧、最后一帧写的时间；`date line`是ASC文件的日期行；`times`是写出时间的依据|

`from`、`to`、`date line`写成日期时间（只到毫秒时写3位小数，否则写到微秒）；没有日期的输出写成秒数加`s`。`times`有三种：`recorded date and time`写回原记录的日期时间，`capture date + elapsed time`用`capture_date`给的日期加经过时间，`elapsed time only (no date)`只有经过时间。

终端默认打印上面的文字。给程序读时加`--json`，改为打印一行JSON：`status`、`output`、`files`（写出的报文文件）、`record`（转换记录路径）、`file_merge`、`file_merge_notes`，以及`details`——转换记录的全部内容，时间为纳秒整数（例如`first_ns`、`last_ns`、`date_line_ns`）。写了改号或时间挪动时，`details`另有`channel_map`（每项`file`与`map`，`map`为整数或`{"原通道": 新通道}`）与`time_shift`（每项`file`与`shift_ns`）。`--format`已用来选输出格式，所以这里用`--json`。

## 只给一个文件

只给一个文件时，`--name`可以不用`{source}`：

```powershell
chronaxis can convert C:/data/can_2.asc --range 8.5~38.5 --name 第二卷一段 --output 结果目录
```

写出`第二卷一段.asc`。

<a id="convert-config"></a>
## 用配置文件转换

参数里只有一个`.yaml`、`.yml`或`.json`文件时，按转换配置文件读。它是分析配置写法的一个子集，适合原始报文CSV（要写列映射）、逐文件`start`或`offset`等命令行写不了的情况，也能写逐文件的通道改号与时间挪动（见下文）：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: data/can_*.asc        # 输入文件、目录或通配符；相对路径从本配置文件所在目录计算
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: "{source}_{range}"     # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    format: asc                  # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
ranges:                          # 截取的时间段；省略时转换全部报文
  - name: 第一段                 # 段名；截多段时每段都要写
    start: can_2.asc@8.5         # 起点（包含）；写法与--range相同，省略表示从开头
    end: "38.5"                  # 终点（不含）；不写文件名时沿用起点的文件，省略表示到末尾
```

```powershell
chronaxis can convert 转换.yaml --output 结果目录
```

|字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|sources|列表|是|无|恰好一个来源，写法与分析配置的[来源](inputs.md)相同，可写`source_type`、逐文件`start`与`offset`、`time`、`file_merge`、原始报文CSV的`reader`列映射；**不写**`dbc_by_channel`。`paths`的文件项另可写`channel_map`、`time_shift`（只有转换配置接受）。|
|sources[].paths[].channel_map|整数或对象|否|不改号|这个文件项（写目录或通配符时为其中每个文件）的通道改号：整数为全部改记为这个通道（文件里只能有一个通道），对象为逐个通道改，键为原通道的文字、值为新通道，例如`{"1": 3, "2": 4}`。新通道为1至255，含义与`--channel-map`相同。|
|sources[].paths[].time_shift|字符串|否|不挪动|这个文件项的时间挪动，带单位，例如`-0.35s`、`+200ms`；含义与`--time-shift`相同。只读BLF、没写逐文件`offset`或`start`时，程序会补上全为0秒的`offsets`，改按逐文件声明读，时间不变。|
|outputs.can_frames.name|字符串|是|无|输出文件名，规则见[输出文件名](#convert-name)。|
|outputs.can_frames.format|字符串|否|输入全是ASC时`asc`、全是BLF时`blf`|`asc`、`blf`或`csv`。|
|outputs.can_frames.split|布尔值|否|`true`|`true`每个源文件写一个文件；`false`合成一个文件（等于命令行`--merge`）。|
|outputs.can_frames.output_offset、source_time_reference、capture_date、timezone|—|否|同分析配置|写出时间的依据与日期，含义见[CAN报文导出](can-exports.md)。|
|outputs.can_frames.filter|对象|否|写出全部报文|按ID或通道只写出一部分：`ids`、`exclude_ids`、`channels`三个列表，至少写一个，含义与`--id`、`--exclude-id`、`--channel`相同，见[只要部分报文](#convert-filter)。ID写整数（`485`）或文字（`"0x1E5"`、`"0x100-0x1FF"`），通道写从1起的整数。|
|ranges|列表|否|无|每项`{name, start, end}`，写法与`--range`相同；截多段时每项都要`name`；一端不限时省略那一项。时间戳位数多时用引号写成文字，避免小数被截断。|
|execution.process_count|正整数|否|1|读ASC时最多用几个进程；命令行`--process-count`优先。|

通道改号与时间挪动写在`paths`的文件项里，与`offset`、`start`的写法相同：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths:                       # 输入文件；文件项里可写这个文件的通道改号与时间挪动
      - A.blf                    # 不改号、不挪动的文件直接写路径
      - path: B.blf              # 指定这个文件的路径；相对路径从本配置文件所在目录计算
        channel_map: 2           # 只用于报文文件转换：把这个文件的报文改记为别的通道；整数为全部改记，{"原通道": 新通道}逐个通道改
        time_shift: -0.35s       # 只用于报文文件转换：把这个文件的报文时间整体挪动；带单位，负数往前挪
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: 两路                   # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    split: false                 # false合成一个文件，等于命令行--merge
```

分析配置不接受`channel_map`、`time_shift`；要分析分通道录制的文件，在分析配置里把它们写成两个来源，各自配DBC。

只要通道1上`0x100`到`0x1FF`的报文、但不要`0x1FF`时，在`outputs.can_frames`下加：

```yaml
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: 通道1报文              # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    filter:                      # 按报文ID或通道只写出一部分报文；省略时写出全部报文
      ids: ["0x100-0x1FF"]       # 只写出这些报文ID；0x开头按十六进制，范围写成"0x100-0x1FF"
      exclude_ids: ["0x1FF"]     # 不写出这些报文ID；与ids同时写时先选后去
      channels: [1]              # 只写出这些通道的报文；通道从1起
```

转换配置不写`config_version`、`dataset`；写了`signals`、`calculations`、`rules`、`windows`等分析内容时报错，提示改用`chronaxis run`。用配置文件时，`--name`、`--format`、`--merge`、`--file-merge`、`--range`、`--id`、`--exclude-id`、`--channel`、`--channel-map`、`--time-shift`都写在配置里，命令行不能再写；`--output`、`--process-count`与`--json`照常写。

## 在Python里转换

```python
from chronaxis import convert_can_files

result = convert_can_files(['C:/data/can_*.asc'], '结果目录', name='{source}_接续', ids=['0x1E5'])
print(result.files, result.record)
print([item['frames'] for item in result.details['outputs']])
```

`convert_can_files(inputs, output, *, name, format=None, merge=False, file_merge=None, ranges=None, ids=None, exclude_ids=None, channels=None, channel_map=None, time_shift=None, process_count=None)`的参数与命令行一一对应：`inputs`为输入路径列表或一个转换配置文件路径；`ranges`为列表，每项是与`--range`相同的文字，或含`name`、`start`、`end`的字典；`ids`、`exclude_ids`为列表，每项是ID整数或文字（`'0x1E5'`、`'0x100-0x1FF'`），`channels`为通道整数列表；`file_merge`为`'merge_by_time'`、`'strict_validation'`或`'move_to_follow'`，`None`表示没写；`channel_map`为字典，键为文件名（或路径、通配符），值为新通道整数或`{原通道: 新通道}`，例如`{'B.blf': 2}`；`time_shift`为字典，值为带单位的文字，例如`{'B.blf': '-0.35s'}`。返回值的`files`是写出的各文件路径，`record`是文本转换记录的路径，`file_merge`与`notes`是实际的文件衔接方式及说明，`details`是转换记录的全部内容（字典，时间为纳秒整数，与`--json`的`details`相同）。参数或配置不对时抛出`PlanValidationError`，某一段一帧都没有、筛选后一帧都没有或来源内容不能转换时抛出`ValueError`，读写失败时抛出`OSError`；任何异常抛出前本次写出的文件都已删除。

## 常见报错

|报错里的说法|原因|怎么改|
|---|---|---|
|`write an output file name without extension`|没写`--name`|加`--name`，多个源文件时含`{source}`|
|`the file name must contain {source}`|多个源文件分开写出，名字一样会重名|名字里加`{source}`，或写`--merge`合成一个文件|
|`Placeholder {source} cannot be used here`|写了`--merge`，只写一个文件|去掉`{source}`|
|`already has files with these names`|上次已经转换过|换一个`--name`或结果目录；已有文件不会被覆盖|
|`The input mixes ASC and BLF; write --format asc, blf or csv`|输入两种格式都有|写`--format asc`、`blf`或`csv`|
|`has only a time of day`|ASC、BLF的文件里记录的是日期时间|连日期一起写，或写`文件名@秒数`|
|`is seconds stored in the frames; with several input files write "FILE@SECONDS"`|多个输入文件时只写了秒数|写成`can_2.asc@8.5`|
|`No frames in these ranges`|这段时间文件里没有报文，常见于12小时制与24小时制写错|对照报错里列出的文件记录起止时刻改写|
|`When cutting several ranges, name each one`|多段里有段没写`段名=`|每段写`段名=起点~终点`，`--name`里用`{range}`|
|`start … is not earlier than end …`|起点写在终点之后|对调或改正时间|
|`--id[1] … cannot read "1E5"`|十六进制没写`0x`|写成`0x1E5`|
|`--channel[0] … a channel must be an integer from 1`|写了0或不是整数|通道从1起，写`--channel 1`|
|`No frames match the filter … in the whole input`|文件里没有这个ID或通道，或截取的时间段里没有|对照报错里列出的ID与通道改写；截了时间段时也核对时间|
|`no input file matches`|`--channel-map`、`--time-shift`写的文件名对不上输入|照输入文件名写，或用通配符|
|`matches 2 input files ... write the path`|输入里有同名文件|写这个文件的路径|
|`would put channels 1 and 2 of B.blf on one channel`|对有几个通道的文件写了整份改号|逐个通道写，例如`--channel-map B.blf:1=3 --channel-map B.blf:2=4`|
|`the new channel must be a whole number from 1 to 255`|新通道号不在1至255|改成1至255的整数|
|`has more than one channel mapping`、`has more than one time shift`|同一个文件写了两次（含通配符重复对上）|每个文件只写一次；逐通道改号时每个原通道只写一次|
|`time_shift needs source_type asc_or_blf or can_asc`|转换配置里写了`source_type: can_blf`又写`time_shift`|删去`source_type`，程序自动选择|

## 与分析配置里导出报文的关系

分析配置的`outputs.can_frames`也能写出报文文件，规则相同（包括`filter`筛选），但默认合成一个文件（`split`省略时为`false`），文件名同样由`name`给出。只为修正分卷时间、换格式、截一段或只要部分报文时，用转换命令更简单，不用写信号、DBC与分析内容。
