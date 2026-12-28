# `chronaxis.results.readable_text`

给人看的文本排版（CAN-TOOLS-01/D，BL-08）：转换记录与命令行结束摘要共用。

2026-12-15 | [school] liuyaoze。用户定的原则：面向用户的内容不用JSON，写成文本，每行放相关的一项、每行不要太多；
英文标签换成直白的英文单词或短语，不换成中文；程序内部用纳秒，给人看的地方显示日期时间。
提供: 标签对齐的行（label_lines）、千位分隔的数（count_text）、日期时间或秒数的写法（time_text）、
    导出时间依据的说明（BASIS_WORDS）与文件衔接方式的说明（MERGE_WORDS）。
约束: 只做排版，不读写文件、不改变任何数值；时间只按给定的纳秒排版，不经过电脑所在时区。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`display_width`](#api-display_width)|文字在等宽终端里占的列数：中文等全角字符占2列，其余占1列。|
|[`pad`](#api-pad)|在右边补空格到给定列数（按display_width计，中文段名、文件名也能对齐）。|
|[`count_text`](#api-count_text)|把计数写成千位分隔的文字。|
|[`table_words`](#api-table_words)|各结果表的行数写成一句，屏幕摘要与HTML报告的抬头共用。|
|[`time_text`](#api-time_text)|把纳秒写成给人看的时间。|
|[`label_lines`](#api-label_lines)|把一组“标签 值”排成对齐的行。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from datetime import date
from unicodedata import east_asian_width
```

</details>

<a id="api-display_width"></a>
## `display_width`

文字在等宽终端里占的列数：中文等全角字符占2列，其余占1列。

```python
display_width(text: str) -> int
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。要计算列数的文字。|

### 返回说明

int。

### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/results/readable_text.py:26`](../../../src/chronaxis/results/readable_text.py#L26)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-pad"></a>
## `pad`

在右边补空格到给定列数（按display_width计，中文段名、文件名也能对齐）。

```python
pad(text: str, width: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。目标列数，文字已经更宽时不截断。|
|`width`|int|是|无|位置或关键字。width (int): 目标列数，文字已经更宽时不截断。|

### 返回说明

str。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/readable_text.py:34`](../../../src/chronaxis/results/readable_text.py#L34)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-count_text"></a>
## `count_text`

把计数写成千位分隔的文字。

```python
count_text(value: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int|是|无|位置或关键字。非负整数。|

### 返回说明

例如'152,965'。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/readable_text.py:40`](../../../src/chronaxis/results/readable_text.py#L40)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-table_words"></a>
## `table_words`

各结果表的行数写成一句，屏幕摘要与HTML报告的抬头共用。

```python
table_words(counts: dict) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`counts`|dict|是|无|位置或关键字。结果表名到行数。|

### 返回说明

例如'events 6 rows, calculations 1 row'；没有结果表时说明没有。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/results/readable_text.py:45`](../../../src/chronaxis/results/readable_text.py#L45)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-time_text"></a>
## `time_text`

把纳秒写成给人看的时间。

```python
time_text(value_ns: 'int | None', dated: bool) -> 'str | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value_ns`|int &#124; None|是|无|位置或关键字。纳秒；dated为True时是不带时区的当地日期时间（以1970-01-01零点为零），否则是经过的时间。|
|`dated`|bool|是|无|位置或关键字。是否有日期。|

### 返回说明

有日期时为'2026-07-03 04:02:30.500079'或'2026-07-03 04:02:30.500'（小数只到毫秒时3位，否则6位，截到微秒、不四舍五入）；没有日期时为'8.500 s'；value_ns为None时为None。

### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/results/readable_text.py:53`](../../../src/chronaxis/results/readable_text.py#L53)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-label_lines"></a>
## `label_lines`

把一组“标签 值”排成对齐的行。

```python
label_lines(rows: list, indent: int=0, width: 'int | None'=None) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|list|是|无|位置或关键字。[(标签, 值), ...]；值为None或空列表的行跳过；值为列表时第一项跟在标签后，其余各项另起一行、与第一项左端对齐。|
|`indent`|int|否|0|位置或关键字。每行开头的空格数。|
|`width`|int &#124; None|否|None|位置或关键字。标签列至少多宽（含与值之间的空格）；几组要对齐成同一列时给同一个数，None按这一组自己算。|

### 返回说明

文字行列表。

### 异常说明

无。做法: 标签列宽取这一组里最长的标签加两格，与width取大者（调用方按段落分组）。

返回类型：list。

源码：[`src/chronaxis/results/readable_text.py:75`](../../../src/chronaxis/results/readable_text.py#L75)（行号对应 Chronaxis 0.7.0 源码）。
