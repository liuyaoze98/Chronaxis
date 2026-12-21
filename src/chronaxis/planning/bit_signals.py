"""计划编译里位段信号（BIT-SIGNAL-01）的配置处理，不读DBC、报文或任何文件。

2026-12-17 | [school] liuyaoze。

输入: 配置的signals数组（含“同一报文一组信号”的写法）与sources数组的原始对象。
输出:
    - bit_locator：把一个信号定位里的bits换成定位模型认得的signal文字（sources.bit_fields.BitField.name）。
    - bit_signal_users：在来源编译之前，先找出每个来源里位段信号写的通道。来源编译要靠它决定两件事：
      纯BLF来源改用通用的ASC/BLF读取入口；没有dbc_by_channel的来源从位段信号取得要解码的通道。
约束: 预扫描只看形状正确的条目；写错的条目留给后面的正式解析在各自位置报错，这里不重复报，也不猜。
"""

from .checks import PlanValidationError
from ..sources.bit_fields import BitField, BitFieldError, PREFIX, is_bit_field


def bit_locator(field_raw: dict, path: str) -> tuple:
    """处理信号定位里的bits：校验后换成signal文字。

    参数: field_raw为field对象（不修改，需要时返回新的dict）；path为field的配置位置。
    返回: (定位dict, BitField或None)。没有bits时原样返回field_raw与None。
    异常: PlanValidationError为bits与signal同时出现、signal用了位段的保留前缀，或bits的写法不合法
        （位置指到bits里出错的键）。
    """
    if 'bits' not in field_raw:
        if is_bit_field(field_raw.get('signal')):
            raise PlanValidationError(path + '.signal', f'a signal name cannot start with {PREFIX!r}',
                hint='to take bits straight from the frame, write bits instead of signal, for example bits: {byte: 4, byte_count: 2, byte_order: big_endian}')
        return field_raw, None
    if 'signal' in field_raw:
        raise PlanValidationError(path + '.bits', 'write either signal (a signal name in the DBC) or bits (a position in the frame), not both')
    try:
        bit_field = BitField.from_config(field_raw['bits'])
    except BitFieldError as error:
        raise PlanValidationError(path + '.bits' + ('.' + error.key if error.key else ''), str(error), hint=error.hint) from error
    result = {key: value for key, value in field_raw.items() if key != 'bits'}
    result['signal'] = bit_field.name
    return result, bit_field


def bit_signal_users(signals: object, sources: object) -> dict:
    """找出每个来源里位段信号写的通道，在来源编译之前调用。

    参数: signals为配置里signals的原始值；sources为配置里sources的原始值。两者形状不对时返回空结果。
    返回: {来源名: [(通道原值或None, 通道所在的配置位置), ...]}，只含至少有一个位段信号的来源；
        通道原值是用户写的从1开始的编号，没写时为None。
    异常: 无。
    来源的确定与正式解析相同：信号（或信号组）写了source就用它；没写且配置里只有一个来源时归这个来源；
    没写而有多个来源时不归任何来源（正式解析会在信号位置报“要写source”）。
    """
    if type(signals) is not list or type(sources) is not list:
        return {}
    # 来源名：写了name用name，没写时与source_defaults相同，按序号取source_1、source_2……
    names = [item['name'] if type(item) is dict and type(item.get('name')) is str else f'source_{index + 1}'
             for index, item in enumerate(sources)]
    users = {}

    def add(source: object, channel: object, where: str) -> None:
        """登记一个位段信号。参数: source为写出的来源名或None；channel为通道原值或None；where为通道的配置位置。返回: None。异常: 无。"""
        name = source if type(source) is str else names[0] if len(names) == 1 else None
        if name is not None:
            users.setdefault(name, []).append((channel, where))

    for index, item in enumerate(signals):
        if type(item) is not dict:
            continue
        path = f'$.signals[{index}]'
        if type(item.get('signals')) is list:
            # 信号组：通道与来源写在组上，子项里用bits代替signal。
            if any(type(child) is dict and 'bits' in child for child in item['signals']):
                for child in item['signals']:
                    if type(child) is dict and 'bits' in child:
                        add(item.get('source'), item.get('channel'), path + '.channel')
        elif type(item.get('field')) is dict and 'bits' in item['field']:
            add(item.get('source'), item['field'].get('channel'), path + '.field.channel')
    return users
