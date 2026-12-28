"""报文输出文件的命名（FRAME-CONVERT-01）：核对用户给的名字，并把占位符换成每个文件自己的内容。

所有写出报文文件（ASC、BLF、报文CSV）的地方都必须由用户给名字（分析配置`outputs.can_frames.name`、
转换命令`--name`、Python函数`name=`），程序不再有默认文件名。名字不带扩展名，程序按导出格式加上；
写了扩展名时必须与导出格式一致。一次导出写出多个文件时，名字里用占位符让各文件名字不同：
    {source}  源文件名（不含扩展名），按源文件分开写出时每个文件填自己的源文件名；
    {range}   截取段的名字（转换命令）；
    {window}  窗口名，{n} 这个窗口的第几个片段（从1起）（分析配置按窗口导出）；
    {piece}   切成几份时这一份的序号（从1起；同一路切出10份及以上时补零到同样位数）（转换命令，CAN-TOOLS-02）。
除占位符外不能写花括号。哪些占位符可用、哪些必须出现，由调用方按场景给出（见name_template）。
本模块只处理文字，不读写文件。
"""

import re
from collections.abc import Iterable, Sequence
from pathlib import Path

PLACEHOLDERS = ('source', 'range', 'window', 'n', 'piece')  # 全部占位符的名字。
NAME_LIMIT = 128  # 加上扩展名后文件名的最大字符数，与导出目录里单个文件名的上限相同。
FORMATS = ('asc', 'blf', 'csv', 'mf4')  # 报文导出的格式，也是文件的扩展名。
_FORBIDDEN = frozenset('\\/:*?"<>|')  # Windows文件名里不能出现的字符。
_TOKEN = re.compile(r'\{([^{}]*)\}')  # 一个占位符：花括号里不再含花括号。
HINT = 'when several files are written at once, add {source} to the name (replaced by each source file name); when cutting several ranges, also add {range} (replaced by the range name); when cutting into pieces, add {piece} (replaced by the piece number)'


def name_template(value: object, export_format: str, *, allowed: Iterable[str] = (), required: Iterable[str] = ()) -> str:
    """核对用户给的名字，返回去掉扩展名后的名字（仍含占位符）。

    参数:
        value (object): 用户写的名字，应为非空文字。
        export_format (str): 导出格式，'asc'、'blf'、'csv'或'mf4'。
        allowed (Iterable[str]): 这个场景可以用的占位符名字，例如('source',)。
        required (Iterable[str]): 这个场景必须出现的占位符名字，例如多个源文件分开写出时的('source',)。
    返回: 不带扩展名的名字，其中的占位符原样保留。
    异常: ValueError为不是非空文字；扩展名与导出格式不一致；用了这个场景不能用或不认识的占位符；
        除占位符外还有花括号；缺少必须的占位符；含Windows文件名不允许的字符、控制字符，是“.”“..”，或以空格、句点结尾。
    """
    if export_format not in FORMATS:
        raise ValueError('The export format must be asc, blf, csv or mf4')
    if type(value) is not str or not value.strip():
        raise ValueError('Write an output file name without extension, for example "charge_session"; ' + HINT)
    text = value
    # 写了扩展名时必须与导出格式一致，去掉后再核对其余部分。
    suffix = Path(text).suffix.lower()
    if suffix in tuple('.' + item for item in FORMATS):
        if suffix[1:] != export_format:
            raise ValueError(f'The file name extension {suffix} does not match the export format {export_format}; you can leave out the extension, and it is added for the format')
        text = text[:-len(suffix)]
    allowed, required = set(allowed), tuple(required)
    for token in _TOKEN.findall(text):
        if token not in PLACEHOLDERS:
            raise ValueError(f'Unknown placeholder {{{token}}}; placeholders you can use: ' + ', '.join('{' + item + '}' for item in PLACEHOLDERS))
        if token not in allowed:
            usable = ', '.join('{' + item + '}' for item in PLACEHOLDERS if item in allowed) or 'none'
            raise ValueError(f'Placeholder {{{token}}} cannot be used here (usable this time: {usable})')
    rest = _TOKEN.sub('', text)
    if '{' in rest or '}' in rest:
        raise ValueError('Braces in a file name are only for placeholders, such as {source}')
    missing = [item for item in required if '{' + item + '}' not in text]
    if missing:
        raise ValueError('Several files will be written, so the file name must contain ' + ', '.join('{' + item + '}' for item in missing) + ', or the names will clash; ' + HINT)
    # 除占位符外的部分与填入后的名字都要能在Windows上作为文件名。
    if any(char in _FORBIDDEN or ord(char) < 32 for char in rest):
        raise ValueError('A file name cannot contain \\ / : * ? " < > | or control characters')
    if text.strip() in ('.', '..') or text.endswith((' ', '.')):
        raise ValueError('A file name cannot be "." or "..", and cannot end with a space or a period')
    return text


def fill_name(template: str, export_format: str, **values: object) -> str:
    """把名字里的占位符换成实际内容，并加上扩展名。

    参数:
        template (str): name_template返回的名字（不带扩展名）。
        export_format (str): 导出格式，也是扩展名。
        values (object): 各占位符的实际内容，例如source='can_20260703155853_CS_2'、n=1。
    返回: 完整文件名，例如'can_20260703155853_CS_2_接续.asc'。
    异常: ValueError为名字里有占位符没有给内容；填入的内容含文件名不允许的字符；加上扩展名后超过NAME_LIMIT个字符。
    """
    def replace(match: re.Match) -> str:
        """换一个占位符。参数: match为_TOKEN的匹配。返回: 内容文字。异常: ValueError为没有给这个占位符的内容。"""
        key = match.group(1)
        if key not in values or values[key] is None:
            raise ValueError(f'Placeholder {{{key}}} in the file name has nothing to fill in here')
        return str(values[key])

    name = _TOKEN.sub(replace, template) + '.' + export_format
    if any(char in _FORBIDDEN or ord(char) < 32 for char in name):
        raise ValueError(f'After filling in placeholders, the file name "{name}" has characters not allowed in file names')
    if len(name) > NAME_LIMIT:
        raise ValueError(f'The file name "{name}" is longer than {NAME_LIMIT} characters; write a shorter one')
    return name


def partial_name(template: str, **values: object) -> str:
    """只填名字里给了内容的占位符，其余占位符原样留下（不加扩展名）。

    参数:
        template (str): name_template返回的名字（不带扩展名）。
        values (object): 要填的占位符内容，例如source='can_2'；值为None的占位符不填。
    返回: 填过的名字，仍不带扩展名，例如'can_2_{piece}'。
    异常: 无（是否还有没填的占位符由之后的fill_name核对）。
    用途: 切成几份时（CAN-TOOLS-02）{piece}要到写出时才知道，先把{source}等填好。
    """
    def replace(match: re.Match) -> str:
        """换一个占位符或原样留下。参数: match为_TOKEN的匹配。返回: 文字。异常: 无。"""
        key = match.group(1)
        return match.group(0) if values.get(key) is None else str(values[key])

    return _TOKEN.sub(replace, template)


def unique_names(names: Sequence[str], owners: Sequence[str]) -> None:
    """核对一组文件名不重名（不分大小写：同一个目录里Windows不能同时放下只差大小写的两个文件）。

    参数:
        names (Sequence[str]): 将写进同一个目录的文件名。
        owners (Sequence[str]): 与names一一对应的说明（例如源文件名或段名），用于报错。
    返回: None。
    异常: ValueError为有两个名字相同，文字里列出它们对应的说明与HINT。
    """
    seen = {}
    for name, owner in zip(names, owners):
        key = name.casefold()
        if key in seen:
            raise ValueError(f'{seen[key][1]} and {owner} get the same output file name "{name}"; ' + HINT)
        seen[key] = (name, owner)
