# `chronaxis.report.page`

写出一份离线网页（HTML-REPORT-01/A1）：标题、目录、键值表、数据表、提示、图的容器，以及样式与安全规则。

2026-12-27 | [school] liuyaoze。
输入: 抬头（Header）与若干块（Section）；每块由部件组成——Facts键值表、Table数据表、Notes提示、Figure图。
    数据表的行由迭代器给出。
输出: 写进已打开的文字句柄的一份完整HTML。
流程: 先问每个部件有没有内容（数据表为此只取第一行），没有内容的块不出标题也不进目录；然后从头到尾写一遍，
    数据表取一行写一行，内存不随行数增长。
安全: 页面不带脚本，不引用任何外部文件。来自调用方的文字一律经escape转义；链接只接受相对路径。
    页面头部的内容安全策略默认什么都不允许，只放行摘要与本页样式表相符的那一段样式，
    所以即使有标签混进页面，浏览器也不会执行脚本、套用别的样式或去取外部资源。
    页面代码因此不能用style属性，颜色与尺寸写在样式表或SVG自己的属性里。
约束: 只排版。不取当前时间，不读写文件，不改变数值；同样的输入写出逐字节相同的内容。只用标准库。
    报告的代码每次要写报告时才加载，加载时间直接加在任务的耗时上，所以本包的数据类型用Record或普通类，不用dataclass：
    定义一个frozen的dataclass约0.7毫秒，NamedTuple约0.12毫秒，Record与普通类不到0.01毫秒；正则式也只在用到时才编译。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)

## 对象导航

|对象|用途|
|---|---|
|[`Record`](#api-Record)|按字段名放着的一份内容。子类只列出字段的名称、类型与默认值；构造时照先后给值，或写明名字。|
|[`Record.__init__`](#api-Record-__init__)|收下各字段的值。|
|[`Record.__eq__`](#api-Record-__eq__)|同一种类型、各字段都相等才相等。|
|[`Record.__repr__`](#api-Record-__repr__)|给开发人员看的样子。|
|[`Record.replace`](#api-Record-replace)|换掉几个字段，另建一份。|
|[`Markup`](#api-Markup)|已经写好的HTML或SVG标签，放进页面时不再转义。|
|[`escape`](#api-escape)|把任意文字变成可以放进HTML正文、属性值与SVG文字的写法。|
|[`Link`](#api-Link)|指向结果文件夹里另一个文件的链接。|
|[`Link.__init__`](#api-Link-__init__)|记下文字与路径，并检查路径是相对的。|
|[`Link.markup`](#api-Link-markup)|写成<a>标签。|
|[`PageLink`](#api-PageLink)|指向同一页里另一个位置的链接，例如事件表里的编号指向这个事件的图。|
|[`PageLink.__init__`](#api-PageLink-__init__)||
|[`PageLink.markup`](#api-PageLink-markup)|写成<a>标签。|
|[`State`](#api-State)|带颜色的状态文字，例如completed、failed。|
|[`State.__init__`](#api-State-__init__)|记下文字与颜色。|
|[`State.markup`](#api-State-markup)|写成带样式类的<span>标签。|
|[`cell_markup`](#api-cell_markup)|把一个格子的内容写成HTML。|
|[`_title_markup`](#api-_title_markup)|部件自己的小标题。|
|[`Facts`](#api-Facts)|键值表：每行一个标签和它的值。值为None、空文字或空列表的行不显示。|
|[`Facts.__init__`](#api-Facts-__init__)|收下各行，去掉没有值的。|
|[`Facts.has_content`](#api-Facts-has_content)|有没有要显示的行。|
|[`Facts.write`](#api-Facts-write)|写出键值表。|
|[`Column`](#api-Column)|数据表的一列。|
|[`TableWriter`](#api-TableWriter)|一行一行地写数据表：写出表头后每次收一行，超过上限的行只计数，结束时说明列出了多少、一共多少。|
|[`TableWriter.__init__`](#api-TableWriter-__init__)|写出表头。|
|[`TableWriter.add`](#api-TableWriter-add)|收一行；没到上限时立刻写出，到了上限只计数。|
|[`TableWriter.close`](#api-TableWriter-close)|结束表格；有行没有列出时写明列出了前几行、一共几行、完整内容在哪个文件。|
|[`Table`](#api-Table)|由迭代器给出各行的数据表。只能写一次：行取过就没有了。|
|[`Table.__init__`](#api-Table-__init__)|记下表的内容，不取任何一行。|
|[`Table.has_content`](#api-Table-has_content)|有没有行；为此最多取出第一行并留着。|
|[`Table.write`](#api-Table-write)|取一行写一行，直到迭代器走完。|
|[`StoredTable`](#api-StoredTable)|先一行一行收下、拼页面时再写进去的表：不多的行留在内存里，多了就写进一个临时片段文件，拼页面时原样拷过去。|
|[`StoredTable.__init__`](#api-StoredTable-__init__)|准备收行，还不建文件。|
|[`StoredTable.add`](#api-StoredTable-add)|收下一行；到了上限只计数。|
|[`StoredTable.has_content`](#api-StoredTable-has_content)|有没有行。|
|[`StoredTable.write`](#api-StoredTable-write)|把收下的内容写进页面。|
|[`Notes`](#api-Notes)|提示列表：每条一项，换行保留。|
|[`Notes.__init__`](#api-Notes-__init__)|收下各条提示。|
|[`Notes.has_content`](#api-Notes-has_content)|有没有提示。|
|[`Notes.write`](#api-Notes-write)|写出列表。|
|[`Figure`](#api-Figure)|图的容器：小标题、SVG与图下说明。|
|[`Figure.__init__`](#api-Figure-__init__)|收下画好的图。|
|[`Figure.has_content`](#api-Figure-has_content)|有没有图。|
|[`Figure.write`](#api-Figure-write)|写出图。|
|[`Section`](#api-Section)|页面里的一块：一个标题加若干部件。部件都没有内容时整块不出现。|
|[`Section.__init__`](#api-Section-__init__)|记下这一块的内容。|
|[`Header`](#api-Header)|页面最上面的抬头。|
|[`write_page`](#api-write_page)|写出整个页面。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from base64 import b64encode
from collections.abc import Iterable, Sequence
from hashlib import sha256
from html import escape as _escape_markup
from pathlib import Path
from shutil import copyfileobj
from typing import TextIO
from urllib.parse import quote
```

</details>

<a id="api-Record"></a>
## `Record`

按字段名放着的一份内容。子类只列出字段的名称、类型与默认值；构造时照先后给值，或写明名字。

只用来把内容交给排版的代码，不能当元组拆开。为什么不用NamedTuple或dataclass见文件说明。

```python
Record(*values: object, **named: object)
```


源码：[`src/chronaxis/report/page.py:91`](../../../src/chronaxis/report/page.py#L91)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Record-__init__"></a>
### `Record.__init__`

收下各字段的值。

```python
Record.__init__(*values: object, **named: object)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|object|否|()|可变位置。照字段先后给的值，可以只给前面几个。|
|`named`|object|否|{}|可变关键字。写明名字给的值；都没有给的字段用类里写的默认值。|

#### 返回说明

None。

#### 异常说明

TypeError为给多了、名字不对、给重了，或没有默认值的字段没有给。

源码：[`src/chronaxis/report/page.py:97`](../../../src/chronaxis/report/page.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Record-__eq__"></a>
### `Record.__eq__`

同一种类型、各字段都相等才相等。

```python
Record.__eq__(other: object) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`other`|object|是|无|位置或关键字。另一份内容。|

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:116`](../../../src/chronaxis/report/page.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Record-__repr__"></a>
### `Record.__repr__`

给开发人员看的样子。

```python
Record.__repr__() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

例如"Column(title='file', numeric=False)"。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:120`](../../../src/chronaxis/report/page.py#L120)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Record-replace"></a>
### `Record.replace`

换掉几个字段，另建一份。

```python
Record.replace(**changes: object) -> 'Record'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`changes`|object|否|{}|可变关键字。字段名与新的值。|

#### 返回说明

同一种类型的新内容，原来的不变。

#### 异常说明

TypeError为名字不对。

返回类型：[Record](chronaxis.report.page.md#api-Record)。

源码：[`src/chronaxis/report/page.py:124`](../../../src/chronaxis/report/page.py#L124)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Markup"></a>
## `Markup`

已经写好的HTML或SVG标签，放进页面时不再转义。

只由本包的画图代码生成，其中来自外部的文字必须先经escape。用单独的类型是为了让普通文字不会被误当成标签放进页面。

```python
class Markup(str)
```

继承关系：str。下表列本类声明的字段；基类字段及其约束见对应类型链接。


源码：[`src/chronaxis/report/page.py:129`](../../../src/chronaxis/report/page.py#L129)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-escape"></a>
## `escape`

把任意文字变成可以放进HTML正文、属性值与SVG文字的写法。

```python
escape(text: str) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。原文字，可以含标签、引号、控制字符或不成对的代理项。|

### 返回说明

转义后的文字；HTML不允许的字符换成U+FFFD（问号方块），回车统一成换行。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:136`](../../../src/chronaxis/report/page.py#L136)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Link"></a>
## `Link`

指向结果文件夹里另一个文件的链接。

target是相对报告所在文件夹的路径，用/分隔；不是相对路径时构造就报错，报告里因此不会出现指向外部的链接。
第一段文件夹或文件名里有冒号时，调用方在前面加./，否则会被当成网址协议（common.relative_link已这样做）。

```python
Link(text: str, target: str)
```


源码：[`src/chronaxis/report/page.py:148`](../../../src/chronaxis/report/page.py#L148)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Link-__init__"></a>
### `Link.__init__`

记下文字与路径，并检查路径是相对的。

```python
Link.__init__(text: str, target: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。显示的文字。|
|`target`|str|是|无|位置或关键字。相对路径，用/分隔，没有经过百分号编码。|

#### 返回说明

None。

#### 异常说明

ValueError为路径是空的、绝对路径、带盘符或带网址协议。

源码：[`src/chronaxis/report/page.py:155`](../../../src/chronaxis/report/page.py#L155)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Link-markup"></a>
### `Link.markup`

写成<a>标签。

```python
Link.markup() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

HTML；路径里的空格、中文、?、#等按UTF-8百分号编码，不成对的代理项编码成问号。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:168`](../../../src/chronaxis/report/page.py#L168)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PageLink"></a>
## `PageLink`

指向同一页里另一个位置的链接，例如事件表里的编号指向这个事件的图。

```python
PageLink(text: str, key: str)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__str__`|类属性|类成员，不作为构造参数填写|markup|结果表先整行套模板，靠多出来的尖括号认出这一行要逐格写，见StoredTable.add。|

源码：[`src/chronaxis/report/page.py:176`](../../../src/chronaxis/report/page.py#L176)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PageLink-__init__"></a>
### `PageLink.__init__`



```python
PageLink.__init__(text: str, key: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。显示的文字；key (str): 目标的id，只含小写字母、数字与连字符，由本包的代码给出。|
|`key`|str|是|无|位置或关键字。key (str): 目标的id，只含小写字母、数字与连字符，由本包的代码给出。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/page.py:179`](../../../src/chronaxis/report/page.py#L179)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-PageLink-markup"></a>
### `PageLink.markup`

写成<a>标签。

```python
PageLink.markup() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

HTML。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:183`](../../../src/chronaxis/report/page.py#L183)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-State"></a>
## `State`

带颜色的状态文字，例如completed、failed。

```python
State(text: str, kind: str='neutral')
```


源码：[`src/chronaxis/report/page.py:190`](../../../src/chronaxis/report/page.py#L190)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-State-__init__"></a>
### `State.__init__`

记下文字与颜色。

```python
State.__init__(text: str, kind: str='neutral')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`text`|str|是|无|位置或关键字。状态的文字；颜色看不出来时靠它。|
|`kind`|str|否|'neutral'|位置或关键字。颜色，取STATE_KINDS之一。|

#### 返回说明

None。

#### 异常说明

ValueError为kind不在STATE_KINDS里。

源码：[`src/chronaxis/report/page.py:193`](../../../src/chronaxis/report/page.py#L193)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-State-markup"></a>
### `State.markup`

写成带样式类的<span>标签。

```python
State.markup() -> str
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

HTML。

#### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:205`](../../../src/chronaxis/report/page.py#L205)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-cell_markup"></a>
## `cell_markup`

把一个格子的内容写成HTML。

```python
cell_markup(value: object) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|object|是|无|位置或关键字。None为空格子；Link、PageLink、State写成各自的标签；列表或元组逐项写、各占一行；其余转成文字后转义。|

### 返回说明

HTML。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:210`](../../../src/chronaxis/report/page.py#L210)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_title_markup"></a>
## `_title_markup`

部件自己的小标题。

```python
_title_markup(title: 'str | None') -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`title`|str &#124; None|是|无|位置或关键字。标题文字；None表示没有。|

### 返回说明

<h3>标签一行，没有标题时为空字符串。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/page.py:225`](../../../src/chronaxis/report/page.py#L225)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Facts"></a>
## `Facts`

键值表：每行一个标签和它的值。值为None、空文字或空列表的行不显示。

```python
Facts(rows: Iterable, title: 'str | None'=None)
```


源码：[`src/chronaxis/report/page.py:233`](../../../src/chronaxis/report/page.py#L233)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Facts-__init__"></a>
### `Facts.__init__`

收下各行，去掉没有值的。

```python
Facts.__init__(rows: Iterable, title: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|Iterable|是|无|位置或关键字。若干个(标签, 值)；值的写法见cell_markup，列表的每一项占一行。|
|`title`|str &#124; None|否|None|位置或关键字。小标题；None表示不写。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/page.py:236`](../../../src/chronaxis/report/page.py#L236)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Facts-has_content"></a>
### `Facts.has_content`

有没有要显示的行。

```python
Facts.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:247`](../../../src/chronaxis/report/page.py#L247)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Facts-write"></a>
### `Facts.write`

写出键值表。

```python
Facts.write(handle: TextIO) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:251`](../../../src/chronaxis/report/page.py#L251)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Column"></a>
## `Column`

数据表的一列。

```python
class Column(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`title`|str|类成员，不作为构造参数填写|无|表头文字。|
|`numeric`|bool|类成员，不作为构造参数填写|False|数字列：右对齐、等宽字体。|

源码：[`src/chronaxis/report/page.py:259`](../../../src/chronaxis/report/page.py#L259)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TableWriter"></a>
## `TableWriter`

一行一行地写数据表：写出表头后每次收一行，超过上限的行只计数，结束时说明列出了多少、一共多少。

不保存任何一行，所以既可以由迭代器驱动（Table），也可以在写结果CSV的同一遍里逐行交进来。

```python
TableWriter(handle: TextIO, columns: Sequence, limit: 'int | None')
```


源码：[`src/chronaxis/report/page.py:266`](../../../src/chronaxis/report/page.py#L266)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TableWriter-__init__"></a>
### `TableWriter.__init__`

写出表头。

```python
TableWriter.__init__(handle: TextIO, columns: Sequence, limit: 'int | None')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄，由调用方打开和关闭。|
|`columns`|Sequence|是|无|位置或关键字。各列的Column，顺序就是显示的顺序。|
|`limit`|int &#124; None|是|无|位置或关键字。最多列出几行；None表示不限。|

#### 返回说明

None。

#### 异常说明

ValueError为上限是负数；句柄的写入错误原样传出。

源码：[`src/chronaxis/report/page.py:272`](../../../src/chronaxis/report/page.py#L272)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TableWriter-add"></a>
### `TableWriter.add`

收一行；没到上限时立刻写出，到了上限只计数。

```python
TableWriter.add(cells: Sequence) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|Sequence|是|无|位置或关键字。各格的内容，个数与列数相同，写法见cell_markup。|

#### 返回说明

None。

#### 异常说明

ValueError为要写出的这一行格数与列数不同；句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:291`](../../../src/chronaxis/report/page.py#L291)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-TableWriter-close"></a>
### `TableWriter.close`

结束表格；有行没有列出时写明列出了前几行、一共几行、完整内容在哪个文件。

```python
TableWriter.close(full: 'Link | str | None'=None, advice: Sequence=()) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`full`|[Link](chronaxis.report.page.md#api-Link) &#124; str &#124; None|否|None|位置或关键字。完整内容所在的文件（链接或文件名）；None表示没有这样的文件。|
|`advice`|Sequence|否|()|位置或关键字。没有完整内容的文件时接着写的一句话，由几段文字或链接连成，例如怎样才能得到全部；空的表示只写行数。|

#### 返回说明

None。

#### 异常说明

句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:302`](../../../src/chronaxis/report/page.py#L302)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Table"></a>
## `Table`

由迭代器给出各行的数据表。只能写一次：行取过就没有了。

```python
Table(columns: Sequence, rows: Iterable, limit: 'int | None'=None, full: 'Link | str | None'=None, title: 'str | None'=None, total: 'int | None'=None, advice: Sequence=())
```


源码：[`src/chronaxis/report/page.py:318`](../../../src/chronaxis/report/page.py#L318)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Table-__init__"></a>
### `Table.__init__`

记下表的内容，不取任何一行。

```python
Table.__init__(columns: Sequence, rows: Iterable, limit: 'int | None'=None, full: 'Link | str | None'=None, title: 'str | None'=None, total: 'int | None'=None, advice: Sequence=())
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|Sequence|是|无|位置或关键字。各列的Column。|
|`rows`|Iterable|是|无|位置或关键字。各行，每行是与列数相同个数的格子（写法见cell_markup）；可以是只能走一遍的迭代器。|
|`limit`|int &#124; None|否|None|位置或关键字。最多列出几行，超过的只计数；None表示不限。|
|`full`|[Link](chronaxis.report.page.md#api-Link) &#124; str &#124; None|否|None|位置或关键字。完整内容所在的文件，超过上限时写在表格下面。|
|`title`|str &#124; None|否|None|位置或关键字。小标题；None表示不写。|
|`total`|int &#124; None|否|None|位置或关键字。一共有多少行；rows只给得出前一部分时用它说明总数。None表示就是rows的行数。|
|`advice`|Sequence|否|()|位置或关键字。没有full、又超过上限时，写在行数后面的一句话，见TableWriter.close。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/page.py:321`](../../../src/chronaxis/report/page.py#L321)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Table-has_content"></a>
### `Table.has_content`

有没有行；为此最多取出第一行并留着。

```python
Table.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

迭代器的异常原样传出。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:340`](../../../src/chronaxis/report/page.py#L340)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Table-write"></a>
### `Table.write`

取一行写一行，直到迭代器走完。

```python
Table.write(handle: TextIO) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

迭代器与句柄的异常原样传出；格数不对时ValueError。

返回类型：None。

源码：[`src/chronaxis/report/page.py:351`](../../../src/chronaxis/report/page.py#L351)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-StoredTable"></a>
## `StoredTable`

先一行一行收下、拼页面时再写进去的表：不多的行留在内存里，多了就写进一个临时片段文件，拼页面时原样拷过去。

用在结果表上：行在写结果文件的同一遍里交来，那时页面还没有开始写，结果文件最终的名字也还没有定，所以full在写页面之前才填。
每个事件都要经过这里，所以整行一次排好、一次检查；片段文件由建临时文件夹的一方清理。

```python
StoredTable(path: Path, columns: Sequence, limit: int, title: 'str | None'=None)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`_BUFFER`|类属性|类成员，不作为构造参数填写|1000000|内存里至多攒这么多个字符，超过就写进片段文件。Windows上新建一个文件约3毫秒，几千行以内的表因此不落盘。|

源码：[`src/chronaxis/report/page.py:367`](../../../src/chronaxis/report/page.py#L367)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-StoredTable-__init__"></a>
### `StoredTable.__init__`

准备收行，还不建文件。

```python
StoredTable.__init__(path: Path, columns: Sequence, limit: int, title: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`path`|[Path](https://docs.python.org/3.12/library/pathlib.html#pathlib.Path)|是|无|位置或关键字。片段文件的位置；所在文件夹用到时才建。|
|`columns`|Sequence|是|无|位置或关键字。各列的Column。|
|`limit`|int|是|无|位置或关键字。最多列出几行，超过的只计数，不排版也不写。|
|`title`|str &#124; None|否|None|位置或关键字。小标题；None表示不写。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/page.py:376`](../../../src/chronaxis/report/page.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-StoredTable-add"></a>
### `StoredTable.add`

收下一行；到了上限只计数。

```python
StoredTable.add(cells: Sequence) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|Sequence|是|无|位置或关键字。各格的内容，与结果CSV的一行相同，只有文字、数与None（空格子），个数与列数相同；要加链接的格子换成PageLink。|

#### 返回说明

None。

#### 异常说明

TypeError为格数与列数不同；OSError为写不了片段文件。做法: 先整行套进模板；符号的个数与模板自己的相同、又都是能显示的字符时，各格里没有要转义的内容，直接可用，否则逐格转义后重排。

返回类型：None。

源码：[`src/chronaxis/report/page.py:396`](../../../src/chronaxis/report/page.py#L396)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-StoredTable-has_content"></a>
### `StoredTable.has_content`

有没有行。

```python
StoredTable.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:420`](../../../src/chronaxis/report/page.py#L420)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-StoredTable-write"></a>
### `StoredTable.write`

把收下的内容写进页面。

```python
StoredTable.write(handle: TextIO) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

OSError为读不了片段文件；句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:424`](../../../src/chronaxis/report/page.py#L424)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Notes"></a>
## `Notes`

提示列表：每条一项，换行保留。

```python
Notes(items: Iterable, title: 'str | None'=None)
```


源码：[`src/chronaxis/report/page.py:439`](../../../src/chronaxis/report/page.py#L439)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Notes-__init__"></a>
### `Notes.__init__`

收下各条提示。

```python
Notes.__init__(items: Iterable, title: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`items`|Iterable|是|无|位置或关键字。各条的内容，写法见cell_markup。|
|`title`|str &#124; None|否|None|位置或关键字。小标题；None表示不写。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/page.py:442`](../../../src/chronaxis/report/page.py#L442)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Notes-has_content"></a>
### `Notes.has_content`

有没有提示。

```python
Notes.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:452`](../../../src/chronaxis/report/page.py#L452)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Notes-write"></a>
### `Notes.write`

写出列表。

```python
Notes.write(handle: TextIO) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:456`](../../../src/chronaxis/report/page.py#L456)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Figure"></a>
## `Figure`

图的容器：小标题、SVG与图下说明。

```python
Figure(markup: Markup, title: 'str | None'=None, note: 'str | None'=None)
```


源码：[`src/chronaxis/report/page.py:464`](../../../src/chronaxis/report/page.py#L464)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Figure-__init__"></a>
### `Figure.__init__`

收下画好的图。

```python
Figure.__init__(markup: Markup, title: 'str | None'=None, note: 'str | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`markup`|[Markup](chronaxis.report.page.md#api-Markup)|是|无|位置或关键字。画图代码写好的SVG；空的表示没有图。|
|`title`|str &#124; None|否|None|位置或关键字。小标题；None表示不写。|
|`note`|str &#124; None|否|None|位置或关键字。图下面的说明；None或空文字表示不写。|

#### 返回说明

None。

#### 异常说明

TypeError为markup不是Markup（普通文字不能不经转义放进页面）。

源码：[`src/chronaxis/report/page.py:467`](../../../src/chronaxis/report/page.py#L467)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Figure-has_content"></a>
### `Figure.has_content`

有没有图。

```python
Figure.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/page.py:480`](../../../src/chronaxis/report/page.py#L480)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Figure-write"></a>
### `Figure.write`

写出图。

```python
Figure.write(handle: TextIO) -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/page.py:484`](../../../src/chronaxis/report/page.py#L484)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Section"></a>
## `Section`

页面里的一块：一个标题加若干部件。部件都没有内容时整块不出现。

```python
Section(key: str, title: str, parts: Sequence)
```


源码：[`src/chronaxis/report/page.py:490`](../../../src/chronaxis/report/page.py#L490)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Section-__init__"></a>
### `Section.__init__`

记下这一块的内容。

```python
Section.__init__(key: str, title: str, parts: Sequence)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|str|是|无|位置或关键字。页面内的锚点，一份报告里不重复；小写字母开头，只含小写字母、数字、连字符。|
|`title`|str|是|无|位置或关键字。标题，也是目录里的文字。|
|`parts`|Sequence|是|无|位置或关键字。Facts、Table、Notes、Figure，按显示的先后。|

#### 返回说明

None。

#### 异常说明

ValueError为key含不允许的字符。

源码：[`src/chronaxis/report/page.py:493`](../../../src/chronaxis/report/page.py#L493)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Header"></a>
## `Header`

页面最上面的抬头。

```python
class Header(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`title`|str|类成员，不作为构造参数填写|无|报告的标题，也是浏览器标签页上的文字。|
|`result`|[State](chronaxis.report.page.md#api-State)|类成员，不作为构造参数填写|无|一句话结果。|
|`facts`|tuple|类成员，不作为构造参数填写|()|标题下面的(标签, 值)，例如生成时间与程序版本，由调用方给出。|

源码：[`src/chronaxis/report/page.py:508`](../../../src/chronaxis/report/page.py#L508)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-write_page"></a>
## `write_page`

写出整个页面。

```python
write_page(handle: TextIO, header: Header, sections: Iterable) -> None
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄，应以UTF-8打开并且不转换换行；本函数只调用它的write。|
|`header`|[Header](chronaxis.report.page.md#api-Header)|是|无|位置或关键字。抬头。|
|`sections`|Iterable|是|无|位置或关键字。各块Section，按显示的先后；没有内容的部件与块跳过。|

### 返回说明

None。

### 异常说明

ValueError为两块的key相同；部件里的迭代器与句柄的异常原样传出，此时已写出的部分由调用方清理。

返回类型：None。

源码：[`src/chronaxis/report/page.py:516`](../../../src/chronaxis/report/page.py#L516)（行号对应 Chronaxis 0.7.0 源码）。
