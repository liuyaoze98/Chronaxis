"""原始报文CSV的整批解析：把一块文本按数组运算切成行和列，一次读出常见写法的整批报文（FIX-CSV-01）。

要解决的问题：原读取逐行用标准库解析、逐字段用正则核对，每帧约58微秒；十个真实文件（935万帧）只分析要545秒。
这里把同样的核对改成对整块字节做数组运算，常见写法的行不再逐行处理。

输入：CSVBatchPlan（由来源声明与已绑定表头的列位置得到，说明每个字段在第几列、按什么规则读）和一块以换行结尾的字节。
输出：CSVBlock——每一行的起止位置；哪些行“整批读通”（fast）；整批读通的行的时间、通道、ID、帧格式、方向、DLC与数据。

整批读通的含义：这一行的每个用到的字段都符合一种规范写法，按本模块读出的值与原逐行解析（BoundCANCSVLayout.map_row、
CSVClock.parse、_csv_frame）读出的值相同。只要有一处拿不准——多余的空白、引号、控制字符、没有登记的文字、
远程帧/错误帧/CAN FD帧、长度与数据对不上、时间比纳秒更细——这一行就不算读通，由调用方交给原逐行解析，
由它交出记录或报出原来的错误。所以“哪些行算一帧、报什么错”不由本模块决定。

整个文件不适合整批解析时（时间是ISO文本、时间/ID/数据来自固定值、分隔符是字母数字等），CSVBatchPlan.build返回None，
调用方整文件走原逐行解析。一块里出现双引号时（字段可能跨行），CSVBlock.has_quote为True，调用方从这一块起改回逐行。

规范写法（strip为True时先去掉两端的空格；strip为False时两端不能有空格）:
- 时间：numeric为“整数[.小数]”，小数位不超过单位到纳秒的位数（不发生舍入）；clock为“时:分:秒[.1至9位小数]”；
  clock-ms-us-v1为“时:分:秒.毫秒.微秒”，毫秒、微秒各1至3位。
- ID：十六进制（可带0x）或十进制，按来源声明的进制；自动进制时0x开头为十六进制、纯数字为十进制（0b开头交原解析）。
- 通道：十进制。长度与DLC：按声明的进制，十六进制可带0x。
- 数据：spaced为两位十六进制的字节、之间一个空格；contiguous为连续的两位十六进制；最多8个字节。
- 方向、帧格式、帧类型等文字字段：与value_map的某个键逐字节相同；没有value_map时与原解析认得的常用文字相同
  （rx/tx/true/false/接收/发送、data/remote/error/数据帧/远程帧/错误帧，英文只认全小写、全大写、首字母大写三种写法）。
- 只认经典数据帧：帧类型为data，不是CAN FD，BRS/ESI为False，标准帧ID不超过0x7ff，DLC与数据字节数相符（DLC 9至15对应8字节）。
- 非ASCII字节只能出现在上面逐字节比对过的文字字段里；别处出现的（可能是编码错误）交原解析。

只解析用得到的行（PERF-ROUND3-01/G4）：scan_csv_block给了selected（调用方只用得到的报文ID）时，先对全部行只读ID，
ID读得出又不在selected里的行不再解析其余字段，也不再核对写法；其余的行照上面的规则完整解析。真实文件里用得到的报文
通常只占百分之几，这样一块的解析时间约减到三分之一。

本模块不读文件、不保存状态，scan_csv_block可以在线程里对不同的块同时调用。时间先后、跨午夜、行号与计数由调用方处理。
"""

import codecs

import numpy as np

from .raw_csv_layout import BOOL_FIELDS

CSV_BLOCK_BYTES = 1024 * 1024  # 每次读入的字节数。
SCAN_COST_FACTOR = 16  # 整批处理一块时，各种下标与掩码数组约为块大小的这个倍数（按它预约内存）。
MAX_LINE_BYTES = 60000  # 更长的行交原解析（它在65536字节处报错）。
_ENCODINGS = frozenset(('utf-8', 'utf-8-sig', 'ascii', 'gbk', 'cp1252', 'iso8859-1'))
_TRIM_STEPS = 8  # 两端最多整批去掉的空格数；更多的交原解析。
_HEX = np.full(256, -1, dtype=np.int16)
for _text, _base in ((b'0123456789', 0), (b'abcdef', 10), (b'ABCDEF', 10)):
    for _offset, _char in enumerate(_text):
        _HEX[_char] = _base + _offset
_UNIT_DIGITS = {'s': 9, 'ms': 6, 'us': 3, 'ns': 0}  # 各单位到纳秒的十进制位数。
# 原解析（raw_csv_layout._common_value）不区分大小写认得的常用文字；这里只列最常见的几种写法，其余交原解析。
_DIRECTION_WORDS = {'rx': True, 'tx': False, 'true': True, 'false': False, '接收': True, '发送': False}
_BOOL_WORDS = {'true': True, 'false': False}
_KIND_WORDS = {'data': 'data', 'remote': 'remote', 'error': 'error', '数据帧': 'data', '远程帧': 'remote', '错误帧': 'error'}


def _variants(word: str) -> set:
    """列出一个常用文字的几种大小写写法。参数: word为全小写的文字。返回: 写法的集合。异常: 无。
    两个字母的词列全四种大小写组合（Rx、rX都常见）；更长的英文词只列全小写、全大写、首字母大写。"""
    if not word.isascii():
        return {word}
    if len(word) == 2:
        return {first + second for first in (word[0], word[0].upper()) for second in (word[1], word[1].upper())}
    return {word, word.upper(), word.capitalize()}


def _table(name: str, mapping: 'ColumnMapping', codec: str) -> list:
    """为一个文字字段建立“字节→值”的对照表。

    参数: name为规范字段名；mapping为ColumnMapping（取自某一列）；codec为文件编码的规范名。
    返回: [(键的字节, 值, 其中非ASCII字节数)]，键不重复。异常: 无；不能用该编码写出的键不会出现在文件里，直接略去。
    有value_map时只认它的键（原解析也是逐字符严格相等）；没有时认原解析认得的常用文字。
    """
    if mapping.value_map is not None:
        pairs = dict(mapping.value_map)
    else:
        words = _DIRECTION_WORDS if name == 'is_rx' else _KIND_WORDS if name == 'frame_kind' else _BOOL_WORDS
        pairs = {text: value for word, value in words.items() for text in _variants(word)}
    table = []
    for text, value in pairs.items():
        try:
            data = text.encode('utf-8' if codec == 'utf-8-sig' else codec)
        except UnicodeError:
            continue
        table.append((data, value, sum(byte >= 128 for byte in data)))
    return table


def _fixed_value(name: str, mapping: 'ColumnMapping'):
    """取一个固定值字段经映射后的值。参数: name为规范字段名；mapping为ColumnMapping（fixed）。返回: 映射后的值。异常: 无。
    布局构造时已经核对过固定值能映射成合法的值，这里按同样的规则再取一次。"""
    from .raw_csv_layout import _common_value
    value = mapping.fixed
    return mapping.value_map[value] if mapping.value_map is not None else _common_value(name, value)


class CSVBatchUnavailable(Exception):
    """这个来源或这一块不能整批解析（来源不适合、内存预算不够、出现双引号、一行过长）；要全部帧字段的调用方据此改走逐条读取。"""


class CSVBatchPlan:
    """一个CSV来源整批解析的做法：每个字段在第几列、按什么规则读。由build()建立，建立后不变。

    位置都是从0开始的列号。time、identifier、data为(列号, 是否去空格)。
    channel为('fixed', 0基通道)或('column', 列号, 是否去空格)。
    flags按字段名给出：('absent',)表示布局没有这个字段；('fixed', 值)；('column', 列号, 是否去空格, 对照表)。
    kind为('fixed', 'data')或('column', 列号, 是否去空格, 对照表)。
    code、length为('absent',)、('fixed', 整数)或('column', 列号, 是否去空格)。
    needs_flags为True表示帧格式或CAN FD标志缺列，要由调用方按（通道，ID）向绑定查询。
    """

    __slots__ = ('delimiter', 'width', 'time', 'time_format', 'unit_digits', 'identifier', 'id_base', 'data', 'contiguous',
                 'channel', 'channel_origin', 'flags', 'kind', 'code', 'length', 'length_base', 'needs_flags')

    @classmethod
    def build(cls, spec: 'CANCSVSpec', bound: 'BoundCANCSVLayout', uint: 'Callable[..., int]') -> 'CSVBatchPlan | None':
        """由来源声明与已绑定的列位置建立整批解析的做法。

        参数: spec为CANCSVSpec；bound为BoundCANCSVLayout；uint为原读取器解析非负整数的函数（raw_csv._uint），
            用来按完全相同的规则换算固定值。
        返回: CSVBatchPlan；这个来源不适合整批解析时返回None（调用方整文件走原逐行解析）。异常: 无。
        """
        layout = spec.layout
        codec = codecs.lookup(layout.encoding).name
        delimiter = layout.delimiter
        # 分隔符须是不会出现在数字、十六进制、时间文字里的单个ASCII符号。
        if codec not in _ENCODINGS or ord(delimiter) >= 128 or delimiter.isalnum() or delimiter in '.:+-_':
            return None
        if spec.time.format not in ('numeric', 'clock', 'clock-ms-us-v1'):
            return None
        fields = {name: (mapping, position) for name, mapping, position in bound.bindings}
        if any(fields[name][1] is None for name in ('timestamp', 'frame_id', 'data')):
            return None
        plan = cls()
        plan.delimiter = ord(delimiter)
        plan.time_format, plan.unit_digits = spec.time.format, _UNIT_DIGITS[spec.time.unit]
        plan.id_base, plan.length_base, plan.channel_origin = spec.id_base, spec.length_base, spec.channel_origin
        plan.contiguous = spec.payload_style == 'contiguous'
        plan.time, plan.identifier, plan.data = (
            (fields[name][1], fields[name][0].strip) for name in ('timestamp', 'frame_id', 'data'))
        mapping, position = fields['channel']
        if position is None:
            try:
                channel = uint(mapping.fixed, 10, 65536, 'CSV channel') - spec.channel_origin
            except ValueError:
                return None
            if channel < 0:
                return None
            plan.channel = ('fixed', channel)
        else:
            plan.channel = ('column', position, mapping.strip)
        plan.flags = {}
        for name in ('is_rx', 'is_extended', 'is_fd', 'bitrate_switch', 'error_state_indicator'):
            if name not in fields:
                plan.flags[name] = ('absent',)
                continue
            mapping, position = fields[name]
            plan.flags[name] = (('fixed', _fixed_value(name, mapping)) if position is None
                                else ('column', position, mapping.strip, _table(name, mapping, codec)))
        # 固定为CAN FD、固定带BRS/ESI、固定为远程帧或错误帧的来源，没有一行能整批读通。
        if any(plan.flags[name] == ('fixed', True) for name in ('is_fd', 'bitrate_switch', 'error_state_indicator')):
            return None
        mapping, position = fields['frame_kind']
        if position is None:
            if _fixed_value('frame_kind', mapping) != 'data':
                return None
            plan.kind = ('fixed', 'data')
        else:
            plan.kind = ('column', position, mapping.strip, _table('frame_kind', mapping, codec))
        for name, attribute, limit in (('dlc_code', 'code', 15), ('payload_length', 'length', 8)):
            if name not in fields:
                setattr(plan, attribute, ('absent',))
                continue
            mapping, position = fields[name]
            if position is None:
                try:
                    value = uint(mapping.fixed, spec.length_base, limit, 'CSV length')
                except ValueError:
                    return None
                setattr(plan, attribute, ('fixed', value))
            else:
                setattr(plan, attribute, ('column', position, mapping.strip))
        plan.needs_flags = plan.flags['is_extended'][0] == 'absent' or plan.flags['is_fd'][0] == 'absent'
        positions = [plan.time[0], plan.identifier[0], plan.data[0]]
        positions += [item[1] for item in (plan.channel, plan.kind, plan.code, plan.length, *plan.flags.values()) if item[0] == 'column']
        plan.width = max(positions) + 1
        return plan


class CSVBlock:
    """一块CSV文本整批处理后的结果。各数组与行一一对应（count行）。

    raw为这一块的字节；start为每行第一个字节的位置，newline为每行换行符的位置。has_quote为True时块里有双引号，
    其余数组都没有计算。fast为这一行是否整批读通；下面各数组只在fast为True的行上有意义：
    stamp为时间（numeric为换成纳秒后的值，日内格式为当天的纳秒；都还没有加跨日与配置的偏移）；
    identifier为报文ID；channel为0基通道；extended为帧格式（1扩展、0标准、-1表示缺列要查绑定）；
    rx为方向（1接收、0发送、-1表示布局没有方向）；dlc为记录里的DLC（有DLC列时是它的编码，否则是数据字节数）；
    size为数据字节数；data形状为(count, 8)，没有用到的字节为0。
    time_begin、time_length为时间单元格（未去空格）在raw里的位置，取时间原文用。
    skip_ok为这一行是否可以只凭ID就跳过（按ID跳行的入口用）：整批读通，或者整行是干净的ASCII且ID读得出。
    id_ok为ID是否读得出（skip_ok为True而fast为False的行，identifier也有意义）。
    rows为None，或“只解析用得到的行”时实际完整解析了的块内行号（升序）；其余的行除identifier、id_ok、skip_ok外没有意义。
    """

    __slots__ = ('raw', 'count', 'start', 'newline', 'has_quote', 'fast', 'skip_ok', 'id_ok', 'stamp', 'identifier', 'channel',
                 'extended', 'rx', 'dlc', 'size', 'data', 'time_begin', 'time_length', 'rows')


def scan_csv_block(plan: CSVBatchPlan, raw: bytes, selected: 'np.ndarray | None' = None, edges: bool = False) -> CSVBlock:
    """整批处理一块CSV文本。

    参数: plan为CSVBatchPlan；raw为bytes，须以换行符结尾（调用方按行切块），其中不含表头与要跳过的行；
        selected为None，或调用方只用得到的报文ID（升序int64数组，PERF-ROUND3-01/G4）；
        edges为True时这一块的第一行与最后一行也完整解析（调用方靠它们统计来源的首末时间），只在给了selected时有意义。
    返回: CSVBlock。异常: 无；任何不完全符合规范写法的行只是fast为False，由调用方交原逐行解析。
    给了selected时分两步：先对全部行只读报文ID；ID读得出、又不在selected里的行就此跳过，不再解析也不再核对它的时间、
    通道、数据、长度和其余单元格（其中的写法错误不再发现）；其余的行——ID在selected里的、ID读不出的、以及edges要的首末行——
    照常解析并核对全部字段，行号记在rows里。被跳过的行在返回的各数组里除identifier、id_ok、skip_ok外没有意义。
    分隔符可能是多字节字符的后一个字节时（如竖线）不这样做，全部行完整解析，rows为None。
    """
    block = CSVBlock()
    block.raw = raw
    buffer = np.frombuffer(raw, dtype=np.uint8)
    newline = np.flatnonzero(buffer == 10)
    count = block.count = int(newline.size)
    start = np.empty(count, dtype=np.int64)
    if count:
        start[0] = 0
        start[1:] = newline[:-1] + 1
    block.start, block.newline = start, newline
    block.has_quote = b'"' in raw
    block.rows = None
    if block.has_quote or not count:
        block.fast = block.skip_ok = block.id_ok = np.zeros(count, dtype=bool)
        return block
    top = buffer.size - 1
    stop = newline.astype(np.int64)
    # 行尾的回车不属于最后一个单元格（标准库CSV解析同样去掉它）。
    carriage = (stop > start) & (buffer[np.maximum(stop - 1, 0)] == 13)
    stop -= carriage
    marks = np.flatnonzero(buffer == plan.delimiter)
    first = np.searchsorted(marks, start)
    cells = np.searchsorted(marks, stop) - first + 1
    if not marks.size:
        marks = np.zeros(1, dtype=np.int64)
    last_mark = marks.size - 1
    def quality(rows: 'np.ndarray | None') -> tuple:
        """按行统计控制字符（行尾的回车、换行、作分隔符的制表符除外）与非ASCII字节。

        参数: rows为None（全部行），或块内行号数组（只看这些行，其余行的字节不读）。
        返回: (这一行是否干净的bool数组, 各行非ASCII字节数的int32数组)，与rows等长；rows为None时与全部行等长。
        异常: 无。干净指没有控制字符、长度不到一条记录的上限、单元格不超过4096个。
        """
        if rows is None:
            odd = (buffer < 32) | (buffer == 127)
            odd[newline] = False
            odd[stop[carriage]] = False
            if plan.delimiter < 32:
                odd[buffer == plan.delimiter] = False
            line_odd = np.add.reduceat(odd, start, dtype=np.int32) > 0 if odd.any() else np.zeros(count, dtype=bool)
            high = buffer >= 128
            line_high = np.add.reduceat(high, start, dtype=np.int32) if high.any() else np.zeros(count, dtype=np.int32)
            return ~line_odd & ((newline - start) < MAX_LINE_BYTES) & (cells <= 4096), line_high
        if not rows.size:
            return np.zeros(0, dtype=bool), np.zeros(0, dtype=np.int32)
        # 把这些行的字节（各含行尾的换行符，保证每段非空）依次取出来，再按段统计。
        begin, lengths = start[rows], newline[rows] - start[rows] + 1
        offsets = np.cumsum(lengths) - lengths
        piece = buffer[np.repeat(begin - offsets, lengths) + np.arange(int(lengths.sum()), dtype=np.int64)]
        odd = (piece < 32) | (piece == 127)
        odd[offsets + lengths - 1] = False
        returned = carriage[rows]
        odd[(offsets + stop[rows] - begin)[returned]] = False
        if plan.delimiter < 32:
            odd[piece == plan.delimiter] = False
        line_odd = np.add.reduceat(odd, offsets, dtype=np.int32) > 0
        line_high = np.add.reduceat(piece >= 128, offsets, dtype=np.int32)
        return ~line_odd & ((lengths - 1) < MAX_LINE_BYTES) & (cells[rows] <= 4096), line_high

    def fields(start: np.ndarray, stop: np.ndarray, first: np.ndarray, cells: np.ndarray, clean: 'np.ndarray | None',
               only_id: bool) -> dict:
        """解析一批行的各个字段。

        参数: start为这批行各自的行首位置（可以是全部行，也可以是其中一部分）；stop为各行的行尾位置；
            first为各行第一个分隔符的序号；cells为各行的单元格数；clean为这批行是否干净（只读报文ID时不用，可为None）；
            only_id为True时只读报文ID。这几个数组等长。
        返回: dict——id_ok、identifier；only_id为False时另有fast、matched_high、stamp、time_begin、time_length、channel、
            extended、rx、dlc、size、data。
        异常: 无。
        """
        count = int(start.size)
        matched_high = np.zeros(count, dtype=np.int32)
        fast = np.ones(count, dtype=bool) if only_id else clean & (cells >= plan.width)

        def cell(position: int, strip: bool) -> tuple:
            """取每行第position列的单元格。参数: position为列号；strip为是否去掉两端空格。
            返回: (起点, 长度, 是否可用)；没有这一列、或两端空格多到整批去不完的行，可用为False。异常: 无。"""
            present = cells > position
            begin = start if position == 0 else np.where(present, marks[np.minimum(first + position - 1, last_mark)] + 1, 0)
            end = np.where(cells > position + 1, marks[np.minimum(first + position, last_mark)], stop)
            length = np.where(present, end - begin, 0)
            if not strip:
                return begin, length, present
            for _ in range(_TRIM_STEPS):
                lead = (length > 0) & (buffer[np.minimum(begin, top)] == 32)
                if not lead.any():
                    break
                begin = begin + lead
                length = length - lead
            for _ in range(_TRIM_STEPS):
                tail = (length > 0) & (buffer[np.minimum(begin + length - 1, top)] == 32)
                if not tail.any():
                    break
                length = length - tail
            edge = (length > 0) & ((buffer[np.minimum(begin, top)] == 32) | (buffer[np.minimum(begin + np.maximum(length, 1) - 1, top)] == 32))
            return begin, length, present & ~edge

        def at(begin: np.ndarray, offset: 'int | np.ndarray') -> np.ndarray:
            """取每个单元格第offset个字节。参数: begin为起点数组；offset为整数或数组。返回: int64数组。异常: 无。"""
            return buffer[np.minimum(begin + offset, top)].astype(np.int64)

        def decimal(begin: np.ndarray, length: np.ndarray, digits: int) -> tuple:
            """读一批十进制数。参数: begin为各单元格的起点；length为各单元格的字节数；digits为允许的最多位数。返回: (值, 是否合格)。异常: 无。"""
            value = np.zeros(count, dtype=np.int64)
            good = (length >= 1) & (length <= digits)
            for position in range(int(min(length.max(initial=0), digits))):
                inside = position < length
                digit = at(begin, position) - 48
                good &= ~inside | ((digit >= 0) & (digit <= 9))
                value = np.where(inside, value * 10 + digit, value)
            return value, good

        def hexadecimal(begin: np.ndarray, length: np.ndarray, digits: int, prefix: str) -> tuple:
            """读一批十六进制数。参数: begin为各单元格的起点；length为各单元格的字节数；digits为允许的最多位数；
            prefix为'optional'（可带0x）、'required'（必须带0x）或'none'（不带）。返回: (值, 是否合格)。异常: 无。"""
            marked = (length >= 3) & (at(begin, 0) == 48) & ((at(begin, 1) | 32) == 120)
            if prefix == 'none':
                marked = np.zeros(count, dtype=bool)
            begin = begin + 2 * marked
            length = length - 2 * marked
            value = np.zeros(count, dtype=np.int64)
            good = (length >= 1) & (length <= digits)
            if prefix == 'required':
                good &= marked
            for position in range(int(min(length.max(initial=0), digits))):
                inside = position < length
                digit = _HEX[buffer[np.minimum(begin + position, top)]].astype(np.int64)
                good &= ~inside | (digit >= 0)
                value = np.where(inside, value * 16 + digit, value)
            return value, good

        def number(begin: np.ndarray, length: np.ndarray, base: 'int | str', digits: int) -> tuple:
            """按声明的进制读一批非负整数（规则同原读取器的_uint）。参数: begin为各单元格的起点；length为各单元格的字节数；base为10、16或'auto'；
            digits为十六进制时允许的最多位数。返回: (值, 是否合格)。异常: 无。"""
            if base == 16:
                return hexadecimal(begin, length, digits, 'optional')
            plain, fine = decimal(begin, length, 10)
            if base == 10:
                return plain, fine
            # 自动进制：0x开头按十六进制，纯数字按十进制；0b开头的二进制交原解析。
            hexed, marked = hexadecimal(begin, length, digits, 'required')
            return np.where(marked, hexed, plain), marked | fine

        def word(begin: np.ndarray, length: np.ndarray, table: list) -> tuple:
            """把一批文字单元格与对照表逐字节比对。参数: begin为各单元格的起点；length为各单元格的字节数；table为_table()的结果。
            返回: (命中的表项序号，没有命中为-1; 命中项的非ASCII字节数)。异常: 无。"""
            found = np.full(count, -1, dtype=np.int64)
            extra = np.zeros(count, dtype=np.int32)
            for index, (text, _, weight) in enumerate(table):
                same = (length == len(text)) & (found < 0)
                for position, char in enumerate(text):
                    if not same.any():
                        break
                    same &= buffer[np.minimum(begin + position, top)] == char
                found[same] = index
                extra[same] = weight
            return found, extra

        def flag(name: str) -> np.ndarray:
            """读一个布尔字段。参数: name为规范字段名。返回: int8数组，1为True、0为False、-1为布局没有这个字段；
            读不出的行已从fast里去掉。异常: 无。"""
            nonlocal fast, matched_high
            entry = plan.flags[name]
            if entry[0] == 'absent':
                return np.full(count, -1, dtype=np.int8)
            if entry[0] == 'fixed':
                return np.full(count, int(entry[1]), dtype=np.int8)
            begin, length, usable = cell(entry[1], entry[2])
            found, extra = word(begin, length, entry[3])
            fast &= usable & (found >= 0)
            matched_high += extra
            values = np.array([int(item[1]) for item in entry[3]] + [0], dtype=np.int8)
            return values[found]

        if not only_id:
            # 时间。
            begin, length, usable = cell(plan.time[0], False)
            time_begin, time_length = begin, length
            begin, length, usable = cell(*plan.time)
            if plan.time_format == 'numeric':
                # “整数[.小数]”：小数位数不超过单位到纳秒的位数，才不会发生舍入。
                scale = plan.unit_digits
                dot = np.full(count, -1, dtype=np.int64)
                for position in range(int(min(length.max(initial=0), 19))):
                    hit = (dot < 0) & (position < length) & (at(begin, position) == 46)
                    dot[hit] = position
                whole_length = np.where(dot >= 0, dot, length)
                whole, good = decimal(begin, whole_length, min(18, 19 - scale))
                # 换成纳秒后须仍在int64内（自1970年起的秒数是10位整数，在范围内）；更大的交原解析报越界。
                good &= whole <= (2**63 - 1) // 10**scale - 1
                fraction_length = np.where(dot >= 0, length - dot - 1, 0)
                fraction, fine = decimal(begin + whole_length + 1, np.where(dot >= 0, fraction_length, 1), max(scale, 1))
                good &= (dot < 0) | (fine & (fraction_length >= 1) & (fraction_length <= scale))
                stamp = whole * 10**scale + np.where(dot >= 0, fraction * 10**np.clip(scale - fraction_length, 0, 18), 0)
            else:
                good = (at(begin, 2) == 58) & (at(begin, 5) == 58) & (length >= 8)
                parts = [at(begin, position) - 48 for position in (0, 1, 3, 4, 6, 7)]
                for part in parts:
                    good &= (part >= 0) & (part <= 9)
                hour, minute, second = parts[0] * 10 + parts[1], parts[2] * 10 + parts[3], parts[4] * 10 + parts[5]
                good &= (hour <= 23) & (minute <= 59) & (second <= 59)
                stamp = (hour * 3600 + minute * 60 + second) * 10**9
                if plan.time_format == 'clock':
                    # 可选的小数：1至9位，按十进制小数换成纳秒，不舍入。
                    fraction_length = length - 9
                    fraction, fine = decimal(begin + 9, np.maximum(fraction_length, 1), 9)
                    good &= (length == 8) | ((at(begin, 8) == 46) & fine & (fraction_length >= 1) & (fraction_length <= 9))
                    stamp = stamp + np.where(length > 8, fraction * 10**np.clip(9 - fraction_length, 0, 18), 0)
                else:
                    # 第二个点在第10、11或12个字节上：它前面是1至3位毫秒，后面是1至3位微秒，两段各按整数解释。
                    dot = np.where(at(begin, 10) == 46, 10, np.where(at(begin, 11) == 46, 11, 12))
                    tail = length - dot - 1
                    good &= (at(begin, 8) == 46) & (at(begin, dot) == 46) & (length <= 16) & (tail >= 1) & (tail <= 3)
                    milli, fine = decimal(begin + 9, dot - 9, 3)
                    micro, exact = decimal(begin + dot + 1, np.clip(tail, 1, 3), 3)
                    good &= fine & exact
                    stamp = stamp + milli * 10**6 + micro * 1000
            fast &= usable & good
        # ID：标准帧与扩展帧共用29位上限，标准帧的11位上限在知道帧格式后再核对。
        begin, length, usable = cell(*plan.identifier)
        identifier, good = number(begin, length, plan.id_base, 8)
        id_ok = usable & good & (identifier <= 0x1fffffff)
        if only_id:
            return dict(id_ok=id_ok, identifier=identifier)
        fast &= id_ok
        # 通道：原表的编号减去声明的起点。
        if plan.channel[0] == 'fixed':
            channel = np.full(count, plan.channel[1], dtype=np.int64)
        else:
            begin, length, usable = cell(plan.channel[1], plan.channel[2])
            channel, good = decimal(begin, length, 6)
            fast &= usable & good & (channel <= 65536)
            channel = channel - plan.channel_origin
            fast &= channel >= 0
        # 帧类型只认数据帧；CAN FD、BRS、ESI只认False。
        if plan.kind[0] == 'column':
            begin, length, usable = cell(plan.kind[1], plan.kind[2])
            found, extra = word(begin, length, plan.kind[3])
            matched_high += extra
            kinds = np.array([item[1] == 'data' for item in plan.kind[3]] + [False], dtype=bool)
            fast &= usable & (found >= 0) & kinds[found]
        for name in ('is_fd', 'bitrate_switch', 'error_state_indicator'):
            fast &= flag(name) != 1
        extended = flag('is_extended')
        fast &= (extended != 0) | (identifier <= 0x7ff)
        rx = flag('is_rx')
        # 数据：最多8个字节。
        begin, length, usable = cell(*plan.data)
        step = 2 if plan.contiguous else 3
        size = length // 2 if plan.contiguous else (length + 1) // 3
        good = usable & (size <= 8) & ((length % 2 == 0) if plan.contiguous else ((length == 0) | (length % 3 == 2)))
        data = np.zeros((count, 8), dtype=np.uint8)
        for index in range(int(min(size.max(initial=0), 8))):
            inside = index < size
            upper = _HEX[buffer[np.minimum(begin + step * index, top)]].astype(np.int64)
            lower = _HEX[buffer[np.minimum(begin + step * index + 1, top)]].astype(np.int64)
            good &= ~inside | ((upper >= 0) & (lower >= 0))
            if not plan.contiguous:
                between = inside & (index + 1 < size)
                good &= ~between | (buffer[np.minimum(begin + 3 * index + 2, top)] == 32)
            data[:, index] = np.where(inside & (upper >= 0) & (lower >= 0), upper * 16 + lower, 0)
        fast &= good
        size = np.minimum(size, 8)
        # 长度与DLC：声明了就必须与实际字节数相符（DLC 9至15对应8个字节）。
        dlc = size.copy()
        if plan.length[0] == 'fixed':
            fast &= size == plan.length[1]
        elif plan.length[0] == 'column':
            begin, length, usable = cell(plan.length[1], plan.length[2])
            declared, good = number(begin, length, plan.length_base, 2)
            fast &= usable & good & (declared == size)
        if plan.code[0] == 'fixed':
            dlc = np.full(count, plan.code[1], dtype=np.int64)
            fast &= np.minimum(dlc, 8) == size
        elif plan.code[0] == 'column':
            begin, length, usable = cell(plan.code[1], plan.code[2])
            dlc, good = number(begin, length, plan.length_base, 2)
            fast &= usable & good & (dlc <= 15) & (np.minimum(dlc, 8) == size)
        return dict(fast=fast, id_ok=id_ok, identifier=identifier, matched_high=matched_high, stamp=stamp, time_begin=time_begin,
                    time_length=time_length, channel=channel, extended=extended, rx=rx, dlc=dlc, size=size, data=data)

    # 只读ID就跳过无关的行，要求分隔符不会是多字节字符的后一个字节（逗号、分号、制表符等都满足）；
    # 否则靠文字字段确认非ASCII字节的位置之后才能按字节切列，那就全部行都完整解析。
    if selected is None or plan.delimiter >= 64:
        clean, line_high = quality(None)
        found = fields(start, stop, first, cells, clean, False)
        fast = found['fast']
        # 非ASCII字节只能出现在逐字节比对过的文字字段里。
        if line_high.any():
            fast &= line_high == found['matched_high']
        block.time_begin, block.time_length, block.stamp = found['time_begin'], found['time_length'], found['stamp']
        block.identifier, block.id_ok, block.channel = found['identifier'], found['id_ok'], found['channel']
        block.extended, block.rx = found['extended'], found['rx']
        block.dlc, block.size, block.data = found['dlc'], found['size'], found['data']
        block.fast = fast
        block.skip_ok = (clean & (line_high == 0) & found['id_ok']) | fast
        return block
    glance = fields(start, stop, first, cells, None, True)
    identifier, id_ok = glance['identifier'], glance['id_ok']
    # 要完整解析的行：ID在selected里的、ID读不出的（交逐行解析报错），以及edges要的首末两行。
    need = ~id_ok | np.isin(identifier, selected)
    if edges:
        need[0] = need[-1] = True
    rows = block.rows = np.flatnonzero(need)
    clean, line_high = quality(rows)
    found = fields(start[rows], stop[rows], first[rows], cells[rows], clean, False)
    part = found['fast']
    if line_high.any():
        part &= line_high == found['matched_high']

    def spread(values: np.ndarray, fill: int = 0) -> np.ndarray:
        """把只在rows上算出的一列放回全部行的位置，其余行填fill。参数: values为rows上的数组；fill为填充值。返回: 全长数组。异常: 无。"""
        whole = np.full((count,) + values.shape[1:], fill, dtype=values.dtype)
        whole[rows] = values
        return whole
    block.time_begin, block.time_length, block.stamp = spread(found['time_begin']), spread(found['time_length']), spread(found['stamp'])
    block.identifier, block.id_ok, block.channel = identifier, id_ok, spread(found['channel'])
    block.extended, block.rx = spread(found['extended'], -1), spread(found['rx'], -1)
    block.dlc, block.size, block.data = spread(found['dlc']), spread(found['size']), spread(found['data'])
    block.fast = spread(part, False)
    skip = np.ones(count, dtype=bool)
    skip[rows] = (clean & (line_high == 0) & found['id_ok']) | part
    block.skip_ok = skip
    return block
