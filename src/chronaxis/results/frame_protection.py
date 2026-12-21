"""计数器与校验码的校正（CAN-TOOLS-03/C3，BL-19）：protection的配置检查、四种校验算法、原文件核对与写出时的校正。

2026-12-20 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-03.md第六节第6、8小节，手算用例见第十三节第10小节Q1至Q11。

做什么:
    1. read_protection读outputs.can_frames.protection的每一项（一个报文一项）：报文ID、可选的通道、计数器与校验码在DBC里的信号名、
       校验算法（sum_xor_ff、sum、xor、crc8；crc8另写polynomial、init、xor_out，可选reflect），以及可选的参与计算的字节bytes。
       两个信号的位置由planning.frame_signals查出（与改写的field同一套规则），编成ProtectionTarget：计数器每一位所在的字节与位、
       循环的范围；校验码所在的字节。读文件时不再查DBC。
    2. 检查配置时报错的情形（方案六.6，用例Q8）：没写edits、开关不是true却写了protection、开关为true却没写protection；
       信号不在那个报文里；校验码不是8位或不单独占满一个字节；计数器或校验码在多路复用的分支里（这一版不支持）、计数器是浮点信号、
       两个信号的位有交集；bytes写法不对或含校验码所在的字节、超出DBC里报文的长度；同一报文写了两项；
       打开校正又改写了计数器或校验码本身（要故意写错的校验码做故障注入时关掉校正）。
       打开校正而被改写的报文没写在protection里时不报错（Q10），uncovered列出这些报文，摘要注明“未校正”。
    3. ProtectionSet.apply在写出时对一组帧（已按写出先后排好，FrameEditSet已套用改写）校正，一帧里的先后是
       “改写→计数器→校验码”（校验码把计数器所在的字节也算进去）：
       - 原文件核对：每个列出的报文的每一帧先用原来的字节按所写算法算一遍，与原校验码比；计数器看原来是否逐帧加1。
       - 计数器：每个输出文件里、每个列出的报文从第一帧的原计数值开始逐帧加1、到上限后回到下限；原来就连续的不变，
         接不上处以后的帧都改成接续的值（没被改写的帧也会被改，Q3、Q4）。状态按（输出文件、报文目标）记住下一帧该是几、
         上一帧原来是几，跨批接续；保存在调用方给的state字典里（一份导出一个）。
       - 校验码：只在内容有变化的帧（被改写的，或计数器被改的）上按所写算法重算；内容没变的帧保持原样（原来就不对的也不改）。
       - 帧比计数器或校验码（或bytes的末字节）所在的字节短时，这一部分跳过并计数：没有计数器字节的帧不进计数器的接续，
         没有校验码字节的帧不核对、不重算。
四种算法（方案六.6的表；参与计算的字节默认是这一帧里校验码所在字节以外的全部字节，写bytes时为[起, 止]两端都含）:
    sum_xor_ff：字节相加取低8位，再与0xFF异或；sum：字节相加取低8位；xor：字节逐个异或；
    crc8：8位CRC，按通行的参数模型（多项式polynomial、初值init、结果异或xor_out；reflect为true时每个输入字节按位反转，
        结果在异或xor_out之前也按位反转），用256项的查表逐字节算。四个公开校验值（对文字“123456789”）：SAE J1850（0x1D、0xFF、0xFF）
        得0x4B，AUTOSAR CRC8H2F（0x2F、0xFF、0xFF）得0xDF，CRC-8/MAXIM（0x31、0、0，reflect）得0xA1，CRC-8/DARC（0x39、0、0，reflect）得0x15。
    四种都对一批帧整批算（numpy数组，按字节列循环，最多64列）。
计数器的范围: 由DBC的最小、最大值换成原始码（按系数与偏移，须是整数）；DBC没给范围（或写[0|0]）时取位数能放下的全部码。
    DBC给的范围超出位数能放下的码时，以位数能放下的为准（帧里放不下更大的码）。到上限后回到下限（[0|15]就是0至15后回到0）。
约束: 只读DBC定义，不读报文文件；不改protection没列出的报文，也不改计数器、校验码以外的位。
"""

from dataclasses import dataclass
from fractions import Fraction

from ..planning.checks import PlanValidationError, object_at

ALGORITHMS = ('sum_xor_ff', 'sum', 'xor', 'crc8')  # 这一版支持的校验算法。
_ITEM_KEYS = ('channel', 'polynomial', 'init', 'xor_out', 'reflect', 'bytes')  # 一项里可选的键（必填的是frame_id、counter、checksum、algorithm）。
_CRC_KEYS = ('polynomial', 'init', 'xor_out')  # crc8必填、其余算法不能写的参数。
WARN_SHARE = 0.5  # 原文件里校验码不符的帧超过这个比例时醒目提示（不符的帧多于一半）。
FIX_NOTE = ('counters and checksums were corrected for the messages listed in protection: '
            'checksums were recalculated only in frames whose content changed')  # 打开校正时摘要与记录里的说明。


def _reverse_table() -> tuple:
    """一个字节按位反转的对照表（crc8的reflect用）。参数: 无。返回: 256项的元组，下标为原字节。异常: 无。"""
    return tuple(int(f'{value:08b}'[::-1], 2) for value in range(256))


_REVERSED = _reverse_table()  # 字节按位反转：_REVERSED[0x01] == 0x80。


def _crc_table(polynomial: int) -> tuple:
    """按多项式造crc8的256项查表（不反转的左移算法）。

    参数: polynomial (int): 生成多项式（0至255，不含最高的x^8项）。
    返回: 256项的元组：table[字节]为寄存器为0时送入这个字节、移完8位后的寄存器值。异常: 无。
    """
    table = []
    for value in range(256):
        register = value
        # 每移出一位：最高位为1时左移后与多项式异或，否则只左移；只保留低8位。
        for _ in range(8):
            register = ((register << 1) ^ polynomial) & 0xFF if register & 0x80 else (register << 1) & 0xFF
        table.append(register)
    return tuple(table)


@dataclass(frozen=True)
class Checksum:
    """一项里写的校验算法及参与计算的字节。

    不变量: algorithm是ALGORITHMS之一；crc8时polynomial、init、xor_out都是0至255的整数，其余算法时为None且reflect为False；
    span为None（这一帧里校验码所在字节以外的全部字节）或(起, 止)两端都含的字节序号。
    """

    algorithm: str  # 'sum_xor_ff'、'sum'、'xor'或'crc8'。
    polynomial: 'int | None' = None  # crc8的生成多项式；其余算法为None。
    init: 'int | None' = None  # crc8的初值；其余算法为None。
    xor_out: 'int | None' = None  # crc8的结果再异或的值；其余算法为None。
    reflect: bool = False  # crc8的输入字节与结果是否按位反转。
    span: 'tuple | None' = None  # bytes写的(起, 止)；None表示校验码所在字节以外的全部字节。

    def compute(self, payloads: 'np.ndarray', lengths: 'np.ndarray', byte: int) -> 'np.ndarray':
        """对一批帧按这个算法算校验码。

        参数: payloads (np.ndarray): 数据字节(N, 64)，uint8；lengths (np.ndarray): 各帧的数据字节数（int64）；
            byte (int): 校验码所在的字节（不写bytes时它不参与计算）。
        返回: uint8数组(N,)。调用方保证每帧都有校验码字节与bytes的末字节。异常: 无。
        """
        import numpy as np
        columns = np.arange(payloads.shape[1])
        if self.span is None:
            # 这一帧里校验码所在字节以外的全部字节（帧长以外的不算）。
            mask = (columns[None, :] < lengths[:, None]) & (columns[None, :] != byte)
        else:
            mask = np.broadcast_to((columns >= self.span[0]) & (columns <= self.span[1]), payloads.shape)
        values = np.where(mask, payloads, 0).astype(np.int64)
        if self.algorithm in ('sum', 'sum_xor_ff'):
            result = values.sum(axis=1) & 0xFF
            return (result ^ 0xFF if self.algorithm == 'sum_xor_ff' else result).astype(np.uint8)
        if self.algorithm == 'xor':
            return np.bitwise_xor.reduce(values, axis=1).astype(np.uint8)
        # crc8：寄存器从初值起，逐个字节列查表；不参与计算的列（帧长以外或校验码字节）寄存器不变。
        table = np.array(_crc_table(self.polynomial), dtype=np.int64)
        flip = np.array(_REVERSED, dtype=np.int64)
        register = np.full(payloads.shape[0], self.init, dtype=np.int64)
        last = int(columns[mask.any(axis=0)].max(initial=-1))
        for column in range(last + 1):
            active = mask[:, column]
            if not active.any():
                continue
            data = values[active, column]
            register[active] = table[register[active] ^ (flip[data] if self.reflect else data)]
        if self.reflect:
            register = flip[register]
        return (register ^ self.xor_out).astype(np.uint8)

    def text(self, byte: int) -> str:
        """写出算法与参与计算的字节。

        参数: byte (int): 校验码所在的字节（不写bytes时用来说明“除它以外”）。
        返回: 英文，例如'sum_xor_ff over every byte except byte 7'、'crc8 (polynomial 0x1D, init 0xFF, xor_out 0xFF, reflected) over bytes 0-6'。
        异常: 无。
        """
        name = self.algorithm
        if self.algorithm == 'crc8':
            name += (f' (polynomial 0x{self.polynomial:02X}, init 0x{self.init:02X}, xor_out 0x{self.xor_out:02X}'
                     + (', reflected)' if self.reflect else ')'))
        if self.span is None:
            return f'{name} over every byte except byte {byte}'
        first, last = self.span
        return f'{name} over byte {first}' if first == last else f'{name} over bytes {first}-{last}'


@dataclass(frozen=True)
class ProtectionTarget:
    """一项在一种帧（通道、DBC里的一份报文定义）上的位置：计数器每一位、循环范围，校验码所在的字节。

    不变量: counter_bits按从低位到高位排列，每项(字节, 字节内位号)；low <= high且都在位数能放下的码里；
    checksum_byte不在计数器所占的字节位里；needed为计数器所占的最后一个字节加1。
    """

    frame: 'FrameTarget'  # 计数器信号查到的帧目标（通道、报文ID、帧类型、报文名、DBC），帧类型的判断用它。
    counter_bits: tuple  # 计数器的各位((字节, 位), ...)，从最低位起。
    signed: bool  # 计数器的原始码是否按有符号数（补码）解释。
    low: int  # 计数器循环的下限（原始码）。
    high: int  # 计数器循环的上限（原始码）；到上限后回到下限。
    needed: int  # 帧至少要有几个字节才有计数器。
    checksum_byte: int  # 校验码所在的字节。
    length: int  # DBC里报文的字节数（bytes的范围不能超出它）。

    @property
    def counter_mask(self) -> int:
        """计数器所占的位，按64字节的big-endian整数表示（与FrameEdit的掩码同一写法）。参数: 无。返回: int。异常: 无。"""
        return sum(1 << ((63 - byte) * 8 + bit) for byte, bit in self.counter_bits)

    @property
    def checksum_mask(self) -> int:
        """校验码所占的位（一个整字节），写法同counter_mask。参数: 无。返回: int。异常: 无。"""
        return 0xFF << ((63 - self.checksum_byte) * 8)

    def read(self, payloads: 'np.ndarray') -> 'np.ndarray':
        """从一批帧里取出计数器的原始码。

        参数: payloads (np.ndarray): 数据字节(N, 64)，uint8；调用方保证每帧都有计数器所在的字节。
        返回: 原始码数组(N,)：位数不超过62时为int64，否则为Python整数的object数组（不溢出）。异常: 无。
        """
        import numpy as np
        size = len(self.counter_bits)
        kind = np.int64 if size <= 62 else object
        code = np.zeros(payloads.shape[0], dtype=kind)
        for place, (byte, bit) in enumerate(self.counter_bits):
            code = code | (((payloads[:, byte] >> bit) & 1).astype(np.int64).astype(kind) << place)
        if self.signed:
            # 补码：最高位为1时减去2的位数次方。
            code = np.where(code >= (1 << (size - 1)), code - (1 << size), code)
        return code

    def write(self, payloads: 'np.ndarray', rows: 'np.ndarray', codes: 'np.ndarray') -> None:
        """把计数器的原始码写进一批帧的指定行（原位修改payloads，计数器以外的位不变）。

        参数: payloads (np.ndarray): 数据字节(N, 64)，uint8；rows (np.ndarray): 要写的行号；codes (np.ndarray): 与rows一一对应的原始码。
        返回: None。异常: 无。
        """
        import numpy as np
        size = len(self.counter_bits)
        # 负数按补码写：先取低size位；位数超过62时用Python整数逐个取位（不溢出）。
        wide = size > 62
        values = [int(code) & ((1 << size) - 1) for code in codes] if wide else np.asarray(codes, dtype=np.int64) & ((1 << size) - 1)
        for place, (byte, bit) in enumerate(self.counter_bits):
            ones = (np.array([(value >> place) & 1 for value in values], dtype=np.uint8) if wide
                    else ((values >> place) & 1).astype(np.uint8))
            # 只换这一位：原字节与“这一位为0”的掩码相与，再或上新的位。
            payloads[rows, byte] = (payloads[rows, byte] & np.uint8(~(1 << bit) & 0xFF)) | (ones << np.uint8(bit))

    def wrap(self, codes: 'np.ndarray') -> 'np.ndarray':
        """把码换进循环范围[low, high]（low + (码 - low) mod 范围大小）。参数: codes (np.ndarray): 原始码。返回: 同形数组。异常: 无。"""
        return self.low + (codes - self.low) % (self.high - self.low + 1)

    def text(self) -> str:
        """写一句这种帧的说明。参数: 无。返回: 英文，例如'BMS_Status (0x1E5) of accept.dbc on channel 1'。异常: 无。"""
        from ..planning.frame_signals import frame_id_text
        return f'{self.frame.message} ({frame_id_text(self.frame.frame_id)}) of {self.frame.dbc.name} on channel {self.frame.channel}'


@dataclass(frozen=True)
class ProtectionItem:
    """protection里的一项，检查过写法、查出了位置。targets至少一项（省略channel而几个通道的DBC都有这个报文时各一项）。"""

    where: str  # 这一项在配置里的位置，例如'$.outputs.can_frames.protection[0]'。
    counter: str  # 计数器信号名。
    checksum: str  # 校验码信号名。
    check: Checksum  # 校验算法与参与计算的字节。
    targets: tuple  # ProtectionTarget元组，按通道、DBC里报文定义的先后。
    counter_layout: 'SignalLayout'  # 计数器的位版式（说明用；各通道相同时取第一项的）。

    def message(self) -> str:
        """写出报文与通道。参数: 无。返回: 英文，例如'BMS_Status (0x1E5) on channel 1'、'... on channels 1 and 2'。异常: 无。"""
        from ..planning.frame_signals import frame_id_text, _and
        first = self.targets[0].frame
        channels = sorted({target.frame.channel for target in self.targets})
        where = f'channel {channels[0]}' if len(channels) == 1 else 'channels ' + _and(channels)
        return f'{first.message} ({frame_id_text(first.frame_id)}) on {where}'

    def text(self, number: int) -> str:
        """写一句这一项的说明（validate、explain与摘要用）。

        参数: number (int): 第几项（从1起）。
        返回: 英文，例如'protection 1: BMS_Status (0x1E5) on channel 1: counter BMS_Counter (byte 6 bits 0-3, 0 to 15),
            checksum BMS_Checksum (byte 7), sum_xor_ff over every byte except byte 7'。
        异常: 无。
        """
        first = self.targets[0]
        place = self.counter_layout.place_text().rsplit(', ', 1)[0]
        return (f'protection {number}: {self.message()}: counter {self.counter} ({place}, {first.low} to {first.high}), '
                f'checksum {self.checksum} (byte {first.checksum_byte}), {self.check.text(first.checksum_byte)}')


class ProtectionStats:
    """一项在写出中累计的计数（按写出的帧计）。"""

    __slots__ = ('frames',  # 这个报文写出的帧数（protection列出的通道与帧类型）。
                 'renumbered',  # 计数器被改成接续值的帧数。
                 'recalculated',  # 重算了校验码的帧数（内容有变化的帧）。
                 'short',  # 帧比计数器、校验码或bytes的末字节短，有一部分跳过的帧数。
                 'checked',  # 原文件核对了校验码的帧数（有校验码字节与bytes的帧）。
                 'mismatched',  # 其中原校验码与所写算法算出的不同的帧数。
                 'counted',  # 原文件核对了计数器的帧数（有计数器字节的帧）。
                 'gaps')  # 原计数器没有逐帧加1的处数（每个输出文件里相邻两帧之间）。

    def __init__(self) -> None:
        """建立全为0的计数。参数: 无。返回: None。异常: 无。"""
        self.frames = self.renumbered = self.recalculated = self.short = 0
        self.checked = self.mismatched = self.counted = self.gaps = 0

    def record(self) -> dict:
        """写成记录里的字典。参数: 无。返回: dict（各计数）。异常: 无。"""
        return {name: getattr(self, name) for name in self.__slots__}


class ProtectionSet:
    """一次写出里要校正的全部报文：按写出先后校正一组帧，累计每项的计数。

    状态: stats与items一一对应；计数器的接续状态不放在这里，由调用方按一份导出给一个state字典（键为(输出文件编号, 目标序号)）。
    """

    def __init__(self, items: tuple, uncovered: tuple = ()) -> None:
        """记下各项。参数: items (tuple): ProtectionItem元组，按列出的先后；
        uncovered (tuple): 被改写、但没写在protection里的报文说明（英文），摘要注明“未校正”。返回: None。异常: 无。"""
        self.items = tuple(items)
        self.uncovered = tuple(uncovered)
        self.stats = tuple(ProtectionStats() for _ in self.items)
        self._targets = [(number, target) for number, item in enumerate(self.items) for target in item.targets]
        self.ids = {(target.frame.channel, target.frame.frame_id) for _, target in self._targets}  # 用来挑出要看的帧。

    def fresh(self) -> 'ProtectionSet':
        """同样的各项、计数从0起的一份（每次写出各用一份：计划里的这一份不累计计数，计划可以反复运行）。
        参数: 无。返回: ProtectionSet。异常: 无。"""
        return ProtectionSet(self.items, self.uncovered)

    def apply(self, original: 'np.ndarray', final: 'np.ndarray', lengths: 'np.ndarray', channel: 'np.ndarray', frame_id: 'np.ndarray',
              extended: 'np.ndarray', fd: 'np.ndarray', files: 'np.ndarray', state: dict) -> None:
        """按写出先后对一组帧核对原文件、定计数器、重算校验码（原位修改final）。

        参数:
            original (np.ndarray): 原来的数据字节(N, 64)，uint8，按写出先后；
            final (np.ndarray): 套用了改写的数据字节（同形），在这里改计数器与校验码；
            lengths (np.ndarray): 各帧的数据字节数；channel (np.ndarray): 写出时的通道（从1起）；frame_id (np.ndarray): 报文ID；
            extended (np.ndarray): 扩展帧标志；fd (np.ndarray): CAN FD标志；
            files (np.ndarray): 每帧所属的输出文件编号（int64；同一份导出里不同的文件编号不同）；
            state (dict): 这份导出的计数器接续状态，键为(输出文件编号, 目标序号)，值为(下一帧该是的码, 上一帧原来的码)；在这里更新。
        返回: None。异常: 无。
        """
        import numpy as np
        for index, (number, target) in enumerate(self._targets):
            frame = target.frame
            chosen = (channel == frame.channel) & (frame_id == frame.frame_id)
            if frame.is_extended is not None:
                chosen &= extended == frame.is_extended
            if frame.is_fd is not None:
                chosen &= fd == frame.is_fd
            rows = np.flatnonzero(chosen)
            if not rows.size:
                continue
            stats = self.stats[number]
            stats.frames += int(rows.size)
            size = lengths[rows]
            span = target.checksum_byte if self.items[number].check.span is None else max(target.checksum_byte, self.items[number].check.span[1])
            with_counter = size >= target.needed
            with_sum = size > span
            stats.short += int((~with_counter | ~with_sum).sum())
            self._counter(index, target, stats, rows[with_counter], original, final, files, state)
            self._checksum(target, self.items[number].check, stats, rows[with_sum], original, final, lengths)

    @staticmethod
    def _counter(index: int, target: ProtectionTarget, stats: ProtectionStats, rows: 'np.ndarray', original: 'np.ndarray',
                 final: 'np.ndarray', files: 'np.ndarray', state: dict) -> None:
        """一种帧的计数器：核对原来是否逐帧加1，并把接不上的改成接续的值。

        参数: index (int): 目标序号（state的键用）；target (ProtectionTarget): 这种帧的位置；stats (ProtectionStats): 计数；
            rows (np.ndarray): 有计数器字节的帧，按写出先后；original (np.ndarray): 原来的数据字节，从它读原计数值；
            final (np.ndarray): 改后的数据字节，接不上的计数器写在这里；
            files (np.ndarray): 每帧所属的输出文件编号；state (dict): 接续状态（见apply）。
        返回: None。异常: 无。
        """
        import numpy as np
        if not rows.size:
            return
        codes = target.read(original[rows])
        stats.counted += int(rows.size)
        # 按输出文件分开接续；各文件按第一次出现的先后处理（文件之间互不影响）。
        owners = files[rows]
        kinds, first = np.unique(owners, return_index=True)
        for owner in kinds[np.argsort(first)].tolist():
            where = np.flatnonzero(owners == owner)
            own = codes[where]
            key = (owner, index)
            expected_next, previous = state.get(key, (None, None))
            # 原文件核对：相邻两帧（含上一批的最后一帧）原来的码是否逐帧加1（到上限后回到下限）。
            before = own[:-1] if previous is None else np.concatenate([np.array([previous], dtype=own.dtype), own[:-1]])
            after = own[1:] if previous is None else own
            stats.gaps += int((after != target.wrap(before + 1)).sum())
            # 接续：这个文件里的第一帧取原值，之后逐帧加1循环；与原值不同的帧改掉。
            start = own[0] if expected_next is None else expected_next
            wanted = target.wrap(start + np.arange(own.size, dtype=np.int64).astype(own.dtype))
            moved = wanted != own
            if moved.any():
                target.write(final, rows[where][moved], wanted[moved])
                stats.renumbered += int(moved.sum())
            state[key] = (target.wrap(wanted[-1] + 1), own[-1])

    @staticmethod
    def _checksum(target: ProtectionTarget, check: Checksum, stats: ProtectionStats, rows: 'np.ndarray', original: 'np.ndarray',
                  final: 'np.ndarray', lengths: 'np.ndarray') -> None:
        """一种帧的校验码：按原来的字节核对，再在内容有变化的帧上重算。

        参数: target (ProtectionTarget): 这种帧的位置；check (Checksum): 算法；stats (ProtectionStats): 计数；
            rows (np.ndarray): 有校验码字节（与bytes的末字节）的帧；original (np.ndarray): 原来的数据字节，用来核对原文件；
            final (np.ndarray): 改后（已定计数器）的数据字节，重算的校验码写在这里；
            lengths (np.ndarray): 各帧的数据字节数。
        返回: None。异常: 无。
        """
        import numpy as np
        if not rows.size:
            return
        byte = target.checksum_byte
        before = original[rows]
        stats.checked += int(rows.size)
        stats.mismatched += int((check.compute(before, lengths[rows], byte) != before[:, byte]).sum())
        # 内容有变化（改写或计数器）的帧才重算；比较全部64列即可（帧长以外两边都是原样）。
        changed = rows[(final[rows] != before).any(axis=1)]
        if changed.size:
            final[changed, byte] = check.compute(final[changed], lengths[changed], byte)
            stats.recalculated += int(changed.size)

    def records(self) -> list:
        """各项的记录（转换记录、运行清单与--json用）。

        参数: 无。
        返回: [{'protection': 第几项（从1起）, 'where', 'text', 'message', 'algorithm', 'frames': ProtectionStats.record(),
            'warning': 醒目提示或None}, ...]。异常: 无。
        """
        result = []
        for number, (item, stats) in enumerate(zip(self.items, self.stats)):
            warning = None
            # 原文件里不符的帧超过一半：多半是算法、字节或信号写错了（Q7），仍按所写算法校正。
            if stats.checked and stats.mismatched > stats.checked * WARN_SHARE:
                warning = (f'in the original file {stats.mismatched} of {stats.checked} frames of {item.message()} do not match '
                           f'checksum {item.check.algorithm}: the algorithm, the bytes or the counter and checksum signals in protection may be wrong')
            result.append({'protection': number + 1, 'where': item.where, 'text': item.text(number + 1), 'message': item.message(),
                           'algorithm': item.check.algorithm, 'frames': stats.record(), 'warning': warning})
        return result


def _plural(count: int, word: str) -> str:
    """数量加名词（1时单数）。参数: count (int): 数量；word (str): 单数名词。返回: 例如'1 frame'、'4 frames'。异常: 无。"""
    from .readable_text import count_text
    return f'{count_text(count)} {word}' + ('' if count == 1 else 's')


def protection_words(frames: dict) -> list:
    """一项的计数写成两句英文（运行摘要与转换命令的屏幕摘要用）。

    参数: frames (dict): ProtectionStats.record()的结果。
    返回: [写出时做了什么, 原文件的核对结果]，例如['checksum recalculated in 4 frames, counter renumbered in 0 frames, 1 frame skipped (too short)',
        'source file: 0 of 4 checksums do not match the algorithm, 0 counter gaps']。异常: 无。
    """
    done = (f"checksum recalculated in {_plural(frames['recalculated'], 'frame')}, "
            f"counter renumbered in {_plural(frames['renumbered'], 'frame')}")
    if frames['short']:
        done += f", {_plural(frames['short'], 'frame')} skipped (too short)"
    checked = (f"source file: {frames['mismatched']} of {_plural(frames['checked'], 'checksum')} do not match the algorithm, "
               f"{_plural(frames['gaps'], 'counter gap')}")
    return [done, checked]


def protection_rows(frames: dict) -> list:
    """一项的计数写成带标签的几行（转换记录用，与改写计数的写法相同）。

    参数: frames (dict): ProtectionStats.record()的结果。
    返回: [(标签, 文字), ...]：checksum、counter、too short（有跳过的帧时）、source file。异常: 无。
    """
    rows = [('checksum', f"recalculated in {_plural(frames['recalculated'], 'frame')}"),
            ('counter', f"renumbered in {_plural(frames['renumbered'], 'frame')}")]
    if frames['short']:
        rows.append(('too short', f"{_plural(frames['short'], 'frame')} skipped: shorter than the counter or checksum byte"))
    rows.append(('source file', f"{frames['mismatched']} of {_plural(frames['checked'], 'checksum')} do not match the algorithm, "
                                f"{_plural(frames['gaps'], 'counter gap')}"))
    return rows


def not_corrected_text(record: dict) -> 'str | None':
    """改写记录里“未校正”的一句（Q10）。参数: record (dict): FrameEditSet.records()的一项。
    返回: 英文，例如'not corrected (not in protection): VCU1 (0x2AE) on channel 1'；这条改写的报文都校正了时为None。异常: 无。"""
    missing = record.get('not_corrected')
    return 'not corrected (not in protection): ' + ', '.join(missing) if missing else None


def summary_lines(records: list) -> tuple:
    """各项写成摘要里的几行与醒目提示（运行摘要与转换命令的屏幕摘要共用）。

    参数: records (list): ProtectionSet.records()的结果。
    返回: (行列表, 提示列表)：每项一行说明、两行计数；提示为原文件里不符的帧超过一半的那些项。异常: 无。
    """
    lines, warnings = [], []
    for item in records:
        lines.append(item['text'])
        lines += ['  ' + text for text in protection_words(item['frames'])]
        if item['warning']:
            warnings.append(item['warning'])
    return lines, warnings


def read_protection(value: object, where: str, dbcs: 'DbcChannels', fix: 'bool | None', edits: tuple, written: bool) -> 'ProtectionSet | None':
    """核对outputs.can_frames里的fix_counter_checksum与protection，并编成ProtectionSet。

    参数:
        value (object): 配置里protection的值；没写时为None。
        where (str): can_frames在配置里的位置，例如'$.outputs.can_frames'。
        dbcs (DbcChannels): 来源里各通道的DBC（planning.frame_signals.load_dbc_channels的结果）。
        fix (bool | None): fix_counter_checksum的值（调用方已核对是true或false）；没写时为None。
        edits (tuple): 已核对的改写（EditRequest元组）；用来查是否改写了计数器、校验码本身，以及哪些改写的报文没写在protection里。
        written (bool): 配置里写没写protection这个键（写了null也算写了）。
    返回: 打开校正时为ProtectionSet；没打开时为None。
    异常: PlanValidationError为开关为true却没写protection、开关不是true却写了protection，以及read_protection_items、
        _edits_touch列出的情形。调用方已查过“没写edits却写了这两项”。
    """
    if fix is not True:
        if written:
            raise PlanValidationError(where + '.protection', 'protection is only used when fix_counter_checksum is true',
                                      hint='write fix_counter_checksum: true to correct counters and checksums, or delete protection')
        return None
    if not written:
        raise PlanValidationError(where + '.protection', 'fix_counter_checksum: true needs protection: the DBC does not say which messages '
                                  'have a counter and a checksum, or how the checksum is calculated', 'missing_field',
                                  hint='list each message, for example protection: [{frame_id: 0x2AE, counter: VCU_Counter, '
                                  'checksum: VCU_Checksum, algorithm: sum_xor_ff}]; or set fix_counter_checksum to false')
    items = read_protection_items(value, where + '.protection', dbcs)
    _edits_touch(edits, items)
    return ProtectionSet(items, _uncovered(edits, items))


def read_protection_items(value: object, where: str, dbcs: 'DbcChannels') -> tuple:
    """逐项核对protection，查出计数器、校验码的位置。

    参数: value (object): 配置里protection的值，应是至少一项的列表；where (str): protection在配置里的位置；dbcs (DbcChannels): 各通道的DBC。
    返回: ProtectionItem元组，按列出的先后。
    异常: PlanValidationError为不是非空列表、某项不是对象、缺键或有不认识的键、algorithm不认识、crc8缺参数或别的算法写了crc8的参数、
        参数写法不对、信号查不到（报文不在DBC里、信号不在报文里等，见planning.frame_signals.resolve_signal_field）、
        校验码不是单独占满一个字节的8位信号、计数器是浮点信号或位数、范围不对、两个信号在多路复用的分支里或位有交集、
        bytes写法不对、同一报文写了两项。
    """
    from ..planning.frame_signals import resolve_signal_field, frame_id_text
    if type(value) is not list or not value:
        raise PlanValidationError(where, 'must be a list with at least one message, for example '
                                  '[{frame_id: 0x2AE, counter: VCU_Counter, checksum: VCU_Checksum, algorithm: sum_xor_ff}]')
    items, seen = [], {}
    for index, raw in enumerate(value):
        path = f'{where}[{index}]'
        raw = object_at(raw, path, ('frame_id', 'counter', 'checksum', 'algorithm'), _ITEM_KEYS)
        check = _checksum(raw, path)
        # 两个信号的查法与改写的field相同：通道省略时指配了DBC、DBC里有这个报文的全部通道；两次查到的报文定义一一对应。
        found = {}
        for key in ('counter', 'checksum'):
            located = {'frame_id': raw['frame_id'], 'signal': raw[key], **({'channel': raw['channel']} if 'channel' in raw else {})}
            try:
                found[key] = resolve_signal_field(located, dbcs, path).targets
            except PlanValidationError as error:
                raise _moved(error, path, key) from error
        counters, checksums = found['counter'], found['checksum']
        targets = []
        for counter, checksum in zip(counters, checksums):
            target = _target(counter, checksum, check, dbcs, path)
            # 同一报文（通道、报文ID、帧类型）只能写一项：两项的算法可能不同，分不清按哪一项。
            identity = (counter.channel, counter.frame_id, counter.is_extended, counter.is_fd)
            if identity in seen:
                raise PlanValidationError(path + '.frame_id', f'{frame_id_text(counter.frame_id)} on channel {counter.channel} '
                                          f'is already listed in {seen[identity]}', hint='write each message once in protection')
            seen[identity] = path
            targets.append(target)
        items.append(ProtectionItem(path, str(raw['counter']), str(raw['checksum']), check, tuple(targets), counters[0].layout))
    return tuple(items)


def _moved(error: PlanValidationError, path: str, key: str) -> PlanValidationError:
    """把resolve_signal_field的报错位置换成protection这一项里的键。

    参数: error (PlanValidationError): 查信号时的报错（位置是path加.signal、.frame_id或.channel）；path (str): 这一项的位置；
        key (str): 查的是哪个信号，'counter'或'checksum'。
    返回: 新的PlanValidationError：.signal换成.counter或.checksum，其余位置不变；文字、代码与提示不变。异常: 无。
    """
    issue = error.diagnostics[0]
    place = path + '.' + key if issue.path == path + '.signal' else issue.path
    return PlanValidationError(place, issue.message, issue.code, hint=issue.hint)


def _checksum(raw: dict, path: str) -> Checksum:
    """核对algorithm、crc8的参数与bytes。

    参数: raw (dict): 这一项的原值（键已核对）；path (str): 这一项的位置。
    返回: Checksum。
    异常: PlanValidationError为algorithm不认识；crc8缺polynomial、init、xor_out之一；别的算法写了crc8的参数或reflect；
        参数不是0至255的整数（可写0x1D这样的文字）；reflect不是true或false；bytes不是[起, 止]两个0至63的整数或起大于止。
    """
    algorithm = raw['algorithm']
    if algorithm not in ALGORITHMS:
        raise PlanValidationError(path + '.algorithm', f'must be one of {", ".join(ALGORITHMS)}; got {algorithm!r}',
                                  hint='sum_xor_ff: bytes added, low 8 bits, XOR 0xFF; sum: bytes added, low 8 bits; xor: bytes XORed; '
                                  'crc8: an 8-bit CRC with polynomial, init and xor_out')
    params = {}
    if algorithm == 'crc8':
        for key in _CRC_KEYS:
            if key not in raw:
                raise PlanValidationError(f'{path}.{key}', f'algorithm crc8 needs {key}', 'missing_field',
                                          hint='for SAE J1850 write polynomial: 0x1D, init: 0xFF, xor_out: 0xFF; '
                                          'for AUTOSAR CRC8H2F write polynomial: 0x2F, init: 0xFF, xor_out: 0xFF')
            params[key] = _byte_value(raw[key], f'{path}.{key}')
        if 'reflect' in raw:
            if type(raw['reflect']) is not bool:
                raise PlanValidationError(path + '.reflect', 'must be true or false')
            params['reflect'] = raw['reflect']
    else:
        for key in (*_CRC_KEYS, 'reflect'):
            if key in raw:
                raise PlanValidationError(f'{path}.{key}', f'{key} is only used with algorithm crc8', hint=f'delete {key}')
    span = None
    if 'bytes' in raw:
        given = raw['bytes']
        if (type(given) is not list or len(given) != 2 or any(type(item) is not int for item in given)
                or not 0 <= given[0] <= given[1] <= 63):
            raise PlanValidationError(path + '.bytes', 'must be [first, last]: two byte numbers from 0 to 63, both included, first not after last',
                                      hint='for example bytes: [0, 6] for Byte0 to Byte6')
        span = (given[0], given[1])
    return Checksum(algorithm, span=span, **params)


def _byte_value(value: object, where: str) -> int:
    """读crc8的一个参数：0至255的整数，可写成整数或'0x1D'、'29'这样的文字。

    参数: value (object): 原值；where (str): 位置。返回: int。异常: PlanValidationError为写法不对或超出0至255。
    """
    import re
    if type(value) is str and re.fullmatch(r'0[xX][0-9a-fA-F]+|[0-9]+', value.strip()):
        value = int(value.strip(), 0) if value.strip().lower().startswith('0x') else int(value.strip())
    if type(value) is not int or not 0 <= value <= 255:
        raise PlanValidationError(where, 'must be a byte value from 0 to 255, for example 0x1D or 29')
    return value


def _target(counter: 'FrameTarget', checksum: 'FrameTarget', check: Checksum, dbcs: 'DbcChannels', where: str) -> ProtectionTarget:
    """由两个信号在一种帧上的位版式编出ProtectionTarget，并核对它们能否用于校正。

    参数: counter (FrameTarget): 计数器查到的帧目标；checksum (FrameTarget): 校验码在同一份报文定义里查到的帧目标；
        check (Checksum): 算法与bytes；dbcs (DbcChannels): 各通道的DBC（取报文长度）；where (str): 这一项的位置。
    返回: ProtectionTarget。
    异常: PlanValidationError为校验码不是单独占满一个字节的8位整数信号；计数器是浮点信号；两个信号在多路复用的分支里或本身是多路选择；
        两个信号的位有交集；计数器的DBC范围换不成整数码或下限大于上限；bytes含校验码所在的字节或超出报文长度。
    """
    from ..sources.bit_fields import BitField
    sum_layout, count_layout = checksum.layout, counter.layout
    # 校验码这一版只支持8位、单独占满一个字节（方案六.6）：Intel的起始位是字节的第0位，Motorola的起始位是字节的第7位。
    fills = sum_layout.length == 8 and (sum_layout.start_bit % 8 == (0 if sum_layout.byte_order == 'little_endian' else 7))
    if sum_layout.is_float or not fills:
        raise PlanValidationError(where + '.checksum', f'the checksum must be an 8-bit signal that fills one byte; {sum_layout.name} is '
                                  + sum_layout.place_text(), hint='this version corrects 8-bit checksums only; to edit this message, '
                                  'set fix_counter_checksum to false')
    for key, layout in (('counter', count_layout), ('checksum', sum_layout)):
        if layout.branch or layout.is_multiplexer:
            raise PlanValidationError(f'{where}.{key}', f'{layout.name} is in a multiplexed message branch or selects one; '
                                      'counters and checksums in multiplexed messages are not supported',
                                      hint='set fix_counter_checksum to false for this message, or remove it from protection')
    if count_layout.is_float:
        raise PlanValidationError(where + '.counter', f'the counter must be an integer signal; {count_layout.name} is a float signal')
    parts = BitField(count_layout.start_bit, count_layout.length, count_layout.byte_order).occupied()
    # 计数器的各位从低位到高位：Intel是字节先后、字节内从低位起；Motorola的第一个字节是最高的几位，倒过来就是从低位起。
    if count_layout.byte_order == 'little_endian':
        bits = tuple((byte, bit) for byte, low, high in parts for bit in range(low, high + 1))
    else:
        bits = tuple((byte, bit) for byte, low, high in parts for bit in range(high, low - 1, -1))[::-1]
    byte = sum_layout.start_bit // 8
    if any(place == byte for place, _ in bits):
        raise PlanValidationError(where + '.checksum', f'the counter {count_layout.name} and the checksum {sum_layout.name} share bits')
    low, high = _counter_range(count_layout, where + '.counter')
    length = _message_length(dbcs, counter)
    if check.span is not None:
        first, last = check.span
        if first <= byte <= last:
            raise PlanValidationError(where + '.bytes', f'the checksum is in byte {byte}, so bytes cannot include it',
                                      hint=f'for example bytes: [0, {byte - 1}]' if byte else 'start bytes after byte 0')
        if last >= length:
            raise PlanValidationError(where + '.bytes', f'{counter.message} has {length} bytes in the DBC (byte 0 to {length - 1})')
    return ProtectionTarget(counter, bits, bool(count_layout.signed), low, high, parts[-1][0] + 1, byte, length)


def _counter_range(layout: 'SignalLayout', where: str) -> tuple:
    """计数器循环的下限与上限（原始码）。

    参数: layout (SignalLayout): 计数器的位版式；where (str): counter的位置。
    返回: (下限, 上限)。
    异常: PlanValidationError为DBC的最小、最大值按系数与偏移换不成整数码，或换出的下限大于上限。
    取法: DBC给了范围时换成原始码；没给（或写[0|0]）时取位数能放下的全部码；超出位数能放下的码时以位数为准。
    """
    size = layout.length
    bottom, top = (-(1 << (size - 1)), (1 << (size - 1)) - 1) if layout.signed else (0, (1 << size) - 1)
    if layout.minimum is None or layout.maximum is None:
        return bottom, top
    factor, offset = Fraction(str(layout.factor)), Fraction(str(layout.offset))
    codes = [(Fraction(str(item)) - offset) / factor for item in (layout.minimum, layout.maximum)]
    if any(code.denominator != 1 for code in codes):
        raise PlanValidationError(where, f'the range of {layout.name} in the DBC ([{layout.minimum}|{layout.maximum}]) does not fall on whole codes, '
                                  'so the counter cannot step by 1')
    low, high = sorted(int(code) for code in codes)
    low, high = max(low, bottom), min(high, top)
    if low > high:
        raise PlanValidationError(where, f'the range of {layout.name} in the DBC ([{layout.minimum}|{layout.maximum}]) does not fit its {size} bits')
    return low, high


def _message_length(dbcs: 'DbcChannels', target: 'FrameTarget') -> int:
    """DBC里这份报文定义的字节数。参数: dbcs (DbcChannels): 各通道的DBC；target (FrameTarget): 帧目标。
    返回: int。异常: 无（报文一定在那份DBC里，查信号时已核对）。"""
    database = dbcs.get(target.channel).database
    return next(message.length for message in database.messages if message.frame_id == target.frame_id
                and message.name == target.message and message.is_extended_frame == target.is_extended)


def _edits_touch(edits: tuple, items: tuple) -> None:
    """打开校正时，改写不能改到计数器或校验码本身（Q8）。

    参数: edits (tuple): EditRequest元组；items (tuple): ProtectionItem元组。
    返回: None。异常: PlanValidationError为某条改写在同一种帧上与计数器或校验码的位有交集（位置指向那条改写）。
    """
    for request in edits:
        for target, edit in zip(request.field.targets, request.encoded):
            mask = edit.patches[64][0]
            for item in items:
                for place in item.targets:
                    frame = place.frame
                    if (frame.channel, frame.frame_id) != (target.channel, target.frame_id) or not _overlap(frame, target):
                        continue
                    if mask & place.counter_mask or mask & place.checksum_mask:
                        what = 'counter ' + item.counter if mask & place.counter_mask else 'checksum ' + item.checksum
                        raise PlanValidationError(request.where, f'this edit changes the bits of the {what} of {item.message()}, '
                                                  'which fix_counter_checksum sets by itself', hint='to write your own counter or checksum, '
                                                  'for example a wrong checksum on purpose, set fix_counter_checksum to false')


def _overlap(first: 'FrameTarget', second: 'FrameTarget') -> bool:
    """两个帧目标的帧类型是否可能是同一种帧。

    参数: first (FrameTarget): 一个帧目标；second (FrameTarget): 另一个帧目标（通道与ID已与first相同）。返回: bool。异常: 无。
    """
    return all(a is None or b is None or a == b for a, b in ((first.is_extended, second.is_extended), (first.is_fd, second.is_fd)))


def _uncovered(edits: tuple, items: tuple) -> tuple:
    """被改写、但没写在protection里的报文（Q10：不报错，摘要注明未校正）。

    参数: edits (tuple): EditRequest元组；items (tuple): ProtectionItem元组。
    返回: 英文说明的元组，按改写的先后、不重复，例如('VCU1 (0x2AE) on channel 1',)；位段改写的报文写'frames 0x7E8 on channel 1'。
    异常: 无。
    """
    from .frame_edit import _target_words
    covered = [place.frame for item in items for place in item.targets]
    result = []
    for request in edits:
        for target in request.field.targets:
            if any((frame.channel, frame.frame_id) == (target.channel, target.frame_id) and _overlap(frame, target) for frame in covered):
                continue
            # 说明的写法与改写记录里的相同（frame_edit._target_words），记录据此把“未校正”挂到各条改写上。
            text = _target_words(target)
            if text not in result:
                result.append(text)
    return tuple(result)
