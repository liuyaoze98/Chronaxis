# `chronaxis.execution.column_session`

会话级计算的按列驱动：一批报文一次算完“最新值、表达式、有效截止”，再成批交给各累计器（PERF-COL-01阶段B）。

要解决的问题：原会话循环对每个同一时刻组依次做三件事——把组内样本提交到最新值状态、让每个计算项的
表达式各求值一次、把求值结果逐点交给累计器。十个真实BLF上，这三步合计占主进程耗时的八成以上。
本模块把同一批报文的这三步改成按列计算，交给累计器的驱动点与原循环逐项相同，所以结果文件不变。

输入：读取器按块交来的CANColumnChunk（经RawSignalGroups.column_updates整理成“每个信号在哪些行更新”）。
输出：对每个会话级计算项调用累计器的按列入口consume_columns（累计器声明支持时），否则调用原有的consume；
    失效通知仍用expire_at。结束时把各信号的最后一次更新装回最新值状态，供原有的结束处理
    （来源末端的尾段结算）照常使用。
处理步骤：
1. 归一化：每个信号的原值列按normalize_reference的检查顺序整列算出“是否有效、无效原因、数值”。
2. 同一时刻处理：同一时刻的多条报文并成一组；同一信号在一组内出现多次时按原同一时刻政策处理
   （事实不同且政策为error时报同样的错；否则取序号最大的一条）。
3. 最新值：对每个信号求“截至每一组的最近一次更新”，再按有效期判断该组时刻是否仍然可用。
4. 表达式：按与逐点参考核相同的规则整列计算数值、有效性和无效原因，并算出每个驱动点的有效截止
   和“依赖中途失效”的时刻。
5. 交付：按原顺序把驱动点成批交给累计器；失效通知并入上一驱动点的截止。
   - 实际间隔下的积分、时长、时间极值、时间加权均值有按列入口：整批数组直接交给累计器，不为每个点建对象。
   - 其余（固定或DBC间隔、样本类统计）走逐点入口：批的切分对齐累计器的结算节拍，使每次结算时
     缓冲区内容与逐组处理时完全相同。

规则与事件范围计算（阶段C）：
6. 事件范围计算的“必要计算历史”按列写入：每个表达式流的驱动点整批写进同一种记录格式的暂存文件。
7. 规则的条件点整列生成：每个时间组一个点，加上两组之间“依赖到期”和“持续时长刚好确认”两种时刻的点、
   观测起点和终点，内容与次序同逐组处理；整批交给检测器（NumPy检测器直接接收各列，参考检测器
   分小批还原成条件点对象后逐点推进），事件按原顺序交付。事件范围回读时，支持按列入口的统计器
   按块接收历史数组。

适用范围由column_session_applies判断，不适用的计划仍走原逐组循环：
- 参考或NumPy后端；只有一个来源：按块读取的原始报文来源，或信号表、内存来源（它们交来的信号批
  已经归一化，由receive_series按读取进度整理成同样的更新段）；没有导出、诊断、变换、逐消息计算等逐组消费者。
  事件时长或窗口按固定间隔、DBC周期推进时要用“驱动时刻索引”（驱动信号每次到达的实际时刻）：
  每批把驱动信号有更新的各组时刻整列写入；事件时长还要知道“逐组处理到这一组时索引里有什么”，
  这样的计划一律逐点重放，由_PacedIndexes在查询前把截至当前组的时刻补写进去（D9）。
- 规则可以有多条，条件不含where。每条都满足RecordRuleTimeline.column_capable（单条件、实际间隔、
  没有防抖等）时，条件点整批生成、整批推进；只要有一条不满足（防抖、迟滞、报警时长、开始结束、
  window_delta、按固定间隔或DBC周期推进、声明了分析范围），或计划里有序列，全部规则改为“逐点重放”：
  规则原来的时间线对象照原循环的次序逐组推进，只是条件的取值不再现场求，而是取自整批算好的数组
  （见_advance_replay）。重放时，条件点与上一个完全相同、又没到检测器等待的截止的时间组不交给规则
  （这样的点不会改变检测器的状态，见RecordRuleTimeline.quiet_capable）；按固定间隔或DBC周期推进的规则、
  window_delta以及带这类序列的计划每一组都照常交。报警时长按固定间隔或DBC周期累计的规则，
  重放时在每组的组前推进之后登记驱动报文的到达（同原循环的clock_group，D10）。
- 状态中的信号不要求原码（只提供更新时间的纯时钟信号不限）；表达式不含where、宿主函数和原码函数。
- 规则条件里可以有时间比较（TIME-COND-01）：每行的真假由切点整列算出；切点与依赖到期一样作截止候选，
  两组之间在切点上照样补条件点，时间比较恰在某一时刻变值的点算作更新，结果与逐组循环相同。

表达式分两部分求值，每一行的结果都与逐点求值相同：
- 整列子集（FLOAT64与BOOL信号名、可精确表示的数值常量、浮点四则、取负、绝对值、单位换算、浮点比较、
  与或非）直接用数组运算；
- 其余子树（整数与枚举信号，整数运算与比较，枚举比较，查表，数学函数等）由_Leaf处理：把各行的输入组合去重，
  每种组合调用一次本会话后端的原逐点求值核，结果按行铺开。整数、枚举、布尔信号的取值种类通常很少，
  所以求值核的调用次数远少于行数。

约束：
- 每批的最后一个时间组留到下一批到来或读取结束时才处理：读取结束后来源末端才已知，
  它只影响最后一组的截止和失效判断。
- 有效期判断写成“查询时刻不早于样本时间加有效期”，并先确认该和在int64内，整列计算不会溢出。
- 临时数组按批申请预算、处理完即退；不保存历史。

这是模块参考。日常调用先查[公开API索引](../api.md)；下划线对象和嵌套函数供维护者查阅。签名来自固定源码，公开类构造签名经实际Python接口核对。

## 相关类型

[AnalysisError](chronaxis.results.errors.md#api-AnalysisError)、[D](chronaxis.core.types.md#api-SignalDType)、[PointProgram](chronaxis.core.expression_point.md#api-PointProgram)、[QualityFlag（源码别名Q）](chronaxis.core.types.md#api-QualityFlag)、[RecordTimeIndexes](chronaxis.execution.record_time_indexes.md#api-RecordTimeIndexes)、[ResultClosedError](chronaxis.results.errors.md#api-ResultClosedError)、[TickColumns](chronaxis.core.temporal_numpy.md#api-TickColumns)

## 对象导航

|对象|用途|
|---|---|
|[`_float_constant`](#api-_float_constant)|判断一个常量节点能否作为整列程序里的浮点常量。|
|[`_float_operand`](#api-_float_operand)|判断一个子节点能否作为浮点运算的操作数。|
|[`_Leaf`](#api-_Leaf)|整列程序里“原样求值”的一片子树：各行的输入组合去重后，每种组合调用一次原逐点求值核，再按行铺开。|
|[`_Leaf.__init__`](#api-_Leaf-__init__)|记下子树、它的依赖和求值核。|
|[`_Leaf._result`](#api-_Leaf-_result)|求一种输入组合的结果。|
|[`_Leaf.__call__`](#api-_Leaf-__call__)|整列求值。|
|[`_compile_array_program`](#api-_compile_array_program)|把一棵表达式树改写成整列程序；整列子集之外的子树交给leaf原样求值。|
|[`_compile_array_program.child`](#api-_compile_array_program-child)|编译一个子节点。|
|[`_compile_array_program.binary`](#api-_compile_array_program-binary)|整列四则运算。|
|[`_compile_array_program.unary`](#api-_compile_array_program-unary)|整列取负或绝对值。|
|[`_compile_array_program.affine`](#api-_compile_array_program-affine)|整列单位换算。|
|[`_compile_array_program.comparison`](#api-_compile_array_program-comparison)|整列浮点比较。|
|[`_compile_array_program.negation`](#api-_compile_array_program-negation)|整列取反；未知保持未知。|
|[`_compile_array_program.logic`](#api-_compile_array_program-logic)|整列三值与或：已知的决断值优先；否则只要有带原因的未知子项，结果就是未知。|
|[`_Moment`](#api-_Moment)|重放时代替最新值状态里的一条样本：规则只看它的时间。|
|[`_Moment.__init__`](#api-_Moment-__init__)||
|[`_Named`](#api-_Named)|重放时代替时间组里的一条样本：序列只看它的信号名。|
|[`_Named.__init__`](#api-_Named-__init__)||
|[`_GroupNames`](#api-_GroupNames)|重放时代替一个时间组：只带时间和“本组更新了哪些驱动信号”。|
|[`_GroupNames.__init__`](#api-_GroupNames-__init__)||
|[`_ReplayState`](#api-_ReplayState)|重放时借给规则时间线的“最新值状态”：只回答某个信号最近一次更新的时间。|
|[`_ReplayState.__init__`](#api-_ReplayState-__init__)||
|[`_ReplayState.get`](#api-_ReplayState-get)|取一个信号截至当前组的最近一次更新。|
|[`_ReplayExpression`](#api-_ReplayExpression)|重放时借给规则时间线的条件表达式：代替DriverExpression回答RecordRuleTimeline._snapshot的查询。|
|[`_ReplayExpression.__init__`](#api-_ReplayExpression-__init__)||
|[`_ReplayExpression._comparisons`](#api-_ReplayExpression-_comparisons)|条件里的时间比较（TIME-COND-01），与原条件相同；规则时间线据此决定要不要询问time_change_at。|
|[`_ReplayExpression.load`](#api-_ReplayExpression-load)|换上新一批的数组。|
|[`_ReplayExpression.evaluate_point_right`](#api-_ReplayExpression-evaluate_point_right)|同DriverExpression.evaluate_point_right。|
|[`_ReplayExpression.actual_update_at`](#api-_ReplayExpression-actual_update_at)|同DriverExpression.actual_update_at。|
|[`_ReplayExpression.time_change_at`](#api-_ReplayExpression-time_change_at)|同DriverExpression.time_change_at：条件里是否有时间比较恰在此刻变值（TIME-COND-01），直接问原条件。|
|[`_Horizons`](#api-_Horizons)|重放时交给事件指标的“各流已到达的最后驱动时刻”，随重放到的组变化。|
|[`_Horizons.__init__`](#api-_Horizons-__init__)||
|[`_Horizons.__contains__`](#api-_Horizons-__contains__)||
|[`_Horizons.__getitem__`](#api-_Horizons-__getitem__)||
|[`_PacedIndexes`](#api-_PacedIndexes)|重放时借给事件时长的“驱动时刻索引”：查询之前先补写截至当前组的驱动时刻。|
|[`_PacedIndexes.__init__`](#api-_PacedIndexes-__init__)|记下真正的索引和本批各驱动的更新位置，进度从本批第一组之前开始。|
|[`_PacedIndexes._sync`](#api-_PacedIndexes-_sync)|把一个驱动不晚于当前组的时刻补写进索引；本批没有这个驱动的更新时什么也不做。|
|[`_PacedIndexes.flush`](#api-_PacedIndexes-flush)|把本批余下的时刻全部写入（批末调用）。|
|[`_PacedIndexes.count`](#api-_PacedIndexes-count)|先补写截至当前组的时刻，再读取该驱动已写的条数。|
|[`_PacedIndexes.last`](#api-_PacedIndexes-last)|先补写截至当前组的时刻，再读取该驱动已写的末时刻。|
|[`_PacedIndexes.at`](#api-_PacedIndexes-at)|先补写截至当前组的时刻，再读取该驱动的一个时刻。|
|[`_PacedIndexes.lower`](#api-_PacedIndexes-lower)|先补写截至当前组的时刻，再找首个不早于time_ns的时刻。|
|[`_PacedIndexes.position`](#api-_PacedIndexes-position)|先补写截至当前组的时刻，再查实际时刻落在哪两条记录之间。|
|[`_PacedIndexes.shift`](#api-_PacedIndexes-shift)|先补写截至当前组的时刻，再按周期偏移记录位置。|
|[`_column_compilable`](#api-_column_compilable)|判断一棵表达式树能否由按列驱动求值。|
|[`_plain_bound`](#api-_plain_bound)|判断一个界限或无效值能否在float64数组上精确比较。|
|[`_Normalizer`](#api-_Normalizer)|一个信号的整列归一化。|
|[`_Normalizer.__init__`](#api-_Normalizer-__init__)|预先算好不随数据变化的部分。|
|[`_Normalizer.columns`](#api-_Normalizer-columns)|归一化一列原值。|
|[`_Normalizer._numpy`](#api-_Normalizer-_numpy)|NumPy后端的归一化：与逐条归组对每个值调用的数组核相同，逐元素结果不随一次交入多少个值而变。|
|[`_Normalizer._packed`](#api-_Normalizer-_packed)|整数、枚举、布尔信号的归一化：原值去重后交给原打包函数，再按行铺开。|
|[`_Normalizer._slow`](#api-_Normalizer-_slow)|逐值调用原归一化。|
|[`column_session_reason`](#api-column_session_reason)|说明一份已建好算子的会话为什么不能改用按列驱动。|
|[`integrals_by_columns`](#api-integrals_by_columns)|只含积分、原本由积分专用通道处理的计划，是否改由按列路径处理（PERF-ROUND3-01）。|
|[`column_session_applies`](#api-column_session_applies)|判断一份已建好算子的会话能否改用按列驱动。|
|[`ColumnSession`](#api-ColumnSession)|借用会话的状态、归组、表达式和累计器，按批驱动它们；自己只拥有批内临时数组的预算。|
|[`ColumnSession.__init__`](#api-ColumnSession-__init__)|记下要驱动的对象并为每个不同的表达式编译整列程序。|
|[`ColumnSession._register`](#api-ColumnSession-_register)|登记一个驱动表达式的整列程序，相同表达式、相同驱动只登记一次。|
|[`ColumnSession._compile`](#api-ColumnSession-_compile)|把一棵表达式树编译成整列程序；整列子集之外的子树用本会话后端的原求值核原样求值。|
|[`ColumnSession._require_open`](#api-ColumnSession-_require_open)|拒绝关闭或失败后的使用。|
|[`ColumnSession.receive`](#api-ColumnSession-receive)|接收读取器交来的一段列块，整理成各信号的更新并归一化后暂存，等本轮读取返回再处理。|
|[`ColumnSession._take_side`](#api-ColumnSession-_take_side)|把只为曲线多读的信号的更新交给曲线，再去掉只有它们的行（HTML-REPORT-01/E2）。|
|[`ColumnSession.receive_series`](#api-ColumnSession-receive_series)|接收信号表或内存来源交来的一批信号列，把已经完整的时间组整理成一段更新暂存。|
|[`ColumnSession._deliver_exports`](#api-ColumnSession-_deliver_exports)|把已收到的各段更新里要导出的样本，按原循环交给导出对象的先后做成样本并交出（PERF-ROUND3-01/G4）。|
|[`ColumnSession._whole_columns`](#api-ColumnSession-_whole_columns)|从收到的各段更新里挑出一些信号，做成整列交接用的各项；不看各信号之间的先后。|
|[`ColumnSession._series_release`](#api-ColumnSession-_series_release)|把等待中的样本里可以放行的部分整理成一段更新，放进暂存。|
|[`ColumnSession._piece_cost`](#api-ColumnSession-_piece_cost)|估算一段已归一化更新占用的内存。|
|[`ColumnSession.process`](#api-ColumnSession-process)|处理已暂存的全部列块；最后一个时间组留到下一次（final为True时一并处理）。|
|[`ColumnSession._join`](#api-ColumnSession-_join)|把若干段更新按到达顺序接成一段。|
|[`ColumnSession._slice`](#api-ColumnSession-_slice)|取出一段更新中[start, stop)行的部分。|
|[`ColumnSession._run`](#api-ColumnSession-_run)|处理一批完整的时间组：同一时刻处理、最新值、表达式求值和交付。|
|[`ColumnSession._run.updated`](#api-ColumnSession-_run-updated)|各组“是否有任一依赖真实更新”，区别于只靠保持值求出的点。|
|[`ColumnSession._advance_ordered`](#api-ColumnSession-_advance_ordered)|推进全部规则，并按逐组处理的次序交付事件、结算事件指标。|
|[`ColumnSession._advance_ordered.horizons`](#api-ColumnSession-_advance_ordered-horizons)|逐组处理完第slot组时各流已到达的最后驱动时刻；slot为-1表示本批开始之前。|
|[`ColumnSession._advance_ordered.ready_slot`](#api-ColumnSession-_advance_ordered-ready_slot)|一个等待中的事件在逐组处理完第几组之后可以结算。|
|[`ColumnSession._advance_ordered.settle`](#api-ColumnSession-_advance_ordered-settle)|把在第limit组之前已经可以结算的等待事件，按逐组处理的先后结算掉。|
|[`ColumnSession._append_history`](#api-ColumnSession-_append_history)|把一个表达式流本批的驱动点按列写入事件范围计算的历史。|
|[`ColumnSession._append_history_points`](#api-ColumnSession-_append_history_points)|把一个表达式流本批的驱动点逐点写入历史，供取值为整数或枚举的流使用。|
|[`ColumnSession._rows_of`](#api-ColumnSession-_rows_of)|取最近更新表中若干组的那几行。|
|[`ColumnSession._snapshot`](#api-ColumnSession-_snapshot)|在给定时刻对规则条件求“当前点”和“右侧保持”两种取值及右侧截止，规则同RecordRuleTimeline._snapshot。|
|[`ColumnSession._cuts_of`](#api-ColumnSession-_cuts_of)|取一个规则条件条目的时间切点（TIME-COND-01）。|
|[`ColumnSession._query`](#api-ColumnSession-_query)|在给定时刻对一个表达式求“当前点”和“右侧保持”两种取值及右侧截止，规则同|
|[`ColumnSession._gaps`](#api-ColumnSession-_gaps)|生成两组之间因依赖到期而出现的条件点，追加到pieces。|
|[`ColumnSession._advance_replay`](#api-ColumnSession-_advance_replay)|逐点重放：各规则原来的时间线对象照原逐组循环的次序推进，条件取值来自整批算好的数组。|
|[`ColumnSession._asked`](#api-ColumnSession-_asked)|一条规则的各个条件表达式迄今被取值的总次数。|
|[`ColumnSession._quiet_reach`](#api-ColumnSession-_quiet_reach)|一条规则从第row组起可以直接跳到第几组（跳过的各组不取样，跳到的那一组照常取样）。|
|[`ColumnSession._quiet_limits`](#api-ColumnSession-_quiet_limits)|算出一条规则在本批里“从第k组起最远可以直接跳到第几组”。|
|[`ColumnSession._truth_codes`](#api-ColumnSession-_truth_codes)|把BOOL表达式若干行的取值编成整数：-1为真，-2为假，未知为它的原因位（非负）。|
|[`ColumnSession._replay_query`](#api-ColumnSession-_replay_query)|重放中对不是时间组的时刻求一次条件：用截至当前组的最近更新，规则同时间组上的求值。|
|[`ColumnSession._scalars`](#api-ColumnSession-_scalars)|把一个表达式若干行的取值做成ScalarValue list。|
|[`ColumnSession._advance_rule`](#api-ColumnSession-_advance_rule)|为一条规则生成本批的全部条件点并交给它，次序和内容与逐组处理相同。|
|[`ColumnSession._blank`](#api-ColumnSession-_blank)|做一行“各信号都还没有观测”的最近更新表。|
|[`ColumnSession._confirmations`](#api-ColumnSession-_confirmations)|在持续条件的候选区间达到确认时长的时刻补上条件点。|
|[`ColumnSession._same_time`](#api-ColumnSession-_same_time)|处理同一信号在同一时刻出现多次的情况，规则与LatestSignalState.apply相同。|
|[`ColumnSession._expiry`](#api-ColumnSession-_expiry)|求每个样本的到期时刻“样本时间加有效期”，并标出它是否仍在int64内。|
|[`ColumnSession._context`](#api-ColumnSession-_context)|求各依赖在给定时刻的取值上下文，规则与DriverExpression._context_at相同。|
|[`ColumnSession._evaluate`](#api-ColumnSession-_evaluate)|对一个表达式求出本批的驱动点和各组的失效时刻，规则与DriverExpression._evaluate_group相同。|
|[`ColumnSession._objects`](#api-ColumnSession-_objects)|把一个表达式本批的驱动点做成逐点入口需要的对象，只在第一次需要时生成。|
|[`ColumnSession._row`](#api-ColumnSession-_row)|取一个表达式本批第index个驱动点的ScalarValue和截止。|
|[`ColumnSession._logical_deadline`](#api-ColumnSession-_logical_deadline)|含与或的BOOL表达式的截止：依次看各候选时刻，输出第一次变成未知或变值的时刻就是截止。|
|[`ColumnSession._time_deadline`](#api-ColumnSession-_time_deadline)|含时间比较的条件的右侧截止（TIME-COND-01），逐行等于DriverExpression._time_deadline。|
|[`ColumnSession._deliver`](#api-ColumnSession-_deliver)|把一个计算项本批的驱动点按原顺序交给累计器。|
|[`ColumnSession._span_fits`](#api-ColumnSession-_span_fits)|判断累计器留下的左端点到本批末点的时间跨度能否用按列入口。|
|[`ColumnSession._merged_columns`](#api-ColumnSession-_merged_columns)|取一个表达式本批驱动点的五个数组，并把每个点之后的失效通知并入它的截止。|
|[`ColumnSession._cuts`](#api-ColumnSession-_cuts)|把分段最小值做成逐点入口用的list。|
|[`ColumnSession._segment_minimum`](#api-ColumnSession-_segment_minimum)|求每段组范围内失效时刻的最小值。|
|[`ColumnSession._merged`](#api-ColumnSession-_merged)|把失效通知并入截止。|
|[`ColumnSession._expire`](#api-ColumnSession-_expire)|向累计器发一次失效通知。|
|[`ColumnSession._install`](#api-ColumnSession-_install)|读取结束后把各信号的最后一次更新装回最新值状态，供原有的结束处理查询。|
|[`ColumnSession.closed`](#api-ColumnSession-closed)|是否已关闭。|
|[`ColumnSession.close`](#api-ColumnSession-close)|退还自己的预算；借用的状态、归组和累计器由会话关闭。|

<details><summary>导入与重导出来源（展开）</summary>

```python
from bisect import bisect_left, bisect_right
from ..core import expression_reference
from ..core.expression_point import PointProgram
from ..core.normalize_numpy import normalize_numpy
from ..core.numeric import COMPARE_FUNCTIONS, _exact_float
from ..core.numeric_numpy import DTYPES
from ..core.temporal_numpy import TickColumns
from ..core.scalar import _scalar_from_validated_fields
from ..core.types import QualityFlag as Q, SignalDType as D, _QUALITY_BY_MASK
from ..results.budget import _reserve_owned_ram, _release_owned_ram
from ..results.errors import AnalysisError, ResultClosedError
from ..sources.packing import _pack_numeric_columns
from .raw_signal_groups import _reference_scalar
from .record_time_indexes import RecordTimeIndexes
from .record_sample import _record_from_validated_fields
```

</details>

<a id="api-_float_constant"></a>
## `_float_constant`

判断一个常量节点能否作为整列程序里的浮点常量。

```python
_float_constant(node)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。要判断的常量节点。|

### 返回说明

bool；须是int或float字面量且能精确表示为float64，与逐点闭包编译器对常量的要求相同。

### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:98`](../../../src/chronaxis/execution/column_session.py#L98)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_float_operand"></a>
## `_float_operand`

判断一个子节点能否作为浮点运算的操作数。

```python
_float_operand(node)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。浮点运算的一个子节点。|

### 返回说明

bool；可精确表示的数值常量，或输出为FLOAT64的非常量节点。

### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:108`](../../../src/chronaxis/execution/column_session.py#L108)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Leaf"></a>
## `_Leaf`

整列程序里“原样求值”的一片子树：各行的输入组合去重后，每种组合调用一次原逐点求值核，再按行铺开。

用在整列子集之外的节点上：整数与枚举信号名，整数运算与比较，枚举与布尔的相等比较，查表，数学函数等。
求值核与逐组处理用的是同一个（参考后端为expression_reference._evaluate，NumPy后端为PointProgram），
输入的ScalarValue各字段也与逐组处理时相同，所以每一行的结果相同；去重只是少算重复的组合。

```python
_Leaf(node, backend, definitions)
```


源码：[`src/chronaxis/execution/column_session.py:116`](../../../src/chronaxis/execution/column_session.py#L116)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Leaf-__init__"></a>
### `_Leaf.__init__`

记下子树、它的依赖和求值核。

```python
_Leaf.__init__(node, backend, definitions)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。交给原求值核的子树根节点，不含where与宿主函数。|
|`backend`|str|是|无|位置或关键字。'reference'或'numpy'，决定用哪个后端的求值核。|
|`definitions`|dict[str, SignalDefinition]|是|无|位置或关键字。信号名到信号声明的映射。|

#### 返回说明

None。

#### 异常说明

PointProgram的准备错误。

源码：[`src/chronaxis/execution/column_session.py:124`](../../../src/chronaxis/execution/column_session.py#L124)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Leaf-_result"></a>
### `_Leaf._result`

求一种输入组合的结果。

```python
_Leaf._result(row)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`row`|tuple|是|无|位置或关键字。一种输入组合：每个依赖占两项，依次是无效原因（有效时为-1）和取值的64位整数表示（无效时为0）。|

#### 返回说明

(是否有效, 无效原因位, 数值或None, ScalarValue)。

#### 异常说明

求值核的原错误。

源码：[`src/chronaxis/execution/column_session.py:150`](../../../src/chronaxis/execution/column_session.py#L150)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Leaf-__call__"></a>
### `_Leaf.__call__`

整列求值。

```python
_Leaf.__call__(context, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|

#### 返回说明

(valid, quality, values)。values在FLOAT64输出时为float64数组、BOOL输出时为bool数组，其余输出类型为装着ScalarValue的object数组。

#### 异常说明

求值核的原错误。

源码：[`src/chronaxis/execution/column_session.py:182`](../../../src/chronaxis/execution/column_session.py#L182)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program"></a>
## `_compile_array_program`

把一棵表达式树改写成整列程序；整列子集之外的子树交给leaf原样求值。

```python
_compile_array_program(node, leaf)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`node`|ExprNode|是|无|位置或关键字。已校验的表达式节点，不含where与宿主函数。|
|`leaf`|Callable[[ExprNode], [_Leaf](chronaxis.execution.column_session.md#api-_Leaf)]|是|无|位置或关键字。把整列子集之外的子树做成原样求值叶子的函数。|

### 返回说明

callable(context, count)->(valid, quality, values)。context把信号名映射到同样的三元组；valid为bool数组；quality为uint16数组，只在无效处有意义、有效处为0；values在FLOAT64节点为float64数组，在BOOL节点为bool数组，无效处的内容不使用。根节点输出其他类型时返回的是_Leaf，values为装着ScalarValue的object数组。

### 异常说明

leaf的准备错误。整列子集：FLOAT64与BOOL信号名、规则条件里的时间比较、可精确表示的数值常量、浮点四则、取负、绝对值、to_float、单位换算、两侧都是FLOAT64的比较、与或非；除BOOL信号名外与参考后端的逐点闭包编译器（same_frame_integrals）逐项相同。信号名的结果就是它当前的取值，所以BOOL信号名直接取上下文里的列。这些节点的取值规则只依赖各子项的(是否有效, 原因, 取值)，所以子项无论由整列程序还是由leaf算出，组合结果都与整棵树逐点求值相同。

源码：[`src/chronaxis/execution/column_session.py:215`](../../../src/chronaxis/execution/column_session.py#L215)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-child"></a>
### `_compile_array_program.child`

编译一个子节点。

```python
_compile_array_program.child(arg)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`arg`|ExprNode|是|无|位置或关键字。要编译的子节点。|

#### 返回说明

整列程序。

#### 异常说明

同外层。

源码：[`src/chronaxis/execution/column_session.py:232`](../../../src/chronaxis/execution/column_session.py#L232)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-binary"></a>
### `_compile_array_program.binary`

整列四则运算。

```python
_compile_array_program.binary(context, count, left=left, right=right, op=op)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`left`|Callable[[dict, int], tuple]|否|left|位置或关键字。左操作数的整列程序，定义时绑定。|
|`right`|Callable[[dict, int], tuple]|否|right|位置或关键字。右操作数的整列程序，定义时绑定。|
|`op`|str|否|op|位置或关键字。运算名：'add'、'sub'、'mul'或'div'，定义时绑定。|

#### 返回说明

三元组。

#### 异常说明

无；数值失败记为无效原因。

源码：[`src/chronaxis/execution/column_session.py:255`](../../../src/chronaxis/execution/column_session.py#L255)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-unary"></a>
### `_compile_array_program.unary`

整列取负或绝对值。

```python
_compile_array_program.unary(context, count, operand=operand, function=function)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`operand`|Callable[[dict, int], tuple]|否|operand|位置或关键字。操作数的整列程序，定义时绑定。|
|`function`|numpy.ufunc|否|function|位置或关键字。numpy.negative或numpy.abs，定义时绑定。|

#### 返回说明

三元组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:281`](../../../src/chronaxis/execution/column_session.py#L281)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-affine"></a>
### `_compile_array_program.affine`

整列单位换算。

```python
_compile_array_program.affine(context, count, operand=operand, factor=factor, shift=shift)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`operand`|Callable[[dict, int], tuple]|否|operand|位置或关键字。被换算值的整列程序，定义时绑定。|
|`factor`|float|否|factor|位置或关键字。单位换算的乘数，定义时绑定。|
|`shift`|float|否|shift|位置或关键字。单位换算的加数，定义时绑定。|

#### 返回说明

三元组。

#### 异常说明

无；非有限与下溢记为无效原因。

源码：[`src/chronaxis/execution/column_session.py:291`](../../../src/chronaxis/execution/column_session.py#L291)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-comparison"></a>
### `_compile_array_program.comparison`

整列浮点比较。

```python
_compile_array_program.comparison(context, count, left=left, right=right, compare=compare)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`left`|Callable[[dict, int], tuple]|否|left|位置或关键字。比较左侧的整列程序，定义时绑定。|
|`right`|Callable[[dict, int], tuple]|否|right|位置或关键字。比较右侧的整列程序，定义时绑定。|
|`compare`|Callable|否|compare|位置或关键字。该比较运算对应的NumPy函数，定义时绑定。|

#### 返回说明

三元组，values为bool数组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:312`](../../../src/chronaxis/execution/column_session.py#L312)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-negation"></a>
### `_compile_array_program.negation`

整列取反；未知保持未知。

```python
_compile_array_program.negation(context, count, operand=operand)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`operand`|Callable[[dict, int], tuple]|否|operand|位置或关键字。被取反的BOOL子项的整列程序，定义时绑定。|

#### 返回说明

三元组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:325`](../../../src/chronaxis/execution/column_session.py#L325)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_compile_array_program-logic"></a>
### `_compile_array_program.logic`

整列三值与或：已知的决断值优先；否则只要有带原因的未知子项，结果就是未知。

```python
_compile_array_program.logic(context, count, children=children, deciding=deciding)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`context`|dict[str, tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]]|是|无|位置或关键字。信号名到(valid, quality, values)三个等长数组的映射，是各依赖在这些行上的取值。|
|`count`|int|是|无|位置或关键字。行数，即上下文里各数组的长度。|
|`children`|tuple[Callable, ...]|否|children|位置或关键字。各子项的整列程序，定义时绑定。|
|`deciding`|bool|否|deciding|位置或关键字。决断值：“或”为True，“与”为False；定义时绑定。|

#### 返回说明

三元组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:334`](../../../src/chronaxis/execution/column_session.py#L334)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Moment"></a>
## `_Moment`

重放时代替最新值状态里的一条样本：规则只看它的时间。

```python
_Moment(time_ns)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('time_ns',)|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/column_session.py:351`](../../../src/chronaxis/execution/column_session.py#L351)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Moment-__init__"></a>
### `_Moment.__init__`



```python
_Moment.__init__(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。该信号最近一次更新的时间，纳秒。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:356`](../../../src/chronaxis/execution/column_session.py#L356)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Named"></a>
## `_Named`

重放时代替时间组里的一条样本：序列只看它的信号名。

```python
_Named(name)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('name',)|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/column_session.py:361`](../../../src/chronaxis/execution/column_session.py#L361)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Named-__init__"></a>
### `_Named.__init__`



```python
_Named.__init__(name)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。信号名。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:366`](../../../src/chronaxis/execution/column_session.py#L366)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupNames"></a>
## `_GroupNames`

重放时代替一个时间组：只带时间和“本组更新了哪些驱动信号”。

```python
_GroupNames(time_ns, samples)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`__slots__`|tuple[str, ...]|类成员，不作为构造参数填写|('time_ns', 'samples')|限定实例内部可保存的属性名；这些名称是实现布局，调用者不把它们作为配置填写。|

源码：[`src/chronaxis/execution/column_session.py:371`](../../../src/chronaxis/execution/column_session.py#L371)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_GroupNames-__init__"></a>
### `_GroupNames.__init__`



```python
_GroupNames.__init__(time_ns, samples)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。时间组的时间，纳秒。|
|`samples`|tuple[[_Named](chronaxis.execution.column_session.md#api-_Named), ...]|是|无|位置或关键字。本组更新了的驱动信号，每个信号一项。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:376`](../../../src/chronaxis/execution/column_session.py#L376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayState"></a>
## `_ReplayState`

重放时借给规则时间线的“最新值状态”：只回答某个信号最近一次更新的时间。

规则时间线用它判断“本组是不是驱动信号的更新”。按列驱动不逐组更新真正的状态对象，
所以重放期间换成本对象，按当前重放到的组去查最近更新表；重放结束后换回真正的状态。

```python
_ReplayState(owner)
```


源码：[`src/chronaxis/execution/column_session.py:381`](../../../src/chronaxis/execution/column_session.py#L381)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayState-__init__"></a>
### `_ReplayState.__init__`



```python
_ReplayState.__init__(owner)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[ColumnSession](chronaxis.execution.column_session.md#api-ColumnSession)|是|无|位置或关键字。提供“当前组的最近更新表”的按列驱动对象。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:388`](../../../src/chronaxis/execution/column_session.py#L388)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayState-get"></a>
### `_ReplayState.get`

取一个信号截至当前组的最近一次更新。

```python
_ReplayState.get(name)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`name`|str|是|无|位置或关键字。状态中的信号名。|

#### 返回说明

_Moment，从未观测时为None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:392`](../../../src/chronaxis/execution/column_session.py#L392)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression"></a>
## `_ReplayExpression`

重放时借给规则时间线的条件表达式：代替DriverExpression回答RecordRuleTimeline._snapshot的查询。

时间组上的取值（当前点、右侧保持、右侧截止、依赖是否真实更新）取自整批算好的数组；
两组之间的查询（依赖到期、检测器的等待截止、观测起点、声明的范围终点）很少，现场用同一套整列程序
对“截至上一组的最近更新”求一行。两种情况的结果都与DriverExpression在同一时刻的回答相同。

```python
_ReplayExpression(owner, item)
```

### 属性与数据字段

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`_has_where`|bool|类成员，不作为构造参数填写|False|固定为False：按列驱动不接受含where的条件，规则时间线据此不做where专用的处理。|

源码：[`src/chronaxis/execution/column_session.py:406`](../../../src/chronaxis/execution/column_session.py#L406)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-__init__"></a>
### `_ReplayExpression.__init__`



```python
_ReplayExpression.__init__(owner, item)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|[ColumnSession](chronaxis.execution.column_session.md#api-ColumnSession)|是|无|位置或关键字。所属的按列驱动对象；两组之间的查询由它现场求值。|
|`item`|dict|是|无|位置或关键字。该表达式的条目，含run、names、logical、dtype。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:416`](../../../src/chronaxis/execution/column_session.py#L416)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-_comparisons"></a>
### `_ReplayExpression._comparisons`

条件里的时间比较（TIME-COND-01），与原条件相同；规则时间线据此决定要不要询问time_change_at。

```python
_ReplayExpression._comparisons: tuple
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

TimeComparison的tuple，没有时间比较时为空。

#### 异常说明

条目里没有原条件时的原错误。说明: 用到时才从原条件取，构造代理时不要求条目里已有原条件（只查取值的替身条目也能用）。

返回类型：tuple。

源码：[`src/chronaxis/execution/column_session.py:425`](../../../src/chronaxis/execution/column_session.py#L425)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-load"></a>
### `_ReplayExpression.load`

换上新一批的数组。

```python
_ReplayExpression.load(times, points, rights, deadlines, updated)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|list[int]|是|无|位置或关键字。本批各组的时间。|
|`points`|list[ScalarValue]|是|无|位置或关键字。各组的当前点取值。|
|`rights`|list[ScalarValue]|是|无|位置或关键字。各组的右侧保持取值。|
|`deadlines`|list[int &#124; None]|是|无|位置或关键字。各组右侧取值的截止；没有时为None。|
|`updated`|list[bool]|是|无|位置或关键字。各组“依赖是否真实更新”。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:433`](../../../src/chronaxis/execution/column_session.py#L433)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-evaluate_point_right"></a>
### `_ReplayExpression.evaluate_point_right`

同DriverExpression.evaluate_point_right。

```python
_ReplayExpression.evaluate_point_right(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。查询时刻，纳秒。|

#### 返回说明

(点值ScalarValue, 右侧值ScalarValue, 截止int或None)。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:443`](../../../src/chronaxis/execution/column_session.py#L443)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-actual_update_at"></a>
### `_ReplayExpression.actual_update_at`

同DriverExpression.actual_update_at。

```python
_ReplayExpression.actual_update_at(time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。一个完整时间组的时间，纳秒。|

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:454`](../../../src/chronaxis/execution/column_session.py#L454)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_ReplayExpression-time_change_at"></a>
### `_ReplayExpression.time_change_at`

同DriverExpression.time_change_at：条件里是否有时间比较恰在此刻变值（TIME-COND-01），直接问原条件。

```python
_ReplayExpression.time_change_at(time_ns: int) -> bool
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`time_ns`|int|是|无|位置或关键字。分析时间纳秒。|

#### 返回说明

bool。

#### 异常说明

原条件还没有切点时的ValueError。

返回类型：bool。

源码：[`src/chronaxis/execution/column_session.py:459`](../../../src/chronaxis/execution/column_session.py#L459)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Horizons"></a>
## `_Horizons`

重放时交给事件指标的“各流已到达的最后驱动时刻”，随重放到的组变化。

只在取值时按当前组去查，不必每组重建一个dict。

```python
_Horizons(tracks)
```


源码：[`src/chronaxis/execution/column_session.py:467`](../../../src/chronaxis/execution/column_session.py#L467)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Horizons-__init__"></a>
### `_Horizons.__init__`



```python
_Horizons.__init__(tracks)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`tracks`|dict|是|无|位置或关键字。{流键: (本批之前的到达时刻, 各组结束时的到达时刻list)}。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:473`](../../../src/chronaxis/execution/column_session.py#L473)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Horizons-__contains__"></a>
### `_Horizons.__contains__`



```python
_Horizons.__contains__(key)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|Hashable|是|无|位置或关键字。流键。|

#### 返回说明

本对象是否管这个流。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:477`](../../../src/chronaxis/execution/column_session.py#L477)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Horizons-__getitem__"></a>
### `_Horizons.__getitem__`



```python
_Horizons.__getitem__(key)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`key`|Hashable|是|无|位置或关键字。要查询的流键，须是本对象管的流。|

#### 返回说明

逐组处理完第slot组时该流已到达的最后驱动时刻或None。

#### 异常说明

KeyError。

源码：[`src/chronaxis/execution/column_session.py:481`](../../../src/chronaxis/execution/column_session.py#L481)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes"></a>
## `_PacedIndexes`

重放时借给事件时长的“驱动时刻索引”：查询之前先补写截至当前组的驱动时刻。

原循环每处理一个时间组，先把本组里各驱动信号的时刻写进索引，再让事件时长检查“等待中的事件右端
有没有驱动报文了”；事件在某一组交付时，索引里恰好有到这一组为止的时刻。按列驱动一批算完才重放，
所以把本批各驱动“在哪些组有更新”先记在这里，事件时长每次来查时按重放到的组（slot）补写，
索引在每次查询时的内容就与逐组处理到那一刻相同；没有查询时不写，批末一次写完。
slot是重放到的组下标，由重放循环在每组开头设置；-1表示本批第一组之前。

```python
_PacedIndexes(indexes: RecordTimeIndexes, tracks: dict)
```


源码：[`src/chronaxis/execution/column_session.py:487`](../../../src/chronaxis/execution/column_session.py#L487)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-__init__"></a>
### `_PacedIndexes.__init__`

记下真正的索引和本批各驱动的更新位置，进度从本批第一组之前开始。

```python
_PacedIndexes.__init__(indexes: RecordTimeIndexes, tracks: dict)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`indexes`|[RecordTimeIndexes](chronaxis.execution.record_time_indexes.md#api-RecordTimeIndexes)|是|无|位置或关键字。真正的驱动时刻索引；补写和查询都转给它。|
|`tracks`|dict|是|无|位置或关键字。本批各驱动的更新位置，形如{驱动: [有更新的组下标list, 对应时刻int64数组, 已写个数]}；补写时改其中的已写个数。|

#### 返回说明

None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:497`](../../../src/chronaxis/execution/column_session.py#L497)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-_sync"></a>
### `_PacedIndexes._sync`

把一个驱动不晚于当前组的时刻补写进索引；本批没有这个驱动的更新时什么也不做。

```python
_PacedIndexes._sync(driver: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|

#### 返回说明

None。

#### 异常说明

索引的写入或预算错误。

源码：[`src/chronaxis/execution/column_session.py:508`](../../../src/chronaxis/execution/column_session.py#L508)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-flush"></a>
### `_PacedIndexes.flush`

把本批余下的时刻全部写入（批末调用）。

```python
_PacedIndexes.flush()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

索引的写入或预算错误。

源码：[`src/chronaxis/execution/column_session.py:525`](../../../src/chronaxis/execution/column_session.py#L525)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-count"></a>
### `_PacedIndexes.count`

先补写截至当前组的时刻，再读取该驱动已写的条数。

```python
_PacedIndexes.count(driver: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|

#### 返回说明

int。

#### 异常说明

补写时索引的写入或预算错误；驱动未声明时同RecordTimeIndexes.count。

源码：[`src/chronaxis/execution/column_session.py:532`](../../../src/chronaxis/execution/column_session.py#L532)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-last"></a>
### `_PacedIndexes.last`

先补写截至当前组的时刻，再读取该驱动已写的末时刻。

```python
_PacedIndexes.last(driver: str)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|

#### 返回说明

int；还没有写入时为None。

#### 异常说明

补写时索引的写入或预算错误；驱动未声明时同RecordTimeIndexes.last。

源码：[`src/chronaxis/execution/column_session.py:543`](../../../src/chronaxis/execution/column_session.py#L543)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-at"></a>
### `_PacedIndexes.at`

先补写截至当前组的时刻，再读取该驱动的一个时刻。

```python
_PacedIndexes.at(driver: str, index: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|
|`index`|int|是|无|位置或关键字。条目下标，从0起，须小于已写条数。|

#### 返回说明

int，实际时间（纳秒）。

#### 异常说明

补写时索引的写入或预算错误；越界或短读同RecordTimeIndexes.at。

源码：[`src/chronaxis/execution/column_session.py:554`](../../../src/chronaxis/execution/column_session.py#L554)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-lower"></a>
### `_PacedIndexes.lower`

先补写截至当前组的时刻，再找首个不早于time_ns的时刻。

```python
_PacedIndexes.lower(driver: str, time_ns: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|
|`time_ns`|int|是|无|位置或关键字。实际时间（纳秒）。|

#### 返回说明

int，条目下标；已写的时刻都早于time_ns时等于已写条数。

#### 异常说明

补写时索引的写入或预算错误；读取错误同RecordTimeIndexes.lower。

源码：[`src/chronaxis/execution/column_session.py:566`](../../../src/chronaxis/execution/column_session.py#L566)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-position"></a>
### `_PacedIndexes.position`

先补写截至当前组的时刻，再查实际时刻落在哪两条记录之间。

```python
_PacedIndexes.position(driver: str, time_ns: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|
|`time_ns`|int|是|无|位置或关键字。实际时间（纳秒）。|

#### 返回说明

(Fraction记录位置, 是否超出观测)。

#### 异常说明

补写时索引的写入或预算错误；索引为空或读取错误同RecordTimeIndexes.position。

源码：[`src/chronaxis/execution/column_session.py:578`](../../../src/chronaxis/execution/column_session.py#L578)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_PacedIndexes-shift"></a>
### `_PacedIndexes.shift`

先补写截至当前组的时刻，再按周期偏移记录位置。

```python
_PacedIndexes.shift(driver: str, time_ns: int, offset_ns: int, step_ns: int)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`driver`|str|是|无|位置或关键字。驱动名称。|
|`time_ns`|int|是|无|位置或关键字。实际锚点时间（纳秒）。|
|`offset_ns`|int|是|无|位置或关键字。带符号的偏移（纳秒），负数向前、正数向后。|
|`step_ns`|int|是|无|位置或关键字。正的周期（纳秒）。|

#### 返回说明

(实际时刻int, 是否被首尾裁剪)。

#### 异常说明

补写时索引的写入或预算错误；索引为空、周期非法或读取错误同RecordTimeIndexes.shift。

源码：[`src/chronaxis/execution/column_session.py:590`](../../../src/chronaxis/execution/column_session.py#L590)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_column_compilable"></a>
## `_column_compilable`

判断一棵表达式树能否由按列驱动求值。

```python
_column_compilable(root)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|ExprNode|是|无|位置或关键字。已校验的表达式根节点。|

### 返回说明

bool。不含where、宿主函数和原码函数的树都可以：整列子集内的节点整列计算，其余子树原样求值。where的“活动分支”要逐组查询上一组状态，宿主函数的调用次数会因去重而改变，原码要求信号另带一份原始整数，这三种仍走原逐组循环。

### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:605`](../../../src/chronaxis/execution/column_session.py#L605)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_plain_bound"></a>
## `_plain_bound`

判断一个界限或无效值能否在float64数组上精确比较。

```python
_plain_bound(value)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`value`|int &#124; float|是|无|位置或关键字。声明中的界限或无效值；bool、文本等其他类型返回False。|

### 返回说明

bool；float一律可以，int须在正负2的53次方以内。

### 异常说明

无。bool、文本等其他类型返回False，由调用方退回逐值处理。

源码：[`src/chronaxis/execution/column_session.py:623`](../../../src/chronaxis/execution/column_session.py#L623)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer"></a>
## `_Normalizer`

一个信号的整列归一化。

FLOAT64信号，参考后端：逐值结果与normalize_reference加_reference_scalar相同。
FLOAT64信号，NumPy后端：直接调用逐条归组所用的同一个数组归一化核，只是一次交入整列而不是一个值。
整数、枚举、布尔信号：原值去重后交给逐条归组所用的同一个打包函数，再按行铺开；取值列的类型分别是
int64、uint64、int64（枚举存标签在标签域中的位置）和bool。

```python
_Normalizer(definition, backend)
```


源码：[`src/chronaxis/execution/column_session.py:632`](../../../src/chronaxis/execution/column_session.py#L632)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer-__init__"></a>
### `_Normalizer.__init__`

预先算好不随数据变化的部分。

```python
_Normalizer.__init__(definition, backend)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。不要求原码的信号声明。|
|`backend`|str|是|无|位置或关键字。'reference'或'numpy'。|

#### 返回说明

None。

#### 异常说明

无。声明中的界限若不能在float64上精确比较（超过2的53次方的整数），参考后端整列一律退回逐值处理。

源码：[`src/chronaxis/execution/column_session.py:641`](../../../src/chronaxis/execution/column_session.py#L641)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer-columns"></a>
### `_Normalizer.columns`

归一化一列原值。

```python
_Normalizer.columns(mode, column, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`mode`|str|是|无|位置或关键字。取值方式；'clock'表示纯时钟信号，不取值。|
|`column`|numpy.ndarray &#124; list &#124; None|是|无|位置或关键字。原值列：float64数组、int64数组或list；None表示本帧没有该字段。|
|`count`|int|是|无|位置或关键字。行数。|

#### 返回说明

(valid, quality, values)，长度均为count；无效处values为0。

#### 异常说明

mode为'column'时AnalysisError（适用条件已排除，出现即内部错误）；逐值路径沿用原归一化的类型错误。

源码：[`src/chronaxis/execution/column_session.py:662`](../../../src/chronaxis/execution/column_session.py#L662)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer-_numpy"></a>
### `_Normalizer._numpy`

NumPy后端的归一化：与逐条归组对每个值调用的数组核相同，逐元素结果不随一次交入多少个值而变。

```python
_Normalizer._numpy(column, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|numpy.ndarray &#124; list|是|无|位置或关键字。原值列：float64数组、int64数组或list。|
|`count`|int|是|无|位置或关键字。行数。|

#### 返回说明

同columns。

#### 异常说明

原归一化的类型错误。数组列直接交给normalize_numpy；list列（混有None、文本、超大整数等）交给原打包函数按原类型分组。

源码：[`src/chronaxis/execution/column_session.py:721`](../../../src/chronaxis/execution/column_session.py#L721)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer-_packed"></a>
### `_Normalizer._packed`

整数、枚举、布尔信号的归一化：原值去重后交给原打包函数，再按行铺开。

```python
_Normalizer._packed(column, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|numpy.ndarray &#124; list &#124; None|是|无|位置或关键字。原值列；None表示本帧没有该字段，全部按缺值处理。|
|`count`|int|是|无|位置或关键字。行数。|

#### 返回说明

(valid, quality, values)；values的类型见类说明，无效处是打包函数留下的占位。

#### 异常说明

原打包函数的类型错误。打包函数对每个值独立判定，去重不改变任何一行的结果；它也是逐条归组在NumPy后端和枚举信号上调用的函数，参考后端的非枚举信号逐条归组时改用_reference_scalar，两者的取值、有效性和原因相同。去重时区分原值的类型：True与1、1与1.0是不同的原值。

源码：[`src/chronaxis/execution/column_session.py:737`](../../../src/chronaxis/execution/column_session.py#L737)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-_Normalizer-_slow"></a>
### `_Normalizer._slow`

逐值调用原归一化。

```python
_Normalizer._slow(column, count)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`column`|numpy.ndarray &#124; list|是|无|位置或关键字。要逐值归一化的原值列。|
|`count`|int|是|无|位置或关键字。行数。|

#### 返回说明

同columns。

#### 异常说明

原归一化的类型错误。

源码：[`src/chronaxis/execution/column_session.py:767`](../../../src/chronaxis/execution/column_session.py#L767)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-column_session_reason"></a>
## `column_session_reason`

说明一份已建好算子的会话为什么不能改用按列驱动。

```python
column_session_reason(session)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|RecordSessionCalculations|是|无|位置或关键字。已建好算子（完成_prepare_operators）的会话级计算对象；只读取，不读输入。|

### 返回说明

None表示可以按列驱动；否则是一个简短的原因标签，供测试和内部核对统计各类计划走了哪条路径。

### 异常说明

无；只读取已建好的对象，不读输入。

源码：[`src/chronaxis/execution/column_session.py:782`](../../../src/chronaxis/execution/column_session.py#L782)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-integrals_by_columns"></a>
## `integrals_by_columns`

只含积分、原本由积分专用通道处理的计划，是否改由按列路径处理（PERF-ROUND3-01）。

```python
integrals_by_columns(plan: 'AnalysisPlan') -> bool
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`plan`|AnalysisPlan|是|无|位置或关键字。plan为已选定后端的计划（AnalysisPlan）。|

### 返回说明

bool。True时运行不走文件面积并行、组点并行和同帧直接积分这三条专用通道，计划检查与explain也按普通路径说明读取进程和暂存。

### 异常说明

无；只看计划本身，不读输入。依据: 十个真实BLF上按列路径比专用通道快两到三倍（按时间排与按先后读都是），十个ASC上快约一成，结果相同。条件: 专用通道本来适用（direct_integral_inputs，它已排除规则、窗口、导出、诊断与逐消息计算）；按列读取与按列驱动的开关都开着；只有一个来源；各积分表达式都能整列求值。环境变量CHRONAXIS_DIRECT_INTEGRALS=1时返回False，保留专用通道，供对照测量和专用通道自己的测试使用。

返回类型：bool。

源码：[`src/chronaxis/execution/column_session.py:874`](../../../src/chronaxis/execution/column_session.py#L874)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-column_session_applies"></a>
## `column_session_applies`

判断一份已建好算子的会话能否改用按列驱动。

```python
column_session_applies(session)
```

### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|RecordSessionCalculations|是|无|位置或关键字。已建好算子（完成_prepare_operators）的会话级计算对象。|

### 返回说明

bool。True时全部会话级计算项由ColumnSession驱动；False时保持原逐组循环。

### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:895`](../../../src/chronaxis/execution/column_session.py#L895)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession"></a>
## `ColumnSession`

借用会话的状态、归组、表达式和累计器，按批驱动它们；自己只拥有批内临时数组的预算。

```python
ColumnSession(session)
```


源码：[`src/chronaxis/execution/column_session.py:905`](../../../src/chronaxis/execution/column_session.py#L905)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-__init__"></a>
### `ColumnSession.__init__`

记下要驱动的对象并为每个不同的表达式编译整列程序。

```python
ColumnSession.__init__(session)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`session`|RecordSessionCalculations|是|无|位置或关键字。column_session_applies返回True的会话级计算对象。|

#### 返回说明

None。

#### 异常说明

预算或编译错误；构造失败时没有需要另行清理的子资源。

源码：[`src/chronaxis/execution/column_session.py:908`](../../../src/chronaxis/execution/column_session.py#L908)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_register"></a>
### `ColumnSession._register`

登记一个驱动表达式的整列程序，相同表达式、相同驱动只登记一次。

```python
ColumnSession._register(expression)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`expression`|DriverExpression &#124; None|是|无|位置或关键字。要登记的驱动表达式；None时不登记。|

#### 返回说明

程序表的键，或None。

#### 异常说明

编译错误。

源码：[`src/chronaxis/execution/column_session.py:1045`](../../../src/chronaxis/execution/column_session.py#L1045)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_compile"></a>
### `ColumnSession._compile`

把一棵表达式树编译成整列程序；整列子集之外的子树用本会话后端的原求值核原样求值。

```python
ColumnSession._compile(root)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`root`|ExprNode|是|无|位置或关键字。表达式根节点。|

#### 返回说明

callable(context, count)->(valid, quality, values)。

#### 异常说明

编译错误。

源码：[`src/chronaxis/execution/column_session.py:1063`](../../../src/chronaxis/execution/column_session.py#L1063)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_require_open"></a>
### `ColumnSession._require_open`

拒绝关闭或失败后的使用。

```python
ColumnSession._require_open()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

ResultClosedError。

源码：[`src/chronaxis/execution/column_session.py:1071`](../../../src/chronaxis/execution/column_session.py#L1071)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-receive"></a>
### `ColumnSession.receive`

接收读取器交来的一段列块，整理成各信号的更新并归一化后暂存，等本轮读取返回再处理。

```python
ColumnSession.receive(chunk, projection)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`chunk`|CANColumnChunk|是|无|位置或关键字。读取器交来的一段列块。|
|`projection`|CANUpdateProjection|是|无|位置或关键字。本次读取的报文投影，用来把报文字段对应到信号。|

#### 返回说明

None。

#### 异常说明

归组整理的身份、时间错误，归一化的类型错误，或预算错误；失败后不可继续使用。

源码：[`src/chronaxis/execution/column_session.py:1076`](../../../src/chronaxis/execution/column_session.py#L1076)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_take_side"></a>
### `ColumnSession._take_side`

把只为曲线多读的信号的更新交给曲线，再去掉只有它们的行（HTML-REPORT-01/E2）。

```python
ColumnSession._take_side(times: 'np.ndarray', sequences: 'np.ndarray', updates: list) -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|np.ndarray|是|无|位置或关键字。这一批各行的时刻（分析时间的纳秒），RawSignalGroups.column_updates返回的第一项。|
|`sequences`|np.ndarray|是|无|位置或关键字。各行在来源里的先后序号，与times等长，返回的第二项。|
|`updates`|list|是|无|位置或关键字。各信号的更新，返回的第三项；每项是(定义, 来源引用, 取值方式, 所在的行, 取值列)。|

#### 返回说明

去掉以后的同样三项；分析拿到的行因此与不画曲线时完全相同。

#### 异常说明

归一化的类型错误。

返回类型：tuple。

源码：[`src/chronaxis/execution/column_session.py:1111`](../../../src/chronaxis/execution/column_session.py#L1111)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-receive_series"></a>
### `ColumnSession.receive_series`

接收信号表或内存来源交来的一批信号列，把已经完整的时间组整理成一段更新暂存。

```python
ColumnSession.receive_series(batch)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`batch`|SignalBatch|是|无|位置或关键字。来源适配器已校验的一批信号列，各列已按信号声明归一化。|

#### 返回说明

None。

#### 异常说明

ValueError为来源在已放行的时间组之后又交来不晚于它的样本；预算错误；失败后不可继续使用。放行规则与逐组循环所用的BatchSignalGroups相同：批里带读取进度时，时间不晚于进度的样本可以放行，但迄今最大时间的那一组要留到出现更晚的样本或读取结束（同一时刻的其他信号可能还没到）；没有读取进度的批只存不放。

源码：[`src/chronaxis/execution/column_session.py:1135`](../../../src/chronaxis/execution/column_session.py#L1135)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_deliver_exports"></a>
### `ColumnSession._deliver_exports`

把已收到的各段更新里要导出的样本，按原循环交给导出对象的先后做成样本并交出（PERF-ROUND3-01/G4）。

```python
ColumnSession._deliver_exports()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

导出对象与预算的原错误。原循环里一个时刻组的样本按报文到达的先后排列，一条报文生成的几个样本按它的安排次序排列；同一时刻的重复报文各自都有样本（同一时刻政策只管计算用哪个值，不影响导出）。这里按“行位置、行内次序”排出同样的先后。样本的取值、有效性与原因取自归一化后的各列，与原循环逐条归一化的结果相同。

源码：[`src/chronaxis/execution/column_session.py:1178`](../../../src/chronaxis/execution/column_session.py#L1178)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_whole_columns"></a>
### `ColumnSession._whole_columns`

从收到的各段更新里挑出一些信号，做成整列交接用的各项；不看各信号之间的先后。

```python
ColumnSession._whole_columns(rows: list, names: 'Collection') -> list
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`rows`|list|是|无|位置或关键字。_export_rows里的各段(时间, 序号, [(更新, 次序), ...])；names (Collection): 要哪些信号。|
|`names`|Collection|是|无|位置或关键字。names (Collection): 要哪些信号。|

#### 返回说明

(信号名, 时间, 是否有效, 取值)的list，按到达先后；“时钟”信号没有取值，都是无效。

#### 异常说明

无。

返回类型：list。

源码：[`src/chronaxis/execution/column_session.py:1227`](../../../src/chronaxis/execution/column_session.py#L1227)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_series_release"></a>
### `ColumnSession._series_release`

把等待中的样本里可以放行的部分整理成一段更新，放进暂存。

```python
ColumnSession._series_release(watermark, keep_last)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`watermark`|int &#124; None|是|无|位置或关键字。读取进度，纳秒；None表示读取已结束、全部放行。|
|`keep_last`|bool|是|无|位置或关键字。True时留下迄今最大时间的那一组，等更晚的样本出现或读取结束。|

#### 返回说明

None。

#### 异常说明

预算错误。一段更新里每个样本占一行，行按时间排列；同一信号的样本保持到达的先后（同一信号同一时刻有多个样本时由_run按同一时刻政策处理，它看的就是这个先后与各样本的序号）。同一时刻不同信号的行谁先谁后不影响结果：各信号的同一时刻处理、最新值和求值都只看本信号的行。

源码：[`src/chronaxis/execution/column_session.py:1236`](../../../src/chronaxis/execution/column_session.py#L1236)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_piece_cost"></a>
### `ColumnSession._piece_cost`

估算一段已归一化更新占用的内存。

```python
ColumnSession._piece_cost(piece)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`piece`|tuple|是|无|位置或关键字。一段已归一化的更新(times, sequences, updates)。|

#### 返回说明

int字节数；时间与序号各8字节，每次更新的行位置、有效性、原因和数值合计按32字节计，另加固定开销。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1286`](../../../src/chronaxis/execution/column_session.py#L1286)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-process"></a>
### `ColumnSession.process`

处理已暂存的全部列块；最后一个时间组留到下一次（final为True时一并处理）。

```python
ColumnSession.process(final)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`final`|bool|是|无|位置或关键字。True表示读取已经结束，最后一个时间组一并处理；False时把它留到下一次。|

#### 返回说明

None。

#### 异常说明

同一时刻冲突、累计器或预算错误；失败后不可继续使用。

源码：[`src/chronaxis/execution/column_session.py:1295`](../../../src/chronaxis/execution/column_session.py#L1295)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_join"></a>
### `ColumnSession._join`

把若干段更新按到达顺序接成一段。

```python
ColumnSession._join(pieces)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`pieces`|list[tuple]|是|无|位置或关键字。若干段更新(times, sequences, updates)，按到达顺序排列。|

#### 返回说明

合并后的一段，结构相同；同一信号的各段合成一项，行位置改成合并后的下标。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1352`](../../../src/chronaxis/execution/column_session.py#L1352)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_slice"></a>
### `ColumnSession._slice`

取出一段更新中[start, stop)行的部分。

```python
ColumnSession._slice(piece, start, stop)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`piece`|tuple|是|无|位置或关键字。一段更新(times, sequences, updates)。|
|`start`|int|是|无|位置或关键字。起始行下标（含）。|
|`stop`|int|是|无|位置或关键字。结束行下标（不含）。|

#### 返回说明

结构相同的一段，行位置相对start；范围内没有更新的信号不出现。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1375`](../../../src/chronaxis/execution/column_session.py#L1375)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_run"></a>
### `ColumnSession._run`

处理一批完整的时间组：同一时刻处理、最新值、表达式求值和交付。

```python
ColumnSession._run(times, sequences, updates, end, final=False)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`times`|numpy.ndarray|是|无|位置或关键字。保留行的时间，int64纳秒。|
|`sequences`|numpy.ndarray|是|无|位置或关键字。保留行的序号，int64。|
|`updates`|list|是|无|位置或关键字。_slice交出的各信号更新。|
|`end`|int &#124; None|是|无|位置或关键字。读取结束后本来源的末端时间，只在最后一批给出；其余为None。|
|`final`|bool|否|False|位置或关键字。True表示这是最后一批。|

#### 返回说明

None。

#### 异常说明

同一时刻冲突、累计器或预算错误。

源码：[`src/chronaxis/execution/column_session.py:1391`](../../../src/chronaxis/execution/column_session.py#L1391)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_run-updated"></a>
### `ColumnSession._run.updated`

各组“是否有任一依赖真实更新”，区别于只靠保持值求出的点。

```python
ColumnSession._run.updated(names)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|tuple[str, ...]|是|无|位置或关键字。依赖的信号名。|

#### 返回说明

bool数组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1482`](../../../src/chronaxis/execution/column_session.py#L1482)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_ordered"></a>
### `ColumnSession._advance_ordered`

推进全部规则，并按逐组处理的次序交付事件、结算事件指标。

```python
ColumnSession._advance_ordered(latest, group_times, end, final, updated, results, reached)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`latest`|dict &#124; None|是|无|位置或关键字。本批的最近更新表：信号名到“截至各组的最近一次更新”各数组的映射；没有新组时为None。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。本批各时间组的时间，int64纳秒；没有新组时为空数组。|
|`end`|int &#124; None|是|无|位置或关键字。读取结束后本来源的末端时间，只在最后一批给出；其余为None。|
|`final`|bool|是|无|位置或关键字。True表示这是最后一批，处理完各规则要收尾。|
|`updated`|Callable[[tuple[str, ...]], numpy.ndarray]|是|无|位置或关键字。给出依赖名元组，返回各组“是否有任一依赖真实更新”的bool数组。|
|`results`|dict &#124; None|是|无|位置或关键字。本批各表达式程序的求值结果，键与构造时登记的程序表相同；没有新组时为None。|
|`reached`|dict|是|无|位置或关键字。{流键: 本批写入之前该流已到达的最后驱动时刻}，供“右端已有驱动点才结算”的判断使用。|

#### 返回说明

None。

#### 异常说明

规则、检测器、事件消费者或事件指标计算的原错误。逐组处理的次序是这样的：处理第k组时，各规则依次提交“上一组及其后间隙”的条件点并交付由此产生的事件（所以一个事件在“晚于它触发时刻的第一组”交付，同组内按规则先后）；每交付一个事件、以及每组把驱动点写进历史之后，都结算一次“右端已有驱动点”的等待事件。检测器在哪个条件点产生事件是确定的：点事件在它的开始时刻，持续事件在它的结束时刻，所以由事件自身就能算出它在第几组交付。这里先让各规则的检测器走完本批，收齐事件，再按（交付所在的组、规则先后、检测先后）排好逐个交付；交付之前把各流“已到达的最后驱动时刻”设成逐组处理到那一刻的值，并先把此前各组里已经可以结算的等待事件按组的先后结算掉。

源码：[`src/chronaxis/execution/column_session.py:1525`](../../../src/chronaxis/execution/column_session.py#L1525)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_ordered-horizons"></a>
### `ColumnSession._advance_ordered.horizons`

逐组处理完第slot组时各流已到达的最后驱动时刻；slot为-1表示本批开始之前。

```python
ColumnSession._advance_ordered.horizons(slot)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`slot`|int|是|无|位置或关键字。组下标；-1表示本批开始之前。|

#### 返回说明

{流键: 时间或None}。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1564`](../../../src/chronaxis/execution/column_session.py#L1564)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_ordered-ready_slot"></a>
### `ColumnSession._advance_ordered.ready_slot`

一个等待中的事件在逐组处理完第几组之后可以结算。

```python
ColumnSession._advance_ordered.ready_slot(item)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|tuple|是|无|位置或关键字。事件指标等待队列里的一项。|

#### 返回说明

组下标（-1表示本批之前就可以）；本批内不能结算时None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1575`](../../../src/chronaxis/execution/column_session.py#L1575)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_ordered-settle"></a>
### `ColumnSession._advance_ordered.settle`

把在第limit组之前已经可以结算的等待事件，按逐组处理的先后结算掉。

```python
ColumnSession._advance_ordered.settle(limit)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`limit`|int|是|无|位置或关键字。组下标（不含）：只结算在这一组之前已经可以结算的等待事件。|

#### 返回说明

None。

#### 异常说明

事件指标计算的原错误。

源码：[`src/chronaxis/execution/column_session.py:1596`](../../../src/chronaxis/execution/column_session.py#L1596)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_append_history"></a>
### `ColumnSession._append_history`

把一个表达式流本批的驱动点按列写入事件范围计算的历史。

```python
ColumnSession._append_history(history, value, condition, flags)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`history`|RecordValueHistory|是|无|位置或关键字。要写入的事件范围计算历史，一个表达式流一份。|
|`value`|dict|是|无|位置或关键字。数值表达式本批的求值结果，即_evaluate的返回值。|
|`condition`|dict &#124; None|是|无|位置或关键字。条件表达式本批的求值结果；该流没有条件时为None。|
|`flags`|numpy.ndarray &#124; None|是|无|位置或关键字。各组“是否有依赖真实更新”的bool数组；该流不记样本更新标志时为None。|

#### 返回说明

None。

#### 异常说明

值和条件的驱动点不一致时ValueError；历史的写入或预算错误。与逐组处理的对应：每组先发失效通知（截断历史里的最后一点），驱动组再追加新点。这里把两个驱动点之间的通知并入前一个点的截止；首个驱动点（含）之前的通知作用于上一批留下的末点。

源码：[`src/chronaxis/execution/column_session.py:1615`](../../../src/chronaxis/execution/column_session.py#L1615)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_append_history_points"></a>
### `ColumnSession._append_history_points`

把一个表达式流本批的驱动点逐点写入历史，供取值为整数或枚举的流使用。

```python
ColumnSession._append_history_points(history, value, condition, flags, bounds, total)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`history`|RecordValueHistory|是|无|位置或关键字。要写入的事件范围计算历史，一个表达式流一份。|
|`value`|dict|是|无|位置或关键字。数值表达式本批的求值结果，即_evaluate的返回值。|
|`condition`|dict &#124; None|是|无|位置或关键字。条件表达式本批的求值结果；该流没有条件时为None。|
|`flags`|numpy.ndarray &#124; None|是|无|位置或关键字。各组“是否有依赖真实更新”的bool数组；该流不记样本更新标志时为None。|
|`bounds`|numpy.ndarray|是|无|位置或关键字。各段起点的组下标。|
|`total`|int|是|无|位置或关键字。本批的组数。|

#### 返回说明

None。

#### 异常说明

历史的写入或预算错误。次序与逐组处理相同：每组先发数值的失效通知、再发条件的失效通知（都作用于历史里的最后一点），驱动组随后追加新点。两个驱动点之间的多次通知取最早的一次，与逐次取小的结果相同。

源码：[`src/chronaxis/execution/column_session.py:1653`](../../../src/chronaxis/execution/column_session.py#L1653)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_rows_of"></a>
### `ColumnSession._rows_of`

取最近更新表中若干组的那几行。

```python
ColumnSession._rows_of(latest, rows)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`latest`|dict|是|无|位置或关键字。_run建立的最近更新表。|
|`rows`|numpy.ndarray|是|无|位置或关键字。要取的组下标数组。|

#### 返回说明

同结构的dict。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1679`](../../../src/chronaxis/execution/column_session.py#L1679)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_snapshot"></a>
### `ColumnSession._snapshot`

在给定时刻对规则条件求“当前点”和“右侧保持”两种取值及右侧截止，规则同RecordRuleTimeline._snapshot。

```python
ColumnSession._snapshot(entry, sliced, moments, end, actual)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`entry`|dict|是|无|位置或关键字。规则条目。|
|`sliced`|dict|是|无|位置或关键字。各行对应的最近更新。|
|`moments`|numpy.ndarray|是|无|位置或关键字。各行的查询时刻，int64纳秒。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|
|`actual`|numpy.ndarray|是|无|位置或关键字。各行“条件的依赖是否在此刻真实更新”的bool数组。|

#### 返回说明

dict：times及十个条件点字段的数组（同TickColumns的参数），另有has、deadline为各行右侧取值的截止。

#### 异常说明

无。点值与右侧值只在来源恰好在该时刻结束时不同：右侧视该来源的信号为已结束，点值仍用保持值。截止只在右侧取值有效时存在：非与或表达式取各可用依赖的最早到期（来源末端已知时也是候选）；含与或的表达式取输出第一次变成未知或变值的候选时刻。条件里有时间比较时（TIME-COND-01），截止另把切点算作候选（见_time_deadline，当前值未知时也有）；某个时间比较恰在该时刻变值的点也算作更新（同RecordRuleTimeline._snapshot），“实际中断”仍只看真实更新。

源码：[`src/chronaxis/execution/column_session.py:1684`](../../../src/chronaxis/execution/column_session.py#L1684)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_cuts_of"></a>
### `ColumnSession._cuts_of`

取一个规则条件条目的时间切点（TIME-COND-01）。

```python
ColumnSession._cuts_of(item: dict) -> 'RuleTimeCuts | None'
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。规则条目或其中一个条件表达式条目（带expression，即原DriverExpression）。|

#### 返回说明

RuleTimeCuts；条件里没有时间比较时为None。

#### 异常说明

ValueError为条件里有时间比较却还没有切点（信号表、内存来源的规则尚未开始）。

返回类型：RuleTimeCuts &#124; None。

源码：[`src/chronaxis/execution/column_session.py:1715`](../../../src/chronaxis/execution/column_session.py#L1715)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_query"></a>
### `ColumnSession._query`

在给定时刻对一个表达式求“当前点”和“右侧保持”两种取值及右侧截止，规则同
DriverExpression.evaluate_point_right。

```python
ColumnSession._query(item, sliced, moments, end)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。表达式条目，含run、names、logical。|
|`sliced`|dict|是|无|位置或关键字。各行对应的最近更新。|
|`moments`|numpy.ndarray|是|无|位置或关键字。各行的查询时刻，int64纳秒。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|

#### 返回说明

(点值三元组, 右侧值三元组, 各行是否恰在来源末端, 各行有没有右侧截止, 右侧截止)；三元组为(有效, 无效原因, 取值)数组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1729`](../../../src/chronaxis/execution/column_session.py#L1729)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_gaps"></a>
### `ColumnSession._gaps`

生成两组之间因依赖到期而出现的条件点，追加到pieces。

```python
ColumnSession._gaps(entry, sliced, has, deadline, limits, end, pieces)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`entry`|dict|是|无|位置或关键字。规则条目。|
|`sliced`|dict|是|无|位置或关键字。各行对应的最近更新。|
|`has`|numpy.ndarray|是|无|位置或关键字。各行上一个条件点有没有右侧截止，bool数组。|
|`deadline`|numpy.ndarray|是|无|位置或关键字。各行上一个条件点的右侧截止时刻。|
|`limits`|numpy.ndarray|是|无|位置或关键字。各行“下一个条件点的时刻”；只生成早于它的点。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|
|`pieces`|list|是|无|位置或关键字。收集条件点的list，本函数把生成的点追加进去。|

#### 返回说明

None。

#### 异常说明

无。逐组处理在每个到期时刻重新求值一次并取得新的截止，只要新截止仍早于下一组就再求一次；这里照同样的规则，对仍有到期的那些行一轮一轮地整列求值，直到都不再有早于下一点的截止。按目前支持的表达式（四则、比较、与或非），截止时刻的输出必为未知，未知的输出不再有截止，所以实际只会走一轮；保留循环是为了与逐组处理的规则一致，不依赖这一性质。

源码：[`src/chronaxis/execution/column_session.py:1765`](../../../src/chronaxis/execution/column_session.py#L1765)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_replay"></a>
### `ColumnSession._advance_replay`

逐点重放：各规则原来的时间线对象照原逐组循环的次序推进，条件取值来自整批算好的数组。

```python
ColumnSession._advance_replay(latest, group_times, end, final, updated, results, reached)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`latest`|dict &#124; None|是|无|位置或关键字。本批的最近更新表：信号名到“截至各组的最近一次更新”各数组的映射；没有新组时为None。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。本批各时间组的时间，int64纳秒；没有新组时为空数组。|
|`end`|int &#124; None|是|无|位置或关键字。读取结束后本来源的末端时间，只在最后一批给出；其余为None。|
|`final`|bool|是|无|位置或关键字。True表示这是最后一批，处理完各规则要收尾。|
|`updated`|Callable[[tuple[str, ...]], numpy.ndarray]|是|无|位置或关键字。给出依赖名元组，返回各组“是否有任一依赖真实更新”的bool数组。|
|`results`|dict &#124; None|是|无|位置或关键字。本批各表达式程序的求值结果，键与构造时登记的程序表相同；没有新组时为None。|
|`reached`|dict|是|无|位置或关键字。{流键: 本批写入之前该流已到达的最后驱动时刻}，供“右端已有驱动点才结算”的判断使用。|

#### 返回说明

None。

#### 异常说明

规则、检测器、序列、事件消费者或事件指标计算的原错误。原循环处理一个时间组的次序是：各规则依次“组前推进”（提交上一组的条件点，处理到期与等待截止，交付事件）；序列处理早于本组的各时刻；更新最新值状态；把驱动点写进事件历史并结算可结算的事件指标；序列登记驱动信号；会话级计算；各规则依次“组后取样”（对本组求一次条件）。读取结束后各规则依次收尾，序列处理余下的时刻。原循环在来源的末组里每条规则取样后立即收尾；取样只改规则自己的状态（恰在声明的范围终点时规则在取样里自行结束，那一步这里照样发生），不影响别的规则，所以这里统一放到最后一组之后依次收尾，事件的先后不变。这里对每一组照同样的次序调用同样的方法，区别只有：- 最新值状态、事件历史和会话级计算已由本批的整列处理完成，这里不再做；规则时间线向“状态”和“条件表达式”发出的查询改由_ReplayState与_ReplayExpression按当前组回答；- 事件指标“右端已有驱动点才结算”的判断看的是逐组处理到当前组时各流已到达的时刻（_Horizons）。- 事件时长按固定间隔或DBC周期推进时，原循环在每组最开头先把本组的驱动时刻写进驱动时刻索引，再结算右端已有驱动报文的等待事件；这里每组开头把_PacedIndexes的进度拨到本组，有等待中的事件时照样结算一次。- 报警时长按固定间隔或DBC周期累计的规则，原循环在它的组前推进之后登记本组的驱动报文（clock_group）；这里在同一位置调用同一个方法。防抖、迟滞、报警时长、开始结束、window_delta、按固定间隔或DBC周期推进、声明了分析范围等规则形态，以及序列，都是规则时间线和检测器自己的逻辑，照常执行，所以不需要逐一改写。略过安静的时间组：大多数时间组里条件没有变化，把这样的条件点交给规则只会让检测器记下一个新的“上一个点的时间”。允许略过的规则（条目的quiet）每批先算一张表（_quiet_limits），说明从每一组起最远可以直接跳到第几组。逐组循环照常进行，只是对正在略过的规则不调用before_group、after_group：- 第k-1组照常取样，第k组的before_group照常把它交给检测器；这之后若规则没有另外补过条件点、第k组起的条件点与第k-1组完全相同，就问规则检测器在等哪个截止（quiet_deadline），从第k组直接跳到第m组：m不超过表里的上限，早于截止，也不越过规则的范围终点；- 第k到m-1组不取样；第k+1到m组不调用before_group（那几次调用本来只会把一个相同的点交给检测器，两组之间没有到期点可补）；第m组照常取样，第m+1组的before_group照常把它交给检测器，并在截止时刻补点。这样检测器在遇到下一个不同的点或截止之前，收到的最后一个点仍是紧挨着它的那一组。序列原本在每个时间组都收到所需规则的条件点，等待中的请求在“不早于截止的第一个时间组”结算；所需规则在某一组被略过时，由sequences.wake在请求到期的那一组补一个空的处理点，结算的时刻与先后不变。事件指标的结算、序列的其他处理仍然每组都做。最后一组恰在来源末端时，原循环对每条规则是“取样后立即收尾”，再轮到下一条规则；这里照同样的先后做。

源码：[`src/chronaxis/execution/column_session.py:1785`](../../../src/chronaxis/execution/column_session.py#L1785)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_asked"></a>
### `ColumnSession._asked`

一条规则的各个条件表达式迄今被取值的总次数。

```python
ColumnSession._asked(proxies)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`proxies`|list[[_ReplayExpression](chronaxis.execution.column_session.md#api-_ReplayExpression)]|是|无|位置或关键字。一条规则的各个条件表达式代理。|

#### 返回说明

int。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:1987`](../../../src/chronaxis/execution/column_session.py#L1987)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_quiet_reach"></a>
### `ColumnSession._quiet_reach`

一条规则从第row组起可以直接跳到第几组（跳过的各组不取样，跳到的那一组照常取样）。

```python
ColumnSession._quiet_reach(owner, limit, times, row)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`owner`|RecordRuleTimeline|是|无|位置或关键字。规则时间线。|
|`limit`|int|是|无|位置或关键字。_quiet_limits给出的上限，大于row。|
|`times`|list[int]|是|无|位置或关键字。本批各组的时间。|
|`row`|int|是|无|位置或关键字。当前组的下标；它的before_group已经调用。|

#### 返回说明

组下标；不大于row表示不能略过。

#### 异常说明

检测器已关闭或失败时的原错误。

源码：[`src/chronaxis/execution/column_session.py:1995`](../../../src/chronaxis/execution/column_session.py#L1995)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_quiet_limits"></a>
### `ColumnSession._quiet_limits`

算出一条规则在本批里“从第k组起最远可以直接跳到第几组”。

```python
ColumnSession._quiet_limits(parts, group_times)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`parts`|list[tuple]|是|无|位置或关键字。该规则每个条件表达式一项：(点值码, 右侧值码, 依赖是否真实更新, 是否恰在来源末端, 有没有右侧截止, 右侧截止)，各为长度等于组数的数组。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。各组的时间，至少两组。|

#### 返回说明

list[int]，长度等于组数。第k项记为m：m大于k时，第k到m-1组的条件点都与各自的上一组完全相同、其后到下一组之前也没有到期点，可以不交给规则；第m组的条件点仍与上一组相同，照常交给规则。m不大于k时第k组不能略过。

#### 异常说明

无。“完全相同”是指每个条件表达式都满足：当前点与右侧取值相同（同为真、同为假，或原因相同的未知），并且与上一组的取值相同；取值为未知时还要求“依赖是否真实更新”与上一组相同（取值已知时这个标志只在取值变化的那个点上起作用）。恰在来源末端的组及其后一组、每批的第一组（它的上一个点在上一批）不算相同。一组之后、下一组之前有依赖到期时，规则要在到期时刻补一个条件点，所以这一组可以是跳到的终点，不能是被略过的组；每批最后一组的下一组时刻还不知道，同样处理。

源码：[`src/chronaxis/execution/column_session.py:2015`](../../../src/chronaxis/execution/column_session.py#L2015)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_truth_codes"></a>
### `ColumnSession._truth_codes`

把BOOL表达式若干行的取值编成整数：-1为真，-2为假，未知为它的原因位（非负）。

```python
ColumnSession._truth_codes(triple)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`triple`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]|是|无|位置或关键字。BOOL表达式若干行的(有效, 无效原因, 取值)三个数组。|

#### 返回说明

int64数组。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2049`](../../../src/chronaxis/execution/column_session.py#L2049)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_replay_query"></a>
### `ColumnSession._replay_query`

重放中对不是时间组的时刻求一次条件：用截至当前组的最近更新，规则同时间组上的求值。

```python
ColumnSession._replay_query(item, time_ns)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。表达式条目。|
|`time_ns`|int|是|无|位置或关键字。查询时刻，晚于当前组、不晚于下一组。|

#### 返回说明

(点值ScalarValue, 右侧值ScalarValue, 截止int或None)。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2057`](../../../src/chronaxis/execution/column_session.py#L2057)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_scalars"></a>
### `ColumnSession._scalars`

把一个表达式若干行的取值做成ScalarValue list。

```python
ColumnSession._scalars(item, triple)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。表达式条目，提供输出类型。|
|`triple`|tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]|是|无|位置或关键字。若干行的(有效, 无效原因, 取值)三个数组。|

#### 返回说明

list[ScalarValue]。

#### 异常说明

无。BOOL条件只有“真、假、各种原因的未知”几种，各建一个对象反复使用；其余类型逐行建立。

源码：[`src/chronaxis/execution/column_session.py:2073`](../../../src/chronaxis/execution/column_session.py#L2073)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_advance_rule"></a>
### `ColumnSession._advance_rule`

为一条规则生成本批的全部条件点并交给它，次序和内容与逐组处理相同。

```python
ColumnSession._advance_rule(entry, latest, group_times, end, final, actual=None, collector=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`entry`|dict|是|无|位置或关键字。规则条目。|
|`latest`|dict &#124; None|是|无|位置或关键字。本批的最近更新表；没有新组时为None。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。本批各组的时间。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间，只在最后一批给出。|
|`final`|bool|是|无|位置或关键字。True表示这是最后一批。|
|`actual`|numpy.ndarray &#124; None|否|None|位置或关键字。各组“条件的依赖是否真实更新”的bool数组；没有新组时为None。|
|`collector`|list &#124; None|否|None|位置或关键字。None时事件立即交付；为list时只收集到其中，由调用方排好先后再交付。|

#### 返回说明

None。

#### 异常说明

规则、检测器或事件消费者的原错误。条件点的来源（按时间先后合并）：- 观测起点早于第一个时间组时，起点处一个“尚无任何观测”的点；- 每个时间组一个点；- 两组之间，上一个点的右侧截止早于下一组时，在截止时刻的点（_gaps）；- 持续条件规则中，候选区间达到确认时长的时刻若没有别的点，补一个点（逐组处理靠它及时确认）；- 最后一批：终点处的点标为会话终点，状态记为未知。每批最后一组之后的间隙留到下一批（那时才知道下一组的时刻），所需的最近更新存在entry['tail']。

源码：[`src/chronaxis/execution/column_session.py:2095`](../../../src/chronaxis/execution/column_session.py#L2095)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_blank"></a>
### `ColumnSession._blank`

做一行“各信号都还没有观测”的最近更新表。

```python
ColumnSession._blank(names)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|tuple[str, ...]|是|无|位置或关键字。依赖的信号名；每个信号做一行“还没有观测”。|

#### 返回说明

与_run建立的表同结构的dict，每个信号一行。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2177`](../../../src/chronaxis/execution/column_session.py#L2177)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_confirmations"></a>
### `ColumnSession._confirmations`

在持续条件的候选区间达到确认时长的时刻补上条件点。

```python
ColumnSession._confirmations(columns, qualifying, carried, pending)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`columns`|dict|是|无|位置或关键字。按时间排好的条件点各列。|
|`qualifying`|int|是|无|位置或关键字。确认所需的时长，整数纳秒。|
|`carried`|bool|是|无|位置或关键字。上一批最后一个点之后是否仍在TRUE区间内。|
|`pending`|int &#124; None|是|无|位置或关键字。上一批留下的未确认候选的确认截止；没有时为None。|

#### 返回说明

补点之后的各列（dict）。

#### 异常说明

无。逐组处理中，候选未确认时检测器给出“起点加确认时长”的截止；它早于下一个条件点时，在该时刻重新查询一次（取值与此前的保持值相同）。这里对每个TRUE区间检查：截止之前区间未结束、该时刻没有别的点、其后本批还有点，就补一个“TRUE、无更新”的点。截止晚于本批最后一个点的留给下一批。

源码：[`src/chronaxis/execution/column_session.py:2187`](../../../src/chronaxis/execution/column_session.py#L2187)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_same_time"></a>
### `ColumnSession._same_time`

处理同一信号在同一时刻出现多次的情况，规则与LatestSignalState.apply相同。

```python
ColumnSession._same_time(definition, groups, sequences, valid, quality, values, group_times)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`definition`|SignalDefinition|是|无|位置或关键字。信号声明，提供同一时刻政策。|
|`groups`|numpy.ndarray|是|无|位置或关键字。每次更新所属的时间组下标，非降序。|
|`sequences`|numpy.ndarray|是|无|位置或关键字。各次更新的序号。|
|`valid`|numpy.ndarray|是|无|位置或关键字。各次更新归一化后是否有效，bool数组。|
|`quality`|numpy.ndarray|是|无|位置或关键字。各次更新的无效原因位，uint16。|
|`values`|numpy.ndarray|是|无|位置或关键字。各次更新归一化后的取值。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。各时间组的时间。|

#### 返回说明

(每组一项的组号数组, 每组选中的更新下标数组, 冲突)。冲突为None，或政策为error时最早一处事实不同的(时间, 信号名)。

#### 异常说明

无；冲突由调用方汇总后报错，保证多个信号同时冲突时报的是原循环先遇到的那一条。

源码：[`src/chronaxis/execution/column_session.py:2229`](../../../src/chronaxis/execution/column_session.py#L2229)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_expiry"></a>
### `ColumnSession._expiry`

求每个样本的到期时刻“样本时间加有效期”，并标出它是否仍在int64内。

```python
ColumnSession._expiry(sample_times, valid_for)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`sample_times`|numpy.ndarray|是|无|位置或关键字。各样本的时间，int64纳秒。|
|`valid_for`|int|是|无|位置或关键字。有效期，正整数纳秒；是Python int，可以很大。|

#### 返回说明

(reach, expires)。reach为True表示到期时刻小于2的63次方；expires在reach处为到期时刻，其余位置为int64最大值，不使用。

#### 异常说明

无。到期时刻超出int64的样本永不过期，也不提供截止候选，与逐点判断的结果相同。

源码：[`src/chronaxis/execution/column_session.py:2254`](../../../src/chronaxis/execution/column_session.py#L2254)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_context"></a>
### `ColumnSession._context`

求各依赖在给定时刻的取值上下文，规则与DriverExpression._context_at相同。

```python
ColumnSession._context(names, latest, moments, end, right, cuts: 'RuleTimeCuts | None'=None)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`names`|tuple[str, ...]|是|无|位置或关键字。依赖的信号名。|
|`latest`|dict|是|无|位置或关键字。_run建立的最近更新表。|
|`moments`|numpy.ndarray|是|无|位置或关键字。各行的查询时刻，int64数组。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|
|`right`|numpy.ndarray|是|无|位置或关键字。bool数组：True处按“右侧保持”判断来源末端（时刻等于末端即失效），False处按“当前点”判断（晚于末端才失效）。|
|`cuts`|RuleTimeCuts &#124; None|否|None|位置或关键字。条件里时间比较的切点（TIME-COND-01）；给出时，上下文另含每个比较在各行时刻的真假 （键是比较本身，始终已知），与逐组路径相同；省略为None。|

#### 返回说明

(上下文dict, 截止候选list)。候选每项为(有到期候选的bool数组, 到期时刻数组, 当前可用的bool数组)；到期时刻在没有候选处为int64最大值。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2274`](../../../src/chronaxis/execution/column_session.py#L2274)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_evaluate"></a>
### `ColumnSession._evaluate`

对一个表达式求出本批的驱动点和各组的失效时刻，规则与DriverExpression._evaluate_group相同。

```python
ColumnSession._evaluate(program, latest, group_times, previous_times, has_previous, end)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`program`|dict|是|无|位置或关键字。构造时登记的表达式条目。|
|`latest`|dict|是|无|位置或关键字。最近更新表。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。各组的时间。|
|`previous_times`|numpy.ndarray|是|无|位置或关键字。各组的上一组时间。|
|`has_previous`|numpy.ndarray|是|无|位置或关键字。各组是否存在上一组，bool数组。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|

#### 返回说明

dict，含rows（驱动点所在的组下标数组）、moments（各驱动点的时间数组）、valid、quality、values（各驱动点的有效性、原因位和取值数组）、has_deadline、deadline（各驱动点是否有截止及其时刻）、expired、expired_at（各组是否有失效通知及其时刻）；times、scalars、deadlines由_objects按需填入。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2311`](../../../src/chronaxis/execution/column_session.py#L2311)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_objects"></a>
### `ColumnSession._objects`

把一个表达式本批的驱动点做成逐点入口需要的对象，只在第一次需要时生成。

```python
ColumnSession._objects(result)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|dict|是|无|位置或关键字。_evaluate的结果。|

#### 返回说明

(时间list, ScalarValue list, 截止list)；截止没有时为None。

#### 异常说明

无。只走按列入口的表达式不会调用本函数，也就不为每个点建对象。

源码：[`src/chronaxis/execution/column_session.py:2376`](../../../src/chronaxis/execution/column_session.py#L2376)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_row"></a>
### `ColumnSession._row`

取一个表达式本批第index个驱动点的ScalarValue和截止。

```python
ColumnSession._row(result, index)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|dict|是|无|位置或关键字。_evaluate的结果；取值须是FLOAT64或BOOL的数值列。|
|`index`|int|是|无|位置或关键字。驱动点下标，可为负。|

#### 返回说明

(ScalarValue, 截止或None)。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2396`](../../../src/chronaxis/execution/column_session.py#L2396)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_logical_deadline"></a>
### `ColumnSession._logical_deadline`

含与或的BOOL表达式的截止：依次看各候选时刻，输出第一次变成未知或变值的时刻就是截止。

```python
ColumnSession._logical_deadline(program, names, latest, candidates, group_times, end, valid, values, rows)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`program`|dict|是|无|位置或关键字。表达式条目，提供整列程序。|
|`names`|tuple[str, ...]|是|无|位置或关键字。依赖的信号名。|
|`latest`|dict|是|无|位置或关键字。最近更新表。|
|`candidates`|list|是|无|位置或关键字。各依赖的截止候选，每项为(有到期候选的bool数组, 到期时刻数组, 当前可用的bool数组)。|
|`group_times`|numpy.ndarray|是|无|位置或关键字。各组的时间。|
|`end`|int &#124; None|是|无|位置或关键字。来源末端时间；未知时为None。|
|`valid`|numpy.ndarray|是|无|位置或关键字。各组当前输出是否有效，bool数组。|
|`values`|numpy.ndarray|是|无|位置或关键字。各组当前输出的取值，bool数组。|
|`rows`|numpy.ndarray|是|无|位置或关键字。驱动点所在的组下标。|

#### 返回说明

(是否有截止的bool数组, 截止数组)，与rows等长。

#### 异常说明

无。做法与DriverExpression._output_deadline相同：某个依赖到期不一定改变整体结果（例如已知为假的一侧足以决定“与”），所以要逐个候选重新求值。

源码：[`src/chronaxis/execution/column_session.py:2410`](../../../src/chronaxis/execution/column_session.py#L2410)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_time_deadline"></a>
### `ColumnSession._time_deadline`

含时间比较的条件的右侧截止（TIME-COND-01），逐行等于DriverExpression._time_deadline。

```python
ColumnSession._time_deadline(item: dict, names: tuple, sliced: dict, candidates: list, moments: 'np.ndarray', end: 'int | None', valid: 'np.ndarray', values: 'np.ndarray', cuts: 'RuleTimeCuts') -> tuple
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`item`|dict|是|无|位置或关键字。规则条件条目（run）；names (tuple): 依赖名；sliced (dict): 各行对应的最近更新；|
|`names`|tuple|是|无|位置或关键字。names (tuple): 依赖名|
|`sliced`|dict|是|无|位置或关键字。sliced (dict): 各行对应的最近更新|
|`candidates`|list|是|无|位置或关键字。_context给出的各依赖截止候选；moments (np.ndarray): 各行的查询时刻；|
|`moments`|np.ndarray|是|无|位置或关键字。moments (np.ndarray): 各行的查询时刻|
|`end`|int &#124; None|是|无|位置或关键字。来源末端或None；valid (np.ndarray): 各行当前输出是否已知；values (np.ndarray): 各行当前输出；|
|`valid`|np.ndarray|是|无|位置或关键字。valid (np.ndarray): 各行当前输出是否已知|
|`values`|np.ndarray|是|无|位置或关键字。values (np.ndarray): 各行当前输出|
|`cuts`|RuleTimeCuts|是|无|位置或关键字。条件里时间比较的切点。|

#### 返回说明

(是否有截止的bool数组, 截止数组)，与moments等长。

#### 异常说明

无。做法: 每行的候选是晚于该时刻的各依赖到期、来源末端（依赖可用时），以及之后的前_CUT_SCAN个切点；按时间排好后一级一级整列重算（每级只算尚未找到截止的行），有效性或取值改变的第一个候选就是截止。与逐组路径相同：当前值未知时也看候选（未知且假 = 假）；连看_CUT_SCAN个切点仍没变化时，第_CUT_SCAN个切点就是截止。切点只取这一批涉及的几天（RuleTimeCuts.cut_times），不展开整个会话。

返回类型：tuple。

源码：[`src/chronaxis/execution/column_session.py:2454`](../../../src/chronaxis/execution/column_session.py#L2454)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_deliver"></a>
### `ColumnSession._deliver`

把一个计算项本批的驱动点按原顺序交给累计器。

```python
ColumnSession._deliver(calculation, value, condition, flags)
```

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`calculation`|RecordPointBuffer|是|无|位置或关键字。接收驱动点的累计器。|
|`value`|dict|是|无|位置或关键字。数值表达式本批的求值结果，即_evaluate的返回值。|
|`condition`|dict &#124; None|是|无|位置或关键字。条件表达式本批的求值结果；该计算项没有条件时为None。|
|`flags`|numpy.ndarray &#124; None|是|无|位置或关键字。各组“是否有依赖真实更新”的bool数组，样本类统计用；不需要时为None。|

#### 返回说明

None。

#### 异常说明

值和条件的驱动点不一致时AnalysisError；累计器的原错误。做法：原循环在每个组先发失效通知（作用于上一个驱动点），再交本组的驱动点。这里把两个驱动点之间的失效通知并入前一个点的截止；每一小批的最后一个点仍用显式通知，且小批按累计器的结算节拍切分，所以每次结算时缓冲区内容与逐组处理时相同。

源码：[`src/chronaxis/execution/column_session.py:2520`](../../../src/chronaxis/execution/column_session.py#L2520)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_span_fits"></a>
### `ColumnSession._span_fits`

判断累计器留下的左端点到本批末点的时间跨度能否用按列入口。

```python
ColumnSession._span_fits(calculation, moments)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`calculation`|RecordPointBuffer|是|无|位置或关键字。累计器；取它缓冲区里最后一个点作左端点。|
|`moments`|numpy.ndarray|是|无|位置或关键字。本批驱动点的时间数组，非空。|

#### 返回说明

bool；跨度小于2的53次方纳秒（约104天）时，整数时长转成float64无损。

#### 异常说明

无。左端点取缓冲区里最后一个点：按列入口会先把它之前的点按原方式结算掉。

源码：[`src/chronaxis/execution/column_session.py:2594`](../../../src/chronaxis/execution/column_session.py#L2594)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_merged_columns"></a>
### `ColumnSession._merged_columns`

取一个表达式本批驱动点的五个数组，并把每个点之后的失效通知并入它的截止。

```python
ColumnSession._merged_columns(result, found, low)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|dict|是|无|位置或关键字。_evaluate的结果。|
|`found`|numpy.ndarray|是|无|位置或关键字。_segment_minimum给出的各段是否有失效通知，bool数组；第0段属于本批之前的点。|
|`low`|numpy.ndarray|是|无|位置或关键字。_segment_minimum给出的各段最早失效时刻。|

#### 返回说明

(valid, quality, values, has_deadline, deadlines)。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2605`](../../../src/chronaxis/execution/column_session.py#L2605)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_cuts"></a>
### `ColumnSession._cuts`

把分段最小值做成逐点入口用的list。

```python
ColumnSession._cuts(found, low)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`found`|numpy.ndarray|是|无|位置或关键字。各段是否有失效通知，bool数组。|
|`low`|numpy.ndarray|是|无|位置或关键字。各段最早的失效时刻；该段没有通知时不使用。|

#### 返回说明

list，每段一项，None表示该段没有失效通知。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2617`](../../../src/chronaxis/execution/column_session.py#L2617)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_segment_minimum"></a>
### `ColumnSession._segment_minimum`

求每段组范围内失效时刻的最小值。

```python
ColumnSession._segment_minimum(result, bounds, total)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`result`|dict|是|无|位置或关键字。_evaluate的结果。|
|`bounds`|numpy.ndarray|是|无|位置或关键字。各段起点的组下标；末段到total为止。|
|`total`|int|是|无|位置或关键字。组数。|

#### 返回说明

(found, low)，每段一项：found为该段是否有失效通知，low为其中最早的时刻（没有时不使用）。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2625`](../../../src/chronaxis/execution/column_session.py#L2625)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_merged"></a>
### `ColumnSession._merged`

把失效通知并入截止。

```python
ColumnSession._merged(deadline, cut)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`deadline`|int &#124; None|是|无|位置或关键字。点自身的截止；没有时为None。|
|`cut`|int &#124; None|是|无|位置或关键字。该点之后的失效通知时刻；没有时为None。|

#### 返回说明

两者中较早的一个；都没有时None。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2642`](../../../src/chronaxis/execution/column_session.py#L2642)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_expire"></a>
### `ColumnSession._expire`

向累计器发一次失效通知。

```python
ColumnSession._expire(calculation, cut, condition)
```

装饰器：`staticmethod`。

#### 参数

|名称|数据类型|必填|省略时的值|用途、取值和效果|
|---|---|---|---|---|
|`calculation`|RecordPointBuffer|是|无|位置或关键字。接收失效通知的累计器。|
|`cut`|int &#124; None|是|无|位置或关键字。失效时刻；None时不通知。|
|`condition`|bool|是|无|位置或关键字。True截断条件，False截断数值。|

#### 返回说明

None。

#### 异常说明

累计器的原错误。

源码：[`src/chronaxis/execution/column_session.py:2649`](../../../src/chronaxis/execution/column_session.py#L2649)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-_install"></a>
### `ColumnSession._install`

读取结束后把各信号的最后一次更新装回最新值状态，供原有的结束处理查询。

```python
ColumnSession._install()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

状态的预算错误。从未有过更新时不改状态。

源码：[`src/chronaxis/execution/column_session.py:2660`](../../../src/chronaxis/execution/column_session.py#L2660)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-closed"></a>
### `ColumnSession.closed`

是否已关闭。

```python
ColumnSession.closed
```

装饰器：`property`。

读取属性，不使用调用括号。


#### 参数说明

无。

#### 返回说明

bool。

#### 异常说明

无。

源码：[`src/chronaxis/execution/column_session.py:2685`](../../../src/chronaxis/execution/column_session.py#L2685)（行号对应 Chronaxis 0.7.0 源码）。

<a id="api-ColumnSession-close"></a>
### `ColumnSession.close`

退还自己的预算；借用的状态、归组和累计器由会话关闭。

```python
ColumnSession.close()
```

参数：无显式参数。


#### 参数说明

无。

#### 返回说明

None。

#### 异常说明

预算释放错误，可重试。

源码：[`src/chronaxis/execution/column_session.py:2689`](../../../src/chronaxis/execution/column_session.py#L2689)（行号对应 Chronaxis 0.7.0 源码）。

## 内部匿名回调


<a id="lambda-239"></a>
### 第239行匿名函数

```python
lambda context, count: (np.ones(count, dtype=bool), np.zeros(count, dtype=np.uint16), np.full(count, number, dtype=np.float64))
```

|参数|含义|返回/异常|
|---|---|---|
|`context`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`count`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-244"></a>
### 第244行匿名函数

```python
lambda context, count: context[key]
```

|参数|含义|返回/异常|
|---|---|---|
|`context`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`count`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-250"></a>
### 第250行匿名函数

```python
lambda context, count: context[name]
```

|参数|含义|返回/异常|
|---|---|---|
|`context`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
|`count`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-142"></a>
### 第142行匿名函数

```python
lambda context: expression_reference._evaluate(node, context, {}).value
```

|参数|含义|返回/异常|
|---|---|---|
|`context`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-145"></a>
### 第145行匿名函数

```python
lambda context: program.evaluate(context, {}).value
```

|参数|含义|返回/异常|
|---|---|---|
|`context`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-1069"></a>
### 第1069行匿名函数

```python
lambda node: _Leaf(node, backend, definitions)
```

|参数|含义|返回/异常|
|---|---|---|
|`node`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|

<a id="lambda-1552"></a>
### 第1552行匿名函数

```python
lambda item: item[:3]
```

|参数|含义|返回/异常|
|---|---|---|
|`item`|参数按上方签名传入；具体调用语义尚待补充。|返回值由上方表达式决定；具体用途和异常尚待核对，不据模板推断。|
