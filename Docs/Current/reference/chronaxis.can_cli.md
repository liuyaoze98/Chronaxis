# `chronaxis.can_cli`

`chronaxis can`命令组（FRAME-CONVERT-01）：`convert`（报文文件转换）、`compare`（两份报文文件逐帧比对，CAN-TOOLS-02）
与`decode`（解码后的值导出为CSV，CAN-TOOLS-03）。

参数定义在add_can_commands里，由cli._parser调用；执行在run_can_cli里，由cli.main调用。
convert的规则见can_convert模块说明；这里只负责把命令行参数交给convert_can_files、打印结果与给出退出码。
退出码与`chronaxis run`相同：成功0；配置或参数错误2；读写文件失败或转换失败1；取消130（由cli.main处理）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`add_can_commands`](#api-add_can_commands)|在命令解析器里加`can`命令组。|
|[`with_command`](#api-with_command)|运行一个任务时包在外面：要写报告时让报告知道命令行参数（HTML-REPORT-01）。|
|[`run_can_cli`](#api-run_can_cli)|执行`chronaxis can`的子命令。|
|[`_run_compare`](#api-_run_compare)|执行`chronaxis can compare`（CAN-TOOLS-02）。|
|[`_run_decode`](#api-_run_decode)|执行`chronaxis can decode`（CAN-TOOLS-03/B1）。|
|[`summary_text`](#api-summary_text)|转换结束时打印的文本（CAN-TOOLS-01/D2）。|

<a id="api-add_can_commands"></a>
## `add_can_commands`

在命令解析器里加`can`命令组。

```python
add_can_commands(commands: 'argparse._SubParsersAction') -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`commands`|argparse._SubParsersAction|是|无|位置或关键字。顶层子命令集合。|

### 返回说明

None。

### 异常说明

无（参数错误在解析时由argparse报出）。

返回类型：None。

源码：[`src/chronaxis/can_cli.py:179`](../../../src/chronaxis/can_cli.py#L179)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-with_command"></a>
## `with_command`

运行一个任务时包在外面：要写报告时让报告知道命令行参数（HTML-REPORT-01）。

```python
with_command(given: 'list | None', report: bool, config: 'str | None'=None) -> 'AbstractContextManager'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`given`|list &#124; None|是|无|位置或关键字。命令行原来的参数；不知道时为None。|
|`report`|bool|是|无|位置或关键字。这次写不写报告；不写时不加载报告的代码。|
|`config`|str &#124; None|否|None|位置或关键字。配置文件，照用户的写法；写报告的代码自己知道配置文件时为None。|

### 返回说明

上下文管理器。

### 异常说明

无。

返回类型：AbstractContextManager。

源码：[`src/chronaxis/can_cli.py:266`](../../../src/chronaxis/can_cli.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-run_can_cli"></a>
## `run_can_cli`

执行`chronaxis can`的子命令。

```python
run_can_cli(arguments: 'argparse.Namespace', given: 'list | None'=None) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|argparse.Namespace|是|无|位置或关键字。解析后的参数（can_command为'convert'、'compare'或'decode'）；|
|`given`|list &#124; None|否|None|位置或关键字。命令行原来的参数，写进HTML报告；None时报告里不写命令行。|

### 返回说明

0成功；2为配置或参数错误；1为读写或转换失败（只删除本次自己的文件）。

### 异常说明

取消（KeyboardInterrupt）原样传出，由cli.main给出130；内存不足与程序内部错误原样传出，不伪装成普通失败。

### 副作用说明

在--output里写报文文件、HTML报告（--no-report时不写）与转换记录；成功时打印概况：默认为文本（写出的各文件与帧数、首末帧时间、转换记录、报告、文件衔接方式与说明），--json时为一行JSON（status、output、files、record、写了报告时的html_report、file_merge、可选file_merge_notes，以及details为转换记录的全部内容）。

返回类型：int。

源码：[`src/chronaxis/can_cli.py:281`](../../../src/chronaxis/can_cli.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run_compare"></a>
## `_run_compare`

执行`chronaxis can compare`（CAN-TOOLS-02）。

```python
_run_compare(arguments: 'argparse.Namespace', command: 'list | None'=None) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|argparse.Namespace|是|无|位置或关键字。解析后的参数；command (list &#124; None): 命令行原来的参数，写进HTML报告；None时不写。|
|`command`|list &#124; None|否|None|位置或关键字。command (list &#124; None): 命令行原来的参数，写进HTML报告|

### 返回说明

0为两边相同；3为有差异；2为配置或参数错误；1为读写或比对失败（只删除本次自己的文件）。

### 异常说明

取消与内存不足、程序内部错误原样传出（由cli.main处理）。

### 副作用说明

给了--output时写比对报告（文本与HTML各一份，--no-report时没有HTML）与要求的全部差异表；打印结论：默认为文本，--json时为一行JSON。

返回类型：int。

源码：[`src/chronaxis/can_cli.py:331`](../../../src/chronaxis/can_cli.py#L331)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run_decode"></a>
## `_run_decode`

执行`chronaxis can decode`（CAN-TOOLS-03/B1）。

```python
_run_decode(arguments: 'argparse.Namespace', command: 'list | None'=None) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|argparse.Namespace|是|无|位置或关键字。解析后的参数；command (list &#124; None): 命令行原来的参数，写进HTML报告；None时不写。|
|`command`|list &#124; None|否|None|位置或关键字。command (list &#124; None): 命令行原来的参数，写进HTML报告|

### 返回说明

0成功；2为配置或参数错误；1为读写或解码失败（只删除本次自己的文件）。

### 异常说明

取消与内存不足、程序内部错误原样传出（由cli.main处理）。

### 副作用说明

在--output里写数值表、<name>_signals.csv、HTML报告（--no-report时不写）与记录；打印概况：默认为文本，--json时为一行JSON（含记录的全部内容）。

返回类型：int。

源码：[`src/chronaxis/can_cli.py:363`](../../../src/chronaxis/can_cli.py#L363)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-summary_text"></a>
## `summary_text`

转换结束时打印的文本（CAN-TOOLS-01/D2）。

```python
summary_text(details: dict, record: 'Path', report: 'Path | None'=None) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`details`|dict|是|无|位置或关键字。ConvertResult.details；record (Path): 转换记录文件；report (Path &#124; None): HTML报告，没有写时为None，不显示这一行。|
|`record`|Path|是|无|位置或关键字。record (Path): 转换记录文件|
|`report`|Path &#124; None|否|None|位置或关键字。report (Path &#124; None): HTML报告，没有写时为None，不显示这一行。|

### 返回说明

多行文本，例如: converted      10 source files -> 1 BLF file output folder  C:/out通道1报文.blf  183,999 frames  2026-07-03 03:59:06.001 ~ 04:29:45.437 record         C:/out/conversion_record_20261215_211300_000000.txt html report    C:/out/conversion_report_20261215_211300_000000.html file order     merge_by_time (frames sorted by recorded time)

### 异常说明

无。每个输出文件一行：文件名、帧数、首末帧时间（同一天时终点只写时刻）；其余每行一项。

返回类型：str。

源码：[`src/chronaxis/can_cli.py:401`](../../../src/chronaxis/can_cli.py#L401)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-417"></a>
### 第417行匿名函数

```python
lambda count, word: f'{count} {word}' + ('' if count == 1 else 's')
```

|参数|含义|返回/异常|
|---|---|---|
|`count`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`word`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
