# 按信号改写报文

`edits`在写出报文文件时把某个信号在报文里的原始值改成指定的值：例如造一份电压异常、车速为0的测试数据，交给台架或下游工具。只改这个信号所占的位，帧数、先后、时间、通道、ID、DLC和其余的位都不变。改写只能写在配置文件里，命令行没有对应的参数。要改的信号按DBC里的名字写，或用`bits`直接按字节和位定位。

改写有两种写法。写入值的规则、哪些帧会被改、摘要里的计数、计数器与校验码的校正，两种写法都相同：

|要做的事|写在哪里|用什么命令|见|
|---|---|---|---|
|改整个文件，或只改某几段时间|转换配置的`outputs.can_frames.edits`，每条可加`ranges`|`chronaxis can convert 配置.yaml --output 结果目录`|[改整个文件或某几段时间](#edit-file)|
|只在满足条件时改，例如只在充电时改|分析配置的`outputs.can_frames.edits`，每条可加`when`|`chronaxis run 配置.yaml --output 结果目录`|[满足条件时改写](#edit-when)|

很多报文带计数器和校验码，改写后要让它们仍然正确，见[改写后校正计数器与校验码](#edit-fix)。

改写与`resampling`不是一回事：`resampling`按等间隔网格重建帧（见[CAN报文导出](can-exports.md)），改写不增减帧，只把信号换成给定的值。两者不能同写。

本章的例子都能照着运行：在[手册的examples目录](installation.md#find-examples)打开终端，随册数据在`data/can/signals`里。`vehicle.dbc`有四个报文：BMS_Status（`0x1E5`，电压、电流、模式、温度、计数器、校验码）、VCU1（`0x2AE`，车速、扭矩、计数器、校验码）、MuxMsg（`0x3E8`，多路复用）、FloatMsg（`0x3E9`，单精度浮点）。`vehicle.asc`记录了4秒、22帧，日期行是2026-07-03 15:59:06：BMS_Status每秒一帧，电压从401.2 V起每帧加0.1，3.5秒还有一帧只有4个字节的短帧；VCU1每0.5秒一帧，车速从35.25 km/h起每帧加0.05；另有DBC里没有的`0x700`、`0x7E8`，以及通道2上的一帧`0x1E5`。这些都是合成数据，只用于说明。例子输出里的`<结果目录>`、`<examples>`代表实际的绝对路径。

<a id="edit-file"></a>
## 改整个文件或某几段时间（转换配置）

转换配置里写`outputs.can_frames.edits`，用`chronaxis can convert`转换时改写。来源里用`dbc_by_channel`给出各通道的DBC（没写`edits`时写了它会报错）。转换配置的其余写法（输入、格式、文件名、截取、筛选）见[用配置文件转换](frame-convert.md#convert-config)。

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
record         <结果目录>\conversion_record_20261220_005627_899375.txt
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

每条改写写要改的信号与写入的值：

|字段|必填|省略时|写什么|
|---|---|---|---|
|`field`|是|—|要改的信号，写法与分析配置里信号的`field`相同：`frame_id`加DBC里的`signal`，或`frame_id`加[`bits`](signals.md#signal-bits)（按字节和位定位，不查DBC）。只有一个通道配了DBC时`channel`可省略，省略时指配了DBC、DBC里有这个报文的全部通道；位段写法在几个通道配了DBC时要写`channel`。通道是`channel_map`改号以后的通道。|
|`value`|与`raw`二选一|—|写入的物理值，或取值表里的文字（如`Charging`）|
|`raw`|与`value`二选一|—|直接写原始码：整数，或文字`'0x0FA0'`、`'0b101'`、`'-125'`（JSON配置写不了十六进制数）|
|`ranges`|否|改整个文件|只改这些时间段里的帧，每项`start`、`end`，写法与顶层[`ranges`](frame-convert.md#convert-range)相同，不写段名|

上表是转换配置的写法。分析配置里`value`、`raw`的规则相同，另可用`signal`指信号、用`when`限定条件，不写`ranges`，见[分析配置里的写法](#edit-when-fields)。

写入值的规则：

- **物理值要恰好落在一个原始码上**：原始码＝(物理值－偏移)÷系数，按十进制精确计算，例如系数0.1的电压写400得到4000。写`400.05`时报错，并给出最近的两个能写的值`400`与`400.1`。
- **超出DBC里的最小、最大值时报错**；确实要写越界的码（例如造故障数据）时用`raw`。DBC写`[0|0]`（没有范围）与位段信号不查范围。
- **取值表文字**换成它的码；文字不在表里时报错并列出表里的文字。
- **`raw`只检查位数放得下**：有符号信号按补码范围，无符号信号不能为负。
- IEEE浮点信号按单精度或双精度写入，写不出“恰好”的值时取最近的浮点数，摘要里写出实际写入的值。
- 多路选择信号本身不能改：它决定这一帧带哪些信号。

<a id="edit-hit"></a>
## 哪些帧会被改

- 通道、报文ID（与DBC里的帧类型）相符，并且落在这条改写的`ranges`里（省略时整个文件）的帧，叫“命中”。
- 命中的帧里，比这个信号所占的字节短的帧跳过（不补长）；多路复用的信号只改本分支的帧；位段写了`only_if`时只改满足条件的帧。
- 原值已经等于目标值的帧算命中、不算改了。
- 截取了时间段（顶层`ranges`）或筛选了报文（`filter`）时，只看写出的帧。

**几条改写**按列出的先后应用。同一帧上同一个信号被几条命中时后面的为准，前面那条的“被覆盖”计数加1；位置不同的两个信号所占的位有重叠时报错（多半是写错了信号）。

<a id="edit-counts"></a>
## 摘要与转换记录里的计数

每条改写一行说明（信号、所在报文与位、写入的物理值与原始码），下一行是计数：

|摘要的写法|记录里的标签|含义|
|---|---|---|
|`frames hit`|`frames hit`|命中的帧数，等于下面各项之和|
|`changed`|`changed`|实际改了的帧数（与这条改写前一刻的内容相比）|
|`already had the value`|`already set`|原值已经等于目标值的帧数|
|`on another multiplexer page`|`other mux page`|多路复用不属于这个信号分支的帧数|
|`not matching only_if`|`not only_if`|位段的`only_if`不满足的帧数|
|`too short`|`too short`|比信号所占的字节短、跳过的帧数|
|`overridden by a later edit`|`overridden`|被后面同一信号的改写覆盖的帧数|
|`first`、`last`|`first change`、`last change`|第一帧、最后一帧改写的时间，写文件里记录的时间|

为0的项不写。转换记录里还有[校正](#edit-fix)的计数：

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
record         <结果目录>\conversion_record_20261220_005630_737174.txt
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

`edits`每一项：

|字段|必填|省略时|写什么|
|---|---|---|---|
|`signal`|与`field`二选一|—|`signals`里定义的信号名，它在报文里的位置就是要改的位置；信号要来自导出的这个CAN来源。写了`conversion`（单位换算、系数）的信号报错：写入值就不是报文里的值了，这时改写`field`|
|`field`|与`signal`二选一|—|要改的信号，写法与信号的`field`相同（`frame_id`加DBC里的`signal`，或`bits`），可以是`signals`里没定义的信号|
|`value`、`raw`|二选一|—|写入的物理值或取值表文字，或原始码；规则见[改写的写法](#edit-values)|
|`when`|否|写出的全部帧都改|`{rule: 规则名}`或`{window: 窗口名}`，只在规则的活动或窗口的片段里改|

分析配置里不写`ranges`：要限定时间，写带[时间条件](rules.md#rule-time-conditions)的规则，再用`when: {rule: 它的名字}`；或用`dataset.domain`限定整个分析。

<a id="edit-when-span"></a>
### when的起止

- `when: {rule: 名}`：改这条规则每次活动[开始, 结束)里的帧，起止与计算项`scope: {rule: 名}`的范围相同：开始按规则的[`selection_origin`](rules.md#duration-selection-origin)——`onset`从条件首次成立算，`confirmed`从持续时间得到确认算。规则设了门槛（`minimum_duration`大于0，或比较为`>`）时必须写`selection_origin`，省略会在校验时报错；不设门槛时两种起点相同，可以省略。例如把上面例子里的规则写成`minimum_duration: 1.5s`：`onset`仍改1、2、3秒三帧；`confirmed`要等条件连续成立1.5秒，在2.5秒确认，只改3秒那一帧。结束是活动的结束时刻；数据结束时还在进行的活动到会话终点。
- **时刻型事件只改同一时刻的帧**：`rising_edge`、`falling_edge`这类规则的事件只有一个时刻，只改恰在那一刻的帧。别的报文多半不在那一刻，一帧也改不到；这时摘要在那条改写下提醒，要改事件前后几秒的帧，用窗口：
- `when: {window: 名}`：改这个窗口每个片段里的帧。例如围绕上升沿取`pre: 0s`、`post: 1s`的窗口，就改事件之后1秒里的帧。
- **条件按原文件的值计算**：改写只影响写出的文件，不影响分析。例如条件是`pack_voltage > 401.25`、改写把电压写成0，活动仍是电压原来大于401.25 V的那段时间，不会因为改成0而提前结束。
- 规则一次活动也没有、窗口一个片段也没有时，这条改写一帧也不改，摘要里命中为0。

### 与导出范围、重采样、校正的关系

- `scope`仍决定写出哪些帧：例如`scope: {window: after}`只写出窗口片段里的帧，`when`再决定其中哪些被改。
- 不能与`resampling`同写：重建的帧没有“原值”可改，报错。
- 校正计数器与校验码的写法、规则与转换配置相同，见[改写后校正计数器与校验码](#edit-fix)；不打开校正时改过的帧校验码不对，摘要最后一行提醒。
- 写出仍走[直接导出](can-exports.md#export-path)；退回逐帧导出时改写与校正的结果和计数相同。

<a id="edit-python"></a>
## 在Python中改写

- **转换配置的改写**：`convert_can_files`的`edits`、`fix_counter_checksum`、`protection`、`dbc_by_channel`四个参数与配置里的同名项一一对应，写法相同；[改写后校正计数器与校验码](#edit-fix)里的两个Python例子就是这样调用的。返回值的`details['edits']`、`details['protection']`是各条改写与校正的说明和计数，与摘要相同。其余参数见[报文文件转换](frame-convert.md)一章的“在Python中转换”。
- **分析配置的改写**随分析一起运行，没有另外的调用；运行清单的`run.frame_edits`、`run.frame_protection`里是同样的内容。

<a id="edit-errors"></a>
## 常见报错

|报错里的说法|原因|怎么改|
|---|---|---|
|`a DBC is only used to export decoded values … and to edit signals`|写了`dbc_by_channel`却没写`edits`|删去`dbc_by_channel`，或写`edits`；要看解码后的值用`chronaxis can decode`|
|`is not a value … can hold; the nearest are …`|物理值不能恰好表示成原始码|写报错里给出的值之一，或用`raw`写原始码|
|`is outside the DBC range of`|写入值超出DBC的最小、最大值|改正写入值；确实要写越界的码时用`raw`|
|`is not in the value table of`|取值表里没有这个文字|照报错里列出的文字写|
|`does not fit in the … bits`、`is unsigned, so its code cannot be negative`|`raw`的码位数放不下|改正原始码|
|`is the multiplexer`|改写了多路选择信号本身|改它分支里的信号|
|`… and edit … share bits`|两条改写的信号所占的位有重叠、位置又不同|检查是否写错了信号|
|`a conversion config has no rules, so an edit cannot depend on a condition here`|转换配置的改写写了`when`|按时间改写`ranges`；按条件改写写在分析配置里，用`chronaxis run`|
|`is only used when signals are edited`|写了`fix_counter_checksum`或`protection`却没写`edits`|删去，或写`edits`|
|`fix_counter_checksum: true needs protection`|打开校正却没写`protection`|写`protection`，或关掉校正|
|`protection is only used when fix_counter_checksum is true`|写了`protection`而开关不是`true`|写`fix_counter_checksum: true`，或删去`protection`|
|`this edit changes the bits of the counter …`、`… of the checksum …`|打开校正又改写了计数器或校验码本身|关掉校正，或不改这两个信号|
|`the checksum must be an 8-bit signal that fills one byte`|校验码不是单独占满一个字节的8位信号|这一版不支持这种校验码；关掉校正|
|`is already listed in`|同一报文写了两项|每个报文只写一项|
|`the checksum is in byte …, so bytes cannot include it`、`… has 8 bytes in the DBC`|`bytes`包含了校验码所在的字节，或超出报文长度|改正`bytes`|
|`algorithm crc8 needs …`、`… is only used with algorithm crc8`|`crc8`缺参数，或别的算法写了`crc8`的参数|补上或删去|
|`an edited ASC line does not have its data bytes where they were expected`|同格式写ASC时，原行的写法认不出数据字节在哪里|整次失败、不写文件；改写成BLF（`format: blf`），或把原文件先转换一遍再改写|
|edit 1 changes frames only while rule … is active (when: {rule: …}) …, so write selection_origin|改写的`when`引用的持续条件规则设了门槛（`minimum_duration`大于0，或比较为`>`），却没写`selection_origin`；两种起点改到的帧不同|在这条规则里写`selection_origin: onset`（从条件首次成立起改）或`selection_origin: confirmed`（从确认起改），见[when的起止](#edit-when-span)；规则同时被计算引用时，报错里还会点到计算项名|
