"""解码后的值写成CSV（CAN-TOOLS-03/B2）：读帧、暂存、按行块写表、说明表<name>_signals.csv与记录；写成MF4时读帧、收尾与记录也在这里。

2026-12-19 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第五节，决定见Docs/Decisions/CAN-TOOLS-03.md第4至8、24至26项。

做什么: 一张表里每个信号固定占“seconds、数值”两列（datetime时另有time列，放在数值前面），第几行就是这个信号的第几次取值。
    读完之前不知道每列有多长，所以分两步写：
    1. 读：由直接导出的只读入口（DirectFrameExport.read_groups）按时间顺序成批取帧，截取时间段、筛选、分卷接续、改号与挪时间
       都与转换命令相同；frame_decoding把每组帧解成各信号的原始码，连同写出时刻追加进本次的暂存（每个信号一个时间文件、
       一个原始码文件，二进制，攒满一小块才写）。内存只与块的大小和信号个数有关。
    2. 写：先定出要不要分文件（行数超过Excel上限按时间段切，列数超过上限按信号分组），再按行块写每个文件：每次从各信号
       取出同一段取值，整批格式化后拼成行。
时间: seconds与转换写出ASC时行首的秒数相同——写出时刻减ASC日期行（日期行取范围内第一帧所属文件的日期，与转换相同；
    来源没有日期时日期行为0）；整微秒写6位小数，否则写9位。time是写出时刻本身（当地日期时间），写法同ASC日期行。
取值（决定第24项）: physical按十进制精确计算：系数、偏移按DBC里的十进制写法化成“整数÷10的若干次方”，用整数整批算出
    “原始码×系数＋偏移”再写成最短的小数（401.2，不是401.20000000000005；整数值不带小数点，如-100）。IEEE浮点信号写它
    本身的值（cantools“原始值×系数＋偏移”的浮点结果）的最短往返写法，整数值同样不带“.0”。choices写取值表文字（码不在表里时写
    物理值）；raw写原始码。字节串位置（超过8个字节，CAN-TOOLS-04/B3）三种都写成大写的十六进制字节，如04 05 06。
自动分文件（决定第8、26项）: 按时间段分时，任何一个信号在当前文件里写满上限，就在它下一次取值的时刻切开，这个时刻及以后的取值都进
    下一个文件；各时间段文件的表头相同，某一段里没有取值的信号留空列。按信号分组时按列的先后装，一个报文的信号在当前组剩下的位置
    放不下、而一个空组放得下时另起一组；比一整组还多时才拆开，接着往下装。两种都分时，各组共用同一组时间段。
    上限是内部参数（模块常量EXCEL_ROWS、EXCEL_COLUMNS，write_decoded的rows、columns参数），只给测试调小用，不是用户选项。
MF4（MF4-01/D1）: 不用暂存，边读边写（results.decoded_mf4）；读帧、截取、写出时刻、结果目录的收尾与CSV完全相同。
约束: 暂存与写到一半的文件都在结果目录里本次独占的暂存文件夹里，全部写完后逐个移进结果目录（不覆盖已有文件）；
    正常结束与失败时都删除暂存文件夹，失败时也删除已移入的本次文件。
"""

from datetime import datetime
from decimal import Decimal
from pathlib import Path
import shutil

import numpy as np

EXCEL_ROWS = 1048575  # Excel一张表最多1048576行，减去表头，数据最多这么多行。
EXCEL_COLUMNS = 16384  # Excel一张表最多这么多列。
_FLUSH = 4096  # 一个信号在内存里攒满这么多次取值才写进暂存文件。
_CELLS = 2_000_000  # 写表时一个行块最多这么多格（行数×列数），决定一次格式化多少行。
_SPLIT_REASON = 'Excel allows at most 1048576 rows and 16384 columns in a sheet'  # 分了文件时写进摘要与记录的原因。
_BACKWARD = ('Output time goes backwards: check the per-file offset, start or file dates. Export does not reorder the original records')  # 与转换相同的报错。


class SignalSpool:
    """本次解码导出的暂存：每个信号一个时间文件（int64写出时刻）与一个原始码文件，按取值先后追加。

    状态: buffers为各信号尚未写进文件的取值（几段数组）；bytes为已写进暂存的字节数。用完由调用方删除整个文件夹。
    take是FrameDecoder.decode的sink。
    """

    __slots__ = ('folder',  # 暂存文件所在的文件夹。
                 'buffers',  # DecodedColumn→尚未写进文件的几段取值。
                 'numbers',  # DecodedColumn→暂存文件的编号。
                 'bytes')  # 已写进暂存文件的字节数。

    def __init__(self, folder: Path) -> None:
        """建立空的暂存。参数: folder (Path): 本次独占的空文件夹。返回: None。异常: 无（文件在第一次写时才建）。"""
        self.folder = folder  # 暂存文件所在的文件夹。
        self.buffers = {}  # DecodedColumn→[(时间数组, 原始码数组), ...]，尚未写进文件的取值。
        self.numbers = {}  # DecodedColumn→暂存文件的编号（按第一次取值的先后）。
        self.bytes = 0  # 已写进暂存文件的字节数。

    def take(self, group: 'SignalSet', times: np.ndarray, values: list) -> None:
        """收下一组信号的一段取值。参数: group (SignalSet): 同一种报文的一组信号；times (np.ndarray): 各帧的写出时刻（int64纳秒）；
        values (list): 每个信号一项(原始码, 哪些帧取得到)，都取得到时后一项为None。返回: None。异常: OSError为写暂存文件失败。"""
        for column, (codes, good) in zip(group.columns, values):
            if codes.size:
                self.add(column, times if good is None else times[good], codes)

    def add(self, column: 'DecodedColumn', times: np.ndarray, codes: np.ndarray) -> None:
        """追加一个信号的一段取值。

        参数: column (DecodedColumn): 信号；times (np.ndarray): 写出时刻（int64，不减，且不早于这个信号已有的取值）；
            codes (np.ndarray): 原始码（column.dtype）。
        返回: None。异常: OSError为写暂存文件失败。
        """
        if column not in self.numbers:
            self.numbers[column] = len(self.numbers)
            self.buffers[column] = []
        parts = self.buffers[column]
        parts.append((times, codes))
        if sum(int(item[0].size) for item in parts) >= _FLUSH:
            self.flush(column)

    def flush(self, column: 'DecodedColumn | None' = None) -> None:
        """把攒着的取值写进暂存文件。参数: column (DecodedColumn | None): 只写这个信号；None表示全部。返回: None。异常: OSError。"""
        for item in ([column] if column is not None else list(self.buffers)):
            parts = self.buffers[item]
            if not parts:
                continue
            number = self.numbers[item]
            for suffix, index in (('t', 0), ('v', 1)):
                block = np.concatenate([part[index] for part in parts]) if len(parts) > 1 else parts[0][index]
                with (self.folder / f'{number}.{suffix}').open('ab') as stream:
                    stream.write(np.ascontiguousarray(block).tobytes())
                self.bytes += int(block.nbytes)
            parts.clear()

    def read(self, column: 'DecodedColumn', start: int, stop: int) -> tuple:
        """读一个信号第start至stop-1次取值（从0数）。

        参数: column (DecodedColumn): 信号；start (int): 起点（含）；stop (int): 终点（不含），不超过取值次数。
        返回: (写出时刻数组, 原始码数组)。异常: OSError为读暂存文件失败。调用前须已flush()。
        """
        number, count = self.numbers[column], max(0, stop - start)
        times = np.fromfile(self.folder / f'{number}.t', dtype=np.int64, count=count, offset=start * 8)
        codes = np.fromfile(self.folder / f'{number}.v', dtype=column.dtype, count=count, offset=start * np.dtype(column.dtype).itemsize)
        return times, codes

    def times(self, column: 'DecodedColumn') -> np.ndarray:
        """读一个信号的全部取值时刻（定分文件的切点时用）。参数: column (DecodedColumn): 信号。返回: int64数组。异常: OSError。"""
        return np.fromfile(self.folder / f'{self.numbers[column]}.t', dtype=np.int64)


def _ratio(value: 'int | float') -> tuple:
    """把DBC里的系数或偏移写成“整数÷10的k次方”。

    参数: value (int | float): cantools读出的系数或偏移（小数按最短往返写法，即DBC里的十进制写法）。
    返回: (整数, k)，k不小于0。异常: 无。
    """
    sign, digits, exponent = Decimal(repr(value) if type(value) is float else value).as_tuple()
    number = int(''.join(map(str, digits)) or '0') * (-1 if sign else 1)
    if exponent >= 0:
        return number * 10 ** exponent, 0
    return number, -exponent


class ValueText:
    """一个信号的原始码写成文字的办法（physical、choices、raw三种）。

    不变量: 物理值＝(原始码×scale_number＋offset_number)÷10的digits次方，按整数精确计算。
    """

    __slots__ = ('layout',  # 信号的位版式。
                 'mode',  # physical、choices或raw；字节串位置为bytes。
                 'scale_number',  # 系数×10的digits次方（整数）。
                 'offset_number',  # 偏移×10的digits次方（整数）。
                 'digits',  # 物理值的小数位数（尚未去掉末尾的0）。
                 'labels')  # 码→加好引号的取值表文字；只在choices时有。

    def __init__(self, layout: 'SignalLayout', mode: str) -> None:
        """按位版式备好系数与偏移的整数形式和取值表文字。

        参数: layout (SignalLayout): 位版式；mode (str): 'physical'、'choices'或'raw'。
        返回: None。异常: 无。
        """
        self.layout, self.mode = layout, mode
        if layout.factor is None:
            # 字节串位置没有换算与取值表（系数为None），三种写法相同，都写成字节。
            self.mode, self.scale_number, self.offset_number, self.digits, self.labels = 'bytes', 1, 0, 0, {}
            return
        scale, scale_digits = _ratio(layout.factor)
        offset, offset_digits = _ratio(layout.offset)
        self.digits = max(scale_digits, offset_digits)  # 结果的小数位数（尚未去掉末尾的0）。
        self.scale_number = scale * 10 ** (self.digits - scale_digits)  # 系数×10的digits次方。
        self.offset_number = offset * 10 ** (self.digits - offset_digits)  # 偏移×10的digits次方。
        # 取值表文字按CSV规矩加引号（含逗号、引号或换行时），每段文字只处理一次。
        self.labels = {code: _cell(label) for code, label in layout.choices} if mode == 'choices' and layout.choices else {}

    def texts(self, codes: np.ndarray) -> np.ndarray:
        """把一段原始码写成文字。

        参数: codes (np.ndarray): 原始码（int64、uint64或float64；字节串为void类型）。
        返回: 文字数组（与codes等长）。异常: 无。
        """
        if self.mode == 'bytes':
            from ..sources.bit_fields import bytes_text
            return np.array([bytes_text(item.tobytes()) for item in codes], dtype=str)
        # 单精度浮点信号写出它本身（raw，或系数1、偏移0的物理值）时，写单精度下能原样读回的最短数字（决定第28项）。
        single = self.layout.is_float and self.layout.length == 32
        if self.mode == 'raw':
            return _float_texts(codes, single) if self.layout.is_float else codes.astype(str)
        if self.layout.is_float:
            # IEEE浮点信号：与cantools相同的浮点运算“原始值×系数＋偏移”；系数1、偏移0时就是原值本身。
            plain = self.layout.factor == 1 and self.layout.offset == 0
            values = codes.astype(np.float64) if plain else codes.astype(np.float64) * self.layout.factor + self.layout.offset
            text = _float_texts(values, single and plain)
        else:
            text = self._decimal(codes)
        if self.labels:
            hit = np.isin(codes, np.array(list(self.labels), dtype=codes.dtype))
            if hit.any():
                text = text.astype(object)
                text[hit] = [self.labels[int(code)] for code in codes[hit].tolist()]
        return text

    def _decimal(self, codes: np.ndarray) -> np.ndarray:
        """按十进制精确算出物理值并写成最短的小数（决定第24项）。

        参数: codes (np.ndarray): 整数原始码。返回: 文字数组。异常: 无。
        做法: 分子＝原始码×scale_number＋offset_number；放得进int64时整批用int64算，否则逐个用Python整数算（不会溢出）。
            再按digits位小数拆成整数部分与小数部分，去掉小数末尾的0；小数部分全为0时不写小数点。
        """
        limit = (1 << self.layout.length) * abs(self.scale_number) + abs(self.offset_number)
        if codes.dtype == np.int64 and limit < (1 << 63):
            numerator = codes * np.int64(self.scale_number) + np.int64(self.offset_number)
        else:
            numerator = codes.astype(object) * self.scale_number + self.offset_number
        if not self.digits:
            return numerator.astype(str)
        negative = numerator < 0
        absolute = np.abs(numerator)
        whole, part = absolute // 10 ** self.digits, absolute % 10 ** self.digits
        fraction = np.char.rstrip(np.char.zfill(part.astype(str), self.digits), '0')
        text = np.where(fraction == '', whole.astype(str), np.char.add(np.char.add(whole.astype(str), '.'), fraction))
        return np.where(negative, np.char.add('-', text), text)


def _float_texts(values: np.ndarray, single: bool = False) -> np.ndarray:
    """把浮点数写成最短往返写法，整数值不带“.0”。

    参数: values (np.ndarray): float64数组；single (bool): True时按单精度写（能按单精度原样读回的最短数字，如0.1），
        False时按双精度写（如0.10000000149011612）。
    返回: 文字数组。异常: 无。
    做法: 单精度用numpy的float32文字（与Python的repr同一规则：最短往返、太大太小时写指数）；双精度用repr。
    """
    texts = [str(item) for item in values.astype(np.float32)] if single else [repr(item) for item in values.tolist()]
    return np.array([text[:-2] if text.endswith('.0') else text for text in texts], dtype=object)


def _cell(text: str) -> str:
    """按CSV规矩给一格文字加引号：含逗号、引号或换行时整格加双引号，引号写两遍。参数: text (str): 文字。返回: str。异常: 无。"""
    if any(char in text for char in ',"\r\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def seconds_texts(values: np.ndarray) -> np.ndarray:
    """把秒数（纳秒整数）写成文字：整微秒写6位小数，否则写9位。

    参数: values (np.ndarray): int64纳秒。返回: 文字数组，例如'0.250000'、'1.000000001'。异常: 无。
    """
    negative = values < 0
    absolute = np.abs(values)
    whole, part = absolute // 10**9, absolute % 10**9
    micro = part % 1000 == 0
    fraction = np.where(micro, np.char.zfill((part // 1000).astype(str), 6), np.char.zfill(part.astype(str), 9))
    text = np.char.add(np.char.add(whole.astype(str), '.'), fraction)
    return np.where(negative, np.char.add('-', text), text)


def datetime_texts(values: np.ndarray) -> np.ndarray:
    """把当地日期时间（纳秒整数，以1970-01-01零点为零）写成'2026-07-03 15:59:06.000000'，整微秒写6位小数，否则写9位。

    参数: values (np.ndarray): int64纳秒。返回: 文字数组。异常: 无。
    """
    stamps = values.astype('datetime64[ns]')
    micro = np.datetime_as_string(stamps, unit='us')
    nano = np.datetime_as_string(stamps, unit='ns')
    return np.char.replace(np.where(values % 1000 == 0, micro, nano), 'T', ' ')


def column_groups(columns: list, width: int, limit: int) -> list:
    """按信号分组（列数超过上限时）：一个信号的几列不拆开，同一报文的信号尽量同组（决定第26项）。

    参数: columns (list): 有取值的信号，已按列的先后排好；width (int): 每个信号占几列（2或3）；limit (int): 一个文件最多几列。
    返回: 组的列表，每组是信号的列表；没超过上限时只有一组。异常: ValueError为一个信号的几列都放不进一个文件（上限小于width）。
    做法: 按列的先后装；一个报文的信号在当前组剩下的位置放不下、而一个空组放得下时另起一组；比一整组还多时才拆开，接着往下装。
    """
    size = limit // width
    if size < 1:
        raise ValueError('the column limit is smaller than the columns of one signal')
    if len(columns) <= size:
        return [list(columns)]
    groups, current = [], []
    position = 0
    while position < len(columns):
        # 一个报文（同一通道、同一报文ID）的信号连在一起。
        key = (columns[position].channel, columns[position].frame_id)
        end = position
        while end < len(columns) and (columns[end].channel, columns[end].frame_id) == key:
            end += 1
        message = columns[position:end]
        if len(message) > size - len(current) and len(message) <= size and current:
            groups.append(current)
            current = []
        for column in message:
            if len(current) == size:
                groups.append(current)
                current = []
            current.append(column)
        position = end
    if current:
        groups.append(current)
    return groups


def time_pieces(columns: list, spool: SignalSpool, limit: int) -> list:
    """按时间段分（行数超过上限时），定出各段的起点（决定第26项）。

    参数: columns (list): 有取值的信号；spool (SignalSpool): 暂存（读各信号的取值时刻）；limit (int): 一个文件最多几行数据。
    返回: 各段的起点（写出时刻纳秒）列表，第一段的起点为None（从头开始）；没超过上限时为[None]。
    异常: OSError为读暂存失败。
    做法: 从当前段的起点往后，任何一个信号在这一段里的取值多于limit次时，就在它第limit+1次取值的时刻切开（取所有信号里最早的这个时刻）；
        这个时刻及以后的取值都进下一段，同一时刻的取值总在同一段。一个信号在同一时刻的取值多于limit次时无法切开，这些取值留在同一段。
    """
    if all(column.count <= limit for column in columns):
        return [None]
    starts, start = [None], None
    stamps = {column: spool.times(column) for column in columns if column.count > limit}
    while True:
        cut = None
        for column, times in stamps.items():
            first = 0 if start is None else int(np.searchsorted(times, start, side='left'))
            if times.size - first > limit:
                moment = int(times[first + limit])
                if start is not None and moment <= start:
                    # 同一时刻的取值多于上限：切在下一个不同的时刻。
                    later = int(np.searchsorted(times, start, side='right'))
                    moment = int(times[later]) if later < times.size else None
                if moment is not None and (cut is None or moment < cut):
                    cut = moment
        if cut is None:
            return starts
        starts.append(cut)
        start = cut


def _numbered(name: str, pieces: int, piece: int, groups: int, group: int) -> str:
    """分了文件时的文件名：按时间段分的加_p序号，按信号分组的加_g序号，份数到10及以上时补零到同样位数（与{piece}相同）。

    参数: name (str): 用户的名字；pieces (int): 时间段数；piece (int): 第几段（从1起）；groups (int): 组数；group (int): 第几组（从1起）。
    返回: 文件名（带.csv）。异常: 无。
    """
    text = name
    if pieces > 1:
        text += '_p' + str(piece).zfill(len(str(pieces)))
    if groups > 1:
        text += '_g' + str(group).zfill(len(str(groups)))
    return text + '.csv'


def write_decoded(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str,
                  pairs: list, check_cancel: 'Callable[[], None] | None', *, rows: 'int | None' = None,
                  columns: 'int | None' = None, clock: 'TaskClock | None' = None) -> 'DecodeResult':
    """读帧、解码、写出结果、HTML报告与记录（解码导出的执行部分）。CSV为数值表与<name>_signals.csv，MF4为一个<name>.mf4。

    参数:
        request (can_decode._Request): 整理后的请求（结果目录、DBC、要导出的信号与写法、原样输入）；
        plan (AnalysisPlan): 已定下文件接法的只读计划；
        direct (DirectFrameSource): 要读的各文件声明与接法；
        segment (Segment): 截取的时间段（can_convert_ranges.Segment；不截取时两端为None）；
        name (str): 输出文件名（不带扩展名）；
        pairs (list): 交叠或挪动超过1秒的相邻文件（运行开始规则记下的）；
        check_cancel (Callable[[], None] | None): 取消回调；
        rows (int | None): 一个文件最多几行数据，None时为EXCEL_ROWS（只给测试调小用）；
        columns (int | None): 一个文件最多几列，None时为EXCEL_COLUMNS（只给测试调小用）；
        clock (TaskClock | None): 从解码开始时计时的report.common.TaskClock；None表示不写HTML报告（HTML-REPORT-01）。
    返回: can_decode.DecodeResult。
    异常: PlanValidationError为要写日期时间而来源没有日期；ValueError为截取的时间段或筛选后一帧都没有、选中的信号一次都没取到值、
        写出时间倒退、来源内容不在直接读取支持的范围内；OSError为读写失败；取消回调的异常原样传出。
        任何异常传出前，暂存文件夹与已移入结果目录的本次文件都已删除。
    """
    from .platform_files import move_no_replace
    from ..can_decode import DecodeResult, RECORD_PREFIX, record_text
    rows = EXCEL_ROWS if rows is None else rows
    columns = EXCEL_COLUMNS if columns is None else columns
    output = request.output
    output.mkdir(parents=True, exist_ok=True)
    created = datetime.now().astimezone()
    suffix = created.strftime('%Y%m%d_%H%M%S_%f')
    temporary = _own_directory(output, suffix)
    moved = []
    try:
        if request.format == 'mf4':
            from .decoded_mf4 import write_groups
            tables, details, listed = write_groups(request, plan, direct, segment, name, pairs, check_cancel, temporary, created)
            listing = None
        else:
            tables, listing, details, listed = _write_csv(request, plan, direct, segment, name, pairs, check_cancel, temporary, created, rows, columns)
        for item in tables + ([listing] if listing else []):
            target = output / item
            move_no_replace(temporary / item, target)
            moved.append(target)
        record, page = output / f'{RECORD_PREFIX}{suffix}.txt', None
        if clock is not None:
            # 报告在记录之前写：记录出现时，这次的文件都已经齐了。
            from ..report.decode_page import write_decode_report
            from ..sources.frame_kinds import frame_kind
            page = write_decode_report(output, suffix, details, listed, record=record, clock=clock, formats=[frame_kind(file) for file in direct.files],
                                       config=str(Path(request.inputs[0]).absolute()) if request.from_file else None, processes=plan.execution.process_count)
            moved.append(page)
        with record.open('x', encoding='utf-8') as stream:
            moved.append(record)
            stream.write(record_text(details))
        shutil.rmtree(temporary)
        return DecodeResult(tuple(moved[:len(tables)]), moved[len(tables)] if listing else None, record, details, page)
    except BaseException as error:
        # 只删除本次自己的东西：已移入结果目录的文件与暂存文件夹；用户已有文件从未被覆盖。
        for item in reversed(moved):
            try:
                item.unlink()
            except OSError as cleanup:
                error.add_note('Decode cleanup failed (moved files): ' + str(item) + ': ' + type(cleanup).__name__)
        try:
            if temporary.exists():
                shutil.rmtree(temporary)
        except OSError as cleanup:
            error.add_note('Decode cleanup failed (temporary folder): ' + str(temporary) + ': ' + type(cleanup).__name__)
        raise


def _write_csv(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', name: str,
               pairs: list, check_cancel: 'Callable[[], None] | None', folder: Path, created: datetime, rows: int, columns: int) -> tuple:
    """在暂存文件夹里写出数值表与说明表。

    参数: request (can_decode._Request): 核对过的解码请求；plan (AnalysisPlan): 只含这个来源的计划；direct (DirectFrameSource): 报文来源；
        segment (Segment): 要写的时间段；name (str): 输出文件名，不含扩展名；pairs (list): 交叠或挪动超过1秒的相邻文件；
        check_cancel (Callable | None): 取消检查；细节都见write_decoded；folder (Path): 本次的暂存文件夹；
        created (datetime): 开始时间；rows (int): 一个文件最多几行数据；columns (int): 一个文件最多几列。
    返回: (各数值表的文件名, 说明表的文件名, 记录的内容, 全部信号的DecodedColumn，按列的先后)。异常: 见write_decoded。
    """
    from ..can_decode import signals_file
    (folder / 'spool').mkdir()
    spool = SignalSpool(folder / 'spool')
    reading = read_values(request, plan, direct, segment, pairs, spool.take, check_cancel)
    spool.flush()
    listed, present = chosen_columns(reading['decoder'])
    tables = _write_tables(request, name, present, spool, reading['base'], folder, rows, columns)
    listing = signals_file(name)
    _write_signals(folder / listing, listed)
    details = common_details(request, plan, direct, segment, reading, listed, created)
    details.update(_split_details(tables, rows, columns), temporary_bytes=spool.bytes, signal_list=listing)
    return [item['file'] for item in tables], listing, details, listed


def chosen_columns(decoder: 'FrameDecoder') -> tuple:
    """全部信号与其中取到过值的信号，按列的先后。

    参数: decoder (FrameDecoder): 已读完的解码器。返回: (全部DecodedColumn, 取到过值的DecodedColumn)。异常: ValueError为一个信号都没取到值。
    """
    listed = sorted(decoder.columns.values(), key=lambda item: item.order)
    present = [column for column in listed if column.count]
    if not present:
        raise ValueError('None of the chosen signals has a value in these frames; check messages, signals and dbc_by_channel')
    return listed, present


def _own_directory(output: Path, suffix: str) -> Path:
    """在结果目录里建本次独占的暂存文件夹。参数: output (Path): 结果目录；suffix (str): 本次时间后缀。
    返回: 新建的文件夹。异常: OSError为建不了。同名已存在时加序号再试，不复用别人的文件夹。"""
    index = 0
    while True:
        place = output / (f'.chronaxis-decode-{suffix}' + (f'_{index}' if index else ''))
        try:
            place.mkdir()
            return place
        except FileExistsError:
            index += 1


def read_values(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', pairs: list,
                sink: 'Callable', check_cancel: 'Callable[[], None] | None', *, budget: 'ResourceBudget | None' = None,
                begin: 'Callable | None' = None) -> dict:
    """按时间顺序读帧、解码，把各组信号的取值交给sink（CSV与MF4共用）。

    参数: request (can_decode._Request): 请求；plan (AnalysisPlan): 只读计划；direct (DirectFrameSource): 要读的文件；
        segment (Segment): 截取的时间段；pairs (list): 交叠或挪动超过1秒的相邻文件；sink (Callable): 见FrameDecoder.decode；
        check_cancel (Callable[[], None] | None): 取消回调；budget (ResourceBudget | None): 内存与磁盘额度，None时按计划新建；
        begin (Callable | None): begin(日期行或None, 时差)，段内第一帧读到之后、第一次交给sink之前调用一次（时差见MF4Output.finish的zone）。
    返回: {'decoder': FrameDecoder, 'base': 秒数的零点（ASC日期行，纳秒；没有日期时为0）, 'dated': 是否有日期,
        'date_line_ns': 日期行或None, 'observed': (最早, 最晚)分析时间, 'notes': 文件接法与通道的说明, 'states': 各文件的通道记录}。
    异常: 见write_decoded。
    做法: 与比对命令读帧的办法相同（direct_frame_export.read_groups）；每组帧先按组内先后排好、按截取段去掉段外的帧，
        再用与转换写ASC相同的写出时钟（_Clock）算出写出时刻。
    """
    from .budget import ResourceBudget
    from .channel_map import row_channels
    from .direct_frame_export import DirectFrameExport, _Clock
    from .direct_frames import DirectExportUnsupported, FrameColumns
    from .frame_decoding import FrameDecoder
    from .frame_filter import FilterSeen
    from ..can_convert_files import FileOptions, channel_notes, channel_states
    from ..planning.checks import PlanValidationError
    spec = plan.outputs.can_frames.spec
    options = request.options or FileOptions.empty(len(direct.files))
    states = channel_states(direct.files, options.maps, pairs)
    seen = FilterSeen() if spec.frame_filter is not None else None
    budget = budget or ResourceBudget(plan.execution.memory_budget_bytes, plan.execution.spool_quota_bytes)
    decoder = FrameDecoder(request.dbcs, request.choice)
    clock = _Clock(spec)
    reader = DirectFrameExport(direct.files, direct.file_merge, spec, [], budget, source=plan.sources[0].name,
                               device_label=plan.metadata.get('device_label', 'pending'), check_cancel=check_cancel,
                               processes=plan.execution.process_count, filter_seen=seen, channels=states)
    lower, upper = segment.lower_ns, segment.upper_ns
    # first_key、last_key为段内帧的最早、最晚分析时间；seen为全部帧的（段外的也算），段内一帧都没有时报错用。
    fresh, last, first_key, last_key, seen_range = True, None, None, None, [None, None]
    try:
        try:
            groups = reader.read_groups()
            if request.choice.datetime and not all(dated for _, dated in reader.file_clocks()):
                where = '$.outputs.decoded_csv.datetime' if request.from_file else 'datetime'  # 只有CSV能写datetime。
                raise PlanValidationError(where, 'a source file has no date (an ASC file without a date line, or a raw frame CSV with only '
                                          'elapsed times), so the date and time cannot be written', hint='delete datetime, or write start '
                                          'for the file in its paths item')
            for pieces, order, _ in groups:
                keys = np.concatenate([item[2] for item in pieces]) if len(pieces) > 1 else pieces[0][2]
                sizes = [len(item[1]) for item in pieces]
                if keys.size:
                    seen_range[0] = int(keys.min()) if seen_range[0] is None else min(seen_range[0], int(keys.min()))
                    seen_range[1] = int(keys.max()) if seen_range[1] is None else max(seen_range[1], int(keys.max()))
                index = np.arange(keys.size) if order is None else np.asarray(order)
                inside = np.ones(index.size, dtype=bool)
                if lower is not None:
                    inside &= keys[index] >= lower
                if upper is not None:
                    inside &= keys[index] < upper
                index = index[inside]
                if not index.size:
                    continue
                low, high = int(keys[index].min()), int(keys[index].max())
                first_key = low if first_key is None else min(first_key, low)
                last_key = high if last_key is None else max(last_key, high)
                # 各片段的写出时刻与转换写ASC相同：第一帧所属文件定下写出依据与日期行。
                starts = np.cumsum([0] + sizes)
                owner = int(np.searchsorted(starts, index[0], side='right') - 1)
                if fresh:
                    clock.start(pieces[owner][0].scanner.anchor_ns)
                values = np.concatenate([clock.values(batch.stamp_ns + source.scanner.out_base, source.scanner.anchor_ns)
                                         for source, batch, _, _ in pieces])[index]
                if fresh:
                    clock.date_line(pieces[owner][0].scanner.anchor_ns, int(values[0]))
                    fresh = False
                    if begin is not None:
                        begin(clock.date_line_ns, reader.start_zone())
                if (last is not None and int(values[0]) < last) or (values.size > 1 and bool((values[1:] < values[:-1]).any())):
                    raise ValueError(_BACKWARD)
                last = int(values[-1])
                batches = [item[1] for item in pieces]
                columns = FrameColumns.concatenate([batch.columns for batch in batches]).take(index)
                kinds = (np.concatenate([batch.kind for batch in batches]) if len(batches) > 1 else batches[0].kind)[index]
                identifier, data, lengths = columns.filled(kinds)
                decoder.decode(kinds, row_channels(kinds, columns), identifier, data, lengths, values, sink)
        except DirectExportUnsupported as error:
            raise ValueError('Decoding failed: the source content is not supported (' + str(error) + ')') from error
    finally:
        reader.close()
    if not decoder.counts['read']:
        from ..can_convert_ranges import empty_segments_message
        from ..can_convert import _filtered_message
        if seen is not None:
            raise ValueError(_filtered_message([segment], spec.frame_filter, seen))
        if lower is not None or upper is not None:
            raise ValueError(empty_segments_message([segment], tuple(seen_range)))
        raise ValueError('The input files have no frames')
    from ..can_convert_ranges import crosses_midnight
    if crosses_midnight([segment], (first_key, last_key)):
        raise ValueError('The file passes midnight, and times without a date cannot tell which day it is; give the time column a date, '
                         'or decode each day separately')
    from ..sources.mdf import clock_notes
    dates = clock_notes(direct.files) if clock.mode == 'recorded' else ()
    notes = tuple(plan.sources[0].config.file_merge_notes) + dates + channel_notes(direct.files, states, pairs)
    return dict(decoder=decoder, base=clock.date_line_ns or 0, dated=clock.mode == 'recorded', date_line_ns=clock.date_line_ns,
                observed=(first_key, last_key), notes=notes, states=states, mode=clock.mode)


def _write_tables(request: 'can_decode._Request', name: str, present: list, spool: SignalSpool, base: int, folder: Path,
                  rows: int, columns: int) -> list:
    """第二步：定出分文件的办法，按行块写各个数值表。

    参数: request (can_decode._Request): 请求（values、datetime）；name (str): 输出文件名；present (list): 有取值的信号（按列的先后）；
        spool (SignalSpool): 暂存；base (int): 秒数的零点（纳秒）；folder (Path): 写到这个暂存文件夹；rows (int): 每个文件最多几行数据；
        columns (int): 每个文件最多几列。
    返回: 各文件的记录：[{'file', 'rows', 'columns', 'bytes', 'first_ns', 'last_ns', 'piece', 'group'}, ...]，按文件名排序。
    异常: OSError为读写失败；ValueError为上限小于一个信号的列数。
    副作用: 给每个信号填上所在的文件（DecodedColumn.files）。
    """
    width = 3 if request.choice.datetime else 2
    groups = column_groups(present, width, columns)
    starts = time_pieces(present, spool, rows)
    texts = {column: ValueText(column.layout, request.choice.values) for column in present}
    # 各段在每个信号里的取值下标：段的起点按写出时刻二分查找（时刻不减）。
    marks = {}
    for column in present:
        times = spool.times(column) if len(starts) > 1 else None
        bounds = [0] + [int(np.searchsorted(times, start, side='left')) for start in starts[1:]] + [column.count]
        marks[column] = bounds
    result = []
    for piece in range(len(starts)):
        for number, group in enumerate(groups):
            file = _numbered(name, len(starts), piece + 1, len(groups), number + 1)
            for column in group:
                column.files += (file,)
            spans = [(marks[column][piece], marks[column][piece + 1]) for column in group]
            total = max(stop - begin for begin, stop in spans)
            header = []
            for column in group:
                header += ['seconds'] + (['time'] if width == 3 else []) + [_cell(column.header)]
            path = folder / file
            first = last = None
            with path.open('x', encoding='utf-8-sig', newline='') as stream:
                stream.write(','.join(header) + '\n')
                block = max(1, min(65536, _CELLS // max(1, width * len(group))))
                for offset in range(0, total, block):
                    cells = []
                    count = min(block, total - offset)
                    for column, (begin, stop) in zip(group, spans):
                        low, high = begin + offset, min(stop, begin + offset + count)
                        if high > low:
                            times, codes = spool.read(column, low, high)
                            first = int(times[0]) if first is None else min(first, int(times[0]))
                            last = int(times[-1]) if last is None else max(last, int(times[-1]))
                            parts = [seconds_texts(times - base)] + ([datetime_texts(times)] if width == 3 else []) + [texts[column].texts(codes)]
                        else:
                            parts = [np.zeros(0, dtype=str)] * width
                        for part in parts:
                            cells.append(_padded(part, count))
                    stream.write(_lines(cells))
            result.append({'file': file, 'rows': total, 'columns': width * len(group), 'bytes': path.stat().st_size,
                           'first_ns': first, 'last_ns': last, 'piece': piece + 1, 'group': number + 1})
    return sorted(result, key=lambda item: item['file'])


def _padded(part: np.ndarray, count: int) -> list:
    """把一列文字补成count行（短列下面留空）。参数: part (np.ndarray): 这一段的文字；count (int): 这个行块的行数。
    返回: 长count的文字列表。异常: 无。"""
    values = part.tolist()
    return values + [''] * (count - len(values))


def _lines(cells: list) -> str:
    """把各列拼成CSV行。参数: cells (list): 各列的文字列表，等长。返回: 以换行结尾的多行文字。异常: 无。"""
    return ''.join(','.join(row) + '\n' for row in zip(*cells))


def _number(value: 'int | float | None') -> str:
    """说明表里写DBC的数（系数、偏移、范围）：没有时为空，整数值的小数不带“.0”。

    参数: value (int | float | None): DBC里的系数、偏移、最小值或最大值；None表示DBC没写。返回: str。异常: 无。
    """
    if value is None:
        return ''
    text = repr(value) if type(value) is float else str(value)
    return text[:-2] if text.endswith('.0') else text


def _write_signals(path: Path, columns: list) -> None:
    """写说明表<name>_signals.csv：每个信号一行（包括一次也没取到值的信号）。

    参数: path (Path): 文件路径（暂存文件夹里）；columns (list): 全部信号，按列的先后。
    返回: None。异常: OSError。
    列: column（表头里的名字）、channel、message、frame_id、signal、dbc（位段写bits）、unit、factor、offset、minimum、maximum、
        value_table（按码从小到大，如0=Idle;1=Charging）、value_count、file（所在的文件，几个时用分号隔开；没有取值时为空）。
        字节串位置的factor、offset、minimum、maximum、value_table留空。
    """
    import csv
    with path.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(('column', 'channel', 'message', 'frame_id', 'signal', 'dbc', 'unit', 'factor', 'offset', 'minimum', 'maximum',
                         'value_table', 'value_count', 'file'))
        for column in columns:
            layout = column.layout
            # 取值表按码从小到大写（真实DBC里常按从大到小列出）。
            table = ';'.join(f'{code}={label}' for code, label in sorted(layout.choices))
            writer.writerow((column.header, column.channel, column.message.name if column.message is not None else '',
                             f'0x{column.frame_id:X}', column.name, column.dbc or 'bits', column.unit or '', _number(layout.factor),
                             _number(layout.offset), _number(layout.minimum), _number(layout.maximum), table, column.count,
                             ';'.join(column.files)))


def common_details(request: 'can_decode._Request', plan: 'AnalysisPlan', direct: 'DirectFrameSource', segment: 'Segment', reading: dict,
                   listed: list, created: datetime) -> dict:
    """记录里CSV与MF4都有的内容（DecodeResult.details）。

    参数: request (can_decode._Request): 请求；plan (AnalysisPlan): 只读计划；direct (DirectFrameSource): 要读的文件；
        segment (Segment): 截取的时间段；reading (dict): read_values的结果；listed (list): 全部信号；created (datetime): 开始时间。
    返回: dict（字段见can_decode.DecodeResult.details）。异常: 无。
    """
    from ..can_convert_files import FileOptions
    from ..sources.file_merge_auto import file_merge_choice
    decoder = reading['decoder']
    document = {'kind': 'chronaxis-can-decode', 'format': request.format, 'created': created.isoformat(timespec='seconds'),
                'device_label': plan.metadata.get('device_label', 'pending'), 'inputs': list(request.inputs),
                'files': [str(file.path) for file in direct.files], 'output': str(request.output),
                'dbc': [{'channel': item.channel, 'path': str(item.path)} for item in request.dbcs.files],
                'file_merge': file_merge_choice(plan.sources[0].config), 'file_merge_notes': list(reading['notes']),
                'range': segment.to_record() if segment.text is not None else None,
                'values': request.choice.values, 'datetime': request.choice.datetime, 'time_basis': reading['mode'],
                'date_line_ns': reading['date_line_ns'],
                'frames': dict(decoder.counts,
                               not_in_dbc=[{'channel': channel, 'frame_id': frame_id, 'frames': count}
                                           for (channel, frame_id), count in sorted(decoder.not_in_dbc.items())],
                               shorter_than_dbc=[{'message': key, 'frames': count} for key, count in sorted(decoder.short.items())],
                               longer_than_dbc=[{'message': key, 'frames': count} for key, count in sorted(decoder.longer.items())],
                               unknown_page=[{'message': key, 'frames': count} for key, count in sorted(decoder.pages.items())]),
                'signals': len(listed), 'signals_without_values': sum(1 for column in listed if not column.count)}
    spec = plan.outputs.can_frames.spec
    if spec.frame_filter is not None:
        document['filter'] = {key: list(values) for key, values in spec.frame_filter.to_record().items()}
    document.update((request.options or FileOptions.empty(len(direct.files))).record(tuple(file.path for file in direct.files)))
    return document


def _split_details(tables: list, rows: int, columns: int) -> dict:
    """记录里各数值表与分文件的原因。

    参数: tables (list): 各数值表的记录；rows (int): 每个文件最多几行；columns (int): 每个文件最多几列。
    返回: {'tables': ..., 'split': 没分文件时为None}。异常: 无。
    """
    pieces = max(item['piece'] for item in tables)
    groups = max(item['group'] for item in tables)
    reasons = []
    if pieces > 1:
        reasons.append(f'more than {rows:,} values of one signal, so the table is split by time')
    if groups > 1:
        reasons.append(f'more than {columns:,} columns, so the signals are split into groups')
    split = {'pieces': pieces, 'groups': groups, 'reason': '; '.join(reasons + [_SPLIT_REASON])} if reasons else None
    return {'tables': tables, 'split': split}
