"""留下报告里要画曲线的信号的整段取值（HTML-REPORT-01/E2）。

2026-12-28 | [school] liuyaoze。HTML-REPORT-01/E，方案见Docs/Plans/HTML-REPORT-01.md第七节“数据怎么来”。

要解决的问题: 事件要等分析结束才知道起止，画事件前后那一段曲线时输入已经读完；重读输入太慢，所以读取时顺手把被画信号的取值留在本次的临时文件夹里。
输入: 计划（curve_choice据它定下留哪些信号），以及读取过程交来的取值——整批处理时是整列（observe_columns），逐组处理时是一个个时间组（observe_group）。
输出: 每个信号一个二进制文件，每次取值占17个字节，依次为时刻（int64，分析时间的纳秒）、取值（float64）、是否有效（1个字节，0或1），没有文件头；
    写报告时用read按时间取出一段，或用chunks从头到尾分块读。
处理步骤:
    1. 计划定下以后，curve_choice列出要留的信号；其中只有曲线用到、分析用不到的，由读取会话一并读进来；
    2. 一个信号第一次有数据时占一块缓冲，交来的取值照先后填进去，满了就整块追加到文件；
    3. 读取结束后close写完余下的部分，关闭文件、交还内存；文件留着，写报告时用；
    4. 结果关闭时discard删掉文件，随后本次的临时文件夹整个删除。
约束:
- 曲线不能让原本能完成的分析失败：缓冲与文件按“可让出的数据”占额度（results/budget.py），额度不够、分析要用额度、或写文件出错时，
  give_up立即停下、交还额度、删掉已留的文件，并把原因记在problem里；报告里不画曲线、写明原因，分析照常。
- 取值只用来画图：整数、布尔、状态码都转成float64，绝对值超过2的53次方的整数会丢掉末几位；状态类信号存的是文字在它的取值表里的序号（labels）。
- 无效的一次取值也留一条（曲线在那里断开），它的取值没有意义，不能使用。同一时刻的几次取值照到达的先后都留着，画的时候用最后一条。
- 只在写报告、画曲线、又有规则时才建立，不需要时这个模块也不加载。
"""

from array import array
from collections.abc import Collection, Iterator
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ..core.models import SignalDType
from ..results.budget import _close_file_handle
from ..results.errors import ResultClosedError
from .history import _metadata_bytes

# 文件里的一条取值；三项紧挨着放，正好17个字节，不按8字节对齐。
CURVE_RECORD = np.dtype([('time_ns', '<i8'), ('value', '<f8'), ('valid', 'u1')])
BUFFER_BYTES = 1 << 20  # 每个信号在内存里至多留多少字节，满了就写进文件。
TOTAL_BYTES = 1 << 25  # 全部信号的缓冲合计至多多少字节，与写MF4时相同；信号多时每个信号的缓冲变小，但不少于16 KiB。
MARK_ROWS = 1024  # 每隔多少条记一次时刻，取一段时不用从头找。
GROUP_ROWS = 1024  # 逐组处理时，一个信号攒够多少条才写进缓冲。

# 停下来的原因：给give_up的代号，与写进报告的英文。
_PROBLEMS = {'memory': 'The memory budget (execution.memory_budget_bytes) left no room for the curve data.',
             'disk': 'The temporary disk budget (execution.spool_quota_bytes) left no room for the curve data.',
             'file': 'The curve data could not be written to the temporary folder: {}.'}


class CurveChoice(NamedTuple):
    """一次运行要留哪些信号。"""

    names: tuple  # 要留的信号名，先后照配置；一个都没有时不建取数对象。
    added: frozenset  # 其中分析本身用不到、只为曲线多读的。
    notes: tuple  # extra_signals里有的信号这次画不了时，各说明一句（英文）。


def curve_choice(plan: 'AnalysisPlan', requirements: 'InputRequirements') -> CurveChoice:
    """按计划定下要留哪些信号：各规则的全部条件用到的原始信号，加上配置里extra_signals列的。

    参数: plan (AnalysisPlan): 本次运行实际使用的计划；requirements (InputRequirements): 它的读取需求。
    返回: CurveChoice；没有规则，或规则与extra_signals都没有用到信号时names为空。异常: 无。
    条件写在派生量上时，它的依赖已经是用到的原始信号；写在处理后的信号上时，换成它处理的那个原始信号。
    分析用不到的信号要多读进来，但不能改变分析走哪条路、看到多长的数据、算出什么，所以下面几种情况不读、写明原因：
        1. 它所在的来源本来就没有信号要读（例如只作逐报文累计，或整个来源没有用到）；
        2. 它只当时钟用：分析只要它的更新时刻，改成读取值会多出同刻取值的核对；
        3. 打开了逐条追溯或完整性核对：多读的信号会多出追溯记录。
    """
    from ..planning.transforms import physical_dependencies
    if not plan.rules:
        return CurveChoice((), frozenset(), ())
    extra = frozenset(plan.outputs.report_options.extra_signals)
    wanted = set(physical_dependencies(plan, tuple(name for rule in plan.rules for expression in rule.expressions for name in expression.dependencies)))
    # 分析已经在读取值的信号（参与计算或要导出），与只要更新时刻的信号。
    valued = {name for source in requirements.sources for name in source.ordinary_sample_aliases}
    clocks = {name for source in requirements.sources for name in source.clock_aliases} - valued
    sources = {item.definition.source for item in plan.signals if item.definition.name in valued | clocks}
    traced = plan.diagnostics.trace or plan.diagnostics.integrity
    added, notes = set(), []
    for item in plan.signals:
        name, source = item.definition.name, item.definition.source
        if name not in extra or name in wanted:
            continue
        if name not in valued:
            reason = (f'the analysis reads no signals from its source {source}' if source not in sources else
                      'the analysis uses only its update times' if name in clocks else
                      'the analysis does not use it, and no other signals are read while detailed trace or integrity diagnostics is on' if traced else None)
            if reason is not None:
                notes.append(f'{name} is not drawn: {reason}.')
                continue
            added.add(name)
        wanted.add(name)
    return CurveChoice(tuple(item.definition.name for item in plan.signals if item.definition.name in wanted), frozenset(added), tuple(notes))


class _Track:
    """一个信号的缓冲、文件与计数。"""

    __slots__ = ('path',  # 文件位置；一次取值也没有时不建文件。
                 'file',  # 正在写的文件；还没写过或已关闭时为None。
                 'buffer',  # 缓冲（CURVE_RECORD数组）；还没有数据或已交还时为None。
                 'used',  # 缓冲里已填的条数。
                 'written',  # 已写进文件的条数。
                 'marks',  # 文件里每隔若干条的时刻，每次写文件时追加一个数组；取一段时用它找位置。
                 'codes',  # 状态文字到序号；不是状态类信号时为None。
                 'times', 'values', 'flags')  # 逐组处理时攒着还没进缓冲的时刻、取值、是否有效。

    def __init__(self, path: Path, labels: tuple) -> None:
        """登记文件位置与状态文字，不建文件、不分配缓冲。

        参数: path (Path): 这个信号的文件；labels (tuple): 取值表里的文字，先后即序号；不是取值表信号时为空。
        返回: None。异常: 无。
        """
        self.path, self.file, self.buffer, self.used, self.written, self.marks = path, None, None, 0, 0, []
        self.codes = {label: index for index, label in enumerate(labels)} if labels else None
        self.times, self.values, self.flags = array('q'), array('d'), bytearray()


class CurveCapture:
    """拥有被画信号的缓冲与文件；文件所在的文件夹属于本次运行的临时文件夹。

    状态: 建立后收数据；close以后只读；problem不为None时已经放弃、文件已删，此后收到的数据都不留。
    """

    def __init__(self, budget: 'ResourceBudget', folder: Path, definitions: tuple, added: frozenset = frozenset(), *,
                 buffer_bytes: 'int | None' = None) -> None:
        """登记要留下的信号，建好放文件的文件夹。

        参数:
            budget (ResourceBudget): 本次运行的资源预算。
            folder (Path): 放这些文件的新文件夹，上一级已经存在。
            definitions (tuple): 要留的信号的定义（SignalDefinition），名称不重复，先后即画图的先后。
            added (frozenset): 其中分析本身用不到、只为曲线多读的信号名。
            buffer_bytes (int | None): 每个信号的缓冲字节数；None为按信号个数定，测试用小的值核对分多次写出。
        返回: None。异常: ValueError为缓冲放不下一条取值，或预算里已经登记过一个。额度不够、文件夹建不成时不报错，记在problem里。
        """
        share = max(1 << 14, min(BUFFER_BYTES, TOTAL_BYTES // max(len(definitions), 1))) if buffer_bytes is None else buffer_bytes
        rows = share // CURVE_RECORD.itemsize
        if not rows:
            raise ValueError(f'The curve buffer must hold at least one value ({CURVE_RECORD.itemsize} bytes)')
        # 缓冲的条数取成间隔的整数倍，文件里每隔_step条正好有一个登记的时刻。
        self._step = min(MARK_ROWS, rows)
        self._rows = rows - rows % self._step
        self._budget, self._ram, self._spool = budget, 0, 0
        self._closed, self._dropped, self.problem = False, False, None
        self.names = tuple(item.name for item in definitions)  # 要留的信号名，先后即画图的先后。
        self.added = added  # 只为曲线多读的信号名；它们在读取、归组处的说明也由这里登记，不占分析的预算。
        # 状态类信号的文字，先后即文件里的序号；布尔量也当两个状态画。数值信号为空。
        self.labels = {item.name: tuple(dict.fromkeys(label for _, label in item.choices)) if item.dtype is SignalDType.ENUM
                       else ('false', 'true') if item.dtype is SignalDType.BOOL else () for item in definitions}
        # 文件名用编号：信号名可以含文件名里不能用的字符。
        self._tracks = {item.name: _Track(folder / f'{index:05d}.bin', self.labels[item.name] if item.dtype is SignalDType.ENUM else ())
                        for index, item in enumerate(definitions)}
        budget.attach_spare(self)
        if not self._take(ram=16384 + 4096 * len(definitions) + 96 * _metadata_bytes(tuple(item for item in definitions if item.name in added))):
            return
        try:
            folder.mkdir()
        except OSError as error:
            self.give_up('file', error)

    @property
    def closed(self) -> bool:
        """缓冲与写文件的句柄是否都已交还。参数: 无。返回: bool。异常: 无。"""
        return self._closed

    @property
    def usable(self) -> bool:
        """数据还在不在。参数: 无。返回: bool，放弃了、或已经删掉时为False。异常: 无。"""
        return not self._dropped

    def count(self, name: str) -> int:
        """一个信号留下了几次取值，含无效的。参数: name (str): 信号名。返回: int。异常: KeyError为没有登记的信号。"""
        track = self._tracks[name]
        return track.written + track.used + len(track.times)

    def _take(self, ram: int = 0, spool: int = 0) -> bool:
        """占额度，不够时放弃曲线。参数: ram (int): 内存字节数；spool (int): 暂存字节数。返回: bool，占到了为True。异常: 无。"""
        if not self._budget.try_spare(ram, spool):
            self.give_up('memory' if ram else 'disk')
            return False
        self._ram, self._spool = self._ram + ram, self._spool + spool
        return True

    def observe_columns(self, columns: list) -> None:
        """接收一批整列更新，照交来的先后追加。

        参数: columns (list): (信号名, 时刻, 是否有效, 取值)，后三项是等长的数组，时刻不降；同一个信号可以出现多次，先后即到达的先后。
        返回: None。异常: ResultClosedError为已关闭；KeyError为没有登记的信号。额度不够、写文件出错时不报错，见give_up。
        """
        if self._closed:
            raise ResultClosedError('The curve data is already closed')
        for name, times, valid, values in columns:
            if self._dropped:
                return
            self._append(self._tracks[name], times, valid, values)

    def observe_group(self, time_ns: int, samples: 'Collection') -> None:
        """逐组处理时接收一个时间组，留下其中要画的信号；攒够一批才写进缓冲。

        参数: time_ns (int): 这一组的分析时间；samples (Collection): 组里的全部样本（DecodedSignalRecord），照到达的先后。
        返回: None。异常: ResultClosedError为已关闭。
        """
        if self._closed:
            raise ResultClosedError('The curve data is already closed')
        for sample in samples:
            track = self._tracks.get(sample.name)
            if track is None or self._dropped:
                continue
            value = sample.value
            track.times.append(time_ns)
            track.flags.append(value.valid)
            track.values.append(0.0 if not value.valid else value.value if track.codes is None else track.codes[value.value])
            if len(track.times) == GROUP_ROWS:
                self._settle(track)

    def _settle(self, track: _Track) -> None:
        """把逐组处理攒着的取值写进缓冲。参数: track (_Track): 哪个信号。返回: None。异常: 无。"""
        times, values, flags, track.times, track.values, track.flags = track.times, track.values, track.flags, array('q'), array('d'), bytearray()
        if times:
            self._append(track, np.frombuffer(times, np.int64), np.frombuffer(flags, np.uint8), np.frombuffer(values, np.float64))

    def _append(self, track: _Track, times: np.ndarray, valid: np.ndarray, values: np.ndarray) -> None:
        """把一段取值填进缓冲，满了就写进文件。

        参数: track (_Track): 哪个信号；times (np.ndarray): 时刻；valid (np.ndarray): 是否有效；values (np.ndarray): 取值，不是浮点数时在这里转成float64。
        返回: None。异常: 无；占不到缓冲或写不出时放弃曲线。
        """
        start, count = 0, len(times)
        if count and track.buffer is None:
            if not self._take(ram=self._rows * CURVE_RECORD.itemsize):
                return
            track.buffer = np.empty(self._rows, dtype=CURVE_RECORD)
        while start < count:
            stop = min(count, start + self._rows - track.used)
            part = track.buffer[track.used:track.used + stop - start]
            part['time_ns'], part['value'], part['valid'] = times[start:stop], values[start:stop], valid[start:stop]
            track.used += stop - start
            start = stop
            if track.used == self._rows and not self._flush(track):
                return

    def _flush(self, track: _Track) -> bool:
        """把一个信号缓冲里的取值追加到它的文件，第一次写时建立文件。

        参数: track (_Track): 要写的信号，缓冲里至少有一条。返回: bool，写成了为True；额度不够或写不出时放弃曲线，为False。异常: 无。
        """
        rows = track.buffer[:track.used]
        payload = rows.view(np.uint8)
        if not self._take(spool=payload.nbytes):
            return False
        try:
            if track.file is None:
                # 缓冲已经是整块，不再经过文件对象自己的一层缓冲；'xb'保证不覆盖已有的文件。
                track.file = track.path.open('xb', buffering=0)
            if track.file.write(payload) != payload.nbytes:
                raise OSError('the disk did not take all of it')
        except OSError as error:
            self.give_up('file', error)
            return False
        track.marks.append(rows['time_ns'][::self._step].copy())
        track.written += track.used
        track.used = 0
        return True

    def close(self) -> None:
        """读取结束：写完余下的取值，关闭文件，交还缓冲占的内存；文件留着给报告用。可以重复调用。

        参数: 无。返回: None。异常: 关闭句柄的原错误，可以再次调用；写不出时不报错，放弃曲线。
        """
        if self._closed:
            return
        for track in self._tracks.values():
            if not self._dropped:
                self._settle(track)
            if not self._dropped and track.used:
                self._flush(track)
        for track in self._tracks.values():
            self._release(track)
        self._budget.return_spare(ram=self._ram)
        self._ram = 0
        self._closed = True

    @staticmethod
    def _release(track: _Track) -> None:
        """关闭一个信号正在写的文件，放开缓冲。参数: track (_Track): 哪个信号。返回: None。异常: 关闭句柄的原错误，句柄留着以便再关。"""
        track.buffer = None
        track.used = 0
        if track.file is not None:
            _close_file_handle(track.file)
            track.file = None

    def give_up(self, reason: str, error: 'BaseException | None' = None) -> None:
        """放弃曲线：记下原因，交还全部额度，删掉已留的文件；此后收到的数据都不留。

        参数: reason (str): memory为内存不够，disk为暂存额度不够，file为写文件出错；error (BaseException | None): 写文件出错时的原错误。
        返回: None。异常: 无：分析可能正等着用这里交还的额度，删不掉的文件随本次的临时文件夹删除。已经放弃过时只交还额度。
        """
        if self.problem is None:
            self.problem = _PROBLEMS[reason].format(getattr(error, 'strerror', None) or error or type(error).__name__)
        self.discard()

    def discard(self) -> None:
        """删掉留下的文件，交还额度；可以重复调用。参数: 无。返回: None。异常: 无，删不掉的文件随本次的临时文件夹删除。"""
        self._dropped = True
        for track in self._tracks.values():
            try:
                self._release(track)
                track.path.unlink(missing_ok=True)
            except OSError:
                # 句柄还开着的由close再关；文件由临时文件夹的清理负责。
                pass
        self._budget.return_spare(self._ram, self._spool)
        self._ram = self._spool = 0

    def reader(self) -> 'CurveReader':
        """打开已经写完的文件供画图。参数: 无。返回: CurveReader，用with关闭。异常: ResultClosedError为还没有close，或数据已经不在了。"""
        if not self._closed or not self.usable:
            raise ResultClosedError('The curve data is not ready or was removed')
        return CurveReader(self._tracks, self._step)


class CurveReader:
    """读留下的取值；同一个信号只打开一次文件，用完一起关。"""

    def __init__(self, tracks: dict, step: int) -> None:
        """参数: tracks (dict): 信号名到_Track，都已写完；step (int): marks里相邻两个时刻隔多少条。返回: None。异常: 无，文件用到时才打开。"""
        self._tracks, self._step, self._files, self._marks = tracks, step, {}, {}

    def __enter__(self) -> 'CurveReader':
        """参数: 无。返回: 自己。异常: 无。"""
        return self

    def __exit__(self, kind: object, error: object, trace: object) -> None:
        """关闭打开过的文件。参数: kind (object): 异常类型；error (object): 异常；trace (object): 回溯。返回: None，不吞异常。异常: 关闭错误。"""
        while self._files:
            self._files.popitem()[1].close()

    def _load(self, name: str, start: int, stop: int) -> np.ndarray:
        """读出第start到stop条。参数: name (str): 信号名；start (int): 第一条；stop (int): 末尾，不含。返回: CURVE_RECORD数组。异常: OSError为读不出。"""
        rows = np.empty(max(stop - start, 0), dtype=CURVE_RECORD)
        if len(rows):
            file = self._files.get(name)
            if file is None:
                file = self._files[name] = self._tracks[name].path.open('rb', buffering=0)
            file.seek(start * CURVE_RECORD.itemsize)
            if file.readinto(rows.view(np.uint8)) != rows.nbytes:
                raise OSError('The curve data in the temporary folder is shorter than expected')
        return rows

    def between(self, name: str, start_ns: int, end_ns: int) -> np.ndarray:
        """一段时间里的取值，连同开始之前（含开始那一刻）的最后一次。

        参数: name (str): 信号名；start_ns (int): 开始；end_ns (int): 结束，正好在这一刻的取值也要。
        返回: CURVE_RECORD数组，时刻不降；开始之前没有取值时从第一条起，都没有时为空。异常: KeyError、OSError。
        """
        track = self._tracks[name]
        marks = self._marks.get(name)
        if marks is None:
            marks = self._marks[name] = np.concatenate(track.marks) if track.marks else np.zeros(0, np.int64)
        # 开始之前的最后一次取值，在“登记的时刻不晚于开始”的最后一段里。
        first = max(int(np.searchsorted(marks, start_ns, 'right')) - 1, 0) * self._step
        rows = self._load(name, first, min(int(np.searchsorted(marks, end_ns, 'right')) * self._step, track.written))
        times = rows['time_ns']
        return rows[max(int(np.searchsorted(times, start_ns, 'right')) - 1, 0):int(np.searchsorted(times, end_ns, 'right'))]

    def chunks(self, name: str, rows: int = 1 << 16) -> 'Iterator[np.ndarray]':
        """从头到尾分块读一个信号。参数: name (str): 信号名；rows (int): 一块多少条。返回: CURVE_RECORD数组的迭代器。异常: KeyError、OSError。"""
        total = self._tracks[name].written
        for start in range(0, total, rows):
            yield self._load(name, start, min(start + rows, total))
