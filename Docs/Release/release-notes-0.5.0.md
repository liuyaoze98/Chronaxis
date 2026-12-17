# Chronaxis 0.5.0

[English](release-notes-0.5.0.en.md)

> 本文说明与 0.4.0 相比的变化：升级前要修改的配置和读取结果的脚本、不改配置也可能不同的结果、新功能、修正、性能实测、已知问题、平台与依赖范围，以及安装方法。

本版新增报文文件转换命令 `chronaxis can convert`，可以转换格式、截取时间段、只保留部分报文，还能把按通道分开录制的文件合成一个；原始报文导出改为直接读写文件，十个真实记录文件（共 935 万帧）的导出、重采样和截取由以小时计缩短到十几秒至一分多钟；程序的提示、报错和结果文件全部改为英文；多个文件之间的接续方式改为三个含义明确的取值；支持 Python 3.14 和 3.15。按[版本规则](versioning.md)，0.x 阶段新增功能并包含不兼容的变化，版本升为 0.5.0。分析配置继续使用整数 `config_version: 4`，但有几处配置和读取结果的脚本需要修改，见下一节。

## 升级前请看

### 需要修改配置的变化

- **导出报文必须写输出文件名 `name`**：0.4.0 中写了 `outputs.can_frames` 的配置，在本版检查配置时会报错 `frame export needs name: the output file name without extension, for example name: charge_session`。在 `can_frames` 下加一行 `name`（不带扩展名）即可。导出的报文文件也不再固定叫 `frames.asc` 或 `frames.blf`，而是 `<name>.<格式>`；想保持原来的文件名，写 `name: frames`。按旧文件名查找导出文件的脚本需要相应修改。
- **`file_merge` 的取值改名**：多个文件在时间上怎样接续，改用下面三个取值。写了旧取值的配置会报错，并提示新的写法，例如 `file_merge: 'concatenate' was renamed to 'strict_validation'`。

  |0.4.0 的写法|本版的写法|含义|
  |---|---|---|
  |`concatenate`|`strict_validation`|按 `paths` 列出的先后读；后一个文件的开头早于前一个文件的结尾就报错|
  |`time_order`|`merge_by_time`|把全部报文按时间排序，时间本身不改；相邻文件交叠超过 1 秒时写一条警告|
  |`auto`（原来的默认值）|已删除，删掉这一行|不写 `file_merge` 时按 `merge_by_time` 处理，细则见[文件的时间如何接续](../Current/continuous-files.md)|
  |没有|`move_to_follow`（新增）|把后一个文件整体平移，使它的第一帧排在前一个文件最后一帧之后 1 微秒，逐个文件累计|

- **多个来源联合分析、独立批量任务和 `reader.decode_scope: all` 需要写明 `file_merge`**：这三种情况下，只要某个来源有两个以上文件而没写 `file_merge`，本版就报错（0.4.0 不交叠时按文件顺序接续）。写 `file_merge: strict_validation` 得到与 0.4.0 相同的接续方式，或者按需要写 `merge_by_time`、`move_to_follow`。

### 需要修改读取结果和终端输出的脚本

- **程序的输出全部改为英文**：结果文件名、表头、状态文字、终端摘要、报错和诊断都改为英文，不保留中文旧名。下表列出常用的对应关系，完整说明见[结果说明](../Current/results.md)：

  |内容|0.4.0|本版|
  |---|---|---|
  |结果文件名（实际文件名另带时间后缀）|`会话结果`、`事件结果`、`窗口结果`、`配对结果`、`选择结果`、`聚合结果`、`贡献明细`、`输入追溯`|`session_results`、`event_results`、`window_results`、`pair_results`、`selection_results`、`aggregation_results`、`contributions`、`input_trace`|
  |事件结果的表头|`区间,规则,开始时间（s）,确认时间（s）,结束时间（s）,区间状态,说明`|`Event no.,Rule,Start (s),Confirmed (s),End (s),Status,Note`|
  |每项计算的三列|`energy（J）,energy：状态,energy：说明`|`energy (J),energy status,energy note`|
  |fast 的结果表头|`计算项,结果,单位,状态,说明`|`Calculation,Result,Unit,Status,Note`|
  |结果状态|`完整`、`部分有效`、`无法确定`|`complete`、`partial`、`indeterminate`|
  |说明文字举例|`仅统计有效部分（有效覆盖50.00%）；数据过期；数值超出允许范围`|`only the valid part counted (valid coverage 50.00%); expired; out of range`|
  |检查配置通过时|`静态检查通过：当前声明有可用执行路径。`|`Static check passed: the configuration can run as written.`|

  不变的部分：运行清单的键名和数值、显式选择的交换格式（`csv`、`jsonl`）中的字段名不变；导出为原始报文 CSV 时仍是中文表头、GBK 编码，以便其他软件读取；信号、规则和文件等由用户起的名字照原样输出。按中文文件名、表头、状态文字或报错文字处理结果的脚本，需要按上表修改。
- **`run`、`fast run`、`fast batch` 和 `batch run` 默认打印文字摘要**：0.4.0 中 `run` 结束时直接打印一行 JSON。本版默认打印便于阅读的文字摘要；程序需要读取 JSON 时，加上 `--format json`，JSON 中的键名不变。`inspect` 的文字输出格式也有变化，程序读取时同样使用 `--format json`。

### 不改配置，结果也可能不同

- **不写 `file_merge` 时**：纯 BLF 文件之间交叠超过 1 秒，0.4.0 报错，本版按时间排序并写一条英文警告；其余情况与 0.4.0 的 `auto` 相同。
- **把 ASC 导出为 ASC 时保留源文件的原行**：只改每行开头的时间，十六进制的大小写、列的对齐和 `Length`、`BitCount` 等统计字段都保留，文件头取第一个源文件的文件头，所以导出文件与源文件大小相当。BLF 导出为 BLF 时保留原来的报文对象类型。BLF 来源写出的时间直接取文件里的整数纳秒，与 0.4.0 相差不到 1 微秒，导出清单中的 `time_precision` 写为 `integer_ns`。从 BLF 导出为 ASC 时仍按程序生成的格式书写。
- **按窗口导出的文件**：改为全部读取结束后才写出（0.4.0 在每个片段确定后就写出）。
- **导出时源文件会被读两遍**：一遍用于分析，一遍用于写出报文，运行期间不要修改源文件。
- **只导出、不分析时**，导出范围以外的 ASC 坏行或时间回退不再报错，因为程序只读取范围附近的部分。
- **整个会话的重采样导出会写出会话的最后一帧**（0.4.0 漏掉这一帧）。BLF 来源的重采样导出中，同一时刻的原有报文与生成的报文先后顺序可能与 0.4.0 相反，时刻和内容相同。
- **打开 `diagnostics.integrity` 或 `diagnostics.trace` 并导出 ASC 来源的报文时**：输入追溯中的原记录序号（列名 `Record no.`）和运行清单中的输入摘要，与只分析时一致，因而与 0.4.0 带导出时不同；只导出、不分析又打开 `integrity` 时，运行清单不再包含输入诊断。
- **原始报文 CSV 来源没有日期、又要导出为 BLF 但没写 `capture_date` 时**：0.4.0 要读完全部文件才在运行中报错，本版在 `validate` 检查配置时就报错。
- **经典 CAN 帧的数据长度码（DLC）为 9 至 15 的数据**：0.4.0 中 `inspect` 能读，分析却报 `The payload length of the chosen DBC message does not match`；本版按 CAN 标准把这类帧当作 8 字节，可以正常分析。

## 新功能

- **报文文件转换命令 `chronaxis can convert`**（[报文文件转换](../Current/frame-convert.md)）：不需要写分析配置，也不需要 DBC。
  - 输入可以是文件、目录或通配符，ASC 和 BLF 可以混用；也可以给一个转换配置文件（YAML 或 JSON）。
  - `--output` 指定结果目录（不覆盖已有文件），`--name` 指定输出文件名（不带扩展名，可用 `{source}` 等占位符）；`--format asc|blf|csv` 指定格式，全部是 ASC 时默认写 ASC、全部是 BLF 时默认写 BLF，两种混用时必须写明。
  - 默认每个源文件写出一个文件，各文件共用一个日期行、时间前后接续，在 CANoe 中一起加载时不会叠在一起；加 `--merge` 合成一个文件。
  - `--range [名字=]开始~结束` 截取时间段，可以重复写多段；时间可以写日期时间、只写时刻、数字时间戳，或 `文件名@秒数`，`~` 的一端可以留空。
  - `--id`、`--exclude-id`、`--channel` 只保留部分报文；`--file-merge` 指定文件的接续方式；`--process-count` 指定进程数；`--json` 打印一行 JSON。
  - 每次转换写一份文字转换记录 `conversion_record_<时间>.txt`。
  - Python 中可调用 `chronaxis.convert_can_files(...)`，返回 `ConvertResult`。
- **把按通道分开录制的文件合成一个**：转换命令新增 `--channel-map 文件=通道`（或 `文件:原通道=新通道`）为某个文件的报文改通道号，`--time-shift 文件=时间`（例如 `B.blf=-0.35s`）整体挪动某个文件的时间；转换配置中也可以在 `paths` 的文件项里写 `channel_map` 和 `time_shift`。转换结束时按通道判断文件之间的交叠：通道不同写说明，通道相同写警告并建议改通道号。`inspect` 能认出两份同时录制的文件，列出各自的通道和两边都有的报文编号（ID）。
- **导出为原始报文 CSV**：`outputs.can_frames.format` 新增 `csv`，ASC、BLF、原始报文 CSV 三种来源都可以写出。格式为 GBK 编码，表头为 `序号,通道,传输方向,时间戳,ID,帧格式,帧类型,长度,数据,`，时间戳写成“时:分:秒.毫秒.微秒”。只写经典数据帧和远程帧，遇到错误帧或 CAN FD 帧时报错；不能与重采样同时使用。
- **按报文编号或通道筛选导出**：`outputs.can_frames.filter` 可写 `ids`、`exclude_ids`、`channels`，至少写一项；编号可以写 `485`、`"0x1E5"` 或范围 `"0x100-0x1FF"`，先按 `ids` 选取，再按 `exclude_ids` 去掉。筛选只影响写出的报文，不影响计算；重采样要重建的报文被筛掉时报错。
- **按源文件分开写出**：`outputs.can_frames.split: true` 让每个源文件写出一个文件（默认仍为 `false`，合成一个文件）；范围内没有报文的源文件不写空文件，导出清单另记每个文件对应的源文件和报文数。这样写出的 ASC 和 BLF 已在 CANoe 中确认可以一起加载。
- **只导出报文时可以不写 DBC**：`dbc_by_channel` 改为只在解码信号时必须填写；原始报文 CSV 来源省略 DBC 时需要映射通道列。
- **分卷平移接续 `file_merge: move_to_follow`**：见上一节的表格。有四种情况会写警告：文件开头的时间带小数秒、平移量为负（文件之间的空档被合拢）、平移超过 1 秒、文件没有日期。各文件的平移量写进运行清单的 `file_merge_notes`、转换记录和终端摘要。
- **`inspect` 给出更多信息**：输入可以是目录或通配符；每个文件新增记录的起止日期时间、各类报文的数量（数据帧、CAN FD 帧、远程帧、错误帧、扩展帧）和各通道的报文数；多个文件时新增 `Volumes` 一节，列出相邻两个文件交叠或空档多少秒、运行时会怎样接续，以及按 `move_to_follow` 各文件需要平移多少。
- **带取值表的信号可以重采样**：取值表里只有无效码和数字说明（例如电压 `16383 "Invalid"`）的信号可以放进 `continuous`；取值表里有状态名称的信号仍然报错，并列出是哪几项文字。无效码不参与插值：相邻报文落在无效码上、恰在网格点上的报文是无效码、或插值结果换算后落在无效码上时，这个网格点不生成报文，计入 `skipped_grid_points`，原因写为 `invalid_result`。
- **支持 Python 3.14 和 3.15**：安装要求改为 Python `>=3.12,<3.16`；NumPy 的下限按 Python 版本区分，见下文“平台与依赖范围”。

## 修正

- **经典 CAN 帧的数据长度码（DLC）为 9 至 15 时可以分析**：CANoe 从某些 BLF 导出的 ASC 中有 `d E` 后跟 8 个数据字节这样的行。0.4.0 读取时接受这类帧，但分析前的长度检查要求数据长度码等于字节数，于是除了“BLF 加 `legacy` 解码政策”以外都报错。本版在分析、`fast` 和按 DBC 重建报文的导出中，都按 CAN 标准把这类帧当作 8 字节处理；数据长度码在 9 至 15 之间但数据不是 8 字节时仍然报错。
- **纯 BLF、按时间排序、读取进程为 1 时可以重采样导出**：0.4.0 中这种组合会报错。
- **整个会话的重采样导出不再漏掉最后一帧。**
- **原始报文 CSV 来源缺少 `capture_date` 时提前报错**：见上一节。
- **Python 3.14 起关闭文件的问题**：Python 3.14 起，带缓冲的文件在底层文件关闭失败后，再次关闭时不会真正关上。程序在关闭临时文件时恰好被取消或遇到系统报错，重试后会留下打开的文件，在 Windows 上可能导致临时目录删不掉。本版改为关闭后再确认底层文件已关上，Python 3.12 至 3.15 的行为一致；正常运行的结果不受影响。
- **手册更正**：重采样的 `unknown_policy` 只处理 DBC 中没有定义的报文，原说明有误。

## 性能：原始报文导出改为直接读写文件

0.4.0 导出原始报文时，先把每一帧逐条暂存，分析结束后再逐条取出写成文件；重采样、截取和原始报文 CSV 来源的分析也是逐条处理。十个真实记录文件逐条处理需要以小时计：在本版开发过程中实测，0.4.0 时的程序把十个 ASC 分析并导出为 BLF 用了约 2 小时 54 分（当时机器上同时有其他任务，数值偏大）。本版在分析结束后直接读取源文件，按导出范围选出报文、改写时间，成批写出；ASC 来源只读取导出范围附近的部分，数据量较大时用多个进程切分读取；原始报文 CSV 来源改为整批读取。导出不再拖慢分析：分析部分按去掉导出的计划运行，整批处理和多进程照常可用。

### 实测

数据为同一次会话的十个真实记录文件（共 9,355,304 帧）：BLF 为原始记录，ASC 是用 CANoe 10.0.1 从这些 BLF 导出的，原始报文 CSV 是把这些 ASC 按时间合并后、每一百万帧写成一个文件得到的（GBK 编码，列与真实设备导出的表相同）。机器为 Intel Core i5-9400F（6 核）、15.9 GB 内存、Windows 10，Python 3.12.10、NumPy 2.5.4。每项计整条命令从启动到结束的时间，在 0.5.0 候选代码上各跑一轮，读取进程数 BLF 和 ASC 为 4、原始报文 CSV 为 1，内存预算为默认的 1 GiB。

|场景|0.5.0 耗时|
|---|---|
|十个 BLF 只分析（5 项计算，作为参照）|20.5 秒|
|十个 BLF 只导出为 BLF|8.6 秒|
|十个 ASC 只导出为 ASC|18.7 秒|
|十个 ASC 分析并导出为 BLF（0.4.0 时约 2 小时 54 分）|72.6 秒（1 分 13 秒）|
|十个 BLF 重采样导出为 BLF（一个报文，100 毫秒网格）|14.9 秒|
|十个原始报文 CSV 只分析（改动前、读取代码与 0.4.0 相同的程序实测 545 秒）|27.6 秒|
|用 `chronaxis can convert` 把十个 BLF 合成一个 BLF|8.5 秒|

表中两处旧数字是在本版开发过程中，用改动前的程序在同一批文件上实测的；其余场景 0.4.0 需要逐条处理，没有在十个文件上完整测量。各项每次只跑一轮，只用于说明量级，不作精确的快慢比较。

### 哪些导出仍走逐条处理

多数导出都改为直接读写文件。少数情况仍逐条处理，速度与 0.4.0 相近，例如多个来源、被导出的来源不参与计算且没写 `dataset.domain` 的计划，具体列表见[直接导出与逐帧导出](../Current/can-exports.md#export-path)。

## 文档与 AI 指南

- 新增[报文文件转换](../Current/frame-convert.md)一章；[文件的时间如何接续](../Current/continuous-files.md)改写为三个取值，附时间轴示意图；导出、结果、命令行、安装等章节同步上述变化，中英文一致。
- 手册和随包 AI 指南中的程序输出、结果表和报错，全部按实际运行改为英文。
- README 的 AI 工具声明补充：本项目使用 Codex 和 Claude（Claude Code）完成开发。

## 已知问题

- 以下计划仍走逐条处理，速度与 0.4.0 相近：多个来源联合分析、逐样本输出信号表、`diagnostics.trace` 和 `diagnostics.integrity` 本身、`message_calculations`、变换（`transforms`），以及表达式中含 `where`、宿主函数或 `code()` 的计划；少数导出仍走逐条处理，见上一节。
- 信号另做了单位换算（`scale` 或 `offset` 不是默认值）时，不能用状态文字比较。
- `dbc_invalid` 只能逐个信号写，没有来源级的默认开关。
- 英文公开 API 页中有 15 行返回类型的句末用了中文句号，另有 16 页缺少中文页中有的返回类型行。
- 直接导出写出的合成文件没有逐一在 CANoe 中打开核对；按源文件分开写出的 ASC 和 BLF 已经确认。
- `inspect` 读取十个文件约需 270 秒，本版没有提速。
- Python 3.14 和 3.15 只在 Windows 上测试过；Python 3.13 本版没有重新测试；Linux 没有测试。

## 平台与依赖范围

Python 为 `>=3.12,<3.16`（0.4.0 为 `<3.14`）。NumPy 在 Python 3.12 为 `>=1.26.3,<2.6`，在 Python 3.13 为 `>=2.1,<2.6`，在 Python 3.14 为 `>=2.3.2,<2.6`，在 Python 3.15 为 `>=2.5.2,<2.6`。其余与 0.4.0 相同：python-can 为 `==4.6.1`，cantools 为 `>=39.4.3,<46`，jsonschema 为 `>=4.25.1,<4.27`。其他依赖见[安装说明](../Current/installation.md)；精确的依赖环境快照只有 Python 3.12 和 3.13 两个版本，见[约束文件说明](../../requirements/README.md)。Python 3.14 和 3.15 在 Windows 上分别按各依赖允许范围的最低和最高版本测试过。

## 安装本版

在新环境中从 PyPI 安装本版，并核对自己的任务（下面以 Python 3.12 为例，3.13 至 3.15 把 `-3.12` 换成对应版本）：

```powershell
py -3.12 -m venv .venv-050
.\.venv-050\Scripts\python.exe -m pip install "chronaxis==0.5.0"
.\.venv-050\Scripts\python.exe -m pip check
.\.venv-050\Scripts\python.exe -m chronaxis guide
.\.venv-050\Scripts\python.exe -m chronaxis manual
```

升级后先对自己的配置运行 `python -m chronaxis validate 配置文件`：给报文导出加上 `name`，按报错提示改写 `file_merge` 的取值；再按上文修改读取结果文件和终端输出的脚本（需要 JSON 时加 `--format json`），然后运行分析。

维护者：liuyaoze，work@liuyaoze.com。
