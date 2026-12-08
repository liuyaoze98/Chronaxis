"""运行结束时给命令行摘要的结果预览：本次文件的绝对路径、导出位置和结果表前若干行。

2026-12-05 | [school] liuyaoze。AI-PROG-01/B1：评测中AI为找结果文件、读结果表平均每场多用约3次调用，
本模块让`chronaxis run`结束时直接给出这些信息。
输入为同一次运行已发布的OutputManifest和仍未关闭的AnalysisResult；输出为可直接json.dumps的字典。
只读取本次已算好的结果暂存和本次刚发布的导出索引，不重扫输入、不写文件；
每张表最多读取limit+1行判断是否还有更多，不为预览统计总行数。
时间沿用结果表的分析时间坐标，用readable_format.seconds精确转为秒文本，不重排、不推断日期。
"""

from contextlib import closing
import dataclasses
from enum import Enum
import json
import math

from .readable_format import seconds

# 预览行数上限：足以覆盖常见的单值、少量事件任务；更多行请读结果表。
PREVIEW_LIMIT = 20
# 结果表名与AnalysisResult上的公开迭代方法；贡献明细与输入追溯属于详细诊断，不进入预览。
_TABLES = (('events', 'iter_events'), ('segments', 'iter_segments'), ('sequences', 'iter_sequences'),
           ('calculations', 'iter_calculations'), ('aggregations', 'iter_aggregations'),
           ('selections', 'iter_selections'))
# 每行都相同的身份字段和内部质量位不重复输出；结果状态与说明已在status/reason中。
_OMITTED = frozenset(('sequence', 'dataset_id', 'entity_id', 'session_id', 'quality'))


def published_files(manifest: 'OutputManifest') -> list[str]:
    """列出本次发布的全部顶层文件，完成清单放在最后。

    参数: manifest为write返回的OutputManifest。
    返回: 绝对路径文本列表，顺序与清单记录一致。异常: 无；不访问文件系统。
    """
    # output_files已由发布器核对属于本次输出根；只转换为文本。
    return [str(path) for path in (*manifest.output_files, manifest.manifest_path)]


def export_entries(manifest: 'OutputManifest', limit: int = PREVIEW_LIMIT) -> dict | None:
    """读取本次导出索引的前limit项，给出每个导出目录中文件的绝对路径。

    参数: manifest为OutputManifest；limit为最多列出的导出项数，正整数。
    返回: 无导出时None；否则{'items': [...], 'more': bool}。
    异常: OSError为索引读取失败；json.JSONDecodeError/KeyError表示索引格式不符，由调用者按预览失败处理。
    """
    # 导出索引名为exports_<本次时间>.jsonl，导出文件位于同名目录；不按其他文件名猜测。
    index = next((path for path in manifest.output_files
                  if path.name.startswith('exports_') and path.suffix == '.jsonl'), None)
    if index is None:
        return None
    folder = index.with_suffix('')
    items, more = [], False
    with index.open(encoding='utf-8') as handle:
        # 逐行读取，到limit+1行即停止；导出很多时不读完整索引。
        for number, line in enumerate(handle):
            if number == limit:
                more = True
                break
            record = json.loads(line)
            interval = record.get('interval')
            items.append(dict(type=record['export_type'], scope=record['scope'], segment_id=record.get('segment_id'),
                              interval_s=None if interval is None else [seconds(value) for value in interval],
                              files=[str(folder / record['directory'] / item['name']) for item in record['files']]))
    return dict(items=items, more=more)


def _plain(value: object) -> str | int | float | bool | list | None:
    """把结果行字段转换为JSON原生值。

    参数: value为结果行中的标量、枚举或元组。
    返回: str/int/float/bool/None或其列表；非有限浮点转为文本以免JSON输出失败。
    异常: 无主动异常。
    """
    # 枚举输出其机器值，与结果表和清单使用的值一致。
    if isinstance(value, Enum):
        return value.value
    # 元组（分组键、父事件编号等）转为列表，保持原顺序。
    if isinstance(value, (tuple, list)):
        return [_plain(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    # 其余对象不应出现在结果行中；以文本显示而不是让摘要中断。
    return str(value)


def _row(row: object) -> dict:
    """把一条结果行转为预览字典，纳秒字段改为秒文本。

    参数: row为Summary*Row数据类实例。返回: 字段名到JSON值的字典。异常: 无主动异常。
    """
    result = {}
    for field in dataclasses.fields(row):
        if field.name in _OMITTED:
            continue
        value = getattr(row, field.name)
        # *_ns为分析时间坐标或时长（整数纳秒）；与可读表一样精确转为秒文本，键名改为*_s。
        if field.name.endswith('_ns') and (value is None or type(value) is int):
            result[field.name[:-3] + '_s'] = None if value is None else seconds(value)
        else:
            result[field.name] = _plain(value)
    return result


def table_preview(result: 'AnalysisResult', limit: int = PREVIEW_LIMIT) -> dict:
    """按结果表读取前limit行，并标出是否还有更多行。

    参数: result为未关闭的AnalysisResult；limit为每表最多行数，正整数。
    返回: {表名: {'rows': [...], 'more': bool}}，只含本次结果实际保存的表。
    异常: AnalysisError/OSError为结果暂存读取失败，由调用者记录而不影响已发布结果。
    """
    preview = {}
    # 只预览本次计划实际保存的表；未请求的表不创建游标。
    for table, method in _TABLES:
        if table not in result._output_tables:
            continue
        rows, more = [], False
        # 游标持有结果读槽，读到limit+1行或表尾后立即关闭。
        with closing(getattr(result, method)()) as cursor:
            for row in cursor:
                if len(rows) == limit:
                    more = True
                    break
                rows.append(_row(row))
        preview[table] = dict(rows=rows, more=more)
    return preview
