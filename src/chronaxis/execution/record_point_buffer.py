"""共享有限驱动点的接收与失效处理，不执行数值统计或创建历史。

积分和时间统计沿用同一同刻/递增/条件门槛，具体owner负责预付缓冲费用并实现_flush。
该内部基类不能独立构造使用；没有独立预算或第二份输入缓冲。
按列入口consume_columns（PERF-COL-01阶段B）一次接收一批驱动点的数组：通用的检查和“接上留下的左端点”
在这里做，各区间怎样累计由具体owner的_accept_columns实现；owner用accepts_columns声明自己是否支持。
"""

import numpy as np

from ..core.numeric import ScalarValue
from ..core.types import SignalDType as D
from ..results.budget import _reserve_owned_ram, _release_owned_ram
from ..results.errors import ResultClosedError
from ..timebase.conversion import require_int64_ns


class RecordPointBuffer:
    """复用一份有限点缓冲，子类初始化字段并拥有数值状态及关闭过程。"""

    # 子类支持按列入口时用同名属性覆盖；默认不支持，调用方须走consume。
    accepts_columns = False

    def _require_open(self):
        """失败/清理/关闭后拒绝读取与推进。参数: 无。返回: None。异常: ResultClosedError。"""
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('Record stream statistics are closed, failed or being cleaned up')

    def consume(self, rows, *, conditions=None, condition_valid_until_ns=None, actual_value_updates=None):
        """接收已按所选驱动求值的有限点，不先截掉窗口两侧记录。

        参数: rows为不超过batch_intervals+1的tuple，每项(time_ns, ScalarValue)，
            或附第三项实际有效截止valid_until_ns；到截止即失效，None表示本点无额外截止。
            conditioned时另传同长conditions及可选实际条件截止tuple；TRUE/FALSE/UNKNOWN分开处理。
            actual_value_updates仅样本统计/选择使用，明确区分真实值更新与条件更新，不提供时保持原五字段缓冲。
        返回: None。异常: 类型、时间倒退/同刻、预算/取消；任何错误后不交付前缀结果。
        约束: 上游处理同刻、条件及TTL；无效值必须传入，不能跳过后连接有效值。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('Record stream statistics have ended; nothing more can be appended')
        item = value = None
        try:
            if type(rows) is not tuple or len(rows) > self._limit + 1:
                raise ValueError('Driver points must be a tuple within the batch limit')
            if actual_value_updates is not None and (type(actual_value_updates) is not tuple
                    or len(actual_value_updates)!=len(rows) or any(type(flag) is not bool for flag in actual_value_updates)):
                raise ValueError('Real update flags must be a bool tuple of the same length')
            if self._conditioned:
                if type(conditions) is not tuple or len(conditions) != len(rows):
                    raise ValueError('Condition statistics need a BOOL condition tuple of the same length')
                if condition_valid_until_ns is not None and (type(condition_valid_until_ns) is not tuple
                        or len(condition_valid_until_ns) != len(rows)):
                    raise ValueError('Condition ends must be a tuple of the same length')
            elif conditions is not None or condition_valid_until_ns is not None:
                raise ValueError('Statistics without a condition cannot take a condition')
            for index, item in enumerate(rows):
                if type(item) is not tuple or len(item) not in (2, 3):
                    raise TypeError('A driver point needs a time, a value and an optional end of validity')
                time, value = item[:2]
                deadline = item[2] if len(item) == 3 else None
                if deadline is not None:
                    deadline = require_int64_ns(deadline, 'record_calculation.valid_until_ns')
                time = require_int64_ns(time, 'record_calculation.time_ns')
                if not isinstance(value, ScalarValue) or value.dtype is not self._dtype:
                    raise TypeError('The driver point value differs from the declared dtype')
                if self._last_time is not None and time <= self._last_time:
                    raise ValueError('Driver points must be strictly increasing; group same-time updates first by the existing policy')
                condition = conditions[index] if self._conditioned else None
                condition_deadline = None if condition_valid_until_ns is None else condition_valid_until_ns[index]
                if self._conditioned and (not isinstance(condition, ScalarValue) or condition.dtype is not D.BOOL):
                    raise TypeError('The statistics selection condition must be a BOOL ScalarValue')
                if condition_deadline is not None:
                    condition_deadline = require_int64_ns(condition_deadline, 'record_calculation.condition_valid_until_ns')
                # 只保计算必需的冻结数值与实际时间，不留下原消息或来源对象。
                self._rows.append((time, value, deadline, condition, condition_deadline)
                    +(() if actual_value_updates is None else (actual_value_updates[index],)))
                self._last_time = time
                if len(self._rows) == self._limit + 1:
                    self._flush()
        except BaseException:
            self._failed = True
            raise
        finally:
            rows = item = value = conditions = condition = condition_valid_until_ns = None

    def _append_validated(self, time, value, deadline):
        """内部可信入口：追加一个无条件驱动点，等价于consume(((time, value, deadline),))。

        参数: time为int64纳秒；value为本统计dtype的ScalarValue；deadline为None或int64。
            调用方（同帧直接积分）已在构造时核对dtype，并由读取协议保证时间为原生int64。
        返回: None。异常: 时间非递增、预算/取消；任何错误后与consume相同地标记失败。
        """
        if self._closed or self._closing or self._failed:
            raise ResultClosedError('Record stream statistics are closed, failed or being cleaned up')
        if self._finished:
            raise ResultClosedError('Record stream statistics have ended; nothing more can be appended')
        try:
            if self._conditioned:
                raise ValueError('Statistics without a condition cannot take a condition')
            if self._last_time is not None and time <= self._last_time:
                raise ValueError('Driver points must be strictly increasing; group same-time updates first by the existing policy')
            self._rows.append((time, value, deadline, None, None))
            self._last_time = time
            if len(self._rows) == self._limit + 1:
                self._flush()
        except BaseException:
            self._failed = True
            raise

    @staticmethod
    def _row_columns(scalar, deadline):
        """把缓冲区里的一个标量和它的截止拆成按列入口使用的五项。

        参数: scalar为ScalarValue（数值或BOOL）；deadline为int或None。
        返回: (是否有效, 无效原因位, 取值, 是否有截止, 截止)；无效时取值为0。异常: 无。
        """
        return (scalar.valid, int(scalar.quality), scalar.value if scalar.valid else 0,
                deadline is not None, 0 if deadline is None else deadline)

    def consume_columns(self, times, value, last, *, condition=None, updates: 'np.ndarray | None' = None):
        """按列接收一批驱动点；累计结果与把同样的点依次交给consume相同（PERF-COL-01阶段B）。

        参数: times为int64数组，严格递增且晚于已接收的末点。
            value为(valid, quality, values, has_deadline, deadlines)五个等长数组：是否有效、无效原因位、
            取值（数值为float64，BOOL为bool）、是否有截止、截止纳秒；截止已并入本批内其后的失效通知。
            last为本批最后一个点的行(time, ScalarValue, 截止, 条件ScalarValue或None, 条件截止)，
            其截止不含之后的失效通知；它留在缓冲区作为下一批的左端点，之后的expire_at照常作用于它。
            各点的ScalarValue不带部分（partial）标记：该标记只由变换产生，带变换的计划不使用本入口。
            condition为None，或条件的同形五个数组（values为bool数组）；须与构造时是否带条件一致。
            updates为None，或与times等长的bool数组：各驱动点是否有依赖的真实更新（样本类统计用，
            与consume的actual_value_updates同义）；给出时last要多带第六项——最后一个点的这个标志。
        返回: None。
        异常: ResultClosedError为已关闭或已结束；ValueError为本owner不支持按列入口、条件与构造不一致、
            时间不递增或跨度过大；预算与累计的原错误；任何错误后与consume相同地标记失败。
        做法：把缓冲区里留下的左端点接在本批之前，交给owner的_accept_columns对相邻两点之间的每个区间
        按参考核的同一套规则累计；然后只把本批最后一个点留在缓冲区。各项时长是整数相加、数值项按原顺序
        进入同一个累计状态，所以与逐点分批结算的结果相同。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('Record stream statistics have ended; nothing more can be appended')
        primary = None
        try:
            if not self.accepts_columns or (condition is not None) != self._conditioned:
                raise ValueError('These statistics do not support column input, or the condition does not match the setup')
            if updates is None and getattr(self, '_samples', False):
                # 样本类统计靠这个标志区分真实样本与保持值；不给就无法计样本，明确拒绝而不是悄悄算成没有样本。
                raise ValueError('Sample statistics need the real update flags with column input')
            if len(self._rows) > 1:
                # 逐点入口留下了多个待结算点：先按原方式结算，只剩共享的左端点。
                self._flush()
            times = np.asarray(times, dtype=np.int64)
            count = len(times)
            if not count:
                return
            if (self._last_time is not None and int(times[0]) <= self._last_time
                    or count > 1 and not bool((times[1:] > times[:-1]).all())):
                raise ValueError('Driver points must be strictly increasing; group same-time updates first by the existing policy')
            if last[0] != int(times[-1]):
                raise ValueError('The last point of column input must be the last driver point of the batch')
            if self._rows and (self._rows[-1][1].partial
                               or self._rows[-1][3] is not None and self._rows[-1][3].partial):
                # 部分值只由变换产生，按列驱动不处理带变换的计划；遇到时明确拒绝，不悄悄漏掉“部分”标记。
                raise ValueError('Column input cannot follow a driver point with a partial mark')
            _reserve_owned_ram(self, 65536 + (count + 1) * 256, '_workspace_cost')
            columns = [times, list(value), None if condition is None else list(condition)]
            if self._rows:
                # 接上缓冲区里的左端点；它的截止已包含此前的失效通知。
                previous = self._rows[-1]
                columns[0] = np.concatenate(([previous[0]], columns[0]))
                for slot, scalar, deadline in ((1, previous[1], previous[2]), (2, previous[3], previous[4])):
                    if columns[slot] is not None:
                        columns[slot] = [np.concatenate(([head], body)) for head, body in
                                         zip(self._row_columns(scalar, deadline), columns[slot])]
            moments = columns[0]
            flags = None
            if updates is not None:
                flags = np.asarray(updates, dtype=bool)
                if len(flags) != count or len(last) != 6 or type(last[5]) is not bool:
                    raise ValueError('Real update flags must match the driver points, and the last point must carry its flag')
                if self._rows:
                    # 接上的左端点带着它自己的标志；逐点入口没给标志时按“不是真实更新”处理，与sample_series相同。
                    flags = np.concatenate(([bool(previous[5]) if len(previous) > 5 else False], flags))
            if len(moments) >= 2:
                if int(moments[-1]) - int(moments[0]) >= 1 << 53:
                    raise ValueError('Column input needs the time span of a batch to be under 2^53 nanoseconds')
                if flags is None:
                    self._accept_columns(moments, columns[1], columns[2])
                else:
                    self._accept_columns(moments, columns[1], columns[2], updates=flags)
            self._rows[:] = [last]
            self._last_time = last[0]
        except BaseException as exc:
            primary = exc
            self._failed = True
            raise
        finally:
            columns = moments = times = value = condition = last = flags = updates = None
            try:
                _release_owned_ram(self, self._workspace_cost, '_workspace_cost')
            except BaseException as cleanup:
                self._failed = True
                if primary is None:
                    raise
                primary.add_note('Releasing the temporary column input budget of record stream statistics failed: ' + type(cleanup).__name__)

    def expire_at(self, time_ns, *, condition=False):
        """依赖中途失效时截断最后待结算驱动点，不新增驱动点或补计周期。

        参数: time_ns为已按序处理的失效实际时刻；condition=True只截断选择条件。返回: None。
        异常: 非法/回退时间或对象关闭失败；调用方必须在下一驱动点进入前通知。
        """
        self._require_open()
        if self._finished:
            raise ResultClosedError('Record stream statistics have ended; the end of validity cannot change')
        try:
            if type(condition) is not bool or condition and not self._conditioned:
                raise ValueError('A condition expiry notice only applies to condition statistics')
            time = require_int64_ns(time_ns, 'record_calculation.expire_at')
            if self._last_time is not None and time < self._last_time:
                raise ValueError('An expiry notice cannot go back before driver points already handled')
            if self._rows:
                index = 4 if condition else 2
                previous = self._rows[-1]
                deadline = previous[index]
                self._rows[-1] = previous[:index] + (time if deadline is None else min(time, deadline),) + previous[index+1:]
        except BaseException:
            self._failed = True
            raise
