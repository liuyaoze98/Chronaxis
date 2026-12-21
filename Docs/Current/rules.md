# 事件检测规则

规则把信号值变成事件。**点事件**只有发生时刻，例如按钮从松开变成按下；**活动事件**有开始、结束和持续时间，例如温度报警持续了9秒。规则写在`rules`数组里；它们的`name`由你命名，窗口和计算项通过这个名字找到事件。

本页未另行说明的秒数例子采用默认actual。配置intervals为fixed或dbc时，持续确认、等待到期、变化窗口和配对delay_ns使用所选周期依据；原时间坐标和信号到期仍按实际记录时间。先看[三种时间依据对照](intervals.md#timing-basis)。

## 规则类型选择

所有规则都必须有[`name`](#rule-id)和[`rule_type`](#rule-rule_type)。先按最右列选择规则，再点击字段名查看本页的填写说明。字段详情把类型、必填、默认值和各取值的含义分开列出。必填字段没有默认值，漏填会报错；可选字段省略时使用表中的默认值。未列出的字段会被拒绝。

|rule_type|必填字段|可选字段及默认值|适合的问题|
|---|---|---|---|
|[`condition_duration`](#rule-duration)|[`condition`](#duration-condition)；写了大于0的[`minimum_duration`](#duration-duration)时还要`duration_comparison`，被计算或改写的`when`引用时还要[`selection_origin`](#duration-selection-origin)|[`minimum_duration="0s"`](#duration-duration)；不设门槛时`duration_comparison=">="`、`selection_origin="onset"`|条件连续成立至少3秒后，记录这段活动|
|[`rising_edge`](#rule-rising_edge)|[`condition`](#rising_edge-condition)|[`emit_initial=false`](#rising_edge-emit-initial)|按钮由松开变成按下时记一个点|
|[`falling_edge`](#rule-falling_edge)|[`condition`](#falling_edge-condition)|[`emit_initial=false`](#falling_edge-emit-initial)，不允许true|按钮由按下变成松开时记一个点|
|[`start_only`](#rule-start-only)|[`condition`](#start-only-condition)、[`window_duration`](#start-only-window-duration)|[`emit_initial=false`](#start-only-emit-initial)|触发后取固定5秒，这5秒内不重复触发|
|[`debounce`](#rule-debounce)|[`condition`](#debounce-condition)|[`enter_delay="0s"`](#debounce-enter-delay)、[`exit_delay="0s"`](#debounce-exit-delay)|忽略短暂的真/假跳变，确认后才改变活动状态|
|[`hysteresis`](#rule-hysteresis)|[`enter_condition`](#hysteresis-enter-condition)、[`exit_condition`](#hysteresis-exit-condition)|[`enter_delay="0s"`](#hysteresis-enter-delay)、[`exit_delay="0s"`](#hysteresis-exit-delay)|温度达到80进入报警，降到75退出，中间保持原状态|
|[`start_end`](#rule-start-end)|[`start_condition`](#start-end-start-condition)、[`end_condition`](#start-end-end-condition)|[`timeout=null`](#start-end-timeout)、[`emit_initial=true`](#start-end-emit-initial)|开始信号启动，结束信号停止；填写timeout可限制最长等待|
|[`window_delta`](#rule-window-delta)|[`signal`](#window-delta-signal)、[`window`](#window-delta-window)、[`direction`](#window-delta-direction)、[`threshold`](#window-delta-threshold)|[`monotonic=false`](#window-delta-monotonic)、[`coverage_policy="full"`](#window-delta-coverage-policy)、[`emit_initial=false`](#window-delta-emit-initial)、[`retrigger="edge"`](#window-delta-retrigger)|最近4秒电压升了至少5V时记一个点|
|[`transition`](#rule-transition)|[`from_condition`](#transition-from-condition)与[`from_no_data`](#transition-from-no-data)二选一；[`to_condition`](#transition-to-condition)与[`to_no_data`](#transition-to-no-data)二选一|[`from_minimum_duration="0s"`](#transition-from-duration)、[`to_minimum_duration="0s"`](#transition-to-duration)|状态由00直接变成AA才记一次，中间经过别的值不算；可要求跳转前后各保持一段时间，也可以检测报文掉线与恢复|

## 每种规则的完整案例

每个文件都内含自己的合成数据、来源和信号，只保留当前功能需要的字段。直接运行`chronaxis run 文件名.yaml --output 结果目录`。表中的时间都来自对应文件，不要求用后文共享教学数据猜结果。

| 功能 | 最小配置 | 扩展配置 | 独立预期 |
|---|---|---|---|
| condition_duration | [最小例](examples/rule-condition_duration-minimal.yaml) | [扩展例](examples/rule-condition_duration-extended.yaml) | 最小活动[1,6)，3秒确认；扩展只积分确认后的[3,6)，10W×3s=30J |
| rising_edge | [最小例](examples/rule-rising_edge-minimal.yaml) | [扩展例](examples/rule-rising_edge-extended.yaml) | 最小在1秒记点；扩展取[1,2)，得到10J |
| falling_edge | [最小例](examples/rule-falling_edge-minimal.yaml) | [扩展例](examples/rule-falling_edge-extended.yaml) | 最小在5秒记点；扩展取[5,6)，得到10J |
| start_only | [最小例](examples/rule-start_only-minimal.yaml) | [扩展例](examples/rule-start_only-extended.yaml) | 两者在1、6秒记点；扩展得到[1,6)和[6,11)片段，3秒触发被屏蔽 |
| debounce | [最小例](examples/rule-debounce-minimal.yaml) | [扩展例](examples/rule-debounce-extended.yaml) | 最小活动[1,5)；扩展等待进入2秒、退出3秒，活动[3,8) |
| hysteresis | [最小例](examples/rule-hysteresis-minimal.yaml) | [扩展例](examples/rule-hysteresis-extended.yaml) | 最小活动[1,6)；扩展进入/退出各等1秒，活动[2,7) |
| start_end | [最小例](examples/rule-start_end-minimal.yaml) | [扩展例](examples/rule-start_end-extended.yaml) | 最小正常活动[1,5)；扩展最多等2秒，于3秒超时，活动[1,3) |
| window_delta | [最小例](examples/rule-window_delta-minimal.yaml) | [扩展例](examples/rule-window_delta-extended.yaml) | 最小首个完整窗已满足但不发初始点，只在12秒触发；扩展开启初次触发和单调检查，在4、12秒触发 |
| transition | [示例配置](examples/transition/analysis.yaml) | 同一个文件含四条跳转规则 | 直接跳转在2秒；前后各保持2秒的结果是[0,4)；掉线在12秒，恢复在13秒 |
| 条件里的时间 | [示例配置](examples/time-conditions.yaml) | 同一个文件含五条规则 | 15:59:13以后的活动从15:59:13开始；15:59:21以前的在15:59:21结束（ended）；跨零点写成“或”得到两段；见[规则里的时间](#rule-time-conditions) |

上述18个规则/派生案例的可复核脚本为[rule_examples.py](examples/rule_examples.py)。执行`python rule_examples.py --output 新目录`，脚本按独立预期检查事件起止、确认时刻、超时状态、片段和积分。

`transition`的案例不在这个脚本里；它的数据、配置与实际结果见[状态跳转检测](#rule-transition)一节。条件里的时间一例也不在其中，见[规则里的时间](#rule-time-conditions)。

各节里另有一张**字符时间轴图**，标出这条规则的各个参数管的是时间轴上的哪一段。图的读法都一样：第一行`time_s`是时间（秒），每秒一格；下面几行是信号的取值和条件的真假，`T`表示条件为真，`-`表示为假；带`|<- … ->|`的一行标出某个参数覆盖的时间范围；`^`指着事件的开始、确认、结束或触发的时刻，`x`指着被忽略的时刻。

## 先准备来源和信号

保存[完整基础配置](examples/teaching-base.yaml)；它引用合成ASC报文和DBC，分析范围取全部实际观测。下面摘录该文件中的信号定义，只用于说明后续引用，不需要再粘贴；文件只有一个CAN来源，所以各信号不必写source。frame_id和signal来自随附DBC，类型与单位自动读取；这里显式写20s有效期，是为了让稀疏的教学记录之间仍然有效，不代表实际设备的推荐设置。

下文各节的小表是概念对照，共用的基础数据不保证产生每张小表的全部事件；有固定预期的完整任务使用各节专用配置。

```yaml
signals:                     # 定义公式使用的信号
  - name: temperature        # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x11d'      # 信号所属报文 ID
      signal: Temperature    # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: power              # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x100'      # 信号所属报文 ID
      signal: Power          # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: voltage            # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x11f'      # 信号所属报文 ID
      signal: Voltage        # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
  - name: button_pressed     # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x113'      # 信号所属报文 ID
      signal: ButtonPressed  # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                 # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
  - name: start_signal       # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x11c'      # 信号所属报文 ID
      signal: StartSignal    # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                 # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
  - name: end_signal         # 公式中的信号名称
    field:                   # 输入中的原始字段
      frame_id: '0x117'      # 信号所属报文 ID
      signal: EndSignal      # DBC 中的信号名
    valid_for: 20s           # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    choices:                 # 把输入状态代码转成分析值；每项是[输入代码,结果值]，代码查设备规范
      - [0, false]
      - [1, true]
```

## 所有规则共用的填写方式

本页主字段表相对于`rules[]`，例如`rules[].name`。子对象另行注明，表中的字段不能直接放到配置根级。

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="rule-id"></a>`name`|给规则起一个名字，供窗口和计算项引用。例如窗口写 `rule: hot`，就使用这条规则找到的活动。|例如 `"hot"`；名称规则见下文|字符串|是；无|由配置作者取唯一标识。|
|<a id="rule-rule_type"></a>`rule_type`|选择找事件的方法。各英文值的含义见上方“适合的问题”列。|上方选择表列出的事件规则名称|字符串|是；无|按本页规则选择表确定算法。|
|<a id="rule-time-source"></a>`time_source`|条件里的[时间](#rule-time-conditions)（`time`、`elapsed`、`time_of_day`）按哪个来源记录的时间换算。|`sources`里一个来源的`name`|字符串|条件比较了时间，而条件里的信号来自几个来源，或条件里只有时间、配置里有几个来源时必填。其他情况省略：按条件里信号所在的来源；只有一个来源时就是它。条件里没有时间却写了`time_source`会报错；`window_delta`不收这个字段|用户说的“几点几分”“记录开始后几秒”指哪份记录，就填那个来源。|

规则名称用英文字母或下划线开头，后面可用英文字母、数字或下划线，例如hot_1；不使用Python关键字、abs、isclose。同一计划内，规则、窗口、计算项的name不能重复。

需要计时的规则可在自身interval对象中选择时间依据，省略时继承intervals.default；纯上升沿和下降沿不接受interval；没有保持时长的`transition`同样不接受，写了保持时长的`transition`只按实际时间计（见[使用限制](#transition-limits)）。详见[计算间隔](intervals.md)。

“条件”是一个判断，例如`"temperature >= 80"`。其中`temperature`必须是你已经在`signals`或`derived`中定义的名字；完整运算符见[表达式](expressions.md)。数值信号要写比较式，不能只填`"temperature"`；已经声明为`bool`的信号可以直接填`"button_pressed"`。条件的计算结果有三种：真（成立）、假（不成立）、未知（缺值、值过期或无法计算）。**未知不等于假**；未知→真不能证明此前发生过假→真的变化。

条件里还可以写时间，例如`temperature >= 80 and time >= "2026-07-03 15:59:13"`只看15:59:13以后，`elapsed >= 600`只看记录开始10分钟以后。写法见[条件里的时间](expressions.md#time-conditions)，完整例子见本页[规则里的时间](#rule-time-conditions)。除`window_delta`（它没有条件字段）外，各规则的全部条件字段都能写。

下面所有例子都是合成数据，温度用`degC`、电压用`V`，开关信号为`bool`。未单独说明缺失时，假定信号在相邻记录之间仍有效，且观测持续到例子末尾；实际文件的有效期由信号`valid_for`决定。每个代码块之前单独标明基础文件和替换位置；不要将包含rules父键的片段再塞入rules列表。

时长是带单位的字符串，支持`ns`（纳秒）、`us`（微秒）、`ms`（毫秒）、`s`（秒），例如`"500ms"`、`"2s"`。不能写无单位的数字`2`，一分钟要写`"60s"`而不是`"1min"`。“非负”允许`"0s"`；“正时长”要求大于0。内部精度为整数纳秒，正时长换算后也必须至少为1纳秒。Python底层类型化对象中的`*_ns`字段填整数纳秒，例如2秒是2,000,000,000ns；本页配置使用YAML；`true/false/null`是布尔值与空值，Python对象中分别写`True/False/None`。字符串内的表达式另按表达式语法解释，见[配置语言](configuration-language.md)。

<a id="rule-duration"></a>
## 持续条件检测：condition_duration

例如只记录“温度达到80且连续保持2秒”的过程：

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                             # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: hot                      # 窗口或计算引用的规则名称
    condition: temperature >= 80   # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    duration_comparison: ">="      # 达到门槛即满足；要求严格超过时填>
    minimum_duration: 2s           # 设置条件连续成立多久才确认活动；时长阈值由业务要求决定
    rule_type: condition_duration  # 选择活动或变化识别算法；本例条件连续成立达到minimum_duration后确认活动
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="duration-condition"></a>`condition`|要检查的条件。本例表示温度达到80时条件成立；低于80时不成立。|能计算出真或假的表达式，例如 `"temperature >= 80"`；可以含[时间比较](#rule-time-conditions)|字符串|是；无|用已定义信号名，按业务判断要求组合表达式。|
|<a id="duration-duration"></a>`minimum_duration`|条件连续成立这么久，才把这次过程记为一次活动。填 `"2s"` 时，持续1.9秒的过程不会被记录；填 `"0s"` 且比较符为 `">="` 时无需等待；`">"` 仍要求持续时间大于0。|大于或等于0，例如 `"2s"`|时长字符串|否；`"0s"`|由业务规定连续成立的最短时间；只要条件成立就算一段活动时可以省略。|
|`duration_comparison`|持续时长与minimum_duration的比较。`>=`表示达到，`>`表示严格超过。60秒整只符合前者，60.000000001秒符合两者。|`>=`、`>`|字符串|写了大于0的minimum_duration时必填；不设门槛时可省略，按`">="`|需求写“至少/达到”时填`">="`，“超过”时填`">"`；不要把60秒改为60.1秒。|
|<a id="duration-selection-origin"></a>`selection_origin`|计算每次活动的时长、平均值或积分时，选择是否计入确认前的等待时间。|`"onset"` 或 `"confirmed"`；逐项解释见下方|字符串|写了大于0的minimum_duration（或比较为`">"`）且被计算的 `scope.rule` 或改写的`when: {rule}`引用时必填；不设门槛时可省略，按`"onset"`；未被计算或改写引用时可以省略|按统计是否包含等待确认时间选择。|

写了大于0的`minimum_duration`却漏填`duration_comparison`，会在加载配置时报告缺少字段。请按业务要求明确选择`">="`或`">"`；程序不代替用户选择是否包含恰好达到门槛的活动。

不设门槛时（省略`minimum_duration`或写`"0s"`），三项都可以省略：条件一成立就算一段活动，确认时刻就是开始时刻，`onset`与`confirmed`结果相同，所以按`">="`和`"onset"`处理。例如只想按“电流为正”找放电时段并算能量，规则写`name`、`rule_type`、`condition`三行即可。`config resolve --defaults`会写出实际采用的三项值；运行清单与结果表的`Statistics start (s)`（统计开始）列照旧记录统计起点。

<a id="figure-condition-duration"></a>
**图：各参数管的是哪一段。** 数据取自[扩展例](examples/rule-condition_duration-extended.yaml)：温度0秒为70，1到5秒为80，6秒起为70；`minimum_duration: 2s`。

```text
time_s  0    1    2    3    4    5    6    7
temp    70   80   80   80   80   80   70   70
cond    -    T    T    T    T    T    -    -
             |<- 2 s ->|
             ^         ^              ^
             Start     Confirmed      End
             |<------- onset -------->|
                       |<-confirmed-->|
```

- `cond`一行是`condition`（`temperature >= 80`）在每一刻的真假。
- `2 s`这一段是`minimum_duration`：条件从1秒起成立，连续满2秒，在3秒确认（`Confirmed`）。没满2秒就变假的不记录；正好2秒算不算由`duration_comparison`决定。
- 活动从`Start`（1秒）到`End`（6秒，条件变假的时刻），不含6秒。
- 最下面两行是`selection_origin`管的范围：按事件统计时，`onset`从`Start`算起，`confirmed`从`Confirmed`算起。

### 严格超过指定时长

`minimum_duration: 60s` 配合 `duration_comparison: ">"` 表示连续成立严格超过60秒。统计起点由`selection_origin`决定：`onset`时积分覆盖整个合格活动，`confirmed`才从确认时刻开始。程序时间精度为1ns，实际间隔模式在60秒后第一个可表示时刻确认；固定/DBC模式仅随所选报文推进，达到60秒整不会确认，要等累计严格超过60秒的那条报文。跨连续分卷不重置候选；无效更新或有效期到期仍中断连续性。


### selection_origin：事件计算的起点

假设你想统计“温度达到80并保持至少2秒”的活动。日志记录如下：

|时刻|发生的事情|
|---|---|
|第1秒|温度达到80，开始等待，看它能否保持2秒。|
|第3秒|温度已连续2秒不低于80，这次过程达到记录要求。这个时刻叫**确认时间**。|
|第6秒|温度降到80以下，这次活动结束。|

现在要计算这次活动持续多久、消耗多少能量。前面等待确认的2秒要不要算进去，就由 `selection_origin` 决定：

|填写的值|中文含义|本例统计哪段时间|若这段时间功率始终为10W|
|---|---|---|---|
|`"onset"`|从条件开始成立时算起，包含等待确认的时间。|第1秒到第6秒，共5秒。|能量为10×5＝50J。|
|`"confirmed"`|从确认这次活动时算起，不包含等待确认的时间。|第3秒到第6秒，共3秒。|能量为10×3＝30J。|

规则被计算的`scope.rule`引用、或被改写报文的`when: {rule}`引用（见[满足条件时改写](frame-edit.md#edit-when)）时必须写出这个字段，省略会在校验时报错，因为两种取值会得到不同结果、改到不同的帧；没有被计算或改写引用的规则可以省略。YAML写法为`selection_origin: confirmed`。它改变事件内的计算起点，不改变事件确认条件。

下面把规则和能量计算项写在一起。`scope` 的 `{rule: hot}` 表示“对hot规则找到的每一次活动分别计算”；`power`是事先定义好的功率信号，单位为W。

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules, calculations`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                             # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: hot                      # 窗口或计算引用的规则名称
    condition: temperature >= 80   # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    selection_origin: confirmed    # 选择活动计算起点；onset包含确认前等待，confirmed从确认时刻起算
    duration_comparison: ">="      # 达到门槛即满足；要求严格超过时填>
    minimum_duration: 2s           # 设置条件连续成立多久才确认活动；时长阈值由业务要求决定
    rule_type: condition_duration  # 选择活动或变化识别算法；本例条件连续成立达到minimum_duration后确认活动
calculations:                      # 本例的统计结果
  - name: hot_energy               # 结果表中的计算名称
    expr: power                    # 使用已定义的信号或公式
    operation: integral            # 按有效持续时间积分
    scope:                         # 选择计算范围；session整段会话，{rule: 名称}逐事件，{window: 名称}逐片段
      rule: hot                    # 按指定规则的每次事件分别计算；填写前面rules中的name
```

按上面的数据，这段配置得到30J。把 `"confirmed"` 改成 `"onset"`，得到50J；活动是否达到“至少2秒”的要求并没有变化。

如果还想分析活动开始前、结束后各1秒的数据，可以围绕这次活动另设一个窗口。本例活动从第1秒持续到第6秒，窗口就是第0秒到第7秒。

**`selection_origin` 不改变这个窗口的范围。** 无论填写 `"onset"` 还是 `"confirmed"`，这个窗口都保持不变。具体配置见[活动前后各取1秒并计算能量](windows.md#activity-context-example)。

**如果恰好保持2秒就结束呢？** 本例明确使用`duration_comparison: ">="`。 第1秒温度达到80，第3秒降到80以下，这次活动仍会被记录。

填 `"onset"` 时，计算第1秒到第3秒的数据。填 `"confirmed"` 时，确认和结束都在第3秒，没有可供统计的持续时间；时间计算会返回空值，并说明统计范围长度为0。

已确认的活动遇到条件为假时正常结束（结果表写`ended`）；遇到缺值或过期时以数据中断结束（`data interrupted`）；日志结束时条件仍成立，则记录为观测结束、活动是否结束尚不确定（`still active when the data ended`）。

<a id="rule-rising_edge"></a>
## 上升沿检测：rising_edge

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                         # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: pressed              # 窗口或计算引用的规则名称
    condition: button_pressed  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    rule_type: rising_edge     # 选择活动或变化识别算法；本例condition由false变为true时产生瞬时事件
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="rising_edge-condition"></a>`condition`|例如 `"button_pressed"` 表示按钮是否按下；程序记录它从假变真的时刻。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|用已定义信号名，按业务判断要求组合表达式。|
|<a id="rising_edge-emit-initial"></a>`emit_initial`|日志开始时按钮可能已经按下。这个选项决定是否把首次读到的已知真值记为初始事件；后续数据缺失再恢复，不会再次按初始事件处理。|`false`：初始为真时不记点；`true`：初始为真时记一个点|布尔值|否；`false`|按是否接受日志开始前已存在的状态选择；各规则允许值不同。|

按钮0秒为假、1秒为真、2秒仍为真、3秒为假、4秒为真，得到1秒和4秒两个点。若最先读到的0秒就是真，只有`emit_initial=true`才在0秒记点。没有数据→真不算观察到了按下动作；按钮全程为真也不会每条记录都产生点。

<a id="figure-rising-edge"></a>
**图：在哪一刻记点。** 数据取自[扩展例](examples/rule-rising_edge-extended.yaml)：按钮0秒为0，1到4秒为1，5秒起为0。

```text
time_s  0    1    2    3    4    5    6
button  0    1    1    1    1    0    0
cond    -    T    T    T    T    -    -
             ^
             point: false -> true

first known value is already true:
time_s  0    1    2
cond    T    T    -
        ^
        point only if emit_initial: true
```

- 条件由假变真的那一刻（1秒）记一个点；之后一直为真不再记。
- 下半张图是记录一开始条件就为真的情况：没有看到“由假变真”，只有`emit_initial: true`才在第一个已知值处记一个点。

<a id="rule-falling_edge"></a>
## 下降沿检测：falling_edge

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                         # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: released             # 窗口或计算引用的规则名称
    condition: button_pressed  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    rule_type: falling_edge    # 选择活动或变化识别算法；本例condition由true变为false时产生瞬时事件
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="falling_edge-condition"></a>`condition`|例如 `"button_pressed"` 表示按钮是否按下；程序记录它从真变假的时刻，也就是按钮松开的时刻。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|用已定义信号名，按业务判断要求组合表达式。|
|<a id="falling_edge-emit-initial"></a>`emit_initial`|首次读到按钮未按下，无法判断它是否刚刚被松开，因此不生成下降沿事件。|当前填写 `false`，也可以省略；填 `true` 会报配置错误|布尔值|否；`false`|按是否接受日志开始前已存在的状态选择；各规则允许值不同。|

使用上一节0～4秒的按钮记录，只在3秒产生点。未知→假不会产生下降沿点，初始为真也不会产生点。

<a id="figure-falling-edge"></a>
**图：在哪一刻记点。** 数据取自[扩展例](examples/rule-falling_edge-extended.yaml)，与上一节相同。

```text
time_s  0    1    2    3    4    5    6
button  0    1    1    1    1    0    0
cond    -    T    T    T    T    -    -
                                 ^
                                 point: true -> false
```

- 条件由真变假的那一刻（5秒）记一个点。
- 这条规则没有可调的时间参数；`emit_initial`只能是`false`。

<a id="rule-start-only"></a>
## 带重复触发屏蔽的起点检测：start_only

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                         # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: capture              # 窗口或计算引用的规则名称
    condition: button_pressed  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    window_duration: 5s        # 设置start_only一次触发后抑制新触发的时长；配套窗口post必须与此值相等
    rule_type: start_only      # 选择活动或变化识别算法；本例开始条件触发后，在window_duration内抑制重复触发
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="start-only-condition"></a>`condition`|条件从假变真时触发一次；如果还处于上次触发后的屏蔽时间内，本次触发就被忽略。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|用已定义信号名，按业务判断要求组合表达式。|
|<a id="start-only-window-duration"></a>`window_duration`|一次触发后，接下来多长时间不再接受新触发。1秒触发、填写5秒时，1秒至6秒之间的新触发被忽略；恰好6秒的新触发可以接受。|大于0，例如 `"5s"`|时长字符串|是；无|按一次采集需要屏蔽重复触发的时长填写。|
|<a id="start-only-emit-initial"></a>`emit_initial`|决定首次读到的已知真值是否启动一次固定窗口。之后仍须等到新的假到真变化，不能因为条件一直为真而重复触发。|`false`：初始为真不触发；`true`：初始为真也触发一次|布尔值|否；`false`|按是否接受日志开始前已存在的状态选择；各规则允许值不同。|

例如按钮在1、3、6秒各出现一次假→真，得到1秒和6秒两个点，3秒被忽略，不会留到6秒补发。若1秒后一直为真，6秒到期也不会自动再触发。

<a id="figure-start-only"></a>
**图：`window_duration`管的是哪一段。** 数据取自[扩展例](examples/rule-start_only-extended.yaml)：按钮在1、3、6秒各按下一次；`window_duration: 5s`。

```text
time_s  0    1    2    3    4    5    6    7    8    9    10   11
button  0    1    0    1    0    0    1    0    0    0    0    0
cond    -    T    -    T    -    -    T    -    -    -    -    -
             |<-window_duration 5 s-->|<-window_duration 5 s-->|
             ^         x              ^
             point     ignored        point
```

- 1秒触发后，`window_duration`这5秒（1到6秒，不含6秒）里的新触发被忽略，所以3秒那次不记。
- 6秒正好在这一段的右端点上，可以触发，随后又屏蔽5秒。
- `emit_initial`的含义与上升沿相同：记录一开始条件就为真时要不要触发一次。

要取出两段时间，还需显式配窗口；规则本身只输出触发点：

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`windows`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。 依赖：保留上方 start_only 的 capture 规则，再加入本块 windows。

```yaml
windows:                # 围绕已定义规则的事件选取时间片段，供计算或导出使用
  - name: capture_data  # 计算或导出引用的窗口名称
    rule: capture       # 引用前面定义的事件规则
```

这段包含根级windows字段，保留上方capture规则后替换同名字段。省略`post`时自动沿用规则的`window_duration`；显式填写也须与它相等。本例得到`[1,6)`和`[6,11)`；`pre`可另外指定向前取多少数据。字段逐项见[窗口字段](windows.md#window-fields)。

<a id="rule-debounce"></a>
## 去抖动活动检测：debounce

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                         # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: stable_pressed       # 窗口或计算引用的规则名称
    condition: button_pressed  # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
    enter_delay: 2s            # 设置进入条件需连续成立的等待时间；0s表示不额外等待
    exit_delay: 3s             # 设置退出条件需连续成立的等待时间；0s表示不额外等待
    rule_type: debounce        # 选择活动或变化识别算法；本例进入和退出条件各需保持指定时长才确认状态变化
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="debounce-condition"></a>`condition`|条件为真时准备进入活动，为假时准备退出；实际改变状态前还要等满下面设置的时间。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|用已定义信号名，按业务判断要求组合表达式。|
|<a id="debounce-enter-delay"></a>`enter_delay`|条件连续为真多久才开始活动。1秒变真，填2秒时活动从3秒开始。等待期间变假，本次等待取消。0秒表示立即开始。|大于或等于0，例如 `"2s"`|时长字符串|否；`"0s"`|按进入状态前需要排除的短暂波动时长填写。|
|<a id="debounce-exit-delay"></a>`exit_delay`|条件连续为假多久才结束活动。5秒变假，填3秒时活动到8秒结束，这3秒仍计入活动。等待期间变真，就取消退出等待。0秒表示立即结束。|大于或等于0，例如 `"3s"`|时长字符串|否；`"0s"`|按恢复状态需要持续稳定的时间填写。|

用同一组按钮记录看完整过程：

|时刻|按钮状态|程序怎样处理|
|---|---|---|
|第1秒|按下|开始等待，尚未记录活动。|
|第3秒|仍按下|已稳定2秒，从此刻开始活动。|
|第5秒|松开|开始等待退出，活动暂时继续。|
|第8秒|仍松开|已稳定3秒，活动在此刻结束。|

因此记录的活动是第3秒到第8秒，共5秒。开始前等待的2秒不计入活动；结束前等待的3秒计入活动。这也是它与前面 `condition_duration` 规则的区别。

如果第1.5秒就松开，按下不足2秒，不会开始活动。如果第6秒又按下，松开不足3秒，活动继续。数据缺失或过期则会中断判断，恢复后重新等待，不能把缺失时间算成“已经稳定”。

<a id="figure-debounce"></a>
**图：两个等待时间各管哪一段。** 数据取自[扩展例](examples/rule-debounce-extended.yaml)：按钮1到4秒为1，5秒起为0；`enter_delay: 2s`、`exit_delay: 3s`。

```text
time_s  0    1    2    3    4    5    6    7    8    9
button  0    1    1    1    1    0    0    0    0    0
cond    -    T    T    T    T    -    -    -    -    -
             |<- 2 s ->|         |<--- 3 s ---->|
             enter_delay         exit_delay
                       ^                        ^
                       Start                    End
```

- `enter_delay`：条件从1秒起为真，等满2秒，活动在3秒开始（`Start`）。这2秒不计入活动。
- `exit_delay`：条件从5秒起为假，等满3秒，活动在8秒结束（`End`）。这3秒计入活动。
- 结果是`[3,8)`。

<a id="rule-hysteresis"></a>
## 迟滞活动检测：hysteresis

如果用80同时作为开始和解除报警的门槛，温度在80附近波动时，报警可能反复开关。可以改成：达到80才报警，降到75才解除。已经报警时读到77就继续报警，尚未报警时读到77就继续不报警。这种做法称为**迟滞**。

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                                  # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: alarm                         # 窗口或计算引用的规则名称
    enter_condition: temperature >= 80  # 设置进入活动的条件；与退出条件分别判断
    exit_condition: temperature <= 75   # 设置退出活动的条件；按恢复要求填写
    rule_type: hysteresis               # 选择活动或变化识别算法；本例分别用进入和退出条件判断活动，避免一个阈值附近反复切换
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="hysteresis-enter-condition"></a>`enter_condition`|开始活动所需的条件。例如温度达到80才开始报警；如果设置了enter_delay，还须持续满足指定时间。|条件表达式，例如 `"temperature >= 80"`；可以含[时间比较](#rule-time-conditions)|字符串|是；无|根据进入报警的门槛填写，使用已定义信号名及其单位。|
|<a id="hysteresis-exit-condition"></a>`exit_condition`|结束活动所需的条件。例如温度降到75或以下才解除报警；温度在75和80之间时，保持此前已知的状态。|条件表达式，例如 `"temperature <= 75"`；可以含[时间比较](#rule-time-conditions)|字符串|是；无|根据解除报警的门槛填写，不与进入条件同时成立。|
|<a id="hysteresis-enter-delay"></a>`enter_delay`|进入条件连续成立多久才开始活动。温度达到80并持续2秒才报警；等满前降到77，本次等待取消。|大于或等于0，例如 `"2s"`|时长字符串|否；`"0s"`|按进入状态前需要排除的短暂波动时长填写。|
|<a id="hysteresis-exit-delay"></a>`exit_delay`|退出条件连续成立多久才结束活动。温度不高于75并持续3秒才解除报警；等满前回到77，本次等待取消，继续报警。|大于或等于0，例如 `"3s"`|时长字符串|否；`"0s"`|按恢复状态需要持续稳定的时间填写。|

|时间|温度|报警状态及原因|
|---|---|---|
|0秒|85|达到进入条件，开始报警|
|3秒|77|两个条件都不成立，沿用报警状态|
|6秒|77|仍在报警；即使这一点来自下一份连续文件也不重置|
|9秒|75|达到退出条件，结束报警|
|12秒|70|没有报警|

结果是一段`[0,9)`活动，持续9秒。方括号表示包含0秒，圆括号表示不包含9秒；9秒的75已经是退出后的值。窗口内温度均值是`(85×3 + 77×6)/9 = 239/3`。

如果记录的第一个值就是77，程序不知道此前是否曾超过80，状态为**未知**。如果报警期间数据过期或缺失，活动会中断；恢复后仍是77也不能假定报警继续。两个条件同时为真会报错，不能配置成重叠范围后期待程序替你选优先级。两个条件中的任意一个无法计算，也会使状态未知。

<a id="figure-hysteresis"></a>
**图：两个条件和两个等待时间各管哪一段。** 数据取自[扩展例](examples/rule-hysteresis-extended.yaml)：温度1、2秒为85，3到5秒为77，6秒起为75；进入条件`temperature >= 80`，退出条件`temperature <= 75`，`enter_delay`、`exit_delay`各1秒。

```text
time_s  0    1    2    3    4    5    6    7    8
temp    70   85   85   77   77   77   75   75   75
enter   -    T    T    -    -    -    -    -    -
exit    T    -    -    -    -    -    T    T    T
             |<1s>|                   |<1s>|
             enter_delay              exit_delay
                  ^                        ^
                  Start                    End
```

- `enter`、`exit`两行分别是进入条件、退出条件的真假。3到5秒（77）两个条件都不成立，沿用此前的状态。
- `enter_delay`：进入条件从1秒起成立，等满1秒，活动在2秒开始。
- `exit_delay`：退出条件从6秒起成立，等满1秒，活动在7秒结束。
- 结果是`[2,7)`。

`debounce`相当于进入条件为`condition`、退出条件为`not condition`的稳定等待。它和迟滞均不接受`duration`、`emit_initial`。本例温度以 `degC` 表示，因此裸阈值 80 和 75 按摄氏度解释。版本 4 支持兼容单位换算，详见[表达式单位规则](expressions.md)。

<a id="rule-start-end"></a>
## 开始结束活动检测：start_end

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

```yaml
rules:                             # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: cycle                    # 窗口或计算引用的规则名称
    start_condition: start_signal  # 设置开始活动的条件；引用上方定义的信号
    end_condition: end_signal      # 设置结束活动的条件；引用上方定义的信号
    timeout: 5s                    # 限制一次活动的最长等待/持续时间；达到上限按规则结束
    rule_type: start_end           # 选择活动或变化识别算法；本例start_condition开始活动，end_condition或timeout结束活动
```

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="start-end-start-condition"></a>`start_condition`|从假变真时开始一次活动。例如 `"start_signal"` 表示开始开关；首次读到的值为真时怎样处理，由emit_initial决定。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|根据启动动作对应的信号/条件填写。|
|<a id="start-end-end-condition"></a>`end_condition`|活动开始后，这个条件为真就结束活动，不必再等待它从假变真。开始时结束条件已经为真，则不输出零时长活动。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|是；无|根据结束状态对应的信号/条件填写。|
|<a id="start-end-timeout"></a>`timeout`|例如填 `"5s"`，4秒开始的活动最晚在9秒结束。日志提前结束或结束信号缺失时，不能凭没有响应就认定超时。0秒不是“不限时”的写法。|正时长：设置最长持续时间；`null`：不设置上限|时长字符串或空值|否；`null`|按业务允许的最长活动时间填写；不需上限则省略或null。|
|<a id="start-end-emit-initial"></a>`emit_initial`|决定日志中第一个已知开始状态为真时，是否开始活动。这个规则的默认值为true，与rising_edge不同。|`true`：初始开始条件为真就启动；`false`：等待后续从假变真|布尔值|否；`true`|按是否接受日志开始前已存在的状态选择；各规则允许值不同。|

`timeout`从**活动开始**计时。4秒开始，9秒还没结束，就产生`[4,9)`、状态`timeout`。若结束条件恰好在9秒成立，按正常结束处理，状态是`closed`。记录只到7秒则属于提前结束观测，不能声称设备超时。

一次活动进行中，即使又收到开始信号，也不会留到当前活动结束后补启动。活动结束后，需要再次看到开始条件从假变真，才会开始下一次活动。

例如开始信号从第4秒起一直为真，第9秒活动结束后，不会立即开始下一次。开始、结束条件同时成立时，也不会输出一段时长为0的活动。

活动已经开始后，开始信号缺失不会直接终止它；结束信号缺失会中断它，因为无法判断活动何时结束。`timeout`不填或为null表示没有超时上限；填写时必须大于0。

完整例子得到`[0,2)`正常结束、`[4,9)`超时、`[11,14)`正常结束，三段信号均值分别10、52、110。见[start_end完整案例](examples.md#start-end-case)。

<a id="figure-start-end"></a>
**图：开始、结束与`timeout`。** 数据取自[最小例](examples/rule-start_end-minimal.yaml)与[扩展例](examples/rule-start_end-extended.yaml)：开始条件只在1秒为真，结束条件从5秒起为真。

```text
time_s  0    1    2    3    4    5    6
start   -    T    -    -    -    -    -
end     -    -    -    -    -    T    T
no timeout:
             ^                   ^
             Start               End: ended
timeout 2 s:
             |<timeout>|
             ^         ^
             Start     End: timed out
```

- `start`、`end`两行分别是`start_condition`、`end_condition`的真假。
- 不写`timeout`：开始条件由假变真时（1秒）开始，结束条件为真时（5秒）结束，结果是`[1,5)`，状态`ended`。
- 写`timeout: 2s`：从开始时刻起最多等2秒，3秒还没等到结束条件，结果是`[1,3)`，状态`timed out`。
- `emit_initial`决定记录一开始开始条件就为真时要不要开始一次活动，这条规则默认是`true`。

<a id="rule-window-delta"></a>
## 滑动窗口变化量检测：window_delta

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`rules`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。

最小变化量规则使用默认行为；替换基础文件的根级rules。

```yaml
rules:                       # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: change             # 窗口或计算引用的规则名称
    signal: voltage          # 选择用于变化量判断的分析信号；填写上方signals中的名称
    window: 4s               # 设置向前比较变化量的时间窗口长度；依据业务变化尺度填写
    direction: rise          # 选择变化方向；rise检测上升，fall检测下降，any检测任一方向的幅度
    threshold: 5             # 设置触发变化的幅度门槛；数值单位与所选信号一致
    rule_type: window_delta  # 选择活动或变化识别算法；本例检查向前窗口内的变化幅度、方向及配置的单调性要求
```

需要限制单调性或初次触发时，再用下段替换同一rules字段：

```yaml
rules:                       # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: change             # 窗口或计算引用的规则名称
    signal: voltage          # 选择用于变化量判断的分析信号；填写上方signals中的名称
    window: 4s               # 设置向前比较变化量的时间窗口长度；依据业务变化尺度填写
    direction: rise          # 选择变化方向；rise检测上升，fall检测下降，any检测任一方向的幅度
    threshold: 5             # 设置触发变化的幅度门槛；数值单位与所选信号一致
    monotonic: true          # 控制窗口内是否要求持续同向变化；true检查，false仅检查规定的变化幅度
    emit_initial: true       # 控制初始已为真时是否发出初始事件；true发出，false等待实际变化
    rule_type: window_delta  # 选择活动或变化识别算法；本例检查向前窗口内的变化幅度、方向及配置的单调性要求
```

`signal`接受数值信号别名或受支持的数值表达式；不能填布尔条件。`window`必须为正。`threshold`必须是非负有限数值，单位与计算的信号相同。电压阈值5表示5V，**没有除以4秒**，不是5V/s。

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="window-delta-signal"></a>`signal`|检查哪个数值的变化。可以填 `"voltage * 2"`；不能填 `"voltage > 5"`，后者得到的是真假而不是数值。|数值信号名或数值表达式，例如 `"voltage"`|字符串|是；无|选择已定义的数值信号或合法数值表达式。|
|<a id="window-delta-window"></a>`window`|每次检查往前看多长时间。在6秒检查4秒窗口，就是比较2秒到6秒的数据；不是每4秒检查一次，也不是取4条记录。|大于0，例如 `"4s"`|时长字符串|是；无|按希望比较的历史跨度填写。|
|<a id="window-delta-direction"></a>`direction`|选择检查上升、下降，还是不区分方向的变化。|`"rise"`、`"fall"`、`"any"`；含义见下表|字符串|是；无|按需要检测上升、下降或双向变化选择。|
|<a id="window-delta-threshold"></a>`threshold`|变化量达到这个数才算满足条件，等于阈值也算。电压单位是V时，填5表示5V；填写数字 `5`，不填写字符串 `"5V"`。|大于或等于0；可填整数或小数|数字|是；无|按允许的变化量填写，使用信号单位。|
|<a id="window-delta-monotonic"></a>`monotonic`|设true时，rise要求整段不下降，fall要求整段不上升，any要求整段单向变化。相等的平台不算反向；0→10→5虽净上升5，但不是单调上升。|`false`：比较首尾；`true`：还检查中途有没有反向变化|布尔值|否；`false`|按是否允许窗口内先升后降等反向变化选择。|
|<a id="window-delta-coverage-policy"></a>`coverage_policy`|首尾有数而中间缺失时，仍然无法判断变化条件。当前只允许full；不能通过其他值跳过窗口中间的缺失。|当前版本填 `"full"`，表示整个窗口都要有有效数据|字符串|否；`"full"`|目前使用full，要求完整窗口。|
|<a id="window-delta-emit-initial"></a>`emit_initial`|决定首个完整、可判断的窗口已经达到变化要求时，是否记一个点。填true也不会补齐缺失窗口；后续缺失后的恢复不算首次窗口。|`false`：等到条件由不满足变为满足；`true`：首个完整窗口满足时也触发|布尔值|否；`false`|按是否接受日志开始前已存在的状态选择；各规则允许值不同。|
|<a id="window-delta-retrigger"></a>`retrigger`|两种设置都不会在条件一直满足时反复触发。once在首次触发后停止产生新点；它不会放宽首次触发需要的窗口、阈值等条件。|`"edge"`：每次由不满足变为满足都触发；`"once"`：本次会话最多触发一次|字符串|否；`"edge"`|按会话内需要一次还是多次触发选择。|

`direction`三种写法的区别如下。判断时都拿计算出的变化量与threshold比较：

|值|检查什么|变化量怎么算|2V升到7V时的变化量|
|---|---|---|---|
|`"rise"`|有没有上升足够多|结束值减开始值|5V|
|`"fall"`|有没有下降足够多|开始值减结束值|−5V，因此不满足“下降至少5V”|
|`"any"`|无论上升下降，变化是否足够大|首尾差的绝对值|5V|

电压在0、2、4、6、8、10、12、14秒分别为0、0、5、5、0、0、5、5V，上述配置在4秒和12秒产生点事件。每个点前后各取1秒，片段均值都是2.5V。

<a id="figure-window-delta"></a>
**图：`window`往回看的是哪一段。** 数据取自[扩展例](examples/rule-window_delta-extended.yaml)：电压每秒一条，0到3秒为0V，4到7秒为5V，8到11秒为0V，12秒起为5V；`window: 4s`、`direction: rise`、`threshold: 5`。

```text
time_s  0    1    2    3    4    5    6    7    8    9    10   11   12
voltage 0    0    0    0    5    5    5    5    0    0    0    0    5
        |<--- window 4 s -->|                   |<--- window 4 s -->|
        last - first = 5 - 0 = 5                last - first = 5 - 0 = 5
                            ^                                       ^
                            point if emit_initial                   point
```

- 在4秒往回看`window`这4秒（0到4秒）：末值减首值是5V，达到`threshold`。`direction: rise`表示只看上升。
- 4秒是第一个完整的窗口：只有`emit_initial: true`才在这里记点（扩展例）；默认不记（最小例）。
- 12秒再次由不满足变为满足，记一个点。`retrigger: once`时整次会话只记第一个点。
- `monotonic: true`另外要求窗口里没有反向变化；图中两个窗口都是先平后升，满足。

4秒窗必须有完整4秒的可用数据，首尾都有数还不够：中间过期或缺失仍不能判断。单调上升的反例是0→10→5V，虽然末值比首值高5V，但中间下降过，不能触发。分析范围从10秒开始时，不会自行读取之前的数据补窗，最早14秒才可能有完整窗口。

即使没有新记录，随着时间推移，窗口内的数据也会变化。例如0秒为4V、1秒为0V、2秒起为8V，并且这些记录始终有效。在第4秒看过去4秒，能看到4→0的下降，不满足单调上升；到了第5秒，只看第1秒到第5秒，已经不包含那次下降，可以满足单调上升要求。

这条规则记录的是“变化要求在何时满足”，所以输出点事件。如果要计算触发前后的平均电压，需另设一个时间窗口。具体写法见下一节。

<a id="rule-transition"></a>
## 状态跳转检测：transition

某个状态字节平时是00，要找它**直接**变成AA的时刻；先变成别的值、再变成AA的不算。前面的规则做不到这一点：`rising_edge`只看“变成AA”，不管之前是什么值；`start_end`从00开始等AA，中间经过别的值照样算。`transition`专门找“上一刻正好是状态A、这一刻正好是状态B”的跳转，还可以要求跳转前后各保持一段时间，或者把“没有报文”当作一个状态。

配套输入[mode.asc](examples/transition/mode.asc)与[完整配置](examples/transition/analysis.yaml)保存在同一目录，实际结果在[event_results.csv](examples/transition/results/event_results.csv)。数据是合成的教学数据，不是车辆实测。报文0x123每秒一帧，第0字节依次是：

|时间（秒）|0|1|2|3|4|5|6|7|8|9|10～12|13|14|
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|第0字节|00|00|AA|AA|00|55|AA|AA|00|00|没有这个报文|AA|AA|

15秒处另有一条无关报文，只用来确定记录的终点。信号`mode`不查DBC，直接取第0字节（写法见[没有DBC：直接按字节和位取值](signals.md#signal-bits)），有效期3秒。下面是完整配置，保存后可以直接运行`chronaxis run analysis.yaml --output 结果目录`：

```yaml
config_version: 4                 # 声明分析配置结构版本；当前必须填写整数4
dataset:                          # 设置本次分析名称及可选的对象、会话和时间范围
  name: mode_transition           # 命名本次分析数据集；名称写入结果身份字段
sources:                          # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths: mode.asc               # 选择输入文件、连续分卷列表或目录；相对路径基于本配置，目录按自然序读取
signals:                          # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: mode                    # 给分析信号取名称；后续表达式和计算通过此名称引用它
    valid_for: 3s                 # 设置一次有效更新最多沿用多久；依据采样周期和允许数据陈旧程度填写
    field:                        # 指定来源中的原始字段；CSV填表头，CAN填写通道/报文ID/DBC信号名
      channel: 1                  # 选择信号所在的CAN通道；从日志通道记录取得
      frame_id: '0x123'           # 选择包含信号的报文ID；从对应DBC取得，可写整数或支持的进制文本
      bits:                       # 不查DBC，直接按字节和位从报文取值；与signal二选一
        byte: 0                   # 按字节写位置：从第几个字节开始；第一个字节是0
rules:                            # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: jump                    # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: transition         # 选择活动或变化识别算法；本例起始状态直接变成目标状态时记一次跳转，中间经过别的值或报文中断都不算
    from_condition: mode == 0x00  # 设置跳转前的起始状态；写一条真假条件，引用上方定义的信号
    to_condition: mode == 0xAA    # 设置跳转后的目标状态；这条条件由假变真的那一刻是跳转时刻
  - name: jump_held               # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: transition         # 选择活动或变化识别算法；本例起始状态直接变成目标状态时记一次跳转，中间经过别的值或报文中断都不算
    from_condition: mode == 0x00  # 设置跳转前的起始状态；写一条真假条件，引用上方定义的信号
    to_condition: mode == 0xAA    # 设置跳转后的目标状态；这条条件由假变真的那一刻是跳转时刻
    from_minimum_duration: 2s     # 设置跳转前起始状态至少保持多久；省略为0s，不设门槛
    to_minimum_duration: 2s       # 设置跳转后目标状态至少保持多久；省略为0s，不设门槛
  - name: becomes_aa              # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: rising_edge        # 选择活动或变化识别算法；本例condition由false变为true时产生瞬时事件
    condition: mode == 0xAA       # 填写由已定义信号组成的真假条件；按要检测的业务情况设置
  - name: lost                    # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: transition         # 选择活动或变化识别算法；本例起始状态直接变成目标状态时记一次跳转，中间经过别的值或报文中断都不算
    from_condition: mode == 0x00  # 设置跳转前的起始状态；写一条真假条件，引用上方定义的信号
    to_no_data: mode              # 目标状态是“这个信号没有报文”时填信号名；与to_condition二选一
  - name: back                    # 为规则取唯一名称；窗口rule和计算scope通过此名选择它的事件
    rule_type: transition         # 选择活动或变化识别算法；本例起始状态直接变成目标状态时记一次跳转，中间经过别的值或报文中断都不算
    from_no_data: mode            # 起始状态是“这个信号没有报文”时填信号名；与from_condition二选一
    to_condition: mode == 0xAA    # 设置跳转后的目标状态；这条条件由假变真的那一刻是跳转时刻
```

配置里有五条规则，其中`becomes_aa`是普通的上升沿，只为对照。

|字段|控制作用与效果|可填写的值|数据类型|必填/默认|取值依据|
|---|---|---|---|---|---|
|<a id="transition-from-condition"></a>`from_condition`|起始状态。跳转之前紧挨着的那段时间必须处于这个状态。例如 `"mode == 0x00"`。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|与`from_no_data`二选一；无|按跳转之前的状态填写。|
|<a id="transition-to-condition"></a>`to_condition`|目标状态。这条条件由假变真的那一刻就是跳转时刻。例如 `"mode == 0xAA"`。|布尔信号名或条件表达式；可以含[时间比较](#rule-time-conditions)|字符串|与`to_no_data`二选一；无|按跳转之后的状态填写。|
|<a id="transition-from-duration"></a>`from_minimum_duration`|跳转之前，起始状态至少要连续保持多久。填 `"2s"` 时，00只保持了1秒就跳到AA的不算。只算记录里看得到的时间。|大于或等于0，例如 `"2s"`|时长字符串|否；`"0s"`|业务上要求“在起始状态稳定多久之后的跳转才算”时填写；没有要求就省略。|
|<a id="transition-to-duration"></a>`to_minimum_duration`|跳转之后，目标状态至少要连续保持多久。填 `"2s"` 时，跳到AA后1秒又变走的不算。|大于或等于0，例如 `"2s"`|时长字符串|否；`"0s"`|业务上要求“跳过去并稳住多久才算”时填写；没有要求就省略。|
|<a id="transition-from-no-data"></a>`from_no_data`|起始状态是“这个信号没有报文”，用来找报文恢复的时刻。|`signals`里定义的一个信号名|字符串|与`from_condition`二选一；无|要找“断了之后又来了”时，填被监视的信号。|
|<a id="transition-to-no-data"></a>`to_no_data`|目标状态是“这个信号没有报文”，用来找报文掉线的时刻。|`signals`里定义的一个信号名|字符串|与`to_condition`二选一；无|要找“原来有、后来断了”时，填被监视的信号。|

`from_no_data`与`to_no_data`不能同时写。两个保持时长都是“至少”，正好等于也算。

### 什么算一次跳转

程序把每一刻归到下面三种之一：

- **处于起始状态**：`from_condition`为真，并且`to_condition`为假。
- **处于目标状态**：`to_condition`为真。
- **其他**：两个条件都不成立，或者有一个判断不出来（信号过期、取值无效）。

跳转时刻是`to_condition`由假变真的那一刻，并且紧挨着的前一段时间处于起始状态。中间只要出现过“其他”，哪怕只有一帧，就不算。

<a id="figure-transition"></a>
**图：什么算跳转，两个保持时长各管哪一段。** 上面数据的0到8秒，按`jump_held`（`from_minimum_duration: 2s`、`to_minimum_duration: 2s`）画。

```text
time_s  0    1    2    3    4    5    6    7    8
mode    00   00   AA   AA   00   55   AA   AA   00
from    T    T    -    -    T    -    -    -    T
to      -    -    T    T    -    -    T    T    -
        |<- 2 s ->|<- 2 s ->|
        before    after
                  ^                   x
                  jump                not a jump: 55 came before
```

- `from`、`to`两行是两个条件在每一刻的真假。
- 2秒是跳转时刻：前一段（0到2秒）处于起始状态，这一刻`to`变真。
- 6秒不是跳转：前一刻的值是55，两个条件都不成立。
- `before`那一段是`from_minimum_duration`管的范围，`after`那一段是`to_minimum_duration`管的范围；结果就是这两段合起来的`[0,4)`。

两个条件各看一个信号、可以同时成立时，规则不变：起始状态要求`to_condition`为假，所以两个条件同时为真的那段时间不算处于起始状态。

### 结果是一个时刻还是一段

设跳转时刻为T：

|写法|结果|事件表|
|---|---|---|
|两个保持时长都不写（或都是`"0s"`）|一个时刻T|`Start (s)`是T，`End (s)`为空，状态`instant`|
|至少写了一个|一段：从“T减`from_minimum_duration`”到“T加`to_minimum_duration`”，不含终点|`Start (s)`、`End (s)`是这一段的起止，状态`ended`；`Jump (s)`一列写出T|

上例的`jump`得到2秒这一个时刻；`jump_held`得到`[0,4)`，`Jump (s)`是2。

- 结果是时刻的规则与`rising_edge`一样使用：窗口用`anchor: point`，可以用`point_event_count`计数，可以作[配对](sequences.md)的请求或响应。
- 结果是一段的规则与`start_end`一样使用：窗口用`anchor: activity`，可以用`activity_count`计数，可以用`scope: {rule: 名称}`按事件统计，统计范围就是这一段。
- 保持没有等够的跳转不写任何行：保持期间目标状态变了、信号过期了，或者记录在等够之前就结束了。最后一种情况运行摘要里这条规则写`not enough data to tell whether an event happened`。
- `Jump (s)`这一列只在配置里有“结果是一段”或“检测掉线”的跳转规则时出现，加在事件表原有各列之后；不是跳转规则的行这一格为空。

### 把“没有报文”当作一个状态

`to_no_data`找掉线，`from_no_data`找恢复。“没有报文”指：这个信号曾经有值，之后过了有效期还没等到下一次更新。它从“最后一次更新加有效期”那一刻开始，到下一次有效更新为止。

<a id="figure-transition-no-data"></a>
**图：掉线与恢复在哪一刻。** 上面数据的8到14秒；`.`表示这一秒没有这个报文。

```text
time_s  8    9    10   11   12   13   14
mode    00   00   .    .    .    AA   AA
             |<valid_for 3s>|
             ^              ^    ^
             last update    lost back
```

- 9秒是最后一帧，有效期3秒，所以12秒才判定为没有报文：`lost`规则的跳转时刻是12秒，不是9秒。事件表另有一列`Last update (s)`写出9秒，按它去文件里找最后那一帧。
- 13秒报文恢复并且是AA：`back`规则的跳转时刻是13秒。
- 13秒的AA不是`jump`规则的一次跳转：它前面是“没有报文”，不是00。

下面三种情况**不算**没有报文，规则把它们归到“其他”：

- 记录开头到第一次更新之前：不知道之前有没有。
- 记录结束：最后一帧之后记录就停了，不能说是掉线。
- 报文来了但取值无效（解码失败、无效码、超出`valid_range`）。

保持时长用在“没有报文”上，就是“断了至少多久”：`to_minimum_duration: 5s`表示判定之后又过了5秒仍没有报文才算。它从判定时刻起算；从最后一帧算起是“有效期加5秒”。

### 运行结果

实际写出的[event_results.csv](examples/transition/results/event_results.csv)：

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Jump (s),Last update (s)
1,back,13,13,,instant,,13,
2,becomes_aa,2,2,,instant,,,
3,becomes_aa,6,6,,instant,,,
4,jump,2,2,,instant,,2,
5,jump_held,0,0,4,ended,,2,
6,lost,12,12,,instant,,12,9
```

|规则|结果|为什么|
|---|---|---|
|`jump`|2秒一个时刻|只有2秒那次是00直接变成AA。6秒前一帧是55；13秒前面是没有报文。|
|`jump_held`|`[0,4)`，`Jump (s)`为2|00从0秒保持到2秒，正好2秒；AA从2秒保持到4秒，正好2秒。|
|`becomes_aa`|2秒、6秒两个时刻|上升沿不看之前的值，6秒也算；13秒是从“没有值”变来的，不算由假变真。|
|`lost`|12秒一个时刻，`Last update (s)`为9|9秒是最后一帧，加有效期3秒。|
|`back`|13秒一个时刻|没有报文之后第一次更新，取值是AA。|

<a id="transition-limits"></a>
### 使用限制

- 两个保持时长这一版只按实际记录时间计。[计算间隔](intervals.md)的默认值不是`actual`而规则写了保持时长时，检查配置会报错；在这条规则上写`interval: {mode: actual}`即可。
- `from_no_data`、`to_no_data`只接受`signals`里定义的信号，不接受`derived`里的派生信号。
- 一条规则只判断两个状态。要找“A到B再到C”，写两条规则，再用[配对](sequences.md)把它们连起来。

<a id="rule-time-conditions"></a>
## 规则里的时间：只看某段时间

想只看“15:59:13以后”“记录开始15秒以后”“每天某段时刻”的情况时，把时间直接写进规则的条件。[`dataset.domain`](dataset.md)截的是整个分析；条件里的时间只限定写它的那一条规则，其他规则和计算照旧。三个时间名字的全部写法、各种来源能写哪几种、不能写的写法与报错，见[条件里的时间](expressions.md#time-conditions)。

### 例子用的数据

数据是随册的三个合成ASC分卷[vol1.asc](examples/data/can/convert/vol1.asc)、[vol2.asc](examples/data/can/convert/vol2.asc)、[vol3.asc](examples/data/can/convert/vol3.asc)，与[报文文件转换](frame-convert.md)一章用的是同一份，是同一次记录切出的三卷，只用于说明。日期行依次是2026-07-03 15:59:06、15:59:16、15:59:26，每卷的行首秒数都从0开始。通道1的报文0x100每2秒一帧，第0字节当作计数：

|记录的时刻（15:59:…）|06|08|10|12|14|16|18|20|22|24|26|28|30|32|34|
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
|所在分卷|vol1|vol1|vol1|vol1|vol1|vol2|vol2|vol2|vol2|vol2|vol3|vol3|vol3|vol3|vol3|
|计数|16|17|18|19|20|32|33|34|35|36|48|49|50|51|52|

15:59:34那一帧是记录的最后一帧。三卷按日期行接成一路；分析时间的0秒是首卷日期行15:59:06，所以结果表里的秒数加上15:59:06就是记录的时刻，例如7秒是15:59:13。

### 完整配置

[time-conditions.yaml](examples/time-conditions.yaml)：

```yaml
config_version: 4                                                                           # 声明分析配置结构版本；当前必须填写整数4
dataset:                                                                                    # 设置本次分析名称及可选的对象、会话和时间范围
  name: time_conditions                                                                     # 命名本次分析数据集；名称写入结果身份字段
sources:                                                                                    # 列出输入来源；每项规定数据位置、格式和时间解释方式
  - paths:                                                                                  # 同一次记录的三个分卷，按记录时间接成一路
      - data/can/convert/vol1.asc                                                           # 日期行2026-07-03 15:59:06
      - data/can/convert/vol2.asc                                                           # 日期行15:59:16
      - data/can/convert/vol3.asc                                                           # 日期行15:59:26
signals:                                                                                    # 把输入字段定义为有名称、类型、单位和有效期的分析信号
  - name: counter                                                                           # 计数：报文0x100的第0字节，每2秒一帧
    valid_for: 3s                                                                           # 一帧的值最多沿用3秒；帧间隔2秒，两帧之间不会过期
    field:                                                                                  # 指定来源中的原始字段；CAN填写通道、报文ID和取值位置
      channel: 1                                                                            # 选择信号所在的CAN通道；从日志通道记录取得
      frame_id: '0x100'                                                                     # 选择包含信号的报文ID
      bits:                                                                                 # 不查DBC，直接按字节和位从报文取值；与signal二选一
        byte: 0                                                                             # 按字节写位置：从第几个字节开始；第一个字节是0
rules:                                                                                      # 列出识别活动或瞬间变化的规则；每项产生有独立ID的事件
  - name: counting                                                                          # 对照：只看计数，不写时间
    rule_type: condition_duration                                                           # 条件成立期间为一次活动
    condition: counter >= 18                                                                # 计数不小于18；15:59:10那一帧起成立
  - name: from_13                                                                           # 15:59:13以后
    rule_type: condition_duration                                                           # 条件成立期间为一次活动
    condition: counter >= 18 and time >= "2026-07-03 15:59:13"                              # 再加上：记录的时间不早于15:59:13
  - name: before_21                                                                         # 15:59:21以前
    rule_type: condition_duration                                                           # 条件成立期间为一次活动
    condition: counter >= 18 and time < "2026-07-03 15:59:21"                               # 再加上：记录的时间早于15:59:21
  - name: elapsed_15_to_vol3                                                                # 记录开始15秒以后、第三卷第4秒以前
    rule_type: condition_duration                                                           # 条件成立期间为一次活动
    condition: counter >= 18 and elapsed >= 15 and time < "vol3.asc@4"                      # elapsed从首卷日期行算起；vol3.asc@4是第三卷报文自带的第4秒
  - name: outside_10_to_30                                                                  # 每天15:59:30以后或15:59:10以前
    rule_type: condition_duration                                                           # 条件成立期间为一次活动
    condition: counter >= 16 and (time_of_day >= "15:59:30" or time_of_day < "15:59:10")    # 跨零点的时段写成两段的“或”；每天都重复
execution:                                                                                  # 设置计算实现、资源上限和数据不全时的处理方式
  process_count: 4                                                                          # 最多4个文件工作进程；实际并行数不超过输入文件数
outputs:                                                                                    # 选择额外导出的数据及格式；默认结果表由运行入口提供
  event_report: true                                                                        # 另写一份事件报告：每个活动在哪个文件、钟表时间几点
```

五条规则对照着看：`counting`只看计数，其余四条在同一个计数条件上各加一种时间。计数不查DBC，直接取第0字节（写法见[没有DBC：直接按字节和位取值](signals.md#signal-bits)）。最后两行打开[事件报告](results.md#event-report)，它直接写出每个活动的钟表时间和所在分卷，不用自己换算。

### 运行

在[手册的examples目录](installation.md#find-examples)打开终端：

```powershell
chronaxis run time-conditions.yaml --output result-time
```

终端摘要（`<结果目录>`代表结果目录的绝对路径，`<时间后缀>`每次运行不同）：

```text
status         completed
output folder  <结果目录>
manifest       <结果目录>\run_manifest_<时间后缀>.json
tables         events 6 rows
result files   <结果目录>\event_results_<时间后缀>.csv
               <结果目录>\event_report_<时间后缀>.txt
outcome        counting: events found (1)
               from_13: events found (1)
               before_21: events found (1)
               elapsed_15_to_vol3: events found (1)
               outside_10_to_30: events found (2)
note           ASC relative time restarts at each volume's own date; the volumes were joined by the date of the first file: vol2.asc+10 s, vol3.asc+20 s
               from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis
               before_21: time < 2026-07-03 15:59:21 -> 15 s on the analysis time axis
               elapsed_15_to_vol3: elapsed >= 15 s -> 15 s on the analysis time axis
               elapsed_15_to_vol3: time < vol3.asc@4 -> 24 s on the analysis time axis
               outside_10_to_30: time_of_day >= 15:59:30 -> 24 s on the analysis time axis (once within the data)
               outside_10_to_30: time_of_day < 15:59:10 -> 4 s on the analysis time axis (once within the data)
               Rules with time conditions are checked again at each time written in them, so an activity starts and ends exactly at that time even without a frame there.
preview        first rows of each table: add --format json, or open the result files
```

`note`的第一行说明三卷怎样接上；中间几行是每个时间比较实际换算到的分析时间，例如`from_13: time >= 2026-07-03 15:59:13 -> 7 s on the analysis time axis`表示15:59:13是分析时间的第7秒；最后一行说明在这些时刻上会重新判断条件。

### 实际结果

[事件报告](examples/results/time-conditions-yaml/event_report.txt)的`Occurrences`一块（报告的其余部分与各列含义见[事件报告](results.md#event-report)）：

```text
Occurrences
no.  rule                start (s)  end (s)  duration (s)  status                            starts in  at (s)  clock                    ends in   at (s)  clock
1    before_21           4          15       11            ended                             vol1.asc   4       2026-07-03 15:59:10.000  vol2.asc  5       2026-07-03 15:59:21.000
2    counting            4          28       24            still active when the data ended  vol1.asc   4       2026-07-03 15:59:10.000  vol3.asc  8       2026-07-03 15:59:34.000
3    elapsed_15_to_vol3  15         24       9             ended                             vol2.asc   5       2026-07-03 15:59:21.000  vol3.asc  4       2026-07-03 15:59:30.000
4    from_13             7          28       21            still active when the data ended  vol1.asc   7       2026-07-03 15:59:13.000  vol3.asc  8       2026-07-03 15:59:34.000
5    outside_10_to_30    0          4        4             ended                             vol1.asc   0       2026-07-03 15:59:06.000  vol1.asc  4       2026-07-03 15:59:10.000
6    outside_10_to_30    24         28       4             still active when the data ended  vol3.asc   4       2026-07-03 15:59:30.000  vol3.asc  8       2026-07-03 15:59:34.000
```

[事件表](examples/results/time-conditions-yaml/event_results.csv)（`Start (s)`、`End (s)`是分析时间的秒数）：

```text
Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note,Duration (s),Start file,Start time in file (s)
1,before_21,4,4,15,ended,,11,vol1.asc,4
2,counting,4,4,28,still active when the data ended,missing,24,vol1.asc,4
3,elapsed_15_to_vol3,15,15,24,ended,,9,vol2.asc,5
4,from_13,7,7,28,still active when the data ended,missing,21,vol1.asc,7
5,outside_10_to_30,0,0,4,ended,,4,vol1.asc,0
6,outside_10_to_30,24,24,28,still active when the data ended,missing,4,vol3.asc,4
```

|规则|活动（记录的时刻）|为什么|
|---|---|---|
|`counting`|15:59:10～15:59:34，数据结束时仍在进行|计数从15:59:10那一帧起不小于18，之后只增不减。|
|`from_13`|15:59:13～15:59:34，数据结束时仍在进行|活动从写下的15:59:13开始，而不是等到下一帧15:59:14。|
|`before_21`|15:59:10～15:59:21，`ended`|15:59:21时间条件变假，活动就在这一刻结束。这一刻在15:59:20与15:59:22两帧之间，没有报文，但结束仍是已知的结束（`ended`），不是数据中断。|
|`elapsed_15_to_vol3`|15:59:21～15:59:30，`ended`|`elapsed`的零点是首卷日期行15:59:06，`elapsed >= 15`就是15:59:21；`vol3.asc@4`是第三卷报文自带的第4秒，即第三卷日期行15:59:26之后4秒，15:59:30。|
|`outside_10_to_30`|15:59:06～15:59:10，`ended`；15:59:30～15:59:34，数据结束时仍在进行|`time_of_day >= "15:59:30" or time_of_day < "15:59:10"`是“每天15:59:30到次日15:59:10”。跨零点的时段要写成两段的“或”，与“每天22点到次日6点”写成`time_of_day >= "22:00" or time_of_day < "06:00"`一样；本例数据只有28秒，得到头尾两段。|

数据结束时仍在进行（`still active when the data ended`）表示最后一帧时条件仍成立：结束时刻记的是最后一帧15:59:34，不是条件变假的时刻，事件表的`Note`为`missing`。

### 与其他设置一起用

- **持续门槛、等待和保持时长照旧，从写下的时刻算起。** 例如给`from_13`再写`minimum_duration: 3s`（和`duration_comparison: ">="`），活动仍从15:59:13开始，满3秒后在15:59:16确认。`debounce`的进入与退出等待、`hysteresis`的等待、`start_end`的`timeout`、`transition`的保持时长同样从这一刻算。
- **计算项按规则取活动时，只算时间以内的部分。** 计算项写`scope: {rule: from_13}`，积分、均值都只用15:59:13以后的数据。窗口按这些活动取片段，`pre`、`post`照常向两边延伸；配对引用这些规则时用的也是这些事件。
- **按固定间隔或DBC周期计时的规则**（[计算间隔](intervals.md)为`fixed`或`dbc`）：在写下的时刻补做的那一次判断不增加计时。“等够多久”仍只按驱动报文的个数乘以间隔累计；活动的开始和结束仍是实际记录的时刻，确认只发生在驱动报文上。例如本例的计数每2秒一帧，写`interval: {mode: fixed, value: 1s}`、`minimum_duration: 2.5s`、`duration_comparison: ">="`：`from_13`从15:59:13开始、累计0，之后每到一帧加1秒（15:59:14、16、18依次累计1、2、3秒），在15:59:18确认；`counting`从15:59:10开始，在15:59:16确认。
- **与`dataset.domain`分工**：`domain`截整个分析，条件里的时间只限定这一条规则，两者可以同时写；`elapsed`的零点不随`domain`移动。见[数据集与分析范围](dataset.md#domain-and-time-conditions)。

### 在哪里核对换算

- `chronaxis validate`、`chronaxis explain`不读日志，只列出每个时间比较的写法与含义，并注明`converted when the files are opened`（打开文件时换算；信号表与内存来源没有要打开的文件，写`converted when the run starts`），例如`time >= 2026-07-03 15:59:13 (recorded local time)`。
- `chronaxis run`之后，终端摘要的`note`、加`--format json`时的`time_condition_messages`、运行清单里的`time_condition_notes`，都写出每个比较换算到的分析时间。换算出的时刻在数据之前或之后时另外注明`(before the data starts)`或`(after the data ends)`；`time_of_day`写出写下的时刻在数据范围内每天出现的分析时间和次数，例如`-> 24 s on the analysis time axis (once within the data)`，几次时写`(3 times within the data)`，多于四次只写前四个并注明`(the first 4 times within the data)`；一次也没有写`does not occur within the data`，比较恒成立写`true all day, so it limits nothing`，恒不成立写`never true`。见[运行结束摘要](cli.md#run-summary)与[运行清单里有什么](results.md#run-manifest)。

### 使用限制

- 时间比较只能与常量比较、只能用`and`、`or`、`not`组合，不能写在派生量和计算项里，详见[条件里的时间](expressions.md#time-conditions)。
- 信号表与内存来源要是绝对时间（`time.time_type: absolute`）才能写`time`、`time_of_day`，相对时间的只能写`elapsed`；时区的规则见[各种来源能写哪几种](expressions.md#time-conditions)。条件里的信号来自几个来源，或条件里只有时间而配置有几个来源时，要写[`time_source`](#rule-time-source)。
- `time`、`time_of_day`按文件里记录的时间换算；记录仪时钟不准、日期行写错时，换算出的时刻跟着不准。

## 配窗口和计算项

活动规则用`anchor="activity"`，点规则用`anchor="point"`。`transition`规则两个保持时长都不写时是点规则，写了任意一个就是活动规则。例如报警前后各取2秒：

应用位置：以[teaching-base.yaml](examples/teaching-base.yaml)为基础，在文件根级加入或替换`windows, calculations`，代码已包含父键。存在同名列表时按本例替换该列表，不把父键再嵌入列表项。 依赖：保留上方 hysteresis 的 alarm 规则，再加入本块 windows 和 calculations。

```yaml
windows:                           # 围绕已定义规则的事件选取时间片段，供计算或导出使用
  - name: context                  # 计算或导出引用的窗口名称
    rule: alarm                    # 引用前面定义的事件规则
    pre: 2s                        # 设置起点之前保留多久上下文；0s表示不提前
    post: 2s                       # 设置结束点之后保留多久上下文；0s表示不延长
calculations:                      # 本例的统计结果
  - name: mean_temperature         # 结果表中的计算名称
    expr: temperature              # 使用已定义的信号或公式
    operation: time_weighted_mean  # 选择计算方法；本例按有效值持续时长加权求平均
    scope:                         # 选择计算范围；session整段会话，{rule: 名称}逐事件，{window: 名称}逐片段
      window: context              # 按指定窗口的每个片段分别计算；填写前面windows中的name
```

这段配置计算报警前2秒到解除后2秒的平均温度。若只想计算报警期间的平均温度，把 `scope` 改成 `{rule: alarm}`。日志没有覆盖的前后时间仍会标为缺失，不会自动补出温度值。

多次报警的窗口是否合并，见[窗口配置](windows.md#window-fields)。请求与响应的配对属于另一种分析，见[配对规则](sequences.md)。

底层类与函数参数见[stability](reference/chronaxis.core.stability.md)、[window_delta](reference/chronaxis.core.window_delta.md)、[规则解析](reference/chronaxis.planning.nodes.md)。
