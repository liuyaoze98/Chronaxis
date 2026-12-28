# 表达式与派生信号


表达式是配置中的计算式或条件。`voltage * current`计算功率；`current > 5`判断电流是否大于5A。先在signals里绑定这些信号，表达式才能引用它们；原始CAN信号的类型和单位通常从DBC自动取得。

表达式放在`derived.<名称>.expr`、`rules[].condition`等明确接受表达式的字段中。派生信号输出随时间变化的值，条件输出真、假或未知。它使用受限表达式语法，不执行任意Python代码。下文列出支持的运算符和函数。

枚举信号用文本名称表示离散状态，例如`choices`把设备代码7转换为`"running"`，表达式就写`mode == "running"`。状态名称称为枚举标签，比较标签时使用字符串。有取值表的状态信号写码或写文字都可以：`mode == 7`与`mode == "running"`结果相同，不必为此改类型；文字须与取值表完全相同，见[状态码与状态文字](signals.md#signal-state-text)。两个码共用同一文字时，用`enum_code(mode) == 7`区分，编码要求见[整数状态与枚举编码](#enum-code)。

## 完整最小例与扩展例

[expression-minimal.yaml](examples/expression-minimal.yaml)引用0～4秒合成CAN记录，先定义电压400V和电流10A，再派生功率，求得最大功率4000W。无需自行准备前置配置。

[expression-extended.yaml](examples/expression-extended.yaml)使用相同数据，增加“电流>5A且电压>300V持续2秒”的活动，再对活动积分。活动在2秒确认；配置写了`selection_origin: onset`，所以从0秒起算，得到4000W×4s=16000J。两个文件都可用`chronaxis run 文件名.yaml --output 结果目录`运行。

## 先准备来源和信号

保存[完整基础配置](examples/electrical-base.yaml)；它引用合成ASC报文和DBC，分析范围取全部实际观测。下面摘录该文件中的信号定义，只用于说明后续引用，不需要再粘贴；文件只有一个CAN来源，所以各信号不必写source。frame_id和signal来自随附DBC，类型与单位自动读取；这里显式写20s有效期，是为了让稀疏的教学记录之间仍然有效，不代表实际设备的推荐设置。

下文各节的小表是概念对照，共用的基础数据不保证产生每张小表的全部事件；有固定预期的完整任务使用各节专用配置。

```yaml
signals:                   # 定义公式使用的信号
  - name: temperature      # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x11d'    # 信号所属报文 ID
      signal: Temperature  # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: voltage          # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x11f'    # 信号所属报文 ID
      signal: Voltage      # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: current          # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x114'    # 信号所属报文 ID
      signal: Current      # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: mode             # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x118'    # 信号所属报文 ID
      signal: Mode         # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: request          # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x11a'    # 信号所属报文 ID
      signal: Request      # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:               # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
  - name: response         # 公式中的信号名称
    field:                 # 输入中的原始字段
      frame_id: '0x11b'    # 信号所属报文 ID
      signal: Response     # DBC 中的信号名
    valid_for: 20s         # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:               # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
```

## 配置片段：功率、工作事件与能量

已有两个float64信号：`voltage`单位V，`current`单位A。可在完整计划中加入：

应用位置：以[electrical-base.yaml](examples/electrical-base.yaml)为基础，在文件根级加入或替换`derived, rules, calculations`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
derived:                                      # 用已定义信号的表达式生成新信号；先定义再在后续功能中引用
  power:                                      # 定义名为power的派生信号，后面的计算通过此名称引用
    expr: voltage * current                   # 规定派生值如何由已有信号计算；名称必须先在signals或前面的derived中定义
rules:                                        # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: working                             # 窗口或计算引用的规则名称
    condition: current > 5 and voltage > 300  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    duration_comparison: ">="                 # 达到门槛即满足；要求严格超过时填>
    selection_origin: onset                   # 统计起点：onset从条件首次成立算起，confirmed从持续确认算起；被计算引用时必填
    minimum_duration: 2s                      # 设置条件连续成立多久才确认活动；时长阈值由业务要求决定
    rule_type: condition_duration             # 选择活动或变化识别算法；本例条件连续成立达到minimum_duration后确认活动
calculations:                                 # 本例的统计结果
  - name: energy                              # 结果表中的计算名称
    expr: power                               # 使用已定义的信号或公式
    operation: integral                       # 按有效持续时间积分
    scope:                                    # 选择计算范围；session整段会话，{rule: 名称}逐事件，{window: 名称}逐片段
      rule: working                           # 按指定规则的每次事件分别计算；填写前面rules中的name
```

含义是：先计算功率；电流超过5A且电压超过300V连续保持2秒时确认活动；对每次活动算能量。上面只展示要加入的三个字段；来源和信号沿用electrical-base.yaml，分析范围取全部实际观测。

只计算一次的公式可以直接填入calculations[].expr，例如`expr: voltage * current`；需要多个规则或计算共用时，再命名为derived信号。

## 派生信号字段

派生信号采用名称到对象的映射，字段完整路径为`derived.<信号名>.expr`和`derived.<信号名>.unit`，例如`derived.power.expr`。power是自己取的名称；不要另加name键或把derived写成列表。

`derived`是“名称到定义”的映射，不是列表。名称与signals共享命名空间，不能重名；可以引用其他派生信号，但不能形成循环依赖。省略derived或填写`{}`表示不增加派生信号；null不合法。

| 完整路径 | 类型、默认与含义 |
|---|---|
| `derived.<名称>.expr` | 定义派生值的计算公式。必填字符串；从已定义的signals或derived中取名称，按业务公式组合，如voltage * current。不能引用未定义名称或形成循环。 |
| `derived.<名称>.unit` | 声明计算结果的物理单位。可省略，程序从公式和输入单位推导，如V×A得到W；显式填写时须为非空字符串，并与可推导结果一致。版本 4 会把数值换算到兼容的目标单位，例如 1500 W 指定 kW 后得到 1.5。 |
| `derived.<名称>.semantic_id` | 声明派生结果的业务含义，供描述和追溯；可省略，填写时采用项目约定的非空文本，如battery.power。表达式仍用派生名称；本版预设不从derived选择角色。 |
| `derived.<名称>.semantic_contract_version` | 记录派生结果业务含义的约定版本；可省略，填写时从项目业务规范取得非空文本，如"1"。它不改变config_version，也不使派生结果成为预设自动候选；不能填null。 |
| `derived.<名称>.sign_convention` | 说明派生结果正负号的物理含义；可省略，填写项目规定非空文本，如positive_is_charge，须与计算公式及输入方向一致。仅作声明，不把数值取反，不能填null。 |
| `derived.<名称>.measurement_location` | 记录派生结果对应的实际测点；按参与计算的传感器位置填写非空文本，如pack_terminal。可省略；声明不更换测点，不能填null。 |
| `derived.<名称>.metadata` | 保存本派生结果的自定义备注；键和值来自项目记录规则，如{formula_revision: "1"}。可省略或填{}；不是额外计算选项。 |

可选文本字段省略表示未声明，不能填null。派生信号的类型和有效性由表达式输入决定，不另填dtype或valid_for。未知引用、循环依赖、非法语法或类型/单位冲突会在计划检查时失败；除零等随数据出现的问题生成无效值，见[错误处理](troubleshooting.md)。

## 数字、名字和括号

|写法|含义|限制|
|---|---|---|
|`5`、`-2`、`0x1`、`0b1`|整数常量|运算结果需符合int64/uint64范围；比较阈值的大整数规则见下文|
|`0.5`、`1e3`|浮点数常量|必须是有限数值；不接受表示无穷大的`1e309`|
|`True`、`False`|布尔常量，表示真和假|表达式里的大小写按此填写，不写JSON布尔的`true`/`false`|
|`"charge"`|状态文字字符串|只能与有取值表的信号做相等/不等比较，须与取值表完全相同；不能当普通文本处理|
|`current`|signals或derived中声明的简单名称|区分大小写；不自动查找同名原文件列|
|`(current > 5) and (voltage > 300)`|括号指定分组|可以嵌套；括号不会自动转换类型或单位|

YAML中可写`condition: mode == "charge"`。表达式本身是字符串，内部的`"charge"`是状态文字；外层YAML与内部表达式分别解释，见[配置语法](configuration-language.md)。

别名只能用英文字母或下划线开头，后续可以有英文字母、数字和下划线，例如current_1。不能包含空格、中文或点号，不能使用 Python 关键字或所选配置版本保留的函数名，包括本页列出的所有内置函数；也不能叫`time`、`elapsed`、`time_of_day`，这三个名字留给[条件里的时间](#time-conditions)。原文件的中文列名或带点号字段仍可放在field中，但须另外取一个合法name用于表达式。

## 数值运算

假设`x=6.0`、`y=2.0`，二者均为float64且单位为`1`（无单位）。

|运算符|示例|结果|说明|
|---|---|---|---|
|`+`|`x + y`|8.0|相加|
|`-`|`x - y`|4.0|相减|
|`*`|`x * y`|12.0|相乘|
|`/`|`x / y`|3.0|相除；整数相除也输出float64，不是向下取整|
|一元`+`|`+x`|6.0|保留原数值|
|一元`-`|`-x`|−6.0|取相反数|

这些运算用于数值，不能拿bool或枚举标签相加。除数为0、整数结果越界等会使该次计算无效，并记录原因，不返回一个正常的0。

## 比较运算

仍用`x=6.0`、`y=2.0`：

|运算符|示例|结果|含义|
|---|---|---|---|
|`==`|`x == y`|False|相等|
|`!=`|`x != y`|True|不相等|
|`<`|`x < y`|False|小于|
|`<=`|`x <= 6`|True|小于或等于|
|`>`|`x > y`|True|大于|
|`>=`|`x >= 6`|True|大于或等于|

链式比较也支持：`0 <= x < 10`等同于`(0 <= x) and (x < 10)`。等号比较写`==`；单个`=`不是比较。

bool之间、状态与状态文字之间只支持`==`、`!=`，不支持`<`等大小比较。例如`mode == 'charge'`合法的前提是mode的取值表有文字charge；写`'Charge'`、`'charge '`等与取值表不完全相同的文字时会报错，并指出取值表中的写法。

## 逻辑：and、or、not

|运算符|示例|怎么读|
|---|---|---|
|`and`|`current > 5 and voltage > 300`|两个条件都满足|
|`or`|`alarm or current > 100`|至少一个条件满足；alarm须是bool信号|
|`not`|`not alarm`|对已知真/假取反；未知仍为未知|

不能把数值当作条件：`current and voltage`会报错。应明确写比较，如`current > 0 and voltage > 0`。这里不使用`&`、`|`、`~`，也不能写其他语言的`&&`、`||`、`!`。

数据缺失时会出现UNKNOWN（无法判断）。完整规则如下，左右互换不改变and/or结果：

|A|B|A and B|A or B|
|---|---|---|---|
|True|True|True|True|
|True|False|False|True|
|True|UNKNOWN|UNKNOWN|True|
|False|False|False|False|
|False|UNKNOWN|False|UNKNOWN|
|UNKNOWN|UNKNOWN|UNKNOWN|UNKNOWN|

`not True=False`，`not False=True`，`not UNKNOWN=UNKNOWN`。程序仍记录输入的问题；不能依赖`and`/`or`来隐藏未知名称、非法语法或除零等质量信息。

<a id="time-conditions"></a>
## 条件里的时间

规则的条件里可以把信号和时间写在一起，例如“15:59:13以后计数不小于18”“记录开始15秒以后”“每天22点到次日6点之间在充电”。条件里有三个表示时间的名字：

|名字|表示什么|和什么比较|例子|
|---|---|---|---|
|`time`|文件里记录的日期时间|引号里的日期时间，或`文件名@秒数`|`time >= "2026-07-03 15:59:13"`、`time < "vol3.asc@4"`|
|`elapsed`|记录开始后经过的秒数|不带引号的数字，单位秒；别的单位用`quantity`|`elapsed >= 15`、`elapsed < quantity(10, "min")`|
|`time_of_day`|文件里记录的当天时刻，每天重复|引号里的`"时:分"`或`"时:分:秒"`，秒可带小数|`"08:00" <= time_of_day < "09:30"`|

完整的例子（三个分卷、配置、运行命令、实际结果和读法）见[规则里的时间](rules.md#rule-time-conditions)。

### 怎样写

- **只和常量比较。** 比较符只有`<`、`<=`、`>`、`>=`，常量写在哪一边都可以。可以连写：`"2026-07-03 15:59:13" <= time < "2026-07-03 15:59:21"`与`time >= "2026-07-03 15:59:13" and time < "2026-07-03 15:59:21"`相同。
- **用`and`、`or`、`not`与信号条件组合。** 例如`counter >= 18 and time >= "2026-07-03 15:59:13"`。
- **常量要直接写出来。** `elapsed >= 600`可以，`elapsed >= 10*60`不行；按分钟写用`elapsed >= quantity(10, "min")`，`quantity`的单位必须是时间单位（`s`、`ms`、`min`、`h`等）。
- **跨零点的时段写成两段的“或”。** 每天22点到次日6点写`time_of_day >= "22:00" or time_of_day < "06:00"`；写成`"22:00" <= time_of_day < "06:00"`是“既不早于22点又早于6点”，永远不成立。
- **时间没有“未知”。** 时间比较的结果只有真或假。所以`counter >= 18 and time >= "2026-07-03 15:59:13"`在15:59:13以前是确定的假，即使计数此时过期；15:59:13以后与只写`counter >= 18`相同。
- **写下的时刻就是活动的起止。** 程序把写下的每个时刻换算成分析时间，在这些时刻上即使没有报文也重新判断一次条件，所以活动从写下的时刻开始、在写下的时刻结束，不等下一帧报文。时间条件变假而结束的活动，状态是`ended`（已知结束），与信号条件变假相同。
- 时间轴按整数纳秒计：`time > T`从T之后1纳秒起成立，`time <= T`从T之后1纳秒起不成立；`>=`与`<`就在T上变化。

### 写下的时刻怎样对上数据

- **`time`** 比较文件里记录的日期时间，写法与报文转换的[`--range`](frame-convert.md#convert-range)相同。ASC日期行，BLF、MF4文件头记下了日期时，写带日期的日期时间，例如`"2026-07-03 15:59:13"`，也可以写`"2026-07-03 3:59:13 pm"`；没有写am/pm时按24小时制。几个文件时，日期时间按“记录开始不晚于这个时刻的最后一个文件”换算。`"文件名@秒数"`按该文件报文自带的秒数（ASC行首的秒数，BLF、MF4距本文件开头的秒数）换算，每个分卷都从0计；只有一个输入文件时可以只写秒数，例如`"3"`。比较的是文件里写的当地日期时间，不按电脑所在的时区换算，所以ASC、BLF的写法里不写时区。绝对时间的信号表与内存来源写带日期的日期时间，可以带时区，见下表。
- **`elapsed`** 从记录开始算起。零点是第一个文件记下的开始时刻，也就是ASC日期行，或BLF、MF4文件头的时刻：报文转换写出ASC时行首的0秒、CANoe里相对时间的0秒都是这一刻。没有日期行的ASC取文件内的0秒；几个文件时取它们当中最早的开始时刻；原始报文CSV、信号表和内存来源取第一条记录的时刻。MDF里的测量信号与MF4报文相同，取文件头的时刻。`dataset.domain`不移动这个零点。
- **`time_of_day`** 比较文件里记录的当天时刻，每天在同一时刻重复；按`time`的换算逐天换成分析时间，只生成数据涉及的那几天。绝对时间的信号表与内存来源按来源的`time.timezone`取当地时刻。

### 各种来源能写哪几种

|来源|`time`|`elapsed`|`time_of_day`|
|---|---|---|---|
|ASC、BLF、MF4，MDF里的测量信号（记下了日期）|带日期的日期时间；`"文件名@秒数"`|可以|可以|
|没有日期行的ASC|只能写`"文件名@秒数"`|可以|不能|
|原始报文CSV|按时间列的写法：时间列是日期时间时写日期时间，并在时间后写时区（来源写了`time.timezone`时可以不写）；只记时刻的写时刻；数字时间戳写成引号里的数，例如`"1783065558.5"`|可以|时间列只记时刻，或是日期时间且来源写了`time.timezone`时可以；数字时间戳不能|
|信号表、内存来源，绝对时间（`time.time_type: absolute`）|带日期的日期时间。常量写了时区（如`"2026-07-03 15:59:13+08:00"`）以常量为准；没写按来源的`time.timezone`；两者都没有时报错|可以|来源写了固定时区（`UTC`或`±HH:MM`）时可以|
|信号表、内存来源，相对时间|不能|可以|不能|

绝对时间的信号表与内存来源，分析时间就是记录的UTC时刻（再加`time.offset`），所以能换算日期时间：换算出的时刻是常量对应的UTC时刻加`time.offset`，结果表与运行摘要里的秒数是UTC秒数。相对时间的来源从自己的起点计时、没有日期，只能写`elapsed`。`time_of_day`要求固定时区，因为地区名（如`Asia/Shanghai`）的偏移会随季节变化。

#### 例子：带时区的信号表

一张已解码的信号表，时间列是带时区的日期时间（下面是开头三行，共15行，每2秒一行，`x`依次为16、17、18、19、20、32……52）：

```text
time,x
2026-07-03T15:59:06+08:00,16
2026-07-03T15:59:08+08:00,17
```

来源写`time_type: absolute`，再写`timezone: '+08:00'`，条件里不带时区的日期时间和`time_of_day`就按+08:00理解：

```yaml
sources:                                                    # 列出输入来源
  - name: tab                                               # 来源名
    source_type: signal_csv                                 # 已解码的信号表
    path: sig_iso.csv                                       # 表文件；时间列形如2026-07-03T15:59:06+08:00
    time_column: time                                       # 时间列的表头
    time:                                                   # 时间列怎样解读
      time_type: absolute                                   # 绝对时间：分析时间就是记录的UTC时刻
      unit: ISO8601                                         # 时间列是ISO日期时间
      timezone: '+08:00'                                    # 不带时区的常量与time_of_day按这个时区
signals:                                                    # 分析信号
  - name: x                                                 # 表达式里用的名字
    source: tab                                             # 信号所在的来源
    field: x                                                # 表里的列名
    unit: '1'                                               # 没有单位
    valid_for: 3s                                           # 一行的值最多沿用3秒
rules:                                                      # 规则
  - name: from_13                                           # 15:59:13以后
    rule_type: condition_duration                           # 条件成立期间为一次活动
    condition: x >= 18 and time >= "2026-07-03 15:59:13"    # 常量没写时区，按来源的+08:00
  - name: before_21_each_day                                # 每天15:59:21以前
    rule_type: condition_duration                           # 条件成立期间为一次活动
    condition: x >= 18 and time_of_day < "15:59:21"         # 当地时刻按来源的+08:00
```

实际运行得到的事件表：

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note
1,before_21_each_day,1783065550,1783065550,1783065561,ended,
2,from_13,1783065553,1783065553,1783065574,still active when the data ended,missing
```

绝对时间来源的分析时间是UTC秒数：1783065546是2026-07-03 15:59:06（+08:00），所以1783065553是15:59:13，1783065561是15:59:21。`x`从15:59:10那一行起不小于18，`from_13`从写下的15:59:13开始，到最后一行仍在进行；`before_21_each_day`在15:59:21时间条件变假，`ended`。运行摘要的`note`写出`from_13: time >= 2026-07-03 15:59:13 -> 1783065553 s on the analysis time axis`。常量也可以自带时区，例如`"2026-07-03 15:59:13+08:00"`或`"2026-07-03 07:59:13+00:00"`，这时以常量的时区为准；来源写了`time.offset`时，换算出的时刻再加上这个偏移。


### 几个来源时

规则里的时间按条件里信号所在来源的记录时间换算。条件里的信号来自几个来源，或者条件里只有时间、而配置里有几个来源时，在这条规则上写`time_source: 来源名`指明按哪个来源（见[规则的`time_source`](rules.md#rule-time-source)）。只有一个来源时不用写。`time_source`是信号表或内存来源、规则又比较了`elapsed`时，这个来源至少要有一个信号被结果用到，否则它不会被读取、第一条记录无从得知，检查配置时就报错；只比较`time`、`time_of_day`时不必读这个来源。

### 不能写的写法

|写法|报错（原文节选）|改成|
|---|---|---|
|`time == "2026-07-03 15:59:13"`|`time cannot be compared with == or !=: time runs continuously, so it equals one moment only at a single point; write a range instead, for example "2026-07-03 15:59:13" <= time < "2026-07-03 15:59:14"`|写成一段|
|`elapsed * 2 > 10`|`elapsed can only be compared with a constant using <, <=, > or >=, for example elapsed >= 600; it cannot be calculated with, compared with a signal or passed to a function`|`elapsed > 5`|
|`time_of_day > counter`|`time_of_day can only be compared with a constant, not with the signal counter`|与常量比较|
|`time < elapsed`|`time and elapsed cannot be compared with each other; compare each with a constant`|各自与常量比较|
|`elapsed >= 10*60`|`elapsed can only be compared with a constant, not with a calculation`|`elapsed >= 600`或`elapsed >= quantity(10, "min")`|
|`elapsed >= "15"`|`elapsed is compared with a number of seconds without quotes`|去掉引号|
|`time >= 15`|`time is compared with text in quotes`|加引号；要数秒改用`elapsed`|
|`where(elapsed >= 5, counter, 0) > 1`、`(elapsed >= 5) == True`|`a time comparison can only be combined with signal conditions by and, or and not`|用`and`、`or`、`not`组合|
|派生量、计算项的`expr`或`condition`里写时间|`elapsed can only be used in rule conditions (condition, enter_condition, exit_condition, start_condition, end_condition, from_condition, to_condition); derived items, calculations and per-message formulas cannot use it`|写进规则条件，计算项用`scope: {rule: 规则名}`取这条规则的活动|
|信号或派生量取名`time`|`time is reserved for time conditions in rules (time, elapsed and time_of_day), so a signal cannot be named time`|改名，例如`time_value`|
|`time_of_day >= "2026-07-03 15:59:13"`|`time_of_day is a time of day without a date; write "15:59:13"`|只写时刻；要比较日期时间改用`time`|
|ASC、BLF、MF4上写`time >= "15:59:13"`|`"15:59:13" has only a time of day; ASC, BLF and MF4 files record dates and times, so write the date too`|带上日期，或改用`time_of_day`|
|`time >= "vol9.asc@3"`|`"vol9.asc" is not one of the input files; the input files are: vol1.asc, vol2.asc, vol3.asc`|写本来源里的文件名|
|几个输入文件时写`time >= "3"`|`"3" is seconds stored in the frames; with several input files write "FILE@SECONDS"`|写`"vol1.asc@3"`|
|相对时间的信号表、内存来源上写`time`或`time_of_day`|`time needs dates and times, but source tab is a signal table with relative times: they count from the source's own start and have no date`|改用`elapsed`|
|绝对时间的信号表上，常量和来源都没有时区|`"2026-07-03 15:59:13" has no time zone, and source tab sets none, so the moment it means is not known`|在常量后写时区，或给来源写`time.timezone`|
|绝对时间的信号表上，来源没写时区却比较`time_of_day`|`time_of_day needs the local time of day, but source tab sets no time zone, so only the UTC time of its records is known`|给来源写`time.timezone`|
|来源的`time.timezone`是地区名，却比较`time_of_day`|`time_of_day needs a fixed time zone (UTC or ±HH:MM), but source tab sets Asia/Shanghai, whose offset can change during the year`|改成固定偏移，例如`+08:00`|
|信号表上`time`只写时刻|`"15:59:13" has only a time of day; source tab records dates and times, so write the date too`|写上日期；只比较每天的时刻用`time_of_day`|
|信号表上写`"文件名@秒数"`或只写秒数|`"3" counts seconds within an ASC, BLF or MF4 file, but source tab is a signal table whose times are dates and times`|写日期时间，或改用`elapsed`|
|没有日期行的ASC上写带日期的`time`|运行时报`… has no date (no ASC date line), so time cannot use a date and time; write "FILE@SECONDS" with time, or compare elapsed`|改写`"文件名@秒数"`或`elapsed`|

报错里还会写出出错的位置（第几行第几列）和条件原文。常见情形与改法也列在[故障排查](troubleshooting.md#time-condition-errors)。

### 使用限制

- 只能写在规则的条件字段里（`condition`、`enter_condition`与`exit_condition`、`start_condition`与`end_condition`、`from_condition`与`to_condition`）；`window_delta`没有条件字段。派生量、计算项和逐消息公式里都不能写。
- 这一版没有星期几、某月某日这类日历条件；不能对时间做运算，也不能把时间与信号比较。“距上次充电结束超过1小时”这类问题要用[窗口](windows.md)或[配对](sequences.md)。
- `time`、`time_of_day`比较的是文件里记录的时间。记录仪时钟不准、日期行写错（例如把下午写成am）时，换算出的时刻跟着错，与`--range`相同；可以先用`chronaxis inspect`看文件记录的起止时刻。
- 地区名时区（会随季节变化偏移）下的`time_of_day`这一版不支持；没有时区数据库的电脑上，地区名在读配置时就被拒绝。
- 高性能积分器（`chronaxis fast`）不收规则，所以也用不上时间条件。

## 内置函数

在配置文件开头使用整数 `config_version: 4`，可以让程序换算已登记的单位，并使用下列函数。当前开发版仅接受配置版本 4。

| 你想做什么 | 表达式举例 | 结果怎样读 |
|---|---|---|
| 把功率明确写成 kW | `to_unit(power, "kW")` | 1500 W 得到 1.5 kW；数值和单位一起变 |
| 写出阈值本身的单位 | `voltage > quantity(500, "mV")` | 无论电压声明为 V 还是 mV，阈值都是 0.5 V |
| 依开关选择一路功率 | `where(use_left, left_power, right_power)` | 开关必须为布尔信号；为真就取左路。此时右路缺值或刷新不影响结果；开关未知时结果也未知 |
| 同一时刻挑小值或大值 | `minimum(t1, t2, t3)`、`maximum(t1, t2)` | 两路或更多兼容数值一起比较；任一必要温度缺失，本次就没有可确定的极值 |
| 把值限制在上下界之间 | `clip(power, quantity(1.25, "kW"), quantity(2, "kW"))` | 若输入为 1、3 kW，按 kW 输出的两条结果是 1.25、2，均值是 1.625 kW |
| 平方或开方 | `square(current)`、`sqrt(square(current))` | −3 A 平方得 9 A²，再开方得 3 A。负数开方无效；不能对单位 A 直接开方 |

`where` 影响哪些点进入样本统计：所选信号每次真实更新都算一个样本；切换到另一支也算一次。开关仅刷新同一状态，或只有未选信号更新，不会把旧值多算一遍。同刻的更新一起处理。它与 `calculations[].condition` 用途不同：前者在两路值中选一路，后者只决定这个时段是否参加计算。

### 全部内置函数参数参考

下列签名中的参数默认是位置参数；只有 `isclose` 的容差和 `lookup` 的选项使用关键字。`x`、`a`、`b` 可以引用已声明信号或合法表达式。字符串字面量要写引号，例如 `"mV"`，不是另一个信号名。配置错误会在加载／校验时拒绝；某次数据无效只使该次表达式结果无效，并保留质量原因。

| 完整调用 | 参数和静态要求 | 返回值、单位和数据错误 |
|---|---|---|
| `abs(x)` | 一个数值输入；不接受关键字 | 同类型的绝对值；int64最小负数无法表示绝对值，记溢出 |
| `isclose(a, b, atol=数值, rtol=数值)` | 两个可比较数值；两容差都必填，均为非负有限数字字面量 | 布尔值，判据与容差单位见下节；输入无效或中间运算失败时未知 |
| `quantity(value, "unit")` | value只能是有限数字字面量（可带正负号），不能是信号或`1/10`；整数须在64位范围；unit必须已登记 | 给常量明确单位与尺度；`quantity(500,"mV")`是500mV，不生成新样本 |
| `to_unit(x, "unit")` | 数值输入；目标是已登记且量种兼容的单位字面量 | 同一物理值换算成目标单位；必要时提升float64，精度／范围错误记无效 |
| `where(condition, when_true, when_false)` | 三个位置参数；condition为bool，两支为兼容数值。两支的名称、语法、类型、单位都须静态合法 | 条件为真／假时只采用对应分支的值与质量；条件未知则结果未知。不能用未选分支隐藏不存在的名称 |
| `minimum(a, b, ...)`、`maximum(a, b, ...)` | 至少两个数值，单位和类型必须可统一；有多个原声明尺度时，裸常量可能歧义，改用quantity | 该时刻的最小／最大值，通常为[规范单位](#canonical-units)；任何必要输入缺失均传播，不忽略缺失通道 |
| `clip(x, lower, upper)` | 三个兼容数值；下界不能大于上界。常量倒置在校验时拒绝；动态倒置在运行时判无效 | 将x限制在闭区间内；必要输入无效则结果无效。`clip(power,quantity(1,"kW"),quantity(2,"kW"))`明确界限 |
| `square(x)` | 一个数值，单位允许平方；摄氏绝对温度先显式换到K | 数值平方、单位平方；定宽溢出或浮点超限时无效 |
| `sqrt(x)` | 一个数值，已知单位的各量种指数须可开平方；先换算尺度 | float64及开方后的单位；负值无效。例如sqrt(square(current))是电流绝对值，不是原带符号电流 |
| `mod(a, b)` | 同类型int64或uint64、单位1；裸整数按输入类型解释 | 同类型余数，符号随除数；除数0时无效 |
| `bit_test(x, bit)` | x为单位1整数；bit是0～63的整数常量 | bool；有符号数按64位补码取位，原无效值继续无效 |
| `bit_extract(x, start, width)` | x为单位1整数；start为0～63、width为1～64-start的整数常量 | uint64、单位1；从最低位编号0提取连续位 |
| `to_int64(x)`、`to_uint64(x)`、`to_float64(x)` | 一个数值输入；显式to_unit/quantity尺度优先，否则采用规范单位 | 指定类型、保持所选单位；小数转整数不截断，超限不回绕，不能精确表示时无效 |
| `enum_code(x)` | x必须为保留原整数编码且具有code_dtype的枚举来源；不能传标签文字 | 返回原int64/uint64、单位1；独立检查原码质量，不从标签反推编码 |
| `lookup(x, "table", mode="linear", bounds="invalid")` | 数值x；已声明表名和选项均为字符串字面量；两个位置参数，其余只能关键字 | 按表输出单位返回值；线性为float64，阶梯类型由表决定，见[一维查表](#lookup-reference) |

例如 `where(enabled, power, missing_name)` 即使enabled始终为真也会在校验时失败。`minimum(v_in_V, v_in_mV, 1)` 无法确定1按V还是mV解释，应写 `quantity(1,"V")`；只有唯一可采用的原声明尺度时，裸常量才继承该尺度。

<a id="enum-code"></a>

### 整数状态位、枚举编码与类型转换（版本 4）

这些写法可放进 `derived.<名称>.expr`、`rules[].condition` 或 `calculations[].expr`。如果状态已经声明为 `int64` 或 `uint64`，可直接写 `state == 0x1`，不必先建立枚举映射。状态信号有取值表时也可以写文字，例如 `state == "charging"`，检查配置时换成对应的码。声明为 `enum` 后，`mode == "charge"` 比较标签，写 `mode == 0x1` 时换成该码的标签；该标签也用于其他码时须改写 `enum_code(mode) == 0x1`，它比较保留的原始整数编码。

`mod`、`bit_test`、`bit_extract`、`to_int64`／`to_uint64`／`to_float64`和`enum_code`的参数与返回见上方函数表。`enum_code`读取枚举记录保留的整数编码，不从文字标签反推；两个编码共用同一标签时仍能区分，没有标签映射的有效编码也能返回。

位函数的输入必须为单位 `1` 的 int64/uint64。例如 flags=6（二进制 110），`bit_test(flags,0)` 为 False，`bit_extract(flags,1,2)` 为 3。有符号整数按 64 位补码解释。内存枚举使用 `enum_code` 时须声明 `code_dtype` 并提供原始编码；DBC 枚举从信号定义取得编码类型。无效记录不会因为取编码而变有效。

类型转换保留物理量含义，默认先按规范单位解释。例如 1500 mV 换成 1.5 V 后不能精确转成整数；若需要整数毫伏，写 `to_int64(to_unit(voltage, "mV"))`。

### abs(x)：取绝对值

`abs(-3)`得到3；`abs(current)`的单位仍是A。必须恰好一个位置参数，不接受`abs(x=current)`。输入只能是数值。

int64最小值是−9223372036854775808，它的绝对值超过int64上限，因此不是正常可用结果；不能把溢出后的负数当绝对值返回。

### isclose(a, b, atol=..., rtol=...)：允许误差的比较

`==`比较精确相等。实际测量中通常允许一点误差，此时可写：

```text
isclose(voltage, 400, atol=0.1, rtol=0)
```

表示电压与400V的差不超过0.1V。两个容差都必须写，且为有限、非负的数字常量：不能省略一个，也不能用信号名或`1/10`代替字面数字。

|参数|可填写的内容|必填及默认值|含义和本例写法|
|---|---|---|---|
|a|数值信号、数值表达式或数字|必填，无默认值；放在第一个位置|要检查的数，本例写voltage。|
|b|数值信号、数值表达式或数字|必填，无默认值；放在第二个位置|用来比较的基准，本例写400，按电压单位解释为400V。|
|atol|大于或等于0的有限数字常量|必填，无默认值；写成atol=数值|允许的固定差值。atol=0.1表示允许相差0.1V。|
|rtol|大于或等于0的有限数字常量|必填，无默认值；写成rtol=数值|按b的绝对值增加的容差比例。rtol=0不增加；rtol=0.01增加1%。|

比较时，裸数字先继承另一项的原声明单位，然后两项转换到规范单位；`atol`的数字直接按该规范单位解释，`rtol`无单位。规范单位是运算统一使用的尺度，例如mV→V、mA→A、kW→W，完整对照见[规范单位](#canonical-units)。

例如voltage声明为mV且值为500.0，`isclose(voltage,501,atol=0.1,rtol=0)`先比较0.5V和0.501V，再允许0.1V的差，因此为True。若允许误差只是0.1mV，应写`atol=0.0001`（V），结果为False。voltage声明为V且值为0.5时，用`isclose(voltage,0.501,atol=0.0001,rtol=0)`得到相同的False。

`atol`不能写quantity、信号或计算式。即使先用to_unit把输入显式改成mV，比较仍会统一到V，不能据此把atol当成mV。

程序把两部分允许误差相加：固定差值atol，加上b的绝对值乘rtol。公式是 `abs(a-b) <= atol + rtol*abs(b)`。

例如a=102、b=100、atol=0、rtol=0.02，允许相差100×2%=2，实际也相差2，所以结果为True。比例按第二个数b计算，因此交换a和b不一定得到相同结果。输入无效或计算失败时，结果是UNKNOWN。

<a id="lookup-reference"></a>
### 一维查表与插值

根级 `lookups` 定义用户提供的标定点，表达式 `lookup` 按输入坐标查找输出。标定关系来自设备规范、试验或已确认数据，不是内置的电压转功率规律。

| `lookups[]`字段 | 类型与要求 | 填写依据 |
|---|---|---|
|name|必填名称，表内唯一；最多64张表|由配置作者命名，lookup用字符串引用|
|points|必填2～4096个`[输入,输出]`点对|输入坐标严格递增且不重复；只能用有限数字，不能是bool或文本|
|input_unit|必填已登记单位字符串|点对第一列的物理单位；调用输入须可换算到它|
|unit|必填已登记单位字符串|第二列的物理单位，也是查表结果单位|

输入坐标须能由float64精确表示；线性模式的输出也必须能精确转成float64。阶梯模式可保留int64／uint64整数；若同表有浮点输出，则所有输出须能精确转float64。负整数与超出int64上限的正整数不能混为同一整数表。

调用为 `lookup(x, "curve", mode="linear", bounds="invalid")`。x与表名是且仅是两个位置参数；mode和bounds可省略，但填写时只能用关键字和字符串字面量。

|选项|默认值和允许值|行为|
|---|---|---|
|mode|linear（默认）|在相邻两个标定点间作线性插值；恰在点上返回该点|
|mode|previous|取输入坐标左侧最近标定点的输出；恰在点上取本点|
|mode|next|取输入坐标右侧最近标定点的输出；恰在点上取本点|
|bounds|invalid（默认）|超出表两端时返回无效值，不外推|
|bounds|clamp|超出表两端时使用最近端点的输出|

未知表名、未登记／不兼容单位、重复横坐标、超出点数、动态表名或非法选项在校验时拒绝；运行中缺值、精度损失或默认策略下越界会标为无效。完整[标定曲线配置](examples/lookup-power.yaml)包含ASC、DBC绑定及点表；下方示例展示实际结果。

#### 示例：电压到标定功率

[下载 ASC 查表示例](examples/lookup-power.yaml)，和它的 `data/joint.asc`、`data/joint.dbc` 保持相对位置。运行 `python -m chronaxis run lookup-power.yaml --output result`。示例中 3 V 对应 10 W，11 V 对应 50 W。读到 7 V 时，`lookup(voltage,'curve')` 取中间值 30 W；若写 `mode='previous'` 则取 10 W，写 `mode='next'` 则取 50 W。范围外的输入默认无效，只有希望沿用最近端点时才填 `bounds='clamp'`。

在示例的 0 到 3 秒（不含第 3 秒），三次读数是 3、7、3 V。默认线性查表依次得到 10、30、10 W，所以会话结果 `rated_power` 约为 16.67 W。它是三次功率的样本平均值。

## 运算先后顺序

从先到后：括号/函数调用 → 一元`+ -` → `* /` → 二元`+ -` → 六种比较 → `not` → `and` → `or`。同一层的算术按从左到右处理。

因此`x + y * 2`在上述数值下为10，而`(x + y) * 2`为16。复杂条件建议保留括号，让别人不用回忆优先级也能读懂。

## 单位推导与自动换算

|写法|解释|
|---|---|
|`current > 5`|current单位A时，5按5A比较|
|`voltage + 1`|voltage单位V时，加的是1V|
|`current * 2`、`current / 2`|2是无单位倍率，结果仍为A|
|`voltage * current`|V×A得到W|
|功率×秒、安培×秒|支持W×s=J、A×s=A·s；两个乘数交换顺序也支持|
|`voltage / other_voltage`|两者同单位V时，结果无单位|

版本 4 自动换算已登记的兼容单位：500 mV + 2 V 得到 2.5 V，V 除以 A 得到 Ohm。输入单位与目标单位不同时，通常不用手填比例；一旦显式填写 scale 或 offset，就表示完整换算，不会再乘一遍单位倍率。两个温度相减得到温差；摄氏温度需先明确换到 K 才能参与乘法。

用户自定义的未知单位组合可通过派生信号显式声明结果标签，但会保留`unverified`，意思是程序没有验证这条单位关系；填上一个单位名称不证明物理关系正确。

<a id="canonical-units"></a>
### 规范单位对照

规范单位是计算采用的统一尺度。输出单位可以另选；isclose.atol按此处的比较单位填写。

复合单位优先使用已登记的W、J，例如电功率变化率写W/s，电功率的倒数写1/W，电能的倒数写1/J。这些文字可作为单位再次解析。显示简化不替代数值换算：mA×V仍带千分之一尺度；N*m仍表示力矩，不自动改成J；绝对温度和温差也保持区别。

| 输入单位 | 规范单位 |
|---|---|
|%, 1|1|
|mV, kV, V; mA, kA, A; mW, kW, MW, W|V; A; W|
|Wh, kWh, MWh, kJ, MJ, J; Ah, mAh, A*s|J; A*s|
|ms, us, ns, min, h, s|s|
|degC, K; delta_degC, delta_K|K; delta_K|
|mOhm, kOhm, MOhm, Ohm|Ohm|
|deg, rad; rpm, rad/s|rad; rad/s|
|kPa, MPa, bar, Pa|Pa|
|km, cm, mm, m; km/h, m/s|m; m/s|
|L, mL|m^3|
|kN, N; Nm, N*m; Hz|N; N*m; Hz|

## 数据类型、数值精度与错误处理

整数信号与小数信号可以直接运算和比较，结果按float64计算。例如float64电流与int64倍率信号可以直接相乘，不需要先转换类型；`minimum`、`maximum`、`clip`、`isclose`和`where`的两个分支也一样。参与计算的整数先检查能否被float64精确表示（绝对值不超过2^53的整数都可以），不能时这一点无效，不会舍入成相近的数。仍然不能直接混用的只有`int64`与`uint64`两个信号的算术（两者比较大小可以）：用 `to_int64`、`to_uint64` 或 `to_float64` 把其中一个转成相同类型。没有 Python 的 `float()` 或 `int()` 函数。版本 4 的单位换算也可能将整数提升为 float64。数值常量另有明确处理，例如float64信号可以乘整数常量2。

int64和uint64信号之间可以直接比较大小，程序按整数比较，不先转成可能丢精度的小数。整数信号与float64信号比较前，则需要先统一类型。

比较时的整数常量可以超出信号类型范围。例如int64信号与9,223,372,036,854,775,808比较，程序仍能正确判断信号更小。但这不表示该常量也能用于int64加法：算术需要额外检查能否用目标类型表示。

- 名称不存在、单位冲突、函数不支持等是配置错误，检查计划时就拒绝。
- 除数恰好为0、某次输入缺失、数值运算越界等发生在处理实际数据时；该次结果无效，附带原因。
- 无效结果怎样影响活动和统计，见[时间和统计](concepts.md)以及[数据不完整时的处理](execution.md)。

## 不支持的写法及替代办法

|不支持|例子|需要怎么做|
|---|---|---|
|幂、取模、整除、矩阵乘|`x ** 2`、`x % 2`、`x // 2`、`x @ y`|版本4用`square(x)`求平方、`mod(x,2)`求整数余数；整除和矩阵乘不支持|
|位运算和位移|`x & 1`、`x \| 1`、`x ^ 1`、`~x`、`x << 1`、`x >> 1`|版本4用`bit_test(flags,0)`检查最低位，用`bit_extract(flags,1,2)`取从第1位开始的两位|
|成员/身份判断|`x in [1,2]`、`x not in ...`、`x is None`、`x is not None`|枚举选择可写`mode == 'a' or mode == 'b'`；缺值通过质量信息处理|
|属性、下标和切片|`battery.current`、`x[0]`、`x[1:3]`|使用signals里声明的简单别名；不能在式子里取历史数组|
|其他函数或方法|`min(x,y)`、`round(x)`、`float(x)`、`signal('x')`、`x.mean()`|版本4用`minimum(x,y)`求小值；只调用本页列出的函数|
|参数展开|`abs(*items)`、`isclose(x,y,**opts)`|按上面固定签名逐个填写|
|容器、推导式、条件表达式|`[x,y]`、`{'x':x}`、`[v for v in x]`、`x if flag else y`|数值条件选择用`where(flag,x,y)`；其他容器或推导式不支持|
|赋值、lambda、导入|`x = 2`、`(x := 2)`、`lambda x: x`、`__import__('os')`|表达式只计算值或判断条件，不执行脚本|
|None、复数、字节串和文本操作|`None`、`1j`、`b'abc'`、`'a' + 'b'`|数据缺失用输入/质量规则表示，字符串可用于枚举标签和函数明确要求的单位等参数|
|时间的运算，时间与信号比较|`time + 5`、`elapsed > counter`、`elapsed * 2 > 10`|`time`、`elapsed`、`time_of_day`只能在规则条件里与常量比较，见[条件里的时间](#time-conditions)|

本页各项支持/拒绝例子及双后端预期由[readability_examples.py](examples/readability_examples.py)实际核对。它验证的是本页规则，不把支持这些写法扩大为支持全部Python语法。
