# 报文解码导出CSV

`chronaxis can decode`按DBC把ASC、BLF、MF4或原始报文CSV里的报文解出来，把各信号的取值写进一个CSV文件，用Excel或别的工具直接打开。它只解码、不分析：不用定义信号、规则或计算，也不改报文文件。要用测量软件看曲线时，把配置里的`decoded_csv`换成`decoded_mf4`，写成一个MF4文件，见[把报文解出来的值写成MF4](mdf-files.md#mdf-decode)；本章讲写成CSV。

常见用途：

- 看一段记录里某些信号实际是什么值，例如核对DBC里的系数、偏移、取值表写得对不对，或者把数交给不用本软件的同事。
- 改写报文以后，把改前、改后的两份文件都解出来对照，见[按信号改写报文](frame-edit.md)。
- 把某个信号导出成表，在Excel里改好数，再写回报文文件，见[把表改好写回报文](#decode-back)。
- 同一报文里没有写进DBC的量（例如诊断应答里的某两个字节），按字节和位直接取值，见[按字节和位取值](#decode-bits)。

要按条件找时间段、积分、统计，或要等间隔的表，用分析配置，信号的取值由[信号CSV导出](signal-exports.md)写出。两者的分工：

| |`chronaxis can decode`|分析配置的`outputs.signal_csv`|
|---|---|---|
|写什么配置|转换配置的写法：来源、DBC，再写要导出哪些报文或信号|分析配置：先在`signals`里给每个信号起名、写有效期，再列出要导出的信号名|
|导出哪些信号|报文的全部信号，或挑几个信号，不用逐个定义|`signals`里定义过的信号|
|表的样子|每个信号一对“秒数、数值”列，第几行就是这个信号的第几次取值，各信号互不对齐|见[信号CSV导出](signal-exports.md)|
|等间隔|不做|`resampling`按网格插值|
|取值|每帧取到的值原样写出；物理值按十进制精确写，例如`401.2`|分析里的浮点值|

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/signals`里。`vehicle.dbc`有四个报文：BMS_Status（`0x1E5`，电压、电流、模式、温度、计数器、校验码）、VCU1（`0x2AE`，车速、扭矩、计数器、校验码）、MuxMsg（`0x3E8`，多路复用）、FloatMsg（`0x3E9`，单精度浮点）。`vehicle.asc`记录了4秒、22帧，日期行是2026-07-03 15:59:06：BMS_Status每秒一帧，电压从401.2 V起每帧加0.1，3.5秒还有一帧只有4个字节的短帧；VCU1每0.5秒一帧，车速从35.25 km/h起每帧加0.05；另有DBC里没有的`0x700`、`0x7E8`，以及通道2上的一帧`0x1E5`。这些都是合成数据，只用于说明。例子输出里的`<结果目录>`、`<examples>`代表实际的绝对路径。

<a id="decode-minimal"></a>
## 最小配置：导出全部报文

随册的`data/can/signals/decode.yaml`只写了输入文件、DBC和输出文件名：

```yaml
sources:                         # 要解码的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件、目录或通配符；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；键是通道编号的字符串
      '1': vehicle.dbc           # 通道1的报文按这份DBC解码
outputs:                         # 写出设置
  decoded_csv:                   # 把报文解出来写成CSV；由chronaxis can decode运行
    name: vehicle                # 输出文件名，不含扩展名；说明表是vehicle_signals.csv
```

没写要导出哪些报文时，导出DBC里有定义、文件里出现过的全部报文的全部信号。运行：

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode.yaml --output 结果目录
```

终端打印：

<!-- convert-output -->
```text
decoded         22 frames read, 18 decoded -> 14 signals in 1 CSV file
output folder   <结果目录>
  vehicle.csv  7 rows, 28 columns, 1,472 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.500
signal list     <结果目录>\vehicle_signals.csv
record          <结果目录>\decode_record_20261228_091218_955811.txt
html report     <结果目录>\decode_report_20261228_091218_955811.html
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)
temporary       1,008 bytes used while decoding, deleted
```

结果目录里有四个文件：数值表`vehicle.csv`、说明表`vehicle_signals.csv`、记录`decode_record_<时间后缀>.txt`，以及`decode_report_<时间后缀>.html`——与记录内容相同、排成一页用浏览器看的[HTML报告](html-report.md)，加`--no-report`不写。数值表的内容：

<!-- convert-file: vehicle.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc)",seconds,"PackCurrent(1,BMS_Status,vehicle.dbc)",seconds,"Mode(1,BMS_Status,vehicle.dbc)",seconds,"Temp(1,BMS_Status,vehicle.dbc)",seconds,"BMS_Counter(1,BMS_Status,vehicle.dbc)",seconds,"BMS_Checksum(1,BMS_Status,vehicle.dbc)",seconds,"VehSpd(1,VCU1,vehicle.dbc)",seconds,"Torque(1,VCU1,vehicle.dbc)",seconds,"VCU_Counter(1,VCU1,vehicle.dbc)",seconds,"VCU_Checksum(1,VCU1,vehicle.dbc)",seconds,"Page(1,MuxMsg,vehicle.dbc)",seconds,"ValueA(1,MuxMsg,vehicle.dbc)",seconds,"ValueB(1,MuxMsg,vehicle.dbc)",seconds,"F32(1,FloatMsg,vehicle.dbc)"
0.000000,401.2,0.000000,-12.5,0.000000,0,0.000000,25,0.000000,0,0.000000,145,0.250000,35.25,0.250000,-100,0.250000,0,0.250000,86,0.100000,0,0.100000,4660,1.100000,200,0.200000,1.5
1.000000,401.3,1.000000,-12.5,1.000000,1,1.000000,25,1.000000,1,1.000000,142,0.750000,35.3,0.750000,-100,0.750000,1,0.750000,80,1.100000,1,2.100000,4661,,,2.200000,-0.25
2.000000,401.4,2.000000,-12.5,2.000000,2,2.000000,25,2.000000,2,2.000000,139,1.250000,35.35,1.250000,-100,1.250000,2,1.250000,74,2.100000,0,,,,,,
3.000000,401.5,3.000000,-12.5,3.000000,7,3.000000,25,3.000000,3,3.000000,132,1.750000,35.4,1.750000,-100,1.750000,3,1.750000,68,3.100000,2,,,,,,
3.500000,401.2,3.500000,-12.5,,,,,,,,,2.250000,35.45,2.250000,-100,2.250000,4,2.250000,62,,,,,,,,
,,,,,,,,,,,,2.750000,35.5,2.750000,-100,2.750000,5,2.750000,56,,,,,,,,
,,,,,,,,,,,,3.250000,35.55,3.250000,-100,3.250000,6,3.250000,50,,,,,,,,
```

<a id="decode-table"></a>
## 表的样子

- **每个信号固定占两列**：`seconds`是这次取值的时刻，后一列是取值。第几行就是这个信号的第几次取值，所以各信号的行互不对齐：VCU1每0.5秒一帧，车速有7行；BMS_Status每秒一帧，电压只有5行，下面的格子空着。空格子表示这个信号的取值已经写完，不是0。
- **数值列的表头**是`信号名(通道,报文名,DBC文件名)`，例如`PackVoltage(1,BMS_Status,vehicle.dbc)`；同名信号在不同通道或不同报文里也分得开。按原始码导出（[`values: raw`](#decode-values)）时末尾多一个`raw`：`PackVoltage(1,BMS_Status,vehicle.dbc,raw)`。表头里有逗号，所以按CSV的规矩加了双引号，Excel打开时看不到引号。
- **列的先后**按通道、报文ID、DBC里信号的先后。
- **秒数**写6位小数，与转换写ASC时行首的秒数相同：从文件的日期行（这里是15:59:06）算起，几个分卷时从第一卷的日期行算起。记录的时刻比微秒更细时，秒数写到纳秒（9位小数）。要看日期时间，写[`datetime: true`](#decode-choose)。
- **物理值**按DBC里系数、偏移的十进制写法精确计算，写成最短的数字：电压写`401.2`而不是`401.20000000000005`，整数不带小数点（扭矩`-100`）。单精度浮点信号写单精度下最短的数字，例如`1.5`、`-0.25`。
- **多路复用**：MuxMsg的`Page`是多路选择信号，`ValueA`只在`Page`为0的帧里有，`ValueB`只在`Page`为1的帧里有。不属于这个分支的帧不算取值，所以`ValueA`只有0.1、2.1秒两次。3.1秒那帧的`Page`是2，DBC里没有这一页：`Page`照常写出2，`ValueA`、`ValueB`这一帧都没有取值，摘要里计数。
- **短帧**：3.5秒那帧BMS_Status只有4个字节，在这4个字节里的电压、电流照常取值，模式、温度、计数器、校验码这一帧没有取值。
- 文件是UTF-8带BOM，Excel直接打开不会乱码。

<a id="decode-signals-table"></a>
## 说明表`<name>_signals.csv`

每个导出的信号一行，列出它的来历与DBC里的定义：

<!-- convert-file: vehicle_signals.csv -->
```text
column,channel,message,frame_id,signal,dbc,unit,factor,offset,minimum,maximum,value_table,value_count,file
"PackVoltage(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,PackVoltage,vehicle.dbc,V,0.1,0,0,6553.5,,5,vehicle.csv
"PackCurrent(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,PackCurrent,vehicle.dbc,A,0.1,0,-3276.8,3276.7,,5,vehicle.csv
"Mode(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,Mode,vehicle.dbc,,1,0,0,15,0=Idle;1=Charging;2=Discharging;15=Invalid,4,vehicle.csv
"Temp(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,Temp,vehicle.dbc,degC,1,-40,-40,215,,4,vehicle.csv
"BMS_Counter(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,BMS_Counter,vehicle.dbc,,1,0,0,15,,4,vehicle.csv
"BMS_Checksum(1,BMS_Status,vehicle.dbc)",1,BMS_Status,0x1E5,BMS_Checksum,vehicle.dbc,,1,0,0,255,,4,vehicle.csv
"VehSpd(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VehSpd,vehicle.dbc,km/h,0.01,0,0,655.35,,7,vehicle.csv
"Torque(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,Torque,vehicle.dbc,Nm,0.5,0,-1024,1023.5,,7,vehicle.csv
"VCU_Counter(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VCU_Counter,vehicle.dbc,,1,0,0,15,,7,vehicle.csv
"VCU_Checksum(1,VCU1,vehicle.dbc)",1,VCU1,0x2AE,VCU_Checksum,vehicle.dbc,,1,0,0,255,,7,vehicle.csv
"Page(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,Page,vehicle.dbc,,1,0,0,255,,4,vehicle.csv
"ValueA(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,ValueA,vehicle.dbc,,1,0,0,65535,,2,vehicle.csv
"ValueB(1,MuxMsg,vehicle.dbc)",1,MuxMsg,0x3E8,ValueB,vehicle.dbc,,2,0,0,510,,1,vehicle.csv
"F32(1,FloatMsg,vehicle.dbc)",1,FloatMsg,0x3E9,F32,vehicle.dbc,,1,0,,,,2,vehicle.csv
```

|列|含义|
|---|---|
|`column`|数值表里这个信号的表头|
|`channel`、`message`、`frame_id`、`signal`|通道、报文名、报文ID、信号名；位段信号的`message`为空|
|`dbc`|DBC文件名；位段信号写`bits`|
|`unit`、`factor`、`offset`、`minimum`、`maximum`|DBC里的单位、系数、偏移、最小值、最大值；没写的为空|
|`value_table`|取值表，按码从小到大写成`码=文字`，用分号隔开|
|`value_count`|这个信号取值的次数，就是它在数值表里的行数|
|`file`|这个信号写在哪个文件里；[分成几个文件](#decode-split)时各不相同|

一次也没取到值的信号只列在说明表里（`value_count`为0），数值表里没有它的列。

<a id="decode-summary"></a>
## 屏幕摘要与解码记录

屏幕摘要第一行写读了多少帧、解码了多少帧、导出几个信号写成几个文件，下面每个文件一行（行数、列数、大小、第一个和最后一个取值的时刻）。其余各行只在有这种帧时出现：

|行|含义|
|---|---|
|`not in the DBC`|报文ID不在这个通道的DBC里，不解码；括号里按通道、报文列出帧数，太长时只写前几项，记录里写全|
|`no DBC`|这个通道没有配DBC，不解码；例子里通道2的那一帧|
|`not chosen`|写了[`messages`或`signals`](#decode-choose)时，DBC里有、但没选的报文的帧|
|`short frames`|比DBC里的报文长度短的帧：帧里有的字节里的信号照常取值|
|`long frames`|比DBC里的报文长度长的帧：照常解码，多出来的字节不看|
|`mux pages`|多路选择信号的值不在DBC里的帧：选择信号照常取值，各分支信号这一帧没有取值|
|`error frames`、`remote frames`|错误帧、远程帧，没有数据，不解码|
|`temporary`|解码时暂存用了多少字节；写完表后删掉|

记录文件写全部这些内容，另有输入的各文件、各通道的DBC、文件接法与日期行：

<!-- convert-record -->
```text
Chronaxis decode record
created         2026-12-20 00:53:30 +08:00

input           data/can/signals/decode.yaml
source files    1
  1  <examples>\data\can\signals\vehicle.asc
dbc             channel 1: <examples>\data\can\signals\vehicle.dbc

output folder   <结果目录>
values          physical
file order      merge_by_time (frames sorted by recorded time)
date line       2026-07-03 15:59:06.000

frames read     22
decoded         18
not in the DBC  3 frames of messages not in the DBC (0x700 on channel 1: 1, 0x7E8 on channel 1: 2)
no DBC          1 frame on channels without a DBC
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
mux pages       1 frame with a multiplexer page not in the DBC; the multiplexer was taken, the signals of the other pages have no value in these frames (MuxMsg: 1)

signals         14 (0 without values)
signal list     vehicle_signals.csv
tables          1
temporary       1,008 bytes
  vehicle.csv
    rows        7
    columns     28
    size        1,472 bytes
    from        2026-07-03 15:59:06.000
    to          2026-07-03 15:59:09.500
```

给程序读时加`--json`，结束时改为打印一行JSON：`status`、`output`、`tables`（数值表）、`signals`（说明表）、`record`（记录路径），以及`details`——记录的全部内容，时间为纳秒整数。

<a id="decode-choose"></a>
## 只导出几个报文或几个信号

DBC里报文很多时，用`messages`选报文（导出这些报文的全部信号），用`signals`另外挑几个信号。随册的`data/can/signals/decode-select.yaml`：

```yaml
sources:                         # 要解码的一组报文文件；只写一个来源
  - paths: vehicle.asc           # 输入文件、目录或通配符；相对路径从本配置文件所在目录计算
    dbc_by_channel:              # 各通道的DBC；键是通道编号的字符串
      '1': vehicle.dbc           # 通道1的报文按这份DBC解码
outputs:                         # 写出设置
  decoded_csv:                   # 把报文解出来写成CSV；由chronaxis can decode运行
    name: vcu_mode               # 输出文件名，不含扩展名；说明表是vcu_mode_signals.csv
    messages: ['0x2AE']          # 导出VCU1（0x2AE）的全部信号
    signals:                     # 另外只导出这两个信号
      - frame_id: '0x1E5'        # BMS_Status报文
        signal: Mode             # 里面的Mode信号
      - name: coolant_temp       # 位段信号的名字，用作表头
        frame_id: '0x7E8'        # DBC里没有的报文，按位段取值
        channel: 1               # 位段信号所在的通道
        unit: degC               # 单位，写进说明表
        bits:                    # 第4、5字节，高字节在前，物理值＝原始值×0.1－40
          byte: 4                # 从第4个字节开始；第一个字节是0
          byte_count: 2          # 占2个字节
          byte_order: big_endian # 高字节在前（Motorola）
          factor: 0.1            # 物理值＝原始值×factor＋offset
          offset: -40            # 物理值＝原始值×factor＋offset
    values: choices              # 有取值表的信号写文字，其余写物理值
    datetime: true               # 每个信号另加一列日期时间
```

<!-- convert-run -->
```powershell
chronaxis can decode data/can/signals/decode-select.yaml --output 结果目录
```

<!-- convert-output -->
```text
decoded         22 frames read, 14 decoded -> 6 signals in 1 CSV file
output folder   <结果目录>
  vcu_mode.csv  7 rows, 18 columns, 1,663 bytes  2026-07-03 15:59:06.000 ~ 15:59:09.250
signal list     <结果目录>\vcu_mode_signals.csv
record          <结果目录>\decode_record_20261228_091220_735103.txt
html report     <结果目录>\decode_report_20261228_091220_735103.html
not in the DBC  1 frame of messages not in the DBC (0x700 on channel 1: 1)
no DBC          1 frame on channels without a DBC
not chosen      6 frames of DBC messages not in messages or signals
short frames    1 frame shorter than the DBC; the signals in the bytes that are there were taken (BMS_Status: 1)
temporary       544 bytes used while decoding, deleted
```

<!-- convert-file: vcu_mode.csv -->
```text
seconds,time,"Mode(1,BMS_Status,vehicle.dbc)",seconds,time,"VehSpd(1,VCU1,vehicle.dbc)",seconds,time,"Torque(1,VCU1,vehicle.dbc)",seconds,time,"VCU_Counter(1,VCU1,vehicle.dbc)",seconds,time,"VCU_Checksum(1,VCU1,vehicle.dbc)",seconds,time,"coolant_temp(1,0x7E8,bits)"
0.000000,2026-07-03 15:59:06.000000,Idle,0.250000,2026-07-03 15:59:06.250000,35.25,0.250000,2026-07-03 15:59:06.250000,-100,0.250000,2026-07-03 15:59:06.250000,0,0.250000,2026-07-03 15:59:06.250000,86,0.600000,2026-07-03 15:59:06.600000,85.5
1.000000,2026-07-03 15:59:07.000000,Charging,0.750000,2026-07-03 15:59:06.750000,35.3,0.750000,2026-07-03 15:59:06.750000,-100,0.750000,2026-07-03 15:59:06.750000,1,0.750000,2026-07-03 15:59:06.750000,80,2.600000,2026-07-03 15:59:08.600000,40
2.000000,2026-07-03 15:59:08.000000,Discharging,1.250000,2026-07-03 15:59:07.250000,35.35,1.250000,2026-07-03 15:59:07.250000,-100,1.250000,2026-07-03 15:59:07.250000,2,1.250000,2026-07-03 15:59:07.250000,74,,,
3.000000,2026-07-03 15:59:09.000000,7,1.750000,2026-07-03 15:59:07.750000,35.4,1.750000,2026-07-03 15:59:07.750000,-100,1.750000,2026-07-03 15:59:07.750000,3,1.750000,2026-07-03 15:59:07.750000,68,,,
,,,2.250000,2026-07-03 15:59:08.250000,35.45,2.250000,2026-07-03 15:59:08.250000,-100,2.250000,2026-07-03 15:59:08.250000,4,2.250000,2026-07-03 15:59:08.250000,62,,,
,,,2.750000,2026-07-03 15:59:08.750000,35.5,2.750000,2026-07-03 15:59:08.750000,-100,2.750000,2026-07-03 15:59:08.750000,5,2.750000,2026-07-03 15:59:08.750000,56,,,
,,,3.250000,2026-07-03 15:59:09.250000,35.55,3.250000,2026-07-03 15:59:09.250000,-100,3.250000,2026-07-03 15:59:09.250000,6,3.250000,2026-07-03 15:59:09.250000,50,,,
```

- `messages`与`signals`可以只写一个，也可以都写；都写时导出两者的并集，同一个信号只出现一次。列仍按通道、报文ID、DBC里信号的先后排，与写的先后无关，所以Mode排在VCU1前面。
- `values: choices`时，有取值表的信号写取值表里的文字（Mode的0、1、2写成Idle、Charging、Discharging），码不在取值表里时写数字（3秒的7）。
- `datetime: true`时每个信号多一列`time`，放在数值列前面，写当地的日期时间（到微秒）。输入文件没有日期时（ASC没有日期行，或原始报文CSV只有秒数）不能写`datetime: true`。

<a id="decode-values"></a>
### 数值列写什么（values）

|`values`|写什么|例子里|
|---|---|---|
|`physical`（省略时）|物理值：原始码×系数＋偏移，按十进制精确计算|电压`401.2`、温度`25`、Mode`0`|
|`choices`|有取值表的信号写文字，码不在表里时写数字；其余信号写物理值|Mode`Idle`、`Charging`、`7`|
|`raw`|原始码，不换算；表头末尾加`raw`|电压`4012`、温度`65`（25－(－40)）|

DBC里标成无效的码（例如Mode的15=Invalid）照常写出，不当作没有取值。

<a id="decode-bits"></a>
### 按字节和位取值

`signals`里写`bits`的一项是位段信号：不查DBC，直接按字节和位从报文取值，写法与分析配置里[定义位段信号](signals.md#signal-bits)相同：位置写`byte`加`byte_count`（整字节）、`byte`加`bit`（一个字节里的一位或几位）或`start_bit`加`bit_count`（按位），另可写`byte_order`、`signed`、`factor`、`offset`、`only_if`。

- `name`必填，用作表头：`名字(通道,报文ID,bits)`，例如上面的`coolant_temp(1,0x7E8,bits)`；写`values: raw`时是`coolant_temp(1,0x7E8,bits,raw)`。几个位段信号的名字不能重复。
- `channel`在只有一个通道配了DBC时可以省略；只导出位段信号、一个通道都没配DBC时要写。
- `unit`可写，写进说明表；不写`valid_for`、`period`（这是分析才用的）。
- 写了`only_if`时只在满足条件的帧里取值。
- 位段信号所在的报文可以不在DBC里（例子里的`0x7E8`）。
- `byte_count`最多64。**超过8个字节的一段**（CAN FD报文）不是一个数，按帧里的先后写成空格隔开的十六进制字节；这种位置不能写`byte_order`、`signed`、`factor`、`offset`，`values`写什么都一样，表头也不加`raw`。

下例取随册`bytes.asc`里`0x700`第1字节的低4位，和CAN FD报文`0x123`的第4至15字节：

<!-- convert-run -->
```python
from chronaxis import decode_can_files

signals = [{'name': 'low_bits', 'channel': 1, 'frame_id': '0x700', 'bits': {'byte': 1, 'bit': 0, 'bit_count': 4}},
           {'name': 'payload', 'channel': 1, 'frame_id': '0x123', 'bits': {'byte': 4, 'byte_count': 12}}]
result = decode_can_files(['data/can/signals/bytes.asc'], '结果目录', name='bytes', signals=signals)
```

<!-- convert-file: bytes.csv -->
```text
seconds,"payload(1,0x123,bits)",seconds,"low_bits(1,0x700,bits)"
0.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,0.000000,2
1.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,1.000000,2
2.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,2.000000,2
3.500000,04 05 06 07 08 09 0A 0B 0C 0D 0E 0F,3.000000,2
```

`0x700`的第1字节是`02`，低4位是2；`0x123`每帧的数据是`00 01 … 0F`，第4至15字节就是`04`到`0F`。

<a id="decode-back"></a>
## 把表改好写回报文

导出的数值表可以直接当取值文件用：在Excel里改取值列，再在转换配置或分析配置的`edits`里写`table: 文件名`，改好的数就写回各帧。完整步骤、例子与改表时的注意事项见[用取值文件改写](frame-edit.md#edit-table)。导出时要留意：

- 只导出要改的信号（写`signals`或`messages`）。多路选择信号（例如MuxMsg的`Page`）不能改，不要导出，或写回时用`columns`排除。
- `values`选哪一种都能直接写回，写回时不用再说明表里是什么：

|导出时的`values`|表里是|写回时|
|---|---|---|
|`physical`（省略时）|物理值|不用多写|
|`choices`|文字与物理值|不用多写，文字按DBC取值表换成码|
|`raw`|原始码|不用多写，程序看到表头末尾的`raw`就按原始码读|

> 改`raw`导出的表时，不要删掉表头末尾的`raw`，否则码会被当成物理值。0.6.0按原始码导出的表没有这个标记，写回时要在改写里写`values: raw`，见[用原始码写DBC信号](frame-edit.md#edit-values-raw)。

- 输入是几个分卷，又用`ranges`只截了后面分卷里的一段时，写`datetime: true`，写回整份记录时才能对上时刻，见[几个文件与time列](frame-edit.md#edit-table-files)。

<a id="decode-fields"></a>
## 配置的全部字段

解码导出配置是[转换配置](frame-convert.md#convert-config)的写法，`outputs`里只写`decoded_csv`。一份配置只写一种输出：写了`can_frames`的是转换配置，由`chronaxis can convert`运行；两样同写时报错。

|字段|数据类型|必填|省略时|可填写的值与含义|
|---|---|---|---|---|
|sources|列表|是|—|恰好一个来源，写法与转换配置相同：`paths`、逐文件的`start`、`offset`、`channel_map`、`time_shift`，`file_merge`，原始报文CSV的`source_type`与`reader`列映射，见[用配置文件转换](frame-convert.md#convert-config)。|
|sources[].dbc_by_channel|对象|导出DBC信号时是|没有DBC，只能导出位段信号|各通道的DBC，键是通道号的文字（从1起，按`channel_map`改号以后的通道），值是DBC文件路径（相对本配置文件）。可以写几个通道，同一份DBC给几个通道用时只读一次。|
|outputs.decoded_csv.name|字符串|否|第一个输入文件的名字|输出文件名，不带扩展名；数值表是`<name>.csv`，说明表是`<name>_signals.csv`。|
|outputs.decoded_csv.messages|列表|否|见下|报文ID列表（`'0x1E5'`或`485`），导出这些报文的全部信号；每个ID要在至少一个通道的DBC里。|
|outputs.decoded_csv.signals|列表|否|见下|另外挑的信号。DBC信号写`frame_id`、`signal`，可写`channel`；位段信号写`name`、`frame_id`、`bits`，可写`channel`、`unit`，见[按字节和位取值](#decode-bits)。|
|outputs.decoded_csv.values|字符串|否|`physical`|`physical`、`choices`或`raw`，见[数值列写什么](#decode-values)；`raw`时表头末尾加`raw`。|
|outputs.decoded_csv.datetime|布尔值|否|`false`|`true`时每个信号另加一列日期时间`time`。|
|outputs.decoded_csv.filter|对象|否|读全部报文|按报文ID或通道只读一部分报文：`ids`、`exclude_ids`、`channels`，写法与转换配置的[`filter`](frame-convert.md#convert-filter)相同。|
|ranges|列表|否|全部报文|最多一段`{start, end}`，写法与转换配置的`ranges`相同，不写段名；包含起点、不含终点，按文件里记录的精确时刻判断；秒数从写出的第一帧所在文件的日期行算起。|
|execution.process_count|正整数|否|1|读ASC时最多用几个进程；命令行`--process-count`优先。|
|metadata.device_label|字符串|否|不写|设备标签，写进记录。|

`messages`与`signals`都省略时，导出DBC里有定义、文件里出现过的全部报文的全部信号。命令行只收配置文件、`--output`、`--process-count`与`--json`；转换命令的`--range`、`--id`等写在配置里。

<a id="decode-inputs"></a>
## 沿用转换配置的几项

解码导出的输入部分与转换配置相同，下面几项照转换一章的写法写：

- **几个分卷**：`paths`写几个文件或通配符，默认按记录时间排在一起，秒数从第一卷的日期行算起；接法见[多个文件的时间接续](frame-convert.md#convert-file-merge)。
- **只解一段时间**：`ranges`写一段`start`、`end`，写法见[截取时间段](frame-convert.md#convert-range)；一次只写一张表，所以最多一段。
- **只读部分报文**：`outputs.decoded_csv.filter`，与`messages`不同的是它在解码之前筛掉报文，筛掉的帧不进摘要的计数。
- **分通道录制的文件**：逐文件的`channel_map`改通道号、`time_shift`挪时间，见[合并分通道录制的文件](frame-convert.md#convert-channels)；`dbc_by_channel`的键是改号以后的通道。
- **原始报文CSV**：写`source_type: raw_can_csv`与列映射，见[输入](inputs.md)。

<a id="decode-split"></a>
## 超过Excel上限时自动分文件

Excel一张表最多1048575行数据、16384列。导出的表超过时自动分成几个文件，不用另写参数：

- **行数超了按时间段分**：每个文件管一段连续的时间，含这段时间里全部信号的取值。任何一个信号在当前文件里写满上限，就在它下一次取值的时刻切开，这个时刻及以后的取值都进下一个文件；同一时刻的取值不拆开。各文件的表头相同，某一段里没有取值的信号留空列。文件名加`_p序号`：`vehicle_p1.csv`、`vehicle_p2.csv`……
- **列数超了按信号分组**：一个信号的几列不拆开，同一报文的信号尽量放在同一组，一个报文的信号比一整组还多时才拆开。文件名加`_g序号`。
- 两种都超时两个都加，例如`vehicle_p1_g2.csv`。序号补零的规则与转换命令的`{piece}`相同。
- 说明表的`file`一栏写出每个信号在哪个文件里；记录列出各文件的行数、列数与起止时刻。

<a id="decode-python"></a>
## 在Python中解码导出

`decode_can_files`的参数与配置文件一一对应。下例只导出BMS_Status，数值写原始码，所以表头末尾都有`raw`：

<!-- convert-run -->
```python
from chronaxis import decode_can_files

result = decode_can_files(['data/can/signals/vehicle.asc'], '结果目录', name='raw_codes', messages=['0x1E5'], values='raw',
                          dbc_by_channel={'1': 'data/can/signals/vehicle.dbc'})
print([path.name for path in result.tables], result.signals.name)
print(result.details['frames']['decoded'], 'frames decoded')
```

<!-- convert-output -->
```text
['raw_codes.csv'] raw_codes_signals.csv
5 frames decoded
```

<!-- convert-file: raw_codes.csv -->
```text
seconds,"PackVoltage(1,BMS_Status,vehicle.dbc,raw)",seconds,"PackCurrent(1,BMS_Status,vehicle.dbc,raw)",seconds,"Mode(1,BMS_Status,vehicle.dbc,raw)",seconds,"Temp(1,BMS_Status,vehicle.dbc,raw)",seconds,"BMS_Counter(1,BMS_Status,vehicle.dbc,raw)",seconds,"BMS_Checksum(1,BMS_Status,vehicle.dbc,raw)"
0.000000,4012,0.000000,-125,0.000000,0,0.000000,65,0.000000,0,0.000000,145
1.000000,4013,1.000000,-125,1.000000,1,1.000000,65,1.000000,1,1.000000,142
2.000000,4014,2.000000,-125,2.000000,2,2.000000,65,2.000000,2,2.000000,139
3.000000,4015,3.000000,-125,3.000000,7,3.000000,65,3.000000,3,3.000000,132
3.500000,4012,3.500000,-125,,,,,,,,
```

|参数|对应的配置|写法|
|---|---|---|
|`inputs`|`sources[0].paths`|ASC、BLF、MF4文件、目录或通配符的列表；或一个解码导出配置文件的路径（这时其余都写在配置里）|
|`output`|命令行`--output`|结果目录|
|`dbc_by_channel`|`sources[0].dbc_by_channel`|字典，例如`{'1': 'car.dbc'}`|
|`name`、`messages`、`signals`、`values`、`datetime`|`outputs.decoded_csv`的同名项|同配置|
|`ranges`|`ranges`|最多一项，文字（与`--range`相同的写法）或含`start`、`end`的字典|
|`ids`、`exclude_ids`、`channels`|`outputs.decoded_csv.filter`|同转换函数`convert_can_files`|
|`file_merge`、`channel_map`、`time_shift`|来源的同名项|同`convert_can_files`|
|`process_count`|`execution.process_count`|正整数|

除`inputs`、`output`外都要按关键字写。返回值的`tables`是数值表（分了文件时有几个），`signals`是说明表，`record`是记录，`details`是记录的全部内容（字典，时间为纳秒整数，与`--json`的`details`相同）。参数或配置不对时抛出`PlanValidationError`；所选的信号一次都没取到值、文件里一帧都没有时抛出`ValueError`。原始报文CSV要写列映射，只能用配置文件。

<a id="decode-limits"></a>
## 使用限制

- 不分析、不重采样、不改报文；不写长表、不写每个报文一个文件、不写Excel或Parquet文件；不拼诊断多帧。
- DBC里没有的报文、没配DBC的通道、错误帧和远程帧都不解码，只在摘要里计数；要取DBC里没有的量，写[位段信号](#decode-bits)。
- 多路选择信号的值不在DBC里时，选择信号照常写出，各分支信号这一帧没有取值，不中止。
- 短帧里有的字节里的信号照常取值，取不到的信号这一帧没有取值；长帧照常解码。
- 写出的时间倒退（例如几个分卷按先后接续时后一卷更早）、一帧都没有、或选的信号一次都没取到值时报错，不写文件。结果目录里已有同名文件时报错，不覆盖。

与分析里的解码相比，有几处结果不同，对照两份结果时要知道：

|情形|`chronaxis can decode`|分析（`chronaxis run`）|
|---|---|---|
|最后一帧|照写|分析的会话是从第一帧到最后一帧之前，最后那一刻的取值不在分析结果里|
|短帧|帧里有的信号照常取值|默认`decode_policy: strict`报错；写`partial`时与左边相同，见[输入](inputs.md)|
|多路页不在DBC里|选择信号照常取值|这一帧整帧没有值|
|物理值的写法|十进制精确，例如`401.2`|浮点计算，写出的文字最后一位可能不同，例如`401.20000000000005`|

## 常见报错

|报错里的说法|原因|怎么改|
|---|---|---|
|`chronaxis can decode needs outputs.decoded_csv`|配置里没写`outputs.decoded_csv`；只写了`can_frames`时提示改用`chronaxis can convert`|写`outputs.decoded_csv`，或改用转换命令|
|`this config exports decoded values (outputs.decoded_csv); run it with chronaxis can decode`|用`chronaxis can convert`运行了解码导出配置|改用`chronaxis can decode`|
|`a config writes one kind of output`|一份配置同时写了`can_frames`与`decoded_csv`|分成两份配置；要看改写后的值，先`can convert`写出文件，再对它`can decode`|
|`is not in the DBC of any channel`、`has no signal`|`messages`里的报文或`signals`里的信号不在DBC里|对照提示里列出的报文、信号改正|
|`a bits signal needs a name`、`is already used by`|位段信号没写`name`，或两个位段信号同名|给每个位段信号起不同的名字|
|`must be physical, choices or raw`|`values`写错|写其中之一|
|`a source file has no date`|写了`datetime: true`，输入没有日期|去掉`datetime`，或给文件补上日期（逐文件`start`）|
|`write at most one range`、`the decode range has no name`|`ranges`写了几段或写了段名|只写一段，不写`name`|
|`None of the chosen signals has a value in these frames`|选的信号在这些帧里一次都没取到值|核对`messages`、`signals`、`dbc_by_channel`与截取的时间|
|`already has files with these names`|结果目录里已有同名文件|换一个`name`或结果目录；已有文件不会被覆盖|
|`takes only a decode config file, --output, --process-count and --json`|命令行写了`--range`等转换命令的选项|写进配置文件|
