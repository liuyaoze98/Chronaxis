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

普通 `explain` 的 `read_process_limit` 是按配置和来源推导的读取子进程上限，不是运行时已启动的数量。例如配置上限4、单个ASC时，在当前进程读取，`read_process_limit`为0；两个文件按顺序接续时为2。`file_merge`为默认`auto`时，`explain`按顺序接续推导，运行时实际选中按时间归并的，以运行为准。普通`time_order`在上限为1时，纯BLF在当前进程归并，`read_process_limit`为0；含ASC的来源，或只做会话积分、由`auto`交给文件工作进程完成积分的计划，仍为1。fast的`worker_process_limit`也按其调度规则推导，在当前进程执行时为0。所有这些都是计划值，实际启动的PID只能在运行时核实。

临时改变进程数可在命令后加 `--process-count 2`，不会改写配置文件。单个CSV、内存或多来源计划使用1；独立任务使用批量根级进程数，详见[执行配置](execution.md)。

## 全部命令

|命令|参数|作用|
|---|---|---|
|`python -m chronaxis config init/convert/resolve/origins`|详见[配置工具](configuration-tools.md)和[公共定义](imports.md)|生成模板、转换格式、展开配置、按请求查看来源|
|`python -m chronaxis validate PLAN`|可选`--backend auto/reference/numpy`、`--process-count 正整数`及`--format text/json`|仅检查计划，默认易读文字；--format json供程序读取|
|`python -m chronaxis explain PLAN`|同上|列出将使用的信号、资源上限、输入检查范围和计算实现|
|`python -m chronaxis run PLAN`|必填`--output`；可选`--work-dir`、`--backend`和`--process-count`|分析、发布、关闭后打印完成摘要|
|`python -m chronaxis batch run BATCH`|必填`--output`；可选`--process-count`|运行多个独立计划并写逐任务报告；见[批量](batch.md)|
|`python -m chronaxis fast validate PLAN`|计划路径，可选 `--process-count`|检查同帧计算和 DBC 绑定，输出 JSON|
|`python -m chronaxis fast explain PLAN`|计划路径，可选 `--process-count`|以 JSON 列出输入文件、计算定义和失败处理方式|
|`python -m chronaxis fast run PLAN`|必填 `--output`，可选 `--process-count`|将同一来源的ASC/BLF分卷作为一个会话计算并发布汇总|
|`python -m chronaxis fast batch BATCH`|必填 `--output`，可选 `--total`、`--process-count`|处理独立文件；`--total` 请求同一模板中可比计算项的总量，见[fast 批量](fast-energy.md)|
|`python -m chronaxis guide`|可选 `--language zh/en`、`--output 新文件.zip`|显示现有 README 路径；指定 output 时另存双语 ZIP|
|`python -m chronaxis manual`|可选 `--language zh/en`|显示随包 Markdown 用户手册首页路径；不写文件|
|`python -m chronaxis inspect 文件…`|可选 `--dbc`（可重复）、`--format text/json`；读CSV时可选 `--encoding`、`--delimiter`|只读概览ASC/BLF或已解码CSV：有哪些报文、时间范围、DBC信号单位与取值范围；不写文件，见[查看输入概览](#查看输入概览)|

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
|--format|字符串|否，inspect|text|text为中文概览，json输出同样内容供程序读取。|
|文件…|一个或多个文件路径|inspect|无|ASC、BLF或已解码信号CSV（`.csv`/`.txt`），可混写；选项写在全部文件路径之后。|
|--dbc|文本，可重复|否，仅inspect|不解码，只列帧统计|只写DBC路径时解码全部通道；写`通道=路径`（如`1=data/power.dbc`）只解码该通道，通道从1开始。同一通道只能指定一次。|
|--encoding|字符串|否，仅inspect读CSV|utf-8-sig|CSV文件编码，与分析配置中reader的encoding同义。|
|--delimiter|字符串|否，仅inspect读CSV|逗号|CSV字段分隔符。|
|--backend|字符串|否|使用计划中的backend|`auto`按整个计划选择；`reference`、`numpy`固定数值实现。适用于validate、explain、run，并覆盖配置中的选择。|
|--output|目录路径|run、batch run、fast run/batch|必填|可重复使用的结果目录；每次运行创建带时间后缀的不同文件。|
|--work-dir|目录路径|否，仅普通run支持|自动创建本次专用工作目录|存中间数据和暂存结果；自行指定时也必须是尚不存在的路径。|
|--process-count|整数|否，run/validate/explain/batch run及fast对应命令|普通分析沿用execution.process_count；批量沿用根级process_count，默认均1|正整数。普通分析限制读取/解码，fast单会话还在工作进程求单帧贡献；均不含主进程；独立批量限制分析任务进程数，不含各任务的旧CAN子进程。|
|-h / --help|开关，不跟值|否|执行命令|显示当前层级的帮助并退出，不运行分析。例如`python -m chronaxis run --help`。|

初始化、格式互转和有效配置展开使用config init/convert/resolve，参数和保护规则见[配置工具](configuration-tools.md)。

## 退出码与错误位置

退出码用于判断命令是否成功；诊断内容和批量报告说明具体原因。同一种文件问题在不同入口可能返回不同的码，编写批处理脚本时须先确定所调用的命令。

|命令|返回2的常见情况|返回1的常见情况|
|---|---|---|
|普通 `validate`、`explain`、`run`|参数或配置内容错误、来源目录为空、通配符无匹配|配置或DBC文件无法读取；`run`读取日志、分析、发布或关闭失败|
|普通 `batch run`|批量配置或参数不合法；`template`／`inputs`在加载时展开或构建子计划时出现配置内容错误|批量配置或模板文件无法读取；`jobs`子配置在任务启动后校验失败，或其他已开始的子任务失败；输出、批量报告或清理失败|
|`fast validate`、`fast explain`、`fast run`|准备配置、DBC或输入清单失败，包括这些阶段的文件错误|仅 `fast run`：开始执行后的日志读取、计算或结果发布失败|
|`fast batch`|批量预检查失败、输出目录无法建立；最终批量报告写出失败且没有随异常返回可恢复报告|任务报告标记失败；或执行故障已经携带当次批量报告|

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

run的完成摘要返回本次manifest路径，batch run返回本次report路径；结果文件自动增加时间后缀，见[结果发布](results.md#result-publication)。两者还直接列出本次文件和前20行结果，见[运行结束摘要](#运行结束摘要)。

## 查看输入概览

写分析配置前，可以先看清日志里有哪些报文、时间从哪里到哪里、DBC信号用什么单位、数值大致在什么范围，而不必逐行翻看日志或另写脚本。在[手册的 examples 目录](installation.md#find-examples)运行：

```text
python -m chronaxis inspect data/message-direction.asc --dbc data/message-direction.dbc
```

终端输出（`<examples>`代表examples目录的绝对路径）：

```text
文件：<examples>\data\message-direction.asc
  ASC：4条记录（错误帧0，远程帧0），时间 0 ~ 3 s（relative），日期参照 2024-01-01T00:00:00
  - 通道1 0x100 Power：4帧，0 ~ 3 s，间隔 1000.0 ~ 1000.0 ms，DLC [3]
      Power：W，系数1/0，范围 0 ~ 4000
      Direction：1，系数1/0，范围 -1 ~ 1
```

逐项含义如下：

- **时间**使用默认relative坐标，与配置中`dataset.domain`等时间写法相同；日期参照是ASC的date行或BLF文件头记下的当地日期时间，没有时写“无”。BLF在relative下沿用文件内时间戳，通常是从1970年起计的秒数（如1700000000），domain和offset按这个坐标填写。
- **间隔**是同一报文相邻两帧的最小和最大间隔。最大值明显大于最小值，说明中间有缺帧。
- **系数**是DBC的factor/offset；**范围**是按DBC解码后的最小值和最大值，已经乘过系数，配置中不要再乘一次。
- DBC中单位为空的信号显示为“无单位”。这类信号写进配置时要自己声明单位，写法见[单位换算](signals.md#signal-conversion)；fast只接受单位可核实的信号。
- 日志里有、DBC里没有的报文标为“（DBC中没有）”；DBC里有、本文件没有的报文列在最后。载荷长度与DBC不符的帧计为“解码失败”。不给`--dbc`时只列帧统计。
- 已解码CSV给出行数、每列非空个数和数值列的最小值、最大值，不判断哪一列是时间。原始报文CSV也只做这些列统计，不解析报文。

`--format json`输出同样的内容。顶层`files`数组每项对应一个文件：ASC/BLF有`path`、`format`、`date`、`first_s`、`last_s`、`records`、`error_frames`、`remote_frames`和`messages`；每个报文有`channel`、`frame_id`、`extended`、`fd`、`count`、`first_s`、`last_s`、`min_interval_ms`、`max_interval_ms`、`dlc`，给了DBC时另有`dbc_message`、`signals`（`name`、`unit`、`unit_missing`、`scale`、`offset`、`choices`、`decoded`、`min`、`max`）和`decode_errors`，文件级`dbc`列出`messages_not_in_file`。CSV有`columns`（`name`、`non_empty`、`numeric`、`min`、`max`、`first`）和`rows`。读取失败的文件只有`path`和`error`。

inspect只读、不写文件，每次调用把所给文件完整读一遍，大文件需要与一次读取相当的时间。某个文件读取失败时照常输出其他文件，退出码为1。

## 运行结束摘要

run成功后终端打印一行JSON。除原有的`status`、`manifest`、`row_counts`等字段外，还直接给出本次文件和结果，不必再到目录里查找、打开结果表：

|字段|内容|
|---|---|
|`files`|本次发布的全部文件的绝对路径，完成清单在最后|
|`exports`|仅在有原帧或信号导出时出现。`items`每项为导出类型`type`、范围`scope`、所属片段`segment_id`、区间`interval_s`和该次导出全部文件的绝对路径`files`；`more`为true表示超过20项，其余见导出索引文件|
|`preview`|按结果表列出前20行，只含本次计划实际保存的表：`events`、`segments`、`sequences`、`calculations`、`aggregations`、`selections`。每张表是`rows`和`more`；`more`为true表示该表超过20行，完整内容见`files`中的结果表|
|`preview_error`|只在读取预览失败时出现；结果已经完整发布，按`files`打开结果表即可，退出码仍为0|

以[条件能量](conditional-energy.md)示例为例，`preview`为：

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

以`_s`结尾的字段是与结果表相同时间坐标下的秒数，写成文本以保持精确；计算行的`parent_id`等于所属事件的`event_id`或片段的`segment_id`，会话级计算为null。`status`和`reason`是机器值（如complete、ok），与可读结果表中的“完整”等文字一一对应，见[结果](results.md)。

其他入口的完成摘要：

- **fast run**另给`files`（结果表和清单）和`results`。`results`每项为一个计算项的`name`、`value`、`unit`、`status`、`reason`，与结果表是同一批数值。例如`message-minimal.yaml`得到`[{"name": "energy", "value": 800.0, "unit": "J", "status": "complete", "reason": null}]`。
- **fast batch**另给`jobs`和`jobs_more`。`jobs`按报告顺序列出前20个任务的`job_id`、`status`、`plan_path`、`input_identity`（模板任务的输入文件）、`manifest_path`和`error_message`，已完成任务另带该文件的`results`；加`--total`时另给`totals`。
- **batch run**另给同样字段的`jobs`和`jobs_more`，不带各任务数值；数值见各任务的`manifest_path`。

摘要只读取本次已算好的结果和本次导出索引，不重新读取输入，也不多写文件。

## AI指南

`chronaxis guide`显示中文README的绝对路径，`chronaxis guide --language en`显示英文入口；两者不写文件。可选`--output 新文件.zip`另存完整双语副本，父目录须存在且不能覆盖现有文件。详情见[AI指南](ai-guide.md)。

`chronaxis manual`显示随包 Markdown 用户手册中文首页 `index.md` 的绝对路径，`chronaxis manual --language en`显示英文首页；两者不写文件。手册包含中英文章节、公开 API 说明和全部示例，内部模块参考链接到 GitHub 上同版本的文件。源码或可编辑安装时返回仓库 `Docs/Current` 下的首页。安装目录缺少手册时报告文件操作失败，退出码为1。
