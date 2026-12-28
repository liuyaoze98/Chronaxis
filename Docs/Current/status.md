# 支持范围与限制

本手册对应 Chronaxis 0.7.0，分析配置必须使用整数 `config_version: 4`。本版支持单位自动换算、统计、滚动计算和变化率。按[安装说明](installation.md)安装（推荐从 PyPI 安装同版本）后运行示例；旧版用户请先阅读[升级说明](../Release/release-notes-0.7.0.md)。YAML 适合手写配置，JSON 适合程序交换。

| 能力 | 当前支持范围 |
|---|---|
| 输入 | 内存记录、已解码信号CSV、MDF 2～4里的测量信号、配DBC的BLF、ASC、MF4（MDF 4）、原始CAN CSV；文件数量、通道及格式限制见[来源指南](inputs.md)。 |
| 分析 | 表达式、持续条件、边沿、迟滞、去抖、起止活动、窗口变化、请求响应配对、事件窗口、统计与积分、逐消息累计；规则条件里可以写时间（某时刻以后、记录开始后多少秒、每天某段时刻），见[规则里的时间](rules.md#rule-time-conditions)。 |
| 版本 4 扩展 | 单位自动换算、分支表达式、查表、方差与分位数、结果聚合、滚动统计和变化率；分别见[表达式](expressions.md)、[统计](calculations.md)及[滚动计算](temporal-transforms.md)。 |
| 同帧累计 | fast run支持一个ASC/BLF来源的连续分卷，按配置并行读取、解码和求单帧贡献，主进程逐条累计；fast batch用于独立试验。见[高性能积分器](fast-energy.md)。 |
| 执行 | Python API与CLI，reference/numpy两种计算实现，独立批量任务、[同一会话多文件并行读取](continuous-files.md)，内存/暂存预算管理。 |
| 输出 | CSV或JSONL摘要、运行清单、默认另写的[HTML报告](html-report.md)（各类任务都有；分析报告带事件时间线和事件前后的信号曲线）、按需贡献/输入追溯、信号CSV、信号MF4与CAN报文（ASC、BLF、MF4、CSV）导出；原帧导出可按信号改写报文：值可以固定，也可以按取值表、取值文件、内置波形或别的信号随时间变化，可与原值相加、相乘，可只在规则的活动或窗口的片段里改，并校正计数器与校验码（8位校验码，sum_xor_ff、sum、xor、crc8四种算法），见[按信号改写报文](frame-edit.md)。 |
| 报文工具 | 不分析的`chronaxis can`命令：报文文件转换（ASC、BLF、MF4、CSV之间换格式，截取、筛选、合并、切小，并可[按信号改写报文](frame-edit.md)），见[报文文件转换](frame-convert.md)；逐帧比对，见[两份报文文件逐帧比对](frame-compare.md)；按DBC解码导出CSV，见[报文解码导出CSV](frame-decode.md)，或导出MF4，见[把报文解出来的值写成MF4](mdf-files.md#mdf-decode)。 |
| MDF、MF4核对情况 | 读写用自己写的文件和另写的一份逐字节读法核对过；还没有用其他测量软件或记录仪产生的文件核对。不支持的写法见[还不支持的](mdf-files.md)。 |
| 配置工具 | 模板生成、YAML/JSON转换、独立配置导出、单层公共定义、字段来源查询。 |
| 环境 | Python `>=3.12,<3.16`（3.14、3.15只在Windows上测试）；Windows，以及满足进程与文件系统能力要求的Linux。实际核验环境和未覆盖的平台组合见[安装说明](installation.md)。结果关闭后以统一时间后缀发布，不覆盖旧文件，完成清单最后发布；见[结果发布](results.md#result-publication)。 |

## 需要自行确认的条件

数据的时间同步依据、信号单位、方向、测量位置、有效期和业务阈值需要由使用者确认。

加载配置不读取业务报文；省略信号dtype、unit、period或枚举choices时，程序可按对应规则从DBC补齐；仍须提供报文frame_id和信号signal，通道仅在唯一时可省略。标准/扩展帧和CAN/FD标志可自动确定，候选不唯一时须补填。具体条件见[信号绑定](signals.md)与[来源](inputs.md)。读取DBC仍无法证明业务输入内容正确；合成示例可核对计算方法，不能证明真实设备的业务结果。

内存预算只覆盖受管理资源，不是整个Python进程的硬上限。多任务并行或NumPy实现不保证所有输入都加速，应基于实际任务测量。
