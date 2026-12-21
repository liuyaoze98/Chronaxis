"""用有限记录计算时间统计和真实样本统计；仅时间均值暂存必要值/权重。

输入与RecordIntegral共享点缓冲、递增时间和失效处理。复用原时间/样本数值核；
样本统计保真实更新标志，不把条件/TTL更新当新样本，样本均值使用原序求和。
均值首遍仅写值与权重，实际权重为int64纳秒，周期权重为float秒；
次遍按已知总权重规范化，避免先求面积溢出。
临时文件由本owner关闭时删除，不默认留现场；结果不附历史、贡献或时间对照。
调用者必须先确认来源EOF及关闭成功再finish，本对象不替代公共AnalysisRunner发布。
实际间隔、参考后端下的时长、时间极值与时间加权均值另有按列入口（基类consume_columns，PERF-COL-01阶段B）：
一批驱动点以数组交来，各区间的时长事实整列算出，结果与逐点入口相同。
"""

from ..core.moments import SAMPLE_MOMENTS
from ..core.quantiles import SAMPLE_QUANTILES
from dataclasses import dataclass
from pathlib import Path
from struct import Struct
from tempfile import TemporaryFile

import numpy as np

from ..core.calculations import CalculationDefinition, CalculationSeries, classify_calculation_value
from ..core.calculations import classify_coverage, coverage_ratio
from ..core.models import Interval
from ..core.types import SignalDType as D, QualityFlag as Q, _QUALITY_BY_MASK
from ..core.time_reduction import require_time_config, TimeReductionResult
from ..core.time_reduction_reference import ReferenceTimeReduction
from ..core.time_reduction_numpy import NumpyTimeReduction
from ..core.conditional_time_reduction_reference import ReferenceConditionalTimeReduction
from ..core.conditional_time_reduction_numpy import NumpyConditionalTimeReduction
from ..core.integral_sum_reference import ReferenceIntegralSum
from ..core.integral_sum_numpy import NumpyIntegralSum
from ..core.mean_weights_reference import normalized_mean_terms as reference_mean
from ..core.mean_weights_numpy import normalized_mean_terms as numpy_mean
from ..results.budget import ResourceBudget, _reserve_owned_ram, _release_owned_ram, _cleanup_owner
from ..results.errors import BudgetExceededError
from .history import _metadata_bytes
from .record_point_buffer import RecordPointBuffer
from ..core.sample_reduction import require_sample_config
from ..core.calculation_output_reference import convert_result_reference
from ..core.calculation_output_numpy import convert_result_numpy
from ..core.sample_reduction_reference import ReferenceSampleReduction
from ..core.sample_reduction_numpy import NumpySampleReduction
from .record_sample_series import sample_series


@dataclass(frozen=True)
class RecordTimeResult:
    """保存时间统计的必要输出，整数极值不转成浮点数。"""

    value: int | float | None
    unit: str
    status: str
    reason: str
    quality: Q
    coverage_status: str | None = None
    coverage: float | None = None  # 部分有效时的有效覆盖率0—1（FIX-RIGID-02/A1），其余为None。


class RecordTimeCalculation(RecordPointBuffer):
    """拥有一份点缓冲、数值状态及可选均值临时文件，失败后只能清理。"""

    def __init__(self, budget, spec, input_unit, dtype, step_ns, *, backend='numpy',
                 batch_intervals=64, partial_limit=4096, conditioned=False, work_dir=None,hosted=None):
        """预付有限状态，均值的文件延迟到首批有效项才创建。

        参数: 共享budget、时间统计spec、已求值类型/单位；step_ns为None实际差或正周期；
            后端和批上限明确；
            conditioned表示外BOOL条件，time_weighted_mean需要既存work_dir。
        返回: 新owner。异常: 配置/预算失败；持续清理故障附record_time_cleanup_owner。
        """
        if not isinstance(budget, ResourceBudget) or not isinstance(spec, CalculationDefinition):
            raise TypeError('Record time statistics need a shared budget and a CalculationDefinition')
        if backend not in ('reference', 'numpy') or type(conditioned) is not bool:
            raise ValueError('Time statistics need an explicit backend and a bool condition switch')
        if type(batch_intervals) is not int or not 1 <= batch_intervals <= 4096:
            raise ValueError('The record batch limit must be from 1 to 4096')
        self._samples=spec.operation in ('sample_count','sample_minimum','sample_maximum','sample_mean', *SAMPLE_MOMENTS, *SAMPLE_QUANTILES)
        # 宿主归约自行管理其状态；只有内建精确分位数在本层预估样本保留费用。
        self._builtin_quantile = hosted is None and spec.operation in SAMPLE_QUANTILES
        if hosted is not None:
            from ..core.calculations import calculation_conversion
            from ..core.unit_registry import resolve_unit,conversion
            scale,shift=conversion(resolve_unit(input_unit),resolve_unit(hosted.input.unit))
            if (not self._samples or step_ns is not None or dtype is not hosted.input.dtype or
                    scale.factor!=1 or scale.pi_power or shift):
                raise ValueError('Host sample reduction needs the declared input dtype and unit and real updates')
            self._conversion=calculation_conversion(spec,hosted.output.unit)
        elif self._samples:
            if step_ns is not None:raise ValueError('Sample statistics do not use a fixed or DBC period')
            self._conversion=require_sample_config(spec,input_unit,dtype,partial_limit)
        else:
            self._conversion = require_time_config(spec, input_unit, dtype, None, partial_limit, step_ns=step_ns)
        self._unit,self._factor=self._conversion.unit,self._conversion.factor
        self._work_dir = None
        if spec.operation == 'time_weighted_mean':
            if work_dir is None or not Path(work_dir).is_dir():
                raise ValueError('A mean needs an existing work folder')
            self._work_dir = Path(work_dir)
        self._budget, self._spec, self._input_unit, self._dtype = budget, spec, input_unit, dtype
        self._step_ns, self._limit, self._conditioned = step_ns, batch_intervals, conditioned
        self._backend, self._partial_limit = backend, partial_limit
        self._held_cost = self._fixed_cost = self._workspace_cost = 0
        self._closed = self._closing = self._failed = self._finished = False
        self._rows = self._reduction = self._result = self._file = self._mean_sum = None
        self._last_time = None
        self._covered_ns = self._known_ns = self._selected_ns = self._selected_unknown_ns = self._false_ns = 0
        self._quality = Q.NONE
        self._transform_partial = False
        self._coverage_value_ns=0 if spec.minimum_coverage>0 else None
        self._record_count = 0
        self._codec = Struct('>dq' if step_ns is None else '>dd')  # 仅值/权重，实际纳秒不降为浮点。
        try:
            _reserve_owned_ram(self, 65536 + partial_limit * 512 + (batch_intervals+1)*1024
                + 16*_metadata_bytes((spec, input_unit)), '_fixed_cost')
            self._rows = []
            kernel = ((ReferenceConditionalTimeReduction if backend == 'reference' else NumpyConditionalTimeReduction)
                      if conditioned else (ReferenceTimeReduction if backend == 'reference' else NumpyTimeReduction))
            if hosted is not None:
                from .hosted_sample_reduction import HostedSampleReduction
                self._reduction=HostedSampleReduction(spec,input_unit,dtype,hosted,self._conversion,backend,budget,partial_limit)
            else:
                self._reduction = ((ReferenceSampleReduction if backend=='reference' else NumpySampleReduction)
                    (spec,input_unit,dtype,partial_limit=partial_limit,quantile_budget=budget) if self._samples else
                    kernel(spec, input_unit, dtype, step_ns=step_ns, partial_limit=partial_limit))
        except BaseException as exc:
            self._reduction=getattr(exc,'hosted_sample_cleanup_owner',self._reduction)
            _cleanup_owner(self, exc, 'record_time_cleanup_owner', 'record time statistics')
            raise

    def _append_mean(self, values, weights):
        """只写本批选中的必要均值项；费用先预约，不缓存完整输入。

        参数: 已由核校验的有限数值/权重。返回: None。异常: 配额、短写、IO或取消传播。
        """
        if len(values) == 0:
            return
        if self._file is None:
            self._file = TemporaryFile(mode='w+b', buffering=0, dir=self._work_dir, prefix='mean-')
        payload = bytearray(len(values)*self._codec.size)
        view = None
        try:
            for index, (value, weight) in enumerate(zip(values, weights)):
                self._codec.pack_into(payload, index*self._codec.size, float(value),
                    int(weight) if self._step_ns is None else float(weight))
            self._budget.reserve_spool(len(payload))
            view = memoryview(payload)
            position = 0
            while position < len(view):
                written = self._file.write(view[position:])
                if type(written) is not int or not 0 < written <= len(view)-position:
                    raise OSError('The mean store was not fully written or made no progress')
                position += written
            self._record_count += len(values)
        finally:
            if view is not None:
                view.release()
            values = weights = payload = view = None

    def _flush(self):
        """在共享预算内分块处理样本统计，保留每块的共同右端。

        参数: 无，使用已预付的点缓冲。返回: None。
        异常: 最小两点工作区也放不下时报告计算项与用途；数值、取消原错传播。
        不降低每行估算、不放宽限额，也不丢弃、重排或重复累计真实样本。
        """
        if not self._samples:
            return self._flush_block()
        remaining = None
        try:
            while len(self._rows) >= 2:
                # 读取队列和其他指标仍存活，不能假定本指标可独占整个预算。
                # 系数沿用原样本核对最多两个TTL插入点的保守预付。
                available = self._budget.memory_budget_bytes - self._budget.ram_bytes
                count = min(len(self._rows), (available - 65536) // 36864)
                if self._builtin_quantile:
                    # 临时工作区与本块新增的持久样本同时存活。右端不属于半开块，
                    # TTL插入点也不是真实样本，故至多保留count-1个值。按缓冲器
                    # 的实际计费规则找最大可用块，不用固定百分比吞掉剩余预算。
                    lower, upper = 0, max(0, count)
                    while lower < upper:
                        middle = (lower + upper + 1) // 2
                        needed = (65536 + middle * 36864
                                  + self._reduction._quantile._append_memory_bytes(max(0, middle - 1)))
                        if needed <= available:
                            lower = middle
                        else:
                            upper = middle - 1
                    count = lower
                if count < 2:
                    minimum = 139264
                    if self._builtin_quantile:
                        minimum += self._reduction._quantile._append_memory_bytes(1)
                    raise BudgetExceededError(
                        f'Calculation {self._spec.calculation_id} ({self._spec.operation}): '
                        f'not enough work space for sample statistics: two points and the needed sample storage take {minimum} bytes, {available} bytes are free; '
                        'splitting by the free budget was already tried; run fewer calculations at once or use a smaller read batch, '
                        'and check the needed state before changing memory_budget_bytes')
                if count == len(self._rows):
                    self._flush_block()
                    break
                # 两份短列表的引用槽由既有点缓冲1024字节/行覆盖；不复制值对象。
                # 右端在前块半开范围内不计样本，下一块再作为左端处理一次。
                remaining = self._rows[count - 1:]
                self._rows = self._rows[:count]
                self._flush_block()
                self._rows, remaining = remaining, None
        finally:
            # 中途失败不能持有已退款缓冲以外的尾部引用；外层负责标失败并关闭。
            remaining = None

    def _flush_block(self):
        """计算完整记录对，只留共享右端；均值写选中项，其他指标不写盘。

        参数: 无。返回: None。异常: 预算/数值结构/IO/取消，失败后不得交付前缀。
        """
        if len(self._rows) < 2:
            return
        series = block = facts = None
        primary = None
        try:
            _reserve_owned_ram(self, 65536 + len(self._rows)*(36864 if self._samples else 12288), '_workspace_cost')
            times = tuple(row[0] for row in self._rows)
            values = tuple(row[1] for row in self._rows)
            deadlines = tuple(row[2] for row in self._rows) if any(row[2] is not None for row in self._rows) else None
            conditions = tuple(row[3] for row in self._rows) if self._conditioned else None
            options = {'condition_valid_until_ns': tuple(row[4] for row in self._rows)} if self._conditioned else {}
            series = (sample_series(self._rows,self._input_unit,self._conditioned) if self._samples else
                CalculationSeries(Interval(times[0], times[-1]), times, values, (True,)*len(times), self._input_unit, conditions=conditions))
            mean = self._spec.operation == 'time_weighted_mean'
            block = (self._reduction.push(series) if self._samples else
                self._reduction.push(series, valid_until_ns=deadlines,
                    retain_unknown_ranges=False, retain_mean_terms=mean, **options))
            facts = block.facts if mean else block
            from .transform_partial import partial_in_block
            if partial_in_block(self._rows,self._spec.window,samples=self._samples):
                self._transform_partial=True
            if self._coverage_value_ns is not None:
                self._coverage_value_ns+=facts.value_valid_duration_ns
            if mean:
                self._append_mean(block.values, block.weights)
            span = 0 if facts.actual_window is None else facts.actual_window.end_ns-facts.actual_window.start_ns
            self._covered_ns += span
            self._known_ns += facts.condition_known_duration_ns if self._conditioned else span
            self._selected_ns += facts.selected_duration_ns
            self._selected_unknown_ns += facts.selected_value_unknown_duration_ns if self._conditioned else span-facts.value_valid_duration_ns
            if self._conditioned:
                self._false_ns += facts.false_duration_ns
            self._quality |= facts.quality
            self._rows[:] = self._rows[-1:]
        except BaseException as exc:
            primary, self._failed = exc, True
            raise
        finally:
            series = block = facts = times = values = deadlines = conditions = options = None
            try:
                _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Releasing time statistics memory failed: '+type(cleanup).__name__)

    @property
    def accepts_columns(self):
        """本统计能否使用按列入口consume_columns。

        参数: 无。返回: bool。实际间隔、参考后端下的时长、时间极值与时间加权均值为True（时长的输入是BOOL，
            其余须是FLOAT64）；参考后端下FLOAT64输入的样本计数与样本极值也为True（PERF-ROUND3-01）。
            样本均值、方差类、分位数、宿主归约、固定或DBC间隔、整数输入、其他运算仍走逐点入口。
        异常: 无。
        """
        if self._samples:
            return (self._backend == 'reference' and self._dtype is D.FLOAT64 and type(self._reduction) is ReferenceSampleReduction
                    and self._spec.operation in ('sample_count', 'sample_minimum', 'sample_maximum'))
        return (not self._samples and self._step_ns is None and self._backend == 'reference'
                and self._spec.operation in ('duration', 'min_time', 'max_time', 'time_weighted_mean')
                and (self._dtype is D.FLOAT64 or self._spec.operation == 'duration'))

    def _accept_columns(self, moments, value, condition, updates: 'np.ndarray | None' = None):
        """整批累计相邻点之间各区间的时长事实，规则与两个时间归约参考核相同。

        参数: moments为int64时间数组（至少两点）；value、condition为consume_columns所述的五个数组
            （已接上左端点），condition可为None。updates只有样本类统计使用（见_accept_sample_columns）。
        返回: None。异常: 均值暂存的预算与IO错误、归约的原错误。
        形状：输入长度N，区间N-1个；时间、时长为整数纳秒。
        做法：每个区间先按窗口裁剪，再按截止裁剪，无效的值或条件有效时长为零；有效且被选中的正长度部分
        计入时长，并作为极值候选或均值的一项（值与纳秒权重，原样写入均值暂存）。
        """
        if self._samples:
            return self._accept_sample_columns(moments, value, condition, updates)
        window = self._spec.window
        start, end = max(int(moments[0]), window.start_ns), min(int(moments[-1]), window.end_ns)
        span = end - start if start <= end else 0
        left, right = np.maximum(start, moments[:-1]), np.minimum(end, moments[1:])
        positive = left < right
        operation = self._spec.operation

        def prepare(columns):
            """取各区间左端的有效性、原因位、取值，以及裁剪后的有效终点（无效时等于左端）。

            参数: columns为五个数组。返回: (是否有效, 原因位, 取值, 有效终点)。异常: 无。
            """
            valid, quality, values, has_deadline, deadlines = (item[:-1] for item in columns)
            stop = np.where(has_deadline, np.maximum(left, np.minimum(right, deadlines)), right)
            return valid, quality, values, np.where(valid, stop, left)
        value_valid, value_quality, numbers, value_end = prepare(value)
        bits = int(np.bitwise_or.reduce(value_quality[positive])) if positive.any() else 0
        # 有效的值没有保持到区间右端，记为过期；无效的值只带自己的原因。
        shortened = value_valid & (value_end < right)
        if condition is None:
            counted = positive & (value_end > left)
            length = value_end - left
            value_ns = int(length[counted].sum())
            known_ns, unknown_ns, false_ns = span, span - value_ns, 0
        else:
            condition_valid, condition_quality, truth, condition_end = prepare(condition)
            # 接上的左端点无效时取值以0占位，这里统一成bool，后面的取反才是逻辑取反。
            truth = truth.astype(bool)
            if positive.any():
                bits |= int(np.bitwise_or.reduce(condition_quality[positive]))
            shortened = shortened | condition_valid & (condition_end < right)
            value_ns = int((value_end - left)[positive].sum())
            known_ns = int((condition_end - left)[positive].sum())
            known = positive & (condition_end > left)
            false_ns = int((condition_end - left)[known & ~truth].sum())
            chosen_end = np.minimum(value_end, condition_end)
            unknown_ns = int((condition_end - chosen_end)[known & truth].sum())
            counted = known & truth & (chosen_end > left)
            length = chosen_end - left
        if (positive & shortened).any():
            bits |= int(Q.STALE)
        # 时长统计只把取值为真的部分算作已选；其余运算凡计入的都算已选。
        picked = counted & numbers.astype(bool) if operation == 'duration' else counted
        selected_ns = int(length[picked].sum())
        candidate = None
        if operation in ('min_time', 'max_time') and counted.any():
            chosen = numbers[counted]
            extreme = chosen.min() if operation == 'min_time' else chosen.max()
            # 相等的候选保留最先出现的那个（正零与负零相等），与逐点比较的结果相同。
            candidate = float(chosen[np.argmax(chosen == extreme)])
        self._reduction.push_totals(value_ns, selected_ns, int(counted.sum()), candidate)
        if self._coverage_value_ns is not None:
            self._coverage_value_ns += value_ns
        if operation == 'time_weighted_mean':
            self._append_mean(numbers[counted].tolist(), length[counted].tolist())
        self._covered_ns += span
        self._known_ns += known_ns
        self._selected_ns += selected_ns
        self._selected_unknown_ns += unknown_ns
        self._false_ns += false_ns
        self._quality |= _QUALITY_BY_MASK[bits]

    def _accept_sample_columns(self, moments: 'np.ndarray', value: tuple, condition: 'tuple | None', updates: 'np.ndarray | None'):
        """整批累计样本计数或样本极值：各区间的覆盖时长与被计入的真实样本，规则与逐点入口相同（PERF-ROUND3-01）。

        参数:
            moments: int64时间数组（至少两点，严格递增）；最后一点是共享右端，不在本批计样本。
            value: consume_columns所述的五个数组（已接上左端点）；取值为float64。
            condition: None，或条件的同形五个数组。
            updates: None，或与moments等长的bool数组——各点是否有依赖的真实更新；None按全部不是处理。
        返回: None。异常: 归约的原错误。
        形状：输入长度N，区间N-1个；时间、时长为整数纳秒。
        逐点入口的做法（sample_series加参考核push）是：每一行在自己的截止处插入一个“过期”点，
        过期点之后的值（或条件）无效并带STALE；逐个正长度的小区间累计值有效、条件已知、条件为假、
        已选、已选但值未知五种时长；样本只看每一行自己的时刻——在半开窗口内、有真实更新、
        那一刻值有效且条件为真。这里把同样的规则整列算出：
        值有效的部分是每个区间从左端到“截止与右端中较早者”的一段，条件同理，两者的重叠是已选；
        行时刻的有效性是“有效且截止晚于这个时刻”；原因位取正长度区间上值与条件的原因，
        区间里有过期部分时加STALE（不论原值是否有效，与过期点的构造相同）。
        """
        window = self._spec.window
        start, end = max(int(moments[0]), window.start_ns), min(int(moments[-1]), window.end_ns)
        if start > end:
            # 与窗口没有交集：没有时长，也没有样本。
            start = end = 0
        span = end - start
        times = moments[:-1]
        left, right = np.maximum(start, times), np.minimum(end, moments[1:])
        positive = left < right

        def prepare(columns: tuple):
            """取各区间左端点的事实。

            参数: columns为五个数组。
            返回: (原因位, 取值, 有效部分的终点, 区间里是否有过期部分, 行时刻是否有效)。异常: 无。
            """
            valid, quality, values, has_deadline, deadlines = (item[:-1] for item in columns)
            stop = np.where(has_deadline, np.maximum(left, np.minimum(right, deadlines)), right)
            return (quality, values, np.where(valid, stop, left), has_deadline & (deadlines < right),
                    valid & ~(has_deadline & (deadlines <= times)))
        value_quality, numbers, value_end, value_stale, value_now = prepare(value)
        bits = int(np.bitwise_or.reduce(value_quality[positive])) if positive.any() else 0
        stale = positive & value_stale
        value_ns = int((value_end - left)[positive].sum())
        picked = (times >= start) & (times < end) & value_now
        if updates is None:
            picked[:] = False
        else:
            picked &= updates[:-1]
        if condition is None:
            known_ns, false_ns, selected_ns, unknown_ns = span, 0, value_ns, span - value_ns
        else:
            condition_quality, truth, condition_end, condition_stale, condition_now = prepare(condition)
            # 接上的左端点无效时取值以0占位，这里统一成bool。
            truth = truth.astype(bool)
            if positive.any():
                bits |= int(np.bitwise_or.reduce(condition_quality[positive]))
            stale |= positive & condition_stale
            known_ns = int((condition_end - left)[positive].sum())
            false_ns = int((condition_end - left)[positive & ~truth].sum())
            chosen_end = np.minimum(value_end, condition_end)
            chosen = positive & truth
            selected_ns = int((chosen_end - left)[chosen].sum())
            unknown_ns = int((condition_end - chosen_end)[chosen].sum())
            picked &= condition_now & truth
        if stale.any():
            bits |= int(Q.STALE)
        count = int(picked.sum())
        candidate = None
        if count and self._spec.operation != 'sample_count':
            selected = numbers[picked]
            extreme = selected.min() if self._spec.operation == 'sample_minimum' else selected.max()
            # 相等的候选保留最先出现的那个（正零与负零相等），与逐点比较的结果相同。
            candidate = float(selected[np.argmax(selected == extreme)])
        self._reduction.push_totals(value_ns, selected_ns, count, candidate)
        if self._coverage_value_ns is not None:
            self._coverage_value_ns += value_ns
        self._covered_ns += span
        self._known_ns += known_ns
        self._selected_ns += selected_ns
        self._selected_unknown_ns += unknown_ns
        self._false_ns += false_ns
        self._quality |= _QUALITY_BY_MASK[bits]

    def _finish_mean(self):
        """分批回读必要数值/权重，复用原归一化及原序求和，最终只换单位一次。

        参数: 无。返回: TimeReductionResult。异常: 临时数据短缺/多出、IO、预算或取消。
        """
        if self._record_count == 0:
            return TimeReductionResult(None, self._unit, False, Q.NONE, 0)
        denominator = (self._reduction.selected_duration_ns if self._step_ns is None
                       else self._reduction.selected_weight_seconds)
        self._file.seek(0)
        self._mean_sum = (ReferenceIntegralSum if self._backend == 'reference' else NumpyIntegralSum)(self._partial_limit)
        remaining, quality = self._record_count, Q.NONE
        payload = pairs = values = weights = terms = keep = None
        try:
            while remaining:
                count = min(remaining, self._limit)
                payload = self._file.read(count*self._codec.size)
                if len(payload) != count*self._codec.size:
                    raise ValueError('The mean store data is incomplete')
                if self._backend == 'reference':
                    pairs = tuple(self._codec.iter_unpack(payload))
                    values, weights = tuple(item[0] for item in pairs), tuple(item[1] for item in pairs)
                    terms, failure = reference_mean(values, weights, denominator)
                    keep = (True,)*len(terms)
                else:
                    pairs = np.frombuffer(payload, dtype=[('value', '>f8'),
                        ('weight', '>i8' if self._step_ns is None else '>f8')])
                    values, weights = pairs['value'], pairs['weight']
                    terms, failure = numpy_mean(values, weights, denominator)
                    keep = np.ones(len(terms), dtype=bool)
                    keep.setflags(write=False)
                quality |= failure
                if quality == Q.NONE:
                    self._mean_sum.push_values(terms, keep)
                remaining -= count
            if self._file.read(1):
                raise ValueError('The mean store has unregistered data')
            if quality != Q.NONE:
                return TimeReductionResult(None, self._unit, True, quality, self._record_count)
            # v4先完成原量纲均值，再由所选后端一次换单位；偏移不能随块数重复。
            number = self._mean_sum.finish(self._input_unit,
                                          1.0)
            if not number.calculation_failed:
                convert = convert_result_reference if self._backend == 'reference' else convert_result_numpy
                value, quality = convert(number.value, self._dtype, self._conversion)
                return TimeReductionResult(value, self._unit, quality != Q.NONE, quality, self._record_count)
            return TimeReductionResult(number.value, self._unit, number.calculation_failed, number.quality, self._record_count)
        finally:
            payload = pairs = values = weights = terms = keep = None

    def finish(self):
        """上游确认EOF后结算，并关闭删除均值临时文件，再交付精简结果。

        参数: 无。返回: RecordTimeResult，重复调用同一结果。异常: 失败拒绝前缀，close可重试。
        """
        self._require_open()
        if self._finished:
            return self._result
        primary = None
        try:
            self._flush()
            workspace = 65536 + (self._limit+1)*12288 if self._spec.operation == 'time_weighted_mean' else 4096
            _reserve_owned_ram(self, workspace, '_workspace_cost')
            number = self._finish_mean() if self._spec.operation == 'time_weighted_mean' else self._reduction.finish()
            value, status, reason = classify_calculation_value(self._spec, number.value, self._covered_ns,
                self._known_ns, self._selected_ns, self._selected_unknown_ns,
                all_false=self._conditioned and self._covered_ns>0 and self._false_ns==self._covered_ns,
                calculation_failed=number.calculation_failed,
                sample_count=number.valid_sample_count if self._samples else 0)
            if self._file is not None:
                self._file.close()
                self._file = None
            coverage=None if self._coverage_value_ns is None else classify_coverage(
                self._spec,self._covered_ns,self._coverage_value_ns,self._known_ns)
            self._result = RecordTimeResult(value, self._unit, status, reason, self._quality | number.quality,coverage,
                coverage_ratio(self._spec, reason, self._known_ns, self._selected_unknown_ns))
            if self._transform_partial or getattr(self._reduction,'partial',False):
                from .transform_partial import partial_result
                self._result=partial_result(self._result,self._spec.partial_policy)
            self._finished = True
            return self._result
        except BaseException as exc:
            primary, self._failed = exc, True
            raise
        finally:
            number = None
            try:
                _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Releasing time statistics result memory failed: '+type(cleanup).__name__)

    @property
    def closed(self):
        """读取自有文件/费用是否全部释放。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self):
        """清理自有数值状态和临时文件，释放失败保留重试入口，不碰输入文件。

        参数: 无。返回: None。异常: 文件关闭/费用释放失败可重试；重复关闭安全。
        """
        if self._closed:
            return
        self._closing = True
        if self._samples and self._reduction is not None:
            self._reduction.close()
        self._rows = self._reduction = self._mean_sum = self._result = None
        if self._file is not None:
            self._file.close()
            self._file = None
        _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
