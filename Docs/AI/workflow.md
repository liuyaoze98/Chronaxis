# 从用户输入到结果

|你要做的事|采用的公开入口|结果与边界|
|---|---|---|
|接入日志|BLF/ASC/MF4＋对应DBC；测量软件录的MDF、MF4信号写source_type: signal_mdf，field写通道名，不要DBC（装的是哪一种先用chronaxis inspect看）；原始报文CSV需明确报文格式；已解码CSV按表头声明，内存输入用于可控数据|来源、时钟和实体范围属于输入契约。只在证据允许时联合多个来源。|
|构建分析|分析使用版本4的YAML/JSON；公共定义复用限一层。读取文件用 load_analysis_plan，构造字典用 AnalysisPlan.from_dict|计划检查引用、类型、单位和时钟；可按需枚举目录或读DBC元数据。原始数据中的业务含义还未验证。|
|选择计算|用已绑定名称定义条件、派生表达式、规则、窗口和 calculations；逐消息累计另走 message_calculations|真实活动与片段可单独统计；积分方法、时间间隔与质量影响结果。|
|使用业务预设|在完整计划的 presets 中声明角色和参数；Python 构建预设返回 PlanFragment|预设展开为普通声明，角色校验不替你确定工程阈值；片段不是完整计划。|
|先解释再运行|validate_analysis_plan / explain_analysis_plan；AnalysisRunner.run|解释看到依赖、时间需求和预算，并非已经读取了那么多数据。run 在真实输入上计算，返回 AnalysisResult。|
|读取或交付|在 AnalysisResult 上流式迭代，并在结束或提前退出时关游标；write 发布到可复用结果目录，每次使用统一时间文件名，最后关闭结果|关联键和质量以各结果行类型为准，空值不等于零。发布失败不能报告已交付。|
|独立批量|load_batch_plan、run_batch 或 python -m chronaxis batch run|每个子任务独立；正常返回仍要读各项状态。不是把一个有状态会话切成多任务。|
|转换报文文件|python -m chronaxis can convert（或 convert_can_files）；不写分析配置、不需要DBC|按源文件分开写出（默认）、合成一个文件、截取时间段，或用--id、--exclude-id、--channel只要部分报文；几个文件在时间上怎么接用--file-merge（默认merge_by_time，分卷交界要首尾接上时move_to_follow）；分通道录制的文件（例如两台记录仪各录一路、都记成通道1）用--merge加--channel-map B.blf=2合成一个文件，有几个通道的文件逐个写B.blf:1=3，两台记录仪的时钟差已知时用--time-shift B.blf=-0.35s，先用inspect看两份文件的通道；输出文件名由用户给（--name必填），不覆盖已有文件。输出格式用--format asc、blf、mf4或csv；没有日期的ASC写成blf、mf4时在转换配置里给文件写start。转换记录是给人看的文本；要读结果时加--json，读其中的details。要分析时仍用分析配置。按时长或帧数把输出切成几个小文件时加--piece-duration 600s或--piece-frames 1000000，--name里写{piece}；各份共用一个日期行，时间接着往下走。|
|把报文解出来写成CSV|python -m chronaxis can decode 配置 --output 目录（或 decode_can_files）；配置是转换配置的写法，outputs里写decoded_csv，命令行只收配置文件、--output、--process-count、--json|不分析、不改报文：用户只要看信号值、核对DBC、交给别的工具时用它；要按条件找时间段、积分、统计或等间隔的表时仍用分析配置（outputs.signal_csv）。最小配置只写sources（paths与dbc_by_channel）和outputs.decoded_csv.name，导出DBC里有、文件里出现过的全部报文的全部信号；messages选报文、signals挑信号（DBC里没有的量写位段，name必填），values写physical（默认）、choices或raw（表头末尾加raw），datetime: true另加日期时间列。每个信号一对seconds、数值列，行互不对齐，空格子不是0。DBC里没有的报文、没配DBC的通道、短帧、多路页不在DBC里的帧在摘要里计数，按摘要说明给用户。超过Excel上限时自动分成几个文件。用户要用测量软件看曲线时，把decoded_csv换成decoded_mf4：写成一个MF4文件，没有values、datetime选项，不写说明表。要读结果时加--json，读details。|
|按信号改写报文（固定的值，或按取值表、取值文件、波形、别的信号变化）|整个文件或某几段时间：转换配置的outputs.can_frames.edits，用python -m chronaxis can convert（或convert_can_files的edits）；满足条件时：分析配置的outputs.can_frames.edits加when: {rule}或{window}，用chronaxis run|先问清：改哪个报文的哪个信号（报文ID、DBC信号名或字节位置）、写成什么值（固定的值恰好要落在一个原始码上，越界要用raw；随时间变化时写points、table、wave或from，要问清的事见[核实事项](semantics.md)的“改写的值随时间变化”一行）、只改哪段时间或什么条件下改（条件的边界含不含；边沿类规则只改同一时刻的帧，前后几秒用窗口）、是否要校正计数器与校验码。DBC里没有校验算法：要校正时请用户给出计数器、校验码的信号名与算法（sum_xor_ff、sum、xor或crc8及其参数、参与计算的字节），不按信号名猜；写fix_counter_checksum: true与protection。运行后看摘要里原文件核对一行：多于一半不符说明算法或字节写错了，先告诉用户，不要改配置去迎合。不打开校正时提醒用户改过的帧校验码不对。几个分卷按时间排时打开校正会重排交界处的计数器，改写分卷时建议来源写file_merge: move_to_follow。要在现有数值上改时，先can decode只导出要改的信号，请用户改取值列，再用table写回；不改直接写回应全部是already had the value，可先这样核对时刻。核对改后文件用can compare（只应报被改的帧内容不同）与can decode。|
|比对两份报文文件|python -m chronaxis can compare A B（或 compare_can_files）；不写分析配置、不需要DBC|两边各写一个文件、目录或通配符（ASC、BLF、MF4可以互相比），一边多个文件时按--file-merge接成一路；默认全部内容都比、时间容差1us、时间窗1s，差异分只有A有、只有B有、内容不同、时间不同；两台记录仪比时常加--ignore direction（通道号不同再加--ignore channel），时钟差按结论下的hint写--time-shift；时间被有意改过时用--ignore time只比内容。不写--output只在屏幕上给结论；要报告写--output，要全部差异写--differences-csv；退出码0相同、3有差异；要读结果时加--json，读identical与counts。|

Python版本兼容不等于操作系统支持。实际启动受管工作进程时，Linux进程清理需要Python的pidfd接口和Linux6.9引入的进程组信号能力；发布需要libc的renameat2、文件系统支持RENAME_NOREPLACE，且移动在同一文件系统内。本轮核验环境为x86_64 Docker、WSL2内核6.18.54.1、glibc2.41、Python3.12.15及overlayfs；其他文件系统、架构、原生Linux宿主及macOS不在这一环境的覆盖范围。静态校验及不启动受管工作进程的内联计算不要求pidfd能力，独立批量任务的上限为1也可能启动工作进程。保留程序给出的能力限制；合成例值不能证明真实业务输入、性能或其他平台的结果。

先按文件关系选择执行方式：一个ASC/BLF/MF4报文来源的连续分卷用一份分析配置；独立试验用批量入口，子计划保持1。进程上限只影响速度、不影响结果：任务卡示例里的值可以保留，不要按数据量或机器自行增减；用户要求提速时，再建议连续分卷用分析配置 `execution.process_count: 4`、独立试验用批量根级 `process_count: 4`。CSV、内存、MDF测量信号、多来源和`decode_scope: all`的单个计划将上限设为1，在当前进程读取。进程上限、文件/任务数及归并方式共同决定调度，省略上限时仍为1；普通单ASC默认接续的读取子进程上限为0，不把配置1解释成启动1个工作进程。见[基础配置及Python入口保护](README.md)。

## 写配置前保留用户原意

先把用户已给出的条件对应到配置，不要求用户重新确认已有信息。以下例子来自“状态为 `0x2`、电流至少 `10A`，连续超过 `60s` 的区间内，积分电流乘电压，结果为 `kWh`”：

|需要保留的内容|配置与处理方式|
|---|---|
|信号与表达式|分别绑定 `BMS_ChrgSta`、`BMS_BatPackActCur`、`BMS_BatPackActVol`；计算电流乘电压，不换成其他测点的信号。|
|每个比较符与逻辑关系|条件为 `state == 0x2 and current >= 10`，别名分别指向上述状态和电流；保留等号、包含边界的 `>=` 和“且”。|
|连续超过60秒|使用 `condition_duration`、`minimum_duration: 60s`、`duration_comparison: ">"`。恰好60秒不合格；不能把阈值改为60.1秒，也不能只筛选每一帧而省略连续时长。|
|积分起点与结束|不设时长门槛时三项都省略（按`0s`、`>=`、`onset`）。设了门槛且规则被计算或改写报文的`when`引用时必须写`selection_origin`，省略会在校验时报错。“合格区间内”写 `selection_origin: onset`，从条件开始成立处累计到区间结束；不擅自丢掉前60秒。只有用户明确要求从持续确认之后算，才写 `confirmed`；没有说明且会影响结果时先问用户。|
|单位|按DBC或已有定义核对电流为A、电压为V，计算项输出 `kWh`；不要把J或Wh的数值直接标成kWh。|
|时间限定|“15:59:20以后”写`time >= "2026-07-03 15:59:20"`，“记录开始10分钟以后”写`elapsed >= 600`，“每天22点到6点”写`time_of_day >= "22:00" or time_of_day < "06:00"`，与信号条件用`and`连起来；保留用户说的含不含边界（“以后”是`>=`，“以前”是`<`）。只限定一条规则时写在这条规则的条件里，不改`dataset.domain`，也不用截取或修改文件时间代替。|
|状态编码与业务含义|用户按“充电”“故障”等业务状态筛选时，状态值须来自DBC取值表、编码表或用户说明；缺少时先问用户，不能根据数据规律（如电流正负、出现顺序）推断。条件里写码或取值表文字都可以；写文字须与取值表完全相同（大小写、空格、全角/半角、标点），从DBC查询结果原样复制。|
|文件关系和计时依据|连续分卷放在同一来源，状态跨文件延续；独立任务才使用批量入口。沿用已确定的实际间隔或固定/DBC周期，不用修改文件时间代替正确配置。|

别名可由配置取简短名称，但说明应给出别名对应的原信号。事实只从用户的说明、用户指定的DBC和匹配的任务示例取得，按[README的确认顺序](README.md)逐步确认还没给出、又会改变结果的内容，例如用哪个DBC、哪个信号、电流方向、状态码含义、文件是连续分卷还是独立实验；不要读日志内容来推断这些事实。支持的默认值直接采用并在必要处说明，不把每个可选字段都变成问题。

普通表达式积分不要求补充业务预设才使用的电流方向、测量位置等领域元数据。用户已指定原始电流比较和乘积时，不为了给结果命名为“充电”或“放电”而另加正负号转换；只有任务确实需要这种业务解释、且现有信息不足时才确认。

## 报错修复与核验范围

安装失败、缺依赖、路径或字段错误只修对应原因；保持上表中的信号、条件、持续门槛、积分起点和单位。不能为使程序跑通而增加方向/测点限制、`95%`覆盖率门槛、额外最小值/最大值统计，或调整有效期、阈值和计时方式。原始时间倒退等数据错误也不能自动排序、去重、过滤或重写输入；先给出真实诊断，确需处理数据时说明处理对结果的影响。

只执行本任务需要的读取、计算和交付。用户只要配置时，validate通过后交付配置，不运行；用户要求结果或同意运行后，才运行一次所需分析；用户未请求、计算也不需要的贡献明细、追溯、原帧副本、额外统计或重复扫描，不构造、不扫描、不保存、不输出。无事件或空结果按实际诊断解释，不自动放宽条件重跑。

独立核验按本次验证目标选用，不是每次普通运行的前置要求。若使用另写的脚本，说明它是否保留原始顺序、如何处理信号有效期（TTL）、无效更新、区间边界，以及核对了哪些文件、信号和输出。例如“按时间排序并一直沿用最近电压”的脚本，与“保留原序且电压过期后无效”的正式分析不等价；不能仅凭总能量相近就称整项功能已验证。核验只覆盖积分数值时，不扩称已验证事件筛选、跨文件状态和全部质量规则；有差异先定位原因，不改业务条件去迎合核验值。

## 按目标帧固定周期累计

先依据现有材料区分同一记录分卷与独立试验、每条目标消息是否有全部公式输入，以及每条应计固定时长的工程依据。高性能积分器按同帧逐报文累计；满足这些条件的ASC/BLF任务可查`FAST_MESSAGE_ENERGY`；同模板独立文件总计查`FAST_TEMPLATE_TOTAL`。只有材料不足且会影响结果时才询问。fast当前不接受原始报文CSV、多路复用报文（multiplex）或容器帧。如果业务要求用实际帧间隔积分、跨ID取前一电压、持续判定或完整贡献明细，选择通用run。

用`python -m chronaxis fast validate`核对fast配置；通用validate通过不能证明fast支持该计划。运行时加`--format json`，终端JSON直接给出数值：`fast run`的`results`、`fast batch`每个文件的`jobs[].results`（`input_identity`为该文件）及`--total`时的`totals`；本次文件路径见`files`或各任务的`manifest_path`。DBC没给单位的信号（`inspect`显示`unit_missing`）用于fast时，在signals中写`unit: '1'`和`conversion: {input_unit: '1'}`。正/负桶使用用户换算前的DBC解码值；方向为负时，入桶公式若也为负，结果保留符号。匹配报文先计算公式再判断方向，缺值、除零或溢出会使本文件失败，不能靠方向筛选跳过这些错误。

结果要逐项看：没有可累计目标时值为空，reason 区分空文件 `empty_file`、没有目标帧 `no_target_frames` 和目标全在指定范围外 `no_target_in_domain`；有有效目标但该方向桶未选中是0及`no_selected_direction`。批量总计只有显式`--total`才生成，且仅支持同模板、相同DBC及计算含义的独立文件。一个成员缺少某指标时，该指标总计为空，其他具备完整成员值的指标仍可完整汇总。失败、取消或未运行的成员不能算作完整总量；读取逐任务状态和每项总计状态，不能只看进程退出码。

同一次记录的多个ASC/BLF分卷使用`FAST_CONTINUOUS_SESSION`：一份分析配置、同一个来源，execution.process_count控制读取/解码/单帧求值进程，file_merge独立控制顺序。每文件部分和不能替代逐条会话累计；独立试验才使用FAST_TEMPLATE_TOTAL。run取消抛InterruptedError，受管理预算不等于进程树RSS。
