"""报文文件有哪几种，以及某个读取声明、某个路径属于哪一种（MF4-01/A1）。

职责: 各处要按文件种类选读取器、扫描器或写法时，都从这里取种类名，再逐种列明；遇到没有列出的种类用unhandled_kind报错。
    以前几处写成“不是ASC就当BLF”，加一种新格式时漏改一处就会拿BLF的读法去读别的文件。
输入: 读取声明（ASCSpec、BLFSpec、MDFSpec、CANCSVSpec）或文件路径。输出: 种类名。
约束: 不打开文件；原始报文CSV要写明source_type，不能只凭扩展名认。
"""
from pathlib import Path

_SUFFIX_KINDS = {'.asc': 'asc', '.blf': 'blf', '.mf4': 'mdf', '.mdf': 'mdf'}
LOG_SUFFIXES = frozenset(_SUFFIX_KINDS)  # 不写source_type时凭扩展名就能认出的报文文件。
MDF_SUFFIXES = frozenset(('.mf4', '.mdf'))  # 其中的MDF文件。
CAN_LOG_SOURCES = frozenset(('can_blf', 'can_asc', 'asc_or_blf', 'can_mdf'))  # 读这些文件的来源类型；asc_or_blf是几种混放。
CAN_TEXT_SOURCES = frozenset(('can_asc', 'asc_or_blf', 'can_mdf', 'raw_can_csv'))  # 用CANTextSpec声明的来源类型。
CAN_SOURCES = CAN_LOG_SOURCES | CAN_TEXT_SOURCES  # 全部报文来源类型。


def frame_kind(spec: object) -> str:
    """一个输入文件的读取声明是哪一种报文文件。

    参数: spec (object): 读取声明。返回: 'asc'、'blf'、'mdf'或'csv'。异常: TypeError为不认识的声明。
    """
    from .asc import ASCSpec
    from .blf import BLFSpec
    from .mdf_spec import MDFSpec
    from .raw_csv import CANCSVSpec
    kind = {ASCSpec: 'asc', BLFSpec: 'blf', MDFSpec: 'mdf', CANCSVSpec: 'csv'}.get(type(spec))
    if kind is None:
        raise TypeError(f'not a frame file declaration: {type(spec).__name__}')
    return kind


def path_kind(path: Path) -> str:
    """只看扩展名，一个路径是哪一种报文文件。

    参数: path (Path): 文件路径。返回: 'asc'、'blf'或'mdf'。异常: ValueError为扩展名认不出来。
    """
    kind = _SUFFIX_KINDS.get(path.suffix.lower())
    if kind is None:
        raise ValueError(f'cannot tell the frame file format from the extension: {path.name}')
    return kind


def unhandled_kind(kind: str, place: str) -> RuntimeError:
    """程序里有一处没有列出某种报文文件或输出格式时用的异常（属于程序缺陷，不是用户写错）。

    参数: kind (str): 种类或格式名；place (str): 哪一步，英文。返回: RuntimeError，由调用处抛出。异常: 无。
    """
    return RuntimeError(f'internal error: {place} has no branch for the frame file format {kind!r}')
