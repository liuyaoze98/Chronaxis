"""事件报告用的文件定位（EVENT-REPORT-01）：各输入文件覆盖的时间范围，以及一个时刻落在哪个文件、文件里的时间是多少。

2026-12-18 | [school] liuyaoze。
输入: 运行开始时已经定下各文件最终时间偏移的分析计划（AnalysisRunner在读取前完成这一步）。
输出: 每个来源的SourceFiles——能定位的来源带每个文件的第一帧、最后一帧分析时间、文件内时间与分析时间的差、日期参照；
    不能定位的来源只列路径并写明原因。locate把一个分析时刻归到文件。
流程: ASC、BLF、MF4文件只读开头与结尾（复用分卷接续用的file_edges；整批读不认的写法、几种记录混写的MF4读完这一个文件）。
    “文件内时间”就是用户打开文件能看到的时间：ASC每行开头的秒数，BLF、MF4单独打开时时间轴上的秒数。
约束: 只在用户请求事件报告时调用；不改读取、解码与分析；不写文件。信号CSV、原始报文CSV、内存来源这一版不做文件定位。
"""

from dataclasses import dataclass
from pathlib import Path

from ..sources.asc import ASCSpec
from ..sources.blf import BLFSpec
from ..sources.frame_kinds import frame_kind
from ..sources.mdf_spec import MDFSpec

AFTER_LAST = 'after last frame'  # 时刻晚于所列文件的最后一帧（落在空档里，或在最后一个文件结束之后）。
BEFORE_FIRST = 'before first frame'  # 时刻早于所有文件的第一帧。


@dataclass(frozen=True)
class FileSpan:
    """一个输入文件覆盖的时间范围。

    first_ns、last_ns是第一帧、最后一帧的分析时间；文件里没有报文时都为None。
    key_base是“分析时间减文件内时间”的固定差，取不到时为None（这时报告里不写文件内时间）。
    anchor_ns是文件的日期参照（不带时区的当地时间纳秒），没有日期时为None。
    """

    name: str  # 报告里显示的名字：文件名；计划里有多个来源时前面带“来源名:”。
    path: str  # 文件的完整路径。
    first_ns: int | None  # 第一帧的分析时间（纳秒）。
    last_ns: int | None  # 最后一帧的分析时间（纳秒）。
    key_base: int | None  # 文件内时间加它得到分析时间（纳秒）。
    anchor_ns: int | None  # 日期参照（纳秒）；没有日期时为None。


@dataclass(frozen=True)
class SourceFiles:
    """一个来源的全部输入文件。located为False时这个来源不做文件定位，files只带名字与路径，reason写明原因（英文）。"""

    source: str  # 来源名称。
    located: bool  # 能否把时刻归到文件。
    files: tuple[FileSpan, ...]  # 按配置里的先后。
    reason: str = ''  # 不能定位时的英文说明。


def _span(spec: 'ASCSpec | BLFSpec | MDFSpec', name: str) -> FileSpan:
    """读一个文件的时间范围。

    参数: spec为这个文件最终的读取声明；name为报告里显示的名字。
    返回: FileSpan。异常: 读取或格式错误原样传出（与正式读取时相同的报错）。
    只读开头与结尾；整批读不认的写法由file_edges退回逐条读，此时ASC再用逐条扫描器补上文件内时间的差。
    """
    from ..sources.file_follow import file_edges
    edges = file_edges(spec)
    key_base = edges.key_base
    if key_base is None and type(spec) is ASCSpec and edges.first_ns is not None:
        from .budget import ResourceBudget
        from .direct_asc import ASCRecordScanner
        from .direct_frames import DirectExportUnsupported
        try:
            key_base = ASCRecordScanner(spec, ResourceBudget()).key_base
        except DirectExportUnsupported:
            # 文件内时间的换算在文件里不固定：只报所在文件，不写文件内时间。
            key_base = None
    return FileSpan(name, str(spec.path), edges.first_ns, edges.last_ns, key_base, edges.anchor_ns)


def plan_source_files(plan: 'AnalysisPlan') -> tuple[SourceFiles, ...]:
    """取计划里每个来源的输入文件及其时间范围。

    参数: plan为已定下各文件最终时间偏移的分析计划。
    返回: 与plan.sources一一对应的SourceFiles。ASC／BLF／MF4来源带时间范围；其他来源只列路径并写明不做文件定位。
    异常: 读取或格式错误原样传出。副作用: 每个ASC／BLF／MF4文件读一次开头与结尾。
    """
    from ..sources.can_spec import LegacyCANSpec
    from ..sources.text_can_spec import CANTextSpec
    prefixed = len(plan.sources) > 1
    result = []
    for source in plan.sources:
        config = source.config
        if isinstance(config, CANTextSpec):
            specs = config.inputs
        elif isinstance(config, LegacyCANSpec):
            # 旧式BLF来源整体只有一个偏移；它的分析时间与“同一偏移的逐文件声明”相同（测试核对）。
            specs = tuple(BLFSpec(path, offset_ns=config.offset_ns) for path in config.input_paths)
        else:
            paths = tuple(getattr(config, 'paths', ()) or ()) or tuple(filter(None, (getattr(config, 'path', None),)))
            result.append(SourceFiles(source.name, False,
                                      tuple(FileSpan(Path(path).name, str(path), None, None, None, None) for path in paths),
                                      'not available for this source type'))
            continue
        files, located = [], True
        for spec in specs:
            name = (source.name + ':' if prefixed else '') + Path(spec.path).name
            if frame_kind(spec) != 'csv':
                files.append(_span(spec, name))
            else:
                # 原始报文CSV与ASC、BLF、MF4不会混在一个来源里；出现时整个来源不做定位。
                files.append(FileSpan(name, str(spec.path), None, None, None, None))
                located = False
        result.append(SourceFiles(source.name, located, tuple(files), '' if located else 'not available for this source type'))
    return tuple(result)


def locate(files: tuple[FileSpan, ...], time_ns: int) -> tuple[tuple[FileSpan, ...], str]:
    """把一个分析时刻归到文件。

    参数: files为同一个来源的文件；time_ns为分析时刻（纳秒）。
    返回: (所在文件, 备注)。时刻落在某个文件第一帧到最后一帧之间时返回这个文件，备注为空；
        落在两个文件时间范围的交叠里时两个都返回（程序不记录是哪个文件的哪一帧触发的，不猜）；
        晚于某些文件的最后一帧而不在任何文件范围内时，返回其中最后一帧最晚的那个文件，备注AFTER_LAST；
        早于所有文件的第一帧时返回第一帧最早的文件，备注BEFORE_FIRST；没有任何带报文的文件时返回空tuple。
    异常: 无。
    """
    known = tuple(item for item in files if item.first_ns is not None and item.last_ns is not None)
    inside = tuple(item for item in known if item.first_ns <= time_ns <= item.last_ns)
    if inside:
        return inside, ''
    earlier = tuple(item for item in known if item.last_ns < time_ns)
    if earlier:
        return (max(earlier, key=lambda item: item.last_ns),), AFTER_LAST
    if known:
        return (min(known, key=lambda item: item.first_ns),), BEFORE_FIRST
    return (), ''


def in_file_ns(span: FileSpan, time_ns: int) -> int | None:
    """把分析时刻换成文件内时间。参数: span为所在文件；time_ns为分析时刻。返回: 纳秒；换算的差取不到时为None。异常: 无。"""
    return None if span.key_base is None else time_ns - span.key_base


def clock_text(span: FileSpan, time_ns: int) -> str | None:
    """文件带日期时，把分析时刻写成钟表时间文字（日期参照加文件内时间）。

    参数: span为所在文件；time_ns为分析时刻。返回: 例如'2026-07-03 04:02:22.152'；文件没有日期或取不到文件内时间时为None。异常: 无。
    """
    inside = in_file_ns(span, time_ns)
    if inside is None or span.anchor_ns is None:
        return None
    from ..input_overview import recorded_text
    return recorded_text(span.anchor_ns + inside, True)
