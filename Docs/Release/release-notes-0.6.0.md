# Chronaxis 0.6.0

[English](release-notes-0.6.0.en.md)

> 本文说明与 0.5.0 相比的变化：升级前要修改的配置、不改配置也可能不同的行为、新功能、修正、性能实测、已知问题、平台与依赖范围，以及安装方法。

本版的变化集中在四个方面。一是读取和计算更快：十个真实记录文件（共 935 万帧）上，BLF 和 ASC 的常见分析由二十秒至一分钟缩短到十秒以内，`inspect` 由四分多钟缩短到六秒。二是规则能表达更多情况：新增状态跳转检测规则 `transition`，规则的条件里可以写时间，还可以另写一份事件报告。三是报文工具更全：`chronaxis can` 命令组新增两份文件逐帧比对、解码导出为 CSV、把大文件切小，并且可以按信号改写报文。四是 CAN 信号可以不查 DBC，直接按字节和位定义。按[版本规则](versioning.md)，0.x 阶段新增功能并包含行为变化，版本升为 0.6.0。分析配置继续使用整数 `config_version: 4`；结果文件的名称、表头和已有的列没有变化。

## 升级前请看

### 需要修改配置的变化

- **`time`、`elapsed`、`time_of_day` 不能再用作信号或派生量的名字**：这三个名字现在表示规则条件里的时间（见下文“规则与结果”）。配置里已有信号或派生量叫这三个名字之一时，检查配置会报错，例如 `time is reserved for time conditions in rules (time, elapsed and time_of_day), so a signal cannot be named time`。把它改成别的名字（例如 `time` 改为 `time_value`），并同步修改引用它的表达式。

### 不改配置，行为也可能不同

- **ASC 和原始报文 CSV 里用不到的报文行不再逐行检查**：计划只用到某几种报文、来源的 `reader.input_check` 是默认的 `auto`、又不导出原始报文时，读取时只逐行解析本次要用的报文行；ASC 还照常解析文件头、注释、错误帧、CAN FD 行等不是普通数据帧的行。其余普通数据行只用来计帧数和确定记录的起止时间，其中写错的内容（数据字节写错、长度不符等）和它们之间的时间回退不再报出。0.5.0 中这些行有错时会报出行号并中止。要像原来那样检查每一行，在来源的 `reader` 下写 `input_check: full`。导出原始报文时仍然逐行检查；其余仍逐行检查的情况见[解码范围与时间检查范围](../Current/inputs.md#check-scope)与[读取ASC和原始CAN报文CSV](../Current/text-inputs.md)。
- **路径里的控制字符在检查配置时就报错**：YAML 双引号里的 `"C:\new\test.blf"` 会被读成带换行符和制表符的文字。0.5.0 中这样的配置到 `run` 读文件时才失败；本版在 `validate` 时就报错，并写出路径被读成了什么、应当怎样改。在 Windows 上，命令行里的路径含引号 `"` 时（通常是引号里的路径以 `\` 结尾造成的）也直接报错。写法见[路径的写法](../Current/configuration-language.md#windows-paths)。
- **`explain` 给出的读取安排有变化**：只含积分的计划改由主进程整批计算，`source_execution` 里的 `read_process_limit`、`temporary_merge_files` 等取值可能与 0.5.0 不同。计算结果不变。
- **ASC 日期行写成 `.000` 时按整秒处理**：CANoe 导出的 ASC 日期行都带 `.000`。0.5.0 把它当作“带小数秒”，`file_merge: move_to_follow` 会对每个文件写一条警告；本版不再警告。

## 新功能

### 规则与结果

- **状态跳转检测规则 `transition`**（[状态跳转检测](../Current/rules.md#rule-transition)）：找出一个状态**直接**变成另一个状态的时刻，例如状态字节由 `00` 直接变成 `AA`。中间经过别的值的不算，报文中断之后才恢复的也不算。
  - `from_condition`、`to_condition` 用条件写出起始状态和目标状态。
  - `from_minimum_duration`、`to_minimum_duration` 要求跳转前、跳转后各至少保持多久。两个都不写时结果是一个时刻；写了任何一个时结果是一段时间，事件表另有一列 `Jump (s)` 写出跳转时刻。
  - `from_no_data`、`to_no_data` 把“报文掉线”（信号过了有效期还没等到下一次更新）当作一种状态，用来找掉线和恢复的时刻。检测掉线时事件表另有一列 `Last update (s)`，写出最后一次更新的时刻。
  - 保持时长这一版只按实际时间计算。
- **规则的条件里可以写时间**（[规则里的时间](../Current/rules.md#rule-time-conditions)）：条件里新增三个名字，只能与常量用 `<`、`<=`、`>`、`>=` 比较，可以用 `and`、`or`、`not` 与信号条件组合。
  - `time` 是文件里记录的日期时间，例如 `time >= "2026-07-03 15:59:13"`；写法与 `--range` 的起止相同，也可以写 `文件名@秒数`。
  - `elapsed` 是记录开始后经过的秒数，例如 `elapsed >= 600`。
  - `time_of_day` 是每天的时刻，例如 `time_of_day >= "08:00" and time_of_day < "18:00"`。
  - 时间比较的结果总是已知。活动的起止准确落在所写的时刻上，即使那一刻没有报文。
  - 信号表与内存来源的时间是绝对时间时，同样可以写 `time`、`time_of_day`；是相对时间时只能写 `elapsed`。几个来源联合分析时，在规则上写 `time_source` 指明按哪个来源的时间。
  - 派生量和计算项的 `expr`、计算项的 `condition` 里不能写时间；高性能积分器（`fast run`）不支持。
- **事件报告**（[事件报告](../Current/results.md#event-report)）：配置里写 `outputs.event_report: true`，或给 `chronaxis run` 加 `--event-report`，程序另写一个文本文件 `event_report_<时间>.txt`，列出各规则出现的次数、每次的起止时间和持续时间、出自哪个输入文件、在文件里的时间。打开后，事件表在原有的列之后增加 `Duration (s)`、`Start file`、`Start time in file (s)` 三列；不打开时结果与原来相同。信号 CSV、原始报文 CSV 和内存来源不做文件定位。

### 信号

- **不查 DBC，直接按字节和位定义 CAN 信号**（[没有DBC：直接按字节和位取值](../Current/signals.md#signal-bits)）：信号的 `field` 里用 `bits` 代替 `signal`，写明从第几个字节（或第几位）开始、占多少、字节序、有无符号、`factor` 和 `offset`。可以用 `only_if` 限定只有某几个字节等于给定值的帧才带这个信号，例如诊断应答。位段信号没有 DBC 周期，`valid_for` 与 `period` 至少写一个。一个来源的 CAN 信号全是位段写法时，可以不写 `dbc_by_channel`。高性能积分器和重采样导出里不能用位段信号。

### 报文工具（`chronaxis can`）

- **两份报文文件逐帧比对：`chronaxis can compare A B`**（[两份报文文件逐帧比对](../Current/frame-compare.md)）：不需要 DBC。每一边可以是文件、目录或通配符，两边的格式可以不同。
  - 默认比较通道、ID、帧类型、DLC、数据和收发方向；差异分为“内容不同”“时间不同”“只有 A 有”“只有 B 有”四类。
  - `--ignore time`、`--ignore channel`、`--ignore direction` 可以不比其中某一项；`--time-tolerance`、`--time-window` 调整时间的容差。
  - 不写 `--output` 时只在屏幕上给出结论和前 20 处差异；写了才写比对报告 `comparison_<时间>.txt`，加 `--differences-csv` 再写一份全部差异的表。
  - 两边相同时退出码为 0，有差异时为 3。
  - Python 中调用 `chronaxis.can_compare.compare_can_files(...)`。
- **把大文件切小**（[把大文件切小](../Current/frame-convert.md#convert-pieces)）：`chronaxis can convert` 新增 `--piece-duration 时长`（例如 `600s`）和 `--piece-frames 帧数`，二选一；输出文件名里必须写 `{piece}`。各份共用一个日期行，时间前后接续，在 CANoe 中一起加载时不会叠在一起。转换配置里写 `outputs.can_frames.pieces`，Python 中是 `piece_duration`、`piece_frames` 两个参数。
- **把报文解码后导出为 CSV：`chronaxis can decode 配置.yaml --output 目录`**（[报文解码导出CSV](../Current/frame-decode.md)）：不用写分析配置，按 DBC（或位段）把报文解成数值，全部信号写进一个 CSV，每个信号占“时间（秒）、数值”两列。
  - `values` 选择写物理值（默认）、取值表文字或原始码；`datetime: true` 给每个信号另加一列日期时间。
  - 另写一份信号说明表 `<name>_signals.csv`，列出各信号的单位、系数、偏移、范围、取值表和取值次数。
  - 行数或列数超过 Excel 的上限时，自动分成几个文件。
  - Python 中调用 `chronaxis.decode_can_files(...)`，返回 `DecodeResult`。
- **按信号改写报文**（[按信号改写报文](../Current/frame-edit.md)）：写出报文文件时，把某个信号在报文里的原始值改成指定的值，例如造一份电压异常的测试数据。只改这个信号所占的位；帧数、先后、时间、通道、ID、DLC 和其余的位都不变。
  - 改整个文件或某几段时间：写在转换配置的 `outputs.can_frames.edits`，用 `chronaxis can convert` 运行。
  - 只在满足条件时改：写在分析配置的 `outputs.can_frames.edits`，每条加 `when: {rule: 规则名}` 或 `when: {window: 窗口名}`，用 `chronaxis run` 运行。条件按原文件的值计算。
  - `value` 写物理值或取值表文字，`raw` 直接写原始码。物理值不能恰好落在一个原始码上时报错，并给出最近的两个值。
  - `fix_counter_checksum: true` 加 `protection`，在改写后校正计数器与校验码。校验码支持 8 位，算法有 `sum_xor_ff`、`sum`、`xor`、`crc8` 四种；程序先用原文件核对所写的算法，不符的帧超过一半时给出醒目的提示。
  - 改写只在配置文件里写，没有命令行选项；不能与重采样同时使用。
  - Python 中 `convert_can_files` 新增 `edits`、`fix_counter_checksum`、`protection`、`dbc_by_channel` 四个参数。

### 配置与报错

- **Windows 路径的写法与报错提示**（[路径的写法](../Current/configuration-language.md#windows-paths)）：手册新增一节，说明 YAML 和 JSON 里路径的引号与反斜杠怎样写。YAML 双引号里的转义写错、JSON 报 `Invalid \escape` 时，提示改为说明双引号里的反斜杠是怎么回事、应当怎样改。

## 修正

- **`explain` 遇到样本计数等运算不再崩溃**：0.5.0 中，计划里有 `sample_count`、方差、标准差、RMS 或分位数这些运算时，`chronaxis explain` 以 `KeyError` 退出。本版补全了这些运算的说明。
- **ASC 日期行写成 `.000` 时不再被当作带小数秒**：见上文“不改配置，行为也可能不同”。
- **英文示例结果页**：改正 9 节里 20 行与下方表格对不上的标题和下载链接；表和数字没有变。

## 性能：读取、解码和计算改为整批处理

0.5.0 读 BLF 时，由 python-can 把每一帧都解析成一个对象，再从中挑出要用的报文；解码、求表达式、累计统计也多是逐条进行。本版做了这些改动：

- **BLF**：程序自己解压文件、按通道和报文 ID 挑出要用的帧，只处理挑中的帧；规整的信号按 DBC 里的位置、长度、字节序、系数和偏移，对一整批报文一次取出数值。多路复用等不规整的信号仍然逐帧解码。
- **ASC 和原始报文 CSV**：只逐行解析本次要用的报文行（行为变化见上文）。
- **信号 CSV**：按行块读取。
- **计算**：积分、样本统计、逐消息计算和规则都按整批数值处理；多个读取进程的结果边读边按时间归并。
- **`inspect`**：按块统计，不再为每一帧建一个对象。

计算规则和结果格式没有改。下表各场景中，0.5.0 与本版写出的结果表逐字相同，导出的报文文件和 `inspect` 的输出也逐字相同。

### 实测

数据为同一次会话的十个真实记录文件（共 9,355,304 帧）：BLF 为原始记录，ASC 是用 CANoe 10.0.1 从这些 BLF 导出的，原始报文 CSV 是把这些 ASC 按时间合并后、每一百万帧写成一个文件得到的。机器为 Intel Core i5-9400F（6 核）、15.9 GB 内存、Windows 10，Python 3.12.10、NumPy 2.5.4。每项计整条命令从启动到结束的时间。0.5.0 与本版在同一时段先后各跑一轮，每次测量前后各做一次机器状态校准，校准超出门限的作废重测。没有另外写明时，读取进程数 BLF 和 ASC 为 4、原始报文 CSV 为 1。

|场景|0.5.0 耗时|0.6.0 耗时|
|---|---|---|
|十个 BLF 只分析（4 个信号、5 项计算）|21.2 秒|5.8 秒|
|十个 BLF 分析（2 个信号：能量积分、三项样本统计、一条持续条件规则），1 个读取进程|52.0 秒|7.3 秒|
|同上，4 个读取进程|24.0 秒|5.9 秒|
|十个 ASC 只分析（4 个信号、5 项计算）|61.6 秒（1 分 2 秒）|9.9 秒|
|十个原始报文 CSV 只分析|27.0 秒|12.3 秒|
|十个 ASC 分析并导出为 BLF|72.0 秒（1 分 12 秒）|23.4 秒|
|十个 BLF 只导出为 BLF|8.4 秒|8.5 秒|
|十个 ASC 只导出为 ASC|13.9 秒|14.1 秒|
|十个 BLF 重采样导出为 BLF（一个报文，100 毫秒网格）|14.4 秒|14.8 秒|
|用 `chronaxis can convert` 把十个 BLF 合成一个 BLF|8.0 秒|8.0 秒|
|`inspect` 十个 BLF|254.9 秒（4 分 15 秒）|6.0 秒|

各项每次只跑一轮有效测量，数值会随机器状态有几个百分点的出入。只导出、重采样导出和 `chronaxis can convert` 这几项本版没有改动，耗时与 0.5.0 相当。“十个 ASC 只导出为 ASC”一项第一轮两版相差约一成（14.1 秒与 15.5 秒），复测一轮后是表中的数字。

### 哪些计划仍然逐条处理

多数计划已经整批处理。下面这些仍然逐条处理，速度与 0.5.0 相近：多个来源联合分析；表达式里含 `where`、宿主函数或取枚举原码的函数；请求了输入追溯或完整性诊断；用了时间变换（`transforms`）；逐条贡献明细（`outputs.contributions: full`）；除“另写整个会话的信号 CSV”以外的信号导出。完整的条件见[附录：数据怎样交给计算](../Current/execution.md#integral-path-conditions)。

## 文档与 AI 指南

- 新增三章：[两份报文文件逐帧比对](../Current/frame-compare.md)、[报文解码导出CSV](../Current/frame-decode.md)、[按信号改写报文](../Current/frame-edit.md)。
- [报文文件转换](../Current/frame-convert.md)一章重写：按“想做什么”组织，每个例子都带随手册提供的数据，例子里的输出由检查工具实际运行核对。
- [事件检测规则](../Current/rules.md)一章：九种规则各配一张时间轴示意图；新增“状态跳转检测”和“规则里的时间”两节。
- [配置文件语法](../Current/configuration-language.md)新增“路径的写法”一节；[信号绑定与有效期](../Current/signals.md)新增“没有DBC：直接按字节和位取值”一节；[读取分析结果](../Current/results.md)新增“事件报告”一节；[执行设置与资源管理](../Current/execution.md)的附录改写为“数据怎样交给计算”。
- 随包 AI 指南、字段参考和 API 参考随上述变化更新，中英文一致。
- README 的“当前可以完成什么”、命令表和文档列表补上报文工具（`inspect` 与 `can convert`、`can compare`、`can decode`）。

## 已知问题

- 仍然逐条处理的计划见上文“哪些计划仍然逐条处理”。另外两处没有提速：按事件窗口导出原始报文时，分析部分仍逐条处理；写了 `dataset.domain` 时，范围之外的文件照样读完。
- `chronaxis can convert`、`can compare`、`can decode`、`validate` 和 `explain` 本版没有提速。
- 高性能积分器（`fast run`）本版没有改动，不支持位段信号和条件里的时间。
- 位段信号遇到比它所需字节更短的帧时，这一帧不更新该信号；运行结束时不会给出这样的帧有多少。信号一次都没取到值时，运行说明里有 `no data for: 信号名`。
- 改写后的校正只支持 8 位校验码和四种算法，不支持 AUTOSAR E2E 各类、16 位和 32 位 CRC。
- 解码导出一次最多写一段时间范围；要导出几段，分几次运行。
- 事件报告只用于单次运行，批量任务没有汇总的事件表；结果表选 `csv` 或 `jsonl` 交换格式时不能打开事件报告。
- `transition` 规则的保持时长只按实际时间计算；“报文掉线”只接受 `signals` 里定义的信号，不接受派生信号。
- 本版新的读取方式没有在真实的 CAN FD 日志和含错误帧的日志上测过；原始报文 CSV 只在一种列写法上测过。
- 改写、切小后写出的文件没有逐一在 CANoe 中打开核对。
- 信号另做了单位换算（`scale` 或 `offset` 不是默认值）时，不能用状态文字比较。
- `dbc_invalid` 只能逐个信号写，没有来源级的默认开关。
- 英文公开 API 页中有 15 行返回类型的句末用了中文句号，另有 17 页缺少中文页中有的返回类型行。
- 本版的全部测试在 Windows 上运行过三遍：Python 3.12、Python 3.14（各依赖取允许范围的最低版本）和 Python 3.15（各依赖取较高版本）。Python 3.13 本版没有重新测试；Linux 没有测试。

## 平台与依赖范围

与 0.5.0 相同：Python 为 `>=3.12,<3.16`。NumPy 在 Python 3.12 为 `>=1.26.3,<2.6`，在 Python 3.13 为 `>=2.1,<2.6`，在 Python 3.14 为 `>=2.3.2,<2.6`，在 Python 3.15 为 `>=2.5.2,<2.6`；python-can 为 `==4.6.1`，cantools 为 `>=39.4.3,<46`，jsonschema 为 `>=4.25.1,<4.27`。其他依赖见[安装说明](../Current/installation.md)；精确的依赖环境快照只有 Python 3.12 和 3.13 两个版本，见[约束文件说明](../../requirements/README.md)。

本版读 BLF 和解码时有一部分不再经过 python-can 和 cantools 逐帧处理（见“性能”一节）。专项测试逐帧核对了两种读法读出的帧和取值相同，在 python-can 4.6.1 与 cantools 39.4.3、45.1.2 两个版本上都运行过。

## 安装本版

在新环境中从 PyPI 安装本版，并核对自己的任务（下面以 Python 3.12 为例，3.13 至 3.15 把 `-3.12` 换成对应版本）：

```powershell
py -3.12 -m venv .venv-060
.\.venv-060\Scripts\python.exe -m pip install "chronaxis==0.6.0"
.\.venv-060\Scripts\python.exe -m pip check
.\.venv-060\Scripts\python.exe -m chronaxis guide
.\.venv-060\Scripts\python.exe -m chronaxis manual
```

升级后先对自己的配置运行 `python -m chronaxis validate 配置文件`：有信号或派生量叫 `time`、`elapsed`、`time_of_day` 的，按报错提示改名。ASC 或原始报文 CSV 需要照旧逐行检查的，在来源的 `reader` 下写 `input_check: full`。然后运行分析。

维护者：liuyaoze，work@liuyaoze.com。
