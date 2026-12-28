# 读取分析结果

## 默认输出：直接看区间和数值

普通配置不用填写outputs。运行后先打开可读CSV（文件名、列名和状态文字都是英文，下面逐一说明）：同一事件或窗口的计算结果已经放在同一行，不必手动关联ID，也不用把纳秒换算成秒。文件是UTF-8带BOM编码，方便Windows表格软件识别规则名、信号名等可能含中文的用户名称；原始数值没有为了显示而舍入。

想先看输出长什么样，请打开[示例运行结果与解析](example-results.md)：每个完整配置都能找到运行命令、实际结果表和数值解释。本页用于查字段含义，配置文件和运行后的结果文件是两种不同结构。

例如[连续条件能量示例](conditional-energy.md)只产生一段合格区间：

| Event no. | Rule | Start (s) | End (s) | Status | Note | energy_kwh (kWh) | energy_kwh status | energy_kwh note | Statistics start (s) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | eligible | 61 | 122 | ended | | 0.06777777777777777 | complete | | 61 |

直接读作：第1段活动（`Event no.`，区间编号）从61秒开始（`Start (s)`），到122秒结束（`End (s)`），区间状态`ended`表示正常结束；能量为0.06777777777777777kWh，状态`complete`表示计算完整。区间是左闭右开[61,122)。`Note`是区间的说明，正常结束时为空。末列`Statistics start (s)`（统计开始）是指标实际从哪里开始统计，由规则的`selection_origin`决定，没有事件指标的行留空。普通整事件积分不额外显示确认时刻；独立事件、窗口、配对或其他计算有此用途时才显示`Confirmed (s)`（确认时间）。起止时间仍是实际时间，未额外计算持续时间。

| 实际请求的结果 | 默认文件 | 读法 |
|---|---|---|
| 整个会话的统计 | `session_results.csv`（会话结果） | 同会话多项统计合并一行；各项有自己的单位列`名称 (单位)`、状态列`名称 status`和说明列`名称 note`。 |
| 事件及事件内统计 | `event_results.csv`（事件结果） | 起止、规则和区间编号只出现一次，各指标横向排列。 |
| 窗口及窗口内统计 | `window_results.csv`（窗口结果） | `Window no.`是窗口编号；`Event no.`对应事件表的区间编号，多个编号表示多个父事件。 |
| 请求与响应 | `pair_results.csv`（配对结果） | `Request event no.`、`Response event no.`对应事件表的区间编号；判定时间和延迟单位都是秒。 |
| select明细 | `selection_results.csv`（选择结果） | 每次更新的值、单位、有效性及满足/未知状态。 |
| v4 结果聚合 | `aggregation_results.csv`（聚合结果） | 一行对应一个组，列出数值、单位、候选数、参与数及排除原因。文件名带本次运行的时间后缀。 |
| 明确请求贡献或输入追溯 | `contributions.csv`（贡献明细）、`input_trace.csv`（输入追溯） | 保留所需定位和原因，普通任务不产生。 |
| 明确请求事件报告 | `event_report.txt`（事件报告） | 文本文件：各规则出现的次数、起止时间、持续时间、所在文件与文件内时间。见[事件报告](#event-report)。 |
| 每次运行（默认写，可以关） | `run_report.html`（HTML报告） | 用浏览器打开的一页：输入、设置、规则、事件时间线、结果表、数据质量和事件前后的信号曲线。只给人看，程序仍读上面各表与运行清单。见[HTML报告](html-report.md)。 |

共同的数据集、对象和会话名称只在本次运行清单的presentation.common_identity保存；出现多个值时，对应身份列才加入表中。区间编号只在本次输出内有效，不能用来跨次运行关联。信号CSV、信号MF4及ASC、BLF、MF4原帧导出保持各自的数据格式，不使用这套结果表结构。

时间列用精确十进制秒，例如922.346858001，不丢纳秒精度。时间保留分析原点，既不从首个结果重新归零，也不猜测日期或时区。绝对时间坐标仍按实际数值显示，不能把没有日期的信息解释成某天的钟表时间。

每项指标分别看状态列：`complete`（完整）表示本项计算完整；`partial`（部分有效）只包含能计算的部分；`indeterminate`（无法确定）表示不能给出可用数值。空单元格不等于0。区间状态`data interrupted`（数据中断）与`still active when the data ended`（观测结束，活动尚未确认结束）是不同的情况；其余区间状态为`ended`（正常结束）、`timed out`（超时结束）和点事件的`instant`。说明列把缺失（`missing`）、过期（`expired`）、解码失败（`decode failed`）等质量位写成文字；空说明不证明输入在现实中绝对正确。

没有事件时保留空表和清单中的result_messages，例如`the condition held, but not long enough`（条件曾成立，但持续时间不满足要求）；不会补一行能量0。全局存在条件未知可以与某个已输出区间的完整计算并存。多个指标中一项缺失，不会把其他项一起标为完整或失败。

事件表在两种情况下会在原有各列**之后**多出几列，原有各列的位置不变：

|多出的列|什么时候出现|含义|
|---|---|---|
|`Jump (s)`|配置里有“结果是一段”或“检测掉线”的[跳转规则](rules.md#rule-transition)|跳转规则的行写跳转时刻；其他规则的行为空。|
|`Last update (s)`|配置里有`to_no_data`的跳转规则|掉线前最后一次更新的时刻；其他行为空。|
|`Duration (s)`、`Start file`、`Start time in file (s)`|打开了[事件报告](#event-report)|持续时间（结束减开始，点事件为空）、开始时刻所在的输入文件、它在这个文件里的时间。|

两种都没用到时，事件表与以前完全相同。按列的位置读事件表的脚本，用到这些功能后要注意末尾多了列。

<a id="v4-aggregations"></a>
## 聚合结果怎样读

[结果聚合](aggregations.md)说明配置、来源与分组。默认的聚合结果表`aggregation_results.csv`逐行提供名称、分组、数值、单位、状态、原因及候选／参与／排除数。候选数＝参与数＋定义排除数＋质量排除数；这些是行数，不是时间覆盖率。

`included_partial_count`是参与数中允许纳入的部分值数量。配对结果另有matched_count、timeout_count、insufficient_observation_count、pending_count，分别表示成功、确认超时、观测不足和未决请求。discovery_complete说明是否有足够观测确认所有候选均被识别。例如条件中断期间可能漏掉事件，此值就不能等同于“已有数值完整”。

同时看status、reason、quality。功率示例load_mean_p95为19.5W，候选2、参与2；完整实际表见[统计结果示例](example-results.md#power-statistics-yaml)。

## 为程序选择交换格式

默认格式名是readable_csv，无需手填。程序若依赖原表字段，在配置根部增加以下内容；已有outputs时在原映射内增加tables，不再写第二个outputs：

```yaml
outputs:       # 只在程序需要原交换字段时增加这段
  tables: csv  # 保留原平坦表、字段名和整数纳秒
```

可选值只有readable_csv、csv、jsonl。csv使用events.csv、calculations.csv等原表；jsonl使用对应逐行JSON（包含row_schema_version和row）。选择一种只输出一套结果，不同时生成可读和交换副本。Python的iter_events、iter_calculations等始终返回原类型化行，不受输出格式影响。

可读表由已计算的结果整理而成，不重读原始日志；整理会多花少量导出时间，结果很多时请按实际规模估计。

以下字段说明用于显式csv/jsonl与类型化API；普通可读表用上面的英文可读列。

普通计算的一行直接包含calculation_id、operation、scope、value、unit、status、reason和quality，以及数据集、实体、会话、父事件/片段和序号。可直接通过row.value等属性读取，完整字段见下表关联的结果模型。

本页未另行说明的秒数例子采用默认actual。配置intervals为fixed或dbc时，持续确认、等待到期、变化窗口和配对delay_ns使用所选周期依据；原时间坐标和信号到期仍按实际记录时间。先看[三种时间依据对照](intervals.md#timing-basis)。

| 表/API | 每行回答的问题 |
|---|---|
| calculations / iter_calculations | 某个计算项在会话、事件或片段内的值、单位、覆盖和质量如何 |
| events / iter_events | 哪条规则在何时开始、确认和结束；状态和触发原因是什么 |
| segments / iter_segments | 哪个窗口得到什么起止范围，与哪些事件有关 |
| sequences / iter_sequences | 哪个请求匹配了哪个响应，何时作出决定，延迟多少 |
| selections / iter_selections | select明确选择的样本时刻、值、类型、单位和有效状态 |
| input_trace / iter_input_trace | 明确请求详细追溯时的输入位置和记录种类 |
| contributions / iter_contributions | outputs.contributions=full时的逐消息贡献与跳过原因 |

<a id="coverage-status"></a>

计算行按实际操作返回SummaryCalculationRow或带coverage_status的SummaryCoverageCalculationRow；普通信号计算integral、duration、min_time、max_time、time_weighted_mean、sample_minimum、sample_maximum和sample_mean，以及 v4 的样本计数、方差、标准差、RMS 和样本分位数，在 minimum_coverage 大于 0 时返回 coverage_status。sufficient表示所需的观测、值有效性和条件已知范围均达到门槛；indeterminate表示不足或无法确定。这个字段不是数值覆盖率，也不会把样本统计改成时间加权统计。select明细和逐消息累计不属于这组标量结果。显式填0与省略不会因此增加coverage_status。各类完整字段均列在[摘要行模型](reference/chronaxis.results.summary.md)。公开表的相同字段在CSV和JSONL中表示同一事实。

显式csv输出带时间后缀的CSV结果表和运行清单；jsonl每行包含版本与row字段对象。清单记录本次运行和实际写出的表；可读模式的row_counts按合并后的文件行数计数。配置标识不是输入文件内容的哈希，不能据此认定两次数据相同。

<a id="result-publication"></a>

## 结果怎样发布

结果目录可以重复使用。一次输出的表、清单和请求的导出目录共用一个时间后缀，例如：

```text
results/
  session_results_20261103_091500_123456.csv
  run_report_20261103_091500_123456.html
  run_manifest_20261103_091500_123456.json
  session_results_20261103_092000_654321.csv
  run_report_20261103_092000_654321.html
  run_manifest_20261103_092000_654321.json
```

后缀使用本机时间，格式为年月日、时分秒、微秒；同刻或并发冲突时再加序号。它表示这批输出的命名时间，不改变报文时间、结果起止或能量。已有文件不会被覆盖，未请求的表和导出也不会生成。`run_report_<时间后缀>.html`是默认另写的[HTML报告](html-report.md)，加`--no-report`或在配置里写`outputs.html_report: false`就没有。

程序先完成本次临时文件并关闭，再逐项发布，最后发布完成清单。只有清单存在且状态为completed，才表示这批输出已齐全。普通失败会清理本次拥有的文件；进程被强杀或断电可能留下没有完成清单的文件，不能把它们当成已完成结果。下次运行不会扫描或删除旧结果。本页结果发布流程已在 Windows 和[安装说明](installation.md)列出的 Linux 环境验证。Linux 发布需要 `renameat2`、目标文件系统支持 `RENAME_NOREPLACE`，且移动位于同一文件系统；其他系统和文件系统的支持范围以安装说明为准。

CLI完成摘要的manifest、API返回的OutputManifest.manifest_path指向本次实际清单；从清单outputs读取本次表文件。不要拼固定run_manifest.json，也不要在同目录内随意挑一个同类CSV或“最新文件”。同一AnalysisResult在关闭前可再次write到同一目录或其他目录，无需重读输入。显式work_dir仍须为新目录，与可复用的最终结果目录不同。

本章表格中的`event_results.csv`、`session_results.csv`等是文件用途名称；实际运行均在扩展名前增加时间后缀。随手册保存的教学结果保留生成时的文件名，下载链接不代表新运行使用固定文件名。

<a id="event-report"></a>
## 事件报告：次数、持续时间与所在文件

按条件找出片段之后，常常还想一眼看到：每个条件出现了几次、每次从几秒到几秒、持续多久、出在哪个输入文件、在文件里的什么位置。事件表里有起止时间，但没有次数汇总，也不知道出自哪个文件。打开事件报告后，结果目录里多一个文本文件`event_report_<时间后缀>.txt`，把这些放在一起。

它是按需写出的。在配置里加一行：

```yaml
outputs:              # 选择额外导出的数据及格式；默认结果表由运行入口提供
  event_report: true  # 选择是否另写一份事件报告文本；true时事件表同时多三列
```

或者不改配置，只在这一次运行的命令行加`--event-report`：

```text
chronaxis run analysis.yaml --output result --event-report
```

两种写法效果相同。不打开时不生成这个文件，也不多读任何内容，结果与以前完全相同。

### 完整例子：两卷记录上的充电片段

[完整配置](examples/event-report/analysis.yaml)与两卷合成数据[part-1.asc](examples/event-report/part-1.asc)、[part-2.asc](examples/event-report/part-2.asc)及[signals.dbc](examples/event-report/signals.dbc)保存在同一目录（数据与[连续条件能量示例](conditional-energy.md)的相同）：`part-1.asc`是0到89秒，`part-2.asc`是90到123秒，两卷作为一次连续的记录。状态在0到59秒为2，60秒为0，61秒起又为2，直到122秒。

```yaml
config_version: 4                              # 声明分析配置结构版本；当前必须填写整数4
dataset:                                       # 设置本次分析名称及可选的对象、会话和时间范围
  name: charging_report                        # 命名本次分析数据集；名称写入结果身份字段
sources:                                       # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: [part-1.asc, part-2.asc]            # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
    dbc_by_channel:                            # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': signals.dbc                         # 为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串
signals:                                       # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: state                                # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                                     # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x100'                        # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: State                            # 填写DBC中的信号名称，大小写须一致
  - name: current                              # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                                     # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x100'                        # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Current                          # 填写DBC中的信号名称，大小写须一致
rules:                                         # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: charging_long                        # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: condition_duration              # 选择活动或变化识别算法；本例条件连续成立达到minimum_duration后确认活动
    condition: state == 0x2 and current >= 10  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    minimum_duration: 60s                      # 设置条件连续成立多久才确认活动；时长阈值由业务要求决定
    duration_comparison: ">"                   # 选择持续时长比较；>=包含相等边界，>为严格超过且不含相等边界
  - name: into_charging                        # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: transition                      # 选择活动或变化识别算法；本例起始状态直接变成目标状态时记一次跳转，中间经过别的值或报文中断都不算
    from_condition: state == 0x0               # 设置跳转前的起始状态；写一条真假条件，引用上方定义的信号
    to_condition: state == 0x2                 # 设置跳转后的目标状态；这条条件由假变真的那一刻是跳转时刻
outputs:                                       # 选择额外导出的数据及格式；默认结果表由运行入口提供
  event_report: true                           # 选择是否另写一份事件报告文本；true时事件表同时多三列
```

运行后实际写出的[event_report.txt](examples/event-report/results/event_report.txt)：

```text
Chronaxis event report
software  0.7.0
dataset   charging_report
times     seconds on the analysis time axis, not reset to zero
in file   time counted inside that file: the time at the start of an ASC line, or the time shown when the file is opened alone
duration  end minus start; it is not the duration calculation, which adds up only the time a condition was known to be true

Input files (source_1)
no.  file        first frame (s)  last frame (s)  date in file
1    part-1.asc  0                89              none
2    part-2.asc  90               123             none

Rules
rule           result        count  total (s)  shortest (s)  longest (s)
charging_long  events found  1      61         61            61
into_charging  events found  1

Rule definitions
charging_long  condition held; condition state == 0x2 and current >= 10; held for more than 60s; statistics start at the first true time
into_charging  strict jump from one state straight to another; from state == 0x0; to state == 0x2; minimum hold before the jump=0ns (default), minimum hold after the jump=0ns (default); result: one instant at the jump

Count by file (counted in the file where an occurrence starts, or where a transition jumps; in an overlap of two files, the earlier one)
file        charging_long  into_charging
part-1.asc  1              1
part-2.asc  0              0

Occurrences
no.  rule           start (s)  end (s)  duration (s)  status   starts in   at (s)  ends in     at (s)
1    charging_long  61         122      61            ended    part-1.asc  61      part-2.asc  122
2    into_charging  61                                instant  part-1.asc  61

Transitions (the jump of each transition rule; last update is the last frame before a signal was lost)
no.  rule           jump (s)  in file     at (s)  last update (s)  in file  at (s)
2    into_charging  61        part-1.asc  61
```

内容是英文（程序的输出一律是英文），规则名和文件名照原样。从上到下：

|这一块|内容|怎么读|
|---|---|---|
|抬头|软件版本、数据集名，以及三行说明|`times`：时间是分析时间轴上的秒数，不归零。`in file`：文件内时间，就是打开这个文件能看到的时间——ASC每行开头的秒数，BLF、MF4单独打开时时间轴上的秒数。`duration`：持续时间是结束减开始。|
|`Input files`|每个输入文件第一帧、最后一帧的时间，文件里有没有日期|本例两卷都没有日期行，所以`date in file`是`none`。|
|`Rules`|每条规则一行：结果、次数、持续时间的合计、最短、最长|没有事件的规则也有一行，次数是0，`result`写原因。点事件没有持续时间，后三格为空。|
|`Rule definitions`|每条规则的类型和条件原文|方便对照“这个名字是哪个条件”。|
|`Count by file`|行是文件，列是规则，格子里是次数|一次事件算在它**开始**的那个文件；跳转规则算在跳转时刻所在的文件。|
|`Occurrences`|每个事件一行|`no.`与事件表的`Event no.`相同。`starts in`、`at (s)`是开始时刻所在的文件和文件内时间，`ends in`、`at (s)`是结束时刻的。|
|`Transitions`|跳转规则的每次跳转一行|只在配置里有[跳转规则](rules.md#rule-transition)时才有这一块。掉线的规则另写最后一次更新的时刻和位置。|

本例的`charging_long`从61秒到122秒，开始在第一卷、结束在第二卷，是一段跨文件的片段。这两卷的行时间是接着写的，所以文件内时间就是61和122：在`part-2.asc`里搜行首为`122`的那一行，就是结束的那一帧。

打开报告时，事件表同时在原有各列之后多三列，方便在表格软件里按文件筛选、按持续时间排序：

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Duration (s),Start file,Start time in file (s)
1,charging_long,61,121.000000001,122,ended,,61,part-1.asc,61
2,into_charging,61,61,,instant,,,part-1.asc,61
```

### 几种特殊情况

|情况|报告怎么写|
|---|---|
|片段跨文件|开始、结束的文件分别写；按文件计数时算在开始的文件。|
|时刻落在两个文件时间范围的交叠里|两个文件都列出，用`+`连接，各自给出文件内时间，例如`a.blf+b.blf`、`196.04+0.04`。程序不记录是哪个文件的哪一帧触发的，不猜；按文件计数时算在排在前面的文件。|
|时刻落在两个文件之间的空档，或最后一个文件结束之后|写前一个文件，并在文件内时间后标`(after last frame)`。常见于信号过期造成的结束，和跳转规则的掉线时刻。|
|文件带日期|明细多出`clock`列，写这一刻的钟表时间（文件的日期加文件内时间），例如`2026-07-03 04:18:42.232`。|
|用了`file_merge: move_to_follow`|所在文件按挪动后的时间判断；文件内时间仍是文件自己的时间，与打开原文件看到的一致。|
|一次分析有多个来源|文件名前加来源名，如`bus:part-1.asc`。|
|来源是信号CSV、原始报文CSV或内存|不做文件定位：文件一栏写`not available for this source type`，其余内容照写。|
|没有任何事件|报告照写：规则表各行次数为0并写出原因，明细只有表头。|

### 使用限制

- 报告里的持续时间是“结束减开始”。它不是`duration`计算：`duration`只累计“条件已知为真”的时间，中间有判断不出来的时段时两者不相等。
- 事件报告只能和默认的可读结果表一起用。`outputs.tables`写了`csv`或`jsonl`时，检查配置会报错（报告里的编号取自可读事件表的`Event no.`）。
- 这一版只列事件规则的结果；窗口和[配对](sequences.md)仍看各自的结果表。不给出行号或帧序号。
- [批量任务](batch.md)里每个任务可以各自打开事件报告，各写各的；没有跨任务的总表。
- 打开后每个ASC、BLF输入文件多读一次开头和结尾。十个真实BLF文件（共约120 MiB）的一次分析，打开报告比不打开多用约0.6秒（50.5秒对51.1秒，各运行一次）。

## 缺失不是零

value为空时要结合status、reason和quality看原因。无效更新覆盖前值，过期产生未知，程序不会把缺口补成0。minimum_coverage只判断是否达到所需覆盖；partial_policy=report保留可以说明的部分结果，strict按现有规则拒绝不足覆盖的数值，不能把未观测的时段当成已知。

### 用实际输出理解partial

在[入门配置](examples/analysis.yaml)中，为power显式设置valid_for: 1s，覆盖DBC周期1s所推导的默认有效期3s，并在energy计算项设置partial_policy。需要新增的两行如下（标“新增”的行），其他内容和[0,6)秒分析范围保持不变：

```yaml
signals:                            # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: power                     # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                          # 指定来源中的原始字段；CAN填写报文ID和DBC信号名
      frame_id: '0x100'             # 选择包含信号的报文ID
      signal: Power                 # 填写DBC中的信号名称，大小写须一致
    valid_for: 1s                   # 新增：每个功率值只在1秒内有效
calculations:                       # 列出希望获得的统计或积分结果
  - name: energy                    # 为这项计算结果取唯一名称
    partial_policy: report          # 新增：数据不完整时保留已知部分；改为strict得到下表第二行
    operation: integral             # 将有效数值乘持续时间后累计
    expr: power                     # 引用前面已定义的信号
```

`sample_average`、`time_average` 两项和 `execution` 不变，片段中省略。[2,3)和[5,6)内旧功率已到期，又没有新值，因此只有4秒能计算能量：2W×1s＋4W×1s＋8W×1s＋10W×1s＝24J。

| energy的partial_policy | value | status | reason | 如何使用结果 |
|---|---|---|---|---|
| report | 24.0 | partial | partial_coverage | 24J仅代表已知4秒的能量，不能当作完整6秒的总能量。 |
| strict | 空值 | indeterminate | insufficient_coverage | 数据不足，无法按完整范围给出数值；不能把空值换成0。 |

本例两行的quality均包含STALE，表示有效期已过。应按真实采集规律核对valid_for、数据时间和遗漏记录，不能仅为消除partial就调大有效期。完整数据可以得到complete；partial表示已有可用的部分值，indeterminate表示当前策略或证据不足以给出数值。具体原因仍以相应计算项的reason为准。

## 事件与配对

事件的start_ns是活动起点，confirmed_ns是达到确认门槛的时刻，end_ns是结束时刻或空值。所有_ns字段使用整数纳秒，不代表“秒数的浮点值”。

配对行直接提供request_id、response_id、decided_ns、delay_ns和status。matched表示找到响应；no_response表示完整等待期间可判断但没有响应；indeterminate表示缺数据或观测提前结束，不能下无响应结论。没有请求就没有配对行。

<a id="quality-flags"></a>
## quality：把数字还原为质量原因

CSV/JSONL的quality是整数位标记，可以同时包含多个原因，不是严重程度分数，也不是单个错误编号。0表示没有记录这些原因，仍须看status、reason或valid；例如缺少插值右端时可以是quality=0、status=missing、reason=missing_right。

| 数值 | 名称 | 意思与排查方向 |
|---|---|---|
| 1 | MISSING | 缺少需要的观测或值；核对输入列和缺失标记。 |
| 2 | STALE | 最近值超过valid_for；核对真实更新间隔和漏帧。 |
| 4 | DECODE_ERROR | 来源解码错误；核对DBC与报文结构。 |
| 8 | NONFINITE | NaN或无穷；核对输入值。 |
| 16 | OUT_OF_RANGE | 超出允许范围或编码映射；核对范围及编码表。 |
| 32 | ESTIMATED | 估计值标志；基础信号质量策略不把它当实际有效观测。 |
| 64 | OVERFLOW | 运算超出数值范围；检查数量级和表达式。 |
| 128 | PRECISION_LOSS | 转换无法精确表示；检查整数大小和目标类型。 |
| 256 | DOMAIN_ERROR | 除零等数学值域错误；检查公式。 |

例如3=1+2，表示MISSING与STALE都出现过。不能写`quality == 1`来判断是否含缺失，否则会漏掉3；应检查`quality & 1`。Python可直接使用枚举：

```python
from chronaxis.core.types import QualityFlag
quality = QualityFlag(3)  # CSV文字须先int转换；未知位或负数会报ValueError
names = [flag.name for flag in QualityFlag if quality & flag]
print(names)             # ['MISSING', 'STALE']
```

可运行对照：[quality.yaml](examples/quality.yaml)读取合成[quality.asc](examples/data/can/quality.asc)与[teaching.dbc](examples/data/can/teaching.dbc)。0秒Power为10W，1秒解码值为-1e100，2秒恢复为10W，4秒收到不含Power的报文并结束观测。配置明确将-1e100列入invalid_values，并选择valid_for: 1s。

只有[0,1)及[2,3)有有效功率，因此energy=20J、status=partial、reason=partial_coverage。quality=18，即OUT_OF_RANGE（16）加STALE（2）：1秒的显式无效码替换了此前的有效值，产生OUT_OF_RANGE；2秒恢复的10W在3秒到期，产生STALE。程序没有补0或继续沿用无效值。在examples目录运行`chronaxis run quality.yaml --output quality-result`核对。上面的quality=3是质量位读法示意，不是本例输出。

<a id="result-status"></a>
## 各种结果的状态字段

不同表的字段集合不同，不要统一索引status/reason；先确认正在读哪种结果。下面的入口链接到实际行模型，包含完整参数与约束。

| 结果 | 判断字段与含义 | 模型 |
|---|---|---|
| 普通/逐消息汇总计算 | status=complete/partial/indeterminate：完整、部分可用、无法确定，可读结果表照写这三个词；reason说明原因。reason为partial_coverage（仅统计有效部分）或insufficient_coverage（有效数据不足）时另有coverage：有效且条件已知的时长占统计范围的比例，0—1；可读结果表的说明列写成`only the valid part counted (valid coverage 99.95%)`（仅统计有效部分，有效覆盖99.95%），csv/jsonl交换表只在出现这类行时多一列coverage，运行清单analysis_outcome.calculations.lowest_coverage给出最低一项 | [SummaryCalculationRow](reference/chronaxis.results.summary.md#api-SummaryCalculationRow) |
| 有覆盖门槛的计算 | 还含coverage_status=sufficient/indeterminate，表示门槛判定；不是数值覆盖率 | [SummaryCoverageCalculationRow](reference/chronaxis.results.summary.md#api-SummaryCoverageCalculationRow) |
| 事件 | status=point为点事件；closed正常结束；interrupted因未知中断；truncated观测结束；timeout超时。可读结果表依次写成`instant`、`ended`、`data interrupted`、`still active when the data ended`、`timed out`。trigger是触发类型，事件没有reason列 | [SummaryEventRow](reference/chronaxis.results.summary.md#api-SummaryEventRow) |
| 窗口片段 | status=complete/partial/empty；empty没有实际起止范围；没有reason列 | [SummarySegmentRow](reference/chronaxis.results.summary.md#api-SummarySegmentRow) |
| 请求响应 | status=matched/no_response/indeterminate；没有reason列，结合quality及关联事件 | [SummarySequenceRow](reference/chronaxis.results.summary.md#api-SummarySequenceRow) |
| 样本选择 | valid说明值是否有效；selection=true/unknown说明选择条件；没有status/reason列 | [SummarySelectionRow](reference/chronaxis.results.summary.md#api-SummarySelectionRow) |
| 消息贡献 | reason=contributed表示计入；missing_input缺值；condition_false方向条件不满足；evaluation_error表达式失败；nonfinite_input输入非有限；没有status列 | [SummaryContributionRow](reference/chronaxis.results.summary.md#api-SummaryContributionRow) |
| 信号插值导出 | status=observed/estimated/missing；reason如missing_right说明没有可用的右端记录 | [信号导出](signal-exports.md) |

普通时间计算的reason按下表处理，不应把所有空值都叫“缺数据”：

| reason | 含义 | 处理 |
|---|---|---|
| ok | 计算满足当前要求 | 连同单位、范围和quality读取 |
| partial_coverage | report保留已有部分 | 核对缺失范围，不能当全程总量 |
| insufficient_coverage | strict不接受不足覆盖 | 补数据或重新确认业务接受标准 |
| zero_length_window | 计算窗口长度为0 | 核对窗口起止和事件 |
| no_observation | 没有观测 | 核对输入与请求时间范围 |
| calculation_failed | 数值计算失败 | 解读quality，检查公式和数值范围 |
| empty_selection | 条件可判断但未选中数据 | 积分/时长可为0；均值等不伪造0 |
| unknown_selection | 无法判断选择条件 | 检查条件信号缺失或过期 |
| no_samples / no_valid_selected_data | 没有可参与所需运算的样本/有效数据 | 核对样本选择、类型和质量 |

<a id="result-relationships"></a>
## 用实例ID关联三张结果表

同一个hot规则可能产生很多次事件，因此rule_id=hot只是配置定义名称，不能唯一定位某次活动。关联时使用同一运行清单关联文件中的event_id/segment_id；不要按表的行顺序拼接，也不要只按sequence跨表拼接。

结果行的sequence是本次写入序号，不是跨运行稳定的业务标识，也不是原始报文序号。比较不同批大小或进程设置的结果时，按规则、窗口、计算项名称、实际时间及本次父事件关联匹配，并核对重复项数量、数值、单位、状态和质量；逐消息明细还需保留原消息顺序。不要把运行ID、生成时间或写入序号的变化当作数值差异。

以下来自[activity.yaml](examples/activity.yaml)的一次真实运行。为了表格可读，E1、S1仅是这里的显示缩写，实际字段保存下列完整字符串；使用时读取自己这次输出中的ID，不硬编码本例字符串。

- E1（event_id）：`3d7375484e46c0da41755d73629db92c3f87b98da58891b2c238c5a6517b848f`
- S1（segment_id）：`127695a43e932e2ceeb70f0319294829572ba84c9af8fb793e9b41eb40013de9`

| 表 | 配置定义名称 | 本次实例/父引用 | 业务值 |
|---|---|---|---|
| events | rule_id=hot | event_id=E1 | start=1秒，confirmed=3秒，end=6秒 |
| segments | window_id=hot_context | segment_id=S1；parent_event_ids=[E1] | [0,7)秒 |
| calculations | calculation_id=event_energy | scope=event；parent_id=E1 | 50J |
| calculations | calculation_id=context_energy | scope=segment；parent_id=S1 | 70J |

合并窗口可能对应多个事件，因此parent_event_ids是列表，不是一个事件ID。session范围的计算parent_id为None；CSV中是空单元格，JSONL中是null。Python使用如下关联步骤；放在仍然打开的AnalysisResult上下文内，仅适用于能装入内存的小型结果，完整关闭示例见[复核脚本](examples/activity_relationships.py)。

```python
events = {row.event_id: row for row in result.iter_events()}
segments = {row.segment_id: row for row in result.iter_segments()}
for row in result.iter_calculations():
    if row.scope == "event":
        event = events[row.parent_id]
        print(event.rule_id, event.start_ns, row.value, row.unit)
    elif row.scope == "segment":
        segment = segments[row.parent_id]
        parent_events = [events[event_id] for event_id in segment.parent_event_ids]
        print(segment.window_id, len(parent_events), row.value, row.unit)
    else:
        print("session", row.value, row.unit)
```

大结果应将三表按完整ID导入数据库或分批索引；不要为了关联把整份数据都list化。跨多次运行汇总时还需保留运行目录/运行身份，防止将不同运行的实例混在一起。

## 独立导出

信号CSV与CAN报文导出由outputs单独请求，实际索引路径和导出目录分别由本次 manifest 的 `exports.index_file`、`exports.directory` 给出；它们带本次运行的时间后缀。原值和插值后的估计值有各自文件；CAN原帧与重建帧不混称原始输入。导出网格不改变分析积分间隔，见[导出](exports.md)。

<a id="metadata-output"></a>
<a id="run-manifest"></a>
## 运行清单里有什么

运行清单记录本次运行的基本信息：run_id、plan_hash、backend、config_version、started_at、device_label、software_version、source_time_interpretation、parsing_policy、process_count、worker_process_count、retain_work和detailed_diagnostics，以及本次实际写出的结果文件。process_count是本次生效的文件工作进程上限，已计入命令行或Python调用的覆盖；worker_process_count是实际启动并完成工作的文件工作进程数，0表示全部在主进程内完成。有持续条件规则被计算按事件统计时，selection_origins写明各规则的统计起点（`onset`或`confirmed`）。输入身份、会话边界、限制等只在实际适用时出现；在diagnostics中开启trace或integrity时，还会写入相应的诊断信息，见[执行设置](execution.md)。

默认写了[HTML报告](html-report.md)时，清单的`outputs`最后多一项，就是报告文件；写不写报告、报告里画什么，都不改变`plan_hash`和清单的其他内容。

普通运行不需要为清单做任何设置。读取清单时，先确认某个键存在再使用，不要假定所有可选字段都有值。字段的完整定义见[RunMetadata](public-api/RunMetadata.md)。

配置里有[跳转规则](rules.md#rule-transition)时，清单另有`transition_times`：每条跳转规则一项，`jump_after_start_ns`是“跳转时刻晚于事件开始多少纳秒”（用程序读事件时，事件的`start_ns`加上它就是跳转时刻）；检测掉线的规则另有`last_update_before_jump_ns`，是“最后一次更新早于跳转时刻多少纳秒”，本次没有发生掉线时为`null`。

规则条件里写了[时间](expressions.md#time-conditions)时，清单另有`time_condition_notes`：每个时间比较一行英文，写出比较的原文和它换算到的分析时间，例如`from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis`。换算出的时刻在数据之前或之后时注明`(before the data starts)`或`(after the data ends)`；`time_of_day`写出写下的时刻在数据范围内每天出现的分析时间和次数，例如`-> 24 s on the analysis time axis (once within the data)`，几次时写`(3 times within the data)`，多于四次只写前四个并注明`(the first 4 times within the data)`；一次也没有写`does not occur within the data`，比较恒成立写`true all day, so it limits nothing`，恒不成立写`never true`。秒数与结果表的时间是同一个坐标。没有时间比较时没有这一项。完整例子见[规则里的时间](rules.md#rule-time-conditions)。

## 为什么运行成功却没有事件

命令完成只表示任务没有执行错误。CLI 的 `analysis_outcome` 和运行清单的
`run.analysis_outcome` 说明业务结果；Python 可读
`result.metadata.analysis_outcome.to_dict()`。这些信息随原有计算累计，不另扫输入。

| 规则状态 | 含义与检查方向 |
|---|---|
| `no_observation` | 没有规则所需观测；检查输入、通道、ID和信号，`unobserved_signals`列出未见到的信号 |
| `insufficient_data` | 有数据，但未知或失效区间妨碍判断；检查缺值、无效码和有效期 |
| `condition_not_met` | 有可判断的数据，条件没有成立 |
| `duration_not_met` | 条件曾成立，但没有达到所选的持续时间要求 |
| `events_found` | 已生成事件；仍需查看计算结果的状态，不能据此认为全部数据完整 |
| `no_event` | 其他规则没有形成事件，例如没有出现所需边沿 |

`event_count` 是实际事件数；`has_unknown` 表示规则处理过程中出现过未知，
它可以与已有事件并存。`calculations` 中的 `complete`、`partial`、`indeterminate`
分别计数已写出的计算行，`no_observation` 是其中无观测行的数量，不是第四类互斥状态。
概况用于定位问题，不替代各行的 `reason` 和 `quality`。

事件起止与能量通过本页前述 `event_id` / `parent_id` 关联；不在每行计算结果中
重复保存事件时间。可直接运行的例子见[条件持续超过60秒后积分](conditional-energy.md)。
