"""直接导出里的报文重采样：按列收集被点名报文的帧，用现有的重建计算算出生成帧（FIX-EXPORT-02）。

直接导出做重采样时读两趟文件。第一趟由本模块收集：RuleMatcher在一批帧的字段列里整批找出被重建规则点名的经典数据帧，
MatchedFrames把这些帧的时间、所属文件、先后与载荷按列存下（其余帧不建对象、不解码）。两趟之间DirectRebuild对每份导出范围
把范围内的这些帧逐个还原成FrameSample，交给FrameRebuildCore（与逐帧路径同一段计算代码）分组、插值、量化、改写位域，
得到GeneratedFrames：按时间排好的生成帧（字段列）、没有生成的网格点数与清单要写的重建事实。第二趟由直接导出把这些原帧丢掉、
把生成帧按时间插进去。

数据有问题时（FIX-EXPORT-03）直接报出与逐帧路径相同类型、相同文字的错误，不再退回逐帧路径重读。逐帧路径在两个时机核对：
- 读取时（与导出范围无关，读到就报）：解码器的绑定先核对一条规则是否先后匹配到经典帧与CAN FD帧（ValueError，
  “同一绑定匹配多种实际帧”），再核对被点名报文的帧长（CANTextError，带文件与行号）；DBC上下文observe认出
  一帧同时被两条有定义的规则点名、或一条规则先后匹配到两种帧型（ValueError）。直接导出在第一趟按归并先后做同样的核对，
  见RuleMatcher与直接导出的_collect。按范围读ASC时被跳过的字节不检查，与逐帧路径不同（FIX-EXPORT-02已有的已知不同）。
- 准备重建时（只对导出范围内的帧）：一帧匹配多条规则、DBC不认识这帧或帧长与所选定义不符、帧型与所选定义不符。
  直接导出在为每份范围算生成帧之前按同样的先后核对，见DirectRebuild._check；范围以外的这种帧不报错。
重建计算（FrameRebuildCore、DBCFramePatch）抛出的错误两条路径共用，原样传出。
未知报文取最近邻（unknown_policy: nearest，FIX-EXPORT-03/N4）：未知报文指没有规则点名、DBC又不认识的数据帧
（不在来源的DBC通道上，或DBC没有这个ID与帧格式；远程帧、错误帧不算），口径与逐帧路径交给重建的known相同。RuleMatcher同时找出它们，
MatchedFrames一并存下（规则序号为-1），DirectRebuild按身份（通道、ID、扩展、方向）分组还原成不解码的样本，交给同一个_group()
（改写器为None）：每个网格点取时间最近的一帧（一样近取较早的），超过max_distance或同一时刻内容不同的不生成；原帧不再写出。
DBC认识但没有列入messages的报文仍原样保留。
CAN FD帧（FIX-EXPORT-03/N5）：重建只在字段列里处理经典帧；被点名或要取最近邻的CAN FD帧先由RuleMatcher.originals还原成原帧对象，
放进FrameColumns.special（MF4-01/E1）。这些CAN FD帧
逐帧按原帧对象核对与分组，样本直接用原帧，生成的CAN FD帧也保存为帧对象，写出时走special的逐帧写法。
内存（FIX-EXPORT-03验收第1轮）：收集表每帧_ROW_COST字节，按归并先后存放、分析时间随之不减，取一段范围只要二分，不建排序下标；
核对与分组按段处理，分组不对全部帧排序，只建一张每帧4字节的行号表；生成帧按块存放。这些数组与它们的临时数组都先预约再建。
仍交回逐帧路径（抛DirectExportUnsupported）的情况：cantools解码报错；内存预算不够；
有帧被一条始终没有确定DBC定义的规则点名（两条路径在这种帧上的口径不同，不常见）。
本模块不读写文件；借用调用方已经打开的DBC上下文（FrameDBCContext），不关闭它。
"""

from array import array
from dataclasses import replace
import json

import numpy as np

from ..core.models import Interval
from ..legacy.decode_policy import check_decode_length, stated_payload_length
from ..legacy.records import LegacyRawFrame
from .budget import _release_owned_ram, _reserve_owned_ram
from .direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_TX, FrameColumns, KIND_DATA, KIND_FD,
                            KIND_REMOTE)
from .errors import BudgetExceededError
from .frame_exports import ExportCANFrame, SkippedCANFrame
from .frame_patch import DBCFramePatch
from .frame_rebuild import FrameGridSpec, FrameRebuildCore, FrameSample, MULTIPLE_RULES_TEXT, UNKNOWN_FRAME_TEXT

# 内存记账（FIX-EXPORT-03验收第1轮）：下列数额按各数组的实际字节数定，先预约再建，用完归还；预约不到就交逐帧路径。
_ROW_COST = 42  # 收集表里每一帧占的字节：文件先后4、归并先后8、分析时间8、规则序号2、匹配条数1、DBC是否认识1、
#                帧字段18（通道4、ID 4、标志1、DLC 1、载荷8）。被点名帧的文件内序号另由直接导出存放，每帧8字节，不在此内。
_SPECIAL_COLUMN = 8  # 有需要逐帧处理的帧（CAN FD帧）时，special列每一帧另占一个对象指针。
_SPECIAL_COST = 512  # 保留原帧对象的每一帧（收集或生成的CAN FD帧）另按这个数额预约（帧对象与最多64字节的载荷）。
_SEAL_COST = 8  # 收集结束接成整列时，各批与正在接的那一列并存，每帧多出最宽一列的8字节。
_CHUNK = 131072  # 核对与分组每次处理的行数。
_CHUNK_ROW_COST = 256  # 核对与分组处理一段时，各临时数组合计每行不超过这么多字节（按段的行数预约）。
_BLOCK = 65536  # 生成帧按块存放，每块的帧数。
_BLOCK_COST = 24  # 每个生成帧在存放块里占的字节：网格时刻8、所依据原帧的先后号8、载荷8。
_FINISH_COST = 16  # 整理生成帧时（接列、排序、取回原帧字段）在存放块之外每帧最多再多的字节。
_RESULT_COST = 32  # 整理好的每个生成帧：网格时刻8、文件先后4、帧字段18、帧型1，按32计。
_ID_MASK = 0x1fffffff  # ID列里去掉扩展帧标志后的29位。


class DirectResampling:
    """直接导出做重采样需要的声明。

    grid为网格与间隔上限（FrameGridSpec；unknown_policy为passthrough或nearest）；context为已经打开的DBC上下文（FrameDBCContext，
    借用，含重建规则）；channel为来源声明的0基通道（DBC只对这个通道的帧有效）；backend为'numpy'或'reference'；
    legacy为True表示来源是旧BLF链（can_blf），它的导出时钟与分析时间之差在各文件间相同；
    length_policy为逐帧路径读取时解码器核对被点名报文帧长的政策：'strict'要求帧长等于DBC长度，'partial'只要求不长于它，
    None表示不核对（旧BLF链的legacy政策）；wrap_read_errors为True表示逐帧路径的分析读取按文件分给工作进程
    （多个文件且进程数大于1，或按时间归并）：解码器报的错由它包成SourceReadError（“路径: 类型: 原文字”），直接导出照样包。
    """

    __slots__ = ('grid', 'context', 'channel', 'backend', 'legacy', 'length_policy', 'wrap_read_errors')

    def __init__(self, grid: FrameGridSpec, context: 'FrameDBCContext', channel: int, backend: str, legacy: bool = False,
                 decode_policy: str = 'legacy', wrap_read_errors: bool = False) -> None:
        """核对并保存各项。
        参数: grid为网格与间隔上限；context为已经打开、含重建规则的DBC上下文，借用不关闭；
            channel为来源声明的0基通道；backend为'numpy'或'reference'；legacy为True表示来源是旧BLF链；
            decode_policy为来源配置的解码长度政策（'legacy'、'strict'或'partial'），据此确定length_policy：
            与逐帧路径的解码器相同，文本来源的legacy按strict核对，旧BLF链的legacy不核对；
            wrap_read_errors为逐帧路径的分析读取是否分文件进行（见类说明）。
        返回: None。异常: TypeError、ValueError为声明不合要求。"""
        if type(grid) is not FrameGridSpec:
            raise ValueError('Resampling in direct export needs a grid setting')
        if type(channel) is not int or channel < 0 or backend not in ('numpy', 'reference') or type(legacy) is not bool:
            raise TypeError('Resampling in direct export needs a 0-based channel, a backend and bool flags')
        if decode_policy not in ('legacy', 'strict', 'partial') or type(wrap_read_errors) is not bool:
            raise ValueError('decode_policy must be legacy, strict or partial, and wrap_read_errors must be bool')
        self.wrap_read_errors = wrap_read_errors
        self.grid, self.context, self.channel, self.backend, self.legacy = grid, context, channel, backend, legacy
        self.length_policy = (None if legacy and decode_policy == 'legacy'
                              else 'strict' if decode_policy == 'legacy' else decode_policy)


def _data_frame(channel: int, identifier: int, extended: bool, code: int, data: bytes, receive: bool,
                timestamp: float = 0.0) -> LegacyRawFrame:
    """按字段建立一帧经典数据帧。

    参数: channel为0基通道；identifier为不含扩展标志的ID；extended为是否扩展帧；code为DLC；data为数据字节；
        receive为是否接收方向；timestamp为浮点秒（只在交给重建计算时有意义）。
    返回: LegacyRawFrame。异常: ValueError、TypeError为字段不合法。
    """
    return LegacyRawFrame(timestamp, identifier, extended, False, False, channel, code, data, False, receive, False, False)


def _row_frame(columns: FrameColumns, row: int, timestamp: float = 0.0) -> LegacyRawFrame:
    """把字段列里的一行还原成原帧。参数: columns为FrameColumns；row为行号；timestamp为浮点秒。
    返回: LegacyRawFrame。异常: 同_data_frame。数据字节数为min(DLC, 8)，与原读取器相同；
    special里保留着原帧的（CAN FD帧）直接取那一帧，只换时间。"""
    if columns.special is not None and columns.special[row] is not None:
        return replace(columns.special[row], timestamp=timestamp)
    code = int(columns.dlc[row])
    identifier = int(columns.identifier[row])
    return _data_frame(int(columns.channel[row]) - 1, identifier & _ID_MASK, bool(identifier & EXTENDED_BIT), code,
                       columns.data[row, :min(code, 8)].tobytes(), not int(columns.flags[row]) & FLAG_TX, timestamp)


class MatchResult:
    """一批帧里被重建规则点名的经典数据帧，以及逐帧路径要对它们做的核对所需的事实；各数组与hit逐个对应。

    hit为这些帧在批里的位置（升序int64）；rule为匹配到的第一条规则在context.rules里的序号，未知报文取最近邻时一并收下的未知报文为-1；
    hits为匹配到的规则条数（未知报文为0）；
    known为DBC是否认识这种帧（与逐帧路径交给重建的known相同）；length_bad为读取时解码器会因帧长报错；
    observe为该帧是这一批里同一种帧（ID连同帧格式）的第一帧，且有规则为它选中了DBC定义——逐帧路径读到它时observe会更新或核对规则的帧型。
    """

    __slots__ = ('hit', 'rule', 'hits', 'known', 'length_bad', 'observe')

    def __init__(self, hit: np.ndarray, rule: np.ndarray, hits: np.ndarray, known: np.ndarray, length_bad: np.ndarray,
                 observe: np.ndarray) -> None:
        """保存各数组（长度相同，含义见类说明）。
        参数: hit为被点名的帧在批里的位置；rule为第一条匹配规则的序号；hits为匹配的规则条数；known为DBC是否认识；
            length_bad为读取时会因帧长报错；observe为要交DBC上下文observe的帧。
        返回: None。异常: 无。"""
        self.hit, self.rule, self.hits, self.known, self.length_bad, self.observe = hit, rule, hits, known, length_bad, observe


def _merged(first: MatchResult, second: MatchResult) -> MatchResult:
    """把两组不重叠的结果按批内位置合成一组。参数: first为一组结果；second为另一组结果。返回: MatchResult。异常: 无。"""
    if not second.hit.size:
        return first
    if not first.hit.size:
        return second
    order = np.argsort(np.concatenate((first.hit, second.hit)), kind='stable')
    return MatchResult(*(np.concatenate((getattr(first, name), getattr(second, name)))[order]
                         for name in ('hit', 'rule', 'hits', 'known', 'length_bad', 'observe')))


class RuleMatcher:
    """在一批帧的字段列里找出被重建规则点名的帧，给出逐帧路径在读取时与准备重建时要核对的事实。

    每种帧（ID连同帧格式）只向DBC上下文问一次：哪些规则点名它、各条规则为它选中的DBC定义、DBC认不认识它；之后按列整批判断。
    未知报文取最近邻时，同时找出没有规则点名、DBC又不认识的经典数据帧（FIX-EXPORT-03/N4）。
    """

    def __init__(self, resampling: DirectResampling) -> None:
        """保存声明。参数: resampling为DirectResampling。返回: None。异常: 无。"""
        self._context, self._channel, self._policy = resampling.context, resampling.channel, resampling.length_policy
        self._rules = resampling.context.rules
        self._nearest = resampling.grid.unknown_policy == 'nearest'
        self._ids = np.array(sorted({rule.frame_id for rule in self._rules}), dtype=np.int64)
        # ID连同扩展标志 → (第一条匹配规则的序号, 匹配条数, DBC是否认识, 解码器所用定义的长度或-1)。
        self._facts = {}
        self._known = {}  # 来源通道上的ID连同扩展标志 → DBC是否认识（只在未知报文取最近邻时用）。
        self._fd_facts = {}  # CAN FD帧的(通道, ID连同扩展标志) → (匹配的规则序号列表, DBC是否认识, 解码器所用定义的长度或-1)。
        self._bound = {}  # (规则序号, 是否扩展帧) → 解码器的绑定第一次见到的是否CAN FD；与FrameBindingResolver.seen同一口径。

    def _key_facts(self, key: int) -> tuple:
        """给出一种帧（ID连同扩展标志）的事实。参数: key为identifier列的值（最高位为扩展标志）。
        返回: (第一条匹配规则的序号或-1, 匹配条数, DBC是否认识, 解码器所用定义的长度，没有规则选中定义时为-1)。
        异常: ValueError为DBC同ID同帧型仍有多个定义（与逐帧路径的读取相同）。"""
        facts = self._facts.get(key)
        if facts is None:
            frame = _data_frame(self._channel, key & _ID_MASK, bool(key & EXTENDED_BIT), 0, b'', True)
            matching = [index for index, rule in enumerate(self._rules) if rule.matches(frame)]
            # 逐帧路径的解码器只解码有规则为它选中DBC定义的帧，帧长按第一个选中的定义核对。
            chosen = next((message for message in (self._context.rule_message(index, frame) for index in matching)
                           if message is not None), None)
            facts = self._facts[key] = (matching[0] if matching else -1, len(matching), self._context.is_known_frame(frame),
                                        -1 if chosen is None else int(chosen.length))
        return facts

    def originals(self, columns: FrameColumns, kind: np.ndarray) -> FrameColumns:
        """把可能要重建的CAN FD帧还原成原帧对象，放进special；match、bind等只认这种写法。

        参数: columns为一批帧的字段列；kind为帧型数组。
        返回: 数据列只留8个字节的FrameColumns；没有CAN FD帧时就是原对象。异常: 无。
        只还原来源DBC通道上、ID被规则写到的帧；未知报文取最近邻时全部还原。其余CAN FD帧不会被点名，special里仍是None，match跳过它们。
        """
        fast = (kind == KIND_FD) & ~columns.kept()
        if not fast.any():
            return columns
        if not self._nearest:
            fast &= (columns.channel.astype(np.int64) - 1 == self._channel) & np.isin((columns.identifier & np.uint32(_ID_MASK)).astype(np.int64), self._ids)
        special = np.full(kind.size, None, dtype=object) if columns.special is None else columns.special.copy()
        for row in np.flatnonzero(fast).tolist():
            identifier, flags, size = int(columns.identifier[row]), int(columns.flags[row]), int(FD_SIZES[columns.dlc[row]])
            special[row] = LegacyRawFrame(0.0, identifier & _ID_MASK, bool(identifier & EXTENDED_BIT), False, False, int(columns.channel[row]) - 1, size,
                                          columns.data[row, :size].tobytes(), True, not flags & FLAG_TX, bool(flags & FLAG_BRS), bool(flags & FLAG_ESI))
        return FrameColumns(columns.channel, columns.identifier, columns.flags, columns.dlc, columns.data[:, :8], special)

    def match(self, columns: FrameColumns, kind: np.ndarray) -> MatchResult:
        """找出一批帧里被规则点名的经典数据帧并给出核对事实。

        参数: columns为一批帧的字段列（originals的结果）；kind为帧型数组（KIND_*）。
        返回: MatchResult。远程帧、错误帧不重建，不在其中；未知报文取最近邻时另含未知的数据帧（规则序号-1）。
            CAN FD数据帧（原帧在special里）逐帧判断后一并给出（FIX-EXPORT-03/N5）。
        异常: ValueError为DBC同ID同帧型仍有多个定义。
        """
        data = kind == KIND_DATA
        on_channel = columns.channel.astype(np.int64) - 1 == self._channel
        # 先按通道与ID整批缩小范围，再按每种帧的事实展开。规则的通道就是来源的DBC通道（配置时已核对）。
        candidate = np.flatnonzero(data & on_channel & np.isin((columns.identifier & np.uint32(_ID_MASK)).astype(np.int64), self._ids))
        result = self._named(columns, candidate)
        if self._nearest:
            result = self._with_unknown(columns, data, on_channel, result)
        special = kind > KIND_REMOTE
        if special.any() and columns.special is not None:
            # 错误帧与CAN FD帧保留着原帧，字段列里没有它们的通道与ID：错误帧不重建，CAN FD数据帧逐帧判断。
            result = _merged(result, self._special(columns, np.flatnonzero(special)))
        return result

    def _special(self, columns: FrameColumns, rows: np.ndarray) -> MatchResult:
        """逐帧判断保留了原帧的CAN FD数据帧（FIX-EXPORT-03/N5）。

        参数: columns为一批帧的字段列（special里有原帧）；rows为这些帧在批里的位置（升序）。
        返回: MatchResult：被点名的帧与经典帧给出同样的事实（帧长按解码器对CAN FD帧的核对）；未知报文取最近邻时另含DBC不认识的。
        异常: ValueError为DBC同ID同帧型仍有多个定义。每种(通道, ID连同扩展)只向DBC上下文问一次。
        """
        found = []
        seen = set()
        for row in rows.tolist():
            frame = columns.special[row]
            if frame is None or frame.is_error_frame or frame.is_remote_frame or not frame.is_fd:
                continue
            key = (frame.channel, frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0))
            facts = self._fd_facts.get(key)
            if facts is None:
                matching = [index for index, rule in enumerate(self._rules) if rule.matches(frame)]
                chosen = next((message for message in (self._context.rule_message(index, frame) for index in matching)
                               if message is not None), None)
                known = frame.channel == self._channel and bool(self._context.is_known_frame(frame))
                facts = self._fd_facts[key] = (matching, known, -1 if chosen is None else int(chosen.length))
            matching, known, length = facts
            if matching:
                bad = False
                if length >= 0 and self._policy is not None:
                    try:
                        check_decode_length(frame, length, self._policy)
                    except ValueError:
                        bad = True
                first = length >= 0 and key not in seen
                if first:
                    seen.add(key)
                found.append((row, matching[0], len(matching), known, bad, first))
            elif self._nearest and not known:
                found.append((row, -1, 0, False, False, False))
        if not found:
            empty = np.empty(0, dtype=np.int64)
            return MatchResult(empty, empty.astype(np.int16), empty.astype(np.uint8), empty.astype(bool), empty.astype(bool),
                               empty.astype(bool))
        hit, rule, hits, known, bad, first = zip(*found)
        return MatchResult(np.array(hit, dtype=np.int64), np.array(rule, dtype=np.int16), np.array(hits, dtype=np.uint8),
                           np.array(known, dtype=bool), np.array(bad, dtype=bool), np.array(first, dtype=bool))

    def _with_unknown(self, columns: FrameColumns, data: np.ndarray, on_channel: np.ndarray, named: MatchResult) -> MatchResult:
        """在被点名的帧之外加上未知的经典数据帧（未知报文取最近邻时）。

        参数: columns为一批帧的字段列；data为各帧是否经典数据帧；on_channel为各帧是否在来源的DBC通道上；named为被点名的帧。
        返回: MatchResult，按批内位置排好；未知报文的规则序号为-1、匹配条数为0、不认识、不核帧长、不交observe。
        异常: 无。未知指不在来源的DBC通道上，或在通道上而DBC不认识这个ID与帧格式（FrameDBCContext.is_known_frame的口径）。
        """
        unknown = data & ~on_channel
        ours = np.flatnonzero(data & on_channel)
        if ours.size:
            keys, inverse = np.unique(columns.identifier[ours], return_inverse=True)
            known = np.array([self._known_key(int(key)) for key in keys.tolist()], dtype=bool)
            unknown[ours[~known[inverse]]] = True
        unknown[named.hit] = False
        extra = np.flatnonzero(unknown)
        zeros = np.zeros(extra.size, dtype=bool)
        return _merged(named, MatchResult(extra, np.full(extra.size, -1, dtype=np.int16), np.zeros(extra.size, dtype=np.uint8),
                                          zeros, zeros, zeros))

    def _known_key(self, key: int) -> bool:
        """判断DBC认不认识来源通道上的一种经典数据帧。参数: key为identifier列的值（最高位为扩展标志）。返回: bool。异常: 无。"""
        known = self._known.get(key)
        if known is None:
            frame = _data_frame(self._channel, key & _ID_MASK, bool(key & EXTENDED_BIT), 0, b'', True)
            known = self._known[key] = bool(self._context.is_known_frame(frame))
        return known

    def _named(self, columns: FrameColumns, candidate: np.ndarray) -> MatchResult:
        """从候选里找出被规则点名的帧并给出核对事实。
        参数: columns为一批帧的字段列；candidate为按通道与ID筛出的候选在批里的位置（升序）。
        返回: MatchResult。异常: ValueError为DBC同ID同帧型仍有多个定义。"""
        empty = np.empty(0, dtype=np.int64)
        result = MatchResult(empty, empty.astype(np.int16), empty.astype(np.uint8), empty.astype(bool), empty.astype(bool),
                             empty.astype(bool))
        if not candidate.size:
            return result
        keys, first, inverse = np.unique(columns.identifier[candidate], return_index=True, return_inverse=True)
        facts = np.array([self._key_facts(int(key)) for key in keys.tolist()], dtype=np.int64).reshape(-1, 4)
        named = facts[inverse, 1] > 0
        hit = candidate[named]
        place = inverse[named]
        rule, hits, known, length = facts[place, 0], facts[place, 1], facts[place, 2] != 0, facts[place, 3]
        code = columns.dlc[hit].astype(np.int64)
        size = np.minimum(code, 8)
        # 解码器的帧长核对（check_decode_length）：DLC所表示的字节数须等于数据字节数；strict还要求等于DBC长度，partial只要求不长于它。
        # 这里都是经典数据帧，数据按min(DLC, 8)存放，DLC 9–15表示8字节与之一致（BUG-ASC-003）；只有超过15的DLC才算结构不符。
        if self._policy is None:
            length_bad = np.zeros(hit.size, dtype=bool)
        else:
            longer = size > length if self._policy == 'partial' else size != length
            length_bad = (length >= 0) & ((code > 15) | longer)
        # 每种帧在这一批里的第一帧：有规则为它选中定义时，逐帧路径读到它会经observe更新或核对规则的帧型。
        observe = np.zeros(hit.size, dtype=bool)
        firsts = np.zeros(candidate.size, dtype=bool)
        firsts[first] = True
        observe[:] = firsts[named] & (length >= 0)
        return MatchResult(hit, rule.astype(np.int16), hits.astype(np.uint8), known, length_bad, observe)

    def bind(self, columns: FrameColumns, row: int) -> None:
        """按逐帧路径解码器的绑定（FrameBindingResolver.fields_for）核对一帧：同一条规则的字段先后见到经典帧与CAN FD帧时报错。
        参数: columns为字段列；row为行号（每种帧在批里的第一帧）。返回: None。
        异常: ValueError为“同一绑定匹配多种实际帧，请补充 is_fd: 信号名”，文字与逐帧路径相同。
        规则的字段按DBC定义写明了是否扩展帧，只有规则省略is_fd时才可能见到两种；报错的是第一条这样的规则的第一个连续量。"""
        frame = _row_frame(columns, row)
        found = []
        for index, rule in enumerate(self._rules):
            if rule.matches(frame) and self._context.rule_message(index, frame) is not None:
                previous = self._bound.get((index, frame.is_extended_id))
                if previous is not None and previous != frame.is_fd:
                    raise ValueError('One binding matches several frame types; add is_fd: ' + rule.continuous[0])
                found.append(index)
        for index in found:
            self._bound[(index, frame.is_extended_id)] = frame.is_fd

    def observe(self, columns: FrameColumns, row: int) -> None:
        """让DBC上下文看一帧，与逐帧路径读到它时相同：确定或核对各规则的实际帧型。
        参数: columns为字段列；row为行号。返回: None。
        异常: ValueError为一帧同时被两条有定义的规则点名，或一条规则先后匹配到两种帧型（文字与逐帧路径相同）。"""
        self._context.observe(_row_frame(columns, row))

    def length_error(self, columns: FrameColumns, row: int) -> ValueError:
        """给出解码器对一帧帧长报的错误。参数: columns为字段列；row为行号（须是length_bad的帧）。
        返回: ValueError（由check_decode_length给出，文字与逐帧路径相同）。异常: DirectExportUnsupported为核对结果与整批判断不一致。
        帧长按解码器所用的定义核对：点名这帧的规则里第一个为它选中的DBC定义。"""
        frame = _row_frame(columns, row)
        chosen = next((message for message in (self._context.rule_message(index, frame)
                                               for index, rule in enumerate(self._rules) if rule.matches(frame))
                       if message is not None), None)
        try:
            check_decode_length(frame, -1 if chosen is None else int(chosen.length), self._policy)
        except ValueError as error:
            return error
        raise DirectExportUnsupported('The frame length check differs from the block check')


class MatchedFrames:
    """第一趟收集到的被点名报文的帧，按列存放，行的先后就是归并先后。

    add()按归并先后追加（调用方保证）；seal()之后各数组可用：file为所属文件在配置里的先后（int32），sequence为全部文件按时间
    归并后的先后（int64，逐行递增），time_ns为分析时间（int64，逐行不减），rule为匹配到的第一条规则的序号（int16，未知报文为-1），
    hits为匹配到的规则条数，known为DBC是否认识这种帧，columns为帧字段（FrameColumns）。deltas为各文件“导出时钟减分析时间”的固定差。
    hits、known供准备重建前的核对使用（FIX-EXPORT-03）。
    行按归并先后存放、分析时间又随之不减，所以一段分析时间对应连续的一段行，查找只要二分，不另建排序下标（FIX-EXPORT-03验收第1轮）。
    内存记账：每收下一行预约_ROW_COST字节（有逐帧处理的帧时另加special列与原帧对象），seal()把各批接成整列时另预约最宽一列的
    临时字节，接好即还。
    """

    def __init__(self, budget: 'ResourceBudget') -> None:
        """建立空表。参数: budget为共享资源账本。返回: None。异常: 无。"""
        self._budget = budget
        self._held_cost = self._rows_cost = self._seal_cost = 0
        self._parts = []
        self.deltas = {}
        self.count = 0
        self.file = self.sequence = self.time_ns = self.rule = self.hits = self.known = self.columns = None

    def add(self, file: np.ndarray, sequence: np.ndarray, time_ns: np.ndarray, rule: np.ndarray, hits: np.ndarray,
            known: np.ndarray, columns: FrameColumns) -> None:
        """追加一批帧。

        参数: file为各帧所属文件的先后；sequence为各帧的归并先后（批内递增，且大于之前各批）；time_ns为分析时间；
            rule为匹配到的第一条规则的序号；hits为匹配到的规则条数；known为DBC是否认识；columns为这些帧的字段列。各数组等长。
        返回: None。异常: DirectExportUnsupported为内存预算不够。
        """
        size = int(sequence.size)
        specials = 0 if columns.special is None else int(np.count_nonzero(np.not_equal(columns.special, None)))
        cost = size * (_ROW_COST + (0 if columns.special is None else _SPECIAL_COLUMN)) + specials * _SPECIAL_COST
        try:
            _reserve_owned_ram(self, cost, '_rows_cost')
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export: collecting the named frames') from error
        # 各列换成存放用的类型；类型已对时不复制。
        self._parts.append([file.astype(np.int32, copy=False), sequence.astype(np.int64, copy=False),
                            time_ns.astype(np.int64, copy=False), rule.astype(np.int16, copy=False),
                            hits.astype(np.uint8, copy=False), known.astype(bool, copy=False), columns])
        self.count += size

    def seal(self) -> None:
        """收集结束，把各批接成整列。参数: 无。返回: None。
        异常: DirectExportUnsupported为内存预算不够，或收到的帧不是按归并先后、分析时间不减（调用方的约定被打破，交逐帧路径）。
        一列一列地接，每接好一列就放掉各批里的这一列：接的过程中多出的只是最宽的一列（每帧8字节）。"""
        parts, self._parts = self._parts, []
        count = self.count
        special = any(part[6].special is not None for part in parts)
        # 有批带special列时，其余各批要补上等长的None：这部分是长期占用；接列时的临时字节接好即还。
        filled = sum(int(part[1].size) for part in parts if part[6].special is None) * _SPECIAL_COLUMN if special else 0
        try:
            _reserve_owned_ram(self, filled, '_rows_cost')
            _reserve_owned_ram(self, count * _SEAL_COST, '_seal_cost')
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export: joining the collected frames into columns') from error
        names = ('file', 'sequence', 'time_ns', 'rule', 'hits', 'known')
        empty = (np.int32, np.int64, np.int64, np.int16, np.uint8, bool)
        for position, name in enumerate(names):
            setattr(self, name, self._joined([part[position] for part in parts], empty[position]))
            for part in parts:
                part[position] = None
        columns = [part[6] for part in parts]
        sizes = [int(part.dlc.size) for part in columns]
        del parts
        if not columns:
            self.columns = FrameColumns.empty(0)
        elif len(columns) == 1:
            self.columns = columns[0]
        else:
            joined = {}
            for name in FrameColumns._ARRAYS:
                joined[name] = self._joined([getattr(part, name) for part in columns], None)
                for part in columns:
                    setattr(part, name, None)
            if special:
                # 没有特殊帧的那几批补上等长的None。
                joined['special'] = np.concatenate([np.full(size, None, dtype=object) if part.special is None else part.special
                                                    for part, size in zip(columns, sizes)])
            self.columns = FrameColumns(joined['channel'], joined['identifier'], joined['flags'], joined['dlc'], joined['data'],
                                        joined.get('special'))
        del columns
        # 行按归并先后存放、分析时间不减是within()只用二分的前提；按约定总成立，不成立时交逐帧路径，不在这里另建下标。
        ordered = bool(np.all(self.sequence[1:] > self.sequence[:-1])) and bool(np.all(self.time_ns[1:] >= self.time_ns[:-1]))
        _release_owned_ram(self, self._seal_cost, '_seal_cost')
        if not ordered:
            raise DirectExportUnsupported('The collected frames are not in merge order with non-decreasing analysis time')

    @staticmethod
    def _joined(arrays: list, dtype: 'type | None') -> np.ndarray:
        """把几批的同一列首尾相接。参数: arrays为各批的数组列表；dtype为没有批时空数组的类型（None表示不会没有批）。
        返回: 数组；只有一批时就是那一批，不复制。异常: 无。"""
        if not arrays:
            return np.empty(0, dtype=dtype)
        return arrays[0] if len(arrays) == 1 else np.concatenate(arrays)

    def within(self, start_ns: int, end_ns: int) -> tuple:
        """给出分析时间在[start_ns, end_ns)内的那一段行。参数: start_ns为范围起点（含）；end_ns为范围终点（不含）。
        返回: (起始行, 终止行)，终止行不含；这一段行按归并先后排列。异常: 无。"""
        low, high = np.searchsorted(self.time_ns, (start_ns, end_ns), side='left')
        return int(low), int(high)

    def at(self, time_ns: int) -> tuple:
        """给出分析时间恰等于time_ns的那一段行。参数: time_ns为分析时间。返回: (起始行, 终止行)，终止行不含。异常: 无。"""
        return (int(np.searchsorted(self.time_ns, time_ns, side='left')), int(np.searchsorted(self.time_ns, time_ns, side='right')))

    def identity_columns(self, rows: 'slice | np.ndarray') -> tuple:
        """给出若干行的通道、ID（连同扩展标志）、是否接收与是否CAN FD；保留了原帧的行从原帧取（字段列里没有它们）。
        参数: rows为一段行（slice）或行号数组。
        返回: (通道uint64数组（从1开始）, ID uint64数组, 接收bool数组, CAN FD bool数组)。异常: 无。"""
        columns = self.columns
        channel = columns.channel[rows].astype(np.uint64)
        identifier = columns.identifier[rows].astype(np.uint64)
        receive = (columns.flags[rows] & FLAG_TX) == 0
        fd = np.zeros(channel.size, dtype=bool)
        if columns.special is not None:
            special = columns.special[rows]
            for position in np.flatnonzero(np.not_equal(special, None)).tolist():
                frame = special[position]
                channel[position] = frame.channel + 1
                identifier[position] = frame.arbitration_id | (EXTENDED_BIT if frame.is_extended_id else 0)
                receive[position], fd[position] = bool(frame.is_rx), bool(frame.is_fd)
        return channel, identifier, receive, fd

    def rows_of(self, sequence: np.ndarray) -> np.ndarray:
        """由归并先后号找回行号。参数: sequence为int64数组，每个值都须是收集到的某一帧的先后号。返回: 行号数组。异常: 无。"""
        return np.searchsorted(self.sequence, sequence)

    def close(self) -> None:
        """放开各列并归还预约的内存。参数: 无。返回: None。异常: 预算退款的原错误，可再次调用。"""
        self._parts = []
        self.file = self.sequence = self.time_ns = self.rule = self.hits = self.known = self.columns = None
        _release_owned_ram(self, self._seal_cost, '_seal_cost')
        _release_owned_ram(self, self._rows_cost, '_rows_cost')


class GeneratedFrames:
    """一份导出范围的重建结果。

    time_ns为各生成帧的网格时刻（分析时间，升序；同一时刻按所依据的原帧先后）；file为所依据原帧的文件先后
    （int32；生成帧沿用那个文件的记录时钟与日期参照）；columns为帧字段（生成的CAN FD帧在columns.special里是帧对象）；
    kind为各生成帧的帧型（KIND_DATA或KIND_FD）；skipped为没有生成的网格点数；
    metadata为清单里reconstruction一项的内容（passthrough与input_frames由写出一侧在收尾时填入）。used为已经写出的个数。
    cost为这份结果占的内存字节数，持有它等待写出的一方按这个数额预约。
    """

    __slots__ = ('time_ns', 'file', 'columns', 'kind', 'skipped', 'metadata', 'used', 'cost')

    def __init__(self, time_ns: np.ndarray, file: np.ndarray, columns: FrameColumns, kind: np.ndarray, skipped: int,
                 metadata: dict, cost: int) -> None:
        """保存各项。
        参数: time_ns为各生成帧的网格时刻（升序）；file为各生成帧所依据原帧的文件先后；columns为各生成帧的字段列；
            kind为各生成帧的帧型；skipped为没有生成的网格点数；metadata为清单里reconstruction一项的内容；
            cost为这份结果占的内存字节数。
        返回: None。异常: 无。"""
        self.time_ns, self.file, self.columns, self.kind = time_ns, file, columns, kind
        self.skipped, self.metadata, self.cost = skipped, metadata, cost
        self.used = 0

    def __len__(self) -> int:
        """返回生成帧数。参数: 无。返回: int。异常: 无。"""
        return int(self.time_ns.size)


class DirectRebuild(FrameRebuildCore):
    """对收集到的帧做重建计算；一个对象可以依次为多份导出范围各算一次。

    计算部分继承FrameRebuildCore，与逐帧路径完全相同；本类只负责准备前的核对、把收集表里的行还原成样本、把生成帧收进数组。
    拥有各规则的位域改写器（DBCFramePatch）与工作数组、结果数组的内存预约；借用DBC上下文与收集表。
    _slot_of把规则序号换成改写器的位置（没有确定定义的规则为-1）；_lengths、_extended、_fd为各改写器所用DBC定义的长度、
    是否扩展帧与是否CAN FD。生成帧按块存放（_times、_sequences、_payload，每块_BLOCK帧），生成的CAN FD帧对象按生成先后
    记在_frames里。
    内存记账（FIX-EXPORT-03验收第1轮）：核对与分组按段处理，每段的临时数组与分组用的行号表先预约再建（_work_cost）；
    生成帧每开一块预约一块（_result_cost）；整理生成帧前另预约排序与取回原帧字段的临时字节（_finish_cost）。三者在run()结束时归还，
    交出去的结果由持有方按GeneratedFrames.cost另行预约。
    """

    def __init__(self, resampling: DirectResampling, matched: MatchedFrames, budget: 'ResourceBudget', *,
                 check_cancel: 'Callable[[], None] | None' = None) -> None:
        """按DBC上下文已经确定的定义建立各规则的改写器。

        参数: resampling为重采样声明；matched为已经seal()的收集表；budget为共享资源账本；
            check_cancel为可选的无参取消回调。
        返回: None。异常: DirectExportUnsupported为改写器构造失败、DBC周期与规则不符（由逐帧路径报出原错误）、
            有帧被一条没有确定DBC定义的规则点名，或内存预算不够。
        """
        self._budget, self._matched, self._context, self._channel = budget, matched, resampling.context, resampling.channel
        self._held_cost = self._result_cost = self._work_cost = self._finish_cost = 0
        self._closed = False
        self.spec, self.backend, self.check_cancel, self.trace = resampling.grid, resampling.backend, check_cancel, False
        self.interval, self._include_end = Interval(0, 0), False
        # 输入帧数与原样保留的帧数由写出一侧数（它知道范围内有多少原帧），这里恒为0。
        self.input_count, self.generated, self.passthrough, self.skipped = 0, 0, 0, 0
        self.grid, self._group_period, self._periods = 0, self.spec.period_ns, ()
        self.patchers, self._names, self._selectors = [], [], []
        self._times, self._sequences, self._payload, self._frames = [], [], [], {}
        rules = self._context.rules
        self._slot_of = np.full(len(rules), -1, dtype=np.int64)
        try:
            pairs = self._context.pairs()
            if self.spec.period_ns is None:
                self._periods = self._context.periods
                if type(self._periods) is not tuple or len(self._periods) != len(pairs):
                    raise ValueError('The DBC message periods do not match the chosen rules')
            positions = {id(rule): index for index, rule in enumerate(rules)}
            for slot, (rule, message) in enumerate(pairs):
                try:
                    patcher = DBCFramePatch(rule, message, budget)
                except BaseException as error:
                    owner = getattr(error, 'frame_patch_cleanup_owner', None)
                    if owner is not None:
                        self.patchers.append(owner)
                    raise
                self.patchers.append(patcher)
                selectors = tuple(signal for signal in message.signals if signal.is_multiplexer)
                # 与逐帧读取交给重建的字段相同：连续量加全部复用选择器。
                self._names.append(frozenset((*rule.continuous, *(signal.name for signal in selectors))))
                self._selectors.append(selectors)
                self._slot_of[positions[id(rule)]] = slot
            self._lengths = np.array([int(message.length) for _, message in pairs], dtype=np.int64)
            self._extended = np.array([bool(message.is_extended_frame) for _, message in pairs], dtype=bool)
            self._fd = np.array([bool(message.is_fd) for _, message in pairs], dtype=bool)
            self._require_slots()
        except (ValueError, TypeError) as error:
            self.close()
            raise DirectExportUnsupported(str(error)) from error
        except BaseException:
            self.close()
            raise

    def _reserve(self, amount: int, slot: str, purpose: str) -> None:
        """预约一笔内存。参数: amount为字节数；slot为记账的字段名；purpose为用途（写进退回原因）。返回: None。
        异常: DirectExportUnsupported为内存预算不够（交逐帧路径）；取消回调的异常原样传出。"""
        try:
            _reserve_owned_ram(self, amount, slot)
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export: ' + purpose) from error

    def _require_slots(self) -> None:
        """核对被点名的帧都只涉及已经确定DBC定义的规则。参数: 无。返回: None。
        异常: DirectExportUnsupported为有帧被没有确定定义的规则点名——逐帧路径的重建只认有定义的规则，这种帧在那里原样保留，
            直接导出不另写这种口径，交逐帧路径；或内存预算不够。"""
        missing = [rule for index, rule in enumerate(self._context.rules) if self._slot_of[index] < 0]
        matched = self._matched
        if not missing or not matched.count:
            return
        # 逐段取出被点名的帧的（ID连同扩展标志、是否CAN FD），合成一个数（ID左移一位，最低位为CAN FD）去重。
        self._reserve(min(matched.count, _CHUNK) * _CHUNK_ROW_COST, '_work_cost', 'checking rule definitions')
        seen = set()
        for start in range(0, matched.count, _CHUNK):
            named = start + np.flatnonzero(matched.rule[start:start + _CHUNK] >= 0)
            if named.size:
                _, identifier, _, fd = matched.identity_columns(named)
                seen.update(np.unique((identifier << np.uint64(1)) | fd.astype(np.uint64)).tolist())
        _release_owned_ram(self, self._work_cost, '_work_cost')
        for value in sorted(seen):
            key = value >> 1
            frame = _data_frame(self._channel, key & _ID_MASK, bool(key & EXTENDED_BIT), 0, b'', True)
            if value & 1:
                frame = replace(frame, is_fd=True)
            if any(rule.matches(frame) for rule in missing):
                raise DirectExportUnsupported('Some frames are named by a rebuild rule without a DBC definition')

    def _output(self, item: 'ExportCANFrame | SkippedCANFrame', identity: tuple = ()) -> None:
        """收下一个结果。参数: item为生成帧或未生成说明；identity为报文身份（不使用）。返回: None。
        异常: DirectExportUnsupported为内存预算不够。生成帧只记网格时刻、所依据原帧的先后号与新载荷。"""
        if type(item) is SkippedCANFrame:
            self.skipped += 1
            return
        frame = item.frame
        fill = self.generated % _BLOCK
        if fill == 0:
            # 每开一块先预约一整块；块按帧数事先建好，之后只按位置写，不会扩容搬家。
            self._reserve(_BLOCK * _BLOCK_COST, '_result_cost', 'holding generated frames')
            self._times.append(array('q', bytes(8 * _BLOCK)))
            self._sequences.append(array('q', bytes(8 * _BLOCK)))
            self._payload.append(bytearray(8 * _BLOCK))
        if frame.is_fd:
            # CAN FD帧整帧存下（载荷最多64字节），写出时逐帧处理。
            self._reserve(_SPECIAL_COST, '_result_cost', 'holding generated CAN FD frames')
            self._frames[self.generated] = frame
        self._times[-1][fill] = item.time_ns
        self._sequences[-1][fill] = item.sequence
        # 经典帧只存8字节载荷，其余字段取所依据原帧那一行。
        self._payload[-1][8 * fill:8 * fill + 8] = frame.data[:8].ljust(8, b'\x00')
        self.generated += 1

    def _check(self, low: int, high: int) -> None:
        """准备重建前，按逐帧路径的先后与文字核对[low, high)这段行里被点名的帧（FIX-EXPORT-03）。

        参数: low为要核对的这段行在收集表里的起始行号（含，行按归并先后排列）；high为这段行的终止行号（不含）。
        返回: None。异常: 同_check_rows；DirectExportUnsupported为帧型核对与整批判断不一致。
        逐段核对：段按归并先后排列，先出问题的段里先出问题的那一帧就是逐帧路径先报的那一帧。临时数组的内存由调用方预约。
        """
        for start in range(low, high, _CHUNK):
            rows = start + np.flatnonzero(self._matched.rule[start:min(start + _CHUNK, high)] >= 0)
            if rows.size:
                self._check_rows(rows)

    def _check_rows(self, rows: np.ndarray) -> None:
        """核对一段被点名的帧。

        参数: rows为被点名的帧的行号（升序，即归并先后）。
        返回: None。异常: ValueError为一帧匹配多条规则、DBC不认识这帧或帧长与所选定义不符（文字同逐帧路径）；
            改写器accept_frame的原错误（帧型与所选定义不符）；DirectExportUnsupported为帧型核对与整批判断不一致。
        逐帧路径按先后逐帧核对，对一帧依次查：匹配多条规则、DBC不认识或帧长不符、帧型与定义不符；第一处不符就报错。
        这里整批算出每帧哪一项不符，取先后最早的一帧报它的第一项。
        """
        matched = self._matched
        multiple = matched.hits[rows] > 1
        slot = self._slot_of[matched.rule[rows].astype(np.int64)]
        code = matched.columns.dlc[rows].astype(np.int64)
        extended = (matched.columns.identifier[rows] & np.uint32(EXTENDED_BIT)) != 0
        # 经典数据帧DLC 9–15表示8字节（BUG-ASC-003），与逐帧路径的stated_payload_length一致；超过15才算长度错。
        unknown = ~matched.known[rows] | (code > 15) | (np.minimum(code, 8) != self._lengths[slot])
        mismatch = extended != self._extended[slot]
        special = matched.columns.special
        if special is not None:
            # CAN FD帧的字段在原帧里：按逐帧路径同样的条件逐帧判断（DLC所表示的字节数等于实际字节数并等于定义长度；帧型与定义相符）。
            # 经典帧DLC 9–15表示8字节（BUG-ASC-003），所以用stated_payload_length而不是直接比dlc。
            for position, frame in enumerate(special[rows].tolist()):
                if frame is not None:
                    length = int(self._lengths[slot[position]])
                    unknown[position] = (not matched.known[rows[position]] or stated_payload_length(frame) != len(frame.data)
                                         or len(frame.data) != length)
                    mismatch[position] = (frame.is_extended_id != bool(self._extended[slot[position]])
                                          or frame.is_fd and not self._fd[slot[position]])
        found = np.flatnonzero(multiple | unknown | mismatch)
        if not found.size:
            return
        first = int(found[0])
        if multiple[first]:
            raise ValueError(MULTIPLE_RULES_TEXT)
        if unknown[first]:
            raise ValueError(UNKNOWN_FRAME_TEXT)
        # 帧型与所选定义不符：交改写器按它自己的核对报原错误。
        self.patchers[int(slot[first])].accept_frame(_row_frame(matched.columns, int(rows[first])))
        raise DirectExportUnsupported('The frame type check differs from the block check')

    def _group_codes(self, start: int, stop: int, heads: dict, known: dict, identities: list) -> np.ndarray:
        """给[start, stop)这段行里的每一帧编上报文身份的组号。

        参数: start为要编组号的这段行在收集表里的起始行号（含）；stop为这段行的终止行号（不含）；
            heads为已经编号的（通道、规则、CAN FD、方向）组合（合成数 → 位置），新组合追加进去；
            known为已经编号的身份（合成数 → 组号），新身份追加进去；
            identities为各组号的身份tuple（与逐帧路径的分组身份相同：规则位置或-1、通道的JSON文字、ID、扩展、FD、方向），
            新身份追加进去。
        返回: int64组号数组。异常: 无。
        身份合成一个64位数：先把（通道、规则序号加1、是否CAN FD、是否接收）合成一个数，在本段里去重后换成它在heads里的位置
        （不同的这种组合极少），再左移32位并上ID（连同扩展标志）；本段再去重一次，新的合成数编新组号。
        通道左移18位、规则序号加1左移2位（规则序号为int16，加1后不超过16位），合起来不超过50位。
        """
        matched = self._matched
        channel, identifier, receive, fd = matched.identity_columns(slice(start, stop))
        rule = matched.rule[start:stop].astype(np.int64)
        head = channel << np.uint64(18)
        head |= (rule + 1).astype(np.uint64) << np.uint64(2)
        head |= fd.astype(np.uint64) << np.uint64(1)
        head |= receive.astype(np.uint64)
        values, place = np.unique(head, return_inverse=True)
        dense = np.array([heads.setdefault(value, len(heads)) for value in values.tolist()], dtype=np.uint64)
        key = dense[place.reshape(-1)] << np.uint64(32)
        key |= identifier
        del head, place, dense
        values, first, place = np.unique(key, return_index=True, return_inverse=True)
        codes = np.empty(values.size, dtype=np.int64)
        for position, value in enumerate(values.tolist()):
            code = known.get(value)
            if code is None:
                row = int(first[position])
                index, raw_id = int(rule[row]), int(identifier[row])
                code = known[value] = len(identities)
                identities.append((-1 if index < 0 else int(self._slot_of[index]), json.dumps(int(channel[row]) - 1),
                                   raw_id & _ID_MASK, int(bool(raw_id & EXTENDED_BIT)), int(fd[row]), int(receive[row])))
            codes[position] = code
        return codes[place.reshape(-1)]

    def _rebuild(self, low: int, high: int) -> None:
        """对[low, high)这段行（一份导出范围内收集到的帧）分组并逐组重建。

        参数: low为这份导出范围内收集到的帧在收集表里的起始行号（含）；high为它们的终止行号（不含）。返回: None。
        异常: ValueError为重建计算报错；DirectExportUnsupported为解码报错或内存预算不够；取消回调的异常原样传出。
        先按报文身份（规则、通道、ID连同扩展标志、CAN FD、方向）分组，组内按归并先后（即分析时间、归并先后）；未知报文的规则为-1。
        分组不对全部行排序：第一遍逐段编组号并数出各组的帧数，按身份排好各组、定下各组在行号表里的起点；第二遍逐段把行号
        按组放进行号表（同组的行保持原来的先后）。行号表每行4字节（行数超过int32时8字节），先预约再建。
        各组按身份排先后，与逐帧路径相同，几组都报错时先报的是同一组。
        """
        heads, known, identities = {}, {}, []
        counts = np.zeros(0, dtype=np.int64)
        for start in range(low, high, _CHUNK):
            codes = self._group_codes(start, min(start + _CHUNK, high), heads, known, identities)
            counted = np.bincount(codes, minlength=len(identities))
            counts = np.concatenate((counts, np.zeros(counted.size - counts.size, dtype=np.int64))) + counted
        sequence = sorted(range(len(identities)), key=identities.__getitem__)
        begin = np.zeros(len(identities), dtype=np.int64)
        begin[sequence] = np.concatenate(([0], np.cumsum(counts[sequence])[:-1]))
        size = high - low
        dtype = np.int32 if self._matched.count <= np.iinfo(np.int32).max else np.int64
        self._reserve(size * np.dtype(dtype).itemsize, '_work_cost', 'row number table for grouping')
        order = np.empty(size, dtype=dtype)
        cursor = begin.copy()
        for start in range(low, high, _CHUNK):
            codes = self._group_codes(start, min(start + _CHUNK, high), heads, known, identities)
            # 段内按组号稳定排序，算出每行在本组里排第几，加上本组的当前位置，就是它在行号表里的位置。
            position = np.argsort(codes, kind='stable')
            ranked = codes[position]
            firsts = np.flatnonzero(np.concatenate(([True], ranked[1:] != ranked[:-1])))
            rank = np.arange(ranked.size) - np.repeat(firsts, np.diff(np.append(firsts, ranked.size)))
            order[cursor[ranked] + rank] = start + position
            cursor += np.bincount(codes, minlength=cursor.size)
        for code in sequence:
            rows = order[int(begin[code]):int(begin[code] + counts[code])]
            identity = identities[code]
            if identity[0] < 0:
                # 未知报文：没有改写器，_group按最近邻取整帧。
                self._group(self._unknown_samples(rows), None, identity)
            else:
                self._group(self._samples(rows, identity[0]), self.patchers[identity[0]], identity)

    @staticmethod
    def _rows(rows: np.ndarray):
        """逐个交出行号；每次只把一小段转成Python整数，不为整组建列表。参数: rows为行号数组。返回: 生成器（int）。异常: 无。"""
        for start in range(0, rows.size, 4096):
            yield from rows[start:start + 4096].tolist()

    def _unknown_samples(self, rows: np.ndarray):
        """把收集表里一个未知报文身份的若干行依次还原成样本（未知报文取最近邻时）。

        参数: rows为行号数组（已按分析时间、归并先后排好）。
        返回: 生成器，逐个交出FrameSample：原帧与导出时钟，不解码，没有物理值与复用布局，known为False——
            与逐帧路径交给重建的未知报文相同。异常: 无。
        """
        matched = self._matched
        for row in self._rows(rows):
            time_ns = int(matched.time_ns[row])
            output_ns = time_ns + matched.deltas[int(matched.file[row])]
            yield FrameSample(ExportCANFrame(int(matched.sequence[row]), time_ns, output_ns,
                                             _row_frame(matched.columns, row, output_ns / 10**9), ()), (), (), False, True)

    def _samples(self, rows: np.ndarray, slot: int):
        """把收集表里一个报文身份的若干行依次还原成样本。

        参数: rows为行号数组（已按分析时间、归并先后排好）；slot为规则在patchers里的位置。
        返回: 生成器，逐个交出FrameSample。异常: DirectExportUnsupported为cantools解码报错（交逐帧路径）；改写器核对帧型的原错误。
        每个样本的字段与逐帧读取交给重建的相同：原帧、连续量与复用选择器的物理值、选择器的原始码。
        """
        matched, patcher, names, selectors = self._matched, self.patchers[slot], self._names[slot], self._selectors[slot]
        columns, message = matched.columns, patcher.message
        for row in self._rows(rows):
            time_ns = int(matched.time_ns[row])
            output_ns = time_ns + matched.deltas[int(matched.file[row])]
            frame = _row_frame(columns, row, output_ns / 10**9)
            patcher.accept_frame(frame)
            try:
                values = message.decode(frame.data, decode_choices=False, allow_truncated=True)
                layout = tuple((signal.name, int(signal.conversion.numeric_scaled_to_raw(values[signal.name])))
                               for signal in selectors if signal.name in values)
            except Exception as error:
                # 解码失败在逐帧路径由解码器按它的政策处理（报错或记为无值）；这里不另写一套，交逐帧路径。
                raise DirectExportUnsupported('Failed to decode a frame being resampled: ' + type(error).__name__) from error
            yield FrameSample(ExportCANFrame(int(matched.sequence[row]), time_ns, output_ns, frame, ()),
                              tuple((name, value) for name, value in values.items() if name in names), layout, True, True)

    def _drained(self, blocks: list, count: int, dtype: type) -> np.ndarray:
        """把生成帧的一列存放块接成恰好count项的数组，接好就放掉这些块。
        参数: blocks为存放块列表（取完后清空）；count为项数；dtype为元素类型。返回: 新数组。异常: 无。"""
        pieces = [np.frombuffer(block, dtype=dtype) for block in blocks]
        blocks.clear()
        if not pieces:
            return np.empty(0, dtype=dtype)
        size = pieces[0].size
        pieces[-1] = pieces[-1][:count - size * (len(pieces) - 1)]
        return pieces[0].copy() if len(pieces) == 1 else np.concatenate(pieces)

    def _finish(self) -> GeneratedFrames:
        """把这份范围的生成帧整理成按写出先后排列的列。参数: 无。返回: GeneratedFrames。
        异常: DirectExportUnsupported为内存预算不够。
        写出的先后：按网格时刻；同一时刻按所依据原帧的归并先后（逐帧路径的排序键相同）。各组的生成帧交错，一般要排一次序。
        临时字节：存放块之外，接列、排序与取回原帧字段时同时存在的数组每帧最多再多_FINISH_COST字节；有CAN FD帧时另有special列。
        """
        count, matched = self.generated, self._matched
        fd = len(self._frames)
        self._reserve(count * (_FINISH_COST + (_SPECIAL_COLUMN if fd else 0)), '_finish_cost', 'arranging generated frames')
        times = self._drained(self._times, count, np.int64)
        sequence = self._drained(self._sequences, count, np.int64)
        payload = self._drained(self._payload, count * 8, np.uint8).reshape(count, 8)
        order = None
        if count > 1:
            later, same = times[1:] > times[:-1], times[1:] == times[:-1]
            ordered = bool(np.all(later | same & (sequence[1:] > sequence[:-1])))
            del later, same
            if not ordered:
                order = np.lexsort((sequence, times))
                times = times[order]
                sequence = sequence[order]
                payload = payload[order]
        base = matched.rows_of(sequence)
        del sequence
        source = matched.columns
        special, kind = None, np.full(count, KIND_DATA, dtype=np.uint8)
        if fd:
            # 生成的CAN FD帧：帧对象放进special，帧型记为CAN FD，写出时逐帧处理。
            marked = np.zeros(count, dtype=bool)
            marked[np.fromiter(self._frames, dtype=np.int64, count=fd)] = True
            special = np.full(count, None, dtype=object)
            where = np.flatnonzero(marked if order is None else marked[order])
            origin = where if order is None else order[where]
            special[where] = [self._frames[index] for index in origin.tolist()]
            kind[where] = KIND_FD
        del order
        generated = FrameColumns(source.channel[base], source.identifier[base], source.flags[base], source.dlc[base], payload,
                                 special)
        cost = count * _RESULT_COST + ((count * _SPECIAL_COLUMN + fd * _SPECIAL_COST) if fd else 0)
        return GeneratedFrames(times, matched.file[base], generated, kind, self.skipped, self._reconstruction_metadata(), cost)

    def _drop_output(self) -> None:
        """放掉生成帧的存放块。参数: 无。返回: None。异常: 无。"""
        self._times, self._sequences, self._payload, self._frames = [], [], [], {}

    def run(self, interval: Interval, include_end: bool) -> GeneratedFrames:
        """为一份导出范围算出生成帧。

        参数: interval为导出范围（分析时间，含起点不含终点）；include_end为整会话导出写到最后一条记录时为True
            （网格仍不含终点；恰在终点的帧只作最后一段的右端点，BUG-RESAMPLE-004，与逐帧路径相同）。
        返回: GeneratedFrames。异常: ValueError为范围内的帧不符合重建要求（见_check）或重建计算报错（与逐帧路径相同）；
            DirectExportUnsupported为解码报错或内存预算不够；取消回调的异常原样传出。
        """
        matched = self._matched
        self.interval, self._include_end = interval, include_end
        self.generated = self.skipped = 0
        self._drop_output()
        try:
            low, high = matched.within(interval.start_ns, interval.end_ns)
            if include_end:
                # 行按分析时间排列，恰在终点的帧紧接在范围内的帧之后，并进来作右端点；网格不含终点，它们自己不生成网格帧。
                high = matched.at(interval.end_ns)[1]
            # 核对与分组按段处理：每段的临时数组按段的行数预约。
            self._reserve(min(high - low, _CHUNK) * _CHUNK_ROW_COST, '_work_cost', 'checking and grouping')
            # 逐帧路径先核对范围内被点名的全部帧，再分组计算。未知报文不核对。
            self._check(low, high)
            if high > low:
                self._rebuild(low, high)
            _release_owned_ram(self, self._work_cost, '_work_cost')
            return self._finish()
        except BudgetExceededError as error:
            raise DirectExportUnsupported('The memory budget is not enough for direct export') from error
        finally:
            self._drop_output()
            # 工作数组与存放块都已放掉；交出去的结果由调用方按它的cost另行记账。
            _release_owned_ram(self, self._work_cost, '_work_cost')
            _release_owned_ram(self, self._finish_cost, '_finish_cost')
            _release_owned_ram(self, self._result_cost, '_result_cost')

    def close(self) -> None:
        """关闭各规则的改写器并归还预约。参数: 无。返回: None。异常: 关闭或退款的原错误，可再次调用。"""
        if self._closed:
            return
        while self.patchers:
            self.patchers[-1].close()
            self.patchers.pop()
        self._matched = self._context = None
        self._drop_output()
        for slot in ('_work_cost', '_finish_cost', '_result_cost'):
            _release_owned_ram(self, getattr(self, slot), slot)
        self._closed = True
