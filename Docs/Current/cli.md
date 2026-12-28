# 命令行参考

通过终端命令加载配置、检查声明、执行分析及发布结果。分析内容写在配置文件中，输出目录和后端覆盖等选项写在对应命令后。

## 按基础并行配置运行

进入[手册的 examples 目录](installation.md#find-examples)，在该目录打开终端。下面三步使用连续分卷示例中明确设置的 `execution.process_count: 4`：

```text
python -m chronaxis validate continuous-parallel.yaml
python -m chronaxis explain continuous-parallel.yaml --format json
python -m chronaxis run continuous-parallel.yaml --output result-continuous
```

`validate`检查配置，`explain`解释执行设置，`run`才读取日志并计算。示例有两个输入文件，解释结果的 `source_execution[].file_count` 和 `read_process_limit` 均为2；配置中的4只是上限。运行后从完成摘要的 `manifest` 找本次清单和实际结果文件，积分为38J，详见[结果示例](example-results.md#continuous-parallel-yaml)。

普通 `explain` 的 `read_process_limit` 是按配置和来源推导的读取子进程上限，不是运行时已启动的数量。例如配置上限4、单个ASC时，在当前进程读取，`read_process_limit`为0；两个文件按顺序接续时为2。不写`file_merge`时，`explain`按顺序接续推导，运行时实际按时间排的，以运行为准。按时间排（`merge_by_time`）在上限为1时，纯BLF在当前进程归并，`read_process_limit`为0；含ASC的来源，或只做会话积分、由`auto`交给文件工作进程完成积分的计划，仍为1。fast的`worker_process_limit`也按其调度规则推导，在当前进程执行时为0。所有这些都是计划值，实际启动的PID只能在运行时核实。

临时改变进程数可在命令后加 `--process-count 2`，不会改写配置文件。单个CSV、内存或多来源计划使用1；独立任务使用批量根级进程数，详见[执行配置](execution.md)。

## 全部命令

|命令|参数|作用|
|---|---|---|
|`python -m chronaxis config init/convert/resolve/origins`|详见[配置工具](configuration-tools.md)和[公共定义](imports.md)|生成模板、转换格式、展开配置、按请求查看来源|
|`python -m chronaxis validate PLAN`|可选`--backend auto/reference/numpy`、`--process-count 正整数`、`--output 目录`及`--format text/json`|仅检查计划，默认易读文字；--format json供程序读取；写了`--output`时另写一份[HTML报告](html-report.md)|
|`python -m chronaxis explain PLAN`|同上|列出将使用的信号、资源上限、输入检查范围和计算实现|
|`python -m chronaxis run PLAN`|必填`--output`；可选`--work-dir`、`--backend`、`--process-count`、`--event-report`、`--no-report`和`--format text/json`|分析、发布、关闭后打印完成摘要（默认文字，json供程序读取）；默认另写一份[HTML报告](html-report.md)|
|`python -m chronaxis batch run BATCH`|必填`--output`；可选`--process-count`、`--no-report`、`--format text/json`|运行多个独立计划并写逐任务报告；默认另写批量的与各任务的[HTML报告](html-report.md)；见[批量](batch.md)|
|`python -m chronaxis fast validate PLAN`|计划路径，可选 `--process-count`|检查同帧计算和 DBC 绑定，输出 JSON|
|`python -m chronaxis fast explain PLAN`|计划路径，可选 `--process-count`|以 JSON 列出输入文件、计算定义和失败处理方式|
|`python -m chronaxis fast run PLAN`|必填 `--output`，可选 `--process-count`、`--format text/json`|将同一来源的ASC/BLF分卷作为一个会话计算并发布汇总|
|`python -m chronaxis fast batch BATCH`|必填 `--output`，可选 `--total`、`--process-count`、`--format text/json`|处理独立文件；`--total` 请求同一模板中可比计算项的总量，见[fast 批量](fast-energy.md)|
|`python -m chronaxis guide`|可选 `--language zh/en`、`--output 新文件.zip`|显示现有 README 路径；指定 output 时另存双语 ZIP|
|`python -m chronaxis manual`|可选 `--language zh/en`|显示随包 Markdown 用户手册首页路径；不写文件|
|`python -m chronaxis can convert 输入… --name 名字 --output 目录`|可选`--format asc/blf/csv/mf4`、`--merge`、`--file-merge`、`--range 段名=起点~终点`、`--id`、`--exclude-id`、`--channel`、`--channel-map`、`--time-shift`（后六个可重复）、`--process-count`、`--no-report`、`--json`；或只给一个转换配置文件|把ASC、BLF、MF4或原始报文CSV转换成ASC、BLF、MF4或报文CSV，可截取时间段、只要部分报文、把分通道录制的文件合成一个；转换配置里还可按信号改写报文（固定的值、取值表、取值文件、波形）并校正计数器与校验码（只有改写时才要DBC）；不分析；见[报文文件转换](frame-convert.md)|
|`python -m chronaxis can decode 配置 --output 目录`|可选`--process-count`、`--no-report`、`--json`；只收一个解码导出配置文件|按DBC或位段把报文解出来，全部信号写进一个CSV（每个信号一对“秒数、数值”列）或一个[MF4](mdf-files.md#mdf-decode)，写CSV时另写说明表，并写记录；不分析、不改报文；见[报文解码导出CSV](frame-decode.md)|
|`python -m chronaxis can compare A边 B边`|可选`--output`、`--differences-csv`、`--time-tolerance`、`--time-window`、`--ignore time/channel/direction`（可重复）、`--id`、`--exclude-id`、`--channel`、`--range`、`--file-merge`、`--channel-map`、`--time-shift`、`--process-count`、`--no-report`、`--json`；或只给一个比对配置文件|逐帧比较两份（或两组）ASC、BLF、MF4报文文件，列出只有一边有、内容不同、时间不同的帧及位置；不写`--output`时不写文件；两边相同返回0、有差异返回3，见[两份报文文件逐帧比对](frame-compare.md)|
|`python -m chronaxis inspect 输入…`|可选 `--dbc`（可重复）、`--output 目录`、`--format text/json`；读CSV时可选 `--encoding`、`--delimiter`|只读概览ASC、BLF、MF4报文、[MDF里的测量信号](mdf-files.md#mdf-inspect)或已解码CSV：记录的起止日期时间、各类帧与各通道的帧数、有哪些报文、DBC信号单位与取值范围；多个报文分卷时另列相邻两卷的交叠或空档；不写`--output`时不写文件，写了另写一份[HTML报告](html-report.md)；见[查看输入概览](#查看输入概览)|

`PLAN`与`BATCH`换成文件路径。任何方式安装后都可直接用`chronaxis`命令。成功返回0，取消返回130；失败时的1和2按下面的[退出码与错误位置](#退出码与错误位置)区分，不能仅凭“文件错误”判断。帮助见`python -m chronaxis --help`及各子命令`--help`。完整参数与实现见[cli](reference/chronaxis.cli.md)。

普通run、validate、explain支持`--process-count`，覆盖本次文件读取/解码进程上限；batch run的同名参数控制独立分析任务数。连续分卷用法见[连续多进程读取](continuous-files.md)。

fast run的进程数来自分析配置execution.process_count；fast batch来自批量根级process_count。两者及fast validate/explain均支持--process-count覆盖；覆盖只影响本次调用。--total 是不带值的开关，默认省略；不能产生完整总量时，报告说明原因。guide 的 --language 默认 zh，en 选择英文 README；可选 ZIP 始终包含两种语言。

|参数|数据类型|何时必填|省略时的行为|取值及含义|
|---|---|---|---|---|
|PLAN|文件路径|validate、explain、run|无|分析计划YAML或JSON路径；带空格时用引号括起来。|
|BATCH|文件路径|batch run|无|[批量YAML或JSON](batch.md)的路径，不是某一个analysis.json。|
|--format|字符串|否，validate/explain|text|text为终端文字，json为检查报告对象；不改变分析结果表格式。|
|--format|字符串|否，config resolve|终端默认yaml；文件按后缀|选择展开配置的yaml/json表示；显式值须与输出文件后缀一致。|
|--format|字符串|否，config origins|text|text为可读来源列表，json为字段来源报告；不是分析结果。|
|--format|字符串|否，inspect|text|text为可读概览（英文），json输出同样内容供程序读取。|
|--format|字符串|否，run、batch run、fast run、fast batch|text|text为给人看的结束摘要（每行一项）；json为一行JSON供程序读取，字段见[运行结束摘要](#运行结束摘要)。|
|--format|字符串|否，can convert|输入全是ASC写asc，全是BLF写blf，全是MF4写mf4|输出报文格式`asc`、`blf`、`mf4`或`csv`；几种格式混合时必须写。|
|输入…|一个或多个文件、目录或通配符|inspect|无|ASC、BLF、MDF（`.mf4`/`.mdf`/`.dat`）或已解码信号CSV（`.csv`/`.txt`），可混写。目录只取其中的ASC、BLF与`.mf4`、`.mdf`；通配符按所写扩展名取，例如`run*.asc`、`signals*.csv`；同一项展开的文件按自然序（file2在file10前）。选项写在全部输入之后。|
|--dbc|文本，可重复|否，仅inspect|不解码，只列帧统计|只写DBC路径时解码全部通道；写`通道=路径`（如`1=data/power.dbc`）只解码该通道，通道从1开始。同一通道只能指定一次。|
|--encoding|字符串|否，仅inspect读CSV|utf-8-sig|CSV文件编码，与分析配置中reader的encoding同义。|
|--delimiter|字符串|否，仅inspect读CSV|逗号|CSV字段分隔符。|
|--backend|字符串|否|使用计划中的backend|`auto`按整个计划选择；`reference`、`numpy`固定数值实现。适用于validate、explain、run，并覆盖配置中的选择。|
|--output|目录路径|run、batch run、fast run/batch、can convert、can decode必填；can compare、inspect、validate、explain可省|—|可重复使用的结果目录；每次运行创建带时间后缀的不同文件。can convert把转换后的文件直接写在这里，文件名由`--name`给出，不覆盖已有文件。can decode写数值表、说明表与记录，已有同名文件时报错。can compare写了才写比对报告，省略时只在屏幕上给结论。inspect、validate、explain写了才在这里写一份[HTML报告](html-report.md)，省略时只在屏幕上输出。|
|输入…|文件、目录或通配符|can convert|无|ASC、BLF、MF4文件（可混写），或一个转换配置文件（`.yaml`、`.yml`、`.json`）。|
|--name|字符串|can convert（不用配置文件时）|无|输出文件名，不含扩展名；`{source}`换成源文件名，`{range}`换成段名，`{piece}`换成切出的份的序号，规则见[输出文件名](frame-convert.md#convert-name)。|
|--merge|开关，不跟值|否，仅can convert|每个源文件写一个文件|合成一个文件；见[分开写出与合成一个文件](frame-convert.md#convert-merge)。|
|--file-merge|字符串|否，仅can convert|`merge_by_time`|几个源文件在时间上怎么接：`merge_by_time`按记录时间排，`strict_validation`按先后读、时间回退报错，`move_to_follow`把后一个文件挪到前一个后面；见[多个文件的时间接续](frame-convert.md#convert-file-merge)。与`--merge`无关。|
|--range|文本，可重复|否，仅can convert|转换全部报文|截取一段，写成`段名=起点~终点`（只截一段时可省`段名=`），包含起点、不含终点，按文件里记录的精确时刻判断；时间写法与12、24小时制见[截取时间段](frame-convert.md#convert-range)。|
|--id|文本，可重复|否，仅can convert|不按ID选|只写出这些报文ID：`0x1E5`（十六进制）、`485`（十进制）或范围`0x100-0x1FF`（两端都含）；规则见[按报文ID和通道筛选](frame-convert.md#convert-filter)。|
|--exclude-id|文本，可重复|否，仅can convert|不去掉任何ID|不写出这些报文ID，写法同`--id`；与`--id`同时写时先选后去。|
|--channel|整数，可重复|否，仅can convert|不按通道选|只写出这些通道的报文，通道从1起；写了`--channel-map`时按改号以后的通道。|
|--channel-map|文本，可重复|否，仅can convert|不改号|给某个文件的报文改通道号：`文件=新通道`整份改记（文件里只能有一个通道），`文件:原通道=新通道`逐个通道改；文件写文件名、路径或通配符，新通道为1至255；见[合并分通道录制的文件](frame-convert.md#convert-channels)。|
|--time-shift|文本，可重复|否，仅can convert|不挪动|把某个文件的报文时间整体挪动：`文件=时间`，时间带单位，例如`B.blf=-0.35s`；写出的时间一起挪。|
|--piece-duration|带单位的时长|否，仅can convert|不切|把输出按时长切成几份，例如`600s`；与`--piece-frames`二选一，名字里要写`{piece}`；见[把大文件切小](frame-convert.md#convert-pieces)。|
|--piece-frames|正整数|否，仅can convert|不切|把输出按帧数切成几份，例如`1000000`。|
|--json|开关，不跟值|否，can convert、can compare、can decode|打印文字摘要|结束时改为打印一行JSON供程序读取；can convert、can decode的`details`是转换记录、解码记录的全部内容，can compare另给`identical`与`counts`。|
|配置|文件路径|can decode|无|一个解码导出配置文件（`.yaml`、`.yml`、`.json`），`outputs`里写`decoded_csv`；转换命令的`--range`、`--id`等不能写在命令行，写进配置。|
|A边、B边|文件、目录或通配符|can compare|无|两边各写一个；一边有多个文件时按`--file-merge`接成一路；只给一个比对配置文件时B边省略。见[两份报文文件逐帧比对](frame-compare.md)。|
|--time-tolerance、--time-window|带单位的时长|否，仅can compare|`1us`、`1s`|两帧时间相差不超过容差算同一时刻；内容相同、时间差在时间窗以内记为时间不同；见[怎样算同一帧](frame-compare.md#compare-rules)。|
|--ignore|`time`、`channel`或`direction`，可重复|否，仅can compare|都比|不比时间（按每个报文的先后只比内容）、通道号或收发方向。|
|--differences-csv|开关，不跟值|否，仅can compare|不写|另写全部差异表`differences_<时间后缀>.csv`，要有`--output`。|
|--no-report|开关，不跟值|否；run、batch run、can convert、can decode、can compare支持|写HTML报告|这一次运行不写[HTML报告](html-report.md)，其余输出不变。batch run加上后，批量报告和各任务自己的报告都不写。|
|--work-dir|目录路径|否，仅普通run支持|自动创建本次专用工作目录|存中间数据和暂存结果；自行指定时也必须是尚不存在的路径。|
|--event-report|开关，不跟值|否，仅普通run支持|不写事件报告|这一次运行另写一份事件报告文本（次数、起止时间、持续时间、所在文件），与配置里写`outputs.event_report: true`效果相同；不改配置文件。见[事件报告](results.md#event-report)。|
|--process-count|整数|否，run/validate/explain/batch run及fast对应命令|普通分析沿用execution.process_count；批量沿用根级process_count，默认均1|正整数。普通分析限制读取/解码，fast单会话还在工作进程求单帧贡献；均不含主进程；独立批量限制分析任务进程数，不含各任务的旧CAN子进程。|
|-h / --help|开关，不跟值|否|执行命令|显示当前层级的帮助并退出，不运行分析。例如`python -m chronaxis run --help`。|

初始化、格式互转和有效配置展开使用config init/convert/resolve，参数和保护规则见[配置工具](configuration-tools.md)。

`can convert`与`can decode`收的配置写法相同，只是`outputs`里写的不同：写`can_frames`（报文文件，可含按信号改写`edits`）的是转换配置，用`can convert`运行；写`decoded_csv`（解码后的值）的是解码导出配置，用`can decode`运行。一份配置只写其中一种，用错了命令时报错并提示该用哪个命令。要看改写后的值，先`can convert`写出文件，再对它`can decode`。

## 退出码与错误位置

退出码用于判断命令是否成功；诊断内容和批量报告说明具体原因。同一种文件问题在不同入口可能返回不同的码，编写批处理脚本时须先确定所调用的命令。

|命令|返回2的常见情况|返回1的常见情况|
|---|---|---|
|普通 `validate`、`explain`、`run`|参数或配置内容错误、来源目录为空、通配符无匹配|配置或DBC文件无法读取；`run`读取日志、分析、发布或关闭失败|
|普通 `batch run`|批量配置或参数不合法；`template`／`inputs`在加载时展开或构建子计划时出现配置内容错误|批量配置或模板文件无法读取；`jobs`子配置在任务启动后校验失败，或其他已开始的子任务失败；输出、批量报告或清理失败|
|`fast validate`、`fast explain`、`fast run`|准备配置、DBC或输入清单失败，包括这些阶段的文件错误|仅 `fast run`：开始执行后的日志读取、计算或结果发布失败|
|`fast batch`|批量预检查失败、输出目录无法建立；最终批量报告写出失败且没有随异常返回可恢复报告|任务报告标记失败；或执行故障已经携带当次批量报告|
|`can convert`、`can compare`|参数或配置写错、一边有日期另一边没有而又要比时间|读写文件失败、内容不在支持的范围内；can compare发现差异时返回3（不是失败）|
|全部命令（Windows）|参数里有引号字符（带引号的路径以`\`结尾时出现），见[路径的写法](configuration-language.md#windows-paths)|—|

例如：

- 配置文件不存在，普通 `validate` 返回1，`fast validate` 返回2。缺少DBC也是这一区别。
- 配置明确写出一个不存在的 `missing.asc`，静态 `validate`／`explain` 不读取该文件，可以返回0；实际 `run` 才读取并返回1。返回0不能证明日志可以读取。
- 普通批量采用 **`jobs`** 引用分析文件时，子配置在工作进程启动后才加载。子配置引用空目录或无匹配通配符时，该任务记为失败，整批返回1，并有批量任务报告。
- 普通批量采用 **`template`／`inputs`** 时，在加载批量配置时就展开模板并构建每份子计划。例如合法模板有 `primary`、`auxiliary` 两个CSV来源，`source: primary` 指定只用 `inputs` 替换 `primary`；如果保留的 `auxiliary` 引用空目录或无匹配通配符，加载就返回2，尚未启动任务，也没有任务报告。这不限于批量 `inputs` 自身展开失败；具体加载行为见 [`load_batch_plan`](public-api/load_batch_plan.md)。
- **`fast batch`** 会在启动前检查它支持的CAN子配置；上述空目录、无匹配通配符等准备错误返回2，不启动任务、不生成任务报告。它不能采用上面的双CSV模板。
- 输出路径已经是普通文件，普通 `run`、普通 `batch run` 和 `fast run` 返回1，`fast batch` 返回2。若各子任务已经成功、最后的fast批量报告写入发生文件错误，也可能返回2，已完成任务的结果仍保留。

处理非零退出时，同时保存标准错误输出并查看已生成的任务报告。非零退出不表示已经发布的结果全部撤销；批量取消或失败也不能把未完成任务当成成功。

## 一次查看多处配置错误

先运行`chronaxis validate plan.yaml --format json`。字段可解析时会一次列出能独立确认的错误；例如backend、batch_rows和tables同时无效，可在同次报告中分别定位。每项保留可用的source、path、line、column、code、message和hint。JSON用errors数组，单错也只有一个数组元素，不再返回单独error字段。文本模式会给各错误编号。

语法损坏时先修复对应YAML/JSON；依赖的来源或信号无效时，下游检查会列在blocked_checks中，说明尚不能检查的原因，而不是猜一个值继续。修复后重新validate才能检查这些部分。有配置错误时run不会启动分析。配置补全确实需要时可读取DBC元数据；静态检查不读取业务报文内容。

run的完成摘要给出本次manifest路径，batch run给出本次report路径；结果文件自动增加时间后缀，见[结果发布](results.md#result-publication)。两者还直接列出本次文件；加`--format json`时另给各结果表的前20行，见[运行结束摘要](#运行结束摘要)。

## 查看输入概览

写分析配置前，可以先看清日志里有哪些报文、时间从哪里到哪里、DBC信号用什么单位、数值大致在什么范围，而不必逐行翻看日志或另写脚本。在[手册的 examples 目录](installation.md#find-examples)运行：

```text
python -m chronaxis inspect data/message-direction.asc --dbc data/message-direction.dbc
```

终端输出（`<examples>`代表examples目录的绝对路径）：

```text
File: <examples>\data\message-direction.asc
  ASC, 4 records: data frames 4, CAN FD 0, remote 0, error 0; extended 0
  Recorded time: 2024-01-01 00:00:00.000 ~ 00:00:03.000
  Date reference: 2024-01-01 00:00:00 (ASC date line)
  Channels: channel 1: 4 frames
  Analysis time (relative): 0 ~ 3 s; write domain and offset in the config with this time
  - channel 1 0x100 Power: 4 frames, 0 ~ 3 s, period 1000.0 ~ 1000.0 ms, DLC [3]
      Power: W, scale/offset 1/0, range 0 ~ 4000
      Direction: 1, scale/offset 1/0, range -1 ~ 1
```

逐项含义如下：

- **帧数**（第二行的`data frames`、`CAN FD`、`remote`、`error`）：数据帧（经典CAN）、CAN FD帧、远程帧、错误帧四类相加等于记录数（`records`）；扩展帧（`extended`）是ID的写法，与帧型独立，另计。
- **记录时间**（`Recorded time`）是文件里第一条、最后一条记录写的时间：有日期时写日期时间（同一天时终点只写时刻，小数最细到微秒），没有日期时写每行开头（ASC）、距文件头（BLF）或距记录开始（MF4）的秒数。[报文文件转换](frame-convert.md#convert-range)的`--range`就按这个时间写。
- **日期参照**（`Date reference`）是ASC的日期行，或BLF、MF4文件头的开始时刻；这几处常只到整秒，所以分卷的日期参照可能比上一卷的结尾还早一点，见下面的[分卷](#查看分卷交界)。文件没有日期时不写这一行。
- **各通道**（`Channels`）按通道列出帧数，错误帧也计入所在通道。
- **分析时间**（`Analysis time`）使用默认relative坐标，与配置中`dataset.domain`等时间写法相同。BLF在relative下沿用文件内时间戳，通常是从1970年起计的秒数（如1700000000），domain和offset按这个坐标填写。MF4也是从1970年起计，按日期参照后面写的时区算当地零点。
- **间隔**（`period`）是同一报文相邻两帧的最小和最大间隔。最大值明显大于最小值，说明中间有缺帧。
- **系数**（`scale/offset`）是DBC的factor/offset；**范围**（`range`）是按DBC解码后的最小值和最大值，已经乘过系数，配置中不要再乘一次。
- DBC中单位为空的信号显示为`no unit`（无单位）。这类信号写进配置时要自己声明单位，写法见[单位换算](signals.md#signal-conversion)；fast只接受单位可核实的信号。
- 日志里有、DBC里没有的报文标为`(not in the DBC)`（DBC中没有）；DBC里有、本文件没有的报文列在最后一行`messages not in this file`。载荷长度与DBC不符的帧计为`decode failed for N frames`（N帧解码失败）。不给`--dbc`时只列帧统计。
- 已解码CSV给出行数、每列非空个数和数值列的最小值、最大值，不判断哪一列是时间。原始报文CSV也只做这些列统计，不解析报文。

<a id="查看分卷交界"></a>
### 分卷：相邻两卷是交叠还是有空档

一次给两个及以上ASC、BLF、MF4报文文件（可写目录或通配符）时，最后另列一节`Volumes`（分卷）：按给出的先后列出每卷的记录起止、与上一卷是交叠还是相隔多少秒，`chronaxis run`、`chronaxis can convert`不写`file_merge`时会怎样接，以及选`file_merge: move_to_follow`时每卷要挪多少。用的是运行开始时的同一段判断，只读文件开头和结尾。在examples目录运行：

```text
python -m chronaxis inspect "fast/data/run*.asc"
```

两个文件的概况之后是：

```text
Volumes: 2 ASC/BLF files, in the given order
  1  run2.asc
     2024-01-01 00:00:00.000 ~ 00:00:00.000
  2  run10.asc (right after the previous volume)
     2024-01-01 00:00:00.000 ~ 00:00:00.000
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  With file_merge: move_to_follow the files would be moved by:
  2  run10.asc  +0.000001 s
```

这两个示例文件的日期行都是整秒`00:00:00.000`，报文都在第0秒，所以选`move_to_follow`时只把run10.asc往后挪1微秒，接在run2.asc最后一帧之后。

下面是一次真实记录（十个BLF分卷，文件不随手册提供）的节选。CANoe写的文件头开始时刻只到整秒，所以每卷开头比上一卷结尾早0.15—0.21秒（交叠），第6、7卷之间相隔0.789秒：

```text
Volumes: 10 ASC/BLF files, in the given order
   1  can_20260703155853_CS.blf
      2026-07-03 03:59:06.000 ~ 04:02:22.152401
   2  can_20260703155853_CS_2.blf (overlaps the previous volume by 0.152 s)
      2026-07-03 04:02:22.000 ~ 04:05:38.154675
   ...
   7  can_20260703155853_CS_7.blf (gap after the previous volume: 0.789 s)
      2026-07-03 04:18:43.000 ~ 04:21:59.165851
   ...
  Without file_merge, chronaxis run and can convert use merge_by_time (frames sorted by recorded time).
  With file_merge: move_to_follow the files would be moved by:
   2  can_20260703155853_CS_2.blf  +0.152403 s
   3  can_20260703155853_CS_3.blf  +0.307079 s
   ...
  10  can_20260703155853_CS_10.blf  +0.591903 s
```

不写`file_merge`时按时间排，交叠的那零点几秒里两卷的报文交替出现，在CANoe里看会觉得数值来回跳。选`move_to_follow`时每卷挪上面列出的量，交界处恢复正常的帧间隔；第7卷前面原来相隔0.789秒，挪动把空档合拢，所以它的挪动量比第6卷小。见[文件的时间如何接续](continuous-files.md#file-merge)。

两卷任一没有日期或没有报文时，写`cannot be compared with the previous volume`（与上一卷无法比较）。相邻两卷交叠超过1秒时写一条警告（多半是文件顺序写错或不属于同一次记录），运行照样按时间排。

两份文件交叠超过较短那份时长的一半时，inspect把它们当作**同时录制**（例如两台记录仪各录一路总线），不再当分卷：不写交叠警告，也不给`move_to_follow`的挪动量（照着挪会把同时发生的报文错开），改为列出两边的通道、两边都有的ID，通道相同时给出改号写法。例子见[合并分通道录制的文件](frame-convert.md#convert-channels)。

`--format json`输出同样的内容。顶层`files`数组每项对应一个文件。MDF里的测量信号有`path`、`format`（`mdf`）、`version`、`date`、`time_zone`、`recorded`和`groups`；每个组有`group`（组号）、`name`、`records`、`first_s`、`last_s`、`interval_ms`（常见的采样间隔）和`channels`，每个通道有`name`、`unit`、`type`、`choices`（有没有状态文字表）、`note`（说明）和`problem`（不能用的原因，能用时为null）。ASC、BLF、MF4报文有`path`、`format`、`date`、`first_s`、`last_s`、`recorded`（`start`、`end`为记录起止的文字，`dated`为是否有日期）、`records`、`data_frames`、`fd_frames`、`remote_frames`、`error_frames`、`extended_frames`、`channels`（每项`channel`、`frames`）和`messages`；每个报文有`channel`、`frame_id`、`extended`、`fd`、`count`、`first_s`、`last_s`、`min_interval_ms`、`max_interval_ms`、`dlc`，给了DBC时另有`dbc_message`、`signals`（`name`、`unit`、`unit_missing`、`scale`、`offset`、`choices`、`decoded`、`min`、`max`）和`decode_errors`，文件级`dbc`列出`messages_not_in_file`。CSV有`columns`（`name`、`non_empty`、`numeric`、`min`、`max`、`first`）和`rows`。读取失败的文件只有`path`和`error`。有两个及以上ASC/BLF文件时另有顶层`volumes`：`files`每项为`path`与`after_previous_s`（本卷首条减上一卷末条的秒数，负数为交叠，不能比较时为null），`move_to_follow_s`（选`move_to_follow`时本卷的平移量，第1卷为`"0"`，算不出或有同时录制的文件时为null），`file_merge`为不写`file_merge`时采用的取值（通常为`merge_by_time`，时间不能相互比较时为`strict_validation`，会报错时为null），`notes`为说明与警告，`error`为会报的错误，`move_to_follow`为`{notes, error, skipped}`（`skipped`为有同时录制的文件、不给平移量），`same_time`为同时录制的文件对，每项有`files`（两个文件名）、`overlap_s`、`channels`（两边各自的通道）、`shared_channels`、`shared_ids`和`free_channel`（建议改成的通道，通道不相同时为null）。

inspect只读、不写文件，每次调用把所给文件完整读一遍，大文件需要与一次读取相当的时间（十个各约百万帧的BLF约4.5分钟）。某个文件读取失败、或目录与通配符展不出文件时照常输出其他文件，退出码为1。

<a id="run-summary"></a>
## 运行结束摘要

run成功后终端默认打印文字，每行一项。在examples目录运行`python -m chronaxis run conditional-energy.yaml --output result-conditional-energy`，打印（`<结果目录>`代表结果目录的绝对路径）：

```text
status         completed
output folder  <结果目录>
manifest       <结果目录>\run_manifest_20261216_173358_548655.json
html report    <结果目录>\run_report_20261216_173358_548655.html
tables         events 1 row
result files   <结果目录>\event_results_20261216_173358_548655.csv
outcome        eligible: events found (1)
note           file_merge is not set and some ASC files have no date, so their times cannot be compared: the files are read in the given order (strict_validation). Write file_merge to choose another way.
               The DBC value tables of these signals mark no invalid codes, so no value is treated as invalid: state, current, voltage. If the data specification has other invalid codes, write invalid_raw_codes or valid_range.
preview        first rows of each table: add --format json, or open the result files
```

|行|内容|
|---|---|
|`status`|`completed`为分析、发布、关闭都已完成|
|`output folder`、`manifest`|结果目录与本次运行清单|
|`html report`|本次的[HTML报告](html-report.md)，用浏览器打开；加了`--no-report`或配置里关掉时没有这一行|
|`tables`|各结果表的行数|
|`result files`|本次发布的结果文件，一行一个|
|`exports`|只在有原帧或信号导出时出现：每份导出一行（类型、范围、片段号、分析时间起止），下面一行一个文件；超过20份时提示其余见导出索引文件|
|`edits`|只在原帧导出写了[按信号改写](frame-edit.md)时出现：每条改写一行说明、一行计数，值随时间变化时另写实际写入的范围与最大取整误差，最后一行说明计数器与校验码是否校正；各项含义见[摘要里的计数](frame-edit.md#edit-counts)|
|`protection`|只在打开了计数器与校验码的校正时出现：每个报文一行说明，下面两行是校正的计数与原文件的核对，见[改写后校正计数器与校验码](frame-edit.md#edit-fix)|
|`WARNING`|只在原文件里有报文的校验码多于一半与所写算法不符时出现：提示算法、字节或信号可能写错了|
|`outcome`|各规则与计算的结果状态说明|
|`note`|文件衔接方式、DBC无效码、取值表文字等说明，原样照抄。规则条件里写了[时间](expressions.md#time-conditions)时，每个时间比较一行，写出它换算到的分析时间，例如`from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis`，完整例子见[规则里的时间](rules.md#rule-time-conditions)|
|`preview`|提示结果表的前几行要加`--format json`查看或直接打开结果文件|

加`--format json`时改为打印一行JSON，给程序读。除原有的`status`、`manifest`、`row_counts`等字段外，还直接给出本次文件和结果，不必再到目录里查找、打开结果表：

|字段|内容|
|---|---|
|`files`|本次发布的全部文件的绝对路径，完成清单在最后|
|`exports`|仅在有原帧或信号导出时出现。`items`每项为导出类型`type`、范围`scope`、所属片段`segment_id`、区间`interval_s`和该次导出全部文件的绝对路径`files`；`more`为true表示超过20项，其余见导出索引文件|
|`preview`|按结果表列出前20行，只含本次计划实际保存的表：`events`、`segments`、`sequences`、`calculations`、`aggregations`、`selections`。每张表是`rows`和`more`；`more`为true表示该表超过20行，完整内容见`files`中的结果表|
|`preview_error`|只在读取预览失败时出现；结果已经完整发布，按`files`打开结果表即可，退出码仍为0|
|`frame_edits`、`frame_protection`|只在原帧导出写了按信号改写、打开了校正时出现：每条改写、每个报文一项，内容与运行清单的`run.frame_edits`、`run.frame_protection`相同|
|`time_condition_messages`|只在规则条件里写了时间时出现：每个时间比较一项，写出换算到的分析时间，最后一项说明在这些时刻上会重新判断条件；内容与文字摘要`note`里的这几行相同|

以[条件能量](conditional-energy.md)示例为例，加`--format json`时`preview`为：

```json
{"events": {"rows": [{"rule_id": "eligible",
                      "event_id": "f85d837a996d08c1902ecf5bff9fcb9f8d4a39dbaf1de44fd06d555b5fdf0953",
                      "start_s": "61", "confirmed_s": "121.000000001", "end_s": "122",
                      "status": "closed", "trigger": "condition_duration"}], "more": false},
 "calculations": {"rows": [{"calculation_id": "energy_kwh", "operation": "integral", "scope": "event",
                            "parent_id": "f85d837a996d08c1902ecf5bff9fcb9f8d4a39dbaf1de44fd06d555b5fdf0953",
                            "value": 0.06777777777777777, "unit": "kWh",
                            "status": "complete", "reason": "ok"}], "more": false}}
```

以`_s`结尾的字段是与结果表相同时间坐标下的秒数，写成文本以保持精确；计算行的`parent_id`等于所属事件的`event_id`或片段的`segment_id`，会话级计算为null。`status`与可读结果表状态列的文字相同（如complete）；`reason`是机器值（如ok），可读结果表的说明列把它写成句子，见[结果](results.md)。

其他入口的完成摘要（都是默认文字、加`--format json`为一行JSON）：

**fast run**直接列出结果数值。在examples的`fast`目录运行`python -m chronaxis fast run analysis.yaml --output result-asc`：

```text
status         completed
manifest       <结果目录>\run_manifest_20261216_173359_944656.json
result files   <结果目录>\results_20261216_173359_944656.csv
results        energy  800.0 J
```

`results`每行为计算项名、数值与单位；状态不是complete时在后面括号里写状态与原因。JSON另给`files`（结果表和清单）和`results`，`results`每项为`name`、`value`、`unit`、`status`、`reason`，与结果表是同一批数值，例如`[{"name": "energy", "value": 800.0, "unit": "J", "status": "complete", "reason": null}]`。

**fast batch**逐个任务列出状态、输入文件、结果与清单，加`--total`时另有`totals`。运行`python -m chronaxis fast batch batch.yaml --output result-batch --total`：

```text
status         completed
report         <结果目录>\batch_report_20261216_173401_374613.json
jobs           2 shown
totals         energy  1200.0 J
  job_1  completed
    input      <examples>\fast\data\run2.asc
    results    energy  800.0 J
    manifest   <结果目录>\job_1_20261216_173401_374613\output\run_manifest_20261216_173402_158840.json
  job_2  completed
    ...
```

JSON另给`jobs`和`jobs_more`。`jobs`按报告顺序列出前20个任务的`job_id`、`status`、`plan_path`、`input_identity`（模板任务的输入文件）、`manifest_path`和`error_message`，已完成任务另带该文件的`results`；加`--total`时另给`totals`。失败的任务在文字里写`error`一行。

**batch run**列出各状态的任务数与逐个任务（状态、计划、清单或错误），不带各任务数值；数值见各任务的清单。JSON另给同样字段的`jobs`和`jobs_more`。

摘要只读取本次已算好的结果和本次导出索引，不重新读取输入，也不多写文件。

## AI指南

`chronaxis guide`显示中文README的绝对路径，`chronaxis guide --language en`显示英文入口；两者不写文件。可选`--output 新文件.zip`另存完整双语副本，父目录须存在且不能覆盖现有文件。详情见[AI指南](ai-guide.md)。

`chronaxis manual`显示随包 Markdown 用户手册中文首页 `index.md` 的绝对路径，`chronaxis manual --language en`显示英文首页；两者不写文件。手册包含中英文章节、公开 API 说明和全部示例，内部模块参考链接到 GitHub 上同版本的文件。源码或可编辑安装时返回仓库 `Docs/Current` 下的首页。安装目录缺少手册时报告文件操作失败，退出码为1。
