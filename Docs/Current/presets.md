# 业务预设

预设就是一组已经写好的规则和计算项。你告诉它“哪条信号表示请求、哪条表示响应”，它替你生成两条上升沿规则和一组配对。**角色**表示信号在这组规则中的用途；`role_bindings`把角色名对应到你在`signals`中定义的别名。

预设在加载计划时展开为derived、rules、windows、sequences或calculations；运行后通过这些生成节点读取结果。先准备满足角色要求的信号，再选择预设。

本页未另行说明的秒数例子采用默认actual。配置intervals为fixed或dbc时，持续确认、等待到期、变化窗口和配对delay_ns使用所选周期依据；原时间坐标和信号到期仍按实际记录时间。先看[三种时间依据对照](intervals.md#timing-basis)。

一个预设填写为`presets`数组中的一个对象，例如本页的请求响应配置。对象里的字段完整路径例如`presets[].name`；下表使用相对字段名。`parameters`和`role_bindings`中的字段因预设种类而不同，后面分别列出。

|字段|数据类型|必填|省略时的值|可填写的值及用途|
|---|---|---|---|---|
|name|字符串|是|无|命名本次预设实例，例如`cmd`，由配置作者自行取名。生成的规则会用这个名字作前缀，例如`cmd_request`；不能与其他预设重复，也不能让生成的名字与已有规则、窗口、计算项重名。名字的格式见[配置约定](configuration.md)。|
|preset_type|字符串|是|无|选择要组合执行的业务功能。`charge_session`找充电时段；`fault_context`截取故障发生前后的数据；`command_response`检查请求是否得到响应；`threshold_excursion`统计超过阈值的时段。|
|parameters|对象|是|无|填写所选预设的业务参数，见下面四张表；数值来自试验目标或设备协议。不同种类的参数不能混用。预设没有版本字段，所有能力都通过这里的可选参数选择。|
|role_bindings|对象|否，阈值预设除外|空对象|把每个角色（业务用途）对应到已声明的信号名，值取自signals[].name。例如YAML写法`request: start_button`表示用`start_button`信号判断请求。各角色要求见后文。|

建议明确写角色映射。没有写某个角色时，除阈值预设外，程序会按信号的`semantic_id`等声明寻找对应信号；必须恰好找到一条。找不到或找到多条都会报错，信号名相似不作为选择依据。

本页“角色要求”规定某个用途能接受什么输入。例如充电的`current`角色需要符合单位、正负方向和测量位置要求的电流。这些条件也称为语义契约。自动查找表示按这些声明选信号，不是根据CSV表头猜测含义。显式绑定只决定选谁，仍需满足角色要求。

## 完整最小例与扩展例

以下文件均引用随附的0～4秒合成CAN输入，包含所需来源、信号和预设，可以独立运行。先读最小例，再比较扩展例；无须复制后文的教学基础文件。命令为`chronaxis run 文件名.yaml --output 结果目录`。

| 功能 | 最小文件与输入 | 扩展文件及新增内容 | 核对结果 |
|---|---|---|---|
| 充电时段 | [preset-charge-minimal.yaml](examples/preset-charge-minimal.yaml)：模式在1～3秒为1，电流10A；没有绑定电压，默认只算电量 | [preset-charge-energy.yaml](examples/preset-charge-energy.yaml)：增加400V电压，默认再算能量（kWh），并给出全部充电段的总量 | 活动[1,3)；最小例得到20/3600Ah；扩展另得8000/3600000kWh，总量与这一段相同 |
| 故障上下文 | [preset-fault-minimal.yaml](examples/preset-fault-minimal.yaml)：报警在1秒上升，取后1秒 | [preset-fault-context.yaml](examples/preset-fault-context.yaml)：改取前1秒、后2秒，并允许初始报警 | 最小片段[1,2)，扩展[0,3)；初始为false，本例开启emit_initial不增加事件 |
| 请求响应 | [preset-command-minimal.yaml](examples/preset-command-minimal.yaml)：1秒请求、2秒响应，明确绑定角色 | [preset-command-automatic.yaml](examples/preset-command-automatic.yaml)：增加业务声明，省略role_bindings，自动选相同信号 | 两者都配成一对，延迟1秒 |
| 阈值报警 | [preset-threshold-minimal.yaml](examples/preset-threshold-minimal.yaml)：温度70、85、77、75、70，每秒更新 | [preset-threshold-delay.yaml](examples/preset-threshold-delay.yaml)：增加500ms进入和解除确认 | 最小活动[1,3)；扩展在1.5秒确认进入、3.5秒确认解除，活动[1.5,3.5)，两者均2秒 |

## 先准备来源和信号

保存[完整基础配置](examples/electrical-base.yaml)；它引用合成ASC报文和DBC，分析范围取全部实际观测。下面摘录该文件中的信号定义，只用于说明后续引用，不需要再粘贴；文件只有一个CAN来源，所以各信号不必写source。frame_id和signal来自随附DBC，类型与单位自动读取；这里显式写20s有效期，是为了让稀疏的教学记录之间仍然有效，不代表实际设备的推荐设置。

下文各节的小表是概念对照，共用的基础数据不保证产生每张小表的全部事件；有固定预期的完整任务使用各节专用配置。

```yaml
signals:                                 # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: temperature                    # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x11d'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Temperature                # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: voltage                        # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x11f'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Voltage                    # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    measurement_location: pack_terminal  # 声明实际测点；pack_terminal表示电池包端，须依据接线和设备定义
  - name: current                        # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x114'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Current                    # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    measurement_location: pack_terminal  # 声明实际测点；pack_terminal表示电池包端，须依据接线和设备定义
    sign_convention: positive_is_charge  # 声明正负值的业务含义；positive_is_charge表示正电流为充电，不执行取反
  - name: mode                           # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x118'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Mode                       # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: request                        # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x11a'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Request                    # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                             # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
  - name: response                       # 给分析信号取名称；后续表达式和计算通过此名称引用它
    field:                               # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      frame_id: '0x11b'                  # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      signal: Response                   # 填写DBC中的信号名称，大小写须一致
    valid_for: 20s                       # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                             # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
```

## 先判断充电预设是否符合目标

`charge_session`把三类条件用“且”组合成一条持续条件：状态等于指定值之一、充电电流与门槛比较、附加条件。三类都可选，至少写一类；条件连续满足`minimum_duration`后确认为一段充电，每段单独积分能量（默认kWh）和电量（Ah），也可以另给全部充电段的总量。下表列出常见要求的写法；名字包含“充电”不足以决定入口，先确认这些规定符合你的目标。

| 你的要求 | 写法 |
|---|---|
| 状态等于指定码、电流`>5A`、连续`>=3s` | `mode_value: 1`、`current_min: 5`、`minimum_duration: 3s`；还需有依据地声明电流方向和测点。|
| 电流`>=10A`，恰好10A也要参与 | 再写`current_comparison: ">="`。省略时为`>`，会排除恰好10A的部分。|
| 连续时间严格`>60s`，恰好60秒排除 | `minimum_duration: 60s`和`duration_comparison: ">"`。不要把60s改成60.1s来近似。|
| 多个状态都算充电，或按状态文字判断 | `mode_value: [2, 3]`；也可以写DBC取值表中的文字，例如`mode_value: 充电中`，文字须与取值表完全相同，见[状态码与状态文字](signals.md#signal-state-text)。|
| 还要满足其他条件，例如交流连接 | `extra_condition: connection == 1`，写法同规则的condition。|
| 充电时电流为负（放电为正） | 电流信号写`sign_convention: negative_is_charge`，预设内部取反，结果仍是正的充电量。|
| 能量要Wh或J | `energy_unit: Wh`或`energy_unit: J`；省略时为kWh。|
| 仅按明确公式`电压×电流`积分，没有充电方向或测点要求 | 用普通积分，不必为套用预设额外填`sign_convention`或`measurement_location`。|

例如随附[能量例](examples/preset-charge-energy.yaml)在1～3秒模式为1，电流10A、电压400V。门槛5A选出[1,3)，能量为400×10×2＝8000J＝0.002222…kWh。把门槛改为10A时，默认的`>`没有合格区间；写`current_comparison: ">="`后仍得到这一段。

每段的统计起点默认`onset`，即从条件首次成立时开始，包含达到持续门槛之前的部分；写`selection_origin: confirmed`则从确认时刻开始。覆盖率门槛按需求填写，不因为这是充电任务就自动补上95%。

## 各预设参数

<a id="preset-charge-parameters"></a>
### 充电时段：charge_session.parameters

[对应完整示例](#preset-charge-example)。

这里的charge_session是preset_type取值，不是父键。本表字段位于`presets[].parameters`。参数都可以省略，但至少要有一种判定条件（状态、电流门槛或附加条件）。

|字段|数据类型|必填|省略时的值|可填写的值及用途|
|---|---|---|---|---|
|mode_value|整数、文字或列表|否|不按状态判断|表示充电的状态，可写一个或列表（满足其一即可），例如`1`、`[2, 3]`。可写整数状态码，也可写DBC取值表中的文字，例如`充电中`；`2`是状态码，带引号的`"2"`是文字，取值表中码与文字不一致时结果不同，见[引号的作用](signals.md#signal-state-text)。文字须与取值表**完全相同**，大小写、空格、全角/半角与标点都算，不同时检查配置会报错并指出取值表的写法。写了就要在role_bindings绑定mode；绑定了mode就要写它。|
|current_min|数值|否|不按电流判断|充电电流门槛，单位A，按“充电为正”的电流比较（充电为负的信号由预设先取反）。|
|current_comparison|字符串|否|`">"`|电流与门槛的比较：`">"`严格大于，`">="`包含门槛本身。需要同时写current_min。|
|extra_condition|表达式字符串|否|无|与其他条件同时满足的附加条件，例如`connection == 1`表示交流连接。写法同rules.condition，只能引用已定义的信号或派生名称。|
|minimum_duration|时长字符串|否|`"0s"`|条件连续满足多久才确认一段充电，例如`"3s"`。|
|duration_comparison|字符串|否|`">="`|持续时长与minimum_duration的比较：`">="`达到即确认，`">"`必须超过。|
|selection_origin|字符串|否|`"onset"`|每段的统计起点：`"onset"`从条件首次成立时刻算起，`"confirmed"`从持续时长得到确认的时刻算起。|
|energy_unit|字符串|否|`"kWh"`|能量输出单位：`"kWh"`、`"Wh"`或`"J"`。电量固定输出Ah。|
|compute_energy|布尔值|否|绑定了voltage角色即为`true`|是否计算充电能量（电压×充电电流对时间积分）。|
|compute_charge|布尔值|否|`true`|是否计算充电电量（充电电流对时间积分，单位Ah）。两项都为false时只找出充电时段。|
|session_total|布尔值|否|`false`|是否另给全部充电段的能量与电量之和，结果在聚合结果表中；总量包含部分有效的段。没有声明`dataset.domain`时，以输入实际观测的首末时刻作为统计范围：范围内的段都完整、判定条件始终已知时总量状态为`complete`（完整）；有段部分有效或条件曾经未知时说明列为`not all items found`（总体不完整）。数值是全部已发现段之和。|
|minimum_coverage|数值|否|`0`|结果所需的最低数据覆盖比例，0到1（含两端），按允许缺失程度填写。例如`0.9`要求至少90%的覆盖率；任何一项覆盖率未达到它，coverage_status就标为indeterminate。这个门槛不删除已算出的数值；是否保留部分数值由partial_policy决定。覆盖判定见[统计与积分](calculations.md)。|
|partial_policy|字符串|否|继承`execution.partial_policy`|控制数据不全时是否保留部分计算值。`"report"`：数据缺失时可返回能够算出的部分，并标明不完整；`"strict"`：所需计算时段内有缺失时，计算值为空。仅影响生成的能量、电量计算项，详见[数值例子](execution.md)。|

以预设name为`"charge"`为例，生成：规则charge_activity；电流为负的约定下另生成charge_charge_current（取反后的充电电流）；计算能量时生成charge_power和charge_energy；计算电量时生成charge_charge；session_total为true时另生成charge_energy_total、charge_charge_total两项汇总。把预设name换成其他名字，生成名称的前缀也随之改变。

<a id="preset-fault-parameters"></a>
### 故障前后数据：fault_context.parameters

[对应完整示例](#preset-fault-example)。

这里的fault_context是preset_type取值，不是父键。本表字段位于`presets[].parameters`，例如parameters对象内填写下列参数。

|字段|数据类型|必填|省略时的值|可填写的值及用途|
|---|---|---|---|---|
|pre|时长字符串|否|0s|每次故障发生前保留多久的数据，须大于等于0，按定位问题所需的历史长度填写。例如故障在10秒，填`"2s"`就从8秒开始取数据。|
|post|时长字符串|否|0s|每次故障发生后保留多久的数据，须大于等于0，按观察恢复过程所需长度填写。pre和post至少一项大于0；post填`"3s"`时，上例取到13秒之前。|
|emit_initial|布尔值|否|`false`|控制初次观测就为真是否算一次新事件。`false`：第一条有效记录已经是报警状态时，不认定刚发生了一次故障；`true`：把这个初始报警也记作故障点，并为它生成前后片段。|
|alarm_condition|表达式字符串|写了就不要绑定alarm角色|无（使用alarm角色）|报警条件，写法与[规则的condition](rules.md)相同，只能引用已定义的信号或派生名称。条件由不成立变为成立的时刻算一次故障。|

生成`<name>_alarm`上升沿规则和`<name>_context`窗口。相邻故障的窗口各自保留，不自动合并。

<a id="preset-fault-condition"></a>
**用条件判断故障。** alarm角色只接受布尔信号，DBC里的故障位要另写`dtype: bool`和`choices`；按故障等级、故障码判断时，在parameters里写`alarm_condition`代替alarm角色（二者只能写一个）。例如`fault_level >= 2`：等级从1升到2、或从0直接到3都算一次；在2、3之间变化不重复计；回到1以下后再升到2以上再算一次。

<a id="preset-command-parameters"></a>
### 请求与响应：command_response.parameters

[对应完整示例](#preset-command-example)。

这里的command_response是preset_type取值，不是父键。本表字段位于`presets[].parameters`，例如parameters对象内填写下列参数。

|字段|数据类型|必填|省略时的值|可填写的值及用途|
|---|---|---|---|---|
|min_delay|时长字符串|否|0s|响应最早可以比请求晚多久，须大于等于0，根据请求响应规范填写；填`"0s"`时可在同一时刻响应。|
|max_delay|时长字符串|是|无|响应最迟可以比请求晚多久，不能小于min_delay，根据超时要求填写；恰好在这个截止时刻响应仍算成功。|
|emit_initial|布尔值|否|`false`|控制初次观测就为真是否算一次新事件。`false`：请求、响应信号最初就为真时，都不因此产生事件；`true`：两条信号各自最初为真时也产生事件。|
|max_pending|整数|否|`65536`|最多同时保存多少个尚未得到响应的请求，大于0，依据最大并发请求数及资源预算填写。超过此数报错，不会丢弃最早的请求。|
|request_condition|表达式字符串|写了就不要绑定request角色|无（使用request角色）|请求条件，写法与规则的condition相同。条件由不成立变为成立的时刻算一次请求，例如`gear_request == 3`。|
|response_condition|表达式字符串|写了就不要绑定response角色|无（使用response角色）|响应条件，例如`gear_actual == 3`。可以一个写条件、另一个仍绑定布尔信号。|

生成`<name>_request`、`<name>_response`上升沿和`<name>_pair`配对。排队、缺失数据和超时处理见[请求与响应](sequences.md)。

<a id="preset-command-condition"></a>
**用条件判断请求和响应。** request、response角色只接受布尔信号；请求挡位与实际挡位这类数值，用request_condition、response_condition写条件代替角色。例：请求挡位在1秒变为3、实际挡位在3秒变为3，`max_delay: 5s`时配对成功，延时2秒。

<a id="preset-threshold-parameters"></a>
### 超阈值时段：threshold_excursion.parameters

[对应完整示例](#preset-threshold-example)。

这里的threshold_excursion是preset_type取值，不是父键。本表字段位于`presets[].parameters`，例如parameters对象内填写下列参数。

|字段|数据类型|必填|省略时的值|可填写的值及用途|
|---|---|---|---|---|
|unit|字符串|否|所绑定signal角色的单位|阈值的单位，必须与signal角色的信号单位相同。例如信号单位为`degC`时通常省略；需要显式说明时可填`"degC"`。|
|enter_threshold|数值|是|无|设置开始报警的阈值；按报警规范填写，使用parameters.unit的单位。高于报警时信号大于等于这个值开始判断是否进入报警，必须大于exit_threshold，例如80；写`direction: below`时信号小于等于这个值开始判断，必须小于exit_threshold。|
|exit_threshold|数值|是|无|设置解除报警的阈值；按恢复规范填写，使用parameters.unit的单位。高于报警时，已经报警后信号小于等于这个值开始判断是否解除，例如75，位于75和80之间时沿用此前状态；低于报警时信号大于等于这个值开始判断解除。|
|enter_delay|时长字符串|否|`"0s"`|进入条件连续保持多久才确认报警，大于等于0，按抗抖动要求填写；0表示条件成立就确认。|
|exit_delay|时长字符串|否|`"0s"`|解除条件连续保持多久才确认解除，大于等于0，按恢复稳定时间要求填写；0表示条件成立就解除。|
|direction|字符串|否|`above`|`above`：高于报警。`below`：低于报警，信号小于等于enter_threshold进入、大于等于exit_threshold退出，enter_threshold必须小于exit_threshold。|

所有数值阈值都须是有限数值，不能填NaN或Infinity。时长可使用`ns/us/ms/s`，例如`"200ms"`；完整写法见[配置约定](configuration.md)。

<a id="preset-threshold-below"></a>
**低于报警。** 欠压、低SOC、低温这类“低于报警”写`direction: below`。例：电压每秒依次为400、300、290、310、330、360、280、400V，`direction: below`、进入300、退出350时，得到[1,5)秒与[6,7)秒两段：1秒降到300进入，5秒升到360退出；6秒降到280再进入，7秒升到400退出。

<a id="preset-role-requirements"></a>
## 各角色的要求

下表每个角色的值都是**字符串形式的信号名**，例如YAML写法`current: pack_current`。这些不是额外输入列，而是在选择已经声明的信号。

|预设|角色字段|何时需要|信号必须满足的要求|省略映射时用于查找的semantic_id|
|---|---|---|---|---|
|charge_session|mode|写了mode_value时需要|dtype为`int64`、`uint64`或`enum`；不检查单位|`battery.mode`|
|charge_session|current|始终需要|dtype为`float64`，unit为`"A"`，sign_convention为`"positive_is_charge"`或`"negative_is_charge"`，measurement_location为`"pack_terminal"`|`battery.current`|
|charge_session|voltage|计算能量时需要（省略compute_energy时，绑定了voltage即计算）；如果主动写了映射，也会检查它|dtype为`float64`，unit为`"V"`，measurement_location为`"pack_terminal"`|`battery.voltage`|
|fault_context|alarm|写了alarm_condition时不需要，否则需要|dtype为`bool`，unit为`"1"`|`fault.alarm`|
|command_response|request|写了request_condition时不需要，否则需要|dtype为`bool`，unit为`"1"`|`command.request`|
|command_response|response|写了response_condition时不需要，否则需要|dtype为`bool`，unit为`"1"`|`command.response`|
|threshold_excursion|signal|必须明确写映射，不能省略|dtype为`int64`、`uint64`或`float64`，unit等于parameters.unit|不自动查找|

自动查找还要求信号的`semantic_contract_version`为字符串`"1"`。明确写映射时无需这两个semantic字段，但仍检查类型、单位等要求。所有角色信号必须能够确定正有效期，并使用`backward_hold`。有效期优先取显式`valid_for`，省略时取当前信号`period`或所属DBC报文周期的3倍；各角色独立计算，不借用驱动信号的周期。需要保持旧值却没有可用周期时必须补充声明。其作用是：新样本到来前沿用最近的有效值，但超过valid_for就视为缺失。质量检查会排除缺失、非有限、越界等异常样本，不能通过预设跳过这些检查。

`positive_is_charge`表示正电流是充电方向，`negative_is_charge`表示负电流是充电方向（充电预设先取反，再与门槛比较和积分）；`pack_terminal`表示在电池包端测量。填写这些字段不能替代实际接线、单位和标定核对；sign_convention只说明方向，不会改变信号本身的数值，见[换算边界](signals.md#signal-conversion)。

## 业务声明：何时填写，如何取得

先选择使用方式，再决定是否需要`semantic_id`和`semantic_contract_version`。这些字段不能代替类型、单位、测点或正负方向的实际核对。

| 使用方式 | semantic_id | semantic_contract_version | 其他要求 |
|---|---|---|---|
| 普通规则与计算 | 可省略 | 可省略 | 表达式只引用name |
| 预设明确填写role_bindings | 可省略 | 可省略 | 仍满足上表对应角色的类型、单位、方向、位置和有效期要求 |
| 预设省略某个角色，由程序查找 | 填上表该角色规定的字符串，如command.request | 填字符串`"1"`，来自本版角色约定 | 在signals中必须恰有一条候选同时满足所有条件；0条或多条合格候选均报PlanValidationError |
| threshold_excursion | 不用它寻找角色 | 不用它寻找角色 | signal角色必须显式指定 |

例如扩展请求响应配置在request信号上增加`semantic_id: command.request`和`semantic_contract_version: "1"`，response信号对应填`command.response`和`"1"`。它们表示按本页请求/响应角色规则使用这两条信号，`"1"`是角色约定的编号；不是给整个分析文件升级版本。整个文件仍写`config_version: 4`；预设本身没有版本字段。

原始绑定`signals`中的可选业务文本可以省略或填null；若提供semantic_contract_version必须同时提供semantic_id。`derived`中的可选业务文本应省略或填非空文本，不能填null。派生结果的这些声明用于描述和追溯，不会使其成为本版预设的角色候选；显式绑定也只在signals中选择。具体派生字段见[表达式](expressions.md)。

## 各预设完整示例

<a id="preset-command-example"></a>
### 请求响应

[对应参数](#preset-command-parameters)。

应用位置：以[electrical-base.yaml](examples/electrical-base.yaml)为基础，在文件根级加入或替换`presets`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
presets:                           # 选择预先组合好的规则与计算，并提供角色信号和业务参数
  - name: cmd                      # 给本次预设实例取唯一名称；展开的规则/计算名称使用此前缀
    role_bindings:                 # 明确指定哪条已有信号担任每个角色；角色名由预设定义
      request: request             # 为request角色选择上方已定义的分析信号名；仍须符合该角色要求
      response: response           # 为response角色选择上方已定义的分析信号名；仍须符合该角色要求
    parameters:                    # 提供本预设的业务参数；各预设支持的字段不同，不能互相套用
      max_delay: 2s                # 设置请求到响应的最大允许延迟；必须不小于最小延迟
    preset_type: command_response  # 选择业务任务；charge_session充电、fault_context报警上下文、command_response配对、threshold_excursion阈值
```

会生成`cmd_request`、`cmd_response`两条上升沿和`cmd_pair`配对。设置`emit_initial=true`同时允许两端初始为真时产生点；不要重复写同ID普通规则。配对结果和缺失处理见[请求响应](sequences.md)。

<a id="preset-threshold-example"></a>
### 阈值报警和总持续时间

[对应参数](#preset-threshold-parameters)。

应用位置：以[electrical-base.yaml](examples/electrical-base.yaml)为基础，在文件根级加入或替换`presets`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
presets:                              # 选择预先组合好的规则与计算，并提供角色信号和业务参数
  - name: hot                         # 给本次预设实例取唯一名称；展开的规则/计算名称使用此前缀
    role_bindings:                    # 明确指定哪条已有信号担任每个角色；角色名由预设定义
      signal: temperature             # 为signal角色选择上方已定义的分析信号名；仍须符合该角色要求
    parameters:                       # 提供本预设的业务参数；各预设支持的字段不同，不能互相套用
      enter_threshold: 80             # 设置进入报警的高阈值；必须大于恢复阈值
      exit_threshold: 75              # 设置恢复的低阈值；按业务允许恢复范围填写
    preset_type: threshold_excursion  # 选择业务任务；charge_session充电、fault_context报警上下文、command_response配对、threshold_excursion阈值
```

本例是默认的高于报警：“值≥80进入，值≤75退出”，进入阈值必须严格大于退出阈值。过低报警写`direction: below`，见[低于报警](#preset-threshold-below)。本例输入与分析单位都为degC。也可先在信号定义中按已知单位关系换算（例如degC转K），预设阈值再使用换算后的信号单位；阈值不能仍填摄氏温度数值。

生成`hot_activity`和`hot_duration`。逐段时长通过`iter_calculations()`读取；总时长在`result.metadata.threshold_durations`，发布后在`run_manifest_<timestamp>.json`的`run.threshold_durations`。当前公开摘要用value和unit表示时长，unit固定为s；不会同时提供纳秒字段。

|观测情况|总时长结果|为什么|
|---|---|---|
|85持续3秒，77持续6秒，75后解除|9秒，complete|完整知道哪段在报警|
|两次报警2秒和4秒，中间正常且数据完整|6秒，complete|分别相加，中间不计|
|全程已知不报警|0秒，complete|确实观测到没有报警|
|最初3秒只有77，随后85持续到9秒|value=6，unit=s，status=partial；只代表已知报警部分|最初3秒不知之前是否已进入报警|
|只有77，始终无法确定此前状态|None，indeterminate|不能把未知当作零|
|没有有效观测时段，例如只有一个孤立时间点|None，no_observation|没有可统计的时间长度|

例如实际观测了9秒：前3秒无法判断是否报警，后6秒确定在报警。当前公开摘要包含以下五个字段：

|字段|本例的值|含义|
|---|---|---|
|preset_id|hot|产生摘要的预设实例名称。|
|rule_id|hot_activity|该预设生成的活动规则名称。|
|value|6.0|可确定的累计报警秒数；不是全9秒内的完整总时长。|
|unit|s|value的单位，固定为秒。|
|status|partial|部分时段无法判断，读取value时必须同时保留此状态。|

普通计算项的partial_policy与这个预设摘要是两个不同接口；预设摘要只提供上表所列字段。完整可运行例见[preset-threshold-partial.yaml](examples/preset-threshold-partial.yaml)：第0～1秒温度77无法判断先前报警状态，第1～3秒已知报警，故value=2.0、status=partial。

等待确认也可能造成初始状态未知。例如[preset-threshold-delay.yaml](examples/preset-threshold-delay.yaml)的exit_delay为500ms：第0秒首次看到70°C，需到0.5秒才确认未报警；第1.5～3.5秒的活动完整，逐活动时长为2s/complete，但整个会话的累计摘要为2s/partial，因为最初0.5秒尚未确认状态。两处status描述的统计范围不同，不能相互替代。

摘要描述的是实际观测到的时间。若请求到12秒但日志只到9秒，还须查看运行清单中的观测范围；这个摘要不能证明第9～12秒没有报警。

<a id="preset-charge-example"></a>
### 充电活动与能量示例

[对应参数](#preset-charge-parameters)。

下列片段要求模式1、电流大于5A、持续3秒；绑定了电压，默认计算每段的能量（kWh）和电量（Ah）：

应用位置：以[electrical-base.yaml](examples/electrical-base.yaml)为基础，在文件根级加入或替换`presets`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
presets:                         # 选择预先组合好的规则与计算，并提供角色信号和业务参数
  - name: charge                 # 给本次预设实例取唯一名称；展开的规则/计算名称使用此前缀
    role_bindings:               # 明确指定哪条已有信号担任每个角色；角色名由预设定义
      mode: mode                 # 为mode角色选择上方已定义的分析信号名；仍须符合该角色要求
      current: current           # 为current角色选择上方已定义的分析信号名；仍须符合该角色要求
      voltage: voltage           # 为voltage角色选择上方已定义的分析信号名；仍须符合该角色要求
    parameters:                  # 提供本预设的业务参数；各预设支持的字段不同，不能互相套用
      mode_value: 1              # 指定表示充电的状态；写整数状态码或取值表文字（须完全相同），多个时写列表
      current_min: 5             # 设置充电判断的电流下限；按业务目标填写，单位A
      minimum_duration: 3s       # 设置充电条件连续成立多久才确认；按业务要求填写
    preset_type: charge_session  # 选择业务任务；charge_session充电、fault_context报警上下文、command_response配对、threshold_excursion阈值
```

完整可运行例[preset-charge-energy.yaml](examples/preset-charge-energy.yaml)还写了`session_total: true`：事件结果表中一段充电[1,3)，demo_preset_energy为0.0022222222222222222 kWh（400V×10A×2s＝8000J），demo_preset_charge为0.005555555555555556 Ah（10A×2s），两项状态完整。聚合结果表的demo_preset_energy_total、demo_preset_charge_total与这一段相同；本例没有声明`dataset.domain`，按实际观测范围判定，总量状态为“完整”。

**状态写文字时须与取值表完全相同。** DBC取值表把状态码对应到文字，例如某个充电状态信号的取值表中2对应“充电中”。`mode_value: 2`与`mode_value: 充电中`结果相同；写成“充电中 ”（多一个空格）、“Charging”与“charging”这类大小写不同、或全角与半角不同时，检查配置会报错，列出可选文字，并指出取值表中的准确写法。程序不做模糊匹配。

<a id="preset-fault-example"></a>
### 故障前后窗口示例

[对应参数](#preset-fault-parameters)。

`fault_context`用于查看故障刚出现前后的数据。例如故障在第10秒出现，pre填2s、post填3s，就取第8秒到第13秒的数据。日志没有覆盖完整范围时，结果会说明实际取到了哪部分。

它不会计算故障持续了多久。如果需要记录整段报警，应使用condition_duration或hysteresis规则。

完整类型、构建函数与生成字段见[presets](reference/chronaxis.presets.md)和[preset_models](reference/chronaxis.planning.preset_models.md)。全部可运行输入见[示例](examples.md)。
