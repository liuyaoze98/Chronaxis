# 数据来源



`sources`位于配置根级，是来源对象的列表。每项说明从哪里读取数据、怎样解释原时间；只有一个来源时，不必填写来源名或`signals[].source`。BLF、ASC、MF4由文件扩展名识别；填日志路径和DBC后，再配置[信号绑定](signals.md)。分析对象和请求范围由[dataset](dataset.md)控制。

程序中负责打开来源、读取记录并解释内容的组件称为读取器。`source_type`选择它要处理的格式：CSV物理量列先由文本解析成值，CAN报文字节先按DBC解码成物理量。后续`signals`把得到的值命名、按需换算并检查有效性。因此“原始值”须结合阶段理解：信号字段中的原始值已经完成CSV解析或DBC解码，不一定是文件里最初的文字或字节。

## 选择输入格式

|你已有的数据|是否填写source_type|还需要什么|
|---|---|---|
|BLF、ASC或MF4报文日志、连续日志目录|不填；按扩展名识别，也允许混合格式|DBC与要使用的报文ID/信号名|
|每行有时间和信号列的CSV|填写signal_csv|时间列、时间单位、信号类型和单位|
|含ID和十六进制字节的原始CSV|填写raw_can_csv|DBC、时间格式，以及时间/ID/数据列的映射|
|测量软件录下物理量的MDF、MF4文件（没有报文，不需要DBC）|填写signal_mdf|通道名；写法见[读写MDF、MF4文件](mdf-files.md#mdf-signals)|
|Python中已整理好的时间和值|填写memory|内存记录及信号定义|

AnalysisRunner支持表中的BLF、ASC、MF4、原始CAN CSV、信号CSV、测量信号文件和内存来源，也支持默认的`asc_or_blf`来源：按扩展名识别ASC、BLF和MF4（`.mf4`、`.mdf`），同一来源可依次读取几种格式。一个MF4文件里装的是报文还是物理量，用[`chronaxis inspect`](mdf-files.md#mdf-inspect)看。`signal_csv`专门读取已解码的物理量列；它不能直接把报文字节当成电压或电流。

同一来源有多个ASC、BLF或MF4报文文件时，`execution.process_count`可以让不同文件并行读取和解码，再按选定顺序送入同一个分析会话；CSV、内存、测量信号和多个来源联合分析保持1，多次独立试验用[批量任务](batch.md)并行。取值和适用条件见[连续记录多进程](continuous-files.md)。

### 先运行一个完整任务

优先从[BLF／ASC快速开始](quickstart.md)运行随附的ASC日志和DBC，核对38J的能量。相同配置可将路径替换为自己的BLF，或者整个日志目录，无须中间转换成CSV。

```powershell
chronaxis run analysis.yaml --output can-result
```

从随册examples目录执行，结果目录可以重复使用，文件名自动增加时间后缀。[CSV最小配置](examples/input-csv-minimal.yaml)和[内存最小配置](examples/input-memory-minimal.yaml)分别用于已经解码的信号表和程序内记录，不是CAN分析的前置步骤。

[时间平移示例](examples/input-csv-offset.yaml)专门演示已知2秒偏移：原0秒变成2秒，能量仍为38J。多来源只有在确知同步关系时才设置共同clock与offset，默认值不自动校时。

下面的字段表用于把示例换成自己的输入。除明确标注可为null的字段外，不把null当作省略；未知字段或错误结构在加载计划时拒绝，文件不存在、表头不符和无法解析的单元格在读取时报告。

## 来源对象的共同字段

表中字段均相对于`sources[]`，例如`paths`的完整路径为`sources[].paths`，表示sources列表中每个来源的paths。点号和`[]`用于说明层级，不是要照写的键名。每项放在sources数组中。YAML结构见[配置说明](configuration.md)。ASC和原始CSV的专用读取字段另见[文本输入](text-inputs.md)。

|字段|数据类型|必填|默认值|填写内容与作用|
|---|---|---|---|---|
|name|字符串|否|source_1、source_2等|给来源取计划内唯一名称。只有一个可用来源时，signals.source也可省略；多个候选时必须明确选择。|
|source_type|字符串|否|asc_or_blf|默认按扩展名识别ASC、BLF和MF4，可混合读取。仅要ASC可填can_asc，仅要BLF可填can_blf，仅要MF4可填can_mdf（扩展名为`.dat`的报文文件必须填）；MDF、MF4里的测量信号必须填signal_mdf，CSV必须明确signal_csv或raw_can_csv，内存必须填memory。|
|file_merge|字符串|否|merge_by_time|同一ASC、BLF、MF4报文来源的几个文件在时间上怎么接。merge_by_time：所有报文按记录时间排，文件时间不改，要求文件内部所需记录有序；strict_validation：按paths先后一个接一个读，后一个文件开头比前一个结尾早就报错；move_to_follow：后一个文件整体挪到前一个后面，第一帧在前一个文件最后一帧之后1微秒。不写时按merge_by_time处理，另有细则：单个文件、各文件时间不能相互比较（有ASC或MF4没有日期、几种格式混用）时按先后读；多来源、批量任务内、`reader.decode_scope: all`时报错，提示改写strict_validation或move_to_follow。旧取值concatenate、time_order、auto报错并提示新名字。不能填null；CSV、memory和signal_mdf不支持此字段。进程数单独由execution.process_count控制。时间轴示意图与完整说明见[文件的时间如何接续](continuous-files.md#file-merge)。|
|time|对象|否；CSV仍需声明时间单位|relative；CAN/内存单位s|组织时间类型、单位、共享起点和偏移。缺省来源起点相互独立，不自动宣称多个来源同步。|
|metadata|对象|否|`{}`|记录本来源的说明信息。项目可自行填写键和值，例如采集仪型号；空对象或省略不增加说明。这里的键不会作为额外读取选项执行。|
|path|路径文本或路径列表|文件来源须与paths二选一|无|可填文件、目录或通配符；与paths使用相同选择规则。通常统一使用paths；memory不填写。|
|paths|路径文本或路径列表|文件来源须与path二选一|无|可填单文件、目录、通配符或显式列表，展开后为1～4096个文件。每个目录或通配符条目内发现的文件自然排序，显式列表条目保持原顺序，不再将全部条目混排；默认来源（ASC、BLF、MF4）、显式can_asc、can_mdf、signal_mdf和raw_can_csv的每项也可用{path: 文件, offset: 2s}；其中除raw_can_csv外，每项还可写start（见[逐文件开始时刻](#file-start)）。signal_csv与显式can_blf不接受逐文件offset或start。多个文件在时间上怎么接见file_merge项，默认按记录时间排（merge_by_time）。|

用load_analysis_plan加载时，相对路径以配置文件所在目录为起点；用AnalysisPlan.from_dict构建时，以传入的base_dir为起点，未传则用当前工作目录。Windows路径照常写即可，但YAML里不要用双引号括起只写一个`\`的路径，见[路径的写法](configuration-language.md#windows-paths)。

## 目录与连续文件

下面是修改片段：以[analysis.yaml](examples/analysis.yaml)为基础，用自己的日志目录和DBC替换根级`sources`列表，并在根级`execution`中设置`process_count`。其他数据集、信号和计算段保留；目录与DBC须实际存在，DBC中须有配置引用的信号。

```yaml
sources:                # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: data/can     # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
    dbc_by_channel:     # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': network.dbc  # 为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串
execution:              # 与sources并列，控制本次分析的执行方式
  process_count: 4      # 最多4个文件读取工作进程；实际不超过文件数
```

目录内 `part1.asc、part2.blf、part10.asc`最多由3个工作进程读取，主进程仍按1、2、10接续处理，保留跨文件信号和事件状态。只取ASC可写`paths: data/can/*.asc`；需要子目录时明确写`data/can/**/*.asc`。空目录或无匹配文件报错，不静默跳过。显式列表`[part10.asc, part2.asc]`保持原顺序。

通配符末尾明确写成 `.asc`、`.blf`、`.mf4`、`.mdf`、`.csv` 或 `.txt` 时，扩展名匹配忽略字母大小写。例如 `data/can/*.asc` 也能找到 `part10.ASC`，`*.bLf` 也能找到 `.BLF` 文件；仍按来源类型筛选格式。文件名主体、目录名和其他通配符继续按操作系统的匹配规则处理，不能据此把整个路径视为大小写无关。需要递归查找时仍须显式写 `**`。

文件之间有已知时间偏移时，把它与文件写在一起，例如`paths: [{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]`；偏移叠加来源的time.offset。逐文件偏移适用于默认来源（ASC、BLF、MF4）、显式can_asc、can_mdf、signal_mdf和raw_can_csv；signal_csv与显式can_blf只支持来源统一的time.offset。适用来源也可写offsets数组，但不能与文件对象中的offset同时声明。独立试验要分别运行，见[批量任务](batch.md)。

<a id="file-start"></a>
ASC的日期行、BLF和MF4的文件头记下了文件开始的日期时间。它写错了、或者文件根本没有日期时，可在文件项中用start给出准确的开始时刻，例如`paths: [{path: CS_2.blf, start: '2026-07-03 15:59:06'}]`。start写不带时区的当地时间，格式为`YYYY-MM-DD HH:MM:SS`，可带最多9位小数，日期与时刻之间也可写`T`；时区写在来源的`time.timezone`。它替代文件自带的日期：导出按它写出原记录时间，`time_type: absolute`时按它换算UTC；relative的分析时间不变。只含BLF的来源写了start时，程序自动按ASC/BLF连续来源读取。常见用途：

- 记录仪把下午时刻写成不带PM的12小时制，例如文件名是15:58:53开始，BLF文件头却是03:59:06。
- 转换工具把日期行写成转换文件的时刻，而行首时间又是一天中的秒数。
- 没有日期行的ASC要按absolute读取，或要导出成BLF。

### time的全部字段

下表位于`sources[].time`内，例如`unit`完整写作`sources[].time.unit`。这不是信号的`signals[].unit`。

|字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|time_type|字符串|否|relative|选择输入时间从哪里开始计数。采集启动后经过的时间填relative；带日期或从1970-01-01 UTC起算的时间填absolute。查采集软件时间设置，不能仅根据数字大小判断。|
|unit|字符串|CSV需要；CAN/内存可省略|CAN/内存s|声明时间列数字的单位或日期文本格式。s秒、ms毫秒、us微秒、ns纳秒、ISO8601日期文字；值来自文件格式说明。例如CSV的5000和ms表示5秒。BLF固定s；ISO8601用于absolute。|
|clock|字符串|relative可省略；absolute不填|来源专属名称|为相对计时的共同零点命名。根据同步记录命名，例如test_button表示同一次试验按钮触发；同名只表达已经同步的声明，不会移动记录时间。|
|offset|时间字符串|否|`"0s"`|给换算后的输入时间统一加一个偏移。根据校时结果填写，可正可负；CSV比共同零点提前2秒开始则填-2s，原5秒变为共同3秒。0s或省略不平移时间。|
|timezone|字符串；signal_csv/memory还允许null|按来源与时间格式决定|不补时区|只为绝对时间提供所需时区。signal_csv/memory可用系统支持的地区名或固定偏移；ASC、BLF与原始CSV仅支持UTC或±HH:MM。ASC日期行与BLF文件头都是不带时区的当地时间，absolute时必须填写记录设备所在的时区；MF4一般在文件头记了世界时间，可以不填，见[几个文件与时间](mdf-files.md#mdf-files-time)；要保持0.1.0及以前BLF的结果，BLF填UTC。原始CSV的iso8601文字无时区时也要填写。relative以及原始CSV numeric不填写。|

字段位置统一为`sources[].time.timezone`，但允许值依输入格式而异。ASC/原始CSV显式null无效；signal_csv/memory的null表示不补时区。已有时区的日期按其中偏移解释，不再使用分钟整数形式。

## CAN：来源与信号定位

第一段放入`sources`列表，第二段放入`signals`列表。需要实际的trial.blf和network.dbc；字段定位必须与DBC相符。

应用位置：在自己新建的分析文件根级加入或替换`sources`；代码已包含父键，存在同名列表时整体替换，不要把父键再嵌入列表项。把示例中的文件名换成自己的CSV、DBC或CAN数据路径；本块本身不是完整任务。

```yaml
sources:                # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - path: trial.blf     # 指定单个输入文件；相对路径从本配置文件所在目录计算
    dbc_by_channel:     # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': network.dbc  # 为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串
```

应用位置：在自己新建的分析文件根级加入或替换`signals`；代码已包含父键，存在同名列表时整体替换，不要把父键再嵌入列表项。本块本身不是完整任务。

```yaml
signals:                   # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: voltage          # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                 # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: 0x100      # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: PackVoltage  # 填写DBC中的信号名称，大小写须一致
```

本例假定DBC包含信号单位和该报文周期。程序从DBC推导数值类型、单位与帧类型；有效期默认是周期3倍。只有DBC没有周期且本任务需要有效期时，再填写`period`或`valid_for`。每个来源先确定唯一通道及其DBC；不能在一个`dbc_by_channel`中配置两个通道，再靠信号的`field.channel`选择其中一个。存在多个来源时，用信号的`source`选择来源。若同一来源、同一报文ID仍有多个标准/扩展或CAN/FD帧候选，再补充`is_extended`或`is_fd`。

两个通道应分别声明来源。下面的片段替换分析根级的`sources`和`signals`；`trial.blf`、`network1.dbc`、`network2.dbc`是需要替换的实际文件，信号名和ID也须来自各自DBC。其余任务配置另行保留；多来源使用默认单进程，省略`execution`，不要沿用`process_count: 4`。

```yaml
sources:                       # 为每个通道分别声明来源
  - name: channel_one          # 第一通道来源，供信号source引用
    path: trial.blf            # 包含两个通道的原日志；路径相对配置文件
    dbc_by_channel:            # 每个来源只写一个通道及对应DBC
      '1': network1.dbc        # 第一通道的实际DBC
  - name: channel_two          # 第二通道来源
    path: trial.blf            # 同一原日志，以另一通道读取
    dbc_by_channel:            # 不与第一通道合并为一个来源
      '2': network2.dbc        # 第二通道的实际DBC
signals:                       # 分别绑定两个来源的信号
  - name: voltage_one          # 第一通道信号的分析名称
    source: channel_one        # 选择其所属来源，通道可由唯一DBC映射推导
    field:                     # 填写该DBC中的定位字段
      frame_id: 0x100          # 示例ID；替换为第一通道实际ID
      signal: PackVoltage      # 示例信号名；替换为DBC实际名称
    valid_for: 1s              # 示例有效期；按设备要求调整
  - name: voltage_two          # 第二通道信号的分析名称
    source: channel_two        # 明确属于第二来源
    field:                     # 两个来源可以有相同ID和信号名
      frame_id: 0x100          # 示例ID；替换为第二通道实际ID
      signal: PackVoltage      # 示例信号名；替换为DBC实际名称
    valid_for: 1s              # 示例有效期；按设备要求调整
```

本片段只说明通道与来源的归属，不证明两个通道已经时间同步。需要联合计算时，还须按实际采集依据设置共同时间基准，见[时间与结果质量](concepts.md)。

### CAN共同字段

下表字段位于`sources[]`，适用于BLF、ASC、MF4报文和原始报文CSV；signal_csv、signal_mdf和memory不使用DBC。

|字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|dbc_by_channel|对象|解码DBC信号时必填|无|决定每个通道用哪个DBC解码。根据日志显示或采集设备配置确定输入所在通道，配置编号从1开始，键写成无前导零的十进制文本；值是实际DBC路径。例如第一路通道填写{"1":"network.dbc"}，程序自动完成内部编号匹配。当前每个来源使用一个通道及其DBC。只导出原始报文、不解码信号时（例如只写`outputs.can_frames`）可以省略；省略后不能定义来自本来源的信号、报文计算或报文重采样，写了就在`$.sources[i].dbc_by_channel`报错。只为转换报文文件时用[报文文件转换](frame-convert.md)。信号全是[位段写法](signals.md#signal-bits)（`field.bits`，直接按字节和位取值）时也可以省略，这时通道写在信号上。|
|reader|对象|原始CSV必填；其他CAN可省略|按格式取默认值|组织读取选项。共同的reader.decode_policy默认strict；文本格式及列布局见[文本输入](text-inputs.md)。reader中的各字段并非每种来源都接受。|
|reader.input_check|字符串|否|`"auto"`|auto只检查本次任务用到的报文；full检查完整来源：全部报文的时间顺序，ASC与原始报文CSV还逐行检查每一行的写法。适用于can_blf、can_asc、can_mdf、asc_or_blf和raw_can_csv。auto下ASC与原始报文CSV里用不到的报文行不逐行检查，来源最早/最晚时间仍在同次读取中统计；详见下方检查范围。|

### BLF读取入口的额外选项

以下字段只由can_blf入口接受：显式source_type: can_blf，或默认来源全部为BLF且未设置逐文件偏移时使用该入口。默认混合ASC/BLF、can_asc及raw_can_csv不能显式填写这些字段。

省略`source_type`或填写`asc_or_blf`时，按展开后的文件及逐文件时间偏移选择读取路径。以下表格采用`process_count: 1`、按文件顺序接续：

|展开后的输入|省略`reader.decode_scope`|填写`requested`|填写`all`|
|---|---|---|---|
|纯BLF，无逐文件offsets|按需解码|接受|接受，含义与限制见下文|
|纯ASC|按需解码|不接受，必须省略|不接受，必须省略|
|ASC/BLF混合|按需解码|不接受，必须省略|不接受，必须省略|
|纯BLF，配置逐文件offsets|按需解码|不接受，必须省略|不接受，必须省略|

“按需解码”是运行行为，不意味着每条读取路径都接受显式`requested`。单一CAN来源的文件并行或按时间排（`merge_by_time`）同样只能按需解码；走文本路径时继续省略此字段，不能为启用并行而加上它。Schema只验证结构；上述依赖实际文件路径的限制由计划加载检查。这里的逐文件`offsets`不同于整个来源的`time.offset`。


|字段（相对于sources[]）|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|legacy_profile|字符串|否|sclicer-functions-v1|标识保留的BLF行为政策，当前只接受sclicer-functions-v1；默认自动采用，通常省略。|
|reader.decode_scope|字符串|否|`"requested"`|控制尝试解码的报文范围。requested只处理任务需要的报文；all还尝试其他普通数据帧，但不保证每帧都有DBC定义或解码成功。一般分析沿用默认；all的实际检查与失败处理见下表，不能据此认证整份日志。|

<a id="decode-policy"></a>
### reader.decode_policy：CAN解码策略

此字段位于每个CAN来源的reader映射内，控制如何处理DBC解码，适用于asc_or_blf、can_blf、can_asc、can_mdf、raw_can_csv；不是计算间隔或信号转换字段。替换已有来源bus的reader时，可写下面的子映射；只包含reader父键，不是完整sources列表：

```yaml
reader:                  # 设置来源的读取选项；本片段放在对应sources列表项内
  decode_policy: strict  # 选择已选CAN帧长度检查和解码失败处理；按输入章节的路径对照表选择
```

|decode_policy|用途与行为|
|---|---|
|strict（默认）|要求已选数据帧的长度和结构符合DBC；结构正确而所需值不能解码时记为无效，继续分析。|
|partial|显式允许短载荷的部分解码；能取得的值正常交付，取得不到的所需值无效。仍不接受损坏的报文结构。|
|legacy|保留下方路径表所列行为；文本CAN长度严格且DecodeError失败，纯BLF政策不新增长度检查，解码失败可产生无效值。|

默认asc_or_blf允许ASC、BLF、MF4混合；显式can_asc、can_blf、can_mdf限定对应格式。显式文件列表保持顺序，目录与通配符自然排序。ASC/CSV的文字和列结构首先由reader检查，decode_policy不能让无法解析的文本成为有效帧。经典CAN与DBC FD标记的支持范围见[信号定位](#can-field)。

### 解码失败时各读取路径的处理

reader.decode_policy决定已选数据帧的长度检查与解码失败处理。strict用于要求长度完整的输入；partial允许短帧只提供可解出的字段；legacy仅用于需要保留指定旧路径行为的迁移。

|实际读取路径及情况|strict|partial|legacy|
|---|---|---|---|
|文本CAN路径：载荷长度不等于DBC长度|失败|允许短于DBC；超长或DLC与实际字节不一致失败|按strict检查，长度不符失败|
|文本CAN路径：长度检查后cantools抛DecodeError|本条解码值无效，不沿用前值|本条解码值无效，不沿用前值|任务失败|
|can_blf政策：载荷长度不等于DBC长度|失败|允许短于DBC；超长或DLC与实际字节不一致失败|不新增长度检查，交DBC解码器处理|
|can_blf政策：长度检查后cantools抛DecodeError|返回空解码结果，所需值无效|返回空解码结果，所需值无效|返回空解码结果，所需值无效|
|未选报文（requested）|按所需观测/导出范围读取，不执行未选报文的DBC解码|同左|同左|

上表的解码失败专指cantools的DecodeError。纯BLF串行读取且DBC中该ID只有一个定义时，解码函数的其他普通Exception也会使本条值无效；同ID存在多个定义或采用文件并行时，只将DecodeError按表处理，其他异常继续抛出。长度检查、文本结构、输入时间及I/O错误不因此被忽略。不能把partial理解成忽略所有错误；缺少的短帧字段不补零。

`reader.decode_scope: all`扩大尝试解码的范围，不表示全部报文都通过DBC检查。此选项用于纯BLF串行入口；文件并行与按时间排（`merge_by_time`）要求`requested`。下表说明选择`all`时各类帧的处理：

|帧的情况|是否尝试普通信号解码|何时检查DBC载荷长度|解码失败怎样体现|
|---|---|---|---|
|与已绑定信号实际匹配的普通数据帧|尝试所选定义|strict要求长度一致；partial允许短于DBC；legacy不增加该检查|DecodeError产生空解码结果，所需信号无效，不沿用前值；其他异常按上文串行政策处理|
|未绑定，但DBC中有该ID的普通数据帧|尝试按ID调用数据库解码|没有通过已绑定信号选定定义，不承诺执行相同的DBC长度检查|该调用的普通Exception可转为空结果；没有对应分析信号时，不生成额外的逐帧失败报告|
|DBC中没有该ID的普通数据帧|仍会尝试按ID调用数据库解码|没有可用的已选DBC定义|找不到定义可得到空结果；任务成功不能证明该帧已解码|
|远程帧或错误帧|strict/partial不执行普通信号解码；legacy可尝试按ID解码|不按已绑定普通数据帧执行上述长度检查|没有普通信号更新；不能视为已通过DBC检查|

表中只描述解码范围。输入结构、实际需要的时间及I/O错误仍按各自规则处理；`input_check: full`检查完整来源的时间顺序，不补充一份全帧DBC认证。

路径由规范化后的source_type决定：can_asc、can_mdf、raw_can_csv和保留为asc_or_blf的混合路径使用文本CAN适配层（MF4按表中文本CAN的规则处理）；can_blf采用表中的纯BLF长度与DecodeError政策，其他异常的串行/并行区别见上文。省略source_type或填写asc_or_blf时，纯ASC归一为can_asc、纯MF4归一为can_mdf，包括设置了逐文件offsets的情况；纯BLF且未填offsets时归一为can_blf；几种格式混合，或纯BLF且设置offsets时保留asc_or_blf。不能只看某一个文件后缀判断legacy行为。


<a id="can-field"></a>
### signals[].field：选择CAN报文中的信号

BLF、ASC、MF4报文和原始报文CSV使用相同的绑定结构。必填`frame_id`，以及`signal`与`bits`中的一个；唯一DBC通道可省略`channel`，field不接受message字段，报文由通道、ID和信号名定位。没有DBC、或报文不在DBC里时用`bits`直接按字节和位取值，写法与全部键见[没有DBC：直接按字节和位取值](signals.md#signal-bits)。

|字段|数据类型|必填及默认|填写内容与例子|
|---|---|---|---|
|channel|正整数|唯一DBC通道时可省略；来源没有DBC时必填|选择信号来自哪个CAN通道。从1开始的用户通道编号，须与dbc_by_channel一致。ASC文字通道1填写1；程序自行转换为内部0。|
|frame_id|整数或字符串|必填，无默认|选择包含所需信号的报文ID，从DBC报文定义取得。0x100十六进制、0b100000000二进制、256十进制都表示256；无前缀010按十进制10。范围0～536870911，显式标准帧最多2047。|
|signal|非空字符串|与bits二选一，无默认|选择目标报文中的哪一个DBC信号。复制该报文定义里的名称，例如PackVoltage，大小写一致；这里不填分析别名voltage。|
|bits|对象|与signal二选一，无默认|不查DBC，直接按字节和位取值。位置写`byte`（配`byte_count`）或`start_bit`（配`bit_count`），另有`byte_order`、`signed`、`factor`、`offset`、`only_if`；逐项说明见[位段信号](signals.md#signal-bits)。例如第4、5字节高字节在前：`{byte: 4, byte_count: 2, byte_order: big_endian}`。|
|is_extended|布尔值|可省略，自动识别|限制标准/扩展ID帧的选择。false只选标准帧，true只选扩展帧；依据DBC与实际日志标志填写。省略时自动识别，小ID也可能是扩展帧，不能按ID数值猜。null不合法。|
|is_fd|布尔值|可省略，自动识别|限制经典CAN/CAN FD帧的选择。false选经典CAN，true选CAN FD；依据日志实际类型填写。省略保留自动识别，不按载荷长度猜；null不合法。|

JSON不允许直接写带进制前缀的数值，因此写`"frame_id": "0x100"`或`"frame_id": 256`；YAML可写`frame_id: 0x100`。前缀大小写均可；不接受负数、浮点数、布尔值或八进制前缀。两个类型选项省略表示自动识别，显式`null`不合法。

当前JSON Schema对ID字符串先检查数字格式；加载计划时，Python还会把它转换为整数并检查范围。例如`is_extended: false`配`frame_id: "0x800"`会被计划加载器拒绝，因为2048超过标准帧上限2047。编辑器只显示Schema检查通过，不能替代`chronaxis validate analysis.yaml`的完整检查。

例如标准帧和扩展帧都使用ID `0x100`，且都含`PackVoltage`。日志只有扩展帧时可根据实际标志选中扩展定义；同一绑定后续又遇到也符合条件的标准帧时，程序会提示补充`is_extended`，不会把两类数据混在一个信号中。ID不存在或信号名写错时会直接说明缺项，不要求用类型参数掩盖错误。

DBC标为FD但日志实际为经典CAN的已支持兼容继续保留，并记录提示；显式设置类型只用于选择报文，不修改输入帧。每个来源仍使用一个通道和对应DBC，连续文件按原序处理。DBC已经应用的factor/offset不能重复执行。

<a id="check-scope"></a>
### 解码范围与时间检查范围

以下两个选项回答不同的问题，完整路径分别为`sources[].reader.decode_scope`和`sources[].reader.input_check`：

- `decode_scope`只用于纯BLF入口，决定尝试解码哪些报文。默认 `"requested"` 处理当前任务需要的报文；`"all"` 扩大尝试范围，具体跳过和失败情况见上表，不证明全部报文已通过DBC检查。
- `input_check`用于所有CAN来源，决定检查范围。默认 `"auto"` 只检查本次任务用到的报文；`"full"` 检查完整来源（全部报文的时间顺序，ASC与原始报文CSV还包括每一行的写法），不是开启所有信号解码或所有诊断输出。

例如只按固定周期累计整份文件的消息能量，可能不需要报文时间；但找活动或筛选某段时间，就需要检查时间。运行explain后，可在 `input_requirements` 查看本次需要的信号和时间检查范围。未检查的记录不能据此认定为正确。

普通ASC、混合格式和原始报文CSV的`auto`模式只检查所需通道和报文ID的行：这些行的写法和数据长度要正确，时间按原顺序推进。用不到的报文行不逐行检查——无关Tx帧的微秒回退不会阻断分析，这些行里写错的时间、数据字节或长度也不会被报出。MF4同样只核对用到的报文的数据长度，其余报文只核对ID、通道与时间先后。来源范围与记录顺序分开处理：最早/最晚观测时间仍在同次读取中统计，原始时间不改写。

`auto`下仍然逐行检查的有：ASC里不是普通数据帧的行（文件头、注释、触发块、状态行、错误帧、CAN FD帧，以及认不出是普通数据帧的行）；原始报文CSV里读不出报文ID的行；没写`dataset.domain`、要按整个文件确定时间范围时，原始报文CSV每读入一块（1 MiB文本）的第一行和最后一行，因此每个文件的第一行和最后一行总在其中。显式`full`逐行检查全部行；显式`full`或原帧导出仍拒绝全来源回退；目标报文及跨连续文件的目标时间回退始终报错，不自动排序、钳平或清洗。

ASC的relative增量仍按全部相关时间行依次累加，这类文件照旧逐行读取，不能把跳过无关解码理解为丢弃这些增量；原始报文CSV声明了跨午夜阈值（`rollover_min_drop`）时，全部行的时间也照旧读取。

普通规则、窗口、计算和导出也可以省略`dataset.domain`，程序采用输入实际观测范围；多来源取观测范围的并集，没有观测数据不生成事件，会话统计返回空值。仅整文件逐消息累计且不需要时间时，可以不额外建立时间范围；存在时间筛选、事件或其他时间相关功能时仍检查所需时间。省略domain不会关闭时间相关功能所需的检查。详见[分析范围](dataset.md)和[当前消息累计](message-calculations.md)。

## CSV：每行是一次明确更新

信号CSV按实际内容和剩余预算分批交付，`execution.batch_rows`是上限；通常可使用默认设置。所需最小记录和交接状态也放不下时才因这项容量不足而失败，具体处理与内存边界见[执行批次说明](execution.md)。

下面是`sources`列表中的一项，文件`part1.csv`和`part2.csv`须包含时间列`time_ms`及所引用的信号列。

应用位置：在自己新建的分析文件根级加入或替换`sources`；代码已包含父键，存在同名列表时整体替换，不要把父键再嵌入列表项。把示例中的文件名换成自己的CSV、DBC或CAN数据路径；本块本身不是完整任务。

```yaml
sources:                           # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: [part1.csv, part2.csv]  # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
    source_type: signal_csv        # 选择数据格式；memory内存记录、signal_csv物理量表、can_blf/can_asc/raw_can_csv原始CAN
    time_column: time_ms           # 填写CSV时间列的实际表头，大小写和文件一致
    time:                          # 说明输入时间数值的类型、单位、共同起点和校准偏移
      unit: ms                     # 声明输入时间数值的单位；根据文件说明填写s/ms/us/ns等受支持单位
    reader:                        # 设置当前来源的文本解析、列映射或解码行为；可用子字段取决于来源格式
      missing_values: ['', NA]     # 列出CSV中表示缺失的文本；遇到它们产生无效更新，不按零计算
```

下表位于`sources[]`；例如编码写在`sources[].reader.encoding`，不是来源顶层。

|signal_csv专用字段|数据类型|必填|默认值|含义与例子|
|---|---|---|---|---|
|time_column|字符串|是|无|选择哪一列提供记录时间。复制CSV实际表头，例如time_ms；大小写须一致，填错会在读取表头时失败。|
|reader.encoding|字符串|否|`"utf-8-sig"`|选择把文件字节读成文本的编码。默认读取普通UTF-8及文件开头带BOM的UTF-8，Excel“CSV UTF-8”通常不必额外配置；其他编码按导出设置填写，例如gbk。显式值优先，不自动猜测。|
|reader.delimiter|字符串|否|`","`|选择分隔各列的字符。根据原文件填写一个字符；逗号CSV填逗号，制表符文件填双引号字符串"\t"。不能把多个字符当一个分隔符。|
|reader.missing_values|字符串数组|否|`[""]`|规定哪些CSV单元格文字表示无效更新。按设备导出约定填写，例如["", "NA"]；精确匹配且不自动去空格。空列表表示不额外声明缺失文本，null不是列表；出现NA后不会继续保持上一条有效值。|

`path`和`paths`二选一。显式列表按给定顺序读取；目录和通配符自然排序。比如part1结束于第10秒，part2却从第0秒重新计时，直接连接读取会因时间回退而报错。

上例把空单元格和NA都声明为无效值。如果上一行电流为5A，下一行写NA，程序就从下一行时刻起认为电流未知，不再沿用5A。需要查输入位置时显式开启diagnostics.trace并读取input_trace；默认摘要结果不保存逐单元格原始位置。

默认编码只去掉文件开头的BOM，不删除列名或单元格中间的`U+FEFF`字符。表头末尾多出的空列名可以省略，例如`time,power,`可读取数据行`0,100,`或`0,100`；对应匿名尾列只允许空单元格，空格和其他非空内容都会报错，需要为其补列名。中间空列名、重复列名、有名列缺失及超出表头宽度的行仍然报错。引号、引号内换行及错误的物理行号按CSV规则处理。

例如原列`Current_mA`转成别名`current`：

应用位置：在自己新建的分析文件根级加入或替换`signals`；代码已包含父键，存在同名列表时整体替换，不要把父键再嵌入列表项。本块本身不是完整任务。

```yaml
signals:               # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: current      # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field: Current_mA  # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
    unit: A            # 声明分析值的单位；按物理含义填写，无量纲用字符串"1"；按已知单位关系推导换算
    valid_for: 200ms   # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    conversion:        # 设置读取后额外的单位换算；不重复DBC已执行的缩放和偏移
      input_unit: mA   # 声明CSV解析或DBC解码后、额外换算前的单位；查列说明或DBC物理单位
      scale: 0.001     # 设置额外数值乘数；按输入与目标单位的合法换算倍率填写，避免重复DBC换算
```

上例0.001明确把毫安换为安培；没有写`dtype`，信号表CSV省略时按`float64`。`valid_for=200ms`仅是示意，真实项目应按采集方式确认。字段名与别名可以不同，表达式统一写`current`。

## 内存：把记录直接写进配置

下面是可独立运行的[内存最小配置](examples/input-memory-minimal.yaml)。它只定义功率，不需要外部文件；字段的单位和有效期在同一个例子中给出。例子没有写`dtype`：内存来源省略时按各行值的写法确定类型，这里的2、4是整数，按`int64`；写成2.5这样的小数就按`float64`（规则见[信号页细则](signals.md#dtype-choices-rules)）。0至1秒为2W，1至2秒为4W，因此积分为`2×1+4×1=6J`。

```yaml
# 合成教学配置；请连同配套输入使用，数值仅用于复现本例。
config_version: 4          # 声明分析文件采用的字段结构版本；当前填写整数4
dataset:                   # 设置本次分析名称及可选的对象、会话和时间范围
  name: memory_power       # 命名本次分析数据集；名称写入结果身份字段
  domain:                  # 限定本次分析请求的起止时间；应与来源采用相同时间基准
    start: 0s              # 设置分析起点，包含该时刻；按希望分析的范围填写
    end: 2s                # 设置分析终点；连续时长不包含该端点，按希望分析的范围填写
sources:                   # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - source_type: memory    # 选择数据格式；memory内存记录、signal_csv物理量表、can_blf/can_asc/raw_can_csv原始CAN
    rows:                  # 提供内存来源的记录列表；每条记录含时间及该时刻的字段值
      - time: 0s           # 填写本条合成记录的发生时间，按本来源的time声明解释
        values:            # 列出本条记录实际更新的原字段及值；字段名供signals.field选择
          power: 2         # 本时刻原字段power的合成输入值；其类型和单位由下方信号定义说明
      - time: 1s           # 填写本条合成记录的发生时间，按本来源的time声明解释
        values:            # 列出本条记录实际更新的原字段及值；字段名供signals.field选择
          power: 4         # 本时刻原字段power的合成输入值；其类型和单位由下方信号定义说明
      - time: 2s           # 填写本条合成记录的发生时间，按本来源的time声明解释
        values:            # 列出本条记录实际更新的原字段及值；字段名供signals.field选择
          power: 4         # 本时刻原字段power的合成输入值；其类型和单位由下方信号定义说明
signals:                   # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: power            # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field: power           # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
    unit: W                # 声明分析值的单位；按物理含义填写，无量纲用字符串"1"；按已登记的兼容单位换算数值
    valid_for: 3s          # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
calculations:              # 列出希望获得的统计或积分结果，每项独立选择范围和算法
  - name: energy           # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: integral    # 选择计算方法；本例将有效数值乘持续时间后累计，例如功率乘秒得到能量
    expr: power            # 指定参与计算的数值或信号表达式；引用前面已定义的信号
execution:                 # 设置本次分析的并行处理方式
  process_count: 1         # 本例为CSV、内存或多来源会话，当前仅支持单进程
```

在保存配置的目录运行`python -m chronaxis run input-memory-minimal.yaml --output memory-result`。从完成摘要中的清单定位会话结果表，检查`energy (J)`列为6、`energy status`为`complete`（完整）。若以后加入真假信号，原值可直接写true/false；使用整数0/1时须在该信号声明`dtype: bool`及`choices: [[0, false], [1, true]]`，再在条件中引用它。

下表位于`sources[]`；记录时间的完整路径为`sources[].rows[].time`。

|memory专用字段|数据类型|必填|默认值|含义与例子|
|---|---|---|---|---|
|rows|对象数组|是|无|提供直接放在配置里的输入记录。按时间顺序填写time和values，数据可来自Python整理或手工合成；[]表示没有观测，不能据此产生正常零结果。|
|rows[].time|时间字符串|是|无|指定这条记录发生的时刻。相对时间写1s等带单位文本，绝对时间写明确日期时间；内存记录不接受用裸数字让time.unit猜单位。|
|rows[].values|对象|是|无|指定这个时刻更新了哪些原字段。键由输入数据命名，供signals.field选择；值来自实测或已声明的合成数据，可为数字、布尔、字符串或null。例如power: 4000表示该字段本次为4000，是否有效及单位由信号声明决定。|

内存行的`time`必须带单位（绝对时间则明确日期/时区），不是按`source.time.unit`猜裸数字。上面的3条记录是手工准备的测试数据，方便先算出预期答案再检查规则；真实数据很多时改用CSV或BLF文件，程序可以分批读取，不必把整份记录写进配置。[SourceSpec/MemoryRow](reference/chronaxis.core.models.md)和[MemorySourceAdapter](reference/chronaxis.sources.memory.md)给出底层类型化接口。

## 多来源时间同步

两份文件都写“3秒”，不一定表示同一时刻。例如CAN采集从按下试验按钮开始计时，CSV仪表提前2秒就已开始计时。按钮后的第3秒，在CAN里是3秒，在CSV里是5秒。

此时要把CSV的时间减去2秒，才能与CAN一起计算。时间转换使用“原时间换成规定单位后，加offset”；因此CSV填写`offset="-2s"`。如果仪表晚开始2秒，则应加2秒。

两个来源的time字段可写成：

将下面第一段放在CAN来源的列表项内，与`paths`同级，替换该来源原有的`time`：

```yaml
time:                 # 该CAN来源的时间设置
  clock: test_button  # 已确认的共同起点
```

将下面第二段放在CSV来源的列表项内，与`time_column`同级，替换该来源原有的`time`：

```yaml
time:                 # 该CSV来源的时间设置
  unit: ms            # 输入时间列以毫秒计
  clock: test_button  # 与CAN使用同一个已确认起点
  offset: -2s         # 仪器比共同起点早启动2秒
```

这两段分别是一个来源内的字段，不是完整`sources`数组。CSV原值5000ms先变为5秒，再减2秒，得到共同时间3秒。完整多来源配置见[CAN与CSV联合分析](examples.md#can-joint-analysis)。

`clock`是对共同起点的声明。把两个不同起点强行写成相同名字不会真的同步数据。偏移量必须来自已知采集起点、同步记录或能确认发生在同一时刻的事件；如果不知道偏了多少，先分别分析，不能任意拼在一起算功率。

若两份文件都已有带日期和时区的绝对时间，可使用absolute方式统一到UTC时间。ASC日期行与BLF文件头不带时区，按absolute读取时在`time.timezone`写出记录设备所在的时区，例如+08:00；同一次记录的ASC和BLF声明同一时区后得到相同的UTC时刻。本版只支持已知的固定偏移，不会自动识别相似波形，也不会校正两个时钟越来越不同步的漂移。

时间对齐后，仍要检查信号是否有效。例如该时刻电压已经过期，就不能继续拿旧电压乘新的电流。可运行例子见[CAN与CSV联合分析](examples.md#can-joint-analysis)。

## ASC和原始CAN CSV

can_asc和raw_can_csv都读取未解码的CAN报文。前者按指定ASC版本读报文，后者从原始报文列直接解码，两者都需要DBC；这和已经有电压/电流列的signal_csv不同。全部字段、日期/日内时间、通道和跨文件偏移见[文本CAN输入](text-inputs.md)。
