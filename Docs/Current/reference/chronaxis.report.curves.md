# `chronaxis.report.curves`

分析报告里的曲线（HTML-REPORT-01/E3、E4）：每条规则最前面的几个事件，前后各画一段；另有整段记录的总览。

2026-12-28 | [school] liuyaoze。
输入: 读取过程留下的取值（execution/curve_capture.py，每次取值一条：时刻、取值、是否有效），计划里各条件与数值常数的比较，以及逐个交来的事件。
输出: 报告里“Event charts”一块（EventCharts），与事件时间线下面的总览（Overview）。
流程: 运行结束时curve_facts从计划取好要用的事实；整理事件表的同一遍里，EventCharts.add逐个收下事件，当时就定下哪几个有图；
    拼页面时才按时间从文件里取出一段取值，换成阶梯线，画一张写一张，不把图都留在内存里。
画法: 一次取值保持到下一次取值；同一时刻有几次时用最后一次；无效处断开；过了有效期还没有下一次取值，线画到有效期结束为止。
    单位相同的数值信号画在同一栏，状态类信号各占一栏，按状态的文字分行，见drawn_as_states。取值超过CURVE_POINTS次时压缩，见reduce_steps。
坐标: 时间与横坐标都是整数；取值换成纵坐标时用浮点数算、四舍五入到整数。曲线的坐标单位是十分之一像素，写成相对位移，数字短、不会积累误差。
约束: 不读输入文件；有事件要画图时才加载，numpy此时已经加载过。上限都是固定的，不做成配置。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[Markup](chronaxis.report.page.md#api-Markup)、[PageLink](chronaxis.report.page.md#api-PageLink)、[Record](chronaxis.report.page.md#api-Record)、[RowShaper](chronaxis.report.figures.md#api-RowShaper)

## 对象导航

|对象|用途|
|---|---|
|[`CurveSignal`](#api-CurveSignal)|一个要画的信号。|
|[`RuleCurves`](#api-RuleCurves)|一条规则的图里画什么。|
|[`CurveFacts`](#api-CurveFacts)|画曲线要用、而取值里没有的事实。|
|[`_signal_side`](#api-_signal_side)|比较的一侧是不是一个信号本身，可以带单位换算。|
|[`_constant_value`](#api-_constant_value)|比较的一侧是不是数值常数，例如3、-3、2*3、带单位的常数、计划里的参数。|
|[`compared_values`](#api-compared_values)|找出条件里“信号与数值常数比较”的每一处；and、or、not里面的也算。|
|[`curve_facts`](#api-curve_facts)|从计划取好画曲线要用的事实。|
|[`held_steps`](#api-held_steps)|把取值换成一段段“从什么时候起、到什么时候止、是多少”。|
|[`join_equal`](#api-join_equal)|把相接而且取值相同的几段合成一段；画出来的线不变，点数少得多。|
|[`drawn_as_states`](#api-drawn_as_states)|这些取值按状态的文字分行画，还是按数值画。|
|[`reduce_steps`](#api-reduce_steps)|点太多时压缩：把时间轴分成CURVE_SPANS段，数值信号每段留最小值与最大值各一个，状态类信号每段留下出现过的每一个状态。|
|[`CurveLine`](#api-CurveLine)|一条压缩好、可以画的曲线。|
|[`curve_line`](#api-curve_line)|把held_steps给出的各段合并、压缩成一条可以画的曲线。|
|[`x_positions`](#api-x_positions)|把一组时间换成横坐标，算式与figures.time_position相同，单位是十分之一像素。|
|[`step_path`](#api-step_path)|写成SVG路径：一段横线接一段竖线，断开的地方另起一笔。|
|[`value_ticks`](#api-value_ticks)|选纵轴的刻度：间隔是1、2、5乘以10的整数次方，两个到六个。|
|[`line_text`](#api-line_text)|虚线右边写的数，放在<text>标签里面。|
|[`_Pane`](#api-_Pane)|图里的一栏：单位相同的几个数值信号，或一个状态类信号。|
|[`_Pane.__init__`](#api-_Pane-__init__)|定下纵轴与高度。|
|[`_Pane._head_rows`](#api-_Pane-_head_rows)|各信号的名称排成几行。|
|[`_Pane.size`](#api-_Pane-size)|整栏的高度，含名称与下面的空。|
|[`_Pane._level`](#api-_Pane-_level)|一个数值的纵坐标。|
|[`_Pane._levels`](#api-_Pane-_levels)|各段的纵坐标。|
|[`_Pane.markup`](#api-_Pane-markup)|画出这一栏。|
|[`curve_chart`](#api-curve_chart)|画一张曲线图：几栏上下排开，共用下面的时间轴。|
|[`_Event`](#api-_Event)|有图的一个事件。|
|[`_Event.__init__`](#api-_Event-__init__)||
|[`_RuleEvents`](#api-_RuleEvents)|一个会话里一条规则的有图的事件，与加底色要用的事件起止。|
|[`_RuleEvents.__init__`](#api-_RuleEvents-__init__)||
|[`EventCharts`](#api-EventCharts)|报告里“Event charts”一块：逐个收下事件，拼页面时画图；也是页面的部件（has_content、write）。|
|[`EventCharts.__init__`](#api-EventCharts-__init__)|还没有事件。|
|[`EventCharts.add`](#api-EventCharts-add)|收下一个事件，当时就定下它有没有图：每条规则取最前面的几个。|
|[`EventCharts._range`](#api-EventCharts-_range)|一个事件的图从什么时候画到什么时候。|
|[`EventCharts.linked`](#api-EventCharts-linked)|给事件表的一行加上链接，并记下这个事件的编号与所在文件。只在waiting不为None时调用。|
|[`EventCharts.table_note`](#api-EventCharts-table_note)|写在事件表下面的一句话：哪些事件有图。|
|[`EventCharts.has_content`](#api-EventCharts-has_content)|有没有要画的事件。|
|[`EventCharts.drawn_rules`](#api-EventCharts-drawn_rules)|有图的各规则。|
|[`EventCharts.set_titles`](#api-EventCharts-set_titles)|交来写会话小标题的函数。|
|[`EventCharts.write`](#api-EventCharts-write)|写出目录与各张图。|
|[`EventCharts._figure`](#api-EventCharts-_figure)|画一个事件。|
|[`_shade_blocks`](#api-_shade_blocks)|一张图里各事件的底色，这张图自己的事件颜色更深，画在最上面。|
|[`whole_line`](#api-whole_line)|一个信号在整段记录里的曲线；分块算，占的内存与记录长短无关。|
|[`Overview`](#api-Overview)|整段记录的总览，也是页面的部件：全部事件图用到的信号，与事件时间线用同一个时间范围、同一个宽度，上下对齐。|
|[`Overview.__init__`](#api-Overview-__init__)|记下画什么。|
|[`Overview.has_content`](#api-Overview-has_content)|有没有要画的信号。|
|[`Overview.write`](#api-Overview-write)|画出总览。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from collections.abc import Iterator
from math import isfinite
from .figures import _RIGHT, LABEL_WIDTH, PLOT_WIDTH, UNIT, RowShaper, axis_markup, coordinate, drawn_range, short_text, time_ticks
from .page import Markup, PageLink, Record, escape
from .run_facts import moment_text
from ..results.readable_format import seconds
from ..results.readable_text import count_text, display_width
```

</details>

<a id="api-CurveSignal"></a>
## `CurveSignal`

一个要画的信号。

```python
class CurveSignal(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|类成员，不作为构造参数填写|无|信号名称。|
|`unit`|str|类成员，不作为构造参数填写|无|单位，照计划。|
|`hold_ns`|int|类成员，不作为构造参数填写|无|有效期（纳秒），读取时实际用的。|
|`states`|dict|类成员，不作为构造参数填写|{}|取值到状态文字；没有取值表的数值信号为空。enum信号的取值是文字的序号，数值信号的取值就是数。|
|`slot`|int|类成员，不作为构造参数填写|0|用第几种颜色；同一单位的信号依次用，整份报告里同一个信号的颜色不变。|

源码：[`src/chronaxis/report/curves.py:48`](../../../src/chronaxis/report/curves.py#L48)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-RuleCurves"></a>
## `RuleCurves`

一条规则的图里画什么。

```python
class RuleCurves(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signals`|tuple|类成员，不作为构造参数填写|无|信号名称：规则自己用到的在前，照配置signals里的先后；另外指定的在后，照extra_signals里的先后。至多CHART_SIGNALS个。|
|`left_out`|tuple|类成员，不作为构造参数填写|无|因为超过上限没有画的信号名称。|
|`lines`|dict|类成员，不作为构造参数填写|无|信号名称到它在条件里比较的各个数值，用这个信号自己的单位。|

源码：[`src/chronaxis/report/curves.py:58`](../../../src/chronaxis/report/curves.py#L58)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveFacts"></a>
## `CurveFacts`

画曲线要用、而取值里没有的事实。

```python
class CurveFacts(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`capture`|CurveCapture|类成员，不作为构造参数填写|无|读取时留下的取值。|
|`signals`|dict|类成员，不作为构造参数填写|无|信号名称到CurveSignal。|
|`rules`|dict|类成员，不作为构造参数填写|无|规则名称到RuleCurves；没有信号可画、排在ALL_EVENTS条以后的规则不在里面。|
|`no_signals`|tuple|类成员，不作为构造参数填写|无|前ALL_EVENTS条里没有信号可画的规则名称，例如条件里只有时间比较的。|
|`limit`|int|类成员，不作为构造参数填写|无|每条规则画最前面几个事件。|
|`pre_ns`|int|类成员，不作为构造参数填写|无|事件开始之前画多长。|
|`post_ns`|int|类成员，不作为构造参数填写|无|事件结束之后画多长。|
|`first_rules`|int &#124; None|类成员，不作为构造参数填写|None|规则太多、只画了前几条规则时，是几条；否则为None。|

源码：[`src/chronaxis/report/curves.py:66`](../../../src/chronaxis/report/curves.py#L66)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_signal_side"></a>
## `_signal_side`

比较的一侧是不是一个信号本身，可以带单位换算。

```python
_signal_side(node: 'ExprNode') -> 'tuple | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。比较的一侧。|

### 返回说明

(信号名称, 倍率, 偏移)，这一侧的值 = 信号的值 × 倍率 + 偏移；信号先做了别的运算时为None。

### 异常说明

无。

返回类型：tuple &#124; None。

源码：[`src/chronaxis/report/curves.py:79`](../../../src/chronaxis/report/curves.py#L79)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_constant_value"></a>
## `_constant_value`

比较的一侧是不是数值常数，例如3、-3、2*3、带单位的常数、计划里的参数。

```python
_constant_value(node: 'ExprNode') -> 'float | None'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。比较的一侧。|

### 返回说明

数值；不是常数，或是文字、真假时为None。

### 异常说明

无。

返回类型：float &#124; None。

源码：[`src/chronaxis/report/curves.py:97`](../../../src/chronaxis/report/curves.py#L97)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-compared_values"></a>
## `compared_values`

找出条件里“信号与数值常数比较”的每一处；and、or、not里面的也算。

```python
compared_values(root: 'ExprNode') -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|ExprNode|是|无|位置或关键字。编译好的条件。|

### 返回说明

[(信号名称, 数值), ...]，照书写的先后；数值换成这个信号自己的单位。

### 异常说明

无。不算的: 信号先做了运算再比较、与别的信号或派生量比较、状态文字与真假的比较、时间比较。isclose(信号, 常数, …)算比较，取那个常数。

返回类型：list。

源码：[`src/chronaxis/report/curves.py:113`](../../../src/chronaxis/report/curves.py#L113)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-curve_facts"></a>
## `curve_facts`

从计划取好画曲线要用的事实。

```python
curve_facts(plan: 'AnalysisPlan', valid_for: dict, capture: 'CurveCapture') -> CurveFacts
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。本次运行实际使用的计划。|
|`valid_for`|dict|是|无|位置或关键字。信号名到本次实际用的有效期（纳秒）。|
|`capture`|CurveCapture|是|无|位置或关键字。读取时留下的取值。|

### 返回说明

CurveFacts。

### 异常说明

无；不读任何文件。

返回类型：[CurveFacts](chronaxis.report.curves.md#api-CurveFacts)。

源码：[`src/chronaxis/report/curves.py:143`](../../../src/chronaxis/report/curves.py#L143)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-held_steps"></a>
## `held_steps`

把取值换成一段段“从什么时候起、到什么时候止、是多少”。

```python
held_steps(rows: 'np.ndarray', hold_ns: int, start_ns: int, end_ns: int, more: bool=False) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|np.ndarray|是|无|位置或关键字。取值（CURVE_RECORD），时刻不降；开始之前的只有最后一条有用。|
|`hold_ns`|int|是|无|位置或关键字。有效期（纳秒）。|
|`start_ns`|int|是|无|位置或关键字。要画的开始。|
|`end_ns`|int|是|无|位置或关键字。要画的结束，大于开始。|
|`more`|bool|否|False|位置或关键字。最后一条后面还有取值、在下一批里：它只用来定前一条画到哪里，自己不给出。|

### 返回说明

(起, 止, 取值)三个等长的数组，按时间先后；前一段的止等于后一段的起时，两段相接。

### 异常说明

无。规则: 同一时刻有几条时只用最后一条。一条取值从它的时刻起，画到下一条取值的时刻或有效期结束，取较早的；范围以外的部分去掉。无效的一条不画，它前面的那段画到它的时刻为止。正好在范围结束时刻的取值没有长度，也给出，线在那里竖着走到它。

返回类型：tuple。

源码：[`src/chronaxis/report/curves.py:181`](../../../src/chronaxis/report/curves.py#L181)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-join_equal"></a>
## `join_equal`

把相接而且取值相同的几段合成一段；画出来的线不变，点数少得多。

```python
join_equal(begin: 'np.ndarray', stop: 'np.ndarray', values: 'np.ndarray') -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。各段的起；stop (np.ndarray): 各段的止；values (np.ndarray): 各段的取值。|
|`stop`|np.ndarray|是|无|位置或关键字。stop (np.ndarray): 各段的止|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 各段的取值。|

### 返回说明

合并后的同样三个数组。

### 异常说明

无。

返回类型：tuple。

源码：[`src/chronaxis/report/curves.py:210`](../../../src/chronaxis/report/curves.py#L210)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-drawn_as_states"></a>
## `drawn_as_states`

这些取值按状态的文字分行画，还是按数值画。

```python
drawn_as_states(signal: CurveSignal, values: 'np.ndarray') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|[CurveSignal](chronaxis.report.curves.md#api-CurveSignal)|是|无|位置或关键字。信号；values (np.ndarray): 要画的取值。|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 要画的取值。|

### 返回说明

是不是按状态画；没有取值表的为False。

### 异常说明

无。规则: 出现过的取值里，取值表里有的种数不少于没有的。enum与bool信号总是；一般的状态信号也是，个别没列在表里的状态写它的数；取值表只给几个特殊的数起了名字的测量值（例如65535表示无效），多半不是。

返回类型：bool。

源码：[`src/chronaxis/report/curves.py:221`](../../../src/chronaxis/report/curves.py#L221)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-reduce_steps"></a>
## `reduce_steps`

点太多时压缩：把时间轴分成CURVE_SPANS段，数值信号每段留最小值与最大值各一个，状态类信号每段留下出现过的每一个状态。

```python
reduce_steps(begin: 'np.ndarray', stop: 'np.ndarray', values: 'np.ndarray', start_ns: int, end_ns: int, states: bool=False) -> tuple
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。各段的起，按时间先后。|
|`stop`|np.ndarray|是|无|位置或关键字。各段的止。|
|`values`|np.ndarray|是|无|位置或关键字。各段的取值。|
|`start_ns`|int|是|无|位置或关键字。图的开始。|
|`end_ns`|int|是|无|位置或关键字。图的结束。|
|`states`|bool|否|False|位置或关键字。是不是按状态画。|

### 返回说明

同样三个数组；不超过CURVE_POINTS个时原样返回。

### 异常说明

无。规则: 同一段里按出现的先后，各取第一次出现的那个，所以整条曲线的最大值、最小值不变；头尾两个总是留着。断口不短于两段时，它前后的两个也留着；更短的断口在图上不到两个像素，当作接着的。数值信号至多CURVE_POINTS个：一个留下的断口至少盖住一整段，那一段没有别的点。

返回类型：tuple。

源码：[`src/chronaxis/report/curves.py:234`](../../../src/chronaxis/report/curves.py#L234)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-CurveLine"></a>
## `CurveLine`

一条压缩好、可以画的曲线。

```python
class CurveLine(Record)
```

继承关系：[Record](chronaxis.report.page.md#api-Record)。下表列本类声明的字段；基类字段及其约束见对应类型链接。

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|类成员，不作为构造参数填写|无|各段的起（纳秒）。|
|`stop`|np.ndarray|类成员，不作为构造参数填写|无|各段的止。|
|`values`|np.ndarray|类成员，不作为构造参数填写|无|各段的取值。|
|`states`|bool|类成员，不作为构造参数填写|False|是不是按状态画，见drawn_as_states。|

源码：[`src/chronaxis/report/curves.py:273`](../../../src/chronaxis/report/curves.py#L273)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-curve_line"></a>
## `curve_line`

把held_steps给出的各段合并、压缩成一条可以画的曲线。

```python
curve_line(signal: CurveSignal, steps: tuple, start_ns: int, end_ns: int) -> CurveLine
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signal`|[CurveSignal](chronaxis.report.curves.md#api-CurveSignal)|是|无|位置或关键字。信号；steps (tuple): (起, 止, 取值)三个数组；start_ns (int): 图的开始；end_ns (int): 图的结束。|
|`steps`|tuple|是|无|位置或关键字。steps (tuple): (起, 止, 取值)三个数组|
|`start_ns`|int|是|无|位置或关键字。start_ns (int): 图的开始|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 图的结束。|

### 返回说明

CurveLine。

### 异常说明

无。

返回类型：[CurveLine](chronaxis.report.curves.md#api-CurveLine)。

源码：[`src/chronaxis/report/curves.py:282`](../../../src/chronaxis/report/curves.py#L282)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-x_positions"></a>
## `x_positions`

把一组时间换成横坐标，算式与figures.time_position相同，单位是十分之一像素。

```python
x_positions(times: 'np.ndarray', start_ns: int, end_ns: int) -> 'np.ndarray'
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。范围以内的时间（纳秒）；start_ns (int): 图的开始；end_ns (int): 图的结束。|
|`start_ns`|int|是|无|位置或关键字。start_ns (int): 图的开始|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 图的结束。|

### 返回说明

整数数组。

### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/report/curves.py:292`](../../../src/chronaxis/report/curves.py#L292)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-step_path"></a>
## `step_path`

写成SVG路径：一段横线接一段竖线，断开的地方另起一笔。

```python
step_path(begin: 'np.ndarray', stop: 'np.ndarray', levels: 'np.ndarray', start_ns: int, end_ns: int) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`begin`|np.ndarray|是|无|位置或关键字。各段的起。|
|`stop`|np.ndarray|是|无|位置或关键字。各段的止。|
|`levels`|np.ndarray|是|无|位置或关键字。各段的纵坐标，十分之一像素的整数。|
|`start_ns`|int|是|无|位置或关键字。图的开始。|
|`end_ns`|int|是|无|位置或关键字。图的结束。|

### 返回说明

路径的d属性，例如'M0 250h1000v-50h30'；没有要画的时为空文字。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/curves.py:304`](../../../src/chronaxis/report/curves.py#L304)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-value_ticks"></a>
## `value_ticks`

选纵轴的刻度：间隔是1、2、5乘以10的整数次方，两个到六个。

```python
value_ticks(low: float, high: float) -> list
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`low`|float|是|无|位置或关键字。下边界；high (float): 上边界，大于下边界。|
|`high`|float|是|无|位置或关键字。high (float): 上边界，大于下边界。|

### 返回说明

[(数值, 文字), ...]，从小到大；文字的小数位数都相同。

### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/curves.py:331`](../../../src/chronaxis/report/curves.py#L331)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-line_text"></a>
## `line_text`

虚线右边写的数，放在<text>标签里面。

```python
line_text(value: float) -> str
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|float|是|无|位置或关键字。数值。|

### 返回说明

9个字符以内写得准确时照写，例如1234567；更长的写六位有效数字，鼠标停在上面能看到完整的数。

### 异常说明

无。

返回类型：str。

源码：[`src/chronaxis/report/curves.py:354`](../../../src/chronaxis/report/curves.py#L354)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane"></a>
## `_Pane`

图里的一栏：单位相同的几个数值信号，或一个状态类信号。

```python
_Pane(signals: list, curves: dict, lines: dict, start_ns: int, end_ns: int)
```


源码：[`src/chronaxis/report/curves.py:363`](../../../src/chronaxis/report/curves.py#L363)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-__init__"></a>
### `_Pane.__init__`

定下纵轴与高度。

```python
_Pane.__init__(signals: list, curves: dict, lines: dict, start_ns: int, end_ns: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signals`|list|是|无|位置或关键字。这一栏的CurveSignal。|
|`curves`|dict|是|无|位置或关键字。信号名称到CurveLine。|
|`lines`|dict|是|无|位置或关键字。信号名称到要画虚线的各个数值。|
|`start_ns`|int|是|无|位置或关键字。图的开始。|
|`end_ns`|int|是|无|位置或关键字。图的结束。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/curves.py:366`](../../../src/chronaxis/report/curves.py#L366)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-_head_rows"></a>
### `_Pane._head_rows`

各信号的名称排成几行。

```python
_Pane._head_rows() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

各行的[(横坐标, CurveSignal, 文字), ...]。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/curves.py:398`](../../../src/chronaxis/report/curves.py#L398)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-size"></a>
### `_Pane.size`

整栏的高度，含名称与下面的空。

```python
_Pane.size() -> int
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

像素数。

#### 异常说明

无。

返回类型：int。

源码：[`src/chronaxis/report/curves.py:413`](../../../src/chronaxis/report/curves.py#L413)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-_level"></a>
### `_Pane._level`

一个数值的纵坐标。

```python
_Pane._level(value: float) -> float
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|float|是|无|位置或关键字。数值。|

#### 返回说明

从画图部分的上沿往下多少像素。

#### 异常说明

无。

返回类型：float。

源码：[`src/chronaxis/report/curves.py:417`](../../../src/chronaxis/report/curves.py#L417)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-_levels"></a>
### `_Pane._levels`

各段的纵坐标。

```python
_Pane._levels(values: 'np.ndarray') -> 'np.ndarray'
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`values`|np.ndarray|是|无|位置或关键字。取值。|

#### 返回说明

十分之一像素的整数数组。

#### 异常说明

无。

返回类型：np.ndarray。

源码：[`src/chronaxis/report/curves.py:421`](../../../src/chronaxis/report/curves.py#L421)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Pane-markup"></a>
### `_Pane.markup`

画出这一栏。

```python
_Pane.markup(top: int) -> Iterator
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`top`|int|是|无|位置或关键字。上沿的纵坐标（像素）。|

#### 返回说明

各段标签的迭代器。

#### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/curves.py:427`](../../../src/chronaxis/report/curves.py#L427)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-curve_chart"></a>
## `curve_chart`

画一张曲线图：几栏上下排开，共用下面的时间轴。

```python
curve_chart(signals: list, curves: dict, lines: dict, start_ns: int, end_ns: int, *, dated: bool, label: str, shades: Iterator=iter(())) -> Markup
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`signals`|list|是|无|位置或关键字。要画的CurveSignal，先后即各栏的先后。|
|`curves`|dict|是|无|位置或关键字。信号名称到CurveLine。|
|`lines`|dict|是|无|位置或关键字。信号名称到要画虚线的各个数值。|
|`start_ns`|int|是|无|位置或关键字。图的开始。|
|`end_ns`|int|是|无|位置或关键字。图的结束，大于开始。|
|`dated`|bool|是|无|仅关键字。时间有没有日期，决定刻度写日期时间还是秒数。|
|`label`|str|是|无|仅关键字。图的文字说明，给读屏软件用。|
|`shades`|Iterator|否|iter(())|仅关键字。底色，各块的(颜色, 横坐标, 宽度)，后两个是百分之一像素；先画的在下面。|

### 返回说明

SVG标签。

### 异常说明

无。

返回类型：[Markup](chronaxis.report.page.md#api-Markup)。

源码：[`src/chronaxis/report/curves.py:462`](../../../src/chronaxis/report/curves.py#L462)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Event"></a>
## `_Event`

有图的一个事件。

```python
_Event(start: int, end: 'int | None')
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('number', 'start', 'end', 'where')|依次是：事件表里的编号；起、止时刻（纳秒），止为None表示只有一个时刻；写在时间后面的所在文件。|

源码：[`src/chronaxis/report/curves.py:496`](../../../src/chronaxis/report/curves.py#L496)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Event-__init__"></a>
### `_Event.__init__`



```python
_Event.__init__(start: int, end: 'int | None')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`start`|int|是|无|位置或关键字。开始时刻（纳秒）；end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|
|`end`|int &#124; None|是|无|位置或关键字。end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|

#### 返回说明

None。

#### 异常说明

无；编号与所在文件随后填。

源码：[`src/chronaxis/report/curves.py:501`](../../../src/chronaxis/report/curves.py#L501)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RuleEvents"></a>
## `_RuleEvents`

一个会话里一条规则的有图的事件，与加底色要用的事件起止。

```python
_RuleEvents()
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|类属性|类成员，不作为构造参数填写|('events', 'shades', 'right')|依次是：有图的_Event；加底色的各事件(起, 止)；有图的事件里画得最晚的时刻。|

源码：[`src/chronaxis/report/curves.py:506`](../../../src/chronaxis/report/curves.py#L506)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_RuleEvents-__init__"></a>
### `_RuleEvents.__init__`



```python
_RuleEvents.__init__()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/curves.py:511`](../../../src/chronaxis/report/curves.py#L511)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts"></a>
## `EventCharts`

报告里“Event charts”一块：逐个收下事件，拼页面时画图；也是页面的部件（has_content、write）。

```python
EventCharts(facts: 'RunFacts')
```


源码：[`src/chronaxis/report/curves.py:516`](../../../src/chronaxis/report/curves.py#L516)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-__init__"></a>
### `EventCharts.__init__`

还没有事件。

```python
EventCharts.__init__(facts: 'RunFacts')
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`facts`|RunFacts|是|无|位置或关键字。运行结束时取好的事实，curves不为None、span不为None。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/report/curves.py:519`](../../../src/chronaxis/report/curves.py#L519)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-add"></a>
### `EventCharts.add`

收下一个事件，当时就定下它有没有图：每条规则取最前面的几个。

```python
EventCharts.add(session: tuple, rule: str, start: int, end: 'int | None') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|tuple|是|无|位置或关键字。所在的会话；rule (str): 规则名称；start (int): 开始时刻（纳秒）；end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|
|`rule`|str|是|无|位置或关键字。rule (str): 规则名称|
|`start`|int|是|无|位置或关键字。start (int): 开始时刻（纳秒）|
|`end`|int &#124; None|是|无|位置或关键字。end (int &#124; None): 结束时刻，只有一个时刻的事件为None。|

#### 返回说明

None；有图时waiting是这个事件。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/curves.py:528`](../../../src/chronaxis/report/curves.py#L528)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-_range"></a>
### `EventCharts._range`

一个事件的图从什么时候画到什么时候。

```python
EventCharts._range(event: _Event) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`event`|[_Event](chronaxis.report.curves.md#api-_Event)|是|无|位置或关键字。这个事件。|

#### 返回说明

(开始, 结束)，纳秒。

#### 异常说明

无。

只画有数据、又在时间范围以内的部分；前后都不画、又只有一个时刻的事件，各加半秒才有宽度。

返回类型：tuple。

源码：[`src/chronaxis/report/curves.py:553`](../../../src/chronaxis/report/curves.py#L553)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-linked"></a>
### `EventCharts.linked`

给事件表的一行加上链接，并记下这个事件的编号与所在文件。只在waiting不为None时调用。

```python
EventCharts.linked(cells: list, index: int, where: 'tuple | None') -> list
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`cells`|list|是|无|位置或关键字。这一行各格的内容；index (int): 编号在第几格；where (tuple &#124; None): 所在文件与文件内时间在第几格，没有这两列时为None。|
|`index`|int|是|无|位置或关键字。index (int): 编号在第几格|
|`where`|tuple &#124; None|是|无|位置或关键字。where (tuple &#124; None): 所在文件与文件内时间在第几格，没有这两列时为None。|

#### 返回说明

换好的一行，原来的不变。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/curves.py:561`](../../../src/chronaxis/report/curves.py#L561)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-table_note"></a>
### `EventCharts.table_note`

写在事件表下面的一句话：哪些事件有图。

```python
EventCharts.table_note() -> 'str | None'
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

一句话；一个有图的都没有，或曲线的数据已经放弃时为None。

#### 异常说明

无。

返回类型：str &#124; None。

源码：[`src/chronaxis/report/curves.py:574`](../../../src/chronaxis/report/curves.py#L574)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-has_content"></a>
### `EventCharts.has_content`

有没有要画的事件。

```python
EventCharts.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/curves.py:585`](../../../src/chronaxis/report/curves.py#L585)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-drawn_rules"></a>
### `EventCharts.drawn_rules`

有图的各规则。

```python
EventCharts.drawn_rules() -> list
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

RuleCurves的列表，先后照配置。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/report/curves.py:589`](../../../src/chronaxis/report/curves.py#L589)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-set_titles"></a>
### `EventCharts.set_titles`

交来写会话小标题的函数。

```python
EventCharts.set_titles(title: 'Callable') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`title`|Callable|是|无|位置或关键字。参数是会话，返回小标题；只有一个会话时返回None。|

#### 返回说明

None。

#### 异常说明

无。

返回类型：None。

源码：[`src/chronaxis/report/curves.py:594`](../../../src/chronaxis/report/curves.py#L594)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-write"></a>
### `EventCharts.write`

写出目录与各张图。

```python
EventCharts.write(handle: 'TextIO') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None。

#### 异常说明

句柄的写入错误原样传出。整理结果表的途中曲线的数据被放弃（额度要让给结果），或者画到一半读不出留下的取值时，已经写进表里的链接仍要有去处：没有图的事件各留一个位置，写明原因；曲线不影响分析的其他结果。

返回类型：None。

源码：[`src/chronaxis/report/curves.py:598`](../../../src/chronaxis/report/curves.py#L598)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-EventCharts-_figure"></a>
### `EventCharts._figure`

画一个事件。

```python
EventCharts._figure(reader: 'CurveReader', rule: str, event: _Event, shades: 'np.ndarray') -> str
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`reader`|CurveReader|是|无|位置或关键字。读取值的对象。|
|`rule`|str|是|无|位置或关键字。规则名称。|
|`event`|[_Event](chronaxis.report.curves.md#api-_Event)|是|无|位置或关键字。这个事件。|
|`shades`|np.ndarray|是|无|位置或关键字。这条规则记住的各事件(起, 止)，止等于起的只有一个时刻。|

#### 返回说明

<figure>标签一段，锚点是事件编号。

#### 异常说明

OSError为读不出留下的取值。

返回类型：str。

源码：[`src/chronaxis/report/curves.py:636`](../../../src/chronaxis/report/curves.py#L636)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_shade_blocks"></a>
## `_shade_blocks`

一张图里各事件的底色，这张图自己的事件颜色更深，画在最上面。

```python
_shade_blocks(events: 'np.ndarray', own_start: int, own_end: int, start_ns: int, end_ns: int) -> Iterator
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`events`|np.ndarray|是|无|位置或关键字。这条规则的各事件(起, 止)。|
|`own_start`|int|是|无|位置或关键字。这个事件的开始。|
|`own_end`|int|是|无|位置或关键字。这个事件的结束；与开始相同表示只有一个时刻。|
|`start_ns`|int|是|无|位置或关键字。图的开始。|
|`end_ns`|int|是|无|位置或关键字。图的结束。|

### 返回说明

各块的(颜色, 横坐标, 宽度)，后两个是百分之一像素；只有一个时刻的事件画成两个像素宽。

### 异常说明

无。

返回类型：Iterator。

源码：[`src/chronaxis/report/curves.py:662`](../../../src/chronaxis/report/curves.py#L662)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-whole_line"></a>
## `whole_line`

一个信号在整段记录里的曲线；分块算，占的内存与记录长短无关。

```python
whole_line(chunks: Iterator, signal: CurveSignal, start_ns: int, end_ns: int) -> CurveLine
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunks`|Iterator|是|无|位置或关键字。各块取值（CURVE_RECORD），连起来是整段记录；signal (CurveSignal): 信号；start_ns (int): 图的开始；end_ns (int): 图的结束。|
|`signal`|[CurveSignal](chronaxis.report.curves.md#api-CurveSignal)|是|无|位置或关键字。signal (CurveSignal): 信号|
|`start_ns`|int|是|无|位置或关键字。start_ns (int): 图的开始|
|`end_ns`|int|是|无|位置或关键字。end_ns (int): 图的结束。|

### 返回说明

CurveLine。

### 异常说明

chunks的异常原样传出。规则: 每块先压缩一次，合起来再压缩一次；第二次的分段与第一次相同，所以每段的最大值、最小值与一次压缩时相同。有取值表的信号，只要有一块不能按状态画，整条就按数值画。

返回类型：[CurveLine](chronaxis.report.curves.md#api-CurveLine)。

源码：[`src/chronaxis/report/curves.py:684`](../../../src/chronaxis/report/curves.py#L684)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Overview"></a>
## `Overview`

整段记录的总览，也是页面的部件：全部事件图用到的信号，与事件时间线用同一个时间范围、同一个宽度，上下对齐。

```python
Overview(charts: EventCharts)
```


源码：[`src/chronaxis/report/curves.py:706`](../../../src/chronaxis/report/curves.py#L706)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Overview-__init__"></a>
### `Overview.__init__`

记下画什么。

```python
Overview.__init__(charts: EventCharts)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`charts`|[EventCharts](chronaxis.report.curves.md#api-EventCharts)|是|无|位置或关键字。已经收下全部事件。|

#### 返回说明

None。

#### 异常说明

无；写页面时才读取值。

源码：[`src/chronaxis/report/curves.py:709`](../../../src/chronaxis/report/curves.py#L709)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Overview-has_content"></a>
### `Overview.has_content`

有没有要画的信号。

```python
Overview.has_content() -> bool
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

bool；没有事件图，或曲线的数据已经放弃时为False。

#### 异常说明

无。

返回类型：bool。

源码：[`src/chronaxis/report/curves.py:718`](../../../src/chronaxis/report/curves.py#L718)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-Overview-write"></a>
### `Overview.write`

画出总览。

```python
Overview.write(handle: 'TextIO') -> None
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`handle`|TextIO|是|无|位置或关键字。可写文字的句柄。|

#### 返回说明

None；读不出留下的取值时只写一句原因。

#### 异常说明

句柄的写入错误原样传出。

返回类型：None。

源码：[`src/chronaxis/report/curves.py:722`](../../../src/chronaxis/report/curves.py#L722)（行号对应 Chronaxis 0.7.0 源码）。
