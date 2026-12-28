# 先决定什么能算，再生成配置

## 生成配置前先核实

生成配置前，按下表逐项向用户核实；缺少的事实列为待确认，不要自行假定，也不要读日志内容推断。确认的先后顺序（输入文件→DBC信号→计算口径→配置→经同意运行）见[README](README.md)。

|任务|必须核实|判断方法|
|---|---|---|
|确定输入|BLF/ASC/MF4 的日志、DBC、通道、报文与字段；MDF 测量信号的通道名与所在组；CSV 的真实表头和时间单位|若不同时间基准需要联合计算，提供共同起点、偏移或其他明确同步证据。不能将两文件都从0计时当作同步依据。|
|名称绑定|原始字段在输入中定位；name是分析名称；semantic_id是可选的语义标识|字段 BMS_I 绑定为 pack_current，语义标识 battery.current 时，表达式使用 pack_current > 5。不能把点号标识写成对象属性。候选不唯一时要求指定。|
|没有DBC，或报文不在DBC里|报文ID与通道；取值的字节位置、字节序、有无符号；换算（factor、offset）与单位；更新周期或有效期；同一报文ID上是否有几种内容|在field里用bits代替signal，各键的含义见[信号字段规范](../Schema/analysis.schema.json#/properties/signals)里bits一项。位置优先按字节写（byte、byte_count，字节从0数）；一个字节里的一位或几位写byte加bit（最低位是0，几位时加bit_count）；从DBC或信号矩阵抄来的起始位用start_bit、bit_count。byte_order写big_endian（高字节在前，这时start_bit是最高位）或little_endian（低字节在前，start_bit是最低位），按位写或多于1个字节时必填。另有signed（默认false）、factor（默认1）、offset（默认0），物理值＝原始值×factor＋offset。位段信号没有DBC周期，valid_for与period至少写一个；没有取值表，无效码和状态文字要用户给出。同一报文ID有几种内容时用only_if限定字节取值，字节序号加引号。字节位置、字节序、换算一项都不能猜；写完让用户对照explain里该信号的版式行核对。来源的信号全是这种写法时不写dbc_by_channel，通道写在信号上。chronaxis fast不读这种信号。|
|Windows路径|配置里的路径怎样写|YAML里路径不加引号或用单引号（含` #`时用单引号），不要放进双引号（双引号里`\n`、`\t`、`\U`等是转义）；JSON里`\`写成`\\`或用`/`。相对路径以配置文件所在目录为准。命令行里带空格的路径加双引号，引号里不以`\`结尾。|
|单位与方向|已有DBC换算、输入/目标单位；需要解释充放电时才核实方向和测点|版本4省略scale和offset时，根据输入/目标单位自动换算：DBC给出2000 mA、配置unit: A，得到2 A。显式填写任一系数时不再自动叠加换算。sign_convention只说明方向，不改变值；同单位scale=-1不能作为通用翻转。|
|状态编码|明确每个码对应的业务状态|编码2是否充电要看设备定义。用户已给编码比较时保留数值类型，直接写state == 0x2；只有需要真假或文字状态时才用布尔/枚举映射，未知映射码不按非零为真。没有资料时列出缺项，不给可投用的充电判断。|
|有效期|valid_for为正时长。显式值优先；否则取本信号period的3倍，适用时可待运行取得DBC报文周期；没有依据则不能猜。显式null不等于省略。|0秒更新、period=100ms，0.299秒可沿用，0.300秒起未知。若0.2秒已收到无效更新，则从0.2秒未知。有效期不决定采样率，不产生记录。|
|条件与统计|明确请求区间、观测范围、选择集合、partial_policy|充分观测且全程已知为假时条件积分可为0；空选择的最小/最大/均值为空。无观测或全未知不能报正常0；部分数值须连同status、reason、quality解释。|
|事件与片段|两段真实活动可合并为一个片段，间隙不因此成为活动|同一运行的segments.parent_event_ids可对应多个events.event_id。计算按scope和parent_id关联，不能按行号或只按规则名称拼接。|
|要找“从状态A直接变成状态B”|起始、目标状态各是什么条件；中间经过别的值算不算；跳转前后是否要求保持多久；是否要找报文掉线或恢复|只要“变成B”、不管之前是什么，用rising_edge。要求上一刻正好是A、这一刻正好是B时用rule_type: transition，写from_condition与to_condition，各键见[规则字段规范](../Schema/analysis.schema.json#/properties/rules)里transition一项。中间出现别的值、信号过期或取值无效都不算跳转。from_minimum_duration、to_minimum_duration是跳转前后至少保持的时长：都不写时结果是一个时刻；写了任意一个，结果是一段“跳转时刻减前者”到“跳转时刻加后者”，事件表的Jump (s)列给出跳转时刻。找掉线把to_condition换成to_no_data: 信号名，找恢复把from_condition换成from_no_data: 信号名（只能填signals里定义的信号）；掉线时刻是“最后一次更新加有效期”，Last update (s)列给出最后一次更新。保持时长只按实际时间计：intervals的默认值不是actual时，在这条规则上写interval: {mode: actual}。|
|要各条件出现的次数、持续时间、所在文件|是否要汇成一份文本；输入是不是ASC、BLF或MF4报文文件|在outputs里写event_report: true，或运行时加--event-report。结果目录多一个event_report_<时间后缀>.txt：每条规则的次数与持续时间的合计、最短、最长，每个事件的起止时间、所在文件与文件内时间；事件表同时多Duration (s)、Start file、Start time in file (s)三列。字段见[输出字段规范](../Schema/analysis.schema.json#/properties/outputs)。只能与默认的可读结果表一起用（tables不能是csv或jsonl）；信号CSV、MDF测量信号、原始报文CSV与内存来源没有文件定位。报告里的持续时间是结束减开始，不替代duration计算。用户要次数或所在文件时用它，不要另写脚本去数事件表的行。|
|要一页能直接看的报告，或事件前后的信号曲线|默认就有，不用配置。用户是否还想看规则条件之外的信号、事件前后各看多久；是否不要报告|run默认写run_report_<时间后缀>.html，每条规则最前面的50个事件各有一张曲线图，画规则条件里用到的信号。多画信号写outputs.html_report.extra_signals（只能是signals里定义的信号，派生量不行），前后时长写pre、post（默认各5s），不画曲线写curves: false，整份不要写html_report: false或运行时加--no-report。字段见[输出字段规范](../Schema/analysis.schema.json#/properties/outputs)。HTML只给人看，数值以结果表为准，不要从HTML里取数。|
|要只看某段时间：某时刻以后、记录开始多少秒以后、每天某段时刻|用户说的时刻指哪个来源的哪份记录；是“以后”“以前”还是一段，边界含不含；是否跨零点；记录仪的时钟有没有已知偏差|在规则条件里写时间比较，用and、or、not与信号条件组合，各键见[规则字段规范](../Schema/analysis.schema.json#/properties/rules)。`time`与引号里的日期时间或`"文件名@秒数"`比较，写法与`can convert --range`相同，ASC、BLF、MF4不写时区；`elapsed`与不带引号的秒数比较，零点是第一个文件的ASC日期行，或BLF、MF4文件头（信号表、内存来源是第一条记录），别的单位写`quantity(10, "min")`；`time_of_day`与`"时:分"`或`"时:分:秒"`比较，每天重复，跨零点写成`time_of_day >= "22:00" or time_of_day < "06:00"`。只用`<`、`<=`、`>`、`>=`，“以后”是`>=`，“以前”是`<`；不能写`==`，不做运算，不与信号比较，常量必须是字面量。不能写在derived和calculations里，计算项用`scope: {rule: 规则名}`取这条规则的活动。信号表与内存来源：绝对时间（time.time_type: absolute）时time写带日期的日期时间，常量带时区或按来源的time.timezone（两者都没有会报错），time_of_day要来源写固定时区（UTC或±HH:MM）；相对时间只能用elapsed。条件里的信号来自几个来源，或条件里只有时间而配置有几个来源时，在规则上写time_source。只限定一条规则时不要改dataset.domain（它截整个分析）。比较的是文件里记录的时间，不是真实时刻：时钟偏差不明时先问，不猜。运行后对照摘要note（或运行清单time_condition_notes）里换算到的分析时间核对。chronaxis fast不收规则。|
|要把报文解出来看信号值|要哪些报文或信号；DBC里没有的量的字节位置、字节序、换算；要物理值、取值表文字还是原始码；要不要日期时间列|用chronaxis can decode与解码导出配置（转换配置的写法，outputs里写decoded_csv；它不是分析配置，分析字段规范里没有这一项），各字段见用户手册“报文解码导出CSV”一章。数值按十进制精确写（401.2），与分析outputs.signal_csv写出的浮点文字可差在最后一位，对照时按数值比。最后一帧照写，短帧里有的信号照取，多路页不在DBC里时选择信号照写、分支信号没有值；分析里这几种情形不同，不能把两份结果的行数差当成丢数据。bits的byte_count超过8（最多64）时写成一串字节。导出的表可以改好以后写回报文，见下面“改写的值随时间变化”一行。|
|要改写报文里的信号值|改哪个信号、写什么值、哪段时间或什么条件；要不要让计数器、校验码仍然正确；校验算法与参与计算的字节|改写写在outputs.can_frames.edits，字段见[输出字段规范](../Schema/analysis.schema.json#/properties/outputs)。value按十进制精确换成原始码，不能恰好表示时报错并给出最近的两个值；超出DBC范围报错，确要越界用raw。只改这个信号的位，其余位、帧数、时间都不变。转换配置用ranges限定时间、不收when；分析配置用when: {rule}（活动[开始, 结束)，起点按规则的selection_origin；规则设了门槛时必须写，不设门槛时两种起点相同、可省略）或{window}（片段，不随selection_origin变）、不收ranges，条件按原文件的值算。时刻型事件只改恰在那一刻的帧，摘要会提醒。校正：fix_counter_checksum: true必须写protection，校验码只支持单独占满一个字节的8位信号；只在内容变化的帧上重算校验码；计数器在每个输出文件里从第一帧原值逐帧加1，接不上处以后的帧都改。打开校正又改计数器或校验码本身报错；改写的报文没写在protection里不报错，摘要注明未校正。不能与resampling同写。时间段的边界按文件里记录的精确时刻判断，包含起点、不含终点。|
|改写的值随时间变化|曲线的几个时刻与值，点之间保持、连直线还是平滑；时刻从哪一刻算起；有没有现成的表；替换原值，还是在原值上加、乘；表里的数是物理值还是原始码|每条改写只写一种取值来源：value、raw、points（[[时刻, 值], …]）、table（与can decode写出的表同版式的CSV）、wave（sine、pulse、saw、exp、noise）、from（只在分析配置里，写signals或derived的名字）。connect省略时保持上一个点的值，linear、smooth要明写。表的时间以外默认不改；保持方式下最后一个点只在自己那一刻起作用，要让它一直保持须写outside: hold，这一处最容易漏。时刻默认从写出文件的日期行算起，与can decode导出的seconds一列相同；原始报文CSV只有钟表时刻时0秒是当天0点。不确定时先用can decode导出看seconds，不要猜。origin: range（转换配置，配ranges）、origin: activity（分析配置，配when）改为从每段、每次活动的开始算0。值写null表示从这一刻起不改。apply: add、multiply在原值上加、乘，同一信号的几条改写依次作用。can decode写了values: raw的表，数值列的表头末尾有raw，写回时按表头当原始码读，不用再写values，也不要改掉表头。表里是原始码而表头末尾没有raw（0.6.0导出的旧表）时，必须在改写里写values: raw；漏写不报错，码会被当成物理值，写回后必须核对摘要的values written。from取分析里这一刻的值，没有有效值的帧不改，来源的最后一条记录以后没有值；两边单位已知时自动换算，真假值先用where写成数。算出的值越界时默认整次失败，用户同意后才写overflow: clamp。改写不增加帧：表里的点比报文密时摘要写unused points，如实告诉用户，不要改成别的写法凑。例子见任务索引的EDIT_FRAMES。|
|时序与输出|批大小仅影响执行分块；未知响应与可判定超时不同。实际时间积分与逐消息累计不同。|核对explain中的依赖、间隔、输出单位和实际请求范围。coverage_status仅在相应结果类型和门槛时出现，不是数值覆盖率；不要虚构coverage。|
|业务预设|例如充电的mode/current及请求能量时的voltage；电流方向、单位和位置须满足预设契约|缺项或两个合格候选不自动选第一项；显式角色绑定仍须通过契约。范例的工程阈值和编码不能套给另一车型。|


## 输出目录与设备标签

生成分析或信号/CAN导出配置时，不要求用户提供设备标签。`metadata.device_label`可省略，默认为`pending`；用户需要记录时，使用其提供的非空文本，例如`lab-pc`或`试验台一号`，不猜成`home`或`work`。明确填写空值、全空白或非字符串属于配置错误。已有结果目录可以复用，原文件保留；显式工作目录仍须新建。输入与输出目录由用户指定，不按目录名称施加额外限制。

## 同刻更新与结果比较

- 同一时刻的更新：普通信号的相同值、类型、有效性、质量和枚举原码可以合并；有冲突时默认same_time_policy: error拒绝，last_by_sequence选择最大来源序号，不按进程到达顺序。逐消息累计仍保留每条消息贡献。
- 路径顺序：显式路径条目保持顺序，目录/通配符只在各自条目内自然排序。
- validate的范围：validate不扫描业务记录；通过不保证实际坏行、时间顺序或资源问题不会在run出现。
- 跨运行比较：按业务对象、实际时间和父关联比较结果，并保留重复项数量，不能按写入sequence充当稳定业务ID。
- 单位显示：可用W/s、1/W和1/J；mA尺度、温度角色和N*m量种保持，不能只改单位标签代替换算。
- 已登记的车用单位（单位表v4.3）：km、cm、mm、min、h、mAh、kJ、MJ、MWh、mW、MW、kV、kA、MPa、kN、Nm（力矩，不能当J）、L、mL；km/h等组合按乘除解析。车速km/h的积分写unit: km即得里程，不要自己乘1/3600。
- fast时长参数写actual：每条目标报文计到下一条目标报文的实际间隔，最多到信号有效期（valid_for/period，否则DBC周期×3），超出部分不计入并标部分有效；表达式须对该参数线性；普通分析不接受，按实际时间积分用calculations的integral。

## 同一会话的连续分卷

同一次充电的多个ASC/BLF/MF4放在同一sources来源，不要拆成多个batch jobs再相加。参见[完整可运行指南](../Current/continuous-files.md)。

- 进程数：execution.process_count为正整数，设置文件工作进程上限，默认1，基础示例保留4。命令行`run`、`validate`、`explain`用`--process-count`覆盖；Python中写在方法上，只能按名称传入：`AnalysisRunner().run(plan, process_count=4)`，`validate`和`explain`同理。`AnalysisRunner(...)`构造函数只接受`backend`和`extensions`，不能把process_count写进去。主进程保留跨文件分析状态并完成全部计算，工作进程只读取和解码（见[计算实现的选择](#backend-choice)）。
- 文件接续：file_merge取merge_by_time（默认）、strict_validation或move_to_follow。merge_by_time在各文件内部所需时间有序且时钟可比较时按记录时间稳定归并，不平移、不去重；strict_validation按paths先后读，后一个文件开头比前一个结尾早就报错；move_to_follow按先后把后一个文件整体平移，第一帧在前一个文件最后一帧之后1微秒（平移量逐个累计，可正可负；有日期的文件写出时间一起平移），再按先后读。不写时按merge_by_time，但单个文件、有ASC或MF4没有日期、几种格式混用时按先后读并写说明，纯BLF文件头起止、纯MF4首末帧都不交叠时按先后读（结果相同）；多来源、批量任务内、decode_scope: all时报错。旧取值concatenate、time_order、auto报错并提示新名字。说明、平移量与英文警告写入运行清单file_merge_notes。
- 当前范围：仅一个ASC/BLF/MF4报文来源、requested解码；批量worker内不嵌套文件池。
- 默认行为：上限1且按先后读时ASC/BLF/MF4在当前进程读取解码；不写file_merge而按时间排时与显式merge_by_time相同；按时间排且上限为1时，纯BLF、纯MF4在当前进程内存归并，不用工作进程和暂存；含ASC的来源仍使用一个文件工作进程；上限大于1时都用工作进程。用工作进程按时间归并时，多数计划边读边归并：已确定不会被插队的数据先交给主进程计算，未交出的放内存，超过内存预算八分之一时改为等全部文件读完再归并，超出的部分写本次受配额暂存；带输入追溯或完整性诊断的计划、原帧导出改用逐帧导出的计划，以及逐消息计算要逐条贡献明细或与其他计算合用同一来源的计划，等全部文件读完再归并，记录全部写暂存。资源共用，不保证进程越多越快。

## 统计：功率波动与结果总体

先确认问题中的“一次”指报文、有效保持时长、活动、最终片段，还是已算出的一行结果。样本用真实有效更新，时间方法用条件已知为真的有效时长。样本方差或标准差可取 `ddof: 0` 或 1，时间版本只取 0，RMS 省略 `ddof`。对象计数以具名规则或窗口为准。完整且确定为空可以计 0，未观测需保留状态。分位数需要 `q`，中位数省略，内部概率的精确排序使用本次内存预算。

功率试验五条读数的 P95 是 18 W；两个活动均值 [10,20] W 的 P95 是 19.5 W。用户问“每次加载”时选择活动范围的指标，再用 `aggregations` 引用该计算的 `value`。成功响应延迟选具名 `sequence` 的 `delay_ns`。按组报告候选、参与、定义排除、质量排除、部分值及总体发现状态。默认排除部分指标，只有用户的总体定义要求纳入时才设置 `include_partial: true`。任务索引 ID 为 `POWER_STATISTICS`。[可运行的 ASC/DBC 案例](../Current/examples/power-statistics.yaml)
<a id="backend-choice"></a>

## 计算实现的选择

生成配置时通常省略`execution.backend`，不必阅读本节；用户问到计算实现、性能或两种实现的结果差异时再参考。

普通分析省略`execution.backend`时使用`auto`。

`auto`按整份计划选择计算实现。计划至少包含一项计算，所有计算项都属于下表的已验证流式类别，且没有宿主扩展、时序变换、序列、结果聚合或逐消息计算时，选择`reference`。规则、窗口和计算项的`condition`本身不会阻止这一选择。包含集合外计算项的计划继续使用`numpy`；显式指定`reference`或`numpy`时按指定值执行。选择在读取数据前完成，不通过试跑决定，也不在运行失败后切换实现。

|类别|计算项|
|---|---|
|积分、时长与加权均值|`integral`、`duration`、`time_weighted_mean`|
|极值|`min_time`、`max_time`、`sample_minimum`、`sample_maximum`|
|计数与样本选择|`sample_count`、`point_event_count`、`activity_count`、`segment_count`、`select`|

样本均值（`sample_mean`）、方差、标准差、均方根（RMS）、分位数和中位数等计算继续选择`numpy`。

批量auto按子任务分别选择。`explain`同时报告requested_backend、selected_backend和backend_reason，运行清单backend只记录实际数值实现。两种实现在计划适用时都整批处理一批报文，其余情况逐个时刻处理；不要把该选项解释为每个步骤都向量化。`reference`保留独立数值实现，用同一输入核对结果。宿主扩展继续调用所选后端的接口。后端不改变时间、有效期、缺失数据或输出范围。

程序分别选择数值后端和数据的交接方式。多数计划整批交接：读取端只挑出本次用到的报文并解码，主进程整批求表达式、累计和推进规则。条件是只有一个来源，表达式不含`where`、宿主函数和取枚举原码的函数，没有输入追溯、完整性诊断和时间变换，导出只有另写整个会话的信号CSV（原帧导出走直接导出时不受影响，两种写出方式见“CAN通道、连续文件与检查范围”一节）；只写了逐消息计算、又不要逐条贡献明细的计划同样整批处理。其余计划逐条交接，能做的分析和结果相同，只是较慢。交接方式由程序自动选择，没有开关。

只含会话积分的计划不再由文件工作进程计算文件内的积分面积或整理同一时刻的报文：工作进程只读取和解码，全部计算在主进程完成，仍是一份连续会话结果。没有新的必填开关；不要为了“走并行积分”改写表达式、去掉规则或拆分配置，也不能据此把高级分析改写成简单积分。

交接方式的完整条件见[数据怎样交给计算](../Current/execution.md#integral-path-conditions)；机器校验字段见[执行Schema](../Schema/analysis.schema.json#/properties/execution)。

## 从报告定位错误

不要仅凭退出码1或2猜测错误类型。普通命令缺少配置文件通常返回1；fast validate/explain/run在准备配置、DBC或输入清单时失败返回2。fast batch有独立分类，最终批量报告写出失败也可能返回2。应同时读取stderr及已生成的任务报告，并按所用CLI命令的阶段说明判断；非零退出不表示既有结果已撤销。

先记录用户要保留的信号、条件、范围和输出。用 validate 请求 JSON。已构建计划用 valid、execution_ready、errors、warnings、capability_status；加载失败时遍历 errors 数组，每项读取 code/source/path/line/column/message/hint 等实际提供值；blocked_checks说明被无效依赖阻断的检查。单错也使用数组，不再返回单独error。explain 的同一报告在 validation 下，依赖在 nodes 和 input_requirements 下。环境、I/O 或参数错误可能只有非零退出码和 stderr；没有 JSON 不能判断为通过。

例如，把分析配置的 config_version 写成字符串 "4" 会被拒绝：只改成整数4，保留原计算，再重新检查。不要删筛选、调大有效期、忽略未知或把负号反过来“修复”诊断。修正两轮仍失败时交付真实错误和剩余事实，不伪造可运行输出。

```text
python -m chronaxis config origins ../Current/examples/analysis-imports.yaml --fields --format json
python -m chronaxis config resolve ../Current/examples/analysis-imports.yaml --defaults --format json
python -m chronaxis validate ../Current/examples/input-csv-minimal.yaml --format json
python -m chronaxis explain ../Current/examples/input-csv-minimal.yaml --format json
```

origins回答字段来自哪个声明；resolve展示展开后的配置和当前可确定的默认值。待DBC读取的周期不是在此处虚构的固定值。load_analysis_plan按定义所在文件解释路径；AnalysisPlan.from_dict只接收已展开的字典。校验不能证明实际观测、真实单位或结果正确。交付时写明使用的版本、输入、关键假设、实际执行的检查和未验条件。

## 持续门槛与积分起点

`condition_duration`不设时长门槛（只要条件成立就算一段活动）时，`minimum_duration`、`duration_comparison`、`selection_origin`都可以省略，按`0s`、`>=`、`onset`处理（此时两种起点结果相同），不要为“保险”补写。写了大于0的门槛时必须填写`duration_comparison`，没有默认比较方式。配合`minimum_duration: 60s`，用户要求“达到/至少60秒”时填`">="`，要求“超过60秒”时填`">"`，不改成60.1秒。未说明是否包含恰好60秒且会影响结果时，先向用户确认；不能擅自选择。设了门槛且规则被计算的`scope: {rule: 名称}`或改写报文的`when: {rule: 名称}`引用时，必须明确写`selection_origin`，省略会在校验时被拒绝：`onset`让整个合格区间参与积分（包含达到门槛前已成立的部分），`confirmed`从持续确认之后开始。用户说“合格区间内”“整个活动”填`onset`，明确要求从持续确认之后计算才填`confirmed`；没有说明且会影响结果时先向用户确认。结果表末列`Statistics start (s)`（统计开始）和清单`selection_origins`写明实际起点。改写报文时，`onset`从条件首次成立时起改，`confirmed`从确认时起改，改到的帧不同，没有说明时同样先问用户。恰好60秒的活动：`>=`有事件，`>`无事件。时间精度为1ns；实际模式最早在门槛后1ns确认，固定/DBC模式等下一条使累计严格超过门槛的驱动报文。

## 资源不足时保留原任务

样本最小值、最大值和均值会在现有共享内存预算内分块归约，结果与批次大小无关；没有要求统计时不要为了调试自动加入它们。出现预算错误先核对报错的计算项、工作区或读取缓冲，不能直接把所有问题归结为机器内存不足。样本统计的最小块仍放不下时会明确失败；减少读取批量只改变执行分批，不应改变条件、有效期或丢弃输入。调大预算须有实际资源依据，预算估算与进程RSS不是同一数值。

`signal_csv`读取器也会按实际内容和剩余共享预算提前交付批次，`batch_rows`只规定上限，不承诺预先分配整批。生成普通CSV配置时可保留默认值，不必统一改成4096；先看实际资源错误。必要的最小记录、解析或交接状态不足时仍失败，不丢数据，也不因此保证整个进程RSS受限。此处理仅指独立信号CSV，不泛化到所有输入来源。

## CAN通道、连续文件与检查范围

配置中的 DBC 映射键、显式信号通道、逐报文选择器和原帧重采样通道统一从 `1` 开始。DBC 通道键使用无前导零的正整数文本，第一路写字符串 `"1"`；普通通道字段填写整数 `1`，不要手动减一。单一来源通道的信号或选择器可以省略 `channel`，程序会采用该来源的唯一通道。原始日志中的通道值保持原样。对于原始 CSV，`reader.channel_origin` 仍用于说明输入文件的通道列从 `0` 还是从 `1` 编号。

配置路径相对于该字段所在配置/公共定义文件；字典API以base_dir为基准（省略为当前工作目录）。`chronaxis explain PLAN --format json`显示计划信息；`chronaxis config resolve PLAN --format json`可查看展开后的配置。一个来源内多文件按给定顺序连续处理，候选状态跨文件保持；目录匹配按自然序。同一文件夹不自动证明是同会话，独立试验用批量入口，不为拼接擅加时间偏移。

用通配符查找文件时，若末尾明确写 `.asc`、`.blf`、`.mf4`、`.mdf`、`.csv` 或 `.txt`，扩展名字母忽略大小写：`*.asc` 也匹配 `.ASC`。文件名主体、目录名和其他通配符仍按系统规则匹配；不要据此改写用户路径的大小写。递归仍须显式 `**`，格式仍受来源类型限制。

ASC与原始报文CSV默认（`reader.input_check: auto`）只检查本任务所需通道/ID的行的写法和时间先后；其余报文行不逐行检查，其中写错的内容和时间回退不会被报出，来源范围仍在同次读取中按文件的最早/最晚时间统计。目标回退仍报错；`reader.input_check: full`逐行检查全部行，完整检查或原帧导出仍要求全来源有序。运行成功不能证明用不到的行没有问题，用户要核对整份文件时才建议写`full`。不要运行额外全文件检查再自动清洗；微秒差小也不能作为修改输入的理由。

ASC默认可读取严格匹配的`Length = … BitCount = … ID = …`统计尾，无需仅为此添加`reader.version`。已知`chip status`状态事件会先推进relative时钟再跳过，不生成信号；经典错误帧支持裸记录、8位二进制ECC和完整有序的Flags/CodeExt/Code/ID/DLC/Position/Length诊断尾，仍按错误帧处理。标准Vector读取支持完整CAN FD错误诊断布局（Arb./Data.阶段、部分载荷和七项计时尾），诊断载荷不参与信号解码。未知事件、未知诊断布局和损坏字段报错，不建议用户自行删除这些行绕过检查。ASC与原始CAN CSV的经典数据帧DLC可为9～15（按CAN标准表示8字节，须正好8个数据字节，保留原编码，与BLF读取同一帧一致），导出ASC按原编码写出；经典远程帧可缺省DLC，表示未知；ASC导出保留省略，BLF导出拒绝补造长度。原始CAN CSV仍要求远程帧显式提供DLC。

默认`relative`下，BLF、MF4沿用文件头的日期时刻，同一次记录的分卷自动接上，不要再加`offset`；ASC相对时间多文件、没有写逐文件`offset`/`start`时，各卷从自己的日期行重新计时就自动按“本卷日期−首卷日期”补逐文件偏移，接着测量开始计时就不补，不要手写`offset`。日期只到秒或毫秒造成的交界交叠，默认`file_merge: merge_by_time`照样按时间排，交界处两卷的报文交替出现；用户要首尾接上时写`move_to_follow`；不要用`start`或`offset`修补。ASC与BLF的日期都是不带时区的当地时间：ASC的`date`/`Begin Triggerblock`行、BLF文件头。`time_type: absolute`时必须写`time.timezone`（BLF也必填；保持0.1.0结果写UTC；MF4文件头写了世界时间时可省略），不要按电脑地区猜测。日期写错或缺失时用文件项`start`，不要改写输入文件。多触发块按规范以块开始时刻核对，一般不需要`reader.trigger_block_time`。原帧导出写回原记录的日期时间；来源带日期时不要填`capture_date`，`sources[].time.offset`不进入导出，整体平移用`output_offset`。字段规则见[来源字段](../Schema/analysis.schema.json#/properties/sources)与[导出字段](../Schema/analysis.schema.json#/properties/outputs)。

原帧导出的写出方式由程序自动选择，配置里不需要也不能指定，两种方式导出的报文和时间相同。默认是直接导出：分析读取结束后另读一遍来源文件，把范围内的报文改写时间后成批写出；分析部分与没有请求导出时相同，并行读取照常可用。ASC来源导出ASC时报文行照抄原行、只改行首时间；BLF来源导出BLF时照抄原报文对象、只改时间，按整数纳秒写入。原始报文CSV来源同样走直接导出（整批读出各行的报文字段再成批写出）。少见写法由直接导出逐条读出记录再成批写出，结果相同，比整批处理慢得多、仍比逐帧导出快得多：ASC不是`base hex  timestamps absolute`、CAN FD行不是标准排列（`reader.version`写了或自动认出`sclicer-asc-v1`，或写了`vector-asc-statistics-v1`）、中途另有`Begin Triggerblock`而各行时间接着前面计；原始报文CSV文件里有双引号或时间是`iso8601`文本。逐条读出的ASC报文导出ASC时按生成格式写，不保留原行。开着`diagnostics.integrity`或`diagnostics.trace`时同样走直接导出：分析一侧的诊断与没有请求报文导出时相同，开着`diagnostics.integrity`时导出索引另记每个报文文件的SHA-256；只导出不分析时运行清单没有输入内容的摘要。合成一个文件（省略`split`）时，只有下列情况改用逐帧导出（ASC报文行按生成格式写，大文件慢得多；写了`split: true`时这些情况报错并提示删去split或写false）：多个来源中被导出的来源不参与任何计算、又没有写`dataset.domain`；原始报文CSV的布局缺`is_extended`、`is_fd`；ASC文件中途的`Begin Triggerblock`让各行时间重新计；`resampling.messages`点名的报文按DBC解码失败，或实际帧类型与对应的DBC定义对不上；`execution.memory_budget_bytes`剩余额度不够（直接导出约需64 MiB工作内存，重采样时第一遍取出的报文每帧另占约60字节、每个网格帧约40字节）。不要为了加快导出而改写输入文件；来源文件会被读两遍（重采样时三遍），运行期间不要改动它们。重采样走直接导出：先读一遍取出要重建的报文（`resampling.messages`点名的报文；`unknown_policy`为`nearest`时还有全部未知报文）算出网格帧，再读一遍写出，这些报文的原帧换成网格帧，同一时刻原帧在前。被点名报文的数据有问题（帧长与DBC定义不符、一帧符合两条messages规则等）时直接报错，文字与逐帧导出相同。导出范围两头有界（按窗口导出，或写了`dataset.domain`的整会话导出）时，ASC文件只读范围附近的部分，跳过的部分不再逐行检查；只导出不分析时，其中的坏行或时间回退不会报出。`execution.process_count`大于1且ASC文件合计不小于64 MiB时，另起同样数量（最多4个）的进程读ASC，只影响速度。`resampling.messages[].continuous`可以列入DBC取值表只标无效码与数字范围的数值信号（如电压取值表里的`Invalid`、`Reserved`、`800`）；取值表里有状态名或带单位档位的是枚举，不能列入。落在无效码上的报文不参与插值，相关网格点不生成并计入`skipped_grid_points`。`outputs.can_frames.format`除`asc`、`blf`、`mf4`外还可以写`csv`：每行一帧的GBK表格（`序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,`，时间戳为写出时刻的时:分:秒.毫秒.微秒），只写经典数据帧与远程帧，遇错误帧或CAN FD帧报错（这样的数据改写`mf4`、`blf`或`asc`）；不能与`resampling`同用，且只由直接导出写出，遇到上面改用逐帧导出的情况时报错而不写文件。原始报文CSV的相对时间没有日期：导出`blf`、`mf4`必须写`capture_date`，缺少时校验阶段就报错。`outputs.can_frames.name`必填，没有默认文件名：不含扩展名，程序按format加扩展名（写了扩展名须一致）；一次写出多个文件时用占位符区分——`{source}`换成源文件名（`split: true`且有多个源文件时必须写），按窗口导出可用`{window}`、`{n}`（窗口名、这个窗口的第几个片段，从1起）；`{range}`只属于转换命令；除占位符外不能写花括号与`\ / : * ? " < > |`，加扩展名不超过128个字符，校验阶段核对。`outputs.can_frames.split`默认false（合成一个文件，文件名为name加扩展名）；写true时导出范围内有报文的每个源文件写一个文件，同一份导出的各文件共用一个写出依据（ASC日期行、BLF文件头开始时刻），时间接续，用于在CANoe里一起回放每卷从0计时的分卷；文件之间的交界交叠照原样保留，范围内没有报文的源文件不写文件。分开写出只由直接导出完成；重采样的新报文写进所依据原帧的源文件；两个源文件得到同一个输出名（不分大小写）或名字超过128个字符时校验阶段报错。导出清单记`split`与`source_files`（各输出文件的源文件名与帧数）。只导出原始报文、不解码信号时，CAN来源可以不写`dbc_by_channel`；信号、报文计算或`resampling`用到这个来源时校验报`$.sources[i].dbc_by_channel`；原始报文CSV不写DBC时layout必须映射通道列。只为修正分卷时间、换格式或截取时间段而不分析时，用`chronaxis can convert 输入… --name 名字 --output 目录`（Python为`chronaxis.convert_can_files`）：不需要DBC，默认每个源文件写一个文件（`--merge`合成一个），`--range 段名=起点~终点`可重复截取（日期时间、时刻、数字时间戳或`文件名@秒数`，跟文件记录时间的方式一致；没写am/pm按24小时制，写了按12小时制；截多段时每段起名并在名字里用`{range}`），文件直接写进`--output`、不覆盖已有文件，另写文本转换记录`conversion_record_<时间后缀>.txt`；也可只给一个转换配置文件（`sources`、`outputs.can_frames`、`ranges`，不写分析内容）；用户手册“报文文件转换”一页有完整说明。

已解码`signal_csv`默认使用`utf-8-sig`，可直接读取普通UTF-8和Excel带文件头BOM的UTF-8；显式编码仍优先。不要删除文件中间的`U+FEFF`。表头尾部匿名列仅在对应单元格为空时可忽略，不能丢弃非空或仅含空格的匿名数据；中间空列名、重名和有名列缺失仍须修正输入说明。

## MDF、MF4文件

- **先分清是报文还是测量信号**：`chronaxis inspect 文件`显示`data frames …`的是CAN报文，显示`measurement file: … groups, … channels`的是测量信号。报文照BLF、ASC的写法，不写`source_type`（扩展名为`.dat`时写`can_mdf`）；测量信号写`source_type: signal_mdf`，`field`写通道名，不写DBC。
- **测量信号的字段**：`unit`、`dtype`、`choices`省略时按文件里的通道说明补上，不要替用户编。有状态文字表的通道默认是数字，写`dtype: enum`时用文件里的文字，条件写`mode == "Charging"`。`valid_for`或`period`必填，按`inspect`里的`usually every`取采样间隔的1.5到3倍，并向用户说明取了多少。几个组里有同名通道时写`field: {group: 组名或组号, channel: 通道名}`。
- **时间**：relative下是从1970-01-01零点算起的秒数，按`inspect`日期参照后面写的时区。写着`UTC`时，日期、`time`、`time_of_day`和写出的日期都按世界时间；用户说的是当地时刻时，来源要写`time: {time_type: absolute, timezone: '+08:00'}`（时区由用户给）。MDF 4文件头写了世界时间时，absolute可以不写`time.timezone`；`inspect`的日期参照写`local time without a zone`时必须写。
- **写成MF4**：报文用`can convert … --format mf4`或`outputs.can_frames.format: mf4`；解码后的值用`can decode`配置的`outputs.decoded_mf4`；分析里的信号用`outputs.signal_mf4: {signals: [...]}`。
- **限制**：`chronaxis fast`不读也不写MF4；第2、3版里没有CAN报文；读写还没有用其他测量软件产生的文件核对过，用户第一次用自己的文件时，请他挑几个值与原软件对照。遇到不支持的写法会报错，不要让用户改文件内容绕过，建议在录制软件里重新导出。
- 完整说明与报错对照在用户手册“读写MDF、MF4文件”一章。

## 默认可读结果

普通配置省略outputs.tables时，输出readable_csv：英文文件名/列名（如`event_results_<时间后缀>.csv`、`energy (J)`、`energy status`）、精确秒、一个事件或窗口的指标在同一行。读取CLI返回的manifest或API返回的manifest_path，再从清单outputs确定本次实际文件，不能硬编码events.csv/calculations.csv。显式outputs.tables: csv或jsonl继续使用原程序交换格式和整数纳秒；只生成选中的一套表。

可读表保留计算名称和单位；空单元格不是0，各指标独立显示`complete`（完整）、`partial`（部分有效）或`indeterminate`（无法确定）及原因。部分有效的说明写出有效覆盖率（如`only the valid part counted (valid coverage 99.95%)`），报告结果时一并告诉用户；覆盖率高也仍是部分有效，不要改写成完整。没有声明dataset.domain时，汇总总量按实际观测范围判定完整性。事件区间状态与指标状态分别看。全局has_unknown不否定已有区间内完整的计算；无事件说明见清单result_messages，不生成虚假能量0。时间保留原分析坐标，不能擅自补日期或从零平移；不重复保存ns和秒。Python iter_events/iter_calculations等仍返回原类型化行。

## 独立批量的进程数

- 上限：批量文件根级process_count控制分析工作进程上限，正整数，默认1，不含调度主进程和按需导出的工作进程。配置不接受null或布尔值。
- 读取：ASC、BLF、MF4接续读取在分析工作进程内执行，不再额外创建纯BLF读取子进程。
- 覆盖：run_batch(plan, output, process_count=4)和CLI --process-count 4可覆盖计划；None仅在API表示沿用计划。Python脚本需在if __name__ == "__main__":保护内调用。
- 区别：普通AnalysisRunner另有读取/解码进程上限，配置为execution.process_count；同一会话连续paths保持一个分析状态，不拆成独立任务。

每任务独立预算和输出，取消只阻止未启动任务。在途任务完成关闭；report.close()可重试远程清理。不要把未启动项或进程崩溃当成成功。旧workers/max_workers/--workers不再接受。

通过 Python 调用时，关闭失败也必须处理。普通分析异常可能提供 `runner_cleanup_owner`，结果发布/关闭异常可能提供 `analysis_result_cleanup_owner`，fast 单会话异常可能提供 `fast_session_cleanup_owner`。保留原异常，修复资源问题后仅对实际存在的恢复对象重试 `close()`；不重新计算或手动删除仍在使用的暂存。批量错误可能附 `batch_report`；若工作进程构造期间中断还附 `batch_worker_cleanup_owner`，它可能不属于报告任务，也须单独关闭。属性不保证存在，也可能已被后续清理关闭，不能据其存在推定失败或成功。

## 数值与后端核对

两个后端应按相同规则给出事件边界、状态和诊断；浮点数值按该指标的单位和约定误差比较，不要求二进制逐位相等，也不能用舍入误差解释事件或质量标志不一致。

普通标量计算（含样本统计）在minimum_coverage>0时可返回coverage_status；它是门槛判定，不是比例，也不改变样本均值的等权算法。初始边沿emit_initial看的是第一次已知状态，不是分析中任意第一次True。用户请求的末端只有实际观测且满足规则时才能产生点事件。

## 版本4表达式怎么选

带单位常量写 `quantity(500,'mV')`，等于 0.5 V。按条件二选一用 `where`，未选分支缺值不作废当前结果。查标定曲线用 `lookup(voltage,'curve')`；先确认输入、输出单位和点对。编码 7 和 9 可有相同状态名，只有确实要区分两者时用 `enum_code(mode)`；它只用于声明为enum的信号，省略dtype、也没有手写choices的CAN状态信号是数值，直接写 `mode == 9`。整数信号与小数信号可以直接运算和比较（按float64计算），不需要先写 `to_float64`；信号表与内存来源的`dtype`可以省略（信号表按float64，内存按值的类型），`unit`仍要写。查表例中 3、7、3 V 对应 10、30、10 W，样本平均约 16.67 W。分析配置仅接受整数版本4。

版本4的信号`unit`是目标单位。原始报文的输入单位可从DBC取得；已解码表需要用`conversion.input_unit`说明不同的输入单位。例如输入为mA、目标为A，省略`conversion.scale`和`conversion.offset`即可自动换算。若显式填写一个系数，另一个采用原有恒等默认值，并校验整套换算；不会再自动乘一次DBC系数。仅改结果单位文字、而不执行对应换算，不是有效转换。任务`UNITS`演示输入单位与目标单位之间的换算；无需重复填写可推导的倍率。


## 时序变换与宿主扩展

先核对实际时基、TTL、输出网格和间隔口径。固定/DBC的网格点在两真实驱动帧中间时，等后帧计算周期重叠比例，保留原网格时刻。adjacent_rate使用真实数值更新，max_gap按实际时间判断；window_rate取两个边界值，sample_fit_slope只对真实样本等权拟合。默认strict预热不足为未知，下游保留partial质量。配置引用宿主操作时索取真实Python程序、固定端口、版本与后端；加载和运行都传同一个注册。YAML没有模块导入入口。

## 选择连续分析的运行方式

同一次记录的多个 ASC／BLF 分卷先按 `CONTINUOUS_FILES` 组织：一份分析配置、同一个来源，保留跨文件信号状态、事件和积分。需要持续条件、跨帧取值、事件/窗口或按实际时间积分时，使用普通分析入口；例如持续条件能量任务使用 `CONDITION_ENERGY`，不会因输入分成多个文件而改用 fast。

只有公式的全部信号输入都来自当前报文、每条报文独立产生可累计贡献，且不需要上述能力时，才选择 `FAST_CONTINUOUS_SESSION`。此时 `execution.process_count` 控制读取、解码及同帧求值的工作进程上限，`file_merge` 控制文件组织顺序；主进程按规定顺序累计，不能用每文件部分和替代。多个独立试验按各自分析能力选择普通 batch 或 fast 的 `FAST_TEMPLATE_TOTAL`，不拆开连续会话。

`fast.run` 取消时抛出 `InterruptedError`。受管理预算不是整个进程树的物理内存上限。
