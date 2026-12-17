"""在有限内存内累计已求值的驱动记录对，保留实际端点直到比例裁剪完成。

输入为已归一化并按驱动同刻政策归组的(time_ns, ScalarValue[, valid_until_ns])有限批；输出仅含
积分值、单位、完成状态和质量的内部结果。复用原两后端面积及原序误差求和，
一次只持当前批和一条跨批前值，不创建历史文件、原帧副本、贡献或未知范围列表。
调用方负责绑定/表达式/有效期判定，并在输入确实结束后调用finish；本组件不
读取文件或证明来源EOF。实际间隔使用必要更新间的真实差，固定/DBC使用
所选驱动记录对；有效期都按实际截止裁剪，没有完整记录对时不虚构尾段。
实际间隔、FLOAT64输入、参考求和时另有按列入口（基类consume_columns，PERF-COL-01阶段B）：
一批驱动点以数组交来，各区间的面积整列算出后按原顺序进入同一个求和，结果与逐点入口相同。
"""

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from ..core.integral_sum import require_partial_limit
from ..core.integral_sum_reference import ReferenceIntegralSum
from ..core.integral_sum_numpy import NumpyIntegralSum
from ..core.integral_terms_reference import compute_integral_terms_reference
from ..core.integral_terms_numpy import compute_integral_terms_numpy
from ..core.conditional_integral_terms_reference import compute_conditional_integral_terms_reference
from ..core.conditional_integral_terms_numpy import compute_conditional_integral_terms_numpy
from ..core.calculations import CalculationDefinition, CalculationSeries, calculation_unit, classify_calculation_value
from ..core.calculations import classify_coverage, coverage_ratio
from ..core.models import Interval
from ..core.numeric import ScalarValue
from ..core.record_intervals import require_record_step
from ..core.types import SignalDType as D, QualityFlag as Q, _QUALITY_BY_MASK
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from .record_point_buffer import RecordPointBuffer
from .history import _metadata_bytes


@dataclass(frozen=True)
class RecordIntegralResult:
    """内部积分结果，不附逐条输入、时间对照或默认贡献记录；不充当公开发布清单。"""

    value: float | None  # 已换到请求单位；未知与有效零分开。
    unit: str  # 输出单位，仅最终转换一次。
    status: str  # 沿既有complete/partial/indeterminate政策。
    reason: str  # 正常、观测不足或数值失败等必要原因。
    quality: Q  # 输入和数值计算质量，不包含逐条副本。
    coverage_status: str | None = None
    coverage: float | None = None  # 部分有效时的有效覆盖率0—1（FIX-RIGID-02/A1），其余为None。


def record_integral_cost(spec, input_unit, *, batch_intervals=64, partial_limit=4096):
    """计算现役积分器实际固定预约费用，供首帧前选择与构造共用。

    参数: spec为CalculationDefinition；input_unit为单位文本；batch_intervals为1至4096的
        区间数上限，默认64；partial_limit为误差项容量，默认4096，按现役容量规则校验。
    返回: int，保守预约的字节数；不创建累计器、不读取输入。
    异常: 批上限或误差项容量不合法时ValueError；静态元数据原错误继续传播。
    """
    if type(batch_intervals) is not int or not 1 <= batch_intervals <= 4096:
        raise ValueError('The record stream interval batch limit must be from 1 to 4096')
    limit = require_partial_limit(partial_limit)
    return 65536 + limit * 256 + (batch_intervals + 1) * 1024 + 16 * _metadata_bytes((spec, input_unit))


class RecordIntegral(RecordPointBuffer):
    """拥有有限驱动点缓冲和累计状态；失败后只能关闭，完成后只读结果。

    consume借用外部有限批；留下的点只含整数时间和冻结数值，费用归本实例。
    同刻冲突须由上游既有同刻政策解决，不能在此任意覆盖或累计零跨度记录。
    """

    def __init__(self, budget, spec, input_unit, dtype, step_ns, *, backend='numpy',
                 batch_intervals=64, partial_limit=4096, conditioned=False):
        """预付有界状态及点缓冲，数值临时数组在每次归约前另预约。

        参数: budget共享账本，spec为integral请求；input_unit/dtype为已
            求值列单位/类型；step_ns为None（实际差）或固定/已核实DBC正周期；后端独立选择；
            batch_intervals为1—4096区间数，partial_limit为误差项容量；conditioned指定显式BOOL条件。
        返回: 新owner。异常: 配置/预算/取消错误；构造清理失败通过异常的
            record_integral_cleanup_owner提供重试入口。
        """
        if not isinstance(budget, ResourceBudget) or not isinstance(spec, CalculationDefinition):
            raise TypeError('Record stream integration needs a shared budget and a CalculationDefinition')
        if spec.operation != 'integral':
            raise ValueError('Record stream integration needs integral')
        if backend not in ('reference', 'numpy') or dtype not in (D.INT64, D.UINT64, D.FLOAT64):
            raise ValueError('Record stream integration needs an explicit backend and a numeric dtype')
        if type(batch_intervals) is not int or not 1 <= batch_intervals <= 4096:
            raise ValueError('The record stream interval batch limit must be from 1 to 4096')
        if type(conditioned) is not bool:
            raise TypeError('The condition switch must be bool')
        require_record_step(step_ns, ())
        limit = require_partial_limit(partial_limit)
        self._unit, self._factor = calculation_unit(spec, input_unit)
        self._budget, self._spec, self._input_unit, self._dtype = budget, spec, input_unit, dtype
        self._step_ns, self._limit = step_ns, batch_intervals
        self._conditioned = conditioned
        self._held_cost = self._fixed_cost = self._workspace_cost = 0
        self._closed = self._closing = self._failed = self._finished = False
        self._rows = self._sum = self._result = None
        self._last_time = None
        self._covered_ns = 0
        self._known_ns = self._selected_ns = self._selected_unknown_ns = self._false_ns = 0
        self._quality = Q.NONE
        self._transform_partial = False
        self._coverage_value_ns=0 if spec.minimum_coverage>0 else None
        try:
            # 固定费覆盖误差求和的有限候选及点缓冲，不按总记录数扩大。
            _reserve_owned_ram(self, record_integral_cost(spec, input_unit,
                               batch_intervals=batch_intervals, partial_limit=limit), '_fixed_cost')
            self._rows = []
            self._sum = (ReferenceIntegralSum if backend == 'reference' else NumpyIntegralSum)(limit)
            self._compute = compute_integral_terms_reference if backend == 'reference' else compute_integral_terms_numpy
            if conditioned:
                self._compute = (compute_conditional_integral_terms_reference if backend == 'reference'
                                 else compute_conditional_integral_terms_numpy)
        except BaseException as exc:
            _cleanup_owner(self, exc, 'record_integral_cleanup_owner', 'record stream integration')
            raise

    def _flush(self):
        """消费当前完整记录对并留下一个共享端点，首条/末条不凭空增加周期。

        参数: 无，使用当前自有缓冲。返回: None。异常: 数值结构/预算/取消；
            清理异常不覆盖原错误，临时申请保留在owner供close重试。
        """
        if len(self._rows) < 2:
            return
        series = terms = None
        primary = None
        try:
            _reserve_owned_ram(self, 65536 + len(self._rows) * 8192, '_workspace_cost')
            times = tuple(item[0] for item in self._rows)
            values = tuple(item[1] for item in self._rows)
            # 截止仅为本批计算所需；不保存来源副本或另一列累计时钟。
            deadlines = (tuple(item[2] for item in self._rows)
                         if any(item[2] is not None for item in self._rows) else None)
            conditions = tuple(item[3] for item in self._rows) if self._conditioned else None
            condition_deadlines = (tuple(item[4] for item in self._rows)
                if self._conditioned and any(item[4] is not None for item in self._rows) else None)
            series = CalculationSeries(Interval(times[0], times[-1]), times, values,
                                  (True,) * len(times), self._input_unit, conditions=conditions)
            # 窗口仍由原spec裁剪，分母保留完整记录对。按请求省去未知范围对象。
            options = {'condition_valid_until_ns': condition_deadlines} if self._conditioned else {}
            terms = self._compute(series, self._spec, step_ns=self._step_ns,
                                  retain_unknown_ranges=False, valid_until_ns=deadlines, **options)
            facts = terms.facts
            from .transform_partial import partial_in_block
            if partial_in_block(self._rows,self._spec.window,samples=False):
                self._transform_partial=True
            span = (0 if facts.actual_window is None else
                    facts.actual_window.end_ns - facts.actual_window.start_ns)
            self._accept_terms(terms.areas, terms.valid, span, facts.value_valid_duration_ns,
                               facts.quality, facts if self._conditioned else None)
            self._rows[:] = self._rows[-1:]
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            # 断开有限临时列后再退款；释放失败不允许调用方取得成功结果。
            series = terms = times = values = facts = deadlines = conditions = condition_deadlines = options = None
            try:
                _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Cleaning up record stream integration memory failed: ' + type(cleanup).__name__)

    def _accept_terms(self, areas, valid, covered_ns, valid_ns, quality, conditional=None):
        """按原序消费面积及覆盖事实，行缓冲与并行块共用同一累计逻辑。

        参数: 面积和有效掩码、裁剪后覆盖/有效纳秒、质量及可选条件事实。
        返回: None。异常: 原误差求和的TypeError、ValueError及IntegralStateLimitError继续传播；
            数值前缀溢出保存在累计失败状态中，由finish返回失败结果。
        """
        self._sum.push_values(areas, valid)
        if self._coverage_value_ns is not None:
            self._coverage_value_ns += valid_ns
        self._covered_ns += covered_ns
        self._known_ns += covered_ns if conditional is None else conditional.condition_known_duration_ns
        self._selected_ns += valid_ns if conditional is None else conditional.selected_duration_ns
        self._selected_unknown_ns += (covered_ns - valid_ns if conditional is None else
                                      conditional.selected_value_unknown_duration_ns)
        if conditional is not None:
            self._false_ns += conditional.false_duration_ns
        self._quality |= quality

    def consume_terms(self, areas, valid, covered_ns, valid_ns, quality, *, step_ns=None):
        """消费已校验、有界的面积块；此入口不接收文件部分和。

        参数: 对应的面积/掩码tuple、非负覆盖/有效纳秒及QualityFlag；step_ns为
            调用方计算这些面积时使用的间隔，None为实际间隔，正整数为固定间隔纳秒。
        返回: None。异常: 关闭或完成时ResultClosedError，结构、间隔不符或混用入口时ValueError；
            原误差求和的类型、数值及IntegralStateLimitError继续传播；
            数值前缀溢出保存在累计失败状态中，由finish返回失败结果。
        调用方负责跨块时间连续性；禁止与点输入或条件路径混用。step_ns必须与本积分器
        构造时的间隔相同，避免面积按一种间隔计算、却按另一种间隔解释。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('Record stream integration has finished')
        try:
            if (self._rows or self._last_time is not None or self._conditioned
                    or not isinstance(self._sum, ReferenceIntegralSum)):
                raise ValueError('Area blocks are only for reference integration without a condition and cannot mix with point input')
            # 面积块已含间隔折算；只在调用方与本积分器的间隔一致时接受。
            if step_ns != self._step_ns:
                raise ValueError('The area block interval does not match the integrator')
            if (type(areas) is not tuple or type(valid) is not tuple or len(areas) != len(valid)
                    or len(areas) > self._limit or any(type(v) is not bool for v in valid)
                    or type(covered_ns) is not int or type(valid_ns) is not int
                    or not 0 <= valid_ns <= covered_ns or not isinstance(quality, Q)):
                raise ValueError('Invalid integral area block length, coverage or quality')
            self._accept_terms(areas, valid, covered_ns, valid_ns, quality)
        except BaseException:
            self._failed = True
            raise

    @property
    def accepts_columns(self):
        """本积分器能否使用按列入口consume_columns。

        参数: 无。返回: bool。只有实际间隔、FLOAT64输入两者同时满足时为True：
            实际间隔下每个区间的秒数是“整数纳秒除以十的九次方”，整列计算与逐点计算逐位相同；
            固定间隔的秒数换算涉及大整数乘除，整列计算不保证逐位相同，仍走逐点入口。
            参考求和与NumPy求和都按原顺序逐项推进同一种误差状态，面积怎样分批交入不影响结果。
        异常: 无。
        """
        return self._step_ns is None and self._dtype is D.FLOAT64

    def _accept_columns(self, moments, value, condition):
        """计算一批相邻点之间各区间的面积与覆盖事实并累计，规则与两个参考面积核相同。

        参数: moments为int64时间数组（至少两点）；value、condition为consume_columns所述的五个数组
            （已接上左端点），condition可为None。
        返回: None。异常: 求和的原错误。
        形状：输入长度N，区间N-1个；时间、时长为整数纳秒，面积为输入单位乘秒。
        做法：对相邻两点之间的每个区间，先按窗口裁剪，再按截止裁剪，有效（且条件为真）才乘以秒数；
        面积溢出或非零下溢使该区间无效。面积按原顺序进入同一个精确求和，各项时长是整数相加，
        所以与逐点分批结算的结果相同。
        """
        window = self._spec.window
        start, end = max(int(moments[0]), window.start_ns), min(int(moments[-1]), window.end_ns)
        span = end - start if start <= end else 0
        left, right = np.maximum(start, moments[:-1]), np.minimum(end, moments[1:])
        positive = left < right
        stale = int(Q.STALE)

        def prepare(columns):
            """按“到期点本身已失效”修正有效性，并把截止裁剪到各区间内。

            参数: columns为五个数组。返回: (区间左端是否有效, 左端原因位, 左端取值, 裁剪后的截止)。异常: 无。
            """
            valid, quality, values, has_deadline, deadlines = (item[:-1] for item in columns)
            # 时间已到截止的点不再有效，原因加上过期。
            dead = has_deadline & (moments[:-1] >= deadlines)
            quality = np.where(dead, quality | stale, quality)
            stop = np.where(has_deadline, np.maximum(left, np.minimum(right, deadlines)), right)
            return valid & ~dead, quality, values, stop
        value_valid, value_quality, numbers, value_end = prepare(value)
        bits = int(np.bitwise_or.reduce(value_quality[positive])) if positive.any() else 0
        shortened = value_end < right
        if condition is None:
            selected_end, chosen = value_end, positive & value_valid & (left < value_end)
        else:
            condition_valid, condition_quality, truth, condition_end = prepare(condition)
            # 接上的左端点无效时取值以0占位，这里统一成bool，后面的取反才是逻辑取反。
            truth = truth.astype(bool)
            if positive.any():
                bits |= int(np.bitwise_or.reduce(condition_quality[positive]))
            shortened = shortened | (condition_end < right)
            selected_end = np.minimum(value_end, condition_end)
            chosen = positive & value_valid & condition_valid & truth & (selected_end > left)
        if (positive & shortened).any():
            bits |= stale
        with np.errstate(all='ignore'):
            # 跨度已限定在2的53次方纳秒内，整数时长转float64无损，除法结果与Python整数相除相同。
            seconds = (selected_end - left) / 1_000_000_000
            terms = numbers * seconds
            overflow = chosen & ~np.isfinite(terms)
            vanished = chosen & ~overflow & (terms == 0) & (numbers != 0)
        if overflow.any():
            bits |= int(Q.NONFINITE)
        if vanished.any():
            bits |= int(Q.PRECISION_LOSS)
        keep = chosen & ~overflow & ~vanished
        facts = None
        if condition is None:
            # 无条件：有效时长只计成功算出面积的区间。
            valid_ns = int((value_end - left)[keep].sum())
        else:
            # 面积失败的区间，其数值按无效处理；条件覆盖照常统计。
            usable = positive & value_valid & ~overflow & ~vanished
            known = positive & condition_valid
            true = known & truth
            valid_ns = int((value_end - left)[usable].sum())
            facts = SimpleNamespace(
                condition_known_duration_ns=int((condition_end - left)[known].sum()),
                false_duration_ns=int((condition_end - left)[known & ~truth].sum()),
                selected_duration_ns=int((selected_end - left)[true & usable].sum()),
                selected_value_unknown_duration_ns=int((condition_end - selected_end)[true & usable].sum())
                + int((condition_end - left)[true & ~usable].sum()))
        # 无效区间在求和中本来就被跳过，只把有效面积按原顺序交给同一个精确求和。
        if isinstance(self._sum, ReferenceIntegralSum):
            areas = tuple(terms[keep].tolist())
            marks = (True,) * len(areas)
        else:
            # NumPy求和只接受只读的float64与bool一维数组。
            areas = terms[keep]
            marks = np.ones(len(areas), dtype=bool)
            areas.setflags(write=False)
            marks.setflags(write=False)
        self._accept_terms(areas, marks, span, valid_ns, _QUALITY_BY_MASK[bits], facts)

    def finish(self):
        """输入调用方确认结束后结算最后完整记录对，返回精简内部结果。

        参数: 无；不能代替读取器EOF/关闭成功的确认。返回: RecordIntegralResult，
            重复调用返回同一结果。异常: 预算/数值结构/取消错误，不发布前缀。
        """
        self._require_open()
        if self._finished:
            return self._result
        try:
            self._flush()
            number = self._sum.finish(self._unit, self._factor)
            value, status, reason = classify_calculation_value(self._spec, number.value, self._covered_ns,
                self._known_ns, self._selected_ns, self._selected_unknown_ns,
                calculation_failed=number.calculation_failed,
                all_false=self._conditioned and self._covered_ns > 0 and self._false_ns == self._covered_ns)
            coverage=None if self._coverage_value_ns is None else classify_coverage(
                self._spec,self._covered_ns,self._coverage_value_ns,self._known_ns)
            self._result = RecordIntegralResult(value, self._unit, status, reason, self._quality | number.quality,coverage,
                coverage_ratio(self._spec, reason, self._known_ns, self._selected_unknown_ns))
            if self._transform_partial:
                from .transform_partial import partial_result
                self._result=partial_result(self._result,self._spec.partial_policy)
            self._finished = True
            return self._result
        except BaseException:
            self._failed = True
            raise

    @property
    def closed(self):
        """读取自有费用完全释放状态。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """释放自有缓冲/数值状态及费用，不操作外部输入和目录。

        参数: 无。返回: None；重复关闭安全。异常: 预算释放失败可重试，不假报已关闭。
        """
        if self._closed:
            return
        self._closing = True
        self._rows = self._sum = self._result = None
        _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
