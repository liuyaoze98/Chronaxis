# `chronaxis.cli`

提供当前配置检查、分析发布、独立批量、高性能积分器、报文文件转换及指南/手册定位入口。

参数为命令行选项；按命令延迟导入实现，帮助只依赖标准库。
检查按需读取配置和DBC元数据，运行命令才扫描业务输入并发布结果。
结果目录可复用；完成清单最后写入，失败不报告正常完成。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`quoted_argument`](#api-quoted_argument)|找出命令行参数里带引号字符的一项（WIN-PATH-01），给出报错文字。|
|[`_parser`](#api-_parser)|定义已交付命令，未知命令和缺参数由argparse定位。|
|[`_run_inspect`](#api-_run_inspect)|执行chronaxis inspect：概览输入，写了--output时另写一份HTML报告（HTML-REPORT-01/D1）。|
|[`main`](#api-main)|执行共享CLI并给出固定退出码，完整事实保在报告和原异常中。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from pathlib import Path
```

</details>

<a id="api-quoted_argument"></a>
## `quoted_argument`

找出命令行参数里带引号字符的一项（WIN-PATH-01），给出报错文字。

```python
quoted_argument(arguments: 'list[str]', *, windows: bool=os.name == 'nt') -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|list[str]|是|无|位置或关键字。命令名之后的全部参数（与sys.argv[1:]相同）。|
|`windows`|bool|否|os.name == 'nt'|仅关键字。是否按Windows处理；省略时看当前系统。不是Windows时不检查（那里的文件名可以含引号， 也没有“结尾的反斜杠吞掉引号”的问题）。|

### 返回说明

报错文字（一行，含修改提示）；没有问题时为None。

### 异常说明

无。Windows的路径、报文名、时间段、ID等参数本来都不能含引号；参数里有引号只会是引号里以\结尾造成的，所以不分参数种类，只要有就报错。参数是“--选项=值”或跟在“--选项”后面时报出选项名，否则报出它是第几个参数。

返回类型：str &#124; None。

源码：[`src/chronaxis/cli.py:20`](../../../src/chronaxis/cli.py#L20)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_parser"></a>
## `_parser`

定义已交付命令，未知命令和缺参数由argparse定位。

```python
_parser() -> argparse.ArgumentParser
```

参数：无显式参数。


### 参数说明

无。

### 返回说明

ArgumentParser，不读取任何配置或来源。

### 异常说明

原参数构造错误传播；解析时的帮助/坏参数分别SystemExit(0/2)。

返回类型：argparse.ArgumentParser。

源码：[`src/chronaxis/cli.py:50`](../../../src/chronaxis/cli.py#L50)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_run_inspect"></a>
## `_run_inspect`

执行chronaxis inspect：概览输入，写了--output时另写一份HTML报告（HTML-REPORT-01/D1）。

```python
_run_inspect(arguments: argparse.Namespace, given: 'list[str]') -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arguments`|argparse.Namespace|是|无|位置或关键字。解析后的命令参数。|
|`given`|list[str]|是|无|位置或关键字。命令名之后的全部参数，写进报告的命令行。|

### 返回说明

0为全部文件读出，1为有文件读不出（其余文件照常概览，报告照写）。

### 异常说明

ValueError为--dbc写法不对；OSError为建不了文件夹或写不出报告；由main统一报错。

返回类型：int。

源码：[`src/chronaxis/cli.py:149`](../../../src/chronaxis/cli.py#L149)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-main"></a>
## `main`

执行共享CLI并给出固定退出码，完整事实保在报告和原异常中。

```python
main(argv=None) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`argv`|str &#124; None|否|None|位置或关键字。argv为参数字符串序列或None（使用进程参数）。|

### 返回说明

0成功、130取消；失败按入口/阶段返回1或2。普通文件失败为1，fast单会话准备失败（含文件错误）为2、运行失败为1；批量规则见手册CLI。

### 异常说明

argparse帮助/参数错误按标准抛SystemExit；MemoryError及内部编程错误不伪装配置错误。

### 副作用说明

静态命令只读计划；run分析后发布本次时间文件到可复用目录。

返回类型：int。

源码：[`src/chronaxis/cli.py:179`](../../../src/chronaxis/cli.py#L179)（行号对应 Chronaxis 0.7.0 源码）。
