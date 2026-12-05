"""组织连续分卷交界处时间回退的说明文字；只在出错时调用，不读文件、不改时间。

输入为前后两个精确时刻、时间种类及读取器已经取得的日期参照（不带时区的当地时间纳秒）。
相对时间下每个文件从自己的日期起算，按日期差给出逐文件offset建议；日期只精确到秒
造成的不到1秒重叠单独说明；其余情况提示核对顺序或改用按时间归并。串行与并行读取共用。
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
    返回: 一句中文说明。异常: 无；不决定是否报错，也不改任何时间。
    """
    with localcontext() as context:
        context.prec = _PRECISION
        gap = previous - current
    message = f'连续文件时间回退{_seconds_text(gap)}秒：本文件开头早于上一文件结尾'
    # 相对时间下每个文件从自己的日期行起算；两份文件都有日期时可以算出需要的逐文件偏移。
    if relative and current_anchor is not None and first_anchor is not None and current_anchor > first_anchor:
        delta = _seconds_text(Decimal(f'{current_anchor - first_anchor}e-9'))
        target = name if name is not None else '本文件'
        message += (f'；相对时间下各文件从自己的日期起算，按日期本文件比首个文件晚{delta}秒：'
                    f'可在paths中写{{path: {target}, offset: {delta}s}}，或改用time_type: absolute按日期自动接续')
        # 整秒日期按日期接续后仍可能与上一文件重叠不到1秒，提前说明另一种办法。
        if not current_fraction:
            message += '；日期只精确到秒，接续后仍可能重叠不到1秒，此时可改用file_merge: time_order'
        return message
    # 日期只到整秒时，分卷交界常比真实时刻早不到1秒，造成与上一文件结尾重叠。
    if current_anchor is not None and not current_fraction and gap < 1:
        return (message + '；文件日期只精确到秒，分卷交界可能重叠不到1秒：'
                '可改用file_merge: time_order按时间归并，或在paths项用start写出该文件准确的开始时刻')
    return message + '；请核对文件顺序与时间，或显式选择file_merge: time_order'
