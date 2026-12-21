# 连续满足条件后，对整个区间积分

本例完成一个明确任务：状态为`0x2`、电流`>=10A`，两个条件连续成立**超过60秒**后，对整个合格区间的`电流×电压`积分，单位为kWh。先筛选完整区间，再计算该区间的能量；最初60秒也计入。

这里使用随册合成ASC和DBC，不代表任何真实车辆的状态定义、电流方向或能量结果。配置只声明本次条件和积分需要的内容。

## 下载、安装和运行位置

保留以下相对目录，或复制整份`examples`目录：

| 文件 | 用途 |
|---|---|
| [conditional-energy.yaml](examples/conditional-energy.yaml) | 完整配置，可直接运行。|
| [part-1.asc](examples/data/can/conditional-energy/part-1.asc) | 第1卷，0～89秒。|
| [part-2.asc](examples/data/can/conditional-energy/part-2.asc) | 第2卷，90～123秒；延续上一卷的条件状态。|
| [signals.dbc](examples/data/can/conditional-energy/signals.dbc) | 合成报文0x100的状态、电流、电压及1000ms周期。|

本例对应 Chronaxis 0.6.0。先按[安装说明](installation.md)安装，推荐 `pip install "chronaxis==0.6.0"`；安装会自动带上本版声明的 CAN 依赖，不要另行更换 cantools 版本。然后进入[手册的 examples 目录](installation.md#find-examples)执行：

```powershell
chronaxis validate conditional-energy.yaml --format json
chronaxis explain conditional-energy.yaml --format json
chronaxis run conditional-energy.yaml --output result-conditional-energy
```

虚拟环境未激活时，把 `chronaxis` 换成虚拟环境中的完整路径，见[安装页](installation.md#run-without-activation)。

命令里的配置和输出路径相对**命令运行目录**。配置内部的ASC和DBC路径相对**配置文件所在目录**，因此不必把工作目录切换到数据目录。输出目录可重复使用；每次结果文件自动带时间后缀，旧结果保留。

两卷在同一个来源的`paths`中，`execution.process_count: 4`允许并行读取，两个文件实际最多使用2个读取工作进程。主进程按所列顺序接续数据，信号保持和条件计时跨卷延续，因此90秒的文件边界不会重置已经开始的条件。不同试验的文件则应使用[独立批量任务](batch.md)。

## 完整配置与可省略内容

下方是可下载配置的完整内容。`sources`、`signals`、`rules`、`calculations`、`execution`是并列的根级字段；短横线表示列表项，缩进表示父子关系。例如`scope`下缩进的`rule`写在同一个计算项内，不是一个名为`scope.rule`的字面键。基础语法见[配置写法](configuration-language.md)。

```yaml
# 合成教学示例：两个条件连续超过60秒，再对整个合格区间积分。
config_version: 4                                   # 当前配置结构版本
dataset:                                            # 本次分析
  name: conditional_energy                          # 结果使用这个任务名称
sources:                                            # 两卷连续文件组成一个来源
  - paths:                                          # 按下面的先后顺序读取，跨文件保持状态
      - data/can/conditional-energy/part-1.asc      # 0～89秒
      - data/can/conditional-energy/part-2.asc      # 90～123秒
    dbc_by_channel:                                 # 用户通道从1开始；内部编号自动匹配
      '1': data/can/conditional-energy/signals.dbc  # 相对本配置文件的位置
signals:                                            # 唯一来源和通道可省略；类型、单位和周期由DBC取得
  - name: state                                     # 用整数状态直接比较，无需映射成布尔或枚举
    field:                                          # DBC中的报文与信号
      frame_id: '0x100'                             # 十六进制报文ID
      signal: State                                 # DBC中的状态信号
  - name: current                                   # 电流，DBC单位A
    field:                                          # 与状态在同一报文中
      frame_id: '0x100'                             # 相同ID
      signal: Current                               # DBC中的电流信号
  - name: voltage                                   # 电压，DBC单位V
    field:                                          # 与状态在同一报文中
      frame_id: '0x100'                             # 相同ID
      signal: Voltage                               # DBC中的电压信号
rules:                                              # 先找合格区间
  - name: eligible                                  # 积分通过这个名称选择区间
    rule_type: condition_duration                   # 要求条件连续成立
    condition: state == 0x2 and current >= 10       # 状态为2且电流至少10A
    minimum_duration: 60s                           # 持续时长门槛
    duration_comparison: ">"                        # 严格超过；恰好60秒不合格
    selection_origin: onset                         # 从条件首次成立处累计；积分需要从确认时刻开始时改为confirmed
calculations:                                       # 只请求所需的能量结果
  - name: energy_kwh                                # 结果表中的计算项名称
    operation: integral                             # 按实际时间积分
    expr: current * voltage                         # A×V得到W，乘时间后转为kWh
    scope:                                          # 选择整个合格事件区间
      rule: eligible                                # 选择eligible规则的活动，包含最初60秒
    unit: kWh                                       # 直接输出kWh，不在外部再换算
execution:                                          # 控制同一会话内的文件读取
  process_count: 4                                  # 最多4个工作进程；本例2个文件实际最多用2个
```

ASC/BLF格式自动识别；唯一来源及通道不用在每条信号中重复。通道号按日志中显示的填写，第一路就写1。DBC已经包含类型、单位和报文周期；本例省略`valid_for`，运行时使用1000ms的3倍，即3秒。这里的3秒是旧样本最多能沿用多久，积分仍按两条实际记录之间的时间计算，不能把3秒误当积分步长。

`execution.process_count`只让文件并行读取和解码，不把事件或积分按文件切开；取值见[执行设置](execution.md)，交叠文件按时间归并见[连续记录多进程](continuous-files.md)。

本例写了`selection_origin: onset`：从条件首次成立处开始积分。本例设了60秒门槛，规则又被计算的`scope.rule`引用，这一项必须写明，省略会在校验时报错（不设门槛的规则可以省略，见[持续条件规则](rules.md#duration-selection-origin)）；需要从持续确认的时刻开始积分时，把它改为`selection_origin: confirmed`，与`minimum_duration`同级。省略的是实际时间间隔模式和默认结果输出。`duration_comparison`必须明确填写：本例要求严格超过，选择`">"`；要求达到门槛则选择`">="`。省略会报告缺少字段。状态直接保留整数，表达式中的`0x2`等于十进制2，无需先配置bool或enum映射。更换真实数据时，报文ID、信号名和状态编码以实际DBC及设备定义为准。

## 输入发生了什么，为什么只有一条能量结果

电流始终是10A，电压始终是400V，每秒更新一次；状态变化如下：

| 时间范围（秒） | 状态 | 两个条件是否成立 | 是否输出能量 |
|---|---|---|---|
| [0,60) | 2 | 成立，连续60秒整 | 否，严格`>60s`不接受恰好60秒。|
| [60,61) | 0 | 不成立 | 否。|
| [61,122) | 2 | 成立，连续61秒；90秒处跨文件 | 是，对完整61秒积分。|
| [122,123) | 0 | 不成立 | 否。|

手算功率为10×400＝4000W，能量为4000×61＝244000J；1kWh＝3600000J，所以结果为 **0.06777777777777777kWh**。电流恰好10A仍满足`>=10`。如果改用充电预设的`current_min: 10`，预设采用`>10`，会得到不同结果；入口选择见[预设适用范围](presets.md#先判断充电预设是否符合目标)。

## 实际输出与解释

普通配置默认输出一张事件结果表[event_results.csv](examples/results/conditional-energy-yaml/event_results.csv)，起止时间和能量在同一行，没有额外的贡献明细或输入追溯。[状态摘要](examples/results/conditional-energy-yaml/result-summary.json)摘取真实运行清单的必要信息。

| Event no. | Start (s) | End (s) | Status | energy_kwh (kWh) | energy_kwh status | Statistics start (s) |
|---|---|---|---|---|---|---|
| 1 | 61 | 122 | ended | 0.06777777777777777 | complete | 61 |

表中只列出要看的列；完整文件另有`Rule`（规则）、`Note`（区间说明）和`energy_kwh note`（计算说明）三列，本例都为`eligible`或空。`ended`表示区间正常结束，`complete`表示能量计算完整。

只有61秒长的活动合格，60秒整的活动被排除；积分范围为[61,122)，包括最初的60秒。确认时刻是121.000000001秒，代表从61秒开始严格超过60秒的第一个整数纳秒时刻，它不改变积分起点。末列`Statistics start (s)`（统计开始）写明积分从61秒开始；改为`selection_origin: confirmed`后该列为121.000000001，能量变为0.00111111111kWh。本例只要整段积分，普通表不额外保存确认时刻；需要底层事件时可使用iter_events。

清单analysis_outcome.rules显示eligible找到1个事件且has_unknown为false；calculations.complete为1，表示一项计算完整，不是能量值。能量直接读取energy_kwh（kWh）列，无需再换单位。completed只代表任务及结果发布成功，是否完整仍看每项指标的状态。

不必再编写跨表关联脚本。如果需要在Python里读取这张表，可保存为show_energy.py：

```python
"""读取已发布的合格区间能量，不扫描ASC或重复计算。"""
import csv
import json
import sys
from pathlib import Path

# 一行已经包含本区间的实际起止、能量及状态。
manifest_path = Path(sys.argv[1])
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
path = next(manifest_path.parent / item["name"]
            for item in manifest["outputs"]
            if item["name"].startswith("event_results_"))
with path.open(encoding="utf-8-sig", newline="") as stream:
    for row in csv.DictReader(stream):
        print(row["Start (s)"], row["End (s)"],
              row["energy_kwh (kWh)"], "kWh", row["energy_kwh status"])
```

从本例工作目录执行`python show_energy.py "CLI摘要中的manifest路径"`，输出为61 122 0.06777777777777777 kWh complete。这里逐行读结果，不把全部区间装入内存。已有程序依赖原events.csv/calculations.csv时，显式选择outputs.tables: csv，详见[交换格式](results.md#为程序选择交换格式)。

## 换成自己的ASC或BLF

替换`paths`、DBC路径和三条信号的ID/名称，保留你要的比较符、持续时长及kWh。需要严格超过60秒就继续使用`>`；不能改为60.1秒，也不能为了跑通而修改日志时间。普通ASC分析会检查所需通道和报文的时间顺序，无关帧只在确有需要时参与来源范围；显式完整检查或原帧导出仍要求全量顺序。目标报文回退应报告原位置，不自动排序或清洗。

替换为自己的日志后，核对DBC中的信号位置、单位和电流方向，确认两卷文件属于同一次连续记录，并用一段已知起止时间的数据复核能量。独立核验也应保留同样的有效期、先后顺序和边界；自行排序后的脚本即使总量相同，也不能声称验证了全部这些规则。
