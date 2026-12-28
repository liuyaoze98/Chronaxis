# 信号绑定与有效期

根级列表`signals`把来源中的一列或一个DBC字段定义为分析信号。多个候选来源时才用`source`引用`sources[].name`，`field`定位原字段，`name`提供表达式使用的名称。信号定义负责输入值转换、有效性检查和最近值的保持时间；后续规则与计算只引用定义好的名字。

本页“输入值”指CSV文本解析成的值，或CAN报文经过DBC解码得到的值。执行这些步骤的程序组件称为读取器。ASC、BLF、MF4报文按扩展名自动识别；MDF里的[测量信号](mdf-files.md#mdf-signals)、CSV或内存才需要用`sources[].source_type`明确选择。测量信号的`field`写通道名。DBC里的比例和偏移在解码时已经执行；`signals`中的换算是其后的额外步骤。“枚举标签”指给离散状态取的文本名称，例如`"idle"`，它是编码转换后的分析值，不是另一个文件中的字段名。

## 数值信号：先运行ASC／BLF最小配置

使用随附[signal-types.asc](examples/data/can/signal-types.asc)和[teaching.dbc](examples/data/can/teaching.dbc)。DBC中Current_mA单位为mA，Enabled编码0/1表示关闭/开启，ModeCode的枚举表将0/7对应为idle/running。解码后的教学数据是：

|时间|Current_mA|Enabled|ModeCode|
|---|---|---|---|
|0ms|5000|0|0|
|100ms|7000|1|7|
|200ms|5000|1|7|
|300ms|5000|0|0|

完整文件[signal-number-minimal.yaml](examples/signal-number-minimal.yaml)只读取电流并求最大值；类型与单位由DBC推导。自动换算见[换算说明](#signal-conversion)。若希望最大值显示为mA，在计算项指定 `unit: mA`；省略时按推导单位A输出，本例为7A。有效期200ms是此教学例的明确选择，未填写的额外设置不需要照抄：

```yaml
# 合成教学配置；请连同配套输入使用，数值仅用于复现本例。
config_version: 4                     # 声明分析文件采用的字段结构版本；当前填写整数4
dataset:                              # 设置本次分析名称及可选的对象、会话和时间范围
  name: signal_example                # 命名本次分析数据集；名称写入结果身份字段
sources:                              # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: data/can/signal-types.asc  # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
    dbc_by_channel:                   # 为每个CAN通道指定解码用DBC文件；键是通道编号的字符串
      '1': data/can/teaching.dbc      # 为这个通道指定DBC文件；路径相对当前配置文件，通道键须为字符串
signals:                              # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: current                     # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                            # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x101'               # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Current_mA              # 填写DBC中的信号名称，大小写须一致
    valid_for: 200ms                  # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
calculations:                         # 列出希望获得的统计或积分结果，每项独立选择范围和算法
  - name: maximum_current             # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: sample_maximum         # 选择计算方法；本例取范围内有效真实样本的最大值
    expr: current                     # 指定参与计算的数值或信号表达式；引用前面已定义的信号
    unit: mA                          # 选择结果的显示单位；将最大电流按毫安输出
execution:                            # 本次分析的执行方式
  process_count: 4                    # 最多4个工作进程；本例仅1个文件，实际最多1个
```

在examples目录执行`chronaxis run signal-number-minimal.yaml --output out-number`，maximum_current应为7000mA。换为BLF只需替换日志路径，不改信号结构。普通最大值计算不需要配置conversion、scope或session。

### 扩展：换算成安培并识别无效值

[signal-number-conversion.yaml](examples/signal-number-conversion.yaml)使用同一日志，修改信号换算、质量要求及计算输出单位设置。先用以下片段替换上一例的signals：

```yaml
signals:                       # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - field:                     # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x101'        # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Current_mA       # 填写DBC中的信号名称，大小写须一致
    invalid_values: [65535.0]  # 列出解析/解码后、额外换算前表示无效的值；按数据规范匹配实际类型和值
    name: current              # 给分析信号取名称；后续表达式和计算通过此名称引用它
    valid_for: 200ms           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    valid_range: [-100, 100]   # 检查换算后的值是否在含两端的上下限内；按传感器或业务允许范围填写
    conversion:                # 设置读取后额外的单位换算；不重复DBC已执行的缩放和偏移
      input_unit: mA           # 声明CSV解析或DBC解码后、额外换算前的单位；查列说明或DBC物理单位
    unit: A                    # 声明分析值的单位；按物理含义填写，无量纲用字符串"1"；未填scale/offset时按已登记的兼容单位换算
```

然后删除上一例计算项中的`unit: mA`；完整的calculations段应为：

```yaml
calculations:                  # 列出本例需要的计算结果
  - name: maximum_current      # 标识最大电流结果
    operation: sample_maximum  # 取有效真实样本的最大值
    expr: current              # 使用上方已换算为A的电流，省略输出unit
```

信号中的5000mA换成5A，计算结果按默认单位A显示为7A。若保留计算项的`unit: mA`，结果仍显示为7000mA。这个例子专门演示额外换算与异常码，因此保留conversion、invalid_values和valid_range；普通计算不需要这些字段。DBC对Current_mA按0.5缩放后输出浮点值，失效码填写解码后的65535.0。valid_range用换算后的安培检查：101A无效、100A有效。样例没有异常值，所以最大值仍为7A。

## 完整字段参考

本表仅适用于单个信号声明；报文组及组内子项另见下方结构表。本表字段相对于`signals[]`：`conversion.scale`即`signals[].conversion.scale`，不是与name并列的scale。CAN的field对象见[报文定位](inputs.md#can-field)；CSV/memory的field则是原字段名称字符串。

下表路径均以`signals[]`开头。省略可选字段时使用表中默认；除明确允许空值的元数据外，不要用`null`代替省略。

| 字段 | 类型、必填与默认 | 控制作用、填写依据、选项与效果 |
|---|---|---|
| `name` | 字符串，必填 | 命名分析信号，供表达式和计算引用。自行取计划内唯一标识，例如`current`；用非保留的英文字母/下划线开头名称，不能含空格。 |
| `source` | 字符串，唯一来源时可省略 | 选择该信号从哪个来源读取。填本文件已定义的`sources[].name`，如`meter`；不是CSV路径。 |
| `field` | 字符串或映射，必填 | 定位来源中的原字段。CSV填表头原文`Current_mA`，内存填`rows[].values`中的键；CAN按DBC填通道、报文ID和信号名，见[定位字段](inputs.md#can-field)。大小写必须对应。CAN信号也可以不查DBC，在这里用`bits`直接按字节和位取值，见[没有DBC：直接按字节和位取值](#signal-bits)。 |
| `dtype` | 字符串，可省略 | 选择分析值类型。`float64`：有限小数；`int64`：-2^63至2^63-1整数；`uint64`：0至2^64-1整数；`bool`：true/false；`enum`：状态名称文本。任何来源都可省略：CAN按DBC推导，信号表CSV按`float64`，内存按各行值的类型；需要别的类型时再按数据含义填写。规则见表后[细则](#dtype-choices-rules)。 |
| `unit` | 非空字符串，CAN可省略 | 选择分析值的目标单位，如`A`、`V`，无量纲写`"1"`。CAN省略时采用DBC单位；DBC未给单位则用unknown，bool/enum用"1"。版本4在未填scale和offset时自动换算已知兼容单位。 |
| `valid_for` | 正时长，可省略 | 限制一次有效更新可被后续时刻沿用多久。依据采样周期和允许的陈旧时间填`200ms`等；0ms、负数、null或无限不合法。省略取period或DBC报文周期的3倍，取不到所需周期时报配置错误。详见本页时间例。[位段信号](#signal-bits)没有DBC周期，`valid_for`与`period`至少写一个。 |
| `period` | 正时长，可省略 | 声明本信号正常更新周期，供省略valid_for时计算默认有效期。查采集设置或设备报文规范，如`100ms`；优先于DBC报文周期，不按相邻记录猜测。省略可用DBC周期，0/null不合法。它不会创建新样本。 |
| `conversion` | 对象，可省略 | 组织读取后的单位换算。版本4仅在scale与offset都未填时，根据input_unit和unit推导完整换算；{}也属于未填系数。显式填写任一系数后，另一项按scale=1或offset=0补齐，再检查整套系数；不叠加第二次自动换算。null无效。 |
| `conversion.input_unit` | 可选非空字符串 | 额外换算前的物理单位。版本4的CAN信号省略时从DBC读取；CSV／内存省略时沿用`unit`，需要换算时应填写输入单位。建议省略而不要写null：版本4自动换算要求单位是文本。DBC声明了非空单位时，还需与输入单位一致。 |
| `conversion.scale` | 有限数，可省略 | 公式为输入值×scale+offset。版本4未填两个系数时自动推导，例如mA→A取0.001；否则省略scale取1。显式系数须符合已知单位关系。bool/enum只允许1，true/false不能作数值系数。 |
| `conversion.offset` | 有限数，可省略 | 乘法之后的加数，单位为目标unit。版本4未填两个系数时自动推导，例如degC→K取273.15；否则省略offset取0。显式系数须符合已知单位关系。bool/enum的offset必须为0。不是时间偏移，true/false无效。 |
| `code_dtype` | 字符串，可省略；仅版本4的enum | 供enum_code读取原始整数编码，选int64或uint64。CAN无缩放整数信号可从DBC推导；其他来源无法确定时须显式声明。只按状态文字比较时可省略。选择须与实际编码类型和范围一致。 |
| `choices` | 二元列表的列表；CAN的enum可从DBC读取，其余默认[] | 把输入代码转换为分析中的真假值或状态名称。每项写`[输入代码, 分析值]`，代码查设备编码表；bool如`[[0,false],[1,true]]`，enum如`[[0,idle],[7,running]]`。数值信号不使用此字段。类型匹配和DBC读取规则见表后[细则](#dtype-choices-rules)。 |
| `valid_range` | 两个数的列表，可省略 | 限制换算后数值的允许上下界，含两端。按传感器量程或分析要求填，例如安培范围`[-100,100]`；下限不得大于上限。101A记OUT_OF_RANGE，既不裁剪成100也不补0。省略时不额外限制该物理范围，类型、缺失等检查仍执行。[]/null非法，bool/enum不适用。 |
| `invalid_values` | 标量列表，默认[] | 列出表示无效的输入值，在额外换算前按类型和值排除。查设备无效码，并确认CSV解析或DBC解码得到的值；例如输入整数65535填`[65535]`，不能填换算后65.535。省略或[]不增加这项排除；null不能代替列表。CAN信号写了这项时，检查配置会核对每个数值能否由DBC解码得到；永远不会命中的值（例如把解码值1038.3000000000002写成1038.3，或写了原始码16383）会报错并给出正确写法。字符串、布尔值和DBC为IEEE浮点的信号不做这项核对。详见原值类型表。 |
| `invalid_raw_codes` | 整数列表，默认[] | 只用于由DBC解码的CAN信号（ASC、BLF、MF4、原始CAN CSV）：写数据规范规定、但DBC取值表没有标出的无效原始码，例如`[16383]`。取值表已经标出的码会[自动排除](#signal-dbc-invalid)，不必再写。检查配置时程序按该信号的DBC换算成与解码结果完全相同的值，并入invalid_values，效果与在invalid_values写对解码值相同。原始码须在信号位长可表示的范围内；DBC为IEEE浮点的信号、已解码CSV与内存来源不能使用，写了会报错。[位段信号](#signal-bits)同样可以写，原始码按它自己的`factor`、`offset`换算。 |
| `dbc_invalid` | `auto`或`ignore`，默认`auto` | 只用于由DBC解码的CAN信号。`auto`：取值表文字表示无效的原始码按无效处理，取值表没有这类文字时不判定，规则见[DBC取值表中的无效码](#signal-dbc-invalid)。`ignore`：不判定，这些码按普通数值参与计算，用于取值表文字有误或确实需要原值的情况。已解码CSV、测量信号与内存来源写此字段会报错。位段信号没有取值表，不能写本项。 |
| `sample_policy` | 字符串，默认backward_hold | 选择两次更新之间如何取得信号值。目前仅支持`backward_hold`：在有效期内沿用最近一次更新；不做线性插值。通常省略。 |
| `same_time_policy` | 字符串，默认error | 控制同一信号同一时刻的多条更新如何处理。`error`：值、值类型、有效性、质量或枚举原码有冲突时报错；这些内容相同的更新合并，并取来源序号最大的一条。`last_by_sequence`：有冲突时也选来源稳定序号最大的更新。依据重复记录处理要求选，不按数值大小或文件名挑选。 |
| `semantic_id` | 非空字符串或null，默认null | 声明业务含义，供预设自动寻找角色或结果追溯。普通计算可省略；自动查找时按[角色表](presets.md#preset-role-requirements)填如`battery.current`，不能自行猜名称。表达式仍用name，不用此点分名称。 |
| `semantic_contract_version` | 非空字符串或null，默认null | 标明semantic_id采用哪一版业务含义约定。只要版本非空，任何信号都必须同时给出semantic_id；普通计算可同时省略这两个字段。普通信号可记录项目自定的非空版本文本；预设自动查找要求字符串`"1"`，含义和单位须符合预设角色表。这是独立业务版本，不随分析配置的整数config_version变化。 |
| `mapping_version` | 非空字符串或null，默认null | 记录原字段到此分析信号的绑定版本，供结果追溯。由项目维护者自行编号，如`"meter-map-2026-01"`；改变列/DBC对应关系时按项目规则更新。省略不影响普通计算，也不会自动生成版本。 |
| `sign_convention` | 非空字符串或null，默认null | 声明正负值对应的物理方向。按设备规范及实际数据核对后填写；充电预设电流要求`positive_is_charge`，即正值表示充电。普通信号可省略或用项目约定非空文本。此声明不取反、不校准；数据方向不符须先处理输入。 |
| `measurement_location` | 非空字符串或null，默认null | 记录实际测量位置。查接线/传感器说明；电池包端填`pack_terminal`。普通信号可省略或填项目约定位置文本；充电预设的电流、电压角色必须为pack_terminal，包括显式角色绑定。不会由信号名称推断或改变测点。 |
| `metadata` | 映射，默认{} | 保存本信号自定义说明，例如`{sensor_serial: S001}`；键和值由项目记录规则决定。省略/{}无附加说明，不能放入这里来启用换算或质量功能。 |

<a id="dtype-choices-rules"></a>

**dtype 与 choices 细则。**

- CAN省略dtype且未提供choices时，按DBC物理值范围推导数值类型；显式choices的目标全部为布尔/字符串时可推导bool/enum。仅DBC有枚举表不会自动改成enum，仍可直接写state == 1；也可以写取值表文字，例如`state == "charging"`，见[状态码与状态文字](#signal-state-text)。
- 信号表CSV省略dtype时按`float64`：检查配置不读文件，不按内容猜类型。数字列直接可用；要做位运算（`bit_test`等）或保持超过2^53的大整数精确时写`int64`/`uint64`，列里是`true`/`false`写`bool`，是状态文字写`enum`并填choices。
- 内存省略dtype时按该字段各行值的类型：全是真假值为`bool`；全是整数为`int64`（有值超过int64上限且没有负数时为`uint64`）；含小数为`float64`；没有任何值为`float64`。含文字，或真假值与数字混在同一字段时报错，并提示怎样声明。
- 信号表和内存填了choices而省略dtype时，与CAN一样按choices的目标确定`bool`或`enum`。显式写出的dtype始终优先。
- choices的代码允许整数/布尔/字符串，类型必须匹配；bool目标只能true/false，enum目标必须非空文本。
- CAN选择enum且未填choices时读取DBC枚举表；没有枚举表或需要自定义标签时可手填choices。DBC取值表的中文文字（GBK或UTF-8编码）按原文读取，例如`BMS_ChrgSta`的2写作“充电中”，条件可直接写`state == "充电中"`；整份DBC按同一种编码判断，西文文字（如`Über`、`°C`）保持原样。文字须与取值表完全相同；写了取值表里没有的文字时报错，列出可选文字，只差大小写、空格或全角/半角时还指出准确写法。
- 若DBC解码值为float（包括0.5或1.0），不能用choices匹配，须保留数值dtype并使用数值条件。不得截断为整数或重复执行DBC缩放。
- CSV/内存的enum需手填choices；bool省略choices时只接受原生布尔。完整写法见本页编码例。

例如同一信号在第1秒收到两条10 A更新，类型和质量相同，普通分析合并为一个更新；收到10 A和20 A时，默认error报错，last_by_sequence采用来源序号较大的值，不按工作进程到达顺序选择。同一别名重复使用同一来源序号仍是错误。此规则用于普通信号更新；逐消息累计保留每条报文的贡献，不因数值相同而去重。

下面两段分别追加到已有的一个`signals`列表项中，不是完整信号配置。第一段用于记录项目自定含义；第二段用于按预设角色查找，仍须按[角色表](presets.md#preset-role-requirements)提供正确单位、方向和测量位置。

```yaml
semantic_id: example.power       # 本项目对功率信号的业务命名
semantic_contract_version: "2"   # 上述业务定义的项目自定版本
```

```yaml
semantic_id: battery.current     # 预设角色表约定的电流含义
semantic_contract_version: "1"   # 当前预设自动查找要求的业务版本
```

只填`semantic_contract_version: "2"`而没有`semantic_id`会在配置加载时报错；单独填写`semantic_id`可以记录业务含义，但不等于满足预设自动查找要求。

<a id="signal-field-decisions"></a>
## CAN信号的默认值与报文集中绑定

CAN的`dtype`和`unit`可以省略：程序读取所绑定信号的DBC定义，数字状态保持数字类型，因此`state == 1`或`state == 0x1`都可用于条件；DBC有取值表时也可以直接写文字`state == "charging"`，不必改dtype，见[状态码与状态文字](#signal-state-text)。想让结果表显示状态文字时再填`dtype: enum`，省略`choices`即可读取DBC的枚举表，此时同样可以写码或文字；手填`choices`时采用手工表，不再另外合并DBC表。

如果DBC解码结果是浮点数（包括`1.0`这种没有小数部分的浮点值），当前不能将它作为`enum`编码，手填`choices`也不能解除此限制。此时应使用数值类型，例如`dtype: float64`，再通过`state == 1`等数值条件判断状态，不要截断或取整编码来规避限制。

仅当缺少这些默认信息时，加载配置才读取DBC，并在同次加载中复用同一数据库。DBC没有单位时标为unknown，不声称已经确认物理单位；CSV和内存没有DBC，仍须写unit；dtype可省略，取值见上方[细则](#dtype-choices-rules)。DBC修改后要重新加载计划。

同一条报文的多个信号可以共用定位和周期。本节改用专门的配套输入：[pack.asc](examples/grouped/pack.asc)、[pack.dbc](examples/grouped/pack.dbc)，以及[完整配置](examples/grouped/analysis.yaml)，三者保存在同一目录。此DBC的0x120报文同时定义PackVoltage和ChargeState；不能将下面片段放进前面的teaching.dbc例子。

以下是完整配置中的signals摘录，已包含在下载文件中。DBC周期100ms使voltage默认有效300ms；state显式覆盖为200ms。

```yaml
signals:                     # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - frame_id: 0x120          # 选择本组所属报文；从DBC取得ID，所有子信号须属于该报文
    signals:                 # 列出本报文需要的子信号；继承组级定位，可覆盖周期、有效期和同刻策略
      - name: voltage        # 给分析信号取名称；后续表达式和计算通过此名称引用它
        signal: PackVoltage  # 填写本组报文内的DBC信号名称；大小写须一致
      - name: state          # 给分析信号取名称；后续表达式和计算通过此名称引用它
        signal: ChargeState  # 填写本组报文内的DBC信号名称；大小写须一致
        dtype: enum          # 选择分析值类型；float64小数、int64有符号整数、uint64非负整数、bool真假、enum状态名称
        valid_for: 200ms     # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
```

实际输出：[计算表](examples/grouped/results/session_results.csv)、[事件表](examples/grouped/results/event_results.csv)。

在这三个文件所在目录运行`chronaxis run analysis.yaml --output pack-result`。0、0.1、0.2秒电压分别为40、42、41V，peak_voltage为42V；状态依次为idle、charging、idle，在0.1秒产生一次charging上升沿。0.4秒无关报文只确定来源终点。

分组还可共用channel、is_extended、is_fd、valid_for、same_time_policy。子信号不重复source或报文定位；它自己的dtype、unit、choices、conversion和质量条件仍独立。分组只减少重复声明，不合并不同信号的数值或更新时刻。

### 报文组与组内信号的字段位置

报文组是signals列表中的另一种结构，不能按单信号表给组本身填写name/field。

|位置|用途与填写规则|
|---|---|
|signals[].frame_id|选择组内所有信号所属报文；必填，从DBC取得ID。|
|signals[].signals|列出该报文中要使用的子信号；必填非空列表。|
|组级source|选择本组使用的输入来源。整个计划仅声明一个来源时可省略；多个来源时填写sources[].name，即使只有一个来源是CAN。|
|组级channel、is_extended、is_fd|限定公共通道与帧类型；可省略以使用当前唯一匹配。不能放进子项。|
|组级period、valid_for、same_time_policy|设置全组的周期、有效期和同刻冲突处理；均可省略。子项填写同名字段时只覆盖自身。|
|signals[].signals[].signal|选择DBC信号；必填，名称必须属于组级指定的报文。|
|signals[].signals[].name|定义分析别名，供后续表达式引用；必填。|
|子项dtype、unit、choices、conversion及质量/语义字段|只影响本信号，允许值沿用上方单信号参考；CAN推导及省略条件相同。|
|子项禁止字段|不能填写field、source、signals、frame_id、channel、is_extended、is_fd。不同报文必须另建组。|

例如sources同时声明CAN来源bus和CSV来源meter时，应在报文组的frame_id同级填写source: bus；不要在组内每个子信号重复填写source。仅有一个CAN来源并不意味着整个计划只有一个来源。

### 不同来源怎样填写布尔值

|来源|未填写choices时|需要其他编码时|
|---|---|---|
|memory|values中使用原生true/false|整数0/1等须提供choices，例如[[0,false],[1,true]]。|
|signal_csv|单元格只接受精确小写文本true/false|True、FALSE、1、前后带空白均不自动转换；须定义与原单元格对应的choices。|
|CAN|只有读取器提供原生bool时可直接接受|DBC输出整数0/1时显式填写[[0,false],[1,true]]；float编码不能用此映射。|

CSV先按reader.missing_values匹配缺失标记，再解析布尔；例如NA在缺失列表中时产生无效值，不报布尔格式错误。choices中每个输入代码按类型和值必须唯一；多个不同代码可以映到同一个分析值，例如[[0,false],[1,true],[2,true]]。CSV还会检查文本歧义：整数1与字符串"1"不能同时作为两种输入码。


<a id="signal-bits"></a>
## 没有DBC：直接按字节和位取值

有些报文不在DBC里，或者手上根本没有DBC。典型的是诊断应答：它按“第几个字节是什么”来读，通常不写进DBC。这时在信号的`field`里用`bits`代替`signal`，直接写“从第几个字节开始、占几个字节、哪种字节序、怎样换算”。定义好之后，它与DBC信号一样用于表达式、规则和计算。

### 完整例子：从诊断应答里取温度

配套输入[diag.asc](examples/bits/diag.asc)与[完整配置](examples/bits/analysis.yaml)保存在同一目录。数据是合成的教学数据，不是车辆实测。

控制器在报文0x7E8上应答诊断仪。同一个报文ID上有几种不同的应答，字节从0数：

| 时间 | 数据字节（第0～7字节） | 这一帧是什么 |
|---|---|---|
| 0秒 | `05 62 F1 90 03 84 00 00` | 读标识F190的应答；第4、5字节0x0384＝900，温度50.0 ℃ |
| 1秒 | `05 62 F1 8C 00 2A 00 00` | 读标识F18C的应答；同一位置是别的量 |
| 2秒 | `05 62 F1 90 03 8E 00 00` | 读F190的应答；910，51.0 ℃ |
| 3秒 | `03 7F 22 31 00 00 00 00` | 否定应答：第1字节是0x7F |
| 4秒 | `05 62 F1 90 03 98 00 00` | 读F190的应答；920，52.0 ℃ |
| 5秒 | `02 7E 00` | 只有3个字节的应答 |
| 6秒 | `05 62 F1 90 03 A2 00 00` | 读F190的应答；930，53.0 ℃ |

第1字节是应答的服务号（0x62表示读数据成功），第2、3字节是数据标识，第4、5字节是数据，高字节在前。温度＝原始值×0.1－40。7秒处另有一条无关报文，只用来确定记录的终点。

配置里定义两个信号：`coolant_temp`取读F190应答里的温度，`reply_service`取每一帧的服务号。

```yaml
config_version: 4                     # 声明分析配置结构版本；当前必须填写整数4
dataset:                              # 设置本次分析名称及可选的对象、会话和时间范围
  name: diagnostic_reply              # 命名本次分析数据集；名称写入结果身份字段
sources:                              # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: diag.asc                   # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
signals:                              # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - frame_id: '0x7E8'                 # 选择本组所属报文；从DBC取得ID，所有子信号须属于该报文
    channel: 1                        # 指定本组信号所在的CAN通道；来源没有dbc_by_channel时必须写，第一个通道是1
    valid_for: 3s                     # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    signals:                          # 列出本报文需要的子信号；继承组级定位，可覆盖周期、有效期和同刻策略
      - name: coolant_temp            # 给分析信号取名称；后续表达式和计算通过此名称引用它
        unit: degC                    # 声明分析值的单位；按物理含义填写，无量纲用字符串"1"；按已登记的兼容单位换算数值
        bits:                         # 不查DBC，直接按字节和位从报文取值；与signal二选一
          byte: 4                     # 按字节写位置：从第几个字节开始；第一个字节是0
          byte_count: 2               # 按字节写位置：占几个字节；省略为1
          byte_order: big_endian      # 选择字节序；big_endian高字节在前（Motorola），little_endian低字节在前（Intel）
          factor: 0.1                 # 设置换算倍率；物理值＝原始值×factor＋offset，省略为1
          offset: -40                 # 设置换算加数；物理值＝原始值×factor＋offset，省略为0
          only_if:                    # 限定哪些帧带这个信号；键是带引号的字节序号，值是该字节须等于的数
            '1': 0x62                 # 第1字节须等于右边的值；字节从0数，序号要加引号
            '2': 0xF1                 # 第2字节须等于右边的值；字节从0数，序号要加引号
            '3': 0x90                 # 第3字节须等于右边的值；字节从0数，序号要加引号
      - name: reply_service           # 给分析信号取名称；后续表达式和计算通过此名称引用它
        bits:                         # 不查DBC，直接按字节和位从报文取值；与signal二选一
          byte: 1                     # 按字节写位置：从第几个字节开始；第一个字节是0
rules:                                # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: negative_reply              # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: rising_edge            # 选择活动或变化识别算法；本例condition由false变为true时产生瞬时事件
    condition: reply_service == 0x7F  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
calculations:                         # 列出希望获得的统计或积分结果，每项独立选择范围和算法
  - name: temp_min                    # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: sample_minimum         # 选择计算方法；本例取范围内有效真实样本的最小值
    expr: coolant_temp                # 指定参与计算的数值或信号表达式；引用前面已定义的信号
    unit: degC                        # 选择结果单位；从该运算和输入单位支持的输出单位中选择
  - name: temp_max                    # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: sample_maximum         # 选择计算方法；本例取范围内有效真实样本的最大值
    expr: coolant_temp                # 指定参与计算的数值或信号表达式；引用前面已定义的信号
    unit: degC                        # 选择结果单位；从该运算和输入单位支持的输出单位中选择
  - name: temp_mean                   # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: time_weighted_mean     # 选择计算方法；本例按有效值持续时长加权求平均
    expr: coolant_temp                # 指定参与计算的数值或信号表达式；引用前面已定义的信号
    unit: degC                        # 选择结果单位；从该运算和输入单位支持的输出单位中选择
```

与用DBC的配置相比，有三处不同：

- **来源不写`dbc_by_channel`。** 信号全是`bits`写法时用不到DBC，检查配置和运行都不读任何DBC。
- **要自己写通道。** 平时通道取自`dbc_by_channel`的键；没有它时，在信号或信号组上写`channel`。同一个来源的位段信号只能在一个通道上。
- **要自己写有效期。** DBC信号的默认有效期来自DBC里的报文周期；位段信号没有这个来源，`valid_for`与`period`至少写一个。

在这两个文件所在的目录运行`chronaxis run analysis.yaml --output diag-result`。实际输出：[计算表](examples/bits/results/session_results.csv)、[事件表](examples/bits/results/event_results.csv)。

| temp_min (degC) | temp_max (degC) | temp_mean (degC) |
|---|---|---|
| 50.0 | 53.0 | 51.28571428571428 |

结果怎样得到：

- **只有四帧更新了温度。** 0、2、4、6秒的四条读F190的应答符合`only_if`，得到50.0、51.0、52.0、53.0 ℃，所以最小是50.0，最大是53.0。
- **另外三帧没有影响温度。** 1秒的F18C应答和3秒的否定应答不符合`only_if`；5秒的帧只有3个字节，够不到第4、5字节。这三帧都不更新`coolant_temp`，它保持上一次的值。假如不写`only_if`，1秒那帧会被当成0x002A×0.1－40＝-35.8 ℃，3秒那帧会被当成-40.0 ℃，结果就错了。
- **时间加权平均**按每个值保持的时长算：50.0保持2秒、51.0保持2秒、52.0保持2秒、53.0保持1秒，(50×2＋51×2＋52×2＋53×1)÷7＝359÷7≈51.2857。
- **事件表有一条`negative_reply`**，在3秒：`reply_service`从0x62变成0x7F。

### 位置的三种写法

`bits`里的位置有三种写法，只能选一种。

**按字节写**：整字节的量用这种，不用算位号。

```yaml
field:                      # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
  frame_id: '0x7E8'         # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
  bits:                     # 不查DBC，直接按字节和位从报文取值；与signal二选一
    byte: 4                 # 按字节写位置：从第几个字节开始；第一个字节是0
    byte_count: 2           # 按字节写位置：占几个字节；省略为1
    byte_order: big_endian  # 选择字节序；big_endian高字节在前（Motorola），little_endian低字节在前（Intel）
```

**取一个字节里的一位或几位**：状态位、标志位用这种，写第几个字节的第几位，不用算位号。

```yaml
field:                      # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
  frame_id: '0x7E8'         # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
  bits:                     # 不查DBC，直接按字节和位从报文取值；与signal二选一
    byte: 3                 # 从第几个字节取；第一个字节是0
    bit: 5                  # 从这个字节的第几位开始；最低位是0，最高位是7
    bit_count: 2            # 占几位，向高位数；只取一位时不用写
```

这一段取第3字节的第5、6位。`bit`加`bit_count`不能超出这个字节；它不涉及字节序，不用写`byte_order`。跨字节的几位用下面的写法。

**按位写**：照DBC或信号矩阵抄的时候用这种，数字的含义与DBC文件相同。

```yaml
field:                      # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
  frame_id: '0x7E8'         # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
  bits:                     # 不查DBC，直接按字节和位从报文取值；与signal二选一
    start_bit: 39           # 按位写位置：起始位，含义与DBC文件相同；与byte二选一
    bit_count: 16           # 按位写位置：位数，1至64
    byte_order: big_endian  # 选择字节序；big_endian高字节在前（Motorola），little_endian低字节在前（Intel）
```

上面的整字节写法与按位写法取的是同一段位（第4、5字节）。位号的算法：位号＝字节序号×8＋字节内的位号；字节内最低位是0，最高位是7。所以第4字节的最高位是4×8＋7＝39。

`byte_order`决定多个字节怎样拼成一个数，也决定`start_bit`指的是哪一头：

| `byte_order` | 字节怎样拼 | `start_bit`指哪一位 | 例：第4、5字节是`03 84` |
|---|---|---|---|
| `big_endian`（Motorola） | 高字节在前 | 最高位 | 0x0384＝900，`start_bit: 39` |
| `little_endian`（Intel） | 低字节在前 | 最低位 | 0x8403＝33795，`start_bit: 32` |

什么时候必须写`byte_order`：按位写时必须写；按字节写且多于1个字节时必须写。只取1个字节时不用写。它没有默认值，是为了避免漏写时悄悄按错的顺序解。

有些信号矩阵里，高字节在前的信号写的是最低位的位号。这种写法这里不支持：请换算成最高位的位号，或者改用按字节的写法。写完后用下一节的办法核对。

### 核对写得对不对

位号最容易写错。运行`chronaxis explain analysis.yaml`，输出的`Input signals:`下面每个位段信号有一行，其中`bits:`之后是版式说明，照着报文能对上。本例实际输出的这两行：

```text
  coolant_temp ← source_1 channel 1, frame 0x7E8 (2024), bits: bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62, byte 2 = 0xF1, byte 3 = 0x90; unit degC; expire time valid_for=3s; sample policy=hold the latest valid value until it expires (backward_hold) (default)
  reply_service ← source_1 channel 1, frame 0x7E8 (2024), bits: byte 1, unsigned, value = raw; unit unknown; expire time valid_for=3s; sample policy=hold the latest valid value until it expires (backward_hold) (default)
```

每行`bits:`到第一个`; unit`之间的部分就是版式：占哪几个字节、字节序、有无符号、怎样换算，以及`only_if`限定的字节。

不满一个字节的位段会写出字节内的位号，例如`byte 1 bits 4-7, byte 2`表示第1字节的高4位加第2字节整个。

### bits的全部键

| 键 | 类型 | 必填情况 | 含义与取值 |
|---|---|---|---|
| `byte` | 整数，0至63 | 与`start_bit`二选一 | 从第几个字节开始，第一个字节是0。单独写或加`byte_count`取整字节，加`bit`取这个字节里的几位。 |
| `byte_count` | 整数，1至64 | 可省略，默认1 | 占几个字节。只能与`byte`一起写，不与`bit`同写。分析信号最多8个字节；9至64个字节的一段不是一个数，只能用于[解码导出](frame-decode.md#decode-bits)和[改写报文](frame-edit.md#edit-bytes)。 |
| `bit` | 整数，0至7 | 可省略 | 从这个字节的第几位开始，最低位是0，最高位是7。只能与`byte`一起写。 |
| `start_bit` | 整数，0至511 | 与`byte`二选一 | 按位写：起始位，含义见上一节。 |
| `bit_count` | 整数，1至64 | 写了`start_bit`时必填；写了`bit`时可省略，默认1 | 位数。与`start_bit`一起写时最多64；与`bit`一起写时最多8，并且不能超出这个字节。 |
| `byte_order` | `big_endian`或`little_endian` | 按位写时必填；按字节写且多于1个字节时必填 | 字节序。没有默认值。 |
| `signed` | 布尔 | 可省略，默认`false` | 原始值是否按有符号数（补码）解释。8位的0xFF：`false`时是255，`true`时是-1。 |
| `factor` | 数，不能为0 | 可省略，默认1 | 物理值＝原始值×`factor`＋`offset`。 |
| `offset` | 数 | 可省略，默认0 | 同上。 |
| `only_if` | 对象 | 可省略 | 只有这些字节都等于给定值的帧才带这个信号。键是带引号的字节序号，值是0至255的整数，写法见上面的例子。省略表示这个报文ID的每一帧都带。 |

`factor`、`offset`都写整数时结果是整数，有一个写小数时结果是小数。换算只在取值时做一次；信号上的`conversion`是另外一步单位换算，两者不重复。

位段之间可以重叠，例如同时取一个整字节和它的低4位。同一个报文ID上，位段信号也可以和DBC信号一起用。

### 哪些帧会更新位段信号

通道、报文ID和帧类型相符的帧里，下面两种帧不更新信号，信号保持上一次的值，直到有效期结束：

- **不符合`only_if`的帧。** 用于同一个报文ID上有几种内容的情况，见上面的例子。
- **比位段所需字节短的帧。** 例如取第4、5字节至少要6个字节，3个字节的帧够不到。这不算错误，运行照常继续。

这与DBC信号不同：DBC信号所在的报文解码失败时，记一次无效更新，覆盖上一次的值。

### 与DBC信号的其他差别

| 方面 | DBC信号 | 位段信号 |
|---|---|---|
| 单位 | 省略时读DBC | 写在信号的`unit`上；不写记为`unknown` |
| 数据类型 | 省略时按DBC推导 | 省略时：`factor`、`offset`都是整数为整数，否则为`float64` |
| 有效期 | 省略时取DBC报文周期的3倍 | `valid_for`与`period`至少写一个 |
| 无效值 | 取值表里标为无效的码自动排除 | 没有取值表，不会自动排除；用`invalid_raw_codes`或`valid_range`自己写 |
| 状态文字 | 可以直接写DBC取值表里的文字 | 没有取值表；要用文字时写`dtype: enum`和`choices` |
| 计算间隔选`dbc`方式 | 用DBC里的报文周期 | 用信号上声明的`period`；没有声明时报错 |

`dbc_invalid`只对DBC信号有意义，位段信号上不能写。

### 当前限制

- 高性能积分器（`chronaxis fast run`）不读位段信号；同一份配置可以用`chronaxis run`运行。
- 按信号重建报文的导出规则（`outputs.can_frames.resampling`）仍只认DBC信号。导出原帧不受影响。
- 分析信号只支持1至64位的整数位段；DBC里声明为IEEE浮点的信号不能这样写。
- 跨多帧的长应答（诊断的多帧传输）不支持，只能取单帧里的字节。
- 输入全是BLF文件时，有位段信号的来源由通用的ASC/BLF读取方式读取，不用改配置；但这时不能显式写`source_type: can_blf`，也不能写只有它才接受的`legacy_profile`、`reader.decode_scope`。

## 怎样选择转换、编码和质量字段

先确认CSV解析或DBC解码得到什么，再决定是否需要额外转换或剔除。下面六项分别处理不同问题；原始CAN表的value_map用于报文结构字段，不能替代分析信号的choices。

| 字段 | 什么时候填写、根据什么选择 | 省略或填写后的例子 |
|---|---|---|
| conversion.input_unit | 核对CSV列说明或DBC解码后的物理单位。目标单位由unit声明。 | 版本4的CAN来源可从DBC取得mA，unit填A即把5000换成5；CSV/内存须声明输入mA。详见[换算](#signal-conversion)。 |
| conversion.scale | 版本4通常省略，由已知单位关系决定。 | mA→A倍率为0.001；A→A倍率为1。显式-1或2不符合A→A的单位关系，会被拒绝。 |
| choices | 原始开关/状态是代码时，依据设备编码表逐项对应；作用于解析后的编码，不是给任意文字改名。 | bool的整数0/1需[[0,false],[1,true]]；enum的整数1→running需[[1,running]]。省略时bool只接受布尔输入，CAN的enum可从DBC枚举表取得映射；其他来源缺少映射会被拒绝。见[编码例子](#signal-choices)。 |
| valid_range | 根据传感器物理范围或已确认的业务允许范围填写，使用转换后的单位；不为让结果通过随意扩大。 | mA→A后5A落在[-100,100]内；101A产生OUT_OF_RANGE，保持无效直到后续有效更新。省略不加这项范围限制。 |
| invalid_values | 根据数据规范中的“无效哨兵”填写，先确认读取器解析/解码后的类型和值。 | CSV文字65535.0解析为整数，应填[65535]；省略[]不增加哨兵检查。不能用它接管坏文本解析错误。见[类型对照](#signal-invalid-values)。 |
| invalid_raw_codes | 数据规范规定了无效码、DBC取值表却没有标出时填写；照抄规范里的原始码。取值表已标出的码会自动排除；规范规定的是一段范围时改用valid_range。 | 规范规定电流原始码16383无效、取值表没有标出时填[16383]，按0.1倍、−600偏移换算后排除解码值1038.3000000000002。省略[]不增加排除。 |
| dbc_invalid | 默认auto即可。检查配置列出的自动排除结果与数据规范不符（例如把正常值标成了Reserved）时写ignore，再按规范写invalid_raw_codes或valid_range。 | 检查配置显示current按取值表排除12001～16381（Reserved~）、16382、16383，与规范一致时不用写。 |
| measurement_location | 需要预设核对测量位置或追溯时，根据实际测点填写；不按信号名字猜。 | 电池包端测量填pack_terminal。普通信号省略不限制位置；充电预设的电流/电压角色缺少或填错位置会被拒绝。见[预设角色](presets.md#preset-role-requirements)。 |

<a id="signal-choices"></a>
## 布尔和枚举

布尔信号在表达式中表示真假；枚举信号表示离散状态名称，例如`idle`和`running`。这些名称是配置作者根据设备编码含义取的文本，后续表达式须使用相同拼写。两者都不参与数值缩放。

使用本页已给出的`signal-types.asc`和对应DBC。两个完整最小文件分别为[开关映射](examples/signal-bool-minimal.yaml)、[状态映射](examples/signal-enum-minimal.yaml)，均包含dataset、sources、signals及一条上升沿规则，可直接执行`chronaxis run 文件名.yaml --output 输出目录`。

开关配置将DBC信号Enabled的整数0变成false、1变成true；`condition: enabled`在100ms从假变真，输出一个事件。状态配置从DBC枚举表将ModeCode的0变成`idle`、7变成`running`；`condition: mode == "running"`也在100ms产生一个事件。300ms为分析终点，不计入会话范围。

完整扩展文件[signal-state-combined.yaml](examples/signal-state-combined.yaml)同时绑定两个DBC信号，运行应得到100ms的一个enabled_running事件。以下片段替换最小数值例的signals；同时将calculations删除，并改用下方规则。两个信号和来源均已在本页日志及DBC中定义；本扩展示例保留手工choices以演示覆盖DBC映射，普通枚举最小例直接省略choices。

```yaml
signals:                                      # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: enabled                             # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                                    # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x102'                       # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Enabled                         # 填写DBC中的信号名称，大小写须一致
    valid_for: 200ms                          # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                                  # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
  - name: mode                                # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                                    # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x103'                       # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: ModeCode                        # 填写DBC中的信号名称，大小写须一致
    dtype: enum                               # 选择分析值类型；float64小数、int64有符号整数、uint64非负整数、bool真假、enum状态名称
    valid_for: 200ms                          # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                                  # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, idle]
      - [7, running]
rules:                                        # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: enabled_running                     # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: rising_edge                    # 选择活动或变化识别算法；本例condition由false变为true时产生瞬时事件
    condition: enabled and mode == "running"  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
```

每项`choices`只有左右两个值：左边是输入代码，右边是分析值。`[7,running]`不表示从第7列读取；列由field选择。bool映射右边必须是YAML真假值，不能写字符串`"true"`；enum右边必须是非空文本。未列入映射的可解析代码成为无效更新，旧状态不再沿用。

代码按类型匹配：整数`1`、布尔`true`和字符串`"1"`是不同代码。CSV只有文字，若同时声明整数1和字符串"1"，两者都对应单元格文字1，无法区分，会在建立来源时被拒绝；正常代码文字也不能同时列入missing_values。没有choices时，bool只接受原生布尔输入，不把任意非零数当真；enum必须具有手工映射或可读取的DBC枚举表。不能解析的CSV文本可能直接触发读取错误，不能依赖映射将所有坏文本变成未知。

<a id="signal-state-text"></a>
## 状态码与状态文字

DBC的取值表（`VAL_`）把状态码对应到文字，例如[分组示例](#signal-field-decisions)的ChargeState：0为idle，1为charging。条件里写码或写文字都可以，不必为此改dtype：

| 信号类型 | 写码 | 写文字 | 结果表中显示 |
|---|---|---|---|
| 省略dtype（数值） | `state == 1` | `state == "charging"`，检查配置时按取值表换成1 | 数字 |
| `dtype: enum` | `state == 1`，检查配置时换成对应文字 | `state == "charging"` | 文字 |

- 只用于`==`和`!=`。文字没有大小顺序，`state > "idle"`会报错。
- 同一文字对应多个码时，`==`表示等于其中任一个，`!=`表示都不等于。
- 文字对应的码全部按无效处理时（例如取值表标为Invalid，见[DBC取值表中的无效码](#signal-dbc-invalid)），写这段文字会报错，因为这样的条件永远不会成立。
- 枚举信号写码时，如果这个码的文字也用于其他码，按文字比较无法区分，报错并提示改写`enum_code(state) == 1`。
- 没有取值表的信号（已解码CSV、内存数据或DBC没有`VAL_`）只能写数字。信号另做了单位换算（scale或offset不为默认）时，也只能写换算后的数字。
- 充电预设的`mode_value`同样可以写码或文字，见[充电预设参数](presets.md#preset-charge-parameters)。

**文字必须与取值表完全相同。** 大小写、空格（包括首尾空格）、全角与半角字符、标点都算在内，程序不做模糊匹配。写成`"Charging"`、`"charging "`或全角的`"ｃｈａｒｇｉｎｇ"`时，检查配置会报错，列出可选文字，并指出取值表中的准确写法，例如：

```text
state: the value table has no text 'Charging'; the value table writes it as 'charging' (different case, spaces or full-width/half-width characters); the text must match the value table exactly; choose from: 'idle', 'charging'
```

最稳妥的做法是从DBC或报错提示中复制文字，不要手敲。GBK或UTF-8编码的中文取值表按还原后的中文比较，例如`"充电中"`。

**引号决定按文字还是按码比较。** 带引号的`"2"`是文字，按取值表里的文字查找；不带引号的`2`是数字，直接比较状态码（DBC解码后的值）。取值表里码和文字一致时（例如2对应“2”）两种写法结果相同；不一致时结果不同，例如取值表`0 "1"`、`1 "0"`：

| 写法 | 选中的状态码 |
|---|---|
| `state == "1"` | 0（文字“1”对应码0） |
| `state == 1` | 1 |

带引号的数字文字对应的码不是这个数字时，检查配置和运行输出会逐处提醒，例如`rules[0].condition: state compared with text '1' uses the value table text: text '1' is state code 0, not state code 1; to compare state code 1, remove the quotes; write it as state == 1.`（按取值表文字比较时，文字'1'对应状态码0，不是状态码1）。取值表里没有这段文字时报错，并提示去掉引号按状态码比较。YAML中充电预设的`mode_value: 2`是状态码，`mode_value: "2"`是文字；`condition: "state == 2"`外层的引号只是YAML语法，表达式里的2仍是数字。

<a id="signal-conversion"></a>
## DBC解码与信号额外换算

CAN读取器先从位编码取得数值，再执行DBC的factor和offset。CSV读取器先把单元格文本解析成数值或编码。signals.conversion中的scale/offset作用于读取器交付的值：`分析值 = 读取器输出值 × scale + offset`。DBC已完成的换算不应再填写一次。

| 读取器输出和目标 | signals中unit与conversion的填写 | 结果或检查 |
|---|---|---|
| 已解码5000mA，分析需要A | 版本4填unit=A，CAN从DBC取得mA，CSV/内存填conversion.input_unit=mA；不填scale/offset | 得到5A |
| DBC已经输出5A，分析仍需要A | unit和conversion均可省略，采用DBC单位 | 保持5A |
| 已解码25degC，分析需要K | 版本4填unit=K，CAN从DBC取得degC；CSV/内存填conversion.input_unit=degC，不填scale/offset | 得到298.15K |
| 已知单位A→A，想填scale=2或offset=-2 | 当前公开入口拒绝 | 这两个字段不是任意标定入口 |
| 已知单位A→A，想填scale=-1反向 | 当前公开入口拒绝 | sign_convention只声明方向，不能改变数值 |
| 任一单位不在当前单位表 | 有限scale/offset仍按声明执行，单位关系记unverified | 表示程序没有验证单位关系，不代表换算正确 |
| DBC没有给单位（如方向、模式、计数），分析按无量纲使用 | 填unit='1'和conversion.input_unit='1'，不填scale/offset | 单位关系已核实，fast可以使用该信号。只写unit='1'会报`the DBC gives signal … no unit`（DBC没有给这个信号单位）；两项都不写时普通分析按unknown标为unverified，fast拒绝 |

已登记单位支持电学单位、时间、温度、温差、角度、转速、压力及组合单位，完整规则见[表达式的单位说明](expressions.md)。例如degC→K允许273.15偏移；绝对温度与温差不能互换。

版本4中，scale和offset都省略才自动推导；填其中任何一项就表示用户给出完整换算，另一项分别补1或0。不同的未知单位无法自动换算，应显式提供有依据的系数，结果仍标为unverified。整数信号的换算倍率或偏移含小数时，分析类型提升为float64；不能精确表示的大整数会记为PRECISION_LOSS。当前公开signals没有direction_factor字段。

若业务需要校准或改变方向，可在进入Chronaxis前明确处理输入，例如把确认以放电为正的电流乘-1写入新的CSV列，再按A→A、scale=1、offset=0绑定；保留原文件并记录处理公式。充电预设的具体方向要求见[角色要求](presets.md#preset-role-requirements)。

<a id="signal-invalid-values"></a>
## 原值类型与无效值

“额外转换前的值”已经过读取器解析或DBC解码，不一定等于文件中的文字，更不等于CAN原始位编码。invalid_values按原生类型和值同时匹配；目标dtype=float64不会把匹配前的所有值都变成float。

| CSV单元格文字 | 读取器交付值 | 对应invalid_values写法 |
|---|---|---|
| 65535或65535.0 | 整数65535 | [65535]；[65535.0]不会命中整数 |
| 1.5 | 浮点数1.5 | [1.5] |
| NA，且列入sources[].reader.missing_values | 缺失值None | 优先用missing_values处理文本缺失标记 |
| bad，未声明为缺失文本 | 无法解析为数值 | 读取报错；不能保证交给invalid_values再处理 |

missing_values匹配CSV原始单元格文字，invalid_values匹配解析后的类型和值。CAN场景若DBC把编码65535解码成6553.5，在invalid_values须写解码后的6553.5，写65535不会命中；更简单的做法是把原始码写进invalid_raw_codes，由程序按DBC换算。DBC取值表已标出的无效码会[自动排除](#signal-dbc-invalid)，这里的写法用于数据规范规定、取值表没有标出的码。

DBC换算的结果常是二进制浮点数，看起来是整齐小数的值不一定写得对。例如某电流信号为14位、倍率0.1、偏移−600，取值表有`16383 "Invalid"`：原始码16383解码为1038.3000000000002，而不是1038.3。下表是几种写法在检查配置时的结果：

| 写法 | 检查配置的结果 |
|---|---|
| 不写任何无效声明 | 通过；取值表把16383标为Invalid，程序[自动排除](#signal-dbc-invalid)，效果与下一行相同 |
| `invalid_raw_codes: [16383]` | 通过；程序按DBC换算得到1038.3000000000002，并入invalid_values |
| `invalid_values: [1038.3000000000002]` | 通过；效果与上一行相同 |
| `invalid_values: [1038.3]` | 报错：1038.3不是解码能得到的值；提示写`invalid_raw_codes: [16383]`或精确值 |
| `invalid_values: [16383]` | 报错：16383看起来是原始码；提示它的解码值和`invalid_raw_codes`写法 |
| `valid_range: [-600, 600]` | 通过；1038.3000000000002超出范围，记OUT_OF_RANGE，同样不参与计算 |

invalid_raw_codes和invalid_values只排除列出的码；valid_range排除范围外的所有值。数据规范规定了一段无效范围、取值表却没有标出时，用valid_range按有效范围排除；只列个别原始码会漏掉这一段。

<a id="signal-dbc-invalid"></a>
## DBC取值表中的无效码

由DBC解码的CAN信号，程序默认按取值表文字判定无效码，不需要写配置：

- 文字含Invalid、Reserved、Not Available、SNA、Unused、无效、保留（不分大小写，去掉末尾标点后判断）的码按无效处理；
- 文字以`~`结尾表示一段：从这个码到下一个列出的码之前，最后一项一直到信号位长可表示的最大码；
- Fault、Error、Init、Default、Unknown等是故障或状态信号的正常取值，不算无效；
- 取值表没有列出的码、DBC为IEEE浮点的信号不判定。GBK编码的中文文字也能识别。

例如电流信号14位、倍率0.1、偏移−600，取值表为`0 "-600~"`、`12000 "600"`、`12001 "Reserved~"`、`16382 "Reserved"`、`16383 "Invalid"`。程序排除原始码12001～16381、16382和16383，对应解码值600.1000000000001～1038.3000000000002 A。`-600~`和`600`是数字文字，表示有效范围的两端，不算无效。

被排除的帧是无效更新：不沿用上一条值，不参与计算，相关结果显示`partial`（部分有效）。枚举、布尔信号同样处理，例如充电状态`7 "Invalid"`成为未知，而不是一个名为Invalid的状态。[高性能积分器](fast-energy.md)按同样规则排除这些帧，结果显示`partial`，排除的帧数写在运行清单的warnings中。

检查配置（validate）和运行（run）逐信号列出自动排除的码，例如：

```text
current: excluded automatically by the DBC value table: raw codes 12001~16381 (Reserved~, decoded value 600.1000000000001~1038.1000000000001 A), 16382 (Reserved, decoded value 1038.2 A), 16383 (Invalid, decoded value 1038.3000000000002 A); if not wanted, write dbc_invalid: ignore for this signal.
```

取值表没有标出无效码的信号合并成一行提示；读不到DBC取值表的信号也合并成一行，并给出原因（运行时同样需要这份DBC）。请对照数据规范确认：

| 情况 | 怎么做 |
|---|---|
| 列出的码与规范一致 | 不用写任何字段 |
| 规范另有个别无效码，取值表没有标出 | 写`invalid_raw_codes`，照抄规范里的原始码 |
| 规范规定了一段无效范围，取值表没有标出 | 写`valid_range`，按换算后的有效范围填写 |
| 取值表把正常值标成了Reserved等，或需要原值参与计算 | 在该信号写`dbc_invalid: ignore`，再按规范写需要排除的码 |

## 读取失败和无效更新

处理顺序为：读取器解析/DBC解码 → 检查缺失、非有限数、原值质量及invalid_values → 数值额外换算或bool/enum映射 → 目标类型与数值范围检查。映射编码和CSV文本之间的细节见[布尔和枚举](#signal-choices)。

| 输入情况 | 运行行为 | 应采取的动作 |
|---|---|---|
| 已声明为缺失文本的NA | 产生无效更新，旧值被替换；分析可继续，结果标记缺失 | 核对缺失时段及结果完整性 |
| 未声明为缺失的非法数字bad | CSV读取失败，公开运行抛AnalysisError，原始错误原因保留在异常中 | 修正单元格，或确认其含义后声明为missing_values |
| 转换后的数值超出valid_range | 产生OUT_OF_RANGE无效更新；不截成边界数，也不补0 | 核对原数据、单位和真实业务范围 |

配置声明错误由PlanValidationError指出字段位置；已进入信号归一化阶段的无效值通过结果status/reason/quality呈现。不能将任意读取错误都解释为UNKNOWN并继续。处理步骤见[排错](troubleshooting.md)，状态含义见[结果](results.md)。

## valid_for：最近值可以沿用多久

不填写`valid_for`时，程序使用当前信号周期的3倍：先取该信号的`period`，没有填写时再从DBC读取所属报文周期。没有DBC的已解码CSV或内存信号可填写`period`。需要沿用历史样本、但不能取得周期时，会要求补充`period`或`valid_for`，不按相邻记录的间隔猜测周期。

普通入口`chronaxis run`及`AnalysisRunner.run`在启动时补齐已使用信号的有效期；即使只做逐消息计算，也须提供可用的`period`、`valid_for`或DBC报文周期。[高性能积分器](fast-energy.md)的`fast run`只读取当条报文，不保持前值，无需为此填写信号周期或有效期。公式中的自定义时间参数（如`parameters.frame_duration`）不会自动填入信号`period`。

例如电压周期100ms，默认有效期300ms；电流周期10ms，默认有效期30ms。各信号独立确定，不把计算驱动信号的周期套给其他信号。`valid_for: 500ms`会覆盖这项默认值。到期判断始终使用报文实际时间：电压在1秒更新，300ms有效期意味着1.3秒起旧电压不可用，不会因为固定周期计数较慢而继续使用。

`period`声明信号本身的周期，不会自动修改计算的间隔选项或导出的重采样网格。需要固定周期积分、报警或网格时，仍使用各功能的相应配置。只有一种情况会用到它：[位段信号](#signal-bits)没有DBC周期，计算间隔或信号导出选`dbc`方式时，按它声明的`period`推进。

`valid_for: 3s`表示一次有效更新在仍有观测依据时，最多沿用3秒。新更新到来会替换旧值；没有新更新时，到期时刻开始未知。它不决定采样频率，也不是等待事件的timeout或条件确认时长minimum_duration。

快速开始的功率只在0、1、3、4秒更新，值依次为2、4、8、10W；更新间隔为1、2、1秒。6秒另有无关的0x7FE报文，表示来源观测到6秒，不是第五个功率样本。最后[4,6)在有效期内沿用10W：

| 最近更新 | 采用3s有效期 | 改为1s有效期 |
|---|---|---|
| 0秒：2W | [0,1)沿用2W，1秒被4W替换 | 同左 |
| 1秒：4W | [1,3)沿用4W | [1,2)为4W；[2,3)无有效功率 |
| 3秒：8W | [3,4)沿用8W，4秒被10W替换 | 同左 |
| 4秒：10W | [4,6)沿用10W | [4,5)为10W；[5,6)无有效功率 |

有效期端点不包含在旧值的有效区间中。若到期时正好有新有效更新，从该时刻采用新值。若2秒收到NA，则3s有效期也不能继续沿用1秒的4W：2秒起变为未知。日志只观测到6秒时，valid_for不会替你制造6秒之后的数据。

相关入口：[输入来源](inputs.md)、[表达式](expressions.md)、[业务预设](presets.md)。

## 需要读状态的原始编号时

只比较状态名称时，继续写 `mode == 'ready'`，不用声明原码类型。如果 DBC 把编码 7 和 9 都写成 ready，但你要只统计 9，版本4用 `enum_code(mode) == 9`。只有声明为`enum`的信号才需要这样写：CAN信号省略`dtype`、也没有手写`choices`时是数值，直接写 `mode == 9` 即可。CAN 无缩放整数信号可从 DBC 判断有无符号；其他来源若无法确定原始整数类型，在枚举信号上按实际输入填 `code_dtype: uint64` 或 `int64`。只拿到文字、没有原始编号时，程序不能从同名标签反推出 7 或 9。

首次样本尚未到达时，整数、布尔、枚举信号都保持未知。`choices`只规定收到编码后如何解释，不会凭空产生状态；未知映射码或显式无效值不能沿用上一条有效状态。DBC取值表中表示无效的码（Invalid、Reserved等）默认按无效处理，成为未知而不是一个状态，见[DBC取值表中的无效码](#signal-dbc-invalid)；写`dbc_invalid: ignore`时它们仍按取值表映射成状态。数据规范另有、取值表没有标出的无效码，照抄原始码写进`invalid_raw_codes`，或在`invalid_values`写实际解码后、额外换算前的值；尚未缩放的原始编码不能写进`invalid_values`。
