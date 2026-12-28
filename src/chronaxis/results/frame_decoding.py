"""解码导出的取值（CAN-TOOLS-03/B2）：把一批帧按DBC或位段解成每个信号的原始码，并给出各种帧的计数。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节第2、3、5小节，决定见Docs/Decisions/CAN-TOOLS-03.md第4、6、17、25项。

做什么: 输入一组按时间排好的帧（通道、ID、帧型、DLC、数据字节、写出时刻），按（通道、报文ID、帧类型）分组：
    - 选出这种帧用DBC里的哪个报文定义（与分析解码相同的规则，legacy.binding.select_message），以及要导出的信号（DecodedColumn）；
    - 对一组帧整批取各信号的原始码：DBC信号与位段都借PERF-ROUND3-01的整批取值（sources.dbc_columns.MessageColumns.codes），
      取不了的（IEEE浮点、跨9个字节等）逐帧交cantools（只解这一个信号，scaling=False）；
    - 字节串位置（超过8个字节的位段，CAN-TOOLS-04/B3）原样取出那几个字节，不经过cantools；
    - 一个信号只在“帧长放得下它、满足位段only_if、属于它的多路复用分支”的帧上取值，其余帧不算它的一次取值（一列里不留空）；
    - 计数：读到的帧、解码的帧、DBC里没有的报文（按通道、ID）、不在配了DBC的通道上、没选中的报文、错误帧、远程帧、
      比DBC短的帧与比DBC长的帧（按报文）、多路页不在DBC里的帧（按报文）。
输出: 出现条件相同的信号归为一组（SignalSet：同一报文、同一多路分支、同一only_if），一批帧里每组交出一次：sink(SignalSet, 写出时刻数组, 各信号的取值)，
    时间不减；同一报文既有经典帧又有CAN FD帧时，按帧的先后合在一起交出（BUG-DECODE-001）。
写法（物理值、取值表文字、原始码）在写表时才定（results.decoded_csv），写MF4时存原始码加换算（results.decoded_mf4）；这里只给原始码，几种写法用的是同一份取值。
多路页不在DBC里（决定第25项）: 多路选择信号照常取值；各分支信号在这一帧没有取值；不中止，按报文计数。
    分析解码（decode_policy为strict或partial）在这种帧上cantools报错后整帧都记为没有值（选择信号也没有）；这里与它不同。
约束: 不读文件；cantools只在需要逐帧取值时用到（在本模块的函数里导入）。
"""

from types import SimpleNamespace

import numpy as np

from .direct_frames import EXTENDED_BIT, KIND_ERROR, KIND_FD, KIND_REMOTE

_MAX_BYTES = 64  # CAN FD一帧最多64个数据字节。
DECODED = 'decoded'  # 这种帧有要导出的信号。
NOT_IN_DBC = 'not_in_dbc'  # 通道配了DBC，但DBC里没有这个报文（也没有位段信号用它）。
NO_DBC = 'no_dbc_channel'  # 通道没有配DBC（也没有位段信号用它）。
NOT_CHOSEN = 'not_chosen'  # DBC里有这个报文，但messages与signals都没选它。


class DecodedColumn:
    """要导出的一个信号：表头、位版式、取值的办法，以及读的过程中累计的取值次数。

    不变量: 同一个DecodedColumn的取值按写出时刻不减地交出（调用方保证帧按时间排好）。
    """

    __slots__ = ('key',  # 区分信号的键。
                 'layout',  # 位版式（planning.frame_signals.SignalLayout）。
                 'channel',  # 写出时的通道（从1起）。
                 'frame_id',  # 报文ID。
                 'is_extended',  # 报文是否扩展帧；位段没写时为None。
                 'message',  # DBC报文定义；位段为None。
                 'dbc',  # DBC文件名；位段为None。
                 'name',  # 表头里的名字。
                 'unit',  # 单位；没有时为None。
                 'header',  # 数值列的表头。
                 'order',  # 列的先后。
                 'target',  # signals里查到的那一项；messages与全部报文时为None。
                 'needed',  # 帧至少要几个字节才取得到。
                 'table',  # 整批取原始码的对象（sources.dbc_columns.MessageColumns）；字节串为None。
                 'formats',  # 逐帧取值时按帧长的cantools位格式；用到时才建。
                 'selectors',  # 多路复用各层的选择信号与允许的取值。
                 'dtype',  # 原始码的数组类型；字节串为恰好这么多字节的void类型。
                 'count',  # 已交出的取值次数。
                 'files')  # 写表时填：所在的文件名。

    def __init__(self, key: tuple, layout: 'SignalLayout', channel: int, frame_id: int, is_extended: 'bool | None',
                 message: 'cantools.database.can.Message | None', dbc: 'str | None', name: str, unit: 'str | None', order: tuple,
                 target: 'FrameTarget | None' = None, raw: bool = False) -> None:
        """记下信号的身份并备好取值的办法。

        参数:
            key (tuple): 区分信号的键（DBC信号为(通道, 报文定义的id, 信号名)，位段为(通道, 'bits', 名字)）；
            layout (SignalLayout): 位版式（planning.frame_signals）；
            channel (int): 写出时的通道（从1起）；
            frame_id (int): 报文ID；
            is_extended (bool | None): 报文是否扩展帧；位段没写时为None；
            message (cantools.database.can.Message | None): DBC报文定义；位段为None；
            dbc (str | None): DBC文件名（不含目录）；位段为None；
            name (str): 表头里的名字（DBC信号名或位段信号的name）；
            unit (str | None): 单位；没有时为None；
            order (tuple): 列的先后（通道、报文ID、DBC信号在前位段在后、在报文或signals里的先后）；
            target (FrameTarget | None): signals里查到的那一项，用来核对帧类型（写了is_fd等时）；messages与全部报文时为None；
            raw (bool): 这张表按原始码写（values: raw）时为True，表头末尾加raw标记，写回时由表头就知道格子里是原始码（CAN-TOOLS-04/F1）。
        返回: None。异常: cantools构造位格式的错误原样传出。
        """
        from .frame_edit import _needed_bytes
        from ..sources.dbc_columns import MessageColumns
        self.key, self.layout, self.channel, self.frame_id, self.is_extended = key, layout, channel, frame_id, is_extended
        self.message, self.dbc, self.name, self.unit, self.order, self.target = message, dbc, name, unit, order, target
        place = dbc if dbc is not None else 'bits'
        where = message.name if message is not None else f'0x{frame_id:X}'
        # 表头：信号名(通道,报文名,DBC文件名)；位段为名字(通道,报文ID,bits)。按原始码写时末尾加raw；字节串没有物理值与原始码之分，不加。
        self.header = f'{name}({channel},{where},{place}' + (',raw)' if raw and not layout.is_bytes else ')')
        self.needed = layout.bits.needed_bytes if layout.is_bytes else _needed_bytes(layout.signal)  # 帧至少要有几个字节才取得到这个信号。
        # 整批取原始码：DBC信号用它所在报文的定义；位段用由位段参数造的单信号定义（与分析的位段取值相同）；字节串直接取字节，不用。
        self.table = None if layout.is_bytes else MessageColumns(message if message is not None else layout.bits.decoder())
        self.formats = None  # 逐帧取值时按帧长的cantools位格式；用到时才建。
        # 多路复用各层：(选择信号的cantools定义, 它至少要几个字节, 允许的取值)；不受多路复用影响时为空。
        self.selectors = tuple((branch.selector.signal, _needed_bytes(branch.selector.signal), np.array(branch.ids, dtype=np.int64))
                               for branch in layout.branch)
        signed, length = layout.signed, layout.length
        self.dtype = (np.dtype((np.void, length // 8)) if layout.is_bytes else np.float64 if layout.is_float else
                      np.uint64 if not signed and length == 64 else np.int64)  # 原始码的数组类型。
        self.count = 0  # 已交出的取值次数。
        self.files = ()  # 写表时填：这个信号所在的文件名。

    def codes(self, payloads: np.ndarray, lengths: np.ndarray) -> np.ndarray:
        """取这些帧上这个信号的原始码（调用方已只留下取得到它的帧）。

        参数: payloads (np.ndarray): uint8矩阵(N, 宽)，宽不小于needed与报文长度，帧长以外的字节为0；
            lengths (np.ndarray): 各帧的数据字节数（int64，都不小于needed）。
        返回: self.dtype的数组，形状(N,)。
        异常: cantools逐帧取值的错误原样传出。
        做法: 先整批取（与cantools逐帧取原始码相同）；整批取不了时逐帧交cantools，只解这一个信号。字节串把那几列字节当作一项取出。
        """
        if self.layout.is_bytes:
            first = self.layout.bits.first
            return np.ascontiguousarray(payloads[:, first:self.needed]).view(self.dtype)[:, 0]
        raw = self.table.codes(payloads, self.layout.signal.name)
        if raw is not None:
            return raw.astype(self.dtype, copy=False)
        from cantools.database.utils import decode_data
        from .frame_edit import _formats
        if self.formats is None:
            self.formats = _formats(self.layout.signal, self.needed)
        signal, name = self.layout.signal, self.layout.signal.name
        values = [decode_data(row[:size].tobytes(), int(size), [signal], self.formats[int(size)], False, False, False, False)[name]
                  for row, size in zip(payloads, lengths.tolist())]
        return np.array(values, dtype=self.dtype)

    @property
    def family(self) -> tuple:
        """出现条件：相同的信号在同样的帧上取值，归为一组。参数: 无。返回: 可以作字典键的元组（通道、报文、帧类型、多路分支、only_if）。异常: 无。"""
        place = ('bits', self.frame_id) if self.message is None else id(self.message)
        kinds = None if self.target is None else (self.target.is_extended, self.target.is_fd)
        return self.channel, place, kinds, tuple((branch.selector.name, tuple(branch.ids)) for branch in self.layout.branch), self.layout.only_if


class SignalSet:
    """出现条件相同的一组信号，共用一条时间轴。

    只有一种情况下组里有的信号有值、有的没有：帧比DBC短，放不下后面的信号。
    """

    __slots__ = ('columns',  # 组里的DecodedColumn，按列的先后。
                 'least',  # 组里至少有一个信号有值时，帧最少几个字节。
                 'most')  # 组里全部信号都有值时，帧最少几个字节。

    def __init__(self, columns: list) -> None:
        """参数: columns (list): family相同的DecodedColumn，不为空。返回: None。异常: 无。"""
        self.columns = tuple(sorted(columns, key=lambda column: column.order))
        self.least, self.most = min(column.needed for column in columns), max(column.needed for column in columns)


class _Kind:
    """一种帧（通道、报文ID、扩展帧、CAN FD相同）的解码安排，每种帧第一次遇到时定下。"""

    __slots__ = ('category',  # DECODED、NOT_IN_DBC、NO_DBC或NOT_CHOSEN。
                 'message',  # 选中的DBC报文定义；没有时为None。
                 'columns',  # 要导出的DecodedColumn。
                 'sets',  # columns按出现条件分成的SignalSet。
                 'table',  # 报文的整批取值对象；没有时为None。
                 'pages')  # 各多路选择信号与DBC定义了的页。

    def __init__(self, category: str, message: object, columns: tuple, sets: tuple, table: object, pages: tuple) -> None:
        """记下各项。

        参数: category (str): DECODED、NOT_IN_DBC、NO_DBC或NOT_CHOSEN；message (object): 选中的DBC报文定义或None；
            columns (tuple): 要导出的DecodedColumn；sets (tuple): 它们分成的SignalSet；table (object): 报文的整批取值对象（MessageColumns）或None；
            pages (tuple): 报文里各多路选择信号：(cantools定义, 至少几个字节, DBC里定义了的取值数组)，用来数多路页不在DBC里的帧。
        返回: None。异常: 无。
        """
        self.category, self.message, self.columns, self.sets, self.table, self.pages = category, message, columns, sets, table, pages


class FrameDecoder:
    """一次解码导出的取值与计数。

    状态: columns为全部要导出的信号（按建立的先后；导出全部报文时随报文出现逐个建立）；counts与按报文、按ID的计数在读的过程中累加。
    """

    def __init__(self, dbcs: 'DbcChannels', choice: 'DecodeChoice') -> None:
        """按要导出的报文与信号建好列（导出全部报文时列在读到报文时才建）。

        参数: dbcs (DbcChannels): 各通道的DBC；choice (DecodeChoice): 要导出哪些信号（can_decode.read_choice的结果）。
        返回: None。异常: cantools构造位格式的错误原样传出。
        """
        self._dbcs, self._every, self._raw = dbcs, choice.every, choice.values == 'raw'
        self.columns = {}  # 键→DecodedColumn，按建立的先后。
        self._kinds = {}  # 帧种类的键→_Kind。
        self._sets = {}  # DecodedColumn.family→SignalSet；同一报文的几种帧型共用。
        self._chosen = {}  # (通道, 报文定义的id)→这个报文里选中的DBC信号列（messages与signals里的DBC信号）。
        self._bits = []  # signals里的位段信号列。
        self.counts = dict(read=0, decoded=0, no_dbc_channel=0, not_chosen=0, error=0, remote=0)  # 各种帧的帧数。
        self.not_in_dbc = {}  # (通道, 报文ID)→DBC里没有的报文的帧数。
        self.short = {}  # 报文名→比DBC短的帧数。
        self.longer = {}  # 报文名→比DBC长的帧数。
        self.pages = {}  # 报文名→多路页不在DBC里的帧数。
        for channel, dbc, message in choice.messages:
            for signal in message.signals:
                self._chosen.setdefault((channel, id(message)), []).append(self._dbc_column(channel, dbc, message, signal, None))
        for item in choice.signals:
            for target in item.field.targets:
                if target.message is None:
                    order = (target.channel, target.frame_id, 1, 0, len(self._bits))
                    column = DecodedColumn((target.channel, 'bits', item.name), target.layout, target.channel, target.frame_id,
                                           target.is_extended, None, None, item.name, item.unit, order, target, self._raw)
                    self.columns[column.key] = column
                    self._bits.append(column)
                    continue
                dbc = dbcs.get(target.channel)
                message = next(entry for entry in dbc.database.messages if entry.name == target.message and entry.frame_id == target.frame_id)
                signal = next(entry for entry in message.signals if entry.name == target.layout.name)
                columns = self._chosen.setdefault((target.channel, id(message)), [])
                column = self._dbc_column(target.channel, dbc, message, signal, target)
                if column not in columns:
                    columns.append(column)

    def _dbc_column(self, channel: int, dbc: 'DbcFile', message: object, signal: object, target: 'FrameTarget | None') -> DecodedColumn:
        """取（或建立）一个DBC信号的列；同一信号只有一列。

        参数: channel (int): 通道；dbc (DbcFile): 这个通道的DBC；message (object): cantools报文定义；signal (object): cantools信号；
            target (FrameTarget | None): signals里查到的那一项（核对帧类型用）；messages与全部报文时为None。
        返回: DecodedColumn。异常: cantools构造位格式的错误原样传出。
        """
        key = (channel, id(message), signal.name)
        if key not in self.columns:
            from ..planning.frame_signals import _layout
            position = next(index for index, entry in enumerate(message.signals) if entry is signal)
            order = (channel, message.frame_id, 0, int(message.is_extended_frame), position)
            self.columns[key] = DecodedColumn(key, _layout(signal, message, dbc.labels), channel, message.frame_id, message.is_extended_frame,
                                              message, dbc.path.name, signal.name, signal.unit or None, order, target, self._raw)
        return self.columns[key]

    def _kind(self, channel: int, frame_id: int, extended: bool, fd: bool) -> _Kind:
        """定下一种帧的解码安排（每种帧只算一次）。

        参数: channel (int): 写出时的通道；frame_id (int): 报文ID（不含扩展帧标志）；extended (bool): 是否扩展帧；fd (bool): 是否CAN FD帧。
        返回: _Kind。异常: ValueError为DBC里同一ID同一帧类型有几份定义、实际帧也分不清用哪一份。
        """
        key = (channel, frame_id, extended, fd)
        if key in self._kinds:
            return self._kinds[key]
        from ..legacy.binding import select_message
        from ..sources.dbc_columns import MessageColumns
        dbc = self._dbcs.get(channel)
        message = None
        if dbc is not None:
            candidates = tuple(entry for entry in dbc.database.messages if entry.frame_id == frame_id)
            # 与分析解码相同：按实际帧型选唯一定义，同型优先，DBC标为FD而实际是经典帧也认。
            message = select_message(candidates, SimpleNamespace(is_extended_id=extended, is_fd=fd)) if candidates else None
        columns = []
        if message is not None:
            if self._every:
                columns = [self._dbc_column(channel, dbc, message, signal, None) for signal in message.signals]
            else:
                columns = [column for column in self._chosen.get((channel, id(message)), ())
                           if column.target is None or column.target.accepts(extended, fd)]
        columns += [column for column in self._bits
                    if column.channel == channel and column.frame_id == frame_id and column.target.accepts(extended, fd)]
        if columns:
            category = DECODED
        elif message is not None:
            category = NOT_CHOSEN
        else:
            category = NOT_IN_DBC if dbc is not None else NO_DBC
        pages, table = (), None
        if message is not None and columns:
            from .frame_edit import _needed_bytes
            table = MessageColumns(message)
            # 各多路选择信号在DBC里定义了哪些页：下级信号的multiplexer_ids之和。
            pages = tuple((signal, _needed_bytes(signal), np.array(sorted({int(item) for child in message.signals
                                                                           if child.multiplexer_signal == signal.name
                                                                           for item in child.multiplexer_ids or ()}), dtype=np.int64))
                          for signal in message.signals if signal.is_multiplexer)
        families = {}
        for column in columns:
            families.setdefault(column.family, []).append(column)
        sets = tuple(self._sets.setdefault(family, SignalSet(items)) for family, items in families.items())
        plan = _Kind(category, message, tuple(columns), sets, table, pages)
        self._kinds[key] = plan
        return plan

    def decode(self, kind: np.ndarray, channel: np.ndarray, identifier: np.ndarray, data: np.ndarray, lengths: np.ndarray,
               times: np.ndarray, sink: 'Callable') -> None:
        """解一批按时间排好的帧，把各组信号取到的原始码交给sink。

        参数:
            kind (np.ndarray): 帧型（direct_frames.KIND_*，uint8）；
            channel (np.ndarray): 写出时的通道（从1起，改号以后）；
            identifier (np.ndarray): 报文ID，最高位为扩展帧标志（错误帧的没有意义）；
            data (np.ndarray): 数据字节(N, 宽度)，宽度至少8；
            lengths (np.ndarray): 各帧的数据字节数（int64；经典帧DLC 9至15也只有8个字节）；
            times (np.ndarray): 各帧的写出时刻（int64纳秒，不减）；
            sink (Callable): sink(SignalSet, 写出时刻数组, 取值)，取值与SignalSet.columns一一对应，每项是(原始码数组, 有值的帧)：
                第二项为None表示每一帧都有值，否则是与时刻等长的布尔数组，原始码数组只含有值的那些帧。
        返回: None（计数累加在self上）。异常: ValueError为DBC里同一ID的定义分不清；cantools逐帧取值的错误原样传出。
        """
        count = int(kind.size)
        self.counts['read'] += count
        if not count:
            return
        frame_id = (identifier & np.uint32(0x1FFFFFFF)).astype(np.int64)
        extended = (identifier & np.uint32(EXTENDED_BIT)) != 0
        fd = kind == KIND_FD
        remote, error = kind == KIND_REMOTE, kind == KIND_ERROR
        self.counts['error'] += int(error.sum())
        self.counts['remote'] += int(remote.sum())
        usable = ~(error | remote)
        if not usable.any():
            return
        # 按（通道、ID、扩展帧、FD）分组：同一种帧的解码安排相同，整组一次取值；组内保持时间先后。
        code = ((channel.astype(np.int64) << 34) | (fd.astype(np.int64) << 33) | (extended.astype(np.int64) << 32) | frame_id)
        picked = np.flatnonzero(usable)
        keys, inverse = np.unique(code[picked], return_inverse=True)
        order = np.argsort(inverse, kind='stable')
        bounds = np.searchsorted(inverse[order], np.arange(keys.size + 1))
        found = {}  # SignalSet→[(帧在本批里的下标, 写出时刻, 取值), ...]，几种帧型各一项。
        for number, value in enumerate(keys.tolist()):
            members = picked[order[bounds[number]:bounds[number + 1]]]
            plan = self._kind(value >> 34, value & 0x1FFFFFFF, bool(value >> 32 & 1), bool(value >> 33 & 1))
            if plan.category != DECODED:
                if plan.category == NOT_IN_DBC:
                    key = (value >> 34, value & 0x1FFFFFFF)
                    self.not_in_dbc[key] = self.not_in_dbc.get(key, 0) + int(members.size)
                else:
                    self.counts[plan.category] += int(members.size)
                continue
            self.counts['decoded'] += int(members.size)
            self._decode_kind(plan, members, data, lengths, times, found)
        for group, pieces in found.items():
            _, stamps, values = pieces[0] if len(pieces) == 1 else _merged(pieces)
            for column, (codes, _) in zip(group.columns, values):
                column.count += int(codes.size)
            sink(group, stamps, values)

    def _decode_kind(self, plan: _Kind, members: np.ndarray, data: np.ndarray, lengths: np.ndarray,
                     times: np.ndarray, found: dict) -> None:
        """解同一种帧的一组帧。

        参数: plan (_Kind): 这种帧的解码安排；members (np.ndarray): 这组帧在本批里的下标（时间先后）；data (np.ndarray): 本批的数据字节；
            lengths (np.ndarray): 各帧的数据字节数；
            times (np.ndarray): 各帧的写出时刻；found (dict): 解出的取值加进这里，写法见decode。
        返回: None。异常: 同decode。
        """
        size = lengths[members]
        width = max([8, plan.message.length if plan.message is not None else 0] + [column.needed for column in plan.columns])
        width = min(max(width, int(size.max()) if size.size else 0), _MAX_BYTES)
        payloads = np.zeros((members.size, width), dtype=np.uint8)
        common = min(width, data.shape[1])
        payloads[:, :common] = data[:, :common][members]
        stamp = times[members]
        message = plan.message
        if message is not None:
            # 比DBC规定的短或长的帧：短帧里取得到的信号照取（与分析解码allow_truncated相同），按报文计数。
            shorter, longer = int((size < message.length).sum()), int((size > message.length).sum())
            if shorter:
                self.short[message.name] = self.short.get(message.name, 0) + shorter
            if longer:
                self.longer[message.name] = self.longer.get(message.name, 0) + longer
        selected = {}  # 选择信号名→这组帧上它的值（换算后取整，与cantools比多路编号的口径相同）。
        unknown = np.zeros(members.size, dtype=bool)
        for signal, needed, defined in plan.pages:
            values = self._selector(plan, signal, payloads, selected)
            # 选择信号取得到、它自己的上级分支也成立，而取值不在DBC定义的页里：这一帧各分支信号都没有取值，计一次。
            unknown |= (size >= needed) & ~np.isin(values, defined) & self._branch_open(plan, signal, payloads, size, selected)
        if unknown.any():
            self.pages[message.name] = self.pages.get(message.name, 0) + int(unknown.sum())
        for group in plan.sets:
            first = group.columns[0]
            valid = size >= group.least
            for byte, expected in first.layout.only_if:
                valid &= (size > byte) & (payloads[:, byte] == expected)
            for signal, needed, ids in first.selectors:
                valid &= (size >= needed) & np.isin(self._selector(plan, signal, payloads, selected), ids)
            chosen = np.flatnonzero(valid)
            if not chosen.size:
                continue
            rows, room = payloads[chosen], size[chosen]
            whole = int(room.min()) >= group.most
            values = []
            for column in group.columns:
                good = None if whole else room >= column.needed
                if good is None or good.all():
                    values.append((column.codes(rows, room), None))
                else:
                    values.append((column.codes(rows[good], room[good]) if good.any() else np.zeros(0, column.dtype), good))
            found.setdefault(group, []).append((members[chosen], stamp[chosen], values))

    def _branch_open(self, plan: _Kind, signal: object, payloads: np.ndarray, size: np.ndarray, selected: dict) -> np.ndarray:
        """一个多路选择信号自己的上级分支是否成立（多层多路复用时用）。

        参数: plan (_Kind): 解码安排；signal (object): 选择信号的cantools定义；payloads (np.ndarray): 数据字节；
            size (np.ndarray): 帧长；selected (dict): 已算出的选择信号值。
        返回: bool数组；没有上级时全为True。异常: 无。
        """
        result = np.ones(size.size, dtype=bool)
        by_name = {entry.name: entry for entry in plan.message.signals}
        current = signal
        while current.multiplexer_signal is not None and current.multiplexer_signal in by_name:
            parent = by_name[current.multiplexer_signal]
            from .frame_edit import _needed_bytes
            ids = np.array([int(item) for item in current.multiplexer_ids or ()], dtype=np.int64)
            result &= (size >= _needed_bytes(parent)) & np.isin(self._selector(plan, parent, payloads, selected), ids)
            current = parent
        return result

    def _selector(self, plan: _Kind, signal: object, payloads: np.ndarray, selected: dict) -> np.ndarray:
        """一个多路选择信号在这组帧上的值（换算后取整），一组帧里只算一次。

        参数: plan (_Kind): 解码安排；signal (object): 选择信号的cantools定义；payloads (np.ndarray): 数据字节；
            selected (dict): 这组帧已算出的选择信号值（会补进去）。
        返回: int64数组（帧长不够的帧上是无意义的值，由调用方按帧长去掉）。异常: cantools逐帧取值的错误原样传出。
        做法: 与cantools相同，用换算后的值比多路编号（Message._get_mux_number取int）；系数为1、偏移为0时就是原始码。
        """
        if signal.name not in selected:
            raw = plan.table.codes(payloads, signal.name)
            if raw is None:
                from cantools.database.utils import decode_data
                from .frame_edit import _formats, _needed_bytes
                formats = _formats(signal, _needed_bytes(signal))
                width = payloads.shape[1]
                raw = np.array([decode_data(row.tobytes(), width, [signal], formats[width], False, False, False, False)[signal.name]
                                for row in payloads], dtype=np.float64)
            scale, offset = signal.scale, signal.offset
            if scale == 1 and offset == 0:
                selected[signal.name] = raw.astype(np.int64)
            else:
                selected[signal.name] = np.trunc(raw.astype(np.float64) * scale + offset).astype(np.int64)
        return selected[signal.name]


def _merged(pieces: list) -> tuple:
    """同一组信号在几种帧型里的取值，按帧的先后合成一份。

    参数: pieces (list): 几份(帧在本批里的下标, 写出时刻, 取值)，写法见FrameDecoder.decode。返回: 合好的一份，写法相同。异常: 无。
    """
    places = np.concatenate([piece[0] for piece in pieces])
    order = np.argsort(places)
    values = []
    for cells in zip(*(piece[2] for piece in pieces)):
        good = np.concatenate([np.ones(piece[0].size, bool) if mask is None else mask for piece, (_, mask) in zip(pieces, cells)])
        codes = np.concatenate([codes for codes, _ in cells])
        # 原始码只有有值的帧才有：先记下每一帧用第几个，再按新的先后取。
        used = (np.cumsum(good) - 1)[order][good[order]]
        values.append((codes[used], None if good.all() else good[order]))
    return places[order], np.concatenate([piece[1] for piece in pieces])[order], values
