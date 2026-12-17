"""状态文字与状态码的相互换算（FIX-STATE-01）。

职责：条件里把信号与一个状态码或一段取值表文字比较时，按信号自己的取值表找出应比较的值。
- 数值信号（int64、uint64、float64）：写文字时换成该文字对应的解码值。取值表来自DBC，在
  SignalDefinition.state_labels中。
- 枚举信号（enum）：写整数码时换成该码对应的文字。取值表在choices中。
输入：信号定义与用户写的字面量。输出：应比较的值，或带修正提示的ValueError。
约束：
- 文字必须与取值表逐字相同，大小写、空格、全角/半角与标点都算，不做模糊匹配。
  只差这些时，错误里指出取值表的准确写法。
- 对应的码全部按无效处理时报错，因为这样的条件永远不会成立。
- 带引号的文字一律按取值表文字比较，不加引号的数字按状态码比较。文字看起来像数字时：
  取值表里没有这段文字则在报错中提示“去掉引号按状态码比较”；有这段文字、但对应的码不是这个数字时，
  由numeric_text_notice给出提醒（检查配置与运行输出列出，不报错）。
本模块不读文件、不改信号定义，表达式编译器、预设与检查报告共用。
"""

import unicodedata

from .types import SignalDType

# 能在条件中写文字的数值类型；bool与enum另有规则。
NUMERIC = (SignalDType.INT64, SignalDType.UINT64, SignalDType.FLOAT64)


def _loose(text):
    """把文字化成只用于近似提示的比较形式。参数: text为文字。返回: NFKC全半角统一、忽略大小写并去掉全部空白后的文字。异常: 无。"""
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def as_number(text):
    """判断一段文字是否写成了数字（FIX-STATE-01）。

    参数: text为文字。
    返回: 去掉首尾空白后能读成整数（含0x、0b等前缀）或有限小数时返回该数，否则None。
    异常: 无。
    """
    stripped = text.strip()
    if not stripped:
        return None
    try:
        return int(stripped, 0)
    except ValueError:
        pass
    try:
        value = float(stripped)
    except ValueError:
        return None
    return value if value == value and value not in (float('inf'), float('-inf')) else None


def state_pairs(definition):
    """取信号的取值表。

    参数: definition为信号定义（SignalDefinition或同样带dtype/choices/state_labels属性的对象）。
    返回: ((比较用的值, 文字), ...)。枚举信号为(原编码, 文字)，数值信号为(解码值, 文字)；没有取值表时为空元组。
    异常: 无。
    """
    if definition.dtype is SignalDType.ENUM:
        return tuple((code, label) for code, label in definition.choices if type(label) is str)
    if definition.dtype in NUMERIC:
        return tuple(getattr(definition, 'state_labels', ()))
    return ()


def _same(a, b):
    """按类型与数值比较两个码，bool不当作0/1。参数: a、b为码。返回: 是否相同。异常: 无。"""
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    return a == b


def _invalid(definition, value):
    """判断一个码是否按无效处理。

    参数: definition为信号定义；value为取值表中的码（枚举为原编码，数值信号为解码值）。
    返回: 落在DBC自动无效区间（invalid_ranges）或invalid_values中时为True。
    异常: 无。
    """
    if type(value) in (int, float) and any(low <= value <= high for low, high in getattr(definition, 'invalid_ranges', ())):
        return True
    return any(_same(item, value) for item in getattr(definition, 'invalid_values', ()) if type(item) in (int, float, bool))


def _choices_text(pairs):
    """列出可选文字，供错误提示。参数: pairs为取值表。返回: 去重后最多30项的文字说明。异常: 无。"""
    labels = list(dict.fromkeys(label for _, label in pairs))
    return ', '.join(repr(label) for label in labels[:30]) + (' and more' if len(labels) > 30 else '')


def match_text(definition, text):
    """把一段状态文字换成应比较的值。

    参数: definition为信号定义；text为用户写的文字。
    返回: 数值信号为该文字对应的全部有效解码值（tuple，按取值表顺序去重）；枚举信号为(text,)。
    异常: ValueError为信号没有取值表、文字不在取值表中（列可选文字，近似时指出准确写法），
        或该文字对应的码全部按无效处理。
    """
    pairs = state_pairs(definition)
    if not pairs:
        raise ValueError(f'signal {definition.name} has no value table, so it cannot be compared with text; write a number state code')
    codes = [code for code, label in pairs if label == text]
    if not codes:
        near = [label for _, label in pairs if _loose(label) == _loose(text)]
        message = f'{definition.name}: the value table has no text {text!r}'
        if near:
            message += f'; the value table writes it as {near[0]!r} (different case, spaces or full-width/half-width characters); the text must match the value table exactly'
        # 带引号的数字是文字；用户多半想比较状态码，指出去掉引号的写法。
        if as_number(text) is not None:
            message += f'; with quotes it is compared as text; to compare a state code, remove the quotes and write the number {text.strip()}'
        raise ValueError(message + '; choose from: ' + _choices_text(pairs))
    valid = [code for code in codes if not _invalid(definition, code)]
    if not valid:
        raise ValueError(f'{definition.name}: the codes of text {text!r} are treated as invalid (DBC value table or invalid_values), '
                         'so this condition can never be true')
    if definition.dtype is SignalDType.ENUM:
        return (text,)
    result = []
    for code in valid:
        if not any(_same(code, item) for item in result):
            result.append(code)
    return tuple(result)


def match_code(definition, value):
    """把枚举信号的整数码换成应比较的文字。

    参数: definition为枚举信号定义；value为用户写的整数码（不含bool）。
    返回: 该码对应的文字。
    异常: ValueError为码不在取值表中、该码按无效处理，或这段文字同时用于其他码（按文字比较无法区分，
        提示改写enum_code）。
    """
    pairs = state_pairs(definition)
    labels = [label for code, label in pairs if _same(code, value)]
    if not labels:
        listed = ', '.join(f'{code} ({label})' for code, label in pairs[:30]) + (' and more' if len(pairs) > 30 else '')
        raise ValueError(f'state code {value} is not in the value table of {definition.name}; choose from: {listed}')
    if _invalid(definition, value):
        raise ValueError(f'{definition.name}: state code {value} is treated as invalid (DBC value table or invalid_values), so this condition can never be true')
    label = labels[0]
    others = [code for code, item in pairs if item == label and not _same(code, value)]
    if others:
        raise ValueError(f'{definition.name}: state code {value} shares the text {label!r} with {", ".join(str(code) for code in others)}, '
                         f'so comparing by text cannot tell them apart; write enum_code({definition.name}) == {value}')
    return label


def numeric_text_notice(definition, text):
    """文字看起来像数字、取值表也有这段文字，但对应的码不是这个数字时，给出提醒（FIX-STATE-01）。

    参数: definition为信号定义；text为带引号写的状态文字。
    返回: 提醒文字（不含位置）；文字不像数字、取值表没有这段文字、对应码正好就是这个数字，或信号没有取值表时为None。
    异常: 无；取值表里没有这段文字等错误由match_text在检查配置时报告。
    例: 取值表0 "1"、1 "0"时，state == "1"选的是码0，提醒“文字'1'对应状态码0，不是状态码1”。
    """
    number = as_number(text)
    if number is None:
        return None
    codes = [code for code, label in state_pairs(definition) if label == text]
    if not codes or all(_same(code, number) or (type(code) in (int, float) and code == number) for code in codes):
        return None
    listed = ', '.join(str(code) for code in codes)
    return (f'{definition.name} compared with text {text!r} uses the value table text: text {text!r} is state code {listed}, '
            f'not state code {text.strip()}; to compare state code {text.strip()}, remove the quotes')
