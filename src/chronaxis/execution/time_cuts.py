"""把规则条件里的时间比较换算成分析时间上的切点（TIME-COND-01/A2）。

输入: 规则的时间比较（core.time_conditions.TimeComparison）与它所用来源的记录时间（SourceClock）。
    CAN文件来源的SourceClock由read_source_clock得到：每个输入文件只读第一条报文，得到“文件里记录的时间”与分析时间之差
    （与can convert --range的换算完全相同，复用can_convert_ranges._clock）。信号表与内存来源由records_source_clock给出
    （TIME-COND-01/B4）：时间是绝对时间（time.time_type: absolute）时，记录的时间就是UTC时刻，分析时间＝UTC＋time.offset，
    再带上来源的time.timezone；时间是相对时间时没有日期。elapsed要用的第一条记录由调用方在读到后给出。
处理:
    - time：复用--range的端点换算（can_convert_ranges._bound）。日期时间按“记录开始不晚于这个时刻的最后一个文件”换算，
      “文件名@秒数”按所写文件换算，原始报文CSV按时间列的写法；比较的是文件里记录的当地日期时间，不按电脑时区。
      绝对时间的信号表与内存来源：常量写了时区按常量，没写按来源的time.timezone，切点＝常量对应的UTC时刻＋time.offset。
    - elapsed：零点是第一个文件记下的开始时刻（ASC日期行、BLF文件头，即报文自带秒数为0的时刻）；原始报文CSV、信号表、
      内存来源没有这个时刻，取第一条记录的时刻。几个文件时取各文件里最早的。
    - time_of_day：每天在记录时刻[a, b)为真（由比较符与常量定出），按time的换算逐天换成分析时间；
      切点按需逐天生成（next_cut只看相邻几天），不一次展开整个会话。绝对时间的信号表与内存来源按time.timezone
      （须是固定时区）取当地时刻。
输出: 每个比较一个切点对象（ThresholdCuts或DailyCuts），提供value_at（某一时刻的真假）、next_cut（下一个切点及从它起的值）
    与cuts（一段时间里排好序的切点）；RuleTimeCuts把一条规则的全部比较合在一起。时间都是分析时间的整数纳秒。
    按列路径（TIME-COND-01/B2）另用整列版本：values_at（一列时刻上的值，逐行等于value_at）、changes_at（一列时刻上是否有比较
    恰在此刻变值）与cut_times（一段时间及其后若干个切点的时刻），结果与逐个调用相同。
边界: 时间轴是整数纳秒，所以“>”“<=”的切点在常量之后1纳秒：time > T从T+1ns起为真，time <= T从T+1ns起为假。
约束: 只读每个文件的第一条报文，不改输入；来源没有日期（没有日期行的ASC、相对时间的信号表与内存来源）却要比较日期时间
    或时刻时报错，提示改写“文件名@秒数”或elapsed。
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

import numpy as np

from ..can_convert_ranges import DAY_NS, _bound
from ..core.time_conditions import TimeComparison
from ..planning.checks import PlanValidationError

_INT64_MAX = (1 << 63) - 1  # 分析时间轴（int64纳秒）的上限；超出的切点永远到不了。


@dataclass(frozen=True)
class SourceClock:
    """一个来源的记录时间：CAN文件的逐文件换算，或信号表、内存来源的绝对时间设置与第一条记录时刻。

    不变量: 文件来源clocks非空，first_record_ns为None、utc为False；信号表与内存来源clocks为空：
    相对时间时（utc为False）first_record_ns必须是整数（只能换算elapsed），绝对时间时（utc为True，B4）
    first_record_ns可以为None（只比较time、time_of_day的规则不用第一条记录）。
    """

    source: str  # 来源名。
    clocks: tuple = ()  # 各输入文件的FileClock（ASC、BLF或原始报文CSV），按来源声明的次序；信号表与内存来源为空元组。
    first_record_ns: int | None = None  # 信号表与内存来源第一条记录的分析时间（纳秒），作elapsed的零点；文件来源或还不知道时为None。
    utc: bool = False  # 信号表与内存来源的时间是绝对时间（记录的时间就是UTC时刻）时为True；文件来源与相对时间为False。
    offset_ns: int = 0  # 绝对时间的信号表与内存来源的time.offset（纳秒）：分析时间＝UTC＋offset。
    zone: tzinfo | None = None  # 绝对时间的信号表与内存来源的time.timezone；没写为None（常量须自带时区，time_of_day不能用）。
    zone_text: str | None = None  # time.timezone的原文，报错时照写；没写为None。

    def __post_init__(self) -> None:
        """核对文件换算与记录来源的写法。参数: 无。返回: None。
        异常: ValueError为文件来源带了记录来源的设置、记录来源缺第一条记录又不是绝对时间，或first_record_ns不是整数。"""
        if self.clocks and (self.first_record_ns is not None or self.utc or self.zone is not None or self.offset_ns):
            raise ValueError('a source clock with file clocks takes no settings of a signal table or memory source')
        if not self.clocks and not self.utc and self.first_record_ns is None:
            raise ValueError('a source clock needs either the file clocks, absolute times, or the time of the first record')
        if self.first_record_ns is not None and type(self.first_record_ns) is not int:
            raise ValueError('the time of the first record must be integer nanoseconds')
        if type(self.offset_ns) is not int:
            raise ValueError('the offset must be integer nanoseconds')


def source_file_specs(source: 'SourcePlan') -> tuple:
    """列出CAN来源各输入文件的读取声明，与直接导出、can convert读取的文件相同。

    参数: source (SourcePlan): 已在运行开始定下文件接法与逐文件偏移的来源（resolve_plan_file_merge之后）。
    返回: ASCSpec、BLFSpec或CANCSVSpec的元组；信号表与内存来源为空元组。异常: 无；不读文件。
    """
    from ..sources.blf import BLFSpec
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.mdf_spec import MDFSignalSpec
    from ..sources.text_can_spec import CANTextSpec
    config = source.config
    if isinstance(config, LegacyCANSpec):
        # 旧profile的BLF来源整体只有一个偏移与时区，与来源游标、直接导出为它建立的逐文件声明相同。
        return tuple(BLFSpec(path, config.offset_ns, config.timezone_offset_minutes) for path in config.input_paths)
    if isinstance(config, (CANTextSpec, MDFSignalSpec)):
        return config.inputs
    return ()


def records_source_clock(source: 'SourcePlan', first_record_ns: 'int | None' = None) -> SourceClock:
    """信号表或内存来源的记录时间（TIME-COND-01/B4）。

    参数: source (SourcePlan): 信号表或内存来源；first_record_ns (int | None): 第一条记录的分析时间（纳秒），
        规则比较了elapsed时由调用方在读到后给出；只比较time、time_of_day时可以为None。
    返回: SourceClock（clocks为空）。绝对时间时utc为True，带上time.offset与time.timezone；相对时间时只有第一条记录。
    异常: ValueError为相对时间却没有给出第一条记录；time.timezone无法解析时的PlanValidationError（配置检查时已核对过）。
    """
    from ..core.models import TimeType
    from ..planning.checks import timezone_at
    config = source.config
    if config.timebase.time_type is not TimeType.ABSOLUTE:
        return SourceClock(source.name, first_record_ns=first_record_ns)
    zone = timezone_at(source.timezone_text, f'source {source.name} time.timezone')
    return SourceClock(source.name, first_record_ns=first_record_ns, utc=True, offset_ns=config.offset_ns,
                       zone=zone, zone_text=source.timezone_text)


def read_source_clock(source: 'SourcePlan') -> SourceClock:
    """读CAN来源每个输入文件的第一条报文，得到各文件记录时间与分析时间之差。

    参数: source (SourcePlan): ASC、BLF或原始报文CSV来源，已在运行开始定下文件接法与逐文件偏移（resolve_plan_file_merge之后）。
    返回: SourceClock（clocks为各文件的FileClock）。
    异常: ValueError为信号表或内存来源（它们没有输入文件可读，用records_source_clock）；
        读取或格式错误原样传出（与正式读取相同的报错）。
    副作用: 每个文件只读第一条报文并随即关闭。
    """
    from ..can_convert_ranges import _clock
    specs = source_file_specs(source)
    if not specs:
        raise ValueError(f'source {source.name} has no CAN files; give the time of its first record instead')
    return SourceClock(source.name, tuple(_clock(spec, source) for spec in specs))


class ThresholdCuts:
    """time或elapsed的一个比较：只有一个切点，切点前后的值相反。

    不变量: cut_ns为分析时间纳秒；after为从切点起（含切点）的值，切点之前是not after。
    """

    __slots__ = (
        'comparison',  # 对应的时间比较。
        'cut_ns',  # 切点的分析时间（纳秒）。
        'after',  # 从切点起的值：>=、>为True（由假变真），<、<=为False（由真变假）。
    )

    def __init__(self, comparison: TimeComparison, threshold_ns: int) -> None:
        """按比较符定出切点。

        参数: comparison (TimeComparison): 时间比较（time或elapsed）；threshold_ns (int): 常量换算成的分析时间纳秒。
        返回: None。异常: 无。
        做法: >=与<的切点就是常量；>与<=在整数纳秒上从常量之后1纳秒起变化。
        """
        self.comparison = comparison
        self.cut_ns = threshold_ns + (1 if comparison.operator in ('gt', 'le') else 0)
        self.after = comparison.operator in ('ge', 'gt')

    def value_at(self, time_ns: int) -> bool:
        """某一分析时刻的值。参数: time_ns (int): 分析时间纳秒。返回: bool。异常: 无。"""
        return self.after if time_ns >= self.cut_ns else not self.after

    def next_cut(self, after_ns: int) -> 'tuple[int, bool] | None':
        """晚于某一时刻的下一个切点。参数: after_ns (int): 分析时间纳秒（不含）。返回: (切点纳秒, 从它起的值)，没有时为None。异常: 无。"""
        return (self.cut_ns, self.after) if self.cut_ns > after_ns else None

    def cuts(self, start_ns: int, end_ns: int) -> tuple:
        """[start_ns, end_ns)里的切点。参数: start_ns (int): 起点（含）；end_ns (int): 终点（不含）。返回: ((纳秒, 值), ...)。异常: 无。"""
        return ((self.cut_ns, self.after),) if start_ns <= self.cut_ns < end_ns else ()

    def values_at(self, times: 'np.ndarray') -> 'np.ndarray':
        """一列分析时刻上的值，逐行等于value_at（按列路径用）。

        参数: times (np.ndarray): int64分析时间纳秒数组。返回: 同长的bool数组。异常: 无。
        """
        reached = times >= self.cut_ns
        return reached if self.after else ~reached

    def cut_times(self, low_ns: int, high_ns: int, extra: int) -> list:
        """晚于low_ns的切点时刻（按列路径找候选用）：只有一个切点，晚于low_ns时就是它。

        参数: low_ns (int): 分析时间纳秒（不含）；high_ns (int): 区间终点（含），这里不用；extra (int): 终点之后还要的切点数，这里不用。
        返回: [纳秒]或[]。异常: 无。超出int64的切点永远到不了，不列出。
        """
        return [self.cut_ns] if low_ns < self.cut_ns <= _INT64_MAX else []


class _RecordMap:
    """记录的当地时间与分析时间的换算（time_of_day用）；多个文件时按“记录开始不晚于这个时刻的最后一个文件”。

    不变量: entries按来源声明的次序，每项为(该文件第一条报文的当地记录时间, 分析时间减当地记录时间)。
    """

    __slots__ = (
        'entries',  # ((第一条报文的当地记录时间纳秒, 分析时间减当地记录时间的纳秒), ...)，至少一项。
    )

    def __init__(self, entries: tuple) -> None:
        """保存换算表。参数: entries (tuple): 见类说明。返回: None。异常: 无。"""
        self.entries = entries

    def to_analysis(self, record_ns: int) -> int:
        """当地记录时间换成分析时间，与--range的日期时间端点相同（记录开始不晚于它的最后一个文件）。

        参数: record_ns (int): 当地记录时间纳秒。返回: 分析时间纳秒。异常: 无。
        """
        shift = self.entries[0][1]
        for first, item_shift in self.entries:
            if first <= record_ns:
                shift = item_shift
        return record_ns + shift

    def to_record(self, analysis_ns: int) -> int:
        """分析时间换回当地记录时间（取分析开始不晚于它的最后一个文件），只用来估计在哪一天。

        参数: analysis_ns (int): 分析时间纳秒。返回: 当地记录时间纳秒。异常: 无。
        """
        shift = self.entries[0][1]
        for first, item_shift in self.entries:
            if first + item_shift <= analysis_ns:
                shift = item_shift
        return analysis_ns - shift

    def to_record_array(self, times: 'np.ndarray') -> 'np.ndarray':
        """to_record的整列版本，逐行相同。参数: times (np.ndarray): int64分析时间纳秒数组。返回: int64当地记录时间数组。异常: 无。

        做法（TIME-COND-01/D1）: 与to_record一样按声明次序逐个文件覆盖；一批时刻通常只落在一两个文件里，
            文件的分析开始不晚于这批最早时刻时整批都取它（换成标量），晚于这批最晚时刻时整批都不取（跳过），
            只有落在这批中间的文件才逐行选，结果与逐行调用to_record相同。
        """
        if not len(times):
            return times.copy()
        low, high = int(times.min()), int(times.max())
        shift = self.entries[0][1]
        for first, item_shift in self.entries:
            start = first + item_shift
            # 整批都不早于这个文件的分析开始：都取它；整批都早于：都不取；否则逐行选。
            if start <= low:
                shift = item_shift
            elif start <= high:
                shift = np.where(start <= times, item_shift, shift)
        return times - shift


class DailyCuts:
    """time_of_day的一个比较：每天在当地记录时刻[a, b)为真，按需逐天生成切点。

    不变量: 0 <= a <= b <= 一天；a == b时永远为假，a == 0且b == 一天时永远为真，这两种情况没有切点（constant记下值）。
    每一天d有两个切点：d天零点起a处由假变真，b处由真变假（b为一天时就是次日零点）。
    """

    __slots__ = (
        'comparison',  # 对应的时间比较。
        'mapping',  # 当地记录时间与分析时间的换算。
        'start',  # 每天为真的起点（零点起的纳秒，含）。
        'end',  # 每天为真的终点（零点起的纳秒，不含）。
        'constant',  # 永远为真或永远为假时的值；有切点时为None。
        'day_cuts',  # 天序号到该天的两个切点（_day的结果），按需缓存（D1）。
        'windows',  # 天序号到(切点时刻int64数组, 从各切点起的值bool数组)：该天前两天到后一天的切点，values_at按天缓存（D1）。
    )

    def __init__(self, comparison: TimeComparison, mapping: _RecordMap) -> None:
        """按比较符定出每天为真的一段。

        参数: comparison (TimeComparison): time_of_day的比较；mapping (_RecordMap): 记录时间与分析时间的换算。
        返回: None。异常: 无。
        做法: >= C为[C, 一天)，> C为[C+1ns, 一天)，< C为[0, C)，<= C为[0, C+1ns)。
        """
        value = comparison.value_ns
        bounds = {'ge': (value, DAY_NS), 'gt': (value + 1, DAY_NS), 'lt': (0, value), 'le': (0, value + 1)}
        self.comparison, self.mapping = comparison, mapping
        self.start, self.end = bounds[comparison.operator]
        self.constant = False if self.start >= self.end else True if (self.start, self.end) == (0, DAY_NS) else None
        self.day_cuts, self.windows = {}, {}

    def _window(self, day: int) -> tuple:
        """values_at用的某一天附近的切点：该天前两天到后一天，按时间排好序，整理成数组并缓存。

        参数: day (int): 当地记录日期的天序号。返回: (切点时刻int64数组, 从各切点起的值bool数组)。异常: 无。
        说明: 每批时刻只涉及少数几天，同一天在会话里会被反复查；切点只由天序号与换算表决定，算一次即可（TIME-COND-01/D1）。
        """
        window = self.windows.get(day)
        if window is None:
            cuts = sorted(cut for index in range(day - 2, day + 2) for cut in self._day(index))
            # 超出int64的切点截到边界：分析时间都在int64内，比较结果不变。
            moments = np.array([min(max(cut[0], -_INT64_MAX - 1), _INT64_MAX) for cut in cuts], dtype=np.int64)
            window = self.windows[day] = (moments, np.array([cut[1] for cut in cuts], dtype=bool))
        return window

    def _day(self, day: int) -> tuple:
        """第day天（当地记录日期，自1970-01-01数起）的两个切点。参数: day (int): 天序号。返回: ((纳秒, True), (纳秒, False))。异常: 无。

        说明: 同一天会被各批反复问到，结果只由天序号与换算表决定，算过的按天缓存（TIME-COND-01/D1）。
        """
        found = self.day_cuts.get(day)
        if found is None:
            base = day * DAY_NS
            found = self.day_cuts[day] = ((self.mapping.to_analysis(base + self.start), True), (self.mapping.to_analysis(base + self.end), False))
        return found

    def _around(self, time_ns: int, before: int, after: int) -> list:
        """某一时刻所在天前后几天的切点。

        参数: time_ns (int): 分析时间纳秒；before (int): 往前看几天；after (int): 往后看几天。
        返回: [(纳秒, 值), ...]，按时间排好序。异常: 无。
        """
        day = self.mapping.to_record(time_ns) // DAY_NS
        return sorted(cut for index in range(day - before, day + after + 1) for cut in self._day(index))

    def value_at(self, time_ns: int) -> bool:
        """某一分析时刻的值：不晚于它的最后一个切点给出的值。参数: time_ns (int): 分析时间纳秒。返回: bool。异常: 无。"""
        if self.constant is not None:
            return self.constant
        earlier = [cut for cut in self._around(time_ns, 2, 1) if cut[0] <= time_ns]
        return earlier[-1][1]

    def next_cut(self, after_ns: int) -> 'tuple[int, bool] | None':
        """晚于某一时刻的下一个切点，只看它前后几天。

        参数: after_ns (int): 分析时间纳秒（不含）。返回: (切点纳秒, 从它起的值)；永远为真或为假时为None。异常: 无。
        """
        if self.constant is not None:
            return None
        return next(cut for cut in self._around(after_ns, 1, 2) if cut[0] > after_ns)

    def cuts(self, start_ns: int, end_ns: int) -> tuple:
        """[start_ns, end_ns)里的切点，只生成这段时间涉及的几天。

        参数: start_ns (int): 起点（含）；end_ns (int): 终点（不含）。返回: ((纳秒, 值), ...)，按时间排好序。异常: 无。
        """
        if self.constant is not None or end_ns <= start_ns:
            return ()
        first = self.mapping.to_record(start_ns) // DAY_NS - 1
        last = self.mapping.to_record(end_ns - 1) // DAY_NS + 1
        return tuple(sorted(cut for day in range(first, last + 1) for cut in self._day(day) if start_ns <= cut[0] < end_ns))

    def values_at(self, times: 'np.ndarray') -> 'np.ndarray':
        """一列分析时刻上的值，逐行等于value_at（按列路径用）。

        参数: times (np.ndarray): int64分析时间纳秒数组。返回: 同长的bool数组。异常: 无。
        做法: 与value_at相同——每行先估出所在的当地记录日期，取那天前两天到后一天的切点，看不晚于该时刻的最后一个；
            一批时刻只跨少数几天，按天分组整列查找。
        """
        if self.constant is not None:
            return np.full(len(times), self.constant, dtype=bool)
        if not len(times):
            return np.zeros(0, dtype=bool)
        days = self.mapping.to_record_array(times) // DAY_NS
        first, last = int(days.min()), int(days.max())
        if first == last:
            # 整批在同一天（通常如此）：不必分组。不晚于该时刻的最后一个切点；同一时刻有两个切点时取排在后面的，与value_at相同。
            moments, values = self._window(first)
            return values[np.searchsorted(moments, times, side='right') - 1]
        result = np.zeros(len(times), dtype=bool)
        for day in np.unique(days).tolist():
            rows = np.flatnonzero(days == day)
            moments, values = self._window(day)
            place = np.searchsorted(moments, times[rows], side='right') - 1
            result[rows] = values[place]
        return result

    def cut_times(self, low_ns: int, high_ns: int, extra: int) -> list:
        """晚于low_ns的切点时刻：到high_ns所在的那天为止的全部，再加high_ns之后至少extra个（按列路径找候选用）。

        参数: low_ns (int): 分析时间纳秒（不含）；high_ns (int): 区间终点（含）；extra (int): 终点之后至少还要的切点数。
        返回: 升序的纳秒list；永远为真或为假时为空list。异常: 无。只生成这几天，不展开整个会话。
        """
        if self.constant is not None:
            return []
        first = self.mapping.to_record(low_ns) // DAY_NS - 1
        # 每天两个切点：high_ns所在天之后再多看extra // 2 + 2天，足够给出终点之后的extra个切点。
        last = self.mapping.to_record(high_ns) // DAY_NS + extra // 2 + 2
        return sorted(cut[0] for day in range(first, last + 1) for cut in self._day(day) if low_ns < cut[0] <= _INT64_MAX)


@dataclass(frozen=True)
class TimeCut:
    """一个切点：分析时刻、哪个比较、从这一刻起的值（True为由假变真，False为由真变假）。"""

    time_ns: int  # 切点的分析时间（纳秒）。
    comparison: TimeComparison  # 在这一刻变化的时间比较。
    value: bool  # 从这一刻起该比较的值。


class RuleTimeCuts:
    """一条规则全部时间比较的切点；相同写法的比较共用一个切点对象。

    不变量: by_comparison的键是规则里出现过的每个TimeComparison，次序为第一次出现的次序。
    """

    __slots__ = (
        'by_comparison',  # TimeComparison到ThresholdCuts或DailyCuts。
    )

    def __init__(self, by_comparison: dict) -> None:
        """保存各比较的切点。参数: by_comparison (dict): 见类说明。返回: None。异常: 无。"""
        self.by_comparison = by_comparison

    def value_at(self, comparison: TimeComparison, time_ns: int) -> bool:
        """某个比较在某一时刻的值。参数: comparison (TimeComparison): 规则里的比较；time_ns (int): 分析时间纳秒。返回: bool。
        异常: KeyError为比较不属于这条规则。"""
        return self.by_comparison[comparison].value_at(time_ns)

    def next_cut(self, after_ns: int) -> 'int | None':
        """晚于某一时刻、规则里任一比较的下一个切点。参数: after_ns (int): 分析时间纳秒（不含）。返回: 纳秒，没有时为None。异常: 无。"""
        found = [cut[0] for cut in (item.next_cut(after_ns) for item in self.by_comparison.values()) if cut is not None]
        return min(found) if found else None

    def values_at(self, comparison: TimeComparison, times: 'np.ndarray') -> 'np.ndarray':
        """某个比较在一列分析时刻上的值（按列路径用），逐行等于value_at。

        参数: comparison (TimeComparison): 规则里的比较；times (np.ndarray): int64分析时间纳秒数组。返回: bool数组。
        异常: KeyError为比较不属于这条规则。
        """
        return self.by_comparison[comparison].values_at(times)

    def changes_at(self, times: 'np.ndarray') -> 'np.ndarray':
        """一列分析时刻上，是否有比较恰在该时刻变值（time_change_at的整列版本）。

        参数: times (np.ndarray): int64分析时间纳秒数组。返回: bool数组。异常: 无。
        """
        changed = np.zeros(len(times), dtype=bool)
        for item in self.by_comparison.values():
            changed |= item.values_at(times) != item.values_at(times - 1)
        return changed

    def cut_times(self, low_ns: int, high_ns: int, extra: int) -> 'np.ndarray':
        """全部比较晚于low_ns的切点时刻，去重排好：到high_ns为止的全部，再加之后至少extra个。

        参数: low_ns (int): 分析时间纳秒（不含）；high_ns (int): 区间终点（含）；extra (int): 终点之后至少还要的切点数。
        返回: 升序、去重的int64数组。异常: 无。
        用途: 按列路径给每一行找“它之后的前extra个切点”，与逐组路径一个个调用next_cut得到的相同。
        """
        found = set()
        for item in self.by_comparison.values():
            found.update(item.cut_times(low_ns, high_ns, extra))
        return np.array(sorted(found), dtype=np.int64)

    def cuts(self, start_ns: int, end_ns: int) -> tuple:
        """[start_ns, end_ns)里全部比较的切点，按时间排好序（同一时刻按比较第一次出现的次序）。

        参数: start_ns (int): 起点（含）；end_ns (int): 终点（不含）。返回: TimeCut元组。异常: 无。
        """
        order = {comparison: index for index, comparison in enumerate(self.by_comparison)}
        items = [TimeCut(time_ns, comparison, value) for comparison, item in self.by_comparison.items()
                 for time_ns, value in item.cuts(start_ns, end_ns)]
        return tuple(sorted(items, key=lambda cut: (cut.time_ns, order[cut.comparison])))


def rule_time_cuts(comparisons: tuple, clock: SourceClock, where: str) -> RuleTimeCuts:
    """换算一条规则的全部时间比较。

    参数: comparisons (tuple): 规则的TimeComparison（RulePlan.time_comparisons）；clock (SourceClock): 规则time_source的记录时间；
        where (str): 报错位置，例如'$.rules[0]'。
    返回: RuleTimeCuts。
    异常: PlanValidationError为常量与文件不符（来源没有日期、文件没有报文、文件不在输入里等，与--range相同的报错），
        或相对时间的信号表、内存来源比较time、time_of_day；绝对时间的这种来源常量没有时区、来源也没写time.timezone，
        或time_of_day遇到没写或不是固定偏移的time.timezone（这几种配置检查时已报错）。
    """
    by_comparison = {}
    for comparison in comparisons:
        if comparison not in by_comparison:
            by_comparison[comparison] = comparison_cuts(comparison, clock, where)
    return RuleTimeCuts(by_comparison)


def comparison_cuts(comparison: TimeComparison, clock: SourceClock, where: str) -> 'ThresholdCuts | DailyCuts':
    """换算一个时间比较。

    参数: comparison (TimeComparison): 时间比较；clock (SourceClock): 来源的记录时间；where (str): 报错位置。
    返回: time与elapsed为ThresholdCuts，time_of_day为DailyCuts。
    异常: PlanValidationError同rule_time_cuts。
    """
    if comparison.kind == 'elapsed':
        return ThresholdCuts(comparison, elapsed_zero(clock, where) + comparison.value_ns)
    if not clock.clocks:
        # 信号表与内存来源（B4）：绝对时间时记录的时间就是UTC时刻；相对时间没有日期（配置检查时已报错，这里是保险）。
        if not clock.utc:
            raise PlanValidationError(where, f'{comparison.kind} needs dates and times, but the times of source {clock.source} are relative: '
                                      "they count from the source's own start and have no date; compare elapsed instead")
        if comparison.kind == 'time':
            return ThresholdCuts(comparison, _utc_time(comparison.text, clock, where) + clock.offset_ns)
        return DailyCuts(comparison, _utc_day_map(clock, where))
    if comparison.kind == 'time':
        if comparison.form == 'datetime' or comparison.form == 'clock':
            _require_dates(clock, 'time', where)
        return ThresholdCuts(comparison, _bound(comparison.text, clock.clocks, None, where)[0])
    return DailyCuts(comparison, _record_map(clock, where))


def elapsed_zero(clock: SourceClock, where: str) -> int:
    """elapsed的零点（分析时间纳秒）。

    参数: clock (SourceClock): 来源的记录时间；where (str): 报错位置。
    返回: ASC、BLF为各文件“报文自带秒数为0”的时刻（日期行、文件头；没有日期行的ASC为文件开头）里最早的；
        原始报文CSV为各文件第一条报文里最早的；信号表与内存来源为第一条记录。
    异常: PlanValidationError为来源的文件都没有报文。
    """
    if not clock.clocks:
        if clock.first_record_ns is None:
            # 只比较time、time_of_day的规则不等第一条记录；比较了elapsed的规则一定在读到后才换算（B4）。
            raise ValueError(f'elapsed of source {clock.source} needs the time of its first record')
        return clock.first_record_ns
    known = [item for item in clock.clocks if item.shift_ns is not None]
    if not known:
        raise PlanValidationError(where, f'the input files of source {clock.source} have no frames, so elapsed has no start')
    if all(item.kind == 'csv' for item in known):
        return min(item.first_ns + item.shift_ns for item in known)
    return min(item.stamp_origin_ns + item.shift_ns for item in known)


def _require_dates(clock: SourceClock, kind: str, where: str) -> None:
    """ASC、BLF来源要比较日期时间或时刻时，每个有报文的文件都须记有日期（ASC日期行、BLF文件头）。

    参数: clock (SourceClock): 来源的记录时间；kind (str): 'time'或'time_of_day'（报错用）；where (str): 报错位置。
    返回: None。异常: PlanValidationError为没有文件有报文，或有的文件没有日期。原始报文CSV不在这里核对。
    """
    known = [item for item in clock.clocks if item.shift_ns is not None]
    if all(item.kind == 'csv' for item in clock.clocks):
        return
    if not known:
        raise PlanValidationError(where, f'the input files of source {clock.source} have no frames, so {kind} cannot be placed')
    undated = [item.path.name for item in known if item.form != 'datetime']
    if undated:
        what = 'a date and time' if kind == 'time' else 'a time of day'
        raise PlanValidationError(where, f'{", ".join(undated[:10])} {"has" if len(undated) == 1 else "have"} no date (no ASC date line), '
                                  f'so {kind} cannot use {what}; write "FILE@SECONDS" with time, or compare elapsed (seconds since the recording started)')


def _record_map(clock: SourceClock, where: str) -> _RecordMap:
    """建立time_of_day用的当地记录时间换算。

    参数: clock (SourceClock): 来源的记录时间（有文件）；where (str): 报错位置。
    返回: _RecordMap。
    异常: PlanValidationError为来源没有日期（ASC没有日期行）、文件都没有报文、原始报文CSV是数字时间戳或ISO时间列没有时区。
    """
    if all(item.kind == 'csv' for item in clock.clocks):
        known = [item for item in clock.clocks if item.shift_ns is not None]
        if not known:
            raise PlanValidationError(where, f'the input files of source {clock.source} have no frames, so time_of_day cannot be placed')
        form, shift, zone = known[0].form, known[0].shift_ns, known[0].zone
        if form == 'time':
            # 只记时刻的时间列：记录时间就是当天零点起的纳秒（跨午夜按来源的规则加一天），与--range相同只用一个时差。
            return _RecordMap(tuple((item.first_ns, shift) for item in known))
        if form == 'datetime' and zone is not None:
            # ISO时间列读成UTC：当地时间 = UTC + 时区；分析时间 = 当地时间 − 时区 + 时差。
            zone_ns = zone * 60 * 10**9
            return _RecordMap(tuple((item.first_ns + zone_ns, shift - zone_ns) for item in known))
        raise PlanValidationError(where, f'the time column of source {clock.source} has no local time of day (numeric timestamps, '
                                  'or ISO times without a time zone of the source); compare elapsed instead')
    _require_dates(clock, 'time_of_day', where)
    return _RecordMap(tuple((item.first_ns, item.shift_ns) for item in clock.clocks
                            if item.shift_ns is not None and item.form == 'datetime'))


def _utc_time(text: str, clock: SourceClock, where: str) -> int:
    """绝对时间的信号表、内存来源：带日期的日期时间常量换成UTC纳秒（还没加time.offset）。

    参数: text (str): 常量，例如2026-07-03 15:59:13+08:00或2026-07-03 3:59:13 pm；clock (SourceClock): 来源的记录时间（utc为True）；
        where (str): 报错位置。
    返回: UTC纳秒。
    异常: PlanValidationError为不是带日期的日期时间，或常量没有时区而来源也没写time.timezone（配置检查时已核对过）。
    做法: 常量写了时区以常量为准；没写按来源的time.timezone——固定时区直接减偏移，地区名按该地当天的偏移（与读取不带时区的
        ISO时间相同，用datetime与tzinfo计算）。
    """
    from ..can_convert_ranges import _date_time
    found = _date_time(text, where)
    if found is None:
        raise PlanValidationError(where, f'"{text}" is not a date and time; write one such as 2026-07-03 15:59:13+08:00')
    local, minutes = found
    if minutes is not None:
        return local - minutes * 60 * 10**9
    if clock.zone is None:
        raise PlanValidationError(where, f'"{text}" has no time zone, and source {clock.source} sets no time.timezone, '
                                  'so the moment it means is not known')
    fixed = clock.zone.utcoffset(None)
    if fixed is None:
        # 地区名：按这个当地时刻在该地的偏移换算（整秒部分交给datetime，纳秒小数照加）。
        seconds, fraction = divmod(local, 10**9)
        moment = (datetime(1970, 1, 1) + timedelta(seconds=seconds)).replace(tzinfo=clock.zone)
        fixed = moment.utcoffset()
    return local - (fixed // timedelta(microseconds=1)) * 1000


def _utc_day_map(clock: SourceClock, where: str) -> _RecordMap:
    """绝对时间的信号表、内存来源：time_of_day用的当地时间换算（当地时间＝UTC＋时区，分析时间＝UTC＋offset）。

    参数: clock (SourceClock): 来源的记录时间（utc为True）；where (str): 报错位置。
    返回: 只有一项的_RecordMap（全程同一个差值）。
    异常: PlanValidationError为来源没写time.timezone，或写的是地区名（偏移随季节变化，配置检查时已核对过）。
    """
    fixed = None if clock.zone is None else clock.zone.utcoffset(None)
    if fixed is None:
        raise PlanValidationError(where, f'time_of_day needs a fixed time zone (UTC or ±HH:MM) on source {clock.source}; '
                                  f'its time.timezone is {clock.zone_text or "not set"}')
    zone_ns = (fixed // timedelta(microseconds=1)) * 1000
    return _RecordMap(((0, clock.offset_ns - zone_ns),))
