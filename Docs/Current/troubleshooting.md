# 故障排查

先确认失败发生在哪一步：安装、加载配置、读取输入、计算、读取结果或发布。保留完整异常链；CLI默认文字报告便于定位，`validate/explain --format json`用于程序读取。以下处理不会要求修改原始日志或覆盖既有结果。

<a id="api-errors"></a>
## Python调用：按失败阶段处理

PlanValidationError.diagnostics包含本次可确认的错误，单错也是一项；blocked_checks说明因无效依赖暂未检查的部分。每项同时保存path、message、code。path是配置字段位置，source是文件路径；二者不可混用。只打印`$.batch_version`不够判断问题，应保留message中的实际约束及code，存在时再展示行列与hint。

```python
from chronaxis import load_analysis_plan, PlanValidationError
try:
    plan = load_analysis_plan("analysis.yaml")
except PlanValidationError as error:
    for item in error.diagnostics:
        print(item.source, item.path, item.code, item.message, item.hint)
    print(error.blocked_checks)
    raise  # 保留原始异常链；不要把加载失败当成空计划继续运行
```

| 阶段 | 常见错误/结果 | 调用者应做什么 |
|---|---|---|
| 加载或构造 | PlanValidationError，含unknown_field等机器code | 根据path/message修正配置；有source/location时一同定位 |
| 静态检查 | ValidationReport.errors或execution_ready=False | 处理报告；validate不代表输入文件已读取 |
| 运行 | AnalysisError；`exc.__cause__`可能为SourceReadError、BudgetExceededError、ValueError等，也可能为None | 保留异常链，按读取/资源/表达式原因修正；不要吞成无事件 |
| 流式读结果 | ResultClosedError、ContributionsUnavailableError或暂存读取错误 | 在结果仍打开时读；缺贡献需要重新请求full运行 |
| 发布 | AnalysisError及其`exc.__cause__`，例如路径不是目录或文件写入失败；原因链可能为None | 检查结果目录写入权限并修正环境；结果未关闭时可重新发布，无需重读输入 |
| 批量 | 正常返回也可能有failed任务；基础设施异常可能带batch_report | 查jobs中的error_type/error_message/error_chain；保留已完成结果，对cleanup_pending调用close |
| 关闭 | 实际文件/资源关闭错误 | 保留结果或异常提供的清理对象，解除占用后重试close |

下面的片段接前面的`plan`加载代码。捕获运行或发布异常后，通过`exc.__cause__`读取被包装的原始异常；直接抛出的错误可能没有包装原因，此时为`None`。`AnalysisError`没有承诺名为`cause`或`diagnostics`的统一属性，详见[AnalysisRunner异常说明](public-api/AnalysisRunner.md#api-AnalysisRunner-run)。

```python
from chronaxis import AnalysisRunner, AnalysisError

try:
    with AnalysisRunner().run(plan) as result:
        result.write("results")
except AnalysisError as exc:
    print(type(exc).__name__, str(exc))
    if exc.__cause__ is not None:
        print(type(exc.__cause__).__name__, str(exc.__cause__))
    raise  # 保留异常链，不把失败当作空结果
```

KeyboardInterrupt/SystemExit表示取消，不应作为成功返回。异常链上的runner_cleanup_owner或analysis_result_cleanup_owner只在失败清理未完成时出现；检查属性存在后才调用其close，不假定每个错误都有这些属性。

## 环境与配置

计算项缺少`operation`时，先补计算方法。程序明确方法后才检查该方法需要的字段，不会要求你补其他方法才使用的`rule`、`window`或`q`。其他独立字段的错误仍会一并报告。

`condition_duration`缺少`duration_comparison`时，请按业务选择：`">="`包含恰好达到门槛的活动，`">"`要求严格超过。

规则被计算的`scope.rule`引用、或被改写报文的`when: {rule}`引用，却没有`selection_origin`时，请按业务选择：`onset`从条件首次成立算起，`confirmed`从持续确认算起；改写时两种起点改到的帧不同，见[when的起止](frame-edit.md#edit-when-span)。旧配置以前省略时等于`onset`，要保持原结果就补一行`selection_origin: onset`。


| 现象或错误 | 原因与检查 | 修正动作 |
|---|---|---|
| No module named chronaxis | 当前使用的 Python 不是安装 Chronaxis 的那个，或源码可编辑安装的目录已移动 | 改用虚拟环境里的 Python（写法见[安装页](installation.md#run-without-activation)）；仍不行时按原安装方式重新安装。 |
| 找不到numpy、ruamel.yaml或CAN模块 | 依赖装在其他环境，或安装时跳过了依赖 | 在运行任务的同一Python环境重新安装chronaxis；CAN依赖随正常安装提供。 |
| PlanValidationError，路径如`$.signals[0].source` | 字段缺失、类型不符或引用名称不存在 | 按source/行列/字段路径检查；source应等于sources[].name，不填文件路径。 |
| 重复键、未知字段或旧版本错误 | 配置结构不符合当前规则 | 合并重复映射，核对大小写与拼写；分析配置只接受整数4；旧配置须按当前字段和单位规则迁移，不能只改版本数字。见[配置版本](configuration.md)。 |
| YAML锚点/别名/标签被拒绝 | 当前语法不支持这些功能 | 使用普通映射/列表；共享定义采用[imports](imports.md)。 |
| `unit: 1`被拒绝 | YAML将1解析为数字，单位要求字符串 | 无量纲写`unit: '1'`。 |
| `found unknown escape character`、`expected escape sequence`或`Invalid \escape` | YAML或JSON的双引号里照抄了带`\`的Windows路径 | YAML路径不加引号或用单引号；JSON把`\`写成`\\`或用`/`。见[路径的写法](configuration-language.md#windows-paths)。 |
| `the path contains control characters (line break, tab)` | 双引号里的`\n`、`\t`等被读成了换行、制表符，路径被悄悄改了 | 同上；报错里写出了路径被读成的样子。 |
| `Argument error: --output has a quotation mark` | 命令行里带引号的路径以`\`结尾，Windows把结尾的`\"`当作引号字符 | 去掉路径末尾的`\`，例如写`"C:\my out"`。 |
| 表达式不合法 | 使用原始列名、Python任意函数或不允许的属性路径 | 先在signals绑定name，再按[表达式](expressions.md)语法填写；YAML true与表达式True属于不同层。 |

## 文件、时间与解码

| 现象 | 检查步骤 | 修正动作 |
|---|---|---|
| 配置校验通过但run提示文件/列不存在 | 静态检查没有读取业务文件；相对路径以声明文件目录为起点 | 用config origins查看声明位置；核对path、time_column、field的实际拼写。 |
| 连续文件时间回退，或交叠超过1秒的警告 | paths顺序错误，文件不属于同一次记录，或写了`file_merge: strict_validation`而分卷交界交叠 | 只有连续试验才放在同一来源。默认`file_merge: merge_by_time`按时间排，不会因交叠报错，ASC各卷从0重新计时也会自动对齐；分卷日期只记到整秒、交界处数值来回跳时改用`move_to_follow`，或用[逐文件start](inputs.md#file-start)写准确开始时刻。交叠超过1秒时先核对文件顺序和来源；两份文件几乎整段重叠时多半是同时录制的不同通道，见[合并分通道录制的文件](frame-convert.md#convert-channels)。不能任意增加时间掩盖回退。 |
| BLF按absolute读取时要求time.timezone | BLF文件头是不带时区的当地时间 | 写记录设备所在的时区，例如+08:00；要保持0.1.0及以前的结果写UTC。文件头无效时写[逐文件start](inputs.md#file-start)。 |
| 导出报`capture_date cannot be written`（不能再填capture_date） | 来源已带日期（ASC日期行，BLF、MF4文件头，或start） | 删去capture_date；需要整体平移写output_offset，见[导出的日期和时间](can-exports.md#export-time)。 |
| 读MDF、MF4时报错 | 装的是测量信号却按报文读，通道名写错，或文件用了不支持的写法 | 按[MDF的常见报错](mdf-files.md#mdf-errors)处理。 |
| 导出的BLF时间差了几个小时 | 原来用0.1.0及以前版本把文件头写成了UTC，或读取时把文件头时区声明错了 | 当前版本按原记录的当地时间写文件头；读取时把time.timezone写成记录设备所在的时区。 |
| 两来源不能联合计算 | time.time_type/time.clock/单位或偏移不能证明同一时刻 | 使用真实同步依据设置共同时间基准，见[时间同步](inputs.md)。 |
| CAN报文不能解码 | 通道、标准/扩展帧、FD标志、ID或DBC定义不相符 | 核对field中的channel、frame_id、signal和DBC映射；帧型通常自动识别，提示歧义时才补充is_extended或is_fd。再检查实际帧长度。 |
| 位段信号（`field.bits`）的数值不对 | 起始位、字节序或换算写错；高字节在前（`big_endian`）时`start_bit`是最高位 | 运行`chronaxis explain`，看该信号的版式行（占哪几个字节、哪几位、怎么换算），对照报文核对；整字节的量改用`byte`、`byte_count`的写法。见[核对写得对不对](signals.md#signal-bits)。 |
| 位段信号一直没有值：计算结果为空，用到它的规则在运行说明里写`no data for: 信号名` | 通道或报文ID不对；`only_if`没有一帧符合；或每一帧都比位段所需的字节短 | 用`chronaxis inspect`看这个报文ID在哪个通道、每帧几个字节；核对`only_if`里的字节序号（从0数）和值。 |
| ASC或原始CSV格式错误 | reader.version、列映射、分隔符或时间格式与文件不一致 | 对照[文本CAN输入](text-inputs.md)；结构错误不能靠partial解码策略跳过。 |
| 解码导出CSV的表里某些信号行数少、下面是空格子 | 每个信号的取值次数不同，各信号的行互不对齐；空格子表示这个信号的取值已经写完 | 不是缺数据；按每个信号自己的`seconds`列读，见[表的样子](frame-decode.md#decode-table)。 |
| 解码导出CSV里某些报文没有出现 | 报文不在这个通道的DBC里、通道没配DBC，或没写进`messages`、`signals` | 看摘要里的`not in the DBC`、`no DBC`、`not chosen`三行，按[屏幕摘要](frame-decode.md#decode-summary)补DBC或改选。 |
| 改写后的报文被接收方判为校验错误 | 没有打开校正，改过的帧计数器、校验码保持原值；或`protection`写的算法、字节不对 | 打开`fix_counter_checksum`并写`protection`；看摘要里`source file`一行的原文件核对，多于一半不符时算法或字节写错了，见[改写后校正计数器与校验码](frame-edit.md#edit-fix)。 |
| 打开校正后没被改写的帧也变了 | 原文件计数器接不上（丢帧，或几个分卷按时间排时在重叠处交错），接不上处以后的帧被重排 | 摘要写出重排了几帧；分卷改写时来源写`file_merge: move_to_follow`，不想动计数器时关掉校正。 |
| 按取值表或取值文件改写，一帧也没改到，摘要写`outside the table` | 表的时刻与报文对不上。常见的是原始报文CSV：0秒是当天0点，而表从0秒写起；或几个分卷截取导出的表写回整份记录 | 用`chronaxis can decode`导出要改的信号，照它的`seconds`一列写时刻，见[时刻怎么写](frame-edit.md#edit-time)、[几个文件与time列](frame-edit.md#edit-table-files)。 |
| 用取值文件写回后，信号的值大了或小了几十倍 | 表里是原始码，表头末尾却没有`raw`（0.6.0按原始码导出的表，或改表时删掉了），改写里又没有写`values: raw`，原始码被当成物理值 | 重新导出一份再改，或在这条改写里写`values: raw`；看摘要的`values written`，写对时是`code …`，见[用原始码写DBC信号](frame-edit.md#edit-values-raw)。 |
| 取值表里写了很多点，写出的值却没有变化那么快 | 改写不增加帧，两帧之间的点落不到任何一帧上，摘要写`unused points` | 改写改变不了报文的周期；见[哪些帧会被改](frame-edit.md#edit-hit)。 |
| 分析配置里按规则改写，一帧也没改到 | 规则是边沿类的时刻型事件，只改恰在那一刻的帧；或规则一次活动也没有 | 看摘要里那条改写下的提醒；要改事件前后几秒的帧，用窗口和`when: {window: 名}`，见[when的起止](frame-edit.md#edit-when-span)。 |

<a id="time-condition-errors"></a>
## 规则条件里的时间

写法的完整说明见[条件里的时间](expressions.md#time-conditions)。报错原文是英文，下表按原文里的关键句查找。

| 报错或现象 | 原因 | 修正动作 |
|---|---|---|
| `cannot be compared with == or !=` | 时间连续地走，“恰好等于某一刻”只在一个点上成立 | 写成一段，例如`"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"`。 |
| `can only be compared with a constant` | 时间做了运算，与信号或另一个时间名比较，或常量写成了算式（如`10*60`） | 每个时间名只与直接写出的常量比较；按分钟写`elapsed >= quantity(10, "min")`。 |
| `can only be combined with signal conditions by and, or and not` | 时间比较放进了`where(...)`，或与布尔值做了`==` | 用`and`、`or`、`not`把时间比较与信号条件连起来。 |
| `can only be used in rule conditions` | 时间写在了派生量、计算项或逐消息公式里 | 写进规则条件；计算项用`scope: {rule: 规则名}`取这条规则的活动。 |
| `is reserved for time conditions in rules` | 信号或派生量取名`time`、`elapsed`或`time_of_day` | 改名，例如`time_value`，并改掉引用它的表达式。 |
| `has only a time of day`、`is a time of day without a date` | `time`与`time_of_day`的写法弄反了 | `time`写带日期的日期时间；只比较每天的时刻用`time_of_day`。 |
| `is not one of the input files` | `"文件名@秒数"`里的文件不在这个来源里；几个来源时，也可能是规则按另一个来源换算 | 写这个来源的文件名，或用`time_source`指明有这个文件的来源。 |
| `with several input files write "FILE@SECONDS"` | 几个输入文件时只写了秒数 | 写成`"vol1.asc@3"`。 |
| `needs dates and times, but source … with relative times` | 相对时间的信号表、内存来源用了`time`或`time_of_day` | 改用`elapsed`（从第一条记录算起的秒数）；时间列本是日期时间的，把来源改成`time_type: absolute`。 |
| `has no time zone, and source … sets none` | 绝对时间的信号表、内存来源上，日期时间常量没写时区，来源也没写`time.timezone` | 在常量后写时区，例如`"2026-07-03 15:59:13+08:00"`，或给来源写`time.timezone`。 |
| `time_of_day needs the local time of day, but source … sets no time zone` | 绝对时间的信号表、内存来源没写`time.timezone`，只知道UTC时刻 | 给来源写`time.timezone`，例如`"+08:00"`。 |
| `time_of_day needs a fixed time zone` | 来源的`time.timezone`是地区名，偏移随季节变化 | 改成固定偏移，例如`"+08:00"`。 |
| `counts seconds within an ASC, BLF or MF4 file, but source … is a signal table` | 信号表、内存来源上写了`"文件名@秒数"`或只写秒数 | 写日期时间，或改用`elapsed`。 |
| 运行时报`has no date (no ASC date line)` | ASC没有日期行，不能写带日期的日期时间 | 改写`"文件名@秒数"`或`elapsed`。 |
| `write time_source to say whose recorded time they follow` | 条件里的信号来自几个来源，或条件里只有时间而配置有几个来源 | 在规则上写`time_source: 来源名`。 |
| `time_source is only used when a condition of this rule compares time` | 规则条件里没有时间，却写了`time_source` | 删掉`time_source`。 |
| `elapsed is counted from the first record of time_source …, so it is not read` | 规则比较了`elapsed`，`time_source`是信号表或内存来源，但没有结果用到这个来源的信号，它不会被读取（只比较`time`、`time_of_day`时不报这条） | 在条件或计算里用上这个来源的信号，或把`time_source`改成会被读取的来源。 |
| 运行成功但没有事件；运行摘要里这条比较注明`(before the data starts)`或`(after the data ends)` | 写下的时刻不在数据范围内：日期写错、12小时制与24小时制弄混，或记录仪把下午记成了am | 用`chronaxis inspect`看文件记录的起止时刻，按文件里记录的写法改，见[12小时制与24小时制](frame-convert.md#convert-range)。 |
| 运行摘要里`time_of_day`那一行写`never true` | 比较永远不成立，例如`time_of_day < "00:00"`，这条规则不会有活动 | 改写比较；跨零点的时段写成两段的“或”。 |
| 运行摘要里`time_of_day`那一行写`true all day, so it limits nothing` | 比较整天都成立，例如`time_of_day >= "00:00"`，写了等于没写 | 删掉这个比较，或改成真正要的时刻。 |
| 活动的起止与实际时刻差了整几小时 | `time`、`time_of_day`比较的是文件里记录的当地时间，不按电脑的时区换算；记录仪时钟本身不准时也跟着差 | 按文件里记录的时间写；时钟差已知时按已知的差改写常量。 |

## 结果为空或不完整

| 结果 | 如何解释与检查 | 后续动作 |
|---|---|---|
| value为空 | 查看operation、scope、status、reason、quality；没有样本、零长度、全未知和strict拒绝均可能为空 | 先确认请求范围与观测范围，再检查信号valid_for、无效值、条件。不要改成0掩盖原因。 |
| status=partial | 只算出所需范围内可确认的部分 | 对照[部分结果](execution.md)判断是否接受；调整policy不会补回原始观测。 |
| 没有事件 | 条件未持续够久、没有已知边沿、有效期不足或阈值/单位错误 | 检查规则类型和minimum_duration/emit_initial；用小段可手算数据复现。 |
| `transition`规则没有事件，但数据里看得到从A到B | 中间隔着别的值（哪怕一帧）；两帧之间超过了信号的有效期，信号先过期了；或者起始、目标状态没有保持够`from_minimum_duration`、`to_minimum_duration` | 导出这个信号（`outputs.signal_csv`）逐帧看跳转前后的取值与间隔；有效期太短就把`valid_for`调大；不要求保持时去掉两个时长。只想找“变成B”而不管之前是什么，用`rising_edge`。 |
| `to_no_data`规则没有事件，但报文确实断过 | 断的时间没有超过信号的有效期；断在记录末尾（记录结束不算掉线）；或者断之前不处于`from_condition`的状态 | `chronaxis explain`看这个信号的有效期；掉线时刻是“最后一帧加有效期”，记录要持续到这之后才能判定。 |
| 事件报告里文件一栏是`not available for this source type` | 来源是信号CSV、MDF里的测量信号、原始报文CSV或内存，这一版不做文件定位 | 报告的其余内容照常可用；要定位到文件，请用ASC、BLF或MF4报文来源。 |
| 请求配对indeterminate | 等待期间条件未知，或观测提前结束 | 核对响应来源覆盖与valid_for，不能直接报告设备无响应。 |
| 覆盖字段缺失 | minimum_coverage省略或为0，或操作不属于相关时间统计 | 查看实际行模型；公开摘要不提供三个数值覆盖率。 |
| ContributionsUnavailableError | 运行时未保存逐消息贡献 | 确有需要时设outputs.contributions: full并重新运行。 |
| iter_input_trace报AnalysisError | 未开启输入追溯 | 设diagnostics.trace: true后重新运行；它不等于全日志备份。 |
| ResultClosedError | 结果或游标已关闭/正在关闭 | 在AnalysisResult的with范围内完成读取；游标用try/finally显式close，不支持直接对游标使用with。 |

## 资源与发布

| 错误 | 原因与处理 |
|---|---|
| BudgetExceededError | 按异常资源项区分内存、结果缓冲或暂存磁盘；可减小batch_rows/result_buffer_rows，或在确认资源足够后调整对应配额。状态本身需要的内存未必随批次减小。 |
| 输出路径不可用 | 已有目录可以复用；若该路径是文件、不可写或位于受保护位置，选择可写目录。程序用时间后缀避免覆盖旧文件。 |
| 发布目录位于自有工作目录内 | 默认close会清理该工作目录；把正式输出放在工作目录外。 |
| 平台能力不足导致运行或发布失败 | 查看原异常链，再对照[安装说明的Linux平台条件](installation.md#linux-platform)核对。静态校验遇到无法确认的能力时只给出warnings，不改变配置有效性；实际启动及发布时仍会检查。发布时的EINVAL也可能来自无效的路径组合，不能仅凭它认定文件系统不支持。 |
| metadata.device_label校验失败 | 省略该字段即可使用pending；需要记录设备时填写非空文本，如lab-pc或试验台一号。空值、全空白及非字符串无效，见[导出说明](exports.md)。 |
| 暂存格式损坏或读取OSError | 停止使用该结果，保留异常及必要现场，检查文件访问和磁盘；不要吞掉异常当作空表。 |
| HTML报告里没有曲线 | 先看报告的`Notes`：内存预算或暂存额度不够时不画，并写明是哪一项；配置没有规则、规则条件里没有信号、写了`curves: false`时本来就没有。见[事件曲线](html-report.md#report-charts)。 |
| 不想要HTML报告 | 命令行加`--no-report`，或在分析配置里写`outputs.html_report: false`；其余输出不变。见[不想要报告](html-report.md#report-off)。 |
| 批量返回报告但部分任务失败 | 查看CLI返回report路径中的每个任务的状态、错误与输出路径；修正失败项后独立重跑，同目录重跑会生成另一批时间文件名。 |

需要保留现场时，在下一次复现配置中设置`diagnostics.retain_work: true`；需要输入位置时再单独开启trace。记录配置、命令、错误链、运行清单和可共享的最小合成输入，以便重现。

## 高性能积分器的会话失败

fast run的任一分卷失败都会终止本次会话，不发布正常成功汇总。先用fast validate或fast explain检查配置；它们不代替实际读取验证。

|现象|检查与处理|
|---|---|
|进程数无效或嵌套进程被拒绝|execution.process_count填写正整数；独立batch模板内省略该字段或填1，批量并发在根级process_count设置。|
|目标报文时间回退|核对文件时间、通道和目标ID。按时间排（merge_by_time）时检查各分卷目标候选报文，范围外记录也检查；不要通过平移时间或去重隐藏问题。|
|必要暂存额度不足|按时间排的多文件归并需要暂存全部贡献。根据输入规模提高execution.spool_quota_bytes及可用磁盘；删除已读暂存不返还累计额度。|
|后续文件预读暂停|按先后读时可选预读额度不足会暂停，轮到该文件后直接读取；通常只影响速度。实际写盘失败仍会终止会话。|
|贡献块缺失、损坏、重复或worker退出|保留完整异常链，核对磁盘和进程环境后重新运行；不使用残留文件作为完整结果。|
|Python主动取消|cancel_event.set()后run抛InterruptedError；本次进程和暂存会回收，不发布成功清单。|

字段默认值、可运行配置和状态解释见[高性能积分器](fast-energy.md)。
