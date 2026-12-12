"""集中加载DBC文本，不进入第三方持久缓存入口。

调用方负责导入cantools、复用数据库和校验文件身份；这里使用公开load接口，
保留load_file无缓存分支的格式、编码和解析默认值，不读取缓存环境变量。
计划编译另用load_dbc_with_labels：同一次读取额外取出取值表文字的原始字节，供还原中文文字。
"""

import io
import os
import re


def load_dbc_file(path, cantools):
    """按文件后缀打开一次文本并交给调用方持有的cantools解析。

    参数: path为原路径对象或字符串；cantools为调用方已导入的模块。
    返回: 官方load返回的数据库。异常: 原文件打开、解析或关闭错误原样传播。
    本次只拥有文本句柄，不保存数据库，不改环境变量或第三方模块。
    """
    # 与两端load_file保持一致：不把未知后缀改成自动探测，非法字节仍替换。
    database_format = os.path.splitext(path)[1][1:].lower()
    encoding = 'cp1252' if database_format in ('dbc', 'sym') else 'utf-8'
    with open(path, encoding=encoding, errors='replace') as stream:
        return _parse(stream, database_format, cantools)


def _parse(stream, database_format, cantools):
    """两个加载入口共用的唯一一次官方load调用，参数固定。

    参数: stream为已按格式解码的文本流；database_format为文件后缀格式；cantools为调用方已导入的模块。
    返回: 数据库。异常: 解析错误原样传播。不启用缓存、不放宽严格检查。
    """
    return cantools.database.load(
        stream, database_format=database_format,
        frame_id_mask=None, prune_choices=False, strict=True,
    )


# DBC的VAL_语句：报文ID（扩展帧带0x80000000位）、信号名，以及若干“整数码 "文字"”对，以分号结束。
# VAL_TABLE_后面不是空白，不会被匹配。只取字节，不改变cantools对同一份文本的解析。
_VAL_STATEMENT = re.compile(rb'(?<![A-Za-z0-9_])VAL_\s+(\d+)\s+([A-Za-z0-9_]+)((?:\s+-?\d+\s+"[^"]*")*)\s*;')
_VAL_PAIR = re.compile(rb'(-?\d+)\s+"([^"]*)"')


def load_dbc_with_labels(path, cantools):
    """读一次文件字节，得到与load_dbc_file相同的数据库，并取出取值表文字的原始字节（FIX-RIGID-01/A1）。

    参数: path为原路径对象或字符串；cantools为调用方已导入的模块。
    返回: (数据库, 文字表)。文字表以(报文原始ID, 信号名)为键，值为{整数码: 原始字节}；非DBC格式为空dict。
    异常: 文件打开、解析错误原样传播。
    流程: 字节按与load_dbc_file相同的编码、非法字节替换和换行处理交给cantools，解析结果不变；
        cp1252读法会把GBK/UTF-8中文写成乱码，UTF-8里的部分字节还会被替换成“�”，事后无法还原，
        所以另按字节取出VAL_文字，供计划编译还原成可读文字。只供计划编译使用；运行时读取仍用load_dbc_file。
    """
    database_format = os.path.splitext(path)[1][1:].lower()
    encoding = 'cp1252' if database_format in ('dbc', 'sym') else 'utf-8'
    with open(path, 'rb') as stream:
        data = stream.read()
    # TextIOWrapper与open文本模式使用同一解码与通用换行规则，交给cantools的文本完全相同。
    database = _parse(io.TextIOWrapper(io.BytesIO(data), encoding=encoding, errors='replace'), database_format, cantools)
    labels = {}
    if database_format == 'dbc':
        for match in _VAL_STATEMENT.finditer(data):
            pairs = {int(code): label for code, label in _VAL_PAIR.findall(match.group(3))}
            labels[(int(match.group(1)), match.group(2).decode('ascii'))] = pairs
    return database, labels
