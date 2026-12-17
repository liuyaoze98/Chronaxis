# 连续记录的多进程读取

同一次充电或试验分成多个 ASC/BLF 文件时，把这些文件放在同一个 `sources` 来源中，用 `execution.process_count` 设置文件工作进程上限。工作进程读取、解析和 DBC 解码；主进程保留跨文件的分析状态，最终得到一套会话结果。切换文件不会结束事件，也不会重新开始积分。

例如一段充电记录分成十个文件，配置最多 4 个工作进程可让多个文件同时读取和解码，最终仍输出这一段充电的结果。满足[下述积分条件](#parallel-integrals)时，普通分析的工作进程也会计算文件内积分。只需同帧逐报文累计时，还可选择[高性能积分器](fast-energy.md)，其工作进程计算单帧贡献。

各分卷的行时间都从0重新开始、放进CANoe一起回放时曲线叠在一起的，可以用[报文文件转换](frame-convert.md)另存一份：默认每个分卷写一个文件，时间接着往下走；分析配置里的原始报文导出写`split: true`也一样，见[分卷导出与在CANoe里回放](can-exports.md#export-split)。

## 最小可运行配置

下载完整的 [continuous-parallel.yaml](examples/continuous-parallel.yaml)，与随册 `data/can/session` 和 `teaching.dbc` 一起使用。从 examples 目录运行：

```powershell
chronaxis validate continuous-parallel.yaml
chronaxis explain continuous-parallel.yaml
chronaxis run continuous-parallel.yaml --output session-result
```

```yaml
config_version: 4                   # 选择分析配置结构版本；填写整数4
dataset:                            # 定义本次分析的身份与可选时间范围
  name: continuous_charge           # 命名整个会话，不为每个文件建立新会话
sources:                            # 列出输入来源；本例只有一个连续CAN来源
  - paths:                          # 按列表顺序接续这些记录文件
      - data/can/session/part1.asc  # 本来源的第一个分卷
      - data/can/session/part2.asc  # 同一会话的下一个分卷
    dbc_by_channel:                 # 指定各通道解释报文字节所需的DBC
      '1': data/can/teaching.dbc    # 通道1使用此相对路径的DBC
signals:                            # 定义计算可以引用的信号
  - name: power                     # 为输入功率取分析名称
    field:                          # 在DBC中定位信号
      frame_id: '0x100'             # 信号所在报文的ID
      signal: Power                 # DBC中的信号名称
    valid_for: 3s                   # 每次有效更新最多沿用3秒，超时后值未知
calculations:                       # 列出要得到的计算结果
  - name: energy                    # 命名能量结果
    operation: integral             # 将功率乘实际持续时间后累计
    expr: power                     # 使用上面已定义的功率信号
execution:                          # 设置本次分析的执行方式及资源
  process_count: 4                  # 最多4个文件工作进程，另有主进程
```

本例写 `4`，但只有两个输入文件，因此最多使用两个文件工作进程。`4` 是推荐起点，省略时程序仍默认 `1`；只有一个文件时，调高上限不会把该文件拆开。

第一个文件在 0、1 秒提供 2、4 W，第二个文件在 3、4 秒提供 8、10 W，来源观测到 6 秒。1～3 秒跨越文件边界，仍使用 4 W：总能量为 `2×1 + 4×2 + 8×1 + 10×2 = 38 J`。例子中每个有效值都在 3 秒有效期内。

运行完成后，从本次完成清单的 `outputs` 定位会话结果 CSV，查看第一条记录：`energy (J)` 应为 **38**，同一行的 `energy status` 为 `complete`（完整），说明列 `energy note` 为空。单位已写在数值列名中。`explain` 中的 `source_execution` 应列出两个文件和最多两个读取进程；这表示计划上限，不是测量出的加速倍数。

<a id="parallel-integrals"></a>
## 哪些积分也在文件工作进程中计算

普通分析可把同一会话的文件内积分分给工作进程。沿用上面的 `process_count: 4`，不需要增加配置开关。适用条件是：

- 一个 ASC／BLF 来源，至少两个连续文件，按需解码；按先后读时工作进程上限大于 `1`，按时间排时上限为 `1` 也适用（两种读法见[文件的时间如何接续](#file-merge)）。
- 使用默认的 `backend: auto`，所有计算都是同一物理报文中数值信号的简单会话积分，允许算术和 `abs` 等[明确列出的表达式形式](execution.md#integral-path-conditions)，派生表达式内部也须符合。`clip`、`minimum` 即使选择 `reference`，仍由主进程计算。
- 全部积分使用同一种计算间隔（都是实际帧间隔 `actual`、都是同一个固定间隔 `fixed`，或都是DBC周期 `dbc`；后两种的计时驱动须是积分表达式引用的信号）和零阶保持 `zoh`，也不带规则、窗口、计算条件、查表或会话积分以外的分析任务。
- 未请求信号导出、追溯、完整性诊断。原帧导出走[直接导出](can-exports.md#export-path)时不影响，改用逐帧导出时不适用。完整的数值与绑定条件见[计算实现](execution.md#integral-path-conditions)。

按先后读时，工作进程求表达式，并计算每个文件内部各时间段的积分面积；主进程处理前一文件末尾与后一文件开头之间的状态，再按原始顺序累计面积。按时间排时，工作进程把每个文件同一时刻的报文整理成组；主进程在全部文件读完后按时间合并各文件的组，再求值和累计。它仍是一项连续分析；不要拆成独立批量任务后相加。

预算不适合此方式时，在读取首帧前沿用原路径。单文件、按先后读时的单进程、显式 `reference`／`numpy` 及其他分析组合保持原来的处理方式；这不代表这些组合不能进行普通分析。

<a id="file-merge"></a>
## 文件的时间如何接续

`sources[].file_merge` 决定同一来源的几个文件在时间上怎么接。它与进程数分别设置；增大进程数不会自动排序、移动时间或删除重复报文。

下面用同一个例子说明三个取值。`a.blf`、`b.blf`是一次记录切出的前后两卷。记录仪只把每卷文件头的开始时刻记到整秒，所以按文件里记下的时间，`b.blf`的第一帧比`a.blf`的最后一帧还早0.2秒，两卷在交界处“交叠”了0.2秒：

```text
文件里记下的时间（从左到右变晚）
a.blf  |aaaaaaaaaaaaaaaaaaaa|
b.blf                    |bbbbbbbbbbbbbbbbbbbb|
                         |--| 交叠0.2秒
```

|取值|做法|上例的结果|什么时候用|
|---|---|---|---|
|`merge_by_time`（默认）|所有文件的报文按记录时间排在一起，文件时间不改。|交叠的0.2秒里两卷的报文交替出现：同一个周期报文在这段里出现两遍，数值在两卷之间来回跳，在CANoe里看就是“波动”。|各文件时间不交叠的分卷；同时录制的不同通道的文件（见[分通道录制的文件合成一个](frame-convert.md#convert-channels)）。不写`file_merge`时就是它。|
|`strict_validation`|按`paths`给出的先后一个接一个读，文件时间不改；后一个文件开头比前一个结尾早就报错停止。|报错：`b.blf`开头比`a.blf`结尾早。|要求分卷严格首尾相接、出现时间回退就报错时。目录和通配符先按自然文件名顺序展开。|
|`move_to_follow`|按先后把后一个文件整体挪动，让它的第一帧排在前一个文件最后一帧之后1微秒，再一个接一个读。|`b.blf`整体往后挪0.2秒加1微秒，接在`a.blf`后面，报文不再交替。|分卷的日期只记到整秒、交界处交叠或留下空档时。|

三种取值的结果：

```text
merge_by_time
out    |aaaaaaaaaaaaaaaaaaabababbbbbbbbbbbbbbbbbb|
                           交叠部分a、b两卷的报文交替出现

strict_validation
out    |aaaaaaaaaaaaaaaaaaaa|
                           读到b.blf的第一帧时报错，不发布结果

move_to_follow
a.blf  |aaaaaaaaaaaaaaaaaaaa|
b.blf                       |bbbbbbbbbbbbbbbbbbbb|
                           b.blf整体往后挪，第一帧在a.blf最后一帧之后1微秒
```

**move_to_follow怎么挪**：第一个文件不动；从第二个文件起，平移量＝前一个文件（已挪过的）最后一帧时间＋1微秒－本文件第一帧时间，所以逐个文件累计。前后之间有空档时平移量为负，文件往前挪、空档被合拢。有日期的文件，写出的报文时间一起挪；没有日期的ASC也能用。运行开始时只读每个文件开头和结尾的几帧（BLF只解压最后一个数据块），十个约百万帧的BLF共约0.5秒。每个文件挪了多少写在运行清单的`file_merge_notes`、转换记录和终端摘要里，例如：

```text
move_to_follow: can_20260703155853_CS_2.blf moved by +0.152403 s
```

用户选了就照做，不加限制；下列情况照样执行，另写一条英文警告，提醒核对：

|情况|警告的意思|
|---|---|
|文件开头时刻有小数秒|文件的时间可能本来就准，挪动未必对|
|`move_to_follow`把文件往前挪|前后之间本来有空档，挪动把空档合拢了|
|`move_to_follow`把文件往后挪了超过1秒|多半文件顺序不对，或文件不属于同一次记录|
|文件没有日期|只能按文件里的秒数接|
|`merge_by_time`下相邻两个文件交叠超过1秒|多半文件顺序不对，或文件不属于同一次记录|

**不写`file_merge`时**按`merge_by_time`处理，另有几条细则：

- 只有一个文件时直接读。
- 有ASC文件没有日期，或同一来源里BLF与ASC混用时，各文件的时间不能相互比较：按给出的先后读（与`strict_validation`相同，时间回退照样报错），并写一条英文说明。
- 纯BLF且文件头记下的起止时刻都不交叠时按先后读，结果与按时间排相同，只是省去归并。
- 下面三种情况做不到按时间排：一个分析里有多个来源、独立批量任务内、`reader.decode_scope: all`。这时没写`file_merge`会报错，提示改写`strict_validation`或`move_to_follow`；写了`merge_by_time`同样报错。

显式写`merge_by_time`时总按时间排（单个文件也是），结果与不写相同，进程与暂存的情况见下文。原来的取值`concatenate`、`time_order`已改名为`strict_validation`、`merge_by_time`，`auto`已删除；写旧名时报错并提示新名字。`validate`与`explain`不读日志，`explain`对没写的情况只说明规则。

下文说的**按先后读**指`strict_validation`、`move_to_follow`以及不写时按先后读的几种情况；**按时间排**指`merge_by_time`实际按时间归并的情况。

两个文件都从 0 秒计时不证明它们同步。已知时间偏移应按[来源时间配置](inputs.md)明确填写；没有依据时先核实采集记录。每个分卷都带日期时，`time_type: absolute`按各自日期自动接续。relative时，BLF沿用文件头的日期时刻，分卷自动接上，不要再写offset，否则时间会被平移两次。ASC相对时间多文件、且没有写任何逐文件`offset`或`start`时，运行开始会读每个文件开头到第一条计时行：各卷从自己的日期行重新计时，就按“本卷日期−首卷日期”自动补逐文件偏移，与按报错建议手写`offset`的结果相同；各卷的行时间接着测量开始计时（首条报文更贴近首卷日期），就不补，避免平移两次。补了偏移时运行清单写明每卷补了多少秒。写了任何逐文件`offset`或`start`时完全按所写的执行。日期只写到整秒的分卷交界可能重叠不到1秒，默认按时间排时交界处两卷的报文会交替出现，可改用`move_to_follow`把各卷首尾接上；也可依据采集记录用[逐文件start](inputs.md#file-start)写出准确开始时刻（不能用读出的首帧时间代替），详见[ASC连续分卷](text-inputs.md#asc-time)。逐报文累计保留每条报文的贡献。普通信号则合并同一信号、同一时刻的等价更新：归一化后的值、值类型、有效性、质量及捕获的枚举原码均须一致。只有更新发生冲突时，才由 `same_time_policy` 决定：`error` 报错，`last_by_sequence` 取来源顺序最后一条。不能只凭原报文字节相同判断信号更新等价。

[continuous-time-order.yaml](examples/continuous-time-order.yaml)给出相对完整的配置：两个文件各自有序但彼此交错，明确选择 `merge_by_time`，仍得到 38 J 和一段跨文件活动。配置增加共享内存、磁盘配额和事件规则，所有引用均已在文件中定义。

## 进程数、接口和支持范围

|设置|填写规则与作用|
|---|---|
|`execution.process_count`|正整数，默认 `1`。不接受 0、负数、小数、文本、布尔值或 `null`。表示本任务共用的文件工作进程上限，不包含主进程；实际数量不超过输入文件数。不会根据 CPU 数量自动增加。|
|普通 CLI `--process-count`|适用于 `run`、`validate`、`explain`。显式值覆盖配置，只影响本次调用。|
|`AnalysisRunner.run/validate/explain(..., process_count=...)`|仅关键字参数。`None` 沿用计划；正整数覆盖本次上限，不修改原计划。非法覆盖抛 `ValueError`。|

当前并行读取和时间归并支持一个 CAN 来源，格式为 ASC、BLF 或两者混合，并采用按需解码（ASC或混合来源须省略 `reader.decode_scope`；[字段可填范围](inputs.md)）。多个来源、CSV/内存来源或 `all` 解码会在执行前被拒绝；这些任务可以继续使用默认单进程接续路径。独立批量任务的工作进程内不能再建立文件池；一次连续分析请直接调用普通 `run`。

进程上限 `1` 且按先后读时，纯 BLF、ASC和混合来源均在当前进程读取与解码，不另建文件读取工作进程。按时间排且读取进程上限为 1 时：纯 BLF 来源在当前进程同时打开各文件，按时间在内存中归并，不建文件读取工作进程，也不写归并暂存；含 ASC 的来源，以及只做会话积分、由 `auto` 自动交给文件工作进程完成积分的计划（见[执行与后端](execution.md)），仍使用一个文件工作进程。上限大于 1 时，按时间排都使用文件工作进程。由文件工作进程读取并按时间归并时，各文件的记录先放在内存里，超出内存预算（`memory_budget_bytes`）八分之一的部分才写归并暂存；带逐消息计算、输入追溯或完整性诊断的计划，原帧导出改用[逐帧导出](can-exports.md#export-path)的计划，以及由 `auto` 交给文件工作进程完成积分的计划，全部写归并暂存。`explain` 的 `source_execution` 给出文件数、归并方式、读取进程上限和是否可能写归并暂存；这是静态声明，不是实测运行进程数，也没有扫描日志来证明时间有序。

```powershell
chronaxis validate continuous-parallel.yaml --process-count 4
chronaxis explain continuous-parallel.yaml --process-count 4
chronaxis run continuous-parallel.yaml --process-count 4 --output session-result
```

Python 中在主函数保护内启动实际运行，适用于 Windows 的多进程启动方式：

```python
from chronaxis import AnalysisRunner, load_analysis_plan

def main():
    plan = load_analysis_plan("continuous-parallel.yaml")
    with AnalysisRunner().run(plan, process_count=4) as result:
        result.write("session-result")

if __name__ == "__main__":
    main()
```

## 资源、失败与性能

按先后读时允许后续文件有限预读，满缓冲时等待。使用文件工作进程按时间排时，等全部文件读取成功后进行有界归并：各文件已校验的记录先放在内存里，超出内存预算八分之一的部分写入本次临时目录（上文列出的几类计划全部写入）；临时磁盘成本受 `execution.spool_quota_bytes` 的累计额度约束。文件多时，每个归并输入还需要缓冲空间，额度不足会停止。

工作进程的受管理解码、积分空间、传输缓冲和主进程状态共用 `memory_budget_bytes`，不是每个进程分别获得这份额度。Python 和第三方库的实际内存仍可能高于这项管理估算。读取前选择较省预算的路径不等于忽略资源限制；原路径仍放不下或运行中超限时会报错。输入错误、工作进程崩溃或取消也不能作为正常文件结束；不会发布缺少后续文件的正常结果。关闭会回收本任务的进程及归并暂存，保留原始文件和已发布结果。

更多进程不保证更快。按先后读可能受当前文件速度限制，使用工作进程按时间排要等全部文件读完才开始计算，数据量大时还有暂存读写；并行积分仍需主进程处理文件边界和原序累计。用相同输入、计算、输出和归并方式比较 1/2/4/8，并计入完整运行时间；不要用多次独立试验的批量耗时替代一次连续会话的耗时。
