# 报文文件转换

`chronaxis can convert`把ASC、BLF、MF4文件转换成ASC、BLF、MF4或原始报文CSV文件。转换时可以截取一段或几段时间、按报文ID和通道只写出一部分报文，还可以把按通道分开录制的几份文件合成一份。它不做分析、不解码信号，所以**不需要DBC**；只有[按信号改写报文](frame-edit.md)时才要DBC。转换不改报文的ID、数据和通道（除非写了[`--channel-map`](#convert-channels)或[按信号改写](frame-edit.md)），也不改每条报文记录的日期时间（除非写了[`--file-merge move_to_follow`](#convert-file-merge)或[`--time-shift`](#convert-channels)）；输出文件里时间的写法按[写出时间与日期行](#convert-times)一节的规则重新计算。

常见用途：

- 把BLF转成ASC（或反过来），交给别的工具读，见[输出格式](#convert-format)。
- 记录仪把一次记录切成了几个分卷，每个分卷的行时间都从0开始；转换后各文件共用一个日期行，在CANoe里一起加载时按真实先后排开，见[写出时间与日期行](#convert-times)。
- 从很长的记录里截出故障前后的一段，见[截取时间段](#convert-range)。
- 把很长的记录按时长或帧数切成几个小文件，方便传输或在工具里打开，见[把大文件切小](#convert-pieces)。
- 只要某几个报文或某个通道的报文，见[按报文ID和通道筛选](#convert-filter)。
- 两台记录仪分别录了不同的总线，合成一个文件，见[合并分通道录制的文件](#convert-channels)。
- 把某个信号改成指定的值，例如造一份电压异常或车速为0的测试数据，并让计数器、校验码仍然正确，见[按信号改写报文](frame-edit.md)。
- 要看报文解出来的信号值，用[报文解码导出CSV](frame-decode.md)（`chronaxis can decode`）。

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/convert`里。`vol1.asc`、`vol2.asc`、`vol3.asc`是同一次记录的三个分卷，日期行依次是15:59:06、15:59:16、15:59:26，每个分卷的行时间都从0开始；通道1每2秒一条`0x100`，通道2在第1、5秒各一条`0x1E5`，只有`vol2.asc`在第3秒有一条`0x200`。`loggerA.blf`、`loggerB.blf`模拟两台同时录制的记录仪。这些都是合成数据，只用于说明。例子输出里的`<结果目录>`、`<examples>`代表实际的绝对路径。

<a id="convert-options"></a>
## 命令格式与参数一览

```text
chronaxis can convert 输入… --output 结果目录 --name 输出文件名 [其他参数]
```

|参数|必填|省略时|作用|对报文时间的影响|详见|
|---|---|---|---|---|---|
|输入…|是|—|ASC、BLF、MF4文件、目录或通配符，可写多个；或一个转换配置文件|—|[输入文件](#convert-input)|
|`--output 目录`|是|—|结果目录，不存在时新建；已有文件不会被覆盖|—|[结果目录](#convert-output)|
|`--name 名字`|是|—|输出文件名，不带扩展名；可用占位符`{source}`、`{range}`、`{piece}`|—|[输出文件名](#convert-name)|
|`--format asc\|blf\|csv\|mf4`|输入里几种格式混用时必填|输入全是ASC写ASC，全是BLF写BLF，全是MF4写MF4|输出格式|写成CSV时只到微秒、没有日期行|[输出格式](#convert-format)|
|`--merge`|否|每个源文件写一个文件|把全部报文合成一个文件|—|[分开写出与合成一个文件](#convert-merge)|
|`--range [段名=]起点~终点`|否|转换全部报文|截取时间段，可写多个|日期行按每段写出的第一帧取|[截取时间段](#convert-range)|
|`--piece-duration 时长`|否|不切|把输出按时长切成几份，例如`600s`；与`--piece-frames`二选一|各份共用一个日期行，时间接着往下走|[把大文件切小](#convert-pieces)|
|`--piece-frames 帧数`|否|不切|把输出按帧数切成几份，例如`1000000`|同上|同上|
|`--id ID`|否|不按ID筛选|只写出这些报文ID，可写多个|日期行按筛选后写出的第一帧取|[按报文ID和通道筛选](#convert-filter)|
|`--exclude-id ID`|否|不排除|不写出这些报文ID，可写多个|同上|同上|
|`--channel 通道`|否|不按通道筛选|只写出这些通道的报文，可写多个|同上|同上|
|`--file-merge 取值`|否|`merge_by_time`，细则见详见一栏|多个文件在时间上怎么接：`strict_validation`、`merge_by_time`、`move_to_follow`|`move_to_follow`会挪动后面文件的报文时间|[多个文件的时间接续](#convert-file-merge)|
|`--channel-map 文件=通道`|否|不改通道|把某个文件的报文改记为别的通道，可写多个|—|[合并分通道录制的文件](#convert-channels)|
|`--time-shift 文件=时间`|否|不挪动|把某个文件的报文时间整体挪动，可写多个|会挪动这个文件的报文时间|同上|
|`--process-count N`|否|1，或配置文件里的值|读ASC时最多用几个进程|—|—|
|`--json`|否|打印文字摘要|结束时打印一行JSON，给程序读|—|[结果目录](#convert-output)|

只有输入、`--output`、`--name`必须写。三个常用的例子：

```powershell
chronaxis can convert data/can/convert/vol*.asc --format blf --merge --name all --output 结果目录
```

把三个分卷转成一个BLF文件`all.blf`。

```powershell
chronaxis can convert data/can/convert/vol*.asc --range "2026-07-03 15:59:18~2026-07-03 15:59:28" --merge --name cut --output 结果目录
```

截出15:59:18到15:59:28（不含）这10秒，写成`cut.asc`。

```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x1E5 --merge --name id_1E5 --output 结果目录
```

只写出ID为`0x1E5`的报文，写成`id_1E5.asc`。

<a id="convert-input"></a>
## 输入文件

输入写在`can convert`后面，可以是：

- 一个或几个文件：`data/can/convert/vol1.asc data/can/convert/vol2.asc`；
- 目录：读其中全部ASC、BLF与MF4（`.mf4`、`.mdf`）文件；
- 通配符：`data/can/convert/vol*.asc`。

几种写法可以混用，几种格式也可以混在一起（这时必须写`--format`）。目录与通配符按文件名的自然顺序排列（`vol2`排在`vol10`前面），这个顺序在`--file-merge strict_validation`时就是读取顺序。

只有一个输入文件时，`--name`不需要占位符，例如：

```powershell
chronaxis can convert data/can/convert/vol2.asc --name vol2_only --output 结果目录
```

写出`vol2_only.asc`。

原始报文CSV要写列映射，命令行写不了，只能用[转换配置文件](#convert-config)转换。参数里只有一个`.yaml`、`.yml`或`.json`文件时，程序按转换配置文件读。

<a id="convert-format"></a>
## 输出格式（--format）

不写`--format`时，输入全是ASC就写ASC，全是BLF就写BLF，全是MF4就写MF4；几种都有时必须写，否则报`The input files have different formats; write --format asc, blf, csv or mf4`。

|输出格式|写成什么样|
|---|---|
|`asc`|按Vector ASC格式写出，文件头有日期行。来源也是ASC时，每行报文照抄原文件的这一行，只改行首的时间（原来的列宽、空格、行尾附加内容都保留）；来源是BLF、MF4时按程序的格式生成。时间能保留到纳秒：整微秒时写6位小数，否则写9位|
|`blf`|按BLF格式写出。来源也是BLF时保留原来的报文对象类型；时间到纳秒|
|`mf4`|按MDF 4.1格式写出，可以用测量软件打开；时间到纳秒。同一时刻不同种类的帧、文件头时区等细节见[转换成MF4](mdf-files.md#mdf-convert)|
|`csv`|原始报文CSV，GBK编码，表头为`序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,`。时间戳写成当天的“时:分:秒.毫秒.微秒”，不足1微秒的部分舍去，没有日期；只写经典数据帧和远程帧，遇到错误帧或CAN FD帧时报错|

例如把`vol1.asc`写成CSV：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol1.asc --format csv --name vol1 --output 结果目录
```

写出的`vol1.csv`：

<!-- convert-file: vol1.csv -->
```text
序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,
0,1,接收,15:59:06.000.0,0x00000100,标准帧,数据帧,0x08,10 00 00 00 00 00 00 00 ,
1,2,接收,15:59:07.000.0,0x000001e5,标准帧,数据帧,0x04,10 20 30 10 ,
2,1,接收,15:59:08.000.0,0x00000100,标准帧,数据帧,0x08,11 00 00 00 00 00 00 00 ,
3,1,接收,15:59:10.000.0,0x00000100,标准帧,数据帧,0x08,12 00 00 00 00 00 00 00 ,
4,2,接收,15:59:11.000.0,0x000001e5,标准帧,数据帧,0x04,10 20 30 11 ,
5,1,接收,15:59:12.000.0,0x00000100,标准帧,数据帧,0x08,13 00 00 00 00 00 00 00 ,
6,1,接收,15:59:14.000.0,0x00000100,标准帧,数据帧,0x08,14 00 00 00 00 00 00 00 ,
```

<a id="convert-merge"></a>
## 分开写出与合成一个文件（--merge）

默认每个源文件写一个输出文件；写`--merge`时全部报文合成一个文件。

|写法|输出文件|`--name`|
|---|---|---|
|不写`--merge`，多个源文件|每个源文件一个，范围内没有报文的源文件不写空文件|必须含`{source}`，换成各自的源文件名|
|不写`--merge`，一个源文件|一个|不用占位符|
|写`--merge`|一个，按时间排好|不能含`{source}`|
|截多段（`--range`写了几次）|每段按上面的规则各写一份|另须含`{range}`|

不写`--merge`时，三个分卷写出三个文件：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --name "{source}_out" --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <结果目录>
  vol1_out.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  vol2_out.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  vol3_out.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
record         <结果目录>\conversion_record_20261228_091101_600116.txt
html report    <结果目录>\conversion_report_20261228_091101_600116.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

写`--merge`时写出一个文件：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --merge --name all --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <结果目录>
  all.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
record         <结果目录>\conversion_record_20261228_091103_005100.txt
html report    <结果目录>\conversion_report_20261228_091103_005100.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

两种写法写出的报文完全相同，日期行也相同（见[写出时间与日期行](#convert-times)），只差分成几个文件。分开写出的几个文件在CANoe里一起加载，时间轴与合成一个文件时相同。

`--merge`与`--file-merge`是两件事：`--merge`决定写成几个文件，`--file-merge`决定各源文件在时间上怎么接，两个可以同时写。

`html report`一行是这次转换的[HTML报告](html-report.md)：内容与转换记录相同，排成一页用浏览器看；加`--no-report`不写。

终端里的`note`一行是说明，不是错误：这三个ASC分卷各从自己的日期行计时，程序按日期把它们排到一条时间轴上，见[多个文件的时间接续](#convert-file-merge)。

<a id="convert-name"></a>
## 输出文件名（--name）

`--name`必须写，程序不会自己起名。值是不带扩展名的文件名，程序按输出格式加`.asc`、`.blf`、`.mf4`或`.csv`；写了扩展名时必须与输出格式一致，例如输出ASC时写`all.asc`也可以，写`all.blf`会报错。

一次写出几个文件时，用占位符让各文件名字不同：

|占位符|换成|什么时候必须写|
|---|---|---|
|`{source}`|源文件名，不含扩展名|没写`--merge`且有多个源文件|
|`{range}`|截取段的段名|截多段|
|`{piece}`|切成几份时这一份的序号，从1起；同一路切出10份及以上时补零到同样位数（01至12）|写了`--piece-duration`或`--piece-frames`|

除占位符外不能写花括号。名字里不能有`\ / : * ? " < > |`，不能是`.`或`..`，加上扩展名后不超过128个字符。PowerShell把不带引号的花括号当作代码块，含占位符的名字要加引号，例如`--name "{source}_out"`。

运行前程序按全部可能的输出文件名检查一遍：同一次转换里不能有两个文件同名（不分大小写）；结果目录里已有同名文件时报错并列出这些文件，一个也不写，已有文件不会被覆盖。

<a id="convert-times"></a>
## 写出时间与日期行

### 报文的日期时间不变

每条报文记录的日期时间，转换前后相同。只有两种情况会挪动：

- `--file-merge move_to_follow`：从第二个文件起，把后一个文件整体挪到前一个文件之后，见[多个文件的时间接续](#convert-file-merge)。
- `--time-shift 文件=时间`：把这个文件的报文整体挪动，见[合并分通道录制的文件](#convert-channels)。

### 一次转换只用一个日期行

ASC文件里每行开头写的是“距日期行多少秒”，所以同一个日期时间，日期行不同时写出的秒数也不同。转换时**每次只用一个时间依据：写出的第一帧所在文件的日期**。ASC输出用这个文件的日期行；BLF没有日期行，文件头里的开始时刻取写出的第一帧所在的毫秒。不写`--merge`时，这次写出的几个文件都用这同一个依据。截多段时，每段各取各的。

所以有多个源文件时，后面文件的行首秒数会重新计算。上一节不写`--merge`的例子里，`vol2_out.asc`用的是`vol1.asc`的日期行（15:59:06），原来第0秒的报文写成第10秒：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --name "{source}_out" --output 结果目录
```

<!-- convert-file: vol2_out.asc -->
```text
date Fri Jul 03 03:59:06.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:06.000 pm 2026
  10.000000 1  100             Rx   d 8 20 00 00 00 00 00 00 00
  11.000000 2  1E5             Rx   d 4 10 20 30 20
  12.000000 1  100             Rx   d 8 21 00 00 00 00 00 00 00
  13.000000 1  200             Rx   d 2 AA 55
  14.000000 1  100             Rx   d 8 22 00 00 00 00 00 00 00
  15.000000 2  1E5             Rx   d 4 10 20 30 21
  16.000000 1  100             Rx   d 8 23 00 00 00 00 00 00 00
  18.000000 1  100             Rx   d 8 24 00 00 00 00 00 00 00
End TriggerBlock
```

原文件`vol2.asc`的日期行是15:59:16，第一行是`0.000000`。两种写法表示的都是15:59:16，报文的日期时间没有变。

“写出的第一帧”指截取、筛选之后实际写出的第一帧，所以截取和筛选会改变以哪个文件为准：

|情况|以哪个文件的日期为准|写出的行首时间|
|---|---|---|
|多个源文件，没有截取、筛选|第一个文件|第一个文件与原文件相同；后面的文件重新计算（例如`vol2`的0秒写成10秒）|
|只给一个文件|这个文件|与原文件相同|
|截取时间段（`--range`）|每段写出的第一帧所在的文件|一段只落在一个文件里时与原文件相同；跨文件时同上第一行|
|按ID或通道筛选（`--id`、`--exclude-id`、`--channel`）|筛选后写出的第一帧所在的文件|只留下后面文件里的报文时，用那个文件自己的日期行，例子见下|
|写成CSV（`--format csv`）|—|没有日期行，每行写当天的时刻|
|来源没有日期（ASC没有日期行，或原始报文CSV只有经过时间）|—|不写日期行，只写经过的秒数|

例如只留`0x200`，它只在`vol2.asc`里，写出的文件用`vol2.asc`的日期行，行首与原文件相同：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x200 --name "{source}_0x200" --output 结果目录
```

<!-- convert-file: vol2_0x200.asc -->
```text
date Fri Jul 03 03:59:16.000 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Jul 03 03:59:16.000 pm 2026
   3.000000 1  200             Rx   d 2 AA 55
End TriggerBlock
```

一次转换里不能让几个输出文件各用各的日期行。要保留每个文件原来的日期行，就一个文件一个文件地分别转换，例如上面[输入文件](#convert-input)一节只给`vol2.asc`的例子。

<a id="convert-range"></a>
## 截取时间段（--range）

`--range`截取一段，可以写多个，每个截一段：

```powershell
chronaxis can convert data/can/convert/vol*.asc --range "2026-07-03 15:59:18~2026-07-03 15:59:28" --merge --name cut --output 结果目录
```

一段写成`起点~终点`：包含起点、不含终点。帧在不在这一段里，按文件里记录的精确时刻判断：恰好在起点那一刻的帧写出，恰好在终点那一刻的帧不写出，ASC、BLF与MF4相同，所以首尾相接的两段既不会漏帧也不会重复。一端不限时空着：`"2026-07-03 15:59:18~"`截到末尾，`"~2026-07-03 15:59:18"`从第一帧截起，见[只写终点](#convert-range-end)。截出的文件按[写出时间与日期行](#convert-times)的规则写时间：上例的第一帧在`vol2.asc`里，所以用`vol2.asc`的日期行。

### 时间的写法

时间的写法跟文件里记录时间的方式一致：

|文件里记录的时间|写法|例子|
|---|---|---|
|ASC日期行，BLF、MF4文件头（有日期）|日期时间，必须带日期|`2026-07-03 15:59:18.5`|
|ASC、BLF、MF4报文自带的秒数|`文件名@秒数`|`vol2.asc@2.5`|
|原始报文CSV时间列是日期时间|日期时间|`2026-07-03 15:59:18.5+08:00`|
|原始报文CSV时间列只有时刻|只写时刻|`15:59:18.5`|
|原始报文CSV时间列是数字时间戳|与文件里的数一样|`1783065558.5`|

**报文自带的秒数**指ASC每行开头的秒数，或BLF、MF4报文距本文件文件头开始时刻的秒数，不是自1970年起的秒数。每个分卷都从0计，所以有多个输入文件时写成`文件名@秒数`：

- 终点不写文件名时沿用起点的文件：`vol2.asc@2~6`是第二卷的2到6秒。
- 跨卷时两端都写文件名：`vol2.asc@6~vol3.asc@2`。
- 只有一个输入文件时可以只写秒数：`2~6`。

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --range vol2.asc@2~6 --name "{source}_2to6" --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <结果目录>
  vol2_2to6.asc  4 frames  2026-07-03 15:59:18.000 ~ 15:59:21.000
record         <结果目录>\conversion_record_20261228_091107_232151.txt
html report    <结果目录>\conversion_report_20261228_091107_232151.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

原始报文CSV的日期时间按UTC记录，截取时要在时间后写时区（或在转换配置来源的`time.timezone`里声明）。

<a id="convert-range-end"></a>
### 只写终点

起点空着，就从文件的第一帧截起，到终点为止。下例取`vol1.asc`开头4秒：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol1.asc --range "~vol1.asc@4" --name head --output 结果目录
```

<!-- convert-output -->
```text
converted      1 source file -> 1 ASC file
output folder  <结果目录>
  head.asc  3 frames  2026-07-03 15:59:06.000 ~ 15:59:08.000
record         <结果目录>\conversion_record_20261228_091108_617763.txt
html report    <结果目录>\conversion_report_20261228_091108_617763.html
file order     merge_by_time (frames sorted by recorded time)
```

`vol1.asc`在0、1、2、4秒……各有一帧。写出的是0、1、2秒三帧，恰好在4秒的那一帧是终点，不写出。终点也可以写日期时间：`--range "~2026-07-03 15:59:10"`结果相同。写在转换配置里时，`ranges`的这一项只写`end`：

```yaml
ranges:                          # 要截取的时间段
  - end: vol1.asc@4              # 只写终点：从第一帧起，到4秒为止（不含）
```

### 12小时制与24小时制

时刻里**没写am/pm时按24小时制**：`15:59:10`是下午3点59分。**写了am/pm时按12小时制**：`3:59:10 pm`与`15:59:10`相同，`12:00:00 am`是零点，`12:00:00 pm`是中午。

比较的是**文件里记录的日期时间**，不是实际发生的时刻。有的记录仪把下午的记录写成了“03:59:06 am”，截这样的文件要按文件里的写法写`2026-07-03 03:59:10`或`2026-07-03 3:59:10 am`；写`2026-07-03 15:59:10`会报`No frames in these ranges`（一帧都没有），并列出文件里记录的起止时刻，照着改就可以。

### 截多段

截多段时每段都要起名（写在`=`前面），并在`--name`里用`{range}`：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --range 第一段=vol1.asc@4~8 --range 第二段=vol3.asc@0~4 --name "{source}_{range}" --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 2 ASC files
output folder  <结果目录>
  vol1_第一段.asc  3 frames  2026-07-03 15:59:10.000 ~ 15:59:12.000
  vol3_第二段.asc  3 frames  2026-07-03 15:59:26.000 ~ 15:59:28.000
record         <结果目录>\conversion_record_20261228_091110_006507.txt
html report    <结果目录>\conversion_report_20261228_091110_006507.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
```

两段各取各的日期行，所以`vol3_第二段.asc`用的是`vol3.asc`的日期行，行首与原文件相同。不写`--merge`时，一段跨卷就在这一段涉及的每个源文件各写一个文件；各段可以重叠，重叠部分在各段里各写一次；全部段一次读取写出。段名不能含`\ / : * ? " < > | = ~ { }`，不能重复。

<a id="convert-pieces"></a>
## 把大文件切小（--piece-duration、--piece-frames）

很长的记录可以按时长或帧数切成几个文件，方便传输，或在打不开大文件的工具里一份一份地看。两个参数二选一：

- `--piece-duration 时长`：每份最多这么长时间，单位`s`、`ms`、`us`或`ns`（10分钟写`600s`）。
- `--piece-frames 帧数`：每份最多这么多帧，正整数；最后一份可以不满。

`--name`里必须写`{piece}`，程序换成这一份的序号。把三个分卷合成一路、每10秒一份：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --merge --piece-duration 10s --name "part_{piece}" --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <结果目录>
  part_1.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  part_2.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  part_3.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
record         <结果目录>\conversion_record_20261228_091111_420106.txt
html report    <结果目录>\conversion_report_20261228_091111_420106.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
pieces         every 10 s
```

切的规则：

- **按时长**：第1份从起点开始，每过一个时长换下一份。起点是截取段的起点（写了`--range`且起点不空时），否则是这一路输出的第一帧。每份包含起点、不含终点，按记录的精确时刻判断：正好落在分界时刻的帧归下一份。上面的例子从15:59:06开始，15:59:16的那一帧在第2份。
- **按帧数**：按写出的先后每满N帧换下一份。同一时刻的几帧可能分在两份里。
- **先做别的，再切**：截取时间段、按ID和通道筛选、改通道与挪时间、按`--file-merge`接好以后再切；帧数只数写出的帧。
- **空的时段不写文件**：记录中间断了很久、某个时长里一帧都没有时，不写空文件；序号按实际写出的文件连续编，不跳号。每份的起止写在转换记录里。
- **序号补零**：同一路切出10份及以上时，序号补零到同样位数（共12份写01至12），按文件名排序就是时间先后。

不写`--merge`时（默认每个源文件一份），每个源文件的输出各自切，名字里同时要有`{source}`；截多段时每段各自切，名字里同时要有`{range}`。每个分卷每5帧一份：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --piece-frames 5 --name "{source}_{piece}" --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 6 ASC files
output folder  <结果目录>
  vol1_1.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
  vol1_2.asc  2 frames  2026-07-03 15:59:12.000 ~ 15:59:14.000
  vol2_1.asc  5 frames  2026-07-03 15:59:16.000 ~ 15:59:20.000
  vol2_2.asc  3 frames  2026-07-03 15:59:21.000 ~ 15:59:24.000
  vol3_1.asc  5 frames  2026-07-03 15:59:26.000 ~ 15:59:31.000
  vol3_2.asc  2 frames  2026-07-03 15:59:32.000 ~ 15:59:34.000
record         <结果目录>\conversion_record_20261228_091112_820741.txt
html report    <结果目录>\conversion_report_20261228_091112_820741.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
pieces         every 5 frames
```

各份共用这次输出的日期行（BLF共用文件头的开始时刻），时间接着往下走，与[分开写出](#convert-merge)的做法相同：

- 几份一起在CANoe里加载时首尾相接，不叠在一起。
- 只加载其中一份时，它的时间从它在整段记录里的位置开始（例如每份600秒时，第3份从1200秒开始），不是从0开始。

转换记录与终端摘要多一行`pieces`写出切法；终端只列前20个文件，转换记录里列全。用转换配置文件时写在`outputs.can_frames.pieces`里，见[用配置文件转换](#convert-config)。

切分仍是一趟读取。十个真实BLF（9,355,304帧）合成一路时，每600秒一份比不切多用约1.5秒（开发电脑上实测一次，仅供参考）。

<a id="convert-filter"></a>
## 按报文ID和通道筛选（--id、--exclude-id、--channel）

只要某几个报文或某几个通道时，用下面三个参数，都可以写多个：

|参数|作用|例子|
|---|---|---|
|`--id`|只写出这些报文ID|`--id 0x1E5 --id 0x100-0x1FF`|
|`--exclude-id`|不写出这些报文ID|`--exclude-id 0x7DF`|
|`--channel`|只写出这些通道的报文，通道从1起|`--channel 2`|

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x100-0x2FF --exclude-id 0x200 --channel 1 --merge --name ch1 --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <结果目录>
  ch1.asc  15 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
record         <结果目录>\conversion_record_20261228_091114_234777.txt
html report    <结果目录>\conversion_report_20261228_091114_234777.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         IDs 0x100-0x2FF; excluded IDs 0x200; channels 1
```

ID的写法：`0x`开头按十六进制（`0x1E5`），只有数字按十进制（`485`，与`0x1E5`相同）；范围写成`0x100-0x1FF`，两端都含。不带`0x`的十六进制（如`1E5`）看不懂，会报错并指出是第几个`--id`。

规则：

- 只比较ID的数值：标准帧与扩展帧数值相同时都算。
- `--id`与`--exclude-id`同时写时先选后去：上例先选`0x100`—`0x2FF`，再去掉`0x200`。
- 几个参数同时写时都要满足：上例只留通道1上的报文。
- 错误帧没有ID：写了`--id`时不写出；只写`--exclude-id`或`--channel`时按通道决定。远程帧与CAN FD帧按ID与通道筛选。
- 筛掉的报文不写出、不计帧数；留下的报文内容不变，日期时间不变。写出的行首时间按筛选后写出的第一帧所在的文件计算，可能与不筛选时不同，见[写出时间与日期行](#convert-times)。
- 筛选后一帧都没有（截了时间段时，任一段一帧都没有）时报错，并列出文件里实际有的报文ID（最多20个）与通道，一个文件也不写：

<!-- convert-run error -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --id 0x7FF --merge --name none --output 结果目录
```

<!-- convert-output -->
```text
Conversion failed (this run's files in the result folder were deleted; existing files are unchanged): No frames match the filter (ID 0x7FF) in the whole input. Frame IDs in the files: 0x100, 0x1E5, 0x200 (3 in all); channels: 1, 2; check the filter
```

不知道文件里有哪些ID、通道时，先用[`chronaxis inspect`](cli.md#查看输入概览)看一遍。筛选条件写在转换记录里。转换配置文件写在`outputs.can_frames.filter`里，见[用配置文件转换](#convert-config)；分析配置的报文导出也能写同样的`filter`，见[CAN报文导出](can-exports.md)。

<a id="convert-file-merge"></a>
## 多个文件的时间接续（--file-merge）

有多个输入文件时，`--file-merge`决定它们在时间上怎么接，取值与分析配置的`file_merge`相同：

|取值|做法|报文时间|
|---|---|---|
|`merge_by_time`（默认）|全部报文按记录的日期时间排在一起；相邻文件交叠超过1秒时写一条警告|不变|
|`strict_validation`|按输入给出的先后一个接一个读；后一个文件开头早于前一个结尾就报错|不变|
|`move_to_follow`|第一个文件不动；从第二个文件起，把后一个文件整体挪到前一个后面，第一帧在前一个文件最后一帧之后1微秒，逐个文件累计|后面文件的报文时间被挪动|

不写`--file-merge`时按`merge_by_time`处理，但有两种情况各文件的时间不能相互比较，改为按给出的先后读（与`strict_validation`相同，时间回退照样报错），并写一条说明：有ASC或MF4文件没有日期；或同一次转换里几种格式混用。

几个ASC分卷各从自己的日期行计时时，终端与转换记录的`note`里写一条说明（见上文[分开写出与合成一个文件](#convert-merge)的例子），表示程序已按各分卷的日期把它们排到一条时间轴上。各取值的时间轴示意图与选法见[文件的时间如何接续](continuous-files.md#file-merge)。

分卷的日期只记到整秒、交界处交叠时，默认的`merge_by_time`会让交界处两卷的报文交替出现，在CANoe里看到数值来回跳。这时写`move_to_follow`。下例三个分卷之间有空档，挪动后空档被合拢，程序写出警告：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --file-merge move_to_follow --merge --name follow --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 1 ASC file
output folder  <结果目录>
  follow.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:30.000002
record         <结果目录>\conversion_record_20261228_091117_072053.txt
html report    <结果目录>\conversion_report_20261228_091117_072053.html
file order     move_to_follow (each file moved to follow the one before)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
               move_to_follow: vol2.asc moved by -1.999999 s
               move_to_follow: vol3.asc moved by -3.999998 s
               Warning: vol2.asc was moved earlier by 1.999999 s. There was a gap after the previous file, and moving closed it.
               Warning: vol3.asc was moved earlier by 3.999998 s. There was a gap after the previous file, and moving closed it.
```

每个文件挪了多少写在终端摘要和转换记录的`note`里。转换配置文件里写来源的`file_merge`。

<a id="convert-channels"></a>
## 合并分通道录制的文件（--channel-map、--time-shift）

同一事件的几个CAN通道有时分别录成不同的文件，例如两台记录仪各录一路总线。两份文件的时间几乎完全重叠，合成一个文件就能在CANoe里一起看：

```text
文件里记下的时间（从左到右变晚）
A.blf  |11111111111111111111111111|   记录仪A录动力总线，记成通道1
B.blf  |11111111111111111111111111|   记录仪B录底盘总线，也记成通道1

合并，并把B.blf改记为通道2
out    |12121212121212121212121212|   按时间排；A的报文在通道1，B的报文在通道2
```

两台记录仪通常都把自己录的那一路记成通道1。直接合并时报文能按时间排好，但两路都在通道1上分不开；两路都有的ID（例如网关转发的报文）还会在两路的值之间来回跳。所以合并时给其中一份改通道号。

### 先用inspect看两份文件

[`chronaxis inspect`](cli.md#查看分卷交界)把交叠超过较短一份一半的两份文件当作同时录制，列出两边的通道、两边都有的ID，并给出改号写法。随册的`loggerA.blf`（`0x100`）与`loggerB.blf`（`0x300`）都记成通道1，`loggerB.blf`比`loggerA.blf`晚0.2秒开始：

<!-- convert-run -->
```powershell
chronaxis inspect data/can/convert/loggerA.blf data/can/convert/loggerB.blf
```

<!-- convert-output -->
```text
File: <examples>\data\can\convert\loggerA.blf
  BLF, 5 records: data frames 5, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2026-07-03 15:59:06.000 ~ 15:59:10.000
  Date reference: 2026-07-03 15:59:06 (BLF header start time)
  Channels: channel 1: 5 frames
  Analysis time (relative): 1783094346 ~ 1783094350 s; write domain and offset in the config with this time
  (relative time for BLF keeps the timestamps in the file, usually seconds since 1970)
  - channel 1 0x100: 5 frames, 1783094346 ~ 1783094350 s, period 1000.0 ~ 1000.0 ms, DLC [8]
File: <examples>\data\can\convert\loggerB.blf
  BLF, 5 records: data frames 5, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2026-07-03 15:59:06.200 ~ 15:59:10.200
  Date reference: 2026-07-03 15:59:06.2 (BLF header start time)
  Channels: channel 1: 5 frames
  Analysis time (relative): 1783094346.200000048 ~ 1783094350.200000048 s; write domain and offset in the config with this time
  (relative time for BLF keeps the timestamps in the file, usually seconds since 1970)
  - channel 1 0x300: 5 frames, 1783094346.200000048 ~ 1783094350.200000048 s, period 1000.0 ~ 1000.0 ms, DLC [2]

Volumes: 2 ASC/BLF files, in the given order
  1  loggerA.blf
     2026-07-03 15:59:06.000 ~ 15:59:10.000
  2  loggerB.blf (overlaps the previous volume by 3.800 s)
     2026-07-03 15:59:06.200 ~ 15:59:10.200
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  loggerA.blf and loggerB.blf were recorded at the same time (overlap 3.800 s).
  Both use channel 1, and no ID is on both.
  To keep them apart in one file, give one of them another channel: --channel-map loggerB.blf=2
  Merge them with merge_by_time (the default). If they are parts of one recording, check the file order.
  move_to_follow is not suggested: some files were recorded at the same time, and moving them would put frames that happened together at different times.
```

### 改通道号（--channel-map）

照着建议给`loggerB.blf`改号：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --channel-map loggerB.blf=2 --name two_loggers --output 结果目录
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <结果目录>
  two_loggers.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.200
record         <结果目录>\conversion_record_20261228_091119_858992.txt
html report    <结果目录>\conversion_report_20261228_091119_858992.html
file order     merge_by_time (frames sorted by recorded time)
note           loggerA.blf and loggerB.blf were recorded at the same time on different channels (loggerA.blf: 1; loggerB.blf: 2), so their frames were sorted by time.
channel map    loggerB.blf: all frames -> channel 2
```

- 文件之间按默认的`merge_by_time`排。不要用`move_to_follow`，它会把`loggerB.blf`整个接到`loggerA.blf`后面。
- `--channel-map loggerB.blf=2`：这个文件的报文全部改记为通道2；没写的文件通道号不变。
- 文件里有几个通道时逐个写：`--channel-map B.blf:1=3 --channel-map B.blf:2=4`把通道1改成3、通道2改成4，没写的通道不变。对有几个通道的文件写整份改号会报错，不会把几路并成一路。
- 文件写文件名；输入里有同名文件（在不同文件夹）时写路径；可以带`*`、`?`通配符，例如`--channel-map "B_*.blf=2"`把B的各个分卷都改成通道2。
- 新通道号为1至255。
- 改号只改通道：BLF照抄成BLF时只改每个报文对象里的通道，ASC照抄成ASC时只改每行的通道数字（位数变多时在前面加宽一格），报文ID、数据和时间不变；换格式写出或写报文CSV时直接用新号。
- 按通道筛选（`--channel`）看改号以后的通道。
- 不写`--merge`（每个源文件写一个文件）时同样改号。

不改号时，两份的报文都在通道1，转换照常完成，但写一条警告：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --name same_channel --output 结果目录
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <结果目录>
  same_channel.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.200
record         <结果目录>\conversion_record_20261228_091121_413810.txt
html report    <结果目录>\conversion_report_20261228_091121_413810.html
file order     merge_by_time (frames sorted by recorded time)
note           Warning: loggerA.blf and loggerB.blf overlap by 3.8 s and both have frames on channel 1. If they come from different buses, give one of them another channel (for example --channel-map loggerB.blf=2, or channel_map: 2 on its file item in a conversion file). If they are parts of one recording, check the file order.
```

### 交叠的文件写什么说明

两份相邻的文件交叠超过1秒时，转换结束时程序看两份各有哪些通道（改号以后的）：

|两份的通道|写什么|
|---|---|
|完全不同|一条说明：两份是同时录制的不同通道，已按时间排|
|有相同的通道|一条警告：两份都有这个通道的报文，合并后分不开；给出改号写法，新号取两份用到的最大通道号加1|
|选了`move_to_follow`、挪了超过1秒且通道完全不同|“挪了超过1秒”的警告之外，再提示它们可能是同时录制的不同通道，应改用`merge_by_time`|

写了改号、但文件里没有那个通道时（例如`B.blf`没有通道3却写了`B.blf:3=5`），照常转换，结束时写一条警告。

### 两台记录仪的时钟不一样（--time-shift）

合并按各文件记下的日期时间排；两台记录仪的时钟差多少，文件里没有记，程序算不出来。从采集记录知道差值时，用`--time-shift`把其中一个文件整体挪动。例如已知记录仪B的时钟比A快0.2秒：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/logger*.blf --merge --channel-map loggerB.blf=2 --time-shift loggerB.blf=-0.2s --name aligned --output 结果目录
```

<!-- convert-output -->
```text
converted      2 source files -> 1 BLF file
output folder  <结果目录>
  aligned.blf  10 frames  2026-07-03 15:59:06.000 ~ 15:59:10.000
record         <结果目录>\conversion_record_20261228_091123_137873.txt
html report    <结果目录>\conversion_report_20261228_091123_137873.html
file order     merge_by_time (frames sorted by recorded time)
note           loggerA.blf and loggerB.blf were recorded at the same time on different channels (loggerA.blf: 1; loggerB.blf: 2), so their frames were sorted by time.
channel map    loggerB.blf: all frames -> channel 2
time shift     loggerB.blf: -0.200000 s
```

`loggerB.blf=-0.2s`把这个文件的报文时间整体提前0.2秒，写`+0.2s`往后挪；单位可写`s`、`ms`、`us`、`ns`。挪了多少写在终端摘要和转换记录的`time shift`一行。文件的写法与`--channel-map`相同，可以写多个，每个文件只能写一次。

<a id="convert-output"></a>
## 结果目录、终端摘要与转换记录（--output、--json）

- 转换后的文件直接写在`--output`目录里，不另建子文件夹。目录可以重复使用。
- 程序先写进结果目录里本次专用的暂存文件夹，全部写完后才逐个移进结果目录，移入时也不覆盖已有文件。失败或取消时只删除本次自己的暂存和已移入的文件。
- 结果目录里另写一份文本转换记录`conversion_record_<时间后缀>.txt`，记下这次怎么转换的。

例如只写出通道2的报文：

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/vol*.asc --channel 2 --name "{source}_ch2" --output 结果目录
```

终端打印：

<!-- convert-output -->
```text
converted      3 source files -> 3 ASC files
output folder  <结果目录>
  vol1_ch2.asc  2 frames  2026-07-03 15:59:07.000 ~ 15:59:11.000
  vol2_ch2.asc  2 frames  2026-07-03 15:59:17.000 ~ 15:59:21.000
  vol3_ch2.asc  2 frames  2026-07-03 15:59:27.000 ~ 15:59:31.000
record         <结果目录>\conversion_record_20261228_091124_552958.txt
html report    <结果目录>\conversion_report_20261228_091124_552958.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 2
```

转换记录的内容：

<!-- convert-record -->
```text
Chronaxis conversion record
created        2026-12-17 15:45:56 +08:00

input          data/can/convert/vol*.asc
source files   3
  1  <examples>\data\can\convert\vol1.asc
  2  <examples>\data\can\convert\vol2.asc
  3  <examples>\data\can\convert\vol3.asc

output folder  <结果目录>
output format  ASC, one file per source file
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 2

output files   3
  vol1_ch2.asc
    sources    vol1.asc
    frames     2
    from       2026-07-03 15:59:07.000
    to         2026-07-03 15:59:11.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
  vol2_ch2.asc
    sources    vol2.asc
    frames     2
    from       2026-07-03 15:59:17.000
    to         2026-07-03 15:59:21.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
  vol3_ch2.asc
    sources    vol3.asc
    frames     2
    from       2026-07-03 15:59:27.000
    to         2026-07-03 15:59:31.000
    date line  2026-07-03 15:59:06.000
    times      recorded date and time
```

各行的含义：

|行|含义|
|---|---|
|`created`|转换的时间，带时区|
|`device`|设备标签；用Python函数或配置的`metadata.device_label`给了才有|
|`input`、`source files`|命令里写的输入，以及展开后按先后读的各源文件|
|`output format`|输出格式；`one file per source file`为每个源文件写一个文件，`merged into one file`为合成一个文件（`--merge`）|
|`file order`|文件在时间上怎么接：`merge_by_time`、`strict_validation`或`move_to_follow`，括号里是一句解释；见[多个文件的时间接续](#convert-file-merge)|
|`note`|说明与警告，原样照抄：ASC分卷按各自日期排列、没写`--file-merge`而按先后读的原因、`move_to_follow`每个文件挪了多少、交叠文件的通道说明（见[交叠的文件写什么说明](#convert-channels)）等；没有可说明的事项时没有这一行|
|`filter`|筛选条件：`IDs`为`--id`，`excluded IDs`为`--exclude-id`，`channels`为`--channel`；没筛选时没有这一行|
|`channel map`|各文件的通道改号，每个文件一行，例如`loggerB.blf: all frames -> channel 2`（整份改号）或`B.blf: channel 1 -> 3, channel 2 -> 4`；没写`--channel-map`时没有这一行|
|`time shift`|各文件的时间挪动，每个文件一行，例如`loggerB.blf: -0.200000 s`；没写`--time-shift`时没有这一行|
|`ranges`|截取的各段，每段一行：段名与原样写的起点`~`终点；没截取时没有这一节|
|`output files`下每个文件|`range`所属段；`sources`对应的源文件；`frames`帧数；`from`、`to`是文件里第一帧、最后一帧写的时间；`date line`是ASC文件的日期行；`times`是写出时间的依据|

`from`、`to`、`date line`写成日期时间（只到毫秒时写3位小数，否则写到微秒）；没有日期的输出写成秒数加`s`。`times`有三种：`recorded date and time`写回原记录的日期时间，`capture date + elapsed time`用`capture_date`给的日期加经过时间，`elapsed time only (no date)`只有经过时间。

终端默认打印上面的文字。给程序读时加`--json`，改为打印一行JSON：`status`、`output`、`files`（写出的报文文件）、`record`（转换记录路径）、`file_merge`、`file_merge_notes`，以及`details`——转换记录的全部内容，时间为纳秒整数（例如`first_ns`、`last_ns`、`date_line_ns`）。写了改号或时间挪动时，`details`另有`channel_map`（每项`file`与`map`，`map`为整数或`{"原通道": 新通道}`）与`time_shift`（每项`file`与`shift_ns`）。`--format`已用来选输出格式，所以这里用`--json`。

<a id="convert-config"></a>
## 用配置文件转换

参数里只有一个`.yaml`、`.yml`或`.json`文件时，按转换配置文件读。它是分析配置写法的一个子集，适合命令行写不了的情况：原始报文CSV（要写列映射）、逐文件的`start`或`offset`；也能写逐文件的通道改号与时间挪动。随册的`data/can/convert/convert.yaml`：

```yaml
sources:                         # 要转换的一组报文文件；只写一个来源
  - paths: vol*.asc              # 输入文件、目录或通配符；相对路径从本配置文件所在目录计算
outputs:                         # 写出设置
  can_frames:                    # 报文文件的写法
    name: "{source}_ch1"         # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    format: asc                  # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    filter:                      # 按报文ID或通道只写出一部分报文；省略时写出全部报文
      channels: [1]              # 只写出这些通道的报文；通道从1起
ranges:                          # 截取的时间段；省略时转换全部报文
  - start: vol2.asc@2            # 起点（包含）；写法与--range相同，省略表示从开头
    end: vol3.asc@4              # 终点（不含）；跨文件时两端都写文件名，省略表示到末尾
```

<!-- convert-run -->
```powershell
chronaxis can convert data/can/convert/convert.yaml --output 结果目录
```

<!-- convert-output -->
```text
converted      3 source files -> 2 ASC files
output folder  <结果目录>
  vol2_ch1.asc  5 frames  2026-07-03 15:59:18.000 ~ 15:59:24.000
  vol3_ch1.asc  2 frames  2026-07-03 15:59:26.000 ~ 15:59:28.000
record         <结果目录>\conversion_record_20261228_091126_099840.txt
html report    <结果目录>\conversion_report_20261228_091126_099840.html
file order     merge_by_time (frames sorted by recorded time)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
filter         channels 1
```

|字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|sources|列表|是|无|恰好一个来源，写法与分析配置的[来源](inputs.md)相同，可写`source_type`、逐文件`start`与`offset`、`time`、`file_merge`、原始报文CSV的`reader`列映射。`dbc_by_channel`只在写了`edits`时写（见[按信号改写报文](frame-edit.md)），其余情况写了报错。`paths`的文件项另可写`channel_map`、`time_shift`（只有转换配置接受）。|
|sources[].paths[].channel_map|整数或对象|否|不改号|这个文件项（写目录或通配符时为其中每个文件）的通道改号：整数为全部改记为这个通道（文件里只能有一个通道），对象为逐个通道改，键为原通道的文字、值为新通道，例如`{"1": 3, "2": 4}`。新通道为1至255，含义与`--channel-map`相同。|
|sources[].paths[].time_shift|字符串|否|不挪动|这个文件项的时间挪动，带单位，例如`-0.35s`、`+200ms`；含义与`--time-shift`相同。只读BLF、没写逐文件`offset`或`start`时，程序会补上全为0秒的`offsets`，改按逐文件声明读，时间不变。|
|outputs.can_frames.name|字符串|是|无|输出文件名，规则见[输出文件名](#convert-name)。|
|outputs.can_frames.format|字符串|否|输入全是ASC时`asc`、全是BLF时`blf`、全是MF4时`mf4`|`asc`、`blf`、`mf4`或`csv`，见[输出格式](#convert-format)。|
|outputs.can_frames.split|布尔值|否|`true`|`true`每个源文件写一个文件；`false`合成一个文件（等于命令行`--merge`）。|
|outputs.can_frames.output_offset、source_time_reference、capture_date、timezone|—|否|同分析配置|写出时间的依据与日期，含义见[CAN报文导出](can-exports.md)。|
|outputs.can_frames.filter|对象|否|写出全部报文|按ID或通道只写出一部分：`ids`、`exclude_ids`、`channels`三个列表，至少写一个，含义与`--id`、`--exclude-id`、`--channel`相同，见[按报文ID和通道筛选](#convert-filter)。ID写整数（`485`）或文字（`"0x1E5"`、`"0x100-0x1FF"`），通道写从1起的整数。|
|outputs.can_frames.edits|列表|否|不改写|按信号改写报文：写成固定的值，或按取值表、取值文件、内置波形随时间变化，也可与原值相加、相乘；全部字段见[按信号改写报文](frame-edit.md#edit-fields)。|
|outputs.can_frames.fix_counter_checksum、protection|布尔值、列表|否|不校正|改写后校正计数器与校验码，见[改写后校正计数器与校验码](frame-edit.md#edit-fix)。|
|outputs.can_frames.pieces|对象|否|不切|把输出切成几份：`duration`（带单位的时长，例如`600s`）与`frames`（正整数）二选一，含义与`--piece-duration`、`--piece-frames`相同；`name`里要写`{piece}`，见[把大文件切小](#convert-pieces)。|
|ranges|列表|否|无|每项`{name, start, end}`，写法与`--range`相同；截多段时每项都要`name`；一端不限时省略那一项。时间戳位数多时用引号写成文字，避免小数被截断。|
|execution.process_count|正整数|否|1|读ASC时最多用几个进程；命令行`--process-count`优先。|
|execution.memory_budget_bytes|正整数|否|1073741824（1 GiB）|这次转换可用的内存额度，单位字节，含义与[分析配置](execution.md)相同。只有报错说内存额度不够时才要写，例如改写用的取值文件点数很多。只能写在配置里，命令行没有对应的参数。|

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

转换配置不写`config_version`、`dataset`；写了`signals`、`calculations`、`rules`、`windows`等分析内容时报错，提示改用`chronaxis run`。用配置文件时，`--name`、`--format`、`--merge`、`--file-merge`、`--range`、`--id`、`--exclude-id`、`--channel`、`--channel-map`、`--time-shift`都写在配置里，命令行不能再写；`--output`、`--process-count`与`--json`照常写。

<a id="convert-edit"></a>
<a id="convert-edit-fix"></a>
## 按信号改写报文（edits）

转换配置里写`outputs.can_frames.edits`，转换时把某个信号在报文里的值改成指定的值：固定的一个数，或按取值表、取值文件、波形随时间变化，例如造一份电压按曲线升降、车速叠加噪声的测试数据；`fix_counter_checksum`与`protection`在改写后校正计数器与校验码。改写只能写在配置文件里，命令行没有对应的参数。写法、例子、哪些帧会被改与校正的规则，见[按信号改写报文](frame-edit.md)一章。

## 在Python中转换

<!-- convert-run -->
```python
from chronaxis import convert_can_files

result = convert_can_files(['data/can/convert/vol*.asc'], '结果目录', name='{source}_0x100', ids=['0x100'])
print([path.name for path in result.files])
print([item['frames'] for item in result.details['outputs']])
```

<!-- convert-output -->
```text
['vol1_0x100.asc', 'vol2_0x100.asc', 'vol3_0x100.asc']
[5, 5, 5]
```

`convert_can_files`的参数与命令行一一对应：

|参数|对应的命令行|写法|
|---|---|---|
|`inputs`|输入…|路径列表，或一个转换配置文件的路径|
|`output`|`--output`|结果目录|
|`name`|`--name`|仅关键字，必填|
|`format`|`--format`|`'asc'`、`'blf'`、`'csv'`、`'mf4'`，`None`表示按输入决定|
|`merge`|`--merge`|`True`或`False`（默认）|
|`file_merge`|`--file-merge`|`'merge_by_time'`、`'strict_validation'`、`'move_to_follow'`，`None`表示没写|
|`ranges`|`--range`|列表，每项是与`--range`相同的文字，或含`name`、`start`、`end`的字典|
|`ids`、`exclude_ids`|`--id`、`--exclude-id`|列表，每项是ID整数或文字（`'0x1E5'`、`'0x100-0x1FF'`）|
|`channels`|`--channel`|通道整数列表|
|`channel_map`|`--channel-map`|字典，键为文件名（或路径、通配符），值为新通道整数或`{原通道: 新通道}`，例如`{'B.blf': 2}`|
|`time_shift`|`--time-shift`|字典，值为带单位的文字，例如`{'B.blf': '-0.35s'}`|
|`piece_duration`、`piece_frames`|`--piece-duration`、`--piece-frames`|带单位的时长文字（`'600s'`）或正整数（`1000000`），二选一|
|`dbc_by_channel`|配置的`sources[0].dbc_by_channel`|字典，例如`{'1': 'vehicle.dbc'}`；只在写了`edits`时给|
|`edits`|配置的`outputs.can_frames.edits`|列表，写法与配置相同，见[按信号改写报文](frame-edit.md)|
|`fix_counter_checksum`、`protection`|配置的同名项|`True`与列表，写法与配置相同，见[改写后校正计数器与校验码](frame-edit.md#edit-fix)|
|`process_count`|`--process-count`|正整数，`None`表示1或配置里的值|

除`inputs`、`output`外都要按关键字写。返回值的`files`是写出的各文件路径，`record`是文本转换记录的路径，`file_merge`与`notes`是实际的文件衔接方式及说明，`details`是转换记录的全部内容（字典，时间为纳秒整数，与`--json`的`details`相同）。参数或配置不对时抛出`PlanValidationError`；某一段一帧都没有、筛选后一帧都没有或来源内容不能转换时抛出`ValueError`；读写失败时抛出`OSError`。任何异常抛出前，本次写出的文件都已删除。

## 常见报错

**输出文件名与结果目录**

|报错里的说法|原因|怎么改|
|---|---|---|
|`write an output file name without extension`|没写`--name`|加`--name`；多个源文件时含`{source}`|
|`the file name must contain {source}`|多个源文件分开写出，名字一样会重名|名字里加`{source}`，或写`--merge`合成一个文件|
|`Placeholder {source} cannot be used here`|写了`--merge`，只写一个文件|去掉`{source}`|
|`already has files with these names`|结果目录里已有同名文件（例如上次已经转换过）|换一个`--name`或结果目录；已有文件不会被覆盖|
|`the file name must contain {piece}`|写了`--piece-duration`或`--piece-frames`，名字里没有`{piece}`|名字里加`{piece}`，例如`--name "part_{piece}"`|
|`write only one of the piece duration and the piece frame count`|两种切法都写了|只留一个|
|`must be a duration longer than 0 with a unit`|`--piece-duration`没写单位或为0|写带单位的正数，例如`600s`|

**输出格式**

|报错里的说法|原因|怎么改|
|---|---|---|
|`The input files have different formats; write --format asc, blf, csv or mf4`|输入有几种格式|写`--format asc`、`blf`、`mf4`或`csv`|

**截取时间段**

|报错里的说法|原因|怎么改|
|---|---|---|
|`has only a time of day`|ASC、BLF、MF4文件里记录的是日期时间|连日期一起写，或写`文件名@秒数`|
|`is seconds stored in the frames; with several input files write "FILE@SECONDS"`|多个输入文件时只写了秒数|写成`vol2.asc@2`|
|`No frames in these ranges`|这段时间文件里没有报文，常见于12小时制与24小时制写错|对照报错里列出的文件记录起止时刻改写|
|`When cutting several ranges, name each one`|多段里有段没写`段名=`|每段写`段名=起点~终点`，`--name`里用`{range}`|
|`start … is not earlier than end …`|起点写在终点之后|对调或改正时间|

**按报文ID和通道筛选**

|报错里的说法|原因|怎么改|
|---|---|---|
|`--id[1] … cannot read "1E5"`|十六进制没写`0x`|写成`0x1E5`|
|`--channel[0] … a channel must be an integer from 1`|写了0或不是整数|通道从1起，写`--channel 1`|
|`No frames match the filter … in the whole input`|文件里没有这个ID或通道，或截取的时间段里没有|对照报错里列出的ID与通道改写；截了时间段时也核对时间|

**通道改号与时间挪动**

|报错里的说法|原因|怎么改|
|---|---|---|
|`no input file matches`|`--channel-map`、`--time-shift`写的文件名对不上输入|照输入文件名写，或用通配符|
|`matches 2 input files ... write the path`|输入里有同名文件|写这个文件的路径|
|`would put channels 1 and 2 of B.blf on one channel`|对有几个通道的文件写了整份改号|逐个通道写，例如`--channel-map B.blf:1=3 --channel-map B.blf:2=4`|
|`the new channel must be a whole number from 1 to 255`|新通道号不在1至255|改成1至255的整数|
|`has more than one channel mapping`、`has more than one time shift`|同一个文件写了两次（含通配符重复对上）|每个文件只写一次；逐通道改号时每个原通道只写一次|
|`time_shift needs source_type asc_or_blf or can_asc`|转换配置里写了`source_type: can_blf`又写`time_shift`|删去`source_type`，程序自动选择|

**按信号改写与校正**

改写与校正的报错见[按信号改写报文](frame-edit.md#edit-errors)一章的“常见报错”。

## 与分析配置中报文导出的关系

分析配置的`outputs.can_frames`也能写出报文文件，写出规则相同（日期行、时间格式、ASC原行保留、BLF文件头、`filter`筛选、按信号改写与校正），文件名同样由`name`给出；分析配置里的改写还能按规则的活动或窗口的片段只在满足条件时改（`when`），见[按信号改写报文](frame-edit.md#edit-when)；不同的是分析配置默认合成一个文件（`split`省略时为`false`），转换命令默认每个源文件写一个文件。只要换格式、截一段、只要部分报文或把分卷放到同一条时间轴上，用转换命令更简单，不用写信号、DBC与分析内容。见[CAN报文导出](can-exports.md)。
