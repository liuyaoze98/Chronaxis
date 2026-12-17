# `chronaxis.results.frame_names`

报文输出文件的命名（FRAME-CONVERT-01）：核对用户给的名字，并把占位符换成每个文件自己的内容。

所有写出报文文件（ASC、BLF、报文CSV）的地方都必须由用户给名字（分析配置`outputs.can_frames.name`、
转换命令`--name`、Python函数`name=`），程序不再有默认文件名。名字不带扩展名，程序按导出格式加上；
写了扩展名时必须与导出格式一致。一次导出写出多个文件时，名字里用占位符让各文件名字不同：
    {source}  源文件名（不含扩展名），按源文件分开写出时每个文件填自己的源文件名；
    {range}   截取段的名字（转换命令）；
    {window}  窗口名，{n} 这个窗口的第几个片段（从1起）（分析配置按窗口导出）。
除占位符外不能写花括号。哪些占位符可用、哪些必须出现，由调用方按场景给出（见name_template）。
本模块只处理文字，不读写文件。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`name_template`](#api-name_template)|核对用户给的名字，返回去掉扩展名后的名字（仍含占位符）。|
|[`fill_name`](#api-fill_name)|把名字里的占位符换成实际内容，并加上扩展名。|
|[`fill_name.replace`](#api-fill_name-replace)|换一个占位符。|
|[`unique_names`](#api-unique_names)|核对一组文件名不重名（不分大小写：同一个目录里Windows不能同时放下只差大小写的两个文件）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Iterable, Sequence
from pathlib import Path
```

</details>

<a id="api-name_template"></a>
## `name_template`

核对用户给的名字，返回去掉扩展名后的名字（仍含占位符）。

```python
name_template(value: object, export_format: str, *, allowed: Iterable[str]=(), required: Iterable[str]=()) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。用户写的名字，应为非空文字。|
|`export_format`|str|是|无|位置或关键字。导出格式，'asc'、'blf'或'csv'。|
|`allowed`|Iterable[str]|否|()|仅关键字。这个场景可以用的占位符名字，例如('source',)。|
|`required`|Iterable[str]|否|()|仅关键字。这个场景必须出现的占位符名字，例如多个源文件分开写出时的('source',)。|

### 返回说明

不带扩展名的名字，其中的占位符原样保留。

### 异常说明

ValueError为不是非空文字；扩展名与导出格式不一致；用了这个场景不能用或不认识的占位符；除占位符外还有花括号；缺少必须的占位符；含Windows文件名不允许的字符、控制字符，是“.”“..”，或以空格、句点结尾。

返回类型：str。

源码：[`src/chronaxis/results/frame_names.py:25`](../../../src/chronaxis/results/frame_names.py#L25)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-fill_name"></a>
## `fill_name`

把名字里的占位符换成实际内容，并加上扩展名。

```python
fill_name(template: str, export_format: str, **values: object) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`template`|str|是|无|位置或关键字。name_template返回的名字（不带扩展名）。|
|`export_format`|str|是|无|位置或关键字。导出格式，也是扩展名。|
|`values`|object|否|{}|可变关键字。各占位符的实际内容，例如source='can_20260703155853_CS_2'、n=1。|

### 返回说明

完整文件名，例如'can_20260703155853_CS_2_接续.asc'。

### 异常说明

ValueError为名字里有占位符没有给内容；填入的内容含文件名不允许的字符；加上扩展名后超过NAME_LIMIT个字符。

返回类型：str。

源码：[`src/chronaxis/results/frame_names.py:69`](../../../src/chronaxis/results/frame_names.py#L69)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-fill_name-replace"></a>
### `fill_name.replace`

换一个占位符。

```python
fill_name.replace(match: re.Match) -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`match`|re.Match|是|无|位置或关键字。match为_TOKEN的匹配。|

#### 返回说明

内容文字。

#### 异常说明

ValueError为没有给这个占位符的内容。

返回类型：str。

源码：[`src/chronaxis/results/frame_names.py:79`](../../../src/chronaxis/results/frame_names.py#L79)（行号对应 Chronaxis 0.5.0 源码）。

<a id="api-unique_names"></a>
## `unique_names`

核对一组文件名不重名（不分大小写：同一个目录里Windows不能同时放下只差大小写的两个文件）。

```python
unique_names(names: Sequence[str], owners: Sequence[str]) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|Sequence[str]|是|无|位置或关键字。将写进同一个目录的文件名。|
|`owners`|Sequence[str]|是|无|位置或关键字。与names一一对应的说明（例如源文件名或段名），用于报错。|

### 返回说明

None。

### 异常说明

ValueError为有两个名字相同，文字里列出它们对应的说明与HINT。

返回类型：None。

源码：[`src/chronaxis/results/frame_names.py:94`](../../../src/chronaxis/results/frame_names.py#L94)（行号对应 Chronaxis 0.5.0 源码）。
