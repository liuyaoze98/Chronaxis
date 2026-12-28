"""CAN FD测试用的合成文件（MF4-01/E1）：BLF对象按格式用struct逐个手写，ASC按行拼文字，都不经过被测代码。

2026-12-22 | [school] liuyaoze。SIZES为DLC编码对应的字节数；数据都由固定种子的随机数产生。
"""

import random
import struct
import zlib
from pathlib import Path

SIZES = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
IDS = (0x123, 0x200, 0x300, 0x7FF, 0x98FF1234, 0x80000055)  # 最高位为扩展帧标志，与BLF里的写法相同。
START = (2026, 3, 2, 10, 8, 15, 30, 250)  # BLF文件头的开始时刻：年、月、星期、日、时、分、秒、毫秒。


def blf_object(kind: int, stamp: int, body: bytes, version: int = 1) -> bytes:
    """一个BLF对象，含4字节对齐。参数: kind为对象类型；stamp为时间（纳秒整数）；body为对象头之后的内容；version为对象头版本（1或2）。返回: bytes。异常: 无。"""
    head = struct.pack('<LHHQ', 2, 0, 0, stamp) if version == 1 else struct.pack('<LBxHQ8x', 2, 0, 0, stamp)
    size = 16 + len(head) + len(body)
    return struct.pack('<4sHHLL', b'LOBJ', 16 + len(head), version, size, kind) + head + body + bytes(size % 4)


def classic(channel: int, identifier: int, data: bytes, *, tx: int = 0, remote: bool = False, dlc: 'int | None' = None) -> bytes:
    """经典帧（类型1、86）的内容。参数: channel从1起；identifier含扩展标志；data不足8字节时补0；tx为1表示发送；remote为远程帧；dlc省略时取数据字节数。
    返回: bytes。异常: 无。"""
    return struct.pack('<HBBL8s', channel, (0x80 if remote else 0) | tx, len(data) if dlc is None else dlc, identifier, data)


def fd_short(channel: int, identifier: int, code: int, data: bytes, *, tx: int = 0, marks: int = 1, valid: 'int | None' = None, junk: bytes = b'') -> bytes:
    """类型100的内容，数据固定占64字节。参数: marks为FD标志（1为CAN FD帧、2为BRS、4为ESI）；valid为写进去的数据字节数，省略时取实际字节数；
    junk为数据后面的残值；其余同classic，code为DLC编码。返回: bytes。异常: 无。"""
    return struct.pack('<HBBLLBBB5x64s', channel, tx, code, identifier, 0, 0, marks, len(data) if valid is None else valid, (data + junk)[:64])


def fd_long(channel: int, identifier: int, code: int, data: bytes, *, tx: int = 0, marks: int = 0x1000, valid: 'int | None' = None, extra: int = 0,
            tail: bytes = b'') -> bytes:
    """类型101的内容，数据占实际字节数。参数: marks为标志（0x1000为CAN FD帧、0x2000为BRS、0x4000为ESI、0x10为远程帧）；
    extra为附加数据的偏移；tail为数据后面的附加数据；其余同fd_short。返回: bytes。异常: 无。"""
    return (struct.pack('<BBBBLLLLLLLHBBL', channel, code, len(data) if valid is None else valid, 0, identifier, 0, marks, 0, 0, 0, 0, 0, tx, extra, 0)
            + data + tail)


def error_frame(channel: int, identifier: int = 0, code: int = 0, data: bytes = b'') -> bytes:
    """错误帧（类型73）的内容。参数: channel从1起；identifier、code、data为出错那一帧已知的内容。返回: bytes。异常: 无。"""
    return struct.pack('<HHLBBBxLLH2x8s', channel, 0, 0, 0, 0, code, 0, identifier, 0, data)


def write_blf(path: Path, objects: list, *, box: int = 8000, start: tuple = START) -> Path:
    """把对象切成若干压缩容器写成BLF。参数: path为文件；objects为各对象的字节；box为每个容器装的字节数（对象可以跨容器）；start为开始时刻。
    返回: path。异常: 写文件失败。"""
    stream = b''.join(objects)
    out = bytearray(144)
    for at in range(0, len(stream), box):
        piece = stream[at:at + box]
        blob = zlib.compress(piece)
        size = 32 + len(blob)
        out += struct.pack('<4sHHLL', b'LOBJ', 16, 1, size, 10) + struct.pack('<H6xL4x', 2, len(piece)) + blob + bytes(size % 4)
    out[:144] = struct.pack('<4sLBBBBBBBBQQLL8H8H', b'LOGG', 144, 5, 0, 0, 0, 2, 6, 8, 1, len(out), len(stream) + 144, len(objects), 0,
                            *start, *start).ljust(144, b'\0')
    path.write_bytes(bytes(out))
    return path


def mixed_objects(seed: int, count: int, *, irregular: bool = False) -> list:
    """各种帧混在一起的BLF对象。

    参数: seed为随机数种子；count为对象数；irregular为True时掺入写法不规整的CAN FD对象（字节数与DLC不符、数据不够、带远程标志、带附加数据、
        自己写的头长不对）与放在CAN FD对象里的经典帧、远程帧。返回: 各对象的字节列表，时间递增。异常: 无。
    """
    source, stamp, objects = random.Random(seed), 0, []
    for _ in range(count):
        stamp += source.choice((1000, 1001, 137000, 1000000, 999999))
        identifier, channel, tx, version = source.choice(IDS), source.choice((1, 1, 2)), int(source.random() < .3), 2 if source.random() < .1 else 1
        code, extra, pick = source.randrange(16), source.choice((0, 2, 4, 6)), source.random()
        data = source.randbytes(SIZES[code])
        if pick < .2:
            body, kind = classic(channel, identifier, source.randbytes(source.randrange(9)), tx=tx), source.choice((1, 86))
        elif pick < .25:
            body, kind = classic(channel, identifier, b'', tx=tx, remote=True, dlc=source.randrange(9)), 1
        elif pick < .3:
            body, kind = error_frame(channel, source.choice((0, 0x123)), source.choice((0, 8)), source.randbytes(8)), 73
        elif pick < .35:
            body, kind = b'marker' + source.randbytes(source.randrange(40)), 65
        elif pick < .6:
            body, kind = fd_short(channel, identifier, code, data, tx=tx, marks=1 | extra, junk=source.randbytes(64)), 100
        elif irregular and pick < .8:
            head = 32 if version == 1 else 40
            body, kind = source.choice((
                (fd_short(channel, identifier, 9, source.randbytes(10), tx=tx), 100), (fd_short(channel, identifier, 3, source.randbytes(3), tx=tx, marks=0), 100),
                (fd_long(channel, identifier, 13, source.randbytes(20), tx=tx, valid=32), 101), (fd_long(channel, identifier, 4, source.randbytes(4), tx=tx, marks=0), 101),
                (fd_long(channel, identifier, 10, source.randbytes(16), tx=tx, extra=head + 52, tail=b'xyz1'), 101),
                (fd_short(channel, identifier, 8, source.randbytes(8), tx=0x80 | tx), 100), (fd_long(channel, identifier, 4, source.randbytes(4), tx=tx, marks=0x1010), 101),
                (fd_short(channel, identifier, 6, source.randbytes(6), tx=0x80 | tx, marks=0), 100), (fd_long(channel, identifier, 5, source.randbytes(5), tx=tx, marks=0x10), 101),
                (fd_long(channel, identifier, 12, source.randbytes(24), tx=tx), -101)))
        else:
            body, kind = fd_long(channel, identifier, code, data, tx=tx, marks=0x1000 | extra << 12), 101
        item = blf_object(abs(kind), stamp, body, version)
        # 类型写成负数的那一种：对象里自己写的头长多8个字节。
        objects.append(item if kind > 0 else item[:4] + struct.pack('<H', int.from_bytes(item[4:6], 'little') + 8) + item[6:])
    return objects


ASC_HEAD = ['date Tue Mar 10 08:15:30.250 am 2026', 'base hex  timestamps absolute', 'internal events logged']


def asc_lines(seed: int, count: int, *, damaged: float = 0.0) -> list:
    """各种写法的ASC数据行：CAN FD帧（带或不带名称、8个附加字段，大小写不一）与经典帧混在一起，时间递增。

    参数: seed为随机数种子；count为行数；damaged为改坏一个字符的行所占的比例。返回: 文字列表，不带行尾。异常: 无。
    """
    source, lines = random.Random(seed), []
    for index in range(count):
        extended = source.random() < .4
        name = f'{source.choice(IDS[:4]) if not extended else source.choice((0x18FF1234, 0x55)):{source.choice(("x", "X", "03x"))}}' + (source.choice('xX') if extended else '')
        stamp = f'{index * .001 + source.random() * .0009:.{source.choice((4, 6, 9))}f}'
        way, code = source.choice(('Rx', 'Tx', 'rx', 'TX')), source.randrange(16)
        if source.random() < .7:
            data = source.randbytes(SIZES[code]).hex(' ')
            label = source.choice(('', '', 'A ', 'Status_1 ', '01 ', 'Engine::Data '))
            tail = source.choice(('', '   120000  130   303000 e0006659 46500250 4b140250 20011736 2001040D'))
            line = (f'  {stamp} CANFD   {source.choice((1, 2, 11))} {way}   {name}  {label}{source.choice("01")} {source.choice("01")} '
                    f'{code:{source.choice("xX")}} {SIZES[code]:2d} {data.upper() if source.random() < .3 else data}{tail}')
        else:
            line = f'  {stamp} {source.choice((1, 2, 11))}  {name}   {way}   d {code:x} {source.randbytes(min(code, 8)).hex(" ")}'
        if source.random() < damaged:
            at, mode = source.randrange(len(line)), source.random()
            line = line[:at] + ('' if mode < .2 else source.choice(' \t0x9gZ')) + line[at + int(mode < .6):]
        lines.append(line)
    return lines
