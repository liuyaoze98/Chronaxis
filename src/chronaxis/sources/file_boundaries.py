"""组织连续分卷交界处时间回退的说明文字；只在出错时调用，不读文件、不改时间。

输入为前后两个精确时刻、时间种类及读取器已经取得的日期参照（不带时区的当地时间纳秒）。
相对时间下每个文件从自己的日期起算，按日期差给出逐文件offset建议；日期只精确到秒
造成的不到1秒重叠单独说明；其余情况提示核对顺序或改用按时间排。串行与并行读取共用。
VOLUME-JOIN-01（2026-12-15）：提示里的取值改为新名字merge_by_time、move_to_follow（EN-OUTPUT-01把整句改为英文）。
"""
from decimal import Decimal, localcontext

# ASC行时间最多约1.6万位；说明文字所用的差值在足够精度下计算，不受调用方Decimal上下文影响。
_PRECISION = 20000


def _seconds_text(value: Decimal) -> str:
    """把精确秒写成不带指数的最短文字。参数: value为Decimal秒。返回: 如392或0.154。异常: 无。"""
    # format不按上下文舍入；只去掉小数末尾的0，整数部分保持原样。
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def boundary_message(previous: Decimal, current: Decimal, *, relative: bool, name: str | None,
                     current_anchor: int | None, first_anchor: int | None, current_fraction: bool) -> str:
    """说明分卷交界回退的可能原因和可选的处理办法。

    参数: previous为上一文件结尾的精确秒，已含逐文件偏移；current为本文件开头的精确秒，已含偏移且早于previous；
        relative表示ASC相对时间模式，此时可按两份日期算出建议的逐文件偏移；name为本文件名，写入建议的paths项，
        None时以“本文件”代称；current_anchor为本文件的日期参照，没有日期为None；first_anchor为首个带日期文件的
        日期参照，没有日期为None；current_fraction表示本文件日期是否写到秒以下，整秒日期时提示接续后可能重叠不到1秒。
    返回: 一句英文说明。异常: 无；不决定是否报错，也不改任何时间。
    """
    with localcontext() as context:
        context.prec = _PRECISION
        gap = previous - current
    message = f'Time goes backwards by {_seconds_text(gap)} s between files: this file starts before the previous file ends'
    # 相对时间下每个文件从自己的日期行起算；两份文件都有日期时可以算出需要的逐文件偏移。
    if relative and current_anchor is not None and first_anchor is not None and current_anchor > first_anchor:
        delta = _seconds_text(Decimal(f'{current_anchor - first_anchor}e-9'))
        target = name if name is not None else 'this file'
        message += (f'; with relative time each file counts from its own date, and by date this file is {delta} s later than the first file: '
                    f'write {{path: {target}, offset: {delta}s}} in paths, or use time_type: absolute to join the files by date')
        # 整秒日期按日期接续后仍可能与上一文件重叠不到1秒，提前说明另一种办法。
        if not current_fraction:
            message += ('; the dates are only accurate to the second, so the files may still overlap by less than 1 s after joining; then use file_merge: merge_by_time to sort by time, or file_merge: move_to_follow to move the next file right after the previous one')
        return message
    # 日期只到整秒时，分卷交界常比真实时刻早不到1秒，造成与上一文件结尾重叠。
    if current_anchor is not None and not current_fraction and gap < 1:
        return (message + '; the file dates are only accurate to the second, so volumes may overlap by less than 1 s at the join: use file_merge: merge_by_time to sort by time, file_merge: move_to_follow to move the next file right after the previous one, or write the exact start time of the file with start in its paths item')
    return message + '; check the file order and times, or set file_merge: merge_by_time'
