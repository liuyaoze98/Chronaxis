"""给人看的文本排版（CAN-TOOLS-01/D，BL-08）：转换记录与命令行结束摘要共用。

2026-12-15 | [school] liuyaoze。用户定的原则：面向用户的内容不用JSON，写成文本，每行放相关的一项、每行不要太多；
英文标签换成直白的英文单词或短语，不换成中文；程序内部用纳秒，给人看的地方显示日期时间。
提供: 标签对齐的行（label_lines）、千位分隔的数（count_text）、日期时间或秒数的写法（time_text）、
    导出时间依据的说明（BASIS_WORDS）与文件衔接方式的说明（MERGE_WORDS）。
约束: 只做排版，不读写文件、不改变任何数值；时间只按给定的纳秒排版，不经过电脑所在时区。
"""

from datetime import date
from unicodedata import east_asian_width

_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()  # 1970-01-01的序数，日期时间纳秒以它为零点。
_GAP = 2  # 标签与值之间至少空两格。

# 导出写出时间的依据（清单与转换记录里的time_basis）对应的说明。
BASIS_WORDS = {'recorded': 'recorded date and time', 'capture_date': 'capture date + elapsed time',
               'elapsed': 'elapsed time only (no date)'}
# 文件衔接方式（file_merge）对应的说明。
# 键为用户看到的取值（VOLUME-JOIN-01）。
MERGE_WORDS = {'merge_by_time': 'merge_by_time (frames sorted by recorded time)',
               'strict_validation': 'strict_validation (one file after another)',
               'move_to_follow': 'move_to_follow (each file moved to follow the one before)'}


def display_width(text: str) -> int:
    """文字在等宽终端里占的列数：中文等全角字符占2列，其余占1列。

    参数: text (str): 要计算列数的文字。返回: int。异常: 无。
    """
    return sum(2 if east_asian_width(char) in ('W', 'F') else 1 for char in text)


def pad(text: str, width: int) -> str:
    """在右边补空格到给定列数（按display_width计，中文段名、文件名也能对齐）。
    参数: text (str)；width (int): 目标列数，文字已经更宽时不截断。返回: str。异常: 无。"""
    return text + ' ' * max(0, width - display_width(text))


def count_text(value: int) -> str:
    """把计数写成千位分隔的文字。参数: value (int): 非负整数。返回: 例如'152,965'。异常: 无。"""
    return f'{value:,}'


def table_words(counts: dict) -> str:
    """各结果表的行数写成一句，屏幕摘要与HTML报告的抬头共用。

    参数: counts (dict): 结果表名到行数。返回: 例如'events 6 rows, calculations 1 row'；没有结果表时说明没有。异常: 无。
    """
    return ', '.join(f'{name} {count_text(count)} row' + ('' if count == 1 else 's') for name, count in counts.items()) or 'no result tables'


def time_text(value_ns: 'int | None', dated: bool) -> 'str | None':
    """把纳秒写成给人看的时间。

    参数: value_ns (int | None): 纳秒；dated为True时是不带时区的当地日期时间（以1970-01-01零点为零），否则是经过的时间。
        dated (bool): 是否有日期。
    返回: 有日期时为'2026-07-03 04:02:30.500079'或'2026-07-03 04:02:30.500'（小数只到毫秒时3位，否则6位，截到微秒、
        不四舍五入）；没有日期时为'8.500 s'；
        value_ns为None时为None。异常: 无。
    """
    if value_ns is None:
        return None
    whole, fraction = divmod(value_ns, 10**9)
    # 小数截到微秒：只到毫秒时写3位，否则写6位（不写成5位、4位，各行好比较）。
    digits = f'{fraction:09d}'[:6]
    digits = digits[:3] if digits[3:] == '000' else digits
    if not dated:
        return f'{whole}.{digits} s'
    days, second = divmod(whole, 86400)
    clock = f'{second // 3600:02d}:{second // 60 % 60:02d}:{second % 60:02d}.{digits}'
    return date.fromordinal(days + _EPOCH_ORDINAL).isoformat() + ' ' + clock


def label_lines(rows: list, indent: int = 0, width: 'int | None' = None) -> list:
    """把一组“标签 值”排成对齐的行。

    参数:
        rows (list): [(标签, 值), ...]；值为None或空列表的行跳过；值为列表时第一项跟在标签后，其余各项另起一行、与第一项左端对齐。
        indent (int): 每行开头的空格数。
        width (int | None): 标签列至少多宽（含与值之间的空格）；几组要对齐成同一列时给同一个数，None按这一组自己算。
    返回: 文字行列表。异常: 无。
    做法: 标签列宽取这一组里最长的标签加两格，与width取大者（调用方按段落分组）。
    """
    kept = [(label, value) for label, value in rows if value is not None and value != []]
    if not kept:
        return []
    width = max([display_width(label) + _GAP for label, _ in kept] + ([width] if width is not None else []))
    lines = []
    for label, value in kept:
        values = [str(item) for item in value] if isinstance(value, (list, tuple)) else [str(value)]
        lines.append(' ' * indent + pad(label, width) + values[0])
        lines.extend(' ' * (indent + width) + item for item in values[1:])
    return lines
