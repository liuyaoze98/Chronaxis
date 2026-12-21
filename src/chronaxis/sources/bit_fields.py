"""位段信号（BIT-SIGNAL-01）：不查DBC，直接按字节和位从CAN报文取值。

2026-12-17 | [school] liuyaoze。用户确认的决定见Docs/Decisions/BIT-SIGNAL-01.md。

输入: 配置里信号定位的bits对象——位置用“按字节”（byte、byte_count）或“按位”（start_bit、bit_count）二选一，
    加字节序byte_order、符号signed、换算factor与offset，可选only_if（只有指定字节等于给定值的帧才带这个信号）。
输出: BitField——冻结的位段参数。它的name是一段规范文字，放在CAN定位模型的signal里随定位键传递；
    任何进程拿到这段文字都能用parse还原出同一个BitField，不需要DBC，也不改进程间的传输格式。
流程:
    1. from_config把两种位置写法统一成DBC文件的写法（起始位、位数、字节序），并做全部校验。
       字节和位都从0数；位号＝字节序号×8＋字节内的位号，字节内最低位是0。
       little_endian的起始位是最低位，big_endian的起始位是最高位（与DBC文件相同）。
    2. name按DBC的SG_记法写成“bits:起始位|位数@字节序 符号(factor,offset)”，字节序1为little_endian、0为big_endian，
       符号+为无符号、-为有符号；有only_if时再接“?字节=值&字节=值”。DBC信号名是C标识符，不含冒号，
       所以这个前缀不会与真实信号名相撞。
    3. decoder由这些参数造一条cantools单信号报文定义；解码时调用与DBC信号相同的message.decode，
       取位、符号扩展、“原始值×factor＋offset”的算法与结果类型都与DBC写法相同。
       每个位段各自一条定义：cantools不能解码同一条定义里相互重叠的信号，分开后位段之间可以重叠。
    4. 信号上声明了period时，周期（纳秒）随定义文字一起传，写在末尾的“~纳秒数”里。它相当于DBC报文定义里的
       GenMsgCycleTime：计算间隔选“按报文周期”时，读取器从这里取周期，与DBC信号从DBC取周期是同一个位置。
       周期不影响取位与换算。
约束: 只做1～64位的整数位段；IEEE浮点位段、多帧拼包不在本模块。本模块不读文件；cantools在造定义时才导入。
"""

from dataclasses import dataclass
from math import isfinite
import re

PREFIX = 'bits:'  # 位段信号在定位模型signal里的前缀；DBC信号名不可能以它开头。
MAX_FRAME_BYTES = 64  # CAN FD一帧最多64个字节；经典CAN为8个，帧不够长时这一帧不带该信号。
BYTE_ORDERS = ('little_endian', 'big_endian')
_KEYS = ('byte', 'byte_count', 'start_bit', 'bit_count', 'byte_order', 'signed', 'factor', 'offset', 'only_if')
_UNSIGNED = r'(?:0|[1-9][0-9]*)'
_NAME = re.compile(r'bits:(' + _UNSIGNED + r')\|([1-9][0-9]*)@([01])([+-])\(([^,()?&=]+),([^,()?&=]+)\)'
                   r'(?:\?(' + _UNSIGNED + '=' + _UNSIGNED + '(?:&' + _UNSIGNED + '=' + _UNSIGNED + ')*))?'
                   r'(?:~([1-9][0-9]*))?')
_INTEGER = re.compile('-?' + _UNSIGNED)


class BitFieldError(ValueError):
    """bits的写法不合法。

    key为bits对象里出错的键（空字符串表示整个对象），供调用方拼出配置位置；hint为可选的修改提示。
    """

    def __init__(self, key: str, message: str, hint: str | None = None):
        """保存出错的键、说明与提示。参数: key为bits里的键或空字符串；message为英文说明；hint为英文修改提示或None。
        返回: None。异常: 无。"""
        super().__init__(message)
        self.key, self.hint = key, hint


def is_bit_field(name: object) -> bool:
    """判断定位模型里的signal文字是不是位段信号。参数: name为任意对象。返回: 以位段前缀开头的str为True。异常: 无。"""
    return type(name) is str and name.startswith(PREFIX)


def _number_text(value: int | float) -> str:
    """把factor或offset写成规范文字。参数: value为int或float。返回: 整数写十进制，小数写Python的最短往返写法。异常: 无。"""
    # int与float分开写：cantools在factor、offset都是整数时返回整数，否则返回小数，类型必须随文字原样还原。
    return str(value) if type(value) is int else repr(value)


def _parse_number(text: str) -> int | float:
    """从规范文字还原factor或offset。参数: text为_number_text写出的文字。返回: int或float。
    异常: ValueError为不是数字、不是有限值或不是规范写法。"""
    if _INTEGER.fullmatch(text):
        return int(text)
    value = float(text)
    if not isfinite(value) or repr(value) != text:
        raise ValueError('not a canonical number: ' + text)
    return value


def _integer(raw: dict, key: str, low: int, high: int, default: int | None = None) -> int:
    """读bits里的一个整数键并核范围。

    参数: raw为bits对象；key为键名；low为允许的最小值；high为允许的最大值（两端都含）；default为省略时的取值，None表示必填。
    返回: int。异常: BitFieldError为缺少、类型不对或超出范围。布尔值不当作整数。
    """
    if key not in raw:
        if default is None:
            raise BitFieldError(key, f'bits needs {key}')
        return default
    value = raw[key]
    if type(value) is not int or not low <= value <= high:
        raise BitFieldError(key, f'{key} must be a whole number from {low} to {high}')
    return value


def _number(raw: dict, key: str, default: int) -> int | float:
    """读factor或offset。参数: raw为bits对象；key为键名；default为省略时的取值。
    返回: int或float，保留配置里写的类型。异常: BitFieldError为不是有限的数。"""
    value = raw.get(key, default)
    if type(value) not in (int, float) or (type(value) is float and not isfinite(value)):
        raise BitFieldError(key, f'{key} must be a number')
    return value


def _only_if(value: object) -> tuple:
    """读only_if。参数: value为配置里的对象，键是字节序号（整数或十进制文字），值是0～255的整数。
    返回: 按字节序号排好的((字节, 值), ...)。异常: BitFieldError为形状、序号或取值不合法，或同一字节写了两次。"""
    if type(value) is not dict or not value:
        raise BitFieldError('only_if', "only_if must be an object that maps byte numbers to values, for example {'1': 0x62, '2': 0xF1}")
    pairs = {}
    for key, expected in value.items():
        # JSON的键只能是文字，YAML里可以直接写整数；两种都接受，但不接受布尔值或其他写法。
        index = int(key) if type(key) is str and re.fullmatch(_UNSIGNED, key) else key
        if type(index) is not int or not 0 <= index < MAX_FRAME_BYTES:
            raise BitFieldError('only_if', f'only_if byte numbers must be whole numbers from 0 to {MAX_FRAME_BYTES - 1}; got {key!r}')
        if type(expected) is not int or not 0 <= expected <= 255:
            raise BitFieldError('only_if', f'the value for byte {index} in only_if must be a whole number from 0 to 255 (0x00 to 0xFF)')
        if index in pairs:
            raise BitFieldError('only_if', f'byte {index} is written twice in only_if')
        pairs[index] = expected
    return tuple(sorted(pairs.items()))


@dataclass(frozen=True)
class BitField:
    """一个位段的全部参数，写法与DBC文件一致；冻结、可比较、可作字典键。

    不变量: 位数1～64；位段落在64个字节之内；factor不为0；factor、offset是有限的int或float；
    only_if按字节序号升序且不重复。构造时逐项核对，所以parse还原出的对象同样可信。
    factor、offset写成整数值的小数（如2.0）时按整数（2）记：cantools对这两种写法的处理本来就相同
    （都给出整数结果），统一后同一位段只有一种规范文字，推导出的数据类型也与实际解码结果一致。
    """

    start_bit: int  # 起始位：little_endian为最低位，big_endian为最高位；位号＝字节序号×8＋字节内位号。
    bit_count: int  # 位数，1～64。
    byte_order: str  # 'little_endian'（低字节在前，Intel）或'big_endian'（高字节在前，Motorola）。
    signed: bool = False  # 原始值是否按有符号数（补码）解释。
    factor: int | float = 1  # 换算的倍率：物理值＝原始值×factor＋offset；与offset都是整数时结果为整数，否则为小数。
    offset: int | float = 0  # 换算的加数，在乘以factor之后加上。
    only_if: tuple = ()  # ((字节序号, 值), ...)：这些字节都等于给定值的帧才带这个信号；空表示每帧都带。
    period_ns: int | None = None  # 信号声明的周期（纳秒）；None表示没有声明。只供“按报文周期”的间隔使用。

    def __post_init__(self):
        """核对全部不变量。参数: 无。返回: None。异常: BitFieldError指出不合法的键。"""
        if type(self.start_bit) is not int or not 0 <= self.start_bit < MAX_FRAME_BYTES * 8:
            raise BitFieldError('start_bit', f'start_bit must be a whole number from 0 to {MAX_FRAME_BYTES * 8 - 1}')
        if type(self.bit_count) is not int or not 1 <= self.bit_count <= 64:
            raise BitFieldError('bit_count', 'bit_count must be a whole number from 1 to 64')
        if self.byte_order not in BYTE_ORDERS:
            raise BitFieldError('byte_order', 'byte_order must be big_endian (high byte first, Motorola) or little_endian (low byte first, Intel)')
        if type(self.signed) is not bool:
            raise BitFieldError('signed', 'signed must be true or false')
        for key in ('factor', 'offset'):
            value = getattr(self, key)
            if type(value) not in (int, float) or (type(value) is float and not isfinite(value)):
                raise BitFieldError(key, f'{key} must be a number')
            # 整数值的小数按整数记；冻结对象在构造期间用object.__setattr__改写自己的字段。
            if type(value) is float and value.is_integer():
                object.__setattr__(self, key, int(value))
        if self.factor == 0:
            raise BitFieldError('factor', 'factor cannot be 0: every raw value would give the same result')
        if (type(self.only_if) is not tuple or list(self.only_if) != sorted(set(self.only_if))
                or len({index for index, _ in self.only_if}) != len(self.only_if)
                or any(type(index) is not int or type(value) is not int or not 0 <= index < MAX_FRAME_BYTES
                       or not 0 <= value <= 255 for index, value in self.only_if)):
            raise BitFieldError('only_if', 'only_if must map byte numbers (0 to 63) to values (0 to 255), each byte once')
        if self.period_ns is not None and (type(self.period_ns) is not int or not 0 < self.period_ns < 2 ** 63):
            raise BitFieldError('period', 'the period must be a positive whole number of nanoseconds')
        if self.needed_bytes > MAX_FRAME_BYTES:
            raise BitFieldError('start_bit', f'the bits reach past byte {MAX_FRAME_BYTES - 1}, the last byte a CAN FD frame can have')

    @classmethod
    def from_config(cls, raw: object) -> 'BitField':
        """由配置里的bits对象得到位段参数，两种位置写法统一成起始位与位数。

        参数: raw为配置里bits的值。
        返回: BitField。
        异常: BitFieldError为不是对象、有不认识的键、两种位置写法同时出现或都没写、缺少必填键、取值不合法。
        规则: 按字节写时byte_count省略为1；只占1个字节时不需要byte_order（写了也不影响结果）；
            多于1个字节或按位写时必须写byte_order，不设默认值，避免漏写时按错的顺序解。
        """
        if type(raw) is not dict:
            raise BitFieldError('', 'bits must be an object, for example {byte: 4, byte_count: 2, byte_order: big_endian}')
        unknown = sorted(str(key) for key in set(raw) - set(_KEYS))
        if unknown:
            raise BitFieldError(unknown[0], 'unknown key in bits: ' + ', '.join(unknown), 'the keys are ' + ', '.join(_KEYS))
        by_byte, by_bit = 'byte' in raw, 'start_bit' in raw
        if by_byte and by_bit:
            raise BitFieldError('start_bit', 'write the position one way only: byte (with byte_count) or start_bit with bit_count')
        if not by_byte and not by_bit:
            raise BitFieldError('', 'bits needs a position: byte (with byte_count) for whole bytes, or start_bit with bit_count')
        if by_byte:
            if 'bit_count' in raw:
                raise BitFieldError('bit_count', 'bit_count goes with start_bit; with byte, write byte_count')
            first = _integer(raw, 'byte', 0, MAX_FRAME_BYTES - 1)
            count = _integer(raw, 'byte_count', 1, 8, 1)
            if first + count > MAX_FRAME_BYTES:
                raise BitFieldError('byte', f'the bytes reach past byte {MAX_FRAME_BYTES - 1}, the last byte a CAN FD frame can have')
            if count > 1 and 'byte_order' not in raw:
                raise BitFieldError('byte_order', 'a value of more than one byte needs byte_order',
                                    'write big_endian when the high byte comes first (Motorola), little_endian when the low byte comes first (Intel)')
            order = raw.get('byte_order', 'little_endian')
            if order not in BYTE_ORDERS:
                raise BitFieldError('byte_order', 'byte_order must be big_endian (high byte first, Motorola) or little_endian (low byte first, Intel)')
            # 只占一个字节时两种字节序取到的是同一段位，统一按little_endian记，同一段位只有一种规范文字。
            if count == 1:
                order = 'little_endian'
            # big_endian的起始位是最高位：首字节的第7位。
            start, bits = first * 8 + (7 if order == 'big_endian' else 0), count * 8
        else:
            if 'byte_count' in raw:
                raise BitFieldError('byte_count', 'byte_count goes with byte; with start_bit, write bit_count')
            start = _integer(raw, 'start_bit', 0, MAX_FRAME_BYTES * 8 - 1)
            bits = _integer(raw, 'bit_count', 1, 64)
            if 'byte_order' not in raw:
                raise BitFieldError('byte_order', 'start_bit needs byte_order, because the start bit means different things in the two orders',
                                    'big_endian (Motorola): start_bit is the highest bit; little_endian (Intel): start_bit is the lowest bit; same as in a DBC file')
            order = raw['byte_order']
        signed = raw.get('signed', False)
        only_if = _only_if(raw['only_if']) if 'only_if' in raw else ()
        return cls(start, bits, order, signed, _number(raw, 'factor', 1), _number(raw, 'offset', 0), only_if)

    @classmethod
    def parse(cls, name: str) -> 'BitField':
        """从定位模型里的signal文字还原位段参数。

        参数: name为BitField.name写出的规范文字。
        返回: 与写出它的对象相等的BitField。
        异常: ValueError为不是位段文字、参数不合法，或不是规范写法（同一位段只接受一种文字，保证定位键唯一）。
        """
        match = _NAME.fullmatch(name) if type(name) is str else None
        if match is None:
            raise ValueError('not a bit-field location: ' + repr(name))
        start, count, order, sign, factor, offset, conditions, period = match.groups()
        only_if = tuple(tuple(int(part) for part in item.split('=')) for item in conditions.split('&')) if conditions else ()
        field = cls(int(start), int(count), 'little_endian' if order == '1' else 'big_endian', sign == '-',
                    _parse_number(factor), _parse_number(offset), only_if, None if period is None else int(period))
        if field.name != name:
            raise ValueError('not a canonical bit-field location: ' + repr(name))
        return field

    @property
    def name(self) -> str:
        """规范文字，放进定位模型的signal。参数: 无。
        返回: 例如'bits:39|16@0+(0.1,-40)?1=98&2=241&3=144'；声明了周期时末尾另有'~纳秒数'，如'bits:8|8@1+(1,0)~100000000'。
        异常: 无。"""
        text = (f'{PREFIX}{self.start_bit}|{self.bit_count}@{1 if self.byte_order == "little_endian" else 0}'
                f'{"-" if self.signed else "+"}({_number_text(self.factor)},{_number_text(self.offset)})')
        if self.only_if:
            text += '?' + '&'.join(f'{index}={value}' for index, value in self.only_if)
        if self.period_ns is not None:
            text += f'~{self.period_ns}'
        return text

    def occupied(self) -> tuple:
        """列出位段占用的每个字节及其中的位。

        参数: 无。
        返回: ((字节序号, 最低位, 最高位), ...)，按报文里的字节先后；位号是字节内的0～7。
        异常: 无。
        little_endian：位号连续，从起始位往高位数。big_endian：从起始位（最高位）往同一字节的低位数，
        用完后接下一个字节的第7位（DBC文件的锯齿编号）。
        """
        result = []
        if self.byte_order == 'little_endian':
            last = self.start_bit + self.bit_count - 1
            for index in range(self.start_bit // 8, last // 8 + 1):
                result.append((index, max(self.start_bit, index * 8) - index * 8, min(last, index * 8 + 7) - index * 8))
            return tuple(result)
        index, high = divmod(self.start_bit, 8)
        remaining = self.bit_count
        while remaining:
            used = min(remaining, high + 1)
            result.append((index, high - used + 1, high))
            remaining -= used
            index, high = index + 1, 7
        return tuple(result)

    @property
    def needed_bytes(self) -> int:
        """取到这个位段至少需要报文有几个字节。参数: 无。返回: 最后一个占用字节的序号加1。异常: 无。"""
        return self.occupied()[-1][0] + 1

    def matches(self, data: bytes) -> bool:
        """判断一帧的数据是否符合only_if。参数: data为这一帧的数据字节。
        返回: 没有only_if时为True；有时要求每个指定字节都存在且等于给定值。异常: 无。"""
        return all(index < len(data) and data[index] == value for index, value in self.only_if)

    def signal(self, unit: str | None = None) -> 'cantools.database.can.Signal':
        """造一个与DBC信号同类型的cantools信号定义，名字就是规范文字。

        参数: unit为可选的单位文字，只供需要读取单位的调用方使用，不影响解码。
        返回: cantools的Signal。
        异常: 缺少cantools时为CANDependencyError；cantools构造错误原样传出。
        """
        from ..can_dependencies import import_can_dependency
        import_can_dependency('cantools')
        from cantools.database.can import Signal
        from cantools.database.conversion import BaseConversion
        return Signal(self.name, self.start_bit, self.bit_count, byte_order=self.byte_order, is_signed=self.signed,
                      conversion=BaseConversion.factory(scale=self.factor, offset=self.offset), unit=unit)

    def decoder(self) -> 'cantools.database.can.Message':
        """造一条只含这个位段的cantools报文定义，用来解码。

        参数: 无。
        返回: cantools的Message，长度为needed_bytes；对它调用decode(data, decode_choices=False, allow_truncated=True)，
            结果字典里以规范文字为键。数据比needed_bytes长时只用前面的字节；短时结果里没有这个键。
        异常: 缺少cantools时为CANDependencyError；cantools构造错误原样传出。
        报文ID固定写0：这条定义只用来取位，哪一帧该用它由定位模型的通道、报文ID和帧型决定，不看这里的ID。
        """
        # 先造信号：缺少cantools时由signal()报出带安装提示的错误，而不是这里的ImportError。
        signal = self.signal()
        from cantools.database.can import Message
        return Message(0, 'bits', self.needed_bytes, [signal])

    def layout_text(self) -> str:
        """写一行给人核对用的版式说明。

        参数: 无。
        返回: 英文文字，例如'bytes 4-5, big_endian, unsigned, value = raw * 0.1 - 40; only frames with byte 1 = 0x62'。
        异常: 无。
        整字节的位段只写字节；不满一个字节的部分写出字节内的位号。只在一个字节里的位段不写字节序。
        """
        parts = self.occupied()
        if all(low == 0 and high == 7 for _, low, high in parts):
            place = f'byte {parts[0][0]}' if len(parts) == 1 else f'bytes {parts[0][0]}-{parts[-1][0]}'
        else:
            place = ', '.join(f'byte {index}' + ('' if (low, high) == (0, 7) else f' bit {low}' if low == high else f' bits {low}-{high}')
                              for index, low, high in parts)
        text = place + (f', {self.byte_order}' if len(parts) > 1 else '') + (', signed' if self.signed else ', unsigned')
        value = 'raw' if self.factor == 1 else f'raw * {_number_text(self.factor)}'
        if self.offset:
            value += f' {"-" if self.offset < 0 else "+"} {_number_text(abs(self.offset))}'
        text += ', value = ' + value
        if self.only_if:
            text += '; only frames with ' + ', '.join(f'byte {index} = 0x{value:02X}' for index, value in self.only_if)
        return text
