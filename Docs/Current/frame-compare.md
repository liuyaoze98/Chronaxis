# 两份报文文件逐帧比对

`chronaxis can compare`比较两份（或两组）ASC、BLF、MF4报文文件是否一帧不差，并列出哪里不同：少了哪些帧、多了哪些帧、哪些帧的数据不同、哪些帧的时间不同，各在哪个文件的第几帧。它不做分析、不解码信号，所以**不需要DBC**。

常见用途：

- 核对转换或导出前后报文没有变：例如十个分卷合成一个文件之后，两边是否一帧不差。
- 比较两台记录仪记录的同一路总线：哪台丢了帧、两台的时钟差多少。
- 比较两次导出的结果，找出不同的那几帧。

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/convert`里。`vol1.asc`、`vol2.asc`、`vol3.asc`是同一次记录的三个分卷（见[报文文件转换](frame-convert.md)一章的说明）；`joined.asc`是用转换命令把它们合成的一个文件，共22帧；`joined_edited.asc`是`joined.asc`改了四处的副本；`joined_later.asc`是`joined.asc`把全部时间推后0.35秒的副本。这些都是合成数据，只用于说明。例子输出里的`<结果目录>`、`<examples>`代表实际的绝对路径。

<a id="compare-options"></a>
## 命令格式与参数一览

```text
chronaxis can compare A边 B边 [参数]
```

|参数|必填|省略时|作用|详见|
|---|---|---|---|---|
|A边、B边|是|—|各写一个文件、一个目录或一个通配符；也可以只写一个比对配置文件|[两边的输入](#compare-input)|
|`--output 目录`|否|只在屏幕上给结论与前20处差异，不写文件|写比对报告的结果目录，不存在时新建|[结论、报告与退出码](#compare-output)|
|`--differences-csv`|否|不写|另写一份全部差异的表（要有`--output`）|同上|
|`--time-tolerance 时长`|否|`1us`|两帧时间相差不超过它就算同一时刻|[怎样算同一帧](#compare-rules)|
|`--time-window 时长`|否|`1s`|内容相同、时间差超过容差但不超过它时，记为“时间不同”|同上|
|`--ignore time\|channel\|direction`|否|都比|不比时间、通道号或收发方向，可写多个|[不比时间、通道或方向](#compare-ignore)|
|`--time-shift 文件=时长`|否|不挪动|先把某个文件的报文时间整体挪动再比|[两台记录仪的时钟不一样](#compare-clocks)|
|`--channel-map 文件=通道`|否|不改通道|先把某个文件的报文改记为别的通道再比|同上|
|`--id`、`--exclude-id`、`--channel`|否|全部报文|只比一部分报文，写法与转换命令相同|[只比一部分](#compare-part)|
|`--range 起点~终点`|否|全部时间|只比这段时间，写法与转换命令相同（一段，不起名）|同上|
|`--file-merge 取值`|否|`merge_by_time`|一边有多个文件时在时间上怎么接，与转换命令相同|[两边的输入](#compare-input)|
|`--process-count N`|否|1|读ASC时最多用几个进程|—|
|`--json`|否|打印文字|结束时打印一行JSON，给程序读|[结论、报告与退出码](#compare-output)|

最常用的写法只有两边的输入：

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/vol*.asc data/can/convert/joined.asc
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  3 files, 22 frames
  vol1.asc  7 frames  2026-07-03 15:59:06.000 ~ 15:59:14.000
  vol2.asc  8 frames  2026-07-03 15:59:16.000 ~ 15:59:24.000
  vol3.asc  7 frames  2026-07-03 15:59:26.000 ~ 15:59:34.000
  note             ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
B                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               22 frame pairs
```

第一行`result`是结论：`identical`表示两边一帧不差。下面依次是比较了哪些内容、时间怎样算相同、两边各有哪些文件和多少帧，最后是相同的帧对数。三个分卷与合成文件都是22帧，22对全部相同。`A`下面的`note`一行是三个分卷怎样接成一路的说明，与[转换命令](frame-convert.md#convert-file-merge)相同。

<a id="compare-input"></a>
## 两边的输入

A边、B边各写一个文件、一个目录或一个通配符，路径写法与[转换命令的输入](frame-convert.md#convert-input)相同。一边有几个文件时（例如几个分卷），这几个文件先按`--file-merge`接成一路（默认`merge_by_time`，所有报文按记录时间排），再与另一边比。所以“几个分卷对一个合成文件”“十个BLF对十个ASC”都可以直接比；两边的格式也可以不同（例如ASC对BLF、BLF对MF4）。

- 一边要列几个不在同一目录、也不能用一个通配符写出的文件时，用[比对配置文件](#compare-config)。
- 原始报文CSV要写列的对应，同样用比对配置文件。
- 比较的是**文件里记录的时间**：有日期的ASC、BLF、MF4按日期时间比，两边写法不同（ASC对BLF）也一样。一边有日期、另一边没有（ASC没有日期行）时，时间没法比，会报设置错误；这时用`--ignore time`只比内容，或在比对配置文件里给没有日期的文件写`start`（见[用配置文件比对](#compare-config)）。

<a id="compare-rules"></a>
## 怎样算同一帧

一帧的内容是：通道号、报文ID（标准帧与扩展帧算不同）、帧型（数据帧、远程帧、错误帧、CAN FD帧）、DLC、数据字节、收发方向（Rx、Tx）；CAN FD帧另比BRS、ESI两个标志。错误帧只比通道、时间与方向。

两边各自按时间排好以后，依次分三步配对，一帧只配一次：

1. **相同**：内容完全相同，时间相差不超过容差（`--time-tolerance`，默认1微秒）。
2. **内容不同**：剩下的帧里，A、B各有一帧通道、ID、帧型相同，时间相差不超过容差，但数据、DLC或方向不同。
3. **时间不同**：再剩下的帧里，内容完全相同，时间相差超过容差、不超过时间窗（`--time-window`，默认1秒），并且两帧之间没有别的同样内容的帧。

其余的帧记为**只有A有**或**只有B有**。每一步都按时间先后配：两边从最早的帧开始，时间差在范围内就配上。

第3步里“两帧之间没有别的同样内容的帧”是为周期报文定的：一个每10毫秒一帧、数据一直不变的报文，B缺了一帧时，缺的那一帧记为“只有A有”，而不会把它后面的帧挨个错开、全部记成“时间不同”。

容差的默认值1微秒，是因为ASC只记到微秒：BLF转成ASC后，同一帧的时间相差不到1微秒，仍算相同。正好等于容差也算同一时刻。

下面的例子用改过四处的副本`joined_edited.asc`：删掉了15:59:19的`0x200`、把15:59:21那帧`0x1E5`的最后一个字节由`21`改成`2F`、把15:59:28那帧`0x100`挪到15:59:28.050、在15:59:33加了一帧`0x300`。

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc
```

<!-- convert-output -->
```text
result             different: 1 only in A, 1 only in B, 1 different content, 1 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_edited.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               19 frame pairs
only in A          1
only in B          1
different content  1
different time     1
  #  Difference         Time                     A (file #frame)  B (file #frame)        Ch  ID     Details
  1  only in A          2026-07-03 15:59:19.000  joined.asc #11   -                      1   0x200  AA 55
  2  different content  2026-07-03 15:59:21.000  joined.asc #13   joined_edited.asc #12  2   0x1E5  10 20 30 21 -> 10 20 30 2F (byte 4)
  3  different time     2026-07-03 15:59:28.000  joined.asc #18   joined_edited.asc #17  1   0x100  B is 50.000 ms later
  4  only in B          2026-07-03 15:59:33.000  -                joined_edited.asc #21  1   0x300  01
```

结论一行列出四类差异各几处；下面每处差异一行：

|列|含义|
|---|---|
|`#`|第几处差异，按时间先后|
|`Difference`|类别：`only in A`、`only in B`、`different content`、`different time`|
|`Time`|这处差异的时间（A边有这一帧时取A边的时间）；有日期时写日期时间|
|`A (file #frame)`、`B (file #frame)`|这一帧在那一边的文件名与文件里第几帧（从1数）；没有这一帧时为`-`|
|`Ch`、`ID`|通道与报文ID；扩展帧在ID后写`ext`，远程帧、CAN FD帧、错误帧另写帧型|
|`Details`|只有一边有时写这一帧的数据；内容不同时写两边的数据与不同的字节（从1数），或DLC、方向的不同；时间不同时写B比A早或晚多少|

退出码为3，表示两边有差异（见[结论、报告与退出码](#compare-output)）。

<a id="compare-output"></a>
## 结论、报告与退出码

不写`--output`时，只在屏幕上给结论、两边的文件、各类计数与前20处差异，不写任何文件。写了`--output`时，另在结果目录写一份比对报告`comparison_<时间后缀>.txt`（纯文本），内容依次是：生成时间与输入、结论、比较口径、两边的文件、各类计数、按报文的统计（只列有差异的报文），以及前1000处差异。再加`--differences-csv`时，另写`differences_<时间后缀>.csv`，每处差异一行、不设上限。结果目录里已有的文件不会被覆盖。

同一个目录里默认还有一份`comparison_<时间后缀>.html`：同样的内容排成一页用浏览器看的[HTML报告](html-report.md)，另有一张差异出现在什么时刻的图，差异明细列前200处；加`--no-report`不写。

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc --output 结果目录 --differences-csv
```

比对报告的内容：

<!-- convert-report -->
```text
Chronaxis frame comparison
created            2026-12-18 15:09:46 +08:00
input              data/can/convert/joined.asc
                   data/can/convert/joined_edited.asc

result             different: 1 only in A, 1 only in B, 1 different content, 1 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s

A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_edited.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000

same               19 frame pairs
only in A          1
only in B          1
different content  1
different time     1

By message (only messages with differences)
  Channel  ID     Type  A frames  B frames  Only A  Only B  Content  Time
  1        0x100  data        15        15       0       0        0     1
  1        0x200  data         1         0       1       0        0     0
  1        0x300  data         0         1       0       1        0     0
  2        0x1E5  data         6         6       0       0        1     0

Differences (4)
  #  Difference         Time                     A (file #frame)  B (file #frame)        Ch  ID     Details
  1  only in A          2026-07-03 15:59:19.000  joined.asc #11   -                      1   0x200  AA 55
  2  different content  2026-07-03 15:59:21.000  joined.asc #13   joined_edited.asc #12  2   0x1E5  10 20 30 21 -> 10 20 30 2F (byte 4)
  3  different time     2026-07-03 15:59:28.000  joined.asc #18   joined_edited.asc #17  1   0x100  B is 50.000 ms later
  4  only in B          2026-07-03 15:59:33.000  -                joined_edited.asc #21  1   0x300  01
```

报告里“By message”一节按报文汇总：每个报文两边各有多少帧、四类差异各几处，用来判断差异集中在哪些报文上。

全部差异表的列依次为：序号、类别、A边时间、B边时间、A边文件、A边第几帧、B边文件、B边第几帧、通道、ID、帧型、两边的DLC、两边的数据、两边的方向，以及B减A的时间差（秒，两边都有这一帧时才有）。表用UTF-8（带BOM）写，Excel可以直接打开。

**退出码**：两边相同为0；有差异为3；读写文件失败为1；参数或配置写错为2。批处理脚本可以按退出码区分“不同”与“失败”。写`--json`时结束只打印一行JSON：`identical`（是否相同）、`counts`（相同的帧对数与四类差异的处数）、`report`与`differences`（写出的文件，没有时为`null`）、`details`（全部内容，时间为纳秒整数）。

<a id="compare-ignore"></a>
## 不比时间、通道或方向

- `--ignore channel`：不比通道号。两台记录仪把同一路总线记成了不同的通道号时用。
- `--ignore direction`：不比收发方向。同一帧在发送它的设备上记为Tx、在别的设备上记为Rx时用。
- `--ignore time`：不比时间，只比内容。每个报文（通道＋ID＋帧型）把两边的帧按先后排成两列，像比较两段文字那样对齐：对得上的算相同；对不上的地方两边各有几帧时，前几帧一一记为内容不同，多出的记为只有一边有。报告里照样写出各帧的时间，只是不比。适合两边的时间被有意改过（例如用`move_to_follow`接过的文件）时，核对报文一帧不少、一帧不错。

只比内容时有两点要知道：一个报文的数据一直不变时，少了或多了一帧分不出是哪一帧，记在这个报文对齐到的最后；同一个报文里两帧换了先后时，记为两处内容不同。

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc --ignore time
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               not compared: frames of each message are lined up in order
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.350 ~ 15:59:34.350
same               22 frame pairs
```

`joined_later.asc`的时间全部推后了0.35秒，内容没变，所以只比内容时一帧不差。

<a id="compare-clocks"></a>
## 两台记录仪的时钟不一样

两台记录仪同时记录同一路总线时，它们的时钟往往差一点。按时间比时，内容相同、时间差在时间窗以内的帧都会记为“时间不同”；这种差异大多一样大时，结论下面会多一行`hint`，给出B比A早或晚多少，以及该写的`--time-shift`：

<!-- convert-run exit 3 -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc
```

<!-- convert-output -->
```text
result             different: 22 different time
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
hint               most differences are time differences of about 350.000 ms: B is later than A; if the two loggers' clocks differ, compare again with --time-shift FILE=-0.35s for the files of B
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.350 ~ 15:59:34.350
same               0 frame pairs
different time     22
  #   Difference      Time                     A (file #frame)  B (file #frame)       Ch  ID     Details
  1   different time  2026-07-03 15:59:06.000  joined.asc #1    joined_later.asc #1   1   0x100  B is 350.000 ms later
  2   different time  2026-07-03 15:59:07.000  joined.asc #2    joined_later.asc #2   2   0x1E5  B is 350.000 ms later
  3   different time  2026-07-03 15:59:08.000  joined.asc #3    joined_later.asc #3   1   0x100  B is 350.000 ms later
  4   different time  2026-07-03 15:59:10.000  joined.asc #4    joined_later.asc #4   1   0x100  B is 350.000 ms later
  5   different time  2026-07-03 15:59:11.000  joined.asc #5    joined_later.asc #5   2   0x1E5  B is 350.000 ms later
  6   different time  2026-07-03 15:59:12.000  joined.asc #6    joined_later.asc #6   1   0x100  B is 350.000 ms later
  7   different time  2026-07-03 15:59:14.000  joined.asc #7    joined_later.asc #7   1   0x100  B is 350.000 ms later
  8   different time  2026-07-03 15:59:16.000  joined.asc #8    joined_later.asc #8   1   0x100  B is 350.000 ms later
  9   different time  2026-07-03 15:59:17.000  joined.asc #9    joined_later.asc #9   2   0x1E5  B is 350.000 ms later
  10  different time  2026-07-03 15:59:18.000  joined.asc #10   joined_later.asc #10  1   0x100  B is 350.000 ms later
  11  different time  2026-07-03 15:59:19.000  joined.asc #11   joined_later.asc #11  1   0x200  B is 350.000 ms later
  12  different time  2026-07-03 15:59:20.000  joined.asc #12   joined_later.asc #12  1   0x100  B is 350.000 ms later
  13  different time  2026-07-03 15:59:21.000  joined.asc #13   joined_later.asc #13  2   0x1E5  B is 350.000 ms later
  14  different time  2026-07-03 15:59:22.000  joined.asc #14   joined_later.asc #14  1   0x100  B is 350.000 ms later
  15  different time  2026-07-03 15:59:24.000  joined.asc #15   joined_later.asc #15  1   0x100  B is 350.000 ms later
  16  different time  2026-07-03 15:59:26.000  joined.asc #16   joined_later.asc #16  1   0x100  B is 350.000 ms later
  17  different time  2026-07-03 15:59:27.000  joined.asc #17   joined_later.asc #17  2   0x1E5  B is 350.000 ms later
  18  different time  2026-07-03 15:59:28.000  joined.asc #18   joined_later.asc #18  1   0x100  B is 350.000 ms later
  19  different time  2026-07-03 15:59:30.000  joined.asc #19   joined_later.asc #19  1   0x100  B is 350.000 ms later
  20  different time  2026-07-03 15:59:31.000  joined.asc #20   joined_later.asc #20  2   0x1E5  B is 350.000 ms later
  ... 2 more; write --output to get the report
```

`joined_later.asc`的每一帧都比`joined.asc`晚0.35秒，22帧全部记为时间不同，`hint`一行给出“B比A晚约350毫秒”，并建议用`--time-shift`把B边的文件挪回去（`FILE`换成B边的文件名）。照提示再比：

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_later.asc --time-shift joined_later.asc=-0.35s
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
A                  1 file, 22 frames
  joined.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
B                  1 file, 22 frames
  joined_later.asc  22 frames  2026-07-03 15:59:06.000 ~ 15:59:34.000
same               22 frame pairs
```

挪过以后两边一帧不差；B边各文件的时间显示的是挪过以后的时间。

- `--time-shift 文件=时长`与`--channel-map 文件=通道`的写法与[转换命令](frame-convert.md#convert-channels)相同；文件可以在A边也可以在B边，两边有同名文件时写路径区分。
- 时钟差超过时间窗（默认1秒）时一帧也配不上，`hint`改为给出两边第一帧的时间差作参考。
- 两台设备的时钟会慢慢走偏（漂移）时，挪一个固定的量只能让一段时间对上；可以加大`--time-tolerance`，或用`--range`分段比。程序不自动对齐时钟。

<a id="compare-part"></a>
## 只比一部分

`--id`、`--exclude-id`、`--channel`只比这些报文ID或通道，写法与[转换命令的筛选](frame-convert.md#convert-filter)相同；`--range 起点~终点`只比这段时间，包含起点、不含终点，两边都按文件里记录的精确时刻判断，一边是ASC、一边是BLF时也用同一个时刻比；写法与[截取时间段](frame-convert.md#convert-range)相同，只能写一段、不起名，“文件名@秒数”可以写任一边的文件。

<!-- convert-run -->
```powershell
chronaxis can compare data/can/convert/joined.asc data/can/convert/joined_edited.asc --range "2026-07-03 15:59:06~2026-07-03 15:59:12"
```

<!-- convert-output -->
```text
result             identical
compared           channel, ID, frame type, DLC, data, direction
time               same time when A and B differ by up to 1 us; different time up to 1 s
range              2026-07-03 15:59:06 ~ 2026-07-03 15:59:12
A                  1 file, 5 frames
  joined.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
B                  1 file, 5 frames
  joined_edited.asc  5 frames  2026-07-03 15:59:06.000 ~ 15:59:11.000
same               5 frame pairs
```

改动都在15:59:19以后，所以前6秒一帧不差。

<a id="compare-config"></a>
## 用配置文件比对

比对配置文件（`.yaml`、`.yml`或`.json`）适合两边各有好几个文件、要给文件写`start`或`time_shift`、或要比原始报文CSV的情况。命令行只写这一个文件（可另加`--output`、`--process-count`）：

```yaml
sources:                                   # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - name: original                         # 给本来源取计划内唯一名称；下方signals.source引用这个名称
    paths: [vol1.asc, vol2.asc, vol3.asc]  # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
  - name: joined                           # 给本来源取计划内唯一名称；下方signals.source引用这个名称
    paths: joined_edited.asc               # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
compare:                                   # 比对配置专用：比较口径与只比的部分；各项都可省略
  time_tolerance: 1us                      # 两帧时间相差不超过它就算同一时刻；带单位，省略为1us
  time_window: 1s                          # 内容相同、时间差超过容差但不超过它时记为时间不同；省略为1s
  ignore: [direction]                      # 不比的项：time只比内容，channel不比通道号，direction不比收发方向；省略时都比
  filter:                                  # 只比一部分报文；写法与转换配置的filter相同，省略时比全部报文
    channels: [1]                          # 只比这些通道的报文；通道从1起
  differences_csv: true                    # 另写全部差异表；要在命令行写--output
ranges:                                    # 转换或比对配置专用：截取（比对时为只比）的时间段，每项一段；省略时为全部报文
  - start: "2026-07-03 15:59:06"           # 起点（包含）；写法跟文件记录时间一致，省略表示从开头
    end: "2026-07-03 15:59:30"             # 终点（不含）；不写文件名时沿用起点的文件，省略表示到末尾
```

`sources`里每个来源的写法与[转换配置文件](frame-convert.md#convert-config)相同：`paths`的文件项可写`offset`、`start`（给没有日期的ASC写记录开始的时刻）、`channel_map`、`time_shift`，也可写`file_merge`。用配置文件时，口径都写在配置里，命令行不能再写`--ignore`等参数。

## 在Python中比对

```python
from chronaxis.can_compare import compare_can_files

result = compare_can_files('data/can/convert/joined.asc', 'data/can/convert/joined_edited.asc', 'out')
print(result.identical, result.counts)
```

`compare_can_files(a, b, output=None, ...)`的参数与命令行一一对应：`time_tolerance`、`time_window`、`ignore`（列表）、`ids`、`exclude_ids`、`channels`、`range`、`file_merge`、`channel_map`、`time_shift`、`differences_csv`、`process_count`。只给一个比对配置文件时，`b`省略。返回值的`identical`为是否相同，`counts`为各类计数，`report`、`differences`为写出的文件（没写时为`None`），`details`为全部内容。

## 常见报错

- `A has dates and B does not, so their times cannot be compared`：一边的文件有日期，另一边没有。用`--ignore time`，或在比对配置文件里给没有日期的文件写`start`。
- `the time window cannot be shorter than the time tolerance`：`--time-window`比`--time-tolerance`小了。
- `--differences-csv needs --output`：全部差异表要写进结果目录。
- `With a comparison config file, ... must be written in the config file`：用配置文件时，口径与筛选写在配置文件里。
- 命令行一边只能写一个文件、目录或通配符；写了三个以上的位置参数时，命令行会报参数过多。

## 能力与限制

- 读文件复用转换命令的读取：只读不写，不改输入文件；内存只与一个时间窗内的帧数有关，与文件大小无关。十个真实BLF（9,355,304帧）对它们合成的一个ASC，按时间比约28秒、只比内容约22秒（开发电脑上实测一次，仅供参考）。
- 不自动对齐两台设备的时钟，也不校正时钟漂移；只给提示。
- 报告给出“文件里第几帧”，不给ASC的行号。
- 不比较解码后的信号值，也不比较已解码的信号CSV。
