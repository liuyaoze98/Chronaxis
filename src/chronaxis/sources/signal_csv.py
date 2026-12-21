"""读取明确格式的已解码CSV或TSV信号表，逐批传送归一化信号。

输入是SignalCSVSpec和显式SignalDefinition。构造与describe只检查声明；
实际迭代时才按paths原顺序打开文件，检查表头、列数和来源内时间顺序。
每行每个请求列都是一次观测，缺失文本转None并覆盖旧值，区别于旧Filter
工件中空白表示未更新的政策。数字先保留精确整数，再由选定后端归一化。

输出SignalBatch保留文件、物理行、原文本和时间量化诊断。
batch_rows限制全部列的样本总数；同时间组允许跨文件或跨批，只有更晚
原行或整个来源结束才确认进度。全部paths耗尽才报告source_eof。
请求分析域不用于裁剪原行，开始前的更新仍保留。

本实例管理活动生成器和文件句柄。正常耗尽、读取错误和显式close均尝试
释放资源，清理失败保留读取根因。本模块不调用旧CAN解码，也不重排文件。
"""

# 只使用标准CSV解析，不自动嗅探原始报文格式。
import csv
import os
import re
from operator import itemgetter
from sys import getsizeof

import numpy as np
# 显式类型联合与迭代接口说明资源生命周期。
from collections.abc import Iterator
# Decimal避免整型文本先经过float而失真。
from decimal import Decimal, InvalidOperation
# sys.exception提供当前根因用于清理，不使用frame反射。
import sys
# 文件句柄类型不是无类型object占位。
from typing import TextIO
# 明确的转换定义属于解码之后的分析层。
from ..core.binding import SignalDefinition
# Bool/Enum有不同文本政策，不能Python truthiness。
from ..core.types import QualityFlag, SignalDType
from ..core.models import SourceRef
# 当前会话和来源名是安全标识。
from ..core.validation import require_identifier
# 时间字符串统一精确转换并保留量化，offset另显式施加。
from ..timebase.conversion import UNIT_EXPONENTS, checked_add_ns, convert_time, parse_datetime_ns
# 来源声明与样本CSV位置是实际公开类型。
from .csv_spec import CSVSourceRef, SignalCSVSpec
# 与memory使用相同字段/转换描述，不复制不同政策。
from .descriptions import describe_fields, source_timebase_identity
# 来源批次/请求与能力严格有类型。
from .models import ReadRequest, SignalBatch, SignalSeries, SourceCapabilities, SourceDescription
# 每个有限批次实际调用独立数值后端。
from .packing import _pack_numeric_columns, pack_decoded
# 跨批协议和根因/关闭错误由公共层定义。
from .protocol import BatchValidator, SourceClosedError, SourceReadError


# 按行块读取（PERF-ROUND3-01）。开关设为0时保持逐单元格读取，用于对照与排查。
CSV_BLOCKS = os.environ.get('CHRONAXIS_CSV_BLOCKS', '1') != '0'
# 一整列的单元格用换行连起来后一次核对：每个单元格都是不带空白的普通十进制数（可带正负号、小数点、指数）。
# 这样的文本由float()与由Decimal再转float得到同一个值（都是最近的float64），所以可以整列直接转换。
# 写法没有歧义（整数部分之后要么是小数点、要么是指数、要么换行），遇到不合的单元格立即失败，不会反复回溯。
_PLAIN_COLUMN = re.compile(r'(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\n)*', re.ASCII)
# 整数在这个范围内才能无损放进float64；超出的单元格交回逐单元格解析（它保留精确整数并报精度问题）。
_EXACT_LIMIT = float(1 << 53)
_MISSING_BITS = int(QualityFlag.MISSING)


class _BlockValueError(Exception):
    """按行块读取时某个单元格解析失败：带上出错的行在本块里的位置，供调用方换成那一行的物理行号。"""

    def __init__(self, row: int, cause: Exception) -> None:
        """记下位置与原错误。参数: row为块内行下标；cause为逐单元格解析报出的原错误。返回: None。异常: 无。"""
        super().__init__(str(cause))
        self.row, self.cause = row, cause


class _RowBlock:
    """按行块读取的缓冲：整行暂存所选列的原文本，交批时整列转换成信号列（PERF-ROUND3-01）。

    状态: rows为各行所选取值列的文本元组；times为各行的分析纳秒；lines为各行的物理行号（报错定位用）；
        first_sequence为缓冲里第一行的原序号（各行序号连续）；bytes为这些行按逐单元格读取的口径估算的字节数。
    不变量: 三个list等长；缓冲跨文件保留，每个文件读完时核对过其中的取值没有错误。
    逐单元格读取的做法（每个单元格单独解析、单独归一化、单独记内存账）保持不变，本类只在适用条件满足时替代它；
    交出的SignalBatch各列与逐单元格读取逐个样本相同，只是一批在行的边界上结束。
    """

    def __init__(self, owner: 'SignalCSVSourceAdapter', selected: tuple, request: ReadRequest) -> None:
        """记下所选列与换算常数。

        参数:
            owner: 来源适配器（提供缺失标记、后端、逐单元格解析和整列归一化器）。
            selected: 本次请求的信号声明，按请求顺序。
            request: 读取请求；batch_rows是一批的样本数上限。
        返回: None。
        异常: 无。
        """
        self.owner, self.selected = owner, selected
        self.width = len(selected)
        # 一批最多这么多行：样本总数不超过batch_rows。
        self.limit = request.batch_rows // self.width
        self.values = tuple(item for item in selected if item.name not in owner._clock_only)
        self.normalizers = {item.name: owner._block_normalizer(item) for item in self.values}
        self.missing = frozenset(owner.spec.missing_values)
        exponent = UNIT_EXPONENTS[owner.spec.unit]
        self.exponent, self.scale = exponent, 10 ** exponent
        self.powers = tuple(10 ** (exponent - digits) for digits in range(exponent + 1))
        self.unit, self.offset = owner.spec.unit, owner.spec.offset_ns
        # 逐单元格读取每个样本记384字节加两段原文本的大小；纯时钟列的文本按空串计。
        self.fixed_cost = 384 * self.width + (self.width - len(self.values)) * getsizeof('')
        self.rows, self.times, self.lines = [], [], []
        self.first_sequence = self.bytes = 0
        self.time_index, self.pick = 0, None

    def bind(self, indexes: dict) -> None:
        """换文件后按新表头取列位置。参数: indexes为列名到位置。返回: None。异常: 无（列已由表头核对过）。"""
        self.time_index = indexes[self.owner.spec.time_column]
        positions = [indexes[item.field] for item in self.values]
        if len(positions) == 1:
            position = positions[0]
            self.pick = lambda cells: (cells[position],)
        else:
            self.pick = itemgetter(*positions) if positions else (lambda cells: ())

    def time_ns(self, text: str) -> int:
        """把一行的时间文本换算成分析纳秒，结果与convert_time加偏移相同。

        参数: text为时间单元格原文。
        返回: int纳秒。
        异常: convert_time与checked_add_ns的原错误（文本不合法、超出范围）。
        常见写法（不带符号与空白的十进制数，小数位不超过单位能精确表示的位数）直接用整数算，没有舍入；
        其余写法交convert_time。
        """
        head, _, tail = text.partition('.')
        if (head.isascii() and head.isdigit() and len(head) + self.exponent <= 18
                and (not tail or len(tail) <= self.exponent and tail.isascii() and tail.isdigit())):
            value = int(head) * self.scale
            if tail:
                value += int(tail) * self.powers[len(tail)]
        else:
            value = convert_time(text, self.unit).time_ns
        return checked_add_ns(value, self.offset) if self.offset else value

    def cost(self, time_text: str, picked: tuple) -> int:
        """一行按逐单元格读取的口径要记多少字节。参数: time_text为时间原文；picked为所选取值列的文本。返回: int。异常: 无。"""
        return self.fixed_cost + self.width * getsizeof(time_text) + sum(map(getsizeof, picked))

    def append(self, time: int, picked: tuple, line: int, cost: int) -> None:
        """收下一行。参数: time为分析纳秒；picked为取值文本；line为物理行号；cost为本行字节数。返回: None。异常: 无。"""
        self.times.append(time)
        self.rows.append(picked)
        self.lines.append(line)
        self.bytes += cost

    def clear(self, sequence: int) -> None:
        """交批后清空。参数: sequence为下一行的原序号。返回: None。异常: 无。"""
        self.rows, self.times, self.lines = [], [], []
        self.first_sequence, self.bytes = sequence, 0

    def first_error(self) -> '_BlockValueError | None':
        """缓冲里的取值若有解析错误，返回按“先行后列”最早的那个；没有时返回None。参数: 无。异常: 无。"""
        try:
            self.columns()
        except _BlockValueError as error:
            return error
        return None

    def columns(self) -> dict:
        """把缓冲里各取值列整列转换并归一化。

        参数: 无。
        返回: dict，信号名到(values, valid, quality)三个长度为行数的数组。
        异常: _BlockValueError为某个单元格解析失败——带按“先行后列”最早出错的那一行，原错误与逐单元格读取相同。
        """
        results, failure = {}, None
        texts = list(zip(*self.rows)) if self.rows else [()] * len(self.values)
        for position, definition in enumerate(self.values):
            try:
                results[definition.name] = self._column(definition, texts[position])
            except _BlockValueError as error:
                # 各列分别找到自己最早出错的行；行号相同的以列在前的为准（逐单元格读取按行、行内按列）。
                if failure is None or error.row < failure.row:
                    failure = error
        if failure is not None:
            raise failure
        return results

    def _column(self, definition: SignalDefinition, texts: tuple) -> tuple:
        """转换一列。

        参数: definition为这一列的信号声明（FLOAT64，没有choices与明示无效值）；texts为各行的原文本。
        返回: (values, valid, quality)。
        异常: _BlockValueError为某个单元格解析失败。
        做法: 缺失标记先挑出来；其余单元格若全是普通十进制数，整列用float转换（与Decimal再转float同值），
            再整列归一化。结果为0、非有限或绝对值不小于2的53次方的单元格逐个交回原解析核对
            （区分真正的0与下溢、保留大整数的精度判定）；有单元格不是普通十进制数时整列交回原解析。
        """
        count = len(texts)
        absent = None
        plain = texts
        if not self.missing.isdisjoint(texts):
            absent = np.fromiter((text in self.missing for text in texts), dtype=bool, count=count)
            # 缺失的单元格不参与转换，用一个普通数占位，归一化后再标成缺失。
            plain = tuple('1' if flag else text for flag, text in zip(absent.tolist(), texts))
        joined = '\n'.join(plain) + '\n'
        if joined.count('\n') != count or _PLAIN_COLUMN.fullmatch(joined) is None:
            return self._slow(definition, texts)
        try:
            numbers = np.fromiter(map(float, plain), dtype=np.float64, count=count)
        except ValueError:
            return self._slow(definition, texts)
        with np.errstate(invalid='ignore'):
            special = ~(np.abs(numbers) < _EXACT_LIMIT) | (numbers == 0.0)
        if special.any():
            known = {}
            for index in np.flatnonzero(special).tolist():
                text = plain[index]
                value = known.get(text)
                if value is None:
                    try:
                        value = self.owner._parse_value(text, definition)
                    except ValueError as error:
                        raise _BlockValueError(index, error) from error
                    if type(value) is int and abs(value) < (1 << 53):
                        value = float(value)
                    elif type(value) is not float or value != value or value in (float('inf'), float('-inf')):
                        # 大整数等要保留原值类型的情况：整列交回原解析。
                        return self._slow(definition, texts)
                    known[text] = value
                numbers[index] = value
        valid, quality, values = self.normalizers[definition.name].columns(numbers)
        if absent is not None:
            valid, quality, values = valid & ~absent, np.where(absent, _MISSING_BITS, quality).astype(np.uint16), np.where(absent, 0.0, values)
        return values, valid, quality

    def _slow(self, definition: SignalDefinition, texts: tuple) -> tuple:
        """整列逐单元格解析并用原打包函数归一化。

        参数:
            definition: 这一列的信号定义。
            texts: 这一列各行的单元格文字，与缓冲里的行一一对应。
        返回: (values, valid, quality)。
        异常: _BlockValueError。
        """
        originals = []
        for index, text in enumerate(texts):
            try:
                originals.append(self.owner._parse_value(text, definition))
            except ValueError as error:
                raise _BlockValueError(index, error) from error
        values, valid, quality, _ = _pack_numeric_columns(definition, tuple(originals), self.owner.backend)
        return values, valid, quality

    def batch(self, watermark: 'int | None', eof: bool, observed_end: 'int | None') -> SignalBatch:
        """把缓冲做成一批。

        参数: watermark为已完整的时间组进度；eof为整个来源是否读完；observed_end为实际观测终点或None。
        返回: SignalBatch，各列的时间、序号、取值、有效性、质量与逐单元格读取相同。
        异常: _BlockValueError为取值解析失败；SignalSeries与SignalBatch的校验错误。
        """
        owner, count = self.owner, len(self.rows)
        converted = self.columns()
        times = np.array(self.times, dtype=np.int64)
        sequences = np.arange(self.first_sequence, self.first_sequence + count, dtype=np.int64)
        columns = {}
        for definition in self.selected:
            reference = owner._compact_refs[definition.name]
            if definition.name in owner._clock_only:
                # 纯时钟列只传更新时间：沿用原打包函数的占位写法。
                columns[definition.name] = pack_decoded(
                    definition, tuple((time, sequence, None) for time, sequence in zip(self.times, sequences.tolist())),
                    reference, owner.backend, retain_original=False, clock_only=True)
                continue
            values, valid, quality = converted[definition.name]
            columns[definition.name] = SignalSeries(definition.name, definition.dtype, definition.unit, times, values, valid, quality,
                                                    sequences, (reference,) * count, (), None, None)
        return SignalBatch(owner.spec.name, owner.session_id, columns, watermark, eof, observed_end)


def choice_text(value: int | bool | str) -> str:
    """生成声明编码对应的CSV文本，区分布尔与整数。

    参数:
        value (int | bool | str): SignalDefinition已检查的原编码。
    返回:
        str。布尔使用'true'或'false'，整数使用十进制文本，字符串保持原样。
    异常:
        无主动异常；调用者须先保证原编码属于允许类型。
    """
    # 布尔文本使用明确小写协议，不使用任意非空字符串真值。
    if type(value) is bool:
        # 不把true写成整数1，编码域保持可区分。
        return 'true' if value else 'false'
    # 已声明整数或字符串按明确文本形式输出，不猜进制。
    return str(value)


class SignalCSVSourceAdapter:
    """按文件声明顺序读取已解码表，每次请求独立保存进度。

    spec固定格式和路径，session_id确定会话，signals与backend决定列转换。
    choices保存声明原编码的文本映射，不缓存随时间变化的值或DBC消息绑定。
    closed、active和handles分别记录关闭标记、活动请求及文件句柄。
    close后拒绝描述和读取。可重复扫描只表示新CSV能再次打开，不授权增加旧链扫描。
    """

    def __init__(self, spec: SignalCSVSpec, session_id: str, signals: tuple[SignalDefinition, ...], *, backend: str = 'numpy', clock_only=(), retain_original=True) -> None:
        """检查来源绑定和声明编码的文本歧义，不读取实际表头。

        参数:
            spec (SignalCSVSpec): 已检查的表格格式、时钟和有序路径声明。
            session_id (str): 本来源所属的会话名称。
            signals (tuple[SignalDefinition, ...]): 当前来源的定义，输出别名须唯一。
            backend (str): 默认'numpy'；也接受'reference'，不自动回退。
            clock_only: 只取更新时间的别名，其单元格不作数值解析。
            retain_original: 默认True保留旧逐行引用；False只使用每列共用身份，不构造原文副本。
        返回:
            None。保存输入和编码映射，初始化活动资源集合。
        异常:
            TypeError: 配置、信号容器或后端类型不合法。
            ValueError: 会话、信号归属、别名冲突，或原码文本与缺失标记有歧义。
        副作用:
            不打开文件；实际字段是否存在在迭代读取时核实。
        """
        # 原始报文CSV不能只有后缀就自动接到此接口。
        if not isinstance(spec, SignalCSVSpec) or not isinstance(signals, tuple) or backend not in ('reference', 'numpy'):
            # 所有输入都先显式解析，未知后端拒绝。
            raise TypeError('signal_csv needs a typed spec, signals and a backend')
        # 会话身份不从文件名或旧缓存继承。
        require_identifier(session_id, 'csv.session_id')
        # 当前来源全部定义必须唯一，其他来源不能借用表列。
        if any(not isinstance(item, SignalDefinition) or item.source != spec.name for item in signals) or len({item.name for item in signals}) != len(signals):
            # 不能取第一个名称冲突或静默跳过他源定义。
            raise ValueError(f'{spec.name}: CSV bindings have conflicting sources or names')
        if type(retain_original) is not bool or not set(clock_only)<={item.name for item in signals}:
            raise ValueError('A clock-only field must be in the current projection, and keeping original values must be bool')
        self._clock_only,self._retain_original=frozenset(clock_only),retain_original
        self._compact_refs={item.name:SourceRef(session_id,spec.name,item.field) for item in signals} if not retain_original else {}
        # 静态choices文本表只映射已解码值，不涉及DBC消息绑定缓存。
        choices = {}
        # 每个声明编码保持原类型，不对每行重新猜业务标签。
        for definition in signals:
            if definition.name in self._clock_only:
                choices[definition.name]={}
                continue
            # 输入文本必须能唯一对应声明原码。
            pairs = tuple((choice_text(code), code) for code, _ in definition.choices)
            # int1与str1在CSV中不可区分，不能自动挑第一个。
            if len({text for text, _ in pairs}) != len(pairs) or any(text in spec.missing_values for text, _ in pairs):
                # 也不能同时把一个文本声明为正常码和缺失标识。
                raise ValueError(f'{spec.name}:{definition.name}: CSV choices text is ambiguous or conflicts with missing values')
            # 保存配置解析结果，不共享任何随时间变化的信号值。
            choices[definition.name] = dict(pairs)
        # 已解析输入与当前后端明确固定。
        self.spec, self.session_id, self.signals, self.backend, self.choices = spec, session_id, signals, backend, choices
        # 当前生命周期与活跃资源只属于本实例。
        self.closed, self.active, self.handles = False, set(), set()
        # 按行块读取要用的整列归一化器工厂：callable(definition) -> 对象，其columns(numbers)返回(valid, quality, values)。
        # 本层不提供（保持逐单元格读取）；执行层的预算适配器按所选后端装上与逐值归一化结果相同的实现。
        if not hasattr(self, '_block_normalizer'):
            self._block_normalizer = None

    def _ensure_open(self) -> None:
        """拒绝关闭后操作，重复close本身仍安全。

        参数: 无；读取closed。
        返回: None；开放时无副作用。
        异常: SourceClosedError包含当前来源名。
        """
        # 不能在close后自动重新打开输入延续任务。
        if self.closed:
            # 同步入口直接报告，而不是等下次next。
            raise SourceClosedError(f'{self.spec.name}: the source is closed')

    def describe(self) -> SourceDescription:
        """返回CSV配置描述，保留尚未读取的表头和观测范围状态。

        参数:
            无。读取spec和signals，不打开文件或查询文件状态。
        返回:
            SourceDescription。定位保存有序路径、时间列、单位、偏移和时区，
            观测端点均为None，metadata_status为'declared'。
        异常:
            SourceClosedError: 本实例已经关闭。
            TypeError或ValueError: 字段元数据或描述模型结构错误。
        """
        # 静态查询遵守已关闭状态。
        self._ensure_open()
        # 来源原定位包括有序文件列表，不能从目标列首末伪造范围。
        fields = describe_fields(self.spec.name, self.signals, {'paths': tuple(str(path) for path in self.spec.paths), 'time_column': self.spec.time_column,
                                                             'time_unit': self.spec.unit, 'offset_ns': self.spec.offset_ns,
                                                             'source_timebase_sha256': source_timebase_identity(self.spec.timebase, self.spec.offset_ns),
                                                             'encoding': self.spec.encoding, 'delimiter': self.spec.delimiter, 'missing_values': self.spec.missing_values,
                                                             'timezone': None if self.spec.timezone is None else str(self.spec.timezone)})
        # 正常/错误行诊断来自本parser，raw报文能力明确不支持。
        return SourceDescription(self.spec.name, fields, self.spec.timebase.timebase_id, None, None,
                                 SourceCapabilities(True, False, True, False, ('CSV file, line, text and time quantization',),
                                                    ('before reading, the header and data range are only declared', 'signal_csv marks missing values as MISSING; not used for old filter artifacts')), metadata_status='declared')

    def iter_batches(self, request: ReadRequest) -> Iterator[SignalBatch]:
        """创建读取请求生成器，第一次迭代时才打开文件。

        参数:
            request (ReadRequest): 当前会话、投影别名、分析范围及总样本上限。
        返回:
            Iterator[SignalBatch]。保留前置更新；所有文件耗尽后最后一批报告来源结束。
        异常:
            SourceClosedError: 实例已经关闭。
            ValueError: 请求类型、会话或投影别名错误。
            SourceReadError: 实际迭代时失败，附来源、文件、物理行及原异常链。
        副作用:
            登记活动请求；创建迭代器本身不读取表头。
        """
        # 默认不采集首端事实；委托仍执行原同步验证、批次和清理，预算入口不变。
        return self._request_batches(request)

    def _request_batches(self, request: ReadRequest, observation_sink=None, resource_sink=None) -> Iterator[SignalBatch]:
        """创建独立原请求，可选向执行层传递首次扫描的最终观测候选。

        参数: request为原ReadRequest；observation_sink默认None，不增加默认采集；
            非None时为执行层本次读取owner，负责独立资源及最终候选的接收。
            resource_sink默认None，仅为默认预算请求接住生成器和真实清理责任，不采集观测。
        返回: 原SignalBatch生成器；构造只验证并登记，不打开CSV。
        异常: 原SourceClosedError、配置和后续SourceReadError保持；可选sink原错传播。
        副作用: 仅登记当前生成器，其他请求及默认预算协议保持。
        """
        # 生命周期在同步调用边界验证，不隐藏延迟失败。
        self._ensure_open()
        # 本实例只接受ReadRequest，且请求会话必须与构造时一致。
        if not isinstance(request, ReadRequest) or request.session_id != self.session_id:
            # 相同时间数值也不证明会话身份相同。
            raise ValueError(f'{self.spec.name}: wrong session in the CSV request')
        # 在打开文件之前拒绝未知请求列。
        validator = BatchValidator(self.describe(), request)
        # wrapper负责清理活动登记，不通过反射查找generator。
        def iterate() -> Iterator[SignalBatch]:
            """转发本次请求，并在任意退出路径移除活动登记。

            参数:
                无。闭包保存当前request、validator及iterator。
            返回:
                每次产生内部读取器提供的SignalBatch，不重复读取或改动进度。
            异常:
                原读取错误传播；finally只移除本请求的登记。
            """
            # 异常、EOF和generator.close共用生命周期。
            try:
                # 保持私有源实际顺序与watermark。
                if observation_sink is None and resource_sink is None:
                    yield from self._iterate(request, validator)
                elif observation_sink is None:
                    yield from self._iterate(request, validator, resource_sink=resource_sink)
                else:
                    yield from self._iterate(request, validator, observation_sink=observation_sink)
            finally:
                # 移除本请求，其他活动请求不受影响。
                self.active.discard(iterator)
        # 私有来源是真正惰性，不在创建请求时读取表头。
        iterator = iterate()
        # 可选owner先接住实际未返回生成器，active登记前后失败仍可关闭同一对象。
        if observation_sink is not None:
            observation_sink._created_iterator(iterator)
        elif resource_sink is not None:
            resource_sink._created_iterator(iterator)
        # close可统一中止已经启动或尚未启动的请求。
        self.active.add(iterator)
        # 交付有实际文件接线的公开迭代器。
        return iterator

    def _parse_value(self, text: str, definition: SignalDefinition) -> int | float | bool | str | None:
        """按缺失标记、原编码和逻辑类型解释单元格文本。

        参数:
            text (str): 原单元格文本，缺失标记精确匹配，不先去除空白。
            definition (SignalDefinition): 当前字段的目标类型与显式转换声明。
        返回:
            int、float、bool、str或None。缺失为None；数学整数先精确转int，
            其他数值用float表示；未声明的字符串编码可交后续归一化层判无效。
        异常:
            ValueError: 布尔文本不合法、数值语法错误、解析资源超限、
                整型转换前小数无法精确表示，或非零小数解析下溢。
        边界:
            非有限数值留给质量检查，不伪装成0。文本和整数展开分别限制4096字符或位。
            本函数只解析原值，不提前做工程缩放或有效期保持。
        """
        # 缺失精确匹配原cell，不strip文本扩大标记范围。
        if text in self.spec.missing_values:
            # 该行明确缺失观测会覆盖旧值，不同于无字段更新。
            return None
        # choices先按明确文本映射原码，随后数值核按原类型映射逻辑值。
        if text in self.choices[definition.name]:
            # 不在此提前做工程缩放或映射到目标标签。
            return self.choices[definition.name][text]
        # 未配置choices的bool只接受明确true/false协议。
        if definition.dtype is SignalDType.BOOL and not definition.choices:
            # 非空字符串和整数1不能靠truthiness变正常True。
            if text not in ('true', 'false'):
                # 任意其他布尔编码必须显式choices。
                raise ValueError(f'{definition.name}: bool text must be true/false or use choices')
            # 两个已声明文本保留真正False，不当缺失。
            return text == 'true'
        # 字符串原码的enum/布尔不把未声明文本猜成数值编码。
        if definition.dtype in (SignalDType.ENUM, SignalDType.BOOL) and any(type(code) is str for code, _ in definition.choices):
            # 原文本交给normalize产生OUT_OF_RANGE，而不是自动选首标签。
            return text
        # 有限文本长度限制解析本身，长输入不能构造无界整数。
        if len(text) > 4096:
            # 4096字符上限用于约束数值解析资源，与信号业务阈值无关。
            raise ValueError(f'{definition.name}: number text is longer than the 4096-character limit')
        # Decimal保留整型有效位；无穷/NaN作为无效观测原值后续诊断。
        try:
            # 文本转换不经过float秒或先损失大整数位值。
            number = Decimal(text)
        except InvalidOperation as error:
            # 错误列语法带别名，外层增加文件/物理行。
            raise ValueError(f'{definition.name}: invalid number text') from error
        # 非有限值不是正常0，由质量核明确NONFINITE。
        if not number.is_finite():
            # 原CSV cell仍在CSVSourceRef保存，诊断不能丢原文。
            return float(number)
        # 数学整数不先转float，含.0/指数的完整整数同样精确。
        if number == number.to_integral_value():
            # 极大指数不能导致无界int分配。
            if number and number.adjusted() >= 4096:
                # 超解析资源直接失败，不生成wrap后的正常样本。
                raise ValueError(f'{definition.name}: the integer has more than 4096 digits')
            # 原输入是否超64位由独立归一化核附OVERFLOW。
            return int(number)
        # 声明float64的小数按正常binary64表示，原文本定位保留。
        result = float(number)
        # 整型目标仍可显式转换精确小数（如0.5*2），但不可先损失原输入。
        if definition.dtype in (SignalDType.INT64, SignalDType.UINT64) and Decimal.from_float(result) != number:
            # 防止大整数加小数先舍成另一整数后被误标valid。
            raise ValueError(f'{definition.name}: the decimal cannot be held exactly by float64 before integer conversion')
        # 非零小数不可因float下溢变成有效零。
        if result == 0 and number:
            # 不默默补0或放宽normalizer契约。
            raise ValueError(f'{definition.name}: float64 underflow; it is not taken as a valid 0')
        # 后续有限性/类型/范围/转换由当前显式归一化政策统一处理。
        return result

    def _close_handle(self, handle: TextIO, primary: BaseException | None) -> None:
        """关闭一个已登记句柄，保留读取根因和清理失败证据。

        参数:
            handle (TextIO): 本实例打开的文件句柄。
            primary (BaseException | None): 已有读取根因；没有时为None。
        返回:
            None。无论关闭成功与否都移除本句柄登记，不删除文件。
        异常:
            关闭错误: 没有根因或primary为GeneratorExit时原样传播；
                已有读取根因时添加附注，保留最初异常。
        """
        # 关闭动作必须执行，不能仅移除登记。
        try:
            # TextIO关闭也可能失败，不能声明已成功完成。
            handle.close()
        except Exception as cleanup:
            # generator正常中止不是业务根因，关闭失败仍应报告。
            if primary is None or isinstance(primary, GeneratorExit):
                # 外层包装来源信息，不能吞掉正常关闭错误。
                raise
            # 错误链保留最初解析/读取异常，附加清理证据。
            primary.add_note(f'{self.spec.name}: closing the file also failed: {cleanup}')
        finally:
            # 即使关闭报错也不让实例无界保留引用。
            self.handles.discard(handle)

    def _read_resources(self, request: ReadRequest):
        """为执行层封装提供独立请求的内部资源检查入口。

        参数: request为当前已校验请求。返回: 默认None，直接CSV入口行为不变。
        异常: 执行层子类可在申请预算失败时抛错；不涉及旧报文reader或DBC。
        """
        # 原独立入口不默认创建预算或读取文件；执行层只在子类启用检查。
        return None

    def _iterate(self, request: ReadRequest, validator: BatchValidator, observation_sink=None, resource_sink=None) -> Iterator[SignalBatch]:
        """按原文件顺序逐行读取，保持跨文件的时间组和原行序号。

        参数:
            request (ReadRequest): 当前投影和有限批次样本上限。
            validator (BatchValidator): 本次请求独立的跨批协议检查状态。
            observation_sink: 默认None；执行层可选的本次独立观测接收者，不逐行回调。
            resource_sink: 默认None；只接默认预算请求的资源，不改变first或最终观测候选。
        返回:
            每次产生SignalBatch。最后一批可为空，且source_eof为True。
        异常:
            SourceReadError: 文件、表头、行、时间、数值或协议校验失败；
                保存来源、路径、记录结束物理行及原异常链，清理错误不覆盖根因。
        处理流程:
            每个文件打开后验证表头，按请求列解析原值并记录逐样本位置。
            缓冲满时先发布已有样本；更晚原行证明上一组完整。
            单文件结束不重置时间、序号或缓冲；所有文件结束后确认最后时间组。
            退出时关闭句柄和清空缓冲，不修改已经返回的数组。
        """
        # 显式投影保持请求顺序，分析层列选择不改变旧路径。
        selected = tuple(next(item for item in self.signals if item.name == name) for name in request.signal_names)
        # 有限pending包含记录与逐样本物理位置，不存全文件rows。
        pending, count, previous, watermark, sequence = {}, 0, None, None, 0
        # 只有可选采集保存首端；末端和原时间行数复用原previous、sequence，不看投影样本。
        first = None
        # 路径/行号即使open失败也有可读位置。
        path, line, reader, resources = self.spec.paths[0], 0, None, None
        # 按行块读取（PERF-ROUND3-01）的行缓冲与一批里不随行数变化的容量参数；不适用时为None，保持逐单元格读取。
        block = room = None
        # 读取/转换错误统一带当前真实来源位置。
        try:
            # 检查器在文件打开前申请固定读取/协议开销；每个请求独立关闭。
            if observation_sink is not None:
                resources = observation_sink._read_resources()
            elif resource_sink is not None:
                resources = resource_sink._read_resources()
            else:
                resources = self._read_resources(request)
            block = self._block_setup(request, selected, resources)
            if block is not None:
                room = resources.block_room(validator, block.width)
            # 配置paths原序，不能排序、预读或重排文件。
            for path in self.spec.paths:
                # 新文件即使open失败，也不沿用前一个文件的错误行号。
                line, reader = 0, None
                # 关闭之后不能开始下一文件。
                self._ensure_open()
                # newline空串由csv解释换行，编码显式，只读输入。
                handle = path.open('r', encoding=self.spec.encoding, newline='')
                # 可选owner在活动set登记前接住真实句柄，登记取消也有恢复责任。
                if observation_sink is not None:
                    observation_sink._opened_handle(handle)
                elif resource_sink is not None:
                    resource_sink._opened_handle(handle)
                # 活跃句柄在close/cancellation时可追踪。
                self.handles.add(handle)
                # 单文件生命周期不重置协议时钟/sequence/pending。
                try:
                    # strict拒绝损坏引号，原表头文本完整保留。
                    reader = csv.reader(handle if resources is None else resources.lines(handle), delimiter=self.spec.delimiter, strict=True)
                    # 预算包装只控制原reader的next，不替换CSV解释或记录物理行计数。
                    records = reader if resources is None else resources.records(reader)
                    # 空文件无表头不能证明声明字段，header-only表合法。
                    header = next(records, None)
                    # 最新物理行用于错误定位与引用。
                    line = reader.line_num
                    # 导出表末尾多余分隔符形成的匿名列可忽略；保留原宽度，逐行确认这些列确实没有数据。
                    header_width = 0 if header is None else len(header)
                    named_width = header_width
                    while header is not None and named_width and header[named_width - 1] == '':
                        named_width -= 1
                    header = None if header is None else header[:named_width]
                    # 中间空名、仅空白的名字和重名仍拒绝；已声明但未请求的字段也必须能够定位。
                    if header is None or any(not name.strip() for name in header) or len(set(header)) != len(header) or self.spec.time_column not in header or any(item.field not in header for item in self.signals):
                        # 不凭字段下标猜含义或把缺列当全UNKNOWN。
                        hint = '; if the file has a BOM, set reader.encoding to utf-8-sig' if header and header[0].startswith('\ufeff') else ''
                        raise ValueError('The CSV header is missing, has duplicate names, or a declared field is not in it' + hint)
                    # 静态列索引只作用已解码表，不是DBC绑定缓存。
                    indexes = {name: position for position, name in enumerate(header)}
                    if block is not None:
                        block.bind(indexes)
                    # 每文件实际逐行读取，没有第二次输入扫描。
                    for cells in records:
                        # 保存记录结束的物理行号，使引号内多行记录仍可追溯。
                        line = reader.line_num
                        # 空物理行没有时间观测，不伪造新样本。
                        if not cells:
                            # 不reset前一状态或whole-source进度。
                            continue
                        # 允许省去表尾匿名空单元格；有名列不能缺失，也不能多出表头未声明的列。
                        if not named_width <= len(cells) <= header_width:
                            # 原cell错误明确报当前文件/行。
                            raise ValueError('A CSV row has a different number of columns from the header')
                        if any(value != '' for value in cells[named_width:]):
                            raise ValueError('A nameless column at the end of the CSV has data; give it a name')
                        # 关闭可中止当前源，不继续读取后续数据。
                        self._ensure_open()
                        if block is not None:
                            # 按行块读取：这一行只做时间换算、顺序检查和整行暂存；取值到交批时整列转换。
                            # 各步的先后与逐单元格读取相同：时间、顺序、观测起点、进度，然后才是这一行的取值。
                            time_text = cells[block.time_index]
                            time = block.time_ns(time_text)
                            if previous is not None and time < previous:
                                raise ValueError('Time goes backwards in the source (also between files)')
                            if first is None and (observation_sink is not None or
                                    resource_sink is not None and resource_sink.observe_bounds):
                                first = time
                                if resource_sink is not None:
                                    resource_sink.observed_start=time
                            if previous is not None and time > previous:
                                watermark = previous
                            picked = block.pick(cells)
                            cost = block.cost(time_text, picked)
                            held = len(block.rows)
                            if held and (held == block.limit or resources.block_full(held * block.width, block.width, block.bytes, cost, room)):
                                # 批满或余量不够再收一行：先交出已有的行。当前行的时间更晚时，上一行所在的时间组已完整。
                                resources.block_settle(block.bytes)
                                resources.before_pack_block(held * block.width, block.width, validator)
                                batch = block.batch(watermark, False, None)
                                validator.accept(batch)
                                resources.after_pack(validator)
                                yield batch
                                block.clear(sequence)
                                resources.clear_pending()
                                room = resources.block_room(validator, block.width)
                            resources.block_reserve(block.bytes + cost)
                            block.append(time, picked, line, cost)
                            previous, sequence = time, sequence + 1
                            continue
                        # 时间先精确转换，Date必须明确offset或source_timezone。
                        time_text = cells[indexes[self.spec.time_column]]
                        # 只有明确absolute ISO单位使用日期解析。
                        conversion = parse_datetime_ns(time_text, self.spec.timezone) if self.spec.unit == 'ISO8601' else convert_time(time_text, self.spec.unit)
                        # 固定offset在整数ns域安全施加，不推断同步。
                        time = checked_add_ns(conversion.time_ns, self.spec.offset_ns)
                        # 跨文件回退也拒绝，不重排旧输入以掩盖错误。
                        if previous is not None and time < previous:
                            # 单文件EOF不能允许时间重置。
                            raise ValueError('Time goes backwards in the source (also between files)')
                        # 必须经过转换、offset和顺序检查，空投影与缺失值原行仍算观测。
                        if first is None and (observation_sink is not None or
                                resource_sink is not None and resource_sink.observe_bounds):
                            first = time
                            if resource_sink is not None:
                                resource_sink.observed_start=time
                        # 下一真实时间更晚才完整越过上一组。
                        if previous is not None and time > previous:
                            # 观测事实与进度保证分开保存。
                            watermark = previous
                        # 每请求列在该行是实际观测，缺失标记也传MISSING更新。
                        for definition in selected:
                            # 原文本只定位一次；预算层可在数组峰值达到容量前提前交批。
                            text = '' if definition.name in self._clock_only else cells[indexes[definition.field]]
                            if count == request.batch_rows or (resources is not None and
                                    resources.should_flush(time_text, text, definition, validator)):
                                # 数组/字符串定宽提升和协议集合副本必须在分配之前预留。
                                if resources is not None:
                                    resources.before_pack(pending, validator)
                                # 当前组未完整时watermark仍留在上一组。
                                batch = self._make_batch(pending, watermark, False, None)
                                # 跨批结构/身份/承诺验证后才交付。
                                validator.accept(batch)
                                # 校验成功后转为当前owned数组和当前组身份的持有预算。
                                if resources is not None:
                                    resources.after_pack(validator)
                                # 返回owned列，下一缓冲与当前批断开。
                                yield batch
                                # 只释放传输原记录，不reset持续/进度状态。
                                pending, count = {}, 0
                                # yield恢复后才释放原缓冲；交接时当前数组仍由检查器持有。
                                if resources is not None:
                                    resources.clear_pending()
                            # CSV引用会保留原文本，在解析、构造引用和append之前申请。
                            if resources is not None:
                                resources.before_sample(time_text, text, path, definition)
                            # 原生标量随后只应用一次当前额外转换。
                            value = None if definition.name in self._clock_only else self._parse_value(text, definition)
                            # 每样本保留物理行/原字段和原文本/时间量化。
                            reference = (CSVSourceRef(self.session_id, self.spec.name, definition.field, str(path), line, time_text, text, conversion.quantized)
                                if self._retain_original else self._compact_refs[definition.name])
                            # 原序号在整个配置来源内递增，单文件结束时不重置。
                            pending.setdefault(definition.name, []).append((time, sequence, value, reference))
                            # 上限口径为所有列样本总数。
                            count += 1
                        # 即使空投影，该原行也推进源实际时间/原序号。
                        previous, sequence = time, sequence + 1
                    if block is not None and block.rows:
                        # 这个文件里还缓冲着的取值若有解析错误，趁文件名与行号还是这个文件的时候报出。
                        failure = block.first_error()
                        if failure is not None:
                            raise failure
                finally:
                    # 根因可能为读取错误或正常generator.close，分别处理关闭失败。
                    try:
                        if observation_sink is None and resource_sink is None:
                            self._close_handle(handle, sys.exception())
                        elif observation_sink is None:
                            resource_sink._close_handle(handle, sys.exception())
                        else:
                            observation_sink._close_handle(handle, sys.exception())
                    finally:
                        # 预算模式保留最新实际物理行，再丢文件局部引用后释放表头/行。
                        if resources is not None:
                            line = reader.line_num if reader is not None else line
                            header = indexes = cells = reader = records = None
                            if observation_sink is None and resource_sink is None:
                                resources.end_file()
                            elif observation_sink is None:
                                resource_sink._end_file(resources, sys.exception())
                            else:
                                # 此处捕获正在传播的解析、取消或文件关闭主错，清理附加错不能盖掉它。
                                observation_sink._end_file(resources, sys.exception())
            # 所有paths才whole-source EOF；实际末点不补周期。
            watermark = previous if previous is not None else watermark
            # header-only或空投影末点仍是源实际事实，空来源可以None。
            if block is not None and block.rows:
                # 按行块读取的最后一批；缓冲为空时与逐单元格读取一样交一个不带列的结束批。
                resources.block_settle(block.bytes)
                resources.before_pack_block(len(block.rows) * block.width, block.width, validator)
                batch = block.batch(watermark, True, previous)
            else:
                if resources is not None:
                    # EOF也可能有剩余样本，不能绕过数组/协议检查。
                    resources.before_pack(pending, validator)
                batch = self._make_batch(pending, watermark, True, previous)
            # EOF承诺通过同一个跨batch validator。
            validator.accept(batch)
            if resources is not None:
                resources.after_pack(validator)
            # 最终validator与after_pack均通过才交候选；接收者仍须等真正StopIteration及清理成功。
            if observation_sink is not None:
                observation_sink._accept_candidate(first, previous, sequence)
            if resource_sink is not None and resource_sink.observe_bounds:
                resource_sink.observed_end=previous
            # 最后批次可含剩余样本或为空。
            yield batch
        except Exception as error:
            # 按行块读取时取值到交批才解析：缓冲的行里若有更早的单元格错误，逐单元格读取会先遇到它，这里也先报它，
            # 行号用那一行的物理行号。
            failure = error if isinstance(error, _BlockValueError) else (
                block.first_error() if block is not None and block.rows else None)
            if failure is not None:
                line, error = block.lines[failure.row], failure.cause
            else:
                # csv.reader在取下一record时也会抛错，line应反映已消费物理行。
                line = reader.line_num if reader is not None else line
            # 保留最初cause/关闭附注，位置绝不使用当前机器时间代替。
            raise SourceReadError(f'{self.spec.name}:{path}:{line}: signal_csv reading failed: {error}') from error
        finally:
            # 释放有限原记录，已返回owned输出不受影响。
            pending.clear()
            # 原错误或取消都触发本请求预算抵销，不删除输入文件。
            if resources is not None:
                if observation_sink is None and resource_sink is None:
                    resources.close()
                elif observation_sink is None:
                    resource_sink._close_resources(sys.exception())
                else:
                    observation_sink._close_resources(sys.exception())

    def _block_setup(self, request: ReadRequest, selected: tuple, resources: object) -> '_RowBlock | None':
        """判断本次请求能否按行块读取（PERF-ROUND3-01），能则建立行缓冲。

        参数:
            request: 读取请求。
            selected: 本次请求的信号声明。
            resources: 本次请求的预算检查器；None表示没有预算（直接使用本层入口）。
        返回: _RowBlock，或None表示保持逐单元格读取。
        异常: 整列归一化器的构造错误。
        适用条件: 开关开着；有预算检查器且它支持按块记账；装了整列归一化器；不保留逐样本原文；
            时间是数值（不是ISO8601日期）；一批至少能放8行；每个要取值的列都是FLOAT64、没有choices、
            没有明示无效值（它按原值是整数还是小数分别比较，整列转换后分不出来）、不要求原码。
        """
        if (not CSV_BLOCKS or resources is None or self._block_normalizer is None or self._retain_original
                or not hasattr(resources, 'block_room') or self.spec.unit not in UNIT_EXPONENTS
                or not selected or request.batch_rows < 8 * len(selected)):
            return None
        for definition in selected:
            if definition.name in self._clock_only:
                continue
            if (definition.dtype is not SignalDType.FLOAT64 or definition.choices or definition.invalid_values
                    or definition.capture_code):
                return None
        return _RowBlock(self, selected, request)

    def _make_batch(self, pending, watermark: int | None, eof: bool, observed_end: int | None) -> SignalBatch:
        """归一化当前缓冲中的原值，保留逐样本CSV位置。

        参数:
            pending (dict): 别名到(time_ns, sequence, 原值, CSVSourceRef)记录列表。
            watermark (int | None): 完整时间组的进度坐标，单位为纳秒。
            eof (bool): 整个来源是否耗尽。
            observed_end (int | None): 实际观测终点纳秒坐标，未知时为None。
        返回:
            SignalBatch。每列与当前位置记录对应，未知端点不补0。
        异常:
            TypeError、ValueError或OverflowError: 数值、时间或列结构校验失败；外层附读取位置。
        副作用:
            分配批次列，不额外读取输入，也不继承其他请求的信号值。
        """
        # 当前声明不共享原信号值/跨任务绑定缓存。
        definitions = {item.name: item for item in self.signals}
        # 三元原值记录与四元CSV位置分开装箱，位置不会混入数值矩阵。
        columns = {name: pack_decoded(definitions[name], tuple((time, sequence, value) for time, sequence, value, _ in records),
                                     tuple(reference for _, _, _, reference in records), self.backend,
                                     retain_original=self._retain_original,clock_only=name in self._clock_only) for name, records in pending.items()}
        # 输出真实会话/来源/watermark/终点，未知不补0。
        return SignalBatch(self.spec.name, self.session_id, columns, watermark, eof, observed_end)

    def close(self) -> None:
        """尝试关闭全部活动请求和句柄，最后报告最初清理失败。

        参数:
            无。读取closed、active和handles。
        返回:
            None。重复调用直接返回；原输入文件保留。
        异常:
            SourceReadError: 至少一次清理失败，原异常链保存首错，其他失败作为附注。
        副作用:
            先标记关闭，再逐个清理生成器和残留句柄，最后清空资源登记。
        """
        # 幂等关闭不会重复删除或执行输入读取。
        if self.closed:
            # 已清理实例不自动重开。
            return
        # 先拒绝后续调用，再逐个尝试所有资源清理。
        self.closed, failure = True, None
        # generator.close触发单文件finally，未启动generator也安全。
        for iterator in tuple(self.active):
            # 一个关闭失败也不能跳过其他活动请求。
            try:
                # 释放读取进度和有限原值缓冲。
                iterator.close()
            except Exception as error:
                # 首错作为根因，其他错误另作附注。
                if failure is None:
                    # 不用最后一个错误覆盖最初错误。
                    failure = error
                else:
                    # 保留所有清理失败但最终只抛一个带来源的错误链。
                    failure.add_note(f'Closing another CSV request failed: {error}')
        # 残留句柄也尝试关闭，不依赖生成器已经启动。
        for handle in tuple(self.handles):
            # _close_handle用相同根因保护政策。
            try:
                # 没有根因时close失败应成为failure。
                self._close_handle(handle, failure)
            except Exception as error:
                # 原failure为None才会从helper抛错。
                failure = error
        # 所有引用清空，输入文件本身保留。
        self.active.clear()
        # 活跃句柄登记不延续到其他session。
        self.handles.clear()
        # 若任一资源清理失败，明确报告错误，不能声称清理成功。
        if failure is not None:
            # 将清理失败交给调用方，后续执行器须据此判断整体任务状态。
            raise SourceReadError(f'{self.spec.name}: signal_csv closing failed') from failure
