"""改写的值写成原始码（CAN-TOOLS-04/B4，BL-23）：values: raw，十六进制与二进制文字，以及取值表文字本身像数时的两种读法。

2026-12-22 | [school] liuyaoze。方案见Docs/Plans/CAN-TOOLS-04.md第十五节第41小节，决定见Docs/Decisions/CAN-TOOLS-04.md第61、76至78项。

要解决的问题: 值本来就是原始码时（解码导出values: raw的表，或照协议里的十六进制写），不必先按系数、偏移换成物理值再写；DBC没登记的码、超出DBC范围的码也能照写。
输入: 一条改写的values（physical或raw），value、points或取值文件格子里的文字，目标位置的位版式。
输出: 换成原始码以后的位版式、取值表与定值，后面的编码、取值与计数照旧。
处理步骤:
    1. read_values核对values；为raw时as_codes把位版式换成系数1、偏移0、没有单位、没有取值表、没有DBC范围的样子，于是“物理值”就是码；
    2. code_value、code_points把'0x…'、'0b…'按位的样子读成码（有符号的位置上最高位是1的就是负数码），放在数该在的地方；不能写码的地方报错并说明改法；
    3. 文字既是取值表里的、又能读成码或数时，两种读法得到的码相同才写，不同就报错（决定第61项），不悄悄取其中一种。
约束: 只看配置与DBC定义，不读报文文件；IEEE浮点信号的“原始码”就是浮点数本身，不能写成十六进制文字；字节串位置不经过这里。
"""

from dataclasses import replace
from fractions import Fraction
import re

from ..planning.checks import PlanValidationError
from .frame_edit import _shown_name

VALUES = ('physical', 'raw')  # values可写的值，第一个是省略时的值。
_CODE = re.compile(r'0[xX][0-9a-fA-F]+|0[bB][01]+')  # 十六进制、二进制文字。
_NUMBER = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d{1,4})?', re.ASCII)  # 十进制数，写法与取值文件的格子相同。
KEEP_CODES = 'export the table again with values: raw'  # 两种读法的报错里，保持原始码的改法。


def read_values(item: dict, path: str) -> bool:
    """核对一条改写的values。

    参数: item (dict): 这一条改写（键已核对过）；path (str): 它在配置里的位置。返回: 写了raw时为True。
    异常: PlanValidationError为不认识的值；choices是解码导出才有的写法，单独说明。
    """
    value = item.get('values', VALUES[0])
    if type(value) is str and value in VALUES:
        return value == 'raw'
    if value == 'choices':
        raise PlanValidationError(path + '.values', 'values is physical or raw here; choices is only for tables written by chronaxis can decode', 'invalid_choice',
                                  hint='delete values: without it, texts from the value table can already be written')
    raise PlanValidationError(path + '.values', f'{value!r} is not a kind of value; it must be physical or raw', 'invalid_choice',
                              hint='write values: raw when the numbers of this edit are raw codes; leave it out when they are physical values')


def as_codes(layout: 'SignalLayout') -> 'SignalLayout':
    """把位版式换成“值就是原始码”的样子。

    参数: layout (SignalLayout): 位版式。返回: 新的位版式，physical为原来的；字节串位置没有码，原样返回。异常: 无。
    """
    if layout.is_bytes:
        return layout
    return replace(layout, factor=1, offset=0, minimum=None, maximum=None, choices=(), unit=None, table=(), physical=layout)


def codes_field(field: 'SignalField') -> 'SignalField':
    """把一个位置的各种帧都换成“值就是原始码”。参数: field (SignalField): 要改的位置。返回: 新的SignalField。异常: 无。"""
    return replace(field, targets=tuple(replace(target, layout=as_codes(target.layout)) for target in field.targets))


def is_code_text(value: object) -> bool:
    """是不是十六进制或二进制文字。参数: value (object): 配置里的值，或取值文件的一格。返回: bool，例如'0x1068'、'0B101'为True。异常: 无。"""
    return type(value) is str and _CODE.fullmatch(value.strip()) is not None


def takes_codes(layout: 'SignalLayout') -> bool:
    """这个位置写的数是不是原始码，因而能写十六进制、二进制文字。

    参数: layout (SignalLayout): 位版式。返回: 写了values: raw，或按位定位而没配系数、偏移的位置为True；浮点信号、字节串为False。异常: 无。
    """
    if layout.is_float or layout.is_bytes:
        return False
    return layout.physical is not None or layout.bits is not None and layout.factor == 1 and layout.offset == 0


def code_of(layout: 'SignalLayout', text: str, where: str) -> int:
    """按位的样子读一段十六进制、二进制文字。

    参数: layout (SignalLayout): 整数位置的位版式；text (str): 文字（is_code_text为True）；where (str): 它在配置里的位置。
    返回: 原始码；有符号的位置上最高位是1时为负数，例如16位有符号的'0xFF38'是-200。异常: PlanValidationError为位数不够放。
    """
    digits = text.strip()
    pattern = int(digits[2:], 16 if digits[1] in 'xX' else 2)
    if pattern >> layout.length:
        raise PlanValidationError(where, f'{digits} does not fit in the {layout.length} bits of {_shown_name(layout)} (codes 0x0 to 0x{(1 << layout.length) - 1:X})',
                                  hint='correct the code')
    return pattern - (1 << layout.length) if layout.signed and pattern >> layout.length - 1 else pattern


def no_code(layout: 'SignalLayout', text: str) -> tuple:
    """一段十六进制、二进制文字不能写在这个位置的原因。参数: layout (SignalLayout): 位版式；text (str): 文字。返回: (说明, 改法)，英文。异常: 无。"""
    name = _shown_name(layout)
    if layout.is_float:
        return f'{text!r} is a code, but {name} is a float{layout.length} signal, whose raw value is the number itself', 'write the number, for example 1.5'
    return (f'{text!r} is a code, but the values of this edit are physical values of {name}',
            'write values: raw in this edit to write codes, or write the physical value as a number')


def raw_text(layout: 'SignalLayout', text: str, marked: bool = False) -> tuple:
    """写了values: raw而值是文字时的说明；表头带raw标记的列里写了文字时也由这里说明。

    参数: layout (SignalLayout): as_codes的结果；text (str): 配置里的值，或取值文件的一格；marked (bool): True为由表头的raw标记知道是原始码（CAN-TOOLS-04/F1），
        这时改写里没有values可删，改法不同。
    返回: (说明, 改法)，英文；文字在原来的取值表里时，改法写出它的码。异常: 无。
    """
    codes = [code for code, label in layout.physical.choices if label.strip() == text.strip()]
    what = f'write its code ({codes[0]})' if len(codes) == 1 else 'write the code'
    if marked:
        return (f'{text!r} is a text, but the header of this column ends in raw, so every value in it is a raw code',
                f'{what}, or export the table again without values: raw to write texts and physical values')
    return f'{text!r} is a text, but with values: raw every value is a raw code', f'{what}, or delete values: raw to write texts and physical values'


def equal_texts(layout: 'SignalLayout', text: str) -> list:
    """取值表里与一段文字是同一个数的文字，例如'1'与取值表里的'1.0'（表格软件存一遍就会这样）。

    参数: layout (SignalLayout): 位版式；text (str): 文字。返回: [(码, 取值表里的文字), ...]；text不能读成数时为空列表。异常: 无。
    """
    if not _NUMBER.fullmatch(text.strip()):
        return []
    number = Fraction(text.strip())
    return [(code, label) for code, label in layout.choices if _NUMBER.fullmatch(label.strip()) and Fraction(label.strip()) == number]


def _read(layout: 'SignalLayout', text: str, apply: str, where: str) -> 'int | str':
    """配置里的一段文字怎样写：换成码，或照取值表的文字写。

    参数: layout (SignalLayout): 位版式（不是字节串）；text (str): value或一个点的文字；apply (str): 'set'、'add'或'multiply'；where (str): 它在配置里的位置。
    返回: 原始码（整数），或文字——是取值表里的，或认不出、留给后面报错的。
    异常: PlanValidationError为不能写码的位置写了码、位数不够放、乘数写成码、写了values: raw却写文字，或两种读法的码不同。
    """
    listed = list(dict.fromkeys(code for code, label in layout.choices if label == text))
    if is_code_text(text):
        if not takes_codes(layout):
            if listed:
                return text  # 取值表里就有这段文字。
            message, hint = no_code(layout, text)
            raise PlanValidationError(where, message, hint=hint)
        if apply == 'multiply':
            raise PlanValidationError(where, f'{text!r} is a code, but with apply: multiply the value is a factor', hint='write the factor as a number, for example 1.1')
        code = code_of(layout, text, where)
        if listed and listed != [code]:
            raise PlanValidationError(where, f'{text!r} can be read two ways: as a code it is {code}, as a text from choices it is code {listed[0]}',
                                      hint=f'write the code as a number, or give code {listed[0]} another text in choices')
        return code
    if layout.physical is not None:
        message, hint = raw_text(layout, text)
        raise PlanValidationError(where, message, hint=hint)
    same = [] if listed else equal_texts(layout, text)
    if not same:
        return text
    exact = (Fraction(text.strip()) - Fraction(str(layout.offset))) / Fraction(str(layout.factor))
    code, label = same[0]
    if len({item for item, _ in same}) > 1 or exact != code:
        raise PlanValidationError(where, f'{text!r} can be read two ways: as a number it is code {round(exact)}, as the text {label!r} from the value table it is code {code}',
                                  hint=f'write the number without quotes, write the text exactly as {label!r}, or write codes with values: raw')
    return label


def code_value(layout: 'SignalLayout', value: object, apply: str, path: str) -> object:
    """定值里的十六进制、二进制文字换成码；数与取值表文字原样返回。

    参数: layout (SignalLayout): 位版式；value (object): 配置里value的值，没写时为None；apply (str): 'set'、'add'或'multiply'；path (str): 这一条改写在配置里的位置。
    返回: 整数码，或原来的值。异常: PlanValidationError见_read，报在value。
    """
    return value if type(value) is not str or layout.is_bytes else _read(layout, value, apply, path + '.value')


def code_points(layout: 'SignalLayout', points: 'ValuePoints | None', apply: str) -> 'ValuePoints | None':
    """取值表里的十六进制、二进制文字换成码，放在数该在的地方；其余文字留着。

    参数: layout (SignalLayout): 位版式；points (ValuePoints | None): 配置里的points；apply (str): 'set'、'add'或'multiply'。
    返回: 新的ValuePoints；没有文字、是字节串或没写points时原样返回。
    异常: PlanValidationError见_read，报在这段文字第一次出现的点；换完以后仍有文字而写了linear、smooth时，报在connect。
    """
    if points is None or points.strings or not points.labels:
        return points
    import numpy as np
    from .frame_edit_points import texts_not_joined, whole_numbers
    numbers, marks, labels = points.numbers.tolist(), points.marks.copy(), {}
    for index, label in enumerate(points.labels):
        own = np.flatnonzero(points.marks == index)
        try:
            found = _read(layout, label, apply, points.where)
        except PlanValidationError as error:
            raise points.error(int(own[0]), error.message, error.hint) from error
        if type(found) is str:
            marks[own] = labels.setdefault(found, len(labels))
        else:
            marks[own] = -1
            for row in own.tolist():
                numbers[row] = found * 10**points.digits
    if labels and points.connect != 'previous':
        raise texts_not_joined(points.where.removesuffix('.points'), points.connect, tuple(labels))
    return replace(points, numbers=whole_numbers(numbers), marks=marks, labels=tuple(labels))
