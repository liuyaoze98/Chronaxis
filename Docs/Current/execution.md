# 执行设置与资源管理

根级映射 `execution` 控制一次分析怎样运行：使用多少文件工作进程、采用哪种计算实现、分配多少受管理资源，以及怎样返回数据不完整的结果。输入文件由 `sources` 选择，计算内容由 `calculations`、`rules` 等字段定义。

## 基础配置：设置并行进程数

对同一次试验的 ASC／BLF 连续分卷，推荐先设置最多 4 个文件工作进程。普通分析由工作进程读取、解析和 DBC 解码，主进程保留连续分析状态。满足[连续分卷积分条件](continuous-files.md#parallel-integrals)时，工作进程还会计算表达式和文件内积分面积；其他普通分析的计算仍在主进程完成。使用[高性能积分器](fast-energy.md)时，工作进程计算每条报文的贡献。

下面的片段放在完整分析配置根级；已有 `execution` 时，只增加或修改其中的 `process_count`，保留其他设置。与 `dataset`、`sources` 对齐，不添加第二个同名父键。

```yaml
execution:          # 设置本次分析的运行方式
  process_count: 4  # 最多4个文件工作进程，主进程另计
```

`4` 是示例推荐的上限，不是程序默认值。省略仍为 `1`；有两个文件时最多使用两个文件工作进程，只有一个文件时不会拆成四份并行计算。根据电脑的 CPU、内存和同时运行的其他程序，可以改为 `2`、`4`、`8` 等正整数。先运行完整的[连续分卷示例](examples/continuous-parallel.yaml)：两份 ASC 共同得到 **38 J**，文件边界不切断积分。

|输入或任务|进程数放在哪里|本手册的基础写法|
|---|---|---|
|同一来源的 ASC／BLF 连续分卷|分析配置的 `execution.process_count`|填写 `4`；来源保留默认的按需解码。支持范围见[连续记录](continuous-files.md)。|
|多个相互独立的试验|[批量配置](batch.md)根级 `process_count`|批量填写 `4`，每个子分析填写 `execution.process_count: 1`，避免重复建立进程池。|
|CSV、内存、多个来源或全部信号解码|分析配置的 `execution.process_count`|当前填写 `1`。多个独立分析可通过上一行的批量入口并行。|

`batch_rows` 控制一次交给分析器的样本数，不是进程数。修改并行上限也不会自动排序文件；文件接续和时间归并见[连续记录](continuous-files.md)。

## 完整最小例与执行扩展

[calculation-minimal.yaml](examples/calculation-minimal.yaml)读取随册的一个 ASC 文件，并用 teaching.dbc 解码功率，得到30J。配置保留基础上限 `process_count: 4`；本例是单 ASC 文件（单个文件不写`file_merge`时直接按先后读），读取和分析都在当前进程内完成，不创建文件工作进程。这一说明仅针对本例的输入和文件组织方式。

[execution-diagnostics.yaml](examples/execution-diagnostics.yaml)使用相同 ASC／DBC，改为reference计算、每批1个样本、结果缓冲1行，并开启输入追溯；数值仍为30J，同时可读取input_trace。小批次用于观察分批行为，不是大文件性能推荐值。

[execution-report.yaml](examples/execution-report.yaml)与[execution-strict.yaml](examples/execution-strict.yaml)都请求0～12秒，但4000W输入只观测到8秒。前者得到32000J/partial，后者得到空值/indeterminate；数据和公式完全相同，只有partial_policy不同。

命令：`chronaxis run 文件名.yaml --output 结果目录`。先按上表选择进程数，再按实际需要增加资源或诊断字段。下段列出程序的全部默认值，供查阅；普通 ASC／BLF 配置通常只需上面的 `process_count`。

以下是可放入完整分析配置根级的片段。全部字段可省略，使用表中的默认值。

应用位置：以[analysis.yaml](examples/analysis.yaml)为基础，在文件根级加入或替换`execution`，代码已包含父键。保留未展示的其他根字段，不再添加第二个同名父键。

```yaml
execution:                        # 设置计算实现、资源上限和数据不全时的处理方式
  process_count: 1                # 设置本任务文件工作进程上限；不包含主进程，默认1
  backend: auto                   # 按整个计划选择计算实现；可省略，显式reference/numpy固定使用对应实现
  batch_rows: 65536               # 限制一次交给分析层的记录数；按内存和处理开销选择，不是采样周期
  memory_budget_bytes: 1073741824 # 限制新分析层管理的内存字节数；按可用内存留出其他进程开销
  result_buffer_rows: 4096        # 限制结果写入前在内存积累的行数；按结果大小和内存选择
  spool_quota_bytes: null         # 限制本次分析临时数据的磁盘字节数；按可用磁盘空间选择
  partial_policy: report          # 设置默认的数据不全处理；report保留已知部分，strict不给不完整数值
  on_budget_exceeded: error       # 选择资源超限处理；当前填error，中止并报告，不丢数据继续
```

## 全部运行字段

本页主字段表相对于`execution`，例如`execution.backend`。子对象另行注明，表中的字段不能直接放到配置根级。

execution本身可以省略。填写时使用根级映射，例如`execution: {batch_rows: 1000}`。下列字段均可省略；数字不加引号，字符串按[YAML语法](configuration-language.md)填写。各项的具体影响在后文解释。除spool_quota_bytes允许null外，其余字段不要用null代替省略；预算/行数必须是正整数，0和布尔true/false均不是合法额度。

|字段|数据类型|必填|默认值|可填写的值及含义|
|---|---|---|---|---|
|process_count|整数|否|1|控制本任务共用的文件工作进程上限。填写正整数，按可用CPU和内存设置；不包含主进程，不超过可处理文件数。默认1；不能填null或布尔值。读取、解码及适用积分的支持范围见[连续多进程](continuous-files.md)。走[直接导出](can-exports.md#export-processes)的报文导出也按这个上限决定是否另起进程读ASC。|
|backend|字符串|否|`"auto"`|选择数值计算实现。`auto`按整份计划选择已验证的实现；`numpy`、`reference`固定使用对应实现。下表说明适用范围。|
|batch_rows|整数|否|65536|每批交付的信号样本数上限，大于0，按内存与批次切换开销选择。|
|memory_budget_bytes|整数|否|1073741824|分析状态及文件工作进程受管理缓冲共用的内存额度，单位字节，大于0，按机器可用资源设置。|
|result_buffer_rows|整数|否|4096|结果写入暂存前积累的行数上限，大于0，按结果数量和缓冲开销选择。|
|spool_quota_bytes|整数或null|否|`null`|本任务受管理的暂存磁盘额度：正整数为字节数，按工作目录可用空间设置；null不另外设置配额。|
|partial_policy|字符串|否|`"report"`|选择数据不完整时是否保留已知部分的数值，按是否允许部分结果选择。`"report"`返回已知部分并标注；`"strict"`在所需数据不全时返回空值。|
|on_budget_exceeded|字符串|否|`"error"`|受管理资源不足时的处理方式；目前只能填 `"error"`，即报错并停止；没有丢弃部分数据继续计算的选项。|

## backend：计算实现

“后端”在这里指计算实现，不是服务器，也不需要另开一个服务。

|值|程序做什么|什么时候用|
|---|---|---|
|`auto`（默认）|在读取日志前按计划类别选择reference或numpy，不试跑比较速度|日常分析可省略backend，由程序选择|
|`numpy`|适合整批处理的计算用NumPy数组；计划适用时表达式也整批求值，其余情况逐点计算；扩展调用所登记的numpy实现|需要固定使用NumPy实现作对照时使用|
|`reference`|使用另一套独立的数值实现计算，便于与NumPy结果对照|怀疑计算结果有问题时，用相同输入和配置换它复算|

`auto`按整份计划选择计算实现。计划至少包含一项计算，所有计算项都属于下表的已验证流式类别，且没有宿主扩展、时序变换、序列、结果聚合或逐消息计算时，选择`reference`。规则、窗口和计算项的`condition`本身不会阻止这一选择。包含集合外计算项的计划继续使用`numpy`；显式指定`reference`或`numpy`时按指定值执行。选择在读取数据前完成，不通过试跑决定，也不在运行失败后切换实现。

|类别|计算项|
|---|---|
|积分、时长与加权均值|`integral`、`duration`、`time_weighted_mean`|
|极值|`min_time`、`max_time`、`sample_minimum`、`sample_maximum`|
|计数与样本选择|`sample_count`、`point_event_count`、`activity_count`、`segment_count`、`select`|

样本均值（`sample_mean`）、方差、标准差、均方根（RMS）、分位数和中位数等计算继续选择`numpy`。

例如[最小积分配置](examples/calculation-minimal.yaml)的`explain.selected_backend`为`reference`。给原`calculations`的energy项增加`condition: power > 0`，仍选择`reference`。另复制原配置，把该计算项替换为`name: average_power`、`operation: sample_mean`、`expr: power`，则选择`numpy`，结果单位由功率信号推导为W；如果保留了另行填写的积分结果单位J，须删除该`unit`或改成W。使用`python -m chronaxis explain 配置路径 --format json`查看选择和原因。这里选择的是普通运行器的数值后端，不会自动改用独立fast入口。

积分符合一定条件时，程序还会自动把一部分积分工作交给文件工作进程并行完成：按先后读（`strict_validation`、`move_to_follow`，或不写`file_merge`时按先后读的情况）时计算文件内的积分面积，按时间排（`merge_by_time`）时把各文件同一时刻的报文整理成组。这项优化由程序自行判断，不需要也不能手动开关，积分的含义不变；条件见本页末尾的[附录：并行积分路径何时生效](#integral-path-conditions)，排查性能时再阅读。

两种实际计算实现遵守相同的单位、有效期和缺失数据规则。更换backend不应把4000J变成另一种业务含义；但不能因此承诺所有任务的速度相同，或者numpy一定更快。

YAML写法见上例的`execution.backend`。Python中`AnalysisRunner(backend="reference")`和CLI的`--backend reference`可覆盖该次运行的选择，`explain`的`requested_backend`、`selected_backend`和`backend_reason`分别说明请求、静态选择和原因。运行清单的`backend`记录实际使用的reference或numpy；auto本身不是第三套数值算法。批量配置指定auto时，每个子任务独立选择。两种方式都使用本项目既有依赖，不表示reference版可以忽略安装要求。

## batch_rows：输入批次大小

批次就是“分批处理”。例如有十万条样本，可以先处理第一批，再处理第二批，而不是同时把所有记录放入内存。

`execution.batch_rows`默认65536，控制来源交给分析器的一批样本数量上限。它不是时间长度，也不是最多读取65536条后就停止；按全部信号列的样本数相加计数，不按CSV宽表行数计数。例如一行CSV同时更新功率和状态，这一行就产生两条信号样本。

独立信号CSV（`signal_csv`）会按实际读入的内容和当前剩余预算组批，不为65536条样本预先分配整批空间。接近容量时先交付已读到的样本，再继续读取；每批可能少于这个上限。同一行的多个信号也可以分到相邻批次，更新顺序、数值、有效期和事件状态保持不变。这是信号CSV读取器的处理方式，不代表所有来源都会按预算自动缩小批次。

如果连一条所需记录及必要的解析、交接状态都放不下，仍会报告`BudgetExceededError`，不会截断或丢弃数据。正常CSV任务可先使用默认批次设置；出现错误时按报错资源定位，再决定是否调整配置。受管理预算是引擎的资源估算，不保证整个进程的实际内存（RSS）低于该值。

假设设备从1秒一直工作到4秒，某批数据恰好在2秒结束，下一批从3秒接着读。程序会保留“设备还在工作”的状态，最终仍应得到1—4秒的一次活动，不会在每个批次交界处人为切断。

- 降低批次数量上限通常减少一次交付的数据量，但会增加批次切换次数。
- 提高上限可能减少切换，但一次保留的数据更多。
- 批次大小不是整个程序的内存上限：事件状态、历史数据、结果缓冲和旧解码库还会使用资源。

教程使用`batch_rows=1`是为了让只有5行的数据也经过多次分批，检查批次交界处理；不是推荐真实日志都逐条运行。

## memory_budget_bytes：受管理内存额度

这里的“预算”是资源上限，与金额或模型用量无关。默认1073741824字节，即1GiB；1GiB等于1024MiB，1MiB等于1024×1024字节。

程序给自己管理的缓冲、状态等申请额度，额度不够就报错。它不会丢弃部分数据来继续输出一个看似完整的结果。这个数**不是整个Python进程的硬性内存限制**：旧解码库、Python本身以及未计入该额度的开销还会占内存。

若出现`BudgetExceededError`，先看异常指出的是哪项资源。内存预算不够时，报错会写出当前预算是多少MiB，并提示在`execution.memory_budget_bytes`写更大的字节数。内存缓冲不足时，可尝试降低`batch_rows`或`result_buffer_rows`；如果维持业务状态本身就需要更多空间，单纯减小批次未必解决。确有足够机器内存时，再提高`memory_budget_bytes`。

`on_budget_exceeded`目前只支持`"error"`。不能填`"skip"`让程序丢数据继续。

样本最小值、最大值和均值在汇总样本时会根据共享预算的剩余空间自动拆成较小计算块；同一任务的读取队列和其他计算项也计入这份预算。拆块不丢样本，不改变结果、有效期或条件范围，也不降低资源检查要求。普通任务无需为此新增配置。

如果连最小计算块都放不下，错误会指出计算项名称、样本统计工作区以及当前可用字节数。先检查是否请求了无用统计，再考虑减少读取批量；只有确认机器和任务所需空间后才提高内存额度。预算数是保守的管理估算，不是任务管理器中的实际进程内存。

## 结果缓冲与暂存配额

结果很多时，程序把完成的结果逐步写入工作目录，再从那里生成最终输出。这个过程称为“暂存”。

|参数|默认值|控制什么|
|---|---|---|
|`result_buffer_rows`|4096|结果写入暂存前，一批在内存中积累的行数上限；不是只保留前4096个结果|
|`spool_quota_bytes`|`null`|受管理的暂存所允许使用的磁盘额度；null表示没有设置这一额外上限，磁盘本身仍可能写满|

例如`spool_quota_bytes=1073741824`表示1GiB。超过指定额度会失败，并保留已有诊断。`close()`默认关闭资源并清理程序为本次运行创建的临时数据；明确设置diagnostics.retain_work=true时才保留现场。原始输入和已发布结果不因此删除。

## partial_policy：部分结果处理

另用一组恒功率数据作为对照：请求计算0—12秒，功率一直为4000W，但日志只记录到8秒。

已经知道的8秒能量为`4000 × 8 = 32000J`。剩余4秒没有观测记录，程序不知道功率是多少，因此不能声称12秒总能量为48000J。

|设置|value|status|怎么理解|
|---|---|---|---|
|`report`（默认）|32000J|`partial`|给出已知部分的能量，并明确它不是12秒完整结果|
|`strict`|`null`，Python里为None|`indeterminate`|所需范围不完整，不给该指标的数值；仍给原因和覆盖信息|

report不会猜缺失部分，也不会把缺失值改成0。若从头到尾都没有可计算的数据，即使选report也不能得到正常的0。

可以给全部计算项设置默认值：

应用位置：以[analysis.yaml](examples/analysis.yaml)为基础，在已有 `execution` 内增加或修改 `partial_policy`。下面同时保留基础并行设置；其他执行字段如已填写，继续保留，不再添加第二个同名父键。

```yaml
execution:                # 设置计算实现、资源上限和数据不全时的处理方式
  process_count: 4        # 保留本次分析的文件工作进程上限
  partial_policy: strict  # 设置默认的数据不全处理；report保留已知部分，strict不给不完整数值
```

如果已把execution.partial_policy设为strict，也可以让某一项仍返回已知部分：

应用位置：以[analysis.yaml](examples/analysis.yaml)为基础，在文件根级加入或替换`calculations`，代码已包含父键。保留未展示的其他根字段，不再添加第二个同名父键。

```yaml
calculations:               # 本例的统计结果
  - name: session_energy    # 结果表中的计算名称
    expr: power             # 使用已定义的信号或公式
    partial_policy: report  # 决定数据不全时是否保留可核实数值；report保留并标记，strict返回空值
    operation: integral     # 按有效持续时间积分
```

单个计算项里的设置优先于execution默认值。上面都是放进完整配置的片段；完整例子在[快速上手](quickstart.md)。

<a id="diagnostics"></a>
## 诊断与现场保留

根级`diagnostics`决定额外保留哪些追溯资料。三个开关相互独立，默认均为false；省略整个映射或填写{}使用默认值，null不合法。它们不改变计算公式。默认不保留输入追溯与额外内容摘要；逐消息贡献独立选择。关闭时清理程序为本次运行创建的临时数据，原始输入与已经发布的输出不删除。

| 完整路径 | 控制作用及取值依据 | true的效果 | false（默认）的效果 |
|---|---|---|---|
| diagnostics.trace | 控制是否记录所用输入的详细追溯；需要逐条定位来源时开启 | 保存任务实际需要的输入记录，提供input_trace表及iter_input_trace() | 不保存该详细表，调用迭代器会报AnalysisError；不是自动保留全日志 |
| diagnostics.integrity | 控制是否增加内容摘要和完整性诊断；需要核对输入输出内容时开启 | 增加相关输入/输出内容摘要和完整性诊断 | 仍执行必要文件身份、大小和结构检查，不承诺额外内容哈希 |
| diagnostics.retain_work | 控制结果关闭或运行失败后是否保留临时现场；需要进一步排错时开启 | close或失败后保留本次工作现场供排错 | 清理本次运行的临时数据；不删除原始输入或正式输出 |

应用位置：以[analysis.yaml](examples/analysis.yaml)为基础，在文件根级加入或替换`diagnostics`，代码已包含父键。保留未展示的其他根字段，不再添加第二个同名父键。

```yaml
diagnostics:   # 选择是否额外记录定位信息、校验摘要以及保留临时数据
  trace: true  # 控制是否记录详细定位信息；true增加追溯记录，false使用默认简要信息
```

逐消息贡献另由`outputs.contributions: full`开启。运行环境备注放在根级`metadata`映射中；metadata默认{}，不会替代execution或diagnostics。分析和导出使用相同的[可选设备标签](exports.md)。

## 计算项的覆盖门槛

`minimum_coverage`属于计算项或支持它的预设参数，不属于execution；字段与例子见[统计与积分](calculations.md)。

## 一份可直接运行的对照

[readability_examples.py](examples/readability_examples.py)使用同一份5行输入，比较两个backend、不同batch_rows及report/strict，并断言事件数和能量。该脚本还运行表达式说明中的每项例子，失败时直接报错。

在[手册的 examples 目录](installation.md#find-examples)运行：

```powershell
python -B readability_examples.py
```

脚本默认把输出放在系统临时目录中新建的独立目录；可用--output-root指定既有父目录，合成数据的阈值不代表真实设备应采用这些阈值。

## 根级metadata与运行来源标签

metadata保存运行附加信息，缺省为空对象。其中metadata.device_label被程序读取，用于运行清单的设备来源标签；其他备注不会改变计算。

|入口|填写位置、默认及限制|
|---|---|
|普通分析|根级metadata.device_label；非空文本，如lab_pc；省略为pending，空白文本无效。CLI普通run不以CHRONAXIS_DEVICE_LABEL自动覆盖它。|
|含信号或CAN文件导出的分析|同一字段可省略，默认pending；填写时接受任意非空文本，如lab-pc或试验台一号。|
|批量总报告|CLI从CHRONAXIS_DEVICE_LABEL取得；Python使用run_batch的device_label参数，缺省pending。不会覆盖每个子分析的metadata.device_label。|

普通分析可在根级填写：

```yaml
metadata:               # 保存说明性信息；字段不会自动校准数据或更改计算公式
  device_label: lab_pc  # 可选设备标签；任意非空文本，省略为pending，不影响计算或导出
```


<a id="integral-path-conditions"></a>

## 附录：并行积分路径何时生效

本节说明并行积分路径何时生效。它由程序自动选择，用户不需要设置；能得到正确结果也不代表启用了这项优化。

程序分别选择数值后端和积分路径。`auto`选中`reference`后，直接积分仍须满足更小的范围：在上面的计划限制下，全部计算都是会话范围的简单数值积分；参与信号来自同一来源的同一CAN报文；全部积分使用同一种计算间隔：都是实际帧间隔（`actual`），都是同一个固定间隔（`fixed`），或都是DBC周期（`dbc`）。用固定间隔或DBC周期时，计时驱动须是积分表达式引用的信号（未填写`driver`时程序自动选出的驱动就是这样），DBC周期取本次加载的DBC中该报文的周期；采用零阶保持（`zoh`），也没有规则、窗口或计算条件`condition`。

此外，信号绑定必须明确，信号是未提取枚举原码的普通数值，且未请求信号导出、追溯或完整性诊断。原帧导出走[直接导出](can-exports.md#export-path)时不影响这条路径，因为导出在分析读取结束后另读文件写出；改用逐帧导出时不进入这条路径。ASC、BLF、原始报文CSV及连续分卷共用这些条件。含条件的积分，以及多项积分混用实际间隔、固定间隔和DBC周期，使用不同的固定值或以其他报文的信号作计时驱动时，即使选中`reference`，也沿用通用计算流程。绑定不能证明适用时，在读取首帧前保留通用流程；运行失败直接报告。显式`reference`或`numpy`也使用对应的通用流程。


这里允许的表达式形式是信号引用、有限数值常量、`+`、`-`、`*`、`/`、一元负号、`abs`、兼容单位换算（`quantity`／`to_unit`）和 `to_float64`。每项计算必须实际依赖至少一个输入信号；引用派生表达式时，其内部每个运算也须符合这些条件。`clip`、`minimum`、`maximum`、`where`、`square`、`sqrt`、查表和宿主函数在各自支持的场景可以正常使用，但不进入这条积分路径。信号类型须为 `int64`、`uint64` 或 `float64`，且未启用枚举原码捕获。来源、通道、报文ID及帧型事实须能确定同一物理报文；从DBC成功推导的定位也有效，不要求为优化重复填写已能推导的选填字段。

使用同一份[两分卷配置](examples/continuous-parallel.yaml)，只替换 `calculations[0].expr`：

|表达式|数值后端|文件工作进程计算面积？|结果|
|---|---|---|---|
|`abs(power)`|`reference`|是，预算允许时|38 J|
|`power * 2`|`reference`|是，预算允许时|76 J|
|`clip(power, quantity(0,"W"), quantity(1000,"W"))`|`reference`|否，仍可并行读取和解码|38 J|
|`minimum(power, power)`|`reference`|否，仍可并行读取和解码|38 J|

声明派生信号 `twice_power = power * 2` 后引用它，表达式适用性相同。`explain.selected_backend` 和 `source_execution.read_process_limit` 分别说明后端与读取上限，不能据此判断是否由工作进程计算面积；能得到正确结果也不代表启用了这项优化。

符合上述条件的任务，若只有一个 ASC／BLF 来源、至少两个文件，还会自动把一部分工作交给文件工作进程，无需再加开关：

- 按先后读（`file_merge: strict_validation`、`move_to_follow`，或不写时按先后读）且`process_count`大于`1`：工作进程读取、解码、求表达式并计算文件内的积分面积；主进程处理文件交界，并按原始顺序累计面积。
- 按时间排（`file_merge: merge_by_time`，或不写时按时间排；`process_count`为`1`也适用）：工作进程读取、解码，并把本文件同一时刻的目标报文整理成一组；主进程等全部文件读完后，按时间和文件顺序合并各文件的组，再按与原路径相同的规则求值和累计。

两种方式都要求`auto`，不带查表声明，也未请求积分以外的计算或导出（走直接导出的原帧导出除外）；结果与原路径相同。原始报文 CSV、单文件，以及按先后读且进程上限为`1`的任务继续使用原路径。

这条并行积分路径会在读取首帧前核对预算，不合适时沿用原来的读取和计算方式。原路径也放不下，或读取开始后发生预算、数据或进程错误时，仍停止并报告；不会重扫数据来换一种算法。文件工作进程共用当前内存预算，不能按进程数分别重复分配。

这条路径只改变由谁计算，不改变积分含义。例如0秒4000W，0.12秒更新为4800W，0.30秒再收到一条功率报文后采集结束，信号一直有效：实际间隔的结果为4000×0.12＋4800×0.18＝1344J；固定间隔0.1秒时，每两条相邻的功率报文之间计一个间隔，最后一条之后不补尾段，结果为4000×0.1＋4800×0.1＝880J，与通用计算流程相同。DBC周期按同样方式计算，只是间隔取DBC中该报文的周期，例如周期为100毫秒时同样得880J。它不会自动改用DBC周期，也不改变[高性能积分器](fast-energy.md)直接累计逐条表达式贡献的含义。
