"""直接导出的ASC部分：按块找出每一帧、原位改写行首时间、把帧字段整批写成文本行（FIX-EXPORT-01）。

读（ASCFileScanner）：文件按块读入，一块里用数组运算找出每一行、每个字段的位置。符合“时间 通道 ID 方向 d DLC 数据…”
的经典数据行与符合“时间 CANFD 通道 方向 ID [名称] BRS ESI DLC 字节数 数据… [8个附加字段]”的CAN FD数据行（MF4-01/E1）整批核对并读出时间；
其余的行（文件头、注释、状态事件、远程帧、错误帧、含制表符或非ASCII字符的行）逐行交给原有读取器ASCRead的逐行解释函数，由它决定是文件头、不产生帧的计时行、还是一帧，或者报错。
因此哪些行算一帧、日期参照怎样确定，都与原读取器相同；整批核对只接受原读取器快速路径同样会接受的写法，
拿不准的一律交给它。原读取器报错、文件不是“base hex timestamps absolute”、中途出现新的触发块时，
抛DirectExportUnsupported，由调用方改走原有路径。文件内时间回退直接按原读取器的文字报错。
按时间范围读（FIX-EXPORT-02）：batches()给了范围时，先读文件开头一小段（文件头与第一条计时行，确定日期参照），
再按字节二分找到范围起点附近的行首，从那里读到范围终点为止；范围之间相隔较远时再次定位跳过去。文件内时间不减是二分的前提，
被跳过的字节不再逐行检查（其中的坏行、时间回退不会被发现）；读到的部分仍照常核对。tail_key()读文件末尾一段给出最后一帧的时间。
多进程切分（FIX-EXPORT-02）：给了进程池时，本进程照常按块读文件（要留着字节做逐行解释与原行复制），同时把每块的文件位置交给
工作进程，由它自己读出同一段字节做整批处理（scan_asc_span），只把各行、各字段的位置与数值传回来；块的先后、逐行解释、
时间先后的核对仍在本进程按文件先后做，所以结果与单进程相同。整批处理的速度受内存带宽限制，块小（256 KiB）时中间数组留在
处理器缓存里，分给几个进程才有明显收益；线程受全局锁限制，没有这个效果。
按记录读（FIX-EXPORT-03）：整批处理只认“base hex timestamps absolute”、默认解析版本、单个触发块、不超过9位小数的时间；
其余写法（base dec、相对时间、其他解析版本或编码）构造ASCFileScanner时抛ASCLayoutUnsupported，调用方改用ASCRecordScanner：
用原读取器ASCRead逐条读出记录，每几千条拼成一批（写法规整的帧拆成字段，错误帧等保留原帧），仍由直接导出整批写出。
读到中途才遇到的这类写法（另有Begin Triggerblock、超过9位小数的时间等），ASCFileScanner从出问题那一块的第一行起改为按记录读，
之前交出的帧不重复。按记录读的帧一律由字段生成行，不保留原行；读取器报的数据错误原样传出。直接导出假定一个文件内
“分析时间减文件内时间”“导出时钟减文件内时间”是常数、日期参照不变，按记录读时逐条核对，不满足就抛DirectExportUnsupported退回逐帧路径
（例如中途的触发块按“本块重新计时”解释，日期参照随之改变）。
写：rewrite_asc_lines把选中的行复制出来、只改行首的时间文字；build_asc_lines把帧字段整批写成与原有导出逐字节相同的文本行。
本模块只读输入文件，不写文件；每块的数组在该块处理完后即可释放。
"""

from collections import deque
from concurrent.futures import BrokenExecutor
import codecs
import os
import re

import numpy as np

from ..sources.asc import ASCRead, ASCSpec, MAX_ASC_LINE_CHARS, resolved_asc_spec
from ..sources.raw_can import CANTextError
from .budget import _release_owned_ram, _reserve_owned_ram
from .frame_exports import _asc_line
from .direct_frames import (DirectExportUnsupported, EXTENDED_BIT, FD_SIZES, FLAG_BRS, FLAG_ESI, FLAG_REMOTE_NO_DLC, FLAG_TX,
                            FrameBatch, FrameColumns, KIND_DATA, KIND_FD, KIND_REMOTE, POW10,
                            asc_time_width, decimal_digits, frame_rows, gather_padded, gather_rows, record_view, woven_bytes, write_asc_times)

ASC_BLOCK_BYTES = 4 * 1024 * 1024  # 每次读入的字节数。
ASC_PROCESS_BLOCK_BYTES = 256 * 1024  # 交给工作进程整批处理时每块的字节数。
_BLOCKS_AHEAD = 3  # 有线程池时同时整批处理的块数。
_PROCESS_AHEAD = 4  # 有进程池时每个工作进程同时在途的块数。
_SPAN_FILES = {}  # 工作进程里已经打开的文件：路径 → 文件对象；只在工作进程里使用。
_SCAN_COST_FACTOR = 10  # 整批处理一块时，各种下标与掩码数组约为块大小的这个倍数。
_HELD_COST_FACTOR = 6  # 已处理完、正由调用方使用的块（字节、行位置、字段列）按块大小的这个倍数预约。
# 这些编码里换行、空格、数字都是单字节，且不会出现在多字节字符内部；其他编码交原路径。
_ASCII_COMPATIBLE = frozenset(('utf-8', 'utf-8-sig', 'ascii', 'gbk', 'cp1252', 'iso8859-1'))
_STAMP = re.compile(r'[0-9]+(?:\.[0-9]+)?')
_HEX = np.full(256, -1, dtype=np.int16)
for _text, _base in ((b'0123456789', 0), (b'abcdef', 10), (b'ABCDEF', 10)):
    for _offset, _char in enumerate(_text):
        _HEX[_char] = _base + _offset
_HEX_PAIR = np.full(65536, -1, dtype=np.int16)  # 相邻两个十六进制字符（按小端uint16看）对应的字节值，不是十六进制字符时为-1。
for _text in range(256):
    for _char in {f'{_text:02x}', f'{_text:02X}', f'{_text >> 4:x}{_text & 15:X}', f'{_text >> 4:X}{_text & 15:x}'}:
        _HEX_PAIR[int.from_bytes(_char.encode('ascii'), 'little')] = _text
_HEX_CELL = np.dtype({'names': ['pair', 'gap'], 'formats': ['<u2', 'u1'], 'offsets': [0, 2], 'itemsize': 3})  # “两位十六进制加一个分隔字符”。
_LOWER_HEX = np.frombuffer(b'0123456789abcdef', dtype=np.uint8)
_HEX2 = np.frombuffer(b''.join(b'%02x' % value for value in range(256)), dtype=np.uint8).reshape(256, 2)  # 一个字节的两位小写十六进制字符。
_DEC3 = np.frombuffer(b''.join(b'%03d' % value for value in range(1000)), dtype=np.uint8).reshape(1000, 3)  # 0至999的三位十进制字符。
_MAX_SECONDS = 9223372035  # 行时间整数秒的上限：再大换成int64纳秒会越界。
_INT64_MAX = 2**63 - 1
_LINE_WIDTH = 70  # build_asc_lines里经典数据帧一行最多占的字节数。
_FD_LINE_HEAD = 91  # build_asc_lines里CAN FD帧一行在数据字节之前最多占的字节数。
# CAN FD数据行在数据字节后面的8个附加字段（持续时间、位数、Flags、CRC、4个位时序）与行尾；Flags的最高位字符在第_FD_FLAG_AT个字节，逐行填。
_FD_TAIL = np.frombuffer(b'        0    0     1000 0        0        0        0        0\r\n', dtype=np.uint8)
_FD_FLAG_AT = 19
HEAD_BYTES = 64 * 1024  # 按范围读时文件开头先读的一段：文件头与第一条计时行在这里面。
SEEK_WINDOW = 64 * 1024  # 二分定位收窄到这么宽就停，从这段的起点顺序读。
_PROBE_BYTES = 4096  # 二分定位时每次读入的字节数。
_PROBE_STAMP = re.compile(rb'[ \t]*([0-9]{1,10})(?:\.([0-9]{1,9}))?[ \t]')  # 计时行行首的时间；位数超出的行不当作计时行。
RECORD_BATCH = 4096  # 按记录读时每批的帧数。
_RECORD_COST = 1024  # 按记录读时每条记录（读取器的记录对象与帧对象）按这个数额预约内存。


class ASCLayoutUnsupported(DirectExportUnsupported):
    """ASC的写法不在整批处理的范围内，但原读取器逐条读得通（FIX-EXPORT-03）。

    构造ASCFileScanner时抛出（base dec、相对时间、其他解析版本或编码）表示调用方应改用ASCRecordScanner；
    整批处理到中途抛出（另有触发块、时间文字超出9位小数等）时由ASCFileScanner自己接着按记录读，不传到外面。
    """


def _records_batch(owner: 'ASCFileScanner | ASCRecordScanner', records: list) -> FrameBatch:
    """把原读取器逐条读出的一组记录拼成一批帧。

    参数: owner为扫描器（取key_base，并累加它的frames）；records为RawCANRecord列表（按文件先后，不为空）。
    返回: FrameBatch，带帧字段与各帧的物理行号，不带原行的字节。异常: 无。
    做法与ASCFileScanner._finish对逐行解释出的帧相同（frame_rows）。文件内时间取分析时间减key_base。
    """
    kinds, columns = frame_rows([record.frame for record in records], [record.dlc_code for record in records])
    owner.frames += len(records)
    return FrameBatch(np.array([record.time_ns for record in records], dtype=np.int64) - owner.key_base, kinds, columns=columns,
                      line=np.array([record.line_number for record in records], dtype=np.int64))


def _record_batches(owner: 'ASCFileScanner | ASCRecordScanner', first_line: int):
    """用原读取器从头逐条读一个ASC文件，从first_line行起每RECORD_BATCH条拼成一批交出。

    参数: owner为扫描器（取spec、预算、取消回调与本文件的时间常数，预约记在它的_record_cost上）；
        first_line为从这一物理行起交出（之前的记录照常解释与核对，但不交出）。
    返回: 生成器，逐批交出FrameBatch。
    异常: 读取器的异常（数据错误、时间回退，文字同原读取器）；DirectExportUnsupported为某条记录的
        “导出时钟减分析时间”或日期参照与本文件的常数不同（直接导出不处理，交逐帧路径）；预算错误。
    """
    reader = ASCRead(owner.spec, owner._budget, check_cancel=owner._check_cancel, retain_original=False, retain_source_time=True)
    delta = owner.out_base - owner.key_base
    records = []
    try:
        _reserve_owned_ram(owner, RECORD_BATCH * _RECORD_COST, '_record_cost')
        for record in reader:
            if record.line_number < first_line:
                continue
            if record.source_time_ns - record.time_ns != delta or record.clock_anchor_ns != owner.anchor_ns:
                raise DirectExportUnsupported('Time conversion or date reference changes inside the ASC file')
            records.append(record)
            if len(records) >= RECORD_BATCH:
                yield _records_batch(owner, records)
                records = []
        if records:
            yield _records_batch(owner, records)
    finally:
        reader.close()
        _release_owned_ram(owner, owner._record_cost, '_record_cost')


class _ASCBlock:
    """一块ASC文本整批处理后的结果。

    buffer为这一块的字节（只读uint8）；line_start、line_end为每行第一个字节与换行符的位置；
    fast_index为整批核对通过的数据行的行号（块内，从0开始，升序），fast_kind（帧型）、fast_stamp、fast_field、columns与它逐个对应；
    slow_index为需要逐行解释的行号（非空白且没有通过整批核对的行）。
    """

    __slots__ = ('buffer', 'line_start', 'line_end', 'fast_index', 'fast_kind', 'fast_stamp', 'fast_field', 'columns', 'slow_index')


def _number(buffer, start, length, limit_digits):
    """读出一批十进制数字段。参数: buffer为块字节；start、length为各字段的起点与长度（int64）；limit_digits为允许的最多位数。
    返回: (值int64数组, 是否全为数字且位数在1到limit_digits之间的bool数组)。异常: 无。位数超限的值没有意义，只看第二项。"""
    value = np.zeros(start.size, dtype=np.int64)
    valid = (length >= 1) & (length <= limit_digits)
    last = buffer.size - 1
    for position in range(int(min(length.max(initial=0), limit_digits))):
        inside = position < length
        digit = buffer[np.minimum(start + position, last)].astype(np.int64) - 48
        valid &= ~inside | ((digit >= 0) & (digit <= 9))
        value = np.where(inside, value * 10 + digit, value)
    return value, valid


def _word(buffer, start, length, text):
    """判断一批字段是否恰好是给定文字。参数: buffer块字节；start、length字段位置；text为bytes。返回: bool数组。异常: 无。"""
    same = length == len(text)
    last = buffer.size - 1
    for position, char in enumerate(text):
        same &= buffer[np.minimum(start + position, last)] == char
    return same


def _stamps(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple:
    """读出一批行首的时间：整数位、可选的小数点与小数位。

    参数: buffer为块字节；begin为各时间字段的起点（int64，不为空）；length为各时间字段的长度（int64）。
    返回: (int64纳秒数组, 写法是否可以整批处理的bool数组)。异常: 无。
    可以整批处理指不超过10位整数（不超过9223372035秒）、不超过9位小数的十进制数；不满足的那些行，值没有意义。
    """
    whole, fraction, whole_digits, fraction_digits = (np.zeros(begin.size, dtype=np.int64) for _ in range(4))
    dotted = np.zeros(begin.size, dtype=bool)
    good, last = length <= 20, buffer.size - 1
    for position in range(int(min(length.max(), 20))):
        inside = position < length
        char = buffer[np.minimum(begin + position, last)].astype(np.int64)
        digit = char - 48
        is_digit = inside & (digit >= 0) & (digit <= 9)
        is_dot = inside & (char == 46)
        good &= ~inside | is_digit | (is_dot & ~dotted)
        before, after = is_digit & ~dotted, is_digit & dotted
        whole = np.where(before, whole * 10 + digit, whole)
        fraction = np.where(after, fraction * 10 + digit, fraction)
        whole_digits += before
        fraction_digits += after
        dotted |= is_dot
    # 整数位最多10位且数值不超过上限（位数超过时上面的累加可能已越界，按位数拒绝即可）。
    good &= ((whole_digits >= 1) & (whole_digits <= 10) & (whole <= _MAX_SECONDS) & (fraction_digits <= 9)
             & (~dotted | (fraction_digits >= 1)))
    return whole * 1000000000 + fraction * POW10[9 - np.minimum(fraction_digits, 9)], good


def _identifiers(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple:
    """读出一批十六进制报文ID，末尾的x或X表示扩展帧。参数: buffer为块字节；begin为各字段的起点（int64）；length为各字段的长度（int64）。
    返回: (ID int64数组, 是否扩展帧bool数组, 是否写法正确且不超出11位或29位的bool数组)。异常: 无。"""
    last = buffer.size - 1
    tail_char = buffer[np.minimum(begin + np.maximum(length, 1) - 1, last)]
    extended = (tail_char == 120) | (tail_char == 88)
    hex_length = length - extended
    good = (hex_length >= 1) & (hex_length <= 8)
    identifier = np.zeros(begin.size, dtype=np.int64)
    for position in range(8):
        inside = position < hex_length
        value = _HEX[buffer[np.minimum(begin + position, last)]].astype(np.int64)
        good &= ~inside | (value >= 0)
        identifier = np.where(inside, identifier * 16 + value, identifier)
    return identifier, extended, good & (identifier <= np.where(extended, 0x1fffffff, 0x7ff))


def _directions(buffer: np.ndarray, begin: np.ndarray, length: np.ndarray) -> tuple:
    """读出一批方向字段：Rx、Tx、rx、tx、RX、TX。参数: buffer为块字节；begin为各字段的起点（int64）；length为各字段的长度（int64）。
    返回: (是否发送bool数组, 是否写法正确bool数组)。异常: 无。"""
    one, two = buffer[begin], buffer[np.minimum(begin + 1, buffer.size - 1)]
    receive = (one == 82) | (one == 114)
    transmit = (one == 84) | (one == 116)
    return transmit, (length == 2) & (((two == 120) & (receive | transmit)) | ((two == 88) & ((one == 82) | (one == 84))))


def _fd_lines(buffer: np.ndarray, token_start: np.ndarray, token_end: np.ndarray, base: np.ndarray, fields: np.ndarray,
              want_columns: bool) -> tuple:
    """核对一批“时间 CANFD 通道 方向 ID [名称] BRS ESI DLC 字节数 数据… [8个附加字段]”的行并读出各字段（MF4-01/E1）。

    参数: buffer为块字节；token_start为全块各字段的起点；token_end为全块各字段的终点；base为这些行第一个字段的序号；fields为各行的字段数（不少于6）；
        want_columns为True时同时给出字段列。
    返回: (int64纳秒时间, 时间字段末尾的位置, 是否整批核对通过的bool数组, FrameColumns或None)；前两项与字段列里没有通过的行没有意义。异常: 无。
    接受的写法与原读取器相同或更严：通道1至65536；ID后面可以有一个名称（不是0也不是1的任何文字）；BRS、ESI为0或1；DLC为一位十六进制，
    字节数与它对应；每个数据字节两位十六进制，字节之间恰好一个空格；行尾没有别的字段，或恰好8个数，前两个十进制、其余十六进制，都不超过64位。
    """
    last_token, last, rows = token_start.size - 1, buffer.size - 1, np.arange(base.size)

    def token(offset: 'int | np.ndarray'):
        """取每一行的第offset个字段。参数: offset为字段序号，可为数组。返回: (起点, 长度)，没有该字段时长度为0。异常: 无。"""
        present = fields > offset
        index = np.where(present, base + offset, 0)
        begin = token_start[index]
        return begin, np.where(present, token_end[index] - begin, 0)

    begin, length = token(0)
    field_end = begin + length
    stamp, good = _stamps(buffer, begin, length)
    good &= _word(buffer, *token(1), b'CANFD')
    channel, valid = _number(buffer, *token(2), 5)
    good &= valid & (channel >= 1) & (channel <= 65536)
    transmit, valid = _directions(buffer, *token(3))
    good &= valid
    identifier, extended, valid = _identifiers(buffer, *token(4))
    good &= valid
    # ID后面不是单独一个0或1时是名称，BRS从再后一个字段起。
    begin, length = token(5)
    named = ~((length == 1) & ((buffer[begin] == 48) | (buffer[begin] == 49)))
    flags = np.where(transmit, FLAG_TX, 0).astype(np.uint8)
    for offset, bit in ((5, FLAG_BRS), (6, FLAG_ESI)):
        begin, length = token(offset + named)
        good &= (length == 1) & ((buffer[begin] == 48) | (buffer[begin] == 49))
        flags |= np.where(buffer[begin] == 49, bit, 0).astype(np.uint8)
    begin, length = token(7 + named)
    code = _HEX[buffer[begin]].astype(np.int64)
    good &= (length == 1) & (code >= 0)
    size = FD_SIZES[np.maximum(code, 0)]
    begin, length = token(8 + named)
    value, valid = _number(buffer, begin, length, 2)
    good &= valid & (value == size)
    # 数据字节：第一个字节起到最后一个字节止恰好3×字节数−1个字符，再核对每三个字符是两位十六进制加一个分隔字符。
    first = 9 + named
    extra = fields - first - size
    good &= (extra == 0) | (extra == 8)
    start = token_start[np.minimum(base + first, last_token)]
    stop = token_end[np.minimum(base + first + np.maximum(size, 1) - 1, last_token)]
    good &= (size == 0) | (stop - start == 3 * size - 1)
    data = np.zeros((base.size, max(8, int(size[good].max(initial=0)))), np.uint8) if want_columns else None
    for value in np.flatnonzero(np.bincount(size[good])).tolist() if good.any() else ():
        if value:
            chosen = rows[good & (size == value)]
            cells = record_view(buffer, np.dtype((_HEX_CELL, (value,))))[start[chosen]]
            byte = _HEX_PAIR[cells['pair']]
            # 最后一个字节后面的分隔字符可能是空格、回车或换行，它是字段的结尾，已由字段的划分保证。
            good[chosen] = (byte >= 0).all(axis=1) & (cells['gap'][:, :-1] == 32).all(axis=1)
            if want_columns:
                data[chosen, :value] = byte.astype(np.uint8)
    chosen = rows[good & (extra == 8)]
    if chosen.size:
        tail = (base + first + size)[chosen][:, None] + np.arange(8)
        begin, length = token_start[tail], token_end[tail] - token_start[tail]
        text = gather_padded(buffer, begin[:, 0], np.minimum(begin[:, 7] + length[:, 7] - begin[:, 0], 255))
        # 附加字段的文字里只能有十六进制字符与空格（不足的部分补的是0）；前两个字段再核对是十进制数。
        valid = ((_HEX[text] >= 0) | (text == 32) | (text == 0)).all(axis=1) & (length[:, 2:] <= 16).all(axis=1)
        for position in (0, 1):
            valid &= _number(buffer, begin[:, position], length[:, position], 19)[1]
        good[chosen] = valid & (begin[:, 7] + length[:, 7] - begin[:, 0] <= 255)
    columns = None
    if want_columns:
        columns = FrameColumns(channel.astype(np.uint32), (identifier | np.where(extended, EXTENDED_BIT, 0)).astype(np.uint32), flags,
                               np.maximum(code, 0).astype(np.uint8), data)
    return stamp, field_end, good, columns


def scan_asc_block(raw, want_columns):
    """整批处理一块ASC文本：分行、分字段，核对经典数据行与CAN FD数据行并读出时间。

    参数: raw为bytes，须以换行符结尾（调用方按行切块）；want_columns为True时同时读出通道、ID、方向、DLC与数据。
    返回: _ASCBlock。异常: 无；任何不完全符合的行都只是归入slow_index，由调用方逐行解释。
    CAN FD行的条件见_fd_lines；经典数据行整批核对通过的条件与原读取器的快速路径相同或更严：整行只有可见ASCII字符与空格；
    时间为不超过10位整数（不超过9223372035秒）、不超过9位小数的十进制数；通道1至65536；ID为不超过8位十六进制，可带x表示扩展帧，且不超出11位或29位；
    方向为Rx/Tx/rx/tx/RX/TX；类型为d；DLC为一位十六进制，数据字节数为min(DLC, 8)，每个两位十六进制；
    行尾没有别的字段，或是完整的统计尾“Length = n BitCount = n ID = n”（n为十进制，最后一个等于报文ID）。
    本函数不依赖任何共享状态，可以在线程里对不同的块同时调用。
    """
    block = _ASCBlock()
    buffer = block.buffer = np.frombuffer(raw, dtype=np.uint8)
    newline = buffer == 10
    line_end = block.line_end = np.flatnonzero(newline)
    line_start = block.line_start = np.empty(line_end.size, dtype=np.int64)
    line_start[0] = 0
    line_start[1:] = line_end[:-1] + 1
    # 空格、回车、换行分隔字段；其他控制字符与非ASCII字节所在的行不做整批处理。
    separator = newline | (buffer == 32) | (buffer == 13)
    word = ~separator
    begins = word.copy()
    begins[1:] &= separator[:-1]
    token_start = np.flatnonzero(begins)
    token_end = np.flatnonzero(word[:-1] & separator[1:]) + 1
    first = np.searchsorted(token_start, line_start)
    count = np.searchsorted(token_start, line_end) - first
    odd = (buffer > 126) | ((buffer < 32) & word)
    line_odd = np.logical_or.reduceat(odd, line_start) if odd.any() else np.zeros(line_end.size, dtype=bool)
    block.fast_index = block.fast_stamp = block.fast_field = np.empty(0, dtype=np.int64)
    block.fast_kind = np.empty(0, dtype=np.uint8)
    block.columns = FrameColumns.empty(0) if want_columns else None
    block.slow_index = np.flatnonzero((count >= 1) | line_odd)
    if not token_start.size:
        return block
    last_token, last = token_start.size - 1, buffer.size - 1
    # 候选：字段足够、首字符是数字、整行没有特殊字节。只在候选行上做后面的核对。
    lead = buffer[token_start[np.minimum(first, last_token)]]
    rows = np.flatnonzero((count >= 6) & (lead >= 48) & (lead <= 57) & ~line_odd)
    if not rows.size:
        return block
    # 第二个字段以C开头的候选只可能是CAN FD行，另行核对；其余按经典数据行核对。
    fast = buffer[token_start[first[rows] + 1]] == 67
    parts = []
    if fast.any():
        chosen = rows[fast]
        stamp, end, good, columns = _fd_lines(buffer, token_start, token_end, first[chosen], count[chosen], want_columns)
        parts.append((chosen[good], np.full(int(np.count_nonzero(good)), KIND_FD, np.uint8), stamp[good], (end - line_start[chosen])[good],
                      columns.take(good) if want_columns else None))
        rows = rows[~fast]
    if rows.size:
        parts.append(_classic_lines(buffer, token_start, token_end, line_start, rows, first[rows], count[rows], want_columns))
    index, kind, stamp, field = (np.concatenate(values) for values in list(zip(*parts))[:4])
    columns = FrameColumns.concatenate([part[4] for part in parts]) if want_columns else None
    if len(parts) > 1:
        # 两种行交错出现：按行号排回原来的先后。
        order = np.argsort(index, kind='stable')
        index, kind, stamp, field = index[order], kind[order], stamp[order], field[order]
        columns = columns.take(order) if want_columns else None
    block.fast_index, block.fast_kind, block.fast_stamp, block.fast_field, block.columns = index, kind, stamp, field, columns
    slow = (count >= 1) | line_odd
    slow[index] = False
    block.slow_index = np.flatnonzero(slow)
    return block


def _classic_lines(buffer: np.ndarray, token_start: np.ndarray, token_end: np.ndarray, line_start: np.ndarray, rows: np.ndarray,
                   base: np.ndarray, fields: np.ndarray, want_columns: bool) -> tuple:
    """核对一批“时间 通道 ID 方向 d DLC 数据…”的行，给出通过的那些行（条件见scan_asc_block）。

    参数: buffer为块字节；token_start为全块各字段的起点；token_end为全块各字段的终点；line_start为全块各行的起点；rows为候选行的行号；base为这些行第一个字段的序号；
        fields为各行的字段数（不少于6）；want_columns为True时同时给出字段列。
    返回: (通过的行号, 帧型uint8数组, int64纳秒时间, 行首到时间文字末尾的字节数, FrameColumns或None)。异常: 无。
    """
    last = buffer.size - 1

    def token(offset: 'int | np.ndarray'):
        """取每个候选行的第offset个字段。参数: offset为字段序号，可为数组。返回: (起点, 长度)，没有该字段时长度为0。异常: 无。"""
        present = fields > offset
        index = np.where(present, base + offset, 0)
        begin = token_start[index]
        return begin, np.where(present, token_end[index] - begin, 0)

    begin, length = token(0)
    stamp, good = _stamps(buffer, begin, length)
    field = begin + length - line_start[rows]
    # 通道。
    begin, length = token(1)
    channel, valid = _number(buffer, begin, length, 5)
    good &= valid & (channel >= 1) & (channel <= 65536)
    identifier, extended, valid = _identifiers(buffer, *token(2))
    good &= valid
    transmit, valid = _directions(buffer, *token(3))
    good &= valid
    # 类型d与一位十六进制DLC。
    begin, length = token(4)
    good &= (length == 1) & (buffer[begin] == 100)
    begin, length = token(5)
    code = _HEX[buffer[begin]].astype(np.int64)
    good &= (length == 1) & (code >= 0)
    size = np.minimum(np.maximum(code, 0), 8)
    data = np.zeros((rows.size, 8), dtype=np.uint8) if want_columns else None
    for position in range(8):
        begin, length = token(6 + position)
        used = position < size
        high = _HEX[buffer[begin]]
        low = _HEX[buffer[np.minimum(begin + 1, last)]]
        good &= ~used | ((length == 2) & (high >= 0) & (low >= 0))
        if want_columns:
            data[:, position] = np.where(used & (high >= 0) & (low >= 0), high * 16 + low, 0)
    # 行尾：没有别的字段，或完整的统计尾。
    extra = fields - 6 - size
    with_tail = extra == 9
    good &= (extra == 0) | with_tail
    if (good & with_tail).any():
        for offset, text in ((0, b'Length'), (1, b'='), (3, b'BitCount'), (4, b'='), (6, b'ID'), (7, b'=')):
            begin, length = token(6 + size + offset)
            good &= ~with_tail | _word(buffer, begin, length, text)
        for offset in (2, 5):
            begin, length = token(6 + size + offset)
            good &= ~with_tail | _number(buffer, begin, length, 19)[1]
        begin, length = token(6 + size + 8)
        value, valid = _number(buffer, begin, length, 10)
        good &= ~with_tail | (valid & (value == identifier))
    columns = None
    if want_columns:
        flags = np.where(transmit, FLAG_TX, 0).astype(np.uint8)
        columns = FrameColumns(channel[good].astype(np.uint32), (identifier | np.where(extended, EXTENDED_BIT, 0))[good].astype(np.uint32),
                               flags[good], code[good].astype(np.uint8), data[good])
    return rows[good], np.full(int(np.count_nonzero(good)), KIND_DATA, np.uint8), stamp[good], field[good], columns


def scan_asc_span(path: str, offset: int, length: int, padded: bool, want_columns: bool) -> _ASCBlock:
    """在工作进程里读出文件的一段并整批处理；供进程池调用。

    参数: path为文件路径；offset为这一块在文件里的起点（字节位置）；length为这一块的字节数，主进程已按行切好、以换行结尾；
        padded为True表示这是文件最后一行、没有换行符，读出后补上CR+LF（与主进程拿着的字节相同）；
        want_columns为True时同时读出通道、ID、方向、DLC与数据。
    返回: _ASCBlock，其中buffer为None——主进程自己留着这一块的字节，不必传回。
    异常: OSError为读不到这么多字节（文件在读取期间变短）。
    每个工作进程把打开过的文件留着，同一个文件的后续各块不再重新打开；换到别的文件时关掉旧的。
    """
    stream = _SPAN_FILES.get(path)
    if stream is None:
        for other in list(_SPAN_FILES):
            _SPAN_FILES.pop(other).close()
        stream = _SPAN_FILES[path] = open(path, 'rb')
    stream.seek(offset)
    raw = stream.read(length)
    if len(raw) != length:
        raise OSError('The ASC file got shorter while it was being read')
    block = scan_asc_block(raw + b'\r\n' if padded else raw, want_columns)
    block.buffer = None
    return block


class ASCFileScanner:
    """按块读一个ASC文件，交出一批一批的帧；并给出本文件的时间常数。

    构造时用原读取器读到第一帧，取得它确定的日期参照，换成三个常数：
    key_base（行时间加它得到分析时间）、out_base（行时间加它得到导出时钟）、anchor_ns（日期参照，没有日期时为None）。
    first_key为第一帧的分析时间，first_line为它的行号。没有任何帧的文件empty为True，这些值没有意义。
    batches()才真正读全文件。
    """

    def __init__(self, spec, budget, *, want_columns=False, block_bytes=ASC_BLOCK_BYTES, check_cancel=None, pool=None,
                 processes: 'ProcessPoolExecutor | None' = None, process_workers: int = 0):
        """核对声明并读到第一帧。

        参数: spec为ASCSpec；budget为共享资源账本；want_columns为True时每批带帧字段（跨格式导出用）；
            block_bytes为每次读入的字节数；check_cancel为可选的无参取消回调，每块调用一次；
            pool为可选线程池，给了就同时整批处理几块（结果仍按文件先后交出）；
            processes为可选进程池，给了就把各块交给工作进程整批处理（优先于线程池）；
            process_workers为进程池的进程数，给了进程池时须不小于1。
        返回: None。异常: ASCLayoutUnsupported为编码、解析版本或头部写法不在整批处理范围内（调用方改用ASCRecordScanner）；
            DirectExportUnsupported为首帧不在直接导出范围内（含原读取器报错）；
            TypeError为spec类型不对；ValueError为给了进程池却没有给进程数；OSError为打不开文件。
        """
        if type(spec) is not ASCSpec:
            raise TypeError('ASCFileScanner needs an ASCSpec')
        # parser_version为auto时先认出CAN FD行的写法（BUG-ASC-008），认出是标准写法的才整批处理。
        spec = resolved_asc_spec(spec)
        if processes is not None and (type(process_workers) is not int or process_workers < 1):
            raise ValueError('A process pool needs a process count')
        self.spec, self._budget, self._want_columns = spec, budget, want_columns
        self._block_bytes, self._check_cancel, self._pool = int(block_bytes), check_cancel, pool
        self._processes, self._process_workers = processes, process_workers
        self._held_cost = self._block_cost = self._record_cost = 0
        self.frames = 0  # 已交出的帧数。
        self._codec = codecs.lookup(spec.encoding).name
        # 只整批处理标准布局；统计尾专用入口与Sclicer布局的行写法不同，改为按记录读。
        if self._codec not in _ASCII_COMPATIBLE or spec.parser_version != 'vector-asc-v1':
            raise ASCLayoutUnsupported('The ASC encoding or layout cannot be read in blocks')
        self.empty, self.key_base, self.out_base, self.anchor_ns, self.anchor_has_fraction = True, 0, 0, None, False
        self.first_key = self.first_line = None
        self.skipped_bytes = 0  # 按范围读时跳过、没有读入的字节数（累计）。
        self._tail = None  # tail_key()的结果，只算一次。
        reader = self._reader()
        try:
            try:
                record = next(reader)
            except StopIteration:
                return
            self._adopt(reader)
            self.empty, self.first_key, self.first_line = False, record.time_ns, record.line_number
        except (ValueError, IndexError, OverflowError) as error:
            raise DirectExportUnsupported(str(error)) from error
        finally:
            reader.close()

    def _reader(self):
        """建立一个原读取器。参数: 无。返回: ASCRead。异常: 原构造错误。只借用它的逐行解释与日期参照规则。"""
        return ASCRead(self.spec, self._budget, retain_original=False, retain_source_time=True)

    def _adopt(self, reader):
        """从已确定日期参照的原读取器取本文件的时间常数。参数: reader为ASCRead。返回: None。
        异常: ASCLayoutUnsupported为文件不是十六进制、绝对时间的写法。"""
        if reader._base != 16 or reader._mode != 'absolute':
            raise ASCLayoutUnsupported('The ASC file is not base hex timestamps absolute')
        self.key_base = reader._block_ns + self.spec.offset_ns
        self.out_base = reader._block_ns + reader._export_delta
        self.anchor_ns, self.anchor_has_fraction = reader._record_ns, reader.anchor_has_fraction

    def analysis_ns(self, stamp_ns):
        """把行时间换成分析时间。参数: stamp_ns为int64数组。返回: int64数组。异常: 无。ASC的分析时间是精确整数。"""
        return stamp_ns + self.key_base

    def rebuild_delta(self, legacy: bool) -> int:
        """给出本文件里“导出时钟减分析时间”的固定差，与逐帧读取交给报文重建的两个时间之差相同。
        参数: legacy不使用（只对BLF有区别）。返回: int纳秒。异常: 无。"""
        return self.out_base - self.key_base

    def _blocks(self, stream):
        """把文件切成以换行结尾的块。参数: stream为已打开的二进制输入流。
        返回: 生成器，逐块交出(这一块在文件里的起点, bytes, 是否补了行尾)。
        异常: DirectExportUnsupported为一行超过长度上限；取消回调的异常原样传出。"""
        carry, position = b'', 0
        while True:
            if self._check_cancel is not None:
                self._check_cancel()
            data = stream.read(self._block_bytes)
            if not data:
                break
            raw = carry + data if carry else data
            cut = raw.rfind(b'\n') + 1
            if cut == 0:
                # 这一块里没有换行：行过长由原读取器报错，否则继续往后读。
                if len(raw) > MAX_ASC_LINE_CHARS * 4:
                    raise DirectExportUnsupported('An ASC line is too long')
                carry = raw
                continue
            carry = raw[cut:]
            yield position, raw[:cut] if carry else raw, False
            position += cut
        if carry:
            # 最后一行没有换行符：补上CR+LF再处理，写出时这一行就带规范的行尾。
            yield position, carry + b'\r\n', True

    def _probe(self, stream: 'BinaryIO', middle: int, high: int):
        """找middle之后第一条完整的计时行。

        参数: stream为已打开的二进制输入流；middle为起找位置（它所在的那一行不完整，跳过）；high为不必再往后找的位置。
        返回: (该行行首的字节位置, 行时间纳秒)；到high或文件末尾都没有计时行时为None。异常: OSError为读文件失败。
        计时行指行首是十进制时间的行（帧与带时间的事件都算）；文件头、注释等不带时间的行跳过。
        """
        stream.seek(middle)
        position, carry, first = middle, b'', True
        while position < high:
            data = stream.read(_PROBE_BYTES)
            if not data:
                return None
            lines = (carry + data).split(b'\n')
            start = position - len(carry)
            carry = lines.pop()
            for line in lines:
                if first:
                    first = False
                else:
                    found = _PROBE_STAMP.match(line)
                    if found is not None:
                        fraction = found.group(2) or b''
                        return start, int(found.group(1)) * 1000000000 + int(fraction.ljust(9, b'0') or b'0')
                start += len(line) + 1
            position += len(data)
        return None

    def _locate(self, stream: 'BinaryIO', key: int, low: int, size: int) -> int:
        """按字节二分，找一个尽量靠后的行首：它之前的计时行都早于key，从它读起不会漏掉不早于key的行。

        参数: stream为已打开的二进制输入流；key为分析时间；low为已知满足条件的行首（此前读到的行都早于key）；size为文件字节数。
        返回: 行首的字节位置，不小于low。异常: OSError为读文件失败。
        前提是文件内时间不减。收窄到SEEK_WINDOW以内就停，所以返回位置与真正的起点之间最多相差这么多字节。
        """
        target, high = key - self.key_base, size
        while high - low > SEEK_WINDOW:
            middle = (low + high) // 2
            found = self._probe(stream, middle, high)
            if found is None or found[1] >= target:
                high = middle
            else:
                low = found[0]
        return low

    def _range_blocks(self, stream: 'BinaryIO', ranges: 'Sequence[tuple[int, int]]', state: dict, tail_from: 'int | None' = None):
        """只读给定时间范围附近的字节，切成以换行结尾的块。

        参数: stream为已打开的二进制输入流；ranges为按先后排好、互不重叠的(起点, 终点)分析时间范围列表；
            state为batches()的跨块状态（日期参照是否已确定、已处理到的行时间、跳过的字节段）；
            tail_from不为None时忽略ranges：确定日期参照后直接跳到这个字节位置之后的第一个行首，读到文件末尾（取末帧时间用）。
        返回: 生成器，逐块交出(这一块在文件里的起点, bytes, 是否补了行尾)。
        异常: DirectExportUnsupported为一行超过长度上限；OSError为读文件失败；取消回调的异常原样传出。
        做法: 日期参照确定之前按HEAD_BYTES顺序读；之后每读一块前看已处理到的时间——已过当前范围的终点就换下一个范围（没有了就结束），
            还没到当前范围的起点且值得跳就二分定位过去。已处理到的时间由_finish更新，提前读入几块时它滞后几块，只会多读，不会少读。
        """
        size = os.fstat(stream.fileno()).st_size
        position, pending = 0, list(ranges)
        while position < size:
            if self._check_cancel is not None:
                self._check_cancel()
            if state['resolved'] and state['last'] is not None:
                target = position
                if tail_from is not None:
                    if tail_from > position:
                        found = self._probe(stream, tail_from, size)
                        target = size if found is None else found[0]
                    tail_from = 0
                else:
                    reached = state['last'] + self.key_base
                    while pending and reached >= pending[0][1]:
                        pending.pop(0)
                    if not pending:
                        return
                    if reached < pending[0][0]:
                        target = self._locate(stream, pending[0][0], position, size)
                # 跳过去省不下一块就不跳。
                if target > position + self._block_bytes or tail_from == 0 and target > position:
                    state['skipped'].append((position, target))
                    self.skipped_bytes += target - position
                    position = target
                    if position >= size:
                        return
            stream.seek(position)
            data = stream.read(self._block_bytes if state['resolved'] else min(HEAD_BYTES, self._block_bytes))
            cut = data.rfind(b'\n') + 1
            while cut == 0:
                # 这一段里没有换行：行过长交原读取器报错；到了文件末尾就是最后一行没有换行符，补上CR+LF。
                if len(data) > MAX_ASC_LINE_CHARS * 4:
                    raise DirectExportUnsupported('An ASC line is too long')
                more = stream.read(self._block_bytes)
                if not more:
                    if data:
                        yield position, data + b'\r\n', True
                    return
                data += more
                cut = data.rfind(b'\n') + 1
            yield position, data[:cut], False
            position += cut

    def tail_key(self):
        """给出文件最后一帧的分析时间，只读文件开头与末尾各一小段。

        参数: 无。返回: int纳秒；没有任何帧的文件为None。异常: 同batches()。结果只算一次。
        末尾这一段里没有帧（例如文件以大段注释结束）时把这一段放大再读，直到读到帧为止。
        """
        if self.empty:
            return None
        if self._tail is None:
            size, window, frames, skipped = self.spec.path.stat().st_size, SEEK_WINDOW, self.frames, self.skipped_bytes
            try:
                while self._tail is None:
                    last = None
                    for batch in self._scan(None, max(0, size - window)):
                        if len(batch):
                            last = int(batch.stamp_ns[-1])
                    if last is not None:
                        self._tail = last + self.key_base
                    elif window >= size:
                        self._tail = self.first_key
                    window *= 8
            finally:
                # 取末帧时间不算“交出的帧”，也不算跳过的字节。
                self.frames, self.skipped_bytes = frames, skipped
        return self._tail

    def batches(self, ranges: 'Sequence[tuple[int, int]] | None' = None):
        """按块读文件，逐块交出FrameBatch（可能为空批）。

        参数: ranges为None时从头读全文件；否则为按先后排好、互不重叠的(起点, 终点)分析时间范围列表（含起点、不含终点），
            只保证交出这些范围内的全部帧——范围以外的帧可能交出（文件开头一小段、定位余量）也可能跳过。
        返回: 生成器。异常: DirectExportUnsupported为出现直接导出不处理的内容；
            CANTextError为文件内时间回退；OSError为读文件失败；取消回调的异常原样传出。
        有线程池时提前读入几块并同时做整批处理；需要逐行解释的行与时间先后的核对仍在本线程按文件先后做。
        处理期间按块大小的若干倍预约内存，生成器结束或被关闭时归还。按范围读时被跳过的字节不检查，见模块说明。
        """
        return self._scan(ranges, None)

    def _scan(self, ranges: 'Sequence[tuple[int, int]] | None', tail_from: 'int | None'):
        """batches()与tail_key()共用的读取过程。参数: ranges为要读的时间范围列表，含义同batches()；
            tail_from为字节位置，不为None时只读文件开头与这个位置之后的部分。
        返回: 生成器，逐块交出FrameBatch。异常: 同batches()。"""
        reader = self._reader()
        state = {'resolved': False, 'last': None, 'lines': 0, 'skipped': []}
        ahead = (self._process_workers * _PROCESS_AHEAD if self._processes is not None
                 else 1 if self._pool is None else _BLOCKS_AHEAD)
        waiting = deque()
        _reserve_owned_ram(self, self._block_bytes * (_SCAN_COST_FACTOR * ahead + _HELD_COST_FACTOR), '_block_cost')
        path = str(self.spec.path)
        resume = None  # 改为按记录读时从这一物理行接着交出。
        try:
            with self.spec.path.open('rb') as stream:
                blocks = (self._blocks(stream) if ranges is None and tail_from is None
                          else self._range_blocks(stream, ranges or (), state, tail_from))
                try:
                    yield from self._block_batches(blocks, reader, state, waiting, ahead, path)
                except ASCLayoutUnsupported:
                    # 这一块里有整批处理不认的写法：它的帧一帧也没有交出，从它的第一行起改为按记录读。
                    resume = self._resume_line(state)
        finally:
            # 提前结束时还没取结果的块不再需要；已经在跑的让它跑完，结果丢弃。
            for item in waiting:
                item[1].cancel()
            reader.close()
            _release_owned_ram(self, self._block_cost, '_block_cost')
        if resume is not None:
            yield from _record_batches(self, resume)

    def _block_batches(self, blocks: 'Iterator[tuple[int, bytes, bool]]', reader: ASCRead, state: dict, waiting: deque, ahead: int,
                       path: str):
        """把切好的各块整批处理后按文件先后交出。

        参数: blocks为_blocks或_range_blocks的生成器；reader为逐行解释用的原读取器；state为跨块状态；
            waiting为在途块的队列（由_scan在结束时取消）；ahead为同时在途的块数；path为文件路径文字（交给工作进程）。
        返回: 生成器，逐块交出FrameBatch。异常: 同batches()；ASCLayoutUnsupported为某一块里有整批处理不认的写法。
        """
        for offset, raw, padded in blocks:
            if self._processes is not None:
                # 工作进程按位置自己读这一段；本进程留着raw，结果回来后接上。
                waiting.append((raw, self._processes.submit(scan_asc_span, path, offset, len(raw) - (2 if padded else 0),
                                                            padded, self._want_columns), offset))
            elif self._pool is None:
                yield self._finish(reader, state, scan_asc_block(raw, self._want_columns), offset)
                continue
            else:
                waiting.append((None, self._pool.submit(scan_asc_block, raw, self._want_columns), offset))
            if len(waiting) >= ahead:
                yield self._finish(reader, state, *self._take(waiting.popleft()))
        while waiting:
            yield self._finish(reader, state, *self._take(waiting.popleft()))

    def _resume_line(self, state: dict) -> int:
        """给出正在处理、因写法不认而中止的那一块的第一行行号。
        参数: state为跨块状态（lines为此前各块的行数，skipped为按范围读时跳过的字节段）。
        返回: int，从1开始。异常: OSError为读文件失败。跳过的字节段里的行要另外数上（只在这时读一遍那些字节）。"""
        line = state['lines'] + 1
        if state['skipped']:
            with self.spec.path.open('rb') as stream:
                for begin, end in state['skipped']:
                    stream.seek(begin)
                    line += stream.read(end - begin).count(b'\n')
        return line

    @staticmethod
    def _take(item: tuple) -> tuple:
        """取一块整批处理的结果。参数: item为(本进程留着的字节或None, Future, 这一块在文件里的起点)。
        返回: (_ASCBlock, 这一块在文件里的起点)。
        异常: DirectExportUnsupported为工作进程异常结束或读到的字节与本进程不一致；整批处理的其他异常原样传出。"""
        raw, future, offset = item
        try:
            block = future.result()
        except BrokenExecutor as error:
            raise DirectExportUnsupported('The ASC splitting process ended with an error') from error
        except OSError as error:
            raise DirectExportUnsupported(str(error)) from error
        if raw is not None:
            block.buffer = np.frombuffer(raw, dtype=np.uint8)
            if block.line_end.size and int(block.line_end[-1]) != len(raw) - 1:
                raise DirectExportUnsupported('The ASC file changed while it was being read')
        return block, offset

    def frame_line(self, batch: FrameBatch, index: int, ordinal: int) -> int:
        """给出一批里某一帧在文件里的物理行号（从1开始），供报出与原读取器相同的带行号的错误（FIX-EXPORT-03）。

        参数: batch为本扫描器交出的FrameBatch（带origin与start）；index为这一帧在批里的位置；ordinal不使用（行号由字节位置算出）。
        返回: int。异常: OSError为读文件失败。
        做法: 这一行行首在文件里的字节位置等于batch.origin加start，数出它之前的换行符个数再加1；
            按范围读时跳过的字节也照数，所以行号与从头逐行读的原读取器相同。只在报错时调用，读一遍该位置之前的字节。
        """
        if batch.line is not None:
            # 改为按记录读之后交出的帧带着原读取器记下的行号。
            return int(batch.line[index])
        remaining, count = int(batch.origin) + int(batch.start[index]), 0
        with self.spec.path.open('rb') as stream:
            while remaining > 0:
                data = stream.read(min(remaining, 4 * 1024 * 1024))
                if not data:
                    break
                count += data.count(b'\n')
                remaining -= len(data)
        return count + 1

    def _explain(self, reader, state, text, number):
        """把一行交给原读取器解释。参数: reader原读取器；state扫描状态；text为去掉首尾空白的一行；number为文件内行号（从1开始）。
        返回: 原读取器的结果（一帧的记录或None）。异常: DirectExportUnsupported为原读取器报错、
        文件写法不在范围内或日期参照与构造时不同。"""
        started = reader._started
        reader.line_number = number  # 原读取器的记录要带物理行号。
        try:
            record = reader._line(text)
        except (ValueError, IndexError, OverflowError) as error:
            raise DirectExportUnsupported(str(error)) from error
        if reader._started and not started:
            # 第一条计时行刚确定日期参照：核对与构造时读到的相同。
            previous = (self.key_base, self.out_base, self.anchor_ns)
            self._adopt(reader)
            if not self.empty and previous != (self.key_base, self.out_base, self.anchor_ns):
                raise ASCLayoutUnsupported('The ASC date reference changes inside the file')
            state['resolved'] = True
        elif started and not reader._decided:
            # 新的触发块要等它的首条事件决定参照，整批处理不跟踪；改为按记录读，由原读取器解释。
            raise ASCLayoutUnsupported('A new trigger block starts in the middle of the ASC file')
        return record

    def _finish(self, reader: ASCRead, state: dict, block: _ASCBlock, origin: int) -> FrameBatch:
        """处理一块里需要逐行解释的行，核对时间先后，组成一批帧。

        参数: reader为原读取器；state为跨块状态（是否已确定日期参照、上一条计时行的时间、已读行数）；block为scan_asc_block的结果；
            origin为这一块在文件里的起点（字节位置），记进FrameBatch供报错时算行号。
        返回: FrameBatch。异常: 同batches()。
        """
        buffer, line_start, line_end = block.buffer, block.line_start, block.line_end
        if line_end.size and int((line_end - line_start).max()) > MAX_ASC_LINE_CHARS:
            raise DirectExportUnsupported('An ASC line is too long')
        raw = buffer.tobytes() if block.slow_index.size > 64 else None
        encoding = self.spec.encoding
        plain = 'utf-8' if self._codec == 'utf-8-sig' else encoding
        first_fast = int(block.fast_index[0]) if block.fast_index.size else None
        timed_index, timed_stamp = [], []
        frame_index, frame_stamp, frame_field, frames, codes = [], [], [], [], []

        def decode(index):
            """取出一行的文字。参数: index为块内行号。返回: (解码后的整行, 行首字节序标记的字节数)。异常: DirectExportUnsupported为编码错误。"""
            begin, end = int(line_start[index]), int(line_end[index])
            data = raw[begin:end] if raw is not None else buffer[begin:end].tobytes()
            # 只有文件第一行可能带字节序标记；它不属于文字，但占行首的字节。
            marked = state['lines'] + index == 0 and plain != encoding and data.startswith(codecs.BOM_UTF8)
            try:
                return data.decode(encoding if marked else plain, errors='strict'), 3 if marked else 0
            except UnicodeError as error:
                raise DirectExportUnsupported('ASC encoding error') from error

        def resolve_with_fast():
            """日期参照尚未确定而第一条计时行已整批通过时，仍让原读取器看一遍这一行来确定参照。
            参数: 无。返回: None。异常: DirectExportUnsupported为原读取器报错或看过之后仍没有确定参照。"""
            self._explain(reader, state, decode(first_fast)[0].strip(), state['lines'] + first_fast + 1)
            if not state['resolved']:
                raise DirectExportUnsupported('The first timed ASC line has no date reference')

        for index in block.slow_index.tolist():
            if not state['resolved'] and first_fast is not None and first_fast < index:
                resolve_with_fast()
            text, mark = decode(index)
            stripped = text.strip()
            record = self._explain(reader, state, stripped, state['lines'] + index + 1)
            if not stripped or not stripped[0].isdigit():
                continue
            # 计时行：时间文字须是普通十进制数，位数在整数纳秒能精确表示的范围内。
            token = stripped.split()[0]
            whole, _, fraction = token.partition('.')
            if (not token.isascii() or not _STAMP.fullmatch(token) or len(whole) > 10 or int(whole) > _MAX_SECONDS
                    or len(fraction) > 9):
                raise ASCLayoutUnsupported('The ASC time text cannot be read in blocks')
            stamp = int(whole) * 1000000000 + (int(fraction.ljust(9, '0')) if fraction else 0)
            timed_index.append(index)
            timed_stamp.append(stamp)
            if record is None:
                continue
            if record.time_ns != stamp + self.key_base:
                raise ASCLayoutUnsupported('ASC line time differs from the reader')
            frame_index.append(index)
            frame_stamp.append(stamp)
            frame_field.append(mark + len(text[:len(text) - len(text.lstrip()) + len(token)].encode(plain)))
            frames.append(record.frame)
            codes.append(record.dlc_code)
        if not state['resolved'] and first_fast is not None:
            resolve_with_fast()
        # 时间先后：整批通过的行与逐行解释的计时行合在一起，按行号核对不回退。
        stamps, order = block.fast_stamp, block.fast_index
        if timed_index:
            order = np.concatenate((order, np.array(timed_index, dtype=np.int64)))
            stamps = np.concatenate((stamps, np.array(timed_stamp, dtype=np.int64)))
            rank = np.argsort(order, kind='stable')
            order, stamps = order[rank], stamps[rank]
        if stamps.size:
            previous = np.empty(stamps.size, dtype=np.int64)
            previous[0] = stamps[0] if state['last'] is None else state['last']
            previous[1:] = stamps[:-1]
            backward = np.flatnonzero(stamps < previous)
            if backward.size:
                # 按范围读时跳过了一些字节：报错的行号要加上其中的行数，这时才去数。
                line = state['lines'] + int(order[backward[0]]) + 1
                if state['skipped']:
                    with self.spec.path.open('rb') as stream:
                        for begin, end in state['skipped']:
                            stream.seek(begin)
                            line += stream.read(end - begin).count(b'\n')
                raise CANTextError(self.spec.path, line, 'Time goes backwards in the ASC source')
            state['last'] = int(stamps[-1])
            # 行时间加上日期参照后须仍在int64纳秒内；后面整批相加不查越界，这里按最大的一行先核对，越界交原读取器报错。
            if state['last'] + max(self.key_base, self.out_base, 0) > _INT64_MAX or min(self.key_base, self.out_base) < -_INT64_MAX:
                raise DirectExportUnsupported('ASC time plus the date reference is out of the int64 nanosecond range')
        # 组成一批：逐行解释出来的帧按行号插回原来的先后。
        index, stamp, field, kind, columns = block.fast_index, block.fast_stamp, block.fast_field, block.fast_kind, block.columns
        if frame_index:
            extra_kind, extra = frame_rows(frames, codes)
            index = np.concatenate((index, np.array(frame_index, dtype=np.int64)))
            stamp = np.concatenate((stamp, np.array(frame_stamp, dtype=np.int64)))
            field = np.concatenate((field, np.array(frame_field, dtype=np.int64)))
            kind = np.concatenate((kind, extra_kind))
            rank = np.argsort(index, kind='stable')
            index, stamp, field, kind = index[rank], stamp[rank], field[rank], kind[rank]
            if self._want_columns:
                columns = FrameColumns.concatenate([columns, extra]).take(rank)
        state['lines'] += int(line_end.size)
        self.frames += int(index.size)
        start = line_start[index]
        return FrameBatch(stamp, kind, buffer=buffer, start=start, length=line_end[index] + 1 - start, field=field,
                          columns=columns, origin=origin)


class ASCRecordScanner:
    """按记录读一个ASC文件，交出一批一批的帧（FIX-EXPORT-03）。

    用于整批处理不认的写法（base dec、相对时间、其他解析版本或编码；构造ASCFileScanner时抛ASCLayoutUnsupported）。
    对外的属性与方法同ASCFileScanner：empty、key_base、out_base、anchor_ns、anchor_has_fraction、first_key、first_line、frames、
    analysis_ns()、rebuild_delta()、batches()、frame_line()；不支持按时间范围读与tail_key()，调用方不能给它传范围。
    构造时用原读取器读到第一帧，按它确定的日期参照取得三个时间常数（含义同ASCFileScanner）；batches()用原读取器从头逐条读，
    每RECORD_BATCH条拼成一批（只带帧字段与行号，写出时一律由字段生成行），并逐条核对时间常数与日期参照不变。
    """

    def __init__(self, spec: ASCSpec, budget: 'ResourceBudget', *, check_cancel: 'Callable[[], None] | None' = None) -> None:
        """核对声明并读到第一帧。

        参数: spec为ASCSpec；budget为共享资源账本；check_cancel为可选的无参取消回调（原读取器每行调用一次）。
        返回: None。异常: TypeError为spec类型不对；DirectExportUnsupported为第一帧读不出（含原读取器报错，交逐帧路径按它的方式报出），
            或第一帧的时间换算与读取器的参照不一致；OSError为打不开文件。
        """
        if type(spec) is not ASCSpec:
            raise TypeError('ASCRecordScanner needs an ASCSpec')
        self.spec, self._budget, self._check_cancel = spec, budget, check_cancel
        self._held_cost = self._record_cost = 0
        self.frames = 0  # 已交出的帧数。
        self.empty, self.key_base, self.out_base, self.anchor_ns, self.anchor_has_fraction = True, 0, 0, None, False
        self.first_key = self.first_line = None
        reader = ASCRead(spec, budget, retain_original=False, retain_source_time=True)
        try:
            try:
                record = next(reader)
            except StopIteration:
                return
            except (ValueError, IndexError, OverflowError) as error:
                raise DirectExportUnsupported(str(error)) from error
            # 与ASCFileScanner._adopt相同的常数：文件内时间为分析时间减key_base，导出时钟为文件内时间加out_base。
            self.key_base = reader._block_ns + spec.offset_ns
            self.out_base = reader._block_ns + reader._export_delta
            self.anchor_ns, self.anchor_has_fraction = reader._record_ns, reader.anchor_has_fraction
            if record.source_time_ns - record.time_ns != self.out_base - self.key_base or record.clock_anchor_ns != self.anchor_ns:
                raise DirectExportUnsupported('Time conversion or date reference changes inside the ASC file')
            self.empty, self.first_key, self.first_line = False, record.time_ns, record.line_number
        finally:
            reader.close()

    def analysis_ns(self, stamp_ns: np.ndarray) -> np.ndarray:
        """把文件内时间换成分析时间。参数: stamp_ns为int64数组。返回: int64数组。异常: 无。"""
        return stamp_ns + self.key_base

    def rebuild_delta(self, legacy: bool) -> int:
        """给出本文件里“导出时钟减分析时间”的固定差。参数: legacy不使用。返回: int纳秒。异常: 无。"""
        return self.out_base - self.key_base

    def batches(self):
        """从头逐条读文件，逐批交出FrameBatch。

        参数: 无。返回: 生成器。异常: 原读取器的异常（数据错误、时间回退，文字同原读取器）；
            DirectExportUnsupported为某条记录的时间换算或日期参照与本文件的常数不同；预算错误。
        """
        return _record_batches(self, 1)

    def frame_line(self, batch: FrameBatch, index: int, ordinal: int) -> int:
        """给出一批里某一帧的物理行号。参数: batch为本扫描器交出的FrameBatch（带line）；index为这一帧在批里的位置；ordinal不使用。
        返回: int（从1开始）。异常: 无。"""
        return int(batch.line[index])


def rewrite_asc_lines(buffer, start, length, field, line_ns, channel=None):
    """把选中的行复制出来，只把行首的时间改成新的值（给了channel时另改通道号）。

    参数: buffer为来源块的字节（不修改）；start、length为各行的起点与字节数（含行尾换行，int64）；
        field为各行行首到原时间文字末尾的字节数；line_ns为各行要写的时间（非负int64纳秒）；
        channel为None，或各行要写的通道号（int64，从1起；CHANNEL-MERGE-01给文件改通道号时传入）。
    返回: (新的uint8数组, 各行在其中的起点, 各行字节数)，行与行首尾相接。
    异常: DirectExportUnsupported为给了channel、却在某行时间后面找不到通道数字。
    新时间右对齐写在原时间字段里（行首的空格也算字段）；写不下时在行首加宽。行尾不是CR+LF的行补上CR，使输出行尾统一。
    给了channel时再改通道数字（见_rewrite_asc_channels）。行的其余字节原样保留。
    """
    rows = gather_rows(buffer, start, length)
    length = length.copy()
    position = np.cumsum(length) - length
    end = position + length
    grow = np.maximum(asc_time_width(line_ns) - field, 0)
    # 每行以换行符结尾；它前面不是回车的行要补一个。
    bare = np.ones(length.size, dtype=bool)
    long_enough = length >= 2
    bare[long_enough] = rows[end[long_enough] - 2] != 13
    if grow.any() or bare.any():
        where = np.concatenate((np.repeat(position, grow), end[bare] - 1))
        value = np.concatenate((np.full(int(grow.sum()), 32, dtype=np.uint8), np.full(int(bare.sum()), 13, dtype=np.uint8)))
        rows = np.insert(rows, where, value)
        length += grow + bare
        position = np.cumsum(length) - length
        field = field + grow
    write_asc_times(rows, position + field, field, line_ns)
    if channel is not None:
        rows, position, length = _rewrite_asc_channels(rows, position, length, position + field, channel)
    return rows, position, length


_BLANK_LIMIT = 64  # 时间与通道之间最多跳过的空白字符数；超过时当作找不到通道。


def _skip_blank(rows: 'np.ndarray', at: 'np.ndarray', end: 'np.ndarray') -> 'np.ndarray':
    """把各行的位置移过空格与制表符。

    参数:
        rows (np.ndarray): 各行首尾相接的uint8数组。
        at (np.ndarray): 各行当前位置（int64）。
        end (np.ndarray): 各行末尾的位置（不含，int64）。
    返回: 新的位置数组（不越过行尾）。异常: 无。
    """
    last = rows.size - 1
    for _ in range(_BLANK_LIMIT):
        byte = rows[np.minimum(at, last)]
        blank = (at < end) & ((byte == 32) | (byte == 9))
        if not blank.any():
            break
        at = at + blank
    return at


def _rewrite_asc_channels(rows: 'np.ndarray', position: 'np.ndarray', length: 'np.ndarray', after: 'np.ndarray',
                          channel: 'np.ndarray') -> tuple:
    """把各行里的通道数字改成新值，其余字节不动（CHANNEL-MERGE-01）。

    参数:
        rows (np.ndarray): 各行首尾相接的uint8数组（可原位修改）。
        position (np.ndarray): 各行在rows里的起点（int64）。
        length (np.ndarray): 各行的字节数（int64）。
        after (np.ndarray): 各行时间文字末尾的位置（int64）。
        channel (np.ndarray): 各行要写的通道号（int64，从1起）。
    返回: (uint8数组, 各行起点, 各行字节数)；新号位数多时在通道前插入空格，数组变长。
    异常: DirectExportUnsupported为某行时间后面找不到通道数字。
    通道的位置: 经典帧、远程帧、错误帧的行是“时间 通道 …”；CAN FD帧的行是“时间 CANFD 通道 …”。
    写法: 新号右对齐写在原通道数字的位置，位数少时前面补空格，位数多时先在前面插入空格加宽（与改时间的做法相同）。
    """
    end = position + length
    last = rows.size - 1
    at = _skip_blank(rows, after, end)
    # CAN FD行：时间后面先是CANFD，跳过它和后面的空白才是通道。
    fd = np.ones(at.size, dtype=bool)
    for k, byte in enumerate(b'CANFD'):
        fd &= (at + k < end) & (rows[np.minimum(at + k, last)] == byte)
    if fd.any():
        at = np.where(fd, _skip_blank(rows, at + 5, end), at)
    stop = at.copy()
    for _ in range(6):
        byte = rows[np.minimum(stop, last)]
        digit = (stop < end) & (byte >= 48) & (byte <= 57)
        if not digit.any():
            break
        stop = stop + digit
    width = stop - at
    if (width == 0).any():
        raise DirectExportUnsupported('an ASC line has no channel number after the time')
    digits = decimal_digits(channel)
    grow = np.maximum(digits - width, 0)
    if grow.any():
        # 在通道数字前插入空格；之后各行起点依次后移前面各行插入的总数，本行的通道末尾再后移本行插入的个数。
        rows = np.insert(rows, np.repeat(at, grow), 32)
        length = length + grow
        moved = np.cumsum(length) - length
        shift = moved - position
        at, stop, width, position = at + shift, stop + shift + grow, width + grow, moved
    for back in range(1, int(width.max()) + 1):
        # back为从通道字段末尾往前数的第几个字符：先写个位、十位……，写完的位置补空格。
        inside = back <= width
        value, count = channel[inside], digits[inside]
        rows[stop[inside] - back] = np.where(back <= count, 48 + value // POW10[back - 1] % 10, 32).astype(np.uint8)
    return rows, position, length


class _SpecialRecord:
    """把一帧原帧包成原有行写法需要的样子。frame为LegacyRawFrame；remote_dlc_known恒为True（特殊帧不是缺DLC的远程帧）。"""

    __slots__ = ('frame', 'remote_dlc_known')

    def __init__(self, frame):
        """保存原帧。参数: frame为LegacyRawFrame。返回: None。异常: 无。"""
        self.frame, self.remote_dlc_known = frame, True


def _table_time(table: np.ndarray, keep: np.ndarray, seconds: np.ndarray, nanos: np.ndarray) -> None:
    """把各行的时间写进表的第0—21列（第21列是空格）。参数: table为字符表；keep为要保留的格子；seconds为时间的整数秒部分（int64，非负）；nanos为纳秒部分（int64，非负）。
    返回: None。异常: 无。十进制数字三位一组查表写入，比逐位做除法快；每组先取商和余数，再查出三个字符。"""
    # 0—10列：整数秒，右对齐（最多11位：前2位、再三组各3位）；只保留实际有的位数。
    upper, rest = np.divmod(seconds, 1000000)
    middle, lower = np.divmod(rest.astype(np.uint32), np.uint32(1000))
    top, high = np.divmod(upper.astype(np.uint32), np.uint32(1000))
    table[:, 0:2] = np.take(_DEC3, top, axis=0)[:, 1:]
    table[:, 2:5], table[:, 5:8] = np.take(_DEC3, high, axis=0), np.take(_DEC3, middle, axis=0)
    table[:, 8:11] = np.take(_DEC3, lower, axis=0)
    keep[:, 0:11] = np.arange(10, -1, -1) < decimal_digits(seconds)[:, None]
    # 11列小数点；12—20列小数位：前6位总是写，后3位只在不是整微秒时写。
    milli, rest = np.divmod(nanos.astype(np.uint32), np.uint32(1000000))
    micro, tail = np.divmod(rest, np.uint32(1000))
    table[:, 11] = 46
    table[:, 12:15], table[:, 15:18] = np.take(_DEC3, milli, axis=0), np.take(_DEC3, micro, axis=0)
    table[:, 18:21] = np.take(_DEC3, tail, axis=0)
    keep[:, 11:18] = True
    keep[:, 18:21] = (tail != 0)[:, None]
    keep[:, 21] = True


def _table_channel(table: np.ndarray, keep: np.ndarray, at: int, channel: np.ndarray) -> None:
    """把各行的通道（最多5位）写进表的第at列起的5列，后面一列是空格。参数: table为字符表；keep为要保留的格子；at为起始列；channel为通道（uint32，1至65536）。
    返回: None。异常: 无。"""
    high, low = np.divmod(channel, np.uint32(1000))
    table[:, at:at + 2] = np.take(_DEC3, high, axis=0)[:, 1:]
    table[:, at + 2:at + 5] = np.take(_DEC3, low, axis=0)
    keep[:, at:at + 5] = np.arange(4, -1, -1) < decimal_digits(channel.astype(np.int64))[:, None]
    keep[:, at + 5] = True


def _table_identifier(table: np.ndarray, keep: np.ndarray, at: int, value: np.ndarray) -> None:
    """把各行的ID（最多8位小写十六进制）写进表的第at列起的8列，再后一列写扩展帧的x，然后一列是空格。
    参数: table为字符表；keep为要保留的格子；at为起始列；value为identifier列（最高位为扩展标志，uint32）。返回: None。异常: 无。"""
    identifier = (value & 0x1fffffff).astype(np.int64)
    digits = np.searchsorted(16 ** np.arange(1, 8, dtype=np.int64), identifier, side='right') + 1
    # 按字节查两位字符，高位字节在前。
    octets = identifier.astype('<u4').view(np.uint8).reshape(-1, 4)
    table[:, at:at + 8] = np.take(_HEX2, octets[:, ::-1], axis=0).reshape(-1, 8)
    keep[:, at:at + 8] = np.arange(7, -1, -1) < digits[:, None]
    table[:, at + 8] = 120
    keep[:, at + 8] = (value & EXTENDED_BIT) != 0
    keep[:, at + 9] = True


def _table_payload(table: np.ndarray, keep: np.ndarray, at: int, data: np.ndarray, size: np.ndarray) -> None:
    """把各行的数据字节写进表的第at列起：每个字节三列（空格与两位小写十六进制），只保留前size个字节；最后两列写回车换行。
    参数: table为字符表，宽度为at加3倍data宽度再加2；keep为要保留的格子；at为起始列；data为数据字节矩阵；size为各行字节数。返回: None。异常: 无。"""
    count, width = data.shape
    body = np.empty((count, width, 3), dtype=np.uint8)
    body[:, :, 0] = 32
    body[:, :, 1:] = np.take(_HEX2, data, axis=0)
    table[:, at:-2] = body.reshape(count, 3 * width)
    keep[:, at:-2] = np.repeat(np.arange(width) < size[:, None], 3, axis=1)
    table[:, -2], table[:, -1] = 13, 10
    keep[:, -2:] = True


def _classic_text(columns: FrameColumns, seconds: np.ndarray, nanos: np.ndarray) -> tuple:
    """把一批经典数据帧写成文本行。参数: columns为这些帧的字段列（已核对范围）；seconds为各行时间的整数秒部分；nanos为纳秒部分。
    返回: (uint8数组，各行首尾相接；各行字节数int64数组)。异常: 无。先按最宽的排法放进固定70列的表，再把用不到的格子去掉。"""
    code = columns.dlc.astype(np.int64)
    table = np.full((code.size, _LINE_WIDTH), 32, dtype=np.uint8)
    keep = np.zeros(table.shape, dtype=bool)
    # 0—21列时间；22—27列通道；28—37列ID；38—39列方向；41列类型；43列DLC；40、42列是空格；44列起数据字节。
    _table_time(table, keep, seconds, nanos)
    _table_channel(table, keep, 22, columns.channel)
    _table_identifier(table, keep, 28, columns.identifier)
    table[:, 38] = np.where(columns.flags & FLAG_TX, 84, 82)
    table[:, 39] = 120
    table[:, 41] = 100
    table[:, 43] = _LOWER_HEX[code]
    keep[:, 38:44] = True
    _table_payload(table, keep, 44, columns.data[:, :8], np.minimum(code, 8))
    return table[keep], keep.sum(axis=1).astype(np.int64)


def _fd_text(columns: FrameColumns, seconds: np.ndarray, nanos: np.ndarray) -> tuple:
    """把一批CAN FD数据帧写成文本行（MF4-01/E1）。参数: columns为这些帧的字段列（写法规整、已核对范围）；seconds为各行时间的整数秒部分；nanos为纳秒部分。
    返回: (uint8数组，各行首尾相接；各行字节数int64数组)。异常: 无。做法与_classic_text相同，表的宽度按最长的一帧。
    行的写法（BUG-ASC-005）: CANoe按固定列宽读CANFD行，所以这里几个字段要右对齐、前面补空格——时间11列、通道3列、ID（连同扩展帧的x）8列、
        字节数2列；方向后面3个空格，ID后面是两个空格加名称一栏32个空格；数据字节后面是8个附加字段（见_FD_TAIL），其中Flags为
        0x1000（CAN FD帧）加0x2000（BRS）、0x4000（ESI），其余的量程序不知道，按规范写0。写出的行与frame_exports._asc_line逐字节相同。"""
    size = FD_SIZES[columns.dlc]
    width = max(1, int(size.max(initial=0)))
    body_end = _FD_LINE_HEAD + 3 * width
    table = np.full((size.size, body_end + _FD_TAIL.size), 32, dtype=np.uint8)
    keep = np.zeros(table.shape, dtype=bool)
    # 0—21列时间；22—27列“CANFD ”；28—33列通道；34—38列方向与3个空格；39—47列ID与x；48—82列35个空格；83列BRS；85列ESI；87列DLC编码；
    # 89—90列字节数；84、86、88列是空格；91列起数据字节，其后是8个附加字段与行尾。
    _table_time(table, keep, seconds, nanos)
    # 时间右对齐到11列：整微秒的时间有“整数位数加7”个字符，整数秒不满4位时前面补空格；带9位小数的时间不短于11个字符，不用补。
    padding = ((nanos % 1000 == 0)[:, None] & (np.arange(10, -1, -1) < 4) & (np.arange(10, -1, -1) >= decimal_digits(seconds)[:, None]))
    table[:, 0:11][padding] = 32
    keep[:, 0:11] |= padding
    table[:, 22:27] = np.frombuffer(b'CANFD', np.uint8)
    keep[:, 22:28] = True
    _table_channel(table, keep, 28, columns.channel)
    # 通道右对齐到3列：不满3位时前面补空格。
    padding = (np.arange(4, -1, -1) < 3) & (np.arange(4, -1, -1) >= decimal_digits(columns.channel.astype(np.int64))[:, None])
    table[:, 28:33][padding] = 32
    keep[:, 28:33] |= padding
    table[:, 34] = np.where(columns.flags & FLAG_TX, 84, 82)
    table[:, 35] = 120
    keep[:, 34:39] = True
    _table_identifier(table, keep, 39, columns.identifier)
    # ID右对齐到8列，扩展帧的x算在这8列里：十六进制位数加x不满8个字符时前面补空格。
    extended = (columns.identifier & EXTENDED_BIT) != 0
    digits = np.searchsorted(16 ** np.arange(1, 8, dtype=np.int64), (columns.identifier & 0x1fffffff).astype(np.int64), side='right') + 1
    padding = (np.arange(7, -1, -1) < (8 - extended)[:, None]) & (np.arange(7, -1, -1) >= digits[:, None])
    table[:, 39:47][padding] = 32
    keep[:, 39:47] |= padding
    table[:, 83] = np.where(columns.flags & FLAG_BRS, 49, 48)
    table[:, 85] = np.where(columns.flags & FLAG_ESI, 49, 48)
    table[:, 87] = _LOWER_HEX[columns.dlc]
    table[:, 89:91] = np.take(_DEC3, size, axis=0)[:, 1:]
    table[size < 10, 89] = 32
    keep[:, 48:91] = True
    # 数据字节：每个字节三列（空格与两位小写十六进制），只保留前size个；后面接8个附加字段与行尾。
    body = np.empty((size.size, width, 3), dtype=np.uint8)
    body[:, :, 0] = 32
    body[:, :, 1:] = np.take(_HEX2, columns.data[:, :width], axis=0)
    table[:, _FD_LINE_HEAD:body_end] = body.reshape(size.size, 3 * width)
    keep[:, _FD_LINE_HEAD:body_end] = np.repeat(np.arange(width) < size[:, None], 3, axis=1)
    table[:, body_end:] = _FD_TAIL
    table[:, body_end + _FD_FLAG_AT] = 49 + 2 * ((columns.flags & FLAG_BRS) != 0) + 4 * ((columns.flags & FLAG_ESI) != 0)
    keep[:, body_end:] = True
    return table[keep], keep.sum(axis=1).astype(np.int64)


def build_asc_lines(columns, kind, line_ns):
    """把一批帧整批写成ASC文本行，写法与原有导出逐字节相同。

    参数: columns为FrameColumns；kind为帧型数组；line_ns为各行时间（非负int64纳秒，距日期行）。
    返回: (uint8数组，各行首尾相接、行尾CR+LF；各行字节数的int64数组；写成文本时丢了字段的帧数)。
    异常: DirectExportUnsupported为出现原有导出会拒绝的帧（标准帧ID超出11位、DLC或通道超出范围、
        没有原帧可用的特殊帧等），由原有路径处理或报出原错误。
    行格式: “时间 通道 ID[x] Rx|Tx d DLC 数据…”，十六进制小写、字段间一个空格；远程帧为“时间 通道 ID[x] Rx|Tx r [DLC]”；
        CAN FD帧按CANoe的列宽写，并带8个附加字段（BUG-ASC-005，见_fd_text）：
        “时间 CANFD 通道 Rx|Tx ID BRS ESI DLC 字节数 数据… 0 0 Flags 0 0 0 0 0”，其中时间右对齐11列、通道3列、ID连同扩展帧的x共8列、
        字节数2列，方向后面3个空格，ID后面两个空格加名称一栏32个空格。
    做法: 经典数据帧、写法规整的CAN FD帧各自整批生成（_classic_text、_fd_text）；远程帧、错误帧与写法不规整的CAN FD帧很少，
        逐行生成（后两种用原有导出的行写法），最后按帧的先后编成一串。
    """
    count = int(line_ns.size)
    if not count:
        return np.empty(0, dtype=np.uint8), np.empty(0, dtype=np.int64), 0
    special = columns.kept()
    plain = ~special
    identifier = (columns.identifier & 0x1fffffff).astype(np.int64)
    extended = (columns.identifier & EXTENDED_BIT) != 0
    channel = columns.channel.astype(np.int64)
    code = columns.dlc.astype(np.int64)
    remote, fast = kind == KIND_REMOTE, (kind == KIND_FD) & plain
    if (line_ns.min() < 0 or (plain & ((channel < 1) | (channel > 65536) | (~extended & (identifier > 0x7ff))
                                       | (code > np.where(remote, 8, 15)))).any() or (plain & (kind > KIND_REMOTE) & ~fast).any()):
        raise DirectExportUnsupported('Some frames cannot be written as ASC lines in a block')
    seconds, nanos = np.divmod(line_ns, 1000000000)
    length, groups, limited = np.empty(count, dtype=np.int64), [], 0
    for chosen, build in ((kind == KIND_DATA, _classic_text), (fast, _fd_text)):
        chosen &= plain
        if chosen.all():
            return *build(columns, seconds, nanos), 0
        rows = np.flatnonzero(chosen)
        if rows.size:
            text, length[rows] = build(columns.take(rows), seconds[rows], nanos[rows])
            groups.append((rows, text))
    # 其余的帧逐行生成。
    pieces, rows = [], np.flatnonzero(special | remote)
    for row in rows.tolist():
        if special[row]:
            try:
                text, losses = _asc_line(_SpecialRecord(columns.special[row]), int(line_ns[row]))
            except ValueError as error:
                raise DirectExportUnsupported(str(error)) from error
            limited += bool(losses)
        else:
            second, nano = int(seconds[row]), int(nanos[row])
            prefix = f'{second}.{nano // 1000:06d}' if nano % 1000 == 0 else f'{second}.{nano:09d}'
            flags = int(columns.flags[row])
            suffix = '' if flags & FLAG_REMOTE_NO_DLC else f' {int(code[row]):x}'
            text = (f'{prefix} {int(channel[row])} {int(identifier[row]):x}{"x" if extended[row] else ""} '
                    f'{"Tx" if flags & FLAG_TX else "Rx"} r{suffix}\r\n').encode('ascii')
        pieces.append(text)
        length[row] = len(text)
    if pieces:
        groups.append((rows, np.frombuffer(b''.join(pieces), dtype=np.uint8)))
    return woven_bytes(length, groups), length, limited
