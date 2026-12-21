# `chronaxis.sources.file_boundaries`

组织连续分卷交界处时间回退的说明文字；只在出错时调用，不读文件、不改时间。

输入为前后两个精确时刻、时间种类及读取器已经取得的日期参照（不带时区的当地时间纳秒）。
相对时间下每个文件从自己的日期起算，按日期差给出逐文件offset建议；日期只精确到秒
造成的不到1秒重叠单独说明；其余情况提示核对顺序或改用按时间排。串行与并行读取共用。
VOLUME-JOIN-01（2026-12-15）：提示里的取值改为新名字merge_by_time、move_to_follow（EN-OUTPUT-01把整句改为英文）。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 对象导航

|对象|用途|
|---|---|
|[`_seconds_text`](#api-_seconds_text)|把精确秒写成不带指数的最短文字。|
|[`boundary_message`](#api-boundary_message)|说明分卷交界回退的可能原因和可选的处理办法。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from decimal import Decimal, localcontext
```

</details>

<a id="api-_seconds_text"></a>
## `_seconds_text`

把精确秒写成不带指数的最短文字。

```python
_seconds_text(value: Decimal) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|Decimal|是|无|位置或关键字。value为Decimal秒。|

### 返回说明

如392或0.154。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/sources/file_boundaries.py:14`](../../../src/chronaxis/sources/file_boundaries.py#L14)（行号对应 Chronaxis 0.6.0 源码）。

<a id="api-boundary_message"></a>
## `boundary_message`

说明分卷交界回退的可能原因和可选的处理办法。

```python
boundary_message(previous: Decimal, current: Decimal, *, relative: bool, name: str | None, current_anchor: int | None, first_anchor: int | None, current_fraction: bool) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`previous`|Decimal|是|无|位置或关键字。previous为上一文件结尾的精确秒，已含逐文件偏移；current为本文件开头的精确秒，已含偏移且早于previous|
|`current`|Decimal|是|无|位置或关键字。current为本文件开头的精确秒，已含偏移且早于previous|
|`relative`|bool|是|无|仅关键字。relative表示ASC相对时间模式，此时可按两份日期算出建议的逐文件偏移|
|`name`|str &#124; None|是|无|仅关键字。name为本文件名，写入建议的paths项，     None时以“本文件”代称|
|`current_anchor`|int &#124; None|是|无|仅关键字。current_anchor为本文件的日期参照，没有日期为None|
|`first_anchor`|int &#124; None|是|无|仅关键字。first_anchor为首个带日期文件的     日期参照，没有日期为None|
|`current_fraction`|bool|是|无|仅关键字。current_fraction表示本文件日期是否写到秒以下，整秒日期时提示接续后可能重叠不到1秒。|

### 返回说明

一句英文说明。

### 异常说明

无；不决定是否报错，也不改任何时间。

返回类型：str。

源码：[`src/chronaxis/sources/file_boundaries.py:21`](../../../src/chronaxis/sources/file_boundaries.py#L21)（行号对应 Chronaxis 0.6.0 源码）。
