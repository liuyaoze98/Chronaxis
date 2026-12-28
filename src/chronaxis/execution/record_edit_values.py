"""分析读取时记下改写报文要用的信号与派生量（outputs.can_frames.edits的from）各时刻的值，写出报文时按分析时间查。

2026-12-22 | [school] liuyaoze。CAN-TOOLS-04/D2，方案见Docs/Plans/CAN-TOOLS-04.md第十五节第38小节。

要解决的问题: 报文在分析读完以后才写出，那时最新值状态里只剩最后一次更新；每一帧要的是它那一刻的值，所以读取时把值随时间的变化记下来。
输入: 计划里的edit_values（from用到的名字编译成的表达式）、会话共享的最新值状态。
输出: 每个名字一个ValueTrack，look按一批帧的分析时间给出有没有有效值与值。
处理步骤:
    1. 每个完整的同刻组提交以后，用到的信号有更新的名字求一次值，连同“到什么时候失效”记进一份RecordValueHistory（事件指标用的同一种历史）；
    2. 按列驱动时（column_session）整批算好后按列写入同一份历史，内容与逐组处理相同；
    3. 写出报文时，先找不晚于这一帧的最后一次更新，它有效而且还没有失效就是这一帧的值。
与规则看到的值的关系: 完全相同。表达式、求值核、有效期与同刻规则都用规则、计算项的那一套，这一刻的更新算在内；一个来源的记录结束以后，它的信号没有值，
    不看有效期还剩多久（决定第76项）。来源的最后一条记录那一刻仍算在内，所以失效从它之后1纳秒开始。
约束: 只为from用到的名字保存，不重读报文文件；历史在本次工作目录的临时文件里，计入暂存额度，内存里每个名字最多留一段，计入内存额度。
"""

import numpy as np

from ..core.expression_point import PointProgram
from ..core.lookup import pack_requested_lookups
from ..core.types import SignalDType as D
from ..results.budget import _release_owned_ram, _reserve_owned_ram, _cleanup_owner
from ..results.errors import ResultClosedError
from .driver_expression import DriverExpression
from .record_value_history import RecordValueHistory

_BLOCK_ROWS = 16384  # 查值时一次从历史里读入多少条记录。
_BLOCK_BYTES = 64 * _BLOCK_ROWS  # 读入的一段在内存里约占多少字节（时间、值、失效时刻、标志与读取缓冲）。
_VALUE_TYPES = {D.FLOAT64: np.float64, D.INT64: np.int64, D.UINT64: np.uint64, D.ENUM: np.int64}  # 查出的值的数组类型；枚举给出文字的序号。


class ConstantTrack:
    """不依赖任何信号的派生量（例如expr: 5）：任何时刻都是同一个值。"""

    def __init__(self, expression: 'StaticExpression') -> None:
        """算出这个值。参数: expression (StaticExpression): 没有依赖的表达式。返回: None。异常: 求值核的原错误。"""
        root = pack_requested_lookups(expression).root
        self._value, self._type = PointProgram(root).evaluate({}, {}).value, _VALUE_TYPES[root.dtype]

    def look(self, times: np.ndarray) -> tuple:
        """给出各时刻的值。参数: times (np.ndarray): 分析时间，int64纳秒。返回: 见ValueTrack.look。异常: 无。"""
        good = self._value.valid
        return np.full(times.size, good, dtype=bool), np.full(times.size, self._value.value if good else 0, dtype=self._type)


class ValueTrack:
    """一个名字随时间的值：表达式、历史，与查值时读入的一段历史。"""

    __slots__ = ('expression',  # 求值用的DriverExpression。
                 'history',  # 各次更新的值与失效时刻（RecordValueHistory）。
                 '_type',  # 查出的值的数组类型。
                 '_block',  # 读入的一段：(时间, 值, 有效, 失效时刻)四个等长数组；还没读过时为None。
                 '_begin',  # 这一段从哪个时刻起管用（含）：它的第一条记录的时间；历史的第一段从最早的时刻起。
                 '_end')  # 到哪个时刻为止（不含）：下一段第一条记录的时间；最后一段为None。

    def __init__(self, expression: DriverExpression, history: RecordValueHistory, dtype: D) -> None:
        """登记表达式与历史。参数: expression (DriverExpression): 求值用的表达式；history (RecordValueHistory): 它的历史；dtype (D): 值的类型。
        返回: None。异常: 无。"""
        self.expression, self.history, self._type, self._block = expression, history, _VALUE_TYPES[dtype], None
        self._begin = self._end = 0

    def look(self, times: np.ndarray) -> tuple:
        """查各时刻的值：不晚于它的最后一次更新，有效而且还没有失效。

        参数: times (np.ndarray): 分析时间，int64纳秒，次序任意（一批报文多半从早到晚、离得很近）。
        返回: (有没有有效值，bool; 值，float64、int64、uint64，枚举为文字的序号；没有有效值处无意义)，都与times等长。
        异常: 历史已关闭或读取错误。
        """
        good, values = np.zeros(times.size, dtype=bool), np.zeros(times.size, dtype=self._type)
        pending = np.arange(times.size) if self.history.count else np.zeros(0, dtype=np.int64)
        while pending.size:
            here = self._inside(times[pending])
            if not here.any():
                # 手头这一段不含剩下的任何一个时刻：换成含其中最早那个时刻的一段。
                self._load(int(times[pending].min()))
                here = self._inside(times[pending])
            rows, pending = pending[here], pending[~here]
            stamps, numbers, valid, ends = self._block
            at = np.searchsorted(stamps, times[rows], side='right') - 1
            # 第一次更新以前的时刻at为-1，没有值。
            good[rows] = (at >= 0) & valid[at] & (times[rows] < ends[at])
            values[rows] = numbers[at]
        return good, values

    def _inside(self, times: np.ndarray) -> np.ndarray:
        """哪些时刻归手头这一段管。参数: times (np.ndarray): 分析时间，int64纳秒。返回: bool数组，与times等长。异常: 无。"""
        if self._block is None:
            return np.zeros(times.size, dtype=bool)
        return (times >= self._begin) & (np.ones(times.size, dtype=bool) if self._end is None else times < self._end)

    def _load(self, time_ns: int) -> None:
        """读入含某一时刻的一段历史。

        参数: time_ns (int): 分析时间纳秒。返回: None。异常: 历史的读取错误。
        做法: 从不晚于它的最后一条记录起读一段；它早于第一条记录时从头读起。多读一条，用它的时间定下这一段管到什么时候。
        """
        index = self.history.lower(time_ns)
        if index == self.history.count or self.history.at(index)[0] > time_ns:
            index -= 1
        first = max(index, 0)
        stop = min(first + _BLOCK_ROWS, self.history.count)
        self._block = self.history.read_columns(first, stop)
        self._begin = np.iinfo(np.int64).min if first == 0 else int(self._block[0][0])
        self._end = None if stop == self.history.count else self.history.at(stop)[0]


class RecordEditValues:
    """拥有from用到的各个名字的表达式与历史；计划与最新值状态为借用。"""

    def __init__(self, plan: 'AnalysisPlan', state: 'LatestSignalState | None', budget: 'ResourceBudget', path: 'Path') -> None:
        """为计划里的每个名字建立求值表达式与历史。

        参数: plan (AnalysisPlan): 当前计划，用它的edit_values、derived与执行设置；state (LatestSignalState | None): 会话共享的最新值状态，
            全部名字都是常量时可以为None；budget (ResourceBudget): 本次运行的内存与暂存额度；path (Path): 本次工作目录。
        返回: None。异常: 表达式、历史或预算的原构造错误，附record_edit_values_cleanup_owner供会话接管。
        """
        self._budget, self._held_cost, self._fixed_cost = budget, 0, 0
        self._state = state
        self._tracks = {}  # 名字→ValueTrack或ConstantTrack。
        self._pending = []  # 已经建好、还没有放进_tracks的资源。
        self._live = ()  # 要随读取记录的各项（常量除外）。
        self._ends = {}  # 已知记录结束的来源→从哪一刻起没有值（最后一条记录之后1纳秒）；各表达式求值时共用。
        self._closed = False
        try:
            # 每个名字在内存里最多留一段历史（ValueTrack._block），在这里一次预付。
            _reserve_owned_ram(self, 65536 + _BLOCK_BYTES * len(plan.edit_values), '_fixed_cost')
            for expression in plan.edit_values:
                if not expression.dependencies:
                    self._tracks[expression.text] = ConstantTrack(expression)
                    continue
                evaluator = self._new(DriverExpression, 'driver_expression_cleanup_owner', expression, state, None,
                                      backend=plan.execution.backend, derived=tuple(item.definition for item in plan.derived), observation_ends=self._ends)
                history = self._new(RecordValueHistory, 'record_value_history_cleanup_owner', budget, path, expression.root.dtype, labels=expression.root.labels)
                self._tracks[expression.text] = ValueTrack(evaluator, history, expression.root.dtype)
                self._pending = []
            self._live = tuple(track for track in self._tracks.values() if type(track) is ValueTrack)
        except BaseException as error:
            _cleanup_owner(self, error, 'record_edit_values_cleanup_owner', 'edit value setup')
            raise

    def _new(self, factory: type, recovery: str, *args: object, **options: object) -> object:
        """建一个子资源并先记下来，后面的构造失败时也能关闭它。

        参数: factory (type): 要建的类；recovery (str): 它构造失败时在异常上留下未关闭资源的属性名；args (object): 位置参数；options (object): 关键字参数。
        返回: 建好的对象。异常: 原构造错误。
        """
        try:
            owner = factory(*args, **options)
        except BaseException as error:
            left = getattr(error, recovery, None)
            if left is not None:
                self._pending.append(left)
            raise
        self._pending.append(owner)
        return owner

    @property
    def tracks(self) -> dict:
        """各个名字的取值对象，交给results.frame_edit.FrameEditSet。参数: 无。返回: {名字: ValueTrack或ConstantTrack}。异常: 无。"""
        return self._tracks

    @property
    def live(self) -> tuple:
        """要随读取记录的各项（常量除外），按列驱动用。参数: 无。返回: ValueTrack元组。异常: 无。"""
        return self._live

    def observe_ends(self, ends: dict) -> None:
        """有来源读完时，把用到它的各个名字的最后一个值截到这个来源的记录结束为止。

        参数: ends (dict): 来源名→最后一条记录的分析时间纳秒，只含已经读完的来源。返回: None。异常: 求值或预算的原错误。
        时机: 知道来源读完以后、下一个同刻组提交之前；这时已经提交的各组都不晚于各来源的末端，所以只有各份历史的最后一条可能要改。
        做法: 在当前状态上重新求“到什么时候失效”，结果里已经含新的末端；某个来源结束不一定让整个表达式失去值（where没有用到的一支）。
        """
        new = {source: end + 1 for source, end in ends.items() if source not in self._ends}
        if not new:
            return
        self._ends.update(new)
        for track in self._live:
            if track.history.count:
                value, deadline = track.expression.evaluate_at(self._state.last_time_ns)
                if value.valid and deadline is not None:
                    track.history.expire_at(deadline)

    def observe_group(self, time_ns: int) -> None:
        """一个同刻组提交到最新值状态以后，记下用到的信号有更新的各个名字的值。

        参数: time_ns (int): 这一组的分析时间纳秒。返回: None。异常: 已关闭时ResultClosedError；求值、写入或预算的原错误。
        没有更新的名字不记：值与失效时刻都与上一条相同。
        """
        if self._closed:
            raise ResultClosedError('The recorded edit values are closed')
        for track in self._live:
            samples = (self._state.get(name) for name in track.expression._static.dependencies)
            if any(sample is not None and sample.time_ns == time_ns for sample in samples):
                value, deadline = track.expression.evaluate_at(time_ns)
                track.history.append((time_ns, value, deadline))

    @property
    def closed(self) -> bool:
        """是否已关闭。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    def close(self) -> None:
        """关闭各份历史与表达式并退回额度；失败时留下未关闭的，可以再关一次。参数: 无。返回: None。异常: 原关闭错误。"""
        if self._closed:
            return
        while self._pending:
            self._pending[-1].close()
            self._pending.pop()
        for name in list(self._tracks):
            track = self._tracks[name]
            if type(track) is ValueTrack:
                track.history.close()
                track.expression.close()
            del self._tracks[name]
        self._state, self._live = None, ()
        _release_owned_ram(self, self._fixed_cost, '_fixed_cost')
        self._closed = True
