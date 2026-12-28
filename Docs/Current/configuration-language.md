# 配置文件语法

分析配置推荐保存为 UTF-8 的 `.yaml` 或 `.yml` 文件。先从[快速开始](quickstart.md)下载完整的 [analysis.yaml](examples/analysis.yaml)，再修改需要的部分。下面说明怎样读懂它的层级；JSON 使用同一套字段，表示方法不同。

<a id="先认识字段映射和列表"></a>

## 先认识字段、映射和列表

| 用语 | 在配置里是什么意思 |
|---|---|
| 字段（键）和值 | `name: energy` 中，`name` 是字段名，`energy` 是它的值。冒号后留一个空格。 |
| 映射，也叫对象 | 一组“字段名: 值”。例如 `dataset` 下面的 `name`、`domain` 属于同一个映射。 |
| 父字段和子字段 | `domain` 放在 `dataset` 下面，就是它的子字段；`start`、`end` 再放在 `domain` 下面。 |
| 根级 | 文件最外层，字段前不缩进。`config_version`、`dataset`、`sources` 等都在根级。 |
| 列表，也叫数组 | 按顺序排列的多项内容。`signals` 是信号列表，每个 `-` 开始一项；一项中可以再放映射。 |

本手册每深入一层缩进 **2 个空格**。同一层对齐，用空格，不要使用 Tab 制表符。`#` 后面是说明文字，不参与计算。编辑器可以开启“显示空白字符”，并把 Tab 键设为插入空格。

<a id="field-paths"></a>

## 点号路径怎样变成实际配置

字段表中的 `dataset.domain.start` 是**查阅位置**，意思是“`dataset` 里面的 `domain` 里面的 `start`”。它不是需要原样填写的字段名。实际文件依靠缩进表达这三层关系。

要把现有 `analysis.yaml` 改为只分析 2–5 秒，找到原来的 `dataset:`，用下面整段替换；其他根级内容保留。不要在文件末尾再追加第二个 `dataset:`。

```yaml
dataset:        # 设置本次分析名称及可选的对象、会话和时间范围
  name: energy  # 命名本次分析数据集；名称写入结果身份字段
  domain:       # 限定本次分析请求的起止时间；应与来源采用相同时间基准
    start: 2s   # 设置分析起点，包含该时刻；按希望分析的范围填写
    end: 5s     # 设置分析终点；连续时长不包含该端点，按希望分析的范围填写
```

这里 `name` 和 `domain` 都属于 `dataset`，所以缩进相同；`start` 和 `end` 属于 `domain`，再多缩进 2 个空格。只写 `start: 2s` 到文件根级，或写成 `dataset.domain.start: 2s`，都会因字段位置错误被拒绝。

下面是**同一段配置的等价内联写法**，用于认识花括号；初次编辑优先使用上面的多行写法。两种写法选一种替换原段，不要同时粘贴。

```yaml
dataset:                        # 设置本次分析名称及可选的对象、会话和时间范围
  name: energy                  # 命名本次分析数据集；名称写入结果身份字段
  domain: {start: 2s, end: 5s}  # start：起点；end：终点（不含）；与上面的多行写法等价
```

`{}` 把一个映射写在一行，字段之间用逗号分开；它没有改变层级。这个范围在随手册提供的 ASC 数据上得到 22J，计算过程见[分析范围示例](dataset.md#只分析2到5秒)。

## 列表中的每一项怎样写

以现有 `analysis.yaml` 为基础，用下段替换整个 `calculations:` 段。这会保留能量和样本均值两项计算；`power` 已在该文件的 `signals` 中声明。

```yaml
calculations:               # 列出希望获得的统计或积分结果，每项独立选择范围和算法
  - name: energy            # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: integral     # 选择计算方法；本例将有效数值乘持续时间后累计，例如功率乘秒得到能量
    expr: power             # 指定参与计算的数值或信号表达式；引用前面已定义的信号
  - name: sample_average    # 为这项计算结果取唯一名称；结果表用它区分计算项
    operation: sample_mean  # 选择计算方法；本例对范围内有效真实样本等权求平均，每个样本计一次
    expr: power             # 指定参与计算的数值或信号表达式；引用前面已定义的信号
```

每个 `-` 开始一个计算项。项内的 `name`、`operation`、`expr` 对齐；`operation` 前不能再加 `-`，否则会被理解成另一个列表项。

字段表中的 `sources[]` 表示“来源列表中的每一项”，`sources[0]` 表示第一项（编号从 0 开始）；这些方括号也属于查阅路径，不是实际字段名。例如 `sources[].time.unit` 是每个来源下面 `time` 的 `unit`。另一方面，写在值的位置的 `[power]` 是 YAML 的单行列表，与换行后写 `- power` 等价。

## 值、引号与表达式

`true`、`false` 是布尔值；`yes`、`no` 是字符串。`0` 是数字，`0s` 是带单位的时间文本，`null` 是空值。省略字段、填写 `null`、空列表和 `0` 的含义不同，不能互相替换。

包含“冒号后接空格”、以特殊字符开头或需要保留数字文本时，加引号。例如 DBC 通道键 `'1'`、单位 `'1'`。日期和 `500ms`、`2s` 这样的时长保留为文本；具体字段接受哪种值，仍由字段规则决定。

表达式另有语法。例如 `condition: enabled == True` 中，整段 `enabled == True` 是表达式文本，`True` 是表达式中的布尔文字。它与 YAML 本身的 `true` 分开解释。表达式不会执行任意 Python 代码，支持内容见[表达式](expressions.md)。

<a id="windows-paths"></a>
## 路径的写法

配置里的文件与目录路径（来源的`paths`、`path`、`dbc_by_channel`，`imports`，批量配置的`plan`、`template`）可以照常写Windows路径，但要注意引号：

| 写法 | 例子 | 能不能用 |
|---|---|---|
| 不加引号 | `paths: C:\Users\liuya\Desktop\can_1.asc` | 能用（推荐） |
| 单引号 | `paths: 'C:\Users\liuya\Desktop\can_1.asc'` | 能用（推荐；路径里有` #`或以特殊字符开头时用它） |
| 正斜杠 | `paths: C:/Users/liuya/Desktop/can_1.asc` | 能用 |
| 双引号，每个`\`写成`\\` | `paths: "C:\\Users\\liuya\\Desktop\\can_1.asc"` | 能用 |
| 双引号，`\`只写一个 | `paths: "C:\Users\liuya\Desktop\can_1.asc"` | **不能用** |

YAML的双引号里，`\`开头的是转义：`\n`是换行、`\t`是制表符、`\U`后面要跟8位十六进制数。所以双引号里照抄Windows路径时：

- 大多数情况报语法错误，例如`"C:\Users\..."`报`expected escape sequence of 8 hexdecimal numbers`，`"C:\Chronaxis-Work\..."`报`found unknown escape character 'C'`；提示一行会写明改法。
- 碰巧都是合法转义时不报语法错误，但路径被悄悄改了：`"data\new\tdata.asc"`里的`\n`、`\t`变成换行和制表符。程序检查配置时会报`the path contains control characters (line break, tab)`，并写出路径被读成了什么。

不加引号时注意：` #`（空格后跟`#`）会被当作注释的开始，`C:\试验 #1\can_1.asc`只剩`C:\试验`；这种路径加单引号。

JSON配置里字符串都用双引号，`\`要写成`\\`，或改用`/`：`"paths": "C:\\Users\\liuya\\can_1.asc"`、`"paths": "C:/Users/liuya/can_1.asc"`。写成`"C:\Users\..."`时报`Invalid \escape`。

配置里的相对路径以**配置文件所在的目录**为准，与在哪个目录运行命令无关；命令行参数里的相对路径（例如`chronaxis run`的配置文件路径、`--output`）以**运行命令时的当前目录**为准。

命令行参数里的路径带空格时加双引号，**引号里不要以`\`结尾**：写`--output "C:\my out"`，不写`--output "C:\my out\"`。Windows把结尾的`\"`当作一个普通的引号字符，路径就多了一个引号，后面的参数也会被并进这个参数；程序发现参数里有引号时报`Argument error: --output has a quotation mark`，写明改法。

## 配置、API与Schema要分开读

| 看到的内容 | 应怎样使用 |
|---|---|
| 本手册的 YAML 配置块 | 按说明替换或加入 `analysis.yaml` 的对应段；保留父字段。 |
| 传给 `AnalysisPlan.from_dict(...)` 的 Python 字典 | 表达同一份公开配置；Python 使用引号、逗号、`True`、`False`、`None`，不能直接粘贴进 YAML。 |
| API 函数参数，例如 `work_dir` | 写在 Python 函数调用中，或使用对应 CLI 选项；不是自动成为配置文件字段。 |
| Schema 中的 `properties`、`required`、`oneOf` | 供编辑器和校验器描述允许的结构；不要把它们或 `$schema` 加到分析配置。 |

## 支持的YAML范围

“YAML 1.2 受限子集”指支持常用数据结构，但拒绝会产生歧义或执行额外操作的写法。

| 允许 | 不允许 |
|---|---|
| 单个文档、字符串键、映射与列表 | 重复键、非字符串键、多文档 |
| 字符串、有限数字、布尔值和空值 | NaN、Infinity 等非有限数字 |
| 注释、多行字符串 | 显式类型标签、锚点、别名、合并键 |
| 日期文本、带单位时长文本 | 自动环境变量替换或模板执行 |
| 不超过64层的嵌套 | 超出嵌套深度限制 |

若使用版本指令，只能声明 YAML 1.2。日期不会自动变成 Python 日期对象。数字键要写成加引号的字符串。

## 各种版本字段

| 字段与位置 | 当前填写值 | 作用 |
|---|---|---|
| 分析文件根级 `config_version` | 整数4 | 分析配置结构版本，不是软件版本或日志日期 |
| 批量文件根级 `batch_version` | 整数1 | 批量任务列表结构，与每项分析配置分开 |
| `presets[].version` | 默认字符串 `'1'`，通常省略 | 业务预设的角色与参数约定 |
| `sources[].reader.version`（ASC来源） | 默认 `auto`（按文件自动认CAN FD行的排列），通常省略 | 输入文本格式，不是分析配置版本；可选格式及区别见[ASC读取格式](text-inputs.md) |

公共定义文件只放允许导入的 `sources`、`signals`、`derived`，不填写 `config_version`，详见[公共定义](imports.md)。
