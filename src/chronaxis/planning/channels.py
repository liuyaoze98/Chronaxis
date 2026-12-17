"""把用户配置的 CAN 通道转换为内部编号，不读取报文或修改原始数据。

公共配置统一从1开始，底层模型从0开始。只在构造模型前调用；配置展开、
序列化与路径解析保留公共编号，避免往返时反复减1。CSV文件列的channel_origin
描述原始文件格式，不经过此转换。
"""
import re

from .checks import PlanValidationError


def channel_index(value, path, *, key=False):
    """校验公共通道并返回0基编号。

    参数: value为从1开始的整数；key=True时为无前导零的正整数十进制字符串；
    path为出错时显示的配置位置。省略通道时由调用方先确定来源的唯一通道，
    本函数不把None解释为省略。
    返回: int，用户配置的通道1转换为内部编号0。
    异常: PlanValidationError，值的类型或取值不符合上述规则，或文本整数超过解析能力。
    """
    # 映射键不能靠int接受空格、符号、前导零或其他进制；bool也不是通道整数。
    if key:
        if type(value) is not str or re.fullmatch(r'[1-9][0-9]*', value) is None:
            raise PlanValidationError(path, 'CAN channels in the config start at 1; a DBC channel key must be positive integer text without leading zeros',
                hint='write the logger channel number as positive integer text without leading zeros; the first channel is the string "1", and channel columns in raw files stay as they are')
        try:
            value = int(value)
        except ValueError as error:
            raise PlanValidationError(path, 'the channel key is too large') from error
    elif type(value) is not int or value < 1:
        raise PlanValidationError(path, 'a CAN channel in the config must be an integer starting from 1',
            hint='write an integer starting from 1 (the first channel is 1); when left out, the one channel of the chosen source is used')
    return value - 1
