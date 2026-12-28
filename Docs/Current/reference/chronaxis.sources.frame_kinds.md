# `chronaxis.sources.frame_kinds`

报文文件有哪几种，以及某个读取声明、某个路径属于哪一种（MF4-01/A1）。

职责: 各处要按文件种类选读取器、扫描器或写法时，都从这里取种类名，再逐种列明；遇到没有列出的种类用unhandled_kind报错。
    以前几处写成“不是ASC就当BLF”，加一种新格式时漏改一处就会拿BLF的读法去读别的文件。
输入: 读取声明（ASCSpec、BLFSpec、MDFSpec、CANCSVSpec）或文件路径。输出: 种类名。
约束: 不打开文件；原始报文CSV要写明source_type，不能只凭扩展名认。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[ASCSpec](chronaxis.sources.asc.md#api-ASCSpec)、[BLFSpec](chronaxis.sources.blf.md#api-BLFSpec)、[CANCSVSpec](chronaxis.sources.raw_csv.md#api-CANCSVSpec)、[MDFSpec](chronaxis.sources.mdf_spec.md#api-MDFSpec)、[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`frame_kind`](#api-frame_kind)|一个输入文件的读取声明是哪一种报文文件。|
|[`path_kind`](#api-path_kind)|只看扩展名，一个路径是哪一种报文文件。|
|[`unhandled_kind`](#api-unhandled_kind)|程序里有一处没有列出某种报文文件或输出格式时用的异常（属于程序缺陷，不是用户写错）。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from pathlib import Path
```

</details>

<a id="api-frame_kind"></a>
## `frame_kind`

一个输入文件的读取声明是哪一种报文文件。

```python
frame_kind(spec: object) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`spec`|object|是|无|位置或关键字。读取声明。|

### 返回说明

'asc'、'blf'、'mdf'或'csv'。

### 异常说明

TypeError为不认识的声明。

返回类型：str。

源码：[`src/chronaxis/sources/frame_kinds.py:18`](../../../src/chronaxis/sources/frame_kinds.py#L18)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-path_kind"></a>
## `path_kind`

只看扩展名，一个路径是哪一种报文文件。

```python
path_kind(path: Path) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。文件路径。|

### 返回说明

'asc'、'blf'或'mdf'。

### 异常说明

ValueError为扩展名认不出来。

返回类型：str。

源码：[`src/chronaxis/sources/frame_kinds.py:33`](../../../src/chronaxis/sources/frame_kinds.py#L33)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-unhandled_kind"></a>
## `unhandled_kind`

程序里有一处没有列出某种报文文件或输出格式时用的异常（属于程序缺陷，不是用户写错）。

```python
unhandled_kind(kind: str, place: str) -> RuntimeError
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`kind`|str|是|无|位置或关键字。种类或格式名；place (str): 哪一步，英文。|
|`place`|str|是|无|位置或关键字。place (str): 哪一步，英文。|

### 返回说明

RuntimeError，由调用处抛出。

### 异常说明

无。

返回类型：RuntimeError。

源码：[`src/chronaxis/sources/frame_kinds.py:44`](../../../src/chronaxis/sources/frame_kinds.py#L44)（行号对应 Chronaxis 0.7.0 源码）。
