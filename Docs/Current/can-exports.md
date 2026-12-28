# CAN报文导出与重采样

`outputs.can_frames`从一个CAN来源导出原帧，或按明确的连续字段重建目标时刻的帧。共同范围、文件发布与当前环境限制见[输出配置](exports.md)。

## 完整最小例与网格扩展

[export-can-minimal.yaml](examples/export-can-minimal.yaml)包含joint.asc和joint.dbc的来源、voltage绑定及导出配置。joint.asc没有日期行，导出按经过秒数写出0、1、2、3秒的4条原帧（整会话导出包含最后一条记录），写在导出目录里的joint.asc中（文件名由`name: joint`给出）；电压积分13V*s。

[export-can-grid.yaml](examples/export-can-grid.yaml)只增加500ms报文网格，重建DBC字段Voltage，其他位取基础帧。0、0.5、1、1.5、2、2.5秒这6个目标位置都写出，共6帧；2.5秒的值由2秒那一帧和3秒的最后一条记录插值得到。3秒是终点，网格不含终点，不写。积分仍为13V*s。

[export-can-all-windows.yaml](examples/export-can-all-windows.yaml)先定义电压大于5V的活动[1,2)，再定义活动窗口和向前1秒的窗口；can_frames使用scope: {windows: all}，分别导出两个窗口的片段；name写`"{window}_{n}"`，两个片段的文件分别是active_1.asc与before_1.asc（窗口名加这个窗口的第几个片段）。运行命令为`chronaxis run 文件名.yaml --output 结果目录`，从本次 manifest 的 `exports.index_file` 找到带时间后缀的导出索引，再按窗口/片段身份核对。

## 原CAN报文导出

下段是根级outputs片段；本例只有一个已配置DBC的CAN来源，无需再写source，报文ID及字段必须与实际DBC相符。设备标签可以省略，见[输出配置](exports.md)。若已有outputs，把can_frames合入同一映射，不能重复outputs键。

应用位置：以[dual-grid.yaml](examples/dual-grid.yaml)为基础，找到根级outputs，仅加入或替换其中的`can_frames`子项，保留outputs下其他子项；代码中的outputs只表示位置，不重复粘贴父键。保留未展示的其他根字段，不再添加第二个同名父键。

先运行最小配置；下方扩展配置增加可选控制。两段是替换关系，不同时重复写入同一个父键。

原帧导出不重新解码报文：分析读取结束后，程序直接从来源文件取出范围内的报文写出，见[直接导出与逐帧导出](#export-path)。

只导出原始报文、不解码信号时，来源可以不写`dbc_by_channel`，见[CAN共同字段](inputs.md)；`resampling`要按DBC重写信号，仍须写。要在满足条件时把某个信号改成指定的值，见[按信号改写报文](frame-edit.md#edit-when)。只为换格式、截一段时间、只要部分报文或把分卷放到同一条时间轴上而不做分析时，用[报文文件转换](frame-convert.md)更简单，不用写分析配置。

```yaml
outputs:         # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:    # 配置原始或重建CAN帧的额外导出；与信号CSV分别设置
    format: asc  # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    name: joint  # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
```

`name`是输出报文文件名，必须写，程序不会自己起名；这里沿用输入文件名joint，写出joint.asc。规则见下表。

### 扩展设置

仍以同一基础文件为起点，用下面的can_frames子项替换上面同名子项，仍保留outputs下其他子项；新增字段的默认值、适用条件见后文。

```yaml
outputs:                         # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:                    # 配置原始或重建CAN帧的额外导出；与信号CSV分别设置
    format: asc                  # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    name: joint                  # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    resampling:                  # 设置重建CAN帧网格；根据DBC重写选定信号，其他位取基础帧
      period: 500ms              # 指定重建CAN帧的网格周期；与信号CSV网格独立
      max_gap: 2s                # 限制重建帧使用的记录间隔；超过上限不伪造连续数据
      messages:                  # 逐报文列出要重建的连续信号和保留字段
        - frame_id: 0x100        # 选择要重建的报文ID；从DBC取得
          continuous: [Voltage]  # 填写允许线性插值的DBC信号名；不是signals中的分析别名
```

下表字段相对于`outputs.can_frames`；例如format完整写作`outputs.can_frames.format`。

|can_frames字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|source|字符串|多个CAN来源时必填|唯一CAN来源自动采用|选择要导出的原始CAN来源，填已有asc_or_blf、can_blf、can_asc、can_mdf或raw_can_csv来源的sources[].name，例如 `"bus"`。|
|format|字符串|是|无|选择输出文件格式；按后续读取工具的支持情况选择。`"asc"`输出文本CAN日志；`"blf"`输出二进制BLF日志；`"mf4"`输出MDF 4.1文件，写法见[转换成MF4](mdf-files.md#mdf-convert)；`"csv"`输出每行一帧的表格，写法与限制见[导出为CSV](#csv-format)。|
|scope|字符串或对象|否|`session`|选择要导出的时间范围。整会话用session；单窗口用`{window: context}`；全部窗口用`{windows: all}`。窗口名称来自windows[].name，见[共同范围](exports.md#export-scope)。|
|name|字符串|是|无|输出报文文件名，不含扩展名，程序按format加`.asc`、`.blf`、`.mf4`或`.csv`；写了扩展名时须与format一致。一次写出多个文件时用占位符区分：`{source}`换成源文件名（不含扩展名），`split: true`且有多个源文件时必须写；按窗口导出时可用`{window}`（窗口名）与`{n}`（这个窗口的第几个片段，从1起），每个片段本来就各在自己的导出目录里，不强制。除占位符外不能写花括号与`\ / : * ? " < > |`，加扩展名后不超过128个字符；以花括号开头的值在YAML里要加引号，例如`name: "{source}_接续"`。|
|split|布尔值|否|`false`|是否按源文件分开写出。`false`：全部源文件合成一个文件，文件名是name加扩展名。`true`：导出范围内有报文的每个源文件写一个文件，name里用`{source}`区分，例如`name: "{source}"`时`can_20260703155853_CS_2.blf`导出ASC写成`can_20260703155853_CS_2.asc`；同一份导出里的各文件共用一个日期行（写出的第一帧所在文件的日期），后面文件的行首秒数按它重新计算，见[分卷导出与在CANoe里回放](#export-split)。只为在CANoe里回放分卷时，用[报文文件转换](frame-convert.md)更简单。|
|filter|对象|否|写出范围内全部报文|按报文ID或通道只写出一部分，写`ids`（只写出这些ID）、`exclude_ids`（不写出这些ID）、`channels`（只写出这些通道，从1起）三个列表中的一个或几个，例如`filter: {ids: ["0x100-0x1FF"], channels: [1]}`。ID写整数或文字：`0x`开头按十六进制，范围写成`"0x100-0x1FF"`（两端都含）；标准帧与扩展帧数值相同时都算；`ids`与`exclude_ids`同时写时先选后去；错误帧没有ID，写了`ids`时不写出。只影响写出的报文，不影响计算用到的信号；某个范围筛选后没有报文时与本来没有报文时相同，不另报错。导出清单记下`filter`。与[报文文件转换](frame-convert.md#convert-filter)的`--id`、`--exclude-id`、`--channel`规则相同。|
|resampling|对象或null|否|`null`|控制保留原帧还是生成等间隔重建帧。省略或null保留原帧；填写对象则按下面的报文规则重新生成等间隔帧。重建的报文同样按filter筛选；要重建的报文被filter筛掉时运行前报错。|
|edits|列表|否|不改写|按信号改写报文，见本章[满足条件时改写报文](#can-edits)；每一项的全部字段见[按信号改写报文](frame-edit.md#edit-fields)。不能与resampling同写。|
|fix_counter_checksum、protection|布尔值、列表|否|不校正|改写后校正计数器与校验码，只在写了edits时用，见[改写后校正计数器与校验码](frame-edit.md#edit-fix)。|
|output_offset|时间字符串|否|`"0s"`|给写出的报文时间整体加一个固定偏移，可正可负；不改变分析时间。来源对齐用的`sources[].time.offset`不进入导出。例如没有日期的记录从0秒计时、实际从08:00开始，写 `"28800s"`；不要用它给已带日期的时间再加一次时区。|
|source_time_reference|字符串|否|`"auto"`；原始CAN表的绝对时间为`"epoch"`|选择写出时间的依据，一般省略。`"auto"`：来源带日期（ASC日期行、BLF或MF4文件头，或逐文件start）时写回原记录的当地日期时间，没有日期时写经过秒数；`"relative"`：去掉日期，只写经过秒数，导出BLF、MF4仍须填capture_date；`"epoch"`：按记录时钟写出日期时间，来源须带日期，或时间本身就是日历时间（原始CAN表的绝对时间、行首为自1970年起秒数的ASC）；同一来源有的文件带日期、有的没有时，可用它统一写出。|
|capture_date|字符串或null|没有日期的来源导出BLF、MF4时必填|`null`|没有日期的来源写出时使用的当地采集日期，从试验记录取得，格式 `"YYYY-MM-DD"`，例如 `"2026-10-23"`；经过秒数从该日零点起算。来源已带日期时不能填写。|
|timezone|字符串或null|否|`null`|写出文件中日期时间所属的固定时区，例如`+08:00`或`UTC`。来源在`time`中按absolute声明了timezone时，把原记录时间换到这个时区再写；配合capture_date时只记入清单。来源没有声明时区时不能填写；与来源相同可以省略。|

不设置resampling就保存范围内原报文，包括DBC未定义的ID和同刻的不同帧。每份导出的目录里是用name命名的报文文件（写了`split: true`时每个源文件一个）及该导出的`manifest.json`，不生成`frames.jsonl`原帧副本。配置了重采样后，只对messages中明确列出的报文及其continuous字段重新取值；这里的Voltage是**DBC字段名**，不是分析别名voltage。

下表字段相对于`outputs.can_frames.resampling`。

|can_frames.resampling字段|数据类型|必填|默认值|可填写的值与含义|
|---|---|---|---|---|
|period|正时长字符串或映射|是|无|规定重建帧时间网格的周期：按输出要求填写固定周期，例如`500ms`；`{mode: dbc}`按各目标报文的DBC周期生成网格，不接受driver。可以与信号导出周期不同。|
|start|时间字符串|否|`"0s"`|设置CAN网格的共同参考起点，按输出对齐目标填写；计算方式与信号网格相同，但独立设置。|
|max_gap|时长字符串|是|无|为已配置连续字段作插值时，两端实际帧最多相隔多久，大于0，按允许缺测时长填写。|
|messages|对象数组|是|无|列出允许重建的报文及可改动的信号，按DBC和业务重建需求填写，最多4096项，每项指定一类报文，逐字段见下一表；同一报文身份不能重复。只有unknown_policy为nearest时可以为空数组。|
|unknown_policy|字符串|否|`"passthrough"`|控制未知报文怎样输出。未知报文指DBC里没有定义的报文，以及不在DBC所属通道上的报文。`"passthrough"`：按原时间原样保存；`"nearest"`：在每个网格点挑一条最近的原帧整帧保存，不插值它的字段。DBC里有定义、但没有列入messages的报文，两种取值下都按原时间原样保存。|
|max_distance|时长字符串|nearest时必填；passthrough可省略|未设置|nearest选帧时最近帧离目标网格点最多多远，大于或等于0，按时间误差容忍度填写；超出就不生成。0表示必须恰好同刻。passthrough不使用这一距离；nearest没有默认距离，必须明确填写。|

当period填写对象时，仅允许`period: {mode: dbc}`；它为messages中每类报文分别读取自己的DBC周期，不接受driver键。不能把信号CSV的period.driver照搬到CAN导出。DBC缺少有效周期时运行初始化失败，不自动改用固定周期。

### messages每一项的七个字段

这些字段写在`outputs.can_frames.resampling.messages[]`，即上例messages数组的每一项。报文身份的含义与[CAN信号定位](inputs.md#can-field)相同，但这里不填写signal；要重算的DBC信号放进continuous。

|字段|数据类型|必填|默认值|含义与例子|
|---|---|---|---|---|
|channel|正整数|否|沿用所选来源通道|重建报文所在通道，从1开始编号，须与来源DBC通道相同，例如1。|
|frame_id|整数或字符串|是|无|要重建的报文ID，从DBC取得。支持十进制、0x十六进制和0b二进制；JSON带前缀时使用字符串。标准ID最多2047，扩展ID最多536870911。|
|is_extended|布尔值|否|自动识别|false限定标准帧，true限定扩展帧，按实际帧型填写；省略时从DBC及实际报文识别，显式null无效。|
|is_fd|布尔值|否|自动识别|false限定经典CAN，true限定CAN FD，按实际帧型填写；省略时保留实际帧型，显式null无效。|
|continuous|字符串数组|是|无|允许线性插值的DBC信号名（1～4096个，不是分析别名），按DBC信号定义和设备物理含义选择。例如 `["Voltage"]` 表示只重新计算Voltage所占的位。|
|protected|字符串数组|否|`[]`|明确禁止插值的DBC信号名，如状态、计数器和校验码，例如 `["Counter","Checksum"]`。这些名称须在DBC中存在，也不能出现在continuous中。|
|same_time_policy|字符串|否|`"error"`|控制同一时刻的冲突原帧是否允许作为插值依据；根据冲突处理要求选择。`"error"`：同一时刻有冲突帧时不据此插值；`"last_by_sequence"`：依据原读取顺序采用最后一条。冲突不能被默认当作“更准确”的新值。|

**protected的用途：** 它是一份明确的禁止改动清单，防止误把计数器或校验码同时选进continuous。即使protected为空，未列入continuous的位也会保留基础帧原值；不是“未写protected就会被全部插值”。上例只重建Voltage，省略protected即使用空数组；Counter、Checksum只是名称示意，实际填写时须换成你的DBC中确实存在的字段。

生成一条新报文时，程序按以下步骤处理：

1. 找到离目标时间最近的一条原报文；前后一样近时选较早的一条。它作为新报文的基础。
2. 按前后记录估算continuous中指定的连续量，只替换这些信号占用的位。
3. 其余位都保留同一条基础报文的原值，包括状态、计数器、校验码和DBC没有定义的位。

例如目标时间为100ms，原报文在80ms和120ms各有一条，两者一样近，就以80ms报文为基础。电压可以重新估算，但计数器和状态仍取80ms那一条。

布尔值、枚举以及决定复用分支的选择字段不能放进continuous。若前后报文使用不同的复用分支，或缺少可靠记录、间隔超过max_gap，也不能在两帧之间插值。

DBC给信号配了取值表（`VAL_`）时，要看表里写的是什么：

- 表里只标了无效码和数字范围，它仍是数值信号，可以放进continuous。例如电池电压的取值表写`0 "0~"`、`8000 "800"`、`8001 "Reserved~"`、`16382 "Reserved"`、`16383 "Invalid"`。
- 表里有状态名（如`Normal`、`Level 1 Fault`）或带单位的档位（如`10%`），它是枚举，不能放进continuous；报错时会列出是哪几项文字。

取值表标为无效的码不参与插值，判断方法与分析时[识别DBC无效码](signals.md#signal-dbc-invalid)相同。沿用上面的例子，电压码值8001至16383都是无效码：

- 前后两条报文里有一条落在无效码上，它们之间的网格点不生成新报文。
- 落在无效码上的报文恰好在网格点上时，这一点也不输出。
- 前后两条都有效、算出的值却正好落在无效码上时，这一点同样不生成。

这些没有生成的网格点都计入清单的`skipped_grid_points`。

整数DBC字段按nearest_even-v1取整，即恰好半格时取偶数；例如码值2.5取2、3.5取4。超出码值范围会拒绝，不截断成合法值。生成帧保留原校验码而不重算，因此**不能据此保证可直接回放到真实设备**。清单记录observed、estimated以及未生成的原因。

同一自动规则若匹配到两种实际帧型，会提示补充相应类型选项；不会把标准帧重建成扩展帧，也不会因为DBC标为FD而把经典CAN改成FD。报文名称由已加载的DBC取得，不再填写`message`。

<a id="export-time"></a>
## 导出的日期和时间

导出写的是**原记录的时间**，不是分析时间。按来源是否带日期分两种情况：

- 来源带日期：ASC的`date`行或`Begin Triggerblock`行、BLF文件头，或者在paths项写的[start](inputs.md#file-start)。导出写回原来的当地日期时间。
- 来源没有日期：例如没有`date`行的ASC。导出写经过的秒数；多个分卷时加上各自的逐文件offset。

例如原ASC的日期行是`date Fri Oct 23 02:05:40.123 pm 2026`，第一帧行首为0.5秒：

|读取 → 导出|写出结果|
|---|---|
|ASC → ASC|日期行仍为`date Fri Oct 23 02:05:40.123 pm 2026`，行首仍为0.5秒|
|ASC → BLF|BLF文件头为2026-10-23 14:05:40.623，即首帧的当地时刻|
|BLF → ASC|日期行取BLF文件头，行首为各帧距文件头的秒数|
|BLF → BLF|文件头开始时刻改为写出的第一帧所在的毫秒；各帧的日期时间不变|

`sources[].time.offset`只用于把多个来源对齐后做分析，不进入导出：上例即使来源写了`offset: 5s`，导出仍是0.5秒。要整体平移写出时间，写`output_offset`。ASC日期行和BLF文件头都是不带时区的当地时间，两者互转不需要填写时区；只有要换成另一个时区时才写`timezone`，并且来源须按absolute声明了`time.timezone`。

<a id="asc-format"></a>
### 写出的ASC格式

ASC的文件头、触发块和结尾按Vector《ASC Logging Format Specification》v1.4.6写出。下例中间的两行报文是程序生成的；来源是BLF，或导出的是重采样帧时，报文行都这样写：

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
0.500000 1 100 Rx d 2 01 05
1.250000 1 100 Rx d 2 03 06
End TriggerBlock
```

- 日期行用英文星期和月份、12小时制、小写am/pm及3位毫秒，取写出的第一帧（截取、筛选之后实际写出的第一帧）所属文件的日期（加output_offset）；毫秒以下的部分并入行首时间。按源文件分开写出时，同一份导出的各文件都用这一个日期行。规则与例子见[写出时间与日期行](frame-convert.md#convert-times)。
- 行首时间是写出时刻减去日期行。单个文件导出时与原文件的行首相同，只导出中间一段也相同，方便对照原文件。
- 能精确到微秒时行首写6位小数，否则写9位，不丢精度。换行为CR+LF。
- 不写内部事件、`Start of measurement`，也不写冒充CANoe版本的`// version`行。
- 来源没有日期时只写`base`和内部事件两行，没有日期行和触发块，因为规范的触发块必须带日期。
- 生成的经典帧、远程帧的行，字段之间用一个空格，十六进制用小写。
- 错误帧的行写成`   0.500000 1  ErrorFrame`：时间右对齐到11列，通道后面两个空格。CANoe只认这种写法；字段之间只隔一个空格的`0.500000 1 ErrorFrame`它认不出，Trace窗口里看不到这一帧。

CAN FD帧的行按CANoe的列宽写。CANoe是按列宽读这种行的，字段之间只隔一个空格时它读不出CAN FD报文的信号。下面两行是通道1上的两帧：0x401，8个字节，不切换速率；扩展帧0x18FF1234，发送，12个字节，切换速率。

```text
   0.020000 CANFD   1 Rx        401                                   0 0 8  8 00 01 02 03 04 05 06 07        0    0     1000 0        0        0        0        0
   0.030000 CANFD   1 Tx   18ff1234x                                   1 0 9 12 00 01 02 03 04 05 06 07 08 09 0a 0b        0    0     3000 0        0        0        0        0
```

- 时间右对齐到11列，通道右对齐到3列，ID（扩展帧连同后面的x）右对齐到8列；ID后面留出“名称”一栏的位置，全是空格。
- 接着依次是BRS（是否切换速率）、ESI、DLC编码、字节数和各个数据字节。
- 数据后面是规范要求的8个附加字段：报文持续时间、位数、标志、CRC和4个位时序。标志是十六进制数，1000表示CAN FD帧，切换速率再加2000，ESI为1再加4000。其余7个是记录硬件才知道的量，程序写0。
- 十六进制仍用小写。这种写法用CANoe确认过：接收的标准CAN FD帧（8、24、64个字节），信号都能读出；发送帧、扩展帧、BRS与ESI的各种组合、0个与12个字节的帧也都能显示。
- CAN FD通道上的错误帧与经典错误帧写成同一种行（见上面的`   0.500000 1  ErrorFrame`）：`时间 CANFD 通道 方向 ErrorFrame`这样的简写CANoe认不出。这一行里写不进CAN FD的标记和方向，读回来是普通的错误帧。

### 来源是ASC时保留原行

来源是ASC、导出也是ASC时，报文行不重新生成：程序把原文件里的这一行照抄过来，只改行首的时间。原行的列宽、空格和行尾的附加内容（例如CANoe写的`Length = … BitCount = … ID = …`）都保留，可以和原文件逐行对照。文件头、触发块和结尾仍按上一节的规则写。

例如同一次记录的两个分卷part1.asc、part2.asc，各从自己的日期行重新计时，两个日期行相差10秒。part2.asc的原文是：

```text
date Fri Oct 23 02:05:50.123 pm 2026
base hex  timestamps absolute
internal events logged
Begin Triggerblock Fri Oct 23 02:05:50.123 pm 2026
   0.000000 Start of measurement
   0.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
   1.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

两个分卷一起导出、写`split: true`与`name: "{source}"`时，每个分卷写一个文件（见[分卷导出与在CANoe里回放](#export-split)），导出目录里是part1.asc与part2.asc。写出的part2.asc用part1.asc的日期行：

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
  10.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
  11.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

省略split（合成一个文件）、写`name: frames`时，两个分卷合成一个frames.asc；前两行报文来自part1.asc，后两行来自part2.asc：

```text
date Fri Oct 23 02:05:40.123 pm 2026
base hex  timestamps absolute
no internal events logged
Begin Triggerblock Fri Oct 23 02:05:40.123 pm 2026
   0.500000 1  100             Rx   d 2 01 05  Length = 244000 BitCount = 64 ID = 256
   1.250000 1  100             Rx   d 2 03 06  Length = 244000 BitCount = 64 ID = 256
  10.500000 1  100             Rx   d 2 01 07  Length = 244000 BitCount = 64 ID = 256
  11.250000 1  100             Rx   d 2 02 08  Length = 244000 BitCount = 64 ID = 256
End TriggerBlock
```

- part1.asc的两行与原文件一字不差。
- part2.asc的两行只有时间变了：0.5、1.25秒加上两个日期行相差的10秒，成为10.5、11.25秒。新时间靠右写在原来的时间位置上，后面各列不移动；原位置写不下时才在行首加宽。分开写出与合成一个文件时，每一行写出的内容相同。
- `Start of measurement`这类不是报文的行不写出。
- 原行行尾不是CR+LF时补成CR+LF，其余字符不变。
- 一个来源里既有ASC又有BLF文件时，ASC文件里的报文保留原行，BLF文件里的报文按生成格式写。
- 保留原行只用于[直接导出](#export-path)整批处理的ASC文件。直接导出[逐条读出](#export-layouts)的ASC文件，以及改用逐帧导出时，报文行都按生成格式写。

### BLF的文件头时间

BLF文件头写原记录的当地日期时间，与ASC日期行的约定相同。不支持1990年以前的日期。MF4文件头规则相同，开始时刻取到毫秒。

各帧时间的精度取决于[写出方式](#export-path)：

- 直接导出按整数纳秒写入，不经过浮点秒。来源也是BLF时，每个报文对象照抄原文件，对象类型和内容不变，只改时间；来源是ASC时由程序生成对象。
- 逐帧导出经写库的浮点秒写入，2026年前后的精度约为0.25微秒。

分析读取BLF时，各帧时间仍经过浮点秒。

### 没有日期的数据导出BLF

BLF文件头需要日期。假设确知试验在2026年10月23日08:00开始，原报文从0秒计时，可以这样填写：

应用位置：以[dual-grid.yaml](examples/dual-grid.yaml)为基础，找到根级outputs，仅加入或替换其中的`can_frames`子项，保留outputs下其他子项；代码中的outputs只表示位置，不重复粘贴父键。保留未展示的其他根字段，不再添加第二个同名父键。

```yaml
outputs:                        # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:                   # 配置原始或重建CAN帧的额外导出；与信号CSV分别设置
    format: blf                 # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    name: frames                # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    capture_date: '2026-10-23'  # 提供没有日期的来源所用的当地采集日期；经过秒数从该日零点起算
    output_offset: 28800s       # 给写出时间增加固定偏移；这里把零点移到当天08:00
```

写出的BLF文件头为2026-10-23 08:00:00（当地时间）。这个日期仅展示格式，实际填写采集日期。可以另写`timezone: +08:00`，它只记入导出清单，不改变写出的时间。

如果原始时间已经是一天中的时刻，例如14:05:40，就不能再加一次14小时；只有原始时间从试验开始计0时，才按真实开始时刻补偏移。来源已带日期时不能填capture_date；BLF文件头无效（读取库给出1970年附近的时间）时，在paths项为该文件写start。这些字段的类型与组合检查见[FrameExportSpec](reference/chronaxis.results.frame_exports.md#api-FrameExportSpec)。

原始报文CSV的相对时间不带日期。这种来源导出BLF而没有写`capture_date`时，`chronaxis validate`和运行一开始就会报`The source has no date, so BLF export needs capture_date`（来源没有日期，导出BLF需要capture_date），不会等到文件读完。

<a id="export-split"></a>
### 分卷导出与在CANoe里回放

有的记录仪把一次记录切成多个文件，每个文件的行时间都从0重新开始。把这些原文件一起放进CANoe回放时，各段曲线落在同一段时间轴上，互相叠住。只为解决这个问题、不做分析时，用[报文文件转换](frame-convert.md)最简单，它默认就按源文件分开写出。分析配置里写`split: true`，并在name里用`{source}`，得到同样的写法。

应用位置：以[export-can-minimal.yaml](examples/export-can-minimal.yaml)为基础，用下面的can_frames子项替换同名子项，保留outputs下其他子项；代码中的outputs只表示位置，不重复粘贴父键。

```yaml
outputs:             # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:        # 配置原始或重建CAN帧的额外导出；与信号CSV分别设置
    format: asc      # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    name: "{source}" # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
    split: true      # 是否按源文件分开写出；true每个源文件写一个文件，省略或false合成一个文件
```

- 每个在导出范围内有报文的源文件写一个文件，文件名是name里的`{source}`换成源文件名（不含扩展名）再加导出格式的扩展名，例如`name: "{source}_out"`时`can_2.asc`写成`can_2_out.asc`。范围内没有报文的源文件不写空文件；一帧都没有时，导出目录里只有`manifest.json`。
- 同一份导出的各文件共用一个写出依据：ASC各文件的文件头相同，都用这份导出写出的第一帧（截取、筛选之后实际写出的第一帧）所在文件的日期行；BLF各文件头的开始时刻都是这一帧所在的毫秒。所以后面文件的行首秒数按这个日期行重新计算，上节例子里part2.asc的报文写在10.5、11.25秒；报文的日期时间不变。规则与例子见[写出时间与日期行](frame-convert.md#convert-times)。
- 在CANoe里把导出的文件一起加载，时间轴是连续的，每个信号是一条曲线。

例如十个分卷各约196秒，导出后十个文件依次从0、196、392……1765秒开始，合起来约0至1839秒。

需要知道的几点：

- 每个文件里的时间不减。文件之间允许交叠：分卷的日期只到整秒，相邻两卷交界处常交叠0.1至0.3秒，导出照原样保留，不把交叠的报文挪到别的文件。CANoe按文件先后回放时，切换文件处时间会往回退一点。要让交界准确，按采集记录给每卷写[start](inputs.md#file-start)。
- 分开写出与合成一个文件用同一套时间规则，每帧写出的时刻和内容相同，只是按源文件分到不同的文件里。
- 按窗口导出时，每个窗口片段一个目录，目录里是这个片段涉及的各源文件。
- 配置了`resampling`时，新报文写进它所依据的原报文所在源文件的输出文件。
- 两个源文件会得到同一个输出文件名（不分大小写比较，例如不同目录下都有`x.asc`），或文件名超过128个字符时，运行前报错；请把源文件改名，或删去split合成一个文件。
- 输出文件名含源文件名。结果目录放得很深、源文件名又很长时，完整路径可能超过Windows默认的260个字符上限，写出时报“找不到文件”；把`--output`的结果目录放浅一些，或删去split合成一个文件。
- 分开写出只由[直接导出](#export-path)完成；走不了直接导出时报错，提示删去split或写false。
- 导出清单`manifest.json`里`split`为`true`，`source_files`列出每个输出文件对应的源文件名与帧数。

省略split（默认`false`）时，全部源文件合成一个文件，文件名是name加扩展名，时间规则相同。

### 多个分卷与写出顺序

没有日期的分卷按逐文件offset接起来：`paths: [{path: part1.asc, offset: 0s}, {path: part2.asc, offset: 100s}]`中两个文件都从0秒计时，写出为0、1、100、101秒。带日期的分卷都从这份导出第一帧所在文件的日期行算起，见上一节。

写出时间一旦倒退就报错，文件不发布，导出不会重新排序原记录。例如相对时间下按offset接续两个文件，但后一个文件的日期比前一个更早。同一来源中有的文件带日期、有的没有时也报错：为没有日期的文件写start；没有日期的文件行首本身就是日历时间（自1970年起的秒数）时，也可设`source_time_reference: epoch`统一按记录时钟写出。

### 整会话导出包含最后一条记录

scope为session时，原帧导出到最后一条记录为止，上面joint.asc在3秒的那一帧也会写出。显式填写的`dataset.domain`终点不晚于最后一条记录时，仍按含起点、不含终点处理。窗口导出和重采样网格的范围不变。配置了`resampling`的整会话导出同样写到最后一条记录：最后时刻原样保留的报文照常写出；要重建的报文在最后时刻的那一帧用来计算它前面的网格点，网格点仍然不含终点。例如某报文从0秒到10秒每秒一帧、按100毫秒重采样，写出0到9.9秒共100帧，9.1到9.9秒由9秒和10秒两帧插值得到。

### 常见报错

|报错要点|原因|处理|
|---|---|---|
|The source already has a date …, so capture_date cannot be written|ASC有日期行、BLF有文件头或写了start，再加日期会把日期算两遍|删去capture_date；需要整体平移写output_offset|
|the BLF file header already has a date, so capture_date cannot be written|同上，在检查配置时就能确定|同上；文件头无效时在paths项为该文件写start|
|The source has no time zone, so it cannot be converted to the target time zone|导出写了timezone，但来源没有按absolute声明时区|在来源`time`中写`time_type: absolute`和`timezone`，或删去导出的timezone|
|Some source files have a date and some do not …|同一来源的文件日期情况不一致|为没有日期的文件写start；行首本身是日历时间时可设`source_time_reference: epoch`|
|Output time goes backwards …|逐文件offset、start或文件日期与读取顺序矛盾|核对各文件的offset和日期，必要时改用start|
|missing required field: name|报文导出没有默认文件名|写name，例如`name: joint`；多个源文件分开写出时写`name: "{source}"`|
|Several files will be written, so the file name must contain {source} …|写了`split: true`且有多个源文件，名字一样会重名|name里加`{source}`，或删去split合成一个文件|
|Placeholder {…} cannot be used here …|整会话导出用了`{window}`、`{n}`，合成一个文件用了`{source}`，或用了只属于转换命令的`{range}`|去掉这个占位符|
|… get the same output file name …|两个源文件的文件名去掉扩展名后相同（不分大小写）|把其中一个源文件改名，或删去split合成一个文件|
|Writing one file per source file (split: true) only works when direct export applies …；Writing one file per source file failed …|这次导出走不了直接导出，见[直接导出与逐帧导出](#export-path)|删去split或写false，合成一个文件导出|
|… needs to decode frames of source …, but this source has no dbc_by_channel …|信号、报文计算或`resampling`要用DBC，来源没写|为来源写`dbc_by_channel`；只导出原始报文时才可以不写|
|改写报文（`edits`）的各种报错|—|见[按信号改写报文](frame-edit.md#edit-errors)一章的“常见报错”|

<a id="csv-format"></a>
## 导出为CSV

`format: csv`把报文写成一张表格，每行一帧。默认合成一个文件，文件名是name加`.csv`；写`split: true`时每个源文件写一个。BLF、ASC、MF4和原始报文CSV来源都可以这样导出。

应用位置：以[dual-grid.yaml](examples/dual-grid.yaml)为基础，找到根级outputs，仅加入或替换其中的`can_frames`子项，保留outputs下其他子项；代码中的outputs只表示位置，不重复粘贴父键。保留未展示的其他根字段，不再添加第二个同名父键。

```yaml
outputs:           # 选择额外导出的数据及格式；默认结果表由运行入口提供
  can_frames:      # 配置原始或重建CAN帧的额外导出；与信号CSV分别设置
    format: csv    # 选择输出报文文件格式；asc为文本，blf为二进制，csv为每行一帧的表格
    name: frames   # 填写输出报文文件名，不含扩展名；一次写出多个文件时用{source}等占位符区分
```

写出的文件用GBK编码，第一行是表头，之后每行一帧，例如：

```text
序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,
0,1,接收,03:59:06.000.0,0x000001ac,标准帧,数据帧,0x08,66 03 E9 57 7C 7D 18 26 ,
1,2,发送,03:59:06.000.18,0x18daf110,扩展帧,数据帧,0x02,0A FF ,
2,1,接收,03:59:08.250.0,0x00000321,标准帧,远程帧,0x04,,
```

|列|内容|
|---|---|
|序号|从0开始，按写出的先后连续编号；分开写出时每个文件各自从0编起。|
|通道|通道编号，从1开始。|
|传输方向|`接收`或`发送`。|
|时间戳|写出时刻的“时:分:秒.毫秒.微秒”。毫秒固定三位，微秒不补零：`.000.18`是0毫秒加18微秒，即0.000018秒。它与导出ASC时“日期行加行首时间”是同一个时刻；来源没有日期时是经过时间，从`00:00:00`起。|
|ID|`0x`加8位十六进制的报文ID。|
|帧格式|`标准帧`或`扩展帧`。|
|帧类型|`数据帧`或`远程帧`。|
|长度|`0x`加两位十六进制的DLC。DLC为9至15的经典帧，数据仍是8个字节。|
|数据|每个字节两位十六进制，后面各跟一个空格；远程帧没有数据。|

使用限制：

- 只能写经典数据帧和远程帧。来源里有错误帧或CAN FD帧时，导出报错并停止，不会丢掉这些帧继续写；这样的数据请导出`asc`、`blf`或`mf4`。
- 不能与`resampling`同用。
- CSV只由[直接导出](#export-path)写出。遇到那一节表中改用逐帧导出的情况时，程序报错并说明原因，不会写出文件。
- 时间精确到微秒，更细的部分舍去。
- 时间戳不带日期；记录跨过午夜时，时间戳从`00:00:00`重新计。

用本项目再读这个文件时，来源按下面这样写，各字段的含义见[原始CSV](text-inputs.md)。记录跨过午夜时，在`reader`里另加`rollover_min_drop: "43200s"`。

应用位置：以自己新建的分析文件为基础，在文件根级加入或替换`sources`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。 示例文件名是待替换的输入路径，须准备相应CSV/DBC/CAN数据；本块本身不是完整任务。

```yaml
sources:                             # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - path: frames.csv                 # 指定单个输入文件；相对路径从本配置文件所在目录计算
    source_type: raw_can_csv         # 选择数据格式；memory内存记录、signal_csv物理量表、can_blf/can_asc/raw_can_csv原始CAN
    dbc_by_channel:                  # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': sample.dbc                # 为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串
    time:                            # 说明输入时间数值的类型、单位、共同起点和校准偏移
      time_type: relative            # 选择时间类型；relative为距共同起点的时间，absolute为日期时间或UTC纪元时间
      unit: s                        # 声明输入时间数值的单位；根据文件说明填写s/ms/us/ns等受支持单位
    reader:                          # 设置当前来源的文本解析、列映射或解码行为；可用子字段取决于来源格式
      time_format: clock-ms-us-v1    # 指定原始CSV时间文本格式；按文件的时间列格式填写
      length_base: 16                # 指定长度文本按几进制解释；从导出格式取得
      channel_origin: 1              # 声明文本通道编号从0还是1开始；从日志格式说明取得
      layout:                        # 说明原始CAN CSV如何组成每条报文
        encoding: gbk                # 声明原始CAN CSV文件的字符编码；按文件实际保存的编码填写，如gbk
        fields:                      # 逐项指定报文时间、ID、数据字节及标志来自哪列或哪个固定值
          timestamp: 时间戳             # 指定报文时间如何从CSV取得；选择column读列或fixed固定值
          frame_id: ID               # 指定报文ID如何从CSV取得；选择column读列或fixed固定值
          channel: 通道                # 指定通道编号如何从CSV取得；选择column读列或fixed固定值
          is_rx: 传输方向                # 指定接收方向标志如何从CSV取得；选择column读列或fixed固定值
          is_extended:               # 指定扩展ID标志如何从CSV取得；选择column读列或fixed固定值
            column: 帧格式              # 填写提供扩展ID标志的实际CSV表头或支持的列索引
            value_map:               # 把CSV原文字转换为扩展ID标志需要的值；左侧来自原表，右侧按字段类型填写
              标准帧: false             # 输入文字标准帧对应右侧目标值；目标类型和含义按本报文字段的定义填写
              扩展帧: true              # 输入文字扩展帧对应右侧目标值；目标类型和含义按本报文字段的定义填写
          is_fd:                     # 指定CAN FD标志如何从CSV取得；选择column读列或fixed固定值
            fixed: false             # 为每一条报文固定填写CAN FD标志；仅当该文件这一属性确实恒定时使用
          frame_kind: 帧类型            # 指定帧种类如何从CSV取得；选择column读列或fixed固定值
          dlc_code: 长度               # 指定数据长度编码如何从CSV取得；选择column读列或fixed固定值
          data: 数据                   # 指定数据字节如何从CSV取得；选择column读列或fixed固定值
```

<a id="can-edits"></a>
## 满足条件时改写报文（edits、when）

分析配置的`outputs.can_frames`里写`edits`，写出报文时把某个信号在报文里的值改成指定的值；每条改写可加`when`，只在某条规则的活动或某个窗口的片段里改，例如“只在充电时把电压写成0”。值可以固定，也可以随时间变化：

|要做的事|写什么|见|
|---|---|---|
|满足条件时写成同一个值|`value`或`raw`加`when`|[满足条件时改写](frame-edit.md#edit-when)|
|按取值表、取值文件或波形变化|`points`、`table`、`wave`|[按取值表改写](frame-edit.md#edit-points)、[用取值文件改写](frame-edit.md#edit-table)、[内置波形](frame-edit.md#edit-wave)|
|每次活动都把同一段曲线从头放一遍|再加`origin: activity`|[每次活动从头放一遍](frame-edit.md#edit-activity)|
|写成别的信号的值，或按原值算出来的新值|`from: 名字`|[写入别的信号或派生量的值](frame-edit.md#edit-from)|
|在原值上加、乘|再加`apply: add`或`multiply`|[与原值相加、相乘](frame-edit.md#edit-apply)|

`when`的起止和计数器与校验码的校正也在[按信号改写报文](frame-edit.md)一章。改写不能与`resampling`同写。

<a id="export-path"></a>
## 直接导出与逐帧导出

程序有两种写出报文的方式，由程序自动选择，配置里不需要也不能指定。两种方式导出的报文和时间相同；先后只在重采样时有一处细微差别，见[重采样怎样写出](#export-resampling)。

**直接导出**是默认方式，原帧导出和重采样都用它。分析读取结束后，程序再读一遍来源文件，找出落在导出范围内的报文，改写时间后成批写出；按窗口导出很多个片段时，也只读这一遍。原始报文CSV来源同样如此：程序整批读出各行的报文字段，再成批写成ASC行或BLF对象。分析部分的读取和计算与没有请求导出时相同，[并行读取](continuous-files.md)照常可用。来源文件会被读两遍，重采样时读三遍，运行期间不要修改、移动或覆盖它们。

开着`diagnostics.integrity`或`diagnostics.trace`时同样走直接导出。分析一侧的诊断与没有请求报文导出时相同；开着`diagnostics.integrity`时，导出索引另外记下每个报文文件的SHA-256。只导出、不做分析的配置里，分析不读来源文件，运行清单里没有输入内容的摘要。

**逐帧导出**在分析读取时把每一帧保存下来，再一帧一帧写出。它比直接导出慢得多，文件越大差别越明显；ASC的报文行一律按[生成格式](#asc-format)写，不保留原行；它只能合成一个文件，不能按源文件分开写出。合成一个文件（省略split）时，只有下列情况使用逐帧导出；写了`split: true`时，遇到这些情况报错并提示删去split或写false：

|情况|原因|
|---|---|
|有多个来源，被导出的来源不参与任何计算，并且没有写`dataset.domain`|没有写分析范围时，分析范围由各来源的首末时间确定；程序沿用原来的读取方式，保证分析看到的时间范围不变。写了`dataset.domain`时走直接导出|
|原始报文CSV的布局没有给出`is_extended`、`is_fd`，要靠DBC识别帧类型|直接导出读CSV时不用DBC；来源没写DBC时逐帧导出也无从识别，报错并提示补充列映射|
|ASC文件中途又出现一个`Begin Triggerblock`，并且各行时间从这一块起重新计|直接导出要求一个文件里各行时间用同一个起点|
|配置了`resampling`，被点名的报文按DBC解码失败，或者实际帧的类型与对应的DBC定义对不上|这两种情况少见，仍由逐帧导出按原来的方式处理|
|`execution.memory_budget_bytes`剩余的额度不够|直接导出需要约64 MiB的工作内存；重采样另要存下第一遍取出的报文，见[重采样怎样写出](#export-resampling)|

后四种情况要到直接导出开始读文件后才能发现。合成一个文件时，程序删除已经写出的内容，改用逐帧导出把来源重读一遍，不需要用户干预；写了`split: true`时，程序删除已经写出的内容并报错。`format: csv`只有直接导出一种写法：遇到上表的情况时报错并说明原因，见[导出为CSV](#csv-format)。

<a id="export-layouts"></a>
### 少见写法的ASC与CSV

直接导出读文件时，常见写法整批处理；下面这些写法改为逐条读出记录，再成批写出。导出的报文和时间与整批处理相同；逐条读比整批处理慢得多，但仍比逐帧导出快得多。

- ASC文件不是`base hex  timestamps absolute`，例如`base dec`或`timestamps relative`。
- CAN FD行不是标准排列：`reader.version`写了`sclicer-asc-v1`或`vector-asc-statistics-v1`，或者没写、程序自动认出是`sclicer-asc-v1`。
- ASC文件中途又出现一个`Begin Triggerblock`，各行时间仍接着前面计。
- 原始报文CSV文件里有双引号，或者时间写成`iso8601`文本。

逐条读出的ASC报文导出ASC时按[生成格式](#asc-format)写，不保留原行。读到文件中途才遇到这些写法时，前面已经整批处理的报文仍保留原行，从遇到的地方起按生成格式写。逐条读的ASC文件总是读完整个文件，也不用多个进程，[只读导出范围内的那一段](#export-range)和[用多个进程读ASC](#export-processes)对它不起作用。

<a id="export-resampling"></a>
### 重采样怎样写出

配置了`resampling`时，直接导出把来源文件读两遍：

1. 第一遍只取出要重建的报文，算出每个网格点上的新报文。要重建的报文是messages点名的报文；`unknown_policy`为`nearest`时，还包括全部未知报文。
2. 第二遍写出：范围内不需要重建的报文按原样写；要重建的报文的原帧不写，新报文按时间插在其间。

同一时刻既有原帧又有新报文时，原帧写在前面。新报文的内容与逐帧导出算出的相同。

BLF来源有一处细微差别：原帧的时刻恰好等于某个网格时刻时，直接导出总是先写原帧；逐帧导出读BLF时经过浮点秒，舍入后的时刻可能比网格时刻晚不到1微秒，这时它先写新报文。两帧的时刻和内容都不受影响。

第一遍取出的报文要留在内存里，直到新报文算完，每帧约占60字节的内存额度；算出的新报文留到写完，每个约占40字节。`unknown_policy`为`nearest`而未知报文很多时，这部分占用较大：例如800万帧未知报文、180万个新报文，约占500 MiB。额度不够时程序改用逐帧导出，结果相同但慢得多；机器内存充足时，可以调大[`execution.memory_budget_bytes`](execution.md)。

被点名的报文数据有问题时，直接导出报出与逐帧导出相同的错误，不再改用逐帧导出把来源重读一遍。例如帧长与DBC定义不符，或者一帧同时符合两条messages规则。

<a id="export-range"></a>
### 只读导出范围内的那一段

按窗口导出，或者写了`dataset.domain`的整会话导出，导出范围两头都有界。这时ASC文件只读范围附近的部分：ASC文件里各行的时间是不减的，程序按时间在文件里对半查找，定位到范围起点，读到范围终点为止；几个窗口相隔较远时，中间的部分跳过不读。文件越大、范围越小，省下的时间越多。

被跳过的部分不再逐行检查。只导出、不做分析的配置里，这部分如果有写坏的行或时间回退，不会被报出来；带分析的配置里，分析读取仍然读完整个文件，按[检查范围](inputs.md#check-scope)检查：默认只检查本次用到的报文，写了`reader.input_check: full`才检查全部行。BLF、原始报文CSV来源和[逐条读](#export-layouts)的ASC文件仍然读完整个文件。

<a id="export-processes"></a>
### 用多个进程读ASC

[`execution.process_count`](execution.md)大于1，并且来源里的ASC文件合计不小于64 MiB时，直接导出另起同样数量（最多4个）的进程来切分ASC文本，导出明显加快。进程数只影响速度，导出的文件逐字节相同。每个进程另占一二百兆字节内存，不计入`execution.memory_budget_bytes`。`process_count`为1（默认值）时不另起进程。

## 使用DBC周期的完整导出例

同时导出信号CSV和重建CAN帧、使用DBC周期的完整例子（下载、命令和逐行结果）见[信号导出页的同名小节](signal-exports.md#dbc-grid-example)。

CAN导出使用每条报文自己的DBC周期，因此period只写mode=dbc，不填driver：Power按1秒、Voltage按0.5秒生成。本例[重建ASC](examples/dbc-grid/results/grid.asc)共6帧：Power在0、1秒，Voltage在0、0.5、1、1.5秒（20、25、30、35V）；Voltage的1.5秒由1秒那一帧和2秒的最后一条记录插值得到。2秒是终点，网格不含终点，不写。
