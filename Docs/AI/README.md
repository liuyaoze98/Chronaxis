# 用 AI 编写 Chronaxis 分析

[English guide](en/README.md)

从这份README开始，再按[任务索引](tasks.json)选择相关示例，只读任务需要的说明。阅读源码中的指南无需先安装Chronaxis、生成文件或导出ZIP；保留仓库目录结构即可。独立资料ZIP使用同一正文，解压时保留完整目录结构。

先向AI提供本README和[资料版本信息](../Current/documentation.json)，再按需提供示例、接口或字段说明。未另行注明的相对命令以本README所在目录为起点；已安装环境使用下方工作目录示例；配置内部的ASC、DBC路径相对配置文件所在目录。运行分析需要安装匹配版本的Chronaxis，可用 `python -c "from importlib.metadata import version; print(version('chronaxis'))"` 核对。安装包已经附带普通指南文件，`python -m chronaxis guide`只显示中文README的路径，`--language en`选择英文，不写入或解压资料。安装包同时附带完整的Markdown用户手册，`python -m chronaxis manual`显示其首页路径。源码指南同样直接阅读。资料版本与合成示例不代表私人日志已通过验证。

## 先看这一节：做法与必须遵守的规则

**做法：按顺序和用户确认。** 用户在请求里已经明确给出的内容（文件路径、DBC、信号名、条件、公式、单位、是否要结果）算作已确认，不再重复问；每一步只问还没给出、又会改变结果的内容，并把同一步的问题一次问完。

1. **确认输入文件。** 问清日志文件或目录、DBC文件的路径，以及多个日志是否同一次连续记录。只使用用户指定的文件，不要在用户电脑上搜索日志或DBC。用户请你代找时，把找到的候选列给用户选，不要自己按文件内容挑选。
2. **按DBC确认信号。** 在用户确认的DBC里按请求查候选信号：`$guide = Split-Path (python -m chronaxis guide)`，再运行 `python "$guide/lookup.py" dbc 文件.dbc --match 关键词`（可写多个`--match`，例如`Cur`、`Vol`、`SOC`、`Sta`、`充电`）。它只读DBC，列出报文ID、信号名、单位、换算、取值表（原始码、解码值和文字）、注释和周期。把候选信号整理成表请用户确认。DBC里没有、又会改变结果的事实，例如电流哪个方向是充电、状态码各表示什么、有两个SOC时用哪一个，列成问题请用户回答。条件或预设里的状态可以写码，也可以写取值表文字（例如`state == "充电中"`、`mode_value: 充电中`），不必改dtype；写文字时从查询结果原样复制，必须与取值表完全相同，大小写、空格、全角/半角和标点都算，否则检查配置会报错并给出准确写法。带引号的`"2"`按取值表文字比较，不带引号的`2`按状态码比较；取值表里码和文字不一致时两者选中的码不同，检查配置会提醒，按用户确认的含义选写法。
3. **确认计算口径。** 用一张表写出条件、表达式（含正负号）、结果单位、积分起点（`selection_origin`）、边界是否包含端点、遇到无效码或信号过期时怎么处理，请用户确认。无效码：程序默认按DBC取值表自动排除标为Invalid、Reserved、Not Available等的码（以`~`结尾的文字覆盖一段），不用写配置；`dbc`查询结果的`auto_invalid`列出每个信号会被排除的码。把它和“取值表没有标出无效码”的信号一起放进确认表，请用户对照数据规范确认：一致时不写；规范另有个别无效码时把原始码写进`invalid_raw_codes`（例如`[16383]`），规定了一段范围时写`valid_range`（例如`[-600, 600]`）；取值表标错时在该信号写`dbc_invalid: ignore`再按规范补写。不要把原始码或四舍五入的数写进`invalid_values`：那里按解码后的值精确比较，检查配置时会报错。
4. **写配置并检查。** 找任务：`python "$guide/lookup.py" task <关键词>`（如“持续”“逐报文”“批量”“导出”），没有匹配时会列出全部任务ID和用途；取任务卡：`python "$guide/lookup.py" card <任务ID>`，一次给出要先确认的事实、适用与不适用范围、完整示例配置和相关字段速查（每个字段一行：位置、类型、是否必填、默认值、可选值和说明）。照示例改写，只改本任务需要的字段，其余保持示例或默认（见下面“哪些字段可以改”）；某个字段的其他写法用 `python "$guide/lookup.py" outline <主题> --branch <写法>` 查。用 `python -m chronaxis validate 配置.yaml --format json` 检查，只改诊断指出的地方（`hint`常含可照抄的写法）；需要看依赖和预算时用 `explain`。这两条命令不读日志内容。把配置和检查结果交给用户。**用户只要配置时，到这里结束，不运行。**
5. **经同意后运行。** 用户要求得到结果，或看过配置后同意运行，才运行 `python -m chronaxis run 配置.yaml --output 结果目录`（fast用`fast run`），并且只运行一次。报错时把诊断和准备做的修改告诉用户，同意后再改、再跑。按下面的“读结果”报告。

用户已在请求中给出文件、DBC、信号和条件并要求计算结果时，第1—3步已经满足，直接做第4、5步。

**不要做的事。**

- 不要读取或扫描日志内容来决定配置：不按报文ID覆盖率挑DBC，不按信号取值或正负推断状态含义、电流方向或SOC口径，不按数据挑选或剔除文件，不读首帧时间来写`start`或`offset`。`python -m chronaxis inspect`会读日志，只在用户要求或同意后用来核对（例如确认文件里有所需报文、时间是否相连），结果如实告诉用户，不据此自行改变口径。
- 不要未经同意试跑、抽样跑或反复重跑；不要在用户的数据目录里留下中间文件或调试日志。
- 不要递归列出指南目录、整体打印`tasks.json`或直接解析`schemas/*.json`：完整校验规范很大，读起来慢，所需内容都能用`task`、`card`、`outline`、`dbc`查到。已安装指南目录中：`README.md`为本文，`workflow.md`是需求保持对照，`semantics.md`说明时间与结果语义，`examples/`是完整示例，`topics/`是专题，`api/`是Python接口说明，`tasks.json`和`fields/`是供`lookup.py`查询的索引，`schemas/`是程序使用的完整校验规范。

**哪些字段可以改。**

|类别|字段|怎么做|
|---|---|---|
|由用户决定|日志与DBC、文件范围、信号、条件、阈值、比较符、持续时长、积分起点、表达式（含正负号）、结果单位、无效码处理|按上面第1—3步确认后填写；缺少就问。|
|按用户要求才改|`time_type`、`time.timezone`|用户要求结果用日期时刻（例如北京时间）时，改为`absolute`并按用户说明写时区；否则保持默认`relative`。|
|保持默认，不要写|文件项`start`与`offset`、`file_merge`、`memory_budget_bytes`、`spool_quota_bytes`、`backend`|默认就能正确接续同一次记录的分卷；不要为“保险”“提速”或绕过报错自行添加或改大。|
|报错或用户说明后，经同意再改|`file_merge`、分卷的`offset`、日期写错的文件的`start`、预算类字段|只有validate或run的诊断给出这类建议，或用户说明文件日期有误时，把依据和拟改内容告诉用户，同意后修改。|
|不影响结果|`execution.process_count`|任务卡示例里的值可以保留；不要按数据量或机器自行改动，用户要求提速时再说明。|

**必须遵守。**

- 保留用户给出的信号、阈值、比较符（`>`与`>=`不同）、持续时长、积分起点和单位；逐项对照见[从输入到结果](workflow.md)。
- 缺少会改变结果的事实时，指出缺什么并询问，不要猜。例如DBC没有取值表时，不能根据电流正负等数据规律推断哪个状态值表示“充电”。
- 报错只修对应原因；不修改、移动或重写输入文件。

**时间与日期。**

- 默认`relative`即可处理同一次记录的多个分卷，一般不需要写`offset`或`start`：
  - BLF、MF4：读取时沿用文件头的日期时刻，多个分卷按文件头自动接上。不要给BLF、MF4分卷加`offset`，否则时间会被再平移一次，跨文件的事件会被拆成每个文件一段。
  - ASC：各分卷从自己的`date`行重新计时时，程序在运行开始按“本卷日期−首卷日期”自动补逐文件偏移；行时间接着测量开始计时时不补。不要手写`offset`，写了任何逐文件`offset`或`start`就完全按所写的执行，不再自动补。
- 默认`file_merge: merge_by_time`：所有报文按记录时间排，文件时间不改。分卷的日期只记到整秒时，交界处会交叠零点几秒，这段里两卷的报文交替出现；用户要首尾接上时，经同意写`file_merge: move_to_follow`（后一个文件整体挪到前一个后面，第一帧在前一个文件最后一帧之后1微秒）。`strict_validation`按先后读，时间回退就报错。不写时：单个文件、有ASC或MF4没有日期或几种格式混用时按先后读并写说明；多来源、批量任务内、`reader.decode_scope: all`时报错，提示写`strict_validation`或`move_to_follow`。旧取值`concatenate`、`time_order`、`auto`会报错。运行清单的`file_merge_notes`写出说明、每个文件挪了多少和英文警告（相邻文件交叠超过1秒、文件开头时刻有小数秒、往前挪或往后挪超过1秒、文件没有日期），向用户报告结果时一并说明；有警告时请用户核对文件顺序和是否属于同一次记录。不要用`start`或`offset`去补交界的差，它们会移动整份文件所有报文的时间。
- `time_type: absolute`时，ASC日期行和BLF文件头都是不带时区的当地时间，必须写`time.timezone`（如`'+08:00'`）；MF4文件头一般写了世界时间，可以不写，`inspect`的日期参照写`local time without a zone`时仍要写。结果表中的时刻是自1970年起的UTC秒数，按用户要求换算回当地时间再报告。
- 文件没有日期、或用户确认日期写错时（例如记录仪把下午写成上午），才在文件项写`start`。原帧导出自动写回原记录的日期和时间；来源带日期时不要填`capture_date`。

**读结果。**

- 运行`run`、`fast run`、`fast batch`、`batch run`时加`--format json`（不加时打印给人看的文字），先读终端返回的那一行JSON：`files`是本次全部文件的绝对路径，`preview`按表给出前20行（事件起止`start_s`/`end_s`、计算的`value`/`unit`/`status`/`reason`，计算行用`parent_id`对应事件的`event_id`）；`fast run`给`results`，`fast batch`给每个文件的`jobs[].results`和`--total`时的`totals`。只有`more`为true时才需要打开`files`中的结果表；不要再列目录查找文件。
- 引用规则的计算每个事件一行；要总量时把各行相加，并说明总量是相加得到的。
- 先看每项的“状态”和“说明”列。空值表示没有可计算的数据，不等于0；没有事件也不等于能量为0。

## 在已安装环境中直接使用

从自己的工作目录执行下列PowerShell命令。它直接读取安装目录的指南和示例，结果写到当前工作目录，不复制或修改安装资料：

```powershell
$guide = Split-Path (python -m chronaxis guide)
python "$guide/lookup.py" card CONDITION_ENERGY
python "$guide/run_analysis.py" "$guide/examples/conditional-energy.yaml" result-energy
```

下文的相对命令展示源码/独立指南目录用法；在安装环境执行时，也可像上面一样使用完整输入路径和自己的输出目录。

## 我该读哪几份文件？

第一次使用时先读[从输入到结果](workflow.md)，决定走单次计划、预设还是批量。

查询任务后，如果返回记录包含`references`，先阅读其中列出的资料；没有该字段时，直接按`example`打开完整配置，再按需查询`fields`和`api`。引用相对于本语言README所在目录；JSON地址中`#`后的部分是规范节点路径，需同时查看该节点。

先按计算含义选任务，不只匹配“能量”一词：

|用户要的结果|任务与入口|
|---|---|
|自定义分析算子|`HOST_EXTENSION`；[注册接口](../Current/public-api/ExtensionRegistry.md)及任务对应的宿主脚本。|
|聚合计算结果、配对延迟或统计事件/片段数量|`POWER_STATISTICS`；[统计与分组示例](../Current/examples/power-statistics.yaml)。|
|一维标定查表|`CALIBRATION`；[查表配置示例](../Current/examples/lookup-power.yaml)。|
|使用通用分析逐消息累计，包括需要贡献明细的任务|`MESSAGE_ENERGY`，使用通用`run`；[最小完整配置](../Current/examples/message-minimal.yaml)。|
|条件持续超过门槛后，对整个合格区间积分|`CONDITION_ENERGY`，使用通用`run`或`run_analysis.py`。|
|ASC/BLF来源中，每条目标帧用当帧全部输入计算固定周期贡献|高性能积分器（同帧逐报文累计）的`FAST_MESSAGE_ENERGY`，使用`fast validate/explain/run`。|
|上一类独立文件按同模板并行，并求可比指标的总量|`FAST_TEMPLATE_TOTAL`，使用`fast batch --total`；[完整批量配置](../Current/examples/fast/batch.yaml)。|

`run_analysis.py`运行通用分析，不会自动切换到fast。fast任务须采用各自索引中的命令；批量配置的根版本是`batch_version: 1`，其引用的分析配置另有`config_version`。

1. 从 [任务索引](tasks.json) 找中文需求，只读命中条目的范例、适用条件和相关字段。先用 BLF/ASC＋DBC 场景，MF4里的报文写法相同；已解码信号表用 CSV，测量软件录的MDF、MF4信号用`source_type: signal_mdf`，都不需要 DBC。拿到`.mf4`、`.mdf`、`.dat`文件时，先请用户运行`chronaxis inspect`，看装的是报文还是测量信号。不要把别的发布版的配置或内部函数混进来。
2. 写分析配置，使用 YAML 或 JSON，分析使用整数 `config_version: 4`。范例是完整文件；保留 ../Current/examples/data 相对位置。示例工程数值只适用于合成输入。缺真实时间基准、工程阈值、编码、单位或方向依据时，指出哪项缺失以及它会改变什么结果。
3. 写 Python，查 [公开 API 索引](../Current/public-api.json)，再读对应单个 API 文件。文件用 load_analysis_plan，已展开字典用 AnalysisPlan.from_dict。预设构建得到 PlanFragment，不能直接交给 run。批量返回时逐任务核对状态。
4. 配置加载 → 检查声明 → 查看依赖 → 运行 → 写出结果。可用命令见下方；Python方式见 [完整调用](run_analysis.py)。报告实际输入、单位、边界、质量和未验证项。计算返回不代表发布完成。

## 选择执行进程

`execution.process_count`只影响速度，不影响结果，程序默认是1。任务卡示例里写了4时可以保留；生成配置时不要按数据量或机器自行增减。用户要求提速、且输入是一个ASC、BLF或MF4报文来源的连续分卷时，可以建议在分析配置根级加入下面的块。已有 `execution` 时只合并 `process_count`，不要重复父键：

```yaml
execution:                     # 本次分析的执行方式
  process_count: 4             # 文件工作进程上限4；是否启动及数量由输入和归并方式决定
```

普通分析的工作进程读取和解码，全部计算由主进程完成并跨文件延续事件及计算；只含会话积分的计划也是这样分工（见[执行语义](semantics.md)）。高性能积分器的工作进程还计算同帧贡献。单个ASC按默认接续方式在当前进程读取，普通`explain`的`read_process_limit`为0；上限为1时，纯BLF、纯MF4按时间排在当前进程内存归并，含ASC的按时间排仍使用一个文件子进程。计划上限不等于已测PID数量。它不是所有机器上的最优值，增加进程会增加资源使用，应结合实际输入调整。

独立试验使用批量配置根级 `process_count: 4`，子计划保留 `execution.process_count: 1`，避免再建立文件进程池。CSV、内存、多来源或`decode_scope: all`的单个计划目前将进程上限设为1，在当前进程读取；独立试验可在外层批量并行，不能为了并行拆开连续会话。Python运行须放在 `if __name__ == "__main__":` 内，附带的 `run_analysis.py` 已这样处理。

## 一个从输入到结果的任务

需要具体参数时，用标准 Python 在本README所在目录查询，不用读取整份规范：

```text
python lookup.py task 持续
python lookup.py api AnalysisRunner
python lookup.py field valid_for --schema analysis
python lookup.py field source_type --schema analysis --branch can_asc
```

字段表给出原规范位置及分支。参见[高风险语义与真实诊断](semantics.md)及[完整字段参考](../Current/reference/configuration-schema.md)。条件必填、引用、时间单位和工程契约以完整规范及运行校验为准，不应把独立分片用作验证器。没有匹配项返回退出码1；先查正确的版本、名称或分支，不自动猜同义字段。

在这份资料的目录运行（Windows/Python 3.12，已安装项目默认运行依赖）：

```text
python -m chronaxis config init --list
python -m chronaxis validate ../Current/examples/conditional-energy.yaml --format json
python -m chronaxis explain ../Current/examples/conditional-energy.yaml --format json
python run_analysis.py ../Current/examples/conditional-energy.yaml result-energy
```

这个例子连续读取两卷ASC，用DBC解码状态、电流和电压，要求`state == 0x2 and current >= 10`连续严格超过60秒，再对整个合格事件积分。恰好60秒的第一段被排除；第二段跨越分卷，实际区间为[61,122)秒，结果4000×61/3600000＝0.06777777777777777kWh。默认从条件开始时刻积分，包括最初60秒；`confirmed_ns=121000000001`表示严格超过60秒的确认时刻，不是积分起点。完整配置位于任务`CONDITION_ENERGY`；预设`CHARGE`采用不同电流比较时，不能替代这个任务。

- 结果文件：结果目录可以重复使用；本次结果文件统一增加时间后缀。默认readable_csv在事件结果表`event_results_<本次时间>.csv`同一行给出精确秒起止（`Start (s)`、`End (s)`）和`energy_kwh (kWh)`，先检查每项指标的状态列`energy_kwh status`和说明列`energy_kwh note`。[查看教学示例的实际结果表](../Current/examples/results/conditional-energy-yaml/event_results.csv)。
- 找到本次文件：CLI返回的`files`直接列出本次全部文件的绝对路径；API从返回清单的manifest_path读取，再从outputs找到本次实际文件。
- HTML报告：run默认另写一份`run_report_<时间后缀>.html`（批量、转换、解码和带`--output`的比对也各有一份），给人用浏览器看：输入、规则、事件时间线、结果表和事件前后的信号曲线。读结果、核对数值仍用结果表、运行清单和`--format json`，不要解析HTML；CLI的JSON输出里它在`html_report`字段，不在`files`里。用户不要报告时加`--no-report`或写`outputs.html_report: false`；要在曲线里多画几个信号、改事件前后画多长，把`outputs.html_report`写成一段（`curves`、`extra_signals`、`pre`、`post`）。
- 交换格式：原程序交换格式须显式设置outputs.tables为csv或jsonl，才按parent_id关联原表。
- 没有事件时：CLI与清单中的`analysis_outcome`区分无观测、未知、条件未成立、时长不足和已有事件。没有事件不等于能量为0。
- 换成自己的数据：按实际DBC替换路径、ID、信号和条件；已解码信号表仍可选`CSV`任务，不应用合成阈值替用户决定生产参数。

分析命令和配置解释只证明声明和执行路径；加载按需可读 DBC 元数据、展开来源目录，不扫描业务记录。真实运行、输出和关闭完成后才报告成功。独立样例不能证明其他设备具有相同含义。

## 选择连续分析的运行方式

同一次记录的多个 ASC／BLF 分卷先按 `CONTINUOUS_FILES` 组织：一份分析配置、同一个来源，保留跨文件信号状态、事件和积分。需要持续条件、跨帧取值、事件/窗口或按实际时间积分时，使用普通分析入口；例如持续条件能量任务使用 `CONDITION_ENERGY`，不会因输入分成多个文件而改用 fast。

只有公式的全部信号输入都来自当前报文、每条报文独立产生可累计贡献，且不需要上述能力时，才选择 `FAST_CONTINUOUS_SESSION`。此时 `execution.process_count` 控制读取、解码及同帧求值的工作进程上限，`file_merge` 控制文件组织顺序；主进程按规定顺序累计，不能用每文件部分和替代。多个独立试验按各自分析能力选择普通 batch 或 fast 的 `FAST_TEMPLATE_TOTAL`，不拆开连续会话。

`fast.run` 取消时抛出 `InterruptedError`。受管理预算不是整个进程树的物理内存上限。

## 安装Chronaxis及默认运行依赖

普通安装会自动安装完整运行依赖，支持 BLF、ASC、MF4、原始报文 CSV、DBC 解码、MDF 测量信号、已解码信号 CSV 和内存任务。下面在 Windows PowerShell 中创建环境，并从 PyPI 安装与本指南对应的 0.7.0：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "chronaxis==0.7.0"
.\.venv\Scripts\python.exe -m pip check
```

已有同版 wheel 时，把安装命令中的 `"chronaxis==0.7.0"` 换成 wheel 文件的实际路径；使用同版源码时，在包含 `pyproject.toml` 的源码根目录执行 `.\.venv\Scripts\python.exe -m pip install .`。

在后续命令中用同一个 `.venv\Scripts\python.exe`；无需激活环境。Python支持3.12至3.15（3.14、3.15只在Windows上测试）；0.4.0及更早的版本只接受3.12和3.13，在3.14、3.15上安装它们时pip报 `No matching distribution found`。默认CAN依赖为 `python-can==4.6.1`、`cantools>=39.4.3,<46`、`natsort==8.4.0`，以所安装wheel的元数据为准。NumPy在Python3.12要求 `>=1.26.3,<2.6`，在Python3.13要求 `>=2.1,<2.6`，在Python3.14要求 `>=2.3.2,<2.6`，在Python3.15要求 `>=2.5.2,<2.6`；jsonschema要求 `>=4.25.1,<4.27`。源码 `requirements/` 保存四个Windows精确环境快照；允许范围不代表所有中间版本及交叉组合都经过测试。按用户指定的发布版本或wheel安装，离线安装须事先备齐依赖；不要为解决安装错误更改信号、阈值或DBC。

`dependency_missing` 表示运行环境缺少 CAN 依赖，不是信号绑定内容错误；在同一环境中按原安装方式重新安装（PyPI、本地 wheel 或源码）即可修复。即使全部信号元数据已经手填、静态校验通过，实际运行仍需要相应读取/解码依赖。
