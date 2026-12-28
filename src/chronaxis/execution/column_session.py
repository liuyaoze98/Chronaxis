"""会话级计算的按列驱动：一批报文一次算完“最新值、表达式、有效截止”，再成批交给各累计器（PERF-COL-01阶段B）。

要解决的问题：原会话循环对每个同刻组依次做三件事——把组内样本提交到最新值状态、让每个计算项的
表达式各求值一次、把求值结果逐点交给累计器。十个真实BLF上，这三步合计占主进程耗时的八成以上。
本模块把同一批报文的这三步改成按列计算，交给累计器的驱动点与原循环逐项相同，所以结果文件不变。

输入：读取器按块交来的CANColumnChunk（经RawSignalGroups.column_updates整理成“每个信号在哪些行更新”）。
输出：对每个会话级计算项调用累计器的按列入口consume_columns（累计器声明支持时），否则调用原有的consume；
    失效通知仍用expire_at。结束时把各信号的最后一次更新装回最新值状态，供原有的结束处理
    （来源末端的尾段结算）照常使用。
处理步骤：
1. 归一化：每个信号的原值列按normalize_reference的检查顺序整列算出“是否有效、无效原因、数值”。
2. 同刻处理：同一时刻的多条报文并成一组；同一信号在一组内出现多次时按原同刻政策处理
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
"""
import os
from bisect import bisect_left, bisect_right

import numpy as np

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

# 内部开关，仅供同一份代码上对照新旧两条路径；不是用户配置项。值为0时会话级计算走原逐组循环。
COLUMN_SESSION = os.environ.get('CHRONAXIS_COLUMN_SESSION', '1') != '0'
# 内部开关，仅供同一份代码上对照；不是用户配置项。值为0时逐点重放不略过任何时间组，每一组都交给规则。
COLUMN_QUIET = os.environ.get('CHRONAXIS_COLUMN_QUIET', '1') != '0'

_INT64_MAX = (1 << 63) - 1
_EXACT_INT = 1 << 53
_MISSING, _STALE = int(Q.MISSING), int(Q.STALE)
_COMPARES = {'eq': np.equal, 'ne': np.not_equal, 'lt': np.less, 'le': np.less_equal,
             'gt': np.greater, 'ge': np.greater_equal}
_ARITHMETIC = {'add': np.add, 'sub': np.subtract, 'mul': np.multiply}


# 原样求值子树的结果缓存上限：输入组合超过这个数（多见于含浮点依赖的子树）就清空重来，不无限增长。
_LEAF_MEMO = 4096


def _float_constant(node):
    """判断一个常量节点能否作为整列程序里的浮点常量。

    参数: node为表达式节点。返回: bool；须是int或float字面量且能精确表示为float64，
        与逐点闭包编译器对常量的要求相同。异常: 无。
    """
    return (node.operator == 'const' and type(node.value) in (int, float)
            and _exact_float(node.value)[1] == Q.NONE)


def _float_operand(node):
    """判断一个子节点能否作为浮点运算的操作数。

    参数: node为表达式节点。返回: bool；可精确表示的数值常量，或输出为FLOAT64的非常量节点。异常: 无。
    """
    return _float_constant(node) if node.operator == 'const' else node.dtype is D.FLOAT64


class _Leaf:
    """整列程序里“原样求值”的一片子树：各行的输入组合去重后，每种组合调用一次原逐点求值核，再按行铺开。

    用在整列子集之外的节点上：整数与枚举信号名，整数运算与比较，枚举与布尔的相等比较，查表，数学函数等。
    求值核与逐组处理用的是同一个（参考后端为expression_reference._evaluate，NumPy后端为PointProgram），
    输入的ScalarValue各字段也与逐组处理时相同，所以每一行的结果相同；去重只是少算重复的组合。
    """

    def __init__(self, node, backend, definitions):
        """记下子树、它的依赖和求值核。

        参数: node为子树根节点（不含where与宿主函数）；backend为'reference'或'numpy'；
            definitions为信号名到声明的映射。返回: None。异常: PointProgram的准备错误。
        """
        self._dtype = node.dtype
        names, pending = set(), [node]
        while pending:
            item = pending.pop()
            if item.operator == 'name':
                names.add(item.name)
            pending.extend(item.args)
        # 每个依赖：名称、类型、枚举标签域（非枚举为空）。
        self._inputs = tuple((name, definitions[name].dtype,
                              tuple(dict.fromkeys(label for _, label in definitions[name].choices))
                              if definitions[name].dtype is D.ENUM else ()) for name in sorted(names))
        if backend == 'reference':
            self._call = lambda context: expression_reference._evaluate(node, context, {}).value
        else:
            program = PointProgram(node)
            self._call = lambda context: program.evaluate(context, {}).value
        # 输出不是FLOAT64或BOOL时没有对应的数值列，各行直接带ScalarValue对象。
        self.boxed = node.dtype not in (D.FLOAT64, D.BOOL)
        self._memo = {}

    def _result(self, row):
        """求一种输入组合的结果。

        参数: row为tuple，每个依赖占两项：无效原因（有效时为-1）和取值的64位整数表示（无效时为0）。
        返回: (是否有效, 无效原因位, 数值或None, ScalarValue)。异常: 求值核的原错误。
        """
        found = self._memo.get(row)
        if found is not None:
            return found
        context = {}
        for index, (name, dtype, labels) in enumerate(self._inputs):
            reason, bits = row[2 * index], row[2 * index + 1]
            if reason >= 0:
                context[name] = _scalar_from_validated_fields(None, dtype, False, _QUALITY_BY_MASK[reason], labels)
                continue
            if dtype is D.FLOAT64:
                value = np.array(bits, dtype=np.int64).view(np.float64).item()
            elif dtype is D.BOOL:
                value = bool(bits)
            elif dtype is D.ENUM:
                value = labels[bits]
            else:
                # UINT64高半区在行键里是负数，还原成无符号值。
                value = bits & 0xFFFFFFFFFFFFFFFF if dtype is D.UINT64 else bits
            context[name] = _scalar_from_validated_fields(value, dtype, True, Q.NONE, labels)
        scalar = self._call(context)
        found = (scalar.valid, 0 if scalar.valid else int(scalar.quality), scalar.value if scalar.valid else None, scalar)
        if len(self._memo) >= _LEAF_MEMO:
            self._memo.clear()
        self._memo[row] = found
        return found

    def __call__(self, context, count):
        """整列求值。参数: context为信号名到(valid, quality, values)的映射；count为行数。

        返回: (valid, quality, values)。values在FLOAT64输出时为float64数组、BOOL输出时为bool数组，
            其余输出类型为装着ScalarValue的object数组。异常: 求值核的原错误。
        """
        keys = []
        for name, _, _ in self._inputs:
            valid, quality, values = context[name]
            bits = (np.ascontiguousarray(values).view(np.int64) if values.dtype.itemsize == 8
                    else values.astype(np.int64))
            # 无效样本的取值不参与求值：行键里只留原因。
            keys.append(np.where(valid, -1, quality.astype(np.int64)))
            keys.append(np.where(valid, bits, 0))
        if not keys or not count:
            rows, inverse = [()] if count else [], np.zeros(count, dtype=np.intp)
        else:
            unique, inverse = np.unique(np.stack(keys, axis=1), axis=0, return_inverse=True)
            rows, inverse = [tuple(row) for row in unique.tolist()], inverse.reshape(-1)
        results = [self._result(row) for row in rows]
        valid = np.array([item[0] for item in results], dtype=bool)[inverse]
        quality = np.array([item[1] for item in results], dtype=np.uint16)[inverse]
        if self.boxed:
            table = np.empty(len(results), dtype=object)
            for index, item in enumerate(results):
                table[index] = item[3]
            return valid, quality, table[inverse]
        if self._dtype is D.BOOL:
            return valid, quality, np.array([bool(item[2]) for item in results], dtype=bool)[inverse]
        return valid, quality, np.array([0.0 if item[2] is None else item[2] for item in results],
                                        dtype=np.float64)[inverse]


def _compile_array_program(node, leaf):
    """把一棵表达式树改写成整列程序；整列子集之外的子树交给leaf原样求值。

    参数: node为已校验的表达式节点（不含where与宿主函数）；leaf为callable(节点)->_Leaf。
    返回: callable(context, count)->(valid, quality, values)。context把信号名映射到同样的三元组；
        valid为bool数组；quality为uint16数组，只在无效处有意义、有效处为0；values在FLOAT64节点为
        float64数组，在BOOL节点为bool数组，无效处的内容不使用。根节点输出其他类型时返回的是_Leaf，
        values为装着ScalarValue的object数组。
    异常: leaf的准备错误。
    整列子集：FLOAT64与BOOL信号名、规则条件里的时间比较、可精确表示的数值常量、浮点四则、取负、绝对值、to_float、单位换算、
    两侧都是FLOAT64的比较、与或非；除BOOL信号名外与参考后端的逐点闭包编译器（same_frame_integrals）逐项
    相同。信号名的结果就是它当前的取值，所以BOOL信号名直接取上下文里的列。这些节点的
    取值规则只依赖各子项的(是否有效, 原因, 取值)，所以子项无论由整列程序还是由leaf算出，组合结果都与
    整棵树逐点求值相同。
    """
    op = node.operator

    def child(arg):
        """编译一个子节点。参数: 子节点。返回: 整列程序。异常: 同外层。"""
        return _compile_array_program(arg, leaf)
    if op == 'const':
        if not _float_constant(node):
            return leaf(node)
        number, _ = _exact_float(node.value)
        return lambda context, count: (np.ones(count, dtype=bool), np.zeros(count, dtype=np.uint16),
                                       np.full(count, number, dtype=np.float64))
    if op == 'time_compare':
        # 规则条件里的时间比较（TIME-COND-01）：各行的真假由调用方按查询时刻整列算好，以比较本身为键放进上下文，始终已知。
        key = node.value
        return lambda context, count: context[key]
    if op == 'name':
        # 浮点与布尔信号的取值列就是结果；整数与枚举信号没有对应的数值列，交给原样求值（各行带ScalarValue）。
        if node.dtype not in (D.FLOAT64, D.BOOL):
            return leaf(node)
        name = node.name
        return lambda context, count: context[name]
    floating = node.dtype is D.FLOAT64 and all(_float_operand(arg) for arg in node.args)
    if floating and op in ('add', 'sub', 'mul', 'div'):
        left, right = (child(arg) for arg in node.args)

        def binary(context, count, left=left, right=right, op=op):
            """整列四则运算。参数: 上下文与行数。返回: 三元组。异常: 无；数值失败记为无效原因。"""
            va, qa, xa = left(context, count)
            vb, qb, xb = right(context, count)
            # 任一侧无效：结果无效，原因取两侧并集（有效一侧的原因为0）。
            valid = va & vb
            quality = np.where(valid, 0, qa | qb).astype(np.uint16)
            with np.errstate(all='ignore'):
                if op == 'div':
                    # 除数为0先判为值域错误，不执行除法。
                    zero = valid & (xb == 0)
                    quality[zero] = int(Q.DOMAIN_ERROR)
                    valid = valid & ~zero
                    result = np.divide(xa, xb, out=np.zeros(count, dtype=np.float64), where=valid)
                else:
                    result = _ARITHMETIC[op](xa, xb)
                bad = valid & ~np.isfinite(result)
            quality[bad] = int(Q.NONFINITE)
            return valid & ~bad, quality, result
        return binary
    if floating and op == 'to_float':
        return child(node.args[0])
    if floating and op in ('neg', 'abs'):
        operand = child(node.args[0])
        function = np.negative if op == 'neg' else np.abs

        def unary(context, count, operand=operand, function=function):
            """整列取负或绝对值。参数: 上下文与行数。返回: 三元组。异常: 无。"""
            valid, quality, values = operand(context, count)
            return valid, quality, function(values)
        return unary
    if floating and op == 'unit_convert':
        (factor, factor_quality), (shift, shift_quality) = (_exact_float(item) for item in node.value)
        if factor_quality == Q.NONE and shift_quality == Q.NONE:
            operand = child(node.args[0])

            def affine(context, count, operand=operand, factor=factor, shift=shift):
                """整列单位换算。参数: 上下文与行数。返回: 三元组。异常: 无；非有限与下溢记为无效原因。"""
                valid, quality, values = operand(context, count)
                quality = quality.copy()
                with np.errstate(all='ignore'):
                    result = values * factor + shift
                    bad = valid & ~np.isfinite(result)
                    # 纯倍率把非零值变成零，是精度损失而不是合法的零。
                    lost = valid & ~bad & (result == 0) & (values != 0) if shift == 0 and factor != 0 else None
                quality[bad] = int(Q.NONFINITE)
                valid = valid & ~bad
                if lost is not None:
                    quality[lost] = int(Q.PRECISION_LOSS)
                    valid = valid & ~lost
                return valid, quality, result
            return affine
    if (node.dtype is D.BOOL and op in COMPARE_FUNCTIONS
            and all(arg.dtype is D.FLOAT64 and _float_operand(arg) for arg in node.args)):
        left, right = (child(arg) for arg in node.args)
        compare = _COMPARES[op]

        def comparison(context, count, left=left, right=right, compare=compare):
            """整列浮点比较。参数: 上下文与行数。返回: 三元组，values为bool数组。异常: 无。"""
            va, qa, xa = left(context, count)
            vb, qb, xb = right(context, count)
            valid = va & vb
            with np.errstate(all='ignore'):
                result = compare(xa, xb)
            return valid, np.where(valid, 0, qa | qb).astype(np.uint16), result
        return comparison
    logical = node.dtype is D.BOOL and all(arg.dtype is D.BOOL for arg in node.args)
    if logical and op == 'not':
        operand = child(node.args[0])

        def negation(context, count, operand=operand):
            """整列取反；未知保持未知。参数: 上下文与行数。返回: 三元组。异常: 无。"""
            valid, quality, values = operand(context, count)
            return valid, quality, ~values
        return negation
    if logical and op in ('and', 'or'):
        children = tuple(child(arg) for arg in node.args)
        deciding = op == 'or'

        def logic(context, count, children=children, deciding=deciding):
            """整列三值与或：已知的决断值优先；否则只要有带原因的未知子项，结果就是未知。

            参数: 上下文与行数。返回: 三元组。异常: 无。
            """
            decided = np.zeros(count, dtype=bool)
            reasons = np.zeros(count, dtype=np.uint16)
            for item in children:
                valid, quality, values = item(context, count)
                decided |= valid & (values == deciding)
                reasons |= np.where(valid, 0, quality).astype(np.uint16)
            unknown = ~decided & (reasons != 0)
            return ~unknown, np.where(unknown, reasons, 0).astype(np.uint16), decided == deciding
        return logic
    return leaf(node)


class _Moment:
    """重放时代替最新值状态里的一条样本：规则只看它的时间。"""

    __slots__ = ('time_ns',)

    def __init__(self, time_ns):
        """参数: time_ns为该信号最近一次更新的时间。返回: None。异常: 无。"""
        self.time_ns = time_ns


class _Named:
    """重放时代替时间组里的一条样本：序列只看它的信号名。"""

    __slots__ = ('name',)

    def __init__(self, name):
        """参数: name为信号名。返回: None。异常: 无。"""
        self.name = name


class _GroupNames:
    """重放时代替一个时间组：只带时间和“本组更新了哪些驱动信号”。"""

    __slots__ = ('time_ns', 'samples')

    def __init__(self, time_ns, samples):
        """参数: time_ns为组时间；samples为_Named的tuple。返回: None。异常: 无。"""
        self.time_ns, self.samples = time_ns, samples


class _ReplayState:
    """重放时借给规则时间线的“最新值状态”：只回答某个信号最近一次更新的时间。

    规则时间线用它判断“本组是不是驱动信号的更新”。按列驱动不逐组更新真正的状态对象，
    所以重放期间换成本对象，按当前重放到的组去查最近更新表；重放结束后换回真正的状态。
    """

    def __init__(self, owner):
        """参数: owner为ColumnSession。返回: None。异常: 无。"""
        self._owner = owner

    def get(self, name):
        """取一个信号截至当前组的最近一次更新。

        参数: name为状态中的信号名。返回: _Moment，从未观测时为None。异常: 无。
        """
        owner = self._owner
        row = owner._replay_row
        if row < 0:
            # 本批第一组之前只有“两组之间”的查询；规则只在时间组上取样时才看驱动信号，这里答没有即可。
            return None
        entry = owner._replay_latest[name]
        return _Moment(int(entry[3][row])) if entry[2][row] else None


class _ReplayExpression:
    """重放时借给规则时间线的条件表达式：代替DriverExpression回答RecordRuleTimeline._snapshot的查询。

    时间组上的取值（当前点、右侧保持、右侧截止、依赖是否真实更新）取自整批算好的数组；
    两组之间的查询（依赖到期、检测器的等待截止、观测起点、声明的范围终点）很少，现场用同一套整列程序
    对“截至上一组的最近更新”求一行。两种情况的结果都与DriverExpression在同一时刻的回答相同。
    """

    _has_where = False

    def __init__(self, owner, item):
        """参数: owner为ColumnSession；item为该表达式的条目（run、names、logical、dtype、expression）。返回: None。异常: 无。"""
        self._owner, self._item = owner, item
        self._times = self._points = self._rights = self._deadlines = self._updated = ()
        # 规则时间线向本对象取值的累计次数。重放据此判断：某一组取样之后，规则有没有另外补过条件点
        # （依赖到期、检测器的等待截止等时刻的点都要来取一次值）。
        self.asked = 0

    @property
    def _comparisons(self) -> tuple:
        """条件里的时间比较（TIME-COND-01），与原条件相同；规则时间线据此决定要不要询问time_change_at。

        参数: 无。返回: TimeComparison的tuple，没有时间比较时为空。异常: 条目里没有原条件时的原错误。
        说明: 用到时才从原条件取，构造代理时不要求条目里已有原条件（只查取值的替身条目也能用）。
        """
        return self._item['expression']._comparisons

    def load(self, times, points, rights, deadlines, updated):
        """换上新一批的数组。

        参数: times为各组时间list；points、rights为各组的点值与右侧值ScalarValue list；
            deadlines为各组右侧截止（没有为None）；updated为各组“依赖是否真实更新”的bool list。
        返回: None。异常: 无。
        """
        self._times, self._points, self._rights = times, points, rights
        self._deadlines, self._updated = deadlines, updated

    def evaluate_point_right(self, time_ns):
        """同DriverExpression.evaluate_point_right。

        参数: time_ns为查询时刻。返回: (点值ScalarValue, 右侧值ScalarValue, 截止int或None)。异常: 无。
        """
        self.asked += 1
        row = self._owner._replay_row
        if row >= 0 and self._times and self._times[row] == time_ns:
            return self._points[row], self._rights[row], self._deadlines[row]
        return self._owner._replay_query(self._item, time_ns)

    def actual_update_at(self, time_ns):
        """同DriverExpression.actual_update_at。参数: time_ns为完整组的时间。返回: bool。异常: 无。"""
        row = self._owner._replay_row
        return bool(row >= 0 and self._times and self._times[row] == time_ns and self._updated[row])

    def time_change_at(self, time_ns: int) -> bool:
        """同DriverExpression.time_change_at：条件里是否有时间比较恰在此刻变值（TIME-COND-01），直接问原条件。

        参数: time_ns (int): 分析时间纳秒。返回: bool。异常: 原条件还没有切点时的ValueError。
        """
        return self._item['expression'].time_change_at(time_ns)


class _Horizons:
    """重放时交给事件指标的“各流已到达的最后驱动时刻”，随重放到的组变化。

    只在取值时按当前组去查，不必每组重建一个dict。
    """

    def __init__(self, tracks):
        """参数: tracks为{流键: (本批之前的到达时刻, 各组结束时的到达时刻list)}。返回: None。异常: 无。"""
        self._tracks, self.slot = tracks, -1

    def __contains__(self, key):
        """参数: key为流键。返回: 本对象是否管这个流。异常: 无。"""
        return key in self._tracks

    def __getitem__(self, key):
        """参数: key为流键。返回: 逐组处理完第slot组时该流已到达的最后驱动时刻或None。异常: KeyError。"""
        before, reach = self._tracks[key]
        return before if self.slot < 0 else reach[self.slot]


class _PacedIndexes:
    """重放时借给事件时长的“驱动时刻索引”：查询之前先补写截至当前组的驱动时刻。

    原循环每处理一个时间组，先把本组里各驱动信号的时刻写进索引，再让事件时长检查“等待中的事件右端
    有没有驱动报文了”；事件在某一组交付时，索引里恰好有到这一组为止的时刻。按列驱动一批算完才重放，
    所以把本批各驱动“在哪些组有更新”先记在这里，事件时长每次来查时按重放到的组（slot）补写，
    索引在每次查询时的内容就与逐组处理到那一刻相同；没有查询时不写，批末一次写完。
    slot是重放到的组下标，由重放循环在每组开头设置；-1表示本批第一组之前。
    """

    def __init__(self, indexes: RecordTimeIndexes, tracks: dict):
        """记下真正的索引和本批各驱动的更新位置，进度从本批第一组之前开始。

        参数:
            indexes (RecordTimeIndexes): 真正的驱动时刻索引；补写和查询都转给它。
            tracks (dict): 本批各驱动的更新位置，形如{驱动: [有更新的组下标list, 对应时刻int64数组, 已写个数]}；补写时改其中的已写个数。
        返回: None。
        异常: 无。
        """
        self._indexes, self._tracks, self.slot = indexes, tracks, -1

    def _sync(self, driver: str):
        """把一个驱动不晚于当前组的时刻补写进索引；本批没有这个驱动的更新时什么也不做。

        参数:
            driver (str): 驱动名称。
        返回: None。
        异常: 索引的写入或预算错误。
        """
        track = self._tracks.get(driver)
        if track is None:
            return
        rows, times, done = track
        stop = bisect_right(rows, self.slot, done)
        if stop > done:
            self._indexes.observe_times(driver, times[done:stop])
            track[2] = stop

    def flush(self):
        """把本批余下的时刻全部写入（批末调用）。参数: 无。返回: None。异常: 索引的写入或预算错误。"""
        for driver, (rows, times, done) in self._tracks.items():
            if done < len(rows):
                self._indexes.observe_times(driver, times[done:])
                self._tracks[driver][2] = len(rows)

    def count(self, driver: str):
        """先补写截至当前组的时刻，再读取该驱动已写的条数。

        参数:
            driver (str): 驱动名称。
        返回: int。
        异常: 补写时索引的写入或预算错误；驱动未声明时同RecordTimeIndexes.count。
        """
        self._sync(driver)
        return self._indexes.count(driver)

    def last(self, driver: str):
        """先补写截至当前组的时刻，再读取该驱动已写的末时刻。

        参数:
            driver (str): 驱动名称。
        返回: int；还没有写入时为None。
        异常: 补写时索引的写入或预算错误；驱动未声明时同RecordTimeIndexes.last。
        """
        self._sync(driver)
        return self._indexes.last(driver)

    def at(self, driver: str, index: int):
        """先补写截至当前组的时刻，再读取该驱动的一个时刻。

        参数:
            driver (str): 驱动名称。
            index (int): 条目下标，从0起，须小于已写条数。
        返回: int，实际时间（纳秒）。
        异常: 补写时索引的写入或预算错误；越界或短读同RecordTimeIndexes.at。
        """
        self._sync(driver)
        return self._indexes.at(driver, index)

    def lower(self, driver: str, time_ns: int):
        """先补写截至当前组的时刻，再找首个不早于time_ns的时刻。

        参数:
            driver (str): 驱动名称。
            time_ns (int): 实际时间（纳秒）。
        返回: int，条目下标；已写的时刻都早于time_ns时等于已写条数。
        异常: 补写时索引的写入或预算错误；读取错误同RecordTimeIndexes.lower。
        """
        self._sync(driver)
        return self._indexes.lower(driver, time_ns)

    def position(self, driver: str, time_ns: int):
        """先补写截至当前组的时刻，再查实际时刻落在哪两条记录之间。

        参数:
            driver (str): 驱动名称。
            time_ns (int): 实际时间（纳秒）。
        返回: (Fraction记录位置, 是否超出观测)。
        异常: 补写时索引的写入或预算错误；索引为空或读取错误同RecordTimeIndexes.position。
        """
        self._sync(driver)
        return self._indexes.position(driver, time_ns)

    def shift(self, driver: str, time_ns: int, offset_ns: int, step_ns: int):
        """先补写截至当前组的时刻，再按周期偏移记录位置。

        参数:
            driver (str): 驱动名称。
            time_ns (int): 实际锚点时间（纳秒）。
            offset_ns (int): 带符号的偏移（纳秒），负数向前、正数向后。
            step_ns (int): 正的周期（纳秒）。
        返回: (实际时刻int, 是否被首尾裁剪)。
        异常: 补写时索引的写入或预算错误；索引为空、周期非法或读取错误同RecordTimeIndexes.shift。
        """
        self._sync(driver)
        return self._indexes.shift(driver, time_ns, offset_ns, step_ns)


def _column_compilable(root):
    """判断一棵表达式树能否由按列驱动求值。

    参数: root为已校验的表达式根节点。
    返回: bool。不含where、宿主函数和原码函数的树都可以：整列子集内的节点整列计算，其余子树原样求值。
        where的“活动分支”要逐组查询上一组状态，宿主函数的调用次数会因去重而改变，原码要求信号另带一份
        原始整数，这三种仍走原逐组循环。
    异常: 无。
    """
    pending = [root]
    while pending:
        node = pending.pop()
        if node.operator in ('where', 'host_function', 'enum_code'):
            return False
        pending.extend(node.args)
    return True


def _plain_bound(value):
    """判断一个界限或无效值能否在float64数组上精确比较。

    参数: value为声明中的int或float。返回: bool；float一律可以，int须在正负2的53次方以内。
    异常: 无。bool、文本等其他类型返回False，由调用方退回逐值处理。
    """
    return type(value) is float or type(value) is int and -_EXACT_INT <= value <= _EXACT_INT


class _Normalizer:
    """一个信号的整列归一化。

    FLOAT64信号，参考后端：逐值结果与normalize_reference加_reference_scalar相同。
    FLOAT64信号，NumPy后端：直接调用逐条归组所用的同一个数组归一化核，只是一次交入整列而不是一个值。
    整数、枚举、布尔信号：原值去重后交给逐条归组所用的同一个打包函数，再按行铺开；取值列的类型分别是
    int64、uint64、int64（枚举存标签在标签域中的位置）和bool。
    """

    def __init__(self, definition, backend):
        """预先算好不随数据变化的部分。

        参数: definition为不要求原码的信号声明；backend为'reference'或'numpy'。返回: None。异常: 无。
        声明中的界限若不能在float64上精确比较（超过2的53次方的整数），参考后端整列一律退回逐值处理。
        """
        self._definition = definition
        self._backend = backend
        self.dtype = DTYPES[definition.dtype]
        self._discrete = definition.dtype is not D.FLOAT64
        if self._discrete:
            return
        self._scale, scale_quality = _exact_float(definition.scale)
        self._offset, offset_quality = _exact_float(definition.offset)
        # 系数本身不能精确转成float时，所有通过前几项检查的值都以这个原因判为无效。
        self._failure = int(scale_quality | offset_quality)
        bounds = [item for pair in definition.invalid_ranges for item in pair]
        bounds += list(definition.valid_range or ())
        numbers = [item for item in definition.invalid_values if type(item) in (int, float)]
        self._plain = all(_plain_bound(item) for item in bounds + numbers)

    def columns(self, mode, column, count):
        """归一化一列原值。

        参数: mode为取值方式（'clock'表示纯时钟信号，不取值）；column为float64数组、int64数组、list，
            或None（本帧没有该字段）；count为行数。
        返回: (valid, quality, values)，长度均为count；无效处values为0。
        异常: mode为'column'时AnalysisError（适用条件已排除，出现即内部错误）；逐值路径沿用原归一化的类型错误。
        """
        if mode == 'clock' or column is None and not self._discrete:
            # 纯时钟信号只提供更新时间；缺字段按缺值处理。两者都是“无效、原因为缺失”。
            return (np.zeros(count, dtype=bool), np.full(count, _MISSING, dtype=np.uint16),
                    np.zeros(count, dtype=self.dtype))
        if self._discrete:
            return self._packed(column, count)
        if mode == 'column' and self._backend == 'numpy':
            return self._numpy(column, count)
        if mode != 'reference':
            raise AnalysisError('Column driving only accepts signals normalized by the reference backend or number columns of the NumPy backend')
        definition = self._definition
        if not hasattr(column, 'dtype') or not self._plain:
            return self._slow(column, count)
        kind = float
        if column.dtype.kind == 'i':
            # 整数列只有全部在正负2的53次方以内时才能无损转成float64整列处理。
            if len(column) and (int(column.min()) < -_EXACT_INT or int(column.max()) > _EXACT_INT):
                return self._slow(column, count)
            kind, column = int, column.astype(np.float64)
        quality = np.zeros(count, dtype=np.uint16)
        pending = np.ones(count, dtype=bool)
        with np.errstate(all='ignore'):
            # 以下各项按normalize_reference的先后顺序判定，先命中的原因生效。
            hit = ~np.isfinite(column)
            quality[hit] = int(Q.NONFINITE)
            pending &= ~hit
            hit = np.zeros(count, dtype=bool)
            for item in definition.invalid_values:
                # 明示无效值须类型相同才算命中：整数列只比整数，浮点列只比浮点。
                if type(item) is kind:
                    hit |= column == item
            for low, high in definition.invalid_ranges:
                hit |= (column >= low) & (column <= high)
            hit &= pending
            quality[hit] = int(Q.OUT_OF_RANGE)
            pending &= ~hit
            if self._failure:
                quality[pending] = self._failure
                return np.zeros(count, dtype=bool), quality, np.zeros(count, dtype=np.float64)
            result = column * self._scale + self._offset
            hit = pending & ~np.isfinite(result)
            quality[hit] = int(Q.NONFINITE)
            pending &= ~hit
            if definition.valid_range is not None:
                low, high = definition.valid_range
                hit = pending & ~((result >= low) & (result <= high))
                quality[hit] = int(Q.OUT_OF_RANGE)
                pending &= ~hit
        result[~pending] = 0.0
        return pending, quality, result

    def _numpy(self, column, count):
        """NumPy后端的归一化：与逐条归组对每个值调用的数组核相同，逐元素结果不随一次交入多少个值而变。

        参数: column为float64数组、int64数组或list；count为行数。
        返回: 同columns。异常: 原归一化的类型错误。
        数组列直接交给normalize_numpy；list列（混有None、文本、超大整数等）交给原打包函数按原类型分组。
        """
        if hasattr(column, 'dtype') and column.dtype in (np.dtype('float64'), np.dtype('int64')):
            packed = normalize_numpy(self._definition, np.ascontiguousarray(column))
            values, valid, quality = packed.values, packed.valid, packed.quality
        else:
            originals = column.tolist() if hasattr(column, 'dtype') else column
            values, valid, quality, _ = _pack_numeric_columns(self._definition, tuple(originals), 'numpy')
        # 无效处的存储占位统一为0，与本模块其他列的约定一致。
        return valid.astype(bool), quality.astype(np.uint16), np.where(valid, values, 0.0).astype(np.float64)

    def _packed(self, column, count):
        """整数、枚举、布尔信号的归一化：原值去重后交给原打包函数，再按行铺开。

        参数: column为float64数组、int64数组、list，或None（本帧没有该字段，全部按缺值处理）；count为行数。
        返回: (valid, quality, values)；values的类型见类说明，无效处是打包函数留下的占位。
        异常: 原打包函数的类型错误。
        打包函数对每个值独立判定，去重不改变任何一行的结果；它也是逐条归组在NumPy后端和枚举信号上
        调用的函数，参考后端的非枚举信号逐条归组时改用_reference_scalar，两者的取值、有效性和原因相同。
        去重时区分原值的类型：True与1、1与1.0是不同的原值。
        """
        if column is None:
            originals, inverse = (None,), np.zeros(count, dtype=np.intp)
        elif hasattr(column, 'dtype'):
            distinct, inverse = np.unique(column, return_inverse=True)
            originals, inverse = tuple(distinct.tolist()), inverse.reshape(-1)
        else:
            try:
                slots, inverse = {}, np.empty(count, dtype=np.intp)
                for index, original in enumerate(column):
                    # 非数（NaN）与自身不相等，统一用一个键。
                    key = (type(original), original) if original == original else (float, 'nan')
                    inverse[index] = slots.setdefault(key, len(slots))
                originals = tuple(column[int(index)] for index in
                                  np.unique(inverse, return_index=True)[1].tolist())
            except TypeError:
                # 原值不可哈希（不是原生标量）：不去重，交给打包函数按原规则报错。
                originals, inverse = tuple(column), np.arange(count, dtype=np.intp)
        values, valid, quality, _ = _pack_numeric_columns(self._definition, originals, self._backend)
        return valid.astype(bool)[inverse], quality.astype(np.uint16)[inverse], values[inverse]

    def _slow(self, column, count):
        """逐值调用原归一化。参数: column为数组或list；count为行数。返回: 同columns。异常: 原归一化的类型错误。"""
        originals = column.tolist() if hasattr(column, 'dtype') else column
        valid = np.zeros(count, dtype=bool)
        quality = np.zeros(count, dtype=np.uint16)
        values = np.zeros(count, dtype=np.float64)
        for index, original in enumerate(originals):
            scalar = _reference_scalar(self._definition, original)
            if scalar.valid:
                valid[index], values[index] = True, scalar.value
            else:
                quality[index] = int(scalar.quality)
        return valid, quality, values


def column_session_reason(session):
    """说明一份已建好算子的会话为什么不能改用按列驱动。

    参数: session为RecordSessionCalculations，已完成_prepare_operators。
    返回: None表示可以按列驱动；否则是一个简短的原因标签，供测试和内部核对统计各类计划走了哪条路径。
    异常: 无；只读取已建好的对象，不读输入。
    """
    plan = session._plan
    if not COLUMN_SESSION:
        return 'switch_off'
    if plan.execution.backend not in ('reference', 'numpy'):
        return 'backend'
    if session._state is None:
        return 'no_state'
    if len(session._cursors) != 1:
        return 'sources'
    cursor = session._cursors[0]
    if cursor._groups is None or not (cursor.column_blocks or cursor.series_blocks):
        return 'not_column_blocks'
    # 这些消费者要逐组接收数据，仍走原循环。
    # 不在此列的几种“事件之后的消费者”不需要逐组数据：按实际时间推进的事件时长在事件交付时当即算出；
    # 窗口在读取结束后由全部事件生成片段，片段范围的计算查事件历史；汇总随每一行结果的写出而累计。
    # 事件时长或窗口按固定间隔、DBC周期推进时用的驱动时刻索引由本模块整列写入（见_run与_PacedIndexes）；
    # 报警时长按固定间隔或DBC周期累计的规则，在逐点重放里照原循环的位置登记驱动报文的到达。
    # 导出里只有“另写整个会话的信号”（signal_csv、signal_mf4）、来源按列块读取、选中的信号都在状态里时，样本由按列驱动按原先后交给导出对象
    # （PERF-ROUND3-01/G4）；导出原始报文、按片段写信号、信号表与内存来源的导出仍逐组处理。
    # 报告里曲线的取数（session._curves，HTML-REPORT-01/E2）同样整列接收，所以不列在下面、也不影响走哪条路径。
    exports = session._exports
    export_by_columns = (exports is not None and exports._option is None and cursor.column_blocks
                         and all(item._history is None and all(name in session._state.definitions for name in item._names) for item in exports.signals))
    for label, present in (('message_calculations', session._messages),
                           ('transforms', session._transform_stages),
                           ('direct', session._direct_binding is not None),
                           ('exports', exports is not None and not export_by_columns),
                           ('diagnostics', session._diagnostics is not None)):
        if present:
            return label
    groups = cursor._groups
    # 纯时钟信号只提供更新时间（只有原始报文来源有）；其余信号不能要求原码（原码要随样本另带一份原始整数）。
    clocks = groups._clock_values if cursor.column_blocks else ()
    if any(item.capture_code and item.name not in clocks for item in session._state.definitions.values()):
        return 'signal_type'
    # 归组交付的每个信号都要在状态中，否则“哪些时刻算一组”与原循环不同。
    listed = ([item[0].name for items in groups._fields.values() for item in items] if cursor.column_blocks
              else groups._refs)
    # 只为报告的曲线多读的信号（cursor.side_names）除外：接收时就把它们的行去掉，不进时间组。
    if any(name not in session._state.definitions and name not in cursor.side_names for name in listed):
        return 'unlisted_signal'
    # 驱动时刻索引的每个驱动都要在状态中：它“在哪些组有更新”取自最近更新表。
    if session._time_indexes is not None and any(name not in session._state.definitions
                                                 for name in session._time_indexes._counts):
        return 'time_indexes'
    live = False
    for index, pair in enumerate(session._expressions):
        if index in session._constant_calculations:
            continue
        live = True
        for expression in pair:
            if expression is not None and (expression._has_where or not _column_compilable(expression._static.root)):
                return 'expression'
    # 条件里有时间比较的规则（TIME-COND-01）由按列驱动直接支持：切点作截止候选，两组之间照样补条件点。
    # 只有一种情况不能：时间比较按信号表、内存来源换算，而那个来源不是本次按列读取的来源，规则开始时拿不到它的第一条记录。
    if any(owner.waits_for_first_record and owner._request.time_source != cursor.source_name for owner in session._rules):
        return 'time_conditions'
    # 规则可以有多条。条件都要能整列求值、依赖都来自这一个来源；规则的形态不限：满足column_capable的
    # 整批推进（多条规则的写出次序由ColumnSession._advance_ordered重放），其余由_advance_replay逐点重放。
    for owner in session._rules:
        # 没有信号依赖的条件只在它含时间比较（TIME-COND-01）时可以：这时它的取值只要时间列，按列路径照样整列算出。
        if (not owner._expressions or owner.sources != frozenset((session._cursors[0].source_name,))
                or any(expression._has_where or not (expression._definitions or expression._comparisons)
                       or not _column_compilable(expression._static.root) for expression in owner._expressions)):
            return 'rules'
        live = True
    if session._edit_values is not None:
        # 改写报文时from用到的名字（CAN-TOOLS-04/D2）：能整列求值的，值按列记进历史；其余仍逐组处理。
        for track in session._edit_values.live:
            live = True
            if track.expression._has_where or not _column_compilable(track.expression._static.root):
                return 'edit_values'
    if session._scope_calculations is not None:
        for value, condition, _, _, _, constant in session._scope_calculations._streams.values():
            if constant:
                # 不依赖任何信号的流只在结束时写入首末两点，不需要逐组处理。
                continue
            live = True
            for expression in (value, condition):
                if expression is not None and (expression._has_where or not _column_compilable(expression._static.root)):
                    return 'scope_calculations'
    # 只导出信号、没有计算的计划同样按列处理。
    return None if live or export_by_columns else 'no_calculation'


def integrals_by_columns(plan: 'AnalysisPlan') -> bool:
    """只含积分、原本由积分专用通道处理的计划，是否改由按列路径处理（PERF-ROUND3-01）。

    参数: plan为已选定后端的计划（AnalysisPlan）。
    返回: bool。True时运行不走文件面积并行、组点并行和同帧直接积分这三条专用通道，
        计划检查与explain也按普通路径说明读取进程和暂存。
    异常: 无；只看计划本身，不读输入。
    依据: 十个真实BLF上按列路径比专用通道快两到三倍（按时间排与按先后读都是），十个ASC上快约一成，结果相同。
    条件: 专用通道本来适用（direct_integral_inputs，它已排除规则、窗口、导出、诊断与逐消息计算）；
        按列读取与按列驱动的开关都开着；只有一个来源；各积分表达式都能整列求值。
        环境变量CHRONAXIS_DIRECT_INTEGRALS=1时返回False，保留专用通道，供对照测量和专用通道自己的测试使用。
    """
    if os.environ.get('CHRONAXIS_DIRECT_INTEGRALS') == '1' or not COLUMN_SESSION or len(plan.sources) != 1:
        return False
    from .record_source_cursor import COLUMN_BLOCKS
    from .same_frame_integrals import direct_integral_inputs
    if not COLUMN_BLOCKS or direct_integral_inputs(plan) is None:
        return False
    return all(_column_compilable(item.signal.root) for item in plan.calculations)


def column_session_applies(session):
    """判断一份已建好算子的会话能否改用按列驱动。

    参数: session为RecordSessionCalculations，已完成_prepare_operators。
    返回: bool。True时全部会话级计算项由ColumnSession驱动；False时保持原逐组循环。
    异常: 无。
    """
    return column_session_reason(session) is None


class ColumnSession:
    """借用会话的状态、归组、表达式和累计器，按批驱动它们；自己只拥有批内临时数组的预算。"""

    def __init__(self, session):
        """记下要驱动的对象并为每个不同的表达式编译整列程序。

        参数: session为column_session_applies返回True的RecordSessionCalculations。
        返回: None。异常: 预算或编译错误；构造失败时没有需要另行清理的子资源。
        """
        self._budget = session._budget
        self._held_cost = self._fixed_cost = self._work_cost = self._series_cost = 0
        # 信号表、内存来源：还没有到读取进度的样本，按信号存放，每个信号的各段按到达先后排列；
        # 每段为(时间, 序号, 有效, 原因, 取值)五个等长数组。
        self._series_wait = {}
        # 迄今最大的样本时间、已放行的最后一个时间。
        self._series_maximum, self._series_last = None, None
        # 本来源交来的是信号批（信号表、内存来源）而不是原始报文列块。
        self._series = not session._cursors[0].column_blocks
        self._closed = self._failed = False
        self._state, self._groups = session._state, session._cursors[0]._groups
        self._source = session._cursors[0].source_name
        self._source_ends = session._source_ends
        definitions = self._state.definitions
        _reserve_owned_ram(self, 65536 + 8192 * (len(definitions) + len(session._calculations)), '_fixed_cost')
        self._backend = session._plan.execution.backend
        self._normalizers = {name: _Normalizer(definition, self._backend)
                             for name, definition in definitions.items()}
        # 各信号取值列的数组类型与枚举标签域（非枚举为空）。
        self._dtypes = {name: item.dtype for name, item in self._normalizers.items()}
        self._labels = {name: tuple(dict.fromkeys(label for _, label in definition.choices))
                        if definition.dtype is D.ENUM else () for name, definition in definitions.items()}
        # 每个信号截至上一批的最后一次更新：(时间, 序号, 是否有效, 原因, 数值, 定义, 来源引用, 取值方式)。
        self._latest = {}
        self._pending = []
        self._held = None
        # 另写信号（PERF-ROUND3-01/G4，MF4-01/D2）：各导出对象、它们选中的信号名，以及已收到、还没交给导出对象的各段更新。
        self._signal_exports = () if session._exports is None else tuple(session._exports.signals)
        self._export_names = frozenset(name for item in self._signal_exports for name in item._names)
        # 报告里曲线的取数（HTML-REPORT-01/E2），不画时为None；每批收到就交，不用等到处理。
        self._curves = session._curves
        self._curve_names = frozenset() if self._curves is None else frozenset(self._curves.names)
        # 只为曲线多读的信号：各自的归一化。它们不在状态里，它们的行不参与时间组。
        self._side = {item.name: _Normalizer(item, self._backend) for item in session._cursors[0]._definitions
                      if item.name in session._cursors[0].side_names}
        self._export_rows = []
        if self._signal_exports:
            self._groups.want_ranks = True
        self._previous_time = None
        self._group_count = 0
        # 相同表达式、相同驱动的多个计算项共用一份求值结果，与原循环的同组复用相同。
        self._programs, self._targets = {}, []
        for index, (calculation, pair) in enumerate(zip(session._calculations, session._expressions)):
            if index in session._constant_calculations:
                continue
            keys = [self._register(expression) for expression in pair]
            self._targets.append((calculation, keys[0], keys[1], bool(getattr(calculation, '_samples', False))))
        # 事件范围计算：每个表达式流一份历史，按列写入。
        self._scope = session._scope_calculations
        self._histories = []
        # 各流的键与它的数值程序；重放写出次序时用来查各流的驱动点。
        self._streams = []
        sparse = False
        if self._scope is not None:
            for key, (value, condition, history, _, _, constant) in self._scope._streams.items():
                if not constant:
                    self._histories.append((history, self._register(value), self._register(condition)))
                    self._streams.append((key, history, self._histories[-1][1]))
                    # 指定了驱动信号的流（固定间隔或DBC周期）只在驱动报文处有点，可能比事件稀疏。
                    sparse |= value._driver is not None
        # 改写报文时from用到的名字（CAN-TOOLS-04/D2）：(历史, 整列程序)。只在用到的信号有更新的组求值，写入次序不影响别的结果。
        self._taken, self._edit_values = [], session._edit_values
        for track in () if session._edit_values is None else session._edit_values.live:
            root = track.expression._static.root
            run = self._compile(root)
            self._taken.append((track.history, dict(run=run, dtype=root.dtype, driver=None, names=tuple(track.expression._static.dependencies), logical=False,
                                                    boxed=isinstance(run, _Leaf) and run.boxed, last=None)))
        # 规则：条件表达式的整列程序，以及跨批保留的“最后一个条件点之后”的状态。
        self._rules = []
        for owner in session._rules:
            # 每个条件表达式一项；整批推进只用第一项（那时规则只有一个条件）。
            items = []
            for expression in owner._expressions:
                root = expression._static.root
                run = self._compile(root)
                # expression是原条件：条件里有时间比较时（TIME-COND-01），切点挂在它上面（信号表、内存来源到规则开始时才挂上）。
                items.append(dict(run=run, names=tuple(name for name, _ in expression._definitions),
                                  logical=expression._boolean_short_circuit, dtype=root.dtype,
                                  boxed=isinstance(run, _Leaf) and run.boxed, tail=None, expression=expression))
            self._rules.append(dict(owner=owner, run=items[0]['run'], names=items[0]['names'],
                                    logical=items[0]['logical'], expression=items[0]['expression'],
                                    started=False, tail=None, items=items,
                                    proxies=[_ReplayExpression(self, item) for item in items]))
        # 序列要逐个条件点接收两条规则的点与事件；任何一条规则不能整批推进时，各规则之间的先后也只能逐组排。
        # 有序列时每条规则都带逐点消费者，因而都不满足column_capable，下面“有序列”这个条件已被后一个蕴含；
        # 仍然写出来，是为了让“有序列就重放”不依赖那条间接关系。
        self._sequences = session._sequences
        self._cursors = session._cursors
        # 驱动时刻索引（事件时长或窗口按固定间隔、DBC周期推进时才有）及它的各个驱动。
        self._indexes = session._time_indexes
        self._index_drivers = () if self._indexes is None else tuple(self._indexes._counts)
        # 事件时长按固定间隔或DBC周期推进：它在每个时间组和每次事件交付时查索引，“逐组处理到这一组时
        # 索引里有什么”决定等待中的事件何时结算、时长行写在哪里，所以这样的计划逐点重放。
        # 只有窗口用索引时不必：窗口在读取结束后才查，那时索引已经写全。
        self._durations = session._event_durations
        self._paced = (self._indexes is not None and self._durations is not None
                       and any(step is not None for step in self._durations._steps.values()))
        self._replay = (self._sequences is not None or self._paced
                        or any(not entry['owner'].column_capable for entry in self._rules))
        # 重放时本批各驱动“在哪些组有更新”，由_run备好、_advance_replay取用。
        self._index_tracks = None
        # 重放时当前处理到本批的第几组（-1为本批开始之前）、本批的最近更新表和来源末端。
        self._replay_row, self._replay_latest, self._replay_end = -1, None, None
        # 读取结束后的收尾（各规则结束、序列处理余下的时刻）只做一次。
        self._replay_closed = False
        self._replay_state = _ReplayState(self)
        # 序列按固定间隔或DBC周期推进时要知道哪些组里有它的驱动信号更新。
        marks = set()
        if self._sequences is not None:
            marks = {choice.driver for name, choice in session._plan.intervals.resolved
                     if name in self._sequences._steps and choice.driver is not None}
        self._replay_marks = tuple(sorted(marks))
        # 逐点重放时哪些规则可以略过“条件点与上一个完全相同”的时间组（见_advance_replay）：规则自己允许、
        # 每个条件表达式都是整列算出的BOOL值，并且序列（如果有）都按实际时间等待响应。
        timed = self._sequences is None or all(step is None for step in self._sequences._steps.values())
        for entry in self._rules:
            owner = entry['owner']
            entry['quiet'] = (COLUMN_QUIET and timed and owner.quiet_capable
                              and all(item['dtype'] is D.BOOL and not item['boxed'] for item in entry['items']))
            # 序列要不要接收这条规则的条件点。
            entry['paired'] = (self._sequences is not None
                               and owner._request.rule_id in self._sequences._needed)
            # 报警时长按固定间隔或DBC周期累计的规则：重放时要登记它的驱动信号在哪些组到达。
            entry['clock'] = owner._driver if owner._alarm is not None and owner._step is not None else None
        # BOOL条件各种取值对应的ScalarValue，反复使用。
        self._truths = {}
        # 事件要不要按逐组处理的次序重放：只有一条规则、且各流每组都有点时，事件一出现就能结算它的指标，
        # 写出次序自然与逐组处理相同；多条规则，或有流只在驱动报文处有点时，要排出各事件与各指标的先后。
        self._ordered = (len(self._rules) > 1 or sparse) and not self._replay
        self._installed = False

    def _register(self, expression):
        """登记一个驱动表达式的整列程序，相同表达式、相同驱动只登记一次。

        参数: expression为DriverExpression或None。返回: 程序表的键，或None。异常: 编译错误。
        """
        if expression is None:
            return None
        key = (expression._static.identity, expression._driver)
        if key not in self._programs:
            root = expression._static.root
            run = self._compile(root)
            self._programs[key] = dict(
                run=run, dtype=root.dtype, driver=expression._driver,
                names=tuple(name for name, _ in expression._definitions),
                logical=root.dtype is D.BOOL and expression._boolean_short_circuit,
                boxed=isinstance(run, _Leaf) and run.boxed, last=None)
        return key

    def _compile(self, root):
        """把一棵表达式树编译成整列程序；整列子集之外的子树用本会话后端的原求值核原样求值。

        参数: root为表达式根节点。返回: callable(context, count)->(valid, quality, values)。异常: 编译错误。
        """
        definitions, backend = self._state.definitions, self._backend
        return _compile_array_program(root, lambda node: _Leaf(node, backend, definitions))

    def _require_open(self):
        """拒绝关闭或失败后的使用。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._failed:
            raise ResultClosedError('Column driving is closed or failed')

    def receive(self, chunk, projection):
        """接收读取器交来的一段列块，整理成各信号的更新并归一化后暂存，等本轮读取返回再处理。

        参数: chunk为CANColumnChunk；projection为本次读取的报文投影。返回: None。
        异常: 归组整理的身份、时间错误，归一化的类型错误，或预算错误；失败后不可继续使用。
        """
        self._require_open()
        try:
            times, sequences, updates = self._groups.column_updates(chunk, projection)
            if self._side:
                times, sequences, updates = self._take_side(times, sequences, updates)
            if len(times):
                piece = (times, sequences, [
                    (definition, ref, mode, positions,
                     self._normalizers[definition.name].columns(mode, column, len(positions)))
                    for definition, ref, mode, positions, column in updates
                    if definition.name in self._normalizers])
                _reserve_owned_ram(self, self._piece_cost(piece), '_work_cost')
                self._pending.append(piece)
                if self._curves is not None:
                    self._curves.observe_columns([(item[0].name, times[item[3]], item[4][0], item[4][2])
                                                  for item in piece[2] if item[0].name in self._curve_names and len(item[3])])
                if self._export_names:
                    # 要导出的信号：留下这一段的更新和各次更新在所属报文里的次序，等本轮读取返回后按原先后交给导出对象
                    # （那时来源的起点时间已经登记，导出范围的起点与逐组处理时相同）。数组与上面那一段共用，不另记费用。
                    ranks = self._groups.update_ranks
                    chosen = [(item, ranks[item[0].name]) for item in piece[2] if item[0].name in self._export_names]
                    if chosen:
                        self._export_rows.append((times, sequences, chosen))
        except BaseException:
            self._failed = True
            raise
        finally:
            chunk = updates = None

    def _take_side(self, times: 'np.ndarray', sequences: 'np.ndarray', updates: list) -> tuple:
        """把只为曲线多读的信号的更新交给曲线，再去掉只有它们的行（HTML-REPORT-01/E2）。

        参数:
            times (np.ndarray): 这一批各行的时刻（分析时间的纳秒），RawSignalGroups.column_updates返回的第一项。
            sequences (np.ndarray): 各行在来源里的先后序号，与times等长，返回的第二项。
            updates (list): 各信号的更新，返回的第三项；每项是(定义, 来源引用, 取值方式, 所在的行, 取值列)。
        返回: 去掉以后的同样三项；分析拿到的行因此与不画曲线时完全相同。异常: 归一化的类型错误。
        """
        kept, used = [], np.zeros(len(times), dtype=bool)
        for item in updates:
            definition, _, mode, positions, column = item
            normalizer = self._side.get(definition.name)
            if normalizer is None:
                used[positions] = True
                kept.append(item)
            elif len(positions):
                valid, _, values = normalizer.columns(mode, column, len(positions))
                self._curves.observe_columns([(definition.name, times[positions], valid, values)])
        if used.all():
            return times, sequences, kept
        rows = np.cumsum(used) - 1
        return times[used], sequences[used], [(definition, ref, mode, rows[positions], column) for definition, ref, mode, positions, column in kept]

    def receive_series(self, batch):
        """接收信号表或内存来源交来的一批信号列，把已经完整的时间组整理成一段更新暂存。

        参数: batch为来源适配器已校验的SignalBatch；各列已按信号声明归一化（取值、有效性、原因），
            枚举存的是标签在标签域中的位置，与本模块的约定相同。
        返回: None。
        异常: ValueError为来源在已放行的时间组之后又交来不晚于它的样本；预算错误；失败后不可继续使用。
        放行规则与逐组循环所用的BatchSignalGroups相同：批里带读取进度时，时间不晚于进度的样本可以放行，
        但迄今最大时间的那一组要留到出现更晚的样本或读取结束（同一时刻的其他信号可能还没到）；
        没有读取进度的批只存不放。
        """
        self._require_open()
        try:
            for column in batch.series.values():
                count = len(column.time_ns)
                if not count:
                    continue
                times = np.asarray(column.time_ns, dtype=np.int64)
                if column.name in self._curve_names:
                    self._curves.observe_columns([(column.name, times, column.valid, column.values)])
                    if column.name in self._side:
                        continue  # 只为曲线多读的信号，分析不知道它。
                if self._series_last is not None and int(times[0]) <= self._series_last:
                    raise ValueError('A source returned an older sample after a same-time group was delivered')
                _reserve_owned_ram(self, 512 + 48 * count, '_series_cost')
                values = np.asarray(column.values).astype(self._dtypes[column.name], copy=False)
                valid = np.asarray(column.valid, dtype=bool)
                if column.dtype is D.FLOAT64:
                    # 无效处的存储占位统一为0，与本模块其他列的约定一致。
                    values = np.where(valid, values, 0.0)
                self._series_wait.setdefault(column.name, []).append((
                    times, np.asarray(column.sequence, dtype=np.int64), valid,
                    np.asarray(column.quality, dtype=np.uint16), values))
                last = int(times[-1])
                self._series_maximum = last if self._series_maximum is None else max(last, self._series_maximum)
            if batch.watermark_ns is not None:
                self._series_release(int(batch.watermark_ns), True)
        except BaseException:
            self._failed = True
            raise
        finally:
            batch = column = None

    def _deliver_exports(self):
        """把已收到的各段更新里要导出的样本，按原循环交给导出对象的先后做成样本并交出（PERF-ROUND3-01/G4）。

        参数: 无。返回: None。异常: 导出对象与预算的原错误。
        原循环里一个时刻组的样本按报文到达的先后排列，一条报文生成的几个样本按它的安排次序排列；同一时刻的重复报文
        各自都有样本（同刻政策只管计算用哪个值，不影响导出）。这里按“行位置、行内次序”排出同样的先后。
        样本的取值、有效性与原因取自归一化后的各列，与原循环逐条归一化的结果相同。
        """
        rows, self._export_rows = self._export_rows, []
        clocks = self._groups._clock_values
        for export in self._signal_exports:
            if export.by_columns:
                export.observe_columns(self._whole_columns(rows, export._names))
        others = [export for export in self._signal_exports if not export.by_columns]
        wanted = frozenset(name for export in others for name in export._names)
        for times, sequences, chosen in rows:
            chosen = [pair for pair in chosen if pair[0][0].name in wanted]
            if not chosen:
                continue
            prepared, positions, ranks, owners, ordinals = [], [], [], [], []
            for owner, ((definition, ref, mode, where, columns), rank) in enumerate(chosen):
                valid, quality, values = columns
                prepared.append((definition, ref, mode, times[where].tolist(), sequences[where].tolist(), valid.tolist(),
                                 quality.tolist(), values.tolist(), self._labels[definition.name]))
                positions.append(where)
                ranks.append(rank)
                owners.append(np.full(len(where), owner, dtype=np.intp))
                ordinals.append(np.arange(len(where), dtype=np.intp))
            owners, ordinals = np.concatenate(owners), np.concatenate(ordinals)
            # 先按行位置、再按行内次序排；一行里一个信号至多一个样本，所以先后唯一。
            order = np.lexsort((np.concatenate(ranks), np.concatenate(positions)))
            samples = []
            for owner, ordinal in zip(owners[order].tolist(), ordinals[order].tolist()):
                definition, ref, mode, moments, numbers, valid, quality, values, labels = prepared[owner]
                enum = definition.dtype is D.ENUM
                if mode == 'clock':
                    scalar, code = clocks[definition.name], 0
                elif valid[ordinal]:
                    code = values[ordinal]
                    scalar = _scalar_from_validated_fields(labels[code] if enum else code, definition.dtype, True, Q.NONE, labels)
                else:
                    code = values[ordinal]
                    scalar = _scalar_from_validated_fields(None, definition.dtype, False, _QUALITY_BY_MASK[quality[ordinal]], labels)
                samples.append(_record_from_validated_fields(definition.name, moments[ordinal], numbers[ordinal], scalar,
                                                             definition.unit, ref, code if enum else None))
            for export in others:
                export.observe_samples([item for item in samples if item.name in export._names])

    @staticmethod
    def _whole_columns(rows: list, names: 'Collection') -> list:
        """从收到的各段更新里挑出一些信号，做成整列交接用的各项；不看各信号之间的先后。

        参数: rows (list): _export_rows里的各段(时间, 序号, [(更新, 次序), ...])；names (Collection): 要哪些信号。
        返回: (信号名, 时间, 是否有效, 取值)的list，按到达先后；“时钟”信号没有取值，都是无效。异常: 无。
        """
        return [(item[0].name, times[item[3]], np.zeros(len(item[3]), bool) if item[2] == 'clock' else item[4][0], item[4][2])
                for times, _, chosen in rows for item, _ in chosen if item[0].name in names and len(item[3])]

    def _series_release(self, watermark, keep_last):
        """把等待中的样本里可以放行的部分整理成一段更新，放进暂存。

        参数: watermark为读取进度（纳秒），None表示读取已结束、全部放行；
            keep_last为True时留下迄今最大时间的那一组。
        返回: None。异常: 预算错误。
        一段更新里每个样本占一行，行按时间排列；同一信号的样本保持到达的先后（同一信号同一时刻有多个
        样本时由_run按同刻政策处理，它看的就是这个先后与各样本的序号）。同一时刻不同信号的行谁先谁后
        不影响结果：各信号的同刻处理、最新值和求值都只看本信号的行。
        """
        ready, parts = {}, {}
        for name, chunks in self._series_wait.items():
            columns = chunks[0] if len(chunks) == 1 else tuple(np.concatenate(items) for items in zip(*chunks))
            times = columns[0]
            mask = np.ones(len(times), dtype=bool) if watermark is None else times <= watermark
            if keep_last:
                mask &= times != self._series_maximum
            parts[name] = (columns, mask)
            if mask.any():
                ready[name] = tuple(item[mask] for item in columns)
        if ready:
            names = list(ready)
            times = np.concatenate([ready[name][0] for name in names])
            sequences = np.concatenate([ready[name][1] for name in names])
            owners = np.concatenate([np.full(len(ready[name][0]), index, dtype=np.intp)
                                     for index, name in enumerate(names)])
            # 稳定排序：时间相同的行保持接在一起时的先后，所以同一信号的样本仍按到达先后排列。
            order = np.argsort(times, kind='stable')
            owners = owners[order]
            updates = []
            for index, name in enumerate(names):
                own_times, _, valid, quality, values = ready[name]
                # 本信号各样本在整段里的行位置；本信号的各列按同样的先后排好。
                inner = np.argsort(own_times, kind='stable')
                updates.append((self._state.definitions[name], self._groups._refs[name], 'series',
                                np.flatnonzero(owners == index), (valid[inner], quality[inner], values[inner])))
            piece = (times[order], sequences[order], updates)
            _reserve_owned_ram(self, self._piece_cost(piece), '_work_cost')
            self._pending.append(piece)
            self._series_last = int(piece[0][-1])
        # 留下没有放行的样本，并按留下的数量调整费用。
        self._series_wait = {name: [tuple(item[~mask] for item in columns)]
                             for name, (columns, mask) in parts.items() if not mask.all()}
        cost = sum(512 + 48 * len(chunks[0][0]) for chunks in self._series_wait.values())
        if self._series_cost > cost:
            _release_owned_ram(self, self._series_cost - cost, '_series_cost')
        elif self._series_cost < cost:
            _reserve_owned_ram(self, cost - self._series_cost, '_series_cost')

    @staticmethod
    def _piece_cost(piece):
        """估算一段已归一化更新占用的内存。

        参数: piece为(times, sequences, updates)。返回: int字节数；时间与序号各8字节，
            每次更新的行位置、有效性、原因和数值合计按32字节计，另加固定开销。
        异常: 无。
        """
        return 4096 + 16 * len(piece[0]) + sum(256 + 32 * len(item[3]) for item in piece[2])

    def process(self, final):
        """处理已暂存的全部列块；最后一个时间组留到下一次（final为True时一并处理）。

        参数: final为True表示读取已经结束、来源末端已登记在会话的来源末端表中。
        返回: None。异常: 同刻冲突、累计器或预算错误；失败后不可继续使用。
        """
        self._require_open()
        try:
            if self._export_rows:
                self._deliver_exports()
            if final and self._series_wait:
                # 信号表、内存来源：读取结束，留着的样本（含最大时间的那一组）全部放行。
                self._series_release(None, False)
            pieces, self._pending = self._pending, []
            if self._held is not None:
                pieces.insert(0, self._held)
                self._held = None
            if pieces:
                piece = self._join(pieces)
                pieces = None
                if not final and not self._series:
                    # 留下最后一个时间的全部行：同一时刻的后续报文可能在下一段，来源末端也可能随后才知道。
                    # 信号批来源不必再留：receive_series只放行已经完整的时间组，迄今最大时间的那一组它自己留着；
                    # 原循环也是把放行的组全部处理完才读下一批，读到末尾时留着的组才按“已知来源末端”处理。
                    keep = int(np.searchsorted(piece[0], piece[0][-1], side='left'))
                    self._held = self._slice(piece, keep, len(piece[0]))
                    piece = self._slice(piece, 0, keep)
                if len(piece[0]):
                    self._run(piece[0], piece[1], piece[2],
                              self._source_ends.get(self._source) if final else None, final)
                piece = None
            if final:
                # 最后一批没有新的时间组时，规则的收尾仍要进行。
                self._install()
                if self._edit_values is not None:
                    self._edit_values.observe_ends(self._source_ends)
                if self._replay:
                    self._advance_replay(None, np.zeros(0, dtype=np.int64), self._source_ends.get(self._source),
                                         True, None, None, None)
                elif self._ordered:
                    self._advance_ordered(None, np.zeros(0, dtype=np.int64), self._source_ends.get(self._source),
                                          True, None, None, None)
                else:
                    for entry in self._rules:
                        self._advance_rule(entry, None, np.zeros(0, dtype=np.int64),
                                           self._source_ends.get(self._source), True)
            # 本批的暂存段与临时数组到此用完；只为留下的最后一组保留费用。
            held_cost = 0 if self._held is None else self._piece_cost(self._held)
            if self._work_cost > held_cost:
                _release_owned_ram(self, self._work_cost - held_cost, '_work_cost')
            elif self._work_cost < held_cost:
                _reserve_owned_ram(self, held_cost - self._work_cost, '_work_cost')
        except BaseException:
            self._failed = True
            raise

    @staticmethod
    def _join(pieces):
        """把若干段更新按到达顺序接成一段。

        参数: pieces为(times, sequences, updates)的list；updates每项为
            (定义, 来源引用, 取值方式, 行位置数组, (valid, quality, values))。
        返回: 合并后的一段，结构相同；同一信号的各段合成一项，行位置改成合并后的下标。
        异常: 无。
        """
        if len(pieces) == 1:
            return pieces[0]
        merged, offset = {}, 0
        for times, _, updates in pieces:
            for definition, ref, mode, positions, columns in updates:
                entry = merged.setdefault(definition.name, (definition, ref, mode, [], [[], [], []]))
                entry[3].append(positions + offset)
                for target, column in zip(entry[4], columns):
                    target.append(column)
            offset += len(times)
        return (np.concatenate([piece[0] for piece in pieces]), np.concatenate([piece[1] for piece in pieces]),
                [(definition, ref, mode, np.concatenate(positions), tuple(np.concatenate(item) for item in columns))
                 for definition, ref, mode, positions, columns in merged.values()])

    @staticmethod
    def _slice(piece, start, stop):
        """取出一段更新中[start, stop)行的部分。

        参数: piece为(times, sequences, updates)；start、stop为行下标范围。
        返回: 结构相同的一段，行位置相对start；范围内没有更新的信号不出现。
        异常: 无。
        """
        times, sequences, updates = piece
        result = []
        for definition, ref, mode, positions, columns in updates:
            low, high = np.searchsorted(positions, (start, stop))
            if high > low:
                result.append((definition, ref, mode, positions[low:high] - start,
                               tuple(item[low:high] for item in columns)))
        return times[start:stop], sequences[start:stop], result

    def _run(self, times, sequences, updates, end, final=False):
        """处理一批完整的时间组：同刻处理、最新值、表达式求值和交付。

        参数: times、sequences为保留行的时间与序号；updates为_slice的结果；
            end为None，或读取结束后本来源的末端时间（只在最后一批给出）；final为True表示这是最后一批。
        返回: None。异常: 同刻冲突、累计器或预算错误。
        """
        # 行到时间组：时间相同的相邻行属于同一组。
        starts = np.flatnonzero(np.concatenate(([True], times[1:] != times[:-1])))
        group_of_row = np.cumsum(np.concatenate(([False], times[1:] != times[:-1])))
        # 只有含状态内信号更新的时刻才算一组，与原循环“组内没有状态信号就不提交”相同。
        used = np.zeros(len(starts), dtype=bool)
        selected = {}
        conflict = None
        for definition, ref, mode, positions, columns in updates:
            groups = group_of_row[positions]
            valid, quality, values = columns
            rows_sequences = sequences[positions]
            if len(groups) > 1 and (groups[1:] == groups[:-1]).any():
                groups, pick, found = self._same_time(definition, groups, rows_sequences, valid, quality, values,
                                                      times[starts])
                if found is not None and (conflict is None or found < conflict):
                    conflict = found
                valid, quality, values, rows_sequences = valid[pick], quality[pick], values[pick], rows_sequences[pick]
            used[groups] = True
            selected[definition.name] = (definition, ref, mode, groups, rows_sequences, valid, quality, values)
        if conflict is not None:
            # 最早的冲突时刻、其中按名称排序最靠前的信号，与原循环先遇到的那条报错相同。
            raise ValueError(f'Same signal, same time, different values: {conflict[1]}@{conflict[0]}ns')
        if not used.any():
            return
        index_of_group = np.cumsum(used) - 1
        group_times = times[starts][used]
        total = len(group_times)
        _reserve_owned_ram(self, 65536 + 64 * total * (len(self._state.definitions) + 2 * (len(self._programs) + len(self._taken)) + 4),
                           '_work_cost')
        previous_times = np.empty(total, dtype=np.int64)
        previous_times[1:] = group_times[:-1]
        has_previous = np.ones(total, dtype=bool)
        if self._previous_time is None:
            has_previous[0], previous_times[0] = False, 0
        else:
            previous_times[0] = self._previous_time
        # 每个信号：截至各组的最近一次更新（时间、有效性、原因、数值），以及本组是否更新。
        latest = {}
        for name, definition in self._state.definitions.items():
            entry = selected.get(name)
            carry = self._latest.get(name)
            dtype = self._dtypes[name]
            if entry is None:
                where = np.zeros(0, dtype=np.int64)
                valid = np.zeros(0, dtype=bool)
                quality = np.zeros(0, dtype=np.uint16)
                values = np.zeros(0, dtype=dtype)
            else:
                where, valid, quality, values = index_of_group[entry[3]], entry[5], entry[6], entry[7]
            updated = np.zeros(total, dtype=bool)
            updated[where] = True
            # 第0格放上一批留下的最近更新（没有则为“从未观测”），其后依次是本批的各次更新。
            slot = np.cumsum(updated)
            seen = slot > 0 if carry is None else np.ones(total, dtype=bool)
            sample_times = np.concatenate(([0 if carry is None else carry[0]], group_times[where]))[slot]
            sample_valid = np.concatenate(([False if carry is None else carry[2]], valid))[slot]
            sample_quality = np.concatenate(([0 if carry is None else carry[3]], quality)).astype(np.uint16)[slot]
            # 第0格按该信号取值列的类型建立，避免拼接时整数被提升成浮点。
            sample_values = np.concatenate((np.array([0 if carry is None else carry[4]], dtype=dtype), values))[slot]
            latest[name] = (definition.valid_for_ns, updated, seen, sample_times, sample_valid, sample_quality,
                            sample_values)
            if entry is not None:
                self._latest[name] = (int(group_times[where[-1]]), int(entry[4][-1]), bool(valid[-1]),
                                      int(quality[-1]), values[-1].item(), entry[0], entry[1], entry[2])
        if self._index_drivers:
            # 驱动时刻索引：每个驱动在本批哪些组有更新（含无效的更新，与原循环“组里有这个信号的样本”相同）。
            tracks = {}
            for driver in self._index_drivers:
                rows = np.flatnonzero(latest[driver][1])
                if len(rows):
                    tracks[driver] = [rows.tolist(), group_times[rows], 0]
            # 每个驱动时刻一个组下标（列表里的整数对象）和一个时刻；随本批的其他临时数组在批末归还。
            _reserve_owned_ram(self, 56 * sum(len(track[0]) for track in tracks.values()), '_work_cost')
            if self._paced:
                # 事件时长要按逐组处理的进度查索引：留给重放，按重放到的组补写。
                self._index_tracks = tracks
            else:
                # 只有窗口用索引：读取结束后才查，整批写入即可。
                for driver, (_, moments, _) in tracks.items():
                    self._indexes.observe_times(driver, moments)
        results = {key: self._evaluate(program, latest, group_times, previous_times, has_previous, end)
                   for key, program in self._programs.items()}
        any_update = {}

        def updated(names):
            """各组“是否有任一依赖真实更新”，区别于只靠保持值求出的点。参数: 依赖名tuple。返回: bool数组。异常: 无。"""
            if names not in any_update:
                mask = np.zeros(total, dtype=bool)
                for name in names:
                    mask |= latest[name][1]
                any_update[names] = mask
            return any_update[names]
        for calculation, value_key, condition_key, samples in self._targets:
            # 样本类统计要知道本组是否有真实更新。
            flags = updated(self._programs[value_key]['names']) if samples else None
            self._deliver(calculation, results[value_key],
                          None if condition_key is None else results[condition_key], flags)
        # 各流在本批写入之前已到达的最后驱动时刻，重放写出次序时用。
        reached = ({key: history.last_time for key, history, _ in self._streams}
                   if self._ordered or self._replay else None)
        for history, value_key, condition_key in self._histories:
            self._append_history(history, results[value_key],
                                 None if condition_key is None else results[condition_key],
                                 updated(self._programs[value_key]['names']) if history._sample_updates else None)
        for history, program in self._taken:
            rows = np.flatnonzero(updated(program['names']))
            if len(rows):
                # 这里不给来源的末端：只有历史的最后一条可能受它影响，读取结束时由observe_ends一并截断。
                moments = group_times[rows]
                result = self._evaluate(program, self._rows_of(latest, rows), moments, moments, np.ones(len(rows), dtype=bool), None)
                self._append_history(history, result, None, None)
        self._previous_time = int(group_times[-1])
        self._group_count += total
        if self._scope is not None and not self._ordered and not self._replay:
            # 与逐组处理在写入历史之后的结算相同：右端已有驱动点的等待事件现在计算。
            self._scope.flush_ready()
        if final:
            # 规则收尾可能触发事件范围的尾段结算，它要查询最新值状态，所以先装回。
            self._install()
        if self._replay:
            self._advance_replay(latest, group_times, end, final, updated, results, reached)
        elif self._ordered:
            self._advance_ordered(latest, group_times, end, final, updated, results, reached)
        else:
            for entry in self._rules:
                self._advance_rule(entry, latest, group_times, end, final, updated(entry['names']))

    def _advance_ordered(self, latest, group_times, end, final, updated, results, reached):
        """推进全部规则，并按逐组处理的次序交付事件、结算事件指标。

        参数: latest、group_times、end、final同_advance_rule（没有新组时latest为None、group_times为空）；
            updated为callable(依赖名)->各组是否有依赖真实更新；results为本批各程序的求值结果（没有新组时None）；
            reached为{流键: 本批写入之前该流已到达的最后驱动时刻}。
        返回: None。异常: 规则、检测器、事件消费者或事件指标计算的原错误。
        逐组处理的次序是这样的：处理第k组时，各规则依次提交“上一组及其后间隙”的条件点并交付由此产生的
        事件（所以一个事件在“晚于它触发时刻的第一组”交付，同组内按规则先后）；每交付一个事件、以及每组
        把驱动点写进历史之后，都结算一次“右端已有驱动点”的等待事件。检测器在哪个条件点产生事件是确定的：
        点事件在它的开始时刻，持续事件在它的结束时刻，所以由事件自身就能算出它在第几组交付。这里先让各
        规则的检测器走完本批，收齐事件，再按（交付所在的组、规则先后、检测先后）排好逐个交付；交付之前
        把各流“已到达的最后驱动时刻”设成逐组处理到那一刻的值，并先把此前各组里已经可以结算的等待事件
        按组的先后结算掉。
        """
        total = len(group_times)
        collected = []
        for index, entry in enumerate(self._rules):
            events = []
            self._advance_rule(entry, latest, group_times, end, final,
                               None if latest is None else updated(entry['names']), events)
            if events:
                moments = np.array([event.start_ns if event.end_ns is None else event.end_ns for event in events],
                                   dtype=np.int64)
                # 时刻不早于本批最后一组的事件排在本批各组之后：逐组处理要到下一组或读取结束才交付它。
                slots = np.searchsorted(group_times, moments, side='right').tolist()
                collected.extend((slot, index, order, event) for order, (slot, event) in enumerate(zip(slots, events)))
        collected.sort(key=lambda item: item[:3])
        scope = self._scope
        if scope is None or not self._streams:
            for _, index, _, event in collected:
                self._rules[index]['owner'].deliver(event)
            return
        # 各流：本批之前已到达的时刻，本批各驱动点所在的组及其时间。
        tracks = {key: (reached[key] if reached is not None else history.last_time,
                        results[value_key]['rows'] if results is not None else np.zeros(0, dtype=np.int64),
                        results[value_key]['moments'] if results is not None else np.zeros(0, dtype=np.int64))
                  for key, history, value_key in self._streams}

        def horizons(slot):
            """逐组处理完第slot组时各流已到达的最后驱动时刻；slot为-1表示本批开始之前。

            参数: slot为组下标。返回: {流键: 时间或None}。异常: 无。
            """
            found = {}
            for key, (before, rows, moments) in tracks.items():
                count = int(np.searchsorted(rows, slot, side='right'))
                found[key] = int(moments[count - 1]) if count else before
            return found

        def ready_slot(item):
            """一个等待中的事件在逐组处理完第几组之后可以结算。

            参数: item为事件指标等待队列里的一项。返回: 组下标（-1表示本批之前就可以）；本批内不能结算时None。
            异常: 无。
            """
            finish, worst = item[0], -1
            for request in item[2]:
                track = tracks.get(scope._request_stream[request.calculation_id])
                if track is None:
                    # 不依赖任何信号的流要到读取结束才写入。
                    return None
                before, rows, moments = track
                if before is not None and before >= finish:
                    continue
                position = int(np.searchsorted(moments, finish, side='left'))
                if position == len(moments):
                    return None
                worst = max(worst, int(rows[position]))
            return worst

        def settle(limit):
            """把在第limit组之前已经可以结算的等待事件，按逐组处理的先后结算掉。

            参数: limit为组下标（不含）。返回: None。异常: 事件指标计算的原错误。
            """
            slots = sorted({slot for slot in map(ready_slot, scope._queue) if slot is not None and slot < limit})
            for slot in slots:
                scope.set_horizons(horizons(slot))
                scope.flush_ready()
        try:
            for slot, index, _, event in collected:
                settle(slot)
                # 事件在第slot组开头交付，那时历史里只有到第slot-1组为止的驱动点。
                scope.set_horizons(horizons(slot - 1))
                self._rules[index]['owner'].deliver(event)
            settle(total)
        finally:
            scope.set_horizons(None)

    def _append_history(self, history, value, condition, flags):
        """把一个表达式流本批的驱动点按列写入事件范围计算的历史。

        参数: history为RecordValueHistory；value、condition为_evaluate的结果（condition可为None）；
            flags为None，或各组“是否有依赖真实更新”的bool数组。
        返回: None。异常: 值和条件的驱动点不一致时ValueError；历史的写入或预算错误。
        与逐组处理的对应：每组先发失效通知（截断历史里的最后一点），驱动组再追加新点。这里把两个驱动点
        之间的通知并入前一个点的截止；首个驱动点（含）之前的通知作用于上一批留下的末点。
        """
        rows = value['rows']
        if condition is not None and not np.array_equal(rows, condition['rows']):
            raise ValueError('Event values and conditions must share one driver')
        total = len(value['expired'])
        bounds = np.concatenate(([0], rows + 1))
        if history._layout is None:
            # 取值是整数或枚举的流没有按列的记录布局：逐点写入，次序与逐组处理相同。
            self._append_history_points(history, value, condition, flags, bounds, total)
            return
        pairs = [(value, False)] if condition is None else [(value, False), (condition, True)]
        merged, lasts = [], []
        for result, selected in pairs:
            found, low = self._segment_minimum(result, bounds, total)
            if found[0]:
                history.expire_at(int(low[0]), condition=selected)
            if len(rows):
                columns = self._merged_columns(result, found, low)
                merged.append(columns)
                scalar, _ = self._row(result, -1)
                lasts += [scalar, int(columns[4][-1]) if columns[3][-1] else None]
        if not len(rows):
            return
        last = (int(value['moments'][-1]), lasts[0], lasts[1]) + (tuple(lasts[2:]) if condition is not None else (None, None))
        picked = None if flags is None else flags[rows]
        if picked is not None:
            last += (bool(picked[-1]),)
        history.append_columns(value['moments'], merged[0], last,
                               condition=merged[1] if condition is not None else None, updates=picked)

    def _append_history_points(self, history, value, condition, flags, bounds, total):
        """把一个表达式流本批的驱动点逐点写入历史，供取值为整数或枚举的流使用。

        参数: history、value、condition、flags同_append_history；bounds为各段起点，total为组数。
        返回: None。异常: 历史的写入或预算错误。
        次序与逐组处理相同：每组先发数值的失效通知、再发条件的失效通知（都作用于历史里的最后一点），
        驱动组随后追加新点。两个驱动点之间的多次通知取最早的一次，与逐次取小的结果相同。
        """
        rows = value['rows']
        value_cut = self._cuts(*self._segment_minimum(value, bounds, total))
        condition_cut = None if condition is None else self._cuts(*self._segment_minimum(condition, bounds, total))
        moments, scalars, deadlines = self._objects(value)
        selected, selected_deadlines = (None, None) if condition is None else self._objects(condition)[1:]
        picked = None if flags is None else flags[rows].tolist()
        for index in range(len(rows) + 1):
            # 第index段的通知作用于第index-1个驱动点（第0段作用于上一批留下的末点）。
            if value_cut[index] is not None:
                history.expire_at(value_cut[index])
            if condition is not None and condition_cut[index] is not None:
                history.expire_at(condition_cut[index], condition=True)
            if index < len(rows):
                history.append((moments[index], scalars[index], deadlines[index]),
                               None if condition is None else (moments[index], selected[index], selected_deadlines[index]),
                               actual_update=False if picked is None else picked[index])

    @staticmethod
    def _rows_of(latest, rows):
        """取最近更新表中若干组的那几行。参数: latest为_run建立的表；rows为组下标数组。返回: 同结构的dict。异常: 无。"""
        return {name: tuple(item[rows] if hasattr(item, 'dtype') else item for item in entry)
                for name, entry in latest.items()}

    def _snapshot(self, entry, sliced, moments, end, actual):
        """在给定时刻对规则条件求“当前点”和“右侧保持”两种取值及右侧截止，规则同RecordRuleTimeline._snapshot。

        参数: entry为规则条目；sliced为各行对应的最近更新；moments为各行的查询时刻；end为来源末端或None；
            actual为各行“条件的依赖是否在此刻真实更新”的bool数组。
        返回: dict：times及十个条件点字段的数组（同TickColumns的参数），另有has、deadline为各行右侧取值的截止。
        异常: 无。
        点值与右侧值只在来源恰好在该时刻结束时不同：右侧视该来源的信号为已结束，点值仍用保持值。
        截止只在右侧取值有效时存在：非与或表达式取各可用依赖的最早到期（来源末端已知时也是候选）；
        含与或的表达式取输出第一次变成未知或变值的候选时刻。
        条件里有时间比较时（TIME-COND-01），截止另把切点算作候选（见_time_deadline，当前值未知时也有）；
        某个时间比较恰在该时刻变值的点也算作更新（同RecordRuleTimeline._snapshot），“实际中断”仍只看真实更新。
        """
        count = len(moments)
        (point_valid, point_quality, point_values), (valid, quality, values), closing, has, deadline = self._query(
            entry, sliced, moments, end)
        real = actual
        cuts = self._cuts_of(entry)
        if cuts is not None:
            actual = actual | cuts.changes_at(moments.astype(np.int64))
        # 状态码：0为TRUE、1为FALSE、2为UNKNOWN；原因位只在UNKNOWN时非零。
        states = np.where(valid, np.where(values, 0, 1), 2).astype(np.int8)
        points = np.where(point_valid, np.where(point_values, 0, 1), 2).astype(np.int8)
        reasons = np.where(valid, 0, quality).astype(np.uint16)
        point_reasons = np.where(point_valid, 0, point_quality).astype(np.uint16)
        return dict(times=moments.astype(np.int64), states=states, quality=reasons, points=points,
                    point_quality=point_reasons, diagnostic=reasons | point_reasons, actual=actual,
                    observation_end=closing, terminal=np.zeros(count, dtype=bool),
                    actual_unknown=real & ~point_valid, has=has, deadline=deadline)

    @staticmethod
    def _cuts_of(item: dict) -> 'RuleTimeCuts | None':
        """取一个规则条件条目的时间切点（TIME-COND-01）。

        参数: item (dict): 规则条目或其中一个条件表达式条目（带expression，即原DriverExpression）。
        返回: RuleTimeCuts；条件里没有时间比较时为None。
        异常: ValueError为条件里有时间比较却还没有切点（信号表、内存来源的规则尚未开始）。
        """
        expression = item.get('expression')
        if expression is None or not expression._comparisons:
            return None
        if expression._time_cuts is None:
            raise ValueError('the times in this condition have not been converted to the analysis time yet')
        return expression._time_cuts

    def _query(self, item, sliced, moments, end):
        """在给定时刻对一个表达式求“当前点”和“右侧保持”两种取值及右侧截止，规则同
        DriverExpression.evaluate_point_right。

        参数: item为表达式条目（run、names、logical，规则条件另有expression）；sliced为各行对应的最近更新；
            moments为各行的查询时刻；end为来源末端或None。
        返回: (点值三元组, 右侧值三元组, 各行是否恰在来源末端, 各行有没有右侧截止, 右侧截止)；
            三元组为(有效, 无效原因, 取值)数组。异常: 无。
        """
        names, count = item['names'], len(moments)
        cuts = self._cuts_of(item)
        context, candidates = self._context(names, sliced, moments, end, np.ones(count, dtype=bool), cuts)
        valid, quality, values = item['run'](context, count)
        point = (valid, quality, values)
        closing = np.zeros(count, dtype=bool) if end is None else moments == end
        if closing.any():
            context, _ = self._context(names, sliced, moments, end, np.zeros(count, dtype=bool), cuts)
            point = item['run'](context, count)
        if cuts is not None:
            # 含时间比较（TIME-COND-01）：有效期候选与切点一起逐个重算，同DriverExpression._time_deadline。
            has, deadline = self._time_deadline(item, names, sliced, candidates, moments, end, valid, values, cuts)
        elif item['logical']:
            has, deadline = self._logical_deadline(item, names, sliced, candidates, moments, end, valid, values,
                                                   np.arange(count))
        else:
            has = np.zeros(count, dtype=bool)
            deadline = np.full(count, _INT64_MAX, dtype=np.int64)
            for fits, expires, usable in candidates:
                has |= fits
                np.minimum(deadline, expires, out=deadline)
                if end is not None:
                    has |= usable
                    deadline = np.where(usable, np.minimum(deadline, end), deadline)
            has &= valid
        return point, (valid, quality, values), closing, has, deadline

    def _gaps(self, entry, sliced, has, deadline, limits, end, pieces):
        """生成两组之间因依赖到期而出现的条件点，追加到pieces。

        参数: entry为规则条目；sliced为各行对应的最近更新；has、deadline为各行上一个条件点的右侧截止；
            limits为各行“下一个条件点的时刻”，只生成早于它的点；end为来源末端或None；pieces为收集用的list。
        返回: None。异常: 无。
        逐组处理在每个到期时刻重新求值一次并取得新的截止，只要新截止仍早于下一组就再求一次；
        这里照同样的规则，对仍有到期的那些行一轮一轮地整列求值，直到都不再有早于下一点的截止。
        按目前支持的表达式（四则、比较、与或非），截止时刻的输出必为未知，未知的输出不再有截止，
        所以实际只会走一轮；保留循环是为了与逐组处理的规则一致，不依赖这一性质。
        """
        rows = np.flatnonzero(has & (deadline < limits))
        moments = deadline[rows]
        while len(rows):
            part = self._rows_of(sliced, rows)
            snapshot = self._snapshot(entry, part, moments, end, np.zeros(len(rows), dtype=bool))
            pieces.append(snapshot)
            keep = snapshot['has'] & (snapshot['deadline'] < limits[rows])
            rows, moments = rows[keep], snapshot['deadline'][keep]

    def _advance_replay(self, latest, group_times, end, final, updated, results, reached):
        """逐点重放：各规则原来的时间线对象照原逐组循环的次序推进，条件取值来自整批算好的数组。

        参数: 同_advance_ordered。返回: None。异常: 规则、检测器、序列、事件消费者或事件指标计算的原错误。
        原循环处理一个时间组的次序是：各规则依次“组前推进”（提交上一组的条件点，处理到期与等待截止，
        交付事件）；序列处理早于本组的各时刻；更新最新值状态；把驱动点写进事件历史并
        结算可结算的事件指标；序列登记驱动信号；会话级计算；各规则依次“组后取样”（对本组求一次条件）。
        读取结束后各规则依次收尾，序列处理余下的时刻。原循环在来源的末组里每条规则取样后立即收尾；
        取样只改规则自己的状态（恰在声明的范围终点时规则在取样里自行结束，那一步这里照样发生），
        不影响别的规则，所以这里统一放到最后一组之后依次收尾，事件的先后不变。
        这里对每一组照同样的次序调用同样的方法，区别只有：
        - 最新值状态、事件历史和会话级计算已由本批的整列处理完成，这里不再做；规则时间线向“状态”和
          “条件表达式”发出的查询改由_ReplayState与_ReplayExpression按当前组回答；
        - 事件指标“右端已有驱动点才结算”的判断看的是逐组处理到当前组时各流已到达的时刻（_Horizons）。
        - 事件时长按固定间隔或DBC周期推进时，原循环在每组最开头先把本组的驱动时刻写进驱动时刻索引，
          再结算右端已有驱动报文的等待事件；这里每组开头把_PacedIndexes的进度拨到本组，
          有等待中的事件时照样结算一次。
        - 报警时长按固定间隔或DBC周期累计的规则，原循环在它的组前推进之后登记本组的驱动报文
          （clock_group）；这里在同一位置调用同一个方法。
        防抖、迟滞、报警时长、开始结束、window_delta、按固定间隔或DBC周期推进、声明了分析范围等规则形态，
        以及序列，都是规则时间线和检测器自己的逻辑，照常执行，所以不需要逐一改写。
        略过安静的时间组：大多数时间组里条件没有变化，把这样的条件点交给规则只会让检测器记下一个新的
        “上一个点的时间”。允许略过的规则（条目的quiet）每批先算一张表（_quiet_limits），说明从每一组起最远
        可以直接跳到第几组。逐组循环照常进行，只是对正在略过的规则不调用before_group、after_group：
        - 第k-1组照常取样，第k组的before_group照常把它交给检测器；这之后若规则没有另外补过条件点、
          第k组起的条件点与第k-1组完全相同，就问规则检测器在等哪个截止（quiet_deadline），
          从第k组直接跳到第m组：m不超过表里的上限，早于截止，也不越过规则的范围终点；
        - 第k到m-1组不取样；第k+1到m组不调用before_group（那几次调用本来只会把一个相同的点交给检测器，
          两组之间没有到期点可补）；第m组照常取样，第m+1组的before_group照常把它交给检测器，并在截止
          时刻补点。这样检测器在遇到下一个不同的点或截止之前，收到的最后一个点仍是紧挨着它的那一组。
        序列原本在每个时间组都收到所需规则的条件点，等待中的请求在“不早于截止的第一个时间组”结算；
        所需规则在某一组被略过时，由sequences.wake在请求到期的那一组补一个空的处理点，结算的时刻与先后不变。
        事件指标的结算、序列的其他处理仍然每组都做。
        最后一组恰在来源末端时，原循环对每条规则是“取样后立即收尾”，再轮到下一条规则；这里照同样的先后做。
        """
        if self._replay_closed:
            # 最后一批已经带着时间组收过尾；process随后那次“没有新组的收尾”不必再做。
            return
        total = len(group_times)
        times = group_times.tolist()
        scope, sequences = self._scope, self._sequences
        owners = [entry['owner'] for entry in self._rules]
        # 每个表达式为本批每一组备好点值、右侧值、截止和更新标志：BOOL条件共用几个取值对象，只占引用；
        # 其余类型每组两个取值对象；可以略过时间组的规则另有一张每组一个整数的表。
        # 费用随本批的其他临时数组在批末一起归还。
        _reserve_owned_ram(self, total * sum((96 if item['dtype'] is D.BOOL and not item['boxed'] else 512)
                                             + (40 if entry['quiet'] else 0)
                                             for entry in self._rules for item in entry['items']), '_work_cost')
        # 各规则“从第k组起最远可以直接跳到第几组”的表；不能略过时间组的规则为None。
        limits = []
        for entry in self._rules:
            parts = []
            for item, proxy in zip(entry['items'], entry['proxies']):
                if total:
                    sliced = {name: latest[name] for name in item['names']}
                    point, right, closing, has, deadline = self._query(item, sliced, group_times, end)
                    actual = updated(item['names'])
                    proxy.load(times, self._scalars(item, point), self._scalars(item, right),
                               [moment if ok else None for moment, ok in zip(deadline.tolist(), has.tolist())],
                               actual.tolist())
                    if entry['quiet']:
                        cuts = self._cuts_of(item)
                        # 略过判定里的“更新”与规则时间线所见相同：时间比较在该组变值也算（TIME-COND-01）。
                        seen = actual if cuts is None else actual | cuts.changes_at(group_times)
                        parts.append((self._truth_codes(point), self._truth_codes(right), seen, closing, has,
                                      deadline))
                else:
                    proxy.load((), (), (), (), ())
            limits.append(self._quiet_limits(parts, group_times) if parts and total > 1 else None)
        # 哪些组里有序列的驱动信号更新。
        groups = {}
        if total and self._replay_marks:
            flags = {name: latest[name][1] for name in self._replay_marks}
            hit = np.zeros(total, dtype=bool)
            for flag in flags.values():
                hit |= flag
            for row in np.flatnonzero(hit).tolist():
                groups[row] = _GroupNames(times[row], tuple(_Named(name) for name, flag in flags.items() if flag[row]))
        view = None
        if scope is not None and self._streams:
            tracks = {}
            for key, history, value_key in self._streams:
                before = reached[key] if reached is not None else history.last_time
                if total:
                    rows, moments = results[value_key]['rows'], results[value_key]['moments']
                    counts = np.searchsorted(rows, np.arange(total), side='right')
                    lead = int(np.searchsorted(counts, 1, side='left'))
                    reach = [before] * lead + moments[counts[lead:] - 1].tolist()
                else:
                    reach = []
                tracks[key] = (before, reach)
            view = _Horizons(tracks)
            scope.set_horizons(view)
        # 事件时长按固定间隔或DBC周期推进时：换上按重放进度补写的索引；每组开头照原循环检查等待中的事件。
        durations = self._durations if self._paced else None
        paced = None
        if durations is not None:
            paced = _PacedIndexes(self._indexes, self._index_tracks if total and self._index_tracks else {})
            self._index_tracks = None
        # 报警时长按固定间隔或DBC周期累计的规则：各组里它的驱动信号有没有更新（每组一个引用，
        # 费用同样在批末归还），以及交给规则的时间组替身（每条规则一个，逐组只改时间）。
        clocks = [latest[entry['clock']][1].tolist() if total and entry['clock'] is not None else None
                  for entry in self._rules]
        _reserve_owned_ram(self, 8 * total * sum(flags is not None for flags in clocks), '_work_cost')
        marks = [None if flags is None else _GroupNames(0, (_Named(entry['clock']),))
                 for flags, entry in zip(clocks, self._rules)]
        self._replay_latest, self._replay_end = latest, end
        saved = [(owner._expressions, owner._state) for owner in owners]
        proxies = [entry['proxies'] for entry in self._rules]
        paired = [entry['paired'] for entry in self._rules]
        # 每条规则：jump为m时，第m组及之前的before_group、第m组之前的after_group都不调用（-1表示不在略过）；
        # fresh为(最近一次确实取了样的组, 取样之后条件表达式被取值的累计次数)，没有取过样时组记为-2。
        jump = [-1] * len(owners)
        fresh = [(-2, 0)] * len(owners)
        # 恰在来源末端的最后一组的下标；没有这样的组时为-1。
        closing_row = total - 1 if final and end is not None and total and times[-1] == end else -1
        try:
            for entry in self._rules:
                entry['owner']._expressions, entry['owner']._state = entry['proxies'], self._replay_state
            if paced is not None:
                durations._indexes = paced
            for row, moment in enumerate(times):
                self._replay_row = row - 1
                if view is not None:
                    view.slot = row - 1
                if paced is not None:
                    # 原循环在每组最开头先把本组的驱动时刻写进索引，再让事件时长结算右端已有驱动报文的事件。
                    paced.slot = row
                    if durations._queue:
                        durations.observe_group(None)
                for index, owner in enumerate(owners):
                    if row > jump[index]:
                        owner.before_group(moment)
                    if clocks[index] is not None and clocks[index][row]:
                        # 同原循环：组前推进之后、本组取样之前，登记驱动报文的到达。
                        marks[index].time_ns = moment
                        owner.clock_group(marks[index])
                if sequences is not None:
                    sequences.flush_before(moment)
                self._replay_row = row
                if view is not None:
                    view.slot = row
                    if scope._queue:
                        scope.flush_ready()
                if row in groups:
                    sequences.drivers(groups[row])
                # 本组有没有序列所需的规则被略过。
                skipped = False
                for index, owner in enumerate(owners):
                    target = jump[index]
                    if row < target:
                        skipped = skipped or paired[index]
                        continue
                    limit = limits[index]
                    if limit is None:
                        owner.after_group(moment)
                        if row == closing_row:
                            owner.finish(end)
                        continue
                    # 能否从本组起略过：本组的before_group刚把上一组的条件点交给检测器（上一组确实取了样，
                    # 之后规则没有再取过值，即没有补过别的点），并且从本组起条件点与上一组完全相同。
                    if (row > target and limit[row] > row and fresh[index][0] == row - 1
                            and self._asked(proxies[index]) == fresh[index][1]):
                        reach = self._quiet_reach(owner, limit[row], times, row)
                        if reach > row:
                            jump[index] = reach
                            skipped = skipped or paired[index]
                            continue
                    before = self._asked(proxies[index])
                    owner.after_group(moment)
                    after = self._asked(proxies[index])
                    if row == closing_row:
                        owner.finish(end)
                    # 规则尚未开始或已经结束时after_group不取样，这时不算取过样。
                    fresh[index] = (row if after > before else -2, after)
                if skipped:
                    sequences.wake(moment)
            if final:
                if end is not None:
                    for owner in owners:
                        owner.finish(end)
                if sequences is not None:
                    sequences.flush_before()
                self._replay_closed = True
            if paced is not None:
                # 本批没有被查到的驱动时刻在这里写完；之后事件时长直接查真正的索引。
                paced.flush()
        finally:
            for owner, (expressions, state) in zip(owners, saved):
                owner._expressions, owner._state = expressions, state
            if paced is not None:
                durations._indexes = self._indexes
            if view is not None:
                scope.set_horizons(None)
            if total:
                last = np.array([total - 1])
                for entry in self._rules:
                    for item in entry['items']:
                        item['tail'] = self._rows_of({name: latest[name] for name in item['names']}, last)
            self._replay_row, self._replay_latest, self._replay_end = -1, None, None

    @staticmethod
    def _asked(proxies):
        """一条规则的各个条件表达式迄今被取值的总次数。参数: _ReplayExpression的list。返回: int。异常: 无。"""
        count = 0
        for proxy in proxies:
            count += proxy.asked
        return count

    @staticmethod
    def _quiet_reach(owner, limit, times, row):
        """一条规则从第row组起可以直接跳到第几组（跳过的各组不取样，跳到的那一组照常取样）。

        参数: owner为规则时间线；limit为_quiet_limits给出的上限（大于row）；times为本批各组时间的list；
            row为当前组，它的before_group已经调用。
        返回: 组下标；不大于row表示不能略过。异常: 检测器已关闭或失败时的原错误。
        """
        idle, deadline, last = owner.quiet_deadline()
        if not idle:
            return row
        if deadline is not None:
            # 截止时刻要由规则自己补一个条件点（或恰好落在某一组上）：只能跳到早于截止的最后一组，
            # 下一组的before_group再照常处理截止。
            limit = min(limit, bisect_left(times, deadline, row, limit + 1) - 1)
            if limit <= row:
                return row
        # 不越过规则的范围终点：终点所在的组、或终点之后的第一组，要由规则照常收尾。
        return min(limit, bisect_right(times, last, row, limit + 1) - 1)

    @staticmethod
    def _quiet_limits(parts, group_times):
        """算出一条规则在本批里“从第k组起最远可以直接跳到第几组”。

        参数: parts为该规则每个条件表达式一项的(点值码, 右侧值码, 依赖是否真实更新, 是否恰在来源末端,
            有没有右侧截止, 右侧截止)，各为长度等于组数的数组（取值码见_truth_codes）；
            group_times为各组时间，至少两组。
        返回: list[int]，长度等于组数。第k项记为m：m大于k时，第k到m-1组的条件点都与各自的上一组完全相同、
            其后到下一组之前也没有到期点，可以不交给规则；第m组的条件点仍与上一组相同，照常交给规则。
            m不大于k时第k组不能略过。
        异常: 无。
        “完全相同”是指每个条件表达式都满足：当前点与右侧取值相同（同为真、同为假，或原因相同的未知），
        并且与上一组的取值相同；取值为未知时还要求“依赖是否真实更新”与上一组相同（取值已知时这个标志
        只在取值变化的那个点上起作用）。恰在来源末端的组及其后一组、每批的第一组（它的上一个点在上一批）
        不算相同。
        一组之后、下一组之前有依赖到期时，规则要在到期时刻补一个条件点，所以这一组可以是跳到的终点，
        不能是被略过的组；每批最后一组的下一组时刻还不知道，同样处理。
        """
        total = len(group_times)
        same = np.ones(total, dtype=bool)
        same[0] = False
        expiring = np.zeros(total, dtype=bool)
        expiring[-1] = True
        for point, right, actual, closing, has, deadline in parts:
            same &= (point == right) & ~closing
            same[1:] &= ((point[1:] == point[:-1]) & (right[1:] == right[:-1]) & ~closing[:-1]
                         & ((point[1:] < 0) | (actual[1:] == actual[:-1])))
            expiring[:-1] |= has[:-1] & (deadline[:-1] < group_times[1:])
        # 不能被略过的组（条件点不同，或之后有到期点）。每一组往后找到的第一个这样的组就是最远能到的地方：
        # 那一组的条件点若仍与上一组相同就跳到它，否则跳到它的前一组。
        stops = np.flatnonzero(~(same & ~expiring))
        nearest = stops[np.searchsorted(stops, np.arange(total), side='left')]
        return np.where(same[nearest], nearest, nearest - 1).tolist()

    @staticmethod
    def _truth_codes(triple):
        """把BOOL表达式若干行的取值编成整数：-1为真，-2为假，未知为它的原因位（非负）。

        参数: triple为(有效, 无效原因, 取值)三个数组。返回: int64数组。异常: 无。
        """
        valid, quality, values = triple
        return np.where(valid, np.where(values, -1, -2), quality.astype(np.int64))

    def _replay_query(self, item, time_ns):
        """重放中对不是时间组的时刻求一次条件：用截至当前组的最近更新，规则同时间组上的求值。

        参数: item为表达式条目；time_ns为查询时刻（晚于当前组、不晚于下一组）。
        返回: (点值ScalarValue, 右侧值ScalarValue, 截止int或None)。异常: 无。
        """
        row = self._replay_row
        if row >= 0 and self._replay_latest is not None:
            sliced = self._rows_of({name: self._replay_latest[name] for name in item['names']}, np.array([row]))
        else:
            sliced = item['tail'] if item['tail'] is not None else self._blank(item['names'])
        point, right, _, has, deadline = self._query(item, sliced, np.array([time_ns], dtype=np.int64),
                                                     self._replay_end)
        return (self._scalars(item, point)[0], self._scalars(item, right)[0],
                int(deadline[0]) if has[0] else None)

    def _scalars(self, item, triple):
        """把一个表达式若干行的取值做成ScalarValue list。

        参数: item为表达式条目；triple为(有效, 无效原因, 取值)三个数组。返回: list[ScalarValue]。异常: 无。
        BOOL条件只有“真、假、各种原因的未知”几种，各建一个对象反复使用；其余类型逐行建立。
        """
        valid, quality, values = triple
        if item['boxed']:
            return values.tolist()
        dtype = item['dtype']
        if dtype is D.BOOL:
            codes = self._truth_codes(triple)
            cache = self._truths
            for code in np.unique(codes).tolist():
                if code not in cache:
                    cache[code] = (_scalar_from_validated_fields(code == -1, dtype) if code < 0 else
                                   _scalar_from_validated_fields(None, dtype, False, _QUALITY_BY_MASK[code]))
            return [cache[code] for code in codes.tolist()]
        return [_scalar_from_validated_fields(number, dtype) if ok
                else _scalar_from_validated_fields(None, dtype, False, _QUALITY_BY_MASK[reason])
                for number, ok, reason in zip(values.tolist(), valid.tolist(), quality.tolist())]

    def _advance_rule(self, entry, latest, group_times, end, final, actual=None, collector=None):
        """为一条规则生成本批的全部条件点并交给它，次序和内容与逐组处理相同。

        参数: entry为规则条目；latest为本批的最近更新表（没有新组时None）；group_times为本批各组时间；
            end为来源末端（只在最后一批给出）；final表示这是最后一批；actual为各组“条件的依赖是否真实更新”；
            collector为None时事件立即交付，为list时只收集到其中、由调用方排好先后再交付。
        返回: None。异常: 规则、检测器或事件消费者的原错误。
        条件点的来源（按时间先后合并）：
        - 观测起点早于第一个时间组时，起点处一个“尚无任何观测”的点；
        - 每个时间组一个点；
        - 两组之间，上一个点的右侧截止早于下一组时，在截止时刻的点（_gaps）；
        - 持续条件规则中，候选区间达到确认时长的时刻若没有别的点，补一个点（逐组处理靠它及时确认）；
        - 最后一批：终点处的点标为会话终点，状态记为未知。
        每批最后一组之后的间隙留到下一批（那时才知道下一组的时刻），所需的最近更新存在entry['tail']。
        """
        owner = entry['owner']
        if owner._start is None or owner._finished:
            # 空来源的规则没有开始；已结束的规则不再接收。
            return
        total, pieces, tail = len(group_times), [], entry['tail']
        first = int(group_times[0]) if total else end if final else None
        if first is None:
            return
        if not entry['started'] and tail is None and owner._start < first:
            # 起点处所有信号都还没有观测。
            blank = self._blank(entry['names'])
            snapshot = self._snapshot(entry, blank, np.array([owner._start], dtype=np.int64), end,
                                      np.zeros(1, dtype=bool))
            pieces.append(snapshot)
            tail = (blank, snapshot['has'], snapshot['deadline'])
        if tail is not None:
            self._gaps(entry, tail[0], tail[1], tail[2], np.array([first], dtype=np.int64), end, pieces)
        if total:
            snapshot = self._snapshot(entry, {name: latest[name] for name in entry['names']}, group_times, end, actual)
            pieces.append(snapshot)
            if total > 1:
                inner = np.arange(total - 1)
                self._gaps(entry, self._rows_of({name: latest[name] for name in entry['names']}, inner),
                           snapshot['has'][:-1], snapshot['deadline'][:-1], group_times[1:], end, pieces)
            tail = (self._rows_of({name: latest[name] for name in entry['names']}, np.array([total - 1])),
                    snapshot['has'][-1:], snapshot['deadline'][-1:])
            if final and int(group_times[-1]) < end:
                self._gaps(entry, tail[0], tail[1], tail[2], np.array([end], dtype=np.int64), end, pieces)
        closing = None
        if final and not (total and int(group_times[-1]) == end):
            # 终点不是时间组：在终点处按最后的最近更新查询一次。
            source = tail[0] if tail is not None else self._blank(entry['names'])
            closing = self._snapshot(entry, source, np.array([end], dtype=np.int64), end, np.zeros(1, dtype=bool))
            pieces.append(closing)
        entry['tail'] = tail
        if not pieces:
            return
        fields = ('times', 'states', 'quality', 'points', 'point_quality', 'diagnostic', 'actual',
                  'observation_end', 'terminal', 'actual_unknown')
        columns = {name: np.concatenate([piece[name] for piece in pieces]) for name in fields}
        # 各来源的点时刻互不相同：间隙里的点严格落在相邻两组之间。按时间排好即是逐组处理的次序。
        order = np.argsort(columns['times'], kind='stable')
        columns = {name: column[order] for name, column in columns.items()}
        if final:
            # 会话终点：状态记为未知，原因加上缺失；点状态保留真实末点的取值。单一来源时终点处各依赖
            # 都已结束，右侧取值本来就是“未知、缺失”，这两行只是与逐组处理的写法保持一致。
            columns['terminal'][-1] = True
            columns['states'][-1] = 2
            columns['quality'][-1] |= _MISSING
        rule, carried, pending, previous = owner.column_carry()
        if rule.rule_type == 'condition_duration':
            columns = self._confirmations(columns, rule.qualifying_duration_ns, carried, pending)
            cuts = self._cuts_of(entry)
            if cuts is not None:
                # 补上的确认点同样：时间比较恰在该时刻变值时算作更新（TIME-COND-01），与逐组处理在该时刻取样相同。
                columns['actual'] = columns['actual'] | cuts.changes_at(columns['times'])
        states, points = columns['states'], columns['points']
        before = np.concatenate(([previous], states[:-1]))
        # 事件只出现在状态变化处或终点；据此给出本批事件数的上界。
        bound = int(((states != before) | (points != before) | columns['terminal']).sum()) + 2
        if final:
            owner.seal_columns(end)
        owner.push_columns(TickColumns(*(columns[name] for name in fields)), bound, collector)
        entry['started'] = True
        if final:
            owner.finish_columns()

    def _blank(self, names):
        """做一行“各信号都还没有观测”的最近更新表。

        参数: names为依赖名tuple。返回: 与_run建立的表同结构的dict，每个信号一行。异常: 无。
        """
        return {name: (self._state.definitions[name].valid_for_ns, np.zeros(1, dtype=bool), np.zeros(1, dtype=bool),
                       np.zeros(1, dtype=np.int64), np.zeros(1, dtype=bool), np.zeros(1, dtype=np.uint16),
                       np.zeros(1, dtype=self._dtypes[name])) for name in names}

    @staticmethod
    def _confirmations(columns, qualifying, carried, pending):
        """在持续条件的候选区间达到确认时长的时刻补上条件点。

        参数: columns为按时间排好的条件点各列（dict）；qualifying为确认所需的整数纳秒时长；
            carried表示上一批最后一个点之后是否仍在TRUE区间内；pending为上一批留下的未确认候选的确认截止或None。
        返回: 补点之后的各列（dict）。异常: 无。
        逐组处理中，候选未确认时检测器给出“起点加确认时长”的截止；它早于下一个条件点时，在该时刻
        重新查询一次（取值与此前的保持值相同）。这里对每个TRUE区间检查：截止之前区间未结束、该时刻没有
        别的点、其后本批还有点，就补一个“TRUE、无更新”的点。截止晚于本批最后一个点的留给下一批。
        """
        times = columns['times']
        count = len(times)
        true = (columns['states'] == 0) & ~columns['terminal']
        before = np.concatenate(([carried], true[:-1]))
        onsets = np.flatnonzero(true & ~before)
        # 各区间的结束位置：区间起点之后第一个不为TRUE的点；没有则为本批点数。
        stops = np.flatnonzero(~true)
        candidates = []
        if pending is not None:
            candidates.append((pending, -1, int(stops[0]) if len(stops) else count))
        for onset in onsets.tolist():
            moment = int(times[onset]) + qualifying
            if moment > _INT64_MAX or qualifying <= 0:
                continue
            place = int(np.searchsorted(stops, onset))
            candidates.append((moment, onset, int(stops[place]) if place < len(stops) else count))
        places, moments = [], []
        for moment, onset, stop in candidates:
            place = int(np.searchsorted(times, moment, side='left'))
            # 其后须还有点、该时刻没有点、且截止之前区间没有结束。
            if place < count and int(times[place]) != moment and onset < place <= stop:
                places.append(place)
                moments.append(moment)
        if not places:
            return columns
        result = {}
        for name, column in columns.items():
            filler = moments if name == 'times' else 0
            result[name] = np.insert(column, places, filler).astype(column.dtype)
        return result

    @staticmethod
    def _same_time(definition, groups, sequences, valid, quality, values, group_times):
        """处理同一信号在同一时刻出现多次的情况，规则与LatestSignalState.apply相同。

        参数: definition为信号声明；groups为每次更新所属的时间组（非降序）；sequences、valid、quality、
            values为对应的序号与归一化结果；group_times为各时间组的时间。
        返回: (每组一项的组号数组, 每组选中的更新下标数组, 冲突)。冲突为None，或政策为error时
            最早一处事实不同的(时间, 信号名)。
        异常: 无；冲突由调用方汇总后报错，保证多个信号同时冲突时报的是原循环先遇到的那一条。
        """
        first = np.flatnonzero(np.concatenate(([True], groups[1:] != groups[:-1])))
        last = np.concatenate((first[1:], [len(groups)])) - 1
        pick = last.copy()
        conflict = None
        for index in np.flatnonzero(last > first).tolist():
            low, high = int(first[index]), int(last[index]) + 1
            # 事实相同：有效性、原因都相同；有效时数值相等（无效样本不带原值）。
            same = all(valid[item] == valid[low] and quality[item] == quality[low]
                       and (not valid[low] or values[item] == values[low]) for item in range(low + 1, high))
            if not same and definition.same_time_policy == 'error' and conflict is None:
                conflict = (int(group_times[groups[low]]), definition.name)
            # 取序号最大的一条；序号相同时取先出现的，与max的取法相同。
            pick[index] = low + int(np.argmax(sequences[low:high]))
        return groups[first], pick, conflict

    @staticmethod
    def _expiry(sample_times, valid_for):
        """求每个样本的到期时刻“样本时间加有效期”，并标出它是否仍在int64内。

        参数: sample_times为int64数组；valid_for为正整数纳秒（Python int，可以很大）。
        返回: (reach, expires)。reach为True表示到期时刻小于2的63次方；expires在reach处为到期时刻，
            其余位置为int64最大值，不使用。
        异常: 无。到期时刻超出int64的样本永不过期，也不提供截止候选，与逐点判断的结果相同。
        """
        expires = np.full(len(sample_times), _INT64_MAX, dtype=np.int64)
        bound = (1 << 63) - valid_for
        if bound < -(1 << 63):
            return np.zeros(len(sample_times), dtype=bool), expires
        reach = sample_times < bound
        if valid_for <= _INT64_MAX:
            np.add(sample_times, valid_for, out=expires, where=reach)
        elif reach.any():
            # 有效期本身超出int64、但与很早的样本时间相加后仍在范围内：极少见，逐个用Python整数计算。
            expires[reach] = [moment + valid_for for moment in sample_times[reach].tolist()]
        return reach, expires

    def _context(self, names, latest, moments, end, right, cuts: 'RuleTimeCuts | None' = None):
        """求各依赖在给定时刻的取值上下文，规则与DriverExpression._context_at相同。

        参数: names为依赖名；latest为_run建立的最近更新表；moments为各行的查询时刻（int64数组）；
            end为来源末端或None；right为bool数组，True处按“右侧保持”判断来源末端（时刻等于末端即失效），
            False处按“当前点”判断（晚于末端才失效）。
            cuts (RuleTimeCuts | None): 条件里时间比较的切点（TIME-COND-01）；给出时，上下文另含每个比较在各行时刻的真假
                （键是比较本身，始终已知），与逐组路径相同；省略为None。
        返回: (上下文dict, 截止候选list)。候选每项为(有到期候选的bool数组, 到期时刻数组, 当前可用的bool数组)；
            到期时刻在没有候选处为int64最大值。
        异常: 无。
        """
        context, candidates = {}, []
        for name in names:
            valid_for, _, seen, sample_times, sample_valid, sample_quality, sample_values = latest[name]
            # 判定顺序与逐点相同：从未观测；来源已结束；超过有效期；否则沿用样本本身的有效性。
            ended = (seen & np.where(right, moments >= end, moments > end) if end is not None
                     else np.zeros(len(moments), dtype=bool))
            reach, expires = self._expiry(sample_times, valid_for)
            stale = seen & ~ended & reach & (moments >= expires)
            quality = sample_quality.copy()
            quality[~seen] = _MISSING
            quality[ended] |= _MISSING
            quality[stale] |= _STALE
            valid = seen & ~ended & ~stale & sample_valid
            context[name] = (valid, np.where(valid, 0, quality).astype(np.uint16), sample_values)
            # 截止候选只来自当前可用的依赖。
            fits = valid & reach
            candidates.append((fits, np.where(fits, expires, _INT64_MAX), valid))
        if cuts is not None:
            count = len(moments)
            times = moments.astype(np.int64)
            for comparison in cuts.by_comparison:
                context[comparison] = (np.ones(count, dtype=bool), np.zeros(count, dtype=np.uint16),
                                       cuts.values_at(comparison, times))
        return context, candidates

    def _evaluate(self, program, latest, group_times, previous_times, has_previous, end):
        """对一个表达式求出本批的驱动点和各组的失效时刻，规则与DriverExpression._evaluate_group相同。

        参数: program为构造时登记的表达式条目；latest为最近更新表；group_times为各组时间；
            previous_times、has_previous为各组的上一组时间及其是否存在；end为来源末端或None。
        返回: dict，含rows（驱动点所在的组下标数组）、moments（各驱动点的时间数组）、valid、quality、values
            （各驱动点的有效性、原因位和取值数组）、has_deadline、deadline（各驱动点是否有截止及其时刻）、
            expired、expired_at（各组是否有失效通知及其时刻）；times、scalars、deadlines由_objects按需填入。
        异常: 无。
        """
        total = len(group_times)
        names = program['names']
        driver = program['driver']
        is_driver = np.ones(total, dtype=bool) if driver is None else latest[driver][1]
        # 失效时刻：来源在上一组之后、本组之前（含本组）结束，取末端；依赖在本组更新成无效值，取本组时间。
        expired = np.zeros(total, dtype=bool)
        expired_at = group_times.copy()
        for name in names:
            _, updated, _, _, sample_valid, _, _ = latest[name]
            expired |= updated & ~sample_valid
        if end is not None and names:
            closing = (end <= group_times) & (~has_previous | (end > previous_times))
            expired_at = np.where(closing, end, expired_at)
            expired |= closing
        context, candidates = self._context(names, latest, group_times, end, ~is_driver)
        valid, quality, values = program['run'](context, total)
        boolean = program['dtype'] is D.BOOL
        rows = np.flatnonzero(is_driver)
        row_valid, row_values = valid[rows], values[rows]
        if boolean:
            # 上一个驱动点的输出：本批内向前取，批首取上一批留下的。
            carried = program['last']
            before_valid = np.concatenate(([False if carried is None else carried[0]], row_valid))
            before_values = np.concatenate(([False if carried is None else carried[1]], row_values))
            order = np.cumsum(is_driver)
            if program['logical']:
                # 非驱动组上，输出已知且与上一个驱动点相同，说明失效的分支不影响结果，撤销失效通知。
                keep = ~is_driver & expired & valid & before_valid[order] & (values == before_values[order])
                expired &= ~keep
            # 驱动组上，输出已知且与上一个驱动点相同时同样撤销。
            same = np.zeros(total, dtype=bool)
            same[rows] = row_valid & before_valid[:-1] & (row_values == before_values[:-1])
            expired &= ~same
            if len(rows):
                program['last'] = (bool(row_valid[-1]), bool(row_values[-1]))
        if boolean and program['logical']:
            has_deadline, deadline = self._logical_deadline(program, names, latest, candidates, group_times, end,
                                                            valid, values, rows)
        else:
            # 截止取各可用依赖的最早到期；来源末端已知时也是候选。
            has_deadline = np.zeros(total, dtype=bool)
            deadline = np.full(total, _INT64_MAX, dtype=np.int64)
            for fits, expires, usable in candidates:
                has_deadline |= fits
                np.minimum(deadline, expires, out=deadline)
                if end is not None:
                    has_deadline |= usable
                    deadline = np.where(usable, np.minimum(deadline, end), deadline)
            has_deadline, deadline = has_deadline[rows], deadline[rows]
        return dict(rows=rows, moments=group_times[rows], dtype=program['dtype'], valid=row_valid,
                    quality=quality[rows], values=row_values, has_deadline=has_deadline, deadline=deadline,
                    expired=expired, expired_at=expired_at, times=None, scalars=None, deadlines=None,
                    boxed=program['boxed'])

    @staticmethod
    def _objects(result):
        """把一个表达式本批的驱动点做成逐点入口需要的对象，只在第一次需要时生成。

        参数: result为_evaluate的结果。返回: (时间list, ScalarValue list, 截止list)；截止没有时为None。
        异常: 无。只走按列入口的表达式不会调用本函数，也就不为每个点建对象。
        """
        if result['scalars'] is None:
            dtype = result['dtype']
            result['times'] = result['moments'].tolist()
            # 装箱结果各行已经是求值核给出的ScalarValue，直接使用。
            result['scalars'] = result['values'].tolist() if result['boxed'] else [
                _scalar_from_validated_fields(number, dtype) if ok
                else _scalar_from_validated_fields(None, dtype, False, _QUALITY_BY_MASK[reason])
                for number, ok, reason in zip(result['values'].tolist(), result['valid'].tolist(),
                                              result['quality'].tolist())]
            result['deadlines'] = [value if ok else None for value, ok in
                                   zip(result['deadline'].tolist(), result['has_deadline'].tolist())]
        return result['times'], result['scalars'], result['deadlines']

    @staticmethod
    def _row(result, index):
        """取一个表达式本批第index个驱动点的ScalarValue和截止。

        参数: result为_evaluate的结果，取值须是数值列（FLOAT64或BOOL；按列入口只接这两种）；
            index为驱动点下标（可为负）。
        返回: (ScalarValue, 截止或None)。异常: 无。
        """
        dtype = result['dtype']
        if result['valid'][index]:
            scalar = _scalar_from_validated_fields(result['values'][index].item(), dtype)
        else:
            scalar = _scalar_from_validated_fields(None, dtype, False, _QUALITY_BY_MASK[int(result['quality'][index])])
        return scalar, int(result['deadline'][index]) if result['has_deadline'][index] else None

    def _logical_deadline(self, program, names, latest, candidates, group_times, end, valid, values, rows):
        """含与或的BOOL表达式的截止：依次看各候选时刻，输出第一次变成未知或变值的时刻就是截止。

        参数: program、names、latest同_evaluate；candidates为各依赖的截止候选；group_times为各组时间；
            end为来源末端或None；valid、values为各组当前输出；rows为驱动点所在的组下标。
        返回: (是否有截止的bool数组, 截止数组)，与rows等长。
        异常: 无。
        做法与DriverExpression._output_deadline相同：某个依赖到期不一定改变整体结果
        （例如已知为假的一侧足以决定“与”），所以要逐个候选重新求值。
        """
        moments = group_times[rows]
        count = len(rows)
        columns = [expires[rows] for _, expires, _ in candidates]
        present = [fits[rows] for fits, _, _ in candidates]
        if end is not None:
            for _, _, usable in candidates:
                columns.append(np.full(count, end, dtype=np.int64))
                # 只考虑不早于当前时刻的候选。
                present.append(usable[rows] & (end >= moments))
        has_deadline = np.zeros(count, dtype=bool)
        deadline = np.full(count, _INT64_MAX, dtype=np.int64)
        if not columns or not count:
            return has_deadline, deadline
        stacked = np.where(np.vstack(present), np.vstack(columns), _INT64_MAX)
        marks = np.vstack(present)
        order = np.argsort(stacked, axis=0, kind='stable')
        stacked = np.take_along_axis(stacked, order, axis=0)
        marks = np.take_along_axis(marks, order, axis=0)
        open_rows = valid[rows].copy()
        current = values[rows]
        sliced = {name: tuple(item[rows] if hasattr(item, 'dtype') else item for item in latest[name])
                  for name in names}
        for level in range(len(stacked)):
            active = open_rows & marks[level]
            if not active.any():
                continue
            context, _ = self._context(names, sliced, stacked[level], end, np.ones(count, dtype=bool))
            future_valid, _, future_values = program['run'](context, count)
            changed = active & (~future_valid | (future_values != current))
            has_deadline |= changed
            deadline = np.where(changed, stacked[level], deadline)
            open_rows &= ~changed
        return has_deadline, deadline

    def _time_deadline(self, item: dict, names: tuple, sliced: dict, candidates: list, moments: 'np.ndarray',
                       end: 'int | None', valid: 'np.ndarray', values: 'np.ndarray', cuts: 'RuleTimeCuts') -> tuple:
        """含时间比较的条件的右侧截止（TIME-COND-01），逐行等于DriverExpression._time_deadline。

        参数: item (dict): 规则条件条目（run）；names (tuple): 依赖名；sliced (dict): 各行对应的最近更新；
            candidates (list): _context给出的各依赖截止候选；moments (np.ndarray): 各行的查询时刻；
            end (int | None): 来源末端或None；valid (np.ndarray): 各行当前输出是否已知；values (np.ndarray): 各行当前输出；
            cuts (RuleTimeCuts): 条件里时间比较的切点。
        返回: (是否有截止的bool数组, 截止数组)，与moments等长。异常: 无。
        做法: 每行的候选是晚于该时刻的各依赖到期、来源末端（依赖可用时），以及之后的前_CUT_SCAN个切点；按时间排好后
            一级一级整列重算（每级只算尚未找到截止的行），有效性或取值改变的第一个候选就是截止。与逐组路径相同：
            当前值未知时也看候选（未知且假 = 假）；连看_CUT_SCAN个切点仍没变化时，第_CUT_SCAN个切点就是截止。
            切点只取这一批涉及的几天（RuleTimeCuts.cut_times），不展开整个会话。
        """
        from .driver_expression import _CUT_SCAN
        count = len(moments)
        has = np.zeros(count, dtype=bool)
        deadline = np.full(count, _INT64_MAX, dtype=np.int64)
        if not count:
            return has, deadline
        times = moments.astype(np.int64)
        columns, present, final = [], [], []
        for fits, expires, usable in candidates:
            columns.append(expires)
            present.append(fits & (expires > times))
            final.append(np.zeros(count, dtype=bool))
            if end is not None:
                columns.append(np.full(count, end, dtype=np.int64))
                present.append(usable & (end > times))
                final.append(np.zeros(count, dtype=bool))
        grid = cuts.cut_times(int(times.min()), int(times.max()), _CUT_SCAN)
        start = np.searchsorted(grid, times, side='right')
        # 切点不足_CUT_SCAN个时只建实际有的几级：逐组路径这时看完全部切点就停，没有“第_CUT_SCAN个”。
        for rank in range(min(_CUT_SCAN, len(grid))):
            index = start + rank
            inside = index < len(grid)
            columns.append(np.where(inside, grid[np.minimum(index, len(grid) - 1)], _INT64_MAX))
            present.append(inside)
            # 第_CUT_SCAN个切点：看到它仍没变化也就此作为截止，到时再重查。
            final.append(inside if rank == _CUT_SCAN - 1 else np.zeros(count, dtype=bool))
        if not columns:
            return has, deadline
        marks = np.vstack(present)
        stacked = np.where(marks, np.vstack(columns), _INT64_MAX)
        order = np.argsort(stacked, axis=0, kind='stable')
        stacked = np.take_along_axis(stacked, order, axis=0)
        marks = np.take_along_axis(marks, order, axis=0)
        last = np.take_along_axis(np.vstack(final), order, axis=0)
        open_rows = np.ones(count, dtype=bool)
        for level in range(len(stacked)):
            rows = np.flatnonzero(open_rows & marks[level])
            if not len(rows):
                if not open_rows.any():
                    break
                continue
            moment = stacked[level][rows]
            context, _ = self._context(names, self._rows_of(sliced, rows), moment, end, np.ones(len(rows), dtype=bool), cuts)
            future_valid, _, future_values = item['run'](context, len(rows))
            changed = (future_valid != valid[rows]) | (future_valid & (future_values != values[rows]))
            hit = changed | last[level][rows]
            chosen = rows[hit]
            has[chosen] = True
            deadline[chosen] = moment[hit]
            open_rows[chosen] = False
        return has, deadline

    def _deliver(self, calculation, value, condition, flags):
        """把一个计算项本批的驱动点按原顺序交给累计器。

        参数: calculation为累计器；value、condition为_evaluate的结果（condition可为None）；
            flags为None，或各组“是否有依赖真实更新”的bool数组（样本类统计用）。
        返回: None。异常: 值和条件的驱动点不一致时AnalysisError；累计器的原错误。
        做法：原循环在每个组先发失效通知（作用于上一个驱动点），再交本组的驱动点。这里把两个驱动点
        之间的失效通知并入前一个点的截止；每一小批的最后一个点仍用显式通知，且小批按累计器的结算
        节拍切分，所以每次结算时缓冲区内容与逐组处理时相同。
        """
        rows = value['rows']
        if condition is not None and not np.array_equal(rows, condition['rows']):
            raise AnalysisError('The value and condition were not evaluated in the same driver groups')
        total = len(value['expired'])
        # 每个驱动点之后、下一个驱动点（含）之前的失效时刻取最小；第0段是首个驱动点（含）之前的通知。
        bounds = np.concatenate(([0], rows + 1))
        value_found, value_low = self._segment_minimum(value, bounds, total)
        value_cut = self._cuts(value_found, value_low)
        condition_cut = None
        if condition is not None:
            condition_found, condition_low = self._segment_minimum(condition, bounds, total)
            condition_cut = self._cuts(condition_found, condition_low)
        self._expire(calculation, value_cut[0], False)
        if condition is not None:
            self._expire(calculation, condition_cut[0], True)
        count = len(rows)
        if not count:
            return
        if (getattr(calculation, 'accepts_columns', False) and not value['boxed']
                and self._span_fits(calculation, value['moments'])):
            # 积分器的按列入口：不为每个点建对象，区间面积整列算出。两个驱动点之间的失效通知并入前一个点的
            # 截止；本批最后一个点留在积分器里，它之后的失效通知仍用显式通知。
            scalar, deadline = self._row(value, -1)
            selected, selected_deadline = (None, None) if condition is None else self._row(condition, -1)
            last = (int(value['moments'][-1]), scalar, deadline, selected, selected_deadline)
            extra = {}
            if flags is not None:
                # 样本类统计：各驱动点是否有依赖的真实更新，最后一个点的标志随它留在累计器里。
                picked = flags[rows]
                last += (bool(picked[-1]),)
                extra['updates'] = picked
            calculation.consume_columns(
                value['moments'], self._merged_columns(value, value_found, value_low), last,
                condition=None if condition is None else self._merged_columns(condition, condition_found, condition_low), **extra)
            self._expire(calculation, value_cut[count], False)
            if condition is not None:
                self._expire(calculation, condition_cut[count], True)
            return
        moments, scalars, deadlines = self._objects(value)
        selected, selected_deadlines = (None, None) if condition is None else self._objects(condition)[1:]
        updates = None if flags is None else flags[rows].tolist()
        start = 0
        while start < count:
            # 累计器在缓冲区达到“批上限加一”时结算；每一小批正好填到下一次结算，或到本批结束。
            stop = min(count, start + max(1, calculation._limit + 1 - len(calculation._rows)))
            last = stop - 1
            batch = [(moments[index], scalars[index], self._merged(deadlines[index], value_cut[index + 1]))
                     for index in range(start, last)]
            batch.append((moments[last], scalars[last], deadlines[last]))
            options = {}
            if condition is not None:
                options['conditions'] = tuple(selected[start:stop])
                options['condition_valid_until_ns'] = tuple(
                    [self._merged(selected_deadlines[index], condition_cut[index + 1])
                     for index in range(start, last)] + [selected_deadlines[last]])
            if updates is not None:
                options['actual_value_updates'] = tuple(updates[start:stop])
            calculation.consume(tuple(batch), **options)
            self._expire(calculation, value_cut[last + 1], False)
            if condition is not None:
                self._expire(calculation, condition_cut[last + 1], True)
            start = stop

    @staticmethod
    def _span_fits(calculation, moments):
        """判断累计器留下的左端点到本批末点的时间跨度能否用按列入口。

        参数: calculation为累计器；moments为本批驱动点时间数组（非空）。
        返回: bool；跨度小于2的53次方纳秒（约104天）时，整数时长转成float64无损。异常: 无。
        左端点取缓冲区里最后一个点：按列入口会先把它之前的点按原方式结算掉。
        """
        first = calculation._rows[-1][0] if calculation._rows else int(moments[0])
        return int(moments[-1]) - first < 1 << 53

    @staticmethod
    def _merged_columns(result, found, low):
        """取一个表达式本批驱动点的五个数组，并把每个点之后的失效通知并入它的截止。

        参数: result为_evaluate的结果；found、low为_segment_minimum的结果（第0段属于本批之前的点）。
        返回: (valid, quality, values, has_deadline, deadlines)。异常: 无。
        """
        cut_found, cut_low = found[1:], low[1:]
        deadline = np.where(result['has_deadline'], result['deadline'], _INT64_MAX)
        return (result['valid'], result['quality'], result['values'], result['has_deadline'] | cut_found,
                np.where(cut_found, np.minimum(deadline, cut_low), deadline))

    @staticmethod
    def _cuts(found, low):
        """把分段最小值做成逐点入口用的list。参数: found、low为_segment_minimum的结果。

        返回: list，每段一项，None表示该段没有失效通知。异常: 无。
        """
        return [value if ok else None for value, ok in zip(low.tolist(), found.tolist())]

    @staticmethod
    def _segment_minimum(result, bounds, total):
        """求每段组范围内失效时刻的最小值。

        参数: result为_evaluate的结果；bounds为各段起点（末段到total为止）；total为组数。
        返回: (found, low)，每段一项：found为该段是否有失效通知，low为其中最早的时刻（没有时不使用）。
        异常: 无。
        """
        # reduceat在起点等于数组长度时会越界；末尾补一格“无通知”即可统一处理空段。
        masked = np.concatenate((np.where(result['expired'], result['expired_at'], _INT64_MAX), [_INT64_MAX]))
        flags = np.concatenate((result['expired'], [False]))
        low = np.minimum.reduceat(masked, bounds)
        found = np.logical_or.reduceat(flags, bounds)
        # 相邻起点相同时reduceat返回该位置的单个元素而不是空段，须按段长改回“无通知”。
        lengths = np.diff(np.concatenate((bounds, [total])))
        return found & (lengths > 0), low

    @staticmethod
    def _merged(deadline, cut):
        """把失效通知并入截止。参数: deadline、cut为int或None。返回: 两者中较早的一个；都没有时None。异常: 无。"""
        if cut is None:
            return deadline
        return cut if deadline is None else min(cut, deadline)

    @staticmethod
    def _expire(calculation, cut, condition):
        """向累计器发一次失效通知。参数: calculation为累计器；cut为时刻或None；condition指明截断条件还是数值。

        返回: None。异常: 累计器的原错误。
        """
        if cut is not None:
            if condition:
                calculation.expire_at(cut, condition=True)
            else:
                calculation.expire_at(cut)

    def _install(self):
        """读取结束后把各信号的最后一次更新装回最新值状态，供原有的结束处理查询。

        参数: 无。返回: None。异常: 状态的预算错误。从未有过更新时不改状态。
        """
        if self._previous_time is None or self._installed:
            return
        self._installed = True
        samples = {}
        for name, (time_ns, sequence, valid, quality, number, definition, ref, mode) in self._latest.items():
            labels, enum = self._labels[name], definition.dtype is D.ENUM
            if mode == 'clock':
                scalar = self._groups._clock_values[name]
            elif valid:
                # 枚举的取值列存的是标签位置，还原成标签文本。
                scalar = _scalar_from_validated_fields(labels[number] if enum else number, definition.dtype,
                                                       True, Q.NONE, labels)
            else:
                scalar = _scalar_from_validated_fields(None, definition.dtype, False, _QUALITY_BY_MASK[quality], labels)
            # 枚举样本另带打包后的取值（标签位置；纯时钟为占位码0），与逐条归组生成的样本相同。
            samples[name] = _record_from_validated_fields(name, time_ns, sequence, scalar, definition.unit, ref,
                (0 if mode == 'clock' else number) if enum else None)
        self._state.install_latest(self._previous_time, samples, self._group_count)

    @property
    def closed(self):
        """是否已关闭。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """退还自己的预算；借用的状态、归组和累计器由会话关闭。参数: 无。返回: None。异常: 预算释放错误，可重试。"""
        if self._closed:
            return
        self._pending, self._held, self._latest = [], None, {}
        self._programs, self._targets = {}, []
        self._series_wait = {}
        _release_owned_ram(self, self._series_cost, '_series_cost')
        _release_owned_ram(self, self._work_cost, '_work_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
